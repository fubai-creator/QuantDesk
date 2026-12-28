"""Accounts, sessions, per-user settings and admin helpers (V3.6).

Local-first authentication backed by the same SQLite database as QuantDesk.
- Passwords: PBKDF2-HMAC-SHA256 with per-user random salt (stdlib only).
- Sessions: opaque random tokens; only SHA-256 hashes are stored in SQLite.
- Roles: ``admin`` (all features + /admin console) and ``user`` (research + own AI/settings).
- Legacy single-user AI conversations/settings are claimed by the first admin created.

This module intentionally has no FastAPI dependency so it can be unit-tested offline.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import struct
import time
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from . import db as db_module
from .config import DEFAULT_SETTINGS
from .market import iso_now, now_cn
from .service import clean_settings, load_settings

try:  # V3.9.2: QR is a convenience; TOTP still works with manual secret entry if segno is absent.
    import segno as _segno
except Exception:  # noqa: BLE001
    _segno = None

PBKDF2_ITERATIONS = 240_000
SESSION_DAYS = 30
SESSION_TOUCH_SECONDS = 120
# V3.9.1 sliding sessions: once a valid session has fewer than this many days left, any
# authenticated request extends it back to SESSION_DAYS from now. A device that is used regularly
# therefore stays signed in without re-entering a password; a device idle for SESSION_DAYS expires.
SESSION_RENEW_BEFORE_DAYS = 15
# V3.9.2 TOTP two-factor authentication (RFC 6238, SHA-1/6 digits/30s, ±1 step window).
TOTP_ISSUER = "QuantDesk"
TOTP_PERIOD = 30
TOTP_DIGITS = 6
TOTP_WINDOW = 1
TOTP_SECRET_BYTES = 20
TOTP_CHALLENGE_SECONDS = 300
TOTP_CHALLENGE_MAX_ATTEMPTS = 5
TOTP_RECOVERY_CODE_COUNT = 8
TOTP_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-\u4e00-\u9fff]{2,32}$")
ROLES = {"admin", "user"}
USER_STATUSES = {"active", "disabled"}
DEFAULT_MAX_USERS = 20
DEFAULT_MAX_SESSIONS_PER_USER = 3
MAX_USERS_RANGE = (1, 500)
MAX_SESSIONS_RANGE = (1, 10)


class AuthError(Exception):
    """Base error with an HTTP-friendly status code."""

    status_code = 400


class AuthValidationError(AuthError):
    status_code = 400


class AuthUnauthorizedError(AuthError):
    status_code = 401


class AuthForbiddenError(AuthError):
    status_code = 403


class AuthNotFoundError(AuthError):
    status_code = 404


class AuthConflictError(AuthError):
    status_code = 409


# ---------------------------------------------------------------------------
# Password + username helpers
# ---------------------------------------------------------------------------
def _hash_password(password: str, *, salt: bytes | None = None, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


_DUMMY_PASSWORD_HASH = _hash_password("quantdesk-dummy-password-for-timing")


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iter_s, salt_hex, hash_hex = str(stored or "").split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def normalize_username(raw: Any) -> str:
    username = str(raw or "").strip()
    if not username:
        raise AuthValidationError("请输入用户名。")
    if not USERNAME_RE.match(username):
        raise AuthValidationError("用户名需为 2–32 位，仅支持中英文、数字、下划线、短横线和点。")
    return username


def _validate_password(password: Any, *, username: str = "") -> str:
    pwd = str(password or "")
    if len(pwd) < 8:
        raise AuthValidationError("密码至少需要 8 位。")
    if len(pwd) > 72:
        raise AuthValidationError("密码不能超过 72 位。")
    if pwd.lower() in {"12345678", "password", "qwerty123", "11111111", "admin123", "quantdesk"}:
        raise AuthValidationError("密码过于简单，请使用更难猜的密码。")
    if username and pwd.lower() == username.lower():
        raise AuthValidationError("密码不能与用户名相同。")
    return pwd


def _clean_display_name(raw: Any, username: str) -> str:
    name = " ".join(str(raw or "").split())[:32]
    return name or username


def _public_user(row: Any) -> dict[str, Any]:
    d = dict(row)
    username = d.get("username") or ""
    return {
        "id": d.get("id"),
        "username": username,
        "display_name": d.get("display_name") or username,
        "role": d.get("role") or "user",
        "is_super": bool(d.get("super_admin")),
        "status": d.get("status") or "active",
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
        "last_login_at": d.get("last_login_at"),
    }


def _now_plus(days: int = 0, seconds: int = 0) -> str:
    return (now_cn() + timedelta(days=days, seconds=seconds)).isoformat(timespec="seconds")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# System settings
# ---------------------------------------------------------------------------
def _get_system_setting_in(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM system_settings WHERE key=?", (key,)).fetchone()
    return str(row["value"]) if row else default


def get_system_setting(key: str, default: str = "") -> str:
    with db_module.read_conn() as conn:
        return _get_system_setting_in(conn, key, default)


def set_system_setting(key: str, value: str) -> None:
    with db_module.write_conn() as conn:
        conn.execute(
            "INSERT INTO system_settings(key,value,updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (str(key), str(value), iso_now()),
        )


def _get_int_setting_in(conn: sqlite3.Connection, key: str, default: int, low: int, high: int) -> int:
    raw = _get_system_setting_in(conn, key, str(default))
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        value = default
    return max(low, min(high, value))


def allow_registration() -> bool:
    return get_system_setting("allow_registration", "1") == "1"


def set_allow_registration(enabled: bool) -> bool:
    set_system_setting("allow_registration", "1" if enabled else "0")
    return bool(enabled)


def get_system_settings() -> dict[str, Any]:
    """Registration switch + account/login limits (V3.7)."""

    with db_module.read_conn() as conn:
        allow = _get_system_setting_in(conn, "allow_registration", "1") == "1"
        max_users = _get_int_setting_in(conn, "max_users", DEFAULT_MAX_USERS, *MAX_USERS_RANGE)
        max_sessions = _get_int_setting_in(conn, "max_sessions_per_user", DEFAULT_MAX_SESSIONS_PER_USER, *MAX_SESSIONS_RANGE)
    return {"allow_registration": allow, "max_users": max_users, "max_sessions_per_user": max_sessions}


def get_limits() -> dict[str, int]:
    data = get_system_settings()
    return {"max_users": data["max_users"], "max_sessions_per_user": data["max_sessions_per_user"]}


def _actor_is_super(actor: dict[str, Any] | None) -> bool:
    return bool(actor and actor.get("role") == "admin" and actor.get("is_super"))


def update_system_settings(
    actor: dict[str, Any] | None,
    *,
    allow_registration: Any = None,
    max_users: Any = None,
    max_sessions_per_user: Any = None,
) -> dict[str, Any]:
    """Super-admin-only update of registration switch and account/login limits."""

    if not _actor_is_super(actor):
        raise AuthForbiddenError("只有超级管理员可以修改系统设置。")
    now = iso_now()
    with db_module.write_conn() as conn:
        updates: dict[str, str] = {}
        if allow_registration is not None:
            if not isinstance(allow_registration, bool):
                raise AuthValidationError("allow_registration 必须是布尔值。")
            updates["allow_registration"] = "1" if allow_registration else "0"
        if max_users is not None:
            if isinstance(max_users, bool) or not isinstance(max_users, int):
                raise AuthValidationError("账号总数上限必须是整数。")
            low, high = MAX_USERS_RANGE
            if max_users < low or max_users > high:
                raise AuthValidationError(f"账号总数上限需在 {low}–{high} 之间。")
            current = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
            if max_users < current:
                raise AuthValidationError(f"账号总数上限不能低于当前账号数（{current} 个）。")
            updates["max_users"] = str(max_users)
        if max_sessions_per_user is not None:
            if isinstance(max_sessions_per_user, bool) or not isinstance(max_sessions_per_user, int):
                raise AuthValidationError("每账号同时登录设备上限必须是整数。")
            low, high = MAX_SESSIONS_RANGE
            if max_sessions_per_user < low or max_sessions_per_user > high:
                raise AuthValidationError(f"每账号同时登录设备上限需在 {low}–{high} 之间。")
            updates["max_sessions_per_user"] = str(max_sessions_per_user)
        if not updates:
            raise AuthValidationError("请至少提供一项系统设置。")
        for key, value in updates.items():
            conn.execute(
                "INSERT INTO system_settings(key,value,updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, value, now),
            )
    return get_system_settings()


# ---------------------------------------------------------------------------
# Admin event log
# ---------------------------------------------------------------------------
def log_admin_event(actor: dict[str, Any] | None, action: str, *, target_user: dict[str, Any] | None = None, detail: dict[str, Any] | None = None) -> None:
    with db_module.write_conn() as conn:
        conn.execute(
            "INSERT INTO admin_events(actor_user_id,actor_username,action,target_user_id,target_username,detail_json,created_at) VALUES (?,?,?,?,?,?,?)",
            (
                (actor or {}).get("id"),
                (actor or {}).get("username") or "",
                str(action)[:80],
                (target_user or {}).get("id"),
                (target_user or {}).get("username") or "",
                json.dumps(detail or {}, ensure_ascii=False, default=str),
                iso_now(),
            ),
        )


def list_admin_events(limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 200))
    with db_module.read_conn() as conn:
        rows = conn.execute("SELECT * FROM admin_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["detail"] = json.loads(d.pop("detail_json") or "{}")
        except ValueError:
            d["detail"] = {}
        out.append(d)
    return out


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def _user_row_by_id(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def _user_row_by_username(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE lower(username)=lower(?)", (username,)).fetchone()


def get_user(user_id: str) -> dict[str, Any] | None:
    with db_module.read_conn() as conn:
        row = _user_row_by_id(conn, user_id)
    return _public_user(row) if row else None


def count_users() -> int:
    with db_module.read_conn() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def auth_status() -> dict[str, Any]:
    with db_module.read_conn() as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        allow = _get_system_setting_in(conn, "allow_registration", "1") == "1"
        max_users = _get_int_setting_in(conn, "max_users", DEFAULT_MAX_USERS, *MAX_USERS_RANGE)
        max_sessions = _get_int_setting_in(conn, "max_sessions_per_user", DEFAULT_MAX_SESSIONS_PER_USER, *MAX_SESSIONS_RANGE)
    return {
        "needs_setup": total == 0,
        "has_users": total > 0,
        "allow_registration": allow,
        "user_count": total,
        "max_users": max_users,
        "max_sessions_per_user": max_sessions,
        "registration_full": total >= max_users,
    }


def _claim_legacy_data(conn: sqlite3.Connection, admin_id: str, now: str) -> None:
    """First admin inherits pre-V3.6 single-user conversations and strategy settings."""

    conn.execute("UPDATE ai_conversations SET user_id=? WHERE user_id IS NULL OR user_id=''", (admin_id,))
    exists = conn.execute("SELECT 1 FROM user_settings WHERE user_id=?", (admin_id,)).fetchone()
    if not exists:
        try:
            legacy = clean_settings(load_settings())
        except Exception:  # noqa: BLE001
            legacy = clean_settings(DEFAULT_SETTINGS)
        conn.execute("INSERT INTO user_settings(user_id,settings_json,updated_at) VALUES (?,?,?)", (admin_id, json.dumps(legacy, ensure_ascii=False), now))


def register_user(
    username: Any,
    password: Any,
    display_name: Any = None,
    *,
    role: str | None = None,
    created_by: str | None = None,
    actor: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Create an account. Returns (public_user, first_admin_bootstrap).

    The first account is always an administrator and claims legacy data. Subsequent
    self-registrations require ``allow_registration``; admin-created accounts bypass it.
    """

    uname = normalize_username(username)
    pwd = _validate_password(password, username=uname)
    name = _clean_display_name(display_name, uname)
    now = iso_now()
    with db_module.write_conn() as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        bootstrap = total == 0
        final_role = "admin" if bootstrap else (role if role in ROLES else "user")
        # Authority check precedes registration switch, user cap and duplicate/validation errors.
        # HTTP callers pass the acting admin; internal/script callers without ``actor`` keep
        # the legacy trusted behaviour.
        if not bootstrap and final_role == "admin" and actor is not None and not _actor_is_super(actor):
            raise AuthForbiddenError("只有超级管理员可以创建或设置管理员账号。")
        if not bootstrap and created_by is None and _get_system_setting_in(conn, "allow_registration", "1") != "1":
            raise AuthForbiddenError("管理员已关闭自助注册，请联系管理员创建账号。")
        if not bootstrap:
            max_users = _get_int_setting_in(conn, "max_users", DEFAULT_MAX_USERS, *MAX_USERS_RANGE)
            if total >= max_users:
                raise AuthConflictError(f"账号数量已达上限（{max_users} 个），请联系超级管理员在管理后台“系统设置”中调高上限。")
        if _user_row_by_username(conn, uname):
            raise AuthConflictError("该用户名已被使用，请换一个。")
        super_flag = 1 if bootstrap else 0
        uid = "usr_" + uuid.uuid4().hex[:12]
        try:
            conn.execute(
                "INSERT INTO users(id,username,display_name,password_hash,role,super_admin,status,created_at,updated_at,last_login_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (uid, uname, name, _hash_password(pwd), final_role, super_flag, "active", now, now, now, created_by),
            )
        except sqlite3.IntegrityError as exc:
            raise AuthConflictError("该用户名已被使用，请换一个。") from exc
        if bootstrap:
            _claim_legacy_data(conn, uid, now)
        row = _user_row_by_id(conn, uid)
    user = _public_user(row)
    if bootstrap:
        log_admin_event(user, "admin.bootstrap", target_user=user, detail={"claimed_legacy": True})
    return user, bootstrap


def authenticate(username: Any, password: Any) -> dict[str, Any]:
    uname = str(username or "").strip()
    pwd = str(password or "")
    with db_module.read_conn() as conn:
        row = _user_row_by_username(conn, uname) if uname else None
    if not row:
        verify_password(pwd, _DUMMY_PASSWORD_HASH)  # timing equalization
        raise AuthUnauthorizedError("用户名或密码不正确。")
    if not verify_password(pwd, row["password_hash"]):
        raise AuthUnauthorizedError("用户名或密码不正确。")
    if row["status"] != "active":
        raise AuthForbiddenError("该账号已被管理员停用，请联系管理员。")
    now = iso_now()
    with db_module.write_conn() as conn:
        conn.execute("UPDATE users SET last_login_at=?, updated_at=? WHERE id=?", (now, now, row["id"]))
        row = _user_row_by_id(conn, row["id"])
    return _public_user(row)


def list_users(query: str | None = None) -> list[dict[str, Any]]:
    q = " ".join(str(query or "").split())[:60]
    now = iso_now()
    with db_module.read_conn() as conn:
        sql = (
            "SELECT u.*, "
            "(SELECT COUNT(*) FROM ai_conversations c WHERE c.user_id=u.id) AS conversation_count, "
            "(SELECT COUNT(*) FROM ai_messages m JOIN ai_conversations c2 ON c2.id=m.conversation_id WHERE c2.user_id=u.id) AS message_count, "
            "(SELECT COUNT(*) FROM user_sessions s WHERE s.user_id=u.id AND s.revoked_at IS NULL AND s.expires_at>?) AS active_sessions "
            "FROM users u"
        )
        params: list[Any] = [now]
        if q:
            sql += " WHERE u.username LIKE ? OR u.display_name LIKE ?"
            params.extend([f"%{q}%", f"%{q}%"])
        sql += " ORDER BY CASE WHEN u.super_admin=1 THEN 0 WHEN u.role='admin' THEN 1 ELSE 2 END, u.created_at ASC, u.rowid ASC"
        rows = conn.execute(sql, tuple(params)).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = _public_user(r)
        d["conversation_count"] = int(r["conversation_count"] or 0)
        d["message_count"] = int(r["message_count"] or 0)
        d["active_sessions"] = int(r["active_sessions"] or 0)
        out.append(d)
    return out


def _active_admin_count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND status='active'").fetchone()[0])


def update_user(actor: dict[str, Any], user_id: str, *, display_name: Any = None, role: str | None = None, status: str | None = None, password: Any = None) -> dict[str, Any]:
    now = iso_now()
    actor_super = _actor_is_super(actor)
    with db_module.write_conn() as conn:
        target = _user_row_by_id(conn, user_id)
        if not target:
            raise AuthNotFoundError("用户不存在。")
        is_self = target["id"] == actor.get("id")
        target_is_admin = target["role"] == "admin"
        target_is_super = bool(target["super_admin"])
        # Permission-first: a regular admin may never manage another admin, even when the
        # requested role/status value would also fail validation or hit a guard.
        if not is_self and target_is_admin and not actor_super:
            if target_is_super and ((role is not None and role != target["role"]) or (status is not None and status != target["status"])):
                raise AuthForbiddenError("超级管理员账号受保护，不能停用或降级。")
            raise AuthForbiddenError("只有超级管理员可以管理管理员账号。")
        new_role = target["role"]
        new_status = target["status"]
        new_name = target["display_name"] or target["username"]
        if display_name is not None:
            new_name = _clean_display_name(display_name, target["username"])
        if role is not None:
            if role not in ROLES:
                raise AuthValidationError("角色只能是 admin 或 user。")
            if target_is_super and role != "admin":
                raise AuthForbiddenError("超级管理员账号受保护，不能停用或降级。")
            new_role = role
        if status is not None:
            if status not in USER_STATUSES:
                raise AuthValidationError("状态只能是 active 或 disabled。")
            if target_is_super and status != "active":
                raise AuthForbiddenError("超级管理员账号受保护，不能停用或降级。")
            new_status = status
        if role is not None:
            if is_self and role != target["role"]:
                raise AuthForbiddenError("不能修改自己的管理员角色。")
            if not is_self and role == "admin" and target["role"] != "admin" and not actor_super:
                raise AuthForbiddenError("只有超级管理员可以创建或设置管理员账号。")
            if not is_self and role != "admin" and target_is_admin and not actor_super:
                raise AuthForbiddenError("只有超级管理员可以管理管理员账号。")
        if status is not None:
            if is_self and status != "active":
                raise AuthForbiddenError("不能停用当前登录的管理员账号。")
        if target_is_super and (new_role != "admin" or new_status != "active"):
            raise AuthForbiddenError("超级管理员账号受保护，不能停用或降级。")
        if target["role"] == "admin" and target["status"] == "active" and (new_role != "admin" or new_status != "active") and _active_admin_count(conn) <= 1:
            raise AuthForbiddenError("不能停用或降级最后一个启用中的管理员账号。")
        new_password_hash: str | None = None
        if password is not None:
            if is_self:
                raise AuthForbiddenError("修改自己的密码请使用“修改密码”功能。")
            if target_is_admin and not actor_super:
                raise AuthForbiddenError("只有超级管理员可以管理管理员账号。")
            new_password_hash = _hash_password(_validate_password(password, username=target["username"]))
        conn.execute("UPDATE users SET display_name=?, role=?, status=?, updated_at=? WHERE id=?", (new_name, new_role, new_status, now, user_id))
        if new_password_hash:
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (new_password_hash, user_id))
        if new_status == "disabled":
            conn.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, user_id))
        if new_password_hash:
            conn.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, user_id))
        row = _user_row_by_id(conn, user_id)
    return _public_user(row)


def delete_user(actor: dict[str, Any], user_id: str) -> str:
    actor_super = _actor_is_super(actor)
    with db_module.write_conn() as conn:
        target = _user_row_by_id(conn, user_id)
        if not target:
            raise AuthNotFoundError("用户不存在。")
        if bool(target["super_admin"]):
            raise AuthForbiddenError("超级管理员账号受保护，不能删除。")
        if target["id"] == actor.get("id"):
            raise AuthForbiddenError("不能删除当前登录的账号。")
        if target["role"] == "admin" and not actor_super:
            raise AuthForbiddenError("只有超级管理员可以管理管理员账号。")
        if target["role"] == "admin" and target["status"] == "active" and _active_admin_count(conn) <= 1:
            raise AuthForbiddenError("不能删除最后一个管理员账号。")
        username = target["username"]
        conn.execute("DELETE FROM ai_messages WHERE conversation_id IN (SELECT id FROM ai_conversations WHERE user_id=?)", (user_id,))
        conn.execute("DELETE FROM ai_conversations WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    return username


def change_password(user_id: str, current_password: Any, new_password: Any, *, keep_session_id: str | None = None) -> int:
    with db_module.write_conn() as conn:
        row = _user_row_by_id(conn, user_id)
        if not row:
            raise AuthNotFoundError("账号不存在。")
        if not verify_password(str(current_password or ""), row["password_hash"]):
            raise AuthForbiddenError("当前密码不正确。")
        pwd = _validate_password(new_password, username=row["username"])
        now = iso_now()
        conn.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (_hash_password(pwd), now, user_id))
        if keep_session_id:
            cur = conn.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL AND id<>?", (now, user_id, keep_session_id))
        else:
            cur = conn.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, user_id))
    return int(cur.rowcount or 0)


def reset_password_by_username(username: Any, new_password: Any, *, require_admin: bool = True) -> dict[str, Any]:
    """Local recovery helper (used by scripts/reset_admin_password.py)."""

    uname = normalize_username(username)
    with db_module.write_conn() as conn:
        row = _user_row_by_username(conn, uname)
        if not row:
            raise AuthNotFoundError("用户不存在。")
        if require_admin and row["role"] != "admin":
            raise AuthForbiddenError("该账号不是管理员；普通成员密码请由管理员在管理端重置。")
        pwd = _validate_password(new_password, username=row["username"])
        now = iso_now()
        conn.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (_hash_password(pwd), now, row["id"]))
        conn.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, row["id"]))
        row = _user_row_by_id(conn, row["id"])
    return _public_user(row)


def transfer_super_admin(username: Any) -> dict[str, Any]:
    """Local recovery helper: move the protected super-admin flag to another active admin."""

    uname = normalize_username(username)
    with db_module.write_conn() as conn:
        row = _user_row_by_username(conn, uname)
        if not row:
            raise AuthNotFoundError("用户不存在。")
        if row["role"] != "admin" or row["status"] != "active":
            raise AuthForbiddenError("只能把启用中的管理员设为超级管理员。")
        now = iso_now()
        conn.execute("UPDATE users SET super_admin=0 WHERE super_admin=1")
        conn.execute("UPDATE users SET super_admin=1, updated_at=? WHERE id=?", (now, row["id"]))
        row = _user_row_by_id(conn, row["id"])
    return _public_user(row)


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def _session_public(row: Any, *, current_session_id: str | None = None, with_user: bool = False) -> dict[str, Any]:
    d = dict(row)
    now = iso_now()
    active = (not d.get("revoked_at")) and str(d.get("expires_at") or "") > now
    out: dict[str, Any] = {
        "id": d.get("id"),
        "created_at": d.get("created_at"),
        "last_seen_at": d.get("last_seen_at"),
        "expires_at": d.get("expires_at"),
        "revoked_at": d.get("revoked_at"),
        "ip": d.get("ip") or "",
        "user_agent": d.get("user_agent") or "",
        "device_id": d.get("device_id") or "",
        "active": active,
        "current": bool(current_session_id and d.get("id") == current_session_id),
    }
    if with_user:
        out.update(
            {
                "user_id": d.get("user_id"),
                "username": d.get("username") or "",
                "display_name": d.get("display_name") or d.get("username") or "",
                "role": d.get("role") or "user",
                "is_super": bool(d.get("super_admin")),
            }
        )
    return out


def create_session(user_id: str, *, user_agent: str = "", ip: str = "", device_id: str = "") -> tuple[str, dict[str, Any]]:
    token = secrets.token_urlsafe(32)
    sid = "sess_" + uuid.uuid4().hex[:16]
    now = iso_now()
    expires = _now_plus(days=SESSION_DAYS)
    device_id = str(device_id or "").strip()[:80]
    ua = str(user_agent or "")[:400]
    with db_module.write_conn() as conn:
        conn.execute("DELETE FROM user_sessions WHERE user_id=? AND (revoked_at IS NOT NULL OR expires_at<=?)", (user_id, now))
        # V3.9: a browser tab / APK install has a stable device_id. Re-login on the same device
        # replaces that device's previous session instead of consuming another device slot.
        if device_id:
            replaced = conn.execute(
                "UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND device_id=? AND revoked_at IS NULL AND expires_at>?",
                (now, user_id, device_id, now),
            ).rowcount
            if not replaced and ua:
                # Upgrade path: the previous login from this browser/APK predates device_id, so
                # replace one legacy active session with the same user-agent. Other devices are untouched.
                legacy = conn.execute(
                    "SELECT id FROM user_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>? AND device_id='' AND user_agent=? ORDER BY created_at ASC LIMIT 1",
                    (user_id, now, ua),
                ).fetchone()
                if legacy:
                    conn.execute("UPDATE user_sessions SET revoked_at=? WHERE id=?", (now, legacy["id"]))
        limit = _get_int_setting_in(conn, "max_sessions_per_user", DEFAULT_MAX_SESSIONS_PER_USER, *MAX_SESSIONS_RANGE)
        active = int(
            conn.execute(
                "SELECT COUNT(*) FROM user_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>?",
                (user_id, now),
            ).fetchone()[0]
        )
        if active >= limit:
            raise AuthConflictError(
                f"该账号最多同时在 {limit} 台设备登录，当前已达上限。请先在“我的 → 登录设备”中退出其他设备，或联系管理员在管理后台撤销会话。"
            )
        conn.execute(
            "INSERT INTO user_sessions(id,user_id,token_hash,created_at,last_seen_at,expires_at,ip,user_agent,device_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, user_id, _token_hash(token), now, now, expires, str(ip or "")[:120], ua, device_id),
        )
        row = conn.execute("SELECT * FROM user_sessions WHERE id=?", (sid,)).fetchone()
    return token, _session_public(row, current_session_id=sid)


def get_session_user(token: str | None) -> dict[str, Any] | None:
    """Return ``{user, session}`` for a valid active session token, else None."""

    raw = str(token or "").strip()
    if not raw:
        return None
    now = iso_now()
    with db_module.read_conn() as conn:
        row = conn.execute(
            "SELECT s.*, u.username, u.display_name, u.role, u.super_admin, u.status AS user_status, u.created_at AS user_created_at, u.updated_at AS user_updated_at, u.last_login_at "
            "FROM user_sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",
            (_token_hash(raw),),
        ).fetchone()
    if not row:
        return None
    if row["revoked_at"] or str(row["expires_at"] or "") <= now:
        return None
    if row["user_status"] != "active":
        return None
    # Touch last_seen_at at most once every ~2 minutes to reduce SQLite writes.
    try:
        last = datetime.fromisoformat(str(row["last_seen_at"]))
        stale = (now_cn() - last).total_seconds() > SESSION_TOUCH_SECONDS
    except ValueError:
        stale = True
    # V3.9.1 sliding renewal. Expired/revoked rows already returned above, so renewal can never
    # resurrect an expired session. The DB write is skipped on the common path (>=15 days left).
    renew = False
    try:
        expires_at = datetime.fromisoformat(str(row["expires_at"]))
        current = now_cn()
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=current.tzinfo)
        renew = (expires_at - current) < timedelta(days=SESSION_RENEW_BEFORE_DAYS)
    except (TypeError, ValueError):
        renew = False
    if stale or renew:
        fields: list[str] = []
        params: list[Any] = []
        if stale:
            fields.append("last_seen_at=?")
            params.append(now)
        new_expires = ""
        if renew:
            new_expires = _now_plus(days=SESSION_DAYS)
            fields.append("expires_at=?")
            params.append(new_expires)
        with db_module.write_conn() as conn:
            # Guard against a concurrent logout/revocation or expiry between the read and write.
            cur = conn.execute(
                f"UPDATE user_sessions SET {', '.join(fields)} WHERE id=? AND revoked_at IS NULL AND expires_at>?",
                (*params, row["id"], now),
            )
            if not cur.rowcount:
                return None
        row = dict(row)  # type: ignore[assignment]
        if stale:
            row["last_seen_at"] = now
        if renew:
            row["expires_at"] = new_expires
    user = {
        "id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "role": row["role"],
        "is_super": bool(row["super_admin"]),
        "status": row["user_status"],
        "created_at": row["user_created_at"],
        "updated_at": row["user_updated_at"],
        "last_login_at": row["last_login_at"],
    }
    session = _session_public(row, current_session_id=row["id"])
    return {"user": user, "session": session}


def revoke_session_by_token(token: str | None) -> bool:
    raw = str(token or "").strip()
    if not raw:
        return False
    with db_module.write_conn() as conn:
        cur = conn.execute("UPDATE user_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (iso_now(), _token_hash(raw)))
    return bool(cur.rowcount)


def revoke_own_session(user_id: str, session_id: str) -> bool:
    with db_module.write_conn() as conn:
        cur = conn.execute("UPDATE user_sessions SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at IS NULL", (iso_now(), session_id, user_id))
    return bool(cur.rowcount)


def revoke_user_sessions(user_id: str) -> int:
    with db_module.write_conn() as conn:
        cur = conn.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (iso_now(), user_id))
    return int(cur.rowcount or 0)


def revoke_admin_session(session_id: str) -> bool:
    with db_module.write_conn() as conn:
        cur = conn.execute("UPDATE user_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (iso_now(), session_id))
    return bool(cur.rowcount)


def list_own_sessions(user_id: str, current_session_id: str | None = None) -> list[dict[str, Any]]:
    now = iso_now()
    with db_module.read_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM user_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>? ORDER BY last_seen_at DESC",
            (user_id, now),
        ).fetchall()
    return [_session_public(r, current_session_id=current_session_id) for r in rows]


def list_admin_sessions(current_session_id: str | None = None) -> list[dict[str, Any]]:
    now = iso_now()
    with db_module.read_conn() as conn:
        rows = conn.execute(
            "SELECT s.*, u.username, u.display_name, u.role, u.super_admin FROM user_sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.revoked_at IS NULL AND s.expires_at>? ORDER BY s.last_seen_at DESC, s.created_at DESC",
            (now,),
        ).fetchall()
    return [_session_public(r, current_session_id=current_session_id, with_user=True) for r in rows]


def get_session_owner(session_id: str) -> dict[str, Any] | None:
    """Public user record for the owner of a session (used for admin permission checks)."""

    with db_module.read_conn() as conn:
        row = conn.execute(
            "SELECT u.* FROM user_sessions s JOIN users u ON u.id=s.user_id WHERE s.id=?",
            (session_id,),
        ).fetchone()
    return _public_user(row) if row else None


def count_active_sessions(user_id: str) -> int:
    now = iso_now()
    with db_module.read_conn() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM user_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>?",
                (user_id, now),
            ).fetchone()[0]
        )


# ---------------------------------------------------------------------------
# Per-user settings
# ---------------------------------------------------------------------------
def get_user_settings(user_id: str | None) -> dict[str, Any]:
    if not user_id:
        return clean_settings(load_settings())
    with db_module.read_conn() as conn:
        row = conn.execute("SELECT settings_json FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return clean_settings(DEFAULT_SETTINGS)
    try:
        return clean_settings(json.loads(row["settings_json"] or "{}"))
    except (ValueError, TypeError):
        return clean_settings(DEFAULT_SETTINGS)


def save_user_settings(user_id: str, settings: dict[str, Any]) -> dict[str, Any]:
    clean = clean_settings(settings)
    with db_module.write_conn() as conn:
        conn.execute(
            "INSERT INTO user_settings(user_id,settings_json,updated_at) VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET settings_json=excluded.settings_json, updated_at=excluded.updated_at",
            (user_id, json.dumps(clean, ensure_ascii=False), iso_now()),
        )
    return clean


# ---------------------------------------------------------------------------
# Admin overview helpers
# ---------------------------------------------------------------------------
def overview_counts() -> dict[str, Any]:
    now = iso_now()
    with db_module.read_conn() as conn:
        users_total = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        users_active = int(conn.execute("SELECT COUNT(*) FROM users WHERE status='active'").fetchone()[0])
        users_disabled = int(conn.execute("SELECT COUNT(*) FROM users WHERE status='disabled'").fetchone()[0])
        admins = int(conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND status='active'").fetchone()[0])
        super_admins = int(conn.execute("SELECT COUNT(*) FROM users WHERE super_admin=1 AND role='admin' AND status='active'").fetchone()[0])
        active_sessions = int(conn.execute("SELECT COUNT(*) FROM user_sessions WHERE revoked_at IS NULL AND expires_at>?", (now,)).fetchone()[0])
        conversations_total = int(conn.execute("SELECT COUNT(*) FROM ai_conversations").fetchone()[0])
        messages_total = int(conn.execute("SELECT COUNT(*) FROM ai_messages").fetchone()[0])
        unowned = int(conn.execute("SELECT COUNT(*) FROM ai_conversations WHERE user_id IS NULL OR user_id=''").fetchone()[0])
    return {
        "users_total": users_total,
        "users_active": users_active,
        "users_disabled": users_disabled,
        "admins": admins,
        "super_admins": super_admins,
        "active_sessions": active_sessions,
        "conversations_total": conversations_total,
        "messages_total": messages_total,
        "unowned_conversations": unowned,
    }


# ---------------------------------------------------------------------------
# V3.9.2 Two-factor authentication (TOTP, RFC 6238) + one-time recovery codes
# ---------------------------------------------------------------------------
def _totp_now() -> float:
    return time.time()


def _b32_encode(secret_bytes: bytes) -> str:
    return base64.b32encode(secret_bytes).decode("ascii").rstrip("=")


def _b32_decode(secret: str) -> bytes:
    raw = re.sub(r"\s+", "", str(secret or "")).upper()
    raw += "=" * ((8 - len(raw) % 8) % 8)
    return base64.b32decode(raw, casefold=True)


def _totp_code_for_counter(secret: str, counter: int) -> str:
    digest = hmac.new(_b32_decode(secret), struct.pack(">Q", max(0, int(counter))), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10 ** TOTP_DIGITS)
    return str(value).zfill(TOTP_DIGITS)


def totp_code(secret: str, *, at_time: float | None = None) -> str:
    """Generate the RFC 6238 6-digit code for a secret at a given Unix time (tests/helpers)."""

    ts = _totp_now() if at_time is None else float(at_time)
    return _totp_code_for_counter(secret, int(ts // TOTP_PERIOD))


def _totp_counter_for_code(secret: str, code: Any, *, at_time: float | None = None) -> int | None:
    raw = re.sub(r"\s+", "", str(code or "")).strip()
    if not raw.isdigit() or len(raw) != TOTP_DIGITS:
        return None
    ts = _totp_now() if at_time is None else float(at_time)
    base = int(ts // TOTP_PERIOD)
    try:
        for counter in range(base - TOTP_WINDOW, base + TOTP_WINDOW + 1):
            if counter >= 0 and hmac.compare_digest(_totp_code_for_counter(secret, counter), raw):
                return counter
    except (ValueError, TypeError, binascii.Error):
        return None
    return None


def _normalize_recovery_code(code: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


def _hash_recovery_code(code: Any) -> str:
    return hashlib.sha256(_normalize_recovery_code(code).encode("utf-8")).hexdigest()


def _generate_recovery_codes(count: int = TOTP_RECOVERY_CODE_COUNT) -> list[str]:
    codes: list[str] = []
    for _ in range(count):
        raw = "".join(secrets.choice(TOTP_RECOVERY_ALPHABET) for _ in range(12))
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:]}")
    return codes


def _totp_uri(username: str, secret: str) -> str:
    label = quote(f"{TOTP_ISSUER}:{username}", safe="")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(TOTP_ISSUER, safe='')}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD}"
    )


def _totp_qr_svg(uri: str) -> str:
    if _segno is None:
        return ""
    try:
        return _segno.make(uri, error="m").svg_inline(scale=4, dark="#0b1624", light="#ffffff", border=2)
    except Exception:  # noqa: BLE001
        return ""


def is_totp_enabled(user_id: str) -> bool:
    with db_module.read_conn() as conn:
        row = conn.execute("SELECT enabled FROM user_totp WHERE user_id=?", (user_id,)).fetchone()
    return bool(row and int(row["enabled"] or 0))


def totp_status(user_id: str) -> dict[str, Any]:
    with db_module.read_conn() as conn:
        row = conn.execute("SELECT enabled, recovery_hashes_json FROM user_totp WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {"enabled": False, "pending": False, "recovery_codes_remaining": 0}
    try:
        hashes = json.loads(row["recovery_hashes_json"] or "[]")
    except (TypeError, ValueError):
        hashes = []
    return {
        "enabled": bool(row["enabled"]),
        "pending": not bool(row["enabled"]),
        "recovery_codes_remaining": len(hashes) if isinstance(hashes, list) else 0,
    }


def verify_current_password(user_id: str, password: Any) -> None:
    """Require the current account password before changing MFA settings."""

    raw = str(password or "")
    if not raw:
        raise AuthForbiddenError("请输入当前密码。")
    with db_module.read_conn() as conn:
        row = _user_row_by_id(conn, user_id)
    if not row:
        raise AuthNotFoundError("用户不存在。")
    if not verify_password(raw, row["password_hash"]):
        raise AuthForbiddenError("当前密码不正确。")


def begin_totp_setup(user_id: str, username: str) -> dict[str, Any]:
    """Create/replace a pending TOTP secret. It is not required for login until confirmed."""

    secret = _b32_encode(secrets.token_bytes(TOTP_SECRET_BYTES))
    now = iso_now()
    with db_module.write_conn() as conn:
        row = conn.execute("SELECT enabled FROM user_totp WHERE user_id=?", (user_id,)).fetchone()
        if row and int(row["enabled"] or 0):
            raise AuthConflictError("两步验证已开启；如需更换验证器，请先关闭两步验证。")
        conn.execute(
            "INSERT INTO user_totp(user_id,secret,enabled,recovery_hashes_json,last_used_counter,created_at,updated_at) "
            "VALUES (?,?,0,'[]',0,?,?) ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret, enabled=0, "
            "recovery_hashes_json='[]', last_used_counter=0, updated_at=excluded.updated_at",
            (user_id, secret, now, now),
        )
    uri = _totp_uri(username, secret)
    return {
        "secret": secret,
        "otpauth_uri": uri,
        "qr_svg": _totp_qr_svg(uri),
        "issuer": TOTP_ISSUER,
        "account": username,
        "digits": TOTP_DIGITS,
        "period": TOTP_PERIOD,
    }


def confirm_totp_enable(user_id: str, code: Any) -> list[str]:
    """Confirm the pending secret with a current code; enable TOTP and return recovery codes once."""

    now = iso_now()
    with db_module.write_conn() as conn:
        row = conn.execute("SELECT * FROM user_totp WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            raise AuthConflictError("请先点击“开启两步验证”生成二维码。")
        if int(row["enabled"] or 0):
            raise AuthConflictError("两步验证已经开启。")
        counter = _totp_counter_for_code(row["secret"], code)
        if counter is None:
            raise AuthUnauthorizedError("验证码不正确，请查看身份验证器后重试。")
        if counter <= int(row["last_used_counter"] or 0):
            raise AuthUnauthorizedError("验证码已使用，请等待下一个验证码。")
        recovery_codes = _generate_recovery_codes()
        hashes = [_hash_recovery_code(c) for c in recovery_codes]
        cur = conn.execute(
            "UPDATE user_totp SET enabled=1, recovery_hashes_json=?, last_used_counter=?, updated_at=? WHERE user_id=? AND enabled=0",
            (json.dumps(hashes), counter, now, user_id),
        )
        if not cur.rowcount:
            raise AuthConflictError("两步验证状态已变化，请刷新后重试。")
    return recovery_codes


def _verify_second_factor_in_conn(conn: sqlite3.Connection, user_id: str, code: Any) -> str | None:
    """Verify a TOTP or one-time recovery code; consume OTP step / recovery code on success."""

    row = conn.execute("SELECT * FROM user_totp WHERE user_id=? AND enabled=1", (user_id,)).fetchone()
    if not row:
        return None
    counter = _totp_counter_for_code(row["secret"], code)
    if counter is not None:
        if counter <= int(row["last_used_counter"] or 0):
            return None
        cur = conn.execute(
            "UPDATE user_totp SET last_used_counter=?, updated_at=? WHERE user_id=? AND enabled=1 AND last_used_counter<?",
            (counter, iso_now(), user_id, counter),
        )
        return "totp" if cur.rowcount else None
    normalized = _normalize_recovery_code(code)
    if len(normalized) != 12:
        return None
    try:
        hashes = json.loads(row["recovery_hashes_json"] or "[]")
    except (TypeError, ValueError):
        hashes = []
    if not isinstance(hashes, list):
        return None
    target = _hash_recovery_code(code)
    match_index = next((i for i, h in enumerate(hashes) if isinstance(h, str) and hmac.compare_digest(h, target)), None)
    if match_index is None:
        return None
    remaining = hashes[:match_index] + hashes[match_index + 1 :]
    conn.execute(
        "UPDATE user_totp SET recovery_hashes_json=?, updated_at=? WHERE user_id=?",
        (json.dumps(remaining), iso_now(), user_id),
    )
    return "recovery"


def verify_totp_for_user(user_id: str, code: Any) -> str | None:
    """Return ``'totp'`` or ``'recovery'`` on success; consume replay state atomically."""

    with db_module.write_conn() as conn:
        return _verify_second_factor_in_conn(conn, user_id, code)


def regenerate_recovery_codes(user_id: str, password: Any, code: Any) -> list[str]:
    verify_current_password(user_id, password)
    with db_module.write_conn() as conn:
        method = _verify_second_factor_in_conn(conn, user_id, code)
        if not method:
            raise AuthUnauthorizedError("验证码或恢复码不正确。")
        codes = _generate_recovery_codes()
        hashes = [_hash_recovery_code(c) for c in codes]
        conn.execute(
            "UPDATE user_totp SET recovery_hashes_json=?, updated_at=? WHERE user_id=?",
            (json.dumps(hashes), iso_now(), user_id),
        )
    return codes


def disable_totp(user_id: str, password: Any, code: Any) -> None:
    verify_current_password(user_id, password)
    with db_module.write_conn() as conn:
        row = conn.execute("SELECT enabled FROM user_totp WHERE user_id=?", (user_id,)).fetchone()
        if not row or not int(row["enabled"] or 0):
            raise AuthConflictError("两步验证尚未开启。")
        method = _verify_second_factor_in_conn(conn, user_id, code)
        if not method:
            raise AuthUnauthorizedError("验证码或恢复码不正确。")
        conn.execute("DELETE FROM user_totp WHERE user_id=?", (user_id,))


def admin_reset_totp(actor: dict[str, Any], user_id: str) -> int:
    """Admin override for a lost authenticator + lost recovery codes. Revokes the target's sessions."""

    if not actor or actor.get("role") != "admin":
        raise AuthForbiddenError("需要管理员权限。")
    with db_module.write_conn() as conn:
        target = _user_row_by_id(conn, user_id)
        if not target:
            raise AuthNotFoundError("用户不存在。")
        if target["role"] == "admin" and not _actor_is_super(actor):
            raise AuthForbiddenError("只有超级管理员可以管理管理员账号。")
        conn.execute("DELETE FROM user_totp WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM login_challenges WHERE user_id=?", (user_id,))
        cur = conn.execute(
            "UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
            (iso_now(), user_id),
        )
    return int(cur.rowcount or 0)


# ---------------------------------------------------------------------------
# V3.9.2 short-lived login challenge for password + TOTP (two-step login)
# ---------------------------------------------------------------------------
def create_login_challenge(user_id: str, *, ip: str = "", user_agent: str = "", device_id: str = "") -> str:
    token = secrets.token_urlsafe(32)
    now = iso_now()
    expires = (now_cn() + timedelta(seconds=TOTP_CHALLENGE_SECONDS)).isoformat(timespec="seconds")
    with db_module.write_conn() as conn:
        conn.execute("DELETE FROM login_challenges WHERE expires_at<=?", (now,))
        conn.execute(
            "INSERT INTO login_challenges(token_hash,user_id,created_at,expires_at,attempts,ip,user_agent,device_id) VALUES (?,?,?,?,0,?,?,?)",
            (_token_hash(token), user_id, now, expires, str(ip or "")[:120], str(user_agent or "")[:400], str(device_id or "")[:80]),
        )
    return token


def get_login_challenge(token: str | None) -> dict[str, Any] | None:
    raw = str(token or "").strip()
    if not raw:
        return None
    now = iso_now()
    with db_module.read_conn() as conn:
        row = conn.execute("SELECT * FROM login_challenges WHERE token_hash=?", (_token_hash(raw),)).fetchone()
    if not row:
        return None
    if str(row["expires_at"] or "") <= now or int(row["attempts"] or 0) >= TOTP_CHALLENGE_MAX_ATTEMPTS:
        return None
    return dict(row)


def increment_login_challenge_attempts(token: str | None, *, max_attempts: int = TOTP_CHALLENGE_MAX_ATTEMPTS) -> int:
    raw = str(token or "").strip()
    if not raw:
        return max_attempts
    with db_module.write_conn() as conn:
        conn.execute("UPDATE login_challenges SET attempts=attempts+1 WHERE token_hash=?", (_token_hash(raw),))
        row = conn.execute("SELECT attempts FROM login_challenges WHERE token_hash=?", (_token_hash(raw),)).fetchone()
        attempts = int(row["attempts"] or 0) if row else max_attempts
        if attempts >= max_attempts:
            conn.execute("DELETE FROM login_challenges WHERE token_hash=?", (_token_hash(raw),))
    return attempts


def delete_login_challenge(token: str | None) -> bool:
    raw = str(token or "").strip()
    if not raw:
        return False
    with db_module.write_conn() as conn:
        cur = conn.execute("DELETE FROM login_challenges WHERE token_hash=?", (_token_hash(raw),))
    return bool(cur.rowcount)

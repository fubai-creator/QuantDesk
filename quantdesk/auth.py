"""Accounts, sessions, per-user settings and admin helpers (V3.6).

Local-first authentication backed by the same SQLite database as QuantDesk.
- Passwords: PBKDF2-HMAC-SHA256 with per-user random salt (stdlib only).
- Sessions: opaque random tokens; only SHA-256 hashes are stored in SQLite.
- Roles: ``admin`` (all features + /admin console) and ``user`` (research + own AI/settings).
- Legacy single-user AI conversations/settings are claimed by the first admin created.

This module intentionally has no FastAPI dependency so it can be unit-tested offline.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any

from . import db as db_module
from .config import DEFAULT_SETTINGS
from .market import iso_now, now_cn
from .service import clean_settings, load_settings

PBKDF2_ITERATIONS = 240_000
SESSION_DAYS = 30
SESSION_TOUCH_SECONDS = 120
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-\u4e00-\u9fff]{2,32}$")
ROLES = {"admin", "user"}
USER_STATUSES = {"active", "disabled"}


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


def allow_registration() -> bool:
    return get_system_setting("allow_registration", "1") == "1"


def set_allow_registration(enabled: bool) -> bool:
    set_system_setting("allow_registration", "1" if enabled else "0")
    return bool(enabled)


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
    return {"needs_setup": total == 0, "has_users": total > 0, "allow_registration": allow, "user_count": total}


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


def register_user(username: Any, password: Any, display_name: Any = None, *, role: str | None = None, created_by: str | None = None) -> tuple[dict[str, Any], bool]:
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
        if not bootstrap and created_by is None and _get_system_setting_in(conn, "allow_registration", "1") != "1":
            raise AuthForbiddenError("管理员已关闭自助注册，请联系管理员创建账号。")
        if _user_row_by_username(conn, uname):
            raise AuthConflictError("该用户名已被使用，请换一个。")
        final_role = "admin" if bootstrap else (role if role in ROLES else "user")
        uid = "usr_" + uuid.uuid4().hex[:12]
        try:
            conn.execute(
                "INSERT INTO users(id,username,display_name,password_hash,role,status,created_at,updated_at,last_login_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (uid, uname, name, _hash_password(pwd), final_role, "active", now, now, now, created_by),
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
        sql += " ORDER BY CASE WHEN u.role='admin' THEN 0 ELSE 1 END, u.created_at ASC, u.rowid ASC"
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
    with db_module.write_conn() as conn:
        target = _user_row_by_id(conn, user_id)
        if not target:
            raise AuthNotFoundError("用户不存在。")
        is_self = target["id"] == actor.get("id")
        new_role = target["role"]
        new_status = target["status"]
        new_name = target["display_name"] or target["username"]
        if display_name is not None:
            new_name = _clean_display_name(display_name, target["username"])
        if role is not None:
            if role not in ROLES:
                raise AuthValidationError("角色只能是 admin 或 user。")
            if is_self and role != target["role"]:
                raise AuthForbiddenError("不能修改自己的管理员角色。")
            new_role = role
        if status is not None:
            if status not in USER_STATUSES:
                raise AuthValidationError("状态只能是 active 或 disabled。")
            if is_self and status != "active":
                raise AuthForbiddenError("不能停用当前登录的管理员账号。")
            new_status = status
        if target["role"] == "admin" and target["status"] == "active" and (new_role != "admin" or new_status != "active") and _active_admin_count(conn) <= 1:
            raise AuthForbiddenError("不能停用或降级最后一个启用中的管理员账号。")
        new_password_hash: str | None = None
        if password is not None:
            if is_self:
                raise AuthForbiddenError("修改自己的密码请使用“修改密码”功能。")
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
    with db_module.write_conn() as conn:
        target = _user_row_by_id(conn, user_id)
        if not target:
            raise AuthNotFoundError("用户不存在。")
        if target["id"] == actor.get("id"):
            raise AuthForbiddenError("不能删除当前登录的账号。")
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
            }
        )
    return out


def create_session(user_id: str, *, user_agent: str = "", ip: str = "") -> tuple[str, dict[str, Any]]:
    token = secrets.token_urlsafe(32)
    sid = "sess_" + uuid.uuid4().hex[:16]
    now = iso_now()
    expires = _now_plus(days=SESSION_DAYS)
    with db_module.write_conn() as conn:
        conn.execute("DELETE FROM user_sessions WHERE user_id=? AND (revoked_at IS NOT NULL OR expires_at<=?)", (user_id, now))
        conn.execute(
            "INSERT INTO user_sessions(id,user_id,token_hash,created_at,last_seen_at,expires_at,ip,user_agent) VALUES (?,?,?,?,?,?,?,?)",
            (sid, user_id, _token_hash(token), now, now, expires, str(ip or "")[:120], str(user_agent or "")[:400]),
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
            "SELECT s.*, u.username, u.display_name, u.role, u.status AS user_status, u.created_at AS user_created_at, u.updated_at AS user_updated_at, u.last_login_at "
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
    if stale:
        with db_module.write_conn() as conn:
            conn.execute("UPDATE user_sessions SET last_seen_at=? WHERE id=?", (now, row["id"]))
        row = dict(row)  # type: ignore[assignment]
        row["last_seen_at"] = now
    user = {
        "id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "role": row["role"],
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
            "SELECT s.*, u.username, u.display_name, u.role FROM user_sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.revoked_at IS NULL AND s.expires_at>? ORDER BY s.last_seen_at DESC, s.created_at DESC",
            (now,),
        ).fetchall()
    return [_session_public(r, current_session_id=current_session_id, with_user=True) for r in rows]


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
        active_sessions = int(conn.execute("SELECT COUNT(*) FROM user_sessions WHERE revoked_at IS NULL AND expires_at>?", (now,)).fetchone()[0])
        conversations_total = int(conn.execute("SELECT COUNT(*) FROM ai_conversations").fetchone()[0])
        messages_total = int(conn.execute("SELECT COUNT(*) FROM ai_messages").fetchone()[0])
        unowned = int(conn.execute("SELECT COUNT(*) FROM ai_conversations WHERE user_id IS NULL OR user_id=''").fetchone()[0])
    return {
        "users_total": users_total,
        "users_active": users_active,
        "users_disabled": users_disabled,
        "admins": admins,
        "active_sessions": active_sessions,
        "conversations_total": conversations_total,
        "messages_total": messages_total,
        "unowned_conversations": unowned,
    }

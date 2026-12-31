"""V3.10 open API bridge for qualified QMT users.

The bridge is a thin, opt-in layer on top of the existing QMT gateway
(``broker_service``).  It never connects to a broker by itself and never
fabricates fills: a broker-acknowledged order is only "submitted" until the
normal QMT sync mirrors real trades.

Security defaults (all must be satisfied before an external order/cancel):

* ``QUANTDESK_OPEN_BRIDGE=1`` enables the external ``/api/bridge/v1/*`` surface
  (default: off; key management and status endpoints always require a login).
* ``QUANTDESK_BRIDGE_TRADING=1`` enables the process-wide trading gate
  (default: off).
* The administrator's global kill switch must be on (default: on, can be turned
  off instantly via ``POST /api/admin/bridge/trading``).
* The user must have acknowledged the current risk disclaimer version and
  explicitly enabled ``bridge_settings.trading_enabled``.
* Every order must pass the bridge risk limits and the existing
  ``broker_service.submit_qmt_order`` checks.

API keys are random 256-bit secrets.  Only their SHA-256 hash and a display
prefix are stored; the plaintext is returned exactly once at creation/rotation.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import __version__
from . import accounts as acct
from . import auth
from . import broker_service
from . import db
from . import high_board
from .broker_qmt import qmt_runtime_status, qmt_unavailable_message
from .market import iso_now, now_cn

LOG = logging.getLogger("quantdesk.bridge")

BRIDGE_API_VERSION = "v1"
RISK_ACK_VERSION = "2026-12-31-v1"
RISK_DOCUMENT_PATH = "docs/RISK_DISCLAIMER.md"
RISK_SUMMARY = (
    "QuantDesk 仅为本地研究工具与向券商转交委托的执行中介，不构成投资建议、收益承诺或代客理财；"
    "历史回测不代表未来；数据可能延迟、错误或不完整；QMT 需券商批准，API 使用与程序化交易合规由用户自行确认；"
    "用户对全部委托、成交、费用、税费、损失与第三方后果自行负责；软件按“现状”提供，不保证可用性、无错误或成交，"
    "在法律允许范围内不承担因使用或无法使用产生的损失。"
)

SCOPES: tuple[str, ...] = ("read", "trade")
KEY_PREFIX = "qdb_"
MAX_ACTIVE_KEYS_PER_USER = 10
MAX_KEY_TTL_DAYS = 365
DEFAULT_KEY_TTL_DAYS = 30
IDEMPOTENCY_STALE_SECONDS = 180
_NO_STORE = {"Cache-Control": "no-store"}
_AUTH_FAIL_LIMIT = 30
_AUTH_FAIL_WINDOW_SECONDS = 60


class BridgeError(Exception):
    """HTTP-friendly error rendered as a stable JSON error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = str(code)
        self.message = str(message)
        self.status_code = int(status_code)
        self.details = details or {}
        self.headers = headers or {}


# ---------------------------------------------------------------------------
# Environment / risk disclaimer
# ---------------------------------------------------------------------------
def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def open_bridge_enabled() -> bool:
    """External ``/api/bridge/v1/*`` surface. Default: OFF."""

    return _env_flag("QUANTDESK_OPEN_BRIDGE", False)


def bridge_trading_env_enabled() -> bool:
    """Process-wide trading gate. Default: OFF."""

    return _env_flag("QUANTDESK_BRIDGE_TRADING", False)


def _trust_proxy() -> bool:
    return _env_flag("QUANTDESK_BRIDGE_TRUST_PROXY", False)


def _default_key_ttl_days() -> int:
    raw = os.environ.get("QUANTDESK_BRIDGE_KEY_DAYS", "")
    try:
        value = int(str(raw).strip()) if str(raw).strip() else DEFAULT_KEY_TTL_DAYS
    except ValueError:
        value = DEFAULT_KEY_TTL_DAYS
    return max(1, min(MAX_KEY_TTL_DAYS, value))


def _risk_info() -> dict[str, Any]:
    return {
        "version": RISK_ACK_VERSION,
        "summary": RISK_SUMMARY,
        "document": RISK_DOCUMENT_PATH,
        "ack_required": True,
        "ack_endpoint": "/api/bridge/trading/ack",
    }


def _disclaimer_block() -> dict[str, Any]:
    return {
        "version": RISK_ACK_VERSION,
        "summary": RISK_SUMMARY,
        "document": RISK_DOCUMENT_PATH,
        "broker_of_record": "以券商回报为准",
        "notice": (
            "软件仅为本地研究工具与执行中介，不构成投资建议、不保证成交或收益；"
            "委托、成交、费用、税费与损失由用户自行承担，最终状态以券商回报为准。"
        ),
    }


def _as_of() -> str:
    return iso_now()


def _qmt_runtime_summary() -> dict[str, Any]:
    """Safe runtime summary (no detected paths); an actual connect probe is a separate action."""

    try:
        rt = qmt_runtime_status()
    except Exception as exc:  # noqa: BLE001
        return {"installed": False, "version": None, "import_ok": False, "import_error": _safe_text(str(exc), 200), "terminal_detected": False, "ready_for_connection": False}
    return {
        "installed": bool(rt.get("installed")),
        "version": rt.get("version"),
        "import_ok": bool(rt.get("import_ok")),
        "import_error": _safe_text(rt.get("import_error") or "", 200),
        "terminal_detected": bool(rt.get("terminal_detected")),
        "ready_for_connection": bool(rt.get("ready_for_connection")),
    }


# ---------------------------------------------------------------------------
# Risk limits (configurable defaults, conservative)
# ---------------------------------------------------------------------------
_LIMIT_DEFAULTS: dict[str, float | int] = {
    "max_order_amount": 10000.0,
    "max_daily_orders": 10,
    "max_daily_amount": 50000.0,
    "max_position_pct": 25.0,
    "requests_per_minute": 120,
    "trade_requests_per_minute": 10,
    "sync_requests_per_minute": 6,
}
_INT_LIMITS = {"max_daily_orders", "requests_per_minute", "trade_requests_per_minute", "sync_requests_per_minute"}
_LIMIT_BOUNDS: dict[str, tuple[float, float]] = {
    "max_order_amount": (100.0, 10_000_000.0),
    "max_daily_orders": (1, 1000),
    "max_daily_amount": (100.0, 100_000_000.0),
    "max_position_pct": (1.0, 100.0),
    "requests_per_minute": (10, 6000),
    "trade_requests_per_minute": (1, 300),
    "sync_requests_per_minute": (1, 60),
}
_LIMIT_ENV: dict[str, str] = {
    "max_order_amount": "QUANTDESK_BRIDGE_MAX_ORDER_AMOUNT",
    "max_daily_orders": "QUANTDESK_BRIDGE_MAX_DAILY_ORDERS",
    "max_daily_amount": "QUANTDESK_BRIDGE_MAX_DAILY_AMOUNT",
    "max_position_pct": "QUANTDESK_BRIDGE_MAX_POSITION_PCT",
    "requests_per_minute": "QUANTDESK_BRIDGE_RPM",
    "trade_requests_per_minute": "QUANTDESK_BRIDGE_TRADE_RPM",
    "sync_requests_per_minute": "QUANTDESK_BRIDGE_SYNC_RPM",
}


def _limit_default(name: str) -> float | int:
    fallback = _LIMIT_DEFAULTS[name]
    raw = os.environ.get(_LIMIT_ENV[name], "").strip()
    if not raw:
        return fallback
    low, high = _LIMIT_BOUNDS[name]
    try:
        value: float | int = int(raw) if name in _INT_LIMITS else float(raw)
    except ValueError:
        return fallback
    if not math.isfinite(float(value)):
        return fallback
    return max(low, min(high, value))  # type: ignore[return-value]


def _stored_limit_overrides() -> dict[str, float | int]:
    raw = auth.get_system_setting("bridge_limits_json", "")
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(obj, dict):
        return {}
    out: dict[str, float | int] = {}
    for name in _LIMIT_DEFAULTS:
        if name not in obj:
            continue
        value = obj[name]
        if isinstance(value, bool):
            continue
        low, high = _LIMIT_BOUNDS[name]
        try:
            if name in _INT_LIMITS:
                if isinstance(value, float) and not value.is_integer():
                    continue
                number: float | int = int(value)
            else:
                number = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(float(number)) or number < low or number > high:
            continue
        out[name] = number
    return out


def get_limits() -> dict[str, float | int]:
    """Effective limits: admin runtime override > env default > built-in default."""

    overrides = _stored_limit_overrides()
    out: dict[str, float | int] = {}
    for name in _LIMIT_DEFAULTS:
        value = overrides.get(name, _limit_default(name))
        out[name] = int(value) if name in _INT_LIMITS else round(float(value), 2)
    return out


def _seconds_to_next_day() -> int:
    now = now_cn()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))


# ---------------------------------------------------------------------------
# Global kill switch + audit helpers
# ---------------------------------------------------------------------------
def global_trading_enabled() -> bool:
    """Administrator's emergency switch. Default: enabled (env gate still applies)."""

    return auth.get_system_setting("bridge_trading_global", "1") != "0"


def _audit_chain(event: str, account_id: str | None, payload: dict[str, Any]) -> None:
    try:
        with db.write_conn() as conn:
            db.audit(conn, event, account_id, payload)
    except Exception:  # noqa: BLE001
        LOG.exception("Bridge audit-chain write failed for %s", event)


def _record_api_audit(
    user_id: str | None,
    key_id: str | None,
    method: str,
    path: str,
    status: int | None,
    ip: str,
    detail: dict[str, Any] | None = None,
) -> None:
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO api_audit(ts,user_id,key_id,method,path,status,ip,detail_json) VALUES (?,?,?,?,?,?,?,?)",
            (iso_now(), user_id, key_id, str(method)[:10], str(path)[:240], status, str(ip)[:120], json.dumps(detail or {}, ensure_ascii=False, default=str)),
        )


def record_http_audit(request: Request, status_code: int) -> None:
    """Called from the main app middleware after every /api/bridge or /api/admin/bridge call."""

    path = request.url.path
    if not (path.startswith("/api/bridge/") or path.startswith("/api/admin/bridge/")):
        return
    if path == "/api/bridge/v1/health":
        return
    bridge_auth = getattr(request.state, "bridge_auth", None)
    user = getattr(request.state, "user", None)
    if isinstance(bridge_auth, dict) and bridge_auth.get("user") and bridge_auth.get("key"):
        user_id = bridge_auth["user"].get("id")
        key_id = bridge_auth["key"].get("id")
        scope = "external"
    elif isinstance(user, dict) and user.get("id"):
        user_id = user.get("id")
        key_id = None
        scope = "management"
    else:
        # Failed key auth / disabled bridge / unauthenticated management requests are
        # handled at their source (auth failures are recorded explicitly).
        return
    try:
        _record_api_audit(
            user_id,
            key_id,
            request.method,
            path,
            int(status_code),
            _client_ip(request),
            {"scope": scope},
        )
    except Exception:  # noqa: BLE001
        LOG.exception("API audit write failed")


# ---------------------------------------------------------------------------
# Hashing / redaction / request helpers
# ---------------------------------------------------------------------------
def _hash_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_WIN_PATH_RE = re.compile(r"(?i)(?:[a-z]:\\|\\\\)[^\s，。；;'\"<>|]+")
_UNIX_PATH_RE = re.compile(r"(?<![\w.])/(?:[^\s/，。；;'\"<>]+/)*[^\s/，。；;'\"<>]+")
_KEY_RE = re.compile(r"qdb_[A-Za-z0-9_\-]+")
_BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+")


def _safe_text(text: Any, limit: int = 300) -> str:
    """Redact key material, credentials, local paths and long account-like digit runs."""

    s = str(text or "")
    s = _KEY_RE.sub("qdb_***", s)
    s = _BEARER_RE.sub("Bearer ***", s)
    s = _WIN_PATH_RE.sub("<path>", s)
    s = _UNIX_PATH_RE.sub("<path>", s)
    s = re.sub(r"\d{7,}", "****", s)
    s = " ".join(s.split())
    return s[:limit]


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "bridge_request_id", None)
    if not rid:
        rid = "breq_" + uuid.uuid4().hex[:16]
        request.state.bridge_request_id = rid
    return str(rid)


def _client_ip(request: Request) -> str:
    """Use the socket peer by default. Only trust proxy headers when explicitly enabled."""

    if _trust_proxy():
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded[:120]
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf[:120]
    return str(request.client.host if request.client else "")[:120]


def _parse_json(raw: Any, fallback: Any) -> Any:
    try:
        value = json.loads(str(raw or ""))
    except (TypeError, ValueError):
        return fallback
    return value


def _parse_scopes(raw: Any) -> list[str]:
    arr = _parse_json(raw, [])
    if not isinstance(arr, list):
        return []
    return [scope for scope in SCOPES if scope in arr]


def _parse_allowed_ips(raw: Any) -> list[str]:
    arr = _parse_json(raw, [])
    if not isinstance(arr, list):
        return []
    return [str(x) for x in arr if str(x).strip()]


def _json_response(payload: dict[str, Any], status_code: int = 200, headers: dict[str, str] | None = None) -> JSONResponse:
    merged = dict(_NO_STORE)
    if headers:
        merged.update(headers)
    return JSONResponse(payload, status_code=status_code, headers=merged)


def _error_body(code: str, message: str, *, request_id: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": request_id,
        },
        "disclaimer": _disclaimer_block(),
        "as_of": _as_of(),
    }


def handle_bridge_error(request: Request, exc: BridgeError) -> JSONResponse:
    """Exception handler registered by main.py for BridgeError."""

    headers = dict(exc.headers or {})
    if exc.status_code == 401:
        headers.setdefault("WWW-Authenticate", "Bearer")
    return _json_response(
        _error_body(exc.code, exc.message, request_id=_request_id(request), details=exc.details),
        exc.status_code,
        headers,
    )


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Use the bridge error envelope for bridge paths, keep FastAPI's default elsewhere."""

    path = request.url.path
    if not (path.startswith("/api/bridge/") or path.startswith("/api/admin/bridge/")):
        return await request_validation_exception_handler(request, exc)
    errors = []
    for item in exc.errors()[:20]:
        errors.append(
            {
                "loc": [str(x) for x in (item.get("loc") or [])][:8],
                "msg": str(item.get("msg") or "")[:200],
                "type": str(item.get("type") or "")[:80],
            }
        )
    return _json_response(
        _error_body(
            "invalid_request",
            "请求参数校验失败：请检查字段类型、取值范围与必填项。",
            request_id=_request_id(request),
            details={"errors": errors},
        ),
        422,
    )


# ---------------------------------------------------------------------------
# In-process sliding-window rate limits
# ---------------------------------------------------------------------------
_RATE_LOCK = threading.Lock()
_RATE: dict[str, list[float]] = {}


def reset_rate_limits() -> None:
    """Clear the in-process rate buckets (used by tests and after config reloads)."""

    with _RATE_LOCK:
        _RATE.clear()


def _rate_prune(bucket: str, now: float, window: float) -> list[float]:
    recent = [t for t in _RATE.get(bucket, []) if now - t < window]
    _RATE[bucket] = recent
    return recent


def _rate_peek(bucket: str, limit: int, window: float) -> tuple[bool, int]:
    now = time.time()
    with _RATE_LOCK:
        recent = _rate_prune(bucket, now, window)
        if len(recent) >= limit:
            retry = max(1, int(window - (now - recent[0])) + 1)
            return False, retry
        return True, 0


def _rate_note(bucket: str, window: float) -> None:
    now = time.time()
    with _RATE_LOCK:
        recent = _rate_prune(bucket, now, window)
        recent.append(now)
        _RATE[bucket] = recent
        if len(_RATE) > 5000:
            for old in list(_RATE.keys())[:1000]:
                if old != bucket:
                    _RATE.pop(old, None)


def _rate_take(bucket: str, limit: int, window: float) -> tuple[bool, int]:
    now = time.time()
    with _RATE_LOCK:
        recent = _rate_prune(bucket, now, window)
        if len(recent) >= limit:
            retry = max(1, int(window - (now - recent[0])) + 1)
            _RATE[bucket] = recent
            return False, retry
        recent.append(now)
        _RATE[bucket] = recent
        if len(_RATE) > 5000:
            for old in list(_RATE.keys())[:1000]:
                if old != bucket:
                    _RATE.pop(old, None)
        return True, 0


# ---------------------------------------------------------------------------
# API keys
# ---------------------------------------------------------------------------
def _new_key_material() -> tuple[str, str, str]:
    key_id = "key_" + secrets.token_hex(8)
    secret = secrets.token_urlsafe(32)
    plaintext = f"{KEY_PREFIX}{key_id[4:]}_{secret}"
    prefix = plaintext[:12]
    return key_id, plaintext, prefix


def _key_status(row: Any, now: str | None = None) -> str:
    now = now or iso_now()
    if row["revoked_at"]:
        return "revoked"
    if str(row["expires_at"] or "") <= now:
        return "expired"
    return "active"


def _key_public(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "label": row["label"],
        "key_prefix": row["key_prefix"],
        "scopes": _parse_scopes(row["scopes_json"]),
        "allowed_ips": _parse_allowed_ips(row["allowed_ips_json"]),
        "expires_at": row["expires_at"],
        "created_at": row["created_at"],
        "revoked_at": row["revoked_at"],
        "rotated_at": row["rotated_at"],
        "last_used_at": row["last_used_at"],
        "last_used_ip": row["last_used_ip"] or "",
        "status": _key_status(row),
        "plaintext_available": False,
    }


def _clean_scopes(items: Any) -> list[str]:
    if items is None:
        items = ["read"]
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, (list, tuple)):
        raise BridgeError("invalid_scope", "scopes 必须是数组，仅支持 read / trade。", 400)
    chosen: set[str] = set()
    for item in items:
        value = str(item or "").strip().lower()
        if value not in SCOPES:
            raise BridgeError("invalid_scope", "scopes 仅支持 read（只读）与 trade（下单/撤单）。", 400)
        chosen.add(value)
    if not chosen:
        raise BridgeError("invalid_scope", "至少需要一个 scope（read 或 trade）。", 400)
    return [scope for scope in SCOPES if scope in chosen]


def _clean_allowed_ips(items: Any) -> list[str]:
    if items is None:
        return []
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, (list, tuple)):
        raise BridgeError("invalid_allowed_ip", "allowed_ips 必须是 IP/CIDR 字符串数组。", 400)
    out: list[str] = []
    for raw in items:
        s = str(raw or "").strip()
        if not s:
            continue
        if len(s) > 80:
            raise BridgeError("invalid_allowed_ip", "allowed_ips 条目过长。", 400)
        try:
            if "/" in s:
                s = str(ipaddress.ip_network(s, strict=False))
            else:
                s = str(ipaddress.ip_address(s))
        except ValueError as exc:
            raise BridgeError("invalid_allowed_ip", "allowed_ips 仅接受 IPv4/IPv6 地址或 CIDR，例如 127.0.0.1 或 10.0.0.0/8。", 400) from exc
        if s not in out:
            out.append(s)
    if len(out) > 20:
        raise BridgeError("invalid_allowed_ip", "每个 API Key 最多配置 20 个 allowed_ips 条目。", 400)
    return out


def _clean_label(label: Any) -> str:
    value = " ".join(str(label or "").split())[:64]
    return value or "未命名密钥"


def _expiry_from_days(days: int | None) -> tuple[str, int]:
    ttl = _default_key_ttl_days() if days is None else int(days)
    if ttl < 1 or ttl > MAX_KEY_TTL_DAYS:
        raise BridgeError("invalid_expiry", f"expires_in_days 需在 1–{MAX_KEY_TTL_DAYS} 天之间。", 400)
    expires = (now_cn() + timedelta(days=ttl)).isoformat(timespec="seconds")
    return expires, ttl


def create_api_key(
    user: dict[str, Any],
    *,
    label: str = "",
    scopes: Any = None,
    expires_in_days: int | None = None,
    allowed_ips: Any = None,
    ip: str = "",
) -> dict[str, Any]:
    uid = str(user["id"])
    clean_label = _clean_label(label)
    clean_scopes = _clean_scopes(scopes)
    ips = _clean_allowed_ips(allowed_ips)
    expires_at, ttl = _expiry_from_days(expires_in_days)
    now = iso_now()
    key_id, plaintext, prefix = _new_key_material()
    with db.write_conn() as conn:
        active = int(
            conn.execute(
                "SELECT COUNT(*) FROM api_keys WHERE user_id=? AND revoked_at IS NULL AND expires_at>?",
                (uid, now),
            ).fetchone()[0]
        )
        if active >= MAX_ACTIVE_KEYS_PER_USER:
            raise BridgeError("too_many_keys", f"每个账号最多同时拥有 {MAX_ACTIVE_KEYS_PER_USER} 个有效 API Key；请先吊销或轮换旧 Key。", 409)
        conn.execute(
            "INSERT INTO api_keys(id,user_id,label,key_prefix,key_hash,scopes_json,allowed_ips_json,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (key_id, uid, clean_label, prefix, _hash_key(plaintext), json.dumps(clean_scopes), json.dumps(ips), now, expires_at),
        )
        db.audit(
            conn,
            "bridge.key_created",
            None,
            {
                "user_id": uid,
                "key_id": key_id,
                "key_prefix": prefix,
                "label": clean_label,
                "scopes": clean_scopes,
                "expires_at": expires_at,
                "allowed_ips_count": len(ips),
                "ip": str(ip or "")[:120],
            },
        )
        row = conn.execute("SELECT * FROM api_keys WHERE id=?", (key_id,)).fetchone()
    key = _key_public(row)
    key["ttl_days"] = ttl
    return {"ok": True, "api_key": plaintext, "key": key, "warning": "明文 API Key 仅显示这一次，请立即保存在安全位置；服务器只保存 SHA-256 哈希与前缀，无法再次找回明文。"}


def list_api_keys(user_id: str) -> list[dict[str, Any]]:
    with db.read_conn() as conn:
        rows = conn.execute("SELECT * FROM api_keys WHERE user_id=? ORDER BY created_at DESC, id DESC", (user_id,)).fetchall()
    return [_key_public(r) for r in rows]


def _rotate_row(conn: sqlite3.Connection, row: Any, *, expires_at: str) -> str:
    _new_id, plaintext, prefix = _new_key_material()
    now = iso_now()
    conn.execute(
        "UPDATE api_keys SET key_prefix=?, key_hash=?, expires_at=?, last_used_at=NULL, last_used_ip='', rotated_at=?, revoked_at=NULL WHERE id=?",
        (prefix, _hash_key(plaintext), expires_at, now, row["id"]),
    )
    return plaintext


def rotate_api_key(user_id: str, key_id: str, *, expires_in_days: int | None = None, ip: str = "") -> dict[str, Any]:
    expires_at, ttl = _expiry_from_days(expires_in_days)
    with db.write_conn() as conn:
        row = conn.execute("SELECT * FROM api_keys WHERE id=? AND user_id=?", (key_id, user_id)).fetchone()
        if not row:
            raise BridgeError("key_not_found", "API Key 不存在或不属于当前账号。", 404)
        if row["revoked_at"]:
            raise BridgeError("key_revoked", "已吊销的 API Key 不能轮换；请创建新 Key。", 409)
        old_prefix = row["key_prefix"]
        plaintext = _rotate_row(conn, row, expires_at=expires_at)
        fresh = conn.execute("SELECT * FROM api_keys WHERE id=?", (key_id,)).fetchone()
        db.audit(
            conn,
            "bridge.key_rotated",
            None,
            {"user_id": user_id, "key_id": key_id, "old_prefix": old_prefix, "new_prefix": fresh["key_prefix"], "expires_at": expires_at, "ip": str(ip or "")[:120]},
        )
    key = _key_public(fresh)
    key["ttl_days"] = ttl
    return {"ok": True, "api_key": plaintext, "key": key, "warning": "轮换后旧 Key 立即失效；新明文仅显示这一次，请立即保存。"}


def revoke_api_key(user_id: str, key_id: str, *, ip: str = "") -> dict[str, Any]:
    now = iso_now()
    with db.write_conn() as conn:
        row = conn.execute("SELECT * FROM api_keys WHERE id=? AND user_id=?", (key_id, user_id)).fetchone()
        if not row:
            raise BridgeError("key_not_found", "API Key 不存在或不属于当前账号。", 404)
        already = bool(row["revoked_at"])
        if not already:
            conn.execute("UPDATE api_keys SET revoked_at=? WHERE id=?", (now, key_id))
            db.audit(
                conn,
                "bridge.key_revoked",
                None,
                {"user_id": user_id, "key_id": key_id, "key_prefix": row["key_prefix"], "by_admin": False, "ip": str(ip or "")[:120]},
            )
        fresh = conn.execute("SELECT * FROM api_keys WHERE id=?", (key_id,)).fetchone()
    return {"ok": True, "already_revoked": already, "key": _key_public(fresh), "message": "API Key 已吊销，立即失效。" if not already else "该 API Key 此前已吊销。"}


def admin_revoke_api_key(actor: dict[str, Any], key_id: str, *, ip: str = "") -> dict[str, Any]:
    now = iso_now()
    with db.write_conn() as conn:
        row = conn.execute(
            "SELECT k.*, u.username FROM api_keys k JOIN users u ON u.id=k.user_id WHERE k.id=?",
            (key_id,),
        ).fetchone()
        if not row:
            raise BridgeError("key_not_found", "API Key 不存在。", 404)
        already = bool(row["revoked_at"])
        if not already:
            conn.execute("UPDATE api_keys SET revoked_at=? WHERE id=?", (now, key_id))
            db.audit(
                conn,
                "bridge.key_revoked",
                None,
                {
                    "user_id": row["user_id"],
                    "actor_user_id": actor["id"],
                    "key_id": key_id,
                    "key_prefix": row["key_prefix"],
                    "by_admin": True,
                    "ip": str(ip or "")[:120],
                },
            )
        fresh = conn.execute("SELECT * FROM api_keys WHERE id=?", (key_id,)).fetchone()
    if not already:
        auth.log_admin_event(actor, "bridge.key_revoke", target_user={"id": row["user_id"], "username": row["username"]}, detail={"key_id": key_id, "key_prefix": row["key_prefix"]})
    return {"ok": True, "already_revoked": already, "key": _key_public(fresh), "message": "API Key 已吊销。" if not already else "该 API Key 此前已吊销。"}


def _ip_allowed(ip: str, allowed: list[str]) -> bool:
    if not allowed:
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip in allowed
    for entry in allowed:
        try:
            if "/" in entry:
                if addr in ipaddress.ip_network(entry, strict=False):
                    return True
            elif addr == ipaddress.ip_address(entry):
                return True
        except ValueError:
            if ip == entry:
                return True
    return False


# ---------------------------------------------------------------------------
# Authentication dependency
# ---------------------------------------------------------------------------
def _auth_failed(request: Request, ip: str, code: str, *, user_id: str | None = None, key_id: str | None = None, status: int = 401) -> None:
    try:
        _record_api_audit(user_id, key_id, request.method, request.url.path, status, ip, {"event": "auth_failed", "reason": code})
    except Exception:  # noqa: BLE001
        LOG.warning("Failed to record bridge auth failure")


def _extract_api_key(request: Request) -> tuple[str, str]:
    raw = request.headers.get("authorization", "").strip()
    bearer = raw[7:].strip() if raw.lower().startswith("bearer ") else ""
    xkey = request.headers.get("x-api-key", "").strip()
    if bearer and xkey and not hmac.compare_digest(bearer, xkey):
        return "", "conflicting_api_key_headers"
    return (bearer or xkey), ""


def _touch_last_used(row: Any, key_id: str, ip: str) -> None:
    try:
        cutoff = (now_cn() - timedelta(seconds=30)).isoformat(timespec="seconds")
        if row["last_used_at"] and str(row["last_used_at"]) >= cutoff:
            return
        with db.write_conn() as conn:
            conn.execute("UPDATE api_keys SET last_used_at=?, last_used_ip=? WHERE id=?", (iso_now(), ip, key_id))
    except Exception:  # noqa: BLE001
        LOG.warning("Failed to update API key last_used_at")


def _authenticate_request(request: Request, required_scope: str) -> dict[str, Any]:
    if not open_bridge_enabled():
        raise BridgeError(
            "bridge_disabled",
            "外部开放接口未启用：请由服务端管理员设置环境变量 QUANTDESK_OPEN_BRIDGE=1 并重启后再试；密钥管理仍可在登录后的界面使用。",
            403,
        )
    ip = _client_ip(request)
    allowed, retry = _rate_peek(f"authfail:{ip}", _AUTH_FAIL_LIMIT, _AUTH_FAIL_WINDOW_SECONDS)
    if not allowed:
        raise BridgeError(
            "rate_limited",
            "认证失败次数过多，请稍后再试。",
            429,
            headers={"Retry-After": str(retry)},
        )
    token, header_error = _extract_api_key(request)
    if header_error:
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, header_error)
        raise BridgeError(header_error, "Authorization: Bearer 与 X-API-Key 同时提供了不同的 Key，请只保留一个。", 401)
    if not token:
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, "missing_api_key")
        raise BridgeError("missing_api_key", "缺少 API Key：请使用 Authorization: Bearer <key> 或 X-API-Key: <key>。", 401)
    digest = _hash_key(token)
    with db.read_conn() as conn:
        row = conn.execute(
            "SELECT k.*, u.username, u.display_name, u.role, u.super_admin, u.status AS user_status "
            "FROM api_keys k JOIN users u ON u.id=k.user_id WHERE k.key_hash=?",
            (digest,),
        ).fetchone()
    if not row or not hmac.compare_digest(str(row["key_hash"]), digest):
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, "invalid_api_key")
        raise BridgeError("invalid_api_key", "API Key 无效。", 401)
    if row["revoked_at"]:
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, "api_key_revoked", user_id=row["user_id"], key_id=row["id"])
        raise BridgeError("api_key_revoked", "该 API Key 已被吊销。", 401)
    if str(row["expires_at"] or "") <= iso_now():
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, "api_key_expired", user_id=row["user_id"], key_id=row["id"])
        raise BridgeError("api_key_expired", "该 API Key 已过期，请轮换或创建新 Key。", 401)
    if row["user_status"] != "active":
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, "user_disabled", user_id=row["user_id"], key_id=row["id"])
        raise BridgeError("user_disabled", "该 API Key 所属账号已被停用。", 401)
    allowed_ips = _parse_allowed_ips(row["allowed_ips_json"])
    if not _ip_allowed(ip, allowed_ips):
        _rate_note(f"authfail:{ip}", _AUTH_FAIL_WINDOW_SECONDS)
        _auth_failed(request, ip, "ip_not_allowed", user_id=row["user_id"], key_id=row["id"], status=403)
        raise BridgeError("ip_not_allowed", "当前来源 IP 不在该 API Key 的 allowed_ips 白名单内。", 403)
    scopes = _parse_scopes(row["scopes_json"])
    user = {
        "id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "role": row["role"],
        "is_super": bool(row["super_admin"]),
        "status": row["user_status"],
    }
    key = {"id": row["id"], "prefix": row["key_prefix"], "label": row["label"], "scopes": scopes}
    ctx = {"user": user, "key": key, "ip": ip}
    request.state.bridge_auth = ctx
    _touch_last_used(row, row["id"], ip)
    limits = get_limits()
    ok, retry = _rate_take(f"key:{row['id']}", int(limits["requests_per_minute"]), 60.0)
    if not ok:
        raise BridgeError(
            "rate_limited",
            f"请求过于频繁：每个 API Key 最多 {int(limits['requests_per_minute'])} 次/分钟。",
            429,
            headers={"Retry-After": str(retry)},
        )
    if required_scope not in scopes:
        raise BridgeError(
            "insufficient_scope",
            f"该 API Key 缺少 {required_scope} 权限；read 用于查询/同步，trade 用于下单/撤单，请按最小权限原则创建独立 Key。",
            403,
            details={"required_scope": required_scope, "scopes": scopes},
        )
    return ctx


def require_scope(scope: str):
    def _dependency(request: Request) -> dict[str, Any]:
        return _authenticate_request(request, scope)

    return _dependency


def _take_trade_rate(ctx: dict[str, Any]) -> None:
    limits = get_limits()
    ok, retry = _rate_take(f"trade:{ctx['key']['id']}", int(limits["trade_requests_per_minute"]), 60.0)
    if not ok:
        raise BridgeError(
            "rate_limited",
            f"交易类请求过于频繁：每个 API Key 最多 {int(limits['trade_requests_per_minute'])} 次/分钟。",
            429,
            headers={"Retry-After": str(retry)},
        )


def _take_sync_rate(ctx: dict[str, Any]) -> None:
    limits = get_limits()
    ok, retry = _rate_take(f"sync:{ctx['key']['id']}", int(limits["sync_requests_per_minute"]), 60.0)
    if not ok:
        raise BridgeError(
            "rate_limited",
            f"同步请求过于频繁：每个 API Key 最多 {int(limits['sync_requests_per_minute'])} 次/分钟。",
            429,
            headers={"Retry-After": str(retry)},
        )


# ---------------------------------------------------------------------------
# Bridge settings + gates
# ---------------------------------------------------------------------------
def get_bridge_settings(user_id: str) -> dict[str, Any]:
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM bridge_settings WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {
            "user_id": user_id,
            "trading_enabled": False,
            "risk_ack_version": "",
            "risk_ack_at": None,
            "risk_ack_source": "",
            "risk_ack_ip": "",
            "updated_at": None,
        }
    data = dict(row)
    data["trading_enabled"] = bool(data.get("trading_enabled"))
    return data


def trading_gates(user_id: str) -> dict[str, Any]:
    settings = get_bridge_settings(user_id)
    open_api = open_bridge_enabled()
    env_trading = bridge_trading_env_enabled()
    global_on = global_trading_enabled()
    ack_ok = settings.get("risk_ack_version") == RISK_ACK_VERSION
    user_on = bool(settings.get("trading_enabled"))
    reasons: list[str] = []
    if not open_api:
        reasons.append("bridge_disabled")
    if not env_trading:
        reasons.append("bridge_trading_env_disabled")
    if not global_on:
        reasons.append("bridge_trading_kill_switch")
    if not user_on:
        reasons.append("trading_disabled")
    if not ack_ok:
        reasons.append("risk_ack_required")
    return {
        "allowed": bool(open_api and env_trading and global_on and user_on and ack_ok),
        "open_bridge": bool(open_api),
        "env_trading": bool(env_trading),
        "global_trading": bool(global_on),
        "user_trading_enabled": user_on,
        "risk_ack_current": ack_ok,
        "risk_ack_version": settings.get("risk_ack_version") or "",
        "risk_ack_at": settings.get("risk_ack_at"),
        "reasons": reasons,
    }


def _assert_trading_allowed(user_id: str) -> None:
    gates = trading_gates(user_id)
    if gates["allowed"]:
        return
    if not gates["open_bridge"]:
        raise BridgeError("bridge_disabled", "外部开放接口未启用（QUANTDESK_OPEN_BRIDGE 未开启）。", 403)
    if not gates["env_trading"]:
        raise BridgeError(
            "bridge_trading_env_disabled",
            "外部交易默认关闭：服务端未开启（需设置环境变量 QUANTDESK_BRIDGE_TRADING=1 并重启）。只读与同步接口仍可使用。",
            403,
        )
    if not gates["global_trading"]:
        raise BridgeError("bridge_trading_kill_switch", "管理员已启用全局交易熔断，外部委托与撤单暂停。", 403)
    if not gates["user_trading_enabled"]:
        raise BridgeError(
            "trading_disabled",
            "本账号的外部交易开关未开启：请先确认当前风险声明（/api/bridge/trading/ack）并显式启用（/api/bridge/trading/enable）。",
            403,
        )
    raise BridgeError(
        "risk_ack_required",
        f"请先确认当前版本风险声明（{RISK_ACK_VERSION}）后再启用外部交易。",
        403,
        details={"required_version": RISK_ACK_VERSION},
    )


def acknowledge_risk(user: dict[str, Any], ack_version: str, confirm: bool, *, ip: str = "", source: str = "session_api") -> dict[str, Any]:
    uid = str(user["id"])
    if not confirm:
        raise BridgeError("risk_ack_not_confirmed", "必须显式确认（confirm=true）已阅读并理解风险声明。", 400)
    if str(ack_version or "").strip() != RISK_ACK_VERSION:
        raise BridgeError(
            "risk_ack_version_mismatch",
            f"风险声明版本不匹配：当前版本为 {RISK_ACK_VERSION}；请重新阅读后按当前版本确认。",
            400,
            details={"current_version": RISK_ACK_VERSION},
        )
    now = iso_now()
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO bridge_settings(user_id,trading_enabled,risk_ack_version,risk_ack_at,risk_ack_source,risk_ack_ip,updated_at) "
            "VALUES (?,0,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET risk_ack_version=excluded.risk_ack_version, risk_ack_at=excluded.risk_ack_at, risk_ack_source=excluded.risk_ack_source, risk_ack_ip=excluded.risk_ack_ip, updated_at=excluded.updated_at",
            (uid, RISK_ACK_VERSION, now, str(source)[:40], str(ip)[:120], now),
        )
        db.audit(
            conn,
            "bridge.risk_ack",
            None,
            {"user_id": uid, "ack_version": RISK_ACK_VERSION, "ack_at": now, "source": str(source)[:40], "ip": str(ip)[:120]},
        )
    return {"ok": True, "ack_version": RISK_ACK_VERSION, "ack_at": now, "message": "已记录风险知情确认；外部交易仍需显式开启，且受服务端/管理员/个人多层开关约束。"}


def set_user_trading(user: dict[str, Any], enabled: bool, *, ip: str = "") -> dict[str, Any]:
    uid = str(user["id"])
    now = iso_now()
    if enabled:
        settings = get_bridge_settings(uid)
        if settings.get("risk_ack_version") != RISK_ACK_VERSION:
            raise BridgeError(
                "risk_ack_required",
                f"开启外部交易前必须确认当前版本风险声明（{RISK_ACK_VERSION}）。",
                403,
                details={"required_version": RISK_ACK_VERSION},
            )
    with db.write_conn() as conn:
        if enabled:
            conn.execute(
                "INSERT INTO bridge_settings(user_id,trading_enabled,risk_ack_version,risk_ack_source,updated_at) VALUES (?,1,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET trading_enabled=1, updated_at=excluded.updated_at",
                (uid, RISK_ACK_VERSION, "session_api", now),
            )
        else:
            conn.execute(
                "INSERT INTO bridge_settings(user_id,trading_enabled,updated_at) VALUES (?,0,?) "
                "ON CONFLICT(user_id) DO UPDATE SET trading_enabled=0, updated_at=excluded.updated_at",
                (uid, now),
            )
        db.audit(
            conn,
            "bridge.trading_enabled" if enabled else "bridge.trading_disabled",
            None,
            {"user_id": uid, "enabled": bool(enabled), "ip": str(ip)[:120], "at": now},
        )
    gates = trading_gates(uid)
    return {
        "ok": True,
        "trading_enabled": bool(enabled),
        "effective": gates["allowed"],
        "block_reasons": gates["reasons"],
        "message": "已开启本账号的外部交易开关；仍需服务端与管理员开关均开启后才会生效。" if enabled else "已一键停用本账号的外部交易；后续下单与撤单请求将被拒绝。",
    }


def set_global_trading(actor: dict[str, Any], enabled: bool) -> dict[str, Any]:
    if not actor or actor.get("role") != "admin":
        raise BridgeError("admin_required", "需要管理员权限。", 403)
    now = iso_now()
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO system_settings(key,value,updated_at) VALUES ('bridge_trading_global',?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            ("1" if enabled else "0", now),
        )
        db.audit(
            conn,
            "bridge.global_trading_enabled" if enabled else "bridge.global_trading_disabled",
            None,
            {"actor_user_id": actor["id"], "enabled": bool(enabled), "at": now},
        )
    auth.log_admin_event(actor, "bridge.global_trading", detail={"enabled": bool(enabled)})
    return {
        "ok": True,
        "global_trading_enabled": bool(enabled),
        "env_trading_enabled": bridge_trading_env_enabled(),
        "open_bridge_enabled": open_bridge_enabled(),
        "effective_process_trading": bool(enabled and bridge_trading_env_enabled() and open_bridge_enabled()),
        "message": "全局交易已恢复；各用户仍需自身风险确认与开关。" if enabled else "全局交易熔断已启用：所有外部下单与撤单立即被拒绝；已存在的券商委托请到 QMT/QuantDesk 界面处理。",
    }


def update_limits(actor: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    if not actor or actor.get("role") != "admin":
        raise BridgeError("admin_required", "需要管理员权限。", 403)
    clean: dict[str, float | int] = {}
    for name, value in fields.items():
        if value is None:
            continue
        if name not in _LIMIT_DEFAULTS:
            raise BridgeError("invalid_limit", f"未知的风险限制字段：{name}", 400)
        if isinstance(value, bool):
            raise BridgeError("invalid_limit", f"{name} 必须是数字。", 400)
        low, high = _LIMIT_BOUNDS[name]
        try:
            if name in _INT_LIMITS:
                if isinstance(value, float) and not value.is_integer():
                    raise ValueError("not an integer")
                number: float | int = int(value)
            else:
                number = float(value)
        except (TypeError, ValueError) as exc:
            raise BridgeError("invalid_limit", f"{name} 必须是数字。", 400) from exc
        if not math.isfinite(float(number)) or number < low or number > high:
            raise BridgeError("invalid_limit", f"{name} 需在 {low}–{high} 之间。", 400)
        clean[name] = number
    if not clean:
        raise BridgeError("invalid_limit", "请至少提供一项风险限制字段。", 400)
    before = _stored_limit_overrides()
    merged = {**before, **clean}
    with db.write_conn() as conn:
        conn.execute(
            "INSERT INTO system_settings(key,value,updated_at) VALUES ('bridge_limits_json',?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (json.dumps(merged, ensure_ascii=False, sort_keys=True), iso_now()),
        )
        db.audit(
            conn,
            "bridge.limits_updated",
            None,
            {"actor_user_id": actor["id"], "before": before, "after": merged},
        )
    auth.log_admin_event(actor, "bridge.limits_update", detail={"before": before, "after": merged})
    return {"ok": True, "limits": get_limits()}


# ---------------------------------------------------------------------------
# Account ownership + sanitised views
# ---------------------------------------------------------------------------
def _account_row(account_id: str) -> sqlite3.Row | None:
    with db.read_conn() as conn:
        return conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()


def _binding_for(account_id: str) -> sqlite3.Row | None:
    with db.read_conn() as conn:
        return conn.execute("SELECT * FROM bridge_accounts WHERE account_id=?", (account_id,)).fetchone()


def _owned_account_row(user_id: str, account_id: str) -> dict[str, Any]:
    with db.read_conn() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        binding = conn.execute("SELECT * FROM bridge_accounts WHERE account_id=?", (account_id,)).fetchone()
    if not row:
        raise BridgeError("account_not_found", "账户不存在或尚未绑定到当前 API Key 所属用户。", 404)
    if not binding or binding["user_id"] != user_id:
        raise BridgeError("account_not_owned", "该账户未绑定到当前 API Key 所属用户，禁止访问。", 403)
    if row["account_type"] != "qmt_real":
        raise BridgeError("account_type_not_allowed", "开放接口仅允许已绑定的 QMT 实盘账户（qmt_real），不支持 manual_live/paper/sim。", 403)
    return dict(row)


def _owned_order_row(user_id: str, order_id: str) -> dict[str, Any]:
    with db.read_conn() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not order:
            raise BridgeError("order_not_found", "订单不存在。", 404)
        binding = conn.execute("SELECT * FROM bridge_accounts WHERE account_id=?", (order["account_id"],)).fetchone()
        account = conn.execute("SELECT account_type FROM accounts WHERE id=?", (order["account_id"],)).fetchone()
    if not binding or binding["user_id"] != user_id:
        raise BridgeError("order_not_owned", "该订单不属于当前 API Key 所属用户的已绑定账户，禁止操作。", 403)
    if not account or account["account_type"] != "qmt_real":
        raise BridgeError("account_type_not_allowed", "开放接口仅允许 QMT 实盘账户订单。", 403)
    return dict(order)


def _mask_account(acc: dict[str, Any]) -> str:
    raw = str((acc.get("qmt") or {}).get("broker_account_masked") or acc.get("account_no_masked") or "")
    tail = re.sub(r"\D", "", raw)[-4:]
    return ("****" + tail) if tail else "****"


def _source_label(source: Any) -> str:
    src = str(source or "")
    if src == "bridge_api":
        return "开放 API 委托"
    return acct.SOURCE_LABEL.get(src, src)


def _plan_of(order: dict[str, Any]) -> dict[str, Any]:
    plan = _parse_json(order.get("plan_json"), {})
    return plan if isinstance(plan, dict) else {}


def _sanitize_order(order: dict[str, Any]) -> dict[str, Any]:
    plan = _plan_of(order)
    status = str(order.get("status") or "")
    return {
        "id": order.get("id"),
        "client_order_id": plan.get("client_order_id") or None,
        "account_id": order.get("account_id"),
        "symbol": order.get("symbol"),
        "name": order.get("name"),
        "side": order.get("side"),
        "side_label": acct.SIDE_LABEL.get(order.get("side"), order.get("side")),
        "order_type": order.get("order_type"),
        "price": order.get("price"),
        "shares": order.get("shares"),
        "filled_shares": int(order.get("filled_shares") or 0),
        "filled_price": order.get("filled_price"),
        "status": status,
        "status_label": acct.ORDER_STATUS_LABEL.get(status, status),
        "source": order.get("source"),
        "source_label": _source_label(order.get("source")),
        "reason": _safe_text(order.get("reason") or "", 200),
        "created_at": order.get("created_at"),
        "updated_at": order.get("updated_at"),
        "filled_at": order.get("filled_at"),
        "broker_order_id": None if order.get("broker_order_id") is None else str(order.get("broker_order_id")),
        "has_error": bool(order.get("error")),
    }


def _sanitize_broker_order(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "broker_order_id": str(row.get("broker_order_id") or ""),
        "symbol": row.get("symbol"),
        "side": row.get("side"),
        "order_volume": int(row.get("order_volume") or 0),
        "traded_volume": int(row.get("traded_volume") or 0),
        "price": row.get("price"),
        "traded_price": row.get("traded_price"),
        "order_status": row.get("order_status"),
        "status_label": row.get("status_label") or "",
        "status_msg": _safe_text(row.get("status_msg") or "", 160),
        "order_remark": _safe_text(row.get("order_remark") or "", 80),
        "order_sysid": _safe_text(row.get("order_sysid") or "", 80),
        "fetched_at": row.get("fetched_at"),
    }


def _sanitize_fill(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "order_id": row.get("order_id"),
        "symbol": row.get("symbol"),
        "side": row.get("side"),
        "side_label": acct.SIDE_LABEL.get(row.get("side"), row.get("side")),
        "price": row.get("price"),
        "shares": row.get("shares"),
        "amount": row.get("amount"),
        "commission": row.get("commission"),
        "transfer_fee": row.get("transfer_fee"),
        "stamp_duty": row.get("stamp_duty"),
        "total_fee": row.get("total_fee"),
        "realized_pnl": row.get("realized_pnl"),
        "trade_date": row.get("trade_date"),
        "executed_at": row.get("executed_at"),
        "broker_fill_id": _safe_text(row.get("broker_fill_id") or "", 80) or None,
    }


def _sanitize_broker_trade(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "broker_trade_id": _safe_text(row.get("broker_trade_id") or "", 80),
        "broker_order_id": _safe_text(row.get("broker_order_id") or "", 80),
        "symbol": row.get("symbol"),
        "side": row.get("side"),
        "volume": row.get("volume"),
        "price": row.get("price"),
        "amount": row.get("amount"),
        "traded_time": row.get("traded_time"),
        "fetched_at": row.get("fetched_at"),
    }


def _sanitized_account(account_id: str, *, full: bool = True) -> dict[str, Any]:
    acc = acct.get_account(account_id)
    sync = acc.get("broker_sync") or {}
    if sync.get("last_error"):
        sync_status = "error"
    elif sync.get("fetched_at") and sync.get("connected"):
        sync_status = "connected"
    elif sync.get("fetched_at"):
        sync_status = "synced"
    elif sync.get("last_attempt_at"):
        sync_status = "failed"
    else:
        sync_status = "never_synced"
    positions = acc.get("positions") or []
    out: dict[str, Any] = {
        "id": acc.get("id"),
        "name": acc.get("name"),
        "broker": acc.get("broker"),
        "account_type": acc.get("account_type"),
        "account_type_label": acc.get("account_type_label"),
        "broker_account_masked": _mask_account(acc),
        "currency": "CNY",
        "cash": acc.get("cash"),
        "available_cash": acc.get("available_cash", acc.get("cash")),
        "frozen_cash": acc.get("frozen_cash", 0.0),
        "market_value": acc.get("market_value"),
        "holdings_cost": acc.get("holdings_cost"),
        "equity": acc.get("equity"),
        "total_pnl": acc.get("total_pnl"),
        "total_return_pct": acc.get("total_return_pct"),
        "positions_count": len(positions),
        "pending_orders": int(acc.get("pending_orders") or 0),
        "broker_sync": {
            "status": sync_status,
            "connected": bool(sync.get("connected")),
            "has_successful_sync": bool(sync.get("fetched_at")),
            "last_success_at": sync.get("last_success_at"),
            "last_attempt_at": sync.get("last_attempt_at"),
            "last_sync_at": sync.get("fetched_at"),
            "last_error_present": bool(sync.get("last_error")),
        },
    }
    if full:
        out["positions"] = [
            {
                "symbol": p.get("symbol"),
                "code": p.get("code"),
                "name": p.get("name"),
                "shares": p.get("shares"),
                "available_shares": p.get("available_shares"),
                "avg_cost": p.get("avg_cost"),
                "last_price": p.get("last_price"),
                "market_value": p.get("market_value"),
                "unrealized_pnl": p.get("unrealized_pnl"),
                "unrealized_pnl_pct": p.get("unrealized_pnl_pct"),
                "real_position": bool(p.get("real_position")),
            }
            for p in positions
        ]
        out["orders"] = [_sanitize_order(o) for o in (acc.get("orders") or [])]
        out["fills"] = [_sanitize_fill(f) for f in (acc.get("fills") or [])]
        out["broker_orders"] = [_sanitize_broker_order(o) for o in (acc.get("broker_orders") or [])]
        out["broker_trades"] = [_sanitize_broker_trade(t) for t in (acc.get("broker_trades") or [])]
    return out


def _bound_accounts(user_id: str) -> list[dict[str, Any]]:
    with db.read_conn() as conn:
        rows = conn.execute(
            "SELECT a.id, a.name, a.broker, a.account_type, a.account_no_masked, a.meta_json, b.bound_at, b.bound_by "
            "FROM bridge_accounts b JOIN accounts a ON a.id=b.account_id WHERE b.user_id=? AND a.account_type='qmt_real' ORDER BY a.created_at ASC",
            (user_id,),
        ).fetchall()
    out = []
    for row in rows:
        d = dict(row)
        meta = _parse_json(d.pop("meta_json", "{}"), {})
        qmt = (meta or {}).get("qmt") if isinstance(meta, dict) else {}
        raw = str((qmt or {}).get("account_id") or "")
        d["broker_account_masked"] = ("****" + raw[-4:]) if len(raw) >= 4 else "****"
        d.pop("account_no_masked", None)
        out.append(d)
    return out


def bind_account(actor: dict[str, Any], account_id: str, user_id: str | None) -> dict[str, Any]:
    if not actor or actor.get("role") != "admin":
        raise BridgeError("admin_required", "需要管理员权限。", 403)
    now = iso_now()
    target_username = ""
    with db.write_conn() as conn:
        account = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not account:
            raise BridgeError("account_not_found", "账户不存在。", 404)
        old = conn.execute("SELECT user_id FROM bridge_accounts WHERE account_id=?", (account_id,)).fetchone()
        previous = old["user_id"] if old else None
        if user_id is None:
            if old:
                conn.execute("DELETE FROM bridge_accounts WHERE account_id=?", (account_id,))
            event = "bridge.account_unbound"
            payload = {"actor_user_id": actor["id"], "account_id": account_id, "previous_user_id": previous, "at": now}
        else:
            if account["account_type"] != "qmt_real":
                raise BridgeError("account_type_not_allowed", "仅 QMT 实盘账户（qmt_real）可绑定到开放接口；manual_live/paper/sim 一律禁止。", 400)
            target = conn.execute("SELECT id, username, status FROM users WHERE id=?", (user_id,)).fetchone()
            if not target:
                raise BridgeError("user_not_found", "目标用户不存在。", 404)
            if target["status"] != "active":
                raise BridgeError("user_disabled", "不能把 QMT 账户绑定到已停用用户。", 400)
            target_username = target["username"]
            conn.execute(
                "INSERT INTO bridge_accounts(account_id,user_id,bound_by,bound_at) VALUES (?,?,?,?) "
                "ON CONFLICT(account_id) DO UPDATE SET user_id=excluded.user_id, bound_by=excluded.bound_by, bound_at=excluded.bound_at",
                (account_id, user_id, actor["id"], now),
            )
            event = "bridge.account_bound"
            payload = {"actor_user_id": actor["id"], "account_id": account_id, "user_id": user_id, "previous_user_id": previous, "at": now}
        db.audit(conn, event, account_id, payload)
    auth.log_admin_event(actor, event, target_user={"id": user_id, "username": target_username} if user_id else None, detail=payload)
    return {
        "ok": True,
        "account_id": account_id,
        "bound_user_id": user_id,
        "bound_username": target_username,
        "previous_user_id": previous,
        "message": "账户已绑定到该用户；只有该用户的 API Key 可访问此 QMT 账户。" if user_id else "账户已解除绑定，所有开放 API Key 均无法再访问该账户。",
    }


# ---------------------------------------------------------------------------
# Order validation
# ---------------------------------------------------------------------------
_OPEN_ORDER_STATUSES = ("pending_manual", "pending_submit", "submitting", "submitted", "partial", "unknown")
_CANCELABLE_STATUSES = {"submitted", "partial", "pending_submit", "unknown"}
_ORDER_LOCK = threading.Lock()


def _normalize_symbol(raw: str) -> str:
    s = str(raw or "").strip().lower()
    if re.fullmatch(r"\d{6}\.(sh|sz)", s):
        code, market = s.split(".", 1)
        return market + code
    if len(s) == 6 and s.isdigit():
        if s.startswith(("6", "5")):
            return "sh" + s
        if s.startswith(("0", "3", "1")):
            return "sz" + s
    if len(s) == 8 and s[:2] in {"sh", "sz"} and s[2:].isdigit():
        return s
    raise BridgeError(
        "invalid_symbol",
        "证券代码仅支持沪深交易所 6 位代码或 sh/sz 前缀代码（如 600000、000001、sh600000、000001.SZ）；不支持北交所、B股、港股通、可转债。",
        400,
    )


def _lookup_name(symbol: str, snapshot: dict[str, Any] | None = None) -> str:
    for p in (snapshot or {}).get("positions", []) or []:
        if p.get("symbol") == symbol and p.get("name"):
            return str(p["name"])[:40]
    try:
        from .service import get_service

        cache = get_service().cache or {}
        for row in cache.get("universe", []) or []:
            if row.get("symbol") == symbol and row.get("name"):
                return str(row["name"])[:40]
    except Exception:  # noqa: BLE001
        pass
    return symbol


def _market_buy_block(symbol: str) -> str:
    """Mirror the existing web order guard when a market snapshot is available."""

    try:
        from .service import get_service

        cache = get_service().cache or {}
        row = next((x for x in cache.get("universe", []) or [] if x.get("symbol") == symbol), None)
        if row:
            reason = str(row.get("reason") or "")
            if any(key in reason for key in ("停牌", "ST", "新股", "涨停", "跌停")):
                return reason
    except Exception:  # noqa: BLE001
        pass
    return ""


def _pending_buy_value(account_id: str, symbol: str) -> float:
    placeholders = ",".join("?" for _ in _OPEN_ORDER_STATUSES)
    with db.read_conn() as conn:
        rows = conn.execute(
            f"SELECT symbol, shares, filled_shares, price FROM orders WHERE account_id=? AND side='buy' AND status IN ({placeholders})",
            (account_id, *_OPEN_ORDER_STATUSES),
        ).fetchall()
    total = 0.0
    for row in rows:
        if row["symbol"] != symbol:
            continue
        remaining = max(0, int(row["shares"] or 0) - int(row["filled_shares"] or 0))
        total += remaining * float(row["price"] or 0)
    return round(total, 2)


def _usage_today(user_id: str) -> dict[str, Any]:
    start = now_cn().date().isoformat() + "T00:00:00"
    with db.read_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(amount),0) AS amount FROM bridge_idempotency WHERE user_id=? AND created_at>=?",
            (user_id, start),
        ).fetchone()
    return {"orders": int(row["n"] or 0), "amount": round(float(row["amount"] or 0), 2)}


def _order_request_hash(norm: dict[str, Any]) -> str:
    canonical = {
        "account_id": norm["account_id"],
        "symbol": norm["symbol"],
        "side": norm["side"],
        "shares": norm["shares"],
        "price": norm["price"],
        "order_type": norm["order_type"],
        "reason": norm["reason"],
        "dry_run": bool(norm["dry_run"]),
    }
    return _hash_text(json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _normalize_order(payload: "BridgeOrderRequest") -> dict[str, Any]:
    if str(payload.order_type) != "LIMIT":
        raise BridgeError("invalid_order", "仅支持 LIMIT 限价委托；市价单请使用券商官方终端。", 400)
    side = str(payload.side).lower()
    if side not in {"buy", "sell"}:
        raise BridgeError("invalid_order", "side 仅支持 buy 或 sell。", 400)
    shares = payload.shares
    if isinstance(shares, bool) or not isinstance(shares, int) or shares <= 0:
        raise BridgeError("invalid_order", "shares 必须是正整数。", 400)
    price = round(float(payload.price), 3)
    if not math.isfinite(price) or price <= 0 or price > 1_000_000:
        raise BridgeError("invalid_order", "price 必须在 0–1,000,000 之间。", 400)
    return {
        "client_order_id": str(payload.client_order_id),
        "account_id": str(payload.account_id),
        "symbol": _normalize_symbol(payload.symbol),
        "side": side,
        "shares": int(shares),
        "price": price,
        "order_type": "LIMIT",
        "reason": str(payload.reason or "").strip()[:200],
        "dry_run": bool(payload.dry_run),
    }


def _validate_order(account_row: dict[str, Any], user_id: str, norm: dict[str, Any], limits: dict[str, Any]) -> dict[str, Any]:
    """Mirror broker_service.submit_qmt_order pre-trade checks plus bridge-only limits.

    Used by dry_run and as a pre-check. Real submissions still call
    broker_service.submit_qmt_order, which re-validates authoritatively.
    """

    account_id = norm["account_id"]
    symbol = norm["symbol"]
    side = norm["side"]
    shares = norm["shares"]
    price = norm["price"]
    meta = _parse_json(account_row.get("meta_json"), {})
    qmt_cfg = (meta or {}).get("qmt") if isinstance(meta, dict) else {}
    if not isinstance(qmt_cfg, dict) or not qmt_cfg.get("account_id") or not qmt_cfg.get("qmt_path"):
        raise BridgeError("account_config_invalid", "QMT 实盘账户配置缺失（资金账号或终端目录未配置），请先在本机 QuantDesk 重新登记。", 409)
    snap = acct.get_account(account_id)
    sync = snap.get("broker_sync") or {}
    if not sync.get("fetched_at"):
        raise BridgeError(
            "account_not_synced",
            "尚未成功同步券商资产/持仓：请先调用 POST /api/bridge/v1/accounts/{account_id}/sync（或界面“同步券商”），确认真实资金与可卖数量后再下单。",
            409,
        )
    board_lot, _step, board = acct._lot_rule(symbol)
    if symbol.startswith("sh688"):
        if shares < 200 or (shares - 200) % 1 != 0:
            raise BridgeError("invalid_lot_size", "科创板买入至少 200 股，之后可按 1 股递增；请核对委托股数。", 400)
    elif shares < board_lot or shares % board_lot != 0:
        raise BridgeError("invalid_lot_size", f"{board} 委托股数需为 {board_lot} 股的整数倍。", 400)
    amount = shares * price
    if amount > float(limits["max_order_amount"]) + 1e-9:
        raise BridgeError(
            "risk_max_order_amount",
            f"单笔委托金额 ¥{amount:,.2f} 超过开放接口单笔上限 ¥{float(limits['max_order_amount']):,.2f}；可调低股数/价格，或由管理员调整风险限制。",
            400,
            details={"amount": round(amount, 2), "limit": limits["max_order_amount"]},
        )
    usage = _usage_today(user_id)
    if usage["orders"] >= int(limits["max_daily_orders"]):
        raise BridgeError(
            "risk_daily_order_limit",
            f"今日开放接口委托次数已达上限（{int(limits['max_daily_orders'])} 笔）；请明日再试或由管理员调整限制。",
            429,
            details={"orders_today": usage["orders"], "limit": limits["max_daily_orders"]},
            headers={"Retry-After": str(_seconds_to_next_day())},
        )
    if usage["amount"] + amount > float(limits["max_daily_amount"]) + 0.01:
        raise BridgeError(
            "risk_daily_amount_limit",
            f"今日开放接口委托金额将达 ¥{usage['amount'] + amount:,.2f}，超过单日上限 ¥{float(limits['max_daily_amount']):,.2f}。",
            429,
            details={"used_today": usage["amount"], "this_order": round(amount, 2), "limit": limits["max_daily_amount"]},
            headers={"Retry-After": str(_seconds_to_next_day())},
        )
    equity = float(snap.get("equity") or 0)
    risk_info: dict[str, Any] = {
        "amount": round(amount, 2),
        "equity": round(equity, 2),
        "orders_used_today": usage["orders"],
        "amount_used_today": usage["amount"],
    }
    if side == "buy":
        block = _market_buy_block(symbol)
        if block:
            raise BridgeError("risk_market_status", f"风控拒绝买入：该标的当前市场状态为「{block}」。", 400)
        fee = acct.calc_fees("buy", amount)
        avail = float(snap.get("available_cash") or 0)
        risk_info.update({"estimated_fee": fee["total"], "available_cash": round(avail, 2)})
        if amount + fee["total"] > avail + 0.01:
            raise BridgeError(
                "risk_insufficient_funds",
                f"券商可用资金不足：需约 ¥{amount + fee['total']:,.2f}（含估算费用 ¥{fee['total']:,.2f}），券商同步可用 ¥{avail:,.2f}。",
                400,
                details={"required": round(amount + fee["total"], 2), "available_cash": round(avail, 2), "estimated_fee": fee["total"]},
            )
        existing = next((float(p.get("market_value") or 0) for p in snap.get("positions", []) if p.get("symbol") == symbol), 0.0)
        pending_buy = _pending_buy_value(account_id, symbol)
        bridge_cap = equity * float(limits["max_position_pct"]) / 100.0
        risk_info.update(
            {
                "existing_position_value": round(existing, 2),
                "pending_buy_value": pending_buy,
                "max_position_pct": float(limits["max_position_pct"]),
                "max_position_value": round(bridge_cap, 2),
            }
        )
        if bridge_cap > 0 and existing + pending_buy + amount > bridge_cap + 0.01:
            raise BridgeError(
                "risk_position_concentration",
                f"超过开放接口单票集中度上限 {float(limits['max_position_pct']):.0f}%：该票持仓约 ¥{existing:,.2f} + 在途买入约 ¥{pending_buy:,.2f} + 本单 ¥{amount:,.2f} > 上限约 ¥{bridge_cap:,.2f}。",
                400,
                details={"existing": round(existing, 2), "pending_buy": pending_buy, "this_order": round(amount, 2), "limit_value": round(bridge_cap, 2), "limit_pct": float(limits["max_position_pct"])},
            )
        account_cap_pct = float((snap.get("automation") or {}).get("max_position_pct") or 25.0)
        account_cap = equity * account_cap_pct / 100.0
        if account_cap > 0 and existing + amount > account_cap + 0.01:
            raise BridgeError(
                "risk_account_position_cap",
                f"超过账户单票上限 {account_cap_pct:.0f}%（券商账户自动规则）：该票现有约 ¥{existing:,.2f} + 本单 ¥{amount:,.2f} > 上限约 ¥{account_cap:,.2f}。",
                400,
                details={"existing": round(existing, 2), "this_order": round(amount, 2), "limit_value": round(account_cap, 2), "limit_pct": account_cap_pct},
            )
    else:
        pos = next((p for p in snap.get("positions", []) if p.get("symbol") == symbol), None)
        available = int((pos or {}).get("available_shares") or 0)
        risk_info["available_to_sell"] = available
        if not pos or shares > available:
            raise BridgeError(
                "risk_insufficient_position",
                f"券商可卖数量不足：当前可卖 {available} 股（以券商同步的真实可用数量为准，T+1 当日买入不可卖）。",
                400,
                details={"available_to_sell": available, "requested": shares},
            )
    return risk_info


# ---------------------------------------------------------------------------
# Idempotency + QMT submission
# ---------------------------------------------------------------------------
def _read_idempotency(user_id: str, client_order_id: str) -> dict[str, Any] | None:
    with db.read_conn() as conn:
        row = conn.execute(
            "SELECT * FROM bridge_idempotency WHERE user_id=? AND client_order_id=?",
            (user_id, client_order_id),
        ).fetchone()
    return dict(row) if row else None


def _idempotency_replay_body(row: dict[str, Any]) -> dict[str, Any]:
    body = _parse_json(row.get("response_json"), {})
    if not isinstance(body, dict):
        body = {}
    body["idempotent_replay"] = True
    body["replayed_at"] = iso_now()
    body["original_created_at"] = row.get("created_at")
    return body


def _handle_existing_idempotency(row: dict[str, Any], request_hash: str) -> tuple[int, dict[str, Any]]:
    if str(row.get("request_hash") or "") != request_hash:
        raise BridgeError(
            "idempotency_conflict",
            "相同 client_order_id 已用于不同的委托内容（账户/代码/方向/股数/价格/备注/dry_run 任一不同）；请更换 client_order_id，原请求结果不会被覆盖。",
            409,
            details={"client_order_id": row.get("client_order_id"), "original_order_id": row.get("order_id")},
        )
    if row.get("status") == "in_progress":
        raise BridgeError(
            "idempotency_in_progress",
            "该 client_order_id 的委托正在处理中（或上次处理异常中断）；请勿重复下单，先通过 GET /orders 或同步券商核对，确认未送达后再使用新的 client_order_id。",
            409,
            details={"client_order_id": row.get("client_order_id")},
        )
    return int(row.get("http_status") or 200), _idempotency_replay_body(row)


def _order_failure_payload(exc: Exception, order_row: dict[str, Any] | None, client_order_id: str) -> tuple[int, dict[str, Any]]:
    raw = str(exc) or type(exc).__name__
    safe = _safe_text(raw, 260)
    order_status = str(order_row.get("status") or "") if order_row else ""
    order_id = order_row.get("id") if order_row else None
    broker_order_id = order_row.get("broker_order_id") if order_row else None
    may_have_reached = order_status == "unknown"
    if order_row is None:
        code, status, message = "order_rejected", 409, f"委托被拒绝：{safe}"
    elif order_status == "unknown":
        code, status = "qmt_order_status_unknown", 502
        message = f"QMT 委托结果未知：{safe}。请勿重复下单；请先同步券商并查询订单，确认后再决定是否重新委托。"
    elif qmt_unavailable_message(raw):
        code, status = "qmt_unavailable", 503
        message = f"QMT 暂不可用，委托未成功：{safe}"
    else:
        code, status = "qmt_order_failed", 502
        message = f"QMT 实盘委托未成功：{safe}"
    details = {
        "order_id": order_id,
        "status": order_status or None,
        "broker_order_id": None if broker_order_id is None else str(broker_order_id),
        "client_order_id": client_order_id,
        "may_have_reached_broker": may_have_reached,
        "retryable": False,
    }
    return status, {"code": code, "message": message, "details": details}


def _find_order_by_client_order_id(account_id: str, client_order_id: str) -> dict[str, Any] | None:
    with db.read_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE account_id=? AND source='bridge_api' ORDER BY created_at DESC, rowid DESC LIMIT 50",
            (account_id,),
        ).fetchall()
    for row in rows:
        if _plan_of(dict(row)).get("client_order_id") == client_order_id:
            return dict(row)
    return None


def _order_success_body(rid: str, ctx: dict[str, Any], norm: dict[str, Any], res: dict[str, Any], usage: dict[str, Any]) -> dict[str, Any]:
    sync_error = res.get("sync_error") or ""
    return {
        "ok": True,
        "dry_run": False,
        "order_id": res.get("order_id"),
        "broker_order_id": res.get("broker_order_id"),
        "status": res.get("status") or "submitted",
        "client_order_id": norm["client_order_id"],
        "account_id": norm["account_id"],
        "symbol": norm["symbol"],
        "side": norm["side"],
        "shares": norm["shares"],
        "price": norm["price"],
        "order_type": "LIMIT",
        "source": "bridge_api",
        "sync_ok": bool(res.get("sync_ok")),
        "sync_error": _safe_text(sync_error, 200) if sync_error else None,
        "usage_today": usage,
        "idempotent_replay": False,
        "broker_response_required": True,
        "notice": "委托已发送至 QMT 券商柜台；本地 status=submitted 仅表示已报，是否成交、部分成交或撤单成功均以券商回报为准。软件不保证成交，不会在券商确认前记入成交或持仓。",
        "disclaimer": _disclaimer_block(),
        "request_id": rid,
        "as_of": _as_of(),
    }


def _audit_order_event(event: str, account_id: str | None, ctx: dict[str, Any], extra: dict[str, Any]) -> None:
    payload = {"user_id": ctx["user"]["id"], "key_id": ctx["key"]["id"], "key_prefix": ctx["key"].get("prefix") or ""}
    payload.update(extra)
    _audit_chain(event, account_id, payload)


def _process_order(ctx: dict[str, Any], payload: "BridgeOrderRequest", request: Request) -> JSONResponse:
    uid = ctx["user"]["id"]
    rid = _request_id(request)
    norm = _normalize_order(payload)
    req_hash = _order_request_hash(norm)
    if norm["dry_run"]:
        _assert_trading_allowed(uid)
        account_row = _owned_account_row(uid, norm["account_id"])
        limits = get_limits()
        risk_info = _validate_order(account_row, uid, norm, limits)
        usage = _usage_today(uid)
        _audit_order_event(
            "bridge.order_dry_run",
            norm["account_id"],
            ctx,
            {
                "client_order_id": norm["client_order_id"],
                "symbol": norm["symbol"],
                "side": norm["side"],
                "shares": norm["shares"],
                "price": norm["price"],
                "dry_run": True,
                "not_submitted": True,
            },
        )
        body = {
            "ok": True,
            "dry_run": True,
            "validated": True,
            "would_submit": True,
            "client_order_id": norm["client_order_id"],
            "account_id": norm["account_id"],
            "order": {
                "symbol": norm["symbol"],
                "side": norm["side"],
                "shares": norm["shares"],
                "price": norm["price"],
                "order_type": "LIMIT",
                "reason": norm["reason"],
            },
            "risk": risk_info,
            "limits": limits,
            "usage_today": usage,
            "remaining_today": {
                "orders": max(0, int(limits["max_daily_orders"]) - usage["orders"]),
                "amount": round(max(0.0, float(limits["max_daily_amount"]) - usage["amount"]), 2),
            },
            "idempotent_replay": False,
            "broker_response_required": True,
            "notice": "dry_run 仅执行本地校验，未向券商发送任何委托、未占用幂等键、未计入当日订单数；真实下单仍以券商校验与回报为准，所有委托/成交/撤单最终以券商回报为准。",
            "disclaimer": _disclaimer_block(),
            "request_id": rid,
            "as_of": _as_of(),
        }
        return _json_response(body, 200)
    # A completed prior request is replayed as-is even if trading was later disabled:
    # no new broker order is ever created by a replay.
    existing = _read_idempotency(uid, norm["client_order_id"])
    if existing is not None:
        status, body = _handle_existing_idempotency(existing, req_hash)
        return _json_response(body, status)
    _assert_trading_allowed(uid)
    _owned_account_row(uid, norm["account_id"])
    with _ORDER_LOCK:
        existing = _read_idempotency(uid, norm["client_order_id"])
        if existing is not None:
            status, body = _handle_existing_idempotency(existing, req_hash)
            return _json_response(body, status)
        # Re-check mutable gates/ownership under the order lock.
        _assert_trading_allowed(uid)
        account_row = _owned_account_row(uid, norm["account_id"])
        limits = get_limits()
        risk_info = _validate_order(account_row, uid, norm, limits)
        now = iso_now()
        amount = round(float(risk_info["amount"]), 2)
        try:
            with db.write_conn() as conn:
                cur = conn.execute(
                    "INSERT INTO bridge_idempotency(user_id,client_order_id,endpoint,account_id,request_hash,amount,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (uid, norm["client_order_id"], "orders", norm["account_id"], req_hash, amount, "in_progress", now, now),
                )
                idem_id = int(cur.lastrowid)
        except sqlite3.IntegrityError:
            existing = _read_idempotency(uid, norm["client_order_id"])
            if existing is not None:
                status, body = _handle_existing_idempotency(existing, req_hash)
                return _json_response(body, status)
            raise
        snapshot = acct.get_account(norm["account_id"])
        name = _lookup_name(norm["symbol"], snapshot)
        plan = {
            "api_version": BRIDGE_API_VERSION,
            "client_order_id": norm["client_order_id"],
            "user_id": uid,
            "key_id": ctx["key"]["id"],
            "key_prefix": ctx["key"].get("prefix") or "",
        }
        try:
            res = broker_service.submit_qmt_order(
                norm["account_id"],
                symbol=norm["symbol"],
                name=name,
                side=norm["side"],
                shares=norm["shares"],
                price=norm["price"],
                order_type="LIMIT",
                source="bridge_api",
                reason=norm["reason"] or "开放 API 委托（限价）",
                plan=plan,
            )
        except Exception as exc:  # noqa: BLE001
            order_row = _find_order_by_client_order_id(norm["account_id"], norm["client_order_id"])
            http_status, failure = _order_failure_payload(exc, order_row, norm["client_order_id"])
            body = _error_body(failure["code"], failure["message"], request_id=rid, details=failure["details"])
            body["dry_run"] = False
            body["idempotent_replay"] = False
            body["disclaimer"] = _disclaimer_block()
            response_text = json.dumps(body, ensure_ascii=False, default=str)
            updated_at = iso_now()
            try:
                with db.write_conn() as conn:
                    conn.execute(
                        "UPDATE bridge_idempotency SET status='failed', http_status=?, order_id=?, broker_order_id=?, response_json=?, error_code=?, updated_at=? WHERE id=?",
                        (
                            http_status,
                            failure["details"].get("order_id"),
                            failure["details"].get("broker_order_id"),
                            response_text,
                            failure["code"],
                            updated_at,
                            idem_id,
                        ),
                    )
                    db.audit(
                        conn,
                        "bridge.order_failed",
                        norm["account_id"],
                        {
                            "user_id": uid,
                            "key_id": ctx["key"]["id"],
                            "key_prefix": ctx["key"].get("prefix") or "",
                            "client_order_id": norm["client_order_id"],
                            "order_id": failure["details"].get("order_id"),
                            "status": failure["details"].get("status"),
                            "code": failure["code"],
                            "may_have_reached_broker": failure["details"].get("may_have_reached_broker"),
                        },
                    )
            except Exception:  # noqa: BLE001
                LOG.exception("Failed to persist bridge order failure")
            return _json_response(body, http_status)
        usage = _usage_today(uid)
        body = _order_success_body(rid, ctx, norm, res, usage)
        response_text = json.dumps(body, ensure_ascii=False, default=str)
        with db.write_conn() as conn:
            conn.execute(
                "UPDATE bridge_idempotency SET status='succeeded', http_status=200, order_id=?, broker_order_id=?, response_json=?, error_code='', updated_at=? WHERE id=?",
                (
                    res.get("order_id"),
                    None if res.get("broker_order_id") is None else str(res.get("broker_order_id")),
                    response_text,
                    iso_now(),
                    idem_id,
                ),
            )
            db.audit(
                conn,
                "bridge.order_submitted",
                norm["account_id"],
                {
                    "user_id": uid,
                    "key_id": ctx["key"]["id"],
                    "key_prefix": ctx["key"].get("prefix") or "",
                    "client_order_id": norm["client_order_id"],
                    "order_id": res.get("order_id"),
                    "broker_order_id": res.get("broker_order_id"),
                    "symbol": norm["symbol"],
                    "side": norm["side"],
                    "shares": norm["shares"],
                    "price": norm["price"],
                    "source": "bridge_api",
                },
            )
        return _json_response(body, 200)


# ---------------------------------------------------------------------------
# Admin overview helpers
# ---------------------------------------------------------------------------
def _admin_overview(limit: int = 50) -> dict[str, Any]:
    n = max(1, min(int(limit), 200))
    with db.read_conn() as conn:
        key_rows = conn.execute(
            "SELECT k.*, u.username FROM api_keys k JOIN users u ON u.id=k.user_id ORDER BY k.created_at DESC, k.id DESC LIMIT 300"
        ).fetchall()
        bind_rows = conn.execute(
            "SELECT b.account_id, b.user_id, b.bound_by, b.bound_at, a.name, a.broker, a.account_type, a.account_no_masked, u.username AS bound_username "
            "FROM bridge_accounts b JOIN accounts a ON a.id=b.account_id LEFT JOIN users u ON u.id=b.user_id ORDER BY b.bound_at DESC"
        ).fetchall()
        setting_rows = conn.execute(
            "SELECT s.user_id, s.trading_enabled, s.risk_ack_version, s.risk_ack_at, s.risk_ack_source, s.updated_at, u.username "
            "FROM bridge_settings s JOIN users u ON u.id=s.user_id ORDER BY s.updated_at DESC"
        ).fetchall()
        audit_rows = conn.execute("SELECT * FROM api_audit ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        chain_rows = conn.execute("SELECT * FROM audit_logs WHERE event LIKE 'bridge.%' ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    keys = []
    for row in key_rows:
        d = _key_public(row)
        d["username"] = row["username"]
        keys.append(d)
    bindings = []
    for row in bind_rows:
        d = dict(row)
        raw = re.sub(r"\D", "", str(d.pop("account_no_masked", "") or ""))
        d["broker_account_masked"] = ("****" + raw[-4:]) if raw else "****"
        bindings.append(d)
    user_settings = []
    for row in setting_rows:
        d = dict(row)
        d["trading_enabled"] = bool(d.get("trading_enabled"))
        d["risk_ack_current"] = d.get("risk_ack_version") == RISK_ACK_VERSION
        user_settings.append(d)
    audits = []
    for row in audit_rows:
        d = dict(row)
        d["detail"] = _parse_json(d.pop("detail_json", "{}"), {})
        audits.append(d)
    events = []
    for row in chain_rows:
        d = dict(row)
        d["payload"] = _parse_json(d.pop("payload_json", "{}"), {})
        events.append(d)
    return {
        "ok": True,
        "version": __version__,
        "schema": db.SCHEMA_VERSION,
        "as_of": _as_of(),
        "environment": {
            "open_bridge_enabled": open_bridge_enabled(),
            "env_trading_enabled": bridge_trading_env_enabled(),
            "global_trading_enabled": global_trading_enabled(),
            "process_trading_effective": bool(open_bridge_enabled() and bridge_trading_env_enabled() and global_trading_enabled()),
        },
        "limits": get_limits(),
        "limit_defaults": {name: _limit_default(name) for name in _LIMIT_DEFAULTS},
        "keys": keys,
        "bindings": bindings,
        "user_settings": user_settings,
        "recent_api_audit": audits,
        "recent_bridge_events": events,
        "risk": _risk_info(),
        "qmt_runtime": _qmt_runtime_summary(),
        "qmt_probe_endpoint": "/api/admin/bridge/accounts/{account_id}/probe",
        "default_policy": "外部 API 默认关闭（QUANTDESK_OPEN_BRIDGE=0）；外部交易默认关闭（QUANTDESK_BRIDGE_TRADING=0）；用户必须确认当前风险声明并显式开启个人开关。",
    }


# ---------------------------------------------------------------------------
# Pydantic request models
# ---------------------------------------------------------------------------
class BridgeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class BridgeOrderRequest(BridgeModel):
    client_order_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    account_id: str = Field(..., min_length=1, max_length=80)
    symbol: str = Field(..., min_length=6, max_length=12)
    side: Literal["buy", "sell"]
    shares: int = Field(..., gt=0, le=10_000_000)
    price: float = Field(..., gt=0, le=1_000_000)
    order_type: Literal["LIMIT"]
    reason: str = Field("", max_length=200)
    dry_run: bool = False

    @field_validator("shares", mode="before")
    @classmethod
    def _reject_bool_shares(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("shares 必须是正整数，不能是布尔值")
        return value

    @field_validator("price", mode="before")
    @classmethod
    def _reject_bool_price(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("price 必须是数字，不能是布尔值")
        return value


class BridgeCancelRequest(BridgeModel):
    reason: str = Field("", max_length=200)


class ApiKeyCreateRequest(BridgeModel):
    label: str = Field("", max_length=64)
    scopes: list[str] = Field(default_factory=lambda: ["read"], max_length=4)
    expires_in_days: int | None = Field(None, ge=1, le=MAX_KEY_TTL_DAYS)
    allowed_ips: list[str] = Field(default_factory=list, max_length=20)


class ApiKeyRotateRequest(BridgeModel):
    expires_in_days: int | None = Field(None, ge=1, le=MAX_KEY_TTL_DAYS)


class RiskAckRequest(BridgeModel):
    ack_version: str = Field(..., min_length=1, max_length=64)
    confirm: bool = False


class AdminGlobalTradingRequest(BridgeModel):
    enabled: bool


class AdminBindAccountRequest(BridgeModel):
    user_id: str | None


class AdminLimitsRequest(BridgeModel):
    max_order_amount: float | None = Field(None, ge=100, le=10_000_000)
    max_daily_orders: int | None = Field(None, ge=1, le=1000)
    max_daily_amount: float | None = Field(None, ge=100, le=100_000_000)
    max_position_pct: float | None = Field(None, ge=1, le=100)
    requests_per_minute: int | None = Field(None, ge=10, le=6000)
    trade_requests_per_minute: int | None = Field(None, ge=1, le=300)
    sync_requests_per_minute: int | None = Field(None, ge=1, le=60)


# ---------------------------------------------------------------------------
# Routes: external /api/bridge/v1/*
# ---------------------------------------------------------------------------
router = APIRouter()


@router.get("/api/bridge/v1/health")
def bridge_health() -> JSONResponse:
    open_api = open_bridge_enabled()
    env_trading = bridge_trading_env_enabled()
    global_on = global_trading_enabled()
    return _json_response(
        {
            "ok": True,
            "service": "quantdesk-open-bridge",
            "api_version": BRIDGE_API_VERSION,
            "version": __version__,
            "schema": db.SCHEMA_VERSION,
            "enabled": bool(open_api),
            "trading": {
                "available": bool(open_api and env_trading and global_on),
                "env_enabled": bool(env_trading),
                "globally_enabled": bool(global_on),
                "requires_user_risk_ack": True,
                "requires_user_switch": True,
                "risk_ack_version": RISK_ACK_VERSION,
            },
            "risk": _risk_info(),
            "notice": "QuantDesk 仅为本地研究工具与执行中介，不构成投资建议，不保证成交或收益；所有委托与成交最终以券商回报为准。",
            "as_of": _as_of(),
        }
    )


@router.get("/api/bridge/v1/accounts", dependencies=[Depends(require_scope("read"))])
def bridge_accounts(request: Request) -> JSONResponse:
    ctx = request.state.bridge_auth
    uid = ctx["user"]["id"]
    accounts = []
    for bound in _bound_accounts(uid):
        accounts.append(_sanitized_account(bound["id"], full=False))
    return _json_response(
        {
            "ok": True,
            "accounts": accounts,
            "count": len(accounts),
            "disclaimer": _disclaimer_block(),
            "as_of": _as_of(),
        }
    )


@router.get("/api/bridge/v1/accounts/{account_id}", dependencies=[Depends(require_scope("read"))])
def bridge_account_detail(account_id: str, request: Request) -> JSONResponse:
    ctx = request.state.bridge_auth
    _owned_account_row(ctx["user"]["id"], account_id)
    account = _sanitized_account(account_id, full=True)
    return _json_response(
        {
            "ok": True,
            "account": account,
            "disclaimer": _disclaimer_block(),
            "notice": "以上为券商同步镜像数据；实际资金、持仓、委托与成交以 QMT/券商回报为准。",
            "as_of": _as_of(),
        }
    )


@router.post("/api/bridge/v1/accounts/{account_id}/sync", dependencies=[Depends(require_scope("read"))])
def bridge_account_sync(account_id: str, request: Request) -> JSONResponse:
    ctx = request.state.bridge_auth
    uid = ctx["user"]["id"]
    _take_sync_rate(ctx)
    _owned_account_row(uid, account_id)
    rid = _request_id(request)
    try:
        res = broker_service.sync_qmt_account(account_id)
    except KeyError as exc:
        raise BridgeError("account_not_found", "账户不存在。", 404) from exc
    except ValueError as exc:
        raw = str(exc)
        safe = _safe_text(raw, 260)
        unavailable = qmt_unavailable_message(raw)
        code = "qmt_unavailable" if unavailable else "qmt_sync_failed"
        _audit_order_event("bridge.sync_failed", account_id, ctx, {"code": code, "message": safe})
        raise BridgeError(
            code,
            f"QMT 券商同步失败：{safe}" if not unavailable else f"QMT 暂不可用，无法同步：{safe}",
            503 if unavailable else 502,
            details={"retryable": False},
        ) from exc
    account = _sanitized_account(account_id, full=True)
    _audit_order_event(
        "bridge.account_synced",
        account_id,
        ctx,
        {"synced_at": res.get("synced_at"), "counts": res.get("counts") or {}, "latency_ms": res.get("latency_ms")},
    )
    return _json_response(
        {
            "ok": True,
            "account_id": account_id,
            "synced_at": res.get("synced_at") or _as_of(),
            "latency_ms": res.get("latency_ms"),
            "counts": res.get("counts") or {},
            "account": account,
            "notice": "已从 QMT 读取真实资产/持仓/委托/成交并写入本地镜像；未成交/部成不会记为成交，成交与持仓以券商回报为准。",
            "disclaimer": _disclaimer_block(),
            "request_id": rid,
            "as_of": _as_of(),
        }
    )


@router.post("/api/bridge/v1/orders", dependencies=[Depends(require_scope("trade"))])
def bridge_order_create(payload: BridgeOrderRequest, request: Request) -> JSONResponse:
    ctx = request.state.bridge_auth
    _take_trade_rate(ctx)
    try:
        return _process_order(ctx, payload, request)
    except BridgeError as exc:
        _audit_order_event(
            "bridge.order_rejected",
            None,
            ctx,
            {
                "client_order_id": payload.client_order_id,
                "account_id": payload.account_id,
                "dry_run": bool(payload.dry_run),
                "code": exc.code,
                "message": _safe_text(exc.message, 240),
            },
        )
        raise


@router.get("/api/bridge/v1/orders/{order_id}", dependencies=[Depends(require_scope("read"))])
def bridge_order_detail(order_id: str, request: Request) -> JSONResponse:
    ctx = request.state.bridge_auth
    order = _owned_order_row(ctx["user"]["id"], order_id)
    broker_order = None
    if order.get("broker_order_id"):
        with db.read_conn() as conn:
            row = conn.execute(
                "SELECT * FROM broker_orders WHERE account_id=? AND broker_order_id=?",
                (order["account_id"], str(order["broker_order_id"])),
            ).fetchone()
        if row:
            broker_order = _sanitize_broker_order(dict(row))
    return _json_response(
        {
            "ok": True,
            "order": _sanitize_order(order),
            "broker_order": broker_order,
            "broker_response_required": True,
            "notice": "本地订单状态可能滞后于券商；最终成交/撤单状态以券商回报为准，请同步券商或查询券商终端。",
            "disclaimer": _disclaimer_block(),
            "as_of": _as_of(),
        }
    )


@router.post("/api/bridge/v1/orders/{order_id}/cancel", dependencies=[Depends(require_scope("trade"))])
def bridge_order_cancel(order_id: str, request: Request, payload: BridgeCancelRequest | None = None) -> JSONResponse:
    ctx = request.state.bridge_auth
    uid = ctx["user"]["id"]
    rid = _request_id(request)
    _take_trade_rate(ctx)
    try:
        _assert_trading_allowed(uid)
        order = _owned_order_row(uid, order_id)
        status = str(order.get("status") or "")
        if status not in _CANCELABLE_STATUSES:
            raise BridgeError(
                "order_not_cancelable",
                f"当前委托状态为「{acct.ORDER_STATUS_LABEL.get(status, status)}」，不可撤单；请先同步券商核对，已成交/已撤/废单无法撤销。",
                409,
            )
        if not order.get("broker_order_id"):
            raise BridgeError("order_not_cancelable", "缺少券商委托编号，无法撤单；请先同步券商核对委托状态。", 409)
        reason = str((payload.reason if payload else "") or "通过开放 API 撤单")[:200]
        try:
            broker_service.cancel_qmt_order(order_id, reason=reason)
        except ValueError as exc:
            raw = str(exc)
            safe = _safe_text(raw, 260)
            if "不可撤单" in raw or "缺少券商委托编号" in raw:
                code, http_status = "order_not_cancelable", 409
            elif qmt_unavailable_message(raw):
                code, http_status = "qmt_unavailable", 503
            else:
                code, http_status = "qmt_cancel_failed", 502
            _audit_order_event("bridge.cancel_failed", order["account_id"], ctx, {"order_id": order_id, "code": code, "message": safe})
            raise BridgeError(code, f"QMT 撤单未成功：{safe}", http_status) from exc
    except BridgeError as exc:
        if exc.code not in {"qmt_cancel_failed", "order_not_cancelable", "qmt_unavailable"}:
            _audit_order_event("bridge.cancel_failed", order_id, ctx, {"order_id": order_id, "code": exc.code, "message": _safe_text(exc.message, 240)})
        raise
    latest = _owned_order_row(uid, order_id)
    _audit_order_event(
        "bridge.cancel_requested",
        latest.get("account_id"),
        ctx,
        {"order_id": order_id, "broker_order_id": latest.get("broker_order_id"), "reason": reason[:200]},
    )
    return _json_response(
        {
            "ok": True,
            "order_id": order_id,
            "status": "cancel_requested",
            "account_id": latest.get("account_id"),
            "order": _sanitize_order(latest),
            "idempotent_replay": False,
            "broker_response_required": True,
            "notice": "撤单请求已发送至 QMT；最终是否撤单成功以券商回报为准，请通过 GET /orders 或同步券商确认。本接口不会自动重试撤单。",
            "disclaimer": _disclaimer_block(),
            "request_id": rid,
            "as_of": _as_of(),
        }
    )


@router.get("/api/bridge/v1/signals/latest", dependencies=[Depends(require_scope("read"))])
def bridge_signals_latest(request: Request, limit: int = 20) -> JSONResponse:
    ctx = request.state.bridge_auth
    n = max(1, min(int(limit or 20), 50))
    with db.read_conn() as conn:
        rows = conn.execute(
            "SELECT id, symbol, code, name, strategy_id, strategy_name, plan_json, status, note, created_at, updated_at "
            "FROM rule_trade_plans WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT ?",
            (ctx["user"]["id"], n),
        ).fetchall()
    plans = []
    for row in rows:
        d = dict(row)
        plan = _parse_json(d.pop("plan_json", "{}"), {})
        d["plan"] = plan if isinstance(plan, dict) else {}
        plans.append(d)
    return _json_response(
        {
            "ok": True,
            "scope": "own_rule_trade_plans",
            "count": len(plans),
            "plans": plans,
            "disclaimer": "仅返回当前账号自己的规则交易研究计划，不构成投资建议、不保证收益、不会自动下单；开放 API 委托必须另行显式调用下单端点。",
            "risk": _risk_info(),
            "as_of": _as_of(),
        }
    )


@router.get("/api/bridge/v1/research/high-board", dependencies=[Depends(require_scope("read"))])
def bridge_research_high_board(request: Request) -> JSONResponse:
    """Read-only C2 high-board paper feed for external research/execution programs.

    It is a research signal only: this endpoint never places orders, and the caller must
    explicitly call POST /orders after its own checks.
    """

    hb = high_board.public_status()
    return _json_response(
        {
            "ok": True,
            "scope": "research_only_public_high_board",
            "status": "paper_only",
            "auto_order": False,
            "high_board": hb,
            "disclaimer": "高标极热/卡位新龙头 C2 为高风险研究候选；本接口只读、只做 paper，不构成投资建议、不保证收益、不会自动下单。开放 API 委托必须另行显式调用 POST /orders。",
            "risk": _risk_info(),
            "as_of": _as_of(),
        }
    )


# ---------------------------------------------------------------------------
# Routes: management (session-authenticated)
# ---------------------------------------------------------------------------
def _session_user(request: Request) -> dict[str, Any]:
    user = getattr(request.state, "user", None)
    if not isinstance(user, dict) or not user.get("id"):
        raise BridgeError("login_required", "请先登录账号（会话无效或已过期）。", 401)
    return user


def _admin_user(request: Request) -> dict[str, Any]:
    user = _session_user(request)
    if user.get("role") != "admin":
        raise BridgeError("admin_required", "需要管理员权限。", 403)
    return user


def _public_probe_result(result: dict[str, Any]) -> dict[str, Any]:
    xt = result.get("xtquant") if isinstance(result.get("xtquant"), dict) else {}
    error = result.get("error") if isinstance(result.get("error"), dict) else None
    asset = result.get("asset") if isinstance(result.get("asset"), dict) else None
    return {
        "ok": bool(result.get("ok")),
        "read_only": True,
        "orders_sent": 0,
        "cancels_sent": 0,
        "xtquant": {
            "installed": bool(xt.get("installed")),
            "version": xt.get("version"),
            "import_ok": bool(xt.get("import_ok")),
            "import_error": _safe_text(xt.get("import_error") or "", 240),
        },
        "stage": str(result.get("stage") or ""),
        "connected": bool(result.get("connected")),
        "subscribed": bool(result.get("subscribed")),
        "asset_ok": bool(result.get("asset_ok")),
        "asset": (
            {
                "cash": asset.get("cash"),
                "available_cash": asset.get("available_cash"),
                "frozen_cash": asset.get("frozen_cash"),
                "market_value": asset.get("market_value"),
                "total_asset": asset.get("total_asset"),
            }
            if asset
            else None
        ),
        "positions_count": result.get("positions_count"),
        "orders_count": result.get("orders_count"),
        "trades_count": result.get("trades_count"),
        "latency_ms": result.get("latency_ms"),
        "timed_out": bool(result.get("timed_out")),
        "error": (
            {
                "type": str(error.get("type") or "Error"),
                "message": _safe_text(error.get("message") or "", 300),
                "stage": str(error.get("stage") or ""),
            }
            if error
            else None
        ),
    }


def _probe_account_response(account_id: str) -> JSONResponse:
    try:
        result = broker_service.probe_qmt_account(account_id, timeout=8.0, include_orders=True)
    except KeyError as exc:
        raise BridgeError("account_not_found", "账户不存在。", 404) from exc
    except ValueError as exc:
        raise BridgeError("account_config_invalid", _safe_text(str(exc), 240), 409) from exc
    probe = _public_probe_result(result)
    digits = re.sub(r"\D", "", str(result.get("account_no_masked") or ""))
    account_no_masked = ("****" + digits[-4:]) if digits else "****"
    return _json_response(
        {
            "ok": bool(probe["ok"]),
            "account_id": account_id,
            "account_no_masked": account_no_masked,
            "probe": probe,
            "read_only": True,
            "orders_sent": 0,
            "cancels_sent": 0,
            "notice": "只读探针：仅在真实 QMT 终端上执行连接/订阅/查询资产/持仓/委托/成交，不发送任何委托或撤单，不写入账户镜像；结果以 QMT 终端实际状态为准。QMT 未安装/终端未启动或未登录时 ok=false，不会伪装成功。",
            "disclaimer": _disclaimer_block(),
            "as_of": _as_of(),
        }
    )


def _user_status_payload(user_id: str) -> dict[str, Any]:
    gates = trading_gates(user_id)
    settings = get_bridge_settings(user_id)
    keys = list_api_keys(user_id)
    limits = get_limits()
    usage = _usage_today(user_id)
    return {
        "ok": True,
        "version": __version__,
        "schema": db.SCHEMA_VERSION,
        "as_of": _as_of(),
        "external_api": {
            "enabled": gates["open_bridge"],
            "env": "QUANTDESK_OPEN_BRIDGE",
            "api_version": BRIDGE_API_VERSION,
            "base_path": "/api/bridge/v1",
            "default": "默认关闭（未设置或 QUANTDESK_OPEN_BRIDGE=0 时外部接口返回 403 bridge_disabled；健康检查仍返回 enabled=false）",
        },
        "trading": {
            "effective": gates["allowed"],
            "env_enabled": gates["env_trading"],
            "env": "QUANTDESK_BRIDGE_TRADING",
            "global_enabled": gates["global_trading"],
            "global_switch_endpoint": "/api/admin/bridge/trading",
            "user_enabled": gates["user_trading_enabled"],
            "risk_ack_current": gates["risk_ack_current"],
            "risk_ack_version": settings.get("risk_ack_version") or "",
            "risk_ack_at": settings.get("risk_ack_at"),
            "risk_ack_source": settings.get("risk_ack_source") or "",
            "required_risk_ack_version": RISK_ACK_VERSION,
            "block_reasons": gates["reasons"],
            "default": "默认关闭：必须同时满足 QUANTDESK_OPEN_BRIDGE=1、QUANTDESK_BRIDGE_TRADING=1、管理员全局开关开启、用户确认当前风险声明且个人交易开关开启。",
        },
        "limits": limits,
        "usage_today": usage,
        "keys": {
            "total": len(keys),
            "active": sum(1 for k in keys if k["status"] == "active"),
            "max_active": MAX_ACTIVE_KEYS_PER_USER,
            "default_ttl_days": _default_key_ttl_days(),
            "max_ttl_days": MAX_KEY_TTL_DAYS,
        },
        "bound_accounts": _bound_accounts(user_id),
        "qmt_runtime": _qmt_runtime_summary(),
        "qmt_probe_endpoint": "/api/bridge/accounts/{account_id}/probe",
        "risk": _risk_info(),
        "policy": {
            "account_scope": "仅限管理员绑定到当前用户的 QMT 实盘账户（qmt_real）；不支持 manual_live、paper、sim；账户绑定由管理员在 /api/admin/bridge/accounts/{account_id} 完成。",
            "order_scope": "仅 LIMIT 限价单；必须携带 client_order_id 幂等键；只有 trade scope 的 Key 可下单/撤单。",
            "default_off": "外部 API 默认关闭；外部交易默认关闭；用户层与管理员层均可随时一键停用。",
            "auth": "外部程序使用 Authorization: Bearer <key> 或 X-API-Key: <key>；本管理接口使用登录会话，不接受 API Key。",
        },
    }


@router.get("/api/bridge/status")
def bridge_status(request: Request) -> JSONResponse:
    user = _session_user(request)
    return _json_response(_user_status_payload(user["id"]))


@router.post("/api/bridge/accounts/{account_id}/probe")
def bridge_account_probe(account_id: str, request: Request) -> JSONResponse:
    """Read-only real-QMT probe for the caller's bound account (never sends orders)."""

    user = _session_user(request)
    _owned_account_row(user["id"], account_id)
    return _probe_account_response(account_id)


@router.post("/api/bridge/trading/ack")
def bridge_trading_ack(payload: RiskAckRequest, request: Request) -> JSONResponse:
    user = _session_user(request)
    result = acknowledge_risk(user, payload.ack_version, payload.confirm, ip=_client_ip(request), source="session_api")
    return _json_response({**result, "status": _user_status_payload(user["id"])})


@router.post("/api/bridge/trading/enable")
def bridge_trading_enable(request: Request) -> JSONResponse:
    user = _session_user(request)
    result = set_user_trading(user, True, ip=_client_ip(request))
    return _json_response({**result, "status": _user_status_payload(user["id"])})


@router.post("/api/bridge/trading/disable")
def bridge_trading_disable(request: Request) -> JSONResponse:
    user = _session_user(request)
    result = set_user_trading(user, False, ip=_client_ip(request))
    return _json_response({**result, "status": _user_status_payload(user["id"])})


@router.get("/api/bridge/keys")
def bridge_keys_list(request: Request) -> JSONResponse:
    user = _session_user(request)
    keys = list_api_keys(user["id"])
    return _json_response(
        {
            "ok": True,
            "keys": keys,
            "count": len(keys),
            "scopes": list(SCOPES),
            "default_ttl_days": _default_key_ttl_days(),
            "max_ttl_days": MAX_KEY_TTL_DAYS,
            "max_active_keys": MAX_ACTIVE_KEYS_PER_USER,
            "warning": "API Key 明文只在创建/轮换时返回一次；服务器只保存 SHA-256 哈希和前缀，无法找回。",
        }
    )


@router.post("/api/bridge/keys")
def bridge_keys_create(payload: ApiKeyCreateRequest, request: Request) -> JSONResponse:
    user = _session_user(request)
    result = create_api_key(
        user,
        label=payload.label,
        scopes=payload.scopes,
        expires_in_days=payload.expires_in_days,
        allowed_ips=payload.allowed_ips,
        ip=_client_ip(request),
    )
    return _json_response(result, 201)


@router.post("/api/bridge/keys/{key_id}/rotate")
def bridge_keys_rotate(key_id: str, request: Request, payload: ApiKeyRotateRequest | None = None) -> JSONResponse:
    user = _session_user(request)
    result = rotate_api_key(user["id"], key_id, expires_in_days=(payload.expires_in_days if payload else None), ip=_client_ip(request))
    return _json_response(result)


@router.delete("/api/bridge/keys/{key_id}")
def bridge_keys_revoke(key_id: str, request: Request) -> JSONResponse:
    user = _session_user(request)
    result = revoke_api_key(user["id"], key_id, ip=_client_ip(request))
    return _json_response(result)


@router.get("/api/bridge/audit")
def bridge_own_audit(request: Request, limit: int = 50) -> JSONResponse:
    user = _session_user(request)
    n = max(1, min(int(limit or 50), 200))
    uid = user["id"]
    with db.read_conn() as conn:
        api_rows = conn.execute("SELECT * FROM api_audit WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, n)).fetchall()
        chain_rows = conn.execute("SELECT * FROM audit_logs WHERE event LIKE 'bridge.%' ORDER BY id DESC LIMIT ?", (n * 8,)).fetchall()
    audits = []
    for row in api_rows:
        d = dict(row)
        d["detail"] = _parse_json(d.pop("detail_json", "{}"), {})
        audits.append(d)
    events = []
    for row in chain_rows:
        d = dict(row)
        payload = _parse_json(d.pop("payload_json", "{}"), {})
        if str(payload.get("user_id") or "") == uid or str(payload.get("actor_user_id") or "") == uid:
            d["payload"] = payload
            events.append(d)
        if len(events) >= n:
            break
    return _json_response({"ok": True, "api_audit": audits, "events": events, "audit_chain": db.verify_audit_chain(), "as_of": _as_of()})


# ---------------------------------------------------------------------------
# Routes: admin (administrator session only)
# ---------------------------------------------------------------------------
@router.get("/api/admin/bridge/overview")
def admin_bridge_overview(request: Request, limit: int = 50) -> JSONResponse:
    _admin_user(request)
    return _json_response(_admin_overview(limit))


@router.post("/api/admin/bridge/accounts/{account_id}/probe")
def admin_bridge_account_probe(account_id: str, request: Request) -> JSONResponse:
    """Read-only real-QMT probe for an administrator (never sends orders)."""

    _admin_user(request)
    row = _account_row(account_id)
    if not row:
        raise BridgeError("account_not_found", "账户不存在。", 404)
    if row["account_type"] != "qmt_real":
        raise BridgeError("account_type_not_allowed", "只读探针仅适用于 QMT 实盘账户（qmt_real）。", 400)
    return _probe_account_response(account_id)


@router.post("/api/admin/bridge/trading")
def admin_bridge_trading(payload: AdminGlobalTradingRequest, request: Request) -> JSONResponse:
    actor = _admin_user(request)
    return _json_response(set_global_trading(actor, payload.enabled))


@router.patch("/api/admin/bridge/limits")
def admin_bridge_limits(payload: AdminLimitsRequest, request: Request) -> JSONResponse:
    actor = _admin_user(request)
    fields = payload.model_dump(exclude_unset=True, exclude_none=True)
    return _json_response(update_limits(actor, fields))


@router.patch("/api/admin/bridge/accounts/{account_id}")
def admin_bridge_bind(account_id: str, payload: AdminBindAccountRequest, request: Request) -> JSONResponse:
    actor = _admin_user(request)
    return _json_response(bind_account(actor, account_id, payload.user_id))


@router.delete("/api/admin/bridge/keys/{key_id}")
def admin_bridge_key_revoke(key_id: str, request: Request) -> JSONResponse:
    actor = _admin_user(request)
    return _json_response(admin_revoke_api_key(actor, key_id, ip=_client_ip(request)))


# ---------------------------------------------------------------------------
# Startup diagnostics
# ---------------------------------------------------------------------------
def startup_state() -> dict[str, Any]:
    db.init_db()
    return {
        "schema": db.SCHEMA_VERSION,
        "open_bridge_enabled": open_bridge_enabled(),
        "env_trading_enabled": bridge_trading_env_enabled(),
        "global_trading_enabled": global_trading_enabled(),
        "process_trading_effective": bool(open_bridge_enabled() and bridge_trading_env_enabled() and global_trading_enabled()),
        "limits": get_limits(),
        "default_policy": "external API off by default; trading off by default; per-user risk ack + switch required",
        "risk_ack_version": RISK_ACK_VERSION,
    }


def log_startup_state() -> dict[str, Any]:
    state = startup_state()
    LOG.info(
        "Open bridge startup: schema=%s external_api=%s trading_env=%s global_kill_switch=%s process_trading=%s",
        state["schema"],
        state["open_bridge_enabled"],
        state["env_trading_enabled"],
        state["global_trading_enabled"],
        state["process_trading_effective"],
    )
    if state["open_bridge_enabled"] and state["env_trading_enabled"] and state["global_trading_enabled"]:
        LOG.warning("Open bridge trading process gates are ON; per-user risk acknowledgement/switch and risk limits still apply.")
    return state

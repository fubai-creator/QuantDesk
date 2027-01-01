"""FastAPI server for QuantDesk V3.0 — A-share + exchange-fund research terminal, streaming AI and real QMT broker gateway."""

from __future__ import annotations

import logging
import threading
import json
import os
import re
import socket
import hmac
import time
from datetime import timedelta
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.gzip import GZipMiddleware

from . import __version__
from . import accounts as acct
from . import auth
from . import broker_qmt as qmt
from . import broker_service
from . import conditional_orders
from . import db as db_module
from . import open_bridge
from . import simulation as sim_engine
from . import review as review_engine
from . import research_playbooks
from . import signal_review as signal_review_engine
from . import strategy_lab
from . import trade_rules
from .accounts import ORDER_STATUS_LABEL, SIDE_LABEL, SOURCE_LABEL
from .automation import get_autotrader
from .config import DATA_DIR, DEFAULT_SETTINGS, DISCLAIMER, DEEP_LABELS, DEEP_WEIGHTS, MARKET_CACHE_PATH, WEB_DIR
from .llm import LLMError, llm_status, update_llm_config
from .market import is_trading_time, iso_now, market_status, now_cn
from .service import QuantServiceError, clean_settings, get_service, load_settings, save_settings
from .trading_calendar import is_trading_day

LOG = logging.getLogger("quantdesk.api")
_log_handlers: list[logging.Handler] = [logging.StreamHandler()]
if os.environ.get("QUANTDESK_LOG_FILE"):
    try:
        _lp = Path(os.environ["QUANTDESK_LOG_FILE"])
        _lp.parent.mkdir(parents=True, exist_ok=True)
        _log_handlers.append(logging.FileHandler(_lp, encoding="utf-8"))
    except OSError:
        pass
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", handlers=_log_handlers)


def _bg_worker(stop_event: threading.Event) -> None:
    service = get_service()
    if service.cache is None:
        try:
            service.refresh(force=True)
        except Exception:  # noqa: BLE001
            LOG.exception("Initial market snapshot failed; API will retry lazily")
    while not stop_event.wait(15):
        if not is_trading_time():
            continue
        try:
            service.refresh(force=False)
        except Exception:  # noqa: BLE001
            LOG.exception("Background market refresh failed")


def _automation_worker(stop_event: threading.Event) -> None:
    while not stop_event.wait(8):
        if not is_trading_time():
            continue
        try:
            result = get_autotrader().run_cycle(force=False)
            if result.get("accounts"):
                LOG.info("Auto cycle: %s", result.get("summary"))
        except Exception:  # noqa: BLE001
            LOG.exception("Background automation cycle failed")


def _auto_sim_target_date(now) -> str:
    """Last completed mainland trading session, using the shared holiday calendar."""

    d = now.date()
    if is_trading_day(d) and (now.hour, now.minute) >= (15, 5):
        return d.isoformat()
    d = d - timedelta(days=1)
    while not is_trading_day(d):
        d = d - timedelta(days=1)
    return d.isoformat()


def _auto_sim_market_ready(target_date: str) -> bool:
    """Only advance the forward record once the close snapshot for target_date is on disk."""

    try:
        payload = json.loads(MARKET_CACHE_PATH.read_text(encoding="utf-8"))
        fetched = str((payload.get("meta") or {}).get("fetched_at") or "")
        return fetched[:10] >= target_date
    except (OSError, ValueError):
        return False


def _sim_due_accounts(rows: list[dict[str, Any]], target_date: str) -> list[dict[str, Any]]:
    """Active virtual accounts whose completed-session marker is behind ``target_date``.

    Keyed on ``last_signal_date``/``last_equity_date`` — never ``last_run_at``: a
    pre-close run still bumps ``last_run_at`` and previously caused the close replay to
    be skipped until the next day.  ``rows`` is the shape from ``simulation.list_accounts``.
    """

    active = [
        row.get("account") or {}
        for row in rows
        if (row.get("account") or {}).get("status", "active") == "active"
    ]
    return [
        a for a in active
        if str(a.get("last_signal_date") or a.get("last_equity_date") or "")[:10] < target_date
    ]


def _sim_review_worker(stop_event: threading.Event) -> None:
    """V3.9.6: keep the forward paper record alive after the close.

    Until V3.9.5 the simulation/review accounts only advanced when an admin clicked
    "run"; they silently stopped at 2026-12-27.  This worker replays active **virtual**
    accounts once per completed trading day and refreshes the persisted review
    snapshots.  It never touches real broker accounts and never enables AutoTrader.
    Disable with QUANTDESK_AUTO_SIM=0 or QUANTDESK_AUTO_REFRESH=0.
    """

    if os.environ.get("QUANTDESK_AUTO_SIM", "1") == "0" or os.environ.get("QUANTDESK_AUTO_REFRESH", "1") == "0":
        return
    if not stop_event.wait(25):
        pass
    last_attempt_date = ""
    retry_date = ""
    retry_count = 0
    last_forward_at = 0.0
    while not stop_event.is_set():
        try:
            now_dt = now_cn()
            target = _auto_sim_target_date(now_dt)
            market_ready = _auto_sim_market_ready(target)
            due_sim = market_ready and target != last_attempt_date
            if target != retry_date:
                retry_date = target
                retry_count = 0
                last_forward_at = 0.0
            # V3.10: the 15:07 close refresh can see only 1/60 of the high-score
            # pool because the public Tencent/Sina history endpoints publish
            # after-close bars hours later.  Meanwhile the market snapshot is the
            # next trading session's plan, and the prior day's forward stats must
            # not treat one +18.68% stock as a complete day.  Retry force-refresh
            # (with bounded backoff and a cap) until the cache is complete.
            needs_retry = market_ready and signal_review_engine.forward_cache_needs_retry(target)
            retry_forward = bool(
                not due_sim and needs_retry and retry_count < 8
                and (time.time() - last_forward_at >= 1200)
            )
            if due_sim or retry_forward:
                ran: list[str] = []
                errors: list[str] = []
                if due_sim:
                    accounts = sim_engine.list_accounts()
                    # Use the last completed signal/equity session, NOT last_run_at: run_account also
                    # bumps last_run_at when it only generates pre-close signals.  Keying due on
                    # last_run_at made a pre-15:05 run skip the same day's close replay (one day late).
                    due = _sim_due_accounts(accounts, target)
                    active = [row.get("account") or {} for row in accounts if (row.get("account") or {}).get("status", "active") == "active"]
                    for acc in due:
                        aid = acc.get("id")
                        if not aid:
                            continue
                        try:
                            sim_engine.run_account(aid)
                            ran.append(str(acc.get("name") or aid))
                        except Exception as exc:  # noqa: BLE001
                            errors.append(f"{aid}: {type(exc).__name__}: {exc}")
                            LOG.warning("Auto simulation replay failed %s: %s", aid, exc)
                    if active:
                        try:
                            review_engine.run_review(None, replay=False)
                        except Exception as exc:  # noqa: BLE001
                            errors.append(f"review: {type(exc).__name__}: {exc}")
                            LOG.warning("Auto review after simulation failed: %s", exc)
                    last_attempt_date = target
                # Independent of simulation accounts: force-refresh the candidate
                # forward check (and high-score study) after the close; 15:07 may
                # only have partial bars, so retry above until it is complete.
                try:
                    signal_review_engine.refresh_forward_cache(force=True)
                    last_forward_at = time.time()
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"signal_review: {type(exc).__name__}: {exc}")
                    LOG.warning("Auto signal review refresh failed: %s", exc)
                    last_forward_at = time.time()
                still_pending = signal_review_engine.forward_cache_needs_retry(target)
                if retry_forward or still_pending:
                    retry_count += 1
                LOG.info(
                    "Auto forward record target=%s sims=%s forward_retry=%s/8 pending=%s errors=%s",
                    target, ran, retry_count, still_pending, errors[:3],
                )
        except Exception:  # noqa: BLE001
            LOG.exception("Auto simulation/review worker failed")
        if stop_event.wait(120):
            break


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = threading.Event()
    try:
        # V3.10: migrate to schema 14 and log the open-bridge safety defaults at startup.
        db_module.init_db()
        open_bridge.log_startup_state()
    except Exception:  # noqa: BLE001
        LOG.exception("Startup database/open-bridge check failed")
    market_worker = threading.Thread(target=_bg_worker, args=(stop_event,), name="quantdesk-market-poller", daemon=True)
    auto_worker = threading.Thread(target=_automation_worker, args=(stop_event,), name="quantdesk-automation", daemon=True)
    sim_worker = threading.Thread(target=_sim_review_worker, args=(stop_event,), name="quantdesk-forward-record", daemon=True)
    market_worker.start()
    auto_worker.start()
    sim_worker.start()
    try:
        yield
    finally:
        stop_event.set()
        sim_worker.join(timeout=2)
        market_worker.join(timeout=2)
        auto_worker.join(timeout=1)


app = FastAPI(title="量策 QuantDesk", version=__version__, lifespan=lifespan)
app.add_exception_handler(open_bridge.BridgeError, open_bridge.handle_bridge_error)
app.add_exception_handler(RequestValidationError, open_bridge.handle_validation_error)
app.include_router(open_bridge.router)


def _required_access_token() -> str:
    """Optional shared secret. When set (tunnel / public deployment), every /api/* call must present it."""

    return os.environ.get("QUANTDESK_ACCESS_TOKEN", "").strip()


PUBLIC_API_PATHS = {"/api/health", "/api/network", "/api/auth/status", "/api/auth/login", "/api/auth/register", "/api/auth/login/2fa"}
# V3.9.2: the APK update manifest/download is deliberately readable without a user session or the
# optional shared access token so old/broken clients can update before logging in. It only exposes
# the public APK, its version and checksum — never user data.
PUBLIC_UPDATE_PATHS = {"/api/app/update", "/api/app/download"}


def _bearer_token(request: Request) -> str:
    raw = request.headers.get("authorization", "").strip()
    return raw[7:].strip() if raw.lower().startswith("bearer ") else ""


def _is_admin_only(request: Request) -> bool:
    path = request.url.path
    method = request.method.upper()
    if path.startswith(("/api/admin/", "/api/accounts", "/api/orders", "/api/conditional", "/api/automation")):
        return True
    if path in {"/api/audit", "/api/db/stats", "/api/refresh", "/api/llm/config", "/api/llm/test"}:
        return True
    if path == "/api/strategies/backtest" or path == "/api/review/run":
        return method != "GET"
    if path == "/api/signals/review/refresh":
        return True
    if path.startswith("/api/sim/") and method != "GET":
        return True
    return False


@app.middleware("http")
async def _access_guard(request: Request, call_next):
    """Two-layer auth: optional server access token + per-user session; admin-only paths enforced here."""

    if request.method == "OPTIONS" or not request.url.path.startswith("/api/"):
        return await call_next(request)
    # V3.10 external open API: /api/bridge/v1/* authenticates exclusively with API keys
    # (plus optional IP allowlist) in the bridge router — never with browser sessions.
    # Management routes (/api/bridge/* without /v1) still require a login session.
    if request.url.path.startswith("/api/bridge/v1/"):
        return await call_next(request)
    if request.url.path in PUBLIC_UPDATE_PATHS:
        return await call_next(request)
    token = _required_access_token()
    if token:
        supplied = request.headers.get("x-quantdesk-token", "").strip()
        if not supplied:
            # Backward compatibility: legacy clients sent the server token as Authorization Bearer.
            supplied = _bearer_token(request)
        if not supplied or not hmac.compare_digest(supplied, token):
            return JSONResponse({"detail": "需要访问口令：请在“服务器连接”里填写电脑端显示的访问口令。"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
    if request.url.path not in PUBLIC_API_PATHS:
        info = auth.get_session_user(_bearer_token(request))
        if not info:
            return JSONResponse({"detail": "请先登录账号（会话无效或已过期）。", "code": "login_required"}, status_code=401)
        request.state.user = info["user"]
        request.state.session = info["session"]
        if _is_admin_only(request) and info["user"].get("role") != "admin":
            return JSONResponse({"detail": "需要管理员权限：该功能仅管理员可用。"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    """V3.9.1 baseline hardening headers for the public web/API surface.

    CSP is intentionally not enabled yet (the terminal supports private/custom API origins and
    dynamic inline styles); it remains on the security roadmap in docs/SECURITY.md.
    """

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    # HSTS only over HTTPS. Cloudflare terminates TLS and forwards X-Forwarded-Proto to the origin.
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if request.url.scheme == "https" or proto == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.middleware("http")
async def _bridge_api_audit(request: Request, call_next):
    """V3.10: attribute every bridge management/external call to a user/key in api_audit."""

    try:
        response = await call_next(request)
    except Exception:
        try:
            open_bridge.record_http_audit(request, 500)
        except Exception:  # noqa: BLE001
            LOG.exception("Bridge API audit logging failed")
        raise
    if request.url.path.startswith(("/api/bridge/", "/api/admin/bridge/")):
        try:
            open_bridge.record_http_audit(request, response.status_code)
        except Exception:  # noqa: BLE001
            LOG.exception("Bridge API audit logging failed")
    return response


def _current_user(request: Request) -> dict[str, Any]:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录账号。")
    return user


def _current_admin(request: Request) -> dict[str, Any]:
    user = _current_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限。")
    return user


def _current_super(request: Request) -> dict[str, Any]:
    user = _current_admin(request)
    if not user.get("is_super"):
        raise HTTPException(status_code=403, detail="只有超级管理员可以执行该操作。")
    return user


def _current_session(request: Request) -> dict[str, Any]:
    return getattr(request.state, "session", None) or {}


def _admin_settings_body(actor: dict[str, Any]) -> dict[str, Any]:
    data = auth.get_system_settings()
    data["user_count"] = auth.count_users()
    data["can_edit"] = bool(actor.get("is_super"))
    return data


def _settings_for(request: Request) -> tuple[dict[str, Any], dict[str, Any] | None]:
    user = getattr(request.state, "user", None)
    if user:
        return auth.get_user_settings(user["id"]), user
    return load_settings(), None


def _client_meta(request: Request) -> tuple[str, str]:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else "")
    return ip[:120], request.headers.get("user-agent", "")[:400]


_AUTH_THROTTLE: dict[str, list[float]] = {}
_AUTH_THROTTLE_LOCK = threading.Lock()
# V3.9.1 brute-force limits for POST /api/auth/login (5-minute sliding window).
# - per client IP + normalized username: 10 attempts (existing behaviour)
# - per client IP overall: 40 attempts, so rotating usernames from one address is also capped.
LOGIN_ACCOUNT_LIMIT = 10
LOGIN_IP_LIMIT = 40
LOGIN_WINDOW_SECONDS = 300


def _throttle_allowed(key: str, *, limit: int = 10, window_seconds: int = 300) -> bool:
    """Small in-process brute-force guard for public auth endpoints."""

    now = time.time()
    with _AUTH_THROTTLE_LOCK:
        recent = [t for t in _AUTH_THROTTLE.get(key, []) if now - t < window_seconds]
        if len(recent) >= limit:
            _AUTH_THROTTLE[key] = recent
            return False
        recent.append(now)
        _AUTH_THROTTLE[key] = recent
        if len(_AUTH_THROTTLE) > 2000:
            for old_key in list(_AUTH_THROTTLE.keys())[:500]:
                if old_key != key:
                    _AUTH_THROTTLE.pop(old_key, None)
    return True


# Packaged mobile shell (Capacitor Android/iOS WebView) loads bundled assets from localhost
# and calls the PC backend over LAN. Restrict CORS to local shell origins only.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(https?://localhost(:\d+)?|capacitor://localhost|ionic://localhost|https?://127\.0\.0\.1(:\d+)?)$",
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-QuantDesk-Token", "Bypass-Tunnel-Reminder", "Ngrok-Skip-Browser-Warning"],
    allow_credentials=False,
)
# Public tunnel/mobile links benefit heavily from compressing the multi-megabyte /api/market JSON.
app.add_middleware(GZipMiddleware, minimum_size=800, compresslevel=5)
WEB_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=str(WEB_DIR)), name="assets")


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class SettingsRequest(BaseModel):
    capital: float = Field(ge=1_000, le=1_000_000_000)
    max_position_pct: float = Field(ge=5, le=100)
    max_exposure_pct: float = Field(70.0, ge=10, le=100)
    max_positions: int = Field(ge=1, le=10)
    risk_per_trade_pct: float = Field(ge=0.1, le=5)
    reward_risk_ratio: float = Field(ge=1, le=5)
    min_score: float = Field(ge=40, le=100)


class AIRequest(BaseModel):
    question: str = Field("", max_length=2000)


class AIChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1500)
    conversation_id: str | None = Field(None, max_length=80)


class AIConversationCreateRequest(BaseModel):
    title: str | None = Field(None, max_length=60)


class AIConversationUpdateRequest(BaseModel):
    title: str | None = Field(None, max_length=60)
    pinned: bool | None = None


class RegisterRequest(BaseModel):
    username: str = ""
    password: str = ""
    display_name: str | None = None
    device_id: str = ""


class LoginRequest(BaseModel):
    username: str = ""
    password: str = ""
    device_id: str = ""


class Login2FARequest(BaseModel):
    challenge: str = ""
    code: str = ""
    device_id: str = ""


class TotpSetupRequest(BaseModel):
    password: str = ""


class TotpCodeRequest(BaseModel):
    code: str = ""


class TotpDisableRequest(BaseModel):
    password: str = ""
    code: str = ""


class TotpRecoveryRequest(BaseModel):
    password: str = ""
    code: str = ""


class ChangePasswordRequest(BaseModel):
    current_password: str = ""
    new_password: str = ""


class AdminUserCreateRequest(BaseModel):
    username: str = ""
    password: str = ""
    display_name: str | None = None
    role: str = "user"


class AdminUserUpdateRequest(BaseModel):
    display_name: str | None = None
    role: str | None = None
    status: str | None = None
    password: str | None = None


class AdminSettingsRequest(BaseModel):
    # Deliberately typed as Any: auth.update_system_settings performs strict
    # type/range validation and returns Chinese 400 messages (no Pydantic coercion).
    allow_registration: Any = None
    max_users: Any = None
    max_sessions_per_user: Any = None


class LLMConfigRequest(BaseModel):
    provider: Literal["dsh_account", "openai_compatible"]
    model: str = Field(..., min_length=1, max_length=120)
    base_url: str = Field("", max_length=500)
    api_key: str | None = Field(None, max_length=500)


class CreateAccountRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=30)
    account_type: Literal["qmt_real", "manual_live"]
    initial_cash: float = Field(0, ge=0, le=1_000_000_000)
    broker: str = Field("", max_length=40)
    account_no: str = Field("", max_length=40)
    qmt_path: str = Field("", max_length=500)
    qmt_account_type: Literal["STOCK", "CREDIT"] = "STOCK"
    session_id: int | None = None


class AutomationRuleRequest(BaseModel):
    enabled: bool = False
    allow_risk_off: bool = False
    max_new_positions: int = Field(2, ge=1, le=10)
    max_position_pct: float = Field(25.0, ge=5, le=100)
    risk_pct: float = Field(1.0, ge=0.1, le=5)
    tp_mode: Literal["half", "all"] = "half"
    trail_pct: float = Field(5.0, ge=1, le=20)


class OrderRequest(BaseModel):
    symbol: str = Field(..., min_length=6, max_length=12)
    side: Literal["buy", "sell"]
    shares: int = Field(..., gt=0, le=10_000_000)
    price: float | None = Field(None, gt=0, le=1_000_000)
    order_type: Literal["LIMIT", "MARKET"] = "LIMIT"
    note: str = Field("", max_length=300)


class ConfirmFillRequest(BaseModel):
    fill_price: float | None = Field(None, gt=0, le=1_000_000)
    fill_shares: int | None = Field(None, gt=0, le=10_000_000)
    note: str = Field("", max_length=300)


class CancelOrderRequest(BaseModel):
    reason: str = Field("用户在账户中心撤单/作废", max_length=200)


class ResetAccountRequest(BaseModel):
    cash: float | None = Field(None, ge=1_000, le=1_000_000_000)


class AutomationRunRequest(BaseModel):
    account_id: str | None = None
    force: bool = False


class ConditionalStatusRequest(BaseModel):
    status: Literal["draft", "armed", "triggered", "canceled", "expired"]
    broker: str | None = Field(None, max_length=60)
    broker_ref: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=300)


class ConditionalGenerateRequest(BaseModel):
    force: bool = True


class StrategyBacktestRequest(BaseModel):
    strategy_id: str | None = Field(None, max_length=80)


class RulePlanRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    strategy_id: str = Field(..., min_length=1, max_length=80)
    shares: int | None = Field(None, ge=100, le=10_000_000)
    note: str = Field("", max_length=300)


class RulePlanSaveRequest(RulePlanRequest):
    pass


class RulePlanUpdateRequest(BaseModel):
    status: str | None = Field(None, max_length=20)
    note: str | None = Field(None, max_length=300)


class SimCreateRequest(BaseModel):
    strategy_id: str = Field(..., min_length=2, max_length=80)
    name: str | None = Field(None, max_length=80)
    initial_cash: float = Field(100000.0, ge=10000, le=10000000)
    max_positions: int = Field(5, ge=1, le=10)
    position_pct: float = Field(0.20, ge=0.05, le=0.5)


class SimRunRequest(BaseModel):
    force: bool = False


class DefenseModeRequest(BaseModel):
    mode: Literal["normal", "half", "paused"]
    reason: str = Field("", max_length=300)


class ReviewRunRequest(BaseModel):
    account_id: str | None = Field(None, max_length=80)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _normalize_symbol(raw: str) -> str:
    s = str(raw).strip().lower()
    if len(s) == 6 and s.isdigit():
        if s.startswith(("6", "5")):
            return "sh" + s
        if s.startswith(("0", "3", "1")):
            return "sz" + s
    if len(s) == 8 and s[:2] in {"sh", "sz"} and s[2:].isdigit():
        return s
    raise HTTPException(status_code=400, detail="请输入沪深交易所 6 位代码：A股如 000088/603383/688256，场内基金如 510300/159915/161725。北交所、B股、港股通、可转债不在当前范围。")


def _payload(http_request: Request | None = None, *, lite: bool = False) -> dict[str, Any]:
    try:
        if http_request is None:
            return get_service().build_market_payload(load_settings(), include_universe=not lite)
        settings, user = _settings_for(http_request)
        return get_service().build_market_payload(settings, user_id=user["id"] if user else None, include_universe=not lite)
    except QuantServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _prices() -> dict[str, float]:
    cache = get_service().cache or {}
    return {x["symbol"]: float(x["price"]) for x in cache.get("universe", []) if x.get("price") is not None}


def _universe_row(symbol: str) -> dict[str, Any]:
    cache = get_service().cache or {}
    row = next((x for x in cache.get("universe", []) if x["symbol"] == symbol), None)
    if row is None:
        # If no cache exists, fetch lazily and retry once.
        get_service().ensure_cache()
        cache = get_service().cache or {}
        row = next((x for x in cache.get("universe", []) if x["symbol"] == symbol), None)
    if row is None:
        raise HTTPException(status_code=404, detail="该证券不在当前沪深A股/场内基金快照中。当前范围仅含上交所、深交所人民币交易的A股与ETF/LOF/REITs/封闭基金；不含北交所、B股、港股通、可转债。")
    return row


def _accounts() -> list[dict[str, Any]]:
    return acct.list_accounts(_prices(), full=True)


def _account_or_404(account_id: str) -> dict[str, Any]:
    try:
        return acct.get_account(account_id, _prices())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账户不存在") from exc


def _map_action(fn):
    try:
        return fn()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Terminal basics
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", media_type="text/html; charset=utf-8")


@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    """Serve the PWA service worker at the origin root so its scope can cover `/`.

    V3.9.5 registered `/assets/sw.js` without a scope, leaving the SW at `/assets/` so
    navigations were never controlled and the shell cache was effectively unused.
    """

    path = WEB_DIR / "sw.js"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Service worker 尚未安装。")
    return FileResponse(
        path,
        media_type="application/javascript; charset=utf-8",
        headers={
            "Service-Worker-Allowed": "/",
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


@app.get("/admin", include_in_schema=False)
@app.get("/admin.html", include_in_schema=False)
def admin_page() -> FileResponse:
    path = WEB_DIR / "admin.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="管理端页面尚未安装。")
    return FileResponse(path, media_type="text/html; charset=utf-8")


@app.get("/api/health")
def health() -> dict[str, Any]:
    service = get_service()
    cache = service.cache
    try:
        accounts = _accounts()
    except Exception:  # noqa: BLE001
        accounts = []
    try:
        db_stat = db_module.db_stats()
        audit_chain = db_module.verify_audit_chain()
    except Exception as exc:  # noqa: BLE001
        db_stat, audit_chain = {"error": str(exc)}, {"ok": False}
    return {
        "ok": True,
        "version": __version__,
        "market_loaded": cache is not None,
        "market_fetched_at": cache.get("meta", {}).get("fetched_at") if cache else None,
        "universe_count": cache.get("meta", {}).get("universe_count") if cache else None,
        "eligible_count": cache.get("meta", {}).get("eligible_count") if cache else None,
        "advanced_count": len(cache.get("advanced", [])) if cache else 0,
        "deep_enriched": sum(1 for x in (cache.get("advanced", []) if cache else []) if x.get("deep")),
        "market_status": market_status(),
        "accounts_count": len(accounts),
        "db": {"schema": db_stat.get("schema_version"), "counts": db_stat.get("counts"), "audit_chain": audit_chain},
        "mode": "A-share + exchange-fund research; real QMT broker gateway (requires authorized terminal) + manual live ledger; no simulated default account",
        "stock_count": cache.get("meta", {}).get("stock_count") if cache else None,
        "fund_count": cache.get("meta", {}).get("fund_count") if cache else None,
        "fund_enriched": len(cache.get("fund_advanced", [])) if cache else 0,
        "qmt": qmt.qmt_runtime_status(),
        "real_broker_connected": any((a.get("broker_sync") or {}).get("connected") for a in accounts),
    }


@app.get("/api/network")
def network_info() -> dict[str, Any]:
    """Connection hints for mobile: LAN plus optional public tunnel URL and auth requirement."""

    port = int(os.environ.get("QUANTDESK_PORT") or 8765)
    bind_host = os.environ.get("QUANTDESK_BIND_HOST") or "127.0.0.1"
    lan_enabled = bind_host in {"0.0.0.0", "::", ""}
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            ips.add(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.4)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    valid = sorted(ip for ip in ips if ip and not ip.startswith(("127.", "169.254.", "0.")))
    preferred = [ip for ip in valid if ip.startswith(("192.168.", "10."))] + [ip for ip in valid if not ip.startswith(("192.168.", "10."))]
    port_part = "" if port == 80 else f":{port}"
    lan_urls = [f"http://{ip}{port_part}" for ip in preferred]
    public_url = os.environ.get("QUANTDESK_PUBLIC_URL", "").strip()
    if not public_url:
        try:
            p = DATA_DIR / "remote_url.txt"
            if p.exists():
                public_url = p.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        except OSError:
            public_url = ""
    provider = ""
    try:
        pp = DATA_DIR / "remote_provider.txt"
        if pp.exists():
            provider = pp.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except OSError:
        provider = ""
    auth_required = bool(_required_access_token())
    if public_url:
        public_url = public_url.rstrip("/")
    notice = "公网远程模式已开启：手机用任意网络填入公网HTTPS地址（访问口令按电脑端提示；已关闭时可留空，仍需账号登录）。" if public_url else ("局域网模式已开启：手机与电脑同一Wi-Fi，在手机App输入上方地址。" if lan_enabled else "当前仅本机监听(127.0.0.1)。手机接入请用 QuantDesk.exe --lan / --tunnel 或对应启动脚本。")
    if auth_required:
        notice += " 已启用访问口令保护。"
    else:
        notice += " 当前已关闭访问口令保护，仍需账号登录。"
    return {
        "bind_host": bind_host, "port": port, "lan_enabled": lan_enabled, "local_url": f"http://127.0.0.1{port_part}",
        "lan_urls": lan_urls, "public_url": public_url or None, "auth_required": auth_required,
        "provider": provider or None,
        "tunnel": provider or ("cloudflare_quick_tunnel" if public_url and "trycloudflare.com" in public_url else ("public_url" if public_url else None)),
        "notice": notice,
    }


def _auth_http(exc: auth.AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


# ---------------------------------------------------------------------------
# V3.9.2 Android in-app update manifest / APK download
# ---------------------------------------------------------------------------
_UPDATE_FILE_RE = re.compile(r"^[A-Za-z0-9._-]+\.apk$")
# V3.9.5 is the first release-signed Android build. Debug-signed clients (versionCode <= 44)
# cannot install it over the top (Android enforces the signing certificate), so /api/app/update
# must not advertise an auto-update they can never install; they get an explicit migration hint.
ANDROID_RELEASE_SIGNING_MIN_CODE = 45


def _app_update_dir() -> Path:
    """Directory holding the published update manifest and APK.

    Defaults to ``<DATA_DIR>/updates`` so it travels with portable data and is never inside the
    bundled EXE. ``QUANTDESK_UPDATE_DIR`` can override it for tests/ops.
    """

    override = os.environ.get("QUANTDESK_UPDATE_DIR", "").strip()
    return Path(override) if override else (Path(DATA_DIR) / "updates")


def _load_app_update() -> dict[str, Any] | None:
    """Read and validate the latest published Android update. Returns None when none is published."""

    manifest_path = _app_update_dir() / "latest.json"
    try:
        obj = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    try:
        version = str(obj.get("version") or "").strip()
        version_code = int(obj.get("versionCode") or 0)
        file_name = str(obj.get("fileName") or "").strip()
        size = int(obj.get("size") or 0)
        sha256 = str(obj.get("sha256") or "").strip().lower()
    except (TypeError, ValueError):
        return None
    if not version or len(version) > 40 or version_code <= 0:
        return None
    if not _UPDATE_FILE_RE.match(file_name) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
        return None
    apk_path = _app_update_dir() / file_name
    try:
        actual_size = apk_path.stat().st_size
    except OSError:
        return None
    if actual_size <= 0 or (size and actual_size != size):
        return None
    return {
        "version": version,
        "versionCode": version_code,
        "fileName": file_name,
        "size": actual_size,
        "sha256": sha256,
        "publishedAt": str(obj.get("publishedAt") or "")[:40],
        "notes": str(obj.get("notes") or "")[:2000],
        "downloadUrl": f"/api/app/download?v={version}",
    }


@app.get("/api/app/update")
def app_update(platform: str = "android", version_code: int = 0) -> JSONResponse:
    """Public update check for the mobile app; compares the client versionCode to the manifest."""

    latest = _load_app_update()
    platform = (platform or "android").strip().lower()
    if platform != "android" or latest is None:
        return JSONResponse(
            {"ok": True, "platform": platform or "android", "update_available": False, "latest": latest, "reason": "no_update_published" if latest is None else "unsupported_platform"},
            headers={"Cache-Control": "no-store"},
        )
    requested = max(0, int(version_code or 0))
    if latest["versionCode"] >= ANDROID_RELEASE_SIGNING_MIN_CODE and requested < ANDROID_RELEASE_SIGNING_MIN_CODE:
        return JSONResponse(
            {
                "ok": True,
                "platform": "android",
                "update_available": False,
                "latest": latest,
                "reason": "signature_migration_required",
                "migration_required": True,
                "message": "此版本起改用正式 release 签名。请卸载旧版后手动安装新版 APK；服务端账号与数据不受影响，应用内本地偏好和登录状态需重新建立。",
            },
            headers={"Cache-Control": "no-store"},
        )
    available = latest["versionCode"] > requested
    return JSONResponse(
        {"ok": True, "platform": "android", "update_available": available, "latest": latest},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/app/download")
def app_download(v: str = ""):
    """Serve the currently published APK. The client verifies SHA-256 and Android verifies signing."""

    latest = _load_app_update()
    if latest is None:
        raise HTTPException(status_code=404, detail="尚未发布客户端更新。")
    if v and v != latest["version"]:
        raise HTTPException(status_code=404, detail="该版本已被新版本替换，请重新检查更新。")
    apk_path = _app_update_dir() / latest["fileName"]
    return FileResponse(
        apk_path,
        media_type="application/vnd.android.package-archive",
        filename=f"QuantDesk-{latest['version']}.apk",
        headers={
            "Cache-Control": "no-store, max-age=0",
            "X-QuantDesk-SHA256": latest["sha256"],
            "X-QuantDesk-Size": str(latest["size"]),
        },
    )


# ---------------------------------------------------------------------------
# V3.6 Accounts: registration / login / sessions (DB-backed)
# ---------------------------------------------------------------------------
@app.get("/api/auth/status")
def auth_status_api() -> JSONResponse:
    data = auth.auth_status()
    data.update({"version": __version__, "schema": db_module.SCHEMA_VERSION})
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.post("/api/auth/register")
def auth_register(payload: RegisterRequest, http_request: Request) -> JSONResponse:
    ip, _ = _client_meta(http_request)
    if not _throttle_allowed(f"register:{ip}", limit=20, window_seconds=300):
        raise HTTPException(status_code=429, detail="注册尝试过于频繁，请稍后再试。")
    ip, ua = _client_meta(http_request)
    try:
        user, bootstrap = auth.register_user(payload.username, payload.password, payload.display_name)
        token, session = auth.create_session(user["id"], user_agent=ua, ip=ip, device_id=payload.device_id)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    if not bootstrap:
        auth.log_admin_event(user, "user.register", target_user=user, detail={"source": "self"})
    return JSONResponse(
        {"ok": True, "token": token, "user": user, "setup": bootstrap, "session": {**session, "current": True}},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, http_request: Request) -> JSONResponse:
    ip, _ = _client_meta(http_request)
    # Check the broader per-IP budget first so a blocked address does not consume username budget.
    if not _throttle_allowed(f"login-ip:{ip}", limit=LOGIN_IP_LIMIT, window_seconds=LOGIN_WINDOW_SECONDS):
        raise HTTPException(
            status_code=429,
            detail="该网络登录尝试次数过多，请 5 分钟后再试。",
            headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)},
        )
    throttle_key = f"login:{ip}:{str(payload.username or '').strip().lower()[:64]}"
    if not _throttle_allowed(throttle_key, limit=LOGIN_ACCOUNT_LIMIT, window_seconds=LOGIN_WINDOW_SECONDS):
        raise HTTPException(
            status_code=429,
            detail="登录尝试次数过多，请 5 分钟后再试。",
            headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)},
        )
    try:
        user = auth.authenticate(payload.username, payload.password)
        ip, ua = _client_meta(http_request)
        if auth.is_totp_enabled(user["id"]):
            challenge = auth.create_login_challenge(user["id"], ip=ip, user_agent=ua, device_id=payload.device_id)
            return JSONResponse(
                {
                    "ok": True,
                    "requires_totp": True,
                    "challenge": challenge,
                    "expires_in": auth.TOTP_CHALLENGE_SECONDS,
                    "username": user["username"],
                },
                headers={"Cache-Control": "no-store"},
            )
        token, session = auth.create_session(user["id"], user_agent=ua, ip=ip, device_id=payload.device_id)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    return JSONResponse(
        {"ok": True, "token": token, "user": user, "session": {**session, "current": True}},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/auth/login/2fa")
def auth_login_2fa(payload: Login2FARequest, http_request: Request) -> JSONResponse:
    """Second step of login for accounts with TOTP enabled: challenge + TOTP/recovery code."""

    ip, ua = _client_meta(http_request)
    if not _throttle_allowed(f"login2fa:{ip}", limit=20, window_seconds=LOGIN_WINDOW_SECONDS):
        raise HTTPException(
            status_code=429,
            detail="两步验证尝试次数过多，请 5 分钟后再试。",
            headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)},
        )
    challenge = auth.get_login_challenge(payload.challenge)
    if not challenge:
        raise HTTPException(status_code=401, detail="两步验证已过期或尝试次数过多，请返回重新登录。")
    user = auth.get_user(challenge["user_id"])
    if not user or user.get("status") != "active":
        auth.delete_login_challenge(payload.challenge)
        raise HTTPException(status_code=403 if user else 401, detail="账号不可用或已停用，无法完成登录。")
    method = auth.verify_totp_for_user(user["id"], payload.code)
    if not method:
        attempts = auth.increment_login_challenge_attempts(payload.challenge)
        auth.log_admin_event(user, "auth.login_2fa_failed", target_user=user, detail={"ip": ip, "attempts": attempts})
        if attempts >= auth.TOTP_CHALLENGE_MAX_ATTEMPTS:
            raise HTTPException(status_code=401, detail="验证码错误次数过多，请返回重新登录。")
        raise HTTPException(status_code=401, detail="验证码或恢复码不正确，请重试。")
    try:
        token, session = auth.create_session(
            user["id"],
            user_agent=challenge.get("user_agent") or ua,
            ip=challenge.get("ip") or ip,
            device_id=challenge.get("device_id") or payload.device_id,
        )
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.delete_login_challenge(payload.challenge)
    auth.log_admin_event(
        user,
        "auth.login_2fa",
        target_user=user,
        detail={"method": method, "ip": ip, "device_id": str(challenge.get("device_id") or payload.device_id or "")[:80]},
    )
    return JSONResponse(
        {"ok": True, "token": token, "user": user, "session": {**session, "current": True}},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/auth/me")
def auth_me(http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    return JSONResponse(
        {
            "user": user,
            "session": _current_session(http_request),
            "limits": auth.get_limits(),
            "active_sessions": auth.count_active_sessions(user["id"]),
            "totp_enabled": auth.is_totp_enabled(user["id"]),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/auth/logout")
def auth_logout(http_request: Request) -> JSONResponse:
    revoked = auth.revoke_session_by_token(_bearer_token(http_request))
    return JSONResponse({"ok": True, "revoked": revoked}, headers={"Cache-Control": "no-store"})


@app.post("/api/auth/change-password")
def auth_change_password(payload: ChangePasswordRequest, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    session = _current_session(http_request)
    try:
        revoked = auth.change_password(user["id"], payload.current_password, payload.new_password, keep_session_id=session.get("id"))
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    return JSONResponse(
        {"ok": True, "revoked_other_sessions": revoked, "message": "密码已修改，其他设备已退出登录。"},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/auth/totp/status")
def auth_totp_status(http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    return JSONResponse({"ok": True, **auth.totp_status(user["id"])}, headers={"Cache-Control": "no-store"})


@app.post("/api/auth/totp/setup")
def auth_totp_setup(payload: TotpSetupRequest, http_request: Request) -> JSONResponse:
    """Generate a pending TOTP secret + QR after re-checking the current password."""

    user = _current_user(http_request)
    try:
        auth.verify_current_password(user["id"], payload.password)
        data = auth.begin_totp_setup(user["id"], user["username"])
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    return JSONResponse({"ok": True, **data}, headers={"Cache-Control": "no-store"})


@app.post("/api/auth/totp/enable")
def auth_totp_enable(payload: TotpCodeRequest, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    try:
        recovery_codes = auth.confirm_totp_enable(user["id"], payload.code)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(user, "auth.totp_enable", target_user=user, detail={"method": "totp"})
    return JSONResponse(
        {
            "ok": True,
            "enabled": True,
            "recovery_codes": recovery_codes,
            "message": "两步验证已开启。请立即保存一次性恢复码；以后新设备登录时需输入验证码或恢复码。",
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/auth/totp/disable")
def auth_totp_disable(payload: TotpDisableRequest, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    try:
        auth.disable_totp(user["id"], payload.password, payload.code)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(user, "auth.totp_disable", target_user=user, detail={"method": "totp"})
    return JSONResponse({"ok": True, "enabled": False, "message": "两步验证已关闭。"}, headers={"Cache-Control": "no-store"})


@app.post("/api/auth/totp/recovery-codes")
def auth_totp_recovery_codes(payload: TotpRecoveryRequest, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    try:
        codes = auth.regenerate_recovery_codes(user["id"], payload.password, payload.code)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(user, "auth.totp_recovery_codes", target_user=user, detail={"count": len(codes)})
    return JSONResponse({"ok": True, "recovery_codes": codes}, headers={"Cache-Control": "no-store"})


@app.get("/api/auth/sessions")
def auth_own_sessions(http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    session = _current_session(http_request)
    return JSONResponse(
        {
            "sessions": auth.list_own_sessions(user["id"], session.get("id")),
            "limit": auth.get_limits()["max_sessions_per_user"],
        },
        headers={"Cache-Control": "no-store"},
    )


@app.delete("/api/auth/sessions/{session_id}")
def auth_own_session_revoke(session_id: str, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    session = _current_session(http_request)
    ok = auth.revoke_own_session(user["id"], session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="会话不存在或已失效。")
    return JSONResponse(
        {"ok": True, "sessions": auth.list_own_sessions(user["id"], session.get("id"))},
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# V3.6 Admin console APIs (admin-only enforced in middleware + handler)
# ---------------------------------------------------------------------------
@app.get("/api/admin/overview")
def admin_overview(http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    session = _current_session(http_request)
    stats = auth.overview_counts()
    try:
        db_stat = db_module.db_stats()
    except Exception as exc:  # noqa: BLE001
        db_stat = {"error": str(exc), "counts": {}, "size_bytes": 0, "schema_version": db_module.SCHEMA_VERSION}
    stats["db_size_mb"] = round(float(db_stat.get("size_bytes") or 0) / 1048576.0, 2)
    stats["allow_registration"] = auth.allow_registration()
    settings_now = auth.get_system_settings()
    stats["max_users"] = settings_now["max_users"]
    stats["max_sessions_per_user"] = settings_now["max_sessions_per_user"]
    try:
        net = network_info()
    except Exception:  # noqa: BLE001
        net = {}
    stats["public_url"] = net.get("public_url")
    llm = llm_status()
    server = {
        "version": __version__,
        "schema": db_module.SCHEMA_VERSION,
        "public_url": net.get("public_url"),
        "lan_urls": net.get("lan_urls", []),
        "bind_host": net.get("bind_host"),
        "port": net.get("port"),
        "auth_required": bool(_required_access_token()),
        "llm_model": llm.get("model_display") or llm.get("model") or "未配置",
        "llm_connected": bool(llm.get("connected")),
        "provider": net.get("tunnel"),
    }
    return JSONResponse(
        {
            "version": __version__,
            "schema": db_module.SCHEMA_VERSION,
            "viewer": actor,
            "stats": stats,
            "server": server,
            "db": {"size_bytes": db_stat.get("size_bytes"), "path": db_stat.get("path"), "counts": db_stat.get("counts") or {}},
            "users": auth.list_users()[:8],
            "sessions": auth.list_admin_sessions(session.get("id"))[:8],
            "events": auth.list_admin_events(12),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/admin/users")
def admin_users(q: str | None = None) -> JSONResponse:
    users = auth.list_users(q)
    return JSONResponse({"users": users, "total": len(users)}, headers={"Cache-Control": "no-store"})


@app.post("/api/admin/users")
def admin_user_create(payload: AdminUserCreateRequest, http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    if payload.role not in {"admin", "user"}:
        raise HTTPException(status_code=400, detail="角色只能是 admin 或 user。")
    # Permission-first: a regular admin asking to create an admin is always 403,
    # regardless of validation issues, duplicates or the user cap.
    if payload.role == "admin" and not actor.get("is_super"):
        raise HTTPException(status_code=403, detail="只有超级管理员可以创建或设置管理员账号。")
    try:
        user, _ = auth.register_user(payload.username, payload.password, payload.display_name, role=payload.role, created_by=actor["id"], actor=actor)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(actor, "user.create", target_user=user, detail={"role": user["role"]})
    return JSONResponse({"ok": True, "user": user, "users": auth.list_users()}, headers={"Cache-Control": "no-store"})


@app.patch("/api/admin/users/{user_id}")
def admin_user_update(user_id: str, payload: AdminUserUpdateRequest, http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    fields = payload.model_dump(exclude_unset=True)
    try:
        user = auth.update_user(
            actor,
            user_id,
            display_name=fields.get("display_name"),
            role=fields.get("role"),
            status=fields.get("status"),
            password=fields.get("password"),
        )
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    action = "user.reset_password" if fields.get("password") is not None else "user.update"
    detail = {k: v for k, v in fields.items() if k != "password"}
    if fields.get("password") is not None:
        detail["password_reset"] = True
    auth.log_admin_event(actor, action, target_user=user, detail=detail)
    return JSONResponse({"ok": True, "user": user, "users": auth.list_users()}, headers={"Cache-Control": "no-store"})


@app.delete("/api/admin/users/{user_id}")
def admin_user_delete(user_id: str, http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    try:
        target = auth.get_user(user_id)
        username = auth.delete_user(actor, user_id)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(actor, "user.delete", target_user=target or {"id": user_id, "username": username}, detail={})
    return JSONResponse({"ok": True, "deleted": user_id, "username": username, "users": auth.list_users()}, headers={"Cache-Control": "no-store"})


@app.post("/api/admin/users/{user_id}/revoke-sessions")
def admin_user_revoke_sessions(user_id: str, http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    target = auth.get_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在。")
    if target["id"] != actor.get("id") and target["role"] == "admin" and not actor.get("is_super"):
        raise HTTPException(status_code=403, detail="只有超级管理员可以管理管理员账号。")
    revoked = auth.revoke_user_sessions(user_id)
    auth.log_admin_event(actor, "user.revoke_sessions", target_user=target, detail={"revoked": revoked})
    session = _current_session(http_request)
    return JSONResponse(
        {"ok": True, "revoked": revoked, "sessions": auth.list_admin_sessions(session.get("id"))},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/admin/users/{user_id}/reset-totp")
def admin_user_reset_totp(user_id: str, http_request: Request) -> JSONResponse:
    """Reset a member's TOTP when their authenticator and recovery codes are both lost."""

    actor = _current_admin(http_request)
    target = auth.get_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在。")
    try:
        revoked = auth.admin_reset_totp(actor, user_id)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(actor, "user.reset_totp", target_user=target, detail={"revoked_sessions": revoked})
    return JSONResponse(
        {"ok": True, "reset": True, "revoked_sessions": revoked, "users": auth.list_users()},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/admin/sessions")
def admin_sessions(http_request: Request) -> JSONResponse:
    session = _current_session(http_request)
    sessions = auth.list_admin_sessions(session.get("id"))
    return JSONResponse({"sessions": sessions, "total": len(sessions)}, headers={"Cache-Control": "no-store"})


@app.delete("/api/admin/sessions/{session_id}")
def admin_session_revoke(session_id: str, http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    current = _current_session(http_request)
    if session_id == current.get("id"):
        raise HTTPException(status_code=400, detail="当前会话请在右上角“退出登录”；不能在这里撤销自己。")
    owner = auth.get_session_owner(session_id)
    if not owner:
        raise HTTPException(status_code=404, detail="会话不存在或已失效。")
    if owner["id"] != actor.get("id") and owner["role"] == "admin" and not actor.get("is_super"):
        raise HTTPException(status_code=403, detail="只有超级管理员可以管理管理员账号。")
    ok = auth.revoke_admin_session(session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="会话不存在或已失效。")
    auth.log_admin_event(actor, "session.revoke", detail={"session_id": session_id})
    return JSONResponse({"ok": True, "sessions": auth.list_admin_sessions(current.get("id"))}, headers={"Cache-Control": "no-store"})


@app.get("/api/admin/settings")
def admin_settings_get(http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    return JSONResponse(_admin_settings_body(actor), headers={"Cache-Control": "no-store"})


@app.patch("/api/admin/settings")
def admin_settings_update(payload: AdminSettingsRequest, http_request: Request) -> JSONResponse:
    actor = _current_admin(http_request)
    fields = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="请至少提供一项系统设置。")
    try:
        auth.update_system_settings(actor, **fields)
    except auth.AuthError as exc:
        raise _auth_http(exc) from exc
    auth.log_admin_event(actor, "settings.update", detail=fields)
    return JSONResponse(_admin_settings_body(actor), headers={"Cache-Control": "no-store"})


@app.get("/api/admin/events")
def admin_events(limit: int = 50) -> JSONResponse:
    return JSONResponse({"events": auth.list_admin_events(limit)}, headers={"Cache-Control": "no-store"})


@app.get("/api/market")
def market(http_request: Request, lite: bool = False) -> JSONResponse:
    # V3.9: opening the app returns the cached snapshot immediately (lite=1 skips the 5MB universe)
    # and starts a background refresh if the snapshot is stale; clients poll /api/market/meta.
    service = get_service()
    try:
        service.maybe_auto_refresh()
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(_payload(http_request, lite=lite), headers={"Cache-Control": "no-store"})


@app.get("/api/market/meta")
def market_meta() -> JSONResponse:
    """Lightweight freshness probe (~300 bytes) used by the client instead of polling 6MB JSON."""

    service = get_service()
    try:
        service.maybe_auto_refresh()
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(service.market_head(), headers={"Cache-Control": "no-store"})


@app.get("/api/market/universe")
def market_universe() -> JSONResponse:
    """Compact array-encoded universe (about 1.6MB JSON / 0.3MB gzip) for select/screener."""

    service = get_service()
    try:
        service.maybe_auto_refresh()
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(service.build_universe_payload(), headers={"Cache-Control": "no-store"})


@app.post("/api/refresh")
def refresh_market(http_request: Request, lite: bool = False) -> JSONResponse:
    service = get_service()
    try:
        service.refresh(force=True)
    except Exception as exc:  # noqa: BLE001
        if service.cache is None:
            raise HTTPException(status_code=503, detail=f"全市场刷新失败：{exc}") from exc
    payload = _payload(http_request, lite=lite)
    if service.last_error:
        payload["warning"] = f"刷新异常，仍展示上次快照：{service.last_error}"
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@app.post("/api/settings")
def save_strategy_settings(request: SettingsRequest, http_request: Request) -> JSONResponse:
    try:
        clean = clean_settings(request.model_dump())
        user = _current_user(http_request)
        auth.save_user_settings(user["id"], clean)
        # Keep the legacy global settings file in sync with the admin's parameters so the
        # background automation worker (system-level QMT/manual-live rules) uses the same plan.
        if user.get("role") == "admin":
            save_settings(clean)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(_payload(http_request), headers={"Cache-Control": "no-store"})


@app.post("/api/settings/reset")
def reset_strategy_settings(http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    auth.save_user_settings(user["id"], DEFAULT_SETTINGS)
    if user.get("role") == "admin":
        save_settings(DEFAULT_SETTINGS)
    return JSONResponse(_payload(http_request), headers={"Cache-Control": "no-store"})


@app.get("/api/db/stats")
def db_stats() -> dict[str, Any]:
    return {**db_module.db_stats(), "audit_chain": db_module.verify_audit_chain()}


# ---------------------------------------------------------------------------
# Stock detail + AI
# ---------------------------------------------------------------------------
@app.get("/api/stock/{symbol}")
def stock_detail(symbol: str, http_request: Request) -> JSONResponse:
    try:
        detail = get_service().get_stock_detail(_normalize_symbol(symbol), _settings_for(http_request)[0])
        return JSONResponse(detail, headers={"Cache-Control": "no-store"})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except QuantServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/ai/analyze")
def ai_market_analysis(request: AIRequest, http_request: Request) -> JSONResponse:
    service = get_service()
    user = _current_user(http_request)
    try:
        service.ensure_cache()
        record = service.analyze_market(_settings_for(http_request)[0], question=request.question, user_id=user["id"])
        return JSONResponse(record, headers={"Cache-Control": "no-store"})
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except QuantServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/stock/{symbol}/ai")
def ai_stock_analysis(symbol: str, request: AIRequest, http_request: Request) -> JSONResponse:
    try:
        record = get_service().analyze_stock(_normalize_symbol(symbol), _settings_for(http_request)[0], question=request.question)
        return JSONResponse(record, headers={"Cache-Control": "no-store"})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except QuantServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/ai/latest")
def ai_latest(http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    return JSONResponse({"ai": get_service().get_ai_latest_for_user(user["id"])}, headers={"Cache-Control": "no-store"})


@app.get("/api/ai/conversation")
def ai_conversation(http_request: Request, conversation_id: str | None = None) -> JSONResponse:
    try:
        user = _current_user(http_request)
        return JSONResponse(get_service().get_ai_conversation(conversation_id, user_id=user["id"]), headers={"Cache-Control": "no-store"})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except QuantServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/ai/conversations")
def ai_conversations_list(http_request: Request) -> JSONResponse:
    """All saved conversations (for multi-chat history / keep / delete)."""

    user = _current_user(http_request)
    return JSONResponse({"conversations": get_service().list_ai_conversations(user_id=user["id"])}, headers={"Cache-Control": "no-store"})


@app.post("/api/ai/conversations")
def ai_conversations_create(http_request: Request, request: AIConversationCreateRequest | None = None) -> JSONResponse:
    try:
        user = _current_user(http_request)
        data = get_service().create_ai_conversation(request.title if request else None, user_id=user["id"])
        return JSONResponse({"ok": True, "data": data, "conversation": data["conversation"], "messages": data["messages"], "conversations": get_service().list_ai_conversations(user_id=user["id"])})
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Create AI conversation failed")
        raise HTTPException(status_code=500, detail=f"新建对话失败：{exc}") from exc


@app.patch("/api/ai/conversations/{conversation_id}")
def ai_conversations_update(conversation_id: str, request: AIConversationUpdateRequest, http_request: Request) -> JSONResponse:
    try:
        user = _current_user(http_request)
        data = get_service().update_ai_conversation(conversation_id, title=request.title, pinned=request.pinned, user_id=user["id"])
        return JSONResponse({"ok": True, "data": data, "conversation": data["conversation"], "conversations": get_service().list_ai_conversations(user_id=user["id"])})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Update AI conversation failed")
        raise HTTPException(status_code=500, detail=f"更新对话失败：{exc}") from exc


@app.delete("/api/ai/conversations/{conversation_id}")
def ai_conversations_delete(conversation_id: str, http_request: Request) -> JSONResponse:
    try:
        user = _current_user(http_request)
        return JSONResponse({"ok": True, **get_service().delete_ai_conversation(conversation_id, user_id=user["id"])})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Delete AI conversation failed")
        raise HTTPException(status_code=500, detail=f"删除对话失败：{exc}") from exc


@app.post("/api/ai/chat")
def ai_chat(request: AIChatRequest, http_request: Request):
    """SSE streaming follow-up chat with persistent SQLite conversation memory."""

    service = get_service()
    user = _current_user(http_request)
    settings = _settings_for(http_request)[0]

    def event_stream():
        try:
            for ev in service.stream_ai_chat(request.question, request.conversation_id, settings, user_id=user["id"]):
                yield "data: " + json.dumps(ev, ensure_ascii=False, default=str) + "\n\n"
        except LLMError as exc:
            yield "data: " + json.dumps({"type": "error", "message": str(exc)}, ensure_ascii=False) + "\n\n"
        except Exception as exc:  # noqa: BLE001
            LOG.exception("AI chat stream failed")
            yield "data: " + json.dumps({"type": "error", "message": f"AI追问失败：{type(exc).__name__}: {str(exc)[:260]}"}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@app.get("/api/llm")
def llm_get() -> dict[str, Any]:
    return llm_status()


@app.post("/api/llm/config")
def llm_config(request: LLMConfigRequest) -> JSONResponse:
    try:
        payload: dict[str, Any] = request.model_dump(exclude_none=True)
        status = update_llm_config(payload)
        return JSONResponse({"ok": True, "llm": status})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/llm/test")
def llm_test() -> JSONResponse:
    from .llm import call_llm

    try:
        result = call_llm(
            system="你是连接测试助手，只输出JSON，不要输出其他任何文字。",
            user='请只返回 {"ok": true, "message": "模型连接正常"}。',
            max_tokens=200,
        )
        return JSONResponse({"ok": True, "result": result["text"][:500], "model": result["model_display"], "elapsed_seconds": result["elapsed_seconds"]})
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Accounts / broker capability registry
# ---------------------------------------------------------------------------
@app.get("/api/conditional")
def conditional_workspace(http_request: Request, group_id: str | None = None) -> JSONResponse:
    payload = _payload(http_request)
    try:
        data = conditional_orders.workspace(payload, group_id)
        return JSONResponse(_json_accounts(data), headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/conditional/generate")
def conditional_generate(request: ConditionalGenerateRequest, http_request: Request) -> JSONResponse:
    payload = _payload(http_request)
    try:
        conditional_orders.ensure_package(payload, force=request.force)
        data = conditional_orders.workspace(payload)
        return JSONResponse(_json_accounts({**data, "message": "已按最新快照与当前策略参数生成券商条件单填写清单；请在券商App中手动设置并回填本地状态。", "audit_chain": db_module.verify_audit_chain()}))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/conditional/legs/{leg_id}/status")
def conditional_leg_status(leg_id: str, request: ConditionalStatusRequest, http_request: Request) -> JSONResponse:
    try:
        conditional_orders.update_leg_status(leg_id, status=request.status, broker=request.broker, broker_ref=request.broker_ref, note=request.note)
        payload = _payload(http_request)
        data = conditional_orders.workspace(payload)
        return JSONResponse(_json_accounts({**data, "message": f"本地状态已更新为「{conditional_orders.STATUS_LABEL[request.status]}」；仅记录本地跟踪，不会改变券商端条件单。", "audit_chain": db_module.verify_audit_chain()}))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/conditional/export")
def conditional_export(http_request: Request, group_id: str | None = None, format: str = "txt") -> Response:
    fmt = "csv" if str(format).lower() == "csv" else "txt"
    try:
        text, media, filename = conditional_orders.export_group(_payload(http_request), group_id=group_id, fmt=fmt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    from urllib.parse import quote

    return Response(content=text, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}", "Cache-Control": "no-store"})


def _brokers() -> list[dict[str, Any]]:
    rt = qmt.qmt_runtime_status()
    return [
        {
            "id": "qmt_real", "name": "QMT / miniQMT 官方柜台 · 真实券商账户", "status": "available" if rt["installed"] else "missing",
            "badge": "实盘直连 · xtquant " + str(rt.get("version") or "未安装"), "can_trade": True, "can_auto": "qmt_live",
            "description": "通过券商官方授权的 xtquant/QMT 终端读取真实资产、持仓、委托、成交并写入 SQLite；真实限价委托/撤单直达 QMT，不会把未成交当成交。需券商开通、官方QMT/miniQMT已启动登录并填写 userdata_mini 路径。",
            "runtime": rt,
        },
        {
            "id": "manual_live", "name": "真实券商 · 人工确认账本（无QMT权限时）", "status": "available",
            "badge": "真实成交回填 · 官方App手动下单", "can_trade": True, "can_auto": "pending_manual",
            "description": "不模拟交易：仅登记真实券商账户的已实现成交/持仓账本；你在券商官方App真实成交后回填价格、股数、部分成交，写入 SQLite。不读取密码、不操控App。适合尚未获批QMT权限的账户。",
        },
    ]


def _accounts_response() -> dict[str, Any]:
    accounts = _accounts()
    stats = db_module.db_stats()
    brokers = _brokers()
    return _json_accounts({"accounts": accounts, "brokers": brokers, "qmt_runtime": qmt.qmt_runtime_status(), "audit_chain": db_module.verify_audit_chain(), "db": {"path": "data/quant/quantdesk.db", "counts": stats["counts"], "engine": "SQLite WAL", "schema_version": stats["schema_version"]}, "real_broker_connected": any(a.get("broker_sync", {}).get("connected") for a in accounts), "paper_enabled": False})


def _json_accounts(payload: dict[str, Any]) -> dict[str, Any]:
    # Accounts contain only JSON-native types; use the same encoder as JSONResponse.
    import json

    return json.loads(json.dumps(payload, ensure_ascii=False, default=str))


@app.get("/api/accounts")
def accounts_list() -> JSONResponse:
    return JSONResponse(_accounts_response(), headers={"Cache-Control": "no-store"})


@app.post("/api/accounts")
def account_create(request: CreateAccountRequest) -> JSONResponse:
    data = _map_action(lambda: acct.create_account(request.model_dump()))
    msg = "QMT 实盘账户已登记；请点击“同步券商”连接官方终端并拉取真实资产/持仓。" if request.account_type == "qmt_real" else "真实券商人工账本已创建；请用券商官方App真实成交后回填，不要录入虚构成交。"
    return JSONResponse({"account": data, "accounts": _accounts(), "message": msg})


@app.get("/api/accounts/{account_id}")
def account_detail(account_id: str) -> JSONResponse:
    data = _map_action(lambda: _account_or_404(account_id))
    return JSONResponse({"account": data})


@app.post("/api/accounts/{account_id}/reset")
def account_reset(account_id: str, request: ResetAccountRequest) -> JSONResponse:
    data = _map_action(lambda: acct.reset_paper_account(account_id, request.cash))
    return JSONResponse({"account": data, "accounts": _accounts(), "message": "模拟账户已重置，自动规则已关闭。"})


@app.post("/api/accounts/{account_id}/sync")
def account_sync(account_id: str) -> JSONResponse:
    try:
        res = broker_service.sync_qmt_account(account_id)
        return JSONResponse({"ok": True, "result": res, "account": res["account"], "accounts": _accounts(), "message": f"已同步 QMT 真实资产/持仓/委托/成交：{res['counts']}。数据已写入 SQLite。", "audit_chain": db_module.verify_audit_chain()})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        # Return updated connection diagnostics along with the failure reason.
        acc = None
        try:
            acc = _account_or_404(account_id)
        except HTTPException:
            pass
        raise HTTPException(status_code=400, detail={"message": str(exc), "account": acc})


@app.post("/api/accounts/{account_id}/automation")
def account_automation(account_id: str, request: AutomationRuleRequest) -> JSONResponse:
    data = _map_action(lambda: acct.update_automation(account_id, request.model_dump()))
    return JSONResponse({"account": data, "accounts": _accounts(), "message": data["automation"]["last_message"]})


@app.post("/api/accounts/{account_id}/orders")
def account_order(account_id: str, request: OrderRequest) -> JSONResponse:
    symbol = _normalize_symbol(request.symbol)
    row = _universe_row(symbol)
    _account_or_404(account_id)
    side = request.side
    if side == "buy":
        reason = str(row.get("reason") or "")
        if any(k in reason for k in ["停牌", "ST", "新股", "涨停", "跌停"]):
            raise HTTPException(status_code=400, detail=f"风控拒绝买入：该标的当前状态为「{reason}」。")
    price = request.price if request.price is not None else row.get("price")
    if price is None:
        raise HTTPException(status_code=400, detail="未取得最新价，请填写委托价")
    mode = get_account_mode(account_id)
    if mode == "qmt_real":
        res = _map_action(lambda: broker_service.submit_qmt_order(account_id, symbol=symbol, name=str(row["name"]), side=side, shares=request.shares, price=float(price), order_type=request.order_type, source="manual", reason=request.note or "手动实盘委托"))
        return JSONResponse({"order_id": res["order_id"], "broker_order_id": res.get("broker_order_id"), "status": res["status"], "result": {"broker_submitted": True}, "account": _account_or_404(account_id), "accounts": _accounts(), "message": "QMT 实盘委托已提交至券商；已自动同步委托状态。真实成交以券商回报为准，未成交不会记为持仓。"})
    if mode != "manual_live":
        raise HTTPException(status_code=400, detail="模拟账户入口已停用；请连接真实券商 QMT 或使用真实人工确认账本。")
    res = _map_action(lambda: acct.place_order(account_id, symbol=symbol, name=str(row["name"]), side=side, shares=request.shares, price=float(price), order_type=request.order_type, source="manual", reason=request.note))
    msg = "已生成实盘人工待办单；请在券商官方 App 真实提交并成交后回到此处回填。"
    return JSONResponse({"order_id": res["order_id"], "status": res["status"], "result": res["result"], "account": _account_or_404(account_id), "accounts": _accounts(), "message": msg})


def get_account_mode(account_id: str) -> str:
    return str(_account_or_404(account_id)["account_type"])


@app.post("/api/orders/{order_id}/confirm")
def order_confirm(order_id: str, request: ConfirmFillRequest) -> JSONResponse:
    res = _map_action(lambda: acct.confirm_manual_fill(order_id, fill_price=request.fill_price, fill_shares=request.fill_shares, note=request.note))
    return JSONResponse({"order_id": res["order_id"], "status": res["status"], "result": res["result"], "account": res["account"], "accounts": _accounts(), "message": "已按你在券商官方 App 的真实成交回填，实盘人工账本与 SQLite 已更新。"})


@app.post("/api/orders/{order_id}/cancel")
def order_cancel(order_id: str, request: CancelOrderRequest) -> JSONResponse:
    with db_module.read_conn() as conn:
        orow = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not orow:
        raise HTTPException(status_code=404, detail="订单不存在")
    mode = get_account_mode(orow["account_id"])
    if mode == "qmt_real":
        res = _map_action(lambda: broker_service.cancel_qmt_order(order_id, request.reason))
        return JSONResponse({"order_id": order_id, "status": "cancel_requested", "account": res["account"], "accounts": _accounts(), "message": "已向 QMT 发送撤单请求并同步券商状态；最终是否撤单成功以券商回报为准。"})
    res = _map_action(lambda: acct.cancel_order(order_id, request.reason))
    return JSONResponse({"order_id": res["order_id"], "status": res["status"], "account": res["account"], "accounts": _accounts(), "message": "真实人工待办订单已作废；若已在券商App提交，请到官方App撤单并以券商回报为准。"})


@app.get("/api/audit")
def audit_logs(account_id: str | None = None, limit: int = 80) -> JSONResponse:
    limit = max(1, min(int(limit), 300))
    return JSONResponse({"logs": db_module.list_audit(account_id, limit), "chain": db_module.verify_audit_chain()})


@app.post("/api/automation/run")
def automation_run(request: AutomationRunRequest) -> JSONResponse:
    try:
        result = get_autotrader().run_cycle(request.account_id, force=request.force)
        accounts = _accounts()
        return JSONResponse({"result": result, "accounts": accounts, "audit_chain": db_module.verify_audit_chain()})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except QuantServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Manual automation run failed")
        raise HTTPException(status_code=500, detail=f"自动交易演练失败：{exc}") from exc


@app.get("/api/automation/status")
def automation_status() -> dict[str, Any]:
    trader = get_autotrader()
    return {"last_cycle": trader.last_cycle, "trading_now": is_trading_time(), "time": iso_now()}


# ---------------------------------------------------------------------------
# V3.2 Strategy lab (同花顺-style indicator rules + honest backtests)
# ---------------------------------------------------------------------------
def _report_summary(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": payload.get("id"), "name": payload.get("name"), "group": payload.get("group"),
        "source": payload.get("source", ""), "buy_cn": payload.get("buy_cn", ""), "sell_cn": payload.get("sell_cn", ""),
        "ths_buy": payload.get("ths_buy", payload.get("buy_cn", "")), "ths_sell": payload.get("ths_sell", payload.get("sell_cn", "")),
        "display_rule": payload.get("display_rule", ""), "definition": payload.get("definition", ""),
        "thesis": payload.get("thesis", ""), "flow_required": payload.get("flow_required", False),
        "stop_loss_pct": payload.get("stop_loss_pct"), "trail_stop_pct": payload.get("trail_stop_pct"),
        "max_hold_days": payload.get("max_hold_days"), "max_entry_gap_pct": payload.get("max_entry_gap_pct"),
        "backtest_window": payload.get("backtest_window"), "window_note": payload.get("window_note", ""),
        "generated_at": payload.get("generated_at"),
        "windows": {k: (payload.get(k) or {}).get("metrics", {}) for k in ("full", "train", "oos")},
        "validated": payload.get("group") == "improved" and not payload.get("flow_required", False),
    }


def _strategy_index() -> list[dict[str, Any]]:
    catalog = strategy_lab.public_catalog()
    with db_module.read_conn() as conn:
        rows = {r["strategy_id"]: dict(r) for r in conn.execute("SELECT * FROM strategy_reports").fetchall()}
    out = []
    for c in catalog:
        r = rows.get(c["id"])
        if r:
            try:
                out.append(_report_summary({**c, **json.loads(r["payload_json"])}))
                continue
            except Exception:
                pass
        out.append({**c, "generated_at": None, "windows": None, "validated": False})
    return out


@app.get("/api/strategies")
def strategies_get() -> JSONResponse:
    try:
        uni = strategy_lab.load_universe()
    except Exception:
        uni = {"items": [], "method": "", "as_of": None}
    return JSONResponse({
        "strategies": _strategy_index(),
        "research_playbooks": research_playbooks.public_playbooks(),
        "universe": {"count": len(uni.get("items", [])), "method": uni.get("method", ""), "as_of": uni.get("as_of")},
        "windows": {"full": [strategy_lab.FULL_START, strategy_lab.OOS_END], "train": [strategy_lab.TRAIN_START, strategy_lab.TRAIN_END], "oos": [strategy_lab.OOS_START, strategy_lab.OOS_END]},
        "conventions": "信号T日收盘生成，T+1开盘成交；默认按10万元资金、最多5只、每只约20%前收权益；100股整数倍；佣金0.03%(最低5元/笔)、卖出印花税0.05%、滑点双边0.07%；涨跌停开盘不可成交；不含杠杆/做空/盘中择时。基准=同一116只流动性池等权每日再平衡（该池为2026-12-26成交额前120筛出、含2025–2026强势区间，存在明显幸存者偏差；它不等于沪深300/中证500，也不代表全市场）。",
        "disclaimer": "回测为历史仿真，不预示未来收益。报告按10万元资金测算；1万元小账户因最低5元佣金，成本后收益会明显更低（如追高/打板候选120日验证段+43.61%→约+17.27%，按默认仓位估算）。样本外也用于候选筛选，不是完全盲测；短线候选仅约120日、收益集中在少数交易日/少数交易，去掉最好5天后大幅缩水。当前没有足够证据支持自动买入推荐；真实前瞻验证以模拟盘与“系统候选·前瞻核对”为准。",
        "research_doc": "docs/STRATEGY_RESEARCH.md",
        "research_playbooks_doc": "docs/V310_RESEARCH.md",
    })


@app.get("/api/research/playbooks")
def research_playbooks_get() -> JSONResponse:
    """V3.10: distilled master schools, youzi review and honest local evidence.

    Research hypotheses only; never an automatic live-trading authorization.
    """

    return JSONResponse(research_playbooks.public_playbooks(), headers={"Cache-Control": "no-store"})


@app.post("/api/strategies/backtest")
def strategies_backtest(request: StrategyBacktestRequest) -> JSONResponse:
    ids = [request.strategy_id] if request.strategy_id else [s["id"] for s in strategy_lab.STRATEGIES]
    for sid in ids:
        if sid not in strategy_lab.STRATEGY_BY_ID:
            raise HTTPException(status_code=404, detail=f"未知策略: {sid}")
    try:
        stocks = strategy_lab.load_features()["stocks"]
        now = iso_now()
        updated = []
        with db_module.write_conn() as conn:
            for sid in ids:
                payload = strategy_lab.evaluate_windows(strategy_lab.STRATEGY_BY_ID[sid], stocks)
                # Keep report size reasonable: drop raw events and keep equity/trades/open positions.
                for w in ("full", "train", "oos"):
                    payload[w].pop("events", None)
                conn.execute("INSERT OR REPLACE INTO strategy_reports(strategy_id,name,group_name,payload_json,updated_at) VALUES (?,?,?,?,?)", (sid, payload["name"], payload["group"], json.dumps(payload, ensure_ascii=False), now))
                updated.append({**_report_summary(payload), "windows": {k: payload[k]["metrics"] for k in ("full", "train", "oos")}})
        return JSONResponse({"ok": True, "updated": updated, "strategies": _strategy_index(), "message": f"已完成{len(updated)}个策略的广泛样本回测/样本外检验并入库。"})
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Strategy backtest failed")
        raise HTTPException(status_code=500, detail=f"回测失败：{exc}") from exc


@app.get("/api/strategies/{strategy_id}")
def strategy_get(strategy_id: str) -> JSONResponse:
    with db_module.read_conn() as conn:
        row = conn.execute("SELECT * FROM strategy_reports WHERE strategy_id=?", (strategy_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="该策略尚未运行回测，请先 POST /api/strategies/backtest")
    payload = json.loads(row["payload_json"])
    # V3.8: older stored reports lack newly added catalog fields (max_hold_days,
    # max_entry_gap_pct, ths_buy/ths_sell, trailing stop, ...). Fill them from the live
    # catalog so clients always get the complete contract.
    cat = next((c for c in strategy_lab.public_catalog() if c["id"] == strategy_id), None)
    if cat:
        payload = {**cat, **payload}
    payload["updated_at"] = row["updated_at"]
    return JSONResponse(payload)


# ---------------------------------------------------------------------------
# V3.8 Rule-based trade plans: stock + strategy -> 同花顺 prompt / risk / checklist
# (generation only; no broker/同花顺 login and no order placement)
# ---------------------------------------------------------------------------
@app.post("/api/trade/rule-plan")
def trade_rule_plan(payload: RulePlanRequest, http_request: Request) -> JSONResponse:
    _current_user(http_request)
    data = _payload(http_request)
    try:
        plan = trade_rules.generate_plan(data, payload.symbol, payload.strategy_id, shares=payload.shares, note=payload.note or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Rule plan generation failed")
        raise HTTPException(status_code=500, detail=f"生成规则计划失败：{exc}") from exc
    return JSONResponse(plan, headers={"Cache-Control": "no-store"})


@app.get("/api/trade/plans")
def trade_plans_list(http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    plans = trade_rules.list_plans(user["id"])
    return JSONResponse({"plans": plans, "total": len(plans)}, headers={"Cache-Control": "no-store"})


@app.get("/api/trade/plans/{plan_id}")
def trade_plan_get(plan_id: str, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    plan = trade_rules.get_plan(user["id"], plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="规则计划不存在或无权访问。")
    return JSONResponse({"ok": True, "plan": plan}, headers={"Cache-Control": "no-store"})


@app.post("/api/trade/plans")
def trade_plan_create(payload: RulePlanSaveRequest, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    data = _payload(http_request)
    try:
        plan = trade_rules.create_plan(user["id"], data, payload.symbol, payload.strategy_id, shares=payload.shares, note=payload.note or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Rule plan save failed")
        raise HTTPException(status_code=500, detail=f"保存规则计划失败：{exc}") from exc
    return JSONResponse({"ok": True, "plan": plan}, headers={"Cache-Control": "no-store"})


@app.patch("/api/trade/plans/{plan_id}")
def trade_plan_update(plan_id: str, payload: RulePlanUpdateRequest, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    fields = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="请提供 status 或 note。")
    try:
        plan = trade_rules.update_plan(user["id"], plan_id, status=fields.get("status"), note=fields.get("note"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not plan:
        raise HTTPException(status_code=404, detail="规则计划不存在或无权访问。")
    return JSONResponse({"ok": True, "plan": plan}, headers={"Cache-Control": "no-store"})


@app.delete("/api/trade/plans/{plan_id}")
def trade_plan_delete(plan_id: str, http_request: Request) -> JSONResponse:
    user = _current_user(http_request)
    if not trade_rules.delete_plan(user["id"], plan_id):
        raise HTTPException(status_code=404, detail="规则计划不存在或无权访问。")
    return JSONResponse({"ok": True, "deleted": plan_id}, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# V3.2 Forward paper-trading simulation (virtual money only; no broker/同花顺 login)
# ---------------------------------------------------------------------------
@app.get("/api/sim")
def sim_get() -> JSONResponse:
    return JSONResponse({
        "accounts": sim_engine.list_accounts(),
        "defaults": {"initial_cash": 100000.0, "max_positions": 5, "position_pct": 0.20},
        "strategies": [s for s in strategy_lab.public_catalog() if s["group"] == "improved"],
        "disclaimer": sim_engine.SIM_DISCLAIMER,
        "server_time": iso_now(),
    })


@app.post("/api/sim/accounts")
def sim_create(request: SimCreateRequest) -> JSONResponse:
    try:
        res = sim_engine.create_account(request.strategy_id, request.name, request.initial_cash, params={"max_positions": request.max_positions, "position_pct": request.position_pct})
        return JSONResponse({"ok": True, "state": res, "accounts": sim_engine.list_accounts(), "message": f"已新开虚拟模拟账户「{res['account']['name']}」，初始资金¥{res['account']['initial_cash']:,.0f}；已按最新已完成交易日收盘生成信号，待下一交易日开盘仿真成交。"})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Simulation account creation failed")
        raise HTTPException(status_code=500, detail=f"开模拟账户失败：{exc}") from exc


@app.get("/api/sim/accounts/{account_id}")
def sim_account_get(account_id: str) -> JSONResponse:
    try:
        return JSONResponse(sim_engine.get_account(account_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc


@app.post("/api/sim/accounts/{account_id}/run")
def sim_account_run(account_id: str, request: SimRunRequest | None = None) -> JSONResponse:
    try:
        res = sim_engine.run_account(account_id)
        return JSONResponse({"ok": True, "state": res, "accounts": sim_engine.list_accounts(), "message": f"模拟盘已按最新已完成交易日回放；待成交信号{len(res['pending_orders'])}条，累计成交{len(res['trades'])}笔。仅虚拟资金，不连接券商。"})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Simulation run failed")
        raise HTTPException(status_code=500, detail=f"模拟盘运行失败：{exc}") from exc


@app.post("/api/sim/accounts/{account_id}/defense")
def sim_account_defense(account_id: str, request: DefenseModeRequest) -> JSONResponse:
    try:
        state = sim_engine.set_defense_mode(account_id, request.mode, request.reason)
        label = {"normal": "恢复正常执行", "half": "新开仓减半", "paused": "暂停新开仓"}[request.mode]
        return JSONResponse({"ok": True, "state": state, "accounts": sim_engine.list_accounts(), "message": f"已切换防守模式：{label}。仅影响后续买入仓位；已有持仓的止损/止盈与卖出不受影响。"})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Set defense mode failed")
        raise HTTPException(status_code=500, detail=f"设置防守模式失败：{exc}") from exc


# ---------------------------------------------------------------------------
# V3.3 Daily review: actual next-open/close vs signals, live-vs-backtest health, risk throttle
# ---------------------------------------------------------------------------
@app.get("/api/review")
def review_get() -> JSONResponse:
    try:
        return JSONResponse(review_engine.latest_review())
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Latest review failed")
        raise HTTPException(status_code=500, detail=f"复盘读取失败：{exc}") from exc


@app.post("/api/review/run")
def review_run(request: ReviewRunRequest | None = None) -> JSONResponse:
    try:
        res = review_engine.run_review(request.account_id if request else None, replay=True)
        msgs = [f"已回放最新交易日（{res['trade_date']}），生成{len(res['accounts'])}个账户复盘"]
        if res.get("replay_errors"):
            msgs.append("部分异常：" + "；".join(res["replay_errors"][:2]))
        return JSONResponse({"ok": True, "review": res, "message": "；".join(msgs) + "。复盘将实际开盘/收盘与信号价对比；防守建议需你点击应用。"})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Review run failed")
        raise HTTPException(status_code=500, detail=f"生成复盘失败：{exc}") from exc


# ---------------------------------------------------------------------------
# V3.9.6 Forward check for persisted trial candidates (multi-factor action plan)
# ---------------------------------------------------------------------------
@app.get("/api/signals/review")
def signals_review_get(http_request: Request) -> JSONResponse:
    """Descriptive forward outcome of persisted trial candidates; not a return forecast."""

    try:
        user = _current_user(http_request)
        return JSONResponse(signal_review_engine.build_signal_review(force_fetch=False, user_id=user["id"]))
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Signal review failed")
        raise HTTPException(status_code=500, detail=f"信号核对失败：{exc}") from exc


@app.post("/api/signals/review/refresh")
def signals_review_refresh(http_request: Request) -> JSONResponse:
    """Admin-only: refresh daily bars and recompute the forward check."""

    try:
        user = _current_user(http_request)
        signal_review_engine.refresh_forward_cache(force=True)
        data = signal_review_engine.build_signal_review(force_fetch=False, user_id=user["id"])
        cov = data.get("coverage") or {}
        return JSONResponse({
            "ok": True,
            "review": data,
            "message": (
                f"已刷新信号核对：{cov.get('evaluated_t1', 0)} 笔已评估、"
                f"{cov.get('pending', 0)} 笔待下一交易日；仅描述已发生结果，不构成收益预测。"
            ),
        })
    except Exception as exc:  # noqa: BLE001
        LOG.exception("Signal review refresh failed")
        raise HTTPException(status_code=500, detail=f"刷新信号核对失败：{exc}") from exc


# ---------------------------------------------------------------------------
# Legacy paper aliases (now backed by the SQLite default simulated account)
# ---------------------------------------------------------------------------
@app.get("/api/paper")
def paper_get() -> JSONResponse:
    raise HTTPException(status_code=410, detail="模拟账户入口已下线；请使用 /api/accounts 连接真实 QMT 券商账户或真实人工确认账本。")


def _strategy_overview() -> dict[str, Any]:
    return {
        "deep_weights": DEEP_WEIGHTS,
        "deep_labels": DEEP_LABELS,
        "disclaimer": DISCLAIMER,
        "server_time": iso_now(),
    }

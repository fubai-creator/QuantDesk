"""Real QMT/miniQMT broker adapter (xtquant). No simulation, no UI automation.

This module is only usable when (1) the broker has granted QMT/miniQMT access,
(2) the official QMT terminal is installed and logged in, and (3) xtquant is
available. Without a local terminal/account, callers must report "not connected"
and must never fabricate fills.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import threading
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

LOG = logging.getLogger("quantdesk.qmt")

ORDER_STATUS_LABEL_QMT = {
    48: "未报", 49: "待报", 50: "已报", 51: "已报待撤", 52: "部成待撤", 53: "部撤",
    54: "已撤", 55: "部成", 56: "已成", 57: "废单", 255: "未知",
}
QMT_TO_LOCAL_STATUS = {48: "pending_submit", 49: "pending_submit", 50: "submitted", 51: "submitted", 55: "partial", 56: "filled", 54: "canceled", 53: "canceled", 52: "canceled", 57: "rejected", 255: "unknown"}


class QmtError(RuntimeError):
    """Real-broker adapter error with the stage at which it happened."""

    def __init__(self, message: str = "", *, stage: str = ""):
        super().__init__(message)
        self.stage = str(stage or "")


def _xtquant_meta() -> dict[str, Any]:
    """Truthfully inspect the installed xtquant package: presence, version and importability."""

    installed = importlib.util.find_spec("xtquant") is not None
    version = None
    import_ok = False
    import_error = ""
    if installed:
        try:
            import importlib.metadata as md

            version = md.version("xtquant")
        except Exception:  # noqa: BLE001
            version = "installed"
        try:
            # Loading these modules is read-only. Some wheel/ABI/DLL problems only show up
            # on import rather than find_spec, so "installed" alone is not enough.
            __import__("xtquant.xttrader")
            __import__("xtquant.xttype")
            __import__("xtquant.xtconstant")
            import_ok = True
        except Exception as exc:  # noqa: BLE001
            import_error = f"{type(exc).__name__}: {str(exc)[:240]}"
    return {"installed": installed, "version": version, "import_ok": import_ok, "import_error": import_error}


_UNAVAILABLE_HINTS = (
    "未安装",
    "未连接",
    "连接失败",
    "连接异常",
    "目录不存在",
    "终端连接失败",
    "未启动",
    "xtquant",
    "加载失败",
    "订阅失败",
    "未配置券商资金账号",
)


def qmt_unavailable_message(message: Any) -> bool:
    """Classify connection/import/configuration errors from the real QMT adapter."""

    text = str(message or "")
    return any(hint in text for hint in _UNAVAILABLE_HINTS)


def qmt_runtime_status() -> dict[str, Any]:
    meta = _xtquant_meta()
    installed = bool(meta["installed"])
    version = meta["version"]
    candidates: list[str] = []
    env_path = os.environ.get("QUANTDESK_QMT_PATH") or os.environ.get("QMT_USERDATA_PATH")
    if env_path:
        candidates.append(env_path)
    for base in [Path.home() / "Documents", Path.home() / "Desktop", Path("C:/"), Path("D:/")]:
        try:
            if not base.exists():
                continue
            for child in base.iterdir():
                name = child.name.lower()
                if any(k in name for k in ["qmt", "mini", "xtquant", "迅投", "国金", "华泰", "中信", "国泰", "招商", "广发", "银河", "海通"]):
                    for sub in ["userdata_mini", "userdata"]:
                        p = child / sub
                        if p.is_dir():
                            candidates.append(str(p))
        except OSError:
            continue
    detected = sorted(set(str(Path(x)) for x in candidates if Path(x).exists()))
    return {
        "installed": installed, "version": version, "terminal_detected": bool(detected), "detected_paths": detected,
        "import_ok": bool(meta["import_ok"]), "import_error": str(meta["import_error"] or ""),
        "ready_for_connection": bool(installed and meta["import_ok"]),
        "note": "xtquant 是真实券商 QMT/miniQMT 客户端库；连接还需券商开通权限、官方QMT终端已启动并登录、userdata_mini路径正确及资金账号。未检测到终端时无法连接实盘。",
    }


def to_qmt_code(symbol: str) -> str:
    s = symbol.lower()
    if s.startswith("sh"):
        return s[2:] + ".SH"
    if s.startswith("sz"):
        return s[2:] + ".SZ"
    if s.startswith("bj"):
        return s[2:] + ".BJ"
    raise QmtError(f"无法识别的证券代码：{symbol}")


def from_qmt_code(code: str) -> str:
    c = str(code or "").strip().upper()
    if "." in c:
        num, mkt = c.split(".", 1)
        return {"SH": "sh", "SZ": "sz", "BJ": "bj"}.get(mkt.upper(), mkt.lower()) + num
    if c.startswith(("SH", "SZ", "BJ")):
        return c.lower()
    return ("sh" if c.startswith("6") else "sz") + c


def _obj_to_dict(obj: Any, fields: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in fields:
        try:
            v = getattr(obj, f)
            if isinstance(v, (bytes, bytearray)):
                v = v.decode("utf-8", "replace")
            out[f] = v
        except Exception:  # noqa: BLE001
            out[f] = None
    return out


class QmtClient:
    """One short-lived official xtquant session for a configured real account."""

    def __init__(self, cfg: dict[str, Any], *, timeout: float = 8.0):
        self.cfg = cfg
        self.timeout = timeout
        self.trader = None
        self.account = None
        self.connected = False
        self.subscribed = False
        self.stage = "init"

    def connect(self) -> None:
        self.connected = False
        self.subscribed = False
        self.stage = "check_xtquant"
        if importlib.util.find_spec("xtquant") is None:
            raise QmtError("未安装 xtquant。请执行 pip install xtquant，并且仅使用券商官方授权渠道。", stage=self.stage)
        self.stage = "check_path"
        path = str(self.cfg.get("qmt_path") or "")
        if not path or not Path(path).is_dir():
            raise QmtError(f"QMT userdata_mini 目录不存在：{path or '未配置'}", stage=self.stage)
        account_id = str(self.cfg.get("account_id") or "")
        if not account_id:
            raise QmtError("未配置券商资金账号", stage=self.stage)
        self.stage = "load_xtquant"
        try:
            from xtquant.xttrader import XtQuantTrader
            from xtquant.xttype import StockAccount
        except Exception as exc:  # noqa: BLE001
            raise QmtError(f"xtquant 加载失败：{type(exc).__name__}: {exc}", stage=self.stage) from exc
        try:
            session_id = int(self.cfg.get("session_id") or int(time.time()) % 1_000_000_000)
            self.stage = "create_trader"
            self.trader = XtQuantTrader(path, session_id)
            self.stage = "start"
            self.trader.start()
            self.stage = "connect"
            res = self.trader.connect()
            if res != 0:
                raise QmtError(f"QMT 终端连接失败（返回码 {res}）。请确认 QMT/miniQMT 已启动并登录，且已开通程序化/QMT权限。", stage=self.stage)
            self.connected = True
            self.account = StockAccount(account_id, str(self.cfg.get("account_type") or "STOCK"))
            self.stage = "subscribe"
            sub = self.trader.subscribe(self.account)
            if sub != 0:
                raise QmtError(f"QMT 资金账号订阅失败（返回码 {sub}）。请核对资金账号、账户类型(普通STOCK/信用CREDIT)及终端登录状态。", stage=self.stage)
            self.subscribed = True
            self.stage = "ready"
        except QmtError:
            self.close()
            raise
        except Exception as exc:  # noqa: BLE001
            stage = self.stage
            self.close()
            raise QmtError(f"QMT 连接异常：{type(exc).__name__}: {str(exc)[:220]}", stage=stage) from exc

    def close(self) -> None:
        try:
            if self.trader is not None:
                self.trader.stop()
        except Exception:  # noqa: BLE001
            pass
        self.trader = None
        self.account = None
        self.connected = False
        self.subscribed = False

    def query_asset(self) -> dict[str, Any]:
        if self.trader is None or self.account is None:
            raise QmtError("QMT 未连接")
        obj = self.trader.query_stock_asset(self.account)
        if obj is None:
            raise QmtError("QMT 未返回资产信息：账号可能未登录/未订阅，或终端无响应。")
        d = _obj_to_dict(obj, ["account_id", "cash", "frozen_cash", "market_value", "total_asset", "fetch_balance"])
        # Some xtquant builds expose available cash under cash_asset / available_cash.
        d["available_cash"] = float(getattr(obj, "available_cash", getattr(obj, "cash", 0)) or 0)
        d["cash"] = float(d.get("cash") or d["available_cash"] or 0)
        d["frozen_cash"] = float(d.get("frozen_cash") or 0)
        d["market_value"] = float(d.get("market_value") or 0)
        d["total_asset"] = float(d.get("total_asset") or 0)
        return d

    def query_positions(self) -> list[dict[str, Any]]:
        if self.trader is None or self.account is None:
            raise QmtError("QMT 未连接")
        objs = self.trader.query_stock_positions(self.account) or []
        fields = ["account_id", "stock_code", "volume", "can_use_volume", "open_price", "market_value", "frozen_volume", "on_road_volume", "yesterday_volume", "avg_price", "direction", "last_price", "profit_rate", "instrument_name"]
        return [_obj_to_dict(o, fields) for o in objs]

    def query_orders(self) -> list[dict[str, Any]]:
        if self.trader is None or self.account is None:
            raise QmtError("QMT 未连接")
        objs = self.trader.query_stock_orders(self.account, False) or []
        fields = ["account_id", "stock_code", "order_id", "order_sysid", "order_time", "order_type", "order_volume", "price_type", "price", "traded_volume", "traded_price", "order_status", "status_msg", "strategy_name", "order_remark", "direction", "offset_flag", "instrument_name"]
        return [_obj_to_dict(o, fields) for o in objs]

    def query_trades(self) -> list[dict[str, Any]]:
        if self.trader is None or self.account is None:
            raise QmtError("QMT 未连接")
        objs = self.trader.query_stock_trades(self.account) or []
        fields = ["account_id", "stock_code", "order_type", "traded_id", "traded_time", "traded_price", "traded_volume", "traded_amount", "order_id", "order_sysid", "strategy_name", "order_remark", "offset_flag", "commission", "instrument_name"]
        return [_obj_to_dict(o, fields) for o in objs]

    def submit_order(self, *, symbol: str, side: str, shares: int, price: float, remark: str, order_type: str = "LIMIT") -> int:
        if self.trader is None or self.account is None:
            raise QmtError("QMT 未连接", stage="submit")
        self.stage = "submit"
        if side not in {"buy", "sell"}:
            raise QmtError("委托方向无效", stage="submit")
        if order_type not in {"LIMIT", "MARKET"}:
            raise QmtError(f"不支持的委托类型：{order_type}", stage="submit")
        from xtquant import xtconstant as c

        self.stage = "submit"
        code = to_qmt_code(symbol)
        direction = c.STOCK_BUY if side == "buy" else c.STOCK_SELL
        price_type = c.LATEST_PRICE if order_type == "MARKET" else c.FIX_PRICE
        self.stage = "order_stock"
        try:
            res = self.trader.order_stock(self.account, code, direction, int(shares), price_type, float(price), "QuantDesk", str(remark)[:24])
        except Exception as exc:  # noqa: BLE001
            raise QmtError(f"QMT 下单调用异常：{type(exc).__name__}: {str(exc)[:220]}", stage=self.stage) from exc
        try:
            broker_order_id = int(res)
        except (TypeError, ValueError):
            broker_order_id = -1
        # xtquant documents >0 as a successful order id and -1 as failure. Treat None/0/negative
        # as failure too: recording order_id=0 as "submitted" would fabricate a broker order.
        if broker_order_id <= 0:
            raise QmtError(f"QMT 拒绝委托（返回 {res!r}）。请核对证券代码/方向/数量/价格、交易权限、可用资金与风控限制。", stage=self.stage)
        self.stage = "ready"
        return broker_order_id

    def cancel_order(self, broker_order_id: str) -> int:
        if self.trader is None or self.account is None:
            raise QmtError("QMT 未连接", stage="cancel")
        self.stage = "cancel_order_stock"
        try:
            res = self.trader.cancel_order_stock(self.account, int(broker_order_id))
        except Exception as exc:  # noqa: BLE001
            raise QmtError(f"QMT 撤单调用异常：{type(exc).__name__}: {str(exc)[:200]}", stage=self.stage) from exc
        try:
            code = int(res)
        except (TypeError, ValueError):
            code = -1
        if code != 0:
            raise QmtError(f"QMT 撤单未成功（返回 {res}）。可能已成交/已撤/不可撤，请点击同步券商状态。", stage=self.stage)
        self.stage = "ready"
        return code


def probe_qmt_connection(cfg: dict[str, Any], *, timeout: float = 8.0, include_orders: bool = True) -> dict[str, Any]:
    """Read-only real-QMT probe: connect, subscribe, query asset/positions/orders/trades.

    It never calls ``order_stock`` or ``cancel_order_stock``.  A worker thread is joined for
    ``timeout`` seconds so an unresponsive terminal cannot block the caller forever; if it
    times out, the returned report says so truthfully instead of pretending success.
    """

    meta = _xtquant_meta()
    result: dict[str, Any] = {
        "ok": False,
        "read_only": True,
        "orders_sent": 0,
        "cancels_sent": 0,
        "xtquant": {"installed": bool(meta["installed"]), "version": meta["version"], "import_ok": bool(meta["import_ok"]), "import_error": str(meta["import_error"] or "")},
        "stage": "init",
        "connected": False,
        "subscribed": False,
        "asset_ok": False,
        "asset": None,
        "positions_count": None,
        "orders_count": None,
        "trades_count": None,
        "latency_ms": None,
        "timed_out": False,
        "error": None,
    }
    timeout = max(1.0, float(timeout or 8.0))
    lock = threading.Lock()
    holder: dict[str, Any] = {}

    def _update(**fields: Any) -> None:
        with lock:
            result.update(fields)

    def _run() -> None:
        client = QmtClient(cfg, timeout=timeout)
        holder["client"] = client
        started = time.time()
        try:
            _update(stage="connect")
            client.connect()
            _update(connected=bool(client.connected), subscribed=bool(client.subscribed), stage="query_asset")
            asset = client.query_asset()
            _update(
                asset_ok=True,
                asset={
                    "cash": asset.get("cash"),
                    "available_cash": asset.get("available_cash"),
                    "frozen_cash": asset.get("frozen_cash"),
                    "market_value": asset.get("market_value"),
                    "total_asset": asset.get("total_asset"),
                },
                stage="query_positions",
            )
            positions = client.query_positions()
            _update(positions_count=sum(1 for p in positions if int(p.get("volume") or 0) > 0), stage="query_orders")
            if include_orders:
                orders = client.query_orders()
                _update(orders_count=len(orders), stage="query_trades")
                trades = client.query_trades()
                _update(trades_count=len(trades))
            _update(ok=True, stage="ready")
        except Exception as exc:  # noqa: BLE001
            stage = str(getattr(exc, "stage", "") or result.get("stage") or getattr(client, "stage", "") or "unknown")
            _update(error={"type": type(exc).__name__, "message": str(exc)[:500], "stage": stage}, stage=stage, ok=False)
        finally:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass
            _update(latency_ms=round((time.time() - started) * 1000.0, 1))

    worker = threading.Thread(target=_run, name="quantdesk-qmt-probe", daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        _update(
            ok=False,
            timed_out=True,
            stage="timeout",
            error={"type": "TimeoutError", "message": f"QMT 只读探测超时（>{timeout:g} 秒），未确认连接，未发送任何委托。", "stage": "timeout"},
        )
        try:
            client = holder.get("client")
            if client is not None:
                client.close()
        except Exception:  # noqa: BLE001
            pass
    with lock:
        return deepcopy(result)


def epoch_to_iso(ts: Any) -> str | None:
    try:
        v = float(ts)
        if v <= 0:
            return None
        return datetime.fromtimestamp(v).astimezone().isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return None

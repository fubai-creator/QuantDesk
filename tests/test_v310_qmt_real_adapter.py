"""Real QMT/miniQMT adapter acceptance tests (no FakeQmtClient, no real orders).

These tests exercise the real ``QmtClient``/``XtQuantTrader`` code paths against an empty
temporary ``userdata_mini`` directory.  On this machine xtquant 250807.1.2 is installed but no
QMT terminal is installed/logged in, so a real ``XtQuantTrader.connect()`` returns -1.  The tests
assert that this failure is reported truthfully and fails closed, and that zero orders/fills are
created.  No test in this file calls a real broker order API against a live terminal.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from quantdesk import accounts as acct
from quantdesk import broker_service, db, service as service_module
from quantdesk.broker_qmt import QmtClient, QmtError, probe_qmt_connection, qmt_runtime_status
from quantdesk.market import iso_now

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "qmt_real_acceptance.py"
XTQUANT_INSTALLED = importlib.util.find_spec("xtquant") is not None


def _empty_qmt_dir(tmp_path: Path) -> Path:
    path = tmp_path / "userdata_mini"
    path.mkdir()
    return path


def _run(cmd: list[str], *, timeout: float = 30.0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def test_runtime_status_truthfully_checks_xtquant_import():
    rt = qmt_runtime_status()
    assert isinstance(rt["installed"], bool)
    assert rt["installed"] == XTQUANT_INSTALLED
    assert isinstance(rt["import_ok"], bool)
    assert "import_error" in rt and "detected_paths" in rt
    assert rt["ready_for_connection"] == bool(rt["installed"] and rt["import_ok"])
    if rt["installed"]:
        assert rt["version"]
    if rt["installed"] and not rt["import_ok"]:
        assert rt["import_error"]


def test_real_qmt_connect_to_empty_terminal_fails_closed(tmp_path):
    """Real installed xtquant + real XtQuantTrader.connect() against an empty terminal dir."""

    if not XTQUANT_INSTALLED:
        pytest.skip("xtquant 未安装：无法 exercise 真实 QMT 适配器连接；当前失败原因将只会是未安装")
    qmt_dir = _empty_qmt_dir(tmp_path)
    report_path = tmp_path / "connect_result.json"
    child = r"""
import json, sys, time
sys.path.insert(0, sys.argv[3])
from quantdesk.broker_qmt import QmtClient
out = {"ok": False, "connected": False, "subscribed": False, "error_type": None, "error": None, "stage": None, "elapsed": None}
client = QmtClient({"qmt_path": sys.argv[1], "account_id": "00000000", "account_type": "STOCK", "session_id": 13572468})
started = time.time()
try:
    client.connect()
    out["ok"] = True
    out["connected"] = bool(client.connected)
    out["subscribed"] = bool(client.subscribed)
except Exception as exc:
    out["error_type"] = type(exc).__name__
    out["error"] = str(exc)
    out["stage"] = str(getattr(exc, "stage", "") or getattr(client, "stage", "") or "")
finally:
    client.close()
    out["elapsed"] = round(time.time() - started, 2)
    with open(sys.argv[2], "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
"""
    proc = _run([sys.executable, "-c", child, str(qmt_dir), str(report_path), str(REPO_ROOT)], timeout=35)
    assert proc.returncode == 0, f"child probe crashed: stdout={proc.stdout!r} stderr={proc.stderr!r}"
    out = json.loads(report_path.read_text(encoding="utf-8"))
    assert out["ok"] is False
    assert out["connected"] is False and out["subscribed"] is False
    assert out["error_type"] == "QmtError"
    assert out["stage"] in {"check_xtquant", "check_path", "load_xtquant", "create_trader", "start", "connect", "subscribe"}
    assert "连接失败" in out["error"] or "未安装" in out["error"] or "目录不存在" in out["error"]
    assert out["elapsed"] is not None and out["elapsed"] < 35
    # This child never calls submit_order/cancel_order; no broker order can have been sent.


def test_probe_qmt_connection_is_read_only_and_reports_failure(tmp_path):
    qmt_dir = _empty_qmt_dir(tmp_path)
    result = probe_qmt_connection(
        {"qmt_path": str(qmt_dir), "account_id": "00000000", "account_type": "STOCK", "session_id": 24681357},
        timeout=8.0,
        include_orders=True,
    )
    assert result["read_only"] is True
    assert result["orders_sent"] == 0 and result["cancels_sent"] == 0
    assert result["ok"] is False
    assert result["connected"] is False and result["subscribed"] is False
    assert result["asset"] is None and result["asset_ok"] is False
    assert result["stage"] in {"check_xtquant", "check_path", "load_xtquant", "create_trader", "start", "connect", "subscribe", "timeout"}
    assert result["error"] and result["error"]["stage"] == result["stage"]
    assert "连接失败" in result["error"]["message"] or "未安装" in result["error"]["message"] or "目录不存在" in result["error"]["message"]
    assert result["timed_out"] is False


def test_real_qmt_client_methods_require_connection():
    client = QmtClient({"qmt_path": "", "account_id": "00000000", "account_type": "STOCK"})
    for call in (
        lambda: client.query_asset(),
        lambda: client.query_positions(),
        lambda: client.query_orders(),
        lambda: client.query_trades(),
        lambda: client.submit_order(symbol="sz000088", side="buy", shares=100, price=5.0, remark="never"),
        lambda: client.cancel_order("1"),
    ):
        with pytest.raises(QmtError, match="QMT 未连接"):
            call()


def test_order_stock_zero_or_negative_is_rejected_and_cancel_negative_is_rejected():
    """Real adapter response-code handling without a terminal; a stub trader never reaches QMT."""

    if not XTQUANT_INSTALLED:
        pytest.skip("xtquant 未安装：无法导入 xtconstant 进行返回码单元验证")

    class StubTrader:
        def __init__(self, order_result, cancel_result):
            self.order_result = order_result
            self.cancel_result = cancel_result
            self.calls = []

        def order_stock(self, *args):
            self.calls.append(("order_stock", args))
            return self.order_result

        def cancel_order_stock(self, *args):
            self.calls.append(("cancel_order_stock", args))
            return self.cancel_result

    for bad in (0, -1, None):
        client = QmtClient({"qmt_path": "", "account_id": "00000000"})
        client.trader = StubTrader(bad, -1)
        client.account = object()
        with pytest.raises(QmtError, match="拒绝委托"):
            client.submit_order(symbol="sz000088", side="buy", shares=100, price=5.0, remark="qord_unit")
        with pytest.raises(QmtError, match="撤单未成功"):
            client.cancel_order("1")
    # A positive id (the only success shape documented by xtquant) is returned as ours.
    client = QmtClient({"qmt_path": "", "account_id": "00000000"})
    stub = StubTrader(9001, 0)
    client.trader = stub
    client.account = object()
    assert client.submit_order(symbol="sz000088", side="buy", shares=100, price=5.0, remark="qord_0123456789ab") == 9001
    assert client.cancel_order("9001") == 0
    order_call = stub.calls[0]
    assert order_call[0] == "order_stock"
    # account, stock_code, direction(STOCK_BUY=23), volume, price_type(FIX_PRICE=11), price, strategy, remark
    assert order_call[1][1:] == ("000088.SZ", 23, 100, 11, 5.0, "QuantDesk", "qord_0123456789ab")


def test_real_broker_service_sync_and_submit_fail_closed_without_terminal(tmp_path, monkeypatch):
    """Real QmtClient through broker_service, isolated temp DB, no Fake/monkeypatched QmtClient."""

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "qmt_real_test.db")
    monkeypatch.setattr(service_module, "MARKET_CACHE_PATH", tmp_path / "no_market_cache.json")
    monkeypatch.setattr(service_module, "_SERVICE", None)
    db.init_db()
    qmt_dir = _empty_qmt_dir(tmp_path)
    account = acct.create_account(
        {
            "name": "真实验收临时账户",
            "account_type": "qmt_real",
            "broker": "测试券商",
            "account_no": "12345678",
            "qmt_path": str(qmt_dir),
            "qmt_account_type": "STOCK",
        }
    )
    aid = account["id"]
    assert broker_service.QmtClient is QmtClient  # real adapter, no Fake injection

    # 1) Real sync path: XtQuantTrader.connect() fails -> ValueError, no snapshot/orders/fills.
    with pytest.raises(ValueError, match="QMT 券商连接/同步失败"):
        broker_service.sync_qmt_account(aid)
    with db.read_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM broker_account_snapshots").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM broker_orders").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM broker_trades").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 0
        conn_row = conn.execute("SELECT * FROM broker_connections WHERE account_id=?", (aid,)).fetchone()
    assert conn_row["last_success_at"] is None and conn_row["last_error"]

    # 2) Seed a real-looking prior snapshot so submit passes pre-trade checks, then the real
    #    adapter fails at connect before order_stock; the local order must be failed, never submitted.
    now = iso_now()
    with db.write_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO broker_account_snapshots(account_id,fetched_at,broker,cash,available_cash,frozen_cash,market_value,total_asset,currency,raw_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (aid, now, "QMT", 100000.0, 100000.0, 0.0, 0.0, 100000.0, "CNY", "{}"),
        )
        conn.execute(
            "INSERT INTO broker_connections(account_id,last_attempt_at,last_success_at,last_error,terminal_path,latency_ms) VALUES (?,?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET last_success_at=excluded.last_success_at, last_error=''",
            (aid, now, now, "", str(qmt_dir), 1.0),
        )
    with pytest.raises(ValueError) as excinfo:
        broker_service.submit_qmt_order(aid, symbol="sz000088", name="测试股份", side="buy", shares=100, price=5.0, reason="真实适配器失败闭锁测试")
    assert "QMT 实盘委托未成功（failed）" in str(excinfo.value)
    with db.read_conn() as conn:
        order = conn.execute("SELECT * FROM orders WHERE account_id=?", (aid,)).fetchone()
        fills = conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0]
        positions = conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0]
        events = [r["event"] for r in conn.execute("SELECT event FROM audit_logs ORDER BY id").fetchall()]
        payloads = [json.loads(r["payload_json"]) for r in conn.execute("SELECT payload_json FROM audit_logs WHERE event='order.failed'").fetchall()]
    assert order["status"] == "failed" and order["broker_order_id"] is None and order["filled_shares"] == 0
    assert fills == 0 and positions == 0
    assert {"order.submitting", "order.failed"} <= set(events)
    assert payloads and payloads[-1]["status"] == "failed" and payloads[-1]["connected"] is False
    assert payloads[-1]["qmt_stage"] in {"check_xtquant", "check_path", "load_xtquant", "create_trader", "start", "connect", "subscribe"}


def test_qmt_sync_keeps_prior_day_fills_when_broker_returns_only_today(tmp_path, monkeypatch):
    """xtquant query_stock_trades returns today only; sync must not erase prior-day qfill rows."""

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "qmt_fill_history.db")
    monkeypatch.setattr(service_module, "MARKET_CACHE_PATH", tmp_path / "no_market_cache.json")
    monkeypatch.setattr(service_module, "_SERVICE", None)
    db.init_db()
    qmt_dir = tmp_path / "userdata_mini"
    qmt_dir.mkdir()
    account = acct.create_account(
        {
            "name": "成交历史测试",
            "account_type": "qmt_real",
            "broker": "测试券商",
            "account_no": "12345678",
            "qmt_path": str(qmt_dir),
            "qmt_account_type": "STOCK",
        }
    )
    aid = account["id"]
    acc = acct.get_account(aid)
    asset = {"account_id": "12345678", "cash": 99472.0, "available_cash": 99472.0, "frozen_cash": 0.0, "market_value": 523.0, "total_asset": 99995.0}
    day1_orders = [
        {
            "account_id": "12345678", "stock_code": "000088.SZ", "order_id": 9001, "order_sysid": "SYS9001", "order_time": time.time(),
            "order_type": 23, "order_volume": 100, "price_type": 11, "price": 5.23, "traded_volume": 100, "traded_price": 5.23,
            "order_status": 56, "status_msg": "已成", "strategy_name": "QuantDesk", "order_remark": "qord_day1", "offset_flag": 0, "instrument_name": "测试股份",
        }
    ]
    day1_trades = [
        {
            "account_id": "12345678", "stock_code": "000088.SZ", "order_type": 23, "traded_id": "T-DAY1-1", "traded_time": time.time(),
            "traded_price": 5.23, "traded_volume": 100, "traded_amount": 523.0, "order_id": 9001, "order_sysid": "SYS9001", "order_remark": "qord_day1",
            "offset_flag": 0, "commission": 5.0, "instrument_name": "测试股份",
        }
    ]
    broker_service._persist_sync(aid, acc, asset, [], [dict(x) for x in day1_orders], [dict(x) for x in day1_trades], 10.0)
    with db.read_conn() as conn:
        fills_day1 = conn.execute("SELECT * FROM fills WHERE account_id=? AND id LIKE 'qfill_%'", (aid,)).fetchall()
        order_day1 = conn.execute("SELECT * FROM orders WHERE broker_order_id='9001'").fetchone()
        trades_mirror_day1 = conn.execute("SELECT COUNT(*) FROM broker_trades WHERE account_id=?", (aid,)).fetchone()[0]
    assert len(fills_day1) == 1 and fills_day1[0]["broker_fill_id"] == "T-DAY1-1"
    assert order_day1["status"] == "filled" and order_day1["filled_shares"] == 100
    assert trades_mirror_day1 == 1
    # Next day: broker's "today" lists are empty.  Mirror tables may be empty, but the execution
    # ledger (fills) and the local filled order must survive.
    broker_service._persist_sync(aid, acc, asset, [], [], [], 11.0)
    with db.read_conn() as conn:
        fills_day2 = conn.execute("SELECT * FROM fills WHERE account_id=? AND id LIKE 'qfill_%'", (aid,)).fetchall()
        order_day2 = conn.execute("SELECT * FROM orders WHERE broker_order_id='9001'").fetchone()
        trades_mirror_day2 = conn.execute("SELECT COUNT(*) FROM broker_trades WHERE account_id=?", (aid,)).fetchone()[0]
    assert len(fills_day2) == 1 and fills_day2[0]["broker_fill_id"] == "T-DAY1-1"
    assert order_day2["status"] == "filled" and order_day2["filled_shares"] == 100
    assert trades_mirror_day2 == 0
    # Re-syncing the same trade id updates in place rather than duplicating.
    broker_service._persist_sync(aid, acc, asset, [], [dict(x) for x in day1_orders], [dict(x) for x in day1_trades], 12.0)
    with db.read_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fills WHERE account_id=? AND id LIKE 'qfill_%'", (aid,)).fetchone()[0] == 1


def test_acceptance_script_probe_reports_real_failure_and_never_orders(tmp_path):
    qmt_dir = _empty_qmt_dir(tmp_path)
    report_path = tmp_path / "probe_report.json"
    proc = _run(
        [
            sys.executable,
            str(SCRIPT),
            "--stage",
            "probe",
            "--qmt-path",
            str(qmt_dir),
            "--account-id",
            "12345678",
            "--account-type",
            "STOCK",
            "--report",
            str(report_path),
        ],
        timeout=35,
    )
    assert proc.returncode == 1, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["stage"] == "probe" and report["result"] == "failed"
    assert report["read_only"] is True
    assert report["orders_sent_by_script"] == 0 and report["cancels_sent_by_script"] == 0
    assert report["account_no_masked"] == "****5678"
    probe = report["probe"]
    assert probe["ok"] is False and probe["connected"] is False and probe["subscribed"] is False
    assert probe["orders_sent"] == 0 and probe["cancels_sent"] == 0
    assert probe["error"] and probe["error"]["message"]
    assert probe["stage"] in {"check_xtquant", "check_path", "load_xtquant", "create_trader", "start", "connect", "subscribe", "timeout"}
    assert "12345678" not in report_path.read_text(encoding="utf-8")
    assert "不会伪造" in proc.stdout or "不会伪造" in proc.stderr
    assert "没有连接真实 QMT 终端" in proc.stdout


def test_acceptance_script_order_requires_explicit_confirmation(tmp_path):
    qmt_dir = _empty_qmt_dir(tmp_path)
    report_path = tmp_path / "order_refused_report.json"
    proc = _run(
        [
            sys.executable,
            str(SCRIPT),
            "--stage",
            "order",
            "--qmt-path",
            str(qmt_dir),
            "--account-id",
            "12345678",
            "--symbol",
            "sz000088",
            "--side",
            "buy",
            "--shares",
            "100",
            "--price",
            "5.00",
            "--report",
            str(report_path),
        ],
        timeout=15,
    )
    assert proc.returncode == 2, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["result"] == "refused" and report["orders_sent_by_script"] == 0 and report["cancels_sent_by_script"] == 0
    assert "order" not in report
    assert "I_UNDERSTAND_REAL_ORDER_RISK" in (proc.stderr + proc.stdout)


def test_acceptance_script_order_confirmation_still_fails_before_order_when_no_terminal(tmp_path):
    """Even with the confirmation phrase, a failed probe stops before sync/order; no order is sent."""

    qmt_dir = _empty_qmt_dir(tmp_path)
    report_path = tmp_path / "order_probe_failed_report.json"
    proc = _run(
        [
            sys.executable,
            str(SCRIPT),
            "--stage",
            "order",
            "--qmt-path",
            str(qmt_dir),
            "--account-id",
            "12345678",
            "--symbol",
            "sz000088",
            "--side",
            "buy",
            "--shares",
            "100",
            "--price",
            "5.00",
            "--confirm-real-order",
            "I_UNDERSTAND_REAL_ORDER_RISK",
            "--report",
            str(report_path),
        ],
        timeout=35,
    )
    assert proc.returncode == 1, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["result"] == "failed"
    assert report["orders_sent_by_script"] == 0 and report["cancels_sent_by_script"] == 0
    assert report["probe"]["ok"] is False
    assert report["db_counts"] == {"orders": 0, "fills": 0, "broker_orders": 0, "broker_positions": 0, "broker_trades": 0}
    assert "order" not in report

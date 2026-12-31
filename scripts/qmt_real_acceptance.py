"""Real QMT/miniQMT acceptance script (no Fake client, no mock branch).

Default ``--stage probe`` is read-only: it loads the installed xtquant package, attempts a real
``XtQuantTrader`` connection to the configured userdata_mini directory, subscribes the account and
queries asset/positions/orders/trades.  It never sends an order or a cancel.

``--stage read`` additionally creates an isolated temporary QuantDesk database and runs the real
``broker_service.sync_qmt_account`` path, so the production database is never opened or modified.

``--stage order`` places ONE real limit order through the real broker_service path.  It requires the
explicit confirmation phrase ``I_UNDERSTAND_REAL_ORDER_RISK`` (and ``--symbol/--shares/--price``).
Do not use it until you have completed probe/read acceptance and confirmed broker-side permissions.

Examples (run from the repository root):
    python scripts/qmt_real_acceptance.py --stage probe --qmt-path "D:\\XXQMT\\userdata_mini" --account-id 12345678
    python scripts/qmt_real_acceptance.py --stage read  --qmt-path "D:\\XXQMT\\userdata_mini" --account-id 12345678 --report qmt_read_report.json
    python scripts/qmt_real_acceptance.py --stage order --qmt-path "D:\\XXQMT\\userdata_mini" --account-id 12345678 ^
        --symbol sz000088 --side buy --shares 100 --price 5.00 --confirm-real-order I_UNDERSTAND_REAL_ORDER_RISK
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CONFIRM_PHRASE = "I_UNDERSTAND_REAL_ORDER_RISK"


def _mask_account(account_id: str) -> str:
    digits = re.sub(r"\D", "", str(account_id or ""))
    return ("****" + digits[-4:]) if len(digits) >= 4 else "****"


def _safe_message(text: Any, account_id: str, limit: int = 500) -> str:
    s = str(text or "")
    if account_id:
        s = s.replace(str(account_id), _mask_account(account_id))
    # Avoid leaking arbitrary long account-like digit runs in third-party error strings.
    s = re.sub(r"\d{8,}", "********", s)
    return " ".join(s.split())[:limit]


def _probe_report(probe: dict[str, Any], account_id: str) -> dict[str, Any]:
    """Copy only the public/diagnostic fields and redact the full funding account."""

    out = json.loads(json.dumps(probe, ensure_ascii=False, default=str))
    out["account_no_masked"] = _mask_account(account_id)
    if isinstance(out.get("error"), dict):
        out["error"]["message"] = _safe_message(out["error"].get("message"), account_id)
    return out


def _extract_account_summary(account: dict[str, Any]) -> dict[str, Any]:
    sync = account.get("broker_sync") or {}
    return {
        "equity": account.get("equity"),
        "cash": account.get("cash"),
        "available_cash": account.get("available_cash"),
        "market_value": account.get("market_value"),
        "positions_count": len(account.get("positions") or []),
        "orders_count": len(account.get("orders") or []),
        "fills_count": len(account.get("fills") or []),
        "broker_orders_count": len(account.get("broker_orders") or []),
        "broker_trades_count": len(account.get("broker_trades") or []),
        "broker_sync": {
            "connected": bool(sync.get("connected")),
            "last_success_at": sync.get("last_success_at"),
            "last_attempt_at": sync.get("last_attempt_at"),
            "fetched_at": sync.get("fetched_at"),
            "last_error_present": bool(sync.get("last_error")),
        },
    }


def _db_counts() -> dict[str, int]:
    from quantdesk import db

    with db.read_conn() as conn:
        return {
            "orders": int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]),
            "fills": int(conn.execute("SELECT COUNT(*) FROM fills").fetchone()[0]),
            "broker_orders": int(conn.execute("SELECT COUNT(*) FROM broker_orders").fetchone()[0]),
            "broker_positions": int(conn.execute("SELECT COUNT(*) FROM broker_positions").fetchone()[0]),
            "broker_trades": int(conn.execute("SELECT COUNT(*) FROM broker_trades").fetchone()[0]),
        }


def _prepare_temp_account(args: argparse.Namespace, temp_dir: Path) -> tuple[str, dict[str, Any]]:
    """Create an isolated temporary QuantDesk DB and qmt_real account; never touch production data."""

    from quantdesk import accounts as acct
    from quantdesk import db

    os.environ["QUANTDESK_DATA_DIR"] = str(temp_dir)
    db.init_db()
    account = acct.create_account(
        {
            "name": "QMT 真实验收临时账户",
            "account_type": "qmt_real",
            "broker": args.broker or "验收券商",
            "account_no": args.account_id,
            "qmt_path": args.qmt_path,
            "qmt_account_type": args.account_type,
        }
    )
    return str(account["id"]), account


def _write_report(path: str | None, report: dict[str, Any]) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _print_probe(probe: dict[str, Any], account_id: str) -> None:
    xt = probe.get("xtquant") or {}
    print(f"xtquant: installed={bool(xt.get('installed'))} version={xt.get('version')} import_ok={bool(xt.get('import_ok'))}")
    print(f"real connect stage: {probe.get('stage')} connected={bool(probe.get('connected'))} subscribed={bool(probe.get('subscribed'))}")
    print(f"account: {_mask_account(account_id)} | orders_sent={probe.get('orders_sent', 0)} cancels_sent={probe.get('cancels_sent', 0)} read_only={probe.get('read_only')}")
    if probe.get("ok"):
        asset = probe.get("asset") or {}
        print(
            "asset: total_asset=%s available_cash=%s market_value=%s | positions=%s orders=%s trades=%s"
            % (asset.get("total_asset"), asset.get("available_cash"), asset.get("market_value"), probe.get("positions_count"), probe.get("orders_count"), probe.get("trades_count"))
        )
    else:
        err = probe.get("error") or {}
        print(f"probe failed truthfully: [{err.get('type')}{'/' + str(err.get('stage')) if err.get('stage') else ''}] {_safe_message(err.get('message'), account_id)}")
        print("没有连接真实 QMT 终端；本脚本没有发送任何委托或撤单，也不会伪造成交/持仓。")


def _run_probe(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from quantdesk.broker_qmt import probe_qmt_connection

    cfg = {
        "qmt_path": str(Path(args.qmt_path).expanduser()) if args.qmt_path else "",
        "account_id": args.account_id,
        "account_type": args.account_type,
        "session_id": args.session_id,
    }
    probe = probe_qmt_connection(cfg, timeout=args.timeout, include_orders=not args.no_orders)
    report = {
        "script": "scripts/qmt_real_acceptance.py",
        "stage": "probe",
        "started_at": args._started_at,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "qmt_path_configured_dir_exists": bool(cfg["qmt_path"] and Path(cfg["qmt_path"]).is_dir()),
        "account_no_masked": _mask_account(args.account_id),
        "read_only": True,
        "orders_sent_by_script": 0,
        "cancels_sent_by_script": 0,
        "probe": _probe_report(probe, args.account_id),
        "result": "ok" if probe.get("ok") else "failed",
        "notice": "只读探测：仅连接/订阅/查询，不发送委托或撤单；失败时以 error.stage/type/message 为准。",
    }
    _print_probe(probe, args.account_id)
    return (0 if probe.get("ok") else 1), report


def _run_read(args: argparse.Namespace, temp_dir: Path) -> tuple[int, dict[str, Any]]:
    from quantdesk import broker_service

    report: dict[str, Any] = {
        "script": "scripts/qmt_real_acceptance.py",
        "stage": "read",
        "started_at": args._started_at,
        "finished_at": "",
        "qmt_path_configured_dir_exists": bool(args.qmt_path and Path(args.qmt_path).is_dir()),
        "account_no_masked": _mask_account(args.account_id),
        "read_only": True,
        "orders_sent_by_script": 0,
        "cancels_sent_by_script": 0,
        "isolated_temp_db": True,
        "result": "failed",
    }
    probe_code, probe_report = _run_probe(args)
    report["probe"] = probe_report["probe"]
    if probe_code != 0:
        report["error"] = "真实 QMT 只读探测失败，未进入 sync_qmt_account；临时库未写入任何账户镜像。"
        report["db_counts"] = _db_counts() if (temp_dir / "quantdesk.db").exists() else {"orders": 0, "fills": 0, "broker_orders": 0, "broker_positions": 0, "broker_trades": 0}
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        return 1, report
    try:
        account_id, _account = _prepare_temp_account(args, temp_dir)
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"创建临时 QMT 账户失败：{_safe_message(exc, args.account_id)}"
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        return 1, report
    try:
        synced = broker_service.sync_qmt_account(account_id)
    except Exception as exc:  # noqa: BLE001
        report["sync"] = {"ok": False, "error": _safe_message(exc, args.account_id)}
        report["db_counts"] = _db_counts()
        report["error"] = "真实 broker_service.sync_qmt_account 失败；未伪造成交/持仓。"
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        return 1, report
    report["sync"] = {
        "ok": True,
        "synced_at": synced.get("synced_at"),
        "latency_ms": synced.get("latency_ms"),
        "counts": synced.get("counts") or {},
        "account": _extract_account_summary(synced.get("account") or {}),
    }
    report["db_counts"] = _db_counts()
    report["result"] = "ok"
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print("真实同步成功（临时库）；未发送任何委托/撤单。")
    return 0, report


def _run_order(args: argparse.Namespace, temp_dir: Path) -> tuple[int, dict[str, Any]]:
    from quantdesk import broker_service

    report: dict[str, Any] = {
        "script": "scripts/qmt_real_acceptance.py",
        "stage": "order",
        "started_at": args._started_at,
        "finished_at": "",
        "account_no_masked": _mask_account(args.account_id),
        "read_only": False,
        "orders_sent_by_script": 0,
        "cancels_sent_by_script": 0,
        "isolated_temp_db": True,
        "result": "failed",
    }
    if not args.confirm_real_order or args.confirm_real_order.strip() != CONFIRM_PHRASE:
        report["error"] = f"未提供确认短语 {CONFIRM_PHRASE}：拒绝发送真实委托。"
        report["result"] = "refused"
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        print(report["error"], file=sys.stderr)
        return 2, report
    price_ok = args.price is not None and math.isfinite(float(args.price)) and float(args.price) > 0
    if not args.symbol or not args.side or not args.shares or int(args.shares) <= 0 or not price_ok:
        report["error"] = "order 阶段必须提供 --symbol --side --shares(>0) --price(>0)；拒绝发送委托。"
        report["result"] = "refused"
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        print(report["error"], file=sys.stderr)
        return 2, report
    notional = float(args.shares) * float(args.price)
    if not math.isfinite(notional) or notional <= 0:
        report["error"] = "委托金额无效；拒绝发送委托。"
        report["result"] = "refused"
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        print(report["error"], file=sys.stderr)
        return 2, report
    report["requested_notional"] = round(notional, 2)
    if notional > float(args.max_notional) + 1e-9:
        report["error"] = f"委托金额约 {notional:,.2f} 超过验收脚本安全上限 --max-notional {float(args.max_notional):,.2f}；拒绝。"
        report["result"] = "refused"
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        print(report["error"], file=sys.stderr)
        return 2, report
    # Read-only probe first: never sync/order when the terminal is not actually reachable.
    probe_code, probe_report = _run_probe(args)
    report["probe"] = probe_report["probe"]
    if probe_code != 0:
        report["error"] = "真实 QMT 只读探测失败：未同步、未下单、未写入任何委托。"
        report["db_counts"] = {"orders": 0, "fills": 0, "broker_orders": 0, "broker_positions": 0, "broker_trades": 0}
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        return 1, report
    account_id, _account = _prepare_temp_account(args, temp_dir)
    try:
        synced = broker_service.sync_qmt_account(account_id)
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"同步失败，未发送真实委托：{_safe_message(exc, args.account_id)}"
        report["sync"] = {"ok": False}
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        return 1, report
    report["sync"] = {
        "ok": True,
        "counts": synced.get("counts") or {},
        "account": _extract_account_summary(synced.get("account") or {}),
    }
    # This is the only place in the script that can send a real order; it requires the
    # confirmation phrase, valid parameters and a successful probe+sync first.
    try:
        report["orders_sent_by_script"] = 1
        order_res = broker_service.submit_qmt_order(
            account_id,
            symbol=args.symbol,
            name=args.name or args.symbol,
            side=args.side,
            shares=int(args.shares),
            price=float(args.price),
            order_type="LIMIT",
            source="qmt_acceptance",
            reason="QMT 真实验收脚本（显式确认后提交的 1 笔限价单）",
            plan={"acceptance_script": True, "requested_notional": round(notional, 2)},
        )
        report["order"] = {
            "ok": True,
            "order_id": order_res.get("order_id"),
            "broker_order_id": order_res.get("broker_order_id"),
            "status": order_res.get("status"),
            "sync_ok": order_res.get("sync_ok"),
            "sync_error": _safe_message(order_res.get("sync_error") or "", args.account_id) if order_res.get("sync_error") else None,
        }
        print(f"真实委托已发送：order_id={order_res.get('order_id')} broker_order_id={order_res.get('broker_order_id')} status={order_res.get('status')} sync_ok={order_res.get('sync_ok')}")
        print("成交/撤单最终以券商回报为准；未成交不会记为持仓。")
    except Exception as exc:  # noqa: BLE001
        report["order"] = {"ok": False, "error": _safe_message(exc, args.account_id)}
        report["error"] = "真实委托未成功（见 order.error）；不自动重试。"
        report["db_counts"] = _db_counts()
        report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        # If an order row was created it may be failed/unknown; report the exact local state.
        try:
            from quantdesk import db

            with db.read_conn() as conn:
                rows = conn.execute("SELECT id,status,error,broker_order_id FROM orders WHERE source='qmt_acceptance' ORDER BY created_at DESC LIMIT 5").fetchall()
            report["order_rows"] = [{"id": r["id"], "status": r["status"], "broker_order_id": r["broker_order_id"], "has_error": bool(r["error"])} for r in rows]
        except Exception:  # noqa: BLE001
            pass
        return 1, report
    cancel_failed = False
    if args.cancel_after:
        try:
            report["cancels_sent_by_script"] = 1
            cancel_res = broker_service.cancel_qmt_order(order_res["order_id"], reason="QMT 真实验收脚本撤单")
            report["cancel"] = {"ok": True, "order_id": cancel_res.get("order_id"), "account": _extract_account_summary(cancel_res.get("account") or {})}
            print("撤单请求已发送；最终是否撤单成功以券商回报为准。")
            from quantdesk import db

            with db.read_conn() as conn:
                row = conn.execute("SELECT status, filled_shares, filled_price, broker_order_id FROM orders WHERE id=?", (order_res["order_id"],)).fetchone()
            if row:
                report["order_after_cancel"] = {"status": row["status"], "filled_shares": int(row["filled_shares"] or 0), "filled_price": row["filled_price"], "broker_order_id": row["broker_order_id"]}
        except Exception as exc:  # noqa: BLE001
            cancel_failed = True
            report["cancel"] = {"ok": False, "error": _safe_message(exc, args.account_id)}
            print("撤单未成功；不自动重试，请到 QMT/券商终端核对。", file=sys.stderr)
    report["db_counts"] = _db_counts()
    report["result"] = "cancel_failed" if cancel_failed else "ok"
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return (1 if cancel_failed else 0), report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="QuantDesk real QMT/miniQMT acceptance (no Fake/mock path)")
    parser.add_argument("--stage", choices=["probe", "read", "order"], default="probe", help="probe=只读连接/查询；read=临时库真实同步；order=显式确认后发 1 笔真实限价单")
    parser.add_argument("--qmt-path", default="", help="QMT/miniQMT 的 userdata_mini 目录")
    parser.add_argument("--account-id", required=True, help="券商资金账号（纯数字；输出会脱敏）")
    parser.add_argument("--account-type", choices=["STOCK", "CREDIT"], default="STOCK")
    parser.add_argument("--broker", default="", help="账户券商名称（仅临时库展示用）")
    parser.add_argument("--session-id", type=int, default=None, help="可选 XtQuantTrader session id")
    parser.add_argument("--timeout", type=float, default=8.0, help="探针等待上限（秒，默认 8）")
    parser.add_argument("--no-orders", action="store_true", help="探针/读取阶段不查询委托和成交（仍会查询资产/持仓）")
    parser.add_argument("--symbol", default="", help="order 阶段证券代码，如 sz000088")
    parser.add_argument("--name", default="", help="order 阶段证券名称（可选）")
    parser.add_argument("--side", choices=["buy", "sell"], default=None)
    parser.add_argument("--shares", type=int, default=0)
    parser.add_argument("--price", type=float, default=None)
    parser.add_argument("--cancel-after", action="store_true", help="order 成功后立即发送撤单请求（测试撤单链路，不自动重试）")
    parser.add_argument("--max-notional", type=float, default=5000.0, help="验收脚本真实下单金额安全上限（默认 5000 元）")
    parser.add_argument("--confirm-real-order", default="", help=f"真实下单必须显式提供确认短语：{CONFIRM_PHRASE}")
    parser.add_argument("--report", default="", help="可选：将完整 JSON 报告写入此文件")
    parser.add_argument("--keep-temp", action="store_true", help="保留临时 QuantDesk 数据目录用于排查（默认自动删除）")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args._started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    if not re.fullmatch(r"\d{4,20}", str(args.account_id or "")):
        parser.error("--account-id 必须是 4–20 位数字（资金账号）；脚本不会连接真实账户做任何操作")
    if args.stage in {"probe", "read", "order"}:
        if not args.qmt_path or not Path(args.qmt_path).expanduser().is_dir():
            # Do not pretend this is a broker connection failure: it is a local path config error.
            print(f"QMT userdata_mini 目录不存在或未提供：{args.qmt_path or '未提供'}。未尝试连接，未发送任何委托。", file=sys.stderr)
            return 2
    temp_dir = Path(tempfile.mkdtemp(prefix="qd_qmt_accept_"))
    # Must be set before importing quantdesk.config/db (inside the stage functions).  The script
    # deliberately has no mode that opens the production data directory.
    os.environ["QUANTDESK_DATA_DIR"] = str(temp_dir)
    report: dict[str, Any]
    try:
        if args.stage == "probe":
            code, report = _run_probe(args)
        elif args.stage == "read":
            code, report = _run_read(args, temp_dir)
        else:
            code, report = _run_order(args, temp_dir)
    finally:
        if not args.keep_temp:
            shutil.rmtree(temp_dir, ignore_errors=True)
        else:
            print(f"临时数据目录保留：{temp_dir}")
    report["exit_code"] = code
    _write_report(args.report or None, report)
    if args.report:
        print(f"JSON report: {args.report}")
    print(f"RESULT: {report.get('result')} (exit={code})")
    return code


if __name__ == "__main__":
    raise SystemExit(main())

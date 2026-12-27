"""Run the V3.2 strategy-lab backtests and persist reports (optionally seed the shadow sim accounts).

Usage:
  python scripts/run_backtests.py              # recompute reports for all strategies (uses cached 2y bars)
  python scripts/run_backtests.py --accounts   # also create the two default forward-test accounts if missing
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quantdesk import config, db, strategy_lab, simulation


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--accounts", action="store_true", help="create default sim accounts if none exist")
    ap.add_argument("--only", default="", help="comma separated strategy ids (reports only)")
    args = ap.parse_args()
    started = time.time()
    data = strategy_lab.load_features(force=True)
    stocks = data["stocks"]
    print(f"[backtest] universe={len(stocks)} as_of={data['universe'].get('as_of')}")
    ids = [x.strip() for x in args.only.split(",") if x.strip()] or [s["id"] for s in strategy_lab.STRATEGIES]
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    compact: dict[str, dict] = {}
    with db.write_conn() as conn:
        for sid in ids:
            st = strategy_lab.STRATEGY_BY_ID[sid]
            report = strategy_lab.evaluate_windows(st, stocks)
            for w in ("full", "train", "oos"):
                report[w].pop("events", None)
            conn.execute(
                "INSERT OR REPLACE INTO strategy_reports(strategy_id,name,group_name,payload_json,updated_at) VALUES (?,?,?,?,?)",
                (sid, report["name"], report["group"], json.dumps(report, ensure_ascii=False), now),
            )
            compact[sid] = {k: report[k]["metrics"] for k in ("full", "train", "oos")}
            f, tr, o = compact[sid]["full"], compact[sid]["train"], compact[sid]["oos"]
            print(f"{sid:24s} F {f['total_return_pct']:7.1f}% DD{f['max_drawdown_pct']:6.1f}% sh{f['sharpe']:5.2f} tr{f['trades_closed']:3d} | IN {tr['total_return_pct']:7.1f}% | OOS {o['total_return_pct']:7.1f}% DD{o['max_drawdown_pct']:6.1f}% sh{o['sharpe']:5.2f} win{o['win_rate_pct']:5.1f}%")
    # compact research snapshot for docs/cloud sync (not authoritative; SQLite is).
    Path("data/quant/strategy_reports_summary.json").write_text(json.dumps({"generated_at": now, "universe": data["universe"], "windows": {"full": [strategy_lab.FULL_START, strategy_lab.OOS_END], "train": [strategy_lab.TRAIN_START, strategy_lab.TRAIN_END], "oos": [strategy_lab.OOS_START, strategy_lab.OOS_END]}, "results": compact}, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.accounts:
        existing = simulation.list_accounts()
        if existing:
            print(f"[sim] already {len(existing)} account(s); not creating duplicates")
        else:
            for sid, name in [("v2_breakout_trail", "主模拟盘 · 突破趋势H · 10万"), ("v2_ma_trend", "对照盘 · 双均线G · 10万")]:
                st = simulation.create_account(sid, name, 100000.0)
                a = st["account"]
                print(f"[sim] {a['name']} {a['id']} cash={a['cash']} pending={len(st['pending_orders'])} last_sig={a['last_signal_date']}")
    print(f"[done] {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()

"""Import the V3.8 research fund-flow cache into ``fund_flow_daily``.

The 116-liquid-stock strategy universe needs ~120 trading days (2026-07-03~2026-12-25)
of Sina four-tier money flow to reproduce the V3.8 short-term research candidates
(``v38_flow_mom_strong`` / ``v38_flow_mom_cool``) and to generate future signals.

* Units match the production DB: ``main_net`` = super-large + large net inflow in 万元.
* Existing rows (which may carry close/change_pct/main_net_pct) are preserved; only the
  five flow columns are upserted for cache rows.
* Idempotent. Does not touch users/settings/cache.

Usage:
    python scripts/import_flow_cache.py                # data/quant/quantdesk.db
    python scripts/import_flow_cache.py <db> [<db> ...]
    python scripts/import_flow_cache.py --cache build/v38_flow_cache.json data/quant/quantdesk.db
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / "build" / "v38_flow_cache.json"
DEFAULT_DB = ROOT / "data" / "quant" / "quantdesk.db"

UPSERT = """
INSERT INTO fund_flow_daily
    (symbol, trade_date, close, change_pct, main_net, main_net_pct,
     super_large_net, super_large_pct, large_net, large_pct,
     medium_net, medium_pct, small_net, small_pct)
VALUES (?, ?, NULL, NULL, ?, NULL, ?, NULL, ?, NULL, ?, NULL, ?, NULL)
ON CONFLICT(symbol, trade_date) DO UPDATE SET
    main_net=excluded.main_net,
    super_large_net=excluded.super_large_net,
    large_net=excluded.large_net,
    medium_net=excluded.medium_net,
    small_net=excluded.small_net
"""


def import_cache(db_path: Path, cache: dict) -> tuple[int, int]:
    if not db_path.exists():
        raise FileNotFoundError(db_path)
    rows = []
    for sym, items in cache.items():
        for r in items or []:
            d = str(r.get("date") or "")[:10]
            if not d:
                continue
            rows.append(
                (
                    sym,
                    d,
                    float(r.get("main_net") or 0.0),
                    float(r.get("super_large_net") or 0.0),
                    float(r.get("large_net") or 0.0),
                    float(r.get("medium_net") or 0.0),
                    float(r.get("small_net") or 0.0),
                )
            )
    conn = sqlite3.connect(str(db_path))
    try:
        # Ensure the table exists even on a pristine DB copy.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS fund_flow_daily (
                symbol TEXT NOT NULL, trade_date TEXT NOT NULL, close REAL, change_pct REAL,
                main_net REAL, main_net_pct REAL, super_large_net REAL, super_large_pct REAL,
                large_net REAL, large_pct REAL, medium_net REAL, medium_pct REAL,
                small_net REAL, small_pct REAL, PRIMARY KEY(symbol,trade_date))"""
        )
        before = conn.execute("SELECT COUNT(*) FROM fund_flow_daily").fetchone()[0]
        conn.executemany(UPSERT, rows)
        conn.commit()
        after = conn.execute("SELECT COUNT(*) FROM fund_flow_daily").fetchone()[0]
        syms = conn.execute("SELECT COUNT(DISTINCT symbol) FROM fund_flow_daily").fetchone()[0]
    finally:
        conn.close()
    print(f"{db_path}: +{after - before} rows (total {after}, {syms} symbols, cache rows {len(rows)})")
    return after - before, after


def main(argv: list[str]) -> int:
    cache_path = DEFAULT_CACHE
    rest: list[str] = []
    i = 0
    while i < len(argv):
        if argv[i] == "--cache" and i + 1 < len(argv):
            cache_path = Path(argv[i + 1])
            i += 2
            continue
        rest.append(argv[i])
        i += 1
    if not cache_path.exists():
        print(f"cache not found: {cache_path}", file=sys.stderr)
        return 2
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    dbs = [Path(p) for p in rest] or [DEFAULT_DB]
    for db in dbs:
        import_cache(db, cache)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

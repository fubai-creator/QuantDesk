"""One-command health check for a running QuantDesk V3 server (V3.8 accounts-aware).

Usage:
  python scripts/verify.py --url http://127.0.0.1:8765 --token <访问口令> \
      --username <管理员用户名> --password <管理员密码>

Environment fallbacks: QUANTDESK_ACCESS_TOKEN, QUANTDESK_VERIFY_USER, QUANTDESK_VERIFY_PASSWORD.
V3.8 requires logging in with an **admin** account (normal APIs need a session; accounts/audit
checks are admin-only). Exits non-zero on unhealthy API, auth failure, DB/audit mismatch or
missing V3 research fields.
"""

from __future__ import annotations

import argparse
import os
import sys

import requests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--token", default=os.environ.get("QUANTDESK_ACCESS_TOKEN", ""), help="服务器访问口令（远程/公网模式必填；也可用环境变量 QUANTDESK_ACCESS_TOKEN）")
    ap.add_argument("--username", default=os.environ.get("QUANTDESK_VERIFY_USER", ""), help="管理员用户名（或环境变量 QUANTDESK_VERIFY_USER）")
    ap.add_argument("--password", default=os.environ.get("QUANTDESK_VERIFY_PASSWORD", ""), help="管理员密码（或环境变量 QUANTDESK_VERIFY_PASSWORD）")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    session = requests.Session()
    base_headers = {"bypass-tunnel-reminder": "true", "ngrok-skip-browser-warning": "true"}
    if args.token:
        base_headers["X-QuantDesk-Token"] = args.token
    session.headers.update(base_headers)

    def wait_text(resp: requests.Response, limit: int = 180) -> str:
        try:
            return str(resp.json().get("detail", ""))[:limit]
        except Exception:  # noqa: BLE001
            return resp.text[:limit].replace("\n", " ")

    try:
        health_resp = session.get(base + "/api/health", timeout=20)
        if health_resp.status_code == 401 and args.token:
            print(f"[FAIL] 服务器访问口令错误或缺失（HTTP 401）：{wait_text(health_resp)}")
            return 1
        health = health_resp.json()
        status_resp = session.get(base + "/api/auth/status", timeout=20)
        status = status_resp.json()
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] API unreachable: {exc}")
        return 1
    if status.get("needs_setup"):
        print("[FAIL] V3.7 尚未初始化管理员：请先打开页面，在“初始化管理员账号”创建管理员后再运行 verify.py。")
        return 1
    if not args.username or not args.password:
        print("[FAIL] V3.7 需要管理员登录：请传 --username/--password（或环境变量 QUANTDESK_VERIFY_USER / QUANTDESK_VERIFY_PASSWORD）。")
        return 1
    try:
        login_resp = session.post(base + "/api/auth/login", json={"username": args.username, "password": args.password}, timeout=20)
        if login_resp.status_code != 200:
            print(f"[FAIL] 管理员登录失败（HTTP {login_resp.status_code}）：{wait_text(login_resp)}")
            return 1
        login_data = login_resp.json()
        session.headers.update({"Authorization": "Bearer " + login_data["token"]})
        accounts = session.get(base + "/api/accounts", timeout=20).json()
        market = session.get(base + "/api/market", timeout=60).json()
        strategies = session.get(base + "/api/strategies", timeout=30).json()
        strategy_detail = session.get(base + "/api/strategies/v38_flow_mom_strong", timeout=30).json()
        trade_plans = session.get(base + "/api/trade/plans", timeout=20).json()
        sim = session.get(base + "/api/sim", timeout=30).json()
        review = session.get(base + "/api/review", timeout=30).json()
        overview = session.get(base + "/api/admin/overview", timeout=30).json()
        conversations = session.get(base + "/api/ai/conversations", timeout=30).json()
        admin_settings = session.get(base + "/api/admin/settings", timeout=20).json()
        kline_symbol = ((market.get("advanced") or [{}])[0] or {}).get("code") or "600570"
        stock_detail = session.get(base + f"/api/stock/{kline_symbol}", timeout=40).json()
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] API unreachable / unauthorized after login: {exc}")
        return 1
    ok = True
    checks = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        checks.append((name, bool(cond), detail))
        ok = ok and bool(cond)

    chain = health.get("db", {}).get("audit_chain", {})
    meta, summary = market.get("meta", {}), market.get("summary", {})
    schema = health.get("db", {}).get("schema") or 0
    stats = overview.get("stats", {}) if isinstance(overview, dict) else {}
    users = overview.get("users", []) if isinstance(overview, dict) else []
    viewer = overview.get("viewer", {}) if isinstance(overview, dict) else {}
    history = stock_detail.get("history") or []
    span_days = 0
    if len(history) >= 2:
        try:
            from datetime import date

            span_days = (date.fromisoformat(str(history[-1]["date"])) - date.fromisoformat(str(history[0]["date"]))).days
        except (ValueError, KeyError, TypeError):
            span_days = 0
    try:
        version_parts = str(health.get("version", "0")).split(".")
        version_ok = version_parts[0] == "3" and int(version_parts[1]) >= 9
    except (ValueError, IndexError):
        version_ok = False
    check("version 3.9+", version_ok, str(health.get("version")))
    check("health ok", health.get("ok") is True)
    check("V3.9 accounts enabled (schema v12 + users)", int(schema) >= 12 and int(stats.get("users_total") or 0) >= 1, f"schema={schema}, users={stats.get('users_total')}")
    check("admin login + role check", login_data.get("user", {}).get("role") == "admin" and bool(users), f"user={login_data.get('user', {}).get('username')}, role={login_data.get('user', {}).get('role')}, is_super={login_data.get('user', {}).get('is_super')}")
    check("V3.7 protected super administrator present", int(stats.get("super_admins") or 0) >= 1 and any(u.get("is_super") for u in users), f"super_admins={stats.get('super_admins')}, viewer_is_super={viewer.get('is_super')}")
    check("V3.7 settings expose account/login limits", all(k in admin_settings for k in ("allow_registration", "max_users", "max_sessions_per_user", "user_count", "can_edit")) and int(admin_settings.get("max_sessions_per_user") or 0) >= 1, f"max_users={admin_settings.get('max_users')}, max_sessions_per_user={admin_settings.get('max_sessions_per_user')}, allow_registration={admin_settings.get('allow_registration')}")
    check("per-user conversations endpoint", isinstance(conversations.get("conversations"), list), f"{len(conversations.get('conversations') or [])} conversations for admin")
    check("admin overview + active sessions", int(stats.get("active_sessions") or 0) >= 1 and "events" in overview, f"active_sessions={stats.get('active_sessions')}")
    check("V3.7 K-line ~1 year (240-300 bars, span >= 300 days)", 240 <= len(history) <= 300 and span_days >= 300 and "300" in str(stock_detail.get("history_source", "")), f"{kline_symbol}: {len(history)} bars, {history[0].get('date') if history else '?'} → {history[-1].get('date') if history else '?'} ({span_days} days)")
    if args.token:
        try:
            no_token = requests.get(base + "/api/health", headers={"bypass-tunnel-reminder": "true", "ngrok-skip-browser-warning": "true"}, timeout=20)
            check("remote access token required (401 without X-QuantDesk-Token)", no_token.status_code == 401, f"HTTP {no_token.status_code}")
        except Exception as exc:  # noqa: BLE001
            check("remote access token required (401 without X-QuantDesk-Token)", False, str(exc)[:80])
    check("market loaded", health.get("market_loaded") is True, str(health.get("market_fetched_at")))
    check("A-share universe ~5k", int(meta.get("stock_count") or 0) > 5_000, str(meta.get("stock_count")))
    check("exchange funds included", int(meta.get("fund_count") or 0) > 2_000, str(meta.get("fund_count")))
    check("deep shortlist 60 + funds", len(market.get("advanced", [])) == 60 and len(market.get("fund_advanced", [])) >= 15, f"{len(market.get('advanced', []))} + {len(market.get('fund_advanced', []))}")
    check("smart-money factor available", int((market.get("deep_stats") or {}).get("smart_money_available") or 0) >= 59, str((market.get("deep_stats") or {}).get("smart_money_available")))
    adv = market.get("advanced") or []
    check("V3.8 overheat soft-penalty fields present", all(k in x for x in adv for k in ("risk_flags", "overheat_penalty", "action_score", "risk_level", "position_multiplier")), f"top: {adv[0].get('name') if adv else '—'} final={adv[0].get('final_score') if adv else '—'} action={adv[0].get('action_score') if adv else '—'} penalty={adv[0].get('overheat_penalty') if adv else '—'}")
    check("V3.8 overheat is never a hard block", not any(any("短线过热" in str(b) for b in (x.get("block_reasons") or [])) for x in adv), "no '短线过热' block reasons")
    action_formula = str((market.get("strategy") or {}).get("action_score_formula", ""))
    check("V3.8 scoring_note + action formula", bool((market.get("meta") or {}).get("scoring_note")) and "action_score" in action_formula and "过热扣分" in action_formula and (market.get("strategy") or {}).get("overheat_policy") == "soft_penalty_only", "scoring_note + soft overheat policy present")
    st = market.get("short_term") or {}
    st_meta = st.get("meta") or {}
    check("V3.8 short_term watchlist (momentum + limit_up + zt_stats)", len(st.get("momentum") or []) >= 1 and len(st.get("limit_up") or []) >= 1 and bool(st_meta.get("zt_stats")), f"momentum={len(st.get('momentum') or [])}, limit_up={len(st.get('limit_up') or [])}")
    fb = st_meta.get("first_board_backtest") or {}
    check("V3.8 first-board study shows both directions", bool((fb.get("first_board") or {}).get("n")) and bool(((fb.get("liquid116") or {}).get("first_board") or {}).get("n")) and bool(fb.get("disclaimer")), f"13d n={(fb.get('first_board') or {}).get('n')}, 116-pool n={((fb.get('liquid116') or {}).get('first_board') or {}).get('n')}")
    check("audit hash chain valid", chain.get("ok") is True, str(chain))
    check("real broker registry present", any(b.get("id") == "qmt_real" for b in accounts.get("brokers", [])), str([b.get("id") for b in accounts.get("brokers", [])]))
    # V3.8: an explicit local paper account ('paper') is a legitimate user-created tool; only
    # simulated accounts masquerading as real/manual-live accounts are a problem.
    check("no fake real account (paper account must be explicit)", all((a.get("account_type") == "paper") or not a.get("is_simulated") for a in accounts.get("accounts", [])), str([(a.get("id"), a.get("account_type"), a.get("is_simulated")) for a in accounts.get("accounts", [])]))
    check("summary arithmetic", abs(float(summary.get("planned_amount") or 0) - sum((x.get("plan") or {}).get("estimated_amount", 0) for x in market.get("action_plan", []))) < 0.05, str(summary.get("planned_amount")))
    strat_list = strategies.get("strategies", [])
    check("V3.8 strategy lab: 9 examples + 2 validated + 3 short-term research candidates", len(strat_list) == 14 and sum(1 for x in strat_list if x.get("validated")) == 2 and sum(1 for x in strat_list if x.get("group") == "short_term") == 3, str(len(strat_list)))
    verified = [x for x in strat_list if x.get("validated") and (x.get("windows") or {}).get("oos", {}).get("total_return_pct", -999) > (x.get("windows") or {}).get("oos", {}).get("benchmark_return_pct", 0)]
    check("V3.2 validated candidates beat OOS benchmark", len(verified) == 2, str([x.get("id") for x in verified]))
    check("V3.8 flow candidate report + window fields", strategy_detail.get("backtest_window") == ["2026-07-03", "2026-12-25"] and strategy_detail.get("max_hold_days") == 2 and strategy_detail.get("max_entry_gap_pct") == 5.0 and bool(strategy_detail.get("window_note")) and ((strategy_detail.get("full") or {}).get("metrics") or {}).get("trades_closed") == 221, f"full ret={((strategy_detail.get('full') or {}).get('metrics') or {}).get('total_return_pct')}%, mdd={((strategy_detail.get('full') or {}).get('metrics') or {}).get('max_drawdown_pct')}%")
    check("V3.8 rule-trade plans endpoint", isinstance(trade_plans.get("plans"), list), f"{len(trade_plans.get('plans') or [])} plans for admin")
    sim_accounts = sim.get("accounts", [])
    check("V3.2 shadow simulation: 2 virtual accounts seeded", len(sim_accounts) == 2 and all(a["account"]["initial_cash"] == 100000 for a in sim_accounts), str([(a["account"]["id"], a["account"]["total_equity"]) for a in sim_accounts]))
    check("V3.2 shadow simulation is virtual only (no broker/同花顺 linkage)", "不连接券商" in str(sim.get("disclaimer", "")) and "不登录同花顺" in str(sim.get("disclaimer", "")), "disclaimer present")
    review_accounts = review.get("accounts", [])
    check("V3.3 daily review snapshots present", len(review_accounts) >= 2 and all("execution" in a and "triggers" in a and "suggested_defense" in a for a in review_accounts), f"{len(review_accounts)} accounts · market={((review.get('market') or {}).get('label') or '—')}")
    check("V3.3 review includes actual-vs-signal ledger", any(len((a.get("execution") or {}).get("rows") or []) > 0 for a in review_accounts), "signal rows present")
    for name, passed, detail in checks:
        print(("[PASS] " if passed else "[FAIL] ") + name + (f" — {detail}" if detail else ""))
    print(f"\nQuantDesk {health.get('version')} · {meta.get('stock_count')} A-shares + {meta.get('fund_count')} funds · {len(accounts.get('accounts', []))} real accounts · {stats.get('users_total', 0)} users · DB schema {schema} · audit {chain}")
    try:
        session.post(base + "/api/auth/logout", timeout=10)
    except Exception:  # noqa: BLE001
        pass
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())

"""Exchange-traded RMB fund universe (SSE/SZSE ETFs, LOFs, REITs/closed-end funds).

Separate from A-share alpha model: funds have no PE/PB or stock order-flow tiers,
so they use a five-factor fund momentum/liquidity/order-book model. They are never mixed
into the A-share action plan or auto-trading candidate list.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import deep, factors
from .config import DATA_DIR

LOG = logging.getLogger("quantdesk.funds")
FUND_LIST_CACHE = DATA_DIR / "fund_list_cache.json"
FUND_UNIVERSE_CACHE = DATA_DIR / "fund_universe_cache.json"
FUND_LIST_TTL = 6 * 3600.0
FUND_FINAL_WEIGHTS = {"quant": 0.50, "technical": 0.25, "order_flow": 0.13, "chip": 0.12}
FUND_ELIGIBLE_MIN_AMOUNT_YI = 0.5
FUND_ELIGIBLE_MIN_SIZE_YI = 2.0
CASH_LIKE = re.compile(r"货币|现金|添益|日利|快线|短融|理财|保证金|保证金快线")
T0_HINTS = ["黄金", "白银", "豆粕", "原油", "能源化工", "有色", "纳指", "纳斯达克", "标普", "道琼斯", "恒生", "港股", "恒指", "日经", "德国", "法国", "东南亚", "亚太", "美国", "国债", "政金债", "地方政府债", "短融", "信用债", "货币", "现金", "添益", "日利", "快线"]
EXCLUDE_BY_NAME = re.compile(r"港股通")


def fund_type_of(quote_type: str, name: str) -> str:
    t = str(quote_type or "").upper()
    if t == "ETF":
        return "ETF"
    if t == "LOF":
        return "LOF"
    if "REIT" in name.upper():
        return "REITs"
    if t == "FJ":
        return "封闭基金"
    return t or "场内基金"


def _load_fund_list() -> list[dict[str, Any]]:
    """Sina exchange fund lists: codes/names/categories. Cached on disk."""

    if FUND_LIST_CACHE.exists():
        try:
            obj = json.loads(FUND_LIST_CACHE.read_text(encoding="utf-8"))
            if time.time() - float(obj.get("fetched_ts", 0)) < FUND_LIST_TTL and obj.get("rows"):
                return obj["rows"]
        except (OSError, ValueError):
            pass
    import akshare as ak

    categories = ["ETF基金", "LOF基金", "封闭式基金"]
    with cf.ThreadPoolExecutor(3) as pool:
        futures = {cat: pool.submit(ak.fund_etf_category_sina, symbol=cat) for cat in categories}
        frames = {cat: fut.result() for cat, fut in futures.items()}
    rows: dict[str, dict[str, Any]] = {}
    for cat, df in frames.items():
        if df is None or df.empty:
            continue
        for _, r in df.iterrows():
            code = str(r.get("代码") or "").strip().lower()
            if len(code) != 8 or code[:2] not in {"sh", "sz"} or not code[2:].isdigit():
                continue
            if code in rows:
                continue
            rows[code] = {"symbol": code, "name": str(r.get("名称") or "").strip(), "category": cat}
    out = list(rows.values())
    if out:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FUND_LIST_CACHE.write_text(json.dumps({"fetched_ts": time.time(), "rows": out}, ensure_ascii=False), encoding="utf-8")
    return out


def _pct(series: pd.Series) -> pd.Series:
    return series.rank(pct=True, method="average") * 100.0


def _interp(series: pd.Series, points: list[float], vals: list[float]) -> pd.Series:
    return pd.Series(np.interp(series.fillna(0).astype(float), points, vals), index=series.index)


def fetch_fund_rows() -> list[dict[str, Any]]:
    """Fetch all SSE/SZSE listed funds (including suspended rows), merging Sina list + Tencent quotes."""

    try:
        items = _load_fund_list()
    except Exception as exc:  # noqa: BLE001
        LOG.warning("Sina fund list failed: %s", exc)
        items = []
    if not items and FUND_LIST_CACHE.exists():
        try:
            items = json.loads(FUND_LIST_CACHE.read_text(encoding="utf-8")).get("rows", [])
        except (OSError, ValueError):
            items = []
    codes = [x["symbol"] for x in items]
    quotes: dict[str, dict[str, Any]] = {}
    if codes:
        chunks = [codes[i : i + 80] for i in range(0, len(codes), 80)]
        try:
            with cf.ThreadPoolExecutor(max_workers=8) as pool:
                parts = list(pool.map(deep.fetch_batch_quotes, chunks))
            quotes = {k: v for p in parts for k, v in p.items()}
        except Exception as exc:  # noqa: BLE001
            LOG.warning("Tencent fund quotes failed: %s", exc)
    rows: list[dict[str, Any]] = []
    for item in items:
        sym, name = item["symbol"], item["name"]
        q = quotes.get(sym, {})
        price = q.get("price")
        if not price or price <= 0:
            continue  # delisted/no current quote; keep search index clean
        ft = fund_type_of(q.get("asset_type", ""), name)
        amount_wan = q.get("amount_wan") or 0.0
        d5, d10, d20, d60, w52, y = (q.get(k) for k in ["zdf_d5", "zdf_d10", "zdf_d20", "zdf_d60", "zdf_w52", "zdf_y"])
        rows.append(
            {
                "symbol": sym, "code": sym[-6:], "name": name, "asset_class": "fund", "fund_type": ft, "board": ft,
                "price": price, "prev_close": q.get("prev_close"), "open": q.get("open"), "high": None, "low": None,
                "change_pct": q.get("change_pct"), "amount_wan": amount_wan, "amount_yi": round(amount_wan / 10000.0, 3),
                "turnover_yi": round(amount_wan / 10000.0, 3), "turnover_rate": q.get("turnover_rate"), "volume_ratio": q.get("volume_ratio"),
                "amplitude": q.get("amplitude"), "total_cap_yi": q.get("total_cap_yi"), "size_yi": q.get("total_cap_yi"),
                "zdf_d5": d5, "zdf_d10": d10, "zdf_d20": d20, "zdf_d60": d60, "zdf_w52": w52, "zdf_y": y,
                "outer_volume": q.get("outer_volume"), "inner_volume": q.get("inner_volume"), "active_buy_ratio": q.get("active_buy_ratio"),
                "queue_imbalance": q.get("queue_imbalance"), "bid5_volume": q.get("bid5_volume"), "ask5_volume": q.get("ask5_volume"),
                "vwap": q.get("vwap"), "quote_time": q.get("quote_time"), "is_t0_possible": any(k in name for k in T0_HINTS),
            }
        )
    return rows


def score_funds(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Five-factor model for funds (no PE/PB, no stock main-flow tiers, no stock news)."""

    if not rows:
        return []
    df = pd.DataFrame(rows)
    base_reason = pd.Series("场内基金候选", index=df.index, dtype="object")
    cash_like = df["name"].str.contains(CASH_LIKE, regex=True, na=False)
    base_reason.loc[df["amount_yi"] < FUND_ELIGIBLE_MIN_AMOUNT_YI] = f"成交额不足{FUND_ELIGIBLE_MIN_AMOUNT_YI}亿"
    base_reason.loc[df["size_yi"].fillna(0) < FUND_ELIGIBLE_MIN_SIZE_YI] = f"规模不足{FUND_ELIGIBLE_MIN_SIZE_YI}亿"
    base_reason.loc[cash_like] = "货币/现金管理类，不适用进攻策略"
    base_reason.loc[df["name"].str.contains(EXCLUDE_BY_NAME, regex=True, na=False)] = "港股通主题基金，按范围排除"
    base_reason.loc[df["zdf_d5"].isna() | df["zdf_d20"].isna() | df["zdf_d60"].isna() | df["zdf_d10"].isna()] = "历史涨幅数据不足"
    base_reason.loc[df["change_pct"].abs() >= 9.5] = "极端涨跌，不追"
    base_reason.loc[df["price"] < 0.2] = "基金价格异常"
    df["status_reason"] = base_reason
    df["eligible"] = base_reason.eq("场内基金候选")
    e = df[df["eligible"]].copy()
    factor_cols = ["momentum", "trend", "volume", "flow", "volatility", "valuation"]
    for c in [*factor_cols, "quant_score"]:
        df[c] = np.nan
    if not e.empty:
        median = float(e["change_pct"].median())
        rel = e["change_pct"] - median
        momentum = 0.30 * _pct(rel) + 0.40 * _pct(e["zdf_d5"]) + 0.30 * _pct(e["zdf_d10"])
        trend = 0.35 * _pct(e["zdf_d20"]) + 0.30 * _pct(e["zdf_d60"]) + 0.20 * _pct(e["zdf_w52"]) + 0.15 * _pct(e["zdf_y"])
        lb_u = _interp(e["volume_ratio"], [0, 0.5, 0.8, 1.1, 1.8, 3, 5, 8], [0, 15, 40, 70, 100, 95, 65, 30])
        hsl_u = _interp(e["turnover_rate"], [0, 0.3, 1, 2, 4, 8, 15, 25], [0, 25, 60, 85, 100, 95, 70, 35])
        amount_rank = _pct(np.log1p(e["amount_wan"]))
        confirm = np.select([(e["change_pct"] > 0) & (e["volume_ratio"] > 1.0), (e["change_pct"] > 0), e["volume_ratio"] > 1.0], [100.0, 55.0, 40.0], default=15.0)
        volume = 0.35 * lb_u + 0.30 * hsl_u + 0.20 * amount_rank + 0.15 * pd.Series(confirm, index=e.index)
        active_u = np.interp(e["active_buy_ratio"].fillna(0.5), [0.3, 0.4, 0.45, 0.5, 0.55, 0.62, 0.72, 0.85], [0, 20, 40, 60, 82, 100, 92, 72])
        queue_u = np.interp(e["queue_imbalance"].fillna(0.0), [-1, -0.7, -0.4, -0.15, 0, 0.15, 0.4, 0.7, 1], [5, 15, 30, 48, 58, 72, 88, 100, 90])
        flow = 0.65 * active_u + 0.35 * queue_u
        volatility = _interp(e["amplitude"], [0, 0.3, 0.8, 1.5, 2.5, 4.0, 6.0, 9.0, 15.0], [0, 20, 55, 85, 100, 88, 55, 15, 0])
        # Final fund score is explicit: momentum 30, trend 25, volume 20, order-book flow 15, volatility 10.
        composite = 0.30 * momentum + 0.25 * trend + 0.20 * volume + 0.15 * flow + 0.10 * volatility
        for name, vals in [("momentum", momentum), ("trend", trend), ("volume", volume), ("flow", flow), ("volatility", volatility)]:
            df.loc[e.index, name] = vals.clip(0, 100).round(1)
        df.loc[e.index, "valuation"] = np.nan
        df.loc[e.index, "quant_score"] = composite.clip(0, 100).round(1)
    df["quant_rank"] = pd.Series(pd.NA, index=df.index, dtype="Int64")
    if not e.empty:
        df.loc[e.index, "quant_rank"] = df.loc[e.index, "quant_score"].rank(ascending=False, method="min").astype("Int64")
    df = df.sort_values(["eligible", "quant_score"], ascending=[False, False], na_position="last").reset_index(drop=True)
    out = []
    for _, r in df.iterrows():
        vals = {k: (None if pd.isna(r.get(k)) else round(float(r.get(k)), 1)) for k in factor_cols}
        out.append(
            {
                "symbol": r["symbol"], "code": r["code"], "name": r["name"], "board": r["board"], "fund_type": r["fund_type"], "asset_class": "fund",
                "price": round(float(r["price"]), 3), "change_pct": None if pd.isna(r["change_pct"]) else round(float(r["change_pct"]), 2),
                "turnover_yi": float(r["turnover_yi"]), "turnover_rate": None if pd.isna(r["turnover_rate"]) else round(float(r["turnover_rate"]), 2),
                "volume_ratio": None if pd.isna(r["volume_ratio"]) else round(float(r["volume_ratio"]), 2),
                "pe_ttm": None, "pb": None, "main_net_wan": None,
                "quant_score": None if pd.isna(r["quant_score"]) else round(float(r["quant_score"]), 1),
                "quant_rank": int(r["quant_rank"]) if pd.notna(r["quant_rank"]) else None,
                "eligible": bool(r["eligible"]), "reason": str(r["status_reason"]),
                "final_score": None, "technical_score": None, "execution_ok": False, "blocked_count": None,
                "factors": vals, "is_t0_possible": bool(r["is_t0_possible"]),
                "raw": {
                    "zdf_d5": None if pd.isna(r["zdf_d5"]) else round(float(r["zdf_d5"]), 2), "zdf_d10": None if pd.isna(r["zdf_d10"]) else round(float(r["zdf_d10"]), 2),
                    "zdf_d20": None if pd.isna(r["zdf_d20"]) else round(float(r["zdf_d20"]), 2), "zdf_d60": None if pd.isna(r["zdf_d60"]) else round(float(r["zdf_d60"]), 2),
                    "zdf_w52": None if pd.isna(r["zdf_w52"]) else round(float(r["zdf_w52"]), 2), "zdf_y": None if pd.isna(r["zdf_y"]) else round(float(r["zdf_y"]), 2),
                    "turnover_yi": float(r["turnover_yi"]), "turnover_rate": None if pd.isna(r["turnover_rate"]) else round(float(r["turnover_rate"]), 2),
                    "volume_ratio": None if pd.isna(r["volume_ratio"]) else round(float(r["volume_ratio"]), 2),
                    "amplitude": None if pd.isna(r["amplitude"]) else round(float(r["amplitude"]), 2),
                    "size_yi": None if pd.isna(r["size_yi"]) else round(float(r["size_yi"]), 1),
                    "active_buy_ratio": None if pd.isna(r["active_buy_ratio"]) else round(float(r["active_buy_ratio"]), 4),
                    "queue_imbalance": None if pd.isna(r["queue_imbalance"]) else round(float(r["queue_imbalance"]), 4),
                    "vwap": None if pd.isna(r["vwap"]) else round(float(r["vwap"]), 3),
                },
            }
        )
    return out


def fetch_fund_universe() -> list[dict[str, Any]]:
    rows = score_funds(fetch_fund_rows())
    if rows:
        try:
            FUND_UNIVERSE_CACHE.write_text(json.dumps({"fetched_at": deep.iso_now(), "rows": rows}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return rows


def load_cached_funds(max_age_sec: float = 12 * 3600) -> list[dict[str, Any]]:
    try:
        if FUND_UNIVERSE_CACHE.exists():
            obj = json.loads(FUND_UNIVERSE_CACHE.read_text(encoding="utf-8"))
            ts = obj.get("fetched_at")
            if ts and (deep.now_cn() - deep.datetime.fromisoformat(ts)).total_seconds() < max_age_sec:
                return obj.get("rows", [])
    except (OSError, ValueError):
        pass
    return []


def _fund_flow_score(quote: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    active = quote.get("active_buy_ratio")
    queue = quote.get("queue_imbalance")
    active_u = float(np.interp(active, [0.30, 0.40, 0.45, 0.50, 0.55, 0.62, 0.72, 0.85], [0, 20, 40, 60, 82, 100, 92, 72])) if active is not None else 50.0
    queue_u = float(np.interp(queue, [-1, -0.7, -0.4, -0.15, 0, 0.15, 0.4, 0.7, 1], [5, 15, 30, 48, 58, 72, 88, 100, 90])) if queue is not None else 50.0
    return round(0.65 * active_u + 0.35 * queue_u, 1), {"active_buy_ratio": active, "queue_imbalance": queue, "outer_volume": quote.get("outer_volume"), "inner_volume": quote.get("inner_volume"), "bid5_volume": quote.get("bid5_volume"), "ask5_volume": quote.get("ask5_volume"), "vwap_today": quote.get("vwap")}


def _fund_reasons(item: dict[str, Any]) -> list[str]:
    """Short human-readable rationale for fund items (deep quantities already attached)."""

    raw, f, t, deep_data = item.get("raw") or {}, item.get("factors") or {}, item.get("technicals") or {}, item.get("deep") or {}
    reasons = []
    if raw.get("zdf_d20") is not None:
        reasons.append(f"5日/20日/60日涨幅 {raw.get('zdf_d5')}% / {raw.get('zdf_d20')}% / {raw.get('zdf_d60')}%；成交额 {raw.get('turnover_yi'):.2f} 亿，换手 {raw.get('turnover_rate')}%，量比 {raw.get('volume_ratio')}。")
    if f:
        reasons.append(f"基金五因子：动量 {f.get('momentum')}、趋势 {f.get('trend')}、量价 {f.get('volume')}、盘口主动买卖 {f.get('flow')}、波动适配 {f.get('volatility')}（不含 PE/PB 与个股新闻）。")
    if t:
        reasons.append(f"技术确认 {t.get('technical_score')}：{t.get('ma_alignment')}，RSI {t.get('rsi14')}（{t.get('rsi_state')}），MACD柱 {t.get('macd_hist')}，ATR {t.get('atr_pct')}%，距20日线 {t.get('extension_ma20_pct')}%。")
    chip = deep_data.get("chip") or {}
    if chip.get("available"):
        heat = chip.get("heatmap") or {}
        reasons.append(f"20日成交额加权平均成本 ¥{chip.get('chip_avg_cost'):.3f}，现价偏离 {float(chip.get('main_cost_premium_pct') or 0):+.2f}%；筹码获利盘 {chip.get('profit_ratio_pct')}%。" + (f" 分钟热力POC ¥{heat.get('poc_price'):.3f}，70%价值区 ¥{heat.get('value_area_low'):.3f}–¥{heat.get('value_area_high'):.3f}。" if heat.get("available") else ""))
    reasons.append("场内基金不计入A股止损计划与自动选股；实盘交易需券商QMT/官方通道，注意折溢价、T+0/T+1差异与流动性。")
    return reasons


def enrich_fund_items(items: list[dict[str, Any]], histories: dict[str, pd.DataFrame]) -> list[dict[str, Any]]:
    """Attach technical, order-book, cost/chip and minute heat evidence to fund shortlist."""

    if not items:
        return []
    symbols = [x["symbol"] for x in items]
    quotes = deep.fetch_batch_quotes(symbols)
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(deep.get_minute_data, symbols))
    out = []
    for item in items:
        sym = item["symbol"]
        h = histories.get(sym)
        tech = factors.compute_technicals(h) if h is not None and not h.empty else None
        if not tech:
            continue
        q = quotes.get(sym, {})
        raw = item.get("raw") or {}
        price = float(item["price"])
        flow_score, flow_raw = _fund_flow_score(q)
        minute_rows, _ = deep.get_minute_data(sym)
        chip = deep.compute_chip_and_cost(h, [], price) if h is not None else {"available": False}
        if chip.get("available"):
            chip["heatmap"] = deep.compute_heatmap(minute_rows, price)
            chip["main_cost_estimate"] = chip["chip_avg_cost"]
            chip["main_cost_premium_pct"] = round((price / chip["chip_avg_cost"] - 1.0) * 100.0, 2) if chip.get("chip_avg_cost") else None
            chip["main_cost_method"] = "20日成交额加权VWAP（基金无个股主力四档）"
        final = item["quant_score"] * FUND_FINAL_WEIGHTS["quant"] + tech["technical_score"] * FUND_FINAL_WEIGHTS["technical"] + flow_score * FUND_FINAL_WEIGHTS["order_flow"] + float(chip.get("chip_score") or 50.0) * FUND_FINAL_WEIGHTS["chip"]
        enriched = {
            **item,
            "board": item.get("fund_type") or item.get("board"), "quant_score": item["quant_score"], "technical_score": tech["technical_score"],
            "order_flow_score": flow_score, "chip_score": chip.get("chip_score", 50.0), "smart_money_score": 50.0, "news_score": None,
            "final_score": round(final, 1), "grade": "S" if final >= 85 else ("A" if final >= 80 else ("B" if final >= 70 else "C")),
            "signal_grade": "S" if final >= 85 else ("A" if final >= 80 else ("B" if final >= 70 else "C")),
            "technicals": tech, "execution_ok": True, "block_reasons": [], "strategy_status": "fund_watch",
            "deep": {
                "score_weights": FUND_FINAL_WEIGHTS,
                "order_flow": {**flow_raw, "score": flow_score, "available": True, "fund_flow_model": "active_buy_ratio*0.65 + order_book_imbalance*0.35; no stock main-force tiers"},
                "chip": chip,
                "news": None,
                "data_quality": {
                    "fund_model": True, "quote_orderbook": bool(q), "minute_heatmap": bool((chip.get("heatmap") or {}).get("available")),
                    "flow_source": "腾讯场内基金外盘/内盘主动买卖 + 五档盘口；基金无个股主力四档", "minute_source": "腾讯近5个交易日分钟行情", "news_source": "不适用：场内基金不计入个股公告/研报情绪因子",
                    "chip_note": "基金无个股主力四档，成本为20日成交额加权VWAP与换手筹码近似；不含PE/PB/新闻，不与A股综合分直接混排。",
                },
            },
        }
        enriched["strategy_reasons"] = _fund_reasons(enriched)
        out.append(enriched)
    out.sort(key=lambda x: (-(x["final_score"] or 0), x["symbol"]))
    for i, it in enumerate(out, start=1):
        it["final_rank"] = i
    return out

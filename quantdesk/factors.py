"""Cross-sectional multi-factor scoring and daily K-line technicals."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .config import FACTOR_LABELS, FACTOR_WEIGHTS

NUMERIC_COLUMNS = [
    "zxj", "zd", "zdf", "hsl", "lb", "zdf_d5", "zdf_d10", "zdf_d20", "zdf_d60",
    "zdf_w52", "zdf_y", "zf", "zljlr", "zllr", "zllc", "zllr_d5", "zllc_d5",
    "turnover", "volume", "pe_ttm", "pn", "zsz", "ltsz", "speed",
]


def _round(value: Any, digits: int = 2) -> float | None:
    try:
        number = float(value)
        return round(number, digits) if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _pct(series: pd.Series) -> pd.Series:
    return series.rank(pct=True, method="average") * 100.0


def _interp(series: pd.Series, points: list[float], values: list[float]) -> pd.Series:
    return pd.Series(np.interp(series.fillna(0).astype(float), points, values), index=series.index)


def prepare_market(raw: pd.DataFrame) -> pd.DataFrame:
    """Normalize Tencent's full A-share snapshot and define the eligible pool."""

    df = raw.copy()
    for col in NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan
    df["name"] = df["name"].astype(str).str.replace(" ", "", regex=False)
    df["code"] = df["code"].astype(str).str.lower()
    df = df[df["stock_type"].astype(str).str.startswith("GP-A")].copy()
    df = df.drop_duplicates("code")
    df["is_st"] = df["name"].str.contains("ST|退", case=False, regex=True)
    df["is_new"] = df["name"].str.match(r"^[NC]")
    df["is_active"] = (df["state"].fillna("").astype(str) != "S") & (df["volume"] > 0) & (df["zxj"] > 0)

    def board_of(code: str) -> str:
        if code.startswith("bj"):
            return "北交所"
        if code.startswith("sh688"):
            return "科创板"
        if code.startswith(("sz300", "sz301")):
            return "创业板"
        return "主板"

    df["board"] = df["code"].map(board_of)
    df["limit_pct"] = np.select(
        [df["board"].eq("北交所"), df["board"].isin(["科创板", "创业板"])],
        [30.0, 20.0],
        default=10.0,
    )
    df["limit_up"] = df["zdf"] >= df["limit_pct"] - 0.2
    df["limit_down"] = df["zdf"] <= -(df["limit_pct"] - 0.2)
    df["turnover_yi"] = df["turnover"] / 10_000.0
    df["main_net_wan"] = df["zljlr"]
    df["main_net_rate_pct"] = np.where(df["turnover"] > 0, df["zljlr"] / df["turnover"] * 100.0, np.nan)
    df["main_net_5d_wan"] = df["zllr_d5"] - df["zllc_d5"]
    df["main_net_5d_rate_pct"] = np.where(
        df["turnover"] > 0, df["main_net_5d_wan"] / (df["turnover"] * 5.0) * 100.0, np.nan
    )
    df["total_cap_yi"] = df["zsz"]
    df["float_cap_yi"] = df["ltsz"]
    df["pb"] = df["pn"]

    reasons = pd.Series("多因子候选", index=df.index, dtype="object")
    # Assign a single most-important exclusion reason for the universe table.
    reasons.loc[~df["is_active"]] = "停牌/无成交"
    reasons.loc[df["is_st"]] = "ST/退市风险"
    reasons.loc[df["is_new"]] = "新股上市初期"
    active = df["is_active"] & ~df["is_st"] & ~df["is_new"]
    reasons.loc[active & (df["zxj"] < 3.0)] = "低价股回避（<¥3）"
    reasons.loc[active & (df["zsz"] < 30.0)] = "总市值不足30亿"
    reasons.loc[active & (df["turnover_yi"] < 2.0)] = "成交额不足2亿"
    reasons.loc[active & (df["turnover_yi"] >= 2.0) & df["limit_up"]] = "涨停/接近涨停，不追"
    reasons.loc[active & (df["turnover_yi"] >= 2.0) & df["limit_down"]] = "跌停/接近跌停，不接"
    reasons.loc[active & ((df["zdf_d5"].isna()) | (df["zdf_d20"].isna()))] = "历史涨幅数据不足"
    df["status_reason"] = reasons
    df["eligible"] = reasons.eq("多因子候选")
    return df


def score_market(df: pd.DataFrame) -> pd.DataFrame:
    """Compute six cross-sectional factors and composite score on eligible names."""

    out = df.copy()
    mask = out["eligible"]
    e = out.loc[mask].copy()
    if e.empty:
        for col in [*FACTOR_WEIGHTS, "quant_score"]:
            out[col] = np.nan
        return out

    market_median = float(e["zdf"].median())
    relative_day = e["zdf"] - market_median

    # 1) Short-horizon momentum (25): today's relative move + 5d + 10d returns.
    momentum = 0.30 * _pct(relative_day) + 0.40 * _pct(e["zdf_d5"]) + 0.30 * _pct(e["zdf_d10"])

    # 2) Medium trend (20): 20d / 60d / 52w / YTD.
    trend = (
        0.35 * _pct(e["zdf_d20"])
        + 0.30 * _pct(e["zdf_d60"])
        + 0.20 * _pct(e["zdf_w52"])
        + 0.15 * _pct(e["zdf_y"])
    )

    # 3) Volume/liquidity (15).
    lb_u = _interp(e["lb"], [0, 0.6, 1.0, 1.3, 2.5, 4.0, 6.0, 10.0], [0, 15, 45, 80, 100, 92, 65, 30])
    hsl_u = _interp(e["hsl"], [0, 0.5, 1.5, 3, 6, 12, 18, 25, 40], [0, 10, 35, 70, 100, 95, 75, 45, 10])
    confirm = np.select(
        [(e["zdf"] > 0) & (e["lb"] > 1.1), (e["zdf"] > 0) & (e["lb"] >= 0.8), e["zdf"] > 0],
        [100.0, 68.0, 42.0],
        default=15.0,
    )
    volume = 0.35 * lb_u + 0.30 * hsl_u + 0.20 * _pct(np.log1p(e["turnover"])) + 0.15 * pd.Series(confirm, index=e.index)

    # 4) Main-force flow (20): today + 5-day net-inflow rate.
    flow_today_rank = _pct(e["main_net_rate_pct"]).fillna(50.0)
    fifth = e["main_net_5d_rate_pct"].copy()
    # Missing 5-day flow gets neutral rank rather than a fake zero-flow signal.
    fifth_valid = fifth.notna() & ((e["zllr_d5"].fillna(0).abs() + e["zllc_d5"].fillna(0).abs()) > 0)
    flow5_rank = fifth.where(fifth_valid).rank(pct=True, method="average") * 100.0
    flow = 0.60 * flow_today_rank + 0.40 * flow5_rank.fillna(50.0)

    # 5) Volatility fit (10): prefer daily amplitude around 3–8%, punish extremes.
    volatility = _interp(e["zf"], [0, 1.5, 3.0, 4.5, 6.0, 8.0, 11.0, 15.0, 25.0], [0, 15, 60, 100, 95, 80, 52, 22, 0])

    # 6) Valuation + small/mid-cap elasticity proxy (10).
    pe = e["pe_ttm"]
    pe_u = pd.Series(
        np.where(
            pe <= 0,
            8.0,
            np.interp(pe.fillna(500).clip(0, 500), [0, 10, 20, 35, 60, 100, 200, 500], [45, 100, 98, 82, 58, 32, 12, 0]),
        ),
        index=e.index,
    )
    pb = e["pb"]
    pb_u = pd.Series(
        np.where(
            pb <= 0,
            10.0,
            np.interp(pb.fillna(50).clip(0, 50), [0, 1, 2, 4, 8, 15, 30, 50], [50, 100, 95, 76, 48, 22, 5, 0]),
        ),
        index=e.index,
    )
    cap_u = _interp(e["total_cap_yi"], [30, 80, 200, 500, 1000, 3000, 8000, 20000], [70, 100, 100, 90, 76, 55, 35, 25])
    valuation = 0.45 * pe_u + 0.25 * pb_u + 0.30 * cap_u

    factors = {
        "momentum": momentum,
        "trend": trend,
        "volume": volume,
        "flow": flow,
        "volatility": volatility,
        "valuation": valuation,
    }
    composite = sum(FACTOR_WEIGHTS[name] * factors[name] for name in FACTOR_WEIGHTS) / 100.0

    for name, values in factors.items():
        out.loc[mask, name] = values.clip(0, 100).round(1)
    out.loc[mask, "quant_score"] = composite.clip(0, 100).round(1)
    # Ranks only among names that pass basic tradability filters.
    out["quant_rank"] = pd.Series(pd.NA, index=out.index, dtype="Int64")
    out.loc[mask, "quant_rank"] = composite.rank(ascending=False, method="min").astype("Int64")
    for col in [*FACTOR_WEIGHTS, "quant_score"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def breadth_from_market(df: pd.DataFrame) -> dict[str, Any]:
    """Calculate market-wide breadth, temperature and the risk multiplier."""

    active = df[df["is_active"] & ~df["is_st"]].copy()
    n = len(active)
    adv = int((active["zdf"] > 0).sum())
    flat = int((active["zdf"] == 0).sum())
    dec = int((active["zdf"] < 0).sum())
    up_limit = int(active["limit_up"].sum())
    down_limit = int(active["limit_down"].sum())
    adv_ratio = adv / n if n else 0.0
    median = float(active["zdf"].median()) if n else 0.0
    mean = float(active["zdf"].mean()) if n else 0.0
    total_turnover_yi = float(active["turnover_yi"].sum()) if n else 0.0
    # 0–100 temperature: breadth 45%, median move 30%, limit-up/down balance 15%, intraday tape 10%.
    median_score = float(np.clip((median + 4.0) / 8.0, 0.0, 1.0))
    limit_score = up_limit / (up_limit + down_limit) if (up_limit + down_limit) else 0.5
    up_mean = float(active["zdf"].mean()) if n else 0.0
    tape_score = float(np.clip((up_mean + 4.0) / 8.0, 0.0, 1.0))
    temperature = round(100.0 * (0.45 * adv_ratio + 0.30 * median_score + 0.15 * limit_score + 0.10 * tape_score), 1)
    if temperature >= 70:
        regime, label = "risk_on", "情绪进攻"
        multiplier = 1.0
        advice = "赚钱效应扩散，可按自身风险预算参与；追高与集中仓位不是一律禁止，但应结合位置、筹码与止损控制节奏。"
    elif temperature >= 50:
        regime, label = "neutral", "震荡均衡"
        multiplier = 0.75
        advice = "结构性行情，控制总仓位，只做评分靠前且量价确认的标的。"
    elif temperature >= 30:
        regime, label = "cautious", "偏弱谨慎"
        multiplier = 0.55
        advice = "赚钱效应偏弱，降低单笔风险预算，聚焦最强相对强度，不抄弱势股。"
    else:
        regime, label = "risk_off", "冰点防守"
        multiplier = 0.40
        advice = "普跌/冰点：以防守为主，小仓试错或等待情绪修复；避免摊低成本，优先保住本金。"
    return {
        "advancing": adv,
        "declining": dec,
        "flat": flat,
        "advance_ratio": round(adv_ratio * 100.0, 1),
        "median_change_pct": _round(median, 2),
        "mean_change_pct": _round(mean, 2),
        "limit_up": up_limit,
        "limit_down": down_limit,
        "total_turnover_yi": round(total_turnover_yi, 1),
        "temperature": temperature,
        "regime": regime,
        "regime_label": label,
        "risk_multiplier": multiplier,
        "advice": advice,
    }


def compute_technicals(history: pd.DataFrame) -> dict[str, Any] | None:
    """Compute swing-trading indicators from a qfq daily OHLCV series."""

    needed = {"date", "open", "close", "high", "low", "volume"}
    if history is None or history.empty or not needed.issubset(history.columns):
        return None
    h = history.copy().sort_values("date").reset_index(drop=True)
    for c in ["open", "close", "high", "low", "volume"]:
        h[c] = pd.to_numeric(h[c], errors="coerce")
    h = h.dropna(subset=["close", "high", "low", "volume"]).reset_index(drop=True)
    if len(h) < 65:
        return None
    close, high, low, vol = h["close"], h["high"], h["low"], h["volume"]
    h["ma5"] = close.rolling(5).mean()
    h["ma10"] = close.rolling(10).mean()
    h["ma20"] = close.rolling(20).mean()
    h["ma60"] = close.rolling(60).mean()
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    h["dif"] = ema12 - ema26
    h["dea"] = h["dif"].ewm(span=9, adjust=False).mean()
    h["macd_hist"] = 2.0 * (h["dif"] - h["dea"])
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    h["rsi14"] = (100.0 - 100.0 / (1.0 + rs)).fillna(100.0)
    prev_close = close.shift(1)
    tr = pd.concat([(high - low).abs(), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    h["atr14"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    h["vol_ma5"] = vol.rolling(5).mean()
    h["vol_ma20"] = vol.rolling(20).mean()
    last = h.iloc[-1]
    price = float(last["close"])
    ma5, ma10, ma20, ma60 = (float(last[k]) for k in ["ma5", "ma10", "ma20", "ma60"])
    dif, dea, hist = (float(last[k]) for k in ["dif", "dea", "macd_hist"])
    rsi = float(last["rsi14"])
    atr = float(last["atr14"])
    atr_pct = atr / price * 100.0 if price else 0.0
    high20 = float(high.tail(20).max())
    low20 = float(low.tail(20).min())
    dist_high = (price / high20 - 1.0) * 100.0 if high20 else 0.0
    extension = (price / ma20 - 1.0) * 100.0 if ma20 else 0.0
    vol_ratio_5_20 = float(last["vol_ma5"] / last["vol_ma20"]) if last["vol_ma20"] else 1.0
    ma20_prev5 = float(h["ma20"].iloc[-6]) if len(h) >= 6 else ma20
    ma20_slope = (ma20 / ma20_prev5 - 1.0) * 100.0 if ma20_prev5 else 0.0

    # Technical confirmation is 0–100 and used only on the advanced shortlist.
    trend_pts = 5.0 * sum([price > ma5, ma5 > ma10, ma10 > ma20, ma20 > ma60, ma20 > ma20_prev5])
    macd_pts = (8.0 if dif > dea else 0.0) + (6.0 if hist > 0 else 0.0) + (3.0 if hist > float(h["macd_hist"].iloc[-2]) else 0.0) + (3.0 if dif > 0 else 0.0)
    rsi_pts = 0.2 * float(np.interp(rsi, [0, 20, 30, 40, 50, 60, 70, 80, 90, 100], [0, 0, 20, 50, 85, 100, 100, 68, 25, 0]))
    vol_pts = float(np.clip((vol_ratio_5_20 - 0.55) / 0.75, 0.0, 1.0) * 15.0)
    high_pts = float(np.interp(dist_high, [-20, -12, -6, -3, -1, 0], [0, 25, 55, 80, 95, 100]))
    ext_pts = float(np.interp(extension, [-8, 0, 5, 10, 15, 22, 35, 50], [0, 95, 100, 82, 58, 25, 5, 0]))
    breakout_pts = 0.1 * (0.55 * high_pts + 0.45 * ext_pts)
    atr_pts = 0.1 * float(np.interp(atr_pct, [0.8, 1.5, 2.5, 4.0, 6.0, 8.0, 10.0, 15.0], [0, 45, 82, 100, 92, 68, 38, 0]))
    technical_score = round(float(trend_pts + macd_pts + rsi_pts + vol_pts + breakout_pts + atr_pts), 1)
    return {
        "technical_score": technical_score,
        "ma5": round(ma5, 3), "ma10": round(ma10, 3), "ma20": round(ma20, 3), "ma60": round(ma60, 3),
        "ma20_slope_5d_pct": round(ma20_slope, 2),
        "rsi14": round(rsi, 1),
        "macd_dif": round(dif, 3), "macd_dea": round(dea, 3), "macd_hist": round(hist, 3),
        "macd_hist_rising": bool(hist > float(h["macd_hist"].iloc[-2])),
        "atr14": round(atr, 3), "atr_pct": round(atr_pct, 2),
        "vol_ma5": round(float(last["vol_ma5"]), 2), "vol_ma20": round(float(last["vol_ma20"]), 2),
        "vol_ratio_5_20": round(vol_ratio_5_20, 2),
        "high20": round(high20, 3), "low20": round(low20, 3),
        "distance_from_high20_pct": round(dist_high, 2),
        "extension_ma20_pct": round(extension, 2),
        "history_rows": int(len(h)),
        "last_date": str(last["date"]),
        "ma_alignment": "多头排列" if (price > ma5 > ma10 > ma20 > ma60) else ("短线走强" if (price > ma20 and ma20 > ma60) else "趋势待确认"),
        "rsi_state": "超买" if rsi >= 80 else ("强势区" if rsi >= 50 else ("中性区" if rsi >= 40 else "弱势区")),
    }


def extract_history(rows: list[list[Any]]) -> pd.DataFrame:
    """Turn Tencent's [date,open,close,high,low,volume] arrays into a frame."""

    parsed: list[dict[str, Any]] = []
    def extra(idx: int) -> float | None:
        try:
            value = row[idx]
            if value in ("", None, {}):
                return None
            return float(value)
        except (IndexError, TypeError, ValueError):
            return None

    for row in rows or []:
        if len(row) < 6:
            continue
        try:
            parsed.append(
                {
                    "date": str(row[0]),
                    "open": float(row[1]),
                    "close": float(row[2]),
                    "high": float(row[3]),
                    "low": float(row[4]),
                    "volume": float(row[5]),
                    # Tencent's newfqkline proxy also carries turnover rate (%)
                    # and amount (万元) after a metadata placeholder object.
                    "turnover_rate": extra(7),
                    "amount_wan": extra(8),
                }
            )
        except (TypeError, ValueError):
            continue
    return pd.DataFrame(parsed)

"""Technical indicators and proxy features for the strategy lab.

All indicators are computed from daily OHLCV (Tencent, forward-adjusted) so that
they can be evaluated on every historical bar without look-ahead.  A few
同花顺-style conditions (获利盘, 大单净流入) are approximations:

* 获利盘比例: a rolling turnover + triangular volume-at-price chip model
  (same idea as ``deep.compute_chip_and_cost`` but tracked bar by bar).
  It is a model estimate, NOT 同花顺's proprietary chip distribution.
* 主力/大单净流入: Sina four-tier money-flow history (only ~120 recent sessions
  available), joined by trade date; unavailable dates are NaN and conditions
  requiring flow evaluate to False rather than being guessed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _rsi(close: pd.Series, n: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1.0 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1.0 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100.0 - 100.0 / (1.0 + rs)).fillna(100.0)


def chip_profit_series(h: pd.DataFrame, bins: int = 32) -> pd.DataFrame:
    """Walk the turnover/triangular chip model forward and return daily profit ratio.

    Returns columns ``profit_ratio`` (0–100), ``chip_avg_cost`` and ``chip_concentration``.
    Uses the same assumptions as the deep chip model: turnover clipped 0.3%–35%,
    triangular placement around daily VWAP within [low, high]; missing turnover → 2%.
    """

    out = pd.DataFrame(index=h.index)
    close = pd.to_numeric(h["close"], errors="coerce").to_numpy(float)
    high = pd.to_numeric(h["high"], errors="coerce").to_numpy(float)
    low = pd.to_numeric(h["low"], errors="coerce").to_numpy(float)
    open_ = pd.to_numeric(h["open"], errors="coerce").to_numpy(float)
    amount = pd.to_numeric(h.get("amount_wan", pd.Series(np.nan, index=h.index)), errors="coerce").to_numpy(float)
    tr_col = pd.to_numeric(h.get("turnover_rate", pd.Series(np.nan, index=h.index)), errors="coerce").to_numpy(float)
    n = len(h)
    if n == 0:
        return out
    pmin, pmax = float(np.nanmin(low)), float(np.nanmax(high))
    if not np.isfinite(pmin) or not np.isfinite(pmax) or pmax <= pmin:
        pmax = pmin * 1.01 + 0.01
    edges = np.linspace(pmin - 0.002 * pmin, pmax + 0.002 * pmin, bins + 1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    chips = np.zeros(bins, dtype=float)
    # initialise at first bar's VWAP
    vwap = (open_ + high + low + close) / 4.0
    amt = np.where(np.isfinite(amount) & (amount > 0), amount, 0.0)
    for i in range(n):
        if amt[i] > 0:
            vwap[i] = (open_[i] + high[i] + low[i] + close[i]) / 4.0
    chips[int(np.argmin(np.abs(centers - vwap[0])))] = 1.0
    profit = np.full(n, np.nan)
    chip_avg = np.full(n, np.nan)
    conc = np.full(n, np.nan)
    for i in range(n):
        tr = tr_col[i]
        if not np.isfinite(tr) or tr <= 0:
            tr = 2.0
        tr = float(np.clip(float(tr) / 100.0, 0.003, 0.35))
        chips *= 1.0 - tr
        mask = (centers >= low[i] - 1e-9) & (centers <= high[i] + 1e-9)
        if not np.any(mask):
            mask[int(np.argmin(np.abs(centers - vwap[i])))] = True
        mode = float(np.clip(vwap[i], low[i], high[i]))
        half = max((high[i] - low[i]) / 2.0, 0.005)
        w = np.clip(1.0 - np.abs(centers[mask] - mode) / (half * 1.15), 0.04, None)
        w = w / w.sum()
        chips[mask] += tr * w
        total = max(float(chips.sum()), 1e-12)
        below = np.where(centers <= close[i])[0]
        profit[i] = float(np.sum(chips[: below[-1] + 1]) / total * 100.0) if len(below) else 0.0
        chip_avg[i] = float(np.sum(centers * chips) / total)
        cdf = np.cumsum(chips) / total
        q05 = centers[min(bins - 1, int(np.searchsorted(cdf, 0.05)))]
        q50 = centers[min(bins - 1, int(np.searchsorted(cdf, 0.50)))]
        q95 = centers[min(bins - 1, int(np.searchsorted(cdf, 0.95)))]
        conc[i] = (q95 - q05) / q50 * 100.0 if q50 > 0 else 0.0
    out["profit_ratio"] = profit
    out["chip_avg_cost"] = chip_avg
    out["chip_concentration"] = conc
    return out


def compute_features(df: pd.DataFrame, flow: pd.DataFrame | None = None, *, with_chip: bool = True) -> pd.DataFrame:
    """Return a copy of OHLCV with all technical features and boolean rule signals."""

    h = df.copy().sort_values("date").reset_index(drop=True)
    for c in ["open", "close", "high", "low", "volume", "turnover_rate", "amount_wan"]:
        if c not in h.columns:
            h[c] = np.nan
        h[c] = pd.to_numeric(h[c], errors="coerce")
    h = h.dropna(subset=["open", "high", "low", "close", "volume"]).reset_index(drop=True)
    close, high, low, vol = h["close"], h["high"], h["low"], h["volume"]
    prev_close = close.shift(1)
    h["ret1"] = (close / prev_close - 1.0) * 100.0
    h["ret3"] = (close / close.shift(3) - 1.0) * 100.0
    h["ret5"] = (close / close.shift(5) - 1.0) * 100.0
    h["ret20"] = (close / close.shift(20) - 1.0) * 100.0
    for n in (5, 10, 20, 60):
        h[f"ma{n}"] = close.rolling(n).mean()
    h["ma20_slope"] = h["ma20"] - h["ma20"].shift(5)
    h["ma20_up"] = h["ma20_slope"] > 0
    h["ma60_up"] = h["ma60"] > h["ma60"].shift(5)
    h["vol_ma5"] = vol.rolling(5).mean()
    h["vol_ma20"] = vol.rolling(20).mean()
    h["vol_ratio5"] = vol / h["vol_ma5"].shift(1)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    h["dif"] = ema12 - ema26
    h["dea"] = h["dif"].ewm(span=9, adjust=False).mean()
    h["macd_hist"] = 2.0 * (h["dif"] - h["dea"])
    h["macd_golden"] = (h["dif"] > h["dea"]) & (h["dif"].shift(1) <= h["dea"].shift(1))
    h["macd_dead"] = (h["dif"] < h["dea"]) & (h["dif"].shift(1) >= h["dea"].shift(1))
    h["rsi6"] = _rsi(close, 6)
    h["rsi12"] = _rsi(close, 12)
    h["rsi14"] = _rsi(close, 14)
    h["rsi6_up"] = h["rsi6"] > h["rsi6"].shift(1)
    h["rsi_golden"] = (h["rsi6"] > h["rsi12"]) & (h["rsi6"].shift(1) <= h["rsi12"].shift(1))
    h["rsi_about_golden"] = (h["rsi6"] < h["rsi12"]) & h["rsi6_up"] & ((h["rsi12"] - h["rsi6"]) <= 3.0)
    low9, high9 = low.rolling(9).min(), high.rolling(9).max()
    denom = (high9 - low9).replace(0, np.nan)
    rsv = ((close - low9) / denom * 100.0).fillna(50.0)
    h["kdj_k"] = rsv.ewm(alpha=1.0 / 3.0, adjust=False).mean()
    h["kdj_d"] = h["kdj_k"].ewm(alpha=1.0 / 3.0, adjust=False).mean()
    h["kdj_j"] = 3.0 * h["kdj_k"] - 2.0 * h["kdj_d"]
    h["kdj_overbought"] = h["kdj_k"] > 80.0
    h["kdj_oversold"] = h["kdj_k"] < 20.0
    # VR(24): up-day volume + 0.5*flat volume over down-day volume + 0.5*flat volume.
    up = vol.where(close > prev_close, 0.0)
    down = vol.where(close < prev_close, 0.0)
    flat = vol.where(close == prev_close, 0.0)
    vr_num = (up + 0.5 * flat).rolling(24).sum()
    vr_den = (down + 0.5 * flat).rolling(24).sum()
    h["vr24"] = (vr_num / vr_den.replace(0, np.nan) * 100.0).replace([np.inf, -np.inf], np.nan)
    h["vr_cross_60"] = (h["vr24"] > 60.0) & (h["vr24"].shift(1) <= 60.0)
    h["roc12"] = (close / close.shift(12) - 1.0) * 100.0
    hhv14, llv14 = high.rolling(14).max(), low.rolling(14).min()
    h["wr14"] = 100.0 * (hhv14 - close) / (hhv14 - llv14).replace(0, np.nan)
    h["wr_overbought"] = h["wr14"] < 15.0
    tp = (high + low + close) / 3.0
    tp_ma = tp.rolling(14).mean()
    mad = (tp - tp_ma).abs().rolling(14).mean()
    h["cci14"] = (tp - tp_ma) / (0.015 * mad.replace(0, np.nan))
    h["cci_oversold_turn"] = (h["cci14"] < -150.0) & (h["cci14"] > h["cci14"].shift(1))
    # Crosses / classic patterns
    h["stand_ma5"] = (close > h["ma5"]) & (close.shift(1) <= h["ma5"].shift(1))
    h["stand_ma20"] = (close > h["ma20"]) & (close.shift(1) <= h["ma20"].shift(1))
    h["above_ma20"] = close > h["ma20"]
    h["above_ma60"] = close > h["ma60"]
    h["ma20_up"] = h["ma20"] > h["ma20"].shift(5)
    h["small_3d_drop"] = (h["ret3"] >= -5.0) & (h["ret3"] < 0.0)
    h["shrink_up"] = (close > prev_close) & (vol < vol.shift(1)) & (vol < h["vol_ma5"].shift(1))
    # MACD top divergence (proxy): new 20-day closing high while DIF is below its own prior 20-day peak.
    prior_high20 = high.rolling(20).max().shift(1)
    prior_dif_peak = h["dif"].rolling(20).max().shift(1)
    h["macd_top_div"] = (close >= prior_high20) & (h["dif"] > 0) & (h["dif"] < prior_dif_peak)
    h["new_high20"] = close >= high.rolling(20).max().shift(1)
    h["low_near_ma20"] = (low <= h["ma20"] * 1.02) & (close >= h["ma20"] * 0.99)
    h["up_day"] = close > prev_close
    h["down_day"] = close < prev_close
    h["limit_pct"] = np.where(h["date"].astype(str).str.len() > 0, 10.0, 10.0)
    # Chip model (slowest part; ~520 bars x 32 bins).
    if with_chip:
        chip = chip_profit_series(h)
        h = pd.concat([h, chip], axis=1)
        h["profit90"] = h["profit_ratio"] >= 90.0
        h["profit95"] = h["profit_ratio"] >= 95.0
        h["profit85"] = h["profit_ratio"] >= 85.0
        h["profit80"] = h["profit_ratio"] >= 80.0
        h["profit_high_turn"] = (h["profit_ratio"] >= 90.0) & (h["profit_ratio"] >= h["profit_ratio"].shift(1))
    else:
        for c in ["profit_ratio", "chip_avg_cost", "chip_concentration", "profit90", "profit95", "profit85", "profit80", "profit_high_turn"]:
            h[c] = np.nan
    # Optional daily money flow, strictly point-in-time by trade date.
    if flow is not None and not flow.empty and "trade_date" in flow.columns:
        f = flow.copy()
        f["date"] = f["trade_date"].astype(str).str[:10]
        keep = [c for c in ["date", "main_net", "super_large_net", "large_net", "main_net_pct"] if c in f.columns]
        f = f[keep].drop_duplicates("date")
        h = h.merge(f, on="date", how="left")
    else:
        h["main_net"] = np.nan
        h["super_large_net"] = np.nan
        h["large_net"] = np.nan
        h["main_net_pct"] = np.nan
    h["down_with_inflow"] = (close < prev_close) & (h["main_net"] > 0)
    h["main_inflow_2d"] = (h["main_net"] > 0) & (h["main_net"].shift(1) > 0)
    h["large_inflow"] = (h["main_net"] > 0)
    # V3.8 research features (point-in-time, signal-day close): flow relative to turnover
    # amount and price relative to the chip average cost. These power the short-term
    # research-candidate strategies (v38_flow_mom_*) and are NaN when data is unavailable.
    amt = pd.to_numeric(h["amount_wan"], errors="coerce") if "amount_wan" in h.columns else pd.Series(np.nan, index=h.index)
    h["main_net_rate"] = np.where(amt > 0, h["main_net"] / amt * 100.0, np.nan)
    h["main_net_5d"] = h["main_net"].rolling(5, min_periods=5).sum()
    amt5 = amt.rolling(5, min_periods=5).sum()
    h["main_net_5d_rate"] = np.where(amt5 > 0, h["main_net_5d"] / amt5 * 100.0, np.nan)
    # 成交额（亿元），用于首板/打板与涨停观察类研究策略的排序与流动性过滤；
    # 与 build/v38_quant_prepare.py 的研究口径一致。
    h["amount_yi"] = amt / 10000.0
    if "chip_avg_cost" in h.columns:
        h["cost_dev_pct"] = np.where(pd.to_numeric(h["chip_avg_cost"], errors="coerce") > 0, (close / pd.to_numeric(h["chip_avg_cost"], errors="coerce") - 1.0) * 100.0, np.nan)
    else:
        h["cost_dev_pct"] = np.nan
    return h

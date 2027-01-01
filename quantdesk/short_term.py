"""Short-term (1–3 day) high-risk watchlists + limit-up review (V3.8).

This module is deliberately separate from the swing multi-factor model:
- ``momentum``: non-limit-up A-shares with strong same-day / 5-day main-force inflow, active
  volume and strong-but-not-overheated price action. It is a research watchlist, not a promise
  of returns; the UI must show the risk flags and disclaimer from ``meta``.
- ``limit_up``: today's limit-up pool (Eastmoney via AKShare) enriched with board count, seal
  size, broken-board count and risk flags. It is a review/observation list — our own study of
  the recent 13 trading days showed that buying first boards at the next open and selling at
  the close had a 43.3% win rate and -0.69% average return (before costs), so it is NOT an
  automatic buy list.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .factors import compute_technicals
from .market import market_status, now_cn

SHORT_MODEL_NAME = "短线资金动量 v1（1–3日，高风险）"
SHORT_DISCLAIMER = (
    "短线强势/涨停观察为高风险研究，不构成买入建议，不保证胜率或收益。"
    "首板/连板次日失败可能单日大跌；若参考，务必小仓、预设止损并独立判断。"
)
FIRST_BOARD_STUDY: dict[str, Any] = {
    "sample": "2026-12-08~2026-12-25（13个交易日，706条涨停记录；首板可开盘买入538条）",
    "note": (
        "仅观察/复盘，不构成买入推荐。近13个交易日首板次日开盘买入→收盘：胜率43.3%、均值-0.69%、"
        "中位-0.75%、大面(≤-5%)18.8%、盘中触及-5%约34.6%；按日聚类均值-0.25%（t=-0.45，95%CI -1.27%~+0.78%，不显著）；"
        "封板≥1亿/0炸板子样本同样为负。另在116只流动性股2年样本（2025-03~2026-12，823次首板）中次日开盘→收盘为正"
        "（+0.71%/胜率54.3%），与13日小票样本方向相反（幸存者偏差+强势区间），结论对样本高度敏感。历史样本≠未来收益。"
    ),
    "all_limit_up": {"n": 646, "win_rate_pct": 44.7, "avg_oc_pct": -0.56, "median_oc_pct": -0.60, "big_loss_pct": 19.2, "big_loss_rate_pct": 19.2, "again_limit_rate_pct": 13.9},
    "first_board": {"n": 538, "win_rate_pct": 43.3, "avg_oc_pct": -0.69, "median_oc_pct": -0.75, "big_loss_pct": 18.8, "big_loss_rate_pct": 18.8, "again_limit_rate_pct": 12.6, "daily_equal_mean_pct": -0.247, "daily_t": -0.45, "boot_ci95": [-1.265, 0.782]},
    "second_board": {"n": 79, "win_rate_pct": 49.4, "avg_oc_pct": 0.09, "median_oc_pct": 0.0, "big_loss_pct": 22.8, "big_loss_rate_pct": 22.8, "again_limit_rate_pct": 19.0, "daily_equal_mean_pct": 0.415, "daily_t": 0.49},
    "high_board": {"n": 29, "win_rate_pct": 58.6, "avg_oc_pct": 0.03, "median_oc_pct": 0.31, "big_loss_pct": 17.2, "big_loss_rate_pct": 17.2, "again_limit_rate_pct": 24.1},
    "third_plus": {"n": 29, "win_rate_pct": 58.6, "avg_oc_pct": 0.03, "big_loss_rate_pct": 17.2, "again_limit_rate_pct": 24.1},
    "filters": {
        "seal_ge_1e8_first_board": {"n": 73, "win_rate_pct": 31.5, "avg_oc_pct": -2.26},
        "zero_broken_first_board": {"n": 259, "win_rate_pct": 42.1, "avg_oc_pct": -1.08},
        "open_gap_le_5_first_board": {"n": 469, "win_rate_pct": 42.0, "avg_oc_pct": -0.56},
    },
    # Cross-check on the 116-liquid-stock strategy universe (2025-03-03~2026-12-24, 823 buyable
    # first-board events): positive open-to-close, the opposite direction of the 13-day small-cap
    # sample. Survivorship + 2025-2026 bull window; must be shown together with the negative study.
    "liquid116": {
        "sample": "2025-03-03~2026-12-24，116只流动性池，首板次日开盘可买823条",
        "first_board": {"n": 823, "win_rate_pct": 54.3, "avg_oc_pct": 0.71, "avg_2d_pct": 1.20},
        "by_year": {"2025": {"win_rate_pct": 48.9, "avg_oc_pct": 0.28}, "2026": {"win_rate_pct": 55.8, "avg_oc_pct": 1.06}},
        "note": "幸存者偏差+2025–2026强势区间；与13日小票样本方向相反，说明结论高度依赖股票池/区间，不能把任一方向当作规律。",
    },
    "alt_116_liquid_2y": {
        "sample": "2025-03-03~2026-12-24，116只流动性池，首板次日开盘可买823条",
        "first_board": {"n": 823, "win_rate_pct": 54.3, "avg_oc_pct": 0.71},
        "note": "幸存者偏差+2025–2026强势区间；与13日小票样本方向相反，说明结论高度依赖股票池/区间",
    },
    "disclaimer": "历史样本≠未来收益；首板/连板仅观察与复盘，不构成自动买入推荐；未含交易成本，实盘可能更差。",
}


def _f(v: Any) -> float | None:
    try:
        if v is None:
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _interp(v: float | None, points: list[float], values: list[float], default: float = 50.0) -> float:
    if v is None:
        return default
    return float(np.interp(v, points, values))


def _rank_pct(series: pd.Series) -> pd.Series:
    return series.rank(pct=True, method="average") * 100.0


def preselect_symbols(df: pd.DataFrame, limit: int = 50) -> list[str]:
    """Fast pre-ranking from the snapshot so the refresh can fetch a few histories for short-term scoring."""

    try:
        m = _base_universe(df)
    except Exception:  # noqa: BLE001
        return []
    if m.empty:
        return []
    pre = (
        0.32 * _rank_pct(m["main_net_rate_pct"].fillna(0))
        + 0.18 * _rank_pct(m["main_net_5d_rate_pct"].fillna(0))
        + 0.22 * _rank_pct(m["zdf_d5"].fillna(0).clip(-10, 30))
        + 0.13 * _rank_pct(m["lb"].fillna(1).clip(0, 8))
        + 0.15 * _rank_pct(m["zdf"].fillna(0).clip(-10, 10))
    )
    m = m.assign(_pre=pre).nlargest(limit, "_pre")
    return [str(x) for x in m["code"].tolist()]


def _base_universe(df: pd.DataFrame) -> pd.DataFrame:
    need = {"is_active", "is_st", "is_new", "zxj", "float_cap_yi", "turnover_yi", "limit_down", "limit_up", "main_net_rate_pct", "zdf_d5", "lb", "zdf", "main_net_5d_rate_pct", "code"}
    for col in need:
        if col not in df.columns:
            return pd.DataFrame()
    m = df[
        df["is_active"]
        & ~df["is_st"]
        & ~df["is_new"]
        & (pd.to_numeric(df["zxj"], errors="coerce") >= 2.0)
        & (pd.to_numeric(df["float_cap_yi"], errors="coerce") >= 20.0)
        & (pd.to_numeric(df["turnover_yi"], errors="coerce") >= 1.5)
        & ~df["limit_down"].fillna(False)
        & ~df["limit_up"].fillna(False)
    ].copy()
    if m.empty:
        return m
    # Basic sanity: today's main-force flow must be positive and price is not collapsing.
    m = m[(pd.to_numeric(m["main_net_rate_pct"], errors="coerce").fillna(-99) > 0.3)]
    m = m[(pd.to_numeric(m["main_net_wan"], errors="coerce").fillna(-1) > 0)] if "main_net_wan" in m.columns else m
    m = m[(pd.to_numeric(m["zdf"], errors="coerce").fillna(-99) > -3.0)]
    m = m[(pd.to_numeric(m["zdf_d5"], errors="coerce").fillna(0) < 32.0)]
    m = m[(pd.to_numeric(m["hsl"], errors="coerce").fillna(0) < 38.0)] if "hsl" in m.columns else m
    return m


def build_short_term(
    df: pd.DataFrame,
    histories: dict[str, pd.DataFrame],
    sentiment: dict[str, Any] | None = None,
    *,
    today: str | None = None,
) -> dict[str, Any]:
    """Build the ``short_term`` payload section (pure function; no network)."""

    now = now_cn()
    status = market_status(now)
    trade_date = today or now.strftime("%Y-%m-%d")
    sentiment = sentiment or {}

    # ---------------- limit-up / board review ----------------
    limit_up: list[dict[str, Any]] = []
    rows = sentiment.get("limit_up_rows") or []
    raw_by_code = {}
    if not df.empty and "code" in df.columns:
        for _, r in df.iterrows():
            c = str(r.get("code") or "")
            raw_by_code[c[-6:]] = r
    for r in rows:
        item = dict(r)
        code = str(item.get("code") or "").zfill(6)
        snap = raw_by_code.get(code)
        boards = int(item.get("boards") or 1)
        broken = int(item.get("broken") or 0)
        turn = _f(item.get("turnover_rate"))
        float_cap = _f(item.get("float_cap_yi"))
        seal = _f(item.get("seal_wan"))
        tag = "首板" if boards <= 1 else ("2板" if boards == 2 else "高标")
        risk: list[str] = []
        if boards >= 3:
            risk.append(f"{boards}板高标·高位波动极大")
        if broken > 0:
            risk.append(f"炸板{broken}次")
        if turn is not None and turn >= 20:
            risk.append(f"换手{turn:.0f}%偏高")
        if seal is not None and seal < 3000:
            risk.append("封单偏小")
        if float_cap is not None and float_cap < 30:
            risk.append("流通市值不足30亿·波动大")
        item.update({
            "symbol": item.get("symbol") or (("sh" if code.startswith("6") else "sz") + code),
            "code": code,
            "boards": boards,
            "broken": broken,
            "tag": tag,
            "risk_flags": risk,
        })
        if snap is not None:
            for k_src, k_dst in [("main_net_rate_pct", "main_net_rate_pct"), ("main_net_wan", "main_net_wan"), ("zdf_d5", "zdf_d5"), ("zdf_d20", "zdf_d20")]:
                v = _f(snap.get(k_src))
                if v is not None:
                    item[k_dst] = round(v, 2)
        limit_up.append(item)

    # ---------------- short-term fund/momentum watchlist ----------------
    momentum: list[dict[str, Any]] = []
    try:
        base = _base_universe(df)
    except Exception:  # noqa: BLE001
        base = pd.DataFrame()
    if not base.empty:
        base = base.copy()
        base["_hist_ok"] = base["code"].map(lambda s: s in histories and histories[s] is not None and len(histories[s]) >= 65)
        base = base[base["_hist_ok"]]
    if not base.empty:
        base["_r_flow"] = _rank_pct(pd.to_numeric(base["main_net_rate_pct"], errors="coerce").fillna(0))
        base["_r_flow5"] = _rank_pct(pd.to_numeric(base["main_net_5d_rate_pct"], errors="coerce").fillna(0))
        base["_chg"] = pd.to_numeric(base["zdf"], errors="coerce").fillna(0)
        base["_ret5"] = pd.to_numeric(base["zdf_d5"], errors="coerce").fillna(0)
        base["_ret20"] = pd.to_numeric(base["zdf_d20"], errors="coerce").fillna(0)
        base["_lb"] = pd.to_numeric(base["lb"], errors="coerce").fillna(1)
        base["_hsl"] = pd.to_numeric(base["hsl"], errors="coerce").fillna(0)
        techs: dict[str, dict[str, Any]] = {}
        for sym in base["code"].tolist():
            hist = histories.get(sym)
            techs[sym] = (compute_technicals(hist) if hist is not None and not hist.empty else None) or {}
        base["_ext"] = base["code"].map(lambda s: _f((techs.get(s) or {}).get("extension_ma20_pct")))
        base["_rsi"] = base["code"].map(lambda s: _f((techs.get(s) or {}).get("rsi14")))
        # Prefer a moderate positive move (not a blow-off top).
        base["_s_chg"] = base["_chg"].map(lambda v: _interp(v, [-4, -1, 0.5, 1.5, 3, 5, 7, 9.5], [0, 10, 25, 60, 100, 90, 65, 30]))
        base["_s_ret5"] = base["_ret5"].map(lambda v: _interp(v, [-8, 0, 3, 8, 12, 18, 25, 35], [0, 15, 50, 100, 85, 55, 20, 0]))
        base["_s_vol"] = base["_lb"].map(lambda v: _interp(v, [0, 0.7, 1.1, 1.6, 2.5, 4, 6, 10], [0, 15, 45, 85, 100, 80, 45, 15]))
        base["_s_turn"] = base["_hsl"].map(lambda v: _interp(v, [0, 1, 2.5, 5, 10, 16, 22, 30], [0, 15, 45, 80, 100, 80, 45, 10]))
        base["_s_rsi"] = base["_rsi"].map(lambda v: _interp(v, [0, 30, 45, 55, 65, 72, 80, 90], [0, 20, 45, 80, 100, 80, 30, 0], default=50.0))
        base["_s_ext"] = base["_ext"].map(lambda v: _interp(v, [-6, 0, 5, 10, 15, 22, 30], [45, 65, 90, 85, 55, 20, 0], default=55.0))
        base["short_score"] = (
            0.25 * base["_r_flow"] + 0.15 * base["_r_flow5"] + 0.15 * base["_s_chg"]
            + 0.15 * base["_s_ret5"] + 0.10 * base["_s_vol"] + 0.08 * base["_s_turn"]
            + 0.07 * base["_s_rsi"] + 0.05 * base["_s_ext"]
        )
        # Overheat / risk penalties (also shown explicitly to the user).
        pen = np.zeros(len(base))
        pen += np.where(base["_rsi"].fillna(55) > 75, (base["_rsi"].fillna(55) - 75) * 0.8, 0.0)
        pen += np.where(base["_ret5"] > 18, (base["_ret5"] - 18) * 0.7, 0.0)
        pen += np.where(base["_chg"] > 6, (base["_chg"] - 6) * 2.2, 0.0)
        pen += np.where(base["_ext"].fillna(0) > 15, (base["_ext"].fillna(0) - 15) * 0.6, 0.0)
        pen += np.where(base["_hsl"] > 22, (base["_hsl"] - 22) * 0.4, 0.0)
        pen += np.where(base["_lb"] > 6, (base["_lb"] - 6) * 0.8, 0.0)
        base["short_score"] = (base["short_score"] - pen).clip(0, 100).round(1)
        # Hard exclusions for extreme chase risk in a non-limit-up watchlist.
        base = base[
            (base["_rsi"].fillna(55) < 86)
            & (base["_ret5"] < 35)
            & (base["_ext"].fillna(0) < 28)
            & (base["_hsl"] < 38)
            & (base["_lb"] < 12)
            & (base["_chg"] < 8.5)
        ]
        base = base.nlargest(20, "short_score")
        for _, r in base.iterrows():
            sym = str(r["code"])
            tech = techs.get(sym) or {}
            rsi = _f(r.get("_rsi"))
            ret5 = _f(r.get("_ret5"))
            ret20 = _f(r.get("_ret20"))
            chg = _f(r.get("_chg"))
            ext = _f(r.get("_ext"))
            lb = _f(r.get("_lb"))
            hsl = _f(r.get("_hsl"))
            mrate = _f(r.get("main_net_rate_pct"))
            mrate5 = _f(r.get("main_net_5d_rate_pct"))
            risks: list[str] = []
            if rsi is not None and rsi >= 75:
                risks.append(f"RSI {rsi:.0f}偏高")
            if ret5 is not None and ret5 >= 18:
                risks.append(f"5日涨幅 {ret5:.1f}%偏大")
            if chg is not None and chg >= 7:
                risks.append(f"今日涨幅 {chg:.1f}%偏大·追入需等确认")
            if ext is not None and ext >= 15:
                risks.append(f"偏离20日线 {ext:.0f}%")
            if hsl is not None and hsl >= 22:
                risks.append(f"换手 {hsl:.0f}%偏高")
            if lb is not None and lb >= 6:
                risks.append(f"量比 {lb:.1f}过高")
            if mrate5 is not None and mrate5 < 0:
                risks.append("5日主力仍净流出")
            tags: list[str] = []
            if mrate is not None and mrate >= 4:
                tags.append("当日主力强流入")
            elif mrate is not None and mrate >= 1.5:
                tags.append("主力净流入")
            if mrate5 is not None and mrate5 >= 2:
                tags.append("5日资金持续")
            if chg is not None and chg >= 1.5 and lb is not None and lb >= 1.5:
                tags.append("量价齐升")
            if ret5 is not None and 0 < ret5 < 12:
                tags.append("短线温和启动")
            if ret20 is not None and ret20 < 10 and ret5 is not None and ret5 > 3:
                tags.append("低位转强")
            if hsl is not None and hsl >= 10:
                tags.append("换手活跃")
            momentum.append({
                "symbol": sym,
                "code": sym[-6:],
                "name": str(r.get("name") or ""),
                "price": round(float(r.get("zxj") or 0), 2),
                "change_pct": round(float(chg or 0), 2),
                "short_score": float(r.get("short_score") or 0),
                "tags": tags,
                "risk_flags": risks,
                "metrics": {
                    "main_net_wan": round(_f(r.get("main_net_wan")) or 0.0, 1),
                    "main_net_rate_pct": round(mrate, 2) if mrate is not None else None,
                    "main_net_5d_wan": round(_f(r.get("main_net_5d_wan")) or 0.0, 1),
                    "main_net_5d_rate_pct": round(mrate5, 2) if mrate5 is not None else None,
                    "zdf_d5": round(ret5, 2) if ret5 is not None else None,
                    "zdf_d10": round(_f(r.get("zdf_d10")), 2) if _f(r.get("zdf_d10")) is not None else None,
                    "zdf_d20": round(ret20, 2) if ret20 is not None else None,
                    "volume_ratio": round(lb, 2) if lb is not None else None,
                    "turnover_rate": round(hsl, 2) if hsl is not None else None,
                    "turnover_yi": round(_f(r.get("turnover_yi")) or 0.0, 2),
                    "rsi14": round(rsi, 1) if rsi is not None else None,
                    "extension_ma20_pct": round(ext, 2) if ext is not None else None,
                    "ma_alignment": tech.get("ma_alignment"),
                    "distance_from_high20_pct": tech.get("distance_from_high20_pct"),
                },
            })

    # ---------------- stats / meta ----------------
    zt_rows = [r for r in limit_up]
    boards_dist: dict[str, int] = {}
    for r in zt_rows:
        b = str(int(r.get("boards") or 1))
        boards_dist[b] = boards_dist.get(b, 0) + 1
    zt_stats = {
        "limit_up_count": int(sentiment.get("limit_up_pool") or len(zt_rows)),
        "boards_distribution": boards_dist or (sentiment.get("boards_distribution") or {}),
        "max_boards": int(sentiment.get("max_boards") or max([int(r.get("boards") or 1) for r in zt_rows], default=1)),
        "prev_limit_up_count": int(sentiment.get("prev_limit_up_count") or 0),
        "prev_limit_up_avg_chg_pct": _f(sentiment.get("prev_limit_up_avg_chg_pct")),
        "prev_limit_up_up_ratio_pct": _f(sentiment.get("prev_limit_up_up_ratio_pct")),
        "prev_limit_up_again_limit": int(sentiment.get("prev_limit_up_again_limit") or 0),
        "broken_board_pool": int(sentiment.get("broken_board_pool") or 0),
        "broken_rate_pct": _f(sentiment.get("broken_rate_pct")),
        "source": sentiment.get("source") or "东方财富涨跌停池（经AKShare）",
    }
    return {
        "meta": {
            "model": SHORT_MODEL_NAME,
            "generated_at": now.isoformat(timespec="seconds"),
            "trade_date": trade_date,
            "is_intraday": status.get("state") in {"open", "lunch"},
            "market_state": status.get("state"),
            "disclaimer": SHORT_DISCLAIMER,
            "zt_stats": zt_stats,
            "first_board_backtest": FIRST_BOARD_STUDY,
            "note": (
                "短线资金强势=当日/5日主力净流入+量价强势且未过热（非涨停）；"
                "涨停·首板观察=今日涨停池复盘（含首板/2板/高标、封板/炸板/换手），不是自动买入推荐。"
                "稳健波段模型仍以 action_score（综合分-过热扣分）排序；两套模型风险/持有期不同，请分开看。"
            ),
        },
        "limit_up": limit_up,
        "momentum": momentum,
    }

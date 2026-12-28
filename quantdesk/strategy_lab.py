"""Strategy lab: 同花顺-style technical rule templates, honest backtest and paper simulation.

The examples supplied by the user are 同花顺 AI策略编辑助手 / 问财策略 concepts
(indicator buy/sell expressions, e.g. "VR上穿60", "KDJ超买"), not exchange price
conditional orders.  This module translates them into an explicit, reproducible
rule engine, evaluates them on a broad liquid universe (not a cherry-picked
single winner), and exposes improved candidates with out-of-sample statistics.

Backtest conventions (deliberately conservative):
* Signal at close of T, execute at open of T+1 (no same-bar look-ahead).
* Long only, max 5 positions, ~20% of prior-close equity per position, 100-share lots.
* Commission 0.03% (min ¥5) both sides, stamp duty 0.05% on sells,
  slippage 0.07% on both fills, board-specific limit-up/down unfillable checks.
* No leverage, no shorting, no intraday timing; open positions marked at final close.
* Benchmark: equal-weight buy-and-hold of the same valid stock basket (daily rebalance proxy).
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from . import config, db
from .factors import extract_history
from .indicators import compute_features
from .market import get_kline

STRATEGY_LAB_VERSION = "1.0"
FULL_START = "2025-03-03"
TRAIN_START = "2025-03-03"
TRAIN_END = "2025-12-31"
OOS_START = "2026-01-05"
OOS_END = "2026-12-25"

BACKTEST_DEFAULTS: dict[str, Any] = {
    "initial_cash": 100000.0,
    "max_positions": 5,
    "position_pct": 0.20,
    "fee_rate": 0.0003,
    "min_fee": 5.0,
    "stamp_tax": 0.0005,
    "slippage": 0.0007,
    "min_bars": 300,
}


def _limit_pct(code: str, name: str = "") -> float:
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    if "ST" in name.upper():
        return 0.05
    return 0.10


# ---------------------------------------------------------------------------
# Strategy catalogue
# ---------------------------------------------------------------------------
# Each buy/sell callable receives the feature frame (all bars, no slicing after
# warm-up) and returns a boolean Series aligned to its index.

STRATEGIES: list[dict[str, Any]] = [
    # ---- 同花顺截图示例：保留原意，参数显式化 ----
    {
        "id": "ex_vr60_kdj", "name": "奥飞专用2 · VR上穿60 / KDJ超买", "group": "user_example", "source": "同花顺截图-龙蟠科技",
        "buy_cn": "VR上穿60", "sell_cn": "KDJ超买",
        "display_rule": "买入：VR上穿60；卖出：KDJ超买",
        "definition": "VR(24)上穿60；KDJ(9,3,3)的K值>80",
        "thesis": "成交量突然放大时进场，K>80超买撤退。",
        "buy": lambda f: f["vr_cross_60"].fillna(False), "sell": lambda f: f["kdj_overbought"].fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_ma5_roc", "name": "鑫鑫1号 · 站上5日均线 / ROC超买且获利盘>85%", "group": "user_example", "source": "同花顺截图-龙蟠科技",
        "buy_cn": "站上5日均线时", "sell_cn": "roc超买且获利盘大于85%",
        "display_rule": "买入：站上5日均线时；卖出：ROC超买且获利盘大于85%",
        "definition": "收盘价上穿MA5；ROC(12)>20%且模型获利盘≥85%",
        "thesis": "趋势确立时进场，涨速过快且获利盘拥挤时离场。",
        "buy": lambda f: f["stand_ma5"].fillna(False), "sell": lambda f: ((f["roc12"] > 20.0) & (f["profit_ratio"] >= 85.0)).fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_3d_drop_profit95", "name": "专用鱼 · 三天跌幅不到5% / 获利盘95%", "group": "user_example", "source": "同花顺截图-龙蟠科技",
        "buy_cn": "三天跌幅不到5%", "sell_cn": "获利盘95%",
        "display_rule": "买入：三天跌幅不到5%；卖出：获利盘95%",
        "definition": "3日累计收益率在[-5%,0%)；模型获利盘≥95%",
        "thesis": "小跌三天后抄底，等大多数人赚钱时撤退。",
        "buy": lambda f: f["small_3d_drop"].fillna(False), "sell": lambda f: f["profit95"].fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_rsi_j_macd", "name": "雷神之刃一徐 · RSI即将金叉或KDJ J<10 / MACD顶背离或获利>90%", "group": "user_example", "source": "同花顺截图-宏工科技",
        "buy_cn": "rsi即将金叉或kdj中j小于10", "sell_cn": "macd顶背离或收盘获利大于90%",
        "display_rule": "买入：RSI即将金叉或KDJ中J小于10；卖出：MACD顶背离或收盘获利大于90%",
        "definition": "RSI6<RSI12、RSI6上行且差值≤3，或KDJ的J<10；MACD顶背离代理或模型获利盘≥90%",
        "thesis": "超跌时抄底，见顶或赚够就撤。",
        "buy": lambda f: (f["rsi_about_golden"] | (f["kdj_j"] < 10.0)).fillna(False),
        "sell": lambda f: (f["macd_top_div"] | (f["profit_ratio"] >= 90.0)).fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_down_inflow_profit95", "name": "石油中 · 下跌且大单净流入 / 获利盘>95%", "group": "user_example", "source": "同花顺截图-格尔软件",
        "buy_cn": "下跌且大单净流入", "sell_cn": "获利盘大于95%",
        "display_rule": "买入：下跌且大单净流入；卖出：获利盘大于95%",
        "definition": "当日收跌且新浪口径主力净流入>0（大单+超大单）；模型获利盘≥95%",
        "thesis": "趁股价下跌但资金流入时买，获利丰厚时卖。",
        "buy": lambda f: f["down_with_inflow"].fillna(False), "sell": lambda f: f["profit95"].fillna(False),
        "flow_required": True,
    },
    {
        "id": "ex_shrinkup_wr_macd", "name": "某某 · 缩量上涨 / MACD顶背离或WR<15且获利>80%", "group": "user_example", "source": "同花顺截图-格尔软件",
        "buy_cn": "缩量上涨", "sell_cn": "MACD顶背离或wr小于15且股价收盘获利大于80%",
        "display_rule": "买入：缩量上涨；卖出：MACD顶背离或WR小于15且股价收盘获利大于80%",
        "definition": "收涨但成交量低于昨日且低于前5日均量；MACD顶背离代理，或WR(14)<15且模型获利盘≥80%",
        "thesis": "股价上涨但成交冷清时买入，指标预警或获利丰厚时卖出。",
        "buy": lambda f: f["shrink_up"].fillna(False),
        "sell": lambda f: (f["macd_top_div"] | (f["wr_overbought"] & (f["profit_ratio"] >= 80.0))).fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_kdj30_profit90", "name": "看得见30 · KDJ小于30 / 获利盘>90", "group": "user_example", "source": "同花顺截图-格尔软件",
        "buy_cn": "Kdj小于30时", "sell_cn": "获利盘大于90时",
        "display_rule": "买入：KDJ小于30时；卖出：获利盘大于90时",
        "definition": "KDJ的J<30；模型获利盘≥90%",
        "thesis": "低位抄底，高位套现的波段操作。",
        "buy": lambda f: (f["kdj_j"] < 30.0).fillna(False), "sell": lambda f: f["profit90"].fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_kdj40_wr_macd", "name": "flx · KDJ<40 / MACD顶背离或WR<15且获利>80%", "group": "user_example", "source": "同花顺截图-奥普光电",
        "buy_cn": "KDJ小于40", "sell_cn": "MACD顶背离或wr小于15且股价收盘获利大于80%",
        "display_rule": "买入：KDJ小于40；卖出：MACD顶背离或WR小于15且股价收盘获利大于80%",
        "definition": "KDJ的J<40；MACD顶背离代理，或WR(14)<15且模型获利盘≥80%",
        "thesis": "截图AI策略编辑助手由该提示生成：超跌关注，指标预警或获利丰厚时卖。",
        "buy": lambda f: (f["kdj_j"] < 40.0).fillna(False),
        "sell": lambda f: (f["macd_top_div"] | (f["wr_overbought"] & (f["profit_ratio"] >= 80.0))).fillna(False),
        "flow_required": False,
    },
    {
        "id": "ex_main2_profit95", "name": "主力BS · 主力资金连续2日流入 / 获利盘>95%", "group": "user_example", "source": "同花顺截图-龙蟠科技",
        "buy_cn": "主力资金连续2日流入", "sell_cn": "获利盘大于95",
        "display_rule": "买入：主力资金连续2日流入；卖出：获利盘大于95",
        "definition": "新浪口径主力净流入连续2日>0；模型获利盘≥95%",
        "thesis": "跟着大钱连买两天进场，等九成人都赚钱时离场。",
        "buy": lambda f: f["main_inflow_2d"].fillna(False), "sell": lambda f: f["profit95"].fillna(False),
        "flow_required": True,
    },
    # ---- 经广泛样本训练/样本外检验后保留的改进候选（研究淘汰记录见 docs/STRATEGY_RESEARCH.md） ----
    {
        "id": "v2_ma_trend", "name": "验证候选G · 10日/20日均线金叉 + 多头趋势 + 8%止损（主策略）", "group": "improved", "source": "经典双均线趋势跟踪 + MA60趋势过滤 + 固定止损",
        "buy_cn": "10日均线上穿20日均线，且20日均线大于60日均线，且60日均线向上", "sell_cn": "10日均线下穿20日均线（叠加-8%固定收盘止损）",
        "ths_buy": "10日均线上穿20日均线，且20日均线大于60日均线，且60日均线向上", "ths_sell": "10日均线下穿20日均线",
        "display_rule": "买入：10日均线上穿20日均线且20日均线大于60日均线且60日均线向上；卖出：10日均线下穿20日均线；QuantDesk风控：自买入成本收盘跌8%止损",
        "definition": "MA10上穿MA20；MA20>MA60；MA60>5日前MA60；MA10下穿MA20或收盘≤成本×0.92离场；收盘信号次日开盘成交",
        "thesis": "放弃高频抄底，跟随已经形成的中期上升趋势；金叉进、死叉出，固定止损限制单笔亏损。趋势策略胜率通常不高（约三成），靠盈亏比与让利润奔跑取得正期望；需要纪律执行，震荡市会连续小亏。",
        "buy": lambda f: ((f["ma10"] > f["ma20"]) & (f["ma10"].shift(1) <= f["ma20"].shift(1)) & (f["ma20"] > f["ma60"]) & (f["ma60"] > f["ma60"].shift(5))).fillna(False),
        "sell": lambda f: ((f["ma10"] < f["ma20"]) & (f["ma10"].shift(1) >= f["ma20"].shift(1))).fillna(False),
        "stop_loss_pct": 0.08, "trail_stop_pct": None, "flow_required": False,
    },
    {
        "id": "v2_breakout_trail", "name": "验证候选H · 放量突破20日新高 + MA20跟踪 + 8%移动止盈（进攻）", "group": "improved", "source": "量价突破 + 趋势确认 + 移动止盈",
        "buy_cn": "收盘价创20日新高且成交量大于前5日均量1.3倍，且收盘价站上20/60日均线、20日均线大于60日均线、60日均线向上", "sell_cn": "收盘价跌破20日均线（叠加自持仓最高收盘回撤8%移动止盈、-8%成本止损）",
        "ths_buy": "收盘价创20日新高且成交量大于5日均量1.3倍，且20日均线大于60日均线，且60日均线向上", "ths_sell": "收盘价跌破20日均线",
        "display_rule": "买入：收盘价创20日新高且成交量大于5日均量1.3倍且20日均线大于60日均线且60日均线向上；卖出：收盘价跌破20日均线；QuantDesk风控：自持仓最高收盘回撤8%移动止盈、自成本收盘跌8%止损",
        "definition": "close≥前20日最高；vol/前5日均量≥1.3；MA20>MA60且MA60向上；收盘<MA20、自持仓最高收盘回撤≥8%或成本跌8%离场",
        "thesis": "强者恒强的放量突破；与G的低胜率高盈亏比不同，H用移动止盈锁住浮盈、跌破MA20结束波段。回撤更大，适合作为进攻对照而非唯一策略。",
        "buy": lambda f: (f["new_high20"] & (f["vol_ratio5"] >= 1.3) & (f["close"] > f["ma20"]) & (f["ma20"] > f["ma60"]) & (f["ma60"] > f["ma60"].shift(5))).fillna(False),
        "sell": lambda f: (f["close"] < f["ma20"]).fillna(False),
        "stop_loss_pct": 0.08, "trail_stop_pct": 0.08, "flow_required": False,
    },
    # ------------------------------------------------------------------
    # V3.8 short-term research candidates (116-liquid-stock pool, Sina money flow
    # 2026-07-03~2026-12-25 = 120 trading days only). HIGH RISK research candidates,
    # NOT validated strategies. See docs/STRATEGY_RESEARCH.md and the 2026-12-28
    # daily review. Rules are point-in-time at T close, fill at T+1 open.
    # ------------------------------------------------------------------
    {
        "id": "v38_flow_mom_strong",
        "name": "研究候选 · 短线资金强势·2日（高风险）",
        "group": "short_term", "source": "V3.8研究：116只流动性池，2026-07-03~12-25（120交易日，Sina资金流）",
        "backtest_window": ["2026-07-03", "2026-12-25"],
        "buy_cn": "当日及5日主力资金净流入，今日涨幅≥3%，量比≥1.5，非涨停；按资金强度排序",
        "sell_cn": "持有2个交易日到期（T+3开盘卖），或收盘跌破成本5%止损",
        "ths_buy": "主力资金当日和5日净流入，今日涨幅大于3%，量比大于1.5，且不是涨停",
        "ths_sell": "持有2个交易日后卖出，或收盘跌破买入价5%止损",
        "display_rule": "买入：主力资金当日和5日净流入、今日涨幅≥3%、量比≥1.5、非涨停；卖出：持有2日或收盘-5%止损；高开>5%不追",
        "definition": "main_net>0且5日main_net>0；ret1>=3%；vol_ratio5>=1.5；ret1<limit_pct*100-0.4；T+1开盘不涨停且高开<=5%；score=0.5*main_net_rate+0.5*main_net_5d_rate；最多5只；持有2日或收盘<=成本*0.95离场",
        "thesis": "跟随短期大单持续流入+当日走强+放量的强势股，2日持有；120日样本内收益最高（+14.50%）但回撤大（-21.45%），仅120日流动池样本，属高风险研究候选，不是稳健有效策略。",
        "buy": lambda f: ((f["main_net"] > 0) & (f["main_net_5d"] > 0) & (f["ret1"] >= 3.0)
                          & (f["vol_ratio5"] >= 1.5) & (~(f["ret1"] >= (f["limit_pct"] * 100.0 - 0.4)))).fillna(False),
        "score": lambda f: 0.5 * f["main_net_rate"] + 0.5 * f["main_net_5d_rate"],
        "sell": lambda f: pd.Series(False, index=f.index),
        "stop_loss_pct": 0.05, "trail_stop_pct": None, "max_hold_days": 2, "max_entry_gap_pct": 5.0, "flow_required": True,
    },
    {
        "id": "v38_flow_mom_cool",
        "name": "研究候选 · 短线资金动量+过热过滤·2日（高风险）",
        "group": "short_term", "source": "V3.8研究：116只流动性池，2026-07-03~12-25（120交易日，Sina资金流）",
        "backtest_window": ["2026-07-03", "2026-12-25"],
        "buy_cn": "当日及5日主力资金净流入且流入率居前，今日涨幅1%~6%，5日涨幅3%~12%，RSI50~70，量比≥1.2，获利盘≤85%，成本上方≤10%，非涨停",
        "sell_cn": "持有2个交易日到期（T+3开盘卖），或收盘跌破成本5%止损",
        "ths_buy": "主力资金当日和5日净流入，当日主力净流入率大于2%，5日主力净流入率大于1%，今日涨幅在1%到6%，5日涨幅在3%到12%，RSI在50到70，量比大于1.2，获利盘小于85%，收盘价比主力成本高不超过10%，且不是涨停",
        "ths_sell": "持有2个交易日后卖出，或收盘跌破买入价5%止损",
        "display_rule": "买入：资金净流入率居前+涨幅温和+RSI50~70+获利盘≤85%+成本上方≤10%+非涨停；卖出：持有2日或收盘-5%止损；高开>5%不追",
        "definition": "main_net>0且5日main_net>0；main_net_rate>=2%且main_net_5d_rate>=1%；ret1在1%~6%；ret5在3%~12%；rsi14在50~70；vol_ratio5>=1.2；profit_ratio<=85%；cost_dev_pct<=10%；非涨停；T+1高开<=5%；score=main_net_5d_rate；最多5只；持有2日或收盘<=成本*0.95离场",
        "thesis": "资金流入+温和上涨+不过热；回撤低于强势版（-15.20% vs -21.45%），但7-9月为负（-4.62%）、平均每笔仅+0.16%，仅120日样本，仅适合小仓研究。",
        "buy": lambda f: ((f["main_net"] > 0) & (f["main_net_5d"] > 0) & (f["main_net_rate"] >= 2.0) & (f["main_net_5d_rate"] >= 1.0)
                          & (f["ret1"] >= 1.0) & (f["ret1"] <= 6.0) & (f["ret5"] >= 3.0) & (f["ret5"] <= 12.0)
                          & (f["rsi14"] >= 50.0) & (f["rsi14"] <= 70.0) & (f["vol_ratio5"] >= 1.2)
                          & (f["profit_ratio"] <= 85.0) & (f["cost_dev_pct"] <= 10.0)
                          & (~(f["ret1"] >= (f["limit_pct"] * 100.0 - 0.4)))).fillna(False),
        "score": lambda f: f["main_net_5d_rate"],
        "sell": lambda f: pd.Series(False, index=f.index),
        "stop_loss_pct": 0.05, "trail_stop_pct": None, "max_hold_days": 2, "max_entry_gap_pct": 5.0, "flow_required": True,
    },
    # V3.8 用户偏好追加（2026-12-28 下午）：用户希望系统不回避追高/涨停打板。
    # 研究证据：追高开>7% 在116池中负期望、首板在13日小票样本为负；但“今日涨幅≥7%+强资金+放量、高开≤9%、持有2日”
    # 在120日资金流窗口内回测为正（+44.45%/-11.12%/144笔/52.1%），仅作为“研究候选·极高风险”，
    # 不标 validated、不自动进入稳健执行计划；只适合小仓/模拟，且必须接受大回撤与失效风险。
    {
        "id": "v38_aggressive_chase",
        "name": "研究候选 · 追高/打板强势·2日（极高风险）",
        "group": "short_term", "source": "V3.8追加研究（用户偏好）：116只流动性池，2026-07-03~12-25（120交易日，Sina资金流）",
        "backtest_window": ["2026-07-03", "2026-12-25"],
        "buy_cn": "今日涨幅≥7%（含涨停/打板），当日及5日主力资金净流入，量比≥1.5，成交额≥3亿；按5日主力净流入率排序；允许高开≤9%追入",
        "sell_cn": "持有2个交易日到期（T+3开盘卖），或收盘跌破成本5%止损",
        "ths_buy": "今日涨幅大于7%（含涨停），主力资金当日和5日净流入，量比大于1.5，成交额大于3亿元",
        "ths_sell": "持有2个交易日后卖出，或收盘跌破买入价5%止损",
        "display_rule": "买入：今日涨幅≥7%（含涨停/打板）、当日+5日主力净流入、量比≥1.5、成交额≥3亿；卖出：持有2日或收盘-5%止损；T+1开盘涨停不追、高开>9%不追；仅研究候选·极高风险",
        "definition": "ret1>=7%（含涨停）；main_net>0且5日main_net>0；vol_ratio5>=1.5；amount_yi>=3；T+1开盘不涨停且高开<=9%；score=main_net_5d_rate；最多5只；持有2日或收盘<=成本*0.95离场",
        "thesis": "用户偏好进攻：覆盖追高与涨停/打板，以资金强度排序。120日资金流窗口：全期+44.45%、回撤-11.12%、144笔、胜率52.1%（7–9月+1.35%、10–12月+43.61%）。但仅120日强势区间、阈值事后选择、多重比较、无独立长期训练期；极高风险，不保证收益，只宜小仓/模拟。",
        "buy": lambda f: ((f["ret1"] >= 7.0) & (f["main_net"] > 0) & (f["main_net_5d"] > 0)
                          & (f["vol_ratio5"] >= 1.5) & (f["amount_yi"] >= 3.0)).fillna(False),
        "score": lambda f: f["main_net_5d_rate"],
        "sell": lambda f: pd.Series(False, index=f.index),
        "stop_loss_pct": 0.05, "trail_stop_pct": None, "max_hold_days": 2, "max_entry_gap_pct": 9.0, "flow_required": True,
    },
]

STRATEGY_BY_ID = {s["id"]: s for s in STRATEGIES}


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

_FEATURES_CACHE: dict[str, dict[str, Any]] = {}


def load_universe() -> dict[str, Any]:
    path = config.DATA_DIR / "strategy_universe.json"
    if not path.exists():
        raise FileNotFoundError("strategy_universe.json 不存在，请先运行 scripts/run_backtests.py --prepare")
    return json.loads(path.read_text(encoding="utf-8"))


def load_features(force: bool = False) -> dict[str, Any]:
    """Load/refresh the broad-universe feature frames (cached in process)."""

    global _FEATURES_CACHE
    uni = load_universe()
    key = f"{uni.get('as_of')}|{len(uni.get('items', []))}|{config.DATA_DIR}"
    if not force and _FEATURES_CACHE.get("key") == key:
        return _FEATURES_CACHE
    items = uni.get("items", [])
    flows: dict[str, pd.DataFrame] = {}
    try:
        with db.read_conn() as conn:
            rows = conn.execute("SELECT symbol,trade_date,main_net,super_large_net,large_net,main_net_pct FROM fund_flow_daily").fetchall()
        for r in rows:
            d = dict(r)
            flows.setdefault(d["symbol"], []).append(d)
        flows = {k: pd.DataFrame(v) for k, v in flows.items()}
    except Exception:
        flows = {}
    stocks: dict[str, dict[str, Any]] = {}
    for it in items:
        sym = it["symbol"]
        try:
            rows = get_kline(sym, days=520)
        except Exception:
            continue
        raw = extract_history(rows)
        if len(raw) < BACKTEST_DEFAULTS["min_bars"]:
            continue
        feats = compute_features(raw, flow=flows.get(sym))
        if feats.empty or len(feats) < BACKTEST_DEFAULTS["min_bars"]:
            continue
        feats["limit_pct"] = _limit_pct(it["code"], it["name"])
        feats["limit_up_today"] = pd.to_numeric(feats["ret1"], errors="coerce") >= (feats["limit_pct"] * 100.0 - 0.4)
        stocks[sym] = {"meta": it, "df": feats}
    _FEATURES_CACHE = {"key": key, "universe": uni, "stocks": stocks}
    return _FEATURES_CACHE


# ---------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------

def _closed_bar_dates(stocks: dict[str, dict[str, Any]]) -> list[str]:
    dates: set[str] = set()
    for s in stocks.values():
        dates.update(s["df"]["date"].astype(str).tolist())
    return sorted(dates)


def _benchmark_series(stocks: dict[str, dict[str, Any]], dates: list[str], start: str, end: str) -> dict[str, float]:
    """Equal-weight daily-rebalanced basket return index, starting at 100000 on ``start``."""

    rets: dict[str, list[float]] = {d: [] for d in dates}
    for s in stocks.values():
        f = s["df"]
        for d, r in zip(f["date"].astype(str), f["ret1"]):
            if d in rets and np.isfinite(r):
                rets[d].append(float(r) / 100.0)
    eq = 100000.0
    out: dict[str, float] = {}
    started = False
    for d in dates:
        if d < start or d > end:
            continue
        if not started:
            out[d] = eq
            started = True
            continue
        rs = rets.get(d) or []
        if rs:
            eq *= 1.0 + float(np.mean(rs))
        out[d] = eq
    return out


def _metrics(equity_curve: list[dict[str, Any]], trades: list[dict[str, Any]], initial: float) -> dict[str, Any]:
    if not equity_curve:
        return {"total_return_pct": 0.0, "annualized_pct": 0.0, "max_drawdown_pct": 0.0, "sharpe": 0.0,
                "win_rate_pct": 0.0, "profit_factor": None, "trades_closed": 0, "avg_holding_days": None,
                "excess_return_pct": 0.0, "benchmark_return_pct": 0.0, "avg_invested_pct": 0.0}
    eq = np.array([p["equity"] for p in equity_curve], dtype=float)
    be = np.array([p["benchmark"] for p in equity_curve], dtype=float)
    ret = np.diff(eq) / eq[:-1] if len(eq) > 1 else np.array([])
    n = len(eq)
    total = (eq[-1] / initial - 1.0) * 100.0
    bench_total = (be[-1] / be[0] - 1.0) * 100.0 if len(be) and be[0] else 0.0
    ann = ((eq[-1] / initial) ** (252.0 / max(1, n - 1)) - 1.0) * 100.0 if eq[-1] > 0 else -100.0
    peak = np.maximum.accumulate(np.concatenate([[initial], eq]))[1:]
    mdd = float(np.min(eq / np.maximum(peak, 1e-9) - 1.0) * 100.0)
    sharpe = float(np.mean(ret) / np.std(ret, ddof=1) * math.sqrt(252)) if len(ret) > 2 and np.std(ret, ddof=1) > 0 else 0.0
    closed = [t for t in trades if t["side"] == "sell" and t.get("pnl") is not None]
    wins = [t for t in closed if (t.get("pnl") or 0) > 0]
    losses = [t for t in closed if (t.get("pnl") or 0) < 0]
    gross_profit = sum((t.get("pnl") or 0) for t in wins)
    gross_loss = abs(sum((t.get("pnl") or 0) for t in losses))
    holding = [t["hold_days"] for t in closed if t.get("hold_days") is not None]
    invested = [p.get("invested_pct", 0.0) for p in equity_curve]
    return {
        "total_return_pct": round(total, 2),
        "annualized_pct": round(ann, 2),
        "max_drawdown_pct": round(mdd, 2),
        "sharpe": round(sharpe, 2),
        "win_rate_pct": round(len(wins) / len(closed) * 100.0, 1) if closed else 0.0,
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else (None if gross_profit <= 0 else None),
        "avg_win_pct": round(float(np.mean([t["pnl_pct"] for t in wins])) if wins else 0.0, 2),
        "avg_loss_pct": round(float(np.mean([t["pnl_pct"] for t in losses])) if losses else 0.0, 2),
        "trades_closed": len(closed),
        "avg_holding_days": round(float(np.mean(holding)), 1) if holding else None,
        "benchmark_return_pct": round(bench_total, 2),
        "excess_return_pct": round(total - bench_total, 2),
        "avg_invested_pct": round(float(np.mean(invested)), 1) if invested else 0.0,
    }


def run_backtest(strategy: dict[str, Any], stocks: dict[str, dict[str, Any]] | None = None, *,
                 start: str = FULL_START, end: str = OOS_END, initial_cash: float | None = None,
                 params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one long-only portfolio backtest and return metrics, equity curve and trades."""

    p = {**BACKTEST_DEFAULTS, **{k: v for k, v in (strategy.get("params") or {}).items()}, **(params or {})}
    if initial_cash is not None:
        p["initial_cash"] = initial_cash
    if stocks is None:
        stocks = load_features()["stocks"]
    dates = [d for d in _closed_bar_dates(stocks) if start <= d <= end]
    if not dates:
        raise ValueError("回测区间没有交易日数据")
    date_idx = {d: i for i, d in enumerate(dates)}
    # Precompute buy/sell masks per symbol.
    masks: dict[str, tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series]] = {}
    for sym, s in stocks.items():
        f = s["df"]
        try:
            buy = strategy["buy"](f).fillna(False).astype(bool).to_numpy()
            sell_fn = strategy.get("sell")
            sell = sell_fn(f).fillna(False).astype(bool).to_numpy() if callable(sell_fn) else np.zeros(len(f), dtype=bool)
        except Exception:
            buy = np.zeros(len(f), dtype=bool)
            sell = np.zeros(len(f), dtype=bool)
        lookup = {d: i for i, d in enumerate(f["date"].astype(str))}
        masks[sym] = (lookup, f, buy, sell, pd.Series(True, index=f.index))
    ranks: dict[str, np.ndarray] = {}
    rank_fn = strategy.get("rank") or strategy.get("score")
    if callable(rank_fn):
        for sym, s in stocks.items():
            try:
                ranks[sym] = pd.to_numeric(rank_fn(s["df"]), errors="coerce").fillna(-1e9).to_numpy(dtype=float)
            except Exception:
                ranks[sym] = np.full(len(s["df"]), -1e9)
    bench = _benchmark_series(stocks, _closed_bar_dates(stocks), start, end)
    cash = float(p["initial_cash"])
    positions: dict[str, dict[str, Any]] = {}
    pending_buys: list[dict[str, Any]] = []
    pending_sells: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    last_close: dict[str, float] = {}
    for d in dates:
        # ---------- 1) execute pending sells at today's open ----------
        still_sells: list[dict[str, Any]] = []
        for order in pending_sells:
            sym = order["symbol"]
            pos = positions.get(sym)
            if not pos:
                continue
            info = masks.get(sym)
            if not info or d not in info[0]:
                continue
            i = info[0][d]
            f = info[1]
            open_px = float(f.at[i, "open"])
            prev_close = float(f.at[i - 1, "close"]) if i > 0 else open_px
            lim = float(f.at[i, "limit_pct"]) if "limit_pct" in f.columns else 0.10
            # limit-down board: cannot exit at open; keep and retry next day if still triggered
            if open_px <= prev_close * (1.0 - lim + 0.002):
                still_sells.append(order)
                events.append({"date": d, "symbol": sym, "type": "sell_skipped_limit_down"})
                continue
            fill = max(0.01, open_px * (1.0 - p["slippage"]))
            shares = int(pos["shares"])
            amount = shares * fill
            commission = max(p["min_fee"], amount * p["fee_rate"])
            stamp = amount * p["stamp_tax"]
            proceeds = amount - commission - stamp
            cash += proceeds
            pnl = proceeds - pos["cost_basis"]
            hold_days = sum(1 for dd in dates if pos["entry_date"] <= dd <= d) - 1
            trades.append({
                "symbol": sym, "code": pos["code"], "name": pos["name"], "side": "sell",
                "trade_date": d, "entry_date": pos["entry_date"], "price": round(fill, 3), "shares": shares,
                "amount": round(amount, 2), "fee": round(commission + stamp, 2), "pnl": round(pnl, 2),
                "pnl_pct": round(pnl / pos["cost_basis"] * 100.0, 2) if pos["cost_basis"] else 0.0,
                "hold_days": hold_days, "reason": order["reason"],
            })
            positions.pop(sym, None)
        pending_sells = still_sells
        # ---------- 2) execute pending buys at today's open ----------
        # use previous close equity for sizing
        prev_equity = cash + sum(pos["shares"] * last_close.get(sym, pos["entry_price"]) for sym, pos in positions.items())
        still_buys: list[dict[str, Any]] = []
        for order in pending_buys:
            sym = order["symbol"]
            if sym in positions or len(positions) >= int(p["max_positions"]):
                continue
            info = masks.get(sym)
            if not info or d not in info[0]:
                continue
            i = info[0][d]
            f = info[1]
            open_px = float(f.at[i, "open"])
            prev_close = float(f.at[i - 1, "close"]) if i > 0 else open_px
            lim = float(f.at[i, "limit_pct"]) if "limit_pct" in f.columns else 0.10
            if open_px >= prev_close * (1.0 + lim - 0.002):
                events.append({"date": d, "symbol": sym, "type": "buy_skipped_limit_up"})
                continue
            max_gap = strategy.get("max_entry_gap_pct")
            if max_gap is not None:
                gap_pct = (open_px / prev_close - 1.0) * 100.0 if prev_close else 0.0
                if gap_pct > float(max_gap):
                    events.append({"date": d, "symbol": sym, "type": "buy_skipped_gap_too_high", "gap_pct": round(gap_pct, 2)})
                    continue
            fill = open_px * (1.0 + p["slippage"])
            budget = min(cash, prev_equity * float(p["position_pct"]))
            gross_budget = budget / (1.0 + p["fee_rate"])
            shares = int(gross_budget // (fill * 100.0)) * 100
            if shares < 100:
                continue
            amount = shares * fill
            commission = max(p["min_fee"], amount * p["fee_rate"])
            total_cost = amount + commission
            if total_cost > cash:
                shares -= 100
                if shares < 100:
                    continue
                amount = shares * fill
                commission = max(p["min_fee"], amount * p["fee_rate"])
                total_cost = amount + commission
            cash -= total_cost
            positions[sym] = {
                "symbol": sym, "code": order["code"], "name": order["name"], "shares": shares,
                "entry_price": fill, "entry_date": d, "cost_basis": total_cost, "buy_amount": amount,
                "stop_price": fill * (1.0 - float(strategy.get("stop_loss_pct") or 0.0)) if strategy.get("stop_loss_pct") else None,
                "peak_close": fill,
            }
            trades.append({
                "symbol": sym, "code": order["code"], "name": order["name"], "side": "buy",
                "trade_date": d, "entry_date": d, "price": round(fill, 3), "shares": shares,
                "amount": round(amount, 2), "fee": round(commission, 2), "pnl": None, "pnl_pct": None,
                "hold_days": None, "reason": order["reason"],
            })
        # ---------- 3) mark to market at close ----------
        market_value = 0.0
        for sym, pos in positions.items():
            info = masks.get(sym)
            if info and d in info[0]:
                px = float(info[1].at[info[0][d], "close"])
                last_close[sym] = px
            else:
                px = last_close.get(sym, pos["entry_price"])
            market_value += pos["shares"] * px
        equity = cash + market_value
        equity_curve.append({
            "date": d, "equity": round(equity, 2), "benchmark": round(bench.get(d, 100000.0), 2),
            "invested_pct": round(market_value / equity * 100.0, 1) if equity > 0 else 0.0,
        })
        # ---------- 4) generate next-day orders from today's close ----------
        next_pending_buys: list[dict[str, Any]] = []
        next_pending_sells: list[dict[str, Any]] = []
        for sym, info in masks.items():
            lookup, f, buy, sell, _ = info
            if d not in lookup:
                continue
            i = lookup[d]
            pos = positions.get(sym)
            if pos:
                px_close = float(f.at[i, "close"])
                pos["peak_close"] = max(float(pos.get("peak_close", px_close)), px_close)
                stop_hit = bool(pos.get("stop_price")) and float(f.at[i, "close"]) <= float(pos["stop_price"])
                trail_hit = bool(strategy.get("trail_stop_pct")) and px_close <= float(pos["peak_close"]) * (1.0 - float(strategy["trail_stop_pct"]))
                held = date_idx.get(d, 0) - date_idx.get(pos["entry_date"], date_idx.get(d, 0)) + 1
                hold_exit = strategy.get("max_hold_days") is not None and held >= int(strategy["max_hold_days"])
                exit_signal = bool(sell[i]) or stop_hit or trail_hit or hold_exit
                if exit_signal:
                    if stop_hit:
                        reason = "收盘止损-%.0f%%" % (float(strategy.get("stop_loss_pct") or 0.0) * 100.0)
                    elif trail_hit:
                        reason = "移动止盈：自持仓期最高收盘回撤%.0f%%" % (float(strategy["trail_stop_pct"]) * 100.0)
                    elif hold_exit:
                        reason = "持有到期：最长%d日，次日开盘卖出" % int(strategy["max_hold_days"])
                    else:
                        reason = "卖出信号：" + strategy["sell_cn"]
                    next_pending_sells.append({"symbol": sym, "reason": reason})
            else:
                if bool(buy[i]):
                    rk = float(ranks[sym][i]) if sym in ranks and i < len(ranks[sym]) else 0.0
                    next_pending_buys.append({"symbol": sym, "code": f"", "name": "", "rank": rk, "reason": "买入信号：" + strategy["buy_cn"]})
        if ranks:
            # Higher rank first when there are more signals than free slots; stable otherwise.
            next_pending_buys.sort(key=lambda o: -(o.get("rank") or 0.0))
        # Fill metadata names
        for o in next_pending_buys:
            meta = stocks[o["symbol"]]["meta"]
            o["code"], o["name"] = meta["code"], meta["name"]
        pending_sells = next_pending_sells + [x for x in still_sells if x["symbol"] not in {y["symbol"] for y in next_pending_sells}]
        pending_buys = next_pending_buys
    metrics = _metrics(equity_curve, trades, float(p["initial_cash"]))
    metrics["open_positions"] = [
        {"symbol": sym, "code": pos["code"], "name": pos["name"], "shares": pos["shares"],
         "entry_price": round(pos["entry_price"], 3), "entry_date": pos["entry_date"],
         "last_price": round(last_close.get(sym, pos["entry_price"]), 3),
         "unrealized_pnl": round(pos["shares"] * last_close.get(sym, pos["entry_price"]) - pos["cost_basis"], 2)}
        for sym, pos in positions.items()
    ]
    return {
        "strategy_id": strategy["id"], "strategy_name": strategy["name"], "group": strategy["group"],
        "start": start, "end": end, "params": p, "metrics": metrics, "equity": equity_curve,
        "trades": trades, "events": events, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def evaluate_windows(strategy: dict[str, Any], stocks: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Full / train / out-of-sample runs for one strategy."""

    if stocks is None:
        stocks = load_features()["stocks"]
    bw = strategy.get("backtest_window")
    if bw:
        # V3.8 flow strategies: history only has ~120 trading days of money-flow data
        # (2026-07-03~2026-12-25). Evaluate on that window and split it into an earlier
        # calibration block and a later validation block. Both are short and there is no
        # independent long training period -> research candidate only.
        full_start, full_end = str(bw[0]), str(bw[1])
        calib_end, valid_start = "2026-09-30", "2026-10-08"
        full = run_backtest(strategy, stocks, start=full_start, end=full_end)
        train = run_backtest(strategy, stocks, start=full_start, end=calib_end)
        oos = run_backtest(strategy, stocks, start=valid_start, end=full_end)
        window_note = (
            f"资金流策略研究窗口：全期 {full_start}~{full_end}（约120个交易日）；"
            f"train=7–9月校准段（{full_start}~{calib_end}）；oos=10–12月验证段（{valid_start}~{full_end}）。"
            "资金流历史短、无独立长期训练期，阈值也在全样本上参考过；仅研究候选，不保证未来收益。"
        )
    else:
        full_start, full_end = FULL_START, OOS_END
        full = run_backtest(strategy, stocks, start=FULL_START, end=OOS_END)
        train = run_backtest(strategy, stocks, start=TRAIN_START, end=TRAIN_END)
        oos = run_backtest(strategy, stocks, start=OOS_START, end=OOS_END)
        window_note = (
            f"全期={FULL_START}~{OOS_END}；train={TRAIN_START}~{TRAIN_END}；oos={OOS_START}~{OOS_END}。"
            "样本外也用于候选筛选，非完全盲测。"
        )
    return {
        "id": strategy["id"], "name": strategy["name"], "group": strategy["group"], "source": strategy.get("source", ""),
        "buy_cn": strategy["buy_cn"], "sell_cn": strategy["sell_cn"], "ths_buy": strategy.get("ths_buy", strategy["buy_cn"]), "ths_sell": strategy.get("ths_sell", strategy["sell_cn"]), "display_rule": strategy["display_rule"],
        "definition": strategy["definition"], "thesis": strategy.get("thesis", ""),
        "flow_required": strategy.get("flow_required", False), "stop_loss_pct": strategy.get("stop_loss_pct"), "trail_stop_pct": strategy.get("trail_stop_pct"),
        "max_hold_days": strategy.get("max_hold_days"), "max_entry_gap_pct": strategy.get("max_entry_gap_pct"),
        "backtest_window": [full_start, full_end], "window_note": window_note,
        "full": full, "train": train, "oos": oos, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def public_catalog() -> list[dict[str, Any]]:
    """Serializable strategy metadata for API/UI."""

    cols = ["id", "name", "group", "source", "buy_cn", "sell_cn", "ths_buy", "ths_sell", "display_rule", "definition", "thesis", "flow_required", "stop_loss_pct", "trail_stop_pct", "max_hold_days", "max_entry_gap_pct", "backtest_window"]
    out = []
    for s in STRATEGIES:
        d = {k: s.get(k) for k in cols}
        d["ths_buy"] = s.get("ths_buy") or s["buy_cn"]
        d["ths_sell"] = s.get("ths_sell") or s["sell_cn"]
        out.append(d)
    return out

"""Configuration for QuantDesk V2."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_FROZEN = bool(getattr(sys, "frozen", False))
# When packaged with PyInstaller: resources live in the temporary _MEIPASS bundle,
# while user data (DB, caches, settings) lives in a writable portable folder beside the exe
# or in QUANTDESK_DATA_DIR / %LOCALAPPDATA%\QuantDesk.
if _FROZEN:
    BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    ROOT = Path(sys.executable).resolve().parent
    DATA_DIR = Path(os.environ.get("QUANTDESK_DATA_DIR") or (ROOT / "data" / "quant"))
    SEED_DIR = BUNDLE_ROOT / "seed_data"
else:
    ROOT = Path(__file__).resolve().parent.parent
    BUNDLE_ROOT = ROOT
    DATA_DIR = Path(os.environ.get("QUANTDESK_DATA_DIR") or (ROOT / "data" / "quant"))
    SEED_DIR = ROOT / "data" / "quant"
SETTINGS_PATH = DATA_DIR / "settings.json"
MARKET_CACHE_PATH = DATA_DIR / "market_cache.json"
AI_CACHE_PATH = DATA_DIR / "ai_latest.json"
LLM_CONFIG_PATH = DATA_DIR / "llm_config.json"
STOCK_CACHE_DIR = DATA_DIR / "history"
DB_PATH = DATA_DIR / "quantdesk.db"
WEB_DIR = BUNDLE_ROOT / "terminal"

MARKET_SOURCE = "腾讯证券公开行情（经自研并发快照适配）"
HISTORY_SOURCE = "腾讯证券前复权日K"
HISTORY_URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
MARKET_URL = "https://proxy.finance.qq.com/cgi/cgi-bin/rank/hs/getBoardRankList"
QUOTE_URL = "https://qt.gtimg.cn/q="

# Weights sum to 100. Every stock's composite is auditable from these inputs.
FACTOR_WEIGHTS: dict[str, int] = {
    "momentum": 25,
    "trend": 20,
    "volume": 15,
    "flow": 20,
    "volatility": 10,
    "valuation": 10,
}
FACTOR_LABELS: dict[str, str] = {
    "momentum": "短周期动量",
    "trend": "中期趋势",
    "volume": "量价活跃度",
    "flow": "主力资金流",
    "volatility": "波动适配",
    "valuation": "估值/弹性",
}
FACTOR_DESCRIPTIONS: dict[str, str] = {
    "momentum": "当日相对强弱、5日与10日涨幅的截面排名",
    "trend": "20日、60日、52周与年初至今涨幅的截面排名",
    "volume": "量比、换手率甜点区与成交额的流动性综合",
    "flow": "当日与5日主力净流入占成交额比率的截面排名",
    "volatility": "日振幅位于短线甜点区的程度（过冷或过热都降分）",
    "valuation": "PE/PB 不极端 + 中小市值弹性的综合",
}

STRATEGY_NAME = "小资金短线多因子 · 强势跟随"
STRATEGY_LOGIC = (
    "全A先用短周期动量、趋势、量价、主力资金、波动适配、估值弹性六因子做横截面快筛；"
    "前60名再做日K价格行为/技术确认、五档盘口与主动买卖盘、超大单/大单历史资金流、分钟成交量热力、筹码与主力成本估算、公告/研报情绪等深研因子；"
    "综合分由基础量化、技术、订单流、成本筹码与事件情绪加权，按市场温度动态缩放单笔风险预算与总仓位。"
)

# Stage-2 deep composite weights (used only for the technically shortlisted names).
# Base quick factors remain 100% for the full-market funnel; deep factors re-rank the top 60.
DEEP_WEIGHTS: dict[str, float] = {
    "quant": 0.50,
    "technical": 0.15,
    "order_flow": 0.15,
    "smart_money": 0.10,
    "chip": 0.05,
    "news": 0.05,
}
DEEP_LABELS: dict[str, str] = {
    "quant": "基础六因子",
    "technical": "价格行为/技术确认",
    "order_flow": "订单流·主动买卖·多档资金",
    "smart_money": "大单/主力平均成本·平均获利·估算浮盈",
    "chip": "主力成本·筹码·量价分布",
    "news": "公告/研报情绪",
}

DEFAULT_SETTINGS: dict[str, float | int] = {
    "capital": 100_000.0,
    "max_position_pct": 25.0,
    "max_exposure_pct": 70.0,
    "max_positions": 4,
    "risk_per_trade_pct": 1.0,
    "reward_risk_ratio": 2.0,
    "min_score": 68.0,
}

PRESHORTLIST_N = 60
MIN_HISTORY_ROWS = 65
MAX_CHASE_PCT = 2.0
MAX_STOP_PCT = 8.0
MIN_STOP_PCT = 3.5
ATR_STOP_MULTIPLE = 1.6
MAX_RISK_MARKET_EXPOSURE_PCT = 70.0
INDEX_SYMBOLS: list[dict[str, str]] = [
    {"symbol": "sh000001", "name": "上证指数"},
    {"symbol": "sz399001", "name": "深证成指"},
    {"symbol": "sz399006", "name": "创业板指"},
    {"symbol": "sh000300", "name": "沪深300"},
    {"symbol": "sh000688", "name": "科创50"},
    {"symbol": "sh000905", "name": "中证500"},
    {"symbol": "bj899050", "name": "北证50"},
]

DISCLAIMER = (
    "量化评分与AI策略仅用于研究与交易纪律，不构成投资建议或收益保证。"
    "短线小资金策略具有高波动、高回撤和快速亏损风险；内置完整自动撮合仅作用于模拟账户，实盘人工确认账本只生成待办参考单，不连接券商。"
    "所有真实订单须由本人在券商官方交易软件中独立核对并手动提交；程序化实盘须事先取得券商书面许可并完成报备。"
)

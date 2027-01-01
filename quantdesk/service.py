"""Market snapshot orchestration, strategy sizing, and LLM briefing prompts."""

from __future__ import annotations

import concurrent.futures as cf
import copy
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from . import __version__
from .config import (
    AI_CACHE_PATH,
    ATR_STOP_MULTIPLE,
    DEEP_LABELS,
    DEEP_WEIGHTS,
    DEFAULT_SETTINGS,
    DISCLAIMER,
    FACTOR_DESCRIPTIONS,
    FACTOR_LABELS,
    FACTOR_WEIGHTS,
    MARKET_CACHE_PATH,
    MAX_CHASE_PCT,
    MAX_RISK_MARKET_EXPOSURE_PCT,
    MAX_STOP_PCT,
    MIN_STOP_PCT,
    PRESHORTLIST_N,
    SETTINGS_PATH,
    STRATEGY_LOGIC,
    STRATEGY_NAME,
)
from . import db as db_module
from . import deep as deep_engine
from . import funds as fund_engine
from . import high_board as high_board_engine
from . import limitup_watch as limitup_watch_engine
from . import short_term as short_term_engine
from .trading_calendar import is_trading_day, next_trading_day
from .factors import breadth_from_market, compute_technicals, extract_history, prepare_market, score_market
from .llm import LLMError, call_llm, call_llm_stream, llm_status
from .market import (
    KLINE_DAYS,
    MarketDataError,
    fetch_full_snapshot,
    fetch_index_snapshot,
    get_kline,
    is_trading_time,
    iso_now,
    market_status,
    now_cn,
)

LOG = logging.getLogger("quantdesk.service")
_SERVICE: "QuantService | None" = None
_SERVICE_LOCK = threading.Lock()

# V3.8: explains the two score families to clients and to the AI assistant.
SCORING_NOTE = (
    "稳健模型（advanced/action_plan）：final_score 是原始深研加权分；final_rank 与 action_plan 按 "
    "action_score = final_score − risk_penalty 排序。风险扣分只做软降权与风险标签，不硬性拦截："
    "短线急涨 0–2 分 + 筹码结构 0–2 分，上限 3 分。筹码结构同时看价格位置（MA20偏离/20日涨幅/160日分位）、"
    "获利盘、主力成本偏离、90%筹码宽度与底部筹码占比：低位刚突破且筹码锁定从轻，高位且筹码发散、"
    "底部筹码减少从重（低位高获利不等于高位派发；高位高获利+发散+底部筹码少才更需防回吐）。"
    "执行参考：次日开盘涨停/一字无法买入；高开>7%历史赔率偏负，默认谨慎/放弃，不是强制禁令；"
    "5%–7%可减仓观察；追高或集中仓位需自行重算风险预算。short_term（短线强势/涨停观察）是独立的高风险研究模型，"
    "不混入稳健执行计划，也不构成自动买入推荐。"
)


def _market_stale(meta: dict[str, Any], now: datetime | None = None) -> bool:
    """Whether a cached market snapshot should be refreshed automatically (V3.9).

    * Trading session (Mon-Fri 09:10-15:10 CN): refresh when older than 90s.
    * After close (Mon-Fri > 15:10): refresh once if the snapshot predates today's 15:05 close.
    * Before open / weekends: keep the last close snapshot (refresh when > 3 days old).
    Manual refresh and explicit force remain available at any time.
    """

    now = now or now_cn()
    try:
        fetched = datetime.fromisoformat(str(meta.get("fetched_at") or ""))
    except (TypeError, ValueError):
        return True
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=now.tzinfo)
    elif fetched.tzinfo != now.tzinfo:
        fetched = fetched.astimezone(now.tzinfo)
    age = (now - fetched).total_seconds()
    if now.weekday() >= 5 or not is_trading_day(now.date()):
        return age > 3 * 86400.0
    minutes = now.hour * 60 + now.minute
    if 9 * 60 + 10 <= minutes <= 15 * 60 + 10:
        return age > 90.0
    if minutes > 15 * 60 + 10:
        cutoff = now.replace(hour=15, minute=5, second=0, microsecond=0)
        return fetched < cutoff
    return age > 3 * 86400.0


class QuantServiceError(RuntimeError):
    pass


def _f(value: Any, default: float | None = None) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) else default
    except (TypeError, ValueError):
        return default


def _round(value: Any, digits: int = 2) -> float | None:
    n = _f(value)
    return None if n is None else round(n, digits)


def _json_safe(payload: Any) -> Any:
    if isinstance(payload, dict):
        return {str(k): _json_safe(v) for k, v in payload.items()}
    if isinstance(payload, (list, tuple)):
        return [_json_safe(v) for v in payload]
    if isinstance(payload, (np.integer,)):
        return int(payload)
    if isinstance(payload, (np.floating,)):
        return None if not math.isfinite(float(payload)) else float(payload)
    if isinstance(payload, (np.bool_,)):
        return bool(payload)
    if isinstance(payload, float) and not math.isfinite(payload):
        return None
    if isinstance(payload, (pd.Timestamp, datetime)):
        return payload.isoformat()
    return payload


def _read_json(path, default=None):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return copy.deepcopy(default)


def _write_json(path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(_json_safe(payload), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def clean_settings(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    merged = {**DEFAULT_SETTINGS, **(raw or {})}
    out: dict[str, Any] = {}
    try:
        out["capital"] = float(merged["capital"])
        out["max_position_pct"] = float(merged["max_position_pct"])
        out["max_exposure_pct"] = float(merged["max_exposure_pct"])
        out["max_positions"] = int(merged["max_positions"])
        out["risk_per_trade_pct"] = float(merged["risk_per_trade_pct"])
        out["reward_risk_ratio"] = float(merged["reward_risk_ratio"])
        out["min_score"] = float(merged["min_score"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("策略参数格式不正确") from exc
    if not (1_000 <= out["capital"] <= 1_000_000_000):
        raise ValueError("总资金需在 1,000–1,000,000,000 元之间")
    if not (5 <= out["max_position_pct"] <= 100):
        raise ValueError("单票上限需在 5%–100% 之间")
    if not (10 <= out["max_exposure_pct"] <= 100):
        raise ValueError("总仓上限需在 10%–100% 之间")
    if not (1 <= out["max_positions"] <= 10):
        raise ValueError("最多持仓需在 1–10 只之间")
    if not (0.1 <= out["risk_per_trade_pct"] <= 5):
        raise ValueError("单笔风险预算需在 0.1%–5% 之间")
    if not (1.0 <= out["reward_risk_ratio"] <= 5):
        raise ValueError("盈亏比目标需在 1.0–5.0 之间")
    if not (40 <= out["min_score"] <= 100):
        raise ValueError("最低综合分需在 40–100 之间")
    return out


def load_settings() -> dict[str, Any]:
    return clean_settings(_read_json(SETTINGS_PATH, DEFAULT_SETTINGS))


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    clean = clean_settings(settings)
    _write_json(SETTINGS_PATH, clean)
    return clean


def _lot_rule(board: str) -> tuple[int, int]:
    if board == "科创板":
        return 200, 1
    return 100, 100


def _lot_shares(symbol: str, name: str, quote_price: float, budget: float) -> tuple[int, str]:
    # Quote symbol is already sh/sz/bj-prefixed.
    code = symbol.lower()
    if code.startswith("sh688"):
        board = "科创板"
    elif code.startswith(("sz300", "sz301")):
        board = "创业板"
    elif code.startswith("bj"):
        board = "北交所"
    else:
        board = "主板"
    min_lot, step = _lot_rule(board)
    if quote_price <= 0 or budget <= 0 or budget < min_lot * quote_price:
        return 0, board
    shares = int(math.floor(budget / quote_price / step) * step)
    return (shares if shares >= min_lot else 0), board


def _serialize_position(row: pd.Series, tech: dict[str, Any]) -> dict[str, Any]:
    symbol = str(row["code"])
    code = symbol[-6:]
    price = _round(row["zxj"], 3)
    return {
        "asset_class": "stock",
        "symbol": symbol,
        "code": code,
        "name": str(row["name"]),
        "board": str(row["board"]),
        "price": price,
        "change": _round(row["zd"], 2),
        "change_pct": _round(row["zdf"], 2),
        "quant_score": _round(row["quant_score"], 1),
        "technical_score": _round(tech.get("technical_score"), 1),
        "final_score": _round((_f(row["quant_score"], 0) or 0) * 0.82 + (_f(tech.get("technical_score"), 0) or 0) * 0.18, 1),
        "quant_rank": int(row["quant_rank"]) if pd.notna(row.get("quant_rank")) else None,
        "factors": {k: _round(row[k], 1) for k in FACTOR_WEIGHTS},
        "raw": {
            "zdf_d5": _round(row["zdf_d5"], 2),
            "zdf_d10": _round(row["zdf_d10"], 2),
            "zdf_d20": _round(row["zdf_d20"], 2),
            "zdf_d60": _round(row["zdf_d60"], 2),
            "zdf_w52": _round(row["zdf_w52"], 2),
            "zdf_y": _round(row["zdf_y"], 2),
            "turnover_yi": _round(row["turnover_yi"], 2),
            "turnover_rate": _round(row["hsl"], 2),
            "volume_ratio": _round(row["lb"], 2),
            "amplitude": _round(row["zf"], 2),
            "speed": _round(row["speed"], 3),
            "main_net_wan": _round(row["main_net_wan"], 1),
            "main_net_rate_pct": _round(row["main_net_rate_pct"], 3),
            "main_net_5d_wan": _round(row["main_net_5d_wan"], 1),
            "main_net_5d_rate_pct": _round(row["main_net_5d_rate_pct"], 3),
            "pe_ttm": _round(row["pe_ttm"], 2),
            "pb": _round(row["pb"], 2),
            "total_cap_yi": _round(row["total_cap_yi"], 2),
            "float_cap_yi": _round(row["float_cap_yi"], 2),
        },
        "technicals": tech,
    }


def _block_reasons(item: dict[str, Any]) -> list[str]:
    t = item.get("technicals") or {}
    r = item.get("raw") or {}
    reasons: list[str] = []
    if (_f(t.get("technical_score"), 0) or 0) < 60:
        reasons.append("技术确认度不足（<60）")
    rsi = _f(t.get("rsi14"), 0) or 0
    if rsi < 45:
        reasons.append(f"RSI 偏弱（{rsi:.1f}）")
    if (_f(t.get("ma20_slope_5d_pct"), 0) or 0) <= 0:
        reasons.append("20日线斜率转弱")
    pe = _f(r.get("pe_ttm"))
    if pe is None or pe <= 0:
        reasons.append("亏损或 PE 为负")
    elif pe > 150:
        reasons.append(f"PE 过高（{pe:.1f}）")
    if (_f(r.get("main_net_wan"), 0) or 0) <= 0:
        reasons.append("当日主力资金净流出")
    if (_f(r.get("main_net_5d_wan"), 0) or 0) <= 0:
        reasons.append("5日主力资金未净流入")
    deep = item.get("deep") or {}
    flow = deep.get("order_flow") or {}
    if flow.get("available"):
        active = _f(flow.get("active_buy_ratio"))
        if active is not None and active < 0.43:
            reasons.append(f"主动买盘不足（{active * 100:.1f}%）")
        if flow.get("flow_divergence_bias") == -1:
            reasons.append("近5日价涨但主力资金净流出（顶背离）")
        if _f(flow.get("score"), 100.0) is not None and float(flow.get("score") or 100) < 40:
            reasons.append(f"订单流因子偏弱（{float(flow.get('score')):.1f}）")
    news = deep.get("news") or {}
    if news.get("severe_recent_count", 0) > 0:
        top = (news.get("severe_recent") or [{}])[0]
        reasons.append(f"近14日重大风险公告：{str(top.get('title') or '')[:28]}")
    return reasons


def _fmt_num(value: Any, digits: int = 2, *, sign: bool = False) -> str:
    """Format an optional numeric field without ever raising on missing intraday data."""

    num = _f(value)
    if num is None:
        return "—"
    return f"{num:+.{digits}f}" if sign else f"{num:.{digits}f}"


RISK_MODEL_VERSION = "v314-chip-context"
CHIP_RISK_NOTE = (
    "低位刚突破且筹码锁定：高获利盘更多反映持仓稳定，不按高位派发处理。"
    "连续大涨后的高位、筹码发散、底部筹码减少：获利盘与主力浮盈的兑现警示才更强。"
    "筹码分布由日换手与日内三角分布估算，不是真实账户持仓；权重为透明启发式、未单独回测，风险分是纪律提示，不是涨跌预测。"
)


def _clip01(value: Any) -> float:
    num = _f(value)
    return 0.0 if num is None else max(0.0, min(1.0, num))


def _chip_structure_metrics(chip: dict[str, Any], price: Any) -> tuple[float | None, float | None]:
    """Return (bottom-chip share, price position) and backfill them for display.

    Cached V3.13 items do not yet carry these two fields; deriving them from the
    saved chip distribution lets the new risk model run immediately after deploy
    without waiting for the next full refresh.
    """

    if not isinstance(chip, dict):
        return None, None
    bottom = _f(chip.get("bottom_chip_pct"))
    pos = _f(chip.get("price_position_pct"))
    dist = chip.get("distribution")
    if (bottom is None or pos is None) and isinstance(dist, list) and dist:
        pairs: list[tuple[float, float]] = []
        for point in dist:
            if not isinstance(point, dict):
                continue
            p, w = _f(point.get("price")), _f(point.get("weight_pct"))
            if p is None or w is None or w < 0:
                continue
            pairs.append((p, w))
        pairs.sort(key=lambda z: z[0])
        total = sum(w for _, w in pairs)
        if pairs and total > 0:
            def quantile(q: float) -> float:
                acc = 0.0
                for p, w in pairs:
                    acc += w
                    if acc / total >= q:
                        return p
                return pairs[-1][0]

            q05, q95 = quantile(0.05), quantile(0.95)
            cut = q05 + 0.35 * (q95 - q05)
            if bottom is None:
                bottom = sum(w for p, w in pairs if p <= cut) / total * 100.0
            price_num = _f(price)
            if pos is None and price_num is not None and pairs[-1][0] > pairs[0][0]:
                pos = (price_num - pairs[0][0]) / (pairs[-1][0] - pairs[0][0]) * 100.0
    if bottom is not None:
        chip["bottom_chip_pct"] = round(max(0.0, min(100.0, bottom)), 1)
    if pos is not None:
        chip["price_position_pct"] = round(max(-20.0, min(120.0, pos)), 1)
    return _f(chip.get("bottom_chip_pct")), _f(chip.get("price_position_pct"))


def _chip_overhang_risk(item: dict[str, Any]) -> dict[str, Any]:
    """Contextual profit-taking / chip-structure risk (0-100, heuristic).

    High ``profit_ratio_pct`` or ``main_cost_premium_pct`` is not automatically bad:
    a low breakout with concentrated chips can carry high paper profits safely.  The
    warning grows when price is extended AND chips are dispersed AND little bottom
    supply remains.  This is a risk-scoring/positioning aid, not a return forecast.
    """

    deep = item.get("deep") if isinstance(item.get("deep"), dict) else {}
    chip = deep.get("chip") if isinstance(deep.get("chip"), dict) else {}
    t = item.get("technicals") if isinstance(item.get("technicals"), dict) else {}
    r = item.get("raw") if isinstance(item.get("raw"), dict) else {}
    empty = {
        "version": RISK_MODEL_VERSION,
        "available": False,
        "score": None,
        "level": "low",
        "label": "筹码数据不足",
        "flag": "",
        "context": "unavailable",
        "reasons": ["缺少筹码分布/成本数据，暂不计算筹码结构风险。"],
        "note": CHIP_RISK_NOTE,
        "metrics": {},
    }
    if not chip or chip.get("available") is False:
        return empty
    bottom, price_pos = _chip_structure_metrics(chip, item.get("price"))
    profit = _f(chip.get("profit_ratio_pct"))
    prem = _f(chip.get("main_cost_premium_pct"))
    conc = _f(chip.get("concentration90_width_pct"))
    if profit is None and prem is None and conc is None and bottom is None:
        return empty
    ret5 = _f(r.get("zdf_d5")) or 0.0
    ret20 = _f(r.get("zdf_d20")) or 0.0
    ext = _f(t.get("extension_ma20_pct")) or 0.0
    chg = _f(item.get("change_pct"))
    if chg is None:
        chg = _f(r.get("zdf")) or 0.0
    price_pos_est = price_pos if price_pos is not None else max(0.0, min(100.0, 50.0 + ext))
    profit_p = _clip01((profit - 80.0) / 20.0) if profit is not None else 0.0
    cost_p = _clip01((prem - 10.0) / 30.0) if prem is not None else 0.0
    pos = _clip01(
        0.35 * _clip01((ext - 5.0) / 25.0)
        + 0.25 * _clip01((ret20 - 15.0) / 60.0)
        + 0.20 * _clip01((ret5 - 10.0) / 20.0)
        + 0.20 * _clip01((price_pos_est - 50.0) / 50.0)
    )
    disp = _clip01((conc - 18.0) / 35.0) if conc is not None else 0.35
    bottom_risk = _clip01((35.0 - bottom) / 25.0) if bottom is not None else 0.35
    fragility = _clip01(0.55 * pos + 0.25 * disp + 0.20 * bottom_risk)
    score = round(100.0 * _clip01(
        0.28 * profit_p
        + 0.20 * cost_p
        + 0.32 * fragility * max(profit_p, 0.5)
        + 0.20 * fragility
    ), 1)
    if score >= 65.0:
        level = "high"
    elif score >= 40.0:
        level = "moderate"
    else:
        level = "low"
    pos_label = "低位" if pos < 0.35 else ("中位" if pos < 0.60 else "高位")
    disp_label = "集中" if (conc is not None and conc <= 25.0) else ("发散" if (conc is not None and conc > 40.0) else "适中")
    bottom_label = "—" if bottom is None else ("充足" if bottom >= 35.0 else ("偏低" if bottom >= 20.0 else "少"))
    locked = (conc is not None and conc <= 32.0) or (bottom is not None and bottom >= 25.0)
    if level == "low" and profit is not None and profit >= 85.0 and pos < 0.50 and locked:
        context = "low_locked_high_profit"
    elif level == "high":
        context = "high_overhang"
    elif level == "moderate":
        context = "moderate_overhang"
    else:
        context = "normal"
    if level == "high":
        label = "高位获利回吐风险" if pos >= 0.60 else "获利回吐风险偏高"
    elif level == "moderate":
        label = "获利盘偏重"
    elif context == "low_locked_high_profit":
        label = "低位高获利·筹码锁定"
    else:
        label = "筹码结构尚可"
    bits: list[str] = []
    if profit is not None:
        bits.append(f"获利盘{profit:.0f}%")
    if bottom is not None:
        bits.append(f"底部筹码{bottom:.0f}%")
    if conc is not None:
        bits.append(f"宽度{conc:.0f}%")
    if prem is not None and prem >= 25.0:
        bits.append(f"主力浮盈{prem:.0f}%")
    flag = f"{label}：" + " · ".join(bits[:4]) if level in {"high", "moderate"} and bits else ""
    pos_line = (
        f"位置偏高：现价处于近160日区间 {price_pos_est:.0f}% 附近，较MA20 {ext:+.1f}%，20日 {ret20:+.1f}%，5日 {ret5:+.1f}%。"
        if pos >= 0.60 else
        f"位置较低：现价处于近160日区间 {price_pos_est:.0f}% 附近，较MA20 {ext:+.1f}%，20日 {ret20:+.1f}%，尚非连续大涨后的高位。"
        if pos < 0.35 else
        f"位置居中：现价处于近160日区间 {price_pos_est:.0f}% 附近，较MA20 {ext:+.1f}%，20日 {ret20:+.1f}%。"
    )
    reasons = [pos_line]
    chip_bits = []
    if profit is not None:
        chip_bits.append(f"获利盘 {profit:.1f}%")
    if conc is not None:
        chip_bits.append(f"90%筹码宽度 {conc:.1f}%（{disp_label}）")
    if bottom is not None:
        chip_bits.append(f"底部筹码 {bottom:.1f}%（{bottom_label}）")
    if chip_bits:
        reasons.append("筹码结构：" + "，".join(chip_bits) + "。")
    if prem is not None:
        cushion = "主力浮盈较厚" if prem >= 25.0 else ("主力有一定浮盈" if prem >= 10.0 else "主力成本附近")
        reasons.append(f"现价较主力成本估算 {prem:+.1f}%，{cushion}。")
    if context == "low_locked_high_profit":
        reasons.append("低位/刚突破且筹码较锁定：高获利盘更多是持仓稳定，暂不按高位派发处理。")
    elif level == "high":
        reasons.append("位置偏高、筹码分散且底部筹码减少时，获利盘集中兑现的警示更强。")
    elif level == "moderate":
        reasons.append("已有一定获利回吐压力，但尚未形成高位、发散、底部筹码减少同时出现的极端结构。")
    else:
        reasons.append("当前获利盘/主力浮盈未与高位、发散筹码形成强共振，风险相对有限。")
    return {
        "version": RISK_MODEL_VERSION,
        "available": True,
        "score": score,
        "level": level,
        "label": label,
        "flag": flag,
        "context": context,
        "reasons": reasons,
        "note": CHIP_RISK_NOTE,
        "metrics": {
            "profit_ratio_pct": profit,
            "main_cost_premium_pct": prem,
            "concentration90_width_pct": conc,
            "bottom_chip_pct": bottom,
            "price_position_pct": round(price_pos_est, 1),
            "position_score": round(pos, 3),
            "dispersion_score": round(disp, 3),
            "bottom_risk": round(bottom_risk, 3),
            "fragility": round(fragility, 3),
            "ret5": ret5,
            "ret20": ret20,
            "extension_ma20_pct": ext,
            "change_pct": chg,
        },
    }


def _risk_flags(item: dict[str, Any], chip_risk: dict[str, Any] | None = None) -> list[str]:
    """Compact, context-aware risk tags (one momentum line + one chip line)."""

    t = item.get("technicals") or {}
    r = item.get("raw") or {}
    ret5 = _f(r.get("zdf_d5")) or 0.0
    rsi = _f(t.get("rsi14")) or 0.0
    chg = _f(item.get("change_pct"))
    if chg is None:
        chg = _f(r.get("zdf")) or 0.0
    parts: list[str] = []
    if ret5 >= 15.0:
        parts.append(f"5日 +{ret5:.1f}%")
    if rsi >= 70.0:
        parts.append(f"RSI {rsi:.0f}")
    if chg >= 7.0:
        parts.append(f"今日 +{chg:.1f}%")
    flags: list[str] = []
    if parts:
        flags.append("短线急涨：" + " / ".join(parts))
    chip_risk = chip_risk or _chip_overhang_risk(item)
    if chip_risk.get("available") and chip_risk.get("flag"):
        flags.append(str(chip_risk["flag"]))
    return flags


def _risk_penalty(item: dict[str, Any], chip_risk: dict[str, Any] | None = None) -> float:
    """Soft deduction: momentum 0-2 points + chip-overhang 0-2 points, capped at 3."""

    t = item.get("technicals") or {}
    r = item.get("raw") or {}
    ret5 = _f(r.get("zdf_d5")) or 0.0
    rsi = _f(t.get("rsi14")) or 0.0
    chg = _f(item.get("change_pct"))
    if chg is None:
        chg = _f(r.get("zdf")) or 0.0
    momentum = 0
    if ret5 >= 15.0 or rsi >= 70.0 or chg >= 7.0:
        momentum = 1
    if ret5 >= 20.0 or rsi >= 80.0 or chg >= 9.5:
        momentum = 2
    chip_risk = chip_risk or _chip_overhang_risk(item)
    chip_points = {"high": 2, "moderate": 1}.get(str(chip_risk.get("level") or "low"), 0)
    return float(min(3, momentum + chip_points))


def _overheat_risk(item: dict[str, Any]) -> tuple[float, list[str], bool]:
    """Risk *soft* penalty for the swing model (V3.14 contextual chip model).

    The raw ``final_score`` stays a pure weighted deep score; ranking / action plan use
    ``action_score = final_score - risk_penalty`` (soft ranking only).

    V3.8 research found that simple "overheated" signals were not reliably negative next
    day; the negative-expectancy behaviour was chasing a large opening gap.  V3.14 adds
    a contextual chip-overhang score: low breakout + locked chips + high paper profit is
    treated differently from an extended run with dispersed chips and little bottom
    support.  The 3rd return value is kept for signature compatibility and is always
    False (never a hard block).
    """

    chip_risk = _chip_overhang_risk(item)
    flags = _risk_flags(item, chip_risk)
    return _risk_penalty(item, chip_risk), flags, False


def _overheat_level(item: dict[str, Any], penalty: float, flags: list[str]) -> tuple[str, float]:
    """Risk level + suggested position multiplier (1.0 normal/watch, 0.5 high)."""

    chip_risk = _chip_overhang_risk(item)
    t = item.get("technicals") or {}
    r = item.get("raw") or {}
    ret5 = _f(r.get("zdf_d5")) or 0.0
    rsi = _f(t.get("rsi14")) or 0.0
    chg = _f(item.get("change_pct"))
    if chg is None:
        chg = _f(r.get("zdf")) or 0.0
    extreme = rsi >= 80.0 or ret5 >= 20.0 or chg >= 9.5
    if chip_risk.get("level") == "high" or extreme or penalty >= 3.0:
        return "high", 0.5
    if flags or penalty > 0:
        return "watch", 1.0
    return "normal", 1.0


def _entry_note(risk_level: str, chip_risk: dict[str, Any]) -> str:
    return (
        "短线急涨与筹码结构只做风险提示与执行分降权，不硬性拦截；次日开盘涨停/一字无法买入。"
        "高开>7%历史赔率偏负，默认谨慎/放弃，不是强制禁令；5%–7%可减仓观察。"
        "若仍参与追高，应自行重算仓位与止损（系统不自动下单）。"
    )


def _apply_overheat_fields(item: dict[str, Any]) -> dict[str, Any]:
    """Recompute the complete V3.14 risk/action fields for one advanced item."""

    chip_risk = _chip_overhang_risk(item)
    item["chip_risk"] = chip_risk
    flags = _risk_flags(item, chip_risk)
    penalty = _risk_penalty(item, chip_risk)
    item["overheat_penalty"] = penalty
    item["risk_flags"] = flags
    raw_final = _f(item.get("final_score")) or 0.0
    item["action_score"] = round(max(0.0, raw_final - penalty), 1)
    risk_level, pos_mult = _overheat_level(item, penalty, flags)
    item["risk_level"] = risk_level
    item["position_multiplier"] = pos_mult
    blocks = _block_reasons(item)
    item["execution_ok"] = len(blocks) == 0
    item["block_reasons"] = blocks
    item["entry_note"] = _entry_note(risk_level, chip_risk) if (flags or risk_level != "normal") else ""
    grade_score = item["action_score"]
    item["signal_grade"] = "S" if grade_score >= 85 else ("A" if grade_score >= 80 else ("B" if grade_score >= 70 else "C"))
    item["risk_model_version"] = RISK_MODEL_VERSION
    return item


def _strategy_reasons(item: dict[str, Any]) -> list[str]:
    t, r, f = item.get("technicals") or {}, item.get("raw") or {}, item.get("factors") or {}
    reasons: list[str] = []
    if (_f(r.get("main_net_wan"), 0) or 0) > 0:
        reasons.append(f"当日主力净流入 {(_f(r.get('main_net_wan'), 0) or 0) / 10000:.2f} 亿元，占成交额 {_f(r.get('main_net_rate_pct'), 0):.2f}%。")
    if (_f(r.get("main_net_5d_wan"), 0) or 0) > 0:
        reasons.append(f"5日主力累计净流入 {(_f(r.get('main_net_5d_wan'), 0) or 0) / 10000:.2f} 亿元，资金有持续性。")
    if (_f(r.get("zdf_d5"), 0) or 0) > 0 and (_f(r.get("zdf_d20"), 0) or 0) > 0:
        reasons.append(f"5日/20日涨幅 {_fmt_num(r.get('zdf_d5'), 1)}% / {_fmt_num(r.get('zdf_d20'), 1)}%，短中期动量同向。")
    if (_f(f.get("volume"), 0) or 0) >= 75 and (_f(f.get("flow"), 0) or 0) >= 75:
        reasons.append("量价与资金流因子同时处于全市场前列。")
    align = t.get("ma_alignment")
    if align:
        reasons.append(f"均线结构：{align}；MACD DIF {t.get('macd_dif')} / DEA {t.get('macd_dea')}，RSI {t.get('rsi14')}（{t.get('rsi_state')}）。")
    if (_f(r.get("turnover_yi"), 0) or 0) >= 2:
        reasons.append(f"成交额 {_fmt_num(r.get('turnover_yi'), 1)} 亿元，量比 {_fmt_num(r.get('volume_ratio'), 2)}，换手 {_fmt_num(r.get('turnover_rate'), 2)}%，小资金进出流动性充足。")
    deep = item.get("deep") or {}
    flow = deep.get("order_flow") or {}
    chip = deep.get("chip") or {}
    news = deep.get("news") or {}
    if flow.get("available"):
        active = _f(flow.get("active_buy_ratio"))
        if active is not None:
            reasons.append(f"订单流：主动买盘占比 {active * 100:.1f}%（外盘 {int(_f(flow.get('outer_volume'), 0) or 0):,} / 内盘 {int(_f(flow.get('inner_volume'), 0) or 0):,}），五档买卖盘差 {float(_f(flow.get('queue_imbalance'), 0) or 0) * 100:+.1f}%。")
        if flow.get("multi_tier_available"):
            latest = flow.get("latest") or {}
            w5 = flow.get("window5") or {}
            reasons.append(f"新浪四档资金流：当日超大单 {float(latest.get('super_large_net_wan') or 0) / 10000:+.2f} 亿、大单 {float(latest.get('large_net_wan') or 0) / 10000:+.2f} 亿；5日超大单累计 {float(w5.get('super_large_net_wan') or 0) / 10000:+.2f} 亿，主力净流入天数 {w5.get('main_positive_days')}/{w5.get('days')}。")
        if flow.get("flow_divergence"):
            reasons.append(f"资金与价格：{flow.get('flow_divergence')}；主力连续净流入 {flow.get('main_inflow_streak', 0)} 日。")
    if chip.get("available"):
        reasons.append(f"主力成本估算 ¥{_fmt_num(chip.get('main_cost_estimate'))}（{chip.get('main_cost_method') or '—'}），现价偏离 {_fmt_num(chip.get('main_cost_premium_pct'), 2, sign=True)}%；筹码平均成本 ¥{_fmt_num(chip.get('chip_avg_cost'))}，获利盘 {chip.get('profit_ratio_pct') if chip.get('profit_ratio_pct') is not None else '—'}%，90%筹码宽度 {chip.get('concentration90_width_pct') if chip.get('concentration90_width_pct') is not None else '—'}%。")
        if chip.get("super_avg_cost") is not None:
            reasons.append(f"大单盈利结构（20日正净流入加权）：超大单平均成本 ¥{_fmt_num(chip.get('super_avg_cost'))}、平均浮盈 {_fmt_num(chip.get('super_avg_profit_pct'), 2, sign=True)}%、每股浮盈 ¥{_fmt_num(chip.get('super_avg_pnl_per_share'), 2, sign=True)}、估算浮盈 {_fmt_num(chip.get('super_float_pnl_wan'), 0, sign=True)} 万元；大单平均成本 ¥{_fmt_num(chip.get('large_avg_cost'))}、平均浮盈 {_fmt_num(chip.get('large_avg_profit_pct'), 2, sign=True)}%、估算浮盈 {_fmt_num(chip.get('large_float_pnl_wan'), 0, sign=True)} 万元；主力平均流入/流出比 {chip.get('main_inflow_outflow_ratio') if chip.get('main_inflow_outflow_ratio') is not None else '—'}，大单盈利因子 {chip.get('smart_money_score') if chip.get('smart_money_score') is not None else '—'}。")
        heat = chip.get("heatmap") or {}
        if heat.get("available"):
            reasons.append(f"近{heat.get('session_count')}日分钟成交量热力：成交密集峰(POC) ¥{_fmt_num(heat.get('poc_price'))}，70%价值区 ¥{_fmt_num(heat.get('value_area_low'))}–¥{_fmt_num(heat.get('value_area_high'))}。")
    if news.get("positive_count", 0) or news.get("analyst_rating"):
        parts = []
        if news.get("positive_count"):
            parts.append(f"近期正面新闻/公告 {news.get('positive_count')} 条")
        if news.get("analyst_rating"):
            parts.append(f"最新研报评级「{news.get('analyst_rating')}」（{news.get('analyst_institution') or '机构'}，{news.get('analyst_date') or '—'}）")
        reasons.append("事件情绪：" + "；".join(parts) + "。")
    return reasons


def _size_plan(
    item: dict[str, Any],
    settings: dict[str, Any],
    multiplier: float,
    *,
    remaining_exposure: float | None = None,
) -> dict[str, Any] | None:
    """ATR stop + fixed fractional risk position sizing, throttled by regime."""

    t = item.get("technicals") or {}
    price = _f(item.get("price"))
    atr = _f(t.get("atr14"))
    atr_pct = _f(t.get("atr_pct"))
    if not price or price <= 0 or not atr or atr <= 0 or not atr_pct:
        return None
    capital = float(settings["capital"])
    risk_budget_full = capital * float(settings["risk_per_trade_pct"]) / 100.0
    risk_budget_effective = risk_budget_full * multiplier
    position_cap_effective = capital * float(settings["max_position_pct"]) / 100.0 * multiplier
    total_exposure_cap = capital * float(settings.get("max_exposure_pct", MAX_RISK_MARKET_EXPOSURE_PCT)) / 100.0
    if remaining_exposure is not None:
        position_cap_effective = min(position_cap_effective, max(0.0, remaining_exposure))
    total_exposure_cap_effective = total_exposure_cap * multiplier

    stop_distance_pct = float(np.clip(atr_pct * ATR_STOP_MULTIPLE, MIN_STOP_PCT, MAX_STOP_PCT))
    # Enter on strength confirmation but never chase beyond 2% above snapshot.
    entry_high = round(price * (1.0 + MAX_CHASE_PCT / 100.0), 2)
    entry_low = round(max(price * 0.985, price - 0.5 * atr), 2)
    stop_price = round(entry_high * (1.0 - stop_distance_pct / 100.0), 2)
    risk_per_share = max(0.01, entry_high - stop_price)
    target_price = round(entry_high + float(settings["reward_risk_ratio"]) * risk_per_share, 2)
    shares_raw = min(position_cap_effective / entry_high, risk_budget_effective / risk_per_share)
    shares, board = _lot_shares(item["symbol"], item["name"], entry_high, shares_raw * entry_high)
    # shares = floor(min(position cap / entry, risk budget / risk per share) / step) * step
    min_lot, step = _lot_rule(board)
    raw_shares = int(math.floor(min(shares_raw, (remaining_exposure if remaining_exposure is not None else total_exposure_cap_effective) / entry_high) / step) * step)
    shares = raw_shares if raw_shares >= min_lot else 0
    amount = round(shares * entry_high, 2)
    max_loss = round(shares * risk_per_share, 2)
    potential_reward = round(shares * (target_price - entry_high), 2)
    return {
        "entry_low": round(entry_low, 2),
        "entry_high": round(entry_high, 2),
        "reference_price": round(price, 3),
        "max_chase_pct": MAX_CHASE_PCT,
        "stop_loss": round(stop_price, 2),
        "stop_distance_pct": round(stop_distance_pct, 2),
        "target_price": round(target_price, 2),
        "target_return_pct": round((target_price / entry_high - 1.0) * 100.0, 2),
        "reward_risk_ratio": float(settings["reward_risk_ratio"]),
        "shares": shares,
        "lot_size": min_lot,
        "lot_step": step,
        "estimated_amount": amount,
        "max_loss": max_loss,
        "potential_reward": potential_reward,
        "position_weight_pct": round(amount / capital * 100.0, 2),
        "max_loss_pct_of_capital": round(max_loss / capital * 100.0, 3),
        "effective_risk_budget": round(risk_budget_effective, 2),
        "effective_position_cap": round(position_cap_effective, 2),
        "atr14": round(atr, 3),
        "atr_pct": round(atr_pct, 2),
        "holding_period": "3–10 个交易日",
        "execution_note": (
            f"参考价 ¥{price:.2f}；计划区间 ¥{entry_low:.2f}–¥{entry_high:.2f}，高于 ¥{entry_high:.2f} 默认不追入；若自行参与，需重算仓位与止损。"
            f"若开盘直接跌破 ¥{stop_price:.2f} 或市场继续放量下杀，不逆势硬接。"
        ),
        "exit_rules": [
            f"止损：有效跌破 ¥{stop_price:.2f} 离场，不补仓摊低成本；单笔最大亏损约 ¥{max_loss:,.0f}。",
            f"止盈：到达 ¥{target_price:.2f} 附近先减仓 ≥50%；剩余仓位用移动止损保护利润。",
            "时间止损：持有 5 个交易日仍未创阶段新高，或综合分跌出前列，减仓/退出。",
            "事件止损：业绩预告不及预期、监管问询、重要股东减持等事件出现时立即重估。",
        ],
    }


class QuantService:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._auto_lock = threading.Lock()
        self.cache: dict[str, Any] | None = None
        self.last_error: str | None = None
        self.refresh_count = 0
        self.last_refresh_finished = 0.0
        self._auto_refresh_last = 0.0
        self._refreshing = False
        if MARKET_CACHE_PATH.exists():
            cached = _read_json(MARKET_CACHE_PATH)
            if cached and cached.get("schema") == 4:
                # Older caches used "next weekday" and may say next_session=2027-01-01
                # (New Year's Day).  Normalize on load so stale on-disk caches do not
                # display a holiday as the next session until the next market refresh.
                meta = cached.get("meta")
                if isinstance(meta, dict):
                    ns = str(meta.get("next_session") or "")
                    if ns and not is_trading_day(ns):
                        meta["next_session"] = next_trading_day(ns)
                self.cache = cached

    # ---------------- Refresh pipeline ----------------
    def refresh(self, *, force: bool = False) -> dict[str, Any]:
        with self.lock:
            if not force and self.cache is not None:
                age = 0.0
                try:
                    age = (now_cn() - datetime.fromisoformat(self.cache["meta"]["fetched_at"])).total_seconds()
                except (KeyError, ValueError):
                    age = 1e9
                if age < 20:
                    return self.cache
            # Cooldown: multiple devices/users pressing "refresh" at the same time should not
            # trigger repeated full network refreshes. Reuse a snapshot finished moments ago.
            if force and self.cache is not None and (time.time() - getattr(self, "last_refresh_finished", 0.0)) < 8.0:
                LOG.info("refresh skipped: recent snapshot %.1fs ago", time.time() - self.last_refresh_finished)
                return self.cache
            started = time.time()
            self._refreshing = True
            try:
                # A-share snapshot and exchange-fund universe are independent; fetch in parallel.
                with cf.ThreadPoolExecutor(max_workers=2) as boot_pool:
                    f_snapshot = boot_pool.submit(fetch_full_snapshot)
                    # Fund universe changes slowly; reuse the disk cache for up to 10 minutes so
                    # repeated refreshes don't refetch 2,200+ fund quotes every time.
                    f_funds = boot_pool.submit(
                        lambda: fund_engine.load_cached_funds(max_age_sec=600.0) or fund_engine.fetch_fund_universe()
                    )
                    raw, meta = f_snapshot.result()
                    try:
                        fund_universe = f_funds.result()
                    except Exception as exc:  # noqa: BLE001
                        LOG.warning("fund universe refresh failed, trying cache: %s", exc)
                        fund_universe = fund_engine.load_cached_funds()
                LOG.info("refresh stage snapshot+funds: %.1fs", time.time() - started)
                df_scored = score_market(prepare_market(raw))
                breadth = breadth_from_market(df_scored)
                eligible = df_scored[df_scored["eligible"]].nlargest(PRESHORTLIST_N, "quant_score").copy()
                fund_candidates = [x for x in fund_universe if x.get("eligible")][:20]
                fund_symbols = [x["symbol"] for x in fund_candidates]
                # Extra histories for the 1–3 day short-term watchlist (pre-ranked from the snapshot).
                short_symbols = short_term_engine.preselect_symbols(df_scored, 35)
                symbols = list(dict.fromkeys(eligible["code"].tolist() + fund_symbols + short_symbols))

                def fetch_hist(symbol: str):
                    try:
                        # Intraday bars stay fresh within 5 minutes, so repeated manual refreshes
                        # reuse the disk cache instead of refetching ~130 symbols each time.
                        return symbol, extract_history(get_kline(symbol, days=KLINE_DAYS, max_age_sec=1800))
                    except Exception as exc:  # noqa: BLE001
                        LOG.warning("history unavailable %s: %s", symbol, exc)
                        return symbol, None

                histories: dict[str, pd.DataFrame | None] = {}
                with cf.ThreadPoolExecutor(max_workers=24) as pool:
                    for symbol, frame in pool.map(fetch_hist, symbols):
                        histories[symbol] = frame
                LOG.info("refresh stage klines(%d): %.1fs", len(symbols), time.time() - started)
                advanced: list[dict[str, Any]] = []
                for _, row in eligible.iterrows():
                    frame = histories.get(str(row["code"]))
                    tech = compute_technicals(frame) if frame is not None and not frame.empty else None
                    if not tech:
                        continue
                    item = _serialize_position(row, tech)
                    advanced.append(item)
                # ---------- Stage 2: deep factors (order flow, chips/cost, volume heatmap, news sentiment) ----------
                clean_histories = {k: v for k, v in histories.items() if v is not None and not v.empty}
                last_date = max(
                    (str(f["date"].iloc[-1]) for f in clean_histories.values() if f is not None and not f.empty and "date" in f.columns),
                    default="",
                )
                now0 = now_cn()
                if is_trading_day(now0.date()) and now0.hour >= 9:
                    sentiment_date = now0.strftime("%Y%m%d")
                else:
                    sentiment_date = (last_date or now0.date().isoformat()).replace("-", "")

                def _fetch_sentiment() -> dict[str, Any]:
                    try:
                        st = deep_engine.get_market_sentiment(sentiment_date)
                        if not st.get("available") and last_date and last_date.replace("-", "") != sentiment_date:
                            st = deep_engine.get_market_sentiment(last_date.replace("-", ""))
                        return st
                    except Exception as exc:  # noqa: BLE001
                        LOG.warning("market micro-sentiment unavailable: %s", exc)
                        return {"available": False}

                # Deep enrichment, fund deep, indices and limit-up sentiment are independent:
                # run the latter three concurrently with the A-share deep stage.
                aux_pool = cf.ThreadPoolExecutor(max_workers=3, thread_name_prefix="qd-aux")
                f_fund_deep = aux_pool.submit(fund_engine.enrich_fund_items, fund_candidates, clean_histories)
                f_indices = aux_pool.submit(fetch_index_snapshot)
                f_sentiment = aux_pool.submit(_fetch_sentiment)
                advanced = deep_engine.enrich_shortlist(advanced, clean_histories, max_workers=16, warm_budget=1.2, minute_budget=8.0)
                LOG.info("refresh stage ashare-deep: %.1fs", time.time() - started)
                for item in advanced:
                    _apply_overheat_fields(item)
                    item["strategy_reasons"] = _strategy_reasons(item)
                advanced.sort(key=lambda x: (-(x.get("action_score") or 0), -(x.get("final_score") or 0), x["code"]))
                # Give the final ranking an explicit ordinal.
                for i, item in enumerate(advanced, start=1):
                    item["final_rank"] = i
                scores_map = {x["symbol"]: x for x in advanced}
                # ---------- Exchange-traded fund sleeve (independent model, never mixed into A-share action plan) ----------
                try:
                    fund_advanced = f_fund_deep.result()
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("fund deep enrichment failed: %s", exc)
                    fund_advanced = []
                LOG.info("refresh stage fund-deep: %.1fs", time.time() - started)
                try:
                    indices = f_indices.result()
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("index snapshot unavailable: %s", exc)
                    indices = []
                try:
                    sentiment_extra = f_sentiment.result()
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("market micro-sentiment unavailable: %s", exc)
                    sentiment_extra = {"available": False}
                aux_pool.shutdown(wait=True)
                LOG.info("refresh stage aux(indices/sentiment/fund): %.1fs", time.time() - started)
                if sentiment_extra.get("available"):
                    breadth = deep_engine.apply_market_sentiment(breadth, sentiment_extra)
                short_today = now0.date().isoformat() if (is_trading_day(now0.date()) and now0.hour >= 9) else (last_date or now0.date().isoformat())
                try:
                    short_term_data = short_term_engine.build_short_term(df_scored, clean_histories, sentiment_extra, today=short_today)
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("short-term watchlist unavailable: %s", exc)
                    short_term_data = {"meta": {"model": short_term_engine.SHORT_MODEL_NAME, "generated_at": iso_now(), "trade_date": short_today, "disclaimer": short_term_engine.SHORT_DISCLAIMER, "error": f"{type(exc).__name__}: {exc}", "zt_stats": {}, "first_board_backtest": short_term_engine.FIRST_BOARD_STUDY}, "limit_up": [], "momentum": []}
                LOG.info("refresh stage short-term: %.1fs", time.time() - started)
                fund_map = {x["symbol"]: x for x in fund_advanced}
                for f in fund_universe:
                    d = fund_map.get(f["symbol"])
                    if d:
                        f["final_score"] = d.get("final_score")
                        f["technical_score"] = d.get("technical_score")
                        f["order_flow_score"] = d.get("order_flow_score")
                        f["chip_score"] = d.get("chip_score")
                        f["execution_ok"] = True
                        f["strategy_reasons"] = d.get("strategy_reasons") or []

                universe: list[dict[str, Any]] = []
                for _, row in df_scored.iterrows():
                    sym = str(row["code"])
                    top_detail = scores_map.get(sym)
                    rank_raw = row.get("quant_rank")
                    raw_public = {
                        "zdf_d5": _round(row["zdf_d5"], 2),
                        "zdf_d10": _round(row["zdf_d10"], 2),
                        "zdf_d20": _round(row["zdf_d20"], 2),
                        "zdf_d60": _round(row["zdf_d60"], 2),
                        "zdf_w52": _round(row["zdf_w52"], 2),
                        "zdf_y": _round(row["zdf_y"], 2),
                        "turnover_yi": _round(row["turnover_yi"], 2),
                        "turnover_rate": _round(row["hsl"], 2),
                        "volume_ratio": _round(row["lb"], 2),
                        "amplitude": _round(row["zf"], 2),
                        "speed": _round(row["speed"], 3),
                        "main_net_wan": _round(row["main_net_wan"], 1),
                        "main_net_rate_pct": _round(row["main_net_rate_pct"], 3),
                        "main_net_5d_wan": _round(row["main_net_5d_wan"], 1),
                        "main_net_5d_rate_pct": _round(row["main_net_5d_rate_pct"], 3),
                        "pe_ttm": _round(row["pe_ttm"], 2),
                        "pb": _round(row["pb"], 2),
                        "total_cap_yi": _round(row["total_cap_yi"], 2),
                        "float_cap_yi": _round(row["float_cap_yi"], 2),
                    }
                    universe.append(
                        {
                            "asset_class": "stock",
                            "symbol": sym,
                            "code": sym[-6:],
                            "name": str(row["name"]),
                            "board": str(row["board"]),
                            "price": _round(row["zxj"], 2),
                            "change_pct": _round(row["zdf"], 2),
                            "turnover_yi": _round(row["turnover_yi"], 2),
                            "turnover_rate": _round(row["hsl"], 2),
                            "volume_ratio": _round(row["lb"], 2),
                            "pe_ttm": _round(row["pe_ttm"], 1),
                            "pb": _round(row["pb"], 2),
                            "main_net_wan": _round(row["main_net_wan"], 1),
                            "raw": raw_public if bool(row["eligible"]) else {},
                            "quant_score": _round(row["quant_score"], 1),
                            "quant_rank": int(rank_raw) if pd.notna(rank_raw) else None,
                            "eligible": bool(row["eligible"]),
                            "reason": str(row["status_reason"]),
                            "final_score": top_detail["final_score"] if top_detail else None,
                            "technical_score": top_detail["technical_score"] if top_detail else None,
                            "execution_ok": bool(top_detail["execution_ok"]) if top_detail else False,
                            "blocked_count": len(top_detail["block_reasons"]) if top_detail else None,
                            "factors": {k: (_round(row[k], 1) if pd.notna(row[k]) else None) for k in FACTOR_WEIGHTS},
                        }
                    )
                universe.extend(fund_universe)
                universe.sort(key=lambda x: (-(x["quant_score"] if x["quant_score"] is not None else -1), x["code"]))
                LOG.info("refresh stage universe: %.1fs", time.time() - started)
                now = now_cn()
                # If a session is still running or has not opened yet, the plan is
                # for today; after the close (or on a weekend/holiday) it is the next
                # *trading* session.  2027-01-01 is a Friday holiday, so the
                # after-close snapshot on 2026-12-31 points to 2027-01-04.
                if is_trading_day(now.date()) and now.hour < 15:
                    next_session = now.date().isoformat()
                else:
                    next_session = next_trading_day(now.date())
                try:
                    high_board_data = high_board_engine.public_status(
                        high_board_engine.update_from_market(universe, short_term_data)
                    )
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("high_board update skipped: %s", exc)
                    high_board_data = {}
                try:
                    limitup_watch_data = limitup_watch_engine.public_snapshot(universe, short_term_data)
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("limitup watch skipped: %s", exc)
                    limitup_watch_data = limitup_watch_engine.public_snapshot([], short_term_data)
                    limitup_watch_data["error"] = f"{type(exc).__name__}: {exc}"
                cache = {
                    "schema": 4,
                    "version": __version__,
                    "meta": {
                        **meta,
                        "updated_at": iso_now(),
                        "elapsed_seconds": round(time.time() - started, 2),
                        "stock_count": int(len(df_scored)),
                        "fund_count": int(len(fund_universe)),
                        "universe_count": int(len(universe)),
                        "stock_eligible_count": int(df_scored["eligible"].sum()),
                        "fund_eligible_count": int(sum(1 for x in fund_universe if x.get("eligible"))),
                        "eligible_count": int(df_scored["eligible"].sum()) + int(sum(1 for x in fund_universe if x.get("eligible"))),
                        "technical_shortlist": len(advanced),
                        "fund_shortlist": len(fund_advanced),
                        "deep_enriched": sum(1 for x in advanced if x.get("deep")),
                        "next_session": next_session,
                        "strategy_name": STRATEGY_NAME,
                        "strategy_logic": STRATEGY_LOGIC,
                        "deep_weights": DEEP_WEIGHTS,
                        "deep_labels": DEEP_LABELS,
                        "scoring_note": SCORING_NOTE,
                    },
                    "breadth": breadth,
                    "indices": indices,
                    "advanced": advanced,
                    "fund_advanced": fund_advanced,
                    "short_term": short_term_data,
                    "high_board": high_board_data,
                    "limitup_watch": limitup_watch_data,
                    "fund_model": {
                        "name": "场内基金动量/流动性/盘口轮动",
                        "weights": fund_engine.FUND_FINAL_WEIGHTS,
                        "base_weights": {"momentum": 30, "trend": 25, "volume": 20, "flow": 15, "volatility": 10},
                        "note": "ETF/LOF/REITs独立模型：不含PE/PB、个股主力四档与个股新闻情绪；不进入A股执行计划或自动交易候选。",
                    },
                    "universe": universe,
                }
                self.cache = cache
                self.last_error = None
                self.refresh_count += 1
                self.last_refresh_finished = time.time()
                _write_json(MARKET_CACHE_PATH, cache)
                LOG.info("Market snapshot updated: %s A-shares + %s funds, %s advanced + %s fund shortlist; %.1fs", len(df_scored), len(fund_universe), len(advanced), len(fund_advanced), time.time() - started)
                return cache
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"{type(exc).__name__}: {exc}"
                LOG.exception("Market refresh failed")
                if self.cache is not None:
                    return self.cache
                raise QuantServiceError(f"全市场行情初始化失败：{exc}") from exc
            finally:
                self._refreshing = False

    def ensure_cache(self) -> dict[str, Any]:
        if self.cache is None:
            return self.refresh(force=True)
        return self.cache

    # ---------------- V3.9: auto refresh + lightweight polling ----------------
    def is_refreshing(self) -> bool:
        return bool(self._refreshing)

    def maybe_auto_refresh(self) -> bool:
        """Kick off a background refresh if the snapshot is stale (never blocks the request)."""

        if os.environ.get("QUANTDESK_AUTO_REFRESH", "1") == "0" or os.environ.get("PYTEST_CURRENT_TEST"):
            return False
        cache = self.cache
        if cache is None:
            return False
        if not _market_stale(cache.get("meta") or {}):
            return False
        now = time.time()
        with self._auto_lock:
            if self._refreshing or (now - self._auto_refresh_last) < 45.0:
                return False
            self._auto_refresh_last = now
            self._refreshing = True

        def _run() -> None:
            try:
                self.refresh(force=True)
            except Exception as exc:  # noqa: BLE001
                LOG.warning("auto refresh failed: %s", exc)
            finally:
                self._refreshing = False

        threading.Thread(target=_run, name="qd-auto-refresh", daemon=True).start()
        LOG.info("auto refresh scheduled: cached snapshot is stale")
        return True

    def market_head(self) -> dict[str, Any]:
        """Tiny payload for polling: lets clients avoid downloading the full market JSON each time."""

        cache = self.ensure_cache()
        meta = cache.get("meta") or {}
        keys = (
            "fetched_at", "updated_at", "elapsed_seconds", "universe_count", "stock_count",
            "fund_count", "returned_rows", "eligible_count", "technical_shortlist", "next_session", "version",
        )
        return {
            "meta": {k: meta.get(k) for k in keys},
            "market_status": market_status(),
            "refreshing": bool(self._refreshing),
            "refresh_count": self.refresh_count,
            "last_error": self.last_error,
        }

    # ---------------- Strategy plan over current snapshot ----------------
    def build_market_payload(self, settings: dict[str, Any] | None = None, user_id: str | None = None, *, include_universe: bool = True) -> dict[str, Any]:
        with self.lock:
            cache = self.ensure_cache()
            settings = clean_settings(settings or load_settings())
            breadth = copy.deepcopy(cache["breadth"])
            multiplier = float(breadth["risk_multiplier"])
            capital = float(settings["capital"])
            effective_risk_budget = capital * float(settings["risk_per_trade_pct"]) / 100.0 * multiplier
            effective_position_cap = capital * float(settings["max_position_pct"]) / 100.0 * multiplier
            effective_max_positions = max(1, int(round(int(settings["max_positions"]) * multiplier)))
            effective_max_positions = min(effective_max_positions, int(settings["max_positions"]))
            total_exposure_cap = capital * float(settings.get("max_exposure_pct", MAX_RISK_MARKET_EXPOSURE_PCT)) / 100.0 * multiplier

            advanced = copy.deepcopy(cache["advanced"])
            # V3.14: a V3.13 or older cache predates the contextual chip-risk model.
            # Re-evaluate the in-memory copy so action scores, ranking and the selected
            # plan reflect the new model immediately after deployment; the next full
            # refresh persists the new fields.  Synthetic caches created by the current
            # version are left untouched.
            legacy_risk = str(cache.get("version") or "") != __version__
            if legacy_risk:
                changed = False
                for item in advanced:
                    if item.get("risk_model_version") != RISK_MODEL_VERSION:
                        _apply_overheat_fields(item)
                        changed = True
                if changed:
                    advanced.sort(key=lambda x: (-(x.get("action_score") or 0), -(x.get("final_score") or 0), x["code"]))
                    for i, item in enumerate(advanced, start=1):
                        item["final_rank"] = i
            for item in advanced:
                item["strategy_status"] = "watch"
                item["selected_for_action"] = False
                item["plan"] = None
                # V3.8: rank/select on action_score (raw weighted score minus overheat penalty).
                if item.get("execution_ok") and (_f(item.get("action_score"), _f(item.get("final_score"), 0)) or 0) >= float(settings["min_score"]):
                    plan = _size_plan(item, settings, multiplier)
                    item["plan"] = plan
                    item["strategy_status"] = "qualified" if plan and plan["shares"] > 0 else "qualified_no_lot"
                elif item.get("execution_ok"):
                    item["block_reasons"] = list(dict.fromkeys([*(item.get("block_reasons") or []), f"执行分低于设定门槛 {settings['min_score']:.0f}（综合分-风险扣分）"]))
                    item["strategy_status"] = "below_threshold"

            selected: list[dict[str, Any]] = []
            remaining_exposure = total_exposure_cap
            for item in sorted(advanced, key=lambda x: (-(x.get("action_score") or 0), -(x.get("final_score") or 0), x["code"])):
                if len(selected) >= effective_max_positions:
                    break
                if item.get("strategy_status") != "qualified":
                    continue
                plan = _size_plan(item, settings, multiplier, remaining_exposure=remaining_exposure)
                if not plan or plan["shares"] <= 0:
                    item["strategy_status"] = "qualified_no_lot"
                    item["plan"] = plan
                    continue
                item["plan"] = plan
                item["selected_for_action"] = True
                item["strategy_status"] = "selected"
                selected.append(item)
                remaining_exposure -= plan["estimated_amount"]
            planned_amount = round(sum((x["plan"]["estimated_amount"] for x in selected), 0.0), 2)
            planned_risk = round(sum((x["plan"]["max_loss"] for x in selected), 0.0), 2)
            summary = {
                "selected_count": len(selected),
                "qualified_count": sum(1 for x in advanced if x["strategy_status"] in {"selected", "qualified", "qualified_no_lot"}),
                "watch_count": sum(1 for x in advanced if x["strategy_status"] in {"watch", "below_threshold"}),
                "planned_amount": planned_amount,
                "planned_weight_pct": round(planned_amount / capital * 100.0, 2) if capital else 0.0,
                "planned_max_loss": planned_risk,
                "planned_max_loss_pct": round(planned_risk / capital * 100.0, 3) if capital else 0.0,
                "cash_reserved": round(capital - planned_amount, 2),
                "effective_risk_budget": round(effective_risk_budget, 2),
                "effective_position_cap": round(effective_position_cap, 2),
                "effective_total_exposure_cap": round(total_exposure_cap, 2),
                "effective_max_positions": effective_max_positions,
                "risk_multiplier": multiplier,
                "headline": (
                    f"{breadth['regime_label']}：账户风险预算×{multiplier:.2f}，最多新增 {effective_max_positions} 只；"
                    f"计划 {len(selected)} 只，合计约 ¥{planned_amount:,.0f}（{planned_amount / capital * 100:.1f}% 仓位），"
                    f"全部触发止损的合计最大亏损约 ¥{planned_risk:,.0f}。"
                    if selected
                    else "当前市场风控或评分阈值下没有可执行候选；保持现金、等待更好的赔率也是策略的一部分。"
                ),
            }
            deep_available = [x for x in advanced if x.get("deep")]
            result = _json_safe(
                {
                    "app": {"name": "量策 QuantDesk", "version": __version__, "server_time": iso_now(), "disclaimer": DISCLAIMER},
                    "market_status": market_status(),
                    "meta": {**cache["meta"], "scoring_note": SCORING_NOTE, "last_error": self.last_error, "universe_omitted": not include_universe, "refreshing": bool(self._refreshing)},
                    "breadth": breadth,
                    "indices": cache["indices"],
                    "settings": settings,
                    "strategy": {
                        "name": STRATEGY_NAME,
                        "logic": STRATEGY_LOGIC,
                        "factor_weights": FACTOR_WEIGHTS,
                        "factor_labels": FACTOR_LABELS,
                        "factor_descriptions": FACTOR_DESCRIPTIONS,
                        "deep_weights": DEEP_WEIGHTS,
                        "deep_labels": DEEP_LABELS,
                        "final_formula": "综合分 = 基础六因子×50% + 技术/价格行为×15% + 订单流×15% + 大单平均成本/获利×10% + 筹码×5% + 公告/研报情绪×5%",
                        "deep_note": "沪深A股基础六因子覆盖可交易池，前60名进入深研；场内ETF/LOF/REITs使用独立的五因子+技术/盘口/成本模型，不混入A股综合分与执行计划。订单流/大单成本获利/筹码/情绪是相对排名与风险闸门，不保证收益。",
                        "action_score_formula": "执行分 action_score = 综合分 final_score − 风险扣分（risk_penalty）。风险扣分 = 短线急涨 0–2 分 + 筹码结构风险 0–2 分，上限3分。短线急涨看5日涨幅、RSI、今日涨幅；筹码结构同时看价格位置（MA20偏离/20日涨幅/160日分位）、获利盘、主力成本偏离、90%筹码宽度与底部筹码占比；低位刚突破+筹码锁定从轻，高位+筹码发散+底部筹码减少从重。final_rank 与 action_plan 按执行分排序；风险只做软扣分/标签/仓位提示，不硬性拦截。final_score 仍保留为原始深研加权分。短线强势/涨停观察为独立高风险模型（见 short_term 字段），不混入稳健执行计划。",
                        "overheat_policy": "soft_penalty_only",
                        "overheat_penalty_formula": "risk_penalty = min(3.0, momentum_penalty(0-2) + chip_penalty(0-2)); chip_penalty high=2 moderate=1 low=0",
                        "chip_risk_formula": "contextual heuristic: profit gap, main-cost premium, price position (MA20/20d/160d), 90% chip width and bottom-chip share; low breakout+locked chips lighter, high+dispersed+little bottom heavier. Model estimate only; not a backtested alpha.",
                        "risk_model_version": RISK_MODEL_VERSION,
                        "entry_discipline": "次日开盘涨停/一字无法买入；高开>7%历史赔率偏负，默认谨慎/放弃，不是强制禁令；5%–7%可减仓观察。若自行追高或提高集中度，应重算仓位、止损与风险预算。",
                        "market_scope": "上交所+深交所人民币交易品种：A股（主板/创业板/科创板）与场内基金（ETF/LOF/REITs/封闭基金）；排除B股、北交所、港股通、可转债、期权期货等。",
                        "stop_model": f"ATR14 × {ATR_STOP_MULTIPLE}，止损距离限制在 {MIN_STOP_PCT:.1f}%–{MAX_STOP_PCT:.1f}%；目标盈亏比 {settings['reward_risk_ratio']:.1f}",
                        "filters": "全A · 非ST · 非新股 · 价格≥¥3 · 总市值≥30亿 · 成交额≥2亿 · 非涨跌停",
                    },
                    "summary": summary,
                    "deep_stats": {
                        "enriched": len(deep_available),
                        "multi_tier_flow": sum(1 for x in deep_available if (x.get("deep") or {}).get("data_quality", {}).get("multi_tier_flow")),
                        "multi_tier_stale": sum(1 for x in deep_available if (x.get("deep") or {}).get("data_quality", {}).get("flow_is_stale")),
                        "minute_heatmap": sum(1 for x in deep_available if (x.get("deep") or {}).get("data_quality", {}).get("minute_heatmap")),
                        "news_risk_alerts": sum(1 for x in deep_available if ((x.get("deep") or {}).get("news") or {}).get("severe_recent_count", 0) > 0),
                        "smart_money_available": sum(1 for x in deep_available if ((x.get("deep") or {}).get("chip") or {}).get("super_avg_cost") is not None),
                        "fund_enriched": len(cache.get("fund_advanced") or []),
                        "source": {
                            "orderbook": "腾讯证券五档盘口 + 外盘/内盘主动买卖量",
                            "multi_tier": "新浪资金流四档（超大/大/中/小单，历史）",
                            "minute": "腾讯近5个交易日分钟行情（本地聚合热力）",
                            "news": "东方财富公告 API、财经媒体搜索、券商研报评级（规则词典情绪）",
                            "market_mood": "东方财富涨停/炸板/昨日涨停池（经 AKShare）",
                        },
                    },
                    "action_plan": selected,
                    "advanced": advanced,
                    "short_term": cache.get("short_term") or {},
                    "high_board": cache.get("high_board") or high_board_engine.public_status(),
                    "limitup_watch": cache.get("limitup_watch")
                    or limitup_watch_engine.public_snapshot(
                        cache.get("universe") or [], cache.get("short_term") or {}
                    ),
                    "fund_advanced": cache.get("fund_advanced") or [],
                    "fund_model": cache.get("fund_model") or {},
                    "universe": cache["universe"] if include_universe else [],
                    "llm": llm_status(),
                    "ai": self.get_ai_latest_for_user(user_id) if user_id is not None else self.get_ai_latest(),
                }
            )
            # Persist research history for both lite and full payloads: the frontend now
            # uses lite + compact-universe, and forward records must not depend on a 6MB
            # full-universe request. The writer is idempotent and throttled for snapshots.
            try:
                self._maybe_persist_research(result, user_id=user_id, settings=settings)
            except Exception as exc:  # noqa: BLE001
                LOG.warning("factor history persistence skipped: %s", exc)
            return result

    def build_universe_payload(self) -> dict[str, Any]:
        """Compact array-encoded universe for the select/screener pages.

        Object rows with repeated keys (raw/factors/reasons) were ~5.3MB JSON. This
        flat schema is ~1.6MB JSON / ~0.3MB gzip and normalizes back to the same row
        shape in the browser, so the select page no longer waits for a 6.5MB payload.
        """

        fields = [
            "symbol", "code", "name", "board", "asset_class", "price", "change_pct",
            "quant_score", "final_score", "technical_score", "order_flow_score", "chip_score",
            "eligible", "reason", "execution_ok", "fund_type", "is_t0_possible",
            "main_net_wan", "main_net_rate_pct", "turnover_yi", "turnover_rate", "volume_ratio",
            "pe_ttm", "active_buy_ratio", "queue_imbalance", "size_yi",
        ]
        factor_fields = ["momentum", "trend", "volume", "flow", "volatility", "valuation"]
        with self.lock:
            cache = self.ensure_cache()
            out: list[list[Any]] = []
            for item in cache.get("universe", []):
                raw = item.get("raw") or {}
                factors = item.get("factors") or {}
                row: list[Any] = []
                for key in fields:
                    value = item.get(key)
                    if value is None and key in {"main_net_rate_pct", "active_buy_ratio", "queue_imbalance", "size_yi"}:
                        value = raw.get(key)
                    row.append(value)
                row.append([factors.get(k) for k in factor_fields])
                out.append(row)
            meta = cache.get("meta") or {}
            return _json_safe({
                "available": True,
                "as_of": meta.get("fetched_at"),
                "count": len(out),
                "schema": "v396-universe-array",
                "fields": fields,
                "factor_fields": factor_fields,
                "rows": out,
            })

    def _maybe_persist_research(self, payload: dict[str, Any], *, user_id: str | None = None, settings: dict[str, Any] | None = None) -> None:
        """Persist settings-independent snapshots and per-user trial signals.

        V3.9.6 fixes a multi-user data-integrity bug: previously the global
        ``signals``/``factor_snapshots`` rows stored whatever user's request happened
        to arrive first, mixing 10k and 100k accounts' ``selected`` lists. Now:

        * factor snapshots contain only settings-independent scores/ranks and
          ``selected`` is written as 0 (never claim a user's selection as global);
        * each user's action-plan signals are stored with a deterministic id plus
          ``_meta`` (user_id, settings, settings_hash) embedded in ``plan_json``;
          repeated page loads are idempotent and different accounts cannot overwrite
          each other.

        The old rows written without ``_meta`` are treated as legacy mixed records by
        ``signal_review`` and are not counted in a user's own forward record.
        """

        snapshot_at = payload["meta"]["fetched_at"]
        with db_module.read_conn() as conn:
            last = conn.execute("SELECT MAX(snapshot_at) AS t FROM factor_snapshots").fetchone()["t"]
        write_factors = last != snapshot_at
        if write_factors and last is not None:
            try:
                age = abs((now_cn() - datetime.fromisoformat(last)).total_seconds())
            except (ValueError, TypeError):
                age = 1e9
            if age < 300:
                write_factors = False
        now = iso_now()
        rows = []
        if write_factors:
            for item in payload.get("advanced", []):
                deep = item.get("deep") or {}
                flow = deep.get("order_flow") or {}
                chip = deep.get("chip") or {}
                news = deep.get("news") or {}
                compact_deep = {
        "order_flow": {k: flow.get(k) for k in ["score", "bias", "components", "active_buy_ratio", "queue_imbalance", "multi_tier_available", "main_inflow_streak", "flow_divergence", "window5", "latest", "flow_date", "flow_info_date", "flow_lag_sessions", "flow_is_stale"]},
                    "chip": {k: chip.get(k) for k in ["chip_score", "smart_money_score", "smart_money_components", "components", "main_cost_estimate", "main_cost_premium_pct", "main_cost_method", "super_avg_cost", "super_avg_profit_pct", "super_avg_pnl_per_share", "super_float_pnl_wan", "large_avg_cost", "large_avg_profit_pct", "large_avg_pnl_per_share", "large_float_pnl_wan", "main_avg_inflow_wan", "main_avg_outflow_wan", "main_inflow_outflow_ratio", "chip_avg_cost", "profit_ratio_pct", "concentration90_width_pct", "bottom_chip_pct", "price_position_pct", "chip_poc_price"]},
                    "news": {k: news.get(k) for k in ["score", "bias", "risk_level", "positive_count", "negative_count", "risk_count", "analyst_rating", "analyst_institution", "analyst_bias", "severe_recent_count"]},
                }
                rows.append(
                    (
                        snapshot_at, item["symbol"], item.get("final_rank"), item["name"], item.get("quant_score"), item.get("technical_score"), item.get("order_flow_score"), item.get("chip_score"), item.get("news_score"), item.get("final_score"),
                        int(bool(item.get("execution_ok"))), 0,
                        json.dumps(item.get("factors") or {}, ensure_ascii=False), json.dumps(compact_deep, ensure_ascii=False, default=str), json.dumps(item.get("block_reasons") or [], ensure_ascii=False),
                    )
                )
        user_key = str(user_id or "anonymous")
        settings_clean = settings or {}
        try:
            settings_hash = hashlib.sha1(json.dumps(settings_clean, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
        except (TypeError, ValueError):
            settings_hash = "invalid"
        with db_module.write_conn() as conn:
            if rows:
                conn.executemany(
                    "INSERT OR REPLACE INTO factor_snapshots(snapshot_at,symbol,final_rank,name,quant_score,technical_score,order_flow_score,chip_score,news_score,final_score,execution_ok,selected,factors_json,deep_json,block_reasons_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
            for item in payload.get("action_plan", []):
                plan = dict(item.get("plan") or {})
                plan["_meta"] = {
                    "schema": "v396",
                    "user_id": str(user_id or ""),
                    "user_key": user_key,
                    "settings": settings_clean,
                    "settings_hash": settings_hash,
                    "persisted_at": now,
                }
                sig_id = "sig_" + hashlib.sha1(f"{snapshot_at}|{user_key}|{settings_hash}|{item['symbol']}|{item.get('final_score')}".encode()).hexdigest()[:20]
                conn.execute(
                    "INSERT OR IGNORE INTO signals(id,created_at,market_fetched_at,symbol,name,action,final_score,plan_json,status) VALUES (?,?,?,?,?,?,?,?,?)",
                    (sig_id, now, snapshot_at, item["symbol"], item["name"], "trial_candidate", item.get("final_score"), json.dumps(plan, ensure_ascii=False), "active"),
                )

    # ---------------- Stock detail / history ----------------
    def get_stock_detail(self, symbol: str, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        symbol = symbol.lower()
        with self.lock:
            cache = self.ensure_cache()
            settings = clean_settings(settings or load_settings())
            match = next((x for x in cache["universe"] if x["symbol"] == symbol), None)
            if not match:
                raise KeyError("该证券不在当前全A快照中")
            # Stored advanced detail if available; otherwise build a snapshot item on demand.
            advanced = next((x for x in cache["advanced"] if x["symbol"] == symbol), None)
            try:
                rows = get_kline(symbol, days=KLINE_DAYS, max_age_sec=90)
                history = extract_history(rows)
                tech = compute_technicals(history)
            except Exception as exc:  # noqa: BLE001
                LOG.warning("Kline unavailable for %s: %s", symbol, exc)
                history, tech = pd.DataFrame(), None
            if match.get("asset_class") == "fund":
                stored = next((x for x in (cache.get("fund_advanced") or []) if x["symbol"] == symbol), None)
                if stored:
                    item = copy.deepcopy(stored)
                else:
                    item = {**match, "technicals": tech or {}, "strategy_status": "fund_watch", "execution_ok": False, "strategy_reasons": [], "block_reasons": []}
                    if match.get("eligible") and history is not None and not history.empty and tech:
                        try:
                            enriched = fund_engine.enrich_fund_items([item], {symbol: history})
                            if enriched:
                                item = enriched[0]
                        except Exception as exc:  # noqa: BLE001
                            LOG.warning("on-demand fund enrichment failed %s: %s", symbol, exc)
                    if not item.get("deep"):
                        item["block_reasons"] = [str(match.get("reason") or "场内基金暂未进入精选池")]
                bars = []
                if history is not None and not history.empty:
                    bars = [
                        {"date": str(r["date"]), "open": _round(r["open"], 3), "high": _round(r["high"], 3), "low": _round(r["low"], 3), "close": _round(r["close"], 3), "volume": _round(r["volume"], 2)}
                        for _, r in history.tail(KLINE_DAYS).iterrows()
                    ]
                return _json_safe({
                    "stock": item, "history": bars, "asset_class": "fund",
                    "history_source": f"腾讯证券前复权日K（近{KLINE_DAYS}个交易日，约1年以上；图表支持缩放与平移）", "llm": llm_status(),
                })
            if advanced:
                item = copy.deepcopy(advanced)
            else:
                # Rebuild from the compact universe + fresh technicals. Factor
                # details for non-advanced names are available only where scored.
                item = {
                    **match,
                    "factors": match.get("factors") or {k: None for k in FACTOR_WEIGHTS},
                    "raw": match.get("raw") or {
                        "turnover_yi": match.get("turnover_yi"),
                        "turnover_rate": match.get("turnover_rate"),
                        "volume_ratio": match.get("volume_ratio"),
                        "main_net_wan": match.get("main_net_wan"),
                        "pe_ttm": match.get("pe_ttm"),
                        "pb": match.get("pb"),
                    },
                    "technicals": tech or {},
                    "quant_score": match.get("quant_score"),
                    "technical_score": tech.get("technical_score") if tech else None,
                    "final_score": None,
                    "strategy_reasons": [],
                    "block_reasons": [],
                    "execution_ok": False,
                    "strategy_status": "watch",
                    "selected_for_action": False,
                }
                item.setdefault("board", match.get("board"))
                item.setdefault("price", match.get("price"))
                item.setdefault("change_pct", match.get("change_pct"))
                item.setdefault("change", match.get("change"))
                item.setdefault("code", match.get("code"))
                item.setdefault("symbol", match.get("symbol"))
                if history is not None and not history.empty and tech:
                    try:
                        item = deep_engine.enrich_single(item, history)
                        if item.get("quant_score") is not None:
                            item["final_score"] = round(
                                float(item["quant_score"]) * DEEP_WEIGHTS["quant"]
                                + float(item.get("technical_score") or 0) * DEEP_WEIGHTS["technical"]
                                + float(item.get("order_flow_score") or 0) * DEEP_WEIGHTS["order_flow"]
                                + float(item.get("smart_money_score") or 50) * DEEP_WEIGHTS["smart_money"]
                                + float(item.get("chip_score") or 0) * DEEP_WEIGHTS["chip"]
                                + float(item.get("news_score") or 0) * DEEP_WEIGHTS["news"], 1
                            )
                            item["signal_grade"] = "S" if item["final_score"] >= 85 else ("A" if item["final_score"] >= 80 else ("B" if item["final_score"] >= 70 else "C"))
                    except Exception as exc:  # noqa: BLE001
                        LOG.warning("on-demand deep enrichment failed %s: %s", symbol, exc)
                blocks = _block_reasons(item) if tech else ["历史K线不足，无法计算技术指标与止损计划"]
                if match.get("eligible"):
                    blocks = list(dict.fromkeys([*blocks, "未进入量化前60名深研池，不生成执行计划"]))
                else:
                    blocks = list(dict.fromkeys([str(match.get("reason") or "未入池"), *blocks]))
                item["block_reasons"] = blocks
                item["strategy_reasons"] = _strategy_reasons(item) if tech else []
            # Attach the dynamic plan and status from the full market payload.
            payload = self.build_market_payload(settings)
            dyn = next((x for x in payload["advanced"] if x["symbol"] == symbol), None)
            if dyn:
                item = copy.deepcopy(dyn)
                if (item.get("deep") or {}).get("chip"):
                    item["chip_risk"] = _chip_overhang_risk(item)
            elif not tech:
                item["block_reasons"] = ["历史K线不足，无法计算技术指标与止损计划"]
            bars = []
            if history is not None and not history.empty:
                bars = [
                    {
                        "date": str(r["date"]),
                        "open": _round(r["open"], 3),
                        "high": _round(r["high"], 3),
                        "low": _round(r["low"], 3),
                        "close": _round(r["close"], 3),
                        "volume": _round(r["volume"], 2),
                    }
                    for _, r in history.tail(KLINE_DAYS).iterrows()
                ]
            return _json_safe(
                {
                    "stock": item,
                    "history": bars,
                    "history_source": f"腾讯证券前复权日K（近{KLINE_DAYS}个交易日，约1年以上；图表支持缩放与平移）",
                    "llm": llm_status(),
                }
            )

    # ---------------- AI analysis ----------------
    def _market_context_for_ai(self, settings: dict[str, Any]) -> str:
        payload = self.build_market_payload(settings)
        br, meta, summary = payload["breadth"], payload["meta"], payload["summary"]
        lines = [
            f"行情快照时间：{meta['fetched_at']}（{meta['source']}）；下一交易日：{meta['next_session']}。",
            f"全A股票数：{meta['universe_count']}；通过基础可交易池：{meta['eligible_count']}；进入技术精筛：{meta['technical_shortlist']}。",
            "市场宽度："
            f"上涨 {br['advancing']} 家，下跌 {br['declining']} 家，平盘 {br['flat']} 家，上涨占比 {br['advance_ratio']}%；"
            f"涨跌幅中位数 {br['median_change_pct']}%，均值 {br['mean_change_pct']}%；"
            f"涨停/接近涨停 {br['limit_up']} 家，跌停/接近跌停 {br['limit_down']} 家；成交额约 {br['total_turnover_yi']} 亿元。",
            f"市场温度：{br['temperature']}/100，状态「{br['regime_label']}」，风险乘数×{br['risk_multiplier']}。系统提示：{br['advice']}",
            f"用户资金纪律：本金 ¥{settings['capital']:,.0f}；单票上限 {settings['max_position_pct']}%；最多持仓 {settings['max_positions']} 只；"
            f"单笔风险预算 {settings['risk_per_trade_pct']}%；目标盈亏比 {settings['reward_risk_ratio']}；最低综合分 {settings['min_score']}。",
            f"按市场温度缩放后：单笔风险预算约 ¥{summary['effective_risk_budget']:,.0f}；单票资金上限约 ¥{summary['effective_position_cap']:,.0f}；"
            f"最多新增 {summary['effective_max_positions']} 只；总敞口上限约 ¥{summary['effective_total_exposure_cap']:,.0f}。",
            f"当前系统计划：{summary['headline']}",
        ]
        ms = br.get("micro_sentiment") or {}
        if ms.get("available"):
            lines.append(
                f"涨跌停微观情绪（{ms.get('trade_date')}）：涨停池 {ms.get('limit_up_pool')} 家，炸板池 {ms.get('broken_board_pool')} 家，炸板率 {ms.get('broken_rate_pct')}%，"
                f"最高 {ms.get('max_boards')} 连板（{'、'.join(ms.get('highest_board_names') or [])}）；昨日涨停股今日平均 {ms.get('prev_limit_up_avg_chg_pct')}%、上涨占比 {ms.get('prev_limit_up_up_ratio_pct')}%；"
                f"微观情绪分 {ms.get('micro_sentiment_score')}/100。基础温度 {br.get('temperature_base')} → 综合温度 {br.get('temperature')}。"
            )
        lines.append("\n【系统已选入的试错候选及完整量化计划】")
        for i, x in enumerate(payload["action_plan"], 1):
            p, r, f, t = x["plan"], x["raw"], x["factors"], x["technicals"]
            deep = x.get("deep") or {}
            flow, chip, news = deep.get("order_flow") or {}, deep.get("chip") or {}, deep.get("news") or {}
            lines += [
                f"{i}. {x['name']}({x['code']})｜{x['board']}｜综合 {x['final_score']}（基础六因子 {x['quant_score']} + 技术/价格行为 {x['technical_score']} + 订单流 {x.get('order_flow_score')} + 大单平均成本/获利 {x.get('smart_money_score')} + 筹码 {x.get('chip_score')} + 事件情绪 {x.get('news_score')}）｜评级 {x['signal_grade']}",
                f"   价格 {x['price']} 元，涨跌 {x['change_pct']}%；5日/20日/60日涨幅 {r['zdf_d5']}%/{r['zdf_d20']}%/{r['zdf_d60']}%；"
                f"换手 {r['turnover_rate']}%，量比 {r['volume_ratio']}，成交额 {r['turnover_yi']} 亿，PE(TTM) {r['pe_ttm']}，PB {r['pb']}，总市值 {r['total_cap_yi']} 亿。",
                f"   因子(/100)：动量 {f['momentum']}、趋势 {f['trend']}、量价 {f['volume']}、资金流 {f['flow']}、波动适配 {f['volatility']}、估值弹性 {f['valuation']}。",
                f"   当日主力净流入 {r['main_net_wan']} 万元，占成交额 {r['main_net_rate_pct']}%；5日主力净流入 {r['main_net_5d_wan']} 万元。",
                f"   技术：均线 {t['ma_alignment']}，RSI14 {t['rsi14']}（{t['rsi_state']}），MACD DIF {t['macd_dif']}/DEA {t['macd_dea']}/柱 {t['macd_hist']}（柱体抬头 {t['macd_hist_rising']}），"
                f"ATR14 {t['atr14']}（{t['atr_pct']}%），距20日线 {t['extension_ma20_pct']}%，距20日高点 {t['distance_from_high20_pct']}%，量能比(5/20) {t['vol_ratio_5_20']}。",
                f"   计划：参考价 {p['reference_price']}，可执行区 {p['entry_low']}–{p['entry_high']}，止损 {p['stop_loss']}（-{p['stop_distance_pct']}%），目标 {p['target_price']}（+{p['target_return_pct']}%，RR {p['reward_risk_ratio']}），"
                f"{p['shares']} 股约 ¥{p['estimated_amount']:,.0f}，若止损最大亏损约 ¥{p['max_loss']:,.0f}（本金 {p['max_loss_pct_of_capital']}%）。",
            ]
            if flow.get("available"):
                latest = flow.get("latest") or {}
                w5 = flow.get("window5") or {}
                lines.append(
                    f"   订单流深研：主动买盘占比 {float(flow.get('active_buy_ratio') or 0) * 100:.1f}%（外盘/内盘），五档买盘 {flow.get('bid5_volume')} vs 卖盘 {flow.get('ask5_volume')}，委比 {float(flow.get('queue_imbalance') or 0) * 100:+.1f}%，当日VWAP {flow.get('vwap_today')}；"
                    + (f"新浪四档：当日超大单 {float(latest.get('super_large_net_wan') or 0) / 10000:+.2f} 亿、大单 {float(latest.get('large_net_wan') or 0) / 10000:+.2f} 亿、中单 {float(latest.get('medium_net_wan') or 0) / 10000:+.2f} 亿、小单 {float(latest.get('small_net_wan') or 0) / 10000:+.2f} 亿；5日超大单 {float(w5.get('super_large_net_wan') or 0) / 10000:+.2f} 亿、主力净流入天数 {w5.get('main_positive_days')}/{w5.get('days')}，主力连续净流入 {flow.get('main_inflow_streak', 0)} 日，{flow.get('flow_divergence') or '资金与价格关系待定'}。" if flow.get("multi_tier_available") else "多档历史资金流暂不可用，以腾讯当日/5日主力、主动买卖与五档为准。")
                )
            if chip.get("available"):
                heat = chip.get("heatmap") or {}
                lines.append(
                    f"   成本与筹码：主力成本估算 {chip.get('main_cost_estimate')} 元（{chip.get('main_cost_method')}），现价偏离 {chip.get('main_cost_premium_pct')}%；筹码平均成本 {chip.get('chip_avg_cost')}，获利盘 {chip.get('profit_ratio_pct')}%，90%筹码宽度 {chip.get('concentration90_width_pct')}%，筹码峰 {chip.get('chip_poc_price')}。"
                    + (f"分钟成交量热力（{heat.get('session_count')}日）：POC {heat.get('poc_price')}，70%价值区 {heat.get('value_area_low')}–{heat.get('value_area_high')}。" if heat.get("available") else "分钟热力暂不可用。")
                )
                if chip.get("super_avg_cost") is not None:
                    lines.append(
                        f"   大单平均成本/平均获利/平均盈亏（20日正净流入加权，模型估算）：超大单平均成本 {chip.get('super_avg_cost')} 元、平均浮盈 {chip.get('super_avg_profit_pct')}%、平均每股浮盈 {chip.get('super_avg_pnl_per_share')} 元、估算合计浮盈 {chip.get('super_float_pnl_wan')} 万元；"
                        f"大单平均成本 {chip.get('large_avg_cost')} 元、平均浮盈 {chip.get('large_avg_profit_pct')}%、平均每股浮盈 {chip.get('large_avg_pnl_per_share')} 元、估算合计浮盈 {chip.get('large_float_pnl_wan')} 万元；"
                        f"主力平均流入 {chip.get('main_avg_inflow_wan')} 万/日、平均流出 {chip.get('main_avg_outflow_wan')} 万/日、均额流入流出比 {chip.get('main_inflow_outflow_ratio')}；大单盈利因子 {chip.get('smart_money_score')}（{chip.get('smart_money_components')}）。以上未计中途卖出，不是已实现盈亏。"
                    )
            if news.get("items"):
                heads = "；".join(f"[{it.get('kind')}/{it.get('sentiment')}] {str(it.get('title'))[:42]}（{str(it.get('date'))[:10]}）" for it in news.get("items", [])[:5])
                lines.append(f"   事件情绪 {news.get('score')}（{news.get('bias')}）：{heads}；研报评级 {(news.get('analyst_rating') or '无覆盖')}（{(news.get('analyst_institution') or '—')}）。")
                if news.get("severe_recent"):
                    lines.append("   严重风险公告：" + "；".join(str(x.get("title")) for x in news.get("severe_recent")[:3]))
        fund_list = payload.get("fund_advanced") or []
        if fund_list:
            lines.append("\n【场内基金独立观察池（ETF/LOF/REITs）】基金不计入上述A股综合分与计划；不含PE/PB/个股主力四档/个股新闻，采用基金五因子+技术+盘口+成本热力模型。只可作为分散/主题暴露参考，不可冒充A股候选或自动交易标的：")
            for fitem in fund_list[:6]:
                fr, fq, ft = fitem.get("raw") or {}, fitem.get("factors") or {}, fitem.get("technicals") or {}
                lines.append(f"- {fitem['name']}({fitem['code']})｜{fitem.get('fund_type')}｜基金综合 {fitem.get('final_score')}（基础 {fitem.get('quant_score')} + 技术 {fitem.get('technical_score')} + 盘口 {fitem.get('order_flow_score')} + 成本热力 {fitem.get('chip_score')}）；5/20/60日 {fr.get('zdf_d5')}%/{fr.get('zdf_d20')}%/{fr.get('zdf_d60')}%；成交额 {fr.get('turnover_yi')}亿；主动买盘 {float(fr.get('active_buy_ratio') or 0)*100:.1f}%，委比 {float(fr.get('queue_imbalance') or 0)*100:+.1f}%；RSI {ft.get('rsi14')}；T+0可能={fitem.get('is_t0_possible')}。")
        rejected = [x for x in payload["advanced"] if not x["execution_ok"]][:6]
        lines.append("\n【高分但被执行规则/风险门槛挡住的名字：用于反证与节奏提醒】")
        if not rejected:
            lines.append("暂无。")
        for x in rejected:
            lines.append(f"- {x['name']}({x['code']}) 综合 {x['final_score']}；不进入执行原因：{'；'.join(x['block_reasons'])}。")
        unselected_ok = [x for x in payload["advanced"] if x["execution_ok"] and not x["selected_for_action"]][:5]
        if unselected_ok:
            lines.append("\n【同样通过执行门槛但未入选的候补】")
            for x in unselected_ok:
                lines.append(f"- {x['name']}({x['code']}) 综合 {x['final_score']}；{('；'.join(x.get('strategy_reasons') or []))[:180]}")
        return "\n".join(lines)

    def _system_prompt(self) -> str:
        return (
            "你是「量策 QuantDesk」的首席A股短线量化策略官。你服务于一个偏好小资金、短线高弹性、但严格止损的账户。\n"
            "必须遵守：\n"
            "1) 只能依据下面的量化快照、因子、K线技术指标、订单流、成本筹码、新闻/公告标题、研报评级和计划推理；不能编造未提供的新闻、公告、财报或数据。标题情绪是规则词典分类，可能误判，重要事件要点名“需核对原文”。若信息不足要明说。\n"
            "2) 不能保证收益，不使用“稳赚/必涨/满仓干”等措辞；先讲风险与失效条件，再讲机会。\n"
            "3) 这是高波动短线策略。结合市场温度判断是正常执行、轻仓试错还是只观察。若量化本身已经降低仓位，不擅自上调配额。\n"
            "4) 只用系统给出的A股试错候选做重点A股分析，其他高分过热股仅作反证；不推荐未通过门槛的股票。场内基金是独立模型（有基金五因子、技术、盘口主动买卖、成交额加权成本/换手筹码与分钟热力，但不使用PE/PB、个股主力四档、个股新闻/研报情绪），只能作为分散/主题暴露备选提及，禁止把基金与A股分数混排，也禁止为基金编造PE/主力四档/个股新闻，或声称基金完全没有成本/热力数据。\n"
            "5) 输出中文、信息密度高、可执行、不要空话。不要展示内部思维链，直接给最终策略。\n"
            "输出结构：\n"
            "## 市场判断\n2-3句，给出风险偏好与理由（引用上涨家数、温度、涨跌停/炸板率/昨日涨停表现等）。\n"
            "## 操作策略\n明确：仓位态度（如仅小仓试错/等待）、总仓位上限、单笔风险、最多几只、开盘执行条件。\n"
            "## 重点标的\n最多2-3只，只从系统已选候选选；每只列出：核心逻辑（引用订单流/主动买盘/超大单与大单平均成本、平均浮盈、每股浮盈、估算合计盈亏、主力平均流入流出、筹码/事件情绪中的具体数值）、参考买点/不追价条件、止损、目标、失效信号。\n"
            "## 反证与风险\n至少3条具体风险：市场系统性风险、订单流或价量背离、现价远离主力成本/获利盘过高、新闻标题误分类或未覆盖的突发消息。\n"
            "## 开盘检查表\n可勾选的短清单；若条件不满足则如何降低/取消交易。\n"
        )

    def analyze_market(self, settings: dict[str, Any], question: str = "", user_id: str | None = None) -> dict[str, Any]:
        settings = clean_settings(settings or load_settings())
        context = self._market_context_for_ai(settings)
        user = (
            "请基于下列数据，为下一交易日制定小资金短线作战策略。不要超出数据范围、不要幻想走势；"
            "如果当前是冰点防守，不要被“赚快钱”带偏而忽略系统性风险。\n\n" + context
        )
        if question.strip():
            user += "\n\n【用户追加问题】\n" + question.strip()[:2000]
        result = call_llm(system=self._system_prompt(), user=user, max_tokens=3000)
        payload = self.build_market_payload(settings)
        record = {
            "id": "ai_" + uuid.uuid4().hex[:10],
            "created_at": iso_now(),
            "market_fetched_at": payload["meta"]["fetched_at"],
            "settings_signature": hashlib.sha1(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:10],
            "question": question.strip()[:2000],
            "analysis": result["text"],
            "provider": result["provider"],
            "model": result["model"],
            "model_display": result["model_display"],
            "elapsed_seconds": result["elapsed_seconds"],
            "usage": result.get("usage"),
            "source_note": result.get("source_note"),
        }
        _write_json(AI_CACHE_PATH, record)
        try:
            self._create_conversation_from_report(record, user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            LOG.warning("AI conversation persistence failed: %s", exc)
        return _json_safe(record)

    def get_ai_latest(self) -> dict[str, Any] | None:
        return _read_json(AI_CACHE_PATH)

    def get_ai_latest_for_user(self, user_id: str | None) -> dict[str, Any] | None:
        """Latest briefing owned by a user (never falls back to another user's/global cache)."""

        if not user_id:
            return self.get_ai_latest()
        with db_module.read_conn() as conn:
            row = conn.execute(
                "SELECT c.id AS conv_id, c.model, c.model_display, c.market_fetched_at, c.base_report_id, "
                "m.content, m.meta_json, m.created_at "
                "FROM ai_conversations c JOIN ai_messages m ON m.conversation_id=c.id "
                "WHERE c.user_id=? AND m.kind='briefing' ORDER BY m.id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
        if not row:
            return None
        try:
            meta = json.loads(row["meta_json"] or "{}")
        except ValueError:
            meta = {}
        model = row["model"] or meta.get("model") or ""
        display = row["model_display"] or meta.get("model_display") or model
        return _json_safe(
            {
                "id": meta.get("report_id") or row["base_report_id"] or ("ai_" + str(row["conv_id"]).replace("conv_", "")),
                "created_at": row["created_at"],
                "market_fetched_at": row["market_fetched_at"],
                "question": "",
                "analysis": row["content"],
                "provider": meta.get("provider"),
                "model": model,
                "model_display": display,
                "elapsed_seconds": meta.get("elapsed_seconds"),
                "usage": meta.get("usage"),
                "source_note": meta.get("source_note"),
            }
        )

    # ---------------- AI conversation memory + streaming follow-ups ----------------
    def _create_conversation_from_report(self, record: dict[str, Any], user_id: str | None = None) -> str:
        conv_id = "conv_" + uuid.uuid4().hex[:12]
        now = iso_now()
        owner = user_id or ""
        meta = {"report_id": record.get("id"), "elapsed_seconds": record.get("elapsed_seconds"), "usage": record.get("usage"), "provider": record.get("provider"), "model": record.get("model")}
        with db_module.write_conn() as conn:
            conn.execute("INSERT INTO ai_conversations(id,user_id,title,model,model_display,base_report_id,market_fetched_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)", (conv_id, owner, "今日作战会议", record.get("model") or "", record.get("model_display") or "", record.get("id"), record.get("market_fetched_at"), now, now))
            conn.execute("INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at) VALUES (?,?,?,?,?,?)", (conv_id, "assistant", record["analysis"], "briefing", json.dumps(meta, ensure_ascii=False), now))
        return conv_id

    @staticmethod
    def _row_to_message(row: Any) -> dict[str, Any]:
        d = dict(row)
        try:
            d["meta"] = json.loads(d.pop("meta_json") or "{}")
        except ValueError:
            d["meta"] = {}
        return d

    def list_ai_conversations(self, user_id: str | None = None) -> list[dict[str, Any]]:
        """Saved AI conversations; scoped to ``user_id`` when provided, pinned first then most recent."""

        base = (
            "SELECT c.*, (SELECT COUNT(*) FROM ai_messages m WHERE m.conversation_id=c.id) AS message_count, "
            "(SELECT content FROM ai_messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) AS last_message "
            "FROM ai_conversations c"
        )
        with db_module.read_conn() as conn:
            if user_id is None:
                rows = conn.execute(base + " ORDER BY c.pinned DESC, c.updated_at DESC, c.rowid DESC").fetchall()
            else:
                rows = conn.execute(base + " WHERE c.user_id=? ORDER BY c.pinned DESC, c.updated_at DESC, c.rowid DESC", (user_id,)).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            preview = str(d.pop("last_message", "") or "").replace("\n", " ").strip()
            # Readable plain-text preview: drop markdown headings/emphasis/links and table pipes.
            preview = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", preview)
            preview = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", preview)
            preview = re.sub(r"[#>*`_~|]+", " ", preview)
            preview = " ".join(preview.split())
            preview = preview[:72] + ("…" if len(preview) > 72 else "")
            d["pinned"] = bool(d.get("pinned"))
            d["preview"] = preview
            d["message_count"] = int(d.get("message_count") or 0)
            out.append(_json_safe(d))
        return out

    def create_ai_conversation(self, title: str | None = None, user_id: str | None = None) -> dict[str, Any]:
        cid = "conv_" + uuid.uuid4().hex[:12]
        now = iso_now()
        owner = user_id or ""
        default_title = "新对话 · " + datetime.now().strftime("%m-%d %H:%M")
        clean_title = (title or "").strip()[:60] or default_title
        with db_module.write_conn() as conn:
            conn.execute(
                "INSERT INTO ai_conversations(id,user_id,title,model,model_display,created_at,updated_at,pinned) VALUES (?,?,?,?,?,?,?,0)",
                (cid, owner, clean_title, "", "", now, now),
            )
        return self.get_ai_conversation(cid, user_id=user_id)

    def update_ai_conversation(self, conversation_id: str, *, title: str | None = None, pinned: bool | None = None, user_id: str | None = None) -> dict[str, Any]:
        now = iso_now()
        with db_module.write_conn() as conn:
            if user_id is None:
                row = conn.execute("SELECT id FROM ai_conversations WHERE id=?", (conversation_id,)).fetchone()
            else:
                row = conn.execute("SELECT id FROM ai_conversations WHERE id=? AND user_id=?", (conversation_id, user_id)).fetchone()
            if not row:
                raise KeyError(f"对话不存在: {conversation_id}")
            if title is not None:
                clean = " ".join(str(title).split())[:60]
                if clean:
                    conn.execute("UPDATE ai_conversations SET title=?, updated_at=? WHERE id=?", (clean, now, conversation_id))
            if pinned is not None:
                conn.execute("UPDATE ai_conversations SET pinned=?, updated_at=? WHERE id=?", (1 if pinned else 0, now, conversation_id))
        return self.get_ai_conversation(conversation_id, user_id=user_id)

    def delete_ai_conversation(self, conversation_id: str, user_id: str | None = None) -> dict[str, Any]:
        with db_module.write_conn() as conn:
            if user_id is None:
                row = conn.execute("SELECT id FROM ai_conversations WHERE id=?", (conversation_id,)).fetchone()
            else:
                row = conn.execute("SELECT id FROM ai_conversations WHERE id=? AND user_id=?", (conversation_id, user_id)).fetchone()
            if not row:
                raise KeyError(f"对话不存在: {conversation_id}")
            conn.execute("DELETE FROM ai_messages WHERE conversation_id=?", (conversation_id,))
            conn.execute("DELETE FROM ai_conversations WHERE id=?", (conversation_id,))
        return {"deleted": conversation_id, "conversations": self.list_ai_conversations(user_id)}

    def _ensure_conversation(self, conversation_id: str | None = None, user_id: str | None = None) -> dict[str, Any]:
        with db_module.read_conn() as conn:
            if conversation_id is not None:
                if user_id is None:
                    conv = conn.execute("SELECT * FROM ai_conversations WHERE id=?", (conversation_id,)).fetchone()
                else:
                    conv = conn.execute("SELECT * FROM ai_conversations WHERE id=? AND user_id=?", (conversation_id, user_id)).fetchone()
            else:
                if user_id is None:
                    conv = conn.execute("SELECT * FROM ai_conversations ORDER BY updated_at DESC, rowid DESC LIMIT 1").fetchone()
                else:
                    conv = conn.execute("SELECT * FROM ai_conversations WHERE user_id=? ORDER BY updated_at DESC, rowid DESC LIMIT 1", (user_id,)).fetchone()
        if conv:
            return dict(conv)
        if conversation_id is not None:
            raise KeyError(f"对话不存在: {conversation_id}")
        # Legacy single-user fallback: seed from the global cached briefing.
        # For an authenticated user, never copy another user's/global briefing into their history.
        if user_id is None:
            latest = self.get_ai_latest()
            if latest and latest.get("analysis"):
                cid = self._create_conversation_from_report(latest)
                with db_module.read_conn() as conn:
                    return dict(conn.execute("SELECT * FROM ai_conversations WHERE id=?", (cid,)).fetchone())
        now = iso_now()
        cid = "conv_" + uuid.uuid4().hex[:12]
        owner = user_id or ""
        with db_module.write_conn() as conn:
            conn.execute("INSERT INTO ai_conversations(id,user_id,title,model,model_display,created_at,updated_at) VALUES (?,?,?,?,?,?,?)", (cid, owner, "今日作战会议", "", "", now, now))
        with db_module.read_conn() as conn:
            return dict(conn.execute("SELECT * FROM ai_conversations WHERE id=?", (cid,)).fetchone())

    def get_ai_conversation(self, conversation_id: str | None = None, user_id: str | None = None) -> dict[str, Any]:
        conv = self._ensure_conversation(conversation_id, user_id)
        with db_module.read_conn() as conn:
            rows = conn.execute("SELECT * FROM ai_messages WHERE conversation_id=? ORDER BY id ASC", (conv["id"],)).fetchall()
        messages = [self._row_to_message(r) for r in rows]
        latest = self.get_ai_latest_for_user(user_id) if user_id is not None else self.get_ai_latest()
        return _json_safe({"conversation": {**conv, "pinned": bool(conv.get("pinned")), "message_count": len(messages)}, "messages": messages, "latest_report": latest, "llm": llm_status()})

    def _chat_system(self, context: str) -> str:
        return (
            "你是「量策 QuantDesk」的AI策略官，正在与用户进行连续、可追问的投研对话。你只能依据下面给出的实时事实数据和前文对话作答，不编造行情、新闻、持仓或成交。\n"
            "当前输入是用户的追问：请直接、具体地回答这一条问题，不要每次都重复整篇作战会议或套用固定长报告模板；可引用数值、条件与失效信号。一般300–700字，复杂问题可适当展开。\n"
            "要求：\n"
            "1) 涉及选股/买卖时必须区分“A股试错候选”与“场内基金独立观察池”；基金不使用PE/PB、个股主力四档、个股新闻/研报情绪，但有基金五因子、技术、盘口主动买卖、20日成交额加权成本、换手筹码与分钟热力；不可混排，不可冒充A股候选，也不要说基金没有任何成本/热力数据。\n"
            "2) 引用大单平均成本、平均浮盈、平均每股盈亏、估算合计浮盈、资金流入流出均额比时，强调是20日正净流入加权VWAP模型估算，未计中途卖出，不是已实现盈亏。\n"
            "3) 新闻/公告情绪是规则词典，可能有误；重要事件要核对原文。数据不足时明确说不知道，不编造盘中价格、主力真实持仓或收益承诺。\n"
            "4) 如果用户要求“换个说法/详细点/列出检查表/比较两只/如果低开怎么办”等，请承接前文，不要重置语境。\n\n"
            "【当前事实数据快照】\n" + context
        )

    def stream_ai_chat(self, question: str, conversation_id: str | None = None, settings: dict[str, Any] | None = None, user_id: str | None = None):
        """Generator of events for SSE follow-up chat: meta → delta* → done | error."""

        q = (question or "").strip()
        if not q:
            yield {"type": "error", "message": "请输入你想追问的问题。"}
            return
        if len(q) > 1500:
            q = q[:1500]
        settings = clean_settings(settings or load_settings())
        try:
            conv = self._ensure_conversation(conversation_id, user_id)
        except KeyError as exc:
            yield {"type": "error", "message": str(exc).strip("'")}
            return
        cid = conv["id"]
        now = iso_now()
        with db_module.write_conn() as conn:
            cur = conn.execute("INSERT INTO ai_messages(conversation_id,role,content,kind,created_at) VALUES (?,?,?,?,?)", (cid, "user", q, "followup", now))
            user_msg_id = cur.lastrowid
            if conv.get("title") in {"", "今日作战会议"} or str(conv.get("title", "")).startswith("新对话"):
                conn.execute("UPDATE ai_conversations SET title=?, updated_at=? WHERE id=?", (q[:32] + ("…" if len(q) > 32 else ""), now, cid))
            else:
                conn.execute("UPDATE ai_conversations SET updated_at=? WHERE id=?", (now, cid))
            rows = conn.execute("SELECT role,content,kind FROM ai_messages WHERE conversation_id=? ORDER BY id ASC", (cid,)).fetchall()
        # Keep recent turns for context; always include the briefing if present and last 8 chat turns.
        history = [{"role": r["role"], "content": r["content"]} for r in rows][-9:]
        payload = self.build_market_payload(settings)
        context = self._market_context_for_ai(settings)
        yield {"type": "meta", "conversation_id": cid, "user_message_id": user_msg_id, "market_fetched_at": payload["meta"].get("fetched_at"), "created_at": now}
        full = ""
        usage: dict[str, Any] = {}
        model_info: dict[str, Any] = {}
        elapsed = None
        try:
            for ev in call_llm_stream(system=self._chat_system(context), messages=history, max_tokens=1600, temperature=0.25, timeout=120):
                if ev["type"] == "delta":
                    full += ev["text"]
                    yield {"type": "delta", "text": ev["text"]}
                elif ev["type"] == "done":
                    usage = ev.get("usage") or {}
                    model_info = ev
                    elapsed = ev.get("elapsed_seconds")
                    # ev["text"] is authoritative final text; stream already emitted same deltas.
                    full = ev["text"]
        except Exception as exc:  # noqa: BLE001
            partial = full.strip()
            with db_module.write_conn() as conn:
                if partial:
                    conn.execute("INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at) VALUES (?,?,?,?,?,?)", (cid, "assistant", partial, "followup_error", json.dumps({"error": str(exc)[:300], "model_display": model_info.get("model_display") or llm_status().get("model_display")}, ensure_ascii=False), iso_now()))
                conn.execute("UPDATE ai_conversations SET updated_at=? WHERE id=?", (iso_now(), cid))
            yield {"type": "error", "message": str(exc)[:500], "conversation_id": cid, "partial": partial}
            return
        msg_meta = {"provider": model_info.get("provider"), "model": model_info.get("model"), "model_display": model_info.get("model_display"), "elapsed_seconds": elapsed, "usage": usage}
        saved_at = iso_now()
        with db_module.write_conn() as conn:
            cur = conn.execute("INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at) VALUES (?,?,?,?,?,?)", (cid, "assistant", full.strip(), "followup", json.dumps(msg_meta, ensure_ascii=False), saved_at))
            assistant_id = cur.lastrowid
            conn.execute("UPDATE ai_conversations SET updated_at=?, model=COALESCE(NULLIF(?,''),model), model_display=COALESCE(NULLIF(?,''),model_display) WHERE id=?", (saved_at, model_info.get("model") or "", model_info.get("model_display") or "", cid))
        yield {"type": "done", "conversation_id": cid, "assistant_message": {"id": assistant_id, "role": "assistant", "content": full.strip(), "kind": "followup", "meta": msg_meta, "created_at": saved_at}, "model_display": model_info.get("model_display"), "elapsed_seconds": elapsed, "usage": usage}

    def analyze_stock(self, symbol: str, settings: dict[str, Any], question: str = "") -> dict[str, Any]:
        detail = self.get_stock_detail(symbol, settings)
        s = detail["stock"]
        rows = []
        for b in detail["history"][-30:]:
            rows.append(f"{b['date']} O{b['open']} H{b['high']} L{b['low']} C{b['close']} V{b['volume']:.0f}")
        deep = s.get("deep") or {}
        flow, chip, news = deep.get("order_flow") or {}, deep.get("chip") or {}, deep.get("news") or {}
        compact_deep = {
            "order_flow": {k: flow.get(k) for k in ["score", "bias", "components", "active_buy_ratio", "outer_volume", "inner_volume", "bid5_volume", "ask5_volume", "queue_imbalance", "vwap_today", "main_net_rate_pct", "main_net_5d_rate_pct", "multi_tier_available", "latest", "window5", "main_positive_days", "main_inflow_streak", "flow_accel_pct", "flow_divergence", "flow_date", "flow_info_date", "flow_lag_sessions", "flow_is_stale"]},
            "chip": {k: chip.get(k) for k in ["chip_score", "smart_money_score", "smart_money_components", "components", "main_cost_estimate", "main_cost_premium_pct", "main_cost_method", "main_cost_coverage_days", "super_avg_cost", "super_avg_profit_pct", "super_avg_pnl_per_share", "super_float_pnl_wan", "large_avg_cost", "large_avg_profit_pct", "large_avg_pnl_per_share", "large_float_pnl_wan", "main_avg_inflow_wan", "main_avg_outflow_wan", "main_inflow_outflow_ratio", "vwap5", "vwap10", "vwap20", "chip_avg_cost", "profit_ratio_pct", "overhead_supply_pct", "concentration90_width_pct", "bottom_chip_pct", "price_position_pct", "chip_poc_price"]},
            "heatmap": {k: (chip.get("heatmap") or {}).get(k) for k in ["available", "dates", "poc_price", "value_area_low", "value_area_high", "session_count"]},
            "news": {k: news.get(k) for k in ["score", "bias", "positive_count", "negative_count", "risk_count", "risk_level", "severe_recent", "risk_warnings", "analyst_rating", "analyst_institution", "analyst_date", "analyst_bias", "industry", "items"]},
            "data_quality": deep.get("data_quality"),
        }
        facts = json.dumps({**{k: s.get(k) for k in ["symbol", "code", "name", "board", "price", "change_pct", "quant_score", "technical_score", "order_flow_score", "chip_score", "news_score", "final_score", "factors", "raw", "technicals", "block_reasons", "strategy_status", "strategy_reasons", "plan", "chip_risk", "risk_flags", "overheat_penalty", "action_score", "risk_level", "position_multiplier"]}, "deep": compact_deep}, ensure_ascii=False, indent=1, default=str)
        user = (
            f"请对这只A股做短线交易复盘（3–10个交易日视角），仅依据提供数据，不得编造消息。\n"
            f"股票数据：\n{facts}\n\n最近30根前复权日K（日期 开高低收 成交量）：\n" + "\n".join(rows)
        )
        if question.strip():
            user += "\n\n用户问题：" + question.strip()[:1000]
        system = (
            "你是量化短线交易风控官。基于给定数据回答，不承诺收益、不编造新闻；标题情绪为规则词典，可能误判，重要事件提醒核对原文。"
            "输出简洁中文：\n1) 结论与策略状态；2) 当前量价/趋势、订单流（主动买盘/五档/多档资金）、主力成本/筹码、新闻情绪证据（引用数值）；"
            "3) 若系统未选入，说明为什么不能追（引用block_reasons）；4) 具体观察位、失效条件、风险。"
            "如果数据不足或K线不足，直接说明。"
        )
        result = call_llm(system=system, user=user, max_tokens=1600)
        return _json_safe(
            {
                "symbol": s["symbol"],
                "name": s["name"],
                "created_at": iso_now(),
                "analysis": result["text"],
                "provider": result["provider"],
                "model": result["model"],
                "model_display": result["model_display"],
                "elapsed_seconds": result["elapsed_seconds"],
                "usage": result.get("usage"),
            }
        )


def get_service() -> QuantService:
    global _SERVICE
    with _SERVICE_LOCK:
        if _SERVICE is None:
            _SERVICE = QuantService()
        return _SERVICE

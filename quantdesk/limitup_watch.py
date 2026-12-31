"""Live snapshot-only next-day limit-up watchlist (research/observation only).

This is the deployable snapshot_logit_S0 research model from
build/research_v312/limitup_ml.  It uses only T-day close snapshot fields that are
available in market_cache.universe for all A-shares.  It is a *ranking/observation*
tool: OOS top20 next-day limit-up hit rate was ~9.3% vs base ~1.6% on the prod proxy,
but executable T+1 open -> T+2 close returns in the snapshot model were negative /
high-drawdown.  Never auto-trade from this list; never treat scores as calibrated
probabilities or investment advice.
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from .limitup_watch_model import PARAMS

MODEL_VERSION = "v313-limitup-s0-watch"
RAW_FEATURES = list(PARAMS["raw_feature_order"])
LOG_FEATURES = set(PARAMS.get("log_transform_features") or [])
DUAL_BOARDS = {"创业板", "科创板"}
STOCK_BOARDS = {"主板", "创业板", "科创板"}
TOP_N = 20

DISCLAIMER = (
    "抓板Top20是研究观察名单：模型只根据T日收盘快照估计次日涨停相对强弱，不是买入建议、不保证涨停或收益，"
    "不自动下单。快照模型OOS Top20命中率约9.7%（基数1.6%），但可执行T+1开盘买入组合收益未证明且回撤大；"
    "模型分未校准，不能当真实概率。"
)


def _num(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _raw_value(rec: dict[str, Any], key: str) -> Any:
    raw = rec.get("raw")
    if isinstance(raw, dict) and raw.get(key) is not None:
        return raw.get(key)
    return rec.get(key)


def limit_threshold(board: str) -> float:
    return 19.7 if board in DUAL_BOARDS else 9.8


def extract_features(rec: dict[str, Any]) -> dict[str, float | None]:
    board = str(rec.get("board") or "")
    return {
        "price": _num(rec.get("price")),
        "change_pct": _num(rec.get("change_pct")),
        "turnover_rate": _num(rec.get("turnover_rate")),
        "volume_ratio": _num(rec.get("volume_ratio")),
        "zdf_d5": _num(_raw_value(rec, "zdf_d5")),
        "zdf_d10": _num(_raw_value(rec, "zdf_d10")),
        "zdf_d20": _num(_raw_value(rec, "zdf_d20")),
        "zdf_d60": _num(_raw_value(rec, "zdf_d60")),
        "amplitude": _num(_raw_value(rec, "amplitude")),
        "float_cap_yi": _num(_raw_value(rec, "float_cap_yi")),
        "turnover_yi": _num(_raw_value(rec, "turnover_yi")),
        "is_dual": 1.0 if board in DUAL_BOARDS else 0.0,
    }


def passes_filters(rec: dict[str, Any], limit_up_symbols: set[str] | None = None) -> bool:
    if str(rec.get("asset_class") or "") != "stock":
        return False
    board = str(rec.get("board") or "")
    if board not in STOCK_BOARDS:
        return False
    if not bool(rec.get("eligible")):
        return False
    name = str(rec.get("name") or "")
    if "ST" in name.upper() or "退" in name:
        return False
    sym = str(rec.get("symbol") or "")
    if limit_up_symbols and sym in limit_up_symbols:
        return False
    chg = _num(rec.get("change_pct"))
    if chg is None or chg >= limit_threshold(board):
        return False
    if _num(_raw_value(rec, "zdf_d60")) is None:
        return False
    if _num(rec.get("price")) is None or _num(_raw_value(rec, "turnover_yi")) is None:
        return False
    return True


def score_features(feats: dict[str, Any], params: dict[str, Any] | None = None) -> float:
    params = params or PARAMS
    raw_order = params["raw_feature_order"]
    med = params["fill_median"]
    lo = params["clip_lo"]
    hi = params["clip_hi"]
    mu = params["mu"]
    sd = params["sd"]
    coef = params["coef_standardized"]
    miss_n = 0
    z: list[float] = []
    for i, f in enumerate(raw_order):
        v = _num(feats.get(f))
        if f in LOG_FEATURES and v is not None:
            v = math.log(max(v, 1e-6))
        if v is None:
            miss_n += 1
            v = float(med[i])
        v = min(max(float(v), float(lo[i])), float(hi[i]))
        z.append((v - float(mu[i])) / float(sd[i]) if sd[i] else 0.0)
    mc = params["missing_count"]
    z.append((miss_n - float(mc["mu"])) / float(mc["sd"]) if mc["sd"] else 0.0)
    logit = float(params["intercept"])
    for c, zi in zip(coef, z):
        logit += float(c) * zi
    if logit >= 0:
        return 1.0 / (1.0 + math.exp(-logit))
    e = math.exp(logit)
    return e / (1.0 + e)


def _tags(rec: dict[str, Any], feats: dict[str, Any], p: float) -> list[str]:
    board = str(rec.get("board") or "")
    lim = limit_threshold(board)
    tags: list[str] = []
    if feats.get("change_pct") is not None and feats["change_pct"] >= 0.7 * lim:
        tags.append("接近涨停")
    if feats.get("zdf_d5") is not None and feats["zdf_d5"] >= 8:
        tags.append("5日强动量")
    if feats.get("turnover_rate") is not None and feats["turnover_rate"] >= 10:
        tags.append("高换手")
    if feats.get("amplitude") is not None and feats["amplitude"] >= 0.08:
        tags.append("高振幅")
    if feats.get("float_cap_yi") is not None and feats["float_cap_yi"] <= 50:
        tags.append("小市值")
    if board in DUAL_BOARDS:
        tags.append("20cm")
    if p >= 0.10:
        tags.append("高分观察")
    return tags


def public_snapshot(universe: list[dict[str, Any]], short_term: dict[str, Any] | None = None) -> dict[str, Any]:
    short_term = short_term or {}
    meta = short_term.get("meta") or {}
    limit_up = {str(r.get("symbol") or "") for r in (short_term.get("limit_up") or []) if isinstance(r, dict)}
    scored: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
    for rec in universe or []:
        if not isinstance(rec, dict) or not passes_filters(rec, limit_up):
            continue
        feats = extract_features(rec)
        p = score_features(feats)
        scored.append((p, rec, feats))
    scored.sort(key=lambda x: (-x[0], -(x[2].get("turnover_yi") or 0.0), str(x[1].get("symbol") or "")))
    rows: list[dict[str, Any]] = []
    for i, (p, rec, feats) in enumerate(scored[:TOP_N], 1):
        rows.append(
            {
                "rank": i,
                "symbol": rec.get("symbol"),
                "code": rec.get("code"),
                "name": rec.get("name"),
                "board": rec.get("board"),
                "price": rec.get("price"),
                "change_pct": rec.get("change_pct"),
                "turnover_rate": rec.get("turnover_rate"),
                "volume_ratio": rec.get("volume_ratio"),
                "zdf_d5": feats.get("zdf_d5"),
                "zdf_d10": feats.get("zdf_d10"),
                "zdf_d20": feats.get("zdf_d20"),
                "zdf_d60": feats.get("zdf_d60"),
                "amplitude": feats.get("amplitude"),
                "turnover_yi": feats.get("turnover_yi"),
                "float_cap_yi": feats.get("float_cap_yi"),
                "is_dual": int(feats.get("is_dual") or 0),
                "model_score": round(p, 6),
                "watch_tags": _tags(rec, feats, p),
            }
        )
    return {
        "version": MODEL_VERSION,
        "model": "snapshot_logit_S0",
        "as_of": str(meta.get("trade_date") or ""),
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "candidate_count": len(scored),
        "top_n": TOP_N,
        "top20": rows,
        "auto_order": False,
        "score_note": "model_score 是未校准的 logistic 输出（0-1），只用于同池排序，不是次日涨停概率。",
        "research": {
            "target": "T日非涨停/非ST/可交易池 → 预测T+1涨停；仅观察",
            "oos_window": "2026-01-05..2026-12-25",
            "training_window": "2024-11-11..2025-12-24",
            "oos_top20_hit_pct": 9.664,
            "oos_top5_hit_pct": 11.513,
            "oos_base_rate_pct": 1.567,
            "oos_top20_lift": 6.168,
            "prod_proxy_top20_hit_pct": 9.391,
            "prod_proxy_top5_hit_pct": 11.092,
            "prod_proxy_base_rate_pct": 1.624,
            "prod_proxy_top20_lift": 5.781,
            "prod_proxy_top20_actionable_hit_pct": 9.139,
            "portfolio_warning": "快照模型可执行T+1开→T+2收组合OOS未赚钱（LOGIT_S0_top5 OOS 10万 -21.43%、MDD -45.19%）；只做命中率观察，不是交易策略。",
            "probability_note": "OOS整体预测均值1.08% vs 实际1.57%，Top20均值8.57% vs 实际9.66%；仅用于同池排序，不要当真实概率。",
        },
        "disclaimer": DISCLAIMER,
        "data_note": "全A可交易池（market_cache.universe eligible），T日收盘快照；冻结800研究样本训练，迁移到全A/实盘的命中率未实盘验证。",
    }

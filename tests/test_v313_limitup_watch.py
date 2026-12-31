from __future__ import annotations

import math

import pytest

from quantdesk import limitup_watch


def _raw(**overrides):
    raw = {
        "zdf_d5": 5.0,
        "zdf_d10": 6.0,
        "zdf_d20": 8.0,
        "zdf_d60": 12.0,
        "amplitude": 0.05,
        "float_cap_yi": 80.0,
        "turnover_yi": 6.0,
    }
    raw.update(overrides)
    return raw


def _stock(symbol: str, name: str, **overrides):
    rec = {
        "asset_class": "stock",
        "symbol": symbol,
        "code": symbol[-6:],
        "name": name,
        "board": "主板",
        "eligible": True,
        "price": 12.0,
        "change_pct": 3.0,
        "turnover_rate": 8.0,
        "volume_ratio": 1.8,
        "raw": _raw(),
    }
    rec.update(overrides)
    return rec


def test_watch_filters_top20_and_is_observation_only():
    valid = [
        _stock(
            "sh600000", "强动量样本", price=12.0, change_pct=6.0, turnover_rate=18.0, volume_ratio=2.2,
            raw=_raw(zdf_d5=20.0, zdf_d10=25.0, zdf_d20=30.0, zdf_d60=40.0, amplitude=0.12,
                     float_cap_yi=30.0, turnover_yi=18.0),
        )
    ]
    for i in range(1, 25):
        valid.append(
            _stock(f"sh60{i:04d}", f"样本{i:02d}", price=10.0 + i * 0.3, change_pct=2.0,
                   turnover_rate=6.0 + i * 0.1, raw=_raw(zdf_d5=4.0 + i * 0.2, zdf_d60=10.0 + i * 0.5,
                                                          float_cap_yi=60.0 + i, turnover_yi=4.0 + i * 0.2))
        )
    # Optional fields may be missing; the model imputes them with fit medians.
    optional_missing = _stock("sz000001", "缺可选字段", raw=_raw(zdf_d5=None, zdf_d10=None, amplitude=None))

    invalid = [
        _stock("sz000101", "ST测试"),
        _stock("sz000102", "退市测试"),
        _stock("sz000103", "不可交易", eligible=False),
        _stock("sz000104", "非涨停但入池", change_pct=9.5),
        _stock("sz000105", "超阈值", change_pct=10.0),
        _stock("sz000106", "缺60日", raw=_raw(zdf_d60=None)),
        _stock("sz000107", "缺成交额", raw=_raw(turnover_yi=None)),
        _stock("sz000108", "北交所", board="北交所"),
        {"asset_class": "fund", "symbol": "sh510300", "code": "510300", "name": "沪深300ETF", "board": "ETF",
         "eligible": True, "price": 4.0, "change_pct": 0.4, "raw": _raw()},
    ]
    universe = valid + [optional_missing] + invalid
    short_term = {
        "meta": {"trade_date": "2026-12-31"},
        "limit_up": [{"symbol": "sz000104", "name": "非涨停但入池"}],
    }

    out = limitup_watch.public_snapshot(universe, short_term)

    assert out["model"] == "snapshot_logit_S0"
    assert out["auto_order"] is False
    assert out["as_of"] == "2026-12-31"
    assert out["candidate_count"] == 26
    assert len(out["top20"]) == 20
    assert [row["rank"] for row in out["top20"]] == list(range(1, 21))
    probs = [row["model_score"] for row in out["top20"]]
    assert probs == sorted(probs, reverse=True)
    assert all(0.0 < p < 1.0 and math.isfinite(p) for p in probs)

    symbols = [row["symbol"] for row in out["top20"]]
    assert "sh600000" in symbols
    strong = next(row for row in out["top20"] if row["symbol"] == "sh600000")
    assert strong["rank"] == 1
    assert "高分观察" in strong["watch_tags"] and "5日强动量" in strong["watch_tags"]
    # Missing optional fields were imputed rather than dropping the candidate.
    assert out["candidate_count"] == 26 > len(out["top20"])

    for bad in invalid + [optional_missing]:
        assert bad["symbol"] not in symbols
    assert "不自动下单" in out["disclaimer"]
    assert "不是次日涨停概率" in out["score_note"]
    assert out["research"]["oos_top20_hit_pct"] == 9.664
    assert out["research"]["prod_proxy_top20_hit_pct"] == 9.391
    assert "未赚钱" in out["research"]["portfolio_warning"]


def test_watch_score_matches_feature_scorer_and_dual_board_threshold():
    rec = _stock(
        "sz300001", "创业板样本", board="创业板", change_pct=15.0,
        raw=_raw(zdf_d5=9.0, zdf_d10=15.0, zdf_d20=20.0, zdf_d60=28.0, amplitude=0.09,
                 float_cap_yi=45.0, turnover_yi=9.0),
    )
    assert limitup_watch.passes_filters(rec) is True
    feats = limitup_watch.extract_features(rec)
    assert feats["is_dual"] == 1.0
    assert limitup_watch.extract_features(_stock("sh600001", "主板样本"))["is_dual"] == 0.0
    score = limitup_watch.score_features(feats)
    assert 0.0 < score < 1.0
    assert "20cm" in limitup_watch._tags(rec, feats, score)


def test_empty_snapshot_is_safe_and_keeps_research_warning():
    out = limitup_watch.public_snapshot([], {})
    assert out["top20"] == []
    assert out["candidate_count"] == 0
    assert out["auto_order"] is False
    assert out["research"]["portfolio_warning"]
    assert "不自动下单" in out["disclaimer"]

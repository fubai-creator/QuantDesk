"""Deep factor layer: order flow, order book, volume heatmap, chips/main-cost, news/announcements sentiment.

All sources are public read-only endpoints. Slow data is cached in SQLite so page refreshes do not hammer upstreams.
"""

from __future__ import annotations

import concurrent.futures as cf
import contextlib
import hashlib
import html
import io
import json
import logging
import math
import re
import time
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import requests

from . import db
from .config import DEEP_WEIGHTS
from .market import is_trading_time, iso_now, now_cn

LOG = logging.getLogger("quantdesk.deep")

# ---------------------------------------------------------------------------
# Pure text / sentiment helpers
# ---------------------------------------------------------------------------
SEVERE_RISK_TERMS = [
    "立案", "调查", "行政处罚", "市场禁入", "退市风险", "终止上市", "暂停上市", "重大违法", "留置", "逮捕",
    "冻结", "司法拍卖", "失信被执行", "无法表示意见", "否定意见", "保留意见", "财务造假", "资金占用",
    "违规担保", "债券违约", "债务逾期", "破产重整", "预亏", "首亏", "续亏", "业绩预减", "商誉减值",
    "大额计提", "监管函", "警示函", "纪律处分", "公开谴责", "通报批评", "被处罚", "违法违规", "内幕交易",
]
WARNING_RISK_TERMS = [
    "问询函", "关注函", "减持", "解禁", "质押", "诉讼", "仲裁", "业绩下降", "中止", "终止", "风险提示",
    "异常波动", "更正", "补充公告", "延期回复", "辞职", "审计机构变更", "业绩下滑", "增收不增利", "亏损",
]
POSITIVE_TERMS = [
    "回购", "增持", "中标", "签订", "合同", "订单", "业绩预增", "预盈", "扭亏", "增长", "分红", "派息",
    "涨价", "提价", "获批", "注册证", "专利", "战略合作", "投资建设", "投产", "摘帽", "撤销风险警示",
    "股权激励", "员工持股", "突破", "创新高", "超预期", "机构调研", "接待", "中标", "落地", "提速",
]
ANALYST_SCORE = {
    "强烈推荐": 2.0, "买入": 1.8, "推荐": 1.5, "增持": 1.2, "强推": 2.0, "优于大市": 1.3,
    "跑赢行业": 1.3, "审慎推荐": 0.8, "谨慎推荐": 0.8, "中性": 0.0, "持有": 0.0, "同步大市": 0.0,
    "观望": 0.0, "减持": -1.5, "卖出": -2.0, "回避": -2.0,
}


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(text or "")))).strip()


def classify_news(title: str) -> dict[str, Any]:
    """Transparent keyword/rule sentiment. Returns matched terms so users can audit it."""

    title = str(title or "")
    severe = [w for w in SEVERE_RISK_TERMS if w in title]
    warnings = [w for w in WARNING_RISK_TERMS if w in title]
    positives = [w for w in POSITIVE_TERMS if w in title]
    # "终止减持" / "减持计划期限届满未减持" is not a negative event.
    if "减持" in warnings and any(x in title for x in ["未减持", "不减持", "终止减持", "提前终止减持", "减持计划期限届满"]):
        warnings = [w for w in warnings if w != "减持"]
        positives = [*positives, "减持计划结束"]
    if "质押" in warnings and any(x in title for x in ["解除质押", "提前解除质押", "解除部分质押", "解除股份质押"]):
        warnings = [w for w in warnings if w != "质押"]
        positives = [*positives, "解除质押"]
    if "亏损" in warnings and any(x in title for x in ["弥补亏损", "扭亏"]):
        warnings = [w for w in warnings if w != "亏损"]
        positives = [*positives, "弥补亏损"]
    if "终止" in warnings and any(x in title for x in ["终止减持", "终止回购", "终止股份回购"]):
        # Termination of a buyback is a negative; termination of a reduction plan is not.
        if "回购" in title:
            severe = [*severe, "终止回购"]
            warnings = [w for w in warnings if w != "终止"]
        else:
            warnings = [w for w in warnings if w != "终止"]
    if severe:
        level, sentiment = 2, "risk"
    elif len(warnings) > len(positives):
        level, sentiment = 1, "negative"
    elif positives and not warnings:
        level, sentiment = 0, "positive"
    elif positives and warnings:
        level, sentiment = 1, "positive"
    elif warnings:
        level, sentiment = 1, "negative"
    else:
        level, sentiment = 0, "neutral"
    return {"sentiment": sentiment, "risk_level": level, "positive_terms": positives, "warning_terms": warnings, "severe_terms": severe}


def analyze_news(notices: list[dict[str, Any]], media: list[dict[str, Any]], research: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    """Score recent media/announcement sentiment and analyst ratings. Scores are 0–100."""

    now = now or now_cn()
    today = now.date()
    pos_w = risk_w = 0.0
    counts = {"positive": 0, "neutral": 0, "negative": 0, "risk": 0}
    severe_recent: list[dict[str, Any]] = []
    warnings_out: list[dict[str, Any]] = []
    combined: list[dict[str, Any]] = []
    for kind, rows, half_life, max_age in [("notice", notices, 14.0, 45), ("media", media, 4.0, 14)]:
        for row in rows:
            title = str(row.get("title") or "")
            cls = classify_news(title)
            published = str(row.get("published_at") or row.get("date") or "")
            try:
                dt = datetime.fromisoformat(published.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                try:
                    dt = datetime.strptime(published[:10], "%Y-%m-%d")
                except ValueError:
                    dt = now.replace(tzinfo=None)
            age = max(0.0, (now.replace(tzinfo=None) - dt).total_seconds() / 86400.0)
            if age > max_age:
                continue
            weight = math.exp(-age / half_life)
            counts[cls["sentiment"]] += 1
            if cls["risk_level"] >= 2:
                risk_w += weight * 3.0
                if age <= 14:
                    severe_recent.append({**row, "kind": kind, "date": published, **cls})
            elif cls["risk_level"] == 1:
                risk_w += weight * 1.0
                warnings_out.append({**row, "kind": kind, "date": published, **cls})
            if cls["sentiment"] == "positive":
                pos_w += weight * 1.5
            if cls["risk_level"] >= 1 and cls["sentiment"] == "risk":
                pass
            combined.append({"kind": kind, "date": published, "title": title, "source": row.get("source") or "", "url": row.get("url") or "", "sentiment": cls["sentiment"], "risk_level": cls["risk_level"], **cls})
    raw = pos_w - risk_w
    base = 50.0 + 22.0 * math.tanh(raw * 0.55)
    # Analyst rating is a slower sentiment overlay.
    reports = sorted(research, key=lambda r: str(r.get("published_at") or ""), reverse=True)
    latest = reports[0] if reports else None
    analyst_bias: float | None = None
    analyst_adj = 0.0
    recent_reports = []
    for r in reports:
        try:
            dt = datetime.strptime(str(r.get("published_at") or "")[:10], "%Y-%m-%d")
            age = (now.replace(tzinfo=None) - dt).total_seconds() / 86400.0
        except ValueError:
            age = 9999
        if 0 <= age <= 365:
            recent_reports.append(r)
    if recent_reports:
        rating = str(recent_reports[0].get("rating") or "")
        analyst_bias = ANALYST_SCORE.get(rating)
        if analyst_bias is None:
            if "买入" in rating or "推荐" in rating:
                analyst_bias = 1.2
            elif "增持" in rating:
                analyst_bias = 1.0
            elif "减持" in rating or "卖出" in rating:
                analyst_bias = -1.5
            else:
                analyst_bias = 0.0
        analyst_adj = analyst_bias * 2.8
    score = float(np.clip(base + analyst_adj, 0, 100))
    if severe_recent:
        score = min(score, 38.0)
    bias = "positive" if score >= 58 else ("negative" if score <= 42 else "neutral")
    if severe_recent:
        bias = "risk"
    # Dedupe by title, latest first.
    seen = set()
    deduped = []
    for it in sorted(combined, key=lambda x: str(x["date"]), reverse=True):
        k = it["title"]
        if k in seen:
            continue
        seen.add(k)
        deduped.append(it)
    return {
        "score": round(score, 1),
        "bias": bias,
        "sentiment_raw": round(raw, 3),
        "positive_count": counts["positive"],
        "negative_count": counts["negative"],
        "risk_count": counts["risk"],
        "neutral_count": counts["neutral"],
        "risk_level": 2 if severe_recent else (1 if warnings_out else 0),
        "severe_recent_count": len(severe_recent),
        "severe_recent": [{"kind": x["kind"], "date": x["date"], "title": x["title"], "url": x.get("url") or "", "terms": x.get("severe_terms") or []} for x in severe_recent[:5]],
        "risk_warnings": [{"kind": x["kind"], "date": x["date"], "title": x["title"], "url": x.get("url") or "", "terms": [*x.get("warning_terms", []), *x.get("severe_terms", [])]} for x in warnings_out[:6]],
        "analyst_rating": (latest or {}).get("rating") or None,
        "analyst_institution": (latest or {}).get("institution") or None,
        "analyst_date": (latest or {}).get("published_at") or None,
        "analyst_bias": analyst_bias,
        "analyst_count_1y": len(recent_reports),
        "industry": (latest or {}).get("industry") or None,
        "media": media[:6],
        "notices": notices[:6],
        "research": research[:4],
        "items": deduped[:12],
    }


# ---------------------------------------------------------------------------
# Fetch + SQLite cache adapters
# ---------------------------------------------------------------------------
def _fresh(symbol: str, kind: str, ttl: float, error_ttl: float = 450.0) -> bool:
    with db.read_conn() as conn:
        row = conn.execute("SELECT fetched_at,status FROM deep_fetch_log WHERE symbol=? AND kind=?", (symbol, kind)).fetchone()
    if not row:
        return False
    try:
        age = (now_cn() - datetime.fromisoformat(row["fetched_at"])).total_seconds()
    except ValueError:
        return False
    return abs(age) < (ttl if row["status"] == "ok" else error_ttl)


def _mark(symbol: str, kind: str, status: str, error: str = "") -> None:
    with db.write_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO deep_fetch_log(symbol,kind,fetched_at,status,error) VALUES (?,?,?,?,?)", (symbol, kind, iso_now(), status, error[:300]))


def fetch_batch_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """One batch request: five-level bid/ask, outer/inner volume, VWAP. Only read-only public quote data."""

    out: dict[str, dict[str, Any]] = {}
    for start in range(0, len(symbols), 80):
        chunk = symbols[start : start + 80]
        try:
            r = requests.get("https://qt.gtimg.cn/q=" + ",".join(chunk), timeout=15, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
            r.raise_for_status()
            r.encoding = "gbk"
            text = r.text
        except Exception as exc:  # noqa: BLE001
            LOG.warning("batch quote unavailable: %s", exc)
            continue
        for piece in text.split(";"):
            if '="' not in piece:
                continue
            left, payload = piece.split('="', 1)
            sym = left.strip().split("_")[-1]
            f = payload.strip('"\r\n ').split("~")
            if len(f) < 52 or not f[3]:
                continue
            try:
                price = float(f[3])
                outer = float(f[7] or 0)
                inner = float(f[8] or 0)
                bids, asks = [], []
                for idx in (9, 11, 13, 15, 17):
                    p, v = f[idx], f[idx + 1] if idx + 1 < len(f) else ""
                    if p and v and float(v) > 0:
                        bids.append({"price": float(p), "volume": float(v)})
                for idx in (19, 21, 23, 25, 27):
                    p, v = f[idx], f[idx + 1] if idx + 1 < len(f) else ""
                    if p and v and float(v) > 0:
                        asks.append({"price": float(p), "volume": float(v)})
                bid5 = sum(x["volume"] for x in bids)
                ask5 = sum(x["volume"] for x in asks)
                def opt(i: int) -> float | None:
                    try:
                        return float(f[i]) if i < len(f) and f[i] not in ("", None) else None
                    except (TypeError, ValueError):
                        return None
                out[sym] = {
                    "symbol": sym,
                    "price": price,
                    "prev_close": float(f[4]) if f[4] else None,
                    "open": float(f[5]) if f[5] else None,
                    "volume": float(f[6] or 0),
                    "outer_volume": outer,
                    "inner_volume": inner,
                    "net_active_volume": outer - inner,
                    "active_buy_ratio": round(outer / (outer + inner), 4) if outer + inner > 0 else None,
                    "bids": bids,
                    "asks": asks,
                    "bid5_volume": bid5,
                    "ask5_volume": ask5,
                    "queue_imbalance": round((bid5 - ask5) / (bid5 + ask5), 4) if bid5 + ask5 > 0 else None,
                    "weicha_lots": round(bid5 - ask5, 0),
                    "vwap": float(f[51]) if f[51] and float(f[51]) > 0 else None,
                    "quote_time": f[30],
                    "name": "".join(f[1].split()),
                    "asset_type": f[61] if len(f) > 61 else "",
                    "amount_wan": opt(37), "turnover_rate": opt(38), "pe": opt(39), "pb": opt(46),
                    "amplitude": opt(43), "total_cap_yi": opt(45), "float_cap_yi": opt(44),
                    "volume_ratio": opt(49), "zdf_y": opt(62), "zdf_d5": opt(63), "zdf_d10": opt(69),
                    "zdf_d20": opt(70), "zdf_d60": opt(75), "zdf_w52": opt(79), "change_pct": opt(32),
                }
            except (TypeError, ValueError, IndexError):
                continue
    return out


def get_flow_history(symbol: str, allow_fetch: bool = True) -> tuple[list[dict[str, Any]], str]:
    """Sina four-tier money flow (super/large/medium/small), cached. Returns (rows, quality)."""

    kind = "sina_flow"
    ttl = 14400.0
    with db.read_conn() as conn:
        cached = [dict(x) for x in conn.execute("SELECT * FROM fund_flow_daily WHERE symbol=? ORDER BY trade_date ASC", (symbol,)).fetchall()]
    if cached and _fresh(symbol, kind, ttl):
        return cached, "cache"
    if not allow_fetch:
        return cached, ("cache_fallback" if cached else "unavailable")
    if not _fresh(symbol, kind, ttl):
        try:
            url = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_lscjfb"
            r = requests.get(url, params={"page": 1, "num": 120, "sort": "opendate", "asc": 0, "daima": symbol}, timeout=12, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"})
            r.raise_for_status()
            raw = r.json()
            if not isinstance(raw, list) or not raw:
                raise ValueError("empty Sina money flow")
            parsed = [row for row in (_sina_flow_tuple(symbol, x) for x in raw) if row is not None]
            with db.write_conn() as conn:
                conn.executemany("INSERT OR REPLACE INTO fund_flow_daily(symbol,trade_date,close,change_pct,main_net,main_net_pct,super_large_net,super_large_pct,large_net,large_pct,medium_net,medium_pct,small_net,small_pct) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", parsed)
            _mark(symbol, kind, "ok")
            with db.read_conn() as conn:
                cached = [dict(x) for x in conn.execute("SELECT * FROM fund_flow_daily WHERE symbol=? ORDER BY trade_date ASC", (symbol,)).fetchall()]
            return cached, "sina_live"
        except Exception as exc:  # noqa: BLE001
            _mark(symbol, kind, "error", f"{type(exc).__name__}: {exc}")
            LOG.warning("Sina money flow failed %s: %s", symbol, exc)
    return cached, ("cache_fallback" if cached else "unavailable")


def _sina_flow_tuple(symbol: str, x: dict[str, Any]) -> tuple[Any, ...] | None:
    """Parse one Sina MoneyFlow row without discarding close/change/percent fields.

    Sina returns raw yuan amounts plus ``trade``/``changeratio`` and
    ``netamount``/``ratioamount``.  The old writer stored close/change and all
    percentage fields as NULL, which made downstream models silently lose the
    date alignment and forced every consumer to re-derive units.  We keep the
    schema's existing units (flow amounts in 万元, percentage fields as percent
    values) and derive turnover from netamount/ratioamount when available.
    Missing/zero inputs stay NULL rather than inventing a 0% reading.
    """

    def num(key: str) -> float | None:
        try:
            v = x.get(key)
            return None if v in (None, "") else float(v)
        except (TypeError, ValueError):
            return None

    d = str(x.get("opendate") or "")[:10]
    if not d:
        return None
    close = num("trade")
    change_ratio = num("changeratio")
    change_pct = change_ratio * 100.0 if change_ratio is not None else None
    r0y, r1y, r2y, r3y = (num(k) or 0.0 for k in ("r0_net", "r1_net", "r2_net", "r3_net"))
    r0, r1, r2, r3 = (v / 10000.0 for v in (r0y, r1y, r2y, r3y))
    net_y = num("netamount")
    ratio = num("ratioamount")
    # ratioamount is netamount / turnover (fraction).  Both are usually negative
    # or positive together; abs keeps turnover positive.  Fall back to the sum of
    # the four tiers when netamount is unavailable.
    if net_y is None:
        net_y = r0y + r1y + r2y + r3y
    turnover_y = abs(net_y / ratio) if ratio not in (None, 0.0) and net_y not in (None, 0.0) else 0.0

    def pct(v_wan: float) -> float | None:
        if turnover_y <= 0:
            return None
        return round(v_wan * 10000.0 / turnover_y * 100.0, 4)

    main_wan = r0 + r1
    return (
        symbol,
        d,
        round(close, 4) if close is not None else None,
        round(change_pct, 4) if change_pct is not None else None,
        main_wan,
        pct(main_wan),
        r0,
        pct(r0),
        r1,
        pct(r1),
        r2,
        pct(r2),
        r3,
        pct(r3),
    )


def _fetch_minute_rows(symbol: str) -> list[dict[str, Any]]:
    url = "https://web.ifzq.gtimg.cn/appstock/app/day/query"
    r = requests.get(url, params={"code": symbol}, timeout=15, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
    r.raise_for_status()
    payload = r.json()
    days = ((payload.get("data") or {}).get(symbol) or {}).get("data") or []
    if not days:
        raise ValueError("no minute data")
    rows: list[dict[str, Any]] = []
    for day in days:
        raw_date = str(day.get("date") or "")
        if len(raw_date) != 8:
            continue
        date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
        prev_v = prev_a = 0.0
        day_map: dict[str, tuple[float, float, float]] = {}
        for line in day.get("data") or []:
            parts = str(line).split()
            if len(parts) < 4:
                continue
            tm, p, cv, ca = parts[0], parts[1], parts[2], parts[3]
            if not ("0930" <= tm <= "1500"):
                continue
            try:
                price, cum_v, cum_a = float(p), float(cv), float(ca)
            except ValueError:
                continue
            dv, da = max(0.0, cum_v - prev_v), max(0.0, cum_a - prev_a)
            prev_v, prev_a = cum_v, cum_a
            if dv > 0 and price > 0:
                day_map[tm] = (price, dv, da)
        for tm, (price, dv, da) in day_map.items():
            rows.append({"symbol": symbol, "trade_date": date, "minute": f"{tm[:2]}:{tm[2:]}", "price": price, "volume": dv, "amount": da})
    return rows


def get_minute_data(symbol: str, allow_fetch: bool = True) -> tuple[list[dict[str, Any]], str]:
    kind = "tencent_minute"
    ttl = 300.0 if is_trading_time() else 21600.0
    with db.read_conn() as conn:
        cached = [dict(x) for x in conn.execute("SELECT symbol,trade_date,minute,price,volume,amount FROM minute_bars WHERE symbol=? ORDER BY trade_date ASC,minute ASC", (symbol,)).fetchall()]
    if cached and _fresh(symbol, kind, ttl):
        return cached, "cache"
    if not allow_fetch:
        return cached, ("cache_fallback" if cached else "unavailable")
    if not _fresh(symbol, kind, ttl):
        try:
            rows = _fetch_minute_rows(symbol)
            if not rows:
                raise ValueError("no usable minute rows")
            dates = sorted({x["trade_date"] for x in rows})
            with db.write_conn() as conn:
                conn.execute("DELETE FROM minute_bars WHERE symbol=?", (symbol,))
                conn.executemany("INSERT OR REPLACE INTO minute_bars(symbol,trade_date,minute,price,volume,amount) VALUES (:symbol,:trade_date,:minute,:price,:volume,:amount)", rows)
            _mark(symbol, kind, "ok")
            with db.read_conn() as conn:
                cached = [dict(x) for x in conn.execute("SELECT symbol,trade_date,minute,price,volume,amount FROM minute_bars WHERE symbol=? ORDER BY trade_date ASC,minute ASC", (symbol,)).fetchall()]
            return cached, "tencent_live"
        except Exception as exc:  # noqa: BLE001
            _mark(symbol, kind, "error", f"{type(exc).__name__}: {exc}")
            LOG.warning("Tencent minute failed %s: %s", symbol, exc)
    return cached, ("cache_fallback" if cached else "unavailable")


def get_notices(symbol: str, force: bool = False, allow_fetch: bool = True) -> list[dict[str, Any]]:
    kind = "notices"
    ttl = 1800.0 if is_trading_time() else 7200.0
    with db.read_conn() as conn:
        cached = [dict(x) for x in conn.execute("SELECT * FROM news_items WHERE symbol=? AND kind='notice' ORDER BY published_at DESC", (symbol,)).fetchall()]
    if cached and _fresh(symbol, kind, ttl) and not force:
        return cached
    if _fresh(symbol, kind, ttl, error_ttl=450) and not force:
        return cached
    if not allow_fetch and not force:
        return cached
    try:
        now = now_cn()
        params = {
            "sr": "-1", "page_size": "100", "page_index": "1", "ann_type": "A", "client_source": "web", "f_node": "0", "s_node": "0",
            "stock_list": symbol[-6:], "begin_time": (now.date() - timedelta(days=50)).strftime("%Y%m%d"), "end_time": now.strftime("%Y%m%d"),
        }
        r = requests.get("https://np-anotice-stock.eastmoney.com/api/security/ann", params=params, timeout=12, headers={"User-Agent": "Mozilla/5.0", "Referer": f"https://data.eastmoney.com/notices/stock/{symbol[-6:]}.html"})
        r.raise_for_status()
        rows = ((r.json().get("data") or {}).get("list") or [])
        out = []
        fetched_at = iso_now()
        for x in rows:
            title = _strip_tags(x.get("title") or "")
            date = str(x.get("notice_date") or "")[:10]
            if not title or not date:
                continue
            cols = x.get("columns") or [{}]
            url = "https://data.eastmoney.com/notices/detail/" + symbol[-6:] + "/" + str(x.get("art_code") or "") + ".html"
            cls = classify_news(title)
            out.append({"id": hashlib.sha1(f"{symbol}|notice|{x.get('art_code')}|{title}".encode()).hexdigest(), "symbol": symbol, "kind": "notice", "published_at": date, "title": title, "source": str((cols[0] or {}).get("column_name") or "交易所公告"), "url": url, "risk_level": cls["risk_level"], "sentiment": cls["sentiment"], "summary": "；".join([*cls["positive_terms"], *cls["warning_terms"], *cls["severe_terms"]])[:200], "fetched_at": fetched_at})
        with db.write_conn() as conn:
            conn.execute("DELETE FROM news_items WHERE symbol=? AND kind='notice'", (symbol,))
            conn.executemany("INSERT OR REPLACE INTO news_items(id,symbol,kind,published_at,title,source,url,risk_level,sentiment,summary,fetched_at) VALUES (:id,:symbol,:kind,:published_at,:title,:source,:url,:risk_level,:sentiment,:summary,:fetched_at)", out)
        _mark(symbol, kind, "ok")
        return sorted(out, key=lambda x: x["published_at"], reverse=True)
    except Exception as exc:  # noqa: BLE001
        _mark(symbol, kind, "error", f"{type(exc).__name__}: {exc}")
        LOG.warning("notices failed %s: %s", symbol, exc)
        return cached


def get_media_news(symbol: str, name: str, allow_fetch: bool = True) -> list[dict[str, Any]]:
    kind = "media_news"
    ttl = 900.0 if is_trading_time() else 3600.0
    with db.read_conn() as conn:
        cached = [dict(x) for x in conn.execute("SELECT * FROM news_items WHERE symbol=? AND kind='media' ORDER BY published_at DESC", (symbol,)).fetchall()]
    if cached and _fresh(symbol, kind, ttl):
        return cached
    if _fresh(symbol, kind, ttl, error_ttl=300):
        return cached
    if not allow_fetch:
        return cached
    try:
        from urllib.parse import quote
        from curl_cffi import requests as cffi_requests

        keyword = name or symbol[-6:]
        inner = {"uid": "", "keyword": keyword, "type": ["cmsArticleWebOld"], "client": "web", "clientType": "web", "clientVersion": "curr", "param": {"cmsArticleWebOld": {"searchScope": "default", "sort": "default", "pageIndex": 1, "pageSize": 10, "preTag": "", "postTag": ""}}}
        params = {"cb": "jQuery35101792940631092459_1764599530165", "param": json.dumps(inner, ensure_ascii=False), "_": str(int(time.time() * 1000))}
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/142.0 Safari/537.36", "Referer": "https://so.eastmoney.com/news/s?keyword=" + quote(keyword)}
        # Eastmoney search endpoint's certificate chain is problematic behind this host's proxy;
        # the request is read-only public news. No credentials are sent.
        r = cffi_requests.get("https://search-api-web.eastmoney.com/search/jsonp", params=params, headers=headers, verify=False, impersonate="chrome", timeout=15)
        txt = r.text
        start, end = txt.find("("), txt.rfind(")")
        payload = json.loads(txt[start + 1 : end]) if start >= 0 and end > start else {}
        rows = ((payload.get("result") or {}).get("cmsArticleWebOld") or [])
        out = []
        fetched_at = iso_now()
        for x in rows:
            title = _strip_tags(x.get("title") or "")
            content = _strip_tags(x.get("content") or "")
            if not title:
                continue
            # Keep news actually related to the issuer (search can return loose matches).
            if name and name not in title and name not in content and symbol[-6:] not in content:
                continue
            date = str(x.get("date") or "")
            url = str(x.get("url") or "")
            if url.startswith("//"):
                url = "https:" + url
            cls = classify_news(title)
            out.append({"id": hashlib.sha1(f"{symbol}|media|{url}|{title}".encode()).hexdigest(), "symbol": symbol, "kind": "media", "published_at": date, "title": title, "source": str(x.get("mediaName") or "财经媒体"), "url": url, "risk_level": cls["risk_level"], "sentiment": cls["sentiment"], "summary": content[:220], "fetched_at": fetched_at})
        if not out and not cached:
            raise ValueError("no relevant media rows")
        with db.write_conn() as conn:
            conn.execute("DELETE FROM news_items WHERE symbol=? AND kind='media'", (symbol,))
            conn.executemany("INSERT OR REPLACE INTO news_items(id,symbol,kind,published_at,title,source,url,risk_level,sentiment,summary,fetched_at) VALUES (:id,:symbol,:kind,:published_at,:title,:source,:url,:risk_level,:sentiment,:summary,:fetched_at)", out)
        _mark(symbol, kind, "ok")
        return sorted(out, key=lambda x: x["published_at"], reverse=True)
    except Exception as exc:  # noqa: BLE001
        _mark(symbol, kind, "error", f"{type(exc).__name__}: {exc}")
        LOG.warning("media news failed %s: %s", symbol, exc)
        return cached


def _safe_float(v: Any) -> float | None:
    try:
        if v is None or (isinstance(v, float) and not math.isfinite(v)):
            return None
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def get_research(symbol: str, force: bool = False, allow_fetch: bool = True) -> list[dict[str, Any]]:
    kind = "research"
    ttl = 43200.0
    with db.read_conn() as conn:
        cached = [dict(x) for x in conn.execute("SELECT * FROM research_reports WHERE symbol=? ORDER BY published_at DESC", (symbol,)).fetchall()]
    if cached and _fresh(symbol, kind, ttl) and not force:
        return cached
    if _fresh(symbol, kind, ttl, error_ttl=1800) and not force:
        return cached
    if not allow_fetch and not force:
        return cached
    try:
        import akshare as ak

        with contextlib.redirect_stderr(io.StringIO()):
            df = ak.stock_research_report_em(symbol=symbol[-6:])
        out = []
        fetched_at = iso_now()
        if df is not None and not df.empty:
            df = df.copy()
            df["日期"] = df["日期"].astype(str).str[:10]
            df = df.sort_values("日期", ascending=False).head(8)
            for _, row in df.iterrows():
                date = str(row.get("日期") or "")[:10]
                title = str(row.get("报告名称") or "")
                inst = str(row.get("机构") or "")
                rating = str(row.get("东财评级") or "")
                if not date or not title:
                    continue
                rid = hashlib.sha1(f"{symbol}|{date}|{inst}|{title}".encode()).hexdigest()
                out.append({"id": rid, "symbol": symbol, "published_at": date, "institution": inst, "rating": rating, "title": title, "industry": str(row.get("行业") or ""), "eps_2026": _safe_float(row.get("2026-盈利预测-收益")), "eps_2027": _safe_float(row.get("2027-盈利预测-收益")), "pe_2026": _safe_float(row.get("2026-盈利预测-市盈率")), "url": str(row.get("报告PDF链接") or ""), "fetched_at": fetched_at})
        with db.write_conn() as conn:
            conn.execute("DELETE FROM research_reports WHERE symbol=?", (symbol,))
            conn.executemany("INSERT OR REPLACE INTO research_reports(id,symbol,published_at,institution,rating,title,industry,eps_2026,eps_2027,pe_2026,url,fetched_at) VALUES (:id,:symbol,:published_at,:institution,:rating,:title,:industry,:eps_2026,:eps_2027,:pe_2026,:url,:fetched_at)", out)
        _mark(symbol, kind, "ok")
        return out
    except Exception as exc:  # noqa: BLE001
        _mark(symbol, kind, "error", f"{type(exc).__name__}: {exc}")
        LOG.warning("research failed %s: %s", symbol, exc)
        return cached


def _warm_slow(item: dict[str, Any]) -> None:
    sym, name = item["symbol"], item["name"]
    get_flow_history(sym)
    get_notices(sym)
    get_media_news(sym, name)
    get_research(sym)


# ---------------------------------------------------------------------------
# Market-level mood: limit-up / broken-board / prior-day limit-up follow-through
# ---------------------------------------------------------------------------
def get_market_sentiment(trade_date: str = "20261225") -> dict[str, Any]:
    """trade_date format YYYYMMDD. Cached in SQLite; optional enrichment, fails gracefully."""

    with db.read_conn() as conn:
        row = conn.execute("SELECT payload_json,fetched_at FROM market_sentiment WHERE trade_date=?", (trade_date,)).fetchone()
    ttl = 300.0 if is_trading_time() else 21600.0
    if row:
        try:
            age = abs((now_cn() - datetime.fromisoformat(row["fetched_at"])).total_seconds())
            if age < ttl and "limit_up_rows" in (json.loads(row["payload_json"]) if row and row["payload_json"] else {}):
                d = json.loads(row["payload_json"])
                d["source"] = "cache"
                return d
        except Exception:  # noqa: BLE001
            pass
    try:
        import akshare as ak

        def _quiet(fn):
            def run():
                with contextlib.redirect_stderr(io.StringIO()):
                    return fn()
            return run

        # The three Eastmoney pool endpoints are independent; fetch them concurrently.
        with cf.ThreadPoolExecutor(max_workers=3, thread_name_prefix="qd-zt") as pool:
            f_zt = pool.submit(_quiet(lambda: ak.stock_zt_pool_em(date=trade_date)))
            f_zb = pool.submit(_quiet(lambda: ak.stock_zt_pool_zbgc_em(date=trade_date)))
            f_prev = pool.submit(_quiet(lambda: ak.stock_zt_pool_previous_em(date=trade_date)))
            zt = f_zt.result()
            zb = f_zb.result()
            prev = f_prev.result()
        zt_n, zb_n = len(zt), len(zb)
        if zt_n + zb_n == 0:
            raise ValueError("empty limit pools")
        broken_rate = zb_n / (zt_n + zb_n) * 100.0
        max_boards = 1
        highest_names: list[str] = []
        if "连板数" in zt.columns and not zt.empty:
            vals = pd.to_numeric(zt["连板数"], errors="coerce").fillna(1)
            max_boards = int(vals.max())
            highest_names = [str(x) for x in zt.loc[vals == max_boards, "名称"].head(4).tolist()]
        prev_chg = pd.to_numeric(prev.get("涨跌幅"), errors="coerce").dropna() if prev is not None and not prev.empty else pd.Series(dtype=float)
        prev_avg = float(prev_chg.mean()) if len(prev_chg) else 0.0
        prev_up_ratio = float((prev_chg > 0).mean() * 100.0) if len(prev_chg) else 0.0
        # Yesterday's limit-up stocks that hit the limit again today (board-aware threshold).
        prev_again = 0
        if prev is not None and not prev.empty and "涨跌幅" in prev.columns:
            for _, pr in prev.iterrows():
                try:
                    chg = float(pr.get("涨跌幅"))
                    pcode = str(pr.get("代码") or "").split(".")[0].zfill(6)
                    pname = str(pr.get("名称") or "").upper()
                    if pcode.startswith(("300", "301", "688", "689")):
                        th = 20.0
                    elif "ST" in pname:
                        th = 5.0
                    else:
                        th = 10.0
                    if chg >= th - 0.3:
                        prev_again += 1
                except (TypeError, ValueError):
                    continue
        boards_dist: dict[str, int] = {}
        limit_up_rows: list[dict[str, Any]] = []
        if "连板数" in zt.columns and not zt.empty:
            vals = pd.to_numeric(zt["连板数"], errors="coerce").fillna(1).astype(int)
            boards_dist = {str(int(k)): int(v) for k, v in vals.value_counts().sort_index().items()}
            for _, zr in zt.iterrows():
                try:
                    boards = int(pd.to_numeric(zr.get("连板数"), errors="coerce") or 1)
                except (TypeError, ValueError):
                    boards = 1
                code = str(zr.get("代码") or "").split(".")[0].zfill(6)
                def _fnum(v: Any) -> float | None:
                    try:
                        f = float(v)
                        return f if math.isfinite(f) else None
                    except (TypeError, ValueError):
                        return None
                seal = _fnum(zr.get("封板资金"))
                amount = _fnum(zr.get("成交额"))
                float_cap = _fnum(zr.get("流通市值"))
                limit_up_rows.append({
                    "code": code,
                    "symbol": ("sh" if code.startswith("6") else "sz") + code,
                    "name": str(zr.get("名称") or ""),
                    "price": _fnum(zr.get("最新价")),
                    "change_pct": _fnum(zr.get("涨跌幅")),
                    "boards": boards,
                    "seal_wan": round((seal or 0.0) / 10000.0, 1) if seal is not None else None,
                    "broken": int(_fnum(zr.get("炸板次数")) or 0),
                    "turnover_rate": _fnum(zr.get("换手率")),
                    "industry": str(zr.get("所属行业") or ""),
                    "amount_yi": round((amount or 0.0) / 1e8, 2) if amount is not None else None,
                    "float_cap_yi": round((float_cap or 0.0) / 1e8, 2) if float_cap is not None else None,
                    "first_seal": str(zr.get("首次封板时间") or ""),
                })
            limit_up_rows.sort(key=lambda x: (-int(x.get("boards") or 1), -(x.get("seal_wan") or 0.0), x.get("code") or ""))
            limit_up_rows = limit_up_rows[:60]
        broken_score = float(np.interp(broken_rate, [0, 10, 20, 30, 40, 50, 60, 80], [100, 90, 80, 68, 56, 42, 28, 10]))
        prev_score = float(np.interp(prev_avg, [-5, -3, -1.5, 0, 2, 4, 7], [0, 20, 40, 55, 72, 90, 100]))
        height_score = float(np.interp(max_boards, [1, 2, 3, 4, 5, 6, 8, 12], [20, 35, 55, 70, 82, 92, 100, 95]))
        micro = round(0.40 * broken_score + 0.35 * prev_score + 0.25 * height_score, 1)
        out = {
            "available": True, "trade_date": trade_date, "limit_up_pool": zt_n, "broken_board_pool": zb_n, "broken_rate_pct": round(broken_rate, 1),
            "max_boards": max_boards, "highest_board_names": highest_names, "prev_limit_up_count": int(len(prev_chg)), "prev_limit_up_avg_chg_pct": round(prev_avg, 2),
            "prev_limit_up_up_ratio_pct": round(prev_up_ratio, 1), "prev_limit_up_again_limit": prev_again,
            "boards_distribution": boards_dist, "limit_up_rows": limit_up_rows,
            "micro_sentiment_score": micro, "broken_score": round(broken_score, 1),
            "follow_through_score": round(prev_score, 1), "height_score": round(height_score, 1), "source": "东方财富涨跌停池（经 AKShare）", "fetched_at": iso_now(),
        }
        with db.write_conn() as conn:
            conn.execute("INSERT OR REPLACE INTO market_sentiment(trade_date,payload_json,fetched_at) VALUES (?,?,?)", (trade_date, json.dumps(out, ensure_ascii=False), out["fetched_at"]))
        return out
    except Exception as exc:  # noqa: BLE001
        LOG.warning("market sentiment pools unavailable: %s", exc)
        return {"available": False, "trade_date": trade_date, "error": f"{type(exc).__name__}: {exc}", "source": "unavailable"}


def apply_market_sentiment(breadth: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Blend base breadth temperature with limit-pool micro sentiment. Falls back to base when unavailable."""

    b = dict(breadth)
    b["temperature_base"] = breadth.get("temperature")
    if not extra.get("available"):
        b["micro_sentiment"] = {"available": False, "reason": "涨跌停池暂不可用，保留基础温度"}
        return b
    base = float(breadth["temperature"])
    micro = float(extra["micro_sentiment_score"])
    temp = round(0.82 * base + 0.18 * micro, 1)
    b["temperature"] = temp
    b["micro_sentiment"] = extra
    if temp >= 70:
        regime, label, multiplier = "risk_on", "情绪进攻", 1.0
        advice = "赚钱效应扩散，可按自身风险预算参与；追高与集中仓位不是一律禁止，但应结合位置、筹码与止损控制节奏。"
    elif temp >= 50:
        regime, label, multiplier = "neutral", "震荡均衡", 0.75
        advice = "结构性行情，控制总仓位，只做评分靠前且量价确认的标的。"
    elif temp >= 30:
        regime, label, multiplier = "cautious", "偏弱谨慎", 0.55
        advice = "赚钱效应偏弱，降低单笔风险预算，聚焦最强相对强度，不抄弱势股。"
    else:
        regime, label, multiplier = "risk_off", "冰点防守", 0.40
        advice = "普跌/冰点：以防守为主，小仓试错或等待情绪修复；避免摊低成本，优先保住本金。"
    b.update({"regime": regime, "regime_label": label, "risk_multiplier": multiplier, "advice": advice})
    return b


# ---------------------------------------------------------------------------
# Pure quantitative computation for chips, cost, heatmap and order flow
# ---------------------------------------------------------------------------
def _pct_rank(values: list[float | None]) -> list[float]:
    valid = [(i, float(v)) for i, v in enumerate(values) if v is not None and math.isfinite(float(v))]
    if not valid:
        return [50.0] * len(values)
    out = [50.0] * len(values)
    arr = sorted(v for _, v in valid)
    n = len(arr)
    for i, v in valid:
        less = sum(1 for x in arr if x < v)
        equal = sum(1 for x in arr if x == v)
        out[i] = ((less + 0.5 * (equal - 1)) / max(1, n - 1)) * 100.0 if n > 1 else 50.0
    return out


def compute_heatmap(minute_rows: list[dict[str, Any]], current_price: float, *, price_bins: int = 24, time_slots: int = 24) -> dict[str, Any]:
    """Aggregate real minute volume into price×intraday-time heatmap (5 latest sessions), plus volume profile."""

    if not minute_rows:
        return {"available": False, "reason": "分钟数据暂不可用", "matrix": [], "price_levels": [], "volume_profile": []}
    dates = sorted({r["trade_date"] for r in minute_rows})[-5:]
    rows = [r for r in minute_rows if r["trade_date"] in dates]
    prices = [float(r["price"]) for r in rows]
    lo, hi = min(prices), max(prices)
    if hi <= lo:
        hi = lo * 1.005 + 0.005
    pad = (hi - lo) * 0.025
    lo -= pad
    hi += pad
    edges = np.linspace(lo, hi, price_bins + 1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    matrix = np.zeros((price_bins, time_slots), dtype=float)
    # 24 ten-minute slots: morning 09:30-11:30, afternoon 13:00-15:00.
    slot_of = {}
    for idx in range(12):
        start = 9 * 60 + 30 + idx * 10
        slot_of[idx] = f"{start // 60:02d}:{start % 60:02d}"
    for idx in range(12):
        start = 13 * 60 + idx * 10
        slot_of[12 + idx] = f"{start // 60:02d}:{start % 60:02d}"

    for r in rows:
        hm = str(r["minute"]).split(":")
        try:
            minute_of_day = int(hm[0]) * 60 + int(hm[1])
        except (ValueError, IndexError):
            continue
        if 9 * 60 + 30 <= minute_of_day <= 11 * 60 + 30:
            slot = min(11, max(0, (minute_of_day - (9 * 60 + 30)) // 10))
        elif 13 * 60 <= minute_of_day <= 15 * 60:
            slot = 12 + min(11, max(0, (minute_of_day - 13 * 60) // 10))
        else:
            continue
        price = float(r["price"])
        b = min(price_bins - 1, max(0, int((price - lo) / (hi - lo) * price_bins)))
        matrix[b, slot] += float(r["volume"])
    profile = matrix.sum(axis=1)
    total = float(profile.sum()) or 1.0
    norm = np.rint(matrix / matrix.max() * 100).astype(int) if matrix.max() > 0 else np.zeros_like(matrix, dtype=int)
    # Point of control and 70% value area around it.
    poc_idx = int(np.argmax(profile))
    order = list(np.argsort(profile)[::-1])
    chosen = []
    acc = 0.0
    for i in order:
        chosen.append(int(i))
        acc += float(profile[i])
        if acc >= total * 0.70:
            break
    va_low = float(centers[min(chosen)]) if chosen else float(centers[poc_idx])
    va_high = float(centers[max(chosen)]) if chosen else float(centers[poc_idx])
    return {
        "available": True,
        "dates": dates,
        "session_count": len(dates),
        "price_min": round(float(edges[0]), 3),
        "price_max": round(float(edges[-1]), 3),
        "price_bins": price_bins,
        "time_slots": time_slots,
        "slot_labels": [slot_of[i] for i in range(time_slots)],
        "price_levels": [round(float(x), 3) for x in centers],
        "matrix_pct": norm.tolist(),
        "volume_profile_pct": [round(float(v / profile.max() * 100), 1) if profile.max() > 0 else 0.0 for v in profile],
        "poc_price": round(float(centers[poc_idx]), 3),
        "value_area_low": round(va_low, 3),
        "value_area_high": round(va_high, 3),
        "current_price": round(current_price, 3),
        "minute_rows": len(rows),
        "total_minute_volume": round(total, 0),
        "source": "腾讯证券近5个交易日分钟行情（本地聚合，量能做相对热度）",
    }


def _vwap_series(h: pd.DataFrame) -> np.ndarray:
    high, low, close, volume = h["high"].to_numpy(float), h["low"].to_numpy(float), h["close"].to_numpy(float), h["volume"].to_numpy(float)
    amount = h["amount_wan"].to_numpy(float) if "amount_wan" in h.columns else np.full(len(h), np.nan)
    ratio = amount * 10000.0 / np.where(volume > 0, volume, np.nan)
    typical = (high + low + close) / 3.0
    out = typical.copy()
    for i in range(len(h)):
        r = ratio[i]
        if not math.isfinite(r):
            continue
        if low[i] * 0.75 <= r <= high[i] * 1.25:
            out[i] = r
        elif low[i] * 7.5 <= r <= high[i] * 12.5:
            out[i] = r / 100.0
    return out


def compute_chip_and_cost(history: pd.DataFrame, flow_rows: list[dict[str, Any]], current_price: float, bins: int = 32) -> dict[str, Any]:
    """Estimate chip distribution from daily turnover + triangular volume-at-price, and main-force average cost from flow-weighted VWAP.

    These are model estimates, not actual account-level holdings data.
    """

    h = history.copy().sort_values("date").reset_index(drop=True)
    for c in ["open", "high", "low", "close", "volume"]:
        h[c] = pd.to_numeric(h[c], errors="coerce")
    if "turnover_rate" not in h.columns:
        h["turnover_rate"] = np.nan
    if "amount_wan" not in h.columns:
        h["amount_wan"] = np.nan
    h["turnover_rate"] = pd.to_numeric(h["turnover_rate"], errors="coerce")
    h["amount_wan"] = pd.to_numeric(h["amount_wan"], errors="coerce")
    h = h.dropna(subset=["open", "high", "low", "close", "volume"]).tail(160).reset_index(drop=True)
    if h.empty:
        return {"available": False, "reason": "历史K线不足"}
    vwap = _vwap_series(h)
    close = h["close"].to_numpy(float)
    high, low = h["high"].to_numpy(float), h["low"].to_numpy(float)
    amount = h["amount_wan"].fillna(0).to_numpy(float)
    # ---- amount-weighted VWAP windows (use amount when available, otherwise typical price) ----
    def win_vwap(n: int) -> float:
        k = min(n, len(h))
        if amount[-k:].sum() > 0:
            return float(np.average(vwap[-k:], weights=amount[-k:]))
        return float(np.mean(vwap[-k:]))

    vwap5, vwap10, vwap20 = win_vwap(5), win_vwap(10), win_vwap(20)
    # ---- main-force average cost: weight daily VWAP by positive main net inflow in last 20 sessions ----
    flow_by_date = {str(x.get("trade_date") or ""): x for x in flow_rows}
    common = [(i, str(h.loc[i, "date"]), flow_by_date[str(h.loc[i, "date"])]) for i in range(len(h)) if str(h.loc[i, "date"]) in flow_by_date]
    common20 = common[-20:]
    main_cost = None
    method = ""
    coverage = 0
    if common20:
        flow_main = [max(0.0, float(x[2].get("main_net") or 0)) for x in common20]
        coverage = len(common20)
        if sum(flow_main) > 0 and coverage >= 3:
            main_cost = float(np.average([vwap[x[0]] for x in common20], weights=flow_main))
            method = f"近{coverage}个交易日主力净流入额加权VWAP（新浪四档口径）"
        elif amount[-coverage:].sum() > 0:
            main_cost = float(np.average([vwap[x[0]] for x in common20], weights=amount[[x[0] for x in common20]]))
            method = f"近{coverage}日成交额加权VWAP（区间内无主力净流入，回退口径）"
    if main_cost is None:
        main_cost = vwap20
        method = "20日成交额加权VWAP（多档资金历史暂不可用，回退口径）"
    main_premium = (current_price / main_cost - 1.0) * 100.0 if main_cost else None

    # ---- large-order (smart money) average cost / average unrealized profit / floating P&L ----
    def pnl_profile(key: str, window: int = 20) -> dict[str, Any] | None:
        sub = common[-window:]
        if len(sub) < 2:
            return None
        pairs = [(float(vwap[x[0]]), float(x[2].get(key) or 0)) for x in sub]
        pos = [(vw, val) for vw, val in pairs if val > 0]
        neg = [(vw, val) for vw, val in pairs if val < 0]
        total_w = sum(val for _, val in pos)
        if total_w > 0:
            avg_cost = sum(vw * val for vw, val in pos) / total_w
            profit_pct = (current_price / avg_cost - 1.0) * 100.0
            pnl_per_share = current_price - avg_cost
            float_pnl_wan = sum(val * (current_price / vw - 1.0) for vw, val in pos)
        else:
            avg_cost = profit_pct = pnl_per_share = float_pnl_wan = None
        avg_in = (sum(val for _, val in pos) / len(pos)) if pos else 0.0
        avg_out = (sum(val for _, val in neg) / len(neg)) if neg else 0.0
        if avg_out < 0:
            ratio = min(6.0, avg_in / abs(avg_out))
        else:
            ratio = 6.0 if avg_in > 0 else 0.0
        return {
            "window": len(sub), "positive_days": len(pos), "negative_days": len(neg),
            "avg_cost": round(avg_cost, 3) if avg_cost is not None else None,
            "avg_profit_pct": round(profit_pct, 2) if profit_pct is not None else None,
            "avg_pnl_per_share": round(pnl_per_share, 3) if pnl_per_share is not None else None,
            "float_pnl_wan": round(float_pnl_wan, 1) if float_pnl_wan is not None else None,
            "avg_inflow_wan": round(avg_in, 1), "avg_outflow_wan": round(avg_out, 1), "avg_inflow_outflow_ratio": round(ratio, 2),
        }

    super20, large20, main20 = pnl_profile("super_large_net"), pnl_profile("large_net"), pnl_profile("main_net")
    super60, large60, main60 = pnl_profile("super_large_net", 60), pnl_profile("large_net", 60), pnl_profile("main_net", 60)
    main20 = main20 or {"avg_cost": round(main_cost, 3), "avg_profit_pct": round(main_premium, 2) if main_premium is not None else None, "avg_pnl_per_share": round(current_price - main_cost, 3), "avg_inflow_wan": 0.0, "avg_outflow_wan": 0.0, "avg_inflow_outflow_ratio": 0.0}
    # Positive large-order floating profit is supportive only up to a point: a 30%+ profit
    # cushion also means potential profit-taking supply.
    profit_points = [-20, -10, -3, 0, 3, 8, 15, 25, 40, 60]
    profit_vals = [0, 15, 35, 55, 100, 96, 82, 52, 18, 3]
    if super20 and large20 and main20.get("avg_cost") is not None:
        super_u = float(np.interp(super20["avg_profit_pct"], profit_points, profit_vals)) if super20.get("avg_profit_pct") is not None else 50.0
        large_u = float(np.interp(large20["avg_profit_pct"], profit_points, profit_vals)) if large20.get("avg_profit_pct") is not None else 50.0
        main_u = float(np.interp(main20["avg_profit_pct"], profit_points, profit_vals)) if main20.get("avg_profit_pct") is not None else 50.0
        ratio_u = float(np.interp(main20.get("avg_inflow_outflow_ratio", 0.0), [0, 0.5, 0.8, 1.0, 1.3, 1.8, 2.5, 4, 6], [8, 22, 42, 58, 76, 90, 100, 92, 85]))
        smart_money_score = float(np.clip(0.35 * super_u + 0.30 * large_u + 0.20 * main_u + 0.15 * ratio_u, 0, 100))
        smart_components = {"super_large_avg_profit": round(super_u, 1), "large_avg_profit": round(large_u, 1), "main_avg_profit": round(main_u, 1), "avg_inflow_outflow": round(ratio_u, 1), "basis": "20d_large_order_flow_vwap"}
    else:
        smart_money_score = 50.0
        smart_components = {"basis": "multi_tier_history_unavailable", "neutral": 50.0}

    # ---- chip distribution ----
    pmin, pmax = float(np.min(low)), float(np.max(high))
    if pmax <= pmin:
        pmax = pmin * 1.01 + 0.01
    edges = np.linspace(pmin - 0.002 * pmin, pmax + 0.002 * pmin, bins + 1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    chips = np.zeros(bins, dtype=float)
    chips[int(np.argmin(np.abs(centers - vwap[0])))] = 1.0
    for i in range(len(h)):
        tr = h.loc[i, "turnover_rate"]
        if not math.isfinite(float(tr)) or tr <= 0:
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
    chips = chips / max(chips.sum(), 1e-12)
    chip_avg = float(np.sum(centers * chips))
    below = np.where(centers <= current_price)[0]
    profit_ratio = float(np.sum(chips[: below[-1] + 1]) * 100.0) if len(below) else 0.0
    cdf = np.cumsum(chips)
    q05 = float(centers[min(bins - 1, int(np.searchsorted(cdf, 0.05)))])
    q50 = float(centers[min(bins - 1, int(np.searchsorted(cdf, 0.50)))])
    q95 = float(centers[min(bins - 1, int(np.searchsorted(cdf, 0.95)))])
    conc90 = (q95 - q05) / q50 * 100.0 if q50 > 0 else 0.0
    # V3.14: high profit-ratio is not equally risky at every price position.  Add the
    # share of chips in the lower third of the 90% chip range and the current price
    # position inside the 160-day high/low range; the service combines these with
    # run-up / extension to separate "low breakout with locked chips" from
    # "extended run with dispersed chips and little bottom support".
    bottom_cut = q05 + 0.35 * (q95 - q05)
    bottom_chip_pct = float(np.sum(chips[centers <= bottom_cut]) * 100.0)
    price_position_pct = ((current_price - pmin) / (pmax - pmin) * 100.0) if pmax > pmin else 50.0
    # ---- chip factor score ----
    cost_u = float(np.interp(main_premium if main_premium is not None else 0.0, [-15, -8, -3, 0, 3, 8, 15, 25, 40], [0, 20, 45, 80, 100, 96, 78, 42, 8]))
    profit_u = float(np.interp(profit_ratio, [0, 10, 25, 40, 55, 70, 85, 95, 100], [15, 25, 45, 70, 88, 100, 95, 72, 40]))
    conc_u = float(np.interp(conc90, [3, 6, 10, 15, 22, 32, 50, 80], [100, 95, 85, 70, 55, 38, 20, 5]))
    if current_price > vwap5 > vwap10 > vwap20:
        trend_u = 100.0
    elif current_price > vwap5 > vwap20:
        trend_u = 85.0
    elif current_price > vwap20 and vwap5 > vwap20:
        trend_u = 75.0
    elif current_price > vwap20:
        trend_u = 60.0
    elif current_price > vwap10:
        trend_u = 45.0
    else:
        trend_u = 25.0
    chip_score = float(np.clip(0.40 * cost_u + 0.30 * profit_u + 0.20 * conc_u + 0.10 * trend_u, 0, 100))
    return {
        "available": True,
        "chip_score": round(chip_score, 1),
        "components": {"main_cost_position": round(cost_u, 1), "profit_ratio": round(profit_u, 1), "concentration": round(conc_u, 1), "vwap_alignment": round(trend_u, 1)},
        "smart_money_score": round(smart_money_score, 1),
        "smart_money_components": smart_components,
        "main_avg_cost": round(main_cost, 3),
        "main_avg_profit_pct": round(main_premium, 2) if main_premium is not None else None,
        "main_avg_pnl_per_share": round(current_price - main_cost, 3),
        "main_avg_inflow_wan": main20.get("avg_inflow_wan", 0.0),
        "main_avg_outflow_wan": main20.get("avg_outflow_wan", 0.0),
        "main_inflow_outflow_ratio": main20.get("avg_inflow_outflow_ratio", 0.0),
        "super_avg_cost": super20.get("avg_cost") if super20 else None,
        "super_avg_profit_pct": super20.get("avg_profit_pct") if super20 else None,
        "super_avg_pnl_per_share": super20.get("avg_pnl_per_share") if super20 else None,
        "super_float_pnl_wan": super20.get("float_pnl_wan") if super20 else None,
        "super_avg_inflow_wan": super20.get("avg_inflow_wan") if super20 else None,
        "super_avg_outflow_wan": super20.get("avg_outflow_wan") if super20 else None,
        "super_inflow_outflow_ratio": super20.get("avg_inflow_outflow_ratio") if super20 else None,
        "super_positive_days_20": super20.get("positive_days") if super20 else None,
        "large_avg_cost": large20.get("avg_cost") if large20 else None,
        "large_avg_profit_pct": large20.get("avg_profit_pct") if large20 else None,
        "large_avg_pnl_per_share": large20.get("avg_pnl_per_share") if large20 else None,
        "large_float_pnl_wan": large20.get("float_pnl_wan") if large20 else None,
        "large_avg_inflow_wan": large20.get("avg_inflow_wan") if large20 else None,
        "large_avg_outflow_wan": large20.get("avg_outflow_wan") if large20 else None,
        "large_inflow_outflow_ratio": large20.get("avg_inflow_outflow_ratio") if large20 else None,
        "large_positive_days_20": large20.get("positive_days") if large20 else None,
        "super_avg_cost_60": super60.get("avg_cost") if super60 else None,
        "super_avg_profit_pct_60": super60.get("avg_profit_pct") if super60 else None,
        "large_avg_cost_60": large60.get("avg_cost") if large60 else None,
        "large_avg_profit_pct_60": large60.get("avg_profit_pct") if large60 else None,
        "main_avg_cost_60": main60.get("avg_cost") if main60 else None,
        "main_avg_profit_pct_60": main60.get("avg_profit_pct") if main60 else None,
        "main_cost_estimate": round(main_cost, 3),
        "main_cost_premium_pct": round(main_premium, 2) if main_premium is not None else None,
        "main_cost_method": method,
        "main_cost_coverage_days": coverage,
        "vwap5": round(vwap5, 3), "vwap10": round(vwap10, 3), "vwap20": round(vwap20, 3),
        "chip_avg_cost": round(chip_avg, 3),
        "chip_median_cost": round(q50, 3),
        "profit_ratio_pct": round(profit_ratio, 1),
        "overhead_supply_pct": round(max(0.0, 100.0 - profit_ratio), 1),
        "concentration90_width_pct": round(conc90, 1),
        "bottom_chip_pct": round(bottom_chip_pct, 1),
        "price_position_pct": round(price_position_pct, 1),
        "bottom_chip_rule": "筹码分布 q05–q95 价格带下三分之一的筹码权重（越高=底部筹码越多）",
        "price_position_rule": "现价在近160个交易日高低区间中的位置（0=区间低点，100=区间高点）",
        "chip_price_range": [round(float(centers[0]), 3), round(float(centers[-1]), 3)],
        "chip_poc_price": round(float(centers[int(np.argmax(chips))]), 3),
        "distribution": [{"price": round(float(p), 3), "weight_pct": round(float(w) * 100.0, 3)} for p, w in zip(centers, chips)],
        "method_note": "筹码分布由日换手率与日内三角分布近似。大单/超大单/主力平均成本=近20日正净流入额加权当日VWAP；平均获利=现价相对该成本；平均每股浮盈=现价−成本；估算浮盈=Σ正净流入额×(现价/当日VWAP−1)。未计中途卖出与调仓，均为模型估算，不是真实账户持仓成本或已实现盈亏。",
    }


def compute_order_flow_raw(item: dict[str, Any], quote: dict[str, Any], flow_rows: list[dict[str, Any]], history: pd.DataFrame) -> dict[str, Any]:
    r = item.get("raw") or {}
    h = history.copy().sort_values("date").reset_index(drop=True)
    for c in ["close", "amount_wan"]:
        if c in h.columns:
            h[c] = pd.to_numeric(h[c], errors="coerce")
    amt_map = {str(d): float(a) for d, a in zip(h.get("date", []), h.get("amount_wan", [])) if pd.notna(a)} if "amount_wan" in h.columns else {}
    close_map = {str(d): float(v) for d, v in zip(h.get("date", []), h.get("close", [])) if pd.notna(v)} if "close" in h.columns else {}
    rows = sorted(flow_rows, key=lambda x: str(x.get("trade_date") or ""))
    active = quote.get("active_buy_ratio")
    queue = quote.get("queue_imbalance")
    out: dict[str, Any] = {
        "available": True,
        "active_buy_ratio": active,
        "active_sell_ratio": round(1 - active, 4) if active is not None else None,
        "net_active_volume": quote.get("net_active_volume"),
        "outer_volume": quote.get("outer_volume"), "inner_volume": quote.get("inner_volume"),
        "bid5_volume": quote.get("bid5_volume"), "ask5_volume": quote.get("ask5_volume"),
        "queue_imbalance": queue, "weicha_lots": quote.get("weicha_lots"),
        "bids": quote.get("bids") or [], "asks": quote.get("asks") or [],
        "vwap_today": quote.get("vwap") or r.get("vwap"),
        "quote_time": quote.get("quote_time"),
        "main_net_wan": r.get("main_net_wan"), "main_net_rate_pct": r.get("main_net_rate_pct"),
        "main_net_5d_wan": r.get("main_net_5d_wan"), "main_net_5d_rate_pct": r.get("main_net_5d_rate_pct"),
        "multi_tier_available": False,
        "flow_date": None, "flow_info_date": None, "flow_lag_sessions": None, "flow_is_stale": None,
    }
    if rows:
        def g(row: dict[str, Any], key: str) -> float:
            try:
                return float(row.get(key) or 0)
            except (TypeError, ValueError):
                return 0.0
        last = rows[-1]
        last_date = str(last.get("trade_date") or "")
        amt_today = amt_map.get(last_date) or 0.0
        # Sina's four-tier history is published hours after the close (and can lag
        # more than one session for an individual symbol), while Tencent's quote and
        # main-flow figures are for the current/latest session.  Expose both dates so
        # the scorecard/UI never presents a previous session's super-large flow as
        # "today", and so future models can gate on point-in-time availability.
        qt = str(quote.get("quote_time") or "")
        quote_date = f"{qt[:4]}-{qt[4:6]}-{qt[6:8]}" if len(qt) >= 8 and qt[:8].isdigit() else ""
        flow_history_dates = sorted(set(close_map) | ({quote_date} if quote_date else set()) | ({last_date} if last_date else set()))
        info_date = flow_history_dates[-1] if flow_history_dates else None
        lag_sessions = sum(1 for d in flow_history_dates if last_date and info_date and last_date < d <= info_date) if info_date else None
        super_today, large_today, medium_today, small_today = g(last, "super_large_net"), g(last, "large_net"), g(last, "medium_net"), g(last, "small_net")
        main_today = super_today + large_today
        out.update(
            {
                "multi_tier_available": True,
                "flow_date": last_date,
                "flow_info_date": info_date,
                "flow_lag_sessions": lag_sessions,
                "flow_is_stale": (lag_sessions > 0) if lag_sessions is not None else None,
                "latest": {"main_net_wan": round(main_today, 1), "super_large_net_wan": round(super_today, 1), "large_net_wan": round(large_today, 1), "medium_net_wan": round(medium_today, 1), "small_net_wan": round(small_today, 1), "amount_wan": round(amt_today, 1) if amt_today else None},
                "super_intensity_pct": round(super_today / amt_today * 100, 3) if amt_today else None,
                "large_intensity_pct": round(large_today / amt_today * 100, 3) if amt_today else None,
                "main_sina_intensity_pct": round(main_today / amt_today * 100, 3) if amt_today else None,
                "retail_net_wan": round(medium_today + small_today, 1),
            }
        )
        def window_stats(n: int) -> dict[str, Any]:
            w = rows[-n:]
            amt_sum = sum(amt_map.get(str(x.get("trade_date") or ""), 0.0) for x in w)
            sup = sum(g(x, "super_large_net") for x in w)
            lar = sum(g(x, "large_net") for x in w)
            med = sum(g(x, "medium_net") for x in w)
            sml = sum(g(x, "small_net") for x in w)
            main = sup + lar
            return {
                "days": len(w), "main_net_wan": round(main, 1), "super_large_net_wan": round(sup, 1), "large_net_wan": round(lar, 1), "retail_net_wan": round(med + sml, 1),
                "main_intensity_pct": round(main / amt_sum * 100, 3) if amt_sum else None, "super_intensity_pct": round(sup / amt_sum * 100, 3) if amt_sum else None,
                "main_positive_days": sum(1 for x in w if g(x, "super_large_net") + g(x, "large_net") > 0),
                "super_positive_days": sum(1 for x in w if g(x, "super_large_net") > 0),
            }
        w5, w10 = window_stats(5), window_stats(10)
        out["window5"] = w5
        out["window10"] = w10
        main_streak = super_streak = 0
        for x in reversed(rows):
            if g(x, "super_large_net") + g(x, "large_net") > 0:
                main_streak += 1
            else:
                break
        for x in reversed(rows):
            if g(x, "super_large_net") > 0:
                super_streak += 1
            else:
                break
        out["main_inflow_streak"] = main_streak
        out["super_inflow_streak"] = super_streak
        # Acceleration: average daily main intensity last 3 days versus prior 3 days.
        def avg_intensity(sub: list[dict[str, Any]]) -> float | None:
            a = sum(amt_map.get(str(x.get("trade_date") or ""), 0.0) for x in sub)
            if not a:
                return None
            return sum(g(x, "super_large_net") + g(x, "large_net") for x in sub) / a * 100.0
        if len(rows) >= 6:
            last3, prev3 = avg_intensity(rows[-3:]), avg_intensity(rows[-6:-3])
            out["flow_accel_pct"] = round(last3 - prev3, 3) if last3 is not None and prev3 is not None else None
        else:
            out["flow_accel_pct"] = None
        # Price/flow divergence over last 5 sessions using Tencent closes (never Sina trade price).
        dates5 = [str(x.get("trade_date") or "") for x in rows[-5:]]
        known = [close_map.get(d) for d in dates5 if close_map.get(d) is not None]
        ret5 = (known[-1] / known[0] - 1.0) * 100.0 if len(known) >= 2 and known[0] else None
        out["price_5d_ret_for_divergence_pct"] = round(ret5, 2) if ret5 is not None else None
        if ret5 is not None:
            if ret5 > 1 and w5["main_net_wan"] < 0:
                out["flow_divergence"] = "价涨资金流出（顶背离风险）"
                out["flow_divergence_bias"] = -1
            elif ret5 < -1 and w5["main_net_wan"] > 0:
                out["flow_divergence"] = "价跌资金流入（承接迹象）"
                out["flow_divergence_bias"] = 1
            else:
                out["flow_divergence"] = "量价与资金同向"
                out["flow_divergence_bias"] = 0
    return out


def score_order_flow(raw_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cross-sectional order-flow score. Weights depend on whether multi-tier history is available."""

    def vals(key: str) -> list[float | None]:
        res = []
        for r in raw_list:
            if key == "super_intensity_pct":
                v = r.get(key)
            elif key == "super_5d_intensity":
                v = (r.get("window5") or {}).get("super_intensity_pct")
            elif key == "super_positive_days":
                v = (r.get("window5") or {}).get("super_positive_days") if r.get("multi_tier_available") else None
            elif key == "main_positive_days":
                v = (r.get("window5") or {}).get("main_positive_days") if r.get("multi_tier_available") else None
            else:
                v = r.get(key)
            res.append(v if isinstance(v, (int, float)) and math.isfinite(float(v)) else None)
        return res

    def rank_comp(key: str) -> list[float]:
        return _pct_rank([None if v is None else float(v) for v in vals(key)])

    comp = {
        "main_rate_today": rank_comp("main_net_rate_pct"),
        "main_rate_5d": rank_comp("main_net_5d_rate_pct"),
        "super_today": rank_comp("super_intensity_pct"),
        "super_5d": rank_comp("super_5d_intensity"),
        "main_persistence": rank_comp("main_positive_days"),
        "super_persistence": rank_comp("super_positive_days"),
        "accel": rank_comp("flow_accel_pct"),
    }
    out: list[dict[str, Any]] = []
    for i, r in enumerate(raw_list):
        active = r.get("active_buy_ratio")
        queue = r.get("queue_imbalance")
        active_u = float(np.interp(active, [0.30, 0.40, 0.45, 0.50, 0.55, 0.62, 0.72, 0.85], [0, 20, 40, 60, 82, 100, 92, 72])) if active is not None else 50.0
        queue_u = float(np.interp(queue, [-1, -0.7, -0.4, -0.15, 0, 0.15, 0.4, 0.7, 1], [5, 15, 30, 48, 58, 72, 88, 100, 90])) if queue is not None else 50.0
        comps: dict[str, float] = {}
        if r.get("multi_tier_available"):
            score = (
                comp["main_rate_today"][i] * 0.10 + comp["main_rate_5d"][i] * 0.12 + comp["super_today"][i] * 0.15 + comp["super_5d"][i] * 0.15
                + comp["main_persistence"][i] * 0.08 + comp["super_persistence"][i] * 0.08 + comp["accel"][i] * 0.10 + active_u * 0.12 + queue_u * 0.10
            )
            comps = {"主力当日强度": round(comp["main_rate_today"][i], 1), "5日主力强度": round(comp["main_rate_5d"][i], 1), "超大单当日": round(comp["super_today"][i], 1), "超大单5日": round(comp["super_5d"][i], 1), "主力持续性": round(comp["main_persistence"][i], 1), "超大单持续性": round(comp["super_persistence"][i], 1), "资金加速度": round(comp["accel"][i], 1), "主动买盘": round(active_u, 1), "五档委比": round(queue_u, 1), "data_quality": "multi_tier"}
        else:
            score = comp["main_rate_today"][i] * 0.35 + comp["main_rate_5d"][i] * 0.30 + active_u * 0.22 + queue_u * 0.13
            comps = {"主力当日强度": round(comp["main_rate_today"][i], 1), "5日主力强度": round(comp["main_rate_5d"][i], 1), "主动买盘": round(active_u, 1), "五档委比": round(queue_u, 1), "data_quality": "quote_plus_snapshot"}
        res = dict(r)
        res["score"] = round(float(np.clip(score, 0, 100)), 1)
        res["components"] = comps
        if res["score"] >= 68:
            res["bias"] = "strong_inflow"
        elif res["score"] >= 55:
            res["bias"] = "inflow"
        elif res["score"] >= 42:
            res["bias"] = "neutral"
        elif res.get("flow_divergence_bias") == -1:
            res["bias"] = "divergence"
        else:
            res["bias"] = "outflow"
        out.append(res)
    return out


def _single_order_flow_score(raw: dict[str, Any]) -> float:
    """Absolute score for an arbitrary on-demand stock (no cross-section available)."""

    def util(v: Any, points: list[float], vals: list[float]) -> float:
        return float(np.interp(float(v), points, vals)) if isinstance(v, (int, float)) and math.isfinite(float(v)) else 50.0

    main_today = util(raw.get("main_net_rate_pct"), [-5, -2, 0, 2, 5, 8, 12, 20], [0, 20, 40, 60, 82, 95, 100, 90])
    main5 = util(raw.get("main_net_5d_rate_pct"), [-3, -1, 0, 1, 3, 6, 10, 18], [0, 20, 40, 60, 82, 95, 100, 88])
    active_u = util(None if raw.get("active_buy_ratio") is None else raw["active_buy_ratio"] * 100, [30, 40, 45, 50, 55, 62, 72, 85], [0, 20, 40, 60, 82, 100, 92, 72])
    queue_u = util(None if raw.get("queue_imbalance") is None else raw["queue_imbalance"] * 100, [-100, -70, -40, -15, 0, 15, 40, 70, 100], [5, 15, 30, 48, 58, 72, 88, 100, 90])
    if raw.get("multi_tier_available"):
        super_t = util(raw.get("super_intensity_pct"), [-5, -2, 0, 2, 5, 9, 15, 25], [0, 15, 35, 58, 78, 94, 100, 88])
        w5 = raw.get("window5") or {}
        super5 = util(w5.get("super_intensity_pct"), [-4, -1, 0, 1, 3, 6, 10, 18], [0, 18, 35, 55, 78, 94, 100, 88])
        main_p = util(w5.get("main_positive_days"), [0, 1, 2, 3, 4, 5], [10, 30, 50, 70, 88, 100])
        super_p = util(w5.get("super_positive_days"), [0, 1, 2, 3, 4, 5], [10, 30, 50, 70, 88, 100])
        accel = util(raw.get("flow_accel_pct"), [-5, -2, 0, 2, 5, 10], [0, 25, 50, 72, 90, 100])
        return float(np.clip(0.12 * main_today + 0.12 * main5 + 0.16 * super_t + 0.16 * super5 + 0.09 * main_p + 0.09 * super_p + 0.08 * accel + 0.10 * active_u + 0.08 * queue_u, 0, 100))
    return float(np.clip(0.32 * main_today + 0.28 * main5 + 0.24 * active_u + 0.16 * queue_u, 0, 100))


def _assemble_one(item: dict[str, Any], history: pd.DataFrame | None, quote: dict[str, Any], flow_rows: list[dict[str, Any]], minute_rows: list[dict[str, Any]], notices: list[dict[str, Any]], media: list[dict[str, Any]], research: list[dict[str, Any]]) -> dict[str, Any]:
    price = float(item.get("price") or item.get("raw", {}).get("price") or 0.0)
    h = history if history is not None else pd.DataFrame()
    if price <= 0 and not h.empty:
        price = float(h["close"].iloc[-1])
    chip = compute_chip_and_cost(h, flow_rows, price) if not h.empty else {"available": False, "chip_score": 50.0, "main_cost_estimate": None, "distribution": []}
    heatmap = compute_heatmap(minute_rows, price)
    if chip.get("available"):
        chip["heatmap"] = heatmap
    raw_flow = compute_order_flow_raw(item, quote, flow_rows, h) if not h.empty else {"available": False}
    news = analyze_news(notices, media, research)
    return {"order_flow_raw": raw_flow, "chip": chip, "news": news}


def enrich_shortlist(items: list[dict[str, Any]], histories: dict[str, pd.DataFrame], *, max_workers: int = 12, warm_budget: float = 3.0, minute_budget: float = 12.0) -> list[dict[str, Any]]:
    """Attach deep evidence and scores to the technical shortlist.

    Slow upstreams (historical money flow, notices, media, research) are cached in SQLite and
    warmed in the background *after* assembly, so one slow news request can never block the
    whole market refresh and background JSON/DB work cannot slow the CPU-bound assembly via
    the GIL. Assembly uses the cache only; the next refresh picks up whatever the background
    warmers filled in. Quotes and technicals are always waited for; minute bars get a bounded
    concurrent budget (24 workers) and the rest continue in the background.
    """

    if not items:
        return items
    started = time.time()
    symbols = [x["symbol"] for x in items]
    quotes = fetch_batch_quotes(symbols)
    LOG.info("deep stage quotes(%d): %.1fs", len(symbols), time.time() - started)
    # Minute bars: concurrent fetch with a bounded budget. Whatever is not ready keeps warming
    # in the background and will be picked up by the next refresh.
    minute_pool = cf.ThreadPoolExecutor(max_workers=min(32, max(8, len(symbols))), thread_name_prefix="qd-minute")
    minute_futs = [minute_pool.submit(get_minute_data, s) for s in symbols]
    deadline = time.time() + max(0.0, float(minute_budget))
    minute_done = 0
    for fut in minute_futs:
        remain = max(0.0, deadline - time.time())
        try:
            fut.result(timeout=remain)
            minute_done += 1
        except cf.TimeoutError:
            break
    minute_pool.shutdown(wait=False)
    LOG.info(
        "deep stage minutes(%d): minute_done=%d %.1fs (remaining minutes continue in background)",
        len(items), minute_done, time.time() - started,
    )
    tmp: list[dict[str, Any]] = []
    def _assemble_cached(item: dict[str, Any]) -> dict[str, Any]:
        sym = item["symbol"]
        # Cache-only reads: never block the refresh on a slow upstream here.
        flow_rows, _ = get_flow_history(sym, allow_fetch=False)
        minute_rows, _ = get_minute_data(sym, allow_fetch=False)
        notices = get_notices(sym, allow_fetch=False)
        media = get_media_news(sym, item["name"], allow_fetch=False)
        research = get_research(sym, allow_fetch=False)
        return _assemble_one(item, histories.get(sym), quotes.get(sym, {}), flow_rows, minute_rows, notices, media, research)

    # Chip/heatmap/order-flow assembly is CPU-heavy (Python/pandas); thread-parallel assembly
    # was slower due to the GIL, so keep it sequential but cache-only.
    tmp = [_assemble_cached(item) for item in items]
    LOG.info("deep stage assemble: %.1fs", time.time() - started)
    # Now warm the slow caches in the background for the next refresh. Starting them only
    # after assembly avoids GIL/DB contention that previously inflated assembly to ~29s.
    warm_pool = cf.ThreadPoolExecutor(max_workers=min(8, max(2, len(items))), thread_name_prefix="qd-warm")
    for it in items:
        warm_pool.submit(_warm_slow, it)
    warm_pool.shutdown(wait=False)
    LOG.info("deep stage warmers started in background: %.1fs", time.time() - started)
    scored = score_order_flow([x["order_flow_raw"] for x in tmp])
    for item, part, flow in zip(items, tmp, scored):
        chip, news = part["chip"], part["news"]
        item["order_flow_score"] = flow["score"]
        item["chip_score"] = chip.get("chip_score", 50.0)
        item["smart_money_score"] = chip.get("smart_money_score", 50.0)
        item["news_score"] = news["score"]
        final = (
            float(item.get("quant_score") or 0) * DEEP_WEIGHTS["quant"]
            + float(item.get("technical_score") or 0) * DEEP_WEIGHTS["technical"]
            + float(item["order_flow_score"]) * DEEP_WEIGHTS["order_flow"]
            + float(item["smart_money_score"]) * DEEP_WEIGHTS["smart_money"]
            + float(item["chip_score"]) * DEEP_WEIGHTS["chip"]
            + float(item["news_score"]) * DEEP_WEIGHTS["news"]
        )
        item["final_score"] = round(final, 1)
        item["deep"] = {
            "score_weights": DEEP_WEIGHTS,
            "order_flow": flow,
            "chip": chip,
            "news": news,
            "data_quality": {
                "quote_orderbook": bool(quotes.get(item["symbol"])),
                "multi_tier_flow": bool(flow.get("multi_tier_available")),
                "flow_date": flow.get("flow_date"),
                "flow_info_date": flow.get("flow_info_date"),
                "flow_lag_sessions": flow.get("flow_lag_sessions"),
                "flow_is_stale": flow.get("flow_is_stale"),
                "minute_heatmap": bool(chip.get("heatmap", {}).get("available")),
                "notices_count": len(news.get("notices") or []),
                "media_count": len(news.get("media") or []),
                "research_count": len(news.get("research") or []),
                "flow_source": "新浪四档资金流（历史，与腾讯当日主力口径可能不同） + 腾讯实时主动买卖/五档" if flow.get("multi_tier_available") else "腾讯当日/5日主力、主动买卖、五档盘口；多档历史暂不可用",
                "minute_source": "腾讯近5个交易日分钟行情" if chip.get("heatmap", {}).get("available") else "分钟行情暂不可用",
                "news_source": "东方财富公告 API + 财经媒体搜索 + 券商研报评级；规则词典情绪，需人工核对原文",
                "chip_note": chip.get("method_note") or "筹码/成本为模型估算",
            },
        }
    LOG.info("Deep enrichment finished for %d names in %.1fs", len(items), time.time() - started)
    return items


def enrich_single(item: dict[str, Any], history: pd.DataFrame) -> dict[str, Any]:
    """On-demand deep evidence for an arbitrary stock detail view (not used for cross-sectional ranking)."""

    sym, name = item["symbol"], item["name"]
    quote = fetch_batch_quotes([sym]).get(sym, {})
    flow_rows, _ = get_flow_history(sym)
    minute_rows, _ = get_minute_data(sym)
    notices = get_notices(sym)
    media = get_media_news(sym, name)
    research = get_research(sym)
    part = _assemble_one(item, history, quote, flow_rows, minute_rows, notices, media, research)
    flow = part["order_flow_raw"]
    flow["score"] = round(_single_order_flow_score(flow), 1) if flow.get("available") else 50.0
    flow["components"] = {"data_quality": "single_stock_absolute"}
    flow["bias"] = "inflow" if flow["score"] >= 58 else ("outflow" if flow["score"] < 42 else "neutral")
    chip, news = part["chip"], part["news"]
    item["order_flow_score"] = flow["score"]
    item["chip_score"] = chip.get("chip_score", 50.0)
    item["smart_money_score"] = chip.get("smart_money_score", 50.0)
    item["news_score"] = news["score"]
    item["deep"] = {
        "score_weights": DEEP_WEIGHTS,
        "order_flow": flow,
        "chip": chip,
        "news": news,
        "data_quality": {
            "quote_orderbook": bool(quote),
            "multi_tier_flow": bool(flow.get("multi_tier_available")),
            "flow_date": flow.get("flow_date"),
            "flow_info_date": flow.get("flow_info_date"),
            "flow_lag_sessions": flow.get("flow_lag_sessions"),
            "flow_is_stale": flow.get("flow_is_stale"),
            "minute_heatmap": bool(chip.get("heatmap", {}).get("available")),
            "notices_count": len(news.get("notices") or []),
            "media_count": len(news.get("media") or []),
            "research_count": len(news.get("research") or []),
            "flow_source": "新浪四档资金流（历史） + 腾讯主动买卖/五档" if flow.get("multi_tier_available") else "腾讯当日/5日主力、主动买卖、五档盘口；多档历史暂不可用",
            "minute_source": "腾讯近5个交易日分钟行情" if chip.get("heatmap", {}).get("available") else "分钟行情暂不可用",
            "news_source": "东方财富公告 API + 财经媒体搜索 + 券商研报评级；规则词典情绪，需人工核对原文",
            "chip_note": chip.get("method_note") or "筹码/成本为模型估算",
        },
    }
    return item

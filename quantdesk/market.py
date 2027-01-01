"""Fast public-market data adapters for the terminal."""

from __future__ import annotations

import concurrent.futures as cf
import json
import logging
import re
import time
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from .config import (
    DATA_DIR,
    HISTORY_SOURCE,
    HISTORY_URL,
    INDEX_SYMBOLS,
    MARKET_SOURCE,
    MARKET_URL,
    QUOTE_URL,
    STOCK_CACHE_DIR,
)
from .trading_calendar import is_trading_day

LOG = logging.getLogger("quantdesk.market")
SHANGHAI = ZoneInfo("Asia/Shanghai")
FULL_SNAPSHOT_PATH = DATA_DIR / "full_market_snapshot.json"
# V3.7: chart/detail history covers more than a year (about 300 trading days).
# The chip/cost model keeps its own 160-day window in deep.py.
KLINE_DAYS = 300


class MarketDataError(RuntimeError):
    pass


def now_cn() -> datetime:
    return datetime.now(SHANGHAI)


def iso_now() -> str:
    return now_cn().isoformat(timespec="seconds")


def is_trading_time(now: datetime | None = None) -> bool:
    now = now or now_cn()
    if now.weekday() >= 5 or not is_trading_day(now.date()):
        return False
    t = now.time()
    return dtime(9, 15) <= t <= dtime(11, 30) or dtime(13, 0) <= t <= dtime(15, 0)


def market_status(now: datetime | None = None) -> dict[str, Any]:
    now = now or now_cn()
    t = now.time()
    if now.weekday() >= 5 or not is_trading_day(now.date()):
        state, label = "closed", "休市"
    elif dtime(9, 15) <= t <= dtime(11, 30) or dtime(13, 0) <= t <= dtime(15, 0):
        state, label = "open", "交易中"
    elif t < dtime(9, 15):
        state, label = "preopen", "盘前"
    elif dtime(11, 30) < t < dtime(13, 0):
        state, label = "lunch", "午间休市"
    else:
        state, label = "closed", "已收盘"
    return {"state": state, "label": label, "is_realtime": state == "open"}


def _get_json(url: str, params: dict[str, Any] | None = None, timeout: float = 12.0, retries: int = 2) -> dict[str, Any]:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = requests.get(
                url,
                params=params,
                timeout=timeout,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://stockapp.finance.qq.com/"},
            )
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError("JSON response is not an object")
            return data
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < retries:
                time.sleep(0.25 * (attempt + 1))
    raise MarketDataError(f"腾讯行情接口失败：{type(last).__name__}: {last}")


def fetch_full_snapshot() -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch the full A-share quote board using 8 concurrent read-only pages.

    The public Tencent board endpoint is used by AKShare's stock_zh_a_spot_tx.
    Concurrency reduces a ~14 second serial fetch to roughly 3 seconds.
    """

    started = time.time()
    base = {
        "_appver": "11.17.0",
        "board_code": "aStock",
        "sort_type": "price",
        "direct": "down",
        "offset": "0",
        "count": "200",
    }
    first = _get_json(MARKET_URL, params=base)
    data = first.get("data") or {}
    total = int(data.get("total") or 0)
    if total < 1000:
        raise MarketDataError(f"全市场快照数量异常：{total}")
    rows = list(data.get("rank_list") or [])
    offsets = list(range(200, total, 200))

    def fetch_page(offset: int) -> list[dict[str, Any]]:
        params = {**base, "offset": str(offset)}
        payload = _get_json(MARKET_URL, params=params)
        chunk = (payload.get("data") or {}).get("rank_list") or []
        if not chunk:
            raise MarketDataError(f"全市场快照分页为空 offset={offset}")
        return chunk

    if offsets:
        with cf.ThreadPoolExecutor(max_workers=16) as pool:
            futures = {pool.submit(fetch_page, off): off for off in offsets}
            for fut in cf.as_completed(futures):
                rows.extend(fut.result())
    df = pd.DataFrame(rows)
    if "code" not in df.columns or df.empty:
        raise MarketDataError("全市场快照无有效数据")
    df["code"] = df["code"].astype(str).str.lower()
    df.drop_duplicates("code", inplace=True)
    if len(df) < total * 0.97:
        raise MarketDataError(f"全市场快照不完整：{len(df)}/{total}")
    meta = {
        "fetched_at": iso_now(),
        "source": MARKET_SOURCE,
        "source_url": "https://stockapp.finance.qq.com/mstats/",
        "reported_total": total,
        "returned_rows": int(len(df)),
        "seconds": round(time.time() - started, 2),
    }
    return df, meta


def _kline_cache_path(symbol: str) -> Path:
    return STOCK_CACHE_DIR / f"{symbol}.json"


def fetch_kline(symbol: str, days: int = KLINE_DAYS, adjust: str = "qfq") -> list[list[Any]]:
    """Fetch daily OHLCV from Tencent's public newfqkline proxy.

    A single response covers the requested date range (up to 640 bars). The
    window starts ~480 calendar days back so 300 trading days are available in
    every month of the year (including early January). The newer proxy is more
    tolerant than the legacy ifzq kline route.
    """

    now = now_cn()
    start = (now - timedelta(days=480)).strftime("%Y-%m-%d")
    end = f"{now.year}-12-31"
    param = f"{symbol},day,{start},{end},640,{adjust}"
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(
                HISTORY_URL,
                params={"_var": f"kline_day{adjust}", "param": param, "r": "0.8205512681390605"},
                timeout=15,
            )
            resp.raise_for_status()
            text = resp.text
            start_idx = text.find("={")
            if start_idx < 0:
                raise ValueError("unexpected kline payload")
            payload = json.loads(text[start_idx + 1 :])
            node = (payload.get("data") or {}).get(symbol) or {}
            rows = node.get("qfqday") or node.get("day") or []
            if not rows:
                raise MarketDataError(f"未取得 {symbol} 的日K数据")
            return rows[-days:]
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.35 * (attempt + 1))
    raise MarketDataError(f"{symbol} 日K读取失败：{type(last).__name__}: {last}")


def get_kline(symbol: str, *, days: int = KLINE_DAYS, adjust: str = "qfq", max_age_sec: float = 90.0, force: bool = False) -> list[list[Any]]:
    """Return daily bars with a small disk cache for responsive detail views."""

    path = _kline_cache_path(symbol)
    cached = None
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
    cached_rows = (cached or {}).get("rows") or []
    try:
        cached_days = int((cached or {}).get("days") or 0)
    except (TypeError, ValueError):
        cached_days = 0
    # Legacy caches (no metadata) carry whatever length was stored; new caches
    # record the requested window so IPOs with fewer bars are reusable too.
    enough = bool(cached_rows) and ((cached_days >= days) if cached_days else (len(cached_rows) >= days))
    if cached and not force and enough:
        try:
            age = (now_cn() - datetime.fromisoformat(cached["fetched_at"])).total_seconds()
        except (KeyError, ValueError, TypeError):
            # Legacy/imported caches may store a naive timestamp; treat them as stale
            # rather than failing the whole detail/signal-review request.
            age = 1e9
        # Outside a session, completed daily bars do not change. Keep disk reuse
        # longer to avoid unnecessary traffic; during trading refresh every ~90s.
        ttl = max_age_sec if is_trading_time() else 6 * 3600
        if abs(age) <= ttl:
            return cached_rows[-days:]
    rows = fetch_kline(symbol, days=days, adjust=adjust)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"fetched_at": iso_now(), "symbol": symbol, "days": days, "rows": rows[-days:]}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        LOG.warning("Could not persist K-line cache for %s", symbol)
    return rows[-days:]


def _parse_quote_fields(fields: list[str], symbol: str) -> dict[str, Any] | None:
    def n(x: str) -> float | None:
        try:
            return float(x) if x not in ("", None) else None
        except (TypeError, ValueError):
            return None

    if len(fields) < 50 or not fields[1]:
        return None
    price = n(fields[3])
    prev_close = n(fields[4])
    if price is None or price <= 0:
        return None
    name = "".join(fields[1].split())
    return {
        "symbol": symbol,
        "name": name,
        "price": price,
        "prev_close": prev_close,
        "change_pct": n(fields[32]),
        "amount": n(fields[37]),
        "turnover_rate": n(fields[38]),
        "pe": n(fields[39]),
        "pb": n(fields[46]),
        "quote_time": fields[30],
    }


def fetch_index_snapshot() -> list[dict[str, Any]]:
    """Realtime index quotes plus 60-day sparkline from Tencent."""

    symbols = [x["symbol"] for x in INDEX_SYMBOLS]
    try:
        resp = requests.get(QUOTE_URL + ",".join(symbols), timeout=12, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
        resp.raise_for_status()
        resp.encoding = "gbk"
        text = resp.text
    except Exception as exc:  # noqa: BLE001
        raise MarketDataError(f"指数行情读取失败：{exc}") from exc
    raw: dict[str, dict[str, Any]] = {}
    for chunk in text.split(";"):
        if '="' not in chunk:
            continue
        left, payload = chunk.split('="', 1)
        m = re.search(r"v_([a-z]{2}\d{6})$", left.strip())
        if not m:
            continue
        symbol = m.group(1)
        parsed = _parse_quote_fields(payload.strip('"\r\n ').split("~"), symbol)
        if parsed:
            raw[symbol] = parsed

    def one(item: dict[str, str]) -> dict[str, Any]:
        symbol, name = item["symbol"], item["name"]
        q = raw.get(symbol, {})
        closes: list[float] = []
        try:
            bars = fetch_kline(symbol, days=70, adjust="qfq")
            closes = [round(float(row[2]), 2) for row in bars if len(row) > 2][-60:]
        except Exception as exc:  # noqa: BLE001
            LOG.debug("index sparkline unavailable for %s: %s", symbol, exc)
        return {
            "symbol": symbol,
            "name": name,
            "price": q.get("price"),
            "change_pct": q.get("change_pct"),
            "change": round((q.get("price") or 0) - (q.get("prev_close") or 0), 2) if q else None,
            "turnover_yi": round((q.get("amount") or 0) / 10000.0, 1) if q else None,
            "sparkline": closes,
            "quote_time": q.get("quote_time"),
        }

    with cf.ThreadPoolExecutor(max_workers=7) as pool:
        result = list(pool.map(one, INDEX_SYMBOLS))
    return result

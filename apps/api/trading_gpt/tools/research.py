"""Deep research toolkit unifying market technicals, SEC EDGAR, watchlist analysis, and TradingAgents."""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import time
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from urllib.parse import quote as url_quote

import yfinance as yf

TrendCode = Literal[
    "strong_bullish",
    "bullish",
    "testing_200_sma",
    "below_200_sma",
    "insufficient_history",
]


class MarketDataProvider(Protocol):
    """External market/SEC data seam for deterministic offline testing."""

    def fetch_ticker_snapshot(self, ticker: str) -> dict[str, Any]: ...

    def fetch_eur_usd_rate(self) -> float: ...

    def fetch_sec_submissions(self, ticker: str) -> dict[str, Any]: ...

    def search_market_quotes(self, query: str, limit: int = 8) -> list[dict[str, Any]]: ...

    def fetch_quote_brief(self, ticker: str) -> dict[str, Any]: ...

    def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict[str, Any]]: ...


class DebateRunner(Protocol):
    """Seam for running multi-agent TradingAgents debates."""

    def run_debate(
        self,
        ticker: str,
        max_rounds: int,
        gemini_api_key: str,
        on_progress: Callable[[str], None] | None = None,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class StockMetrics:
    ticker: str
    name: str
    currency: str
    price: float
    pe_forward: float | None
    pe_trailing: float | None
    peg: float | None
    target_mean: float | None
    target_high: float | None
    target_low: float | None
    recommendation: str
    next_earnings_date: str | None
    rsi_14: float | None
    sma_50: float | None
    sma_200: float | None
    high_52w: float | None
    low_52w: float | None
    trend: str
    trend_code: TrendCode

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class WatchlistEntryInput:
    ticker: str
    entry_low_usd: float
    entry_high_usd: float
    stop_loss_usd: float | None = None
    take_profit_usd: float | None = None
    notes: str = ""


@dataclass(frozen=True, slots=True)
class WatchlistEvalResult:
    ticker: str
    name: str
    price_usd: float
    price_eur: float
    entry_low_usd: float
    entry_high_usd: float
    stop_loss_usd: float | None
    take_profit_usd: float | None
    status: str
    distance_pct: float
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class SecFilingItem:
    form: str
    filing_date: str
    accession_number: str
    document_url: str
    excerpt: str = ""


@dataclass(frozen=True, slots=True)
class SecFilingsSummary:
    ticker: str
    cik: str
    entity_name: str
    filings: list[SecFilingItem]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticker": self.ticker,
            "cik": self.cik,
            "entity_name": self.entity_name,
            "filings": [asdict(f) for f in self.filings],
        }


@dataclass(frozen=True, slots=True)
class DeepDebateResult:
    ticker: str
    signal: str
    trade_date: str
    market_report: str
    sentiment_report: str
    news_report: str
    fundamentals_report: str
    investment_plan: str
    final_trade_decision: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_rsi_14(closes: list[float]) -> float | None:
    """Compute 14-period RSI from closing prices."""
    if len(closes) < 15:
        return None
    window = closes[-15:]
    deltas = [window[i + 1] - window[i] for i in range(14)]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]
    avg_gain = sum(gains) / 14.0
    avg_loss = sum(losses) / 14.0
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _classify_trend(
    price: float,
    sma_50: float | None,
    sma_200: float | None,
) -> tuple[TrendCode, str]:
    if sma_200 is None or sma_200 <= 0:
        return "insufficient_history", "Insufficient History (<200d)"
    if sma_50 is not None and price > sma_50 and sma_50 > sma_200:
        return "strong_bullish", "Strong Bullish (Above 50 & 200 SMA)"
    if price > sma_200:
        return "bullish", "Bullish (Above 200 SMA)"
    if price >= sma_200 * 0.97:
        return "testing_200_sma", "Testing 200 SMA Support (±3%)"
    return "below_200_sma", "Below 200 SMA"


def _strip_html_excerpt(raw_html: str, max_chars: int = 1200) -> str:
    no_scripts = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = html.unescape(re.sub(r"<[^>]+>", " ", no_scripts))
    collapsed = re.sub(r"\s+", " ", text).strip()
    return collapsed[:max_chars] + ("..." if len(collapsed) > max_chars else "")


def _opt_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if num == num else None
    except (TypeError, ValueError):
        return None


def _extract_live_quote_from_info(info: dict[str, Any]) -> tuple[float | None, float | None, float | None]:
    """Return (live_price, previous_close, change_pct) honoring active PRE/POST/REGULAR market state."""
    market_state = str(info.get("marketState") or "").upper()
    reg_price = _opt_float(info.get("regularMarketPrice") or info.get("currentPrice"))
    reg_prev = _opt_float(info.get("regularMarketPreviousClose") or info.get("previousClose"))
    reg_pct = _opt_float(info.get("regularMarketChangePercent"))

    if market_state == "PRE":
        pre_price = _opt_float(info.get("preMarketPrice"))
        if pre_price is not None and pre_price > 0:
            pre_pct = _opt_float(info.get("preMarketChangePercent"))
            return pre_price, (reg_price or reg_prev), pre_pct

    if market_state in {"POST", "POSTPOST"}:
        post_price = _opt_float(info.get("postMarketPrice"))
        if post_price is not None and post_price > 0:
            post_pct = _opt_float(info.get("postMarketChangePercent"))
            return post_price, (reg_price or reg_prev), post_pct

    return reg_price, reg_prev, reg_pct


def _fetch_yahoo_json(url: str) -> dict[str, Any]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; TradingGPT/0.1)"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _fetch_yahoo_chart_json(
    clean_ticker: str,
    interval: str,
    range_str: str,
    *,
    include_pre_post: bool = False,
    fetch_json: Callable[[str], dict[str, Any]] = _fetch_yahoo_json,
) -> dict[str, Any]:
    flag = "&includePrePost=true" if include_pre_post else ""
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{url_quote(clean_ticker)}"
        f"?interval={interval}&range={range_str}{flag}"
    )
    return fetch_json(url)


def _fetch_yahoo_search_json(
    query: str,
    quotes_count: int,
    news_count: int,
    *,
    fetch_json: Callable[[str], dict[str, Any]] = _fetch_yahoo_json,
) -> dict[str, Any]:
    url = (
        f"https://query1.finance.yahoo.com/v1/finance/search?q={url_quote(query)}"
        f"&quotesCount={quotes_count}&newsCount={news_count}"
    )
    return fetch_json(url)


def _has_extended_session_bar(periods: Any, now: float, last_ts: float | None) -> bool:
    if not isinstance(periods, dict) or last_ts is None:
        return False
    pre = periods.get("pre")
    if isinstance(pre, dict):
        pre_start = _opt_float(pre.get("start"))
        pre_end = _opt_float(pre.get("end"))
        if pre_start is not None and pre_end is not None and pre_start <= now < pre_end:
            return last_ts >= pre_start

    post = periods.get("post")
    if isinstance(post, dict):
        post_start = _opt_float(post.get("start"))
        if post_start is not None and now >= post_start:
            return last_ts >= post_start
    return False


def _parse_yahoo_chart_payload(
    clean_ticker: str,
    payload: dict[str, Any],
    now_ts: float | None = None,
) -> dict[str, Any]:
    chart = payload.get("chart")
    results = chart.get("result") if isinstance(chart, dict) else None
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        return {}
    entry = results[0]
    meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
    indicators = entry.get("indicators") if isinstance(entry.get("indicators"), dict) else {}
    quotes_list = indicators.get("quote") if isinstance(indicators.get("quote"), list) else []
    first_quote = quotes_list[0] if quotes_list and isinstance(quotes_list[0], dict) else {}
    raw_closes = first_quote.get("close", [])
    raw_timestamps = entry.get("timestamp")
    timestamps = raw_timestamps if isinstance(raw_timestamps, list) else []

    closes: list[float] = []
    last_ts: float | None = None
    for idx, raw_val in enumerate(raw_closes):
        val = _opt_float(raw_val)
        if val is None:
            continue
        closes.append(val)
        last_ts = _opt_float(timestamps[idx]) if idx < len(timestamps) else None

    reg_price = _opt_float(meta.get("regularMarketPrice"))
    chart_prev = _opt_float(meta.get("chartPreviousClose") or meta.get("previousClose"))
    now = now_ts if now_ts is not None else time.time()

    if closes and _has_extended_session_bar(meta.get("currentTradingPeriod"), now, last_ts):
        price: float | None = closes[-1]
        prev_close = reg_price or chart_prev
    else:
        price = reg_price if reg_price is not None else (closes[-1] if closes else None)
        prev_close = chart_prev

    return {
        "ticker": clean_ticker,
        "name": str(meta.get("shortName") or meta.get("longName") or clean_ticker),
        "exchange": str(meta.get("exchangeName") or ""),
        "currency": str(meta.get("currency") or "USD"),
        "price": price,
        "previous_close": prev_close,
        "closes": closes,
    }


class LiveMarketDataProvider:
    """Real yfinance + cookie-less Yahoo Chart/Search + open.er-api + SEC EDGAR data provider."""

    _SEC_HEADERS = {"User-Agent": "TradingGPT/0.1 (research@munichsoft.dev)"}

    def __init__(self, json_fetcher: Callable[[str], dict[str, Any]] | None = None) -> None:
        self._fetch_json = json_fetcher or _fetch_yahoo_json

    @staticmethod
    def _series_closes(hist: Any) -> list[float]:
        if hist is None or getattr(hist, "empty", True):
            return []
        return [float(x) for x in hist["Close"].dropna().tolist()]

    def fetch_ticker_snapshot(self, ticker: str) -> dict[str, Any]:
        clean = ticker.upper().strip()
        tk = yf.Ticker(clean)
        info: dict[str, Any] = {}
        try:
            raw_info = tk.info
            if isinstance(raw_info, dict):
                info = raw_info
        except Exception:
            info = {}

        try:
            closes = self._series_closes(tk.history(period="1y"))
        except Exception:
            closes = []

        live_price, _prev, _pct = _extract_live_quote_from_info(info)
        chart_1y: dict[str, Any] = {}
        if live_price is None or not closes:
            chart_1y = _parse_yahoo_chart_payload(
                clean,
                _fetch_yahoo_chart_json(clean, "1d", "1y", fetch_json=self._fetch_json),
            )
            if not closes and chart_1y.get("closes"):
                closes = list(chart_1y["closes"])
            if live_price is None:
                live_price = self.fetch_quote_brief(clean).get("price")

        current_price = float(live_price or (closes[-1] if closes else 0.0))

        next_earnings: str | None = None
        try:
            cal = tk.calendar
            if isinstance(cal, dict) and cal.get("Earnings Date"):
                dates = cal["Earnings Date"]
                first = dates[0] if isinstance(dates, list) and dates else dates
                if first is not None:
                    next_earnings = str(first)[:10]
        except Exception:
            pass

        return {
            "ticker": clean,
            "name": str(info.get("shortName") or info.get("longName") or chart_1y.get("name") or clean),
            "currency": str(info.get("currency") or chart_1y.get("currency") or "USD"),
            "price": current_price,
            "pe_forward": info.get("forwardPE"),
            "pe_trailing": info.get("trailingPE"),
            "peg": info.get("pegRatio"),
            "target_mean": info.get("targetMeanPrice"),
            "target_high": info.get("targetHighPrice"),
            "target_low": info.get("targetLowPrice"),
            "recommendation": str(info.get("recommendationKey") or "N/A"),
            "next_earnings_date": next_earnings,
            "closes": closes,
        }

    def fetch_eur_rates(self) -> dict[str, float]:
        try:
            req = urllib.request.Request(
                "https://open.er-api.com/v6/latest/EUR",
                headers={"User-Agent": "TradingGPT/0.1"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                rates = data.get("rates", {})
                if isinstance(rates, dict) and rates.get("USD"):
                    return {str(k).upper(): float(v) for k, v in rates.items() if float(v) > 0}
        except Exception:
            pass
        return {"EUR": 1.0, "USD": 1.085, "CHF": 0.935, "GBP": 0.85}

    def fetch_eur_usd_rate(self) -> float:
        return float(self.fetch_eur_rates().get("USD", 1.085))

    def _fetch_sec_excerpt(self, cik_num: str, acc_clean: str, doc: str) -> str:
        if not cik_num or not acc_clean or not doc:
            return ""
        url = f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_clean}/{doc}"
        try:
            req = urllib.request.Request(url, headers=self._SEC_HEADERS)
            with urllib.request.urlopen(req, timeout=6) as resp:
                raw_bytes = resp.read(160_000)
                return _strip_html_excerpt(raw_bytes.decode("utf-8", errors="ignore"))
        except Exception:
            return ""

    def fetch_sec_submissions(self, ticker: str) -> dict[str, Any]:
        clean = ticker.upper().strip()
        cik = ""
        req = urllib.request.Request(
            "https://www.sec.gov/files/company_tickers.json",
            headers=self._SEC_HEADERS,
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            tickers_map = json.loads(resp.read().decode("utf-8"))
            for item in tickers_map.values():
                if str(item.get("ticker", "")).upper() == clean:
                    cik = str(item.get("cik_str")).zfill(10)
                    break

        if not cik:
            return {"ticker": clean, "cik": "", "entity_name": clean, "recent_filings": []}

        sub_req = urllib.request.Request(
            f"https://data.sec.gov/submissions/CIK{cik}.json",
            headers=self._SEC_HEADERS,
        )
        with urllib.request.urlopen(sub_req, timeout=8) as resp:
            sub = json.loads(resp.read().decode("utf-8"))

        recent = sub.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])

        cik_num = str(int(cik)) if cik.isdigit() else cik
        filings: list[dict[str, str]] = []
        for form, fdate, acc, doc in zip(forms, dates, accessions, docs, strict=False):
            if form in {"10-K", "10-Q", "8-K"}:
                excerpt = ""
                if len(filings) < 2 and form in {"10-K", "10-Q"}:
                    excerpt = self._fetch_sec_excerpt(cik_num, str(acc).replace("-", ""), str(doc))
                filings.append(
                    {
                        "form": str(form),
                        "filing_date": str(fdate),
                        "accession_number": str(acc),
                        "primary_document": str(doc),
                        "excerpt": excerpt,
                    }
                )
            if len(filings) >= 8:
                break

        return {
            "ticker": clean,
            "cik": cik,
            "entity_name": str(sub.get("name") or clean),
            "recent_filings": filings,
        }

    def search_market_quotes(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        clean = query.strip()
        if not clean:
            return []
        try:
            search = yf.Search(clean, max_results=max(limit, 8))
            quotes = list(getattr(search, "quotes", []) or [])
        except Exception:
            quotes = []
        if not quotes:
            search_json = _fetch_yahoo_search_json(
                clean,
                quotes_count=max(limit, 8),
                news_count=0,
                fetch_json=self._fetch_json,
            )
            raw_q = search_json.get("quotes")
            if isinstance(raw_q, list):
                quotes = list(raw_q)
        if not quotes and len(clean) <= 10 and " " not in clean:
            brief = self.fetch_quote_brief(clean)
            if brief.get("price") is not None:
                return [
                    {
                        "symbol": brief["ticker"],
                        "shortname": brief.get("name") or brief["ticker"],
                        "quoteType": "EQUITY",
                        "exchDisp": brief.get("exchange") or "",
                    }
                ]
        return quotes[:limit]

    def fetch_quote_brief(self, ticker: str) -> dict[str, Any]:
        clean = ticker.upper().strip()
        chart_brief = _parse_yahoo_chart_payload(
            clean,
            _fetch_yahoo_chart_json(
                clean,
                "5m",
                "1d",
                include_pre_post=True,
                fetch_json=self._fetch_json,
            ),
        )
        if chart_brief.get("price") is not None:
            return {k: v for k, v in chart_brief.items() if k != "closes"} | {"change_pct": None}

        tk = yf.Ticker(clean)
        price: float | None = None
        prev_close: float | None = None
        explicit_pct: float | None = None
        currency = "USD"
        name = clean
        exchange = ""

        try:
            info = tk.info or {}
            name = str(info.get("shortName") or info.get("longName") or name)
            currency = str(info.get("currency") or currency)
            exchange = str(info.get("exchange") or info.get("fullExchangeName") or exchange)
            price, prev_close, explicit_pct = _extract_live_quote_from_info(info)
        except Exception:
            pass

        if price is None:
            closes = self._read_recent_closes(tk)
            if closes:
                price = closes[-1]
                if prev_close is None and len(closes) >= 2:
                    prev_close = closes[-2]

        return {
            "ticker": clean,
            "name": name,
            "exchange": exchange,
            "currency": currency,
            "price": price,
            "previous_close": prev_close,
            "change_pct": explicit_pct,
        }

    def _read_recent_closes(self, ticker_obj: Any) -> list[float]:
        try:
            return self._series_closes(ticker_obj.history(period="5d"))
        except Exception:
            return []

    def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict[str, Any]]:
        clean = ticker.upper().strip()
        if not clean:
            return []
        try:
            items = yf.Ticker(clean).news or []
            if items:
                return list(items)[:limit]
        except Exception:
            pass
        search_json = _fetch_yahoo_search_json(
            clean,
            quotes_count=0,
            news_count=limit,
            fetch_json=self._fetch_json,
        )
        raw_news = search_json.get("news")
        return list(raw_news)[:limit] if isinstance(raw_news, list) else []


class LiveTradingAgentsDebateRunner:
    """Runs the vendored 12-agent TradingAgentsGraph using Gemini with live node progress."""

    def __init__(self, model: str = "gemini-3.5-flash-lite") -> None:
        self._model = model

    def run_debate(
        self,
        ticker: str,
        max_rounds: int,
        gemini_api_key: str,
        on_progress: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        if not gemini_api_key:
            raise ValueError("GEMINI_API_KEY is required for TradingAgents deep debate.")
        os.environ["GOOGLE_API_KEY"] = gemini_api_key
        os.environ["GEMINI_API_KEY"] = gemini_api_key

        from langchain_core.callbacks import BaseCallbackHandler
        from tradingagents.default_config import DEFAULT_CONFIG
        from tradingagents.graph.trading_graph import TradingAgentsGraph

        class _NodeProgressHandler(BaseCallbackHandler):
            def __init__(self, cb: Callable[[str], None]) -> None:
                self._cb = cb
                self._seen: set[str] = set()

            def on_llm_start(
                self,
                serialized: dict[str, Any],
                prompts: list[str],
                *,
                metadata: dict[str, Any] | None = None,
                **kwargs: Any,
            ) -> None:
                node = str((metadata or {}).get("langgraph_node") or "").strip()
                if node and node not in self._seen:
                    self._seen.add(node)
                    self._cb(node)

        cfg = DEFAULT_CONFIG.copy()
        cfg["llm_provider"] = "google"
        cfg["quick_think_llm"] = self._model
        cfg["deep_think_llm"] = self._model
        cfg["max_debate_rounds"] = max_rounds
        cfg["max_risk_discuss_rounds"] = 1
        cfg["news_article_limit"] = 10
        cfg["global_news_article_limit"] = 5

        callbacks = [_NodeProgressHandler(on_progress)] if on_progress else []
        if on_progress:
            on_progress("Initializing 12-agent research graph")

        ta = TradingAgentsGraph(debug=False, config=cfg, callbacks=callbacks)
        trade_date = datetime.now().strftime("%Y-%m-%d")
        final_state, signal = ta.propagate(ticker.upper().strip(), trade_date)
        return {
            "ticker": ticker.upper().strip(),
            "signal": str(signal),
            "trade_date": trade_date,
            "market_report": str(final_state.get("market_report", "")),
            "sentiment_report": str(final_state.get("sentiment_report", "")),
            "news_report": str(final_state.get("news_report", "")),
            "fundamentals_report": str(final_state.get("fundamentals_report", "")),
            "investment_plan": str(final_state.get("investment_plan", "")),
            "final_trade_decision": str(final_state.get("final_trade_decision", "")),
        }


class ResearchToolkit:
    """Unified public research facade used by ChatOrchestrator and tests."""

    def __init__(
        self,
        data_provider: MarketDataProvider | None = None,
        debate_runner: DebateRunner | None = None,
        gemini_api_key: str = "",
        gemini_model: str = "gemini-3.5-flash-lite",
    ) -> None:
        self._provider = data_provider or LiveMarketDataProvider()
        self._debate_runner = debate_runner or LiveTradingAgentsDebateRunner(model=gemini_model)
        self._gemini_api_key = gemini_api_key
        self._fx_cache: tuple[float, float] | None = None
        self._fx_rates_cache: tuple[dict[str, float], float] | None = None

    async def get_eur_usd_rate(self) -> float:
        """Return live EUR->USD exchange rate cached up to 15 minutes with safe fallback."""
        now = time.monotonic()
        if self._fx_cache is not None:
            cached_rate, fetched_at = self._fx_cache
            if (now - fetched_at) < 900.0 and cached_rate > 0:
                return cached_rate
        rate_fn = getattr(self._provider, "fetch_eur_usd_rate", None)
        if not callable(rate_fn):
            return 1.085
        try:
            rate = float(await asyncio.to_thread(rate_fn))
        except Exception:
            return 1.085
        if rate <= 0:
            return 1.085
        self._fx_cache = (rate, now)
        return rate

    async def get_fx_rates(self) -> dict[str, float]:
        """Return EUR-base FX rates map (EUR=1.0, USD=..., CHF=..., GBP=...) cached 15 min."""
        now = time.monotonic()
        if self._fx_rates_cache is not None:
            cached_map, fetched_at = self._fx_rates_cache
            if (now - fetched_at) < 900.0 and cached_map.get("USD", 0.0) > 0:
                return dict(cached_map)
        rates_fn = getattr(self._provider, "fetch_eur_rates", None)
        if callable(rates_fn):
            try:
                raw_map = await asyncio.to_thread(rates_fn)
                if isinstance(raw_map, dict) and float(raw_map.get("USD", 0.0)) > 0:
                    clean = {str(k).upper(): float(v) for k, v in raw_map.items() if float(v) > 0}
                    clean["EUR"] = 1.0
                    self._fx_rates_cache = (clean, now)
                    self._fx_cache = (clean["USD"], now)
                    return dict(clean)
            except Exception:
                pass
        usd_rate = await self.get_eur_usd_rate()
        fallback = {"EUR": 1.0, "USD": usd_rate, "CHF": 0.935, "GBP": 0.85}
        self._fx_rates_cache = (fallback, now)
        return dict(fallback)

    async def get_quick_metrics(self, ticker: str) -> StockMetrics:
        snap = await asyncio.to_thread(self._provider.fetch_ticker_snapshot, ticker)
        closes: list[float] = [float(c) for c in snap.get("closes", [])]
        price = round(float(snap.get("price") or (closes[-1] if closes else 0.0)), 2)

        sma_50 = round(sum(closes[-50:]) / 50.0, 2) if len(closes) >= 50 else None
        sma_200 = round(sum(closes[-200:]) / 200.0, 2) if len(closes) >= 200 else None
        rsi_14 = compute_rsi_14(closes)
        high_52w = round(max(closes), 2) if closes else None
        low_52w = round(min(closes), 2) if closes else None
        trend_code, trend_label = _classify_trend(price, sma_50, sma_200)

        return StockMetrics(
            ticker=str(snap["ticker"]),
            name=str(snap.get("name") or snap["ticker"]),
            currency=str(snap.get("currency") or "USD"),
            price=price,
            pe_forward=round(float(snap["pe_forward"]), 2) if snap.get("pe_forward") else None,
            pe_trailing=round(float(snap["pe_trailing"]), 2) if snap.get("pe_trailing") else None,
            peg=round(float(snap["peg"]), 2) if snap.get("peg") else None,
            target_mean=round(float(snap["target_mean"]), 2) if snap.get("target_mean") else None,
            target_high=round(float(snap["target_high"]), 2) if snap.get("target_high") else None,
            target_low=round(float(snap["target_low"]), 2) if snap.get("target_low") else None,
            recommendation=str(snap.get("recommendation") or "N/A").upper(),
            next_earnings_date=snap.get("next_earnings_date"),
            rsi_14=rsi_14,
            sma_50=sma_50,
            sma_200=sma_200,
            high_52w=high_52w,
            low_52w=low_52w,
            trend=trend_label,
            trend_code=trend_code,
        )

    async def compare_stocks(self, tickers: list[str]) -> list[StockMetrics]:
        capped = [t.strip().upper() for t in tickers if t.strip()][:6]
        return list(await asyncio.gather(*(self.get_quick_metrics(t) for t in capped)))

    async def get_sec_filings(self, ticker: str) -> SecFilingsSummary:
        raw = await asyncio.to_thread(self._provider.fetch_sec_submissions, ticker)
        cik = str(raw.get("cik") or "")
        cik_num = str(int(cik)) if cik.isdigit() else cik
        items: list[SecFilingItem] = []
        for f in raw.get("recent_filings", []):
            acc = str(f.get("accession_number") or "")
            acc_clean = acc.replace("-", "")
            doc = str(f.get("primary_document") or "")
            doc_url = (
                f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_clean}/{doc}"
                if cik_num and acc_clean and doc
                else ""
            )
            items.append(
                SecFilingItem(
                    form=str(f.get("form") or ""),
                    filing_date=str(f.get("filing_date") or ""),
                    accession_number=acc,
                    document_url=doc_url,
                    excerpt=str(f.get("excerpt") or ""),
                )
            )
        return SecFilingsSummary(
            ticker=str(raw.get("ticker") or ticker.upper()),
            cik=cik,
            entity_name=str(raw.get("entity_name") or ticker.upper()),
            filings=items,
        )

    async def evaluate_watchlist(
        self,
        entries: list[WatchlistEntryInput],
    ) -> list[WatchlistEvalResult]:
        eur_usd = await asyncio.to_thread(self._provider.fetch_eur_usd_rate)
        snaps = await asyncio.gather(*(self.get_quick_metrics(e.ticker) for e in entries))
        results: list[WatchlistEvalResult] = []
        for entry, metrics in zip(entries, snaps, strict=True):
            low = min(entry.entry_low_usd, entry.entry_high_usd)
            high = max(entry.entry_low_usd, entry.entry_high_usd)
            price = metrics.price
            price_eur = round(price / eur_usd, 2) if eur_usd > 0 else price

            if low <= price <= high:
                status = "INSIDE ENTRY ZONE"
                dist = 0.0
            elif price < low and low > 0:
                status = "BELOW ENTRY ZONE"
                dist = round(((price - low) / low) * 100, 2)
            elif high > 0:
                dist = round(((price - high) / high) * 100, 2)
                if dist <= 4.0:
                    status = "NEAR ENTRY (<4%)"
                elif dist <= 10.0:
                    status = "PULLBACK WATCH (<10%)"
                else:
                    status = "EXTENDED (>10%)"
            else:
                status = "UNKNOWN"
                dist = 0.0

            results.append(
                WatchlistEvalResult(
                    ticker=metrics.ticker,
                    name=metrics.name,
                    price_usd=price,
                    price_eur=price_eur,
                    entry_low_usd=low,
                    entry_high_usd=high,
                    stop_loss_usd=entry.stop_loss_usd,
                    take_profit_usd=entry.take_profit_usd,
                    status=status,
                    distance_pct=dist,
                    notes=entry.notes,
                )
            )
        return results

    async def run_deep_debate(
        self,
        ticker: str,
        max_rounds: int = 1,
        on_progress: Callable[[str], None] | None = None,
    ) -> DeepDebateResult:
        raw = await asyncio.to_thread(
            self._debate_runner.run_debate,
            ticker,
            max_rounds,
            self._gemini_api_key,
            on_progress,
        )
        return DeepDebateResult(
            ticker=str(raw["ticker"]),
            signal=str(raw["signal"]),
            trade_date=str(raw["trade_date"]),
            market_report=str(raw.get("market_report", "")),
            sentiment_report=str(raw.get("sentiment_report", "")),
            news_report=str(raw.get("news_report", "")),
            fundamentals_report=str(raw.get("fundamentals_report", "")),
            investment_plan=str(raw.get("investment_plan", "")),
            final_trade_decision=str(raw.get("final_trade_decision", "")),
        )

    async def search_stocks(self, query: str, limit: int = 8) -> list[dict[str, str]]:
        clean = query.strip()
        if not clean:
            return []
        raw_quotes = await asyncio.to_thread(self._provider.search_market_quotes, clean, limit)
        ranked: list[tuple[int, int, dict[str, str]]] = []
        seen: set[str] = set()
        for idx, q in enumerate(raw_quotes):
            if not isinstance(q, dict):
                continue
            qtype = str(q.get("quoteType") or q.get("typeDisp") or "EQUITY").upper()
            if qtype not in _ALLOWED_SEARCH_QUOTE_TYPES:
                continue
            sym = str(q.get("symbol") or "").upper().strip()
            if not sym or sym in seen:
                continue
            seen.add(sym)
            exch = str(q.get("exchDisp") or q.get("exchange") or "")
            ranked.append(
                (
                    _search_exchange_priority(sym, exch, qtype),
                    idx,
                    {
                        "symbol": sym,
                        "name": str(q.get("shortname") or q.get("longname") or sym),
                        "exchange": exch,
                        "quote_type": qtype,
                        "sector": str(q.get("sectorDisp") or q.get("sector") or ""),
                    },
                )
            )
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [entry for _prio, _idx, entry in ranked[:limit]]

    async def get_watchlist_quotes(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not items:
            return []

        async def _quote_one(item: dict[str, Any]) -> dict[str, Any]:
            ticker = str(item["ticker"]).upper().strip()
            base_name = str(item.get("name") or ticker)
            base_exchange = str(item.get("exchange") or "")
            base_isin = str(item.get("isin") or "")
            try:
                brief = await asyncio.to_thread(self._provider.fetch_quote_brief, ticker)
                raw_price = brief.get("price")
                prev_close = brief.get("previous_close")
                explicit_pct = brief.get("change_pct")
                price = round(float(raw_price), 2) if raw_price is not None else None
                change_pct: float | None = None
                if explicit_pct is not None:
                    change_pct = round(float(explicit_pct), 2)
                elif price is not None and prev_close is not None and float(prev_close) > 0:
                    prev_f = float(prev_close)
                    change_pct = round(((price - prev_f) / prev_f) * 100, 2)
                return {
                    "ticker": ticker,
                    "name": str(brief.get("name") or base_name),
                    "exchange": str(brief.get("exchange") or base_exchange),
                    "isin": base_isin,
                    "currency": str(brief.get("currency") or "USD"),
                    "price": price,
                    "change_pct": change_pct,
                }
            except Exception:
                return {
                    "ticker": ticker,
                    "name": base_name,
                    "exchange": base_exchange,
                    "isin": base_isin,
                    "currency": "USD",
                    "price": None,
                    "change_pct": None,
                }

        return list(await asyncio.gather(*(_quote_one(item) for item in items)))

    async def get_watchlist_news(
        self,
        tickers: list[str],
        limit_per_ticker: int = 6,
    ) -> list[dict[str, Any]]:
        clean_tickers = list(dict.fromkeys(t.upper().strip() for t in tickers if t.strip()))
        if not clean_tickers:
            return []

        raw_lists = await asyncio.gather(
            *(asyncio.to_thread(self._provider.fetch_ticker_news, t, limit_per_ticker) for t in clean_tickers)
        )
        deduped: dict[str, tuple[float, dict[str, Any]]] = {}
        for ticker, articles in zip(clean_tickers, raw_lists, strict=True):
            _merge_ticker_news(deduped, ticker, articles)

        ranked = sorted(
            deduped.values(),
            key=lambda pair: (0 if pair[1]["importance"] == "important" else 1, -pair[0]),
        )
        return [article for _epoch, article in ranked]


_PRIMARY_US_EXCHANGES = frozenset({"NMS", "NYQ", "NAS", "NGM", "ASE", "PCX", "NASDAQ", "NYSE"})
_EUR_EXCHANGES = frozenset({"GER", "FRA", "ETR", "XETRA", "PAR", "AMS", "MIL", "BRU"})
_DEPRIORITIZED_EXCHANGES = frozenset({"EBS", "SWX", "MEX", "CCC"})


def _search_exchange_priority(symbol: str, exchange: str, quote_type: str) -> int:
    if quote_type == "CRYPTOCURRENCY" or symbol.endswith("-USD"):
        return 3
    upper_ex = exchange.upper()
    if symbol.endswith((".SW", ".MX")) or upper_ex in _DEPRIORITIZED_EXCHANGES:
        return 2
    if "." not in symbol and (upper_ex in _PRIMARY_US_EXCHANGES or not upper_ex):
        return 0
    if symbol.endswith((".DE", ".F", ".PA", ".AS", ".MI")) or upper_ex in _EUR_EXCHANGES:
        return 0
    return 1


_ALLOWED_SEARCH_QUOTE_TYPES = frozenset({"EQUITY", "ETF", "CRYPTOCURRENCY", "MUTUALFUND"})

_NEWS_CATEGORY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Earnings",
        re.compile(
            r"\b(earnings|q[1-4]|eps|revenue|quarterly|beats?|miss(?:es|ed)?|guidance|outlook|forecast)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Analyst Rating",
        re.compile(
            r"\b(upgrades?|downgrades?|price target|analyst|rating|overweight|outperform|underperform|initiates?|slashes)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Corporate Action",
        re.compile(
            r"\b(acquisitions?|acquires|merger|buyout|buyback|dividends?|stock split|partnership|ceo|cfo)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Regulatory / SEC",
        re.compile(
            r"\b(sec|fda|antitrust|lawsuit|tariffs?|investigation|10-[kq]|8-k)\b",
            re.IGNORECASE,
        ),
    ),
)


def _classify_news_importance(title: str, summary: str) -> tuple[Literal["important", "general"], str]:
    haystack = f"{title} {summary}"
    for tag, pattern in _NEWS_CATEGORY_PATTERNS:
        if pattern.search(haystack):
            return "important", tag
    return "general", "Market News"


def _parse_iso_epoch(pub_date: str) -> float:
    if not pub_date:
        return 0.0
    try:
        dt = datetime.fromisoformat(pub_date.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _merge_ticker_news(
    deduped: dict[str, tuple[float, dict[str, Any]]],
    ticker: str,
    articles: list[Any],
) -> None:
    for raw in articles:
        normalized = _normalize_news_article(ticker, raw)
        if normalized is None:
            continue
        epoch, article = normalized
        dedupe_key = article["url"] or article["title"].lower()
        existing_pair = deduped.get(dedupe_key)
        if existing_pair is not None:
            if ticker not in existing_pair[1]["tickers"]:
                existing_pair[1]["tickers"].append(ticker)
            continue
        deduped[dedupe_key] = (epoch, article)


def _normalize_news_article(ticker: str, raw: Any) -> tuple[float, dict[str, Any]] | None:
    if not isinstance(raw, dict):
        return None
    content = raw.get("content") if isinstance(raw.get("content"), dict) else raw
    title = str(content.get("title") or "").strip()
    if not title:
        return None
    summary = str(content.get("summary") or content.get("description") or "").strip()
    pub_date = str(content.get("pubDate") or content.get("displayTime") or "").strip()
    if not pub_date:
        epoch_ts = _opt_float(content.get("providerPublishTime"))
        if epoch_ts is not None and epoch_ts > 0:
            pub_date = datetime.fromtimestamp(epoch_ts, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    provider_obj = content.get("provider")
    publisher = (
        str(provider_obj.get("displayName") or "")
        if isinstance(provider_obj, dict)
        else str(content.get("publisher") or "")
    )
    click_url = content.get("clickThroughUrl")
    canon_url = content.get("canonicalUrl")
    url = ""
    if isinstance(click_url, dict) and click_url.get("url"):
        url = str(click_url["url"])
    elif isinstance(canon_url, dict) and canon_url.get("url"):
        url = str(canon_url["url"])
    elif content.get("link"):
        url = str(content["link"])

    importance, category_tag = _classify_news_importance(title, summary)
    article = {
        "id": str(raw.get("id") or raw.get("uuid") or content.get("id") or url or title),
        "tickers": [ticker],
        "title": title,
        "summary": summary,
        "publisher": publisher or "Market Feed",
        "published_at": pub_date,
        "url": url,
        "importance": importance,
        "category_tag": category_tag,
    }
    return _parse_iso_epoch(pub_date), article

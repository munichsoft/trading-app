"""Deep research toolkit unifying market technicals, SEC EDGAR, watchlist analysis, and TradingAgents."""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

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


class LiveMarketDataProvider:
    """Real yfinance + open.er-api + SEC EDGAR data provider."""

    _SEC_HEADERS = {"User-Agent": "TradingGPT/0.1 (research@munichsoft.dev)"}

    def fetch_ticker_snapshot(self, ticker: str) -> dict[str, Any]:
        clean = ticker.upper().strip()
        tk = yf.Ticker(clean)
        info = tk.info or {}
        hist = tk.history(period="1y")
        closes = [float(x) for x in hist["Close"].dropna().tolist()] if not hist.empty else []
        current_price = float(info.get("currentPrice") or (closes[-1] if closes else 0.0))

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
            "name": str(info.get("shortName") or info.get("longName") or clean),
            "currency": str(info.get("currency") or "USD"),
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

    def fetch_eur_usd_rate(self) -> float:
        try:
            req = urllib.request.Request(
                "https://open.er-api.com/v6/latest/EUR",
                headers={"User-Agent": "TradingGPT/0.1"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return float(data.get("rates", {}).get("USD", 1.085))
        except Exception:
            return 1.085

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

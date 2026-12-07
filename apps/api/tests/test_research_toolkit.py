import pytest

from trading_gpt.tools.research import (
    ResearchToolkit,
    WatchlistEntryInput,
)


class FakeMarketDataProvider:
    def fetch_ticker_snapshot(self, ticker: str) -> dict:
        # 200 monotonically increasing closes from 100.0 to 299.0 -> current = 299.0
        # last 50 average = mean(250..299) = 274.5; 200 average = mean(100..299) = 199.5
        closes = [100.0 + i for i in range(200)]
        return {
            "ticker": ticker.upper(),
            "name": f"{ticker.upper()} Corp",
            "currency": "USD",
            "price": 299.0,
            "pe_forward": 24.5,
            "pe_trailing": 30.1,
            "peg": 1.15,
            "target_mean": 340.0,
            "target_high": 380.0,
            "target_low": 290.0,
            "recommendation": "buy",
            "next_earnings_date": "2026-05-21",
            "closes": closes,
        }

    def fetch_eur_usd_rate(self) -> float:
        return 1.10

    def fetch_sec_submissions(self, ticker: str) -> dict:
        return {
            "ticker": ticker.upper(),
            "cik": "0001045810",
            "entity_name": "NVIDIA CORP",
            "recent_filings": [
                {
                    "form": "10-K",
                    "filing_date": "2026-02-26",
                    "accession_number": "0001045810-26-000012",
                    "primary_document": "nvda-20260125.htm",
                    "excerpt": "NVIDIA reported record Data Center revenue driven by Blackwell architecture.",
                }
            ],
        }

    def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
        return []

    def fetch_quote_brief(self, ticker: str) -> dict:
        return {"ticker": ticker.upper(), "name": f"{ticker.upper()} Corp", "currency": "USD", "price": 299.0, "previous_close": 290.0}

    def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict]:
        return []


@pytest.mark.asyncio
async def test_quick_metrics_computes_sma50_sma200_rsi_and_trend():
    toolkit = ResearchToolkit(data_provider=FakeMarketDataProvider())
    metrics = await toolkit.get_quick_metrics("nvda")

    assert metrics.ticker == "NVDA"
    assert metrics.price == 299.0
    assert metrics.sma_50 == 274.5
    assert metrics.sma_200 == 199.5
    assert metrics.rsi_14 == 100.0
    assert metrics.high_52w == 299.0
    assert metrics.low_52w == 100.0
    assert metrics.trend_code == "strong_bullish"
    assert "Strong Bullish" in metrics.trend
    assert metrics.next_earnings_date == "2026-05-21"


@pytest.mark.asyncio
async def test_quick_metrics_returns_none_for_sma_when_history_too_short():
    class ShortHistoryProvider(FakeMarketDataProvider):
        def fetch_ticker_snapshot(self, ticker: str) -> dict:
            snap = super().fetch_ticker_snapshot(ticker)
            snap["closes"] = [100.0 + i for i in range(30)]
            snap["price"] = 129.0
            return snap

    toolkit = ResearchToolkit(data_provider=ShortHistoryProvider())
    metrics = await toolkit.get_quick_metrics("SHORT")
    assert metrics.sma_50 is None
    assert metrics.sma_200 is None
    assert metrics.trend_code == "insufficient_history"


@pytest.mark.asyncio
async def test_watchlist_evaluation_classifies_entry_zones_accurately():
    toolkit = ResearchToolkit(data_provider=FakeMarketDataProvider())
    results = await toolkit.evaluate_watchlist(
        [
            WatchlistEntryInput(ticker="INSIDE", entry_low_usd=290.0, entry_high_usd=310.0),
            WatchlistEntryInput(ticker="NEAR", entry_low_usd=285.0, entry_high_usd=290.0),  # +3.10%
            WatchlistEntryInput(ticker="EXTENDED", entry_low_usd=200.0, entry_high_usd=220.0),  # +35.91%
            WatchlistEntryInput(ticker="BELOW", entry_low_usd=310.0, entry_high_usd=330.0),  # -3.55%
        ]
    )

    by_ticker = {r.ticker: r for r in results}
    assert by_ticker["INSIDE"].status == "INSIDE ENTRY ZONE"
    assert by_ticker["INSIDE"].distance_pct == 0.0
    assert by_ticker["NEAR"].status == "NEAR ENTRY (<4%)"
    assert by_ticker["NEAR"].distance_pct == 3.1
    assert by_ticker["EXTENDED"].status == "EXTENDED (>10%)"
    assert by_ticker["BELOW"].status == "BELOW ENTRY ZONE"
    assert by_ticker["BELOW"].price_eur == round(299.0 / 1.10, 2)


@pytest.mark.asyncio
async def test_sec_filings_builds_edgar_document_links_and_excerpts():
    toolkit = ResearchToolkit(data_provider=FakeMarketDataProvider())
    sec = await toolkit.get_sec_filings("NVDA")

    assert sec.cik == "0001045810"
    assert len(sec.filings) == 1
    assert sec.filings[0].form == "10-K"
    assert (
        sec.filings[0].document_url
        == "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000012/nvda-20260125.htm"
    )
    assert "Blackwell" in sec.filings[0].excerpt


@pytest.mark.asyncio
async def test_stock_search_watchlist_quotes_and_important_first_news():
    class RichMarketProvider(FakeMarketDataProvider):
        def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
            return [
                {
                    "symbol": "MU",
                    "shortname": "Micron Technology, Inc.",
                    "exchDisp": "NASDAQ",
                    "quoteType": "EQUITY",
                    "sector": "Technology",
                },
                {
                    "symbol": "SMU00=F",
                    "shortname": "Micron Future",
                    "exchDisp": "CME",
                    "quoteType": "FUTURE",
                },
            ]

        def fetch_quote_brief(self, ticker: str) -> dict:
            if ticker.upper() == "FAIL":
                raise RuntimeError("Upstream timeout")
            return {
                "ticker": ticker.upper(),
                "name": "Micron Technology, Inc.",
                "currency": "USD",
                "price": 120.0,
                "previous_close": 100.0,
            }

        def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict]:
            t = ticker.upper()
            if t == "MU":
                return [
                    {
                        "id": "n-general-newer",
                        "content": {
                            "title": "Why Tech Investors Are Watching Memory Stocks This Week",
                            "summary": "General market commentary.",
                            "pubDate": "2026-12-07T14:00:00Z",
                            "provider": {"displayName": "MarketWatch"},
                            "clickThroughUrl": {"url": "https://example.com/general-newer"},
                        },
                    },
                    {
                        "id": "n-important-rating",
                        "content": {
                            "title": "Bernstein Downgrades Micron After Rally, Cuts Rating",
                            "summary": "Analyst sees lower margin expansion.",
                            "pubDate": "2026-12-07T09:00:00Z",
                            "provider": {"displayName": "Stocktwits"},
                            "clickThroughUrl": {"url": "https://example.com/rating-cut"},
                        },
                    },
                    {
                        "id": "n-shared",
                        "content": {
                            "title": "NVDA and MU Beat Q3 Earnings Guidance",
                            "summary": "Strong AI HBM revenue growth.",
                            "pubDate": "2026-12-07T12:00:00Z",
                            "provider": {"displayName": "Reuters"},
                            "clickThroughUrl": {"url": "https://example.com/shared"},
                        },
                    },
                ]
            if t == "NVDA":
                return [
                    {
                        "id": "n-shared-dup",
                        "content": {
                            "title": "NVDA and MU Beat Q3 Earnings Guidance",
                            "summary": "Strong AI HBM revenue growth.",
                            "pubDate": "2026-12-07T12:00:00Z",
                            "provider": {"displayName": "Reuters"},
                            "clickThroughUrl": {"url": "https://example.com/shared"},
                        },
                    }
                ]
            return []

    toolkit = ResearchToolkit(data_provider=RichMarketProvider())

    search_results = await toolkit.search_stocks("Micron")
    assert [r["symbol"] for r in search_results] == ["MU"]
    assert search_results[0]["exchange"] == "NASDAQ"

    quotes = await toolkit.get_watchlist_quotes(
        [
            {"ticker": "MU", "name": "Micron", "exchange": "NASDAQ", "isin": ""},
            {"ticker": "FAIL", "name": "Broken", "exchange": "", "isin": ""},
        ]
    )
    assert quotes[0]["price"] == 120.0
    assert quotes[0]["change_pct"] == 20.0
    assert quotes[1]["price"] is None

    news = await toolkit.get_watchlist_news(["MU", "NVDA"])
    # Deduplicated: shared Reuters article appears once and carries both tickers
    assert len(news) == 3
    # Important catalyst news strictly comes BEFORE newer general news
    assert [n["importance"] for n in news] == ["important", "important", "general"]
    assert news[0]["url"] == "https://example.com/shared"
    assert set(news[0]["tickers"]) == {"MU", "NVDA"}
    assert news[1]["category_tag"] == "Analyst Rating"
    assert news[2]["title"].startswith("Why Tech Investors")


@pytest.mark.asyncio
async def test_eur_usd_rate_is_cached_and_safe():
    class CountingFxProvider(FakeMarketDataProvider):
        def __init__(self) -> None:
            self.calls = 0

        def fetch_eur_usd_rate(self) -> float:
            self.calls += 1
            return 1.11 if self.calls == 1 else 0.0

    provider = CountingFxProvider()
    toolkit = ResearchToolkit(data_provider=provider)
    r1 = await toolkit.get_eur_usd_rate()
    r2 = await toolkit.get_eur_usd_rate()
    assert r1 == 1.11
    assert r2 == 1.11
    assert provider.calls == 1

    # Invalid/non-positive rate falls back safely to 1.085
    class BrokenFxProvider(FakeMarketDataProvider):
        def fetch_eur_usd_rate(self) -> float:
            return -2.0

    broken_toolkit = ResearchToolkit(data_provider=BrokenFxProvider())
    assert await broken_toolkit.get_eur_usd_rate() == 1.085


@pytest.mark.asyncio
async def test_live_premarket_change_and_exchange_priority():
    class LivePrefProvider(FakeMarketDataProvider):
        def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
            return [
                {"symbol": "QBTS.SW", "shortname": "D-Wave CH", "exchDisp": "Swiss", "exchange": "EBS", "quoteType": "EQUITY"},
                {"symbol": "QBTS", "shortname": "D-Wave Quantum Inc.", "exchDisp": "NASDAQ", "exchange": "NMS", "quoteType": "EQUITY"},
            ]

        def fetch_quote_brief(self, ticker: str) -> dict:
            return {
                "ticker": "NVDA",
                "name": "NVIDIA Corporation",
                "exchange": "NMS",
                "currency": "USD",
                "price": 131.15,
                "previous_close": 138.81,
                "change_pct": -5.52,
            }

    toolkit = ResearchToolkit(data_provider=LivePrefProvider())
    ranked = await toolkit.search_stocks("D-WAVE QUANTUM")
    assert ranked[0]["symbol"] == "QBTS"

    quotes = await toolkit.get_watchlist_quotes([{"ticker": "NVDA", "name": "NVIDIA"}])
    assert quotes[0]["price"] == 131.15
    assert quotes[0]["change_pct"] == -5.52


def test_yahoo_chart_payload_parsing_and_search_news_epoch():
    from trading_gpt.tools.research import _normalize_news_article, _parse_yahoo_chart_payload

    chart_payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": "NVDA",
                        "shortName": "NVIDIA Corporation",
                        "currency": "USD",
                        "exchangeName": "NMS",
                        "regularMarketPrice": 138.81,
                        "chartPreviousClose": 150.57,
                        "currentTradingPeriod": {
                            "pre": {"start": 1000, "end": 2000},
                            "regular": {"start": 2000, "end": 5000},
                            "post": {"start": 5000, "end": 7000},
                        },
                    },
                    "timestamp": [1200, 1500, None],
                    "indicators": {"quote": [{"close": [132.0, 131.16, None]}]},
                }
            ]
        }
    }

    # During pre-market (ts=1500) with live pre-market bar (ts=1500 >= 1000), use 131.16 vs regular close 138.81
    pre_brief = _parse_yahoo_chart_payload("NVDA", chart_payload, now_ts=1500.0)
    assert pre_brief["price"] == 131.16
    assert pre_brief["previous_close"] == 138.81
    assert pre_brief["currency"] == "USD"
    assert pre_brief["exchange"] == "NMS"

    # During post-market (ts=5500) BEFORE any post-market bar trades (last bar ts=1500 < 5000),
    # do not misreport a pre/regular bar as post-market price
    no_post_trade_brief = _parse_yahoo_chart_payload("NVDA", chart_payload, now_ts=5500.0)
    assert no_post_trade_brief["price"] == 138.81
    assert no_post_trade_brief["previous_close"] == 150.57

    # Once a post-market bar arrives (ts=5400 >= post.start=5000), report it in POST & POSTPOST
    post_payload = {
        "chart": {
            "result": [
                {
                    **chart_payload["chart"]["result"][0],
                    "timestamp": [4800, 5400],
                    "indicators": {"quote": [{"close": [138.81, 141.25]}]},
                }
            ]
        }
    }
    post_brief = _parse_yahoo_chart_payload("NVDA", post_payload, now_ts=5600.0)
    assert post_brief["price"] == 141.25
    assert post_brief["previous_close"] == 138.81

    postpost_brief = _parse_yahoo_chart_payload("NVDA", post_payload, now_ts=8500.0)
    assert postpost_brief["price"] == 141.25
    assert postpost_brief["previous_close"] == 138.81

    # During regular session (ts=3000), use regularMarketPrice 138.81 vs chartPreviousClose 150.57
    reg_brief = _parse_yahoo_chart_payload("NVDA", chart_payload, now_ts=3000.0)
    assert reg_brief["price"] == 138.81
    assert reg_brief["previous_close"] == 150.57

    # If bar timestamps are missing in pre-market, do not assume stale closes are live pre-market prices
    no_ts_brief = _parse_yahoo_chart_payload(
        "NVDA",
        {
            "chart": {
                "result": [
                    {
                        "meta": chart_payload["chart"]["result"][0]["meta"],
                        "indicators": {"quote": [{"close": [132.0, 131.16]}]},
                    }
                ]
            }
        },
        now_ts=1500.0,
    )
    assert no_ts_brief["price"] == 138.81
    assert no_ts_brief["previous_close"] == 150.57

    # Search fallback news uses integer providerPublishTime + link
    normalized = _normalize_news_article(
        "NVDA",
        {
            "uuid": "s1",
            "title": "Nvidia Beat Q3 Earnings Forecasts",
            "publisher": "Reuters",
            "link": "https://example.com/nvda-q3",
            "providerPublishTime": 1700000000,
        },
    )
    assert normalized is not None
    epoch, art = normalized
    assert epoch == 1700000000.0
    assert art["importance"] == "important"
    assert art["published_at"].startswith("2023-11-14T")
    assert art["url"] == "https://example.com/nvda-q3"


def test_live_market_data_provider_uses_cookieless_yahoo_fallbacks_when_yfinance_fails(monkeypatch):
    from trading_gpt.tools import research

    class FailingTicker:
        @property
        def info(self):
            raise RuntimeError("HTTP Error 401: Invalid Crumb")

        def history(self, period: str = "1y"):
            raise RuntimeError("HTTP Error 401: Invalid Crumb")

        @property
        def calendar(self):
            raise RuntimeError("HTTP Error 401: Invalid Crumb")

        @property
        def news(self):
            raise RuntimeError("HTTP Error 401: User is unable to access this feature")

    class FailingSearch:
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("HTTP Error 401: Invalid Crumb")

    monkeypatch.setattr(research.yf, "Ticker", lambda _sym: FailingTicker())
    monkeypatch.setattr(research.yf, "Search", FailingSearch)

    def fake_fetch_json(url: str) -> dict:
        if "/v8/finance/chart/" in url and "interval=5m" in url:
            return {
                "chart": {
                    "result": [
                        {
                            "meta": {
                                "shortName": "NVIDIA Corp",
                                "exchangeName": "NMS",
                                "currency": "USD",
                                "regularMarketPrice": 139.5,
                                "chartPreviousClose": 135.0,
                            },
                            "timestamp": [1000, 1300],
                            "indicators": {"quote": [{"close": [136.0, 139.5]}]},
                        }
                    ]
                }
            }
        if "/v8/finance/chart/" in url and "range=1y" in url:
            return {
                "chart": {
                    "result": [
                        {
                            "meta": {"shortName": "NVIDIA Corp", "currency": "USD"},
                            "timestamp": [100, 200, 300],
                            "indicators": {"quote": [{"close": [110.0, 125.0, 139.5]}]},
                        }
                    ]
                }
            }
        if "/v1/finance/search" in url:
            return {
                "quotes": [{"symbol": "NVDA", "shortname": "NVIDIA Corp", "exchDisp": "NASDAQ"}],
                "news": [{"uuid": "u1", "title": "NVDA Update", "link": "https://example.com/u1", "providerPublishTime": 1700000100}],
            }
        return {}

    provider = research.LiveMarketDataProvider(json_fetcher=fake_fetch_json)

    brief = provider.fetch_quote_brief("NVDA")
    assert brief["price"] == 139.5
    assert brief["previous_close"] == 135.0
    assert brief["exchange"] == "NMS"

    snap = provider.fetch_ticker_snapshot("NVDA")
    assert snap["price"] == 139.5
    assert snap["closes"] == [110.0, 125.0, 139.5]
    assert snap["name"] == "NVIDIA Corp"

    search_items = provider.search_market_quotes("NVDA")
    assert search_items[0]["symbol"] == "NVDA"

    news_items = provider.fetch_ticker_news("NVDA")
    assert news_items[0]["uuid"] == "u1"


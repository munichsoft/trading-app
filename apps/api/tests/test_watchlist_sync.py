import pytest

from trading_gpt.auth.session_store import SessionStore
from trading_gpt.broker.mcp_adapter import ScalableMcpAdapter
from trading_gpt.broker.port import McpToolSpec
from trading_gpt.tools.research import ResearchToolkit


class FakeScalableWatchlistBackend:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self) -> list[McpToolSpec]:
        return [
            McpToolSpec(name="list_accessible_portfolios", description="List portfolios", input_schema={}),
            McpToolSpec(name="get_portfolio_overview", description="Overview", input_schema={}),
            McpToolSpec(name="get_portfolio_cash_breakdown", description="Cash", input_schema={}),
            McpToolSpec(name="get_portfolio_holdings", description="Holdings", input_schema={}),
            McpToolSpec(
                name="search_securities",
                description="Search securities",
                input_schema={"type": "object", "properties": {"portfolio_id": {"type": "string"}, "query": {"type": "string"}}},
            ),
            McpToolSpec(
                name="broker_watchlist_add",
                description="Add watchlist",
                input_schema={"type": "object", "properties": {"portfolio_id": {"type": "string"}, "isin": {"type": "string"}}},
            ),
            McpToolSpec(
                name="broker_watchlist_remove",
                description="Remove watchlist",
                input_schema={"type": "object", "properties": {"portfolio_id": {"type": "string"}, "isin": {"type": "string"}}},
            ),
        ]

    async def call_tool(self, name: str, arguments: dict) -> object:
        self.calls.append((name, arguments))
        if name == "list_accessible_portfolios":
            return {"portfolios": [{"id": "p_main"}]}
        if name == "search_securities":
            return {"items": [{"name": "NVIDIA Corp", "symbol": "NVDA", "isin": "US67066G1040"}]}
        if name == "get_portfolio_overview":
            return {"valuation": {"total": 2500.0}}
        if name == "get_portfolio_cash_breakdown":
            return {"cash_balance": 200.0}
        if name == "get_portfolio_holdings":
            return {
                "holdings": [
                    {
                        "name": "D-WAVE QUANTUM   DL-,0001",
                        "isin": "US26740W1099",
                        "filled": 3,
                        "fifo_price": 8.0,
                        "quote_mid_price": 9.1,
                    }
                ]
            }
        return {"ok": True}


class FakeMarketSearchProvider:
    def fetch_ticker_snapshot(self, ticker: str) -> dict:
        return {"ticker": ticker, "name": ticker, "currency": "USD", "price": 100.0, "closes": [95.0, 100.0]}

    def fetch_eur_usd_rate(self) -> float:
        return 1.10

    def fetch_sec_submissions(self, ticker: str) -> dict:
        return {"ticker": ticker, "cik": "", "entity_name": ticker, "recent_filings": []}

    def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
        q = query.lower()
        if "us26740w1099" in q or q == "d-wave quantum":
            return [{"symbol": "QBTS", "shortname": "D-Wave Quantum Inc.", "exchDisp": "NASDAQ", "exchange": "NMS", "quoteType": "EQUITY"}]
        return []

    def fetch_quote_brief(self, ticker: str) -> dict:
        return {"ticker": ticker.upper(), "name": ticker.upper(), "currency": "USD", "price": 100.0, "previous_close": 95.0}

    def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict]:
        return []


@pytest.mark.asyncio
async def test_sync_watchlist_add_remove_and_import_holdings(tmp_path):
    from trading_gpt.broker.watchlist_sync import (
        import_scalable_holdings_to_watchlist,
        resolve_isin_via_broker,
        sync_watchlist_add,
        sync_watchlist_remove,
    )

    backend = FakeScalableWatchlistBackend()
    broker = ScalableMcpAdapter(mcp_url="https://mcp.scalable.capital/mcp", access_token="tok", backend=backend)

    synced, resolved_isin = await sync_watchlist_add(broker, ticker="NVDA", name="NVIDIA")
    assert synced is True
    assert resolved_isin == "US67066G1040"
    assert ("broker_watchlist_add", {"portfolio_id": "p_main", "isin": "US67066G1040"}) in backend.calls

    # Strict matching: unrelated ticker with name="" must NOT match NVIDIA's ISIN
    no_match = await resolve_isin_via_broker(
        broker=broker,
        tool_map={t.name: t for t in await backend.list_tools()},
        portfolio_id="p_main",
        ticker="UNRELATED",
        name="",
    )
    assert no_match == ""

    removed = await sync_watchlist_remove(broker, ticker="NVDA", isin="US67066G1040")
    assert removed is True
    assert ("broker_watchlist_remove", {"portfolio_id": "p_main", "isin": "US67066G1040"}) in backend.calls

    store = SessionStore(secret_key="test-secret-wl-sync", db_path=tmp_path / "sync.db")
    owner_id = store.resolve_visitor_id(store.issue_visitor_cookie())
    assert owner_id is not None

    # Pre-existing Swiss .SW ticker sharing D-Wave's ISIN should upgrade cleanly to QBTS
    store.ensure_watchlist_seeded(owner_id)
    store.add_watchlist_item(owner_id, ticker="QBTS.SW", name="D-Wave CH", exchange="EBS", isin="US26740W1099")

    toolkit = ResearchToolkit(data_provider=FakeMarketSearchProvider())
    imported, errors, success_count = await import_scalable_holdings_to_watchlist(
        broker=broker,
        toolkit=toolkit,
        store=store,
        owner_id=owner_id,
    )
    assert errors == []
    assert success_count >= 1
    assert [item.ticker for item in imported] == ["QBTS"]
    assert imported[0].isin == "US26740W1099"
    assert "QBTS.SW" not in [i.ticker for i in store.list_watchlist(owner_id, seed_if_new=False)]

import json

import httpx
import pytest

from trading_gpt.agent.orchestrator import LlmResponse, ToolCallRequest
from trading_gpt.auth.scalable_oauth import ScalableOAuthClient
from trading_gpt.auth.session_store import SessionStore
from trading_gpt.broker.port import McpToolSpec
from trading_gpt.config import Settings
from trading_gpt.main import create_app
from trading_gpt.tools.research import ResearchToolkit


class FakeMarketProvider:
    def fetch_ticker_snapshot(self, ticker: str) -> dict:
        return {
            "ticker": ticker.upper(),
            "name": "Alphabet Inc.",
            "currency": "USD",
            "price": 195.0,
            "pe_forward": 21.0,
            "pe_trailing": 24.0,
            "peg": 1.1,
            "target_mean": 225.0,
            "target_high": 250.0,
            "target_low": 180.0,
            "recommendation": "buy",
            "next_earnings_date": "2026-04-28",
            "closes": [170.0 + i for i in range(40)],
        }

    def fetch_eur_usd_rate(self) -> float:
        return 1.09

    def fetch_sec_submissions(self, ticker: str) -> dict:
        return {"ticker": ticker.upper(), "cik": "0001652044", "entity_name": "Alphabet", "recent_filings": []}

    def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
        return []

    def fetch_quote_brief(self, ticker: str) -> dict:
        return {"ticker": ticker.upper(), "name": ticker.upper(), "currency": "USD", "price": 195.0, "previous_close": 190.0}

    def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict]:
        return []


class FakeLlm:
    async def generate(self, history, tool_specs, system_instruction) -> LlmResponse:
        if any(item.kind == "tool_results" for item in history):
            return LlmResponse(text="GOOGL trades at $195.00.")
        return LlmResponse(tool_calls=[ToolCallRequest(name="get_quick_metrics", arguments={"ticker": "GOOGL"})])


class FakeMcpBackend:
    async def list_tools(self) -> list[McpToolSpec]:
        return [
            McpToolSpec(name="broker_overview", description="Overview", input_schema={}),
            McpToolSpec(name="broker_holdings", description="Holdings", input_schema={}),
            McpToolSpec(name="broker_cash_breakdown", description="Cash", input_schema={}),
        ]

    async def call_tool(self, name: str, arguments: dict) -> object:
        if name == "broker_overview":
            return {"valuation": {"total": 12000.0, "securities": 10000.0, "crypto": 0.0}}
        if name == "broker_cash_breakdown":
            return {"cash_balance": 2000.0, "buying_power": 2000.0}
        if name == "broker_holdings":
            return {
                "items": [
                    {
                        "name": "Alphabet A",
                        "isin": "US02079K3059",
                        "quantity": 10,
                        "fifo_price": 200.0,
                        "quote_mid_price": 212.0,
                        "valuation": 2120.0,
                    }
                ]
            }
        return {}


def _mock_oauth_transport() -> httpx.MockTransport:
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/.well-known/oauth-protected-resource/mcp"):
            return httpx.Response(200, json={"resource": "https://mcp.scalable.capital/mcp", "authorization_servers": ["https://mcp.scalable.capital/"]})
        if url.endswith("/.well-known/oauth-authorization-server"):
            return httpx.Response(
                200,
                json={
                    "issuer": "https://mcp.scalable.capital/",
                    "authorization_endpoint": "https://mcp.scalable.capital/authorize",
                    "token_endpoint": "https://mcp.scalable.capital/token",
                    "registration_endpoint": "https://mcp.scalable.capital/register",
                },
            )
        if url.endswith("/register"):
            return httpx.Response(201, json={"client_id": "cid_123"})
        if url.endswith("/token"):
            counter["n"] += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"tok_{counter['n']}",
                    "refresh_token": f"ref_{counter['n']}",
                    "expires_in": 1200,
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_auth_lifecycle_isolates_multi_user_sessions_and_streams_chat(tmp_path):
    settings = Settings(
        GEMINI_API_KEY="fake-gemini-key",
        SESSION_SECRET="test-session-secret-123",
        PUBLIC_APP_URL="http://localhost:3000",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=_mock_oauth_transport()))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions.db")
    toolkit = ResearchToolkit(data_provider=FakeMarketProvider(), gemini_api_key="fake-gemini-key")

    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=FakeLlm(),
        mcp_backend_factory=lambda token: FakeMcpBackend(),
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as alice, httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as bob:
        health = await alice.get("/api/health")
        assert health.status_code == 200
        assert health.json()["gemini_configured"] is True

        # Unauthenticated status & portfolio check
        st0 = await alice.get("/api/auth/scalable/status")
        assert st0.json()["connected"] is False
        assert (await alice.get("/api/portfolio")).status_code == 401

        # Alice completes login -> callback
        login_res = await alice.get("/api/auth/scalable/login", follow_redirects=False)
        assert login_res.status_code == 302
        location = login_res.headers["location"]
        from urllib.parse import parse_qs, urlparse

        state_a = parse_qs(urlparse(location).query)["state"][0]
        cb_a = await alice.get(f"/api/auth/scalable/callback?code=code_a&state={state_a}", follow_redirects=False)
        assert cb_a.status_code == 302
        assert cb_a.headers["location"].endswith("/?connected=1")

        # Bob logs in separately
        login_b = await bob.get("/api/auth/scalable/login", follow_redirects=False)
        state_b = parse_qs(urlparse(login_b.headers["location"]).query)["state"][0]
        await bob.get(f"/api/auth/scalable/callback?code=code_b&state={state_b}", follow_redirects=False)

        assert (await alice.get("/api/auth/scalable/status")).json()["connected"] is True
        assert (await bob.get("/api/auth/scalable/status")).json()["connected"] is True

        # Authenticated portfolio endpoint returns +5% targets
        port_res = await alice.get("/api/portfolio")
        assert port_res.status_code == 200
        port_json = port_res.json()
        assert port_json["total_valuation"] == 12000.0
        assert port_json["cash_balance"] == 2000.0
        assert port_json["holdings"][0]["target_5pct_price"] == 210.0
        assert port_json["holdings"][0]["reached_5pct"] is True

        # Alice logs out; Bob remains connected
        await alice.post("/api/auth/scalable/logout")
        assert (await alice.get("/api/auth/scalable/status")).json()["connected"] is False
        assert (await bob.get("/api/auth/scalable/status")).json()["connected"] is True

        # Chat SSE stream returns widget + token + done
        chat_res = await alice.post(
            "/api/chat",
            json={"messages": [{"role": "user", "content": "Check GOOGL"}], "deep_debate": False},
        )
        assert chat_res.status_code == 200
        assert "text/event-stream" in chat_res.headers["content-type"]

        parsed_events = []
        for line in chat_res.text.splitlines():
            if line.startswith("data: "):
                parsed_events.append(json.loads(line[len("data: ") :]))

        kinds = [e["type"] for e in parsed_events]
        assert "widget" in kinds
        assert "token" in kinds
        assert kinds[-1] == "done"


@pytest.mark.asyncio
async def test_portfolio_endpoint_discovers_accessible_portfolios_via_scalable_mcp_names(tmp_path):
    class MultiPortfolioMcpBackend:
        async def list_tools(self) -> list[McpToolSpec]:
            return [
                McpToolSpec(name="list_accessible_portfolios", description="List", input_schema={}),
                McpToolSpec(name="get_portfolio_overview", description="Overview", input_schema={}),
                McpToolSpec(name="get_portfolio_cash_breakdown", description="Cash", input_schema={}),
                McpToolSpec(name="get_portfolio_holdings", description="Holdings", input_schema={}),
            ]

        async def call_tool(self, name: str, arguments: dict) -> object:
            if name == "list_accessible_portfolios":
                return {"portfolios": [{"id": "p_empty", "name": "Broker 2"}, {"id": "p_main", "name": "Broker"}]}
            pid = arguments.get("portfolio_id")
            if pid == "p_empty":
                if name == "get_portfolio_overview":
                    return {"valuation": {"total": 0.0}}
                if name == "get_portfolio_cash_breakdown":
                    return {"cash_balance": 0.0}
                return {"holdings": []}
            if pid == "p_main":
                if name == "get_portfolio_overview":
                    return {"valuation": {"total": 8500.0, "securities": 7500.0, "crypto": 0.0}}
                if name == "get_portfolio_cash_breakdown":
                    return {"cash_balance": 1000.0, "buying_power": 1000.0}
                if name == "get_portfolio_holdings":
                    return {
                        "holdings": [
                            {
                                "name": "Broadcom",
                                "isin": "US11135F1012",
                                "quantity": 5,
                                "fifo_price": 300.0,
                                "quote_mid_price": 320.0,
                                "valuation": 1600.0,
                            }
                        ]
                    }
            return {}

    settings = Settings(
        GEMINI_API_KEY="fake-gemini-key",
        SESSION_SECRET="test-session-secret-123",
        PUBLIC_APP_URL="http://localhost:3000",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=_mock_oauth_transport()))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions2.db")
    toolkit = ResearchToolkit(data_provider=FakeMarketProvider(), gemini_api_key="fake-gemini-key")

    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=FakeLlm(),
        mcp_backend_factory=lambda token: MultiPortfolioMcpBackend(),
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        from urllib.parse import parse_qs, urlparse

        login_res = await client.get("/api/auth/scalable/login", follow_redirects=False)
        state = parse_qs(urlparse(login_res.headers["location"]).query)["state"][0]
        await client.get(f"/api/auth/scalable/callback?code=c1&state={state}", follow_redirects=False)

        port_res = await client.get("/api/portfolio")
        assert port_res.status_code == 200
        body = port_res.json()
        assert body["total_valuation"] == 8500.0
        assert body["cash_balance"] == 1000.0
        assert len(body["holdings"]) == 1
        assert body["holdings"][0]["name"] == "Broadcom"
        assert body["holdings"][0]["target_5pct_price"] == 315.0


@pytest.mark.asyncio
async def test_portfolio_endpoint_surfaces_broker_errors_and_supports_camelcase_portfolio_id(tmp_path):
    class SchemaAndErrorBackend:
        def __init__(self, fail_expired: bool = False) -> None:
            self.fail_expired = fail_expired

        async def list_tools(self) -> list[McpToolSpec]:
            schema_camel = {"type": "object", "properties": {"portfolioId": {"type": "string"}}}
            return [
                McpToolSpec(name="list_accessible_portfolios", description="List", input_schema={}),
                McpToolSpec(name="get_portfolio_overview", description="Overview", input_schema=schema_camel),
                McpToolSpec(name="get_portfolio_holdings", description="Holdings", input_schema=schema_camel),
            ]

        async def call_tool(self, name: str, arguments: dict) -> object:
            if self.fail_expired:
                from trading_gpt.broker.mcp_adapter import UnauthorizedTokenError

                raise UnauthorizedTokenError("Scalable session expired")
            if name == "list_accessible_portfolios":
                return {"portfolios": [{"portfolioId": "p_camel"}]}
            if arguments.get("portfolioId") == "p_camel":
                if name == "get_portfolio_overview":
                    return {"totalValuation": 2500.0}
                if name == "get_portfolio_holdings":
                    return {
                        "holdings": [
                            {"name": "Alphabet", "isin": "US02079K3059", "quantity": 10, "fifo_price": 150.0, "quote_mid_price": 165.0}
                        ]
                    }
            return {}

    settings = Settings(
        GEMINI_API_KEY="fake-gemini-key",
        SESSION_SECRET="test-session-secret-123",
        PUBLIC_APP_URL="http://localhost:3000",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=_mock_oauth_transport()))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions3.db")
    toolkit = ResearchToolkit(data_provider=FakeMarketProvider(), gemini_api_key="fake-gemini-key")

    backend_instance = SchemaAndErrorBackend(fail_expired=False)
    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=FakeLlm(),
        mcp_backend_factory=lambda token: backend_instance,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        from urllib.parse import parse_qs, urlparse

        login_res = await client.get("/api/auth/scalable/login", follow_redirects=False)
        state = parse_qs(urlparse(login_res.headers["location"]).query)["state"][0]
        await client.get(f"/api/auth/scalable/callback?code=c1&state={state}", follow_redirects=False)

        ok_res = await client.get("/api/portfolio")
        assert ok_res.status_code == 200
        assert ok_res.json()["holdings"][0]["name"] == "Alphabet"

        backend_instance.fail_expired = True
        err_res = await client.get("/api/portfolio")
        assert err_res.status_code == 401


@pytest.mark.asyncio
async def test_portfolio_endpoint_enriches_missing_quotes_via_get_security_quote(tmp_path):
    class QuoteEnrichBackend:
        async def list_tools(self) -> list[McpToolSpec]:
            return [
                McpToolSpec(name="list_accessible_portfolios", description="List", input_schema={}),
                McpToolSpec(name="get_portfolio_overview", description="Overview", input_schema={}),
                McpToolSpec(name="get_portfolio_cash_breakdown", description="Cash", input_schema={}),
                McpToolSpec(name="get_portfolio_holdings", description="Holdings", input_schema={}),
                McpToolSpec(
                    name="get_security_quote",
                    description="Quote",
                    input_schema={
                        "type": "object",
                        "properties": {"portfolio_id": {"type": "string"}, "isin": {"type": "string"}},
                    },
                ),
            ]

        async def call_tool(self, name: str, arguments: dict) -> object:
            if name == "list_accessible_portfolios":
                return {"portfolios": [{"id": "p_empty"}, {"id": "p_active"}]}
            pid = arguments.get("portfolio_id")
            if name == "get_portfolio_overview":
                return {"valuation": {"total": 2000.0 if pid == "p_active" else 0.0}}
            if name == "get_portfolio_cash_breakdown":
                return {"cashAvailableToInvest": 200.0 if pid == "p_active" else 0.0}
            if name == "get_portfolio_holdings":
                if pid == "p_active":
                    return {
                        "holdings": [
                            {
                                "name": "Iren",
                                "isin": "AU0000185993",
                                "filled": 10,
                                "fifo_price": 30.0,
                            }
                        ]
                    }
                return {"holdings": []}
            if name == "get_security_quote" and arguments.get("isin") == "AU0000185993":
                if pid == "p_active":
                    return {"midPrice": 33.0}
                return {}
            return {}

    settings = Settings(
        GEMINI_API_KEY="fake-gemini-key",
        SESSION_SECRET="test-session-secret-123",
        PUBLIC_APP_URL="http://localhost:3000",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=_mock_oauth_transport()))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions_q.db")
    toolkit = ResearchToolkit(data_provider=FakeMarketProvider(), gemini_api_key="fake-gemini-key")

    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=FakeLlm(),
        mcp_backend_factory=lambda token: QuoteEnrichBackend(),
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        from urllib.parse import parse_qs, urlparse

        login_res = await client.get("/api/auth/scalable/login", follow_redirects=False)
        state = parse_qs(urlparse(login_res.headers["location"]).query)["state"][0]
        await client.get(f"/api/auth/scalable/callback?code=c1&state={state}", follow_redirects=False)

        port_res = await client.get("/api/portfolio")
        assert port_res.status_code == 200
        body = port_res.json()
        assert body["cash_balance"] == 200.0
        h = body["holdings"][0]
        assert h["quantity"] == 10.0
        assert h["current_quote"] == 33.0
        assert h["valuation"] == 330.0
        assert h["unrealized_pnl"] == 30.0
        assert h["return_pct"] == 10.0
        assert h["reached_5pct"] is True


@pytest.mark.asyncio
async def test_watchlist_search_and_important_news_endpoints(tmp_path):
    class RichApiMarketProvider(FakeMarketProvider):
        def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
            if "micron" in query.lower():
                return [{"symbol": "MU", "shortname": "Micron Technology, Inc.", "exchDisp": "NASDAQ", "quoteType": "EQUITY"}]
            if "asml" in query.lower():
                return [{"symbol": "ASML", "shortname": "ASML Holding", "exchDisp": "NASDAQ", "quoteType": "EQUITY"}]
            return []

        def fetch_quote_brief(self, ticker: str) -> dict:
            return {
                "ticker": ticker.upper(),
                "name": f"{ticker.upper()} Corp",
                "exchange": "NASDAQ",
                "currency": "USD",
                "price": 150.0,
                "previous_close": 140.0,
            }

        def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict]:
            if ticker.upper() == "ASML":
                return [
                    {
                        "id": "asml-gen",
                        "content": {
                            "title": "Chip equipment makers watch Europe demand",
                            "summary": "Industry note.",
                            "pubDate": "2026-12-07T14:00:00Z",
                            "provider": {"displayName": "WSJ"},
                            "clickThroughUrl": {"url": "https://example.com/asml-gen"},
                        },
                    },
                    {
                        "id": "asml-imp",
                        "content": {
                            "title": "ASML Raises 2027 Revenue Guidance After Bookings Surge",
                            "summary": "Earnings guidance lifted.",
                            "pubDate": "2026-12-07T10:00:00Z",
                            "provider": {"displayName": "Reuters"},
                            "clickThroughUrl": {"url": "https://example.com/asml-imp"},
                        },
                    },
                ]
            return []

    settings = Settings(
        GEMINI_API_KEY="fake-gemini-key",
        SESSION_SECRET="test-session-secret-wl",
        PUBLIC_APP_URL="http://localhost:3000",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=_mock_oauth_transport()))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions_wl.db")
    toolkit = ResearchToolkit(data_provider=RichApiMarketProvider(), gemini_api_key="fake-gemini-key")

    class WatchlistMcpBackend:
        def __init__(self) -> None:
            self.synced_adds: list[dict] = []
            self.synced_removes: list[dict] = []

        async def list_tools(self) -> list[McpToolSpec]:
            return [
                McpToolSpec(name="list_accessible_portfolios", description="List", input_schema={}),
                McpToolSpec(name="get_portfolio_holdings", description="Holdings", input_schema={}),
                McpToolSpec(
                    name="search_securities",
                    description="Search",
                    input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
                ),
                McpToolSpec(
                    name="broker_watchlist_add",
                    description="Add",
                    input_schema={"type": "object", "properties": {"isin": {"type": "string"}}},
                ),
                McpToolSpec(
                    name="broker_watchlist_remove",
                    description="Remove",
                    input_schema={"type": "object", "properties": {"isin": {"type": "string"}}},
                ),
            ]

        async def call_tool(self, name: str, arguments: dict) -> object:
            if name == "list_accessible_portfolios":
                return {"portfolios": [{"id": "p_1"}]}
            if name == "get_portfolio_holdings":
                return {"holdings": [{"name": "Micron", "isin": "US5951121038", "symbol": "MU", "filled": 1}]}
            if name == "search_securities":
                return {"items": [{"symbol": "ASML", "name": "ASML Holding", "isin": "NL0010273215"}]}
            if name == "broker_watchlist_add":
                self.synced_adds.append(arguments)
                return {"ok": True}
            if name == "broker_watchlist_remove":
                self.synced_removes.append(arguments)
                return {"ok": True}
            return {}

    mcp_backend = WatchlistMcpBackend()
    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=FakeLlm(),
        mcp_backend_factory=lambda token: mcp_backend,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Search stocks endpoint works publicly & whitespace add fails cleanly with 422
        s_res = await client.get("/api/stocks/search?q=Micron")
        assert s_res.status_code == 200
        assert s_res.json()["items"][0]["symbol"] == "MU"
        blank_res = await client.post("/api/watchlist", json={"ticker": "   "})
        assert blank_res.status_code == 422

        # Unauthenticated holdings import rejects cleanly with 401
        imp_unauth = await client.post("/api/watchlist/import-scalable")
        assert imp_unauth.status_code == 401

        # 2. First /api/watchlist call seeds starter tickers & issues persistent tg_visitor cookie
        w0 = await client.get("/api/watchlist")
        assert w0.status_code == 200
        assert [i["ticker"] for i in w0.json()["items"]] == ["NVDA", "AVGO", "GOOGL", "MU"]
        assert w0.json()["items"][0]["price"] == 150.0

        # Connect Scalable -> adding ASML syncs BOTH locally and via Scalable MCP
        from urllib.parse import parse_qs, urlparse

        login_res = await client.get("/api/auth/scalable/login", follow_redirects=False)
        state = parse_qs(urlparse(login_res.headers["location"]).query)["state"][0]
        await client.get(f"/api/auth/scalable/callback?code=c1&state={state}", follow_redirects=False)

        add_res = await client.post("/api/watchlist", json={"ticker": "ASML", "name": "ASML Holding", "exchange": "NASDAQ"})
        assert add_res.status_code == 200
        assert add_res.json()["item"]["ticker"] == "ASML"
        assert add_res.json()["scalable_synced"] is True
        assert mcp_backend.synced_adds == [{"isin": "NL0010273215"}]

        # Connected import-scalable succeeds and skips already-seeded MU without error
        imp_res = await client.post("/api/watchlist/import-scalable")
        assert imp_res.status_code == 200
        assert imp_res.json()["imported_count"] == 0

        # 3. Important news sorted FIRST, then general watchlist news
        news_res = await client.get("/api/news?tickers=ASML")
        assert news_res.status_code == 200
        news_items = news_res.json()["items"]
        assert [n["importance"] for n in news_items] == ["important", "general"]
        assert news_items[0]["category_tag"] == "Earnings"

        # 4. Connected DELETE syncs removal to Scalable MCP via stored ISIN
        del_asml = await client.delete("/api/watchlist/ASML")
        assert del_asml.status_code == 200
        assert del_asml.json()["scalable_synced"] is True
        assert mcp_backend.synced_removes == [{"isin": "NL0010273215"}]
        w_after = await client.get("/api/watchlist")
        assert "ASML" not in [i["ticker"] for i in w_after.json()["items"]]


@pytest.mark.asyncio
async def test_fx_rate_and_preferred_currency_in_chat(tmp_path):
    captured_instructions: list[str] = []

    class CapturingLlm:
        async def generate(self, history, tool_specs, system_instruction) -> LlmResponse:
            captured_instructions.append(system_instruction)
            return LlmResponse(text="GOOGL is EUR 178.90.")

    settings = Settings(
        GEMINI_API_KEY="fake-gemini-key",
        SESSION_SECRET="test-session-secret-fx",
        PUBLIC_APP_URL="http://localhost:3000",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=_mock_oauth_transport()))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions_fx.db")
    toolkit = ResearchToolkit(data_provider=FakeMarketProvider(), gemini_api_key="fake-gemini-key")

    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=CapturingLlm(),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        fx_res = await client.get("/api/fx-rate")
        assert fx_res.status_code == 200
        assert fx_res.json()["eur_usd"] == 1.09

        chat_res = await client.post(
            "/api/chat",
            json={
                "messages": [{"role": "user", "content": "Analyze GOOGL"}],
                "deep_debate": False,
                "preferred_currency": "EUR",
            },
        )
        assert chat_res.status_code == 200
        assert any("Preferred display currency: EUR" in instr for instr in captured_instructions)


def test_create_app_works_for_non_editable_install_and_custom_session_db_path(tmp_path, monkeypatch):
    import tempfile

    import trading_gpt.config as cfg_mod

    fake_site_lib = tmp_path / "venv" / "lib"
    fake_site_lib.mkdir(parents=True)
    monkeypatch.setattr(cfg_mod, "REPO_ROOT", fake_site_lib)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path / "sys_tmp"))
    monkeypatch.chdir(tmp_path)

    custom_db = tmp_path / "render_data" / "nested" / "sessions.db"
    custom_settings = Settings(
        GEMINI_API_KEY="fake-key",
        SESSION_SECRET="test-secret-render",
        SESSION_DB_PATH=str(custom_db),
    )
    app_custom = create_app(settings=custom_settings, llm_backend=FakeLlm())
    assert app_custom is not None
    assert custom_db.exists()

    # Without SESSION_DB_PATH when installed in non-editable site-packages and cwd has no apps/api
    fallback_settings = Settings(
        GEMINI_API_KEY="fake-key",
        SESSION_SECRET="test-secret-render-2",
    )
    resolved = fallback_settings.resolved_session_db_path
    assert "venv" not in resolved.parts
    assert resolved.parent == tmp_path / "sys_tmp"
    app_fallback = create_app(settings=fallback_settings, llm_backend=FakeLlm())
    assert app_fallback is not None
    assert resolved.exists()

    # When cwd is the Render repo root containing apps/api under non-editable install
    (tmp_path / "apps" / "api").mkdir(parents=True)
    cwd_settings = Settings(GEMINI_API_KEY="fake-key", SESSION_SECRET="test-secret-render-3")
    assert cwd_settings.resolved_session_db_path == tmp_path / "apps" / "api" / ".sessions.db"
    assert create_app(settings=cwd_settings, llm_backend=FakeLlm()) is not None


@pytest.mark.asyncio
async def test_manual_loopback_pkce_flow_for_non_allowlisted_web_origin(tmp_path):
    def strict_dcr_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/register"):
            body = json.loads(request.content.decode("utf-8"))
            redir = (body.get("redirect_uris") or [""])[0]
            if redir.startswith("https://"):
                return httpx.Response(
                    400,
                    json={
                        "error": "invalid_redirect_uri",
                        "error_description": "Web clients may only register exact redirect URIs from the approved SaaS allowlist.",
                    },
                )
            return httpx.Response(201, json={"client_id": "cid_loopback"})
        return _mock_oauth_transport().handle_request(request)

    settings = Settings(
        GEMINI_API_KEY="fake-key",
        SESSION_SECRET="test-session-manual-oauth",
        PUBLIC_APP_URL="https://my-app.vercel.app",
    )
    oauth = ScalableOAuthClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(strict_dcr_handler)))
    store = SessionStore(secret_key=settings.session_secret, db_path=tmp_path / "sessions_manual.db")
    toolkit = ResearchToolkit(data_provider=FakeMarketProvider(), gemini_api_key="fake-key")

    app = create_app(
        settings=settings,
        session_store=store,
        oauth_client=oauth,
        toolkit=toolkit,
        llm_backend=FakeLlm(),
        mcp_backend_factory=lambda token: FakeMcpBackend(),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as client:
        # 1. Direct /login hits SaaS allowlist error -> gracefully redirects to ?manual_connect=1
        login_res = await client.get("/api/auth/scalable/login", follow_redirects=False)
        assert login_res.status_code == 302
        assert login_res.headers["location"] == "https://my-app.vercel.app/?manual_connect=1"

        # 2. Manual start generates real Scalable authorize URL using loopback callback
        start_res = await client.post("/api/auth/scalable/manual/start")
        assert start_res.status_code == 200
        start_json = start_res.json()
        assert start_json["redirect_uri"] == "http://localhost:34917/callback"
        from urllib.parse import parse_qs, urlparse

        parsed_auth = urlparse(start_json["authorize_url"])
        state = parse_qs(parsed_auth.query)["state"][0]

        # 3. Completing without state returns clean 422
        bad_complete = await client.post("/api/auth/scalable/manual/complete", json={"callback_url": "only-code"})
        assert bad_complete.status_code == 422

        # 3b. OAuth error query or expired/unknown state returns 400
        err_complete = await client.post(
            "/api/auth/scalable/manual/complete",
            json={"callback_url": "http://localhost:34917/callback?error=access_denied"},
        )
        assert err_complete.status_code == 400
        assert "access_denied" in err_complete.json()["detail"]

        expired_complete = await client.post(
            "/api/auth/scalable/manual/complete",
            json={"callback_url": "/callback?code=c_manual&state=expired-state-xyz"},
        )
        assert expired_complete.status_code == 400
        assert "expired" in expired_complete.json()["detail"].lower()

        # 4. Completing with full localhost URL (and scheme-less /callback?...) establishes HttpOnly+Secure session cookie
        start_res2 = await client.post("/api/auth/scalable/manual/start")
        assert start_res2.status_code == 200
        state2 = parse_qs(urlparse(start_res2.json()["authorize_url"]).query)["state"][0]

        ok_scheme_less = await client.post(
            "/api/auth/scalable/manual/complete",
            json={"callback_url": f"/callback?code=c_manual&state={state}"},
        )
        assert ok_scheme_less.status_code == 200

        ok_complete = await client.post(
            "/api/auth/scalable/manual/complete",
            json={"callback_url": f"http://localhost:34917/callback?code=c_manual&state={state2}"},
        )
        assert ok_complete.status_code == 200
        assert ok_complete.json()["connected"] is True
        set_cookie = ok_complete.headers.get("set-cookie", "").lower()
        assert "tg_session=" in set_cookie
        assert "httponly" in set_cookie
        assert "secure" in set_cookie
        assert (await client.get("/api/auth/scalable/status")).json()["connected"] is True
        assert (await client.get("/api/portfolio")).status_code == 200

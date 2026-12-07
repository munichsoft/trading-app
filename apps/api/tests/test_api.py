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

import pytest

from trading_gpt.agent.orchestrator import (
    ChatMessage,
    ChatOrchestrator,
    CooldownRateLimiter,
    LlmResponse,
    ToolCallRequest,
)
from trading_gpt.broker.mcp_adapter import NullBrokerPort, ScalableMcpAdapter
from trading_gpt.broker.port import McpToolSpec
from trading_gpt.tools.research import ResearchToolkit


class FakeMarketProvider:
    def fetch_ticker_snapshot(self, ticker: str) -> dict:
        return {
            "ticker": ticker.upper(),
            "name": "Broadcom Inc.",
            "currency": "USD",
            "price": 350.0,
            "pe_forward": 18.1,
            "pe_trailing": 32.0,
            "peg": 0.42,
            "target_mean": 525.0,
            "target_high": 560.0,
            "target_low": 410.0,
            "recommendation": "strong_buy",
            "next_earnings_date": "2026-06-04",
            "closes": [300.0 + i for i in range(60)],
        }

    def fetch_eur_usd_rate(self) -> float:
        return 1.10

    def fetch_sec_submissions(self, ticker: str) -> dict:
        return {"ticker": ticker.upper(), "cik": "0001730168", "entity_name": "Broadcom", "recent_filings": []}

    def search_market_quotes(self, query: str, limit: int = 8) -> list[dict]:
        return []

    def fetch_quote_brief(self, ticker: str) -> dict:
        return {"ticker": ticker.upper(), "name": "Broadcom Inc.", "currency": "USD", "price": 350.0, "previous_close": 345.0}

    def fetch_ticker_news(self, ticker: str, limit: int = 6) -> list[dict]:
        return []


class FakeDebateRunner:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def run_debate(self, ticker: str, max_rounds: int, gemini_api_key: str, on_progress=None) -> dict:
        self.calls.append(ticker)
        if on_progress is not None:
            on_progress("Market Analyst")
            on_progress("Portfolio Manager")
        return {
            "ticker": ticker,
            "signal": "Overweight",
            "trade_date": "2026-12-07",
            "market_report": "Bullish momentum",
            "sentiment_report": "Positive",
            "news_report": "AI demand strong",
            "fundamentals_report": "Margins expanding",
            "investment_plan": "Accumulate on dips",
            "final_trade_decision": "**Rating**: Overweight",
        }


class FakeMcpBackend:
    def __init__(self) -> None:
        self.called: list[tuple[str, dict]] = []

    async def list_tools(self) -> list[McpToolSpec]:
        return [
            McpToolSpec(name="broker_holdings", description="Holdings", input_schema={"type": "object"}),
            McpToolSpec(name="broker_trade_buy", description="Buy", input_schema={"type": "object"}),
        ]

    async def call_tool(self, name: str, arguments: dict) -> object:
        self.called.append((name, arguments))
        return {"items": [{"name": "Broadcom", "isin": "US11135F1012", "quantity": 5}]}


class FakeLlmBackend:
    def __init__(self, turns: list[LlmResponse]) -> None:
        self._turns = list(turns)
        self.seen_tool_names: list[list[str]] = []

    async def generate(self, messages, tool_specs, system_instruction) -> LlmResponse:
        self.seen_tool_names.append([t["name"] for t in tool_specs])
        return self._turns.pop(0)


@pytest.mark.asyncio
async def test_orchestrator_runs_research_tool_without_broker_and_gates_deep_debate():
    toolkit = ResearchToolkit(
        data_provider=FakeMarketProvider(),
        debate_runner=FakeDebateRunner(),
        gemini_api_key="test-key",
    )
    llm = FakeLlmBackend(
        turns=[
            LlmResponse(
                tool_calls=[ToolCallRequest(name="get_quick_metrics", arguments={"ticker": "AVGO"})],
                text="",
            ),
            LlmResponse(tool_calls=[], text="Broadcom trades at $350.00 with Forward P/E 18.1x."),
        ]
    )

    orch = ChatOrchestrator(llm=llm, toolkit=toolkit)
    events = [
        ev
        async for ev in orch.stream_turn(
            messages=[ChatMessage(role="user", content="Check AVGO metrics")],
            broker=NullBrokerPort(),
            deep_debate=False,
            session_key="anon-1",
        )
    ]

    # Deep debate must NOT be exposed when deep_debate=False
    assert "run_deep_debate" not in llm.seen_tool_names[0]
    assert not any(n.startswith("sc_") for n in llm.seen_tool_names[0])

    types_seen = [e["type"] for e in events]
    assert "tool_start" in types_seen
    assert "widget" in types_seen
    assert "token" in types_seen
    assert types_seen[-1] == "done"

    widgets = [e["widget"] for e in events if e["type"] == "widget"]
    assert widgets[0]["kind"] == "stock_metrics"
    assert widgets[0]["metrics"]["ticker"] == "AVGO"


@pytest.mark.asyncio
async def test_orchestrator_binds_allowed_scalable_mcp_tools_and_enforces_debate_cooldown():
    debate_runner = FakeDebateRunner()
    toolkit = ResearchToolkit(
        data_provider=FakeMarketProvider(),
        debate_runner=debate_runner,
        gemini_api_key="test-key",
    )
    mcp_backend = FakeMcpBackend()
    broker = ScalableMcpAdapter(mcp_url="https://mcp.scalable.capital/mcp", access_token="tok", backend=mcp_backend)
    limiter = CooldownRateLimiter(chat_per_minute=20, deep_debate_cooldown_seconds=60)

    llm = FakeLlmBackend(
        turns=[
            LlmResponse(
                tool_calls=[
                    ToolCallRequest(name="sc_broker_holdings", arguments={}),
                    ToolCallRequest(name="run_deep_debate", arguments={"ticker": "AVGO"}),
                ],
                text="",
            ),
            LlmResponse(tool_calls=[], text="You hold 5 Broadcom shares; TradingAgents verdict: Overweight."),
        ]
    )

    orch = ChatOrchestrator(llm=llm, toolkit=toolkit, rate_limiter=limiter)
    events = [
        ev
        async for ev in orch.stream_turn(
            messages=[ChatMessage(role="user", content="Audit my AVGO holding")],
            broker=broker,
            deep_debate=True,
            session_key="user-alice",
            client_ip="203.0.113.10",
        )
    ]

    # Allowed MCP tool bound, blocked trade tool excluded
    assert "sc_broker_holdings" in llm.seen_tool_names[0]
    assert "sc_broker_trade_buy" not in llm.seen_tool_names[0]
    assert "run_deep_debate" in llm.seen_tool_names[0]
    assert mcp_backend.called == [("broker_holdings", {})]
    assert debate_runner.calls == ["AVGO"]

    # Live debate progress stages streamed before widget
    stages = [e.get("stage") for e in events if e["type"] == "status" and e.get("stage")]
    assert "Market Analyst" in stages
    assert "Portfolio Manager" in stages

    widget_kinds = [e["widget"]["kind"] for e in events if e["type"] == "widget"]
    assert "portfolio_summary" in widget_kinds
    assert "deep_debate" in widget_kinds

    # Second immediate deep_debate from same IP (even with a different session_key) returns cooldown error cleanly
    llm2 = FakeLlmBackend(
        turns=[
            LlmResponse(tool_calls=[ToolCallRequest(name="run_deep_debate", arguments={"ticker": "NVDA"})]),
            LlmResponse(tool_calls=[], text="Cooldown blocked it."),
        ]
    )
    orch2 = ChatOrchestrator(llm=llm2, toolkit=toolkit, rate_limiter=limiter)
    events2 = [
        ev
        async for ev in orch2.stream_turn(
            messages=[ChatMessage(role="user", content="Run debate on NVDA")],
            broker=broker,
            deep_debate=True,
            session_key="user-alice-new-cookie",
            client_ip="203.0.113.10",
        )
    ]
    assert debate_runner.calls == ["AVGO"]
    tool_results = [e for e in events2 if e["type"] == "tool_result" and e["tool"] == "run_deep_debate"]
    assert tool_results[0]["ok"] is False


@pytest.mark.asyncio
async def test_orchestrator_normalizes_real_scalable_mcp_holdings_shapes():
    from trading_gpt.agent.orchestrator import build_portfolio_summary

    summary = build_portfolio_summary(
        {"totalValuation": 5000.0, "securitiesValuation": 4000.0, "cryptoValuation": 0.0},
        {"cashBalance": 1000.0, "buyingPower": 1000.0},
        {
            "holdings": [
                {
                    "securityName": "Nvidia",
                    "isin": "US67066G1040",
                    "shares": 4,
                    "averageBuyPrice": 100.0,
                    "currentPrice": 110.0,
                    "marketValue": 440.0,
                }
            ]
        },
    )
    assert summary["total_valuation"] == 5000.0
    assert summary["cash_balance"] == 1000.0
    assert len(summary["holdings"]) == 1
    h = summary["holdings"][0]
    assert h["name"] == "Nvidia"
    assert h["fifo_price"] == 100.0
    assert h["current_quote"] == 110.0
    assert h["target_5pct_price"] == 105.0
    assert h["reached_5pct"] is True


@pytest.mark.asyncio
async def test_orchestrator_handles_list_data_envelope_missing_quote_and_turn_context():
    from trading_gpt.agent.orchestrator import build_portfolio_summary, merge_portfolio_summaries

    list_wrapped = build_portfolio_summary(
        {},
        {},
        {
            "data": [
                {
                    "instrument": {"name": "ASML", "isin": "NL0010273215"},
                    "quantity": "2",
                    "fifoPrice": {"amount": "700.00"},
                    "unrealizedPnl": 50.0,
                    "returnPct": 3.57,
                }
            ]
        },
    )
    assert len(list_wrapped["holdings"]) == 1
    asml = list_wrapped["holdings"][0]
    assert asml["name"] == "ASML"
    assert asml["fifo_price"] == 700.0
    assert asml["unrealized_pnl"] == 50.0
    assert asml["return_pct"] == 3.57

    merged = merge_portfolio_summaries(
        [
            {"currency": "EUR", "total_valuation": 100.0, "securities_valuation": 0.0, "crypto_valuation": 0.0, "cash_balance": 100.0, "buying_power": 100.0, "holdings": []},
            {"currency": "EUR", "total_valuation": 1500.0, "securities_valuation": 1500.0, "crypto_valuation": 0.0, "cash_balance": 0.0, "buying_power": 0.0, "holdings": list_wrapped["holdings"]},
        ]
    )
    assert merged["total_valuation"] == 1600.0
    assert merged["cash_balance"] == 100.0
    assert len(merged["holdings"]) == 1

    # stream_turn combines get_portfolio_overview + get_portfolio_cash_breakdown + get_portfolio_holdings into portfolio_summary
    class _MultiToolBackend:
        async def list_tools(self) -> list[McpToolSpec]:
            return [
                McpToolSpec(name="get_portfolio_overview", description="Overview", input_schema={}),
                McpToolSpec(name="get_portfolio_cash_breakdown", description="Cash", input_schema={}),
                McpToolSpec(name="get_portfolio_holdings", description="Holdings", input_schema={}),
            ]

        async def call_tool(self, name: str, arguments: dict) -> object:
            responses = {
                "get_portfolio_overview": {"totalValuation": 4200.0, "securitiesValuation": 3200.0},
                "get_portfolio_cash_breakdown": {"cashBalance": 1000.0, "buyingPower": 1000.0},
                "get_portfolio_holdings": {
                    "holdings": [
                        {
                            "securityName": "Broadcom",
                            "isin": "US11135F1012",
                            "shares": 2,
                            "averageBuyPrice": 1500.0,
                            "currentPrice": 1600.0,
                        }
                    ]
                },
            }
            return responses[name]

    broker = ScalableMcpAdapter(
        mcp_url="https://mcp.scalable.capital/mcp",
        access_token="tok",
        backend=_MultiToolBackend(),
    )
    llm = FakeLlmBackend(
        turns=[
            LlmResponse(
                tool_calls=[
                    ToolCallRequest(name="sc_get_portfolio_holdings", arguments={}),
                    ToolCallRequest(name="sc_get_portfolio_overview", arguments={}),
                    ToolCallRequest(name="sc_get_portfolio_cash_breakdown", arguments={}),
                ]
            ),
            LlmResponse(tool_calls=[], text="Done."),
        ]
    )
    orch = ChatOrchestrator(llm=llm, toolkit=ResearchToolkit(data_provider=FakeMarketProvider()))
    events = [
        ev
        async for ev in orch.stream_turn(
            messages=[ChatMessage(role="user", content="My holdings?")],
            broker=broker,
            deep_debate=False,
        )
    ]
    portfolio_widgets = [
        e["widget"]["summary"]
        for e in events
        if e["type"] == "widget" and e["widget"]["kind"] == "portfolio_summary"
    ]
    assert len(portfolio_widgets) == 1
    assert portfolio_widgets[0]["total_valuation"] == 4200.0
    assert portfolio_widgets[0]["cash_balance"] == 1000.0
    assert portfolio_widgets[0]["holdings"][0]["valuation"] == 3200.0


@pytest.mark.asyncio
async def test_orchestrator_normalizes_nested_scalable_inventory_quote_tick_and_payments_cash():
    from trading_gpt.agent.orchestrator import build_portfolio_summary

    summary = build_portfolio_summary(
        {"valuation": {"valuation": 19541.25, "securitiesValuation": 19541.25, "cryptoValuation": 0.0}},
        {"payments": {"buyingPower": {"cashBalance": 450.5, "cashAvailableToInvest": 450.5}}},
        {
            "items": [
                {
                    "name": "Iren",
                    "isin": "AU0000185993",
                    "inventory": {"position": {"filled": 20, "pending": 0, "blocked": 0, "fifoPrice": 29.94}},
                    "portfolioIsinPerformance": {"valuation": 658.80},
                    "quoteTick": {"midPrice": 32.94},
                }
            ]
        },
    )
    assert summary["total_valuation"] == 19541.25
    assert summary["cash_balance"] == 450.5
    assert summary["buying_power"] == 450.5
    h = summary["holdings"][0]
    assert h["quantity"] == 20.0
    assert h["fifo_price"] == 29.94
    assert h["current_quote"] == 32.94
    assert h["valuation"] == 658.80
    assert h["unrealized_pnl"] == 60.0
    assert h["return_pct"] == 10.02
    assert h["reached_5pct"] is True


@pytest.mark.asyncio
async def test_orchestrator_non_masking_nested_dicts_apply_quote_and_synthesis_fallback():
    from trading_gpt.agent.orchestrator import apply_quote_to_holding, build_portfolio_summary

    # Top-level non-empty position without filled and cashBalance=0.0 must NOT mask deeper real values
    summary = build_portfolio_summary(
        {"valuation": {"total": 3000.0}},
        {"cashBalance": 0.0, "payments": {"buyingPower": {"cashBalance": 350.0, "cashAvailableToInvest": 350.0}}},
        {
            "items": [
                {
                    "name": "Nvidia",
                    "isin": "US67066G1040",
                    "position": {"blocked": 0},
                    "inventory": {"position": {"filled": 10, "fifoPrice": 120.0}},
                    "security": {"quoteTick": {"midPrice": 132.0}},
                }
            ]
        },
    )
    assert summary["cash_balance"] == 350.0
    nvda = summary["holdings"][0]
    assert nvda["quantity"] == 10.0
    assert nvda["fifo_price"] == 120.0
    assert nvda["current_quote"] == 132.0
    assert nvda["valuation"] == 1320.0

    # apply_quote_to_holding handles quote <= 0, existing valuation, and recalculation
    unchanged = apply_quote_to_holding(nvda, 0.0)
    assert unchanged["current_quote"] == 132.0
    revalued = apply_quote_to_holding({**nvda, "valuation": 0.0, "current_quote": 0.0}, 150.0)
    assert revalued["valuation"] == 1500.0
    assert revalued["unrealized_pnl"] == 300.0
    assert revalued["return_pct"] == 25.0
    assert revalued["reached_5pct"] is True

    # Failed tool emits tool_result["error"], and max_tool_rounds triggers synthesis fallback cleanly
    llm = FakeLlmBackend(
        turns=[
            LlmResponse(tool_calls=[ToolCallRequest(name="sc_search_securities", arguments={})]),
            LlmResponse(tool_calls=[], text="Could not find security; please share ISIN."),
        ]
    )
    class _FailSearchBackend:
        async def list_tools(self) -> list[McpToolSpec]:
            return [McpToolSpec(name="search_securities", description="Search", input_schema={})]

        async def call_tool(self, name: str, arguments: dict) -> object:
            raise RuntimeError("Missing portfolio_id")

    broker = ScalableMcpAdapter(mcp_url="https://mcp.scalable.capital/mcp", access_token="tok", backend=_FailSearchBackend())
    orch = ChatOrchestrator(llm=llm, toolkit=ResearchToolkit(data_provider=FakeMarketProvider()), max_tool_rounds=1)
    events = [
        ev
        async for ev in orch.stream_turn(
            messages=[ChatMessage(role="user", content="Search Micron")],
            broker=broker,
            deep_debate=False,
        )
    ]
    tr = [e for e in events if e["type"] == "tool_result"][0]
    assert tr["ok"] is False
    assert "Missing portfolio_id" in tr["error"]
    tokens = "".join(e["text"] for e in events if e["type"] == "token")
    assert "please share ISIN" in tokens


import pytest

from trading_gpt.broker.mcp_adapter import ScalableMcpAdapter
from trading_gpt.broker.port import BrokerError, BrokerSuccess, McpToolSpec, is_tool_allowed


@pytest.mark.parametrize(
    ("tool_name", "expected"),
    [
        ("broker_overview", True),
        ("broker_holdings", True),
        ("broker_cash_breakdown", True),
        ("broker_quote", True),
        ("broker_security_news", True),
        ("broker_price_alerts_list", True),
        ("broker_price_alerts_add", True),
        ("broker_price_alerts_remove", True),
        ("broker_watchlist_add", True),
        ("broker_watchlist_remove", True),
        ("broker_savings_plans_list", True),
        ("list_accessible_portfolios", True),
        ("get_portfolio_overview", True),
        ("get_portfolio_cash_breakdown", True),
        ("get_portfolio_holdings", True),
        ("search_securities", True),
        ("get_security_quote", True),
        ("create_price_alert", True),
        ("delete_price_alert", True),
        ("set_price_alert", True),
        ("update_watchlist", True),
        ("set_order_limit", False),
        ("broker_trade_buy", False),
        ("broker_trade_sell", False),
        ("place_order", False),
        ("confirm_order", False),
        ("submit_trade", False),
        ("broker_savings_plans_create", False),
        ("broker_savings_plans_delete", False),
        ("transfer_funds", False),
        ("withdraw_cash", False),
        ("open_position", False),
        ("close_position", False),
        ("rebalance_portfolio", False),
        ("fx_convert", False),
        ("corporate_action_elect", False),
        ("get_account_details", False),
        ("get_bank_details", False),
        ("get_credentials_summary", False),
        ("get_withdrawal_details", False),
        ("unknown_tool", False),
    ],
)
def test_tool_safety_filter_allows_read_and_alerts_but_blocks_trades(tool_name: str, expected: bool):
    assert is_tool_allowed(tool_name) is expected


class FakeMcpBackend:
    def __init__(self, tools: list[McpToolSpec], responses: dict[str, object]) -> None:
        self._tools = tools
        self._responses = responses
        self.called: list[tuple[str, dict[str, object]]] = []

    async def list_tools(self) -> list[McpToolSpec]:
        return list(self._tools)

    async def call_tool(self, name: str, arguments: dict[str, object]) -> object:
        self.called.append((name, arguments))
        return self._responses[name]


@pytest.mark.asyncio
async def test_mcp_adapter_filters_listed_tools_and_blocks_forbidden_calls():
    backend = FakeMcpBackend(
        tools=[
            McpToolSpec(name="broker_holdings", description="Get holdings", input_schema={}),
            McpToolSpec(name="broker_price_alerts_add", description="Add price alert", input_schema={}),
            McpToolSpec(name="broker_trade_buy", description="Buy stock", input_schema={}),
        ],
        responses={
            "broker_holdings": {"items": [{"isin": "US67066G1040", "name": "Nvidia"}]},
            "broker_price_alerts_add": {"ok": True},
        },
    )

    adapter = ScalableMcpAdapter(mcp_url="https://mcp.scalable.capital/mcp", access_token="tok", backend=backend)

    allowed = await adapter.list_allowed_tools()
    assert [t.name for t in allowed] == ["broker_holdings", "broker_price_alerts_add"]

    # Blocked tool never reaches backend
    blocked_res = await adapter.call_tool("broker_trade_buy", {"isin": "US67066G1040", "amount": 100})
    assert isinstance(blocked_res, BrokerError)
    assert blocked_res.code == "forbidden_tool"
    assert backend.called == []

    # Allowed alert write passes through
    alert_res = await adapter.call_tool("broker_price_alerts_add", {"isin": "US67066G1040", "price": 120})
    assert isinstance(alert_res, BrokerSuccess)
    assert alert_res.data == {"ok": True}
    assert backend.called == [("broker_price_alerts_add", {"isin": "US67066G1040", "price": 120})]

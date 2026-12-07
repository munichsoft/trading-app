"""BrokerPort seam, fail-closed safety allowlist, and typed Result outcomes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol

_HARD_BLOCKED_TOKENS = frozenset(
    {
        "trade",
        "trades",
        "buy",
        "sell",
        "order",
        "orders",
        "confirm",
        "submit",
        "execute",
        "transfer",
        "withdraw",
        "deposit",
        "payment",
        "payments",
        "rebalance",
        "position",
        "positions",
        "convert",
        "elect",
        "corporate",
        "withdrawal",
        "withdrawals",
        "iban",
        "bank",
        "credentials",
        "secret",
        "secrets",
        "token",
        "tokens",
    }
)

_SAFE_EXACT_TOOLS = frozenset(
    {
        "whoami",
        "capabilities",
        "overnight",
        "broker_overview",
        "broker_holdings",
        "broker_cash_breakdown",
        "broker_transactions",
        "broker_transaction",
        "broker_transaction_details",
        "broker_portfolios",
        "broker_portfolio_groups",
        "broker_analytics",
        "broker_search",
        "broker_quote",
        "broker_chart",
        "broker_candlesticks",
        "broker_security_news",
        "broker_derivatives",
        "broker_order_venues",
        "order_venues",
        "list_orders",
        "get_orders",
        "broker_orders",
        "broker_orders_list",
        "broker_savings_plans",
        "broker_savings_plans_list",
        "savings_plans_list",
        "fixed_term_list",
        "broker_fixed_term_list",
    }
)

_READ_VERBS = frozenset({"get", "list", "search", "fetch", "read", "view", "show", "overview", "breakdown"})
_ALLOWED_READ_NOUNS = frozenset(
    {
        "overview",
        "holdings",
        "cash",
        "breakdown",
        "transaction",
        "transactions",
        "portfolio",
        "portfolios",
        "groups",
        "analytics",
        "search",
        "quote",
        "quotes",
        "chart",
        "candlesticks",
        "news",
        "derivatives",
        "overnight",
        "savings",
        "fixed",
        "whoami",
        "capabilities",
        "alert",
        "alerts",
        "watchlist",
        "watchlists",
        "securities",
        "security",
        "instrument",
        "instruments",
    }
)

_ALLOWED_WRITE_VERBS = frozenset({"add", "create", "remove", "delete", "list", "get", "set", "update"})
_ALLOWED_WRITE_TARGETS = frozenset({"alert", "alerts", "watchlist", "watchlists"})


def is_tool_allowed(tool_name: str) -> bool:
    """Fail-closed allowlist: allow known read-only broker tools + alert/watchlist management only."""
    normalized = tool_name.strip().lower().replace("-", "_")
    if not normalized:
        return False
    if normalized in _SAFE_EXACT_TOOLS:
        return True

    tokens = set(re.split(r"[_\W]+", normalized)) - {""}
    if tokens & _HARD_BLOCKED_TOKENS:
        return False

    # Allow explicit price-alert & watchlist management tools
    if (tokens & _ALLOWED_WRITE_TARGETS) and (tokens & _ALLOWED_WRITE_VERBS or len(tokens) <= 3):
        return True

    # Allow explicit read-only verb + safe broker/market noun combinations
    if (tokens & _READ_VERBS) and (tokens & _ALLOWED_READ_NOUNS):
        return True

    return False


@dataclass(frozen=True, slots=True)
class McpToolSpec:
    """Sanitized MCP tool metadata exposed to the agent orchestrator."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class BrokerSuccess:
    """Successful broker tool call payload."""

    data: Any


@dataclass(frozen=True, slots=True)
class BrokerError:
    """Expected domain error from BrokerPort."""

    code: Literal["unauthenticated", "forbidden_tool", "token_expired", "upstream_error"]
    message: str


BrokerResult = BrokerSuccess | BrokerError


class BrokerPort(Protocol):
    """Port interface for per-user broker access."""

    async def list_allowed_tools(self) -> list[McpToolSpec]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> BrokerResult: ...

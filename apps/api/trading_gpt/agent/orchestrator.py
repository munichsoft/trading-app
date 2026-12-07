"""Trading GPT orchestrator: Gemini function-calling router, rate limiter, and SSE stream events."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from google import genai
from google.genai import types

from trading_gpt.broker.port import BrokerError, BrokerPort, BrokerSuccess
from trading_gpt.tools.research import ResearchToolkit, WatchlistEntryInput


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class ToolCallRequest:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LlmResponse:
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    text: str = ""
    raw_content: Any = None


@dataclass(frozen=True, slots=True)
class ToolResultRecord:
    name: str
    response: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ConversationTurnItem:
    """Normalized turn item passed to LlmBackend across tool-calling rounds."""

    kind: Literal["message", "model_tool_calls", "tool_results"]
    role: Literal["user", "assistant"] = "user"
    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    tool_results: list[ToolResultRecord] = field(default_factory=list)
    raw_content: Any = None


class LlmBackend(Protocol):
    async def generate(
        self,
        history: list[ConversationTurnItem],
        tool_specs: list[dict[str, Any]],
        system_instruction: str,
    ) -> LlmResponse: ...


class CooldownRateLimiter:
    """In-memory per-session and per-IP rate limiter protecting host Gemini quota."""

    def __init__(
        self,
        chat_per_minute: int = 20,
        deep_debate_cooldown_seconds: int = 60,
    ) -> None:
        self._chat_per_minute = max(1, chat_per_minute)
        self._debate_cooldown = max(0, deep_debate_cooldown_seconds)
        self._chat_timestamps: dict[str, deque[float]] = defaultdict(deque)
        self._last_debate: dict[str, float] = {}

    def check_chat(self, keys: list[str]) -> str | None:
        now = time.monotonic()
        for key in keys:
            bucket = self._chat_timestamps[key]
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= self._chat_per_minute:
                return f"Rate limit exceeded ({self._chat_per_minute} requests/minute). Please wait a moment."
        for key in keys:
            self._chat_timestamps[key].append(now)
        return None

    def check_deep_debate(self, keys: list[str]) -> str | None:
        if self._debate_cooldown <= 0:
            return None
        now = time.monotonic()
        for key in keys:
            last = self._last_debate.get(key)
            if last is not None and (now - last) < self._debate_cooldown:
                remaining = int(self._debate_cooldown - (now - last)) + 1
                return f"Deep Debate cooldown active. Please wait {remaining}s before starting another 12-agent debate."
        for key in keys:
            self._last_debate[key] = now
        return None


class GeminiLlmBackend:
    """Google Gemini API adapter using official `google-genai` function calling."""

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        self._api_key = api_key
        self._model = model
        self._client = genai.Client(api_key=api_key) if api_key else None

    async def generate(
        self,
        history: list[ConversationTurnItem],
        tool_specs: list[dict[str, Any]],
        system_instruction: str,
    ) -> LlmResponse:
        if self._client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured on the server.")

        contents: list[types.Content] = []
        for item in history:
            if item.kind == "message":
                role = "model" if item.role == "assistant" else "user"
                contents.append(
                    types.Content(role=role, parts=[types.Part.from_text(text=item.text)])
                )
            elif item.kind == "model_tool_calls":
                if item.raw_content is not None:
                    contents.append(item.raw_content)
                else:
                    parts = [
                        types.Part.from_function_call(name=tc.name, args=tc.arguments)
                        for tc in item.tool_calls
                    ]
                    contents.append(types.Content(role="model", parts=parts))
            elif item.kind == "tool_results":
                parts = [
                    types.Part.from_function_response(name=tr.name, response=tr.response)
                    for tr in item.tool_results
                ]
                contents.append(types.Content(role="user", parts=parts))

        declarations = [
            types.FunctionDeclaration(
                name=spec["name"],
                description=spec.get("description", ""),
                parameters_json_schema=spec.get("parameters", {"type": "object", "properties": {}}),
            )
            for spec in tool_specs
        ]
        tools = [types.Tool(function_declarations=declarations)] if declarations else None

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=tools,
            temperature=0.2,
        )

        response = await asyncio.to_thread(
            self._client.models.generate_content,
            model=self._model,
            contents=contents,
            config=config,
        )

        calls: list[ToolCallRequest] = []
        text_parts: list[str] = []
        raw_content = None
        if response.candidates:
            raw_content = response.candidates[0].content
            if raw_content and raw_content.parts:
                for part in raw_content.parts:
                    if part.function_call and part.function_call.name:
                        calls.append(
                            ToolCallRequest(
                                name=str(part.function_call.name),
                                arguments=dict(part.function_call.args or {}),
                            )
                        )
                    elif part.text:
                        text_parts.append(part.text)

        if not text_parts and getattr(response, "text", None):
            text_parts.append(str(response.text))

        return LlmResponse(
            tool_calls=calls,
            text="\n".join(text_parts).strip(),
            raw_content=raw_content,
        )


def _base_research_tool_specs(include_deep_debate: bool) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = [
        {
            "name": "get_quick_metrics",
            "description": "Fetch live stock quote, Forward/Trailing P/E, PEG, Wall St target, 14-day RSI, 50-day SMA, 200-day SMA, 52w high/low, trend state, and next earnings date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "Stock ticker symbol (e.g. AVGO, NVDA, GOOGL, SAP.DE)"},
                },
                "required": ["ticker"],
            },
        },
        {
            "name": "compare_stocks",
            "description": "Compare 2 to 6 stocks side-by-side on price, P/E, PEG, analyst target, RSI-14, SMA-50, SMA-200, and trend.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tickers": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of ticker symbols to compare",
                    },
                },
                "required": ["tickers"],
            },
        },
        {
            "name": "get_sec_filings",
            "description": "Fetch recent SEC EDGAR 10-K, 10-Q, and 8-K filings with CIK, text excerpts, and direct EDGAR URLs for a US ticker.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "US stock ticker symbol (e.g. NVDA, META, AAPL)"},
                },
                "required": ["ticker"],
            },
        },
        {
            "name": "evaluate_watchlist",
            "description": "Evaluate watchlist buy entry zones against live USD and EUR market prices and classify entry distances.",
            "parameters": {
                "type": "object",
                "properties": {
                    "entries": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "ticker": {"type": "string"},
                                "entry_low_usd": {"type": "number"},
                                "entry_high_usd": {"type": "number"},
                                "stop_loss_usd": {"type": "number"},
                                "take_profit_usd": {"type": "number"},
                                "notes": {"type": "string"},
                            },
                            "required": ["ticker", "entry_low_usd", "entry_high_usd"],
                        },
                    }
                },
                "required": ["entries"],
            },
        },
    ]
    if include_deep_debate:
        specs.append(
            {
                "name": "run_deep_debate",
                "description": "Run the full 12-agent TradingAgents LangGraph Bull vs. Bear + Risk committee consensus report on a ticker.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string", "description": "Stock ticker symbol"},
                        "rounds": {"type": "integer", "description": "Debate rounds (1 or 2)", "default": 1},
                    },
                    "required": ["ticker"],
                },
            }
        )
    return specs


def _build_system_instruction(
    broker_connected: bool,
    deep_debate: bool,
    preferred_currency: Literal["USD", "EUR"] = "USD",
    eur_usd_rate: float | None = None,
) -> str:
    broker_note = (
        "The user HAS connected their Scalable Capital account via MCP. "
        "Use `sc_*` tools for personal portfolio holdings, cash, transactions, live EUR quotes, news, watchlists, and price alerts. "
        "When calling `sc_*` tools that inspect holdings, search securities, or create price alerts, call `sc_list_accessible_portfolios` first to get `portfolio_id` and inspect `sc_get_portfolio_holdings` to resolve holding ISINs before retrying searches or creating alerts. "
        "For +5% take-profit targets on holdings, compute `fifo_price * 1.05` (or equivalent purchase price) and present exact EUR/USD figures clearly."
        if broker_connected
        else "The user has NOT connected a Scalable Capital account yet. "
        "Answer public market, valuation, technicals, SEC filings, watchlist, and research questions using available research tools, "
        "and politely note when personal portfolio access requires clicking 'Connect Scalable Capital'."
    )
    debate_note = (
        "Deep Debate mode is ENABLED (`run_deep_debate` is available for thorough Bull vs. Bear audits)."
        if deep_debate
        else "Deep Debate mode is OFF. Do not attempt to invoke multi-agent debate; use `get_quick_metrics` and `compare_stocks` instead."
    )
    fx_hint = f" (use live FX rate 1 EUR = {eur_usd_rate:.4f} USD)" if eur_usd_rate else ""
    currency_note = (
        f"Preferred display currency: {preferred_currency}. "
        f"Present prices, targets, and valuations in {preferred_currency} first{fx_hint} alongside native quote currency where helpful."
    )
    return (
        "You are Trading GPT, an institutional-grade investment research and Scalable Capital portfolio assistant.\n"
        "SAFETY POLICY (STRICT):\n"
        "- NEVER execute or suggest automated buy/sell order submission, trades, or money transfers.\n"
        "- Price alert and watchlist management via `sc_*` tools are permitted when requested by the user.\n"
        "- The web UI automatically renders rich visual tables and cards for tool outputs (`get_quick_metrics`, `compare_stocks`, `get_sec_filings`, `evaluate_watchlist`, `sc_*`). Focus your text reply on concise **Key Takeaways**, valuation edge, technical momentum, risks, and exact currencies (EUR/USD) without duplicating a giant raw table unless asked.\n\n"
        f"{currency_note}\n{broker_note}\n{debate_note}"
    )


def unwrap_mcp_payload(raw: Any) -> Any:
    """Unwrap nested Scalable MCP `data`/`result` envelopes cleanly."""
    cur = raw
    for _ in range(3):
        if not isinstance(cur, dict):
            break
        if "data" in cur and isinstance(cur["data"], (dict, list)):
            cur = cur["data"]
            continue
        if "result" in cur and isinstance(cur["result"], (dict, list)):
            cur = cur["result"]
            continue
        break
    return cur


def _to_float(val: Any) -> float | None:
    """Parse scalar numbers or `{amount|value}` Money objects to float."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        cleaned = val.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None
    if isinstance(val, dict):
        for inner in ("amount", "value", "mid", "price"):
            if inner in val:
                parsed = _to_float(val[inner])
                if parsed is not None:
                    return parsed
    return None


def _pick_float(obj: Any, *keys: str) -> float | None:
    """Return the first parseable numeric value matching any candidate key."""
    if not isinstance(obj, dict):
        return None
    for key in keys:
        if key in obj:
            parsed = _to_float(obj[key])
            if parsed is not None:
                return parsed
    return None


def pick_str(obj: Any, *keys: str) -> str:
    """Return the first non-empty string matching any candidate key."""
    if not isinstance(obj, dict):
        return ""
    for key in keys:
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def extract_list_items(raw: Any, *candidate_keys: str) -> list[Any]:
    """Unwrap Scalable MCP payload and return the first list matching any candidate key."""
    cur = unwrap_mcp_payload(raw)
    if isinstance(cur, list):
        return list(cur)
    if isinstance(cur, dict):
        for key in candidate_keys:
            candidate = cur.get(key)
            if isinstance(candidate, list):
                return list(candidate)
    return []


_QUOTE_PRICE_KEYS = (
    "quote_mid_price",
    "quoteMidPrice",
    "midPrice",
    "mid_price",
    "mid",
    "currentPrice",
    "current_price",
    "lastPrice",
    "last_price",
    "latestPrice",
    "latest_price",
    "price",
    "quote",
    "bidPrice",
    "bid_price",
)


def _dict_at(obj: Any, *path: str) -> dict[str, Any]:
    """Safely traverse nested dicts by path; return empty dict if absent."""
    cur = obj
    for key in path:
        if not isinstance(cur, dict):
            return {}
        cur = cur.get(key)
    return cur if isinstance(cur, dict) else {}


def _nonempty_dicts(*candidates: Any) -> list[dict[str, Any]]:
    """Return all non-empty dicts preserving order so earlier empty-field stubs don't mask deeper values."""
    return [cand for cand in candidates if isinstance(cand, dict) and cand]


def _pick_float_from(sources: list[dict[str, Any]], *keys: str) -> float | None:
    """Return the first parseable numeric value matching any candidate key across sources."""
    for src in sources:
        parsed = _pick_float(src, *keys)
        if parsed is not None:
            return parsed
    return None


def _pick_positive_or_first(sources: list[dict[str, Any]], *keys: str) -> float | None:
    """Return first positive value across sources, falling back to first zero if present."""
    first_zero: float | None = None
    for src in sources:
        for key in keys:
            if key in src:
                parsed = _to_float(src[key])
                if parsed is None:
                    continue
                if parsed > 0:
                    return parsed
                if first_zero is None:
                    first_zero = parsed
    return first_zero


def extract_quote_price(raw: Any) -> float | None:
    """Extract numeric quote mid/last/current price from a Scalable MCP quote payload."""
    unwrapped = unwrap_mcp_payload(raw)
    if not isinstance(unwrapped, dict):
        return _to_float(unwrapped)
    sources = _nonempty_dicts(
        unwrapped,
        _dict_at(unwrapped, "quoteTick"),
        _dict_at(unwrapped, "quote_tick"),
        _dict_at(unwrapped, "quote"),
        _dict_at(unwrapped, "latestQuote"),
    )
    return _pick_float_from(sources, *_QUOTE_PRICE_KEYS)


def _finalize_holding_metrics(
    *,
    name: str,
    isin: str,
    qty: float,
    fifo: float,
    quote: float,
    val_opt: float | None,
    reported_pnl: float = 0.0,
    reported_pct: float = 0.0,
) -> dict[str, Any]:
    """Build normalized holding dict with consistent valuation, P&L, and +5% take-profit target."""
    has_market_val = val_opt is not None or (quote > 0 and qty > 0)
    val = val_opt if val_opt is not None else (round(quote * qty, 2) if quote > 0 and qty > 0 else 0.0)
    resolved_quote = round(val / qty, 4) if quote == 0.0 and qty > 0 and val > 0 else quote

    if has_market_val and fifo > 0 and qty > 0:
        unrealized_pnl = round(val - (fifo * qty), 2)
    else:
        unrealized_pnl = round(reported_pnl, 2)

    if fifo > 0 and resolved_quote > 0:
        return_pct = round(((resolved_quote - fifo) / fifo) * 100, 2)
    elif has_market_val and fifo > 0 and qty > 0:
        return_pct = round(((val - (fifo * qty)) / (fifo * qty)) * 100, 2)
    else:
        return_pct = round(reported_pct, 2)

    return {
        "name": name,
        "isin": isin,
        "quantity": qty,
        "fifo_price": fifo,
        "current_quote": resolved_quote,
        "valuation": val,
        "unrealized_pnl": unrealized_pnl,
        "return_pct": return_pct,
        "target_5pct_price": round(fifo * 1.05, 2),
        "reached_5pct": fifo > 0 and return_pct >= 5.0,
    }


def apply_quote_to_holding(holding: dict[str, Any], quote: float) -> dict[str, Any]:
    """Return holding updated with live quote and recalculated valuation / P&L / +5% status."""
    if quote <= 0:
        return holding
    existing_val = float(holding.get("valuation") or 0.0)
    return _finalize_holding_metrics(
        name=str(holding.get("name") or "Unknown"),
        isin=str(holding.get("isin") or ""),
        qty=float(holding.get("quantity") or 0.0),
        fifo=float(holding.get("fifo_price") or 0.0),
        quote=quote,
        val_opt=existing_val if existing_val > 0 else None,
        reported_pnl=float(holding.get("unrealized_pnl") or 0.0),
        reported_pct=float(holding.get("return_pct") or 0.0),
    )


def _extract_holdings_list(raw: Any) -> list[dict[str, Any]]:
    """Extract a list of holding dicts from Scalable MCP payloads across known schemas."""
    items = extract_list_items(raw, "items", "holdings", "positions", "securities", "assets", "entries")
    return [item for item in items if isinstance(item, dict)]


def build_portfolio_summary(
    overview_raw: dict[str, Any],
    cash_raw: dict[str, Any],
    holdings_raw: dict[str, Any],
) -> dict[str, Any]:
    """Normalize Scalable portfolio overview, cash, and holdings with +5% take-profit targets."""
    overview = unwrap_mcp_payload(overview_raw)
    cash = unwrap_mcp_payload(cash_raw)
    items = _extract_holdings_list(holdings_raw)

    overview_dict = overview if isinstance(overview, dict) else {}
    cash_dict = cash if isinstance(cash, dict) else {}
    overview_sources = _nonempty_dicts(_dict_at(overview_dict, "valuation"), overview_dict)

    total_val = (
        _pick_float_from(
            overview_sources,
            "total",
            "totalValuation",
            "total_valuation",
            "totalValue",
            "total_value",
            "valuation",
        )
        or 0.0
    )
    securities_val = (
        _pick_float_from(overview_sources, "securities", "securitiesValuation", "securities_valuation", "securitiesValue")
        or 0.0
    )
    crypto_val = (
        _pick_float_from(overview_sources, "crypto", "cryptoValuation", "crypto_valuation", "cryptoValue")
        or 0.0
    )

    cash_sources = _nonempty_dicts(
        cash_dict,
        _dict_at(cash_dict, "buyingPower"),
        _dict_at(cash_dict, "buying_power"),
        _dict_at(cash_dict, "cash"),
        _dict_at(cash_dict, "payments", "buyingPower"),
        _dict_at(cash_dict, "payments", "buying_power"),
        _dict_at(cash_dict, "withdrawalPower"),
        _dict_at(cash_dict, "derivativesBuyingPower"),
    )
    cash_balance = (
        _pick_positive_or_first(
            cash_sources,
            "cash_balance",
            "cashBalance",
            "cash",
            "availableCash",
            "available_cash",
            "cashAvailableToInvest",
            "cash_available_to_invest",
            "cashAvailableToInvestWithoutCredit",
            "totalCash",
            "balance",
            "cashAvailableForWithdrawal",
        )
        or 0.0
    )
    buying_power_opt = _pick_positive_or_first(
        cash_sources,
        "buying_power",
        "buyingPower",
        "cashAvailableToInvest",
        "cash_available_to_invest",
        "cashAvailableToInvestWithoutCredit",
        "availableToInvest",
        "available_to_invest",
    )
    buying_power = buying_power_opt if buying_power_opt is not None else cash_balance
    currency = pick_str(overview_dict, "currency") or pick_str(cash_dict, "currency") or "EUR"

    holdings: list[dict[str, Any]] = []
    for h in items:
        sec_sources = _nonempty_dicts(_dict_at(h, "security"), _dict_at(h, "instrument"))
        pos_sources = _nonempty_dicts(
            h,
            _dict_at(h, "position"),
            _dict_at(h, "inventory", "position"),
            _dict_at(h, "inventory"),
        )
        perf_sources = _nonempty_dicts(
            h,
            _dict_at(h, "portfolioIsinPerformance"),
            _dict_at(h, "performance"),
            _dict_at(h, "position"),
            _dict_at(h, "inventory", "position"),
        )
        sec_tick = _dict_at(sec_sources[0], "quoteTick") if sec_sources else {}
        quote_sources = _nonempty_dicts(
            h,
            _dict_at(h, "quoteTick"),
            _dict_at(h, "quote_tick"),
            _dict_at(h, "quote"),
            _dict_at(h, "latestQuote"),
            *sec_sources,
            sec_tick,
        )

        name = (
            pick_str(h, "name", "securityName", "security_name", "title", "symbol")
            or (pick_str(sec_sources[0], "name", "shortName", "symbol") if sec_sources else "")
            or "Unknown"
        )
        isin = pick_str(h, "isin") or (pick_str(sec_sources[0], "isin") if sec_sources else "")
        qty = (
            _pick_float_from(
                pos_sources,
                "quantity",
                "shares",
                "units",
                "filled",
                "filledQuantity",
                "filled_quantity",
                "quantity_filled",
                "quantityFilled",
                "quantity_total",
                "quantityTotal",
                "available",
                "settled",
                "settledQuantity",
                "numberOfShares",
                "number_of_shares",
            )
            or 0.0
        )
        fifo = (
            _pick_float_from(
                pos_sources,
                "fifo_price",
                "fifoPrice",
                "averageBuyPrice",
                "average_buy_price",
                "avgBuyPrice",
                "buyInPrice",
                "buy_in_price",
                "costBasisPerShare",
                "average_price",
                "averagePrice",
            )
            or 0.0
        )
        quote = _pick_float_from(quote_sources, *_QUOTE_PRICE_KEYS) or 0.0
        val_opt = _pick_float_from(
            perf_sources,
            "valuation",
            "marketValuation",
            "market_valuation",
            "marketValue",
            "market_value",
            "currentValuation",
            "current_valuation",
            "currentValue",
            "current_value",
            "totalValue",
            "total_value",
            "value",
        )
        reported_pnl = (
            _pick_float_from(perf_sources, "unrealizedPnl", "unrealized_pnl", "pnl", "profitLoss") or 0.0
        )
        reported_pct = _pick_float_from(perf_sources, "returnPct", "return_pct", "pnlPercentage") or 0.0

        holdings.append(
            _finalize_holding_metrics(
                name=name,
                isin=isin,
                qty=qty,
                fifo=fifo,
                quote=quote,
                val_opt=val_opt,
                reported_pnl=reported_pnl,
                reported_pct=reported_pct,
            )
        )

    return {
        "currency": currency,
        "total_valuation": total_val,
        "securities_valuation": securities_val,
        "crypto_valuation": crypto_val,
        "cash_balance": cash_balance,
        "buying_power": buying_power,
        "holdings": holdings,
    }


def merge_portfolio_summaries(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate valuations, cash, and non-empty holdings across accessible portfolios."""
    if not summaries:
        return build_portfolio_summary({}, {}, {})
    if len(summaries) == 1:
        return summaries[0]

    currency = "EUR"
    for s in summaries:
        if s.get("holdings") or float(s.get("total_valuation") or 0.0) > 0:
            currency = str(s.get("currency") or "EUR")
            break

    return {
        "currency": currency,
        "total_valuation": round(sum(float(s.get("total_valuation") or 0.0) for s in summaries), 2),
        "securities_valuation": round(sum(float(s.get("securities_valuation") or 0.0) for s in summaries), 2),
        "crypto_valuation": round(sum(float(s.get("crypto_valuation") or 0.0) for s in summaries), 2),
        "cash_balance": round(sum(float(s.get("cash_balance") or 0.0) for s in summaries), 2),
        "buying_power": round(sum(float(s.get("buying_power") or 0.0) for s in summaries), 2),
        "holdings": [h for s in summaries for h in s.get("holdings", [])],
    }


class ChatOrchestrator:
    """Coordinates Gemini tool calling across public research tools and user-scoped Scalable MCP."""

    def __init__(
        self,
        llm: LlmBackend,
        toolkit: ResearchToolkit,
        rate_limiter: CooldownRateLimiter | None = None,
        max_tool_rounds: int = 8,
    ) -> None:
        self._llm = llm
        self._toolkit = toolkit
        self._rate_limiter = rate_limiter or CooldownRateLimiter()
        self._max_tool_rounds = max_tool_rounds

    async def stream_turn(
        self,
        messages: list[ChatMessage],
        broker: BrokerPort,
        deep_debate: bool = False,
        session_key: str = "anonymous",
        client_ip: str = "unknown",
        preferred_currency: Literal["USD", "EUR"] = "USD",
    ) -> AsyncIterator[dict[str, Any]]:
        limit_keys = [session_key, f"ip:{client_ip}"]
        rate_err = self._rate_limiter.check_chat(limit_keys)
        if rate_err:
            yield {"type": "error", "code": "rate_limited", "message": rate_err}
            return

        yield {"type": "status", "message": "Discovering available research and broker tools..."}

        mcp_tools = []
        mcp_name_map: dict[str, str] = {}
        try:
            mcp_tools = await broker.list_allowed_tools()
        except Exception as exc:
            yield {
                "type": "status",
                "message": f"Scalable MCP tools unavailable ({exc}); continuing with public market tools.",
            }

        tool_specs = _base_research_tool_specs(include_deep_debate=deep_debate)
        for mt in mcp_tools:
            exposed_name = f"sc_{mt.name}"
            mcp_name_map[exposed_name] = mt.name
            tool_specs.append(
                {
                    "name": exposed_name,
                    "description": f"[Scalable Capital MCP] {mt.description}",
                    "parameters": mt.input_schema or {"type": "object", "properties": {}},
                }
            )

        history: list[ConversationTurnItem] = [
            ConversationTurnItem(kind="message", role=m.role, text=m.content)
            for m in messages[-12:]
        ]
        eur_usd_rate = (
            await self._toolkit.get_eur_usd_rate() if preferred_currency == "EUR" else None
        )
        system_instruction = _build_system_instruction(
            broker_connected=bool(mcp_tools),
            deep_debate=deep_debate,
            preferred_currency=preferred_currency,
            eur_usd_rate=eur_usd_rate,
        )

        final_text = ""
        turn_portfolio_ctx: dict[str, dict[str, Any]] = {"overview": {}, "cash": {}}
        try:
            for _round in range(self._max_tool_rounds):
                yield {"type": "status", "message": "Reasoning with Gemini..."}
                llm_res = await self._llm.generate(history, tool_specs, system_instruction)

                if not llm_res.tool_calls:
                    final_text = llm_res.text
                    break

                history.append(
                    ConversationTurnItem(
                        kind="model_tool_calls",
                        role="assistant",
                        tool_calls=llm_res.tool_calls,
                        raw_content=llm_res.raw_content,
                    )
                )

                ordered_calls = sorted(
                    llm_res.tool_calls,
                    key=lambda c: 1 if "holdings" in c.name.lower() else 0,
                )
                results: list[ToolResultRecord] = []
                for call in ordered_calls:
                    source = "scalable_mcp" if call.name in mcp_name_map else "research"
                    yield {"type": "tool_start", "tool": call.name, "source": source}

                    tool_out: dict[str, Any]
                    widget: dict[str, Any] | None = None

                    if call.name == "run_deep_debate":
                        async for item in self._stream_deep_debate(
                            call=call,
                            deep_debate=deep_debate,
                            limit_keys=limit_keys,
                        ):
                            if item["kind"] == "event":
                                yield item["payload"]
                            else:
                                tool_out, widget = item["result"]
                    else:
                        tool_out, widget = await self._execute_tool(
                            call=call,
                            mcp_name_map=mcp_name_map,
                            broker=broker,
                            portfolio_ctx=turn_portfolio_ctx,
                        )

                    ok = "error" not in tool_out
                    result_ev: dict[str, Any] = {"type": "tool_result", "tool": call.name, "ok": ok}
                    if not ok:
                        result_ev["error"] = str(tool_out["error"])
                    yield result_ev
                    if widget is not None:
                        yield {"type": "widget", "widget": widget}
                    results.append(ToolResultRecord(name=call.name, response=tool_out))

                history.append(ConversationTurnItem(kind="tool_results", tool_results=results))
            else:
                yield {"type": "status", "message": "Summarizing gathered results..."}
                synthesis_history = [
                    *history,
                    ConversationTurnItem(
                        kind="message",
                        role="user",
                        text="Provide a concise final summary based on the tool outputs and any errors above without calling additional tools.",
                    ),
                ]
                try:
                    synth = await self._llm.generate(synthesis_history, tool_specs, system_instruction)
                    final_text = synth.text or "Reached maximum tool execution rounds. Please narrow your request."
                except Exception:
                    final_text = "Reached maximum tool execution rounds. Please narrow your request."
        except Exception as exc:
            yield {"type": "error", "code": "llm_error", "message": str(exc)}
            return

        if final_text:
            for chunk in _chunk_text(final_text, size=120):
                yield {"type": "token", "text": chunk}

        yield {"type": "done"}

    async def _stream_deep_debate(
        self,
        call: ToolCallRequest,
        deep_debate: bool,
        limit_keys: list[str],
    ) -> AsyncIterator[dict[str, Any]]:
        if not deep_debate:
            yield {"kind": "done", "result": ({"error": "Deep Debate mode is disabled for this turn."}, None)}
            return

        debate_err = self._rate_limiter.check_deep_debate(limit_keys)
        if debate_err:
            yield {"kind": "done", "result": ({"error": debate_err, "code": "rate_limited"}, None)}
            return

        ticker = str(call.arguments.get("ticker", ""))
        rounds = min(2, max(1, int(call.arguments.get("rounds") or 1)))
        loop = asyncio.get_running_loop()
        progress_queue: asyncio.Queue[str | None] = asyncio.Queue()

        def _on_progress(stage: str) -> None:
            loop.call_soon_threadsafe(progress_queue.put_nowait, stage)

        async def _run() -> dict[str, Any]:
            try:
                res = await self._toolkit.run_deep_debate(
                    ticker,
                    max_rounds=rounds,
                    on_progress=_on_progress,
                )
                return res.to_dict()
            finally:
                loop.call_soon_threadsafe(progress_queue.put_nowait, None)

        task = asyncio.create_task(_run())
        while True:
            stage = await progress_queue.get()
            if stage is None:
                break
            yield {
                "kind": "event",
                "payload": {"type": "status", "stage": stage, "message": f"TradingAgents: {stage}"},
            }

        try:
            debate = await task
            yield {"kind": "done", "result": (debate, {"kind": "deep_debate", "debate": debate})}
        except Exception as exc:
            yield {"kind": "done", "result": ({"error": str(exc)}, None)}

    async def _execute_tool(
        self,
        call: ToolCallRequest,
        mcp_name_map: dict[str, str],
        broker: BrokerPort,
        portfolio_ctx: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        args = call.arguments
        try:
            if call.name == "get_quick_metrics":
                metrics = await self._toolkit.get_quick_metrics(str(args.get("ticker", "")))
                payload = metrics.to_dict()
                return payload, {"kind": "stock_metrics", "metrics": payload}

            if call.name == "compare_stocks":
                tickers = [str(t) for t in args.get("tickers", [])]
                items = [m.to_dict() for m in await self._toolkit.compare_stocks(tickers)]
                return {"items": items}, {"kind": "comparison_table", "items": items}

            if call.name == "get_sec_filings":
                sec = (await self._toolkit.get_sec_filings(str(args.get("ticker", "")))).to_dict()
                return sec, {"kind": "sec_filings", "data": sec}

            if call.name == "evaluate_watchlist":
                raw_entries = args.get("entries", [])
                parsed = [
                    WatchlistEntryInput(
                        ticker=str(e["ticker"]),
                        entry_low_usd=float(e["entry_low_usd"]),
                        entry_high_usd=float(e["entry_high_usd"]),
                        stop_loss_usd=float(e["stop_loss_usd"]) if e.get("stop_loss_usd") is not None else None,
                        take_profit_usd=float(e["take_profit_usd"]) if e.get("take_profit_usd") is not None else None,
                        notes=str(e.get("notes") or ""),
                    )
                    for e in raw_entries
                ]
                evaluated = [r.to_dict() for r in await self._toolkit.evaluate_watchlist(parsed)]
                return {"items": evaluated}, {"kind": "watchlist_table", "items": evaluated}

            if call.name in mcp_name_map:
                real_name = mcp_name_map[call.name]
                res = await broker.call_tool(real_name, args)
                if isinstance(res, BrokerSuccess):
                    data = res.data if isinstance(res.data, dict) else {"result": res.data}
                    lower_name = real_name.lower()
                    if portfolio_ctx is not None:
                        if "overview" in lower_name:
                            portfolio_ctx["overview"] = data
                        elif "cash" in lower_name:
                            portfolio_ctx["cash"] = data
                    if "holdings" in lower_name and _extract_holdings_list(data):
                        overview_data = portfolio_ctx.get("overview", {}) if portfolio_ctx else {}
                        cash_data = portfolio_ctx.get("cash", {}) if portfolio_ctx else {}
                        summary = build_portfolio_summary(overview_data, cash_data, data)
                        return data, {"kind": "portfolio_summary", "summary": summary}
                    return data, {"kind": "broker_data", "tool": real_name, "data": data}
                if isinstance(res, BrokerError):
                    return {"error": res.message, "code": res.code}, None

            return {"error": f"Unknown or disallowed tool '{call.name}'"}, None
        except Exception as exc:
            return {"error": str(exc)}, None


def _chunk_text(text: str, size: int = 120) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [text]

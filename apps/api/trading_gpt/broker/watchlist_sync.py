"""Scalable Capital MCP portfolio aggregation, quote enrichment, and watchlist sync helpers."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from trading_gpt.agent.orchestrator import (
    apply_quote_to_holding,
    build_portfolio_summary,
    extract_list_items,
    extract_quote_price,
    merge_portfolio_summaries,
    pick_str,
)
from trading_gpt.auth.session_store import SessionStore, WatchlistItemRecord
from trading_gpt.broker.mcp_adapter import NullBrokerPort
from trading_gpt.broker.port import BrokerError, BrokerPort, BrokerSuccess, McpToolSpec
from trading_gpt.tools.research import ResearchToolkit


def schema_matching_key(tool_spec: McpToolSpec | None, *candidates: str) -> str | None:
    """Return the first candidate parameter name declared in an MCP tool input schema."""
    schema = tool_spec.input_schema if tool_spec and isinstance(tool_spec.input_schema, dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    for key in candidates:
        if key in props:
            return key
    return None


def extract_portfolio_ids(raw: Any) -> list[str]:
    """Extract accessible portfolio IDs from Scalable MCP list_accessible_portfolios payloads."""
    items = extract_list_items(raw, "portfolios", "items", "accounts", "results", "data")
    ids: list[str] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            ids.append(item.strip())
        else:
            pid = pick_str(item, "id", "portfolio_id", "portfolioId", "accountId", "account_id")
            if pid:
                ids.append(pid)
    return ids


def candidate_portfolio_args(tool_spec: McpToolSpec | None, portfolio_id: str | None) -> list[dict[str, Any]]:
    """Return ordered candidate query argument dicts matching the tool schema parameter name."""
    if not portfolio_id:
        return [{}]
    matched = schema_matching_key(tool_spec, "portfolio_id", "portfolioId", "id", "account_id", "accountId")
    if matched:
        return [{matched: portfolio_id}, {}]
    return [{"portfolio_id": portfolio_id}, {"portfolioId": portfolio_id}, {}]


def candidate_quote_args(
    tool_spec: McpToolSpec | None,
    isin: str,
    portfolio_id: str | None,
) -> list[dict[str, Any]]:
    """Return ordered quote argument candidates pairing ISIN with schema-declared portfolio key."""
    isin_key = schema_matching_key(tool_spec, "isin", "security_id", "securityId", "id") or "isin"
    base_args: dict[str, Any] = {isin_key: isin}
    portfolio_key = schema_matching_key(tool_spec, "portfolio_id", "portfolioId", "account_id", "accountId")
    if portfolio_id and portfolio_key:
        return [{**base_args, portfolio_key: portfolio_id}, base_args]
    return [base_args]


async def fetch_aggregated_portfolio(
    broker: BrokerPort,
) -> tuple[dict[str, Any], list[BrokerError], int]:
    """Fetch and merge overview, cash, holdings, and missing live quotes across portfolios."""
    tools = await broker.list_allowed_tools()
    tool_map = {t.name: t for t in tools}
    errors: list[BrokerError] = []
    success_count = 0

    async def _call_first(candidates: list[str], portfolio_id: str | None = None) -> dict[str, Any]:
        nonlocal success_count
        for cand in candidates:
            if cand not in tool_map:
                continue
            for args in candidate_portfolio_args(tool_map[cand], portfolio_id):
                res = await broker.call_tool(cand, args)
                if isinstance(res, BrokerSuccess):
                    success_count += 1
                    if isinstance(res.data, dict):
                        return res.data
                    return {"result": res.data}
                if isinstance(res, BrokerError):
                    errors.append(res)
                    if res.code == "token_expired":
                        return {}
        return {}

    portfolios_raw = await _call_first(
        ["list_accessible_portfolios", "broker_portfolios", "get_portfolios", "portfolios"]
    )
    portfolio_ids = extract_portfolio_ids(portfolios_raw)
    targets: list[str | None] = list(portfolio_ids) if portfolio_ids else [None]

    async def _fetch_portfolio(pid: str | None) -> dict[str, Any]:
        overview_raw, cash_raw, holdings_raw = await asyncio.gather(
            _call_first(["get_portfolio_overview", "broker_overview", "overview"], pid),
            _call_first(["get_portfolio_cash_breakdown", "broker_cash_breakdown", "cash_breakdown"], pid),
            _call_first(["get_portfolio_holdings", "broker_holdings", "holdings"], pid),
        )
        return build_portfolio_summary(overview_raw, cash_raw, holdings_raw)

    summaries = await asyncio.gather(*[_fetch_portfolio(pid) for pid in targets])
    merged = merge_portfolio_summaries(list(summaries))

    quote_tool = next((c for c in ("get_security_quote", "broker_quote", "get_quote") if c in tool_map), None)
    missing_isins = list(
        {
            str(holding["isin"])
            for holding in merged.get("holdings", [])
            if holding.get("isin") and float(holding.get("current_quote") or 0.0) <= 0.0
        }
    )
    if quote_tool and missing_isins:
        quote_spec = tool_map[quote_tool]
        active_portfolio_id = next(
            (
                pid
                for pid, summary in zip(targets, summaries, strict=True)
                if pid and (summary.get("holdings") or float(summary.get("total_valuation") or 0.0) > 0)
            ),
            portfolio_ids[0] if portfolio_ids else None,
        )

        async def _fetch_quote(isin_value: str) -> tuple[str, float | None]:
            for candidate_args in candidate_quote_args(quote_spec, isin_value, active_portfolio_id):
                quote_res = await broker.call_tool(quote_tool, candidate_args)
                if isinstance(quote_res, BrokerSuccess):
                    price = extract_quote_price(quote_res.data)
                    if price is not None and price > 0:
                        return isin_value, price
            return isin_value, None

        quote_pairs = await asyncio.gather(*[_fetch_quote(isin_val) for isin_val in missing_isins])
        quote_map = {k: v for k, v in quote_pairs if v is not None and v > 0}
        if quote_map:
            merged["holdings"] = [
                apply_quote_to_holding(holding, quote_map[str(holding.get("isin") or "")])
                if float(holding.get("current_quote") or 0.0) <= 0.0 and str(holding.get("isin") or "") in quote_map
                else holding
                for holding in merged["holdings"]
            ]

    return merged, errors, success_count


async def _discover_primary_portfolio_id(
    broker: BrokerPort,
    tool_map: dict[str, McpToolSpec],
) -> str | None:
    for cand in ("list_accessible_portfolios", "broker_portfolios", "get_portfolios", "portfolios"):
        if cand not in tool_map:
            continue
        res = await broker.call_tool(cand, {})
        if isinstance(res, BrokerSuccess):
            pids = extract_portfolio_ids(res.data)
            if pids:
                return pids[0]
    return None


def _pick_matching_isin(candidates: list[Any], clean_ticker: str, clean_name: str) -> str:
    for item in candidates:
        if not isinstance(item, dict):
            continue
        isin_val = pick_str(item, "isin").upper()
        if not isin_val:
            continue
        sym = pick_str(item, "symbol", "ticker").upper()
        item_name = pick_str(item, "name", "securityName").lower()
        if sym and sym == clean_ticker:
            return isin_val
        if clean_name and clean_name.lower() in item_name:
            return isin_val
    return ""


async def resolve_isin_via_broker(
    broker: BrokerPort,
    tool_map: dict[str, McpToolSpec],
    portfolio_id: str | None,
    ticker: str,
    name: str,
    existing_isin: str = "",
) -> str:
    """Resolve ISIN via Scalable MCP security search requiring explicit ticker or name match."""
    if existing_isin.strip():
        return existing_isin.strip().upper()
    search_tool = next((c for c in ("search_securities", "broker_search") if c in tool_map), None)
    if not search_tool:
        return ""
    spec = tool_map[search_tool]
    query_key = schema_matching_key(spec, "query", "search_term", "searchTerm", "term", "q") or "query"
    pid_key = schema_matching_key(spec, "portfolio_id", "portfolioId")
    clean_ticker = ticker.upper().strip()
    clean_name = name.strip()

    for query_text in dict.fromkeys(x for x in (clean_ticker, clean_name) if x):
        base: dict[str, Any] = {query_key: query_text}
        arg_list = [{**base, pid_key: portfolio_id}, base] if (portfolio_id and pid_key) else [base]
        for args in arg_list:
            res = await broker.call_tool(search_tool, args)
            if not isinstance(res, BrokerSuccess):
                continue
            candidates = extract_list_items(res.data, "items", "securities", "results", "data")
            matched = _pick_matching_isin(candidates, clean_ticker, clean_name)
            if matched:
                return matched
    return ""


def _build_watchlist_mutation_args(
    tool_spec: McpToolSpec,
    portfolio_id: str | None,
    ticker: str,
    isin: str,
) -> dict[str, Any] | None:
    id_key = schema_matching_key(tool_spec, "isin", "security_id", "securityId", "symbol", "ticker", "id") or "isin"
    if id_key in {"symbol", "ticker"}:
        val = ticker.strip().upper()
    else:
        val = isin.strip().upper()
    if not val:
        return None
    args: dict[str, Any] = {id_key: val}
    pid_key = schema_matching_key(tool_spec, "portfolio_id", "portfolioId")
    if portfolio_id and pid_key:
        args[pid_key] = portfolio_id
    return args


async def _sync_watchlist_mutation(
    broker: BrokerPort,
    verbs: tuple[str, ...],
    ticker: str,
    name: str,
    isin: str,
) -> tuple[bool, str]:
    if isinstance(broker, NullBrokerPort):
        return False, isin
    try:
        tools = await broker.list_allowed_tools()
    except Exception:
        return False, isin

    tool_map = {t.name: t for t in tools}
    mut_tool = next(
        (
            name_key
            for name_key in tool_map
            if "watchlist" in name_key.lower()
            and any(verb in name_key.lower() for verb in verbs)
        ),
        None,
    )
    if not mut_tool:
        return False, isin

    portfolio_id = await _discover_primary_portfolio_id(broker, tool_map)
    resolved_isin = await resolve_isin_via_broker(
        broker=broker,
        tool_map=tool_map,
        portfolio_id=portfolio_id,
        ticker=ticker,
        name=name,
        existing_isin=isin,
    )
    args = _build_watchlist_mutation_args(tool_map[mut_tool], portfolio_id, ticker, resolved_isin)
    if args is None:
        return False, resolved_isin
    res = await broker.call_tool(mut_tool, args)
    return isinstance(res, BrokerSuccess), resolved_isin


async def sync_watchlist_add(
    broker: BrokerPort,
    ticker: str,
    name: str = "",
    isin: str = "",
) -> tuple[bool, str]:
    """Attempt to mirror a watchlist addition into connected Scalable Capital MCP."""
    return await _sync_watchlist_mutation(
        broker=broker,
        verbs=("add", "create", "set", "update"),
        ticker=ticker,
        name=name,
        isin=isin,
    )


async def sync_watchlist_remove(
    broker: BrokerPort,
    ticker: str,
    isin: str = "",
) -> bool:
    """Attempt to mirror a watchlist removal into connected Scalable Capital MCP."""
    synced, _isin = await _sync_watchlist_mutation(
        broker=broker,
        verbs=("remove", "delete"),
        ticker=ticker,
        name="",
        isin=isin,
    )
    return synced


_CLEARSTREAM_SUFFIX_RE = re.compile(
    r"\s+(?:DL|EO|SF|YN|LS)-,[0-9.,]+|\s+(?:O\.N\.|NA|INH\.?|REG\.?\s*SHS)\b",
    re.IGNORECASE,
)


def _clean_holding_search_name(name: str) -> str:
    cleaned = _CLEARSTREAM_SUFFIX_RE.sub("", name)
    return re.sub(r"\s+", " ", cleaned).strip(" ,.-")


async def import_scalable_holdings_to_watchlist(
    broker: BrokerPort,
    toolkit: ResearchToolkit,
    store: SessionStore,
    owner_id: str,
) -> tuple[list[WatchlistItemRecord], list[BrokerError], int]:
    """Import active Scalable Capital holdings into the visitor's persistent watchlist."""
    merged, errors, success_count = await fetch_aggregated_portfolio(broker)
    if errors and (any(err.code == "token_expired" for err in errors) or success_count == 0):
        return [], errors, success_count

    holdings = list(merged.get("holdings", []))
    existing_items = store.list_watchlist(owner_id, seed_if_new=True)
    existing_tickers = {r.ticker.upper() for r in existing_items}
    existing_by_isin = {r.isin.upper(): r for r in existing_items if r.isin}

    async def _resolve_holding_symbol(holding: dict[str, Any]) -> tuple[str, str, str, str] | None:
        name = str(holding.get("name") or "").strip()
        isin = str(holding.get("isin") or "").strip().upper()
        broker_sym = str(holding.get("symbol") or holding.get("ticker") or "").strip().upper()
        if broker_sym:
            return broker_sym, name or broker_sym, "", isin
        if not isin and not name:
            return None
        matches = await toolkit.search_stocks(isin, limit=5) if isin else []
        if not matches and name:
            cleaned_name = _clean_holding_search_name(name)
            matches = await toolkit.search_stocks(cleaned_name or name, limit=5)
        if not matches:
            return None
        top = matches[0]
        return top["symbol"], name or top["name"], top["exchange"], isin

    resolved_list = await asyncio.gather(*(_resolve_holding_symbol(h) for h in holdings))
    imported: list[WatchlistItemRecord] = []
    for entry in resolved_list:
        if entry is None:
            continue
        sym, display_name, exchange, isin = entry
        prev_by_isin = existing_by_isin.get(isin.upper()) if isin else None
        if (
            prev_by_isin is not None
            and prev_by_isin.ticker.upper().endswith(".SW")
            and not sym.upper().endswith(".SW")
        ):
            store.remove_watchlist_item(owner_id, prev_by_isin.ticker)
            existing_tickers.discard(prev_by_isin.ticker.upper())
        if sym.upper() in existing_tickers:
            continue
        existing_tickers.add(sym.upper())
        record = store.add_watchlist_item(
            owner_id=owner_id,
            ticker=sym,
            name=display_name,
            exchange=exchange,
            isin=isin,
        )
        imported.append(record)
        if isin:
            existing_by_isin[isin.upper()] = record
    return imported, errors, success_count

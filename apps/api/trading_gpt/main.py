"""FastAPI application entrypoint for multi-user Trading GPT."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from trading_gpt.agent.orchestrator import (
    ChatMessage,
    ChatOrchestrator,
    CooldownRateLimiter,
    GeminiLlmBackend,
    LlmBackend,
    apply_quote_to_holding,
    build_portfolio_summary,
    extract_list_items,
    extract_quote_price,
    merge_portfolio_summaries,
    pick_str,
)
from trading_gpt.auth.scalable_oauth import (
    OAuthError,
    OAuthTokens,
    ScalableOAuthClient,
    generate_pkce_verifier,
)
from trading_gpt.auth.session_store import PendingAuthState, SessionStore
from trading_gpt.broker.mcp_adapter import (
    McpBackend,
    McpToolSpec,
    NullBrokerPort,
    ScalableMcpAdapter,
)
from trading_gpt.broker.port import BrokerError, BrokerPort, BrokerSuccess
from trading_gpt.config import REPO_ROOT, Settings, get_settings
from trading_gpt.tools.research import ResearchToolkit

SESSION_COOKIE_NAME = "tg_session"


class ChatMessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16000)


class ChatRequest(BaseModel):
    messages: list[ChatMessageIn] = Field(min_length=1, max_length=30)
    deep_debate: bool = False


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return request.client.host if request.client else "unknown"


def _extract_portfolio_ids(raw: Any) -> list[str]:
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


def _schema_matching_key(tool_spec: McpToolSpec | None, *candidates: str) -> str | None:
    """Return the first candidate parameter name declared in an MCP tool input schema."""
    schema = tool_spec.input_schema if tool_spec and isinstance(tool_spec.input_schema, dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    for key in candidates:
        if key in props:
            return key
    return None


def _candidate_portfolio_args(tool_spec: McpToolSpec | None, portfolio_id: str | None) -> list[dict[str, Any]]:
    """Return ordered candidate query argument dicts matching the tool schema parameter name."""
    if not portfolio_id:
        return [{}]
    matched = _schema_matching_key(tool_spec, "portfolio_id", "portfolioId", "id", "account_id", "accountId")
    if matched:
        return [{matched: portfolio_id}, {}]
    return [{"portfolio_id": portfolio_id}, {"portfolioId": portfolio_id}, {}]


def _candidate_quote_args(
    tool_spec: McpToolSpec | None,
    isin: str,
    portfolio_id: str | None,
) -> list[dict[str, Any]]:
    """Return ordered quote argument candidates pairing ISIN with schema-declared portfolio key."""
    isin_key = _schema_matching_key(tool_spec, "isin", "security_id", "securityId", "id") or "isin"
    base_args: dict[str, Any] = {isin_key: isin}
    portfolio_key = _schema_matching_key(tool_spec, "portfolio_id", "portfolioId", "account_id", "accountId")
    if portfolio_id and portfolio_key:
        return [{**base_args, portfolio_key: portfolio_id}, base_args]
    return [base_args]


def create_app(
    settings: Settings | None = None,
    session_store: SessionStore | None = None,
    oauth_client: ScalableOAuthClient | None = None,
    toolkit: ResearchToolkit | None = None,
    llm_backend: LlmBackend | None = None,
    rate_limiter: CooldownRateLimiter | None = None,
    mcp_backend_factory: Callable[[str], McpBackend] | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    db_path = Path(REPO_ROOT / "apps" / "api" / ".sessions.db")
    store = session_store or SessionStore(secret_key=cfg.session_secret, db_path=db_path)
    oauth = oauth_client or ScalableOAuthClient(mcp_url=cfg.scalable_mcp_url)
    research = toolkit or ResearchToolkit(
        gemini_api_key=cfg.effective_gemini_key,
        gemini_model=cfg.gemini_model,
    )
    llm = llm_backend or GeminiLlmBackend(
        api_key=cfg.effective_gemini_key,
        model=cfg.gemini_model,
    )
    limiter = rate_limiter or CooldownRateLimiter(
        chat_per_minute=cfg.chat_max_requests_per_minute,
        deep_debate_cooldown_seconds=cfg.deep_debate_cooldown_seconds,
    )
    orchestrator = ChatOrchestrator(llm=llm, toolkit=research, rate_limiter=limiter)
    cookie_secure = cfg.public_app_url.startswith("https://")

    app = FastAPI(title="Trading GPT API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.public_app_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    async def _resolve_valid_tokens(cookie_val: str | None) -> OAuthTokens | None:
        if not cookie_val:
            return None
        tokens = store.get_tokens(cookie_val)
        if tokens is None:
            return None
        if not tokens.is_expired():
            return tokens
        if not tokens.refresh_token:
            store.delete_session(cookie_val)
            return None
        try:
            refreshed = await oauth.refresh_tokens(
                tokens.refresh_token,
                redirect_uri=cfg.scalable_redirect_uri,
                client_id=tokens.client_id,
            )
            store.update_tokens(cookie_val, refreshed)
            return refreshed
        except OAuthError:
            store.delete_session(cookie_val)
            return None

    async def _resolve_request_broker(request: Request) -> tuple[str | None, BrokerPort]:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
        tokens = await _resolve_valid_tokens(cookie_val)
        if tokens is None:
            return cookie_val, NullBrokerPort()

        async def _refresh_cb() -> str | None:
            latest = await _resolve_valid_tokens(cookie_val)
            return latest.access_token if latest else None

        backend = mcp_backend_factory(tokens.access_token) if mcp_backend_factory else None
        return cookie_val, ScalableMcpAdapter(
            mcp_url=cfg.scalable_mcp_url,
            access_token=tokens.access_token,
            backend=backend,
            token_refresher=_refresh_cb,
        )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "ok": True,
            "gemini_configured": bool(cfg.effective_gemini_key),
            "gemini_model": cfg.gemini_model,
            "scalable_mcp_url": cfg.scalable_mcp_url,
        }

    @app.get("/api/auth/scalable/status")
    async def scalable_status(request: Request) -> dict[str, Any]:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
        tokens = await _resolve_valid_tokens(cookie_val)
        return {
            "connected": tokens is not None,
            "expires_at": tokens.expires_at if tokens else None,
        }

    @app.get("/api/auth/scalable/login")
    async def scalable_login() -> RedirectResponse:
        state = secrets.token_urlsafe(32)
        verifier = generate_pkce_verifier()
        redirect_uri = cfg.scalable_redirect_uri
        try:
            auth_url = await oauth.create_authorization_url(
                redirect_uri=redirect_uri,
                state=state,
                code_verifier=verifier,
            )
        except OAuthError as exc:
            err = quote(str(exc))
            return RedirectResponse(
                url=f"{cfg.public_app_url.rstrip('/')}/?auth_error={err}",
                status_code=302,
            )

        store.save_pending_auth(
            PendingAuthState(
                state=state,
                code_verifier=verifier,
                redirect_uri=redirect_uri,
                created_at=time.time(),
            )
        )
        return RedirectResponse(url=auth_url, status_code=302)

    @app.get("/api/auth/scalable/callback")
    async def scalable_callback(
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
        error_description: str | None = None,
    ) -> RedirectResponse:
        app_base = cfg.public_app_url.rstrip("/")
        if error:
            msg = quote(error_description or error)
            return RedirectResponse(url=f"{app_base}/?auth_error={msg}", status_code=302)
        if not code or not state:
            return RedirectResponse(
                url=f"{app_base}/?auth_error={quote('Missing OAuth code or state')}",
                status_code=302,
            )

        pending = store.consume_pending_auth(state)
        if pending is None:
            return RedirectResponse(
                url=f"{app_base}/?auth_error={quote('OAuth state expired or invalid')}",
                status_code=302,
            )

        try:
            tokens = await oauth.exchange_code(
                code=code,
                redirect_uri=pending.redirect_uri,
                code_verifier=pending.code_verifier,
            )
        except OAuthError as exc:
            return RedirectResponse(
                url=f"{app_base}/?auth_error={quote(str(exc))}",
                status_code=302,
            )

        cookie_val = store.create_session(tokens)
        resp = RedirectResponse(url=f"{app_base}/?connected=1", status_code=302)
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=cookie_val,
            httponly=True,
            samesite="lax",
            secure=cookie_secure,
            path="/",
            max_age=7 * 24 * 3600,
        )
        return resp

    @app.post("/api/auth/scalable/logout")
    async def scalable_logout(request: Request) -> JSONResponse:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
        if cookie_val:
            store.delete_session(cookie_val)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return resp

    @app.get("/api/portfolio")
    async def portfolio_overview(request: Request) -> dict[str, Any]:
        _cookie, broker = await _resolve_request_broker(request)
        if isinstance(broker, NullBrokerPort):
            raise HTTPException(status_code=401, detail="Connect your Scalable Capital account first.")

        tools = await broker.list_allowed_tools()
        tool_map = {t.name: t for t in tools}
        errors: list[BrokerError] = []
        success_count = 0

        async def _call_first(candidates: list[str], portfolio_id: str | None = None) -> dict[str, Any]:
            nonlocal success_count
            for cand in candidates:
                if cand not in tool_map:
                    continue
                for args in _candidate_portfolio_args(tool_map[cand], portfolio_id):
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
        portfolio_ids = _extract_portfolio_ids(portfolios_raw)
        targets: list[str | None] = list(portfolio_ids) if portfolio_ids else [None]

        async def _fetch_portfolio(pid: str | None) -> dict[str, Any]:
            overview_raw, cash_raw, holdings_raw = await asyncio.gather(
                _call_first(["get_portfolio_overview", "broker_overview", "overview"], pid),
                _call_first(["get_portfolio_cash_breakdown", "broker_cash_breakdown", "cash_breakdown"], pid),
                _call_first(["get_portfolio_holdings", "broker_holdings", "holdings"], pid),
            )
            return build_portfolio_summary(overview_raw, cash_raw, holdings_raw)

        summaries = await asyncio.gather(*[_fetch_portfolio(pid) for pid in targets])
        if any(err.code == "token_expired" for err in errors):
            raise HTTPException(status_code=401, detail="Scalable Capital session expired. Please reconnect.")
        if errors and success_count == 0:
            raise HTTPException(status_code=502, detail=errors[0].message)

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
                for candidate_args in _candidate_quote_args(quote_spec, isin_value, active_portfolio_id):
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

        return merged

    @app.post("/api/chat")
    async def chat_stream(body: ChatRequest, request: Request) -> StreamingResponse:
        cookie_val, broker = await _resolve_request_broker(request)
        client_ip = _extract_client_ip(request)
        session_key = cookie_val or f"ip:{client_ip}"
        messages = [ChatMessage(role=m.role, content=m.content) for m in body.messages]

        async def _event_generator() -> AsyncIterator[str]:
            async for event in orchestrator.stream_turn(
                messages=messages,
                broker=broker,
                deep_debate=body.deep_debate,
                session_key=session_key,
                client_ip=client_ip,
            ):
                ev_type = str(event.get("type", "message"))
                yield f"event: {ev_type}\ndata: {json.dumps(event)}\n\n"

        return StreamingResponse(
            _event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


app = create_app()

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
    build_portfolio_summary,
)
from trading_gpt.auth.scalable_oauth import (
    OAuthError,
    OAuthTokens,
    ScalableOAuthClient,
    generate_pkce_verifier,
)
from trading_gpt.auth.session_store import PendingAuthState, SessionStore
from trading_gpt.broker.mcp_adapter import McpBackend, NullBrokerPort, ScalableMcpAdapter
from trading_gpt.broker.port import BrokerPort, BrokerSuccess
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
        names = {t.name for t in tools}

        async def _call_first(candidates: list[str]) -> dict[str, Any]:
            for cand in candidates:
                if cand in names:
                    res = await broker.call_tool(cand, {})
                    if isinstance(res, BrokerSuccess) and isinstance(res.data, dict):
                        return res.data
            return {}

        overview_raw, cash_raw, holdings_raw = await asyncio.gather(
            _call_first(["broker_overview", "overview"]),
            _call_first(["broker_cash_breakdown", "cash_breakdown"]),
            _call_first(["broker_holdings", "holdings"]),
        )
        return build_portfolio_summary(overview_raw, cash_raw, holdings_raw)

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

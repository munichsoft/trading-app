"""FastAPI application entrypoint for multi-user Trading GPT."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qs, quote, urlparse

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from trading_gpt.agent.orchestrator import (
    ChatMessage,
    ChatOrchestrator,
    CooldownRateLimiter,
    GeminiLlmBackend,
    LlmBackend,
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
    NullBrokerPort,
    ScalableMcpAdapter,
)
from trading_gpt.broker.port import BrokerPort
from trading_gpt.broker.watchlist_sync import (
    fetch_aggregated_portfolio,
    import_scalable_holdings_to_watchlist,
    sync_watchlist_add,
    sync_watchlist_remove,
)
from trading_gpt.config import Settings, get_settings
from trading_gpt.tools.research import ResearchToolkit

SESSION_COOKIE_NAME = "tg_session"
VISITOR_COOKIE_NAME = "tg_visitor"
LOOPBACK_MANUAL_REDIRECT_URI = "http://localhost:34917/callback"


class ChatMessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16000)


class ChatRequest(BaseModel):
    messages: list[ChatMessageIn] = Field(min_length=1, max_length=30)
    deep_debate: bool = False
    preferred_currency: Literal["USD", "EUR"] = "USD"


class WatchlistAddRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=24)
    name: str = Field(default="", max_length=120)
    exchange: str = Field(default="", max_length=40)
    isin: str = Field(default="", max_length=24)


class ManualScalableCompleteRequest(BaseModel):
    callback_url: str = Field(min_length=4, max_length=4096)


@dataclass(frozen=True, slots=True)
class ManualCallbackParams:
    code: str | None = None
    state: str | None = None
    error: str | None = None


def _parse_manual_oauth_callback(raw_input: str) -> ManualCallbackParams:
    trimmed = raw_input.strip()
    if not trimmed:
        return ManualCallbackParams()
    parsed = urlparse(trimmed)
    query_str = parsed.query if parsed.query else trimmed.lstrip("?")
    params = parse_qs(query_str)
    code = (params.get("code") or [None])[0]
    state = (params.get("state") or [None])[0]
    error = (params.get("error_description") or params.get("error") or [None])[0]
    return ManualCallbackParams(
        code=code.strip() if code else None,
        state=state.strip() if state else None,
        error=error.strip() if error else None,
    )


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
    db_path = cfg.resolved_session_db_path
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

    def _attach_session_cookie(resp: Response, cookie_val: str) -> None:
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=cookie_val,
            httponly=True,
            samesite="lax",
            secure=cookie_secure,
            path="/",
            max_age=7 * 24 * 3600,
        )

    async def _start_pkce_auth(redirect_uri: str) -> str:
        state = secrets.token_urlsafe(32)
        verifier = generate_pkce_verifier()
        auth_url = await oauth.create_authorization_url(
            redirect_uri=redirect_uri,
            state=state,
            code_verifier=verifier,
        )
        store.save_pending_auth(
            PendingAuthState(
                state=state,
                code_verifier=verifier,
                redirect_uri=redirect_uri,
                created_at=time.time(),
            )
        )
        return auth_url

    @app.get("/api/auth/scalable/login")
    async def scalable_login() -> RedirectResponse:
        app_base = cfg.public_app_url.rstrip("/")
        try:
            auth_url = await _start_pkce_auth(cfg.scalable_redirect_uri)
        except OAuthError as exc:
            if "allowlist" in str(exc).lower():
                return RedirectResponse(url=f"{app_base}/?manual_connect=1", status_code=302)
            return RedirectResponse(url=f"{app_base}/?auth_error={quote(str(exc))}", status_code=302)
        return RedirectResponse(url=auth_url, status_code=302)

    @app.post("/api/auth/scalable/manual/start")
    async def scalable_manual_start() -> dict[str, str]:
        try:
            auth_url = await _start_pkce_auth(LOOPBACK_MANUAL_REDIRECT_URI)
        except OAuthError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {
            "authorize_url": auth_url,
            "redirect_uri": LOOPBACK_MANUAL_REDIRECT_URI,
        }

    async def _complete_oauth_session(code: str, state: str) -> tuple[str, OAuthTokens]:
        pending = store.consume_pending_auth(state)
        if pending is None:
            raise OAuthError("OAuth state expired or invalid.")
        tokens = await oauth.exchange_code(
            code=code,
            redirect_uri=pending.redirect_uri,
            code_verifier=pending.code_verifier,
        )
        return store.create_session(tokens), tokens

    @app.post("/api/auth/scalable/manual/complete")
    async def scalable_manual_complete(body: ManualScalableCompleteRequest) -> JSONResponse:
        cb = _parse_manual_oauth_callback(body.callback_url)
        if cb.error:
            raise HTTPException(status_code=400, detail=cb.error)
        if not cb.code or not cb.state:
            raise HTTPException(
                status_code=422,
                detail="Paste the full browser redirect URL containing both code=... and state=...",
            )
        try:
            cookie_val, tokens = await _complete_oauth_session(cb.code, cb.state)
        except OAuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        resp = JSONResponse({"connected": True, "expires_at": tokens.expires_at})
        _attach_session_cookie(resp, cookie_val)
        return resp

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
        try:
            cookie_val, _tokens = await _complete_oauth_session(code, state)
        except OAuthError as exc:
            return RedirectResponse(
                url=f"{app_base}/?auth_error={quote(str(exc))}",
                status_code=302,
            )

        resp = RedirectResponse(url=f"{app_base}/?connected=1", status_code=302)
        _attach_session_cookie(resp, cookie_val)
        return resp

    @app.post("/api/auth/scalable/logout")
    async def scalable_logout(request: Request) -> JSONResponse:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
        if cookie_val:
            store.delete_session(cookie_val)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return resp

    def _resolve_watchlist_owner(request: Request) -> tuple[str, str | None]:
        existing_cookie = request.cookies.get(VISITOR_COOKIE_NAME)
        owner_id = store.resolve_visitor_id(existing_cookie)
        if owner_id is not None:
            return owner_id, None
        new_cookie = store.issue_visitor_cookie()
        resolved = store.resolve_visitor_id(new_cookie) or "default"
        return resolved, new_cookie

    def _json_with_visitor(payload: dict[str, Any], new_cookie: str | None) -> JSONResponse:
        resp = JSONResponse(payload)
        if new_cookie:
            resp.set_cookie(
                key=VISITOR_COOKIE_NAME,
                value=new_cookie,
                httponly=True,
                samesite="lax",
                secure=cookie_secure,
                path="/",
                max_age=365 * 24 * 3600,
            )
        return resp

    @app.get("/api/portfolio")
    async def portfolio_overview(request: Request) -> dict[str, Any]:
        _cookie, broker = await _resolve_request_broker(request)
        if isinstance(broker, NullBrokerPort):
            raise HTTPException(status_code=401, detail="Connect your Scalable Capital account first.")

        merged, errors, success_count = await fetch_aggregated_portfolio(broker)
        if any(err.code == "token_expired" for err in errors):
            raise HTTPException(status_code=401, detail="Scalable Capital session expired. Please reconnect.")
        if errors and success_count == 0:
            raise HTTPException(status_code=502, detail=errors[0].message)
        return merged

    @app.get("/api/stocks/search")
    async def search_stocks_endpoint(q: str = Query(default="", max_length=80)) -> dict[str, Any]:
        items = await research.search_stocks(q, limit=8)
        return {"items": items}

    @app.get("/api/watchlist")
    async def get_watchlist(request: Request) -> JSONResponse:
        owner_id, new_cookie = _resolve_watchlist_owner(request)
        records = store.list_watchlist(owner_id, seed_if_new=True)
        raw_items = [
            {"ticker": r.ticker, "name": r.name, "exchange": r.exchange, "isin": r.isin}
            for r in records
        ]
        quoted = await research.get_watchlist_quotes(raw_items)
        return _json_with_visitor({"items": quoted}, new_cookie)

    @app.post("/api/watchlist")
    async def add_watchlist_item_endpoint(body: WatchlistAddRequest, request: Request) -> JSONResponse:
        clean_ticker = body.ticker.strip().upper()
        if not clean_ticker:
            raise HTTPException(status_code=422, detail="Ticker cannot be blank.")
        owner_id, new_cookie = _resolve_watchlist_owner(request)
        record = store.add_watchlist_item(
            owner_id=owner_id,
            ticker=clean_ticker,
            name=body.name,
            exchange=body.exchange,
            isin=body.isin,
        )
        _cookie, broker = await _resolve_request_broker(request)
        synced, resolved_isin = await sync_watchlist_add(
            broker=broker,
            ticker=clean_ticker,
            name=body.name,
            isin=body.isin,
        )
        if resolved_isin and resolved_isin != record.isin:
            record = store.add_watchlist_item(
                owner_id=owner_id,
                ticker=clean_ticker,
                name=record.name,
                exchange=record.exchange,
                isin=resolved_isin,
            )
        quoted = await research.get_watchlist_quotes(
            [{"ticker": record.ticker, "name": record.name, "exchange": record.exchange, "isin": record.isin}]
        )
        return _json_with_visitor(
            {"item": quoted[0], "scalable_synced": synced},
            new_cookie,
        )

    @app.delete("/api/watchlist/{ticker}")
    async def remove_watchlist_item_endpoint(ticker: str, request: Request) -> JSONResponse:
        owner_id, new_cookie = _resolve_watchlist_owner(request)
        existing = next(
            (r for r in store.list_watchlist(owner_id, seed_if_new=True) if r.ticker == ticker.upper().strip()),
            None,
        )
        removed = store.remove_watchlist_item(owner_id, ticker)
        _cookie, broker = await _resolve_request_broker(request)
        synced_remove = await sync_watchlist_remove(
            broker=broker,
            ticker=ticker,
            isin=existing.isin if existing else "",
        )
        return _json_with_visitor(
            {"ok": removed, "ticker": ticker.upper().strip(), "scalable_synced": synced_remove},
            new_cookie,
        )

    @app.post("/api/watchlist/import-scalable")
    async def import_scalable_watchlist(request: Request) -> JSONResponse:
        owner_id, new_cookie = _resolve_watchlist_owner(request)
        _cookie, broker = await _resolve_request_broker(request)
        if isinstance(broker, NullBrokerPort):
            raise HTTPException(status_code=401, detail="Connect your Scalable Capital account first.")
        imported, errors, success_count = await import_scalable_holdings_to_watchlist(
            broker=broker,
            toolkit=research,
            store=store,
            owner_id=owner_id,
        )
        if any(err.code == "token_expired" for err in errors):
            raise HTTPException(status_code=401, detail="Scalable Capital session expired. Please reconnect.")
        if errors and success_count == 0:
            raise HTTPException(status_code=502, detail=errors[0].message)
        records = store.list_watchlist(owner_id, seed_if_new=True)
        quoted = await research.get_watchlist_quotes(
            [{"ticker": r.ticker, "name": r.name, "exchange": r.exchange, "isin": r.isin} for r in records]
        )
        return _json_with_visitor(
            {"items": quoted, "imported_count": len(imported)},
            new_cookie,
        )

    @app.get("/api/fx-rate")
    async def fx_rate() -> dict[str, Any]:
        rates = await research.get_fx_rates()
        return {"eur_usd": rates.get("USD", 1.085), "rates_per_eur": rates}

    @app.get("/api/news")
    async def watchlist_news(
        request: Request,
        tickers: str = Query(default="", max_length=1000),
    ) -> JSONResponse:
        owner_id, new_cookie = _resolve_watchlist_owner(request)
        requested = [t.strip().upper() for t in tickers.split(",") if t.strip()]
        if not requested:
            records = store.list_watchlist(owner_id, seed_if_new=True)
            requested = [r.ticker for r in records]
        items = await research.get_watchlist_news(requested, limit_per_ticker=6)
        return _json_with_visitor({"items": items}, new_cookie)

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
                preferred_currency=body.preferred_currency,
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

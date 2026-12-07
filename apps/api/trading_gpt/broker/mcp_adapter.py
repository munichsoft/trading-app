"""Streamable HTTP MCP adapter for Scalable Capital (`https://mcp.scalable.capital/mcp`)."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypeVar

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from .port import BrokerError, BrokerResult, BrokerSuccess, McpToolSpec, is_tool_allowed

T = TypeVar("T")


class McpBackend(Protocol):
    """Internal transport seam enabling offline deterministic testing."""

    async def list_tools(self) -> list[McpToolSpec]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


class UnauthorizedTokenError(Exception):
    """Raised when the remote MCP endpoint rejects the Bearer token (HTTP 401)."""


def _extract_mcp_payload(result: Any) -> Any:
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured

    content = getattr(result, "content", None) or []
    texts: list[str] = []
    for item in content:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            texts.append(text)
    if len(texts) == 1:
        try:
            return json.loads(texts[0])
        except json.JSONDecodeError:
            return texts[0]
    if texts:
        return "\n".join(texts)
    return {}


class _RemoteMcpBackend:
    """Live MCP Streamable HTTP backend authenticated with per-user Bearer token."""

    def __init__(self, mcp_url: str, access_token: str) -> None:
        self._mcp_url = mcp_url
        self._access_token = access_token

    async def _with_session(self, fn: Callable[[ClientSession], Awaitable[T]]) -> T:
        async with create_mcp_http_client(
            headers={"Authorization": f"Bearer {self._access_token}"}
        ) as http_client:
            async with streamable_http_client(self._mcp_url, http_client=http_client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    return await fn(session)

    async def list_tools(self) -> list[McpToolSpec]:
        async def _op(session: ClientSession) -> list[McpToolSpec]:
            res = await session.list_tools()
            return [
                McpToolSpec(
                    name=t.name,
                    description=t.description or "",
                    input_schema=dict(t.input_schema or {}),
                )
                for t in res.tools
            ]

        return await self._with_session(_op)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        async def _op(session: ClientSession) -> Any:
            res = await session.call_tool(name, arguments=arguments)
            payload = _extract_mcp_payload(res)
            if getattr(res, "is_error", False):
                raise RuntimeError(str(payload))
            return payload

        try:
            return await self._with_session(_op)
        except Exception as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code == 401:
                raise UnauthorizedTokenError("Scalable MCP returned 401 Unauthorized") from exc
            raise


class ScalableMcpAdapter:
    """Per-user Scalable Capital MCP BrokerPort with hard trade-execution blocking."""

    def __init__(
        self,
        mcp_url: str,
        access_token: str,
        backend: McpBackend | None = None,
        token_refresher: Callable[[], Awaitable[str | None]] | None = None,
    ) -> None:
        self._mcp_url = mcp_url
        self._access_token = access_token
        self._backend = backend
        self._token_refresher = token_refresher

    def _get_backend(self) -> McpBackend:
        if self._backend is not None:
            return self._backend
        return _RemoteMcpBackend(self._mcp_url, self._access_token)

    async def _ensure_fresh_token_if_needed(self) -> None:
        if self._backend is None and self._token_refresher is not None:
            new_token = await self._token_refresher()
            if new_token:
                self._access_token = new_token

    async def list_allowed_tools(self) -> list[McpToolSpec]:
        await self._ensure_fresh_token_if_needed()
        tools = await self._get_backend().list_tools()
        return [t for t in tools if is_tool_allowed(t.name)]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> BrokerResult:
        if not is_tool_allowed(name):
            return BrokerError(
                code="forbidden_tool",
                message=f"Tool '{name}' is blocked by the read-only trade safety policy.",
            )
        try:
            await self._ensure_fresh_token_if_needed()
            data = await self._get_backend().call_tool(name, arguments)
            return BrokerSuccess(data=data)
        except UnauthorizedTokenError:
            return BrokerError(
                code="token_expired",
                message="Scalable Capital session expired. Please reconnect your account.",
            )
        except Exception as exc:
            msg = str(exc)
            if "401" in msg or "unauthorized" in msg.lower():
                return BrokerError(
                    code="token_expired",
                    message="Scalable Capital session expired. Please reconnect your account.",
                )
            return BrokerError(code="upstream_error", message=msg)


class NullBrokerPort:
    """Fallback BrokerPort used when a visitor has not connected Scalable Capital."""

    async def list_allowed_tools(self) -> list[McpToolSpec]:
        return []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> BrokerResult:
        return BrokerError(
            code="unauthenticated",
            message="Connect your Scalable Capital account to query personal portfolio data.",
        )

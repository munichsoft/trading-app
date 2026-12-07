"""Scalable Capital MCP OAuth 2.0 + PKCE + Dynamic Client Registration client."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urljoin, urlparse

import httpx


class OAuthError(Exception):
    """Raised when Scalable MCP OAuth discovery, registration, or token flow fails."""


@dataclass(frozen=True, slots=True)
class OAuthMetadata:
    """Discovered RFC 9728 / RFC 8414 endpoints for Scalable Capital MCP."""

    resource: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None


@dataclass(frozen=True, slots=True)
class OAuthTokens:
    """Short-lived access token + refresh token issued for a single user session."""

    access_token: str
    refresh_token: str | None
    expires_at: float
    token_type: str = "Bearer"
    scope: str = ""
    client_id: str | None = None

    def is_expired(self, leeway_seconds: int = 60) -> bool:
        return time.time() + leeway_seconds >= self.expires_at


def generate_pkce_verifier() -> str:
    """Generate a high-entropy RFC 7636 code_verifier."""
    return secrets.token_urlsafe(64)


def compute_s256_challenge(verifier: str) -> str:
    """Compute RFC 7636 S256 code_challenge from a verifier."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _extract_error_message(resp: httpx.Response) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            desc = payload.get("error_description") or payload.get("error") or payload.get("message")
            if desc:
                return str(desc)
    except Exception:
        pass
    return f"HTTP {resp.status_code}"


class ScalableOAuthClient:
    """Deep OAuth 2.0 + PKCE client hiding MCP discovery, DCR, and token lifecycle."""

    def __init__(
        self,
        mcp_url: str = "https://mcp.scalable.capital/mcp",
        http_client: httpx.AsyncClient | None = None,
        client_name: str = "Trading GPT",
        scopes: str = "openid profile offline_access",
    ) -> None:
        self._mcp_url = mcp_url.rstrip("/")
        self._external_client = http_client
        self._client_name = client_name
        self._scopes = scopes
        self._metadata: OAuthMetadata | None = None
        self._registered_clients: dict[str, str] = {}

    async def _post(self, url: str, **kwargs: Any) -> httpx.Response:
        if self._external_client is not None:
            return await self._external_client.post(url, **kwargs)
        async with httpx.AsyncClient(timeout=15.0) as client:
            return await client.post(url, **kwargs)

    async def _get(self, url: str, **kwargs: Any) -> httpx.Response:
        if self._external_client is not None:
            return await self._external_client.get(url, **kwargs)
        async with httpx.AsyncClient(timeout=15.0) as client:
            return await client.get(url, **kwargs)

    async def discover_metadata(self) -> OAuthMetadata:
        """Discover RFC 9728 protected-resource and RFC 8414 auth-server metadata."""
        if self._metadata is not None:
            return self._metadata

        parsed = urlparse(self._mcp_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        path = parsed.path or ""

        pr_url = f"{origin}/.well-known/oauth-protected-resource{path}"
        pr_resp = await self._get(pr_url)
        if pr_resp.status_code != 200:
            raise OAuthError(f"Failed to discover protected resource metadata: {_extract_error_message(pr_resp)}")
        pr_json = pr_resp.json()

        resource = str(pr_json.get("resource") or self._mcp_url)
        auth_servers = pr_json.get("authorization_servers") or [f"{origin}/"]
        auth_origin = str(auth_servers[0]).rstrip("/")
        as_url = f"{auth_origin}/.well-known/oauth-authorization-server"

        as_resp = await self._get(as_url)
        if as_resp.status_code != 200:
            raise OAuthError(f"Failed to discover authorization server metadata: {_extract_error_message(as_resp)}")
        as_json = as_resp.json()

        auth_ep = as_json.get("authorization_endpoint")
        token_ep = as_json.get("token_endpoint")
        if not auth_ep or not token_ep:
            raise OAuthError("Authorization server metadata missing required endpoints")

        self._metadata = OAuthMetadata(
            resource=resource,
            issuer=str(as_json.get("issuer") or auth_origin),
            authorization_endpoint=urljoin(auth_origin + "/", str(auth_ep)),
            token_endpoint=urljoin(auth_origin + "/", str(token_ep)),
            registration_endpoint=(
                urljoin(auth_origin + "/", str(as_json["registration_endpoint"]))
                if as_json.get("registration_endpoint")
                else None
            ),
        )
        return self._metadata

    async def ensure_registered_client(self, redirect_uri: str) -> str:
        """Register a public PKCE OAuth client via RFC 7591 DCR (cached per redirect_uri)."""
        if redirect_uri in self._registered_clients:
            return self._registered_clients[redirect_uri]

        meta = await self.discover_metadata()
        if not meta.registration_endpoint:
            raise OAuthError("Authorization server does not advertise a registration_endpoint")

        resp = await self._post(
            meta.registration_endpoint,
            json={
                "client_name": self._client_name,
                "redirect_uris": [redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            },
        )
        if resp.status_code not in (200, 201):
            raise OAuthError(f"Dynamic client registration failed: {_extract_error_message(resp)}")

        client_id = resp.json().get("client_id")
        if not client_id:
            raise OAuthError("Dynamic client registration returned no client_id")

        self._registered_clients[redirect_uri] = str(client_id)
        return str(client_id)

    async def create_authorization_url(
        self,
        redirect_uri: str,
        state: str,
        code_verifier: str,
    ) -> str:
        """Build the Scalable Capital OAuth 2.0 + PKCE authorization redirect URL."""
        meta = await self.discover_metadata()
        client_id = await self.ensure_registered_client(redirect_uri)
        challenge = compute_s256_challenge(code_verifier)

        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": self._scopes,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": meta.resource,
        }
        return f"{meta.authorization_endpoint}?{urlencode(params)}"

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthTokens:
        """Exchange authorization code + PKCE verifier for access and refresh tokens."""
        meta = await self.discover_metadata()
        client_id = await self.ensure_registered_client(redirect_uri)

        resp = await self._post(
            meta.token_endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": client_id,
                "code_verifier": code_verifier,
                "resource": meta.resource,
            },
        )
        if resp.status_code != 200:
            raise OAuthError(f"Authorization code exchange failed: {_extract_error_message(resp)}")
        return self._parse_tokens(resp.json(), client_id=client_id)

    async def refresh_tokens(
        self,
        refresh_token: str,
        redirect_uri: str | None = None,
        client_id: str | None = None,
    ) -> OAuthTokens:
        """Refresh an expired access token using the user's refresh token and persisted client_id."""
        meta = await self.discover_metadata()
        resolved_client_id = client_id
        if not resolved_client_id and redirect_uri and redirect_uri in self._registered_clients:
            resolved_client_id = self._registered_clients[redirect_uri]
        elif not resolved_client_id and len(self._registered_clients) == 1:
            resolved_client_id = next(iter(self._registered_clients.values()))

        data: dict[str, str] = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "resource": meta.resource,
        }
        if resolved_client_id:
            data["client_id"] = resolved_client_id

        resp = await self._post(meta.token_endpoint, data=data)
        if resp.status_code != 200:
            raise OAuthError(f"Token refresh failed: {_extract_error_message(resp)}")
        return self._parse_tokens(
            resp.json(),
            fallback_refresh=refresh_token,
            client_id=resolved_client_id,
        )

    @staticmethod
    def _parse_tokens(
        payload: dict[str, Any],
        fallback_refresh: str | None = None,
        client_id: str | None = None,
    ) -> OAuthTokens:
        access_token = payload.get("access_token")
        if not access_token:
            raise OAuthError("Token response missing access_token")
        expires_in = int(payload.get("expires_in") or 1200)
        return OAuthTokens(
            access_token=str(access_token),
            refresh_token=payload.get("refresh_token") or fallback_refresh,
            expires_at=time.time() + expires_in,
            token_type=str(payload.get("token_type") or "Bearer"),
            scope=str(payload.get("scope") or ""),
            client_id=client_id,
        )

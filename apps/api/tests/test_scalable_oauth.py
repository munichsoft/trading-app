from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from trading_gpt.auth.scalable_oauth import (
    OAuthError,
    ScalableOAuthClient,
    compute_s256_challenge,
)


def test_pkce_s256_matches_rfc7636_appendix_b_vector():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    expected_challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert compute_s256_challenge(verifier) == expected_challenge


@pytest.mark.asyncio
async def test_oauth_discovery_registration_authorize_exchange_and_refresh():
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        url = str(request.url)
        if url.endswith("/.well-known/oauth-protected-resource/mcp"):
            return httpx.Response(
                200,
                json={
                    "resource": "https://mcp.scalable.capital/mcp",
                    "authorization_servers": ["https://mcp.scalable.capital/"],
                },
            )
        if url.endswith("/.well-known/oauth-authorization-server"):
            return httpx.Response(
                200,
                json={
                    "issuer": "https://mcp.scalable.capital/",
                    "authorization_endpoint": "https://mcp.scalable.capital/authorize",
                    "token_endpoint": "https://mcp.scalable.capital/token",
                    "registration_endpoint": "https://mcp.scalable.capital/register",
                    "response_types_supported": ["code"],
                    "grant_types_supported": ["authorization_code", "refresh_token"],
                    "code_challenge_methods_supported": ["S256"],
                    "token_endpoint_auth_methods_supported": ["none"],
                },
            )
        if url.endswith("/register"):
            return httpx.Response(
                201,
                json={
                    "client_id": "client_abc123",
                    "redirect_uris": ["http://localhost:3000/api/auth/scalable/callback"],
                },
            )
        if url.endswith("/token"):
            body = parse_qs(request.content.decode())
            if body.get("grant_type") == ["authorization_code"]:
                assert body["code"] == ["auth_code_1"]
                assert body["client_id"] == ["client_abc123"]
                assert body["code_verifier"] == ["dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "acc_1",
                        "refresh_token": "ref_1",
                        "expires_in": 1200,
                        "token_type": "Bearer",
                        "scope": "openid profile offline_access",
                    },
                )
            if body.get("grant_type") == ["refresh_token"]:
                assert body["refresh_token"] == ["ref_1"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "acc_2",
                        "refresh_token": "ref_2",
                        "expires_in": 1200,
                        "token_type": "Bearer",
                    },
                )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        oauth = ScalableOAuthClient(http_client=http)
        redirect_uri = "http://localhost:3000/api/auth/scalable/callback"

        auth_url = await oauth.create_authorization_url(
            redirect_uri=redirect_uri,
            state="state_xyz",
            code_verifier="dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
        )
        # Calling again with same redirect_uri reuses cached client registration
        _ = await oauth.create_authorization_url(
            redirect_uri=redirect_uri,
            state="state_2",
            code_verifier="dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
        )

        parsed = urlparse(auth_url)
        qs = parse_qs(parsed.query)
        assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == "https://mcp.scalable.capital/authorize"
        assert qs["client_id"] == ["client_abc123"]
        assert qs["state"] == ["state_xyz"]
        assert qs["code_challenge"] == ["E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"]
        assert qs["code_challenge_method"] == ["S256"]
        assert qs["resource"] == ["https://mcp.scalable.capital/mcp"]

        register_calls = [c for c in calls if c[1].endswith("/register")]
        assert len(register_calls) == 1

        tokens = await oauth.exchange_code(
            code="auth_code_1",
            redirect_uri=redirect_uri,
            code_verifier="dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
        )
        assert tokens.access_token == "acc_1"
        assert tokens.refresh_token == "ref_1"

        refreshed = await oauth.refresh_tokens("ref_1")
        assert refreshed.access_token == "acc_2"
        assert refreshed.refresh_token == "ref_2"


@pytest.mark.asyncio
async def test_oauth_raises_typed_error_on_token_rejection():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/.well-known/oauth-protected-resource/mcp"):
            return httpx.Response(200, json={"resource": "https://mcp.scalable.capital/mcp", "authorization_servers": ["https://mcp.scalable.capital/"]})
        if url.endswith("/.well-known/oauth-authorization-server"):
            return httpx.Response(
                200,
                json={
                    "issuer": "https://mcp.scalable.capital/",
                    "authorization_endpoint": "https://mcp.scalable.capital/authorize",
                    "token_endpoint": "https://mcp.scalable.capital/token",
                    "registration_endpoint": "https://mcp.scalable.capital/register",
                },
            )
        if url.endswith("/register"):
            return httpx.Response(201, json={"client_id": "client_abc123"})
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Code expired"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        oauth = ScalableOAuthClient(http_client=http)
        with pytest.raises(OAuthError, match="Code expired"):
            await oauth.exchange_code(
                code="bad",
                redirect_uri="http://localhost:3000/api/auth/scalable/callback",
                code_verifier="dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
            )

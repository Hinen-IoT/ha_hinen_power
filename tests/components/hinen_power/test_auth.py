"""Tests for Hinen Power OAuth token handling."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from aiohttp import ClientResponseError

from homeassistant.components.application_credentials import (
    AuthorizationServer,
    ClientCredential,
)
from homeassistant.const import CONF_ACCESS_TOKEN

from custom_components.hinen_power.auth_config import (
    AsyncConfigEntryAuth,
    HinenImplementation,
)
from custom_components.hinen_power.const import DOMAIN


async def test_token_request_does_not_store_client_credentials(
    hass, aioclient_mock
) -> None:
    """Token responses keep the region but not the OAuth client secret."""
    token_url = "https://example.test/token"
    aioclient_mock.get(
        token_url,
        json={
            "data": {
                "accessToken": "access-token",
                "refreshToken": "refresh-token",
                "expiresIn": 3600,
            }
        },
    )
    implementation = HinenImplementation(
        hass,
        DOMAIN,
        ClientCredential("client-id", "client-secret"),
        AuthorizationServer(
            authorize_url="https://example.test/authorize",
            token_url=token_url,
        ),
        language="en_US",
        region_code="CN",
    )

    token = await implementation._token_request({"regionCode": "CN"})

    assert token["access_token"] == "access-token"
    assert token["refresh_token"] == "refresh-token"
    assert token["region_code"] == "CN"
    assert "client_id" not in token
    assert "client_secret" not in token


async def test_token_request_error_response(hass, aioclient_mock) -> None:
    """HTTP errors are surfaced after logging the backend error."""
    token_url = "https://example.test/token"
    aioclient_mock.get(
        token_url,
        status=400,
        json={"code": "invalid", "msg": "bad request", "traceId": "trace"},
    )
    implementation = HinenImplementation(
        hass,
        DOMAIN,
        ClientCredential("client-id", "client-secret"),
        AuthorizationServer(
            authorize_url="https://example.test/authorize",
            token_url=token_url,
        ),
    )

    with pytest.raises(ClientResponseError):
        await implementation._token_request({"regionCode": "CN"})


async def test_token_request_invalid_error_json(hass, aioclient_mock) -> None:
    """Invalid JSON error bodies do not break error handling."""
    token_url = "https://example.test/token"
    aioclient_mock.get(token_url, status=400, text="not-json")
    implementation = HinenImplementation(
        hass,
        DOMAIN,
        ClientCredential("client-id", "client-secret"),
        AuthorizationServer(
            authorize_url="https://example.test/authorize",
            token_url=token_url,
        ),
    )

    with pytest.raises(ClientResponseError):
        await implementation._token_request({"regionCode": "CN"})


async def test_refresh_token_uses_region_and_merges_token(hass) -> None:
    """Refresh keeps the existing token and uses its region."""
    implementation = HinenImplementation(
        hass,
        DOMAIN,
        ClientCredential("client-id", "client-secret"),
        AuthorizationServer(
            authorize_url="https://example.test/authorize",
            token_url="https://example.test/token",
        ),
        region_code="fallback",
    )
    implementation._token_request = AsyncMock(
        return_value={"access_token": "new-access"}
    )

    token = await implementation._async_refresh_token(
        {
            "access_token": "old-access",
            "refresh_token": "refresh",
            "region_code": "CN",
        }
    )

    assert token["access_token"] == "new-access"
    assert token["refresh_token"] == "refresh"
    assert token["region_code"] == "CN"
    request_data = implementation._token_request.await_args.args[0]
    assert request_data["regionCode"] == "CN"


async def test_async_config_entry_auth_resource(hass) -> None:
    """OAuth session wrapper exposes and reuses its Hinen resource."""
    session = Mock()
    session.token = {
        CONF_ACCESS_TOKEN: "access-token",
        "host": "https://example.test",
    }
    session.async_ensure_token_valid = AsyncMock()
    auth = AsyncConfigEntryAuth(hass, session)
    resource = AsyncMock()

    with patch(
        "custom_components.hinen_power.auth_config.HinenOpen",
        return_value=resource,
    ):
        assert auth.access_token == "access-token"
        assert await auth.check_and_refresh_token() == "access-token"
        assert await auth.get_resource() is resource
        assert await auth.get_resource() is resource

    resource.set_user_authentication.assert_awaited()
    session.async_ensure_token_valid.assert_awaited()

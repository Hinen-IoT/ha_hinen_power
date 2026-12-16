"""Tests for the Hinen Power config flow."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from hinen_open_api.exceptions import ForbiddenError, HinenAPIError
from homeassistant import config_entries
from homeassistant.components.application_credentials import (
    ClientCredential,
    async_import_client_credential,
)
from homeassistant.const import CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_TOKEN
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hinen_power.auth_config import HinenImplementation
from custom_components.hinen_power.config_flow import (
    CONF_USE_EXISTING_CREDENTIAL,
    OAUTH_CREDENTIAL_NAME,
    OAuth2FlowHandler,
)
from custom_components.hinen_power.const import (
    ATTR_AUTH_LANGUAGE,
    ATTR_REGION_CODE,
    CONF_DEVICES,
    DOMAIN,
)

HOST = "https://example.test"
CLIENT_ID = "client-id"
CLIENT_SECRET = "client-secret"
USER_INPUT = {
    ATTR_AUTH_LANGUAGE: "en_US",
    ATTR_REGION_CODE: "CN",
    CONF_CLIENT_ID: CLIENT_ID,
    CONF_CLIENT_SECRET: CLIENT_SECRET,
}


class MockHinen:
    """Mock Hinen API client used by the config flow."""

    def __init__(
        self,
        *args,
        devices: list[SimpleNamespace] | None = None,
        **kwargs,
    ) -> None:
        """Initialize the mock client."""
        self.args = args
        self.kwargs = kwargs
        self._devices = devices or [
            SimpleNamespace(
                id="device_1",
                device_name="Test Device",
                serial_number="SN123",
            )
        ]

    async def set_user_authentication(self, *args, **kwargs) -> None:
        """Accept authentication."""

    async def get_device_infos(self):
        """Yield devices under the account."""
        for device in self._devices:
            yield device


@pytest.fixture(autouse=True)
async def setup_credentials(hass) -> None:
    """Set up application credentials."""
    assert await async_setup_component(hass, "application_credentials", {})


@pytest.fixture(autouse=True)
def mock_country_list():
    """Return a small country list."""
    with patch(
        "custom_components.hinen_power.config_flow.HinenPublic.get_country_list",
        return_value=[{"code": "CN", "name": "China"}],
    ):
        yield


@pytest.fixture(autouse=True)
def mock_token():
    """Mock successful token exchange."""
    with patch.object(
        HinenImplementation,
        "_token_request",
        AsyncMock(
            return_value={
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "expires_in": 3600,
                "host": HOST,
                "region_code": "CN",
                "account_id": "account_1",
            }
        ),
    ):
        yield


@pytest.mark.usefixtures("current_request_with_host")
async def test_new_install_flow(hass) -> None:
    """A new installation imports credentials and creates an entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=USER_INPUT
    )
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    assert result["step_id"] == "auth"
    assert "language=en_US" in result["url"]

    with (
        patch("custom_components.hinen_power.async_setup_entry", return_value=True),
        patch(
            "custom_components.hinen_power.config_flow.HinenOpen",
            return_value=MockHinen(),
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "mock-code"}
        )
        assert result["type"] is FlowResultType.EXTERNAL_STEP_DONE

        result = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "devices"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_DEVICES: ["device_1"]}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test Device"
    assert result["result"].unique_id == "account_1"
    assert result["result"].options[CONF_DEVICES] == ["device_1"]
    assert CONF_CLIENT_ID not in result["result"].data[CONF_TOKEN]
    assert CONF_CLIENT_SECRET not in result["result"].data[CONF_TOKEN]


@pytest.mark.usefixtures("current_request_with_host")
async def test_device_selection_requires_at_least_one_device(hass) -> None:
    """Submitting an empty device selection is rejected by the form schema."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=USER_INPUT
    )
    with (
        patch("custom_components.hinen_power.async_setup_entry", return_value=True),
        patch(
            "custom_components.hinen_power.config_flow.HinenOpen",
            return_value=MockHinen(),
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "mock-code"}
        )
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "devices"

        with pytest.raises(InvalidData) as exc_info:
            await hass.config_entries.flow.async_configure(
                result["flow_id"], {CONF_DEVICES: []}
            )

    assert CONF_DEVICES in exc_info.value.schema_errors


@pytest.mark.usefixtures("current_request_with_host")
async def test_existing_credential_is_used_by_default(hass) -> None:
    """An existing credential is used when the checkbox is left enabled."""
    await async_import_client_credential(
        hass,
        DOMAIN,
        ClientCredential(CLIENT_ID, CLIENT_SECRET, name=OAUTH_CREDENTIAL_NAME),
        DOMAIN,
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert any(
        getattr(key, "schema", None) == CONF_USE_EXISTING_CREDENTIAL
        for key in result["data_schema"].schema
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            ATTR_AUTH_LANGUAGE: "en_US",
            ATTR_REGION_CODE: "CN",
            CONF_USE_EXISTING_CREDENTIAL: True,
        },
    )
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    assert result["step_id"] == "auth"


@pytest.mark.usefixtures("current_request_with_host")
async def test_existing_credential_can_be_replaced(hass) -> None:
    """Disabling reuse opens the new credential step."""
    await async_import_client_credential(
        hass,
        DOMAIN,
        ClientCredential(CLIENT_ID, CLIENT_SECRET, name=OAUTH_CREDENTIAL_NAME),
        DOMAIN,
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            ATTR_AUTH_LANGUAGE: "en_US",
            ATTR_REGION_CODE: "CN",
            CONF_USE_EXISTING_CREDENTIAL: False,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "credentials"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_CLIENT_ID: "new-client-id",
            CONF_CLIENT_SECRET: "new-client-secret",
        },
    )
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    assert result["step_id"] == "auth"


async def test_country_list_failure_aborts(hass) -> None:
    """Country list failures abort the flow."""
    with patch(
        "custom_components.hinen_power.config_flow.HinenPublic.get_country_list",
        side_effect=HinenAPIError("API error"),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "failed_to_fetch_countries"


async def test_no_existing_implementations(hass) -> None:
    """No registered implementations returns an empty mapping."""
    flow = OAuth2FlowHandler()
    flow.hass = hass

    with patch(
        "custom_components.hinen_power.config_flow.config_entry_oauth2_flow.async_get_implementations",
        return_value={},
    ):
        assert await flow._async_get_existing_implementations() == {}


async def test_reauth_steps(hass) -> None:
    """Reauth enters the confirmation and user steps."""
    flow = OAuth2FlowHandler()
    flow.hass = hass

    result = await flow.async_step_reauth({})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await flow.async_step_reauth_confirm({"confirm": True})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"


@pytest.mark.parametrize(
    ("device_infos", "error", "reason"),
    [
        ([], None, "no_device"),
        (None, ForbiddenError("denied"), "access_not_configured"),
        (None, Exception("unexpected"), "unknown"),
    ],
)
async def test_oauth_create_entry_aborts(hass, device_infos, error, reason) -> None:
    """Device list problems abort entry creation."""
    flow = OAuth2FlowHandler()
    flow.hass = hass
    resource = MockHinen()
    if device_infos is not None:
        resource.get_device_infos = lambda: _async_empty()
    else:
        resource.get_device_infos = lambda: _async_raise(error)

    with patch.object(flow, "get_resource", AsyncMock(return_value=resource)):
        result = await flow.async_oauth_create_entry(
            {
                CONF_TOKEN: {
                    "access_token": "access-token",
                    "host": HOST,
                }
            }
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_oauth_create_entry_requires_account_id(hass) -> None:
    """A token without an account ID aborts entry creation."""
    flow = OAuth2FlowHandler()
    flow.hass = hass
    flow._hinen_open = MockHinen()

    result = await flow.async_oauth_create_entry(
        {
            CONF_TOKEN: {
                "access_token": "access-token",
                "host": HOST,
            }
        }
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unknown"


async def test_oauth_create_entry_reauth_updates_entry(hass) -> None:
    """Reauth updates the existing entry instead of creating a new one."""
    entry = MockConfigEntry(domain=DOMAIN, title="Test Device")
    entry.add_to_hass(hass)
    flow = OAuth2FlowHandler()
    flow.hass = hass
    flow.context = {"source": config_entries.SOURCE_REAUTH}
    flow._hinen_open = MockHinen()
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_mismatch = Mock()
    flow._get_reauth_entry = Mock(return_value=entry)
    flow.async_update_reload_and_abort = Mock(
        return_value={"type": FlowResultType.ABORT, "reason": "reauth_successful"}
    )

    result = await flow.async_oauth_create_entry(
        {
            CONF_TOKEN: {
                "access_token": "access-token",
                "host": HOST,
                "account_id": "account_1",
            }
        }
    )

    assert result["reason"] == "reauth_successful"
    flow._abort_if_unique_id_mismatch.assert_called_once()


async def test_options_flow_updates_device_selection(hass) -> None:
    """The options flow updates the selected devices."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={CONF_DEVICES: ["device_1"]},
    )
    entry.add_to_hass(hass)
    auth = AsyncMock()
    auth.get_resource = AsyncMock(return_value=MockHinen())
    entry.runtime_data = SimpleNamespace(auth=auth)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    with patch.object(hass.config_entries, "async_schedule_reload"):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_DEVICES: ["device_1"]}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_DEVICES] == ["device_1"]


@pytest.mark.parametrize(
    "options",
    [{}, {CONF_DEVICES: []}, {CONF_DEVICES: ["removed_device"]}],
)
async def test_options_flow_defaults_to_all_devices(hass, options) -> None:
    """Missing or stale options preselect all account devices."""
    entry = MockConfigEntry(domain=DOMAIN, options=options)
    entry.add_to_hass(hass)
    devices = [
        SimpleNamespace(id="device_1", device_name="Device 1", serial_number="SN1"),
        SimpleNamespace(id="device_2", device_name="Device 2", serial_number="SN2"),
    ]
    auth = AsyncMock()
    auth.get_resource = AsyncMock(return_value=MockHinen(devices=devices))
    entry.runtime_data = SimpleNamespace(auth=auth)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert result["data_schema"]({})[CONF_DEVICES] == ["device_1", "device_2"]


async def _async_empty():
    """Return an empty async iterator."""
    if False:
        yield None


async def _async_raise(error: Exception):
    """Raise an error from an async iterator."""
    raise error
    yield None

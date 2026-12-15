"""Config flow for Hinen integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from hinen_open_api import HinenOpen, HinenPublic
from hinen_open_api.exceptions import ForbiddenError, HinenAPIError
from homeassistant.components.application_credentials import (
    ClientCredential,
    async_import_client_credential,
)
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_ACCESS_TOKEN,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_TOKEN,
)
from homeassistant.core import callback
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    CountrySelector,
    CountrySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from . import application_credentials
from .auth_config import HinenImplementation
from .const import (
    ATTR_ACCOUNT_ID,
    ATTR_AUTH_LANGUAGE,
    ATTR_REGION_CODE,
    CONF_DEVICES,
    DEFAULT_HINEN_LANGUAGE,
    DOMAIN,
    FEEDBACK_URL_TEMPLATE,
    HA_LANGUAGE_TO_HINEN,
    HOST,
    LOGGER,
    SUPPORTED_LANGUAGES,
)

OAUTH_CREDENTIAL_NAME = "Hinen Power"
CONF_USE_EXISTING_CREDENTIAL = "use_existing_credential"


class OAuth2FlowHandler(
    config_entry_oauth2_flow.AbstractOAuth2FlowHandler, domain=DOMAIN
):
    """Config flow to handle hinen OAuth2 authentication."""

    _data: dict[str, Any] = {}
    _title: str = ""
    _device_options: list[SelectOptionDict] = []

    DOMAIN = DOMAIN
    VERSION = 2

    _hinen_open: HinenOpen | None = None
    _language: str | None = None
    _region_code: str | None = None
    _existing_implementations: dict[
        str, config_entry_oauth2_flow.AbstractOAuth2Implementation
    ]

    def __init__(self) -> None:
        """Initialize the OAuth2 flow handler."""
        super().__init__()
        self._existing_implementations = {}

    @property
    def logger(self) -> logging.Logger:
        """Return logger."""
        return logging.getLogger(__name__)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,  # pylint: disable=unused-argument
    ) -> HinenOptionsFlow:
        """Return the options flow."""
        return HinenOptionsFlow()

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        """Handle a flow start."""
        if user_input is not None:
            self._language = user_input[ATTR_AUTH_LANGUAGE]
            self._region_code = user_input[ATTR_REGION_CODE]
            if CONF_CLIENT_ID in user_input:
                await self._async_create_credential(user_input)
                return await self.async_step_auth()
            if (
                user_input.get(CONF_USE_EXISTING_CREDENTIAL, True)
                and self._existing_implementations
            ):
                self.flow_impl = next(iter(self._existing_implementations.values()))
                return await self.async_step_auth()
            return await self.async_step_credentials()

        try:
            country_codes = await self._get_country_list()
        except HinenAPIError as err:
            LOGGER.error("Failed to fetch country list: %s", err)
            return self.async_abort(reason="failed_to_fetch_countries")

        self._existing_implementations = (
            await self._async_get_existing_implementations()
        )
        language = HA_LANGUAGE_TO_HINEN.get(
            self.hass.config.language, DEFAULT_HINEN_LANGUAGE
        )
        apply_url = FEEDBACK_URL_TEMPLATE.format(language)
        fields: dict[Any, Any] = {
            vol.Required(ATTR_AUTH_LANGUAGE): vol.In(dict(SUPPORTED_LANGUAGES)),
            vol.Required(ATTR_REGION_CODE): CountrySelector(
                CountrySelectorConfig(countries=country_codes)
            ),
        }
        if self._existing_implementations:
            fields[vol.Required(CONF_USE_EXISTING_CREDENTIAL, default=True)] = (
                BooleanSelector()
            )
        else:
            fields[vol.Required(CONF_CLIENT_ID)] = str
            fields[vol.Required(CONF_CLIENT_SECRET)] = str

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(fields),
            description_placeholders={"apply_url": apply_url},
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect new application credentials."""
        if user_input is not None:
            await self._async_create_credential(user_input)
            return await self.async_step_auth()

        return self.async_show_form(
            step_id="credentials",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CLIENT_ID): str,
                    vol.Required(CONF_CLIENT_SECRET): str,
                }
            ),
        )

    async def _async_get_existing_implementations(
        self,
    ) -> dict[str, config_entry_oauth2_flow.AbstractOAuth2Implementation]:
        """Return configured OAuth implementations."""
        return await config_entry_oauth2_flow.async_get_implementations(
            self.hass, DOMAIN
        )

    async def _async_create_credential(self, user_input: dict[str, Any]) -> None:
        """Import a new credential and create its OAuth implementation."""
        credential: ClientCredential = ClientCredential(
            user_input[CONF_CLIENT_ID],
            user_input[CONF_CLIENT_SECRET],
            name=OAUTH_CREDENTIAL_NAME,
        )
        await async_import_client_credential(self.hass, DOMAIN, credential, DOMAIN)
        self.flow_impl = await application_credentials.async_get_auth_implementation(
            self.hass, DOMAIN, credential
        )

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the OAuth2 authentication step."""
        if isinstance(self.flow_impl, HinenImplementation):
            self.flow_impl.language = self._language
            self.flow_impl.region_code = self._region_code
        return await super().async_step_auth(user_input)

    async def _get_country_list(self) -> list[str]:
        """Fetch the list of supported country codes."""
        hinen_public = HinenPublic(session=async_get_clientsession(self.hass))
        countries = await hinen_public.get_country_list()
        return [country["code"] for country in countries]

    async def async_step_reauth(
        self,
        entry_data: Mapping[str, Any],  # pylint: disable=unused-argument
    ) -> ConfigFlowResult:
        """Perform reauth upon an API authentication error."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm reauth dialog."""
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_user()

    async def get_resource(self, token: str, host: str) -> HinenOpen:
        """Get Hinen Open resource async."""
        if self._hinen_open is None:
            self._hinen_open = HinenOpen(
                host, session=async_get_clientsession(self.hass)
            )
            await self._hinen_open.set_user_authentication(token)
        return self._hinen_open

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        """Create an entry for the flow, or update existing entry."""
        try:
            hinen_open = await self.get_resource(
                data[CONF_TOKEN][CONF_ACCESS_TOKEN], data[CONF_TOKEN][HOST]
            )
            device_infos = [
                device_info async for device_info in hinen_open.get_device_infos()
            ]
            if not device_infos:
                return self.async_abort(reason="no_device")

        except ForbiddenError as ex:
            error = ex.args[0]
            return self.async_abort(
                reason="access_not_configured",
                description_placeholders={"message": error},
            )
        except Exception as ex:  # noqa: BLE001  pylint: disable=broad-exception-caught
            LOGGER.error("Unknown error occurred: %s", ex.args)
            return self.async_abort(reason="unknown")
        account_id = data.get(CONF_TOKEN, {}).get(ATTR_ACCOUNT_ID)
        if account_id is None:
            LOGGER.error("Missing account_id in OAuth token")
            return self.async_abort(reason="unknown")

        self._title = device_infos[0].device_name
        self._data = data

        await self.async_set_unique_id(str(account_id))
        if self.source != SOURCE_REAUTH:
            self._abort_if_unique_id_configured()

            self._device_options = [
                SelectOptionDict(
                    value=str(device_info.id),
                    label=f"{device_info.device_name} ({device_info.serial_number})",
                )
                for device_info in device_infos
            ]
            return await self.async_step_devices()

        self._abort_if_unique_id_mismatch(
            reason="wrong_account",
            description_placeholders={"title": self._title},
        )

        return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)

    async def async_step_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select the devices to add."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._title,
                data=self._data,
                options={CONF_DEVICES: user_input[CONF_DEVICES]},
            )

        return self.async_show_form(
            step_id="devices",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICES): vol.All(
                        SelectSelector(
                            SelectSelectorConfig(
                                options=self._device_options, multiple=True
                            )
                        ),
                        vol.Length(min=1),
                    )
                }
            ),
        )


class HinenOptionsFlow(OptionsFlowWithReload):
    """Options flow for device selection."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the selected devices."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        try:
            resource = await self.config_entry.runtime_data.auth.get_resource()
            device_infos = [
                device_info async for device_info in resource.get_device_infos()
            ]
        except Exception as err:  # noqa: BLE001  pylint: disable=broad-exception-caught
            LOGGER.error("Failed to fetch devices for options flow: %s", err)
            return self.async_abort(reason="no_device")

        if not device_infos:
            return self.async_abort(reason="no_device")

        device_ids = [str(device_info.id) for device_info in device_infos]
        selected = [
            device_id
            for device_id in self.config_entry.options.get(CONF_DEVICES, device_ids)
            if device_id in device_ids
        ]
        if not selected:
            selected = device_ids

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICES, default=selected): vol.All(
                        SelectSelector(
                            SelectSelectorConfig(
                                options=[
                                    SelectOptionDict(
                                        value=str(device_info.id),
                                        label=(
                                            f"{device_info.device_name} "
                                            f"({device_info.serial_number})"
                                        ),
                                    )
                                    for device_info in device_infos
                                ],
                                multiple=True,
                            )
                        ),
                        vol.Length(min=1),
                    )
                }
            ),
        )

from __future__ import annotations

import asyncio
import logging

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BridgeAuthFailed, BridgeRefusedName, OpenFirenetClient
from .const import (
    CONF_EXTERNAL_TEMP_SENSOR,
    CONF_MULTIAIR,
    CONF_OTA_PASSWORD,
    CONF_SCHEDULE_ENTITY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# The bridge's password (firmware 6.0), only when its owner set one.
PASSWORD_SELECTOR = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))

STEP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            int, vol.Range(min=10, max=300)
        ),
    }
)


class OpenFirenetConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return OpenFirenetOptionsFlow()

    async def _check_host(self, host: str, password: str | None = None) -> str | None:
        """Ask the bridge at this address whether it answers: None when it does, else the key of the error."""
        client = OpenFirenetClient(host, async_get_clientsession(self.hass), password or None)
        try:
            async with asyncio.timeout(8):
                if not await client.async_validate():
                    return "invalid_response"
        except BridgeRefusedName:
            return "name_refused"
        except BridgeAuthFailed as err:
            return "invalid_auth" if err.retry_after is None else "too_many_attempts"
        except asyncio.TimeoutError:
            return "cannot_connect"
        except aiohttp.ClientError:
            return "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected error during config flow")
            return "unknown"
        finally:
            await client.close()
        return None

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip().rstrip("/")
            password = user_input.get(CONF_PASSWORD) or None
            error = await self._check_host(host, password)
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(host)
                self._abort_if_unique_id_configured()
                data = {CONF_HOST: host, CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL]}
                if password:
                    data[CONF_PASSWORD] = password
                return self.async_create_entry(title=f"Open Firenet ({host})", data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_SCHEMA,
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        """Change the address of a bridge already added (menu "Reconfigure"), for instance after the router gave
        it another IP address. The entry and its entities are kept: only the address and the title change."""
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip().rstrip("/")
            others = [e for e in self.hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id]
            if any(e.unique_id == host or e.data.get(CONF_HOST) == host for e in others):
                return self.async_abort(reason="already_configured")
            # A password left empty keeps the one already saved.
            password = user_input.get(CONF_PASSWORD) or entry.data.get(CONF_PASSWORD)
            error = await self._check_host(host, password)
            if error:
                errors["base"] = error
            else:
                data = {**entry.data, CONF_HOST: host}
                if password:
                    data[CONF_PASSWORD] = password
                self.hass.config_entries.async_update_entry(
                    entry,
                    data=data,
                    title=f"Open Firenet ({host})",
                    unique_id=host,
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=(user_input or entry.data)[CONF_HOST]): str,
                    vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data) -> ConfigFlowResult:
        """The bridge refused the saved password, or asks for one since its owner set it."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input.get(CONF_PASSWORD) or None
            error = await self._check_host(entry.data[CONF_HOST], password)
            if error:
                errors["base"] = error
            else:
                data = {k: v for k, v in entry.data.items() if k != CONF_PASSWORD}
                if password:
                    data[CONF_PASSWORD] = password
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )


class OpenFirenetOptionsFlow(OptionsFlow):
    """Options: an optional Home Assistant temperature sensor for the climate entity's current temperature, and
    an optional Home Assistant schedule that the "copy" button sends to the stove, and whether the stove has
    MultiAir when its model is not one known to have it."""

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self.config_entry.options.get(CONF_EXTERNAL_TEMP_SENSOR)
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_EXTERNAL_TEMP_SENSOR,
                    description={"suggested_value": current},
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
                ),
                vol.Optional(
                    CONF_SCHEDULE_ENTITY,
                    description={"suggested_value": self.config_entry.options.get(CONF_SCHEDULE_ENTITY)},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="schedule")),
                vol.Optional(
                    CONF_MULTIAIR, default=self.config_entry.options.get(CONF_MULTIAIR, False)
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_OTA_PASSWORD,
                    description={"suggested_value": self.config_entry.options.get(CONF_OTA_PASSWORD)},
                ): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

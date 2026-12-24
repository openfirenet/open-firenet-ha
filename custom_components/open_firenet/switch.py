from __future__ import annotations

from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.components.switch import (
    SwitchEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, get_model_name
from .coordinator import OpenFirenetCoordinator
from .update import ready_for_install


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OpenFirenetCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        OpenFirenetPowerSwitch(coordinator, entry),
        InstallAfterShutdownSwitch(coordinator, entry),
        OpenFirenetScheduleSwitch(coordinator, entry),
        OpenFirenetFrostProtectionSwitch(coordinator, entry),
        OpenFirenetEcoModeSwitch(coordinator, entry),
    ])


class InstallAfterShutdownSwitch(CoordinatorEntity, SwitchEntity, RestoreEntity):
    """Queue only the release selected by the user. Never issue a stove command."""

    _attr_has_entity_name = True
    _attr_translation_key = "install_after_shutdown"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock-check-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_switch_install_after_shutdown"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}}
        self._update_id = f"{entry.entry_id}_update_firmware"
        self._pending: str | None = None

    @property
    def is_on(self):
        return self._pending is not None

    @property
    def extra_state_attributes(self):
        return {"pending_version": self._pending}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state == "on":
            self._pending = last.attributes.get("pending_version")

    def _update_state(self):
        entity_id = er.async_get(self.hass).async_get_entity_id("update", DOMAIN, self._update_id)
        return self.hass.states.get(entity_id) if entity_id else None

    async def async_turn_on(self, **kwargs):
        update = self._update_state()
        if not update or update.state != "on" or update.attributes.get("in_progress"):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_pending_release")
        self._pending = update.attributes["latest_version"]
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self._pending = None
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self):
        if self._pending and ready_for_install(self.coordinator, queued=True):
            update = self._update_state()
            # Until GitHub answers, the update entity reports "off" without a release URL.
            if update and update.state in ("on", "off") and update.attributes.get("release_url"):
                version, self._pending = self._pending, None
                if (update.state == "on" and update.attributes.get("latest_version") == version
                        and not update.attributes.get("in_progress")):
                    self.hass.async_create_task(self._install(update.entity_id, version))
        super()._handle_coordinator_update()

    async def _install(self, entity_id, version):
        # update.install only accepts a version for integrations offering arbitrary releases.
        # Pin the expected release locally while the service dispatches the request.
        self.coordinator.scheduled_firmware_version = version
        try:
            await self.hass.services.async_call(
                "update", "install", {"entity_id": entity_id}, blocking=True
            )
        except HomeAssistantError as err:
            persistent_notification.async_create(self.hass, str(err), title=f"Open Firenet · {version}")
        finally:
            self.coordinator.scheduled_firmware_version = None


class OpenFirenetPowerSwitch(
    CoordinatorEntity[OpenFirenetCoordinator], SwitchEntity
):
    """Switches the stove on or off, as the thermostat does; an entity of its own for cards and automations (issue #81)."""

    _attr_has_entity_name = True
    _attr_name = "Power"
    _attr_translation_key = "power"
    _attr_icon = "mdi:power"

    def __init__(self, coordinator: OpenFirenetCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_switch_power"

    @property
    def device_info(self) -> dict:
        device = self.coordinator.data.get("device", {})
        stove = self.coordinator.data.get("stove", {})
        model_name = stove.get("model_name") or get_model_name(stove.get("model"))
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": device.get("name", "Open Firenet"),
            "manufacturer": "Open Firenet",
            "model": f"RIKA {model_name}",
            "sw_version": f"Firmware v{device.get('version', '2.0.0')} (MB {stove.get('mainboard_version') or '?'})",
            "configuration_url": f"http://{self.coordinator.host}",
        }

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.get("controls", {}).get("on"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(on=False)


class OpenFirenetScheduleSwitch(
    CoordinatorEntity[OpenFirenetCoordinator], SwitchEntity
):
    """Switch to toggle the weekly heating schedule on or off."""

    _attr_has_entity_name = True
    _attr_name = "Heating Schedule"
    _attr_translation_key = "heating_schedule"
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: OpenFirenetCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_switch_heating_schedule"

    @property
    def device_info(self) -> dict:
        device = self.coordinator.data.get("device", {})
        stove = self.coordinator.data.get("stove", {})
        model_name = stove.get("model_name") or get_model_name(stove.get("model"))
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": device.get("name", "Open Firenet"),
            "manufacturer": "Open Firenet",
            "model": f"RIKA {model_name}",
            "sw_version": f"Firmware v{device.get('version', '2.0.0')} (MB {stove.get('mainboard_version') or '?'})",
            "configuration_url": f"http://{self.coordinator.host}",
        }

    @property
    def is_on(self) -> bool:
        controls = self.coordinator.data.get("controls", {})
        return bool(
            controls.get(
                "heating_times_active", controls.get("heatingTimesActive", False)
            )
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(heatingTimesActive=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(heatingTimesActive=False)


class OpenFirenetFrostProtectionSwitch(
    CoordinatorEntity[OpenFirenetCoordinator], SwitchEntity
):
    """Switch to toggle frost protection mode on or off."""

    _attr_has_entity_name = True
    _attr_name = "Frost Protection"
    _attr_translation_key = "frost_protection"
    _attr_icon = "mdi:snowflake"

    def __init__(self, coordinator: OpenFirenetCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_switch_frost_protection"

    @property
    def device_info(self) -> dict:
        device = self.coordinator.data.get("device", {})
        stove = self.coordinator.data.get("stove", {})
        model_name = stove.get("model_name") or get_model_name(stove.get("model"))
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": device.get("name", "Open Firenet"),
            "manufacturer": "Open Firenet",
            "model": f"RIKA {model_name}",
            "sw_version": f"Firmware v{device.get('version', '2.0.0')} (MB {stove.get('mainboard_version') or '?'})",
            "configuration_url": f"http://{self.coordinator.host}",
        }

    @property
    def is_on(self) -> bool:
        controls = self.coordinator.data.get("controls", {})
        c_pos = self.coordinator.data.get("controls_pos", [])
        if "frost_protection_active" in controls:
            return bool(controls["frost_protection_active"])
        if "frostProtectionActive" in controls:
            return bool(controls["frostProtectionActive"])
        if len(c_pos) > 29:
            return bool(c_pos[29])
        return False

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(frostProtectionActive=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(frostProtectionActive=False)


class OpenFirenetEcoModeSwitch(
    CoordinatorEntity[OpenFirenetCoordinator], SwitchEntity
):
    """Switch for the eco mode of the stove, offered by the stove only when it says the mode is possible."""

    _attr_has_entity_name = True
    _attr_name = "Eco Mode"
    _attr_translation_key = "eco_mode"
    _attr_icon = "mdi:leaf"

    def __init__(self, coordinator: OpenFirenetCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_switch_eco_mode"

    @property
    def device_info(self) -> dict:
        device = self.coordinator.data.get("device", {})
        stove = self.coordinator.data.get("stove", {})
        model_name = stove.get("model_name") or get_model_name(stove.get("model"))
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": device.get("name", "Open Firenet"),
            "manufacturer": "Open Firenet",
            "model": f"RIKA {model_name}",
            "sw_version": f"Firmware v{device.get('version', '2.0.0')} (MB {stove.get('mainboard_version') or '?'})",
            "configuration_url": f"http://{self.coordinator.host}",
        }

    @property
    def available(self) -> bool:
        # Not available while the stove does not allow the eco mode, unless it is currently on (so it can be turned off).
        controls = self.coordinator.data.get("controls", {})
        return super().available and (self.is_on or bool(controls.get("eco_mode_possible", False)))

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.get("controls", {}).get("eco_mode", False))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(ecoMode=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_controls(ecoMode=False)

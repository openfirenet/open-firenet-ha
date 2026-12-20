from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, get_model_name
from .coordinator import OpenFirenetCoordinator


@dataclass(frozen=True, kw_only=True)
class OpenFirenetBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], bool | None]
    optional: bool = False
    offered_fn: Callable[[dict[str, Any]], bool] | None = None
    available_fn: Callable[[dict[str, Any]], bool] | None = None


def _hopper_enabled(data: dict[str, Any]) -> bool:
    return data.get("sensors", {}).get("hopper_enabled") is True


def _hopper_valid(data: dict[str, Any]) -> bool:
    sensors = data.get("sensors", {})
    return sensors.get("hopper_enabled") is True and sensors.get("hopper_valid") is True


BINARY_SENSOR_TYPES: tuple[OpenFirenetBinarySensorDescription, ...] = (
    OpenFirenetBinarySensorDescription(
        key="connected",
        name="Connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda data: data.get("device", {}).get("connected", False),
    ),
    OpenFirenetBinarySensorDescription(
        key="burning",
        name="Combustion Active",
        icon="mdi:fire",
        value_fn=lambda data: data.get("stove", {}).get("is_burning", False),
    ),
    OpenFirenetBinarySensorDescription(
        key="problem",
        name="Stove Error",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda data: data.get("stove", {}).get("has_error", False),
    ),
    OpenFirenetBinarySensorDescription(
        key="hopper_lid",
        name="Pellet Hopper Lid",
        device_class=BinarySensorDeviceClass.DOOR,
        icon="mdi:tray-arrow-up",
        value_fn=lambda data: (
            data.get("raw_sensors", {}).get("hopperLidClosed") == 0
            if "hopperLidClosed" in data.get("raw_sensors", {})
            else bool(data.get("stove", {}).get("state_mask", 0) & 2)
        ),
    ),
    # The stove's external request input, the contact a room thermostat or an interlock is wired to (issue #163).
    # Bridges from 5.3 send it as sensors.external_request; older ones only in raw_sensors. Unknown when absent.
    OpenFirenetBinarySensorDescription(
        key="external_request",
        name="External Request",
        icon="mdi:electric-switch",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: (
            data["sensors"]["external_request"]
            if data.get("sensors", {}).get("external_request") is not None
            else (
                bool(data["raw_sensors"]["externalRequest"])
                if "externalRequest" in data.get("raw_sensors", {})
                else None
            )
        ),
    ),
    OpenFirenetBinarySensorDescription(
        key="hopper_low_level",
        name="Low Pellet Level",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:alert",
        optional=True,
        offered_fn=_hopper_enabled,
        available_fn=_hopper_valid,
        value_fn=lambda data: _hopper_valid(data)
        and data.get("sensors", {}).get("hopper_low_level") is True,
    ),
    OpenFirenetBinarySensorDescription(
        key="eco_mode_possible",
        name="Eco Mode Possible",
        icon="mdi:leaf",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: bool(data.get("controls", {}).get("eco_mode_possible", False)),
    ),
)


# On while schedule times were changed in Home Assistant and not sent to the stove yet (see schedule.py).
# Diagnostic and not configuration: Home Assistant does not accept a binary sensor in the configuration category.
SCHEDULE_PENDING = OpenFirenetBinarySensorDescription(
    key="schedule_pending",
    name="Schedule changes pending",
    icon="mdi:calendar-alert",
    entity_category=EntityCategory.DIAGNOSTIC,
    entity_registry_enabled_default=False,
    value_fn=lambda data: False,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OpenFirenetCoordinator = hass.data[DOMAIN][entry.entry_id]
    registry = er.async_get(hass)

    def _offered(description: OpenFirenetBinarySensorDescription) -> bool:
        if not description.optional:
            return True
        if description.offered_fn is not None and description.offered_fn(coordinator.data):
            return True
        unique_id = f"{entry.entry_id}_{description.key}"
        return registry.async_get_entity_id("binary_sensor", DOMAIN, unique_id) is not None

    def _descriptions():
        yield from BINARY_SENSOR_TYPES
        for value in coordinator.extension_values.values():
            if value.binary is not True:
                continue
            yield OpenFirenetBinarySensorDescription(
                key=value.key,
                name=value.name,
                device_class=BinarySensorDeviceClass.PROBLEM if value.kind == "binary_alert" else None,
                optional=True,
                offered_fn=value.enabled,
                available_fn=value.available,
                value_fn=value.read,
            )

    offered = [description for description in _descriptions() if _offered(description)]
    async_add_entities(
        [OpenFirenetBinarySensor(coordinator, entry, description) for description in offered]
        + [OpenFirenetSchedulePendingSensor(coordinator, entry, SCHEDULE_PENDING)]
    )
    added_keys = {description.key for description in offered}

    @callback
    def _add_new_optional_entities() -> None:
        new_descriptions = [
            description
            for description in _descriptions()
            if description.key not in added_keys and _offered(description)
        ]
        if new_descriptions:
            added_keys.update(description.key for description in new_descriptions)
            async_add_entities(
                [OpenFirenetBinarySensor(coordinator, entry, description) for description in new_descriptions]
            )

    entry.async_on_unload(coordinator.async_add_listener(_add_new_optional_entities))


class OpenFirenetBinarySensor(
    CoordinatorEntity[OpenFirenetCoordinator], BinarySensorEntity
):
    entity_description: OpenFirenetBinarySensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OpenFirenetCoordinator,
        entry: ConfigEntry,
        description: OpenFirenetBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._entry = entry
        self._attr_translation_key = None if description.key.startswith("extension_") else description.key
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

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
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def available(self) -> bool:
        description = self.entity_description
        return super().available and (
            description.available_fn is None or description.available_fn(self.coordinator.data)
        )


class OpenFirenetSchedulePendingSensor(OpenFirenetBinarySensor):
    @property
    def is_on(self) -> bool:
        return self.coordinator.schedule_has_pending

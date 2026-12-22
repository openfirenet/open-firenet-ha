from __future__ import annotations

import logging
import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC

from .binary_sensor import BINARY_SENSOR_TYPES, SCHEDULE_PENDING
from .const import CONF_MULTIAIR, DEFAULT_SCAN_INTERVAL, DOMAIN, get_model_name, is_multiair_supported
from .coordinator import OpenFirenetCoordinator
from .extensions import extension_unique_ids
from .schedule import DAYS as SCHEDULE_DAYS
from .sensor import SENSOR_TYPES

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.FAN,
    Platform.TIME,
    Platform.BUTTON,
    Platform.UPDATE,
]


@callback
def _cleanup_orphaned_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    multiair: bool,
    slots_per_day: int = 2,
    extensions_schema: dict | None = None,
) -> None:
    """Remove orphaned entities from older integration versions.

    Isolation guarantees:
    - Only queries entities registered under this specific entry.entry_id
    - Explicitly verifies reg_entry.platform == DOMAIN ('open_firenet')
    - Only removes entities whose unique_id is not in valid V2 unique_ids
    """
    valid_unique_ids = {
        f"{entry.entry_id}_climate",
        f"{entry.entry_id}_switch_power",
        f"{entry.entry_id}_switch_install_after_shutdown",
        f"{entry.entry_id}_switch_heating_schedule",
        f"{entry.entry_id}_switch_frost_protection",
        f"{entry.entry_id}_switch_eco_mode",
        f"{entry.entry_id}_number_heating_power",
        f"{entry.entry_id}_number_setback_temperature",
        f"{entry.entry_id}_number_frost_protection_temperature",
        f"{entry.entry_id}_number_bake_target_temperature",
        f"{entry.entry_id}_number_room_temperature_offset",
        f"{entry.entry_id}_number_thermostat_power_level",
        *(f"{entry.entry_id}_{desc.key}" for desc in BINARY_SENSOR_TYPES),
        *(f"{entry.entry_id}_sensor_{desc.key}" for desc in SENSOR_TYPES),
        # The heating schedule: its pending indicator, its buttons and its 28 times. They were missing here, so each
        # start removed them from the registry and created them again.
        f"{entry.entry_id}_{SCHEDULE_PENDING.key}",
        f"{entry.entry_id}_update_firmware",
        *(f"{entry.entry_id}_button_{key}" for key in ("schedule_copy", "schedule_send", "schedule_discard")),
        *(
            f"{entry.entry_id}_time_schedule_{day}_{slot}_{edge}"
            for day in SCHEDULE_DAYS
            for slot in range(1, slots_per_day + 1)
            for edge in ("start", "end")
        ),
    }
    # The MultiAir entities only exist for an equipped stove (issue #33): for any other, the ones an earlier
    # version created are removed here.
    if multiair:
        valid_unique_ids |= {
            f"{entry.entry_id}_number_multiair_1_area",
            f"{entry.entry_id}_number_multiair_2_area",
            f"{entry.entry_id}_fan_multiair_1",
            f"{entry.entry_id}_fan_multiair_2",
        }
    if extensions_schema:
        valid_unique_ids |= extension_unique_ids(entry.entry_id, extensions_schema)

    entity_reg = er.async_get(hass)
    entries = er.async_entries_for_config_entry(entity_reg, entry.entry_id)

    removed_count = 0
    for reg_entry in entries:
        # Strict isolation check: must match our domain and config entry
        if reg_entry.platform != DOMAIN or reg_entry.config_entry_id != entry.entry_id:
            continue

        if reg_entry.unique_id not in valid_unique_ids:
            _LOGGER.info(
                "Removing orphaned Open Firenet entity: %s (unique_id: %s)",
                reg_entry.entity_id,
                reg_entry.unique_id,
            )
            entity_reg.async_remove(reg_entry.entity_id)
            removed_count += 1

    if removed_count:
        _LOGGER.info("Cleaned up %d orphaned Open Firenet entities", removed_count)

    # If uptime was given a '_2' suffix due to legacy conflict, restore clean entity_id
    uptime_uid = f"{entry.entry_id}_sensor_uptime_seconds"
    uptime_entity_id = entity_reg.async_get_entity_id(Platform.SENSOR, DOMAIN, uptime_uid)
    if uptime_entity_id and uptime_entity_id.endswith("_2"):
        clean_id = uptime_entity_id[:-2]
        if not entity_reg.async_is_registered(clean_id):
            entity_reg.async_update_entity(uptime_entity_id, new_entity_id=clean_id)
            _LOGGER.info("Restored clean entity ID %s (was %s)", clean_id, uptime_entity_id)

    # Migrate generic entity_ids (e.g. switch.salon_open_firenet, fan.salon_open_firenet_2) to descriptive names
    id_migrations = [
        (Platform.SWITCH, f"{entry.entry_id}_switch_heating_schedule", "heating_schedule"),
        (Platform.SWITCH, f"{entry.entry_id}_switch_frost_protection", "frost_protection"),
        (Platform.FAN, f"{entry.entry_id}_fan_multiair_1", "multiair_1"),
        (Platform.FAN, f"{entry.entry_id}_fan_multiair_2", "multiair_2"),
    ]
    for platform, uid, suffix in id_migrations:
        current_id = entity_reg.async_get_entity_id(platform, DOMAIN, uid)
        if current_id and (current_id.endswith("_firenet") or current_id.endswith("_firenet_2")):
            base = current_id[:-2] if current_id.endswith("_2") else current_id
            target_id = f"{base}_{suffix}"
            if not entity_reg.async_is_registered(target_id):
                entity_reg.async_update_entity(current_id, new_entity_id=target_id)
                _LOGGER.info("Updated generic entity ID %s -> %s", current_id, target_id)


_NON_HEX = re.compile(r"[^0-9A-Fa-f]")


def _bridge_mac(data: dict) -> str | None:
    """The bridge's MAC address, as a Home Assistant device connection.

    Device connections are what Home Assistant shows in the device information, and what integrations use to
    recognise the same hardware (a router, a DHCP or network scanner integration on versions that match devices
    across config entries).

    Bridge firmware 4.x reports it as `device.mac`; older payloads may carry `status.mac` instead. A missing,
    malformed or all-zero value is ignored: it would create a connection that links unrelated devices.
    """
    device = data.get("device")
    mac = device.get("mac") if isinstance(device, dict) else None
    if not mac:
        status = data.get("status")
        mac = status.get("mac") if isinstance(status, dict) else None
    if not isinstance(mac, str):
        return None
    compact = _NON_HEX.sub("", mac)
    if len(compact) != 12 or compact in {"0" * 12, "f" * 12}:
        return None
    return ":".join(compact[i : i + 2] for i in range(0, 12, 2)).lower()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = OpenFirenetCoordinator(
        hass,
        host=entry.data[CONF_HOST],
        scan_interval=entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        password=entry.data.get(CONF_PASSWORD) or None,
    )
    await coordinator.async_config_entry_first_refresh()

    # Automatically purge orphaned entities from earlier versions
    _cleanup_orphaned_entities(
        hass,
        entry,
        is_multiair_supported(coordinator.data, entry.options.get(CONF_MULTIAIR, False)),
        coordinator.data.get("schedule_slots_per_day", 2),
        coordinator.extensions_schema,
    )

    # Ensure device registry reflects current stove model and versions
    device_reg = dr.async_get(hass)
    device = coordinator.data.get("device", {})
    stove = coordinator.data.get("stove", {})
    model_name = stove.get("model_name") or get_model_name(stove.get("model"))
    mac = _bridge_mac(coordinator.data)
    device_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        connections={(CONNECTION_NETWORK_MAC, mac)} if mac else set(),
        name=device.get("name", "Open Firenet"),
        manufacturer="Open Firenet",
        model=f"RIKA {model_name}",
        sw_version=f"Firmware v{device.get('version', '2.0.0')} (MB {stove.get('mainboard_version') or '?'})",
        configuration_url=f"http://{coordinator.host}",
    )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload so the climate entity picks up (or drops) the external temperature sensor."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        coordinator: OpenFirenetCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator._client.close()
        return True
    return False

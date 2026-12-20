"""Tests for dynamic bridge extension discovery (/api/extensions + /api/state)."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.open_firenet.const import DOMAIN

PELLET_SCHEMA = {
    "i2c": {"ready": True, "sda": 2, "scl": 4},
    "extensions": [
        {
            "id": "pellet_level",
            "name": "Pellet Level Sensor",
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "config_fields": [],
            "values": [
                {
                    "key": "distance_cm",
                    "label": "Distance",
                    "unit": "cm",
                    "kind": "distance",
                    "is_binary": False,
                    "valid": True,
                    "value": 41.8,
                },
                {
                    "key": "level_percent",
                    "label": "Level",
                    "unit": "%",
                    "kind": "percent",
                    "is_binary": False,
                    "valid": True,
                    "value": 44.13,
                },
                {
                    "key": "remaining_kg",
                    "label": "Remaining",
                    "unit": "kg",
                    "kind": "mass",
                    "is_binary": False,
                    "valid": True,
                    "value": 17.65,
                },
                {
                    "key": "low",
                    "label": "Low Alert",
                    "unit": "",
                    "kind": "binary_alert",
                    "is_binary": True,
                    "valid": True,
                    "value": False,
                },
            ],
        }
    ],
}


async def _setup(hass, bridge):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: bridge.host, CONF_SCAN_INTERVAL: 300},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity_id(hass, entry, platform, suffix):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{suffix}")


async def test_pellet_schema_creates_three_sensors_and_one_binary_sensor(hass, bridge):
    bridge.extensions = PELLET_SCHEMA
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "values": {
                "distance_cm": 40.86,
                "level_percent": 44.13,
                "remaining_kg": 17.65,
                "low": False,
            },
        }
    }
    entry = await _setup(hass, bridge)

    dist = hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm"))
    assert dist is not None
    assert dist.state == "40.86"
    assert dist.attributes.get("unit_of_measurement") == "cm"
    assert dist.attributes.get("device_class") == "distance"
    assert dist.attributes.get("state_class") == "measurement"

    pct = hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_level_percent"))
    assert pct is not None
    assert pct.state == "44.13"
    assert pct.attributes.get("unit_of_measurement") == "%"
    assert pct.attributes.get("device_class") is None
    assert pct.attributes.get("state_class") == "measurement"

    kg = hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_remaining_kg"))
    assert kg is not None
    assert kg.state == "17.65"
    assert kg.attributes.get("unit_of_measurement") == "kg"
    assert kg.attributes.get("device_class") == "weight"
    assert kg.attributes.get("state_class") == "measurement"

    low = hass.states.get(_entity_id(hass, entry, "binary_sensor", "ext_bin_pellet_level_low"))
    assert low is not None
    assert low.state == "off"
    assert low.attributes.get("device_class") == "problem"


async def test_extension_disabled_with_empty_values_creates_unavailable_entities(hass, bridge):
    bridge.extensions = PELLET_SCHEMA
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": False,
            "running": False,
            "healthy": True,
            "fault": False,
            "status": "stopped",
            "values": {},
        }
    }
    entry = await _setup(hass, bridge)

    for suffix in ("ext_pellet_level_distance_cm", "ext_pellet_level_level_percent", "ext_pellet_level_remaining_kg"):
        state = hass.states.get(_entity_id(hass, entry, "sensor", suffix))
        assert state is not None
        assert state.state == "unavailable"

    low = hass.states.get(_entity_id(hass, entry, "binary_sensor", "ext_bin_pellet_level_low"))
    assert low is not None
    assert low.state == "unavailable"


async def test_extension_fault_or_null_or_missing_is_unavailable(hass, bridge):
    bridge.extensions = PELLET_SCHEMA
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": True,
            "status": "sensor timeout",
            "values": {
                "distance_cm": 40.0,
                "level_percent": 45.0,
                "remaining_kg": 18.0,
                "low": False,
            },
        }
    }
    entry = await _setup(hass, bridge)
    coordinator = hass.data[DOMAIN][entry.entry_id]

    assert hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm")).state == "unavailable"
    assert hass.states.get(_entity_id(hass, entry, "binary_sensor", "ext_bin_pellet_level_low")).state == "unavailable"

    # Fault cleared, but one value is null -> only that value is unavailable, others recover.
    bridge.state["extensions"]["pellet_level"]["fault"] = False
    bridge.state["extensions"]["pellet_level"]["values"]["distance_cm"] = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm")).state == "unavailable"
    assert hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_level_percent")).state == "45.0"

    # Extension absent from /api/state -> unavailable.
    bridge.state.pop("extensions", None)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(_entity_id(hass, entry, "sensor", "ext_pellet_level_level_percent")).state == "unavailable"


async def test_extensions_404_on_older_firmware_loads_normally(hass, bridge):
    bridge.extensions = None  # FakeBridge answers 404
    entry = await _setup(hass, bridge)

    assert _entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm") is None
    assert hass.states.get(_entity_id(hass, entry, "sensor", "sensor_room_temperature")) is not None


async def test_new_extension_added_on_later_refresh(hass, bridge):
    bridge.extensions = PELLET_SCHEMA
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "values": {"distance_cm": 40.0, "level_percent": 45.0, "remaining_kg": 18.0, "low": False},
        }
    }
    entry = await _setup(hass, bridge)
    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert _entity_id(hass, entry, "sensor", "ext_ambient_temp_c") is None

    # Firmware update / new extension appears in /api/state -> triggers schema re-fetch and entity creation.
    bridge.extensions = {
        "i2c": {"ready": True, "sda": 2, "scl": 4},
        "extensions": PELLET_SCHEMA["extensions"]
        + [
            {
                "id": "ambient",
                "name": "Ambient",
                "enabled": True,
                "running": True,
                "healthy": True,
                "fault": False,
                "status": "ok",
                "values": [
                    {
                        "key": "temp_c",
                        "label": "Temperature",
                        "unit": "°C",
                        "kind": "temperature",
                        "is_binary": False,
                    }
                ],
            }
        ],
    }
    bridge.state["extensions"]["ambient"] = {
        "enabled": True,
        "running": True,
        "healthy": True,
        "fault": False,
        "status": "ok",
        "values": {"temp_c": 22.5},
    }
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    temp = hass.states.get(_entity_id(hass, entry, "sensor", "ext_ambient_temp_c"))
    assert temp is not None
    assert temp.state == "22.5"
    assert temp.attributes.get("unit_of_measurement") == "°C"
    assert temp.attributes.get("device_class") == "temperature"


async def test_extensions_error_503_or_403_does_not_fail_update(hass, bridge):
    bridge.extensions_error = (503, {"ok": False, "error": "stove_not_ready", "message": "not ready"})
    entry = await _setup(hass, bridge)

    assert hass.states.get(_entity_id(hass, entry, "sensor", "sensor_room_temperature")).state == "20.0"
    assert _entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm") is None

    # 403 refused host on /api/extensions also does not fail the normal /api/state update.
    bridge.extensions_error = (403, {"ok": False, "refused": "host", "host": "bad", "ip": "1.2.3.4"})
    coordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(_entity_id(hass, entry, "sensor", "sensor_room_temperature")).state == "20.0"
    assert _entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm") is None


async def test_unknown_extension_does_not_loop_schema_fetches(hass, bridge):
    bridge.extensions = PELLET_SCHEMA
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "values": {"distance_cm": 40.0, "level_percent": 45.0, "remaining_kg": 18.0, "low": False},
        }
    }
    entry = await _setup(hass, bridge)
    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert bridge.extensions_gets == 1

    # Unknown extension "ghost" with key "x" appears -> exactly one schema fetch.
    bridge.state["extensions"]["ghost"] = {
        "enabled": True,
        "running": True,
        "healthy": True,
        "fault": False,
        "status": "ok",
        "values": {"x": 1},
    }
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert bridge.extensions_gets == 2

    # A new unknown key "y" appears on "ghost" -> triggers exactly one more fetch.
    bridge.state["extensions"]["ghost"]["values"]["y"] = 2
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert bridge.extensions_gets == 3


async def test_extension_entities_survive_orphan_cleanup_on_reload(hass, bridge):
    bridge.extensions = PELLET_SCHEMA
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "values": {"distance_cm": 40.0, "level_percent": 45.0, "remaining_kg": 18.0, "low": False},
        }
    }
    entry = await _setup(hass, bridge)
    reg = er.async_get(hass)
    before_ids = {
        e.entity_id: e.unique_id
        for e in er.async_entries_for_config_entry(reg, entry.entry_id)
        if "_ext_" in e.unique_id
    }
    assert len(before_ids) == 4

    # Reloading runs _cleanup_orphaned_entities(); extension entities must stay registered.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    after_ids = {
        e.entity_id: e.unique_id
        for e in er.async_entries_for_config_entry(reg, entry.entry_id)
        if "_ext_" in e.unique_id
    }
    assert after_ids == before_ids


async def test_known_pellet_uses_translation_keys_unknown_uses_firmware_label(hass, bridge):
    bridge.extensions = {
        "i2c": {"sda": 2, "scl": 4},
        "extensions": [
            *PELLET_SCHEMA["extensions"],
            {
                "id": "custom_ext",
                "name": "Custom Module",
                "enabled": True,
                "running": True,
                "healthy": True,
                "fault": False,
                "status": "ok",
                "values": [
                    {"key": "raw", "label": "Raw Value", "unit": "", "kind": "generic", "is_binary": False},
                ],
            },
        ],
    }
    bridge.state["extensions"] = {
        "pellet_level": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "values": {"distance_cm": 40.0, "level_percent": 45.0, "remaining_kg": 18.0, "low": False},
        },
        "custom_ext": {
            "enabled": True,
            "running": True,
            "healthy": True,
            "fault": False,
            "status": "ok",
            "values": {"raw": 7},
        },
    }
    entry = await _setup(hass, bridge)
    reg = er.async_get(hass)

    dist_entry = reg.async_get(_entity_id(hass, entry, "sensor", "ext_pellet_level_distance_cm"))
    low_entry = reg.async_get(_entity_id(hass, entry, "binary_sensor", "ext_bin_pellet_level_low"))
    custom_entry = reg.async_get(_entity_id(hass, entry, "sensor", "ext_custom_ext_raw"))

    assert dist_entry is not None
    assert dist_entry.translation_key == "pellet_level_distance_cm"
    assert low_entry is not None
    assert low_entry.translation_key == "pellet_level_low"
    assert custom_entry is not None
    assert custom_entry.translation_key is None
    assert hass.states.get(custom_entry.entity_id).attributes.get("friendly_name", "").endswith("Custom Module Raw Value")

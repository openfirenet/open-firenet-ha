"""Shared helpers for dynamic bridge extensions discovered from /api/extensions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, get_model_name
from .coordinator import OpenFirenetCoordinator


KNOWN_EXTENSION_TRANSLATION_KEYS: dict[tuple[str, str], str] = {
    ("pellet_level", "distance_cm"): "pellet_level_distance_cm",
    ("pellet_level", "level_percent"): "pellet_level_level_percent",
    ("pellet_level", "remaining_kg"): "pellet_level_remaining_kg",
    ("pellet_level", "low"): "pellet_level_low",
}


def is_binary_extension_value(val_schema: dict[str, Any]) -> bool:
    """Return True when an extension value belongs on the binary_sensor platform."""
    return bool(val_schema.get("is_binary")) or val_schema.get("kind") == "binary_alert"


def extension_unique_id(entry_id: str, ext_id: str, val_schema: dict[str, Any]) -> str:
    """Return the stable unique_id for an extension value entity."""
    val_key = val_schema["key"]
    prefix = "ext_bin" if is_binary_extension_value(val_schema) else "ext"
    return f"{entry_id}_{prefix}_{ext_id}_{val_key}"


def extension_unique_ids(entry_id: str, extensions_schema: dict[str, Any]) -> set[str]:
    """Return all valid unique_ids for the currently known extension schema."""
    ids: set[str] = set()
    for ext_id, ext_schema in extensions_schema.items():
        for val_schema in ext_schema.get("values", []):
            if not isinstance(val_schema, dict):
                continue
            val_key = val_schema.get("key")
            if not isinstance(val_key, str) or not val_key:
                continue
            ids.add(extension_unique_id(entry_id, ext_id, val_schema))
    return ids


def register_extension_platform(
    coordinator: OpenFirenetCoordinator,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    *,
    binary: bool,
    factory: Callable[[dict[str, Any], dict[str, Any]], Any],
) -> None:
    """Create extension entities from schema and add new ones when the schema grows."""
    known: set[tuple[str, str]] = set()

    def _discover() -> None:
        new_entities = []
        for ext_id, ext_schema in coordinator.extensions_schema.items():
            for val_schema in ext_schema.get("values", []):
                if not isinstance(val_schema, dict):
                    continue
                val_key = val_schema.get("key")
                if not isinstance(val_key, str) or not val_key:
                    continue
                if is_binary_extension_value(val_schema) != binary:
                    continue
                pair = (ext_id, val_key)
                if pair not in known:
                    known.add(pair)
                    new_entities.append(factory(ext_schema, val_schema))
        if new_entities:
            async_add_entities(new_entities)

    _discover()
    entry.async_on_unload(coordinator.async_add_listener(_discover))


class OpenFirenetExtensionEntity(CoordinatorEntity[OpenFirenetCoordinator]):
    """Base entity for a single value exposed by a bridge extension."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OpenFirenetCoordinator,
        entry: ConfigEntry,
        ext_schema: dict[str, Any],
        val_schema: dict[str, Any],
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._ext_id: str = ext_schema["id"]
        self._val_key: str = val_schema["key"]

        translation_key = KNOWN_EXTENSION_TRANSLATION_KEYS.get((self._ext_id, self._val_key))
        if translation_key is not None:
            # Known modules use integration translations; unknown modules fall back to firmware labels.
            self._attr_translation_key = translation_key
        else:
            ext_name = ext_schema.get("name") or self._ext_id
            val_label = val_schema.get("label") or self._val_key
            self._attr_name = f"{ext_name} {val_label}"

    @property
    def device_info(self) -> dict[str, Any]:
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

    def _raw_value(self) -> Any:
        ext = (self.coordinator.data or {}).get("extensions", {}).get(self._ext_id)
        if not isinstance(ext, dict):
            return None
        values = ext.get("values")
        if not isinstance(values, dict):
            return None
        return values.get(self._val_key)

    @property
    def available(self) -> bool:
        ext = (self.coordinator.data or {}).get("extensions", {}).get(self._ext_id)
        if not isinstance(ext, dict):
            return False
        if not (
            ext.get("enabled")
            and ext.get("running")
            and ext.get("healthy")
            and not ext.get("fault")
        ):
            return False
        return self._raw_value() is not None

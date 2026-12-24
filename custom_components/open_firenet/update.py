"""Firmware update of the bridge: tells when a newer firmware is published on GitHub, and installs it on request.

Home Assistant downloads the firmware, checks its signature and its SHA-256, then sends it to the bridge with the
wireless update protocol (see ota.py). The bridge must be able to open a TCP connection back to Home Assistant."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import aiohttp
from homeassistant.components.update import UpdateDeviceClass, UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_OTA_PASSWORD, DOMAIN, get_model_name
from .coordinator import OpenFirenetCoordinator
from .ota import OtaError, download_verified_firmware, push_firmware

_LOGGER = logging.getLogger(__name__)

FIRMWARE_REPO = "openfirenet/open-firenet"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{FIRMWARE_REPO}/releases/latest"

# GitHub allows 60 anonymous requests an hour per address: a check every few hours is plenty.
SCAN_INTERVAL = timedelta(hours=6)

# After the transfer the bridge restarts: wait a moment, then ask it until it answers with the new version.
RESTART_GRACE = 5  # seconds
RESTART_POLL = 3  # seconds
RESTART_TRIES = 30


async def async_fetch_latest_release(hass: HomeAssistant) -> dict | None:
    """The latest published release (never a draft or a pre-release), or None when GitHub cannot be reached."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(15):
            async with session.get(LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json"}) as resp:
                if resp.status != 200:
                    _LOGGER.debug("GitHub answered %s to the firmware release check", resp.status)
                    return None
                data = await resp.json()
    except (asyncio.TimeoutError, aiohttp.ClientError, ValueError) as err:
        _LOGGER.debug("Firmware release check failed: %s", err)
        return None
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        return None
    return {
        "version": tag.removeprefix("v"),
        "assets": {
            str(a.get("name")): a.get("browser_download_url")
            for a in data.get("assets") or []
            if a.get("name") and a.get("browser_download_url")
        },
        "url": data.get("html_url") or f"https://github.com/{FIRMWARE_REPO}/releases/tag/{tag}",
        "notes": data.get("body") or "",
    }


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OpenFirenetCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OpenFirenetFirmwareUpdate(coordinator, entry)], update_before_add=True)



def _psram_build_supported(device: dict) -> bool:
    """Whether the bridge's PSRAM suits the PSRAM build: octal PSRAM of 8 or 16 MB.

    Quad PSRAM (2 MB chips) cannot be used by that build, so those bridges keep the standard one. The bridge says so
    in `psram_build_supported`; without that field, the size of its PSRAM decides.
    """
    supported = device.get("psram_build_supported")
    if isinstance(supported, bool):
        return supported
    size = device.get("hardware_psram_size") or 0
    return device.get("hardware_psram") is True and isinstance(size, int) and size >= 8 * 1024 * 1024


def ready_for_install(coordinator: OpenFirenetCoordinator, *, queued: bool) -> bool:
    """Require a confirmed stove connection only for unattended updates."""
    if not coordinator.last_update_success:
        return False
    data = coordinator.data or {}
    stove = data.get("stove") or {}
    if not queued:
        return stove.get("state") == "off" and not stove.get("is_burning")
    return (
        data.get("device", {}).get("connected") is True
        and stove.get("state") == "off"
        and stove.get("is_burning") is False
        and data.get("controls", {}).get("on") is False
    )


class OpenFirenetFirmwareUpdate(CoordinatorEntity[OpenFirenetCoordinator], UpdateEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS | UpdateEntityFeature.RELEASE_NOTES
    )

    @property
    def should_poll(self) -> bool:
        """Override CoordinatorEntity's no-poll property for the separate GitHub check."""
        return True

    def __init__(self, coordinator: OpenFirenetCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_update_firmware"
        self._release: dict | None = None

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
    def installed_version(self) -> str | None:
        return (self.coordinator.data or {}).get("device", {}).get("version") or None

    @property
    def latest_version(self) -> str | None:
        # Without an answer from GitHub, nothing is claimed: the entity then shows no newer version.
        if self._release is None:
            return self.installed_version
        return self._release["version"]

    @property
    def release_url(self) -> str | None:
        return self._release["url"] if self._release else None

    async def async_release_notes(self) -> str | None:
        return (self._release or {}).get("notes") or None

    async def async_update(self) -> None:
        release = await async_fetch_latest_release(self.hass)
        if release is not None:
            self._release = release

    async def async_install(self, version: str | None, backup: bool, **kwargs) -> None:
        release = self._release
        scheduled = self.coordinator.scheduled_firmware_version
        version = scheduled or version
        if self.in_progress:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="update_in_progress")
        if release is None or not release.get("assets") or (version and version != release["version"]):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="update_assets_missing")
        data = self.coordinator.data or {}
        device = data.get("device") or {}

        # The bridge restarts: only install while the stove is off, as the bridge's own page does. A stove in standby
        # is switched on and can ignite at any time.
        if not ready_for_install(self.coordinator, queued=scheduled is not None):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="update_stove_running")
        # The bridge password (firmware 6.0) is also its update password; the option is for an update password alone.
        password = self._entry.options.get(CONF_OTA_PASSWORD) or self._entry.data.get(CONF_PASSWORD) or None
        if device.get("ota_password_set") and not password:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="update_password_required")

        variant = str(device.get("firmware_variant") or "standard").strip().lower()
        if variant != "psram" and _psram_build_supported(device):
            variant = "psram"
        self._attr_in_progress = True
        self._attr_update_percentage = None
        self.async_write_ha_state()
        try:
            firmware = await download_verified_firmware(
                async_get_clientsession(self.hass), release["assets"], variant=variant
            )
            slot = device.get("ota_slot_bytes") or 0
            if slot and len(firmware) > slot:
                raise OtaError("update_slot_too_small", firmware=str(len(firmware)), slot=str(slot))

            def _progress(percent: int) -> None:
                self._attr_update_percentage = percent
                self.async_write_ha_state()

            # The stove could have restarted while the signed image was downloading.
            await self.coordinator.async_refresh()
            if not ready_for_install(self.coordinator, queued=scheduled is not None):
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="update_stove_running")
            if self.installed_version != device.get("version"):
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="update_version_changed")
            await push_firmware(self.coordinator.host, firmware, password, _progress)
            await self._wait_for_version(release["version"])
        except OtaError as err:
            _LOGGER.warning("Firmware update of the bridge failed: %s", err.key)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders={k: str(v) for k, v in err.placeholders.items()},
            ) from err
        finally:
            self._attr_in_progress = False
            self._attr_update_percentage = None
            self.async_write_ha_state()

    async def _wait_for_version(self, version: str) -> None:
        """The bridge restarts after the transfer: wait until it answers again with the new version."""
        await asyncio.sleep(RESTART_GRACE)
        for _ in range(RESTART_TRIES):
            await self.coordinator.async_refresh()
            if self.installed_version == version:
                return
            await asyncio.sleep(RESTART_POLL)
        raise OtaError("update_not_confirmed")

"""Test fixtures: a fake Open Firenet bridge that behaves like the ESP firmware.

The real bridge exposes controls in snake_case on GET /api/state, accepts camelCase
commands on POST /api/controls and updates its own model immediately on POST.
"""

from __future__ import annotations

import hashlib
import json
import time

import copy

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.open_firenet.const import DOMAIN

INITIAL_STATE = {
    "device": {
        "name": "Open Firenet",
        "version": "2.1.0",
        "mac": "AA:BB:CC:12:34:56",
        "connected": True,
    },
    "stove": {
        "state": "off",
        "state_code": 0,
        "state_label": "Off",
        "sub_state": 0,
        "is_burning": False,
        "has_error": False,
        "error_code": 0,
        "error_sub": 0,
        "model": 13,
        "model_name": "DOMO",
        "mainboard_version": "1.00",
        "firmware_build": "1",
    },
    "sensors": {
        "room_temperature": 20.0,
        "combustion_temperature": 20.0,
        "board_temperature": 20.0,
        "pellets_total_kg": 0,
        "pellet_hours": 0,
        "service_countdown_kg": 0,
        "fan_speed_rpm": 0,
        "auger_speed_rpm": 0,
    },
    "controls": {
        "on": False,
        "mode": "manual",
        "mode_code": 0,
        "target_temperature": 21.0,
        "power_percent": 70,
        "heating_times_active": False,
        "setback_temperature": 16.0,
        "convection_fan1_active": True,
        "convection_fan1_level": 2,
        "convection_fan1_area": 0,
        "convection_fan2_active": True,
        "convection_fan2_level": 3,
        "convection_fan2_area": 0,
        "frost_protection_active": False,
        "frost_protection_temperature": 5.0,
        "bake_target_temperature": 180,
        "room_temperature_offset": 0.0,
    },
    "controls_pos": [],
    "sensors_pos": [],
}

# camelCase command key -> snake_case key of /api/state "controls"
COMMAND_TO_STATE_KEY = {
    "on": "on",
    "power_percent": "power_percent",
    "convectionFan1Active": "convection_fan1_active",
    "convectionFan1Level": "convection_fan1_level",
    "convectionFan2Active": "convection_fan2_active",
    "convectionFan2Level": "convection_fan2_level",
    "heatingTimesActive": "heating_times_active",
    "frostProtectionActive": "frost_protection_active",
    "convectionFan1Area": "convection_fan1_area",
    "convectionFan2Area": "convection_fan2_area",
    "setback_temperature": "setback_temperature",
    "frostProtectionTemp": "frost_protection_temperature",
    "room_temperature_offset": "room_temperature_offset",
    "bakeTarget": "bake_target_temperature",
    "ecoMode": "eco_mode",
    "thermostat_power_level": "thermostat_power_level",
}


SCHEDULE_KEYS = [f"heatTime{day}{slot}" for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun") for slot in (1, 2)]

# controls_pos of a stove with a schedule: Monday 07:00-12:30 and 14:30-21:01, Tuesday slot 1 06:00-23:30, rest off.
CONTROLS_POS_WITH_SCHEDULE = [0, 0, 2, 70, 200, 180, 0, 7001230, 14302101, 6002330] + [0] * 11 + [1, 160] + [0] * 9


class FakeBridge:
    def __init__(self) -> None:
        self.state = copy.deepcopy(INITIAL_STATE)
        self.posts: list[dict] = []
        self.gets = 0
        self.fail_posts = False
        self.refuse_name = False  # bridge firmware 4.0: 403 when called under a name it does not know
        self.not_ready_posts = 0  # bridge firmware 4.0: number of POSTs answered 503 "stove_not_ready"
        self.max_fan_level = 5  # firmware-side clamp, lets tests prove the device wins
        self.invalid_utf8 = False  # the state carries a byte that is not valid UTF-8
        self.extensions: dict | None = None  # /api/extensions payload, or None for 404 (older firmware)
        self.extensions_gets = 0
        self.extensions_error: tuple[int, dict] | None = None  # optional (status, json) for /api/extensions
        self.password: str | None = None  # bridge firmware 6.0: HTTP Digest password of the page and the API
        self.locked = False  # 429: too many wrong passwords from this address
        self.challenges = 0  # 401 answers sent

    def _refusal(self) -> web.Response:
        return web.json_response(
            {"ok": False, "refused": "host", "host": "stove.example.org", "ip": "192.168.1.93", "error": "refused"},
            status=403,
        )

    async def _get_state(self, request: web.Request) -> web.Response:
        if self.refuse_name:
            return self._refusal()
        self.gets += 1
        if self.invalid_utf8:
            # As a stove on firmware 2.28 made the bridge answer (issue #38): a lone 0xFF byte inside a text.
            body = json.dumps({**self.state, "status": {"ssid": "__BAD__"}}).encode().replace(b"__BAD__", b"\xff")
            return web.Response(body=body, content_type="application/json")
        return web.json_response(self.state)

    async def _post_controls(self, request: web.Request) -> web.Response:
        if self.refuse_name:
            return self._refusal()
        if self.fail_posts:
            return web.Response(status=500)
        if self.not_ready_posts > 0:
            self.not_ready_posts -= 1
            return web.json_response(
                {"ok": False, "error": "stove_not_ready", "message": "not ready"}, status=503, headers={"Retry-After": "0"}
            )
        payload = await request.json()
        self.posts.append(payload)
        for key, value in payload.items():
            if key.startswith("heatTime") and key in SCHEDULE_KEYS:
                # schedule slots live in controls_pos, records 7..20
                self.state["controls_pos"][7 + SCHEDULE_KEYS.index(key)] = value
                continue
            state_key = COMMAND_TO_STATE_KEY.get(key)
            if state_key is None:
                continue
            if state_key.endswith("_level"):
                value = min(int(value), self.max_fan_level)
            self.state["controls"][state_key] = value
        return web.json_response({"ok": True})

    async def _get_extensions(self, request: web.Request) -> web.Response:
        if self.refuse_name:
            return self._refusal()
        self.extensions_gets += 1
        if self.extensions_error is not None:
            status, body = self.extensions_error
            return web.json_response(body, status=status)
        if self.extensions is None:
            return web.Response(status=404)
        return web.json_response(self.extensions)

    # HTTP Digest as the firmware checks it (firenet_web_auth.h): user "admin", realm "Open Firenet", MD5, qop=auth.
    _REALM = "Open Firenet"

    @staticmethod
    def _md5(text: str) -> str:
        return hashlib.md5(text.encode()).hexdigest()

    def _digest_ok(self, request: web.Request) -> bool:
        header = request.headers.get("Authorization", "")
        if not header.startswith("Digest "):
            return False
        params = {}
        for part in header[7:].split(","):
            key, _, value = part.strip().partition("=")
            params[key.lower()] = value.strip('"')
        ha1 = self._md5(f"admin:{self._REALM}:{self.password}")
        ha2 = self._md5(f"{request.method}:{params.get('uri', '')}")
        expected = self._md5(f"{ha1}:{params.get('nonce')}:{params.get('nc')}:{params.get('cnonce')}:auth:{ha2}")
        return params.get("username") == "admin" and params.get("response") == expected

    @web.middleware
    async def _auth(self, request: web.Request, handler):
        if self.password is None:
            return await handler(request)
        if self.locked:
            return web.json_response({"error": "too_many_attempts", "retry_after": 30}, status=429, headers={"Retry-After": "30"})
        if self._digest_ok(request):
            return await handler(request)
        self.challenges += 1
        nonce = self._md5(str(time.time()))
        challenge = f'Digest realm="{self._REALM}", qop="auth", algorithm=MD5, nonce="{nonce}", opaque="x"'
        return web.json_response({"error": "password_required"}, status=401, headers={"WWW-Authenticate": challenge})

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._auth])
        app.router.add_get("/api/state", self._get_state)
        app.router.add_get("/api/extensions", self._get_extensions)
        app.router.add_post("/api/controls", self._post_controls)
        return app


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
async def bridge(socket_enabled):
    fake = FakeBridge()
    server = TestServer(fake.app())
    await server.start_server()
    fake.host = f"{server.host}:{server.port}"
    yield fake
    await server.close()


@pytest.fixture
async def setup_integration(hass, bridge, request):
    if getattr(request, "param", None) == "domo_back":
        bridge.state["stove"]["model_name"] = "DOMO BACK"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: bridge.host, CONF_SCAN_INTERVAL: 300},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

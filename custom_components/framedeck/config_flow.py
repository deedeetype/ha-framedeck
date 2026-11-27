"""Adding a Frame TV: found on the network or typed in, then accepted once on the TV screen."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util.ssl import get_default_no_verify_context

from .art import imaging, museums
from .const import (
    CLIENT_NAME,
    CONF_MAC,
    CONF_MODEL,
    CONF_TOKEN,
    CONF_USE_TLS,
    DEFAULT_FIT,
    DEFAULT_KEEP_SENT,
    DEFAULT_MATTE,
    DEFAULT_ORIENTATION,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_WALL_GAP,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    OPT_DEFAULT_FIT,
    OPT_DEFAULT_MATTE,
    OPT_KEEP_SENT,
    OPT_MIN_QUALITY,
    OPT_MUSEUM_KIND,
    OPT_MUSEUMS,
    OPT_ORIENTATION,
    OPT_SCAN_INTERVAL,
    OPT_WALL_GAP,
)
from .frame.tv import FrameError, FrameTV, TVInfo, Unauthorized, probe

_LOGGER = logging.getLogger(__name__)


def split_host(value: str) -> tuple[str, int | None]:
    """``192.168.1.20``, ``tv.local``, ``192.168.1.20:8002`` or a pasted URL -> (host, port or None)."""
    value = (value or "").strip()
    if "//" not in value:
        value = "//" + value
    try:
        parts = urlsplit(value)
        return (parts.hostname or "").strip(), parts.port
    except ValueError:
        return "", None


def unique_id_of(info: TVInfo) -> str | None:
    if info.mac:
        return format_mac(info.mac)
    return info.device_id


class FrameDeckConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per TV."""

    VERSION = 1

    def __init__(self) -> None:
        self._host = ""
        self._port = 8002
        self._use_tls: bool | None = None
        self._info: TVInfo | None = None
        self._token: str | None = None
        self._pair_task: asyncio.Task[None] | None = None
        self._pair_error: str | None = None
        self._again: str = "user"            # where "try again" leads after a refused pairing

    # ------------------------------------------------------------------------------------------ finding the TV
    async def _probe(self, host: str, port: int | None) -> TVInfo | None:
        """Ask the host what it is. Sets the port and whether it speaks TLS."""
        session = async_get_clientsession(self.hass, verify_ssl=False)
        ctx = get_default_no_verify_context()
        if port in (None, 8001, 8002):
            info = await probe(session, host, timeout=4.0, ssl_context=ctx)
            if info is not None:
                self._port, self._use_tls = info.port, None
            return info
        # an unusual port (a proxy, a test TV): plain first, then TLS
        for tls in (False, True):
            info = await probe(session, host, ports=(port,), tls_ports=(port,) if tls else (), timeout=4.0, ssl_context=ctx)
            if info is not None:
                self._port, self._use_tls = port, tls
                return info
        return None

    async def _identify(self, host: str, port: int | None = None) -> str | None:
        """Probe and remember the TV. Returns an error key, or None when it is a Frame."""
        info = await self._probe(host, port)
        if info is None:
            return "cannot_connect"
        if not info.frame:
            return "not_frame"
        self._host, self._info = host, info
        return None

    # ------------------------------------------------------------------------------------------ typed in
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host, port = split_host(user_input[CONF_HOST])
            error = "invalid_host" if not host else await self._identify(host, port)
            if error:
                errors["base"] = error
            else:
                assert self._info is not None
                await self.async_set_unique_id(unique_id_of(self._info), raise_on_progress=False)
                self._abort_if_unique_id_configured(updates={CONF_HOST: self._host, CONF_PORT: self._port})
                self._again = "user"
                return await self.async_step_pair()
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): selector.TextSelector()}), user_input or {}))

    # ------------------------------------------------------------------------------------------ discovered
    async def _discovered(self, host: str) -> ConfigFlowResult:
        self._async_abort_entries_match({CONF_HOST: host})
        error = await self._identify(host)
        if error:   # not a Samsung TV, or a Samsung TV that is not a Frame: nothing to offer
            return self.async_abort(reason=error)
        assert self._info is not None
        await self.async_set_unique_id(unique_id_of(self._info))
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: self._port})
        self.context["title_placeholders"] = {"name": self._info.name}
        self._again = "confirm"
        return await self.async_step_confirm()

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        return await self._discovered(str(discovery_info.ip_address))

    async def async_step_ssdp(self, discovery_info: SsdpServiceInfo) -> ConfigFlowResult:
        host = urlsplit(discovery_info.ssdp_location or "").hostname
        if not host:
            return self.async_abort(reason="cannot_connect")
        return await self._discovered(host)

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._info is not None
        if user_input is not None:
            return await self.async_step_pair()
        self._set_confirm_only()
        return self.async_show_form(step_id="confirm", description_placeholders={
            "name": self._info.name, "model": self._info.model or "The Frame", "host": self._host})

    # ------------------------------------------------------------------------------------------ pairing
    async def _pair(self) -> None:
        """The TV shows "Allow FrameDeck HA?"; this waits for the answer given with the remote."""
        tv = FrameTV(async_get_clientsession(self.hass, verify_ssl=False), self._host, self._port,
                     client_name=CLIENT_NAME, token=self._token, ssl_context=get_default_no_verify_context(),
                     use_tls=self._use_tls)
        self._pair_error = None
        try:
            await tv.pair()
            self._token = tv.token
        except Unauthorized:
            self._pair_error = "declined"
        except FrameError as err:
            _LOGGER.debug("pairing with %s failed: %s", self._host, err)
            self._pair_error = "asleep" if err.code in ("timeout", "unreachable") else "pair_failed"

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._pair_task is None:
            self._pair_task = self.hass.async_create_task(self._pair(), eager_start=False)
        if not self._pair_task.done():
            return self.async_show_progress(
                step_id="pair", progress_action="waiting_for_tv", progress_task=self._pair_task,
                description_placeholders={"name": self._info.name if self._info else self._host})
        self._pair_task = None
        return self.async_show_progress_done(next_step_id="pair_failed" if self._pair_error else "finish")

    async def async_step_pair_failed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return await self.async_step_pair()
        return self.async_show_form(step_id="pair_failed", errors={"base": self._pair_error or "pair_failed"},
                                    description_placeholders={"name": self._info.name if self._info else self._host})

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._info is not None
        data: dict[str, Any] = {CONF_HOST: self._host, CONF_PORT: self._port, CONF_NAME: self._info.name,
                                CONF_TOKEN: self._token, CONF_MAC: self._info.mac, CONF_MODEL: self._info.model}
        if self._use_tls is not None:
            data[CONF_USE_TLS] = self._use_tls
        if self.source == "reauth":
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data_updates=data)
        if self.source == "reconfigure":
            return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data_updates=data)
        return self.async_create_entry(title=self._info.name, data=data)

    # ------------------------------------------------------------------------------------------ pairing again
    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The TV no longer accepts Home Assistant (removed from its device list, or reset)."""
        self._host, self._port = entry_data[CONF_HOST], entry_data.get(CONF_PORT, 8002)
        self._use_tls = entry_data.get(CONF_USE_TLS)
        self._token = None
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        if user_input is not None:
            session = async_get_clientsession(self.hass, verify_ssl=False)
            self._info = await probe(session, self._host, ports=(self._port,), timeout=4.0,
                                     tls_ports=(self._port,) if (self._use_tls or self._port == 8002) else (),
                                     ssl_context=get_default_no_verify_context())
            if self._info is None:
                return self.async_show_form(step_id="reauth_confirm", errors={"base": "cannot_connect"},
                                            description_placeholders={"name": entry.title})
            self._again = "reauth_confirm"
            return await self.async_step_pair()
        return self.async_show_form(step_id="reauth_confirm", description_placeholders={"name": entry.title})

    # ------------------------------------------------------------------------------------------ new address
    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The TV got another address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host, port = split_host(user_input[CONF_HOST])
            error = "invalid_host" if not host else await self._identify(host, port)
            if not error:
                assert self._info is not None
                if entry.unique_id and unique_id_of(self._info) != entry.unique_id:
                    error = "another_tv"
            if error:
                errors["base"] = error
            else:
                self._token = entry.data.get(CONF_TOKEN)   # the same TV keeps accepting the same token
                return await self.async_step_finish()
        return self.async_show_form(
            step_id="reconfigure", errors=errors, description_placeholders={"name": entry.title},
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): selector.TextSelector()}),
                user_input or {CONF_HOST: entry.data[CONF_HOST]}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> FrameDeckOptionsFlow:
        return FrameDeckOptionsFlow()


def _select(options: list[str], key: str, *, multiple: bool = False) -> selector.SelectSelector:
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=options, translation_key=key, multiple=multiple, mode=selector.SelectSelectorMode.DROPDOWN))


class FrameDeckOptionsFlow(OptionsFlowWithReload):
    """How this TV hangs, and what a picture gets when an automation does not say."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[OPT_DEFAULT_MATTE] = (user_input.get(OPT_DEFAULT_MATTE) or DEFAULT_MATTE).strip().lower()
            user_input[OPT_KEEP_SENT] = int(user_input.get(OPT_KEEP_SENT) or 0)
            user_input[OPT_SCAN_INTERVAL] = int(user_input.get(OPT_SCAN_INTERVAL) or DEFAULT_SCAN_INTERVAL)
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        schema = vol.Schema({
            vol.Required(OPT_ORIENTATION): _select(["landscape", "portrait"], "orientation"),
            vol.Required(OPT_DEFAULT_FIT): _select(list(imaging.FITS), "fit"),
            vol.Optional(OPT_DEFAULT_MATTE): selector.TextSelector(),
            vol.Optional(OPT_MIN_QUALITY): _select(["none", *imaging.QUALITY_ORDER], "min_quality"),
            vol.Required(OPT_KEEP_SENT): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0, max=500, step=1, mode=selector.NumberSelectorMode.BOX)),
            vol.Required(OPT_MUSEUMS): _select(list(museums.SOURCES), "museums", multiple=True),
            vol.Required(OPT_MUSEUM_KIND): _select(list(museums.KINDS), "museum_kind"),
            vol.Required(OPT_WALL_GAP): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0, max=0.5, step=0.01, mode=selector.NumberSelectorMode.BOX)),
            vol.Required(OPT_SCAN_INTERVAL): selector.NumberSelector(selector.NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL, max=600, step=5, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX)),
        })
        current = {
            OPT_ORIENTATION: o.get(OPT_ORIENTATION, DEFAULT_ORIENTATION),
            OPT_DEFAULT_FIT: o.get(OPT_DEFAULT_FIT, DEFAULT_FIT),
            OPT_DEFAULT_MATTE: o.get(OPT_DEFAULT_MATTE, DEFAULT_MATTE),
            OPT_MIN_QUALITY: o.get(OPT_MIN_QUALITY, "none"),
            OPT_KEEP_SENT: o.get(OPT_KEEP_SENT, DEFAULT_KEEP_SENT),
            OPT_MUSEUMS: o.get(OPT_MUSEUMS, list(museums.SOURCES)),
            OPT_MUSEUM_KIND: o.get(OPT_MUSEUM_KIND, "paintings"),
            OPT_WALL_GAP: o.get(OPT_WALL_GAP, DEFAULT_WALL_GAP),
            OPT_SCAN_INTERVAL: o.get(OPT_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        }
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema, current))

"""Config- und Options-Flow."""
from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector, NumberSelector, NumberSelectorConfig, NumberSelectorMode,
    TextSelector, TextSelectorConfig,
)

from .const import (
    CONF_PASSWORD, CONF_SERVER, CONF_TOKEN, CONF_USERNAME, DEFAULT_DAYS_AHEAD, DEFAULT_DAYS_PAST,
    DEFAULT_FUZZY, DEFAULT_FUZZY_THRESHOLD, DEFAULT_INTERVAL_HOURS, DOMAIN, OPT_DAYS_AHEAD, OPT_DAYS_PAST, OPT_FUZZY, OPT_FUZZY_THRESHOLD,
    OPT_INTERVAL_HOURS, OPT_SOURCES, OPT_USE_PROVIDER_EPG, DEFAULT_SPORTS, OPT_SPORTS, DEFAULT_EVENT_EPG, OPT_EVENT_EPG,
    OPT_PROVIDER_PROXY,
)
from .util import is_proxy_url, is_valid_source
from .xtream import XtreamAuthError, XtreamClient, XtreamError, normalize_server


class XtreamEpgConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(self, server: str, user: str, pw: str, proxy: str = "") -> str | None:
        # Mit Proxy (VPN) pruefen, wenn einer eingestellt ist - VPN-Adressen der Anbieter lehnen die Heim-IP ab
        session = async_create_clientsession(self.hass, auto_cleanup=False, proxy=proxy) if proxy else None
        client = XtreamClient(session or async_get_clientsession(self.hass), server, user, pw)
        try:
            await client.authenticate()
        except XtreamAuthError:
            return "invalid_auth"
        except XtreamError:
            return "cannot_connect"
        except Exception:  # noqa: BLE001
            return "unknown"
        finally:
            if session is not None:
                await session.close()
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input:
            server = normalize_server(user_input[CONF_SERVER])
            err = None if is_valid_source(server) else "invalid_url"
            err = err or await self._validate(server, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            if err:
                errors["base"] = err
            else:
                await self.async_set_unique_id(f"{server}|{user_input[CONF_USERNAME]}".lower())
                self._abort_if_unique_id_configured()
                host = urlparse(server).hostname or server
                return self.async_create_entry(
                    title=f"{user_input[CONF_USERNAME]}@{host}",
                    data={**user_input, CONF_SERVER: server, CONF_TOKEN: secrets.token_urlsafe(24)},
                )
        schema = vol.Schema({
            vol.Required(CONF_SERVER, default=(user_input or {}).get(CONF_SERVER, "http://")): str,
            vol.Required(CONF_USERNAME, default=(user_input or {}).get(CONF_USERNAME, "")): str,
            vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type="password")),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input:
            err = await self._validate(entry.data[CONF_SERVER], entry.data[CONF_USERNAME], user_input[CONF_PASSWORD],
                                       str(entry.options.get(OPT_PROVIDER_PROXY) or ""))
            if err:
                errors["base"] = err
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type="password"))}),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Server, Benutzer oder Passwort aendern (z. B. neue Domain des Anbieters) - ohne Neuinstallation,
        Quellen, Zuordnungen und EPG-URL bleiben erhalten."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input:
            server = normalize_server(user_input[CONF_SERVER])
            password = user_input.get(CONF_PASSWORD) or entry.data[CONF_PASSWORD]
            proxy = str(user_input.get(OPT_PROVIDER_PROXY) or "").strip()
            err = None if is_valid_source(server) else "invalid_url"
            err = err or (None if not proxy or is_proxy_url(proxy) else "invalid_proxy")
            err = err or await self._validate(server, user_input[CONF_USERNAME], password, proxy)
            if err:
                errors["base"] = err
            else:
                uid = f"{server}|{user_input[CONF_USERNAME]}".lower()
                if uid != entry.unique_id:
                    await self.async_set_unique_id(uid)
                    self._abort_if_unique_id_configured()
                # Titel nur anpassen, wenn er noch der automatisch vergebene ist (eigene Namen bleiben)
                auto = f"{entry.data[CONF_USERNAME]}@{urlparse(entry.data[CONF_SERVER]).hostname or entry.data[CONF_SERVER]}"
                host = urlparse(server).hostname or server
                title = f"{user_input[CONF_USERNAME]}@{host}" if entry.title == auto else entry.title
                return self.async_update_reload_and_abort(
                    entry, unique_id=uid, title=title,
                    data_updates={CONF_SERVER: server, CONF_USERNAME: user_input[CONF_USERNAME],
                                  CONF_PASSWORD: password},
                    options={**entry.options, OPT_PROVIDER_PROXY: proxy},
                )
        schema = vol.Schema({
            vol.Required(CONF_SERVER, default=entry.data[CONF_SERVER]): str,
            vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): str,
            vol.Optional(CONF_PASSWORD): TextSelector(TextSelectorConfig(type="password")),
            # suggested_value statt default: HA laesst geleerte Felder weg, ein default setzte den alten Wert wieder ein
            vol.Optional(OPT_PROVIDER_PROXY, description={"suggested_value": entry.options.get(OPT_PROVIDER_PROXY, "")}):
                TextSelector(),
        })
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return XtreamEpgOptionsFlow()


class XtreamEpgOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        # Quellen werden im Panel "IPTV Hub" verwaltet (Reihenfolge, an/aus, hinzufuegen).
        # Alte Schluessel bleiben erhalten, damit die einmalige Uebernahme nicht verloren geht.
        errors: dict[str, str] = {}
        if user_input is not None:
            proxy = str(user_input.get(OPT_PROVIDER_PROXY) or "").strip()
            if proxy and not is_proxy_url(proxy):
                errors[OPT_PROVIDER_PROXY] = "invalid_proxy"
            else:
                keep = {k: v for k, v in self.config_entry.options.items() if k in (OPT_SOURCES, OPT_USE_PROVIDER_EPG)}
                return self.async_create_entry(data={**keep, **user_input, OPT_PROVIDER_PROXY: proxy})
        o = self.config_entry.options

        def num(lo: float, hi: float, step: float = 1) -> NumberSelector:
            return NumberSelector(NumberSelectorConfig(min=lo, max=hi, step=step, mode=NumberSelectorMode.BOX))

        schema = vol.Schema({
            vol.Required(OPT_INTERVAL_HOURS, default=o.get(OPT_INTERVAL_HOURS, DEFAULT_INTERVAL_HOURS)): num(1, 72),
            vol.Required(OPT_DAYS_PAST, default=o.get(OPT_DAYS_PAST, DEFAULT_DAYS_PAST)): num(0, 7),
            vol.Required(OPT_DAYS_AHEAD, default=o.get(OPT_DAYS_AHEAD, DEFAULT_DAYS_AHEAD)): num(1, 14),
            vol.Required(OPT_FUZZY, default=o.get(OPT_FUZZY, DEFAULT_FUZZY)): BooleanSelector(),
            vol.Required(OPT_FUZZY_THRESHOLD, default=o.get(OPT_FUZZY_THRESHOLD, DEFAULT_FUZZY_THRESHOLD)): num(0.8, 1.0, 0.01),
            vol.Required(OPT_SPORTS, default=o.get(OPT_SPORTS, DEFAULT_SPORTS)): BooleanSelector(),
            vol.Required(OPT_EVENT_EPG, default=o.get(OPT_EVENT_EPG, DEFAULT_EVENT_EPG)): BooleanSelector(),
            # suggested_value statt default: HA laesst geleerte Felder weg, ein default setzte den alten Wert wieder ein
            vol.Optional(OPT_PROVIDER_PROXY, description={"suggested_value": o.get(OPT_PROVIDER_PROXY, "")}):
                TextSelector(),
        })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)

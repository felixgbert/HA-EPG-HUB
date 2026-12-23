"""Constants for Xtream IPTV Hub."""
from __future__ import annotations

DOMAIN = "xtream_epg"

CONF_SERVER = "server"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_TOKEN = "token"

OPT_INTERVAL_HOURS = "interval_hours"
OPT_DAYS_PAST = "days_past"
OPT_DAYS_AHEAD = "days_ahead"
OPT_USE_PROVIDER_EPG = "use_provider_epg"
OPT_FUZZY = "fuzzy"
OPT_FUZZY_THRESHOLD = "fuzzy_threshold"
OPT_SOURCES = "sources"
OPT_SPORTS = "sports_enrich"
OPT_EVENT_EPG = "event_epg"
OPT_PROVIDER_PROXY = "provider_proxy"  # HTTP-Proxy (z. B. VPN-Container) fuer alle Verbindungen zum Anbieter

DEFAULT_INTERVAL_HOURS = 12
DEFAULT_DAYS_PAST = 1
DEFAULT_DAYS_AHEAD = 7
DEFAULT_USE_PROVIDER_EPG = True
DEFAULT_FUZZY = True
DEFAULT_FUZZY_THRESHOLD = 0.90
DEFAULT_EVENT_EPG = True  # EPG fuer Events/PPV aus dem Kanalnamen erzeugen ("Fri 18 Dec 14:50 CET")
DEFAULT_SPORTS = True  # Sport-Titel um Paarungen ergaenzen (Spielplaene von ESPN, nur Liga + Monat)

# Reihenfolge = Prioritaet (oben = hoechste). Zeilen mit # werden ignoriert.
# Lokale Dateien nur aus /config/xtream_epg/local/ (z.B. /config/xtream_epg/local/mein_epg.xml).
# HINWEIS: URLs externer Anbieter aendern sich gelegentlich - bitte pruefen!
DEFAULT_SOURCES = """\
https://epgshare01.online/epgshare01/epg_ripper_DE1.xml.gz
https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz
# https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz
# https://epgshare01.online/epgshare01/epg_ripper_ALL_SOURCES1.xml.gz
"""

HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (HomeAssistant XtreamEPGHub/1.0)"}

# Dispatcher-Signal fuer Status-/Fortschrittsaenderungen (Panel); .format(entry_id)
SIGNAL_STATUS = "xtream_epg_status_{}"
PANEL_URL_PATH = "xtream-epg"
PANEL_COMPONENT = "xtream-epg-panel"

"""Die reinen Logik-Module (matcher, consensus, xmltv, engine, util) ohne Home Assistant importierbar machen."""
import pathlib
import sys
import types

PKG = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "xtream_epg"
if "xtream_epg" not in sys.modules:
    mod = types.ModuleType("xtream_epg")
    mod.__path__ = [str(PKG)]  # Paket ohne __init__.py auszufuehren (das importiert homeassistant)
    sys.modules["xtream_epg"] = mod

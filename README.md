# Xtream EPG Hub (Home Assistant / HACS)

Liest deine Xtream-Playlist(s) (Server, Benutzername, Passwort), gleicht **alle Live-Kanäle** mit beliebig vielen XMLTV-Quellen ab
und stellt daraus **eine einzige EPG-URL** bereit. Die Kanal-IDs im erzeugten EPG sind die `epg_channel_id`s deines Providers –
dein IPTV-Player ordnet dadurch automatisch zu, ohne manuelles Mapping.

## Installation
1. HACS → ⋮ → *Benutzerdefinierte Repositories* → URL dieses Repos, Kategorie **Integration**.
2. Integration installieren, Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Xtream EPG Hub* → Server-URL, Benutzername, Passwort.
4. Nach dem ersten Lauf (je nach Quellen einige Minuten) findest du die Adresse im Panel **EPG Hub** (Seitenleiste) oder in den **Attributen** des Sensors „EPG-Stand“, z. B.
   `http://homeassistant.local:8123/api/xtream_epg/<geheimer-token>/epg.xml` (auch `epg.xml.gz`). Diese URL im IPTV-Player als EPG eintragen.

## Panel „EPG Hub“ in der Seitenleiste
Nach der Einrichtung erscheint links im Menü **EPG Hub** (nur für Administratoren). Dort siehst du:
* **Live-Status** des aktuellen Laufs mit Fortschrittsbalken (Kanalliste → Download je Quelle mit MB → Indexieren → Zuordnen → EPG bauen), letzte/nächste Aktualisierung, Fehler, Button **Jetzt aktualisieren**.
* **Kennzahlen**: Kanäle, Kategorien, EPG-Kanäle, mit EPG / Treffer ohne Programme / kein Treffer, Mehrfachtreffer, Abdeckung, Anzahl Programme, Quellen OK.
* **Quellen** (in Prioritätsreihenfolge): Status (OK / Cache / fehlgeschlagen inkl. Fehler), Kanäle in der Quelle, zugeordnete Kanäle, genutzte Programme; Verteilung nach Methode.
* **Alle Kategorien und Kanäle** des Anbieters mit Suche und Filtern. Pro Kanal: Treffer ja/nein, aus welcher Quelle und mit welcher Methode, Programmanzahl, Mehrfachtreffer (mehrere Quellen bzw. mehrere passende IDs in einer Quelle). Ein Klick auf einen Kanal zeigt alle Treffer im Detail.
* Die **EPG-URL** zum Kopieren.

Nach einem Update auf diese Version einmal **Jetzt aktualisieren** drücken, damit der Report die Kanaldetails enthält.

## So funktioniert die Zuordnung (pro Kanal, in dieser Reihenfolge)
1. **Manuelle Zuordnung** (Service `xtream_epg.set_override`) – hat immer Vorrang.
2. **ID-Match**: `epg_channel_id` des Providers == Kanal-ID in einer Quelle.
3. **Namens-Match**: normalisierter Name (ohne `DE:`/`|DE|`-Präfix, ohne HD/FHD/4K/RAW…, Umlaute/Sonderzeichen vereinheitlicht). Bei mehreren Ländern wird anhand Präfix/ID-Endung (`.de`) gewählt.
4. **Unscharfer Match** (nur wenn nichts anderes gefunden wurde): Ähnlichkeit ≥ Schwellwert (Standard 0.90) **und** identische Ziffern (damit „Sky Sport 1“ nie auf „Sky Sport 2“ matcht).

Mehrere Quellen werden **zusammengeführt**: Die Quelle mit höchster Priorität liefert zuerst, Folgequellen füllen nur **Lücken** (kein Überlappen).
Kanäle ohne `epg_channel_id` bekommen die ID der gefundenen Quelle; alle Namensvarianten stehen als `<display-name>` im EPG (für Player, die per Name matchen).

## Einstellungen (Konfigurieren-Button der Integration)
Aktualisierungsintervall, Tage zurück/voraus, Provider-EPG an/aus, Fuzzy-Matching, **Quellenliste** (eine URL pro Zeile, oben = höchste Priorität,
`#` = auskommentiert, lokale Dateien nur aus `/config/xtream_epg/local/` (z. B. `/config/xtream_epg/local/mein_epg.xml`); `.xml` und `.xml.gz` werden unterstützt).

## Diagnose
* Sensor **EPG-Abdeckung** (%) mit Attributen: Anzahl gematcht, Methoden, Quellen, Beispiel-Kanäle ohne Treffer.
* Vollständiger Report: `/config/xtream_epg/<entry_id>_report.json` (alle unzugeordneten Kanäle).
* Unzugeordnete Kanäle fixen: Service `xtream_epg.set_override` (`provider_key` = EPG-ID oder Name, `source_channel_id` = ID aus einer Quelle), dann `xtream_epg.refresh`.

## Sicherheit
**Geschützt / abgesichert**
* Zugangsdaten stehen nie in Logs, Fehlermeldungen, Sensoren, Reports oder Diagnose-Downloads (zentrale Schwärzung, getestet inkl. Tracebacks).
* Das Passwort geht nur an *deinen* Provider: Weiterleitungen auf andere Hosts, auf `file://` oder von https auf http werden bei Anfragen mit Zugangsdaten blockiert.
* EPG-URL: 192-Bit-Zufallstoken, zeitkonstanter Vergleich, feste Dateinamen (kein Path-Traversal), `no-store`/`nosniff`-Header. Token erneuern: Service `xtream_epg.rotate_token`.
* Das Token landet nicht in der Recorder-Datenbank (nur als nicht aufgezeichnetes Attribut).
* XML wird mit `defusedxml` gelesen (Entity-/XXE-Angriffe blockiert); Limits: 1 GiB Download, 3 GiB entpackt, 256 MB Playlist-JSON.
* Quellen nur `http(s)`; lokale Dateien nur aus `/config/xtream_epg/local/` (Symlinks aufgelöst).
* Beim Entfernen der Integration werden EPG, Cache, Report und Kanalliste gelöscht.

**Bleibt (systembedingt)**
* Das Xtream-Protokoll übergibt Benutzername/Passwort in der URL. Bei `http://` ist das im Netz **lesbar** – nutze `https://`, wenn dein Provider es anbietet.
* Home Assistant speichert Zugangsdaten jeder Integration unverschlüsselt in `/config/.storage`. Backups daher verschlüsseln und nicht teilen.
* Die EPG-URL ist per Token, nicht per HA-Login geschützt. Nur im LAN nutzen oder über HTTPS freigeben; URL nicht teilen.
* Programmdaten fremder Quellen werden unverändert durchgereicht (Titel, Beschreibungen, Bild-URLs). Nutze nur Quellen, denen du vertraust.

## Hinweise
* Läuft im Hintergrund; der Raspberry Pi wird beim Bauen kurz stärker belastet (Streaming-Parser, wenig RAM). Intervall nicht zu klein wählen (Standard 12 h).
* Die Standard-Quellen (epgshare01) sind Beispiele – URLs/Verfügbarkeit bitte prüfen und eigene ergänzen.

<p align="center">
  <img src="assets/logo.png" alt="EPG Hub" width="520">
</p>

<p align="center">
  <b>Ein einziges, sauberes EPG für deine Xtream-Playlist – direkt aus Home Assistant.</b><br>
  <a href="https://hacs.xyz"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5?logo=homeassistantcommunitystore&logoColor=white" alt="HACS"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2024.11%2B-18BCF2?logo=homeassistant&logoColor=white" alt="HA">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-1.0.0-blue" alt="Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT"></a>
</p>

---

## ✨ Was macht EPG Hub?

📺 Liest **alle Live-Kanäle** deiner Xtream-Playlist (Server, Benutzername, Passwort),
🔎 sucht jeden Kanal in **jeder** deiner XMLTV-Quellen,
🗳️ entscheidet bei mehreren Treffern **per Mehrheit anhand der echten Programmdaten**
und 🔗 stellt daraus **eine einzige EPG-URL** für deinen IPTV-Player bereit.

Die Kanal-IDs im erzeugten EPG sind die `epg_channel_id`s deines Providers – dein Player ordnet also automatisch zu, ganz ohne manuelles Mapping.

**Highlights**
* 🗳️ Mehrheitsentscheid über bis zu 30 XMLTV-Quellen anhand der tatsächlich laufenden Sendungen – nicht nur nach Namen
* ⚽ Sport-Titel mit echten Paarungen aus öffentlichen Spielplänen, Darts je Partie, Sportart als Kategorie
* 📅 EPG für Event-/PPV-Kanäle direkt aus dem Kanalnamen
* 🧭 Zeigt, wo EPG fehlt, und schlägt getestete freie Quellen vor
* 🛡️ Robust im Dauerbetrieb: Wiederholungen, Cache, Prüfung jeder Datei, letztes gutes EPG bleibt bei Ausfällen erhalten

## 🚀 Installation

1. **HACS** → ⋮ → *Benutzerdefinierte Repositories* → URL dieses Repositorys, Kategorie **Integration**.
2. *Xtream EPG Hub* installieren und Home Assistant **neu starten**.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Xtream EPG Hub* → Server-URL, Benutzername, Passwort.
4. Links in der Seitenleiste erscheint **📺 EPG Hub**. Nach dem ersten Lauf (je nach Quellen ein paar Minuten) findest du dort die **EPG-URL** zum Kopieren, z. B.
   `http://homeassistant.local:8123/api/xtream_epg/<geheimer-token>/epg.xml` (auch als `epg.xml.gz`).
5. Diese URL im IPTV-Player als EPG eintragen – fertig! 🎉

## 🖥️ Das Panel „EPG Hub“

Nur für Administratoren sichtbar. Oben steht immer der **Live-Status** mit Fortschritt, Phasen und der EPG-URL, darunter vier Tabs:

| Tab | Inhalt |
| --- | --- |
| 🏠 **Übersicht** | **Hinweise** mit Direktsprung (fehlgeschlagener Lauf, Quellen mit Problemen, passende freie Quelle, Konflikte) und die wichtigsten Kennzahlen; alle weiteren unter „Weitere Kennzahlen“ |
| 📡 **Quellen** | Quellen verwalten, Vorschläge für fehlende Länder/Dienste, Verteilung nach Methode und Sicherheit |
| 📺 **Kanäle** | Alle Kategorien und Kanäle mit Suche, Filtern, Detailansicht und manueller Zuordnung |
| 🧪 **Debug** | Debug-Report des letzten Laufs zum Kopieren |

| Bereich | Inhalt |
| --- | --- |
| ⏳ **Live-Fortschritt** | Kanalliste → Download (mit MB) → Spielpläne → Indexieren → Kandidaten → Programme vergleichen → Mehrheitsentscheid → EPG bauen → Komprimieren |
| 📊 **Live-Statistik** | Verstrichene Zeit und geschätzte Restzeit, Quellen x / y (mit Status je Quelle), heruntergeladene MB und MB/s, Schritt i / n, gelesene/geschriebene Sendungen, Kandidaten, Treffer, Dauer je Phase |
| 📊 **Kennzahlen** | Abdeckung, mit EPG, kein Treffer, Konflikte, Sendungen, Quellen OK – plus Kategorien, Mehrfachtreffer, leere Treffer, Events u. v. m. |
| 🗂️ **Quellenverwaltung** | Quellen **hinzufügen**, **entfernen**, **an/aus** schalten und per ▲▼ **umsortieren** (oben = höchste Priorität). Pro Quelle: Status, Kanäle, Zuordnungen, leere Treffer, genutzte Programme |
| ☑️ **Kategorien wählen** | Pro Kategorie (oder alle sichtbaren auf einmal) festlegen, ob sie ins EPG kommt – z. B. nur `DE`/`AT`/`CH`. Ausgeschlossene Kategorien werden nicht gesucht, das macht Läufe schneller und die Abdeckung aussagekräftiger |
| 📋 **Alle Kategorien & Kanäle** | Suche + Filter. Pro Kanal: Treffer ja/nein, Quelle, Methode, Sicherheit (Konsens 2/3, Einzelquelle, Konflikt, Manuell) und die **nächste Sendung** zur schnellen Kontrolle |
| 🔍 **Detailansicht** | Klick auf einen Kanal zeigt **alle Kandidaten aller Quellen** mit ihren nächsten 3 Sendungen und warum sie gewählt oder verworfen wurden (abweichend / leer / doppelt) |
| 💡 **Vorschläge** | Bei Kanälen ohne Treffer: wonach gesucht wurde und die ähnlichsten Kanäle aus allen Quellen – mit einem Klick übernehmen |
| 🧭 **Fehlende Quellen** | Zeigt, für welche Länder/Dienste (z. B. Mexiko, US-Lokalsender, arabischer Sport) die meisten Kanäle ohne EPG sind, und schlägt passende freie XMLTV-Quellen vor – ein Klick fügt sie hinzu. **📋 Kanäle ohne EPG kopieren** liefert alle Kanäle ohne Treffer als Text, nach Kategorie, für die Suche nach weiteren Quellen |
| ✋ **Manuell zuordnen** | „Verwenden“ neben einem Kandidaten oder eine eigene Kanal-ID eintragen – gilt ab dem nächsten Lauf |

## 🧠 So funktioniert die Zuordnung

### 1️⃣ Kandidaten suchen – in jeder Quelle einzeln

* ✋ **Manuell** (Panel oder Dienst `xtream_epg.set_override`) – hat immer Vorrang.
* 🆔 **EPG-ID**: `epg_channel_id` des Providers == Kanal-ID in der Quelle.
* 🔤 **Name**: normalisiert – Qualitäts-Angaben (`LQ`, `ᵁᴴᴰ 3840P`, `60fps`) werden ignoriert, Länder-Präfixe in allen gängigen Schreibweisen (`DE:`, `|DE|`, `[DE]`, `DE ▎`, `┃DE┃`, `4K | DE |`, `VIP DE:` …) **und beliebige Anbieter-Kürzel** (`ABC:`, `XYZ+:`, `A&B:`, `PL VIP:` …), hochgestellte Tags (`ᴿᴬᵂ ⁶⁰ᶠᵖˢ ⱽᴵᴾ`), HD/FHD/4K/1080p, Umlaute, Sonderzeichen; „Sender Germany“ = „Sender (DE)“ = „Sender“. Bis zu 4 passende IDs pro Quelle werden berücksichtigt.
* 🚫 Platzhalter-EPG-IDs des Anbieters (`null`, `none`, `0`, `TS` …) werden ignoriert – ebenso IDs, die der Anbieter für viele völlig verschiedene Sender vergibt.
* 🌍 Steht kein Land im Namen, liefert die Kategorie den Hinweis (`DE| FILME` → `.de` bevorzugt). US-Lokalsender erkennt EPG Hub auch an Bundesstaat und Network (`AZ: FOX 10`, `LA KATC ABC 3`). Steht derselbe Sender in mehreren Länder-Kategorien, gilt für alle Kopien **ein** Land: das Land deiner Home-Assistant-Installation, sonst das häufigste.
* 🗺️ **Quellen ohne Länderkennung** (z. B. reine Namen als IDs) bekommen ihr Land automatisch aus den Sendern, die sie mit anderen Quellen gemeinsam haben.
* 🔤 **Namensvarianten** (`HD+` → `HD`, `Sender AR` → `Sender`) gelten nur als Notlösung: „SPORT1“ landet nie bei „SPORT1+“, solange es SPORT1 selbst gibt. Eine Variante mit Länderkürzel muss aus dieser Region stammen („France 24 AR“ ≠ französisches France 24).
* 📡 Feed-Kennungen werden beachtet: `EAST`/`EU` wird ignoriert, `PACIFIC`/`WEST` darf nur den Pacific-/West-Feed treffen.
* ⏱️ **Timeshift-Kanäle** (`+1`, `+6H`, `+24`) ohne eigenes EPG bekommen das EPG des Hauptsenders, um die Stunden verschoben (Kanal-ID `…+6h`).
* 🔁 Bekannte Umbenennungen von Sendern werden berücksichtigt (alter und neuer Name gelten als gleich).
* 🧾 **Trennzeilen** (`##### SPORT #####`) werden ausgeblendet; **Events/PPV/24-7/Radio** zählen nicht zur Abdeckung, da sie meist kein EPG haben.
* 〰️ **Ähnlicher Name** (pro Quelle, wenn dort nichts Exaktes gefunden wurde): Ähnlichkeit ≥ Schwellwert (Standard 0.90) **und** gleiche Ziffern – „Sport 1“ wird nie zu „Sport 2“.

### 2️⃣ Programme vergleichen

Für jeden Kandidaten werden die Sendungen im Zeitfenster gezählt und die **nächsten 3 Sendungen** gelesen.

* 🕳️ Findet eine Quelle den Kanal, hat aber **kein Programm** → Kandidat wird verworfen („leer“).
* 🪧 Nur **Platzhalter** („No Data“, „SIGN OFF“, „TimeShift 12“) → verworfen.
* 📑 Liefert eine Quelle **dasselbe Programm für mehrere verschiedene Sender** (Füllmaterial) → verworfen, lieber kein als ein falsches EPG.
* 🌐 **Nur EPG aus einem anderen Land** („DE: Sky Sport NFL“ kennt nur die britischen „Sky Sports NFL“) → nicht verwendet, denn Programm und Sprache sind dort meist andere. Ausnahme: Internationale Sender (CNN International, BBC World …), bei denen Quellen aus **mindestens zwei Ländern** dasselbe zeigen. Solche Kanäle stehen im Panel unter dem Filter **„Anderes Land“** und lassen sich bei Bedarf manuell zuordnen.

### 3️⃣ Mehrheitsentscheid 🗳️

Kandidaten, deren nächste Sendungen übereinstimmen (Startzeit ± 5 min und ähnlicher Titel – unterschiedliche Schreibweisen wie „Live BL: FC Bayern München - SV Werder Bremen“ und „Fußball: Bundesliga - FC Bayern München - Werder“ werden über gemeinsame markante Wörter erkannt; Quellen mit falscher Zeitzone, also ±1–2 h versetzt, werden erkannt), zeigen auf denselben Sender.
Die Gruppe mit den **meisten unabhängigen Quellen** gewinnt (gespiegelte Quellen mit gleicher ID und gleichen Daten zählen nur einmal) – sagen 2 Quellen „X“ und 1 Quelle „Y“, wird **X** genommen, auch wenn „Y“ aus der Quelle mit höchster Priorität stammt.
🗳️ **Abstimmen dürfen höchstens 5 Quellen** – die 5 mit höchster Priorität, die den Kanal mit echtem Programm liefern (ungerade Zahl, damit zwei Lager nie gleichauf liegen). Weitere Quellen füllen nur noch Lücken, wenn sie dem Gewinner zustimmen.
Bei Gleichstand (z. B. 2:2:1 bei drei verschiedenen Programmen) gewinnt zuerst die eigene EPG-ID bzw. das passende Land (der **deutsche** Sender in der Sendepause schlägt den gleichnamigen Sender aus **Neuseeland**), dann echtes Programm vor „Sendepause“, dann Methode (ID > Name > Namensvariante > ähnlich), dann die Quelle mit **mehr Programm** (vollständiger EPG statt weniger Einträge) und zuletzt die Quellen-Priorität; das Panel markiert solche Kanäle als **Konflikt**.

### 4️⃣ EPG bauen 🧩

Die gewinnenden Quellen werden **zusammengeführt**: Die Quelle mit höchster Priorität liefert zuerst, die anderen füllen nur **Lücken**.
Alle Namensvarianten landen als `<display-name>` im EPG (für Player, die per Name zuordnen).

### 5️⃣ Sport-Paarungen ⚽🏒🎯

Allgemeine Sporttitel werden mit echten Spielplänen ergänzt:
* **Fußball:** „Liga Spieltag“ → **„Heimteam vs. Gastteam – Liga“** (der alte Titel wandert in den Untertitel)
* **Eishockey:** „Live: Eishockey“ auf einem Einzelspiel-Kanal → **„Live: Heimteam vs. Gastteam – Liga“** (erkannt am Spielort in der Beschreibung); Konferenzen listen alle Spiele im Untertitel
* **Darts:** Eine Session „Darts: WM“ wird in **einzelne Sendungen je Partie** aufgeteilt: 14:45 **„Spieler A vs. Spieler B – Darts WM“**, 15:45 **„Spieler C vs. Spieler D – …“**
* 🏷️ **Sportart:** Jede ergänzte Sendung und jedes Event-EPG bekommt eine `<category>` (Fußball, Eishockey, Darts …) – aus der Liga der API, sonst aus Schlüsselwörtern im Namen

| Quelle | Wettbewerbe |
|---|---|
| [OpenLigaDB](https://www.openligadb.de) (offene Daten, deutsche Teamnamen, bevorzugt) | Deutsche Fußball-Ligen und Pokal, europäische Fußball-Wettbewerbe, deutsche Eishockey-Ligen, Profi-Darts |
| Öffentliche Spielplan-API eines Sportportals | Weitere europäische Fußball-Ligen und Pokale, nordamerikanische Profiligen (Eishockey, Football, Basketball) – und Ersatz, falls OpenLigaDB ausfällt |

Nicht abgedeckt (keine freie Quelle): Eishockey-Oberliga Nord/Süd, Tennis, Handball, Frauen-Fußball. Ergänzt wird nur zur Anstoßzeit – Wiederholungen, Highlights und Magazine bleiben unverändert. Im Kanal-Detail des Panels zeigt **„⚽ Im EPG um Paarungen ergänzt“** die tatsächlich ausgelieferten Titel; der Debug-Report listet je Grund, warum ein Liga-Titel *nicht* ergänzt wurde.

### 6️⃣ Events/PPV: EPG aus dem Kanalnamen 📅

Für Event- und PPV-Kanäle gibt es meist kein Sender-EPG – dafür steht das Event im Namen:
`LIVE | DÄNEMARK - NIEDERLANDE | SPIEL UM PLATZ 5 | Fri 18 Dec 14:50 CET (DE) | 8K EXCLUSIVE | DE: PPV 1`
Daraus wird **„Fußball: Dänemark - Niederlande – FIFA WM“** (Untertitel „Spiel um Platz 5“) von 14:50 bis 17:50 und davor bis zu 48 h **„Demnächst: Fußball: Dänemark - Niederlande – FIFA WM“**. Sportart und Wettbewerb stehen damit **direkt im Titel** – sichtbar in jedem Player.
Erkannt werden u. a. `Fri 18 Dec 14:50 CET`, `Sat Dec 19 7:30PM ET`, `19.12. 18:30` und `2026-12-19 20:30`; Zeitzonen-Kürzel (CET, GMT/BST, ET, PT …) werden umgerechnet, ohne Kürzel gilt die Zeitzone von Home Assistant.
**Woher kommen Sportart und Wettbewerb?** In dieser Reihenfolge:
1. **Spielplan**: Beide Teams werden in den Spielplänen gesucht – als ganze Wörter, unabhängig von Schreibweise und Sprache („Stade Français“ = „Stade Francais Paris“, „Dänemark“ = „Denmark“), bevorzugt zum Termin aus dem Namen, sonst aus den letzten zwei Wochen und dem aktuellen Monat.
2. **Wettbewerb im Namen** („Champions Cup“, „Premier League“, „NBA“ …).
3. **Ein bekanntes Team** im Namen → dessen Sportart.
4. **Schlüsselwörter** (Rugby, Darts, UFC …).

Abgedeckt sind u. a. Fußball (Top-Ligen, 2. Ligen, Pokale, Europapokale, WM/WM-Quali, Nations League, Libertadores, Saudi-Liga …), Rugby (Champions Cup, Challenge Cup, URC, Premiership, Top 14, Six Nations), US-Sport inkl. College Football/Basketball, Eishockey und Darts. Zusätzlich stehen Sportart und Wettbewerb im Untertitel, am Anfang der Beschreibung und als `<category>`.

**Ohne Termin im Namen** wird keine Uhrzeit erfunden:
* Nennt der Name ein eindeutiges Event (Status wie `LIVE`/`NEXT` oder eine Paarung `A - B` / `A vs. B`), wird zuerst der Spielplan nach dieser Paarung durchsucht → echte Anstoßzeit.
* Sonst gibt es für die nächsten 24 h Blöcke mit dem Event-Titel und dem Hinweis **„Sendezeit unbekannt“** (bei `NEXT` als „Demnächst: …“); der nächste Lauf erneuert sie.
* Reine Kanalnamen (`DE: PPV 4`, `DE: BUNDESLIGA REPLAY 1`) und beendete Events (`ENDED | …`) bleiben leer.

Ein vergangener Termin bedeutet, dass der Anbieter den Namen noch nicht aktualisiert hat. Nur für Events **ohne** gefundenes EPG, abschaltbar unter **Konfigurieren**.

## ⚙️ Einstellungen

* **Panel → Quellen**: Liste, Reihenfolge, an/aus. Unterstützt `.xml` und `.xml.gz` per `http(s)` oder lokal aus `/config/xtream_epg/local/`.
* **Integration → Konfigurieren**: Aktualisierungsintervall, Tage zurück/voraus, unscharfe Suche und Schwellwert, Sport-Paarungen an/aus, Event-EPG aus Kanalnamen an/aus.

> 💡 Das Panel schlägt je Land und je Dienst getestete freie XMLTV-Quellen vor – darunter Community-Projekte, Länder-Sammlungen und Quellen für kostenlose Streaming-Sender. Alle Vorschläge wurden an einer echten Liste mit 57.000 Kanälen geprüft: nur Dateien mit echtem, aktuellem Programm. Mehr Quellen = bessere Mehrheitsentscheidungen.
>
> Kein freies EPG gibt es in der Regel für anbietereigene Schleifen- und Event-Kanäle von Streaming-Diensten (nummerierte „Film 1–5“-, „Event 1–9“- oder „Highlights“-Kanäle).
>
> 📡 **US-Lokalsender** werden über das Rufzeichen zugeordnet („Sender 4 (WXYZ) Stadt“ → `WXYZ-DT.us_locals1`). Quellen, in denen Kanal und Sendungen abwechselnd stehen, werden vollständig gelesen.
>
> 🛠️ **Eigene Quelle bauen:** Der [iptv-org/epg](https://github.com/iptv-org/epg)-Grabber (Docker) holt Programme von über 200 Programm-Webseiten und stellt eine `guide.xml` per URL bereit – die URL einfach als Quelle eintragen.

## 🛠️ Dienste

| Dienst | Zweck |
| --- | --- |
| `xtream_epg.refresh` | EPG sofort neu bauen |
| `xtream_epg.set_override` / `clear_override` | Manuelle Zuordnung setzen / löschen (`provider_key` = EPG-ID oder Name, `source_channel_id` = ID aus einer Quelle) |
| `xtream_epg.rotate_token` | Neue geheime EPG-URL erzeugen (alte wird ungültig) |

### Entitäten

| Entität | Inhalt |
| --- | --- |
| 🚦 **EPG-Status** | `Bereit` / `Wird erstellt` / `Fehler` / `Noch nicht erstellt`; Attribute: Phase, Fortschritt, verstrichene und geschätzte Restzeit (s), Fehler, Quellen mit Problemen |
| 🕒 **EPG-Stand** | Zeitpunkt des letzten erfolgreichen Laufs, EPG-URLs in den Attributen |
| 📈 **Abdeckung** / **Sendungen** | Anteil der Kanäle mit EPG, Anzahl Sendungen |
| 🔄 **EPG jetzt aktualisieren** | Button |

Beispiel-Automation – Benachrichtigung, wenn der Lauf fehlschlägt:

```yaml
automation:
  - alias: "EPG Hub: Fehler melden"
    trigger:
      - platform: state
        entity_id: sensor.mein_anbieter_epg_status   # an deine Entität anpassen
        to: "error"
    action:
      - service: notify.notify
        data:
          message: "EPG-Lauf fehlgeschlagen: {{ state_attr(trigger.entity_id, 'error') }}"
```

Schlagen drei Läufe in Folge fehl, erscheint zusätzlich ein Hinweis unter **Einstellungen → Reparaturen**.

## 🛟 Zuverlässigkeit

* ♻️ **Kein Komplett-Download bei jedem Neustart** – ist das EPG noch frisch und mit denselben Einstellungen gebaut, wartet der nächste Lauf auf das Intervall. Sonst startet er erst, wenn Home Assistant vollständig hochgefahren ist.
* 📦 **Unveränderte Quellen werden nicht neu geladen** (ETag/Last-Modified).
* ⚡ **Quellen nur einmal komplett lesen:** Beim Vergleichen der Programme landen nur die Sendungen der Kanäle, die zu deiner Playlist passen, in einer kleinen Arbeitsdatei je Quelle; der EPG-Bau liest dann nur noch diese (ca. 30 % schneller, Ergebnis Byte für Byte identisch). Ist eine Arbeitsdatei unvollständig (Lese-/Schreibfehler, Platte voll), wird für diese Quelle automatisch die Originaldatei genommen. Die Originaldateien bleiben im Cache – nur so funktionieren ETag-Abfragen und neue Kanäle in der Playlist ohne erneuten Download.
* 🔁 **Bis zu 3 Versuche** bei Zeitüberschreitung, Verbindungsabbruch oder HTTP 5xx/429.
* 🧪 **Jede Datei wird geprüft**, bevor sie den Cache ersetzt: Fehlerseiten (HTML, Schutz-/Wartungsseiten), leere Antworten und abgebrochene Downloads werden abgelehnt – die letzte gute Version bleibt.
* 🧷 **Letztes gutes EPG bleibt erhalten**, wenn alle Quellen ausfallen oder ein Lauf keine einzige Sendung ergibt; Sensoren bleiben verfügbar.
* 🧹 Temp-Dateien eines abgebrochenen Laufs (Absturz, Stromausfall) werden beim Start aufgeräumt.
* ✏️ **Neu konfigurieren** (Integration → ⋮): Server, Benutzer oder Passwort ändern, ohne Quellen, Zuordnungen und EPG-URL zu verlieren.

## 🔒 Sicherheit

### ✅ Abgesichert

* 🙈 Zugangsdaten stehen nie in Logs, Fehlermeldungen, Sensoren, Reports, Diagnose-Downloads oder im Panel (zentrale Schwärzung).
* 🎯 Das Passwort geht nur an *deinen* Provider: Weiterleitungen auf andere Hosts, andere Schemata oder von https auf http werden blockiert.
* 🔑 EPG-URL: 192-Bit-Zufallstoken, zeitkonstanter Vergleich, feste Dateinamen, `no-store`/`nosniff`. Das Token landet nicht in der Recorder-Datenbank.
* 🛡️ Panel, alle Panel-Befehle und alle Dienste (`refresh`, `rotate_token`, `set_override`, `clear_override`) nur für **Administratoren**; alle Texte aus fremden Quellen werden escaped angezeigt.
* 🧱 XML wird mit `defusedxml` gelesen (XXE/Entity-Angriffe blockiert); Limits: 1 GiB Download, 3 GiB entpackt, 256 MB Playlist-JSON; ungültige Zeichen werden aus dem Ausgabe-XML entfernt.
* 📁 Lokale Dateien nur aus `/config/xtream_epg/local/` (Symlinks aufgelöst).
* 🧹 Beim Entfernen der Integration werden EPG, Cache, Report und Kanalliste gelöscht.

### ⚠️ Systembedingt

* Das Xtream-Protokoll überträgt Benutzername/Passwort in der URL. Bei `http://` ist das im Netz **lesbar** – nutze `https://`, wenn dein Provider es kann.
* Home Assistant speichert Zugangsdaten unverschlüsselt in `/config/.storage` – Backups verschlüsseln.
* Die EPG-URL ist per Token, nicht per HA-Login geschützt: im LAN nutzen oder nur über HTTPS freigeben, nicht teilen.
* Die EPG-URL steht in den Attributen des Sensors „EPG-Stand“ und ist damit für **alle** HA-Benutzer sichtbar (auch Nicht-Admins). Sie gibt nur EPG-Daten frei, keine Zugangsdaten. Bei Bedarf `xtream_epg.rotate_token` ausführen.
* Geheimnisse im **Pfad** einer eigenen Quell-URL (z. B. `https://host/<token>/epg.xml`) werden nicht geschwärzt – lieber Query-Parameter verwenden.
* Für die Sport-Paarungen werden nur Liga und Monat bzw. Liga und Saison abgefragt – keine Kanal- oder Zugangsdaten, max. 90 s pro Lauf. Abschaltbar unter **Konfigurieren**.
* Programmdaten fremder Quellen werden (bis auf die Sport-Paarungen) unverändert durchgereicht; Event-EPG entsteht lokal aus den Kanalnamen, ohne externe Abfrage. Nutze nur Quellen, denen du vertraust.

## 💡 Hinweise

* ⚡ **Schnell auch bei großen Quellen:** Ein Byte-Scanner überspringt Sendungen nicht benötigter Kanäle, ohne sie zu parsen (bei nach Kanal sortierten Quellen ganze Blöcke auf einmal). Nur die Sendungen der Kandidaten landen in kleinen Arbeitsdateien, aus denen das EPG gebaut wird; `epg.xml` und `epg.xml.gz` entstehen im selben Durchlauf. Jede übernommene Sendung wird auf gültiges XML geprüft – ein kaputter Eintrag einer Quelle kostet nur diesen Eintrag, nie das ganze EPG.
* 📦 **Schlankes EPG:** Einrückungen und mehrfache Altersfreigaben (US-Quellen liefern bis zu 11 je Film) werden weggelassen – gleicher Inhalt, rund ein Viertel kleiner.
* 📺 **Last im Player:** Die Größe des EPG hängt vor allem an *Kanäle × Tage*. Bei vielen tausend Kanälen lohnt es sich, unter **Konfigurieren** „Tage in die Zukunft“ auf 2–3 und „Tage in der Vergangenheit“ auf 0 (ohne Catch-up) zu setzen – das halbiert bis drittelt die Zahl der Sendungen.
* 🔄 Nach einem Update startet der erste Lauf automatisch; im Browser einmal **Strg+F5**, damit das neue Panel geladen wird.
* 🧪 **Debug-Report**: Bei jedem Lauf entsteht `/config/xtream_epg/<entry_id>_debug.md` (auch bei Fehlern). Im Panel Tab **Debug** → **Alles kopieren**. Enthält Statistiken, Quellen, Kategorien, eine Musteranalyse der Kanäle ohne Treffer sowie Konflikt-Beispiele – aber keine Zugangsdaten, keinen Token und nicht den Host deines Anbieters.
* 🐞 Probleme? → [Issue öffnen](../../issues) (Diagnose-Download der Integration anhängen – er ist bereits geschwärzt).

## 📜 Versionsverlauf

Alle Änderungen stehen im [CHANGELOG](CHANGELOG.md).

## 📄 Lizenz

[MIT](LICENSE)

## 🧑‍💻 Entwicklung

```bash
pip install -r requirements_test.txt
python -m pyflakes custom_components/xtream_epg tests
python -m pytest -q
node --check custom_components/xtream_epg/frontend/xtream-epg-panel.js

# Integrationstests gegen echtes Home Assistant (Einrichtung, Lauf, Auslieferung, Fehlerfälle)
pip install -r requirements_test_ha.txt
python -m pytest -q tests_ha -o asyncio_mode=auto
```

Die Logik-Module (Zuordnung, Mehrheitsentscheid, XMLTV, Sport, Events, Netzwerk) sind ohne Home Assistant testbar; GitHub Actions prüft jeden Push zusätzlich mit **hassfest** und der **HACS-Validierung**.

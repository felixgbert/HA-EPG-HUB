# Changelog

Alle nennenswerten Änderungen an **Xtream EPG Hub**. Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionierung nach [Semantic Versioning](https://semver.org/lang/de/).

## 1.0.0 – 2026-12-18

Erste stabile Version: zuverlässiger im Dauerbetrieb, übersichtlicheres Panel, vollständiger Bug- und Security-Review.

### Hinzugefügt
- **Events ohne Termin im Namen** („LIVE | A - B | Liga | DE: PPV 1“): Anstoßzeit aus dem Spielplan, sonst 24 h Blöcke „Sendezeit unbekannt“ mit dem Event-Titel; reine Kanalnamen und beendete Events bleiben leer.
- Sportart/Wettbewerb bei Event-EPG auch in der **Beschreibung**; neue Sportarten (Rugby-Wettbewerbe, Feldhockey, Tchoukball, Floorball, Badminton …), CONCACAF/CONMEBOL als Fußball.
- **Schnellerer Build:** Programme der passenden Kanäle werden beim Vergleichen in kleine Arbeitsdateien geschrieben, der EPG-Bau liest nur noch diese (ca. 30 % schneller, identisches Ergebnis, automatischer Rückfall auf die Originaldatei).
- **Panel mit Tabs** – *Übersicht*, *Quellen*, *Kanäle*, *Debug*; der zuletzt genutzte Tab bleibt gespeichert, Bedienung auch per Pfeiltasten.
- **Hinweise** auf der Übersicht mit Direktsprung: fehlgeschlagener Lauf → Debug, Quellen mit Problemen → Quellen, passende freie Quelle für Länder mit fehlendem EPG, Konflikte und Treffer ohne Programme → gefilterte Kanalliste.
- Fortschritt mit **Phasenanzeige** (Kanalliste → Download → … → Komprimieren) und **Live-Statistik**: verstrichene Zeit und geschätzte Restzeit (aus den Phasendauern des letzten Laufs), Kanäle der Playlist, geladene Quellen x / y mit Status je Quelle, heruntergeladene MB und Geschwindigkeit, Schritt i / n der aktuellen Phase, geprüfte/geschriebene Sendungen, Kandidaten und Treffer, Dauer jeder abgeschlossenen Phase. Badge am Tab *Quellen* bei Problemen, Meldungen als Home-Assistant-Toast statt Browser-Popup.
- **Sensor „EPG-Status“** (Bereit / Wird erstellt / Fehler / Noch nicht erstellt) mit Phase, Fortschritt, Fehlertext und Quellen mit Problemen – ideal für Automationen und Benachrichtigungen.
- **Reparatur-Hinweis** unter *Einstellungen → Reparaturen*, wenn drei Läufe in Folge fehlschlagen; verschwindet nach dem nächsten erfolgreichen Lauf von selbst.
- **Neu konfigurieren**: Server, Benutzername oder Passwort ändern (z. B. neue Domain des Anbieters), ohne Quellen, Zuordnungen oder EPG-URL zu verlieren.
- Erklärungen zu jedem Feld in Einrichtung und Optionen, Icons für Entitäten und Dienste.
- Mehrheitsentscheid mit höchstens **5 stimmberechtigten Quellen** (die mit höchster Priorität) – ungerade Zahl, damit zwei Lager nie gleichauf liegen.
- Getestete Quellen-Vorschläge: i.mjh.nz (Samsung TV Plus, Roku, Plex, Pluto), epg.pw, weitere epgshare01- und iptv-epg.org-Dateien; neue Dienste „US-FAST“ und „FAST DE/AT“.
- **Deutlich mehr Quellen-Vorschläge, auch je Anbieter:** rund 320 Dateien von 30 Anbietern getestet; neu im Katalog u. a. free-epg.de, EPGTalk, xmltvfr.fr, iptvx.one sowie Quellen für Zattoo/Joyn, Canal+ Online, Sky DE, DAZN (DE/ES), OSN, Shahid/MBC, beIN MENA, Thmanyah, STARZPLAY, Alwan/Solo, tabii, YuppTV, JioTV/Tata Play/Airtel, Canal+ Afrique, Eurosport FR, ViX, MEO/NOS und spanisches Pay-TV. An der Testliste erreichen die Vorschläge rund 1.650 zusätzliche Kanäle mit EPG.
- Darts-Sessions werden in **eine Sendung pro Partie** aufgeteilt; jede ergänzte Sendung erhält eine Sportart-Kategorie.
- US-Lokalsender werden über das **Rufzeichen** zugeordnet; Länder im Anzeigenamen der Quelle („Relax [CZ]“) werden erkannt.
- GitHub-Workflows: hassfest, HACS-Validierung, Tests und Lint bei jedem Push; **Integrationstests gegen echtes Home Assistant** (Einrichtung, Neu-Konfigurieren, kompletter Lauf, Auslieferung per Token, Neustart, Fehlerfälle, Admin-Schutz, Diagnose ohne Geheimnisse).

### Geändert
- **Kein Komplett-Download bei jedem Neustart:** Ist das gespeicherte EPG noch frisch und mit denselben Einstellungen gebaut, startet der nächste Lauf erst, wenn das Intervall abgelaufen ist. Sonst startet er, sobald Home Assistant vollständig hochgefahren ist.
- **Unveränderte Quellen werden nicht erneut geladen** (ETag / Last-Modified) – spart Zeit und Bandbreite.
- Sensoren bleiben verfügbar, wenn ein Lauf fehlschlägt – das zuletzt gebaute EPG wird ja weiter ausgeliefert.
- Kennzahlen aufgeteilt in die sechs wichtigsten und „Weitere Kennzahlen“.

### Sicherheit
- Weiterleitungen einer Internet-Quelle ins lokale Netz (Router, NAS, Home Assistant, 169.254.x) werden blockiert (SSRF); selbst eingetragene lokale Quellen funktionieren weiter.
- Die XMLTV-Prüfung vor dem Cache-Ersatz entpackt höchstens 3 GB (Schutz vor gz-Bomben).

### Behoben
- Tab *Quellen* zeigte immer ein Badge „0“ (CSS überstimmte das `hidden`-Attribut).
- Steuerzeichen in Kanalnamen konnten über das Event-EPG das gesamte EPG-XML ungültig machen – werden jetzt entfernt.
- Extrem lange Kanalnamen konnten die Event-Erkennung minutenlang blockieren (Auswertung jetzt auf 400 Zeichen begrenzt).
- Panel: verstrichene Zeit und Restzeit laufen sekündlich weiter; Events ohne Termin zeigen „Zeit unbekannt“ statt einer Blockzeit.
- Kanäle, die in allen Quellen nur „Sendepause“ (mit verschobenen Zeiten) zeigen, werden nicht mehr als **Konflikt** gezählt.
- hassfest: `defusedxml` wird als Mindestversion verlangt statt fest gepinnt; Manifest mit Kategorie, GitHub-Actions auf Node-24-Versionen.
- Kategorien ließen sich im Panel nicht per Klick aufklappen (JavaScript-Fehler durch eine verdeckte Browser-Funktion).
- Eine Fehlerseite (z. B. HTML „Not Found“, Cloudflare-Prüfung), eine leere Antwort oder ein abgebrochener Download konnte die funktionierende Version im Cache ersetzen. Downloads werden jetzt vor dem Ersetzen geprüft.
- Die Statistik wurde mit Verzögerung gespeichert – ein Neuladen kurz nach einem Lauf löste unnötig einen kompletten Neuaufbau aus.
- Ein Lauf ohne eine einzige Sendung (z. B. alle Quellen kurzzeitig leer) überschrieb das letzte gute EPG – es bleibt jetzt erhalten.
- Vorübergehende Fehler (Zeitüberschreitung, Verbindungsabbruch, HTTP 5xx/429) führen zu bis zu zwei neuen Versuchen statt sofort zum Cache.
- Verwaiste Temp-Dateien nach einem Absturz während eines Laufs (teils mehrere hundert MB) werden beim Start aufgeräumt.
- Scheiterte das Entladen der Integration, brachen danach alle weiteren Läufe sofort ab.
- Ungarische Titel auf deutschen Sendern (gleiches Programm aus fremdem Land mit höherer Priorität), doppelte Sendungen aus dem Anbieter-EPG, Quellen im i.mjh.nz-Format wurden nur zu einem Kanal gelesen, Event-Namen mit `@ … :TSN+` und Platzhalter-Daten (Jahr 2098).

## 0.9.0 – 2026-12-18
### Hinzugefügt
- **OpenLigaDB** als zweite Sport-Quelle: Bundesliga, 2. Bundesliga, DFB-Pokal, Champions League, DEL, DEL2 und PDC-Darts mit deutschen Teamnamen; ESPN als Ergänzung und Ersatz.
- Eishockey-Einzelspiele werden am Spielort in der Beschreibung erkannt, Konferenzen listen alle Spiele.
- **Event-/PPV-EPG aus dem Kanalnamen** („Fri 18 Dec 14:50 CET“, „19.12. 18:30“ …) inkl. „Demnächst“-Hinweis.
- Liste „Kanäle ohne EPG kopieren“ für die Quellensuche.

## 0.7.0 – 2026-12-18
### Hinzugefügt
- **Fehlende Quellen**: Länder/Dienste mit den meisten Kanälen ohne EPG und passende freie Quellen zum Hinzufügen per Klick.
- **Sport-Paarungen** aus der ESPN-API („LaLiga Spieltag“ → „FC Barcelona vs. Real Madrid – LaLiga“).
- Bekannte Umbenennungen (Magenta Sport ↔ myTeamTV); bei Gleichstand gewinnen eigene EPG-ID und passendes Land.

## 0.6.0 – 2026-12-18
### Hinzugefügt
- Beliebige Anbieter-Kürzel im Namen (`PRIME:`, `JOYN:`, `AT&T:` …), Land aus der Kategorie, Erkennung von Platzhalter-Programmen und kopiertem Füllmaterial.
- Unabhängige Stimmen im Mehrheitsentscheid (gespiegelte Quellen zählen einmal).
### Sicherheit
- Panel, Panel-Befehle und alle Dienste nur für Administratoren; Texte aus fremden Quellen werden escaped.

## 0.5.0 – 2026-12-18
### Hinzugefügt
- **Vorschläge** bei Kanälen ohne Treffer (ähnlichste Kanäle aus allen Quellen, Übernahme per Klick).
- **Debug-Report** bei jedem Lauf (auch bei Fehlern), im Panel kopierbar.

## 0.4.0 – 2026-12-18
### Hinzugefügt
- Kategorien ins EPG aufnehmen/ausschließen; Trennzeilen und Events zählen nicht zur Abdeckung.
- Erkennung von Quellen mit falscher Zeitzone beim Programmvergleich.

## 0.3.0 – 2026-12-18
### Hinzugefügt
- Logo, überarbeitete README, Installation über HACS.

## 0.2.0 – 2026-12-18
### Hinzugefügt
- Seitenleisten-Panel **EPG Hub** mit Live-Status, Kennzahlen, Quellenübersicht und durchsuchbarer Kanalliste.

## 0.1.0 – 2026-12-18
### Hinzugefügt
- Erste Version: Xtream-Playlist einlesen, Kanäle in XMLTV-Quellen suchen, ein gemeinsames EPG per geheimer URL ausliefern.


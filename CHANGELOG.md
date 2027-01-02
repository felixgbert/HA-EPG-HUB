# Changelog

Alle nennenswerten Änderungen an **Xtream IPTV Hub** (bis 2.7: Xtream EPG Hub). Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionierung nach [Semantic Versioning](https://semver.org/lang/de/).

## [2.14.0] – 2027-01-02

### Neu
- **Mehrere Versionen je Sender:** Bisher stand jeder Sender nur einmal in der Playlist, alle anderen Quellen dienten nur als Ersatz. Jetzt gibt es bis zu zwei Versionen je Bildqualität (4K, FHD, HD, SD) direkt untereinander, z. B. „DAZN 1 4K“, „DAZN 1 4K (2)“, „DAZN 1 FHD“. Einstellbar unter Playlist → Darstellung: 1, 2, 3 oder nur die beste insgesamt.
- Alle Versionen haben dasselbe EPG und Logo. Quellen ohne Angabe im Namen zählen als HD. Quellen, deren Messung fehlschlug, bleiben nur Ersatz.

### Geändert
- Bei mehreren Versionen steht die Qualität laut Anbieter im Namen, bis sie gemessen ist. „Bildqualität messen“ misst jede gezeigte Version.
- Favoriten im Player bleiben auf der besten Version.

## [2.13.0] – 2027-01-02

Schwerpunkt: richtige Sendezeiten im EPG und Ausfälle, die sich von selbst erledigen. Nach dem Update berechnet der erste Start alle Zuordnungen neu.

### Behoben: EPG
- **Zeitversetzte Sender** („E4 +1“) zeigten das Programm des Hauptsenders ohne Versatz, wenn der Anbieter beiden dieselbe EPG-ID gibt. Jetzt läuft es um die richtige Zeit später. Hat der Sender ein eigenes EPG, gilt dieses.
- **Quellen mit falscher Zeitzone:** Liefert eine Quelle dasselbe Programm um Stunden verschoben, entscheidet die Mehrheit der Quellen über die Uhrzeit. Die verschobene Quelle füllt auch keine Lücken mehr.
- **Zeitangaben mit Doppelpunkt** („+01:00“) wurden als UTC gelesen, das Programm lag dann um den Zeitunterschied daneben.
- **Sendungen ohne Endzeit** enden jetzt, wenn die nächste beginnt. Bisher mischten andere Quellen ein zweites Programm dazwischen.
- **Neu vergebene Sender-IDs:** Gibt der Anbieter eine ID an einen anderen Sender weiter, zeigt dieser nicht mehr bis zum nächsten Lauf das EPG des alten. Ein Sender, der nur die ID wechselt, behält seins, wenn sein Name das Land nennt.

### Behoben: Zuverlässigkeit
- **EPG blieb nach einer kurzen Sperre stehen:** Ein einzelnes HTTP 403 auf die Senderliste galt als falsches Passwort, und Home Assistant plante keinen Lauf mehr. Jetzt läuft das EPG mit der gespeicherten Senderliste weiter. Nur wirklich abgelehnte Zugangsdaten führen zur Nachfrage, und die verschwindet, sobald der Zugang wieder geht.
- **Gescheiterte Läufe** werden nach 15 Minuten, 1 Stunde und 3 Stunden wiederholt statt erst nach dem ganzen Intervall.
- **Buchstaben statt Logo:** War ein Logo einmal nicht ladbar, blieb das Kürzel für immer. Jetzt folgt alle drei Tage ein neuer Versuch.
- Logo-Adressen stimmen auch, wenn der Player Home Assistant über IPv6 erreicht.

### Geändert
- Etwas weniger Rechenzeit je Lauf: Sender, die bessere Quellen schon vollständig versorgen, werden in den übrigen nicht mehr gelesen. Neuinstallationen laden nicht mehr bei jedem Lauf den alten Bericht.

## [2.12.0] – 2027-01-02

Schwerpunkt: stabile Wiedergabe von Filmen und Serien.

### Behoben
- **Filme und Serien blieben endlos hängen:** Riss die Verbindung zum Anbieter mitten in der Datei ab, ließ Home Assistant die Verbindung zum Player offen, und der wartete auf Daten, die nie kamen. Dasselbe galt für einzelne HLS-Segmente. Jetzt wird die Verbindung geschlossen, wenn es nicht weitergeht.

### Neu
- **Fortsetzen nach einem Abriss:** Bei Filmen, Folgen und Aufnahmen holt Home Assistant den Rest ab genau derselben Stelle, auch nach langem Pausieren. Voraussetzung: Der Anbieter unterstützt Spulen, und die Datei ist gleich groß geblieben.
- **Kurze Störungen beim Start** eines Films (Anbieter nicht erreichbar, HTTP 5xx) werden mit bis zu drei weiteren Versuchen überbrückt.
- **Schutz vor Teil-Listen:** Liefert der Anbieter weniger als die Hälfte der bisherigen Sender, Filme oder Serien, bleibt der gespeicherte Stand bis zu 24 Stunden erhalten.

### Geändert
- **Kleinere Film- und Serienlisten für den Player:** ohne Besetzung, Regie, Trailer und Hintergrundbilder, Beschreibungen auf 200 Zeichen gekürzt. Die vollständigen Angaben kommen beim Öffnen eines Titels.
- Der Debug-Report zeigt bei Filmen und Serien, wie oft fortgesetzt wurde.

## [2.11.1] – 2026-12-30

### Behoben
- **Schwarzes Bild bei Sport 1:** Der Anbieter sendet auf manchen Quellen statt des Senders nur ein Standbild in Endlosschleife. Home Assistant erkennt das jetzt beim Einschalten und nimmt sofort die nächste Quelle desselben Senders. Solche Quellen rutschen ans Ende und gelten auch beim Messen der Bildqualität nicht mehr als „FHD“. Dasselbe gilt für Quellen, die es beim Anbieter nicht mehr gibt.

### Entfernt
- Die Suche nach Tonspuren aus 2.11.0 samt Einstellungen und gespeicherten Ergebnissen.

## [2.11.0] – 2026-12-30

- Suche nach Tonspuren fremdsprachiger Filme und Serien (mit 2.11.1 wieder entfernt).

## [2.10.0] – 2026-12-30

Schwerpunkt: Sender sicher auseinanderhalten. Grundsatz: lieber kein EPG als das eines anderen Senders. Regeln: [docs/zuordnung.md](docs/zuordnung.md).

### Behoben
- **Playlist fasste „+“-Sender mit dem Hauptsender zusammen**, wenn der Anbieter „PLUS“ ausschreibt: „SPORT 1“ und „SPORT 1 PLUS“, „MSG“ und „MSG PLUS“, „NESN“ und „NESN PLUS“ waren je ein Eintrag. Umgekehrt landete „RTL HD+“ (nur der Empfangsweg) bei „RTL+“.
- **Gleicher Name, anderes Land:** Ohne EPG-ID galten Sender aller Länder als einer. „SE: Eurosport 1“ oder „CA: ONE“ bekamen so das deutsche Programm. „RTL Austria“ bekommt nicht mehr das EPG von RTL.de, „SPORT1“ nicht das von „Sport1 Austria“.
- **Falsche EPG-IDs des Anbieters** werden erkannt: Nummer („Bundesliga 3“ mit der ID von „Bundesliga 2“), Zusatz („AMC Plus“ mit „AMC.us“) oder Land („Sky Sport News“ in Deutschland mit „SkySportsNews.uk“) widersprechen dem Namen.
- **Unbekanntes Land:** Kennen die Quellen den Namen aus mehreren Ländern, wird nicht mehr geraten. Das Panel erklärt es am Sender.
- **Ähnliche Namen** sind strenger: „Crime + Investigation Play“ ist nicht „Crime + Investigation“, „CNBC International“ nicht „CNN International“.
- Platzhalter-ID „TS“ im Anbieter-EPG verband völlig verschiedene Sender zu einem Kanal.
- Zwei Sender mit gleicher Ziel-ID füllten sich gegenseitig die EPG-Lücken.
- „SPORT-1“ wurde zu „1“, hochgestelltes „⁺“ fiel weg.
- Lücken mitten im Programm der ersten Quelle blieben leer, obwohl eine andere Quelle sie füllen konnte.
- Wurde die Playlist während des Bauens ausgeschaltet, stellte Home Assistant sie danach trotzdem noch bereit.
- Abgeschnittene Downloads werden einmal wiederholt.

### Verbessert
- **Zuordnung deutlich schneller**, Quellen laden zu viert gleichzeitig, Berichte und Listen werden schneller geschrieben, Kontodaten nur noch einmal je Lauf abgefragt.
- **Große Listen gepackt** (gzip), wenn der Player es unterstützt – vor allem Filme und Serien laden unterwegs schneller.
- „Crime + Investigation“ = „Crime & Investigation“, „Sky Sport News“ = „Sky Sports News“.
- Manuelle Zuordnungen über den Namen gelten für das Land des Senders. Bestehende bleiben gültig.
- Liefert eine Quelle „Sport1“ und „Sport1 HD“ mit verschiedenem Programm, sind es zwei Sender.

### Umstellung
- Nach dem Update startet ein Lauf, der alle Zuordnungen neu berechnet. Der bisherige Stand liegt vorher in `/config/xtream_epg/…_zuordnung_vorher.json`, die Änderungen in `…_korrekturen.json` und im Debug-Report. Manuelle Zuordnungen, Umbenennungen, Verschiebungen und Sender-IDs der Playlist bleiben erhalten.

## [2.9.4] – 2026-12-29

### Behoben
- **Unnötige Neuverbindungen bei Live-Sendern** (seit 2.9.3): Manche Sender liefert der Anbieter in Schüben, etwa alle 10 s ein Stück. Kam eines nach 12 s, verband Home Assistant neu – mit sichtbarem Sprung. Zeigt ein Stream solche Pausen, wartet Home Assistant jetzt bis zu 25 s.
- **Debug-Report:** Hing der Player oder der Anbieter bis zum Umschalten, fehlte genau dieser Hänger in den Messwerten und der Stream stand als „ok“ da.
- Kein Fehlereintrag „Connection lost“ mehr im HA-Protokoll, wenn der Player mitten im Senden abbricht.

### Verbessert
- Debug-Report: Anzahl und typische Länge der Lücken; regelmäßige Schübe werden von echten Aussetzern unterschieden, mit Empfehlung für den Puffer im Player.

## [2.9.3] – 2026-12-27

### Behoben
- **Streams luden endlos (HLS):** Kam die Liste des Anbieters in mehreren Paketen an (typisch über ein VPN), gab Home Assistant nur den ersten Teil weiter – dem Player fehlten die neuesten Segmente, oder eine Adresse war mittendrin abgeschnitten. Jetzt wird immer die ganze Liste gelesen.
- **HLS:** Dasselbe Segment hatte bei jedem Abruf der Liste eine neue Adresse; manche Player luden deshalb Daten doppelt. Adressen bleiben jetzt bis zu einer Stunde gleich.
- **Live-Sender (TS):** Trennt der Anbieter kurz oder kommen 12 s keine Daten, verbindet Home Assistant neu, statt den Stream zu beenden bzw. 45 s zu warten. Kurzer Sprung statt Ladekreis; liefert der Anbieter gar nicht mehr, endet der Stream nach wenigen Versuchen.
- **Senderwechsel bei hängendem Sender:** Die alte Verbindung wird binnen etwa 1 s frei (vorher bis zu 45 s belegt).
- **Bildqualitäts-Prüfung stört die Wiedergabe nicht mehr:** Sie prüfte nur beim Start, ob eine Verbindung frei ist. Jetzt pausiert sie, solange über Home Assistant geschaut wird.
- **Leere Antwort des Anbieters löscht nichts mehr:** Lieferte er bei einer Störung eine leere Senderliste, waren alle Sender bis zum nächsten Abgleich aus der Playlist verschwunden. Jetzt bleibt der letzte Stand – auch bei Kategorien, Filmen und Serien.
- **Proxy (VPN) lässt sich wieder entfernen:** Ein geleertes Proxy-Feld in den Optionen oder beim Neu-Konfigurieren behielt still den alten Wert.

### Hinzugefügt
- Debug-Report: Messwerte der letzten 30 Streams (Startzeit, Tempo, längste Lücke, Neuverbindungen) mit Einschätzung, ob Anbieter/VPN oder Player/WLAN bremst.

## [2.9.2] – 2026-12-23

### Behoben
- Die Varianten-Regel aus 2.9.1 griff zu früh: Kannte nur eine Quelle aus einem anderen Land den genauen Namen, fiel dieser Treffer später weg – und die passende Variante war schon verworfen. Einige Sender (z. B. Sprach- und Golfsender) hatten dadurch gar kein EPG mehr. Jetzt wird zuerst ohne Varianten entschieden und nur dann mit ihnen, wenn dabei kein Treffer übrig bleibt.

## [2.9.1] – 2026-12-23

### Behoben
- Eine Namensvariante aus 2.9.0 konnte einen genauen Namenstreffer überstimmen, wenn mehr Quellen die Variante kannten: „Comedy TV“ bekam das Programm von „OSN Comedy“, „PRIME: NBA“ das von NBA TV. Varianten zählen jetzt – wie ähnliche Namen – nur, wenn kein genauer Treffer Programm hat (im Panel: „Nur Namensvariante – genauer Treffer vorhanden“).

### Sicherheit
- Durchgereichte HLS-Streams: Segment-Adressen aus einer Liste des Anbieters dürfen nicht mehr auf Rechner im Heimnetz zeigen (Router, NAS, Home Assistant selbst) – außer der Anbieter steht selbst dort. Ebenso wird eine Weiterleitung des Anbieters ins Heimnetz beim Durchreichen blockiert. Vorher hätte eine manipulierte Liste Home Assistant interne Seiten abrufen und an den Player geben lassen können.
- Diagnose-Download schwärzt jetzt auch die Proxy-Adresse zum Anbieter (kann Benutzer und Passwort enthalten).

### Geändert
- README ohne Sender- und Markennamen.

## [2.9.0] – 2026-12-23

### Verbessert
- **Zuordnung findet mehr Sender, deren Programm schon in einer geladenen Quelle steht** (Auswertung von 2.335 Kanälen ohne EPG: bei 284 lag das richtige Programm bereits vor). Neu als schwache Varianten – ein genauer Name gewinnt immer:
  - Füllwörter am Ende: „AXS“ = „AXS TV“, „WWE“ = „WWE Network“, „Pursuit“ = „Pursuit Channel“, „MDR“ = „MDR Fernsehen“, „Multimedios Televisión“ = „Multimedios TV“
  - angeklebtes „HD“ und „HDTV“: „SYFYHD“ = „Syfy“, „NBA TV HDTV“ = „NBA TV“
  - führendes „The“: „The Victory Channel“ = „Victory Channel“
  - nur die letzte Klammer weg (Plattform der Quelle): „UniMás (West) (DirecTV US)“ = „UniMás West“ – die Feed-Angabe bleibt erhalten
- Auf Namensebene finden damit 66 statt 37 dieser 284 Kanäle ihre Quelle. Der Rest sind vor allem US-Lokalsender, die die Quellen nur unter dem Rufzeichen führen, Abkürzungen und umbenannte Sender – dafür bleibt die manuelle Zuordnung.

## [2.8.0] – 2026-12-23

### Geändert
- **Neuer Name: Xtream IPTV Hub** (Seitenleiste „IPTV Hub“), neues Logo. Aus dem EPG-Werkzeug ist ein IPTV-Werkzeug geworden: Playlist, Filme & Serien, Stream-Weiterleitung, Bildqualität und EPG. Domain `xtream_epg`, Entitäten, Dienste, EPG-URL und Playlist-Zugangsdaten bleiben unverändert – kein Neueinrichten nötig.
- README neu gegliedert: zuerst, was das Tool heute kann, dann die Details.

### Verbessert
- **TMDB:** Übernommen wird nur ein Treffer mit gleichem Titel (übersetzt oder Original, Akzente egal) – ohne Jahr wird nicht mehr der erstbeste Treffer genommen („Dark“ ≠ „Dark Matter“). Abo-Dienste werden für weitere Sprachen im passenden Land abgefragt (Skandinavien, Griechenland, Indien, Brasilien …, sonst USA statt Deutschland).
- **TMDB:** Das Panel zeigt auch nach einem Neustart, wie viele Titel geprüft und einem Dienst zugeordnet sind und wie viele noch offen sind.
- **Filme & Serien → Sprachen:** Kürzel wie JP, CN, BN, QC, AF, LA haben jetzt Namen („Japanisch“, „Bengalisch“, „Québec (Französisch)“ …); unbekannte Länderkürzel bekommen den deutschen Ländernamen. Beim Überfahren zeigt jede Sprache Beispiel-Kategorien des Anbieters, damit klar ist, was dahintersteckt. Auch die Länderauswahl der Live-Sender nennt jetzt alle Länder beim Namen (z. B. Japan, Vietnam, Marokko).
- **Bildqualität:** Die Schaltfläche sagt jetzt z. B. „Nächste 500 von 7.900 prüfen“ statt nur „500 Sender prüfen“ – pro Durchgang werden höchstens 500 Sender gemessen.

### Behoben
- **TMDB:** Bremste TMDB (HTTP 429) oder war gestört (5xx), wurde der Titel 30 Tage lang als „ohne Dienst“ gemerkt. Jetzt wird er beim nächsten Durchgang erneut gefragt.
- **Fehlende Quellen:** Vorschläge ließen sich scheinbar nicht anklicken. Grund: Bei 30 Quellen (Höchstzahl) wurde das Hinzufügen abgelehnt, die Meldung stand aber außer Sicht oben im Quellen-Bereich. Jetzt sind die Vorschläge bei voller Liste deaktiviert, ein Hinweis nennt die Quellen, die am wenigsten liefern, und jeder Fehler erscheint als Meldung.

## [2.7.5] – 2026-12-23

### Behoben
- Die Regel für Kurzformen aus 2.7.4 war zu weit gefasst: „SYFY WEST“ galt als Kurzform von „Syfy“, „ITV 2+1“ als „ITV2“, „Sky Sport Bundesliga 1“ als „Bundesliga UHD“ – dadurch bekamen West-, +1- und UHD-Sender wieder das Programm des Hauptsenders. Jetzt gelten nur noch ein Füllwort (Network, Channel, TV, Television), ein doppelter Buchstabe oder ein Umlaut als gleicher Sender.

## [2.7.4] – 2026-12-23

### Behoben (Nebenwirkungen aus 2.7.3, im Live-Abgleich gefunden)
- Unscharfe Treffer fallen erst bei der Entscheidung weg – und nur, wenn ein genauer Treffer wirklich Programm hat. Vorher verloren Paramount+-Kanäle (Adult Animation, Paw Patrol …) ihr EPG, weil ein leerer genauer Treffer existierte. Im Panel steht der Grund „Nur ähnlicher Name – genauer Treffer vorhanden“.
- Die Platzhalter-ID des Anbieters („TS“, für viele Sender vergeben) gilt auch als Namenstreffer nicht mehr – sie hatte Sky Sports PL, beIN Sports AU u. a. ein leeres Programm gegeben.
- Kurzformen und Schreibvarianten zählen nicht als „anderer Sender“: „US: PARAMOUNT HD“ behält ParamountNetwork.us, „A TRES SERIES“ behält atreseries.es.

## [2.7.3] – 2026-12-23

### Behoben
- **Sky Sport Bundesliga 1 (und ähnliche Fälle):** Auch über den Namen kam noch das falsche Programm – das Anbieter-EPG führt den falsch beschrifteten Sender „DE: SKY SPORT BUNDESLIGA 1 HEVC“ unter „SkySport1.de“. Namenstreffer im Anbieter-EPG unter einer ID, die laut freien Quellen einen anderen Sender bezeichnet, zählen nicht mehr.
- **Ähnliche Namen überstimmen keine genauen Treffer mehr:** Unscharfe Treffer zählen nur, wenn keine Quelle den Sendernamen genau kennt (bisher galt das je Quelle – zwei „Sky Sport F1“ überstimmten so zwei richtige „Sky Sport Bundesliga 1“).
- Ergebnis von 2.7.2 im Live-Abgleich: Sky Sport Bundesliga 2–10 und Sky Sport Austria 2–4 haben ihr eigenes Programm statt Sky Sport 2–10; die britischen Sky-Sports-Sender das britische statt des deutschen; US-„West“-Sender die Pacific-Zeiten; SYFY und BBC History ihr eigenes Programm.

## [2.7.2] – 2026-12-23

### Behoben
- **Falsche EPG-IDs des Anbieters werden erkannt:** Der Anbieter vergibt „SkySport1.de“ auch an „DE: SKY SPORT BUNDESLIGA 1 HEVC“ und „DE: SKY SPORT AUSTRIA 1 HEVC“ – so mischte sich das Programm von Sky Sport Austria 1 in Sky Sport Bundesliga 1. Führen freie Quellen den Namen aus der ID und den Sendernamen als verschiedene Kanäle, gilt die ID für diesen Sender nicht; der Name entscheidet. Sender, deren ID stimmt (Sky Sport 1), behalten sie.

## [2.7.1] – 2026-12-23

### Behoben
- Die neuen Regeln aus 2.7.0 (UHD- und Sprachfassungen) haben im Live-Abgleich auch richtige Zuordnungen verhindert: Im Anbieter-EPG tragen die Kanäle die Sendernamen des Anbieters samt Streamqualität („UK: ITV 1 4K“ für `itv1.uk`, „CH: MY SPORTS 1 4K“). Jetzt zählt für UHD nur die Kanal-ID der Quelle (`skysportbundesligauhd.de`, `SkySport4K.it`), für die Sprache nur echte EPG-Anzeigenamen. Damit haben ITV 1, Premier Sports 1/2 Ireland und die deutschen MySports 1–9 ihr EPG wieder.
- „DE | Events: DYN“ zeigte „DYN PPV 1“ doppelt: Der Platzhalter-Slot für Kategorien ohne Event gilt jetzt je Playlist-Gruppe, nicht je Anbieter-Kategorie („DYN PPV“ und „DYN PPV EXCLUSIVE“ sind eine Gruppe).

## [2.7.0] – 2026-12-23

### Behoben – EPG-Zuordnung
- **Ähnliche Sender bekommen kein fremdes Programm mehr.** Drei Fehlerklassen, an der echten Senderliste gefunden:
  - Sender mit „+“ sind eigene Sender: „DAZN FAST+“ lief mit dem Programm von „DAZN FAST“, „Bally Sports South Plus“ mit dem von „Bally Sports South“. Ein Plus-Sender ohne eigenes EPG bleibt jetzt lieber leer. Nur „HD+“ (Plattform) zählt als derselbe Sender.
  - UHD-Sender sind eigene Sender: „Sky Sport Bundesliga 1“ bekam teils das EPG von „Sky Sport Bundesliga UHD“.
  - Sprachfassungen in Klammern: „MY SPORTS 1 HD (FR)“ bekam das Programm des deutschen MySports 1.

### Behoben – Events
- **Event-EPG immer aktuell:** Event-Sender ohne Quellen-EPG bekommen ihre Sendungen stündlich aus dem aktuellen Namen. Bisher nutzte die Playlist bei gleichem Namen die Blöcke des letzten EPG-Laufs (bis zu 12 h alt), die längst abgelaufen waren – „Soccer PPV 34“ zeigte keine Sendung.
- Ein leerer Slot gilt nur noch als fester Sender, wenn er echtes EPG aus einer Quelle hat – nicht, wenn der letzte Lauf nur das Spiel von gestern aus dem Namen erzeugt hatte („Disney+ PPV 1“ ohne Sendung).
- **Jede Event-Kategorie bleibt sichtbar:** Hat eine Kategorie gerade kein Event („SPORT EUROPE PPV“, alle Slots leer), bleibt ihr erster Slot mit „Derzeit kein Event“ in der Playlist.
- Datum „23-12-2026 | 13:24 (GMT)“ (Tag zuerst) wird erkannt; Status „End“ gilt als beendet (stand vorher als Titel „End“ im EPG); die Sprachangabe „all“ steht nicht mehr im Titel.
- „Dplus PPV 1“ heißt „Discovery+ PPV 1“ – wie seine Gruppe.

### Geändert – Filme & Serien
- **Einheitliche Gruppen in allen Sprachen:** erst Streaming-Dienste (neu: Vix, Atresplayer), dann feste deutsche Genres (`Action`, `Komödie`, `Horror`, `Sport`, `Weihnachten`, `Reihen & Sammlungen`, `Telenovelas & Soaps` …), zuletzt `Filme`/`Serien`. „Películas Terror“ → Horror, „Soccer Hockey“ und „Fussball“ → Sport, „Studio Ghibli“/„James Bond 007“/„IMDb Top 100“ → Reihen & Sammlungen.
- Jahrgänge und Neuerscheinungen („Filme 2025/2026“, „Películas 2026“, „New Release“), Untertitel- und Studio-Kategorien sind keine eigenen Gruppen mehr: die Titel kommen per TMDB zum Dienst, sonst nach `Filme`/`Serien`.
- Gruppen mit weniger als 10 Titeln gehen in `Filme`/`Serien` auf. An der echten Liste: 100 → 59 Film- und 56 → 50 Seriengruppen.

## [2.6.3] – 2026-12-22

### Behoben
- **Streams über HA ruckeln weniger:** Home Assistant nimmt die Daten vom Anbieter mit 1 MB Lesepuffer an (vorher 64 KB) und reicht sie sofort weiter. Live-TV kommt in Schüben; mit dem kleinen Puffer hat HA den Anbieter per TCP gebremst, und die Lücken beim Player wurden länger.
- **Senderwechsel bei Konten mit nur einer Verbindung:** Meldet der Anbieter direkt nach dem Wechsel noch „belegt“ (HTTP 460/458/509/429), versucht HA es bis zu etwa 8 s lang erneut, statt dem Player sofort einen Fehler zu geben – nur solange der Player noch wartet.
- Panel: nach einem Update kein Skriptfehler „xtream-epg-panel has already been used“ mehr im HA-Protokoll.

### Sicherheit
- Hilfetexte nennen eine neutrale Beispieladresse statt einer echten LAN-Adresse.

## [2.6.2] – 2026-12-22

### Behoben
- **Handball als „Fußball“:** Bei Dyn-Events („Handball Club Hamburg – TSV Hannover-Burgdorf“, „HC Erlangen – SC Magdeburg“) riet der EPG-Lauf die Sportart aus Städtenamen. Ein Sportwort im Namen entscheidet jetzt, und bei Dyn wird nie „Fußball“ geraten. „Powervolleys“ wird als Volleyball erkannt.

## [2.6.1] – 2026-12-22

### Behoben
- **Doppelte, sich überlappende Sendungen** (betraf rund 140 Sender, z. B. ProSieben, sixx, Eurosport 1): Manche Quellen, auch das Anbieter-EPG, führen zwei leicht versetzte Fassungen desselben Programms. Jetzt kommt je Sender und Quelle nur eine Sendung pro Zeitraum ins EPG.
- **DAZN Bar 1** zeigte das allgemeine DAZN-EPG (der Anbieter vergibt die Kennung „DAZN.de“) statt des Programms von DAZN 1. Nennt der Name eine Nummer und die Anbieter-Kennung nur die Marke, gewinnt der genauere Namenstreffer.
- **Events mit Datum im Format „2026-12-22 | 00:30 (GMT)“** wurden nicht erkannt („Sendezeit unbekannt“); jetzt mit Termin, und vorbei heißt vorbei.

### Verbessert
- **Event-Titel** nennen auch ohne bekannte Liga die Angaben des Anbieters: „Ski Alpin: Courchevel – Slalom, 1. Lauf“, „Darts-WM – Tag 11 (Session 2)“. Zusätze wie „(Originalkommentar)“ fallen weg.
- **Sportarten:** Slalom, Abfahrt, Super-G → Ski Alpin; Handball-Vereine (HSG, ThSV, TVB, THW …) → Handball.
- **Spielpläne:** Eishockey-Oberliga Nord und Champions Hockey League (OpenLigaDB) für Liga und Paarung.

## [2.6.0] – 2026-12-22

### Geändert
- **Keine Gruppen nach Bildqualität mehr bei Filmen und Serien:** Titel aus „4K“, „Bluray“, „3D“ und „Top Movies Bluray“ stehen beim Streaming-Dienst, wenn der Anbieter sie dort auch führt, sonst unter „Filme“ bzw. „Serien“. Mit TMDB-Schlüssel werden sie, und jetzt auch Filme, ihrem Abo-Dienst zugeordnet.
- **Einheitliche Gruppen:** „Serie“, „Series“, „Filme 1940/2024“, „2020 & Old“ und ältere „Películas“ heißen „Filme“ bzw. „Serien“. Neuerscheinungen („Filme 2025/2026“) bleiben eigene Gruppen.
- **Dienste:** „Max“ heißt „HBO Max“, Showtime gehört zu Paramount+, SkyShowtime und Discovery+ sind eigene Gruppen, Nickelodeon kommt zu „Kinder“, Reality-Gruppen heißen einheitlich „Reality-TV“.

### Entfernt
- Eigene Playlist je Land (Benutzernamen `<benutzer>-de`, `-vod` …). Es gibt wieder einen Zugang mit allem.

## [2.5.2] – 2026-12-22

### Behoben
- **Magenta Sport PPV wieder da:** Feste PPV-Sender ohne Termin im Namen (z. B. „DE: MAGENTA SPORT PPV 3“) hat der Event-Filter als leeren Slot entfernt, obwohl sie echtes EPG haben. Sender mit EPG bleiben jetzt drin und behalten ihr EPG.
- Die Magenta-PPV-Sender stehen wieder in ihrer eigenen Gruppe „DE | Events: Magenta“.

## [2.5.1] – 2026-12-22

### Behoben
- **Neu konfigurieren mit VPN-Adresse des Anbieters:** Die Anmeldung wird über den Proxy geprüft. Vorher kam „Benutzername oder Passwort falsch“, weil die Prüfung von der Heim-IP lief. Der Proxy lässt sich direkt im selben Formular eintragen.

## [2.5.0] – 2026-12-22

### Hinzugefügt
- **Proxy für Verbindungen zum Anbieter** (Integrationsoptionen): Anmeldung, Listen, Anbieter-EPG, Streams und Qualitätsmessung laufen über einen HTTP-Proxy, z. B. ein VPN-Container. Freie EPG-Quellen, Spielpläne, TMDB und Logos laufen weiter direkt. Ist der Proxy nicht erreichbar, schlagen die Abrufe fehl – es gibt keinen stillen Rückfall auf den Heimanschluss.

## [2.4.0] – 2026-12-22

### Hinzugefügt
- **Eine Playlist je Land:** mit dem Benutzernamen `<benutzer>-de`, `-es`, `-uk` … (gleicher Server, gleiches Passwort) liefert Home Assistant nur die Sender dieses Landes, mit `-vod` nur Filme und Serien. Player wie IPTV Deck zeigen jede Playlist als eigene, aufklappbare Überschrift. Die Benutzernamen stehen im Panel unter *Zugang für deinen Player*.
- **Umfang „Nur Sport“** je Land: nur Sportsender und Sport-Events, ohne Top-Sender-Gruppe. Antippen wechselt: Alle Sender → Sport + Top-Sender → Nur Sport.
- **Serien nach Streaming-Dienst per TMDB:** mit eigenem, kostenlosem TMDB-Schlüssel landen Serien aus Sammelgruppen wie „DE | 4K“ bei ihrem Abo-Dienst (Netflix, Apple TV+, Disney+ …). Ergebnisse werden zwischengespeichert, neue Titel kommen bei jedem Neubau dazu (höchstens 600 Abfragen auf einmal).

### Verbessert
- **Sport-EPG:** Darts-Sessions beginnen direkt mit der ersten Partie (ein kurzer Vorlauf heißt nicht mehr nur „Darts“), ein längerer Vorlauf heißt „Vorbericht“. Wiederholungen bekommen die Paarung, wenn die Beschreibung ein bereits gespieltes Spiel nennt: „Wdhl.: FC Barcelona vs. Real Sociedad – LaLiga“.
- Liefern mehrere Quellen dasselbe Programm, gewinnt die deutlich ausführlichere (mit Beschreibungen) – sonst stand „LaLiga 26/27“ ohne Text da, obwohl eine andere Quelle die Paarung kannte.
- Mit Streams über Home Assistant fragen Player bei Filmen die Größe beim Anbieter ab (fürs Vorspulen).
- Panel: der Hinweis zu VPN beschreibt jetzt, worüber die Streams tatsächlich laufen.

## [2.3.1] – 2026-12-22

### Behoben
- **Sender ließen sich im Player nicht abspielen** („403 Forbidden“), wenn nur Home Assistant den Anbieter erreicht (z. B. Home Assistant per VPN, Player ohne): Streams laufen jetzt standardmäßig über Home Assistant – Live, Filme, Serien und Timeshift, HLS inklusive (Segment-Adressen signiert und befristet, kein offener Proxy), mit CORS für Browser-Player. Abschaltbar unter *Aussehen*: „Streams über Home Assistant leiten“.

## [2.3.0] – 2026-12-22

### Hinzugefügt
- **Stündlicher Abgleich der Senderliste** (Standard an): Home Assistant holt jede Stunde nur die Live-Senderliste vom Anbieter und baut die Playlist neu – ohne EPG-Lauf. Neue Events und frisch belegte Slots erscheinen so binnen einer Stunde, auch wenn der volle Lauf nur alle 12 oder 24 Stunden kommt.
- **EPG für Events direkt aus dem aktuellen Namen:** neue oder umbenannte Event-Kanäle bekommen ihr EPG im Playlist-EPG sofort aus dem Kanalnamen (Titel, Beginn, Sportart), nicht mehr erst beim nächsten Lauf.
- **Nur aktuelle Events** (Standard an): beendete Events („ENDED“, Termin vorbei), Platzhalter-Termine (2098-12-31), leere Slots ohne Termin und ohne Paarung („DE: DYN PPV 4“) und Events mehr als 7 Tage voraus bleiben draußen. Wird ein Slot belegt, ist er nach dem nächsten Abgleich wieder da.
- **Automatische EPG-Quellen:** nach jedem Lauf testet EPG Hub im Hintergrund freie Quellen für die größten Lücken (zuerst in den komplett übernommenen Ländern). Eine Testquelle bleibt, wenn sie mindestens 5 Sendern als einzige Quelle EPG liefert; sonst wird sie wieder entfernt und 30 Tage nicht erneut versucht. Höchstens 2 neue Tests je Lauf und 8 automatische Quellen. Im Quellen-Tab als „automatisch“ markiert; wer eine davon deaktiviert oder löscht, übernimmt sie. Der Debug-Report listet, welche Quelle wann und warum hinzugefügt oder entfernt wurde.
- **FAST-Sender mit ausländischem EPG:** Prime-, Joyn-, Pluto-, Samsung-, Rakuten-, Roku-, Plex-Kanäle u. a. laufen weltweit mit demselben Programm – bei exakt gleichem Namen oder gleicher ID wird jetzt auch das EPG eines anderen Landes genutzt, wenn es keine heimische Quelle gibt.

## [2.2.0] – 2026-12-22

### Hinzugefügt
- **Top-Sender einstellbar:** feste Rangliste mit rund 100 deutschen Sendern (frei empfangbares Angebot, dann Sky, Warner, Universal, Discovery, Kinder- und Nachrichtensender); die Anzahl ist wählbar (20–150, Standard 100), einzelne Sender kommen mit ☆/★ in der Senderliste dazu oder heraus. Alle übrigen landen in ihrer Inhalts-Gruppe, meist *Unterhaltung*.
- **Regionalsender nach Bundesland** (Deutschland): Bayern, Baden-Württemberg, Berlin & Brandenburg, Hessen, Sachsen/Sachsen-Anhalt/Thüringen, Norddeutschland, NRW, Rheinland-Pfalz & Saarland – Dritte Programme und Lokal-TV (z. B. Allgäu.TV, Franken Fernsehen → Bayern) nur aus den gewählten Regionen.
- **Replays weglassen** (Standard an): „Bundesliga Replay“, „LaLiga Replay“, „NFL Replay“ … fallen samt Kategorie weg, auch aus dem EPG-Lauf.

### Behoben
- „DAZN 1“ und „DAZN 1 (Web 1080)“ sind jetzt ein Sender (Auflösung ohne „p“ gilt als Qualitätsangabe); die bessere Quelle wird gewählt, die andere bleibt Ersatz.
- Sender, deren Name erst über einen einheitlichen Namen erkannt wird („Sky Cinema Premiere“ → „Sky Cinema Premieren“), zählen auch für die Top-Sender.

### Verbessert
- Änderungen im Panel (Stern, Verschieben, Umbenennen) bauen die Playlist schneller neu: der rund 10 MB große Bericht des letzten Laufs wird nur nach einem neuen Lauf wieder eingelesen.

## [2.1.0] – 2026-12-22

### Geändert
- **Gruppen neu aufgeteilt:** *Filme*, *Serien* und *Unterhaltung* sind jetzt eine Gruppe **Unterhaltung** (Pay-TV-Marken wie Sky One, Sky Atlantic, Sky Cinema, Warner, Universal zuerst). Die deutschen **Top-Sender** sind von 20 auf 34 gewachsen: dazu kommen KiKA, N24 Doku, Sat.1 Gold, RTLup, VOXup, RTL NITRO, kabel eins Doku, DMAX, TLC, TELE 5, ServusTV, Comedy Central, Nickelodeon und Disney Channel. Gespeicherte Einstellungen zu „Filme“/„Serien“ (verschobene Sender, Gruppennamen, Reihenfolge) wandern mit.
- **Sender ohne EPG ans Ende ihrer Gruppe** (außer bei den Top-Sendern, deren Reihenfolge fest ist).

### Behoben
- Lieblings-Sport: Anbieter richtig zusammengefasst – „Sky Go“ zählt zu Sky, „MS Sport“ zu MagentaSport, „M. Liga de Campeones“, „#Vamos“ und „Ellas“ zu Movistar, „Eurosport 360“ zu Eurosport, „(GT) MSG“ zu MSG; „One Championship“ ist nicht mehr ARD/ZDF.
- Eishockey-DEL wurde in spanischen Titeln in Großbuchstaben erkannt („EL REGRESO DEL GATO“).
- Der Zwischenspeicher der Senderlisten wächst nicht mehr mit jeder Adresse, über die ein Player Home Assistant aufruft (höchstens 16 Einträge).

## Unveröffentlicht

### Hinzugefügt
- **Kuratierte Playlist (Tab „Playlist“)**: nur gewählte Länder, gleiche Sender aus verschiedenen Paketen zusammengefasst (beste Quelle), bereinigte Namen, Gruppen nach Land und Anbieter, Filme und Serien nach Streaming-Dienst. Der Player meldet sich per Xtream Codes bei Home Assistant an; Streams werden direkt zum Anbieter weitergeleitet. Dazu M3U (`get.php`) und EPG (`xmltv.php`).
- EPG nur noch für Kategorien der Playlist-Länder, wenn die Playlist eingeschaltet ist.
- Sprache von Film- und Serienkategorien auch ohne Länderkürzel erkannt („GERMANY SERIE“, „ESPAÑA NETFLIX“, „ENGLISH KIDS“); Kategorien in arabischer oder anderer Schrift und Erwachseneninhalte bleiben draußen.
- Nach einem Update baut HA die Playlist beim Start mit den neuen Regeln neu.
- **Umfang je Land**: „Alle Sender“ oder „Sport + Top-Sender“ – zwei Gruppen je Land: die 10–20 wichtigsten Sender mit offiziellem Namen (z. B. BBC One, ITV1 · La 1, Antena 3 · ABC, CNN · Rai 1, Canale 5) und alle Sportsender, dazu die Sport-Events nach Anbieter. Top-Listen für DE, AT, CH, UK, US, ES, FR, IT, NL, PT, PL, TR; andere Länder bekommen nur Sport. Standard: Deutschland, Österreich und Schweiz komplett.
- **Filme und Serien je Land** wählbar (Standard: DE, AT, CH).
- **24/7-Kanäle** (Serien/Filme in Schleife) standardmäßig weggelassen, abschaltbar.
- **Gemessene Qualität im Sendernamen** (SD, HD, FHD, 4K), damit der Player sie erkennt – nur gemessen, nie laut Anbieter. **„Playlist messen“** prüft alle Quellen der festen Sender (zuerst die bisher beste) im Hintergrund; die Playlist übernimmt neue Werte laufend und nimmt die wirklich beste Quelle.
- **Übersicht „Playlist & System“** und neue Sensoren: Sender beim Anbieter und in der Playlist, Gruppen, Filme, Serien, Anteil fester Sender mit EPG, gemessene Qualität, Playlist-Stand, letzter Abruf durch einen Player (mit den letzten Adressen – fremde Zugriffe fallen auf), Ablauf des Anbieter-Kontos, belegte Verbindungen, Speicherbedarf (EPG, Cache, Filme/Serien, Playlist).
- **Messen nur, was sich lohnt:** je Gruppe mit 📏 oder alle Gruppen; gemessen wird die beste Quelle jedes festen Senders, eine Ersatzquelle nur, wenn sie laut Name mehr verspricht oder die beste nicht läuft. Ausgeblendete Gruppen und Events werden nie gemessen; mit Zeitschätzung.
- EPG wird nur noch für Kategorien gebaut, aus denen Sender in der Playlist landen (bei „Sport + Top-Sender“ deutlich weniger).
- Playlist-Tab übersichtlicher: Zugang einklappbar, Passwort und Links verdeckt (Kopieren geht immer), Länder mit Namen, Optionen gebündelt. Einstellungen antworten ohne die mehrere MB große Vorschau.

- **Gruppen nach Inhalt statt nach Anbieter:** Deutschland, Österreich und Schweiz (alle Länder mit allen Sendern) bekommen Top-Sender, Sport, Filme, Serien, Dokus & Wissen, Nachrichten, Kinder, Unterhaltung, Lifestyle & Reisen, Musik, Regional, Shopping. Statt „Öffentlich-Rechtlich“, „Private“, „Joyn“, „Prime“, „General“ … landet jeder Sender beim Inhalt; neue Sender ordnen Wörter im Namen oder die Kategorie des Anbieters ein.
- Doppelte unter anderem Namen werden ein Sender („Nitro“/„RTL Nitro“, „Kabel 1 Doku“/„Kabel Eins Doku“, „HR“/„Hessischer Rundfunk“, NDR-/SWR-/MDR-Regionalprogramme …); kaputte Anbieter-Namen repariert („Servus TV DE.tsCHLAND“).
- Events je Paket: „DAZN PPV“ und „DAZN PPV Sky Go“ → `Events: DAZN`, „DYN PPV“ und „DYN PPV Exclusive“ → `Events: DYN`.

- **Filme und Serien nach Sprache** statt nach Live-Land: eigene Auswahl im Panel mit allen Sprachen des Anbieters und der Zahl der Titel (Standard: Deutsch + Englisch). Bisherige Einstellungen werden übernommen, Englisch kommt dazu.
- **Gruppen weglassen:** Inhalts-Gruppen lassen sich samt Sendern abwählen; `Musik`, `Shopping` und `Religion` sind standardmäßig weg. Einzeln verschobene Sender bleiben.
- **Lieblings-Sport mit Rechte-Erkennung:** Wettbewerbe nach Wichtigkeit wählen. Nach jedem Lauf zählt das Tool im EPG, welcher Sender welchen Wettbewerb in den nächsten 8 Tagen live zeigt (ohne Wiederholungen, Magazine und kurze Sendungen), und sortiert die Sportsender nach Anbieter-Familie (DAZN 1, DAZN 2 … vor Sky …); die Event-Gruppen rücken mit. Das Panel zeigt die gefundenen Rechteinhaber. Ohne Treffer im EPG gilt eine kleine Rechte-Liste (Saison 2026/27).
- **Logos für jeden Sender:** quadratisch und einheitlich aus tv-logos, sonst iptv-org (auch über die EPG-ID), sonst vom Anbieter, sonst ein Kürzel. Home Assistant rendert sie einmal (Kachel hell/dunkel je nach Logo oder freigestellt), speichert sie und liefert sie unter `/xtream_epg_logo/…` aus – im Player (`stream_icon`, M3U `tvg-logo`), im Playlist-EPG und im Panel. Eigene Logo-Adresse je Sender möglich.
- **Eigenes EPG für die Playlist:** `xmltv.php` enthält nur noch einen Kanal je Playlist-Sender (Name aus der Playlist) und dessen Sendungen statt aller Sender der Länder-Kategorien; gzip, wenn der Player es versteht. Neu geschrieben nur, wenn sich EPG, Sender oder Namen ändern.
- **Kurz-EPG aus Home Assistant:** `get_short_epg` und `get_simple_data_table` kommen aus dem Playlist-EPG (mit „läuft gerade“ und Archiv-Kennzeichen) statt vom Anbieter, der das zugeordnete EPG nicht kennt.

- **EPG und Playlist in einem Lauf:** „Jetzt aktualisieren“ (und jeder geplante Lauf) baut nach dem EPG auch die Playlist – als letzte Phase „Playlist bauen“ im selben Fortschrittsbalken, statt unsichtbar danach. Laufzeit und Restzeit enthalten die Playlist.
- **Panel um die Playlist herum aufgebaut:** Start-Tab ist die *Playlist*, daneben *Status*; *EPG-Quellen*, *EPG-Zuordnung*, *Bildqualität* und *Debug* stehen abgesetzt unter „Details“. Die Playlist-Einstellungen sind einklappbare Abschnitte mit Kurzfassung (Zugang, Länder & Umfang, Lieblings-Sport, Darstellung, Bildqualität), Filme/Serien an/aus sitzt in der Karte „Filme & Serien“. Der Status zeigt zuerst Hinweise (auch zur Playlist), dann Playlist, EPG-Zuordnung und System; die EPG-Adresse für andere Player steht mit Playlist unter System.
- **Ein Debug-Report für alles:** Der Report im Tab Debug enthält jetzt auch die Playlist: Stand und Fehler, Einstellungen, Inhalt, feste Sender ohne EPG (mit ihren Quellen), Playlist-EPG, Logos (inkl. Sender ohne Logo), gefundene Sport-Rechteinhaber, Gruppen, Abrufe durch Player – ohne Zugangsdaten und IP-Adressen. Auch ohne bisherigen Lauf abrufbar.

### Sicherheit
- Logos: Die Logo-Adresse liefert nur Dateien aus, die Home Assistant selbst gerendert hat (feste Namensform); eine Anfrage löst nie einen Download aus. Logo-Downloads nie ins Heimnetz, höchstens 3 MB, Bilder über 25 Megapixel werden abgelehnt.
- M3U: Zeilenumbrüche in Sender- und Filmnamen des Anbieters werden entfernt, Dateiendungen geprüft – sonst ließen sich eigene Stream-Adressen einschleusen.

### Behoben
- Beim Öffnen des Panels kam „Playlist nicht lesbar“, wenn zuletzt der Tab Playlist offen war (die Playlist wurde abgefragt, bevor der Eintrag feststand).
- Deutsche Sender mit Zusatz in Klammern („DAZN 1 (WEB)“) wurden als US-Sender erkannt (DE = Delaware) und fehlten in der Playlist.
- Zwei Neubauten der Playlist konnten gleichzeitig laufen und dieselbe Sender-ID vergeben.
- Speichern der Playlist-IDs konnte fehlschlagen, wenn gleichzeitig neu gebaut wurde.
- Nach einem Neubau konnten Player kurz veraltete Listen aus dem Zwischenspeicher bekommen.
- Eine Gruppe ein zweites Mal umbenennen setzte sie auf den automatischen Namen zurück; ausgeblendete Gruppen wurden nach dem Umbenennen wieder sichtbar.
- „Nicht ins EPG“ im Tab Kanäle entfernte die Sender auch aus der Playlist.
- Fehler beim Speichern der Film-/Serienliste ließen die Playlist auf „Filme und Serien laden“ hängen.
- Playlist ausschalten baut das EPG wieder für alle Länder.
- Scheitert der EPG-Lauf, nachdem die Senderliste frisch geladen wurde, wird die Playlist trotzdem aktualisiert (neue und entfernte Sender warten nicht auf den nächsten erfolgreichen Lauf).

## 1.1.0 – 2026-12-18

Schwerpunkt **Treffsicherheit**: weniger falsche EPGs, mehr Sender mit EPG, Sportart und Wettbewerb bei PPV-Events.

### Hinzugefügt
- **PPV/Events: Sportart und Wettbewerb im Titel** („Rugby: Stade Français - Northampton Saints – Champions Cup“), sichtbar in jedem Player. Die Teams werden als ganze Wörter in den Spielplänen gesucht, unabhängig von Akzenten und Sprache („Dänemark“ = „Denmark“), auch wenn der Termin im Namen veraltet ist (Spielpläne der letzten 14 Tage). Fallback: Wettbewerb im Namen → bekanntes Team → Schlüsselwort.
- **Neue Wettbewerbe** für Spielpläne: Rugby (Champions Cup, Challenge Cup, URC, Premiership, Top 14, Six Nations), Saudi Pro League, Ligue 2, Serie B, League One/Two, Superliga DK, Super League GR, Brasileirão, Liga Profesional AR, A-League, J1 League, UEFA Nations League, WM und WM-Qualifikation, Copa Libertadores, CONCACAF Champions Cup, College Football, College Basketball, NBL.
- **Timeshift-Kanäle** (`+1`, `+6H`, `+24`): ohne eigenes EPG bekommen sie das EPG des Hauptsenders, um die Stunden verschoben. Neue Kennzahl „Timeshift“ im Panel.
- **Land der Quelle automatisch erkennen**: Quellen ohne Länderkennung in den IDs bekommen ihr Land aus den Sendern, die sie mit anderen Quellen teilen.
- Panel-Filter und Kennzahl **„Anderes Land“**, Debug-Abschnitt „Nur EPG aus anderem Land – nicht verwendet“, Land jedes Kandidaten in der Kanal-Ansicht.
- Zuordnungsart **„Namensvariante“** im Panel.

### Geändert
- **Kein EPG aus einem fremden Land mehr**: Findet sich ein Sender nur in Quellen eines anderen Landes („DE: Sky Sport NFL“ → britische „Sky Sports NFL“), wird dieses EPG nicht mehr verwendet. Internationale Sender (gleiches Programm in Quellen aus mindestens zwei Ländern) sind ausgenommen.
- **Land der Home-Assistant-Installation** entscheidet, wenn derselbe Sender in mehreren Länder-Kategorien steht. Alle Kopien bekommen dasselbe EPG; vorher hing das Ergebnis von der Reihenfolge der Playlist ab.
- **Gleichstand** zwischen Quellen: Die Quelle mit vollständigerem Programm gewinnt vor der Quelle mit nur wenigen Einträgen.
- **Titelvergleich** erkennt dieselbe Sendung auch bei sehr unterschiedlicher Schreibweise über gemeinsame markante Wörter. Übereinstimmende Quellen werden dadurch nicht mehr in getrennte Lager aufgeteilt.
- US-Lokalsender werden auch an Bundesstaat und Network erkannt („AZ: FOX 10“, „LA KATC ABC 3“).
- Qualitäts-Angaben (`LQ`, `MQ`, `3840P`, `60fps`) und `EAST`/`EU` werden beim Namensvergleich ignoriert. `PACIFIC`/`WEST` trifft nur noch den passenden Feed.

### Performance
- **Neuer Byte-Scanner statt XML-Parser** für Probe und Bau: Sendungen nicht benötigter Kanäle werden übersprungen, ohne sie zu parsen. Bei nach Kanal sortierten Quellen geschieht das blockweise, abgesichert durch eine Zählprobe; bei nach Zeit sortierten Dateien schaltet sich der Sprung automatisch ab. Benötigte Sendungen werden als Bytes übernommen. Nur Sport-Sendungen, die um Paarungen ergänzt werden, werden noch als XML-Objekt bearbeitet.
- Gemessen mit 51.500 Kanälen und 17 Quellen (~1 GB): **176 s → 51 s**; mit identischem Ergebnis (gleiche Zuordnungen, gleiche Sendungen, gleiche Titel und Beschreibungen).
- **Kleineres EPG:** Einrückungen und mehrfache Altersfreigaben fallen weg (US-Quellen: −27 % Dateigröße). `epg.xml` und `epg.xml.gz` werden gleichzeitig geschrieben, ein zweites Lesen zum Komprimieren entfällt.
- Arbeitsdateien enthalten nur noch Sendungen im Zeitfenster.
- Kanallisten: auch verschachtelte Quellen (Kanal, Sendungen, nächster Kanal …) werden mit dem Scanner gelesen. Höchstens 64 Anzeigenamen je Kanal (Schutz vor Datenmüll).
- Spielpläne werden **parallel zu den Quellen** geladen statt danach.
- Caches für wiederholte Namen, Zeitstempel und Titel; schnellere Ähnlichkeitssuche (Vorauswahl nach Ziffern) und weniger Vergleiche für die Panel-Vorschläge.

### Sicherheit
- Jede übernommene Sendung wird vor dem Schreiben mit expat auf Wohlgeformtheit geprüft (als Fragment ohne DTD, daher keine Entity-Expansion möglich). Ein kaputter Eintrag wird übersprungen, statt die ganze Quelle abzubrechen. Steuerzeichen und undefinierte Entities (`&nbsp;`) werden bereinigt.

### Behoben
- „SPORT1“ bekam das EPG von „SPORT1+“ (und ähnliche `+`-Paare). Varianten ohne `+` gelten jetzt nur als Notlösung.
- „France 24 AR“, „… AR“ und andere Sprachfassungen konnten das EPG des gleichnamigen Senders aus dem Ursprungsland bekommen.
- Spanische Quellen ohne Länder-IDs wurden für US- und lateinamerikanische Kanäle verwendet.
- US-Feeds mit Kennung `.us2` / `.us_locals1` wurden nicht als US erkannt.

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


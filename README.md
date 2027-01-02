<p align="center">
  <img src="assets/logo.png" alt="Xtream IPTV Hub" width="520">
</p>

<p align="center">
  <b>Dein IPTV-Anbieter, aufgeräumt: Playlist, Filme &amp; Serien und ein EPG, das stimmt – direkt aus Home Assistant.</b><br>
  <a href="https://hacs.xyz"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5?logo=homeassistantcommunitystore&logoColor=white" alt="HACS"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2024.11%2B-18BCF2?logo=homeassistant&logoColor=white" alt="HA">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-2.14.0-blue" alt="Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT"></a>
</p>

---

## ✨ Was macht Xtream IPTV Hub?

Xtream IPTV Hub (früher *Xtream EPG Hub*) macht Home Assistant zur Zentrale für deinen Xtream-Anbieter. Dein Player meldet sich bei Home Assistant an wie bei einem Anbieter – und bekommt eine aufgeräumte Liste statt zehntausender Sender:

* 📋 **Kuratierte Playlist:** nur deine Länder, jeder Sender einmal in der besten Quelle, saubere Namen, einheitliche Logos, Gruppen nach Inhalt (Top-Sender, Sport, Unterhaltung, Nachrichten …), Events je Paket – stündlich aktuell.
* 🎬 **Filme &amp; Serien:** nach Streaming-Dienst gebündelt (z. B. `DE | Dienst A`, `EN | Dienst B`), sonst in einheitlichen Genres, Titel bereinigt, Dubletten nur einmal; mit eigenem TMDB-Schlüssel kommen auch Titel aus Sammelgruppen zu ihrem Dienst.
* 🗓️ **EPG, das stimmt:** jeder Sender wird in bis zu 30 XMLTV-Quellen gesucht und **per Mehrheit anhand der echten Programme** zugeordnet – West-, +1-, UHD- und Sprachversionen bleiben eigene Sender. Sport-Titel bekommen echte Paarungen, Event-/PPV-Kanäle ein EPG aus dem Namen.
* 🔒 **Streams über Home Assistant**, auf Wunsch über einen HTTP-Proxy (z. B. ein VPN-Container) – der Player sieht die Zugangsdaten deines Anbieters nicht.
* 🎞️ **Bildqualität messen:** echte Auflösung statt Anbieter-Angabe, auf Wunsch im Sendernamen.
* 🧭 **Panel in der Seitenleiste** mit Live-Status, Hinweisen, Quellen-Vorschlägen, manueller Zuordnung und Debug-Report.

Wer nur das EPG braucht, nutzt die **EPG-URL** mit der Original-Liste des Anbieters: Die Kanal-IDs im erzeugten EPG sind die `epg_channel_id`s deines Anbieters – der Player ordnet automatisch zu, ganz ohne manuelles Mapping.

**Highlights**
* 🗳️ Mehrheitsentscheid über bis zu 30 XMLTV-Quellen anhand der tatsächlich laufenden Sendungen – nicht nur nach Namen
* ⚽ Sport-Titel mit echten Paarungen aus öffentlichen Spielplänen, Darts je Partie, Sportart als Kategorie
* 📅 EPG für Event-/PPV-Kanäle direkt aus dem Kanalnamen, freie Event-Slots als „Derzeit kein Event“
* 🧭 Zeigt, wo EPG fehlt, und schlägt getestete freie Quellen vor
* 🛡️ Robust im Dauerbetrieb: Wiederholungen, Cache, Prüfung jeder Datei, letztes gutes EPG bleibt bei Ausfällen erhalten

## 🚀 Installation

1. **HACS** → ⋮ → *Benutzerdefinierte Repositories* → URL dieses Repositorys, Kategorie **Integration**.
2. *Xtream IPTV Hub* installieren und Home Assistant **neu starten**.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Xtream IPTV Hub* → Server-URL, Benutzername, Passwort.
4. Links in der Seitenleiste erscheint **📺 IPTV Hub**. Unter **Playlist → Einschalten** Länder wählen; im Player „Xtream Codes“ wählen und Server, Benutzer und Passwort aus dem Panel eintragen – fertig! 🎉
5. Nur EPG gewünscht? Nach dem ersten Lauf (je nach Quellen ein paar Minuten) steht unter **Status → System** die **EPG-URL**, z. B.
   `http://homeassistant.local:8123/api/xtream_epg/<geheimer-token>/epg.xml` (auch als `epg.xml.gz`) – im Player zur Liste des Anbieters eintragen.

> ℹ️ Umbenannt von *Xtream EPG Hub*: Nur der angezeigte Name hat sich geändert. Domain (`xtream_epg`), Entitäten, Dienste, EPG-URL und Playlist-Zugangsdaten bleiben gleich – ein Update genügt.

## 🖥️ Das Panel „IPTV Hub“

Nur für Administratoren sichtbar. Ein Tool für beides: Die **Playlist** steht im Mittelpunkt, das EPG baut IPTV Hub dafür automatisch. Oben steht immer der **Live-Status** des Laufs (Senderliste → EPG → Playlist) mit Fortschritt und Phasen. Darunter zwei Hauptbereiche und – abgesetzt – die Details:

| Tab | Inhalt |
| --- | --- |
| 📋 **Playlist** (Start) | Zugang für den Player, Länder & Umfang, Gruppen, Lieblings-Sport, Darstellung (Logos, Qualität im Namen, 24/7), Bildqualität messen – jeweils einklappbar mit Kurzfassung. Darunter alle Sender (umbenennen, verschieben, ausblenden, Logo, Gruppen ordnen) und Filme & Serien (an/aus, Sprachen, Kategorien) |
| 🏠 **Status** | **Hinweise** mit Direktsprung (Playlist-Fehler, Sender ohne EPG, fehlgeschlagener Lauf, Quellen mit Problemen, passende freie Quelle, Konflikte), Kennzahlen der Playlist, der EPG-Zuordnung und des Systems (Konto, Verbindungen, Speicher, EPG-Adresse für andere Player) |
| 📡 *Details:* **EPG-Quellen** | Quellen verwalten, Vorschläge für fehlende Länder/Dienste, Verteilung nach Methode und Sicherheit |
| 📺 *Details:* **EPG-Zuordnung** | Alle Kategorien und Kanäle mit Suche, Filtern, Detailansicht und manueller Zuordnung |
| 🎞️ *Details:* **Bildqualität** | Echte Auflösung (SD, HD, FHD, 4K) einzelner Sender oder ganzer Kategorien messen und mit dem Namen vergleichen: „Sender 1 4K“ liefert nur 1080p → Vorschlag „Sender 1 FHD“ |
| 🧪 *Details:* **Debug** | Ein Report für alles – letzter Lauf und Playlist – zum Kopieren |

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
| 🧭 **Fehlende Quellen** | Zeigt, für welche Länder/Dienste (z. B. Mexiko, US-Lokalsender, arabischer Sport) die meisten Kanäle ohne EPG sind, und schlägt passende freie XMLTV-Quellen vor – ein Klick fügt sie hinzu (bei 30 Quellen ist Schluss: dann nennt das Panel die Quellen, die am wenigsten liefern). Ohne Zutun testet IPTV Hub nach jedem Lauf selbst die vielversprechendsten davon (höchstens 2 je Lauf) und behält eine Quelle nur, wenn sie mindestens 5 Sendern als einzige Quelle EPG bringt – im Quellen-Tab als „automatisch“ markiert, Verlauf im Debug-Report. **📋 Kanäle ohne EPG kopieren** liefert alle Kanäle ohne Treffer als Text, nach Kategorie, für die Suche nach weiteren Quellen |
| ✋ **Manuell zuordnen** | „Verwenden“ neben einem Kandidaten oder eine eigene Kanal-ID eintragen – gilt ab dem nächsten Lauf |

## 🧠 So funktioniert die Zuordnung

### 1️⃣ Kandidaten suchen – in jeder Quelle einzeln

* ✋ **Manuell** (Panel oder Dienst `xtream_epg.set_override`) – hat immer Vorrang.
* 🆔 **EPG-ID**: `epg_channel_id` des Providers == Kanal-ID in der Quelle.
* 🔤 **Name**: normalisiert – Qualitäts-Angaben (`LQ`, `ᵁᴴᴰ 3840P`, `60fps`) werden ignoriert, Länder-Präfixe in allen gängigen Schreibweisen (`DE:`, `|DE|`, `[DE]`, `DE ▎`, `┃DE┃`, `4K | DE |`, `VIP DE:` …) **und beliebige Anbieter-Kürzel** (`XY:`, `XYZ+:`, `A&B:`, `PL VIP:` …), hochgestellte Tags (`ᴿᴬᵂ ⁶⁰ᶠᵖˢ ⱽᴵᴾ`), HD/FHD/4K/1080p, Umlaute, Sonderzeichen; „Sender Germany“ = „Sender (DE)“ = „Sender“ (aber „Sender Austria“ passt nur zu einem österreichischen Kanal). Bis zu 4 passende IDs pro Quelle werden berücksichtigt.
* 🚫 Platzhalter-EPG-IDs des Anbieters (`null`, `none`, `0`, `TS` …) werden ignoriert – ebenso IDs, die der Anbieter für viele völlig verschiedene Sender vergibt, und IDs, die dem Namen widersprechen („Sport1+“ mit der ID von „Sport1“, „Bundesliga 3“ mit der von „Bundesliga 2“).
* 🌍 Steht kein Land im Namen, liefert die Kategorie den Hinweis (`DE| FILME` → `.de` bevorzugt). US-Lokalsender erkennt IPTV Hub auch an Bundesstaat, Network und Rufzeichen (`AZ: <Network> 10`, `<Rufzeichen> <Network> 3`). **Gleicher Name in zwei Ländern = zwei Sender**, jeder mit dem EPG seines Landes. Ist kein Land bekannt und kennen die Quellen den Namen aus mehreren Ländern, wird nicht geraten.
* 🗺️ **Quellen ohne Länderkennung** (z. B. reine Namen als IDs) bekommen ihr Land automatisch aus den Sendern, die sie mit anderen Quellen gemeinsam haben.
* 🔤 **Namensvarianten** (`Sender AR` → `Sender`) gelten nur als Notlösung. **„Sender 1“ und „Sender 1+“ teilen sich nie ein EPG** (`HD+` ist nur der Empfangsweg und zählt wie `HD`). Eine Variante mit Länderkürzel muss aus dieser Region stammen („Nachrichten 24 AR“ ≠ die französische Fassung desselben Senders). Füllwörter am Ende („TV“, „Network“, „Channel“, „Fernsehen“), ein führendes „The“, ein angeklebtes „HD“ und die Plattform-Klammer einer Quelle („Sender (Plattform US)“) gelten ebenfalls nur als Variante: Sie zählen nur, wenn kein genauer Name Programm hat.
* 📡 Feed-Kennungen werden beachtet: `EAST`/`EU` wird ignoriert, `PACIFIC`/`WEST` darf nur den Pacific-/West-Feed treffen.
* ⏱️ **Timeshift-Kanäle** (`+1`, `+6H`, `+24`) ohne eigenes EPG bekommen das EPG des Hauptsenders, um die Stunden verschoben (Kanal-ID `…+6h`).
* 🔁 Bekannte Umbenennungen von Sendern werden berücksichtigt (alter und neuer Name gelten als gleich).
* 🧾 **Trennzeilen** (`##### SPORT #####`) werden ausgeblendet; **Events/PPV/24-7/Radio** zählen nicht zur Abdeckung, da sie meist kein EPG haben.
* 〰️ **Ähnlicher Name** (pro Quelle, wenn dort nichts Exaktes gefunden wurde): Ähnlichkeit ≥ Schwellwert (Standard 0.90) **und** nur reine Schreibweise – fehlende oder doppelte Buchstaben, ein Füllwort. Andere Ziffern, Zusätze (+, Extra, News …) oder ausgetauschte Wörter gelten als anderer Sender und erscheinen höchstens als Vorschlag.

📖 Alle Regeln mit Beispielen: [docs/zuordnung.md](docs/zuordnung.md)

### 2️⃣ Programme vergleichen

Für jeden Kandidaten werden die Sendungen im Zeitfenster gezählt und die **nächsten 3 Sendungen** gelesen.

* 🕳️ Findet eine Quelle den Kanal, hat aber **kein Programm** → Kandidat wird verworfen („leer“).
* 🪧 Nur **Platzhalter** („No Data“, „SIGN OFF“, „TimeShift 12“) → verworfen.
* 📑 Liefert eine Quelle **dasselbe Programm für mehrere verschiedene Sender** (Füllmaterial) → verworfen, lieber kein als ein falsches EPG.
* 🌐 **Nur EPG aus einem anderen Land** (der deutsche Ableger eines Senders ist nur als britische Fassung bekannt) → nicht verwendet, denn Programm und Sprache sind dort meist andere. Ausnahme: internationale Nachrichtensender, bei denen Quellen aus **mindestens zwei Ländern** dasselbe zeigen. Solche Kanäle stehen im Panel unter dem Filter **„Anderes Land“** und lassen sich bei Bedarf manuell zuordnen.

### 3️⃣ Mehrheitsentscheid 🗳️

Kandidaten, deren nächste Sendungen übereinstimmen (Startzeit ± 5 min und ähnlicher Titel – unterschiedliche Schreibweisen wie „Live: FC Heimstadt - SV Gaststadt“ und „Fußball: Liga - FC Heimstadt München - Gaststadt“ werden über gemeinsame markante Wörter erkannt; Quellen mit falscher Zeitzone, also ±1–2 h versetzt, werden erkannt), zeigen auf denselben Sender.
Die Gruppe mit den **meisten unabhängigen Quellen** gewinnt (gespiegelte Quellen mit gleicher ID und gleichen Daten zählen nur einmal) – sagen 2 Quellen „X“ und 1 Quelle „Y“, wird **X** genommen, auch wenn „Y“ aus der Quelle mit höchster Priorität stammt.
🗳️ **Abstimmen dürfen höchstens 5 Quellen** – die 5 mit höchster Priorität, die den Kanal mit echtem Programm liefern (ungerade Zahl, damit zwei Lager nie gleichauf liegen). Weitere Quellen füllen nur noch Lücken, wenn sie dem Gewinner zustimmen.
Bei Gleichstand (z. B. 2:2:1 bei drei verschiedenen Programmen) gewinnt zuerst die eigene EPG-ID bzw. das passende Land (der **deutsche** Sender in der Sendepause schlägt den gleichnamigen Sender aus **Neuseeland**), dann echtes Programm vor „Sendepause“, dann Methode (ID > Name > Namensvariante > ähnlich), dann die Quelle mit **mehr Programm** (vollständiger EPG statt weniger Einträge) und zuletzt die Quellen-Priorität; das Panel markiert solche Kanäle als **Konflikt**.

### 4️⃣ EPG bauen 🧩

Die gewinnenden Quellen werden **zusammengeführt**: Die Quelle mit höchster Priorität liefert zuerst, die anderen füllen nur **Lücken** – am Ende, am Anfang und mittendrin (ab 30 Minuten).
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
`LIVE | LAND A - LAND B | SPIEL UM PLATZ 5 | Fri 18 Dec 14:50 CET (DE) | EXCLUSIVE | DE: PPV 1`
Daraus wird **„Fußball: Land A - Land B – Weltmeisterschaft“** (Untertitel „Spiel um Platz 5“) von 14:50 bis 17:50 und davor bis zu 48 h **„Demnächst: Fußball: Land A - Land B – Weltmeisterschaft“**. Sportart und Wettbewerb stehen damit **direkt im Titel** – sichtbar in jedem Player.
Erkannt werden u. a. `Fri 18 Dec 14:50 CET`, `Sat Dec 19 7:30PM ET`, `19.12. 18:30` und `2026-12-19 20:30`; Zeitzonen-Kürzel (CET, GMT/BST, ET, PT …) werden umgerechnet, ohne Kürzel gilt die Zeitzone von Home Assistant.
**Woher kommen Sportart und Wettbewerb?** In dieser Reihenfolge:
1. **Spielplan**: Beide Teams werden in den Spielplänen gesucht – als ganze Wörter, unabhängig von Schreibweise und Sprache („Équipe“ = „Equipe Stadt“, „Dänemark“ = „Denmark“), bevorzugt zum Termin aus dem Namen, sonst aus den letzten zwei Wochen und dem aktuellen Monat.
2. **Wettbewerb im Namen** (Name der Liga oder des Turniers).
3. **Ein bekanntes Team** im Namen → dessen Sportart.
4. **Schlüsselwörter** (Rugby, Darts, Kampfsport …).

Abgedeckt sind u. a. Fußball (Top-Ligen, 2. Ligen, Pokale, Europapokale, Welt- und Kontinentalturniere), Rugby (europäische Ligen und Turniere), US-Sport inkl. College Football/Basketball, Eishockey und Darts. Zusätzlich stehen Sportart und Wettbewerb im Untertitel, am Anfang der Beschreibung und als `<category>`.

**Ohne Termin im Namen** wird keine Uhrzeit erfunden:
* Nennt der Name ein eindeutiges Event (Status wie `LIVE`/`NEXT` oder eine Paarung `A - B` / `A vs. B`), wird zuerst der Spielplan nach dieser Paarung durchsucht → echte Anstoßzeit.
* Sonst gibt es für die nächsten 24 h Blöcke mit dem Event-Titel und dem Hinweis **„Sendezeit unbekannt“** (bei `NEXT` als „Demnächst: …“); der nächste Lauf erneuert sie.
* Reine Kanalnamen (`DE: PPV 4`, `DE: LIGA REPLAY 1`) und beendete Events (`ENDED | …`) bleiben leer.

Ein vergangener Termin bedeutet, dass der Anbieter den Namen noch nicht aktualisiert hat. Nur für Events **ohne** gefundenes EPG, abschaltbar unter **Konfigurieren**.

## ⚙️ Einstellungen

* **Panel → Quellen**: Liste, Reihenfolge, an/aus. Unterstützt `.xml` und `.xml.gz` per `http(s)` oder lokal aus `/config/xtream_epg/local/`.
* **Integration → Konfigurieren**: Aktualisierungsintervall, Tage zurück/voraus, unscharfe Suche und Schwellwert, Sport-Paarungen an/aus, Event-EPG aus Kanalnamen an/aus.

> 💡 Das Panel schlägt je Land und je Dienst getestete freie XMLTV-Quellen vor – darunter Community-Projekte, Länder-Sammlungen und Quellen für kostenlose Streaming-Sender. Alle Vorschläge wurden an einer großen, echten Kanalliste geprüft: nur Dateien mit echtem, aktuellem Programm. Mehr Quellen = bessere Mehrheitsentscheidungen.
>
> Kein freies EPG gibt es in der Regel für anbietereigene Schleifen- und Event-Kanäle von Streaming-Diensten (nummerierte „Film 1–5“-, „Event 1–9“- oder „Highlights“-Kanäle).
>
> 📡 **US-Lokalsender** werden über das Rufzeichen zugeordnet („Sender 4 (WXYZ) Stadt“ → `WXYZ-DT.us_locals1`). Quellen, in denen Kanal und Sendungen abwechselnd stehen, werden vollständig gelesen.
>
> 🛠️ **Eigene Quelle bauen:** Der [iptv-org/epg](https://github.com/iptv-org/epg)-Grabber (Docker) holt Programme von über 200 Programm-Webseiten und stellt eine `guide.xml` per URL bereit – die URL einfach als Quelle eintragen.

## 📋 Kuratierte Playlist

Aus der kompletten Xtream-Liste (oft zehntausende Sender) entsteht eine aufgeräumte Auswahl, die bei jedem Lauf automatisch aktuell bleibt. Dein Player meldet sich dafür **bei Home Assistant an wie bei einem Anbieter** (Xtream Codes) – Live, Filme, Serien und EPG kommen von dort.

* 🌍 **Nur deine Länder** (z. B. Deutschland, Spanien, Großbritannien, USA). Für alle anderen Kategorien wird auch kein EPG mehr gesucht – die Läufe werden deutlich schneller.
* 🧩 **Gleiche Sender nur einmal:** Steckt derselbe Sender in mehreren Paket-Kategorien und als `(MOBILE)`-Variante, gibt es **einen** Eintrag. Direkt darunter stehen weitere Versionen, bis zu 2 je Bildqualität (4K, FHD, HD, SD; einstellbar 1–3 oder nur die beste): „Sender 4K“, „Sender 4K (2)“, „Sender FHD“ … Die übrigen bleiben Ersatzquellen. Die Reihenfolge richtet sich nach der Qualität – gemessen im Tab Bildqualität, sonst laut Name; Quellen mit Fehler rutschen nach hinten.
* 🏷️ **Saubere Namen:** ohne Länder-Präfix, Qualitäts- und Anbieter-Tags, mit richtiger Schreibweise („DE: SENDER EINS GOLD ᴴᴰ“ → „Sender Eins Gold“).
* 🗂️ **Gruppen nach Inhalt:** Länder mit allen Sendern bekommen `DE | Top-Sender` (in Deutschland eine Rangliste mit rund 100 Sendern – Anzahl einstellbar, einzelne Sender per ☆/★ dazu oder heraus), `Sport`, `Unterhaltung` (Filme, Serien und Shows – Pay-TV-Sender zuerst), `Dokus & Wissen`, `Nachrichten`, `Kinder`, `Lifestyle & Reisen`, `Regional` (`Musik`, `Shopping`, `Religion` sind standardmäßig abgewählt und fallen samt Sendern weg) – egal aus welchem Paket ein Sender kommt (die Film- und Serienkanäle eines Pay-TV-Pakets → Unterhaltung, seine Sportkanäle → Sport). Sender ohne EPG stehen am Ende ihrer Gruppe. Regionalsender lassen sich nach Bundesland wählen, Replay-Kanäle („Liga Replay“) bleiben standardmäßig draußen. Events zeigen nur Aktuelles: beendete, leere Slots, Platzhalter-Termine und Events mehr als 7 Tage voraus fallen weg; jede Stunde gleicht IPTV Hub die Senderliste ab (ohne EPG-Lauf), neue Events bekommen ihr EPG sofort aus dem Namen. Neue Sender ordnet ein Wort im Namen („Kids“, „News“, „Doku“ …) oder die Kategorie des Anbieters ein. Doppelte unter anderem Namen (Kurzname = Langname des Senders, Abkürzung = ausgeschriebener Name) werden ein Sender. Events stehen je Paket in `Events: <Paket>`, Zusätze wie „Exclusive“ oder ein Plattformname trennen nicht mehr.
* ✋ **Alles anpassbar** im Panel: Sender umbenennen, in eine andere oder neue Gruppe verschieben, ausblenden; Gruppen umbenennen, ausblenden und per ▲▼ sortieren. Die Sender-IDs bleiben stabil – Favoriten im Player gehen nicht verloren.
* ⚽ **Lieblings-Sport:** Wettbewerbe nach Wichtigkeit wählen (z. B. eine Fußball-Liga, Motorsport). Nach jedem Lauf zählt das Tool im fertigen EPG, **welcher Sender welchen Wettbewerb in den nächsten Tagen live zeigt** – wer eine Liga überträgt, hat gerade die Rechte. Danach werden die Sportsender sortiert: zuerst die Anbieter-Familie des liebsten Wettbewerbs (Sender 1, Sender 2 …), dann die des nächsten; die Event-Gruppen rücken mit. Das Panel zeigt, was gefunden wurde („Liga → Sender (12×)“). Findet das EPG nichts (Sommerpause), gilt eine kleine Rechte-Liste als Notlösung.
* 🖼️ **Ein Logo für jeden Sender:** quadratisch und einheitlich – aus [tv-logos](https://github.com/tv-logo/tv-logos) (moderne, freigestellte Logos), sonst aus der [iptv-org-Datenbank](https://github.com/iptv-org/database) (auch über die EPG-ID), sonst vom Anbieter; ohne jedes Logo ein schlichtes Kürzel. Home Assistant setzt sie auf eine Kachel (helle Logos dunkel, sonst hell; oder freigestellt), speichert sie und liefert sie selbst aus. Eigene Logos per „Logo“ am Sender.
* 🎬 **Filme und Serien** der gewählten Sprachen (eigene Auswahl, unabhängig von den Live-Ländern, z. B. Deutsch + Englisch), nach Streaming-Dienst gebündelt (`DE | Dienst A`, `EN | Dienst B` …), Titel bereinigt („DE - TITEL - 2022 [4K]“ → „Titel (2022)“), doppelte Filme nur einmal in bester Qualität. Gruppen nach Bildqualität (4K, Bluray, 3D) gibt es nicht: solche Titel stehen beim Dienst, sonst unter `Filme` bzw. `Serien`; Kategorien ohne Dienst kommen in einheitliche deutsche Genres – in jeder Sprache gleich benannt (`Action`, `Komödie`, `Horror`, `Thriller & Krimi`, `Sport`, `Weihnachten`, `Reihen & Sammlungen`, `Telenovelas & Soaps` …; „Películas Terror“ → `ES | Horror`, „Soccer Hockey“ → `EN | Sport`, „Studio Ghibli“ → `Reihen & Sammlungen`). Allgemeine Gruppen, Jahrgänge und Neuerscheinungen („Serie“, „Filme 2025/2026“, „New Release“, „Subtitles“) heißen einheitlich `Filme`/`Serien`; Gruppen mit weniger als 10 Titeln gehen darin auf. Mit eigenem, kostenlosem TMDB-Schlüssel kommen Titel aus `Filme`/`Serien` zu ihrem Abo-Dienst: übernommen wird nur ein Treffer mit gleichem Titel (übersetzt oder Original) bzw. passendem Jahr, abgefragt im Land der Sprache; bremst TMDB oder ist gestört, folgen die Titel später, statt als „ohne Dienst“ gemerkt zu werden. Das Panel zeigt, wie viele Titel geprüft und zugeordnet sind.

**Umfang je Land:** *Alle Sender* (Standard für Deutschland, Österreich, Schweiz) oder *Sport + Top-Sender*: eine Gruppe mit den 10–20 wichtigsten Sendern des Landes (offizieller Name, die großen Voll- und Nachrichtenprogramme) und eine mit allen Sportsendern, dazu die Sport-Events nach Anbieter. Oder *Nur Sport*: nur Sportsender und Sport-Events. 24/7-Kanäle bleiben standardmäßig draußen.

**Qualität im Namen:** Bei Sendern mit nur einer Version kommt nur **gemessene** Qualität an den Namen („Sender FHD“), denn die Angabe des Anbieters stimmt oft nicht. Bei mehreren Versionen steht bis zur Messung die Angabe des Anbieters da, sonst wären sie nicht zu unterscheiden. Gemessen wird gezielt: je Gruppe (📏) oder alle Gruppen, jeweils jede gezeigte Version der festen Sender und eine weitere Ersatzquelle nur, wenn sie mehr verspricht oder die beste nicht läuft. Events und ausgeblendete Gruppen werden nie gemessen, Gemessenes nie wiederholt. Die Messung belegt die Verbindung zum Anbieter; die Playlist übernimmt die Werte laufend.

**Status:** Die Karten *Playlist* und *System* und eigene Sensoren zeigen Sender, Gruppen, Filme, Serien, EPG-Anteil, Playlist-Stand, letzten Abruf durch einen Player, Ablauf des Anbieter-Kontos, belegte Verbindungen und den Speicherbedarf.

**Einrichten:** Panel → Playlist → *Einschalten*, Länder wählen. Im Player „Xtream Codes“ wählen und Server, Benutzer und Passwort aus dem Panel eintragen. Zusätzlich gibt es einen M3U-Link (`get.php`) und den EPG-Link (`xmltv.php`).

**Eigenes EPG für die Playlist:** `xmltv.php` liefert nicht das große EPG mit allen Sendern der Länder-Kategorien, sondern **genau einen Kanal je Playlist-Sender** (mit dem Namen aus der Playlist) und nur dessen Sendungen – komprimiert, wenn der Player gzip versteht. Auch das Kurz-EPG im Player (`get_short_epg`, `get_simple_data_table`) beantwortet Home Assistant daraus selbst; der Anbieter kennt das zugeordnete EPG nicht.

**So funktioniert es:**
* Listen (`player_api.php`) liefert Home Assistant. Film-, Serien- und Sendungs-Infos holt es beim Anbieter ab.
* **Streams laufen über Home Assistant** (Panel: *Streams über Home Assistant leiten*), der Player sieht die Zugangsdaten deines Anbieters nicht. Ausgeschaltet wird per Weiterleitung direkt beim Anbieter abgespielt.
* 🎬 **Filme, Serien und Aufnahmen laufen nach einem Abriss weiter:** Trennt der Anbieter die Verbindung oder liefert 15 Sekunden nichts, holt Home Assistant den Rest ab derselben Stelle. Das geht nur, wenn der Anbieter Spulen unterstützt und die Datei dieselbe ist. Sonst wird die Verbindung zum Player geschlossen, damit er nicht endlos wartet.
* 🛡️ **Schutz vor Teil-Listen:** Schickt der Anbieter plötzlich weniger als die Hälfte der Sender, Filme oder Serien, bleibt die gespeicherte Liste bis zu 24 Stunden erhalten. Danach gilt die kleinere.
* 🪶 **Schlanke Film- und Serienlisten:** Besetzung, Regie, Trailer und Hintergrundbilder fehlen in der Gesamtliste, lange Beschreibungen sind gekürzt. Vollständig stehen sie in den Infos, die der Player beim Öffnen eines Titels abruft.
* 🔒 **Mit VPN:** In den Integrationsoptionen unter *Proxy für Verbindungen zum Anbieter* einen HTTP-Proxy eintragen, z. B. einen VPN-Container mit HTTP-Proxy (`http://<proxy-ip>:<port>`). Dann gehen Anmeldung, Listen, Anbieter-EPG und Streams über das VPN. Ist der Proxy aus, schlagen sie fehl, statt über den Heimanschluss zu laufen.
* 🧩 **Browser-Player:** Die Schnittstelle sendet CORS-Header. Der Player bzw. sein Connector muss Home Assistant **und** den Server deines Anbieters erreichen dürfen.

**Streams laden dauernd oder ruckeln?** Im Tab *Debug* steht unter „Streams über Home Assistant“ für jede der letzten 30 Wiedergaben, wie schnell der Anbieter geliefert hat, wie lang die längste Lücke war und ob es an Anbieter/VPN oder an Player/WLAN lag. Bei „Schüben“ hilft ein größerer Puffer im Player. Bei „Aussetzer bei Anbieter/VPN“ zuerst einen anderen VPN-Server probieren: mit eingetragenem Proxy läuft jeder Stream durch diesen einen Server.

**Sicherheit:** Eigene, zufällige Zugangsdaten je Playlist (im Panel erneuerbar), Vergleich in konstanter Zeit, falsche Anmeldungen zählen für die IP-Sperre von Home Assistant (`ip_ban_enabled`). Ohne eingeschaltete Playlist antworten die Adressen nicht. Nur bei ausgeschalteter Durchleitung sieht der Player die Zugangsdaten deines Anbieters (sie stehen in der Stream-Adresse) – nur eigene Geräte verwenden.

**Grenzen:** Ein Ausfall der besten Quelle wird erst beim nächsten Lauf bzw. nach einer Bildqualitäts-Prüfung umgangen, nicht während der Wiedergabe. Sender ohne zugeordnetes EPG bekommen das Kurz-EPG weiterhin vom Anbieter. Logos und die Logo-Verzeichnisse (einmal pro Woche, ca. 8 MB) lädt Home Assistant aus dem Internet; die Logos gehören ihren Sendern.

## 🎞️ Bildqualität prüfen

* Kategorie oder Suche wählen und **Prüfen** klicken – bis zu 500 Sender pro Durchgang (die Schaltfläche zeigt dann „Nächste 500 von …“; danach einfach erneut starten), nacheinander, jederzeit zu stoppen. Geprüft wird nur auf Klick, nie automatisch.
* Gemessen wird mit `ffprobe` (in Home Assistant OS und Container enthalten) aus den ersten Sekunden des Streams.
* **Belegt eine Verbindung** deines Anbieters. Sind alle belegt, startet die Prüfung nicht; nach fünf Ablehnungen in Folge bricht sie ab. Läuft eine Wiedergabe über Home Assistant, pausiert die Prüfung und macht danach weiter. Geräte, die direkt beim Anbieter schauen, erkennt sie nur beim Start.
* `WEB` und `MOBILE` (in Klammern oder am Ende) gelten als „ohne Angabe“ und werden im Vorschlag durch die gemessene Qualität ersetzt.
* Vorschläge sind nur Vorschläge: Den Namen im Player bestimmt die Playlist des Anbieters. **Liste kopieren** liefert alle Ergebnisse als Tabelle.
* Gemessen wird die Auflösung des Streams. Hochskaliertes Bild (z. B. HD-Material in einem 4K-Stream) lässt sich so nicht erkennen.

## 🛠️ Dienste

| Dienst | Zweck |
| --- | --- |
| `xtream_epg.refresh` | EPG sofort neu bauen |
| `xtream_epg.set_override` / `clear_override` | Manuelle Zuordnung setzen / löschen (`provider_key` = EPG-ID oder Name, `source_channel_id` = ID aus einer Quelle, `country` = optional nur für dieses Land, z. B. `at`) |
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
  - alias: "IPTV Hub: EPG-Fehler melden"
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
* 🚀 **Bis zu 4 Quellen gleichzeitig laden**; große Listen gehen gepackt an den Player, wenn er das unterstützt.
* 🔁 **Bis zu 3 Versuche** bei Zeitüberschreitung, Verbindungsabbruch oder HTTP 5xx/429, ein zweiter bei abgeschnittenen Dateien.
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

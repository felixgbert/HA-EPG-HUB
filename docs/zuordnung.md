# Wann sind zwei Sender derselbe?

Grundsatz: **Ein falsch zusammengeführter Sender ist schlimmer als ein nicht erkannter.** Ist etwas unklar, bleiben Sender getrennt; das Panel zeigt dann Vorschläge. Die Regeln stehen in `identity.py` (Identität), `matcher.py` (Suche), `consensus.py` (Entscheidung) und `lineup.py` (Playlist).

## Was trennt, was nicht

| Unterschied | Ergebnis | Beispiel |
| --- | --- | --- |
| Leerzeichen, Bindestrich, Groß/Klein, Umlaut | gleich | `SPORT1`, `Sport 1`, `SPORT-1` |
| Bildqualität, Empfangsweg, `HD+` | gleich | `RTL`, `RTL FHD`, `RTL HD+` |
| `Sport`/`Sports`, `&`/`+` zwischen zwei Wörtern | gleich | `Crime & Investigation` |
| `+`, `Plus`, `⁺` am Ende | **getrennt** | `SPORT1`, `SPORT1+` |
| Nummer, Extra, News, Gold … | **getrennt** | `RTL`, `RTL 2` |
| Land im Präfix, in der Kategorie oder im Namen | **getrennt** | `DE: SPORT1`, `AT: SPORT1`, `SPORT1 AUSTRIA` |
| `HD` mit eigenem Programm in einer Quelle | **getrennt** | siehe unten |

**HD:** „SPORT1“ und „SPORT1 HD“ sind fast immer derselbe Sender. Nur wenn eine Quelle beide als eigene Kanäle mit verschiedenem Programm führt, werden sie getrennt – im EPG und in der Playlist.

## Reihenfolge der Merkmale

1. **Manuelle Zuordnung** – gewinnt immer. Über den Namen gesetzt gilt sie nur für das Land dieses Senders.
2. **EPG-ID des Anbieters** – außer sie widerspricht dem Namen (Zusatz, Nummer) oder nennt ein fremdes Land, während eine Quelle den Namen im eigenen Land kennt.
3. **Genauer Name im eigenen Land.** Quellen aus Nachbarländern (z. B. Österreich für Deutschland) zählen nur, wenn keine Quelle den Sender im eigenen Land kennt.
4. **Namensvariante** (Füllwort wie „TV“) – nur ohne genauen Treffer.
5. **Ähnlicher Name** – nur, wenn der Unterschied reine Schreibweise ist.

Unter den verbliebenen Kandidaten entscheidet die Mehrheit anhand der Sendungen.

**Kein Land bekannt:** Kennen die Quellen den Namen nur aus einem Land, passt er. Bei mehreren Ländern wird nur zugeordnet, wenn dort dasselbe Programm läuft (internationale Sender).

**Streaming-Kanäle** (Prime, Joyn, Pluto …) dürfen bei genau gleichem Namen das EPG eines anderen Landes nutzen, weil dort meist dasselbe läuft.

**Zeitversetzte Sender** („E4 +1“, „ATV +6H“): Zuerst zählt ein eigenes EPG unter genau diesem Namen. Gibt es keins, gilt das des Hauptsenders, um den Versatz später. Trägt der Sender die EPG-ID des Hauptsenders, wird sie nicht als seine eigene gewertet; eine ID, die den Versatz selbst nennt (`E4plus1.uk`), schon. Ohne Leerzeichen („E4+1“) gilt das nur für britische und irische Sender, weil „1+1“ anderswo ein Name ist. Russische Fassungen („+2“, „+7“) werden nicht verschoben.

**Falsche Zeitzone:** Zeigt eine Quelle dasselbe Programm um ein oder zwei Stunden verschoben, bestätigt sie den Sender, liefert aber kein EPG. Welche Zeit stimmt, sagt die Mehrheit der Quellen, bei Gleichstand die mit der höheren Priorität.

## Umstellung auf neue Regeln

Zuordnungen werden bei jedem Lauf neu berechnet, nie von Hand umgeschrieben. Ändern sich die Regeln (`MATCH_RULES` in `engine.py`), passiert beim nächsten Start:

1. Ein Lauf startet sofort statt erst nach Ablauf des Intervalls.
2. Der bisherige Stand wird als `…_zuordnung_vorher.json` gesichert.
3. Die Unterschiede stehen in `…_korrekturen.json` und im Debug-Report.

Manuelle Zuordnungen und alle Einstellungen der Playlist bleiben unverändert. **Zurück:** ältere Version installieren und einen Lauf starten – sie berechnet ihre Zuordnungen wieder selbst. Nur manuelle Zuordnungen, die ab 2.10 mit Land gespeichert wurden (`sport1@at`), kennt sie nicht.

Bei Änderungen an der Namensbildung der Playlist zusätzlich `RULES_VERSION` in `lineup_manager.py` erhöhen.

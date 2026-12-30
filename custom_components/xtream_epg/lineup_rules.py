"""Regeln fuer die kuratierte Playlist: Anbieter-Gruppen je Land, Schreibweisen, Streaming-Dienste (Daten, keine Logik).

Muster sind regulaere Ausdruecke auf den Vergleichsschluessel eines Senders: klein, ohne Umlaute und Sonderzeichen,
Woerter mit Leerzeichen getrennt ("Sat.1 Gold" -> "sat 1 gold", "n-tv" -> "n tv"). Die Reihenfolge der Muster ist
auch die Reihenfolge der Sender in der Gruppe; nicht erfasste Sender folgen alphabetisch.
"""
from __future__ import annotations

# Land -> [(Gruppe, [Muster ...]), ...]; erste passende Gruppe gewinnt
BRANDS: dict[str, list[tuple[str, list[str]]]] = {
    # Deutschland, Oesterreich, Schweiz: Gruppen nach Inhalt (die wichtigsten Sender stehen in TOP -> "Top-Sender").
    # Die Reihenfolge der Gruppen ist die in der Playlist (siehe GENRES); nicht erfasste Sender ordnen
    # GENRE_WORDS und die Kategorie des Anbieters zu.
    "de": [
        ("Sport", [
            r"^sky sport news", r"^sky sport bundesliga", r"^sky sport top event", r"^sky sport premier league",
            r"^sky sport f1", r"^sky sport tennis", r"^sky sport golf", r"^sky sport mix", r"^sky sport nfl",
            r"^sky sport \d", r"^sky sport austria", r"^sky ?go sport", r"^sky sport", r"^dazn 1", r"^dazn 2",
            r"^dazn", r"^eurosport 1", r"^eurosport 2", r"^eurosport", r"^magenta ?sport", r"^sport ?1\b(?! my team)",
            r"^sportdigital", r"^dyn\b", r"^blue sport", r"^more than sports", r"^motorvision", r"^auto motor",
            r"^sportdeutschland", r"^ran\b", r"^bundesliga", r"^dfb ?tv", r"^fc bayern", r"^laola", r"^red bull",
            r"^tennis", r"^golf", r"^ms golf", r"^ms sport", r"^fussball", r"^sporttotal", r"^nfl", r"^mlb",
            r"^unbeaten", r"^fifa", r"^clipmyhorse", r"^edge sport", r"^esports? ?one", r"^espo ts1", r"my team tv",
            r"^scooore", r"^mavtv"]),
        ("Unterhaltung", [  # Filme, Serien und Shows in einer Gruppe: Pay-TV-Marken zuerst, dann der Rest
            r"^sky one", r"^sky atlantic", r"^sky showcase", r"^sky replay", r"^sky crime", r"^sky krimi", r"^sky comedy",
            r"^sky cinema premieren", r"^sky cinema special", r"^sky cinema highlights?", r"^sky cinema action",
            r"^sky cinema family", r"^sky cinema classics", r"^sky cinema thriller", r"^sky cinema",
            r"^universal", r"^13th street", r"^syfy", r"^warner ?tv serie", r"^warner ?tv film", r"^warner ?tv comedy",
            r"^axn", r"^sony axn", r"^sony channel", r"^rtl crime", r"^rtl passion", r"^romance", r"^kinowelt", r"^mgm",
            r"^sat 1 gold", r"^sat 1 emotions", r"^prosieben fun", r"^rtl ?up", r"^vox ?up", r"^(rtl )?nitro",
            r"^tele 5", r"^comedy central", r"^servus", r"^kabel (eins|1) classics", r"^anixe", r"^heimatkanal",
            r"^silverline", r"^e entertainm", r"^zee one", r"^outtv", r"^df1", r"^uhd1", r"^atv", r"^puls ?4",
            r"^sony one", r"^ard plus", r"^top serien", r"^top sci fi", r"^top filme", r"^filmgold", r"^moviedome",
            r"^moviesphere", r"^mytime movie", r"^himmlisches kino", r"^thriller tv", r"^grjngo", r"^defa",
            r"^comedy tv", r"^free comedy", r"^rtl comedy", r"^ladykracher", r"^rtl shine", r"^crime scene",
            r"^american crimes", r"^alarm fuer cobra", r"^alles was zaehlt", r"^bauer sucht frau", r"^shopping queen",
            r"^the real housewives", r"^made in chelsea", r"^hell s kitchen", r"^top gear", r"^hot ones",
            r"^judy justice", r"^fail army", r"^talk now", r"^bionic woman", r"^ein engel", r"^ironside", r"^xena",
            r"^profiling paris", r"^meet marry murder", r"^filmrise binge", r"^bbc series", r"^amasia", r"^imdb",
            r"^trailers", r"^now$", r"^ntro", r"^prosiebensat 1", r"^prime$"]),
        ("Dokus & Wissen", [
            r"^kabel (eins|1) doku", r"^n24 doku", r"^welt der wunder", r"^sky documentaries", r"^sky nature",
            r"^discovery", r"^animal planet", r"^national geographic", r"^nat ?geo", r"^history", r"^crime (and|plus) investigation",
            r"^spiegel", r"^curiosity", r"^terra mater", r"^bbc earth", r"^bbc history", r"^geo\b", r"^natur$",
            r"^love the planet", r"^magellan", r"^river monsters", r"^wicked tuna", r"^the wicked tuna",
            r"^unsolved mysteries", r"^x factor", r"^medical examiner", r"^dr g", r"^taeterjagd", r"true crime",
            r"^focus tv", r"^marco polo", r"^insight", r"^ard alpha", r"^dmax", r"^tlc"]),
        ("Nachrichten", [
            r"^euronews", r"^bbc news", r"^cnn", r"^bloomberg", r"^cnbc", r"^nbc news", r"^sky news", r"^dw\b",
            r"^welt\b", r"^pano", r"^wetter"]),
        ("Kinder", [
            r"^kika", r"^toggo", r"^nick", r"^disney", r"^cartoon", r"^boomerang", r"^junior", r"^baby ?tv",
            r"^fix and foxi", r"^kinderkino", r"^sky ?go kinder", r"^sky ?go detektiv conan", r"kinder \d+$",
            r"^naruto", r"gi oh", r"^inspector gadget", r"^ric$", r"^kixi"]),
        ("Lifestyle & Reisen", [
            r"^hgtv", r"^rtl living", r"^rtl haus", r"^home garten", r"^bon gusto", r"^bbc food", r"^bbc lifestyle",
            r"^bbc travel", r"^top chef", r"^travelxp", r"^waidwerk", r"^bergblick", r"^nautical", r"^hundkatzemaus",
            r"^h and c tv", r"^health tv"]),
        ("Musik", [
            r"^mtv", r"^vh1", r"^deluxe", r"^juke ?box", r"^gute laune", r"^spotify", r"^stingray", r"^classica",
            r"^goldstar", r"^mv classic", r"^schlager", r"^volksmusik"]),
        ("Regional", [
            r"^br\b", r"^bayerisches", r"^hr\b", r"^hessischer", r"^mdr\b", r"^ndr\b", r"^rbb\b", r"^sr\b", r"^swr\b",
            r"^wdr\b", r"^radio bremen", r"^sat 1 (bayern|hamburg|niedersachsen|nrw|rheinland)", r"^allgaeu",
            r"^augsburg", r"^franken", r"^muenchen", r"^niederbayern", r"^oberpfalz", r"^regio", r"^sachsen eins",
            r"^tv mainfranken", r"^tv oberfranken", r"^tv ingolstadt", r"^tva\b", r"^hamburg 1", r"^rhein main",
            r"^center tv", r"^nrwision", r"^tv berlin", r"^l tv", r"^a tv"]),
        ("Shopping", [r"^qvc", r"^hse", r"^1 2 3 tv", r"^juwelo", r"^sonnenklar", r"^mediashop"]),
        ("Religion", [r"^bibel", r"^ewtn", r"^k tv", r"^25 k tv", r"^god", r"^hope", r"^rhein ?land"]),
    ],
    "at": [
        ("Nachrichten", [r"^puls 24", r"^oe24"]),
        ("Unterhaltung", [r"^servus", r"^atv", r"^puls ?4", r"^schau", r"^krone"]),
        ("Regional", [r"^orf"]),
    ],
    "ch": [
        ("Nachrichten", [r"^srf info", r"^cnn money"]),
        ("Unterhaltung", [r"^3 ?plus", r"^4 ?plus", r"^5 ?plus", r"^6 ?plus", r"^tv ?24", r"^tv ?25", r"^s1"]),
        ("Regional", [r"^srf", r"^rts", r"^rsi"]),
    ],
    "uk": [
        ("BBC", [r"^bbc one", r"^bbc 1", r"^bbc two", r"^bbc 2", r"^bbc three", r"^bbc four", r"^bbc news",
                 r"^bbc parliament", r"^bbc alba", r"^bbc scotland", r"^cbbc", r"^cbeebies", r"^bbc"]),
        ("ITV", [r"^itv ?1", r"^itv ?2", r"^itv ?3", r"^itv ?4", r"^itv ?be", r"^itv"]),
        ("Channel 4", [r"^channel 4", r"^e4", r"^more 4", r"^film 4", r"^4 ?seven"]),
        ("Channel 5", [r"^channel 5", r"^5$", r"^5 ?star", r"^5 ?usa", r"^5 ?action", r"^5 ?select"]),
        ("Sky", [r"^sky sports? main event", r"^sky sports? premier league", r"^sky sports? football",
                 r"^sky sports? f1", r"^sky sports? cricket", r"^sky sports? golf", r"^sky sports? news",
                 r"^sky sports? arena", r"^sky sports? action", r"^sky sports? mix", r"^sky sports? racing",
                 r"^sky sports?", r"^sky cinema", r"^sky atlantic", r"^sky showcase", r"^sky max", r"^sky witness",
                 r"^sky comedy", r"^sky crime", r"^sky documentaries", r"^sky history", r"^sky nature",
                 r"^sky arts", r"^sky kids", r"^sky news", r"^sky mix", r"^sky replay", r"^sky"]),
        ("TNT Sports", [r"^tnt sports? 1", r"^tnt sports? 2", r"^tnt sports? 3", r"^tnt sports? 4", r"^tnt sports?",
                        r"^bt sports?"]),
        ("Sport", [r"^premier sports?", r"^eurosport", r"^dazn", r"^laliga", r"^viaplay", r"^racing tv",
                   r"^mutv", r"^lfc", r"^celtic", r"^rangers", r"^boxnation", r"^free ?sports"]),
        ("Nachrichten", [r"^gb news", r"^talk ?tv", r"^cnn", r"^al jazeera", r"^euronews", r"^bloomberg",
                         r"^cnbc", r"^france 24", r"^dw", r"^rt\b", r"^lbc"]),
    ],
    "us": [
        ("Networks", [r"^abc$", r"^cbs$", r"^nbc$", r"^fox$", r"^pbs$", r"^the cw", r"^cw$", r"^my ?network",
                      r"^ion$", r"^telemundo$", r"^univision$", r"^unimas$"]),
        ("ESPN", [r"^espn ?2", r"^espn ?u", r"^espn ?news", r"^espn ?deportes", r"^espn", r"^sec network",
                  r"^acc network", r"^longhorn"]),
        ("Sport", [r"^fox sports? 1", r"^fs ?1", r"^fox sports? 2", r"^fs ?2", r"^nfl", r"^nba", r"^nhl",
                   r"^mlb", r"^big ten", r"^btn", r"^cbs sports?", r"^golf", r"^tennis", r"^bein", r"^nbc sports?",
                   r"^tsn", r"^sportsnet", r"^bally", r"^fan ?duel", r"^marquee", r"^yes network", r"^msg",
                   r"^nesn", r"^root sports", r"^altitude", r"^spectrum sports", r"^fight", r"^ufc", r"^wwe",
                   r"^dazn", r"^outdoor", r"^olympic"]),
        ("Nachrichten", [r"^cnn", r"^hln", r"^fox news", r"^fox business", r"^msnbc", r"^cnbc", r"^newsmax",
                         r"^newsnation", r"^bloomberg", r"^abc news", r"^cbs news", r"^nbc news", r"^c ?span",
                         r"^weather", r"^the weather", r"^oan", r"^cheddar", r"^bbc"]),
        ("Premium", [r"^hbo", r"^max ?", r"^cinemax", r"^showtime", r"^starz", r"^encore", r"^mgm", r"^epix",
                     r"^paramount ?plus", r"^the movie channel", r"^tmc", r"^flix"]),
        ("Kabel", [r"^a ?(and|plus)? ?e$", r"^amc", r"^bravo", r"^comedy central", r"^discovery", r"^disney",
                   r"^e entertainment", r"^e$", r"^food", r"^freeform", r"^fx", r"^fxx", r"^hallmark", r"^hgtv",
                   r"^history", r"^ifc", r"^lifetime", r"^mtv", r"^nat ?geo", r"^national geographic",
                   r"^nickelodeon", r"^nick", r"^oxygen", r"^paramount network", r"^syfy", r"^tbs", r"^tcm",
                   r"^tlc", r"^tnt", r"^travel", r"^trutv", r"^tru tv", r"^tv ?land", r"^usa network", r"^usa$",
                   r"^vh1", r"^we ?tv", r"^bet", r"^cmt", r"^cartoon", r"^boomerang", r"^animal planet",
                   r"^investigation discovery", r"^id$", r"^own", r"^sundance", r"^reelz", r"^game show",
                   r"^cooking", r"^destination america", r"^smithsonian", r"^science", r"^motor ?trend",
                   r"^magnolia", r"^aspire", r"^ovation", r"^pop", r"^up tv", r"^great american"]),
    ],
    "es": [
        ("RTVE", [r"^la 1", r"^la 2", r"^24 ?h", r"^teledeporte", r"^clan", r"^tve", r"^rtve"]),
        ("Atresmedia", [r"^antena 3", r"^la sexta", r"^lasexta", r"^neox", r"^nova", r"^mega$", r"^atreseries"]),
        ("Mediaset", [r"^telecinco", r"^cuatro", r"^fdf", r"^factoria", r"^divinity", r"^energy", r"^boing",
                      r"^be mad", r"^bemad"]),
        ("Movistar", [r"^movistar", r"^m ?plus", r"^m ?laliga", r"^m ?liga", r"^m ?deportes", r"^m ?golf",
                      r"^m ?vamos", r"^m ?series", r"^m ?cine", r"^m ?estrenos", r"^m ?accion", r"^m ?comedia",
                      r"^m ?drama", r"^m ?documentales", r"^m ?hits", r"^m ?clasicos", r"^m ?suspense",
                      r"^vamos", r"^0 por", r"^ellas", r"^cero", r"^\#?0$"]),
        ("DAZN", [r"^dazn ?1", r"^dazn ?2", r"^dazn laliga", r"^dazn f1", r"^dazn"]),
        ("Sport", [r"^laliga", r"^eurosport", r"^gol", r"^real madrid", r"^barca", r"^teledeporte", r"^esport ?3"]),
        ("Autonómicas", [r"^tv ?3", r"^3 ?cat", r"^telemadrid", r"^la ?otra", r"^canal sur", r"^andalucia",
                         r"^etb", r"^tvg", r"^a punt", r"^apunt", r"^aragon", r"^cmm", r"^castilla", r"^7 ?rm",
                         r"^ib3", r"^tpa", r"^rtpa", r"^canarias", r"^extremadura", r"^canal extremadura",
                         r"^8tv", r"^betevé", r"^betev"]),
        ("Nachrichten", [r"^24 ?horas", r"^euronews", r"^cnn", r"^el toro", r"^trece", r"^13 ?tv"]),
    ],
}

# Laender, die nicht komplett uebernommen werden: nur Sport und diese wichtigsten Sender (genauer Name, keine
# Regional- oder +1-Varianten). Muster wie bei BRANDS, auf den ganzen Vergleichsschluessel.
TOP: dict[str, list[tuple[str, str]]] = {  # (Muster, Name in der Playlist)
    # Deutschland: das klassische frei empfangbare Angebot (Reihenfolge wie auf vielen Fernsehern)
    "de": [(r"^das erste$", "Das Erste"), (r"^zdf$", "ZDF"), (r"^rtl$", "RTL"), (r"^sat 1$", "SAT.1"),
           (r"^(prosieben|pro 7)$", "ProSieben"), (r"^vox$", "VOX"), (r"^kabel (eins|1)$", "kabel eins"),
           (r"^rtl ?(zwei|2)$", "RTLZWEI"), (r"^(super rtl|rtl super)$", "Super RTL"), (r"^kika$", "KiKA"),
           (r"^3 ?sat$", "3sat"), (r"^arte$", "arte"), (r"^(ard )?one$", "ONE"), (r"^zdf ?neo$", "ZDFneo"),
           (r"^zdf ?info$", "ZDFinfo"), (r"^phoenix$", "phoenix"), (r"^tagesschau ?24$", "tagesschau24"),
           (r"^n ?tv$", "n-tv"), (r"^welt$", "WELT"), (r"^(n24|welt) doku$", "N24 Doku"), (r"^sixx$", "sixx"),
           (r"^(prosieben|pro 7) ?maxx$", "ProSieben MAXX"), (r"^sat 1 gold$", "Sat.1 Gold"), (r"^rtl ?up$", "RTLup"),
           (r"^vox ?up$", "VOXup"), (r"^(rtl )?nitro$", "RTL NITRO"), (r"^kabel (eins|1) doku$", "kabel eins Doku"),
           (r"^dmax$", "DMAX"), (r"^tlc$", "TLC"), (r"^tele ?5$", "TELE 5"),
           (r"^servus ?tv( de tschland| deutschland)?$", "ServusTV Deutschland"), (r"^comedy central$", "Comedy Central"),
           (r"^nick(elodeon)?$", "Nickelodeon"), (r"^disney channel$", "Disney Channel")],
    "uk": [(r"^bbc (one|1)$", "BBC One"), (r"^bbc (two|2)$", "BBC Two"), (r"^bbc (three|3)$", "BBC Three"),
           (r"^bbc (four|4)$", "BBC Four"), (r"^bbc news$", "BBC News"), (r"^itv ?(1|one)$", "ITV1"),
           (r"^itv ?2$", "ITV2"), (r"^itv ?3$", "ITV3"), (r"^itv ?4$", "ITV4"), (r"^channel 4$", "Channel 4"),
           (r"^channel 5$", "Channel 5"), (r"^e4$", "E4"), (r"^more ?4$", "More4"), (r"^film ?4$", "Film4"),
           (r"^sky news$", "Sky News"), (r"^sky atlantic$", "Sky Atlantic"), (r"^sky showcase$", "Sky Showcase"),
           (r"^sky max$", "Sky Max"), (r"^dave$", "Dave"), (r"^gb news$", "GB News")],
    "us": [(r"^abc$", "ABC"), (r"^cbs$", "CBS"), (r"^nbc$", "NBC"), (r"^fox$", "FOX"), (r"^pbs$", "PBS"),
           (r"^(the )?cw$", "The CW"), (r"^cnn$", "CNN"), (r"^fox news( channel)?$", "Fox News"),
           (r"^msnbc$", "MSNBC"), (r"^hbo$", "HBO"), (r"^amc$", "AMC"), (r"^fx$", "FX"), (r"^tnt$", "TNT"),
           (r"^tbs$", "TBS"), (r"^usa( network)?$", "USA Network"), (r"^discovery( channel)?$", "Discovery"),
           (r"^history( channel)?$", "History"), (r"^comedy central$", "Comedy Central"),
           (r"^nickelodeon$", "Nickelodeon"), (r"^food network$", "Food Network")],
    "es": [(r"^la 1$", "La 1"), (r"^la 2$", "La 2"), (r"^antena 3$", "Antena 3"), (r"^cuatro$", "Cuatro"),
           (r"^telecinco$", "Telecinco"), (r"^la ?sexta$", "laSexta"), (r"^24 ?h(oras)?$", "24h"),
           (r"^clan$", "Clan"), (r"^neox$", "Neox"), (r"^nova$", "Nova"), (r"^fdf$", "FDF"),
           (r"^divinity$", "Divinity"), (r"^energy$", "Energy"), (r"^mega$", "Mega"),
           (r"^atreseries$", "Atreseries"), (r"^trece$", "Trece"), (r"^dmax$", "DMAX"),
           (r"^telemadrid$", "Telemadrid"), (r"^tv ?3$", "TV3"), (r"^canal sur$", "Canal Sur")],
    "at": [(r"^orf ?(1|eins)$", "ORF 1"), (r"^orf ?2( (?!plus|extra|europe|sport|news)[a-z]+)?$", "ORF 2"), (r"^orf ?(3|iii)$", "ORF III"),
           (r"^servus ?tv$", "ServusTV"), (r"^atv$", "ATV"), (r"^puls ?4$", "PULS 4")],
    "ch": [(r"^srf ?1$", "SRF 1"), (r"^srf ?(2|zwei)$", "SRF zwei"), (r"^srf info$", "SRF info"),
           (r"^3 ?plus$", "3+"), (r"^4 ?plus$", "4+"), (r"^5 ?plus$", "5+")],
    "fr": [(r"^tf ?1$", "TF1"), (r"^france ?2$", "France 2"), (r"^france ?3$", "France 3"),
           (r"^france ?5$", "France 5"), (r"^m ?6$", "M6"), (r"^arte$", "Arte"), (r"^canal ?(plus)?$", "Canal+"),
           (r"^c8$", "C8"), (r"^w9$", "W9"), (r"^tmc$", "TMC"), (r"^bfm ?tv$", "BFM TV"),
           (r"^franceinfo$", "franceinfo")],
    "it": [(r"^rai ?1$", "Rai 1"), (r"^rai ?2$", "Rai 2"), (r"^rai ?3$", "Rai 3"), (r"^rete ?4$", "Rete 4"),
           (r"^canale ?5$", "Canale 5"), (r"^italia ?1$", "Italia 1"), (r"^la ?7$", "La7"), (r"^tv ?8$", "TV8"),
           (r"^nove$", "Nove"), (r"^rai news ?24$", "Rai News 24"), (r"^sky tg ?24$", "Sky TG24")],
    "nl": [(r"^npo ?1$", "NPO 1"), (r"^npo ?2$", "NPO 2"), (r"^npo ?3$", "NPO 3"), (r"^rtl ?4$", "RTL 4"),
           (r"^rtl ?5$", "RTL 5"), (r"^sbs ?6$", "SBS6"), (r"^rtl ?7$", "RTL 7"), (r"^rtl ?8$", "RTL 8"),
           (r"^net ?5$", "Net5"), (r"^veronica$", "Veronica"), (r"^sbs ?9$", "SBS9"), (r"^rtl ?z$", "RTL Z"),
           (r"^npo (nieuws|politiek( en nieuws)?)$", "NPO Politiek en Nieuws")],
    "pt": [(r"^rtp ?1$", "RTP1"), (r"^rtp ?2$", "RTP2"), (r"^rtp ?3$", "RTP3"), (r"^sic$", "SIC"),
           (r"^tvi$", "TVI"), (r"^sic noticias$", "SIC Notícias"), (r"^cnn portugal$", "CNN Portugal"),
           (r"^porto canal$", "Porto Canal")],
    "pl": [(r"^tvp ?1$", "TVP1"), (r"^tvp ?2$", "TVP2"), (r"^polsat$", "Polsat"), (r"^tvn$", "TVN"),
           (r"^tv ?4$", "TV4"), (r"^tv ?puls$", "TV Puls"), (r"^tvn ?24$", "TVN24"), (r"^polsat news$", "Polsat News"),
           (r"^tvp info$", "TVP Info"), (r"^tvn ?7$", "TVN7")],
    "tr": [(r"^trt ?1$", "TRT 1"), (r"^atv$", "ATV"), (r"^show ?tv$", "Show TV"), (r"^star ?tv$", "Star TV"),
           (r"^kanal ?d$", "Kanal D"), (r"^now( tv)?$", "NOW"), (r"^tv ?8$", "TV8"), (r"^kanal ?7$", "Kanal 7"),
           (r"^cnn tu?e?rk$", "CNN Türk"), (r"^ntv$", "NTV"), (r"^haberture?k$", "Habertürk"),
           (r"^trt haber$", "TRT Haber")],
}
# Deutschland: Fortsetzung der Rangliste bis etwa Platz 100 (genaue Namen, wie die Playlist sie schreibt, oder
# (Muster, Name)). Wie viele davon in "Top-Sender" landen, stellt "top_count" ein (Standard 100); die uebrigen
# kommen in ihre Inhalts-Gruppe. Sport fehlt hier bewusst: Sportsender haben ihre eigene, nach Favoriten
# sortierte Gruppe. Regionalsender ebenso (Auswahl nach Bundesland, siehe REGIONS).
TOP_MORE: dict[str, list[str | tuple[str, str]]] = {
    "de": [
        "Sky One", "Sky Atlantic", "Sky Showcase", "Sky Replay", "Sky Crime", "Sky Krimi", "Sky Comedy",
        (r"^sky cinema premieren?$", "Sky Cinema Premieren"), (r"^sky cinema highlights?$", "Sky Cinema Highlights"),
        "Sky Cinema Action", "Sky Cinema Family", "Sky Cinema Classics", "Sky Cinema Thriller", "Sky Cinema Special",
        "Sky Cinema Blockbuster", "Sky Cinema Feelgood", "Sky Cinema Best Of", "Sky Cinema Premieren +24",
        "Sky Documentaries", "Sky Nature", (r"^universal( tv| channel)?$", "Universal TV"), "13th Street", "SYFY",
        "Warner TV Serie", "Warner TV Film", "Warner TV Comedy", "AXN Black", "AXN White", "RTL Crime",
        "RTL Passion", (r"^sat 1 emotions?$", "Sat.1 Emotions"), "ProSieben Fun", "kabel eins CLASSICS", "Kinowelt",
        "Romance TV", "Heimatkanal", (r"^discovery( channel)?$", "Discovery"), "Animal Planet",
        (r"^national geographic( channel)?$", "National Geographic"), (r"^nat ?geo wild$", "Nat Geo Wild"),
        (r"^history( channel)?$", "History"), "Crime + Investigation", "SPIEGEL Geschichte", "Welt der Wunder",
        (r"^curiosity channel( powered by spiegel)?$", "Curiosity Channel"), (r"^geo (tv|television)$", "GEO Television"),
        (r"^ard alpha$", "ARD alpha"), "euronews", "CNN International", "BBC News", "Bloomberg", "CNBC", "Toggo",
        "Nick Jr.", "Nicktoons", "Cartoon Network", "Cartoonito", "Boomerang", "Fix & Foxi", "E! Entertainment",
        (r"^anixe( serie)?$", "Anixe Serie"), "Silverline", "Zee One", "DF1", "Marco Polo TV", "Sony AXN",
        "Sony Channel", "MGM", "Crime + Investigation Play", "Geo",
    ],
}
TOP_COUNT = 100  # Standard: so viele Sender aus TOP (+ TOP_MORE) kommen in die Gruppe "Top-Sender"
TOP_GROUP = "Top-Sender"  # Laender mit "Sport + Top": eine Gruppe fuer die wichtigsten Sender ...
SPORT_GROUP = "Sport"  # ... und eine fuer alle Sportsender (Events bleiben nach Anbieter-Kategorie)
# Endlos-Kanaele mit Serien/Filmen in Schleife
LOOP_RE = r"24 ?/ ?7|24 ?- ?7|24 ?x ?7|\b247\b"

# Sport erkennen (Sendername, Kategorie): Vergleichsschluessel, ganze Woerter
SPORT_RE = (
    r"\b(sports?|deportes?|esports?|espn\w*|dazn|eurosport|bein|laliga|la liga|liga|premier league|epl|efl|spfl|"
    r"championship|league one|league two|national league|super league|scottish cup|fa player|nfl|nba|nhl|mlb|ncaa|"
    r"march madness|redzone|ufc|wwe|aew|boxing|box|boxeo|fight|bkfc|triller|fite|golf|tennis|f1|formula 1|"
    r"formula1|formel 1|motogp|moto ?gp|mxgp|nascar|indycar|rally|racing|tt races|rugby|florugby|cricket|willow|"
    r"football|soccer|futbol|fussball|gol|uefa|fifa|champions|bundesliga|serie a|ligue 1|darts|pdc|snooker|pool|"
    r"cycling|ciclismo|olympics?|horse|volley ?ball|basket|baloncesto|hockey|fubo|bally|nesn|msg|marquee|"
    r"yes network|tsn|sportsnet|teledeporte|real madrid|barca|vamos|dyn|tnt sports?|sky sports?|fox sports?|"
    r"nbc sports?|cbs sports?|big ten|btn|sec network|acc network|premier sports?|racing tv|mutv|lfc|game ?pass|"
    r"wrestling|athletics|ski|skiing|swimming|handball|motorsport|supercross|motocross|speedway)\b"
)
# Sendergruppen, die in Sport-Laendern immer ganz dazugehoeren
SPORT_GROUPS = frozenset({"Sport", "ESPN", "DAZN", "TNT Sports"})

EVENTS_GROUP = "Events & PPV"
FALLBACK_GROUP = "Weitere"
EVENTS_PREFIX = "Events: "  # "DE| DAZN PPV SKY GO" -> "DE | Events: DAZN"
# Woerter, die in Event-Kategorien nur das Paket bezeichnen ("DYN PPV Exclusive" = "DYN PPV" = "DYN")
EVENT_CAT_DROP = frozenset({"ppv", "events", "event", "exclusive", "vip", "gold", "live", "sky go", "skygo", "pay per view"})

# Wiederholungs-Kanaele ("Bundesliga Replay", "LaLiga Replay", "NFL Replay"): standardmaessig weg
REPLAY_RE = r"(?<!sky )\breplays?\b"  # "Sky Replay" ist ein normaler Sender

# Regionalsender nach Region (Vergleichsschluessel). Erste passende Region gewinnt; Sender ohne Treffer bleiben nur,
# solange alle Regionen gewaehlt sind.
REGIONS: dict[str, list[tuple[str, str, list[str]]]] = {
    "de": [
        ("by", "Bayern", [r"^br\b", r"^bayerisches", r"^sat 1 bayern", r"^allgaeu", r"^augsburg", r"^a tv$",
                          r"^franken", r"^muenchen", r"^niederbayern", r"^oberpfalz", r"^regional fernsehen oberbayern",
                          r"^rfo\b", r"^tv mainfranken", r"^tv oberfranken", r"^tv ingolstadt", r"^tva\b", r"^intv\b",
                          r"^l tv$", r"^otv\b", r"^tv aktuell", r"^isar tv"]),
        ("bw", "Baden-Württemberg", [r"^swr (fernsehen )?(bw|baden)", r"^regio tv", r"^rhein neckar", r"^baden tv",
                                     r"^bw family", r"^tv suedbaden", r"^r tv\b"]),
        ("be", "Berlin & Brandenburg", [r"^rbb\b", r"^tv berlin", r"^alex\b", r"^berlin"]),
        ("he", "Hessen", [r"^hr\b", r"^hessischer", r"^rhein main", r"^sat 1 rheinland pfalz hessen"]),
        ("md", "Sachsen, Sachsen-Anhalt, Thüringen", [r"^mdr\b", r"^sachsen", r"^leipzig", r"^dresden",
                                                       r"^chemnitz", r"^thueringen"]),
        ("nord", "Norddeutschland", [r"^ndr\b", r"^radio bremen", r"^sat 1 (hamburg|niedersachsen)", r"^hamburg 1",
                                     r"^h1\b", r"^center tv"]),
        ("nrw", "Nordrhein-Westfalen", [r"^wdr\b", r"^sat 1 nrw", r"^nrwision", r"^studio 47"]),
        ("rp", "Rheinland-Pfalz & Saarland", [r"^swr\b", r"^sr\b", r"^saarland", r"^okto"]),
    ],
}

# Laender mit allen Sendern: Gruppen nach Inhalt, in dieser Reihenfolge (nach den Top-Sendern)
GENRES = ("Sport", "Unterhaltung", "Dokus & Wissen", "Nachrichten", "Kinder", "Lifestyle & Reisen", "Musik", "Regional",
          "Shopping", "Religion")
# frueher eigene Gruppen, seit Regeln v9 Teil von "Unterhaltung" (Umzug gespeicherter Einstellungen)
OLD_GENRES = ("Filme", "Serien")
GENRE_FALLBACK = "Unterhaltung"
# Laender, die zusaetzlich die Inhalts-Regeln eines anderen nutzen (gleiche Sprache, gleiche Sender)
GENRE_SHARED = {"at": "de", "ch": "de"}
# Genre aus Woertern im Sendernamen, fuer Sender ohne eigene Regel (Vergleichsschluessel, ganze Woerter)
GENRE_WORDS: list[tuple[str, str]] = [
    ("Kinder", r"\b(kids?|kinder|junior|jr|cartoons?|toons?|kika|baby|anime|cbeebies|cbbc|infantil|clan)\b"),
    ("Nachrichten", r"\b(news|nachrichten|headlines|noticias|info|24h|weather|wetter|parliament|euronews)\b"),
    ("Dokus & Wissen", r"\b(docs?|doku\w*|docu\w*|documentar\w*|history|historia|geschichte|nature?|wild|planet|"
                       r"earth|wissen|science|discovery|investigation|reportage|crime ?scene|true crime)\b"),
    ("Unterhaltung", r"\b(films?|filme|movies?|cinema|cine|kino|western|hollywood|blockbuster|action hits|series?|"
                     r"serien?|serie|krimi|crime|thriller|sci fi|scifi|sitcom|drama|telenovela|soap)\b"),
    ("Musik", r"\b(music|musik|musica|hits|schlager|konzert|concert|radio|mtv|vh1|classica|jazz|rock|pop|dance)\b"),
    ("Shopping", r"\b(shop|shopping|qvc|hse|teleshopping)\b"),
    ("Lifestyle & Reisen", r"\b(lifestyle|food|kochen|cooking|chef|garten|garden|home|travel|reise\w*|reisen|"
                           r"living|wohnen|haus|auto|cars?|outdoor|angeln|jagd)\b"),
    ("Religion", r"\b(bibel|bible|church|kirche|god|gott|catholic|katholisch|ewtn|islam|quran)\b"),
    ("Unterhaltung", r"\b(comedy|fun|lachen|reality|show|talk|quiz|entertainment)\b"),
]
# Genre aus der Kategorie des Anbieters (nur sprechende Kategorien; "General", "Joyn", "Prime" sagen nichts)
CAT_GENRE_WORDS: list[tuple[str, str]] = [
    ("Sport", r"\b(sports?|bundesliga|football|soccer|fussball|deportes?)\b"),
    ("Kinder", r"\b(kids?|kinder|children|infantil)\b"),
    ("Dokus & Wissen", r"\b(documentary|documentaries|doku\w*|docu\w*|documentar\w*)\b"),
    ("Nachrichten", r"\b(news|nachrichten|noticias)\b"),
    ("Unterhaltung", r"\b(movies?|cinema|filme?|kino|cine|series|serien)\b"),
    ("Musik", r"\b(music|musik|musica|spotify)\b"),
    ("Regional", r"\b(regional|lokal|local)\b"),
]

# Doppelte Sender unter anderem Namen: (Muster auf den Vergleichsschluessel, Name in der Playlist).
# Der Schluessel kommt aus dem Namen - so bleiben IDs stabil, egal welche Schreibweise der Anbieter liefert.
ALIASES: dict[str, list[tuple[str, str]]] = {
    "de": [
        (r"^(rtl )?nitro$", "RTL NITRO"), (r"^kabel (eins|1) doku$", "kabel eins Doku"),
        (r"^kabel (eins|1) classics$", "kabel eins CLASSICS"), (r"^qvc (2|zwei)$", "QVC2"),
        (r"^sky cinema premieren?$", "Sky Cinema Premieren"), (r"^sky cinema highlights?$", "Sky Cinema Highlights"),
        (r"^nick(elodeon)?$", "Nickelodeon"), (r"^motorvision( de| tv)?$", "MOTORVISION+"),
        (r"^sportdigital( de)?$", "sportdigital FUSSBALL"), (r"^silverline( tv)?( de)?$", "Silverline"),
        (r"^fix and foxi( tv)?$", "Fix & Foxi"), (r"^spiegel (tv )?geschichte$", "SPIEGEL Geschichte"),
        (r"^euronews( deutsch)?$", "euronews"), (r"^(hr|hr fernsehen|hessischer rundfunk)$", "hr-fernsehen"),
        (r"^ndr (fernsehen )?(hh|hamburg)$", "NDR Hamburg"),
        (r"^ndr (fernsehen )?(mv|mecklenburg( v| vorpommern)?)$", "NDR Mecklenburg-Vorpommern"),
        (r"^ndr (fernsehen )?(nds|niedersachsen)$", "NDR Niedersachsen"),
        (r"^ndr (fernsehen )?(sh|schleswig holstein)$", "NDR Schleswig-Holstein"),
        (r"^mdr (s|sachsen) anhalt$", "MDR Sachsen-Anhalt"), (r"^rbb berlin( fernsehen)?$", "rbb Berlin"),
        (r"^sr( fernsehen)?$", "SR Fernsehen"), (r"^radio bremen( tv)?$", "Radio Bremen"),
        (r"^swr (fernsehen )?(bw|baden wuerttemberg)$", "SWR Baden-Württemberg"),
        (r"^swr (fernsehen )?(rp|rheinland pfalz)$", "SWR Rheinland-Pfalz"),
        (r"^servus ?tv( de tschland| deutschland)?$", "ServusTV Deutschland"), (r"^espo ts1$", "eSports1"),
        (r"^e entertainm\w*$", "E! Entertainment"), (r"^wetter comm?$", "wetter.com TV"),
        (r"^crime (and|plus) investigation$", "Crime + Investigation"), (r"^sport 1$", "SPORT1"),
        (r"^sky cinema premieren plus 24$", "Sky Cinema Premieren +24"), (r"^warner ?tv film$", "Warner TV Film"),
        (r"^warner ?tv serie$", "Warner TV Serie"), (r"^warner ?tv comedy$", "Warner TV Comedy"), (r"^dfb ?tv$", "DFB TV"),
    ],
}

# Schreibweisen, die eine einfache Gross-/Kleinschreibung zerstoeren wuerde (Schluessel: Wort in Kleinbuchstaben)
CANON = {
    "prosieben": "ProSieben", "sat.1": "Sat.1", "kika": "KiKA", "ntv": "n-tv", "n-tv": "n-tv", "rtlzwei": "RTLZWEI",
    "3sat": "3sat", "sixx": "sixx", "dmax": "DMAX", "tlc": "TLC", "vox": "VOX", "voxup": "VOXup", "rtlup": "RTLup",
    "maxx": "MAXX", "zdfneo": "ZDFneo", "zdfinfo": "ZDFinfo", "arte": "arte", "orf": "ORF",
    "srf": "SRF", "atv": "ATV", "puls": "PULS", "itvbe": "ITVBe", "e4": "E4", "fx": "FX", "fxx": "FXX",
    "syfy": "SYFY", "hgtv": "HGTV", "tnt": "TNT", "tbs": "TBS", "tcm": "TCM", "amc": "AMC", "ifc": "IFC",
    "bet": "BET", "cmt": "CMT", "msnbc": "MSNBC", "cnbc": "CNBC", "hln": "HLN", "espnu": "ESPNU",
    "espnews": "ESPNEWS", "nfl": "NFL", "nba": "NBA", "nhl": "NHL", "mlb": "MLB", "ufc": "UFC", "wwe": "WWE",
    "bein": "beIN", "laliga": "LaLiga", "dazn": "DAZN", "wow": "WOW", "mtv": "MTV", "vh1": "VH1", "hbo": "HBO",
    "c-span": "C-SPAN", "qvc": "QVC", "hse": "HSE", "fdf": "FDF", "etb": "ETB", "tvg": "TVG", "tve": "TVE",
    "rtve": "RTVE", "tv3": "TV3", "ib3": "IB3", "cmm": "CMM", "neox": "Neox", "lasexta": "laSexta",
    "#0": "#0", "tpa": "TPA", "cbbc": "CBBC", "cbeebies": "CBeebies", "gb": "GB", "lbc": "LBC", "dw": "DW",
    "rt": "RT", "cnn": "CNN", "bbc": "BBC", "itv": "ITV", "abc": "ABC", "cbs": "CBS", "nbc": "NBC", "pbs": "PBS",
    "cw": "CW", "fox": "FOX", "espn": "ESPN", "espn2": "ESPN2", "fs1": "FS1", "fs2": "FS2", "btn": "BTN",
    "sec": "SEC", "acc": "ACC", "nesn": "NESN", "msg": "MSG", "yes": "YES", "tsn": "TSN", "ard": "ARD",
    "zdf": "ZDF", "rtl": "RTL", "br": "BR", "hr": "HR", "mdr": "MDR", "ndr": "NDR", "rbb": "rbb", "sr": "SR",
    "swr": "SWR", "wdr": "WDR", "tv": "TV", "uk": "UK", "usa": "USA", "us": "US", "f1": "F1",
    "ii": "II", "iii": "III", "iv": "IV", "ion": "ION", "own": "OWN", "a&e": "A&E", "ae": "A&E", "id": "ID",
    "oan": "OAN", "tmc": "TMC", "mgm": "MGM", "mgm+": "MGM+", "epix": "EPIX", "axn": "AXN", "e!": "E!",
    "sport1": "SPORT1", "n24": "N24", "nick": "Nick", "jr": "Jr.", "jr.": "Jr.", "hd": "HD", "uhd": "UHD", "fhd": "FHD", "sd": "SD", "4k": "4K", "lfc": "LFC",
    "mutv": "MUTV", "bt": "BT", "s1": "S1", "oe24": "oe24", "rsi": "RSI", "rts": "RTS", "tv24": "TV24",
    "tv25": "TV25", "dyn": "DYN", "fifa": "FIFA", "uefa": "UEFA", "ran": "ran", "ewtn": "EWTN", "lfctv": "LFCTV", "f4": "F4",
}

# Qualitaets-Angaben: werden ueberall entfernt (die Qualitaet bestimmt die Wahl der Quelle, nicht den Namen)
QUALITY_WORDS = frozenset({
    "hd", "fhd", "uhd", "sd", "4k", "8k", "fullhd", "hevc", "h265", "h264", "hdr", "1080p", "1080i", "720p",
    "2160p", "3840p", "576p", "576i", "480p", "50fps", "60fps", "25fps",
})
# Anbieter-Tags: nur am Ende oder in Klammern entfernt ("Charlotte's Web" und "WWE Raw" sind Namen)
TAIL_WORDS = QUALITY_WORDS | frozenset({
    "web", "mobile", "mobil", "vip", "raw", "lq", "mq", "hq", "backup", "orig", "multi", "multisub", "multiaudio",
    "dolby", "atmos", "ac3", "dd", "fps",  # kein "plus": "SPORT 1 PLUS", "MSG PLUS" sind eigene Sender
    # Empfangsweg-Varianten desselben Senders: "Sky Cinema (Sat)", "DAZN 1 (Kabel)", "Das Erste (Low Bit)"
    "sat", "satellite", "kabel", "cable", "low", "bit", "lowbit", "live-event",
})
# Aufloesung ohne "p" - nur in Klammern ein Tag: "DAZN 1 (Web 1080)" = "DAZN 1", "Kanal 720" bleibt
BRACKET_WORDS = TAIL_WORDS | frozenset({"1080", "720", "2160", "576", "540", "480"})
# Laenderworte in Kategorienamen ("DE| GERMANY SPORT" -> "Sport")
COUNTRY_WORDS = frozenset({
    "germany", "deutschland", "german", "deutsch", "austria", "osterreich", "oesterreich", "switzerland", "schweiz",
    "uk", "gb", "england", "britain", "british", "united", "kingdom", "usa", "us", "america", "american", "states",
    "spain", "espana", "españa", "spanish", "espanol", "english", "de", "at", "ch", "es", "en",
})

# Streaming-Dienste fuer Film- und Serienkategorien (Muster auf den kleingeschriebenen Kategorienamen)
# Kurzformen in PPV-Kanalnamen -> Name des Anbieters, wie ihn die Gruppe traegt ("DE: DPLUS PPV 1" in "DISCOVERY+ PPV")
EVENT_NAME_ALIASES: list[tuple[str, str]] = [(r"^(?:dplus|d\+)(?=\s)", "Discovery+")]

VOD_BRANDS: list[tuple[str, str]] = [
    ("Netflix", r"netflix"), ("Amazon Prime", r"amazon|prime ?video|\bprime\b"), ("Disney+", r"disney"),
    ("Apple TV+", r"apple"), ("SkyShowtime", r"sky ?showtime"), ("Sky & WOW", r"\bsky\b|\bwow\b"),
    ("Paramount+", r"paramount|showtime"),  # Showtime laeuft bei Paramount+
    ("RTL+", r"rtl ?(\+|plus)|\brtl\b"), ("Joyn", r"joyn"), ("MagentaTV", r"magenta"),
    ("HBO Max", r"\bhbo\b|\bmax\b"), ("Hulu", r"hulu"), ("Peacock", r"peacock"), ("Movistar+", r"movistar"),
    ("Filmin", r"filmin"), ("Discovery+", r"discovery"), ("DAZN", r"dazn"), ("Vix", r"\bvix\b"),
    ("Atresplayer", r"atres ?player"),
    ("ARD & ZDF Mediathek", r"mediathek|\bard\b|\bzdf\b"), ("Crunchyroll", r"crunchyroll"),
    ("Kino", r"\bkino\b|cinema|\bcine\b|theater|theatre|estreno|im kino"),
    ("Kinder", r"\bkids?\b|kinder|infantil|children|family|familie|animation|animaci[oó]n|zeichentrick|nickelodeon|"
               r"\bnick\b"),
    ("Dokus", r"doku|docu|documentar"), ("Reality-TV", r"reality"), ("Anime", r"anime"),
    # Sammelgruppen nach Bildqualitaet - keine eigene Gruppe: Titel kommen zum Dienst (TMDB) oder nach "Filme"/"Serien"
    ("Sammlung", r"\b4k\b|\buhd\b|2160|blu ?ray|\b3d\b"),
]

# Film-/Serienkategorien ohne Dienst -> einheitliche Genre-Gruppen, in jeder Sprache gleich benannt ("Películas Terror"
# und "Horror" -> "Horror"). Reihenfolge = Vorrang beim Treffer und Reihenfolge in der Playlist (nach den Diensten).
VOD_GENRES: list[tuple[str, str]] = [
    ("Action", r"\baction\b|\bacci[oó]n\b"),
    ("Abenteuer", r"adventure|abenteuer|aventura"),
    ("Komödie", r"comed|kom[oö]die|humor"),
    ("Drama", r"\bdramas?\b"),
    ("Thriller & Krimi", r"thriller|suspense|crime|\bkrimi|mystery|polic[ií]a"),
    ("Horror", r"horror|terror|miedo"),
    ("Science-Fiction & Fantasy", r"sci-?fi|science.?fiction|ciencia.?ficci|fantasy|fantas[ií]a|fantasie"),
    ("Romantik", r"roman(?:ce|tic|tik|ti)"),
    ("Western", r"western"),
    ("Krieg & Geschichte", r"\bwar\b|\bkrieg|guerra|\bhistor"),
    ("Weihnachten", r"christmas|xmas|weihnacht|navidad"),  # vor "Religion" ("christ")
    ("Musik & Konzerte", r"concert|konzert|musical|\bmusic|\bmusik|m[uú]sica"),
    ("Sport", r"\bsports?\b|soccer|fu(?:ss|ß)ball|football|f[uú]tbol|formula ?1|formel ?1|\bf1\b|motogp|wrestling|"
              r"\bwwe\b|\bufc\b|boxing|\bboxen\b|boxeo|la ?liga|partidos|fifa|\bnba\b|\bnfl\b|\bnhl\b|tennis|"
              r"\bgolf\b|workout|fitness|\bafl\b|baseball|basketball|hockey|rugby|cricket"),
    ("Religion", r"bibl|christian|christlich|religi|faith|glaube|gospel"),
    ("Klassiker", r"classic|cl[aá]sic|klassik|antigu|oldies"),  # vor "Reihen" ("Antiguas y Sagas")
    ("Reihen & Sammlungen", r"collection|colecci|\bsagas?\b|james bond|\b007\b|marvel|\bdc\b|ghibli|bud spencer|"
                            r"terence hill|imdb|\btop ?\d+|harry potter|star wars|universe|universo|trilog"),
    ("Telenovelas & Soaps", r"telenovela|novela|\bsoaps?\b|turcas|turkish|\(tr\)|t[uü]rk"),  # vor "Bollywood"
    ("Bollywood", r"bollywood|indian|hindi|desi|tamil|telugu"),
]
# Gruppen mit weniger Titeln gehen in "Filme"/"Serien" auf ("Studio Ghibli" mit 1 Film)
MIN_VOD_GROUP = 10

# Sprache von Film-/Serienkategorien ohne Kuerzel am ersten Wort: "GERMANY SERIE", "ESPAÑA NETFLIX", "ENGLISH KIDS".
# Kategorien ganz ohne Sprachangabe ("NETFLIX SERIES") gelten als Englisch.
VOD_LANG_WORDS = {
    "germany": "DE", "german": "DE", "deutsch": "DE", "deutschland": "DE", "austria": "DE", "schweiz": "DE",
    "english": "EN", "england": "EN", "uk": "EN", "usa": "EN", "american": "EN",
    "espana": "ES", "spain": "ES", "spanish": "ES", "castellano": "ES",
    "latino": "LATAM", "latam": "LATAM", "turkish": "TR", "turksih": "TR", "turkiye": "TR", "greece": "GR",
    "greek": "GR", "italy": "IT", "italia": "IT", "france": "FR", "francais": "FR", "quebec": "FR", "india": "IN",
    "hindi": "IN", "somalia": "SO", "pakistan": "PK", "netherlands": "NL", "videoland": "NL", "belgium": "BE",
    "persian": "IR", "hebrew": "IL", "romanian": "RO", "russain": "RU", "russian": "RU", "africa": "AFR",
    "south": "AFR", "philippines": "PH", "nordic": "NORDIC", "svensk": "SE", "svenska": "SE", "dansk": "DK",
    "norsk": "NO", "suomi": "FI", "suomen": "FI", "islands": "IS", "asia": "ASIA", "arabic": "AR", "polska": "PL",
    "polish": "PL", "portugal": "PT", "brasil": "PT", "albania": "AL", "ex-yu": "EX", "exyu": "EX",
    "danske": "DK", "danish": "DK", "norge": "NO", "bulgariya": "BG", "hungary": "HU", "kurdish": "KU",
    "malta": "MT", "italian": "IT", "viaplay": "NORDIC", "mena": "AR", "osn": "AR", "shahid": "AR",
}
# Erwachseneninhalte kommen nicht in die Playlist
ADULT_RE = r"\badults?\b|\bxxx\b|18\s*\+|\bporn|\berotic|\berotik"

# Laender der Live-Sender -> Sprache der Film-/Serienkategorien
VOD_LANG = {"de": "DE", "at": "DE", "ch": "DE", "uk": "EN", "us": "EN", "ca": "EN", "ie": "EN", "au": "EN",
            "es": "ES"}

// Xtream IPTV Hub – Seitenleisten-Panel (ohne Build-Schritt, reines Web-Component)

const METHOD = { override: "Manuell", id: "EPG-ID", name: "Name", variant: "Namensvariante", fuzzy: "Ähnlich" };
const STAGE = {
  playlist: "Kanalliste laden",
  download: "Quellen herunterladen",
  index: "Quellen indexieren",
  match: "Kandidaten suchen",
  probe: "Programme vergleichen",
  decide: "Mehrheitsentscheid",
  sports: "Spielpläne laden",
  build: "EPG erstellen",
  compress: "Komprimieren",
  lineup: "Playlist bauen",
};
const STAGE_ORDER = ["playlist", "download", "sports", "index", "match", "probe", "decide", "build", "compress", "lineup"];
const SRC_STATUS = { ok: "OK", unchanged: "OK (unverändert)", cached: "Cache (Download fehlgeschlagen)", failed: "Fehlgeschlagen" };
// Hauptbereiche zuerst; das EPG ist Mittel zum Zweck und steht unter "Details"
const TABS = [["lineup", "Playlist"], ["overview", "Status"], ["sources", "EPG-Quellen", true], ["channels", "EPG-Zuordnung", true], ["quality", "Bildqualität", true], ["debug", "Debug", true]];
const TAB_KEY = "xtream_epg_tab2"; // neuer Schluessel: nach dem Umbau startet jeder einmal in der Playlist
const FILTERS = [
  ["all", "Alle"],
  ["ok", "Mit EPG"],
  ["noprog", "Treffer ohne Programme"],
  ["none", "Kein Treffer"],
  ["multi", "Mehrfachtreffer"],
  ["conflict", "Konflikte"],
  ["foreign", "Nur anderes Land"],
  ["empty", "Leere Treffer"],
  ["gen", "Events mit EPG aus Name"],
  ["event", "Events / 24-7 / Radio"],
  ["excluded", "Ausgeschlossen"],
];
const STATE_LABEL = { ok: "mit EPG", noprog: "keine Programme", none: "kein Treffer", gen: "EPG aus Kanalname", event: "Event ohne EPG", excluded: "ausgeschlossen" };
const CONF = {
  consensus: ["ok", "Konsens"],
  single: ["", "Einzelquelle"],
  conflict: ["warn", "Konflikt"],
  override: ["run", "Manuell"],
  empty: ["warn", "Leer"],
  foreign: ["warn", "Nur anderes Land"],
  none: ["bad", "Kein Treffer"],
};
const REASON = {
  empty: "Leer", disagree: "Abweichend", duplicate: "Doppelt", override: "Überstimmt (manuell)",
  placeholder: "Nur Platzhalter", copy: "Kopiertes Programm", foreign: "Gleiches Programm, anderes Land",
  foreign_only: "Nur in anderem Land – vermutlich anderes Programm",
  detail: "Gleiches Programm, andere Quelle ausführlicher",
  fuzzy: "Nur ähnlicher Name – genauer Treffer vorhanden",
  variant: "Nur Namensvariante – genauer Treffer vorhanden",
};
const hhmm = (sec) => new Date(sec * 1000).toLocaleString("de-DE", { weekday: "short", hour: "2-digit", minute: "2-digit" });
const MAX_ROWS = 1500;
const CC_NAME = {
  de: "Deutschland", at: "Österreich", ch: "Schweiz", uk: "Großbritannien", us: "USA", es: "Spanien", fr: "Frankreich",
  it: "Italien", nl: "Niederlande", pl: "Polen", tr: "Türkei", pt: "Portugal", ca: "Kanada", ar: "Arabisch",
  ex: "Ex-Jugoslawien", ru: "Russland", in: "Indien", latam: "Lateinamerika", mx: "Mexiko", br: "Brasilien",
  se: "Schweden", dk: "Dänemark", no: "Norwegen", fi: "Finnland", is: "Island", be: "Belgien", ie: "Irland",
  gr: "Griechenland", cz: "Tschechien", sk: "Slowakei", hu: "Ungarn", ro: "Rumänien", bg: "Bulgarien",
  hr: "Kroatien", rs: "Serbien", si: "Slowenien", ba: "Bosnien", mk: "Nordmazedonien", al: "Albanien",
  ua: "Ukraine", il: "Israel", ir: "Iran", ku: "Kurdisch", af: "Afghanistan", pk: "Pakistan", ph: "Philippinen",
  id: "Indonesien", au: "Australien", nz: "Neuseeland", za: "Südafrika", afr: "Afrika", asia: "Asien",
  nordic: "Skandinavien", lu: "Luxemburg", lt: "Litauen", lv: "Lettland", ee: "Estland", am: "Armenien",
};
// Uebrige Laenderkuerzel (JP, KR, VN ...): deutscher Name vom Browser, sonst das Kuerzel
let REGION_NAMES = null;
try {
  REGION_NAMES = new Intl.DisplayNames(["de"], { type: "region" });
} catch (e) {
  REGION_NAMES = null;
}
const regionName = (cc) => {
  if (!REGION_NAMES || !/^[a-z]{2}$/i.test(cc)) return "";
  try {
    const n = REGION_NAMES.of(cc.toUpperCase());
    return n && n.toUpperCase() !== cc.toUpperCase() ? n : "";
  } catch (e) {
    return "";
  }
};
const ccName = (cc) => CC_NAME[cc] || regionName(cc) || cc.toUpperCase();
const LANG_NAME = {
  DE: "Deutsch", EN: "Englisch", ES: "Spanisch", FR: "Französisch", IT: "Italienisch", TR: "Türkisch", PT: "Portugiesisch",
  NL: "Niederländisch", PL: "Polnisch", AR: "Arabisch", IN: "Indisch", LATAM: "Latino", NORDIC: "Skandinavisch",
  SE: "Schwedisch", DK: "Dänisch", NO: "Norwegisch", FI: "Finnisch", IS: "Isländisch", GR: "Griechisch", RO: "Rumänisch",
  RU: "Russisch", AL: "Albanisch", EX: "Ex-Jugoslawien", BG: "Bulgarisch", HU: "Ungarisch", KU: "Kurdisch", IR: "Persisch",
  IL: "Hebräisch", PH: "Philippinisch", AFR: "Afrika", ASIA: "Asiatisch", PK: "Pakistanisch", SO: "Somali", BE: "Belgien",
  MT: "Maltesisch", CZ: "Tschechisch", SK: "Slowakisch", HR: "Kroatisch", UA: "Ukrainisch", BR: "Brasilianisch",
  LA: "Lateinamerika (LA)", JP: "Japanisch", CN: "Chinesisch", KR: "Koreanisch", BN: "Bengalisch", QC: "Québec (Französisch)",
  AF: "Afghanisch (Dari/Paschtu)", TH: "Thailändisch", VN: "Vietnamesisch", ID: "Indonesisch", MY: "Malaiisch",
  XX: "Andere Schrift (Arabisch, Kyrillisch …)",
};
// Unbekanntes Kuerzel: Land dazuschreiben, damit klar ist, was gemeint ist ("Japan (JP)")
const langName = (l) => LANG_NAME[l] || (regionName(l) ? `${regionName(l)} (${l})` : l);
const L_ROWS = 400;
const SRC_MAX = 30; // Quellen hoechstens (wie MAX_SOURCES im Backend)
const Q_MAX = 500; // Sender pro Prüfung (wie MAX_CHECK im Backend)
const Q_ROWS = 300;
const Q_VERDICT = {
  lower: ["bad", "Schlechter als im Namen"],
  higher: ["run", "Besser als im Namen"],
  untagged: ["", "Name ohne Angabe"],
  match: ["ok", "Stimmt"],
  err: ["warn", "Nicht prüfbar"],
  open: ["", "Ungeprüft"],
};
const Q_FILTERS = [["all", "Alle"], ...Object.entries(Q_VERDICT).map(([k, v]) => [k, v[1]])];

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Schluessel fuer manuelle Zuordnungen: die Anbieter-EPG-ID nur, wenn sie tatsaechlich verwendet wird
// (ignorierte IDs wie "TS" oder "null" landen nicht als Ausgabe-ID im EPG) - sonst der Kanalname.
const overrideKey = (r) => (r.epg && String(r.out).toLowerCase() === String(r.epg).toLowerCase() ? r.epg : r.name);
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("de-DE"));

function ago(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  const s = Math.round((Date.now() - d.getTime()) / 1000);
  const rel = s < 60 ? "gerade eben" : s < 3600 ? `vor ${Math.round(s / 60)} min` : s < 86400 ? `vor ${Math.round(s / 3600)} h` : `vor ${Math.round(s / 86400)} Tagen`;
  return `${d.toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })} (${rel})`;
}

// nur die relative Zeit: "vor 10 min" (fuer knappe Kacheln; das Datum steht im Tooltip)
function rel(iso) {
  if (!iso) return "–";
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  return s < 60 ? "gerade eben" : s < 3600 ? `vor ${Math.round(s / 60)} min` : s < 86400 ? `vor ${Math.round(s / 3600)} h` : `vor ${Math.round(s / 86400)} Tagen`;
}
const size = (b) => (b == null ? "–" : b < 1e6 ? "<1 MB" : b >= 1e9 ? `${(b / 1e9).toLocaleString("de-DE", { maximumFractionDigits: 2 })} GB` : `${Math.round(b / 1e6).toLocaleString("de-DE")} MB`);

function dur(sec) {
  if (sec == null) return "–";
  sec = Math.round(sec);
  return sec < 60 ? `${sec} s` : `${Math.floor(sec / 60)} min ${sec % 60} s`;
}
const mb = (b) => (b == null ? "–" : `${(b / 1048576).toLocaleString("de-DE", { maximumFractionDigits: b < 10485760 ? 1 : 0 })} MB`);
const SRC_ICON = { ok: "✓", unchanged: "✓", cached: "⟳", failed: "✗" };
const SRC_CLS = { ok: "ok", unchanged: "ok", cached: "warn", failed: "bad" };

// Event ohne Termin im Namen: alle erzeugten Bloecke tragen "Sendezeit unbekannt"
const undated = (g) => Array.isArray(g) && g.length > 0 && g.every((x) => String(x[3] || "").includes("Sendezeit unbekannt"));
const etaText = (eta) => (eta == null ? "Restzeit wird ermittelt …" : eta <= 0 ? "gleich fertig …" : `noch ca. ${dur(eta)}`);

// Sekundengenaue Zeiten zwischen zwei Server-Meldungen: Serverwert + seit Empfang vergangene Zeit
function liveTimes(root, p, since) {
  const drift = Math.max(0, (Date.now() - since) / 1000);
  const el = root.querySelector('[data-live="elapsed"]');
  const eta = root.querySelector('[data-live="eta"]');
  if (el && p.elapsed != null) el.textContent = dur(p.elapsed + drift);
  if (eta) eta.textContent = etaText(p.eta == null ? null : Math.max(0, p.eta - drift));
}

// Live-Kacheln waehrend eines Laufs (Werte aus progress.run = ganzer Lauf, progress.now = aktuelle Phase)
function liveHtml(p) {
  const r = p.run || {};
  const n = p.now || {};
  const tiles = [];
  const tile = (label, value, sub) =>
    tiles.push(`<div class="lt"><div class="lv">${value}</div><div class="ll">${esc(label)}</div>${sub ? `<div class="ls">${sub}</div>` : ""}</div>`);
  // Zeiten laufen im Browser sekündlich weiter (liveTimes), ohne den Block neu aufzubauen
  tile("Verstrichen", `<span data-live="elapsed">${esc(dur(p.elapsed))}</span>`,
    `<span data-live="eta">${esc(etaText(p.eta))}</span>`);
  if (r.channels != null)
    tile("Kanäle (Playlist)", esc(fmt(r.channels)), r.categories ? `${esc(fmt(r.categories))} Kategorien${r.included != null ? ` · ${esc(fmt(r.included))} aktiv` : ""}` : "");
  if (r.sources_total != null)
    tile("Quellen geladen", `${esc(fmt(r.sources_done))} / ${esc(fmt(r.sources_total))}`,
      r.source_channels != null ? `${esc(fmt(r.source_channels))} EPG-Kanäle` : "");
  if (r.downloaded != null || p.stage === "download") {
    const live = p.stage === "download" && n.speed ? `${esc(mb(n.speed))}/s` : "";
    tile("Heruntergeladen", esc(mb(r.downloaded || 0)), live);
  }
  if (r.groups != null) tile("Kandidaten", esc(fmt(r.candidates)), `für ${esc(fmt(r.groups))} EPG-Kanäle`);
  if (r.with_match != null) tile("Mit Treffer", esc(fmt(r.with_match)), r.groups ? `${Math.round((100 * r.with_match) / r.groups)} % der EPG-Kanäle` : "");
  if (n.scanned != null) tile(p.stage === "build" ? "Sendungen gelesen" : "Sendungen geprüft", esc(fmt(n.scanned)), "");
  if (n.written != null) tile("Sendungen geschrieben", esc(fmt(n.written)), n.out_channels != null ? `${esc(fmt(n.out_channels))} Kanäle im EPG` : "");
  if (r.programmes != null) tile("Sendungen im EPG", esc(fmt(r.programmes)), n.xml_mb != null ? `XML ${esc(fmt(n.xml_mb))} MB` : "");
  // Datei und MB stehen schon in der Statuszeile darueber - hier nur der Schritt
  const step = n.step ? `Schritt ${esc(fmt(n.step[0]))} / ${esc(fmt(n.step[1]))}` : "";
  const srcs = (r.sources || [])
    .map((x) => `<span class="sc ${SRC_CLS[x.status] || ""}" title="${esc(SRC_STATUS[x.status] || x.status)} · ${esc(x.mb)} MB · ${esc(x.s)} s">${SRC_ICON[x.status] || "•"} ${esc(x.name)}</span>`)
    .join("");
  const times = Object.entries(p.stage_times || {})
    .map(([k, v]) => `${esc(STAGE[k] || k)} ${esc(dur(v))}`)
    .join(" · ");
  return `
    ${step ? `<div class="small">${step}</div>` : ""}
    <div class="live">${tiles.join("")}</div>
    ${srcs ? `<div class="srcchips">${srcs}</div>` : ""}
    ${times ? `<div class="small muted">Abgeschlossene Phasen: ${times}</div>` : ""}`;
}

const STYLES = `
:host { display:block; height:100%; background:var(--primary-background-color,#fafafa); color:var(--primary-text-color,#212121);
  font-family:var(--paper-font-body1_-_font-family, Roboto, sans-serif); --ok:var(--success-color,#43a047);
  --bad:var(--error-color,#db4437); --warn:var(--warning-color,#ffa600); }
.toolbar { display:flex; align-items:center; gap:12px; height:56px; padding:0 16px; box-sizing:border-box;
  background:var(--app-header-background-color, var(--primary-color,#03a9f4)); color:var(--app-header-text-color, #fff);
  position:sticky; top:0; z-index:2; }
.toolbar .title { font-size:20px; flex:1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.toolbar select { background:transparent; color:inherit; border:1px solid currentColor; border-radius:6px; padding:4px 8px; font:inherit; }
.toolbar select option { color:#000; }
.tabs { display:flex; gap:4px; padding:0 8px; overflow-x:auto; position:sticky; top:56px; z-index:2;
  background:var(--app-header-background-color, var(--primary-color,#03a9f4)); color:var(--app-header-text-color,#fff); }
.tabs button { background:transparent; color:inherit; border-radius:0; padding:10px 14px; opacity:.75; border-bottom:2px solid transparent; white-space:nowrap; }
.tabs button[aria-selected=true] { opacity:1; border-bottom-color:currentColor; font-weight:500; }
.tabs .tab-sep { align-self:center; margin:0 2px 0 10px; padding-left:12px; border-left:1px solid currentColor; font-size:11px; opacity:.6; text-transform:uppercase; letter-spacing:.05em; white-space:nowrap; }
.tabs button.detail { font-size:13px; }
.l-star { font-size: 16px; min-width: 32px; } .l-star.on { color: #f2b01e; }
      .l-sec.box { border:1px solid var(--divider-color,#e0e0e0); border-radius:10px; padding:2px 12px; margin:8px 0; }
.l-sec.box > summary { display:flex; gap:10px; align-items:baseline; flex-wrap:wrap; padding:10px 0; list-style:none; }
.l-sec.box > summary::-webkit-details-marker { display:none; }
.l-sec.box > summary::before { content:"▶"; font-size:10px; transition:transform .15s; }
.l-sec.box[open] > summary::before { transform:rotate(90deg); }
.l-sec.box > summary .sum { color:var(--secondary-text-color,#727272); font-size:13px; flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.l-sec.box > .body { padding:0 0 12px; }
.tabs .badge { display:inline-block; min-width:18px; margin-left:6px; padding:0 5px; border-radius:9px; font-size:11px; line-height:18px;
  background:var(--warn); color:#fff; text-align:center; }
section { display:flex; flex-direction:column; gap:16px; min-width:0; }
[hidden] { display:none !important; }  /* sonst schlaegt "display:inline-block" das hidden-Attribut (Badge "0") */
section > * { min-width:0; }
.hints { display:flex; flex-direction:column; gap:8px; }
.hint-item { display:flex; align-items:center; gap:10px; padding:10px 12px; border-radius:8px; background:var(--secondary-background-color,#f5f5f5); flex-wrap:wrap; }
.hint-item .ico { font-size:18px; }
.hint-item .txt { flex:1; min-width:180px; }
.hint-item.bad { border-left:4px solid var(--bad); } .hint-item.warn { border-left:4px solid var(--warn); } .hint-item.ok { border-left:4px solid var(--ok); }
details.more > summary { cursor:pointer; color:var(--secondary-text-color,#727272); padding:4px 0 10px; }
.stages { display:flex; gap:4px; flex-wrap:wrap; font-size:11px; }
.stages span { padding:1px 6px; border-radius:4px; background:var(--secondary-background-color,#eee); color:var(--secondary-text-color,#727272); }
.live { display:grid; grid-template-columns:repeat(auto-fill,minmax(140px,1fr)); gap:8px; }
.live .lt { padding:8px 10px; border-radius:8px; background:var(--secondary-background-color,#f5f5f5); min-width:0; }
.live .lv { font-size:18px; font-weight:500; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.live .ll { font-size:12px; color:var(--secondary-text-color,#727272); }
.live .ls { font-size:11px; color:var(--secondary-text-color,#727272); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.srcchips { display:flex; gap:4px; flex-wrap:wrap; font-size:11px; }
.srcchips .sc { padding:1px 6px; border-radius:4px; background:var(--secondary-background-color,#eee); max-width:220px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.srcchips .sc.ok { color:var(--ok); } .srcchips .sc.warn { color:var(--warn); } .srcchips .sc.bad { color:var(--bad); }
.stages span.done { background:var(--ok); color:#fff; } .stages span.now { background:var(--primary-color,#03a9f4); color:#fff; }
.content { padding:16px; max-width:1400px; margin:0 auto; display:flex; flex-direction:column; gap:16px; box-sizing:border-box; }
.card { background:var(--card-background-color,#fff); border-radius:var(--ha-card-border-radius,12px);
  box-shadow:var(--ha-card-box-shadow,none); border:1px solid var(--divider-color,#e0e0e0); padding:16px; }
.card h2 { margin:0 0 12px; font-size:18px; font-weight:500; display:flex; align-items:center; gap:8px; }
.muted { color:var(--secondary-text-color,#727272); }
.small { font-size:12px; }
button { font:inherit; cursor:pointer; border-radius:6px; border:none; padding:6px 14px; background:var(--primary-color,#03a9f4); color:var(--text-primary-color,#fff); }
button.flat { background:transparent; color:var(--primary-color,#03a9f4); border:1px solid var(--divider-color,#e0e0e0); }
button:disabled { opacity:.5; cursor:default; }
.toolbar button { background:rgba(255,255,255,.18); color:inherit; }
.status { display:flex; flex-direction:column; gap:8px; }
.status-line { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.pill { border-radius:999px; padding:2px 10px; font-size:12px; font-weight:500; color:#fff; background:var(--secondary-text-color,#727272); white-space:nowrap; }
.pill.ok { background:var(--ok); } .pill.bad { background:var(--bad); } .pill.warn { background:var(--warn); } .pill.run { background:var(--primary-color,#03a9f4); }
.bar { height:8px; border-radius:4px; background:var(--divider-color,#e0e0e0); overflow:hidden; display:flex; }
.bar > span { display:block; height:100%; }
.bar .fill { background:var(--primary-color,#03a9f4); transition:width .4s; }
.bar .ok { background:var(--ok); } .bar .warn { background:var(--warn); } .bar .bad { background:var(--bad); }
.err { color:var(--bad); }
.tiles { display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:12px; }
.tile { background:var(--card-background-color,#fff); border:1px solid var(--divider-color,#e0e0e0); border-radius:var(--ha-card-border-radius,12px); padding:12px 14px; }
.tile .v { font-size:26px; font-weight:500; line-height:1.2; }
.tile .l { font-size:13px; color:var(--secondary-text-color,#727272); }
.tile.ok .v { color:var(--ok); } .tile.bad .v { color:var(--bad); } .tile.warn .v { color:var(--warn); }
table { width:100%; border-collapse:collapse; font-size:14px; }
th, td { text-align:left; padding:8px 6px; border-bottom:1px solid var(--divider-color,#e0e0e0); vertical-align:top; }
th { font-weight:500; color:var(--secondary-text-color,#727272); font-size:12px; text-transform:uppercase; letter-spacing:.03em; }
td.num, th.num { text-align:right; white-space:nowrap; }
.url { display:flex; gap:8px; align-items:center; margin-top:4px; }
.url code { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; background:var(--secondary-background-color,#f5f5f5); padding:4px 8px; border-radius:4px; font-size:12px; }
.controls { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:12px; }
.controls input { flex:1; min-width:200px; font:inherit; padding:8px 10px; border-radius:6px; border:1px solid var(--divider-color,#e0e0e0); background:var(--card-background-color,#fff); color:var(--primary-text-color,#212121); }
.chip { border:1px solid var(--divider-color,#e0e0e0); background:transparent; color:var(--primary-text-color,#212121); border-radius:999px; padding:4px 12px; font-size:13px; }
.chip.active { background:var(--primary-color,#03a9f4); color:var(--text-primary-color,#fff); border-color:var(--primary-color,#03a9f4); }
.chip .n { opacity:.7; margin-left:4px; }
.l-scopes { display:grid; gap:6px; margin-bottom:8px; }
.l-h { margin:16px 0 6px; font-size:15px; font-weight:500; }
.l-sec { margin:8px 0; } .l-sec > summary { cursor:pointer; padding:6px 0; }
.l-foot { border-top:1px solid var(--divider-color,#e0e0e0); margin-top:12px; padding-top:8px; }
.sys { margin-top:12px; } .sys h2 { margin-top:0; }
.sys .rowline { font-size:13px; color:var(--secondary-text-color,#727272); margin-top:8px; }
.l-scope { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
.l-scope b { min-width:110px; font-weight:500; }
.l-favs { display:grid; gap:4px; }
.l-fav { display:grid; grid-template-columns:minmax(140px,220px) minmax(0,1fr) auto; gap:10px; align-items:center; padding:4px 0; border-top:1px solid var(--divider-color,#eee); }
.l-fav-btn { display:flex; gap:2px; }
.l-name { display:flex; gap:8px; align-items:center; min-width:0; }
.l-name > div { min-width:0; overflow:hidden; text-overflow:ellipsis; }
.l-logo { width:32px; height:32px; flex:none; border-radius:6px; background:var(--secondary-background-color,#eee); object-fit:contain; }
.cat { border-bottom:1px solid var(--divider-color,#e0e0e0); }
.cat-h { display:flex; align-items:center; gap:10px; padding:10px 4px; cursor:pointer; user-select:none; }
.cat-h:hover { background:var(--secondary-background-color,#f5f5f5); }
.cat-h .arrow { width:14px; transition:transform .15s; color:var(--secondary-text-color,#727272); }
.cat.open .arrow { transform:rotate(90deg); }
.cat-h .name { flex:1; font-weight:500; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.cat-h .counts { font-size:12px; white-space:nowrap; display:flex; gap:8px; }
.cat-h .bar { width:120px; flex:none; }
.c-ok { color:var(--ok); } .c-bad { color:var(--bad); } .c-warn { color:var(--warn); }
.rows { padding:0 0 8px 24px; }
.row { display:grid; grid-template-columns:14px minmax(140px,2fr) minmax(100px,1.3fr) minmax(140px,2fr) 90px; gap:10px; align-items:center;
  padding:6px 4px; font-size:14px; border-top:1px solid var(--divider-color,#eee); cursor:pointer; }
.row:hover { background:var(--secondary-background-color,#f5f5f5); }
.row > * { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.dot { width:10px; height:10px; border-radius:50%; background:var(--bad); }
.dot.ok { background:var(--ok); } .dot.noprog { background:var(--warn); }
.tag { display:inline-block; font-size:11px; padding:1px 6px; border-radius:4px; background:var(--secondary-background-color,#eee); margin-left:4px; }
.tag.multi { background:var(--primary-color,#03a9f4); color:var(--text-primary-color,#fff); }
.detail { grid-column:1/-1; white-space:normal; cursor:default; padding:4px 0 6px 24px; font-size:13px; }
.detail table { font-size:13px; } .detail td, .detail th { padding:4px 6px; }
.empty { padding:24px; text-align:center; color:var(--secondary-text-color,#727272); }
.methods { display:flex; gap:8px; flex-wrap:wrap; }
.src-row td { vertical-align:middle; }
.src-row.off { opacity:.5; }
.src-actions { white-space:nowrap; text-align:right; }
.icon-btn { background:transparent; color:var(--primary-text-color,#212121); border:1px solid var(--divider-color,#e0e0e0); padding:2px 8px; margin-left:2px; }
.icon-btn.del { color:var(--bad); }
.add { display:flex; gap:8px; margin-top:12px; flex-wrap:wrap; }
.gap-copy { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:14px; }
.gap-table td { vertical-align:top; }
.gap-urls { display:flex; flex-wrap:wrap; gap:6px; }
.gap-add { font-size:12px; padding:4px 8px; }
.add input { flex:1; min-width:240px; font:inherit; padding:8px 10px; border-radius:6px; border:1px solid var(--divider-color,#e0e0e0); background:var(--card-background-color,#fff); color:var(--primary-text-color,#212121); }
.hint { font-size:12px; color:var(--secondary-text-color,#727272); margin-top:8px; }
.notice { margin-top:8px; padding:8px 12px; border-radius:6px; background:var(--secondary-background-color,#f0f0f0); font-size:13px; display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
.next { color:var(--secondary-text-color,#727272); }
.next li { margin:0; } .next ul { margin:0; padding-left:16px; }
tr.rej td { color:var(--secondary-text-color,#727272); }
.cat.off .cat-h .name { text-decoration:line-through; opacity:.6; }
.cat-h input[type=checkbox] { margin:0; cursor:pointer; }
.c-mut { color:var(--secondary-text-color,#727272); }
.c-gen { color:var(--primary-color,#03a9f4); } .dot.gen { background:var(--primary-color,#03a9f4); }
.dot.event, .dot.excluded { background:var(--divider-color,#bbb); }
.controls select { font:inherit; padding:6px 8px; border-radius:6px; border:1px solid var(--divider-color,#e0e0e0); background:var(--card-background-color,#fff); color:var(--primary-text-color,#212121); }
.override-row { display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center; }
.override-row input { font:inherit; padding:4px 8px; border-radius:6px; border:1px solid var(--divider-color,#e0e0e0); background:var(--card-background-color,#fff); color:var(--primary-text-color,#212121); min-width:200px; }
/* Flex-Kinder duerfen schmaler als ihr Inhalt werden - sonst sprengt eine breite Tabelle die ganze Seite */
.content > *, .toolbar > * { min-width:0; }
.status, .notice, .err, .hint { overflow-wrap:anywhere; }
.src-table td:nth-child(3) { min-width:150px; } .src-table td:nth-child(3) .small { word-break:break-all; }
.toolbar button, .toolbar select { flex:none; }
.table-wrap { overflow-x:auto; -webkit-overflow-scrolling:touch; max-width:100%; }
.toolbar .short { display:none; }
.l-grid { display:grid; grid-template-columns:110px minmax(0,1fr) auto; gap:6px 10px; align-items:center; }
.l-grid code { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; background:var(--secondary-background-color,#f5f5f5); padding:4px 8px; border-radius:4px; font-size:12px; min-width:0; }
.l-check { display:inline-flex; gap:6px; align-items:center; cursor:pointer; }
.controls .l-check input { flex:none; min-width:0; width:auto; }
.l-row select { min-width:0; max-width:100%; font:inherit; }
.l-row { display:grid; grid-template-columns:minmax(0,2fr) 70px 70px minmax(0,1.4fr) auto; gap:10px; align-items:center; padding:6px 4px; border-top:1px solid var(--divider-color,#eee); font-size:14px; }
.l-row.off { opacity:.5; } .l-row .sub { font-size:11px; color:var(--secondary-text-color,#727272); }
.l-row > * { min-width:0; overflow:hidden; text-overflow:ellipsis; }
.l-actions { display:flex; gap:4px; align-items:center; flex-wrap:wrap; justify-content:flex-end; }
.l-actions select { max-width:150px; }
.cat-h .icon-btn { padding:0 6px; }
@media (max-width:700px) { .l-grid { grid-template-columns:minmax(0,1fr) auto; } .l-grid .lab { grid-column:1 / -1; font-size:12px; }
  .l-row { grid-template-columns:minmax(0,1fr) auto; } .l-row .opt { display:none; } }
.q-table .pill { display:inline-block; } .q-table td { vertical-align:middle; }
.row:focus-visible, .cat-h:focus-visible { outline:2px solid var(--primary-color,#03a9f4); outline-offset:-2px; }
.row.open { background:var(--secondary-background-color,#f5f5f5); }
@media (max-width:700px) {
  .tabs { padding:0; gap:0; } .tabs button { padding:10px 6px; flex:1 0 auto; font-size:14px; }
  .tabs .tab-sep { font-size:0; margin:0 4px; padding-left:4px; height:20px; }
  .tabs .badge { margin-left:3px; }
  .src-table .pill { white-space:normal; }
  .hint-item { align-items:flex-start; }
  .hint-item .txt { flex:1 1 220px; min-width:0; }
  .hint-item button { margin-left:auto; }
  .toolbar { gap:6px; padding:0 4px 0 0; }
  .toolbar .title { font-size:18px; }
  .toolbar .long { display:none; } .toolbar .short { display:inline; }
  .toolbar button { padding:8px 10px; min-width:40px; }
  .toolbar select { max-width:34vw; }
  .content { padding:8px; gap:12px; }
  .card { padding:12px; }
  .tiles { grid-template-columns:repeat(auto-fill,minmax(110px,1fr)); gap:8px; }
  .tile { padding:8px 10px; } .tile .v { font-size:20px; } .tile .l { font-size:12px; }
  .src-table .opt, .src-table th:first-child, .src-table td:first-child { display:none; }
  /* Fehlende Quellen: jede Zeile als Block, Vorschlaege darunter umbrechen statt seitlich scrollen */
  .gap-table thead, .gap-table .opt { display:none; }
  .gap-table, .gap-table tbody, .gap-table tr, .gap-table td { display:block; width:auto; }
  .gap-table tr { padding:8px 0; border-bottom:1px solid var(--divider-color,#e0e0e0); }
  .gap-table td { border:none; padding:2px 0; }
  .gap-urls .gap-add, .gap-urls .pill { max-width:100%; white-space:normal; overflow-wrap:anywhere; text-align:left; }
  .src-table th, .src-table td { padding:8px 3px; }
  .src-table td:nth-child(3) { min-width:96px; }
  .src-actions .icon-btn { min-width:34px; padding:6px 0; margin-left:1px; }
  .icon-btn { padding:6px 10px; min-width:36px; min-height:36px; }
  button { min-height:36px; }
  .chip { min-height:32px; }
  .controls input, .add input { min-width:0; width:100%; flex-basis:100%; }
  .cat-h { gap:6px; padding:10px 2px; }
  .cat-h .bar { display:none; }
  .cat-h .counts { font-size:11px; gap:5px; } .cat-h .counts .c-mut { display:none; }
  .cat-h input[type=checkbox] { width:20px; height:20px; }
  .rows { padding:0 0 8px 4px; }
  .row { grid-template-columns:14px 1fr auto; row-gap:2px; }
  .row .c-epg { display:none; }
  .row .c-src { grid-column:2 / -1; grid-row:2; white-space:normal; font-size:12px; color:var(--secondary-text-color,#727272); }
  .row .c-src br { display:none; } .row .c-src .next { margin-left:6px; }
  .detail { padding:4px 0 6px 0; }
  /* Kandidaten-/Vorschlagstabellen als Bloecke statt 7 enger Spalten */
  .detail thead { display:none; }
  .detail table, .detail tbody { display:block; }
  .detail tr { display:flex; flex-wrap:wrap; align-items:baseline; gap:2px 10px; padding:8px 0; border-bottom:1px solid var(--divider-color,#e0e0e0); }
  .detail td { border:0; padding:0; }
  .detail td.next { flex-basis:100%; }
  .detail td:last-child { margin-left:auto; }
  .override-row input { min-width:0; flex:1 1 100%; }
  .url .small { display:none; }
}
`;

class XtreamEpgPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._entries = [];
    this._entryId = null;
    this._status = null;
    this._report = null;
    this._rows = null;
    this._filter = "all";
    this._search = "";
    this._open = new Set();
    this._detail = new Set();
    this._narrow = false;
    this._q = {}; // Bildqualität: Stream-ID -> Messung
    this._qRev = null;
    this._qFilter = "all";
    this._qSearch = "";
    this._qCat = "";
    this._lu = null; // Playlist: Vorschau + Zugang
    this._luOpen = new Set();
    try {
      this._luSec = JSON.parse(localStorage.getItem("xtream_epg_lu_sec") || "{}") || {};
    } catch (e) {
      this._luSec = {};
    }
    this._luSearch = "";
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (first) this._init();
  }
  set narrow(n) {
    this._narrow = n;
    if (this._menu) this._menu.narrow = n;
  }
  set panel(p) {}
  set route(r) {}

  connectedCallback() {
    if (this._hass && this._entryId && !this._unsubP) this._subscribe();
    let n = 0;
    this._tick = setInterval(() => {
      const p = this._status?.progress;
      if (p?.running && this.shadowRoot) liveTimes(this.shadowRoot, p, this._statusAt || Date.now());
      if (++n % 30 === 0) this._renderStatus(); // "vor x min" aktuell halten
    }, 1000);
  }
  disconnectedCallback() {
    this._unsubscribe();
    clearInterval(this._tick);
  }

  // ---------- Daten ----------
  async _init() {
    this._skeleton();
    try {
      this._entries = await this._hass.callWS({ type: "xtream_epg/entries" });
    } catch (e) {
      this._fatal(`Konnte Daten nicht laden: ${e.message || e}`);
      return;
    }
    if (!this._entries.length) {
      this._fatal("Keine Playlist eingerichtet. Einstellungen → Geräte & Dienste → Xtream IPTV Hub hinzufügen.");
      return;
    }
    const saved = localStorage.getItem("xtream_epg_entry");
    this._entryId = this._entries.some((e) => e.entry_id === saved) ? saved : this._entries[0].entry_id;
    this._renderEntrySelect();
    this._selectEntry(this._entryId);
  }

  _selectEntry(id) {
    this._entryId = id;
    localStorage.setItem("xtream_epg_entry", id);
    this._status = null;
    this._report = null;
    this._rows = null;
    this._open.clear();
    this._detail.clear();
    this._q = {};
    this._qRev = null;
    this._qCat = "";
    this._lu = null;
    this._luKey = null;
    this._renderAll();
    this._subscribe();
    this._loadReport();
    if (this._tab === "debug") this._showDebug();
    if (this._tab === "lineup") this._loadLineup();
  }

  _subscribe() {
    this._unsubscribe();
    this._unsubP = this._hass.connection.subscribeMessage((s) => this._onStatus(s), {
      type: "xtream_epg/subscribe",
      entry_id: this._entryId,
    });
    this._unsubP.catch((e) => this._fatal(`Abo fehlgeschlagen: ${e.message || e}`));
  }
  _unsubscribe() {
    if (this._unsubP) {
      this._unsubP.then((u) => u()).catch(() => {});
      this._unsubP = null;
    }
  }

  _onStatus(s) {
    const wasRunning = this._status?.progress?.running;
    const prevUpdate = this._status?.stats?.last_update;
    this._status = s;
    this._statusAt = Date.now();
    if (wasRunning && !s.progress.running) this._sourcesDirty = false;
    this._renderStatus();
    this._renderTiles();
    this._renderSources();
    if (!this._rows) this._renderList();
    this._onQuality(s.quality);
    this._renderAudio();
    this._onLineup(s.lineup);
    if ((wasRunning && !s.progress.running) || (prevUpdate && prevUpdate !== s.stats?.last_update)) {
      this._loadReport();
      if (this._tab === "debug") this._showDebug();
      if (wasRunning && !s.progress.running) this._toast(s.error ? "Lauf fehlgeschlagen" : "Lauf fertig – EPG und Playlist aktuell ✓");
    }
  }

  async _loadReport() {
    const id = this._entryId;
    this._listMsg("Lade Kanalliste …");
    try {
      const r = await this._hass.callWS({ type: "xtream_epg/report", entry_id: id });
      if (id !== this._entryId) return;
      this._report = r;
      this._detail.clear();
      this._buildRows();
    } catch (e) {
      this._report = null;
      this._rows = null;
      this._listMsg(`Report nicht lesbar: ${esc(e.message || e)}`);
      return;
    }
    this._renderTiles();
    this._renderSources();
    this._renderFilters();
    this._renderList();
    this._renderQualityCats();
    this._renderQuality();
  }

  _buildRows() {
    const r = this._report;
    if (!r || !Array.isArray(r.channels) || r.format !== 2) {
      this._rows = null;
      return;
    }
    const names = r.source_names || [];
    const catName = new Map((r.categories || []).map(([id, name]) => [String(id), name]));
    this._rows = r.channels.map((c, i) => {
      const e = (r.epg || {})[c.out] || { m: [], r: [], p: {}, c: "none", v: [0, 0] };
      const prog = Object.values(e.p || {}).reduce((a, b) => a + b, 0);
      const matched = e.m.length > 0;
      const gen = (e.g || []).length ? e.g[e.g.length - 1] : null; // selbst erzeugt: [start, stop, titel, untertitel]
      const state = c.k === "excluded" ? "excluded" : !matched ? (c.k === "event" ? (gen ? "gen" : "event") : "none") : prog > 0 ? "ok" : "noprog";
      const multi = e.m.length + e.r.length > 1;
      const hasEmpty = e.r.some((x) => x[5] === "empty" || x[5] === "placeholder" || x[5] === "copy");
      const srcText = e.m.map((m) => `${names[m[0]] ?? "#" + m[0]} · ${METHOD[m[2]] || m[2]}`).join(", ");
      const next = (e.m.find((m) => m[4] && m[4].length) || [])[4]?.[0] || null;
      return {
        i, ...c, e, prog, matched, multi, hasEmpty, state, srcText, next, gen,
        key: `${c.name} ${c.epg} ${c.out} ${[...e.m, ...e.r].map((m) => m[1]).join(" ")} ${catName.get(c.cat) || ""}`.toLowerCase(),
      };
    }).filter((row) => row.k !== "header"); // Trennzeilen ("##### SPORT #####") ausblenden
    this._headers = r.channels.filter((c) => c.k === "header").length;
    const known = new Map((r.categories || []).map(([id, name]) => [String(id), name]));
    const groups = new Map();
    for (const [id, name] of r.categories || []) groups.set(String(id), { id: String(id), name, rows: [] });
    for (const row of this._rows) {
      const id = known.has(row.cat) ? row.cat : "__none";
      if (!groups.has(id)) groups.set(id, { id, name: "Ohne Kategorie", rows: [] });
      groups.get(id).rows.push(row);
    }
    this._groups = [...groups.values()].filter((g) => g.rows.length);
  }

  _counts() {
    const c = { all: 0, ok: 0, noprog: 0, none: 0, multi: 0, conflict: 0, foreign: 0, empty: 0, gen: 0, event: 0, excluded: 0 };
    for (const r of this._rows || []) {
      c.all++;
      c[r.state]++;
      if (r.multi) c.multi++;
      if (r.e.c === "conflict") c.conflict++;
      if (r.e.c === "foreign") c.foreign++;
      if (r.hasEmpty) c.empty++;
    }
    return c;
  }

  _match(row) {
    const f = this._filter;
    const ok =
      f === "all" ? true
      : f === "multi" ? row.multi
      : f === "conflict" ? row.e.c === "conflict"
      : f === "foreign" ? row.e.c === "foreign"
      : f === "empty" ? row.hasEmpty
      : row.state === f;
    return ok && (!this._search || row.key.includes(this._search));
  }

  // ---------- Rendering ----------
  _skeleton() {
    this.shadowRoot.innerHTML = `
      <style>${STYLES}</style>
      <div class="toolbar">
        <span id="menu"></span>
        <div class="title">IPTV Hub</div>
        <select id="entry" hidden aria-label="Playlist wählen"></select>
        <button id="refresh" disabled title="Senderliste, EPG und Playlist jetzt neu erstellen" aria-label="Jetzt aktualisieren"><span class="long">Jetzt aktualisieren</span><span class="short">↻</span></button>
      </div>
      <div class="tabs" role="tablist" id="tabs">${TABS.map(([k, l, detail], i) =>
        `${detail && !TABS[i - 1][2] ? `<span class="tab-sep" aria-hidden="true">Details</span>` : ""}<button role="tab" id="tab-${k}" data-tab="${k}" aria-controls="panel-${k}" aria-selected="false" class="${detail ? "detail" : ""}">${l}<span class="badge" hidden></span></button>`).join("")}</div>
      <div class="content">
        <div id="fatal"></div>
        <div class="card status" id="status"><span class="muted">Lade …</span></div>
        <section id="panel-overview" data-panel="overview" role="tabpanel" aria-labelledby="tab-overview">
          <div class="card"><h2>Hinweise</h2><div class="hints" id="hints"><span class="muted">Lade …</span></div></div>
          <div class="card" id="pl-card"></div>
          <div class="card"><h2>EPG-Zuordnung <span class="small muted">– welche Sender ein Programm haben</span></h2>
            <div class="tiles" id="tiles"></div>
            <details class="more"><summary>Weitere Kennzahlen</summary><div class="tiles" id="tiles2"></div></details></div>
          <div class="card sys" id="system"></div>
        </section>
        <section id="panel-sources" data-panel="sources" role="tabpanel" aria-labelledby="tab-sources" hidden>
          <div class="card" id="sources"></div>
        </section>
        <section id="panel-lineup" data-panel="lineup" role="tabpanel" aria-labelledby="tab-lineup" hidden>
          <div class="card" id="lu-main"></div>
          <div class="card" id="lu-live"></div>
          <div class="card" id="lu-vod"></div>
        </section>
        <section id="panel-quality" data-panel="quality" role="tabpanel" aria-labelledby="tab-quality" hidden>
          <div class="card">
            <h2>Bildqualität prüfen</h2>
            <div class="hint" style="margin:0 0 12px">Jeder Sender wird kurz geöffnet, um die echte Auflösung zu messen (meist 1–3 MB, bei 4K mehr). Während der Prüfung ist eine Verbindung deines Anbieters belegt. Hier siehst du alle Sender deines Anbieters. Die Ergebnisse nutzt die kuratierte Playlist (beste Quelle, gemessene Qualität im Namen) – für sie misst du am besten direkt im Tab Playlist.</div>
            <div class="controls">
              <input id="q-search" type="search" placeholder="Sender suchen, z. B. DAZN …" aria-label="Sender suchen" />
              <select id="q-cat" aria-label="Kategorie"><option value="">Alle Kategorien</option></select>
            </div>
            <div class="controls" id="q-filters"></div>
            <div class="controls">
              <button id="q-start" disabled>Prüfen</button>
              <button class="flat" id="q-stop" hidden>Stoppen</button>
              <button class="flat" id="q-copy" title="Gefilterte Sender als Tabelle in die Zwischenablage">Liste kopieren</button>
            </div>
            <div id="q-state" aria-live="polite"></div>
            <div class="table-wrap" id="q-list"></div>
          </div>
        </section>
        <section id="panel-debug" data-panel="debug" role="tabpanel" aria-labelledby="tab-debug" hidden>
          <div class="card" id="debug"></div>
        </section>
        <section id="panel-channels" data-panel="channels" role="tabpanel" aria-labelledby="tab-channels" hidden>
        <div class="card">
          <h2>Kategorien &amp; Kanäle</h2>
          <div class="controls">
            <input id="search" type="search" placeholder="Kanal, EPG-ID oder Quellen-ID suchen …" />
            <select id="sort" title="Kategorien sortieren">
              <option value="provider">Reihenfolge Anbieter</option>
              <option value="missing">Meiste ohne Treffer</option>
              <option value="name">Name</option>
            </select>
            <button class="flat" id="expand">Alle aufklappen</button>
            <button class="flat" id="collapse">Alle zuklappen</button>
          </div>
          <div class="controls">
            <span class="small muted">Sichtbare Kategorien:</span>
            <button class="flat" id="cat-on">ins EPG aufnehmen</button>
            <button class="flat" id="cat-off">ausschließen</button>
            <button class="flat" id="copy-list" title="Gefilterte Kanäle als Tabelle in die Zwischenablage">Liste kopieren</button>
          </div>
          <div class="controls" id="filters"></div>
          <div id="list-notice"></div>
          <div id="list"></div>
        </div>
        </section>
      </div>`;
    const root = this.shadowRoot;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    root.getElementById("menu").appendChild(this._menu);

    root.getElementById("refresh").addEventListener("click", () => this._refresh());
    root.getElementById("tabs").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-tab]");
      if (b) this._setTab(b.dataset.tab);
    });
    root.getElementById("tabs").addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
      const i = TABS.findIndex(([k]) => k === this._tab);
      const next = TABS[(i + (ev.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length][0];
      this._setTab(next);
      root.getElementById(`tab-${next}`).focus();
    });
    root.getElementById("panel-overview").addEventListener("click", (ev) => {
      const cp = ev.target.closest("[data-copy]");
      if (cp) return this._copy(cp.dataset.copy, cp);
      const b = ev.target.closest("[data-goto]");
      if (!b) return;
      if (b.dataset.filter) {
        this._filter = b.dataset.filter;
        this._renderFilters();
        this._renderList();
      }
      this._setTab(b.dataset.goto);
    });
    root.getElementById("debug").addEventListener("click", (ev) => {
      if (ev.target.id === "debug-copy") this._copy(root.getElementById("debug-text").value, ev.target);
      if (ev.target.id === "debug-reload") this._showDebug();
    });
    root.getElementById("panel-quality").addEventListener("click", (ev) => {
      const f = ev.target.closest("[data-qfilter]");
      const one = ev.target.closest("[data-qcheck]");
      if (f) {
        this._qFilter = f.dataset.qfilter;
        this._renderQuality();
      } else if (one) this._qualityStart([one.dataset.qcheck]);
      else if (ev.target.id === "q-start") this._qualityStart(this._qualityTodo());
      else if (ev.target.id === "q-stop") this._qualityStop(ev.target);
      else if (ev.target.id === "q-copy") this._copy(this._qualityTsv(), ev.target);
    });
    const lu = root.getElementById("panel-lineup");
    lu.addEventListener("click", (ev) => this._lineupClick(ev));
    lu.addEventListener("change", (ev) => this._lineupChange(ev));
    lu.addEventListener("toggle", (ev) => {
      const sec = ev.target.dataset?.sec;
      // nur echte Klicks merken - nicht das Oeffnen/Schliessen beim Neuzeichnen
      if (sec && ev.target.open !== (ev.target.dataset.init === "1")) {
        ev.target.dataset.init = ev.target.open ? "1" : "0";
        this._luSec[sec] = ev.target.open;
        localStorage.setItem("xtream_epg_lu_sec", JSON.stringify(this._luSec));
      }
    }, true);
    let lt;
    lu.addEventListener("input", (ev) => {
      if (ev.target.id !== "lu-search") return;
      clearTimeout(lt);
      lt = setTimeout(() => {
        this._luSearch = ev.target.value.trim().toLowerCase();
        this._renderLineupLive();
      }, 200);
    });
    root.getElementById("q-cat").addEventListener("change", (ev) => {
      this._qCat = ev.target.value;
      this._renderQuality();
    });
    let qt;
    root.getElementById("q-search").addEventListener("input", (ev) => {
      clearTimeout(qt);
      qt = setTimeout(() => {
        this._qSearch = ev.target.value.trim().toLowerCase();
        this._renderQuality();
      }, 200);
    });
    this._setTab(localStorage.getItem(TAB_KEY) || "lineup");
    root.getElementById("entry").addEventListener("change", (ev) => this._selectEntry(ev.target.value));
    let t;
    root.getElementById("search").addEventListener("input", (ev) => {
      clearTimeout(t);
      t = setTimeout(() => {
        this._search = ev.target.value.trim().toLowerCase();
        this._renderList();
      }, 200);
    });
    root.getElementById("expand").addEventListener("click", () => {
      (this._groups || []).forEach((g) => this._open.add(g.id));
      this._renderList();
    });
    root.getElementById("sort").addEventListener("change", (ev) => {
      this._sort = ev.target.value;
      this._renderList();
    });
    root.getElementById("cat-on").addEventListener("click", () => this._setCategories(this._visibleCats(), false));
    root.getElementById("cat-off").addEventListener("click", () => this._setCategories(this._visibleCats(), true));
    root.getElementById("copy-list").addEventListener("click", (ev) => this._copy(this._listTsv(), ev.target));
    root.getElementById("collapse").addEventListener("click", () => {
      this._open.clear();
      this._renderList();
    });
    root.getElementById("filters").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-filter]");
      if (!b) return;
      this._filter = b.dataset.filter;
      this._renderFilters();
      this._renderList();
    });
    root.getElementById("list-notice").addEventListener("click", (ev) => {
      if (ev.target.id === "list-apply") {
        root.getElementById("list-notice").innerHTML = "";
        this._refresh();
      }
    });
    root.getElementById("sources").addEventListener("click", (ev) => {
      if (ev.target.id === "copy-missing") {
        this._copy(this._missingText(), ev.target);
        return;
      }
      const add = ev.target.closest("[data-add]");
      if (add) {
        this._addSource(add.dataset.add);
        return;
      }
      const b = ev.target.closest("[data-act]");
      if (b) {
        const id = b.closest("[data-id]")?.dataset.id;
        if (id) this._sourceAction(b.dataset.act, id);
      } else if (ev.target.id === "src-add") this._addSource();
      else if (ev.target.id === "src-apply") {
        this._sourcesDirty = false;
        this._refresh();
        this._renderSources();
      }
    });
    root.getElementById("sources").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && ev.target.id === "src-url") this._addSource();
    });
    root.getElementById("list").addEventListener("click", (ev) => {
      const act = ev.target.closest(".detail [data-act]");
      if (act) {
        const row = this._rows[Number(act.closest(".row").dataset.i)];
        const key = overrideKey(row);
        const cc = key === row.name ? row.cc : ""; // ueber den Namen: gilt nur fuer das Land dieses Senders
        if (act.dataset.act === "use") this._override(key, act.dataset.id, cc);
        else if (act.dataset.act === "set") {
          const v = act.parentElement.querySelector("[data-role=ovid]").value.trim();
          if (v) this._override(key, v, cc);
        } else if (act.dataset.act === "clear") this._override(key, null, cc);
        return;
      }
      if (ev.target.closest(".detail")) return;
      const cb = ev.target.closest("[data-catcb]");
      if (cb) {
        this._setCategories([cb.dataset.catcb], !cb.checked);
        return;
      }
      const h = ev.target.closest(".cat-h");
      if (h) {
        const id = h.parentElement.dataset.cat;
        this._open.has(id) ? this._open.delete(id) : this._open.add(id);
        this._refocus = `.cat[data-cat="${CSS.escape(id)}"] > .cat-h`;
        this._renderList();
        return;
      }
      const row = ev.target.closest(".row");
      if (row) {
        const i = Number(row.dataset.i);
        this._detail.has(i) ? this._detail.delete(i) : this._detail.add(i);
        this._refocus = `.row[data-i="${i}"]`;
        this._renderList();
      }
    });
    root.getElementById("list").addEventListener("keydown", (ev) => {
      if ((ev.key === "Enter" || ev.key === " ") && ev.target.matches(".cat-h, .row")) {
        ev.preventDefault();
        ev.target.click();
      }
    });
    root.getElementById("status").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-copy]");
      if (b) this._copy(b.dataset.copy, b);
    });
  }

  _setTab(tab) {
    if (!TABS.some(([k]) => k === tab)) tab = "lineup";
    this._tab = tab;
    localStorage.setItem(TAB_KEY, tab);
    const root = this.shadowRoot;
    for (const [k] of TABS) {
      root.getElementById(`panel-${k}`).hidden = k !== tab;
      const b = root.getElementById(`tab-${k}`);
      b.setAttribute("aria-selected", String(k === tab));
      b.tabIndex = k === tab ? 0 : -1;
    }
    if (tab === "debug" && this._entryId) this._showDebug();
    if (tab === "quality") this._renderQuality();
    if (tab === "lineup" && this._entryId) this._loadLineup();
  }

  // ---------- Playlist ----------
  _onLineup(st) {
    if (!st) return;
    const key = JSON.stringify([st.rev, st.running, st.error]);
    if (key === this._luKey) return;
    const reload = this._luKey !== null && st.rev !== JSON.parse(this._luKey)[0];
    this._luKey = key;
    if (this._tab === "lineup" && (reload || !this._lu)) this._loadLineup();
    else this._renderLineupMain();
  }

  async _loadLineup() {
    const id = this._entryId;
    if (!id) return; // noch kein Eintrag gewaehlt
    if (this._luLoading === id) {
      this._luAgain = true; // laeuft schon: danach einmal frisch laden (neuer Stand waehrend der Abfrage)
      return;
    }
    this._luLoading = id;
    this._luAgain = false;
    try {
      const r = await this._hass.callWS({ type: "xtream_epg/lineup", entry_id: id });
      if (id !== this._entryId) return;
      this._lu = r;
    } catch (e) {
      if (id === this._entryId) this._toast(`Playlist nicht lesbar: ${e.message || e}`);
      return;
    } finally {
      if (this._luLoading === id) this._luLoading = null;
      if (this._luAgain && id === this._entryId) setTimeout(() => this._loadLineup(), 0);
    }
    this._renderLineup();
  }

  async _luCall(msg) {
    try {
      const r = await this._hass.callWS({ entry_id: this._entryId, ...msg });
      if (r && r.config) {
        // Antworten auf Einstellungen enthalten keine Vorschau (mehrere MB) - die kommt mit dem Neubau
        this._lu = { ...r, preview: r.preview || this._lu?.preview };
        this._renderLineup();
      }
      return r;
    } catch (e) {
      this._toast(e.message || String(e));
    }
  }
  _luEdit(op, key, value) {
    return this._luCall({ type: "xtream_epg/lineup/edit", op, key, value });
  }

  _lineupGroups() {
    return this._lu?.preview?.groups || [];
  }

  _lineupClick(ev) {
    const t = ev.target;
    const act = t.closest("[data-lu]")?.dataset.lu;
    const copy = t.closest("[data-copy]");
    if (copy) return this._copy(copy.dataset.copy, copy);
    if (!act) {
      const h = t.closest(".cat-h");
      if (h && !t.closest("input,button,select")) {
        const label = h.parentElement.dataset.group;
        this._luOpen.has(label) ? this._luOpen.delete(label) : this._luOpen.add(label);
        this._renderLineupLive();
      }
      return;
    }
    const key = t.closest("[data-key]")?.dataset.key;
    const label = t.closest("[data-group]")?.dataset.group;
    const cfg = this._lu?.config || {};
    if (act === "enable" || act === "disable") this._luCall({ type: "xtream_epg/lineup/config", enabled: act === "enable" });
    else if (act === "country") {
      const cc = t.closest("[data-cc]").dataset.cc;
      const list = cfg.countries || [];
      this._luCall({ type: "xtream_epg/lineup/config", countries: list.includes(cc) ? list.filter((c) => c !== cc) : [...list, cc] });
    } else if (act === "full") {
      // Umfang je Land im Kreis: Alle Sender -> Sport + Top-Sender (falls Top-Liste) -> Nur Sport -> Alle Sender
      const cc = t.closest("[data-cc]").dataset.cc;
      const full = cfg.full || [], sport = cfg.sport_only || [];
      const hasTop = (this._lu?.top_countries || []).includes(cc);
      const without = (l) => l.filter((c) => c !== cc);
      if (full.includes(cc)) this._luCall({ type: "xtream_epg/lineup/config", full: without(full), sport_only: hasTop ? without(sport) : [...without(sport), cc] });
      else if (!sport.includes(cc) && hasTop) this._luCall({ type: "xtream_epg/lineup/config", sport_only: [...sport, cc] });
      else this._luCall({ type: "xtream_epg/lineup/config", full: [...full, cc], sport_only: without(sport) });
    } else if (act === "vod") {
      const cc = t.closest("[data-cc]").dataset.cc;
      const list = cfg[act] || [];
      this._luCall({ type: "xtream_epg/lineup/config", [act]: list.includes(cc) ? list.filter((c) => c !== cc) : [...list, cc] });
    } else if (act === "genre") {
      const g = t.closest("[data-genre]").dataset.genre;
      const list = cfg.drop_genres || [];
      this._luCall({ type: "xtream_epg/lineup/config", drop_genres: list.includes(g) ? list.filter((x) => x !== g) : [...list, g] });
    } else if (act === "region" || act === "region-all") {
      const all = ((this._lu?.regions || {}).de || []).map((r) => r.key);
      let sel = cfg.regions?.length ? cfg.regions.filter((r) => all.includes(r)) : [...all];
      if (act === "region-all") sel = [...all];
      else {
        const r = t.closest("[data-region]").dataset.region;
        sel = sel.includes(r) ? sel.filter((x) => x !== r) : [...sel, r];
      }
      // alle gewaehlt = [] (auch neue Regionen); keine = "none"
      this._luCall({ type: "xtream_epg/lineup/config", regions: sel.length === all.length ? [] : sel.length ? sel : ["none"] });
    } else if (act === "top") {
      const ch = this._findLu(key);
      if (ch) this._luEdit("top", key, !ch.top);
    } else if (act === "fav-up" || act === "fav-down" || act === "fav-del") {
      const k = t.closest("[data-fav]").dataset.fav;
      const list = [...(cfg.favorites || [])];
      const i = list.indexOf(k);
      if (act === "fav-del") list.splice(i, 1);
      else {
        const j = act === "fav-up" ? i - 1 : i + 1;
        if (j < 0 || j >= list.length) return;
        [list[i], list[j]] = [list[j], list[i]];
      }
      this._luCall({ type: "xtream_epg/lineup/config", favorites: list });
    } else if (act === "vod-lang") {
      const l = t.closest("[data-lang]").dataset.lang;
      const list = cfg.vod_langs || [];
      this._luCall({ type: "xtream_epg/lineup/config", vod_langs: list.includes(l) ? list.filter((x) => x !== l) : [...list, l] });
    } else if (act === "audio-lang") {
      const l = t.closest("[data-lang]").dataset.lang;
      const list = cfg.audio_langs || [];
      this._luCall({ type: "xtream_epg/lineup/config", audio_langs: list.includes(l) ? list.filter((x) => x !== l) : [...list, l] });
    } else if (act === "vod-lang-all") {
      this._luCall({ type: "xtream_epg/lineup/config", vod_langs: [...new Set([...(cfg.vod_langs || []), ...Object.keys(this._lu?.preview?.vod_langs || {})])] });
    } else if (act === "vod-lang-none") {
      this._luCall({ type: "xtream_epg/lineup/config", vod_langs: [] });
    } else if (act === "logo") {
      const ch = this._findLu(key);
      const v = prompt(`Logo-Adresse für „${ch?.name}“ (https://…, leer = automatisch):`, "");
      if (v !== null) this._luEdit("logo", key, v.trim() || null);
    } else if (act === "measure" || act === "measure-group") {
      const btn = t.closest("button");
      btn.disabled = true;
      const msg = { type: "xtream_epg/lineup/measure", entry_id: this._entryId, ...(act === "measure-group" ? { groups: [label] } : {}) };
      this._hass.callWS(msg)
        .then((r) => this._toast(`Messung gestartet: ${fmt(r.queued)} Quellen`))
        .catch((e) => { btn.disabled = false; this._toast(e.message || String(e)); });
    } else if (act === "show-pw") {
      this._luShowPw = !this._luShowPw;
      this._renderLineupMain();
    } else if (act === "measure-stop") {
      this._qualityStop(t);
    } else if (act === "tmdb-save") {
      const v = (this.shadowRoot.getElementById("tmdb-key")?.value || "").trim();
      if (v) this._luCall({ type: "xtream_epg/lineup/config", tmdb_key: v });
    } else if (act === "tmdb-clear") {
      if (confirm("TMDB-Schlüssel entfernen? Titel aus 4K-, Bluray- und allgemeinen Gruppen stehen dann wieder unter „Filme“ bzw. „Serien“.")) this._luCall({ type: "xtream_epg/lineup/config", tmdb_key: "" });
    } else if (act === "password") {
      if (confirm("Neues Passwort erzeugen? Der Player muss danach neu angemeldet werden.")) this._luCall({ type: "xtream_epg/lineup/password" });
    } else if (act === "rename") {
      const ch = this._findLu(key);
      const v = prompt(`Name für „${ch?.auto_name}“ (leer = automatisch):`, ch?.name || "");
      if (v !== null) this._luEdit("rename", key, v.trim() || null);
    } else if (act === "group-rename") {
      const v = prompt(`Neuer Name für die Gruppe „${label}“ (z. B. „DE | Kino“):`, label);
      if (v !== null && v.trim() && v.trim() !== label) this._luEdit("group_name", label, v.trim());
    } else if (act === "up" || act === "down") {
      const labels = this._lineupGroups().map((g) => g.label);
      const i = labels.indexOf(label);
      const j = act === "up" ? i - 1 : i + 1;
      if (i < 0 || j < 0 || j >= labels.length) return;
      [labels[i], labels[j]] = [labels[j], labels[i]];
      const gs = this._lineupGroups();
      [gs[i], gs[j]] = [gs[j], gs[i]]; // sofort anzeigen, der Neubau folgt
      this._renderLineupLive();
      this._luEdit("group_order", "", labels);
    } else if (act === "reset") {
      if (confirm("Alle eigenen Namen, Verschiebungen, ausgeblendeten Sender und die Gruppen-Reihenfolge zurücksetzen?")) this._luEdit("reset", "", null);
    }
  }

  _lineupChange(ev) {
    const t = ev.target;
    const act = t.dataset.lu;
    const key = t.closest("[data-key]")?.dataset.key;
    const label = t.closest("[data-group]")?.dataset.group;
    if (act === "movies" || act === "series" || act === "quality_tag" || act === "no_247" || act === "no_replay" || act === "event_filter" || act === "hourly" || act === "proxy" || act === "audio_check") this._luCall({ type: "xtream_epg/lineup/config", [act]: t.checked });
    else if (act === "top_count") this._luCall({ type: "xtream_epg/lineup/config", top_count: parseInt(t.value, 10) });
    else if (act === "logo_style") this._luCall({ type: "xtream_epg/lineup/config", logo_style: t.value });
    else if (act === "fav-add") {
      if (t.value) this._luCall({ type: "xtream_epg/lineup/config", favorites: [...(this._lu?.config?.favorites || []), t.value] });
    }
    else if (act === "hide") this._luEdit("hide", key, !t.checked);
    else if (act === "hide-group") this._luEdit("hide_group", label, !t.checked);
    else if (act === "hide-vod") this._luEdit("hide_vod", t.dataset.label, !t.checked);
    else if (act === "move") {
      let v = t.value;
      if (v === "__new") {
        v = prompt("Name der neuen Gruppe (z. B. „DE | Kino“):", label) || "";
        if (!v.trim()) return this._renderLineupLive();
      }
      this._luEdit("move", key, v === "__auto" ? null : v.trim());
    }
  }

  _findLu(key) {
    for (const g of this._lineupGroups()) for (const c of g.channels) if (c.key === key) return c;
    return null;
  }

  _renderLineup() {
    this._renderLineupMain();
    this._renderLineupLive();
    this._renderLineupVod();
  }

  _renderLineupMain() {
    const el = this.shadowRoot?.getElementById("lu-main");
    if (!el || this._tab !== "lineup") return;
    const lu = this._lu;
    if (!lu) {
      el.innerHTML = `<span class="muted">Lade …</span>`;
      return;
    }
    const cfg = lu.config;
    const st = this._status?.lineup || lu.state || {};
    if (!cfg.enabled) {
      el.innerHTML = `<h2>Kuratierte Playlist</h2>
        <p>Aus deiner kompletten Anbieter-Liste entsteht eine aufgeräumte Playlist: nur deine Länder, gleiche Sender aus verschiedenen Paketen nur einmal (in der besten Qualität), saubere Namen und Logos, Gruppen nach Inhalt, Sportsender nach deinen Lieblings-Wettbewerben – dazu Filme und Serien nach Streaming-Dienst. <b>Jeder Sender bekommt automatisch sein passendes EPG.</b> Dein Player meldet sich bei Home Assistant an wie bei einem Anbieter; alles bleibt bei jedem Lauf aktuell.</p>
        <button data-lu="enable">Playlist einschalten</button>
        <div class="hint">Ohne Playlist baut IPTV Hub nur ein EPG für die komplette Liste deines Anbieters (Adresse unter Status → System).</div>`;
      return;
    }
    const user = lu.username;
    const pw = lu.password;
    const urls = Object.entries(lu.urls || {});
    const main = (lu.urls || {}).external || (lu.urls || {}).internal || "";
    const q = (p, raw = false) => `username=${encodeURIComponent(user)}&password=${raw ? p : encodeURIComponent(p)}`;
    const show = this._luShowPw;
    const hidden = "•".repeat(12);
    // Zugangsdaten nur auf Wunsch sichtbar (Bildschirmfreigabe, Screenshots) - Kopieren geht immer
    const row = (label, value, shown = value, extra = "") =>
      `<span class="lab small muted">${label}</span><code>${esc(shown)}</code><span>${extra}<button class="flat" data-copy="${esc(value)}">Kopieren</button></span>`;
    const countries = Object.entries(lu.preview?.countries || {}).sort((a, b) => b[1] - a[1]);
    const chosen = cfg.countries || [];
    for (const cc of chosen) if (!countries.some(([c]) => c === cc)) countries.unshift([cc, 0]);
    const chips = countries.slice(0, 40).map(([cc, n]) =>
      `<button class="chip ${chosen.includes(cc) ? "active" : ""}" data-lu="country" data-cc="${esc(cc)}" aria-pressed="${chosen.includes(cc)}" title="${esc(cc.toUpperCase())} · ${fmt(n)} Sender beim Anbieter">${esc(ccName(cc))}<span class="n">${fmt(n)}</span></button>`).join("");
    const full = cfg.full || [];
    const tops = lu.top_countries || [];
    const scope = chosen.map((cc) => `<div class="l-scope" data-cc="${esc(cc)}"><b>${esc(ccName(cc))}</b>
        <button class="chip ${full.includes(cc) ? "active" : ""}" data-lu="full" aria-pressed="${full.includes(cc)}">${full.includes(cc) ? "Alle Sender" : tops.includes(cc) && !(cfg.sport_only || []).includes(cc) ? "Sport + Top-Sender" : "Nur Sport"}</button></div>`).join("");
    const dropped = cfg.drop_genres || [];
    const genreChips = (lu.genres || []).map((g) => `<button class="chip ${dropped.includes(g) ? "" : "active"}" data-lu="genre" data-genre="${esc(g)}" aria-pressed="${!dropped.includes(g)}">${esc(g)}</button>`).join("");
    const favs = this._renderFavorites(lu);
    // Regionalsender (Deutschland) nach Bundesland
    const regList = (lu.regions || {}).de || [];
    const regCounts = lu.preview?.regions || {};
    const regSel = cfg.regions || [];
    const regAll = !regSel.length;
    const regChips = regList.map((r) => {
      const on = regAll || regSel.includes(r.key);
      return `<button class="chip ${on ? "active" : ""}" data-lu="region" data-region="${esc(r.key)}" aria-pressed="${on}">${esc(r.name)}<span class="n">${fmt(regCounts[r.key] || 0)}</span></button>`;
    }).join("");
    const regionBlock = regList.length && full.includes("de") && chosen.includes("de") && !(cfg.drop_genres || []).includes("Regional")
      ? `<h3 class="l-h">Regionalsender (Deutschland)</h3>
      <div class="hint" style="margin:0 0 8px">Dritte Programme und Lokal-TV nur aus diesen Regionen (Allgäu, Augsburg, Franken … gehören zu Bayern).${regCounts[""] ? ` ${fmt(regCounts[""])} Sender ohne erkennbare Region erscheinen nur, wenn alle Regionen gewählt sind.` : ""}</div>
      <div class="controls">${regChips}${regAll ? "" : `<button class="flat" data-lu="region-all">Alle</button>`}</div>` : "";
    const m = lu.measure || {};
    const qs = this._status?.quality || {};
    const eta = m.eta_min ? (m.eta_min < 60 ? `ca. ${m.eta_min} min` : `ca. ${(m.eta_min / 60).toLocaleString("de-DE", { maximumFractionDigits: 1 })} h`) : "";
    const measure = qs.running
      ? `<span class="pill run">Misst ${fmt(qs.done || 0)} / ${fmt(qs.total || 0)}</span> <span class="small muted">${esc(qs.current || "")}</span> <button class="flat" data-lu="measure-stop">Anhalten</button>`
      : m.todo ? `<button data-lu="measure">Alle Gruppen messen (${fmt(m.todo)} Quellen, ${eta})</button>` : `<span class="small c-ok">Alles gemessen ✓</span>`;
    const c = lu.counts || {};
    const pl = this._status?.system?.playlist || {};
    const fixedN = (pl.live || 0) - (pl.events || 0);
    // einklappbarer Abschnitt mit Kurzfassung im Titel; offen/zu wird gemerkt
    const sec = (id, title, sum, body, open = false) =>
      `<details class="l-sec box" data-sec="${id}" ${(this._luSec[id] ?? open) ? 'open data-init="1"' : 'data-init="0"'}><summary><b>${title}</b><span class="sum">${sum}</span></summary><div class="body">${body}</div></details>`;
    const scopeSum = (chosen.map((cc) => `${ccName(cc)} (${full.includes(cc) ? "alle" : tops.includes(cc) ? "Sport + Top" : "Sport"})`).join(", ") || "keine Länder gewählt")
      + (chosen.length ? ` · ${cfg.top_count || 100} Top-Sender` : "");
    const favNames = Object.fromEntries((lu.catalog || []).map((x) => [x.key, x.name]));
    const favSum = (cfg.favorites || []).map((k) => favNames[k] || k).join(" › ") || "keine – Sportsender nach Anbieter";
    const lookSum = [cfg.logo_style === "transparent" ? "Logos freigestellt" : "Logos als Kachel", cfg.quality_tag ? "Qualität im Namen" : "", cfg.no_247 ? "ohne 24/7" : "mit 24/7", cfg.no_replay !== false ? "ohne Replays" : "", cfg.event_filter !== false ? "nur aktuelle Events" : ""].filter(Boolean).join(" · ");
    const accessSum = pl.access?.count ? `zuletzt abgerufen ${rel(pl.access.last)}` : "noch von keinem Player abgerufen";
    el.innerHTML = `<h2>Kuratierte Playlist ${st.running ? `<span class="pill run">${esc(st.detail || "Läuft")}</span>` : st.error ? `<span class="pill bad">Fehler</span>` : `<span class="pill ok">Aktiv</span>`}</h2>
      ${st.error ? `<div class="err">${esc(st.error)} – Details im Tab Debug.</div>` : ""}
      <div class="tiles" style="margin-bottom:8px">
        <div class="tile"><div class="v">${fmt(c.live)}</div><div class="l">Sender</div></div>
        <div class="tile ${fixedN && pl.with_epg / fixedN < 0.8 ? "warn" : ""}" title="${fmt(pl.with_epg)} von ${fmt(fixedN)} festen Sendern (ohne Events)"><div class="v">${fixedN ? `${Math.round((100 * pl.with_epg) / fixedN)} %` : "–"}</div><div class="l">mit EPG</div></div>
        <div class="tile"><div class="v">${fmt(c.vod)}</div><div class="l">Filme</div></div>
        <div class="tile"><div class="v">${fmt(c.series)}</div><div class="l">Serien</div></div>
        <div class="tile" title="${esc(ago(lu.generated))}"><div class="v" style="font-size:18px">${esc(rel(lu.generated))}</div><div class="l">Stand</div></div>
      </div>
      <div class="hint" style="margin:0 0 4px">Ein Lauf („Jetzt aktualisieren“ oder automatisch) lädt die Senderliste, ordnet jedem Sender sein EPG zu und baut daraus die Playlist samt eigenem EPG. Änderungen hier gelten nach etwa einer Sekunde; neue Länder starten einen Lauf.</div>
      ${sec("access", "Zugang für deinen Player", esc(accessSum), `<div class="small muted">Im Player als „Xtream Codes“ eintragen.</div>
      <div class="l-grid" style="margin:8px 0">
        ${urls.map(([k, u]) => row(k === "external" ? "Server (extern)" : "Server (intern)", u)).join("") || `<span class="lab small muted">Server</span><span class="c-warn small">Keine Adresse in Home Assistant eingestellt</span><span></span>`}
        ${row("Benutzer", user)}
        ${row("Passwort", pw, show ? pw : hidden, `<button class="flat" data-lu="show-pw">${show ? "Verbergen" : "Zeigen"}</button> <button class="flat" data-lu="password">Neu</button> `)}
        ${main ? row("M3U", `${main}/get.php?${q(pw)}&type=m3u_plus&output=ts`, `${main}/get.php?${show ? q(pw) : q(hidden, true)}&type=m3u_plus&output=ts`) : ""}
        ${main ? row("EPG", `${main}/xmltv.php?${q(pw)}`, `${main}/xmltv.php?${show ? q(pw) : q(hidden, true)}`) : ""}
      </div>
      <div class="hint">${cfg.proxy !== false
        ? `🌐 <b>Streams laufen über Home Assistant</b> – der Anbieter sieht nur den Internetanschluss von Home Assistant, nicht ein VPN auf dem Player-Gerät. Abschaltbar unter „Aussehen“ (dann spielt der Player direkt beim Anbieter).<br>`
        : `🔒 <b>Streams direkt beim Anbieter:</b> Home Assistant leitet weiter, die Streams laufen über die Verbindung des Players (z. B. dessen VPN). Die Stream-Adresse enthält <b>deine Zugangsdaten beim Anbieter</b> – den Playlist-Zugang nur auf eigenen Geräten nutzen.<br>`}
        Mit VPN auf dem Player die <b>externe</b> Adresse eintragen – das Heimnetz ist mit aktivem VPN meist nicht erreichbar. Listen, Film- und Serien-Infos holt Home Assistant immer selbst beim Anbieter.<br>
        🧩 <b>IPTV Deck:</b> Der Connector muss <b>Home Assistant und den Server deines Anbieters</b> erreichen dürfen.</div>`, !pl.access?.count)}
      ${sec("scope", "Länder & Umfang", esc(scopeSum), `
      <div class="hint" style="margin:0 0 8px">Zahl = Sender des Landes beim Anbieter. EPG wird nur für die gewählten Länder gesucht (schneller); Änderungen starten einen neuen Lauf.</div>
      <div class="controls">${chips || `<span class="muted small">Länder erscheinen nach dem ersten Lauf.</span>`}</div>
      ${scope ? `<h3 class="l-h">Umfang je Land</h3>
      <div class="hint" style="margin:0 0 8px"><b>Sport + Top-Sender</b> = eine Gruppe mit den wichtigsten 10–20 Sendern des Landes (wie ARD, ZDF, RTL) und eine mit allen Sportsendern, dazu die Sport-Events nach Anbieter. <b>Nur Sport</b> = nur Sportsender und Sport-Events. Antippen wechselt: Alle Sender → Sport + Top-Sender → Nur Sport.</div>
      <div class="l-scopes">${scope}</div>` : ""}
      ${full.some((cc) => chosen.includes(cc)) ? `<h3 class="l-h">Gruppen</h3>
      <div class="hint" style="margin:0 0 8px">Gilt für Länder mit „Alle Sender“. Abgewählte Gruppen fallen samt Sendern weg (einzelne Sender, die du in eine andere Gruppe verschoben hast, bleiben).</div>
      <div class="controls">${genreChips}</div>
      <h3 class="l-h">Top-Sender</h3>
      <div class="hint" style="margin:0 0 8px">Die wichtigsten Sender nach einer festen Rangliste (in Deutschland rund 100: erst das frei empfangbare Angebot, dann Sky, Warner, Discovery …). Alle übrigen landen in ihrer Inhalts-Gruppe, meist <i>Unterhaltung</i>. Einzelne Sender nimmst du mit ☆/★ in der Senderliste auf oder heraus.</div>
      <div class="controls"><label class="l-check">Anzahl <select data-lu="top_count" aria-label="Anzahl Top-Sender">${[20, 35, 50, 75, 100, 150].map((n) => `<option value="${n}" ${n === (cfg.top_count || 100) ? "selected" : ""}>${n}</option>`).join("")}</select></label>
        ${(cfg.top_add || []).length || (cfg.top_del || []).length ? `<span class="small muted">${fmt((cfg.top_add || []).length)} eigene, ${fmt((cfg.top_del || []).length)} herausgenommen</span>` : ""}</div>
      ${regionBlock}` : ""}`, !chosen.length)}
      ${sec("sport", "Lieblings-Sport", esc(favSum), favs)}
      ${sec("look", "Darstellung", esc(lookSum), `
      <h3 class="l-h" style="margin-top:0">Logos</h3>
      <div class="hint" style="margin:0 0 8px">Jeder Sender bekommt ein quadratisches Logo – aus <b>tv-logos</b> (einheitlich, modern), sonst aus der <b>iptv-org</b>-Datenbank, sonst das Logo des Anbieters; ohne jedes Logo ein Kürzel. Home Assistant rendert sie einmal und liefert sie selbst aus. Eigene Logos: „Logo“ am Sender.</div>
      <div class="controls">
        <label class="l-check"><input type="radio" name="lu-logo" data-lu="logo_style" value="tile" ${cfg.logo_style !== "transparent" ? "checked" : ""}/> Kachel (hell/dunkel je nach Logo)</label>
        <label class="l-check"><input type="radio" name="lu-logo" data-lu="logo_style" value="transparent" ${cfg.logo_style === "transparent" ? "checked" : ""}/> Freigestellt (ohne Hintergrund)</label>
      </div>
      <h3 class="l-h">Namen & Auswahl</h3>
      <div class="controls">
        <label class="l-check"><input type="checkbox" data-lu="quality_tag" ${cfg.quality_tag ? "checked" : ""}/> Gemessene Qualität im Namen (SD, HD, FHD, 4K)</label>
        <label class="l-check"><input type="checkbox" data-lu="no_247" ${cfg.no_247 ? "checked" : ""}/> 24/7-Kanäle weglassen</label>
        <label class="l-check"><input type="checkbox" data-lu="no_replay" ${cfg.no_replay !== false ? "checked" : ""}/> Replays weglassen (Bundesliga Replay, LaLiga Replay …)</label>
        <label class="l-check"><input type="checkbox" data-lu="event_filter" ${cfg.event_filter !== false ? "checked" : ""}/> Nur aktuelle Events (ohne beendete, leere Slots und Events mehr als 7 Tage voraus)</label>
        <label class="l-check"><input type="checkbox" data-lu="hourly" ${cfg.hourly !== false ? "checked" : ""}/> Stündlich neue Events vom Anbieter holen (nur Senderliste, kein EPG-Lauf)</label>
        <label class="l-check"><input type="checkbox" data-lu="proxy" ${cfg.proxy !== false ? "checked" : ""}/> Streams über Home Assistant leiten (nötig, wenn nur Home Assistant den Anbieter erreicht, z. B. per VPN; aus: Player spielt direkt beim Anbieter)</label>
      </div>`)}
      ${sec("measure", "Bildqualität", `${fmt(m.done || 0)} von ${fmt(m.total || 0)} gemessen${qs.running ? " · misst gerade" : ""}`, `
      <div class="hint" style="margin:0 0 8px">Nur gemessene Qualität kommt in den Namen – die Angabe des Anbieters stimmt oft nicht. Gemessen wird die beste Quelle jedes festen Senders; eine Ersatzquelle nur, wenn sie mehr verspricht oder die beste nicht läuft. Events und ausgeblendete Gruppen bleiben außen vor – mit 📏 an einer Gruppe misst du nur diese. Die Messung belegt deine Verbindung zum Anbieter; bereits Gemessenes wird nicht wiederholt.</div>
      <div class="controls">
        <span class="small">Gemessen: <b>${fmt(m.done || 0)}</b> von ${fmt(m.total || 0)} Sendern${m.failed ? `, ${fmt(m.failed)} nicht erreichbar` : ""}</span>
        ${measure}
      </div>`, !!qs.running)}
      <div class="controls l-foot">
        <span style="flex:1"></span>
        <button class="flat" data-lu="reset">Anpassungen zurücksetzen</button>
        <button class="flat" data-lu="disable">Playlist ausschalten</button>
      </div>`;
  }

  _tmdbInfo() {
    const t = this._lu?.tmdb || {};
    const parts = [];
    if (t.cached != null) parts.push(`${fmt(t.cached)} Titel geprüft, ${fmt(t.cached_found || 0)} einem Dienst zugeordnet`);
    if (t.todo) parts.push(`${fmt(t.todo)} noch offen`);
    if (t.time) parts.push(`zuletzt ${rel(t.time)}: ${fmt(t.asked)} abgefragt`);
    const err = t.error ? ` – <span class="err">${esc(t.error)}</span>` : "";
    return parts.length || err ? `<span class="small muted">${esc(parts.join(" · "))}${err}</span>` : "";
  }

  _renderFavorites(lu) {
    const favs = lu.config.favorites || [];
    const cat = lu.catalog || [];
    const names = Object.fromEntries(cat.map((c) => [c.key, c.name]));
    const rights = lu.preview?.rights || {};
    const ccs = Object.keys(rights);
    const rows = favs.map((k, i) => {
      const hits = ccs.flatMap((cc) => (rights[cc][k] || []).map(([fam, n, src]) => ({ cc, fam, n, src })));
      const txt = hits.length
        ? hits.slice(0, 5).map((h) => `${ccs.length > 1 ? `${h.cc.toUpperCase()}: ` : ""}${h.fam}${h.src === "epg" ? ` (${fmt(h.n)}×)` : " (laut Rechte-Liste)"}`).join(" · ")
        : ccs.length ? "im EPG nichts gefunden" : "wird nach dem nächsten EPG-Lauf geprüft";
      return `<div class="l-fav" data-fav="${esc(k)}"><b>${i + 1}. ${esc(names[k] || k)}</b>
        <span class="small ${hits.length ? "" : "muted"}">${esc(txt)}</span>
        <span class="l-fav-btn"><button class="icon-btn" data-lu="fav-up" title="Wichtiger" ${i === 0 ? "disabled" : ""}>▲</button><button class="icon-btn" data-lu="fav-down" title="Weniger wichtig" ${i === favs.length - 1 ? "disabled" : ""}>▼</button><button class="icon-btn" data-lu="fav-del" title="Entfernen">✕</button></span></div>`;
    }).join("");
    const bySport = {};
    for (const c of cat) if (!favs.includes(c.key)) (bySport[c.sport || "Sonstiges"] ||= []).push(c);
    const opts = Object.entries(bySport).map(([sp, list]) => `<optgroup label="${esc(sp)}">${list.map((c) => `<option value="${esc(c.key)}">${esc(c.name)}</option>`).join("")}</optgroup>`).join("");
    return `<div class="hint" style="margin:0 0 8px">Deine Wettbewerbe in der Reihenfolge, wie wichtig sie dir sind. Nach jedem EPG-Lauf schaut das Tool in die Programme aller Sportsender, <b>wer welchen Wettbewerb gerade zeigt</b> (Zahl = Übertragungen in den nächsten Tagen), und sortiert danach: z. B. LaLiga → DAZN 1, DAZN 2 … zuerst, Bundesliga → Sky danach. Auch die Event-Gruppen der Anbieter rücken entsprechend nach vorne. Findet das EPG nichts (Sommerpause), gilt eine kleine Rechte-Liste.</div>
      <div class="l-favs">${rows || `<span class="small muted">Noch keine Favoriten – die Sportsender bleiben nach Anbieter sortiert.</span>`}</div>
      <div class="controls" style="margin-top:6px"><select data-lu="fav-add" aria-label="Wettbewerb hinzufügen"><option value="">+ Wettbewerb hinzufügen …</option>${opts}</select></div>`;
  }

  _renderLineupLive() {
    const el = this.shadowRoot?.getElementById("lu-live");
    if (!el || this._tab !== "lineup") return;
    const groups = this._lineupGroups();
    el.hidden = !this._lu?.config?.enabled;
    if (el.hidden) return;
    const search = this._luSearch;
    const labels = groups.map((g) => g.label);
    const qRunning = !!this._status?.quality?.running;
    let shown = 0;
    const html = groups.map((g, gi) => {
      const rows = g.channels.filter((c) => !search || `${c.name} ${c.auto_name} ${(c.src_names || []).join(" ")}`.toLowerCase().includes(search));
      if (!rows.length) return "";
      const visible = g.channels.filter((c) => !c.hidden).length;
      const fixed = g.hidden ? [] : g.channels.filter((c) => !c.hidden && !c.ev);
      const measurable = fixed.length;
      const measured = fixed.filter((c) => c.measured).length;
      const open = this._luOpen.has(g.label) || (search && shown < L_ROWS);
      let body = "";
      if (open) {
        for (const c of rows) {
          if (shown++ >= L_ROWS) break;
          const opts = labels.map((l) => `<option value="${esc(l)}" ${l === g.label ? "selected" : ""}>${esc(l)}</option>`).join("");
          body += `<div class="l-row ${c.hidden ? "off" : ""}" data-key="${esc(c.key)}">
            <div class="l-name">${c.logo ? `<img class="l-logo" src="/xtream_epg_logo/${esc(c.logo)}" alt="" loading="lazy" />` : `<span class="l-logo"></span>`}<div><b>${esc(c.name)}</b>${c.name !== c.auto_name ? `<div class="sub">automatisch: ${esc(c.auto_name)}</div>` : ""}
              <div class="sub" title="${esc((c.src_names || []).join("\n"))}">${c.n === 1 ? "1 Quelle" : `${c.n} Quellen`}: ${esc((c.src_names || [])[0] || "")}</div></div></div>
            <span class="opt">${c.q ? `<span class="tag" title="${c.measured ? "gemessen" : "laut Name"}">${esc(c.q)}${c.measured ? " ✓" : ""}</span>` : ""}</span>
            <span class="opt small ${c.has_epg ? "c-ok" : "c-mut"}">${c.has_epg ? "EPG ✓" : "kein EPG"}</span>
            <select data-lu="move" aria-label="Gruppe für ${esc(c.name)}">${c.moved ? `<option value="__auto">↺ automatisch</option>` : ""}${opts}<option value="__new">Neue Gruppe …</option></select>
            <span class="l-actions">${c.ev ? "" : `<button class="flat l-star ${c.top ? "on" : ""}" data-lu="top" title="${c.top ? "Aus den Top-Sendern nehmen" : "Zu den Top-Sendern"}" aria-pressed="${!!c.top}">${c.top ? "★" : "☆"}</button>`}<button class="flat" data-lu="rename">Umbenennen</button><button class="flat" data-lu="logo">Logo</button>
              <label title="In der Playlist zeigen"><input type="checkbox" data-lu="hide" ${c.hidden ? "" : "checked"}/></label></span>
          </div>`;
        }
      }
      return `<div class="cat ${open ? "open" : ""} ${g.hidden ? "off" : ""}" data-group="${esc(g.label)}">
        <div class="cat-h" tabindex="0" role="button" aria-expanded="${open}"><span class="arrow" aria-hidden="true">▶</span>
          <input type="checkbox" data-lu="hide-group" ${g.hidden ? "" : "checked"} title="Gruppe in der Playlist zeigen" aria-label="${esc(g.label)} zeigen" />
          <span class="name">${esc(g.label)}</span>
          <span class="counts"><span>${search ? `${rows.length} von ` : ""}${fmt(visible)}${visible !== g.channels.length ? ` / ${fmt(g.channels.length)}` : ""}</span></span>
          <button class="icon-btn" data-lu="up" title="Nach oben" ${gi === 0 ? "disabled" : ""}>▲</button>
          <button class="icon-btn" data-lu="down" title="Nach unten" ${gi === groups.length - 1 ? "disabled" : ""}>▼</button>
          ${measurable ? `<button class="icon-btn" data-lu="measure-group" title="Bildqualität dieser Gruppe messen (${fmt(measured)} von ${fmt(measurable)} gemessen)" ${qRunning || measured >= measurable ? "disabled" : ""}>📏</button>` : `<span class="icon-btn" aria-hidden="true"></span>`}
          <button class="icon-btn" data-lu="group-rename" title="Gruppe umbenennen">✎</button>
        </div>${open ? `<div class="rows">${body}</div>` : ""}</div>`;
    }).join("");
    el.innerHTML = `<h2>Sender</h2>
      <div class="controls"><input id="lu-search" type="search" placeholder="Sender suchen …" value="${esc(this._luSearch)}" aria-label="Sender suchen" /></div>
      <div class="hint" style="margin:0 0 8px">Gleiche Sender aus mehreren Paketen sind zusammengefasst; abgespielt wird die beste Quelle (gemessen, sonst laut Name), die übrigen dienen als Ersatz. ✓ = Qualität gemessen. Änderungen gelten nach etwa einer Sekunde.</div>
      ${html || `<div class="empty">${groups.length ? "Kein Sender gefunden." : "Noch keine Sender – die Liste entsteht nach dem nächsten Lauf."}</div>`}`;
    const input = el.querySelector("#lu-search");
    if (search && this.shadowRoot.activeElement !== input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }

  _renderLineupVod() {
    const el = this.shadowRoot?.getElementById("lu-vod");
    if (!el || this._tab !== "lineup") return;
    const p = this._lu?.preview || {};
    const cfg = this._lu?.config || {};
    el.hidden = !cfg.enabled;
    if (el.hidden) return;
    const toggles = `<div class="controls">
        <label class="l-check"><input type="checkbox" data-lu="movies" ${cfg.movies ? "checked" : ""}/> Filme</label>
        <label class="l-check"><input type="checkbox" data-lu="series" ${cfg.series ? "checked" : ""}/> Serien</label></div>`;
    if (!(cfg.movies || cfg.series)) {
      el.innerHTML = `<h2>Filme &amp; Serien</h2>${toggles}<div class="hint" style="margin:0">Aus – nur Live-Sender in der Playlist.</div>`;
      return;
    }
    const list = (title, items) => items?.length ? `<h3 style="margin:12px 0 4px;font-size:15px;font-weight:500">${title}</h3>` +
      items.map((v) => `<label class="l-row ${v.hidden ? "off" : ""}" style="grid-template-columns:auto 1fr auto;cursor:pointer">
        <input type="checkbox" data-lu="hide-vod" data-label="${esc(v.label)}" ${v.hidden ? "" : "checked"}/>
        <span>${esc(v.label)}</span><span class="small muted">${fmt(v.count)}</span></label>`).join("") : "";
    const avail = Object.entries(p.vod_langs || {});
    const chosenL = cfg.vod_langs || [];
    for (const l of chosenL) if (!avail.some(([x]) => x === l)) avail.push([l, 0]);
    const langChips = avail.map(([l, n]) => `<button class="chip ${chosenL.includes(l) ? "active" : ""}" data-lu="vod-lang" data-lang="${esc(l)}" aria-pressed="${chosenL.includes(l)}" title="${esc(l)} · ${fmt(n)} Filme und Serien beim Anbieter${(p.vod_lang_samples?.[l] || []).length ? ` – z. B. ${esc(p.vod_lang_samples[l].join(", "))}` : ""}">${esc(langName(l))}<span class="n">${fmt(n)}</span></button>`).join("");
    el.innerHTML = `<h2>Filme &amp; Serien</h2>${toggles}
      <h3 class="l-h">Sprachen</h3>
      <div class="hint" style="margin:0 0 8px">Unabhängig von den Live-Ländern. Zahl = Filme und Serien in dieser Sprache beim Anbieter. Kategorien ohne Sprachangabe („NETFLIX SERIES“) zählen als Englisch.</div>
      <div class="controls">${langChips || `<span class="muted small">Sprachen erscheinen, sobald Filme und Serien geladen sind.</span>`}
        <button class="flat" data-lu="vod-lang-all">Alle</button><button class="flat" data-lu="vod-lang-none">Keine</button></div>
      <h3 class="l-h">Fremdsprachige Titel mit passendem Ton</h3>
      <div class="hint" style="margin:0 0 8px">Anbieter sortieren nur nach Kategorie – ein koreanischer Film kann trotzdem eine deutsche Tonspur haben. Eingeschaltet liest Home Assistant im Hintergrund bei Titeln aus nicht gewählten Sprachen aus der Datei, welche Tonspuren sie hat, und nimmt passende in eine eigene Gruppe („Weitere mit deutschem Ton“) auf. Zuerst eine Stichprobe von 40 Titeln je Sprache; nur wo etwas gefunden wird, folgt der Rest. Das belegt eine Verbindung beim Anbieter und pausiert, sobald jemand über Home Assistant schaut. Im Player musst du die Tonspur eventuell umschalten.</div>
      <div class="controls"><label class="l-check"><input type="checkbox" data-lu="audio_check" ${cfg.audio_check ? "checked" : ""}/> Nach Tonspuren suchen</label>
        ${chosenL.map((l) => `<button class="chip ${(cfg.audio_langs || []).includes(l) ? "active" : ""}" data-lu="audio-lang" data-lang="${esc(l)}" aria-pressed="${(cfg.audio_langs || []).includes(l)}">${esc(langName(l))}</button>`).join("")}</div>
      <div id="lu-audio"></div>
      <h3 class="l-h">Kategorien</h3>
      <div class="hint" style="margin:0">Nach Streaming-Dienst gebündelt, je Sprache. Titel sind bereinigt („The Batman (2022)“), doppelte Filme erscheinen nur einmal in der besten Qualität. Häkchen entfernen = Kategorie ausblenden.</div>
      ${list("Filme", p.vod) + list("Serien", p.series) || `<div class="empty">Noch nichts geladen – Filme und Serien kommen nach dem nächsten Lauf.</div>`}
      <h3 class="l-h">Filme & Serien nach Streaming-Dienst (TMDB)</h3>
      <div class="hint" style="margin:0 0 8px">4K-, Bluray- und 3D-Gruppen gibt es nicht mehr: Solche Titel stehen beim Dienst, falls der Anbieter sie dort auch führt, sonst unter „Filme“ bzw. „Serien“. Diese und alle übrigen Titel aus „Filme“/„Serien“ ordnet Home Assistant mit einem eigenen, kostenlosen <a href="https://www.themoviedb.org/settings/api" target="_blank" rel="noopener noreferrer">TMDB-Schlüssel</a> dem Dienst zu, bei dem sie im Abo laufen (Netflix, Apple TV+, Disney+ …). Ergebnisse werden gespeichert; neue Titel kommen bei jedem Neubau dazu. Der Schlüssel wird nicht angezeigt.</div>
      <div class="controls">${cfg.tmdb_set
        ? `<span class="pill ok">Schlüssel gespeichert</span>${this._tmdbInfo()}<button class="flat" data-lu="tmdb-clear">Entfernen</button>`
        : `<input id="tmdb-key" type="password" autocomplete="off" placeholder="API-Key (v3) oder Lesetoken (v4)" style="min-width:280px" aria-label="TMDB-Schlüssel" /><button data-lu="tmdb-save">Speichern</button>`}</div>`;
    this._renderAudio();
  }

  _renderAudio() {
    const el = this.shadowRoot?.getElementById("lu-audio");
    if (!el || this._tab !== "lineup") return;
    const cfg = this._lu?.config || {};
    const a = this._status?.audio || {};
    let html = "";
    if (cfg.audio_check && !(cfg.audio_langs || []).some((l) => (cfg.vod_langs || []).includes(l))) {
      html = `<div class="small muted">Wähle mindestens eine Tonsprache.</div>`;
    } else if (cfg.audio_check) {
      const STATE = { sample: "Stichprobe", search: "wird durchsucht", none: "Stichprobe ohne Fund", done: "fertig" };
      const now = a.running ? (a.current ? `Läuft: ${esc(a.current)}` : "Läuft …") : a.error ? `<span class="err">${esc(a.error)}</span>` : a.total ? "Fertig – neue Titel kommen beim nächsten Lauf dazu." : "Startet, sobald die Playlist neu gebaut ist.";
      const rows = (a.langs || []).map((r) => `<tr><td>${esc(langName(r.lang))}</td><td>${r.kind === "m" ? "Filme" : "Serien"}</td>
        <td class="num">${fmt(r.done)} / ${fmt(r.total)}</td><td class="num">${fmt(r.found)}</td><td class="num">${fmt(r.failed + r.blank)}</td><td>${STATE[r.state] || esc(r.state)}</td></tr>`).join("");
      html = `<div class="small" style="margin:6px 0"><b>${fmt(a.found || 0)}</b> gefunden, ${fmt(a.done || 0)} von ${fmt(a.total || 0)} Titeln geprüft. ${now}</div>
        ${rows ? `<details ${this._audioOpen ? "open" : ""}><summary class="small">Stand je Sprache</summary><div class="table-wrap"><table><thead><tr><th>Kategorie-Sprache</th><th>Art</th><th class="num">Geprüft</th><th class="num">Gefunden</th><th class="num" title="Datei nicht lesbar oder Tonspur ohne Sprachangabe">Unklar</th><th>Stand</th></tr></thead><tbody>${rows}</tbody></table></div></details>` : ""}`;
    }
    if (html === this._audioHtml && el.innerHTML) return;
    this._audioHtml = html;
    el.innerHTML = html;
    el.querySelector("details")?.addEventListener("toggle", (ev) => { this._audioOpen = ev.target.open; });
  }

  // ---------- Bildqualität ----------
  _onQuality(q) {
    if (!q) return;
    if (this._qRev !== null && q.last && q.rev === this._qRev + 1) {
      this._q[q.last[0]] = q.last[1];
      this._qRev = q.rev;
    } else if (this._qRev !== q.rev) this._loadQuality(); // erster Aufruf oder Meldung verpasst
    const key = JSON.stringify([q.running, q.done, q.current, q.error, this._qRev]);
    if (key !== this._qKey) {
      this._qKey = key;
      this._renderQuality();
      if (this._tab === "lineup" && this._lu) this._renderLineupMain();
    }
  }

  async _loadQuality() {
    if (this._qLoading) return;
    const id = this._entryId;
    this._qLoading = true;
    try {
      const r = await this._hass.callWS({ type: "xtream_epg/quality", entry_id: id });
      if (id === this._entryId) {
        this._q = r.results;
        this._qRev = r.rev;
      }
    } catch (e) {
      this._toast(`Messungen nicht lesbar: ${e.message || e}`);
    }
    this._qLoading = false;
    this._renderQuality();
  }

  _qState(row) {
    const q = this._q[row.sid];
    return !q ? "open" : q.err ? "err" : q.verdict;
  }

  _qualityBase() {
    return (this._rows || []).filter((r) =>
      (!this._qCat || r.cat === this._qCat) && (!this._qSearch || r.name.toLowerCase().includes(this._qSearch)));
  }
  _qualityRows() {
    return this._qualityBase().filter((r) => this._qFilter === "all" || this._qState(r) === this._qFilter);
  }
  // Ungeprüfte zuerst: so arbeitet sich wiederholtes Klicken durch große Kategorien
  _qualityTodo() {
    const rows = this._qualityRows();
    const open = rows.filter((r) => this._qState(r) === "open");
    return (open.length ? open : rows).slice(0, Q_MAX).map((r) => String(r.sid));
  }

  async _qualityStart(ids) {
    if (!ids.length) return;
    try {
      await this._hass.callWS({ type: "xtream_epg/quality/start", entry_id: this._entryId, stream_ids: ids });
    } catch (e) {
      this._toast(e.message || String(e));
    }
  }
  async _qualityStop(btn) {
    btn.disabled = true;
    try {
      await this._hass.callWS({ type: "xtream_epg/quality/stop", entry_id: this._entryId });
    } catch (e) {
      btn.disabled = false;
      this._toast(e.message || String(e));
    }
  }

  _qualityTsv() {
    const lines = [["Sender", "Laut Name", "Gemessen", "Auflösung", "Ergebnis", "Vorschlag"].join("\t")];
    for (const r of this._qualityRows()) {
      const q = this._q[r.sid] || {};
      lines.push([r.name, q.claim, q.q, q.w ? `${q.w}x${q.h}` : "", q.err || Q_VERDICT[this._qState(r)][1], q.suggest]
        .map((v) => String(v ?? "").replace(/[\t\n]/g, " ")).join("\t"));
    }
    return lines.join("\n");
  }

  _renderQualityCats() {
    const el = this.shadowRoot.getElementById("q-cat");
    if (!(this._groups || []).some((g) => g.id === this._qCat)) this._qCat = "";
    el.innerHTML = `<option value="">Alle Kategorien</option>` + (this._groups || []).filter((g) => g.id !== "__none")
      .map((g) => `<option value="${esc(g.id)}" ${g.id === this._qCat ? "selected" : ""}>${esc(g.name)} (${fmt(g.rows.length)})</option>`).join("");
  }

  _renderQuality() {
    const root = this.shadowRoot;
    const list = root?.getElementById("q-list");
    if (!list || this._tab !== "quality") return;
    const st = this._status?.quality || {};
    const counts = { all: 0 };
    for (const r of this._qualityBase()) {
      counts.all++;
      const k = this._qState(r);
      counts[k] = (counts[k] || 0) + 1;
    }
    root.getElementById("q-filters").innerHTML = Q_FILTERS.map(([k, l]) =>
      `<button class="chip ${this._qFilter === k ? "active" : ""}" data-qfilter="${k}" aria-pressed="${this._qFilter === k}">${l}<span class="n">${fmt(counts[k] || 0)}</span></button>`).join("");

    const rows = this._qualityRows();
    const todo = this._qualityTodo();
    const again = todo.length > 0 && !rows.some((r) => this._qState(r) === "open");
    const start = root.getElementById("q-start");
    start.disabled = !!st.running || !todo.length;
    const pool = again ? rows.length : rows.filter((r) => this._qState(r) === "open").length;
    start.textContent = !todo.length ? "Prüfen"
      : pool > todo.length ? `Nächste ${fmt(todo.length)} von ${fmt(pool)} ${again ? "erneut " : ""}prüfen`
      : `${fmt(todo.length)} Sender ${again ? "erneut " : ""}prüfen`;
    start.title = pool > todo.length ? `Pro Durchgang werden höchstens ${fmt(Q_MAX)} Sender geprüft – danach einfach erneut starten.` : "";
    const stop = root.getElementById("q-stop");
    if (stop.hidden) stop.disabled = false;
    stop.hidden = !st.running;
    const pct = st.total ? Math.round((100 * (st.done || 0)) / st.total) : 0;
    root.getElementById("q-state").innerHTML = st.running
      ? `<div class="status"><div class="status-line"><span class="pill run">Läuft</span><b>${fmt(st.done)} / ${fmt(st.total)}</b><span class="muted">${esc(st.current || "Verbindung prüfen …")}</span></div>
         <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span class="fill" style="width:${pct}%"></span></div></div>`
      : st.error ? `<div class="err">${esc(st.error)}</div>` : "";

    if (!rows.length) {
      list.innerHTML = `<div class="empty">${this._rows ? "Keine Sender für diese Auswahl." : "Noch keine Kanalliste – sie entsteht beim ersten EPG-Lauf."}</div>`;
      return;
    }
    list.innerHTML = `<table class="q-table"><thead><tr><th>Sender</th><th>Laut Name</th><th>Gemessen</th><th>Ergebnis</th><th>Vorschlag</th><th></th></tr></thead><tbody>${
      rows.slice(0, Q_ROWS).map((r) => {
        const q = this._q[r.sid] || {};
        const [cls, label] = Q_VERDICT[this._qState(r)];
        const real = q.q ? `<b>${esc(q.q)}</b><div class="small muted">${esc(q.w)}×${esc(q.h)}${q.fps ? ` · ${esc(fmt(q.fps))} fps` : ""} · ${esc(q.codec)}</div>` : "–";
        return `<tr><td>${esc(r.name)}</td><td>${esc(q.claim || "–")}</td><td title="${q.ts ? `Geprüft: ${esc(ago(q.ts))}` : ""}">${real}</td>
          <td><span class="pill ${cls}">${label}</span>${q.err ? `<div class="small muted">${esc(q.err)}</div>` : ""}</td>
          <td>${q.suggest && q.suggest !== r.name ? esc(q.suggest) : "–"}</td>
          <td><button class="flat" data-qcheck="${esc(r.sid)}" aria-label="${esc(r.name)} prüfen" ${st.running ? "disabled" : ""}>Prüfen</button></td></tr>`;
      }).join("")}</tbody></table>${rows.length > Q_ROWS ? `<div class="hint">${fmt(Q_ROWS)} von ${fmt(rows.length)} angezeigt – mit Suche oder Kategorie eingrenzen.</div>` : ""}`;
  }

  _toast(message) {
    // Home-Assistant-eigene Benachrichtigung unten am Bildschirm
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  _fatal(msg) {
    this.shadowRoot.getElementById("fatal").innerHTML = `<div class="card err">${esc(msg)}</div>`;
    this.shadowRoot.getElementById("status").innerHTML = "";
  }

  _renderEntrySelect() {
    const sel = this.shadowRoot.getElementById("entry");
    sel.hidden = this._entries.length < 2;
    sel.innerHTML = this._entries
      .map((e) => `<option value="${esc(e.entry_id)}" ${e.entry_id === this._entryId ? "selected" : ""}>${esc(e.title)}</option>`)
      .join("");
  }

  _renderAll() {
    this._renderStatus();
    this._renderTiles();
    this._renderSources();
    this._renderFilters();
    this._renderList();
  }

  _renderStatus() {
    const el = this.shadowRoot?.getElementById("status");
    if (!el) return;
    const s = this._status;
    const btn = this.shadowRoot.getElementById("refresh");
    if (!s) {
      el.innerHTML = `<span class="muted">Lade …</span>`;
      btn.disabled = true;
      return;
    }
    const p = s.progress || {};
    const st = s.stats || {};
    const pl = s.system?.playlist || {};
    btn.disabled = !!p.running;
    let html;
    if (p.running) {
      html = `
        <div class="status-line"><span class="pill run">Läuft</span>
          <b>${esc(STAGE[p.stage] || p.stage)}</b><span class="muted">${esc(p.detail || "")}</span>
          <span style="margin-left:auto"><b>${p.percent ?? 0} %</b></span></div>
        <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${p.percent ?? 0}"><span class="fill" style="width:${p.percent ?? 0}%"></span></div>
        <div class="stages">${STAGE_ORDER.map((k, i) => {
          const cur = STAGE_ORDER.indexOf(p.stage);
          return `<span class="${i < cur ? "done" : i === cur ? "now" : ""}">${esc(STAGE[k])}</span>`;
        }).join("")}</div>
        ${liveHtml(p)}
        <div class="small muted">Gestartet: ${ago(p.started)}</div>`;
    } else {
      const next = st.last_update && s.interval_hours ? new Date(new Date(st.last_update).getTime() + s.interval_hours * 3600e3) : null;
      const pill = s.error ? `<span class="pill bad">Fehler</span>` : st.last_update ? `<span class="pill ok">Bereit</span>` : `<span class="pill">Noch kein Lauf</span>`;
      html = `
        <div class="status-line">${pill}
          <span>Letzte Aktualisierung: <b>${ago(st.last_update)}</b></span>
          ${st.duration != null ? `<span class="muted">Dauer ${dur(st.duration)}</span>` : ""}
          ${next ? `<span class="muted">· nächste ca. ${next.toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })}</span>` : ""}
        </div>
        ${pl.enabled ? `<div class="small">Playlist: <b>${fmt(pl.live)}</b> Sender${pl.live - pl.events ? `, ${Math.round((100 * pl.with_epg) / (pl.live - pl.events))} % mit EPG` : ""} · ${fmt(pl.vod)} Filme · ${fmt(pl.series)} Serien · Stand ${esc(rel(pl.generated))}${s.lineup?.error ? ` · <span class="c-bad">${esc(s.lineup.error)}</span>` : ""}</div>` : ""}
        ${s.error ? `<div class="err">${esc(s.error)}</div>` : ""}`;
    }
    const urls = s.urls || {};
    const urlRows = pl.enabled ? [] : [ // mit Playlist bekommt der Player das EPG ueber die Playlist (Status -> System)
      ["Intern", urls.internal_xml],
      ["Extern", urls.external_xml],
    ].filter(([, u]) => u);
    if (urlRows.length) {
      html += `<div class="small muted" style="margin-top:4px">EPG-URL für den IPTV-Player (geheim halten; <code>.xml.gz</code> ebenfalls verfügbar):</div>`;
      html += urlRows
        .map(([l, u]) => `<div class="url"><span class="small muted" style="width:44px">${l}</span><code>${esc(u)}</code><button class="flat" data-copy="${esc(u)}">Kopieren</button></div>`)
        .join("");
    }
    el.innerHTML = html;
    if (p.running) liveTimes(el, p, this._statusAt || Date.now());
  }

  _renderTiles() {
    const el = this.shadowRoot?.getElementById("tiles");
    if (!el) return;
    const st = this._status?.stats || {};
    const c = this._rows ? this._counts() : null;
    const srcs = (st.sources || []).filter((x) => x.status);
    const srcOk = srcs.filter((s) => s.status === "ok" || s.status === "unchanged").length;
    const srcBad = srcs.length - srcOk;
    const excl = (this._status?.excluded_categories || []).length;
    const main = [
      [st.coverage >= 80 ? "ok" : st.coverage >= 50 ? "warn" : "bad", st.coverage != null ? `${st.coverage} %` : "–", "Abdeckung (ohne Events)"],
      ["ok", c ? fmt(c.ok) : fmt(st.with_epg), c ? "Kanäle mit EPG" : "EPG-Kanäle mit Programmen"],
      ["bad", c ? fmt(c.none) : fmt(st.unmatched_count), "Kein Treffer"],
      [c && c.conflict ? "warn" : "", c ? fmt(c.conflict) : "–", "Konflikte (Gleichstand)"],
      ["", fmt(st.programmes), "Sendungen im EPG"],
      [srcBad ? "warn" : "", srcs.length ? `${srcOk} / ${srcs.length}` : "–", srcBad ? `Quellen OK (${srcBad} mit Problem)` : "Quellen OK"],
    ];
    const more = [
      ["", fmt(st.provider_channels ?? c?.all), "Kanäle (Playlist)"],
      ["", st.categories != null ? `${fmt(st.categories - excl)} / ${fmt(st.categories)}` : "–", "Kategorien im EPG"],
      ["", c ? fmt(c.excluded) : fmt(st.excluded_channels), "Kanäle ausgeschlossen"],
      ["", fmt(st.relevant_channels ?? st.unique_channels), "EPG-Kanäle (relevant)"],
      ["warn", c ? fmt(c.noprog) : "–", "Treffer ohne Programme"],
      ["", c ? fmt(c.multi) : "–", "Mehrfachtreffer"],
      ["", c ? fmt(c.empty) : "–", "Leere Treffer verworfen"],
      ...(c && c.foreign ? [["warn", fmt(c.foreign), "Nur EPG aus anderem Land (nicht verwendet)"]] : []),
      ...(st.timeshifted ? [["", fmt(st.timeshifted), "Zeitversetzte Sender (+1 h …)"]] : []),
      ...(st.events_generated != null ? [["", c ? fmt(c.gen) : fmt(st.events_generated), "Events mit EPG aus Kanalname"]] : []),
      ["", c ? fmt(c.event) : fmt(st.event_channels), "Events / 24-7 ohne EPG"],
      ["", fmt(st.header_channels ?? this._headers), "Trennzeilen ignoriert"],
      ...(st.sports_enriched != null ? [["", fmt(st.sports_enriched), "Sport-Paarungen ergänzt"]] : []),
    ];
    const tile = ([cls, v, l]) => `<div class="tile ${cls}"><div class="v">${v}</div><div class="l">${l}</div></div>`;
    el.innerHTML = main.map(tile).join("");
    this.shadowRoot.getElementById("tiles2").innerHTML = more.map(tile).join("");
    const badge = this.shadowRoot.querySelector("#tab-sources .badge");
    badge.hidden = !srcBad;
    badge.textContent = srcBad;
    this._renderHints(c, srcBad);
    this._renderSystem();
  }

  _renderSystem() {
    const el = this.shadowRoot?.getElementById("system");
    if (!el) return;
    const s = this._status || {};
    const sys = s.system || {};
    const pl = sys.playlist || {};
    const acc = sys.account || {};
    const sto = sys.storage || {};
    const tile = (v, l, title = "", cls = "") => `<div class="tile ${cls}" ${title ? `title="${esc(title)}"` : ""}><div class="v">${v}</div><div class="l">${l}</div></div>`;
    const card = this.shadowRoot.getElementById("pl-card");
    if (pl.enabled) {
      const pm = pl.measure || {};
      const fixed = pl.live - pl.events;
      const cc = Object.entries(pl.countries || {}).map(([k, n]) => `${esc(k)} ${fmt(n)}`).join(" · ");
      card.innerHTML = `<h2>Playlist ${s.lineup?.running ? `<span class="pill run">${esc(s.lineup.detail || "Läuft")}</span>` : s.lineup?.error ? `<span class="pill bad">Fehler</span>` : `<span class="pill ok">Aktiv</span>`}</h2>
        <div class="tiles">${[
          tile(fmt(pl.live), `Sender${pl.events ? ` (${fmt(pl.events)} Events)` : ""}`, `aus ${fmt(s.stats?.provider_channels)} Sendern beim Anbieter`),
          tile(fixed ? `${Math.round((100 * pl.with_epg) / fixed)} %` : "–", "Feste Sender mit EPG", `${fmt(pl.with_epg)} von ${fmt(fixed)} festen Sendern (ohne Events)`, fixed && pl.with_epg / fixed < 0.8 ? "warn" : ""),
          tile(fmt(pl.groups), "Gruppen"),
          tile(fmt(pl.vod), "Filme"), tile(fmt(pl.series), "Serien"),
          tile(`${fmt(pm.done)}<span class="small muted"> / ${fmt(pm.total)}</span>`, "Qualität gemessen"),
          tile(`<span style="font-size:18px">${esc(rel(pl.generated))}</span>`, "Stand", `${ago(pl.generated)}${pl.build_s != null ? ` · gebaut in ${pl.build_s} s` : ""}`),
          tile(`<span style="font-size:18px">${esc(rel(pl.access?.last))}</span>`, `Letzter Abruf durch Player (${fmt(pl.access?.count)} insgesamt)`, ago(pl.access?.last)),
        ].join("")}</div>
        ${cc ? `<div class="rowline" style="margin-top:8px">Sender je Land: ${cc}</div>` : ""}
        <div class="controls" style="margin-top:8px"><button class="flat" data-goto="lineup">Playlist bearbeiten</button></div>`;
    } else {
      card.innerHTML = `<h2>Playlist <span class="pill">Aus</span></h2>
        <div class="hint" style="margin:0 0 8px">Mit eingeschalteter Playlist bekommt dein Player eine aufgeräumte Senderliste mit Logos, Filmen, Serien und passendem EPG direkt von Home Assistant.</div>
        <button data-goto="lineup">Zur Playlist</button>`;
    }
    const tiles = [tile(fmt(s.stats?.provider_channels), "Sender beim Anbieter")];
    if (acc.exp_date) {
      const exp = new Date(Number(acc.exp_date) * 1000);
      const days = Math.floor((exp - Date.now()) / 86400000);
      tiles.push(tile(`${fmt(days)} Tage`, `Konto gültig bis ${exp.toLocaleDateString("de-DE")}`, "", days < 14 ? "warn" : ""));
    }
    if (acc.max_connections != null) tiles.push(tile(`${fmt(acc.active_cons)} / ${fmt(acc.max_connections)}`, "Verbindungen belegt", `Stand ${ago(acc.checked)}`));
    if (sto.total != null) tiles.push(tile(size(sto.total), "Speicher auf Home Assistant"));
    const parts = [["epg", "EPG (XML)"], ["epg_gz", "EPG (gz)"], ["cache", "Cache der Quellen"], ["vod", "Filme & Serien"], ["playlist", "Playlist"], ["playlist_epg", "Playlist-EPG"], ["playlist_epg_gz", "Playlist-EPG (gz)"], ["logos", "Logos"], ["report", "Bericht"], ["debug", "Debug"]]
      .filter(([k]) => sto[k]).map(([k, l]) => `${l} ${size(sto[k])}`).join(" · ");
    const clients = Object.entries(pl.access?.clients || {}).sort((a, b) => b[1].localeCompare(a[1]))
      .map(([ip, ts]) => `${esc(ip)} (${esc(rel(ts))})`).join(" · ");
    const urls = s.urls || {};
    const epgUrls = [["Intern", urls.internal_xml], ["Extern", urls.external_xml]].filter(([, u]) => u);
    el.innerHTML = `<h2>System</h2><div class="tiles">${tiles.join("")}</div>
      ${parts ? `<div class="rowline">Speicher: ${parts}</div>` : ""}
      ${pl.enabled && epgUrls.length ? `<details class="more" style="margin-top:8px"><summary>EPG-Adresse für andere Player (komplette Anbieter-Liste, ohne Playlist)</summary>
        ${epgUrls.map(([l, u]) => `<div class="url"><span class="small muted" style="width:44px">${l}</span><code>${esc(u)}</code><button class="flat" data-copy="${esc(u)}">Kopieren</button></div>`).join("")}
        <div class="small muted">Geheim halten; <code>.xml.gz</code> ebenfalls verfügbar. Für die Playlist brauchst du sie nicht – der Player bekommt sein EPG über den Playlist-Zugang.</div></details>` : ""}
      ${clients ? `<div class="rowline">Letzte Player-Adressen: ${clients} – unbekannte Adresse? Dann im Tab Playlist ein neues Passwort erzeugen.</div>` : ""}`;
  }

  _renderHints(c, srcBad) {
    const el = this.shadowRoot?.getElementById("hints");
    if (!el) return;
    const s = this._status;
    if (!s) return;
    const st = s.stats || {};
    const items = [];
    const go = (tab, label, filter) =>
      `<button class="flat" data-goto="${tab}"${filter ? ` data-filter="${filter}"` : ""}>${label}</button>`;
    const pl = s.system?.playlist || {};
    if (s.lineup?.error) items.push(["bad", "📋", `Playlist: ${esc(s.lineup.error)}`, go("debug", "Debug ansehen")]);
    if (!pl.enabled && st.last_update) items.push(["warn", "📋", "Die kuratierte Playlist ist aus – dein Player bekommt nur das EPG, keine aufgeräumte Senderliste.", go("lineup", "Playlist einschalten")]);
    const fixed = (pl.live || 0) - (pl.events || 0);
    if (pl.enabled && fixed && fixed - pl.with_epg > 0) items.push([pl.with_epg / fixed < 0.8 ? "warn" : "", "🕳️", `${fmt(fixed - pl.with_epg)} feste Sender der Playlist ohne EPG – die Liste mit ihren Quellen steht im Debug-Report.`, go("debug", "Debug ansehen")]);
    if (s.error) items.push(["bad", "⚠️", `Der letzte Lauf ist fehlgeschlagen: ${esc(s.error)}. Das zuletzt erstellte EPG wird weiter ausgeliefert.`, go("debug", "Debug ansehen")]);
    if (!st.last_update && !s.progress?.running) items.push(["warn", "⏳", "Noch kein EPG erstellt.", ""]);
    if (srcBad) items.push(["warn", "📡", `${srcBad === 1 ? "1 Quelle konnte" : `${srcBad} Quellen konnten`} nicht geladen werden – es wird, falls vorhanden, die letzte gespeicherte Version genutzt.`, go("sources", "Quellen prüfen")]);
    const have = new Set((s.source_config || []).map((x) => String(x.display || "").toLowerCase().replace(/\.gz$/, "")));
    const gap = (st.missing_sources || []).find((g) => (g.urls || []).some((u) => !u.configured && !have.has(String(u.url).toLowerCase().replace(/\.gz$/, ""))));
    if (gap) items.push(["warn", "🧭", `Für <b>${esc(gap.label)}</b> fehlt bei ${fmt(gap.missing)} Kanälen das EPG – es gibt eine passende freie Quelle.`, go("sources", "Vorschlag ansehen")]);
    if (st.corrections?.channels && Date.now() - Date.parse(st.corrections.time) < 14 * 864e5) {
      const k = st.corrections.kinds || {};
      const part = [["getrennt", "getrennt"], ["anderer Kanal", "neu zugeordnet"], ["ohne EPG", "ohne sicheren Treffer"]]
        .filter(([x]) => k[x]).map(([x, l]) => `${fmt(k[x])} ${l}`).join(", ");
      items.push(["", "🧬", `Genauere Zuordnung (${esc(rel(st.corrections.time))}): ${fmt(st.corrections.channels)} Kanäle korrigiert (${part}). Die Liste steht im Debug-Report.`, go("debug", "Debug ansehen")]);
    }
    if (c && c.conflict) items.push(["warn", "⚖️", `${c.conflict === 1 ? "1 Kanal" : `${fmt(c.conflict)} Kanäle`} mit Gleichstand zwischen Quellen – automatisch entschieden, kurz prüfen lohnt sich.`, go("channels", "Konflikte anzeigen", "conflict")]);
    if (c && c.noprog) items.push(["warn", "🕳️", `${c.noprog === 1 ? "1 Kanal" : `${fmt(c.noprog)} Kanäle`} gefunden, aber ohne Sendungen im Zeitfenster.`, go("channels", "Anzeigen", "noprog")]);
    if (!items.length && st.last_update) items.push(["ok", "✅", "Alles in Ordnung – keine offenen Hinweise.", ""]);
    el.innerHTML = items.map(([cls, ico, txt, btn]) =>
      `<div class="hint-item ${cls}"><span class="ico" aria-hidden="true">${ico}</span><span class="txt">${txt}</span>${btn}</div>`).join("");
  }

  _renderSources(force = false) {
    const el = this.shadowRoot?.getElementById("sources");
    if (!el) return;
    const s = this._status || {};
    const sig = JSON.stringify([s.source_config, s.stats?.sources, s.stats?.by_method, s.stats?.confidence,
      s.stats?.missing_sources, this._sourcesDirty]);
    if (!force && sig === this._srcSig) return; // Fortschritts-Updates nicht neu zeichnen (Eingabefeld bleibt)
    this._srcSig = sig;
    const old = this.shadowRoot.getElementById("src-url");
    const typed = old ? old.value : "";
    const hadFocus = old && this.shadowRoot.activeElement === old;
    const st = s.stats || {};
    const cfg = s.source_config || [];
    const runStats = new Map((st.sources || []).map((x) => [x.id ?? x.source, x]));
    const bm = st.by_method || {};
    const cf = st.confidence || {};
    const rows = cfg
      .map((c, i) => {
        const r = c.enabled ? runStats.get(c.id) ?? runStats.get(c.display) : null;
        const cls = !r ? "" : r.status === "ok" || r.status === "unchanged" ? "ok" : r.status === "cached" ? "warn" : "bad";
        const age = r && r.status === "cached" && r.cache_age_h != null
          ? ` · Stand vor ${r.cache_age_h < 48 ? `${Math.round(r.cache_age_h)} h` : `${Math.round(r.cache_age_h / 24)} Tagen`}` : "";
        const label = !c.enabled ? "Aus" : r ? (SRC_STATUS[r.status] || r.status) + age : "Noch nicht geladen";
        return `<tr class="src-row ${c.enabled ? "" : "off"}" data-id="${esc(c.id)}">
          <td class="num muted">${i + 1}</td>
          <td><input type="checkbox" data-act="toggle" ${c.enabled ? "checked" : ""} title="Quelle verwenden" aria-label="${esc(c.name)} verwenden" /></td>
          <td><b>${esc(c.name)}</b>${c.auto ? ` <span class="pill" title="Automatisch hinzugefügt: bleibt, wenn sie mindestens 5 Sendern als einzige Quelle EPG liefert">${c.trial ? "automatisch · im Test" : "automatisch"}</span>` : ""}<div class="small muted">${esc(c.display)}</div>
            ${r && r.error ? `<div class="small ${r.status === "failed" ? "err" : "c-warn"}">${esc(r.error)}</div>` : ""}</td>
          <td><span class="pill ${cls}">${esc(label)}</span></td>
          <td class="num opt">${r ? fmt(r.channels) : "–"}</td>
          <td class="num opt">${r ? fmt(r.matched) : "–"}</td>
          <td class="num opt" title="Kanal gefunden, aber kein Programm (oder nur Platzhalter/kopiertes Programm)">${r ? fmt((r.empty_hits ?? 0) + (r.placeholder_hits ?? 0) + (r.copy_hits ?? 0)) : "–"}</td>
          <td class="num opt">${r ? fmt(r.programmes_used) : "–"}</td>
          <td class="src-actions">
            <button class="icon-btn" data-act="up" ${i === 0 ? "disabled" : ""} title="Nach oben (höhere Priorität)" aria-label="${esc(c.name)} nach oben">▲</button>
            <button class="icon-btn" data-act="down" ${i === cfg.length - 1 ? "disabled" : ""} title="Nach unten" aria-label="${esc(c.name)} nach unten">▼</button>
            ${c.kind === "provider" ? "" : `<button class="icon-btn del" data-act="del" title="Entfernen" aria-label="${esc(c.name)} entfernen">✕</button>`}
          </td>
        </tr>`;
      })
      .join("");
    const methods = Object.entries(METHOD)
      .map(([k, l]) => `<span class="chip">${l}<span class="n">${fmt(bm[k] || 0)}</span></span>`)
      .join("");
    const confs = Object.entries(CONF)
      .map(([k, [, l]]) => `<span class="chip">${l}<span class="n">${fmt(cf[k] || 0)}</span></span>`)
      .join("");
    el.innerHTML = `
      <h2>Quellen <span class="small muted">(oben = höchste Priorität, untere füllen Lücken)</span></h2>
      <div class="table-wrap"><table class="src-table">
        <thead><tr><th class="num">#</th><th></th><th>Quelle</th><th>Status</th><th class="num opt">Kanäle</th>
          <th class="num opt">Zugeordnet</th><th class="num opt">Leer</th><th class="num opt">Programme</th><th></th></tr></thead>
        <tbody>${rows || `<tr><td colspan="9" class="muted">Keine Quellen</td></tr>`}</tbody>
      </table></div>
      <div class="add">
        <input id="src-url" placeholder="https://…/epg.xml.gz  oder  /config/xtream_epg/local/datei.xml" />
        <button id="src-add">Quelle hinzufügen</button>
      </div>
      <div id="src-msg"></div>
      ${this._sourcesDirty ? `<div class="notice">Quellen geändert – wirksam ab dem nächsten Lauf. <button id="src-apply">Jetzt neu bauen</button></div>` : ""}
      <div class="hint">Unterstützt: XMLTV als <code>.xml</code> oder <code>.xml.gz</code>. Bei mehreren Treffern entscheidet die Mehrheit der Quellen anhand der nächsten Sendungen.</div>
      <div class="small muted" style="margin:14px 0 6px">Gewählte Zuordnung nach Methode / Sicherheit:</div>
      <div class="methods">${methods}</div>
      <div class="methods" style="margin-top:6px">${confs}</div>
      ${this._gapsHtml(st.missing_sources, cfg, runStats)}
      <div class="gap-copy">
        <button class="flat" id="copy-missing" title="Alle Kanäle ohne EPG (kein Treffer / Treffer ohne Programme) als Text – z. B. für die Suche nach passenden Quellen">📋 Kanäle ohne EPG kopieren</button>
        <span class="small muted">Liste aller Kanäle ohne Treffer, nach Kategorie – zum Einfügen in den Chat für die Quellensuche.</span>
      </div>`;
    const input = this.shadowRoot.getElementById("src-url");
    input.value = typed;
    if (hadFocus) input.focus();
  }

  _gapsHtml(gaps, cfg, runStats = new Map()) {
    if (!Array.isArray(gaps) || !gaps.length) return "";
    const full = cfg.length >= SRC_MAX;
    // Bei voller Liste: Quellen, die am wenigsten liefern, als Kandidaten zum Entfernen nennen
    const weak = full ? cfg.filter((c) => c.kind !== "provider")
      .map((c) => [c, runStats.get(c.id) ?? runStats.get(c.display)])
      .sort((a, b) => (a[0].enabled - b[0].enabled) || ((a[1]?.programmes_used ?? 0) - (b[1]?.programmes_used ?? 0)))
      .slice(0, 3).map(([c, x]) => `${esc(c.name)} (${c.enabled ? `${fmt(x?.matched ?? 0)} Kanäle` : "aus"})`).join(", ") : "";
    const same = (u) => String(u || "").toLowerCase().replace(/\.gz$/, ""); // .xml und .xml.gz = gleiche Quelle
    const have = new Set(cfg.map((c) => same(c.display)));
    const short = (u) => {
      try {
        const p = new URL(u);
        return `${p.pathname.split("/").pop()} (${p.hostname})`;
      } catch (e) {
        return u;
      }
    };
    const rows = gaps
      .map((g) => {
        const urls = (g.urls || [])
          .map((u) =>
            u.configured || have.has(same(u.url))
              ? `<span class="pill ok" title="${esc(u.url)}">✓ ${esc(short(u.url))}</span>`
              : `<button class="flat gap-add" data-add="${esc(u.url)}" title="${esc(full ? `Höchstens ${SRC_MAX} Quellen – zuerst eine entfernen` : u.url)}" aria-label="${esc(short(u.url))} als Quelle hinzufügen" ${full ? "disabled" : ""}>+ ${esc(short(u.url))}</button>`
          )
          .join(" ");
        const src = g.source_channels != null ? ` · ${fmt(g.source_channels)} passende Kanäle in deinen Quellen` : "";
        return `<tr><td><b>${esc(g.label)}</b><div class="small muted">${fmt(g.missing)} von ${fmt(g.total)} Kanälen ohne EPG${src}</div></td>
          <td class="num opt">${fmt(g.missing)}</td>
          <td class="gap-urls">${urls || `<span class="small muted">keine freie Quelle bekannt</span>`}</td></tr>`;
      })
      .join("");
    return `<h2 style="margin-top:20px">Fehlende Quellen <span class="small muted">(hier fehlt am meisten EPG)</span></h2>
      ${full ? `<div class="notice">Du nutzt bereits ${fmt(cfg.length)} von höchstens ${SRC_MAX} Quellen – für einen Vorschlag zuerst oben eine Quelle entfernen (✕). Am wenigsten liefern: ${weak}.</div>` : ""}
      <div class="table-wrap"><table class="gap-table">
        <thead><tr><th>Land / Dienst</th><th class="num opt">Ohne EPG</th><th>Vorschlag (Klick = hinzufügen)</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
      <div class="hint">Vorschläge stammen aus einer eingebauten, getesteten Liste freier XMLTV-Quellen (epgshare01, iptv-epg.org, epg.pw, i.mjh.nz). Große Dateien verlängern den Lauf – neue Quellen am besten unten einsortieren.</div>`;
  }

  async _sourceAction(act, id) {
    const cfg = (this._status?.source_config || []).map((c) => ({ id: c.id, enabled: c.enabled }));
    const i = cfg.findIndex((c) => c.id === id);
    if (i < 0) return;
    if (act === "up" && i > 0) [cfg[i - 1], cfg[i]] = [cfg[i], cfg[i - 1]];
    else if (act === "down" && i < cfg.length - 1) [cfg[i + 1], cfg[i]] = [cfg[i], cfg[i + 1]];
    else if (act === "toggle") cfg[i].enabled = !cfg[i].enabled;
    else if (act === "del") {
      const c = this._status.source_config[i];
      if (!confirm(`Quelle „${c.name}“ entfernen?`)) return;
      cfg.splice(i, 1);
    } else return;
    try {
      const list = await this._hass.callWS({ type: "xtream_epg/sources/save", entry_id: this._entryId, sources: cfg });
      this._sourcesDirty = true;
      this._status = { ...this._status, source_config: list };
      this._renderSources();
    } catch (e) {
      this._srcMsg(e.message || e, true);
    }
  }

  async _addSource(preset) {
    const input = this.shadowRoot.getElementById("src-url");
    const url = (preset ?? input.value).trim();
    if (!url) return;
    try {
      const list = await this._hass.callWS({ type: "xtream_epg/sources/add", entry_id: this._entryId, url });
      if (preset == null) input.value = "";
      this._sourcesDirty = true;
      this._status = { ...this._status, source_config: list };
      this._renderSources();
    } catch (e) {
      this._srcMsg(e.message || e, true);
      if (preset != null) this._toast(`Quelle nicht hinzugefügt: ${e.message || e}`); // Meldung oben waere ausser Sicht
    }
  }

  _srcMsg(msg, isErr) {
    const el = this.shadowRoot.getElementById("src-msg");
    if (el) el.innerHTML = `<div class="small ${isErr ? "err" : "muted"}" style="margin-top:6px">${esc(msg)}</div>`;
  }

  _renderFilters() {
    const el = this.shadowRoot?.getElementById("filters");
    if (!el) return;
    const c = this._counts();
    el.innerHTML = FILTERS.map(
      ([k, l]) => `<button class="chip ${this._filter === k ? "active" : ""}" data-filter="${k}" aria-pressed="${this._filter === k}">${l}<span class="n">${fmt(c[k])}</span></button>`,
    ).join("");
  }

  _listMsg(msg) {
    const el = this.shadowRoot?.getElementById("list");
    if (el && !this._rows) el.innerHTML = `<div class="empty">${msg}</div>`;
  }

  _renderList() {
    const el = this.shadowRoot?.getElementById("list");
    if (!el) return;
    if (!this._rows) {
      const msg = this._report
        ? "Der Report stammt von einer älteren Version – bitte einmal „Jetzt aktualisieren“ drücken."
        : this._report === null && this._status
          ? "Noch kein Report – nach dem ersten erfolgreichen Lauf erscheint hier die Kanalliste."
          : "Lade …";
      el.innerHTML = `<div class="empty">${msg}</div>`;
      return;
    }
    const filtering = this._search || this._filter !== "all";
    const excluded = new Set(this._status?.excluded_categories || []);
    const auto = new Set(this._status?.auto_excluded || []);
    let shown = 0;
    let html = "";
    this._visible = [];
    for (const g of this._sortedGroups()) {
      const rows = g.rows.filter((r) => this._match(r));
      if (!rows.length) continue;
      this._visible.push(g.id);
      const st = g.stats;
      const n = Math.max(st.ok + st.noprog + st.none, 1);
      const autoOff = auto.has(g.id) && !excluded.has(g.id);
      const off = excluded.has(g.id) || autoOff;
      const open = this._open.has(g.id) || (this._search && shown < MAX_ROWS);
      html += `<div class="cat ${open ? "open" : ""} ${off ? "off" : ""}" data-cat="${esc(g.id)}">
        <div class="cat-h" tabindex="0" role="button" aria-expanded="${open}"><span class="arrow" aria-hidden="true">▶</span>
          <input type="checkbox" data-catcb="${esc(g.id)}" ${off ? "" : "checked"} ${autoOff ? "disabled" : ""} title="${autoOff ? "Kein Land der Playlist – siehe Tab Playlist" : "Kategorie ins EPG aufnehmen"}" aria-label="${esc(g.name)} ins EPG aufnehmen" />
          <span class="name">${esc(g.name)}</span>
          <span class="counts">${filtering ? `<span>${rows.length} von ${g.rows.length}</span>` : `<span>${g.rows.length}</span>`}
            <span class="c-ok">✓ ${st.ok}</span>${st.noprog ? `<span class="c-warn">○ ${st.noprog}</span>` : ""}<span class="c-bad">✗ ${st.none}</span>
            ${st.gen ? `<span class="c-gen" title="Events mit EPG aus dem Kanalnamen">📅 ${st.gen}</span>` : ""}
            ${st.event ? `<span class="c-mut" title="Events / 24-7 / Radio">◌ ${st.event}</span>` : ""}</span>
          <span class="bar"><span class="ok" style="width:${(100 * st.ok) / n}%"></span><span class="warn" style="width:${(100 * st.noprog) / n}%"></span><span class="bad" style="width:${(100 * st.none) / n}%"></span></span>
        </div>`;
      if (open) {
        html += `<div class="rows">`;
        for (const r of rows) {
          if (shown >= MAX_ROWS) break;
          shown++;
          html += this._rowHtml(r);
        }
        html += `</div>`;
      }
      html += `</div>`;
    }
    if (this._headers) html += `<div class="hint">${fmt(this._headers)} Trennzeilen (z. B. „##### SPORT #####“) werden ausgeblendet.</div>`;
    if (shown >= MAX_ROWS) html += `<div class="empty">Nur die ersten ${MAX_ROWS} Kanäle angezeigt – Suche oder Filter verfeinern.</div>`;
    el.innerHTML = html || `<div class="empty">Keine Kanäle für diesen Filter.</div>`;
    if (this._refocus) {
      el.querySelector(this._refocus)?.focus({ preventScroll: true }); // Tastaturbedienung: Fokus bleibt auf der Zeile
      this._refocus = null;
    }
  }

  _sortedGroups() {
    for (const g of this._groups) {
      if (!g.stats) {
        g.stats = { ok: 0, noprog: 0, none: 0, gen: 0, event: 0, excluded: 0 };
        for (const r of g.rows) g.stats[r.state]++;
      }
    }
    const gs = [...this._groups];
    if (this._sort === "missing") gs.sort((a, b) => b.stats.none - a.stats.none);
    else if (this._sort === "name") gs.sort((a, b) => a.name.localeCompare(b.name, "de"));
    return gs;
  }

  _visibleCats() {
    return this._visible || [];
  }

  async _setCategories(ids, exclude) {
    if (!ids.length) return;
    const set = new Set(this._status?.excluded_categories || []);
    ids.forEach((id) => (exclude ? set.add(id) : set.delete(id)));
    try {
      await this._hass.callWS({ type: "xtream_epg/categories", entry_id: this._entryId, excluded: [...set] });
      this._status = { ...this._status, excluded_categories: [...set] };
      this._renderTiles();
      this._renderList();
      this._listNotice(`${ids.length} Kategorie(n) ${exclude ? "ausgeschlossen" : "aufgenommen"}. Wirksam nach dem nächsten Lauf.`);
    } catch (e) {
      this._toast(`Speichern fehlgeschlagen: ${e.message || e}`);
    }
  }

  _missingText() {
    if (!this._rows) return "Noch kein Bericht geladen – bitte nach dem ersten Lauf erneut versuchen.";
    const names = this._report?.source_names || [];
    const cats = new Map((this._report?.categories || []).map(([id, n]) => [String(id), n]));
    const by = new Map();
    let n = 0;
    for (const r of this._rows) {
      if (r.state !== "none" && r.state !== "noprog") continue;
      const cat = cats.get(r.cat) || "Ohne Kategorie";
      if (!by.has(cat)) by.set(cat, []);
      const extra = r.state === "noprog"
        ? ` | Treffer ohne Programme: ${r.e.m.map((m) => `${names[m[0]] ?? "#" + m[0]}:${m[1]}`).join(", ")}` : "";
      by.get(cat).push(`${r.name}${r.epg ? ` | EPG-ID: ${r.epg}` : ""}${extra}`);
      n++;
    }
    const st = this._status?.stats || {};
    const head = [`Xtream IPTV Hub – Kanäle ohne EPG: ${n} (Events/PPV und ausgeschlossene Kategorien nicht enthalten)`,
      `Quellen: ${names.join(", ") || "–"}`, `Abdeckung: ${st.coverage ?? "–"} %`, ""];
    const body = [...by.entries()].sort((a, b) => b[1].length - a[1].length)
      .map(([cat, list]) => `## ${cat} (${list.length})\n${list.join("\n")}\n`);
    return head.concat(body).join("\n") + "\n";
  }

  _listTsv() {
    const names = this._report?.source_names || [];
    const cats = new Map((this._report?.categories || []).map(([id, n]) => [String(id), n]));
    const lines = [["Kategorie", "Kanal", "EPG-ID Anbieter", "Status", "Quelle", "Kanal-ID Quelle", "Sicherheit"].join("\t")];
    for (const r of this._rows || []) {
      if (!this._match(r)) continue;
      const m = r.e.m[0];
      lines.push([cats.get(r.cat) || "", r.name, r.epg, STATE_LABEL[r.state] || r.state,
        m ? names[m[0]] ?? "" : "", m ? m[1] : "", r.matched ? r.e.c : ""].map((v) => String(v ?? "").replace(/[\t\n]/g, " ")).join("\t"));
    }
    return lines.join("\n");
  }

  _rowHtml(r) {
    const n = r.e.m.length + r.e.r.length;
    const [ccls, clabel] = CONF[r.e.c] || ["", esc(r.e.c)];
    const votes = r.e.c === "consensus" || r.e.c === "conflict" ? ` ${r.e.v[0]}/${r.e.v[1]}` : "";
    const tags = [
      r.matched ? `<span class="tag ${ccls === "ok" ? "multi" : ""}" title="Sicherheit der Zuordnung">${clabel}${votes}</span>` : "",
      n > 1 ? `<span class="tag" title="Kandidaten in allen Quellen">${n} Kandidaten</span>` : "",
      r.hasEmpty ? `<span class="tag" title="Mindestens eine Quelle kennt den Kanal, hat aber kein Programm">leer</span>` : "",
    ].join("");
    const state = r.state === "ok" ? "" : r.state === "noprog" ? `<span class="c-warn">keine Programme</span>`
      : r.state === "gen" ? `<span class="c-gen" title="EPG aus dem Kanalnamen erzeugt">📅 ${undated(r.e.g) ? "Zeit unbekannt ·" : hhmm(r.gen[0])} ${esc(r.gen[2])}</span>`
      : r.state === "event" ? `<span class="c-mut" title="Events/PPV haben oft kein EPG – falls doch: Kanal öffnen und manuell zuordnen">Event – kein Treffer</span>`
      : r.state === "excluded" ? `<span class="c-mut">Kategorie ausgeschlossen</span>` : `<span class="c-bad">kein Treffer</span>`;
    const next = r.next ? `<span class="next" title="Nächste Sendung">▶ ${hhmm(r.next[0])} ${esc(r.next[1])}</span>` : "";
    const isOpen = this._detail.has(r.i);
    let html = `<div class="row${isOpen ? " open" : ""}" data-i="${r.i}" tabindex="0" role="button" aria-expanded="${isOpen}">
      <span class="dot ${r.state === "none" ? "" : r.state}"></span>
      <span title="${esc(r.name)}">${esc(r.name)}${tags}</span>
      <span class="c-epg muted small" title="EPG-ID vom Anbieter">${esc(r.epg || "–")}</span>
      <span class="c-src small" title="${esc(r.srcText)}">${r.matched ? `${esc(r.srcText)}<br>${next}` : state}</span>
      <span class="num small" style="text-align:right">${r.matched ? (r.prog ? `${fmt(r.prog)} Progr.` : state) : ""}</span>`;
    if (isOpen) html += `<div class="detail">${this._detailHtml(r)}</div>`;
    return html + `</div>`;
  }

  _detailHtml(r) {
    const names = this._report.source_names || [];
    const key = overrideKey(r);
    const info = `<div class="small muted">Stream-ID ${esc(r.sid)} · EPG-ID Anbieter: <code>${esc(r.epg || "–")}</code> · Ausgabe-ID im EPG: <code>${esc(r.out)}</code>
      ${r.e.ov ? ` · <b>Manuelle Zuordnung:</b> <code>${esc(r.e.ov)}</code>` : ""}</div>`;
    const cand = (m, role, rejected) => {
      const nxt = (m[4] || []).map(([t, title]) => `<li>${hhmm(t)} – ${esc(title || "(ohne Titel)")}</li>`).join("");
      const prog = (r.e.p || {})[m[0]] || 0;
      return `<tr class="${rejected ? "rej" : ""}"><td>${role}</td><td>${esc(names[m[0]] ?? "#" + m[0])}</td>
        <td><code>${esc(m[1])}</code></td><td>${esc(METHOD[m[2]] || m[2])}</td>
        <td class="num" title="im Zeitfenster gefunden / ins EPG übernommen">${fmt(m[3])}${rejected ? "" : ` / ${fmt(prog)}`}</td>
        <td class="next">${nxt ? `<ul>${nxt}</ul>` : "–"}</td>
        <td><button class="flat" data-act="use" data-id="${esc(m[1])}" title="Diesen Kandidaten fest zuordnen">Verwenden</button></td></tr>`;
    };
    const rows = [
      ...r.e.m.map((m, k) => cand(m, k === 0 ? "✓ Primär" : (r.e.p || {})[m[0]] ? "✓ Lückenfüller" : "✓ Bestätigt", false)),
      ...r.e.r.map((m) => cand(m, `✗ ${REASON[m[5]] || esc(m[5])}`, true)),
    ].join("");
    const table = rows
      ? `<div class="table-wrap"><table style="margin-top:6px"><thead><tr><th>Ergebnis</th><th>Quelle</th><th>Kanal-ID</th><th>Methode</th>
          <th class="num">Programme</th><th>Nächste Sendungen</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div style="margin-top:6px"><b>In keiner Quelle gefunden.</b></div>`;
    const terms = (r.e.q || []).length
      ? `<div class="small muted" style="margin-top:6px;overflow-wrap:anywhere">Gesucht nach: ${r.e.q.map((q) => `<code>${esc(q)}</code>`).join(", ")}</div>` : "";
    const nowSec = Date.now() / 1000 - 4 * 3600;
    const sp = (r.e.sp || []).filter(([t]) => t >= nowSec).sort((a, b) => a[0] - b[0]).slice(0, 5);
    const sport = sp.length
      ? `<div class="small" style="margin-top:8px"><b>⚽ Im EPG um Paarungen ergänzt</b> <span class="muted">(die Tabelle oben zeigt die Originaltitel der Quellen)</span></div>
        <ul class="next" style="margin:4px 0 0;padding-left:18px;overflow-wrap:anywhere">${sp.map(([t, title]) => `<li>${esc(hhmm(t))} – ${esc(title)}</li>`).join("")}</ul>` : "";
    const genHtml = (r.e.g || []).length
      ? `<div class="small" style="margin-top:8px"><b>📅 EPG aus dem Kanalnamen erzeugt</b> <span class="muted">(kein Sender-EPG gefunden – ${undated(r.e.g) ? "der Titel stammt" : "Termin und Titel stammen"} aus dem Namen)</span></div>
        ${undated(r.e.g)
          ? `<div class="small" style="margin-top:4px">Kein Termin im Namen – <b>${esc(r.e.g[0][2])}</b>${r.e.g[0][3] ? ` · ${esc(r.e.g[0][3])}` : ""}<br><span class="muted">${esc(hhmm(r.e.g[0][0]))} – ${esc(hhmm(r.e.g[r.e.g.length - 1][1]))} als „Sendezeit unbekannt“ im EPG; der nächste Lauf erneuert es.</span></div>`
          : `<ul class="next" style="margin:4px 0 0;padding-left:18px;overflow-wrap:anywhere">${r.e.g.map(([t, t2, title, sub]) =>
          `<li>${esc(hhmm(t))} – ${esc(hhmm(t2))}: <b>${esc(title)}</b>${sub ? ` · ${esc(sub)}` : ""}</li>`).join("")}</ul>`}`
      : r.e.x ? `<div class="small muted" style="margin-top:6px">EPG aus dem Kanalnamen: nicht möglich – ${esc(r.e.x)}.</div>` : "";
    const sugg = (r.e.s || []).length
      ? `<div class="small" style="margin-top:8px"><b>Ähnliche Kanäle in deinen Quellen</b> – passt einer? Dann „Verwenden“:</div>
        <div class="table-wrap"><table style="margin-top:4px"><thead><tr><th>Quelle</th><th>Kanal-ID</th><th>Name in der Quelle</th><th class="num">Ähnlichkeit</th><th></th></tr></thead><tbody>
        ${r.e.s.map(([si, id, disp, score]) => `<tr><td>${esc(names[si] ?? "#" + si)}</td><td><code>${esc(id)}</code></td><td>${esc(disp || "–")}</td>
          <td class="num">${Math.round(score * 100)} %</td><td><button class="flat" data-act="use" data-id="${esc(id)}">Verwenden</button></td></tr>`).join("")}
        </tbody></table></div>`
      : !rows && r.state === "gen" ? ""
      : !rows && r.state === "event"
        ? `<div class="small muted" style="margin-top:6px">Events/PPV haben oft kein eigenes EPG. Kennst du die passende Kanal-ID aus einer deiner Quellen (z. B. aus deiner IPTV-App), trag sie unten bei „Manuell zuordnen“ ein.</div>`
      : !rows && r.state !== "excluded"
        ? `<div class="small muted" style="margin-top:6px">Auch nichts Ähnliches gefunden – vermutlich führt keine deiner Quellen diesen Sender. Eine Quelle für dieses Land hinzufügen oder die Kategorie ausschließen.</div>` : "";
    const amb = r.e.amb && !r.e.m.length
      ? `<div class="small" style="margin-top:6px"><b>Land unbekannt:</b> Weder Name noch Kategorie nennen ein Land, und deine Quellen kennen diesen Namen aus mehreren Ländern. Deshalb wird nicht geraten – wähle unten den passenden Kanal.</div>` : "";
    return `${info}${amb}${terms}${table}${sport}${genHtml}${sugg}
      <div class="override-row" data-key="${esc(key)}">
        <span class="small muted">Manuell zuordnen:</span>
        <input data-role="ovid" placeholder="Kanal-ID aus einer Quelle" aria-label="Kanal-ID für manuelle Zuordnung" />
        <button class="flat" data-act="set">Speichern</button>
        ${r.e.ov ? `<button class="flat" data-act="clear">Manuelle Zuordnung entfernen</button>` : ""}
      </div>`;
  }

  async _override(key, id, cc) {
    try {
      await this._hass.callWS({ type: "xtream_epg/override", entry_id: this._entryId, provider_key: key, source_channel_id: id || null, country: cc || "" });
      this._listNotice(id ? `„${key}“ → ${id} gespeichert. Wirksam nach dem nächsten Lauf.` : `Manuelle Zuordnung für „${key}“ entfernt.`);
    } catch (e) {
      this._toast(`Speichern fehlgeschlagen: ${e.message || e}`);
    }
  }

  _listNotice(msg) {
    const el = this.shadowRoot.getElementById("list-notice");
    el.innerHTML = `<div class="notice">${esc(msg)} <button id="list-apply">Jetzt neu bauen</button></div>`;
  }

  async _showDebug() {
    const el = this.shadowRoot.getElementById("debug");
    const id = this._entryId;
    el.innerHTML = `<span class="muted">Lade Debug-Report …</span>`;
    let res;
    try {
      res = await this._hass.callWS({ type: "xtream_epg/debug", entry_id: this._entryId });
    } catch (e) {
      el.innerHTML = `<div class="err">Debug-Report nicht lesbar: ${esc(e.message || e)}</div>`;
      return;
    }
    if (id !== this._entryId) return;
    if (!res.text) {
      el.innerHTML = `<div class="muted">Noch kein Debug-Report – er wird bei jedem Lauf erstellt. Bitte „Jetzt aktualisieren“ drücken.</div>
        <button class="flat" id="debug-reload" style="margin-top:8px">Neu laden</button>`;
      return;
    }
    el.innerHTML = `
      <h2>Debug-Report <span class="small muted">${fmt(res.text.length)} Zeichen · ${esc(res.path)}</span></h2>
      <div class="small muted">Ein Report für alles: der letzte Lauf (Senderliste, EPG-Zuordnung) und die Playlist (Einstellungen, Sender ohne EPG, Logos, Sport-Rechte, Fehler). Enthält Kanal- und Kategorienamen, aber keine Zugangsdaten, keinen Token, keine IP-Adressen und nicht den Host deines Anbieters.
        Einfach komplett kopieren und in den Chat einfügen.</div>
      <textarea id="debug-text" readonly style="width:100%;height:260px;margin-top:8px;font-family:monospace;font-size:12px;box-sizing:border-box;
        background:var(--secondary-background-color,#f5f5f5);color:var(--primary-text-color,#212121);border:1px solid var(--divider-color,#e0e0e0);border-radius:6px;padding:8px"></textarea>
      <div style="display:flex;gap:8px;margin-top:8px"><button id="debug-copy">Alles kopieren</button><button class="flat" id="debug-reload">Neu laden</button></div>`;
    const ta = this.shadowRoot.getElementById("debug-text");
    ta.value = res.text; // als Wert setzen, nicht als HTML (Inhalt stammt teils aus fremden Quellen)
  }

  // ---------- Aktionen ----------
  async _refresh() {
    const btn = this.shadowRoot.getElementById("refresh");
    btn.disabled = true;
    try {
      await this._hass.callWS({ type: "xtream_epg/refresh", entry_id: this._entryId });
    } catch (e) {
      btn.disabled = false;
      this._toast(`Aktualisierung fehlgeschlagen: ${e.message || e}`);
    }
  }

  async _copy(text, btn) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const own = this.shadowRoot.getElementById("debug-text");
      if (own && own.value === text) {
        own.focus();
        own.select();
        document.execCommand("copy");
        btn.textContent = "Markiert – Strg+C";
        setTimeout(() => (btn.textContent = "Alles kopieren"), 2500);
        return;
      }
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    const old = btn.textContent;
    btn.textContent = "Kopiert ✓";
    setTimeout(() => (btn.textContent = old), 1500);
  }
}

// Nach einem Update laedt der Browser das Skript unter neuer Versions-Adresse erneut: zweites define() wuerde werfen.
if (!customElements.get("xtream-epg-panel")) customElements.define("xtream-epg-panel", XtreamEpgPanel);

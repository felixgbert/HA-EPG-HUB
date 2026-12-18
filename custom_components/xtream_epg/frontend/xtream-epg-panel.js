// Xtream EPG Hub – Seitenleisten-Panel (ohne Build-Schritt, reines Web-Component)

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
};
const STAGE_ORDER = ["playlist", "download", "sports", "index", "match", "probe", "decide", "build", "compress"];
const SRC_STATUS = { ok: "OK", unchanged: "OK (unverändert)", cached: "Cache (Download fehlgeschlagen)", failed: "Fehlgeschlagen" };
const TABS = [["overview", "Übersicht"], ["sources", "Quellen"], ["channels", "Kanäle"], ["debug", "Debug"]];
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
};
const hhmm = (sec) => new Date(sec * 1000).toLocaleString("de-DE", { weekday: "short", hour: "2-digit", minute: "2-digit" });
const MAX_ROWS = 1500;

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
.row:focus-visible, .cat-h:focus-visible { outline:2px solid var(--primary-color,#03a9f4); outline-offset:-2px; }
.row.open { background:var(--secondary-background-color,#f5f5f5); }
@media (max-width:700px) {
  .tabs { padding:0; gap:0; } .tabs button { padding:10px 4px; flex:1 1 auto; font-size:14px; }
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
      this._fatal("Keine Playlist eingerichtet. Einstellungen → Geräte & Dienste → Xtream EPG Hub hinzufügen.");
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
    this._renderAll();
    this._subscribe();
    this._loadReport();
    if (this._tab === "debug") this._showDebug();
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
    if ((wasRunning && !s.progress.running) || (prevUpdate && prevUpdate !== s.stats?.last_update)) {
      this._loadReport();
      if (this._tab === "debug") this._showDebug();
      if (wasRunning && !s.progress.running) this._toast(s.error ? "EPG-Lauf fehlgeschlagen" : "EPG neu erstellt ✓");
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
        <div class="title">EPG Hub</div>
        <select id="entry" hidden aria-label="Playlist wählen"></select>
        <button id="refresh" disabled title="EPG jetzt neu erstellen" aria-label="Jetzt aktualisieren"><span class="long">Jetzt aktualisieren</span><span class="short">↻</span></button>
      </div>
      <div class="tabs" role="tablist" id="tabs">${TABS.map(([k, l]) =>
        `<button role="tab" id="tab-${k}" data-tab="${k}" aria-controls="panel-${k}" aria-selected="false">${l}<span class="badge" hidden></span></button>`).join("")}</div>
      <div class="content">
        <div id="fatal"></div>
        <div class="card status" id="status"><span class="muted">Lade …</span></div>
        <section id="panel-overview" data-panel="overview" role="tabpanel" aria-labelledby="tab-overview">
          <div class="card"><h2>Hinweise</h2><div class="hints" id="hints"><span class="muted">Lade …</span></div></div>
          <div class="tiles" id="tiles"></div>
          <details class="more"><summary>Weitere Kennzahlen</summary><div class="tiles" id="tiles2"></div></details>
        </section>
        <section id="panel-sources" data-panel="sources" role="tabpanel" aria-labelledby="tab-sources" hidden>
          <div class="card" id="sources"></div>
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
    root.getElementById("hints").addEventListener("click", (ev) => {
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
    this._setTab(localStorage.getItem("xtream_epg_tab") || "overview");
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
        if (act.dataset.act === "use") this._override(key, act.dataset.id);
        else if (act.dataset.act === "set") {
          const v = act.parentElement.querySelector("[data-role=ovid]").value.trim();
          if (v) this._override(key, v);
        } else if (act.dataset.act === "clear") this._override(key, null);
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
    if (!TABS.some(([k]) => k === tab)) tab = "overview";
    this._tab = tab;
    localStorage.setItem("xtream_epg_tab", tab);
    const root = this.shadowRoot;
    for (const [k] of TABS) {
      root.getElementById(`panel-${k}`).hidden = k !== tab;
      const b = root.getElementById(`tab-${k}`);
      b.setAttribute("aria-selected", String(k === tab));
      b.tabIndex = k === tab ? 0 : -1;
    }
    if (tab === "debug" && this._entryId) this._showDebug();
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
        ${s.error ? `<div class="err">${esc(s.error)}</div>` : ""}`;
    }
    const urls = s.urls || {};
    const urlRows = [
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
    if (s.error) items.push(["bad", "⚠️", `Der letzte Lauf ist fehlgeschlagen: ${esc(s.error)}. Das zuletzt erstellte EPG wird weiter ausgeliefert.`, go("debug", "Debug ansehen")]);
    if (!st.last_update && !s.progress?.running) items.push(["warn", "⏳", "Noch kein EPG erstellt.", ""]);
    if (srcBad) items.push(["warn", "📡", `${srcBad === 1 ? "1 Quelle konnte" : `${srcBad} Quellen konnten`} nicht geladen werden – es wird, falls vorhanden, die letzte gespeicherte Version genutzt.`, go("sources", "Quellen prüfen")]);
    const have = new Set((s.source_config || []).map((x) => String(x.display || "").toLowerCase().replace(/\.gz$/, "")));
    const gap = (st.missing_sources || []).find((g) => (g.urls || []).some((u) => !u.configured && !have.has(String(u.url).toLowerCase().replace(/\.gz$/, ""))));
    if (gap) items.push(["warn", "🧭", `Für <b>${esc(gap.label)}</b> fehlt bei ${fmt(gap.missing)} Kanälen das EPG – es gibt eine passende freie Quelle.`, go("sources", "Vorschlag ansehen")]);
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
          <td><b>${esc(c.name)}</b><div class="small muted">${esc(c.display)}</div>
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
      ${this._gapsHtml(st.missing_sources, cfg)}
      <div class="gap-copy">
        <button class="flat" id="copy-missing" title="Alle Kanäle ohne EPG (kein Treffer / Treffer ohne Programme) als Text – z. B. für die Suche nach passenden Quellen">📋 Kanäle ohne EPG kopieren</button>
        <span class="small muted">Liste aller Kanäle ohne Treffer, nach Kategorie – zum Einfügen in den Chat für die Quellensuche.</span>
      </div>`;
    const input = this.shadowRoot.getElementById("src-url");
    input.value = typed;
    if (hadFocus) input.focus();
  }

  _gapsHtml(gaps, cfg) {
    if (!Array.isArray(gaps) || !gaps.length) return "";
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
              : `<button class="flat gap-add" data-add="${esc(u.url)}" title="${esc(u.url)}" aria-label="${esc(short(u.url))} als Quelle hinzufügen">+ ${esc(short(u.url))}</button>`
          )
          .join(" ");
        const src = g.source_channels != null ? ` · ${fmt(g.source_channels)} passende Kanäle in deinen Quellen` : "";
        return `<tr><td><b>${esc(g.label)}</b><div class="small muted">${fmt(g.missing)} von ${fmt(g.total)} Kanälen ohne EPG${src}</div></td>
          <td class="num opt">${fmt(g.missing)}</td>
          <td class="gap-urls">${urls || `<span class="small muted">keine freie Quelle bekannt</span>`}</td></tr>`;
      })
      .join("");
    return `<h2 style="margin-top:20px">Fehlende Quellen <span class="small muted">(hier fehlt am meisten EPG)</span></h2>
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
    let shown = 0;
    let html = "";
    this._visible = [];
    for (const g of this._sortedGroups()) {
      const rows = g.rows.filter((r) => this._match(r));
      if (!rows.length) continue;
      this._visible.push(g.id);
      const st = g.stats;
      const n = Math.max(st.ok + st.noprog + st.none, 1);
      const off = excluded.has(g.id);
      const open = this._open.has(g.id) || (this._search && shown < MAX_ROWS);
      html += `<div class="cat ${open ? "open" : ""} ${off ? "off" : ""}" data-cat="${esc(g.id)}">
        <div class="cat-h" tabindex="0" role="button" aria-expanded="${open}"><span class="arrow" aria-hidden="true">▶</span>
          <input type="checkbox" data-catcb="${esc(g.id)}" ${off ? "" : "checked"} title="Kategorie ins EPG aufnehmen" aria-label="${esc(g.name)} ins EPG aufnehmen" />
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
    const head = [`Xtream EPG Hub – Kanäle ohne EPG: ${n} (Events/PPV und ausgeschlossene Kategorien nicht enthalten)`,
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
    return `${info}${terms}${table}${sport}${genHtml}${sugg}
      <div class="override-row" data-key="${esc(key)}">
        <span class="small muted">Manuell zuordnen:</span>
        <input data-role="ovid" placeholder="Kanal-ID aus einer Quelle" aria-label="Kanal-ID für manuelle Zuordnung" />
        <button class="flat" data-act="set">Speichern</button>
        ${r.e.ov ? `<button class="flat" data-act="clear">Manuelle Zuordnung entfernen</button>` : ""}
      </div>`;
  }

  async _override(key, id) {
    try {
      await this._hass.callWS({ type: "xtream_epg/override", entry_id: this._entryId, provider_key: key, source_channel_id: id || null });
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
      <div class="small muted">Enthält Kanal- und Kategorienamen, aber keine Zugangsdaten, keinen Token und nicht den Host deines Anbieters.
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

customElements.define("xtream-epg-panel", XtreamEpgPanel);

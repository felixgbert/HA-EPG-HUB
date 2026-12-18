// Xtream EPG Hub – Seitenleisten-Panel (ohne Build-Schritt, reines Web-Component)

const METHOD = { override: "Manuell", id: "EPG-ID", name: "Name", fuzzy: "Ähnlich" };
const STAGE = {
  playlist: "Kanalliste laden",
  download: "Quellen herunterladen",
  index: "Quellen indexieren",
  match: "Kanäle zuordnen",
  build: "EPG erstellen",
  compress: "Komprimieren",
};
const SRC_STATUS = { ok: "OK", cached: "Cache (Download fehlgeschlagen)", failed: "Fehlgeschlagen" };
const FILTERS = [
  ["all", "Alle"],
  ["ok", "Mit EPG"],
  ["noprog", "Treffer ohne Programme"],
  ["none", "Kein Treffer"],
  ["multi", "Mehrfachtreffer"],
];
const MAX_ROWS = 1500;

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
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
  return sec < 60 ? `${sec} s` : `${Math.floor(sec / 60)} min ${sec % 60} s`;
}

const CSS = `
:host { display:block; height:100%; background:var(--primary-background-color,#fafafa); color:var(--primary-text-color,#212121);
  font-family:var(--paper-font-body1_-_font-family, Roboto, sans-serif); --ok:var(--success-color,#43a047);
  --bad:var(--error-color,#db4437); --warn:var(--warning-color,#ffa600); }
.toolbar { display:flex; align-items:center; gap:12px; height:56px; padding:0 16px; box-sizing:border-box;
  background:var(--app-header-background-color, var(--primary-color,#03a9f4)); color:var(--app-header-text-color, #fff);
  position:sticky; top:0; z-index:2; }
.toolbar .title { font-size:20px; flex:1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.toolbar select { background:transparent; color:inherit; border:1px solid currentColor; border-radius:6px; padding:4px 8px; font:inherit; }
.toolbar select option { color:#000; }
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
@media (max-width:700px) {
  .row { grid-template-columns:14px 1fr 70px; } .row .c-epg, .row .c-src { display:none; }
  .cat-h .bar { display:none; } .content { padding:8px; }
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
    this._tick = setInterval(() => this._renderStatus(), 30000);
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
    this._renderStatus();
    this._renderTiles();
    this._renderSources();
    if (!this._rows) this._renderList();
    if ((wasRunning && !s.progress.running) || (prevUpdate && prevUpdate !== s.stats?.last_update)) this._loadReport();
  }

  async _loadReport() {
    const id = this._entryId;
    this._listMsg("Lade Kanalliste …");
    try {
      const r = await this._hass.callWS({ type: "xtream_epg/report", entry_id: id });
      if (id !== this._entryId) return;
      this._report = r;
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
    if (!r || !Array.isArray(r.channels)) {
      this._rows = null;
      return;
    }
    const names = r.source_names || [];
    this._rows = r.channels.map((c, i) => {
      const e = (r.epg || {})[c.out] || { m: [], p: {} };
      const prog = Object.values(e.p || {}).reduce((a, b) => a + b, 0);
      const matched = e.m.length > 0;
      const multi = e.m.length > 1 || e.m.some((m) => m[3] > 0);
      const state = !matched ? "none" : prog > 0 ? "ok" : "noprog";
      const srcText = e.m.map((m) => `${names[m[0]] ?? "#" + m[0]} · ${METHOD[m[2]] || m[2]}`).join(", ");
      return {
        i, ...c, e, prog, matched, multi, state, srcText,
        key: `${c.name} ${c.epg} ${c.out} ${e.m.map((m) => m[1]).join(" ")}`.toLowerCase(),
      };
    });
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
    const c = { all: 0, ok: 0, noprog: 0, none: 0, multi: 0 };
    for (const r of this._rows || []) {
      c.all++;
      c[r.state]++;
      if (r.multi) c.multi++;
    }
    return c;
  }

  _match(row) {
    if (this._filter === "multi" ? !row.multi : this._filter !== "all" && row.state !== this._filter) return false;
    return !this._search || row.key.includes(this._search);
  }

  // ---------- Rendering ----------
  _skeleton() {
    this.shadowRoot.innerHTML = `
      <style>${CSS}</style>
      <div class="toolbar">
        <span id="menu"></span>
        <div class="title">EPG Hub</div>
        <select id="entry" hidden></select>
        <button id="refresh" disabled>Jetzt aktualisieren</button>
      </div>
      <div class="content">
        <div id="fatal"></div>
        <div class="card status" id="status"><span class="muted">Lade …</span></div>
        <div class="tiles" id="tiles"></div>
        <div class="card" id="sources"></div>
        <div class="card">
          <h2>Kategorien &amp; Kanäle</h2>
          <div class="controls">
            <input id="search" type="search" placeholder="Kanal, EPG-ID oder Quellen-ID suchen …" />
            <button class="flat" id="expand">Alle aufklappen</button>
            <button class="flat" id="collapse">Alle zuklappen</button>
          </div>
          <div class="controls" id="filters"></div>
          <div id="list"></div>
        </div>
      </div>`;
    const root = this.shadowRoot;
    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    root.getElementById("menu").appendChild(this._menu);

    root.getElementById("refresh").addEventListener("click", () => this._refresh());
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
    root.getElementById("list").addEventListener("click", (ev) => {
      if (ev.target.closest(".detail")) return;
      const h = ev.target.closest(".cat-h");
      if (h) {
        const id = h.parentElement.dataset.cat;
        this._open.has(id) ? this._open.delete(id) : this._open.add(id);
        this._renderList();
        return;
      }
      const row = ev.target.closest(".row");
      if (row) {
        const i = Number(row.dataset.i);
        this._detail.has(i) ? this._detail.delete(i) : this._detail.add(i);
        this._renderList();
      }
    });
    root.getElementById("status").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-copy]");
      if (b) this._copy(b.dataset.copy, b);
    });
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
        <div class="bar"><span class="fill" style="width:${p.percent ?? 0}%"></span></div>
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
  }

  _renderTiles() {
    const el = this.shadowRoot?.getElementById("tiles");
    if (!el) return;
    const st = this._status?.stats || {};
    const c = this._rows ? this._counts() : null;
    const srcs = st.sources || [];
    const srcOk = srcs.filter((s) => s.status === "ok").length;
    const srcBad = srcs.length - srcOk;
    const tiles = [
      ["", fmt(st.provider_channels ?? c?.all), "Kanäle (Playlist)"],
      ["", fmt(st.categories ?? this._groups?.length), "Kategorien"],
      ["", fmt(st.unique_channels), "EPG-Kanäle (eindeutig)"],
      ["ok", c ? fmt(c.ok) : fmt(st.with_epg), c ? "Kanäle mit EPG" : "EPG-Kanäle mit Programmen"],
      ["warn", c ? fmt(c.noprog) : "–", "Treffer ohne Programme"],
      ["bad", c ? fmt(c.none) : fmt(st.unmatched_count), "Kein Treffer"],
      ["", c ? fmt(c.multi) : "–", "Mehrfachtreffer"],
      ["", st.coverage != null ? `${st.coverage} %` : "–", "Abdeckung"],
      ["", fmt(st.programmes), "Programme (EPGs)"],
      [srcBad ? "warn" : "", srcs.length ? `${srcOk} / ${srcs.length}` : "–", srcBad ? `Quellen OK (${srcBad} mit Problem)` : "Quellen OK"],
    ];
    el.innerHTML = tiles.map(([cls, v, l]) => `<div class="tile ${cls}"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");
  }

  _renderSources() {
    const el = this.shadowRoot?.getElementById("sources");
    if (!el) return;
    const st = this._status?.stats || {};
    const srcs = st.sources || [];
    const bm = st.by_method || {};
    if (!srcs.length) {
      el.innerHTML = `<h2>Quellen</h2><div class="muted">Noch keine Daten – nach dem ersten Lauf erscheinen hier alle Quellen.</div>`;
      return;
    }
    const rows = srcs
      .map((s, i) => {
        const cls = s.status === "ok" ? "ok" : s.status === "cached" ? "warn" : "bad";
        return `<tr>
          <td class="num muted">${i + 1}</td>
          <td><b>${esc(s.name || s.source)}</b><div class="small muted">${esc(s.source || "")}</div>
            ${s.error ? `<div class="small ${s.status === "failed" ? "err" : "c-warn"}">${esc(s.error)}</div>` : ""}</td>
          <td><span class="pill ${cls}">${esc(SRC_STATUS[s.status] || s.status || "OK")}</span></td>
          <td class="num">${fmt(s.channels)}</td>
          <td class="num">${fmt(s.matched)}</td>
          <td class="num">${fmt(s.programmes_used)}</td>
        </tr>`;
      })
      .join("");
    const methods = Object.entries(METHOD)
      .map(([k, l]) => `<span class="chip">${l}<span class="n">${fmt(bm[k] || 0)}</span></span>`)
      .join("");
    el.innerHTML = `
      <h2>Quellen <span class="small muted">(Reihenfolge = Priorität)</span></h2>
      <table>
        <thead><tr><th class="num">#</th><th>Quelle</th><th>Status</th><th class="num">Kanäle in Quelle</th>
          <th class="num">Zugeordnet</th><th class="num">Programme genutzt</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <div class="small muted" style="margin:14px 0 6px">Zuordnung nach Methode (EPG-Kanäle):</div>
      <div class="methods">${methods}</div>`;
  }

  _renderFilters() {
    const el = this.shadowRoot?.getElementById("filters");
    if (!el) return;
    const c = this._counts();
    el.innerHTML = FILTERS.map(
      ([k, l]) => `<button class="chip ${this._filter === k ? "active" : ""}" data-filter="${k}">${l}<span class="n">${fmt(c[k])}</span></button>`,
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
    let shown = 0;
    let html = "";
    for (const g of this._groups) {
      const rows = g.rows.filter((r) => this._match(r));
      if (!rows.length) continue;
      let ok = 0, np = 0, no = 0;
      for (const r of g.rows) r.state === "ok" ? ok++ : r.state === "noprog" ? np++ : no++;
      const n = g.rows.length;
      const open = this._open.has(g.id) || (this._search && shown < MAX_ROWS);
      html += `<div class="cat ${open ? "open" : ""}" data-cat="${esc(g.id)}">
        <div class="cat-h"><span class="arrow">▶</span><span class="name">${esc(g.name)}</span>
          <span class="counts">${filtering ? `<span>${rows.length} von ${n}</span>` : `<span>${n}</span>`}
            <span class="c-ok">✓ ${ok}</span>${np ? `<span class="c-warn">○ ${np}</span>` : ""}<span class="c-bad">✗ ${no}</span></span>
          <span class="bar"><span class="ok" style="width:${(100 * ok) / n}%"></span><span class="warn" style="width:${(100 * np) / n}%"></span><span class="bad" style="width:${(100 * no) / n}%"></span></span>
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
    if (shown >= MAX_ROWS) html += `<div class="empty">Nur die ersten ${MAX_ROWS} Kanäle angezeigt – Suche oder Filter verfeinern.</div>`;
    el.innerHTML = html || `<div class="empty">Keine Kanäle für diesen Filter.</div>`;
  }

  _rowHtml(r) {
    const nSrc = r.e.m.length;
    const alts = r.e.m.reduce((a, m) => a + (m[3] || 0), 0);
    const tags = [
      nSrc > 1 ? `<span class="tag multi">${nSrc} Quellen</span>` : "",
      alts ? `<span class="tag multi" title="Weitere passende IDs in derselben Quelle">+${alts} Alternativen</span>` : "",
    ].join("");
    const state = r.state === "ok" ? "" : r.state === "noprog" ? `<span class="c-warn">keine Programme</span>` : `<span class="c-bad">kein Treffer</span>`;
    let html = `<div class="row" data-i="${r.i}">
      <span class="dot ${r.state === "none" ? "" : r.state}"></span>
      <span title="${esc(r.name)}">${esc(r.name)}${tags}</span>
      <span class="c-epg muted small" title="EPG-ID vom Anbieter">${esc(r.epg || "–")}</span>
      <span class="c-src small" title="${esc(r.srcText)}">${r.matched ? esc(r.srcText) : state}</span>
      <span class="num small" style="text-align:right">${r.matched ? (r.prog ? `${fmt(r.prog)} Progr.` : state) : ""}</span>`;
    if (this._detail.has(r.i)) html += `<div class="detail">${this._detailHtml(r)}</div>`;
    return html + `</div>`;
  }

  _detailHtml(r) {
    const names = this._report.source_names || [];
    const info = `<div class="small muted">Stream-ID ${esc(r.sid)} · EPG-ID Anbieter: <code>${esc(r.epg || "–")}</code> · Ausgabe-ID im EPG: <code>${esc(r.out)}</code></div>`;
    if (!r.e.m.length) {
      return `${info}<div style="margin-top:6px">In keiner Quelle gefunden. Manuell zuordnen: Dienst <code>xtream_epg.set_override</code>
        mit <code>provider_key</code> = <code>${esc(r.epg || r.name)}</code> und <code>source_channel_id</code> = ID aus einer Quelle.</div>`;
    }
    const rows = r.e.m
      .map((m, k) => {
        const prog = (r.e.p || {})[m[0]] || 0;
        const alt = m[4] && m[4].length ? `${m[4].map((a) => `<code>${esc(a)}</code>`).join(", ")}${m[3] > m[4].length ? ` (+${m[3] - m[4].length})` : ""}` : "–";
        return `<tr><td>${k === 0 ? "Primär" : "Lückenfüller"}</td><td>${esc(names[m[0]] ?? "#" + m[0])}</td>
          <td><code>${esc(m[1])}</code></td><td>${esc(METHOD[m[2]] || m[2])}</td><td class="num">${fmt(prog)}</td><td>${alt}</td></tr>`;
      })
      .join("");
    return `${info}<table style="margin-top:6px"><thead><tr><th>Rolle</th><th>Quelle</th><th>Kanal-ID in Quelle</th><th>Methode</th>
      <th class="num">Programme</th><th>Alternativen (gleiche Quelle)</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  // ---------- Aktionen ----------
  async _refresh() {
    const btn = this.shadowRoot.getElementById("refresh");
    btn.disabled = true;
    try {
      await this._hass.callWS({ type: "xtream_epg/refresh", entry_id: this._entryId });
    } catch (e) {
      btn.disabled = false;
      alert(`Aktualisierung fehlgeschlagen: ${e.message || e}`);
    }
  }

  async _copy(text, btn) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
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

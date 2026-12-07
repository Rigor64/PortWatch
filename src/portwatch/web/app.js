"use strict";

// il token arriva nel frammento dell'indirizzo; sessionStorage copre chi lo perde navigando
const token = new URLSearchParams(location.hash.slice(1)).get("t") || sessionStorage.getItem("token") || "";
sessionStorage.setItem("token", token);

const $ = (id) => document.getElementById(id);
const STATE_EVERY = 3000;
const SECURITY_EVERY = 60000;

let state = null;
let security = null;
let securityAt = 0;
let securityLoading = false;
let stateError = "";
let securityError = "";
let busy = false;
let off = false;  // PortWatch spento da questa pagina
const openDetails = new Set();

/* Costruzione del DOM: i testi passano sempre come nodi di testo, mai come HTML. */
function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (value !== false && value != null && value !== "") el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
  return el;
}

const badge = (text, kind = "", title = "") => h("span", { class: `badge ${kind}`, title }, text);
const empty = (text) => h("p", { class: "muted" }, text);

const query = () => $("search").value.trim().toLowerCase();

function matches(...values) {
  return !query() || values.join(" ").toLowerCase().includes(query());
}

function table(columns, rows, none) {
  if (!rows.length) return empty(none);
  return h("div", { class: "table" }, h("table", null,
    h("thead", null, h("tr", null, columns.map((c) => h("th", null, c)))),
    h("tbody", null, rows.map((cells) => h("tr", null, cells.map(
      (c) => (c instanceof HTMLTableCellElement ? c : h("td", null, c))))))));
}

/* Tabella con titolo; durante una ricerca le parti senza risultati spariscono. */
function block(title, columns, rows, none) {
  if (query() && !rows.length) return null;
  return [title && h("h2", null, title), table(columns, rows, none)];
}

// ogni vista ritorna il contenuto e il numero di risultati che corrispondono alla ricerca
const result = (hits, ...nodes) => ({ hits, nodes });

const tight = (...content) => h("td", { class: "tight" }, ...content);

function address(ip, port) {
  return ip.includes(":") ? `[${ip}]:${port}` : `${ip}:${port}`;
}

/* ------------------------------------------------------------------ servizi */

function memory(bytes) {
  const mb = bytes / 1048576;
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
}

function uptime(started) {
  if (!started) return "";
  const s = Math.max(0, state.now - started);
  if (s < 60) return "da meno di un minuto";
  if (s < 3600) return `da ${Math.floor(s / 60)} min`;
  if (s < 86400) return `da ${Math.floor(s / 3600)} h`;
  return `da ${Math.floor(s / 86400)} g`;
}

const STATUS = { running: ["attivo", "dot good"], paused: ["in pausa", "warn"], mixed: ["parzialmente in pausa", "warn"] };

/* Icone delle azioni (SVG 24×24): `fill` per le forme piene, altrimenti solo il tratto. */
const ICONS = {
  pause: { d: "M9 6v12M15 6v12" },
  resume: { d: "M8.5 6.5v11l9-5.5z", fill: true },
  restart: { d: "M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4.5H15" },
  kill: { d: "M7 7l10 10M17 7L7 17" },
};

function icon({ d, fill }) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const path = document.createElementNS(ns, "path");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24", "aria-hidden": "true", fill: fill ? "currentColor" : "none", stroke: "currentColor",
    "stroke-width": "2.6", "stroke-linecap": "round", "stroke-linejoin": "round",
  })) svg.setAttribute(k, v);
  path.setAttribute("d", d);
  svg.append(path);
  return svg;
}

function actionButton(service, action, label, question) {
  return h("button", {
    type: "button",
    class: `act ${action}`,
    title: label,
    "aria-label": label,
    disabled: busy,
    onclick: () => {
      if (!question || window.confirm(`${question}\n\n${service.title}`)) act(action, service.id);
    },
  }, icon(ICONS[action]));
}

function serviceRow(s, folder) {
  const [label, kind] = STATUS[s.status] || [s.status, ""];
  const actions = s.readonly ? badge("sola lettura", "", s.readonly) : [
    s.status !== "paused" && actionButton(s, "pause", "Pausa"),
    s.status !== "running" && actionButton(s, "resume", "Riprendi"),
    s.can_restart && actionButton(s, "restart", "Riavvia", "Riavviare questo servizio?"),
    actionButton(s, "kill", "Chiudi", "Chiudere questo servizio e tutti i suoi processi?"),
  ];
  const details = h("details", {
    open: openDetails.has(s.id),
    ontoggle: (e) => (e.target.open ? openDetails.add(s.id) : openDetails.delete(s.id)),
  },
    h("summary", null, `${s.procs.length} ${s.procs.length === 1 ? "processo" : "processi"}`,
      s.cwd !== folder && ` · ${s.cwd}`),
    s.procs.map((p) => h("div", { class: "proc mono", style: `padding-left:${p.depth * 18}px` },
      `${p.pid}  ${p.cmd}${p.ports.length ? `  → ${p.ports.join(", ")}` : ""}`)));
  return h("div", { class: "service" },
    h("div", { class: "row" },
      s.ports.map((p) => badge(`:${p.port}`, "port", p.addrs.join(", "))),
      h("span", { class: "title mono", title: s.title }, s.title),
      badge(label, kind),
      s.via_vscode && !s.internal && badge("VS Code"),
      h("span", { class: "muted stats" }, [`CPU ${s.cpu}%`, memory(s.rss), uptime(s.started)].filter(Boolean).join(" · ")),
      h("span", { class: "actions" }, actions)),
    details);
}

function serviceGroups(groups, none) {
  const cards = [];
  let hits = 0;
  for (const g of groups) {
    const services = g.services.filter((s) => matches(
      g.name, g.folder, s.title, s.cwd, s.pid, s.ports.map((p) => p.port).join(" ")));
    if (!services.length) continue;
    hits += services.length;
    cards.push(h("section", { class: "card" },
      h("div", { class: "head" },
        h("h3", null, g.name),
        g.open_in_vscode && badge("aperta in VS Code", "good"),
        h("span", { class: "muted mono" }, g.folder)),
      services.map((s) => serviceRow(s, g.folder))));
  }
  return result(hits, cards.length ? cards : !query() && empty(none));
}

function projectsView() {
  const services = serviceGroups(state.groups, "Nessun servizio di progetto in ascolto.");
  const idle = state.idle.filter((f) => matches(f));
  return result(services.hits + (query() ? idle.length : 0),
    services.nodes,
    idle.length > 0 && h("h2", null, "Cartelle aperte senza servizi"),
    idle.length > 0 && h("ul", { class: "card folders muted mono" }, idle.map((f) => h("li", null, f))));
}

const appsView = () => serviceGroups(state.apps, "Nessuna applicazione o servizio di sistema in ascolto.");

/* ------------------------------------------------------------- porte e rete */

// il riquadro colorato è riservato a ciò che richiede attenzione; il resto ha solo un pallino
const SCOPE = { local: ["solo locale", "dot good"], iface: ["una interfaccia", "dot warn"], all: ["esposta in rete", "bad"] };
const WHERE = { local: ["questo computer", "dot good"], lan: ["rete locale", "dot warn"], internet: ["internet", "dot info"] };

function portsView() {
  const rows = state.ports
    .filter((p) => matches(p.proto, p.port, p.service, p.process, p.pid, p.user, p.addrs.join(" "), SCOPE[p.scope][0]))
    .map((p) => [
      tight(`${p.proto} ${p.port}`), p.service, tight(badge(...SCOPE[p.scope])),
      h("span", { class: "mono" }, p.addrs.join(", ")), p.process || "—", tight(p.pid ?? "—"), tight(p.user),
    ]);
  return result(rows.length, block(null,
    ["Porta", "Servizio noto", "Accesso", "Indirizzi", "Processo", "PID", "Utente"], rows,
    "Nessuna porta aperta."));
}

function connectionsView() {
  const rows = state.connections
    .filter((c) => matches(c.proto, c.process, c.pid, c.laddr, c.lport, c.raddr, c.rport, c.service, c.status,
      (WHERE[c.where] || [""])[0]))
    .map((c) => [
      c.process || "—", tight(c.pid ?? "—"), tight(badge(...(WHERE[c.where] || ["?"]))),
      h("span", { class: "mono" }, address(c.raddr, c.rport)),
      h("span", { class: "mono" }, address(c.laddr, c.lport)),
      c.service, tight(`${c.proto} ${c.status}`),
    ]);
  return result(rows.length, block(null,
    ["Processo", "PID", "Dove", "Remoto", "Locale", "Servizio noto", "Stato"], rows,
    "Nessuna connessione attiva."));
}

const FIREWALL = { on: ["attivo", "good"], off: ["disattivato", "bad"], partial: ["attivo in parte", "warn"], unknown: ["stato sconosciuto", "warn"] };

function firewallView() {
  const fw = security.firewall;
  const tools = fw.tools.filter((t) => matches(t.name, t.detail, FIREWALL[t.state][0]));
  const rules = fw.rules.filter((r) => matches(r.name, r.detail, r.program, r.ports, r.protocol, r.profiles,
    r.direction === "in" ? "entrata" : "uscita", r.action === "allow" ? "consenti" : "blocca"));
  // dell'output grezzo, durante una ricerca, restano solo le righe corrispondenti
  const raw = fw.raw
    .map((r) => ({ title: r.title, lines: r.text.split("\n").filter((line) => matches(line)) }))
    .filter((r) => r.lines.length);
  const found = query() ? raw.reduce((n, r) => n + r.lines.length, 0) : 0;
  return result(tools.length + rules.length + found,
    !query() && h("p", null, "Stato complessivo: ", badge(...FIREWALL[fw.overall])),
    !query() && fw.notes.map((n) => h("div", { class: "alert" }, n)),
    block("Profili e strumenti", ["Nome", "Stato", "In uso", "Dettaglio"], tools.map((t) => [
      t.name, tight(badge(...FIREWALL[t.state])), t.active ? "sì" : "no", t.detail,
    ]), "Nessun firewall rilevato."),
    fw.rules.length > 0 && block(`Regole attive (${rules.length} di ${fw.rules.length})`,
      ["Nome", "Direzione", "Azione", "Protocollo", "Porte", "Programma", "Reti"], rules.map((r) => [
        h("span", { title: r.detail }, r.name), r.direction === "in" ? "entrata" : "uscita",
        tight(badge(...(r.action === "allow" ? ["consenti", "dot good"] : ["blocca", "bad"]))),
        r.protocol, r.ports, h("span", { class: "mono path" }, r.program), r.profiles,
      ]), "Nessuna regola."),
    raw.map((r) => [h("h2", null, r.title), h("pre", null, r.lines.join("\n"))]));
}

function interfacesView() {
  const rows = security.interfaces
    .filter((i) => matches(i.name, i.kind, i.addrs.join(" "), i.up ? "attiva" : "spenta"))
    .map((i) => [
      i.name, i.kind, tight(i.up ? badge("attiva", "dot good") : badge("spenta", "dot")),
      h("span", { class: "mono" }, i.addrs.join(", ")),
    ]);
  return result(rows.length, block(null, ["Nome", "Tipo", "Stato", "Indirizzi"], rows,
    "Nessuna interfaccia rilevata."));
}

/* ------------------------------------------------------------ impostazioni */

const THEMES = [["light", "Chiaro"], ["dark", "Scuro"], ["auto", "Automatico", "segue il sistema"]];

function choices(name, options, value, onpick) {
  return h("div", { class: "choices" }, options.map(([id, label, hint]) =>
    h("label", { class: "choice" },
      h("input", { type: "radio", name, value: id, checked: id === value, onchange: () => onpick(id) }),
      h("span", null, label, hint && h("small", null, ` · ${hint}`)))));
}

const gigabytes = (bytes) => `${Math.round(bytes / 1073741824)} GB`;

/* Riquadro "Questo computer": si riempie quando arrivano i dati e si aggiorna a ogni lettura,
   ma solo se qualcosa è cambiato (per esempio il tempo di accensione). */
function fillMachine(box) {
  if (!state) {
    box.replaceChildren(h("dd", { class: "muted" }, "Lettura in corso…"));
    return;
  }
  const m = state.machine;
  const facts = [
    ["Nome", state.host],
    ["Modello", m.model],
    ["Sistema", m.os, [m.os_detail, m.arch].filter(Boolean).join(" · ")],
    ["Processore", m.cpu, m.cores ? `${m.cores} core, ${m.threads} thread` : ""],
    ["Memoria", m.memory ? gigabytes(m.memory) : ""],
    ["Acceso", m.boot ? uptime(m.boot) : ""],
    ["Utente", state.user.name, state.user.role],
  ].filter(([, value]) => value);
  const key = JSON.stringify(facts);
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren(...facts.flatMap(([name, value, detail]) => [
    h("dt", null, name),
    h("dd", null, value, detail && h("small", null, detail)),
  ]));
}

const START = [["user", "Utente standard"], ["admin", "Amministratore", "chiede la password o una conferma"]];

async function setStart(id) {
  try {
    const result = await api("/api/settings", { start_as_admin: id === "admin" });
    if (!result.ok) throw new Error(result.error);
    toast("Salvato: vale dal prossimo avvio. Spegni PortWatch e riaprilo.");
  } catch (e) {
    toast(e.message, true);
    delete $("start")?.dataset.key;  // la scelta torna a quella salvata
  }
  await loadState();
}

function fillStart(box) {
  const key = state ? String(state.start_as_admin) : "";
  if (!state || box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren(choices("start", START, state.start_as_admin ? "admin" : "user", setStart));
}

/* Aggiornamenti: `update` conserva l'esito dell'ultimo controllo mentre si cambia tab. */
let update = { text: "Il controllo contatta GitHub solo quando premi il pulsante." };

function fillUpdate(box) {
  const ready = update.available && !update.blocked;
  box.replaceChildren(
    h("p", { class: "muted", role: "status" }, update.text),
    h("button", { type: "button", disabled: update.running || busy, onclick: ready ? installUpdate : checkUpdate },
      ready ? `Installa la ${update.latest} e riavvia` : "Cerca aggiornamenti"));
}

function setUpdate(value) {
  update = value;
  if ($("update")) fillUpdate($("update"));
}

async function checkUpdate() {
  setUpdate({ text: "Controllo in corso…", running: true });
  try {
    const found = await api("/api/update", { step: "check" });
    if (!found.ok) throw new Error(found.error);
    let text = "PortWatch è aggiornato.";
    if (found.available) text = `È disponibile la versione ${found.latest}. ${found.blocked}`;
    setUpdate({ ...found, text });
  } catch (e) {
    setUpdate({ text: e.message });
  }
}

async function installUpdate() {
  if (!window.confirm(`Installare PortWatch ${update.latest}?\n\nPortWatch si riavvia; i tuoi servizi e le impostazioni restano come sono.`)) return;
  setUpdate({ text: "Scaricamento e installazione in corso: non spegnere PortWatch…", running: true });
  busy = true;
  renderStatus();
  try {
    const done = await api("/api/update", { step: "install" });
    if (!done.ok) throw new Error(done.error);
    showOff("PortWatch è aggiornato", {
      browser: "Si riapre in una nuova scheda: puoi chiudere questa.",
      password: "Inserisci di nuovo la password per riaprirlo come amministratore, in una nuova scheda.",
      terminal: "È già ripartito: il nuovo indirizzo è nel terminale.",
    }[done.reopen]);
  } catch (e) {
    busy = false;
    setUpdate({ text: e.message });
    renderStatus();
  }
}

// ogni gruppo di impostazioni è un riquadro; le prossime (per esempio la lingua) vanno qui
function settingsView() {
  const machine = h("dl", { id: "machine", class: "facts" });
  fillMachine(machine);
  const start = h("div", { id: "start" });
  fillStart(start);
  const updater = h("div", { id: "update" });
  fillUpdate(updater);
  return result(0,
    h("section", { class: "card" },
      h("div", { class: "head" }, h("h3", null, "Aspetto")),
      h("fieldset", { class: "setting" },
        h("legend", null, "Tema"),
        h("p", { class: "muted" }, "La scelta resta salvata in questo browser."),
        choices("theme", THEMES, theme.get(), theme.set))),
    h("section", { class: "card" },
      h("div", { class: "head" }, h("h3", null, "Avvio")),
      h("fieldset", { class: "setting" },
        h("legend", null, "Apri PortWatch come"),
        h("p", { class: "muted" }, "Come amministratore vedi i processi di tutti gli utenti e le regole complete del firewall. "
          + "Se i permessi non vengono concessi, si apre come utente standard."),
        start)),
    h("section", { class: "card" },
      h("div", { class: "head" }, h("h3", null, "Aggiornamenti")),
      h("fieldset", { class: "setting" },
        h("legend", null, "Versione installata: ", h("span", { id: "version" }, state ? state.version : "…")),
        updater)),
    h("section", { class: "card" },
      h("div", { class: "head" }, h("h3", null, "Questo computer")),
      machine));
}

/* --------------------------------------------------------------------- tab */

const count = (groups) => groups.reduce((n, g) => n + g.services.length, 0);

const TABS = [
  { id: "projects", label: "Progetti", view: projectsView, count: () => count(state.groups) },
  { id: "apps", label: "Applicazioni e sistema", view: appsView, count: () => count(state.apps) },
  { id: "ports", label: "Porte", view: portsView, count: () => state.ports.length },
  { id: "connections", label: "Connessioni", view: connectionsView, count: () => state.connections.length },
  { id: "firewall", label: "Firewall", view: firewallView, security: true },
  { id: "interfaces", label: "Interfacce", view: interfacesView, security: true },
];

// le impostazioni si aprono dall'ingranaggio, non dalla barra delle tab, e non dipendono dai dati
const SETTINGS = { id: "settings", label: "Impostazioni", view: settingsView, local: true };

let current = [...TABS, SETTINGS].find((t) => t.id === sessionStorage.getItem("tab")) || TABS[0];
let lastTab = current.local ? TABS[0] : current;  // dove torna un secondo clic sull'ingranaggio

const dataFor = (tab) => (tab.local || (tab.security ? security : state));
const flatten = (nodes) => [nodes].flat(Infinity).filter(Boolean);

function renderTabs(found = {}) {
  const focused = document.activeElement?.dataset?.tab;
  $("tabs").replaceChildren(...TABS.map((t) => {
    let total = "";
    if (query()) total = t.id in found ? found[t.id] : "…";
    else if (state && t.count) total = t.count();
    return h("button", {
      type: "button",
      role: "tab",
      "data-tab": t.id,
      "aria-selected": String(!query() && t === current),
      disabled: Boolean(query()) && !found[t.id],
      onclick: () => select(t),
    }, t.label, total !== "" && h("span", { class: "count" }, String(total)));
  }));
  if (focused) $("tabs").querySelector(`[data-tab="${focused}"]`)?.focus({ preventScroll: true });
  $("settings").setAttribute("aria-pressed", String(!query() && current === SETTINGS));
}

/* Senza ricerca mostra la tab scelta; con una ricerca, i risultati di tutte le tab.
   `only` limita il ridisegno alle sezioni di sicurezza (true) o di stato (false): ridisegnare
   quelle non cambiate farebbe perdere selezione e posizione. */
const found = {};

function renderView(only) {
  if (off) return;
  const view = $("view");
  if (!query()) {
    renderTabs();
    // una vista senza dati non si ridisegna a ogni lettura: si perderebbe la scelta in corso
    if (only !== undefined && (current.local || Boolean(current.security) !== only)) return;
    const error = current.security ? securityError : stateError;
    const content = dataFor(current) ? current.view().nodes
      : empty(error ? "Dati non disponibili." : "Lettura in corso…");
    view.dataset.mode = "tab";
    view.replaceChildren(...flatten(content));
    return;
  }
  if (view.dataset.mode !== "search") {
    view.dataset.mode = "search";
    view.replaceChildren(
      h("p", { id: "pending", class: "muted" }),
      ...TABS.map((t) => h("section", { id: `results-${t.id}` })));
    only = undefined;
  }
  for (const t of TABS) {
    if (only !== undefined && Boolean(t.security) !== only) continue;
    const box = $(`results-${t.id}`);
    if (!dataFor(t)) {
      delete found[t.id];
      box.replaceChildren();
      continue;
    }
    const { hits, nodes } = t.view();
    found[t.id] = hits;
    box.replaceChildren(...(hits ? flatten([h("h2", { class: "section" }, `${t.label} (${hits})`), nodes]) : []));
  }
  const waiting = TABS.some((t) => !(t.id in found));
  const total = Object.values(found).reduce((a, b) => a + b, 0);
  let note = "";
  if (waiting) note = securityError || stateError ? "Alcuni dati non sono disponibili." : "Lettura in corso…";
  else if (!total) note = "Nessun risultato.";
  $("pending").textContent = note;
  $("pending").hidden = !note;
  renderTabs(found);
}

function renderHost() {
  $("host-name").textContent = state.host;
  $("host").hidden = false;
  $("user-name").textContent = `${state.user.name} · ${state.user.role}`;
  $("user").title = state.user.elevated
    ? "PortWatch è aperto con privilegi di amministratore"
    : "PortWatch è aperto con i permessi di un utente standard";
  $("user").classList.toggle("elevated", state.user.elevated);
  $("user").hidden = false;
  if ($("machine")) fillMachine($("machine"));  // aggiorna i riquadri se le impostazioni sono aperte
  if ($("start")) fillStart($("start"));
  if ($("version")) $("version").textContent = state.version;
}

function renderStatus() {
  if (off) return;
  $("power").disabled = busy;  // spegnere a metà di un riavvio lascerebbe il servizio chiuso
  const messages = [];
  const withSecurity = Boolean(current.security || query());
  const error = (withSecurity && securityError) || stateError;
  if (error) messages.push(error);
  if (state?.partial) messages.push("Vista parziale: senza privilegi elevati alcuni processi non sono identificabili.");
  $("alert").textContent = messages.join(" ");
  $("alert").hidden = !messages.length;
  if (!state) return;
  renderHost();
  const at = (current.security && !query() && security ? security : state).now;
  $("updated").textContent = `Aggiornato alle ${new Date(at * 1000).toLocaleTimeString("it-IT")}`;
}

function render() {
  renderStatus();
  renderView();
}

function loadSecurityIfStale() {
  if (Date.now() - securityAt > SECURITY_EVERY) loadSecurity();
}

function select(tab) {
  current = tab;
  if (!tab.local) lastTab = tab;
  sessionStorage.setItem("tab", tab.id);
  if (query()) {
    $(`results-${tab.id}`).scrollIntoView({ behavior: "smooth" });
    return;
  }
  render();
  if (tab.security) loadSecurityIfStale();
}

function search() {
  render();
  if (query()) loadSecurityIfStale();
}

/* --------------------------------------------------------------------- API */

async function api(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: { "X-Token": token },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("PortWatch non risponde: è ancora in esecuzione?");
  }
  if (response.status === 403) {
    throw new Error("Accesso negato: avvia di nuovo PortWatch per riaprire la pagina.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Errore ${response.status}`);
  return data;
}

async function loadState() {
  try {
    state = await api("/api/state");
    stateError = "";
  } catch (e) {
    stateError = e.message;
  }
  renderStatus();
  renderView(false);
}

async function loadSecurity(fresh = false) {
  if (securityLoading) return;
  securityLoading = true;
  $("refresh").disabled = true;
  try {
    security = await api(`/api/security${fresh ? "?fresh=1" : ""}`);
    securityAt = Date.now();
    securityError = "";
  } catch (e) {
    securityError = e.message;
  }
  securityLoading = false;
  $("refresh").disabled = false;
  renderStatus();
  renderView(true);
}

function toast(text, failed) {
  const el = $("toast");
  el.textContent = text;
  el.className = failed ? "bad" : "";
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, failed ? 10000 : 6000);
}

async function act(action, id) {
  busy = true;
  renderStatus();
  renderView();
  try {
    const result = await api("/api/action", { action, id });
    toast(result.ok ? result.msg : result.error, !result.ok);
  } catch (e) {
    toast(e.message, true);
  }
  busy = false;
  await loadState();
}

async function powerOff() {
  if (!window.confirm("Spegnere PortWatch?\n\nI tuoi servizi restano come sono, anche quelli in pausa.")) return;
  try {
    await api("/api/shutdown", {});
  } catch (e) {
    toast(e.message, true);
    return;
  }
  showOff("PortWatch è spento", "Puoi chiudere questa scheda. Per usarlo ancora, avvialo di nuovo.");
}

function showOff(title, text) {
  off = true;
  for (const id of ["host", "user", "updated", "settings", "power", "toolbar", "tabs", "alert", "toast"]) $(id).hidden = true;
  $("view").replaceChildren(h("section", { class: "card" },
    h("div", { class: "head" }, h("h3", null, title)),
    h("div", { class: "service" }, text)));
}

async function poll() {
  if (off) return;
  if (!document.hidden && !busy) await loadState();
  setTimeout(poll, STATE_EVERY);
}

$("search").addEventListener("input", search);
$("settings").addEventListener("click", () => {
  if (current === SETTINGS && !query()) return select(lastTab);
  $("search").value = "";  // le impostazioni non fanno parte dei risultati di ricerca
  return select(SETTINGS);
});
$("power").addEventListener("click", powerOff);
$("refresh").addEventListener("click", () => {
  if (current.security || query()) loadSecurity(true);
  if (!current.security || query()) loadState();
});

render();
poll();
if (current.security || query()) loadSecurity();

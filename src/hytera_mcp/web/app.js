// SPDX-License-Identifier: GPL-3.0-or-later
// The dashboard (decisions 0007, 0008; layout of the design study 2026-12-20). Tabs, in working order:
//   Channels    own channels | from repeaters (public repeater lists and your corrections over them)
//   Zones       which zone goes to which radio (all radios by default, an exception per radio)
//   Scan lists  one per zone, plus your own
//   Contacts    talkgroups and private calls; a radio gets the ones its channels use, plus "every radio"
//   Radios      settings on levels (all radios > family > model > this radio); read a radio; write to it
//               (the write view, "program", opens from the radio page and from the strip; it is not a tab)
//   Backup / restore  per radio its versions: save a copy, put one back
// Everything that opens can be closed again: click it again, its ✕ / Close button, or Escape.
"use strict";
const TOKEN = document.querySelector("meta[name=token]").content;
const NL = (navigator.language || "").toLowerCase().startsWith("nl");
const T = {
  tab_radios: ["Radios", "Radio's"], tab_repeaters: ["Repeaters", "Repeaters"], tab_own: ["Own channels", "Eigen kanalen"],
  tab_program: ["Program", "Programmeren"], tab_channels: ["Channels", "Channels"], tab_zones: ["Zones", "Zones"],
  tab_scan: ["Scan lists", "Scan lists"], tab_contacts: ["Contacts", "Contacts"], tab_backup: ["Backup / restore", "Backup / restore"],
  radios: ["Your radios", "Je radio's"], new_radio: ["New radio", "Nieuwe radio"],
  "up-to-date": ["Up to date", "Up-to-date"], changes: ["%n changes ready", "%n wijzigingen klaar"], change1: ["1 change ready", "1 wijziging klaar"],
  "changed-outside": ["Changed outside the dashboard", "Gewijzigd buiten het dashboard"],
  "firmware-changed": ["Firmware changed: writing closed", "Firmware gewijzigd: schrijven dicht"],
  offline: ["Not connected", "Niet aangesloten"], "not-read": ["Connected, not read yet", "Aangesloten, nog niet gelezen"],
  "read-only": ["Read only (no driver yet)", "Alleen lezen (nog geen driver)"], error: ["Error", "Fout"],
  hold_write: ["Hold to write", "Houd vast om te schrijven"], hold_undo: ["Hold to put it back", "Houd vast om terug te zetten"],
  hold_all: ["Hold to write all radios", "Houd vast: schrijf alle radio's"],
  show_diff: ["Show what changes", "Toon wat verandert"], undo_write: ["Undo the last write", "Laatste schrijven ongedaan maken"],
  put_back: ["Put back as in the dashboard", "Zet terug zoals in het dashboard"],
  channels: ["Channels", "Kanalen"], zones: ["Zones", "Zones"], talkgroups: ["Talkgroups", "Gespreksgroepen"],
  keys: ["Keys", "Toetsen"], sound: ["Sound", "Geluid"], more: ["More settings", "Meer instellingen"],
  add: ["+ add", "+ toevoegen"], save: ["Save", "Bewaar"], cancel: ["Cancel", "Annuleer"], close: ["Close", "Sluit"],
  del: ["Delete", "Verwijder"], all: ["all radios", "alle radio's"], here: ["only this radio", "alleen deze radio"],
  undo: ["Undo", "Ongedaan maken"], saved: ["Saved", "Bewaard"], name: ["Name", "Naam"], mode: ["Mode", "Mode"],
  rx: ["RX MHz", "RX MHz"], tx: ["TX MHz", "TX MHz"], cc: ["Colour code", "Kleurcode"], ts: ["Timeslot", "Tijdslot"],
  contact: ["Talkgroup", "Gespreksgroep"], tone: ["CTCSS tone", "CTCSS-toon"], scan: ["scan list = this zone", "scanlijst = deze zone"],
  roam: ["roam over this zone", "roamen over deze zone"], members: ["Channels in this zone", "Kanalen in deze zone"],
  adv: ["More: power, time-out, admit", "Meer: vermogen, time-out, toelating"], power: ["Power", "Vermogen"],
  tot: ["Time-out s", "Time-out s"], admit: ["TX admit", "Toelating zenden"], rx_only: ["receive only", "alleen ontvangen"],
  high: ["high", "hoog"], low: ["low", "laag"],
  call_type: ["Type", "Type"], group: ["group", "groep"], private: ["private", "privé"], "all-call": ["all call", "iedereen"],
  dmr_id: ["Number (ID)", "Nummer (ID)"], used: ["used by %n channels", "gebruikt door %n kanalen"], new_tg: ["+ new talkgroup", "+ nieuwe gespreksgroep"],
  writing: ["Writing… keep the radio connected", "Schrijven… laat de radio aangesloten"],
  done: ["Written and checked", "Geschreven en gecontroleerd"], failed: ["Write failed", "Schrijven mislukt"],
  nothing: ["Nothing to write", "Niets te schrijven"], stale: ["Changed since: look again", "Intussen gewijzigd: kijk opnieuw"],
  updated: ["Changed elsewhere: shown when you close this form", "Elders gewijzigd: getoond zodra je dit formulier sluit"],
  read: ["Read the radio", "Lees de radio"], read_again: ["Read again", "Opnieuw lezen"],
  cable: ["Cable", "Kabel"], cable_what: ["A programming cable: read it to see which radio is on it.", "Een programmeerkabel: lees hem om te zien welke radio eraan hangt."],
  read_cable: ["Read the radio on the cable", "Lees de radio aan de kabel"], help: ["What to check", "Wat te controleren"], accept_fw: ["Check the new firmware", "Controleer de nieuwe firmware"],
  adopt: ["Add this radio", "Voeg deze radio toe"], fingerprint: ["Copy fingerprint for an issue", "Kopieer vingerafdruk voor een issue"],
  known: ["A model mcp-cps knows.", "Een model dat mcp-cps kent."], related: ["Same family, a different layout: read only.", "Zelfde familie, andere indeling: alleen lezen."],
  unknown: ["Not a model mcp-cps knows yet.", "Nog geen model dat mcp-cps kent."], unread: ["Read it first.", "Lees hem eerst."],
  radio_name: ["Name for this radio", "Naam voor deze radio"], near: ["Near (locator or lat,lon)", "In de buurt van (locator of lat,lon)"],
  radius: ["Radius km", "Straal km"], search: ["Search", "Zoek"], add_rpt: ["Add to the list", "Voeg toe aan de lijst"],
  zone_opt: ["in zone", "in zone"], fits: ["in band on", "in de band van"], list: ["List", "Lijst"],
  choose: ["choose", "kies"], restore: ["Hold to put this version back", "Houd vast om deze versie terug te zetten"],
  left_out: ["Not written to this radio", "Niet naar deze radio geschreven"], na: ["Not applicable on this model", "Niet van toepassing op dit model"],
  only_hytera: ["Writing works for the Hytera HP785/HM785.", "Schrijven werkt voor de Hytera HP785/HM785."],
  issues: ["Problems", "Problemen"], open_it: ["Open", "Open"], source: ["Sources", "Bronnen"],
  find_setting: ["Search settings", "Zoek een instelling"], keep_open: ["Keep open", "Open houden"],
  keep_open_tip: ["Opens this page again if you close it by accident", "Opent deze pagina opnieuw als je ze per ongeluk sluit"],
  reopened: ["Opened again because “keep open” is on.", "Opnieuw geopend omdat “open houden” aan staat."], turn_off: ["Turn off", "Zet uit"],
  keep_off: ["“Keep open” turned itself off: %n", "“Open houden” zette zichzelf uit: %n"],
  radio_menu: ["Radio…", "Radio…"], rename: ["Rename", "Hernoem"], forget: ["Forget this radio", "Vergeet deze radio"],
  forget_tip: ["Its file goes to the history; its backups stay.", "Het bestand gaat naar de geschiedenis; de back-ups blijven."],
  new_name: ["New name", "Nieuwe naam"], no_radios: ["No radios yet: connect one, it shows here.", "Nog geen radio's: sluit er een aan, hij verschijnt hier."],
  // levels (0008)
  levels: ["Settings for", "Instellingen voor"], all_radios: ["All radios", "Alle toestellen"], groups: ["Groups", "Groepen"],
  models: ["Models", "Modellen"], devices: ["Radios", "Toestellen"], new_group: ["+ group", "+ groep"],
  applies: ["applies to %n", "geldt voor %n"], common: ["Common to every radio", "Gemeenschappelijk"],
  common_tip: ["Concepts every radio knows; each model maps them to its own field.", "Begrippen die elk toestel kent; elk model zet ze om naar zijn eigen veld."],
  not_set: ["— not set here", "— hier niet gezet"], as_radio: ["as on the radio", "zoals op de radio"],
  common_t: ["Common to all radios", "Gemeenschappelijk"], family_of: ["%n (all models)", "%n (alle modellen)"],
  model_of_t: ["Every %n", "Elke %n"], from_family: ["from: %n", "van: %n"],
  from_all: ["from: all", "van: alle"], from_group: ["from: group %n", "van: groep %n"], from_model: ["from: model", "van: model"],
  from_own: ["own", "eigen"], from_radio: ["as on the radio", "zoals op de radio"], from_layer: ["from: %n", "van: %n"],
  inherit: ["back to inherited", "terug naar overgeërfd"],
  shadowed: ["Saved. A more specific level keeps its own value on: %n", "Bewaard. Een specifieker niveau houdt zijn eigen waarde op: %n"], set_for: ["Set for:", "Zet voor:"],
  this_radio: ["this radio", "deze radio"], model_of: ["model %n", "model %n"], group_of: ["group %n", "groep %n"],
  raw_only_one: ["CPS settings are per model: pick a model or a radio.", "CPS-instellingen zijn per model: kies een model of een radio."],
  identity: ["This radio", "Dit toestel"], dmrid: ["DMR ID", "DMR-ID"], alias: ["Radio name", "Radionaam"],
  in_groups: ["In groups", "In groepen"], members_g: ["Radios in this group", "Radio's in deze groep"],
  delete_group: ["Hold to delete this group", "Houd vast om deze groep te verwijderen"], na_short: ["n/a", "n.v.t."],
  // program
  what_in: ["What goes into %n", "Wat gaat er in %n"], layers_fixed: ["Settings (Radios tab)", "Instellingen (tab Radio's)"],
  edit_set: ["Edit channels", "Bewerk kanalen"], more_set: ["Rename or delete…", "Hernoem of verwijder…"],
  delete_set: ["Hold to delete %n", "Houd vast om %n te verwijderen"],
  set_deleted: ["%n deleted (kept in .history)", "%n verwijderd (bewaard in .history)"],
  delete_set_why: ["Deleting takes it off every radio; the file is kept in .history.", "Verwijderen haalt het van elke radio; het bestand blijft bewaard in .history."],
  rep_lists: ["Repeater lists", "Repeaterlijsten"], own_sets: ["Own channels", "Eigen kanalen"], edit_in: ["edit", "bewerk"],
  on_radio_t: ["On the radio", "Op de radio"], versions: ["Versions (backups)", "Versies (back-ups)"],
  lvl_all: ["all radios", "alle toestellen"], lvl_model: ["model", "model"], lvl_own: ["this radio", "dit toestel"], lvl_group: ["group", "groep"],
  // repeaters / own
  public_lists: ["Repeater lists", "Repeaterlijsten"], corrections: ["Your repeaters and corrections", "Je eigen repeaters en correcties"],
  correction_of: ["correction of %n", "correctie van %n"], used_by: ["on: %n", "op: %n"], on_none: ["on no radio", "op geen radio"],
  regions: ["%n zones", "%n zones"], excluded: ["%n hidden", "%n verborgen"], to_program: ["Program", "Programmeren"],
  added_to: ["Added to %n: switch the list on per radio in Program", "Toegevoegd aan %n: zet de lijst per radio aan in Programmeren"],
  layer: ["Layer", "Laag"], for_: ["For", "Voor"], file: ["file %n", "bestand %n"], radios_n: ["%n radios", "%n radio's"],
};
const t = (k, n) => ((T[k] || [k, k])[NL ? 1 : 0]).replace("%n", n);
document.querySelectorAll("[data-t]").forEach(e => e.textContent = t(e.dataset.t));
if (NL) document.documentElement.lang = "nl";

const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const mhz = hz => hz ? (hz / 1e6).toFixed(5).replace(/0{1,3}$/, "") : "";
const PAGE = Math.random().toString(36).slice(2, 12);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; };

async function get(path) {
  const r = await fetch(path, {cache: "no-store"});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
async function post(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json", "X-Token": TOKEN}, body: JSON.stringify(body)});
  const j = await r.json().catch(() => ({error: r.statusText}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

let toastTimer;
function toast(msg, action) {
  const e = $("#toast");
  e.innerHTML = `<span>${esc(msg)}</span>` + (action ? `<button class="btn small">${esc(action.label)}</button>` : "") +
    `<button class="x" aria-label="${t("close")}">✕</button>`;
  e.hidden = false;
  if (action) e.querySelector(".btn").onclick = () => { e.hidden = true; action.run(); };
  e.querySelector(".x").onclick = () => e.hidden = true;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => e.hidden = true, action ? 8000 : 3500);
}
const fail = e => toast((NL ? "Fout: " : "Error: ") + e.message);

function btn(label, fn, cls = "") {
  const b = document.createElement("button");
  b.type = "button"; b.className = "btn small " + cls; b.textContent = label; b.onclick = fn;
  return b;
}
function closeX(fn) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "x"; b.textContent = "✕"; b.title = t("close"); b.setAttribute("aria-label", t("close")); b.onclick = fn;
  return b;
}

// ------------------------------------------------------------------ hold-to-confirm (1.5 s, released early = nothing)
function holdButton(label, onDone, cls = "") {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "hold " + cls;
  b.innerHTML = `<i class="fill"></i><span>${esc(label)}</span>`;
  let timer = null;
  const begin = () => {
    if (timer || b.disabled) return;
    b.classList.add("go");
    timer = setTimeout(() => { timer = null; b.classList.remove("go"); b.disabled = true; onDone(); }, 1500);
  };
  const cancel = () => { if (timer) { clearTimeout(timer); timer = null; } b.classList.remove("go"); };
  b.addEventListener("pointerdown", e => { e.preventDefault(); try { b.setPointerCapture(e.pointerId); } catch (_) { /* fine */ } begin(); });
  ["pointerup", "pointercancel", "lostpointercapture"].forEach(ev => b.addEventListener(ev, cancel));
  b.addEventListener("keydown", e => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); begin(); } });
  b.addEventListener("keyup", e => { if (e.key === " " || e.key === "Enter") cancel(); });
  b.addEventListener("blur", cancel);
  return b;
}

// ------------------------------------------------------------------ state
const S = {tab: "radios", state: null, hier: null, level: null, L: null, radio: null, prog: null, own: null, lists: null,
  open: null, staged: null, job: null, reps: null, sel: null, version: null, pendingUpdate: false, query: "", groups: {},
  restoreOpen: null, keep: null, menu: false, versions: null};

async function refresh() {
  try {
    S.version = (await get("/api/version")).version;
    S.pendingUpdate = false;
    S.state = await get("/api/state");
    S.hier = await get("/api/hierarchy");
    const rs = S.state.radios;
    if (!rs.some(r => r.radio === S.radio)) S.radio = (rs.find(r => r.status !== "offline") || rs[0] || {}).radio || null;
    if (!S.level || !levelExists(S.level)) S.level = S.radio ? "radio:" + S.radio : "all";
    if (S.tab === "radios") S.L = await get("/api/level?l=" + encodeURIComponent(S.level));
    if (S.tab === "radios" && S.level.startsWith("radio:")) S.diffs = await get("/api/differences?r=" + encodeURIComponent(S.level.slice(6)));
    if (S.tab === "program" && S.radio) S.prog = await get("/api/program?r=" + encodeURIComponent(S.radio));
    if (["own", "zones", "scan", "contacts"].includes(S.tab)) S.own = await get("/api/own");
    if (S.tab === "repeaters") S.lists = await get("/api/lists");
    if (S.tab === "zones") S.zm = await get("/api/zones");
    if (S.tab === "scan") S.scans = await get("/api/scanlists");
    if (S.tab === "contacts") S.cons = await get("/api/contacts");
    if (S.tab === "backup") S.backup = await get("/api/backup");
    const j = S.state.job;
    if (j && j.state === "running" && !(S.job && S.job.state === "running")) { S.job = j; poll(j.id).then(() => refresh()); }
  } catch (e) { fail(e); }
  render();
}

function levelExists(l) {
  const [k, a] = [l.split(":")[0], l.slice(l.indexOf(":") + 1)];
  if (k === "all") return true;
  if (k === "model") return S.hier.models.some(m => m.model === a);
  if (k === "family") return (S.hier.families || []).some(f => f.family === a);
  return S.hier.radios.includes(a);
}

function statusText(r) {
  return r.status === "changes" ? (r.changes === 1 ? t("change1") : t("changes", r.changes)) : t(r.status);
}

// toggle: the same thing clicked again closes it
function toggleOpen(kind, name) {
  S.open = S.open && S.open.kind === kind && S.open.name === name ? null : {kind, name};
  render();
}
const isOpen = (kind, name) => S.open && S.open.kind === kind && S.open.name === name;
const closeAll = () => { S.open = null; S.menu = false; S.sel = null; S.restoreOpen = null; render(); };

function go(tab, extra) {
  Object.assign(S, extra || {});
  S.tab = tab; S.open = null; S.menu = false; S.sel = null; syncTabs(); refresh();
}

// ------------------------------------------------------------------ side
function radioButton(r, current) {
  return `<button class="radio" data-r="${esc(r.radio)}" aria-current="${current}">
    <span class="name">${esc(r.radio)}</span><span class="model">${esc(r.model || "")}</span><br>
    <span class="pill s-${r.status}">${esc(statusText(r))}</span></button>`;
}

function renderSide() {
  const side = $("#side");
  const st = S.state;
  document.body.dataset.tab = S.tab;   // Repeaters and Own channels are not about one radio: no radio list there
  if (!st) { side.innerHTML = "…"; return; }
  let h = "";
  if (S.tab === "radios" && S.hier) {
    const H = S.hier, cur = S.level;
    h += `<div class="label">${t("devices")}</div>`;
    for (const r of st.radios) h += radioButton(r, cur === "radio:" + r.radio);
  } else {
    h += `<div class="label">${t("radios")}</div>`;
    if (!st.radios.length && !st.new_radios.length) h += `<p class="muted">${t("no_radios")}</p>`;
    for (const r of st.radios) h += radioButton(r, S.tab === "program" && r.radio === S.radio);
  }
  for (const n of st.new_radios) {
    h += n.cable ? `<div class="new"><b>${t("cable")}</b> <span class="muted">${esc(n.cable)}</span>
      <p>${t("cable_what")}</p><div class="act"></div></div>`
      : `<div class="new"><b>${t("new_radio")}</b> <span class="muted">${esc(n.model || n.device_id)}</span>
      <p>${t(n.verdict)} ${n.why ? esc(n.why) : ""}</p><div class="act"></div></div>`;
  }
  if (S.pendingUpdate) h += `<p class="warn">${t("updated")}</p>`;
  side.innerHTML = h;
  side.querySelectorAll(".lvl").forEach(b => b.onclick = () => { S.level = b.dataset.l; S.open = null; S.menu = false; refresh(); });
  side.querySelectorAll(".radio").forEach(b => b.onclick = async () => {
    const r = b.dataset.r;
    if (S.radio !== r) { S.radio = r; S.staged = null; S.versions = null; S.restoreOpen = null; if (!(S.job && S.job.state === "running")) S.job = null; }
    S.open = null; S.menu = false;
    if (S.tab === "radios") S.level = "radio:" + r; else S.tab = "program";
    syncTabs(); await refresh();
  });
  side.querySelectorAll(".new").forEach((e, i) => {
    const n = st.new_radios[i], act = e.querySelector(".act");
    if (n.next === "read") act.append(btn(t(n.cable ? "read_cable" : "read"), () => fix("read", {device_id: n.device_id})));
    if (n.next === "adopt") {
      const f = el("form", "inline");
      f.innerHTML = `<label>${t("radio_name")}<input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}" value="${esc((n.model || "radio").toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 8) || "radio")}"></label>`;
      f.onsubmit = ev => ev.preventDefault();
      f.append(btn(t("adopt"), async () => {
        if (!f.reportValidity()) return;
        try { const r = await post("/api/adopt", {device_id: n.device_id, name: f.name.value}); S.radio = r.radio; S.level = "radio:" + r.radio; toast(t("saved")); refresh(); } catch (err) { fail(err); }
      }, "primary"));
      act.append(f);
    }
    if (n.next === "fingerprint") act.append(btn(t("fingerprint"), async () => {
      try { const fp = await get("/api/fingerprint?id=" + encodeURIComponent(n.device_id)); await navigator.clipboard.writeText(JSON.stringify(fp, null, 1)); toast("✓"); } catch (err) { fail(err); }
    }));
  });
}

async function readRadio(r) {
  S.reading = r.radio; render();
  try { await post("/api/fix", {kind: "read", device_id: r.device_id}); toast(`${r.radio} read. A copy is kept under Backup / restore.`); }
  catch (e) { fail(e); }
  S.reading = null; refresh();
}

async function fix(kind, args) {
  try { await post("/api/fix", {kind, ...args}); toast(t("saved")); refresh(); } catch (e) { fail(e); }
}

function edited() {
  S.staged = null;
  toast(t("saved"), {label: t("undo"), run: async () => { try { await post("/api/undo", {}); refresh(); } catch (e) { fail(e); } }});
}

// ------------------------------------------------------------------ generic cards and forms
function card(title, n, onAdd) {
  const c = el("div", "card", `<h2>${esc(title)} <span class="n">${n}</span></h2>`);
  if (onAdd) $("h2", c).append(onAdd);
  return c;
}
function addButton(kind) {
  const on = isOpen(kind, null);
  const b = btn(on ? t("close") : t("add"), () => toggleOpen(kind, null), "link");
  b.setAttribute("aria-expanded", on);
  return b;
}
function item(html, cls, kind, name) {
  const it = el("div", "item " + cls + (isOpen(kind, name) ? " open" : ""));
  it.tabIndex = 0;
  it.setAttribute("role", "button");
  it.setAttribute("aria-expanded", !!isOpen(kind, name));
  it.innerHTML = html + `<span class="chev">${isOpen(kind, name) ? "▴" : "▾"}</span>`;
  it.onclick = () => toggleOpen(kind, name);
  it.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleOpen(kind, name); } };
  return it;
}
function seg(name, value, opts) {
  return `<span class="seg" data-name="${name}">${opts.map(([v, l]) => `<button type="button" data-v="${esc(v)}" aria-pressed="${v === value}">${esc(l)}</button>`).join("")}</span>`;
}
function wireSeg(form, onChange) {
  form.querySelectorAll(".seg").forEach(s => {
    s.dataset.value = $("[aria-pressed=true]", s)?.dataset.v;
    s.querySelectorAll("button").forEach(b => b.onclick = () => {
      s.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b));
      s.dataset.value = b.dataset.v;
      if (onChange) onChange(s.dataset.name, b.dataset.v);
    });
  });
}
function formClose(f) {
  const x = closeX(() => { S.open = null; render(); });
  x.classList.add("corner");
  f.prepend(x);
  f.onsubmit = e => e.preventDefault();
}
function fold(title, n, key, fill) {
  const d = el("details", "card fold", `<summary><h2>${esc(title)} <span class="n">${n}</span></h2></summary>`);
  d.open = !!S.groups[key];
  d.ontoggle = () => { S.groups[key] = d.open; };
  fill(d);
  return d;
}

// ------------------------------------------------------------------ tab 1: Radios (settings on four levels)
function levelTitle(l) {
  const [k, a] = [l.split(":")[0], l.slice(l.indexOf(":") + 1)];
  return k === "all" ? t("common_t") : k === "family" ? t("family_of", a) : k === "model" ? t("model_of_t", a) : a;
}

function originTag(from) {
  if (!from) return "";
  if (from === "own") return `<span class="scope here">${t("from_own")}</span>`;
  if (from === "radio") return `<span class="scope">${t("from_radio")}</span>`;
  if (from === "all") return `<span class="scope">${t("from_all")}</span>`;
  if (from === "model") return `<span class="scope">${t("from_model")}</span>`;
  if (from === "n/a") return `<span class="scope">${t("na_short")}</span>`;
  if (from.startsWith("group:")) return `<span class="scope">${esc(t("from_group", from.slice(6)))}</span>`;
  if (from.startsWith("family:")) return `<span class="scope">${esc(t("from_family", from.slice(7)))}</span>`;
  if (from.startsWith("layer:")) return `<span class="scope">${esc(t("from_layer", from.slice(6)))}</span>`;
  return "";
}

// Settings levels as tabs: common to all radios, a family that shares most of its codeplug (Hytera HP785 + HM785),
// each model. One radio (identity and exceptions) is picked in the list on the left.
function levelTabs() {
  const H = S.hier, cur = S.level;
  const tab = (id, label, n) => `<button class="lvtab" role="tab" data-l="${esc(id)}" aria-selected="${cur === id}">${label} <span class="n">${n}</span></button>`;
  const bar = el("div", "lvtabs");
  bar.setAttribute("role", "tablist");
  bar.innerHTML = tab("all", t("common_t"), H.radios.length) +
    (H.families || []).map(f => tab("family:" + f.family, esc(f.family), f.radios.length)).join("") +
    H.models.map(m => tab("model:" + m.model, esc(m.model), m.radios.length)).join("");
  bar.querySelectorAll(".lvtab").forEach(b => b.onclick = () => { S.level = b.dataset.l; S.open = null; S.menu = false; refresh(); });
  return bar;
}

function renderRadios(main) {
  const L = S.L;
  if (!L) return;
  if (S.hier) main.append(levelTabs());
  const isRadio = S.level.startsWith("radio:");
  const ban = el("div", "banner");
  const r = isRadio ? S.state.radios.find(x => x.radio === L.file) : null;
  ban.innerHTML = `<div class="head"><h1>${esc(levelTitle(S.level))} ${isRadio ? `<span class="muted sub">${esc(L.models[0] || "")}</span>` : ""}</h1></div>
    ${r ? `<span class="pill s-${r.status}">${esc(statusText(r))}</span>` : `<p class="muted">${esc(t("applies", t("radios_n", L.radios.length)))}: ${L.radios.map(esc).join(", ") || "—"}</p>`}
    <div class="row"></div>`;
  if (r) {
    $(".head", ban).append(radioMenu(r));
    const row = $(".row", ban);
    // reading is always offered on a connected radio (nothing is written)
    if (r.connected && r.device_id && !(r.fixes || []).some(f => f.kind === "read"))
      row.append(btn("Read radio", () => readRadio(r), "read-radio"));
    for (const f of r.fixes || []) {
      if (f.kind === "read") row.append(btn(t(f.again ? "read_again" : "read"), () => fix("read", {device_id: f.device_id}), f.again ? "" : "primary"));
      if (f.kind === "accept-firmware") row.append(btn(t("accept_fw"), () => fix("accept-firmware", {radio: f.radio})));
      if (f.kind === "help") {
        const det = el("details", "", `<summary>${t("help")}</summary><ul>${(S.state.help[f.family] || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>`);
        row.append(det);
      }
    }
    // writing is an action of the radio, not a tab
    if (r.status === "changes") row.append(btn(`Write ${r.changes === 1 ? "1 change" : r.changes + " changes"} to ${r.radio}…`, () => go("program", {radio: r.radio}), "primary to-program"));
    else row.append(btn(`What goes into ${r.radio}…`, () => go("program", {radio: r.radio}), "to-program"));
  }
  if (r && S.diffs && S.diffs.radio === r.radio) {
    const D = S.diffs;
    if (D.read_at) ban.append(el("p", "muted small read-at", `Last read: ${esc(D.read_at)} · <a href="#" class="to-backup">Backup / restore</a>`));
    if (S.reading === r.radio) ban.append(el("p", "warn", "Reading… keep the radio on. Nothing is written."));
    if (D.settings.length) {
      const box = el("div", "staged diffs", `<p><b>The radio differs from your configuration in ${D.settings.length} setting${D.settings.length > 1 ? "s" : ""}.</b> Keep yours (it is written with the next write), or take the radio's value:</p>`);
      for (const d of D.settings.slice(0, 12)) {
        const line = el("div", "item static", `<span class="what">${esc(d.name)}</span><span class="meta">radio: <b>${esc(d.radio)}</b> · yours: ${esc(d.mine)}</span>`);
        line.append(btn("Take the radio's value", async () => {
          try { await post("/api/keep_radio", {radio: r.radio, key: d.key}); edited(); refresh(); } catch (e) { fail(e); }
        }));
        box.append(line);
      }
      if (D.settings.length > 12) box.append(el("p", "muted small", `and ${D.settings.length - 12} more: see What goes into ${esc(r.radio)}…`));
      ban.append(box);
    }
    const tb = $(".to-backup", ban);
    if (tb) tb.onclick = e => { e.preventDefault(); go("backup"); };
  }
  main.append(ban);
  const cards = el("div", "cards");
  if (isRadio && (L.identity?.has || ["radio_name"]).length) cards.append(identityCard(L));   // the Mini keeps neither
  cards.append(conceptCard(L, isRadio));
  if (L.raw) for (const [part, title] of CATS) cards.append(settingCard(L, part, isRadio, title));
  else cards.append(el("div", "card", `<p class="muted">${t("raw_only_one")}</p>`));
  main.append(cards);
}

function identityCard(L) {
  const c = card(t("identity"), "");
  const f = el("form", "edit");
  const id = L.identity || {};
  const has = id.has || ["radio_name", "radio_id"];
  f.innerHTML = `${has.includes("radio_name") ? `<label>${t("alias")}<input name="alias" maxlength="16" value="${esc(id.radio_name || "")}"></label>` : ""}
    ${has.includes("radio_id") ? `<label>${t("dmrid")}<input name="rid" type="number" min="1" max="16776415" value="${esc(id.radio_id ?? "")}"></label>` : ""}
    <div class="actions"></div>`;
  f.onsubmit = e => e.preventDefault();
  $(".actions", f).append(btn(t("save"), async () => {
    if (!f.reportValidity()) return;
    try {
      await post("/api/identity", {radio: L.file, radio_name: f.alias ? f.alias.value : (id.radio_name || ""),
        radio_id: f.rid ? (f.rid.value || null) : (id.radio_id ?? null)});
      edited(); refresh();
    } catch (e) { fail(e); }
  }, "primary"));
  c.append(f);
  return c;
}

function conceptCard(L, isRadio) {
  const c = card(t("common"), L.concepts.length);
  c.dataset.part = "common";
  c.append(el("p", "muted small", t("common_tip")));
  for (const k of L.concepts) {
    const na = Object.entries(k.models).filter(([, v]) => !v).map(([m]) => m);
    const row = el("div", "set");
    const opts = k.options;
    const cur = k.value == null ? "" : String(k.value);
    const blank = isRadio ? (k.from === "radio" ? t("as_radio") : "—") : t("not_set");
    row.innerHTML = `<span class="what">${esc(NL ? k.label_nl : k.label_en)} ${isRadio ? originTag(k.from) : ""}${na.length ? ` <span class="scope" title="${esc(t("na"))}">${esc(t("na_short"))} ${na.map(esc).join(", ")}</span>` : ""}</span>
      <select ${isRadio && k.from === "n/a" ? "disabled" : ""}><option value="">${esc(blank)}</option>${opts.map(o => `<option ${o.toLowerCase() === cur.toLowerCase() ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
    $("select", row).onchange = e => chooseLevel(row, {key: "concept:" + k.id, concept: true}, e.target.value || null, isRadio);
    if ((isRadio && k.from === "own") || (!isRadio && k.value != null)) row.append(btn(isRadio ? t("inherit") : "✕", () => saveAt(S.level, "concept:" + k.id, null), "link"));
    c.append(row);
  }
  return c;
}

// the CPS settings of a model, by category (the server sorts each setting into one)
const CATS = [["general", "General"], ["display", "Display and lights"], ["keys", "Keys"], ["sound", "Sound"],
  ["menu", "Menu (what the radio's menu shows)"], ["gps", "GPS and accessories"], ["digital", "Digital"],
  ["emergency", "Emergency"], ["other", "More settings"]];

// Inside a CPS page: a master and the settings it unlocks form one group (master first, the others indented under
// it, greyed while it is off); a master on another page is named on the setting.
function orderLinked(rows) {
  const byKey = Object.fromEntries(rows.map(s => [s.key, s]));
  const kids = {};
  for (const s of rows) if (s.master && byKey[s.master.key]) (kids[s.master.key] = kids[s.master.key] || []).push(s);
  const out = [], done = new Set();
  const put = (s, depth) => {
    if (done.has(s.key)) return;
    done.add(s.key); out.push([s, depth]);
    for (const k of kids[s.key] || []) put(k, depth + 1);
  };
  for (const s of rows) if (!(s.master && byKey[s.master.key])) put(s, 0);
  for (const s of rows) put(s, 0);                 // a loop of masters: still shown once
  return out;
}

function masterOff(s, byKey) {
  const m = s.master && byKey[s.master.key];
  if (!m || m.value == null) return false;         // not known at this level: never greyed
  return String(m.value).toLowerCase() !== String(s.master.when).toLowerCase();
}

function settingCard(L, part, isRadio, title) {
  const rows = L.settings.filter(s => s.part === part);
  if (!rows.length) return document.createDocumentFragment();
  const c = card(title || t(part), rows.length);
  c.dataset.part = part;
  const q = S.query.toLowerCase();
  if (rows.length > 8) {
    const s = el("input", "find");
    s.type = "search"; s.placeholder = t("find_setting"); s.value = S.query;
    s.oninput = () => { S.query = s.value; const pos = s.selectionStart; render(); const n = document.querySelector(`.card[data-part=${part}] .find`); if (n) { n.focus(); n.setSelectionRange(pos, pos); } };
    c.append(s);
  }
  const groups = {};
  for (const s of rows) {
    if (q && !(`${s.label} ${s.value}`.toLowerCase().includes(q))) continue;
    (groups[s.group] = groups[s.group] || []).push(s);
  }
  const names = Object.keys(groups);
  for (const g of names) {
    const box = el("details", "group");
    const key = part + "|" + g;
    box.open = q ? true : names.length === 1 || !!S.groups[key];
    box.ontoggle = () => { if (!q) S.groups[key] = box.open; };
    box.innerHTML = `<summary>${esc(g.split("/").slice(-2).join(" / ") || "—")} <span class="n">${groups[g].length}</span></summary>`;
    const byKey = Object.fromEntries(L.settings.map(s => [s.key, s]));
    let wrap = null;
    for (const [s, depth] of orderLinked(groups[g])) {
      const row = settingRow(s, isRadio, byKey);
      if (depth === 0) {
        wrap = null;
        if (s.unlocks && groups[g].some(x => x.master && x.master.key === s.key)) {   // a master with its group
          wrap = el("div", "linked");
          box.append(wrap);
        }
      }
      if (depth > 0) row.classList.add("dep");
      (wrap || box).append(row);
    }
    c.append(box);
  }
  if (!names.length) c.insertAdjacentHTML("beforeend", `<p class="muted">—</p>`);
  return c;
}

function settingRow(s, isRadio, byKey = {}) {
  const row = el("div", "set");
  const cur = s.value == null ? "" : String(s.value);
  const blank = isRadio ? (s.from === "radio" && s.value == null ? t("as_radio") : "—") : t("not_set");
  const opts = s.options.length ? s.options : (cur ? [cur] : []);
  const off = masterOff(s, byKey);
  const elsewhere = s.master && !byKey[s.master.key] || (s.master && byKey[s.master.key] && byKey[s.master.key].group !== s.group);
  const tags = (s.unlocks ? ` <span class="scope master" title="In the CPS, ${s.unlocks} other setting(s) wait for this one">unlocks ${s.unlocks}</span>` : "") +
    (s.master && elsewhere ? ` <span class="scope" title="${esc(s.master.page)}">needs ${esc(s.master.label)} = ${esc(s.master.when)} (${esc(s.master.page.split("/").slice(-1)[0])})</span>` : "") +
    (s.also && s.also.length ? ` <span class="scope warn" title="In the CPS, changing this also changes: ${esc(s.also.join(", "))}">linked: ${s.also.length}</span>` : "");
  if (s.head) {                                    // a master the catalogue knows but cannot read or write yet
    row.classList.add("head");
    row.innerHTML = `<span class="what" title="${esc(s.label)}">${esc(s.name)}${tags}<br><span class="muted small">not mapped yet: set it in the vendor software; the settings below wait for it</span></span>`;
    return row;
  }
  if (off) row.classList.add("dis");
  row.innerHTML = `<span class="what" title="${esc(s.label)}">${esc(s.name)} ${isRadio ? originTag(s.from) : ""}${tags}${off ? `<br><span class="muted small">turn on via “${esc(s.master.label)}” (${esc(s.master.when)})</span>` : ""}</span>
    <select ${s.writable && !off ? "" : "disabled"}>${isRadio && s.value != null ? "" : `<option value="">${esc(blank)}</option>`}${opts.map(o => `<option ${String(o).toLowerCase() === cur.toLowerCase() ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  $("select", row).onchange = e => chooseLevel(row, {key: s.key, concept: !!s.concept, conceptId: s.concept}, e.target.value || null, isRadio);
  if ((isRadio && s.from === "own") || (!isRadio && s.value != null)) row.append(btn(isRadio ? t("inherit") : "✕", () => saveAt(S.level, s.key, null), "link"));
  return row;
}

// On a radio, a change asks where it goes: this radio, its model, or (a concept) all radios.
// On any other level it goes to that level.
function chooseLevel(row, s, value, isRadio) {
  if (!isRadio) { saveAt(S.level, s.key, value); return; }
  const radio = S.level.slice(6), model = S.L.models[0];
  row.querySelector(".choose")?.remove();
  const wrap = el("span", "choose", `<span class="muted">${t("set_for")}</span>`);
  const ckey = s.conceptId ? "concept:" + s.conceptId : s.key;
  const opt = (label, level, key, cls) => { const b = btn(label, () => saveAt(level, key, value), cls); b.dataset.level = level; wrap.append(b); };
  const fam = (S.hier.families || []).find(f => f.models.includes(model));
  // principle 11: the widest level first; only this radio last (an exception)
  if (s.concept) opt(t("all_radios"), "all", ckey, "primary");
  if (fam) opt(fam.family, "family:" + fam.family, s.concept ? ckey : s.key, s.concept ? "" : "primary");
  opt(t("model_of", model), "model:" + model, s.key, s.concept || fam ? "" : "primary");
  opt(t("this_radio"), S.level, s.key, "quiet");
  wrap.append(closeX(() => render()));
  row.append(wrap);
}

async function saveAt(level, key, value) {
  try {
    const r = await post("/api/setting", {level, key, value});
    edited();
    if (r.shadowed && r.shadowed.length)
      toast(t("shadowed", r.shadowed.map(x => `${x.radio} (${fromText(x.from)})`).join(", ")));
    refresh();
  } catch (e) { fail(e); }
}
function fromText(f) {
  return f === "own" ? t("from_own") : f === "model" ? t("lvl_model") : f === "all" ? t("lvl_all") :
    f.startsWith("group:") ? t("group_of", f.slice(6)) : f.startsWith("family:") ? f.slice(7) : f.startsWith("layer:") ? f.slice(6) : f;
}

function radioMenu(r) {
  const wrap = el("div", "menu");
  const b = btn(t("radio_menu"), () => { S.menu = !S.menu; render(); }, S.menu ? "on" : "");
  b.setAttribute("aria-expanded", S.menu);
  wrap.append(b);
  if (!S.menu) return wrap;
  const box = el("div", "pop");
  const f = el("form", "inline");
  f.onsubmit = e => e.preventDefault();
  f.innerHTML = `<label>${t("new_name")}<input name="n" required pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}" value="${esc(r.radio)}"></label>`;
  f.append(btn(t("rename"), async () => {
    if (!f.reportValidity() || f.n.value === r.radio) return;
    try { const res = await post("/api/radio/rename", {radio: r.radio, new: f.n.value}); S.radio = res.radio; S.level = "radio:" + res.radio; S.menu = false; toast(t("saved")); refresh(); } catch (e) { fail(e); }
  }));
  box.append(f, el("p", "muted", esc(t("forget_tip"))), holdButton(t("forget"), async () => {
    try { await post("/api/radio/delete", {radio: r.radio}); S.radio = null; S.level = "all"; S.menu = false; refresh(); } catch (e) { fail(e); }
  }, "danger"), closeX(() => { S.menu = false; render(); }));
  wrap.append(box);
  return wrap;
}

// ------------------------------------------------------------------ tab 4: Program (per radio)
function renderProgram(main) {
  const r = S.state.radios.find(x => x.radio === S.radio), P = S.prog;
  if (!r) { main.append(el("div", "banner", `<p class="muted">${t("no_radios")}</p><p class="muted">${t("only_hytera")}</p>`)); return; }
  const changed = S.state.radios.filter(x => x.status === "changes");
  if (changed.length > 1 && !(S.job && S.job.state === "running")) {
    const w = el("div", "banner");
    w.append(holdButton(t("hold_all"), () => writeAll(changed.map(x => x.radio))));
    w.insertAdjacentHTML("beforeend", `<span class="muted"> ${changed.map(x => esc(x.radio)).join(", ")}</span>`);
    main.append(w);
  }
  main.append(writeBanner(r));
  if (!P || P.radio !== r.radio) return;
  const cards = el("div", "cards");
  const fixed = card(t("layers_fixed"), P.fixed.length);
  const lbl = x => x.role === "all" ? t("lvl_all") : x.role === "model" ? `${t("lvl_model")} ${P.model}` : x.role === "own" ? t("lvl_own") : `${t("lvl_group")} ${x.template.slice(6)}`;
  P.fixed.forEach(x => fixed.append(el("div", "item static", `<span class="what">${esc(lbl(x))}</span><span class="meta">${esc(x.template)}</span>`)));
  fixed.append(btn(t("edit_in") + " → " + t("tab_radios"), () => go("radios", {level: "radio:" + r.radio}), "link"));
  cards.append(fixed, layerCard(t("rep_lists"), P.content.filter(c => c.role === "repeaters"), r.radio),
    layerCard(t("own_sets"), P.content.filter(c => c.role === "channels"), r.radio));
  const cn = P.counts || {};
  cards.append(el("div", "card", `<h2>${esc(t("on_radio_t"))}</h2><p class="muted">${[["digital_channels", "DMR"], ["analog_channels", "FM"], ["zones", t("zones")], ["scan_lists", "scan"], ["contacts", t("talkgroups")], ["settings", t("more")]].map(([k, l]) => `${l}: <b>${cn[k] ?? 0}</b>`).join(" · ")}</p>`));
  if (P.left_out.length) cards.append(fold(t("left_out"), P.left_out.length, "left_out", d => P.left_out.forEach(x =>
    d.append(el("div", "item off", `<span class="what">${esc(x.what)} ${esc(x.name)}</span><span class="meta">${esc(x.why)}</span>`)))));
  if (P.not_applicable.length) cards.append(fold(t("na"), P.not_applicable.length, "na", d => P.not_applicable.forEach(x =>
    d.append(el("div", "item off", `<span class="what">${esc(x.name)}</span><span class="meta">${esc(x.layer || "")}</span>`)))));
  cards.append(versionsCard(r.radio));
  main.append(cards);
}

function layerCard(title, rows, radio) {
  const c = card(title, rows.filter(x => x.on).length + " / " + rows.length);
  for (const x of rows) {
    const row = el("div", "item setrow");
    const it = el("label", "check");
    it.innerHTML = `<input type="checkbox" ${x.on ? "checked" : ""}><span class="what">${esc(x.template)}</span><span class="meta">${x.channels} ${esc(t("channels").toLowerCase())}${x.zones ? " · " + x.zones + " " + esc(t("zones").toLowerCase()) : ""}</span>`;
    if (x.comment) it.title = x.comment;
    $("input", it).onchange = async e => {
      try { await post("/api/layer", {radio, template: x.template, on: e.target.checked}); edited(); refresh(); } catch (err) { fail(err); refresh(); }
    };
    row.append(it, setActions(x));
    if (isOpen("set", x.template)) row.append(setForm(x));
    c.append(row);
  }
  if (!rows.length) c.append(el("p", "muted", "—"));
  return c;
}

// A repeater list or a set of own channels, imported or made here: edit its channels, rename it, delete it.
function setActions(x) {
  const a = el("span", "acts");
  const tab = x.role === "repeaters" ? "repeaters" : "own", pre = x.role === "repeaters" ? "rep|" : "own|";
  a.append(btn(t("edit_set"), () => { (x.files || [x.template]).forEach(f => S.groups[pre + f] = true); go(tab); }, "link"));
  a.append(btn(isOpen("set", x.template) ? t("close") : t("more_set"), () => toggleOpen("set", x.template), "link"));
  return a;
}

function setForm(x) {
  const f = el("form", "edit");
  f.innerHTML = `<label class="wide">${t("new_name")}<input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}" value="${esc(x.template)}"></label><div class="actions"></div>`;
  f.onsubmit = e => e.preventDefault();
  const acts = $(".actions", f);
  acts.append(btn(t("rename"), async () => {
    if (!f.reportValidity() || f.name.value === x.template) return;
    try { await post("/api/set/rename", {template: x.template, name: f.name.value}); S.open = null; toast(t("saved")); refresh(); } catch (e) { fail(e); }
  }, "primary"));
  acts.append(holdButton(t("delete_set", x.template), async () => {
    try { const r = await post("/api/set/delete", {template: x.template}); S.open = null; toast(t("set_deleted", r.deleted)); refresh(); } catch (e) { fail(e); }
  }, "danger"));
  f.append(el("p", "muted wide", esc(t("delete_set_why"))));
  return f;
}

function writeBanner(r) {
  const ban = el("div", "banner");
  ban.innerHTML = `<button type="button" class="btn small link back">← ${esc(r.radio)}</button>
    <div class="head"><h1>${esc(t("what_in", r.radio))} <span class="muted sub">${esc(r.model || "")}</span></h1></div>
    <span class="pill s-${r.status}">${esc(statusText(r))}</span> ${r.why && r.why.toLowerCase() !== statusText(r).toLowerCase() && r.status !== "offline" ? `<span class="muted">${esc(r.why)}</span>` : ""}
    ${r.summary && r.summary.length && !S.staged ? `<ul class="sum">${r.summary.slice(0, 8).map(s => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
    <div class="row"></div><div class="job"></div>`;
  $(".back", ban).onclick = () => go("radios", {level: "radio:" + r.radio});
  const row = $(".row", ban);
  for (const f of r.fixes || []) {
    if (f.kind === "read") row.append(btn(t(f.again ? "read_again" : "read"), () => fix("read", {device_id: f.device_id}), f.again ? "" : "primary"));
    if (f.kind === "accept-firmware") row.append(btn(t("accept_fw"), () => fix("accept-firmware", {radio: f.radio})));
  }
  if (S.staged && S.staged.stale) {
    const box = el("div", "staged", `<p class="warn">${t("stale")}</p>`);
    box.append(btn(t("show_diff"), () => stage(!!S.staged.restore_of), "primary"), btn(t("close"), () => { S.staged = null; refresh(); }));
    row.append(box);
  } else if (S.staged) {
    const sg = S.staged, box = el("div", "staged", `<ul class="sum">${sg.summary.map(s => `<li>${esc(s)}</li>`).join("") || `<li>${t("nothing")}</li>`}</ul>`);
    if (sg.issues.length) {
      const p = el("div", "warn", `${t("issues")}:`);
      for (const i of sg.issues) {
        const line = el("div", "issue");
        line.textContent = i.message || i;
        line.append(btn(t("open_it"), () => { S.staged = null; go("own"); }));
        p.append(line);
      }
      box.append(p);
    }
    const acts = el("div", "acts");
    if (sg.writable) acts.append(holdButton(sg.restore_of ? t("hold_undo") : t("hold_write"), () => startWrite(sg), sg.restore_of ? "danger" : ""));
    acts.append(btn(t("close"), () => { S.staged = null; render(); }));
    box.append(acts);
    row.append(box);
  } else if (["changes", "changed-outside"].includes(r.status) && !(S.job && S.job.state === "running")) {
    row.append(btn(r.status === "changed-outside" ? t("put_back") : t("show_diff"), () => stage(), "primary"));
  }
  if (r.undo && !S.staged && !(S.job && S.job.state === "running")) row.append(btn(t("undo_write"), () => stage(true)));
  if (S.job) {
    renderJob($(".job", ban));
    if (S.job.state !== "running") $(".job", ban).append(btn(t("close"), () => { S.job = null; render(); }));
  }
  return ban;
}

function renderJob(e) {
  const j = S.job;
  const label = j.state === "running" ? t("writing") : j.state === "done" ? t("done") : t("failed");
  e.innerHTML = `<p class="${j.state === "failed" ? "err" : ""}">${j.radio ? `<b>${esc(j.radio)}</b> · ` : ""}${esc(label)} <span class="muted">${j.elapsed_s || 0} s</span></p>
    <ul class="steps">${(j.steps || []).map(s => `<li class="${s.ok === false ? "bad" : "ok"}">${esc(s.step)}${s.detail ? ": " + esc(s.detail) : ""}</li>`).join("")}</ul>
    ${j.error ? `<p class="err">${esc(j.error)}</p>` : ""}`;
}

async function stage(undo) {
  try {
    S.staged = undo ? await post("/api/restore", {radio: S.radio}) : await post("/api/stage", {radio: S.radio});
    S.job = null; S.open = null;
    render();
  } catch (e) { fail(e); }
}

async function startWrite(sg) {
  try {
    const {job} = await post("/api/write", {radio: sg.radio, write_key: sg.write_key});
    S.staged = null;
    await poll(job);
    await refresh();
  } catch (e) { S.staged = null; fail(e); refresh(); }
}

async function poll(id) {
  for (;;) {
    S.job = await get("/api/job?id=" + id);
    render();
    if (S.job.state !== "running") return S.job;
    await new Promise(r => setTimeout(r, 700));
  }
}

async function writeAll(radios) {
  // one hold for every radio with changes, one after the other; stops at the first that fails
  for (const r of radios) {
    try {
      const sg = await post("/api/stage", {radio: r});
      if (!sg.writable) continue;
      const {job} = await post("/api/write", {radio: r, write_key: sg.write_key});
      const j = await poll(job);
      if (j.state !== "done") { toast(`${r}: ${t("failed")}`); break; }
    } catch (e) { fail(e); break; }
  }
  refresh();
}

function versionsCard(radio) {
  return fold(t("versions"), S.versions && S.versions.radio === radio ? S.versions.rows.length : "…", "versions", d => {
    const box = el("div", "v");
    d.append(box);
    const fillRows = () => {
      const vs = S.versions.rows;
      box.innerHTML = vs.length ? "" : `<p class="muted">—</p>`;
      for (const v of vs) {
        const open = S.restoreOpen && S.restoreOpen.path === v.path;
        const it = el("div", "item" + (open ? " open" : ""), `<span class="what">${esc(v.time)}</span><span class="meta">${esc(v.label)}</span>`);
        it.append(btn(open ? t("close") : t("choose"), async () => {
          if (open) { S.restoreOpen = null; render(); return; }
          try { S.restoreOpen = {path: v.path, sg: await post("/api/restore", {radio, path: v.path})}; render(); } catch (e) { fail(e); }
        }));
        box.append(it);
        if (open) box.append(restoreBox(S.restoreOpen.sg));
      }
    };
    if (S.versions && S.versions.radio === radio) fillRows();
    d.addEventListener("toggle", async () => {
      if (!d.open || (S.versions && S.versions.radio === radio)) return;
      try { S.versions = {radio, rows: await get("/api/versions?r=" + encodeURIComponent(radio))}; render(); } catch (e) { fail(e); }
    });
    if (d.open && !(S.versions && S.versions.radio === radio)) d.dispatchEvent(new Event("toggle"));
  });
}

function restoreBox(sg) {
  const d = el("div", "banner", `<ul class="sum">${sg.summary.map(s => `<li>${esc(s)}</li>`).join("") || `<li>${t("nothing")}</li>`}</ul>`);
  const acts = el("div", "acts");
  if (sg.writable) acts.append(holdButton(t("restore"), async () => {
    try { const {job} = await post("/api/write", {radio: sg.radio, write_key: sg.write_key}); S.restoreOpen = null; const j = await poll(job); toast(j.state === "done" ? t("done") : t("failed")); refresh(); } catch (e) { fail(e); }
  }, "danger"));
  acts.append(btn(t("close"), () => { S.restoreOpen = null; render(); }));
  d.append(acts);
  return d;
}

// ------------------------------------------------------------------ tab 3: own channels, zones, talkgroups
function renderOwn(main) {
  const O = S.own;
  if (!O) return;
  const cards = el("div", "cards");
  // a new talkgroup asked for from the channel form opens here, next to it
  if (S.open && S.open.kind === "contact" && "back" in S.open) {
    const c = card("New talkgroup", "");
    c.append(contactForm({call_type: "group"}));
    cards.append(c);
  }
  cards.append(channelCard(O));
  const where = el("div", "card", `<h2>Where they go</h2><p class="muted">Put channels in folders on <a href="#" data-go="zones">Zones</a>; scan lists are on <a href="#" data-go="scan">Scan lists</a>; talkgroups on <a href="#" data-go="contacts">Contacts</a>.</p>`);
  where.querySelectorAll("[data-go]").forEach(a => a.onclick = e => { e.preventDefault(); go(a.dataset.go); });
  cards.append(where);
  main.append(cards);
}

// ------------------------------------------------------------------ Zones: zones x radios (all by default, untick = an exception)
function cellBox(cell, label, onChange) {
  const td = el("td", "cell");
  if (cell.state === "none") { td.innerHTML = `<span class="muted" title="${esc(cell.why || "")}">—</span>`; return td; }
  const fixed = cell.state === "channels";
  const lab = el("label", "cellbox" + (cell.state === "off" ? " out" : ""));
  lab.innerHTML = `<input type="checkbox" ${cell.state === "off" ? "" : "checked"} ${fixed ? "disabled" : ""} aria-label="${esc(label)}">` +
    (cell.state === "off" ? `<span class="scope warn">left out</span>` : "") +
    (cell.state === "every" ? `<span class="scope">every radio</span>` : "") +
    (fixed ? `<span class="scope">its channels</span>` : "") +
    (cell.why && cell.state === "on" ? `<span class="scope warn" title="${esc(cell.why)}">skipped</span>` : "");
  if (cell.why) lab.title = cell.why;
  $("input", lab).onchange = e => onChange(e.target.checked);
  td.append(lab);
  return td;
}

function matrix(radios, rows, rowHead, onCell) {
  const wrap = el("div", "scroll");
  const tb = el("table", "matrix");
  tb.innerHTML = `<thead><tr><th>${rowHead[0]}</th><th>${rowHead[1]}</th>${radios.map(r => `<th>${esc(r.radio)}<br><span class="muted small">${esc(r.model || "")}</span></th>`).join("")}</tr></thead>`;
  const body = el("tbody");
  for (const x of rows) {
    const tr = el("tr");
    tr.innerHTML = `<td><b>${esc(x.name)}</b></td><td class="muted small">${x.holds}</td>`;
    for (const r of radios) tr.append(cellBox(x.cells[r.radio] || {state: "none"}, `${x.name} on ${r.radio}`, on => onCell(x, r.radio, on)));
    body.append(tr);
  }
  tb.append(body);
  wrap.append(tb);
  return wrap;
}

function renderZones(main) {
  const Z = S.zm, O = S.own;
  if (!Z || !O) return;
  main.append(el("div", "banner", `<div class="head"><h1>Zones <span class="muted sub">what goes to which radio</span></h1></div>
    <p class="muted">A zone goes to every radio that has its layer. Untick a box only for the radio that must differ: that is an exception for that radio, the zone itself stays common.</p>`));
  const c = card("Zones × radios", Z.zones.length, addButton("zone"));
  if (isOpen("zone", null)) c.append(zoneForm(O, {members: [], scan: true, template: "alle-radios"}));
  const rows = Z.zones.map(z => ({...z, holds: `${esc(layerName(z.template))} · ${z.rule ? "by rule" : z.members.length + " ch"}${z.scan ? " · scan" : ""}${z.roam ? " · roam" : ""}`}));
  c.append(matrix(Z.radios, rows, ["Zone", "Layer · holds"], async (z, radio, on) => {
    try { await post("/api/zone/on", {zone: z.name, radio, on}); edited(); refresh(); } catch (e) { fail(e); refresh(); }
  }));
  c.append(el("p", "muted small", "“skipped”: the radio cannot hold any of its channels (band, mode). “—”: the zone's layer is not on that radio (switch it on in What goes into…)."));
  // editing a zone: click its name in the list below
  const box = el("details", "group");
  box.open = !!S.groups["zones|edit"] || (S.open && S.open.kind === "zone" && S.open.name !== null);
  box.ontoggle = () => { S.groups["zones|edit"] = box.open; };
  box.innerHTML = `<summary>Edit a zone <span class="n">${O.zones.length}</span></summary>`;
  for (const z of O.zones) {
    const id = z.template + "|" + z.name;
    box.append(item(`<span class="what">${esc(z.name)}</span><span class="scope">${esc(layerName(z.template))}</span><span class="meta">${z.members.length}${z.scan ? " · scan" : ""}${z.roam ? " · roam" : ""}</span>`, "", "zone", id));
    if (isOpen("zone", id)) box.append(zoneForm(O, z));
  }
  c.append(box);
  main.append(c);
}

// ------------------------------------------------------------------ Scan lists: one per zone, and your own
function renderScan(main) {
  const L = S.scans, O = S.own;
  if (!L || !O) return;
  main.append(el("div", "banner", `<div class="head"><h1>Scan lists</h1></div>
    <p class="muted">Every zone has a scan list with the same channels, made for you (tick “scan list = this zone” on the zone). Make your own only when a scan must differ from a zone.</p>`));
  const c = card("Scan lists × radios", L.scan_lists.length, addButton("scan"));
  if (isOpen("scan", null)) c.append(scanForm(O, L, {members: [], template: "alle-radios"}));
  const rows = L.scan_lists.map(s => ({...s, holds: `${esc(layerName(s.template))} · ${s.follows_zone ? "= zone " + esc(s.zone) : s.rule ? "by rule" : s.members.length + " ch (own)"}${(s.priority || []).some(Boolean) ? " · priority " + (s.priority.filter(Boolean).map(p => p === "<selected>" ? "selected channel" : esc(p)).join(", ")) : ""}`}));
  c.append(matrix(L.radios, rows, ["Scan list", "Layer · holds"], async (s, radio, on) => {
    try { await post("/api/scanlist/on", {name: s.name, radio, on}); edited(); refresh(); } catch (e) { fail(e); refresh(); }
  }));
  const own = L.scan_lists.filter(s => !s.follows_zone && !s.rule);
  if (own.length) {
    const box = el("details", "group");
    box.open = !!S.groups["scan|edit"] || (S.open && S.open.kind === "scan" && S.open.name !== null);
    box.ontoggle = () => { S.groups["scan|edit"] = box.open; };
    box.innerHTML = `<summary>Edit your own scan lists <span class="n">${own.length}</span></summary>`;
    for (const s of own) {
      const id = s.template + "|" + s.name;
      box.append(item(`<span class="what">${esc(s.name)}</span><span class="scope">${esc(layerName(s.template))}</span><span class="meta">${s.members.length} ch</span>`, "", "scan", id));
      if (isOpen("scan", id)) box.append(scanForm(O, L, s));
    }
    c.append(box);
  }
  main.append(c);
}

function scanForm(O, L, s) {
  const f = el("form", "edit");
  const mem = new Set(s.members);
  const names = [...new Set(O.channels.map(ch => ch.name))];
  f.innerHTML = `<label class="wide">Name<input name="name" maxlength="16" required value="${esc(s.name || "")}"></label>
    ${s.name ? "" : `<label class="wide">${t("layer")}<select name="tpl">${L.layers.map(l => `<option value="${esc(l)}" ${l === s.template ? "selected" : ""}>${esc(layerName(l))}</option>`).join("")}</select></label>`}
    <div class="wide"><span class="lbl">Channels (at most 31)</span><div class="members">${names.map(n =>
      `<label><input type="checkbox" value="${esc(n)}" ${mem.has(n) ? "checked" : ""}> ${esc(n)}</label>`).join("")}</div></div>
    <label>Priority channel 1<select name="p1"></select></label><label>Priority channel 2<select name="p2"></select></label>
    <p class="muted small wide">The radio checks a priority channel more often while it scans. Written to Hytera radios; other models keep it in your configuration only.</p>
    <div class="actions"></div>`;
  const pr = s.priority || [];
  const fillPrio = () => {
    const chosen = [...f.querySelectorAll(".members input:checked")].map(i => i.value);
    for (const [i, nm] of [[0, "p1"], [1, "p2"]]) {
      const sel = f[nm], cur = sel.value || pr[i] || "";
      sel.innerHTML = `<option value="">None</option><option value="<selected>">Selected channel</option>` +
        chosen.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
      sel.value = [...sel.options].some(o => o.value === cur) ? cur : "";
    }
  };
  fillPrio();
  f.querySelectorAll(".members input").forEach(i => i.onchange = fillPrio);
  formClose(f);
  const acts = $(".actions", f);
  acts.append(btn(t("save"), async () => {
    if (!f.reportValidity()) return;
    const members = [...f.querySelectorAll(".members input:checked")].map(i => i.value);
    const priority = [f.p1.value || null, f.p2.value || null];
    try {
      await post("/api/scanlist", {template: s.name ? s.template : f.tpl.value, scan: {name: f.name.value.trim(), members, priority}, old_name: s.name || null});
      S.open = null; edited(); refresh();
    } catch (e) { fail(e); }
  }, "primary"));
  acts.append(btn(t("cancel"), () => { S.open = null; render(); }));
  if (s.name) acts.append(btn(t("del"), async () => {
    try { await post("/api/scanlist/delete", {template: s.template, name: s.name}); S.open = null; edited(); refresh(); } catch (e) { fail(e); }
  }, "quiet"));
  return f;
}

// ------------------------------------------------------------------ Contacts: talkgroups and private calls
function renderContacts(main) {
  const K = S.cons, O = S.own;
  if (!K || !O) return;
  main.append(el("div", "banner", `<div class="head"><h1>Contacts</h1></div>
    <p class="muted">A radio gets every contact its channels transmit to, plus the ones marked “every radio”. An “every radio” contact can be left out of one radio.</p>`));
  const c = card("Contacts × radios", K.contacts.length, addButton("contact"));
  if (isOpen("contact", null) && !("back" in S.open)) c.append(contactForm({call_type: "group"}));
  const rows = K.contacts.map(k => ({...k, holds: `${esc(k.dmr_id)} · ${esc(t(k.call_type || "group"))} · ${k.used ? esc(t("used", k.used)) : "no channel"}`}));
  const m = matrix(K.radios, rows, ["Contact", "Number · type · used by"], async (k, radio, on) => {
    try { await post("/api/contact/on", {name: k.name, radio, on}); edited(); refresh(); } catch (e) { fail(e); refresh(); }
  });
  // one more column: every radio
  m.querySelector("thead tr").insertAdjacentHTML("beforeend", "<th>Every radio</th>");
  m.querySelectorAll("tbody tr").forEach((tr, i) => {
    const k = K.contacts[i];
    const td = el("td", "cell");
    const lab = el("label", "cellbox", `<input type="checkbox" ${k.every ? "checked" : ""} aria-label="${esc(k.name)} on every radio">`);
    $("input", lab).onchange = async e => { try { await post("/api/contact/every", {name: k.name, on: e.target.checked}); edited(); refresh(); } catch (err) { fail(err); refresh(); } };
    td.append(lab);
    tr.append(td);
  });
  c.append(m);
  c.append(el("p", "muted small", "“its channels”: a channel on that radio transmits to it, so it stays. Radios without DMR get no contacts."));
  const box = el("details", "group");
  box.open = !!S.groups["contacts|edit"] || (S.open && S.open.kind === "contact" && S.open.name !== null);
  box.ontoggle = () => { S.groups["contacts|edit"] = box.open; };
  box.innerHTML = `<summary>Edit a contact <span class="n">${O.contacts.length}</span></summary>`;
  for (const k of O.contacts) {
    box.append(item(`<span class="what">${esc(k.name)}</span><span class="meta">${esc(k.dmr_id)} · ${k.used ? t("used", k.used) : t(k.call_type)}</span>`, "", "contact", k.name));
    if (isOpen("contact", k.name)) box.append(contactForm(k));
  }
  c.append(box);
  main.append(c);
}

// ------------------------------------------------------------------ Backup / restore
function renderBackup(main) {
  const B = S.backup;
  if (!B) return;
  main.append(el("div", "banner", `<div class="head"><h1>Backup / restore</h1></div>
    <p class="muted">Every read and every write keeps a copy of the radio. Save one as a file, or put one back (you see what changes, then hold to write).</p>`));
  const cards = el("div", "cards");
  for (const r of B.radios) {
    const c = card(r.radio, r.versions.length);
    $("h2", c).insertAdjacentHTML("beforeend", ` <span class="muted small">${esc(r.model || "")}</span>`);
    if (!r.versions.length) c.append(el("p", "muted", "No copies yet: read the radio first."));
    for (const v of r.versions.slice(0, 8)) {
      const open = S.restoreOpen && S.restoreOpen.path === v.path;
      const it = el("div", "item static" + (open ? " open" : ""), `<span class="what">${esc(v.time)}</span><span class="meta">${esc(v.label || "")}</span>`);
      const a = el("a", "btn small", "Save copy…");
      a.href = `/api/backup/file?token=${encodeURIComponent(TOKEN)}&path=${encodeURIComponent(v.path)}`;
      a.setAttribute("download", "");
      it.append(a);
      const put = btn(open ? t("close") : "Put back…", async () => {
        if (open) { S.restoreOpen = null; render(); return; }
        try { S.restoreOpen = {path: v.path, sg: await post("/api/restore", {radio: r.radio, path: v.path})}; render(); } catch (e) { fail(e); }
      });
      if (!r.connected) { put.disabled = true; put.title = "Connect the radio to put a copy back"; }
      it.append(put);
      c.append(it);
      if (open) c.append(restoreBox(S.restoreOpen.sg));
    }
    cards.append(c);
  }
  // your configuration folder
  const cc = card("Your configuration", B.config.length);
  cc.append(el("p", "muted small", "Earlier versions of the files in your configuration folder. Putting one back keeps the current one as a version too."));
  const box = el("details", "group");
  box.open = !!S.groups["backup|config"];
  box.ontoggle = () => { S.groups["backup|config"] = box.open; };
  box.innerHTML = `<summary>Earlier versions <span class="n">${B.config.length}</span></summary>`;
  for (const v of B.config) {
    const it = el("div", "item static", `<span class="what">${esc(v.kind)}/${esc(v.name)}</span><span class="meta">${esc(v.stamp)}${v.exists ? "" : " · deleted"}</span>`);
    it.append(btn("Put back", async () => {
      try { await post("/api/config/restore", {kind: v.kind, name: v.name, stamp: v.stamp}); edited(); refresh(); } catch (e) { fail(e); }
    }));
    box.append(it);
  }
  cc.append(box);
  // a radio file from elsewhere becomes a set of channels
  const f = el("form", "edit");
  f.innerHTML = `<label class="wide">Load a Hytera radio file (a copy from another computer)<input type="file" name="file" required></label>
    <label class="wide">Name for its channels<input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}" placeholder="club-file"></label><div class="actions"></div>`;
  f.onsubmit = e => e.preventDefault();
  $(".actions", f).append(btn("Load", async () => {
    if (!f.reportValidity()) return;
    const file = f.file.files[0];
    const buf = new Uint8Array(await file.arrayBuffer());
    let bin = "";
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    try {
      const r = await post("/api/radiofile", {name: f.name.value, data: btoa(bin)});
      toast(`${r.name}: its channels are now a set. Switch it on per radio in What goes into…`);
      refresh();
    } catch (e) { fail(e); }
  }, "primary"));
  f.append(el("p", "muted small wide", "Nothing is written to a radio: the file's channels, zones, scan lists and contacts become a set you switch on per radio."));
  cc.append(f);
  cards.append(cc);
  main.append(cards);
}

function scopeLabel(ch) {
  if (ch.scope === "all") return `<span class="scope">${t("all")}</span>`;
  if (ch.scope && ch.scope.startsWith("here:")) return `<span class="scope here">${esc(ch.scope.slice(5))}</span>`;
  return "";
}

function channelCard(O) {
  const c = card(t("channels"), O.channels.length, addButton("channel"));
  if (isOpen("channel", null)) c.append(channelForm(O.contacts, {mode: "dmr", timeslot: 1, colour_code: 1, editable_scope: true, scope: "all"}));
  const byFile = {};
  for (const ch of O.channels) (byFile[ch.file] = byFile[ch.file] || []).push(ch);
  for (const [file, rows] of Object.entries(byFile)) {
    const box = el("details", "group");
    const key = "own|" + file;
    box.open = S.groups[key] ?? Object.keys(byFile).length === 1;
    if (S.open && S.open.kind === "channel" && rows.some(x => x.file + "|" + x.name === S.open.name)) box.open = true;
    box.ontoggle = () => { S.groups[key] = box.open; };
    box.innerHTML = `<summary>${esc(t("file", file))} <span class="n">${rows.length}</span></summary>`;
    for (const ch of rows) {
      const id = ch.file + "|" + ch.name;
      box.append(item(`<i class="dot m-${esc(ch.mode)}"></i><span class="what">${esc(ch.name)}</span>${scopeLabel(ch)}
        <span class="meta">${mhz(ch.rx_hz)}${ch.mode === "dmr" ? " TS" + esc(ch.timeslot) : ""} · ${ch.radios.length ? esc(t("used_by", ch.radios.join(", "))) : esc(t("on_none"))}</span>`, ch.radios.length ? "" : "off", "channel", id));
      if (isOpen("channel", id)) box.append(channelForm(O.contacts, ch));
    }
    c.append(box);
  }
  return c;
}

function channelForm(contacts, ch) {
  const f = el("form", "edit");
  f.dataset.mode = ch.mode || "dmr";
  const radios = S.hier ? S.hier.radios : [];
  const scope = ch.scope && ch.scope.startsWith("here:") ? ch.scope.slice(5) : "all";
  const opts = contacts.map(c => `<option ${c.name === ch.tx_contact ? "selected" : ""}>${esc(c.name)}</option>`).join("");
  const admit = f.dataset.mode === "dmr" ? ["Always Allow", "Channel Free", "Color Code Free"] : ["Always Allow", "Channel Free"];
  f.innerHTML = `<label class="wide">${t("name")}<input name="name" maxlength="16" required value="${esc(ch.name || "")}"></label>
    <label>${t("mode")}${seg("mode", ch.mode || "dmr", [["dmr", "DMR"], ["fm", "FM"], ["ysf", "C4FM"], ["dstar", "D-Star"]])}</label>
    <label>${t("rx")}<input name="rx" inputmode="decimal" required pattern="[0-9]+([.,][0-9]+)?" value="${mhz(ch.rx_hz)}"></label>
    <label>${t("tx")}<input name="tx" inputmode="decimal" placeholder="= RX" pattern="[0-9]+([.,][0-9]+)?" value="${ch.tx_hz && ch.tx_hz !== ch.rx_hz ? mhz(ch.tx_hz) : ""}"></label>
    <label class="d">${t("cc")}<input name="cc" type="number" min="0" max="15" value="${esc(ch.colour_code ?? 1)}"></label>
    <label class="d">${t("ts")}<select name="ts"><option ${ch.timeslot == 1 ? "selected" : ""}>1</option><option ${ch.timeslot == 2 ? "selected" : ""}>2</option></select></label>
    <label class="d">${t("contact")}<select name="contact"><option value=""></option>${opts}<option value="__new">${t("new_tg")}</option></select></label>
    <label class="a">${t("tone")}<input name="tone" placeholder="88.5" value="${esc(ch.tx_tone || "")}"></label>
    <details class="wide adv"${ch.power === "low" || ch.rx_only || ch.tot_s ? " open" : ""}><summary>${t("adv")}</summary><div class="advrow">
      <label>${t("power")}${seg("power", ch.power || "high", [["high", t("high")], ["low", t("low")]])}</label>
      <label>${t("tot")}<input name="tot" type="number" min="0" max="555" value="${esc(ch.tot_s ?? "")}" placeholder="—"></label>
      <label>${t("admit")}<select name="admit"><option value=""></option>${admit.map(a => `<option ${a === ch.tx_admit ? "selected" : ""}>${a}</option>`).join("")}</select></label>
      <label class="row"><input type="checkbox" name="rxo" ${ch.rx_only ? "checked" : ""}> ${t("rx_only")}</label></div></details>
    ${ch.editable_scope === false ? "" : `<label class="wide">${t("for_")}<select name="scope"><option value="all" ${scope === "all" ? "selected" : ""}>${t("all")}</option>${radios.map(r => `<option value="${esc(r)}" ${scope === r ? "selected" : ""}>${t("here")}: ${esc(r)}</option>`).join("")}</select></label>`}
    <div class="actions"></div>`;
  formClose(f);
  f.contact.onchange = () => { if (f.contact.value === "__new") { S.open = {kind: "contact", name: null, back: ch.name ? ch.file + "|" + ch.name : null}; render(); } };
  const acts = $(".actions", f);
  acts.append(btn(t("save"), async () => {
    if (!f.reportValidity()) return;
    const mode = f.dataset.mode, rx = Math.round(parseFloat(f.rx.value.replace(",", ".")) * 1e6);
    const tx = f.tx.value ? Math.round(parseFloat(f.tx.value.replace(",", ".")) * 1e6) : rx;
    const body = {name: f.name.value.trim(), mode, rx_hz: rx, tx_hz: tx};
    if (mode === "dmr") Object.assign(body, {colour_code: +f.cc.value, timeslot: +f.ts.value, tx_contact: f.contact.value || undefined});
    else if (mode === "fm" && f.tone.value) body.tx_tone = f.tone.value;
    const pw = $(".seg[data-name=power]", f).dataset.value;
    if (pw === "low" || ch.power) body.power = pw;
    if (f.tot.value !== "") body.tot_s = +f.tot.value;
    if (f.admit.value) body.tx_admit = f.admit.value;
    if (f.rxo.checked || ch.rx_only !== undefined) body.rx_only = f.rxo.checked;
    if (ch.tags) body.tags = ch.tags;
    const sc = f.scope ? f.scope.value : "all";
    try {
      await post("/api/channel", {radio: sc === "all" ? (S.radio || "") : sc, channel: body, scope: sc === "all" ? "all" : "here",
        old_name: ch.name || null, file: ch.file || null});
      S.groups["own|" + (ch.file || "dashboard")] = true;          // show where it went
      S.open = null; edited(); refresh();
    } catch (e) { fail(e); }
  }, "primary"));
  acts.append(btn(t("cancel"), () => { S.open = null; render(); }));
  if (ch.name) acts.append(btn(t("del"), async () => {
    try { await post("/api/channel/delete", {name: ch.name, file: ch.file}); S.open = null; edited(); refresh(); } catch (e) { fail(e); }
  }, "quiet"));
  const sync = () => {
    f.querySelectorAll(".d").forEach(e => e.hidden = f.dataset.mode !== "dmr");
    f.querySelectorAll(".a").forEach(e => e.hidden = f.dataset.mode !== "fm");      // tones: FM only
  };
  wireSeg(f, (name, v) => { if (name === "mode") { f.dataset.mode = v; sync(); } });
  sync();
  return f;
}

function layerName(tpl) {
  if (tpl === "alle-radios") return t("all");
  if (tpl.endsWith("-eigen")) return t("here") + ": " + tpl.slice(0, -6);
  return tpl;
}

function zoneCard(O) {
  const c = card(t("zones"), O.zones.length, addButton("zone"));
  if (isOpen("zone", null)) c.append(zoneForm(O, {members: [], scan: true, template: "alle-radios"}));
  for (const z of O.zones) {
    const id = z.template + "|" + z.name;
    c.append(item(`<span class="what">${esc(z.name)}</span><span class="scope">${esc(layerName(z.template))}</span><span class="meta">${z.members.length}${z.scan ? " · scan" : ""}${z.roam ? " · roam" : ""}</span>`, "", "zone", id));
    if (isOpen("zone", id)) c.append(zoneForm(O, z));
  }
  return c;
}

function zoneForm(O, z) {
  const f = el("form", "edit");
  const mem = new Set(z.members);
  const names = [...new Set(O.channels.map(ch => ch.name))];
  f.innerHTML = `<label class="wide">${t("name")}<input name="name" maxlength="16" required value="${esc(z.name || "")}"></label>
    ${z.name ? "" : `<label class="wide">${t("layer")}<select name="tpl">${O.layers.map(l => `<option value="${esc(l)}" ${l === z.template ? "selected" : ""}>${esc(layerName(l))}</option>`).join("")}</select></label>`}
    <div class="wide"><span class="lbl">${t("members")}</span><div class="members">${names.map(n =>
      `<label><input type="checkbox" value="${esc(n)}" ${mem.has(n) ? "checked" : ""}> ${esc(n)}</label>`).join("")}</div></div>
    <div class="wide checks">
      <label class="row"><input type="checkbox" name="scan" ${z.scan !== false ? "checked" : ""}> ${t("scan")}</label>
      <label class="row"><input type="checkbox" name="roam" ${z.roam ? "checked" : ""}> ${t("roam")}</label></div>
    <div class="actions">${z.name ? `<span class="scope">${esc(layerName(z.template))}</span>` : ""}</div>`;
  formClose(f);
  const acts = $(".actions", f);
  acts.append(btn(t("save"), async () => {
    if (!f.reportValidity()) return;
    const members = [...f.querySelectorAll(".members input:checked")].map(i => i.value);
    try {
      await post("/api/zone", {template: z.name ? z.template : f.tpl.value, zone: {name: f.name.value.trim(), members, scan: f.scan.checked, roam: f.roam.checked},
        old_name: z.name || null});
      S.open = null; edited(); refresh();
    } catch (e) { fail(e); }
  }, "primary"));
  acts.append(btn(t("cancel"), () => { S.open = null; render(); }));
  if (z.name) acts.append(btn(t("del"), async () => {
    try { await post("/api/zone/delete", {template: z.template, name: z.name}); S.open = null; edited(); refresh(); } catch (e) { fail(e); }
  }, "quiet"));
  return f;
}

function contactCard(O) {
  const c = card(t("talkgroups"), O.contacts.length, addButton("contact"));
  if (isOpen("contact", null)) c.append(contactForm({call_type: "group"}));
  for (const k of O.contacts) {
    c.append(item(`<span class="what">${esc(k.name)}</span><span class="meta">${esc(k.dmr_id)} · ${k.used ? t("used", k.used) : t(k.call_type)}</span>`, "", "contact", k.name));
    if (isOpen("contact", k.name)) c.append(contactForm(k));
  }
  return c;
}

function contactForm(k) {
  const f = el("form", "edit");
  f.innerHTML = `<label>${t("name")}<input name="name" maxlength="16" required value="${esc(k.name || "")}"></label>
    <label>${t("dmr_id")}<input name="id" type="number" min="1" max="16776415" required value="${esc(k.dmr_id ?? "")}"></label>
    <label>${t("call_type")}<select name="ct">${["group", "private", "all-call"].map(v => `<option value="${v}" ${v === k.call_type ? "selected" : ""}>${t(v)}</option>`).join("")}</select></label>
    <div class="actions"></div>`;
  formClose(f);
  const back = S.open && S.open.back;
  const acts = $(".actions", f);
  acts.append(btn(t("save"), async () => {
    if (!f.reportValidity()) return;
    try {
      await post("/api/contact", {contact: {name: f.name.value.trim(), dmr_id: +f.id.value, call_type: f.ct.value}, old_name: k.name || null, file: k.file || null});
      S.open = back !== undefined ? {kind: "channel", name: back} : null; edited(); refresh();
    } catch (e) { fail(e); }
  }, "primary"));
  acts.append(btn(t("cancel"), () => { S.open = back !== undefined ? {kind: "channel", name: back} : null; render(); }));
  if (k.name) {
    const del = btn(t("del"), async () => {
      try { await post("/api/contact/delete", {name: k.name, file: k.file}); S.open = null; edited(); refresh(); } catch (e) { fail(e); }
    }, "quiet");
    if (k.used) { del.disabled = true; del.title = t("used", k.used); }
    acts.append(del);
  }
  return f;
}

// ------------------------------------------------------------------ tab 2: repeaters (public lists, your corrections, the map)
const REP_MODES = [["dmr", "DMR"], ["fm", "FM"], ["ysf", "C4FM (YSF)"], ["dstar", "D-Star"]];
function renderRepeaters(main) {
  const f = el("form", "inline banner");
  f.onsubmit = e => { e.preventDefault(); goBtn.click(); };
  f.innerHTML = `<label>${t("near")}<input name="near" required value="${esc(localStorage.getItem("near") || "")}" placeholder="JO21ef"></label>
    <label>${t("radius")}<input name="radius" type="number" min="1" max="300" value="${esc(localStorage.getItem("radius") || 40)}" class="num"></label>
    ${REP_MODES.map(([k, l]) => `<label class="row">${l} <input type="checkbox" name="${k}" ${(localStorage.getItem("modes") || "dmr,fm,ysf,dstar").split(",").includes(k) ? "checked" : ""}></label>`).join("")}`;
  const goBtn = btn(t("search"), async () => {
    if (!f.reportValidity()) return;
    localStorage.setItem("near", f.near.value); localStorage.setItem("radius", f.radius.value);
    const on = REP_MODES.map(([k]) => k).filter(k => f[k].checked);
    localStorage.setItem("modes", on.join(","));
    const modes = on.join(",").toUpperCase();
    out.innerHTML = "…";
    try { S.reps = await get(`/api/repeaters?near=${encodeURIComponent(f.near.value)}&radius=${f.radius.value}&modes=${modes}`); S.sel = null; render(); }
    catch (e) { fail(e); out.innerHTML = ""; }
  }, "primary");
  f.append(goBtn);
  main.append(f);
  const out = el("div", "out");
  main.append(out);
  if (S.reps) renderMap(out);
  if (S.lists) main.append(listCards(S.lists));
}

function listCards(Lst) {
  const cards = el("div", "cards gap");
  const lc = card(t("public_lists"), Lst.lists.length);
  for (const x of Lst.lists) {
    const row = el("div", "item setrow", `<span class="what">${esc(x.template)}</span>
      <span class="meta">${x.channels} · ${esc(t("regions", x.regions.length))}${x.excluded ? " · " + esc(t("excluded", x.excluded)) : ""} · ${x.radios.length ? esc(t("used_by", x.radios.join(", "))) : esc(t("on_none"))}</span>`);
    row.append(setActions(x));
    if (isOpen("set", x.template)) row.append(setForm(x));
    lc.append(row);
  }
  if (!Lst.lists.length) lc.append(el("p", "muted", "—"));
  lc.append(btn(t("to_program") + " →", () => go("program"), "link"));
  cards.append(lc);
  const contacts = (S.own && S.own.contacts) || [];
  const byFile = {};
  for (const ch of Lst.channels) (byFile[ch.file] = byFile[ch.file] || []).push(ch);
  const corr = card(t("corrections"), Lst.channels.filter(c => c.correction_of || !Object.keys(byFile).some(f => f !== c.file && byFile[f].some(o => o.name === c.name))).length);
  for (const [file, rows] of Object.entries(byFile)) {
    const box = el("details", "group");
    const key = "rep|" + file;
    box.open = !!S.groups[key] || (S.open && S.open.kind === "rchan" && rows.some(x => x.file + "|" + x.name === S.open.name));
    box.ontoggle = () => { S.groups[key] = box.open; };
    const nc = rows.filter(c => c.correction_of).length;
    box.innerHTML = `<summary>${esc(t("file", file))} <span class="n">${rows.length}${nc ? " · " + esc(t("correction_of", nc)) : ""}</span></summary>`;
    for (const ch of rows) {
      const id = ch.file + "|" + ch.name;
      box.append(item(`<i class="dot m-${esc(ch.mode)}"></i><span class="what">${esc(ch.name)}</span>${ch.correction_of ? `<span class="scope here">${esc(t("correction_of", ch.correction_of))}</span>` : ""}
        <span class="meta">${mhz(ch.rx_hz)}${ch.tx_tone ? " · " + esc(ch.tx_tone) : ""}</span>`, "", "rchan", id));
      if (isOpen("rchan", id)) box.append(channelForm(contacts, {...ch, editable_scope: false}));
    }
    corr.append(box);
  }
  cards.append(corr);
  return cards;
}

function renderMap(out) {
  const R = S.reps.repeaters, rad = S.reps.radius_km;
  const fit = (r, x) => (x.modes || ["dmr", "fm"]).includes(r.mode.toLowerCase()) &&
    (x.bands_mhz || (x.band_mhz ? [x.band_mhz] : [])).some(b => r.output_hz / 1e6 >= b[0] && r.output_hz / 1e6 <= b[1]);
  const counts = S.state.radios.filter(x => x.band_mhz).map(x => `${esc(x.radio)}: ${R.filter(r => fit(r, x)).length}`).join(" · ");
  const W = 600, c = W / 2, k = (W / 2 - 20) / rad;
  // own projection (no map tiles: nothing leaves this machine), centred on the search position
  const ctr = parseCentre(S.reps.near) || (R.length ? [R[0].lat, R[0].lon] : [0, 0]);
  const xy = r => {
    const dx = (r.lon - ctr[1]) * 111.32 * Math.cos(ctr[0] * Math.PI / 180), dy = (r.lat - ctr[0]) * 110.57;
    return [c + dx * k, c - dy * k];
  };
  const rings = [10, 25, 50, 100, 200].filter(x => x < rad).concat([rad]);
  let svg = `<svg viewBox="0 0 ${W} ${W}" role="img" aria-label="map">` +
    rings.map(x => `<circle class="ring" cx="${c}" cy="${c}" r="${x * k}"></circle><text class="ringl" x="${c + 4}" y="${c - x * k + 12}">${x} km</text>`).join("") +
    `<circle class="me" cx="${c}" cy="${c}" r="4"></circle>`;
  R.forEach((r, i) => { const [x, y] = xy(r); svg += `<circle class="rpt m-${r.mode.toLowerCase()} ${S.sel === i ? "sel" : ""}" data-i="${i}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="6"><title>${esc(r.callsign)}</title></circle>`; });
  svg += "</svg>";
  out.innerHTML = `<div class="grid2"><div class="map">${svg}</div><div class="card rlist"><h2>${R.length} repeaters</h2>
    <p class="muted">${t("fits")} ${counts}</p><div class="pick"></div><div class="list">${R.map((r, i) => `<div class="item${S.sel === i ? " open" : ""}" data-i="${i}" tabindex="0"><i class="dot m-${r.mode.toLowerCase()}"></i>
    <span class="what">${esc(r.callsign)} <span class="muted">${esc(r.town || "")}</span></span><span class="meta">${mhz(r.output_hz)} · ${r.distance_km} km</span></div>`).join("")}</div>
    <p class="muted gap">${t("source")}: ${Object.values(S.reps.sources).map(esc).join("; ")}</p></div></div>`;
  out.querySelectorAll("[data-i]").forEach(e => e.onclick = () => { const i = +e.dataset.i; S.sel = S.sel === i ? null : i; render(); });
  if (S.sel !== null && R[S.sel]) {
    const r = R[S.sel], box = $(".pick", out);
    const lists = (S.lists ? S.lists.lists.map(x => x.template) : []);
    if (!lists.includes("repeaters-eigen")) lists.unshift("repeaters-eigen");
    box.className = "pick banner";
    box.innerHTML = `<b>${esc(r.callsign)}</b> ${esc(r.mode)} ${mhz(r.output_hz)} / ${mhz(r.input_hz)} ${r.colour_code != null ? "CC" + r.colour_code : ""} ${esc(r.ctcss_access || "")}
      <div class="inline gap"><label>${t("list")}<select name="list">${lists.map(l => `<option ${l === "repeaters-eigen" ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <label>${t("zone_opt")}<input name="zone" maxlength="16" value="${esc(r.area || "")}"></label></div>`;
    const x = closeX(() => { S.sel = null; render(); });
    x.classList.add("corner");
    box.prepend(x);
    $(".inline", box).append(btn(t("add_rpt"), async () => {
      try {
        const res = await post("/api/repeaters/add", {repeater: r, zone: $("input[name=zone]", box).value || null, list: $("select[name=list]", box).value});
        S.staged = null;
        toast(`${res.added.join(", ")} — ${t("added_to", res.list)}`, {label: t("to_program"), run: () => go("program")});
        refresh();
      } catch (e) { fail(e); }
    }, "primary"));
  }
}

function parseCentre(s) {
  const m = /^\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*$/.exec(s || "");
  if (m) return [+m[1], +m[2]];
  const l = /^([A-R]{2})(\d{2})([A-X]{2})?/i.exec((s || "").trim());
  if (!l) return null;
  const A = l[1].toUpperCase(), lon = (A.charCodeAt(0) - 65) * 20 - 180 + (+l[2][0]) * 2, lat = (A.charCodeAt(1) - 65) * 10 - 90 + (+l[2][1]);
  if (!l[3]) return [lat + .5, lon + 1];
  const B = l[3].toUpperCase();
  return [lat + (B.charCodeAt(1) - 65) / 24 + 1 / 48, lon + (B.charCodeAt(0) - 65) / 12 + 1 / 24];
}

// ------------------------------------------------------------------ live: what the agent (or anyone) changes shows here
// The page asks every 2.5 s for a short hash of the folder and the radios; only when it changed does it fetch again.
// An open form is not overwritten (the update waits until it closes); a diff on screen is marked stale, and the
// server refuses its write key anyway.
async function watch() {
  if (document.hidden || S.busy || S.job && S.job.state === "running") return;
  S.busy = true;
  try {
    const {version} = await get("/api/version");
    if (S.version && version !== S.version) {
      if (S.staged) { S.staged.stale = true; S.version = version; render(); }
      else if (S.open || S.menu || S.restoreOpen || document.querySelector(".hold.go, .set .choose")) { S.pendingUpdate = true; renderSide(); }
      else await refresh();
    }
  } catch (e) { /* the dashboard was stopped: keep the last view */ }
  S.busy = false;
}
setInterval(watch, 2500);
document.addEventListener("visibilitychange", watch);

// ------------------------------------------------------------------ keep open: heartbeat, bye, the switch top right
async function beat() {
  try {
    S.keep = await post("/api/alive", {page: PAGE, visible: !document.hidden});
    renderKeep();
  } catch (e) { /* stopped */ }
}
setInterval(beat, 5000);
document.addEventListener("visibilitychange", beat);
window.addEventListener("pagehide", () => navigator.sendBeacon("/api/bye", new Blob([JSON.stringify({page: PAGE, token: TOKEN})], {type: "application/json"})));

function renderKeep() {
  const k = $("#keep");
  if (!k || !S.keep) return;
  k.hidden = false;
  k.setAttribute("aria-pressed", S.keep.keep_open);
  k.title = t("keep_open_tip");
  k.innerHTML = `<i></i>${t("keep_open")}`;
  const note = $("#notice");
  if (!S.keep.keep_open && S.keep.off_reason && S.keep.off_reason !== "turned off in the page" && !note.dataset.shown) {
    note.dataset.shown = "1";
    showNotice(t("keep_off", S.keep.off_reason));
  }
}
async function setKeep(on) {
  try { S.keep = await post("/api/keep_open", {on}); renderKeep(); } catch (e) { fail(e); }
}
function showNotice(text, action) {
  const n = $("#notice");
  n.hidden = false;
  n.innerHTML = `<span>${esc(text)}</span>`;
  if (action) n.append(btn(action.label, action.run));
  n.append(closeX(() => { n.hidden = true; }));
}
$("#keep").onclick = () => setKeep(!(S.keep && S.keep.keep_open));
if (new URLSearchParams(location.search).has("reopened")) {
  history.replaceState(null, "", "/");
  showNotice(t("reopened"), {label: t("turn_off"), run: () => { setKeep(false); $("#notice").hidden = true; }});
}

// ------------------------------------------------------------------ frame
function render() {
  if (S.pendingUpdate && !S.open && !S.menu && !S.restoreOpen) { S.pendingUpdate = false; refresh(); return; }
  renderSide();
  const main = $("#main");
  if (main.querySelector(".hold.go")) return;   // never re-render under a held button
  const y = window.scrollY;
  main.innerHTML = "";
  if (!S.state) return;
  renderStrip();
  if (S.tab === "own" || S.tab === "repeaters") main.append(channelSubtabs());
  if (S.tab === "radios") renderRadios(main);
  else if (S.tab === "repeaters") renderRepeaters(main);
  else if (S.tab === "own") renderOwn(main);
  else if (S.tab === "zones") renderZones(main);
  else if (S.tab === "scan") renderScan(main);
  else if (S.tab === "contacts") renderContacts(main);
  else if (S.tab === "backup") renderBackup(main);
  else renderProgram(main);
  window.scrollTo(0, y);
}

// Channels: one tab, two sources (own channels, repeater lists)
function channelSubtabs() {
  const bar = el("div", "subtabs");
  const nOwn = S.own ? S.own.channels.filter(c => !c.role || c.role !== "repeaters").length : "";
  bar.innerHTML = `<button type="button" data-sub="own" aria-pressed="${S.tab === "own"}">Own channels${nOwn !== "" ? ` <small>${nOwn}</small>` : ""}</button>
    <button type="button" data-sub="repeaters" aria-pressed="${S.tab === "repeaters"}">From repeaters</button>
    <span class="muted small">All channels, wherever they come from. Zones put them in folders; radios get them.</span>`;
  bar.querySelectorAll("[data-sub]").forEach(b => b.onclick = () => go(b.dataset.sub));
  return bar;
}

// One line that says what waits: radios with changes ready (not on the write view itself)
function renderStrip() {
  const box = $("#strip");
  const ch = (S.state ? S.state.radios : []).filter(r => r.status === "changes");
  if (!ch.length || S.tab === "program") { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="strip"><span><b>${ch.length} radio${ch.length > 1 ? "s" : ""}</b> ${ch.length > 1 ? "have" : "has"} changes ready: ${ch.map(r => esc(r.radio)).join(", ")}.</span></div>`;
  $(".strip", box).append(btn("Review and write", () => go("program", {radio: ch[0].radio}), "primary"));
}

function syncTabs() {
  const on = S.tab === "program" ? "radios" : S.tab === "repeaters" ? "own" : S.tab;
  document.querySelectorAll(".tabs button").forEach(x => x.setAttribute("aria-selected", x.dataset.tab === on));
}
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => go(b.dataset.tab));
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  $("#toast").hidden = true;
  const choose = document.querySelector(".set .choose");
  if (choose) { render(); return; }
  if (S.open || S.menu || S.sel !== null || S.restoreOpen) { closeAll(); return; }
  if (S.staged) { S.staged = null; render(); return; }
  document.querySelectorAll("details[open]").forEach(d => { if (!d.classList.contains("group")) d.open = false; });
});
refresh();
beat();

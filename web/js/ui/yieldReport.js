// Top-bar reports: click a national stat (registered residents, unemployment) for a dropdown with its definition and
// the governorate leaderboards.
//
// The first half is pure data (statDefs, buildReport): plain objects from nation.json and states.json, no DOM, so it is
// easy to check from the console (`window.__app.reports`). The second half renders.
import { compact, esc, int, pct } from "../format.js";
import { t, num } from "../i18n.js";
import { icon } from "./icon.js";

const TOP = 11;
// A related map lens for some reports (shown only when lenses.json has it).
const LENS_FOR = { population: "pop_density", unemployment: "unemployment" };
const advisorApp = () => null;

const fin = Number.isFinite;
export const signedPct = (g, d = 1) => (fin(g) ? `${g >= 0 ? "+" : "\u2212"}${num(Math.abs(g * 100), d)}%` : "\u2013");

// Counts to three significant figures (leaderboards: 1.12M vs 1.11M rather than 1.1M twice).
const UNIT3 = ["T", "B", "M", "K"];
export function count3(n) {
  if (!fin(n)) return "\u2013";
  const a = Math.abs(n);
  const sig = (d, unit) => num(n / d, a / d >= 100 ? 0 : a / d >= 10 ? 1 : 2) + unit;
  if (a >= 1e12) return sig(1e12, UNIT3[0]);
  if (a >= 1e9) return sig(1e9, UNIT3[1]);
  if (a >= 1e6) return sig(1e6, UNIT3[2]);
  if (a >= 1e4) return sig(1e3, UNIT3[3]);
  return int(n);
}

// Formats a value of a stat ("rate" is a 0..1 share, anything else a compact count).
export function fmtStat(def, v) {
  if (!fin(v)) return "\u2013";
  if (def.unit === "rate") return pct(v);
  return compact(v);
}

// Every top-bar stat in display order: registered residents, unemployment.
export function statDefs(nation) {
  const n = nation?.nation || {};
  const defs = [
    { key: "population", name: t("Registered residents"), iconId: "pop", emoji: "\ud83d\udc65", color: "#e0a060", unit: "count", value: n.population ?? null,
      description: n.pop_date ? t("Omanis and expatriates registered in Oman at the end of {when}.", { when: String(n.pop_date) })
        : t("Omanis and expatriates registered in Oman.") },
  ];
  if (fin(n.unemployment)) {
    defs.push({ key: "unemployment", name: t("Unemployment"), iconId: "unemployment", emoji: "\ud83d\ude10", color: "#d9823b", unit: "rate", value: n.unemployment,
      description: n.unemployment_date ? t("Share of the labour force looking for work, both sexes, {when}.", { when: String(n.unemployment_date) })
        : t("Share of the labour force looking for work, both sexes.") });
  }
  return defs;
}

const defIcon = (def, size) => icon(def.iconId, def.emoji, { size });

/**
 * The report of one top-bar stat: {key, def, totalText, context[], definition, source, breakdown, boards, lens}.
 * boards.modes: [{id, label, hint, states: [{rank, name, sub, text, value, kind, ref}], metros: []}].
 */
export function buildReport(key, { nation, states, lenses } = {}) {
  const def = statDefs(nation).find((d) => d.key === key);
  if (!def) return null;
  const n = nation.nation;
  const st = (states || []).map((s, k) => ({ s, k }));
  const rank = (rows) => rows.sort((a, b) => b.value - a.value).map((r, k) => ({ ...r, rank: k + 1 }));
  const row = ({ s, k }, value, text, sub) => ({ kind: "state", ref: String(k), name: s.name, sub, text, value, exact: text });
  const rep = { key, def, totalText: fmtStat(def, def.value), context: [], definition: def.description, source: t(nation.vintage || ""),
    breakdown: null, boards: { modes: [], statesNote: "" }, lens: null };
  if (key === "population") {
    if (fin(n.omani) && fin(n.expatriate)) {
      rep.breakdown = { title: t("Omani and expatriate"), groups: [{ rows: [
        { label: t("Omani"), value: n.omani, text: count3(n.omani) },
        { label: t("Expatriate"), value: n.expatriate, text: count3(n.expatriate) } ] }] };
    }
    if (fin(n.growth)) rep.context.push(n.growth_to
      ? t("Change from the end of {from} to {to}: {change}", { from: String(n.growth_years?.[0]), to: String(n.growth_to), change: signedPct(n.growth) })
      : t("Change {from}-{to}: {change}", { from: n.growth_years?.[0], to: n.growth_years?.[1], change: signedPct(n.growth) }));
    const all = (field) => st.filter(({ s }) => fin(s[field]));
    rep.boards.modes = [
      { id: "abs", label: t("Residents"), hint: n.pop_date ? t("Registered residents of each governorate at the end of {when}.", { when: String(n.pop_date) }) : t("Registered residents of each governorate."),
        states: rank(all("population").map((x) => row(x, x.s.population, count3(x.s.population), null))), metros: [] },
      { id: "share", label: t("Expatriate share"), hint: t("Share of expatriates among registered residents."),
        states: rank(all("expat_share").map((x) => row(x, x.s.expat_share, pct(x.s.expat_share, 0), null))), metros: [] },
      { id: "growth", label: t("Change"), hint: t("Change in registered residents since 2023."),
        states: rank(all("growth").map((x) => row(x, x.s.growth, signedPct(x.s.growth), null))), metros: [] },
    ];
  } else if (key === "unemployment") {
    const all = st.filter(({ s }) => fin(s.unemployment));
    rep.boards.modes = [{ id: "abs", label: t("Rate"), hint: n.unemployment_date ? t("Share of the labour force looking for work, by governorate, {when}.", { when: String(n.unemployment_date) }) : t("Share of the labour force looking for work, by governorate."),
      states: rank(all.map((x) => row(x, x.s.unemployment, pct(x.s.unemployment, 1), null))), metros: [] }];
  }
  const lensId = LENS_FOR[key];
  const lens = lensId && (lenses || []).find((l) => l.id === lensId);
  if (lens) rep.lens = { id: lens.id, name: t(lens.short_name || lens.name), unit: t(lens.unit || "") };
  return rep;
}

function barsHtml(bd, expanded) {
  const all = bd.groups.flatMap((g) => g.rows);
  const max = Math.max(0, ...all.map((r) => Math.abs(r.value)));
  return bd.groups.map((g) => g.rows.map((r) => {
    const w = max > 0 ? (Math.abs(r.value) / max) * 100 : 0;
    return `<div class="yr-bar noic" title="${esc(r.label)} \u00b7 ${esc(r.text)}"><span class="yr-bl">${esc(r.label)}</span>
      <span class="yr-bv">${esc(r.text)}</span><span class="yr-track"><i style="width:${w.toFixed(1)}%"></i></span></div>`;
  }).join("")).join("");
}

function boardHtml(rows) {
  if (!rows?.length) return `<p class="muted yr-empty">${esc(t("No data."))}</p>`;
  const max = Math.max(0, ...rows.map((r) => Math.abs(r.value)));
  return `<ol class="yr-list">${rows
    .map((r) => {
      const w = max > 0 ? (Math.abs(r.value) / max) * 100 : 0;
      return `<li><button class="yr-row" data-kind="${r.kind}" data-ref="${esc(r.ref)}" title="${esc(t("Open {name}", { name: r.name }))}">
        <span class="yr-rk">${r.rank}</span>
        <span class="yr-nm">${esc(r.name)}${r.sub ? ` <span class="muted">${esc(r.sub)}</span>` : ""}</span>
        <span class="yr-v">${esc(r.text)}</span>
        <span class="yr-track"><i style="width:${w.toFixed(1)}%"></i></span></button></li>`;
    })
    .join("")}</ol>`;
}

/**
 * Wire the top-bar buttons (rendered by topbar.js with data-report="<key>") to the dropdown #yield-report.
 * opts: {nation, states, cities, lenses (array), lensVintage, onState(index), onCity(city), onLens(lensId)}
 */
export function initYieldReports(opts) {
  const bar = document.getElementById("yields");
  const pop = document.getElementById("yield-report");
  const none = { open() {}, close() {}, toggle() {}, get isOpen() { return false; }, build: () => null };
  if (!bar || !pop) return none;
  const data = { nation: opts.nation, states: opts.states, cities: opts.cities, lenses: opts.lenses, lensVintage: opts.lensVintage };
  const cityById = new Map((opts.cities || []).map((c) => [String(c.id), c]));
  const cache = new Map();
  const build = (key) => {
    if (!cache.has(key)) cache.set(key, buildReport(key, data));
    return cache.get(key);
  };
  let current = null; // {key, btn, rep}
  let tab = opts.states?.length ? "states" : "metros"; // remembered across reports
  let mode = "abs";
  let expanded = false;

  const buttons = () => [...bar.querySelectorAll("[data-report]")];
  const isMobile = () => matchMedia("(max-width: 700px)").matches;

  function position() {
    if (!current) return;
    const top = document.getElementById("topbar")?.getBoundingClientRect().bottom ?? 40;
    pop.style.top = Math.round(top) + (isMobile() ? 0 : 6) + "px";
    if (isMobile()) {
      pop.style.left = "";
      return;
    }
    const r = current.btn.getBoundingClientRect();
    const w = pop.offsetWidth || 440;
    const left = Math.max(8, Math.min(innerWidth - w - 8, r.left - 14));
    pop.style.left = Math.round(left) + "px";
  }

  function render() {
    const { rep } = current;
    const def = rep.def;
    const modes = rep.boards.modes;
    if (!modes.some((m) => m.id === mode)) mode = modes[0]?.id || "abs";
    const m = modes.find((x) => x.id === mode);
    const hasStates = modes.some((x) => x.states.length), hasMetros = modes.some((x) => x.metros.length);
    if (tab === "states" && !hasStates && hasMetros) tab = "metros";
    pop.style.setProperty("--yc", def.color || "var(--gold-bright)");
    pop.innerHTML = `
      <div class="yr-head">
        <span class="yr-ic" style="color:${esc(def.color)}">${defIcon(def, 26)}</span>
        <div class="yr-titles"><div class="yr-kind">${esc(t("Report for Oman"))}</div><h2 id="yr-title">${esc(def.name)}</h2></div>
        <button class="icon-btn yr-close" aria-label="${esc(t("Close report (Esc)"))}" title="${esc(t("Close (Esc)"))}">${icon("close", "\u2715", { size: 12 })}</button>
      </div>
      <div class="yr-total"><b style="color:${esc(def.color)}">${esc(rep.totalText)}</b>
        ${rep.context.length ? `<ul class="yr-ctx">${rep.context.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}</div>
      ${rep.definition ? `<p class="yr-def">${esc(rep.definition)}</p>` : ""}
      ${rep.source ? `<div class="yr-src">${esc(t("Source: {source}", { source: rep.source }))}</div>` : ""}
      ${rep.breakdown ? `<section class="yr-sec"><h3>${esc(rep.breakdown.title)}</h3>
        ${rep.breakdown.note ? `<p class="yr-note">${esc(rep.breakdown.note)}</p>` : ""}
        <div class="yr-bars">${barsHtml(rep.breakdown, expanded)}</div></section>` : ""}
      ${modes.length ? `<section class="yr-sec"><h3>${esc(t("Leaderboards"))}</h3>
        <div class="yr-controls">
          <div class="yr-tabs" role="tablist" aria-label="${esc(t("Areas"))}">
            <button role="tab" id="yr-tab-states" data-tab="states" aria-controls="yr-board" aria-selected="${tab === "states"}" tabindex="${tab === "states" ? 0 : -1}" ${hasStates ? "" : "disabled"}>${esc(t("Governorates"))}</button>
            <button role="tab" id="yr-tab-metros" data-tab="metros" aria-controls="yr-board" aria-selected="${tab === "metros"}" tabindex="${tab === "metros" ? 0 : -1}" ${hasMetros ? "" : "disabled"}>${esc(t("Seats"))}</button>
          </div>
          ${modes.length > 1 ? `<div class="yr-modes" role="group" aria-label="${esc(t("Ranking"))}">${modes
            .map((x) => `<button data-mode="${x.id}" aria-pressed="${x.id === mode}">${esc(x.label)}</button>`).join("")}</div>` : ""}
        </div>
        <p class="yr-note yr-hint">${esc(hintText(m))}</p>
        <div id="yr-board" role="tabpanel" aria-labelledby="yr-tab-${tab}">${boardHtml(m?.[tab])}</div></section>` : ""}
      ${rep.lens ? `<div class="yr-foot"><p class="yr-note yr-lens-note">${esc(t("Related measure, not this total: {measure}.", { measure: (rep.lens.unit || rep.lens.name) + (rep.lens.vintage ? ` (${rep.lens.vintage})` : "") }))}</p>
        <button class="btn yr-lens" data-lens="${esc(rep.lens.id)}">${icon("layers", "\ud83d\uddfa\ufe0f", { size: 14 })}${esc(t("Related map: {lens} lens", { lens: rep.lens.name }))}</button></div>` : ""}
      ${advisorButtons(rep.key)}`;
  }

  // "Open advisor" buttons (ext/advisors): a full dashboard on the report's subject.
  function advisorButtons(key) {
    const list = advisorApp() ? ADVISOR_FOR[key] || [] : [];
    if (!list.length) return "";
    return `<div class="yr-foot yr-adv">${list.map((a) => `<button class="btn yr-advisor" data-advisor="${esc(a.id)}"${a.industry ? ` data-industry="${esc(a.industry)}"` : ""}
      title="${esc(t("Open the {advisor} advisor: charts, tables and the map linked together", { advisor: a.label.replace(/ \(.*\)$/, "") }))}">${icon("g-people", "\ud83d\udc65", { size: 14 })}${esc(t("Open advisor: {advisor}", { advisor: a.label }))}</button>`).join("")}</div>`;
  }

  // The ranking's hint, plus (on the States tab) which states are ranked.
  function hintText(m) {
    const parts = [m?.hint || ""];
    if (tab === "states" && current.rep.boards.statesNote) parts.push(current.rep.boards.statesNote);
    return parts.filter(Boolean).join(" ");
  }

  // Re-render the leaderboard only (keeps focus on the control that changed it).
  function renderBoard() {
    const m = current.rep.boards.modes.find((x) => x.id === mode);
    pop.querySelectorAll("[data-tab]").forEach((b) => {
      const on = b.dataset.tab === tab;
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
    });
    pop.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    const hint = pop.querySelector(".yr-hint");
    if (hint) hint.textContent = hintText(m);
    const board = pop.querySelector("#yr-board");
    if (board) {
      board.setAttribute("aria-labelledby", `yr-tab-${tab}`);
      board.innerHTML = boardHtml(m?.[tab]);
    }
  }

  function open(key, btn) {
    const rep = build(key);
    if (!rep) return;
    if (current && current.btn !== btn) current.btn.setAttribute("aria-expanded", "false");
    if (!current || current.key !== key) {
      expanded = false;
      mode = "abs"; // each report opens on its main ranking; the States / Metros tab is remembered
    }
    current = { key, btn, rep };
    for (const b of buttons()) b.classList.toggle("open", b === btn);
    btn.setAttribute("aria-expanded", "true");
    pop.setAttribute("aria-labelledby", "yr-title");
    render();
    pop.hidden = false;
    pop.scrollTop = 0;
    position();
    // Keep the anchor visible when the bar has scrolled (narrow screens).
    btn.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    pop.focus({ preventScroll: true });
  }

  function close(restoreFocus = true) {
    if (!current) return;
    const { btn } = current;
    btn.setAttribute("aria-expanded", "false");
    btn.classList.remove("open");
    current = null;
    pop.hidden = true;
    pop.innerHTML = "";
    if (restoreFocus && document.contains(btn)) btn.focus();
  }

  bar.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-report]");
    if (!btn) return;
    if (current?.btn === btn) close();
    else open(btn.dataset.report, btn);
  });

  pop.addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn || !current) return;
    if (btn.classList.contains("yr-close")) return close();
    if (btn.dataset.tab) {
      tab = btn.dataset.tab;
      return renderBoard();
    }
    if (btn.dataset.mode) {
      mode = btn.dataset.mode;
      return renderBoard();
    }
    if (btn.hasAttribute("data-more")) {
      expanded = !expanded;
      const bars = pop.querySelector(".yr-bars");
      if (bars) bars.innerHTML = barsHtml(current.rep.breakdown, expanded);
      pop.querySelector("[data-more]")?.focus();
      return;
    }
    if (btn.dataset.advisor) {
      const app = advisorApp();
      const params = { id: btn.dataset.advisor, ...(btn.dataset.industry ? { industry: btn.dataset.industry } : {}) };
      close(false);
      return app?.setMode("advisor", params);
    }
    if (btn.dataset.lens) {
      const id = btn.dataset.lens;
      close();
      return opts.onLens?.(id);
    }
    if (btn.dataset.kind === "state") {
      close(false);
      return opts.onState?.(Number(btn.dataset.ref));
    }
    if (btn.dataset.kind === "city") {
      const city = cityById.get(btn.dataset.ref);
      if (!city) return close();
      close(false);
      return opts.onCity?.(city);
    }
  });

  // The report is a non-modal popover that logically follows its stat button: Shift+Tab from its first control
  // goes back to the button, Tab past its last control closes it and moves on to whatever follows the button.
  const FOCUSABLE = "button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";
  const visible = (el) => el.getClientRects().length > 0 && !el.closest("[hidden]");
  pop.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || e.altKey || e.ctrlKey || e.metaKey || !current) return;
    const inside = [...pop.querySelectorAll(FOCUSABLE)].filter(visible);
    const first = inside[0], last = inside.at(-1);
    if (e.shiftKey && (e.target === pop || e.target === first)) {
      e.preventDefault();
      current.btn.focus();
    } else if (!e.shiftKey && (e.target === last || !inside.length)) {
      const all = [...document.querySelectorAll(FOCUSABLE)].filter((el) => visible(el) && !pop.contains(el));
      const next = all[all.indexOf(current.btn) + 1];
      e.preventDefault();
      close(!next);
      next?.focus();
    }
  });
  // From the button, Tab goes into the open report rather than to the next stat.
  bar.addEventListener("keydown", (e) => {
    if (e.key !== "Tab" || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey || !current || e.target !== current.btn) return;
    const first = [...pop.querySelectorAll(FOCUSABLE)].find(visible);
    if (!first) return;
    e.preventDefault();
    first.focus();
  });
  // Focus moving anywhere else (search via "/" or Cmd+K, the share button, Tab elsewhere) closes the report, so
  // only one popover is ever open.
  document.addEventListener("focusin", (e) => {
    if (current && !pop.contains(e.target) && e.target !== current.btn) close(false);
  });

  // Tabs: arrow keys move between them (WAI-ARIA tabs pattern).
  pop.addEventListener("keydown", (e) => {
    const el = e.target.closest?.("[role=tab]");
    if (!el || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    const tabs = [...pop.querySelectorAll("[role=tab]:not([disabled])")];
    let i = tabs.indexOf(el);
    if (i < 0 || tabs.length < 2) return;
    i = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    e.preventDefault();
    tab = tabs[i].dataset.tab;
    renderBoard();
    tabs[i].focus();
  });

  document.addEventListener("pointerdown", (e) => {
    if (current && !pop.contains(e.target) && !e.target.closest?.("[data-report]")) close(false);
  });
  window.addEventListener("resize", position);
  bar.addEventListener("scroll", position, { passive: true });
  document.getElementById("topbar")?.addEventListener("scroll", position, { passive: true });

  return {
    open(key) {
      const btn = buttons().find((b) => b.dataset.report === key);
      if (btn) open(key, btn);
    },
    close,
    toggle(key) {
      if (current?.key === key) close();
      else this.open(key);
    },
    build,
    get isOpen() { return !!current; },
    get key() { return current?.key ?? null; },
  };
}

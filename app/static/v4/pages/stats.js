import { get } from "../core/api.js";
import { Button, Chip, ErrorState, Field, PageHead, Sheet, Tabs, h, icon, input, select } from "../core/ui.js";
import * as store from "../core/store.js";
import { href } from "../core/router.js";
import { date } from "../core/format.js";
import { loadPrefs, pick, setPref } from "./accueil-prefs.js";
import { useCss } from "./collection-shared.js";
import * as sections from "./stats-sections.js";
import { DEMOGRAPHICS } from "./stats-common.js";
import { BLOCKS, PREF_KEY, customize, normalize, saveLayout, visibleIds } from "./stats-blocks.js";

/** Squelette aux dimensions finales : rangée de chiffres clés + bloc graphique de 200 px. */
function StatsSkeleton() {
  return h("div", { class: "stats-skeleton", "aria-hidden": "true" },
    h("div", { class: "stat-tiles" }, Array.from({ length: 4 }, () => h("div", { class: "skeleton skeleton--tile" }))),
    h("div", { class: "card stack-s" }, h("div", { class: "skeleton skeleton--line short" }), h("div", { class: "skeleton skeleton--chart" })));
}

/** Six rubriques ; les deux dernières se divisent (mêmes regroupements dans core/nav.js). */
const tabs = [
  ["Vue d'ensemble", [["apercu"]]], ["Collection", [["collection"]]], ["Lecture", [["lecture"]]], ["Finances", [["finances"]]],
  ["Répartition", [["genres", "Genres"], ["editeurs", "Éditeurs"], ["auteurs", "Auteurs"], ["editions", "Éditions"]]],
  ["Évolution", [["temps", "Mois par mois"], ["progression", "Complétion"]]],
];
const FILTER_LABELS = { editeur: "Éditeur", genre: "Genre", demographie: "Démographie" };

export function render(root, params, ctx) {
  useCss("stats");
  const [, parts] = tabs.find(([, list]) => list.some(([id]) => id === params.section)) || tabs[0];
  const section = parts.some(([id]) => id === params.section) ? params.section : "apercu";
  const filters = {};
  const form = h("form", { class: "stats-filters" });
  const list = store.seriesList();
  const values = (key) => [...new Set(list.flatMap((s) => s[key]))].sort((a, b) => a.localeCompare(b, "fr"));
  const fields = [
    ["from", "Du", input({ type: "date" })], ["to", "Au", input({ type: "date" })],
    ["editeur", "Éditeur", select({}, [["", "Tous"], ...values("publishers").map((v) => [v, v])])],
    ["genre", "Genre", select({}, [["", "Tous"], ...values("kinds").map((v) => [v, v])])],
    ["demographie", "Démographie", select({}, [["", "Toutes"], ...DEMOGRAPHICS.map(([code, label]) => [code, label])])],
  ];
  for (const [key, label, control] of fields) {
    control.value = params.query?.[key] || "";
    filters[key] = control.value;
    form.append(Field({ label, control }));
  }
  const body = h("div", { class: "stats-body", "aria-live": "polite" });
  const tabsHost = h("div");
  const bar = h("div", { class: "stats-bar" });
  const today = (store.data()?.today || new Date().toISOString()).slice(0, 10);
  const baseYear = today.slice(0, 4);
  const yearAgo = (() => { const d = new Date(Number(baseYear), Number(today.slice(5, 7)) - 12, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`; })();
  const goalPath = "reading.goals." + baseYear;
  let request = null;
  let refocus = false;

  async function draw() {
    request?.abort();
    const controller = new AbortController();
    request = controller;
    tabsHost.replaceChildren(Tabs({ label: "Sections des statistiques", current: parts[0][0],
      items: tabs.map(([label, [[id]]]) => ({ id, label, href: href("/stats", id, filters) })) }));
    drawBar();
    body.replaceChildren(StatsSkeleton());
    const { from, to, editeur, genre, demographie } = filters;
    const query = (obj) => new URLSearchParams(Object.entries(obj).filter(([, value]) => value)).toString();
    const options = { signal: controller.signal, noQueue: true };
    try {
      const stats = await get("/api/stats?" + query({ from, to, publisher: editeur, kind: genre, demographic: demographie }), options);
      const extras = {};
      let layout = null;
      if (section === "apercu") {
        // Vue d'ensemble : blocs choisis (préférence `stats_blocks`) ; l'objectif annuel n'est
        // chargé (statistiques de l'année + objectif) que si son bloc est affiché.
        const prefs = await loadPrefs();
        layout = normalize(pick(prefs.prefs, PREF_KEY));
        if (visibleIds(layout).includes("objectif")) {
          extras.year = await get("/api/stats?" + query({ from: baseYear + "-01-01", to: baseYear + "-12-31" }), options);
          extras.goal = pick(prefs.prefs, goalPath);
        }
      }
      if (section === "lecture") {
        const [reading, year, prefs] = await Promise.all([
          get("/api/reading", options), get("/api/stats?" + query({ from: baseYear + "-01-01", to: baseYear + "-12-31" }), options),
          loadPrefs(),
        ]);
        Object.assign(extras, { reading, year, goal: pick(prefs.prefs, goalPath), goalSource: prefs.source });
      }
      if (section === "finances") {
        [extras.budget, extras.ledger] = await Promise.all([
          get("/api/budget/overview", options), get("/api/ledger?" + query({ from, to }), options),
        ]);
      }
      if (controller.signal.aborted) return;
      const nodes = sections[section](stats, {
        filters, scopeQuery: filters, extras, layout,
        customize: () => customize(layout, {
          availableFor: (id) => BLOCKS.find((blk) => blk.id === id)?.available?.(stats) !== false,
          async onSave(next) {
            const source = await saveLayout(next);
            refocus = true; // le bouton « Personnaliser » redessiné reprend le focus
            if (!controller.signal.aborted) draw();
            return source;
          },
        }),
        async saveGoal(value, button) {
          if (!Number.isInteger(value) || value < 0 || value > 5000) return;
          button.disabled = true;
          await setPref(goalPath, value);
          if (!controller.signal.aborted) draw();
        },
      });
      body.replaceChildren(...nodes.filter(Boolean)); // un nœud null deviendrait le texte « null »
      if (refocus) { refocus = false; body.querySelector(".stats-customize")?.focus(); }
    } catch (error) {
      if (!controller.signal.aborted) body.replaceChildren(ErrorState({ message: error.message, onRetry: draw }));
    }
  }

  form.append(h("button", { type: "submit", class: "btn", text: "Appliquer les filtres" }));
  // Les filtres vivent dans une feuille : la page ne montre que la période et les filtres posés.
  let sheet = null;
  const filterBtn = Button({ label: h("span", { class: "wide-text", text: "Filtrer" }), icon: "filter", attrs: { class: "btn stats-filter-btn", "aria-haspopup": "dialog" }, onClick: () => {
    sheet = Sheet({ title: "Filtrer les statistiques", content: form, keepsDraft: true, onClose: () => { sheet = null; } });
  } });
  function apply(patch) {
    for (const [key, , control] of fields) {
      if (key in patch) control.value = patch[key];
      filters[key] = control.value;
    }
    ctx.setQuery(filters);
    draw();
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    sheet?.close("ok");
    apply({});
  });
  function drawBar() {
    const { from, to } = filters;
    const periods = [["Tout", ""], ["12 mois", yearAgo], ["Cette année", `${baseYear}-01-01`]];
    const custom = (from || to) && !periods.some(([, start]) => start === from && !to);
    const removable = (label, patch) => h("button", { class: "chip stats-active", type: "button", "aria-label": `Retirer le filtre ${label}`, on: { click: () => apply(patch) } }, label, icon("x"));
    bar.replaceChildren(
      ...(parts.length > 1 ? [h("nav", { class: "chip-row stats-parts", "aria-label": "Détail" }, parts.map(([id, label]) =>
        h("a", { class: "chip", href: href("/stats", id, filters), "aria-current": id === section ? "page" : null, text: label })))] : []),
      h("div", { class: "stats-filter-row filter-row" },
        h("div", { class: "chip-row", role: "group", "aria-label": "Période" },
          periods.map(([label, start]) => Chip(label, { pressed: !custom && (from || "") === start && !to, onClick: () => apply({ from: start, to: "" }) })),
          custom ? removable([from ? `du ${date(from)}` : null, to ? `au ${date(to)}` : null].filter(Boolean).join(" "), { from: "", to: "" }) : null,
          Object.entries(FILTER_LABELS).filter(([key]) => filters[key]).map(([key, label]) => {
            const control = fields.find(([k]) => k === key)[2];
            return removable(`${label} : ${control.selectedOptions?.[0]?.text || filters[key]}`, { [key]: "" });
          })),
        filterBtn));
  }
  root.append(h("div", { class: "page stats-page" }, PageHead({ title: "Statistiques" }), tabsHost, bar, body));
  draw();
  return () => { request?.abort(); sheet?.close("quitter"); };
}

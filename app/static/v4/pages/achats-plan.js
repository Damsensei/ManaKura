/* Achats › Plan — un seul écran pour décider quoi acheter et quand (B-40, remplace « Plan d'achat »
   et « Calendrier ») :
   1. Sorties à venir : mois par mois face au budget mensuel (prévisionnel 12 mois), ou en calendrier ;
      précommande en un geste ;
   2. À acheter : tomes parus non possédés et sorties du mois qui tiennent dans le budget, séries suivies
      sans tome possédé comprises ; pour chaque tome, la raison, le prix et sa nature ; tomes écartés ;
      comparaison des stratégies. « Découverte » (désactivée par défaut) : premiers tomes de séries
      aimées par les lecteurs de vos séries ;
   3. Agenda et Discord : abonnement .ics et envoi du planning.
   Calcul serveur (POST /api/plan). Un tome déjà possédé dans une autre édition n'est jamais proposé. */

import * as store from "../core/store.js";
import { send } from "../core/api.js";
import { getView, setView } from "../core/state.js";
import { href } from "../core/router.js";
import { Button, Cover, EmptyState, ErrorState, Meter, Notice, SectionHead, Segmented, Skeleton, Switch, Tag, guard, h, toast } from "../core/ui.js";
import { date, eur, num, plural } from "../core/format.js";
import { PriceTag, addVolumesToList, preorderVolume, sourceLabel, today } from "./achats-common.js";
import { CalendarShare } from "./partage.js";
import { MonthCalendar, calendarDate, releaseTone } from "../core/calendar.js";

const STRATEGIES = [
  { value: "equilibre", label: "Équilibré" },
  { value: "sorties", label: "Sorties d'abord" },
  { value: "completer", label: "Compléter" },
  { value: "economies", label: "Économies" },
];
const FIRST_MONTHS = 3;
const monthName = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
const inList = (id) => store.todos().some((t) => t.kind === "volume" && t.ref_id === id && t.status !== "achete");

export function render(body) {
  const view = getView("achats-plan", { strategy: "equilibre", shipping: true, display: "mois", discover: false });
  const save = (patch) => { Object.assign(view, patch); setView("achats-plan", patch); };
  const releasesEl = h("section", { class: "card stack-s", "aria-label": "Sorties à venir", dataset: { testid: "plan-sorties" } });
  const buyEl = h("section", { class: "stack", "aria-label": "À acheter", dataset: { testid: "plan-achats" } });
  // En-tête à part : changer de stratégie ne redessine pas les réglages (le focus reste en place).
  const headSlot = h("div", {});
  const planSlot = h("div", { class: "stack" });
  buyEl.append(headSlot, planSlot);
  headSlot.append(buyHead());
  body.append(h("div", { class: "stack" }, releasesEl, buyEl, shareSection()));

  let token = 0;
  let last = null;
  const excluded = new Set();
  const openMonths = new Set();
  let allMonths = false;
  let calMonth = null;
  let selectedDay = null;

  /** Calcul du plan ; l'affichage précédent reste en place pendant un rafraîchissement discret. */
  async function load({ quiet = false } = {}) {
    const mine = ++token;
    if (!quiet || !last) {
      if (!last) releasesEl.replaceChildren(Skeleton({ kind: "lines", count: 4 }));
      planSlot.replaceChildren(Skeleton({ kind: "lines", count: 6 }));
    }
    let res;
    try {
      res = await send("/api/plan", "POST", { strategy: view.strategy, include_shipping: view.shipping, discover: view.discover, cart: [] }, { noQueue: true, reads: true });
    } catch (error) {
      if (mine !== token) return;
      if (!last) releasesEl.replaceChildren(h("h2", { text: "Sorties à venir" }), Notice({ tone: "warn", text: error.message }));
      planSlot.replaceChildren(ErrorState({ message: error.message, onRetry: () => load() }));
      return;
    }
    if (mine !== token) return;
    last = res;
    drawReleases();
    drawBuy();
  }

  // ==================================================================== 1. sorties à venir
  /** Tomes datés des éditions suivies, du mois en cours et après, ni possédés ni possédés ailleurs. */
  function releases() {
    const now = today().slice(0, 7);
    const followed = new Set(store.editions().filter((e) => e.following === "suivie").map((e) => e.id));
    return store.volumes().filter((v) => followed.has(v.edition_id) && v.release_date && v.release_date.slice(0, 7) >= now
      && v.state !== "possede" && v.state !== "autre_edition")
      .sort((a, b) => a.release_date.localeCompare(b.release_date) || a.series.localeCompare(b.series, "fr"));
  }

  function drawReleases() {
    const all = releases();
    releasesEl.replaceChildren(
      h("div", { class: "row-between plan-controls" }, h("h2", { text: "Sorties à venir" }),
        Segmented({ label: "Affichage des sorties", value: view.display, options: [{ value: "mois", label: "Par mois", icon: "list" }, { value: "calendrier", label: "Calendrier", icon: "calendar" }],
          onChange: (v) => { save({ display: v }); drawReleases(); } })),
      ...(view.display === "calendrier" ? calendarView(all) : monthsView(all)));
  }

  function monthsView(all) {
    const { budget = 0, configured, months = [], undated } = last?.forecast || {};
    const byMonth = new Map();
    for (const v of all) {
      const key = v.release_date.slice(0, 7);
      if (!byMonth.has(key)) byMonth.set(key, []);
      byMonth.get(key).push(v);
    }
    const rows = months.filter((m, i) => i === 0 || m.count || m.preorders || byMonth.has(m.month));
    const known = new Set(months.map((m) => m.month));
    const later = all.filter((v) => !known.has(v.release_date.slice(0, 7)));
    const total = months.reduce((s, m) => s + m.cost + m.committed, 0);
    const shown = allMonths ? rows : rows.slice(0, FIRST_MONTHS);
    const hidden = rows.length - shown.length + (later.length && !allMonths ? 1 : 0);
    return [
      h("p", { class: "muted small", text: total ? `Prévu sur 12 mois : ${eur(total)} (prix publics ou estimés, précommandes comprises)${configured ? `, pour un budget de ${eur(budget)} par mois` : ""}.` : "Les sorties datées des séries que vous suivez apparaîtront ici." }),
      configured ? null : Notice({ text: "Définissez un budget mensuel pour savoir quels mois le dépassent." }, h("p", {}, h("a", { href: "#/achats/budget", text: "Définir mon budget" }))),
      h("div", { class: "plan-months", dataset: { testid: "previsionnel" } }, shown.map((m) => monthRow(m, byMonth.get(m.month) || [], configured ? budget : 0)),
        allMonths && later.length ? monthRow({ month: "plus-tard", count: later.length, cost: later.reduce((s, v) => s + (Number(v.price_new) || 0), 0), committed: 0, preorders: 0 }, later, 0) : null),
      hidden > 0 || allMonths && rows.length > FIRST_MONTHS ? h("div", {}, Button({ label: allMonths ? "Voir moins de mois" : `Voir la suite (${plural(hidden, "mois", "mois")})`, variant: "ghost", size: "small", onClick: () => { allMonths = !allMonths; drawReleases(); } })) : null,
      undated ? h("p", { class: "muted small", text: `${plural(undated, "tome annoncé", "tomes annoncés")} sans date de sortie, non ${undated > 1 ? "comptés" : "compté"}.` }) : null,
    ].filter(Boolean);
  }

  function monthRow(m, vols, budget) {
    const sum = m.cost + m.committed;
    const over = budget > 0 && sum > budget;
    const names = vols.slice(0, 3).map((v) => `${v.series} t.${v.number}`).join(", ");
    const parts = [m.count + m.preorders ? plural(m.count + m.preorders, "sortie") : "Aucune sortie annoncée",
      m.preorders ? `${m.preorders} précommandé${m.preorders > 1 ? "s" : ""} (${eur(m.committed)})` : null,
      m.estimated_prices ? plural(m.estimated_prices, "prix estimé", "prix estimés") : null].filter(Boolean);
    const head = [
      h("span", { class: "plan-month-main" },
        h("b", { class: "plan-month-name", text: m.month === "plus-tard" ? "Plus tard" : monthName(m.month) }),
        h("small", { class: "muted", text: parts.join(" · ") }),
        names ? h("small", { class: "muted plan-month-names", text: `${names}${vols.length > 3 ? "…" : ""}` }) : null),
      h("span", { class: "plan-month-cost" }, h("b", { class: "num", text: eur(sum) }),
        over ? h("small", { class: "forecast-over", text: `dépasse de ${eur(sum - budget)}` }) : null,
        budget > 0 ? Meter({ value: Math.round(sum * 100) / 100, max: budget, tone: over ? "danger" : null, label: `Dépenses prévues : ${eur(sum)} sur ${eur(budget)}` }) : null)];
    if (!vols.length) return h("div", { class: "plan-month", dataset: { month: m.month } }, h("div", { class: "plan-month-head" }, head));
    const list = h("ul", { class: "todo-list" });
    const fill = () => { if (!list.childElementCount) list.append(...vols.map(releaseRow)); };
    const open = openMonths.has(m.month);
    if (open) fill();
    return h("details", { class: "plan-month", open, dataset: { month: m.month },
      on: { toggle: (e) => { if (e.target.open) { openMonths.add(m.month); fill(); } else openMonths.delete(m.month); } } },
    h("summary", { class: "plan-month-head" }, head), list);
  }

  function calendarView(all) {
    if (selectedDay && !all.some((v) => v.release_date === selectedDay)) selectedDay = null;
    const slot = h("div", { class: "stack-s plan-day-list", dataset: { testid: "calendrier-sorties" } });
    const fill = () => {
      const ym = calMonth || today().slice(0, 7);
      const vols = all.filter((v) => (selectedDay ? v.release_date === selectedDay : v.release_date.startsWith(ym)));
      slot.replaceChildren(...[
        h("div", { class: "row-between" }, h("p", { role: "status" }, h("b", { text: selectedDay ? `Sorties du ${calendarDate(selectedDay)}` : `Sorties de ${monthName(ym)}` }), h("span", { class: "muted", text: ` · ${plural(vols.length, "tome")}` })),
          selectedDay ? Button({ label: "Tout le mois", icon: "x", variant: "ghost", size: "small", onClick: () => { selectedDay = null; drawReleases(); } }) : null),
        vols.length ? h("ul", { class: "todo-list" }, vols.map(releaseRow)) : h("p", { class: "muted", text: "Aucune sortie annoncée ce mois-là." })].filter(Boolean));
    };
    fill();
    return [h("div", { class: "plan-calendar" },
      MonthCalendar({
        month: calMonth, events: all.map((v) => ({ date: v.release_date, tone: releaseTone(store.volumeState(v).state) })), selected: selectedDay, today: today(),
        onMonthChange: (ym) => { calMonth = ym; selectedDay = null; fill(); },
        onSelectDay: (day) => { selectedDay = day; fill(); },
      }), slot)];
  }

  function releaseRow(v) {
    const st = store.volumeState(v).state;
    const ordered = st === "precommande" || st === "commande";
    const out = v.release_date <= today();
    const listed = !ordered && inList(v.id);
    return h("li", { class: "todo-card", dataset: { volumeId: v.id } },
      h("span", { class: "thumb" }, Cover({ src: v.image, title: v.series, number: v.number })),
      h("div", { class: "todo-main" }, titleLink(v, "todo-title"),
        h("div", { class: "todo-tags" }, Tag(`${out ? "Paru le " : ""}${date(v.release_date)}`, { tone: "unreleased", icon: "calendar" }), PriceTag(v), listed ? Tag("Dans la liste", { icon: "cart" }) : null),
        h("p", { class: "todo-line", text: [v.publisher, v.edition !== "Édition simple" ? v.edition : null].filter(Boolean).join(" · ") })),
      h("div", { class: "todo-actions" }, ordered
        ? Tag(st === "precommande" ? "Précommandé" : "Commandé", { tone: "ordered", icon: st === "precommande" ? "clock" : "package" })
        : out ? (listed ? null : Button({ write: true, label: "Ajouter à ma liste", icon: "cart", size: "small", onClick: (e) => guard(e.currentTarget, () => addVolumesToList([v]), { success: `${v.series} t.${v.number} ajouté à la liste d'achats` }) }))
          : Button({ write: true, label: "Précommander", icon: "clock", size: "small", variant: "primary", onClick: (e) => guard(e.currentTarget, () => preorderVolume(v), { success: `${v.series} t.${v.number} précommandé (engagé, payé à la réception)` }) })));
  }

  // ==================================================================== 2. à acheter
  function buyHead() {
    return h("div", { class: "stack-s" }, SectionHead({ title: view.discover ? "À découvrir" : "À acheter ce mois-ci" }),
      h("div", { class: "row-between plan-controls" },
        view.discover ? h("p", { class: "muted small", text: "Premiers tomes de séries que vous n'avez pas, aimées par les lecteurs de vos séries (AniList)." })
          : Segmented({ label: "Stratégie", value: view.strategy, options: STRATEGIES, onChange: (v) => { save({ strategy: v }); load(); } }),
        h("div", { class: "plan-switches" },
          Switch({ label: "Réserver les frais de port", checked: view.shipping, onChange: (on) => { save({ shipping: on }); load(); } }),
          Switch({ label: "Découverte", checked: view.discover, onChange: (on) => { save({ discover: on }); headSlot.replaceChildren(buyHead()); headSlot.querySelector(".plan-switches label:last-child input").focus(); load(); } }))));
  }

  function drawBuy() {
    const res = last;
    const plan = res.plan;
    const items = plan.items || [];
    const list = h("ul", { class: "plan-list" });
    const addBtn = Button({ write: true, label: "Ajouter à ma liste", icon: "cart", variant: "primary" });
    const chosen = () => items.filter((i) => !excluded.has(i.id) && !inList(i.id));
    const refreshAdd = () => {
      const n = chosen().length;
      addBtn.lastChild.textContent = n ? `Ajouter ${plural(n, "tome")} à ma liste` : items.every((i) => inList(i.id)) ? "Tout est déjà dans la liste" : "Aucun tome coché";
      addBtn.disabled = !n;
    };
    // La liste modifiée relance le calcul (abonnement « todos » plus bas).
    addBtn.addEventListener("click", () => guard(addBtn, () => addVolumesToList(chosen().map((i) => store.volume(i.id) || { id: i.id, series: i.series, number: i.number, price_new: i.price })), { success: "Plan ajouté à la liste d'achats" }));
    for (const item of items) list.append(planItem(item, refreshAdd));
    refreshAdd();
    const skipped = plan.skipped || [];
    planSlot.replaceChildren(...[ // filtre : replaceChildren écrirait « null »
      h("div", { class: "card plan-head" },
        view.discover ? null : h("p", { class: "plan-strategy", text: plan.label }),
        h("div", { class: "budget-stats" },
          stat("Disponible ce mois", eur(res.available), "budget − payé − engagé"),
          stat("Frais de port", eur(res.shipping), view.shipping ? "réservés (une commande)" : "non comptés"),
          stat("Plan", eur(plan.total), plural(plan.count, "tome")),
          stat("Reste après le plan", eur(plan.left), null)),
        res.available <= 0 ? Notice({ tone: "warn", text: "Aucun budget disponible ce mois-ci : rien n'est proposé." }) : null,
        plan.estimated_prices ? Notice({ tone: "warn", text: `${plural(plan.estimated_prices, "prix est estimé", "prix sont estimés")} (moyenne de la catégorie) : à vérifier en boutique. Rien n'est payé tant que vous n'avez pas commandé ou acheté.` }) : null),
      items.length ? h("div", { class: "stack-s" }, list, h("div", { class: "btn-row plan-actions" }, addBtn)) : emptyPlan(res),
      view.discover ? ideas(res.discover) : null,
      skipped.length ? h("details", { class: "card" }, h("summary", { text: `Écartés (${skipped.length})` }),
        h("ul", { class: "list" }, skipped.map((s) => h("li", { class: "list-row" }, h("span", { class: "list-row-main" }, h("span", { text: s.label }), h("small", { text: s.why })))))) : null,
      view.discover ? null : compare(res)].filter(Boolean));
  }

  function planItem(item, refreshAdd) {
    const already = inList(item.id);
    const box = h("input", { type: "checkbox", checked: !already && !excluded.has(item.id), disabled: already, "aria-label": `Garder ${item.series} t.${item.number} dans le plan`,
      on: { change: (e) => { if (e.target.checked) excluded.delete(item.id); else excluded.add(item.id); refreshAdd(); } } });
    const reason = String(item.why || "").split(" · ")[0]; // la suite répète « prix estimé », déjà en étiquette
    return h("li", { class: "plan-item", dataset: { volumeId: item.id } },
      h("label", { class: "plan-check" }, box),
      h("span", { class: "thumb" }, Cover({ src: item.image, title: item.series, number: item.number })),
      h("div", { class: "grow stack-s" }, titleLink(item, "plan-title"),
        h("p", { class: "plan-why" }, h("b", { text: "Pourquoi : " }), reason),
        h("div", { class: "todo-tags" },
          item.edition && item.edition !== "Édition simple" ? Tag(item.edition) : null,
          item.release_date ? Tag(`Sortie ${date(item.release_date)}`, { tone: "unreleased", icon: "calendar" }) : null,
          item.price_known ? Tag("Prix public", { tone: "owned" }) : Tag("Prix estimé", { tone: "loan", icon: "alert" }),
          already ? Tag("Déjà dans la liste", { icon: "check" }) : null),
        h("p", { class: "muted xs", text: sourceLabel(item.price_source) })),
      h("b", { class: "num plan-price", text: eur(item.price) }));
  }

  function titleLink(item, cls) {
    const v = store.volume(item.id);
    const sid = (v ? store.seriesOfVolume(v)?.id : null) || item.series_id;
    const text = `${item.series} t.${item.number}`;
    return sid ? h("a", { class: cls, href: v ? href("/serie", sid, "tome", item.id) : href("/serie", sid), text }) : h("span", { class: cls, text });
  }

  function emptyPlan(res) {
    if (!view.discover) return EmptyState({ icon: "star", title: "Rien à proposer", text: "Aucun tome manquant ou à paraître ce mois-ci ne tient dans le budget disponible." });
    if (res.discover?.found) return EmptyState({ icon: "star", title: "Rien ne tient dans le budget", text: "Des séries sont recommandées, mais leur premier tome dépasse le budget disponible ce mois-ci." });
    return EmptyState({ icon: "star", title: "Pas encore de découverte", text: "Aucune série recommandée n'a de tome connu dans votre catalogue. L'analyse de vos séries se lance depuis Collection › Idées.",
      action: { label: "Ouvrir les idées", icon: "star", href: "#/collection/idees" } });
  }

  function ideas(found) {
    if (!found?.ideas?.length) return null;
    return h("details", { class: "card" }, h("summary", { text: `Aussi aimées, sans tome connu dans votre catalogue (${found.ideas.length})` }),
      h("ul", { class: "list" }, found.ideas.map((i) => h("li", { class: "list-row" }, h("span", { class: "list-row-main" }, h("span", { text: i.title }), h("small", { text: `Aimée par les lecteurs de ${i.because}` }))))),
      Button({ label: "Voir toutes les idées", variant: "ghost", size: "small", href: "#/collection/idees" }));
  }

  function compare(res) {
    const rows = [[res.strategy, res.plan], ...Object.entries(res.alternatives || {})];
    return h("details", { class: "card plan-compare" }, h("summary", { text: "Comparer les stratégies" }),
      h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", {}, h("tr", {}, h("th", { text: "Stratégie" }), h("th", { class: "num", text: "Tomes" }), h("th", { class: "num", text: "Total" }), h("th", { class: "num", text: "Reste" }))),
        h("tbody", {}, rows.map(([key, a]) => h("tr", { class: key === res.strategy ? "is-current" : null },
          h("td", {}, h("b", { text: STRATEGIES.find((s) => s.value === key)?.label || key }), h("br"), h("small", { class: "muted", text: a.label.split(" : ")[1] || a.label })),
          h("td", { class: "num", text: num(a.count) }), h("td", { class: "num", text: eur(a.total) }), h("td", { class: "num", text: eur(a.left) })))))));
  }

  const stat = (label, value, sub) => h("div", { class: "budget-stat" }, h("span", { class: "stat-label", text: label }), h("span", { class: "stat-value", text: value }), sub ? h("span", { class: "muted xs", text: sub }) : null);

  load();
  const off = store.subscribe(() => { if (last) load({ quiet: true }); }, "todos");
  return () => { token += 1; off(); };
}

// ====================================================================== 3. agenda et Discord
function shareSection() {
  const box = h("div", { class: "stack-s" });
  return h("details", { class: "card", "data-write": true, dataset: { testid: "plan-agenda" }, on: { toggle: (e) => {
    if (!e.target.open || box.childElementCount) return;
    box.append(h("h3", { class: "h3", text: "Abonnement agenda (.ics)" }), CalendarShare(),
      h("h3", { class: "h3", text: "Discord" }),
      h("p", { class: "muted small" }, "Envoie le planning des prochaines sorties sur le salon réglé dans ", h("a", { href: "#/parametres/notifications", text: "Paramètres › Notifications" }), "."),
      h("div", {}, Button({ label: "Envoyer sur Discord", icon: "bell", size: "small", onClick: (ev) => guard(ev.currentTarget, async () => {
        const r = await send("/api/notify/digest", "POST", {}, { noQueue: true });
        toast(r.sent ? "Planning des sorties envoyé sur Discord." : "Aucune sortie à annoncer pour l'instant.", { tone: "success" });
      }) })));
  } } }, h("summary", { text: "Recevoir les sorties (agenda, Discord)" }), box);
}

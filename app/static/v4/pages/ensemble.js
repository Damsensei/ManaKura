/* Toutes les collections : vue d'ensemble, en lecture. Le routeur affiche cette page à la place des autres quand
   core/collections.js est dans ce mode ; l'adresse ne change pas, donc ouvrir une collection rend la page demandée.

   Les calculs viennent du serveur (app/ensemble.py), sur l'ensemble complet et non sur la page affichée. Rien ne
   s'écrit ici : chaque ligne nomme sa collection et l'ouvre d'un geste. Contrats : GET /api/ensemble… */

import { COLLECTION_HEADER, get, send } from "../core/api.js";
import { collectionLabel, collections, isReadOnly, openCollections } from "../core/collections.js";
import * as offline from "../core/offline.js";
import { pageSearch } from "../core/page-search.js";
import { href } from "../core/router.js";
import { getView, setView } from "../core/state.js";
import { Button, Cover, EmptyState, ErrorState, Field, Meter, Notice, PageHead, Skeleton, Switch, Tag, guard, h, icon, input, select, switchCollection, toast } from "../core/ui.js";
import { date, dateTime, eur, num, plural } from "../core/format.js";
import { undoOwned } from "../core/undo.js";
import { MatchesCard, decide, linkDialog } from "./ensemble-choix.js";
import { useCss } from "./collection-shared.js";
import { DEMOGRAPHICS } from "./stats-common.js";
import { SortTable } from "./stats-table.js";

const STATES = [["tous", "Toutes"], ["a-lire", "À lire quelque part"], ["lus", "Lues partout"], ["manquants", "Incomplètes quelque part"], ["partagees", "Dans plusieurs collections"]];
const SORTS = [["titre", "Titre"], ["possessions", "Plus de tomes"], ["ajout", "Dernier ajout"]];
const STATE = { possede: "Possédé", manquant: "Manquant", a_paraitre: "À paraître", date_inconnue: "Date inconnue", autre_edition: "En autre édition", non_suivi: "Non suivi" };

const nameOf = (id, fallback = "Collection") => { const c = collections().find((x) => x.id === id); return c ? collectionLabel(c) : fallback; };
const rate = (value) => (value === null || value === undefined ? "—" : `${num(value)} %`);
const query = (values) => {
  const q = new URLSearchParams(Object.entries(values).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== false)).toString();
  return q ? `?${q}` : "";
};
const wantsArchives = () => Boolean(getView("ensemble", { archives: false }).archives);
/** Image d'une collection précise : son nom voyage dans l'adresse. */
const coverOf = (item) => (item.cover?.startsWith("/api/") && item.cover_collection ? `${item.cover}${item.cover.includes("?") ? "&" : "?"}collection=${encodeURIComponent(item.cover_collection)}` : item.cover);
const openIn = (id, target, label = nameOf(id)) => Button({ label, icon: "books", size: "small", variant: "ghost", attrs: { "aria-label": label.startsWith("Ouvrir") ? label : `Ouvrir ${label}` }, onClick: () => switchCollection(id, target ? { target } : undefined) });
const tile = (label, value, hint, key) => h("div", { class: "stat-tile", dataset: { metric: key } }, h("span", { class: "stat-label", text: label }), h("span", { class: "stat-value", text: value }), hint ? h("span", { class: "stat-hint", text: hint }) : null);

/** Ce que les chiffres couvrent : collections illisibles, archivées laissées de côté, copie hors ligne. */
function Coverage(data, at = null) {
  const missing = data.unavailable || [];
  return [
    at ? Notice({ tone: "warn", text: `Hors ligne : chiffres du ${dateTime(new Date(at).toISOString())}, pour ${plural(data.collections.length, "collection")}. Les listes et les filtres reviendront avec le serveur.` }) : null,
    missing.length ? Notice({ tone: "warn", text: `Vue partielle : ${missing.map((c) => c.name).join(", ")} ne peut pas être lue. Les chiffres portent sur les autres.` }) : null,
  ].filter(Boolean);
}

function ArchiveSwitch(count, redraw) {
  if (!count) return null;
  return Switch({ label: `Compter aussi ${plural(count, "collection archivée", "collections archivées")}`, checked: wantsArchives(), onChange: (on) => { setView("ensemble", { archives: on }); redraw(); } });
}

/** Tableau « une ligne par collection », première colonne = bouton qui l'ouvre. */
function EachTable(data, caption, columns) {
  return h("div", { class: "table-wrap" }, h("table", { class: "table" }, h("caption", { class: "sr-only", text: caption }),
    h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Collection" }), columns.map(([label]) => h("th", { scope: "col", class: "num", text: label })))),
    h("tbody", {}, data.collections.map((c) => h("tr", { dataset: { collection: c.id } },
      h("th", { scope: "row" }, openIn(c.id, null, nameOf(c.id, c.name)), c.archived ? Tag("Archivée", { icon: "package" }) : null),
      columns.map(([, value]) => h("td", { class: "num", text: value(data.each[c.id]) })))))));
}

// ------------------------------------------------------------------ synthèse
async function Home(view) {
  const path = `/api/ensemble${query({ archives: wantsArchives() })}`;
  let data;
  let at = null;
  try {
    data = await get(path, { noQueue: true, signal: view.signal });
    offline.keep("ensemble", data);
  } catch (error) {
    const copy = error.network ? await offline.kept("ensemble") : null;
    if (!copy) throw error;
    data = copy.value;
    at = copy.at;
  }
  const t = data.totals;
  return [
    ...Coverage(data, at),
    h("section", { class: "stack-s" }, h("div", { class: "stat-tiles" },
      tile("Possessions", num(t.possessions), t.extra_copies ? `et ${plural(t.extra_copies, "double")}` : "un tome compte dans chaque collection", "possessions"),
      tile("Tomes différents", num(t.distinct_volumes), t.in_several ? `${num(t.in_several)} dans plusieurs collections` : "aucun en commun", "distinct"),
      tile("Séries différentes", num(t.distinct_series), plural(t.distinct_editions, "édition"), "series"),
      tile("Possessions lues", num(t.read), t.possessions ? `${rate(t.read_rate)} · ${num(t.to_read)} à lire` : "rien à lire", "lues"),
      tile("Valeur neuve", eur(t.value_new), "doubles compris", "valeur"))),
    h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: "Par collection" }),
      EachTable(data, "Chiffres par collection", [["Tomes", (n) => num(n.possessions)], ["Séries", (n) => num(n.series)], ["Lus", (n) => num(n.read)], ["Part lue", (n) => rate(n.read_rate)], ["Manquants", (n) => num(n.missing)]]),
      h("p", { class: "muted small", text: "Le niveau, le mana, les compétences et le titre appartiennent à chaque personnage : ils ne s'additionnent pas. " }, h("a", { href: "#/personnage", text: "Voir les personnages" }))),
    at ? null : MatchesCard({ archives: wantsArchives(), onChange: view.redraw }),
    ArchiveSwitch(data.archived, view.redraw),
  ];
}

// ------------------------------------------------------------------ séries
function SeriesList(view) {
  const q = view.params.query || {};
  const filters = { q: q.q || "", collection: collections().some((c) => c.id === q.dans) ? q.dans : "", etat: STATES.some(([id]) => id === q.etat) ? q.etat : "tous", genre: q.genre || "", tri: SORTS.some(([id]) => id === q.tri) ? q.tri : "titre", page: Math.max(1, Number(q.page) || 1) };
  const results = h("div", { class: "stack-s", "aria-live": "polite" });
  const genre = select({ value: filters.genre, on: { change: () => change({ genre: genre.value }) } }, [["", "Tous"], ...(filters.genre ? [[filters.genre, filters.genre]] : [])]);
  let request = null;
  const change = (patch) => { Object.assign(filters, { page: 1 }, patch); view.ctx.setQuery({ q: filters.q, dans: filters.collection, etat: filters.etat === "tous" ? "" : filters.etat, genre: filters.genre, tri: filters.tri === "titre" ? "" : filters.tri, page: filters.page > 1 ? filters.page : "" }); return draw(); };
  let typing = null;
  const search = pageSearch({ label: "Rechercher dans toutes les collections", placeholder: "Toutes les collections…", value: filters.q, onInput: (text) => { clearTimeout(typing); typing = setTimeout(() => change({ q: text.trim().slice(0, 200) }), 200); } });
  view.onLeave(() => { clearTimeout(typing); request?.abort(); search.release(); });

  async function draw() {
    request?.abort();
    request = new AbortController();
    const mine = request;
    if (!results.childElementCount) results.append(Skeleton({ kind: "lines", count: 8 }));
    results.setAttribute("aria-busy", "true");
    try {
      const data = await get(`/api/ensemble/series${query({ ...filters, archives: wantsArchives() || collections().find((c) => c.id === filters.collection)?.archived_at })}`, { noQueue: true, signal: mine.signal });
      if (genre.options.length < data.genres.length + 1) genre.replaceChildren(...[["", "Tous"], ...data.genres.map((g) => [g, g])].map(([value, text]) => h("option", { value, text, selected: value === filters.genre })));
      const pages = data.pages > 1 ? h("nav", { class: "row", "aria-label": "Pages" },
        Button({ label: "Précédente", icon: "chevron-left", size: "small", attrs: { disabled: data.page <= 1 }, onClick: () => change({ page: data.page - 1 }).then(top) }),
        h("span", { class: "small", text: `Page ${num(data.page)} sur ${num(data.pages)}` }),
        Button({ label: "Suivante", icon: "chevron-right", size: "small", attrs: { disabled: data.page >= data.pages }, onClick: () => change({ page: data.page + 1 }).then(top) })) : null;
      results.replaceChildren(...[...Coverage(data),
        h("p", { class: "muted small", text: `${plural(data.total, "série")} au total` }),
        data.items.length ? h("ul", { class: "list" }, data.items.map(seriesRow)) : EmptyState({ icon: "search", title: "Aucune série", text: "Aucune série possédée ne correspond, dans aucune collection." }), pages].filter(Boolean));
    } catch (error) {
      if (error?.name === "AbortError") return;
      results.replaceChildren(failure(error, draw));
    } finally { if (request === mine) results.removeAttribute("aria-busy"); }
  }
  const top = () => { results.scrollIntoView({ block: "start" }); };
  draw();
  return [h("form", { class: "ensemble-filters", on: { submit: (e) => e.preventDefault() } },
    Field({ label: "Collection", control: select({ value: filters.collection, on: { change: (e) => change({ collection: e.target.value }) } }, [["", "Toutes"], ...collections().filter((c) => !c.unavailable).map((c) => [c.id, collectionLabel(c)])]) }),
    Field({ label: "État", control: select({ value: filters.etat, on: { change: (e) => change({ etat: e.target.value }) } }, STATES) }),
    Field({ label: "Genre", control: genre }),
    Field({ label: "Trier par", control: select({ value: filters.tri, on: { change: (e) => change({ tri: e.target.value }) } }, SORTS) })), results];
}

function seriesRow(item) {
  return h("li", { class: "list-row ensemble-row", dataset: { series: item.id } },
    h("a", { class: "ensemble-cover", href: href("/serie", item.id), tabindex: "-1", "aria-hidden": "true" }, Cover({ src: coverOf(item), title: item.title })),
    h("div", { class: "list-row-main" }, h("a", { class: "lib-row-title", href: href("/serie", item.id), text: item.title }),
      h("small", { text: [item.publishers.join(", "), item.possessions === item.distinct_volumes ? plural(item.possessions, "tome") : `${plural(item.possessions, "possession")}, ${plural(item.distinct_volumes, "tome différent", "tomes différents")}`, `${num(item.read)} lus`].filter(Boolean).join(" · ") }),
      h("div", { class: "row" }, item.collections.map((c) => openIn(c.id, `/serie/${encodeURIComponent(c.series)}`, `${nameOf(c.id)} · ${num(c.read)}/${num(c.owned)} lus`)))));
}

// ------------------------------------------------------------------ une série
async function Series(view) {
  const data = await get(`/api/ensemble/series/${encodeURIComponent(view.params.id)}${query({ archives: wantsArchives() })}`, { noQueue: true, signal: view.signal });
  view.ctx.setTitle(data.title);
  const single = data.holders.length === 1;
  view.title(data.title, "L'état de chaque collection, tome par tome", { href: "#/collection", label: "Toutes les séries" });
  const body = h("div", { class: "stack" });
  const linked = new Set(Object.values(data.own)).size > 1;

  /** Écrit dans la collection de cette colonne, et nulle part ailleurs ; `state` suit sans relire toute la série. */
  const write = (state, message, path, method, values, patch, back) => (e) => guard(e.currentTarget, async () => {
    const headers = { [COLLECTION_HEADER]: state.collection };
    const run = (p, m, v) => send(p, m, v, { headers });
    const before = Object.fromEntries(Object.keys(patch).map((k) => [k, state[k]]));
    const result = await run(path, method, values);
    Object.assign(state, patch);
    paint();
    toast(`${message} dans « ${nameOf(state.collection)} ».`, { tone: "success", action: { label: "Annuler", anywhere: true, onClick: () => guard(null, async () => {
      if (path.endsWith("/owned") && (result.local || result.undo?.items?.length)) await undoOwned([result], state.collection);
      else if (result.undo?.items?.length) await run("/api/owned/undo", "POST", result.undo); else await run(path, method, back);
      Object.assign(state, before);
      paint();
    }, { success: "Action annulée." }) } });
  });
  /** Une seule collection : l'action se suffit. Plusieurs : chacune nomme la sienne. */
  const action = (state, number) => {
    const c = collections().find((x) => x.id === state.collection);
    if (!c || isReadOnly(c)) return null;
    const where = single ? "" : ` dans ${nameOf(c.id)}`;
    const path = `/api/volumes/${encodeURIComponent(state.volume)}`;
    const button = (label, onClick) => Button({ label: `${label}${where}`, size: "small", attrs: { "aria-label": `Tome ${number} : ${label.toLowerCase()} dans ${nameOf(c.id)}` }, onClick });
    if (state.owned) return state.read ? button("Marquer non lu", write(state, `Tome ${number} marqué non lu`, `${path}/read`, "POST", { read: false }, { read: false, read_at: null }, { read: true, read_at: state.read_at }))
      : button("Marquer lu", write(state, `Tome ${number} marqué lu`, `${path}/read`, "POST", { read: true }, { read: true, read_at: data.today }, { read: false }));
    return ["manquant", "non_suivi", "date_inconnue"].includes(state.state) && !state.order_status
      ? button("Marquer possédé", write(state, `Tome ${number} marqué possédé`, `${path}/owned`, "PUT", { owned: true }, { owned: true, state: "possede" }, { owned: false })) : null;
  };
  const cell = (state, number) => {
    if (!state) return h("td", { class: "muted", text: "—" });
    const main = state.owned ? (state.read ? "Lu" : "À lire") : state.order_status === "commande" ? "Commandé" : state.order_status === "precommande" ? "Précommandé" : STATE[state.state] || state.state;
    const more = [state.owned && state.acquired_at ? `acquis le ${date(state.acquired_at)}` : null, state.read_at ? `lu le ${date(state.read_at)}` : null, state.paid !== null && state.paid !== undefined ? `payé ${eur(state.paid)}` : null,
      state.loaned_to ? `prêté à ${state.loaned_to}` : null, state.copies ? plural(state.copies, "double") : null].filter(Boolean);
    return h("td", { dataset: { state: state.owned ? (state.read ? "lu" : "possede") : state.state } }, state.owned ? icon(state.read ? "check" : "books", "ico-s") : null, ` ${main}`, more.length ? h("small", { class: "ensemble-more muted", text: more.join(" · ") }) : null, h("div", {}, action(state, number)));
  };
  const paint = () => body.replaceChildren(...[...Coverage(data),
    h("div", { class: "row" }, data.holders.map((id) => openIn(id, `/serie/${encodeURIComponent(data.own[id])}`, `Ouvrir dans ${nameOf(id)}`)),
      linked ? Button({ label: "Séparer les séries", size: "small", variant: "ghost", onClick: (e) => guard(e.currentTarget, async () => {
        const found = await get("/api/ensemble/rapprochements?archives=true", { noQueue: true });
        const mine = new Set(Object.values(data.own));
        for (const d of found.decided.series) if (d.choice === "reunir" && d.ids.some((i) => mine.has(i))) await decide("series", d.ids, "oublier");
        view.redraw();
      }, { success: "Séries séparées." }) }) : null,
      collections().length > data.holders.length ? Button({ label: "Réunir avec une autre série", size: "small", variant: "ghost", onClick: () => linkDialog(data, view.redraw) }) : null),
    ...data.editions.map((e) => h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: e.title }), h("p", { class: "muted small", text: [e.publisher, e.status_label].join(" · ") }),
      h("div", { class: "table-wrap" }, h("table", { class: "table" }, h("caption", { class: "sr-only", text: `${e.title} : état par collection` }),
        h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Tome" }), data.holders.map((id) => h("th", { scope: "col", text: nameOf(id) })))),
        h("tbody", {}, e.volumes.map((v) => h("tr", {}, h("th", { scope: "row", text: v.number === null ? v.title || "Tome unique" : num(v.number) }),
          data.holders.map((id) => cell(v.states.find((s) => s.collection === id), v.number === null ? "unique" : num(v.number)))))))))) ]);
  paint();
  return [body];
}

// ------------------------------------------------------------------ statistiques
function Stats(view) {
  const q = view.params.query || {};
  const filters = { from: q.from || "", to: q.to || "", publisher: q.editeur || "", kind: q.genre || "", demographic: q.demographie || "" };
  const body = h("div", { class: "stack", "aria-live": "polite" });
  const control = (key, el) => { el.value = filters[key]; el.addEventListener("change", () => { filters[key] = el.value; view.ctx.setQuery({ from: filters.from, to: filters.to, editeur: filters.publisher, genre: filters.kind, demographie: filters.demographic }); draw(); }); return el; };
  const kept = (value) => [["", "Tous"], ...(value ? [[value, value]] : [])];
  const publisher = control("publisher", select({}, kept(filters.publisher)));
  const kind = control("kind", select({}, kept(filters.kind)));
  const fill = (el, values, value) => el.replaceChildren(...[["", "Tous"], ...values.map((v) => [v, v])].map(([v, text]) => h("option", { value: v, text, selected: v === value })));
  let request = null;
  view.onLeave(() => request?.abort());

  async function draw() {
    request?.abort();
    request = new AbortController();
    const mine = request;
    if (!body.childElementCount) body.append(Skeleton({ kind: "lines", count: 8 }));
    try {
      const data = await get(`/api/ensemble/stats${query({ ...filters, archives: wantsArchives() })}`, { noQueue: true, signal: mine.signal });
      fill(publisher, data.choices.publishers, filters.publisher);
      fill(kind, data.choices.kinds, filters.kind);
      body.replaceChildren(...statsBody(data, Boolean(filters.from || filters.to)).filter(Boolean));
    } catch (error) {
      if (error?.name !== "AbortError") body.replaceChildren(failure(error, draw));
    }
  }
  draw();
  return [h("form", { class: "ensemble-filters", on: { submit: (e) => e.preventDefault() } },
    Field({ label: "Du", control: control("from", input({ type: "date" })) }), Field({ label: "Au", control: control("to", input({ type: "date" })) }),
    Field({ label: "Éditeur", control: publisher }), Field({ label: "Genre", control: kind }),
    Field({ label: "Démographie", control: control("demographic", select({}, [["", "Toutes"], ...DEMOGRAPHICS, ["inconnu", "Inconnue"]])) })), body];
}

const Merged = ({ merged }) => (merged?.purchases ? Notice({ text: `${plural(merged.purchases, "achat noté", "achats notés")} dans plusieurs collections et compté${merged.purchases > 1 ? "s" : ""} une seule fois : ${eur(merged.amount)} de moins que la somme des collections.` }) : null);

function statsBody(data, period) {
  const t = data.totals;
  const when = period ? "sur la période" : "depuis le début";
  const labels = new Map(DEMOGRAPHICS);
  const table = (title, rows, first) => h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: title }),
    SortTable({ caption: title, rows, sort: { key: "possessions", dir: "desc" }, limit: 12, columns: [
      { key: "name", label: first, value: (r) => (first === "Démographie" ? labels.get(r.name) || "Inconnue" : r.name) }, { key: "possessions", label: "Possessions", num: true }, { key: "distinct_volumes", label: "Tomes différents", num: true },
      { key: "distinct_series", label: "Séries différentes", num: true }, { key: "read_rate", label: "Part lue", num: true, format: rate }] }));
  return [
    ...Coverage(data),
    h("div", { class: "stat-tiles" },
      tile("Possessions", num(t.possessions), `${num(t.distinct_volumes)} tomes différents`, "possessions"),
      tile("Possessions lues", num(t.read), rate(t.read_rate), "lues"),
      tile("Acquis", num(data.acquired), when, "acquis"), tile("Lectures", num(data.read_in_period), when, "lectures"),
      tile("Dépenses", eur(data.finance.paid), when, "depenses"), tile("Reventes", eur(data.finance.resale), when, "reventes")),
    h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: "Par collection" }),
      EachTable(data, "Statistiques par collection", [["Tomes", (n) => num(n.possessions)], ["Lus", (n) => num(n.read)], ["Part lue", (n) => rate(n.read_rate)], ["Acquis", (n) => num(n.acquired)], ["Lectures", (n) => num(n.read_in_period)], ["Dépenses", (n) => eur(n.finance.paid)]])),
    Merged(data),
    table("Démographies", data.by_demographic, "Démographie"), table("Genres", data.by_kind, "Genre"), table("Éditeurs", data.by_publisher, "Éditeur"),
    h("p", { class: "muted small", text: "Les possessions s'additionnent ; tomes et séries différents ne comptent qu'une fois. Une série a souvent plusieurs genres : leurs lignes ne s'additionnent pas. Les dépenses viennent du registre de chaque collection : un même achat noté dans deux collections compte deux fois, sauf si vous avez choisi de le compter une fois." }),
  ];
}

// ------------------------------------------------------------------ lecture et dépenses
async function Reading(view) {
  const data = await get(`/api/ensemble${query({ archives: wantsArchives() })}`, { noQueue: true, signal: view.signal });
  return [...Coverage(data),
    h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: "Lecture par collection" }),
      h("ul", { class: "list" }, data.collections.map((c) => { const n = data.each[c.id]; return h("li", { class: "list-row" }, h("div", { class: "list-row-main" }, h("strong", { text: nameOf(c.id, c.name) }),
        h("small", { text: n.possessions ? `${num(n.read)} lus sur ${num(n.possessions)}, ${num(n.to_read)} à lire` : "Aucun tome possédé" }),
        n.possessions ? Meter({ value: n.read, max: n.possessions, tone: "read", label: `${nameOf(c.id, c.name)} : ${num(n.read)} lus sur ${num(n.possessions)}` }) : null), openIn(c.id, null, "Ouvrir")); }))),
    h("div", { class: "btn-row" }, Button({ label: "Séries à lire, toutes collections", icon: "book-open", href: "#/collection?etat=a-lire" }))];
}
async function Spending(view) {
  const data = await get(`/api/ensemble/stats${query({ archives: wantsArchives() })}`, { noQueue: true, signal: view.signal });
  return [...Coverage(data),
    h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: "Dépenses par collection" }),
      EachTable(data, "Dépenses par collection", [["Payé", (n) => eur(n.finance.paid)], ["dont port", (n) => eur(n.finance.shipping)], ["Remboursé", (n) => eur(n.finance.refunds)], ["Reventes", (n) => eur(n.finance.resale)], ["Manquants", (n) => num(n.missing)]]),
      Merged(data),
      h("p", { class: "muted small", text: "Le budget, la liste d'achats et les commandes se gèrent dans chaque collection." }))];
}

// ------------------------------------------------------------------ page d'une seule collection
const Choose = () => [h("section", { class: "card stack-s" }, h("p", { text: "Cette page concerne une seule collection. Laquelle ouvrir ?" }),
  h("div", { class: "btn-row" }, openCollections().map((c) => Button({ label: collectionLabel(c), icon: "books", onClick: () => switchCollection(c.id) }))))];

const failure = (error, onRetry) => ErrorState({ title: "Vue d'ensemble indisponible", message: error.network ? "Le serveur ne répond pas. Chaque collection déjà ouverte sur cet appareil reste consultable." : error.message, onRetry });

/** Rubrique affichée pour une adresse. */
function sectionOf(route) {
  const { page } = route.route;
  const { tab, section } = route.params;
  if (page === "accueil") return ["Toutes les collections", Home];
  if (page === "collection" && (!tab || tab === "series")) return ["Toutes les séries", SeriesList];
  if (page === "serie") return ["Série", Series];
  if (page === "stats" && (!section || section === "apercu")) return ["Statistiques réunies", Stats];
  if (page === "lecture" && !tab) return ["Lecture, toutes collections", Reading];
  if (page === "achats" && !tab) return ["Dépenses, toutes collections", Spending];
  return [route.route.title, Choose];
}

export async function render(root, params, ctx) {
  useCss("stats");
  useCss("ensemble");
  const [title, section] = sectionOf(ctx.route);
  const controller = new AbortController();
  const leaving = [() => controller.abort()];
  const head = h("div");
  const body = h("div", { class: "stack" }, Skeleton({ kind: "lines", count: 8 }));
  const view = { params, ctx, signal: controller.signal, onLeave: (fn) => leaving.push(fn),
    title: (text, subtitle, back) => head.replaceChildren(PageHead({ title: text, subtitle, back })), redraw: () => draw() };
  view.title(title, section === Choose ? "" : "Vos collections réunies ; chacune garde ses tomes et ses réglages");
  ctx.setTitle(title);
  root.append(h("div", { class: "page ensemble", dataset: { testid: "ensemble" } }, head, body));
  async function draw() {
    try {
      const nodes = await section(view);
      if (!controller.signal.aborted) body.replaceChildren(...nodes.filter(Boolean));
    } catch (error) {
      if (error?.name === "AbortError" || controller.signal.aborted) return;
      body.replaceChildren(error.status === 404 ? EmptyState({ icon: "search", title: "Série absente", text: "Aucune de vos collections ne la contient.", action: { label: "Toutes les séries", href: "#/collection" } }) : failure(error, draw));
    }
  }
  draw();
  return () => leaving.forEach((fn) => fn());
}

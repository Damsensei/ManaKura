/* Vitrine d'une collection, pour un Viewer : séries, tomes possédés et manquants, éditeurs, descriptif. En lecture.
   Les données viennent déjà réduites du serveur (GET /api/vitrine, app/vitrine.py) et du store (`data().showcase`) ;
   cette page remplace toutes celles de la collection (core/collections.js, setGate). */

import { pageSearch } from "../core/page-search.js";
import { currentCollection } from "../core/collections.js";
import { href } from "../core/router.js";
import * as store from "../core/store.js";
import { Button, Chip, Cover, EmptyState, PageHead, Tag, VolumeTile, h } from "../core/ui.js";
import { date, num, plural } from "../core/format.js";
import { useCss } from "./collection-shared.js";

const PAGE = 60;
const TILES = { possede: "possede", manquant: "manquant", autre_edition: "autre-edition" };
const LABELS = { possede: "possédé", manquant: "manquant", a_paraitre: "à paraître", date_inconnue: "date inconnue", autre_edition: "possédé dans une autre édition", non_suivi: "non suivi" };
const fold = (text) => String(text || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const isbn = (text) => String(text || "").replace(/[\s-]/g, "");

const missingText = (s) => s.missing_numbers.map((m) => (s.editions.length > 1 ? `${m.edition} : ${m.numbers}` : m.numbers)).join(" ; ");

function matches(s, query) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const code = isbn(query);
  if (/^\d{9,13}[\dx]?$/i.test(code)) return s.editions.some((e) => e.volumes.some((v) => isbn(v.isbn) === code));
  const text = fold([s.title, ...s.authors, ...s.publishers].join(" "));
  return words.every((w) => text.includes(w));
}

export async function render(root, params, ctx) {
  await useCss("vitrine");
  const page = h("div", { class: "page" });
  root.append(page);
  const single = ctx.route.route.page === "serie";
  return single ? renderSeries(page, params, ctx) : renderList(page, params, ctx);
}

/** Redessine quand les données ont vraiment changé : une relecture sans nouveauté garde la page telle quelle. */
function onFresh(draw) {
  let seen = store.data();
  return store.subscribe(() => { if (store.data() !== seen) { seen = store.data(); draw(); } }, "data");
}

// ------------------------------------------------------------------ liste
function renderList(page, params, ctx) {
  const state = { q: params.query.q || "", missing: params.query.manquants === "1", shown: PAGE };
  const count = h("p", { class: "muted small", role: "status" });
  const list = h("ul", { class: "vitrine-list" });
  const more = h("div", { class: "row" });
  const head = h("div");
  const filters = h("div", { class: "chip-row", role: "group", "aria-label": "Afficher" });
  const search = pageSearch({ label: "Chercher dans cette collection", placeholder: "Titre, auteur, éditeur, ISBN…", value: state.q,
    onInput: (q) => { state.q = q; state.shown = PAGE; ctx.setQuery({ q }); drawList(); } });

  function row(s) {
    const missing = missingText(s);
    return h("li", {}, h("a", { class: "vitrine-row", href: href("/serie", s.id) }, Cover({ src: s.cover, title: s.title }),
      h("span", { class: "vitrine-text" }, h("strong", { text: s.title }), h("small", { text: s.publishers.join(", ") }),
        h("span", { text: plural(s.owned, "tome possédé", "tomes possédés") }),
        s.missing ? h("span", { class: "vitrine-missing", text: `Manquants : ${missing || num(s.missing)}` }) : null)));
  }
  function drawList() {
    const data = store.data();
    const all = data.series.filter((s) => (!state.missing || s.missing) && matches(s, state.q));
    count.textContent = plural(all.length, "série");
    list.replaceChildren(...all.slice(0, state.shown).map(row));
    more.replaceChildren(all.length > state.shown ? Button({ label: `Afficher la suite (${num(all.length - state.shown)})`, onClick: () => { state.shown += PAGE; drawList(); } }) : "",
      all.length ? "" : h("p", { class: "muted", text: "Aucune série ne correspond." }));
  }
  function draw() {
    const data = store.data();
    const sum = (key) => data.series.reduce((total, s) => total + s[key], 0);
    head.replaceChildren(PageHead({ title: currentCollection()?.name || "Collection",
      subtitle: [`${plural(data.series.length, "série")} · ${plural(sum("owned"), "tome possédé", "tomes possédés")} · ${plural(sum("missing"), "manquant")}`] }));
    if (!data.series.length) {
      filters.replaceChildren(); list.replaceChildren(); count.textContent = "";
      more.replaceChildren(data.waiting
        ? EmptyState({ icon: "sync", title: "En attente du serveur", text: "La collection arrivera dès que ce téléphone joindra le serveur." })
        : EmptyState({ title: "Cette collection est vide", text: "Les séries ajoutées apparaîtront ici." }));
      return;
    }
    const choose = (missing) => () => { state.missing = missing; state.shown = PAGE; ctx.setQuery({ manquants: missing ? "1" : null }); draw(); };
    filters.replaceChildren(Chip("Toutes", { pressed: !state.missing, count: data.series.length, onClick: choose(false) }),
      Chip("Avec des manquants", { pressed: state.missing, count: data.series.filter((s) => s.missing).length, onClick: choose(true) }));
    drawList();
  }
  page.append(head, filters, count, list, more);
  draw();
  const stop = onFresh(draw);
  return () => { stop(); search.release(); };
}

// ------------------------------------------------------------------ fiche
function renderSeries(page, params, ctx) {
  const draw = () => {
    const data = store.data();
    const s = data.series.find((x) => x.id === params.id);
    const back = { href: "#/collection", label: "Collection" };
    if (!s) { page.replaceChildren(PageHead({ title: "Série introuvable", back }), EmptyState({ text: "Elle ne figure pas dans cette collection." })); return; }
    ctx.setTitle(s.title);
    const about = data.summaries?.[s.id];
    page.replaceChildren(PageHead({ title: s.title, subtitle: [[...s.authors, ...s.publishers].join(" · ")], back }),
      h("section", { class: "card vitrine-sheet" }, Cover({ src: s.cover, title: s.title, loading: "eager" }),
        h("div", { class: "stack-s" },
          h("p", {}, h("strong", { text: plural(s.owned, "tome possédé", "tomes possédés") }), s.upcoming ? ` · ${num(s.upcoming)} à paraître` : ""),
          s.missing ? h("p", { class: "vitrine-missing", text: `Manquants : ${missingText(s) || num(s.missing)}` }) : h("p", { class: "muted", text: "Rien ne manque parmi les tomes parus." }),
          s.genres.length ? h("p", { class: "row" }, s.genres.map((g) => Tag(g))) : null,
          about ? h("p", { text: about.text }) : h("p", { class: "muted", text: "Pas de descriptif enregistré." }),
          about?.source ? h("p", { class: "muted small" }, "Source : ", /^https?:/.test(about.url || "") ? h("a", { href: about.url, target: "_blank", rel: "noopener noreferrer", text: about.source }) : about.source) : null)),
      ...s.editions.map(editionCard));
  };
  draw();
  return onFresh(draw);
}

function editionCard(e) {
  const tile = (v) => {
    const said = `Tome ${v.number ?? "?"} : ${LABELS[v.state]}${v.state === "a_paraitre" && v.release_date ? ` le ${date(v.release_date)}` : ""}`;
    const el = VolumeTile(v, { state: TILES[v.state] || "non-paru" });
    el.setAttribute("aria-label", said);
    el.title = said;
    if (!el.hasAttribute("role")) el.setAttribute("role", "img");
    return h("li", {}, el);
  };
  const present = new Set(e.volumes.map((v) => TILES[v.state] || "non-paru"));
  const legend = [["possede", "Possédé"], ["manquant", "Manquant"], ["autre-edition", "Autre édition"], ["non-paru", "À paraître ou non suivi"]].filter(([id]) => present.has(id));
  return h("section", { class: "card stack" }, h("div", { class: "stack-s" }, h("h2", { class: "h3", text: e.title }),
    h("p", { class: "muted small", text: [e.publisher, e.status_label, `${num(e.owned)} sur ${num(e.total)}`].filter(Boolean).join(" · ") })),
  h("ul", { class: "vol-grid vitrine-tiles" }, e.volumes.map(tile)),
  h("p", { class: "row small muted" }, legend.map(([id, label]) => h("span", { class: "row vitrine-legend" }, h("span", { class: "vol vol--s", "aria-hidden": "true", dataset: { state: id } }), label))));
}

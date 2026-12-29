/* Lecture › Mon parcours : fiche de la collection ouverte, puis ses étapes par mois (règles : core/journey.js et core/mana.js).
   Tout vient du store : l'écran marche hors ligne et ne demande rien au serveur. */

import * as store from "../core/store.js";
import { currentCollection, onCollections } from "../core/collections.js";
import { href } from "../core/router.js";
import { Button, EmptyState, Tag, h, sparkle } from "../core/ui.js";
import { date, num, plural, toDate } from "../core/format.js";
import { totals } from "../core/mana.js";
import { began, editionTitle, journey, way } from "../core/journey.js";
import { demographicLabel } from "./serie-reference.js";

const PAGE = 40; // lignes affichées d'un coup
const longMonth = (iso) => toDate(iso).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
const capital = (text) => text[0].toUpperCase() + text.slice(1);

export const journeyLabel = () => (currentCollection()?.shared ? "Parcours" : "Mon parcours");

/** Remplit `host` et suit les changements. Renvoie de quoi arrêter. */
export function Journey(host) {
  let limit = PAGE;
  const draw = () => host.replaceChildren(...content(limit, () => {
    const seen = limit;
    limit += PAGE;
    draw();
    host.querySelectorAll(".journey-line")[seen]?.querySelector("a, summary")?.focus();
  }));
  draw();
  const stops = [store.subscribe(draw, "data"), onCollections(draw)];
  return () => stops.forEach((stop) => stop());
}

function content(limit, more) {
  const from = { editions: store.editions(), volumesOf: store.volumesOf };
  const here = currentCollection();
  const shared = Boolean(here?.shared);
  const lines = journey({ ...from, today: store.data()?.today, shared });
  const months = [];
  for (const line of lines.slice(0, limit)) {
    const key = line.day.slice(0, 7);
    if (months.at(-1)?.key !== key) months.push({ key, lines: [] });
    months.at(-1).lines.push(line);
  }
  return [
    sheet(from, here, shared),
    ...(lines.length ? months.map(monthSection)
      : [EmptyState({ icon: "book-open", title: "Le chemin commence au premier tome", text: "Les étapes apparaîtront ici, à mesure que la collection se remplit et se lit.", action: { label: "Voir la collection", href: "#/collection" } })]),
    lines.length > limit ? Button({ label: `Afficher la suite (${num(lines.length - limit)})`, variant: "ghost", onClick: more }) : null,
    lines.length ? h("p", { class: "muted small", text: "Le parcours est recalculé à chaque visite, d'après les dates d'achat et de lecture. Une date corrigée, une vente ou un nouveau tome paru peut donc le modifier." }) : null,
  ].filter(Boolean);
}

/** Fiche : la collection, jamais une personne ; ni niveau, ni comparaison. */
function sheet(from, here, shared) {
  const { owned, read, skills, paths } = totals({ ...from });
  const code = way(from);
  const start = began(from);
  return h("section", { class: "card journey-sheet", dataset: { testid: "fiche-parcours" } },
    shared ? h("p", { class: "muted small", text: "Parcours de la collection" }) : null,
    h("h2", { class: "h3", text: here?.name || "Ma collection" }),
    here?.archived_at ? Tag("Au repos", { icon: "package" }) : null,
    h("p", { class: "journey-way", text: code ? `Voie du ${demographicLabel(code).toLowerCase()}` : "Voie libre" }),
    h("p", { class: "journey-mana" }, sparkle(`✦ Mana ${num(read)} / ${num(owned)}`)),
    h("p", { text: `${plural(skills, "compétence")} · ${plural(paths, "chemin ouvert", "chemins ouverts")}` }),
    start ? h("p", { class: "muted small", text: `L'aventure a commencé en ${longMonth(start)}` }) : null);
}

function monthSection({ key, lines }) {
  return h("section", { class: "stack-s" },
    h("h2", { class: "h3", text: key ? capital(longMonth(`${key}-01`)) : "Avant le début du parcours" }),
    h("ul", { class: "journey-list" }, lines.map((line) => h("li", { class: "journey-line", dataset: { kind: line.kind } },
      line.day ? h("time", { class: "muted small", datetime: line.day, text: date(line.day, { year: false }) }) : null,
      line.editions.length === 1 ? h("a", { href: href("/serie", line.editions[0].series_id) }, sparkle(line.text)) : several(line)))));
}

/** Plusieurs séries sur une ligne : leurs noms à la demande (un import peut en compter des centaines). */
function several({ text, editions }) {
  const names = h("ul", { class: "journey-names" });
  return h("details", { on: { toggle: () => {
    if (!names.childElementCount) names.append(...editions.map((e) => h("li", {}, h("a", { href: href("/serie", e.series_id), text: editionTitle(e) }))));
  } } }, h("summary", {}, sparkle(text)), names);
}

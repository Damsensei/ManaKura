/* Personnage › Parcours : voie, début de l'aventure et étapes par mois (règles : core/journey.js et core/mana.js).
   Tout vient du store : l'écran marche hors ligne et ne demande rien au serveur, sauf le nom et la classe du personnage. */

import * as store from "../core/store.js";
import { currentCollection, onCollections } from "../core/collections.js";
import { href } from "../core/router.js";
import { Button, EmptyState, PageHead, Tag, h, icon, sparkle } from "../core/ui.js";
import { date, num, plural, toDate } from "../core/format.js";
import { experience } from "../core/level.js";
import { totals } from "../core/mana.js";
import { potionLines } from "../core/mana-status.js";
import { began, editionTitle, heroOf, journey, way } from "../core/journey.js";
import { displayName } from "../core/characters.js";
import { Portrait } from "../core/portrait.js";
import { demographicLabel } from "./serie-reference.js";

const PAGE = 40; // lignes affichées d'un coup
const longMonth = (iso) => toDate(iso).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
const capital = (text) => text[0].toUpperCase() + text.slice(1);
const source = () => ({ editions: store.editions(), volumesOf: store.volumesOf });
/** Étapes des séries et potions du personnage, la plus récente d'abord ; les sans-date restent en dernier. */
function milestones(c) {
  const events = (c?.chapters || []).map((entry, index) => ({
    day: entry.on, kind: "voie", editions: [],
    text: `Chapitre ${index + 1} · ${index ? "Renaissance" : "Consécration"} · ${entry.title}`,
  }));
  const days = new Map();
  for (const item of c?.progress?.hauts_faits || []) {
    const day = c.records?.awards?.[item.id];
    if (!day) continue;
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(item);
  }
  for (const [day, list] of days) {
    events.push({ day, kind: "accomplissement", editions: [], text: list.length === 1 ?
      list[0].message.replace("{nom}", () => heroOf(c)) : `${heroOf(c)} · ${list.length} hauts faits accomplis.` });
  }
  return events;
}

const allLines = (character) => [...milestones(character), ...journey({ ...source(), today: store.data()?.today, who: heroOf(character) }), ...potionLines(character?.mana, heroOf(character), character?.progress?.messages)].sort((a, b) => b.day.localeCompare(a.day));

/** « Voie du shōnen », et le mois du premier achat connu (null sinon). */
export function pathFacts() {
  const code = way(source());
  const start = began(source());
  return { way: code ? `Voie du ${demographicLabel(code).toLowerCase()}` : "Voie libre", since: start ? `L'aventure a commencé en ${longMonth(start)}` : null };
}

/** Les dernières étapes, pour la fiche. null s'il n'y en a aucune. */
export function LastSteps(character, limit = 5) {
  const lines = allLines(character);
  return lines.length ? lineList(lines.slice(0, limit), { year: true }) : null;
}

const lineList = (lines, { year = false } = {}) => h("ul", { class: "journey-list" }, lines.map((line) => h("li", { class: "journey-line", dataset: { kind: line.kind } },
  line.day ? h("time", { class: "muted small", datetime: line.day, text: date(line.day, { year }) }) : null,
  !line.editions.length ? h("span", { class: "journey-text" }, icon(line.kind === "potion" ? "potion" : "star"), line.text) : line.editions.length === 1 ? h("a", { href: href("/serie", line.editions[0].series_id) }, sparkle(line.text)) : several(line))));

/** Plusieurs séries sur une ligne : leurs noms à la demande (un import peut en compter des centaines). */
function several({ text, editions }) {
  const names = h("ul", { class: "journey-names" });
  return h("details", { on: { toggle: () => {
    if (!names.childElementCount) names.append(...editions.map((e) => h("li", {}, h("a", { href: href("/serie", e.series_id), text: editionTitle(e) }))));
  } } }, h("summary", {}, sparkle(text)), names);
}

/** Page entière. `character` : promesse du personnage, ou null s'il n'a pas pu être lu ; l'écran ne l'attend pas. */
export function Journey(host, character) {
  let limit = PAGE;
  let known = null;
  const draw = () => host.replaceChildren(...content(known, limit, () => {
    const seen = limit;
    limit += PAGE;
    draw();
    host.querySelectorAll(".journey-line")[seen]?.querySelector("a, summary")?.focus();
  }));
  draw();
  character.then((found) => { if (found && host.isConnected) { known = found; draw(); } });
  const stops = [store.subscribe(draw, "data"), onCollections(draw)];
  return () => stops.forEach((stop) => stop());
}

function content(character, limit, more) {
  const lines = allLines(character);
  const months = [];
  for (const line of lines.slice(0, limit)) {
    const key = line.day.slice(0, 7);
    if (months.at(-1)?.key !== key) months.push({ key, lines: [] });
    months.at(-1).lines.push(line);
  }
  return [
    PageHead({ title: "Parcours", back: { href: "#/personnage", label: "Personnage" } }),
    sheet(character),
    ...(lines.length ? months.map(({ key, lines: mine }) => h("section", { class: "stack-s" },
      h("h2", { class: "h3", text: key ? capital(longMonth(`${key}-01`)) : "Avant le début du parcours" }), lineList(mine)))
      : [EmptyState({ icon: "book-open", title: "Le chemin commence au premier tome", text: "Les étapes apparaîtront ici, à mesure que la collection se remplit et se lit.", action: { label: "Voir la collection", href: "#/collection" } })]),
    lines.length > limit ? Button({ label: `Afficher la suite (${num(lines.length - limit)})`, variant: "ghost", onClick: more }) : null,
    lines.length ? h("p", { class: "muted small", text: "Le parcours est recalculé à chaque visite, d'après le jour de chaque geste : un tome ajouté, une lecture notée. Un geste annulé ou un tome retiré en disparaît ; les hauts faits et les voies consacrées restent." }) : null,
  ].filter(Boolean);
}

/** La collection, jamais une personne : aucune comparaison. */
function sheet(character) {
  const here = currentCollection();
  const { owned, read, spirits, paths } = totals();
  const facts = pathFacts();
  const name = displayName(character || here);
  return h("section", { class: "journey-sheet", dataset: { testid: "fiche-parcours" } }, Portrait({ character }),
    h("div", { class: "journey-facts" },
      here?.shared ? h("p", { class: "small", text: "Parcours de la collection" }) : null,
      h("h2", { text: name }),
      character?.character && here ? h("p", { class: "small", text: here.name }) : null,
      here?.archived_at ? h("p", {}, Tag("Au repos", { icon: "package" })) : null,
      h("p", { class: "journey-way", text: facts.way }),
      h("p", {}, sparkle(`✦ ${num(experience(owned, read))} XP · Butin ${plural(owned, "tome")}`)),
      h("p", { text: `${plural(spirits, "invocation")} · ${plural(paths, "chemin ouvert", "chemins ouverts")}` }),
      facts.since ? h("p", { class: "small", text: facts.since }) : null));
}

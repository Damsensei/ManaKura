/* Parcours d'un personnage : l'historique des gestes faits sur sa collection, recalculé à chaque affichage (rien n'est enregistré).
   Chaque étape porte le jour où le geste a été fait dans ManaKura (`acquired_at` : tome ajouté, `read_on` : lecture notée), jamais une
   date saisie pour le passé. Une date absente reste absente : elle est rangée « avant le début », jamais devinée.
   Mêmes règles que core/mana.js. Fonctions pures : elles se vérifient sans données réelles. */

import { hasXp, isOut, lastNumber, ofTitle, pathOpen, skill } from "./mana.js";
import { plural } from "./format.js";

/** De la moins à la plus importante : une édition ne garde que la plus importante de la journée. */
const KINDS = ["open", "path", "start", "half", "learn", "skill"];
const rank = (kind) => KINDS.indexOf(kind);

export const editionTitle = (e) => (e.edition && !/^[ÉE]dition simple$/i.test(e.edition) ? `${e.series} · ${e.edition}` : e.series);

/** Jours triés ; "" (date inconnue) passe avant tous les autres. */
const days = (volumes, field) => volumes.map((v) => (v[field] || "").slice(0, 10)).sort();
/** Jour du dernier geste qui a rendu un tome possédé et lu ; "" si l'un des deux est inconnu. */
const doneOn = (v) => (v.read_on && v.acquired_at ? [v.read_on, v.acquired_at].map((d) => d.slice(0, 10)).sort().pop() : "");

/** Premier jour où tout ce qui était paru était possédé et lu, ou null. Un tome sorti depuis n'efface pas cette étape. */
function caughtUp(out) {
  const done = out.filter(hasXp).map((v) => ({ v, day: doneOn(v) }));
  if (done.length === out.length && done.some((d) => !d.day)) return "";
  for (const day of [...new Set(done.map((d) => d.day))].filter(Boolean).sort()) {
    const then = out.filter((v) => !v.release_date || v.release_date <= day || (hasXp(v) && doneOn(v) <= day));
    if (then.every((v) => hasXp(v) && doneOn(v) && doneOn(v) <= day)) return day;
  }
  return null;
}

/** Étapes d'une édition : [{ kind, day }], day = "" si la date est inconnue. */
export function steps(edition, volumes, today) {
  const out = volumes.filter((v) => isOut(v, today));
  const added = days(out.filter((v) => v.state === "possede"), "acquired_at");
  if (!added.length) return [];
  const read = days(out.filter(hasXp), "read_on");
  const found = [{ kind: "open", day: added[0] }];
  if (pathOpen(volumes, today)) found.push({ kind: "path", day: added.at(-1) });
  if (read.length) found.push({ kind: "start", day: read[0] });
  const half = Math.ceil(out.length / 2);
  if (out.length > 2 && read.length >= half) found.push({ kind: "half", day: read[half - 1] });
  const expert = skill(edition, volumes, today)?.state === "acquise";
  const learned = caughtUp(out);
  const done = expert ? days(out.map((v) => ({ day: doneOn(v) })), "day") : [];
  const last = done[0] ? done.at(-1) : "";
  if (learned !== null && !(expert && learned === last)) found.push({ kind: "learn", day: learned });
  if (expert) found.push({ kind: "skill", day: last });
  return found;
}

/** Qui agit dans le parcours : le nom donné au personnage, sinon « Le personnage ». */
export const heroOf = (character) => character?.character || "Le personnage";

/** Une étape seule. `who` : voir heroOf ; le texte convient aussi à une collection partagée. */
export function stepText(kind, edition, volumes, today, who) {
  const title = editionTitle(edition);
  const last = lastNumber(volumes.filter((v) => isOut(v, today)));
  return {
    open: () => `${who} emprunte la voie ${ofTitle(title)}`,
    path: () => `${who} réunit tous les tomes parus ${ofTitle(title)}${last > 1 ? `, jusqu'au tome ${last}` : ""}`,
    start: () => `${who} lit son premier tome ${ofTitle(title)}`,
    half: () => `${title} passe au rang C`,
    learn: () => `${who} est en apprentissage de la compétence ${title}`,
    skill: () => `✦ ${who} est expert de la compétence ${title}`,
  }[kind]();
}

/** La même étape pour plusieurs éditions le même jour. */
const manyText = (kind, n, who) => ({
  path: `${who} réunit tous les tomes parus de ${n} séries`,
  start: `${who} commence la lecture de ${n} séries`,
  half: `${n} séries passent au rang C`,
  learn: `${who} est en apprentissage de ${n} compétences`,
  skill: `✦ ${who} est expert de ${n} compétences`,
}[kind]);

/** Plusieurs éditions ajoutées le même jour (un import, le plus souvent) : une seule ligne. */
function arrivalText(items, day, who) {
  const count = (kind) => items.filter((i) => i.kind === kind).length;
  const [learn, skills, complete] = [count("learn"), count("skill"), items.filter((i) => i.full).length];
  return [`${day ? `${who} emprunte ${items.length} nouvelles voies` : `${items.length} voies déjà empruntées`}${complete ? `, dont ${complete} avec tous les tomes parus` : ""}`,
    learn ? `en apprentissage de ${plural(learn, "compétence")}` : null, skills ? `✦ expert de ${plural(skills, "compétence")}` : null].filter(Boolean).join(" · ");
}

/** Lignes du parcours, de la plus récente à la plus ancienne, les sans-date en dernier : [{ day, kind, text, editions }]. */
export function journey({ editions, volumesOf, today, who = heroOf() }) {
  const byDay = new Map();
  for (const edition of editions) {
    const volumes = volumesOf(edition.id);
    const all = steps(edition, volumes, today);
    const kept = new Map();
    for (const step of all) {
      const same = kept.get(step.day);
      if (!same || rank(step.kind) > rank(same.kind)) kept.set(step.day, step);
    }
    for (const { kind, day } of kept.values()) {
      if (!byDay.has(day)) byDay.set(day, []);
      byDay.get(day).push({ kind, edition, volumes, arrived: all[0].day === day, full: all.some((s) => s.kind === "path" && s.day === day) });
    }
  }
  const lines = [];
  for (const day of [...byDay.keys()].sort().reverse()) {
    let items = byDay.get(day);
    const arrived = items.filter((i) => i.arrived);
    if (arrived.length > 1) items = items.filter((i) => !i.arrived);
    for (const kind of [...KINDS].reverse()) {
      const same = items.filter((i) => i.kind === kind);
      if (same.length === 1) lines.push({ day, kind, text: stepText(kind, same[0].edition, same[0].volumes, today, who), editions: [same[0].edition] });
      else if (same.length) lines.push({ day, kind, text: manyText(kind, same.length, who), editions: same.map((i) => i.edition) });
    }
    if (arrived.length > 1) lines.push({ day, kind: "arrival", text: arrivalText(arrived, day, who), editions: arrived.map((i) => i.edition) });
  }
  return lines;
}

/** Voie : démographie de plus de la moitié des tomes lus. null = « Voie libre » (moins de 10 lus, aucune majorité, autre, inconnue). */
export function way({ editions, volumesOf }) {
  const counts = new Map();
  let total = 0;
  for (const edition of editions) {
    const read = volumesOf(edition.id).filter(hasXp).length;
    total += read;
    counts.set(edition.demographic, (counts.get(edition.demographic) || 0) + read);
  }
  const [code] = [...counts].find(([, n]) => n > total / 2) || [];
  return total >= 10 && code && code !== "autre" ? code : null;
}

/** Plus ancienne date d'achat connue, ou null. */
export const began = ({ editions, volumesOf }) => editions.flatMap((e) => volumesOf(e.id))
  .reduce((first, v) => (v.state === "possede" && v.acquired_at && (!first || v.acquired_at < first) ? v.acquired_at : first), null);

/* Parcours d'un personnage : les étapes d'une collection, recalculées à chaque affichage depuis les dates du store (rien n'est enregistré).
   Mêmes règles que core/mana.js. Une date absente reste absente : elle est rangée « avant le début », jamais devinée.
   Fonctions pures : elles se vérifient sans données réelles. */

import { hasXp, isOut, ofTitle, pathOpen, pathText, skill } from "./mana.js";
import { plural } from "./format.js";

/** De la moins à la plus importante : une édition ne garde que la plus importante de la journée. */
const KINDS = ["open", "path", "start", "half", "skill"];
const rank = (kind) => KINDS.indexOf(kind);

export const editionTitle = (e) => (e.edition && !/^[ÉE]dition simple$/i.test(e.edition) ? `${e.series} · ${e.edition}` : e.series);

/** Jours triés ; "" (date inconnue) passe avant tous les autres. */
const days = (volumes, field) => volumes.map((v) => (v[field] || "").slice(0, 10)).sort();

/** Étapes d'une édition : [{ kind, day }], day = "" si la date est inconnue. */
export function steps(edition, volumes, today) {
  const out = volumes.filter((v) => isOut(v, today));
  const bought = days(out.filter((v) => v.state === "possede"), "acquired_at");
  if (!bought.length) return [];
  const read = days(out.filter(hasXp), "read_at");
  const found = [{ kind: "open", day: bought[0] }];
  if (pathOpen(volumes, today)) found.push({ kind: "path", day: bought.at(-1) });
  if (read.length) found.push({ kind: "start", day: read[0] });
  const half = Math.ceil(out.length / 2);
  if (out.length > 2 && read.length >= half) found.push({ kind: "half", day: read[half - 1] });
  // Datée de la dernière des deux conditions ; sans aucune date de lecture, l'achat seul ne suffit pas à la dater.
  if (skill(edition, volumes, today)?.state === "acquise") found.push({ kind: "skill", day: read.at(-1) && [read.at(-1), bought.at(-1)].sort().pop() });
  return found;
}

/** Une étape seule. `shared` : les lectures appartiennent à la collection, le texte ne s'adresse à personne. */
export function stepText(kind, edition, volumes, today, shared = false) {
  const title = editionTitle(edition);
  return {
    open: () => `Un nouveau chemin s'ouvre : ${title}`,
    path: () => pathText({ ...edition, series: title }, volumes, today),
    start: () => (shared ? `Début de l'apprentissage ${ofTitle(title)}` : `Vous débutez l'apprentissage ${ofTitle(title)}`),
    half: () => (shared ? `La technique s'affirme : ${title}` : `Votre technique s'affirme : ${title}`),
    skill: () => (shared ? `✦ Compétence apprise : ${title}` : `✦ Vous avez appris la compétence ${title}`),
  }[kind]();
}

/** La même étape pour plusieurs éditions le même jour. */
const manyText = (kind, n, shared) => ({
  path: `${n} chemins sont ouverts jusqu'au dernier tome paru`,
  start: shared ? `Début de ${n} apprentissages` : `Vous débutez ${n} apprentissages`,
  half: shared ? `La technique s'affirme dans ${n} séries` : `Votre technique s'affirme dans ${n} séries`,
  skill: shared ? `✦ ${n} compétences apprises` : `✦ Vous avez appris ${n} compétences`,
}[kind]);

/** Plusieurs éditions arrivées le même jour (un import, le plus souvent) : une seule ligne. */
function arrivalText(items, day) {
  const skills = items.filter((i) => i.kind === "skill").length;
  const complete = items.filter((i) => i.full).length;
  return [`${items.length} ${day ? "nouveaux chemins s'ouvrent" : "chemins déjà commencés"}${complete ? `, dont ${complete} jusqu'au dernier tome paru` : ""}`,
    skills ? `✦ ${plural(skills, "compétence apprise", "compétences apprises")}` : null].filter(Boolean).join(" · ");
}

/** Lignes du parcours, de la plus récente à la plus ancienne, les sans-date en dernier : [{ day, kind, text, editions }]. */
export function journey({ editions, volumesOf, today, shared = false }) {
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
      if (same.length === 1) lines.push({ day, kind, text: stepText(kind, same[0].edition, same[0].volumes, today, shared), editions: [same[0].edition] });
      else if (same.length) lines.push({ day, kind, text: manyText(kind, same.length, shared), editions: same.map((i) => i.edition) });
    }
    if (arrived.length > 1) lines.push({ day, kind: "arrival", text: arrivalText(arrived, day), editions: arrived.map((i) => i.edition) });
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

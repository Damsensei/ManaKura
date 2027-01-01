import { RANKS, spirits, team } from "./invocations.js";
import { hasXp, isFinished, isOut } from "./mana.js";

export const paths = {
  Combat: ["Vaillance", "Brasier des héros"], Protection: ["Bastion", "Bastion de lumière"],
  Soin: ["Renaissance", "Souffle de vie"], Soutien: ["Harmonie", "Chant des étoiles"],
  Magie: ["Arcanes", "Convergence astrale"], Exploration: ["Horizons", "Appel des horizons"],
  Agilité: ["Vent", "Danse des ombres"], Tactique: ["Clairvoyance", "Vision du renard"],
  Savoir: ["Mémoire", "Mémoire infinie"],
};
const honours = [[1, "Initiation"], [5, "Affinité"], [10, "Maîtrise"], [20, "Excellence"], [30, "Virtuosité"],
  [50, "Grande maîtrise"], [75, "Sagesse éternelle"], [100, "Élévation suprême"], [200, "Immortalité"], [500, "Infini"]];
export const honour = (rank) => honours.filter(([n]) => rank >= n).at(-1)?.[1];
const distinct = (list) => new Set(list.filter(Boolean)).size;
const peak = (values) => [...values].reduce((a, b) => Math.max(a, b), 0);
const norm = (value) => value.trim().toLocaleLowerCase("fr");

export function evaluate(source, progress, records = {}) {
  const all = spirits(source);
  const circle = team(all);
  const experts = all.filter((s) => s.rank === "S");
  const elements = (list, key) => distinct(list.map((s) => s.element?.[key]));
  const months = new Map(), families = new Map();
  const ranks = {};
  for (const s of all) {
    const best = records.ranks?.[s.edition.id];
    s.best = best && RANKS.indexOf(best) < RANKS.indexOf(s.rank) ? best : s.rank;
    if (s.best !== best) ranks[s.edition.id] = s.best;
    const family = s.element?.family;
    if (family) families.set(family, (families.get(family) || 0) + 1);
    for (const v of source.volumesOf(s.edition.id)) {
      if (!hasXp(v) || !v.read_on || v.read_on !== v.read_at?.slice(0, 10) || v.imported_read) continue;
      const month = v.read_on.slice(0, 7);
      months.set(month, (months.get(month) || 0) + 1);
    }
  }
  const measures = {
    lus: all.reduce((n, s) => n + s.read, 0), esprits: all.length, experts: experts.length,
    genres: distinct(all.flatMap(({ edition: e }) => (e.kinds || []).map((g, i) => e.kind_ids?.[i] || norm(g)))),
    auteurs: distinct(all.flatMap(({ edition }) => (edition.authors || []).map(norm))),
    allies: peak([...families.keys()].map((f) => circle.members.filter((s) => s.element?.family === f).length)),
    mois: peak(months.values()), equipe_s: circle.members.filter((s) => s.rank === "S").length,
    longueur: peak(all.map((s) => s.read)), familles: elements(all, "family"), familles_s: elements(experts, "family"),
    archetypes: elements(all, "id"), archetypes_s: elements(experts, "id"),
  };
  const awards = [], achievements = (progress?.hauts_faits || []).map((item) => {
    const { mesure, minimum } = item.condition;
    const value = measures[mesure] || 0;
    const day = records.awards?.[item.id];
    if (!day && value >= minimum) awards.push(item.id);
    return { ...item, value, earned: Boolean(day || value >= minimum) };
  });
  return { all, ...circle, achievements, changes: { ranks, awards }, families };
}

export function suggestions(source, result) {
  const candidates = [];
  const active = new Map(result.all.map((s) => [s.edition.id, s]));
  const seen = new Set(result.all.map((s) => s.edition.series_id));
  const known = new Set(result.all.map((s) => s.element?.id));
  for (const edition of source.editions) {
    const volumes = source.volumesOf(edition.id);
    const out = volumes.filter((v) => isOut(v, source.today));
    const remaining = out.filter((v) => v.state === "possede" && !v.read);
    if (!remaining.length) continue;
    const spirit = active.get(edition.id);
    const add = (priority, title, left, count = 0) => candidates.push({
      priority, title, edition, left, count, state: priority === 0 ? "a-portee" : "apprentissage",
      read: spirit?.read || 0, total: out.length,
    });
    if (spirit) {
      if (isFinished(edition, volumes, source.today) && remaining.length + spirit.read === out.length)
        add(0, "L’ultime chapitre", remaining.length);
      if (spirit.next && spirit.next.rank !== "S" && spirit.next.left <= remaining.length)
        add(1, "Le prochain éveil", spirit.next.left);
      const last = out.filter(hasXp).map((v) => v.read_at).filter(Boolean).sort().at(-1);
      if (last && Date.parse(source.today) - Date.parse(last.slice(0, 10)) >= 30 * 86400000)
        add(2, "Les chemins oubliés", 1);
    } else if (!seen.has(edition.series_id) && remaining.some((v) => v.number === 1 || (v.number == null && out.length === 1))) {
      const element = source.known.get(edition.series_id);
      if (element && !known.has(element.id)) add(3, "Une voie inconnue", 1);
      if (element) add(4, "L’union des esprits", 1, result.families.get(element.family) || 0);
      add(5, "L’esprit endormi", 1);
    }
  }
  candidates.sort((a, b) => a.priority - b.priority || a.count - b.count || a.left - b.left || a.edition.series.localeCompare(b.edition.series, "fr"));
  const chosen = [];
  for (const diverse of [true, false]) for (const item of candidates) {
    if (chosen.some((s) => s.edition.series_id === item.edition.series_id || (diverse && s.title === item.title))) continue;
    chosen.push(item);
    if (chosen.length === 3) return chosen;
  }
  return chosen;
}

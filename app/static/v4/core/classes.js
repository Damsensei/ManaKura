/* Classe d'un personnage : une collection, ses séries possédées, et les matrices. Purement visuel : la classe ne change ni
   le mana, ni l'expérience, ni les compétences, ni aucun chiffre, et rien n'en est enregistré.

   Fonctions pures : ni réseau, ni store, ni page. Les règles vivent dans les matrices (classes/*.json, lues par
   core/class-rules.js) ; ce module ne connaît aucun nom de classe de matrice, seulement les deux noms d'attente.

   Entrée d'une classe : [{ id, demographic, genres: [{ id, label }] }], les séries avec au moins un tome possédé.
   Contrat et règles : docs/CONTRATS.md, « Classe d'une collection ». */

export const BEGINNER = "Apprenti"; // moins de séries que le seuil
export const UNKNOWN = "Aventurier"; // ni démographie, ni genre reconnu
const MIXED = "mixte";
const TIE = 1e-8; // en dessous : deux premiers à égalité

const text = (v) => typeof v === "string" && v.trim() !== "";
const amount = (v) => typeof v === "number" && Number.isFinite(v);
const unique = (list, key) => new Set(list.map((x) => x?.[key])).size === list.length;
const plain = (label) => String(label ?? "").trim().toLocaleLowerCase("fr");

// ------------------------------------------------------------------ contrôle des matrices
function checkBases(raw) {
  const list = raw?.bases;
  if (!Array.isArray(list) || !list.length || !Number.isInteger(raw.seuil) || raw.seuil < 1) return "seuil ou liste absents";
  if (!list.every((b) => text(b?.code) && text(b.libelle) && text(b.classe)) || !unique(list, "code")) return "code, libellé ou classe manquant ou en double";
  return list.some((b) => b.code === MIXED) ? null : `« ${MIXED} » absent`;
}
function checkTitles(raw, codes) {
  const list = raw?.classes;
  if (!Array.isArray(list) || !list.length) return "liste absente";
  if (!list.every((c) => text(c?.id) && text(c.libelle)) || !unique(list, "id")) return "identifiant ou libellé manquant ou en double";
  return list.every((c) => codes.every((code) => text(c.titres?.[code]))) ? null : "titre manquant pour une démographie";
}
function checkGenres(raw, archetypes) {
  const list = raw?.genres;
  if (!Array.isArray(list) || !list.length) return "liste absente";
  if (!list.every((g) => text(g?.id) && text(g.genre)) || !unique(list, "id") || new Set(list.map((g) => plain(g.genre))).size !== list.length) return "genre manquant ou en double";
  if (!list.every((g) => amount(g.poids) && g.poids >= 0)) return "poids invalide";
  return list.every((g) => (g.archetype === null ? g.poids === 0 : archetypes.has(g.archetype))) ? null : "archétype inconnu";
}
function checkBonus(raw) {
  const list = raw?.bonus;
  if (!Array.isArray(list)) return "liste absente";
  return list.every((b) => text(b?.titre) && Number.isInteger(b.seuil) && b.seuil > 0 && amount(b.part) && b.part > 0 && b.part <= 1
    && Array.isArray(b.series) && b.series.length >= b.seuil && b.series.every((s) => text(s?.id)) && unique(b.series, "id")) && unique(list, "titre") ? null : "titre, seuil, part ou séries invalides";
}

/**
 * Prépare les quatre matrices ({ bases, genres, titles, bonus } bruts, ou null si illisibles). Une matrice absente ou
 * incohérente n'est jamais appliquée à moitié : elle désactive ce qui en dépend et figure dans `problems`.
 * `base` null : aucune classe possible.
 */
export function prepare({ bases = null, genres = null, titles = null, bonus = null } = {}) {
  const problems = [];
  const refuse = (name, reason) => { problems.push(`${name} : ${reason}`); return null; };
  const version = bases?.version ?? null;
  const same = (raw) => raw.version === version && Number.isInteger(version);
  const use = (name, raw, check) => {
    if (!raw) return refuse(name, "absente");
    if (!same(raw)) return refuse(name, `version ${raw.version ?? "absente"}, attendue ${version ?? "?"}`);
    const reason = check(raw);
    return reason ? refuse(name, reason) : raw;
  };
  const base = use("bases", bases, checkBases);
  const codes = base ? base.bases.map((b) => b.code) : [];
  const named = base && use("titres", titles, (raw) => checkTitles(raw, codes));
  const weighed = named && use("genres", genres, (raw) => checkGenres(raw, new Set(named.classes.map((c) => c.id))));
  const extra = base && use("bonus", bonus, checkBonus);
  return {
    version, problems,
    base: base && { threshold: base.seuil, byCode: new Map(base.bases.map((b) => [b.code, b])) },
    archetypes: named && new Map(named.classes.map((c) => [c.id, c])),
    genres: weighed && { byId: new Map(weighed.genres.map((g) => [g.id, g])), byLabel: new Map(weighed.genres.map((g) => [plain(g.genre), g])) },
    bonus: extra ? extra.bonus : [],
  };
}

// ------------------------------------------------------------------ calcul
/** Règle d'un genre, par identifiant, sinon par nom. */
export const genreRule = (genre, genres) => genres.byId.get(genre.id) || genres.byLabel.get(plain(genre.label));

/** Une série ne vote qu'une fois : au plus fort poids par archétype, ramené à une somme de 1. Aussi pour core/traits.js. */
export function shares(series, genres) {
  const best = new Map();
  for (const genre of series.genres || []) {
    const rule = genreRule(genre, genres);
    if (!rule || !rule.archetype || !rule.poids) continue;
    if (rule.poids > (best.get(rule.archetype)?.weight || 0)) best.set(rule.archetype, { weight: rule.poids });
  }
  const sum = [...best.values()].reduce((total, b) => total + b.weight, 0);
  return [...best].map(([archetype, b]) => [archetype, b.weight / sum]);
}

function rankArchetypes(series, genres) {
  const scores = new Map();
  let voters = 0;
  for (const s of series) {
    const votes = shares(s, genres);
    if (votes.length) voters += 1;
    for (const [archetype, share] of votes) scores.set(archetype, (scores.get(archetype) || 0) + share);
  }
  const ranking = [...scores].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const tied = ranking.length > 1 && ranking[0][1] - ranking[1][1] < TIE;
  return { voters, ranking, tied, first: ranking.length && !tied ? ranking[0][0] : null };
}

/** Genres qui ont mené à l'archétype retenu : [{ label, series }], du plus fréquent au moins fréquent. */
function reasons(series, genres, archetype) {
  const count = new Map();
  for (const s of series) {
    const seen = new Set();
    for (const g of s.genres || []) {
      const rule = genreRule(g, genres);
      if (rule?.archetype === archetype && rule.poids && !seen.has(rule.id)) { seen.add(rule.id); count.set(rule.genre, (count.get(rule.genre) || 0) + 1); }
    }
  }
  return [...count].map(([label, n]) => ({ label, series: n })).sort((a, b) => b.series - a.series || a.label.localeCompare(b.label, "fr"));
}

function bonuses(series, rules) {
  const ids = new Set(series.map((s) => s.id));
  return rules.bonus.filter((b) => {
    const mine = b.series.filter((s) => ids.has(s.id)).length;
    return mine >= b.seuil && mine + TIE >= b.part * ids.size;
  }).map((b) => ({ title: b.titre, companion: b.familier || null }));
}

/**
 * Classe d'une collection. `rules` vient de `prepare`.
 * → { available, title, base, archetype, bonus: [{ title, companion }], why } ; `why` porte de quoi l'expliquer.
 * `available` faux : les bases manquent, aucune classe n'est affichée plutôt qu'une classe inventée.
 */
export function classify(list, rules) {
  if (!rules?.base) return { available: false, title: null, base: null, archetype: null, bonus: [], why: null };
  const series = [...new Map((list || []).map((s) => [s.id, s])).values()];
  const { threshold, byCode } = rules.base;
  const votes = new Map();
  for (const s of series) if (s.demographic !== MIXED && byCode.has(s.demographic)) votes.set(s.demographic, (votes.get(s.demographic) || 0) + 1);
  const recognised = [...votes.values()].reduce((a, b) => a + b, 0);
  const why = { series: series.length, threshold, recognised, votes: [...votes].map(([code, n]) => ({ code, label: byCode.get(code).libelle, series: n })).sort((a, b) => b.series - a.series),
    dominant: null, voters: 0, tied: false, genres: [] };
  if (series.length < threshold) return { available: true, title: BEGINNER, base: BEGINNER, archetype: null, bonus: [], why };

  const lead = [...votes].find(([, n]) => n * 2 > recognised)?.[0];
  const code = recognised ? lead || MIXED : null;
  why.dominant = code && { code, label: byCode.get(code).libelle };
  const base = code ? byCode.get(code).classe : UNKNOWN;
  const result = { available: true, title: base, base, archetype: null, bonus: bonuses(series, rules), why };
  if (!rules.genres) return result;
  const { first, tied, voters } = rankArchetypes(series, rules.genres);
  Object.assign(why, { tied, voters });
  if (!first) return result;
  const archetype = rules.archetypes.get(first);
  why.genres = reasons(series, rules.genres, first);
  return { ...result, title: code ? archetype.titres[code] : archetype.libelle, archetype: { id: first, label: archetype.libelle, family: archetype.famille || null, role: archetype.role || null } };
}

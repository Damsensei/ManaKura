/* Écritures enregistrées d'abord sur l'appareil : lesquelles, et ce qu'elles changent dans les données affichées.
   Fonctions pures : ni réseau, ni stockage (core/offline.js), ni page.

   N'y mettre qu'une écriture qui se rejoue sans second effet et dont le résultat se calcule ici. Un achat, une vente ou un
   prix restent contrôlés par le serveur : lui seul connaît le registre (docs/CONTRATS.md, « Enregistrer d'abord ici »). */

const RULES = [
  ["PUT", /^\/api\/volumes\/([^/]+)\/owned$/, owned],
  ["POST", /^\/api\/volumes\/([^/]+)\/read$/, read],
  ["POST", /^\/api\/volumes\/([^/]+)\/read-until$/, readUntil],
  ["PUT", /^\/api\/editions\/([^/]+)\/follow$/, follow],
  ["PATCH", /^\/api\/todos\/(\d+)$/, todo],
  ["DELETE", /^\/api\/todos\/(\d+)$/, todoGone],
];
const ruleOf = (method, path) => RULES.find(([m, re]) => m === method && re.test(path));

export const isLocalFirst = (method, path) => Boolean(ruleOf(method, path));

/** Applique une écriture à { data, todos } (réponses de /api/data et /api/todos). Sans effet si elle y figure déjà. Vrai si quelque chose a changé. */
export function applyWrite(state, { method, path, body }) {
  const rule = ruleOf(method, path);
  if (!rule || !state.data) return false;
  return Boolean(rule[2](state, decodeURIComponent(path.match(rule[1])[1]), body || {}));
}

const volumeOf = (state, id) => (state.data.volumes || []).find((v) => v.id === id);
const editionOf = (state, id) => (state.data.editions || []).find((e) => e.id === id);
const bump = (item, key, by) => { if (item && typeof item[key] === "number") item[key] = Math.max(0, item[key] + by); };

function owned(state, id, body) {
  const v = volumeOf(state, id);
  if (!v || typeof body.owned !== "boolean" || (v.state === "possede") === body.owned) return false;
  const e = editionOf(state, v.edition_id);
  const today = state.data.today;
  const before = v.state;
  if (body.owned) v.state = "possede";
  else if (v.release_date && today && v.release_date > today) v.state = "a_paraitre";
  else if (!v.release_date && v.release_known !== false) v.state = "date_inconnue";
  else v.state = e?.following === "suivie" ? "manquant" : "non_suivi";
  bump(e, "owned", body.owned ? 1 : -1);
  if (body.state) v.state = body.state; // écriture annulée : l'état d'avant, tel quel
  const lacking = (s) => ["manquant", "non_suivi"].includes(s) && !v.not_sold; // suivie ou non, comme le serveur
  if (lacking(before)) bump(e, "missing", -1);
  if (lacking(v.state)) bump(e, "missing", 1);
  if (!v.read) bump(e, "to_read", body.owned ? 1 : -1);
  if (e) e.complete = e.owned > 0 && !e.missing;
  return true;
}

function setRead(state, v, on, day, noted = state.data.today || null) {
  if (Boolean(v.read) === on) return false;
  v.read = on;
  v.read_at = on ? day : null;
  v.read_on = on ? noted : null;
  const e = editionOf(state, v.edition_id);
  bump(e, "read_count", on ? 1 : -1);
  if (v.state === "possede") bump(e, "to_read", on ? -1 : 1);
  return true;
}
function read(state, id, body) {
  const v = volumeOf(state, id);
  return Boolean(v) && setRead(state, v, body.read !== false, body.read_at || body.day || state.data.today || null, body.day || undefined);
}
function readUntil(state, id, body) {
  const target = volumeOf(state, id);
  if (!target || typeof target.number !== "number") return false;
  const on = body.read !== false;
  const day = (v) => ({ sortie: v.release_date || null, inconnue: null })[body.dates] ?? (body.dates && body.dates !== "jour" ? null : body.day || state.data.today || null);
  return state.data.volumes.filter((v) => v.edition_id === target.edition_id && typeof v.number === "number" && (on ? v.number <= target.number : v.number >= target.number))
    .map((v) => setRead(state, v, on, day(v))).some(Boolean);
}

function follow(state, id, body) {
  const e = editionOf(state, id);
  if (!e || typeof body.following !== "boolean") return false;
  const value = body.following ? "suivie" : "abandonnée";
  if (e.following === value) return false;
  e.following = value;
  return true;
}

function todo(state, id, body) {
  const t = state.todos.find((x) => x.id === Number(id));
  if (!t || Object.entries(body).every(([k, v]) => t[k] === v)) return false;
  Object.assign(t, body);
  return true;
}
function todoGone(state, id) {
  const left = state.todos.filter((x) => x.id !== Number(id));
  if (left.length === state.todos.length) return false;
  state.todos = left;
  return true;
}

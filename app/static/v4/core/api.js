/* Accès à l'API : un seul point d'entrée pour tous les appels réseau du front 4.0.
   - En-tête X-Requested-With: fetch (exigé par le serveur pour toute écriture).
   - 401 → redirection vers /login.
   - Erreurs lisibles en français (jamais un message Pydantic brut).
   - Serveur injoignable : délégué au gestionnaire hors ligne (core/offline.js) s'il est branché. */

import { isApp, saveFile } from "./android.js";

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, network = false, conflicts = [] } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.network = network;
    this.conflicts = conflicts; // [{ copy, reason }] d'une vente refusée
  }
}

/* Collection de cette page : nommée dans chaque requête dès que /api/status l'a donnée. Un autre onglet peut
   ouvrir une autre collection : celle-ci continue d'écrire dans la sienne. */
export const COLLECTION_HEADER = "X-ManaKura-Collection";
let collection = null;
export function setCollection(id) { collection = id || null; }
export const collectionId = () => collection;

/* Portée : change à chaque passage d'une collection à l'autre (core/collections.js). Une lecture partie dans l'ancienne
   n'aboutit pas dans la nouvelle ; un module qui garde des réponses en mémoire les oublie avec onScope. */
let scope = 0;
const scoped = new Set();
export const scopeId = () => scope;
export function onScope(fn) { scoped.add(fn); return () => scoped.delete(fn); }
export function enterScope(id) {
  scope += 1;
  setCollection(id);
  for (const fn of scoped) { try { fn(); } catch (error) { console.error(error); } }
}
/** Réponse arrivée après le changement de collection : à ignorer, comme une lecture abandonnée. */
export class ScopeChanged extends Error {
  constructor() {
    super("La collection affichée a changé.");
    this.name = "AbortError";
  }
}

/* Vue d'ensemble affichée : aucune écriture ne peut partir vers « la » collection, il n'y en a pas. */
let gathered = false;
export function setGathered(on) { gathered = Boolean(on); }
/** Adresses du compte, hors de toute collection (app/access.py, niveaux PUBLIC, SESSION et ADMIN). */
const ACCOUNT_PATHS = /^\/api\/(collections|profils|comptes|logout|login|versions\/application|coffre\/nuit|account\/password|ensemble\/rapprochements)(\/|\?|$)/;

/* Écritures en cours et actions qui en enchaînent plusieurs : le changement de collection les attend. */
const running = { writes: 0, actions: 0 };
let batch = false; // une action en cours a déjà écrit : elle finit dans sa collection
const counted = async (kind, promise) => {
  running[kind] += 1;
  try { return await promise; } finally { running[kind] -= 1; if (!running.actions) batch = false; }
};
/** Suite de requêtes à terminer dans sa collection (lire puis écrire). */
export const hold = (promise) => counted("writes", promise);
/** Action de l'interface : attendue jusqu'au bout si elle a commencé à écrire, sinon un instant (ses lectures sont abandonnées). */
export const soften = (promise) => counted("actions", promise);
const pause = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
/** Vrai dès que plus aucune écriture n'est en route ; faux si l'une d'elles n'en finit pas. */
export async function settled({ hard = 20_000, soft = 2_000 } = {}) {
  const start = performance.now();
  for (let quiet = 0; quiet < 2;) {
    const elapsed = performance.now() - start;
    if (!running.writes && (!running.actions || (!batch && elapsed > soft))) quiet += 1;
    else { quiet = 0; if (elapsed > hard) return false; }
    await pause(quiet ? 0 : 40);
  }
  return true;
}
/** Adresse ouverte sans script (image, lien) : la collection passe dans l'adresse. */
export function withCollection(url) {
  if (!collection || !String(url || "").startsWith("/api/") || /[?&]collection=/.test(url)) return url; // déjà nommée : vue d'ensemble
  return `${url}${url.includes("?") ? "&" : "?"}collection=${encodeURIComponent(collection)}`;
}

/* Compte de cette page. Si un autre s'est connecté depuis dans ce navigateur, le serveur refuse (412) au lieu
   d'enregistrer sous son nom. */
export const ACCOUNT_HEADER = "X-ManaKura-Account";
let account = null;
export function setAccount(id) { account = id || null; }

let networkHandler = null;
/** Branché par core/offline.js : reçoit {path, method, body, error} et renvoie une Response ou lève. */
export function setNetworkHandler(fn) { networkHandler = fn; }
let localWriter = null;
let onlineListener = null;
/** Écriture enregistrée d'abord sur l'appareil (core/offline.js) : reçoit { path, method, body, collection }, renvoie une promesse
    de réponse, ou null si elle doit partir directement. */
export function setLocalWriter(fn) { localWriter = fn; }
/** Appelé à chaque réponse du serveur (sert à détecter le retour en ligne). */
export function setOnlineListener(fn) { onlineListener = fn; }

const GONE = "Collection introuvable."; // app/access.py : supprimée, ou accès retiré
let lostListener = null;
/** Appelé quand le serveur ne connaît plus la collection demandée pour ce compte. */
export function setLostListener(fn) { lostListener = fn; }

const FIELD_LABELS = {
  current: "Mot de passe actuel", new: "Nouveau mot de passe", monthly_budget: "Budget mensuel",
  discord_webhook: "Webhook Discord", mangacollec_user: "Pseudo MangaCollec",
  host: "Serveur", port: "Port", sender: "Adresse d'expédition", default_to: "Destinataire habituel", user: "Identifiant", to: "Destinataire",
  url: "Adresse", name: "Nom", id: "Identifiant", price: "Prix", label: "Libellé", text: "Texte",
  notify_days_before: "Jours de rappel", upcoming_days: "Horizon", used_ratio: "Coefficient occasion",
};

function pydanticMessage(item) {
  const field = [...(item.loc || [])].reverse().find((x) => typeof x === "string" && x !== "body");
  const label = field ? FIELD_LABELS[field] || field : "Valeur";
  const ctx = item.ctx || {};
  const reasons = {
    missing: "obligatoire",
    string_too_short: `trop court (${ctx.min_length ?? "?"} caractères minimum)`,
    string_too_long: `trop long (${ctx.max_length ?? "?"} caractères maximum)`,
    too_short: "liste trop courte",
    too_long: "liste trop longue",
    string_pattern_mismatch: "format non reconnu",
    greater_than_equal: `doit être au moins ${ctx.ge}`,
    less_than_equal: `doit être au plus ${ctx.le}`,
    greater_than: `doit être supérieur à ${ctx.gt}`,
    less_than: `doit être inférieur à ${ctx.lt}`,
    float_parsing: "nombre attendu", int_parsing: "nombre entier attendu", bool_parsing: "oui/non attendu",
    literal_error: "choix non autorisé", json_invalid: "données illisibles",
  };
  const reason = reasons[item.type] || String(item.msg || "invalide").replace(/^Value error,\s*/i, "");
  return `${label} : ${reason}`;
}

/** Message lisible à partir d'un corps d'erreur FastAPI. */
export function errorMessage(body, status) {
  const detail = body?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) return detail.slice(0, 3).map(pydanticMessage).join(" · ");
  if (status === 403) return "Action refusée.";
  if (status === 404) return "Élément introuvable (supprimé entre-temps ?).";
  if (status === 409) return "Conflit : l'élément a changé entre-temps, rechargez.";
  if (status === 413) return "Fichier trop volumineux.";
  if (status === 429) return "Trop de demandes : réessayez dans un instant.";
  if (status >= 500) return "Le serveur a rencontré une erreur. Réessayez ; si cela persiste, téléchargez le diagnostic (Paramètres › Aide et diagnostic).";
  return `Erreur ${status}`;
}

function buildInit(options) {
  const { body, headers = {}, noQueue, patient, reads, background, ...rest } = options; // eslint-disable-line no-unused-vars
  const init = { credentials: "same-origin", ...rest, headers: { "X-Requested-With": "fetch", ...(collection ? { [COLLECTION_HEADER]: collection } : {}), ...(account ? { [ACCOUNT_HEADER]: account } : {}), ...headers } };
  const raw = typeof body === "string" || body instanceof ArrayBuffer || body instanceof Blob || body instanceof FormData;
  if (body !== undefined && body !== null && !raw) {
    init.body = JSON.stringify(body);
    init.headers["Content-Type"] = "application/json";
  } else if (body !== undefined && body !== null) {
    init.body = body;
  }
  return init;
}

/* Lecture sans réponse (serveur figé, Wi-Fi perdu sans coupure) : fetch n'abandonne pas de lui-même et la page resterait
   sur son squelette. Le délai mesure le silence, pas la durée : chaque morceau reçu le relance, un réseau lent n'est donc
   pas coupé. Il est plus long quand le serveur interroge lui-même un site. Jamais sur une écriture : on ne saurait pas si
   elle a été faite. */
const SILENCE_MS = 30_000;
const ONLINE_SILENCE_MS = 90_000;
const ONLINE = /\/(identify|casting|info|reference|prices)(\?|$)|\/(shops\/search|catalog\/anilist|discover\/)/;

function watchSilence(path, signal) {
  const controller = new AbortController();
  const stop = () => controller.abort(signal.reason);
  if (signal?.aborted) stop();
  else signal?.addEventListener("abort", stop, { once: true });
  let timer = null;
  const done = () => { clearTimeout(timer); signal?.removeEventListener("abort", stop); };
  const heard = () => {
    clearTimeout(timer);
    timer = setTimeout(() => controller.abort(new ApiError("Le serveur ne répond pas. Vérifiez la connexion, puis réessayez.", { network: true })),
      ONLINE.test(path) ? ONLINE_SILENCE_MS : SILENCE_MS);
  };
  heard();
  return { signal: controller.signal, done, follow(response) {
    if (!response.body || response.status === 304) { done(); return response; } // « rien de nouveau » : une réponse 304 ne se reconstruit pas avec un corps
    heard();
    const body = response.body.pipeThrough(new TransformStream({ transform(chunk, out) { heard(); out.enqueue(chunk); }, flush: done }));
    const heardResponse = new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
    // Coupure pendant la lecture : le navigateur n'en dit que « Failed to fetch » ; rendre la vraie raison.
    for (const read of ["json", "text"]) {
      heardResponse[read] = () => Response.prototype[read].call(heardResponse).catch((error) => {
        done();
        if (controller.signal.aborted) throw controller.signal.reason;
        throw error instanceof TypeError ? new ApiError("Serveur injoignable.", { network: true }) : error;
      });
    }
    return heardResponse;
  } };
}

/**
 * Appel brut. Renvoie la Response (ok ou 304) ; lève ApiError sinon.
 * options : { method, body (objet → JSON, ou chaîne/ArrayBuffer/Blob), headers, signal,
 *             noQueue (true = jamais enregistrée sur l'appareil : la réponse du serveur est indispensable), patient (true = réponse longue à préparer, sans délai),
 *             background (true = envoi de la file, collection nommée : ne retient pas un changement de collection),
 *             reads (true = POST qui calcule sans rien écrire : même délai qu'une lecture) }
 */
export function request(path, options = {}) {
  const reading = (options.method || "GET").toUpperCase() === "GET" || options.reads;
  const named = options.headers && COLLECTION_HEADER in options.headers;
  if (gathered && !reading && !named && !ACCOUNT_PATHS.test(path)) {
    return Promise.reject(new ApiError("Choisissez d'abord une collection : la vue d'ensemble ne modifie rien."));
  }
  if (reading) return issue(path, options, named ? null : scope);
  if (options.background) return issue(path, options, null);
  if (!named && running.actions && !ACCOUNT_PATHS.test(path)) batch = true;
  const method = options.method.toUpperCase();
  const first = options.noQueue ? null : localWriter?.({ path, method, body: options.body, collection: options.headers?.[COLLECTION_HEADER] || collection });
  return hold(first ? first.then((answer) => answer || issue(path, options, null)) : issue(path, options, null));
}

async function issue(path, options, from) {
  const method = (options.method || "GET").toUpperCase();
  const origin = options.headers?.[COLLECTION_HEADER] || collection;
  const watch = (method === "GET" || options.reads) && !options.patient ? watchSilence(path, options.signal) : null;
  let response;
  try {
    response = await fetch(path, buildInit({ ...options, method, ...(watch ? { signal: watch.signal } : {}) }));
    if (watch) response = watch.follow(response);
  } catch (error) {
    watch?.done();
    if (from !== null && from !== scope) throw new ScopeChanged();
    if (error?.name === "AbortError" || error instanceof ApiError) throw error;
    if (networkHandler && !options.noQueue) return networkHandler({ path, method, body: options.body, headers: options.headers, collection: origin, error });
    throw new ApiError("Serveur injoignable.", { network: true });
  }
  onlineListener?.();
  if (from !== null && from !== scope) throw new ScopeChanged();
  if (response.status === 401) {
    location.href = "/login";
    throw new ApiError("Session expirée : reconnexion nécessaire.", { status: 401 });
  }
  if (!response.ok && response.status !== 304) {
    const body = await response.json().catch(() => ({}));
    if (response.status === 404 && body?.detail === GONE) lostListener?.(origin);
    throw new ApiError(errorMessage(body, response.status), { status: response.status, detail: body?.detail ?? null, conflicts: body?.conflicts });
  }
  return response;
}

/** GET JSON. */
export async function get(path, options = {}) {
  const from = options.headers && COLLECTION_HEADER in options.headers ? null : scope;
  const body = await (await request(path, options)).json();
  if (from !== null && from !== scope) throw new ScopeChanged();
  return body;
}

/** Écriture JSON (POST, PUT, PATCH, DELETE) ; renvoie le corps JSON (ou {} si vide). */
export function send(path, method = "POST", body = {}, options = {}) {
  const answer = async () => {
    const text = await (await request(path, { ...options, method, body })).text();
    return text ? JSON.parse(text) : {};
  };
  return options.reads ? answer() : hold(answer()); // jusqu'à la fin de la réponse
}

/** Télécharge une réponse binaire (export, sauvegarde) sous le nom donné par le serveur. */
export async function download(path, fallbackName = "export", { onResponse, ...options } = {}) {
  const response = await request(path, { patient: true, ...options });
  onResponse?.(response);
  const disposition = response.headers.get("Content-Disposition") || "";
  const name = disposition.match(/filename="?([^";]+)"?/)?.[1] || fallbackName;
  const blob = await response.blob();
  if (isApp) { await saveFile(name, blob); return name; }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return name;
}

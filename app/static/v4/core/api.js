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
export const COLLECTION_HEADER = "X-MangaTrack-Collection";
let collection = null;
export function setCollection(id) { collection = id || null; }
export const collectionId = () => collection;
/** Adresse ouverte sans script (image, lien) : la collection passe dans l'adresse. */
export function withCollection(url) {
  if (!collection || !String(url || "").startsWith("/api/")) return url;
  return `${url}${url.includes("?") ? "&" : "?"}collection=${encodeURIComponent(collection)}`;
}

/* Compte de cette page. Si un autre s'est connecté depuis dans ce navigateur, le serveur refuse (412) au lieu
   d'enregistrer sous son nom. */
export const ACCOUNT_HEADER = "X-MangaTrack-Account";
let account = null;
export function setAccount(id) { account = id || null; }

let networkHandler = null;
/** Branché par core/offline.js : reçoit {path, method, body, error} et renvoie une Response ou lève. */
export function setNetworkHandler(fn) { networkHandler = fn; }
let onlineListener = null;
/** Appelé à chaque réponse du serveur (sert à détecter le retour en ligne). */
export function setOnlineListener(fn) { onlineListener = fn; }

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
  const { body, headers = {}, noQueue, patient, reads, ...rest } = options; // eslint-disable-line no-unused-vars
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
    if (!response.body) { done(); return response; }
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
 *             noQueue (true = jamais mis en file hors ligne), patient (true = réponse longue à préparer, sans délai),
 *             reads (true = POST qui calcule sans rien écrire : même délai qu'une lecture) }
 */
export async function request(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const watch = (method === "GET" || options.reads) && !options.patient ? watchSilence(path, options.signal) : null;
  let response;
  try {
    response = await fetch(path, buildInit({ ...options, method, ...(watch ? { signal: watch.signal } : {}) }));
    if (watch) response = watch.follow(response);
  } catch (error) {
    watch?.done();
    if (error?.name === "AbortError" || error instanceof ApiError) throw error;
    if (networkHandler && !options.noQueue) return networkHandler({ path, method, body: options.body, headers: options.headers, error });
    throw new ApiError("Serveur injoignable.", { network: true });
  }
  onlineListener?.();
  if (response.status === 401) {
    location.href = "/login";
    throw new ApiError("Session expirée : reconnexion nécessaire.", { status: 401 });
  }
  if (!response.ok && response.status !== 304) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(errorMessage(body, response.status), { status: response.status, detail: body?.detail ?? null, conflicts: body?.conflicts });
  }
  return response;
}

/** GET JSON. */
export const get = (path, options = {}) => request(path, options).then((r) => r.json());

/** Écriture JSON (POST, PUT, PATCH, DELETE) ; renvoie le corps JSON (ou {} si vide). */
export async function send(path, method = "POST", body = {}, options = {}) {
  const response = await request(path, { ...options, method, body });
  const text = await response.text();
  return text ? JSON.parse(text) : {};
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

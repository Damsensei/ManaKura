/* Composants d'interface du front 4.0 (voir app/static/v4/README.md pour les signatures).
   Tous renvoient des éléments DOM (jamais de HTML à concaténer) : pas d'injection possible,
   et compatibles CSP (aucun attribut style= ; les valeurs dynamiques passent par des
   propriétés CSS posées via element.style.setProperty, autorisé par la CSP). */

import { collectionId, onScope, soften, withCollection } from "./api.js";
import { STATE_LABELS, volumeState } from "./store.js";
import { collectionLabel, collections, currentCollection, hasSeveral, isReadOnly, isTogether, onCollections, openCollection, openCollections, openTogether, pendingCollection } from "./collections.js";
import { currentClass, onClass } from "./class-tag.js";
import { trackWindow } from "./router.js";
import { date as fmtDate, num, percent, plural } from "./format.js";

// ------------------------------------------------------------------ fabrique DOM
const SVG_NS = "http://www.w3.org/2000/svg";

/** Espaces insécables du français, à l'affichage seulement : pas de « ? » seul en début de ligne. Les attributs (value, placeholder,
    href…) n'y passent jamais ; saisie, option (son texte peut être sa valeur) et texte à recopier restent exacts. */
const EXACT = new Set(["TEXTAREA", "OPTION", "CODE", "PRE"]);
const typo = (el, text) => (EXACT.has(el.tagName) ? String(text) : String(text).replace(/ (?=[?!:;»])/g, "\u00a0").replace(/« /g, "«\u00a0"));

/**
 * h("button", { class: "btn", type: "button", on: { click }, vars: { "--p": 40 }, dataset: {…} }, enfants…)
 * Attributs : class, text, on, vars, dataset, aria-*, data-*, booléens (true → présent, false/null → absent).
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = Array.isArray(value) ? value.filter(Boolean).join(" ") : value;
    else if (key === "text") el.textContent = typo(el, value);
    else if (key === "on") Object.entries(value).forEach(([ev, fn]) => fn && el.addEventListener(ev, fn));
    else if (key === "vars") Object.entries(value).forEach(([k, v]) => el.style.setProperty(k, String(v)));
    else if (key === "dataset") Object.entries(value).forEach(([k, v]) => { if (v !== undefined && v !== null) el.dataset[k] = v; });
    else if (key in el && typeof value !== "string" && key !== "list") el[key] = value;
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  append(el, children);
  return el;
}

/** Ajoute des enfants (chaînes, nœuds, tableaux ; null/false ignorés). */
export function append(parent, children) {
  for (const child of [children].flat(Infinity)) {
    if (child === null || child === undefined || child === false || child === "") continue;
    parent.append(child instanceof Node ? child : document.createTextNode(typo(parent, child)));
  }
  return parent;
}

/** Échappe une chaîne pour un gabarit HTML (à éviter : préférer h()). */
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/** Icône du jeu SVG unique (sprite #i-<nom> défini dans index.html). */
export function icon(name, cls = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", `ico${cls ? ` ${cls}` : ""}`);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

/** Teinte stable (0-359) dérivée d'un texte : couvertures de remplacement. */
export function hueOf(text) {
  let hash = 0;
  for (const ch of String(text || "")) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return hash % 360;
}

// ------------------------------------------------------------------ boutons et actions
/**
 * Button({ label, icon, variant: "primary"|"secondary"|"ghost"|"danger", size: "small", href,
 *          onClick, type, iconOnly, title, attrs })
 */
export function Button({ label, icon: ico, variant = "secondary", size, href, onClick, type = "button", iconOnly = false, title, block = false, write, attrs = {} } = {}) {
  const cls = ["btn", variant !== "secondary" && `btn--${variant}`, size === "small" && "btn--small", iconOnly && "btn--icon", block && "btn--block"];
  const content = [ico ? icon(ico) : null, iconOnly ? h("span", { class: "sr-only", text: label }) : label];
  const mark = writeMark(write, href);
  if (href) return h("a", { class: cls, href, title: title || (iconOnly ? label : null), ...mark, ...attrs }, content);
  return h("button", { class: cls, type, title: title || (iconOnly ? label : null), on: { click: onClick }, ...mark, ...attrs }, content);
}

/**
 * Collection en lecture seule (partagée en lecture ou archivée) : tout élément `data-write` disparaît (css/base.css), même si
 * les droits arrivent après lui. Button, Chip et les entrées de Menu le posent avec `write: true` ; "prefs" ne masque que
 * dans sa propre collection archivée, où les préférences sont figées avec elle. Ailleurs : h(…, { "data-write": true }).
 */
const writeMark = (write, href = "") => ({ "data-write": write || String(href || "").startsWith("#/ajout") });

/** Formulaire laissé visible en lecture seule : ses champs se lisent, sans saisie possible. */
export function readableForm(form) {
  if (isReadOnly()) for (const control of form.elements) control.disabled = true;
  return form;
}

/**
 * Exécute une action liée à un bouton : désactive, indique l'attente, affiche l'erreur en toast.
 *   guard(button, async () => { … })  → renvoie le résultat ou undefined si erreur.
 */
export async function guard(button, action, { success } = {}) {
  if (button) { button.disabled = true; button.setAttribute("aria-busy", "true"); }
  try {
    const result = await soften(action());
    if (success) toast(typeof success === "function" ? success(result) : success, { tone: "success" });
    return result;
  } catch (error) {
    if (error?.name !== "AbortError") toast(error?.message || String(error), { tone: "error" });
    return undefined;
  } finally {
    if (button) { button.disabled = false; button.removeAttribute("aria-busy"); }
  }
}

// ------------------------------------------------------------------ étincelle du mana
/** Texte où ✦ est un décor ambré, muet pour les lecteurs d'écran. */
export const sparkle = (text) => String(text).split("✦").flatMap((part, i) => (i ? [h("span", { class: "mana-spark", "aria-hidden": "true", text: "✦" }), part] : [part])).filter(Boolean);

// ------------------------------------------------------------------ Tag, Chip
const TONES = new Set(["read", "owned", "missing", "ordered", "unreleased", "loan", "gold", "brand"]);
/** Tag statique : Tag("Lu", { tone: "read", icon: "check" }) — toujours icône + texte pour un état. */
export function Tag(label, { tone, icon: ico, title } = {}) {
  return h("span", { class: ["tag", TONES.has(tone) && `tag--${tone}`], title }, ico ? icon(ico) : null, label);
}

/** Chip interactif (filtre) : Chip("Seinen", { pressed, count, onClick, icon }). */
export function Chip(label, { pressed = false, count, icon: ico, onClick, title, write } = {}) {
  return h("button", { class: "chip", type: "button", "aria-pressed": String(Boolean(pressed)), title, ...writeMark(write), on: { click: onClick } },
    ico ? icon(ico) : null, label, count !== undefined ? h("span", { class: "chip-count", text: num(count) }) : null);
}

// ------------------------------------------------------------------ couverture, jauges
/** Couverture 2:3 ; sans image (ou image en échec) → couverture typographique teintée. */
export function Cover({ src, title = "", number, alt = "", loading = "lazy" } = {}) {
  const placeholder = () => {
    const initials = String(title).split(/\s+/).filter((w) => w.length > 2 || /^\p{Lu}/u.test(w)).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
    return h("span", { class: "cover cover--placeholder", vars: { "--hue": hueOf(title) }, role: alt ? "img" : null, "aria-label": alt || null },
      h("span", { class: "cover-initials", "aria-hidden": "true", text: initials }),
      h("span", { class: "cover-title", "aria-hidden": "true", text: title }),
      number !== undefined && number !== null ? h("span", { class: "cover-num", "aria-hidden": "true", text: `t. ${number}` }) : null);
  };
  if (!src) return placeholder();
  const wrap = h("span", { class: "cover" });
  const img = h("img", { src: withCollection(src), alt, loading, decoding: "async" });
  img.addEventListener("error", () => wrap.replaceWith(placeholder()), { once: true });
  wrap.append(img);
  return wrap;
}

/** Jauge simple : Meter({ value, max, tone: "brand"|"read"|"danger", label }). */
export function Meter({ value = 0, max = 100, tone, label } = {}) {
  const p = percent(value, max);
  return h("div", { class: ["meter", tone && `meter--${tone}`], role: "meter", "aria-valuemin": "0", "aria-valuemax": String(max), "aria-valuenow": String(value), "aria-label": label, vars: { "--p": p } },
    h("span", { class: "meter-fill" }));
}

/**
 * Double jauge possession / lecture : Gauge({ owned, read, total, legend: true }).
 * Segmentée par tome jusqu'à 60 tomes. Possession = encre, lecture = vert.
 */
export function Gauge({ owned = 0, read = 0, total = 0, legend = true, compact = false } = {}) {
  const n = Math.max(total, owned, 1);
  const segmented = n <= 60 && n > 1;
  const label = `Possédés ${owned} sur ${total}, lus ${read}`;
  return h("div", { class: "gauge", role: "img", "aria-label": label, dataset: segmented ? { segments: "" } : {}, vars: { "--n": n } },
    h("div", { class: "gauge-bar gauge-bar--owned", vars: { "--p": percent(owned, n) } }, h("span")),
    h("div", { class: "gauge-bar gauge-bar--read", vars: { "--p": percent(read, n) } }, h("span")),
    legend ? h("div", { class: "gauge-legend", "aria-hidden": "true" },
      h("span", { class: "gauge-key" }, h("b", { text: `${num(owned)}/${num(total)}` }), compact ? null : " possédés"),
      h("span", { class: "gauge-key gauge-key--read" }, compact ? "lu " : null, h("b", { text: num(read) }), compact ? null : " lus")) : null);
}

// ------------------------------------------------------------------ tomes : 8 états
const STATE_ICON = { manquant: "plus", commande: "package", precommande: "clock", "non-paru": "calendar", "autre-edition": "copy" };

const STATE_TONE = { lu: ["read", "check"], possede: ["owned", "books"], manquant: ["missing", "plus"], commande: ["ordered", "package"], precommande: ["ordered", "clock"], "non-paru": ["unreleased", "calendar"], "autre-edition": ["owned", "copy"] };
/** [ton, icône] du Tag d'un état de tome (design system §6), commun à la fiche et à la bibliothèque. */
export const stateTone = (state) => STATE_TONE[state] || STATE_TONE["non-paru"];

/** « Déjà possédé : édition Collector » (Catalog.elsewhere_label). */
export const elsewhereText = (v) => `Déjà possédé en « ${v.owned_elsewhere || "autre édition"} »`;

/** Libellé complet d'un tome (info-bulle et aria-label). */
export function volumeLabel(v, st = volumeState(v)) {
  const parts = [`Tome ${v.number ?? "?"}`];
  if (st.state === "non-paru") parts.push(v.release_date ? `Non paru · ${fmtDate(v.release_date)}` : "Non paru · date inconnue");
  else if (st.state === "precommande" && v.release_date) parts.push(`Précommandé · ${fmtDate(v.release_date)}`);
  else if (st.state === "autre-edition") parts.push(elsewhereText(v));
  else parts.push(STATE_LABELS[st.state]);
  if (st.loaned) parts.push(`prêté à ${v.loaned_to}`);
  return parts.join(" · ");
}

/**
 * Case de tome : VolumeTile(volume, { mode: "collection"|"lecture", size: "m"|"s", href, onClick, selected }).
 * Forme = possession, icône = lecture/prêt, couleur en renfort (docs/DESIGN-SYSTEM.md §États).
 */
export function VolumeTile(v, { mode = "collection", size = "m", href, onClick, selected, state: forced } = {}) {
  const st = forced ? { state: forced, loaned: false } : volumeState(v);
  const label = volumeLabel(v, st);
  const attrs = {
    class: ["vol", size === "s" && "vol--s", selected && "is-selected"],
    dataset: { state: st.state, mode, volumeId: v.id },
    title: label, "aria-label": label,
  };
  const children = [
    h("span", { "aria-hidden": "true", text: size === "s" ? "" : v.number ?? "?" }),
    // Taille s (légende) : icône aussi, centrée — la légende doit rester lisible en niveaux de gris.
    st.state === "lu" ? icon("check", "vol-check") : null,
    STATE_ICON[st.state] ? icon(STATE_ICON[st.state], "vol-ico") : null,
    st.loaned ? h("span", { class: "vol-loan", "aria-hidden": "true" }, icon("arrow-out")) : null,
  ];
  if (href) return h("a", { ...attrs, href }, children);
  if (onClick) return h("button", { ...attrs, type: "button", "aria-pressed": selected === undefined ? null : String(Boolean(selected)), on: { click: (e) => onClick(v, e) } }, children);
  return h("span", { ...attrs, role: "img" }, children);
}

const LEGEND_ITEMS = {
  collection: [["possede", "Possédé · à lire"], ["lu", "Lu"], ["manquant", "Manquant"], ["commande", "Commandé"], ["precommande", "Précommandé"], ["non-paru", "Non paru"], ["autre-edition", "En autre édition"], ["pret", "Prêté"]],
  lecture: [["lu", "Lu"], ["possede", "Possédé · à lire"], ["hors", "Pas dans la collection"], ["pret", "Prêté"]],
};

/**
 * Légende unique : Legend({ mode, active, onToggle }). Avec onToggle, chaque entrée devient un
 * filtre (bouton aria-pressed) ; sinon simple légende. Mêmes formes miniatures que les cases.
 */
export function Legend({ mode = "collection", active = null, onToggle } = {}) {
  const items = LEGEND_ITEMS[mode] || LEGEND_ITEMS.collection;
  const sample = (key) => {
    if (key === "pret") return loanSample(mode);
    const forced = key === "hors" ? "manquant" : key;
    return VolumeTile({ id: "legend", number: "" }, { size: "s", mode, state: forced });
  };
  return h("div", { class: "legend", role: onToggle ? "group" : "list", "aria-label": "Légende des tomes" },
    items.map(([key, label]) => (onToggle
      ? h("button", { class: "legend-item", type: "button", "aria-pressed": String(active === key), on: { click: () => onToggle(active === key ? null : key) } }, sample(key), label)
      : h("span", { class: "legend-item", role: "listitem" }, sample(key), label))));
}
function loanSample(mode) {
  const tile = VolumeTile({ id: "legend", number: "" }, { size: "s", mode, state: "possede" });
  tile.append(h("span", { class: "vol-loan", "aria-hidden": "true" }, icon("arrow-out")));
  return tile;
}

// ------------------------------------------------------------------ carte manga
/** Badge d'état d'une série/édition : { label, tone, icon } (vocabulaire unique R-08). */
export function seriesBadge(item) {
  const missing = item.missing ?? 0;
  const loaned = item.loaned ?? 0;
  if (missing > 0) return { label: `Manque ${num(missing)}`, tone: "missing", icon: "plus" };
  if (item.complete && /termin/i.test(item.statusLabel || item.status_label || item.status || "")) return { label: "Complète", tone: "gold", icon: "star" };
  if (loaned > 0) return { label: "Prêté", tone: "loan", icon: "arrow-out" };
  if ((item.owned ?? 0) > 0) return { label: "À jour", tone: "read", icon: "check" };
  return null;
}

/**
 * Carte manga : MangaCard(item, { href, density }). `item` = série agrégée (store.series) ou édition.
 * Couverture 2:3, badge d'état, titre 2 lignes, double jauge, prochaine sortie.
 */
export function MangaCard(item, { href, onClick } = {}) {
  const title = item.title ?? item.series ?? "";
  const owned = item.owned ?? 0;
  const total = item.total ?? item.released ?? owned;
  const read = item.read ?? item.read_count ?? 0;
  const badge = seriesBadge(item);
  const next = item.nextRelease ?? item.next_release;
  const nextText = next ? (typeof next === "object" ? `t. ${next.number ?? "?"} · ${fmtDate(next.release_date, { year: false })}` : fmtDate(next)) : null;
  const content = [
    badge ? h("span", { class: "manga-card-badge", dataset: { tone: badge.tone } }, icon(badge.icon), badge.label) : null,
    Cover({ src: item.cover, title }),
    h("h3", { class: "manga-card-title", text: title }),
    Gauge({ owned, read, total, compact: true }),
    nextText ? h("p", { class: "manga-card-meta" }, "Prochain : ", nextText) : null,
  ];
  const label = `${title} — ${badge ? `${badge.label}, ` : ""}${owned} sur ${total} possédés, ${read} lus`;
  if (href) return h("a", { class: "manga-card", href, "aria-label": label }, content);
  return h("button", { class: "manga-card", type: "button", "aria-label": label, on: { click: onClick } }, content);
}

// ------------------------------------------------------------------ états
/** EmptyState({ icon, title, text, action: { label, href|onClick, icon } }) — une seule action primaire. */
export function EmptyState({ icon: ico = "shelf", title, text, action } = {}) {
  return h("section", { class: "empty" },
    icon(ico, "empty-art"),
    title ? h("h2", { text: title }) : null,
    text ? h("p", { text }) : null,
    action ? Button({ ...action, variant: "primary" }) : null);
}

/** ErrorState({ message, onRetry }) — carte d'erreur avec « Réessayer ». */
export function ErrorState({ message, onRetry, title = "Quelque chose n'a pas fonctionné" } = {}) {
  return h("div", { class: "error-state", role: "alert" }, icon("alert"),
    h("div", {}, h("p", {}, h("strong", { text: title })), h("p", { text: message }),
      onRetry ? Button({ label: "Réessayer", icon: "refresh", onClick: onRetry, size: "small" }) : null));
}

/** Skeleton({ kind: "cards"|"lines"|"tiles", count }) — squelettes aux dimensions finales. */
export function Skeleton({ kind = "cards", count = 8 } = {}) {
  if (kind === "lines") return h("div", { class: "stack-s", "aria-hidden": "true" }, Array.from({ length: count }, (_, i) => h("div", { class: ["skeleton skeleton--line", i % 3 === 2 && "short"] })));
  if (kind === "tiles") return h("div", { class: "vol-grid", "aria-hidden": "true" }, Array.from({ length: count }, () => h("div", { class: "skeleton vol" })));
  return h("div", { class: "manga-grid", "aria-hidden": "true" }, Array.from({ length: count }, () => h("div", { class: "stack-s" }, h("div", { class: "skeleton skeleton--cover" }), h("div", { class: "skeleton skeleton--line" }), h("div", { class: "skeleton skeleton--line short" }))));
}

// ------------------------------------------------------------------ toasts
/** Messages dans la fenêtre modale ouverte (tout ce qui est hors d'elle est masqué et inerte), sinon dans la page. */
function toastHost(leaving = null) {
  const host = document.getElementById("toasts") || h("div", { id: "toasts", class: "toasts", "aria-live": "polite" });
  const target = [...document.querySelectorAll("dialog[open]")].filter((d) => d !== leaving).pop() || document.body;
  if (host.parentNode !== target) target.append(host);
  return host;
}

/**
 * toast(message, { tone: "info"|"success"|"error", action: { label, onClick, anywhere }, duration })
 * L'action (« Annuler », « Voir ») appartient à la collection où elle est née : si une autre est ouverte depuis, on y
 * revient d'abord. `anywhere` : action sans rapport avec une collection.
 */
export function toast(message, { tone = "info", action, duration } = {}) {
  const origin = collectionId();
  const act = async () => {
    if (action.anywhere || !origin || (origin === collectionId() && !isTogether()) || await switchCollection(origin)) action.onClick?.();
  };
  const host = toastHost();
  const ico = tone === "error" ? "alert" : tone === "success" ? "check" : "info";
  const el = h("div", { class: ["toast", `toast--${tone}`], role: tone === "error" ? "alert" : "status" }, icon(ico), h("span", { class: "toast-msg" }, sparkle(message)));
  const close = () => el.remove();
  if (action) el.append(h("button", { class: "btn btn--small", type: "button", text: action.label, on: { click: () => { close(); act(); } }, dataset: { origin: action.anywhere ? null : origin } }));
  host.append(el);
  while (host.children.length > 3) host.firstElementChild.remove();
  setTimeout(close, duration ?? (action ? 7000 : tone === "error" ? 6000 : 3500));
  return close;
}

// ------------------------------------------------------------------ Modal, Sheet
function overlay(kind, { title, content, actions = [], onClose, label, keepsDraft = false } = {}) {
  const dialog = h("dialog", { class: kind, "aria-label": label || title });
  const body = h("div", { class: "overlay-body" });
  append(body, typeof content === "function" ? content() : content);
  const head = h("header", { class: "overlay-head" }, h("h2", { text: title }),
    Button({ label: "Fermer", icon: "x", variant: "ghost", iconOnly: true, onClick: () => ask("fermer") }));
  dialog.append(head, body);
  let foot = null;
  if (actions.length) {
    foot = h("footer", { class: "overlay-foot" }, actions.map((a) => (a instanceof Node ? a : Button({ ...a, onClick: (e) => a.onClick ? a.onClick(e, api) : close(a.value) }))));
    dialog.append(foot);
  }
  let closed = false;
  let resolveClosed;
  const closedPromise = new Promise((r) => { resolveClosed = r; });
  function close(value) {
    if (closed) return;
    closed = true;
    release();
    toastHost(dialog);
    if (dialog.open) dialog.close();
    dialog.remove();
    onClose?.(value);
    resolveClosed(value);
  }
  // Saisie non enregistrée : champ encore affiché dont la valeur a changé. Hors formulaire, listes et cases s'appliquent aussitôt.
  const before = new Map();
  const valueOf = (el) => (el.matches("[type=checkbox], [type=radio]") ? el.checked : el.value);
  const drafts = "input:not([type=search]), textarea, form select";
  body.addEventListener("focusin", (e) => { if (e.target.matches(drafts) && !before.has(e.target)) before.set(e.target, valueOf(e.target)); });
  const unsaved = () => [...before].some(([el, value]) => body.contains(el) && (el.form || !el.matches("[type=checkbox], [type=radio]")) && valueOf(el) !== value);
  let asking = false;
  /** Fermeture qui n'est pas un choix explicite : demande avant de perdre une saisie. → fermée ? */
  async function ask(value = "echap") {
    if (closed) return true;
    if (asking) return false;
    if (!keepsDraft && unsaved()) {
      asking = true;
      const lose = await confirmDialog({ title: "Abandonner la saisie ?", text: "Ce que vous avez saisi dans cette fenêtre n'est pas enregistré.", confirmLabel: "Abandonner", cancelLabel: "Continuer la saisie", danger: true });
      asking = false;
      if (!lose) return false;
    }
    close(value);
    return true;
  }
  dialog.addEventListener("cancel", (e) => { e.preventDefault(); ask("echap"); });
  // Le navigateur peut fermer lui-même la fenêtre (second Échap de suite dans Chrome), sans « cancel » annulable.
  dialog.addEventListener("close", (e) => { if (e.target === dialog && !closed) { dialog.showModal(); ask("echap"); } });
  dialog.addEventListener("click", (e) => { if (e.target === dialog) ask("dehors"); }); // clic sur le fond
  document.body.append(dialog);
  dialog.showModal();
  const release = trackWindow({ ask: () => ask("echap"), close: () => close("echap") });
  toastHost();
  const api = { el: dialog, body, foot, close, closed: closedPromise };
  return api;
}

/** Modal — formulaires courts et confirmations : Modal({ title, content, actions:[{label, variant, value, onClick(e, modal)}], onClose }) → { el, body, close(value), closed } */
export const Modal = (options) => overlay("modal", options);

/** Sheet — panneau latéral (desktop) / feuille du bas (mobile), même API que Modal. `keepsDraft` : la saisie survit à la fermeture. */
export const Sheet = (options) => overlay("sheet", options);

/** Confirmation : await confirmDialog({ title, text, confirmLabel, danger }) → true/false. */
export function confirmDialog({ title = "Confirmer", text = "", confirmLabel = "Confirmer", cancelLabel = "Annuler", danger = false } = {}) {
  const modal = Modal({
    title, content: h("p", { text }),
    actions: [{ label: cancelLabel, variant: "ghost", value: false }, { label: confirmLabel, variant: danger ? "danger" : "primary", value: true, attrs: danger ? { class: "btn btn--danger btn--solid" } : {} }],
  });
  return modal.closed.then((v) => v === true);
}

// ------------------------------------------------------------------ Tabs, Segmented
/**
 * Tabs({ items: [{ id, label, href?, count? }], current, onChange, label }) — liens si href
 * (navigation par route, aria-current), sinon boutons (role=tab, aria-selected).
 */
export function Tabs({ items, current, onChange, label = "Onglets" } = {}) {
  const routed = items.some((i) => i.href);
  const tabs = h("nav", { class: "tabs", role: routed ? null : "tablist", "aria-label": label },
    items.map((item) => {
      const children = [item.icon ? icon(item.icon) : null, item.label, item.count !== undefined ? h("span", { class: "tab-count", text: num(item.count) }) : null];
      if (item.href) return h("a", { class: "tab", href: item.href, "aria-current": item.id === current ? "page" : null }, children);
      return h("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(item.id === current), on: { click: () => onChange?.(item.id) } }, children);
    }));
  // Téléphone : l'onglet ouvert peut être hors de la partie visible de la barre défilante.
  // Un bord estompé dit qu'il en reste de ce côté.
  const fade = () => {
    const rest = tabs.scrollWidth - tabs.clientWidth - tabs.scrollLeft;
    tabs.classList.toggle("has-before", tabs.scrollLeft > 4);
    tabs.classList.toggle("has-after", rest > 4);
  };
  tabs.addEventListener("scroll", fade, { passive: true });
  new ResizeObserver(fade).observe(tabs); // police chargée, téléphone tourné
  requestAnimationFrame(() => {
    const active = tabs.querySelector("[aria-current], [aria-selected=true]");
    if (active && tabs.scrollWidth > tabs.clientWidth) tabs.scrollLeft = active.offsetLeft - tabs.offsetLeft - (tabs.clientWidth - active.offsetWidth) / 2;
    fade();
  });
  return tabs;
}

/** Picker({ label, options: [{ value, label }], value, onChange, icon, prefix }) — choix exclusif replié : un bouton court qui montre
    le choix en cours et ouvre un menu. Pour un tri ou un filtre secondaire, là où Segmented prendrait toute une rangée. */
export function Picker({ label, options, value, onChange, icon: ico, prefix = "" } = {}) {
  const text = h("span");
  const show = (current) => {
    value = current;
    const name = options.find((o) => o.value === value)?.label || "";
    text.textContent = prefix + name;
    button.setAttribute("aria-label", `${label} : ${name}`);
  };
  const button = h("button", { class: "btn picker", type: "button", "aria-haspopup": "menu", title: label,
    on: { click: () => Menu(button, options.map((o) => ({ label: o.label, icon: o.value === value ? "check" : null, current: o.value === value, onClick: () => { show(o.value); onChange?.(o.value); } }))) } },
  ico ? icon(ico) : null, text, icon("chevron-down", "ico-s"));
  show(value);
  return button;
}

/** Segmented({ options: [{ value, label, icon }], value, onChange, label }) — choix exclusif court. */
export function Segmented({ options, value, onChange, label } = {}) {
  const group = h("div", { class: "segmented", role: "group", "aria-label": label });
  const buttons = options.map((o) => h("button", {
    type: "button", "aria-pressed": String(o.value === value), title: o.title,
    on: { click: () => { buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === buttons[options.indexOf(o)]))); onChange?.(o.value); } },
  }, o.icon ? icon(o.icon) : null, o.iconOnly ? h("span", { class: "sr-only", text: o.label }) : o.label));
  group.append(...buttons);
  return group;
}

// ------------------------------------------------------------------ Menu
let openMenu = null;
/**
 * Menu(anchor, items) — ouvre un menu sous `anchor`. items : [{ label, hint, icon, href, onClick, danger, current } | "sep"].
 * Fermeture : Échap, clic dehors, choix. Navigation clavier ↑ ↓ Début Fin.
 */
export function Menu(anchor, items) {
  closeMenu();
  const menu = h("div", { class: "menu", role: "menu" });
  const close = () => closeMenu();
  for (const item of items) {
    if (item === "sep") { menu.append(h("div", { class: "menu-sep", role: "separator" })); continue; }
    const content = [item.icon ? icon(item.icon) : null, h("span", {}, item.label, item.hint ? h("small", { text: item.hint }) : null)];
    const attrs = { class: ["menu-item", item.danger && "danger"], role: "menuitem", tabindex: "-1", "aria-current": item.current ? "true" : null, ...writeMark(item.write, item.href) };
    menu.append(item.href
      ? h("a", { ...attrs, href: item.href, on: { click: close } }, content)
      : h("button", { ...attrs, type: "button", on: { click: () => { close(); anchor.focus(); item.onClick?.(); } } }, content));
  }
  document.body.append(menu);
  const r = anchor.getBoundingClientRect();
  const mr = menu.getBoundingClientRect();
  const left = Math.max(8, Math.min(r.left, window.innerWidth - mr.width - 8));
  const below = r.bottom + 6 + mr.height < window.innerHeight;
  menu.style.setProperty("left", `${left}px`);
  menu.style.setProperty("top", `${below ? r.bottom + 6 : Math.max(8, r.top - mr.height - 6)}px`);
  anchor.setAttribute("aria-expanded", "true");
  const entries = () => [...menu.querySelectorAll(".menu-item")].filter((el) => el.offsetParent || el.getClientRects().length); // sans les actions masquées
  entries()[0]?.focus();
  const onKey = (e) => {
    const list = entries();
    const i = list.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); close(); anchor.focus(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); list[(i + 1) % list.length]?.focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); list[(i - 1 + list.length) % list.length]?.focus(); }
    else if (e.key === "Home") { e.preventDefault(); list[0]?.focus(); }
    else if (e.key === "End") { e.preventDefault(); list[list.length - 1]?.focus(); }
    else if (e.key === "Tab") close();
  };
  const onDown = (e) => { if (!menu.contains(e.target) && !anchor.contains(e.target)) close(); };
  document.addEventListener("keydown", onKey);
  // Différé : le geste qui ouvre le menu ne doit pas le refermer. Annulé s'il est déjà clos, sinon il fermerait le menu suivant.
  const listen = setTimeout(() => document.addEventListener("pointerdown", onDown), 0);
  window.addEventListener("resize", close, { once: true });
  openMenu = { menu, anchor, cleanup: () => { clearTimeout(listen); window.removeEventListener("resize", close); document.removeEventListener("keydown", onKey); document.removeEventListener("pointerdown", onDown); } };
  return { close };
}
export function closeMenu() {
  if (!openMenu) return;
  openMenu.cleanup();
  openMenu.menu.remove();
  openMenu.anchor.setAttribute("aria-expanded", "false");
  openMenu = null;
}

// ------------------------------------------------------------------ collections
/** Ouvre une collection depuis un bouton : dit pourquoi si elle ne s'ouvre pas, ou si la page a dû changer. Vrai si elle est ouverte. */
export async function switchCollection(id, options) {
  try {
    const { opened, why } = await openCollection(id, options);
    if (opened && why) toast(why);
    return opened;
  } catch (error) {
    if (error?.name !== "AbortError") toast(error?.message || String(error), { tone: "error" });
    return false;
  }
}

/** « Annuler » encore affiché après un changement de collection : dire à laquelle il s'applique. */
onScope(() => {
  for (const button of document.querySelectorAll(".toast button[data-origin]")) {
    const from = collections().find((c) => c.id === button.dataset.origin);
    const msg = button.parentElement.querySelector(".toast-msg");
    if (!from || msg.querySelector(".toast-from")) continue;
    msg.append(h("span", { class: "toast-from", text: ` (${collectionLabel(from)})` }));
  }
});

/**
 * Collections en rangée, sous l'en-tête : le nom affiché est toujours visible et un geste ouvre l'une des autres, ou
 * toutes ensemble. Masquée s'il n'y en a qu'une.
 */
export function CollectionRow() {
  const row = h("div", { class: "chip-row", role: "group", "aria-label": "Changer de collection" });
  const said = h("span", { class: "sr-only", role: "status" });
  const el = h("div", { class: "collection-row", hidden: true }, row, said);
  const chips = new Map(); // gardées d'un dessin à l'autre : le focus reste où il est
  let shown = null;
  const badge = h("span", { class: "chip-class", "aria-hidden": "true" }); // redit dans la description de la puce
  const chip = (id, onClick) => {
    if (!chips.has(id)) {
      const b = Chip("", { onClick });
      b.dataset.open = id;
      chips.set(id, b);
    }
    return chips.get(id);
  };
  const ALL = "*"; // repère de la puce, jamais envoyé
  const center = () => { const b = chips.get(shown); if (b) row.scrollLeft = Math.max(0, b.offsetLeft - row.offsetLeft - (row.clientWidth - b.offsetWidth) / 2); };
  new ResizeObserver(center).observe(row); // rotation du téléphone : la puce active reste visible
  const draw = () => {
    const here = currentCollection();
    el.hidden = !hasSeveral() || !here;
    if (el.hidden) return;
    const items = [...openCollections().map((c) => ({ id: c.id, label: collectionLabel(c), on: !isTogether() && c.id === here.id,
      hint: c.archived_at ? "Archivée · lecture seule" : c.role === "lecteur" ? "Lecture seule" : null, go: () => switchCollection(c.id) })),
    { id: ALL, label: "Toutes les collections", on: isTogether(), go: () => openTogether() }];
    const nodes = items.map(({ id, label, on, hint, go }) => {
      const b = chip(id, go);
      b.setAttribute("aria-pressed", String(on));
      if (pendingCollection() === id) b.setAttribute("aria-busy", "true"); else b.removeAttribute("aria-busy");
      const klass = on && id !== ALL ? currentClass() : null;
      badge.textContent = klass || badge.textContent;
      b.title = [label, klass, hint].filter(Boolean).join(" · ");
      b.replaceChildren(icon(on ? "check" : id === ALL ? "grid" : hint ? "shield" : "books"), h("span", { class: "truncate", text: label }), klass ? badge : "", hint ? h("span", { class: "sr-only", text: ` (${hint})` }) : "");
      return b;
    });
    if (nodes.length !== row.children.length || nodes.some((n, i) => row.children[i] !== n)) row.replaceChildren(...nodes);
    const now = items.find((i) => i.on);
    if (now && now.id !== shown) {
      if (shown !== null) said.textContent = now.id === ALL ? "Toutes les collections affichées, en lecture." : `Collection affichée : ${now.label}.`;
      shown = now.id;
      requestAnimationFrame(center);
    }
  };
  draw();
  onCollections(draw);
  onClass(draw);
  return el;
}

const ROLE_HINT = { proprietaire: "Votre collection", contributeur: "Partagée avec vous", lecteur: "Partagée · lecture seule" };

/** Sélecteur de collection de la coquille (en-tête, barre latérale) ; masqué s'il n'y en a qu'une. */
export function CollectionSwitch() {
  const name = h("span", { class: "truncate" });
  const button = h("button", { class: "btn btn--ghost collection-switch", type: "button", "aria-haspopup": "menu", "aria-expanded": "false", hidden: true,
    on: { click: () => {
      if (button.getAttribute("aria-expanded") === "true") return;
      const here = currentCollection();
      const all = isTogether();
      const shown = (c) => !all && c.id === here?.id;
      Menu(button, [
        ...openCollections().map((c) => ({ label: collectionLabel(c), icon: shown(c) ? "check" : "books", current: shown(c),
          hint: c.archived_at ? "Archivée · lecture seule" : [c.owner && c.role !== "proprietaire" ? `De ${c.owner}` : null, ROLE_HINT[c.role]].filter(Boolean).join(" · "),
          onClick: () => { switchCollection(c.id); } })),
        { label: "Toutes les collections", icon: all ? "check" : "grid", current: all, hint: "Vue d'ensemble, en lecture", onClick: () => { openTogether(); } },
        "sep",
        { label: "Gérer les collections", icon: "settings", href: "#/parametres/collections" },
      ]);
    } } }, icon("books"), h("span", { class: "sr-only", text: "Collection affichée :" }), name, icon("chevron-down", "ico-s"));
  const draw = () => {
    const here = currentCollection();
    button.hidden = !hasSeveral() || !here;
    document.documentElement.classList.toggle("has-collections", !button.hidden);
    const label = isTogether() ? "Toutes les collections" : here ? collectionLabel(here) : "";
    name.textContent = label;
    button.title = label ? `Collection affichée : ${label}` : "";
  };
  draw();
  onCollections(draw);
  return button;
}

/**
 * Collection visée par une écriture (scan, import, vente) : CollectionTarget({ label: "Ajout dans" }).
 * Masqué s'il n'y a qu'une collection. La collection est lue une fois, à la création du composant :
 * c'est celle que l'utilisateur voit et confirme (`collection` pour en imposer une autre).
 */
export function CollectionTarget({ label = "Collection", collection } = {}) {
  const el = h("p", { class: "collection-target", hidden: true });
  const draw = () => {
    const target = collection || currentCollection();
    if (!target || !hasSeveral()) return false;
    el.dataset.collection = target.id;
    el.replaceChildren(icon("books"), h("span", {}, `${label} : `, h("strong", { text: target.name })),
      isReadOnly(target) ? Tag("Lecture seule", { icon: "shield" }) : "");
    el.hidden = false;
    return true;
  };
  // Liste pas encore reçue (écran ouvert directement par son adresse) : compléter à son arrivée.
  if (!draw()) { const off = onCollections(() => { if (draw()) off(); }); }
  return el;
}

// ------------------------------------------------------------------ formulaires
let fieldSeq = 0;
/** Field({ label, control, help, error }) — libellé au-dessus, aide en dessous ; relie aria-describedby. */
export function Field({ label, control, help, error, full = false } = {}) {
  const id = control.id || `f${++fieldSeq}`;
  control.id = id;
  const helpId = help ? `${id}-aide` : null;
  const errId = error ? `${id}-err` : null;
  if (helpId || errId) control.setAttribute("aria-describedby", [helpId, errId].filter(Boolean).join(" "));
  if (error) control.setAttribute("aria-invalid", "true");
  return h("div", { class: ["field", full && "full"] },
    h("label", { class: "field-label", for: id, text: label }), control,
    help ? h("p", { class: "field-help", id: helpId, text: help }) : null,
    error ? h("p", { class: "field-error", id: errId }, icon("alert", "ico-s"), error) : null);
}

/** Champ texte/nombre : input({ name, type, value, … }) avec la classe .input. */
export const input = (attrs = {}) => h("input", { class: "input", type: "text", ...attrs });
/** Liste déroulante : select({ name, value }, [[valeur, libellé], …]). */
export function select(attrs = {}, options = []) {
  const el = h("select", { class: "select", ...attrs, value: undefined });
  for (const [value, label] of options) el.append(h("option", { value, text: label, selected: String(value) === String(attrs.value ?? "") }));
  return el;
}
export const textarea = (attrs = {}) => h("textarea", { class: "textarea", ...attrs });

/** Interrupteur : Switch({ label, checked, onChange, name, hint }). */
export function Switch({ label, checked = false, onChange, name, disabled = false } = {}) {
  const box = h("input", { type: "checkbox", role: "switch", name, checked, disabled, on: { change: (e) => onChange?.(e.target.checked, e) } });
  return h("label", { class: "switch" }, box, h("span", { class: "switch-track", "aria-hidden": "true" }), h("span", { text: label }));
}

/** Case à cocher : Check({ label, checked, name, onChange }). */
export function Check({ label, checked = false, name, onChange } = {}) {
  return h("label", { class: "check" }, h("input", { type: "checkbox", name, checked, on: { change: (e) => onChange?.(e.target.checked, e) } }), h("span", { text: label }));
}

/** Notice({ tone: "info"|"warn"|"ok", text|children }) — message contextuel non bloquant. */
export function Notice({ tone = "info", text, children } = {}, ...more) {
  const ico = tone === "warn" ? "alert" : tone === "ok" ? "check" : "info";
  return h("div", { class: ["notice", tone !== "info" && `notice--${tone}`] }, icon(ico), h("div", {}, text ? h("p", { text }) : null, children, ...more));
}

/** En-tête de page : PageHead({ title, subtitle, actions: [nœuds], back: { href, label } }). */
export function PageHead({ title, subtitle, actions = [], back } = {}) {
  return h("div", { class: "stack-s" },
    back ? h("a", { class: "back-link", href: back.href }, icon("chevron-left"), back.label || "Retour") : null,
    h("header", { class: "page-head" },
      h("div", {}, h("h1", { text: title, tabindex: "-1" }), subtitle?.length ? h("p", {}, subtitle) : null),
      actions.length ? h("div", { class: "page-actions" }, actions) : null));
}

/** En-tête de section avec filet : SectionHead({ title, action }). */
export const SectionHead = ({ title, action } = {}) => h("div", { class: "section-head" }, h("h2", { text: title }), action || null);

export { plural };

/* Une seule barre de recherche, en haut de l'écran, pour toute l'application.
   Sans réglage, elle cherche partout (suggestions : main.js). Une page qui a sa propre liste la
   prend en charge le temps de son affichage : la saisie filtre alors la page, et « Chercher
   partout » rouvre les suggestions générales. */

import { Button, h, icon } from "./ui.js";

const field = document.getElementById("global-search");
const label = document.querySelector("label[for=global-search]");
const general = { label: label.textContent, placeholder: field.placeholder };
// Pile et non valeur unique : une page quittée avant la fin de son chargement ne remplace pas la suivante.
const scopes = [];

/** Écran tactile : prendre le focus ouvrirait le clavier par-dessus la page. */
const touch = () => matchMedia("(pointer: coarse)").matches;

/** Recherche de la page affichée, ou null : { onInput(q), onSubmit(q) }. */
export const pageScope = () => scopes.at(-1) || null;

/** Le champ est une liste à suggestions (partout) ou un simple champ de recherche (dans la page). */
export function setSuggesting(on) {
  const attrs = { role: "combobox", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": "search-results" };
  for (const [name, value] of Object.entries(attrs)) {
    if (!on) field.removeAttribute(name);
    else if (!field.hasAttribute(name)) field.setAttribute(name, value);
  }
}

function show() {
  const scope = pageScope();
  field.placeholder = scope?.placeholder || general.placeholder;
  label.textContent = scope?.label || general.label;
  field.value = scope?.text || "";
  field.closest(".global-search").classList.toggle("is-page", Boolean(scope));
  setSuggesting(!scope);
}

/**
 * Prend la barre pour la page : pageSearch({ label, placeholder, value, onInput, onSubmit }).
 * Renvoie { value, focus(), start(), done(), more, release() } : `start` place le curseur à l'arrivée
 * sur la page et `done` referme le clavier (l'un et l'autre selon l'appareil) ; `more` est la ligne
 * « Chercher partout » à poser dans la page ; `release` est à appeler en quittant la page.
 */
export function pageSearch({ label: name, placeholder, value = "", onInput = () => {}, onSubmit } = {}) {
  const everywhere = Button({ label: "", icon: "search", variant: "ghost", size: "small", onClick: () => window.dispatchEvent(new CustomEvent("mt4:search-everywhere")) });
  const more = h("div", { class: "search-everywhere", hidden: true }, everywhere);
  const scope = { label: name, placeholder, text: value, onSubmit, onInput(q) { scope.set(q); onInput(q); },
    set(q) {
      scope.text = q;
      more.hidden = !q.trim();
      everywhere.replaceChildren(icon("search"), h("span", { class: "truncate", text: `Chercher « ${q.trim()} » partout` }));
    } };
  scope.set(value);
  scopes.push(scope);
  show();
  return {
    more,
    get value() { return scope.text; },
    set value(q) { scope.set(q); if (pageScope() === scope) field.value = q; },
    focus(options) { if (pageScope() === scope) field.focus(options); },
    // Après le routeur, qui donne le focus à la page une fois celle-ci affichée.
    start() { if (!touch()) setTimeout(() => this.focus({ preventScroll: true }), 0); },
    done() { if (touch() && pageScope() === scope) field.blur(); },
    release() {
      const i = scopes.indexOf(scope);
      if (i < 0) return;
      scopes.splice(i, 1);
      if (i === scopes.length) show();
    },
  };
}

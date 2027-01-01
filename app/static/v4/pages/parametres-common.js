/* Paramètres et Profil — briques communes : groupes et lignes (même présentation partout), cartes, formulaires. */

import * as store from "../core/store.js";
import { send } from "../core/api.js";
import { Button, Sheet, guard, h, icon, input, toast } from "../core/ui.js";
import { plural } from "../core/format.js";

/** Changement de mot de passe : ce que coupe la case « Révoquer aussi ces accès », et ce qui reste ouvert sans elle. */
export const REVOKED_ACCESSES = "Jeton d'API, adresse du calendrier, adresse de la liste cadeaux, lien public et téléphones associés, dans toutes les collections de ce compte. Sans cette case, ils restent ouverts malgré le nouveau mot de passe.";
export function revokedText(done) {
  if (!done) return "";
  const cut = [done.api_token && plural(done.api_token, "jeton d'API", "jetons d'API"), done.calendar && plural(done.calendar, "adresse de calendrier", "adresses de calendrier"),
    done.gift && plural(done.gift, "liste cadeaux", "listes cadeaux"), done.showcase && plural(done.showcase, "lien public", "liens publics"), done.devices && plural(done.devices, "téléphone")].filter(Boolean);
  const left = done.unreadable ? ` ${plural(done.unreadable, "collection illisible non traitée", "collections illisibles non traitées")}.` : "";
  return ` ${cut.length ? `Accès révoqués : ${cut.join(", ")}.` : "Aucun autre accès n'était ouvert."}${left}`;
}

const EXPERT_KEY = "mt4:expert";
export function isExpert() { try { return localStorage.getItem(EXPERT_KEY) === "1"; } catch { return false; } }
export function setExpert(on) { try { if (on) localStorage.setItem(EXPERT_KEY, "1"); else localStorage.removeItem(EXPERT_KEY); } catch { /* indisponible */ } }

/** Groupe de lignes sous un titre. `note` : ce qu'il faut savoir avant d'agir. */
export function settingsGroup({ id, label, note = null, rows }) {
  const title = `settings-group-${id}`;
  return h("section", { class: "settings-group" }, h("h2", { class: "settings-group-title", id: title, text: label }), note,
    h("ul", { class: "list", "aria-labelledby": title }, rows));
}

/** Ligne : icône, libellé, indice, chevron. Un lien (`href`), un bouton (`onClick`) ou une simple information.
    `quick` : bouton posé sur la ligne, pour le geste le plus courant ; `opens` : la ligne mène plus loin (chevron). */
export function settingsRow({ icon: ico, label, hint, href, onClick, extra = null, quick = null, opens = true, danger = false, data = {} }) {
  const act = href || onClick;
  const words = [h("span", { text: label }), hint ? h("small", { text: hint }) : null];
  const before = h("span", { class: "settings-ico" }, icon(ico));
  const after = [extra, quick, act && opens ? icon("chevron-right", "ico-s settings-chevron") : null];
  const look = ["list-row settings-link", danger && "is-danger", !act && "is-plain"];
  const on = { click: onClick };
  // Deux boutons sur une ligne : ils restent voisins, et celui de la ligne en couvre toute la surface (CSS).
  if (quick) return h("li", { dataset: data }, h("div", { class: look }, before, h("button", { class: "list-row-main settings-open", type: "button", on }, words), after));
  const main = h("span", { class: "list-row-main" }, words);
  return h("li", { dataset: data }, href ? h("a", { class: look, href }, before, main, after)
    : onClick ? h("button", { class: look, type: "button", on }, before, main, after) : h("div", { class: look }, before, main, after));
}

/** Ce qu'on peut faire d'une collection, d'un compte ou d'un profil, en lignes. Chaque action : une ligne, et `run(close)`.
    Le panneau se ferme d'abord ; avec `wait`, il reste ouvert pendant l'appel au serveur et `run` le ferme. */
export function actionSheet({ title, intro = null, actions }) {
  const click = ({ run, wait }) => (e) => {
    if (wait) return guard(e.currentTarget, () => run(sheet.close));
    sheet.close();
    return run();
  };
  const sheet = Sheet({ title, content: h("div", { class: "stack" }, intro,
    h("ul", { class: "list settings-actions" }, actions.filter(Boolean).map((a) => settingsRow({ ...a, onClick: a.run ? click(a) : null })))) });
  return sheet;
}

export function card(title, intro, ...children) {
  return h("section", { class: "card stack" },
    h("div", { class: "stack-s" }, h("h3", { text: title }), intro ? h("p", { class: "muted small", text: intro }) : null),
    ...children);
}

export function form(onSubmit, ...children) {
  return h("form", { class: "stack", novalidate: false, on: { submit: (e) => { e.preventDefault(); onSubmit(new FormData(e.target), e.submitter, e.target); } } }, ...children);
}

export const submit = (label = "Enregistrer") => Button({ label, variant: "primary", type: "submit" });
export const numberInput = (name, value, attrs = {}) => input({ name, type: "number", inputmode: "decimal", step: "0.01", min: "0", value: value ?? "", ...attrs });

export async function saveSettings(values, button, message = "Enregistré.") {
  return guard(button, async () => {
    const all = await send("/api/settings", "PUT", values);
    store.patchSettings(all);
    toast(message, { tone: "success" });
    return all;
  });
}

export function copyField(value, label, done = "Adresse copiée.") {
  const field = input({ value, readonly: true, "aria-label": label });
  return h("div", { class: "row" }, h("div", { class: "grow" }, field),
    Button({ label: "Copier", icon: "copy", onClick: async () => {
      try { await navigator.clipboard.writeText(value); toast(done, { tone: "success" }); } catch { field.select(); }
    } }));
}

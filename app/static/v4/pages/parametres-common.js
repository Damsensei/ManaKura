/* Paramètres — briques communes aux rubriques (parametres.js, parametres-aide.js). */

import * as store from "../core/store.js";
import { send } from "../core/api.js";
import { Button, guard, h, input, toast } from "../core/ui.js";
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

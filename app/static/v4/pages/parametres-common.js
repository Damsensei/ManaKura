/* Paramètres — briques communes aux rubriques (parametres.js, parametres-aide.js). */

import * as store from "../core/store.js";
import { send } from "../core/api.js";
import { Button, guard, h, input, toast } from "../core/ui.js";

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
export const toNumber = (v) => (v === null || v === "" ? null : Number(String(v).replace(",", ".")));

export async function saveSettings(values, button, message = "Enregistré.") {
  return guard(button, async () => {
    const all = await send("/api/settings", "PUT", values);
    store.patchSettings(all);
    toast(message, { tone: "success" });
    return all;
  });
}

export function copyField(value, label) {
  const field = input({ value, readonly: true, "aria-label": label });
  return h("div", { class: "row" }, h("div", { class: "grow" }, field),
    Button({ label: "Copier", icon: "copy", onClick: async () => {
      try { await navigator.clipboard.writeText(value); toast("Adresse copiée.", { tone: "success" }); } catch { field.select(); }
    } }));
}

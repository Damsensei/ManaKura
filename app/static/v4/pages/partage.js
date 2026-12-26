/* Partage (audit 2026-12, R5/R6) : un seul composant pour la liste cadeaux et un seul pour
   l'abonnement agenda, utilisés dans Achats (emplacement principal) et Paramètres › Collection et données.
   Chaque composant lit son état (GET /api/gift, GET /api/calendar) et se redessine lui-même.
   Routes : POST /api/gift {action: create|title|disable}, POST /api/calendar {} | {action: "disable"}. */
import { get, send } from "../core/api.js";
import { Button, Field, Notice, guard, h, input, toast } from "../core/ui.js";
import { plural } from "../core/format.js";

/** Adresse en lecture seule + « Copier » (presse-papiers ; à défaut, sélection pour Ctrl+C). */
function addressField(url, label) {
  const field = input({ value: url, readonly: true, "aria-label": label, on: { focus: (e) => e.target.select() } });
  return h("div", { class: "row" }, h("div", { class: "grow" }, Field({ label, control: field })),
    h("div", { class: "self-end" }, Button({ label: "Copier", icon: "copy", onClick: async () => {
      try { await navigator.clipboard.writeText(url); toast("Adresse copiée.", { tone: "success" }); } catch { field.select(); toast("Sélectionnée : Ctrl+C pour copier."); }
    } })));
}

/** Liste cadeaux : page publique en lecture seule des articles « à acheter » marqués cadeau.
 *  `count` : nombre d'articles cadeau (affiché quand il est connu). */
export function GiftShare({ count = null } = {}) {
  const host = h("div", { class: "stack-s share-gift" });
  const draw = (gift) => {
    const url = gift.token ? `${location.origin}/gift/${gift.token}` : null;
    const act = (action, extra = {}) => (e) => guard(e.currentTarget, async () => {
      const r = await send("/api/gift", "POST", { action, ...extra });
      draw({ ...gift, ...r, token: action === "disable" ? null : r.token ?? gift.token });
    });
    host.replaceChildren(...[
      h("p", { class: "muted small", text: `${count != null ? `${plural(count, "article")} « à acheter » marqué${count > 1 ? "s" : ""} cadeau (menu ⋯ d'un article de Ma liste). ` : ""}Vos proches voient la liste en lecture seule, sans compte, avec prix indicatif et liens boutiques.` }),
      url ? h("form", { class: "row", on: { submit: (e) => { e.preventDefault(); const title = e.target.elements.title.value; guard(e.submitter, () => send("/api/gift", "POST", { action: "title", title }), { success: "Titre enregistré." }); } } },
        h("div", { class: "grow" }, Field({ label: "Titre de la page", control: input({ name: "title", maxlength: "120", value: gift.title || "", placeholder: "Idées cadeaux mangas" }) })),
        h("div", { class: "self-end" }, Button({ label: "Renommer", type: "submit" }))) : null,
      url ? addressField(url, "Adresse de la liste cadeaux") : Notice({ text: "Aucune adresse active." }),
      h("div", { class: "btn-row" },
        url && navigator.share ? Button({ label: "Partager", icon: "share", onClick: () => navigator.share({ title: gift.title || "Idées cadeaux mangas", url }).catch(() => {}) }) : null,
        url ? Button({ label: "Aperçu", icon: "external", href: url, attrs: { target: "_blank", rel: "noopener" } }) : null,
        Button({ label: url ? "Nouvelle adresse" : "Créer la liste cadeaux", icon: "share", variant: url ? "ghost" : "primary", onClick: act("create") }),
        url ? Button({ label: "Désactiver", icon: "x", variant: "danger", onClick: act("disable") }) : null),
      url ? h("p", { class: "muted xs", text: "« Nouvelle adresse » invalide l'ancienne." }) : null,
    ].filter(Boolean));
  };
  get("/api/gift").then(draw, () => draw({ token: null }));
  return host;
}

/** Abonnement agenda (.ics) aux sorties des séries suivies. */
export function CalendarShare() {
  const host = h("div", { class: "stack-s share-calendar" });
  const draw = (token) => {
    const url = token ? `${location.origin}/calendar/${token}.ics` : null;
    const act = (body) => (e) => guard(e.currentTarget, async () => draw((await send("/api/calendar", "POST", body)).token));
    host.replaceChildren(...[
      h("p", { class: "muted small", text: "Vos sorties à venir dans Google Agenda, Apple Calendrier, Outlook ou Thunderbird, mises à jour automatiquement. L'adresse est secrète : elle ne donne accès qu'au planning des sorties." }),
      url ? addressField(url, "Adresse d'abonnement") : null,
      h("div", { class: "btn-row" },
        url ? Button({ label: "S'abonner", icon: "calendar", href: url.replace(/^https?:/, "webcal:") }) : null,
        Button({ label: url ? "Nouvelle adresse" : "Créer l'adresse d'abonnement", icon: "calendar", variant: url ? "ghost" : "primary", onClick: act({}) }),
        url ? Button({ label: "Désactiver", icon: "x", variant: "danger", onClick: act({ action: "disable" }) }) : null),
      url ? h("p", { class: "muted xs", text: "« Nouvelle adresse » invalide l'ancienne." }) : null,
    ].filter(Boolean));
  };
  get("/api/calendar").then((info) => draw(info.token), () => draw(null));
  return host;
}

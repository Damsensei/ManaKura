/* Partage : liste cadeaux (Achats › Envies › Partager) et abonnement agenda (Achats › Plan),
   chacun à un seul endroit, là où on s'en sert.
   Chaque composant lit son état (GET /api/gift, GET /api/calendar) et se redessine lui-même.
   Routes : POST /api/gift {action: create|title|disable}, POST /api/calendar {} | {action: "disable"}. */
import * as store from "../core/store.js";
import { get, send } from "../core/api.js";
import { Button, Check, Field, Notice, guard, h, input, toast } from "../core/ui.js";
import { num } from "../core/format.js";

/** Adresse en lecture seule + « Copier » (presse-papiers ; à défaut, sélection pour Ctrl+C). */
function addressField(url, label) {
  const field = input({ value: url, readonly: true, "aria-label": label, on: { focus: (e) => e.target.select() } });
  return h("div", { class: "row" }, h("div", { class: "grow" }, Field({ label, control: field })),
    h("div", { class: "self-end" }, Button({ label: "Copier", icon: "copy", onClick: async () => {
      try { await navigator.clipboard.writeText(url); toast("Adresse copiée.", { tone: "success" }); } catch { field.select(); toast("Sélectionnée : Ctrl+C pour copier."); }
    } })));
}

/** Choix des articles visibles : tout ce qui est « à acheter » dans Ma liste, coché = sur la page. */
function giftItems() {
  const items = store.todos().filter((t) => t.status === "a_acheter");
  if (!items.length) return Notice({ text: "Rien à partager pour l'instant : ajoutez d'abord des tomes à votre liste d'achats." });
  const summary = h("summary", {});
  const count = () => { summary.textContent = `Articles visibles (${num(items.filter((t) => t.gift).length)} sur ${num(items.length)})`; };
  count();
  return h("details", { class: "disclosure" }, summary, h("div", { class: "stack-s share-gift-items" }, items.map((t) =>
    Check({ label: t.label, checked: Boolean(t.gift), onChange: async (gift, e) => {
      e.target.disabled = true;
      const saved = await guard(null, () => send(`/api/todos/${t.id}`, "PATCH", { gift }, { noQueue: true }));
      e.target.disabled = false;
      if (saved === undefined) { e.target.checked = !gift; return; }
      t.gift = gift;
      count();
      store.reloadTodos().catch(() => {});
    } }))));
}

/** Liste cadeaux : page publique en lecture seule des articles « à acheter » laissés visibles. */
export function GiftShare() {
  const host = h("div", { class: "stack-s share-gift" });
  // Gardé d'un dessin à l'autre (le volet reste ouvert) ; liste relue à l'ouverture : la page publique
  // montre aussi les articles ajoutés depuis un autre appareil.
  const items = h("div", {});
  store.reloadTodos().catch(() => {}).then(() => items.replaceChildren(giftItems()));
  const draw = (gift) => {
    const url = gift.token ? `${location.origin}/gift/${gift.token}` : null;
    const act = (action, extra = {}) => (e) => guard(e.currentTarget, async () => {
      const r = await send("/api/gift", "POST", { action, ...extra });
      draw({ ...gift, ...r, token: action === "disable" ? null : r.token ?? gift.token });
    });
    host.replaceChildren(...[
      h("p", { class: "muted small", text: "Une page à envoyer à vos proches : les tomes de votre liste d'achats, avec prix indicatif et liens boutiques. Lecture seule, sans compte. Une série en envie dont aucun tome n'est dans la liste n'y figure pas." }),
      items,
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

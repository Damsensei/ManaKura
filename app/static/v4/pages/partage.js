/* Partage : liste cadeaux (Achats › Envies › Partager) et abonnement agenda (Achats › Plan),
   chacun à un seul endroit, là où on s'en sert.
   Chaque composant lit son état (GET /api/gift, GET /api/calendar) et se redessine lui-même.
   Routes : POST /api/gift {action: create|title|disable}, GET /api/gift/export.{pdf|csv},
   POST /api/gift/mail {to, format, message}, POST /api/calendar {} | {action: "disable"}. */
import * as store from "../core/store.js";
import { download, get, send } from "../core/api.js";
import { Button, Check, Field, Notice, guard, h, input, select, textarea, toast } from "../core/ui.js";
import { isReadOnly } from "../core/collections.js";
import { num } from "../core/format.js";
import { isApp } from "../core/android.js";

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

/** Liste cadeaux : fichier PDF ou CSV (à télécharger ou envoyer par e-mail), et page web privée en option. */
export function GiftShare() {
  const host = h("div", { class: "stack share-gift" });
  // Liste relue à l'ouverture : elle contient aussi les articles ajoutés depuis un autre appareil.
  const items = h("div", { "data-write": true });
  store.reloadTodos().catch(() => {}).then(() => items.replaceChildren(giftItems()));
  const mail = h("div", { "data-write": true });
  const web = h("div", { class: "stack-s" });
  const file = (label, kind, variant) => Button({ label, icon: "download", variant, onClick: (e) => guard(e.currentTarget, () => download(`/api/gift/export.${kind}`, `idees-cadeaux.${kind}`)) });
  const draw = (gift) => {
    const title = input({ name: "title", maxlength: "120", value: gift.title || "", placeholder: "Idées cadeaux mangas" });
    title.addEventListener("change", () => guard(null, async () => { await send("/api/gift", "POST", { action: "title", title: title.value }); gift.title = title.value; }, { success: "Titre enregistré." }));
    host.replaceChildren(
      h("p", { class: "muted small", text: "Les tomes de votre liste d'achats, avec prix indicatif et liens boutiques. Une série en envie dont aucun tome n'est dans la liste n'y figure pas." }),
      items,
      h("div", { "data-write": true }, Field({ label: "Titre de la liste", control: title })),
      h("div", { class: "btn-row" }, file("Télécharger en PDF", "pdf", "primary"), file("Télécharger en CSV", "csv")),
      mail,
      // Une page web ou un agenda demandent un serveur joignable depuis l'extérieur.
      isApp ? "" : h("details", { class: "disclosure", open: Boolean(gift.token), "data-write": true }, h("summary", { text: "Page web privée" }), web));
    drawWeb(gift);
  };
  const drawWeb = (gift) => {
    const url = gift.token ? `${location.origin}/gift/${gift.token}` : null;
    const act = (action) => (e) => guard(e.currentTarget, async () => {
      const r = await send("/api/gift", "POST", { action });
      gift.token = action === "disable" ? null : r.token ?? gift.token;
      drawWeb(gift);
    });
    web.replaceChildren(...[
      h("p", { class: "muted small", text: "La même liste à une adresse secrète, toujours à jour, sans compte. Votre serveur doit être joignable par vos proches." }),
      url ? addressField(url, "Adresse de la liste cadeaux") : null,
      h("div", { class: "btn-row" },
        url && navigator.share ? Button({ label: "Partager", icon: "share", onClick: () => navigator.share({ title: gift.title || "Idées cadeaux mangas", url }).catch(() => {}) }) : null,
        url ? Button({ label: "Aperçu", icon: "external", href: url, attrs: { target: "_blank", rel: "noopener" } }) : null,
        Button({ label: url ? "Nouvelle adresse" : "Créer la page", icon: "share", variant: url ? "ghost" : "secondary", onClick: act("create") }),
        url ? Button({ label: "Désactiver", icon: "x", variant: "danger", onClick: act("disable") }) : null),
      url ? h("p", { class: "muted xs", text: "« Nouvelle adresse » invalide l'ancienne." }) : null,
    ].filter(Boolean));
  };
  store.loadStatus({ force: true }).catch(() => ({})).then((status) => mail.replaceChildren(giftMail(status || {})));
  if (isReadOnly()) draw({ token: null }); // reste l'export en fichier
  else get("/api/gift").then(draw, () => draw({ token: null }));
  return host;
}

/** Envoi du fichier par e-mail ; sans serveur d'envoi, lien vers son réglage. */
function giftMail(status) {
  if (!status.mail) {
    return h("p", { class: "muted small" }, "Pour l'envoyer d'ici par e-mail, réglez d'abord le ",
      h("a", { href: "#/parametres/connecteurs", text: "serveur d'envoi (Services connectés › E-mail)" }), ".");
  }
  const form = h("form", { class: "stack-s" },
    Field({ label: "Destinataire(s)", help: "Séparez plusieurs adresses par une virgule.", control: input({ name: "to", type: "email", multiple: true, required: true, autocomplete: "email", value: status.mail_default_to || "" }) }),
    Field({ label: "Format", control: select({ name: "format", value: "pdf" }, [["pdf", "PDF"], ["csv", "CSV (tableur)"]]) }),
    Field({ label: "Message", control: textarea({ name: "message", rows: "3", maxlength: "5000", placeholder: "Bonjour, voici ma liste d'idées cadeaux, en pièce jointe." }) }),
    h("div", {}, Button({ label: "Envoyer", icon: "mail", type: "submit" })));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const data = new FormData(form);
    const to = String(data.get("to") || "").split(/[,;\s]+/).filter(Boolean);
    guard(e.submitter, () => send("/api/gift/mail", "POST", { to, format: data.get("format"), message: String(data.get("message") || "") }, { noQueue: true }), { success: "Liste envoyée." });
  });
  return h("details", { class: "disclosure" }, h("summary", { text: "Envoyer par e-mail" }), form);
}

/** Abonnement agenda (.ics) aux sorties des séries suivies. */
export function CalendarShare() {
  if (isApp) return h("p", { class: "muted small", text: "L'abonnement agenda se crée depuis votre serveur MangaTrack : un téléphone ne peut pas publier d'adresse." });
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

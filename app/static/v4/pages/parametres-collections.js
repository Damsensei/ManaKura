/* Profil › Collections : créer, renommer, ouvrir, archiver, restaurer, supprimer ; lien public par collection sur un serveur.
   Comptes et profils, avec leurs collections : parametres-profils.js.
   Contrats : /api/collections…, GET /api/collections/{id}/suppression, DELETE /api/collections/{id}, /api/collections/{id}/membres…, /api/vitrine/lien. */
import { isApp, vault } from "../core/android.js";
import { COLLECTION_HEADER, download, get, send } from "../core/api.js";
import { currentCollection, isTogether } from "../core/collections.js";
import { forgetSnapshot } from "../core/offline.js";
import { Button, Field, Modal, Notice, Tag, confirmDialog, guard, h, input, switchCollection, toast } from "../core/ui.js";
import { plural } from "../core/format.js";
import { card, copyField, form, submit } from "./parametres-common.js";

export const enc = encodeURIComponent;
const ROLE = { proprietaire: "Admin", contributeur: "Utilisateur", lecteur: "Viewer" };
const FIRST = "principale"; // porte aussi le compte et les réglages du serveur : jamais supprimable
export const call = (path, method = "POST", body = {}) => send(path, method, body, { noQueue: true });

/** Petit formulaire dans une fenêtre ; `run(FormData)` lève en cas de refus, la fenêtre reste alors ouverte. */
export function ask({ title, fields, confirm, run }) {
  const save = () => guard(modal.foot.querySelector(".btn--primary"), async () => { await run(new FormData(el)); modal.close(true); });
  const el = form(save, ...fields);
  const modal = Modal({ title, content: el, actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: confirm, variant: "primary", onClick: save }] });
  el.querySelector("input")?.focus();
}
export const nameField = (label, name, value = "", attrs = {}) => Field({ label, control: input({ name, value, maxlength: "60", required: true, autocomplete: "off", ...attrs }) });
export const text = (data, name) => String(data.get(name) || "").trim();

/** Ce qu'une suppression effacerait, en clair (GET …/suppression). */
export const lossLines = (n) => [[n.volumes, "tome possédé", "tomes possédés"], [n.copies, "double", "doubles"], [n.read, "tome lu", "tomes lus"], [n.purchases, "achat", "achats"],
  [n.sales, "vente", "ventes"], [n.loans, "prêt en cours", "prêts en cours"]].filter(([count]) => count).map(([count, one, many]) => plural(count, one, many));

/** La coquille suit (rangée des collections), puis la page se redessine. */
const follow = async (redraw, message) => { window.dispatchEvent(new Event("mt4:collections")); toast(message, { tone: "success" }); await redraw(); };

/** Nouvelle collection : un nom suffit. */
export function createForm(redraw) {
  return form((data, button, el) => guard(button, async () => {
    const made = await call("/api/collections", "POST", { name: text(data, "name") });
    el.reset();
    await follow(redraw, `« ${made.name} » créée : un nouveau personnage vous attend.`);
    if (!isTogether()) await switchCollection(made.id);
  }), nameField("Nouvelle collection", "name", "", { placeholder: "Collectors, Maison, Prêt familial…" }), h("div", { class: "form-actions" }, submit("Créer la collection")));
}

/** Liste des collections et ce qu'on peut en faire ; `list` : GET /api/collections, `me` : compte connecté. */
export function renderCollections({ list, me, redraw }) {
  const here = isTogether() ? null : currentCollection();
  const changed = (message) => follow(redraw, message);

  // ------------------------------------------------------------------ collections
  function collectionRow(c) {
    const mine = c.role === "proprietaire";
    const shown = c.id === here?.id;
    const others = mine || isApp ? null : `de ${c.owner}`;
    return h("li", { class: "list-row settings-people", dataset: { collection: c.id } },
      h("div", { class: "list-row-main" }, h("strong", { text: c.name }), h("small", { text: [c.unavailable ? "Fichier illisible, laissé tel quel. À restaurer depuis une sauvegarde." : plural(c.volumes, "tome"), others].filter(Boolean).join(" · ") })),
      shown ? Tag("Affichée", { tone: "owned", icon: "check" }) : null,
      mine ? null : Tag(ROLE[c.role], { icon: "user" }),
      c.unavailable ? Tag("Indisponible", { tone: "missing", icon: "alert" }) : null,
      c.archived_at ? Tag("Archivée", { tone: "unreleased", icon: "package" }) : null,
      h("div", { class: "btn-row" },
        shown || c.unavailable ? null : Button({ label: c.archived_at ? "Consulter" : "Ouvrir", size: "small", attrs: { "aria-label": `Ouvrir ${c.name}` }, onClick: () => switchCollection(c.id) }),
        mine ? Button({ label: "Renommer", size: "small", variant: "ghost", attrs: { "aria-label": `Renommer ${c.name}` }, onClick: () => ask({
          title: "Renommer la collection", confirm: "Renommer", fields: [nameField("Nom", "name", c.name)],
          run: async (data) => { await call(`/api/collections/${enc(c.id)}`, "PATCH", { name: text(data, "name") }); await changed("Collection renommée."); } }) }) : null,
        mine && !isApp && !c.archived_at ? Button({ label: "Lien public", icon: "share", size: "small", variant: "ghost", attrs: { "aria-label": `Lien public de ${c.name}` }, onClick: (e) => guard(e.currentTarget, () => publicDialog(c)) }) : null,
        !mine && (isApp || me.role === "admin") ? Button({ label: isApp ? "Retirer de ce téléphone" : "Quitter", size: "small", variant: "ghost", attrs: { "aria-label": `${isApp ? "Retirer" : "Quitter"} ${c.name}` }, onClick: (e) => leave(c, shown, e.currentTarget) }) : null,
        mine && !c.archived_at ? Button({ label: "Archiver", size: "small", variant: "ghost", attrs: { "aria-label": `Archiver ${c.name}` }, onClick: (e) => archive(c, shown, e.currentTarget) }) : null,
        mine && c.archived_at ? Button({ label: "Restaurer", size: "small", attrs: { "aria-label": `Restaurer ${c.name}` }, onClick: (e) => guard(e.currentTarget, async () => {
          await call(`/api/collections/${enc(c.id)}/restaurer`);
          if (shown) location.reload(); else await changed("Collection restaurée.");
        }) }) : null,
        mine && c.archived_at && c.id !== FIRST ? Button({ label: "Supprimer…", size: "small", variant: "danger", attrs: { "aria-label": `Supprimer ${c.name}` }, onClick: (e) => guard(e.currentTarget, () => eraseDialog(c, shown)) }) : null));
  }

  async function archive(c, shown, button) {
    if (!await confirmDialog({ title: `Archiver « ${c.name} » ?`, confirmLabel: "Archiver",
      text: "Elle reste consultable mais plus modifiable ; ses liens publics, alertes et relevés s'arrêtent. Rien n'est supprimé, et elle se restaure à tout moment." })) return;
    await guard(button, async () => {
      await call(`/api/collections/${enc(c.id)}/archiver`);
      if (shown) location.reload(); else await changed("Collection archivée.");
    });
  }

  async function eraseDialog(c, shown) {
    const path = `/api/collections/${enc(c.id)}`;
    const loss = await get(`${path}/suppression`, { noQueue: true });
    const n = loss.counts;
    const lines = n ? lossLines(n) : ["Contenu illisible : quantités inconnues"];
    const typed = input({ name: "name", required: true, maxlength: "80", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
    const saveCopy = (e) => guard(e.currentTarget, async () => {
      if (isApp) {
        const made = await vault.copy();
        if (made) toast(made.missing?.includes(c.name) ? "Copie partielle : cette collection n'y figure pas." : `« ${made.name} » enregistrée et vérifiée.`, { tone: made.missing?.includes(c.name) ? "error" : "success" });
      } else {
        await download("/api/coffre/archive", "manakura.zip", { method: "POST", body: { whole: false }, noQueue: true, headers: { [COLLECTION_HEADER]: c.id } });
        toast("Sauvegarde vérifiée et téléchargée.", { tone: "success" });
      }
    });
    const erase = () => guard(modal.foot.querySelector(".btn--danger"), async () => {
      if (!typed.reportValidity()) return;
      await call(path, "DELETE", { name: typed.value });
      await forgetSnapshot(c.id);
      modal.close(true);
      if (shown) { history.replaceState(null, "", "#/profil"); location.reload(); } else await changed(`« ${c.name} » supprimée.`);
    });
    const row = (label, items) => (items.length ? [h("dt", { text: label }), h("dd", { text: items.join(", ") })] : null);
    const modal = Modal({ title: `Supprimer « ${c.name} » ?`, content: form(erase,
      Notice({ tone: "warn", text: "Suppression définitive : ni corbeille, ni annulation. Les sauvegardes déjà faites gardent cette collection." }),
      h("dl", { class: "kv" }, row("Effacés", [...(lines.length ? lines : ["aucun tome"]), "réglages, listes et couvertures"]),
        row("Perdent l'accès", loss.members.map((m) => `${m.username} (${ROLE[m.role].toLowerCase()})`)), row("Téléphones associés", loss.devices)),
      loss.devices.length ? h("p", { class: "small", text: "Un téléphone associé garde sa propre copie, mais ne synchronise plus." }) : null,
      loss.server ? h("p", { class: "small", text: `Ce téléphone ne synchronisera plus avec ${loss.server}. La collection de ce serveur n'est pas supprimée.` }) : null,
      n ? h("div", { class: "btn-row" }, Button({ label: isApp ? "Enregistrer d'abord une copie…" : "Télécharger d'abord une sauvegarde", icon: "download", onClick: saveCopy })) : null,
      Field({ label: "Nom de la collection, pour confirmer", control: typed, help: `Saisissez : ${c.name}` })),
    actions: [{ label: "Garder la collection", variant: "ghost", value: false }, { label: "Supprimer définitivement", variant: "danger", attrs: { class: "btn btn--danger btn--solid" }, onClick: erase }] });
  }

  async function leave(c, shown, button) {
    if (!await confirmDialog(isApp
      ? { title: `Retirer « ${c.name} » de ce téléphone ?`, confirmLabel: "Retirer", text: "La collection du serveur n'est pas modifiée. Il faudra une nouvelle invitation pour la rouvrir ici." }
      : { title: `Quitter « ${c.name} » ?`, confirmLabel: "Quitter", text: `${c.owner} devra vous l'associer de nouveau pour vous la rouvrir. La collection n'est pas modifiée.` })) return;
    await guard(button, async () => {
      await call(`/api/collections/${enc(c.id)}/membres/${enc(me.id)}`, "DELETE");
      if (shown) location.reload(); else await changed("Collection quittée.");
    });
  }

  /** Page publique, sans compte : créée, remplacée ou coupée ici. Ce qu'elle montre : app/vitrine.py. */
  async function publicDialog(c) {
    const options = { noQueue: true, headers: { [COLLECTION_HEADER]: c.id } };
    const body = h("div", { class: "stack" });
    const act = (action, done) => async (e) => {
      const button = e.currentTarget;
      if (action === "create" && body.querySelector("input") && !await confirmDialog({ title: "Remplacer le lien ?", confirmLabel: "Remplacer", text: "L'adresse actuelle cessera aussitôt de fonctionner pour tout le monde." })) return;
      await guard(button, async () => draw(await send("/api/vitrine/lien", "POST", { action }, options)), { success: done });
    };
    const draw = ({ token }) => body.replaceChildren(
      h("p", { class: "small", text: "Toute personne qui a ce lien voit les séries, les éditeurs, les descriptifs, et les tomes possédés ou manquants. Jamais vos prix, vos dépenses, vos prêts, vos notes ni vos lectures." }),
      token ? copyField(`${location.origin}/vitrine/${token}`, "Lien public") : h("p", { class: "muted small", text: "Aucun lien : cette collection n'est pas visible sans compte." }),
      token ? h("div", { class: "btn-row" }, Button({ label: "Voir la page", icon: "external", href: `/vitrine/${token}`, attrs: { target: "_blank", rel: "noopener noreferrer" } }),
        Button({ label: "Remplacer le lien", icon: "refresh", variant: "ghost", onClick: act("create", "Nouveau lien créé.") }),
        Button({ label: "Couper le lien", icon: "x", variant: "danger", onClick: act("disable", "Lien coupé.") }))
        : h("div", {}, Button({ label: "Créer le lien public", icon: "share", variant: "primary", onClick: act("create", "Lien créé.") })),
      h("p", { class: "muted small", text: "Le lien s'ouvre partout où l'adresse de ce serveur est joignable." }));
    draw(await get("/api/vitrine/lien", options));
    Modal({ title: `Lien public de « ${c.name} »`, content: body });
  }

  return card("Collections", "Chaque collection a ses tomes, achats, budget, prêts, ventes et réglages.",
    h("ul", { class: "list" }, list.map(collectionRow)),
    list.some((c) => c.role !== "lecteur") ? h("p", { class: "muted small" }, "Ses étapes, ses compétences et son mana : ", h("a", { href: "#/lecture/parcours", text: here?.shared ? "parcours de la collection affichée" : "Mon parcours" }), ".") : null);
}

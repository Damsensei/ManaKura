/* Profil › Mes collections : une ligne par collection, un clic pour l'ouvrir ; la ligne mène à ses réglages (personnage, renommer,
   lien public, archiver, restaurer, supprimer, quitter). Comptes et profils, avec leurs collections : parametres-profils.js.
   Contrats : /api/collections…, GET /api/collections/{id}/suppression, DELETE /api/collections/{id}, /api/collections/{id}/membres…, /api/vitrine/lien. */
import { isApp, vault } from "../core/android.js";
import { COLLECTION_HEADER, download, get, send } from "../core/api.js";
import { collectionLabel, currentCollection, isTogether } from "../core/collections.js";
import { forgetSnapshot } from "../core/offline.js";
import { Button, Field, Modal, Notice, Tag, confirmDialog, guard, h, input, switchCollection, toast } from "../core/ui.js";
import { plural } from "../core/format.js";
import { actionSheet, copyField, form, settingsGroup, settingsRow } from "./parametres-common.js";

export const enc = encodeURIComponent;
const ROLE = { proprietaire: "Admin", contributeur: "Utilisateur", lecteur: "Viewer" };
const FIRST = "principale"; // porte aussi le compte et les réglages du serveur : jamais supprimable
export const call = (path, method = "POST", body = {}) => send(path, method, body, { noQueue: true });

/** Petit formulaire dans une fenêtre ; `run(FormData)` lève en cas de refus, la fenêtre reste alors ouverte. Ce que `run`
    renvoie s'exécute une fois la fenêtre fermée : redessiner la page, changer de collection. */
export function ask({ title, fields, confirm, run }) {
  const save = () => (el.reportValidity() ? guard(modal.foot.querySelector(".btn--primary"), async () => { const after = await run(new FormData(el)); modal.close(true); await after?.(); }) : null);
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

/** Nouvelle collection : un nom suffit. Elle s'ouvre aussitôt, sauf `open` faux. */
export const createDialog = (redraw, { open = true } = {}) => ask({ title: "Nouvelle collection", confirm: "Créer la collection",
  fields: [h("p", { class: "small", text: "Chaque collection a ses tomes, achats, budget, prêts, ventes et réglages." }),
    nameField("Nom de la collection", "name", "", { placeholder: "Collectors, Maison, Prêt familial…" })],
  run: async (data) => {
    const made = await call("/api/collections", "POST", { name: text(data, "name") });
    return async () => {
      await follow(redraw, `« ${made.name} » créée : un nouveau personnage vous attend.`);
      if (open && !isTogether()) await switchCollection(made.id);
    };
  } });

/** Collections qu'on peut montrer sans compte : les siennes, sur un serveur, ni archivées ni illisibles. */
const publishable = (c) => !isApp && c.role === "proprietaire" && !c.archived_at && !c.unavailable;

/** Ligne « Lien public » d'Accès et partage : droit à la fenêtre, ou d'abord laquelle montrer. Nulle sans collection à montrer. */
export function publicLinkRow(list) {
  const found = list.filter(publishable);
  if (!found.length) return null;
  const open = (e) => (found.length === 1 ? guard(e.currentTarget, () => publicDialog(found[0])) : actionSheet({ title: "Lien public", intro: h("p", { class: "small", text: "Quelle collection montrer ?" }),
    actions: found.map((c) => ({ icon: "books", label: collectionLabel(c), wait: true, run: (close) => publicDialog(c, close) })) }));
  return settingsRow({ icon: "share", label: "Lien public", hint: "Montrer une collection à quelqu'un, sans compte", onClick: open });
}

/** Groupe « Mes collections » ; `list` : GET /api/collections, `me` : compte connecté, `names` : nom du personnage par collection. */
export function renderCollections({ list, me, names, redraw }) {
  const here = isTogether() ? null : currentCollection();
  const changed = (message) => follow(redraw, message);
  return settingsGroup({ id: "collections", label: "Mes collections", rows: [...list.map(collectionRow),
    me.role === "admin" ? settingsRow({ icon: "plus", label: "Nouvelle collection", hint: "Un nom suffit", onClick: () => createDialog(redraw), data: { key: "nouvelle-collection" } }) : null,
    isApp ? settingsRow({ icon: "sync", label: "Récupérer celles de mon serveur", hint: "Avec votre compte : chacune arrive à part sur ce téléphone", href: "#/parametres/synchro", data: { key: "collections-serveur" } }) : null] });

  function collectionRow(c) {
    const shown = c.id === here?.id;
    const readOnly = c.role === "lecteur";
    const facts = c.unavailable ? ["Indisponible : fichier illisible, laissé tel quel. À restaurer depuis une sauvegarde."]
      : [names.get(c.id), plural(c.volumes, "tome"), c.archived_at ? "Archivée" : null, readOnly ? "Lecture seule" : null];
    return settingsRow({ icon: c.unavailable ? "alert" : c.archived_at ? "package" : readOnly ? "shield" : "books", label: collectionLabel(c), hint: facts.filter(Boolean).join(" · "),
      onClick: () => collectionSheet(c, shown), data: { collection: c.id, key: `collection-${c.id}` },
      extra: shown ? Tag("Affichée", { tone: "owned", icon: "check" }) : null,
      quick: shown || c.unavailable ? null : Button({ label: "Ouvrir", size: "small", attrs: { "aria-label": `Ouvrir ${c.name}` }, onClick: () => switchCollection(c.id) }) });
  }

  /** Tout ce qu'on peut faire de cette collection, selon son rôle et son état. */
  function collectionSheet(c, shown) {
    const mine = c.role === "proprietaire";
    const who = names.get(c.id);
    const what = c.role === "lecteur" ? "sa fiche" : "sa fiche et son parcours"; // un Viewer n'a pas de parcours
    const hero = { icon: "character", label: "Personnage", hint: who ? `${who} : ${what}` : `Voir ${what}` };
    actionSheet({ title: c.name, intro: mine ? null : h("p", { class: "small muted", text: `${isApp ? "Collection d'un serveur" : `Collection de ${c.owner}`} · votre rôle : ${ROLE[c.role]}` }), actions: [
      shown || c.unavailable ? null : { icon: "books", label: "Ouvrir", hint: c.archived_at ? "La consulter : archivée, elle ne se modifie plus" : "Afficher cette collection", run: () => switchCollection(c.id) },
      c.unavailable ? null : shown ? { ...hero, href: "#/personnage" } : { ...hero, run: () => switchCollection(c.id, { target: "/personnage" }) },
      mine ? { icon: "edit", label: "Renommer", hint: "Changer le nom de la collection", run: () => renameDialog(c) } : null,
      publishable(c) ? { icon: "share", label: "Lien public", hint: "La montrer à quelqu'un, sans compte", wait: true, run: (close) => publicDialog(c, close) } : null,
      mine && !c.archived_at ? { icon: "package", label: "Archiver", hint: "La garder en lecture seule. Rien n'est supprimé", run: () => archive(c, shown) } : null,
      mine && c.archived_at ? { icon: "refresh", label: "Restaurer", hint: "La rendre de nouveau modifiable", opens: false, wait: true, run: (close) => restore(c, shown, close) } : null,
      mine && c.archived_at && c.id !== FIRST ? { icon: "trash", label: "Supprimer…", hint: "Définitif. Son nom vous sera demandé", danger: true, wait: true, run: (close) => eraseDialog(c, shown, close) } : null,
      !mine && (isApp || me.role === "admin") ? { icon: "logout", label: isApp ? "Retirer de ce téléphone" : "Quitter", hint: "La collection n'est pas modifiée", danger: true, run: () => leave(c, shown) } : null] });
  }

  function renameDialog(c) {
    ask({ title: "Renommer la collection", confirm: "Renommer", fields: [nameField("Nom", "name", c.name)],
      run: async (data) => { await call(`/api/collections/${enc(c.id)}`, "PATCH", { name: text(data, "name") }); return () => changed("Collection renommée."); } });
  }

  async function restore(c, shown, close) {
    await call(`/api/collections/${enc(c.id)}/restaurer`);
    close();
    if (shown) location.reload(); else await changed("Collection restaurée.");
  }

  async function archive(c, shown) {
    if (!await confirmDialog({ title: `Archiver « ${c.name} » ?`, confirmLabel: "Archiver",
      text: "Elle reste consultable mais plus modifiable ; ses liens publics, alertes et relevés s'arrêtent. Rien n'est supprimé, et elle se restaure à tout moment." })) return;
    await guard(null, async () => {
      await call(`/api/collections/${enc(c.id)}/archiver`);
      if (shown) location.reload(); else await changed("Collection archivée.");
    });
  }

  async function eraseDialog(c, shown, close) {
    const path = `/api/collections/${enc(c.id)}`;
    const loss = await get(`${path}/suppression`, { noQueue: true });
    close();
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
      if (shown) { history.replaceState(null, "", "#/parametres/profil"); location.reload(); } else await changed(`« ${c.name} » supprimée.`);
    });
    const row = (label, items) => (items.length ? [h("dt", { text: label }), h("dd", { text: items.join(", ") })] : null);
    const modal = Modal({ title: `Supprimer « ${c.name} » ?`, content: form(erase,
      Notice({ tone: "warn", text: "Suppression définitive : ni corbeille, ni annulation. Les sauvegardes déjà faites gardent cette collection." }),
      h("dl", { class: "kv" }, row("Effacés", [...(lines.length ? lines : ["aucun tome"]), "réglages, listes et couvertures"]),
        row("Perdent l'accès", loss.members.map((m) => `${m.username} (${ROLE[m.role].toLowerCase()})`)), row("Téléphones associés", loss.devices)),
      loss.devices.length ? h("p", { class: "small", text: "Un appareil associé garde sa propre copie, mais ne synchronise plus." }) : null,
      loss.server ? h("p", { class: "small", text: `Elle ne sera plus synchronisée avec ${loss.server}. La collection de ce serveur n'est pas supprimée.` }) : null,
      n ? h("div", { class: "btn-row" }, Button({ label: isApp ? "Enregistrer d'abord une copie…" : "Télécharger d'abord une sauvegarde", icon: "download", onClick: saveCopy })) : null,
      Field({ label: "Nom de la collection, pour confirmer", control: typed, help: `Saisissez : ${c.name}` })),
    actions: [{ label: "Garder la collection", variant: "ghost", value: false }, { label: "Supprimer définitivement", variant: "danger", attrs: { class: "btn btn--danger btn--solid" }, onClick: erase }] });
  }

  async function leave(c, shown) {
    if (!await confirmDialog(isApp
      ? { title: `Retirer « ${c.name} » de ce téléphone ?`, confirmLabel: "Retirer", text: "La collection du serveur n'est pas modifiée. Il faudra une nouvelle invitation pour la rouvrir ici." }
      : { title: `Quitter « ${c.name} » ?`, confirmLabel: "Quitter", text: `${c.owner} devra vous l'associer de nouveau pour vous la rouvrir. La collection n'est pas modifiée.` })) return;
    await guard(null, async () => {
      await call(`/api/collections/${enc(c.id)}/membres/${enc(me.id)}`, "DELETE");
      if (shown) location.reload(); else await changed("Collection quittée.");
    });
  }
}

/** Page publique, sans compte : créée, remplacée ou coupée ici. Ce qu'elle montre : app/vitrine.py. */
async function publicDialog(c, close) {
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
  close?.();
  Modal({ title: `Lien public de « ${c.name} »`, content: body });
}

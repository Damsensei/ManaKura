/* Paramètres › Collections : créer, renommer, ouvrir, archiver, restaurer, supprimer ; partage par collection sur un serveur.
   Comptes et profils : parametres-profils.js.
   Contrats : /api/collections…, GET /api/collections/{id}/suppression, DELETE /api/collections/{id}, /api/collections/{id}/membres…. */
import { isApp, vault } from "../core/android.js";
import { COLLECTION_HEADER, download, get, send } from "../core/api.js";
import { currentCollection, isTogether, loadCollections } from "../core/collections.js";
import { forgetSnapshot } from "../core/offline.js";
import * as store from "../core/store.js";
import { Button, Field, Modal, Notice, Tag, confirmDialog, guard, h, input, select, switchCollection, toast } from "../core/ui.js";
import { plural } from "../core/format.js";
import { card, form, submit } from "./parametres-common.js";

export const enc = encodeURIComponent;
const ROLE = { proprietaire: "Propriétaire", contributeur: "Contributeur", lecteur: "Lecteur" };
const FIRST = "principale"; // porte aussi le compte et les réglages du serveur : jamais supprimable
const SHARE = [["lecteur", "Lecteur : voir seulement"], ["contributeur", "Contributeur : voir et modifier"]];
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

export async function renderCollections(redraw) {
  // Collection affichée illisible : l'état ne répond pas, la liste doit rester ouverte pour en choisir une autre.
  const [list, status] = await Promise.all([loadCollections(), store.loadStatus().catch(() => ({}))]);
  const me = status.me || {};
  const here = isTogether() ? null : currentCollection();
  /** Le sélecteur de la coquille suit (core/collections.js). */
  const changed = async (message) => { window.dispatchEvent(new Event("mt4:collections")); toast(message, { tone: "success" }); await redraw(); };

  // ------------------------------------------------------------------ collections
  function collectionRow(c) {
    const mine = c.role === "proprietaire";
    const shown = c.id === here?.id;
    const others = mine ? null : `partagée par ${c.owner}`;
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
        mine && !isApp ? Button({ label: "Partager", icon: "share", size: "small", variant: "ghost", attrs: { "aria-label": `Partager ${c.name}` }, onClick: () => shareDialog(c) }) : null,
        !mine ? Button({ label: "Quitter", size: "small", variant: "ghost", attrs: { "aria-label": `Quitter ${c.name}` }, onClick: (e) => leave(c, shown, e.currentTarget) }) : null,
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
      if (shown) { history.replaceState(null, "", "#/parametres/collections"); location.reload(); } else await changed(`« ${c.name} » supprimée.`);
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
    if (!await confirmDialog({ title: `Quitter « ${c.name} » ?`, confirmLabel: "Quitter", text: `${c.owner} devra la partager de nouveau pour vous la rouvrir. La collection n'est pas modifiée.` })) return;
    await guard(button, async () => {
      await call(`/api/collections/${enc(c.id)}/membres/${enc(me.id)}`, "DELETE");
      if (shown) location.reload(); else await changed("Collection quittée.");
    });
  }

  async function shareDialog(c) {
    const body = h("div", { class: "stack" });
    const path = `/api/collections/${enc(c.id)}/membres`;
    const draw = (members) => {
      body.replaceChildren(
        h("p", { class: "small", text: "Privée par défaut : seules les personnes ajoutées ici la voient. Les réglages, clés et sauvegardes restent au propriétaire." }),
        members.length ? h("ul", { class: "list" }, members.map((m) => h("li", { class: "list-row settings-people", dataset: { member: m.username } },
          h("div", { class: "list-row-main" }, h("strong", { text: m.username })),
          select({ value: m.role, "aria-label": `Droit de ${m.username}`, on: { change: (e) => guard(e.target, async () => draw(await call(`${path}/${enc(m.id)}`, "PUT", { role: e.target.value })), { success: "Droit modifié." }) } }, SHARE.map(([id]) => [id, ROLE[id]])),
          Button({ label: `Retirer ${m.username}`, icon: "x", iconOnly: true, variant: "ghost", onClick: (e) => guard(e.currentTarget, async () => {
            await call(`${path}/${enc(m.id)}`, "DELETE");
            draw(await get(path, { noQueue: true }));
          }, { success: "Accès retiré." }) })))) : h("p", { class: "muted small", text: "Partagée avec personne." }),
        form(async (data, button) => guard(button, async () => draw(await call(`${path}/${enc(text(data, "username"))}`, "PUT", { role: data.get("role") })), { success: "Collection partagée." }),
          h("div", { class: "form-grid" },
            Field({ label: "Nom du compte", control: input({ name: "username", required: true, maxlength: "60", autocomplete: "off" }), help: "Nom exact d'un compte de ce serveur." }),
            Field({ label: "Droit", control: select({ name: "role", value: "lecteur" }, SHARE) })),
          Notice({ tone: "warn", text: "Même un simple lecteur voit aussi vos dépenses, vos prix payés, votre budget, vos prêts et vos notes, et peut exporter la liste des tomes." }),
          h("div", { class: "form-actions" }, submit("Partager"))));
    };
    draw(await get(path, { noQueue: true }));
    Modal({ title: `Partager « ${c.name} »`, content: body, onClose: () => window.dispatchEvent(new Event("mt4:collections")) });
  }

  const collectionsCard = card("Collections", "Chaque collection a ses tomes, achats, budget, prêts, ventes et réglages. Une collection neuve est vide et privée ; aucun service extérieur n'est nécessaire.",
    h("ul", { class: "list" }, list.map(collectionRow)),
    h("p", { class: "muted small" }, "Ses étapes, ses compétences et son mana : ", h("a", { href: "#/lecture/parcours", text: here?.shared ? "parcours de la collection affichée" : "Mon parcours" }), "."),
    form((data, button, el) => guard(button, async () => {
      const made = await call("/api/collections", "POST", { name: text(data, "name") });
      el.reset();
      await changed(`« ${made.name} » créée. Ouvrez-la pour la remplir.`);
    }), nameField("Nouvelle collection", "name", "", { placeholder: "Collectors, Maison, Prêt familial…" }), h("div", { class: "form-actions" }, submit("Créer la collection"))));

  return [collectionsCard];
}

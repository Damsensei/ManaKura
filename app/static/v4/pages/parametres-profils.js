/* Profil › Accès et partage, Mon compte (serveur) ou Profils (téléphone) : une ligne par personne, qui mène à ce qu'on peut en faire.
   Trois rôles : Admin (tout), Utilisateur (gère les collections associées), Viewer (les consulte). Un compte se crée avec ses
   collections ; « Inviter » donne un lien qui rattache l'application Android à ce compte.
   Application Android : profils locaux, sans compte ni serveur. Un profil n'est pas une protection.
   Contrats : /api/comptes…, POST /api/comptes/{id}/invitation, GET /api/comptes/{id}/suppression, DELETE /api/comptes/{id},
   POST /api/profils/{id}/ouvrir, POST /api/account/password. */
import { isApp, vault } from "../core/android.js";
import { get, send } from "../core/api.js";
import { currentCollection } from "../core/collections.js";
import { plural } from "../core/format.js";
import { forgetSnapshot } from "../core/offline.js";
import { logOut } from "../core/session.js";
import { Button, Check, Field, Modal, Notice, Tag, confirmDialog, guard, h, input, select, toast } from "../core/ui.js";
import { ask, call, enc, lossLines, nameField, publicLinkRow, text } from "./parametres-collections.js";
import { REVOKED_ACCESSES, actionSheet, copyField, form, revokedText, settingsGroup, settingsRow } from "./parametres-common.js";

const FIRST = "proprietaire"; // compte ou profil d'origine : jamais supprimable
export const ROLES = { admin: "Admin", membre: "Utilisateur", viewer: "Viewer" };
const ROLE_CHOICES = [["membre", "Utilisateur : gère les collections choisies"], ["viewer", "Viewer : les consulte, sans les prix"], ["admin", "Admin : tout, comme vous"]];
const names = (list) => list.map((c) => c.name).join(", ");

/** Groupes de la page Profil : { groups, name }, `name` : le profil ouvert sur ce téléphone. `list` : GET /api/collections, `status` : GET /api/status. */
export async function renderAccounts({ list, status, redraw }) {
  const admin = status.me?.role === "admin";
  const accounts = admin || isApp ? await get("/api/comptes", { noQueue: true }) : [];
  const options = admin && !isApp ? await get("/api/serveur/options", { noQueue: true }) : null;
  const mine = list.filter((c) => c.role === "proprietaire");
  const changed = async (message) => { window.dispatchEvent(new Event("mt4:collections")); toast(message, { tone: "success" }); await redraw(); };
  const link = isApp ? await get("/api/liaison").catch(() => null) : null; // refusée à qui consulte seulement
  if (isApp) return { groups: [link ? shareGroup() : null, profilesGroup()], name: accounts.find((a) => a.me)?.username };
  return { groups: [admin ? accessGroup() : null, myAccount(status)], name: status.me?.username };

  // ------------------------------------------------------------------ suppression
  function erasing(a) {
    return { icon: "trash", label: "Supprimer…", hint: "Définitif. Son nom vous sera demandé", danger: true, wait: true, run: (close) => eraseDialog(a, close) };
  }

  /** Quantités seulement : l'administrateur ne voit ni le nom ni le contenu des collections des autres. */
  async function eraseDialog(a, close) {
    const path = `/api/comptes/${enc(a.id)}`;
    const loss = await get(`${path}/suppression`, { noQueue: true });
    close();
    const what = isApp ? "profil" : "compte";
    const typed = input({ name: "name", required: true, maxlength: "80", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
    const shared = list.filter((c) => c.role !== "proprietaire" && c.owner === a.username);
    const erase = () => guard(modal.foot.querySelector(".btn--danger"), async () => {
      if (!typed.reportValidity()) return;
      await call(path, "DELETE", { name: typed.value });
      for (const c of shared) await forgetSnapshot(c.id);
      modal.close(true);
      // Collection affichée emportée avec le compte : la page repart sur une des miennes.
      if (shared.some((c) => c.id === currentCollection()?.id)) location.reload(); else await changed(`${isApp ? "Profil" : "Compte"} « ${a.username} » supprimé.`);
    });
    const row = (label, value) => (value ? [h("dt", { text: label }), h("dd", { text: value })] : null);
    const lines = lossLines(loss.counts);
    const modal = Modal({ title: `Supprimer le ${what} « ${a.username} » ?`, content: form(erase,
      Notice({ tone: "warn", text: `Suppression définitive du ${what} et de toutes ses collections : ni corbeille, ni annulation.` }),
      h("dl", { class: "kv" }, row("Collections", plural(loss.collections, "collection")), row("Effacés", [...(lines.length ? lines : ["aucun tome"]), "réglages, listes et couvertures"].join(", ")),
        row("Illisibles", loss.unreadable ? `${plural(loss.unreadable, "collection")}, au contenu inconnu` : null),
        row("Perdent l'accès", loss.members ? plural(loss.members, "personne") : null), row("Téléphones associés", loss.devices ? plural(loss.devices, "téléphone") : null)),
      loss.devices ? h("p", { class: "small", text: "Un téléphone associé garde sa propre copie, mais ne synchronise plus." }) : null,
      isApp ? h("div", { class: "btn-row" }, Button({ label: "Enregistrer d'abord une copie…", icon: "download", onClick: (e) => guard(e.currentTarget, async () => {
        const made = await vault.copy();
        if (made) toast(made.missing?.length ? `Copie partielle, il y manque : ${made.missing.join(", ")}.` : `« ${made.name} » enregistrée et vérifiée.`, { tone: made.missing?.length ? "error" : "success" });
      }) })) : h("p", { class: "small" }, "Pour en garder une trace, faites d'abord une sauvegarde complète du serveur dans ", h("a", { href: "#/parametres/sauvegardes", text: "Sauvegardes" }), "."),
      Field({ label: `Nom du ${what}, pour confirmer`, control: typed, help: `Saisissez : ${a.username}` })),
    actions: [{ label: `Garder le ${what}`, variant: "ghost", value: false }, { label: "Supprimer définitivement", variant: "danger", attrs: { class: "btn btn--danger btn--solid" }, onClick: erase }] });
  }

  // ------------------------------------------------------------------ partage (téléphone) : il passe par un serveur
  function shareGroup() {
    return settingsGroup({ id: "partage", label: "Partager", rows: [link.linked
      ? settingsRow({ icon: "share", label: "Partager cette collection", hint: `Lien public et comptes : sur ${new URL(link.origin).hostname}`, href: `${link.origin}/#/parametres/profil` })
      : settingsRow({ icon: "share", label: "Partager une collection", hint: "Il faut un serveur : ManaKura.fr ou le vôtre", href: "#/parametres/synchro" })] });
  }

  // ------------------------------------------------------------------ profils (téléphone)
  function profilesGroup() {
    return settingsGroup({ id: "profils", label: "Profils de ce téléphone",
      note: Notice({ tone: "warn", text: "Choisir un profil n'est pas s'authentifier : toute personne qui tient ce téléphone déverrouillé peut ouvrir chaque profil et tout voir." }),
      rows: [...accounts.map(profileRow), settingsRow({ icon: "plus", label: "Nouveau profil", hint: "Ses propres collections, sans compte ni serveur", data: { key: "nouveau-profil" }, onClick: () => ask({
        title: "Nouveau profil", confirm: "Créer le profil",
        fields: [h("p", { class: "small", text: "Un profil a ses propres collections. Aucun compte ni serveur n'est nécessaire." }), nameField("Nom du profil", "username")],
        run: async (data) => { await call("/api/comptes", "POST", { username: text(data, "username") }); return () => changed("Profil créé."); } }) })] });
  }

  async function openProfile(a, close) {
    await call(`/api/profils/${enc(a.id)}/ouvrir`);
    close?.();
    history.replaceState(null, "", "#/");
    location.reload();
  }

  function profileRow(a) {
    const openable = !a.me && !a.disabled_at;
    return settingsRow({ icon: "user", label: a.username, hint: a.disabled_at ? "Désactivé" : a.me ? "Votre profil" : "Autre profil", data: { account: a.username, key: `compte-${a.id}` },
      extra: a.me ? Tag("Ouvert", { tone: "owned", icon: "check" }) : null,
      quick: openable ? Button({ label: "Ouvrir", size: "small", attrs: { "aria-label": `Ouvrir le profil ${a.username}` }, onClick: (e) => guard(e.currentTarget, () => openProfile(a)) }) : null,
      onClick: () => actionSheet({ title: a.username, actions: [
        openable ? { icon: "user", label: "Ouvrir", hint: "Passer à ce profil", wait: true, run: (close) => openProfile(a, close) } : null,
        { icon: "edit", label: "Renommer", hint: "Changer le nom du profil", run: () => ask({
          title: "Renommer le profil", confirm: "Renommer", fields: [nameField("Nom", "username", a.username)],
          run: async (data) => { await call(`/api/comptes/${enc(a.id)}`, "PATCH", { username: text(data, "username") }); return () => changed("Profil renommé."); } }) },
        a.me || a.id === FIRST ? null : erasing(a)] }) });
  }

  // ------------------------------------------------------------------ comptes (serveur)
  /** Rôle et collections d'un compte : les miennes à cocher, ou une nouvelle à nommer. `read(data)` donne ce qui s'envoie. */
  function rights({ role = "membre", linked = [] } = {}) {
    const boxes = h("div", { class: "stack-s" }, mine.map((c) => Check({ label: c.name, name: "collection", checked: linked.includes(c.id) })));
    boxes.querySelectorAll("input").forEach((box, i) => { box.value = mine[i].id; });
    const fresh = input({ name: "fresh", maxlength: "60", autocomplete: "off", placeholder: "Son nom, si elle n'existe pas encore" });
    const which = h("fieldset", { class: "stack-s", dataset: { testid: "collections-du-compte" } }, h("legend", { class: "field-label", text: "Collections de ce compte" }), boxes,
      Field({ label: "Ou en créer une", control: fresh }));
    const choice = select({ name: "role", value: role }, ROLE_CHOICES);
    const show = () => { which.hidden = choice.value === "admin"; };
    choice.addEventListener("change", show);
    show();
    return { nodes: [Field({ label: "Rôle", control: choice }), which], read: async () => {
      if (choice.value === "admin") return { role: "admin" };
      const name = fresh.value.trim();
      if (name) { // créée une seule fois, même si l'enregistrement du compte est refusé ensuite
        const made = await call("/api/collections", "POST", { name });
        mine.push(made);
        const box = Check({ label: made.name, name: "collection", checked: true });
        box.querySelector("input").value = made.id;
        boxes.append(box);
        fresh.value = "";
      }
      const collections = [...boxes.querySelectorAll("input:checked")].map((box) => box.value);
      if (!collections.length) throw new Error("Choisissez au moins une collection, ou nommez-en une nouvelle.");
      return { role: choice.value, collections };
    } };
  }

  function editDialog(a) {
    const access = rights({ role: a.role, linked: a.collections.map((c) => c.id) });
    ask({ title: `Modifier ${a.username}`, confirm: "Enregistrer",
      fields: [Field({ label: "Nom de connexion", control: input({ name: "username", value: a.username, maxlength: "60", required: true, autocomplete: "off" }) }), ...access.nodes],
      run: async (data) => { await call(`/api/comptes/${enc(a.id)}`, "PATCH", { username: text(data, "username"), ...await access.read() }); return () => changed("Compte modifié."); } });
  }

  /** Lien à usage unique : ouvre l'application Android avec les collections de ce compte. */
  async function inviteDialog(a, close) {
    const { code, days } = await call(`/api/comptes/${enc(a.id)}/invitation`);
    close();
    const link = `${location.origin}/rejoindre#${code}`;
    const message = `Voici votre invitation ManaKura, valable ${days} jours, pour un seul téléphone Android :\n\n${link}\n\nOuvrez ce lien sur le téléphone et suivez les deux étapes.`;
    Modal({ title: `Inviter ${a.username}`, content: h("div", { class: "stack" },
      h("p", { class: "small", text: `Ce lien ouvre l'application Android avec ${a.collections.length > 1 ? "ses collections" : "sa collection"} : ${names(a.collections) || "celles de ce compte"}. Il sert une fois et expire dans ${days} jours ; en créer un autre annule celui-ci.` }),
      copyField(link, "Lien d'invitation", "Lien copié."),
      h("div", { class: "btn-row" }, Button({ label: "Envoyer par e-mail", icon: "mail", variant: "primary", href: `mailto:?subject=${enc("Invitation ManaKura")}&body=${enc(message)}` }),
        navigator.share ? Button({ label: "Partager…", icon: "share", onClick: () => navigator.share({ title: "Invitation ManaKura", text: message }).catch(() => {}) }) : null),
      h("p", { class: "muted small", text: "Le téléphone doit pouvoir joindre l'adresse de ce serveur : même réseau, ou accès à distance. Sur un ordinateur ou un iPhone, la personne se connecte au site avec son nom et son mot de passe." })) });
  }

  /** Une ligne par compte ; le mien et le compte d'origine ne se modifient pas d'ici. */
  function accountRow(a) {
    const scope = a.role === "admin" ? "toutes ses collections" : [names(a.collections), a.others ? plural(a.others, "autre collection", "autres collections") : null].filter(Boolean).join(", ") || "aucune collection";
    return settingsRow({ icon: "user", label: a.username, hint: `${ROLES[a.role]} · ${scope}`, data: { account: a.username, key: `compte-${a.id}` },
      extra: a.me ? Tag("Vous", { tone: "owned", icon: "user" }) : a.disabled_at ? Tag("Désactivé", { tone: "unreleased", icon: "x" }) : null,
      onClick: a.me || a.id === FIRST ? null : () => accountSheet(a) });
  }

  function accountSheet(a) {
    const patch = async (values, message) => { const done = await call(`/api/comptes/${enc(a.id)}`, "PATCH", values); return () => changed(`${message}${revokedText(done.revoked)}`); };
    actionSheet({ title: a.username, actions: [
      a.role === "admin" || a.disabled_at ? null : { icon: "mail", label: "Inviter", hint: "Un lien pour l'application Android", wait: true, run: (close) => inviteDialog(a, close) },
      { icon: "edit", label: "Modifier", hint: "Nom, rôle et collections", run: () => editDialog(a) },
      { icon: "shield", label: "Nouveau mot de passe", hint: "Remplacer celui de ce compte", run: () => ask({
        title: `Mot de passe de ${a.username}`, confirm: "Remplacer",
        fields: [Field({ label: "Nouveau mot de passe", control: input({ name: "password", type: "password", minlength: "10", required: true, autocomplete: "new-password" }), help: "10 caractères minimum. Ses navigateurs connectés seront déconnectés." }),
          Check({ label: "Révoquer aussi ces accès", name: "revoke" }), h("p", { class: "field-help", text: REVOKED_ACCESSES })],
        run: (data) => patch({ password: String(data.get("password")), revoke_accesses: data.has("revoke") }, "Mot de passe remplacé.") }) },
      { icon: a.disabled_at ? "refresh" : "x", label: a.disabled_at ? "Réactiver" : "Désactiver", hint: a.disabled_at ? "Lui rendre l'accès" : "Couper l'accès. Rien n'est effacé", opens: false, wait: true,
        run: async (close) => { const after = await patch({ disabled: !a.disabled_at }, a.disabled_at ? "Compte réactivé." : "Compte désactivé et déconnecté."); close(); await after(); } },
      a.disabled_at ? erasing(a) : null] });
  }

  function createDialog() {
    const access = rights();
    ask({ title: "Ajouter un compte", confirm: "Créer le compte", fields: [
      h("p", { class: "small", text: "Un Utilisateur ajoute et retire des tomes dans ses collections. Un Viewer les consulte, sans voir ni prix ni dépenses. Vous seul créez les collections." }),
      nameField("Nom de connexion", "username"),
      Field({ label: "Mot de passe provisoire", control: input({ name: "password", type: "password", minlength: "10", maxlength: "200", required: true, autocomplete: "new-password" }), help: "10 caractères minimum ; la personne le change dans son profil." }),
      ...access.nodes],
    run: async (data) => {
      await call("/api/comptes", "POST", { username: text(data, "username"), password: String(data.get("password")), ...await access.read() });
      return () => changed("Compte créé. « Inviter » lui ouvre l'application.");
    } });
  }

  /** Utile sur un serveur ouvert à d'autres (ManaKura.fr) ; coupé au départ : chez soi, l'administrateur choisit les collections. */
  function depositRow() {
    const on = options.members_create;
    return settingsRow({ icon: "upload", label: "Collections des utilisateurs", hint: on ? "Un Utilisateur peut déposer les siennes depuis son appareil" : "Seul l'Admin crée des collections", data: { key: "depots" },
      extra: Tag(on ? "Permis" : "Non", { tone: on ? "read" : undefined, icon: on ? "check" : "x" }),
      onClick: async () => {
        if (!await confirmDialog({ title: on ? "Ne plus permettre les dépôts ?" : "Permettre aux utilisateurs de déposer leurs collections ?", confirmLabel: on ? "Ne plus permettre" : "Permettre",
          text: on ? "Les collections déjà déposées restent, avec leur synchronisation." : "En synchronisant leur téléphone ou leur serveur, ils pourront créer ici leurs propres collections. Vous ne les verrez pas." })) return;
        await call("/api/serveur/options", "PUT", { members_create: !on });
        await changed(on ? "Dépôts coupés." : "Dépôts permis.");
      } });
  }

  function accessGroup() {
    return settingsGroup({ id: "acces", label: "Accès et partage", rows: [...[...accounts].sort((a, b) => Boolean(b.me) - Boolean(a.me)).map(accountRow),
      settingsRow({ icon: "plus", label: "Ajouter un compte", hint: "Donner accès à une collection", onClick: createDialog, data: { key: "nouveau-compte" } }), depositRow(), publicLinkRow(list)] });
  }
}

// ------------------------------------------------------------------ mon compte (serveur)
const passwordDialog = () => ask({ title: "Changer le mot de passe", confirm: "Changer le mot de passe", fields: [
  Field({ label: "Mot de passe actuel", control: input({ name: "current", type: "password", autocomplete: "current-password", required: true }) }),
  Field({ label: "Nouveau mot de passe", control: input({ name: "new", type: "password", autocomplete: "new-password", minlength: "10", required: true }), help: "10 caractères minimum. Vos autres navigateurs seront déconnectés." }),
  Check({ label: "Révoquer aussi ces accès", name: "revoke" }), h("p", { class: "field-help", text: REVOKED_ACCESSES })],
run: async (data) => {
  const done = await send("/api/account/password", "POST", { current: data.get("current"), new: data.get("new"), revoke_accesses: data.has("revoke") });
  return () => toast(`Mot de passe changé.${revokedText(done.revoked)}`, { tone: "success" });
} });

function myAccount(status) {
  const changeable = ["assistant", "compte"].includes(status.account?.source);
  return settingsGroup({ id: "compte", label: "Mon compte", rows: [
    changeable ? settingsRow({ icon: "shield", label: "Mot de passe", hint: "Changer votre mot de passe", onClick: passwordDialog, data: { key: "mot-de-passe" } })
      : settingsRow({ icon: "shield", label: "Mot de passe", hint: "Le mot de passe est défini par le déploiement (variable d'environnement) : il se change côté serveur." }),
    settingsRow({ icon: "logout", label: "Se déconnecter", hint: "Efface aussi la copie hors ligne enregistrée sur cet appareil", opens: false, onClick: (e) => guard(e.currentTarget, logOut) })] });
}

/* Profil › Comptes (serveur) ou Profils (téléphone).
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
import { Button, Check, Field, Modal, Notice, Tag, guard, h, input, select, toast } from "../core/ui.js";
import { ask, call, enc, lossLines, nameField, text } from "./parametres-collections.js";
import { REVOKED_ACCESSES, card, copyField, form, revokedText, submit } from "./parametres-common.js";

const FIRST = "proprietaire"; // compte ou profil d'origine : jamais supprimable
export const ROLES = { admin: "Admin", membre: "Utilisateur", viewer: "Viewer" };
const ROLE_CHOICES = [["membre", "Utilisateur : gère les collections choisies"], ["viewer", "Viewer : les consulte, sans les prix"], ["admin", "Admin : tout, comme vous"]];
const names = (list) => list.map((c) => c.name).join(", ");

/** Blocs de la page Profil : comptes ou profils, puis mon compte. `list` : GET /api/collections, `status` : GET /api/status. */
export async function renderAccounts({ list, status, redraw }) {
  const admin = status.me?.role === "admin";
  const accounts = admin || isApp ? await get("/api/comptes", { noQueue: true }) : [];
  const mine = list.filter((c) => c.role === "proprietaire");
  const changed = async (message) => { window.dispatchEvent(new Event("mt4:collections")); toast(message, { tone: "success" }); await redraw(); };
  if (isApp) return [profilesCard()];
  return [admin ? accountsCard() : null, myAccount(list, status)];

  // ------------------------------------------------------------------ suppression
  function eraseButton(a) {
    return Button({ label: "Supprimer…", size: "small", variant: "danger", attrs: { "aria-label": `Supprimer ${a.username}` }, onClick: (e) => guard(e.currentTarget, () => eraseDialog(a)) });
  }

  /** Quantités seulement : l'administrateur ne voit ni le nom ni le contenu des collections des autres. */
  async function eraseDialog(a) {
    const path = `/api/comptes/${enc(a.id)}`;
    const loss = await get(`${path}/suppression`, { noQueue: true });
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

  // ------------------------------------------------------------------ profils (téléphone)
  function profilesCard() {
    return card("Profils de ce téléphone", "Un profil a ses propres collections. Aucun compte ni serveur n'est nécessaire.",
      Notice({ tone: "warn", text: "Choisir un profil n'est pas s'authentifier : toute personne qui tient ce téléphone déverrouillé peut ouvrir chaque profil et tout voir." }),
      h("ul", { class: "list" }, accounts.map((a) => h("li", { class: "list-row settings-people", dataset: { account: a.username } },
        h("div", { class: "list-row-main" }, h("strong", { text: a.username })),
        a.me ? Tag("Ouvert", { tone: "owned", icon: "check" }) : null,
        a.disabled_at ? Tag("Désactivé", { tone: "unreleased", icon: "x" }) : null,
        h("div", { class: "btn-row" },
          a.me || a.disabled_at ? null : Button({ label: "Ouvrir", size: "small", attrs: { "aria-label": `Ouvrir le profil ${a.username}` }, onClick: (e) => guard(e.currentTarget, async () => {
            await call(`/api/profils/${enc(a.id)}/ouvrir`);
            history.replaceState(null, "", "#/");
            location.reload();
          }) }),
          Button({ label: "Renommer", size: "small", variant: "ghost", attrs: { "aria-label": `Renommer le profil ${a.username}` }, onClick: () => ask({
            title: "Renommer le profil", confirm: "Renommer", fields: [nameField("Nom", "username", a.username)],
            run: async (data) => { await call(`/api/comptes/${enc(a.id)}`, "PATCH", { username: text(data, "username") }); await changed("Profil renommé."); } }) }),
          a.me || a.id === FIRST ? null : eraseButton(a))))),
      form((data, button) => guard(button, async () => { await call("/api/comptes", "POST", { username: text(data, "username") }); await changed("Profil créé."); }),
        nameField("Nouveau profil", "username"), h("div", { class: "form-actions" }, submit("Créer le profil"))));
  }

  // ------------------------------------------------------------------ comptes (serveur)
  /** Rôle et collections d'un compte : les miennes à cocher, ou une nouvelle à nommer. `read(data)` donne ce qui s'envoie. */
  function rights({ role = "membre", linked = [] } = {}) {
    const boxes = h("div", { class: "stack-s" }, mine.map((c) => Check({ label: c.name, name: "collection", checked: linked.includes(c.id) })));
    boxes.querySelectorAll("input").forEach((box, i) => { box.value = mine[i].id; });
    const fresh = input({ name: "fresh", maxlength: "60", autocomplete: "off", placeholder: "Son nom, si elle n'existe pas encore" });
    const which = h("fieldset", { class: "stack-s", dataset: { testid: "collections-du-compte" } }, h("legend", { class: "field-label", text: "Collections de ce compte" }), boxes,
      Field({ label: "Ou une nouvelle collection", control: fresh }));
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
      run: async (data) => { await call(`/api/comptes/${enc(a.id)}`, "PATCH", { username: text(data, "username"), ...await access.read() }); await changed("Compte modifié."); } });
  }

  /** Lien à usage unique : ouvre l'application Android avec les collections de ce compte. */
  async function inviteDialog(a) {
    const { code, days } = await call(`/api/comptes/${enc(a.id)}/invitation`);
    const link = `${location.origin}/rejoindre#${code}`;
    const message = `Voici votre invitation ManaKura, valable ${days} jours, pour un seul téléphone Android :\n\n${link}\n\nOuvrez ce lien sur le téléphone et suivez les deux étapes.`;
    Modal({ title: `Inviter ${a.username}`, content: h("div", { class: "stack" },
      h("p", { class: "small", text: `Ce lien ouvre l'application Android avec ${a.collections.length > 1 ? "ses collections" : "sa collection"} : ${names(a.collections) || "celles de ce compte"}. Il sert une fois et expire dans ${days} jours ; en créer un autre annule celui-ci.` }),
      copyField(link, "Lien d'invitation", "Lien copié."),
      h("div", { class: "btn-row" }, Button({ label: "Envoyer par e-mail", icon: "mail", variant: "primary", href: `mailto:?subject=${enc("Invitation ManaKura")}&body=${enc(message)}` }),
        navigator.share ? Button({ label: "Partager…", icon: "share", onClick: () => navigator.share({ title: "Invitation ManaKura", text: message }).catch(() => {}) }) : null),
      h("p", { class: "muted small", text: "Le téléphone doit pouvoir joindre l'adresse de ce serveur : même réseau, ou accès à distance. Sur un ordinateur ou un iPhone, la personne se connecte au site avec son nom et son mot de passe." })) });
  }

  function accountRow(a) {
    const patch = (values, message) => async () => { const done = await call(`/api/comptes/${enc(a.id)}`, "PATCH", values); await changed(`${message}${revokedText(done.revoked)}`); };
    const scope = a.role === "admin" ? "toutes ses collections" : [names(a.collections), a.others ? plural(a.others, "autre collection", "autres collections") : null].filter(Boolean).join(", ") || "aucune collection";
    return h("li", { class: "list-row settings-people", dataset: { account: a.username } },
      h("div", { class: "list-row-main" }, h("strong", { text: a.username }), h("small", { text: `${ROLES[a.role]} · ${scope}` })),
      a.me ? Tag("Vous", { tone: "owned", icon: "user" }) : null,
      a.disabled_at ? Tag("Désactivé", { tone: "unreleased", icon: "x" }) : null,
      a.me || a.id === FIRST ? null : h("div", { class: "btn-row" },
        a.role === "admin" || a.disabled_at ? null : Button({ label: "Inviter", icon: "mail", size: "small", attrs: { "aria-label": `Inviter ${a.username}` }, onClick: (e) => guard(e.currentTarget, () => inviteDialog(a)) }),
        Button({ label: "Modifier", size: "small", variant: "ghost", attrs: { "aria-label": `Modifier ${a.username}` }, onClick: () => editDialog(a) }),
        Button({ label: "Nouveau mot de passe", size: "small", variant: "ghost", onClick: () => ask({
          title: `Mot de passe de ${a.username}`, confirm: "Remplacer",
          fields: [Field({ label: "Nouveau mot de passe", control: input({ name: "password", type: "password", minlength: "10", required: true, autocomplete: "new-password" }), help: "10 caractères minimum. Ses navigateurs connectés seront déconnectés." }),
            Check({ label: "Révoquer aussi ces accès", name: "revoke" }), h("p", { class: "field-help", text: REVOKED_ACCESSES })],
          run: async (data) => patch({ password: String(data.get("password")), revoke_accesses: data.has("revoke") }, "Mot de passe remplacé.")() }) }),
        Button({ label: a.disabled_at ? "Réactiver" : "Désactiver", size: "small", variant: "ghost", attrs: { "aria-label": `${a.disabled_at ? "Réactiver" : "Désactiver"} ${a.username}` },
          onClick: (e) => guard(e.currentTarget, patch({ disabled: !a.disabled_at }, a.disabled_at ? "Compte réactivé." : "Compte désactivé et déconnecté.")) }),
        a.disabled_at ? eraseButton(a) : null));
  }

  function accountsCard() {
    const access = rights();
    return card("Comptes", "Un Utilisateur ajoute et retire des tomes dans ses collections. Un Viewer les consulte, sans voir ni prix ni dépenses. Vous seul créez les collections.",
      h("ul", { class: "list" }, accounts.map(accountRow)),
      h("details", { class: "disclosure" }, h("summary", { text: "Ajouter un compte" }),
        form((data, button) => guard(button, async () => {
          await call("/api/comptes", "POST", { username: text(data, "username"), password: String(data.get("password")), ...await access.read() });
          await changed("Compte créé. « Inviter » lui ouvre l'application.");
        }),
        h("div", { class: "form-grid" }, nameField("Nom de connexion", "username"),
          Field({ label: "Mot de passe provisoire", control: input({ name: "password", type: "password", minlength: "10", maxlength: "200", required: true, autocomplete: "new-password" }), help: "10 caractères minimum ; la personne le change dans son profil." })),
        ...access.nodes, h("div", { class: "form-actions" }, submit("Créer le compte")))));
  }
}

// ------------------------------------------------------------------ mon compte (serveur)
function myAccount(list, status) {
  const acc = status.account || {};
  return card("Mon compte", null,
    h("dl", { class: "kv" }, h("dt", { text: "Connecté en tant que" }), h("dd", {}, h("strong", { text: acc.username || "—" })),
      h("dt", { text: "Rôle" }), h("dd", { text: ROLES[status.me?.role] || "—" }),
      h("dt", { text: "Collections" }), h("dd", { text: names(list) || "Aucune pour le moment" })),
    ["assistant", "compte"].includes(acc.source)
      ? form(async (data, button, el) => {
        await guard(button, async () => {
          const done = await send("/api/account/password", "POST", { current: data.get("current"), new: data.get("new"), revoke_accesses: data.has("revoke") });
          el.reset();
          toast(`Mot de passe changé.${revokedText(done.revoked)}`, { tone: "success" });
        });
      }, h("h4", { text: "Changer le mot de passe" }),
      h("div", { class: "form-grid" },
        Field({ label: "Mot de passe actuel", control: input({ name: "current", type: "password", autocomplete: "current-password", required: true }) }),
        Field({ label: "Nouveau mot de passe", control: input({ name: "new", type: "password", autocomplete: "new-password", minlength: "10", required: true }), help: "10 caractères minimum. Vos autres navigateurs seront déconnectés." })),
      Check({ label: "Révoquer aussi ces accès", name: "revoke" }), h("p", { class: "field-help", text: REVOKED_ACCESSES }),
      h("div", { class: "form-actions" }, submit("Changer le mot de passe")))
      : Notice({ text: "Le mot de passe est défini par le déploiement (variable d'environnement) : il se change côté serveur." }));
}

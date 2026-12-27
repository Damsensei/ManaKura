/* Paramètres › Sauvegardes : trois gestes distincts, Sauvegarder, Restaurer, Synchroniser.
   - Sauvegarde complète vérifiée et restauration : /api/coffre (app/vault.py).
   - Dans l'application Android, la copie est écrite par l'application là où l'utilisateur l'a choisi (Vault.kt). */

import { download, get, request, send } from "../core/api.js";
import { isApp, vault } from "../core/android.js";
import { cloud } from "../core/cloud.js";
import { collections, currentCollection } from "../core/collections.js";
import { Button, Field, Modal, Notice, Segmented, Switch, Tag, confirmDialog, guard, h, icon, input, select, toast } from "../core/ui.js";
import { bytes, dateTime, num, plural } from "../core/format.js";
import { card, form, submit } from "./parametres-common.js";

const LOST = "Sans cette phrase, la sauvegarde est définitivement illisible : personne, pas même MangaTrack, ne peut la retrouver. Notez-la ailleurs que sur ce " + (isApp ? "téléphone." : "serveur.");
const FREQUENCIES = [["0", "Jamais"], ["24", "Chaque jour"], ["168", "Chaque semaine"], ["720", "Chaque mois"]];
const DAY = 86400000;
/** Une copie est ancienne après 30 jours, ou après deux périodes si la programmation est plus espacée. */
const isOld = (at, hours) => Date.now() - Date.parse(at) > Math.max(30 * DAY, hours * 2 * DAY / 24);

export async function renderVault(redraw) {
  const [state, link] = await Promise.all([get("/api/coffre"), isApp ? get("/api/liaison").catch(() => null) : null]);
  const save = isApp ? phoneCards(await vault.state(), state, link, redraw) : [serverCard(state), state.night ? nightCard(state, redraw) : null];
  return [...save, restoreCard(state, redraw), syncCard()].filter(Boolean);
}

const named = (names) => names.map((name) => `« ${name} »`).join(", ");
/** Une base abîmée n'empêche pas de sauvegarder les autres, mais la copie n'est plus complète : toujours le dire. */
const partial = (names) => `Sauvegarde partielle : ${named(names)} ${names.length > 1 ? "sont illisibles et n'y figurent" : "est illisible et n'y figure"} pas. Gardez vos dernières copies complètes, puis restaurez depuis l'une d'elles.`;

const contents = (state) => h("details", { class: "disclosure" }, h("summary", { text: "Ce que contient une sauvegarde" }),
  h("div", { class: "stack-s" }, h("ul", { class: "small" }, state.included.map((text) => h("li", { text }))),
    h("p", { class: "small", text: "N'y sont jamais :" }), h("ul", { class: "small" }, state.excluded.map((text) => h("li", { text })))));

// ------------------------------------------------------------------ sauvegarder, dans l'application Android
function phoneCards(own, state, link, redraw) {
  const run = (action, success) => (e) => guard(e.currentTarget, async () => {
    try { if (await action() && success) toast(success, { tone: "success" }); } finally { redraw(); }
  });
  const pick = run(vault.folder);
  const missing = own.partial || [];
  const done = (names, text) => toast(names?.length ? partial(names) : text, { tone: names?.length ? "error" : "success" });
  // Copie unique (« Enregistrer une copie ailleurs… ») : à part du dossier, et jamais présentée comme toujours présente.
  const { single, singleFull } = own;
  const auto = Boolean(own.folder && own.hours);
  const newest = [own.lastOk, singleFull?.at].filter(Boolean).sort((a, b) => Date.parse(b) - Date.parse(a))[0];
  const lastPartial = Boolean(single?.missing.length) && !(Date.parse(newest) > Date.parse(single.at));
  const old = Boolean(newest) && isOld(newest, auto ? own.hours : 0);
  const status = own.running ? Tag("En cours…", { icon: "refresh" }) : own.error ? Tag("Échec", { tone: "missing", icon: "alert" })
    : missing.length || lastPartial ? Tag("Partielle", { tone: "loan", icon: "alert" })
    : old ? Tag("Copie ancienne", { tone: "loan", icon: "alert" })
    : newest && newest === own.lastOk ? Tag("À jour", { tone: "read", icon: "check" })
    : newest ? Tag("Copie unique", { tone: "read", icon: "check" }) : Tag("Aucune copie", { tone: "loan", icon: "alert" });
  const alone = !newest && !link?.linked;
  const save = card("Sauvegarder", "Une copie complète et vérifiée de vos collections, rangée hors de l'application.",
    alone ? Notice({ tone: "warn", text: "Votre collection n'existe que sur ce téléphone. Perdu, cassé ou réinitialisé, ou application désinstallée : elle disparaît avec lui." }) : null,
    own.folder && !own.allowed ? Notice({ tone: "warn", text: "Android ne donne plus accès au dossier choisi : choisissez-le de nouveau." })
      : own.error ? Notice({ tone: "warn", text: own.error }) : null,
    missing.length && !own.error ? Notice({ tone: "warn", text: partial(missing) }) : null,
    old ? Notice({ tone: "warn", text: `Votre dernière copie complète date du ${dateTime(newest)} : ce que vous avez changé depuis n'y est pas. Refaites-en une.` }) : null,
    newest && !auto ? Notice({ text: "Aucune copie automatique n'est réglée : pensez à refaire une copie après vos ajouts, ou choisissez un dossier et une fréquence." }) : null,
    h("dl", { class: "kv" },
      h("dt", { text: "État" }), h("dd", {}, status),
      h("dt", { text: "Dossier" }), h("dd", { text: own.folder ? `${own.folder} (${own.provider})` : "À choisir" }),
      h("dt", { text: "Copie automatique" }), h("dd", { text: auto ? FREQUENCIES.find(([hours]) => Number(hours) === own.hours)?.[1] || "Réglée" : "Non réglée" }),
      own.folder || own.lastOk ? [h("dt", { text: "Copie du dossier" }), h("dd", { text: own.lastOk ? `${dateTime(own.lastOk)} · ${bytes(own.lastSize)}` : "Aucune complète" })] : null,
      (own.error || missing.length) && own.lastTry ? [h("dt", { text: "Dernier essai" }), h("dd", { text: dateTime(own.lastTry) })] : null,
      own.copies ? [h("dt", { text: "Copies gardées" }), h("dd", { text: `${num(own.copies)} sur ${num(own.keep)}` })] : null),
    single ? h("div", { class: "stack-s" }, h("h4", { text: "Dernière copie unique" }), h("dl", { class: "kv" },
      h("dt", { text: "Date" }), h("dd", { text: `${dateTime(single.at)} · ${bytes(single.size)}` }),
      h("dt", { text: "Fichier" }), h("dd", { text: single.name || "Sans nom" }),
      h("dt", { text: "Emplacement" }), h("dd", { text: single.provider }),
      h("dt", { text: "Contenu" }), h("dd", { text: single.missing.length ? `Partiel, sans ${named(single.missing)}` : "Complet" }),
      single.missing.length && singleFull ? [h("dt", { text: "Complète avant" }), h("dd", { text: `${singleFull.name || "Sans nom"} · ${dateTime(singleFull.at)} · ${singleFull.provider}` })] : null),
    h("p", { class: "small muted", text: "Relue juste après son écriture. MangaTrack ne peut pas vérifier que le fichier existe toujours : contrôlez-le de temps en temps." })) : null,
    h("div", { class: "btn-row" },
      own.folder && own.allowed ? Button({ label: own.error ? "Réessayer" : "Sauvegarder maintenant", icon: "download", variant: "primary", attrs: { disabled: own.running }, onClick: run(async () => done((await vault.save()).partial, "Sauvegarde enregistrée et vérifiée.")) })
        : Button({ label: "Choisir un dossier", icon: "database", variant: "primary", onClick: pick }),
      own.folder && own.allowed ? Button({ label: "Changer de dossier", onClick: pick }) : null,
      Button({ label: "Enregistrer une copie ailleurs…", icon: "external", variant: "ghost", onClick: run(async () => {
        const made = await vault.copy();
        if (made) done(made.missing, `« ${made.name} » enregistrée et vérifiée (${made.provider}).`);
      }) })),
    (own.folder && own.local) || single?.local ? h("p", { class: "small muted", text: "Une copie restée sur le téléphone ne protège pas de sa perte : recopiez-la de temps en temps sur un ordinateur, une clé USB ou un autre appareil." }) : null,
    contents(state), otherFormats());

  const planned = card("Sauvegarde programmée", "Même application fermée. Android choisit le moment exact, quand la batterie n'est pas faible.",
    form(async (data, button) => {
      const ok = await guard(button, () => vault.config(Number(data.get("hours")), Number(data.get("keep"))), { success: "Programmation enregistrée." });
      if (ok) redraw();
    }, h("div", { class: "form-grid" },
      Field({ label: "Fréquence", control: select({ name: "hours", value: own.hours }, FREQUENCIES), help: own.folder ? null : "Choisissez d'abord un dossier." }),
      Field({ label: "Copies à garder", control: input({ name: "keep", type: "number", min: "1", max: "60", step: "1", required: true, value: own.keep }), help: "Les plus anciennes sont effacées après chaque nouvelle copie vérifiée." })),
    h("div", { class: "form-actions" }, submit())));

  const secret = card("Chiffrement", "Une phrase secrète protège les copies. Elle est obligatoire hors du téléphone (service en ligne) et fonctionne sur n'importe quel appareil.",
    h("div", {}, own.encrypted ? Tag("Copies chiffrées", { tone: "read", icon: "shield" }) : Tag("Copies non chiffrées", { icon: "info" })),
    h("div", { class: "btn-row" },
      Button({ label: own.encrypted ? "Changer la phrase" : "Choisir une phrase", icon: "shield", onClick: async () => {
        const phrase = await newPhrase(state.min_phrase);
        if (phrase && await guard(null, () => vault.phrase(phrase), { success: "Phrase enregistrée : les prochaines copies seront chiffrées." })) redraw();
      } }),
      own.encrypted ? Button({ label: "Ne plus chiffrer", variant: "ghost", onClick: async (e) => {
        const button = e.currentTarget;
        if (!await confirmDialog({ title: "Ne plus chiffrer ?", text: "Les prochaines copies seront lisibles par quiconque trouve le fichier. Les anciennes demandent toujours leur phrase.", confirmLabel: "Ne plus chiffrer" })) return;
        if (await guard(button, () => vault.phrase(""))) redraw();
      } }) : null),
    h("p", { class: "small muted", text: "Google Drive, OneDrive, Dropbox : compatibilité non vérifiée. Si leur application est installée, ils peuvent apparaître dans le sélecteur d'Android ; la copie y est toujours chiffrée, et c'est leur application qui l'envoie." }));
  return [save, planned, secret];
}

/** Phrase saisie deux fois, après l'avertissement. → phrase, ou null. */
function newPhrase(min, note = null) {
  const field = (name) => input({ name, type: "password", autocomplete: "new-password", maxlength: "500", required: true });
  const first = field("phrase");
  const second = field("again");
  const show = Switch({ label: "Afficher", onChange: (on) => { first.type = on ? "text" : "password"; second.type = first.type; } });
  return Modal({
    title: "Phrase secrète",
    content: h("div", { class: "stack" }, Notice({ tone: "warn", text: LOST }), note ? h("p", { class: "small", text: note }) : null,
      Field({ label: "Phrase", control: first, help: `${min} caractères au moins. Quatre ou cinq mots sans rapport font une bonne phrase.` }),
      Field({ label: "La même, une seconde fois", control: second }), show),
    actions: [{ label: "Annuler", variant: "ghost", value: null }, { label: "J'ai noté ma phrase", variant: "primary", onClick: (_e, modal) => {
      if (!first.reportValidity()) return;
      // Même compte que app/sealed.py : sans les espaces autour, un accent composé pour un seul caractère.
      if ([...first.value.normalize("NFKC").trim()].length < min) { toast(`Phrase trop courte : ${min} caractères au moins, sans compter les espaces au début et à la fin.`, { tone: "error" }); return; }
      if (first.value !== second.value) { toast("Les deux phrases sont différentes.", { tone: "error" }); return; }
      modal.close(first.value);
    } }],
  }).closed.then((value) => (["fermer", "echap", "dehors"].includes(value) ? null : value));
}

// ------------------------------------------------------------------ sauvegarder, sur un serveur
function serverCard(state) {
  let encrypted = false;
  const several = collections().length > 1;
  const save = (whole) => async (e) => {
    const button = e.currentTarget;
    const phrase = encrypted ? await newPhrase(state.min_phrase) : null;
    if (encrypted && !phrase) return;
    let missing = [];
    const onResponse = (response) => { missing = JSON.parse(decodeURIComponent(response.headers.get("X-Backup-Missing") || "[]")); };
    if (!await guard(button, () => download("/api/coffre/archive", "mangatrack.zip", { method: "POST", body: { whole, phrase }, noQueue: true, onResponse }))) return;
    toast(missing.length ? partial(missing) : "Sauvegarde vérifiée et téléchargée.", { tone: missing.length ? "error" : "success" });
  };
  return card("Sauvegarder", "Une archive vérifiée, avec les couvertures, à ranger hors de ce serveur.",
    state.unreadable.length ? Notice({ tone: "warn", text: partial(state.unreadable) })
      : state.nightly_missing.length ? Notice({ tone: "warn", text: `La dernière sauvegarde de nuit est partielle : ${named(state.nightly_missing)} n'y figure pas.` }) : null,
    Switch({ label: "Chiffrer avec une phrase secrète (conseillé pour un service en ligne)", onChange: (on) => { encrypted = on; } }),
    h("div", { class: "btn-row" },
      state.admin ? Button({ label: "Tout le serveur", icon: "download", variant: "primary", onClick: save(true) }) : null,
      Button({ label: several && currentCollection() ? `Seulement « ${currentCollection().name} »` : "Cette collection", icon: "download", variant: state.admin ? "secondary" : "primary", onClick: save(false) })),
    state.admin ? h("p", { class: "small muted", text: `« Tout le serveur » réunit ${plural(state.collections.length, "collection")} et les comptes, sans leurs mots de passe.` }) : null,
    contents(state), otherFormats());
}

/** Sauvegarde de nuit, pour l'administrateur. Le serveur garde de quoi chiffrer, jamais la phrase (app/sealed.py). */
function nightCard(state, redraw) {
  const { night } = state;
  const defined = Boolean(night.since) || night.broken;
  const about = "Chaque nuit, une copie complète est écrite dans le dossier de sauvegarde du serveur.";
  if (!state.nightly && !night.error && !defined) return card("Sauvegarde de nuit", about, h("p", { class: "small", text: "Aucune sauvegarde automatique : aucun dossier de sauvegarde n'est configuré sur ce serveur." }));
  const define = async (e) => {
    const button = e.currentTarget;
    const phrase = await newPhrase(state.min_phrase, defined ? "Les archives déjà faites gardent leur phrase actuelle : ne la jetez pas tant qu'il en reste."
      : "Le serveur ne gardera pas cette phrase : il pourra chiffrer, jamais déchiffrer.");
    if (phrase && await guard(button, () => send("/api/coffre/nuit/phrase", "POST", { phrase }, { noQueue: true }), { success: "Phrase définie : la prochaine sauvegarde de nuit sera chiffrée." })) redraw();
  };
  const readable = [night.readable ? plural(night.readable, "ancienne copie", "anciennes copies") : null,
    night.readable_migrations ? plural(night.readable_migrations, "copie d'avant mise à jour", "copies d'avant mise à jour") : null].filter(Boolean).join(" et ");
  return card("Sauvegarde de nuit", about,
    night.error ? Notice({ tone: "warn", text: `La sauvegarde de nuit a échoué le ${dateTime(night.error.at)}. ${night.error.message}` })
      : night.broken ? Notice({ tone: "warn", text: "La clé de chiffrement gardée par le serveur est abîmée : plus rien n'est sauvegardé la nuit. Définissez de nouveau la phrase secrète." }) : null,
    defined ? null : Notice({ tone: "warn", text: `Ces copies ne sont pas chiffrées : quiconque ouvre le dossier lit vos collections, vos achats et vos prêts.${night.last ? " Des archives chiffrées s'y trouvent déjà : ce serveur n'a plus leur phrase, définissez-la de nouveau." : " Choisissez une phrase secrète."}` }),
    h("dl", { class: "kv" },
      h("dt", { text: "Chiffrement" }), h("dd", {}, night.broken ? Tag("À redéfinir", { tone: "missing", icon: "alert" }) : defined ? Tag("Chiffrée", { tone: "read", icon: "shield" }) : Tag("Non chiffrée", { tone: "loan", icon: "alert" })),
      night.since ? [h("dt", { text: "Phrase définie" }), h("dd", { text: dateTime(night.since) })] : null,
      h("dt", { text: "Dernière complète" }), h("dd", { text: state.last_nightly ? dateTime(state.last_nightly) : "Aucune" }),
      night.last ? [h("dt", { text: "Dernière chiffrée" }), h("dd", { text: `${dateTime(night.last.at)}${defined && !night.last.current ? " · avec la phrase précédente" : ""}` })] : null),
    defined && readable ? Notice({ text: `Encore lisibles dans ce dossier : ${readable}.${night.readable ? " Elles partent au fil des nuits, à mesure que des archives chiffrées les remplacent." : ""}${night.readable_migrations ? " Celles d'avant mise à jour restent : effacez-les vous-même quand elles ne servent plus." : ""}` }) : null,
    h("div", { class: "btn-row" },
      Button({ label: defined ? "Changer la phrase" : "Choisir une phrase", icon: "shield", variant: defined ? "secondary" : "primary", onClick: define }),
      night.last ? Button({ label: "Vérifier ma phrase", icon: "check", onClick: () => checkPhrase() }) : null));
}

/** La phrase notée ouvre-t-elle vraiment la dernière archive ? Le serveur la lit en entier, sans rien restaurer. */
function checkPhrase() {
  const phrase = input({ name: "phrase", type: "password", autocomplete: "off", maxlength: "500", required: true });
  return Modal({
    title: "Vérifier ma phrase",
    content: h("div", { class: "stack" }, Field({ label: "Phrase secrète", control: phrase, help: "Essayée sur la dernière archive chiffrée, lue en entier : cela peut prendre un moment. Rien n'est restauré." })),
    actions: [{ label: "Annuler", variant: "ghost", value: null }, { label: "Vérifier", variant: "primary", onClick: async (e, modal) => {
      if (!phrase.reportValidity()) return;
      const found = await guard(e.currentTarget, () => send("/api/coffre/nuit/verifier", "POST", { phrase: phrase.value }, { noQueue: true }));
      if (found) { modal.close(true); toast(`Cette phrase ouvre bien ${found.name}.`, { tone: "success" }); }
    } }],
  }).closed;
}

// ------------------------------------------------------------------ restaurer
function restoreCard(state, redraw) {
  const file = h("input", { type: "file", class: "sr-only", id: "vault-file" });
  const label = h("label", { class: "btn", for: "vault-file" }, icon("upload"), "Choisir une sauvegarde…");
  const progress = h("p", { class: "small", "aria-live": "polite" });
  file.addEventListener("change", () => guard(null, async () => {
    const chosen = file.files[0];
    file.value = "";
    if (!chosen) return;
    if (chosen.name.toLowerCase().endsWith(".json")) { await restorePersonal(chosen); return; }
    progress.textContent = "Contrôle du fichier…";
    try {
      const sent = await request("/api/coffre/depot", { method: "POST", body: chosen, headers: { "Content-Type": "application/octet-stream" }, noQueue: true }).then((r) => r.json());
      const found = sent.encrypted ? await unlock(sent.id) : sent;
      if (!found || !await chooseTarget(found, state)) await send(`/api/coffre/depot/${sent.id}`, "DELETE", undefined, { noQueue: true }).catch(() => {});
    } finally { progress.textContent = ""; }
  }));
  const back = (point) => async (e) => {
    const button = e.currentTarget;
    if (!await confirmDialog({ title: "Revenir en arrière ?", text: `L'état d'avant cette restauration reprend sa place. Ce que vous avez saisi depuis reste dans un nouveau point de retour.${!isApp && point.scope === "complet" ? " Les comptes actuels gardent leurs droits d'aujourd'hui ; ceux que la restauration avait retirés reviennent désactivés." : ""}`, confirmLabel: "Revenir en arrière" })) return;
    if (await guard(button, () => send(`/api/coffre/retour/${point.name}`, "POST", {}, { noQueue: true }))) finished("État précédent remis en place.");
  };
  return card("Restaurer", "Le fichier est contrôlé, puis vous voyez son contenu avant de décider. L'état actuel est gardé : vous pourrez revenir en arrière.",
    h("div", { class: "btn-row" }, label, file), progress,
    state.returns.length ? h("div", { class: "stack-s" }, h("h4", { text: "Points de retour" }), h("ul", { class: "list" }, state.returns.map((point) => h("li", { class: "list-row" },
      h("span", { class: "list-row-main" }, h("span", { text: point.reason }), h("small", { text: `${dateTime(point.at)} · ${point.scope === "complet" ? "tout" : "une collection"}` })),
      Button({ label: "Revenir à cet état", icon: "refresh", size: "small", onClick: back(point) }))))) : null,
    h("p", { class: "small muted", text: "Accepte les archives de MangaTrack (.zip, .chiffre), une base complète (.db) et une sauvegarde personnelle (.json)." }));
}

/** Format historique : données personnelles d'une seule collection, sans catalogue ni couvertures (app/backup.py). */
async function restorePersonal(file) {
  if (!await confirmDialog({ title: "Restaurer cette sauvegarde personnelle ?", text: `Dans « ${currentCollection()?.name || "votre collection"} », vos données personnelles (liste d'achats, notes, exemplaires, prêts, saisies locales, réglages) seront remplacées par celles de « ${file.name} ». Ce format ne crée pas de point de retour : faites d'abord une sauvegarde.`, confirmLabel: "Restaurer", danger: true })) return;
  await request("/api/backup/restore", { method: "POST", body: await file.text(), headers: { "Content-Type": "application/json" }, noQueue: true });
  finished("Sauvegarde personnelle restaurée.");
}

const otherFormats = () => h("details", { class: "disclosure" }, h("summary", { text: "Autres formats" }),
  h("div", { class: "stack-s" },
    h("p", { class: "small muted", text: "Collection affichée seulement, sans couvertures ni mots de passe ni clés. Pour un usage technique ou une ancienne version ; la sauvegarde ci-dessus contient davantage." }),
    h("div", { class: "btn-row" },
      Button({ label: "Données personnelles (.json)", icon: "download", size: "small", onClick: (e) => guard(e.currentTarget, () => download("/api/backup/personal.json", "mangatrack-perso.json")) }),
      Button({ label: "Base complète (.db)", icon: "download", size: "small", onClick: (e) => guard(e.currentTarget, () => download("/api/backup/full.sqlite", "mangatrack.db")) }))));

/** Demande la phrase jusqu'à la bonne, ou l'abandon. → aperçu, ou null. */
async function unlock(id) {
  const phrase = input({ name: "phrase", type: "password", autocomplete: "off", maxlength: "500", required: true });
  const value = await Modal({
    title: "Sauvegarde chiffrée",
    content: h("div", { class: "stack" }, Field({ label: "Phrase secrète", control: phrase, help: "Celle choisie au moment de la sauvegarde. La vérification prend quelques secondes." })),
    actions: [{ label: "Annuler", variant: "ghost", value: null }, { label: "Ouvrir", variant: "primary", onClick: async (e, modal) => {
      if (!phrase.reportValidity()) return;
      const found = await guard(e.currentTarget, () => send(`/api/coffre/depot/${id}/ouvrir`, "POST", { phrase: phrase.value }, { noQueue: true }));
      if (found) modal.close(found);
    } }],
  }).closed;
  return value?.id ? value : null;
}

const quantities = (c) => [plural(c.volumes, "tome"), plural(c.read, "tome lu", "tomes lus"), plural(c.copies, "exemplaire"), plural(c.purchases, "achat"), c.covers ? plural(c.covers, "couverture") : null].filter(Boolean).join(" · ");

/** Aperçu, choix de ce qui sera remplacé, puis restauration. → vrai si elle a eu lieu. */
async function chooseTarget(found, state) {
  const whole = found.scope !== "collection" && state.admin;
  const here = currentCollection()?.name || "la collection affichée";
  let all = whole;
  const source = select({ name: "source", value: found.collections[0].id }, found.collections.map((c) => [c.id, c.name]));
  const one = h("div", { hidden: all || found.collections.length < 2 }, Field({ label: "Collection à reprendre", control: source }));
  const effect = h("p");
  const describe = () => {
    one.hidden = all || found.collections.length < 2;
    effect.textContent = all ? `${found.missing.length ? "Toutes les autres" : "Toutes les"} collections de ce ${isApp ? "téléphone" : "serveur"} seront remplacées par ce contenu.` : `« ${here} » sera remplacée. Vos autres collections ne changent pas.`;
  };
  describe();
  const rights = found.accounts ? h("div", { class: "stack-s", hidden: !all },
    h("p", { class: "small", text: "Les comptes actuels gardent leur mot de passe, leur rôle et leurs partages d'aujourd'hui : un accès retiré depuis la sauvegarde n'est pas rendu." }),
    found.accounts.disabled.length ? Notice({ tone: "warn", text: `Reviendront désactivés, à réactiver avec un nouveau mot de passe : ${found.accounts.disabled.join(", ")}.` }) : null,
    found.accounts.removed.length ? Notice({ tone: "warn", text: `Absents de la sauvegarde, ces comptes disparaîtront : ${found.accounts.removed.join(", ")}.` }) : null) : null;
  const done = await Modal({
    title: found.missing.length ? "Sauvegarde partielle" : "Contenu de la sauvegarde",
    content: h("div", { class: "stack" },
      found.missing.length ? Notice({ tone: "warn", text: `Cette sauvegarde n'est pas complète : ${named(found.missing.map((c) => c.name))} n'y figure pas (illisible ce jour-là). Si elle existe ici, elle restera telle quelle.` }) : null,
      h("p", { class: "small muted", text: found.created_at ? `Faite le ${dateTime(found.created_at)} · version ${found.app_version}` : "Base d'une version précédente, sans couvertures" }),
      h("ul", { class: "list" }, found.collections.map((c) => h("li", { class: "list-row" }, h("span", { class: "list-row-main" }, h("span", { text: c.name }), h("small", { text: quantities(c) }))))),
      whole ? Segmented({ label: "Remplacer", value: "all", options: [{ value: "all", label: "Tout remplacer" }, { value: "one", label: "Une seule collection" }], onChange: (v) => { all = v === "all"; describe(); if (rights) rights.hidden = !all; } }) : null,
      one, effect, rights,
      isApp ? h("p", { class: "small muted", text: "Une association à votre serveur personnel n'est pas restaurée : refaites-la ensuite." }) : null),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Restaurer", variant: "danger", icon: "upload", onClick: async (e, modal) => {
      const ok = await guard(e.currentTarget, () => send(`/api/coffre/depot/${found.id}/restaurer`, "POST", { whole: all, source: all ? null : source.value }, { noQueue: true }));
      if (ok) modal.close(true);
    } }],
  }).closed;
  if (done === true) finished("Sauvegarde restaurée.");
  return done === true;
}

/** Toutes les données ont pu changer, session comprise : la page repart de zéro. */
function finished(message) {
  toast(message, { tone: "success" });
  setTimeout(() => location.reload(), 1200);
}

// ------------------------------------------------------------------ synchroniser
function syncCard() {
  return card("Synchroniser", "Ce n'est pas une sauvegarde : une synchronisation recopie aussi les suppressions et les erreurs. Gardez les deux.",
    h("ul", { class: "list" },
      h("li", { class: "list-row" },
        h("span", { class: "list-row-main" }, h("span", { text: "Avec votre serveur personnel" }), h("small", { text: "Facultatif. Le téléphone et le serveur restent identiques." })),
        Button({ label: "Ouvrir", size: "small", href: "#/parametres/synchro" })),
      h("li", { class: "list-row" },
        h("span", { class: "list-row-main" }, h("span", { text: "Synchroniser avec MangaTrack" }), h("small", { text: "Service en ligne prévu. Rien n'est envoyé." })),
        Tag("Bientôt disponible", { tone: "unreleased", icon: "info" }),
        Button({ label: "Activer", size: "small", attrs: { disabled: !cloud.available, "aria-label": "Activer Synchroniser avec MangaTrack" }, onClick: () => cloud.connect() }))));
}

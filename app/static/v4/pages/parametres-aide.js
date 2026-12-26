/* Paramètres › Aide et diagnostic (audit 2026-12, lot 4) : signaler un problème (ticket GitHub
   direct avec un jeton, sinon lien prérempli), diagnostic technique téléchargeable (.zip, liste
   blanche, aperçu avant téléchargement), mises à jour, installation sur le téléphone, et les
   informations techniques (système, journal) repliées.
   Routes : GET|POST /api/reports, POST /api/reports/{id}/github, POST /api/diagnostics/preview,
   POST /api/diagnostics.zip, GET /api/system/update, GET /api/system/schema, GET /api/status. */

import * as store from "../core/store.js";
import * as offline from "../core/offline.js";
import { download, get, send } from "../core/api.js";
import { appInfo, changeServer, isApp, updateApp } from "../core/android.js";
import { href } from "../core/router.js";
import {
  Button, Check, EmptyState, Field, Modal, Notice, Segmented, Switch, Tag, confirmDialog, guard, h, input, textarea, toast,
} from "../core/ui.js";
import { dateTime, num, plural } from "../core/format.js";
import { clientContext } from "../core/diagnostics.js";
import { card, form, submit } from "./parametres-common.js";

// ------------------------------------------------------------------ signaler un problème
const REPORT_KINDS = { bug: "Bug", idee: "Idée" };
const MAILTO_MAX = 1800;   // au-delà, certains logiciels de messagerie tronquent le lien mailto
const ISSUE_MAX = 6000;    // longueur raisonnable d'une adresse de ticket GitHub prérempli

function reportText(r) {
  const parts = [`[${REPORT_KINDS[r.kind] || r.kind}] ${r.title}`, ""];
  if (r.description) parts.push(r.description, "");
  if (r.steps) parts.push("Étapes pour reproduire :", r.steps, "");
  if (r.expected) parts.push("Résultat attendu :", r.expected, "");
  if (r.context) parts.push("Informations techniques :", JSON.stringify(r.context, null, 2));
  return parts.join("\n");
}
const shorten = (text, max) => (text.length > max ? `${text.slice(0, max)}\n\n(texte tronqué : rapport complet dans le fichier téléchargé)` : text);

function issueUrl(repo, r) {
  const body = shorten(reportText(r).split("\n").slice(2).join("\n"), ISSUE_MAX);
  const label = r.kind === "bug" ? "bug" : "enhancement";
  return `https://github.com/${repo}/issues/new?${new URLSearchParams({ title: r.title, body, labels: label })}`;
}
const mailtoUrl = (to, r) => `mailto:${encodeURIComponent(to || "")}?${new URLSearchParams({ subject: `MangaTrack : ${r.title}`, body: shorten(reportText(r), MAILTO_MAX) }).toString().replace(/\+/g, "%20")}`;

async function mailReports(button, data, ids, redraw) {
  const field = input({ name: "to", type: "email", value: data.mail_default_to || "", required: true, autocomplete: "email" });
  const choice = await Modal({ title: "Envoyer par e-mail", content: h("div", { class: "stack-s" },
    Field({ label: "Destinataire", control: field, help: "Le rapport est joint en fichier Markdown." })),
  actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Envoyer", variant: "primary", icon: "mail", value: true }] }).closed;
  const to = choice === true ? field.value.trim() : "";
  if (!to) return;
  await guard(button, () => send("/api/reports/mail", "POST", { to: [to], ids }), { success: `Envoyé à ${to}.` });
  redraw?.();
}

function ReportForm(data, redraw) {
  let kind = "bug";
  let preview = null;
  const title = input({ name: "title", required: true, minlength: "3", maxlength: "160", placeholder: "Ex. La recherche « Boruto tome 4 » ne trouve rien" });
  const description = textarea({ name: "description", rows: "4", maxlength: "8000", placeholder: "Ce qui se passe, ce que vous faisiez juste avant." });
  const steps = textarea({ name: "steps", rows: "3", maxlength: "4000", placeholder: "1. Ouvrir…\n2. Cliquer sur…" });
  const expected = textarea({ name: "expected", rows: "2", maxlength: "4000" });
  const bugOnly = h("div", { class: "form-grid" },
    Field({ label: "Étapes pour reproduire (facultatif)", control: steps }),
    Field({ label: "Ce que vous attendiez (facultatif)", control: expected }));
  let withContext = true;
  const previewBox = h("pre", { class: "release-notes report-context" });
  const details = h("details", { class: "disclosure" }, h("summary", { text: "Voir les informations jointes" }), previewBox);
  details.addEventListener("toggle", async () => {
    if (!details.open) return;
    preview = preview || await get("/api/reports/context").catch(() => null);
    previewBox.textContent = JSON.stringify({ server: preview, client: clientContext() }, null, 2);
  });
  const kindSwitch = Segmented({ label: "Type", value: kind, options: [{ value: "bug", label: "Un problème" }, { value: "idee", label: "Une idée" }],
    onChange: (v) => { kind = v; bugOnly.hidden = v !== "bug"; } });
  return card("Signaler un problème", data.github
    ? "Décrivez le problème ou l'idée : le rapport est gardé ici, puis « Créer le ticket » l'envoie directement sur GitHub."
    : "Décrivez le problème ou l'idée : le rapport est gardé ici, puis vous le téléchargez, l'envoyez par e-mail ou l'ouvrez en ticket GitHub.",
  form(async (_data, button, el) => {
    const ok = await guard(button, () => send("/api/reports", "POST", {
      kind, title: title.value.trim(), description: description.value.trim(),
      steps: kind === "bug" ? steps.value.trim() : "", expected: kind === "bug" ? expected.value.trim() : "",
      include_context: withContext, client: withContext ? clientContext() : null,
    }), { success: "Rapport enregistré : choisissez maintenant comment l'envoyer." });
    if (ok) { el.reset(); redraw(); }
  }, kindSwitch,
  Field({ label: "Titre", control: title }),
  Field({ label: "Description", control: description }),
  bugOnly,
  Check({ label: "Joindre les informations techniques (version, appareil, erreurs récentes ; ni mot de passe ni contenu de la collection)", checked: true, onChange: (v) => { withContext = v; details.hidden = !v; } }),
  details,
  h("div", { class: "form-actions" }, submit("Enregistrer le rapport"))));
}

/** Ticket GitHub : créé directement (jeton saisi), une seule fois ; sinon lien prérempli (compte GitHub requis). */
function issueButton(data, r, redraw) {
  if (r.issue_url) {
    return Button({ label: `Ticket n° ${r.issue_number ?? "?"}`, icon: "external", size: "small", href: r.issue_url, attrs: { target: "_blank", rel: "noopener noreferrer" } });
  }
  if (data.github) {
    return Button({ label: "Créer le ticket", icon: "upload", size: "small", variant: "primary", onClick: async (e) => {
      if (!await confirmDialog({ title: "Créer le ticket sur GitHub ?", text: `« ${r.title} » sera publié sur ${data.repo} (ticket public), sans votre adresse e-mail ni vos clés.`, confirmLabel: "Créer le ticket" })) return;
      const made = await guard(e.currentTarget, () => send(`/api/reports/${r.id}/github`, "POST", {}));
      if (made) { toast(`Ticket n° ${made.number} créé.`, { tone: "success" }); redraw(); }
    } });
  }
  return Button({ label: "Ticket GitHub", icon: "external", size: "small", href: issueUrl(data.repo, r), attrs: { target: "_blank", rel: "noopener noreferrer" } });
}

function ReportList(data, redraw) {
  const items = data.items || [];
  if (!items.length) return card("Mes rapports", null, h("p", { class: "small muted", text: "Aucun rapport pour l'instant." }));
  const open = items.filter((r) => r.status === "ouvert");
  const all = items.map((r) => r.id).join(",");
  const tools = h("div", { class: "btn-row" },
    Button({ label: "Tout télécharger", icon: "download", onClick: (e) => guard(e.currentTarget, () => download(`/api/reports/export.md?ids=${all}`, "mangatrack-rapports.md")) }),
    data.mail ? Button({ label: "Tout envoyer par e-mail", icon: "mail", onClick: (e) => mailReports(e.currentTarget, data, items.map((r) => r.id)) }) : null);
  const row = (r) => h("li", { class: "list-row report-row" },
    h("div", { class: "list-row-main" },
      h("div", { class: "row" }, h("strong", { text: r.title }), Tag(REPORT_KINDS[r.kind] || r.kind, { tone: r.kind === "bug" ? "missing" : "unreleased" }),
        r.status === "traite" ? Tag("Traité", { tone: "read", icon: "check" }) : null),
      h("small", { text: `N° ${r.id} · ${dateTime(r.created_at)}${r.context ? " · infos techniques jointes" : ""}` })),
    h("div", { class: "btn-row" },
      issueButton(data, r, redraw),
      Button({ label: "Télécharger", icon: "download", size: "small", onClick: (e) => guard(e.currentTarget, () => download(`/api/reports/export.md?ids=${r.id}`, `mangatrack-rapport-${r.id}.md`)) }),
      data.mail
        ? Button({ label: "E-mail", icon: "mail", size: "small", onClick: (e) => mailReports(e.currentTarget, data, [r.id]) })
        : Button({ label: "E-mail", icon: "mail", size: "small", href: mailtoUrl(data.mail_default_to, r) }),
      Button({ label: r.status === "traite" ? "Rouvrir" : "Marquer traité", variant: "ghost", size: "small",
        onClick: (e) => guard(e.currentTarget, async () => { await send(`/api/reports/${r.id}`, "PATCH", { status: r.status === "traite" ? "ouvert" : "traite" }); redraw(); }) }),
      Button({ label: `Supprimer le rapport ${r.id}`, icon: "trash", variant: "ghost", size: "small", iconOnly: true,
        onClick: async (e) => {
          if (!await confirmDialog({ title: "Supprimer ce rapport ?", text: `« ${r.title} » sera effacé.`, confirmLabel: "Supprimer", danger: true })) return;
          await guard(e.currentTarget, () => send(`/api/reports/${r.id}`, "DELETE"));
          redraw();
        } })));
  const hint = data.github
    ? "« Créer le ticket » publie le rapport sur GitHub avec votre jeton, une seule fois par rapport."
    : h("span", {}, "Ticket GitHub : ouvre un ticket prérempli (compte GitHub requis). Pour le créer directement, ajoutez un jeton dans ",
      h("a", { href: href("/parametres", "connecteurs"), text: "Services connectés" }), ".");
  return h("section", { class: "card stack" },
    h("div", { class: "stack-s" }, h("h3", { text: `Mes rapports (${open.length} ouvert${open.length > 1 ? "s" : ""} sur ${items.length})` }),
      h("p", { class: "muted small" }, hint)),
    tools, h("ul", { class: "list" }, items.map(row)));
}

// ------------------------------------------------------------------ diagnostic technique (.zip)
function DiagnosticCard() {
  const box = h("div", { class: "stack-s" });
  const files = h("div", { class: "stack-s" });
  const showPreview = Button({ label: "Voir le contenu", icon: "list", onClick: (e) => guard(e.currentTarget, async () => {
    const r = await send("/api/diagnostics/preview", "POST", { client: clientContext() });
    files.replaceChildren(...Object.entries(r.files).map(([name, text]) => h("details", { class: "disclosure" },
      h("summary", { text: `${name} (${num(text.length)} caractères)` }), h("pre", { class: "release-notes report-context", text }))));
  }) });
  box.append(h("div", { class: "btn-row" },
    Button({ label: "Télécharger le diagnostic (.zip)", icon: "download", variant: "primary",
      onClick: (e) => guard(e.currentTarget, () => download("/api/diagnostics.zip", "mangatrack-diagnostic.zip", { method: "POST", body: { client: clientContext() } }), { success: "Diagnostic téléchargé." }) }),
    showPreview), files);
  return card("Diagnostic technique", "Un fichier .zip à partager pour analyser un problème : version, schéma, nombre de lignes par table, santé des connecteurs, dernières tâches, navigateur et derniers messages de l'application. Ni données de collection, ni pseudo, ni e-mail, ni clé : tout texte libre est expurgé. « Voir le contenu » montre exactement ce qui est dans le fichier.", box);
}

// ------------------------------------------------------------------ mises à jour, téléphone
const MOBILE_DOC = "https://github.com/Damsensei/MangaTrack/blob/main/docs/MOBILE.md";

function relativeDate(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "" : `le ${d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}`;
}

function updateCard(state, redraw) {
  const latest = state.latest;
  const intro = `Version installée : ${state.current}. MangaTrack consulte les versions publiées sur GitHub (${state.repo}) ; rien n'est téléchargé ni installé automatiquement.`;
  const check = Button({ label: "Vérifier maintenant", icon: "refresh", onClick: (e) => guard(e.currentTarget, async () => {
    const r = await send("/api/system/update/check", "POST", {});
    toast(r.update_available ? `Nouvelle version disponible : ${r.latest.version}.` : r.error ? `Vérification impossible : ${r.error}.` : "MangaTrack est à jour.", { tone: r.update_available ? "success" : "info" });
    redraw();
  }) });
  const toggle = Switch({ label: "Vérifier automatiquement (une fois par jour)", checked: state.enabled, onChange: async (on) => {
    await send("/api/connectors/github", "PUT", { enabled: on }).catch((e) => toast(e.message, { tone: "error" }));
    redraw();
  } });
  let status;
  if (!state.enabled) status = h("p", { class: "small muted", text: "Vérification désactivée : activez-la pour être prévenu des nouvelles versions." });
  else if (state.update_available) {
    status = h("div", { class: "stack-s" },
      Notice({ tone: "ok", text: `Nouvelle version disponible : ${latest.name || latest.version}${latest.published_at ? `, publiée ${relativeDate(latest.published_at)}` : ""}.` }),
      latest.notes ? h("details", { class: "disclosure" }, h("summary", { text: "Notes de version" }), h("pre", { class: "release-notes", text: latest.notes })) : null,
      h("p", { class: "small", text: "Pour l'installer : mettez à jour le déploiement (docker compose pull puis up -d, ou la tâche Semaphore), puis rechargez cette page." }),
      h("div", { class: "btn-row" }, latest.url ? Button({ label: "Voir sur GitHub", icon: "external", href: latest.url, attrs: { target: "_blank", rel: "noopener noreferrer" } }) : null));
  } else {
    status = h("div", { class: "row" },
      Tag(latest ? "À jour" : "Aucune version publiée", { tone: latest ? "read" : "unreleased", icon: latest ? "check" : "info" }),
      h("span", { class: "small muted", text: [state.checked_at ? `Vérifié ${relativeDate(state.checked_at)}` : null, state.error ? `dernière erreur : ${state.error}` : null].filter(Boolean).join(" · ") }));
  }
  return card("Mises à jour", intro, toggle, status, h("div", { class: "btn-row" }, state.enabled ? check : null,
    Button({ label: "Toutes les versions", icon: "external", variant: "ghost", href: state.releases_url, attrs: { target: "_blank", rel: "noopener noreferrer" } })));
}

/** Dans l'application Android : version, mise à jour depuis ce serveur, changement de serveur. */
function androidAppCard(app, apk) {
  const newer = apk && apk.code > app.code;
  return card("Application Android", `Version ${app.version}, connectée à ${location.origin}. L'interface vient de votre serveur : elle se met à jour avec lui.`,
    newer ? Notice({ tone: "ok", text: `Version ${apk.version} disponible sur votre serveur.` }) : null,
    h("div", { class: "btn-row" },
      newer ? Button({ label: "Mettre à jour l'application", icon: "download", variant: "primary", onClick: (e) => guard(e.currentTarget, updateApp) }) : null,
      Button({ label: "Changer de serveur", icon: "settings", onClick: () => changeServer() })));
}

/** Installation sur le téléphone ; la feuille de route mobile est réduite à un lien (R18). */
function installCard(apk) {
  const prompt = offline.getInstallPrompt();
  const android = /android/i.test(navigator.userAgent);
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const steps = h("ul", { class: "small install-steps" },
    apk ? h("li", { class: ios ? "" : "is-current" }, h("strong", { text: "Android : " }), `téléchargez l'application (version ${apk.version}, ${num(Math.max(1, Math.round(apk.size / 1024)))} Ko), ouvrez le fichier, puis saisissez l'adresse ci-dessous. C'est le seul réglage.`) : null,
    h("li", { class: ios ? "is-current" : "" }, h("strong", { text: "iPhone / iPad (Safari) : " }), "bouton Partager, puis « Sur l'écran d'accueil »."),
    h("li", {}, h("strong", { text: "Adresse à saisir : " }), h("code", { text: location.origin })));
  return card("Sur votre téléphone", "La même interface en plein écran ; la dernière copie de votre collection reste consultable sans réseau.",
    offline.isInstalled() ? Tag("Installée sur cet appareil", { tone: "read", icon: "check" }) : null,
    steps,
    h("div", { class: "btn-row" },
      apk ? Button({ label: "Télécharger pour Android", icon: "download", variant: "primary", href: apk.url, attrs: { download: "MangaTrack.apk" } }) : null,
      apk && android ? Button({ label: "Ouvrir avec cette adresse", icon: "external", href: `mangatrack://connexion?url=${encodeURIComponent(location.origin)}` }) : null,
      prompt ? Button({ label: "Installer la version web", icon: "download", variant: "ghost", onClick: async () => { prompt.prompt(); await prompt.userChoice.catch(() => {}); } }) : null),
    h("p", { class: "muted small" }, "Certificat, mises à jour, hors ligne : ",
      h("a", { href: MOBILE_DOC, target: "_blank", rel: "noopener noreferrer", text: "guide du téléphone" }), "."));
}

// ------------------------------------------------------------------ informations techniques (repliées)
async function technicalCard() {
  const [status, schema] = await Promise.all([store.loadStatus({ force: true }).catch(() => ({})), get("/api/system/schema").catch(() => null)]);
  const version = document.querySelector('meta[name="app-version"]')?.content || "?";
  const sync = status.sync || {};
  const totals = store.data()?.stats?.totals || {};
  const log = status.log || [];
  const system = h("details", { class: "disclosure" }, h("summary", { text: "Système" }),
    h("dl", { class: "kv" },
      h("dt", { text: "Version" }), h("dd", { class: "num", text: version }),
      h("dt", { text: "Schéma de base" }), h("dd", { text: schema ? `v${schema.version}${schema.version === schema.latest ? " (à jour)" : ` — dernière v${schema.latest}`}` : "—" }),
      h("dt", { text: "Données" }), h("dd", { text: `${plural(totals.series || 0, "série")} · ${plural(totals.volumes || 0, "tome")} possédés · ${plural(totals.local_changes || 0, "saisie locale", "saisies locales")}` }),
      h("dt", { text: "Synchronisation" }), h("dd", { text: sync.running ? `En cours : ${sync.step || ""} ${sync.done}/${sync.total}` : sync.finished_at ? `Terminée le ${dateTime(sync.finished_at)}${sync.error ? ` — erreur : ${sync.error}` : ""}` : "Aucune" }),
      h("dt", { text: "Copie hors ligne" }), h("dd", { text: store.isOffline() ? `Utilisée (du ${dateTime(store.snapshotAt())})` : "Disponible sur cet appareil" })),
    schema?.inventory ? h("details", { class: "disclosure" }, h("summary", { text: "Inventaire des tables" }),
      h("div", { class: "table-wrap" }, h("table", { class: "table" }, h("thead", {}, h("tr", {}, h("th", { text: "Table" }), h("th", { class: "num", text: "Lignes" }))),
        h("tbody", {}, Object.entries(schema.inventory).map(([k, n]) => h("tr", {}, h("td", {}, h("code", { text: k })), h("td", { class: "num", text: num(n) }))))))) : null);
  const journal = h("details", { class: "disclosure" }, h("summary", { text: "Journal des tâches (10 dernières)" }),
    log.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
      h("thead", {}, h("tr", {}, ["Date", "Type", "Résultat", "Détail"].map((t) => h("th", { text: t })))),
      h("tbody", {}, log.map((l) => h("tr", {},
        h("td", { class: "nowrap", text: dateTime(l.started_at) }), h("td", { text: l.mode || "" }),
        h("td", {}, Tag(l.status || "?", { tone: l.status === "ok" ? "read" : l.status === "erreur" ? "missing" : "loan", icon: l.status === "ok" ? "check" : "alert" })),
        h("td", { text: l.detail || "" }))))))
      : EmptyState({ icon: "terminal", title: "Journal vide", text: "Aucune tâche n'a encore été exécutée." }));
  return card("Informations techniques", "Pour comprendre un problème : elles sont aussi dans le diagnostic téléchargeable.", system, journal);
}

export async function renderHelp(redraw) {
  const [reports, update, mobile, app, technical] = await Promise.all([
    get("/api/reports"), get("/api/system/update").catch(() => null),
    get("/api/mobile").catch(() => null), isApp ? appInfo() : null, technicalCard(),
  ]);
  return [
    ReportForm(reports, redraw), ReportList(reports, redraw), DiagnosticCard(),
    update ? updateCard(update, redraw) : Notice({ tone: "warn", text: "État des mises à jour indisponible (serveur injoignable)." }),
    app ? androidAppCard(app, mobile?.apk) : installCard(mobile?.apk), technical,
  ];
}

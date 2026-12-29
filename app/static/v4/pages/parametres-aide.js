/* Paramètres › Aide et diagnostic (audit 2026-12, lot 4) : signaler un problème (ticket GitHub
   direct avec un jeton, sinon lien prérempli), diagnostic technique téléchargeable (.zip, liste
   blanche, aperçu avant téléchargement), mises à jour, et les
   informations techniques (système, journal) repliées.
   Routes : GET|POST /api/reports, POST /api/reports/{id}/github, POST /api/diagnostics/preview,
   POST /api/diagnostics.zip, /api/versions/application, GET /api/system/update, GET /api/system/schema, GET /api/status. */

import * as store from "../core/store.js";
import { download, get, send } from "../core/api.js";
import { isApp, updates } from "../core/android.js";
import { isReadOnly } from "../core/collections.js";
import {
  Button, Check, EmptyState, Field, Meter, Modal, Notice, Segmented, Switch, Tag, confirmDialog, guard, h, input, textarea, toast,
} from "../core/ui.js";
import { bytes, dateTime, num, plural } from "../core/format.js";
import { clientContext } from "../core/diagnostics.js";
import { card, form, submit } from "./parametres-common.js";
import { servicesCard } from "./parametres-services.js";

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
    return Button({ write: true, label: "Créer le ticket", icon: "upload", size: "small", variant: "primary", onClick: async (e) => {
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
    data.mail ? Button({ write: true, label: "Tout envoyer par e-mail", icon: "mail", onClick: (e) => mailReports(e.currentTarget, data, items.map((r) => r.id)) }) : null);
  const row = (r) => h("li", { class: "list-row report-row" },
    h("div", { class: "list-row-main" },
      h("div", { class: "row" }, h("strong", { text: r.title }), Tag(REPORT_KINDS[r.kind] || r.kind, { tone: r.kind === "bug" ? "missing" : "unreleased" }),
        r.status === "traite" ? Tag("Traité", { tone: "read", icon: "check" }) : null),
      h("small", { text: `N° ${r.id} · ${dateTime(r.created_at)}${r.context ? " · infos techniques jointes" : ""}` })),
    h("div", { class: "btn-row" },
      issueButton(data, r, redraw),
      Button({ label: "Télécharger", icon: "download", size: "small", onClick: (e) => guard(e.currentTarget, () => download(`/api/reports/export.md?ids=${r.id}`, `mangatrack-rapport-${r.id}.md`)) }),
      data.mail
        ? Button({ write: true, label: "E-mail", icon: "mail", size: "small", onClick: (e) => mailReports(e.currentTarget, data, [r.id]) })
        : Button({ label: "E-mail", icon: "mail", size: "small", href: mailtoUrl(data.mail_default_to, r) }),
      Button({ write: true, label: r.status === "traite" ? "Rouvrir" : "Marquer traité", variant: "ghost", size: "small",
        onClick: (e) => guard(e.currentTarget, async () => { await send(`/api/reports/${r.id}`, "PATCH", { status: r.status === "traite" ? "ouvert" : "traite" }); redraw(); }) }),
      Button({ write: true, label: `Supprimer le rapport ${r.id}`, icon: "trash", variant: "ghost", size: "small", iconOnly: true,
        onClick: async (e) => {
          if (!await confirmDialog({ title: "Supprimer ce rapport ?", text: `« ${r.title} » sera effacé.`, confirmLabel: "Supprimer", danger: true })) return;
          await guard(e.currentTarget, () => send(`/api/reports/${r.id}`, "DELETE"));
          redraw();
        } })));
  const hint = data.github
    ? "« Créer le ticket » publie le rapport sur GitHub avec votre jeton, une seule fois par rapport."
    : h("span", {}, "Ticket GitHub : ouvre un ticket prérempli (compte GitHub requis). Pour le créer directement, ajoutez un jeton dans « Tickets GitHub directs », plus bas.");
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

// ------------------------------------------------------------------ mises à jour

function relativeDate(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "" : `le ${d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}`;
}

function updateCard(state, redraw) {
  const latest = state.latest;
  const intro = `Version installée : ${state.current}. MangaTrack consulte les versions publiées sur GitHub (${state.repo}) ; le serveur n'est jamais mis à jour automatiquement.`;
  const check = Button({ write: true, label: "Vérifier maintenant", icon: "refresh", onClick: (e) => guard(e.currentTarget, async () => {
    const r = await send("/api/system/update/check", "POST", {});
    toast(r.update_available ? `Nouvelle version disponible : ${r.latest.version}.` : r.error ? `Vérification impossible : ${r.error}.` : "MangaTrack est à jour.", { tone: r.update_available ? "success" : "info" });
    redraw();
  }) });
  const toggle = Switch({ label: "Vérifier automatiquement (une fois par jour)", checked: state.enabled, onChange: async (on) => {
    await send("/api/connectors/github", "PUT", { enabled: on }).catch((e) => toast(e.message, { tone: "error" }));
    redraw();
  } });
  toggle.dataset.write = "";
  let status;
  if (!state.enabled) status = h("p", { class: "small muted", text: "Vérification désactivée : activez-la pour être prévenu des nouvelles versions." });
  else if (state.update_available) {
    status = h("div", { class: "stack-s" },
      Notice({ tone: "ok", text: `Nouvelle version disponible : ${latest.name || latest.version}${latest.published_at ? `, publiée ${relativeDate(latest.published_at)}` : ""}.` }),
      latest.notes ? h("details", { class: "disclosure" }, h("summary", { text: "Notes de version" }), h("pre", { class: "release-notes", text: latest.notes })) : null,
      h("p", { class: "small", text: "Pour l'installer : sur le serveur, git pull, docker compose up -d --build, puis docker compose restart proxy (ou la tâche Semaphore), puis rechargez cette page." }),
      h("div", { class: "btn-row" }, latest.url ? Button({ label: "Voir sur GitHub", icon: "external", href: latest.url, attrs: { target: "_blank", rel: "noopener noreferrer" } }) : null));
  } else {
    status = h("div", { class: "row" },
      Tag(latest ? "À jour" : "Aucune version publiée", { tone: latest ? "read" : "unreleased", icon: latest ? "check" : "info" }),
      h("span", { class: "small muted", text: [state.checked_at ? `Vérifié ${relativeDate(state.checked_at)}` : null, state.error ? `dernière erreur : ${state.error}` : null].filter(Boolean).join(" · ") }));
  }
  return card("Mises à jour", intro, toggle, status, h("div", { class: "btn-row" }, state.enabled ? check : null,
    Button({ label: "Toutes les versions", icon: "external", variant: "ghost", href: state.releases_url, attrs: { target: "_blank", rel: "noopener noreferrer" } })));
}

// Application Android : /api/versions/application (app/releases.py). Même carte dans l'application, où elle met à jour
// ce téléphone, et sur un serveur, où elle met à jour le fichier qu'il propose aux téléphones.
const APP = "/api/versions/application";

async function appCard(redraw) {
  const [state, phone] = await Promise.all([get(APP, { noQueue: true }).catch(() => null), isApp ? updates.state() : null]);
  if (!state || (!isApp && !state.admin)) return null;
  const { latest, ready, progress } = state;
  const act = (path, body = {}) => send(`${APP}${path}`, path ? "POST" : "PUT", body, { noQueue: true });
  const set = async (values) => {
    await guard(null, async () => { await act("", values); if (isApp) await updates.plan(); });
    redraw();
  };
  const check = (e) => guard(e.currentTarget, async () => {
    const after = await act("/verifier");
    toast(after.error || (after.latest?.newer ? `Version ${after.latest.version} disponible.` : "Aucune version plus récente."), { tone: after.error ? "error" : "info" });
    redraw();
  });
  const fetchIt = async (e) => {
    const button = e.currentTarget;
    const network = isApp ? await updates.state() : null; // le réseau a pu changer depuis l'affichage
    if (network?.metered && state.wifi && !await confirmDialog({ title: "Télécharger sans Wi-Fi ?", text: `${bytes(latest.size)} sur votre forfait mobile.`, confirmLabel: "Télécharger" })) return;
    if (latest.problem && !await confirmDialog({ title: "Mettre à jour quand même ?", text: latest.problem, confirmLabel: "Télécharger" })) return;
    if (await guard(button, () => act("/telecharger", { force: Boolean(latest.problem) }))) redraw();
  };
  const install = (e) => guard(e.currentTarget, async () => {
    if (!phone.allowed) { await updates.allow(); return; }
    try { await updates.install(); } finally { setTimeout(redraw, 1500); }
  });

  const bar = h("div", { class: "stack-s", "aria-live": "polite" });
  if (progress.running) {
    const follow = (p) => {
      bar.replaceChildren(h("p", { class: "small", text: `Téléchargement : ${bytes(p.done)} sur ${bytes(p.total || latest?.size)}` }), Meter({ value: p.done, max: p.total || 1, label: "Téléchargement de l'application" }));
      setTimeout(async () => {
        if (!bar.isConnected) return;
        const next = await get(APP, { noQueue: true }).catch(() => null);
        if (next?.progress.running) follow(next.progress); else redraw();
      }, 1000);
    };
    follow(progress);
  }
  // Retour du réglage ou de la confirmation d'Android : l'état a changé pendant que la page n'avait plus la main.
  if (isApp) window.addEventListener("mt4:retour", () => setTimeout(() => { if (bar.isConnected) redraw(); }, 800), { once: true });
  const waiting = isApp ? ready : null;
  const offered = latest?.newer && !waiting;
  const served = state.served;
  return card("Application Android", isApp ? "Vos collections sont conservées. Android vérifie que la mise à jour vient du même éditeur et vous demande de confirmer."
    : "Fichier proposé aux téléphones par ce serveur. Chaque version est vérifiée (éditeur, empreinte, compatibilité) avant de remplacer la précédente.",
  phone?.installed ? Notice({ tone: "ok", text: `Version ${state.installed.version} installée.` }) : null,
  phone?.result && waiting ? Notice({ tone: "warn", text: phone.result }) : null,
  progress.error || state.error ? Notice({ tone: "warn", text: progress.error || state.error }) : null,
  latest?.problem && offered ? Notice({ tone: "warn", text: latest.problem }) : null,
  h("dl", { class: "kv" },
    h("dt", { text: isApp ? "Installée" : "Proposée" }), h("dd", { text: isApp ? `${state.installed.version} (${state.installed.code || "?"})` : served ? `${served.version} (${served.code}) · ${bytes(served.size)}` : "Aucune" }),
    h("dt", { text: "Dernière publiée" }), h("dd", {}, latest ? `${latest.version}${latest.published_at ? `, ${relativeDate(latest.published_at)}` : ""} · ${bytes(latest.size)}${latest.source === "serveur" ? " · depuis votre serveur" : ""} ` : "Pas encore cherchée ",
      latest ? (latest.newer ? Tag(waiting ? "Prête à installer" : "Nouvelle", { tone: "brand", icon: "download" }) : Tag("À jour", { tone: "read", icon: "check" })) : null),
    h("dt", { text: "Dernière vérification" }), h("dd", { text: state.checked_at ? dateTime(state.checked_at) : "Jamais" })),
  latest?.notes && latest.newer ? h("details", { class: "disclosure" }, h("summary", { text: "Notes de version" }), h("pre", { class: "release-notes", text: latest.notes })) : null,
  bar,
  waiting && !phone.allowed ? h("p", { class: "small", text: "Android doit d'abord autoriser MangaTrack à installer des applications : activez l'option, revenez ici, puis installez." }) : null,
  h("div", { class: "btn-row" },
    waiting ? Button({ label: phone.allowed ? `Installer la version ${waiting.version}` : "Ouvrir le réglage d'Android", icon: "download", variant: "primary", onClick: install }) : null,
    offered && !progress.running ? Button({ label: latest.started ? "Reprendre le téléchargement" : `Télécharger (${bytes(latest.size)})`, icon: "download", variant: "primary", onClick: fetchIt }) : null,
    Button({ label: "Vérifier maintenant", icon: "refresh", attrs: { disabled: progress.running }, onClick: check }),
    isApp && (waiting || offered) && !state.postponed ? Button({ label: "Plus tard", variant: "ghost", title: "Ne plus le rappeler pendant une semaine", onClick: () => set({ postpone: 7 }) }) : null),
  state.postponed ? h("p", { class: "small muted", text: "Rappel reporté d'une semaine." }) : null,
  isApp ? h("div", { class: "stack-s" },
    Switch({ label: "Vérifier automatiquement (une fois par jour)", checked: state.auto, onChange: (on) => set({ auto: on }) }),
    Switch({ label: "Télécharger automatiquement", checked: state.download, disabled: !state.auto, onChange: (on) => set({ download: on }) }),
    Switch({ label: "Seulement en Wi-Fi", checked: state.wifi, onChange: (on) => set({ wifi: on }) }),
    phone.silent ? Switch({ label: "Installer sans me demander, quand Android l'accepte", checked: state.install, disabled: !state.auto, onChange: (on) => set({ install: on }) }) : null)
    : h("p", { class: "small muted", text: state.auto ? "Vérifiée et téléchargée une fois par jour, comme les mises à jour ci-dessus." : "Vérification automatique coupée (réglage ci-dessus)." }));
}

// ------------------------------------------------------------------ guides et à propos
const REPO = "https://github.com/Damsensei/MangaTrack";
const DOCS = `${REPO}/blob/main/docs/`;
const GUIDES = [["Utiliser chaque écran", "utilisation.md"], ["Sur téléphone", "MOBILE.md"], ["Importer et exporter", "ECHANGES.md"], ["Sauvegarder", "SAUVEGARDES.md"],
  ["Collections et partage", "COLLECTIONS.md"], ["Dépannage du serveur", "installation.md#dépannage"]];

const guidesCard = () => card("Guides", "En ligne, sur GitHub.", h("div", { class: "btn-row" },
  GUIDES.map(([label, path]) => Button({ label, icon: "external", size: "small", href: encodeURI(DOCS + path), attrs: { target: "_blank", rel: "noopener noreferrer" } }))));

/** Sans droit d'écriture ici, aucun rapport ne peut être gardé : un ticket s'ouvre directement sur GitHub. */
const ticketCard = () => card("Signaler un problème", "Ouvre un ticket sur GitHub (compte GitHub requis, ticket public). Rien n'est joint automatiquement.",
  h("div", { class: "btn-row" }, Button({ label: "Ouvrir un ticket", icon: "external", href: `${REPO}/issues/new`, attrs: { target: "_blank", rel: "noopener noreferrer" } })));

// Aucune licence n'est encore choisie (docs/LICENCE-ETUDE.md) : ne rien annoncer ici tant que ce n'est pas décidé.
const aboutCard = () => card("À propos", `MangaTrack ${document.querySelector('meta[name="app-version"]')?.content || ""}, projet personnel non affilié aux sites et services qu'il peut lire.`,
  h("p", { class: "small", text: "Les informations et couvertures appartiennent à leurs sources." }),
  h("p", { class: "small muted", text: "Polices : DM Sans et Plus Jakarta Sans, sous licence SIL OFL 1.1." }));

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
      isApp ? null : h("dt", { text: "Copie hors ligne" }), isApp ? null : h("dd", { text: store.isOffline() ? `Utilisée (du ${dateTime(store.snapshotAt())})` : "Disponible sur cet appareil" })),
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
  // Rapports, diagnostic et mises à jour du serveur : propriétaire seulement. Les guides, eux, sont pour tout le monde.
  const reports = await get("/api/reports").catch((error) => { if (error.status === 403) return null; throw error; });
  if (!reports) {
    return [guidesCard(), ticketCard(), Notice({ text: "Diagnostic et mises à jour du serveur : réservés au propriétaire de la collection." }), await appCard(redraw), aboutCard()];
  }
  const [update, technical, app, github] = await Promise.all([
    isApp ? null : get("/api/system/update").catch(() => null), technicalCard(), appCard(redraw),
    // Sur un serveur, l'interrupteur de ce service est déjà celui de la carte « Mises à jour ».
    isReadOnly() ? null : servicesCard("Tickets GitHub directs", "Facultatif : avec un jeton, vos rapports deviennent des tickets en un clic.", ["github"], redraw, { toggle: isApp }),
  ]);
  return [
    isApp ? app : null,
    isApp ? null : update ? updateCard(update, redraw) : Notice({ tone: "warn", text: "État des mises à jour indisponible (serveur injoignable)." }),
    isApp ? null : app,
    guidesCard(), isReadOnly() ? ticketCard() : ReportForm(reports, redraw), ReportList(reports, redraw), github,
    DiagnosticCard(), technical, aboutCard(),
  ];
}

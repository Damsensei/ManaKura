/* Paramètres › Mises à jour : version du serveur, application Android, et ce dont on veut être prévenu.
   Le geste « Mettre à jour » lui-même est dans maj.js, partagé avec l'accueil.
   Routes : GET /api/system/update, POST /api/system/update/check, /api/versions/application. */

import { get, send } from "../core/api.js";
import { isApp, updates } from "../core/android.js";
import { isReadOnly } from "../core/collections.js";
import { Button, Meter, Notice, Switch, Tag, guard, h, toast } from "../core/ui.js";
import { bytes, dateTime } from "../core/format.js";
import { card, copyField } from "./parametres-common.js";
import { pendingUpdate, phoneState, serverNotices, updateNow } from "./maj.js";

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
  const tell = Switch({ label: "Me prévenir sur cet appareil quand une version est disponible", checked: state.enabled && serverNotices.on(), disabled: !state.enabled, onChange: (on) => serverNotices.set(on) });
  let status;
  if (!state.enabled) status = h("p", { class: "small muted", text: "Vérification désactivée : aucune nouvelle version ne sera signalée." });
  else if (state.update_available) {
    status = h("div", { class: "stack-s" },
      Notice({ tone: "ok", text: `Nouvelle version disponible : ${latest.name || latest.version}${latest.published_at ? `, publiée ${relativeDate(latest.published_at)}` : ""}.` }),
      latest.notes ? h("details", { class: "disclosure" }, h("summary", { text: "Notes de version" }), h("pre", { class: "release-notes", text: latest.notes })) : null,
      isReadOnly() ? h("p", { class: "small", text: "Seule la personne qui gère le serveur peut l'installer." }) : h("p", { class: "small", text: "Pour l'installer : lancez votre tâche de déploiement, ou cette commande dans le dossier de MangaTrack sur le serveur, puis rechargez cette page." }),
      isReadOnly() ? null : copyField("git pull && docker compose up -d --build && docker compose restart proxy", "Commande de mise à jour", "Commande copiée."),
      h("div", { class: "btn-row" }, latest.url ? Button({ label: "Voir sur GitHub", icon: "external", href: latest.url, attrs: { target: "_blank", rel: "noopener noreferrer" } }) : null));
  } else {
    status = h("div", { class: "row" },
      Tag(latest ? "À jour" : "Aucune version publiée", { tone: latest ? "read" : "unreleased", icon: latest ? "check" : "info" }),
      h("span", { class: "small muted", text: [state.checked_at ? `Vérifié ${relativeDate(state.checked_at)}` : null, state.error ? `dernière erreur : ${state.error}` : null].filter(Boolean).join(" · ") }));
  }
  return card("Serveur", intro, toggle, tell, status, h("div", { class: "btn-row" }, state.enabled ? check : null,
    Button({ label: "Toutes les versions", icon: "external", variant: "ghost", href: state.releases_url, attrs: { target: "_blank", rel: "noopener noreferrer" } })));
}

// Application Android : /api/versions/application (app/releases.py). Même carte dans l'application, où elle met à jour
// ce téléphone, et sur un serveur, où elle met à jour le fichier qu'il propose aux téléphones.
const APP = "/api/versions/application";

async function appCard(redraw) {
  const [state, phone] = await Promise.all([get(APP, { noQueue: true }).catch(() => null), isApp ? phoneState() : null]);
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
    if (await guard(e.currentTarget, () => act("/telecharger"))) redraw();
  };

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
  // Android peut refuser les notifications : le dire ici, sinon l'interrupteur promettrait ce qui n'arrivera pas.
  phone?.notify === false && state.auto && state.notify ? Notice({ tone: "warn", text: "Android bloque les notifications de MangaTrack : une nouvelle version ne sera annoncée que sur l'accueil." },
    h("div", { class: "btn-row" }, Button({ label: "Autoriser les notifications", icon: "bell", size: "small", onClick: () => updates.notify() }))) : null,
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
  h("div", { class: "btn-row" },
    // Téléphone : un seul bouton, qui enchaîne recherche, téléchargement et installation (pages/maj.js).
    isApp ? Button({ label: pendingUpdate(state) ? `Mettre à jour vers ${pendingUpdate(state).version}` : "Rechercher une mise à jour", icon: pendingUpdate(state) ? "download" : "refresh", variant: "primary",
      onClick: async () => { await updateNow(); redraw(); } }) : null,
    !isApp && offered && !progress.running ? Button({ label: latest.started ? "Reprendre le téléchargement" : `Télécharger (${bytes(latest.size)})`, icon: "download", variant: "primary", onClick: fetchIt }) : null,
    isApp ? null : Button({ label: "Vérifier maintenant", icon: "refresh", attrs: { disabled: progress.running }, onClick: check }),
    isApp && pendingUpdate(state) && !state.postponed ? Button({ label: "Plus tard", variant: "ghost", title: "Ne plus le rappeler pendant une semaine", onClick: () => set({ postpone: 7 }) }) : null),
  state.postponed ? h("p", { class: "small muted", text: "Rappel reporté d'une semaine." }) : null,
  isApp ? h("div", { class: "stack-s" },
    Switch({ label: "Vérifier automatiquement (une fois par jour)", checked: state.auto, onChange: (on) => set({ auto: on }) }),
    Switch({ label: "Me prévenir quand une version est disponible", checked: state.notify, disabled: !state.auto,
      onChange: async (on) => { await set({ notify: on }); if (on && phone.notify === false) await updates.notify(); } }),
    h("p", { class: "small muted", text: "Une notification, même application fermée, et une annonce sur l'accueil." }),
    Switch({ label: "Télécharger automatiquement", checked: state.download, disabled: !state.auto, onChange: (on) => set({ download: on }) }),
    Switch({ label: "Seulement en Wi-Fi", checked: state.wifi, onChange: (on) => set({ wifi: on }) }),
    phone.silent ? Switch({ label: "Installer sans me demander, quand Android l'accepte", checked: state.install, disabled: !state.auto, onChange: (on) => set({ install: on }) }) : null)
    : h("p", { class: "small muted", text: state.auto ? "Vérifiée et téléchargée une fois par jour, comme la version du serveur ci-dessus." : "Vérification automatique coupée (réglage ci-dessus)." }));
}

export async function renderUpdates(redraw) {
  const [server, app] = await Promise.all([isApp ? null : get("/api/system/update").catch(() => null), appCard(redraw)]);
  if (isApp) return [app || Notice({ tone: "warn", text: "État des mises à jour indisponible." })];
  return [server ? updateCard(server, redraw) : Notice({ tone: "warn", text: "État des mises à jour indisponible (serveur injoignable)." }), app];
}

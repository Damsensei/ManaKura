/* Paramètres › Mises à jour : dans l'application, sa propre version ; sur un site, celle du code déployé.
   Le geste « Mettre à jour » lui-même est dans maj.js, partagé avec l'accueil.
   Routes : GET /api/system/update, POST /api/system/update/check, /api/versions/application. */

import { get, send } from "../core/api.js";
import { isApp, updates } from "../core/android.js";
import { isReadOnly } from "../core/collections.js";
import { Button, Meter, Notice, Switch, Tag, guard, h, toast } from "../core/ui.js";
import { bytes, dateTime } from "../core/format.js";
import { card, copyField } from "./parametres-common.js";
import { isStale, pendingUpdate, phoneState, serverNotices, updateNow } from "./maj.js";

const APP = "/api/versions/application";

function relativeDate(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "" : `le ${d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}`;
}

/** Site : une seule carte, la version du code. L'application s'occupe d'elle-même ; seul son numéro est rappelé ici. */
function siteCard(state, app, redraw) {
  const latest = state.latest;
  const phone = app?.latest?.newer ? app.latest.version : app?.served?.version;
  const check = Button({ write: true, label: "Vérifier maintenant", icon: "refresh", variant: "primary", onClick: (e) => guard(e.currentTarget, async () => {
    const r = await send("/api/system/update/check", "POST", {});
    toast(r.update_available ? `Nouvelle version disponible : ${r.latest.version}.` : r.error ? `Vérification impossible : ${r.error}.` : "MangaTrack est à jour.", { tone: r.update_available ? "success" : "info" });
    redraw();
  }) });
  const toggle = Switch({ label: "Vérifier automatiquement (une fois par jour)", checked: state.enabled, onChange: async (on) => {
    await send("/api/connectors/github", "PUT", { enabled: on }).catch((e) => toast(e.message, { tone: "error" }));
    redraw();
  } });
  toggle.dataset.write = "";
  const published = latest ? `${latest.version}${latest.published_at ? `, ${relativeDate(latest.published_at)}` : ""} ` : state.enabled ? "Pas encore cherchée" : "Vérification désactivée";
  return card("Version du site", null,
    h("dl", { class: "kv" },
      h("dt", { text: "Installée" }), h("dd", { text: state.current }),
      h("dt", { text: "Dernière publiée" }), h("dd", {}, published, latest ? (state.update_available ? Tag("Nouvelle", { tone: "brand", icon: "download" }) : Tag("À jour", { tone: "read", icon: "check" })) : null),
      phone ? h("dt", { text: "Application Android" }) : null, phone ? h("dd", { text: phone }) : null,
      state.checked_at ? h("dt", { text: "Dernière vérification" }) : null, state.checked_at ? h("dd", { text: dateTime(state.checked_at) }) : null),
    state.enabled && state.error ? Notice({ tone: "warn", text: `Dernière vérification impossible : ${state.error}.` }) : null,
    state.enabled && state.update_available ? h("div", { class: "stack-s" },
      latest.notes ? h("details", { class: "disclosure" }, h("summary", { text: "Notes de version" }), h("pre", { class: "release-notes", text: latest.notes })) : null,
      h("p", { class: "small", text: isReadOnly() ? "Seule la personne qui gère le serveur peut l'installer." : "Pour l'installer : votre tâche de déploiement, ou cette commande dans le dossier de MangaTrack sur le serveur." }),
      isReadOnly() ? null : copyField("git pull && docker compose up -d --build && docker compose restart proxy", "Commande de mise à jour", "Commande copiée.")) : null,
    h("div", { class: "btn-row" }, state.enabled ? check : null,
      Button({ label: "Toutes les versions", icon: "external", variant: "ghost", href: state.releases_url, attrs: { target: "_blank", rel: "noopener noreferrer" } })),
    toggle, Switch({ label: "Me prévenir sur cet appareil", checked: state.enabled && serverNotices.on(), disabled: !state.enabled, onChange: (on) => serverNotices.set(on) }));
}

// Application Android : /api/versions/application (app/releases.py).

async function appCard(redraw) {
  let [state, phone] = await Promise.all([get(APP, { noQueue: true }).catch(() => null), phoneState()]);
  if (!state) return null;
  if (isStale(state, phone)) state = await send(`${APP}/verifier`, "POST", {}, { noQueue: true }).catch(() => state);
  const { latest, ready, progress } = state;
  const act = (path, body = {}) => send(`${APP}${path}`, path ? "POST" : "PUT", body, { noQueue: true });
  const set = async (values) => {
    await guard(null, async () => { await act("", values); await updates.plan(); });
    redraw();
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
  window.addEventListener("mt4:retour", () => setTimeout(() => { if (bar.isConnected) redraw(); }, 800), { once: true });
  const offered = latest?.newer && !ready;
  return card("Application Android", "Vos collections sont conservées. Android vérifie que la mise à jour vient du même éditeur et vous demande de confirmer.",
  // Android peut refuser les notifications : le dire ici, sinon l'interrupteur promettrait ce qui n'arrivera pas.
  phone?.notify === false && state.auto && state.notify ? Notice({ tone: "warn", text: "Android bloque les notifications de MangaTrack : une nouvelle version ne sera annoncée que sur l'accueil." },
    h("div", { class: "btn-row" }, Button({ label: "Autoriser les notifications", icon: "bell", size: "small", onClick: () => updates.notify() }))) : null,
  phone?.result && ready ? Notice({ tone: "warn", text: phone.result }) : null,
  progress.error || state.error ? Notice({ tone: "warn", text: progress.error || state.error }) : null,
  latest?.problem && offered ? Notice({ tone: "warn", text: latest.problem }) : null,
  h("dl", { class: "kv" },
    h("dt", { text: "Installée" }), h("dd", { text: `${state.installed.version} (${state.installed.code || "?"})` }),
    h("dt", { text: "Dernière publiée" }), h("dd", {}, latest ? `${latest.version}${latest.published_at ? `, ${relativeDate(latest.published_at)}` : ""} · ${bytes(latest.size)}${latest.source === "serveur" ? " · depuis votre serveur" : ""} ` : "Pas encore cherchée ",
      latest ? (latest.newer ? Tag(ready ? "Prête à installer" : "Nouvelle", { tone: "brand", icon: "download" }) : Tag("À jour", { tone: "read", icon: "check" })) : null),
    h("dt", { text: "Dernière vérification" }), h("dd", { text: state.checked_at ? dateTime(state.checked_at) : "Jamais" })),
  latest?.notes && latest.newer ? h("details", { class: "disclosure" }, h("summary", { text: "Notes de version" }), h("pre", { class: "release-notes", text: latest.notes })) : null,
  bar,
  h("div", { class: "btn-row" },
    // Téléphone : un seul bouton, qui enchaîne recherche, téléchargement et installation (pages/maj.js).
    Button({ label: pendingUpdate(state) ? `Mettre à jour vers ${pendingUpdate(state).version}` : "Rechercher une mise à jour", icon: pendingUpdate(state) ? "download" : "refresh", variant: "primary",
      onClick: async () => { await updateNow(); redraw(); } }),
    pendingUpdate(state) && !state.postponed ? Button({ label: "Plus tard", variant: "ghost", title: "Ne plus le rappeler pendant une semaine", onClick: () => set({ postpone: 7 }) }) : null),
  state.postponed ? h("p", { class: "small muted", text: "Rappel reporté d'une semaine." }) : null,
  h("div", { class: "stack-s" },
    Switch({ label: "Vérifier automatiquement", checked: state.auto, onChange: (on) => set({ auto: on }) }),
    Switch({ label: "Me prévenir quand une version est disponible", checked: state.notify, disabled: !state.auto,
      onChange: async (on) => { await set({ notify: on }); if (on && phone.notify === false) await updates.notify(); } }),
    h("p", { class: "small muted", text: "Une notification, même application fermée, et une annonce sur l'accueil." }),
    Switch({ label: "Télécharger automatiquement", checked: state.download, disabled: !state.auto, onChange: (on) => set({ download: on }) }),
    Switch({ label: "Seulement en Wi-Fi", checked: state.wifi, onChange: (on) => set({ wifi: on }) }),
    phone.silent ? Switch({ label: "Installer sans me demander, quand Android l'accepte", checked: state.install, disabled: !state.auto, onChange: (on) => set({ install: on }) }) : null));
}

export async function renderUpdates(redraw) {
  if (isApp) return [await appCard(redraw) || Notice({ tone: "warn", text: "État des mises à jour indisponible." })];
  const [site, app] = await Promise.all([get("/api/system/update").catch(() => null), get(APP, { noQueue: true }).catch(() => null)]);
  return [site ? siteCard(site, app, redraw) : Notice({ tone: "warn", text: "État des mises à jour indisponible (serveur injoignable)." })];
}

/* Mise à jour de l'application Android en un seul geste (retour utilisateur du 29/12) : rechercher, télécharger, vérifier,
   puis remettre le fichier à Android, qui demande toujours sa confirmation. Partagé par l'accueil et Paramètres › Mises à jour.
   Moteur : /api/versions/application (app/releases.py) ; installation : Updates.kt. */

import { get, send } from "../core/api.js";
import { isApp, updates } from "../core/android.js";
import { Button, Meter, Modal, Notice, h, toast } from "../core/ui.js";
import { bytes } from "../core/format.js";

const APP = "/api/versions/application";
const ASKED = "mt4:maj-question"; // la recherche automatique n'est proposée qu'une fois par téléphone
const ASKED_NOTIFY = "mt4:maj-notification"; // idem pour l'autorisation des notifications
const FRESH = 3600 * 1000;
const read = () => get(APP, { noQueue: true });
const post = (path, body = {}) => send(`${APP}${path}`, "POST", body, { noQueue: true });
const configure = (values) => send(APP, "PUT", values, { noQueue: true });
const pause = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/** Site : message d'une nouvelle version du serveur (main.js › announceUpdate), réglé appareil par appareil. */
const MUTED = "mt4:maj-muette";
export const serverNotices = {
  on: () => !localStorage.getItem(MUTED),
  set: (on) => { if (on) localStorage.removeItem(MUTED); else localStorage.setItem(MUTED, "1"); },
};

/** Version à proposer : la plus récente publiée, sinon celle déjà téléchargée. `ready` : plus rien à télécharger. */
export function pendingUpdate({ latest, ready }) {
  if (latest?.newer) return { ...latest, ready: ready?.sha256 === latest.sha256 };
  return ready ? { ...ready, ready: true } : null;
}

/** Faut-il rechercher en ouvrant l'écran ? Au plus une fois par heure (une version peut suivre l'autre le même jour), jamais sur
    le forfait mobile si « Seulement en Wi-Fi ». Application fermée : une fois par jour (releases.tick). */
export const isStale = (state, phone) => state.auto && Date.now() > Math.max((Date.parse(state.checked_at) || 0) + FRESH, Date.parse(state.retry_at) || 0) && !(state.wifi && phone?.metered);

/** État donné par Android. Une installation réussie n'y est signalée qu'une fois : annoncée ici, d'où que vienne l'appel. */
export async function phoneState() {
  const phone = await updates.state();
  if (phone?.installed) toast("Mise à jour installée.", { tone: "success" });
  return phone;
}

/** Demande à Android le droit d'afficher des notifications, s'il manque. */
async function allowNotices() {
  if ((await phoneState())?.notify === false) await updates.notify();
}

/** Fenêtre unique, du contrôle à l'installation. La fermer n'interrompt pas un téléchargement. → promesse de fermeture. */
export function updateNow() {
  const box = h("div", { class: "stack", "aria-live": "polite" });
  const modal = Modal({ title: "Mettre à jour", content: box });
  let open = true;
  modal.closed.then(() => { open = false; });
  const show = (...nodes) => { if (open) box.replaceChildren(...nodes); };
  const text = (value) => h("p", { text: value });
  /** Affiche une question et attend le bouton ; fermer la fenêtre abandonne. */
  const ask = (label, ...nodes) => new Promise((resolve) => {
    show(...nodes, h("div", { class: "btn-row" }, Button({ label, variant: "primary", onClick: () => resolve(true) })));
    modal.closed.then(() => resolve(false));
  });
  /** Android rend la main : réglage quitté, confirmation acceptée ou refusée. */
  const back = () => new Promise((resolve) => {
    const done = () => { window.removeEventListener("mt4:retour", done); resolve(); };
    window.addEventListener("mt4:retour", done);
    modal.closed.then(done);
  });

  async function download(update, wifi) {
    let state = await read();
    if (!state.progress.running) {
      const metered = wifi && (await phoneState())?.metered;
      if (update.problem && !await ask("Mettre à jour quand même", Notice({ tone: "warn", text: update.problem }))) return false;
      if (metered && !await ask(`Télécharger (${bytes(update.size)})`, text(`Pas de Wi-Fi : ${bytes(update.size)} seront pris sur votre forfait mobile.`))) return false;
      state = await post("/telecharger", { force: Boolean(update.problem) });
    }
    while (open && state.progress.running) {
      const { done, total } = state.progress;
      show(text(`Téléchargement de la version ${update.version} : ${bytes(done)} sur ${bytes(total || update.size)}`), Meter({ value: done, max: total || 1, label: "Téléchargement" }));
      await pause(700);
      state = await read();
    }
    if (state.progress.error) throw new Error(state.progress.error);
    return open;
  }

  async function install(update) {
    while (open && !(await phoneState()).allowed) {
      if (!await ask("Ouvrir le réglage d'Android", text("Une seule fois : Android doit autoriser MangaTrack à installer ses mises à jour. Activez l'option, puis revenez ici."))) return;
      const returned = back();
      await updates.allow();
      await returned;
      await pause(300);
    }
    if (!open) return;
    show(text(`Version ${update.version} prête. Confirmez l'installation dans la fenêtre d'Android.`), h("p", { class: "small muted", text: "MangaTrack se ferme pendant l'installation : rouvrez-la ensuite. Vos collections sont conservées." }));
    let returned = false;
    back().then(() => { returned = true; });
    await updates.install();
    // Android peut refuser sans rien afficher : son résultat est relu, sans attendre seulement le retour de sa fenêtre.
    let result;
    for (let last = false; open; last = returned) {
      await pause(1000);
      ({ result } = await phoneState());
      if (last || (result && !/en cours|attend/.test(result))) break;
    }
    if (await ask("Réessayer", Notice({ tone: "warn", text: result || "Installation non terminée. Le fichier vérifié est gardé." }))) await install(update);
  }

  async function run() {
    try {
      show(text("Recherche de la dernière version…"));
      const state = await post("/verifier");
      const update = pendingUpdate(state);
      if (!update) {
        if (state.error) throw new Error(state.error);
        show(Notice({ tone: "ok", text: `MangaTrack est à jour (version ${state.installed.version}).` }));
      } else if (update.ready || await download(update, state.wifi)) await install(update);
    } catch (error) {
      if (await ask("Réessayer", Notice({ tone: "warn", text: error.message }))) await run();
    }
  }
  run();
  return modal.closed;
}

/** Accueil de l'application : version disponible, ou proposition (une fois) de les chercher chaque jour. null = rien à dire. */
export async function updateNotice() {
  if (!isApp) return null;
  const slot = h("div", { dataset: { testid: "maj" } });
  const draw = async (now = false) => {
    let state = await read();
    if (now || isStale(state, state.auto ? await phoneState() : null)) state = await post("/verifier");
    const update = pendingUpdate(state);
    if (update && state.notify && !state.postponed) {
      slot.replaceChildren(Notice({ tone: "ok" }, h("p", { text: `MangaTrack ${update.version} est disponible${update.ready ? ", déjà téléchargée" : ""}.` }), h("div", { class: "btn-row" },
        Button({ label: "Mettre à jour", icon: "download", size: "small", variant: "primary", onClick: async () => { await updateNow(); await draw().catch(() => {}); } }),
        Button({ label: "Plus tard", size: "small", variant: "ghost", title: "Ne plus le rappeler pendant une semaine", onClick: async () => { slot.remove(); await configure({ postpone: 7 }).catch(() => {}); } }))));
    } else if (!state.auto && !localStorage.getItem(ASKED)) {
      const answer = (auto) => async () => {
        localStorage.setItem(ASKED, "1");
        localStorage.setItem(ASKED_NOTIFY, "1");
        slot.replaceChildren();
        if (!auto) return;
        try { await configure({ auto: true }); await updates.plan(); await allowNotices(); await draw(true); } catch (error) { toast(error.message, { tone: "error" }); }
      };
      slot.replaceChildren(Notice({}, h("p", { text: "Être prévenu des nouvelles versions ? MangaTrack les cherchera sur GitHub, sans rien envoyer de votre collection." }), h("div", { class: "btn-row" },
        Button({ label: "Oui, me prévenir", size: "small", variant: "primary", onClick: answer(true) }), Button({ label: "Non merci", size: "small", variant: "ghost", onClick: answer(false) }))));
    } else if (state.auto && state.notify && !localStorage.getItem(ASKED_NOTIFY) && (await phoneState())?.notify === false) {
      const answer = (yes) => () => { localStorage.setItem(ASKED_NOTIFY, "1"); slot.replaceChildren(); if (yes) updates.notify(); };
      slot.replaceChildren(Notice({}, h("p", { text: "Recevoir une notification quand une nouvelle version de MangaTrack est disponible ?" }), h("div", { class: "btn-row" },
        Button({ label: "Oui", size: "small", variant: "primary", onClick: answer(true) }), Button({ label: "Non merci", size: "small", variant: "ghost", onClick: answer(false) }))));
    } else slot.replaceChildren();
  };
  await draw();
  return slot.childElementCount ? slot : null;
}

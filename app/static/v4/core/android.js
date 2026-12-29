/* Pont avec l'application Android (android/, classe Bridge). `window.MangaTrackApp` est injecté par
   l'application, seulement pour son moteur embarqué ; absent dans un navigateur.
   Protocole : un message JSON { t, id, … }, suivi d'un ArrayBuffer si `bytes` vaut true ;
   réponse JSON { id, value } ou { id, error }.
   Événement `mt4:retour` : la fenêtre reprend la main après un écran d'Android (réglage, confirmation).
   Événement `mt4:lien` : un lien mangatrack://synchro attend (pendingLink) ; l'annuler dit à l'application que la page s'en charge.
   Événement `mt4:maj` : notification de mise à jour touchée ; même règle. */

const bridge = window.MangaTrackApp;
export const isApp = Boolean(bridge);
const pending = new Map();
let lastId = 0;

if (bridge) {
  bridge.onmessage = (event) => {
    const reply = JSON.parse(event.data);
    const waiting = pending.get(reply.id);
    pending.delete(reply.id);
    if (reply.error) waiting?.reject(new Error(reply.error)); else waiting?.resolve(reply.value);
  };
}

function call(t, values = {}, buffer = null) {
  return new Promise((resolve, reject) => {
    const id = ++lastId;
    pending.set(id, { resolve, reject });
    bridge.postMessage(JSON.stringify({ t, id, bytes: Boolean(buffer), ...values }));
    if (buffer) bridge.postMessage(buffer);
  });
}

/** { version, code } de l'application installée. */
export const appInfo = () => call("info");
/** { url, code } d'un lien mangatrack://synchro, remis une seule fois ; null sinon. */
export const pendingLink = () => call("link");
/** Mise à jour déjà téléchargée et vérifiée par le moteur (/api/versions/application) : Updates.kt, Jobs.kt. */
export const updates = {
  /** { code, allowed, silent, metered, notify, installed, result } ; `notify` : Android affiche-t-il nos notifications ? */
  state: () => call("update"),
  /** Ouvre le réglage Android qui autorise MangaTrack à installer. */
  allow: () => call("update-allow"),
  /** Demande le droit d'afficher des notifications ; déjà refusé, ouvre le réglage d'Android. */
  notify: () => call("update-notify"),
  /** À appeler après un changement de réglage : la tâche périodique suit. */
  plan: () => call("update-plan"),
  install: () => call("install"),
};
/** Copies de sauvegarde hors de l'application (Vault.kt). `folder` et `copy` rendent null si le choix est abandonné. */
export const vault = {
  state: () => call("vault"),
  folder: () => call("vault-folder"),
  config: (hours, keep) => call("vault-config", { hours, keep }),
  phrase: (phrase) => call("vault-phrase", { phrase }),
  save: () => call("vault-save"),
  copy: () => call("vault-copy"),
};
/** Enregistre un fichier dans Téléchargements (une WebView ne sait pas télécharger un blob). */
export const saveFile = async (name, blob) => call("save", { name, mime: blob.type }, await blob.arrayBuffer());

/** Lecteur de codes-barres : décodage par l'application, sinon BarcodeDetector du navigateur, sinon null. */
export function barcodeDetector() {
  if (!navigator.mediaDevices?.getUserMedia) return null;
  if (!isApp) return "BarcodeDetector" in window ? new window.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a"] }) : null;
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  return {
    async detect(video) {
      const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
      const width = Math.floor(video.videoWidth * scale);
      const height = Math.floor(video.videoHeight * scale);
      if (!width || !height) return [];
      canvas.width = width;
      canvas.height = height;
      context.drawImage(video, 0, 0, width, height);
      const { data } = context.getImageData(0, 0, width, height);
      const grey = new Uint8Array(width * height);
      for (let i = 0, p = 0; i < grey.length; i += 1, p += 4) grey[i] = (data[p] * 77 + data[p + 1] * 150 + data[p + 2] * 29) >> 8;
      const code = await call("scan", { width, height }, grey.buffer);
      return code ? [{ rawValue: code }] : [];
    },
  };
}

/** Bandeaux système (heure, navigation) de la même couleur que la page, thème choisi compris. */
export function followTheme() {
  if (!isApp) return;
  const dark = window.matchMedia("(prefers-color-scheme: dark)");
  const push = () => {
    const theme = document.documentElement.dataset.theme;
    call("theme", { dark: theme ? theme === "dark" : dark.matches });
  };
  new MutationObserver(push).observe(document.documentElement, { attributeFilter: ["data-theme"] });
  dark.addEventListener("change", push);
  push();
}

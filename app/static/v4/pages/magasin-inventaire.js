/* Mode magasin › Inventaire : rattraper une étagère en scannant les tomes à la suite. Chaque code connu
   et pas encore possédé est marqué possédé (PUT /api/volumes/{id}/owned), avec compteur et « Annuler »
   par tome. Un second scan n'ajoute rien : il propose « Ajouter un exemplaire » pour un vrai double. Un tome commandé n'est pas marqué : sa réception s'enregistre dans Achats (dépense). */
import * as store from "../core/store.js";
import { collectionId, get, send } from "../core/api.js";
import { href } from "../core/router.js";
import { announce } from "../core/mana.js";
import { Button, Switch, Tag, guard, h, sparkle } from "../core/ui.js";
import { plural } from "../core/format.js";
import { undoOwned } from "../core/undo.js";

const SHOWN = 100;
const KIND = {
  ajoute: { label: "Ajouté", tone: "read", icon: "check" },
  deja: { label: "Déjà possédé", tone: "owned", icon: "check" },
  commande: { label: "Commande en cours", tone: "ordered", icon: "package" },
  inconnu: { label: "Inconnu", tone: "missing", icon: "info" },
  annule: { label: "Annulé", tone: "unreleased", icon: "x" },
};

/** Carte « Inventaire » : { el, active(), add(isbn) → { ok, text }, summary() }. `onToggle(actif)`. */
export function Inventory({ onToggle }) {
  let on = false;
  let queue = Promise.resolve(); // un code à la fois : jamais deux écritures pour le même tome
  const entries = [];
  let message = ""; // dernier résultat, dans la carte : un toast masquerait le compteur
  const count = (kind) => entries.filter((e) => e.kind === kind).length;
  const body = h("div", { class: "stack-s", hidden: true });
  const el = h("section", { class: "card stack-s", "aria-label": "Inventaire", "data-write": true },
    Switch({ label: "Inventaire", checked: false, onChange: (value) => { on = value; body.hidden = !value; draw(); onToggle(value); } }), body);

  const summary = () => [plural(count("ajoute"), "tome ajouté", "tomes ajoutés"), count("deja") ? `${count("deja")} déjà possédé${count("deja") > 1 ? "s" : ""}` : null,
    count("commande") ? `${count("commande")} en commande` : null, count("inconnu") ? plural(count("inconnu"), "inconnu") : null].filter(Boolean).join(" · ");

  function draw() {
    body.replaceChildren(
      h("p", { class: "small", text: "Scannez vos tomes à la suite, ou tapez leur ISBN : chacun est marqué possédé, sans dépense enregistrée." }),
      h("p", { dataset: { testid: "inventaire-compteur" } }, h("b", { text: summary() })),
      h("p", { class: "small", role: "status" }, sparkle(message)),
      entries.length ? h("ul", { class: "list" }, entries.slice(0, SHOWN).map(row)) : null);
  }

  function row(entry) {
    const { label, tone, icon } = KIND[entry.kind];
    return h("li", { class: "list-row", dataset: { kind: entry.kind } },
      h("span", { class: "list-row-main" }, h("span", { text: entry.title }), h("small", { text: [entry.edition, entry.copies ? plural(entry.copies, "exemplaire") : null, `ISBN ${entry.isbn}`].filter(Boolean).join(" · ") })),
      Tag(label, { tone, icon }),
      // Un exemplaire ajouté ensuite resterait seul, sans tome possédé : le retour se fait alors depuis la fiche.
      entry.kind === "ajoute" && !entry.extra ? Button({ label: "Annuler", size: "small", variant: "ghost", attrs: { "aria-label": `Annuler ${entry.title}` },
        onClick: (e) => guard(e.currentTarget, async () => {
          await undoOwned([entry.result], entry.collection);
          entry.kind = "annule";
          store.revalidate();
          draw();
        }) }) : null,
      ["ajoute", "deja"].includes(entry.kind) && (entry.kind === "deja" || entry.again) ? Button({ label: "Ajouter un exemplaire", size: "small", variant: "ghost", attrs: { "aria-label": `Ajouter un exemplaire de ${entry.title}` },
        onClick: (e) => guard(e.currentTarget, async () => {
          await send("/api/copies", "POST", { volume_id: entry.id }, { noQueue: true });
          entry.copies += 1;
          entry.extra = true;
          entry.again = false;
          message = `${entry.title} : exemplaire ajouté.`;
          store.revalidate();
          draw();
        }) }) : null,
      entry.kind === "commande" ? Button({ label: "Mes achats", size: "small", variant: "ghost", href: "#/achats" }) : null,
      entry.kind === "inconnu" ? Button({ label: "Ajouter", size: "small", variant: "ghost", href: href("/ajout"), attrs: { "aria-label": "Ajouter la série" } }) : null);
  }

  async function find(isbn) {
    const mine = store.byIsbn(isbn);
    if (mine) {
      const st = store.volumeState(mine);
      return { v: mine, owned: st.owned, ordered: ["commande", "precommande"].includes(st.state) };
    }
    const res = await get(`/api/isbn/${isbn}`, { noQueue: true });
    return res.found ? { v: res.volume, owned: res.volume.state === "possede", ordered: Boolean(res.volume.order_status) } : null;
  }

  async function process(isbn) {
    const before = entries.find((e) => e.isbn === isbn && e.kind !== "annule" && e.kind !== "inconnu");
    if (before) {
      before.again = true;
      return `${before.title} : second scan, rien d'ajouté.`;
    }
    const found = await find(isbn);
    const entry = { isbn, kind: "inconnu", title: found ? `${found.v.series} — t. ${found.v.number}` : "Tome inconnu de votre catalogue", result: null,
      id: found?.v.id, edition: found?.v.edition || null, copies: found?.owned ? 1 + (found.v.copies || 0) : 0, again: false };
    if (found?.owned) entry.kind = "deja";
    else if (found?.ordered) entry.kind = "commande";
    else if (found) {
      const mine = store.volume(found.v.id);
      entry.gain = mine ? announce("", [mine], { owned: true }) : found.v.read ? " ✦ +1 mana" : " ✦ Réserve de mana +1"; // édition pas encore dans la collection
      entry.collection = collectionId();
      entry.result = await send(`/api/volumes/${encodeURIComponent(found.v.id)}/owned`, "PUT", { owned: true });
      entry.kind = "ajoute";
      entry.copies = 1;
      store.revalidate();
    }
    // Un code inconnu rescanné ne compte qu'une fois.
    const same = entries.findIndex((e) => e.isbn === isbn && e.kind === "inconnu");
    if (same >= 0) entries.splice(same, 1);
    entries.unshift(entry);
    if (navigator.vibrate) navigator.vibrate(entry.kind === "ajoute" ? 60 : [60, 60, 60]);
    return found ? `${entry.title} : ${KIND[entry.kind].label.toLowerCase()}.${entry.gain || ""}` : `ISBN ${isbn} inconnu de votre catalogue.`;
  }

  /** Ajoute un code ; rend le texte du résultat (erreur comprise : le code pourra être rescanné). */
  function add(isbn) {
    queue = queue.then(() => process(isbn)).then((text) => ({ ok: true, text }), (error) => ({ ok: false, text: error.message }))
      .then((result) => { message = result.text; draw(); return result; });
    return queue;
  }
  return { el, active: () => on, summary, add };
}

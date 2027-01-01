/* Déplacer des séries vers une autre collection : où, ce qui part avec elles, puis un geste. Depuis le menu ⋯ d'une série et la
   sélection de la Collection. Contrat : POST /api/collections/{id}/deplacer { to, series, check } (app/moves.py) ;
   sans `check`, l'aperçu seulement. */

import * as store from "../core/store.js";
import { collectionId, send } from "../core/api.js";
import { collectionLabel, collections, currentCollection, isReadOnly, loadCollections } from "../core/collections.js";
import { plural } from "../core/format.js";
import { Field, Modal, Notice, guard, h, select, switchCollection, toast } from "../core/ui.js";
import { createDialog } from "./parametres-collections.js";

/** Collections où l'on peut écrire, sauf celle qui est affichée. */
const targets = () => collections().filter((c) => c.id !== currentCollection()?.id && !isReadOnly(c) && !c.unavailable);
/** Proposer « Déplacer » ? Une autre collection existe, ou cette personne peut en créer une. */
export const canMove = () => !isReadOnly() && (targets().length > 0 || store.status()?.me?.role === "admin");

const COUNTS = [["volumes", "tome"], ["copies", "double"], ["read", "lecture"], ["loans", "prêt en cours", "prêts en cours"], ["orders", "commande"],
  ["listed", "tome à acheter", "tomes à acheter"], ["purchases", "achat"], ["sales", "vente"]];

function summary(found, target) {
  const names = (list) => `${list.slice(0, 3).map((t) => `« ${t} »`).join(", ")}${list.length > 3 ? ` et ${plural(list.length - 3, "autre")}` : ""}`;
  const counts = COUNTS.filter(([key]) => found[key]).map(([key, one, many]) => plural(found[key], one, many));
  return [
    found.series ? h("p", {}, h("strong", { text: "Partent avec : " }), counts.length ? `${counts.join(", ")}.` : "la fiche et le suivi.") : null,
    found.joined.length ? Notice({ text: `Déjà dans « ${target.name} » : ${names(found.joined)}. Les deux se réunissent${found.doubles ? `, et ${plural(found.doubles, "tome possédé", "tomes possédés")} des deux côtés ${found.doubles > 1 ? "deviennent des doubles" : "devient un double"}` : ""}.` }) : null,
    ...found.blocked.slice(0, 5).map((b) => Notice({ tone: "warn", text: `« ${b.title} » reste ici : ${b.reason}.` })),
    found.blocked.length > 5 ? h("p", { class: "small muted", text: `… et ${plural(found.blocked.length - 5, "autre série reste", "autres séries restent")} ici.` }) : null,
  ].filter(Boolean);
}

/** `series` : identifiants ; `title` : nom de la série s'il n'y en a qu'une ; `onMoved` : quitter la page ou la sélection, juste avant que la collection affichée soit relue. */
export function moveDialog({ series, title, onMoved }) {
  const from = currentCollection();
  const list = targets();
  const what = title ? `« ${title} »` : plural(series.length, "série");
  if (!list.length) {
    const modal = Modal({ title: `Déplacer ${what}`, content: h("p", { text: "Vous n'avez qu'une collection. Créez-en une autre, puis revenez ici pour y déplacer vos séries." }),
      actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Nouvelle collection", icon: "plus", variant: "primary", onClick: () => { modal.close(true); createDialog(async () => { await loadCollections(); moveDialog({ series, title, onMoved }); }, { open: false }); } }] });
    return;
  }
  const choice = select({ name: "to", value: list[0].id }, list.map((c) => [c.id, collectionLabel(c)]));
  const seen = h("div", { class: "stack-s", "aria-live": "polite" });
  const ask = (check) => send(`/api/collections/${encodeURIComponent(from.id)}/deplacer`, "POST", { to: choice.value, series, ...(check ? { check } : {}) }, { noQueue: true });
  const target = () => list.find((c) => c.id === choice.value);
  let found = null;
  let turn = 0;
  async function preview() {
    const mine = ++turn;
    found = null;
    go().disabled = true;
    seen.replaceChildren(h("p", { class: "muted", text: "Vérification…" }));
    try {
      const answer = await ask();
      if (mine !== turn) return;
      found = answer;
      seen.replaceChildren(...summary(found, target()));
      go().disabled = !found.series;
    } catch (error) {
      if (mine === turn) seen.replaceChildren(Notice({ tone: "warn", text: error.network ? "Hors ligne : le déplacement attend le retour de la connexion." : error.message }));
    }
  }
  const modal = Modal({
    title: `Déplacer ${what}`,
    content: h("div", { class: "stack" }, Field({ label: "Vers la collection", control: choice }), seen,
      h("p", { class: "small muted", text: "Une copie de sécurité des deux collections est faite avant. Le niveau de chaque personnage suit ses tomes." })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Déplacer", icon: "arrow-out", variant: "primary", onClick: (e) => guard(e.currentTarget, async () => {
      if (!found) return;
      const to = target();
      let done;
      try { done = await ask(found.check); } catch (error) {
        if (error.status === 409) await preview(); // une collection a changé : l'aperçu est refait, à relire
        throw error;
      }
      modal.close(true);
      if (collectionId() === from.id) { await onMoved?.(done); await store.load({ force: true }); } // la page part d'abord : elle ne relit pas une série absente
      loadCollections();
      toast(`${plural(done.series, "série déplacée", "séries déplacées")} dans « ${to.name} ».`, { tone: "success", duration: 8000, action: { label: "Ouvrir", onClick: () => switchCollection(to.id, { target: "/collection" }) } });
    }) }],
  });
  const go = () => modal.foot.querySelector(".btn--primary");
  choice.addEventListener("change", preview);
  preview();
}

/* « Que lire ? » : une série possédée dont aucun tome n'est lu, tirée au hasard (la série, jamais un tome isolé).
   Utilisé par la page Lecture et le widget d'accueil. Lu dans le store : fonctionne hors ligne. */

import * as store from "../core/store.js";
import { onScope, send } from "../core/api.js";
import { href } from "../core/router.js";
import { Button, Cover, guard, h } from "../core/ui.js";
import { num, plural } from "../core/format.js";

let current = null; // la proposition reste la même tant qu'on n'en demande pas une autre
let seen = new Set();
onScope(() => { current = null; seen = new Set(); });

/** Séries possédées sans aucune lecture. `skip` : éditions déjà dans la pile à lire. */
export function unreadSeries(skip = new Set()) {
  return store.seriesList().map((s) => ({ s, volumes: s.editions.flatMap((e) => store.volumesOf(e.id)).filter((v) => v.state === "possede") }))
    .filter(({ s, volumes }) => volumes.length && !volumes.some((v) => v.read) && !s.editions.some((e) => skip.has(e.id)))
    .map(({ s }) => s);
}

function pick(list) {
  let left = list.filter((s) => !seen.has(s.id));
  if (!left.length) { seen = new Set(current ? [current] : []); left = list.filter((s) => !seen.has(s.id)); }
  const next = (left.length ? left : list)[Math.floor(Math.random() * (left.length || list.length))];
  current = next.id;
  seen.add(next.id);
  return next;
}

/** Contenu de la proposition. `queued` : éditions déjà dans la pile ; `onQueued` : après l'ajout à la pile. */
export function ReadingIdea({ queued = new Set(), onQueued } = {}) {
  const box = h("div", { class: "idea", "aria-live": "polite" });
  function draw(again = false) {
    const list = unreadSeries(queued);
    if (!list.length) {
      box.replaceChildren(h("p", { class: "muted", text: "Vous avez commencé toutes vos séries : rien à proposer." }));
      return;
    }
    const s = (!again && list.find((x) => x.id === current)) || pick(list);
    const edition = [...s.editions].sort((a, b) => (b.owned || 0) - (a.owned || 0))[0];
    const about = [s.authors.slice(0, 2).join(", "), s.kinds.slice(0, 3).join(", ")].filter(Boolean).join(" · ");
    box.replaceChildren(
      h("a", { class: "idea-cover", href: href("/serie", s.id), "aria-label": s.title }, Cover({ src: s.cover, title: s.title })),
      h("div", { class: "idea-main" },
        h("a", { class: "idea-title", href: href("/serie", s.id), text: s.title }),
        about ? h("p", { class: "small muted", text: about }) : null,
        h("p", { class: "small", text: `${plural(s.owned, "tome possédé", "tomes possédés")}${s.complete ? " · série complète" : ""}, aucun lu.` }),
        h("div", { class: "btn-row" },
          Button({ write: true, label: "À lire ensuite", icon: "plus", variant: "primary", onClick: (e) => guard(e.currentTarget, async () => {
            await send(`/api/reading/queue/${encodeURIComponent(edition.id)}`, "POST", {});
            queued.add(edition.id);
            if (onQueued) onQueued(); else draw(true);
          }, { success: `${s.title} : ajouté à la pile à lire.` }) }),
          list.length > 1 ? Button({ label: "Une autre idée", icon: "shuffle", onClick: () => { draw(true); box.querySelector("[data-again]")?.focus(); }, attrs: { dataset: { again: "" } } }) : null),
        h("p", { class: "xs muted", text: `Au hasard parmi ${num(list.length)} ${list.length > 1 ? "séries non commencées" : "série non commencée"}.` })));
  }
  draw();
  return box;
}

/* Paramètres › Profil et collections (#/parametres/profil) : qui je suis, mes collections, les accès, mon compte. Une
   ligne s'ouvre sur ce qu'elle règle. Les réglages de la collection affichée ont leurs rubriques, son personnage a sa page,
   Personnage. Chaque groupe vit dans son module. */

import { isApp } from "../core/android.js";
import { loadCharacters } from "../core/characters.js";
import { currentCollection, isReadOnly, isTogether, loadCollections, onCollections } from "../core/collections.js";
import * as store from "../core/store.js";
import { ErrorState, PageHead, Skeleton, Tag, h } from "../core/ui.js";
import { renderCollections } from "./parametres-collections.js";
import { ROLES, renderAccounts } from "./parametres-profils.js";

export function render(root, _params, ctx) {
  const who = h("span", { class: "row" });
  const content = h("div");
  root.append(h("div", { class: "page" }, PageHead({ title: "Profil et collections", subtitle: [who], back: { href: "#/parametres", label: "Paramètres" } }), content));
  ctx.setTitle("Profil et collections · Paramètres");
  let turn = 0;
  let names = new Map(); // nom du personnage par collection

  /** Redessine sans perdre la ligne où se trouve le clavier. */
  const show = (...nodes) => {
    const key = content.contains(document.activeElement) ? document.activeElement.closest("[data-key]")?.dataset.key : null;
    content.replaceChildren(...nodes);
    if (key) content.querySelector(`[data-key="${CSS.escape(key)}"] button`)?.focus({ preventScroll: true });
  };
  const draw = async () => {
    const mine = ++turn;
    if (!content.children.length) show(Skeleton({ kind: "lines", count: 6 }));
    // Les noms des personnages complètent la page : elle ne les attend pas, et s'en passe s'ils manquent.
    const heroes = loadCharacters().then(({ characters }) => new Map(characters.filter((c) => c.character).map((c) => [c.id, c.character])), () => names);
    try {
      // Collection affichée illisible : l'état ne répond pas, la liste doit rester ouverte pour en choisir une autre.
      const [list, status] = await Promise.all([loadCollections(), store.loadStatus().catch(() => ({}))]);
      const me = status.me || {};
      const { groups, name } = await renderAccounts({ list, status, redraw: draw });
      if (mine !== turn) return;
      who.replaceChildren(...[name ? h("strong", { text: name }) : null, isApp ? Tag("Profil de ce téléphone", { icon: "user" }) : ROLES[me.role] ? Tag(ROLES[me.role], { icon: "user" }) : null].filter(Boolean));
      const collections = () => renderCollections({ list, me, names, redraw: draw });
      const page = () => show(h("div", { class: "settings-nav" }, collections(), ...groups));
      page();
      const found = await heroes;
      if (mine !== turn || (found.size === names.size && [...found].every(([id, value]) => names.get(id) === value))) return;
      names = found;
      page();
    } catch (error) {
      if (mine === turn) show(ErrorState({ message: error.message, onRetry: draw }));
    }
  };
  const shown = () => `${isTogether()} ${currentCollection()?.id} ${isReadOnly()}`;
  let last = shown();
  const stop = onCollections(() => { if (last !== shown()) { last = shown(); draw(); } });
  draw();
  return () => { turn += 1; stop(); };
}

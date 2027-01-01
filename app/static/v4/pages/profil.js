/* Profil (#/profil) : personnages, collections, comptes, mon compte, thème et sortie. Tout ce qui dit « qui » est ici ;
   les réglages de la collection affichée restent dans Paramètres. Chaque bloc vit dans son module. */

import { isApp } from "../core/android.js";
import { currentCollection, isReadOnly, isTogether, loadCollections, onCollections } from "../core/collections.js";
import { logOut } from "../core/session.js";
import * as store from "../core/store.js";
import { Button, ErrorState, PageHead, Segmented, Skeleton, guard, h } from "../core/ui.js";
import { createForm, renderCollections } from "./parametres-collections.js";
import { card } from "./parametres-common.js";
import { ROLES, renderAccounts } from "./parametres-profils.js";
import { CharactersCard } from "./personnages.js";

const themeCard = () => card("Thème", "Mémorisé sur cet appareil.",
  Segmented({ label: "Thème", value: window.Theme?.get?.() || "auto", onChange: (mode) => window.Theme?.set?.(mode), options: [
    { value: "auto", label: "Automatique", icon: "refresh" }, { value: "light", label: "Clair", icon: "palette" }, { value: "dark", label: "Sombre", icon: "palette" }] }));
const sessionCard = () => card("Session", "La déconnexion efface aussi la copie hors ligne enregistrée sur cet appareil.",
  h("div", {}, Button({ label: "Se déconnecter", icon: "logout", variant: "danger", onClick: (e) => guard(e.currentTarget, logOut) })));

export function render(root, _params, ctx) {
  const who = h("span");
  const content = h("div", { class: "settings-content" });
  root.append(h("div", { class: "page" }, PageHead({ title: "Profil", subtitle: [who] }), content));
  ctx.setTitle("Profil");
  let turn = 0;
  const draw = async () => {
    const mine = ++turn;
    if (!content.children.length) content.replaceChildren(Skeleton({ kind: "lines", count: 6 }));
    try {
      // Collection affichée illisible : l'état ne répond pas, la liste doit rester ouverte pour en choisir une autre.
      const [list, status] = await Promise.all([loadCollections(), store.loadStatus().catch(() => ({}))]);
      const me = status.me || {};
      const admin = me.role === "admin";
      const accounts = await renderAccounts({ list, status, redraw: draw });
      if (mine !== turn) return;
      who.textContent = isApp ? "Vos personnages, vos collections et les profils de ce téléphone." : [me.username, ROLES[me.role]].filter(Boolean).join(" · ");
      const nodes = [CharactersCard({ footer: admin ? createForm(draw) : null }), renderCollections({ list, me, redraw: draw }), ...accounts, themeCard(), isApp ? null : sessionCard()];
      content.replaceChildren(...nodes.filter(Boolean));
    } catch (error) {
      if (mine === turn) content.replaceChildren(ErrorState({ message: error.message, onRetry: draw }));
    }
  };
  const shown = () => `${isTogether()} ${currentCollection()?.id} ${isReadOnly()}`;
  let last = shown();
  const stop = onCollections(() => { if (last !== shown()) { last = shown(); draw(); } });
  draw();
  return () => { turn += 1; stop(); };
}

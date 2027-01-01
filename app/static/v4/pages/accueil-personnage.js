/* Widget « Mon personnage » de l'accueil (identifiant `mana`, cité par les réglages enregistrés), en une bande : qui est la collection
   affichée, son niveau et l'état de son mana. Il mène à la fiche (#/personnage). Chargé à part, après l'affichage de l'accueil.
   Un Viewer n'a ni niveau, ni lecture, ni mana : ces lignes disparaissent quand le serveur ne les donne pas. */

import { onScope } from "../core/api.js";
import { displayName } from "../core/characters.js";
import { collectionLabel, collections, currentCollection, hasSeveral, isReadOnly } from "../core/collections.js";
import { manaStatus } from "../core/mana-status.js";
import { Portrait } from "../core/portrait.js";
import * as store from "../core/store.js";
import { Button, Meter, h } from "../core/ui.js";
import { date, num, plural } from "../core/format.js";

const SHEET = "#/personnage";
let lastXp = null; // l'éclat ne se montre que si l'XP monte sous les yeux de l'utilisateur
onScope(() => { lastXp = null; });

const collectionName = (c) => collectionLabel(collections().find((x) => x.id === c.id) || c);

function levelBlock(c) {
  if (c.read === null || c.read === undefined || !c.level) return null;
  const { level, xp, from, to, left } = c.level;
  const rose = lastXp !== null && xp > lastXp;
  lastXp = xp;
  return h("div", { class: ["home-char-stat", rose && "is-up"] },
    h("p", { class: "home-char-line" }, h("strong", { class: "home-char-level", dataset: { metric: "home-level" }, text: `Niveau ${num(level)}` }),
      h("span", { class: "num", dataset: { metric: "home-xp" }, text: `${num(xp)} XP` })),
    Meter({ value: xp - from, max: to - from, tone: "xp", label: `Niveau ${num(level)} : ${num(xp - from)} XP sur ${num(to - from)}` }),
    h("p", { class: "small muted", text: xp ? `Encore ${plural(left, "tome")} à lire avant le niveau ${num(level + 1)}` : "Chaque tome possédé et lu rapporte 1 XP" }));
}

/** `at` : date de la dernière réponse du serveur quand on est hors ligne (le mana vient alors d'elle). */
function manaBlock(c, at) {
  if (c.read === null || c.read === undefined) return null;
  const status = manaStatus(c.mana, c.level?.level);
  if (!status) return store.isOffline() ? h("div", { class: "home-char-stat" }, h("p", { class: "small muted", text: "Mana : à voir au retour du serveur." })) : null;
  return h("div", { class: "home-char-stat" },
    h("p", { class: "home-char-line" }, h("strong", { class: "home-char-level", text: "Mana" }), h("span", { class: "num", dataset: { metric: "home-mana" }, text: status.text })),
    Meter({ value: status.value, max: status.max, tone: "mana", label: `Mana : ${status.text}` }),
    h("p", { class: "small muted", text: status.note }),
    at ? h("p", { class: "small muted", text: `Hors ligne : mana du ${date(new Date(at).toISOString().slice(0, 10))}.` }) : null);
}

/** Contenu du widget, d'après `loadCharacters()`. */
export function characterWidget({ characters, at }) {
  const here = currentCollection();
  const c = characters.find((x) => x.id === here?.id) || (characters.length === 1 ? characters[0] : null);
  if (!c) return { body: [h("p", { class: "muted", text: "Ce personnage n'est pas encore connu de cet appareil." })] };
  const name = displayName(c);
  const title = c.class?.available ? c.class.title : null;
  const stats = [levelBlock(c), manaBlock(c, at)].filter(Boolean);
  return { body: [
    h("div", { class: "home-char", dataset: { character: c.id } },
      h("a", { class: "home-char-portrait", href: SHEET, tabindex: "-1", "aria-hidden": "true" }, Portrait({ character: c, size: "s" })),
      h("div", { class: "home-char-who" },
        h("h3", { class: "home-char-name" }, h("a", { href: SHEET, text: name })),
        title ? h("p", { class: "home-char-title", text: title }) : null,
        c.character && hasSeveral() ? h("p", { class: "home-char-collection small muted", text: collectionName(c) }) : null,
        c.character || isReadOnly() ? null : h("a", { class: "small home-char-link", href: SHEET, text: "Lui donner un nom" })),
      stats.length ? h("div", { class: "home-char-stats" }, stats) : null),
  ], actions: [Button({ label: "Voir sa fiche", icon: "character", size: "small", href: SHEET })] };
}

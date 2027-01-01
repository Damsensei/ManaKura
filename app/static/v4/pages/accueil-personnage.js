/* Widget « Mon personnage » de l'accueil (identifiant `mana`, cité par les réglages enregistrés) : qui est la collection
   affichée, son niveau et l'état de son mana. Il mène à la fiche (#/personnage). Chargé à part, après l'affichage de l'accueil.
   Un Viewer n'a ni niveau, ni lecture, ni dépense : ces lignes disparaissent quand le serveur ne les donne pas. */

import { onScope } from "../core/api.js";
import { displayName } from "../core/characters.js";
import { collectionLabel, collections, currentCollection, isReadOnly, openCollections } from "../core/collections.js";
import { manaStatus } from "../core/mana-status.js";
import { Portrait } from "../core/portrait.js";
import * as store from "../core/store.js";
import { Button, Chip, Meter, h, icon, switchCollection } from "../core/ui.js";
import { date, num, plural } from "../core/format.js";

const SHEET = "#/personnage";
let lastXp = null; // l'éclat ne se montre que si l'XP monte sous les yeux de l'utilisateur
let chosen = null; // collection ouverte d'ici : le clavier reste dans la rangée une fois l'accueil redessiné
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
  const status = manaStatus(c.mana);
  if (!status) return store.isOffline() ? h("div", { class: "home-char-stat" }, h("p", { class: "small muted", text: "Mana : à voir au retour du serveur." })) : null;
  return h("div", { class: "home-char-stat" },
    h("p", { class: "home-char-line" }, h("strong", { class: "home-char-level", text: status.title })),
    status.max ? Meter({ value: status.value, max: status.max, tone: status.tone || "mana", label: `${status.title} : ${status.text}` }) : null,
    h("p", { class: "small home-char-line" }, h("span", { class: "num muted", dataset: { metric: "home-mana" }, text: status.text }),
      status.max || isReadOnly() ? null : h("a", { class: "home-char-link", href: "#/achats/budget", text: "Fixer un budget" })),
    at ? h("p", { class: "small muted", text: `Hors ligne : mana du ${date(new Date(at).toISOString().slice(0, 10))}.` }) : null);
}

/** Un geste par personnage ; celui affiché est enfoncé. Rien avec une seule collection. */
function Others(characters, shown) {
  const known = new Map(characters.map((c) => [c.id, c]));
  const open = openCollections().filter((c) => known.has(c.id));
  if (open.length < 2) return null;
  const row = h("div", { class: "chip-row", role: "group", "aria-label": "Changer de personnage" }, open.map((c) => {
    const hero = known.get(c.id);
    const on = c.id === shown.id;
    const chip = Chip(h("span", { class: "truncate", text: displayName(hero) }), { pressed: on, icon: on ? "check" : "character", title: `${displayName(hero)} · collection ${collectionLabel(c)}`,
      onClick: async () => {
        if (on) return;
        chosen = c.id;
        chip.setAttribute("aria-busy", "true");
        if (!await switchCollection(c.id)) { chosen = null; chip.removeAttribute("aria-busy"); }
      } });
    chip.dataset.character = c.id;
    return chip;
  }));
  requestAnimationFrame(() => {
    const now = row.querySelector("[aria-pressed=true]");
    if (!now) return;
    row.scrollLeft = Math.max(0, now.offsetLeft - row.offsetLeft - (row.clientWidth - now.offsetWidth) / 2);
    if (chosen === shown.id) now.focus({ preventScroll: true });
    chosen = null;
  });
  return row;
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
      h("a", { class: "home-char-portrait", href: SHEET, tabindex: "-1", "aria-hidden": "true" }, Portrait({ character: c, size: "m" })),
      h("div", { class: "home-char-who" },
        h("h3", { class: "home-char-name" }, h("a", { href: SHEET, text: name })),
        title ? h("p", { class: "home-char-title", text: title }) : null,
        h("p", { class: "home-char-collection small" }, icon("books", "ico-s"), c.character ? h("span", {}, h("span", { class: "muted", text: "Collection : " }), collectionName(c))
          : h("span", { class: "muted", text: "Il porte le nom de sa collection" })),
        c.character || isReadOnly() ? null : h("a", { class: "small home-char-link", href: SHEET, text: "Lui donner un nom" })),
      stats.length ? h("div", { class: "home-char-stats" }, stats) : null),
    Others(characters, c),
  ].filter(Boolean), actions: [Button({ label: "Voir sa fiche", icon: "character", variant: "primary", href: SHEET })] };
}

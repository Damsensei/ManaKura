/* L'histoire de l'application — #/histoire. Page cachée : aucun menu n'y mène, seulement cinq appuis sur le numéro de version
   (Paramètres › Aide et diagnostic › À propos). Quatre chapitres illustrés, puis les cinq mots du nom, le cheminement et le vocabulaire du jeu.
   Les dessins prennent les couleurs du thème. Le logo interactif (lettres mises en évidence) attend des calques officiels :
   docs/CHARTE-GRAPHIQUE.md, « En attente ». Les cinq mots sont donc expliqués en texte, sans imiter le logo. */

import { Button, Chip, h } from "../core/ui.js";
import { useCss } from "./collection-shared.js";

const NS = "http://www.w3.org/2000/svg";
function s(tag, attrs = {}, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  node.append(...children.flat(Infinity));
  return node;
}
const range = (n) => Array.from({ length: n }, (_, i) => i);
const scene = (...content) => s("svg", { class: "story-art", viewBox: "0 0 400 260", preserveAspectRatio: "xMidYMid slice", "aria-hidden": "true", focusable: "false" }, content);
/** Rayons autour d'un point : l'effet d'un temps fort dans un manga. */
const rays = (x, y, n = 28) => s("g", { class: "s-rays" }, range(n).map((i) => {
  const a = (i / n) * Math.PI * 2;
  const at = (r, d) => `${(x + Math.cos(a + d) * r).toFixed(1)},${(y + Math.sin(a + d) * r).toFixed(1)}`;
  return s("polygon", { points: `${at(i % 2 ? 105 : 88, 0)} ${at(340, -0.05)} ${at(340, 0.05)}` });
}));
const petal = (x, y, turn, size = 1) => s("path", { class: "s-petal", d: "M0 0C7-10 18-8 20 0 18 8 7 10 0 0Z", transform: `translate(${x} ${y}) rotate(${turn}) scale(${size})` });
/** Tome couché : dos coloré, bande de titre, tranche. */
const book = (x, y, w, color, turn = 0) => s("g", { transform: `rotate(${turn} ${x + w / 2} ${y + 11})` },
  s("rect", { class: `s-line ${color}`, x, y, width: w, height: 22, rx: 4 }), s("rect", { class: "s-paper", x: x + 14, y: y + 6, width: w * 0.42, height: 10, rx: 2 }),
  s("circle", { class: "s-paper", cx: x + w - 14, cy: y + 11, r: 4 }));
const word = (x, y, size, text, cls = "s-ink", turn = 0) => {
  const node = s("text", { class: `s-word ${cls}`, x, y, "font-size": size, "text-anchor": "middle", transform: `rotate(${turn} ${x} ${y})` });
  node.textContent = text;
  return node;
};

const problem = () => scene(
  s("rect", { class: "s-ground", x: 0, y: 226, width: 400, height: 34 }),
  [["s-brand", 46, 0], ["s-coral", 58, -2], ["s-petal-fill", 38, 3], ["s-brand", 52, -4], ["s-peach", 66, 5], ["s-coral", 50, -7], ["s-petal-fill", 74, 9]]
    .map(([color, x, turn], i) => book(x, 204 - i * 23, 122, color, turn)),
  [["s-peach", 252, 0], ["s-brand", 240, 2], ["s-coral", 258, -3]].map(([color, x, turn], i) => book(x, 204 - i * 23, 112, color, turn)),
  book(196, 92, 92, "s-brand", 38),
  word(240, 70, 60, "?", "s-coral", -14), word(306, 112, 84, "?", "s-brand", 10), word(356, 56, 42, "?", "s-ink", 18));

const exception = () => scene(rays(200, 130),
  s("rect", { class: "s-line s-paper", x: 136, y: 22, width: 128, height: 216, rx: 20 }), s("rect", { class: "s-ink", x: 182, y: 32, width: 36, height: 6, rx: 3 }),
  range(6).map((i) => {
    const [x, y] = [150 + (i % 2) * 52, 50 + Math.floor(i / 2) * 60];
    return i === 5 ? s("g", {}, s("rect", { class: "s-missing", x, y, width: 46, height: 52, rx: 6 }), word(x + 23, y + 38, 32, "?", "s-coral"))
      : s("rect", { class: `s-line ${["s-brand", "s-coral", "s-petal-fill", "s-peach", "s-brand"][i]}`, x, y, width: 46, height: 52, rx: 6 });
  }),
  s("path", { class: "s-line s-petal-fill", d: "M286 26l10 21 23 3-17 16 4 23-20-11-20 11 4-23-17-16 23-3z" }),
  s("path", { class: "s-line s-paper", d: "M20 66q0-26 28-26h52q28 0 28 26t-28 26H88l-8 18-12-18H48q-28 0-28-26z" }), word(74, 74, 24, "Top !", "s-ink", -3));

const mine = () => scene(rays(200, 126, 36),
  s("image", { href: "/assets/brand-house.webp", x: 105, y: 28, width: 190, height: 190 }),
  book(12, 214, 104, "s-brand", -2), book(20, 191, 92, "s-coral", 3), book(284, 214, 104, "s-petal-fill", 2),
  s("g", { transform: "translate(304 126)" }, s("rect", { class: "s-line s-paper", width: 78, height: 70, rx: 10 }),
    [22, 36, 28, 50].map((height, i) => s("rect", { class: i === 3 ? "s-coral" : "s-brand", x: 12 + i * 14, y: 60 - height, width: 10, height, rx: 3 }))),
  s("g", { transform: "translate(22 78)" }, s("circle", { class: "s-line s-read", cx: 32, cy: 32, r: 28 }), s("path", { class: "s-tick", d: "M19 33l9 9 18-19" })),
  petal(96, 34, 20), petal(302, 40, 110), petal(334, 88, 60, .8), petal(70, 190, -30, .8));

const naming = () => scene(
  s("path", { class: "s-line s-coral", d: "M40 34q160-22 320 0v16H40z" }), s("path", { class: "s-rope", d: "M104 48v30M296 48v30" }),
  s("rect", { class: "s-line s-paper", x: 66, y: 76, width: 268, height: 110, rx: 14 }), word(200, 146, 46, "ManaKura", "s-brand"),
  petal(48, 120, 30), petal(346, 132, 150), petal(110, 218, -20), petal(200, 232, 70, .8), petal(296, 214, 200));

const CHAPTERS = [
  { art: problem, title: "Le problème", lines: ["Je cherchais une application pour gérer mes mangas.", "Je n'en trouvais pas : trop compliquées, ou il manquait des informations, comme les statistiques."] },
  { art: exception, title: "L'exception", lines: ["La seule que j'ai vraiment suivie, c'est MangaCollec. Elle est vraiment top.", "Mais il me manquait encore quelque chose."] },
  { art: mine, title: "Alors…", lines: ["… j'ai commencé la mienne.", "Ma collection, mes lectures, mes achats et mes statistiques, au même endroit."] },
  { art: naming, title: "Pourquoi ce nom ?", lines: ["ManaKura, c'est un mot inventé.", "Mana, l'énergie des histoires. Kura, la réserve où on les garde.",
    "Et en cherchant bien : un peu de manga, des fleurs de sakura, et agura, s'asseoir en tailleur pour lire."] },
];

/** Les cinq mots : `color` = jeton identitaire, `build` = les lettres du nom qui le composent. */
const WORDS = [
  { id: "mana", name: "Mana", build: "Mana, les quatre premières lettres", color: "var(--brand-mana)", title: "L'énergie des histoires",
    text: ["Dans les récits fantastiques, le mana est l'énergie que l'on dépense pour agir. Ici, c'est la réserve du personnage : chaque nouvelle histoire en demande un peu, et elle se remplit chaque mois.", "Il ne fait monter aucun niveau : ce sont les tomes, et surtout leur lecture, qui font grandir un personnage."] },
  { id: "manga", name: "Manga", script: "漫画", build: "Man + g + a", color: "var(--brand-manga)", title: "Ce que l'on collectionne",
    text: ["Il ne manque qu'une lettre pour le lire. C'est le cœur de l'application."] },
  { id: "sakura", name: "Sakura", script: "桜", build: "S + akura", color: "var(--brand-sakura)", title: "Une collection qui fleurit",
    text: ["Une collection commence souvent par un seul tome, comme une graine.", "Puis elle grandit au fil des découvertes : à chaque tome, une fleur de plus."] },
  { id: "kura", name: "Kura", script: "蔵", build: "Kura, les quatre dernières lettres", color: "var(--brand-kura)", title: "Le refuge des histoires",
    text: ["Au Japon, un kura est un bâtiment où l'on met à l'abri ce qui compte.", "Ici, c'est votre bibliothèque : rangée, gardée, facile à retrouver."] },
  { id: "agura", name: "Agura", script: "胡座", build: "a + g + ura", color: "var(--brand-agura)", title: "Le plaisir de lire",
    text: ["S'asseoir en tailleur, un manga entre les mains, et ne plus penser à autre chose.", "Collectionner n'est pas une compétition, lire n'est pas une obligation."] },
];
const dot = (w) => h("span", { class: "story-dot", "aria-hidden": "true", vars: { "--dot": w.color } });

/** Un mot à la fois, au toucher ou au clavier ; au départ et en retouchant le mot choisi, les cinq ensemble. */
function Words() {
  const panel = h("div", { class: "story-word", role: "status" });
  const chips = new Map(WORDS.map((w) => [w.id, Chip(w.name, { onClick: () => show(current === w.id ? null : w.id) })]));
  let current;
  function show(id) {
    current = id;
    const w = WORDS.find((x) => x.id === id);
    chips.forEach((chip, key) => chip.setAttribute("aria-pressed", String(key === id)));
    panel.replaceChildren(...(w ? [
      h("h3", {}, dot(w), w.name, w.script ? h("span", { class: "muted", lang: "ja", text: w.script }) : null),
      h("p", { class: "story-build", text: w.build }), h("p", {}, h("strong", { text: `${w.title}.` })), ...w.text.map((text) => h("p", { text }))]
      : [h("ul", { class: "story-all" }, WORDS.map((x) => h("li", {}, dot(x), h("span", {}, h("strong", { text: x.name }), ` · ${x.title.toLowerCase()}`))))]));
  }
  show(null);
  return h("section", { class: "story-part" }, h("h2", { text: "Cinq mots dans un seul" }),
    h("p", { text: "Aucun dictionnaire ne le connaît, et ce n'est pas la traduction d'un mot japonais. Touchez un mot pour savoir ce qu'il y fait." }),
    h("div", { class: "story-words", role: "group", "aria-label": "Les cinq mots du nom" }, [...chips.values()]), panel);
}

const TERMS = [
  ["Le personnage", "Une collection en est un. Ses séries lui donnent un titre, ses lectures des caractéristiques."],
  ["Le butin", "Les tomes possédés : autant d'histoires à découvrir."],
  ["L'expérience", "Un tome possédé donne 1 XP et sa première lecture ajoute 2 XP. Au niveau 100 commence l’Ascendance."],
  ["Le mana", "La réserve du personnage. Chaque nouveau tome en consomme. Elle se remplit chaque mois."],
  ["Les chemins", "Chaque édition en est un. Le premier tome l'ouvre, le dernier paru le mène jusqu'au bout."],
  ["Les pouvoirs", "Chaque série commencée en apprend un : sort, technique ou compétence selon la classe. Il passe du rang E au rang S à mesure que ses tomes sont lus : S quand elle est finie et entièrement lue."],
];
const CLOSING = [
  "Tout commence avec une histoire. Un premier manga, puis l'envie d'en découvrir davantage.",
  "Les tomes s'accumulent, les univers se rencontrent, et une simple bibliothèque devient une collection qui nous ressemble.",
  "ManaKura est le refuge de ces histoires : un endroit où les conserver, les retrouver et suivre le chemin qu'elles nous font parcourir.",
  "À chacun son rythme, à chacun son chemin, à chacun son ManaKura.",
];

export function render(root) {
  useCss("histoire");
  root.append(h("div", { class: "page story" },
    h("header", { class: "story-hero" },
      h("div", { class: "story-petals", "aria-hidden": "true" }, range(6).map(() => h("span"))),
      h("a", { class: "back-link", href: "#/parametres/aide", text: "‹ Aide et diagnostic" }),
      h("span", { class: "brand-logo story-logo" }),
      h("p", { class: "story-kicker", text: "Page secrète" }),
      h("h1", { text: "L'histoire" }),
      h("p", { class: "story-lead", text: "Bien trouvé ! Voici comment tout a commencé." })),
    h("ol", { class: "story-chapters" }, CHAPTERS.map((chapter, i) => h("li", { class: "story-chapter" },
      h("div", { class: "story-frame" }, chapter.art()),
      h("div", { class: "story-text" },
        h("p", { class: "story-num", text: `Chapitre ${i + 1}` }),
        h("h2", { text: chapter.title }),
        chapter.lines.map((text) => h("p", { text })))))),
    Words(),
    h("section", { class: "story-part" }, h("h2", { text: "Ayumi, le chemin" }),
      h("p", {}, "Un sixième mot a inspiré ce nom sans s'y cacher : ", h("em", { text: "ayumi" }), " ", h("span", { lang: "ja", text: "歩み" }), ", la marche, l'avancée pas à pas."),
      h("p", { text: "C'est le fil entre les autres : les tomes qui se suivent, les séries que l'on complète, les lectures dont on se souvient. Il a sa page, Personnage › Parcours." })),
    h("section", { class: "story-part" }, h("h2", { text: "Un personnage, sans course" }),
      h("p", { text: "ManaKura dit ce que fait l'application, et ce qu'il en reste quand on referme un tome." }),
      h("dl", { class: "story-terms" }, TERMS.map(([term, text]) => h("div", {}, h("dt", { text: term }), h("dd", { text })))),
      h("p", { text: "Ni classement, ni jours à enchaîner. Une pile à lire n'est pas un retard : des histoires vous attendent." })),
    h("section", { class: "story-close", "aria-label": "Pour finir" }, CLOSING.map((text) => h("p", { text })),
      h("p", { class: "story-sign", text: "Cultivez votre passion. Préservez vos histoires." })),
    h("div", { class: "story-end" }, Button({ label: "Retour à ma collection", icon: "books", variant: "primary", href: "#/collection" }))));
}

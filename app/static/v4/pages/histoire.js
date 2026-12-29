/* L'histoire de l'application — #/histoire. Page cachée : aucun menu n'y mène, seulement cinq appuis sur le numéro de version
   (Paramètres › Aide et diagnostic › À propos). Quatre chapitres illustrés ; les dessins prennent les couleurs du thème.
   Le dernier attend le choix du nom : compléter CHAPTERS suffit. */

import { Button, h } from "../core/ui.js";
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
  s("image", { href: "/assets/brand-symbol.png", x: 105, y: 28, width: 190, height: 190 }),
  book(12, 214, 104, "s-brand", -2), book(20, 191, 92, "s-coral", 3), book(284, 214, 104, "s-petal-fill", 2),
  s("g", { transform: "translate(304 126)" }, s("rect", { class: "s-line s-paper", width: 78, height: 70, rx: 10 }),
    [22, 36, 28, 50].map((height, i) => s("rect", { class: i === 3 ? "s-coral" : "s-brand", x: 12 + i * 14, y: 60 - height, width: 10, height, rx: 3 }))),
  s("g", { transform: "translate(22 78)" }, s("circle", { class: "s-line s-read", cx: 32, cy: 32, r: 28 }), s("path", { class: "s-tick", d: "M19 33l9 9 18-19" })),
  petal(96, 34, 20), petal(302, 40, 110), petal(334, 88, 60, .8), petal(70, 190, -30, .8));

const naming = () => scene(
  s("path", { class: "s-line s-coral", d: "M40 34q160-22 320 0v16H40z" }), s("path", { class: "s-rope", d: "M104 48v30M296 48v30" }),
  s("rect", { class: "s-line s-paper", x: 66, y: 76, width: 268, height: 110, rx: 14 }), s("rect", { class: "s-missing", x: 80, y: 90, width: 240, height: 82, rx: 8 }),
  word(140, 156, 68, "?", "s-brand", -8), word(200, 158, 84, "?", "s-coral"), word(262, 156, 68, "?", "s-brand", 8),
  petal(48, 120, 30), petal(346, 132, 150), petal(110, 218, -20), petal(200, 232, 70, .8), petal(296, 214, 200));

const CHAPTERS = [
  { art: problem, title: "Le problème", lines: ["Je cherchais une application pour gérer mes mangas.", "Je n'en trouvais pas : trop compliquées, ou il manquait des informations, comme les statistiques."] },
  { art: exception, title: "L'exception", lines: ["La seule que j'ai vraiment suivie, c'est MangaCollec. Elle est vraiment top.", "Mais il me manquait encore quelque chose."] },
  { art: mine, title: "Alors…", lines: ["… j'ai commencé la mienne.", "Ma collection, mes lectures, mes achats et mes statistiques, au même endroit."] },
  { art: naming, title: "Pourquoi ce nom ?", lines: ["Ça, c'est pour le prochain chapitre."], next: true },
];

export function render(root) {
  useCss("histoire");
  root.append(h("div", { class: "page story" },
    h("header", { class: "story-hero" },
      h("div", { class: "story-petals", "aria-hidden": "true" }, range(9).map(() => h("span"))),
      h("a", { class: "back-link", href: "#/parametres/aide", text: "‹ Aide et diagnostic" }),
      h("img", { class: "story-logo", src: "/assets/brand-symbol.png", alt: "", width: 160, height: 160 }),
      h("p", { class: "story-kicker", text: "Page secrète" }),
      h("h1", { text: "L'histoire" }),
      h("p", { class: "story-lead", text: "Bien trouvé ! Voici comment tout a commencé." })),
    h("ol", { class: "story-chapters" }, CHAPTERS.map((chapter, i) => h("li", { class: ["story-chapter", chapter.next && "is-next"] },
      h("div", { class: "story-frame" }, chapter.art()),
      h("div", { class: "story-text" },
        h("p", { class: "story-num", text: `Chapitre ${i + 1}` }),
        h("h2", { text: chapter.title }),
        chapter.lines.map((text) => h("p", { text })),
        chapter.next ? h("p", { class: "story-next", text: "À suivre…" }) : null)))),
    h("div", { class: "story-end" }, Button({ label: "Retour à ma collection", icon: "books", variant: "primary", href: "#/collection" }))));
}

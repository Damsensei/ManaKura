/* L'histoire de l'application — #/histoire. Page cachée : aucun menu n'y mène, seulement cinq appuis sur le numéro de version
   (Paramètres › Aide et diagnostic › À propos). Le dernier chapitre attend le choix du nom : compléter CHAPTERS suffit. */

import { PageHead, h } from "../core/ui.js";
import { useCss } from "./collection-shared.js";

const CHAPTERS = [
  { title: "Le problème", lines: ["Je cherchais une application pour gérer mes mangas.", "Je n'en trouvais pas : trop compliquées, ou il manquait des informations, comme les statistiques."] },
  { title: "L'exception", lines: ["La seule que j'ai vraiment suivie, c'est MangaCollec. Elle est vraiment top.", "Mais il me manquait encore quelque chose."] },
  { title: "Alors…", lines: ["… j'ai commencé la mienne.", "Ma collection, mes lectures, mes achats et mes statistiques, au même endroit."] },
  { title: "Pourquoi ce nom ?", lines: ["Ça, c'est pour le prochain chapitre."], next: true },
];

export function render(root) {
  useCss("histoire");
  root.append(h("div", { class: "page histoire" },
    PageHead({ title: "L'histoire", back: { href: "#/parametres/aide", label: "Aide et diagnostic" } }),
    h("p", { class: "muted", text: "Vous avez trouvé la page cachée. Voici comment tout a commencé." }),
    h("ol", { class: "histoire-planche" }, CHAPTERS.map((chapter, i) => h("li", { class: ["histoire-case", chapter.next && "is-next"] },
      h("p", { class: "histoire-num", text: `Chapitre ${i + 1}` }),
      h("h2", { class: "histoire-title", text: chapter.title }),
      chapter.lines.map((text) => h("p", { text })),
      chapter.next ? h("p", { class: "histoire-suite", text: "À suivre…" }) : null)))));
}

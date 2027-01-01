/* Paramètres › Lexique : les mots de l'application, expliqués en une ou deux phrases. Recherche et thèmes, sans serveur : marche hors ligne.
   `#/parametres/lexique?theme=personnage` ouvre un thème. Un Viewer ne voit ni les achats, ni le vocabulaire de la lecture et du mana.
   Règles du personnage : docs/personnage/README.md ; les changer là-bas demande de relire ce fichier. */

import { isViewer } from "../core/collections.js";
import { normalize } from "../core/search.js";
import { Chip, Legend, h, icon, input } from "../core/ui.js";
import { useCss } from "./collection-shared.js";

// [mot, explication, true si un Viewer peut le rencontrer]
const THEMES = [
  { id: "personnage", label: "Personnage", icon: "character", intro: "Chaque collection est un personnage de jeu : il grandit avec vos tomes et vos lectures.", words: [
    ["Personnage", "Votre collection, vue comme un héros. Une collection, un personnage.", true],
    ["Butin", "Tous les tomes que vous possédez.", true],
    ["XP (expérience)", "Ce qui fait monter de niveau : 1 XP par tome possédé, et 2 XP de plus quand vous le lisez pour la première fois. Le relire ne rapporte rien."],
    ["Niveau", "Il monte avec l'XP. Le niveau 100, le dernier, s'atteint à 3 000 XP."],
    ["Ascendance", "La suite du niveau 100 : un rang de plus tous les 150 XP, sans limite."],
    ["Mana", "L'énergie du personnage. Chaque nouveau tome en consomme. La réserve se remplit le premier jour du mois et grandit avec le niveau."],
    ["Potion de mana", "Prise quand la réserve est vide et qu'un nouveau tome arrive. Le parcours s'en souvient."],
    ["Titre, classe", "Le métier du personnage, comme « Conteur itinérant ». Il dépend des genres et du public de vos séries. « Pourquoi ce titre ? », en bas de la fiche, l'explique.", true],
    ["Famille", "Combat, Protection, Soin, Soutien, Magie, Exploration, Agilité, Tactique ou Savoir. Elle vient des genres et décide du portrait.", true],
    ["Caractéristiques", "Force, Défense, Cœur, Magie, Agilité et Savoir : le profil de vos tomes, selon leurs genres.", true],
    ["Voie", "Le chemin propre à la famille du personnage, comme Harmonie pour le Soutien. Elle peut changer jusqu'au niveau 100."],
    ["Consacrer sa voie", "Au niveau 100, garder son titre et son portrait, même si la collection change ensuite."],
    ["Renaissance", "Choisir une nouvelle voie après en avoir consacré une. Niveau, esprits et hauts faits restent."],
    ["Invocation, esprit", "Une édition dont vous avez lu au moins un tome possédé. Elle devient un esprit qui accompagne le personnage."],
    ["Rang (E à S)", "La force d'un esprit, selon ses tomes lus : E dès 1, D dès 2, C dès 3, B dès 6, A dès 11. S quand la série est finie et que vous avez tout, et tout lu."],
    ["En apprentissage", "L'esprit peut encore progresser : la série continue, ou il vous reste des tomes à lire."],
    ["Expert", "Le rang S : série finie, entièrement possédée et lue."],
    ["Technique", "Le pouvoir d'un esprit. Il change à chaque rang."],
    ["Cercle, équipe", "Vos cinq esprits les plus puissants."],
    ["Résonance", "Trois esprits du cercle de la même famille. À quatre : Harmonie. À cinq : Symbiose."],
    ["Grimoire", "La liste de tous vos esprits, classés par rang."],
    ["Haut fait", "Une distinction gagnée une fois pour toutes, comme « Cent histoires » pour 100 tomes lus."],
    ["Quête", "Une lecture proposée parmi les tomes que vous avez déjà. Aucune n'est obligatoire."],
    ["Chemin ouvert", "Vous avez tous les tomes parus d'une édition, et il vous en reste à lire."],
    ["Parcours", "L'histoire de la collection, à la date de chaque geste : ajouts, lectures, rangs, hauts faits."],
    ["Voie libre", "Dans le parcours : pas encore assez de lectures, ou aucun public ne domine."],
  ] },
  { id: "collection", label: "Collection", icon: "books", legend: true, intro: "La forme d'une case dit si vous avez le tome, son icône si vous l'avez lu.", words: [
    ["Série", "Une œuvre, avec toutes ses éditions.", true],
    ["Déplacer", "Faire passer une série dans une autre de vos collections, avec ses tomes, lectures et achats."],
    ["Édition", "Une version d'une série : simple, perfect, collector… Chacune a ses propres tomes.", true],
    ["Tome", "Un volume d'une édition.", true],
    ["Coffret", "Plusieurs tomes vendus ensemble, dans une boîte.", true],
    ["Exemplaire", "Un objet précis sur votre étagère. Vous pouvez en avoir deux du même tome."],
    ["Doublon", "Un exemplaire en plus, ou une série possédée en plusieurs éditions."],
    ["Édition suivie", "Une édition que vous voulez compléter : ses tomes absents comptent comme manquants."],
    ["Manquant", "Un tome déjà paru, d'une édition suivie, que vous n'avez pas.", true],
    ["Commandé, précommandé", "Acheté mais pas encore reçu. Précommandé : il n'est pas encore sorti."],
    ["En autre édition", "Vous avez déjà ce tome dans une autre édition : il n'est ni manquant, ni proposé à l'achat."],
    ["Prêté", "Le tome est à vous, mais chez quelqu'un d'autre."],
    ["Démographie", "Le public visé au Japon : shōnen (adolescents), shōjo (adolescentes), seinen (hommes adultes), josei (femmes adultes), kodomo (enfants).", true],
    ["ISBN", "Le numéro sous le code-barres d'un livre. Il identifie une édition précise."],
  ] },
  { id: "lecture", label: "Lecture", icon: "book-open", reader: true, words: [
    ["Lu", "Vous avez lu ce tome, qu'il soit à vous ou emprunté. Seuls les tomes possédés comptent pour le personnage."],
    ["À lire", "Vos tomes possédés pas encore lus, avec la pile que vous rangez dans l'ordre voulu."],
    ["Pas commencée", "Une série que vous possédez et dont aucun tome n'est lu."],
    ["Lu jusqu'au…", "Coche d'un coup tous les tomes jusqu'au numéro choisi."],
  ] },
  { id: "achats", label: "Achats", icon: "cart", reader: true, words: [
    ["Ma liste", "Les tomes que vous comptez acheter, et vos commandes en cours."],
    ["Envies", "Ce que vous aimeriez avoir un jour, sans compter dans le budget."],
    ["Payé", "Ce que vous avez réellement dépensé."],
    ["Engagé", "Commandé ou précommandé, pas encore payé."],
    ["Reste à dépenser", "Le budget du mois, moins ce qui est payé et engagé."],
    ["Report", "Ce qui reste d'un mois s'ajoute au suivant, si vous le choisissez."],
    ["Valeur estimée", "Un ordre de grandeur du prix de vos tomes. Il ne se mélange jamais avec ce que vous avez payé."],
    ["Alerte occasion", "Vous fixez un prix maximal, ManaKura signale une occasion à ce prix ou moins."],
  ] },
  { id: "partage", label: "Partage et données", icon: "share", words: [
    ["Admin", "Gère le serveur, les comptes et les collections.", true],
    ["Utilisateur", "Consulte et modifie les collections qu'on lui a ouvertes.", true],
    ["Viewer", "Consulte seulement : les séries et les tomes, jamais les dépenses.", true],
    ["Lien public", "Une adresse à envoyer : elle montre la collection sans compte, et sans les dépenses."],
    ["Collection archivée, au repos", "Gardée, mais en lecture seule.", true],
    ["Serveur", "L'ordinateur qui garde vos collections et les rend accessibles à plusieurs appareils. Facultatif sur téléphone.", true],
    ["Synchronisation", "Le téléphone et le serveur échangent leurs changements, dans les deux sens.", true],
    ["Connecteur", "Une source extérieure : résumés, couvertures, prix, import d'une collection. La plupart peuvent se couper."],
    ["Écart", "Deux sources ne disent pas la même chose : vous choisissez laquelle garder."],
    ["Sauvegarde", "Une copie complète, à ranger ailleurs que sur l'appareil."],
    ["Point de retour", "L'état d'avant une restauration, pour revenir en arrière."],
  ] },
];

export function renderGlossary(_redraw, params) {
  useCss("lexique");
  const viewer = isViewer();
  const themes = THEMES.filter((t) => !viewer || !t.reader).map((t) => ({ ...t, words: t.words.filter((w) => !viewer || w[2]) }));
  let theme = themes.some((t) => t.id === params?.query?.theme) ? params.query.theme : null;
  const search = input({ type: "search", placeholder: "Chercher un mot", "aria-label": "Chercher un mot", autocomplete: "off", on: { input: () => draw() } });
  const chips = [[null, "Tout"], ...themes.map((t) => [t.id, t.label])].map(([id, label]) => [id, Chip(label, { onClick: () => { theme = id; draw(); } })]);
  const list = h("div", { class: "glossary" });
  const count = h("p", { class: "sr-only", role: "status" });
  function draw() {
    const words = normalize(search.value).split(/\s+/).filter(Boolean);
    const match = ([term, text]) => { const all = normalize(`${term} ${text}`); return words.every((w) => all.includes(w)); };
    // Une recherche porte sur tout le lexique : on ne sait pas toujours à quel thème un mot appartient.
    const shown = themes.filter((t) => words.length || !theme || t.id === theme).map((t) => ({ ...t, words: t.words.filter(match) })).filter((t) => t.words.length);
    chips.forEach(([id, chip]) => chip.setAttribute("aria-pressed", String(!words.length && id === theme)));
    const total = shown.reduce((n, t) => n + t.words.length, 0);
    count.textContent = words.length ? `${total} mot${total > 1 ? "s" : ""} trouvé${total > 1 ? "s" : ""}` : "";
    list.replaceChildren(...(shown.length ? shown.map((t) => h("section", { class: "card stack", "aria-labelledby": `lexique-${t.id}` },
      h("h3", { id: `lexique-${t.id}`, class: "glossary-title" }, icon(t.icon), t.label),
      !words.length && t.intro ? h("p", { class: "muted", text: t.intro }) : null,
      !words.length && t.legend && !viewer ? Legend() : null,
      h("dl", { class: "glossary-words" }, t.words.map(([term, text]) => h("div", {}, h("dt", { text: term }), h("dd", { text }))))))
      : [h("p", { class: "muted", text: `Aucun mot pour « ${search.value.trim()} ».` })]));
  }
  draw();
  return [h("div", { class: "glossary-tools" }, search, h("div", { class: "glossary-themes", role: "group", "aria-label": "Thèmes" }, chips.map(([, chip]) => chip))), count, list];
}

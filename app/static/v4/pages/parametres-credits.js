/* Paramètres › Crédits : à qui l'on doit les dessins, les polices, les informations et les logiciels. Sans serveur : marche hors ligne.
   Les auteurs des dessins sont lus dans glyphs/*.json : un dessin changé (tools/illustrations.py) met cette page à jour seul.
   Ajouter une source, une police ou une dépendance : l'ajouter ici (docs/CONNECTORS.md, requirements.txt, android/app/build.gradle.kts). */

import { isApp } from "../core/android.js";
import { num } from "../core/format.js";
import { glyphs } from "../core/glyphs.js";
import { h } from "../core/ui.js";
import { useCss } from "./collection-shared.js";
import { card } from "./parametres-common.js";
import { external } from "./serie-reference.js";

// [nom, adresse, ce qu'on lui doit]
const SOURCES = [
  ["Bibliothèque nationale de France", "https://catalogue.bnf.fr", "Prix éditeur et informations des livres, d'après son catalogue général."],
  ["AniList", "https://anilist.co", "Recherche de séries, résumés, genres, notes, personnages et auteurs."],
  ["MangaUpdates", "https://www.mangaupdates.com", "Notes de référence et informations des séries."],
  ["Wikipédia", "https://fr.wikipedia.org", "Résumés en français, sous licence CC BY-SA."],
  ["Open Library", "https://openlibrary.org", "Reconnaissance des livres par leur ISBN."],
  ["Google Books", "https://books.google.com", "Reconnaissance des livres par leur ISBN, résumés et prix catalogue."],
  ["MangaCollec", "https://www.mangacollec.com", "Import d'une collection publique."],
  ["eBay", "https://www.ebay.fr", "Prix d'occasion constatés."],
  ["Manga-Sanctuary, Bédéthèque, Manga-News", null, "De simples liens de recherche : rien n'y est lu."],
];
const FONTS = [
  ["Nunito", "https://github.com/googlefonts/nunito", "Titres. The Nunito Project Authors, licence SIL OFL 1.1."],
  ["Inter", "https://rsms.me/inter/", "Textes. The Inter Project Authors, licence SIL OFL 1.1."],
];
const SOFTWARE = [
  ["Python", "https://www.python.org", "Le langage du serveur. Licence PSF."],
  ["SQLite", "https://www.sqlite.org", "La base de données. Domaine public."],
  ["FastAPI, Starlette, Pydantic, Uvicorn", "https://fastapi.tiangolo.com", "Le serveur web. Licences MIT et BSD."],
  ["openpyxl", "https://openpyxl.readthedocs.io", "Lecture et écriture des fichiers Excel. Licence MIT."],
  ["PyNaCl, cryptography", "https://cryptography.io", "Sauvegardes chiffrées et vérification de l'application Android. Licences Apache 2.0 et BSD."],
  ["tzdata", "https://github.com/python/tzdata", "Fuseaux horaires. Licence Apache 2.0."],
];
const ANDROID = [
  ["Chaquopy", "https://chaquo.com/chaquopy/", "Python dans l'application Android. Licence MIT."],
  ["ZXing", "https://github.com/zxing/zxing", "Lecture des codes-barres. Licence Apache 2.0."],
  ["AndroidX", "https://developer.android.com/jetpack/androidx", "Composants Android. Licence Apache 2.0."],
];

/** Dans une phrase : sans icône, elle couperait la ligne. */
const link = (href, text) => h("a", { href, text, target: "_blank", rel: "noopener noreferrer" });
const list = (items) => h("dl", { class: "credits-list" }, items.map(([name, url, text]) => h("div", {}, h("dt", {}, url ? external(url, name) : name), h("dd", { text }))));

/** [auteur, nombre de dessins], du plus présent au moins présent. */
async function illustrators() {
  const count = new Map();
  const walk = (value) => {
    if (value?.auteur) count.set(value.auteur, (count.get(value.auteur) || 0) + 1);
    else if (value && typeof value === "object") Object.values(value).forEach(walk);
  };
  (await Promise.all([glyphs("pouvoirs"), glyphs("lexique")])).forEach(walk);
  return [...count].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "fr"));
}

export async function renderCredits() {
  await useCss("lexique");
  const artists = await illustrators();
  const total = artists.reduce((n, [, drawings]) => n + drawings, 0);
  return [
    card("Illustrations", "Les dessins des pouvoirs, des caractéristiques et du lexique.",
      h("p", {}, total ? `${num(total)} dessins de ` : "Dessins de ", link("https://game-icons.net", "game-icons.net"), ", sous licence ", link("https://creativecommons.org/licenses/by/3.0/deed.fr", "CC BY 3.0"), ". Leurs couleurs ont été adaptées à ManaKura."),
      artists.length ? list(artists.map(([name, drawings]) => [name, null, `${num(drawings)} dessin${drawings > 1 ? "s" : ""}`])) : null,
      h("p", { class: "muted", text: "Les portraits des personnages ont été créés pour ManaKura avec ChatGPT." })),
    card("Sources d'information", "Une source n'est utilisée que si vous l'activez dans Connecteurs ; seule la BnF est toujours active. Aucune n'est partenaire de ManaKura.", list(SOURCES)),
    card("Polices", null, list(FONTS)),
    card("Logiciels libres", "ManaKura est construit avec eux.", list(isApp ? [...SOFTWARE, ...ANDROID] : SOFTWARE), isApp ? null : h("p", { class: "muted small", text: "L'application Android utilise aussi Chaquopy (MIT), ZXing et AndroidX (Apache 2.0)." })),
    h("p", { class: "muted small", text: "Les titres, couvertures et résumés des mangas appartiennent à leurs auteurs et éditeurs." }),
  ];
}

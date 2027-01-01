/* Dessins des pouvoirs, des caractéristiques et du lexique (glyphs/*.json, produits par tools/illustrations.py depuis game-icons.net,
   CC BY 3.0 ; auteurs : Paramètres › Crédits). Un décor : toujours `aria-hidden`, et la place reste vide si le fichier manque. */

import { COLLECTION_HEADER, collectionId, request } from "./api.js";
import { h } from "./ui.js";

const NS = "http://www.w3.org/2000/svg";
const files = new Map(); // nom → contenu lu, ou promesse

/** Contenu de glyphs/<name>.json, ou null. Un échec n'est pas gardé : l'affichage suivant réessaie. */
export function glyphs(name) {
  if (!files.has(name)) files.set(name, request(`/assets/v4/glyphs/${name}.json`, { noQueue: true, headers: { [COLLECTION_HEADER]: collectionId() || "" } }).then((r) => r.json())
    .then((value) => { files.set(name, value); return value; }, () => { files.delete(name); return null; }));
  return Promise.resolve(files.get(name));
}

/** Dessin d'après son chemin dans le fichier : Glyph("pouvoirs", "a09", "S"), Glyph("lexique", "mots", "mana"). */
export function Glyph(name, ...path) {
  const host = h("span", { class: "glyph", "aria-hidden": "true" });
  const fill = (value) => {
    const found = path.reduce((at, key) => at?.[key], value);
    if (!found?.d) return;
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 512 512");
    const line = document.createElementNS(NS, "path");
    line.setAttribute("d", found.d);
    svg.append(line);
    host.replaceChildren(svg);
  };
  const known = files.get(name);
  if (known && !(known instanceof Promise)) fill(known); else glyphs(name).then(fill);
  return host;
}

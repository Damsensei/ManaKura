/* Ce que veulent dire les caractéristiques et d'où viennent leurs points : même texte sur la fiche du personnage et dans le lexique.
   Les genres viennent des matrices (core/traits.js, traitSources) : changer une règle change ce texte. */

import { Glyph } from "../core/glyphs.js";
import { h } from "../core/ui.js";

/** `counted` : « lus », ou « possédés » pour un Viewer. */
export function TraitGuide(sources, counted) {
  return h("div", { class: "trait-guide-body" },
    h("dl", {}, sources.map((t) => h("div", { dataset: { trait: t.id } }, Glyph("lexique", "caracteristiques", t.id),
      h("dt", { text: t.label }), h("dd", {}, t.meaning, h("small", { text: t.genres.join(", ") || t.families.join(", ") }))))),
    h("p", { text: `Chaque tome ${counted.replace(/s$/, "")} vaut 1 point, donné à la caractéristique du genre de sa série. Plusieurs genres se le partagent : un tome Action et Fantasy donne une moitié en Force, l'autre en Magie. Un genre précis, comme Samouraï, compte double face à un genre large, comme Fantasy.` }),
    h("p", { text: "Une série sans genre connu ne donne pas de point. Le total est arrondi." }));
}

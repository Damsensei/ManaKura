/* Portrait d'un personnage : une silhouette encapuchonnée dont la coiffe et l'objet disent la famille de sa classe (03-titres.json),
   et son compagnon quand un titre en plus en donne un. Dessin SVG coloré par les jetons (components.css, bloc « Personnage »).
   Le portrait local dépend de la famille et du style. En cas d’échec, le dessin reste visible. */

import { h } from "./ui.js";

const NS = "http://www.w3.org/2000/svg";
/** Cercle écrit comme un tracé : tout le dessin tient en paires [classe, tracé]. */
const o = (x, y, r, ry = r) => `M${x - r} ${y}a${r} ${ry} 0 1 0 ${r * 2} 0a${r} ${ry} 0 1 0 ${-r * 2} 0Z`;
const star = (x, y, r) => `M${x} ${y - r}Q${x + r * .18} ${y - r * .18} ${x + r} ${y}Q${x + r * .18} ${y + r * .18} ${x} ${y + r}Q${x - r * .18} ${y + r * .18} ${x - r} ${y}Q${x - r * .18} ${y - r * .18} ${x} ${y - r}Z`;
const leaf = (x, y, w, t) => `M${x} ${y}q${w * .1} ${-t} ${w} ${-t * .9}q${-w * .1} ${t} ${-w} ${t * .9}Z`;

const HOOD = [["hood", "M120 76C76 76 60 114 62 152C64 190 88 210 120 210C152 210 176 190 178 152C180 114 164 76 120 76Z"], ["shade", "M120 76C164 76 180 114 178 152C176 190 152 210 120 210C146 196 160 176 160 148C160 114 146 88 120 76Z"]];
const FACE = [["ink", o(120, 156, 42, 38)], ["eye", o(103, 156, 7, 11)], ["eye", o(137, 156, 7, 11)]];
const BODY = [["cloak", "M40 304C42 240 74 200 120 200C166 200 198 240 200 304Z"], ["shade", "M120 200C166 200 198 240 200 304H150C156 262 148 222 120 200Z"]];
const SCARF = [["light", "M78 190C92 210 148 210 162 190C172 200 172 214 160 220C138 232 102 232 80 220C68 214 68 200 78 190Z"]];

/** back : derrière la silhouette ; head : sur la tête ; front : devant. */
const LOOKS = {
  combat: {
    back: [["l-gold", "M52 262L186 64"], ["l-steel", "M60 250L190 58"], ["l-gold", "M188 262L54 64"], ["l-steel", "M180 250L50 58"]],
    head: [["aura", "M60 138C58 92 84 68 120 68C156 68 182 92 180 138C164 122 144 116 120 116C96 116 76 122 60 138Z"], ["cloak", "M60 134L42 158C54 164 64 162 70 152ZM180 134L198 158C186 164 176 162 170 152Z"],
      ["gold", "M120 104C96 102 74 72 72 30C86 62 104 78 120 80C136 78 154 62 168 30C166 72 144 102 120 104Z"], ["light", o(120, 98, 11)]],
    front: [["gold", "M88 246L120 236L152 246L146 262L120 254L94 262Z"], ["l-gold", "M92 276L120 266L148 276"]],
  },
  protection: {
    back: [["aura", "M120 74C112 46 124 26 152 22C144 34 150 40 164 42C150 50 138 58 132 76Z"]],
    head: [["steel", "M62 152C58 96 84 70 120 70C156 70 182 96 178 152L164 140C150 130 90 130 76 140Z"], ["gold", "M114 70H126V134H114Z"], ["gold", "M74 138C92 126 148 126 166 138V146C148 134 92 134 74 146Z"]],
    front: [["gold", "M120 206C138 220 158 224 178 222C180 262 162 288 120 306C78 288 60 262 62 222C82 224 102 220 120 206Z"], ["aura", "M120 218C136 229 152 232 167 231C167 262 152 282 120 296C88 282 73 262 73 231C88 232 104 229 120 218Z"], ["white", star(120, 256, 26)]],
  },
  soin: {
    back: [["l-gold", o(120, 58, 46, 12)], ["l-wood", "M196 300V110"], ["light", leaf(196, 116, 30, 26)], ["aura", leaf(196, 128, -32, 26)], ["white", o(196, 96, 8)]],
    head: [["light", leaf(120, 92, 34, 24)], ["light", leaf(120, 92, -34, 24)], ["gold", leaf(148, 98, 26, 12)], ["gold", leaf(92, 98, -26, 12)], ["white", o(120, 90, 8)]],
    front: [["white", "M120 288C96 272 88 260 92 248C97 236 114 236 120 250C126 236 143 236 148 248C152 260 144 272 120 288Z"], ["light", leaf(120, 240, 22, 14)]],
  },
  soutien: {
    back: [["light", "M150 84C176 72 188 48 184 22C164 32 148 54 142 82Z"], ["l-gold", "M148 84C160 70 172 52 180 30"]],
    head: [["aura", "M58 112C54 82 88 62 128 64C164 66 186 84 180 106C160 92 92 94 58 112Z"], ["gold", "M62 114C92 98 150 96 178 108V118C150 106 92 108 62 124Z"]],
    front: [["l-wood", "M128 250L204 186"], ["gold", "M52 268C52 244 76 232 96 238C112 226 138 234 140 254C142 280 120 300 94 300C68 300 52 288 52 268Z"], ["ink", o(104, 264, 13)], ["l-white", "M76 278L198 190M82 286L204 196"], ["gold", "M196 176L216 176L214 196L200 200Z"]],
  },
  magie: {
    back: [["l-wood", "M200 304V120"], ["light", o(200, 104, 20)], ["white", o(194, 98, 6)], ["l-gold", "M180 122C176 96 184 82 200 78C216 82 224 96 220 122"]],
    head: [["aura", "M70 120C84 76 92 42 134 12C150 8 164 18 168 34C156 30 148 34 148 44C150 76 162 98 172 120Z"], ["shade", "M134 12C150 8 164 18 168 34C156 30 148 34 148 44C150 76 162 98 172 120H134C136 80 124 50 134 12Z"],
      ["gold", "M70 118C92 104 150 104 172 118L168 102C146 92 98 92 76 102Z"], ["aura", "M28 134C48 108 192 108 212 134C188 126 52 126 28 134Z"], ["cloak", "M28 134C52 126 188 126 212 134C190 144 50 144 28 134Z"], ["white", star(122, 74, 13)]],
    front: [["gold", star(120, 252, 20)], ["l-gold", o(120, 252, 27)]],
  },
  exploration: {
    back: [["l-wood", "M44 304L58 120"], ["l-gold", "M58 124C74 118 82 126 80 140"], ["gold", "M68 140H92L96 172H64Z"], ["white", o(80, 158, 8)], ["light", "M176 196L196 188L222 262L202 270Z"], ["l-gold", "M183 216L203 208M195 250L215 242"]],
    head: [["gold", "M120 50L212 128C170 140 70 140 28 128Z"], ["shade", "M120 50L212 128C190 134 160 137 134 137Z"], ["l-wood", "M120 50L84 134M120 50L156 134M74 90C96 98 144 98 166 90"], ["aura", "M28 128C70 140 170 140 212 128C196 148 44 148 28 128Z"]],
    front: [["white", o(120, 256, 22)], ["ink", o(120, 256, 17)], ["aura", "M120 242L126 256H114Z"], ["white", "M120 270L114 256H126Z"]],
  },
  agilite: {
    back: [["light", "M150 208C190 196 210 168 236 172C222 184 226 196 236 206C206 206 190 232 156 230Z"], ["aura", "M150 214C184 222 200 252 228 262C212 268 208 276 210 288C184 276 166 246 148 234Z"], ["l-gold", "M58 244L30 92"]],
    head: [["aura", "M62 138C60 116 72 96 84 92H156C168 96 180 116 178 138C150 122 90 122 62 138Z"], ["steel", "M88 98H152L156 122C140 116 100 116 84 122Z"], ["ink", star(120, 109, 10)], ["hood", "M80 168C100 178 140 178 160 168C158 190 142 200 120 200C98 200 82 190 80 168Z"]],
    front: [["steel", star(120, 256, 32)], ["ink", o(120, 256, 7)]],
  },
  tactique: {
    // Masque de renard relevé sur le front.
    back: [["l-gold", "M64 112C44 124 40 142 48 160M176 112C196 124 200 142 192 160"], ["light", star(40, 76, 13)], ["light", star(198, 62, 10)]],
    head: [["white", "M120 132C96 128 78 108 76 84L72 40L104 62H136L168 40L164 84C162 108 144 128 120 132Z"], ["aura", "M80 54L98 66L82 78ZM160 54L142 66L158 78Z"], ["ink", "M92 90C100 84 108 88 112 98C104 100 96 98 92 90ZM148 90C140 84 132 88 128 98C136 100 144 98 148 90Z"],
      ["aura", "M120 62L126 76L120 88L114 76Z"], ["ink", o(120, 122, 5, 4)], ["l-aura", "M84 106L98 110M156 106L142 110"]],
    front: [["light", "M120 300L56 262C66 232 92 216 120 216C148 216 174 232 184 262Z"], ["aura", "M120 300L82 277C90 262 104 254 120 254C136 254 150 262 158 277Z"], ["l-ink", "M120 300L72 242M120 300L94 224M120 300V216M120 300L146 224M120 300L168 242"], ["gold", o(120, 298, 9)]],
  },
  savoir: {
    back: [["l-gold", o(196, 82, 20)], ["l-gold", "M196 54V60M196 104V110M168 82H174M218 82H224M176 62L181 67M211 97L216 102M176 102L181 97M211 67L216 62"], ["gold", o(196, 82, 7)], ["light", star(44, 84, 16)]],
    head: [["aura", "M120 54L196 84L120 114L44 84Z"], ["cloak", "M84 100V118C98 130 142 130 156 118V100L120 114Z"], ["l-gold", "M120 84L178 92V122"], ["gold", o(178, 126, 6)], ["l-gold", `${o(103, 156, 17)}${o(137, 156, 17)}`]],
    front: [["white", "M120 244C100 228 72 226 48 234V288C72 280 100 282 120 298C140 282 168 280 192 288V234C168 226 140 228 120 244Z"], ["l-aura", "M62 250C78 246 94 250 108 258M62 264C78 260 94 264 108 272M178 250C162 246 146 250 132 258M178 264C162 260 146 264 132 272"], ["l-ink", "M120 244V298"]],
  },
  // Apprenti, Aventurier, règles absentes : un débutant et son premier tome.
  aucune: {
    back: [["light", star(50, 90, 14)], ["gold", star(192, 74, 10)]],
    head: [["l-wood", "M120 78V58"], ["gold", leaf(120, 60, 30, 26)], ["light", leaf(120, 60, -30, 26)]],
    front: [["gold", "M84 232H150C156 232 160 236 160 242V300H84C78 300 74 296 74 290V242C74 236 78 232 84 232Z"], ["aura", "M92 232H150C156 232 160 236 160 242V300H92Z"], ["white", star(126, 264, 17)]],
  },
};
const CAT = [["l-steel", "M222 292C236 284 236 262 226 256"], ["steel", "M170 302C168 276 178 262 194 262C212 262 222 276 220 302Z"], ["steel", "M172 250L174 224L188 234H204L218 224L220 250C220 264 208 272 196 272C184 272 172 264 172 250Z"], ["ink", o(188, 250, 4, 5)], ["ink", o(205, 250, 4, 5)], ["ink", "M193 258H200L196.5 262Z"]];

/** Famille de la classe, en identifiant simple ("agilite") ; « aucune » sans famille reconnue. */
export const familyOf = (character) => familyId(character?.class?.archetype?.family);
export function familyId(family) {
  const id = String(family || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  return Object.hasOwn(LOOKS, id) ? id : "aucune";
}

function paint(family, companion, size) {
  const { back, head, front } = LOOKS[family];
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", size === "s" ? "26 24 188 188" : "0 0 240 300");
  svg.setAttribute("preserveAspectRatio", "xMidYMax slice");
  const figure = [["moon", o(120, 132, 94)], ["ring", o(120, 132, 108)], ...back, ...BODY, ...HOOD, ...FACE, ...SCARF, ...head, ...front];
  for (const [name, d, pet] of [...figure, ...(companion ? CAT.map((layer) => [...layer, true]) : [])]) {
    const path = document.createElementNS(NS, "path");
    path.setAttribute("class", `pt-${name}`);
    path.setAttribute("d", d);
    if (pet) path.setAttribute("transform", "translate(240 0) scale(-1 1)"); // à gauche : le niveau occupe l'autre coin
    svg.append(path);
  }
  return svg;
}

/** Cadre du personnage, décoratif (son nom est toujours écrit à côté). `size` : "s" (48 px), "m" (carte), "l" (fiche). */
export function Portrait({ character = null, size = "m" } = {}) {
  const family = familyOf(character);
  const companion = character?.class?.bonus?.some((b) => b.companion === "Chat"); // seul compagnon dessiné ; les autres sont écrits
  const frame = h("span", { class: ["portrait", `portrait--${size}`], "aria-hidden": "true", dataset: { family } }, paint(family, companion, size));
  if (character) {
    const style = character.feminine ? "feminin" : "masculin";
    const src = character.image || `/assets/v4/portraits/${style}/${family}.webp`;
    const img = h("img", { src, alt: "", decoding: "async" });
    img.addEventListener("load", () => {
      if (companion && size !== "s") {
        const overlay = frame.firstElementChild;
        for (const path of overlay.querySelectorAll("path:not([transform])")) path.remove();
        overlay.classList.add("portrait-cat");
        frame.prepend(img);
      } else frame.replaceChildren(img);
    }, { once: true });
  }
  return frame;
}

/* Personnage : la fiche de la collection ouverte (#/personnage) et son parcours (#/personnage/parcours).
   La fiche assemble des calculs qui vivent ailleurs : classe, niveau, caractéristiques (core/characters.js), mana
   (core/mana-status.js), quêtes (core/mana.js), étapes (personnage-parcours.js). Rien n'est calculé ici, rien n'incite à dépenser.
   Viewer : portrait, nom, titre et caractéristiques seulement. Toutes les collections : la galerie, jamais un personnage fusionné. */

import { isApp } from "../core/android.js";
import { send } from "../core/api.js";
import { displayName, loadCharacters } from "../core/characters.js";
import { collectionLabel, collections, currentCollection, isTogether, isViewer, onCollections } from "../core/collections.js";
import { date, num, percent, plural } from "../core/format.js";
import { editionTitle } from "../core/journey.js";
import { nextLevel } from "../core/level.js";
import { honour, paths, suggestions } from "../core/progression.js";
import { totals } from "../core/mana.js";
import { manaStatus } from "../core/mana-status.js";
import { RANKS } from "../core/invocations.js";
import { Portrait, familyOf, familyId } from "../core/portrait.js";
import { href } from "../core/router.js";
import * as store from "../core/store.js";
import { genresText } from "../core/traits.js";
import { Button, confirmDialog, Cover, EmptyState, ErrorState, PageHead, SectionHead, Tag, guard, h, icon, input, switchCollection, toast } from "../core/ui.js";
import { useCss } from "./collection-shared.js";
import { createDialog } from "./parametres-collections.js";
import { actionSheet } from "./parametres-common.js";
import { Journey, LastSteps, pathFacts } from "./personnage-parcours.js";

const NAME_MAX = 40;
let refocus = false; // personnage choisi au clavier : le focus revient sur la rangée après le changement

const labelOf = (c) => collectionLabel(collections().find((x) => x.id === c.id) || c);
const hereIn = (characters) => characters.find((c) => c.id === currentCollection()?.id) || (characters.length === 1 ? characters[0] : null);

export async function render(root, params, ctx) {
  await useCss("personnage");
  const page = h("div", { class: "page" });
  root.append(page);
  if (params.tab === "parcours" && !isTogether() && !isViewer()) {
    ctx.setTitle("Parcours · Personnage");
    return Journey(page, loadCharacters().then(({ characters }) => hereIn(characters)).catch(() => null));
  }
  return sheetPage(page);
}

function sheetPage(page) {
  let turn = 0;
  let timer = null;
  let shown = null; // personnage déjà animé : une relecture des données ne rejoue pas l'entrée
  page.append(h("section", { class: "persona is-loading", "aria-busy": "true", "aria-label": "Chargement du personnage" }, h("div", { class: "persona-frame" }, Portrait({ size: "l" }))));
  async function draw() {
    const mine = ++turn;
    try {
      const { characters, at } = await loadCharacters();
      if (mine !== turn || page.querySelector(".persona-rename")) return; // une saisie en cours n'est pas effacée
      const together = isTogether();
      const here = together ? null : hereIn(characters);
      const key = here?.id || "galerie";
      const nodes = here ? sheet(here, characters, draw) : gallery(characters);
      if (at) nodes.push(h("p", { class: "muted small", text: `Hors ligne : mana et autres personnages d'après la copie du ${date(new Date(at).toISOString().slice(0, 10))}.` }));
      page.classList.toggle("is-entering", key !== shown);
      shown = key;
      const next = h("div", {}, nodes);
      if (next.innerHTML === page.innerHTML) return; // rien de neuf : le focus et la position restent
      const choosing = refocus || document.activeElement?.matches(".roster-item");
      refocus = false;
      page.replaceChildren(...next.childNodes);
      const chosen = page.querySelector(".roster [aria-current]");
      if (chosen) chosen.parentElement.scrollLeft = chosen.offsetLeft - (chosen.parentElement.clientWidth - chosen.offsetWidth) / 2;
      if (choosing) chosen?.focus({ preventScroll: true });
    } catch (error) {
      if (mine !== turn || error?.name === "AbortError") return;
      page.replaceChildren(PageHead({ title: "Personnage" }), ErrorState({ message: `Personnage indisponible : ${error.message}`, onRetry: draw }));
    }
  }
  draw();
  const later = () => { clearTimeout(timer); timer = setTimeout(draw, 200); }; // un tome ou un genre changé : la fiche suit
  const stops = [store.subscribe(later, "data"), onCollections(later)];
  return () => { turn += 1; clearTimeout(timer); stops.forEach((stop) => stop()); };
}

// ------------------------------------------------------------------ fiche
function sheet(c, characters, redraw) {
  const mine = c.result;
  // Un seul : la rangée des collections est masquée, l'invitation à en ajouter un passe devant. Sinon elle est déjà en haut de page.
  const row = roster(characters, c, redraw);
  return [...(characters.length < 2 ? [row, scene(c, redraw)] : [scene(c, redraw), row]), mine ? invocations(c) : null, mine ? achievements(c) : null, mine ? quests(c) : null,
    h("div", { class: "persona-pair" }, mine ? steps(c) : null, why(c))];
}

const marks = (c) => [
  c.role !== "proprietaire" ? Tag(c.owner ? `Partagé par ${c.owner}` : "Partagé", { icon: "user" }) : c.shared ? Tag("Partagé", { icon: "share" }) : null,
  c.archived ? Tag("Au repos", { icon: "package" }) : null,
  c.role === "lecteur" || c.archived ? Tag("Lecture seule", { icon: "shield" }) : null].filter(Boolean);

/** Titre de classe, son rôle, les titres en plus. Sans règles ni données : une phrase, jamais un titre inventé. */
function titleBlock(c) {
  if (!c.class.available) return h("p", { class: "persona-role", text: c.unavailable ? "Collection illisible pour le moment" : "Classe indisponible" });
  const { title, archetype, bonus } = c.class;
  const role = [archetype && archetype.label !== title ? archetype.label : null, archetype?.role].filter(Boolean).join(" · ");
  return [h("p", { class: "persona-title", text: title }), role ? h("p", { class: "persona-role", text: role }) : null,
    bonus.length ? h("ul", { class: "persona-honours", "aria-label": "Titres en plus" }, bonus.map((b) => h("li", {}, icon("star"),
      h("span", {}, h("strong", { text: b.title }), b.companion ? ` · compagnon : ${b.companion.toLowerCase()}` : null)))) : null];
}

const bar = ({ kind, value, max, label }) => h("div", { class: "persona-bar", role: "meter", "aria-label": label, "aria-valuemin": "0", "aria-valuemax": String(max), "aria-valuenow": String(value), dataset: { kind }, vars: { "--p": percent(value, max) } }, h("span"));

function xpBlock(info) {
  const { level, xp, from, to } = info;
  return h("div", { class: "persona-gauge", dataset: { testid: "xp" } },
    h("p", {}, h("strong", { text: `Niveau ${num(level)}` }), h("span", { class: "num", text: `${num(xp)} XP` })),
    bar({ kind: "xp", value: xp - from, max: to - from, label: `Expérience du niveau ${level} : ${num(xp - from)} sur ${num(to - from)}` }),
    h("p", { class: "persona-note", text: nextLevel(info) }));
}

function manaBlock({ mana, level }) {
  const status = manaStatus(mana, level?.level);
  if (!status) return null;
  return h("div", { class: "persona-gauge", dataset: { testid: "mana" } },
    h("p", {}, h("strong", { text: "Mana" }), h("span", { class: "num", text: status.text })),
    bar({ kind: "mana", value: status.value, max: status.max, label: `Mana : ${status.text}` }),
    h("p", { class: "persona-note", text: status.note }));
}

/** Nom en grand, modifiable sur place. */
function nameBlock(c, redraw) {
  const host = h("div", { class: "persona-name" });
  const show = (focus = false) => {
    const pencil = Button({ label: c.character ? "Changer le nom du personnage" : "Donner un nom au personnage", icon: "edit", variant: "ghost", iconOnly: true, write: true, onClick: edit });
    host.replaceChildren(h("h1", { text: displayName(c) }), pencil);
    if (focus) pencil.focus();
  };
  const edit = () => {
    const field = input({ value: c.character || "", maxlength: NAME_MAX, placeholder: c.name, "aria-label": "Nom du personnage", autocomplete: "off", enterkeyhint: "done" });
    const style = h("input", { type: "checkbox", checked: !!c.feminine });
    const save = Button({ label: "Enregistrer", type: "submit", variant: "primary" });
    const form = h("form", { class: "persona-rename", on: {
      submit: (event) => { event.preventDefault(); guard(save, () => rename(field.value, style.checked)); },
      keydown: (event) => { if (event.key === "Escape") { event.stopPropagation(); show(true); } } } },
    field, save, Button({ label: "Annuler", variant: "ghost", onClick: () => show(true) }),
    h("label", { class: "persona-style" }, style, "Style féminin"),
    h("p", { class: "persona-note", text: "Laissé vide, il porte le nom de sa collection." }));
    host.replaceChildren(form);
    field.focus();
    field.select();
  };
  async function rename(value, feminine) {
    const changed = feminine !== !!c.feminine;
    const { character } = await send("/api/personnage", "PUT", { name: value.trim() || null, ...(changed ? { feminine } : {}) }, { noQueue: true });
    c.character = character ?? null;
    c.feminine = feminine;
    show(true);
    toast(changed ? "Portrait enregistré" : character ? `Votre personnage s'appelle ${character}` : "Le personnage reprend le nom de sa collection", { tone: "success" });
    window.dispatchEvent(new Event("mt4:collections")); // l'accueil et la rangée suivent ; cette page aussi
    redraw();
  }
  show();
  return host;
}

/** Ce que porte le personnage : tomes, séries, et invocations de la collection ouverte (un Viewer n'a pas les dernières). */
function bag(c) {
  if (!c.owned) return null;
  const facts = [["package", "Butin", c.owned, plural(c.owned, "tome possédé", "tomes possédés")],
    c.class.why ? ["books", "Séries", c.class.why.series, plural(c.class.why.series, "série")] : null,
    c.level && store.data() && !store.data().showcase ? ["star", "Invocations", totals().spirits, "séries dont au moins un tome est lu"] : null].filter(Boolean);
  return h("dl", { class: "persona-bag" }, facts.map(([ico, label, value, title]) => h("div", { title }, icon(ico), h("dd", { class: "num", text: num(value) }), h("dt", { text: label }))));
}

const stageOf = (c) => c.level && c.progress?.niveaux.paliers.filter((p) => p.niveau <= c.level.level).at(-1);

function scene(c, redraw) {
  const stage = stageOf(c);
  const tags = marks(c);
  return h("section", { class: "persona", dataset: { family: familyOf(c), stage: stage?.niveau || 0, testid: "fiche-personnage" }, "aria-label": "Fiche du personnage" },
    h("div", { class: "persona-sky", "aria-hidden": "true" }, Array.from({ length: 12 }, () => h("span"))),
    h("div", { class: "persona-frame" },
      stage ? h("span", { class: "persona-orbit", "aria-hidden": "true" }) : null,
      Portrait({ character: c, size: "l" }),
      c.level ? h("p", { class: "persona-level", "aria-hidden": "true" }, h("small", { text: "Niv." }), h("b", { class: "num", text: num(c.level.level) })) : null),
    h("div", { class: "persona-id" },
      c.character ? h("p", { class: "persona-home" }, icon("books"), labelOf(c)) : null,
      nameBlock(c, redraw), titleBlock(c),
      tags.length ? h("p", { class: "persona-tags" }, tags) : null,
      c.owned === 0 ? h("div", { class: "persona-start" }, h("p", { text: "L'aventure commence au premier tome : il révélera peu à peu son titre et ses caractéristiques." }),
        Button({ label: "Ajouter une série", icon: "plus", variant: "primary", href: "#/ajout" })) : null,
      c.level ? [xpBlock(c.level), evolution(c, redraw)] : null, manaBlock(c)),
    bag(c),
    c.traits.length && c.owned ? traitsBlock(c) : null);
}

// ------------------------------------------------------------------ caractéristiques
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  el.append(...children);
  return el;
}

/** Radar : la plus forte valeur touche le bord. Les mêmes valeurs sont écrites à côté. */
function radar(traits) {
  const [cx, cy, r] = [150, 128, 92];
  const at = (i, part) => { const a = (Math.PI * 2 * i) / traits.length - Math.PI / 2; return [cx + Math.cos(a) * r * part, cy + Math.sin(a) * r * part]; };
  const ring = (part) => traits.map((_, i) => at(i, typeof part === "function" ? part(i) : part).map((v) => v.toFixed(1)).join(",")).join(" ");
  const max = Math.max(...traits.map((t) => t.value));
  const shape = (i) => (max ? traits[i].value / max : 0);
  return svg("svg", { class: "persona-radar", viewBox: "0 0 300 256", role: "img", "aria-label": `Caractéristiques : ${traits.map((t) => `${t.label} ${num(t.value)}`).join(", ")}` },
    ...[1, .75, .5, .25].map((part) => svg("polygon", { class: "persona-ring", points: ring(part) })),
    ...traits.map((_, i) => { const [x, y] = at(i, 1); return svg("line", { class: "persona-axis", x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1) }); }),
    svg("g", { class: "persona-shape" }, svg("polygon", { points: ring(shape) }), ...traits.map((_, i) => { const [x, y] = at(i, shape(i)); return svg("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: 4 }); })),
    ...traits.map((t, i) => {
      const [x, y] = at(i, 1.1);
      const label = svg("text", { x: x.toFixed(1), y: (y + (Math.abs(x - cx) < 1 ? (y < cy ? -2 : 12) : 4)).toFixed(1), "text-anchor": Math.abs(x - cx) < 1 ? "middle" : x > cx ? "start" : "end" });
      label.textContent = t.label;
      return label;
    }));
}

function traitsBlock(c) {
  const max = Math.max(...c.traits.map((t) => t.value));
  const counted = c.level ? "lus" : "possédés";
  const source = max ? `Tomes ${counted}, répartis selon les genres de leurs séries.` : c.level && !c.read ? "Les caractéristiques se révèlent avec les tomes lus." : "Aucun genre reconnu dans ces séries pour le moment.";
  return h("section", { class: "persona-traits", "aria-labelledby": "persona-traits-title" }, h("h2", { id: "persona-traits-title", text: "Caractéristiques" }),
    radar(c.traits),
    h("dl", { class: "persona-values" }, c.traits.map((t) => h("div", { class: max && t.value === max ? "is-best" : null, dataset: { trait: t.id } },
      h("dt", {}, t.label, h("small", { text: t.hint })), h("dd", { class: "num", text: num(t.value) })))),
    h("p", { class: "persona-note" }, source, c.genres.length ? ` Genres les plus ${c.level ? "lus" : "présents"} : ${genresText(c.genres)}.` : null));
}

// ------------------------------------------------------------------ choix du personnage
const open = (c) => () => { refocus = true; switchCollection(c.id).then((done) => { if (!done) refocus = false; }); };

/** Un personnage de plus : une nouvelle collection ou, sur un téléphone, celles de son serveur. */
function another(redraw) {
  const create = () => createDialog(redraw);
  if (!isApp) return create();
  return actionSheet({ title: "Un autre personnage", intro: h("p", { class: "small", text: "Une collection, un personnage. Dès qu'il y en a deux, un geste suffit pour passer de l'un à l'autre." }), actions: [
    { icon: "plus", label: "Nouvelle collection", hint: "Vide, sur ce téléphone", run: create },
    { icon: "sync", label: "Récupérer celles de mon serveur", hint: "Avec votre compte", href: "#/parametres/synchro" }] });
}

function roster(characters, here, redraw) {
  const more = store.status()?.me?.role === "admin" ? h("button", { class: "roster-item roster-more", type: "button", on: { click: () => another(redraw) } }, h("span", { class: "roster-plus" }, icon("plus")),
    h("span", { class: "roster-text" }, h("strong", { text: "Autre personnage" }), h("small", { text: "Une collection de plus" }))) : null;
  if (characters.length < 2 && !more) return null;
  return h("nav", { class: "roster", "aria-label": "Changer de personnage" }, [...characters.map((c) => {
    const shown = c.id === here.id;
    return h("button", { class: "roster-item", type: "button", "aria-current": shown ? "true" : null, disabled: Boolean(c.unavailable), dataset: { character: c.id }, on: { click: shown ? null : open(c) } },
      Portrait({ character: c, size: "s" }),
      h("span", { class: "roster-text" }, h("strong", { text: c.character || labelOf(c) }),
        h("small", { text: c.unavailable ? "Illisible pour le moment" : [c.class.title, c.level ? `niv. ${num(c.level.level)}` : null, c.archived ? "au repos" : null].filter(Boolean).join(" · ") || "Classe indisponible" })),
      shown ? icon("check") : null);
  }), more]);
}

/** Tous les personnages, dans l'ordre des collections : aucun classement. */
function gallery(characters) {
  return [PageHead({ title: "Personnages", subtitle: ["Chaque collection est un personnage. Choisissez celui à ouvrir."] }),
    characters.length ? h("ul", { class: "persona-gallery" }, characters.map((c) => h("li", {}, h("button", { class: "persona persona-card", type: "button", disabled: Boolean(c.unavailable), dataset: { family: familyOf(c), character: c.id }, on: { click: () => switchCollection(c.id) } },
      h("span", { class: "persona-frame" }, Portrait({ character: c, size: "l" }),
        c.level ? h("span", { class: "persona-level" }, h("small", { text: "Niv." }), h("b", { class: "num", text: num(c.level.level) })) : null),
      h("span", { class: "persona-id" },
        h("strong", { class: "persona-card-name", text: displayName(c) }),
        h("span", { class: "persona-title", text: c.unavailable ? "Illisible pour le moment" : c.class.title || "Classe indisponible" }),
        c.character ? h("span", { class: "persona-home" }, icon("books"), labelOf(c)) : null,
        c.owned === null || c.owned === undefined ? null : h("span", { class: "persona-note", text: `Butin : ${plural(c.owned, "tome")}` }),
        marks(c).length ? h("span", { class: "persona-tags" }, marks(c)) : null)))))
      : EmptyState({ icon: "books", title: "Aucun personnage", text: "Une collection, un personnage : il apparaîtra avec la première." })];
}

// ------------------------------------------------------------------ invocations
/** L'équipe des cinq esprits les plus puissants, puis tous les autres à la demande. Règles : core/invocations.js. */
function invocations(c) {
  const { all, members, resonance } = c.result;
  const counts = RANKS.map((rank) => [rank, all.filter((s) => s.rank === rank).length]).filter(([, n]) => n);
  return h("section", { class: "spirits", dataset: { testid: "invocations" } },
    SectionHead({ title: "Invocations", action: Button({ label: "Lexique", icon: "info", variant: "ghost", size: "small", href: "#/parametres/lexique?theme=personnage" }) }),
    members.length ? [
      h("p", { class: "muted", text: "Chaque édition commencée éveille un esprit. Les cinq plus puissants forment le cercle." }),
      h("ul", { class: "spirit-team" }, members.map((s) => h("li", {}, spiritCard(s)))),
      resonance ? h("p", { class: "spirit-resonance" }, Array.from({ length: resonance.size - 2 }, () => icon("star")), h("span", {}, h("strong", { text: `${["Résonance", "Harmonie", "Symbiose"][resonance.size - 3]} · ${paths[resonance.family]?.[1] || resonance.family}` }), ` : ${resonance.size} esprits de l'équipe partagent cet élément.`)) : null,
      grimoire(all, counts)]
      : h("p", { class: "muted", text: "La première lecture éveille un esprit." }));
}

const rankBadge = (rank) => h("span", { class: "spirit-rank", dataset: { rank } }, h("span", { class: "sr-only", text: "Rang " }), rank);

function spiritCard({ edition, rank, read, total, next, element }) {
  const technique = element?.techniques?.[rank];
  return h("a", { class: "spirit", href: href("/serie", edition.series_id), dataset: { family: familyId(element?.family), rank } },
    h("span", { class: "spirit-art" }, Cover({ src: coverOf(edition), title: edition.series }), rankBadge(rank)),
    h("span", { class: "spirit-main" },
      h("strong", { text: editionTitle(edition) }),
      h("span", { class: "spirit-element", text: element ? `${element.label} · ${element.family}` : "Élément inconnu" }),
      technique ? [h("strong", { text: technique.nom }), h("span", { class: "spirit-power", text: technique.effet })]
        : element?.power ? h("span", { class: "spirit-power", text: element.power }) : null,
      h("span", { class: "spirit-next num", text: next ? `Rang ${next.rank} dans ${plural(next.left, "tome")}` : rank === "S" ? `Expert · ${plural(total, "tome")}` : `En apprentissage · ${num(read)} sur ${num(total)}` })));
}

/** Tous les esprits par rang, construits à l'ouverture : il peut y en avoir des centaines. */
function grimoire(all, counts) {
  const host = h("div", { class: "stack" });
  return h("details", { class: "grimoire", on: { toggle: () => {
    if (host.childElementCount) return;
    const groups = new Map();
    for (const spirit of all) {
      const key = `${spirit.rank}-${spirit.element?.id || "?"}`;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(spirit);
    }
    for (const entries of groups.values()) {
      const { rank, element } = entries[0];
      const skill = element?.techniques?.[rank];
      host.append(h("details", { class: "stack-s" },
        h("summary", {}, rankBadge(rank), ` ${skill?.nom || element?.label || "Élément inconnu"} · ${plural(entries.length, "esprit")}`),
        h("p", { text: skill?.effet || element?.power || "Aucun genre reconnu." }),
        h("ul", { class: "trophies" }, entries.map(({ edition, best }) => h("li", {},
          h("a", { href: href("/serie", edition.series_id) }, h("span", { text: `${editionTitle(edition)} · Meilleur rang ${best}` }))))),
        element?.techniques ? h("details", {}, h("summary", { text: "Évolution de la technique" }),
          [...RANKS].reverse().map((r) => h("p", {}, rankBadge(r), " ", h("strong", { text: element.techniques[r].nom }),
            RANKS.indexOf(r) >= RANKS.indexOf(rank) ? ` · ${element.techniques[r].effet}` : " · À découvrir"))) : null));
    }
  } } }, h("summary", {}, icon("chevron-right"), h("span", { text: `Grimoire · Tous les esprits (${num(all.length)})` }), h("span", { class: "muted num", text: counts.map(([rank, n]) => `${rank} ${num(n)}`).join(" · ") })), host);
}

function achievements(c) {
  const list = c.result.achievements;
  if (!list.length) return null;
  const earned = list.filter((a) => a.earned).length;
  return h("details", { class: "grimoire", dataset: { testid: "hauts-faits" } },
    h("summary", {}, icon("star"), `Hauts faits · ${earned} / ${list.length}`),
    c.pendingRecords ? h("p", { text: "Records en attente de synchronisation." }) : null,
    h("div", { class: "stack" }, ["facile", "moyen", "difficile", "légendaire"].map((difficulty) =>
      h("section", { class: "stack-s" }, h("h3", { text: difficulty[0].toUpperCase() + difficulty.slice(1) }),
        list.filter((a) => a.difficulte === difficulty).map((a) => h("p", {},
          h("strong", { text: a.nom }), " · ", a.earned ? "Acquis" : `${a.value} / ${a.condition.minimum}`,
          h("span", { class: "muted small", text: ` — ${measures[a.condition.mesure]}` })))))));
}

const measures = {
  lus: "Tomes lus", esprits: "Esprits éveillés", experts: "Esprits S", genres: "Genres lus",
  auteurs: "Auteurs lus", allies: "Même famille dans le cercle", mois: "Lectures en un mois",
  equipe_s: "Experts du cercle", longueur: "Lectures dans une même édition", familles: "Familles éveillées",
  familles_s: "Familles expertes", archetypes: "Archétypes éveillés", archetypes_s: "Archétypes experts",
};

function evolution(c, redraw) {
  const { level, ascendance } = c.level;
  const stage = stageOf(c);
  const title = c.identity?.title;
  const candidate = c.candidate;
  const path = paths[c.class.archetype?.family]?.[0];
  const label = title ? "Renaissance" : "Consacrer cette voie";
  const choose = async () => {
    const next = paths[candidate.archetype.family][0];
    const text = `${title ? title + " → " : ""}${candidate.title} · Voie ${next}. Le titre et le portrait de classe seront fixés. L’expérience, les esprits et les hauts faits sont conservés.`;
    if (!await confirmDialog({ title: label, text, confirmLabel: "Confirmer", cancelLabel: title ? "Annuler" : "Poursuivre la formation" })) return;
    if (currentCollection()?.id !== c.id) return;
    const identity = await send("/api/personnage/voie", "POST", { archetype: candidate.archetype.id, base: candidate.base,
      title: candidate.title, revision: c.chapters?.length || 0 }, { noQueue: true });
    if (currentCollection()?.id !== c.id) return;
    store.data().character_identity = identity;
    window.dispatchEvent(new Event("mt4:collections"));
    await redraw();
  };
  return h("div", { class: "stack-s" },
    h("strong", { text: [stage?.nom, path && `Voie : ${path}`, honour(ascendance)].filter(Boolean).join(" · ") }),
    title ? null : h("p", { class: "persona-note", text: level < 100 ? "Chaque série façonne la voie du personnage jusqu’au niveau 100."
      : candidate.archetype ? "La voie peut désormais être consacrée." : "Une famille dominante est nécessaire pour consacrer la voie." }),
    level === 100 && candidate.archetype && !c.archived ? Button({ label, variant: "ghost", write: true, onClick: (e) => guard(e.currentTarget, choose) }) : null);
}

function quests(c) {
  const active = suggestions(c.source, c.result);
  return h("section", { class: "quests", dataset: { testid: "quetes" } },
    SectionHead({ title: "Quêtes", action: Button({ label: "Mes lectures", variant: "ghost", size: "small", href: "#/lecture" }) }),
    active.length ? h("ul", { class: "quest-list" }, active.map(quest))
      : h("p", { class: "muted", text: "Aucune quête disponible pour le moment." }));
}

const coverOf = (edition) => edition.cover || store.series(edition.series_id)?.cover;

function quest({ edition, state, left, title, read, total }) {
  const next = `Encore ${plural(left, "tome")} à lire`;
  return h("li", {}, h("a", { class: "quest", href: href("/serie", edition.series_id), dataset: { state } }, Cover({ src: coverOf(edition), title: edition.series }),
    h("span", { class: "quest-main" },
      h("span", { class: "quest-state" }, icon("star"), title),
      h("strong", { text: editionTitle(edition) }), next ? h("span", { class: "small muted", text: next }) : null,
      h("span", { class: "quest-bar", "aria-hidden": "true", vars: { "--p": percent(read, total) } }, h("span")),
      h("span", { class: "xs muted num", text: `${num(read)} sur ${plural(total, "tome paru lu", "tomes parus lus")}` }))));
}

// ------------------------------------------------------------------ parcours et explication
function steps(c) {
  const list = LastSteps(c);
  const facts = pathFacts();
  return h("section", { class: "persona-steps", dataset: { testid: "apercu-parcours" } },
    SectionHead({ title: "Parcours", action: list ? Button({ label: "Tout le parcours", variant: "ghost", size: "small", href: "#/personnage/parcours" }) : null }),
    h("p", { class: "muted small", text: [facts.way, facts.since].filter(Boolean).join(" · ") }),
    list || h("p", { class: "muted", text: "Les étapes apparaîtront ici, à mesure que la collection se remplit et se lit." }));
}

/** Pourquoi ce titre, en phrases courtes. */
function reasons({ title, base, archetype, bonus, why: w }) {
  if (!w.series) return [`Aucune série possédée. La classe se révèle à partir de ${w.threshold} séries.`];
  const lines = [w.series > 1 ? `${num(w.series)} séries possédées, un vote chacune.` : "1 série possédée, donc un vote."];
  if (w.series < w.threshold) return [...lines, `${title} : la classe se révèle à partir de ${w.threshold} séries.`];
  if (!w.recognised) lines.push("Aucune démographie connue : pas de dominante.");
  else {
    const votes = w.votes.map((v) => `${v.label} ${num(v.series)}`).join(", ");
    lines.push(`Démographie connue pour ${num(w.recognised)} sur ${num(w.series)} : ${votes}. ${w.dominant.code === "mixte" ? "Aucune ne dépasse la moitié" : `Dominante : ${w.dominant.label}`}, donc ${base}.`);
  }
  if (!archetype) lines.push(w.tied ? "Deux familles de genres à égalité : la classe de base reste." : "Aucun genre reconnu : la classe de base reste.");
  else {
    const top = w.genres.slice(0, 4).map((g) => `${g.label} (${num(g.series)})`).join(", ");
    lines.push(`Genres connus pour ${num(w.voters)} sur ${num(w.series)}. ${archetype.label} l'emporte grâce à : ${top}.`);
  }
  for (const b of bonus) lines.push(`Titre en plus : ${b.title}${b.companion ? `, compagnon ${b.companion.toLowerCase()}` : ""}.`);
  return lines;
}

function why(c) {
  if (!c.class.why) return null;
  return h("section", { class: "persona-why", dataset: { testid: "pourquoi" } }, SectionHead({ title: "Pourquoi ce titre ?" }),
    c.identity ? h("p", { text: `Voie consacrée · ${c.identity.title}. Classe actuelle de la collection · ${c.candidate.title}` }) : null,
    h("ol", {}, reasons(c.candidate).map((text) => h("li", { text }))),
    h("p", { class: "muted small", text: c.level ? "Le titre est un clin d'œil : il ne change ni l'expérience, ni le mana, ni les invocations." : "Le titre est un clin d'œil, calculé d'après les séries possédées." }));
}

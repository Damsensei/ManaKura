/* Mes personnages (Profil) : une carte par collection, dans l'ordre de la liste, sans classement.
   Une carte s'ouvre même si ses chiffres ou les règles des classes manquent. */

import { collectionLabel, collections, currentCollection, isTogether, onCollections } from "../core/collections.js";
import { loadCharacters } from "../core/characters.js";
import { totals } from "../core/mana.js";
import * as store from "../core/store.js";
import { Button, Skeleton, Tag, h, sparkle, switchCollection } from "../core/ui.js";
import { date, num, plural } from "../core/format.js";

/** Pourquoi cette classe, en phrases courtes. */
function reasons({ title, base, archetype, bonus, why }) {
  const lines = [`${plural(why.series, "série possédée", "séries possédées")}, un vote chacune.`];
  if (why.series < why.threshold) return [...lines, `${title} : la classe se révèle à partir de ${why.threshold} séries.`];
  if (!why.recognised) lines.push("Aucune démographie connue : pas de dominante.");
  else {
    const votes = why.votes.map((v) => `${v.label} ${num(v.series)}`).join(", ");
    lines.push(`Démographie connue pour ${num(why.recognised)} sur ${num(why.series)} : ${votes}. ${why.dominant.code === "mixte" ? "Aucune ne dépasse la moitié" : `Dominante : ${why.dominant.label}`}, donc ${base}.`);
  }
  if (!archetype) lines.push(why.tied ? "Deux familles de genres à égalité : la classe de base reste." : "Aucun genre reconnu : la classe de base reste.");
  else {
    const top = why.genres.slice(0, 4).map((g) => `${g.label} (${num(g.series)})`).join(", ");
    lines.push(`Genres connus pour ${num(why.voters)} sur ${num(why.series)}. ${archetype.label} l'emporte grâce à : ${top}.`);
  }
  for (const b of bonus) lines.push(`Titre en plus : ${b.title}${b.companion ? `, compagnon ${b.companion.toLowerCase()}` : ""}.`);
  return [...lines, "La classe est un clin d'œil : elle ne change ni le mana, ni les compétences."];
}

function classBlock(c) {
  if (!c.class.available) return [h("p", { class: "muted", text: c.unavailable ? "Collection illisible pour le moment" : "Classe indisponible" })];
  const { title, archetype, bonus } = c.class;
  const role = [archetype && archetype.label !== title ? archetype.label : null, archetype?.role].filter(Boolean).join(" · ");
  return [
    h("p", { class: "hero-title", text: title }),
    role ? h("p", { class: "small muted", text: role }) : null,
    bonus.length ? h("p", { class: "row" }, bonus.map((b) => Tag(b.title, { tone: "gold", icon: "star" }))) : null,
  ];
}

function characterCard(c) {
  const shown = !isTogether() && c.id === currentCollection()?.id;
  // Compétences : leur règle vit dans core/mana.js et demande tous les tomes ; seulement pour la collection ouverte.
  const viewed = c.read === null || c.read === undefined; // Viewer : ce qui est lu ne le regarde pas
  const skills = shown && !viewed ? totals().skills : null;
  const facts = c.owned === null || c.owned === undefined ? null : viewed ? plural(c.owned, "tome possédé", "tomes possédés") : [`✦ Mana ${num(c.read)} / ${num(c.owned)}`, skills ? plural(skills, "compétence") : null].filter(Boolean).join(" · ");
  const id = `personnage-${c.id}`;
  return h("li", { class: ["hero", shown && "is-shown"], dataset: { character: c.id } },
    h("div", { class: "row-between" }, h("h4", { id, text: collectionLabel(collections().find((x) => x.id === c.id) || c) }),
      shown ? Tag("Affiché", { tone: "owned", icon: "check" }) : null),
    ...classBlock(c),
    facts ? h("p", { class: "small", title: viewed ? null : "Tomes lus sur tomes possédés" }, sparkle(facts)) : null,
    c.role !== "proprietaire" || c.archived || c.shared ? h("p", { class: "row" },
      c.role !== "proprietaire" ? Tag(`Partagé par ${c.owner}`, { icon: "user" }) : c.shared ? Tag("Partagé", { icon: "share" }) : null,
      c.archived ? Tag("Archivé", { tone: "unreleased", icon: "package" }) : null,
      c.role === "lecteur" || c.archived ? Tag("Lecture seule", { icon: "shield" }) : null) : null,
    c.class.why ? h("details", { class: "disclosure" }, h("summary", { text: "Pourquoi cette classe ?" }), h("ul", { class: "hero-why small" }, reasons(c.class).map((text) => h("li", { text })))) : null,
    shown || c.unavailable ? null : Button({ label: "Ouvrir", size: "small", attrs: { "aria-describedby": id }, onClick: () => switchCollection(c.id) }));
}

/** Bloc « Mes personnages ». Se remplit seul ; un échec s'affiche ici et n'arrête pas la page. `footer` : sous les cartes. */
export function CharactersCard({ footer = null } = {}) {
  const body = h("div", { class: "stack-s", "aria-live": "off" }, Skeleton({ kind: "lines", count: 3 }));
  const el = h("section", { class: "card stack", dataset: { testid: "personnages" } },
    h("div", { class: "stack-s" }, h("h3", { text: "Mes personnages" }),
      h("p", { class: "muted small", text: "Chaque collection est un personnage. Sa classe vient des séries qu'elle possède et se recalcule quand elles changent." })), body, footer);
  let seq = 0;
  async function draw() {
    const mine = ++seq;
    try {
      const { characters, at } = await loadCharacters();
      if (mine !== seq) return;
      body.replaceChildren(h("ul", { class: "heroes" }, characters.map(characterCard)),
        at ? h("p", { class: "muted small", text: `Hors ligne : autres personnages d'après la copie du ${date(new Date(at).toISOString().slice(0, 10))}.` }) : "");
    } catch (error) {
      if (mine !== seq || error?.name === "AbortError") return;
      body.replaceChildren(h("p", { class: "muted", text: `Personnages indisponibles : ${error.message}` }), Button({ label: "Réessayer", icon: "refresh", size: "small", onClick: draw }));
    }
  }
  draw();
  // Un tome ou un genre changé pendant que le bloc est affiché : la classe suit.
  let timer = null;
  const later = () => { if (!el.isConnected) { stops.forEach((stop) => stop()); return; } clearTimeout(timer); timer = setTimeout(draw, 200); };
  const stops = [store.subscribe(later, "data"), onCollections(later)];
  return el;
}

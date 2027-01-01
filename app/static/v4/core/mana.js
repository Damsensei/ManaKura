/* Expérience, butin, rangs des invocations et chemins : une seule règle pour l'accueil, la fiche série, les messages et la page Personnage.
   Tout est calculé depuis le store, donc aussi hors ligne ; rien n'est enregistré (docs/DECISIONS.md, 01/01/2027).
   Le mana et les potions : core/mana-status.js ; l'équipe et les éléments des invocations : core/invocations.js.
   - butin = tomes possédés ; expérience (XP) = tomes possédés et lus ;
   - chemin = les tomes d'une édition que l'on possède ; invocation = une édition commencée ; son rang (E à S) suit ses tomes lus.
   Les calculs prennent (édition, tomes, aujourd'hui) en paramètres : ils se vérifient sans données réelles. */

import * as store from "./store.js";
import { plural } from "./format.js";

const owned = (v) => v.state === "possede";
export const hasXp = (v) => owned(v) && Boolean(v.read);

/** Tome paru. Un tome déjà possédé compte même si sa date dit le contraire ; un tome « pas à vendre » n'est jamais attendu. */
export const isOut = (v, today) => !v.not_sold && (owned(v) || v.release_known === false || Boolean(v.release_date && v.release_date <= today));

/** Dernier numéro paru (null : tome unique sans numéro). */
export const lastNumber = (volumes) => volumes.reduce((max, v) => (v.number != null && (max === null || v.number > max) ? v.number : max), null);

/** Édition terminée ET entièrement connue. Au moindre doute (tome annoncé, tome absent de la liste, arrêt), non. */
export function isFinished(edition, volumes, today) {
  if (edition.status !== "terminee" || edition.last_number == null) return false;
  const known = lastNumber(volumes) ?? volumes.length;
  return known >= edition.last_number && volumes.length >= (edition.total || 0) && volumes.every((v) => v.not_sold || isOut(v, today));
}

/** Tous les tomes parus sont possédés. */
export function pathOpen(volumes, today) {
  const out = volumes.filter((v) => isOut(v, today));
  return out.length > 0 && out.every(owned);
}

/** Premier tome paru après que tout avait été lu, ou null. Une date inconnue ne permet pas de l'affirmer. */
function improvement(out) {
  const rest = out.filter((v) => !hasXp(v));
  const known = out.filter(hasXp);
  if (known.some((v) => !v.read_at || !v.acquired_at) || rest.some((v) => !v.release_date)) return null;
  const upToDate = known.reduce((day, v) => [day, v.read_at.slice(0, 10), v.acquired_at.slice(0, 10)].sort().pop(), "");
  return rest.every((v) => v.release_date > upToDate) ? rest.reduce((first, v) => ((v.number ?? 0) < (first.number ?? 0) ? v : first)) : null;
}

/** Rangs d'après la part lue des tomes parus. Le A demande tout ce qui est paru, le S une édition terminée en plus. */
const RANK_STEPS = [["D", .25], ["C", .5], ["B", .75]];
export const rankOf = (read, total) => RANK_STEPS.reduce((rank, [name, part]) => (read >= total * part ? name : rank), "E");

/** Prochain rang : { rank, left }. Dans une courte série, un tome peut en valoir plusieurs : on annonce celui qu'il donne. */
export function nextRank(read, total, last) {
  const [rank, need] = RANK_STEPS.map(([name, part]) => [name, Math.ceil(total * part)]).find(([, n]) => n > read && n < total) || [last, total];
  return { rank, left: need - read };
}

/** État d'une invocation : { state, rank, read, total, label, left?, volume? }, ou null si aucun tome possédé n'est lu. */
export function skill(edition, volumes, today) {
  const out = volumes.filter((v) => isOut(v, today));
  const known = out.filter(hasXp).length;
  if (!known) return null;
  const at = (state, rank, detail, more) => ({ state, rank, read: known, total: out.length, label: `Invocation de rang ${rank}${detail ? ` · ${detail}` : ""}`, ...more });
  if (known === out.length) return isFinished(edition, volumes, today) ? at("acquise", "S", "expert") : at("a-jour", "A", "en apprentissage");
  const rank = rankOf(known, out.length);
  const next = improvement(out);
  if (next) return at("amelioration", rank, `nouveau tome ${next.number ?? "?"}`, { volume: next });
  if (out.every(owned)) return at("a-portee", rank, `encore ${plural(out.length - known, "tome")} à lire`, { left: out.length - known });
  return at("apprentissage", rank, `${known} / ${out.length}`);
}

/** Butin, XP, invocations (`skills` : celles de rang S) et chemins de la collection ouverte. */
export function totals({ editions = store.editions(), volumesOf = store.volumesOf, today = store.data()?.today } = {}) {
  const result = { owned: 0, read: 0, spirits: 0, skills: 0, paths: 0 };
  for (const edition of editions) {
    const volumes = volumesOf(edition.id);
    result.owned += volumes.filter(owned).length;
    result.read += volumes.filter(hasXp).length;
    const known = skill(edition, volumes, today);
    if (known) result.spirits += 1;
    if (known?.rank === "S") result.skills += 1;
    if (pathOpen(volumes, today) && volumes.some((v) => isOut(v, today) && !v.read)) result.paths += 1;
  }
  return result;
}

// ------------------------------------------------------------------ messages
/** « de Naruto », « d'Akira ». */
export const ofTitle = (title) => (/^[aeiouàâéèêëîïôöùûü]/i.test(title) ? `d'${title}` : `de ${title}`);

export function pathText(edition, volumes, today) {
  const last = lastNumber(volumes.filter((v) => isOut(v, today)));
  return `Le chemin ${ofTitle(edition.series)} est ouvert ${isFinished(edition, volumes, today) ? "jusqu'au bout" : last === null ? "jusqu'au dernier tome paru" : `jusqu'au tome ${last}`}`;
}

/** Ce qu'une action a changé, en une phrase ("" si rien). `changes` : [{ edition, before: [tomes], after: [tomes] }]. */
export function gainText(changes, today) {
  let xp = 0;
  let loot = 0;
  const skills = [];
  const paths = [];
  for (const { edition, before, after } of changes) {
    const old = new Map(before.map((v) => [v.id, v]));
    let read = false;
    let added = 0;
    for (const v of after) {
      const was = old.get(v.id) || {};
      if (hasXp(v) && !hasXp(was)) {
        xp += 1;
        read ||= !was.read;
      } else if (owned(v) && !owned(was)) added += 1;
    }
    loot += added;
    if (read && skill(edition, after, today)?.state === "acquise") skills.push(edition.series);
    if (added && pathOpen(after, today) && !pathOpen(before, today)) paths.push(pathText(edition, after, today));
  }
  if (skills.length) return skills.length === 1 ? `✦ Expert de la compétence ${skills[0]}` : `✦ Expert de ${skills.length} compétences`;
  return [loot ? (paths.length === 1 && changes.length === 1 ? paths[0] : `✦ Butin +${loot}`) : null, xp ? `✦ +${xp} XP` : null].filter(Boolean).join(" · ");
}

const joined = (message, gain) => (gain ? `${message} ${gain}` : message);

/** Message complété par ce que `patch` ({ read: true } ou { owned: true }) apporte à ces tomes. À appeler AVANT d'écrire. */
export function announce(message, volumes, patch) {
  const ids = new Set(volumes.map((v) => v.id));
  const next = (v) => (ids.has(v.id) ? { ...v, ...(patch.read ? { read: true } : {}), ...(patch.owned ? { state: "possede" } : {}) } : v);
  const changes = [...new Set(volumes.map((v) => v.edition_id))].map((id) => ({ edition: store.edition(id), before: store.volumesOf(id) }))
    .filter((c) => c.edition).map((c) => ({ ...c, after: c.before.map(next) }));
  return joined(message, gainText(changes, store.data()?.today));
}

/** Quand seul le serveur sait quels tomes changent (coffret, série créée) : photo avant, puis message une fois le store rechargé.
    `only(édition)` limite la comparaison à ce que l'action peut toucher. */
export function watch(only) {
  const copy = () => new Map(store.editions().filter(only).map((e) => [e.id, store.volumesOf(e.id).map((v) => ({ ...v }))]));
  const before = copy();
  return (message) => joined(message, gainText([...copy()].map(([id, after]) => ({ edition: store.edition(id), before: before.get(id) || [], after })), store.data()?.today));
}

/** La même photo pour des tomes précis (achat, réception) ; un tome pas encore dans la collection compte aussi. */
export function watchVolumes(ids) {
  const mine = new Set(ids);
  return watch((edition) => store.volumesOf(edition.id).some((v) => mine.has(v.id)));
}

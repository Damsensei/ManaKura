/* Lecture sans réseau : les listes de GET /api/reading (app/reading.py), recalculées depuis la copie de la collection.
   Mêmes règles de classement et mêmes noms de champs que le serveur ; `local` date la copie. */
import * as store from "../core/store.js";
import { normalize } from "../core/search.js";
import { today } from "./achats-common.js";

const DAY = 86400000;
const latest = (a, b) => (b.last_read || "").localeCompare(a.last_read || "");

/** Listes et chiffres de la page Lecture, ou null si aucune copie n'est chargée. */
export function localReading() {
  const data = store.data();
  if (!data) return null;
  const order = data.reading_queue || [];
  const entries = [];
  for (const edition of store.editions()) {
    const mine = store.volumesOf(edition.id).filter((v) => v.state === "possede");
    if (!mine.length) continue;
    const unread = mine.filter((v) => !v.read);
    entries.push({
      edition_id: edition.id, series_id: edition.series_id, series: edition.series, edition: edition.title || "Édition simple",
      owned: mine.length, read: mine.length - unread.length, unread: unread.length,
      next: unread[0] ? { id: unread[0].id, number: unread[0].number, image: unread[0].image } : null,
      cover: mine.find((v) => v.image)?.image || null, in_queue: order.includes(edition.id),
      last_read: mine.map((v) => v.read && v.read_at).filter(Boolean).sort().pop() || null,
    });
  }
  const byId = new Map(entries.map((e) => [e.edition_id, e]));
  const notStarted = entries.filter((e) => !e.read && !e.in_queue).sort((a, b) => b.owned - a.owned || normalize(a.series).localeCompare(normalize(b.series)));
  const pile = entries.reduce((sum, e) => sum + e.unread, 0);
  const now = Date.parse(today());
  const recent = store.volumes().filter((v) => v.read && v.read_at).map((v) => v.read_at.slice(0, 10)).filter((d) => Date.parse(d) >= now - 365 * DAY).sort();
  const span = recent.length ? Math.max(1, Math.min(12, (now - Date.parse(recent[0])) / DAY / 30.4)) : 1;
  return {
    local: store.snapshotAt() || store.loadedAt(),
    queue: order.map((id) => byId.get(id)).filter((e) => e?.unread),
    in_progress: entries.filter((e) => e.read && e.unread && !e.in_queue).sort((a, b) => latest(a, b) || b.read - a.read),
    not_started: notStarted.slice(0, 200),
    finished: entries.filter((e) => e.read && !e.unread).sort(latest).slice(0, 100),
    stats: { pile, this_month: recent.filter((d) => d.startsWith(today().slice(0, 7))).length, series_not_started: notStarted.length,
      months_to_clear: recent.length >= 5 ? pile / (recent.length / span) : null },
  };
}

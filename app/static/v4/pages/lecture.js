/* Lecture : tout ce qui se lit, sans le reste de la collection (retour utilisateur du 29/12).
   #/lecture (idée au hasard, pile, séries en cours) · /a-commencer · /historique · /terminees · /parcours (lecture-parcours.js).
   Données : /api/reading (listes et chiffres), ou la copie de la collection sans réseau (lecture-locale.js) ; l'historique et l'idée viennent du store. */

import * as store from "../core/store.js";
import { get, send } from "../core/api.js";
import { href } from "../core/router.js";
import { Button, Cover, EmptyState, Field, Menu, Meter, Modal, Notice, PageHead, SectionHead, Tabs, guard, h, select } from "../core/ui.js";
import { date, dateTime, num, plural, ranges, relative } from "../core/format.js";
import { announce } from "../core/mana.js";
import { normalize } from "../core/search.js";
import { pageSearch } from "../core/page-search.js";
import { useCss } from "./collection-shared.js";
import { loading } from "./collection-tabs.js";
import { today } from "./achats-common.js";
import { ReadingIdea } from "./lecture-idee.js";
import { localReading } from "./lecture-locale.js";
import { Journey, journeyLabel } from "./lecture-parcours.js";
import { editionTitle } from "../core/journey.js";

const TABS = [["a-lire", "À lire"], ["a-commencer", "Pas commencées"], ["historique", "Lus récemment"], ["terminees", "Terminées"], ["parcours", "Mon parcours"]];
const seriesHref = (id) => href("/serie", id);

export async function render(root, params, ctx) {
  await Promise.all([useCss("collection"), useCss("lecture")]);
  const tab = TABS.find(([id]) => id === params.tab)?.[0] || "a-lire";
  const label = ([id, text]) => (id === "parcours" ? journeyLabel() : text);
  if (tab !== "a-lire") ctx.setTitle(`${label(TABS.find(([id]) => id === tab))} · Lecture`);
  const host = h("div", { class: "stack" });
  root.append(h("div", { class: "page" }, PageHead({ title: "Lecture" }),
    Tabs({ label: "Vues de la lecture", current: tab, items: TABS.map(([id, text]) => ({ id, label: label([id, text]), href: id === "a-lire" ? "#/lecture" : `#/lecture/${id}` })) }),
    host));
  if (tab === "parcours") return Journey(host);
  let data = null;
  const show = () => {
    if (tab === "historique") host.replaceChildren(...history(search.value));
    else if (data) host.replaceChildren(...(data.local ? [Notice({ text: `Serveur injoignable : listes calculées depuis la copie du ${dateTime(new Date(data.local).toISOString())}. Cocher un tome lu reste possible ; la pile à lire se modifie au retour du réseau.` })] : []),
      ...draw(tab, data, reload, search.value));
  };
  const search = pageSearch({ label: "Rechercher dans la lecture", placeholder: "Ma lecture…", onInput: show });
  // Après une action, la liste se met à jour sur place : pas de squelette, on garde sa position pour cocher à la suite.
  // Hors ligne, l'écriture est déjà en file et dans le store : les listes en sont recalculées.
  const fetchLists = async () => {
    try {
      const lists = await get("/api/reading");
      store.keepReadingQueue(lists.queue.map((e) => e.edition_id));
      return lists;
    } catch (error) {
      const local = error.network ? localReading() : null;
      if (!local) throw error;
      return local;
    }
  };
  const reload = async () => { data = await fetchLists(); show(); };
  if (tab === "historique") {
    show();
    const off = store.subscribe(show, "data");
    return () => { off(); search.release(); };
  }
  await loading(host, fetchLists, (r) => { data = r; show(); });
  // Copie affichée : la version du serveur la remplace dès que les données reviennent.
  const off = store.subscribe(() => { if (data?.local) reload().catch(() => {}); }, "data");
  return () => { off(); search.release(); };
}

const matching = (list, query) => (query.trim() ? list.filter((e) => normalize(editionTitle(e)).includes(normalize(query))) : list);
const nothing = () => h("p", { class: "muted", text: "Aucune série ne correspond." });

function draw(tab, r, reload, query) {
  if (tab === "a-commencer") {
    return listPage(r.not_started || [], reload, query, { title: "Pas commencées", empty: "Vous avez commencé toutes vos séries.",
      note: (r.stats?.series_not_started || 0) > (r.not_started || []).length ? `Les ${num(r.not_started.length)} plus fournies sont affichées, sur ${num(r.stats.series_not_started)}.` : null });
  }
  if (tab === "terminees") return listPage(r.finished || [], reload, query, { title: "Terminées", empty: "Aucune série dont tous vos tomes sont lus." });
  const s = r.stats || {};
  const queue = r.queue || [];
  const current = r.in_progress || [];
  if (!queue.length && !current.length && !r.not_started?.length) {
    return [EmptyState({ icon: "book-open", title: "Rien à lire pour l'instant", text: "Les tomes possédés non lus apparaîtront ici, avec le suivant à lire pour chaque série.", action: { label: "Voir ma collection", href: "#/collection" } })];
  }
  if (query.trim()) {
    const lists = [["Pile à lire", queue, { queue: true }], ["En cours", current], ["Pas commencées", r.not_started || []]]
      .map(([title, list, options]) => [title, matching(list, query), { ...options, all: list }]).filter(([, list]) => list.length);
    return lists.length ? lists.map(([title, list, options]) => section(title, list, reload, options)) : [nothing()];
  }
  return [
    h("p", { class: "muted", text: [plural(s.pile ?? 0, "tome à lire", "tomes à lire"), `${plural(s.this_month ?? 0, "lu", "lus")} ce mois-ci`, s.months_to_clear ? `environ ${plural(Math.ceil(s.months_to_clear), "mois", "mois")} de lecture` : null].filter(Boolean).join(" · ") }),
    r.not_started?.length ? h("section", { class: "card stack-s", dataset: { testid: "idee-lecture" } }, h("h2", { class: "h3", text: "Que lire ?" }),
      ReadingIdea({ queued: new Set(queue.map((e) => e.edition_id)), onQueued: reload })) : null,
    queue.length ? section("Pile à lire", queue, reload, { queue: true }) : null,
    current.length ? section("En cours", current, reload) : null,
  ].filter(Boolean);
}

/** Une liste entière, réduite aux titres cherchés. */
function listPage(items, reload, query, { title, empty, note }) {
  if (!items.length) return [EmptyState({ icon: "book-open", title, text: empty })];
  const found = matching(items, query);
  return [note ? h("p", { class: "muted small", text: note }) : null, found.length ? section(title, found, reload) : nothing()].filter(Boolean);
}

/** `all` : la pile entière quand `list` n'en montre qu'une partie (l'ordre se change dans la pile entière). */
function section(title, list, reload, { queue = false, limit = 30, all = list } = {}) {
  const ids = all.map((e) => e.edition_id);
  const rows = (n) => list.slice(0, n).map((e) => item(e, reload, queue ? { ids, index: ids.indexOf(e.edition_id) } : null));
  const ul = h("ul", { class: "lib-read-list" }, rows(limit));
  const more = list.length > limit ? Button({ label: `Afficher les ${num(list.length - limit)} autres`, variant: "ghost", onClick: () => { ul.replaceChildren(...rows(list.length)); more.remove(); } }) : null;
  return h("section", { class: "stack-s" }, SectionHead({ title: `${title} (${num(list.length)})` }), ul, more);
}

/** Une série : où j'en suis, le tome suivant à cocher, plusieurs d'un coup, la pile. `queue` = { ids, index } dans la pile. */
function item(e, reload, queue) {
  const queueUrl = `/api/reading/queue/${encodeURIComponent(e.edition_id)}`;
  const act = (run, options) => (ev) => guard(ev.currentTarget, async () => { await run(); await reload(); }, options);
  const next = e.next;
  const nextRead = () => store.mutate({ apply: () => store.patchVolume(next.id, { read: true, read_at: next.read_at || today() }), run: () => send(`/api/volumes/${encodeURIComponent(next.id)}/read`, "POST", { read: true }) });
  const move = (delta) => act(async () => {
    const ids = [...queue.ids];
    const [moved] = ids.splice(queue.index, 1);
    ids.splice(queue.index + delta, 0, moved);
    await send("/api/reading/queue", "PUT", { edition_ids: ids });
  });
  const more = [
    e.unread > 1 ? { label: "Lu jusqu'au…", hint: "Cocher plusieurs tomes d'un coup", icon: "check", onClick: () => readUntil(e, reload) } : null,
    next && !queue && !e.in_queue ? { label: "À lire ensuite", hint: "Ajouter à la pile à lire", icon: "plus",
      onClick: () => guard(null, async () => { await send(queueUrl, "POST", {}); await reload(); }, { success: "Ajouté à la pile à lire." }) } : null,
    readVolumes(e.edition_id).length ? { label: "Retirer une lecture…", hint: "Tome coché par erreur, ou à relire", icon: "x", onClick: () => unread(e, readVolumes(e.edition_id), reload) } : null,
  ].filter(Boolean);
  const actions = [
    next ? Button({ write: true, label: `Lu : t.${next.number}`, icon: "check", size: "small", attrs: { "aria-label": `Lu : t.${next.number}, ${e.series}` },
      onClick: (ev) => {
        const message = announce(`${e.series} : tome ${next.number} marqué lu.`, [store.volume(next.id)].filter(Boolean), { read: true }); // avant d'écrire
        act(nextRead, { success: message })(ev);
      } }) : null,
    ...(queue ? [
      Button({ write: true, label: `Monter ${e.series}`, icon: "chevron-down", variant: "ghost", size: "small", iconOnly: true, attrs: { disabled: queue.index === 0, class: "btn btn--ghost btn--small btn--icon lib-up" }, onClick: move(-1) }),
      Button({ write: true, label: `Descendre ${e.series}`, icon: "chevron-down", variant: "ghost", size: "small", iconOnly: true, attrs: { disabled: queue.index === queue.ids.length - 1 }, onClick: move(1) }),
      Button({ write: true, label: "Retirer de la pile", icon: "x", variant: "ghost", size: "small", iconOnly: true, onClick: act(() => send(queueUrl, "DELETE")) }),
    ] : []),
    // Une ligne par série même sur téléphone : le geste courant est un bouton, le reste un menu.
    more.length ? Button({ write: true, label: `Autres actions, ${e.series}`, icon: "more", variant: "ghost", size: "small", iconOnly: true, attrs: { "aria-haspopup": "menu" }, onClick: (ev) => Menu(ev.currentTarget, more) }) : null,
  ];
  return h("li", { class: "lib-read-item" },
    h("a", { class: "lib-thumb lib-thumb--l", href: seriesHref(e.series_id), "aria-label": e.series }, Cover({ src: next?.image || e.cover, title: e.series })),
    h("div", { class: "lib-row-main" },
      h("a", { class: "lib-row-title", href: seriesHref(e.series_id), text: editionTitle(e) }),
      Meter({ value: e.read, max: e.owned, tone: "read", label: `${e.read} lus sur ${e.owned} possédés` }),
      h("span", { class: "muted xs", text: `${num(e.read)}/${num(e.owned)} lus${e.unread ? ` · ${plural(e.unread, "tome")} à lire` : ""}${e.last_read ? ` · dernière lecture ${relative(e.last_read)}` : ""}` })),
    h("div", { class: "lib-read-actions" }, actions));
}

/** Rattrapage : marque lus tous les tomes de l'édition jusqu'au numéro choisi (POST read-until). */
function readUntil(e, reload) {
  const left = store.volumesOf(e.edition_id).filter((v) => v.state === "possede" && !v.read);
  if (!left.length) return;
  const choice = select({ name: "tome", value: left[0].id }, left.map((v) => [v.id, `Tome ${v.number}`]));
  const when = select({ name: "dates", value: "jour" }, [["jour", "Aujourd'hui"], ["sortie", "À la sortie de chaque tome"], ["inconnue", "Je ne sais plus"]]);
  Modal({ title: `${e.series} : lu jusqu'au…`,
    content: h("div", { class: "stack" }, Field({ label: "Dernier tome lu", control: choice, help: "Ce tome et tous ceux d'avant seront marqués lus." }),
      Field({ label: "Date de lecture", control: when, help: "Une date déjà enregistrée ne change pas. « Je ne sais plus » laisse le tome hors de l'historique." })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Marquer lus", variant: "primary", icon: "check", onClick: (ev, modal) => guard(ev.currentTarget, async () => {
      const upTo = left.slice(0, left.findIndex((v) => v.id === choice.value) + 1);
      const message = announce(`${e.series} : lectures enregistrées.`, upTo, { read: true });
      const day = (v) => ({ jour: today(), sortie: v.release_date || null, inconnue: null })[when.value];
      await store.mutate({
        apply: () => { const undo = upTo.map((v) => store.patchVolume(v.id, { read: true, read_at: day(v) })); return () => undo.forEach((back) => back()); },
        run: () => send(`/api/volumes/${encodeURIComponent(choice.value)}/read-until`, "POST", { read: true, dates: when.value }),
      });
      modal.close(true);
      await reload();
      return message;
    }, { success: (message) => message }) }] });
}

/** Tomes lus d'une édition, du dernier au premier. */
const readVolumes = (editionId) => store.volumesOf(editionId).filter((v) => v.read).sort((a, b) => (b.number ?? 0) - (a.number ?? 0));

/** Correction : un tome lu, ou tous ceux proposés, redeviennent « à lire ». La possession ne change pas. */
function unread(e, volumes, reload) {
  const all = volumes.length > 1 ? [["tous", `Les ${num(volumes.length)} tomes`]] : [];
  const choice = select({ name: "tome", value: volumes[0].id }, [...volumes.map((v) => [v.id, `Tome ${v.number ?? "unique"}`]), ...all]);
  Modal({ title: `${e.series} : retirer une lecture`,
    content: h("div", { class: "stack" }, Field({ label: "Tome à remettre « à lire »", control: choice, help: "La date de lecture est effacée. Le tome reste dans votre collection." })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Retirer", variant: "primary", icon: "x", onClick: (ev, modal) => guard(ev.currentTarget, async () => {
      const chosen = choice.value === "tous" ? volumes : volumes.filter((v) => v.id === choice.value);
      try {
        for (const v of chosen) {
          await store.mutate({ apply: () => store.patchVolume(v.id, { read: false, read_at: null }), revalidate: false,
            run: () => send(`/api/volumes/${encodeURIComponent(v.id)}/read`, "POST", { read: false }) });
        }
      } finally { store.revalidate({ delay: 0 }); }
      modal.close(true);
      await reload?.();
    }, { success: `${e.series} : lecture retirée.` }) }] });
}

/** Lectures datées, regroupées par jour et par édition. */
export function readingEvents() { return eventsBy("read_at", (v) => v.read); }
/** Regroupe des tomes par jour et édition : [{ day, edition, volumes }], du plus récent au plus ancien. */
export function eventsBy(field, keep) {
  const events = new Map();
  for (const v of store.volumes()) {
    if (!keep(v) || !v[field]) continue;
    const day = v[field].slice(0, 10);
    const key = `${day}|${v.edition_id}`;
    if (!events.has(key)) events.set(key, { day, edition: store.edition(v.edition_id), volumes: [] });
    events.get(key).volumes.push(v);
  }
  return [...events.values()].filter((e) => e.edition).sort((a, b) => b.day.localeCompare(a.day) || a.edition.series.localeCompare(b.edition.series, "fr"));
}
export const volumeRange = (volumes) => {
  const numbers = volumes.map((v) => Number(v.number)).filter((n) => !Number.isNaN(n));
  return numbers.length ? `t. ${ranges(numbers)}` : "";
};

function history(query) {
  const all = readingEvents();
  const events = (query.trim() ? all.filter((e) => matching([e.edition], query).length) : all).slice(0, 100);
  if (!events.length && all.length) return [nothing()];
  if (!events.length) return [EmptyState({ icon: "clock", title: "Aucune lecture datée", text: "Marquez un tome lu : il apparaîtra ici, avec sa date.", action: { label: "Choisir une lecture", href: "#/lecture" } })];
  const days = new Map();
  for (const e of events) days.set(e.day, [...(days.get(e.day) || []), e]);
  return [...days].map(([day, list]) => h("section", { class: "stack-s" }, SectionHead({ title: date(day) }),
    h("ul", { class: "list card" }, list.map((e) => h("li", { class: "list-row" },
      h("a", { class: "lib-thumb", href: seriesHref(e.edition.series_id), tabindex: "-1", "aria-hidden": "true" }, Cover({ src: e.volumes[0].image || e.edition.cover, title: e.edition.series })),
      h("div", { class: "list-row-main" }, h("a", { class: "lib-row-title", href: seriesHref(e.edition.series_id), text: editionTitle(e.edition) }), h("small", { text: volumeRange(e.volumes) })),
      Button({ write: true, label: `Retirer une lecture, ${e.edition.series}`, icon: "x", variant: "ghost", size: "small", iconOnly: true,
        onClick: () => unread(e.edition, [...e.volumes].sort((a, b) => (b.number ?? 0) - (a.number ?? 0))) }))))));
}

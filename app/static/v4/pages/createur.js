/* Fiche d'un créateur : #/createur/<source:identifiant> (app/api_creators.py).
   Les œuvres viennent des sources connectées et des collections auxquelles on a accès : jamais présentées comme une
   bibliographie complète. Deux personnes de même nom restent séparées tant qu'on ne les relie pas soi-même. */
import { get, send } from "../core/api.js";
import { currentCollection, isReadOnly } from "../core/collections.js";
import { href } from "../core/router.js";
import { Button, Check, EmptyState, ErrorState, Modal, Notice, PageHead, SectionHead, Skeleton, Tag, guard, h, icon, toast } from "../core/ui.js";
import { date, dateTime, isHttps, plural } from "../core/format.js";
import { useCss } from "./collection-shared.js";

const enc = encodeURIComponent;
/** « 2024-03 » : date partielle donnée par la source, affichée telle quelle plutôt que complétée. */
const when = (text) => (!text ? null : text.length === 10 ? date(text) : text.split("-").reverse().join("/"));

export function render(root, params, ctx) {
  useCss("createur");
  let alive = true;
  const base = `/api/createurs/fiche/${enc(params.key)}`;
  const host = h("div", { class: "stack" }, Skeleton({ kind: "lines", count: 6 }));
  root.append(h("div", { class: "page" }, host));

  async function load() {
    try {
      const sheet = await get(base, { noQueue: true });
      if (!alive) return;
      draw(sheet);
      // Jamais lue : on la demande une fois, si une source est active et si l'on peut écrire ici.
      if (!sheet.checked_at && sheet.sources.some((s) => s.enabled) && !isReadOnly()) update(null);
    } catch (error) {
      if (alive) host.replaceChildren(PageHead({ title: "Créateur", back: { href: "#/collection/createurs", label: "Créateurs suivis" } }), ErrorState({ message: error.message, onRetry: load }));
    }
  }
  const update = (button) => guard(button, async () => {
    const sheet = await send(`${base}/actualiser`, "POST", {}, { noQueue: true });
    if (alive) draw(sheet);
  });

  function draw(s) {
    const online = s.sources.filter((x) => x.online);
    const off = online.filter((x) => !x.enabled);
    host.replaceChildren(...[
      PageHead({ title: s.name, subtitle: s.aliases.length ? `Aussi : ${s.aliases.join(", ")}` : null, back: { href: "#/collection/createurs", label: "Créateurs suivis" } }),
      h("div", { class: "btn-row" },
        Button({ label: s.follow ? "Réglages du suivi" : "Suivre", icon: "bell", variant: s.follow ? "secondary" : "primary", onClick: () => followDialog(s) }),
        s.follow ? Button({ label: "Ne plus suivre", variant: "ghost", onClick: (e) => guard(e.currentTarget, async () => {
          await send(`${base}/suivi`, "DELETE", undefined, { noQueue: true });
          toast("Créateur retiré de vos suivis.");
          await load();
        }) }) : null,
        online.some((x) => x.enabled) && !isReadOnly() ? Button({ label: "Actualiser", icon: "refresh", variant: "ghost", onClick: (e) => update(e.currentTarget) }) : null),
      ...(s.errors || []).map((e) => Notice({ tone: "warn", text: `${e.source} n'a pas répondu : ${e.message}` })),
      off.length ? Notice({ text: `${off.map((x) => x.source).join(", ")} : source inactive dans cette collection, rien n'y est demandé.` },
        h("p", {}, h("a", { href: href("/parametres", "connecteurs"), text: "Services connectés" }))) : null,
      online.length ? null : Notice({ text: "Créateur saisi ici : aucune source en ligne n'annonce ses nouveautés. Reliez-le à une autre fiche si vous reconnaissez la même personne." }),
      s.releases.length ? h("section", { class: "stack-s" }, SectionHead({ title: "Parutions récentes et à venir" }),
        h("ul", { class: "list card" }, s.releases.map((r) => h("li", { class: "list-row creator-row" },
          h("span", { class: "list-row-main" }, h("span", { text: `${r.series}${r.number != null ? ` — tome ${r.number}` : r.title ? ` — ${r.title}` : ""}` }),
            h("small", { text: [r.edition, r.publisher, `source : ${r.source}`].filter(Boolean).join(" · ") })),
          Tag(date(r.date), { tone: r.upcoming ? "unreleased" : "owned", icon: r.upcoming ? "calendar" : "package" }))))) : null,
      h("section", { class: "stack-s" }, SectionHead({ title: `Œuvres connues (${s.works.length})` }),
        h("p", { class: "muted small", text: partial(s, online) }),
        s.works.length ? h("ul", { class: "list card", dataset: { testid: "createur-oeuvres" } }, s.works.map(work))
          : EmptyState({ icon: "shelf", title: "Aucune œuvre connue", text: "Ni vos collections ni les sources lues n'en citent." })),
      s.same_name.length ? h("section", { class: "stack-s" }, SectionHead({ title: "Même nom, autres fiches" }),
        h("p", { class: "muted small", text: "Peut-être la même personne, peut-être un homonyme : MangaTrack ne les réunit pas tout seul." }),
        h("ul", { class: "list card" }, s.same_name.map((p) => h("li", { class: "list-row creator-row" },
          h("a", { class: "list-row-main", href: href("/createur", p.key) }, h("span", { text: p.name }), h("small", { text: p.source })),
          Button({ label: "C'est la même personne", size: "small", icon: "plus", onClick: (e) => guard(e.currentTarget, async () => {
            await send(`${base}/suivi`, "PUT", { ...filters(s), linked: [...s.sources.map((x) => x.key), p.key].slice(1) }, { noQueue: true });
            toast("Fiches reliées dans vos suivis.", { tone: "success" });
            await load();
          }) }))))) : null,
      h("p", { class: "muted small" }, "Sources : ", s.sources.map((x, i) => [i ? " · " : null,
        isHttps(x.url) ? h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, x.source, icon("external", "ico-s")) : x.source,
        x.checked_at ? ` (lue le ${dateTime(x.checked_at)})` : x.online ? " (pas encore lue)" : null])),
    ].filter(Boolean));
  }

  const filters = (s) => ({ roles: s.follow?.roles || [], languages: s.follow?.languages || [], kinds: s.follow?.kinds || [] });

  function followDialog(s) {
    const chosen = Object.fromEntries(Object.entries(filters(s)).map(([k, v]) => [k, new Set(v)]));
    const block = (title, key, items) => (items.length ? h("fieldset", { class: "creator-filter" }, h("legend", { text: title }),
      items.map((x) => Check({ label: x.label, checked: chosen[key].has(x.id), onChange: (on) => (on ? chosen[key].add(x.id) : chosen[key].delete(x.id)) }))) : null);
    const same = (x) => ({ id: x, label: x });
    Modal({ title: s.follow ? "Réglages du suivi" : `Suivre ${s.name}`,
      content: h("div", { class: "stack" },
        h("p", { text: "Vous serez prévenu des nouvelles œuvres citées par les sources. Ce qui existe déjà n'est pas annoncé, et rien n'est ajouté à vos achats." }),
        block("Rôles", "roles", s.choices.roles.map(same)), block("Langues", "languages", s.choices.languages), block("Types", "kinds", s.choices.kinds.map(same)),
        h("p", { class: "muted small", text: "Rien de coché : tout est annoncé. Une œuvre dont la source ne précise pas l'information est annoncée aussi." })),
      actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: s.follow ? "Enregistrer" : "Suivre", variant: "primary", onClick: async (e, m) => {
        const done = await guard(e.currentTarget, () => send(`${base}/suivi`, "PUT",
          { linked: s.sources.map((x) => x.key).slice(1), ...Object.fromEntries(Object.entries(chosen).map(([k, v]) => [k, [...v]])) }, { noQueue: true }));
        if (!done) return;
        m.close(true);
        toast(done.errors.length ? "Suivi enregistré. Une source n'a pas pu être lue : elle le sera plus tard, sans annoncer l'existant." : "Suivi enregistré.", { tone: "success" });
        await load();
      } }] });
  }
  load();
  return () => { alive = false; };
}

function partial(s, online) {
  const parts = [];
  if (!online.some((x) => x.checked_at)) parts.push("Seulement ce que contiennent vos collections : aucune source en ligne n'a encore été lue.");
  else parts.push("Résultats partiels : ce que les sources lues et vos collections connaissent, pas une bibliographie complète.");
  if (s.sources.some((x) => x.more)) parts.push("La source en connaît d'autres, plus anciennes.");
  return parts.join(" ");
}

function work(w) {
  const here = w.collections.find((c) => c.id === currentCollection()?.id) || (w.collections.length === 1 && !currentCollection() ? w.collections[0] : null);
  const target = here?.series_id || w.series_id;
  const text = [h("span", { text: w.title }), h("small", { text: [w.roles.join(", "), w.kind, when(w.released_on), `source : ${w.source}`].filter(Boolean).join(" · ") })];
  return h("li", { class: "list-row creator-row creator-work" },
    target ? h("a", { class: "list-row-main", href: href("/serie", target) }, text)
      : isHttps(w.url) ? h("a", { class: "list-row-main", href: w.url, target: "_blank", rel: "noopener noreferrer" }, text) : h("span", { class: "list-row-main" }, text),
    w.collections.map((c) => Tag(c.owned ? `${c.name} : ${plural(c.owned, "tome")}` : `${c.name} : suivie`, { tone: "owned", icon: "books" })));
}

/* Collection › Créateurs suivis : alertes de nouvelles œuvres et liste des suivis de la personne connectée. */
import { get, send } from "../core/api.js";
import { href } from "../core/router.js";
import { Button, EmptyState, ErrorState, Notice, SectionHead, Skeleton, Tag, guard, h, icon } from "../core/ui.js";
import { normalize } from "../core/search.js";
import { pageSearch } from "../core/page-search.js";
import { date, isHttps } from "../core/format.js";
import { useCss } from "./collection-shared.js";

export function renderCreators(host) {
  useCss("createur");
  let alive = true;
  let timer = null;
  let data = null;
  const body = h("div", { class: "stack" }, Skeleton({ kind: "lines", count: 5 }));
  const found = h("div", { class: "stack", hidden: true, "aria-live": "polite" });
  // Une recherche montre d'abord les suivis de ce nom, puis les autres créateurs de vos séries.
  const field = pageSearch({ label: "Chercher un créateur", placeholder: "Un créateur…", onInput: () => { clearTimeout(timer); timer = setTimeout(search, 200); } });
  host.append(found, body);

  async function search() {
    const q = field.value.trim();
    body.hidden = q.length >= 2;
    found.hidden = !body.hidden;
    if (!body.hidden) return;
    try {
      const people = await get(`/api/createurs/recherche?q=${encodeURIComponent(q.slice(0, 120))}`, { noQueue: true });
      if (!alive || field.value.trim() !== q) return;
      const mine = (data?.follows || []).filter((f) => normalize(f.name).includes(normalize(q)));
      const others = people.filter((p) => !p.followed && !mine.some((f) => f.key === p.key));
      const part = (title, rows) => (rows.length ? h("section", { class: "stack-s" }, SectionHead({ title }), h("ul", { class: "list card" }, rows)) : null);
      found.replaceChildren(...[part("Suivis", mine.map(followRow)), part("Autres créateurs de vos séries", others.map((p) => row(p.key, p.name, p.source))),
        mine.length || others.length ? null : h("p", { class: "muted", text: "Aucun créateur de ce nom dans vos collections." })].filter(Boolean));
    } catch (error) {
      if (alive && field.value.trim() === q) found.replaceChildren(ErrorState({ message: error.message, onRetry: search }));
    }
  }
  const row = (key, name, hint, extra) => h("li", { class: "list-row creator-row" },
    h("a", { class: "list-row-main", href: href("/createur", key) }, h("span", { text: name }), h("small", { text: hint })), extra, icon("chevron-right", "ico-s"));

  const followRow = (f) => row(f.key, f.name,
    [f.sources.map((s) => s.source).join(" + "), [...f.roles, ...f.kinds].join(", ") || "toutes ses œuvres", f.sources.every((s) => s.ready) ? null : "première lecture en attente"].filter(Boolean).join(" · "));

  async function load() {
    try {
      data = await get("/api/createurs", { noQueue: true });
      if (alive) draw(data);
    } catch (error) {
      if (alive) body.replaceChildren(ErrorState({ message: error.message, onRetry: load }));
    }
  }
  function draw({ follows, alerts, unread, connectors }) {
    if (!follows.length && !alerts.length) {
      body.replaceChildren(EmptyState({ icon: "user", title: "Aucun créateur suivi", text: "Ouvrez la fiche d'un auteur depuis une série ou la recherche, puis « Suivre » : vous serez prévenu de ses nouvelles œuvres." }));
      return;
    }
    const active = connectors.some((c) => c.enabled);
    body.replaceChildren(...[
      active ? null : Notice({ tone: "warn", text: "Aucune source active dans cette collection : les nouveautés ne sont pas recherchées depuis ici." },
        h("p", {}, h("a", { href: href("/parametres", "connecteurs"), text: "Services connectés" }))),
      alerts.length ? h("section", { class: "stack-s" }, SectionHead({ title: "Nouvelles œuvres" }),
        h("ul", { class: "list card", dataset: { testid: "createurs-alertes" } }, alerts.map((a) => {
          const text = [h("span", { text: a.title }), h("small", { text: [a.creators.join(", "), a.source ? `source : ${a.source}` : null, `repérée le ${date(a.created_at.slice(0, 10))}`].filter(Boolean).join(" · ") })];
          return h("li", { class: "list-row creator-row" },
            isHttps(a.url) ? h("a", { class: "list-row-main", href: a.url, target: "_blank", rel: "noopener noreferrer" }, text) : h("span", { class: "list-row-main" }, text),
            a.read_at ? null : Tag("Nouveau", { tone: "brand", icon: "bell" }));
        })),
        unread ? h("div", {}, Button({ label: "Tout marquer comme vu", icon: "check", onClick: (e) => guard(e.currentTarget, async () => { await send("/api/createurs/alertes/lues", "POST", {}, { noQueue: true }); await load(); }) })) : null) : null,
      h("section", { class: "stack-s" }, SectionHead({ title: `Suivis (${follows.length})` }),
        h("ul", { class: "list card" }, follows.map(followRow))),
    ].filter(Boolean));
  }
  load();
  return () => { alive = false; clearTimeout(timer); field.release(); };
}

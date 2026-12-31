/* Rapprochements de la vue « Toutes les collections » : séries jumelles et achats notés deux fois. ManaKura pose la question, la
   personne tranche. Une décision ne change que sa vue réunie et s'annule ; seul « Retirer de… » modifie une collection, après accord. */

import { COLLECTION_HEADER, get, send } from "../core/api.js";
import { collectionLabel, collections, isReadOnly } from "../core/collections.js";
import { Button, Field, Modal, Skeleton, confirmDialog, guard, h, input, toast } from "../core/ui.js";
import { date, eur, num, plural } from "../core/format.js";

const PATH = "/api/ensemble/rapprochements";
const SHOWN = 5;
const find = (id) => collections().find((c) => c.id === id);
const nameOf = (id) => { const c = find(id); return c ? collectionLabel(c) : "une collection"; };
const names = (sides) => sides.map((s) => nameOf(s.collection)).join(" et ");

export const decide = (kind, ids, choice) => send(PATH, "PUT", { kind, ids, choice });

/** Bloc « À vérifier » ; vide s'il n'y a rien à trancher ni à revoir. `onChange` : les totaux ont pu bouger. */
export function MatchesCard({ archives = false, onChange }) {
  const el = h("div", { dataset: { testid: "rapprochements" } });
  const choose = (kind, ids, choice, success) => (e) => guard(e.currentTarget, async () => { await decide(kind, ids, choice); await onChange(); }, { success });

  function seriesRow(t) {
    return h("li", { class: "list-row", dataset: { serie: t.ids.join(" ") } }, h("div", { class: "list-row-main" }, h("strong", { text: t.title }),
      h("small", { text: `Une fiche dans ${names(t.sides)} : est-ce la même série ?` }),
      h("div", { class: "btn-row" }, Button({ label: "Réunir", size: "small", variant: "primary", onClick: choose("series", t.ids, "reunir", "Séries réunies dans cette vue.") }),
        Button({ label: "Laisser distinctes", size: "small", onClick: choose("series", t.ids, "distinct", "Séries laissées distinctes.") }))));
  }

  async function withdraw(button, p, side) {
    const name = nameOf(side.collection);
    if (!await confirmDialog({ title: `Retirer cet achat de « ${name} » ?`, confirmLabel: "Retirer l'achat", danger: true,
      text: `${eur(p.amount)} quittent les dépenses de « ${name} » pour ${p.label}. Le tome y reste possédé, et l'autre collection ne change pas.` })) return;
    await guard(button, async () => {
      await send(`/api/ledger/${side.line}/retirer`, "POST", {}, { headers: { [COLLECTION_HEADER]: side.collection } });
      await onChange();
    }, { success: `Achat retiré de « ${name} ».` });
  }
  function purchaseRow(p) {
    return h("li", { class: "list-row", dataset: { achat: p.ids.join(" ") } }, h("div", { class: "list-row-main" }, h("strong", { text: p.label }),
      h("small", { text: `${eur(p.amount)}${p.booked_on ? ` le ${date(p.booked_on)}` : ""}, noté dans ${names(p.sides)} : est-ce normal ?` }),
      h("div", { class: "btn-row" }, Button({ label: "Compter une fois", size: "small", variant: "primary", onClick: choose("depenses", p.ids, "reunir", "Achat compté une seule fois ici.") }),
        Button({ label: "Deux achats", size: "small", onClick: choose("depenses", p.ids, "distinct", "Achats laissés distincts.") }),
        p.sides.filter((s) => find(s.collection) && !isReadOnly(find(s.collection))).map((s) => Button({ label: `Retirer de ${nameOf(s.collection)}`, size: "small", variant: "ghost", onClick: (e) => withdraw(e.currentTarget, p, s) })))));
  }
  function decidedRow(kind, item) {
    const said = kind === "series" ? { reunir: "séries réunies", distinct: "séries distinctes" } : { reunir: "achat compté une fois", distinct: "deux achats" };
    return h("li", { class: "list-row" }, h("div", { class: "list-row-main" }, h("span", { text: item.title || item.label }), h("small", { text: said[item.choice] })),
      Button({ label: "Revoir", size: "small", variant: "ghost", attrs: { "aria-label": `Revoir le choix : ${item.title || item.label}` }, onClick: choose(kind, item.ids, "oublier") }));
  }

  (async () => {
    let data;
    try { data = await get(`${PATH}${archives ? "?archives=true" : ""}`, { noQueue: true }); } catch { return; } // un confort : la synthèse se lit sans lui
    const open = [...data.series.map(seriesRow), ...data.purchases.map(purchaseRow)];
    const past = [...data.decided.series.map((i) => decidedRow("series", i)), ...data.decided.purchases.map((i) => decidedRow("depenses", i))];
    if (!open.length && !past.length) return;
    const list = h("ul", { class: "list" }, open.slice(0, SHOWN));
    const more = open.length > SHOWN ? Button({ label: `Afficher les ${num(open.length - SHOWN)} autres`, variant: "ghost", onClick: () => { list.append(...open.slice(SHOWN)); more.remove(); } }) : null;
    el.replaceChildren(h("section", { class: "card stack-s" }, h("h2", { class: "h3", text: open.length ? `À vérifier (${num(open.length)})` : "Rapprochements" }),
      open.length ? h("p", { class: "muted small", text: "Vos choix ne changent que cette vue, sauf « Retirer de… »." }) : null, open.length ? list : null, more,
      past.length ? h("details", { class: "disclosure" }, h("summary", { text: `Déjà décidé (${num(past.length)})` }), h("ul", { class: "list" }, past)) : null));
  })();
  return el;
}

/** Choisir à la main la série d'une autre collection à réunir avec celle-ci. */
export function linkDialog({ id, title, holders }, onDone) {
  const results = h("ul", { class: "list" });
  const field = input({ type: "search", value: title, "aria-label": "Titre de l'autre série" });
  let turn = 0;
  const modal = Modal({ title: "Réunir avec une autre série", content: h("div", { class: "stack-s" },
    h("p", { class: "muted small", text: `« ${title} » et la série choisie compteront pour une seule dans cette vue. Vos collections ne changent pas.` }),
    Field({ label: "Chercher la série", control: field }), results), actions: [{ label: "Annuler", variant: "ghost", value: false }], keepsDraft: true });
  async function search() {
    const mine = ++turn;
    results.replaceChildren(Skeleton({ kind: "lines", count: 3 }));
    try {
      const found = await get(`/api/ensemble/series?${new URLSearchParams({ q: field.value.trim().slice(0, 200), archives: "true" })}`, { noQueue: true });
      if (mine !== turn) return;
      const others = found.items.filter((i) => i.id !== id && !i.collections.some((c) => holders.includes(c.id))).slice(0, 12);
      results.replaceChildren(...(others.length ? others.map((i) => h("li", { class: "list-row" }, h("div", { class: "list-row-main" }, h("span", { text: i.title }), h("small", { text: `${i.collections.map((c) => nameOf(c.id)).join(", ")} · ${plural(i.possessions, "tome")}` })),
        Button({ label: "Réunir", size: "small", attrs: { "aria-label": `Réunir avec ${i.title}` }, onClick: (e) => guard(e.currentTarget, async () => { await decide("series", [id, i.id], "reunir"); modal.close(true); await onDone(); }, { success: "Séries réunies dans cette vue." }) })))
        : [h("li", { class: "muted small", text: "Aucune autre série dans vos autres collections." })]));
    } catch (error) { if (mine === turn) { results.replaceChildren(); toast(error.message, { tone: "error" }); } }
  }
  let timer = null;
  field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 250); });
  search();
}

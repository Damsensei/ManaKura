/* Achats — outils partagés par les onglets d'Achats, le mode magasin et l'ajout (lot L5).
   Trois prix à ne jamais confondre (exigence 7) :
   - prix public : relevé chez une boutique ou saisi pour l'édition (source affichée) ;
   - prix estimé : barème de la catégorie (toujours marqué « estimé ») ;
   - payé : ligne du registre des dépenses (/api/ledger), seule source de « payé ». */

import * as store from "../core/store.js";
import { get, send } from "../core/api.js";
import { Button, Check, Field, Modal, Notice, Segmented, Tag, guard, h, icon, input, select, toast } from "../core/ui.js";
import { date, eur, plural, toNumber, today } from "../core/format.js";
import { watchVolumes } from "../core/mana.js";

export { toNumber, today };

/** Charge une feuille de page une seule fois (servie par /assets/v4/css/pages/<nom>.css). */
export function ensureCss(name) {
  const hrefCss = `/assets/v4/css/pages/${name}.css`;
  if (document.querySelector(`link[data-page-css="${name}"]`)) return;
  document.head.append(h("link", { rel: "stylesheet", href: hrefCss, dataset: { pageCss: name } }));
}

export const MAIL_HELP = "Le serveur d'envoi se règle dans Paramètres › Notifications › E-mail.";

export const thisMonth = () => today().slice(0, 7);

/** Le prix d'un tome est-il une estimation (moyenne) ? Même règle que le serveur (purchases.py). */
export const isEstimated = (source) => /^prix moyen/i.test(source || "");

/** Libellé de la source d'un prix public/estimé. */
export function sourceLabel(source) {
  if (!source) return "source inconnue";
  if (source === "manuel") return "prix saisi pour l'édition";
  if (/^prix moyen/i.test(source)) return `estimé : ${source}`;
  if (source === "editeur:bnf") return "prix éditeur officiel (BnF)";
  if (/^tarif BnF /.test(source)) return `tarif éditeur BnF · ${source.slice(10)}`;
  if (source === "googlebooks") return "prix catalogue Google Books";
  const shop = (store.settings().shops || []).find((s) => s.id === source);
  return `relevé ${shop?.name || source}`;
}

/** Prix « catalogue » d'un tome : { value, estimated, text } (jamais un montant payé). */
export function catalogPrice(v) {
  if (!v || v.price_new === null || v.price_new === undefined) return null;
  const estimated = isEstimated(v.price_source);
  return { value: Number(v.price_new), estimated, source: v.price_source, text: `${estimated ? "Prix estimé" : "Prix public"} ${eur(v.price_new)} · ${sourceLabel(v.price_source)}` };
}

/** Tag de prix : « 7,20 € estimé » / « 7,20 € public ». */
export function PriceTag(v) {
  const p = catalogPrice(v);
  if (!p) return Tag("Prix inconnu", { tone: "unreleased", icon: "info" });
  return h("span", { class: ["price-tag", p.estimated && "is-estimated"], title: p.text },
    h("b", { class: "num", text: eur(p.value) }), " ", p.estimated ? "estimé" : "public");
}

/** Prix prévu d'un article ; à défaut, celui du catalogue. Une estimation, jamais un montant payé. */
export const plannedPrice = (t) => t.price ?? todoVolume(t)?.price_new ?? null;

const decimal = (value) => Number(value).toFixed(2).replace(".", ",");
/** Champ d'un montant réel : vide tant que rien n'est saisi. `estimate` se lit en filigrane et se reprend d'un geste. */
export function PaidField({ label = "Prix payé (€)", name = "price", value = null, estimate = null, help = null }) {
  const control = moneyInput(name, value != null ? decimal(value) : "", estimate != null ? { placeholder: `≈ ${decimal(estimate)}` } : {});
  const field = Field({ label, control, help: help || "Laissez vide si vous ne le savez plus : aucune dépense n'est inventée." });
  if (estimate != null && value == null) {
    const use = Button({ label: `Payé ${eur(estimate)}`, size: "small", variant: "ghost", onClick: () => { control.value = decimal(estimate); use.remove(); control.focus(); } });
    field.append(h("div", {}, use));
  }
  return field;
}

export const moneyInput = (name, value, attrs = {}) => input({ name, type: "text", inputmode: "decimal", autocomplete: "off", value: value ?? "", placeholder: "0,00", ...attrs });

/** Lit un formulaire de montants ; lève une erreur lisible si un montant est illisible. */
export function readMoney(form, name, label) {
  const n = toNumber(form.elements[name]?.value);
  if (Number.isNaN(n) || (n !== null && n < 0)) throw new Error(`${label} : montant invalide.`);
  return n;
}

/** Recharge liste d'achats + données (possession, états) après une écriture. */
export async function refreshAll() {
  await store.reloadTodos().catch(() => {});
  store.revalidate({ delay: 0 });
}

/** Tome lié à une ligne de liste (ou null pour un article libre). */
export const todoVolume = (t) => (t.kind === "volume" && t.ref_id ? store.volume(t.ref_id) : null);

/** Le tome est-il paru ? (précommande sinon) */
export function isReleased(v) {
  if (!v) return true;
  if (v.state === "possede" || v.state === "manquant" || v.release_known === false) return true; // paru, date réelle inconnue
  return Boolean(v.release_date) && v.release_date <= today();
}

// ------------------------------------------------------------------ comparateur de prix (replié)
/**
 * Comparateur multi-boutiques (GET /api/shops/search, même chemin poli que le mode magasin :
 * robots.txt, délai par domaine), affiché dans un <details> : n'appelle le serveur qu'à l'ouverture.
 * Les boutiques sans recherche directe (ou connecteur coupé) donnent un lien seulement.
 */
export function ShoppingSearch({ query, volume, compare = true } = {}) {
  const label = volume ? `${volume.series} — tome ${volume.number}` : query.trim();
  const item = volume ? { kind: "volume", ref_id: volume.id, label } : { kind: "libre", label };
  const actions = h("div", { class: "btn-row" });
  const showList = () => actions.replaceChildren(Button({ label: "Voir la liste d’achats", href: "#/achats" }));
  const saved = store.todos().some((row) => ["a_acheter", "commande", "precommande"].includes(row.status)
    && (volume ? row.kind === "volume" && row.ref_id === volume.id : row.kind === "libre" && row.label === label));
  if (saved) showList();
  else actions.append(Button({ write: true, label: "Ajouter à la liste d’achats", icon: "plus", onClick: (event) =>
    guard(event.currentTarget, async () => {
      await send("/api/todos", "POST", item, { noQueue: true });
      showList();
      await store.reloadTodos().catch(() => {});
    }, { success: "Liste d’achats mise à jour." }),
  }));
  // compare: false → le mode magasin a sa propre recherche directe (« En boutique ») : pas de doublon.
  return h("section", { class: "card stack-s" }, h("h2", { text: label }), actions,
    compare ? PriceCompare({ volume, query: volume ? undefined : query }) : null);
}

export function PriceCompare({ volume, query } = {}) {
  const body = h("div", { class: "stack-s compare-body" });
  const details = h("details", { class: "compare" }, h("summary", {}, icon("euro"), "Comparer les prix en boutique"), body);
  let loaded = false;
  const load = async (refresh = false) => {
    body.replaceChildren(h("p", { class: "muted small", text: "Recherche dans les boutiques…" }));
    try {
      const isbn = volume?.isbn || "";
      const text = query || (volume ? `${volume.series} ${volume.number ?? ""}`.trim() : "");
      const params = new URLSearchParams(isbn ? { isbn } : { q: text });
      if (refresh) params.set("refresh", "1");
      const res = await get(`/api/shops/search?${params}`, { noQueue: true });
      body.replaceChildren(...compareRows(res, { isbn, text }), h("div", { class: "btn-row" }, Button({ label: "Relancer", icon: "refresh", size: "small", variant: "ghost", onClick: () => load(true) })));
    } catch (error) {
      body.replaceChildren(Notice({ tone: "warn", text: error.message }));
    }
  };
  details.addEventListener("toggle", () => { if (details.open && !loaded) { loaded = true; load(); } });
  return details;
}

const COMPARE_STATUS = { ok: "aucun prix lisible", introuvable: "aucun résultat", refuse: "lecture refusée (lien seulement)", desactive: "lien seulement", erreur: "indisponible" };

/** Boutiques sans recherche directe : lien seulement, jamais lues (comme en mode magasin). */
function linkOnlyShops(done, { isbn, text }) {
  return (store.settings().shops || []).filter((s) => !done.has(s.id) && s.url && !/mangacollec/i.test(s.url)).map((s) => {
    if (/\{isbn10?\}/.test(s.url) && !isbn) return null;
    const url = s.url.replace("{isbn10}", encodeURIComponent(isbn)).replace("{isbn}", encodeURIComponent(isbn)).replace("{query}", encodeURIComponent(text));
    return h("li", {}, h("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: s.name }));
  }).filter(Boolean);
}

function compareRows(res, ctx) {
  const rows = [];
  const offers = [];
  for (const shop of res.results || []) {
    const priced = (shop.results || []).filter((r) => r.price && r.match !== false).sort((a, b) => a.price - b.price);
    offers.push({ shop, best: priced[0], count: priced.length });
  }
  offers.sort((a, b) => (a.best ? a.best.price : 1e9) - (b.best ? b.best.price : 1e9));
  for (const { shop, best, count } of offers) {
    const status = best ? null : (COMPARE_STATUS[shop.status] || "indisponible");
    rows.push(h("li", { class: "compare-row" },
      h("span", { class: "grow" }, h("span", { text: shop.name }), " ", Tag(shop.condition === "occasion" ? "occasion" : "neuf", { tone: shop.condition === "occasion" ? "loan" : "owned" })),
      best ? h("b", { class: "num", text: `${count > 1 ? "à partir de " : ""}${eur(best.price)}` }) : h("small", { class: "muted", text: status }),
      h("a", { class: "btn btn--ghost btn--small", href: best?.url || shop.url_recherche, target: "_blank", rel: "noopener noreferrer" }, icon("external"), h("span", { class: "sr-only", text: `Ouvrir ${shop.name}` }))));
  }
  const others = linkOnlyShops(new Set((res.results || []).map((s) => s.shop)), ctx);
  return [
    h("p", { class: "muted xs", text: "Prix affichés par les boutiques (prix public relevé maintenant), à vérifier sur le site. Rien n'est enregistré comme payé." }),
    rows.length ? h("ul", { class: "compare-list" }, rows) : h("p", { class: "muted small", text: "Aucune boutique n'a de recherche directe (Paramètres › Prix et boutiques)." }),
    others.length ? h("div", { class: "stack-s" }, h("p", { class: "muted xs", text: "Autres boutiques (lien seulement) :" }), h("ul", {}, others)) : null,
  ].filter(Boolean);
}

// ------------------------------------------------------------------ dialogues d'achat
function dialogForm(fields, onSubmit) {
  const form = h("form", { class: "form-grid form-grid--compact", novalidate: true }, fields);
  form.addEventListener("submit", (e) => { e.preventDefault(); onSubmit(); });
  return form;
}

/** Commander (ou précommander) un ou plusieurs articles : prix, port, boutique, réf./lot. */
export function orderDialog(todos, { onDone, shop = "" } = {}) {
  const list = Array.isArray(todos) ? todos : [todos];
  const single = list.length === 1 ? list[0] : null;
  const vol = single ? todoVolume(single) : null;
  const preorders = list.filter((t) => !isReleased(todoVolume(t))).length;
  // Une estimation gardée par une ancienne version dans l'article n'est pas un prix convenu.
  const agreed = single && single.price !== vol?.price_new ? single.price : null;
  let condition = single?.condition || "neuf";
  const fields = [
    single ? PaidField({ label: "Prix du tome (€)", value: agreed, estimate: vol?.price_new, help: catalogPrice(vol)?.text || "Laisser vide si inconnu" }) : null,
    Field({ label: list.length > 1 ? "Frais de port du lot (€)" : "Frais de port (€)", control: moneyInput("shipping", single?.shipping ?? ""), help: list.length > 1 ? "Comptés une seule fois, sur le premier article." : null }),
    Field({ label: "Boutique", control: input({ name: "shop", value: shop || single?.shop || "", maxlength: "100", autocomplete: "off" }) }),
    Field({ label: "Réf. de commande / lot", control: input({ name: "ref", value: single?.order_ref || "", maxlength: "100", autocomplete: "off" }) }),
    Field({ label: "Date de commande", control: input({ name: "ordered_at", type: "date", value: today(), max: today() }) }),
    h("div", { class: "field" }, h("span", { class: "field-label", text: "État" }),
      Segmented({ label: "État", value: condition, options: [{ value: "neuf", label: "Neuf" }, { value: "occasion", label: "Occasion" }], onChange: (v) => { condition = v; } })),
    preorders ? h("div", { class: "full" }, Notice({ text: `${preorders > 1 ? `${preorders} tomes ne sont` : "Ce tome n'est"} pas encore paru${preorders > 1 ? "s" : ""} : précommande. Le montant est engagé au mois de sortie et payé à la réception, jamais deux fois.` })) : null,
  ];
  let modal;
  const submit = async () => {
    const form = modal.body.querySelector("form");
    const btn = modal.foot.querySelector(".btn--primary");
    await guard(btn, async () => {
      const shipping = readMoney(form, "shipping", "Frais de port");
      const price = single ? readMoney(form, "price", "Prix") : null;
      const base = { shop: form.elements.shop.value.trim() || null, order_ref: form.elements.ref.value.trim() || null, ordered_at: form.elements.ordered_at.value || null, condition };
      let made = 0;
      for (const [i, t] of list.entries()) {
        await send(`/api/todos/${t.id}/order`, "POST", { ...base, price: single ? price : null, shipping: i === 0 ? shipping : null });
        made += 1;
      }
      modal.close(true);
      await refreshAll();
      onDone?.(made);
    }, { success: list.length > 1 ? `${list.length} articles commandés` : (preorders ? "Précommande enregistrée" : "Commande enregistrée") });
  };
  modal = Modal({
    title: list.length > 1 ? `Commander ${list.length} articles` : (preorders ? `Précommander ${single.label}` : `Commander ${single.label}`),
    content: dialogForm(fields, () => submit()),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: preorders && single ? "Précommander" : "Commander", variant: "primary", icon: "package", onClick: () => submit() }],
  });
  return modal;
}

/** Réception : le prix payé réel (défaut : prix de la commande) entre au registre une seule fois. */
export function receiveDialog(todos, { onDone } = {}) {
  const list = Array.isArray(todos) ? todos : [todos];
  const single = list.length === 1 ? list[0] : null;
  // Plusieurs articles : on coche ce qui est arrivé (colis partiel), commande par commande.
  const orders = single ? [] : ordersOf(list);
  const arrived = new Set((orders.length > 1 ? orders[0][2] : list).map((t) => t.id));
  const checks = h("div", { class: "stack-s basket-items" });
  const drawChecks = () => checks.replaceChildren(...list.map((t) => Check({ label: `${t.label}${t.price != null ? ` · ${eur(t.price)}` : ""}`, checked: arrived.has(t.id),
    onChange: (on) => { if (on) arrived.add(t.id); else arrived.delete(t.id); } })));
  if (!single) drawChecks();
  const fields = [
    orders.length > 1 ? Field({ label: "Commande reçue", control: select({ name: "order", value: orders[0][0], on: { change: (e) => {
      arrived.clear();
      (orders.find(([key]) => key === e.target.value)?.[2] || list).forEach((t) => arrived.add(t.id));
      drawChecks();
    } } }, [...orders.map(([key, label]) => [key, label]), ["*", `Toutes (${list.length})`]]) }) : null,
    single ? null : h("fieldset", { class: "field full" }, h("legend", { class: "field-label", text: "Articles arrivés" }), checks),
    single ? PaidField({ value: single.price, estimate: todoVolume(single)?.price_new, help: "Prix réellement payé, port à part. Vide : aucune dépense enregistrée." }) : null,
    Field({ label: "Date de réception", control: input({ name: "received_at", type: "date", value: today(), max: today() }) }),
    h("div", { class: "full" }, Notice({ text: single?.status === "precommande" || list.some((t) => t.status === "precommande")
      ? "Précommande : la dépense est imputée à la date de réception."
      : "Commande : la dépense est imputée à la date de commande ; le tome devient possédé." })),
  ];
  let modal;
  const submit = async () => {
    const form = modal.body.querySelector("form");
    const btn = modal.foot.querySelector(".btn--primary");
    await guard(btn, async () => {
      const price = single ? readMoney(form, "price", "Prix payé") : null;
      const received = list.filter((t) => arrived.has(t.id));
      if (!received.length) throw new Error("Cochez au moins un article arrivé.");
      const said = watchVolumes(received.filter((t) => t.kind === "volume").map((t) => t.ref_id));
      for (const t of received) await send(`/api/todos/${t.id}/receive`, "POST", { received_at: form.elements.received_at.value || null, price: single ? price : null });
      modal.close(true);
      await refreshAll();
      await store.load({ force: true }).catch(() => {});
      onDone?.(received.length);
      return said(single ? "Reçu : ajouté à la collection." : `${plural(received.length, "article reçu", "articles reçus")} : ajoutés à la collection.`);
    }, { success: (text) => text });
  };
  modal = Modal({ title: list.length > 1 ? "Confirmer la réception" : `Réception — ${single.label}`, content: dialogForm(fields, () => submit()),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Marquer reçu", variant: "primary", icon: "check", onClick: () => submit() }] });
  return modal;
}

/** Remboursement (montant ≤ payé + port) : ligne négative au registre. */
export function refundDialog(todo, { onDone } = {}) {
  const ceiling = (Number(todo.price) || 0) + (Number(todo.shipping) || 0);
  let modal;
  const submit = async () => {
    const form = modal.body.querySelector("form");
    await guard(modal.foot.querySelector(".btn--primary"), async () => {
      const amount = readMoney(form, "amount", "Montant");
      if (amount === null) throw new Error("Montant : obligatoire.");
      await send(`/api/todos/${todo.id}/refund`, "POST", { amount, refunded_at: form.elements.refunded_at.value || null });
      modal.close(true);
      await refreshAll();
      onDone?.();
    }, { success: "Remboursement enregistré" });
  };
  modal = Modal({
    title: `Remboursement — ${todo.label}`,
    content: dialogForm([
      Field({ label: "Montant remboursé (€)", control: moneyInput("amount", todo.refund ?? String(ceiling.toFixed(2)).replace(".", ",")), help: `Au plus ${eur(ceiling)} (prix + port payés).` }),
      Field({ label: "Date du crédit", control: input({ name: "refunded_at", type: "date", value: todo.refunded_at || today() }) }),
    ], () => submit()),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Rembourser", variant: "primary", onClick: () => submit() }],
  });
  return modal;
}

/** Libellé d'un seuil d'alerte occasion. */
export const targetLabel = (value) => (value != null ? `Alerte occasion ≤ ${eur(value)}` : "Alerte occasion");

/** Seuil d'alerte occasion d'un tome de la liste, ou d'une série en envie ({ series_id, used_target }). */
export function targetDialog(item, { onDone } = {}) {
  const series = item.series_id && !item.ref_id ? item.series_id : null;
  const value = series ? item.used_target : item.target_price;
  let modal;
  const save = (target) => guard(modal.foot.querySelector(".btn--primary"), async () => {
    const amount = target === undefined ? readMoney(modal.body.querySelector("form"), "target", "Seuil") : target;
    if (amount === 0) throw new Error("Seuil : plus de 0 €, ou vide pour aucune alerte.");
    await send(series ? `/api/wishlist/series/${encodeURIComponent(series)}/target` : `/api/todos/${item.id}/target`, "PUT", { target_price: amount });
    modal.close(true);
    if (!series) await refreshAll();
    onDone?.();
  }, { success: "Alerte enregistrée" });
  modal = Modal({
    title: "Alerte occasion",
    content: h("div", { class: "stack-s" },
      dialogForm([Field({ label: series ? "M'alerter si un tome d'occasion est à (€) ou moins" : "M'alerter si une occasion est à (€) ou moins", full: true, control: moneyInput("target", value != null ? String(value).replace(".", ",") : ""), help: "Port compris quand le site l'annonce. Vide = aucune alerte." })], () => save()),
      h("p", { class: "muted small", text: `${series ? "Vaut pour chaque tome paru, tant que vous n'en possédez aucun. " : ""}Prix relus régulièrement (Paramètres › Prix et boutiques) ; l'alerte s'affiche ici et part sur Discord s'il est relié. Le neuf n'alerte pas : son prix est fixé par l'éditeur.` })),
    actions: [value != null ? { label: "Retirer l'alerte", variant: "danger", onClick: () => save(null) } : null,
      { label: "Annuler", variant: "ghost", value: false }, { label: "Enregistrer", variant: "primary", onClick: () => save() }].filter(Boolean),
  });
  return modal;
}

/** Ajoute des tomes à la liste « à acheter ». Leur prix du catalogue reste au catalogue : il n'est pas un prix prévu. */
export async function addVolumesToList(volumes, { priority = 2 } = {}) {
  const items = volumes.filter(Boolean).map((v) => ({ kind: "volume", ref_id: v.id, label: `${v.series} t.${v.number}`, priority }));
  if (!items.length) return 0;
  let added = 0;
  for (let i = 0; i < items.length; i += 1000) added += (await send("/api/todos/bulk", "POST", { items: items.slice(i, i + 1000) })).added || 0;
  await refreshAll();
  return added;
}

/** Commandes distinctes d'une liste d'articles : [clé, libellé, articles] (boutique, référence, date). */
function ordersOf(list) {
  const orders = new Map();
  for (const t of list) {
    const key = [t.shop || "", t.order_ref || "", t.ordered_at || ""].join("|");
    if (!orders.has(key)) orders.set(key, []);
    orders.get(key).push(t);
  }
  return [...orders].map(([key, items]) => {
    const [shop, ref, day] = key.split("|");
    return [key, `${[shop || "Sans boutique", ref && `réf. ${ref}`, day && date(day)].filter(Boolean).join(" · ")} (${items.length})`, items];
  });
}

/** Précommande en un geste : met le tome en liste si besoin, puis commande (précommande si non paru). */
export async function preorderVolume(v, { price } = {}) {
  let todo = store.todos().find((t) => t.kind === "volume" && t.ref_id === v.id && t.status !== "achete");
  if (!todo) {
    await send("/api/todos", "POST", { kind: "volume", ref_id: v.id, label: `${v.series} t.${v.number}`, price: price ?? null });
    await store.reloadTodos();
    todo = store.todos().find((t) => t.kind === "volume" && t.ref_id === v.id && t.status !== "achete");
  }
  if (!todo) throw new Error("Article introuvable après l'ajout à la liste.");
  const res = await send(`/api/todos/${todo.id}/order`, "POST", { price: price ?? null, ordered_at: today() });
  await refreshAll();
  return res;
}

/** Réglages de budget lus depuis le store (pas d'appel). */
export const budgetSettings = () => {
  const s = store.settings();
  return { monthly: Number(s.monthly_budget) || 0, strict: Boolean(s.budget_strict), carry: Boolean(s.budget_carry_over), shipping: Number(s.shipping_per_order) || 0 };
};

export const fetchOverview = (month) => get(`/api/budget/overview${month ? `?month=${month}` : ""}`);

/** « date courte » ou « date inconnue ». */
export const dateOr = (iso, fallback = "date inconnue") => (iso ? date(iso) : fallback);

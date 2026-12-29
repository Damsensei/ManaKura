/* Prix d'un tome — « à partir de » (fiche d'un tome, listes) et comparaison complète (au moment d'acheter :
   Achats › Ma liste, Achats › Envies, fiche d'un tome).
   Contrats : GET /api/volumes/{id}/prices (derniers relevés, `best` = offre la moins chère de chaque état ; jamais de
   réseau), POST /api/volumes/{id}/prices (relevé, tâche de fond suivie ligne par ligne), GET /api/volumes/{id}/shops (liens). */
import { get, send } from "../core/api.js";
import { href } from "../core/router.js";
import { Button, Field, Modal, Notice, Skeleton, Tag, guard, h, icon, select, toast } from "../core/ui.js";
import { date, dateTime, eur } from "../core/format.js";
import { ExternalLink, StatusTag, offerPrice, statusHelp, statusOf, usePrixCss, valueDate, valueSource } from "./prix-common.js";

const enc = encodeURIComponent;
const address = (id) => `/api/volumes/${enc(id)}/prices`;
const CONDITIONS = [["neuf", "Neuf", "owned"], ["occasion", "Occasion", "loan"]];

/** « Neuf à partir de 7,20 € · FNAC » et « Occasion à partir de 2,52 € · FNAC », avec date et lien.
 *  `best` vient du serveur (pricing.best_offers) ; `number` = tome concerné quand la ligne résume une série. */
export function BestPrices(best = {}, { empty = null } = {}) {
  usePrixCss();
  const rows = CONDITIONS.filter(([key]) => best[key]).map(([key, label, tone]) => {
    const offer = best[key];
    return h("li", { class: "best-price", dataset: { condition: key, shop: offer.shop } }, Tag(label, { tone }),
      h("span", {}, "à partir de ", h("b", { class: "num", text: eur(offer.price) })),
      h("span", { class: "muted small", text: [offer.number != null ? `tome ${offer.number}` : null, `le ${date(offer.checked_at)}`].filter(Boolean).join(" · ") }),
      offer.url ? ExternalLink(offer.url, offer.name, { srLabel: " (nouvel onglet)" }) : h("span", { text: offer.name }));
  });
  return rows.length ? h("ul", { class: "best-prices", "aria-label": "Prix les plus bas relevés" }, rows) : empty ? h("p", { class: "muted small", text: empty }) : null;
}

/** Fiche d'un tome : prix les plus bas, valeur retenue, et la comparaison à la demande. */
export function PriceSummary(v, { owned = false } = {}) {
  usePrixCss();
  const TITLE = "Prix";
  const host = h("section", { class: "card stack-s tome-value", "aria-label": TITLE, dataset: { testid: "prix-valeur" } },
    h("h3", { class: "h3", text: TITLE }), Skeleton({ kind: "lines", count: 2 }));
  const load = async () => {
    const data = await get(address(v.id), { noQueue: true });
    const val = data.valuation || {};
    host.replaceChildren(
      h("div", { class: "row-between" }, h("h3", { class: "h3", text: TITLE }),
        Button({ label: owned ? "Détail des prix" : "Comparer les prix", icon: "euro", size: "small", variant: owned ? "ghost" : "secondary",
          onClick: () => compareDialog(v).closed.then(() => { if (host.isConnected) load().catch(() => {}); }) })),
      BestPrices(data.best, { empty: "Aucun prix de boutique relevé pour l'instant." }),
      h("p", { class: "small value-source" }, owned ? "Valeur estimée " : "Prix indicatif ",
        h("b", { class: "num", dataset: { testid: "valeur-tome" }, text: val.price != null ? eur(val.price) : "—" }), " · ",
        h("span", { text: valueSource(val) }), " · ", h("span", { class: "muted", text: valueDate(val) }), " ",
        val.estimated ? Tag("estimation", { tone: "unreleased", icon: "info" }) : null));
  };
  load().catch((error) => host.replaceChildren(h("h3", { class: "h3", text: TITLE }), Notice({ tone: "warn", text: `Prix indisponibles : ${error.message}` })));
  return host;
}

/** Fenêtre « Comparer les prix ». `tomes` : [{id, number}] pour choisir le tome d'une série. */
export function compareDialog(v, { title = `${v.series} — tome ${v.number ?? "?"}`, tomes = null } = {}) {
  const host = h("div", {}, PriceBlock(v));
  const choice = tomes?.length > 1 ? select({ name: "tome", value: v.id }, tomes.map((t) => [t.id, `Tome ${t.number ?? "?"}`])) : null;
  choice?.addEventListener("change", () => host.replaceChildren(PriceBlock({ id: choice.value })));
  return Modal({ title: `Comparer les prix : ${title}`, content: h("div", { class: "stack-s" }, choice ? Field({ label: "Tome", control: choice }) : null, host),
    actions: [{ label: "Fermer", variant: "ghost", value: false }] });
}

/** Comparaison complète d'un tome : une ligne par boutique et par état, achat direct, Google Books, barème.
 *  Affiche les relevés enregistrés ; une boutique jamais lue ou lue depuis plus longtemps que la durée
 *  de cache (72 h) est relue à l'ouverture, les autres jamais (`refresh` : ce que le serveur relirait). */
export function PriceBlock(v) {
  usePrixCss();
  const host = h("section", { class: "stack-s tome-value", "aria-label": "Prix par boutique", dataset: { testid: "prix-comparer" } }, Skeleton({ kind: "lines", count: 3 }));
  let info = { links: [] };
  const load = async () => { const data = await get(address(v.id), { noQueue: true }); draw(data); return data; };
  /** Suit la comparaison : chaque boutique s'affiche dès qu'elle a répondu. */
  const follow = async () => {
    let data = await load();
    while (data.job?.running && host.isConnected) {
      await new Promise((resolve) => { setTimeout(resolve, 1500); });
      if (host.isConnected) data = await load();
    }
    return data;
  };
  const compare = async () => {
    await send(address(v.id), "POST", {}, { noQueue: true });
    const data = await follow();
    if (!host.isConnected || data.job?.running) return;
    if (data.job?.error) toast(`Comparaison interrompue : ${data.job.error}`, { tone: "error" });
    else toast("Prix comparés.", { tone: "success" });
  };
  const external = (url, cls, ...children) => h("a", { class: cls, href: url, target: "_blank", rel: "noopener noreferrer" }, ...children);
  const draw = (data) => {
    const on = data.connectors || {};
    const running = Boolean(data.job?.running);
    const plan = data.refresh || {};
    const off = !(on.shops || on.googlebooks);
    const button = Button({ write: true, label: running ? "Comparaison en cours…" : "Actualiser les prix", icon: "refresh", size: "small",
      attrs: { disabled: running || off || !plan.possible, title: off ? "Connecteurs « Boutiques » et « Google Books » désactivés" : null },
      onClick: (event) => guard(event.currentTarget, compare) });
    // Une ligne par boutique configurée et par état trouvé (la meilleure offre) ; boutique non relevée = simple lien.
    // Connecteur coupé : un seul message, les lignes restent des liens.
    const links = info.links || [];
    const rows = (data.shops || []).filter((r) => r.status !== "desactive");
    const lines = links.flatMap((link) => {
      const found = rows.filter((r) => r.shop === link.id);
      return found.length ? found.map((row) => ({ link, row })) : [{ link, row: null }];
    });
    lines.push(...rows.filter((r) => !links.some((l) => l.id === r.shop)).map((row) => ({ link: null, row })));
    const pending = (row) => running && (plan.shops || []).includes(row.shop) && (row.tried_at || row.checked_at || "") < data.job.started_at;
    const buy = links.filter((l) => l.buy_url);
    host.replaceChildren(...[
      BestPrices(data.best),
      buy.length ? h("div", { class: "btn-row" }, buy.map((l) => external(l.buy_url, "btn btn--primary btn--small", icon("cart"), `Acheter sur ${l.name}`, icon("external", "ico-s")))) : null,
      h("div", { class: "row-between" }, h("h4", { class: "value-sub", text: "Boutiques" }), button),
      !off && !running && !plan.possible && plan.next_at ? h("p", { class: "muted xs", dataset: { testid: "prix-cache" }, text: `Prix gardés ${plan.hours} h : prochain relevé possible le ${dateTime(plan.next_at)}.` }) : null,
      on.shops ? null : h("p", { class: "muted xs", text: "Relevé en boutique coupé (connecteur « Boutiques » désactivé) : liens seulement." }),
      on.shops || on.googlebooks ? null : h("p", { class: "muted xs" }, h("a", { href: href("/parametres", "prix"), text: "Activer la recherche de prix (Paramètres › Prix et boutiques)" })),
      lines.length
        ? h("ul", { class: "value-shops tome-shops", "aria-busy": String(running) }, lines.map(({ link, row }) => shopLine(link, row, row && pending(row))))
        : h("p", { class: "muted small", text: "Aucune boutique configurée (Paramètres › Prix et boutiques)." }),
      on.shops ? h("p", { class: "muted xs", text: "Meilleure offre affichée par chaque site, à vérifier avant d'acheter. Rien n'est enregistré comme payé." }) : null,
      googleCard(data.googlebooks || {}),
      data.bareme ? h("p", { class: "muted xs", text: `Barème ${data.bareme.label} : ${eur(data.bareme.price)} (estimation${data.bareme.date ? ` du ${date(data.bareme.date)}` : ""}), utilisé faute de prix observé.` }) : null,
    ].filter(Boolean));
  };
  get(`/api/volumes/${enc(v.id)}/shops`, { noQueue: true }).catch(() => ({ links: [] }))
    .then((found) => { info = found; return follow(); })
    .then((data) => (data.refresh?.due && !data.job?.running ? compare() : null))
    .catch((error) => host.replaceChildren(Notice({ tone: "warn", text: `Prix indisponibles : ${error.message}` })));
  return host;
}

/** Une offre : boutique, état, prix (« à partir de » si plusieurs offres), port, vendeur, date du relevé. */
function shopLine(link, row, pending) {
  const name = link?.name || row?.name || row?.shop;
  const condition = row?.condition || link?.condition;
  const found = row?.status === "ok" && row.price != null;
  const facts = !found ? [] : [
    row.offers > 1 ? `${row.offers} offres` : null,
    row.shipping > 0 ? `+ ${eur(row.shipping)} de port` : row.shipping === 0 ? "port offert" : null,
    row.shipping == null && row.total > row.price ? `${eur(row.total)} avec les frais du site` : null,
    row.seller ? `vendu par ${row.seller}` : row.marketplace ? "vendeur tiers" : null,
    row.checked_at ? `relevé le ${dateTime(row.checked_at)}` : null].filter(Boolean);
  const text = pending ? "Recherche en cours…" : !row ? "lien seulement" : found ? facts.join(" · ") : statusHelp(row.status, row.detail);
  const url = found ? row.url : link?.url || row?.url;
  return h("li", { class: "value-shop", dataset: { shop: link?.id || row?.shop, status: pending ? "en_cours" : row?.status || "lien", condition } },
    h("div", { class: "value-shop-main" },
      h("span", { class: "value-shop-name", text: name }),
      Tag(condition === "occasion" ? "occasion" : "neuf", { tone: condition === "occasion" ? "loan" : "owned" }),
      row && !found && !pending ? StatusTag(row.status) : null,
      found ? h("b", { class: "num", text: offerPrice(row.price, row.offers) }) : null,
      found && (row.in_stock === 0 || row.in_stock === false) ? h("small", { class: "muted", text: "indisponible" }) : null),
    h("small", { class: "muted", text }),
    found && row.detail && !pending ? h("small", { class: "muted", text: row.detail }) : null,
    url ? ExternalLink(url, found ? "Ouvrir" : "Voir sur le site", { cls: "value-shop-link", srLabel: ` ${name} (nouvel onglet)` }) : null);
}

/** Carte Google Books (« résumé Google ») : titre, éditeur, date, résumé ; sinon statut lisible. */
function googleCard(book) {
  const head = h("div", { class: "value-shop-main" }, h("h4", { class: "value-sub", text: "Google Books" }), StatusTag(book.status));
  if (book.status !== "ok") {
    const why = book.status === "refuse" ? "Google Books indisponible (quota atteint ou accès refusé) : le barème prend le relais."
      : book.status === "desactive" ? "Connecteur « Google Books » désactivé : pas de résumé ni de prix catalogue."
        : book.status === "introuvable" ? "ISBN inconnu de Google Books." : statusOf(book.status).label;
    return h("div", { class: "value-google is-empty", dataset: { status: book.status || "" } }, head, h("p", { class: "muted small", text: why }),
      book.detail && book.status !== "desactive" ? h("p", { class: "muted xs", text: book.detail }) : null);
  }
  const meta = [book.publisher, book.published ? `paru ${String(book.published).length === 10 ? date(book.published) : book.published}` : null, book.pages ? `${book.pages} p.` : null].filter(Boolean).join(" · ");
  return h("div", { class: "value-google", dataset: { status: "ok" } }, head,
    book.title ? h("p", { class: "value-google-title", text: book.title }) : null,
    meta ? h("p", { class: "muted small", text: meta }) : null,
    book.price != null ? h("p", { class: "small" }, h("b", { class: "num", text: eur(book.price) }), ` ${book.currency || ""} · ${book.price_kind === "retailPrice" ? "prix de vente" : "prix catalogue"}`) : null,
    book.description ? h("details", { class: "disclosure value-google-desc" }, h("summary", { text: "Résumé" }), h("p", { class: "small", text: book.description })) : null,
    h("p", { class: "muted xs" }, book.checked_at ? `Lu le ${dateTime(book.checked_at)}${book.cached ? " (cache)" : ""}` : "", book.url ? [" · ", ExternalLink(book.url, "Google Books", { srLabel: " (nouvel onglet)" })] : null));
}

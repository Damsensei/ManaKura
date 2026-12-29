/* Collection › À vendre : exemplaires en double, mise en vente, ventes et annulation.
   Seuls les doubles se vendent (le premier exemplaire d'un tome n'est jamais proposé) ; un exemplaire en vente
   reste compté dans la collection jusqu'à la vente. Le serveur refait tous les contrôles (app/sales.py).
   Contrats : GET /api/ventes, PUT|DELETE /api/ventes/annonces, POST /api/ventes, PATCH /api/ventes/{uid}, POST /api/ventes/{uid}/annuler. */
import { get, send } from "../core/api.js";
import { currentCollection, isReadOnly } from "../core/collections.js";
import { href } from "../core/router.js";
import * as store from "../core/store.js";
import { pageSearch } from "../core/page-search.js";
import { Button, CollectionTarget, EmptyState, ErrorState, Field, Modal, Notice, Segmented, Skeleton, Tag, append, confirmDialog, guard, h, input, toast } from "../core/ui.js";
import { date, eur, num, plural } from "../core/format.js";
import { ensureCss, moneyInput, readMoney, today } from "./achats-common.js";

const title = (c) => `${c.series} t.${c.number ?? "?"}`;
const detail = (c) => [c.edition, c.condition, c.special, c.location, c.paid_price != null ? `payé ${eur(c.paid_price)}` : null].filter(Boolean).join(" · ");
const typed = (value) => (value == null ? "" : String(value).replace(".", ","));

/** Identifiant de la demande : la même demande renvoyée (double clic, réseau coupé) ne vend qu'une fois.
    crypto.randomUUID n'existe pas en http sur le réseau local. */
const requestId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");

/** Stock de chaque tome une fois les exemplaires choisis partis. */
function remaining(copies) {
  const left = new Map();
  for (const c of copies) left.set(c.volume_id, (left.get(c.volume_id) ?? c.stock) - 1);
  return left;
}

/** Fenêtre commune : exemplaires concernés, collection, refus détaillés du serveur. */
function dialog({ name, copies, after, fields, line, confirm, run, done }) {
  ensureCss("ventes");
  const refused = h("div", { "aria-live": "polite" });
  const left = remaining(copies);
  const el = h("form", { class: "stack-s", novalidate: true, on: { submit: (e) => { e.preventDefault(); submit(); } } },
    CollectionTarget({ label: "Dans la collection" }),
    h("ul", { class: "list sale-lines" }, copies.map((c, i) => h("li", { class: "list-row" },
      h("div", { class: "list-row-main" }, h("span", { text: title(c) }), h("small", { text: detail(c) || "Exemplaire en double" }),
        h("small", { text: after(left.get(c.volume_id)) })), line?.(c, i)))),
    h("div", { class: "form-grid form-grid--compact" }, fields), refused);
  const modal = Modal({ title: name, content: el, actions: [{ label: "Annuler", variant: "ghost", value: false },
    { label: confirm, variant: "primary", icon: "check", onClick: () => submit() }] });
  function submit() {
    return guard(modal.foot.querySelector(".btn--primary"), async () => {
      refused.replaceChildren();
      let result;
      try {
        result = await run(el);
      } catch (error) {
        if (error.conflicts?.length) {
          const byUid = new Map(copies.map((c) => [c.uid, c]));
          refused.replaceChildren(Notice({ tone: "warn", text: "Rien n'a été enregistré :" },
            h("ul", {}, error.conflicts.map((x) => h("li", { text: `${byUid.has(x.copy) ? title(byUid.get(x.copy)) : "Exemplaire"} — ${x.reason}` })))));
        }
        throw error;
      }
      modal.close(true);
      await done(result);
    });
  }
  el.querySelector("input")?.focus();
  return modal;
}

const staying = (n) => `${plural(n, "exemplaire")} en stock après la vente`;

/** « Vendu… » : prix réel et frais de chaque exemplaire, date et canal communs. */
export function saleDialog(copies, done) {
  const request = requestId();
  const channel = copies.every((c) => c.channel === copies[0].channel) ? copies[0].channel : null;
  return dialog({
    name: copies.length > 1 ? `Vendre ${num(copies.length)} exemplaires` : "Exemplaire vendu", copies, after: staying,
    line: (c, i) => h("div", { class: "sale-money" },
      Field({ label: "Prix de vente (€)", control: moneyInput(`price-${i}`, typed(c.asking_price)) }),
      Field({ label: "Frais (€)", control: moneyInput(`fees-${i}`, "") })),
    fields: [Field({ label: "Date de vente", control: input({ name: "sold_at", type: "date", value: today(), max: today() }) }),
      Field({ label: "Canal", control: input({ name: "channel", maxlength: "120", value: channel || "", placeholder: "Bourse, site, ami…", autocomplete: "off" }) })],
    confirm: "Enregistrer la vente",
    run: (el) => send("/api/ventes", "POST", { request_id: request, items: copies.map((c, i) => ({
      copy: c.uid, price: readMoney(el, `price-${i}`, "Prix de vente"), fees: readMoney(el, `fees-${i}`, "Frais") || 0,
      sold_at: el.elements.sold_at.value || null, channel: el.elements.channel.value.trim() || null })) }, { noQueue: true }),
    done: async (result) => {
      // Demande renvoyée après une coupure : la vente a pu être annulée entre-temps depuis un autre écran.
      if (result.sales.some((s) => s.cancelled_at)) toast("Cette vente avait déjà été enregistrée, puis annulée : rien n'a été vendu de nouveau.", { tone: "info" });
      else if (result.sales.every((s) => s.price == null)) toast("Vente enregistrée, prix inconnu : aucune recette n'est comptée.", { tone: "success" });
      else toast("Vente enregistrée : la recette est au registre, à part des dépenses.", { tone: "success" });
      await done();
    },
  });
}

/** « Modifier la vente » : la vente reste la même, ses anciens montants sont remplacés au registre. `reload` : relire la liste. */
function editDialog(x, reload) {
  const seen = { price: x.price, fees: x.fees || 0, sold_at: x.sold_at, channel: x.channel };
  return dialog({
    name: "Modifier la vente", copies: [x], after: () => (x.copy_exists ? "Reste vendu : votre stock ne change pas" : "Exemplaire supprimé depuis la vente"),
    fields: [Field({ label: "Prix de vente (€)", control: moneyInput("price", typed(x.price)), help: "Vide : prix inconnu." }),
      Field({ label: "Frais (€)", control: moneyInput("fees", x.fees ? typed(x.fees) : "") }),
      Field({ label: "Date de vente", control: input({ name: "sold_at", type: "date", value: x.sold_at || "", max: today() }) }),
      Field({ label: "Canal", control: input({ name: "channel", maxlength: "120", value: x.channel || "", placeholder: "Bourse, site, ami…", autocomplete: "off" }) })],
    confirm: "Enregistrer",
    run: async (el) => {
      const values = { price: readMoney(el, "price", "Prix de vente"), fees: readMoney(el, "fees", "Frais") || 0,
        sold_at: el.elements.sold_at.value || null, channel: el.elements.channel.value.trim() || null };
      try {
        return await send(`/api/ventes/${encodeURIComponent(x.uid)}`, "PATCH", { ...values, seen }, { noQueue: true });
      } catch (error) {
        if (error.status === 409) reload(); // modifiée ou annulée ailleurs : la liste, dessous, montre l'état actuel
        throw error;
      }
    },
    done: async () => { toast("Vente modifiée : le registre suit.", { tone: "success" }); await reload(); },
  });
}

/** « Mettre en vente » : l'exemplaire reste possédé et compté. */
export function announceDialog(copies, done) {
  const first = copies[0];
  return dialog({
    name: "Mettre en vente", copies,
    after: () => "Reste dans votre collection jusqu'à la vente",
    fields: [Field({ label: copies.length > 1 ? "Prix souhaité par exemplaire (€)" : "Prix souhaité (€)", control: moneyInput("asking", typed(first.asking_price)), help: "Facultatif." }),
      Field({ label: "Canal", control: input({ name: "channel", maxlength: "120", value: first.channel || "", placeholder: "Bourse, site, ami…", autocomplete: "off" }), help: "Pour mémoire : MangaTrack ne publie rien." })],
    confirm: "Mettre en vente",
    run: (el) => send("/api/ventes/annonces", "PUT", { copies: copies.map((c) => c.uid), asking_price: readMoney(el, "asking", "Prix souhaité"),
      channel: el.elements.channel.value.trim() || null }, { noQueue: true }),
    done: async () => { toast(`${plural(copies.length, "exemplaire")} en vente.`, { tone: "success" }); await done(); },
  });
}

/** « Retirer de la liste » : rien n'est vendu, l'exemplaire reste en stock. */
export async function withdraw(copies) {
  const { withdrawn } = await send("/api/ventes/annonces", "DELETE", { copies: copies.map((c) => c.uid) }, { noQueue: true });
  toast(`${plural(withdrawn, "exemplaire retiré", "exemplaires retirés")} de la liste, toujours en stock.`, { tone: "success" });
}

/** Annulation confirmée. → true si la vente est annulée. */
export async function cancelSale(uid, name, button, copyExists = true) {
  if (!await confirmDialog({ title: "Annuler cette vente ?", confirmLabel: "Annuler la vente", cancelLabel: "Garder la vente",
    text: copyExists ? `${name} : le même exemplaire revient dans votre stock, sa recette et ses frais sont retirés du registre.`
      : `${name} : l'exemplaire a été supprimé, il ne reviendra pas dans votre stock. La recette et les frais sont retirés du registre.` })) return false;
  const result = await guard(button, () => send(`/api/ventes/${encodeURIComponent(uid)}/annuler`, "POST", {}, { noQueue: true }));
  if (!result) return false;
  toast(`Vente annulée : ${plural(result.stock, "exemplaire")} en stock.`, { tone: "success" });
  return true;
}

export function renderSales(host, params) {
  ensureCss("ventes");
  let data = null;
  let view = ["doubles", "vendus"].includes(params?.query?.liste) ? params.query.liste : "vente";
  let redraw = () => {};
  const search = pageSearch({ label: "Filtrer les exemplaires", placeholder: "Mes ventes…", onInput: () => redraw() });
  const chosen = new Set();

  async function load() {
    try {
      data = await get("/api/ventes");
      const known = new Set(data.copies.map((c) => c.uid));
      for (const uid of chosen) if (!known.has(uid)) chosen.delete(uid);
      draw();
    } catch (error) {
      host.replaceChildren(ErrorState({ message: error.message, onRetry: load }));
    }
  }
  /** Après une écriture : listes relues, sélection vidée, compteurs du reste de l'application rafraîchis. */
  const reload = async () => { chosen.clear(); store.revalidate({ delay: 0 }); await load(); };

  function draw() {
    const s = data.summary;
    const readOnly = isReadOnly(currentCollection());
    if (!s.doubles && !data.sales.length) {
      host.replaceChildren(EmptyState({ icon: "copy", title: "Aucun double à vendre",
        text: "Seuls les exemplaires en plus se vendent : le premier de chaque tome reste toujours dans la collection.",
        action: readOnly ? undefined : { label: "Voir mes doublons", href: href("/collection", "doublons") } }));
      return;
    }
    const list = h("div", { class: "stack-s" });
    redraw = () => drawList(list, readOnly);
    host.replaceChildren(
      CollectionTarget({ label: "Ventes de la collection" }),
      h("dl", { class: "card sale-summary" }, [
        ["En vente", num(s.listed), s.asking ? `${eur(s.asking)} demandés` : ""], ["Vendus", num(s.sold), [s.unknown_price ? `${num(s.unknown_price)} sans prix` : "", s.to_check ? `${num(s.to_check)} à vérifier` : ""].filter(Boolean).join(" · ")],
        ["Recette", s.revenue == null ? "inconnue" : eur(s.revenue), s.fees ? `${eur(s.fees)} de frais` : ""], ["Net reçu", s.net == null ? "inconnu" : eur(s.net), s.unknown_price ? "hors recettes inconnues" : "à part des dépenses"],
      ].map(([label, value, hint]) => h("div", {}, h("dt", { text: label }), h("dd", { class: "num", text: value }), h("dd", { class: "muted xs", text: hint })))),
      h("div", { class: "sale-tools" },
        Segmented({ label: "Exemplaires affichés", value: view, options: [
          { value: "vente", label: `En vente (${num(s.listed)})` }, { value: "doubles", label: `Mes doubles (${num(s.doubles)})` }, { value: "vendus", label: `Vendus (${num(s.sold)})` },
        ], onChange: (value) => { view = value; chosen.clear(); drawList(list, readOnly); } })),
      list);
    drawList(list, readOnly);
  }

  function drawList(list, readOnly) {
    const words = search.value.toLocaleLowerCase("fr").split(/\s+/).filter(Boolean);
    const matches = (c) => {
      const text = [title(c), c.edition, c.condition, c.location, c.channel, c.isbn].filter(Boolean).join(" ").toLocaleLowerCase("fr");
      return words.every((w) => text.includes(w));
    };
    if (view === "vendus") {
      const sales = data.sales.filter(matches);
      list.replaceChildren(sales.length ? h("ul", { class: "list card" }, sales.map((x) => saleRow(x, readOnly))) : h("p", { class: "muted small", text: words.length ? "Aucune vente ne correspond." : "Aucune vente." }));
      return;
    }
    const copies = data.copies.filter((c) => (view === "doubles" || c.status === "a_vendre") && matches(c));
    if (!copies.length) {
      list.replaceChildren(h("p", { class: "muted small", text: view === "vente" && !words.length ? "Rien en vente. Choisissez un exemplaire dans « Mes doubles »." : "Aucun exemplaire ne correspond." }));
      return;
    }
    const bar = h("div", { class: "sale-bar", role: "group", "aria-label": "Exemplaires sélectionnés" });
    const drawBar = () => {
      const picked = data.copies.filter((c) => chosen.has(c.uid));
      const listed = picked.filter((c) => c.status === "a_vendre");
      bar.hidden = !picked.length;
      bar.replaceChildren(h("strong", { class: "grow", text: plural(picked.length, "exemplaire sélectionné", "exemplaires sélectionnés") }),
        Button({ label: "Mettre en vente…", icon: "euro", size: "small", onClick: () => announceDialog(picked, reload) }),
        listed.length ? Button({ label: "Retirer de la liste", icon: "x", size: "small", variant: "ghost", onClick: (e) => takeOff(e.currentTarget, listed) }) : "",
        Button({ label: "Vendu…", icon: "check", size: "small", variant: "primary", onClick: () => saleDialog(picked, reload) }));
    };
    list.replaceChildren(h("ul", { class: "list card" }, copies.map((c) => copyRow(c, readOnly, drawBar))), bar);
    drawBar();
  }

  const takeOff = (button, copies) => guard(button, async () => { await withdraw(copies); await reload(); });

  function copyRow(c, readOnly, drawBar) {
    const box = h("input", { type: "checkbox", checked: chosen.has(c.uid), disabled: Boolean(c.blocked), "aria-label": `Sélectionner ${title(c)}`,
      on: { change: (e) => { if (e.target.checked) chosen.add(c.uid); else chosen.delete(c.uid); drawBar(); } } });
    const onSale = c.status === "a_vendre";
    const buttons = onSale
      ? [Button({ label: "Retirer de la liste", size: "small", variant: "ghost", onClick: (e) => takeOff(e.currentTarget, [c]) }),
        Button({ label: "Vendu…", icon: "check", size: "small", onClick: () => saleDialog([c], reload) })]
      : [Button({ label: "Mettre en vente…", icon: "euro", size: "small", onClick: () => announceDialog([c], reload) })];
    return h("li", { class: "list-row sale-row", dataset: { copy: c.uid, status: c.status } },
      readOnly ? null : h("label", { class: "check sale-check" }, box),
      h("div", { class: "list-row-main" }, h("a", { href: href("/serie", c.series_id, "tome", c.volume_id), text: title(c) }),
        h("small", { text: `${detail(c) || "Exemplaire en double"} · ${plural(c.stock, "exemplaire")} en stock` }),
        c.channel ? h("small", { text: `Canal : ${c.channel}` }) : null),
      onSale ? Tag(c.asking_price != null ? `En vente ${eur(c.asking_price)}` : "En vente", { tone: "loan", icon: "euro" }) : null,
      c.blocked ? Tag(c.blocked, { tone: "unreleased", icon: "shield" }) : null,
      readOnly || c.blocked ? null : h("div", { class: "btn-row" }, buttons));
  }

  function saleRow(x, readOnly) {
    const money = [x.price == null ? "prix inconnu" : eur(x.price), x.fees ? `${eur(x.fees)} de frais${x.price == null ? " en dépense" : `, net ${eur(x.net)}`}` : null];
    const row = h("li", { class: "list-row sale-row", dataset: { sale: x.uid } },
      h("div", { class: "list-row-main" }, x.series_id ? h("a", { href: href("/serie", x.series_id, "tome", x.volume_id), text: title(x) }) : h("span", { text: title(x) }),
        h("small", { text: [x.edition, x.sold_at ? `vendu le ${date(x.sold_at)}` : "date inconnue", x.channel, ...money].filter(Boolean).join(" · ") }),
        x.check ? h("small", { text: x.check }) : null));
    append(row, [x.cancelled_at ? Tag("Vente annulée", { tone: "unreleased", icon: "x" }) : null,
      !readOnly && !x.cancelled_at ? h("div", { class: "btn-row" },
        Button({ label: "Modifier la vente", icon: "edit", size: "small", onClick: () => editDialog(x, reload) }),
        Button({ label: "Annuler la vente", size: "small", variant: "ghost",
          onClick: async (e) => { if (await cancelSale(x.uid, title(x), e.currentTarget, x.copy_exists)) await reload(); } })) : null]);
    return row;
  }

  host.replaceChildren(Skeleton({ kind: "lines", count: 6 }));
  load();
  return () => search.release();
}

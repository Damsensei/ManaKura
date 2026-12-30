/* Outils d'édition de la fiche série (appelés par serie.js) :
   - EditionTools(édition) dans chaque bloc d'édition : suivre / ne plus suivre, prix unitaire,
     plage « 3-12 » possédés ou non, coffrets (liste, posséder, créer), nouveaux tomes ;
   - SeriesEditions() sous les grilles : doublons à trancher, autres éditions à suivre, créer une autre édition ;
   - deleteLocalSeries() : suppression définitive d'une série locale (menu ⋯ de la fiche).
   Les coffrets et les éditions non suivies viennent de GET /api/series/{id}/sheet (fourni par ctx.sheet()).
   Contrats : PUT /api/editions/{id}/follow {following}, PUT /api/editions/{id}/price {unit_price},
   POST /api/editions/{id}/owned-range {numbers, owned}, GET|POST /api/boxes, PUT /api/boxes/{id}/owned {owned},
   POST /api/local/editions/{id}/volumes {numbers?, release_date?, isbn?, owned, paid_price?}, POST /api/volumes/{id}/doublon {into}, POST /api/series/{id}/editions,
   DELETE /api/local/series/{id}. */
import * as store from "../core/store.js";
import { send } from "../core/api.js";
import { Button, Check, Field, Notice, Tag, confirmDialog, guard, h, input, select, toast } from "../core/ui.js";
import { date, eur, ranges } from "../core/format.js";
import { watch } from "../core/mana.js";
import { undoToast } from "../core/undo.js";
import { moneyInput, readMoney, sourceLabel } from "./achats-common.js";

const enc = encodeURIComponent;
const RANGE = /^\d+(-\d+)?(,\d+(-\d+)?)*$/;
const isLocal = (id) => String(id || "").startsWith("local-");
/** « 3 - 12 ; 15 » → « 3-12,15 » (le serveur découpe aussi sur les espaces). */
const cleanRange = (value) => String(value || "").trim().replace(/\s*[-–]\s*/g, "-").replace(/\s*[,;]\s*|\s+/g, ",");

function form(label, children, onSubmit) {
  const el = h("form", { class: "stack-s", novalidate: true, "aria-label": label }, children);
  el.addEventListener("submit", (event) => {
    event.preventDefault();
    onSubmit(el, event.submitter || el.querySelector("button[type=submit]"));
  });
  return el;
}

/** Tomes cités par un coffret et absents de la fiche : à créer, sinon ils ne seront jamais comptés. */
const unknownNumbers = (result) => (result?.unknown_numbers?.length ? ` Absents de cette édition, à créer dans « Nouveaux tomes » : ${result.unknown_numbers.join(", ")}.` : "");
function readRange(control, label = "Tomes") {
  const value = cleanRange(control.value);
  if (!RANGE.test(value)) {
    control.setAttribute("aria-invalid", "true");
    control.focus();
    throw new Error(`${label} : format « 3-12, 15 ».`);
  }
  control.removeAttribute("aria-invalid");
  return value;
}

/**
 * Outils d'une édition : EditionTools(édition, { sheet: () => /sheet|null, reload: async () => {} }).
 * L'élément expose `refresh()` (valeurs affichées, coffrets) sans toucher aux saisies en cours.
 */
export function EditionTools(edition, ctx) {
  const eid = enc(edition.id);
  const follow = h("div", { class: "row-between serie-tool-row" });
  const price = h("p", { class: "small" });
  const boxes = h("div", { class: "stack-s" });
  const current = () => store.edition(edition.id) || edition;

  function refresh() {
    const e = current();
    const following = e.following === "suivie";
    follow.replaceChildren(
      h("p", { class: "small grow", text: following ? "Édition suivie : sorties, manquants et alertes." : "Édition non suivie : ses sorties ne sont pas signalées." }),
      Button({ write: true, label: following ? "Ne plus suivre l'édition" : "Suivre l'édition", icon: following ? null : "star", size: "small", variant: following ? "ghost" : "primary",
        onClick: (event) => guard(event.currentTarget, async () => {
          await send(`/api/editions/${eid}/follow`, "PUT", { following: !following }, { noQueue: true });
          await ctx.reload();
        }, { success: following ? "Édition plus suivie." : "Édition suivie." }) }));
    price.textContent = e.unit_price != null ? `Prix unitaire : ${eur(e.unit_price)} (${sourceLabel(e.unit_price_source)})` : "Prix unitaire : inconnu";
    drawBoxes();
  }

  function drawBoxes() {
    const info = ctx.sheet();
    const list = info ? (info.editions.find((x) => x.id === edition.id)?.boxes || []) : null;
    if (!list) { boxes.replaceChildren(h("p", { class: "muted small", text: "Chargement des coffrets…" })); return; }
    boxes.replaceChildren(list.length
      ? h("ul", { class: "list card" }, list.map((box) => h("li", { class: "list-row serie-box", dataset: { boxId: box.id } },
        h("div", { class: "list-row-main" }, h("span", { text: box.title }),
          h("small", { text: [box.numbers?.length ? `t. ${ranges(box.numbers)}` : null, box.price != null ? eur(box.price) : null].filter(Boolean).join(" · ") || "contenu non détaillé" })),
        box.owned ? Tag("Possédé", { tone: "owned", icon: "check" }) : null,
        Button({ write: true, label: box.owned ? "Je ne l'ai plus" : "J'ai ce coffret", size: "small", variant: box.owned ? "ghost" : "secondary",
          onClick: (event) => guard(event.currentTarget, async () => {
            const told = watch((e) => e.series_id === edition.series_id);
            const result = await send(`/api/boxes/${enc(box.id)}/owned`, "PUT", { owned: !box.owned }, { noQueue: true });
            await ctx.reload();
            toast(told(box.owned ? "Coffret retiré : ses tomes restent possédés, sa dépense aussi." : `Coffret possédé : ${result.volumes_marked || 0} tome(s) marqué(s) possédé(s).${unknownNumbers(result)}`), { tone: "success" });
          }) }))))
      : h("p", { class: "muted small", text: "Aucun coffret pour cette édition." }));
  }

  // Prix unitaire.
  const unit = moneyInput("unit_price", current().unit_price_source === "manuel" && current().unit_price != null ? String(current().unit_price).replace(".", ",") : "", { "aria-label": "Prix unitaire (€)" });
  const priceForm = form("Prix unitaire de l'édition", [
    price,
    h("div", { class: "row serie-inline", "data-write": true }, Field({ label: "Prix unitaire (€)", control: unit }),
      Button({ label: "Enregistrer le prix", variant: "primary", size: "small", type: "submit" }),
      Button({ label: "Prix par défaut", variant: "ghost", size: "small", onClick: (event) => guard(event.currentTarget, async () => {
        await send(`/api/editions/${eid}/price`, "PUT", { unit_price: null }, { noQueue: true });
        unit.value = "";
        await ctx.reload();
      }, { success: "Prix par défaut rétabli." }) })),
  ], (el, button) => guard(button, async () => {
    const value = readMoney(el, "unit_price", "Prix unitaire");
    if (value === null) throw new Error("Prix unitaire : indiquez un montant (ou « Prix par défaut »).");
    await send(`/api/editions/${eid}/price`, "PUT", { unit_price: value }, { noQueue: true });
    await ctx.reload();
  }, { success: "Prix unitaire enregistré." }));

  // Plage de tomes possédés.
  const numbers = input({ name: "numbers", placeholder: "3-12", maxlength: "200", inputmode: "numeric", autocomplete: "off" });
  const range = async (button, owned) => guard(button, async () => {
    const told = watch((e) => e.id === edition.id);
    const result = await send(`/api/editions/${eid}/owned-range`, "POST", { numbers: readRange(numbers), owned }, { noQueue: true });
    const unknown = (result.missing_numbers || []).length ? ` (inconnus : ${result.missing_numbers.join(", ")})` : "";
    await ctx.reload();
    undoToast(told(`${result.changed} tome(s) ${owned ? "marqué(s) possédé(s)" : "retiré(s) de la collection"}${unknown}.`), [result], ctx.reload);
  });
  const rangeForm = form("Plage de tomes", [
    h("div", { class: "row serie-inline" }, Field({ label: "Tomes (ex. 3-12, 15)", control: numbers }),
      Button({ label: "Je les ai", icon: "check", size: "small", variant: "primary", type: "submit" }),
      Button({ label: "Je ne les ai plus", size: "small", variant: "ghost", onClick: (event) => range(event.currentTarget, false) })),
  ], (el, button) => range(button, true));

  // Nouveau coffret.
  const box = {
    title: input({ name: "title", maxlength: "200", required: true, autocomplete: "off", placeholder: "Coffret tomes 1 à 4" }),
    numbers: input({ name: "numbers", maxlength: "200", placeholder: "1-4", inputmode: "numeric", autocomplete: "off" }),
    price: moneyInput("price", ""),
  };
  let boxOwned = false;
  const boxForm = form("Nouveau coffret", [
    h("div", { class: "form-grid form-grid--compact" },
      Field({ label: "Titre du coffret", control: box.title }), Field({ label: "Tomes contenus", control: box.numbers }),
      Field({ label: "Prix public (€)", control: box.price })),
    Check({ label: "Je l'ai (ses tomes deviennent possédés)", name: "owned", onChange: (on) => { boxOwned = on; } }),
    h("div", { class: "btn-row" }, Button({ label: "Créer le coffret", icon: "package", size: "small", type: "submit" })),
  ], (el, button) => guard(button, async () => {
    const title = box.title.value.trim();
    if (!title) { box.title.setAttribute("aria-invalid", "true"); box.title.focus(); throw new Error("Titre du coffret : obligatoire."); }
    const content = box.numbers.value.trim() ? readRange(box.numbers, "Tomes contenus") : "";
    const told = watch((e) => e.series_id === edition.series_id);
    const made = await send("/api/boxes", "POST", { edition_id: edition.id, title, numbers: content, price: readMoney(el, "price", "Prix public"), owned: boxOwned }, { noQueue: true });
    el.reset();
    boxOwned = false;
    await ctx.reload();
    return told(`Coffret créé.${unknownNumbers(made)}`);
  }, { success: (message) => message }));

  // Nouveaux tomes. Édition d'une source : le serveur réunira chacun avec celui de la source quand elle le citera.
  const vol = {
    numbers: input({ name: "numbers", maxlength: "200", inputmode: "numeric", autocomplete: "off", placeholder: "13 ou 13-15" }),
    day: input({ name: "release_date", type: "date" }),
    isbn: input({ name: "isbn", maxlength: "20", inputmode: "numeric", autocomplete: "off" }),
    paid: moneyInput("paid_price", ""),
  };
  const ownedBox = Check({ label: "Je l'ai", name: "owned" });
  const volumeForm = form("Nouveau tome", [
    isLocal(edition.id) ? null : h("p", { class: "muted small", text: "Pour un tome que la source ne connaît pas encore. Quand elle l'aura, les deux n'en feront qu'un et vos données seront gardées." }),
    h("div", { class: "form-grid form-grid--compact" },
      Field({ label: "Numéro(s)", control: vol.numbers, help: "Vide : le tome suivant." }), Field({ label: "Date de sortie", control: vol.day, help: "Vide : déjà paru." }),
      Field({ label: "ISBN", control: vol.isbn, help: "Pour un seul tome." }), Field({ label: "Prix payé par tome (€)", control: vol.paid, help: "Si vous l'avez." })),
    ownedBox,
    h("div", { class: "btn-row" }, Button({ label: "Ajouter le tome", icon: "plus", size: "small", type: "submit" })),
  ], (el, button) => guard(button, async () => {
    const owned = el.elements.owned.checked;
    const told = watch((e) => e.id === edition.id);
    const result = await send(`/api/local/editions/${eid}/volumes`, "POST", {
      numbers: vol.numbers.value.trim() ? readRange(vol.numbers, "Numéro(s)") : "", release_date: vol.day.value || null,
      isbn: vol.isbn.value.trim() || null, owned, paid_price: readMoney(el, "paid_price", "Prix payé"),
    }, { noQueue: true });
    el.reset();
    const added = result.volumes.map((v) => v.number);
    await ctx.reload();
    toast(told(added.length > 1 ? `Tomes ${ranges(added)} ajoutés${owned ? " (possédés)" : ""}.` : `Tome ${added[0]} ajouté${owned ? " (possédé)" : ""}.`), { tone: "success" });
  }));

  const section = (title, write, ...children) => h("section", { class: "stack-s serie-tool", "data-write": write }, h("h4", { class: "small serie-tool-title", text: title }), ...children);
  const el = h("details", { class: "disclosure edition-tools", dataset: { editionId: edition.id } },
    h("summary", { text: "Outils de l'édition" }),
    h("div", { class: "stack serie-tools-body" },
      section("Suivi", false, follow),
      section("Prix", false, priceForm),
      section("Possession par plage", true, rangeForm),
      section("Coffrets", false, boxes, h("details", { class: "disclosure", "data-write": true }, h("summary", { text: "Créer un coffret" }), boxForm)),
      section("Nouveau tome", true, volumeForm)));
  el.refresh = refresh;
  refresh();
  return el;
}

/** Série créée dans l'application (seule une série locale peut être supprimée définitivement). */
export const isLocalSeries = isLocal;

/**
 * Suppression définitive d'une série locale (menu ⋯ de la fiche, serie.js) : confirmation, DELETE,
 * puis onDeleted(). Renvoie true si la série a été supprimée.
 */
export async function deleteLocalSeries({ seriesId, title, button, onDeleted }) {
  const ok = await confirmDialog({
    title: "Supprimer définitivement cette série ?",
    text: `« ${title} », ses éditions, ses tomes, vos notes, prêts et prix saisis sur ses tomes seront effacés. Les achats de la liste restent au registre. Action irréversible.`,
    confirmLabel: "Supprimer définitivement", danger: true,
  });
  if (!ok) return false;
  const done = await guard(button, async () => {
    await send(`/api/local/series/${enc(seriesId)}`, "DELETE", {}, { noQueue: true });
    toast("Série supprimée.", { tone: "success" });
    await onDeleted?.();
    return true;
  });
  return Boolean(done);
}

/**
 * Bloc « Éditions » sous les grilles : SeriesEditions({ seriesId, title, publisher, sheet, reload }).
 * L'élément expose `refresh()` (après chargement de /sheet).
 */
export function SeriesEditions(ctx) {
  const others = h("div", { class: "stack-s" });
  // Tome ajouté à la main que la source semble connaître : rien n'est réuni sans certitude.
  const name = (v) => [v.number != null ? `tome ${v.number}` : "sans numéro", v.title, v.isbn ? `ISBN ${v.isbn}` : null, v.release_date ? date(v.release_date) : null].filter(Boolean).join(" · ");
  const settle = (button, id, into, success) => guard(button, async () => {
    await send(`/api/volumes/${enc(id)}/doublon`, "POST", { into }, { noQueue: true });
    await ctx.reload();
  }, { success });
  const doubles = h("div", { class: "stack-s", "data-write": true });
  function drawDoubles(list) {
    doubles.replaceChildren(...list.map((v) => Notice({ tone: "warn", text: `Doublon possible (${v.why}). Votre tome : ${name(v)}. Dans la source : ${v.candidates.map(name).join(" ; ")}.` },
      h("div", { class: "btn-row", dataset: { doubleId: v.id } },
        v.candidates.slice(0, 4).map((o) => Button({ label: v.candidates.length > 1 ? `C'est ${name(o)}` : "C'est le même tome", size: "small", variant: "primary",
          onClick: (event) => settle(event.currentTarget, v.id, o.id, "Tomes réunis, vos données sont gardées.") })),
        Button({ label: "Deux tomes différents", size: "small", variant: "ghost", onClick: (event) => settle(event.currentTarget, v.id, null, "Les deux tomes sont gardés.") })))));
  }

  function refresh() {
    const info = ctx.sheet();
    drawDoubles(info?.doubles || []);
    const list = info ? info.editions.filter((e) => !e.in_collection) : [];
    others.replaceChildren(...(list.length ? [
      h("h3", { class: "h3", text: "Autres éditions" }),
      h("ul", { class: "list card" }, list.map((e) => h("li", { class: "list-row", dataset: { editionId: e.id } },
        h("div", { class: "list-row-main" }, h("span", { text: e.edition }), h("small", { text: `${e.publisher} · ${e.released} tome(s) paru(s)` })),
        Button({ write: true, label: "Suivre cette édition", icon: "star", size: "small", onClick: (event) => guard(event.currentTarget, async () => {
          await send(`/api/editions/${enc(e.id)}/follow`, "PUT", { following: true }, { noQueue: true });
          await ctx.reload();
        }, { success: "Édition suivie." }) })))),
    ] : []));
  }

  const f = {
    title: input({ name: "title", maxlength: "200", required: true, placeholder: "Perfect edition, collector…", autocomplete: "off" }),
    publisher: input({ name: "publisher", maxlength: "120", value: ctx.publisher || "", autocomplete: "off" }),
    released: input({ name: "released", type: "number", min: "0", max: "2000", value: "1", inputmode: "numeric" }),
    total: input({ name: "total", type: "number", min: "0", max: "2000", inputmode: "numeric" }),
    owned: input({ name: "owned", maxlength: "500", placeholder: "1-3", inputmode: "numeric", autocomplete: "off" }),
    status: select({ name: "status", value: "en_cours" }, [["en_cours", "En cours"], ["terminee", "Terminée"], ["arret", "Arrêtée"]]),
  };
  const create = form("Créer une autre édition", [
    h("div", { class: "form-grid form-grid--compact" },
      Field({ label: "Nom de l'édition", control: f.title }), Field({ label: "Éditeur", control: f.publisher }),
      Field({ label: "Tomes parus", control: f.released }), Field({ label: "Tomes prévus", control: f.total }),
      Field({ label: "Tomes possédés", control: f.owned, help: "Ex. 1-3 ; vide : aucun." }), Field({ label: "Statut", control: f.status })),
    h("div", { class: "btn-row" }, Button({ label: "Créer l'édition", icon: "plus", variant: "primary", type: "submit" })),
  ], (el, button) => guard(button, async () => {
    const title = f.title.value.trim();
    if (!title) { f.title.setAttribute("aria-invalid", "true"); f.title.focus(); throw new Error("Nom de l'édition : obligatoire."); }
    const released = Math.max(0, Math.min(2000, parseInt(f.released.value, 10) || 0));
    const total = f.total.value.trim() ? Math.max(0, Math.min(2000, parseInt(f.total.value, 10) || 0)) : null;
    await send(`/api/series/${enc(ctx.seriesId)}/editions`, "POST", {
      title, publisher: f.publisher.value.trim(), released, total, owned: f.owned.value.trim() ? readRange(f.owned, "Tomes possédés") : "", status: f.status.value,
    }, { noQueue: true });
    el.reset();
    f.publisher.value = ctx.publisher || "";
    toast(`Édition « ${title} » créée.`, { tone: "success" });
    await ctx.reload();
  }));

  const el = h("section", { class: "card stack-s serie-editions" },
    h("h2", { class: "h3", text: "Éditions" }),
    doubles,
    others,
    h("details", { class: "disclosure", "data-write": true }, h("summary", { text: "Créer une autre édition" }),
      Notice({ text: "Perfect, collector, réédition… La nouvelle édition est suivie ; ses tomes sont créés d'après le nombre de tomes parus." }), create));
  el.refresh = refresh;
  refresh();
  return el;
}

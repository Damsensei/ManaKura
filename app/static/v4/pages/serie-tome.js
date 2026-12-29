/* Panneau tome (contenu du Sheet ouvert par serie.js sur #/serie/<id>/tome/<vid>).
   Actions selon l'état : possédé (lu/non lu, lu jusqu'ici, retirer, Mon exemplaire, Prêter/Rendu,
   Exemplaires et revente) ; manquant (Marquer possédé, Acheter, Ajouter à la liste, alerte occasion) ;
   à paraître (Précommander, Ajouter à la liste). Pour tous : « Prix » (neuf et occasion « à partir de »,
   valeur retenue ; la comparaison complète s'ouvre à la demande, prix-tome.js), Corriger.
   Les libellés « Prêter » et « Exemplaires » sont cités par Collection › Prêts / Doublons.
   Contrats : POST /api/volumes/{id}/read|read-until, PUT /api/volumes/{id}/owned,
   GET|PUT /api/volumes/{id}/personal, POST /api/loans, POST /api/loans/{id}/return,
   GET /api/volumes/{id}/copies, POST /api/copies, DELETE /api/copies/{id}, ventes : collection-ventes.js,
   POST /api/volumes/{id}/buy, POST /api/todos,
   PUT /api/catalog/volume/{id} {field,value}, DELETE /api/catalog/volume/{id}/corrections,
   tome ajouté à la main : GET /api/volumes/{id}/suppression, DELETE /api/volumes/{id}?check=, POST /api/volumes/suppression/{jeton}/annuler ;
   couverture du tome : PUT …/volume/{id} {field:"image"}, POST|DELETE /api/volumes/{id}/cover (fichier brut). */
import * as store from "../core/store.js";
import { get, request, send } from "../core/api.js";
import { navigate } from "../core/router.js";
import { undoToast } from "../core/undo.js";
import { Button, Check, Cover, append, Field, Modal, Notice, Skeleton, Tag, confirmDialog, guard, h, input, readableForm, select, stateTone, textarea, toast, volumeLabel, elsewhereText } from "../core/ui.js";
import { announce } from "../core/mana.js";
import { date, eur, ranges } from "../core/format.js";
import { isReleased, moneyInput, preorderVolume, readMoney, targetDialog, targetLabel, today } from "./achats-common.js";
import { announceDialog, cancelSale, saleDialog, withdraw } from "./collection-ventes.js";
import { PriceSummary } from "./prix-tome.js";
import { CreatorsLine } from "./serie-casting.js";

const enc = encodeURIComponent;
const CONDITIONS = [["", "—"], ["neuf", "Neuf"], ["très bon", "Très bon"], ["bon", "Bon"], ["moyen", "Moyen"], ["abîmé", "Abîmé"]];
const COPY_STATUS = { possede: ["En double", "owned", "copy"], a_vendre: ["En vente", "loan", "euro"], vendu: ["Vendu", "unreleased", "check"] };
const TODO_STATUS = { a_acheter: "dans votre liste d'achats", commande: "commandé", precommande: "précommandé" };
const text = (value) => String(value ?? "").trim() || null;
/** État du tome en Tag icône + texte (design system §6) ; le prêt a son propre Tag. */
function stateTag(v, st) {
  const [tone, ico] = stateTone(st.state);
  const label = volumeLabel(v, { ...st, loaned: false }).split(" · ").slice(1).join(" · ");
  return Tag(label, { tone, icon: ico, title: volumeLabel(v, st) });
}

/** Formulaire qui appelle `onSubmit(form, bouton)` ; le bouton d'envoi est le premier .btn--primary. */
function form(children, onSubmit, attrs = {}) {
  const el = h("form", { class: "stack-s", novalidate: true, ...attrs }, children);
  el.addEventListener("submit", (event) => {
    event.preventDefault();
    const button = event.submitter || el.querySelector("button[type=submit]");
    onSubmit(el, button);
  });
  return el;
}

/**
 * Contenu du panneau d'un tome.
 *   VolumePanel(volume, { open, refresh(openKey) })
 * `open` : rubrique à rouvrir après une écriture ; `refresh` recharge le store puis redessine.
 */
export function VolumePanel(v, { open = null, refresh } = {}) {
  const st = store.volumeState(v);
  const id = enc(v.id);
  const todo = store.todos().find((t) => t.kind === "volume" && t.ref_id === v.id && ["a_acheter", "commande", "precommande"].includes(t.status)) || null;
  const act = (key, run, success) => (event) => guard(event.currentTarget, async () => {
    const done = await run();
    if (done === false) return;
    await refresh(key);
  }, { success });
  /** Tomes de l'édition jusqu'à celui-ci : ceux que « Lu jusqu'ici » concerne. */
  const upTo = () => store.volumesOf(v.edition_id).filter((x) => Number.isInteger(x.number) && x.number <= v.number);

  /** Possédé / retiré : même action partout, avec « Annuler » dans le message. */
  const own = (message, run) => (event) => guard(event.currentTarget, async () => {
    const result = await run();
    await refresh(null);
    undoToast(message, [result], () => refresh(null));
  });
  const setOwned = (owned) => send(`/api/volumes/${id}/owned`, "PUT", { owned }, { noQueue: true });

  // ---------------------------------------------------------------- actions principales
  const primary = h("div", { class: "btn-row tome-primary" });
  const notices = [];
  if (st.owned) {
    append(primary, [
      Button({ write: true, label: st.read ? "Marquer non lu" : "Marquer lu", icon: "check", variant: st.read ? "secondary" : "primary",
        onClick: act(null, () => send(`/api/volumes/${id}/read`, "POST", { read: !st.read }, { noQueue: true }), st.read ? null : announce(`Tome ${v.number ?? ""} marqué lu.`.replace("  ", " "), [v], { read: true })) }),
      !st.read && Number.isInteger(v.number) && v.number > 1
        ? Button({ write: true, label: `Lu jusqu'ici (t.1 → ${v.number})`, icon: "book-open", onClick: act(null, async () => {
          const said = announce("", upTo(), { read: true });
          const result = await send(`/api/volumes/${id}/read-until`, "POST", { read: true }, { noQueue: true });
          toast(`${result.changed} tome(s) marqué(s) lu(s).${said}`, { tone: "success" });
        }) }) : null,
      Button({ write: true, label: "Retirer de la collection", variant: "ghost", onClick: own(`Tome ${v.number} retiré de la collection.`, () => setOwned(false)) })]);
    if (st.loaned) {
      notices.push(Notice({ tone: "warn", text: `Prêté à ${v.loaned_to}.` },
        h("div", { class: "btn-row" }, Button({ write: true, label: "Rendu", icon: "check", size: "small", onClick: act(null, async () => {
          const info = await get(`/api/volumes/${id}/personal`, { noQueue: true });
          const loan = (info.loans || []).find((l) => !l.returned_at);
          if (!loan) throw new Error("Aucun prêt en cours pour ce tome.");
          await send(`/api/loans/${enc(loan.id)}/return`, "POST", {}, { noQueue: true });
        }, "Prêt rendu.") }))));
    }
  } else if (isReleased(v)) {
    const ordered = Boolean(todo && todo.status !== "a_acheter");
    append(primary, [
      Button({ write: true, label: "Marquer possédé", icon: "check", variant: ordered ? "secondary" : "primary",
        onClick: own(announce(`Tome ${v.number} marqué possédé.`, [v], { owned: true }), () => setOwned(true)) }),
      Button({ write: true, label: "Acheter", icon: "euro", onClick: () => buyDialog(v, refresh) }),
      todo ? null : Button({ write: true, label: "Ajouter à la liste", icon: "cart", onClick: act(null, () => addToTodo(v), "Ajouté à la liste d'achats.") }),
      todo?.status === "a_acheter" ? Button({ write: true, label: targetLabel(todo.target_price), icon: "bell", variant: "ghost",
        onClick: () => targetDialog(todo, { onDone: () => refresh(null) }) }) : null]);
  } else {
    notices.push(Notice({ text: v.release_date ? `À paraître le ${date(v.release_date)}.` : "À paraître : date de sortie inconnue." }));
    const ordered = (todo && todo.status !== "a_acheter") || Boolean(v.order_status);
    if (!ordered) {
      append(primary, [
        Button({ write: true, label: "Précommander", icon: "clock", variant: "primary", onClick: act(null, () => preorderVolume(v), "Précommande enregistrée.") }),
        todo ? null : Button({ write: true, label: "Ajouter à la liste", icon: "cart", onClick: act(null, () => addToTodo(v), "Ajouté à la liste d'achats.") }),
        todo?.status === "a_acheter" ? Button({ write: true, label: targetLabel(todo.target_price), icon: "bell", variant: "ghost",
          onClick: () => targetDialog(todo, { onDone: () => refresh(null) }) }) : null]);
    }
  }
  if (v.state === "autre_edition") {
    notices.unshift(Notice({ tone: "ok", text: `${elsewhereText(v)}, même tome dans une autre édition : il n'est ni compté comme manquant, ni proposé à l'achat. Pour l'avoir aussi dans cette édition, ajoutez-le à la liste.` }));
  }
  if (todo && !st.owned) {
    const status = todo.status === "commande" && !isReleased(v) ? "precommande" : todo.status;
    notices.push(Notice({ tone: "ok", text: `Ce tome est ${TODO_STATUS[status] || "dans votre liste d'achats"}${todo.price != null ? ` (${eur(todo.price)})` : ""}.` },
      h("p", {}, h("a", { href: "#/achats", text: "Voir mes achats" }))));
  }

  // Tomes précédents encore manquants (« Marquer ce tome et les précédents »).
  const released = (volume) => volume.state === "manquant" || (volume.release_date && volume.release_date <= store.data()?.today);
  const earlier = st.owned || !isReleased(v) ? [] : store.volumesOf(v.edition_id).filter((volume) => Number.isInteger(volume.number) && volume.number > 0
    && volume.number < v.number && released(volume) && !["lu", "possede", "commande", "precommande", "autre-edition"].includes(store.volumeState(volume).state) && !store.todoFor(volume.id));
  const covered = ranges([...earlier.map((volume) => volume.number), v.number]);
  const fill = Number.isInteger(v.number) && earlier.length && covered.length <= 500
    ? h("div", { class: "stack-s", "data-write": true },
      h("p", { text: `Marquer aussi les tomes précédents comme possédés ? ${ranges(earlier.map((volume) => volume.number))}` }),
      h("div", { class: "btn-row" }, Button({ label: "Marquer ce tome et les précédents",
        onClick: own(announce(`Tomes ${covered} marqués possédés.`, [...earlier, v], { owned: true }), () => send(`/api/editions/${enc(v.edition_id)}/owned-range`, "POST", { numbers: covered, owned: true }, { noQueue: true })) })))
    : null;

  // ---------------------------------------------------------------- rubriques repliables
  const defs = [
    st.owned && { key: "exemplaire", label: "Mon exemplaire", icon: "edit", build: () => personalPane(v, refresh) },
    st.owned && !st.loaned && { key: "pret", write: true, label: "Prêter", icon: "arrow-out", build: () => loanPane(v, refresh) },
    st.owned && { key: "copies", label: "Exemplaires", icon: "copy", build: () => copiesPane(v, refresh) },
    { key: "couverture", write: true, label: "Changer la couverture", icon: "upload", build: () => coverPane(v, refresh) },
    { key: "corriger", write: true, label: "Corriger", icon: "edit", build: () => fixPane(v, refresh) },
  ].filter(Boolean);
  const panes = h("div", { class: "stack tome-panes" });
  const tools = h("div", { class: "btn-row tome-tools", role: "group", "aria-label": "Outils du tome" });
  for (const def of defs) {
    const pane = h("section", { class: "card stack-s tome-pane", hidden: true, id: `tome-pane-${def.key}`, "aria-label": def.label, dataset: { pane: def.key } });
    let built = false;
    const button = Button({ label: def.label, icon: def.icon, write: def.write, variant: "ghost", attrs: { "aria-expanded": "false", "aria-controls": pane.id } });
    const toggle = (show) => {
      pane.hidden = !show;
      button.setAttribute("aria-expanded", String(show));
      if (!show || built) return;
      built = true;
      pane.replaceChildren(Skeleton({ kind: "lines", count: 3 }));
      Promise.resolve().then(def.build).then((node) => { if (pane.isConnected || !pane.hidden) pane.replaceChildren(h("h3", { class: "h3", text: def.label }), node); })
        .catch((error) => { built = false; pane.replaceChildren(Notice({ tone: "warn", text: `${def.label} : ${error.message}` })); });
    };
    button.addEventListener("click", () => toggle(pane.hidden));
    tools.append(button);
    panes.append(pane);
    if (open === def.key) toggle(true);
  }
  if (String(v.id).startsWith("local-")) {
    tools.append(Button({ write: true, label: "Supprimer ce tome", icon: "trash", variant: "ghost", onClick: (event) => guard(event.currentTarget, () => removeVolume(v, refresh)) }));
  }

  const st2 = st.loaned ? Tag(`Prêté à ${v.loaned_to}`, { tone: "loan", icon: "arrow-out" }) : null;
  return h("div", { class: "stack tome-panel", dataset: { volumeId: v.id, state: st.state } },
    h("div", { class: "row tome-head" }, h("div", { class: "thumb thumb--m" }, Cover({ src: v.image || store.edition(v.edition_id)?.cover || null, title: v.series, number: v.number })),
      h("div", { class: "stack-s grow" }, h("div", { class: "row tome-state" }, stateTag(v, st)), h("p", { class: "muted small", text: `${v.edition} · ${v.publisher}` }), CreatorsLine(store.seriesOfVolume(v)?.id || ""),
        v.title ? h("p", { class: "small", text: v.title }) : null, st2)),
    h("dl", { class: "kv" }, h("dt", { text: "Sortie" }), h("dd", { dataset: { testid: "tome-sortie" }, text: v.release_date ? date(v.release_date) : "date inconnue" }),
      v.isbn ? [h("dt", { text: "ISBN" }), h("dd", { class: "tome-isbn" }, h("span", { class: "num", dataset: { testid: "tome-isbn" }, text: v.isbn }), copyButton(v.isbn, "ISBN"))] : null,
      typeof v.paid === "number" ? [h("dt", { text: "Payé" }), h("dd", { text: eur(v.paid) })] : null),
    PriceSummary(v, { owned: st.owned }),
    notices, primary.childElementCount ? primary : null, fill, tools, panes);
}

/** Tome ajouté à la main : supprimé après la liste de ce qui sera perdu, avec « Annuler ». */
async function removeVolume(v, refresh) {
  const name = v.number != null ? `tome ${v.number}` : "tome sans numéro";
  const { refused, lost, check } = await get(`/api/volumes/${enc(v.id)}/suppression`, { noQueue: true });
  if (refused) throw new Error(refused);
  const ok = await confirmDialog({
    title: `Supprimer le ${name} ?`, confirmLabel: "Supprimer", danger: true,
    text: `${v.series}, ${v.edition}. ${lost.length ? `Seront aussi supprimés : ${lost.join(" ; ")}.` : "Rien d'autre n'y est attaché."}`,
  });
  if (!ok) return;
  const { undo } = await send(`/api/volumes/${enc(v.id)}?check=${enc(check)}`, "DELETE", {}, { noQueue: true });
  await refresh(null);
  const [sheet, volume] = location.hash.split("/tome/"); // volet du téléphone : fermé, mais l'adresse désigne encore le tome
  if (volume) navigate(sheet, { fresh: false, replace: true });
  toast(`${name[0].toUpperCase()}${name.slice(1)} supprimé.`, { tone: "success", action: { label: "Annuler", onClick: async () => {
    try {
      await send(`/api/volumes/suppression/${enc(undo)}/annuler`, "POST", {}, { noQueue: true });
      await refresh(null);
      toast("Tome remis.", { tone: "success" });
    } catch (error) { toast(error.message, { tone: "error" }); }
  } } });
}

/** Bouton « Copier » (presse-papiers ; à défaut, sélection du texte voisin pour Ctrl+C). */
function copyButton(value, label) {
  return Button({ label: `Copier l'${label}`, icon: "copy", iconOnly: true, variant: "ghost", size: "small", onClick: async (event) => {
    const shown = event.currentTarget.previousElementSibling; // « currentTarget » est vidé après l'attente
    try {
      await navigator.clipboard.writeText(value);
      toast(`${label} copié.`, { tone: "success" });
    } catch {
      const range = document.createRange();
      range.selectNodeContents(shown);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      toast(`${label} sélectionné : Ctrl+C pour copier.`);
    }
  } });
}

// ------------------------------------------------------------------ liste d'achats et achat direct
async function addToTodo(v) {
  await send("/api/todos", "POST", { kind: "volume", ref_id: v.id, label: `${v.series} t.${v.number ?? "?"}`, price: v.price_new ?? null }, { noQueue: true });
  await store.reloadTodos().catch(() => {});
}

/** Achat direct (en boutique, hors liste) : possession + registre en une action. */
function buyDialog(v, refresh) {
  const price = moneyInput("price", v.price_new != null ? String(v.price_new).replace(".", ",") : "");
  const fields = h("div", { class: "form-grid form-grid--compact" },
    Field({ label: "Prix payé (€)", control: price, help: "Entre au registre des dépenses." }),
    Field({ label: "Date d'achat", control: input({ name: "purchased_at", type: "date", value: today(), max: today() }) }),
    Field({ label: "Boutique", control: input({ name: "shop", maxlength: "100", autocomplete: "off" }) }),
    Field({ label: "État", control: select({ name: "condition", value: "neuf" }, CONDITIONS.slice(1)) }));
  let modal;
  const submit = () => guard(modal.foot.querySelector(".btn--primary"), async () => {
    const el = modal.body.querySelector("form");
    const body = { price: readMoney(el, "price", "Prix payé"), purchased_at: el.elements.purchased_at.value || null,
      shop: text(el.elements.shop.value), condition: el.elements.condition.value || null };
    const said = announce("", [v], { owned: true });
    const result = await send(`/api/volumes/${enc(v.id)}/buy`, "POST", body, { noQueue: true });
    modal.close(true);
    toast((result.mode === "liste" ? "Acheté : l'article de votre liste est reçu." : "Acheté : ajouté à la collection et au registre.") + said, { tone: "success" });
    await refresh(null);
  });
  modal = Modal({
    title: `Acheter ${v.series} t.${v.number ?? "?"}`,
    content: form(fields, () => submit()),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Enregistrer l'achat", variant: "primary", icon: "check", onClick: () => submit() }],
  });
  price.focus();
  return modal;
}

// ------------------------------------------------------------------ Mon exemplaire
async function personalPane(v, refresh) {
  const info = await get(`/api/volumes/${enc(v.id)}/personal`, { noQueue: true });
  const n = info.notes || {};
  const fromList = info.paid_source === "liste";
  const f = {
    paid: moneyInput("paid_price", n.paid_price != null ? String(n.paid_price).replace(".", ",") : ""),
    day: input({ name: "purchase_date", type: "date", value: n.purchase_date || "", max: today() }),
    shop: input({ name: "shop", maxlength: "100", value: n.shop || "", autocomplete: "off" }),
    condition: select({ name: "condition", value: n.condition || "" }, CONDITIONS),
    special: input({ name: "special", maxlength: "200", value: n.special || "", placeholder: "collector, dédicace, ex-libris…" }),
    location: input({ name: "location", maxlength: "100", value: n.location || "", placeholder: "étagère, carton…" }),
    note: textarea({ name: "note", maxlength: "2000", rows: "2" }),
  };
  f.note.value = n.note || "";
  return readableForm(form([
    h("div", { class: "form-grid form-grid--compact" },
      Field({ label: "Prix payé (€)", control: f.paid, help: fromList ? "Achat de la liste : le modifier corrige cette dépense (aucun double comptage)." : null }),
      Field({ label: "Date d'achat", control: f.day }),
      Field({ label: "Boutique", control: f.shop }),
      Field({ label: "État", control: f.condition }),
      Field({ label: "Particularités", control: f.special }),
      Field({ label: "Emplacement", control: f.location }),
      Field({ label: "Note", control: f.note, full: true })),
    h("div", { class: "btn-row" }, Button({ write: true, label: "Enregistrer mon exemplaire", icon: "check", variant: "primary", type: "submit" })),
  ], (el, button) => guard(button, async () => {
    await send(`/api/volumes/${enc(v.id)}/personal`, "PUT", {
      paid_price: readMoney(el, "paid_price", "Prix payé"), purchase_date: f.day.value || null, shop: text(f.shop.value),
      condition: f.condition.value, special: text(f.special.value), location: text(f.location.value), note: text(f.note.value),
    }, { noQueue: true });
    await refresh("exemplaire");
  }, { success: "Exemplaire enregistré." }), { "aria-label": "Mon exemplaire" }));
}

// ------------------------------------------------------------------ prêt
async function loanPane(v, refresh) {
  const who = input({ name: "borrower", maxlength: "100", required: true, autocomplete: "off", placeholder: "Prénom" });
  // Un double peut être prêté à la place du premier exemplaire : il est alors bloqué à la vente.
  const doubles = v.copies ? (await get(`/api/volumes/${enc(v.id)}/copies`, { noQueue: true })).extra.filter((c) => c.status === "possede" && !c.lent) : [];
  const which = select({ name: "copy", value: "" }, [["", "Premier exemplaire"], ...doubles.map((c) => [c.uid, `Double n° ${c.id}${c.condition ? ` · ${c.condition}` : ""}`])]);
  const others = store.volumesOf(v.edition_id).filter((x) => x.id !== v.id && x.state === "possede" && !x.loaned_to);
  let whole = false;
  return form([
    Field({ label: "Prêté à", control: who }),
    doubles.length ? Field({ label: "Exemplaire prêté", control: which }) : null,
    others.length ? Check({ label: `Toute l'édition (${others.length + 1} tomes possédés)`, name: "whole", onChange: (on) => { whole = on; } }) : null,
    h("div", { class: "btn-row" }, Button({ label: "Enregistrer le prêt", icon: "arrow-out", variant: "primary", type: "submit" })),
  ], (el, button) => guard(button, async () => {
    const borrower = who.value.trim();
    if (!borrower) { who.setAttribute("aria-invalid", "true"); who.focus(); throw new Error("Prêté à : indiquez un nom."); }
    if (whole && which.value) throw new Error("Toute l'édition : seuls les premiers exemplaires se prêtent ensemble.");
    const ids = [v.id, ...(whole ? others.map((x) => x.id) : [])];
    const result = await send("/api/loans", "POST", { borrower, volume_ids: ids, copy_uid: which.value || null }, { noQueue: true });
    toast(`Prêté à ${borrower} : ${result.added} tome(s)${result.already_lent ? ` (${result.already_lent} déjà prêté(s))` : ""}.`, { tone: "success" });
    await refresh(null);
  }), { "aria-label": "Prêter ce tome" });
}

// ------------------------------------------------------------------ exemplaires supplémentaires, revente
async function copiesPane(v, refresh) {
  const data = await get(`/api/volumes/${enc(v.id)}/copies`, { noQueue: true });
  const reload = () => refresh("copies");
  const rows = data.extra.map((c) => {
    const item = { ...c, series: v.series, edition: v.edition, number: v.number, stock: data.count };
    const describe = [c.condition || "état ?", c.location, c.paid_price != null ? `payé ${eur(c.paid_price)}` : null, c.shop,
      c.sold_at && c.status === "vendu" ? `vendu le ${date(c.sold_at)}` : null, c.sold_price != null ? `vendu ${eur(c.sold_price)}` : null].filter(Boolean).join(" · ");
    const actions = c.status === "vendu"
      ? [Button({ write: true, label: "Annuler la vente", size: "small", variant: "ghost", onClick: async (e) => { if (await cancelSale(c.sale, `${v.series} t.${v.number ?? "?"}`, e.currentTarget)) await reload(); } })]
      : c.lent ? []
        : [c.status === "a_vendre"
          ? Button({ write: true, label: "Retirer de la liste", size: "small", variant: "ghost", onClick: (e) => guard(e.currentTarget, async () => { await withdraw([c]); await reload(); }) })
          : Button({ write: true, label: "Mettre en vente…", icon: "euro", size: "small", onClick: () => announceDialog([item], reload) }),
        Button({ write: true, label: "Vendu…", icon: "check", size: "small", variant: "ghost", onClick: () => saleDialog([item], reload) }),
        Button({ write: true, label: "Supprimer l'exemplaire", icon: "trash", variant: "ghost", iconOnly: true, onClick: async (event) => {
          const button = event.currentTarget;
          if (!await confirmDialog({ title: "Supprimer cet exemplaire ?", text: "Pour une saisie faite par erreur : son prix payé est retiré du registre. Un exemplaire vendu s'enregistre avec « Vendu… ».", confirmLabel: "Supprimer", danger: true })) return;
          await guard(button, async () => {
            await send(`/api/copies/${enc(c.id)}`, "DELETE", {}, { noQueue: true });
            await reload();
          }, { success: "Exemplaire supprimé." });
        } })];
    const [label, tone, ico] = COPY_STATUS[c.status] || COPY_STATUS.possede;
    return h("li", { class: "list-row tome-copy", dataset: { copyId: String(c.id), status: c.status } },
      h("div", { class: "list-row-main" }, h("span", { text: `Exemplaire en plus n° ${c.id}` }), h("small", { text: describe })),
      Tag(c.status === "a_vendre" && c.asking_price != null ? `${label} ${eur(c.asking_price)}` : label, { tone, icon: ico }),
      c.lent ? Tag(`Prêté à ${c.lent}`, { tone: "loan", icon: "arrow-out" }) : null,
      actions.length ? h("div", { class: "btn-row" }, actions) : null);
  });
  const f = {
    condition: select({ name: "condition", value: "" }, CONDITIONS),
    location: input({ name: "location", maxlength: "120", autocomplete: "off" }),
    paid: moneyInput("paid_price", ""),
    day: input({ name: "purchase_date", type: "date", max: today() }),
    shop: input({ name: "shop", maxlength: "100", autocomplete: "off" }),
  };
  return h("div", { class: "stack-s" },
    h("p", { class: "small", text: `${data.count} exemplaire(s) en votre possession${data.extra.length ? `, dont ${data.extra.filter((c) => c.status !== "vendu").length} supplémentaire(s)` : ""}.` }),
    rows.length ? h("ul", { class: "list card" }, rows) : h("p", { class: "muted small", text: "Aucun exemplaire supplémentaire. Le premier se décrit dans « Mon exemplaire » et ne se vend pas : seuls les doubles peuvent être mis en vente." }),
    form([
      h("h4", { class: "small", text: "Ajouter un exemplaire (doublon, lecture, revente…)" }),
      h("div", { class: "form-grid form-grid--compact" },
        Field({ label: "État", control: f.condition }), Field({ label: "Emplacement", control: f.location }),
        Field({ label: "Prix payé (€)", control: f.paid }), Field({ label: "Date d'achat", control: f.day }),
        Field({ label: "Boutique", control: f.shop })),
      h("div", { class: "btn-row" }, Button({ label: "Ajouter l'exemplaire", icon: "plus", variant: "primary", type: "submit" })),
    ], (el, button) => guard(button, async () => {
      const result = await send("/api/copies", "POST", {
        volume_id: v.id, condition: f.condition.value || null, location: text(f.location.value),
        paid_price: readMoney(el, "paid_price", "Prix payé"), purchase_date: f.day.value || null, shop: text(f.shop.value),
      }, { noQueue: true });
      toast(result.mode === "premier" ? "Ajouté à la collection." : "Exemplaire supplémentaire ajouté.", { tone: "success" });
      await refresh("copies");
    }), { "aria-label": "Ajouter un exemplaire", "data-write": true }));
}

// ------------------------------------------------------------------ couverture du tome (besoin D5)
const COVER_MAX = 2 * 1024 * 1024;
const COVER_TYPES = ["image/png", "image/jpeg", "image/webp"];
/** Adresse https ou fichier (PNG, JPEG, WebP ≤ 2 Mo) ; « Retirer » revient à la couverture de la source. */
function coverPane(v, refresh) {
  // Tome local : l'image est écrite directement (pas de surcouche), elle est donc toujours « choisie ».
  const own = Boolean(v.image_custom) || (String(v.id).startsWith("local-") && Boolean(v.image));
  const uploaded = String(v.image || "").startsWith("/api/covers/");
  const url = input({ name: "image", type: "url", maxlength: "2000", placeholder: "https://…/couverture.jpg", autocomplete: "off", value: own && !uploaded ? v.image : "" });
  const file = input({ name: "file", type: "file", accept: COVER_TYPES.join(",") });
  const saveUrl = (event) => guard(event.currentTarget, async () => {
    const value = url.value.trim();
    if (!/^https:\/\/[^\s/]+\/?\S*$/.test(value)) { url.setAttribute("aria-invalid", "true"); throw new Error("Adresse : https://… sans espace."); }
    url.removeAttribute("aria-invalid");
    await send(`/api/catalog/volume/${enc(v.id)}`, "PUT", { field: "image", value }, { noQueue: true });
    await refresh("couverture");
  }, { success: "Couverture enregistrée." });
  const upload = (event) => guard(event.currentTarget, async () => {
    const chosen = file.files?.[0];
    if (!chosen) throw new Error("Choisissez une image (PNG, JPEG ou WebP).");
    if (chosen.size > COVER_MAX) throw new Error("Image trop lourde : 2 Mo au plus.");
    if (chosen.type && !COVER_TYPES.includes(chosen.type)) throw new Error("Format refusé : PNG, JPEG ou WebP seulement.");
    try {
      await request(`/api/volumes/${enc(v.id)}/cover`, { method: "POST", body: chosen, headers: { "Content-Type": chosen.type || "application/octet-stream" }, noQueue: true });
    } catch (error) {
      if (error.status === 413) throw new Error("Image trop lourde : 2 Mo au plus.");
      if (error.status === 415) throw new Error("Format refusé : PNG, JPEG ou WebP seulement (le contenu du fichier ne correspond pas).");
      throw error;
    }
    await refresh("couverture");
  }, { success: "Couverture importée." });
  const remove = (event) => guard(event.currentTarget, async () => {
    // Fichier ou adresse : le serveur retire la surcouche (source) ou vide l'image (tome local).
    await send(`/api/volumes/${enc(v.id)}/cover`, "DELETE", {}, { noQueue: true });
    await refresh("couverture");
  }, { success: "Couverture retirée." });
  return h("div", { class: "stack-s tome-cover-pane" },
    h("div", { class: "row tome-cover-now" }, h("div", { class: "thumb thumb--m" }, Cover({ src: v.image || store.edition(v.edition_id)?.cover || null, title: v.series, number: v.number })),
      h("p", { class: "muted small grow", text: own ? (uploaded ? "Couverture importée depuis un fichier." : "Couverture choisie par adresse.")
        : v.image ? "Couverture de la source." : "Pas de couverture propre : celle de l'édition (ou une couverture typographique) est affichée." })),
    Field({ label: "Adresse de l'image (https)", control: url }),
    h("div", { class: "btn-row" }, Button({ label: "Utiliser cette adresse", icon: "check", size: "small", onClick: saveUrl })),
    Field({ label: "Ou un fichier (PNG, JPEG, WebP, 2 Mo au plus)", control: file }),
    h("div", { class: "btn-row" }, Button({ label: "Importer le fichier", icon: "upload", size: "small", onClick: upload }),
      own ? Button({ label: "Retirer la couverture choisie", icon: "trash", size: "small", variant: "ghost", onClick: remove }) : null));
}

// ------------------------------------------------------------------ corrections du catalogue
function fixPane(v, refresh) {
  const local = String(v.id).startsWith("local-");
  const f = {
    release_date: input({ name: "release_date", type: "date", value: v.release_date || "" }),
    isbn: input({ name: "isbn", maxlength: "20", inputmode: "numeric", value: v.isbn || "", autocomplete: "off" }),
    title: input({ name: "title", maxlength: "200", value: v.title || "" }),
  };
  return form([
    h("p", { class: "muted xs", text: local
      ? "Tome créé dans l'application : la modification est directe."
      : "Correction verrouillée : elle prime sur la source et survit aux synchronisations. « Annuler mes corrections » revient aux valeurs de la source." }),
    h("div", { class: "form-grid form-grid--compact" },
      Field({ label: "Date de sortie", control: f.release_date }), Field({ label: "ISBN", control: f.isbn }), Field({ label: "Titre du tome", control: f.title })),
    h("div", { class: "btn-row" },
      Button({ label: "Enregistrer les corrections", icon: "check", variant: "primary", type: "submit" }),
      local ? null : Button({ label: "Annuler mes corrections", variant: "ghost", onClick: (event) => guard(event.currentTarget, async () => {
        await send(`/api/catalog/volume/${enc(v.id)}/corrections`, "DELETE", {}, { noQueue: true });
        await refresh("corriger");
      }, { success: "Valeurs de la source rétablies." }) })),
  ], (el, button) => guard(button, async () => {
    let changed = 0;
    for (const field of ["release_date", "isbn", "title"]) {
      const value = text(f[field].value);
      if (value === (v[field] || null)) continue;
      await send(`/api/catalog/volume/${enc(v.id)}`, "PUT", { field, value }, { noQueue: true });
      changed += 1;
    }
    if (!changed) { toast("Aucune modification.", { tone: "info" }); return; }
    toast("Informations corrigées.", { tone: "success" });
    await refresh("corriger");
  }), { "aria-label": "Corriger les informations du tome" });
}

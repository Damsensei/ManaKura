/* Acheter en ligne : passer une liste de tomes au panier d'une boutique (Achats › Ma liste).
   Le mode magasin, lui, sert en boutique physique : payé en caisse, le tome entre aussitôt en collection.
   POST /api/shops/basket {volume_ids} → adresses seulement, MangaTrack ne contacte pas la boutique.
   - boutique avec panier groupé (Amazon) : un lien ouvre tous les tomes, à confirmer sur le site ;
   - autres boutiques (FNAC, BDfugue, Cultura…) : aucun lien public de panier, donc les pages des tomes
     s'ouvrent une par une et on touche « Ajouter au panier » sur le site.
   Ensuite « J'ai commandé » enregistre la commande (orderDialog : boutique, port, référence), puis
   « Confirmer la réception » fait entrer les tomes dans la collection. */
import * as store from "../core/store.js";
import { send } from "../core/api.js";
import { Button, Check, Field, Meter, Modal, Notice, guard, h, select, toast } from "../core/ui.js";
import { eur, plural } from "../core/format.js";
import { addVolumesToList, isReleased, orderDialog } from "./achats-common.js";

const MAX = 200;
const LAST_SHOP = "mt4:panier-boutique";
const nameOf = (v) => `${v.series} t.${v.number ?? "?"}`;
const remembered = () => { try { return localStorage.getItem(LAST_SHOP) || ""; } catch { return ""; } };

/** `onOrdered(ids)` : appelé une fois la commande enregistrée. */
export function onlineBasket(volumes, { onOrdered } = {}) {
  const list = volumes.filter(Boolean).slice(0, MAX);
  // Tomes pas encore parus : décochés au départ (la boutique ne les vend pas toujours en précommande).
  const chosen = new Set(list.filter((v) => isReleased(v)).map((v) => v.id));
  if (!chosen.size) list.forEach((v) => chosen.add(v.id));
  let shopId = remembered();
  let shops = [];
  let token = 0;
  const picked = () => list.filter((v) => chosen.has(v.id));

  const summary = h("summary", {});
  const shopHost = h("div", {});
  const steps = h("div", { class: "stack-s", "aria-live": "polite" });
  const items = h("div", { class: "stack-s basket-items" }, list.map((v) =>
    Check({ label: `${nameOf(v)}${v.price_new ? ` · ${eur(v.price_new)}` : ""}${isReleased(v) ? "" : " · à paraître"}`, checked: chosen.has(v.id),
      onChange: (on) => { if (on) chosen.add(v.id); else chosen.delete(v.id); load(); } })));

  async function load() {
    const mine = ++token;
    summary.textContent = `Tomes à acheter (${chosen.size} sur ${list.length})`;
    if (!chosen.size) { shops = []; shopHost.replaceChildren(); steps.replaceChildren(Notice({ text: "Cochez au moins un tome." })); return; }
    try {
      const res = await send("/api/shops/basket", "POST", { volume_ids: [...chosen] }, { noQueue: true });
      if (mine !== token) return;
      shops = res.shops.filter((s) => s.pages.length);
    } catch (error) {
      if (mine === token) steps.replaceChildren(Notice({ tone: "warn", text: error.message }));
      return;
    }
    if (!shops.length) { shopHost.replaceChildren(); steps.replaceChildren(Notice({ text: "Aucune boutique de neuf configurée (Paramètres › Prix et boutiques)." })); return; }
    if (!shops.some((s) => s.id === shopId)) shopId = shops[0].id;
    const control = select({ name: "basket-shop", value: shopId }, shops.map((s) => [s.id, `${s.name}${s.cart_urls.length ? " — toute la liste d'un coup" : " — tome par tome"}`]));
    control.addEventListener("change", () => {
      shopId = control.value;
      try { localStorage.setItem(LAST_SHOP, shopId); } catch { /* stockage indisponible */ }
      drawSteps();
    });
    shopHost.replaceChildren(Field({ label: "Boutique", control }));
    drawSteps();
  }

  function drawSteps() {
    const shop = shops.find((s) => s.id === shopId);
    if (!shop) return;
    if (!shop.cart_urls.length) {
      steps.replaceChildren(
        h("p", { class: "small", text: `${shop.name} ne propose pas de lien pour remplir un panier d'un coup. MangaTrack ouvre la page de chaque tome ; vous touchez « Ajouter au panier » sur le site, puis « Suivant » ici.` }),
        guide(shop, shop.pages));
      return;
    }
    const grouped = new Set(shop.grouped);
    const rest = shop.pages.filter((p) => !grouped.has(p.volume_id));
    steps.replaceChildren(...[
      h("p", { class: "small", text: `${shop.name} affiche les tomes et demande de confirmer avant de les mettre dans votre panier. Vérifiez les prix et le vendeur.` }),
      h("div", { class: "btn-row" }, shop.cart_urls.map((url, i) => Button({
        label: shop.cart_urls.length > 1 ? `Ouvrir le panier ${shop.name} (${i + 1} sur ${shop.cart_urls.length})` : `Ouvrir le panier ${shop.name} (${plural(grouped.size, "tome")})`,
        icon: "cart", variant: "primary", href: url, attrs: { target: "_blank", rel: "noopener noreferrer" } }))),
      rest.length ? h("div", { class: "stack-s" }, h("p", { class: "small", text: `${plural(rest.length, "tome")} sans référence ${shop.name} : à ajouter depuis ${rest.length > 1 ? "leur" : "sa"} page.` }), guide(shop, rest)) : null,
      h("details", { class: "disclosure" }, h("summary", { text: "Le panier ne s'ouvre pas ?" }), guide(shop, shop.pages)),
    ].filter(Boolean));
  }

  /** Une page de tome à la fois. Vrais liens : aucun blocage de fenêtre par le navigateur. */
  function guide(shop, pages) {
    let i = 0;
    const box = h("div", { class: "stack-s basket-guide" });
    const open = (label, page, variant, onClick) => Button({ label, icon: "external", variant, href: page.url, attrs: { target: "_blank", rel: "noopener noreferrer" }, onClick });
    const draw = () => {
      if (i >= pages.length) {
        box.replaceChildren(Notice({ tone: "ok", text: `Tous les tomes ont été ouverts sur ${shop.name}. Terminez la commande sur le site, puis « J'ai commandé ».` }),
          h("div", {}, Button({ label: "Recommencer", variant: "ghost", onClick: () => { i = 0; draw(); } })));
        return;
      }
      const next = pages[i + 1];
      const step = () => setTimeout(() => { i += 1; draw(); }, 0); // après l'ouverture du lien
      box.replaceChildren(
        Meter({ value: i, max: pages.length, label: `${i} tomes ouverts sur ${pages.length}` }),
        h("p", {}, h("strong", { text: nameOf(store.volume(pages[i].volume_id) || {}) }), h("span", { class: "muted small", text: ` · ${i + 1} sur ${pages.length}` })),
        h("div", { class: "btn-row" },
          open(`Ouvrir sur ${shop.name}`, pages[i], i === 0 ? "primary" : "secondary"),
          next ? open("Suivant", next, i === 0 ? "secondary" : "primary", step) : Button({ label: "Terminé", icon: "check", onClick: step })));
    };
    draw();
    return box;
  }

  async function copyList() {
    const text = picked().map((v) => `${nameOf(v)}${v.isbn ? ` — ${v.isbn}` : ""}`).join("\n");
    try { await navigator.clipboard.writeText(text); toast("Titres et ISBN copiés.", { tone: "success" }); } catch { toast("Copie impossible dans ce navigateur.", { tone: "error" }); }
  }

  const open = (v) => store.todos().find((t) => t.kind === "volume" && t.ref_id === v.id && t.status !== "achete");
  async function ordered(button, modal) {
    const wanted = picked();
    if (!wanted.length) { toast("Cochez au moins un tome.", { tone: "error" }); return; }
    await guard(button, async () => {
      const missing = wanted.filter((v) => !open(v));
      if (missing.length) await addVolumesToList(missing);
      const todos = wanted.map(open).filter(Boolean);
      const shop = shops.find((s) => s.id === shopId)?.name || "";
      modal.close(true);
      orderDialog(todos, { shop, onDone: () => onOrdered?.(wanted.map((v) => v.id)) });
    });
  }

  load();
  return Modal({
    title: "Acheter en ligne",
    content: h("div", { class: "stack" }, ...[
      volumes.length > MAX ? Notice({ text: `Les ${MAX} premiers tomes seulement : commandez-les, puis recommencez.` }) : null,
      h("details", { class: "disclosure" }, summary, items), shopHost, steps,
      h("div", {}, Button({ label: "Copier titres et ISBN", icon: "copy", size: "small", variant: "ghost", onClick: copyList })),
    ].filter(Boolean)),
    actions: [{ label: "Fermer", variant: "ghost", value: false },
      { write: true, label: "J'ai commandé", variant: "primary", icon: "package", onClick: (e, modal) => ordered(e.currentTarget, modal) }],
  });
}

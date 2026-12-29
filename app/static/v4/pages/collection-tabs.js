/* Onglets secondaires de la collection : Prêts (/api/loans),
   Doublons / à vendre (exemplaires supplémentaires), Idées (/api/recommendations + fiche découverte). */
import * as store from "../core/store.js";
import { get, send } from "../core/api.js";
import { href, navigate } from "../core/router.js";
import {
  Button, Cover, EmptyState, ErrorState, Field, Modal, SectionHead, Skeleton, Tag,
  guard, h, icon, input, select, toast,
} from "../core/ui.js";
import { date, eur, num, plural, relative } from "../core/format.js";
import { activeConnectors } from "./serie-actions.js";

/** Affiche un squelette, charge, puis dessine ; « Réessayer » en cas d'erreur. */
export async function loading(host, load, draw) {
  host.replaceChildren(Skeleton({ kind: "lines", count: 6 }));
  try {
    const data = await load();
    draw(data);
  } catch (error) {
    host.replaceChildren(ErrorState({ message: error.message, onRetry: () => loading(host, load, draw) }));
  }
}
const seriesHref = (sid) => href("/serie", sid);
const tomeHref = (vid) => {
  const v = store.volume(vid);
  const sid = store.seriesOfVolume(v)?.id;
  return sid ? href("/serie", sid, "tome", vid) : null;
};

/** « 1-3, 5 » → [1, 2, 3, 5] (bornes incluses, au plus 500 numéros) ; null si illisible. */
function parseNumbers(text) {
  const out = new Set();
  for (const part of String(text || "").split(/[,;\s]+/).filter(Boolean)) {
    const m = part.match(/^(\d+)(?:-(\d+))?$/);
    if (!m) return null;
    const [a, b] = [Number(m[1]), Number(m[2] ?? m[1])];
    for (let n = Math.min(a, b); n <= Math.max(a, b) && out.size < 500; n += 1) out.add(n);
  }
  return [...out];
}

/**
 * Choix de tomes possédés (série → édition → numéros) dans une modale.
 * onSubmit(volumes, champs) écrit et renvoie le message de succès ; une erreur laisse la modale ouverte.
 */
function pickOwnedVolumes({ title, intro, numbersLabel, numbersHelp, single = false, fields = [], confirmLabel, onSubmit }) {
  const owned = store.seriesList().filter((s) => s.owned > 0).sort((a, b) => a.title.localeCompare(b.title, "fr"));
  if (!owned.length) { toast("Aucun tome possédé : ajoutez d'abord des tomes à votre collection.", { tone: "error" }); return; }
  const seriesSel = select({ name: "serie" }, owned.map((s) => [s.id, s.title]));
  const editionSel = select({ name: "edition" }, []);
  const numbers = input({ name: "tomes", inputmode: single ? "numeric" : "text", autocomplete: "off", placeholder: single ? "3" : "1-3, 5" });
  const error = h("p", { class: "field-error", role: "alert", hidden: true });
  const editionField = Field({ label: "Édition", control: editionSel });
  const fillEditions = () => {
    const eds = (store.series(seriesSel.value)?.editions || []).filter((e) => (e.owned || 0) > 0);
    editionSel.replaceChildren(...eds.map((e) => h("option", { value: e.id, text: `${e.edition || "Édition"} (${num(e.owned)} possédés)` })));
    editionField.hidden = eds.length < 2;
  };
  seriesSel.addEventListener("change", fillEditions);
  Modal({
    title,
    content: h("div", { class: "stack" }, intro ? h("p", { class: "muted small", text: intro }) : null,
      h("div", { class: "form-grid" }, Field({ label: "Série", control: seriesSel }), editionField,
        Field({ label: numbersLabel, control: numbers, help: numbersHelp }), ...fields.map((f) => f.field)), error),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: confirmLabel, variant: "primary", onClick: (e, modal) => {
      const wanted = parseNumbers(numbers.value);
      const vols = store.volumesOf(editionSel.value).filter((v) => store.volumeState(v).owned);
      const picked = wanted ? vols.filter((v) => wanted.includes(Number(v.number))) : [];
      const fail = (text) => { error.replaceChildren(icon("alert", "ico-s"), text); error.hidden = false; };
      if (!wanted?.length) return fail("Numéros illisibles : saisissez par exemple « 3 » ou « 1-3, 5 ».");
      if (single && wanted.length !== 1) return fail("Un seul numéro de tome.");
      if (!picked.length) return fail("Aucun de ces tomes n'est possédé dans cette édition.");
      const values = Object.fromEntries(fields.map((f) => [f.name, String(f.control.value || "").trim()]));
      const missing = fields.find((f) => f.required && !values[f.name]);
      if (missing) return fail(`Champ requis : ${missing.label}.`);
      error.hidden = true;
      return guard(e.currentTarget, async () => {
        const message = await onSubmit(picked, values);
        modal.close(true);
        toast(message, { tone: "success" });
      });
    } }],
  });
  fillEditions();
  numbers.focus();
}
const textField = (name, label, attrs = {}, required = false) => {
  const control = input({ name, ...attrs });
  return { name, label, control, required, field: Field({ label, control }) };
};

// ------------------------------------------------------------------ Prêts
export function renderLoans(host) {
  const reload = () => loading(host, () => get("/api/loans"), draw);
  const lend = () => pickOwnedVolumes({
    title: "Prêter des tomes", numbersLabel: "Tomes prêtés", numbersHelp: "Un numéro, une plage ou une liste : 3 · 1-5 · 1-3, 7.",
    fields: [textField("borrower", "Prêtés à", { maxlength: "100", autocomplete: "off" }, true)], confirmLabel: "Prêter",
    onSubmit: async (vols, { borrower }) => {
      const r = await send("/api/loans", "POST", { borrower, volume_ids: vols.map((v) => v.id) });
      for (const v of vols) if (!v.loaned_to) store.patchVolume(v.id, { loaned_to: borrower });
      store.revalidate({ delay: 0 });
      reload();
      return `${plural(r.added, "tome prêté", "tomes prêtés")} à ${borrower}${r.already_lent ? ` (${plural(r.already_lent, "tome déjà prêté", "tomes déjà prêtés")})` : ""}.`;
    },
  });
  function draw(rows) {
    const active = rows.filter((r) => !r.returned_at);
    const done = rows.filter((r) => r.returned_at);
    if (!rows.length) {
      host.replaceChildren(EmptyState({ icon: "arrow-out", title: "Aucun prêt en cours", text: "Notez ici les tomes que vous prêtez : à qui et depuis quand, puis « Rendu » à leur retour.", action: { write: true, label: "Prêter des tomes", icon: "arrow-out", onClick: lend } }));
      return;
    }
    const byBorrower = new Map();
    for (const r of active) { if (!byBorrower.has(r.borrower)) byBorrower.set(r.borrower, []); byBorrower.get(r.borrower).push(r); }
    const row = (r) => {
      const link = tomeHref(r.volume_id);
      return h("li", { class: "list-row" },
        h("div", { class: "list-row-main" }, link ? h("a", { href: link, text: r.label }) : h("span", { text: r.label }),
          h("small", { text: r.returned_at ? `Prêté le ${date(r.lent_at)} · rendu le ${date(r.returned_at)}` : `Prêté ${relative(r.lent_at)} (${date(r.lent_at)})` })),
        r.returned_at ? Tag("Rendu", { tone: "read", icon: "check" })
          : Button({ write: true, label: "Rendu", icon: "check", size: "small", onClick: (e) => guard(e.currentTarget, async () => {
            await store.mutate({ apply: () => store.patchVolume(r.volume_id, { loaned_to: null }), run: () => send(`/api/loans/${r.id}/return`, "POST", {}) });
            reload();
          }, { success: `${r.label} : rendu.` }) }));
    };
    host.replaceChildren(h("div", { class: "stack" },
      h("div", { class: "row-between lib-wrap" },
        h("p", { class: "muted", text: active.length ? `${plural(active.length, "tome prêté", "tomes prêtés")} à ${plural(byBorrower.size, "personne")}.` : "Aucun prêt en cours." }),
        Button({ write: true, label: "Prêter des tomes", icon: "arrow-out", onClick: lend })),
      ...[...byBorrower].map(([who, list]) => h("section", { class: "card stack-s" }, h("h2", { class: "lib-h3" }, icon("user"), ` ${who} (${list.length})`), h("ul", { class: "list" }, list.map(row)))),
      done.length ? h("details", { class: "disclosure" }, h("summary", { text: `Historique (${num(done.length)})` }), h("ul", { class: "list" }, done.map(row))) : null));
  }
  reload();
}

// ------------------------------------------------------------------ Doublons / à vendre
const COPY_STATUS = { possede: ["En double", "owned", "copy"], a_vendre: ["En vente", "loan", "euro"] };
export function renderDuplicates(host) {
  async function load() {
    // Éditions multiples d'une même série (collector + simple) : doublons d'œuvre possibles.
    const multi = store.seriesList().filter((s) => s.editions.filter((e) => (e.owned || 0) > 0).length > 1);
    return { copies: (await get("/api/ventes")).copies, multi };
  }
  const reload = () => loading(host, load, draw);
  const addCopy = () => {
    const condition = select({ name: "condition" }, [["", "Non précisé"], ["neuf", "Neuf"], ["très bon", "Très bon"], ["bon", "Bon"], ["moyen", "Moyen"], ["abîmé", "Abîmé"]]);
    pickOwnedVolumes({
      title: "Ajouter un exemplaire", intro: "Pour un tome déjà possédé : le doublon est compté à part, la possession ne change pas.",
      numbersLabel: "Tome", single: true, confirmLabel: "Ajouter l'exemplaire",
      fields: [{ name: "condition", label: "État", control: condition, field: Field({ label: "État", control: condition }) },
        textField("paid_price", "Prix payé (€, facultatif)", { type: "number", min: "0", step: "0.01", inputmode: "decimal" }),
        textField("location", "Emplacement (facultatif)", { maxlength: "120" })],
      onSubmit: async ([v], f) => {
        await send("/api/copies", "POST", { volume_id: v.id, condition: f.condition || null, location: f.location || null,
          paid_price: f.paid_price === "" ? null : Number(f.paid_price.replace(",", ".")), status: "possede" });
        store.revalidate({ delay: 0 });
        reload();
        return `Exemplaire supplémentaire ajouté : ${v.series} t.${v.number}.`;
      },
    });
  };
  function draw({ copies, multi }) {
    if (!copies.length && !multi.length) {
      host.replaceChildren(h("div", { class: "stack" }, EmptyState({ icon: "copy", title: "Aucun doublon", text: "Ajoutez ici un exemplaire supplémentaire d'un tome déjà possédé, pour le garder ou le mettre en vente.", action: { write: true, label: "Ajouter un exemplaire", icon: "plus", onClick: addCopy } })));
      return;
    }
    const row = (c) => {
      const [label, tone, ico] = COPY_STATUS[c.status];
      return h("li", { class: "list-row" },
        h("div", { class: "list-row-main" }, h("a", { href: tomeHref(c.volume_id), text: `${c.series} t.${c.number ?? "?"}` }),
          h("small", { text: [c.edition, c.condition, c.location, c.paid_price != null ? `payé ${eur(c.paid_price)}` : null].filter(Boolean).join(" · ") || "Exemplaire supplémentaire" })),
        Tag(label, { tone, icon: ico }));
    };
    host.replaceChildren(h("div", { class: "stack" },
      h("div", { class: "btn-row" }, Button({ write: true, label: "Ajouter un exemplaire", icon: "plus", onClick: addCopy }),
        copies.length ? Button({ label: "Vendre mes doubles", icon: "euro", href: "#/collection/ventes?liste=doubles" }) : null),
      copies.length ? h("section", { class: "stack-s" }, SectionHead({ title: `Exemplaires en double (${num(copies.length)})` }),
        h("ul", { class: "list card" }, copies.map(row))) : null,
      multi.length ? h("section", { class: "stack-s" }, SectionHead({ title: `Séries possédées en plusieurs éditions (${num(multi.length)})` }),
        h("ul", { class: "list card" }, multi.map((s) => h("li", { class: "list-row" },
          h("div", { class: "list-row-main" }, h("a", { href: seriesHref(s.id), text: s.title }),
            h("small", { text: s.editions.filter((e) => e.owned > 0).map((e) => `${e.edition} (${e.owned})`).join(" · ") })))))) : null));
  }
  reload();
}

// ------------------------------------------------------------------ Idées
export function renderIdeas(host) {
  async function load() {
    const [reco, enrichState, connectors] = await Promise.all([get("/api/recommendations"), get("/api/enrich").catch(() => null), activeConnectors({ force: true })]);
    return { reco, enrichState, anilist: connectors.anilist, suggestions: store.data()?.suggestions || [] };
  }
  const reload = () => loading(host, load, draw);
  function draw({ reco, enrichState, anilist, suggestions }) {
    const items = reco.items || [];
    const taste = reco.taste || {};
    const parts = [];
    if (taste.genres?.length) {
      parts.push(h("section", { class: "stack-s" }, SectionHead({ title: "Vos goûts" }),
        h("div", { class: "chip-row lib-wrap" }, taste.genres.slice(0, 8).map((g) => Tag(`${g.label} · ${num(g.count)}`)))));
    }
    if (items.length) {
      parts.push(h("section", { class: "stack-s" }, SectionHead({ title: `Recommandées par les lecteurs de vos séries (${num(items.length)})` }),
        h("ul", { class: "lib-ideas" }, items.slice(0, 60).map((it) => h("li", {},
          h("button", { class: "lib-idea", type: "button", on: { click: () => openDiscover(it) }, "aria-label": `${it.title} — voir la fiche` },
            h("span", { class: "lib-thumb lib-thumb--l" }, Cover({ src: it.cover, title: it.title })),
            h("span", { class: "lib-row-main" }, h("span", { class: "lib-row-title", text: it.title }),
              h("span", { class: "muted xs", text: `Car vous lisez ${it.because.slice(0, 2).join(", ")}${it.because.length > 2 ? ` et ${plural(it.because.length - 2, "autre")}` : ""}` }),
              it.series_id ? Tag("Dans le catalogue", { icon: "check" }) : null)))))));
    }
    if (suggestions.length) {
      parts.push(h("section", { class: "stack-s" }, SectionHead({ title: `Suggestions du catalogue (${num(suggestions.length)})` }),
        h("ul", { class: "list card" }, suggestions.slice(0, 60).map((x) => h("li", { class: "list-row" },
          h("div", { class: "list-row-main" }, h("span", { text: x.series }), h("small", { text: [x.publisher, (x.reasons || []).join(", ")].filter(Boolean).join(" · ") })),
          Button({ write: true, label: "Plus tard", variant: "ghost", size: "small", onClick: (e) => guard(e.currentTarget, async () => { await send(`/api/suggestions/${encodeURIComponent(x.ref_id || x.id)}/dismiss`, "POST", {}); store.revalidate({ delay: 0 }); e.currentTarget.closest("li").remove(); }) }))))));
    }
    if (!parts.length || (!items.length && !suggestions.length)) {
      const running = enrichState?.running;
      // AniList coupé : l'analyse ne ferait aucune requête, elle n'est donc ni proposée ni annoncée.
      parts.push(!anilist && !running ? EmptyState({
        icon: "star", title: "Pas encore d'idées",
        text: "Les idées viennent des lecteurs de vos séries (source AniList), désactivée sur cette installation. Activez AniList dans Paramètres › Services connectés pour lancer l'analyse. Rien n'est envoyé sans votre accord.",
        action: { write: true, label: "Activer AniList", icon: "plug", href: "#/parametres/connecteurs" },
      }) : EmptyState({
        icon: "star", title: running ? "Analyse en cours…" : "Pas encore d'idées",
        text: running ? "Les recommandations apparaîtront dès que l'analyse de vos séries sera terminée."
          : "Les idées viennent des lecteurs de vos séries (source AniList). Lancez l'analyse : les titres de vos séries sont envoyés à AniList.",
        action: running ? { label: "Actualiser", icon: "refresh", onClick: reload } : { write: true, label: "Lancer l'analyse", icon: "refresh", onClick: (e) => guard(e.currentTarget, async () => { await send("/api/enrich", "POST", {}); toast("Analyse lancée : revenez dans quelques minutes.", { tone: "success" }); setTimeout(reload, 1500); }) },
      }));
      parts.push(h("p", { class: "muted small lib-center" }, h("a", { href: "#/parametres/connecteurs", text: "Gérer les sources (Paramètres › Services connectés)" })));
    }
    host.replaceChildren(h("div", { class: "stack" }, parts));
  }
  reload();
}

/** Fiche découverte : page #/decouverte/<anilist_id> (descriptif + « Suivre » / « Ajouter à mes achats »). */
export function openDiscover(item) {
  navigate(href("/decouverte", item.anilist_id, { q: item.title || "" }));
}

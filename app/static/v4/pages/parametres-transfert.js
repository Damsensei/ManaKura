/* Paramètres › Importer / Exporter — un seul écran, pour la collection affichée en tête (app/api_transfer.py).
   Le fichier est analysé, l'aperçu dit exactement ce qui sera écrit, puis on confirme. Rien n'est écrit avant.
   Le serveur refuse une confirmation faite depuis une autre collection que celle de l'aperçu. */
import * as store from "../core/store.js";
import { currentCollection, isReadOnly } from "../core/collections.js";
import { download, get, request, send } from "../core/api.js";
import { Button, Check, CollectionTarget, append, Field, Modal, Notice, Tag, confirmDialog, guard, h, icon, input, select, textarea, toast } from "../core/ui.js";
import { dateTime, plural } from "../core/format.js";
import { card, form } from "./parametres-common.js";
import { useCss } from "./collection-shared.js";

const COUNTS = [["series", "série créée", "séries créées"], ["editions", "édition créée", "éditions créées"], ["volumes", "tome créé", "tomes créés"],
  ["owned", "tome ajouté à la collection", "tomes ajoutés à la collection"], ["copies", "exemplaire de plus", "exemplaires de plus"],
  ["boxes", "coffret créé", "coffrets créés"], ["owned_boxes", "coffret possédé", "coffrets possédés"], ["reads", "lecture", "lectures"],
  ["loans", "prêt", "prêts"], ["todos", "achat ou commande", "achats et commandes"], ["sales", "vente", "ventes"], ["expenses", "dépense", "dépenses"],
  ["follows", "suivi", "suivis"], ["creators", "créateur", "créateurs"], ["completed", "fiche complétée", "fiches complétées"],
  ["unowned", "tome retiré de la collection", "tomes retirés de la collection"], ["same", "élément déjà identique", "éléments déjà identiques"]];
let lastFormat = ""; // format choisi : gardé quand la page se redessine
const PERSONAL = [["paid_price", "prix payé", "prix payés"], ["location", "emplacement", "emplacements"], ["note", "note", "notes"]];
const OPTIONS = [["create", "Créer les séries, éditions et tomes inconnus"], ["duplicates", "Compter une ligne répétée comme un exemplaire de plus"],
  ["unown", "Retirer de la collection les tomes marqués « non possédé »"], ["overwrite", "Remplacer mes valeurs par celles du fichier (jamais les achats ni les ventes)"]];

export async function renderTransfer(redraw) {
  useCss("transfert");
  const [info, status] = await Promise.all([get("/api/transfert", { noQueue: true }), store.loadStatus().catch(() => ({}))]);
  const collection = currentCollection();
  const name = collection?.name || status.collection?.name || "Ma collection";
  const target = h("p", { class: "transfer-target", dataset: { testid: "transfert-cible" } }, icon("database"), h("span", {}, "Collection concernée : ", h("strong", { text: name }),
    ` · ${plural(info.owned, "tome possédé", "tomes possédés")}`));
  return [target, isReadOnly(collection) ? Notice({ text: "Vous consultez cette collection sans pouvoir la modifier : l'export est possible, pas l'import." }) : importCard(info, name, collection, redraw),
    exportCard(info, status, collection), historyCard(info, isReadOnly(collection), redraw)];
}

// ------------------------------------------------------------------ importer
/** Point de départ d'une description ; la grammaire : app/transfer_format.py et docs/ECHANGES.md. */
const FORMAT_EXAMPLE = `# Une colonne du fichier = un champ de ManaKura
Titre = {série} - Tome {tome}
EAN = ISBN
Acheté le = Date d'achat
Prix = Prix payé

# Réglages, tous facultatifs
séparateur : point-virgule
dates : JJ/MM/AAAA
`;
const FORMAT_RULES = [["séparateur : point-virgule", "ou virgule, tabulation, barre"], ["encodage : Windows-1252", "ou UTF-8, ISO-8859-1, UTF-16"],
  ["en-têtes : non", "le fichier commence par les données ; écrire alors « colonne 1 = Série »"], ["lignes à ignorer : 2", "avant les en-têtes"],
  ["dates : JJ/MM/AAAA", "l'ordre et les signes des dates du fichier"], ["possédé si : x, Collection", "les autres valeurs veulent dire non possédé"],
  ["lu si : Terminé", "les autres valeurs veulent dire non lu"], ["tous possédés : non", "sans colonne « Possédé »"]];

/** Décrire ou modifier un format : du texte, saisi, collé ou lu dans un fichier. Le serveur dit quelle ligne ne va pas. */
function formatDialog(info, current, saved) {
  const name = input({ name: "name", maxlength: "60", required: true, value: current?.name || "", placeholder: "Mon ancienne application" });
  const text = textarea({ name: "text", rows: "12", required: true, maxlength: "8000", spellcheck: "false", class: "textarea transfer-format" });
  text.value = current?.text || FORMAT_EXAMPLE;
  const file = h("input", { type: "file", accept: ".txt,.md,text/plain", class: "sr-only", id: "format-file" });
  file.addEventListener("change", () => guard(null, async () => {
    const chosen = file.files[0];
    file.value = "";
    if (!chosen) return;
    if (chosen.size > 32000) throw new Error("Ce fichier est trop long pour une description de format.");
    text.value = await chosen.text();
    if (!name.value) name.value = chosen.name.replace(/\.\w+$/, "").slice(0, 60);
  }));
  const problem = h("div", { role: "alert" });
  Modal({ title: current ? "Modifier le format" : "Décrire un format", content: h("div", { class: "stack" },
    Field({ label: "Nom du format", control: name }),
    Field({ label: "Description", control: text, help: "Une ligne par colonne : « Colonne du fichier = Champ ». Entre accolades, plusieurs champs dans la même colonne." }),
    h("div", {}, h("label", { class: "btn btn--ghost btn--small", for: "format-file" }, icon("upload"), "Lire la description dans un fichier…"), file), problem,
    h("details", { class: "disclosure" }, h("summary", { text: "Champs et réglages reconnus" }),
      h("p", { class: "small", text: `Champs : ${info.fields.map((f) => f.label.replace(/ \(.*/, "")).join(", ")}.` }),
      h("dl", { class: "kv small" }, FORMAT_RULES.map(([rule, text_]) => [h("dt", {}, h("code", { text: rule })), h("dd", { text: text_ })])))),
  actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Enregistrer", variant: "primary", onClick: async (e, m) => {
    problem.replaceChildren();
    if (!name.reportValidity() || !text.reportValidity()) return;
    try {
      const made = await send("/api/transfert/formats", "POST", { name: name.value.trim(), text: text.value }, { noQueue: true });
      if (current && current.name !== made.name) await send(`/api/transfert/formats?name=${encodeURIComponent(current.name)}`, "DELETE", undefined, { noQueue: true });
      m.close(true);
      toast(`Format « ${made.name} » enregistré. Choisissez maintenant le fichier.`, { tone: "success" });
      await saved(made.name);
    } catch (error) { problem.replaceChildren(Notice({ tone: "warn", text: error.message })); }
  } }] });
}

function importCard(info, name, collection, redraw) {
  const work = h("div", { class: "stack", "aria-live": "polite" });
  const fileInput = h("input", { type: "file", accept: ".csv,.txt,.tsv,.xlsx", class: "sr-only", id: "transfer-file" });
  const open = async (body, label, format = "") => {
    const response = await request(`/api/transfert/import?${new URLSearchParams({ name: label.slice(0, 80), format })}`,
      { method: "POST", body, headers: { "Content-Type": "application/octet-stream" }, noQueue: true });
    work.replaceChildren(await Assistant(await response.json(), info, name, { collection, close: () => work.replaceChildren(), redraw }));
    work.scrollIntoView({ block: "start", behavior: "smooth" });
  };
  fileInput.addEventListener("change", () => guard(null, async () => {
    const file = fileInput.files[0];
    fileInput.value = "";
    if (!file) return;
    if (file.size > info.max_mb * 1e6) throw new Error(`Fichier trop volumineux (${info.max_mb} Mo au maximum).`);
    await open(await file.arrayBuffer(), file.name, chosen.value);
  }));
  // Format : reconnu tout seul, ou décrit par l'utilisateur.
  const chosen = select({ id: "transfer-format", value: lastFormat }, [["", "Reconnu automatiquement"], ...info.formats.map((f) => [f.name, f.name])]);
  if (chosen.selectedIndex < 0) chosen.value = "";
  const tools = h("div", { class: "btn-row" });
  const drawTools = () => {
    lastFormat = chosen.value;
    const current = info.formats.find((f) => f.name === chosen.value);
    const saved = async (made) => { lastFormat = made; await redraw(); };
    tools.replaceChildren(...[
      current ? Button({ label: "Modifier ce format", icon: "edit", variant: "ghost", size: "small", onClick: () => formatDialog(info, current, saved) }) : null,
      current ? Button({ label: "Supprimer ce format", icon: "trash", variant: "ghost", size: "small", onClick: async (e) => {
        const button = e.currentTarget;
        if (!await confirmDialog({ title: `Supprimer le format « ${current.name} » ?`, text: "Les collections déjà importées ne changent pas.", confirmLabel: "Supprimer", danger: true })) return;
        if (await guard(button, () => send(`/api/transfert/formats?name=${encodeURIComponent(current.name)}`, "DELETE", undefined, { noQueue: true }), { success: "Format supprimé." })) await saved("");
      } }) : null,
      Button({ label: current ? "Nouveau format…" : "Décrire un format…", icon: "plus", variant: "ghost", size: "small", onClick: () => formatDialog(info, null, saved) })].filter(Boolean));
  };
  chosen.addEventListener("change", drawTools);
  drawTools();
  const isbns = textarea({ name: "text", rows: "3", placeholder: "Un ISBN par ligne" });
  return card("Importer", "Un export ManaKura est reconnu tout seul. Pour le tableau d'un autre logiciel (CSV ou Excel), associez ses colonnes à l'écran, ou décrivez son format une fois pour toutes.",
    h("div", { class: "stack-s transfer-source" }, Field({ label: "Format du fichier", control: chosen }), tools),
    h("div", { class: "btn-row" }, h("label", { class: "btn btn--primary", for: "transfer-file" }, icon("upload"), "Choisir un fichier…"), fileInput),
    h("details", { class: "disclosure" }, h("summary", { text: "Coller une liste d'ISBN" }),
      form((data, button) => guard(button, async () => {
        const found = String(data.get("text") || "").match(/97[89][\d-]{10,14}|\b\d{9}[\dXx]\b/g);
        if (!found) throw new Error("Aucun ISBN reconnu dans ce texte.");
        await open(["ISBN", ...found].join("\n"), "Liste d'ISBN");
      }), Field({ label: "ISBN", control: isbns, help: "Ces tomes seront marqués possédés. Seuls ceux déjà connus du catalogue sont reconnus." }),
      h("div", {}, Button({ label: "Vérifier la liste", type: "submit" })))),
    work);
}

/** Correspondance des colonnes, aperçu, choix des cas ambigus, confirmation. */
async function Assistant(opened, info, name, { collection, close, redraw }) {
  const base = `/api/transfert/import/${encodeURIComponent(opened.token)}`;
  const described = opened.format === "decrit";
  const own = opened.format === "manakura" || described; // colonnes déjà connues
  const state = { mapping: { ...opened.mapping }, options: { ...opened.options }, choices: {} };
  const host = h("div", { class: "stack", dataset: { testid: "transfert-apercu" } });
  const refresh = async (button) => guard(button, async () => {
    draw(await send(`${base}/apercu`, "POST", { mapping: own ? null : state.mapping, options: state.options, choices: state.choices }, { noQueue: true }));
  });

  const settings = h("div", { class: "stack" });
  if (described) {
    append(settings, [h("h4", { text: `Ce que « ${opened.profile} » lit dans ce fichier` }),
      opened.sample.length ? h("div", { class: "table-wrap", tabindex: "0", role: "group", "aria-label": "Premières lignes lues" }, h("table", { class: "table" },
        h("thead", {}, h("tr", {}, opened.headers.map((x) => h("th", { scope: "col", text: x })))),
        h("tbody", {}, opened.sample.map((row) => h("tr", {}, row.map((x) => h("td", { text: x || "—" }))))))) : Notice({ tone: "warn", text: "Aucune ligne ne suit ce format : voir les erreurs ci-dessous." })]);
  }
  if (!own) {
    append(settings, [h("h4", { text: "Correspondance des colonnes" }),
      opened.profile ? h("p", { class: "small muted", text: `Modèle « ${opened.profile} » appliqué.` }) : null,
      h("ul", { class: "list transfer-columns" }, opened.headers.map((header, i) => h("li", { class: "list-row" },
        h("span", { class: "list-row-main" }, h("span", { text: header }), h("small", { text: opened.sample.map((r) => r[i]).filter(Boolean).slice(0, 3).join(" · ") || "vide" })),
        select({ value: state.mapping[header] || "", "aria-label": `Colonne « ${header} »`, on: { change: (e) => { state.mapping[header] = e.target.value; } } },
          [["", "Ne pas importer"], ...info.fields.map((f) => [f.id, f.label])]))))]);
  }
  append(settings, [h("div", { class: "stack-s" },
    OPTIONS.filter(([id]) => !own || described || id !== "duplicates").map(([id, label]) => Check({ label, checked: state.options[id], onChange: (v) => { state.options[id] = v; } })),
    own ? null : Check({ label: "Sans colonne « Possédé », considérer tous les tomes comme possédés", checked: state.options.default_owned, onChange: (v) => { state.options.default_owned = v; } })),
  h("div", { class: "btn-row" }, Button({ label: "Mettre à jour l'aperçu", icon: "refresh", onClick: (e) => refresh(e.currentTarget) }),
    own ? null : Button({ label: "Enregistrer comme modèle", variant: "ghost", onClick: () => profileDialog(opened, state) }),
    !own && opened.profile ? Button({ label: "Supprimer ce modèle", variant: "ghost", onClick: (e) => guard(e.currentTarget, async () => {
      await send(`/api/transfert/profils?name=${encodeURIComponent(opened.profile)}`, "DELETE", undefined, { noQueue: true });
      toast("Modèle supprimé.", { tone: "success" });
    }) }) : null)]);

  function draw(r) {
    let accepted = !r.incomplete;
    const confirm = Button({ label: r.changes ? `Importer dans « ${name} »` : "Rien à importer", variant: "primary", icon: "upload", attrs: { disabled: !r.changes || !accepted },
      onClick: (e) => guard(e.currentTarget, async () => {
        let done;
        try {
          done = await send(`${base}/confirmer`, "POST", { accept_incomplete: r.incomplete && accepted }, { noQueue: true });
        } catch (error) {
          if (error.status === 409) await refresh(null); // la collection a changé : aperçu refait, à relire
          throw error;
        }
        toast("Import terminé.", { tone: "success" });
        host.replaceChildren(Notice({ tone: "ok", text: `Import terminé : ${done.summary}.` }),
          h("div", { class: "btn-row" }, done.import_id ? undoButton(done.import_id, redraw) : null, Button({ label: "Fermer", variant: "ghost", onClick: redraw })));
        settings.replaceChildren();
        store.load({ force: true }).catch(() => {});
      }) });
    host.replaceChildren(...[
      r.incomplete ? Notice({ tone: "warn", text: "Fichier incomplet : la dernière ligne attendue manque. Il a peut-être été coupé pendant la copie." },
        Check({ label: "Importer quand même les lignes présentes", onChange: (v) => { accepted = v; confirm.disabled = !v || !r.changes; } })) : null,
      ...r.warnings.map((text) => Notice({ tone: "warn", text })),
      h("h4", { text: "Aperçu : rien n'est encore enregistré" }),
      h("ul", { class: "transfer-counts" }, COUNTS.filter(([k]) => r.counts[k]).map(([k, one, many]) => h("li", { text: plural(r.counts[k], one, many) })),
        r.changes || r.counts.same ? null : h("li", { text: "Aucun changement." })),
      Object.keys(r.personal).length ? h("p", { class: "small", text: `Dans les fiches complétées : ${PERSONAL.filter(([k]) => r.personal[k]).map(([k, one, many]) => plural(r.personal[k], one, many)).join(" · ")}.` }) : null,
      r.groups_count ? groups(r) : null,
      lines("Différences conservées telles quelles ici", r.conflicts, r.conflicts_count, "copy"),
      lines("Erreurs", r.errors, r.errors_count, "alert"),
      lines("Lignes non importées", r.unmatched, r.unmatched_count, "x"),
      r.created_count ? h("details", { class: "disclosure" }, h("summary", { text: `Séries, éditions et coffrets créés (${r.created_count})` }),
        h("p", { class: "small", text: r.created.join(" · ") })) : null,
      r.ignored_columns.length ? h("p", { class: "small muted", text: `Colonnes non importées : ${r.ignored_columns.join(", ")}.` }) : null,
      h("p", { class: "small muted", text: "Une copie de la collection est gardée juste avant l'écriture, et l'import peut être annulé." }),
      CollectionTarget({ label: "Importer dans", collection }),
      h("div", { class: "btn-row" }, confirm, Button({ label: "Abandonner", variant: "ghost", onClick: () => { send(base, "DELETE", undefined, { noQueue: true }).catch(() => {}); close(); } })),
    ].filter(Boolean));
  }

  function groups(r) {
    return h("div", { class: "stack-s" },
      Notice({ tone: "warn", text: `${plural(r.groups_count, "édition à confirmer", "éditions à confirmer")} : leurs lignes ne sont pas importées tant que vous n'avez pas choisi.` }),
      h("ul", { class: "list transfer-columns" }, r.groups.map((g) => h("li", { class: "list-row" },
        h("span", { class: "list-row-main" }, h("span", { text: g.label }), h("small", { text: `Ligne ${g.line} · ${g.reason}` })),
        select({ value: state.choices[g.key] || "", "aria-label": `Édition pour « ${g.label} »`, on: { change: (e) => { state.choices[g.key] = e.target.value; } } },
          [["", "À choisir…"], ...g.candidates.map((c) => [c.id, `${c.label} (${plural(c.volumes, "tome")}${c.in_collection ? ", dans la collection" : ""})`]),
            ["nouvelle", "Créer une nouvelle édition"], ["ignorer", "Ne pas importer"]])))),
      h("div", {}, Button({ label: "Appliquer ces choix", icon: "check", onClick: (e) => refresh(e.currentTarget) })));
  }

  const box = h("section", { class: "stack transfer-work", "aria-label": `Import de ${opened.name}` },
    h("div", { class: "row-between" }, h("h3", { text: opened.name }), Tag(described ? `Format « ${opened.profile} »` : own ? "Export ManaKura" : "Autre tableau", { tone: "brand", icon: "database" })),
    h("p", { class: "small muted", text: `${plural(opened.rows, "ligne")} · vers « ${name} »` }), settings, host);
  if (own || Object.values(state.mapping).some((f) => f === "series" || f === "isbn")) await refresh(null);
  else host.replaceChildren(Notice({ text: "Indiquez au moins la colonne de la série ou celle de l'ISBN, puis mettez l'aperçu à jour." }));
  return box;
}

function lines(title, rows, count, ico) {
  if (!count) return null;
  return h("details", { class: "disclosure", open: count <= 10 }, h("summary", {}, icon(ico, "ico-s"), ` ${title} (${count})`),
    h("ul", { class: "transfer-lines" }, rows.map((r) => h("li", {}, h("strong", { text: `Ligne ${r.line} : ` }), r.text)),
      count > rows.length ? h("li", { class: "muted", text: `et ${count - rows.length} de plus` }) : null));
}

function profileDialog(opened, state) {
  const field = input({ name: "name", maxlength: "60", required: true, value: opened.profile || "" });
  Modal({ title: "Enregistrer ce modèle", content: h("div", { class: "stack" }, Field({ label: "Nom", control: field, help: "Réappliqué tout seul à un fichier qui a les mêmes colonnes." })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Enregistrer", variant: "primary", onClick: async (e, m) => {
      const ok = await guard(e.currentTarget, () => send("/api/transfert/profils", "POST", { name: field.value, headers: opened.headers, mapping: state.mapping, options: state.options }, { noQueue: true }));
      if (ok) { m.close(true); toast("Modèle enregistré.", { tone: "success" }); }
    } }] });
}

const undoButton = (id, redraw) => Button({ label: "Annuler cet import", icon: "refresh", size: "small", onClick: async (e) => {
  const button = e.currentTarget;
  if (!await confirmDialog({ title: "Annuler cet import ?", text: "Tout ce qu'il a ajouté sera retiré. Refusé si ces données ont été modifiées depuis.", confirmLabel: "Annuler l'import", cancelLabel: "Garder" })) return;
  await guard(button, async () => {
    await send(`/api/transfert/annuler/${id}`, "POST", {}, { noQueue: true });
    toast("Import annulé.", { tone: "success" });
    await store.load({ force: true });
    redraw();
  });
} });

// ------------------------------------------------------------------ exporter
function exportCard(info, status, collection) {
  const chosen = new Set();
  const csv = (label, params, ico = "download", variant) => Button({ label, icon: ico, variant, onClick: (e) => guard(e.currentTarget, () => download(`/api/transfert/export.csv?${new URLSearchParams(params())}`, "manakura.csv")) });
  const picked = csv("Exporter la sélection", () => ({ series: [...chosen].join(",") }));
  picked.disabled = true;
  const rows = info.series.map((s) => h("li", { dataset: { title: s.title.toLowerCase() } }, Check({ label: `${s.title} (${plural(s.owned, "tome")})`, onChange: (on) => {
    if (on) chosen.add(s.id); else chosen.delete(s.id);
    picked.disabled = !chosen.size;
    picked.lastChild.textContent = chosen.size ? `Exporter la sélection (${chosen.size})` : "Exporter la sélection";
  } })));
  const filter = input({ type: "search", placeholder: "Filtrer les séries", "aria-label": "Filtrer les séries", on: { input: (e) => {
    const q = e.target.value.trim().toLowerCase();
    rows.forEach((li) => { li.hidden = !li.dataset.title.includes(q); });
  } } });
  const owner = !collection || collection.role === "proprietaire";
  return card("Exporter", "Le CSV ManaKura reprend éditions, tomes, exemplaires, lectures, prêts, achats et ventes ; il se réimporte ici ou dans une autre collection sans créer de doublon.",
    h("div", { class: "btn-row" }, csv("Toute la collection (CSV)", () => ({}), "download", "primary"),
      Button({ label: "Classeur Excel", icon: "download", onClick: (e) => guard(e.currentTarget, () => download("/api/export/workbook.xlsx", "collection.xlsx")) }),
      csv("Liste d'ISBN (CSV)", () => ({ format: "isbn" })),
      owner && status.mail ? Button({ label: "Envoyer par e-mail", icon: "mail", onClick: () => mailDialog(status) }) : null),
    h("p", { class: "muted small", text: "La liste d'ISBN convient aux services qui reconnaissent un livre à son code EAN. Les tomes sans ISBN n'y sont pas. Vérifiez chez le service choisi ce qu'il crée ou remplace." }),
    owner && !status.mail ? h("p", { class: "muted small" }, "Pour envoyer le classeur par e-mail : ", h("a", { href: "#/parametres/connecteurs?service=smtp", text: "régler le serveur d'envoi (Connecteurs)" }), ".") : null,
    info.series.length ? h("details", { class: "disclosure" }, h("summary", { text: "Exporter seulement certaines séries" }),
      h("div", { class: "stack-s" }, filter, h("ul", { class: "transfer-pick" }, rows), h("div", {}, picked))) : null);
}

function mailDialog(status) {
  const to = input({ name: "to", type: "email", required: true, multiple: true, value: status.mail_default_to || "", autocomplete: "email" });
  const subject = input({ name: "subject", value: "Ma collection manga", maxlength: "200" });
  Modal({ title: "Envoyer le classeur",
    content: h("div", { class: "stack" }, Field({ label: "Destinataire(s)", control: to, help: "Séparez plusieurs adresses par une virgule." }), Field({ label: "Objet", control: subject })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Envoyer", variant: "primary", icon: "mail", onClick: async (e, m) => {
      const list = to.value.split(/[,;\s]+/).filter(Boolean);
      if (!list.length) { toast("Indiquez au moins une adresse.", { tone: "error" }); return; }
      const ok = await guard(e.currentTarget, () => send("/api/mail", "POST", { to: list, subject: subject.value || "Ma collection manga" }));
      if (ok) { m.close(true); toast("Classeur envoyé.", { tone: "success" }); }
    } }] });
}

function historyCard(info, readOnly, redraw) {
  if (!info.imports.length) return null;
  return card("Derniers imports", "Un import récent peut être annulé tant que ses données n'ont pas été modifiées.",
    h("ul", { class: "list" }, info.imports.map((i) => h("li", { class: "list-row" },
      h("span", { class: "list-row-main" }, h("span", { text: i.label }), h("small", { text: `${dateTime(i.at)} · ${i.summary}` })),
      i.undoable && !readOnly ? undoButton(i.id, redraw) : null))));
}

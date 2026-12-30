/* Navigation « ordinateur » : barre latérale complète, rubriques et sous-écrans visibles en
   permanence, groupes repliables ; Mode magasin et Écarts entre sources en bas. Paramètres s'ouvre par
   la roue de l'en-tête : son menu n'apparaît ici que lorsqu'on y est.

   Mode ordinateur = grand écran ET souris (isDesktop) : une tablette de 1280 px ou plus, au doigt,
   garde le rail ou la barre latérale simple. Classe « is-desktop » sur <html>, posée ici.

   Les listes de sous-écrans reprennent les onglets des pages (collection.js, achats.js, stats.js,
   parametres.js › SECTIONS) : les tenir à jour ensemble. Sur ordinateur, ces onglets de page sont
   masqués (css/base.css) : la barre latérale les remplace. Les groupes de Paramètres et leur ordre
   ne sont écrits qu'ici (SETTINGS_GROUPS) : la liste du téléphone les reprend. */

import { get } from "./api.js";
import { h, icon } from "./ui.js";
import { num } from "./format.js";

const DESKTOP = "(min-width: 1280px) and (hover: hover) and (pointer: fine)";
const desktopQuery = window.matchMedia(DESKTOP);
export const isDesktop = () => desktopQuery.matches;

/** Prévient quand on passe du mode ordinateur au mode tablette/mobile (et inversement). */
export function onDesktopChange(fn) { desktopQuery.addEventListener("change", () => fn(isDesktop())); }

function applyMode() { document.documentElement.classList.toggle("is-desktop", isDesktop()); }
applyMode();
desktopQuery.addEventListener("change", applyMode);

export const SETTINGS_GROUPS = [
  { id: "general", label: "Général", children: [
    { label: "Apparence", path: "/parametres/apparence", also: ["/parametres"] },
    { label: "Notifications", path: "/parametres/notifications" },
    { label: "Collections et comptes", path: "/parametres/collections", also: ["/parametres/compte"] },
    { label: "Mises à jour", path: "/parametres/mises-a-jour", also: ["/parametres/application"] },
  ] },
  { id: "donnees", label: "Mes données", children: [
    { label: "Importer / Exporter", path: "/parametres/transfert" },
    { label: "Sauvegardes", path: "/parametres/sauvegardes", also: ["/parametres/donnees"] },
    { label: "Synchronisation", path: "/parametres/synchro" },
  ] },
  { id: "sources", label: "Sources et prix", children: [
    { label: "Services connectés", path: "/parametres/connecteurs" },
    { label: "Prix et boutiques", path: "/parametres/prix" },
  ] },
  { id: "aide", label: "Aide", children: [
    { label: "Aide et diagnostic", path: "/parametres/aide", also: ["/parametres/rapport"] },
    { label: "Avancé", path: "/parametres/avance" },
  ] },
];

export const TREE = [
  { id: "accueil", label: "Accueil", icon: "home", path: "/" },
  { id: "collection", label: "Collection", icon: "books", path: "/collection", children: [
    { label: "Mes séries", path: "/collection", also: ["/collection/series"] },
    { label: "Prêts", path: "/collection/prets" },
    { label: "Doublons", path: "/collection/doublons" },
    { label: "À vendre", path: "/collection/ventes" },
    { label: "Créateurs suivis", path: "/collection/createurs" },
    { label: "Idées", path: "/collection/idees" },
  ] },
  { id: "lecture", label: "Lecture", icon: "book-open", path: "/lecture", children: [
    { label: "À lire", path: "/lecture" },
    { label: "Pas commencées", path: "/lecture/a-commencer" },
    { label: "Lus récemment", path: "/lecture/historique" },
    { label: "Terminées", path: "/lecture/terminees" },
  ] },
  { id: "achats", label: "Achats", icon: "cart", path: "/achats", children: [
    { label: "Ma liste", path: "/achats", also: ["/achats/liste"] },
    { label: "Envies", path: "/achats/envies" },
    { label: "Budget", path: "/achats/budget" },
    { label: "Plan", path: "/achats/plan" },
  ] },
  { id: "stats", label: "Statistiques", icon: "chart", path: "/stats", children: [
    { label: "Vue d'ensemble", path: "/stats", also: ["/stats/apercu"] },
    { label: "Collection", path: "/stats/collection" },
    { label: "Lecture", path: "/stats/lecture" },
    { label: "Finances", path: "/stats/finances" },
    { label: "Répartition", path: "/stats/genres", also: ["/stats/editeurs", "/stats/auteurs", "/stats/editions"] },
    { label: "Évolution", path: "/stats/temps", also: ["/stats/progression"] },
  ] },
  "sep",
  { id: "magasin", label: "Mode magasin", icon: "store", path: "/magasin" },
  { id: "ecarts", label: "Écarts entre sources", icon: "sync", path: "/parametres/ecarts", badge: "ecarts" },
  { id: "parametres", label: "Paramètres", icon: "settings", path: "/parametres", onlyInside: true,
    groups: SETTINGS_GROUPS, children: SETTINGS_GROUPS.flatMap((group) => group.children) },
];

const OPEN_KEY = "mt4:nav-ouverts";
function readOpen() { try { return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) || "[]")); } catch { return new Set(); } }
function saveOpen(set) { try { localStorage.setItem(OPEN_KEY, JSON.stringify([...set])); } catch { /* indisponible */ } }

const matchesPath = (item, path) => item.path === path || (item.also || []).includes(path);
const groupOf = (item, route) => item.id === route?.route?.nav
  || (item.children || []).some((c) => matchesPath(c, route?.path)) || matchesPath(item, route?.path);

/** Construit la barre latérale complète dans <nav class="app-nav"> ; renvoie update(route). */
/** Dernier état des écarts entre sources (GET /api/sources/diff) : une source synchronisée est-elle
    disponible, et combien d'écarts restent à arbitrer. Mis à jour par buildSidebar (événement mt4:diffs-state). */
let diffs = { available: false, count: 0 };
export const diffState = () => diffs;

export function buildSidebar(nav) {
  const open = readOpen();
  const badges = {};
  const groups = [];
  const tree = h("div", { class: "nav-tree" });
  for (const item of TREE) {
    if (item === "sep") { tree.append(h("hr", { class: "nav-sep" })); continue; }
    const badge = item.badge ? h("span", { class: "nav-badge", hidden: true }) : null;
    if (badge) badges[item.badge] = badge;
    const link = h("a", { class: "nav-tree-link", href: `#${item.path}` }, icon(item.icon), h("span", { class: "grow", text: item.label }), badge);
    // Écarts : entrée affichée seulement si une source synchronisée est disponible (audit 2026-12, R2).
    if (item.id === "ecarts") link.hidden = true;
    if (!item.children) { tree.append(link); groups.push({ item, link }); continue; }
    const rows = (children) => children.map((child) => h("li", {}, h("a", { class: "nav-tree-sublink", href: `#${child.path}`, dataset: { path: child.path } }, child.label)));
    const list = item.groups
      ? h("div", { class: "nav-tree-sub", id: `nav-sub-${item.id}` }, item.groups.flatMap((group) => [
        h("h2", { class: "nav-tree-title", id: `nav-group-${group.id}`, text: group.label }),
        h("ul", { class: "nav-tree-list", "aria-labelledby": `nav-group-${group.id}` }, rows(group.children))]))
      : h("ul", { class: "nav-tree-sub", id: `nav-sub-${item.id}` }, rows(item.children));
    const toggle = h("button", { class: "nav-tree-toggle", type: "button", "aria-controls": list.id, "aria-label": `Afficher ou masquer ${item.label}`,
      on: { click: () => {
        const expanded = toggle.getAttribute("aria-expanded") !== "true";
        if (expanded) open.add(item.id); else open.delete(item.id);
        saveOpen(open);
        setExpanded(expanded);
      } } }, icon("chevron-down"));
    const setExpanded = (expanded) => { toggle.setAttribute("aria-expanded", String(expanded)); list.hidden = !expanded; };
    if (item.onlyInside) toggle.hidden = true;
    const group = h("div", { class: "nav-tree-group", hidden: Boolean(item.onlyInside) }, h("div", { class: "nav-tree-head" }, link, toggle), list);
    tree.append(group);
    groups.push({ item, link, list, setExpanded, group });
  }
  nav.append(tree);

  function update(route) {
    const path = route?.path;
    for (const { item, link, list, setExpanded, group } of groups) {
      // « Écarts » vit dans Paramètres mais a sa propre entrée : seule elle est active sur son adresse.
      const active = path === "/parametres/ecarts" ? item.id === "ecarts" : groupOf(item, route);
      const childHit = Boolean(list) && item.children.some((c) => matchesPath(c, path));
      // Le titre du groupe n'est surligné que si aucun sous-écran ne l'est (ex. fiche d'une série).
      if (active && !childHit) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
      if (!list) continue;
      setExpanded(active || open.has(item.id));
      if (item.onlyInside) group.hidden = !active;
      for (const a of list.querySelectorAll("a")) {
        if (matchesPath(item.children.find((c) => c.path === a.dataset.path), path)) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
      }
      // Petit écran d'ordinateur : la rubrique ouverte reste visible, sans défiler pour rien.
      if (item.onlyInside && childHit) list.querySelector("[aria-current=page]").scrollIntoView({ block: "nearest" });
    }
  }

  // Téléphone et tablette : pas de barre latérale, la pastille va sur la roue des Paramètres.
  const settingsLink = document.getElementById("settings-link");
  const gearBadge = h("span", { class: "nav-badge header-badge", hidden: true });
  settingsLink?.append(gearBadge);
  const ecartsLink = groups.find((g) => g.item.id === "ecarts")?.link;

  /** Écarts à arbitrer (GET /api/sources/diff) : entrée latérale, pastille et état partagé. */
  async function refreshBadges() {
    try {
      const data = await get("/api/sources/diff", { noQueue: true });
      diffs = { available: (data.sources || []).some((s) => s.available), count: data.to_decide || 0 };
    } catch { diffs = { available: diffs.available, count: 0 }; }
    const { available, count } = diffs;
    const label = count ? `${count} écart(s) à arbitrer` : "";
    if (ecartsLink) ecartsLink.hidden = !available && !count;
    if (badges.ecarts) Object.assign(badges.ecarts, { hidden: !count, textContent: count ? num(count) : "", title: label });
    Object.assign(gearBadge, { hidden: !count || isDesktop(), textContent: count ? num(count) : "", title: label });
    window.dispatchEvent(new CustomEvent("mt4:diffs-state", { detail: diffs }));
  }
  refreshBadges();
  window.addEventListener("mt4:sync", () => setTimeout(refreshBadges, 4000));
  window.addEventListener("mt4:diffs", refreshBadges);
  onDesktopChange(refreshBadges);
  return update;
}

# Front 4.0 — conventions

Modules ES natifs, **sans build**, sous CSP stricte (`script-src 'self'; style-src 'self'`).
Design system : `docs/DESIGN-SYSTEM.md`.

## Structure

```
v4/
  main.js            démarrage : hors ligne, coquille (nav, recherche globale, menu ＋), store, routeur
  core/
    api.js           fetch unique (X-Requested-With, 401 → /login, erreurs lisibles, hors ligne)
    store.js         données /api/data + /api/todos, index, états de tome, mutate optimiste, abonnements
    router.js        routes #/…, anciennes ancres, cycle de vie des pages, défilement
    collections.js   liste des collections, collection ouverte, changement de collection, vue « Toutes »
    classes.js       classe d'une collection (fonctions pures) ; class-rules.js : lecture des matrices
    class-tag.js     classe de la collection ouverte, pour l'en-tête
    characters.js    personnages : collections + règles + calcul ; level.js, traits.js, mana-status.js, invocations.js, portrait.js : une chose chacun (règles : docs/personnage)
    nav.js           mode ordinateur (is-desktop), barre latérale complète, pastille des écarts
    diagnostics.js   erreurs JS récentes et contexte du navigateur pour les rapports de bug
    search.js        recherche unifiée (une seule implémentation)
    state.js         état de vue par route (sessionStorage) + défilement
    ui.js            composants (renvoient des éléments DOM)
    calendar.js      calendrier mensuel (MonthCalendar) et bouton Masquer / Afficher (CalendarToggle)
    format.js        euros, dates, pluriels, intervalles
    undo.js          « Annuler » après possédé / retiré (undoToast)
    offline.js       service worker, instantané IndexedDB et file d'écritures par compte, choix à la déconnexion
    local-writes.js  écritures enregistrées d'abord ici, et leur effet sur les données (fonctions pures)
  pages/<nom>.js     une page par module
  classes/*.json     matrices des classes (données, remplaçables sans code)
  css/tokens.css     jetons (couleurs clair/sombre, typo, espaces, rayons, ombres)
  css/base.css       remise à zéro, typographie, coquille
  css/components.css composants
```

Service des fichiers (`app/main.py`, route `/assets/v4/{path}`) : liste blanche par motif —
`css/<nom>.css` (public), `main.js`, `core/<nom>.js`, `pages/<nom>.js`, `classes/<nom>.json` (session requise).
Noms en `[a-z0-9-]` uniquement : **un nouveau dossier ou une autre extension ne sera pas servi**
sans modifier ce motif. Les feuilles sont référencées dans `index.html` (versionnées `?v=`),
les modules par `import` relatif (revalidés à chaque chargement, `Cache-Control: no-cache`).

## Routes

| Fragment | Page | Paramètres |
| --- | --- | --- |
| `#/` | accueil | |
| `#/personnage`, `#/personnage/parcours` | personnage (fiche, étapes ; l'ancien `#/lecture/parcours` y mène) | `tab` |
| `#/collection`, `#/collection/<onglet>` (`idees`) | collection | `tab` |
| `#/serie/<id>`, `#/serie/<id>/<onglet>` (`casting`, `univers`, `infos`) | serie (onglets Tomes · Casting · Univers · Infos) | `id`, `tab` |
| `#/serie/<id>/tome/<vid>` | serie (panneau tome) | `id`, `volumeId` |
| `#/achats`, `#/achats/<onglet>` (`liste`, `envies`, `budget`, `plan`) | achats | `tab` |
| `#/stats`, `#/stats/<section>` | stats | `section` |
| `#/parametres`, `#/parametres/<rubrique>` | parametres | `section` |
| `#/createur/<clé>` | createur | `key` |
| `#/histoire` | histoire (page cachée : cinq appuis sur la version, dans À propos) | |
| `#/decouverte/<anilist_id>` (`?q=`) | decouverte (fiche découverte en ligne) | `id` |
| `#/magasin` (`?scan=1`, `?isbn=`) | magasin | |
| `#/ajout` (`?q=`, `?creer=1` ouvre le formulaire de création) | ajout | |

`params.query` contient la requête (`#/collection?q=lu:non` → `{ q: "lu:non" }`).
Liens : `href("/serie", id, "tome", vid)` ou `href("/collection", { q })`.

## Écrire une page

```js
import * as store from "../core/store.js";
import { getView, setView } from "../core/state.js";
import { PageHead, EmptyState, h } from "../core/ui.js";

export function render(root, params, ctx) {
  const view = getView("ma-page", { q: "", mode: "grille" });      // état restauré au retour
  root.append(h("div", { class: "page" }, PageHead({ title: "Ma page" }), …));
  ctx.setTitle("Titre de l'onglet");
  const off = store.subscribe(() => redraw());                     // données modifiées ailleurs
  return () => off();                                              // nettoyage en quittant
}

// Facultatif : changement de paramètres sur la même page sans tout redessiner
// (ex. ouvrir/fermer le panneau d'un tome). Renvoyer false = render complet.
export function update(params, ctx) { … return true; }
```

- `render` peut être `async` ; le routeur gère l'erreur (carte « Réessayer ») et l'annulation
  si l'utilisateur change de page entre-temps.
- Les données sont **déjà chargées** au premier rendu (`main.js` attend `store.load()`).
- **Fenêtres et Retour** : une `Modal` ou `Sheet` ouverte pose une entrée d'historique (`trackWindow`, router.js). Retour ferme celle du
  dessus ; un lien ou `navigate` les ferme d'abord. Rien à faire dans les pages, sauf depuis `onClose` : `goBack()` au lieu de
  `history.back()`. Une saisie modifiée est demandée avant d'être perdue, sauf par un bouton de `actions` ou avec `keepsDraft`.
- **Défilement** : restauré automatiquement au Retour navigateur (clic sur un lien = haut de page).
  Une page qui affiche par tranches doit mémoriser sa limite (`setView`) pour que la hauteur
  permette la restauration (`savedScroll(key)` donne la position visée).
- **Écrire** : `store.mutate({ apply: () => store.patchVolume(id, {…}), run: () => send(…) })`
  (mise à jour locale immédiate, retour arrière si refus, revalidation en arrière-plan).
- Une page ne lit jamais `fetch` directement : `get`, `send`, `request`, `download` de `api.js`.
- **Serveur muet** : une lecture est abandonnée après 30 s de silence (90 s si le serveur interroge un site), avec une erreur à afficher par
  `ErrorState` et « Réessayer ». Une écriture n'est jamais abandonnée. Un POST qui ne fait que calculer se déclare avec `{ reads: true }`.

## Store (`core/store.js`)

`load({force})`, `revalidate()`, `loadStatus({force})`, `reloadTodos()` ·
`data()`, `todos()`, `status()`, `settings()`, `editions()`, `volumes()` ·
`edition(id)`, `volume(id)`, `volumesOf(editionId)` (triés), `series(id)`, `seriesList()`,
`seriesOfVolume(v)`, `byIsbn(isbn)`, `todoFor(volumeId)` ·
`volumeState(v)` → `{ state: "lu"|"possede"|"manquant"|"commande"|"precommande"|"non-paru"|"autre-edition", owned, read, loaned }`,
`STATE_LABELS` · `patchVolume`, `patchEdition`, `patchSettings`, `mutate` ·
`subscribe(fn, "data"|"todos"|"status")` → désabonnement · `isOffline()`, `snapshotAt()`.

Série agrégée (`series(id)`) : `{ id, title, editions[], main, cover, authors[], kinds[], publishers[],
owned, released, total, missing, upcoming, read, toRead, following, complete, missingCost, valueNew,
rating, status, statusLabel, type, nextRelease, lastAcquired }`.
Champs backend à venir (`order_status`, ledger, lists, preferences) lus s'ils existent, jamais exigés ;
tant que `order_status` manque, « commandé » est déduit d'une ligne de liste d'achats `commande`.

## Recherche (`core/search.js`)

`parse(q)`, `matches(item, q, kind)`, `filter(items, q, kind)` avec `kind` = `volume | edition |
series | suggestion | todo`, `globalSearch(q, {limit})`, `asIsbn(s)`, `normalize(s)`, `HELP`.
Syntaxe : mots (tous requis), `"exact"`, `-exclu`, `champ:valeur`, `champ>n`, `champ<n` ; champs
`editeur auteur genre type statut suivi serie edition etat lu lecture pret coffret note prix tome annee isbn categorie`.
Un ISBN seul est reconnu. **Ne pas réimplémenter de filtre texte dans une page.**

## Composants (`core/ui.js`) — tous renvoient un élément DOM

| Composant | Signature |
| --- | --- |
| `h` | `h(tag, { class, text, on:{evt}, vars:{"--x":v}, dataset, aria-*, … }, ...enfants)` |
| `icon` | `icon(nom, classe?)` — sprite `#i-<nom>` de `index.html` |
| `Button` | `Button({ label, icon, variant: "primary"\|"secondary"\|"ghost"\|"danger", size: "small", href, onClick, type, iconOnly, block, write, attrs })` |
| `guard` | `await guard(bouton, async () => …, { success })` — désactive, attente, toast d'erreur |
| `Tag` | `Tag(libellé, { tone: "read"\|"owned"\|"missing"\|"ordered"\|"unreleased"\|"loan"\|"gold"\|"brand", icon })` |
| `Chip` | `Chip(libellé, { pressed, count, icon, onClick, write })` |
| `Cover` | `Cover({ src, title, number, alt })` — remplacement typographique si absente/en erreur |
| `Meter` | `Meter({ value, max, tone, label })` |
| `Gauge` | `Gauge({ owned, read, total, legend, compact })` — double jauge possession/lecture |
| `VolumeTile` | `VolumeTile(volume, { mode: "collection"\|"lecture", size: "m"\|"s", href, onClick, selected })` |
| `volumeLabel` | `volumeLabel(volume)` — libellé complet (info-bulle, aria) |
| `Legend` | `Legend({ mode, active, onToggle })` — légende unique, filtre si `onToggle` |
| `MangaCard` | `MangaCard(série\|édition, { href, onClick })` ; `seriesBadge(item)` |
| `EmptyState` | `EmptyState({ icon, title, text, action: { label, href\|onClick, icon } })` |
| `ErrorState` | `ErrorState({ title, message, onRetry })` |
| `Skeleton` | `Skeleton({ kind: "cards"\|"lines"\|"tiles", count })` |
| `toast` | `toast(message, { tone: "info"\|"success"\|"error", action: { label, onClick }, duration })` |
| `Modal` | `Modal({ title, content, actions: [{ label, variant, icon, value, onClick(e, modal) }], onClose })` → `{ el, body, close(v), closed }` |
| `Sheet` | même API que `Modal` : panneau latéral (≥ 768 px) / feuille du bas (mobile) |
| `confirmDialog` | `await confirmDialog({ title, text, confirmLabel, danger })` → booléen |
| `Tabs` | `Tabs({ items: [{ id, label, href?, count?, icon? }], current, onChange, label })` |
| `Picker` | `Picker({ label, options: [{ value, label }], value, onChange, icon, prefix })` : choix exclusif replié en un bouton |
| `Segmented` | `Segmented({ options: [{ value, label, icon, iconOnly }], value, onChange, label })` |
| `Menu` | `Menu(ancre, [{ label, hint, icon, href, onClick, danger, current, write } \| "sep"])` ; `current` : choix en cours |
| `CollectionRow` | `CollectionRow()` — seul sélecteur, rangée fixe de la coquille : une puce par collection et « Toutes les collections » ; masquée s'il n'y en a qu'une |
| `CollectionTarget` | `CollectionTarget({ label, collection })` — « Collection : X », à placer avant une écriture |
| `Field` | `Field({ label, control, help, error, full })` + `input()`, `select(attrs, [[v, l]])`, `textarea()` |
| `Switch` / `Check` | `Switch({ label, checked, name, onChange })`, `Check({ label, checked, name, onChange })` |
| `Notice` | `Notice({ tone: "info"\|"warn"\|"ok", text, children }, ...enfants)` |
| `PageHead` | `PageHead({ title, subtitle, actions: [nœuds], back: { href, label } })` |
| `SectionHead` | `SectionHead({ title, action })` |
| `MonthCalendar` (`core/calendar.js`) | `MonthCalendar({ month: "AAAA-MM", events: [{ date, tone: "unreleased"\|"preorder"\|"ordered" }], selected, onSelectDay(iso\|null), onMonthChange(ym), today, compact, label })` ; `CalendarToggle({ shown, onToggle, controls })` |

Formats (`core/format.js`) : `num`, `eur(v, {round})`, `date(iso, {style, year})`, `dateNum`,
`dateTime`, `month`, `relative`, `plural(n, sing, plur)`, `percent`, `ranges`, `bytes`.

## Plusieurs collections (`core/collections.js`)

`collections()`, `hasSeveral()`, `currentCollection()`, `isReadOnly(c)`, `onCollections(fn)` → désabonnement, `loadCollections()`,
`openCollection(id, { force, target })` → `{ opened, why }`, `openTogether()`, `isTogether()`. La liste vient de `GET /api/collections` ; route absente ou en erreur = une seule collection, rien ne s'affiche.

- **Lecture seule** : toute action qui modifie la collection porte `write: true` (Button, Chip, entrée de Menu) ou `"data-write": true`
  (`h()`). `main.js` pose `is-readonly` sur `<html>`, `base.css` masque ; aucun test de rôle dans les pages. `write: "prefs"` pour une préférence
  du compte, figée seulement dans sa propre collection archivée. Formulaire à laisser lisible : `readableForm(form)`.
- **Rangée** : déjà placée par `main.js`, ne pas en ajouter dans une page. Depuis une page, `switchCollection(id)` (`ui.js`) : la collection est lue
  avant d'être affichée, la page et ses filtres sont gardés, rien n'est rechargé.
- **Cache d'une page** : le vider par `onScope(fn)` (`api.js`), sinon il survivrait au changement.
- **Toutes les collections** : `pages/ensemble.js` remplace les pages d'une collection (`setGate`). Aucune écriture n'en part ; celle qui le doit nomme sa collection.
- **Collection visée** : au-dessus de toute action qui écrit en lot (scan, import, vente) :
  `CollectionTarget({ label: "Importer dans" })`. Par défaut, la collection ouverte ; passer `collection` si l'action en vise une
  autre. Invisible avec une seule collection : le placer sans condition. Il est lu une fois, à la création.
- **Lecture seule** : `isReadOnly(currentCollection())` pour masquer une action d'écriture. Le serveur refuse de toute façon.
- **Après avoir créé, renommé, archivé ou partagé** une collection : `window.dispatchEvent(new Event("mt4:collections"))` met la
  rangée à jour.
- **Viewer** : `isViewer()`. Il n'a que `pages/vitrine.js` (`setGate`), Personnage et Profil ; `store.js` lit `/api/vitrine` au lieu de `/api/data`. Une page ajoutée ne s'ouvre pas pour lui.

## Règles CSP

- Aucun `<script>` inline, aucun `on*=` dans le HTML, aucun attribut `style=` (bloqué par la CSP).
- Valeurs dynamiques (largeur de jauge, teinte) : `h(…, { vars: { "--p": 40 } })` ou
  `el.style.setProperty()` (CSSOM, autorisé).
- Préférer `h()` à `innerHTML`. Si un gabarit texte est inévitable : `esc()` sur toute donnée.
- Images : `self`, `https:` et `data:` seulement. Aucune ressource tierce (polices, CDN).

## Accessibilité

- Cibles tactiles **≥ 44 px** (jetons `--tap`, `--control-h`) ; 36 px admis en desktop dense (`btn--small` ≥ 1024 px).
- Focus visible partout (`:focus-visible`, jamais `outline: none` sans remplacement).
- **Jamais d'information par la couleur seule** : un état = forme + icône + texte (Tag, VolumeTile, Legend).
- Un `h1` par page (`PageHead`), titres hiérarchiques ; `aria-current="page"` sur la navigation.
- Modales/panneaux : `<dialog>` modal (piège du focus, Échap, retour du focus natifs).
- Icônes décoratives `aria-hidden` ; bouton icône seul = libellé `sr-only` (option `iconOnly`).
- Contrastes AA vérifiés sur les jetons (voir `docs/DESIGN-SYSTEM.md`).

## Pages

Toutes les pages sont livrées (lots L3–L5 + parité). Une page volumineuse est découpée en modules
frères : `collection-library.js` / `collection-tabs.js`, `serie.js` (fiche) + `serie-tome.js`
(panneau tome) + `serie-editions.js` (éditions, coffrets, tomes locaux) + `serie-infos.js`
(descriptif) + `serie-actions.js` (suivi / achats d'une série non possédée), `achats-*.js`,
`stats-sections.js` (+ `stats-blocks.js` : blocs de la vue d'ensemble personnalisable, préférence `stats_blocks` ; `stats-common.js` : outils et blocs partagés), `accueil-widgets.js`, `personnage-parcours.js`. XP, rangs et parcours : une seule règle, dans `core/mana.js` et `core/journey.js`. Feuilles propres à une page : `css/pages/<nom>.css`.

**Prix d'un tome** (`pages/prix-tome.js`) : `BestPrices` (« à partir de »), `PriceSummary` (fiche), `compareDialog` et
`PriceBlock` (comparaison complète, au moment d'acheter).

**Prix et valeur** (`pages/prix-common.js` + `css/pages/prix.css`) : statuts de relevé (`StatusTag`, `statusHelp`),
source et date d'une valeur, liens externes `rel=noopener`. Utilisés par le mode magasin (« En boutique » :
`GET /api/shops/search`, chargé après le verdict), le panneau tome (« Prix et valeur » : `/api/volumes/{id}/prices`,
cache seul, `?refresh=1` sur demande ; date de sortie et ISBN copiable dans le descriptif), la fiche série
(« Valeur estimée » à côté de « Payé », relevé `POST|GET /api/prices/refresh`), Statistiques › Finances
(« Valeur actuelle par groupe », `pages/achats-valeur.js`, `/api/valuation?group=` ; plus dans Achats › Budget) et Paramètres (barème `price_reference`, `search_url` par
boutique). Payé réel et valeur estimée ne sont jamais additionnés.

**Envies** (`pages/achats-envies.js`, onglet Achats › Envies) : `GET /api/wishlist?sort=priority|release|cost`,
`PriorityBadge` (chiffre + libellé + forme), priorité d'une série `PUT /api/wishlist/series/{id} {wish, priority}`
(l'état d'envie est conservé), d'un tome `PATCH /api/todos/{id}`. `serie-actions.js › WishButton` (« Ajouter à mes
envies ») sur la fiche d'une série non possédée : jamais de suivi ni de possession implicite.

**Couverture par tome** (`serie-tome.js › coverPane`) : adresse https (`PUT /api/catalog/volume/{id} {field:"image"}`)
ou fichier brut (`request(…/cover, {method:"POST", body: fichier})`, 413/415 traduits) ; « Retirer » =
`DELETE /api/volumes/{id}/cover`. Grille de la fiche série : interrupteur « Couvertures des tomes » (`view.covers`).

**Fiche série façon BetaSeries** (besoins D2-D4, D6, D7, C3) : `pages/serie-reference.js` — en-tête
(`ReferenceHead` : note de référence `GET /api/series/{id}/reference` avec crédit « Données : MangaUpdates » et lien,
jamais mêlée à la note personnelle ; statut VO ; badge démographie corrigeable `PUT /api/catalog/series/{id}
{field:"demographic"}` par menu), `Description` (synopsis de la fiche, replié à 4 lignes), `WhereToBuy` (« Où l'acheter » :
`best` de `GET /api/volumes/{id}/prices`, neuf et occasion « à partir de », « Comparer les prix » pour toutes les boutiques ; tome visé
= premier manquant, sinon à paraître, sinon dernier), `ConcordanceBadge` / `Concordance` (`GET /api/series/{id}/concordance` :
« Identique à MangaCollec » ou tableau des écarts ici / MangaCollec), `OtherSites` (`GET /api/series/{id}/external-links`,
Manga-Sanctuary « lien seulement »). `pages/serie-casting.js` — `Casting` (auteurs locaux, équipe et personnages AniList
avec portrait https ou initiales ; connecteur coupé → invitation à l'activer) et `Universe` (`sheet.universe` / `sheet.related`).
Tous ces appels partent **après** le premier affichage (squelettes) : la grille des tomes n'attend rien ; réponses mémorisées 60 s
(`cached`) pour que l'en-tête et l'onglet Infos partagent la même requête.

**Capture de prix** : retirée (audit 2026-12, D2) ; `GET /capture` redirige vers l'accueil.

**Importer / Exporter** : `pages/parametres-transfert.js`, seul écran d'échange (`/api/transfert`) ; y renvoyer par `#/parametres/transfert`.

**Paramètres** : `pages/parametres.js` (rubriques, `SECTIONS` + `HIDDEN` + `ALIASES` ; groupes et ordre dans `core/nav.js` › `SETTINGS_GROUPS`, où toute nouvelle rubrique doit figurer pour s'afficher), `pages/parametres-aide.js` (Aide et diagnostic : rapports, ticket GitHub, diagnostic .zip, informations techniques), `pages/parametres-maj.js` (Mises à jour : serveur, application, être prévenu), `pages/parametres-common.js` (briques communes).

## Collection = possession

La bibliothèque (Collection › Mes séries) et ses compteurs ne prennent que les séries ayant au moins
un tome possédé (`series.owned > 0`). Une série suivie sans tome possédé vit dans **Achats › Envies** (vue « Séries suivies »)
(`pages/achats-suivies.js`) ; la recherche globale la range dans « Suivies ou connues, non possédées ».
Actions explicites sur une série non possédée : `pages/serie-actions.js` (`followKnown`, `purchaseDialog`,
`ownedDialog`, `onlineDialog`, `activeConnectors`). Descriptif de série : `pages/serie-infos.js`.

**Achat en ligne** (`pages/panier.js`) : `onlineBasket(volumes)`, ouvert depuis Achats › Ma liste seulement ; suite dans `orderDialog` puis `receiveDialog`.

**Partage** (`pages/partage.js`) : `GiftShare()` (Achats › Envies › « Partager », choix des articles visibles, PDF, CSV, e-mail, page web) et `CalendarShare()` (Achats › Plan). Un seul emplacement chacun, rien dans Paramètres.

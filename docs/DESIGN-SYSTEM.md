# Design system ManaKura

Marque, logo et ton : [CHARTE-GRAPHIQUE.md](CHARTE-GRAPHIQUE.md).
Implémentation : `app/static/v4/css/tokens.css` (jetons), `base.css`, `components.css`,
composants JS `app/static/v4/core/ui.js` (signatures : `app/static/v4/README.md`).

## 1. Identité

**Une bibliothèque, pas un tableau de bord.** Papier rose pâle, encre prune, orchidée
réservée aux actions ; orange en accent de marque, jamais comme code de statut. Le motif de la tranche de livre reste
présent dans les couvertures, les en-têtes et les jauges. Un dégradé doux est réservé
à l'accueil éditorial et à la connexion, sans effet de verre supplémentaire ni ombre lourde.

Règles :
1. Toute couleur, taille, espace, rayon ou ombre vient d'un jeton. Valeur littérale = refusée en revue
   (seule exception : les pastilles posées sur une couverture, jetons `--on-cover-*`).
2. `--brand` = action, sélection, focus. Rien d'autre (pas pour un état, pas pour un graphique décoratif).
   Les graphiques ont leur propre palette catégorielle `--viz-*` (§2 bis), jamais `--brand`.
3. Le vert (`--st-read`) signifie **lu**, uniquement.
4. Un état = forme + icône + texte ; la couleur ne fait que renforcer (lisible en niveaux de gris).

## 2. Couleurs

| Jeton | Clair | Sombre | Usage |
| --- | --- | --- | --- |
| `--bg` | #faf5f8 | #1f0f1c | fond « papier » |
| `--surface` | #ffffff | #2e1a2a | cartes, panneaux |
| `--surface-2` / `-3` | #f6ebf4 / #ecdcea | #3a2435 / #482f43 | zones secondaires, pistes |
| `--border` | #ead9e6 | #4d3447 | séparateurs décoratifs |
| `--border-strong` | #8a6d85 | #9b7f94 | champs, contours d'état (≥ 3:1, WCAG 1.4.11) |
| `--text` | #450039 | #fbf0f8 | texte |
| `--muted` | #6f5269 | #cfb8c8 | texte secondaire |
| `--brand` / `--brand-ink` | #8f2a90 / #ffffff | #f0a6ee / #1f0f1c | action |
| `--brand-soft` | #f9e6f7 | #552a52 | sélection |
| `--st-read` | #1e7a4c | #5ccf95 | lu |
| `--st-owned` | #3e4a5c | #b4bfd0 | possédé non lu |
| `--st-missing` | #b9321f | #ff8b78 | manquant, erreur |
| `--st-ordered` | #1d5fbf | #80b4ff | commandé, précommandé |
| `--st-unreleased` | #6a6774 | #aaa5b6 | non paru, hors sujet |
| `--st-loan` | #9a5800 | #f0b155 | prêté, avertissement |
| `--st-gold` | #8a6500 | #e9c158 | série complète |
| `--st-*-soft` | 12 % sur `--surface` | 16 % | fonds teintés (Tag, cases) |
| `--on-state` | #ffffff | #1f0f1c | texte sur aplat d'état (sombre : encre foncée, ≥ 7:1) |

Thème : `<html data-theme="light|dark">` posé par `theme.js` ; sans attribut, le thème suit
`prefers-color-scheme`. Le bouton d'en-tête bascule clair ↔ sombre en un clic ; Paramètres › Apparence garde aussi « Automatique ».
Sombre : aucune ombre au repos, séparation par `--border`.

## 2 bis. Palette des graphiques

Une couleur de graphique fait **un seul travail** :

- **État** (lu, à lire, manquant, à paraître, commandé, prêté…) → jetons `--st-*` du §2, avec motif
  (hachures = manquant, points = à paraître) et libellé : le vert ne signifie toujours que « lu ».
- **Identité** d'une série de données (un genre, un éditeur, « tomes ajoutés », « payé ») → palette
  catégorielle `--viz-1` à `--viz-8`, **dans cet ordre fixe**, jamais recyclée : au-delà, la queue est
  regroupée en « Autres » (`--viz-other`, neutre). L'ordre est le mécanisme de sécurité daltonisme.

| Jeton | Teinte | Clair | Sombre | Contraste clair historique | Contraste sombre historique |
| --- | --- | --- | --- | --- | --- |
| `--viz-1` | bleu | #2a72d4 | #468ce8 | 4,7 / 4,3 | 5,1 / 5,6 |
| `--viz-2` | orange | #e0631c | #e8702e | 3,5 / 3,2 | 5,6 / 6,1 |
| `--viz-3` | sarcelle | #0a8fa3 | #14a3b4 | 3,8 / 3,5 | 5,8 / 6,3 |
| `--viz-4` | ambre | #b98000 | #c98f0c | 3,4 / 3,1 | 6,2 / 6,7 |
| `--viz-5` | magenta | #d14592 | #e25aa6 | 4,2 / 3,9 | 5,2 / 5,6 |
| `--viz-6` | violet | #7552e0 | #9a82f2 | 5,2 / 4,8 | 5,7 / 6,2 |
| `--viz-7` | terre | #9c5a2a | #ad6a3a | 5,4 / 4,9 | 4,1 / 4,4 |
| `--viz-8` | rose | #e0679a | #e3739f | 3,2 / 2,9 | 6,0 / 6,5 |
| `--viz-other` | neutre (« Autres ») | #8a8478 | #7d7987 | 3,7 | 4,1 |
| `--viz-wash` | opacité des aires | 14 % | 20 % | — | — |

Validation (OKLab ×100, simulation Machado 2009, outil de validation de palette du guide dataviz) :
toutes les marques ≥ 3:1 sur `--surface` dans les deux thèmes (sur le fond papier `--bg`, `--viz-8`
clair descend à 2,9:1 : les marques sont posées sur des cartes `--surface`) ; luminance OKLCH dans la
bande (clair 0,43–0,78, sombre 0,48–0,70), chroma ≥ 0,10 ; voisins (y compris 8 → 1 pour l'anneau)
écart daltonien (protan/deutan) ≥ 11,4 (cible 8) et écart en vision normale ≥ 16,7 (plancher 15).
Pas de vert ni de rouge francs dans la palette (réservés à « lu » et « manquant ») ; pas d'indigo
proche de `--brand`.

Règles d'usage (implémentées par `app/static/v4/charts.js`, styles `css/pages/stats.css`) :

- **La couleur suit l'entité, pas son rang** : genres et éditeurs prennent leur teinte selon leur rang
  dans toute la collection (`stableColors`, 5 teintes + « Autres ») ; un filtre ne repeint jamais.
- **Démographies** (shōnen, seinen, shōjo, josei, kodomo, autre, inconnu) : ensemble fermé, teintes fixes
  dans cet ordre (`--viz-1` à `--viz-6`), « Inconnu » en `--viz-other` ; une part filtre la page (filtre
  Démographie des Stats) ; bloc masqué si `/api/stats` ne fournit pas `by_demographic`.
- Un graphique à **une seule série** prend une seule teinte (barres classées, histogramme) ; un
  graphique qui montre déjà des entités colorées garde ses barres à l'encre `--st-owned`.
- **Le texte n'est jamais à la couleur de la série** : valeurs et légendes en `--text` / `--muted`,
  l'identité est portée par une pastille, un trait ou la marque elle-même.
- Formes : barres classées horizontales (auteurs, séries, boutiques), anneau ≤ 6 parts ou barre
  100 % (genres, éditeurs, états), histogramme ou aire (temps), jauge circulaire (complétion,
  objectif), chiffre clé + mini-courbe 12 mois. Barres ≤ 24 px, bout arrondi 4 px, écart 2 px entre
  segments, grille en filets pleins. Période en cours = barre hachurée de la même teinte (« partiel »).
- Chaque graphique : résumé `aria-label`, valeurs en texte (légende chiffrée ou « Voir les valeurs »),
  info-bulle au survol, au toucher et au clavier (focus puis ← →, Début, Fin), état vide dessiné
  (pictogramme + phrase).
- Montants : « payé » (réel, plein) et « valeur estimée » (hachuré, étiquette « estimation » + source)
  ne sont jamais additionnés ni présentés comme un seul total.

## 3. Typographie

**Inter** pour les textes et contrôles ; **Nunito** pour les titres et les chiffres.
Deux polices variables sous licence SIL OFL, intégrées dans `app/static/v4/fonts/` (WOFF2,
licences fournies), pré-cachées avec le service worker ; repli sur la pile système.
Aucune police ni image de marque n'est chargée depuis un CDN.

| Jeton | Taille | Usage |
| --- | --- | --- |
| `--fs-xs` | .75rem | tags, méta, légendes |
| `--fs-s` | .875rem | boutons, libellés, corps dense |
| `--fs-m` | 1rem | corps |
| `--fs-l` | 1.2rem | h3, titres de section |
| `--fs-xl` | 1.44rem | h2 |
| `--fs-2xl` | 1.73rem | h1 mobile, grands chiffres |
| `--fs-3xl` | 2.07rem | h1 ≥ 1024 px |

Aucun texte sous 12 px.
Interlignage 1.5 (corps) / 1.2 (titres). Graisses 400 / 600 / 700 uniquement. Titres :
`letter-spacing -.01em` à `-.02em`. Montants, compteurs, numéros de tome :
`font-variant-numeric: tabular-nums` (classe `.num`).

## 4. Espacements, rayons, ombres, gabarits

- Espaces (base 4 px) : `--sp-1` 4 · `--sp-2` 8 · `--sp-3` 12 · `--sp-4` 16 · `--sp-5` 24 · `--sp-6` 32 · `--sp-7` 48.
- Rayons : `--r-s` 6 px (tomes, tags) · `--r-m` 12 px (boutons, champs, couvertures) · `--r-l` 20 px (cartes, modales). `--r-pill` réservé aux Chip et jauges.
- Ombres : `--sh-1` repos · `--sh-2` survol, menus, modales.
- Cibles : `--tap` 44 px ; `--control-h` 44 px (mobile) / 40 px (≥ 1024 px) ; `--control-h-s` 36 px (dense desktop).
- Case de tome `--tile` 44 px.
- Sous 1024 px, liens-titres, légendes, tris et onglets font aussi 44 px de haut (bloc « Cibles tactiles » de `base.css`) ; les jours du
  mini-calendrier gardent 35 px de large sur tablette.

- Téléphone : les filtres d'une page tiennent sur **une rangée** (`.filter-row`, puces `.chip-row`), dessinée en 36 px et touchable sur 44. Le reste va dans un menu ou un volet.

## 5. Navigation (coquille)

| Largeur | Navigation | En-tête |
| --- | --- | --- |
| < 768 px | barre du bas : Accueil · Collection · Lecture · **＋** · Achats · Stats | logo, recherche globale, Personnage, thème, Paramètres (Profil compris, à toutes les tailles) |
| 768–1279 px | rail 88 px (icône + libellé), ＋ en tête | logo + nom, recherche, thème, Paramètres |
| ≥ 1280 px au doigt | barre latérale 264 px, « ＋ Ajouter » en tête | idem |
| ≥ 1280 px **et souris** (mode ordinateur, `core/nav.js`, classe `is-desktop`) | barre latérale complète : Personnage sous Accueil, groupes repliables avec les sous-écrans (Collection, Lecture, Achats, Statistiques), Mode magasin ; onglets de page masqués. Paramètres n'y figure pas : page à part, par la roue | idem |

Mode ordinateur : contenu sur toute la largeur (pas de `--content-max`), barre latérale collante.
Les fiches s'ouvrent en pleine page. Détail d'un tome (≥ 768 px) : carte `.tome-inline` insérée
sous la grille de son édition, case du tome encadrée (`.is-current`) ; < 768 px : `Sheet` du bas.
(Un volet latéral de fiche a été essayé puis retiré le 26/12/2026 à la demande de l'utilisateur.)

**Rangée de collections** (`CollectionRow`) : seul sélecteur, en haut de chaque page sauf dans Paramètres, et fixe au défilement ; un geste change de collection. Invisible tant
qu'il n'existe qu'une collection. Avant un scan, un import ou une vente, `CollectionTarget` rappelle la collection visée, avec
« Lecture seule » le cas échéant.

**Une seule barre de recherche par écran**, celle de l'en-tête. Une page qui a sa propre liste la prend en charge avec `pageSearch()`
(`core/page-search.js`) : libellé et texte d'invite de la page, saisie qui filtre la page, `release()` en la quittant. Ne pas ajouter de champ de
recherche dans une page ; seule exception, le tri d'une liste de choix dans un formulaire (export par séries).

Sans page qui la prenne : titres, auteurs, éditeurs, **ISBN** (tome ouvert directement, ou mode magasin
si absent), syntaxe avancée (`core/search.js`). Raccourci `/`. Le menu ＋ propose : Ajouter une
série · Scanner · Mode magasin · Importer. Contenu centré, largeur max 1 680 px ; en mode ordinateur, toute la largeur.

## 6. Les 8 états de tome

Forme = possession · icône = lecture/prêt · couleur en renfort. Composant `VolumeTile`, légende
unique `Legend` (mêmes formes miniatures), libellé complet en `title` et `aria-label`.

| État (`data-state`) | Forme | Fond | Icône | Libellé |
| --- | --- | --- | --- | --- |
| `possede` — possédé non lu | plein, contour 2 px `--st-owned` | `--st-owned-soft` | aucune (pas de ✓ = non lu) | « Possédé · à lire » |
| `lu` | plein | aplat **`--st-read`**, texte `--on-state` | ✓ à côté du numéro | « Lu » |
| `manquant` (paru) | contour **tireté** 2 px `--st-missing` | transparent | « + » en coin | « Manquant » |
| `commande` | contour **plein** 2 px `--st-ordered` | `--st-ordered-soft` | colis | « Commandé » |
| `precommande` | contour **pointillé** 2 px `--st-ordered` | `--st-ordered-soft` | horloge | « Précommandé · date » |
| `non-paru` (date connue ou non) | contour fin `--border-strong` | **hachures** 45° | calendrier | « Non paru · date / date inconnue » |
| `autre-edition` (même tome possédé dans une autre édition) | contour fin `--st-owned` | transparent | double feuille | « Déjà possédé en « Collector » » |
| prêté (cumulable) | celui de l'état de possession | — | pastille `--st-loan` + flèche sortante | « … · prêté à X » |

**Mode Lecture** (`data-mode="lecture"`) : seul `lu` reste en aplat vert ; possédé non lu =
contour neutre plein sur fond `--surface` ; tout ce qui n'est pas possédé est estompé
(`--st-unreleased`, opacité 50 %). Vérifié automatiquement : 0 tome non lu en vert.

Déduction (`store.volumeState`) : possédé → lu/possédé ; sinon `order_status` du backend
(`precommande`/`commande`), à défaut une ligne de liste d'achats « commandé » ; sinon manquant
si paru ; sinon non paru (`a_paraitre`, `date_inconnue`, `non_suivi`).

## 7. Composants

- **Boutons** : primaire (`--brand`), secondaire (surface + `--border-strong`, défaut), discret (`ghost`), danger (texte `--st-missing`, `--solid` pour une confirmation destructive). Icône 18 px + texte ; icône seule = libellé masqué. Attente : `aria-busy` (indicateur rotatif).
- **Champs** : libellé au-dessus (`--fs-s` 600), aide `--muted` dessous, erreur `--st-missing` + icône ; bordure `--border-strong` ; `Switch` (interrupteur, `role=switch`), `Check`.
- **Tag** (statique) : `--fs-xs` 600, fond `-soft`, texte couleur d'état, **toujours icône + texte** pour un état. **Chip** (interactif, pilule) : filtre, `aria-pressed`, compteur.
- **Couverture** : 2:3, `--r-m`. Absente ou en erreur → couverture typographique : teinte dérivée du titre (`--hue`), initiales, titre, numéro, filets de tranche à gauche.
- **Jauges** : `Meter` (une valeur) ; `Gauge` double possession (encre) / lecture (vert), segmentée par tome jusqu'à 60, légende « 19/20 · lu 18 ».
- **Carte manga** : couverture + pastille d'état sur `rgb(0 0 0/.72)` (Manque N · À jour · Complète ★ · Prêté), titre 2 lignes, double jauge, prochaine sortie. Grille fluide (124 px min mobile, 150 px ≥ 768).
- **Tableaux** : en-têtes `--fs-xs` 600 sans capitales forcées, lignes 44 px, nombres à droite en chiffres tabulaires, filet d'état 3 px à gauche (`td.state-cell[data-tone]`), défilement horizontal dans `.table-wrap`.
- **États** : vide = pictogramme trait (tranches) + phrase + une action primaire ; chargement = squelettes aux dimensions finales (pas de spinner global) ; erreur = carte `--st-missing-soft`, icône, message, « Réessayer ».
- **Toasts** : encre inversée, en bas (au-dessus de la barre mobile), 3 au plus, action facultative (« Annuler »), `role=status` / `alert` pour les erreurs.
- **Onglets** (`Tabs` : rail `--surface-2`, onglet ouvert plein `--brand`, bords estompés quand il en reste), **Segmented** (choix exclusif court, contour `--brand`),
  **Picker** (le même choix replié en un bouton : tri, filtre secondaire), **Menu** (clavier ↑ ↓ Échap).
- **Modal** : formulaires courts et confirmations uniquement. **Sheet** : panneau latéral 480 px (≥ 768) / feuille du bas (mobile) — fiche tome. Les deux sont des `<dialog>` modaux.
- **Notice** : message contextuel (info / avertissement / succès). **Section** : titre + filet vertical d'encre + séparateur.
- **Graphiques** (`charts.js`, §2 bis) : `BarChart` (histogramme ou aire, hauteur 200 px), `HBars`, `StackBar` (barre 100 %, règle graduée), `Donut`, `Ring`, `Sparkline`, `StatTile` (+ mini-courbe), `Split` (budget). Libellés 12 px non mis à l'échelle, valeurs inscrites avec parcimonie, grille `--border`. Couleur : `color: 1..8` (palette `--viz-*`) ou un état (`"read"`, `"missing"`…).
- **Calendrier mensuel** (`MonthCalendar`, `core/calendar.js`) : grille lundi → dimanche, jour = bouton ≥ 40 px avec `aria-label` complet, aujourd'hui cerclé d'encre, sélection `--brand-soft` + contour `--brand`, pastilles d'état (à réserver : hachures + contour `--st-unreleased` ; précommandé : pointillé `--st-ordered` ; commandé : plein `--st-ordered`), légende des seuls états présents. Toujours masquable (`CalendarToggle`, choix mémorisé).
- **Statistiques** : trois couleurs à sens fixe, violet (`color: 6`) collection, vert (`read`) lecture, ambre (`4`) argent ; une palette
  complète seulement pour les parts d'un tout. Chaque série mensuelle porte sa phrase à retenir (`trend`, `trendLead`). Quatre `StatTile` au plus par
  rubrique, le reste en liste (`facts`). Un tome à plusieurs genres ou auteurs : `HBars`, jamais un anneau.
- **Statistiques › Vue d'ensemble** : bandeau `.stats-hero`, puis tableau de bord de blocs choisis, ordonnés et masqués par l'utilisateur (« Personnaliser » : cases, ↑ ↓, glisser-déposer) ; préférence `stats_blocks` de `/api/preferences` (`pages/stats-blocks.js`).
- **Personnage** (`pages/personnage.js`, `css/pages/personnage.css`) : scène prune `--brand-mana` dans les deux thèmes, qui redéfinit les jetons de texte et d'action
  (`--text`, `--muted`, `--brand`…) : les composants posés dessus suivent seuls. Ambiance = deux teintes de la marque par famille de classe (`[data-family]` → `--aura`,
  `--aura-2`), décor seulement. XP en orange et ambre, mana en orchidée et rose ; une jauge a toujours son chiffre en texte. Le vert reste réservé aux tomes lus (quêtes).
- **Portrait** (`core/portrait.js`) : `Portrait({ character, size })`, `s` 48 px, `m` 132 px, `l` largeur du cadre. Un dessin SVG par famille, un débutant à défaut ; décoratif,
  le nom est toujours écrit à côté. Une image (`character.image`) prendra la même place ; en échec, le dessin reste.
- **Radar des caractéristiques** : une seule série, la plus forte valeur touche le bord, les six valeurs et leurs genres en texte à côté.
- **Parcours** : chemin vertical, une borne par étape ; losange ambre pour un rang S, cercle rose pour une potion.
- **Pouvoirs** : cartes prune aux teintes de la famille (`[data-family]`), décor seulement ; médaillon (`.power-emblem`), nom, série d'origine, échelle de E à S ; le rang est toujours écrit. Rang S cerclé d'ambre.
- **Dessins** : `Glyph(fichier, …chemin)` de `core/glyphs.js`, une seule couleur, celle du texte ; toujours un décor à côté d'un mot. Choix et auteurs : `tools/illustrations.py`. Ne pas s'en servir à la place des icônes de l'interface (`icon()`).
- **Mots** : mana = réserve de jeu, jamais d'argent ni de budget ; XP = tomes possédés et lus ; butin = tomes possédés ; pouvoir = ce qu'une série lue apprend (sort, technique ou compétence selon la classe). Aucune récompense, aucun niveau ni félicitation liés à une dépense. Règles : [personnage](personnage/README.md).

## 8. Interactions

Transitions 160 ms (`--dur`, nulles si `prefers-reduced-motion`). Page Personnage : entrée et remplissage des jauges une fois par personnage (moins d'une seconde), lueur lente du portrait ; tout est coupé par `prefers-reduced-motion`. Survol : fond `--surface-2`.
Focus : contour 2 px `--brand` + halo `--focus`. Mise à jour optimiste (le geste répond
immédiatement, retour arrière + toast si le serveur refuse). Retour navigateur = même vue,
mêmes filtres, même position de défilement.

## 9. Contrastes vérifiés (WCAG)

Texte/fond ≥ 4,5:1 pour `--text`, `--muted`, `--brand` et chaque `--st-*` sur `--surface`
et sur leur `-soft` (min. clair 5,3:1, sombre 6,2:1) ; aplats d'état : clair `#fff` ≥ 5,3:1,
sombre `#1f0f1c` ≥ 7,7:1 ; contours de champs et pistes ≥ 3:1. Contrôle automatique : `tests/test_brand_contrast.py`.

## 10. Déclinaison web, PWA et Android
- Logo complet (maison et nom) à partir de 768 px, maison seule au téléphone ; en sombre, version aux lettres éclaircies, sans cartouche.
- Icône PWA (192, 512 et maskable), `favicon.ico` (la maison, 16 à 256), `apple-touch-icon.png` (180, fond opaque), icône adaptative Android et splash natif.
- Les accents `--brand-coral`, `--brand-petal`, `--brand-peach`, `--brand-hero` et
  `--brand-hero-end` sont réservés à l’identité, non aux états métier.
- Connexion, première installation et liste cadeaux publique : `style.css` et `auth.css`, fondés sur les mêmes jetons.
- L'accueil montre trois étagères (derniers ajouts, dernières lectures, dernières sorties) ; les autres widgets s'ajoutent à la demande (0.13.0).
  Les couvertures, la navigation et les interactions existantes sont conservées.
- Nouveau design responsive commun à la WebView Android autonome et au navigateur :
  barre latérale sur ordinateur, navigation basse et cibles de 44 px ou plus sur mobile.

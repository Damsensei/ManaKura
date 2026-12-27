# Audit UX Sakura (26 décembre 2026)

Parcours réel de l'application avec des données fictives : 44 adresses à 390, 768, 1440 et 1920 px, clair et sombre, collection
remplie puis vide, et 17 menus et fenêtres ouverts sur téléphone. Il prolonge l'[audit de décembre](audit-2026-12/README.md), dont
les fusions sont déjà en place ; seuls les points encore ouverts ou nouveaux figurent ici.

**Aucune fonction n'est supprimée et la navigation n'est pas refondue.** Les fusions proposées attendent une validation, sauf celles
marquées « fait ».

## 1. Cartographie

| Entrée | Écrans | Ce qu'on y fait |
| --- | --- | --- |
| **Accueil** `#/` | un seul, personnalisable | chiffres clés, marquer lu, reste à dépenser, quoi acheter, sorties, évolutions |
| **Collection** `#/collection` | Mes séries · Lecture `/lecture` · Prêts `/prets` · Doublons `/doublons` · À vendre `/ventes`¹ · Créateurs suivis `/createurs`¹ · Idées `/idees` | parcourir, filtrer, sélectionner, exporter, prêter, exemplaires |
| Fiche série `#/serie/<id>` | Tomes · Casting · Univers · Infos, et un tome `/tome/<id>` | possession, lecture, achats, prix, éditions, coffrets, avis, corrections |
| Fiche créateur `#/createur/<clé>`¹ | un seul | œuvres, suivi |
| **Achats** `#/achats` | Ma liste · Envies `/envies` · Budget `/budget` · Plan `/plan` | acheter, commander, recevoir, comparer, partager, budget, sorties |
| **Statistiques** `#/stats` | Vue d'ensemble et neuf sections | lecture seule, sauf objectif de lecture et disposition des blocs |
| **＋ Ajouter** (menu) | `#/ajout` · `#/magasin?scan=1` · `#/magasin` · import | ajouter une série, scanner, vérifier en boutique, importer |
| **Paramètres** `#/parametres` | Collection et données · Collections et comptes¹ · Importer / Exporter¹ · Sauvegardes¹ · Synchronisation · Prix et boutiques · Services connectés · Notifications · Apparence · Compte · Aide et diagnostic · Avancé | réglages |
| Écarts entre sources `#/parametres/ecarts` | visible si une source synchronisée est disponible | arbitrer les différences |
| Hors interface | connexion, première installation, liste cadeaux publique, agenda `.ics` | |

¹ Nouveaux écrans, en cours de développement au moment de l'audit : ils n'ont pas encore été audités en détail.

Les mêmes adresses servent sur ordinateur (barre latérale dépliable), tablette (rail) et téléphone (barre du bas et onglets), dans
le navigateur comme dans l'application Android. Différence voulue : pas de rubrique Compte dans l'application.

## 2. Vrais doublons

La même chose, faite à deux endroits, sans que le contexte le justifie.

| Nº | Doublon | Emplacement canonique | Fusion sans perte | État |
| --- | --- | --- | --- | --- |
| D1 | Import dans « Collection et données » **et** « Importer / Exporter » | Paramètres › Importer / Exporter | Reprendre fichier CSV ou Excel, liste d'ISBN, création des séries inconnues, historique. Garder l'adresse `/parametres/donnees` comme alias | **Fait** : les anciennes cartes sont retirées, l'adresse reste pour les sauvegardes |
| D2 | Export dans les deux mêmes rubriques | Paramètres › Importer / Exporter | Reprendre CSV, classeur Excel complet et envoi par e-mail | **Fait** |
| D3 | Sauvegarde et restauration dans « Collection et données » **et** « Sauvegardes » | Paramètres › Sauvegardes | Reprendre sauvegarde `.json`, restauration `.json`, base complète `.db`. La rubrique « Collection et données » disparaît alors du menu | À faire dès que le nouvel écran couvre tout |
| D4 | « Mettre en vente » et « Vendu… » dans Doublons **et** l'onglet À vendre | Doublons pour gérer un exemplaire, À vendre pour vendre | Doublons garde « Mettre en vente » et renvoie vers À vendre pour enregistrer la vente : un seul formulaire de vente | Lot ventes |
| D5 | « Payé par mois » dessiné quatre fois : Achats › Budget, Vue d'ensemble, Finances, Temps | Statistiques › Finances | Budget garde ses 12 mois (il montre le dépassement). Retirer celui de Temps au profit d'un lien vers Finances | À valider |
| D6 | Deux façons de reporter un changement ailleurs : « Écarts entre sources » **et** « À reporter ⇄ » (Avancé) | Écarts entre sources | Réserver ⇄ aux outils sans connecteur et ne plus y créer de ligne pour une source synchronisée | À valider |
| D7 | Mise à jour de l'application dans Aide et diagnostic, téléchargement de l'APK dans Synchronisation | Aide et diagnostic pour les versions | Synchronisation ne garde que l'association et un lien | Lot Android |
| D8 | Feuille de style de l'ancienne interface (49 Ko, environ 500 règles) chargée par la connexion et la liste cadeaux | `v4/css/tokens.css` | Remplacée par une feuille courte fondée sur les jetons | **Fait** |

## 3. Raccourcis et vues à garder

| Sujet | Où | Pourquoi ce n'est pas un doublon |
| --- | --- | --- |
| Scanner, Mode magasin | menu ＋, Achats, Ajouter, barre latérale | même écran, atteint depuis le geste en cours |
| Comparer les prix | liste, envies, fiche série, fiche tome | même fenêtre, tome différent |
| Reste à dépenser | Accueil, Ma liste, Budget, Mode magasin | même calcul serveur ; le chiffre est utile au moment de décider |
| À lire | bloc d'accueil, filtre de la bibliothèque, onglet Lecture | aperçu, filtre, outil de lecture |
| Prêter | fiche tome, onglet Prêts | un tome précis, ou plusieurs pour une personne |
| Sorties | Accueil (14 jours), Plan (12 mois), agenda | horizon différent |
| Chiffres de la Vue d'ensemble | repris dans les sections | tableau de bord choisi par l'utilisateur, chaque bloc renvoie à sa section |
| Recherches | en-tête, bibliothèque, Ajouter, Mode magasin | tout, filtrer l'écran, créer, vérifier un achat. Même analyse de saisie (`core/search.js`) |
| Auteurs | Statistiques, Casting, Créateurs suivis | chiffres, équipe d'une œuvre, veille |
| Priorité | série, envie, article de liste | objets différents ; voir P4 pour les libellés |
| Webhook et serveur d'envoi | Services connectés ; choix des alertes dans Notifications | connexion d'un côté, usage de l'autre, liens croisés en place |

## 4. Propositions

Effort : S < ½ jour, M ≈ 1 à 2 jours, L au-delà. Impact web et mobile identique sauf mention.

| Nº | Prio | Proposition | Justification | Effort | Critères d'acceptation |
| --- | --- | --- | --- | --- | --- |
| P1 | Haute | Terminer D3 (D1 et D2 faits) | Deux écrans proposent les mêmes boutons | S | Toutes les actions de l'ancienne rubrique accessibles en un écran ; anciennes adresses redirigées |
| P2 | Haute | Grouper les 12 rubriques de Paramètres sous trois intertitres : Ma collection, Connexions, Application | La liste dépasse un écran de téléphone | S | Mêmes rubriques et adresses ; trois titres lus par un lecteur d'écran |
| P3 | Haute | Doublons : lister tous les exemplaires depuis le serveur | L'écran ne montre que ceux avec un prix ou une revente, et ceux ajoutés depuis l'appareil ; il le dit en bas de page | S | Même liste sur deux appareils |
| P4 | Moyenne | Préciser « Priorité de la série » et « Priorité d'achat » | Trois réglages portent le même mot | S | Chaque champ nomme son objet |
| P5 | Moyenne | Remplacer « Retirer de la collection » en bouton direct par une entrée du menu ⋯ sur téléphone | Action rare, à côté de « Marquer lu » | S | « Annuler » toujours proposé |
| P6 | Moyenne | Achats › Ma liste : garder un bouton principal, ranger le reste dans ⋯ | Cinq boutons avant le premier article à 390 px | S | Premier article visible sans défiler |
| P7 | Moyenne | Statistiques : regrouper Auteurs, Éditeurs, Genres, Éditions dans « Répartitions » | Quatre tableaux identiques, dix onglets sur téléphone | M | Adresses actuelles conservées |
| P8 | Moyenne | Rappel de sauvegarde sur l'accueil d'un téléphone sans serveur | Désinstaller l'application efface la collection | S | Affiché seulement sans sauvegarde récente ; masquable |
| P9 | Basse | D5 et D6 | Moins de chemins à comprendre | S puis M | Aucun chiffre ni report perdu |
| P10 | Basse | Dates et prix de la liste cadeaux publique au format français | Affiche « 2026-12-06 » et « 7.20 € » | S | « 6 déc. 2026 » et « 7,20 € » |
| P11 | Basse | Retirer `app/static/icon.svg` | Ancien logo, plus référencé | S | Aucun lien mort |

### Libellés qui gagneraient à devenir génériques

MangaTrack aura d'autres connecteurs. Libellés actuels, inchangés en attendant une validation :

| Où | Aujourd'hui | Proposé |
| --- | --- | --- |
| Première installation | « Pseudo MangaCollec » | « Source connectée (facultatif) », choix du connecteur puis pseudo |
| Fiche série | « Identique à MangaCollec », « N écarts avec MangaCollec », « Comparaison avec MangaCollec », colonne « MangaCollec » | « Identique à vos sources », « N écarts avec vos sources », « Comparaison avec vos sources », une colonne par source |
| Ajouter une série | « Lien MangaCollec d'une série », « Série suivie depuis MangaCollec » | « Lien d'une source connectée », « Série suivie depuis <source> » |
| Recherche de l'en-tête | « Chercher « … » sur MangaCollec » | « Chercher sur <source> », une ligne par connecteur qui sait chercher |
| Avancé › Report | jeton `{mangacollec}` | `{source}`, l'ancien restant accepté |

Restent nommés : l'interrupteur et le pseudo du connecteur dans Services connectés, qui désignent ce service.

## 5. Contrôle visuel : ce qui a été corrigé

| Constat | Correction |
| --- | --- |
| Connexion et première installation en sombre : bouton et focus bleus de l'ancienne interface | Violet Sakura des jetons |
| Liste cadeaux publique : ancienne charte | Polices, couleurs et boutons Sakura, clair et sombre |
| Texte indicatif des champs trop pâle en sombre | `--muted` partout |
| Espace presque invisible dans les titres (« Àlire ») | Espacement des mots ajusté, police et tailles inchangées |
| Liens-titres, légendes et en-têtes de tri de 21 à 36 px de haut au doigt | 44 px au moins sous 1024 px, sans déplacer la mise en page |
| Textes de 10 à 11,7 px | 12 px au moins |
| Onglet ouvert hors de l'écran sur téléphone | Amené au centre de la barre |
| Page introuvable sans titre principal | Titre ajouté |
| Favicon d'une seule taille, pas d'icône iOS dédiée | `favicon.ico` 16/32/48 et `apple-touch-icon` 180 px |

Exceptions assumées : jours du mini-calendrier de 35 px de large sur tablette (44 px de haut, sept colonnes) et vignettes de 34 px de
Lecture, doublées par le titre qui mène au même endroit.

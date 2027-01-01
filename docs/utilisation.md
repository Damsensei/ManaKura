# Utilisation

Guide des écrans de ManaKura. Ils sont les mêmes dans le navigateur, sur ordinateur ou téléphone, et dans l'application Android.
Installer l'application ou l'associer à un serveur : [Sur téléphone](MOBILE.md). Installer le serveur : [Installation](installation.md).

| Je veux… | Aller à |
| --- | --- |
| Commencer ma collection | [Démarrer](#démarrer) |
| Retrouver un titre, un tome, un ISBN | [Rechercher](#rechercher) |
| Parcourir, marquer lu, prêter | [Collection](#collection) |
| Savoir si j'ai déjà un tome en librairie | [Mode magasin](#mode-magasin) |
| Acheter, commander, tenir un budget | [Achats](#achats) |
| Comprendre un prix affiché | [Prix et valeur](#prix-et-valeur) |
| Voir mes chiffres | [Statistiques](#statistiques) |
| Suivre un auteur | [Créateurs suivis](CREATEURS.md) |
| Vendre un double | [Doublons et ventes](VENTES.md) |
| Partager, ou tenir plusieurs collections | [Comptes, collections et partage](COLLECTIONS.md) |
| Importer ou exporter | [Importer / Exporter](#importer--exporter) |
| Sauvegarder | [Sauvegardes](#sauvegardes) |
| Relier un site ou un service | [Connecteurs](#connecteurs) |
| Signaler un problème | [Aide et diagnostic](#aide-et-diagnostic) |

## Démarrer

Trois façons de remplir la collection, à combiner :

- **Ajouter une série** : ＋ › Ajouter une série. Cherchez le titre. S'il n'est pas connu, créez la série : le titre et les tomes
  possédés (« 1-5, 7 ») suffisent.
- **Scanner** : ＋ › Scanner, puis visez le code-barres au dos du tome, ou saisissez son ISBN. Pour toute une étagère, activez
  [Inventaire](#inventaire).
- **Importer** : ＋ › Importer, avec un fichier CSV ou Excel, ou une liste d'ISBN ([guide](ECHANGES.md)).

ManaKura fonctionne sans aucun service externe. Vous en activez si vous le souhaitez, un par un, dans
Paramètres › Connecteurs.

**La collection ne contient que ce que vous possédez.** Suivre une série ou l'ajouter aux envies ne l'y fait pas entrer : elle
reste dans Achats › Envies jusqu'au premier tome.

## Se repérer

| Écran | Menu |
| --- | --- |
| Téléphone | barre du bas : Accueil, Collection, Lecture, ＋, Achats, Stats ; Paramètres en haut à droite ; onglets en haut de page |
| Tablette | les mêmes entrées dans une barre à gauche |
| Ordinateur | barre latérale : chaque groupe se déplie sur ses écrans, avec Mode magasin et, si une source synchronisée est active, Écarts entre sources ; Paramètres par la roue en haut à droite, sur une page à part |

Le retour du navigateur ramène au même endroit, avec les mêmes filtres.

Avec plusieurs collections, une rangée en haut de l'écran passe de l'une à l'autre d'un geste, ou les réunit : [Toutes les collections](COLLECTIONS.md#toutes-les-collections).

### Hors ligne

La dernière copie de la collection reste consultable. Lecture, possession, suivi et liste d'achats s'enregistrent d'abord sur l'appareil, puis partent vers le
serveur : même avec un réseau lent ou absent, l'écran n'attend pas. Un changement refusé par le serveur est annulé et signalé.
Ces modifications sont rangées par compte : une autre personne qui se connecte sur le même navigateur ne les voit pas et ne les envoie pas.
Le budget, le plan, les prix et les ventes ont besoin du serveur. Dans l'application Android, tout est sur le téléphone : seules les recherches en
ligne demandent une connexion.

## Accueil

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/accueil-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : accueil, derniers ajouts et dernières lectures" src="images/accueil-telephone-clair.png" width="280">
</picture>

Trois étagères, et rien d'autre : **derniers ajouts**, **dernières lectures** et **dernières sorties** de vos séries suivies.

**Ajouter un widget** ouvre la liste de tout ce que l'accueil peut montrer en plus. Chaque ajout, retrait ou changement d'ordre s'applique aussitôt ;
« Revenir à l'accueil simple » annule tout.

| Famille | Widgets |
| --- | --- |
| L'essentiel | chiffres clés (séries, tomes possédés, à lire, manquants, à paraître) |
| Lecture | personnage et son mana, que lire ?, continuer ma lecture, reste à lire |
| Budget et achats | reste à dépenser, engagé, quoi acheter |
| Compléter ma collection | séries presque complètes, manquants et leur coût, prochaines sorties avec un petit calendrier, nouvelles éditions |
| Suivi | priorités et favoris, dernières évolutions |

## Rechercher

Une seule barre, en haut de l'écran (raccourci `/`), s'adapte à la page ouverte :

| Page | Ce que fait la barre |
| --- | --- |
| Collection › Mes séries | filtre la bibliothèque |
| Collection › Créateurs suivis | filtre vos créateurs suivis et propose les autres créateurs de vos séries |
| Collection › À vendre | filtre les exemplaires |
| Lecture | filtre la liste affichée |
| Ajouter une série | cherche le titre à ajouter |
| Mode magasin | cherche un ISBN ou un titre (touche Entrée) |
| Partout ailleurs | propose séries, tomes, auteurs, éditeurs et ISBN |

Dans Mes séries, « Chercher … partout » élargit la recherche au catalogue, aux créateurs et à la recherche en ligne.
Accents et majuscules sont ignorés ; tous les mots doivent correspondre.

**Un tome précis** s'écrit comme on le dit : `boruto tome 4`, `naruto t12`, `vol. 3`, `n°4`.

| Syntaxe | Effet | Exemple |
| --- | --- | --- |
| `"…"` | expression exacte | `"one piece"` |
| `-…` | exclure | `-statut:terminée` |
| `editeur:` `auteur:` `genre:` `type:` | sur la fiche | `editeur:kana genre:seinen` |
| `statut:` `suivi:` | parution, suivi | `statut:cours` |
| `etat:` | possédé, manquant, à paraître | `etat:manquant` |
| `lu:` `lecture:` `pret:` | lecture et prêts | `lu:non` |
| `edition:` `coffret:` | éditions et coffrets | `edition:collector` |
| `serie:` `isbn:` `annee:` | titre, code, année de parution | `annee:2025` |
| `note` `prix` `tome` suivis de `>` ou `<` | comparaison | `note>7 prix<8` |

Dans Mes séries, le bouton d'aide (ⓘ) rappelle ces formes.

## Collection

### Mes séries

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/collection-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : mur de couvertures de la collection" src="images/collection-telephone-clair.png" width="280">
</picture>

- **Affichage** : par séries ou par tomes ; Immersif, Grille, Compact, Liste détaillée ou Tableau ; ordre de tri. En Tableau, vous
  choisissez les colonnes et pouvez l'exporter en Excel ou l'envoyer par e-mail, avec les filtres en cours.
- **Filtres** : possession, lecture, éditeur, genre, prêts, favoris… Les filtres actifs s'affichent au-dessus de la liste ; « Tout
  effacer » les retire. Un filtre peut être enregistré sous un nom. Sur téléphone, Filtres, filtres rapides et Affichage tiennent sur une rangée qui défile.
- **Sélectionner** : agir sur plusieurs séries ou tomes à la fois.

### Reconnaître l'état d'un tome

La forme dit si vous l'avez, l'icône dit si vous l'avez lu. La couleur ne fait que renforcer.

| Case | Signification |
| --- | --- |
| pleine | possédé, à lire |
| pleine avec ✓ | lu |
| contour tireté avec + | manquant |
| contour plein avec un colis | commandé |
| contour pointillé avec une horloge | précommandé |
| hachurée | pas encore paru |
| double feuille | déjà possédé dans une autre édition |
| flèche sortante | prêté |

### Fiche d'une série

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/fiche-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : en-tête d'une fiche série, progression, dépenses et valeur estimée" src="images/fiche-telephone-clair.png" width="280">
</picture>

Quatre onglets : **Tomes**, **Casting**, **Univers** (hors-séries, séries dérivées, autres titres des mêmes auteurs), **Infos** (résumé,
votre note et votre avis). Le mode **Collection** montre ce que vous avez, le mode **Lecture** ce que vous avez lu.

Toucher un tome ouvre son détail, sous la grille sur grand écran, dans un volet sur téléphone :

- **Marquer possédé, marquer lu**, ou « Marquer ce tome et les précédents » ;
- **Mon exemplaire** : prix payé, date, boutique, état, particularités, emplacement, note ;
- **Prêter** : à qui, puis « Rendu » ;
- **Exemplaires** : un deuxième exemplaire du même tome ;
- **Changer la couverture** et **Corriger** : vos corrections l'emportent toujours sur les sources.

Sous les tomes, « Outils de l'édition » marque une plage de tomes, fixe un prix unitaire, ajoute un tome ou crée un coffret ;
« Créer une autre édition » sert aux perfect, collector et rééditions.

**Un tome vient de sortir et n'est pas dans la fiche ?** « Outils de l'édition » › « Nouveau tome » : son numéro, ou plusieurs (« 13-15 »).
Date, ISBN et prix payé sont facultatifs. Cela marche aussi pour une série venue d'une source connectée, même quand cette source ne
répond plus. Quand elle cite à son tour ce tome, ManaKura réunit les deux et garde tout ce que vous aviez noté : exemplaires, achats,
prêts, lecture, notes, couverture. Seule la date de sortie devient celle de la source.

S'il y a un doute (ISBN ou titres différents, tome sans numéro, achat ou prêt noté des deux côtés), rien n'est réuni : la carte « Éditions » de la fiche
vous demande si c'est le même tome. Un ISBN inconnu scanné en magasin ne s'ajoute pas directement à une édition : passez par la fiche.

**Un tome ajouté par erreur ?** Touchez-le, puis « Supprimer ce tome ». La confirmation énumère ce qui part avec lui : possession,
exemplaires, lecture, note, listes, et ses dépenses, retirées du budget. « Annuler » le remet tout de suite avec tout son contenu ;
passé ce message, c'est définitif. Un tome prêté ou dont un exemplaire est vendu est refusé : enregistrez d'abord le retour, ou annulez la vente.
Un tome venu d'une source connectée ne se supprime pas. Avec l'application Android, le tome disparaît aussi de l'autre appareil au
prochain échange ; si vous l'y avez modifié entre-temps, ManaKura vous demande lequel des deux choix garder.

**Déplacer vers une autre collection** (menu ⋯) emporte la série avec tout ce que vous y avez noté ([détail](COLLECTIONS.md#déplacer-des-séries)).

**Retirer une série** (menu ⋯) la masque, avec son retour possible. « Supprimer définitivement » n'existe que pour une série
que vous avez créée.

### Prêts, doublons, ventes, créateurs, idées

- **Prêts** : qui a quoi, depuis quand. « Prêter des tomes » en prête plusieurs d'un coup.
- **Doublons** : exemplaires en plus, et séries possédées en plusieurs éditions.
- **À vendre** : doubles mis en vente, ventes et recette. La dernière copie d'un tome et une copie prêtée ne se vendent pas ([guide](VENTES.md)).
- **Créateurs suivis** : nouvelles œuvres des auteurs que vous suivez ([guide](CREATEURS.md)).
- **Idées** : séries aimées par les lecteurs des vôtres (demande le service AniList) et suggestions du catalogue connu.

## Lecture

Tout ce qui se lit, sans le reste de la collection.

- **À lire** : « Que lire ? » propose au hasard une série possédée dont aucun tome n'est lu ; puis votre pile, dans l'ordre que vous voulez, et les
  séries en cours. « Lu : t.N » coche le prochain tome ; le menu ⋯ contient « Lu jusqu'au… », pour en cocher plusieurs d'un coup,
  et « Retirer une lecture… », pour remettre un tome « à lire » sans le sortir de la collection.
- **Pas commencées** et **Terminées** : les séries que vous possédez, avec un filtre par titre.
- **Lus récemment** : vos lectures datées, jour par jour ; la croix d'une ligne retire une lecture.

## Personnage

Chaque collection est un personnage. Sa fiche réunit son portrait, son nom, son titre, son niveau, son mana, ses caractéristiques, ses pouvoirs, ses quêtes et son parcours.

- **Nom** : le crayon donne au personnage un nom à lui, différent de celui de la collection. Sans nom, c'est celui de la collection qui s'affiche.
- **Portrait** — Ouvrez le crayon près du nom, cochez « Style féminin » ou décochez cette case pour le style masculin, puis enregistrez. Ce choix suit la collection et reste valable si la classe change.
- **Changer de personnage** : touchez-en un autre sous la scène. « Toutes les collections » les montre tous.
- **Portrait** : un dessin selon la famille de la classe.
- **Titre** : la classe, déduite des démographies et des genres des séries. « Pourquoi ce titre ? » l'explique.

Chaque tome possédé apporte **1 XP**. Sa première lecture ajoute **2 XP**. Une relecture ne change rien. Le niveau 100 commence à **3 000 XP**. Ensuite, chaque tranche de 150 XP ajoute un rang d’Ascendance, sans limite.

Les séries façonnent la voie du personnage. Après un import, la fiche tient compte de toute la collection. Au niveau 100, « Consacrer cette voie » fixe le titre, la classe et la famille du portrait. « Renaissance » permet de prévisualiser puis de confirmer une nouvelle voie en conservant les chapitres précédents, les lectures et les distinctions.

Chaque nouveau tome consomme du mana. La lecture donne de l’expérience et laisse la jauge inchangée. À zéro, chaque tranche supplémentaire de 50 % entamée correspond à une potion. Le mana revient le premier jour du mois. Le parcours signale le repos uniquement après un mois actif.

**Pouvoirs** : chaque série commencée en apprend un, appelé sort, technique, compétence ou pouvoir selon la classe. Les rangs E, D, C, B et A commencent à 1, 2, 3, 6 et 11 tomes lus. Une édition terminée ou arrêtée, entièrement possédée et lue, atteint directement S.

Les cinq plus forts sont en haut. **Grimoire** ouvre tous les autres : touchez-en un pour voir ce qu'il devient de E à S et les séries qui l'ont appris. La fiche propose jusqu’à trois quêtes et suit trente hauts faits.

**Caractéristiques** : « Sur quoi se basent-elles ? » donne le sens de chacune et les genres qui la nourrissent. Un tome lu vaut 1 point, partagé entre les genres de sa série.

Un tome lu mais non possédé (emprunté, vendu) ne compte pas. Sans aucun tome possédé et lu, la série n'a pas de rang. Toutes les règles, les tables et les illustrations :
[le personnage en détail](personnage/README.md).

**Tout le parcours** montre ce que la collection a vécu, mois par mois. La « voie » est la démographie de plus de la moitié de vos tomes lus ; « Voie libre » en dessous de
10 tomes lus ou sans majorité. Viennent ensuite les étapes, de la plus récente à la plus ancienne :

- plusieurs séries arrivées le même jour, après un import par exemple, tiennent sur une ligne ; la toucher montre leurs noms ;
- une étape dont la date est inconnue est rangée tout en bas, « Avant le début du parcours » ;
- chaque étape porte le jour où vous avez fait le geste, pas une date saisie pour le passé ;
- un geste annulé ou un tome retiré disparaît du parcours ;
- dans une collection que plusieurs comptes gèrent, les lectures sont celles de la collection, pas d'une personne.

## Mode magasin

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/magasin-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : mode magasin, barre de recherche en haut, bouton Scanner, aide et panier du jour" src="images/magasin-telephone-clair.png" width="280">
</picture>

En librairie, en convention ou sur un salon : savoir en quelques secondes si vous avez déjà un tome et s'il rentre dans le budget.

1. **Scannez** le code-barres, ou tapez l'ISBN ou « titre tome N ».
2. **Lisez la réponse** : Déjà possédé, Il vous manque, Déjà commandé, Déjà précommandé ou Pas encore paru.
3. **Ajoutez au panier** pour voir le total, le port et ce qu'il restera du budget.
4. Après la caisse, **« J'ai acheté ces tomes »** : ils entrent dans la collection au prix payé.

Dans le navigateur, le scan par caméra dépend de l'appareil : s'il n'est pas pris en charge, saisissez les 13 chiffres sous le
code-barres. Le panier reste sur l'appareil et s'efface à la déconnexion.

### Inventaire

Pour enregistrer une étagère déjà achetée : activez **Inventaire**, puis scannez les tomes à la suite. Chaque tome connu est marqué
possédé, sans dépense. « Annuler » défait un ajout.

## Achats

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/achats-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : budget du mois et liste d'achats" src="images/achats-telephone-clair.png" width="280">
</picture>

### Ma liste

Les tomes à acheter et les commandes en cours, avec priorité, prix prévu et boutique.

**Un achat en ligne**, du panier à l'étagère :

1. **Acheter en ligne** : cochez les tomes et choisissez la boutique. ManaKura ouvre les pages ; c'est vous qui commandez.
2. **J'ai commandé** : boutique, port, référence. Les tomes passent dans « Commandé » et leur montant est engagé.
3. **Confirmer la réception** : cochez ce qui est arrivé. Les tomes entrent dans la collection et la dépense est enregistrée.

ManaKura ne se connecte jamais à votre compte marchand et ne commande rien à votre place.

### Envies

Ce que vous aimeriez avoir, hors collection : séries en envie, tomes, et **séries suivies** sans tome possédé.

- **Alerte occasion** : un prix maximal pour un tome ou une série. Quand une occasion relevée est à ce prix ou moins, elle est signalée
  dans la liste et sur Discord s'il est relié. Le neuf n'alerte pas : son prix est fixé par l'éditeur.
- **Partager** : une liste cadeaux en PDF, en CSV, par e-mail, ou sur une page web secrète que vous pouvez désactiver. Elle reprend les tomes
  « À acheter » de Ma liste.

### Budget

**Reste à dépenser** = budget du mois − payé − engagé (commandes et précommandes pas encore payées). Les sorties prévues sont
indiquées à part. Le budget peut être strict, reporter le reste d'un mois sur l'autre, et se compléter d'un budget annuel, par série ou
exceptionnel. Le **registre des dépenses** garde ce que vous avez réellement payé.

### Plan

- **Sorties à venir** : par mois ou sur un calendrier, avec leur coût face au budget.
- **À acheter ce mois-ci** : une proposition qui tient dans le budget, chaque choix étant expliqué. Quatre stratégies : Équilibré,
  Sorties d'abord, Compléter, Économies. « Découverte » propose des premiers tomes de séries que vous n'avez pas.
- **Recevoir les sorties** : abonnement pour votre agenda (.ics) ou envoi sur Discord. L'adresse d'agenda est secrète et révocable.

Un tome déjà possédé dans une autre édition n'est ni compté comme manquant ni proposé.

## Prix et valeur

**Payé** est ce que vous avez réellement dépensé. **Valeur estimée** est un ordre de grandeur. Les deux ne sont jamais additionnés.

Pour estimer un tome, ManaKura prend le premier prix disponible dans cet ordre : dernier prix neuf relevé en boutique ; prix que vous avez
saisi pour l'édition ; prix Google Books ; tarif de l'éditeur lu à la Bibliothèque nationale de France ; barème fixe par catégorie.

- La fiche montre la boutique la moins chère, en neuf et en occasion. **Comparer les prix** ouvre la liste complète.
- Un prix relevé reste affiché avec sa date et n'est pas relu avant 72 heures.
- **Surveillance** : quelques prix de votre liste et de vos envies avec alerte sont relus régulièrement. Tout se règle, ou se coupe, dans
  Paramètres › Prix et boutiques.
- Une boutique qui refuse la lecture automatique reste un simple lien. ManaKura ne contourne aucun blocage.

Détail par boutique : [Sources et limites](sources-et-limites.md).

## Statistiques

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/statistiques-ordinateur-sombre.png">
  <img alt="Navigateur sur ordinateur : vue d'ensemble des statistiques, bandeau des tomes possédés et lus, puis graphiques mensuels" src="images/statistiques-ordinateur-clair.png">
</picture>

Six rubriques : Vue d'ensemble, Collection, Lecture, Finances, Répartition (genres, éditeurs, auteurs, éditions) et Évolution (mois par mois,
complétion). Violet = collection, vert = lecture, ambre = argent.

- **Période** : Tout, 12 mois ou Cette année, en un geste. « Filtrer » ajoute des dates précises, un éditeur, un genre ou une démographie ; chaque
  filtre posé reste affiché, suit d'une rubrique à l'autre et se retire d'un geste.
- **Personnaliser**, en bas de la vue d'ensemble, choisit les blocs et leur ordre : état des tomes, étagère, éditeurs, valeur estimée…

## Paramètres

La roue, en haut de l'écran. Les rubriques sont rangées en quatre groupes. La rangée des collections n'y est pas affichée : chaque rubrique
qui règle une collection dit laquelle.

- **Général** : Profil et collections, Apparence, Notifications ;
- **Mes données** : Importer / Exporter, Sauvegardes, Synchronisation ;
- **Sources et prix** : Connecteurs, Prix et boutiques, et Écarts entre sources si une collection est importée en ligne ;
- **Application** : Lexique, Aide et diagnostic, Mises à jour, Avancé, Crédits.

### Profil

Première ligne des Paramètres : collections, comptes, mot de passe et déconnexion. Touchez une ligne pour voir ce qu'elle permet :

- **Mes collections** : ouvrir, renommer, archiver, et **Nouvelle collection** ;
- **Accès et partage** : ouvrir un compte Utilisateur ou Viewer, l'inviter dans l'application, créer un lien public ;
- **Mon compte** : mot de passe et déconnexion.

 **Un Viewer et le lien public ne montrent jamais vos dépenses.** Dans l'application Android sans serveur : des profils, sans mot de passe. Guide : [Comptes, collections et partage](COLLECTIONS.md).

### Lexique

Les mots de l'application, expliqués simplement et illustrés : personnage, pouvoirs, caractéristiques, collection, lecture, achats, partage. Choisissez un thème ou cherchez un mot. Sur la fiche du personnage, **Lexique** ouvre ses mots à lui.

### Crédits

Les auteurs des dessins, les polices, les sources d'information et les logiciels libres utilisés, avec leur licence.

### Importer / Exporter

- **Importer** un export ManaKura, le tableau d'un autre logiciel (CSV, texte ou Excel) ou une liste d'ISBN. Un aperçu dit ce qui sera écrit ; rien ne
  l'est avant votre confirmation, et un import récent peut être annulé.
- **Exporter** la collection entière ou quelques séries en CSV, un classeur Excel ou une liste d'ISBN.

Guide : [Importer et exporter](ECHANGES.md).

### Sauvegardes

- **Sauvegarder** : une copie complète et vérifiée, à ranger ailleurs que sur l'appareil. Une phrase secrète peut la chiffrer ; **perdue, elle rend
  la copie illisible pour tout le monde**.
- **Restaurer** : aperçu du contenu, puis remplacement de tout ou d'une seule collection. L'état d'avant reste disponible en « Point de retour ».
- **Autres formats** : données personnelles (.json) et base complète (.db), comme avant.

Dans l'application Android, choisissez un dossier et une fréquence. Un échec se voit sur cet écran ; il n'y a pas de notification. Sur un serveur,
la copie de chaque nuit n'est chiffrée que si l'administrateur a défini une phrase. Guide : [Sauvegarder, restaurer, synchroniser](SAUVEGARDES.md).

### Synchronisation

Associer un téléphone à un serveur, voir son dernier échange, résoudre une différence : [Sur téléphone](MOBILE.md).

### Connecteurs

Toutes les sources et tous les services, par catégorie, avec une phrase qui dit ce qu'on y récupère. Chaque ligne porte tout son réglage :
interrupteur, clé, conditions, dernier résultat. Un connecteur coupé ne fait aucune requête. **Retirer ce connecteur** le coupe et oublie sa clé ou son
pseudo. La source des tarifs éditeur (Bibliothèque nationale de France) est fournie avec ManaKura : toujours active, elle ne se retire pas.
Liste complète : [Connecteurs](CONNECTORS.md).

**Importer ma collection** réunit ce qui apporte une collection tenue ailleurs : un profil public en ligne, ou un fichier. Aucun n'est la référence :
votre collection appartient à ManaKura.

- **Une source peut s'arrêter** si son site change. Votre collection reste intacte et utilisable ; seul ce qui venait de cette source n'est
  plus mis à jour.
- **Votre saisie l'emporte.** Une synchronisation ne remplace jamais vos corrections, prix, prêts ou notes.
- **Couper ou retirer un import ne retire aucun tome** : ce qu'il a apporté est copié dans ManaKura à ce moment-là. « Adopter en local » le fait dès
  maintenant.
- **Clés et mots de passe** ne sont jamais réaffichés, ni inclus dans les exports et le diagnostic. « Défini par le déploiement »
  signale une valeur fixée sur le serveur.

### Écarts entre sources

La source ne connaît qu'une collection ; vous pouvez en avoir plusieurs ici. Elle est donc comparée à **toutes vos collections réunies**, quelle
que soit celle qui est ouverte : un tome rangé dans l'une d'elles est un tome possédé, et déplacer une série ne crée aucun écart. Le pseudo se
saisit une seule fois, dans la collection de votre choix.

Pour chaque écart, avec le nom de la collection concernée : garder ManaKura, reprendre la source ou ignorer. « Reprendre » écrit dans la
collection où la série se trouve déjà.

- Une collection **archivée** compte, mais n'est jamais modifiée. Celles qu'on vous partage ne comptent pas.
- Une série que la source cite pour la première fois et que vous rangez déjà dans une autre collection n'est pas ajoutée une seconde fois.
- Une série saisie à la main est reconnue par l'ISBN de ses tomes, puis par leur numéro. Dans le doute, l'écart reste affiché.

ManaKura n'écrit pas chez une source : pour la mettre à jour, il ouvre les bonnes pages une à une, puis vérifie à la synchronisation
suivante.

### Notifications

Discord : rappels de sortie, nouveaux tomes, nouvelles éditions, occasions sous votre seuil, bilan du mois. L'adresse du salon et le serveur
d'e-mail se règlent dans Connecteurs ; chaque ligne y mène.

### Apparence, compte, options avancées

- **Apparence** : thème automatique, clair ou sombre ; langue des résumés. Le bouton soleil ou lune, en haut de l'écran, passe du clair au sombre en un geste.
- **Mon compte**, dans Profil et collections : mot de passe et déconnexion, qui efface la copie hors ligne de l'appareil. Absent de l'application Android.
  S'il reste des modifications faites hors ligne, la déconnexion demande quoi en faire : **Envoyer** les transmet d'abord, et vous laisse
  connecté si l'envoi échoue ; **Garder** les laisse dans ce navigateur jusqu'à votre prochaine connexion ; **Effacer** les perd.
  Changer le mot de passe laisse ouverts le jeton d'API, le calendrier, la liste cadeaux et les téléphones, sauf si vous cochez « Révoquer aussi
  ces accès ».
- **Avancé** : report d'un changement vers des outils sans connecteur, maintenance.
- **Jeton d'API personnel** : lecture seule, pour Home Assistant ou un script ([adresses ouvertes](API-V4.md)). Il n'est affiché
  qu'une fois ; « Révoquer » le coupe aussitôt.

### Mises à jour

- **Sur le site** : version installée et dernière version publiée ; rien ne s'installe seul. Le numéro de la dernière application Android est rappelé. « Me prévenir sur cet appareil » affiche ou coupe le message à l'ouverture.
- **Dans l'application Android** : chercher, télécharger et installer une version, choisir ce qui se fait seul et si l'application vous prévient
  ([guide](MISES-A-JOUR.md)).

### Aide et diagnostic

- **Guides** : liens vers cette documentation (demande une connexion).
- **Signaler un problème** ou une idée : rapport à télécharger, à envoyer par e-mail ou à ouvrir en ticket GitHub. Les informations jointes sont
  visibles avant l'envoi.
- **Diagnostic (.zip)** : état technique sans collection, pseudo, e-mail ni clé. « Voir le contenu » montre exactement ce qu'il contient.
- **À propos** : version, polices, origine des informations.

Sans être propriétaire de la collection, vous gardez les guides, l'ouverture d'un ticket et « À propos » ; le reste lui est réservé.

# Le personnage de ManaKura

Une collection = un personnage. Ce dossier garde tout le travail sur le sujet : les règles, les tables, les illustrations et la façon de les faire évoluer.
Pour l'usage de l'écran, lire [Utilisation](../utilisation.md#personnage). Pour l'API, lire [CONTRATS](../CONTRATS.md#personnage-appcharacterspy).

<img src="illustrations/planche.png" alt="Les dix portraits : combat, protection, soin, soutien, magie, exploration, agilité, tactique, savoir, débutant" width="720">

| Dans ce dossier | Contenu |
| --- | --- |
| [TABLEAUX.md](TABLEAUX.md) | niveaux, genres, archétypes, titres et caractéristiques, en tableaux |
| [matrices/](matrices/) | les cinq fichiers JSON de règles |
| [PROMPT-CHATGPT.md](PROMPT-CHATGPT.md) | la demande à donner à ChatGPT : matrices, compétences, portraits |
| [illustrations/](illustrations/) | chaque portrait en SVG (à retoucher) et en PNG 480 × 600 (à montrer), plus la planche |

Matrices, tableaux et illustrations sont **produits depuis l'application** : on modifie la source, puis on relance l'outil ([plus bas](#faire-évoluer-le-personnage)).

## L'idée en une minute

- **Ajouter un tome**, c'est l'invoquer : il coûte du **mana**.
- **Lire un tome** rend du mana, donne **1 XP** et fait monter le rang de son esprit.
- Les **genres lus** dessinent les caractéristiques ; les séries possédées donnent le **titre**.
- Quand le mana manque, le personnage prend une **potion**, et le parcours s'en souvient.

Deux règles ne bougent pas :

1. **Aucun argent dans la fiche** : ni montant, ni prix, ni budget, ni lien vers eux. On y parle de mana.
2. **Dépenser ne rapporte rien.** Niveau, rangs et caractéristiques viennent de la lecture seule.

## Niveau et expérience

**1 tome possédé et lu = 1 XP.** Un tome lu mais emprunté ou vendu ne compte pas. Relire ne rapporte rien de plus.

Atteindre le niveau `n` demande `5 × n × (n − 1) ÷ 2` XP. Chaque niveau demande donc 5 tomes de plus que le précédent.

| Niveau | XP à atteindre | | Niveau | XP à atteindre |
| --- | --- | --- | --- | --- |
| 1 | 0 | | 15 | 525 |
| 2 | 5 | | 20 | 950 |
| 3 | 15 | | 30 | 2 175 |
| 5 | 50 | | 50 | 6 125 |
| 10 | 225 | | 100 | 24 750 |

**Il n'y a pas de niveau maximum.** Une collection de 1 000 tomes lus est au niveau 20, une de 5 000 au niveau 45. Le niveau peut baisser si un tome lu quitte la collection.

Code : `app/static/v4/core/level.js`.

## Mana

La jauge montre une réserve, en points.

| Événement | Effet |
| --- | --- |
| Début du mois | la réserve est pleine |
| Un achat noté dans le mois où il a lieu | la réserve baisse |
| Une lecture notée dans le mois où elle a lieu | rend 5 % de la réserve, sans la dépasser |
| La réserve ne suffit plus | une **potion** rend 50 % ; plusieurs s'il le faut |

- **Taille de la réserve** : 100 points au niveau 1, 10 de plus par niveau (niveau 9 : 180).
- **Même jour** : les ajouts passent avant les lectures.
- **Potions** : « Kaede a pris une potion de mana » apparaît dans le parcours, à sa date. Au-delà de trois le même jour : « a vidé sa réserve de potions de mana ».

### Ce que vaut un point, en coulisses

La réserve entière correspond au budget du mois, report et budgets exceptionnels compris. Sans budget, elle correspond à 100 €. Un tome consomme donc sa part du budget.
Le serveur fait ce calcul et n'envoie que des pour cent : aucun montant n'arrive jusqu'à la fiche. Le budget et les dépenses se lisent dans Achats.

Exemple avec un budget de 80 € au niveau 1 :

| Jour | Événement | Mana |
| --- | --- | --- |
| 1er | nouveau mois | 100 / 100 |
| 2 | achat de 80 € | 0 / 100 |
| 5 | 2 tomes lus | 10 / 100 |
| 9 | achat de 20 € : il en faut 25, il en reste 10 | potion, puis 35 / 100 |

À savoir :

- lire peut éviter une potion, même quand le budget du mois est dépassé ;
- changer le budget recalcule aussi les potions des mois passés ;
- un tome sans prix, une revente, une commande pas encore reçue ou une dépense sans date ne consomment rien ;
- un achat ou une lecture d'un autre mois, saisi après coup ou importé, ne compte pas : le mana ne se rejoue pas au passé.

Code : `mana()` dans `app/characters.py`, textes et points dans `app/static/v4/core/mana-status.js`.

## Invocations

Chaque édition dont un tome possédé est lu devient un **esprit**. Son rang suit la part lue des tomes parus :

| Rang | Condition |
| --- | --- |
| **E** | un premier tome lu |
| **D** | un quart |
| **C** | la moitié |
| **B** | les trois quarts |
| **A** · en apprentissage | tous les tomes parus sont possédés et lus |
| **S** · expert | comme A, et la série est terminée |

- **Élément et pouvoir** : l'archétype qui domine dans les genres de la série, et son rôle (« Nécromancien · Magie »). Sans genre reconnu : « Élément inconnu ».
- **Équipe** : les cinq esprits au meilleur rang ; à rang égal, celui qui a le plus de tomes lus.
- **Résonance** : trois esprits de l'équipe ou plus partagent la même famille.
- **Un nouveau tome paraît** : le rang A redescend jusqu'à ce qu'il soit lu.

Code : rangs dans `core/mana.js`, équipe et éléments dans `core/invocations.js`.

## Titre et classe

Le titre vient des séries **possédées**, lues ou non. Une série compte pour une voix, quel que soit son nombre de tomes.

1. **Moins de 3 séries** : « Apprenti ».
2. **Classe de base** : la démographie de plus de la moitié des séries dont on la connaît. Aucune majorité : « Voyageur ». Aucune démographie connue : « Aventurier ».
3. **Archétype** : chaque série partage sa voix entre les archétypes de ses genres, selon leur poids (0, 1 ou 2). Le plus fort l'emporte. À égalité, la classe de base reste.
4. **Titre** : la case où l'archétype croise la démographie. Guerrier et shōnen donnent « Champion ».
5. **Titre en plus** : lié à des séries précises, avec parfois un compagnon.

« Pourquoi ce titre ? », en bas de la fiche, déroule ce calcul. Code : `core/classes.js`.

## Caractéristiques

Force, Défense, Cœur, Magie, Agilité, Savoir. Une série partage ses tomes **lus** entre les familles de ses genres, avec les mêmes poids que pour le titre.
Le radar place la plus forte valeur au bord : il montre un profil, pas une note. Code : `core/traits.js`.

## Quêtes et parcours

- **Quêtes** : les séries commencées, d'abord celles dont tous les tomes sont là et qu'il reste à lire.
- **Parcours** : l'historique des gestes faits sur la collection.

| Geste | Dans le parcours |
| --- | --- |
| Une série ajoutée | Kaede emprunte la voie de Naruto |
| Tous les tomes parus réunis | Kaede réunit tous les tomes parus de Naruto |
| Premier tome lu | Kaede lit son premier tome de Naruto |
| La moitié lue | Naruto passe au rang C |
| Tout ce qui est paru est lu, la série continue | Kaede est **en apprentissage** de la compétence Naruto |
| La série est terminée et entièrement lue | Kaede est **expert** de la compétence Naruto |
| Plus assez de mana | Kaede a pris une potion de mana |

**Date d'une étape** : le jour où le geste a été fait dans ManaKura. Noter aujourd'hui une lecture de 2019 inscrit l'étape à aujourd'hui. Une date inconnue n'est jamais devinée.

- Plusieurs séries ajoutées le même jour tiennent sur une ligne.
- Un nouveau tome n'efface pas « en apprentissage ».
- Le parcours se recalcule : un geste annulé ou un tome retiré en disparaît. Sans nom, il dit « Le personnage ».

Code : `core/journey.js`, `pages/personnage-parcours.js`.

## Nom et portrait

**Nom** : facultatif, 40 caractères au plus. C'est la seule donnée enregistrée (réglage `character_name` de la collection). Il suit sur le téléphone et dans les sauvegardes.

**Portrait** : un dessin par famille de classe.

| Famille | Attribut | Fichier |
| --- | --- | --- |
| Combat | casque à cornes, deux sabres | [combat](illustrations/combat.svg) |
| Protection | heaume à panache, bouclier | [protection](illustrations/protection.svg) |
| Soin | couronne de feuilles, auréole, bâton fleuri | [soin](illustrations/soin.svg) |
| Soutien | béret à plume, luth | [soutien](illustrations/soutien.svg) |
| Magie | chapeau pointu, bâton à orbe | [magie](illustrations/magie.svg) |
| Exploration | chapeau de paille, boussole, longue-vue | [exploration](illustrations/exploration.svg) |
| Agilité | bandeau, écharpe au vent, étoile de jet | [agilite](illustrations/agilite.svg) |
| Tactique | masque de renard, éventail | [tactique](illustrations/tactique.svg) |
| Savoir | toque, lunettes, livre ouvert | [savoir](illustrations/savoir.svg) |
| Sans famille | pousse sur la tête, premier tome | [aucune](illustrations/aucune.svg) |
| Compagnon | un chat aux pieds du personnage | [compagnon-chat](illustrations/compagnon-chat.svg) |

## Qui voit quoi

| | Admin, Utilisateur | Viewer | Lien public |
| --- | --- | --- | --- |
| Portrait et titre | oui | oui | non |
| Nom du personnage | oui | oui | non |
| Caractéristiques | tomes lus | tomes possédés | non |
| Niveau, mana, invocations, quêtes, parcours | oui | non | non |

## Faire évoluer le personnage

### Changer une règle ou un titre

1. Modifier le fichier dans `app/static/v4/classes/`. Les cinq fichiers portent le même numéro `version` ; un fichier incohérent est refusé en entier, jamais appliqué à moitié.
2. Lancer `python tools/personnage.py` : ce dossier suit.
3. Lancer `python -m unittest tests.test_personnage_docs`, puis `E2E=1 python -m unittest tests.e2e.test_v4_personnage tests.e2e.test_v4_collections`.

| Fichier | Ce qu'il décide |
| --- | --- |
| [01-bases.json](matrices/01-bases.json) | nombre de séries requis, démographie → classe de base |
| [02-genres.json](matrices/02-genres.json) | genre → archétype et poids |
| [03-titres.json](matrices/03-titres.json) | archétypes, familles, rôles et titres |
| [04-bonus.json](matrices/04-bonus.json) | titres en plus et compagnons |
| [05-caracteristiques.json](matrices/05-caracteristiques.json) | caractéristique → familles |

Les cas de référence du titre sont dans [classes-reference.json](../../tests/fixtures/classes-reference.json) : les mettre à jour si une règle change volontairement.

### Changer un dessin

Modifier `LOOKS` dans `app/static/v4/core/portrait.js`, puis lancer `python tools/personnage.py --images` (demande `requirements-dev.txt`).

### Remplacer les dessins par des images générées

Le cadre est prêt : `Portrait` affiche `character.image` à la place du dessin, et garde le dessin si l'image manque. **Rien ne remplit encore ce champ** : il reste à choisir
où ranger les images.

Format attendu : 4:5, 960 × 1200 px, WebP, visage au centre (la vignette carrée recadre autour), aucun texte dans l'image. Un fichier par famille, au nom du tableau ci-dessus.

La demande complète, style et palette compris, est dans [PROMPT-CHATGPT.md](PROMPT-CHATGPT.md).

## Décisions

| Décision | Raison |
| --- | --- |
| Aucun argent dans la fiche ; le mana est une réserve de jeu | demande de l'utilisateur ; l'argent a son écran, Achats |
| Le budget règle la réserve sans être nommé | un dépassement se raconte (une potion), il ne se reproche pas |
| Lire rend du mana | la récupération encourage à lire ce que l'on possède, pas à acheter |
| Chaque série est une invocation dès son premier tome ; sa compétence s'apprend, puis se maîtrise | la progression se voit avant la fin de la série |
| Le parcours est daté du geste | c'est un historique de ce que l'on fait, pas une reconstitution |
| Rien n'est enregistré sauf le nom | tout se recalcule, hors ligne compris, sans migration |
| Pas de classement ni de série de jours | chacun lit à son rythme |

Pistes ouvertes : images définitives, choix manuel de l'équipe, autres compagnons, niveau maximum si l'on en veut un.

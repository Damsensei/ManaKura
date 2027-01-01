# Le personnage de ManaKura

Une collection = un personnage. Ce dossier garde tout le travail sur le sujet : les règles, les tables, les illustrations et la façon de les faire évoluer.
Pour l'usage de l'écran, lire [Utilisation](../utilisation.md#personnage). Pour l'API, lire [CONTRATS](../CONTRATS.md#personnage-appcharacterspy).

<img src="portraits.webp" alt="Les vingt portraits, dix familles en style masculin et féminin" width="720">

| Dans ce dossier | Contenu |
| --- | --- |
| [TABLEAUX.md](TABLEAUX.md) | niveaux, genres, archétypes, titres et caractéristiques, en tableaux |
| [matrices/](matrices/) | les sept fichiers JSON de règles |
| [PROMPT-CHATGPT.md](PROMPT-CHATGPT.md) | la demande faite à ChatGPT, dont sont issus règles et portraits |
| [illustrations/](illustrations/) | les dessins de secours, affichés si un portrait manque, en SVG et en PNG |

Matrices, tableaux et illustrations sont **produits depuis l'application** : on modifie la source, puis on relance l'outil ([plus bas](#faire-évoluer-le-personnage)).

## Niveau et expérience

Chaque tome possédé apporte **1 XP**. Sa première lecture ajoute **2 XP**. Une relecture ne change rien. Le niveau 100 commence à **3 000 XP**. Ensuite, chaque tranche de 150 XP ajoute un rang d’Ascendance, sans limite.

Les séries façonnent la voie du personnage. Après un import, la fiche tient compte de toute la collection. Au niveau 100, « Consacrer cette voie » fixe le titre, la classe et la famille du portrait. « Renaissance » permet de prévisualiser puis de confirmer une nouvelle voie en conservant les chapitres précédents, les lectures et les distinctions.

## Mana

La réserve suit le budget du mois sans jamais le nommer : le serveur n'envoie que des pour cent, aucun montant n'arrive jusqu'à la fiche.

Chaque nouveau tome consomme du mana. La lecture donne de l’expérience et laisse la jauge inchangée. À zéro, chaque tranche supplémentaire de 50 % entamée correspond à une potion. Le mana revient le premier jour du mois. Le parcours signale le repos uniquement après un mois actif.

La capacité passe de 100 à 1 090 points par incréments de dix à chaque niveau.

## Pouvoirs

Chaque édition dont un tome possédé est lu apprend **un pouvoir** au personnage. Le genre de la série décide lequel. Les rangs E, D, C, B et A commencent respectivement à 1, 2, 3, 6 et 11 tomes lus. Une édition terminée ou arrêtée, entièrement possédée et lue, atteint directement S, même en trois tomes. Le nom, l'effet et le dessin changent à chaque rang.

Le mot employé sur la fiche suit la famille du personnage :

| Famille | Mot |
| --- | --- |
| Magie, Soin | sort |
| Combat, Agilité | technique |
| Exploration, Tactique, Savoir | compétence |
| Protection, Soutien, sans famille | pouvoir |

Les cinq pouvoirs les plus forts sont montrés en premier. Trois, quatre ou cinq de la même famille créent une résonance, une harmonie ou une symbiose. Le grimoire les contient tous, avec ce qu'ils deviennent de E à S et les séries qui les ont appris. La fiche propose jusqu’à trois quêtes et suit trente hauts faits.

## Titre et classe

Chaque série possédée dispose d’une voix répartie selon ses genres. On retient le poids maximal par archétype avant de normaliser. Une égalité en tête suspend la consécration. La démographie majoritaire parmi les valeurs reconnues détermine la base.

## Caractéristiques

Chaque tome lu (possédé, pour un Viewer) vaut 1 point, partagé entre les genres de sa série selon leur poids (matrice 02), puis rangé par famille (matrice 05). Une série sans genre connu n'en donne pas. La fiche (« Sur quoi se basent-elles ? ») et le lexique listent les genres de chacune, lus dans les matrices. Elles continuent de refléter la collection après la consécration.

## Quêtes et parcours

La fiche calcule les objectifs sur les tomes disponibles. Elle enregistre les meilleurs rangs et la date de constat des hauts faits lors du chargement connecté : ils restent acquis même si un tome quitte la collection. Les lectures historiques importées contribuent au total général et sont exclues des objectifs mensuels.

## Nom et portrait

**Nom** : facultatif, 40 caractères au plus. Le nom et le style du portrait suivent la collection dans les sauvegardes et la synchronisation.

**Portrait** — Le crayon près du nom permet de cocher « Style féminin ». La case décochée sélectionne le style masculin. Les dessins ci-dessous restent disponibles comme solution de repli.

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
| Niveau, mana, pouvoirs, quêtes, parcours | oui | non | non |

## Faire évoluer le personnage

### Changer une règle ou un titre

1. Modifier le fichier dans `app/static/v4/classes/`. Les sept fichiers portent le même numéro `version` ; un fichier incohérent est refusé en entier, jamais appliqué à moitié.
2. Lancer `python tools/personnage.py` : ce dossier suit.
3. Relire les mots du personnage dans `app/static/v4/pages/parametres-lexique.js`.
4. Lancer `python -m unittest tests.test_personnage_docs`, puis `E2E=1 python -m unittest tests.e2e.test_v4_personnage tests.e2e.test_v4_collections`.

| Fichier | Ce qu'il décide |
| --- | --- |
| [01-bases.json](matrices/01-bases.json) | nombre de séries requis, démographie → classe de base |
| [02-genres.json](matrices/02-genres.json) | genre → archétype et poids |
| [03-titres.json](matrices/03-titres.json) | archétypes, familles, rôles et titres |
| [04-bonus.json](matrices/04-bonus.json) | titres en plus et compagnons |
| [05-caracteristiques.json](matrices/05-caracteristiques.json) | caractéristique → familles |
| [06-competences.json](matrices/06-competences.json) | techniques et effets par rang |
| [07-progression.json](matrices/07-progression.json) | seuils, paliers et hauts faits |

Les cas de référence du titre sont dans [classes-reference.json](../../tests/fixtures/classes-reference.json) : les mettre à jour si une règle change volontairement.

### Changer un dessin

Modifier `LOOKS` dans `app/static/v4/core/portrait.js`, puis lancer `python tools/personnage.py --images` (demande `requirements-dev.txt`).

### Changer le dessin d'un pouvoir ou d'un mot du lexique

Les dessins viennent de [game-icons.net](https://game-icons.net) (CC BY 3.0) et sont copiés dans `app/static/v4/glyphs/`. Changer le nom du dessin dans `tools/illustrations.py`, puis le relancer comme indiqué en tête du fichier. La page Crédits cite les auteurs d'elle-même. Un nouveau mot du lexique demande son dessin : `tests/test_illustrations.py` le rappelle.

### Portraits par famille et par style

Les fichiers locaux de `app/static/v4/portraits/masculin/` et `feminin/` sont mis en cache hors ligne. Une image explicite `character.image` reste prioritaire. Le dessin SVG reste affiché en cas d’échec.

Format attendu : 4:5, 960 × 1200 px, WebP, visage au centre (la vignette carrée recadre autour), aucun texte dans l'image. Un fichier par famille, au nom du tableau ci-dessus.

La demande complète, style et palette compris, est dans [PROMPT-CHATGPT.md](PROMPT-CHATGPT.md).

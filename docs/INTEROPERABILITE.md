# Interopérabilité avec les autres services

Une entrée par service. Vérifié le **26/12/2026** sur des pages publiques, sans connexion. Le format propre à ManaKura est décrit dans
[FORMAT-CSV.md](FORMAT-CSV.md) ; les sources connectées dans [CONNECTORS.md](CONNECTORS.md).

Règle : un sens n'est dit **compatible** que s'il a été essayé avec un vrai fichier du service, obtenu licitement. Sinon il est
**préparé** (écrit d'après la documentation, non essayé), **par l'assistant** (colonnes à associer), ou **sans fichier** (rien de documenté).

| Service | Vers ManaKura | Depuis ManaKura |
| --- | --- | --- |
| Tableur, autre logiciel | par l'assistant (CSV, XLSX) | CSV ManaKura, classeur Excel |
| Bubble (bubblebd.com) | par l'assistant — non essayé avec un vrai fichier | préparé : liste d'ISBN/EAN — non essayé |
| MangaCollec | sans fichier ; lecture de la page publique **interrompue** (constat du 27/12/2026) | sans fichier ; report guidé à la main |

## Bubble

Application de suivi de BD, comics et mangas. Sans rapport avec bubble.io (création d'applications).

### Bubble → ManaKura

- Source : [Exporter ma collection](https://www.bubblebd.com/from-help-center/fr/articles/3557448-exporter-ma-collection).
- Format : CSV, une collection à la fois, gratuit. Ni les colonnes ni le séparateur ne sont documentés ; aucune version n'est indiquée.
- Dans ManaKura : choisir le fichier, associer les colonnes et enregistrer le modèle, ou [décrire le format](ECHANGES.md#décrire-un-format).
- Résultat : **non essayé**. Il manque un export réel anonymisé : la ligne d'en-têtes et quelques lignes couvrant un album possédé, lu, avec
  prix d'achat, à vendre, prêté, et un tome de manga.
- Champs perdus : inconnus tant que les colonnes ne le sont pas. Les colonnes non associées sont citées dans l'aperçu.

### ManaKura → Bubble

- Source : [Importer ma collection dans Bubble](https://www.bubblebd.com/from-help-center/fr/articles/1762853-importer-ma-collection-dans-bubble).
- Format attendu : CSV ou texte contenant une colonne EAN ou ISBN. Pas de modèle de fichier publié ; aucune date ni version sur la page.
- Dans ManaKura : **Liste d'ISBN (CSV)**, colonnes `EAN;Série;Édition;Éditeur;Tome`, une ligne par tome possédé.
- Résultat : **non essayé**, l'import demande un compte. D'après la page, il crée toujours une **nouvelle** collection, dont l'accès dépend de
  l'abonnement ; les ouvrages non reconnus sont listés dans l'historique des imports ; notes et avis ne sont jamais importés.
- Champs perdus par cette liste : tomes sans ISBN, exemplaires en plus, lecture, prix, état, prêts, ventes, commandes. La page annonce la
  reprise de plusieurs de ces champs mais pas leur nom de colonne : ils ne sont pas inventés ici.

## MangaCollec

### MangaCollec → ManaKura

**Interrompu, constat du 27/12/2026** : les pages publiques ne contiennent plus les données. ManaKura réessaie une fois par jour ; rien ne dit
que ce soit définitif. Ce qui a déjà été lu reste en place : [sources-et-limites.md](sources-et-limites.md).

- Sources : [site](https://www.mangacollec.com/), [blog](https://blog.mangacollec.com/) dont
  [FAQ n° 2 du 21/05/2020](https://blog.mangacollec.com/2020-05-21-faq-2),
  [fiche App Store](https://apps.apple.com/fr/app/mangacollec/id1178656045) (version 2.23.0).
- Aucun export de fichier n'y est documenté. S'il en existe un derrière la connexion, il manque un exemplaire anonymisé pour l'étudier.
- Voie prévue quand les pages sont lisibles : le connecteur lit la collection **publique** d'un pseudo (suivis, possessions, coffrets), puis « Adopter en local »
  la rend indépendante. Ce n'est pas un import de fichier.
- Champs perdus : lectures, notes, prix payés, exemplaires, prêts, qui ne sont pas lus sur la page publique.

### ManaKura → MangaCollec

- Mêmes sources : aucun import de fichier documenté.
- Voie existante : comparaison des écarts et report guidé, à la main, sur le site (Paramètres › Écarts). ManaKura n'écrit pas chez ce service.

## Ajouter un service

1. Documentation officielle actuelle, avec son adresse et la date de lecture.
2. Un fichier réel anonymisé, placé dans `tests/` seulement si son auteur l'autorise.
3. Un modèle de colonnes ; un lecteur dédié seulement si l'assistant ne suffit pas.
4. Un test avec ce fichier, puis l'entrée ici : source, date, version, format, champs perdus, résultat.

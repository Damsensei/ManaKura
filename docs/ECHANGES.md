# Importer et exporter une collection

Écran : **Paramètres › Importer / Exporter**. La collection concernée est écrite en haut de l'écran.

Un export n'est pas une sauvegarde : il ne contient ni réglages, ni budgets, ni avis
([liste complète](FORMAT-CSV.md#ce-que-le-fichier-ne-transporte-pas)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/importer-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : écran Importer / Exporter" src="images/importer-telephone-clair.png" width="280">
</picture>

## Importer

1. **Choisir un fichier…** (CSV, texte ou Excel `.xlsx`), ou « Coller une liste d'ISBN ».
2. **Lire l'aperçu** : ce qui sera créé ou ajouté, ce qui existe déjà, les différences, les lignes refusées avec leur numéro. Rien n'est encore écrit.
3. **Importer dans « … »** : le bouton porte le nom de la collection.

| Fichier | Ce qui se passe |
| --- | --- |
| Export MangaTrack | reconnu tout seul ; le réimporter ne crée pas de doublon |
| Ancien export CSV ou classeur Excel de MangaTrack | lu comme un tableau, colonnes proposées ; la colonne « Commande » de l'ancien CSV n'est pas reprise |
| Tableau d'un autre logiciel | vous associez chaque colonne à un champ, puis « Enregistrer comme modèle » si vous recommencerez |
| Liste d'ISBN | les tomes déjà connus du catalogue sont marqués possédés ; les autres sont listés, rien n'est deviné |

**Vos données passent d'abord.** Un champ vide est complété. Une valeur différente est signalée et la vôtre est gardée, sauf si vous cochez
« Remplacer mes valeurs ». Un achat ou une vente n'est jamais remplacé. Un tome marqué « non possédé » n'est retiré que si vous cochez
la case prévue.

**Édition à confirmer** : quand plusieurs éditions peuvent correspondre, choisissez-la, créez-en une ou ignorez. Sans réponse, ces lignes ne sont pas
importées.

**Se tromper n'est pas grave** : « Annuler cet import » reste proposé dans « Derniers imports » pour les cinq derniers, tant que leurs données n'ont pas
été modifiées. Une copie de la base est aussi faite juste avant l'écriture.

## Exporter

| Bouton | Pour quoi faire |
| --- | --- |
| Toute la collection (CSV) | la reprendre dans MangaTrack ou l'ouvrir dans un tableur : éditions, tomes, exemplaires, lectures, prêts, achats, ventes |
| Exporter seulement certaines séries | le même fichier, pour les séries cochées |
| Classeur Excel | consulter : plusieurs onglets mis en forme |
| Liste d'ISBN (CSV) | un service qui reconnaît un livre à son code ; les tomes sans ISBN n'y sont pas |
| Envoyer par e-mail | le classeur en pièce jointe, si un serveur d'envoi est réglé dans Services connectés |

## Avec un autre service

**Aucun échange avec un autre service n'a encore été essayé en réel.** Ce que chacun documente, ce qui est préparé et ce qui manque est
noté dans [Interopérabilité](INTEROPERABILITE.md). Avant un import chez un service, vérifiez ce qu'il crée ou remplace.

Une source connectée se lit sans fichier, quand son site le permet ([limites](sources-et-limites.md)). L'import de fichier n'en dépend pas.

Détail du format, colonne par colonne : [Format CSV MangaTrack](FORMAT-CSV.md), avec un [exemple fictif](exemples/mangatrack-v1.csv).

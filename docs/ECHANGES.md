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
| Export ManaKura | reconnu tout seul ; le réimporter ne crée pas de doublon |
| Ancien export CSV ou classeur Excel de ManaKura | lu comme un tableau, colonnes proposées ; la colonne « Commande » de l'ancien CSV n'est pas reprise |
| Tableau d'un autre logiciel | vous associez chaque colonne à un champ, puis « Enregistrer comme modèle » si vous recommencerez |
| Fichier d'un format particulier | vous [décrivez ce format](#décrire-un-format) une fois ; il reste proposé dans « Format du fichier » |
| Liste d'ISBN | les tomes déjà connus du catalogue sont marqués possédés ; les autres sont listés, rien n'est deviné |

**Vos données passent d'abord.** Un champ vide est complété. Une valeur différente est signalée et la vôtre est gardée, sauf si vous cochez
« Remplacer mes valeurs ». Un achat ou une vente n'est jamais remplacé. Un tome marqué « non possédé » n'est retiré que si vous cochez
la case prévue.

**Édition à confirmer** : quand plusieurs éditions peuvent correspondre, choisissez-la, créez-en une ou ignorez. Sans réponse, ces lignes ne sont pas
importées.

**Se tromper n'est pas grave** : « Annuler cet import » reste proposé dans « Derniers imports » pour les cinq derniers, tant que leurs données n'ont pas
été modifiées. Une copie de la base est aussi faite juste avant l'écriture.

## Décrire un format

Pour un fichier que l'association des colonnes ne suffit pas à lire : plusieurs informations dans la même colonne, dates à l'américaine, pas d'en-têtes…
**Décrire un format…** accepte un texte saisi, collé ou lu dans un fichier. Exemple :

```text
# Mon ancienne application
Titre = {série} - Tome {tome}
EAN = ISBN
Acheté le = Date d'achat
Statut = Possédé

séparateur : point-virgule
dates : JJ/MM/AAAA
possédé si : Dans ma collection
```

- **`Colonne = Champ`** : le nom de la colonne dans le fichier, puis le champ de ManaKura (la fenêtre les liste). Accents et majuscules ne comptent pas.
- **`Colonne = {série} - Tome {tome}`** : plusieurs champs dans une colonne, avec le texte qui les sépare. `{}` saute une partie.
- **`réglage : valeur`**, tous facultatifs :

| Réglage | Valeurs |
| --- | --- |
| `séparateur` | point-virgule, virgule, tabulation, barre ; sinon reconnu tout seul |
| `encodage` | UTF-8, Windows-1252, ISO-8859-1, UTF-16 ; sinon reconnu tout seul |
| `en-têtes` | `non` si le fichier commence par les données ; les colonnes s'appellent alors `colonne 1`, `colonne 2`… |
| `lignes à ignorer` | nombre de lignes avant les en-têtes |
| `dates` | ordre et signes, avec JJ, MM et AAAA (ou AA) |
| `possédé si`, `lu si` | valeurs qui veulent dire oui, séparées par des virgules ; toute autre valeur veut dire non |
| `tous possédés` | `non` pour ne pas marquer possédés les tomes d'un fichier sans colonne « Possédé » |

Une ligne commençant par `#` est un commentaire. Une description fautive est refusée avec le numéro de la ligne. À la lecture, une ligne du fichier qui ne
suit pas la forme annoncée n'est pas importée et figure dans les erreurs de l'aperçu : rien n'est deviné. Le format appartient à la collection et ne
part pas vers un téléphone.

## Exporter

| Bouton | Pour quoi faire |
| --- | --- |
| Toute la collection (CSV) | la reprendre dans ManaKura ou l'ouvrir dans un tableur : éditions, tomes, exemplaires, lectures, prêts, achats, ventes |
| Exporter seulement certaines séries | le même fichier, pour les séries cochées |
| Classeur Excel | consulter : plusieurs onglets mis en forme |
| Liste d'ISBN (CSV) | un service qui reconnaît un livre à son code ; les tomes sans ISBN n'y sont pas |
| Envoyer par e-mail | le classeur en pièce jointe, si un serveur d'envoi est réglé dans Notifications |

## Avec un autre service

**Aucun échange avec un autre service n'a encore été essayé en réel.** Ce que chacun documente, ce qui est préparé et ce qui manque est
noté dans [Interopérabilité](INTEROPERABILITE.md). Avant un import chez un service, vérifiez ce qu'il crée ou remplace.

Une source connectée se lit sans fichier, quand son site le permet ([limites](sources-et-limites.md)). L'import de fichier n'en dépend pas.

Détail du format, colonne par colonne : [Format CSV ManaKura](FORMAT-CSV.md), avec un [exemple fictif](exemples/manakura-v1.csv).

# Format CSV MangaTrack v1

Format d'échange de MangaTrack : une collection entière ou quelques séries, dans un fichier lisible par un tableur et réimportable
sans créer de doublon. Écran : **Paramètres › Importer / Exporter**. Code : `app/transfer_csv.py` (écriture, lecture),
`app/transfer_apply.py` (règles d'import), `app/transfer.py` (aperçu, confirmation, annulation).

Exemple complet, entièrement fictif : [exemples/mangatrack-v1.csv](exemples/mangatrack-v1.csv).

## Fichier

- UTF-8 avec BOM, séparateur `;`, guillemets doubles, fins de ligne CRLF : Excel en français l'ouvre directement.
- Première ligne : en-têtes. La première colonne s'appelle `Ligne MangaTrack v1` : c'est ce qui identifie le format et sa version.
- Dernière ligne : `fin`, avec le nombre de lignes de données dans `Identifiant`. Absente ou fausse, le fichier est signalé incomplet et son
  import demande une confirmation de plus.
- Dates `AAAA-MM-JJ` (`JJ/MM/AAAA` est accepté à l'import). `paru` dans `Date de sortie` = tome paru, date inconnue.
- Montants en euros, virgule décimale (`7,50`). Une ligne d'une autre devise est importée sans ses montants, et c'est signalé.
- `ISBN/EAN` : écrit avec un tiret (`978-2000000013`) pour rester du texte dans un tableur. Un code abîmé (`9,78E+12`) est refusé, jamais deviné.
- Texte commençant par `=`, `+`, `-`, `@`, une tabulation ou une apostrophe : précédé d'une apostrophe, pour qu'un tableur ne l'exécute pas.
  L'import l'enlève : le texte d'origine revient à l'identique.
- L'ordre des colonnes est libre à l'import. Une colonne inconnue est ignorée et citée dans l'aperçu.

## Une ligne = une chose

| `Ligne MangaTrack v1` | Décrit | `Identifiant` |
| --- | --- | --- |
| `edition` | édition : série, éditeur, créateurs, statut, suivi | identifiant de l'édition |
| `tome` | tome : numéro, titre, ISBN, date ; possédé, lu | identifiant du tome |
| `exemplaire` | un exemplaire : état, emplacement, prix payé ; statut `possede`, `a_vendre`, `vendu` | `premier:<tome>` pour le premier, sinon son identifiant |
| `coffret` | coffret et tomes contenus | identifiant du coffret |
| `pret` | prêt en cours ou rendu | identifiant du prêt |
| `commande` | ligne de la liste d'achats : à acheter, commandé, précommandé, acheté, abandonné | identifiant de l'achat |
| `vente` | vente d'un exemplaire, annulée ou non | identifiant de la vente |
| `depense` | dépense saisie à la main, ou achat dont la ligne a été supprimée de la liste | identifiant de la dépense |
| `fin` | fin du fichier | nombre de lignes |

**Un montant n'est écrit que sur une seule ligne.** Un tome acheté par la liste d'achats a son prix sur la ligne `commande`, pas sur
`exemplaire`. Total payé = somme de `Prix payé` + `Frais de port` − `Remboursement` + les `Montant` des dépenses (sauf nature `revente`).

## Colonnes

| Colonne | Lignes | Contenu |
| --- | --- | --- |
| Identifiant | toutes | voir ci-dessus |
| Série, Édition, Éditeur | toutes sauf dépense libre | `Édition` vide = édition simple |
| Tome | tome et ce qui s'y rattache | numéro entier, `0` compris ; vide pour un hors-série, désigné par son titre |
| Titre | tome, coffret, commande, dépense | titre ou libellé |
| ISBN/EAN | tome, coffret | |
| Type | edition | Manga, Roman… |
| Créateurs | edition | `Nom : rôle`, séparés par ` \| ` |
| Date de sortie, Pages, Couverture | tome (date aussi pour coffret) | adresse `https://` pour la couverture |
| Nombre de tomes, Statut de l'édition, Suivie | edition | `en_cours`, `terminee`, `arret`, `inachevee` |
| Possédé, Lu, Date de lecture | tome (possédé aussi pour coffret) | `oui` / `non` |
| Quantité | exemplaire, coffret | 1 en stock, 0 vendu : la somme donne le stock |
| Ajouté le | exemplaire, coffret, commande, vente | |
| Statut | exemplaire, commande | |
| État, Particularités, Emplacement, Boutique | exemplaire (boutique aussi ailleurs) | |
| Prix payé, Date d'achat, Date de débit | exemplaire, coffret, commande reçue | la date de débit est celle du budget |
| Prix prévu | commande non reçue | |
| Frais de port, Remboursement, Remboursé le | commande | |
| Commandé le, Sortie attendue, Reçu le, Référence de commande, Priorité, Prix cible | commande | |
| Prix demandé, Canal de vente | exemplaire en vente (canal aussi pour vente) | |
| Prix de vente, Frais de vente, Vendu le, Vente annulée le | vente | prix vide = inconnu |
| Contenu du coffret, Prix public | coffret | `1-3, 5` |
| Emprunteur, Prêté le, Rendu le | pret | |
| Nature, Montant | depense (nature aussi pour commande) | `achat`, `port`, `remboursement`, `revente` ; commande : `volume`, `suggestion`, `libre` |
| Devise | lignes avec montant | `EUR` |
| Note | exemplaire, commande | |
| ID série, ID édition, ID tome, ID exemplaire, ID créateurs | toutes | servent au rapprochement ; les laisser tels quels |

## Import

1. **Aperçu.** L'import est réellement joué puis défait : ce qui est annoncé est ce qui sera écrit. Créations, éléments déjà identiques,
   différences, erreurs avec numéro de ligne, colonnes ignorées.
2. **Confirmation**, pour la collection de l'aperçu et aucune autre. Si elle a changé entre-temps, un nouvel aperçu est demandé.
3. Une copie de la base est écrite juste avant (`backups/pre-import-*.db`), puis tout est écrit d'un bloc, ou rien.
4. **Annulation** possible pour les 5 derniers imports, tant que rien de ce qu'ils ont écrit n'a été modifié ou utilisé depuis.

Rapprochement, dans l'ordre : identifiant du tome (numéro vérifié), ISBN porté par un seul tome, puis série + édition + éditeur et numéro.
Plusieurs réponses possibles, ou un éditeur différent : l'édition est à confirmer, et ses lignes ne sont pas importées sans choix. Un ISBN
donné à plusieurs tomes du fichier ne sert plus à les reconnaître. Un créateur n'est jamais rapproché sur son seul nom.

Règles : ce qui manque est créé ; un champ vide ici est complété ; une valeur différente est signalée et **conservée** (option pour la
remplacer, sauf achats et ventes) ; rien n'est effacé ; un tome retiré ou vendu ici ne revient pas par un import.
Une vente dont l'exemplaire n'est ni ici ni dans le fichier est reprise seule : comptée, « à vérifier », sans rien remettre en stock.

Limites : 30 Mo, 100 000 lignes (50 000 pour un classeur Excel), 10 000 caractères par cellule.

### Tableau d'un autre logiciel

CSV (`;`, `,` ou tabulation), texte ou `.xlsx` : chaque colonne est associée à un champ, les en-têtes courants étant proposés. La
correspondance s'enregistre comme modèle et se réapplique aux fichiers qui ont les mêmes en-têtes. Dans ce cas :

- une ligne répétée n'ajoute pas d'exemplaire, sauf si vous le demandez ; une colonne « nombre d'exemplaires » est, elle, suivie ;
- les tomes précédant le plus grand numéro d'une série créée sont connus et manquants ;
- « Naruto T03 » est lu série « Naruto », tome 3, s'il n'y a pas de colonne pour le numéro.

## Ce que le fichier ne transporte pas

Note sur 10, avis, priorité, favori et envie d'une série ; listes personnelles ; budgets ; réglages, connecteurs, clés ; prix relevés en
boutique ; couvertures téléversées ; démographie ; suivis de créateurs ; séries retirées de la collection ; heures (seulement les dates) ; état
d'un exemplaire avant sa vente. Les corrections faites à la main sont exportées comme valeurs, sans leur verrou. Pour tout garder,
utilisez une **sauvegarde**, pas un export.

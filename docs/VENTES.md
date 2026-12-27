# Doublons et ventes

Noter un deuxième exemplaire, le mettre en vente, enregistrer ce qu'il a rapporté. MangaTrack ne publie aucune annonce et n'encaisse
rien : il tient vos comptes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/ventes-telephone-sombre.png">
  <img alt="Navigateur sur téléphone : onglet À vendre, résumé et doubles en stock" src="images/ventes-telephone-clair.png" width="280">
</picture>

## Ajouter un double

- **Collection › Doublons › Ajouter un exemplaire** ;
- ou, sur la fiche d'un tome, **Exemplaires**.

État, prix payé et emplacement sont propres à chaque exemplaire. Doublons montre aussi les séries que vous avez en plusieurs éditions :
ce ne sont pas des doubles à vendre, seulement un rappel.

## Mettre en vente

**Collection › À vendre › Mes doubles**, puis **Mettre en vente…** : prix souhaité et canal (bourse, site, ami), facultatifs. Cochez plusieurs
exemplaires pour les traiter ensemble.

Un exemplaire en vente **reste dans votre collection** et compte toujours dans votre stock. **Retirer de la liste** annule la mise en vente.

## Enregistrer une vente

**Vendu…** : prix réel, frais, date et canal. L'écran indique combien d'exemplaires il vous restera.

- L'exemplaire quitte le stock.
- Le résumé affiche la **recette**, puis le **net reçu** une fois les frais retirés.
- La recette va au registre, à part des dépenses : elle n'augmente pas votre budget.

### Prix inconnu

Un prix laissé vide n'est jamais inventé : la vente est marquée « prix inconnu », et la recette affiche « inconnue » si aucune vente n'a de
prix. Ses **frais comptent alors comme une dépense**. Quand le prix est connu, ils se déduisent de la recette.

Pour compléter un prix oublié : [Modifier la vente](#modifier-une-vente).

Si un seul exemplaire de la demande est refusé, rien n'est enregistré, et chaque refus est expliqué.

## Ce qui est refusé

| Situation | Que faire |
| --- | --- |
| **Dernière copie d'un tome** | elle ne se vend pas : seuls les doubles se vendent. Si vous ne l'avez plus, « Retirer de la collection » sur sa fiche |
| **Copie prêtée** | attendre son retour (« Rendu » dans Collection › Prêts), puis vendre |
| Copie en vente à prêter | la retirer d'abord de la liste |
| Copie déjà vendue | la vente existe déjà, dans Vendus |
| **Supprimer un exemplaire vendu** | annuler d'abord la vente |

« Supprimer l'exemplaire » sert à corriger une saisie faite par erreur, pas à noter une vente.

## Modifier une vente

**À vendre › Vendus › Modifier la vente** : prix, frais, date et canal. Le même exemplaire reste vendu et votre stock ne change pas.

- Les nouveaux montants **remplacent** les anciens au registre, ils ne s'y ajoutent pas. Changer la date déplace la recette vers le bon mois.
- Un prix vidé redevient « inconnu » ; 0 est un vrai prix.
- Si la vente a été modifiée ailleurs pendant votre saisie, rien n'est enregistré : fermez la fenêtre pour voir les valeurs actuelles.
- Une vente annulée ne se modifie plus.

## Annuler une vente

**À vendre › Vendus › Annuler la vente** : le même exemplaire revient dans votre stock, sa recette et ses frais quittent le registre. La vente
reste visible, marquée « Vente annulée ».

## Avec plusieurs personnes ou appareils

- Dans une collection partagée, un contributeur peut vendre ; un lecteur voit les ventes sans pouvoir agir ([droits](COLLECTIONS.md#partager-une-collection)).
- Mettre en vente, vendre, modifier et annuler demandent une connexion au serveur. Dans l'application Android, tout se fait sur le téléphone.

- Vente modifiée sur le téléphone et sur le serveur : les champs différents sont réunis. Si c'est le même champ, vous choisissez dans
  **Paramètres › Synchronisation** ; d'ici là, le registre du téléphone peut déjà afficher le montant du serveur.

### « Vente à vérifier » après une synchronisation

Le téléphone et le serveur ont fait deux choses incompatibles avant de se retrouver. Rien n'est défait sans vous : le choix se fait sur le
téléphone, dans **Paramètres › Synchronisation**, et vaut ensuite des deux côtés.

| Ce qui s'est passé | Garder le côté de la vente | Garder l'autre côté |
| --- | --- | --- |
| Vendu d'un côté, **prêté** de l'autre | la vente reste, le prêt est noté rendu aujourd'hui | la vente est annulée, le prêt continue |
| Double vendu d'un côté, **premier exemplaire retiré** de l'autre : il n'en resterait aucun | la vente reste, le premier exemplaire revient | la vente est annulée, le double revient en stock ; le premier reste retiré |

« Garder le téléphone » et « Garder le serveur » désignent l'appareil : l'écran rappelle ce que chacun a fait.

**Exemplaire supprimé sur un autre appareil** : la vente reste comptée, marquée « à vérifier » dans Vendus. Vous pouvez l'annuler ;
l'exemplaire ne reviendra pas, sa recette et ses frais quittent le registre.

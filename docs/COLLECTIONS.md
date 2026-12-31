# Comptes, collections et partage

Séparer plusieurs collections, donner un compte à quelqu'un, partager sans tout donner. Avec une seule collection, rien de tout cela
n'apparaît hors des réglages.

Les collections se règlent dans **Paramètres › Collections**, les personnes dans **Paramètres › Profil et comptes** (« Profils » dans
l'application Android). Le bouton de profil, en haut à droite, mène aux deux, change le thème et déconnecte.

## Plusieurs collections

Chaque collection a ses propres tomes, achats, budget, prêts, ventes et réglages. Une nouvelle collection est vide et privée.

1. **Nouvelle collection** : donnez un nom, puis **Créer la collection**.
2. **Ouvrir** l'affiche.

Dès la deuxième, une rangée de noms apparaît en haut de chaque écran : un geste suffit pour changer de collection, sur la même page et avec les mêmes
filtres quand ils existent des deux côtés. Le même choix est dans le sélecteur, en haut de l'écran sur téléphone et tablette, au-dessus de « Ajouter » sur ordinateur.

- Une série absente de l'autre collection laisse place à sa liste, avec l'explication.
- « Annuler » agit toujours dans la collection où le geste a été fait, même après un changement.
- Avant une vente ou un import, l'écran rappelle dans quelle collection vous êtes.
- Sans réseau, seules les collections déjà ouvertes sur l'appareil peuvent s'afficher.

### Toutes les collections

**Toutes les collections** montre vos collections réunies : totaux, séries, tomes et statistiques. Sur la fiche d'une série, marquez un tome possédé
ou lu directement ; si plusieurs collections ont la série, chaque bouton nomme la sienne. Pour le reste, ouvrez une collection depuis la ligne concernée.

- Un tome présent dans deux collections compte pour deux **possessions** et un seul **tome différent**.
- S'il est lu dans l'une et pas dans l'autre, les deux états restent visibles.
- Un achat noté dans deux collections compte deux fois dans les dépenses, sauf si vous dites le contraire dans « À vérifier ».
- Les collections archivées ne comptent que si vous le demandez.

### À vérifier

Sur l'accueil de cette vue, ManaKura pose la question et ne décide jamais seul :

| Ce qu'il voit | Vos choix |
| --- | --- |
| Deux séries de même titre, dans deux collections | **Réunir** ou **Laisser distinctes** |
| Le même achat noté dans deux collections | **Compter une fois**, **Deux achats**, ou **Retirer de…** l'une des deux |

Seul **Retirer de…** modifie une collection : le prix payé y est effacé, le tome reste possédé. Les autres choix ne changent que cette vue, pour vous seul, et se reprennent
dans **Déjà décidé**. Deux séries aux titres différents se réunissent depuis la fiche de l'une : **Réunir avec une autre série**.

### Personnages et classes

Chaque collection est un personnage. **Paramètres › Profil et comptes** (« Profils » dans l'application) les montre côte à côte avec leur classe, déduite des
démographies et des genres de leurs séries ; « Pourquoi cette classe ? » l'explique. La classe est rappelée en haut de l'écran, à côté du nom de la collection ouverte, et dans le menu du profil. C'est un simple habillage : ni niveau, ni classement, aucun effet sur vos
chiffres. Dans une collection partagée, la classe est celle de la collection, pas d'une personne.

### Archiver

**Archiver** rend une collection consultable mais plus modifiable. Ses liens publics, alertes et relevés de prix s'arrêtent. **Restaurer** la
rouvre à tout moment. Il faut garder au moins une collection ouverte.

### Supprimer

Une collection archivée peut être supprimée par son propriétaire : **Supprimer…**, puis son nom exact. L'écran montre d'abord ce qui sera
perdu, qui perd l'accès et quels téléphones sont associés, et propose d'enregistrer une sauvegarde.

**C'est définitif** : ni corbeille, ni annulation.

| Effacé | Gardé |
| --- | --- |
| Tomes, achats, prêts, ventes, réglages et couvertures de cette collection | Vos autres collections |
| Ses copies de sécurité internes et les points de retour qui ne concernent qu'elle | Les sauvegardes déjà faites, et les points de retour de tout le serveur |
| Partages, jeton d'API, calendrier, liste cadeaux, téléphones associés | Les comptes des personnes |

- La première collection (« Ma collection » à l'installation) s'archive, mais ne se supprime pas : elle porte aussi le compte et les réglages
  du serveur.
- **Téléphone associé** : il garde ses données et affiche que la collection a été supprimée du serveur. Dissociez-le, ou associez-le à une
  autre collection.
- **Sur le téléphone** : supprimer une collection associée ne supprime pas celle du serveur. Si le serveur ne répond pas à ce moment, retirez
  le téléphone de sa liste dans Paramètres › Synchronisation, côté serveur.
- **La retrouver** : restaurez une sauvegarde faite avant. Complète, elle ramène la collection **sans ses partages** ni ses téléphones,
  à redonner un par un. Sauvegarde de cette seule collection : créez une collection vide, ouvrez-la, puis restaurez dedans.
- « Un fichier est encore utilisé » ou « une synchronisation est en cours » : rien n'est supprimé, réessayez un instant après. Un arrêt en
  plein milieu est repris au démarrage suivant.

## Donner un compte à quelqu'un

Sur un serveur, un administrateur ajoute un compte : nom sans espace, mot de passe provisoire d'au moins 10 caractères, rôle. La
personne change ensuite son mot de passe dans Paramètres › Profil et comptes. Son compte commence avec une collection vide, qu'elle seule voit.

| Rôle sur le serveur | Peut |
| --- | --- |
| Membre | gérer ses collections et les partager |
| Administrateur | en plus, gérer les comptes et les sauvegardes du serveur |

**Un administrateur n'ouvre pas les collections des autres dans l'application. Il a toutefois accès aux fichiers du serveur**, donc à leur
contenu : n'ouvrez un compte que chez quelqu'un de confiance.

**Désactiver** un compte le déconnecte et ferme aussi son jeton d'API, son calendrier, sa liste cadeaux et ses téléphones. Ses collections sont
conservées, et le compte peut être réactivé.

**Supprimer…** n'apparaît que sur un compte désactivé. L'écran montre des quantités (tomes, achats, prêts), jamais le nom ni le contenu des
collections ; il faut ensuite saisir le nom du compte. Le compte et **toutes ses collections** sont effacés d'un bloc, ou rien ne l'est.
**C'est définitif** : faites d'abord une sauvegarde complète du serveur si vous voulez en garder une trace. Votre propre compte et le premier
compte du serveur ne se suppriment pas.

## Partager une collection

**Partager**, puis le nom exact d'un compte du même serveur et un droit. Seul le propriétaire partage ; il change le droit ou retire l'accès
quand il veut.

| | Lecteur | Contributeur | Propriétaire |
| --- | --- | --- | --- |
| Voir les tomes et chercher | oui | oui | oui |
| **Voir les dépenses, prix payés, budget, prêts et notes** | **oui** | oui | oui |
| **Exporter la liste des tomes (CSV, Excel)** | **oui** | oui | oui |
| Modifier : tomes, achats, prêts, ventes, imports | non | oui | oui |
| Réglages, clés, sauvegardes, téléphones, partage | non | non | oui |

**Il n'existe pas de partage qui cache les dépenses.** Pour montrer seulement ce que vous aimeriez recevoir, utilisez plutôt la
[liste cadeaux](utilisation.md#envies).

La personne retrouve la collection dans son sélecteur, avec votre nom. **Quitter** la retire de sa liste sans rien modifier.

En lecture seule (partage en lecture ou collection archivée), un bandeau l'indique et les boutons qui modifient n'apparaissent pas.
Un lecteur garde l'export, la disposition de son accueil et ses créateurs suivis. Rien n'est demandé aux sites extérieurs en son nom : il voit
les informations déjà enregistrées par le propriétaire.

## Changer un mot de passe

Paramètres › Profil et comptes. Vos autres navigateurs sont déconnectés, mais **quatre accès restent ouverts**, car ils n'utilisent pas le mot de
passe :

- le jeton d'API ;
- l'adresse du calendrier ;
- l'adresse de la liste cadeaux ;
- les téléphones associés.

Si vous pensez que quelqu'un a eu accès à votre compte, cochez **Révoquer aussi ces accès** : ils sont coupés dans toutes vos
collections. Il faut ensuite associer de nouveau vos téléphones et redonner les adresses. La même case existe quand un administrateur
remplace le mot de passe d'un compte.

Un mot de passe fixé par le déploiement se change sur le serveur ([configuration](configuration.md)).

## Plusieurs personnes sur le même navigateur

Les modifications faites hors ligne restent rangées par compte. À la déconnexion, **Envoyer**, **Garder** ou **Effacer** décide de ce qu'elles
deviennent ([détail](utilisation.md#apparence-compte-options-avancées)). Sur un appareil qui n'est pas à vous, envoyez-les ou effacez-les.

## Sur le téléphone, sans serveur

L'application Android a des **profils** au lieu de comptes, chacun avec ses collections. **Un profil n'est pas une protection** : toute
personne qui tient le téléphone déverrouillé peut les ouvrir tous. Le partage demande un serveur.

Un profil fermé se supprime avec toutes ses collections, après saisie de son nom. Le profil ouvert et le premier profil ne se suppriment pas.

## Serveur et application Android

Mettez-les à jour **ensemble**. Ils n'échangent que s'ils ont la même version de données ; sinon la synchronisation attend, sans rien
perdre, et un message dit lequel mettre à jour ([sur téléphone](MOBILE.md#mises-à-jour)).

Pour l'administrateur du serveur : [sécurité](SECURITY.md#comptes-collections-et-droits-2026-12-27).

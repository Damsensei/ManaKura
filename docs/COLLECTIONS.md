# Comptes, collections et partage

Séparer plusieurs collections, donner un compte à quelqu'un, partager sans tout donner. Avec une seule collection, rien de tout cela
n'apparaît hors des réglages.

Tout est dans **Paramètres › Profil et collections**, appelé « Profil » dans ce guide. On y trouve les collections, les comptes,
son mot de passe et la déconnexion.

## Plusieurs collections

Chaque collection a ses propres tomes, achats, budget, prêts, ventes et réglages. Une nouvelle collection est vide et privée. Sur un serveur, seul un Admin en crée.

1. Dans **Profil**, **Nouvelle collection** : donnez un nom, puis **Créer la collection**. Son personnage apparaît aussitôt dans **Personnage**.
2. **Ouvrir** l'affiche.

Dès la deuxième, une rangée de noms apparaît en haut de chaque écran : un geste suffit pour changer de collection, sur la même page et avec les mêmes
filtres quand ils existent des deux côtés. La rangée reste visible quand la page défile.

- Une série absente de l'autre collection laisse place à sa liste, avec l'explication.
- « Annuler » agit toujours dans la collection où le geste a été fait, même après un changement.
- Avant une vente ou un import, l'écran rappelle dans quelle collection vous êtes.
- Sans réseau, seules les collections déjà ouvertes sur l'appareil peuvent s'afficher.

### Une seule source pour toutes

Un import relié (MangaCollec) se règle dans une collection et sert à toutes les vôtres : les écarts comparent la source à leur ensemble. Ailleurs,
Connecteurs indique « Relié pour tout le profil » ; il n'y a rien à ressaisir.

### Déplacer des séries

Menu **⋯** d'une série, ou **Sélectionner** dans la Collection pour en prendre plusieurs, puis **Déplacer**. Choisissez la collection : la fenêtre
dit ce qui part avant que vous confirmiez.

- Tout suit la série : tomes, doubles, lectures, notes, prix payés, prêts, commandes, ventes, listes et couvertures choisies. Les dépenses quittent
  le budget de l'une pour celui de l'autre, à la même date.
- **Série déjà présente là-bas** : les deux se réunissent. Un tome possédé des deux côtés devient un double. Ce qui y était noté est gardé, et complété.
- **Ce qui reste ici**, avec la raison : une série dont le même tome est commandé des deux côtés, ou le même coffret possédé des deux côtés.
- Le nom et la voie du personnage restent avec leur collection ; son niveau suit les tomes.
- Une série venue d'une source connectée est masquée dans la collection de départ : la source ne l'y remet pas.
- Il faut pouvoir modifier les deux collections. Pour revenir en arrière, déplacez la série dans l'autre sens ; si deux séries ont été réunies, elles le restent.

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

Chaque collection est un personnage. La page **Personnage** montre sa classe, déduite des
démographies et des genres de ses séries ; « Pourquoi ce titre ? » l'explique. La classe est rappelée en haut de l'écran, à côté du nom de la collection ouverte. Son niveau vient des tomes possédés et surtout lus, jamais des montants. C'est un simple habillage : aucun classement, aucun effet sur vos
chiffres ([utilisation](utilisation.md#personnage), [règles complètes](personnage/README.md)). Dans une collection partagée, la classe est celle de la collection, pas d'une personne.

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

Sur un serveur, un Admin ajoute un compte dans **Profil** : nom sans espace, mot de passe provisoire d'au moins 10 caractères, rôle, puis les collections à
ouvrir, ou le nom d'une nouvelle. La personne change ensuite son mot de passe dans **Profil › Mon compte**.

| | Viewer | Utilisateur | Admin |
| --- | --- | --- | --- |
| Collections ouvertes | celles qu'on lui associe | celles qu'on lui associe | les siennes |
| Voir les séries, le descriptif, les tomes possédés et manquants | oui | oui | oui |
| **Voir les prix, dépenses, budget, prêts, lectures et notes** | **non** | oui | oui |
| Ajouter et retirer des tomes, noter achats, ventes et prêts, importer, régler la collection | non | oui | oui |
| Exporter la liste des tomes (CSV, Excel) | non | oui | oui |
| Créer, renommer, archiver ou supprimer une collection | non | non | oui |
| Clés, envois, boutiques, lien public, sauvegardes, téléphones associés par code, comptes | non | non | oui |

Le premier compte du serveur est Admin. **Modifier** change le rôle ou les collections d'un compte à tout moment ; l'effet est immédiat, téléphones compris.
Un compte qui possède déjà ses propres collections ne peut pas devenir Viewer.

### Ses propres collections

Au départ, seul l'Admin crée des collections. **Profil et collections › Collections des utilisateurs** permet à un Utilisateur de déposer les siennes en synchronisant son téléphone ou son serveur.
Il en est alors propriétaire : l'Admin ne les voit pas. Un Viewer ne dépose rien.

### L'inviter dans l'application Android

1. Sur la ligne du compte, **Inviter** : copiez le lien, ou envoyez-le par e-mail depuis votre messagerie.
2. La personne ouvre ce lien sur son téléphone, installe l'application, puis ouvre l'invitation. Si rien ne s'ouvre, elle colle le lien dans
   **Paramètres › Synchronisation**.

Ses collections arrivent, et elles seules. Un Viewer garde la dernière vitrine reçue, consultable sans réseau. Le lien sert **une seule fois**, pendant
7 jours ; un nouveau lien annule le précédent. Le téléphone doit joindre le serveur (même Wi-Fi ou VPN). Une collection associée après l'invitation
demande un nouveau lien.

### Droits de l'administrateur

**Un administrateur n'ouvre pas les collections des autres dans l'application. Il a toutefois accès aux fichiers du serveur**, donc à leur
contenu : n'ouvrez un compte que chez quelqu'un de confiance.

**Désactiver** un compte le déconnecte et ferme aussi son jeton d'API, son calendrier, sa liste cadeaux et ses téléphones. Ses collections sont
conservées, et le compte peut être réactivé.

**Supprimer…** n'apparaît que sur un compte désactivé. L'écran montre des quantités (tomes, achats, prêts), jamais le nom ni le contenu des
collections ; il faut ensuite saisir le nom du compte. Le compte et **toutes ses collections** sont effacés d'un bloc, ou rien ne l'est.
**C'est définitif** : faites d'abord une sauvegarde complète du serveur si vous voulez en garder une trace. Votre propre compte et le premier
compte du serveur ne se suppriment pas.

## Montrer une collection

Deux façons, qui montrent exactement la même chose : titres, auteurs, éditeurs, éditions, descriptif, tomes possédés et manquants. **Jamais un prix, une dépense, un
prêt, une lecture ni une note.**

- **À quelqu'un qui a un compte** : donnez-lui le rôle Viewer.
- **À n'importe qui, sans compte** : dans **Profil**, **Lien public**, puis **Créer le lien public**. Toute personne qui a l'adresse peut ouvrir la page, chercher
  une série et filtrer celles qui ont des manquants. Elle n'est pas proposée aux moteurs de recherche. **Remplacer le lien** change l'adresse, **Couper le lien** la ferme ; archiver la
  collection la ferme aussi. Le lien ne fonctionne que pour qui peut joindre votre serveur.

Pour montrer seulement ce que vous aimeriez recevoir, utilisez plutôt la [liste cadeaux](utilisation.md#envies).

La personne retrouve la collection dans sa rangée, avec votre nom. **Quitter** la retire de sa liste sans rien modifier.

### Venant de la 0.19.0 ou d'une version antérieure

- Un partage « en lecture » suit la nouvelle règle : la personne ne voit plus que la vitrine, sans dépenses ni export.
- Un partage « en modification » devient celui d'un Utilisateur : il règle aussi la collection, sauf ce qui reste à l'Admin.
- Un compte déjà créé garde les collections qu'il possède, mais n'en crée plus de nouvelles.

## Changer un mot de passe

Profil › Mon compte. Vos autres navigateurs sont déconnectés, mais **cinq accès restent ouverts**, car ils n'utilisent pas le mot de
passe :

- le jeton d'API ;
- l'adresse du calendrier ;
- l'adresse de la liste cadeaux ;
- le lien public ;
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

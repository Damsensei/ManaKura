# Mises à jour de l'application Android

**Vous avez un serveur ? Mettez-le à jour en même temps que l'application** : ils n'échangent qu'avec la même
[version de données](#version-de-données). Le serveur se met à jour autrement ([installation](installation.md#mise-à-jour)), jamais tout seul.

**De la 0.16.0 ou d'une version antérieure à la 0.17.0**, le bouton de mise à jour ne suffit pas : suivez [ce passage](MOBILE.md#passer-à-la-0170), une seule fois.

## Sur le téléphone

L'accueil annonce une nouvelle version : touchez **Mettre à jour**. Une seule fenêtre cherche, télécharge, vérifie, puis laisse Android demander
sa confirmation. **Plus tard** masque l'annonce pendant une semaine. Le même bouton est dans
**Paramètres › Mises à jour**, avec ces réglages :

| Réglage | Au départ | Effet |
| --- | --- | --- |
| Vérifier automatiquement (une fois par jour) | non | cherche une version : une fois par jour application fermée, au plus une fois par heure quand vous l'ouvrez |
| Me prévenir quand une version est disponible | oui | une notification, même application fermée, et l'annonce sur l'accueil ; coupé, il ne reste que cette page |
| Télécharger automatiquement | oui | si la vérification automatique est active |
| Seulement en Wi-Fi | oui | sinon, le forfait mobile peut servir ; un téléchargement demandé à la main pose la question |
| Installer sans me demander, quand Android l'accepte | non | visible à partir d'Android 12 |

La notification dépend de la vérification automatique. Elle est silencieuse, n'arrive qu'une fois par version et ouvre Paramètres › Mises à jour. À partir
d'Android 13, il faut l'autoriser : si elle est refusée, cette page le dit et mène au réglage d'Android.

L'application propose une seule fois, sur l'accueil, d'activer la vérification automatique. Le bouton marche aussi sans elle. Un
téléchargement interrompu reprend où il s'est arrêté.

De la 0.12.0 à la 0.13.1, les étapes sont encore séparées : **Vérifier maintenant**, **Télécharger**, puis **Installer**.

De la 0.12.0 à la 0.14.0, ces réglages sont dans Paramètres › Aide et diagnostic.

**Depuis la 0.11.0**, ces réglages n'existent pas encore : touchez Paramètres › Aide et diagnostic › **Chercher une mise à jour**.

La première fois, Android demande d'autoriser ManaKura à installer des applications, puis de confirmer chaque installation. **Android a
toujours le dernier mot** : même avec le dernier réglage actif, il peut exiger une confirmation, et l'installation n'est jamais garantie
silencieuse. Refuser ne perd rien : le fichier vérifié reste prêt.

Collections, réglages et association au serveur sont conservés. Désinstaller l'application, en revanche, efface la collection :
[sauvegardez](SAUVEGARDES.md) d'abord.

### D'où vient le fichier

De la version stable publiée sur GitHub, ou de votre serveur s'il est associé et propose une version au moins aussi récente. Brouillons et
préversions sont ignorés, comme toute étiquette autre que `vX.Y.Z` (`v0.12.0-rc1`, `nightly-…`). Aucune donnée de votre collection n'est envoyée.

### Ce qui est vérifié avant toute installation

1. Taille et empreinte SHA-256 annoncées.
2. Nom du paquet, `fr.manakura.app`.
3. `versionCode` supérieur à celui installé.
4. Signature : la même que l'application installée. Un serveur la compare au certificat de publication inscrit dans son code.

Android contrôle de nouveau la signature à l'installation. Un fichier refusé est effacé et n'est plus téléchargé automatiquement ; vous
pouvez toujours le redemander, et une version suivante est cherchée normalement.

### Version de données

Un téléphone et son serveur n'échangent que s'ils ont la même version de données (schéma). Si une version de l'application prend de
l'avance sur votre serveur, l'écran l'explique avant de télécharger. L'installer reste possible : la synchronisation attend alors la mise
à jour du serveur, et rien n'est perdu.

Dans l'autre sens, un serveur plus récent refuse l'échange avant toute écriture. L'application le signale, propose de se mettre à jour et
garde vos modifications : elles partent au premier échange suivant.

## Sur un serveur

L'image Docker contient un APK. Si le connecteur « GitHub » est actif, le serveur cherche aussi chaque jour une version plus récente, la
vérifie et la garde dans `DATA_DIR/apk/` (volume de données, donc conservée quand l'image change). Paramètres › Mises à jour
n'en rappelle que le numéro. Le serveur propose le plus récent des deux fichiers ; une panne ou un fichier refusé laisse le
précédent en place. Limite de GitHub atteinte : nouvel essai à la date qu'il indique.

Une version dont les données ne correspondent pas à celles du serveur n'est pas prise automatiquement.

`GET /api/mobile` décrit le fichier proposé : `version`, `code`, `schema`, `size`, `sha256`, `url`. `code` et `schema` valent `null` pour un
APK qui ne les annonce pas.

## Publier une version

Étapes : [android/README.md](../android/README.md#publier-une-version). La fiche `ManaKura.json` accompagne l'APK et porte `code` et `schema`.
La CI relit l'APK et refuse de publier si le nom, la version, la signature ou l'empreinte ne correspondent pas.

Changer le schéma de la base impose un nouvel APK : sinon le serveur propose une application qui ne peut pas échanger avec lui.

## Ce qui a été essayé

- **Tests automatiques, avec de fausses versions GitHub** : limites, reprise, fichier tronqué ou modifié, mauvais paquet, mauvais signataire,
  version plus ancienne, préversion, schéma différent, stockage plein, cache du serveur.
- **Émulateur Android 15, avec des clés de signature jetables** : signature étrangère refusée, autorisation, annulation puis nouvel essai,
  installation avec données conservées, installation application fermée, version optimisée (R8).
- **Émulateur, avec le vrai GitHub et la version publique 0.11.0** (27 décembre 2026) : recherche, téléchargement, coupure et reprise, taille et
  empreinte, question sans Wi-Fi, tâche automatique application fermée. L'application d'essai avait une autre signature : elle a refusé
  l'installation, comme prévu.
- **Émulateur, bouton unique de la 0.13.2** (29 décembre 2026) : version publique trouvée et téléchargée depuis GitHub, puis refusée car l'application
  d'essai a une autre signature ; hors ligne, fichier déjà prêt, autorisation d'Android, annulation, nouvel essai, installation, données conservées.
- **Émulateur, notification de la 0.15.0** (29 décembre 2026) : autorisation refusée puis donnée, version publique trouvée sur GitHub, notification application
  fermée, rien quand elle est ouverte ou quand le réglage est coupé, une seule fois par version, ouverture de la bonne page.
- **Pas essayé** : installation d'un APK signé par la clé de publication depuis GitHub, téléphone réel, autres versions d'Android.

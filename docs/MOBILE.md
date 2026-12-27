# MangaTrack sur téléphone

| Étape | Statut | Ce que ça apporte |
| --- | --- | --- |
| Application Android (APK) | ✅ Bêta | MangaTrack complet sur le téléphone, **sans serveur ni compte**. |
| Synchronisation avec un serveur | ✅ Bêta, facultative | Même collection sur le téléphone et sur votre serveur, même après des modifications hors ligne. |
| Site sur l'écran d'accueil (iPhone, Android) | ✅ Disponible | Nécessite votre serveur. |
| Stores et application iPhone | 🔜 À venir | Demande des comptes développeur. |

## Installer l'application Android

Le nouveau design et les sauvegardes programmées arriveront dans le prochain APK : la version 0.11.0 ne les contient pas
([état de chaque fonction](FONCTIONS.md#fonctions-par-mode)).

Android 10 ou plus récent, processeur 64 bits (arm64), environ 25 Mo.

1. Téléchargez `MangaTrack.apk`, au choix :
   - depuis GitHub : [dernière version](https://github.com/Damsensei/MangaTrack/releases/latest) ;
   - depuis votre serveur : page de connexion ouverte sur le téléphone, ou **Paramètres › Synchronisation**.
2. Ouvrez le fichier et autorisez l'installation si Android le demande.

C'est prêt : ajoutez une série, scannez un tome ou importez un fichier. La collection est enregistrée sur le téléphone.
C'est le même fichier signé aux deux endroits.

**Sans serveur, pensez aux sauvegardes** : désinstaller l'application, perdre ou réinitialiser le téléphone efface la collection.
**Paramètres › Sauvegardes** enregistre une copie complète dans le dossier de votre choix, seule si vous le voulez. Gardez-en une ailleurs que
sur le téléphone. Un échec se voit sur cet écran, sans notification. Google Drive, OneDrive, Dropbox, carte SD et clé USB n'ont pas été
essayés. Guide : [Sauvegarder](SAUVEGARDES.md#sur-le-téléphone).

## Synchroniser avec votre serveur (facultatif)

Le serveur et l'application doivent être en 0.11 ou plus récent, et le téléphone doit joindre le serveur (même Wi-Fi ou VPN).

1. Sur le serveur : **Paramètres › Synchronisation › Associer un téléphone**. Un code s'affiche, valable 10 minutes.
2. Dans l'application : **Paramètres › Synchronisation**, saisissez l'adresse du serveur (par exemple `192.168.1.162:10020`) et le code.

<p align="center">
  <img alt="Application Android sur émulateur : Paramètres › Synchronisation, adresse du serveur et code d'association" src="images/apk-synchro-clair.png" width="280">
</p>

Si vous ouvrez le serveur dans le navigateur du téléphone, « Ouvrir l'application de ce téléphone » remplit les deux champs.

Ensuite tout est automatique quand l'application est ouverte : à l'ouverture, dans la minute après une modification sur le
téléphone, et toutes les cinq minutes pour ce qui vient du serveur. Hors ligne, les modifications attendent.

- **Même information modifiée des deux côtés** : rien n'est écrasé, l'écart attend votre choix dans Paramètres › Synchronisation.
  Deux informations différentes d'un même tome sont réunies sans rien demander.
- **Beaucoup d'éléments disparus d'un côté** (plus de 20 et plus de 10 %, par exemple après une restauration) : la synchronisation
  s'arrête et demande s'il faut les garder ou les supprimer.
- **Ce qui reste propre à chaque appareil** : mot de passe, clés des services, thème, organisation de l'accueil.
- **Avant le premier échange** : une série créée à la main des deux côtés reste en double ; supprimez l'une des deux.
- **Téléphone perdu** : Paramètres › Synchronisation › Révoquer, sur le serveur. **Dissocier**, sur le téléphone, garde les deux collections.

### « Certificat privé »

L'installation Docker crée sa propre autorité de certification, inconnue d'Android. À l'association, l'application affiche son
empreinte ; acceptez depuis votre réseau. Pour la comparer, sur le serveur :

```sh
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./mangatrack-root.crt
openssl x509 -in mangatrack-root.crt -noout -fingerprint -sha256
```

Ensuite, seul un certificat signé par cette autorité est accepté. S'il change (volume `caddy_data` recréé), dissociez puis
associez de nouveau. Avec un certificat public, rien n'est demandé.

## Mises à jour

**Paramètres › Aide et diagnostic › Application Android › Vérifier maintenant**. L'application cherche sur GitHub, ou sur votre serveur s'il
est associé, vérifie le fichier, puis le propose à Android. La collection est conservée. Vérification et téléchargement peuvent se faire
seuls ; l'installation, seulement quand Android l'accepte.

**Mettez le serveur et l'application à jour ensemble** : ils n'échangent que s'ils ont la même version de données. Sinon un message dit lequel
mettre à jour ; rien n'est perdu entre-temps. Guide : [Mises à jour](MISES-A-JOUR.md).

## Autorisations demandées à Android

| Autorisation | Pourquoi |
| --- | --- |
| Appareil photo | scanner un code-barres ; demandée au premier scan, facultative |
| Installer des applications | mettre MangaTrack à jour ; demandée à la première mise à jour, facultative |
| Mettre à jour sans confirmation | seulement si vous activez ce réglage, et si Android l'accepte |
| Réseau et état du réseau | sources connectées, synchronisation, mises à jour ; attendre le Wi-Fi |
| Démarrage du téléphone | reprendre les sauvegardes et vérifications programmées après un redémarrage |

L'application n'a pas accès à vos fichiers : elle ne voit que le dossier ou le fichier que vous choisissez pour une sauvegarde.

**Venir de la 0.10.0** (qui affichait seulement le serveur) : installez la nouvelle version par-dessus, puis associez le téléphone.
L'adresse est déjà remplie, il ne manque que le code.

## Limites

- Alertes et relevés de prix ne tournent que lorsque l'application est ouverte. Avec un serveur associé, c'est lui qui s'en charge.
  Seules la sauvegarde programmée et la recherche de version fonctionnent application fermée.
- Pas de liste cadeaux ni d'agenda en ligne depuis le téléphone : il faut un serveur pour les publier.
- La base est dans l'espace privé de l'application, protégé par Android ; elle n'a pas de chiffrement supplémentaire.

## Installer sur iPhone (site)

Ouvrez l'adresse de votre serveur dans Safari, puis Partager › « Sur l'écran d'accueil ». La dernière copie reste consultable hors
ligne ; les coches de lecture et de possession partent au retour du réseau.

## Fonctionnement

- L'application contient le même code Python que le serveur ([android/README.md](../android/README.md)) et la même interface. Il n'y a
  donc qu'une logique et qu'une interface à maintenir.
- Le téléphone retient le dernier état commun. À chaque échange il compare trois versions (téléphone, serveur, dernier état commun),
  ce qui ne dépend d'aucune horloge. C'est toujours lui qui appelle le serveur.
- Mesures avec 10 000 tomes, sur émulateur (pas un téléphone d'entrée de gamme) : premier échange 7 s, échange sans changement 0,6 s.

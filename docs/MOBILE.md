# MangaTrack sur téléphone

| Étape | Statut | Ce que ça apporte |
| --- | --- | --- |
| 1. Application web installable (PWA) | ✅ Disponible | Le site sur l'écran d'accueil (iPhone, Android). |
| 2. Application Android (APK) | ✅ Disponible, bêta | La même interface, une seule adresse à saisir, scan des codes-barres, copie hors ligne même avec le certificat privé de Docker. **Nécessite votre serveur.** |
| 3. Mode autonome sur le téléphone | 🛠 En préparation | MangaTrack sans serveur. |
| 4. Synchronisation téléphone ⇄ serveur | 🛠 En préparation | Chacun envoie ses changements à l'autre ; les conflits deviennent des écarts à arbitrer. |
| 5. Stores et application iPhone | 🔜 À venir | Demande des comptes développeur. |

## Installer l'application Android

Android 10 ou plus récent.

1. Téléchargez `MangaTrack.apk`, au choix :
   - depuis votre serveur : page de connexion ouverte sur le téléphone, ou **Paramètres › Aide et diagnostic › Sur votre téléphone** ;
   - depuis GitHub : [dernière version](https://github.com/Damsensei/MangaTrack/releases/latest).
2. Ouvrez le fichier et autorisez l'installation si Android le demande.
3. Saisissez l'adresse de votre serveur, par exemple `192.168.1.162:10020`, puis connectez-vous comme d'habitude.

C'est le seul réglage. Sur le téléphone, le bouton « Ouvrir avec cette adresse » la remplit pour vous.
Le téléphone doit joindre le serveur (même Wi-Fi ou VPN). C'est le même fichier signé aux deux endroits.

### « Certificat privé »

L'installation Docker crée sa propre autorité de certification, inconnue d'Android. À la première connexion,
l'application affiche son empreinte ; acceptez depuis votre réseau. Pour la comparer, sur le serveur :

```sh
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./mangatrack-root.crt
openssl x509 -in mangatrack-root.crt -noout -fingerprint -sha256
```

Ensuite, seul un certificat signé par cette autorité est accepté. « Identité du serveur changée » apparaît si le volume
`caddy_data` a été recréé : reconnectez-vous depuis votre réseau. Avec un certificat public, rien n'est demandé.

### Hors ligne, mises à jour, changement de serveur

- **Hors ligne** : dernière copie consultable ; coches de lecture et de possession envoyées au retour du réseau.
- **Interface** : elle vient du serveur, donc se met à jour avec lui. L'application elle-même change rarement ; elle propose alors
  la version fournie par votre serveur, et Android demande confirmation.
- **Changer de serveur** : Paramètres › Aide et diagnostic, ou appui long sur l'icône.

| Message | Que faire |
| --- | --- |
| « ce n'est pas un MangaTrack 0.10 ou plus récent » | mettre le serveur à jour |
| « Le certificat de ce serveur n'est pas reconnu » | mettre à jour, puis `docker compose restart proxy` ; autre proxy : installer son autorité dans Android |
| « Le certificat ne correspond pas à cette adresse » | utiliser l'adresse de `SITE_ADDRESS` |

## Installer sur iPhone (application web)

Ouvrez l'adresse de MangaTrack dans Safari, puis Partager › « Sur l'écran d'accueil ».

## Principes retenus pour la suite

Ces choix guident le développement ; ils ne sont pas encore implémentés.

### Une seule interface

L'interface actuelle (`app/static/v4`, JavaScript sans build) est déjà pensée mobile d'abord et
installable. L'application Android la réutilise telle quelle dans une coque native
(voir [android/README.md](../android/README.md)) ; le mode autonome fera de même.

### Mode autonome : la logique métier sur l'appareil

Aujourd'hui, les calculs (collection effective, manquants, budget, plan d'achat) sont faits par le
serveur Python (`app/catalog.py`, `app/purchases.py`…). Pour fonctionner sans serveur, le
téléphone doit :

- stocker toute la base sur l'appareil (IndexedDB, ou SQLite dans l'application native) ;
- exécuter la même logique. Pistes étudiées : porter les modules de calcul en JavaScript, ou
  exécuter le code Python existant dans le navigateur (WebAssembly). Le choix sera fait sur un
  prototype, en mesurant le temps de démarrage sur un téléphone d'entrée de gamme.

Les connecteurs (MangaCollec, AniList, boutiques) restent soumis aux mêmes règles qu'aujourd'hui :
désactivés par défaut, pages et API publiques uniquement, aucun contournement anti-robot.

### Synchronisation : journal de changements

- Chaque appareil (serveur, téléphone) tient un **journal de changements** horodaté
  (élément, champ, valeur, appareil). Le serveur fournit déjà la base : la version des données
  (`ETag` de `/api/data`) et la file d'écritures hors ligne (`core/offline.js`).
- À la reconnexion, chaque côté envoie les changements que l'autre n'a pas vus.
- **Conflit** (même élément modifié des deux côtés depuis la dernière synchronisation) : aucune
  fusion silencieuse. L'écart est présenté comme dans « Écarts entre sources » (garder le téléphone,
  garder le serveur, ignorer).
- Appairage : un code ou QR code affiché par le serveur, valable quelques minutes ; jeton propre
  à l'appareil, révocable depuis le serveur.

### Mises à jour

- Serveur : **Paramètres › Application et mises à jour** consulte les versions publiées sur
  GitHub (connecteur « GitHub (mises à jour) », désactivé par défaut, au plus une vérification par
  jour). Rien n'est installé automatiquement : la mise à jour reste celle du déploiement.
- PWA : le service worker récupère la nouvelle version de l'interface au chargement suivant.
- Applications des stores : mises à jour par le store ; l'application vérifie que la version du
  serveur appairé est compatible avant de synchroniser.

## Questions ouvertes

- Hébergement des applications des stores (comptes développeur Apple et Google).
- Taille maximale de collection à garantir en mode autonome (objectif : 10 000 tomes).
- Chiffrement de la copie locale sur l'appareil.

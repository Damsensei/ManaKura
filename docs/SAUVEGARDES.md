# Sauvegarder, restaurer, synchroniser

Paramètres › Sauvegardes, sur le site comme dans l'application Android. Trois gestes différents :

| Geste | Ce qu'il fait | Ce qu'il ne fait pas |
| --- | --- | --- |
| **Sauvegarder** | écrit une copie complète, datée et vérifiée, là où vous le décidez | ne change rien à vos collections |
| **Restaurer** | remplace vos données par celles d'une copie, après un aperçu | ne fusionne pas : ce qui n'est pas dans la copie part dans un point de retour |
| **Synchroniser** | garde un téléphone et votre serveur personnel identiques | ne protège pas d'une erreur : une suppression est recopiée elle aussi |

**Votre collection n'existe que sur votre téléphone ?** Un téléphone perdu, cassé ou réinitialisé, ou l'application désinstallée,
et elle disparaît. Une copie restée sur ce même téléphone ne suffit pas : gardez-en une ailleurs.

## Ce que contient une sauvegarde

- Toutes les collections : catalogue, possession, lecture, prêts, exemplaires, ventes, achats et budget.
- Couvertures ajoutées, réglages, listes et préférences.
- Noms des comptes ou profils, droits, suivis de créateurs.

N'y sont jamais : mots de passe et sessions, clés et jetons des services connectés, adresses secrètes, association entre un téléphone
et un serveur, thème et affichage propres à chaque appareil. Après une restauration sur un nouvel appareil, ressaisissez les clés de vos
sources connectées et refaites l'association.

## Sur le téléphone

<p align="center">
  <img alt="Application Android sur émulateur : Paramètres › Sauvegardes, état des copies et choix du dossier" src="images/apk-sauvegardes-clair.png" width="280">
</p>

1. **Choisir un dossier** : le sélecteur d'Android s'ouvre. Android refuse la racine du stockage et « Téléchargements » : créez ou
   choisissez un sous-dossier, par exemple `Documents/Sauvegardes`.
2. **Sauvegarder maintenant** : la copie est écrite, relue en entier et comparée à l'original avant d'être annoncée.
3. **Sauvegarde programmée** : chaque jour, chaque semaine ou chaque mois, avec le nombre de copies à garder. Les plus anciennes ne
   sont effacées qu'après une nouvelle copie vérifiée.
4. **Enregistrer une copie ailleurs…** : un fichier unique, à l'endroit de votre choix, sans changer le dossier habituel. L'écran garde
   sa date, son nom, son emplacement et dit si elle est complète, à part des copies du dossier.
   Donnez-lui un nouveau nom : si l'écriture est coupée pendant le remplacement d'une ancienne copie, cette ancienne copie est perdue.

Après 30 jours sans nouvelle copie complète (deux périodes si la fréquence est mensuelle), l'écran signale une **copie ancienne**. Il dit aussi quand
aucune copie automatique n'est réglée. Une copie unique est relue juste après son écriture ; ensuite, MangaTrack ne peut pas vérifier que le
fichier existe toujours.

La sauvegarde programmée fonctionne application fermée et reprend après un redémarrage du téléphone. Android choisit le moment exact et
attend que la batterie ne soit pas faible. Un « Forcer l'arrêt » dans les réglages d'Android la suspend jusqu'à la prochaine ouverture de
MangaTrack. L'écran montre le dernier succès, le dernier essai et la dernière erreur ; il n'y a pas de notification d'échec.

### Où ranger la copie

« Vérifié » : essayé dans l'émulateur Android 15, avec l'application réelle et des données fictives.

| Emplacement | Dossier automatique | Copie unique | Restaurer |
| --- | --- | --- | --- |
| Stockage du téléphone | vérifié (Documents) | vérifié (Téléchargements) | vérifié |
| Carte SD, clé USB | non vérifié | non vérifié | non vérifié |
| Google Drive | non vérifié, sans doute impossible | non vérifié | non vérifié |
| OneDrive, Dropbox | non vérifié | non vérifié | non vérifié |

MangaTrack ne se connecte à aucun de ces services : il passe par le sélecteur d'Android, et c'est leur application qui envoie le fichier.
Chacune décide de ce qu'elle accepte : proposer un dossier entier
([`FLAG_SUPPORTS_IS_CHILD`](https://developer.android.com/reference/android/provider/DocumentsContract.Root#FLAG_SUPPORTS_IS_CHILD)) ou
seulement un fichier ([`FLAG_SUPPORTS_CREATE`](https://developer.android.com/reference/android/provider/DocumentsContract.Root#FLAG_SUPPORTS_CREATE)).
Une copie « enregistrée » chez elles peut attendre le réseau avant de partir : vérifiez sur un autre appareil. Hors du téléphone, la
phrase secrète est obligatoire.

## Sur un serveur

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/sauvegardes-ordinateur-sombre.png">
  <img alt="Navigateur sur ordinateur : Paramètres › Sauvegardes, sauvegarder et restaurer" src="images/sauvegardes-ordinateur-clair.png">
</picture>

- **Tout le serveur** (administrateur) : toutes les collections et les comptes, sans leurs mots de passe.
- **Cette collection** (son propriétaire) : elle seule.
- **Autres formats** : données personnelles (`.json`) et base complète (`.db`) de la collection affichée, sans couvertures. À garder pour un usage
  technique ; l'archive contient davantage.
- **Chaque nuit**, si `BACKUP_DIR` est monté : une archive complète de tout le serveur, que l'administrateur peut chiffrer.

### Chiffrer la sauvegarde de nuit

Paramètres › Sauvegardes › **Sauvegarde de nuit** › **Choisir une phrase** (administrateur). La phrase est demandée deux fois, et **le serveur ne
la garde pas** : il ne conserve que de quoi chiffrer, pas de quoi déchiffrer. Perdue, elle rend toutes ces archives illisibles.

| | Sans phrase | Avec une phrase |
| --- | --- | --- |
| Écrit chaque nuit | `mangatrack-complet-….zip`, plus `.db` et `.json` de la collection principale, **lisibles par tous ceux qui ouvrent le dossier** | `mangatrack-complet-….zip.chiffre` seulement : il contient tout |
| À l'écran | un avertissement | la date de la phrase et de la dernière archive |
| Chiffrement impossible | — | rien n'est écrit et l'échec est affiché ; jamais de copie en clair à la place |

- **Vérifier ma phrase** l'essaie sur la dernière archive, lue en entier, sans rien restaurer. Faites-le après la première nuit.
- **Changer la phrase** ne vaut que pour les nuits suivantes. Les archives déjà faites gardent l'ancienne : conservez-la tant qu'il en reste.
- **Copies lisibles d'avant** : elles ne sont pas effacées d'office, l'écran en donne le nombre. Elles s'en vont au fil des nuits, dès que leur nombre et
  celui des archives chiffrées dépassent `BACKUP_KEEP` (14). Les copies d'avant mise à jour (`pre-migration-*.db`) et les archives partielles en clair peuvent
  rester plus longtemps : effacez-les vous-même. Effacer un fichier n'efface pas les copies que votre NAS ou votre cloud en a gardées.
- **Copies d'avant mise à jour** : une fois la phrase définie, elles restent à côté de la base (`DATA_DIR/backups`), et non plus dans `BACKUP_DIR`.
- **Ce qui reste visible** : la date, la taille de l'archive et si elle est complète. Les données en place sur le serveur ne sont pas chiffrées.
- La phrase ne peut pas être retirée depuis l'écran, seulement changée.

Un échec de la nuit (dossier absent, disque plein, chiffrement impossible) s'affiche au même endroit, avec sa date. Aucune notification n'est envoyée.

### Sauvegarde partielle

Une collection dont le fichier est abîmé n'empêche pas de sauvegarder les autres. La copie est alors **partielle** : la collection absente
est nommée à l'écran et dans le manifeste, et le fichier s'appelle `mangatrack-partiel-…` au lieu de `mangatrack-complet-…`. Une copie
partielle n'efface jamais une copie complète, la nuit comme sur le téléphone.

En restaurant une copie partielle, l'aperçu rappelle ce qui manque, et la collection absente reste telle qu'elle est ici. Si elle
n'existe pas ici, elle n'apparaît pas, et son propriétaire reçoit au besoin une collection vide. Pour réparer celle
qui est abîmée, restaurez-la seule depuis votre dernière copie complète.

## Phrase secrète

Facultative, sauf pour une copie envoyée hors du téléphone. 12 caractères au moins, sans compter les espaces au début et à la fin ; quatre ou
cinq mots sans rapport font une bonne phrase. Elle ouvre la copie sur n'importe quel appareil, sans compte ni service.

**Phrase perdue, sauvegarde perdue.** Personne ne peut la retrouver ni la contourner. Notez-la ailleurs que sur le téléphone. Changer de
phrase ne change pas les anciennes copies : elles demandent toujours la leur.

Pour les copies programmées, le téléphone garde la phrase chiffrée par une clé du Keystore d'Android, qui ne quitte pas l'appareil. Un
serveur ne la garde jamais, même pour [la sauvegarde de nuit](#chiffrer-la-sauvegarde-de-nuit).

## Restaurer

1. **Choisir une sauvegarde…** ; donnez la phrase si elle est chiffrée.
2. Le fichier est contrôlé en entier dans une zone à part, puis mis au niveau de votre version. Rien n'a encore changé.
3. L'aperçu montre la date, les collections et leurs quantités. Remplacez tout, ou une seule collection.
4. **Restaurer**. L'état d'avant devient un point de retour ; les deux derniers sont gardés.

Une erreur ou une coupure pendant le remplacement remet l'état d'avant, au besoin au démarrage suivant. Un point de retour est sur le même
appareil que vos données : ce n'est pas une sauvegarde.

Une restauration est refusée tant qu'une synchronisation ou un relevé de prix est en cours, dans n'importe quelle collection. Une tâche
demandée pendant le remplacement attend sa fin.

Fichiers acceptés : `.zip` et `.chiffre` de MangaTrack, « base complète » `.db` (même d'une ancienne version, une collection sans
couvertures), sauvegarde personnelle `.json` (format historique, restauré sans aperçu ni point de retour). Un fichier fait par une version plus
récente est refusé : mettez d'abord MangaTrack à jour.

### Comptes et droits

Restaurer tout un serveur **ne rend jamais un droit retiré** :

| Situation | Après la restauration |
| --- | --- |
| Compte présent aujourd'hui et dans la sauvegarde | garde son mot de passe, son rôle, sa désactivation et ses partages **d'aujourd'hui** |
| Compte absent aujourd'hui, présent dans la sauvegarde | revient **désactivé**, avec ses collections ; l'administrateur le réactive |
| Compte créé depuis la sauvegarde | disparaît ; il revient désactivé si vous utilisez le point de retour |
| Compte principal | toujours administrateur et actif, avec son mot de passe d'aujourd'hui |

L'aperçu nomme les comptes qui reviendront désactivés et ceux qui disparaîtront. Les autres personnes doivent se reconnecter.

Sur un téléphone, les profils ne sont pas protégés entre eux : ils reviennent tous ouverts.

### Nouveau serveur

1. Installez MangaTrack et créez le compte principal, avec le mot de passe de votre choix.
2. Restaurez la sauvegarde complète : le fichier suffit, avec sa phrase s'il est chiffré. Votre nouveau mot de passe reste valable.
3. Paramètres › Collections et comptes : tous les autres comptes sont désactivés et sans mot de passe. Pour chacun, donnez-en un nouveau et réactivez-le ;
   il retrouve ses collections et ses partages.
4. Ressaisissez les clés des sources connectées, puis associez de nouveau les téléphones.
5. Définissez de nouveau la phrase de la sauvegarde de nuit : le nouveau serveur ne la connaît pas, et ses copies seraient en clair.

Les profils venus d'une sauvegarde de téléphone deviennent des comptes ordinaires, jamais administrateurs.

### Nouveau téléphone

Installez l'application, puis Restaurer. Aucun serveur ni compte n'est nécessaire.

### Base principale illisible

Sur un serveur, elle porte le compte principal : il n'est plus possible de se connecter pour restaurer depuis l'écran. Arrêtez le serveur,
mettez de côté `mangatrack.db` et ses fichiers `-wal` et `-shm`, déposez la dernière copie nocturne `mangatrack-<date>.db` sous le nom
`mangatrack.db`, puis redémarrez. Cette copie est sans secrets : l'assistant de première installation demande un nouveau mot de passe.
Faites-le avant de rouvrir l'accès extérieur, le premier venu pourrait répondre à votre place. Les autres collections se restaurent
depuis l'écran.

Si la sauvegarde de nuit est chiffrée, il n'y a pas de `mangatrack-<date>.db`. Déchiffrez d'abord la dernière archive, depuis un terminal du serveur ou
d'une copie du code de MangaTrack avec ses dépendances ; la phrase est demandée sans être affichée :

```
python -m app.sealed mangatrack-complet-<date>.zip.chiffre ouverte.zip
```

Avec Docker, conteneur démarré : `docker compose exec app python -m app.sealed /backups/<archive> /backups/ouverte.zip`.

La base à déposer est `collections/principale/base.db` dans `ouverte.zip`. Effacez ensuite ce fichier, il est en clair.

## « Synchroniser avec MangaTrack »

Service en ligne prévu, **pas encore disponible**. Le bouton est désactivé : aucune adresse n'est enregistrée et rien n'est envoyé.

## Format et choix techniques

Archive zip : `manifeste.json` (format, version, schéma, quantités, collections absentes, taille et SHA-256 de chaque fichier), `comptes.db`, puis
`collections/<id>/base.db` et `collections/<id>/covers/`. Seuls les noms prévus sont extraits, dans les tailles annoncées ; une base qui
contient un déclencheur ou une vue inconnus est refusée. Code : `app/vault.py`, `app/sealed.py`, `android/…/Vault.kt`.

Chiffrement : clé dérivée par Argon2id, contenu en XChaCha20-Poly1305 par blocs (*secretstream* de libsodium, par PyNaCl). Un fichier
tronqué, réordonné ou modifié est refusé.

| Fichier | Contenu, dans l'ordre (octets) |
| --- | --- |
| Avec une phrase saisie, `MTCOFFR1` | signature (8), opérations et mémoire d'Argon2id (4 + 4), sel (16), en-tête *secretstream* (24), blocs |
| De nuit sur un serveur, `MTCOFFR2` | signature (8), opérations et mémoire (4 + 4), sel (16), clé de l'archive scellée (80), en-tête *secretstream* (24), blocs |

Blocs de 64 Kio, plus 17 octets chacun ; tout l'en-tête du fichier est authentifié avec chaque bloc.

La nuit, personne ne donne la phrase. Quand l'administrateur la définit, Argon2id (4 passes, 128 Mio, sel au hasard) en tire une paire de clés X25519 ; le
serveur ne garde que le sel et la clé publique (`nightly_lock` dans `comptes.db`), avec une empreinte de contrôle. Chaque archive a sa propre clé au
hasard, enfermée dans une boîte scellée (`crypto_box_seal`) que seule la phrase ouvre. L'archive est relue et comparée avant d'être déposée, avec cette clé
encore en mémoire. La clé publique n'est pas dans l'archive : qui n'a que le dossier ne peut pas en fabriquer une autre. Qui contrôle le serveur
le peut, et peut lire les données en place : le chiffrement protège le dossier de sauvegarde, pas le serveur.

PyNaCl est la seule bibliothèque de ce type disponible pour le serveur et pour Android ; la
version Android la plus récente chez Chaquopy est la 1.5.0, concernée par CVE-2025-69277 (alertes PYSEC-2026-1448 et PYSEC-2026-3002). La faille touche
`crypto_core_ed25519_is_valid_point`, que MangaTrack n'appelle pas. Le serveur utilise une version corrigée.

## Ce qui a été essayé

- **Tests automatiques** : secrets absents, mauvaise phrase, fichier tronqué ou modifié, archive piégée, bombe de décompression, version
  plus récente ou plus ancienne, stockage plein, coupure à chaque étape, droits, tâches de fond, nouveau serveur, collection abîmée, copie partielle.
- **Sauvegarde de nuit chiffrée** (tests automatiques et navigateur) : phrase absente de tous les fichiers du serveur et du dossier, échec sans copie en clair, clé
  gardée abîmée, changement de phrase, rotation, archive modifiée à chaque endroit de l'en-tête, restauration par un serveur neuf avec le fichier et la phrase seulement.
- **Émulateur Android 15** : dossier choisi, copie avec le processus arrêté, redémarrage, accès retiré, dossier effacé, stockage plein,
  copies chiffrées, restauration sur une installation neuve sans serveur.
- **Pas essayé** : téléphone réel, carte SD, clé USB, Google Drive, OneDrive, Dropbox, plusieurs jours de programmation réelle, autres
  versions d'Android ; sauvegarde de nuit chiffrée vers un vrai NAS et dans le conteneur Docker.

# Bilan de la mission Sakura

27 décembre 2026. Publié en **0.12.0** avec un APK signé par la clé habituelle, sans essai préalable sur un vrai téléphone.

## Matrice par besoin

« Fait » : codé et testé avec des données fictives. Les limites disent ce qui n'a pas été essayé en réel.

| Besoin | État | Où | Preuve | Limite | Prochaine action |
| --- | --- | --- | --- | --- | --- |
| Identité Sakura, web et application | Fait | `app/static/v4/css`, `android/app/src/main/res` | `test_brand_contrast`, 1 776 affichages mesurés, comparaison avec 17 aperçus | fenêtres et menus ouverts non mesurés | valider le rendu |
| Audit UX et doublons | Fait pour D1 à D4, D8, P2, P12 et P13 | [audit](AUDIT-UX-SAKURA.md) | parcours navigateur | D5 et D6 ouverts | choisir parmi P4 à P11 |
| Comptes, collections, partage | Fait | `access.py`, `registry.py`, `api_collections.py`, `erase.py`, [guide](COLLECTIONS.md) | `test_isolation`, `test_access`, `test_erase`, `test_v4_lecture_seule` | suppression définitive, après archivage seulement | essai par un second compte réel |
| Doublons, ventes, historique | Fait | `sales.py`, `api_sales.py`, [guide](VENTES.md) | `test_sales`, `test_v4_ventes` | export prêt à publier non fait | selon le besoin |
| Import et export | Fait | `transfer*.py`, `exports.py`, [guide](ECHANGES.md) | `test_transfer`, `test_v4_echanges`, `test_v4_import_parite` | Bubble jamais essayé avec un vrai fichier | fournir un export anonymisé |
| Suivi des créateurs | Fait | `creators.py`, [guide](CREATEURS.md) | `test_creators` | sources simulées ; pas d'échange téléphone et serveur | essai avec les vraies sources |
| Sauvegardes Android | Fait | `vault.py`, `sealed.py`, `Vault.kt`, `Jobs.kt`, [guide](SAUVEGARDES.md) | `test_vault`, `test_cloud`, émulateur | Google Drive, OneDrive, Dropbox, carte SD et USB jamais essayés | essai sur téléphone |
| Sauvegarde de nuit du serveur | Fait, chiffrée dès qu'une phrase est choisie | `backup.py`, `vault.py`, `sealed.py`, [guide](SAUVEGARDES.md) | `test_vault_night` | vrai NAS et conteneur non essayés | choisir la phrase après le déploiement |
| « Synchroniser avec MangaTrack » | Affiché, désactivé | Paramètres | parcours navigateur | le service n'existe pas | aucune avant un hébergement |
| Mises à jour depuis GitHub | Fait | `releases.py`, `apkfile.py`, `Updates.kt`, [guide](MISES-A-JOUR.md) | `test_releases`, émulateur avec le vrai GitHub | APK 0.12.0 signé, contrôlé (version, signataire, empreinte), pas encore installé sur un vrai téléphone | essai par-dessus la 0.11.0 |
| Distribution Docker de l'APK | Fait | `mobile.py`, workflow GitHub | `test_releases`, CI verte sur `597456b` | image et proxy non lancés sur ce poste | déploiement, après accord |
| Licence et marque | Étude faite | [étude](LICENCE-ETUDE.md) | textes comparés à leur source | aucune licence active | cinq décisions |
| Documentation et visuels | Fait | README, `docs/`, `docs/images` | `test_internal_links` | image sociale à installer dans les réglages GitHub | réglage par le propriétaire |

## Tests du 27 décembre

Même code pour les trois suites, inchangé pendant leur exécution.

| Suite | Exécutés | Échecs | Ignorés |
| --- | --- | --- | --- |
| Serveur, Python 3.13 | 761 | 0 | 0, hors parcours navigateur ci-dessous |
| Moteur du téléphone, Pydantic 1 | 735 | 0 | 26, propres au serveur |
| Parcours navigateur, Chromium | 155 | 0 | 0 |

Android : compilation de contrôle et version optimisée réussies, lint à 0 erreur et 14 avertissements.

## Migration, restauration, isolation

- **Migration** depuis 0.10.0, 0.11.0 et une version intermédiaire vers le schéma v22, avec interruptions et reprises : montants et comptes
  identiques. La valeur estimée monte un peu, car les exemplaires à vendre y comptent. Retour arrière possible, sauf le compte et
  l'adresse du calendrier, à recréer.
- **Restauration** personnelle, d'une collection, d'un serveur entier chiffré, partielle, et de neuf anciens fichiers : contenus identiques.
- **Isolation** avec deux comptes, trois collections et un même ISBN : aucune fuite. L'administrateur voit seulement le nom des collections.
- **Charge** : cinq collections de 5 522 à 6 017 tomes, écrans en 1,3 s au plus sur ordinateur, moins de 2 s sur téléphone simulé.

## Échanges avec MangaCollec et Bubble

| Sens | État |
| --- | --- |
| MangaCollec vers MangaTrack | **Interrompu** : depuis fin décembre 2026, le site ne fournit plus ces données dans ses pages publiques. La collection déjà reçue reste intacte |
| MangaTrack vers MangaCollec | Pas d'import chez eux : écarts listés, à reporter à la main |
| Bubble vers MangaTrack | Assistant prêt, jamais essayé avec un vrai fichier |
| MangaTrack vers Bubble | Liste d'ISBN prête, jamais essayée chez eux |

## Simulé ou réel

- **Réel** : tests, navigateur Chromium, CI GitHub, recherche et téléchargement de la 0.11.0 depuis GitHub.
- **Émulateur Android 15, clés jetables** : premier lancement, écrans, scan, synchronisation, sauvegarde chiffrée et restauration, installation d'une
  mise à jour servie par un serveur local, passage d'une 0.11.0 au nouveau code avec 723 tomes conservés.
- **Simulé** : sites externes, prix, alertes, SMTP.
- **Jamais essayé** : vrai téléphone, installation de l'APK signé par la clé de publication, services de stockage en ligne, image Docker et proxy avec ce
  code, vraie collection.

## Écarts avec le pack fourni

- Entrées ajoutées : « À vendre » et « Créateurs suivis ».
- Espacement des mots corrigé dans les titres, textes indicatifs plus lisibles, cibles tactiles portées à 44 px.
- Écran de connexion légèrement décalé, bouton sans ombre.

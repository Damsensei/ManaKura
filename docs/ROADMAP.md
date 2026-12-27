# Feuille de route

| Phase | Contenu | Statut |
| --- | --- | --- |
| 0 | Bootstrap : outils, agents, skills, environnement de test isolé | ✅ 2026-11-28 |
| 1 | Audit v3 (`AUDIT-V3.md`) | ✅ |
| 2 — P0 Socle | migrations versionnées + sauvegarde/rollback, corrections verrouillées, correspondances externes, sauvegarde v2 avec catalogue local, création manuelle série/édition/tomes/coffret | ✅ |
| 3 — P0 Connecteurs | registre, capacités, activation individuelle, santé, aucun réseau par défaut, imports prévisualisés et sans écrasement | ✅ |
| 4 — P1 Collection & achats | exemplaires multiples, revente, coffrets, commande → réception idempotente → remboursement, prix cible, état « date inconnue » | ✅ |
| 5 — P1 Budget & plan | budget mensuel strict/report, annuel, exceptionnel, par série ; payé/engagé/estimé ; prévisionnel 12 mois ; plan à 4 stratégies justifié ; simulation de panier | ✅ |
| 6 — P1/P2 UX & mobile | interface v3, E2E 1280/390 px, PWA hors serveur + file + purge | ✅ (mode magasin dédié : B-01) |
| 7 | Sécurité, qualité, livraison : revue, pip-audit, docs | ✅ (image Docker : CI) |
| Android (0.11, bêta) | application autonome et synchronisation facultative avec un serveur ([guide](MOBILE.md)) | ✅ |
| Sakura | nouvelle identité sur le site et l'application | 🔄 expérimental : dans le code, pas encore publié |
| Prochaine version | import et export élargis, créateurs suivis, ventes, plusieurs collections et partage, sauvegardes chiffrées et programmées, mises à jour Android | 🔄 expérimental : dans le code, pas encore publié |
| Prévu | application iPhone, magasins d'applications, service en ligne « Synchroniser avec MangaTrack » | ⬜ |
| Suite | [Backlog](BACKLOG.md) | ⬜ |

Ce qui est vérifié, simulé ou non vérifié : [Fonctions par installation](FONCTIONS.md).

Déploiement réel : **non fait** (accord requis) — Semaphore « Docker | Installer un projet »
puis vérification `/health`, connexion, migration v4 automatique avec sauvegarde `pre-migration`.

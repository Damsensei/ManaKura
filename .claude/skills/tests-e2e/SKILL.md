---
name: tests-e2e
description: Lancer ou écrire les tests navigateur (Playwright Python) du gestionnaire manga, avec captures à 390, 768, 1440 et 1920 px, clair et sombre.
---
- Prérequis : `.venv/Scripts/python -m pip install -r requirements-dev.txt` puis `.venv/Scripts/python -m playwright install chromium`.
- Lancer : `.venv/Scripts/python -m unittest tests.e2e.test_e2e -v` (ignoré proprement si Playwright absent).
- Le test démarre uvicorn sur un port libre avec DATA_DIR temporaire, SCHEDULER_ENABLED=false, COOKIE_SECURE=false, et bloque toute requête navigateur hors 127.0.0.1 (route Playwright) : la preuve « aucun réseau externe ».
- Captures dans `tests/e2e/screenshots/` (données fictives uniquement, non suivies par Git).
- Vérifier : polices locales chargées, fidélité à docs/DESIGN-SYSTEM.md, pas de débordement horizontal (`scrollWidth <= innerWidth`), aucune erreur console.

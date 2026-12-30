---
name: reprise
description: Reprendre le travail sur ManaKura après une interruption.
---
1. Lire `AGENTS.md`, `CLAUDE.md`, `docs/SUIVI.md` et `docs/BACKLOG.md` ; `docs/CONTRATS.md` avant de toucher aux données ou aux droits.
2. Examiner `git fetch`, `git status --short --branch`, `git log` et le diff sur `main` ; préserver les changements locaux.
3. Lancer `python -m unittest discover -s tests -t .` ; comparer au dernier résultat de `docs/SUIVI.md`.
4. Reprendre la « Prochaine action » de `docs/SUIVI.md`, puis le mettre à jour selon `AGENTS.md`.

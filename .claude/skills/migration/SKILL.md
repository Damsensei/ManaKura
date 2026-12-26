---
name: migration
description: Ajouter une migration de schéma SQLite versionnée et la tester sur copie (projet manga). À utiliser pour toute modification de app/db.py ou du modèle de données.
---
1. Ajouter une fonction `_vN(connection)` dans `app/migrations.py` et l'enregistrer dans `MIGRATIONS` (numéro suivant ; ne jamais renuméroter ni modifier une entrée publiée). Comptes et droits : `MIGRATIONS` de `app/registry.py`, même règle.
2. La migration doit être idempotente (vérifier PRAGMA table_info avant ALTER) et ne jamais supprimer de données utilisateur.
3. `migrations.apply()` s'exécute dans une transaction ; une sauvegarde `pre-migration-vN-*.db` est écrite dans BACKUP_DIR (repli DATA_DIR/backups) si la base contient déjà des données.
4. Tester dans le fichier de tests du lot — créer une base « v0 » (schéma historique), la remplir, migrer, comparer `migrations.inventory()` avant/après.
5. Chaque collection a son fichier et migre à sa première ouverture ; déclarer une table personnelle dans `records.TABLES` et `backup.PERSONAL_TABLES`.
6. Documenter dans docs/DATA-MODEL.md et CHANGELOG.md.

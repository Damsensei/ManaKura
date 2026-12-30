---
name: connecteurs
description: Ajouter ou modifier un connecteur de source externe (registre app/connectors.py) en respectant activation, capacités, santé et absence de réseau dans les tests.
---
1. Déclarer le connecteur dans `CONNECTORS` (id, `name`, `capabilities`, `terms` pour les conditions d'usage, `configured`) ; il reste inactif tant qu'il n'est ni activé ni configuré.
2. Tout appel réseau passe par `connectors.guard(id)` qui lève `ConnectorDisabled` si inactif, puis `connectors.report(id, ok, error)` pour l'état de santé.
3. Aucune action réseau au démarrage ni dans les parcours locaux.
4. Tests : mocks/fixtures uniquement ; vérifier qu'un connecteur désactivé ne fait aucun appel.
5. Documentation : « connecteurs » ou « sources connectées », sans mettre un service en avant.
6. Mettre à jour docs/CONNECTORS.md.

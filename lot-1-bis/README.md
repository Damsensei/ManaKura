# ManaKura — Durée des séries et rangs

Le 1er novembre 2026, le relevé [Maldig issu de MyAnimeList](https://github.com/AnimaFlow/maldig/tree/5c602b6df80c1217c78dd6d43857155caf5f205c) comptait 80 000 identifiants distincts. Pour reproduire le calcul, télécharger [manga.csv](https://raw.githubusercontent.com/AnimaFlow/maldig/5c602b6df80c1217c78dd6d43857155caf5f205c/data/manga.csv) puis lancer `py -X utf8 etude.py manga.csv`. Comparer la sortie à resultats.txt.

Une observation par identifiant de type manga, statut finished ou discontinued, longueur positive. Sur 44 365 fiches répondant aux critères de type et de statut, 1 183 n’indiquent pas la longueur. La catégorie one_shot est distincte et exclue. Les percentiles prennent la première longueur dont la fréquence cumulée atteint le pourcentage demandé.

| Minimum de tomes | Fiches | Moyenne | Médiane | P25 | P75 | P90 |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 43 182 | 3,22 | 1 | 1 | 3 | 7 |
| 2 | 20 928 | 5,58 | 3 | 2 | 6 | 11 |
| 3 | 14 949 | 7,01 | 5 | 3 | 8 | 14 |

Les séries de deux tomes ou plus permettent de comparer les deux barèmes sans écarter les duologies. Avec le plafond médian de trois tomes, le quart, la moitié et les trois quarts sont atteints aux tomes un, deux et trois. D coïncide avec E et B avec A. Les percentiles préservent les cinq étapes avec E dès un tome, D à deux, C à trois, B à six et A à onze. S prime pour une édition terminée ou définitivement arrêtée dont tous les tomes sont possédés et lus. Proposition à valider.

Ce relevé de tendances ne garantit ni exhaustivité, ni pays d’origine, ni édition originale unique par œuvre. Les longueurs finales ne mesurent pas la progression des lecteurs. Les seuils restent indépendants de la bibliothèque personnelle.

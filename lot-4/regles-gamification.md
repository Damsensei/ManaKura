# ManaKura — Progression du personnage

Lot 4 · version 2 · Spécification à intégrer. Les seuils de 07-progression.json font foi. Les paramètres complémentaires ci-dessous restent hors de cette matrice pour respecter sa structure.

Chaque tome possédé apporte une expérience. Sa première lecture en apporte deux de plus. Au niveau 100, le personnage consacre sa voie et continue à gagner en expertise.

## Ce qui change

| Actuel | Nouveau | Raison |
|---|---|---|
| 1 XP par tome possédé et lu | 1 XP par possession et 2 XP par première lecture du tome encore possédé | Valoriser les deux gestes |
| Niveaux sans limite | 100 niveaux puis Ascendance sans plafond | Donner un aboutissement à la classe |
| Classe toujours recalculée | Consécration puis Renaissance volontaire | Préserver l’identité acquise |
| Rangs selon la part lue | Seuils communs puis achèvement | Éviter les baisses à chaque parution |
| Lecture qui rend du mana | Gain nul | Garder une jauge fidèle aux invocations |
| Potion qui remonte la jauge | Chaque tranche supplémentaire entamée de 50 % compte pour une potion | Garder la jauge à zéro après épuisement |
| Une résonance | Trois intensités visuelles | Rendre le cercle plus expressif |
| Quêtes de lecture | Trois suggestions et trente distinctions | Faciliter la reprise d’une lecture |

## Niveau et Ascendance

Pour une collection, P compte les exemplaires possédés distincts au sens du registre des tomes, L le sous-ensemble lu. Un même identifiant de tome compte une fois, même après synchronisation. XP = P + 2 × L. Aucune prime de volume, de genre ou de fin de série. Une relecture ne change rien.

Choix de courbe pour cette livraison : k = niveau − 1. Seuil = 3k + arrondi au plus proche de 2703k² / 9801. Le premier tome possédé et lu atteint le niveau 2. Le centième niveau demande 3 000 XP. Lire le plus grand indice dont le seuil est atteint, en comptant depuis 1. L’Ascendance vaut la partie entière de max(0, XP − 3 000) / 150. Le reste donne l’avancement sur 150. Aucun point à distribuer. L’Ascendance approfondit la voie sans modifier le mana ni la classe.

| P | L | XP | Niveau | XP avant le niveau suivant | Ascendance | Reste sur 150 |
|---:|---:|---:|---:|---:|---:|---:|
| 50 | 50 | 150 | 19 | 7 | 0 | 0 |
| 300 | 300 | 900 | 52 | 2 | 0 | 0 |
| 1500 | 1500 | 4500 | 100 | — | 10 | 0 |
| 5000 | 5000 | 15000 | 100 | — | 80 | 0 |
| 1000 | 1000 | 3000 | 100 | — | 0 | 0 |
| 3000 | 2400 | 7800 | 100 | — | 32 | 0 |

Une bibliothèque de 3 000 tomes non lus atteint aussi le niveau 100, sans esprit. Les anciens niveaux jusqu’à 100 sont préservés ou dépassés à données égales. À partir de 25 250 lectures, l’ancien niveau pouvait dépasser 100. Conserver cette valeur dans le bilan de migration et afficher désormais le niveau 100 avec l’Ascendance. Les douze paliers visuels se remplacent, sans modifier les portraits.

## Formation, consécration et Renaissance

En saisie manuelle, départ au niveau 1. Afficher pendant la formation « Chaque série ajoutée façonne la destinée de {nom}. Sa voie se révélera pleinement au niveau 100. » Appliquer les matrices 01 à 05 et les règles de départage existantes. L’import complet est évalué une seule fois après validation du lot entier. Aucun seuil intermédiaire ne fige la classe. Un seul bilan, sans antidatage, même si plusieurs milliers de tomes arrivent ensemble.

Dès 100, proposer « Consacrer cette voie » et « Poursuivre la formation ». La progression excédentaire compte immédiatement. Sans famille déterminée, maintenir la formation. Après confirmation, figer classe, archétype, famille, titre principal, portrait de classe et voie. Les caractéristiques, esprits, compagnons et hauts faits continuent d’évoluer.

| Famille | Voie | Manifestation |
|---|---|---|
| Combat | Vaillance | Brasier des héros |
| Protection | Bastion | Bastion de lumière |
| Soin | Renaissance | Souffle de vie |
| Soutien | Harmonie | Chant des étoiles |
| Magie | Arcanes | Convergence astrale |
| Exploration | Horizons | Appel des horizons |
| Agilité | Vent | Danse des ombres |
| Tactique | Clairvoyance | Vision du renard |
| Savoir | Mémoire | Mémoire infinie |

Distinctions d’Ascendance aux rangs 1 Initiation, 5 Affinité, 10 Maîtrise, 20 Excellence, 30 Virtuosité, 50 Grande maîtrise, 75 Sagesse éternelle, 100 Élévation suprême, 200 Immortalité et 500 Infini. Le compteur continue ensuite.

La Renaissance prévisualise les deux identités. Après confirmation, archiver le chapitre et consacrer la nouvelle identité calculée. Annuler ne modifie rien. Conserver nom, XP, niveau, Ascendance et reste, esprits, lectures, distinctions et parcours. Aucune récompense de Renaissance. En cas de retrait de tomes, la règle proposée recalcule les totaux sur l’état courant, conserve l’identité consacrée et suspend une nouvelle consécration sous le niveau 100. Ce cas reste à valider avant intégration.

## Esprits, cercle et quêtes

Une édition avec au moins un tome possédé et lu éveille un esprit. L’archétype dominant vient des genres pondérés de sa série, puis du premier identifiant par ordre croissant à égalité. Sans correspondance, l’esprit reste sans élément et ne compte pour aucune famille. Rang selon le nombre lu et possédé : E dès 1, D dès 2, C dès 3, B dès 6, A dès 11. S prime si l’édition est terminée ou définitivement arrêtée et tous ses tomes sont possédés et lus. Vérifier la complétude, sans assimiler une pause ou un simple extrait du catalogue à une fin. Conserver séparément le meilleur rang atteint. Le grimoire groupe les techniques identiques en gardant la liste des esprits.

Les cinq premiers esprits par rang décroissant, puis lectures décroissantes, puis titre en ordre français constituent le cercle. À égalité complète, départager par identifiant stable. Trois membres de même famille donnent Résonance, quatre Harmonie, cinq Symbiose. Manifestation purement visuelle.

Proposer au plus trois séries distinctes et déjà disponibles. Priorité proposée dans l’ordre suivant, puis par nombre de lectures nécessaires et titre. Recalculer sans échéance ni validation manuelle.

1. **L’ultime chapitre** — édition achevée intégralement possédée, lectures restantes.
2. **L’esprit endormi** — premier tome possédé, aucun lu.
3. **Le prochain éveil** — rang E à B, seuil suivant accessible avec les tomes présents.
4. **Les chemins oubliés** — édition commencée, lecture restante et dernière lecture connue depuis au moins 30 jours.
5. **Une voie inconnue** — série jamais lue dont le premier tome est présent et l’archétype encore absent du grimoire.
6. **L’union des esprits** — même disponibilité, famille connue, priorité aux familles les moins représentées.

Si plusieurs quêtes visent la même série, préférer la découverte spécifique à L’esprit endormi. Une seule suggestion de chaque type par passage avant de compléter les places libres.

## Mana et parcours

La réserve maximale vaut 100 + 10 × (niveau − 1), soit 1 090 au sommet. C est la consommation cumulée du mois reçue du calcul interne, en pourcentage de la réserve, avant toute potion. La jauge vaut max(0, 100 − C) %. Les lectures ne la changent jamais. Le champ gain_potion_pct désigne exclusivement la largeur d’une tranche de dépassement. Nombre de potions = plafond de max(0, C − 100) / 50. Comparer les valeurs exactes avant arrondi d’affichage.

| Profil mensuel fictif | Lectures | C | Mana final | Potions |
|---|---:|---:|---:|---:|
| Calme | 3 | 40 % | 60 % | 0 |
| Régulier | 12 | 100 % | 0 % | 0 |
| Soutenu | 30 | 180 % | 0 % | 2 |

Une invocation qui franchit 100 % déclenche la première potion. À 150 % il en reste une, à 151 % il en faut deux. Regrouper les nouvelles potions du jour selon leur nombre. Au début du mois, repartir à 100 % et zéro potion. Un seul message de repos si la jauge a fluctué le mois précédent, aucun sinon. Ne pas rejouer les mois inactifs. Alterner les variantes par ordre de la matrice pour chaque type. Remplacer {nom} par le nom du personnage ou « Le personnage ». Ne jamais afficher de valeur de conversion. Les cristaux sont des distinctions de lecture uniquement.

## Dictionnaire des mesures

Conditions inclusives. Un ensemble vide donne zéro. Pour les lectures, ignorer les tomes non possédés. Ignorer les métadonnées inconnues dans les ensembles distincts.

| Mesure | Définition |
|---|---|
| lus | Nombre total de tomes possédés et lus |
| esprits | Nombre d’éditions éveillées |
| experts | Nombre d’esprits actuellement S |
| genres | Nombre d’identifiants de genres distincts sur les séries éveillées, même sans archétype |
| allies | Plus grand nombre de membres du cercle partageant une même famille connue |
| mois | Maximum des nombres de premières lectures distinctes enregistrées par mois civil, hors imports et saisies historiques, selon le jour de saisie |
| auteurs | Nombre d’auteurs distincts des séries éveillées, par identifiant stable ou à défaut par nom normalisé sans espaces périphériques et sans distinction de casse |
| equipe_s | Nombre de membres du cercle de rang S |
| longueur | Plus grand nombre de tomes possédés et lus dans une même édition |
| familles | Nombre de familles distinctes des esprits éveillés |
| archetypes | Nombre d’archétypes distincts des esprits éveillés |
| familles_s | Nombre de familles distinctes parmi les esprits S |
| archetypes_s | Nombre d’archétypes distincts parmi les esprits S |

## Base interne et synchronisation

Conserver par collection l’identité consacrée et sa date, les chapitres de Renaissance, les meilleurs rangs par édition, les distinctions avec leur date réelle de constat et la trace des imports déjà traités. Inclure ces données dans la sauvegarde et la synchronisation locale. Une distinction par couple collection et identifiant de haut fait. Fusionner les distinctions acquises par union, les records par maximum. Dédupliquer les événements par identifiant stable. Une nouvelle synchronisation ne produit aucune annonce supplémentaire. Ne pas écraser silencieusement deux consécrations concurrentes. Présenter le conflit aux personnes autorisées.

Recalculer les indicateurs après chaque opération validée, puis conserver les hauts faits déjà acquis même si leur condition cesse d’être vraie. Une lecture historique contribue aux totaux, sans cristal mensuel fictif. Un import initial débloque les distinctions éligibles dans un bilan unique au jour du traitement. Les visiteurs ne reçoivent ni XP, ni mana, ni activité de lecture ou données permettant de la déduire.

## Lecture des vingt cas

Chaque cas indépendant décrit des groupes synthétiques. Les éditions appartiennent à des séries distinctes intitulées « Série 001 », « Série 002 » et ainsi de suite. Toutes ont les mêmes quantités, des tomes consécutifs depuis le premier et le même statut. La liste de genres est distribuée cycliquement, un genre par série, un auteur fictif distinct par position dans la liste. Une liste vide signifie genre et auteur inconnus. Les statuts achevés ont un dernier tome confirmé. Le rang attendu vaut pour chaque édition.

Hors import, les premières lectures ont été notées dans le mois courant. En import, toutes sont historiques. La consommation mensuelle et l’activité précédente sont des entrées indépendantes. Le repos attendu concerne le début du mois. La réserve est la capacité maximale, le mana est donné en pourcentage restant. Les hauts faits attendus comprennent les distinctions conservées. Les identifiants de cas et de hauts faits sont propres à ce lot.

Ces cas définissent les résultats cibles. Ils ne constituent pas une migration de la base ni un test de l’application installée.


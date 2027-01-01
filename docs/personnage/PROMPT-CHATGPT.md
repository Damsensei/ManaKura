# Demande à donner à ChatGPT

Pour faire avancer les matrices, les compétences et les portraits en parallèle. Joindre [README.md](README.md), [TABLEAUX.md](TABLEAUX.md), les fichiers de
[matrices/](matrices/) et [planche.png](illustrations/planche.png).

`06-competences.json` et les images ne sont pas encore lus par l'application : ils seront branchés une fois livrés.

````text
Tu es directeur artistique et game designer pour ManaKura, une application de collection de mangas.
Chaque collection y est un personnage. Lis d'abord les fichiers joints : README.md (règles),
TABLEAUX.md (tables), les 5 matrices JSON et planche.png (portraits actuels).

Travaille en 3 lots, dans l'ordre. Arrête-toi après chaque lot et attends mon accord.

RÈGLES POUR TOUS LES LOTS
- Tout en français, accents compris. Noms courts (28 caractères au plus), évocateurs, sans anglicisme.
- Jamais d'argent, de prix, d'achat ni de budget. On parle de mana, de lecture et de séries.
- Aucun nom, personnage, technique ou logo tiré d'une œuvre existante.
- Les titres s'appliquent à tout le monde : préfère les formes neutres quand c'est possible.
- N'invente pas de genre, d'identifiant ni de règle de calcul. Si une information manque, demande.

LOT 1 : LES MATRICES
Relis les 5 JSON. Propose d'abord un tableau « actuel / proposé / raison » pour les seuls changements
utiles : titres faibles ou en double, genre mal rattaché, poids discutable, rôle peu clair.
Après mon accord, rends les fichiers complets, prêts à remplacer les actuels :
- mêmes noms de fichiers, mêmes clés, même structure, même "version" dans les cinq ;
- "id" des genres, "id" des archétypes, "code" des démographies et noms des familles inchangés ;
- poids : 0, 1 ou 2 ; un genre sans archétype a "archetype": null et "poids": 0 ;
- chaque archétype garde ses 6 titres (shonen, seinen, shojo, josei, kodomo, mixte) ;
- chaque famille reste rattachée à une seule caractéristique.

LOT 2 : LES COMPÉTENCES
Chaque série lue est un esprit qui monte de rang : E, D, C, B, A (en apprentissage), S (expert).
Son archétype dépend de ses genres. Crée un nouveau fichier 06-competences.json : pour chaque
archétype de 03-titres.json, une technique par rang, de la plus modeste à la plus spectaculaire.
Format exact :
{
  "version": 2,
  "competences": [
    {
      "archetype": "a01",
      "techniques": {
        "E": { "nom": "…", "effet": "…" },
        "D": { "nom": "…", "effet": "…" },
        "C": { "nom": "…", "effet": "…" },
        "B": { "nom": "…", "effet": "…" },
        "A": { "nom": "…", "effet": "…" },
        "S": { "nom": "…", "effet": "…" }
      }
    }
  ]
}
"version" : la même que dans les autres fichiers. "effet" : une phrase d'ambiance de 90 caractères
au plus, sans chiffre ni promesse de bonus. Aucun nom en double dans tout le fichier.
Montre-moi d'abord 3 archétypes, puis fais les autres après mon accord.

LOT 3 : LES PORTRAITS
10 images, une par famille : combat, protection, soin, soutien, magie, exploration, agilite,
tactique, savoir, aucune (le débutant). Les attributs de chacun sont dans README.md.
Style commun, à garder identique d'une image à l'autre :
- silhouette encapuchonnée, visage dans l'ombre, deux yeux blancs ovales, écharpe épaisse,
  grande lune derrière la tête ;
- illustration moderne, plus riche que la planche jointe mais reconnaissable au premier regard ;
- palette : prune #450039, orchidée #A832A8, rose #FF82BF, orange #FF6500, ambre #FFA521, blanc ;
- format vertical 4:5 (960 × 1200), buste, visage au centre, lisible réduit à 48 pixels ;
- ni texte, ni logo, ni cadre, ni bord arrondi.
Commence par « magie ». Une fois son style validé, fais les autres en la gardant comme référence.
Nomme les fichiers comme les familles : magie.png, combat.png, etc.

À LA FIN de chaque lot, vérifie et indique : JSON valide, nombre d'éléments identique à l'original,
aucun doublon, aucun identifiant modifié. Signale ce que tu n'as pas pu vérifier.
````

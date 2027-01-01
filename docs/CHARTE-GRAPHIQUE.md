# Charte graphique de ManaKura

Version 1.1, 30 décembre 2026 : le kit fourni est appliqué. **Référence : [`Charte graphique/`](../Charte%20graphique/LIRE-MOI.md)** (logos, bannières,
fonds, icônes et [charte PDF](../Charte%20graphique/ManaKura-Charte-graphique.pdf)). Ne pas modifier ces fichiers ; l'application en utilise des réductions. Les valeurs réellement
utilisées sont dans `app/static/v4/css/tokens.css`, les composants dans [DESIGN-SYSTEM.md](DESIGN-SYSTEM.md). Règles de travail : [AGENTS.md](../AGENTS.md).

## Fichiers en place

| Usage | Fichier | Règle |
| --- | --- | --- |
| Logo complet, partout à partir de 768 px, connexion et première installation | `app/static/brand-full.webp` | 208 px de large au moins (240 dans la barre latérale) |
| Le même, thème sombre | `app/static/brand-full-dark.webp` | tiré du kit par `tools/logo_sombre.py` |
| Maison, page Histoire et en-tête du téléphone | `app/static/brand-house.webp` | 96 px au moins sur la page Histoire ; 40 px dans l'en-tête |
| Maison, onglet du navigateur | `app/static/favicon.ico` | copie de `Charte graphique/ICO/ManaKura-Maison.ico` |
| Paysage de l'accueil, jour et nuit | `app/static/hero-day.webp`, `hero-night.webp` | décor : aucun texte dans l'image |
| Icônes PWA et Android | `app/static/icon-*.png`, `android/app/src/main/res/drawable-nodpi/` | fond blanc, zone de sécurité respectée |
| Documentation, aperçu de partage | `Charte graphique/Bannieres/` | bannières jour et nuit |

En thème sombre, le logo est posé directement sur le fond : mêmes formes, seul le violet foncé des lettres est éclairci (jeton `--logo`). Pas de cartouche blanc. Un logo lié à l'accueil a pour texte alternatif « ManaKura – Accueil ».

| Élément | Valeur |
| --- | --- |
| Encre | prune `#450039` |
| Action et sélection | orchidée foncée `#8f2a90`, `#f0a6ee` en sombre |
| Fonds | `#ffffff` et `#faf5f8` ; `#1f0f1c` en sombre |
| Polices | Nunito (titres), Inter (textes), locales, licence OFL |
| Vert, ambre, rouge, bleu | états et montants seulement, inchangés |

En attente : un calque par mot et par élément du logo, aux mêmes dimensions, pour un logo interactif sur la page Histoire. Sans eux, aucune zone n'est inventée.

---

## 2. Identité de la marque

### Nom officiel

**ManaKura**

L'écriture officielle comporte deux majuscules : M et K.

Ne pas utiliser :

- Manakura
- ManKura
- Mana Kura
- MANAKURA comme écriture courante
- MangaKura
- ManaGura

Dans le code et les identifiants : `manakura`, en minuscules.

### Signature principale

**Cultivez votre passion. Préservez vos histoires.**

### Signature secondaire

*Une collection qui fleurit au fil de vos lectures.*

### Positionnement

ManaKura est une application de gestion, de suivi et de conservation de collections de mangas.

Son identité doit transmettre :

- La passion du manga.
- Le plaisir de lire.
- La chaleur d'une bibliothèque personnelle.
- La découverte de nouveaux univers.
- La conservation des œuvres.
- La progression au fil du temps.
- La liberté de collectionner à son propre rythme.

L'application s'inspire de la culture japonaise et des univers fantastiques, sans devenir une interface de jeu vidéo.

## 3. Direction artistique

L'identité graphique doit être :

- Chaleureuse.
- Moderne.
- Élégante.
- Légèrement premium.
- Accueillante.
- Sobre.
- Intemporelle.
- Accessible.
- Inspirée du Japon.
- Adaptée à une application utilisée quotidiennement.

L'objectif est de trouver un équilibre entre la richesse visuelle du manga et la sobriété d'un outil de gestion moderne.

### Inspirations

- Bibliothèque japonaise.
- Fleurs de cerisier.
- Papier et couvertures de livres.
- Lanternes japonaises.
- Lumière chaude.
- Univers cosy.
- Éditions Collector.
- Illustrations manga.
- Progression et cheminement.

### À éviter

- Une apparence enfantine.
- Une esthétique excessivement kawaii.
- Une interface de jeu mobile.
- Les effets néon.
- Les couleurs trop saturées sur de grandes surfaces.
- Les dégradés systématiques.
- Les contours épais.
- Les ombres excessives.
- Les effets métalliques artificiels.
- Les animations permanentes.
- Les interfaces trop chargées.
- Les décorations japonaises utilisées sans raison.

La richesse graphique doit principalement se retrouver dans les couvertures des mangas et les illustrations. L'interface doit leur laisser suffisamment de place.

## 4. Symbolique de la marque

ManaKura est un mot inventé réunissant cinq significations.

| Notion | Signification | Symbolique |
|---|---|---|
| Mana | Énergie des histoires | Passion et richesse acquise par la lecture |
| Manga | Les œuvres | Découverte et imagination |
| Sakura | Fleur de cerisier | Éclosion et croissance de la collection |
| Kura | Lieu de conservation | Bibliothèque et préservation |
| Agura | Position assise en tailleur | Confort et plaisir de lire |

Une sixième inspiration, Ayumi, représente le cheminement et la progression.

Ayumi ne constitue pas un mot caché dans le logo, mais un fil conducteur de l'identité et du parcours de la collection.

## 5. Palette chromatique officielle

### 5.1 Couleurs identitaires

| Nom | HEX | RGB | Signification |
|---|---|---|---|
| Violet Mana | `#450039` | 69, 0, 57 | Passion, profondeur, identité |
| Orchidée Manga | `#A832A8` | 168, 50, 168 | Créativité et imagination |
| Rose Sakura | `#FF82BF` | 255, 130, 191 | Floraison et évolution |
| Orange Kura | `#FF6500` | 255, 101, 0 | Collection et chaleur |
| Ambre Agura | `#FFA521` | 255, 165, 33 | Confort, lumière et lecture |

Ces cinq couleurs constituent la palette identitaire de ManaKura.

Elles ne doivent pas nécessairement être utilisées simultanément dans tous les écrans.

Le violet Mana constitue la couleur principale de la marque.

L'orange Kura constitue la couleur secondaire.

Le rose Sakura, l'orchidée Manga et l'ambre Agura sont principalement des couleurs d'accentuation et de narration.

Les références HEX correspondent aux couleurs identitaires définies lors de la conception du logo. Les fichiers graphiques définitifs pourront contenir des nuances intermédiaires.

### 5.2 Hiérarchie des couleurs

Répartition indicative pour l'interface :

- 70 % : surfaces neutres, fonds et espaces de respiration.
- 20 % : couleurs principales et secondaires.
- 10 % : accents, états et éléments décoratifs.

Cette répartition constitue une orientation graphique et non une règle mathématique à appliquer à chaque écran.

### 5.3 Thèmes

Les valeurs des thèmes clair et sombre sont dans [DESIGN-SYSTEM.md](DESIGN-SYSTEM.md#2-couleurs).

Le thème sombre doit évoquer une bibliothèque éclairée par une lumière chaude, et non un univers noir et néon.

Les thèmes clair, sombre et système sont conservés.

## 6. Couleurs fonctionnelles

Les couleurs identitaires ne doivent jamais prendre le dessus sur les conventions fonctionnelles déjà établies.

Conserver les couleurs sémantiques existantes pour :

- Les mangas possédés.
- Les mangas lus.
- Les mangas à lire.
- Les mangas manquants.
- Les listes d'envies.
- Les ventes.
- Les erreurs.
- Les avertissements.
- Les confirmations.
- Les statistiques financières.

En particulier :

- Le vert reste associé à l'état « Lu ».
- L'ambre reste associé à l'argent dans les statistiques.
- Sur la fiche du personnage, l'XP est orange et ambre, le mana orchidée et rose.
- Une erreur ne doit pas devenir rose simplement pour respecter la palette de la marque.

Ne jamais transmettre une information uniquement par la couleur.

Associer les états importants à un texte, une icône ou un autre indicateur accessible.

## 7. Logo officiel

### 7.1 Composition

Le logo complet est constitué de deux éléments :

1. Une illustration représentant une bibliothèque japonaise et un lecteur de manga.
2. Le nom ManaKura avec ses lettres et significations dissimulées.

### 7.2 Illustration

L'illustration contient :

- Une maison d'inspiration japonaise.
- Un lecteur assis en tailleur.
- Un manga ouvert.
- Trois mangas numérotés.
- Des fleurs de cerisier.
- Une lanterne.
- Des étincelles.
- Des courbes évoquant le mouvement.

Chaque élément possède une signification et fait partie intégrante de l'identité de la marque.

Ne pas supprimer ou modifier ces éléments dans le logo principal.

### 7.3 Lettrage

Le lettrage officiel est :

- Arrondi.
- Légèrement incliné.
- Moderne.
- Chaleureux.
- Allégé.
- Sans empattements.
- Suffisamment aéré.

Le nom ManaKura doit rester la lecture principale.

Les significations secondaires doivent se découvrir au second regard.

Le lettrage contient :

- Mana en violet profond.
- Manga suggéré par les nuances orchidée et le petit G superposé au n.
- Sakura suggéré par le ruban rose en forme de S et les nuances roses de aKura.
- Kura en orange.
- Agura suggéré par le grand G ambré entourant le K et les accents ambrés du a et de ura.

Le a central relie les différentes significations grâce à ses nuances chromatiques.

Les deux G et le S constituent des éléments identitaires à préserver.

### 7.4 Déclinaisons officielles attendues

| Déclinaison | Usage |
|---|---|
| Logo complet horizontal | Accueil, site, documentation, présentation |
| Lettrage ManaKura seul | En-tête compact, communication |
| Illustration seule | Icône d'application, écran de chargement |
| Fleur Sakura seule | Favicon et très petits formats |
| Lanterne seule | Variante secondaire et usages décoratifs |
| Versions adaptées aux fonds sombres | Thème sombre |
| Versions adaptées aux fonds clairs | Thème clair |

Les variantes monochromes ou simplifiées ne doivent être utilisées que si elles sont fournies ou explicitement validées.

### 7.5 Formats attendus

- SVG : affichage vectoriel, lorsque la qualité du fichier le permet.
- PNG : transparence et affichage matriciel.
- JPEG : communication sur fond opaque.
- ICO : favicon et compatibilité avec les environnements concernés.

Vérifier la nature réelle des fichiers SVG fournis. Ne pas considérer automatiquement un SVG contenant une image matricielle comme un logo vectoriel.

### 7.6 Petites tailles

| Taille | Ressource privilégiée |
|---|---|
| 16 × 16 px | Sakura simplifiée |
| 32 × 32 px | Sakura simplifiée |
| 48 × 48 px | Sakura ou illustration selon lisibilité |
| 64 × 64 px | Illustration seule |
| 128 × 128 px et plus | Illustration seule |
| En-tête horizontal | Logo complet ou lettrage seul |

Ne pas utiliser le logo horizontal complet comme favicon.

L'illustration complète contient trop de détails pour rester identifiable à 16 px.

### 7.7 Règles d'utilisation

Il est interdit de :

- Déformer le logo.
- Modifier ses proportions.
- Étirer l'image.
- Recréer le logo avec une police ressemblante.
- Modifier ses couleurs arbitrairement.
- Supprimer les lettres cachées.
- Ajouter des contours ou des ombres.
- Appliquer un filtre CSS pour recolorer le logo.
- Inverser automatiquement ses couleurs en thème sombre : utiliser la version sombre prévue.
- Ajouter des éléments décoratifs directement sur le logo.
- Générer un nouveau logo sans validation.

Préserver une zone de respiration autour du logo.

À titre indicatif, prévoir un espace libre d'au moins 15 % de la hauteur du logo lorsque la mise en page le permet.

## 8. Typographie de l'application

La typographie du logo et celle de l'interface sont deux éléments distincts.

Ne pas chercher à reproduire le lettrage du logo dans les textes de l'application.

### 8.1 Polices

**Nunito** pour les titres et les chiffres, **Inter** pour les textes et les contrôles. Fichiers locaux, aucune police téléchargée à l'affichage.

### 8.2 Hiérarchie typographique indicative

| Élément | Taille | Graisse |
|---|---|---|
| Grand titre de page | 24 à 28 px | 600 à 700 |
| Titre de section | 18 à 20 px | 600 |
| Titre de carte | 15 à 16 px | 600 |
| Texte courant | 14 à 16 px | 400 |
| Informations secondaires | 12 à 14 px | 400 |
| Boutons | 14 à 15 px | 500 à 600 |
| Statistiques principales | 24 à 32 px | 600 à 700 |

Ces valeurs doivent être adaptées aux jetons existants et au responsive.

Éviter les graisses excessivement fortes.

Privilégier la lisibilité et les espaces plutôt que la multiplication des tailles et des styles.

Utiliser des chiffres tabulaires lorsque cela améliore la lisibilité des statistiques.

## 9. Composants d'interface

### 9.1 Cartes

Les cartes doivent être sobres et aérées.

Privilégier :

- Des angles légèrement arrondis.
- Des bordures discrètes.
- Des ombres faibles ou inexistantes.
- Une hiérarchie claire.
- Des espacements réguliers.

Rayon indicatif : 10 à 16 px, selon les composants existants.

Éviter les cartes imbriquées inutilement.

### 9.2 Boutons

Bouton principal :

- Couleur principale de la marque adaptée au thème.
- Texte suffisamment contrasté.
- Forme légèrement arrondie.
- Aucun dégradé systématique.

Bouton secondaire :

- Fond neutre ou transparent.
- Bordure légère si nécessaire.
- Texte adapté au thème.

Bouton destructif :

- Conserver la couleur fonctionnelle d'erreur ou de suppression.
- Ne pas utiliser l'orange Kura pour masquer la nature destructive d'une action.

### 9.3 Badges

Les badges doivent rester compacts et lisibles.

Utiliser des couleurs sémantiques adaptées à leur fonction.

Les badges décoratifs liés au Mana et aux pouvoirs doivent rester secondaires.

Ne pas multiplier les badges sur les couvertures.

Respecter notamment la consigne de ne pas afficher les badges de rang sur le mur de couvertures.

### 9.4 Navigation

La navigation doit rester simple et immédiatement compréhensible.

Conserver les intitulés habituels :

- Accueil.
- Collection.
- Lecture.
- Paramètres.
- Autres entrées existantes.

Ne pas remplacer ces termes par un vocabulaire RPG.

Les notions de Mana, de chemins et de pouvoirs viennent compléter l'expérience.

### 9.5 Icônes

Réutiliser la bibliothèque d'icônes existante.

Privilégier des icônes :

- Simples.
- Cohérentes.
- De même épaisseur.
- Facilement reconnaissables.
- Accessibles.

Ne pas introduire une nouvelle bibliothèque d'icônes.

Les fleurs, lanternes et étincelles doivent rester des éléments identitaires ponctuels.

## 10. Couvertures et collection

Les couvertures des mangas constituent le principal contenu visuel de l'application.

L'interface doit les mettre en valeur sans entrer en concurrence avec elles.

Respecter :

- Le ratio original des couvertures.
- Une présentation homogène.
- Des espacements réguliers.
- Une lisibilité suffisante des titres.
- Des indicateurs d'état discrets.

Ne pas appliquer de filtre coloré permanent sur les couvertures.

Ne pas ajouter systématiquement des fleurs, des cadres dorés ou des dégradés autour des mangas.

Les couvertures doivent conserver leur identité originale.

## 11. Personnage, mana et expérience

Chaque collection est un personnage, avec sa page : une fiche de jeu aux couleurs de la marque, et non une esthétique de jeu générique.

- **Mana** : une réserve de jeu, consommée par les tomes ajoutés, rendue par la lecture. Jamais d'argent, de prix ni de budget dans la fiche.
- **Potion** : un événement du parcours, raconté sans reproche.
- **Pouvoirs** : ce qu'apprennent les séries lues, de rang E à S.
- **Expérience (XP) et niveau** : les tomes possédés, et surtout les tomes lus.
- **Butin** : les tomes possédés.

### Règles

- La scène est prune foncé dans les deux thèmes ; l'ambiance change avec la famille de la classe.
- XP en orange et ambre, mana en orchidée et rose. Le vert reste réservé aux tomes lus.
- Une jauge a toujours son chiffre écrit à côté.
- Aucun niveau, aucune récompense ni félicitation liés au montant d'une dépense.
- Aucun classement.
- Aucune pénalité liée au temps.
- Aucun effet culpabilisant.

Ne pas utiliser de pièces, de cristaux, de coffres à récompenses ou d'animations de type loot box.

Le niveau, les pouvoirs et le parcours évoquent une progression personnelle, et non une compétition.

Les détails d'affichage sont dans [DESIGN-SYSTEM.md](DESIGN-SYSTEM.md), les calculs les règles et illustrations dans [personnage](personnage/README.md), les champs de l'API dans [CONTRATS.md](CONTRATS.md).

## 12. Illustrations et éléments décoratifs

Les illustrations peuvent reprendre les éléments suivants :

### Sakura

- Fleurs de cerisier.
- Pétales discrets.
- Floraison.
- Renouvellement.

### Kura

- Bibliothèque.
- Maison japonaise.
- Étagères.
- Livres et mangas.

### Agura

- Lecteur assis en tailleur.
- Moment de lecture.
- Confort.
- Lumière chaude.

### Mana

- Étincelles.
- Énergie.
- Imagination.

### Ayumi

- Chemins.
- Courbes.
- Progression.
- Chronologie.

Les éléments décoratifs peuvent être utilisés dans :

- Les écrans d'accueil.
- Les états vides.
- La page Histoire.
- Les écrans de présentation.
- Les écrans de chargement.
- Les messages ponctuels.
- Les illustrations de fonctionnalités.

Ne pas les ajouter systématiquement à chaque composant.

## 13. Dégradés

Les dégradés font partie de l'identité du logo.

Ils permettent de relier les cinq significations du nom.

Dans l'interface, leur utilisation doit être limitée.

Dégradés identitaires possibles :

- Violet Mana vers orchidée Manga.
- Orchidée Manga vers rose Sakura.
- Rose Sakura vers orange Kura.
- Orange Kura vers ambre Agura.

Privilégier des dégradés doux et peu contrastés.

Éviter :

- Les dégradés arc-en-ciel.
- Les dégradés sur les textes courants.
- Les dégradés sur tous les boutons.
- Les fonds entièrement saturés.
- Les effets brillants ou métalliques.

Le logo peut conserver une richesse chromatique supérieure à celle de l'interface.

## 14. Espacements et mise en page

Réutiliser l'échelle d'espacement existante.

À défaut, étudier une base de 4 px :

- 4 px : espacement minimal.
- 8 px : éléments proches.
- 12 px : espacement interne compact.
- 16 px : espacement standard.
- 24 px : séparation de groupes.
- 32 px : séparation de sections.
- 48 px : grands espaces de respiration.

Privilégier les espaces de respiration plutôt que les séparateurs visuels trop nombreux.

L'interface doit rester adaptée à une utilisation quotidienne et à des collections importantes.

Ne pas réduire inutilement la densité d'information des écrans d'inventaire.

## 15. Animations

Les animations doivent être courtes, légères et utiles.

Durées indicatives :

- 120 à 180 ms : interaction simple.
- 180 à 250 ms : transition de composant.
- 250 à 350 ms : ouverture ou fermeture d'une zone importante.

Animations envisageables :

- Apparition douce d'une carte.
- Transition entre deux états.
- Petit éclat ponctuel lors d'un gain d'expérience.
- Mise en évidence d'une signification du logo.
- Apparition progressive d'une étape du parcours.

Éviter :

- Les pétales tombant en permanence.
- Les éléments clignotants.
- Les animations bloquantes.
- Les effets de particules excessifs.
- Les animations de récompense intrusives.

Respecter systématiquement `prefers-reduced-motion`.

## 16. Ton rédactionnel

L'identité de ManaKura doit également se retrouver dans les textes.

Le ton doit être :

- Chaleureux.
- Bienveillant.
- Clair.
- Naturel.
- Légèrement poétique lorsque le contexte s'y prête.
- Respectueux du rythme du lecteur.

Exemples :

| À éviter | À privilégier |
|---|---|
| Vous êtes en retard | Des histoires vous attendent |
| Vous avez perdu votre progression | Votre collection a évolué |
| Objectif non atteint | Encore quelques tomes à découvrir |
| Niveau insuffisant | Pouvoir de rang E |
| Vous devez lire davantage | À chacun son rythme |

Les actions fonctionnelles doivent néanmoins conserver des intitulés explicites.

Ne pas remplacer systématiquement « Ajouter », « Supprimer », « Lire » ou « Possédé » par des métaphores.

## 17. Accessibilité

Respecter autant que possible les recommandations WCAG 2.2 niveau AA.

Vérifier notamment :

- Contraste des textes courants d'au moins 4,5:1.
- Contraste des grands textes d'au moins 3:1.
- Contraste des composants interactifs.
- Navigation au clavier.
- Indicateurs de focus visibles.
- Compatibilité avec les lecteurs d'écran.
- Textes alternatifs des images.
- États non transmis uniquement par la couleur.
- Taille suffisante des zones tactiles.
- Zoom et agrandissement du texte.
- Réduction des animations.

Viser des zones tactiles de 44 × 44 px lorsque la mise en page le permet.

Les couleurs identitaires ne sont pas toutes adaptées à du texte sur fond blanc.

Prévoir des variantes accessibles pour les usages fonctionnels.

## 18. Responsive et plateformes

L'identité doit rester cohérente sur :

- Ordinateur.
- Tablette.
- Smartphone.
- Application Android.
- Application web.
- PWA.
- Environnements serveur et standalone.

Préserver les comportements existants.

Le logo complet doit pouvoir être remplacé par une déclinaison compacte lorsque l'espace disponible est insuffisant.

Ne pas imposer le logo horizontal complet sur les petits écrans.

Vérifier également les thèmes clair et sombre, le fonctionnement hors ligne et les ressources mises en cache.

## 19. Architecture graphique et jetons CSS

Centraliser les couleurs et les valeurs graphiques conformément à l'architecture existante.

Étudier la création de jetons identitaires distincts des jetons fonctionnels.

Exemple conceptuel :

```css
--brand-mana: #450039;
--brand-manga: #A832A8;
--brand-sakura: #FF82BF;
--brand-kura: #FF6500;
--brand-agura: #FFA521;
```

Ces noms sont indicatifs.

Claude doit vérifier les conventions de nommage existantes avant de proposer leur intégration.

Les jetons fonctionnels doivent rester distincts :

- Couleur de texte.
- Couleur de surface.
- Couleur d'action principale.
- Couleur de bordure.
- Couleur de succès.
- Couleur d'erreur.
- Couleur d'avertissement.
- Couleur de lecture.
- Couleur financière.

Ne pas disperser les valeurs HEX dans les composants.

Ne pas créer de système graphique parallèle à celui déjà présent.

Ne pas écraser les personnalisations des thèmes existants.

## 23. Principe directeur

ManaKura doit rester une bibliothèque personnelle avant d'être un univers graphique.

L'identité visuelle doit accompagner la passion du collectionneur sans prendre le dessus sur les mangas.

Le logo raconte une histoire riche à travers ses cinq significations.

L'interface, elle, doit rester simple, élégante, chaleureuse et efficace.

**Cultivez votre passion. Préservez vos histoires.**

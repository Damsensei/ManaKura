# Sources de données et limites

Votre collection est la référence. Les sites et services sont des **connecteurs** : facultatifs, activables un par un, et jamais
modifiés par MangaTrack. Liste et conditions de chacun : [CONNECTORS.md](CONNECTORS.md).

## Sources synchronisées

Une source synchronisée lit une collection publique tenue ailleurs. Un seul connecteur de ce type existe aujourd'hui :
MangaCollec.

### Lecture de MangaCollec

> **Interrompue, constat du 27/12/2026.** Les pages publiques lues ce jour-là (accueil, planning, séries, fiche d'un tome)
> répondent, mais ne contiennent plus les données : le navigateur les charge après coup. MangaTrack ne peut donc plus lire ce site
> pour l'instant. Votre collection reste intacte. MangaTrack réessaie une fois par jour et reprend seul si les pages redeviennent
> lisibles. Il n'appelle pas l'API privée du site, n'en extrait aucun jeton et ne se fait pas passer pour un navigateur.

**Ce qui continue sans cette source**

| Besoin | Sans elle | Avec quoi |
| --- | --- | --- |
| Tomes possédés, lecture, prêts, achats, budget | oui | MangaTrack seul |
| Dates de sortie déjà connues, calendrier, alertes | oui ; une date se corrige à la main | MangaTrack seul |
| Ajouter une série | oui, sauf en collant un lien MangaCollec | recherche AniList, ou saisie à la main |
| Ajouter un tome à une série créée dans MangaTrack | oui | à la main |
| Ajouter un nouveau tome à une édition venue d'une source | oui ; réuni avec celui de la source quand elle le cite | à la main, fiche de la série › Outils de l'édition |
| Reconnaître un ISBN inconnu | en partie | Open Library, Google Books, à activer ; un tome connu est reconnu sans réseau |
| Prix éditeur | oui | BnF, toujours active |
| Couvertures | celles déjà connues tant que leur adresse répond ; sinon image choisie à la main | fichier ou adresse https |
| Nouveaux tomes et nouvelles éditions en France, nouvelles dates | **non**, aucune autre source ne les fournit | — |
| Créateurs suivis | en partie : œuvres, sans les sorties françaises | AniList |
| Tomes cochés sur MangaCollec | **non** | les cocher dans MangaTrack |

**Faut-il désactiver la source ?** Non : active, elle garde tout ce qui a été lu. Désactivée sans précaution, ses tomes, coffrets et
suivis quittent l'affichage ; ils reviennent en la réactivant. « Adopter en local » les copie d'abord dans votre collection : la
désactiver ensuite ne change plus rien. La copie elle-même ne s'annule pas d'un clic, mais elle ne retire rien, et vos choix faits
dans MangaTrack l'emportent si la source revient.

MangaCollec n'offre pas d'API publique documentée. MangaTrack lit **les mêmes pages publiques
qu'un navigateur non connecté**. Jusqu'en décembre 2026, chaque page contenait l'état de l'application sérialisé
dans `globalThis.APP$SERVERDATA.DATA_STORE` (catalogue normalisé + collection publique).

- Seules les pages `/user/<pseudo>/collection`, `/series/<id>` et `/authors/<id>` sont lues,
  toutes autorisées par le `robots.txt` du site.
- Une requête à la fois, 2 s de pause entre deux pages, cache de 20 h à 14 jours :
  une synchronisation quotidienne lit en général quelques dizaines de pages.
- Le jeton de session présent dans la page n'est **ni extrait ni utilisé** ; aucune API
  privée n'est appelée et rien n'est modifié sur MangaCollec.
- Le profil doit être public. Les lectures, prêts et envies ne figurent pas dans la page
  publique de collection et ne sont donc pas repris.

**Si la structure des pages change** (`mangacollec.SourceChanged`) : la lecture s'arrête à la première page inattendue, puis un seul
essai automatique par jour pour tout le serveur ; « Synchroniser… » reste possible. Un seul message Discord est envoyé. La cause
technique figure dans le diagnostic.

**Si la source se vide d'un coup** : rien n'est effacé sans votre accord dans Paramètres › Services connectés si une liste (tomes,
suivis ou coffrets) devient vide, perd plus d'un quart de ses éléments (et plus de 5), ou en perd au moins 3 et plus de la moitié.
La comparaison porte sur la lecture précédente et sur le dernier niveau accepté : des baisses successives finissent donc par poser la
question. Dès 3 éléments perdus, une copie de la base est faite avant. Une liste absente ou une valeur vide ne remplace jamais une valeur connue. Contrepartie : une date retirée par la source reste
affichée jusqu'à la suivante.

Usage strictement personnel : respecter les conditions d'utilisation de MangaCollec et
ne pas réduire `SYNC_DELAY_SECONDS`.

**Tome ou édition ajoutés à la main, puis publiés par la source** : un tome ajouté à une édition connue est réuni à celui de la
source (voir [utilisation.md](utilisation.md)). Une édition entière créée à la main ne l'est pas : les deux coexistent.

### Écarts et report vers une source

Paramètres › Écarts entre sources compare la collection MangaTrack à la dernière copie lue de
la source (`app/sources_diff.py`) ; aucune requête n'est faite pour cela. **MangaTrack n'écrit
jamais sur une source.** Pour MangaCollec : le site n'a pas d'API d'écriture officielle, et l'API de son application
refuse les clients tiers (en-têtes d'application signés, jeton et épreuve de calcul anti-robot,
constat du projet Librarius en décembre 2026). La reproduire reviendrait à contourner cette
protection, ce que le projet exclut. Les changements « à reporter » sont donc faits par
l'utilisateur sur le site, guidé par la liste et ses liens ; la synchronisation suivante les vérifie.
Piste étudiée ensuite : un favori exécuté par l'utilisateur sur mangacollec.com, dans sa propre
session, qui appliquerait la liste via le client du site (voir `docs/BACKLOG.md`).

## Valeur de la collection

La valeur est une **estimation**. Pour chaque tome, MangaTrack prend le premier prix disponible :

1. dernier prix neuf relevé en boutique ;
2. prix unitaire saisi pour l'édition ;
3. prix Google Books, si ce service est actif ;
4. tarif de l'éditeur pour sa catégorie, lu au catalogue de la Bibliothèque nationale de France ;
5. barème fixe de sa catégorie.

La valeur d'occasion applique un coefficient (0,55 par défaut) faute de relevé.

C'est un ordre de grandeur pour l'assurance ou le budget, pas une cote : les éditions
épuisées, collectors ou premières impressions peuvent valoir bien plus.

## Boutiques

Chaque tome liste les boutiques configurées. « Comparer les prix » lit celles qui sont cochées
(Paramètres › Prix et boutiques) ; les autres restent de simples liens.

| Site | Lecture (constat du 26/12/2026, réseau domestique) | Ce qui est retenu |
| --- | --- | --- |
| FNAC | recherche par ISBN puis fiche (2 pages) | meilleure offre neuve et meilleure occasion, si l'EAN est le bon ; vendeur tiers signalé |
| AbeBooks | page de l'ISBN | meilleure offre par état, port compris ; prix de libraires, souvent au-dessus du neuf français pour le neuf |
| Vinted | recherche « série tome N » | annonce la moins chère dont le titre désigne ce tome et lui seul |
| BDfugue | fiche par ISBN (JSON-LD) ; peut refuser (403) | prix de la fiche |
| eBay | API officielle, avec votre clé (Services connectés) ; sans clé, lien seulement. Pas encore essayée avec une vraie clé | occasion en achat immédiat livrable en France : la moins chère, port compris |
| Amazon, Cultura, Leboncoin, Bazar du Manga | refus, ou lecture interdite par robots.txt | lien seulement |

Ces comportements évoluent : un site peut s'ouvrir ou se fermer sans préavis. La FNAC et Vinted n'ont pas
été essayées depuis l'adresse d'un serveur : elles peuvent la refuser. Les conditions d'utilisation des
sites n'ont pas été vérifiées par le projet ; décochez une boutique si elles vous l'interdisent.

Vinted ne donne pas d'ISBN. Une annonce est écartée si elle vise plusieurs tomes (« lot », « tomes 1 à 5 »,
« 5 et 6 »), un autre titre (« One Piece Magazine », « Dragon Ball Super »), une autre édition ou une autre
langue. Dans le doute, elle est écartée : mieux vaut aucun prix qu'un faux.

### Pas de moteur de repli

L'API Google Custom Search est fermée aux nouveaux clients (arrêt le 1er janvier 2027) et
la page Google n'est pas lisible par un programme. Le repli par l'API Brave Search a été
**retiré le 26/12/2026** (audit 2026-12, décision D4) : il ne donnait en général qu'un
titre et un extrait, rarement un prix. Pour une boutique qui refuse la lecture, le lien
direct et « Chercher via Google » (ouvert dans votre navigateur) restent proposés.

### eBay

robots.txt interdit les pages de recherche d'eBay : elles ne sont jamais lues. L'API officielle Browse demande une clé
d'application gratuite (developer.ebay.com › Application Keys, clés de **production**). eBay indique que l'accès de
production à ses API d'achat peut être soumis à son accord. Aucun nom de vendeur n'est enregistré.

### Règles de lecture des pages boutiques

Un seul chemin (`app/pricing.py`) pour le relevé d'un tome, le relevé de série et la
recherche en boutique : robots.txt lu selon la RFC 9309 (jokers `*` et `$`, règle la plus
longue, Allow à égalité) et mis en cache 24 h ; 3 à 5 s, au hasard, entre deux requêtes vers un
même domaine ; redirections suivies à la main (3 au plus), chacune revérifiée (hôte exclu,
robots.txt de l'hôte d'arrivée) ; adresses non publiques refusées (garde SSRF) ; un refus
n'est jamais réessayé autrement.

### Identité envoyée aux boutiques

- **Relevé que vous lancez** : le User-Agent et la langue de votre navigateur (celui du téléphone si
  vous êtes sur téléphone), suivis de `MangaTrack/<version>`. Jamais vos cookies.
- **Tâche automatique** : `MangaTrack/<version>`, ou un User-Agent de navigateur, lui aussi suivi de
  `MangaTrack/<version>`, si l'option de la boutique est cochée (mode expert).
- robots.txt est toujours lu et appliqué au nom de `MangaTrack`. Un site qui refuse reste un lien.

### Relevé de prix

- **« Comparer les prix »** (fiche d'un tome) : boutiques cochées, neuf et occasion, 30 s au plus ; une
  boutique lue il y a moins de 72 h n'est pas relue (durée réglable, `price_cache_days`), même si elle a refusé ;
  une boutique en erreur se retente à la main, ou seule le lendemain.
- **« Relever les prix de la série »** : boutiques neuves cochées seulement, 50 tomes au plus.
- **Surveillance des prix** : seul relevé planifié, réglable et désactivable (24 h, 10 tomes, prix gardé 72 h).
  Tomes à acheter et envies avec alerte occasion seulement. Une boutique qui refuse n'est plus sollicitée jusqu'au
  passage suivant ; si toutes refusent, le passage s'arrête.
- « À partir de » prend l'offre disponible la moins chère en base, quel que soit son âge ; la date est affichée.
- Un échec n'efface pas un prix déjà relevé : il reste daté, avec la raison du dernier échec.
- Seul un prix neuf vendu par la boutique elle-même sert à estimer la valeur de la collection.

## AniList et Wikipédia (infos de série, recommandations)

- **AniList** (API GraphQL publique, sans clé) : note moyenne, popularité, statut et tomes
  au Japon, genres, thèmes (hors spoilers), résumé anglais, **recommandations votées par
  la communauté**. Une requête toutes les 1,2 s au plus (limite publique ≈ 90/min), cache 30 jours.
- **Correspondance** : AniList connaît surtout les titres japonais/anglais. MangaTrack essaie
  le titre, le titre sans accents puis le nom de franchise, et calcule un score ; sous
  0,75 il signale « incertaine », sous 0,6 la série n'alimente pas les recommandations.
  Si le nom de franchise n'apparaît dans aucun titre AniList, le score est divisé par deux
  (évite d'associer « Bleach - Official Bootleg » à un autre manga). Un extra (guide,
  databook) est rattaché à l'œuvre mère, ce qui est voulu. Correction manuelle possible.
  Mesuré sur la collection réelle : Arslān → Arslan Senki, Tsugai → Yomi no Tsugai,
  Captain Tsubasa - Olive et Tom → Captain Tsubasa ; les anime comics et certains hors-séries
  n'ont pas d'équivalent AniList.
- **Wikipédia FR** (API MediaWiki + REST) : résumé de la page dont le titre contient le
  nom de la franchise, sinon rien (pas de page approximative). Wikipédia limite vite le
  débit (HTTP 429 constaté après quelques requêtes) : le résumé n'est demandé qu'à
  l'ouverture d'une fiche, jamais en lot, et retenté plus tard en cas de refus.
- « Recommandé par les fans de… » reflète les goûts de la communauté AniList (surtout
  internationale), pas forcément la disponibilité en France : d'où « Édité en France »
  (catalogue connu localement) ou « Chercher en France ».

## Suggestions

Les suggestions viennent du catalogue déjà connu de MangaTrack : auteurs (via les rôles « auteur »,
« scénario », « dessin », « auteur original »…) et titres d'une même franchise. Une série
sans lien d'auteur ni titre commun (suite par un autre auteur sous un autre nom) ne sera
pas trouvée. L'idée peut être écartée ou ajoutée aux envies.

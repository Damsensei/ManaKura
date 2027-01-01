# Journal des versions

> **Numérotation** (décision du 26/12/2026) : ManaKura est en **bêta, version 0.9.0**, et reste en 0.x.y
> jusqu'à la validation de l'application mobile, qui sera la 1.0.0. Les numéros 1.0 à 4.1 ci-dessous sont
> d'anciennes étapes internes ; ils sont gardés comme repères dans l'historique et dans les noms de documents.

## 0.26.0 — des pouvoirs illustrés, et MangaCollec comparé à tout le profil (bêta)

- **Pouvoirs** : « invocation » et « esprit » disparaissent. Chaque série commencée apprend un pouvoir au personnage, appelé sort, technique, compétence ou pouvoir selon sa classe. Chaque carte montre son dessin, son effet, la série dont il vient, et ce qui manque pour le rang suivant.
- **Grimoire** : 132 dessins, un par pouvoir et par rang. Touchez un pouvoir pour voir ce qu'il devient de E à S et les séries qui l'ont appris.
- **Caractéristiques** : « Sur quoi se basent-elles ? » donne le sens de chacune, les genres qui la nourrissent et le calcul des points.
- **Lexique illustré** : un dessin par mot, et deux nouveaux thèmes, Pouvoirs et Caractéristiques.
- **Crédits**, dans Paramètres : les auteurs des dessins, les polices, les sources d'information et les logiciels libres, avec leur licence.
- **MangaCollec est comparé à l'ensemble de vos collections**, et non plus à une seule : déplacer une série ne crée plus d'écart. Chaque écart indique la collection concernée, et « Reprendre MangaCollec » écrit là où la série se trouve déjà.
- Le pseudo MangaCollec se saisit une seule fois pour tout le profil, et une série déjà rangée ailleurs n'est plus ajoutée en double. Seul le propriétaire des collections voit et tranche les écarts.
- Niveaux, rangs, mana et seuils ne changent pas.

## 0.25.0 — déplacer ses séries, et un lexique (bêta)

- **Lexique** : Paramètres › Lexique explique en une phrase les mots du personnage, de la collection, de la lecture, des achats et du partage. Il se parcourt par thème, se cherche sans les accents et marche hors ligne.
- Un bouton **Lexique** sur la fiche du personnage ouvre directement ses mots à lui.
- **Déplacer des séries vers une autre collection**, depuis le menu ⋯ d'une série ou la sélection de la Collection : tomes, doubles, lectures, notes, prêts, commandes, achats et ventes partent avec elles. La fenêtre annonce ce qui part, et les deux collections sont copiées juste avant.
- Une série déjà présente là-bas est réunie : un tome possédé des deux côtés devient un double, et chaque dépense reste comptée une fois.
- **Téléphone relié à un serveur** : « Recevoir d'autres collections », dans Synchronisation, ajoute celles qui n'y étaient pas encore. Jusqu'ici, un téléphone associé par code ne pouvait en avoir qu'une, donc rien à changer. La collection déjà reliée est reconnue : elle n'arrive pas en double.
- **Personnage** : « Autre personnage » crée une collection ou, sur téléphone, mène à celles du serveur.

## 0.24.0 — le personnage prend vie (bêta)

- **Portraits** : vingt illustrations, une par famille de classe, en style masculin ou féminin. Le crayon près du nom change le style, qui suit la collection.
- **Expérience** : un tome possédé donne 1 XP, sa première lecture 2 XP de plus. Le niveau 100 se gagne à 3 000 XP ; ensuite, un rang d'Ascendance tous les 150 XP, sans limite. Le niveau affiché change donc dès la mise à jour.
- **Voie** : au niveau 100, « Consacrer cette voie » fixe titre et portrait. « Renaissance » en choisit une autre sans rien perdre.
- **Invocations** : rangs selon les tomes lus (1, 2, 3, 6 et 11), S quand la série est finie et entièrement lue. Chaque rang a sa technique, réunie dans le grimoire.
- **Hauts faits** : trente distinctions, datées dans le parcours et conservées. Jusqu'à trois quêtes, avec des tomes déjà possédés.
- **Mana** : il revient en début de mois. Lire n'en rend plus ; au-delà de la réserve, des potions prennent le relais.

## 0.23.0 — synchroniser avec ManaKura.fr ou son serveur (bêta)

- **Synchroniser avec** : ManaKura.fr, ou votre serveur par son adresse IP ou son nom. Le choix est le même sur le téléphone et sur un serveur Docker. ManaKura.fr n'est pas encore ouvert : l'application le dit, sans demander de mot de passe.
- **Avec son compte** : nom et mot de passe suffisent. Vous choisissez ensuite quoi faire de la collection ouverte (l'ajouter au serveur, la réunir avec une autre, la garder ici) et lesquelles recevoir. Le code et l'invitation restent possibles.
- **De serveur à serveur** : un serveur Docker se synchronise avec un autre, dans les deux sens. Chacun garde ses connecteurs, ses relevés et ses alertes.
- **Partager depuis le téléphone** : l'application explique qu'il faut un serveur et y mène.
- **Collections des utilisateurs** : l'Admin peut permettre aux comptes de déposer leurs propres collections (non au départ).
- **Serveur public** : `compose.public.yml` installe ManaKura sous un nom de domaine, avec un certificat reconnu ([guide](docs/installation.md#serveur-public)).

## 0.22.0 — connecteurs, formats de fichier et Paramètres regroupés (bêta)

- **Connecteurs** : toutes les sources sur une page, par catégorie, avec une phrase sur ce que chacune apporte. La BnF est fournie et ne se retire pas ; les autres se coupent, et « Retirer ce connecteur » oublie leur clé ou leur pseudo.
- **Importer ma collection** : MangaCollec est un import parmi d'autres, à côté de Bubble et des autres applications par fichier. Le couper ou le retirer ne fait plus disparaître aucun tome.
- **Format de fichier à décrire** : un texte court dit à quoi correspond chaque colonne d'un CSV particulier, même quand série et tome sont mélangés. Il se saisit, se colle ou se lit dans un fichier, et reste proposé ensuite.
- **Paramètres** : Profil et Écarts entre sources y entrent et quittent le menu de gauche ; Mises à jour est à côté de l'aide. Les anciennes adresses y mènent. La rangée des collections n'y est plus affichée.
- **Accueil** plus compact : le personnage tient en une bande, le bandeau et les couvertures sont plus petits.

## 0.21.1 — mana, potions et invocations (bêta)

- **Plus d'argent dans la fiche du personnage** ni dans son bloc d'accueil : ni montant, ni budget. Ils restent dans Achats.
- **Mana** : une réserve pleine au début du mois. Ajouter un tome en consomme, en lire un en rend. Elle grandit avec le niveau.
- **Potions** : quand le mana manque, le personnage en prend une et son parcours s'en souvient.
- **Invocations**, à la place des compétences : chaque série lue devient un esprit, avec un élément tiré de ses genres et un rang de E à S. Les cinq plus puissants forment l'équipe.
- **Parcours** : l'historique de vos gestes, avec le nom du personnage. Il emprunte la voie d'une série, est en apprentissage quand tout ce qui est paru est lu, expert quand la série est finie. Chaque étape porte le jour du geste.
- **Documentation** : un dossier réunit les règles du personnage, les tables, les matrices et les illustrations.

## 0.21.0 — votre collection devient un personnage (bêta)

- **Personnage** : une fiche de jeu pour chaque collection, avec portrait, titre, niveau, caractéristiques tirées des genres lus et quêtes en cours. Le cadre du portrait pourra recevoir une image.
- **Un nom à lui** : le personnage peut porter un autre nom que sa collection. Il suit sur le téléphone, le serveur et dans les sauvegardes.
- **Mana** : c'est maintenant l'argent réellement dépensé, avec ce qui reste du budget du mois. Les tomes lus donnent de l'expérience et font monter de niveau ; dépenser, jamais.
- **Mon parcours** quitte Lecture et se trouve dans Personnage. L'ancienne adresse y mène.
- **Accueil** : le bloc « Mana » présente la collection ouverte, son personnage, son titre et son mana.
- **Profil** se lit comme les Paramètres : une ligne par collection et par compte, et ses réglages quand on la touche.
- **Thème** : un bouton en haut de l'écran passe du clair au sombre en un geste.
- **Sur téléphone**, Personnage est en haut de l'écran ; Profil s'ouvre depuis les Paramètres.
- Un Viewer voit le portrait, le titre et les caractéristiques, jamais le mana, l'expérience ni les lectures.

## 0.20.0 — comptes, vitrine et invitations (bêta)

- **Profil dans le menu de gauche** : personnages, collections, comptes, mot de passe, thème et déconnexion au même endroit. Sur téléphone, il s'ouvre en haut de l'écran.
- **Créer une collection** depuis Profil : un nom suffit, son personnage et sa classe apparaissent aussitôt.
- **Trois rôles** : Admin, Utilisateur (gère les collections que vous lui associez) et Viewer (les consulte). Vous choisissez les collections en créant le compte.
- **Un Viewer ne voit plus aucune dépense** : séries, descriptif, tomes possédés et manquants, rien d'autre. Un partage « en lecture » existant suit cette règle.
- **Lien public** : montrez une collection à quelqu'un sans compte, avec recherche et tomes manquants. Il se remplace ou se coupe d'un geste.
- **Invitation** : un lien, par e-mail ou copié, relie l'application Android d'une personne à son compte.
- **Changer de collection** : la rangée de noms reste à l'écran quand la page défile et remplace l'ancien sélecteur.
- **Accès** : un nouveau mot de passe annule l'invitation en attente, et un téléphone dont on retire la collection ne la retrouve pas sans nouvelle invitation.
- **Synchronisation** : une série reçue s'affiche sans changer de page, et une modification faite pendant un échange part aussitôt.
- **Logo** : la maison remplace la fleur en haut de l'écran du téléphone.
- Corrigé : un compte sans collection restait bloqué sur la dernière copie, sans pouvoir se déconnecter.

## 0.19.0 — toutes vos collections, d'un geste (bêta)

- **Changer de collection** : une rangée de noms en haut de l'écran. La page reste la même, seuls les chiffres changent.
- **Toutes les collections** : totaux, séries, tomes et statistiques réunis. Un tome présent deux fois compte pour deux possessions et un seul tome différent.
- **Modifier depuis cette vue** : possédé et lu, sur la fiche d'une série. Si plusieurs collections l'ont, chaque bouton nomme la sienne.
- **À vérifier** : ManaKura signale deux séries de même titre ou un achat noté deux fois, et vous décidez : réunir, laisser distinct ou retirer l'un des deux.
- **Classes** : chaque collection est un personnage, avec une classe tirée de ses genres et démographies. Elle s'affiche dans Profil et comptes et en haut de l'écran.
- **Dans le navigateur, l'écran n'attend plus le serveur** : possession, lecture, suivi et liste d'achats s'enregistrent d'abord sur l'appareil, puis partent dès que
  possible, avec la date du geste.
- Corrigé : recharger des données inchangées faisait croire à une coupure du réseau.
- Corrigé : « Annuler » pouvait rester sans effet quand la réponse du serveur s'était perdue.

## 0.18.1 — mêmes fonctions partout (bêta)

- **Menu de profil sur téléphone** et dans l'application, comme sur ordinateur : profil, collections, thème et, sur un serveur, déconnexion.
- **Thème** clair, sombre ou automatique, directement dans ce menu.
- **Aide de la recherche** : disponible aussi sur téléphone, dans « Affichage ».
- **Mon parcours** : ajouté au menu de gauche sur ordinateur.

## 0.18.0 — profils, prix payés et lecture hors ligne (bêta)

- **Profil et comptes** : une rubrique à part (« Profils » sur le téléphone), séparée de « Collections ». Sur ordinateur et tablette, un bouton en haut à droite y mène et déconnecte.
- **Supprimer un compte désactivé ou un profil** et toutes ses collections, après avoir vu ce qui sera perdu et saisi son nom. Un administrateur peut aussi renommer un compte.
- **Prix payé** : une estimation n'est plus jamais enregistrée comme une dépense. Elle s'affiche avec « ≈ » ; vous saisissez le montant, ou vous la confirmez d'un geste.
- **Panier du magasin** : si un achat échoue en route, ceux déjà faits quittent le panier et ne sont pas refaits.
- **Lecture sans réseau** : la pile à lire et les listes restent consultables, avec la date de la copie.
- **Date de lecture** : « Lu jusqu'au… » propose aujourd'hui, la date de sortie ou « Je ne sais plus ». Cocher de nouveau un tome lu garde sa date.
- **Coffrets** : retirer un coffret ne supprime plus sa dépense ; les tomes absents de la fiche sont signalés.
- **Recherche** : les filtres (« tome:3 ») restent dans votre collection ; un ISBN inconnu n'est plus rangé sous « Dans ma collection ».
- Corrigé : exemplaires en plus oubliés dans la valeur, tomes comptés deux fois dans les envies, plage « 1 - 3 » refusée.
- **Onglet du navigateur** : la maison remplace la fleur.
- **Paramètres** : une page à part, ouverte par la roue, à toutes les tailles d'écran. Le menu de gauche ne montre plus ses rubriques.
- **Mana** : les achats du mode magasin et les commandes reçues disent aussi ce qu'ils apportent.
- **Contact** : une adresse e-mail dans Paramètres › Aide et diagnostic › À propos.

## 0.17.1 — la maison revient dans le logo (bêta)

- **Logo complet**, avec sa maison, dans l'en-tête et le menu.
- **Mode sombre** : les lettres du logo s'éclaircissent ; plus de cartouche blanc.
- **Paramètres** : une seule entrée sur ordinateur, la roue en haut à droite. Leur menu s'affiche à gauche quand vous y êtes.
- **⚠ Téléphone ou serveur d'avant la 0.17.0** : suivez d'abord les marches à suivre de la 0.17.0, ci-dessous.

## 0.17.0 — un seul nom, de nouvelles couleurs (bêta)

- **Nouvelle identité** : logo, icônes, couleurs prune et orchidée, polices Nunito et Inter, paysage de jour ou de nuit sur l'accueil. Le vert veut toujours dire « lu ».
- **ManaKura partout** : application Android, dossier, projet Docker, fichiers et variables. Vos anciennes sauvegardes, exports et bases sont toujours lus.
- **⚠ Téléphone** : pour Android, c'est une autre application ; elle ne remplace pas la précédente. **Sauvegardez depuis l'ancienne, installez ManaKura, restaurez**, puis supprimez
  l'ancienne ([marche à suivre](docs/MOBILE.md#passer-à-la-0170)).
- **⚠ Serveur** : les volumes Docker changent de nom ; à copier une fois ([marche à suivre](docs/installation.md#passer-à-la-0170)).

## 0.16.0 — nouveau nom : ManaKura (bêta)

- **L'application s'appelle maintenant ManaKura.** L'application installée, le serveur, les fichiers et les sauvegardes continuent de fonctionner sans rien faire. Le logo ne change
  pas pour l'instant.
- **Mana** : un tome possédé et lu compte pour un mana. Le total s'ajoute à l'accueil avec le widget « Mana », et un message dit ce que chaque lecture ou
  achat apporte.
- **Compétences** : la fiche d'une série dit où vous en êtes, d'« en apprentissage » à « acquise ». Une série n'est acquise que terminée, possédée et lue en entier.
- **Lecture › Mon parcours** : les étapes de la collection, mois par mois, et une fiche (voie, mana, compétences, chemins ouverts, début de l'aventure).
  Pas de points, de niveau ni de classement.
- La page cachée explique enfin le nom.
- Corrigé : hors ligne, marquer un tome lu dans Lecture affichait une erreur alors que la lecture était bien gardée.

## 0.15.1 — mises à jour plus rapides à arriver (bêta)

- **Application** : une nouvelle version est cherchée à l'ouverture, au plus une fois par heure au lieu d'une fois par jour. Paramètres affiche la version
  installée, sans ouvrir la rubrique.
- **Site** : Mises à jour ne parle plus que de la version du site, avec un simple rappel de la dernière version de l'application.
- La page cachée a maintenant une couverture et des dessins.

## 0.15.0 — mises à jour à part, écrans allégés sur téléphone (bêta)

- **Mises à jour** a sa propre rubrique dans Paramètres. « Aide et diagnostic » garde les guides, les signalements et le diagnostic.
- **Notification « ManaKura x.y.z est disponible »** sur Android, même application fermée : silencieuse, une fois par version. « Me prévenir quand une version
  est disponible » la coupe, avec l'annonce sur l'accueil. Dans un navigateur, « Me prévenir sur cet appareil » coupe le message à l'ouverture.
- **Onglets plus visibles** : l'onglet ouvert est en couleur pleine, les autres en texte foncé ; un bord estompé montre qu'il en reste.
- **Filtres sur une seule rangée au téléphone** dans Collection, Achats, Envies et Statistiques. Dans Ma liste, « Article libre », « Sélectionner » et l'export
  sont sous « ⋯ » ; les totaux des envies tiennent côte à côte.
- Une page cachée raconte d'où vient l'application. À vous de la trouver.
- Corrigé : un menu refermé aussitôt ouvert pouvait empêcher le choix dans le menu suivant.

## 0.14.0 — statistiques lisibles, une seule recherche (bêta)

- **Statistiques refaites** : un grand bandeau (tomes possédés, part lue, quatre repères), puis des graphiques aérés. Chaque graphique mensuel dit sa
  moyenne et son record. Trois couleurs gardent toujours le même sens : violet pour la collection, vert pour la lecture, ambre pour l'argent.
- **Six rubriques au lieu de dix** : Auteurs, Éditeurs, Genres et Éditions sont dans « Répartition », Temps et Progression dans « Évolution ».
  Les anciennes adresses fonctionnent toujours.
- **Période en un geste** : Tout, 12 mois, Cette année. Les autres filtres s'ouvrent avec « Filtrer » et se retirent un par un.
- La vue d'ensemble affiche sept blocs ; les autres s'ajoutent avec « Personnaliser ». Une vue déjà personnalisée est conservée.
- **Une seule barre de recherche**, en haut, qui s'adapte : elle filtre la page dans Mes séries, Créateurs suivis, À vendre et Lecture, et sert à
  chercher dans Ajouter et en Mode magasin. « Chercher partout » élargit au catalogue, aux créateurs et à la recherche en ligne.

## 0.13.2 — mises à jour plus simples (bêta)

- **Application** : un seul bouton « Mettre à jour » enchaîne recherche, téléchargement, contrôle et installation. Android demande toujours sa
  confirmation, et, la première fois, l'autorisation d'installer.
- Une nouvelle version s'annonce sur l'accueil. L'application propose, une seule fois, de les chercher chaque jour ; sans accord, aucune recherche.
- **Serveur** : la commande de mise à jour se copie d'un clic. Le serveur ne se met toujours jamais à jour tout seul.
- Ces nouveautés servent à partir de la mise à jour suivante : celle-ci s'installe encore avec les anciens boutons.

## 0.13.1 — retirer une lecture (bêta)

- **Lecture** : « Retirer une lecture… » dans le menu ⋯ d'une série, et une croix sur chaque ligne de « Lus récemment ». Un tome, ou tous ceux de la
  ligne, redeviennent « à lire » ; ils restent dans la collection.

## 0.13.0 — accueil simple, rubrique Lecture, Paramètres rangés (bêta)

- **Accueil simple** : derniers ajouts, dernières lectures et dernières sorties, rien d'autre. « Ajouter un widget » propose le reste (chiffres clés,
  budget, manquants, sorties à venir…), à ajouter, retirer et ordonner dans une seule fenêtre. L'accueil revient à cette version simple pour tout
  le monde ; aucune donnée ne change.
- **Nouvelle rubrique Lecture** dans le menu, à côté de Collection : à lire, séries pas commencées, lus récemment, terminées. « Lu jusqu'au… » coche
  plusieurs tomes d'un coup. L'ancien onglet Collection › Lecture y mène.
- **Que lire ?** : une série possédée et jamais commencée, tirée au hasard. « Une autre idée » en propose une autre, « À lire ensuite » la met dans la pile.
- **Paramètres rangés en quatre groupes** : Général, Mes données, Sources et prix, Aide. Chaque service se règle là où il sert : Discord et e-mail
  dans Notifications, boutiques et eBay dans Prix et boutiques, jeton GitHub dans Aide et diagnostic, jeton d'API dans Avancé. Le mot de passe
  rejoint Collections et comptes. Les anciennes adresses fonctionnent toujours.
- Aucune migration : schéma v22, comme en 0.12.0.

## 0.12.0 — identité Sakura, collections, ventes et sauvegardes (bêta)

- **À faire une fois** : mettre à jour le serveur et l'application ensemble. Depuis l'application 0.11.0, touchez Paramètres › Aide et
  diagnostic › « Chercher une mise à jour ». Migration v22, automatique, avec une copie de la base faite avant.
- **Valeur estimée** : un double mis en vente reste compté dans le stock et la valeur jusqu'à sa vente ; elle peut donc monter un peu.
- **Nouvelle identité Sakura** sur le site et l'application : logo, couleurs, polices et icônes, en clair et en sombre. La connexion, la première
  installation et la liste cadeaux publique la suivent aussi.
- **Plus facile au doigt** : liens, légendes et tris de 44 px au moins sur téléphone et tablette, aucun texte sous 12 px, onglet ouvert toujours visible.
- **Icônes** : favicon net à toutes les tailles et icône dédiée sur l'écran d'accueil de l'iPhone.
- **Importer / Exporter** : un seul écran, à la place des cartes de « Collection et données ». Colonnes à associer pour le tableau d'un autre logiciel, aperçu
  exact, annulation des cinq derniers imports, export de quelques séries ou d'une liste d'ISBN. Aucun échange avec un autre service n'a été essayé en réel.
- **Créateurs suivis** : fiche d'un auteur et alerte quand une source connectée cite une nouvelle œuvre.
- **Plusieurs collections, comptes et partage** : une collection se partage en lecture ou en modification, se met en archive et se restaure.
  Une collection archivée peut être supprimée définitivement par son propriétaire, après saisie de son nom ([guide](docs/COLLECTIONS.md)).
- **Lecture seule sans impasse** : dans une collection partagée en lecture ou archivée, un bandeau l'annonce et les actions impossibles
  disparaissent. Un lecteur voit les informations de série déjà enregistrées et les guides de la rubrique Aide.
- **Hors ligne sur ordinateur et tablette** : le bandeau tient sur une ligne au lieu de remplir l'écran.
- **À vendre** : mise en vente des doubles, vente avec prix et frais, correction, annulation. La dernière copie et une copie prêtée sont refusées ([guide](docs/VENTES.md)).
- **Sauvegardes** : un écran pour sauvegarder, restaurer et revenir en arrière, sur le site et dans l'application. Copie complète et vérifiée, chiffrée par
  une phrase secrète si vous le voulez (perdue, la copie est illisible). Sur Android : dossier au choix et sauvegarde programmée ; un échec se voit dans
  l'application, sans notification. Une copie unique enregistrée ailleurs est affichée à part, et une copie de plus de 30 jours est signalée. Google Drive, OneDrive, Dropbox, carte SD et clé USB : non vérifiés. L'ancienne rubrique « Collection et données »
  y mène ([guide](docs/SAUVEGARDES.md)).
- **Serveur : archive complète chaque nuit**, toutes collections comprises, dans le dossier de sauvegarde. Elle est chiffrée dès que l'administrateur
  choisit une phrase secrète dans Paramètres › Sauvegardes ; le serveur ne garde jamais cette phrase, et perdue, les archives sont illisibles. Tant qu'aucune
  n'est choisie, la copie reste en clair et un avertissement s'affiche. Un échec se voit sur cet écran ([guide](docs/SAUVEGARDES.md)).
- **Restaurer ne rend jamais un droit retiré** : les comptes d'aujourd'hui gardent leurs droits, un compte disparu depuis revient désactivé.
- **Mises à jour de l'application Android** : recherche et téléchargement automatiques au choix, signature vérifiée avant installation. Mettez le serveur et
  l'application à jour ensemble : ils n'échangent qu'avec la même version de données. Un téléchargement interrompu reprend, un fichier refusé
  n'est pas repris chaque jour ([guide](docs/MISES-A-JOUR.md)).
- **Lecture de MangaCollec interrompue** (constat du 27/12/2026, le site a changé ses pages) : message clair, collection intacte, un essai automatique par
  jour. Une source qui se vide d'un coup n'efface plus rien sans votre accord ([détails](docs/sources-et-limites.md)).
- **Ajouter un tome à une série venue d'une source**, sans attendre qu'elle le cite : un ou plusieurs numéros, date, ISBN, prix payé. Quand la source le
  cite, les deux tomes sont réunis et vos données gardées ; un cas douteux vous est demandé sur la fiche. Un tome ajouté par erreur se supprime, avec la liste de ce qui part avec lui et « Annuler ».
- **Mise à jour qui échoue en boucle** : la copie de la base faite avant la première tentative n'est plus jamais effacée, et une copie interrompue ne reste plus
  sur le disque.
- **Bouton Retour** : il ferme la fenêtre ouverte et vous laisse sur la page ; une saisie non enregistrée n'est plus perdue sans question.
- **Mode magasin** : le champ de recherche passe avant l'aide, donc visible dès la première visite sur téléphone.
- **Paramètres mieux rangés** : trois groupes, Ma collection, Connexions et Application. Les adresses ne changent pas.
- **Première installation plus simple** : elle ne demande plus aucune source ; une source se relie dans Paramètres › Services connectés.
- **Aide et diagnostic** : liens vers les guides et carte « À propos ».
- **Ponctuation** : plus de « ? » ni de guillemet seuls en bout de ligne.
- **Serveur muet** : une page qui n'obtient pas de réponse l'annonce au bout de 30 secondes et propose « Réessayer », au lieu de rester en chargement.
- **Guide d'utilisation** réécrit par besoin, index de la documentation revu.
- **Compte MangaCollec modifiable** dans Paramètres › Services connectés, même s'il vient du déploiement :
  `MANGACOLLEC_USER` n'est plus qu'une valeur de départ. Le changement est confirmé, puis la collection du nouveau
  compte est lue aussitôt ; si le profil est introuvable, l'ancienne collection reste en place.

## 0.11.0 — application Android autonome et synchronisation (bêta)

- **Application Android complète sans serveur** : la collection est enregistrée sur le téléphone. Elle remplace celle de la 0.10.0, qui ne
  faisait qu'afficher un serveur. APK sur GitHub et sur votre serveur (25 Mo). Guide : `docs/MOBILE.md`.
- **Synchronisation facultative avec votre serveur** : Paramètres › Synchronisation, une adresse et un code. Automatique, y compris après
  des modifications hors ligne ; une même information modifiée des deux côtés attend votre choix, une disparition massive aussi.
- Mise à jour de l'application depuis votre serveur, sinon depuis GitHub. Migration v21.
- **À faire une fois** : mettre le serveur en 0.11, puis associer les téléphones qui avaient la 0.10.0 (l'adresse est déjà remplie).

## 0.10.0 — application Android (bêta)

- **Application Android** : même interface, une seule adresse à saisir. APK fourni par le serveur (page de connexion, Paramètres ›
  Aide et diagnostic) et par la page des versions GitHub. Guide : `docs/MOBILE.md`.
- Scan des codes-barres dans l'application, même livre tenu couché ; exports enregistrés dans Téléchargements.
- Certificat privé de l'installation Docker accepté après confirmation de son empreinte ; alerte s'il change.
- **À faire une fois** après la mise à jour manuelle : `docker compose restart proxy` (automatique avec Semaphore).
- Corrigé : à la première connexion sur un appareil, la copie hors ligne n'était enregistrée qu'après un rechargement.

## Non publié — interface ordinateur, accueil, mises à jour, préparation mobile

- **Prix simplifiés** : la fiche d'un tome et le bloc « Où l'acheter » d'une série montrent seulement la boutique la moins chère, en neuf et en occasion. La
  comparaison complète s'ouvre au moment d'acheter, depuis Ma liste, Envies ou la fiche.
- **Prix gardés en base 72 h** (réglable) : aucun relevé ne relit un prix plus récent, « Comparer » compris (c'était
  1 h). Plus ancien, il reste affiché avec sa date. Un refus n'est plus retenté à chaque ouverture. Migration v20.
- **Alerte occasion** (remplace « Prix cible ») : un seuil par tome à acheter ou par série en envie. Seule l'occasion
  alerte ; les seuils déjà saisis sont gardés.
- **Surveillance des prix** : relecture régulière et limitée des tomes à acheter et des envies avec alerte (24 h,
  10 tomes, le tout réglable). Active par défaut si le service « Boutiques » l'est.
- **eBay** : occasions par l'API officielle, avec une clé gratuite à saisir dans Services connectés. Migration v19.
- **Serveur d'envoi des e-mails réglable dans l'interface** (Services connectés › E-mail) avec bouton « Tester » et
  erreurs en clair ; SSL (port 465) accepté. Un serveur fourni par le déploiement reste prioritaire.
- **Liste cadeaux en PDF ou CSV**, à télécharger ou à envoyer par e-mail ; la page web privée devient facultative.
- **Acheter en ligne** (Achats › Ma liste) : toute la liste dans le panier Amazon en un lien, page par page pour les
  autres boutiques, puis « J'ai commandé ».
- Corrigé : la FNAC refusait les relevés de prix ; ManaKura s'y annonce désormais sous son seul nom.
- Corrigé : le mode magasin affichait « null » dans le panier vide tant que le budget n'était pas chargé.
- **« Confirmer la réception »** pour une commande entière ou un colis partiel : les tomes entrent dans la collection.

- **Paramètres › « Services connectés »** (ex-« Connecteurs et clés API ») : une seule liste, triée par catégorie.
  - La clé Google Books, le jeton GitHub, le webhook Discord et le pseudo MangaCollec se règlent dans la ligne de
    leur service ; les cartes « Clés API » et « MangaCollec » disparaissent.
  - MangaCollec n'a plus qu'un interrupteur (il y en avait deux), avec confirmation si des tomes en dépendent.
  - Notifications ne garde que le choix des alertes.

- **Partage à sa place** : la liste cadeaux est dans Achats › Envies, bouton « Partager », avec le choix des articles
  visibles ; l'agenda des sorties est dans Achats › Plan. Ils ne sont plus dans Paramètres ni dans Ma liste.
  Les adresses déjà créées continuent de fonctionner.

- **Un seul onglet « Plan »** (audit 2026-12, lot 10), à la place de « Plan d'achat » et « Calendrier » :
  - En haut, les sorties à venir mois par mois face au budget, ou sur un calendrier ; précommande en un geste.
  - En dessous, les tomes à acheter ce mois-ci, **séries suivies sans tome possédé comprises**.
  - **Découverte** (désactivée par défaut) : premiers tomes de séries aimées par les lecteurs de vos séries.
  - Conservés : abonnement agenda, envoi Discord, prévisionnel 12 mois, 4 stratégies, frais de port, écartés.
    Le regroupement « par semaine » est remplacé par le choix d'un jour dans le calendrier.
  - **Même tome dans une autre édition** : un tome possédé en édition spéciale, collector ou réédition n'est
    plus compté comme manquant ni proposé, sauf s'il est dans la liste d'achats. Les éditions qui regroupent
    des tomes (perfect, intégrale, 2-en-1…) gardent leur propre décompte.
  - Corrigé : un tome paru sans date connue était présenté « À paraître » dans le détail d'une édition non suivie.

- **Petites évolutions** (audit 2026-12, lot 9) :
  - **Prix cible atteint** : après un relevé que vous lancez, alerte Discord (une par tome et par prix cible)
    et étiquette dans Ma liste, avec la boutique, l'état et la date. Frais compris quand le site les annonce.
  - **Inventaire** (mode magasin) : scannez ou tapez les ISBN à la suite, chaque tome est marqué possédé ;
    compteur et « Annuler » par tome. Un tome commandé n'est pas marqué : sa réception reste à enregistrer.
  - **« Annuler »** après « Marquer possédé », « Retirer de la collection », une plage de tomes ou une
    sélection : date d'acquisition, suivi et liste « à reporter » reviennent à l'état d'avant.
  - **Nouvelles éditions** : la synchronisation signale (accueil et Discord) une nouvelle édition d'une série
    dont vous possédez des tomes. Écartées : éditions déjà suivies ou anciennes, première lecture d'une série.
  - **Jeton d'API personnel** (Paramètres › Connecteurs et clés API) : lecture seule, liste fermée
    d'adresses, révocable ; seule son empreinte est conservée.
  - Corrigé : sur téléphone, les messages passaient derrière un panneau ouvert (« Annuler » intouchable).
  - Migration v18.

- **Version 0.9.0 (bêta)** et retrait de tout ce qui était déprécié :
  - Routes supprimées : `POST /api/prices/check` et `PUT /api/editions/{id}/reading` ; `GET
    /api/volumes/{id}/prices` ne prend plus `refresh` (il ne fait plus jamais de réseau).
  - Anciens réglages de prix (`price_by_type`, `price_by_publisher`, `price_default`, `price_special`,
    `special_keywords`) et anciennes adresses 3.x (`#collection`, `#/achats/suivies`…) supprimés.
  - Toujours lues, car ce sont vos données : anciennes sauvegardes, ancien nom de la base, migrations.
  - Corrigé : « Aller au contenu » (clavier) renvoyait à l'accueil.

- **Comparer les prix** (audit 2026-12, lot 8) :
  - Fiche d'un tome : un seul bouton **« Comparer les prix »** ; chaque boutique s'affiche dès qu'elle a
    répondu. FNAC, **AbeBooks** (nouvelle) et Vinted sont lues, en plus de BDfugue.
  - Une seule offre par boutique et par état : la meilleure, port compris quand le site l'indique. Prix
    exact s'il n'y a qu'une offre, **« à partir de »** s'il y en a plusieurs.
  - Seul le livre exact est retenu (ISBN). Vinted n'en donne pas : le titre doit désigner la série et ce
    tome seulement ; lots, autres éditions et autres langues sont écartés.
  - Un prix de vendeur tiers ou d'occasion ne sert jamais à estimer la valeur neuve de la collection.
  - Une boutique lue il y a moins d'une heure n'est pas relue. Aucun relevé automatique des boutiques.
  - Paramètres › Prix et boutiques : la case « Comparer les prix dans cette boutique » (auparavant sans
    effet) décide des boutiques lues. Amazon, Cultura, Leboncoin et Bazar du Manga restent des liens.
  - Migration v17.

- **Dette technique** (audit 2026-12, lot 7) :
  - Relevés de prix : les boutiques voient votre navigateur (ordinateur ou téléphone) **suivi de
    « ManaKura/version »** ; 3 à 5 s au hasard entre deux requêtes vers un même site (2 s avant).
    La recherche en boutique peut donc prendre jusqu'à 15 s.
  - Ancienne interface v3 retirée (12 scripts, plus chargés depuis la 4.0).
  - `main.py` découpé par domaine ; réseau commun (`net.py`), tâches de fond communes (`jobs.py`),
    utilitaires de l'interface regroupés.
  - Une redirection ne peut plus emporter un jeton vers un autre site.
  - « Lu jusqu'au tome N » se déduit des tomes lus.

- **Sauvegardes et exploitation** (audit 2026-12, lot 6) :
  - Sauvegardes automatiques (nuit, avant migration) **sans secrets** : ni compte, ni clé de session,
    ni clés API, webhook ou adresses secrètes. Après une restauration, toutes les sessions sont
    fermées et ces éléments sont à ressaisir s'ils ne viennent pas du déploiement. Les anciennes
    sauvegardes restent restaurables.
  - Les 5 dernières copies `pre-migration-*` sont gardées, les plus anciennes sont supprimées.
  - Démarrage refusé, sans rien écrire, si la base vient d'une version plus récente de l'application.
  - `X-Forwarded-For` n'est cru que depuis une adresse privée (`FORWARDED_ALLOW_IPS`).
  - `POST /api/calendar` refuse une action inconnue (422) au lieu de régénérer l'adresse.

- **Navigation simplifiée** (audit 2026-12, lot 5) :
  - Achats passe de 6 à 5 onglets : « Séries suivies » devient un filtre d'**Envies** (« Tout · Séries
    suivies · Tomes », avec « J'en possède ») ; `#/achats/suivies` y redirige.
  - « Écarts entre sources » n'apparaît que si un site synchronisé est actif ; sur téléphone, pastille
    sur la roue des Paramètres et entrée en tête de leur liste.
  - Stats › Finances : la carte « Budget du mois (hors filtres) » devient une tuile qui mène à
    Achats › Budget.
  - Détail d'un tome : un seul bloc **« Prix et où l'acheter »** (au lieu de « Prix et valeur » et du
    volet « Où l'acheter », qui listaient les mêmes boutiques) ; la ligne « Prix neuf » en double est
    retirée.
  - Liste cadeaux et abonnement agenda : un seul composant, identique dans Achats et dans Paramètres
    (renommer, aperçu et « S'abonner » disponibles partout).

- **Paramètres réorganisés** (audit 2026-12, lot 4) : 8 rubriques — Collection et données · Prix et
  boutiques · Connecteurs et clés API · Notifications · Apparence · Compte · **Aide et diagnostic** ·
  Avancé. « Signaler un problème », « Application et mises à jour », Système et Journal passent dans
  Aide et diagnostic (anciennes adresses redirigées) ; le détail des connecteurs (conditions, santé)
  est replié sous chaque connecteur. Retirés car en double : la carte budget (réglable dans
  Achats › Budget, lien conservé), le bouton d'envoi du classeur dans Notifications (reste dans
  Exporter), les cartes « Tarif éditeur BnF » et « Barème » (sources automatiques, visibles sur le
  prix de chaque tome).
- **Clés API dans l'interface** : clé Google Books et jeton GitHub se saisissent dans Connecteurs et
  clés API (jamais réaffichés ; une valeur du déploiement prime). Table unique des secrets
  (`app/runtime.py`) utilisée par le statut, la saisie et les copies de la base.
- **Ticket GitHub direct** : « Créer le ticket » publie un rapport sur GitHub avec le jeton enregistré
  (texte expurgé, un ticket par rapport). Migration **v16** : `bug_reports.issue_url`, `issue_number`.
- **Diagnostic technique (.zip)** à télécharger (aperçu identique) : version, schéma, nombre de
  lignes, santé des connecteurs, tâches, navigateur, derniers messages — sans donnée de collection,
  pseudo, e-mail, IP ni clé. Le pseudo MangaCollec n'apparaît plus dans les erreurs de synchronisation.
- **Favori « Envoyer à ManaKura » et partage depuis le téléphone retirés** : `GET /capture` ramène à
  l'accueil ; `POST /api/prices/capture` et `GET /api/capture/bookmarklet` supprimés. Les prix déjà
  capturés restent en base et comptent toujours.

- **Un seul prix par tome** (audit 2026-12, lot 3) : catalogue, valeur estimée, statistiques, plan
  d'achat, envies et exports utilisent la même cascade (`Catalog.price_info`) : relevé boutique le plus
  récent → prix saisi pour l'édition → Google Books → tarif BnF de la catégorie → barème fixe par
  catégorie. Stats › Finances n'affiche plus deux valeurs différentes (tuile « Valeur de la
  collection » et « Valeur actuelle estimée ») ; l'en-tête de la bibliothèque donne le même montant.
  **Montants qui changent** : un tome sans prix connu prend le barème de sa catégorie (manga poche
  7,50 € au lieu de 7,20 € ; « Perfect » grand format 12,50 € au lieu de 13,50 €…) ; un prix saisi
  pour une édition compte désormais aussi dans la valeur estimée (source « prix saisi ») ; les
  exemplaires en double comptent dans la valeur du catalogue et des statistiques, comme dans la
  valeur estimée. Le réglage « Mots-clés édition spéciale », devenu sans effet, est retiré.

- **Relevés de prix conformes** (audit 2026-12, lot 2) : toutes les lectures de pages boutiques passent
  par un seul chemin (`app/pricing.py`). robots.txt est lu selon la RFC 9309 (jokers `*` et `$`, règle
  la plus longue : « Disallow: /*?q= » est désormais respecté), chaque redirection est revérifiée (hôte
  exclu, robots.txt de l'hôte d'arrivée, délai par domaine ; 3 au plus) et les adresses non publiques
  sont refusées (boutique saisie en `localhost`, IP privée, `.local`… : refus à l'enregistrement ;
  nom qui se résout vers une adresse interne : refus à la lecture). « Relever les prix » d'un tome
  (`POST /api/prices/check`) et le comparateur « Comparer les prix en boutique » (désormais
  `GET /api/shops/search`, avec `refresh=1` pour « Relancer ») suivent ces règles ; le comparateur
  liste en plus les autres boutiques en lien seulement.
- **Brave Search retiré** : connecteur, clé (interface, `MANAKURA_BRAVE_API_KEY`, `compose.yml`) et
  repli « via moteur de recherche ». Le lien « Chercher via Google » reste proposé. Une clé déjà
  enregistrée reste en base, inutilisée, et toujours retirée des exports.
- **API retirée** : `POST /api/search` (remplacé par `GET /api/shops/search`). Une ancienne interface
  qui envoie encore `brave_api_key` à `PUT /api/account/integrations` est ignorée sans erreur.
- Accueil, Achats : sans budget mensuel défini, plus de « budget épuisé » ; liens internes corrigés
  (« Définir mon budget », « Dépenses du mois », « tomes à compléter ») et vérifiés par un test.
- Développement : le serveur de démonstration (`tools/devserver.py`) remplit à nouveau ses profils ;
  `pip-audit` signale les dépendances vulnérables en CI.

- **Budget recentré** : Achats › Budget ne parle plus que de ce que vous mettez de côté. La carte « Payé
  réel et valeur estimée » (et sa répartition par source) en est retirée ; son tableau par catégorie,
  série ou éditeur passe dans Statistiques › Finances (« Valeur actuelle par groupe »), qui montrait déjà
  la valeur de la collection. Trois tuiles au lieu de six (payé, engagé, sorties prévues : le budget et le
  reste sont dans l'en-tête) et une carte **« Pour compléter vos séries »** : coût des tomes manquants et
  nombre de mois au budget actuel, avec un lien vers le plan d'achat.

- **Mode ordinateur** (grand écran et souris) : barre latérale complète avec les sous-écrans de Collection,
  Achats, Statistiques et Paramètres (les onglets de page disparaissent), pastille du nombre d'écarts à
  arbitrer, barre qui reste visible au défilement, contenu sur **toute la largeur** de l'écran.
  Tablette et téléphone gardent l'affichage actuel.
- **Détail d'un tome sous la grille** (tablette et ordinateur) : cliquer un tome affiche son détail juste
  sous la grille de son édition, la case du tome est encadrée ; un autre clic change de tome, « ✕ » ferme.
  Sur téléphone, le détail reste un volet qui monte du bas. Les fiches s'ouvrent en pleine page (plus de
  volet latéral).
- **Paramètres › Signaler un problème** : rapport de bug ou idée (titre, description, étapes, résultat
  attendu, informations techniques facultatives et visibles avant l'envoi), gardé dans ManaKura
  (migration v14, table `bug_reports`, incluse dans les sauvegardes). Chaque rapport, ou tous, se
  télécharge en Markdown, part par e-mail (SMTP configuré, sinon votre messagerie) ou s'ouvre en ticket
  GitHub prérempli ; « Marquer traité » quand c'est corrigé.
- **Calendrier du mois** dans Achats › Calendrier (à côté de la liste sur grand écran, au-dessus sur
  téléphone) et dans le widget d'accueil « Prochaines sorties » : pastilles aux couleurs d'état (à réserver,
  précommandé, commandé), aujourd'hui cerclé, un jour touché filtre la liste. Bouton « Masquer le
  calendrier » mémorisé (`calendar.achats`, `calendar.home` dans les préférences). Composant
  `MonthCalendar` (`core/calendar.js`), utilisable clavier.
- **Prix par défaut fiables, plus modifiables** : un tome sans prix relevé en boutique (ni Google Books)
  prend le **tarif éditeur de sa catégorie**, lu au catalogue de la **BnF** (notice de dépôt légal, zone
  UNIMARC 010 $d ; nouveau connecteur `bnf`, **source de base toujours active**, non désactivable). Le prix
  n'est pas relevé tome par tome : les tomes sont rangés par catégorie (celles du barème) et par éditeur,
  et pour chacune ManaKura lit **une seule fois** 3 tomes témoins récents ; leur médiane sert à tous les
  tomes de la catégorie. Le planificateur relève chaque jour les catégories qui n'ont pas encore de tarif.
  Seulement en dernier recours : un **barème fixe et daté**. Les prix par type, par éditeur, par défaut, « édition
  spéciale » et le barème ne se règlent plus (anciennes valeurs ignorées) ; restent le coefficient
  d'occasion et les mots-clés « édition spéciale ». Paramètres › Budget, prix et boutiques : carte « Tarif
  éditeur par catégorie (BnF) » (tarifs et témoins, en lecture seule). Migration v15 (`official_prices`).
  Routes `GET /api/prices/official/status`, `POST /api/prices/official/refresh` ; `GET /api/prices/learn`
  retirée. Le relevé des prix lancé par l'utilisateur n'interroge pas la BnF (relevée seule, chaque jour). Nouvelle source de valeur : `editeur`
  (tarif BnF de la catégorie).
- **Relevés de prix avec votre navigateur** : un relevé ou un aperçu lancé par l'utilisateur envoie aux
  boutiques le User-Agent et la langue de son navigateur (ManaKura agit pour lui), jamais ses cookies
  ni sa session. robots.txt reste lu avec l'identité de ManaKura et un refus (403, défi anti-robot)
  n'est pas réessayé. Les relevés planifiés gardent l'identité de l'application.
- Boutique **Decitre retirée** (fermée), y compris des listes de boutiques déjà enregistrées.
- Favori « Envoyer à ManaKura » : lit aussi le prix affiché des pages sans données produit (Amazon,
  FNAC…), l'ISBN dans le texte de la page et l'ASIN dans l'adresse Amazon.
- **Accueil restructuré** : bande de chiffres clés (séries, tomes possédés, à lire, manquants, à paraître),
  puis quatre rubriques titrées : À lire, Budget et achats, Compléter ma collection, Suivi. La
  personnalisation (masquer, réordonner) se fait à l'intérieur de chaque rubrique.
- **Écarts entre sources › « Mettre à jour MangaCollec »** : après confirmation, chaque page MangaCollec à
  modifier s'ouvre à tour de rôle (« C'est fait, suivante »), puis « Synchroniser pour vérifier ».
  ManaKura n'écrit toujours rien lui-même sur le site.
- **Paramètres › Application et mises à jour** : version installée, vérification des versions publiées
  sur GitHub (nouveau connecteur `github`, désactivé par défaut, au plus une fois par jour, « Vérifier
  maintenant »), message au démarrage quand une nouvelle version existe ; installation sur téléphone ;
  feuille de route mobile (mode autonome, synchronisation téléphone ⇄ serveur, applications Android et
  iPhone : en préparation). Routes `GET /api/system/update`, `POST /api/system/update/check`.
- README et index de la documentation réécrits pour être lus par un utilisateur ; nouveau `docs/MOBILE.md`.

## Non publié — recherche « Boruto tome 4 » et aide du mode magasin

- La recherche comprend un numéro de tome écrit naturellement : « Boruto tome 4 », « Naruto t12 », « vol. 4 »,
  « n°4 », « #4 », « Boruto 4 ». Un titre qui contient lui-même un numéro (« Kaiju n°8 », « Mob Psycho 100 »)
  reste un titre. Les recherches en ligne ne reçoivent que le titre.
- Mode magasin : « Boruto tome 4 » donne directement la réponse pour ce tome (choix si plusieurs éditions) ;
  encadré « Comment ça marche ? » en haut de la page.

## Non publié — résumés en français

- Les résumés de séries et d'œuvres découvertes s'affichent **en français** (Wikipédia FR). Le résumé anglais
  d'AniList n'apparaît plus en repli : sans page Wikipédia FR, la fiche indique qu'il n'y a pas de résumé en
  français et qu'il en existe un en anglais.
- Nouveau réglage **Paramètres › Apparence › Langue des résumés** (Français / Anglais), réglage `content_language`.

## Non publié — écarts entre sources

- **Paramètres › Écarts entre sources** : ManaKura compare votre collection (tomes possédés, éditions suivies,
  coffrets) à la dernière lecture de chaque site synchronisé (MangaCollec pour l'instant) et liste chaque différence
  avec les deux valeurs.
- Arbitrage écart par écart ou en lot : **Garder ManaKura** (le changement passe dans « À reporter sur MangaCollec »,
  avec un lien vers la page de la série), **Reprendre MangaCollec** (ManaKura prend la valeur du site, après
  confirmation si des tomes sortent de la collection), **Ignorer**. Rien n'est écrit sur MangaCollec.
- La synchronisation suivante vérifie les reports : un changement fait sur MangaCollec sort de la liste tout seul
  (« N report(s) vérifié(s) » dans le journal de synchro). Une décision devient caduque si l'élément change dans ManaKura.
- Migration v13 : table `source_decisions` (sauvegardée dans l'export personnel). API : `GET /api/sources/diff`,
  `POST /api/sources/diff/decisions`.

## Non publié — renommage complet en ManaKura

- Dépôt autonome `ManaKura` (sorti de DMS-PROD, historique conservé).
- Identifiants techniques renommés : projet compose et image `manakura`, secrets `MANAKURA_SECRETS_DIR`
  (`/etc/manakura`), variables Semaphore `MANAKURA_*`, base `manakura.db`, sauvegardes `manakura-*`.
- Compatibilité : la base à l'ancien nom est renommée au démarrage si `manakura.db` n'existe pas ; les exports
  de l'ancien nom (formats v1 à v3) restent importables. Les anciennes sauvegardes ne sont
  plus concernées par la rotation (à supprimer à la main).
- Déploiement Semaphore : migration automatique des volumes, secrets et sauvegardes (DMS-PROD,
  `ANSIBLE/playbooks/docker/projects/manakura`). Mode manuel : le projet compose s'appelle désormais
  `manakura` ; copier les anciens volumes vers `manakura_*` avant `docker compose up`.

## 4.1.0 — 2026-11-30 (branche main) — prix, valeur, envies, fiche façon BetaSeries

Demandes recueillies dans `docs/BESOINS-4.1.md` ; étude des sources dans `docs/RECHERCHE-SOURCES-4.1.md`.

- **Payé réel et valeur estimée**, côte à côte et jamais additionnés : Budget, Stats, fiche série, panneau tome.
  La valeur vient du prix relevé en boutique, puis de Google Books, puis d'un **barème par catégorie** (poche,
  grand format, kanzenban, collector, coffret, light novel, artbook, manhwa, BD) modifiable dans Paramètres.
  C'est une estimation, présentée comme telle avec sa source et le taux de tomes au prix observé.
- **Mode magasin** : la section « En boutique » interroge directement les boutiques qui le permettent (BDfugue,
  Vinted, Cultura, Decitre) et affiche leurs résultats. L'application se présente sous son propre nom, respecte
  robots.txt et espace ses requêtes. Un refus donne un lien direct, sans contournement.
- **Prix des sites protégés** (Amazon, FNAC, Cultura, Vinted, Leboncoin) : favori « Envoyer à ManaKura » et
  partage depuis le mobile. Le prix de la page que vous consultez arrive dans un formulaire à confirmer (`#/capture`).
- **Achats › Envies** : séries non possédées et tomes à acheter, classés par priorité (1 à 3), date de sortie ou
  coût, avec totaux par priorité. Une envie n'entre jamais dans la collection.
- **Fiche série façon BetaSeries** : note de référence MangaUpdates (repli AniList) séparée de votre note,
  statut, démographie corrigeable, description repliable, « Où l'acheter », onglets Tomes · Casting · Univers ·
  Infos, concordance avec MangaCollec (« Identique » ou liste des écarts), liens vers d'autres sites
  (Manga-Sanctuary en lien seulement : pas d'API, reprise interdite par ses conditions).
- **Panneau tome** : date de sortie, ISBN copiable, prix et valeur, **couverture propre au tome** (adresse https
  ou fichier PNG/JPEG/WebP ≤ 2 Mo).
- **Statistiques** redessinées : palette catégorielle validée en clair et sombre, anneaux, jauges, aires,
  info-bulles au clavier ; vue d'ensemble **personnalisable** (blocs à choisir, réordonner, masquer) ; retour de
  la **longueur d'étagère** ; répartition et filtre **par démographie** (shōnen, seinen, shōjo, josei, kodomo).
- **Liens Amazon** `/dp/{asin}` (ASIN, puis ISBN-10, puis recherche), y compris pour les ISBN 979.
- **Connecteurs** (désactivés par défaut) : MangaUpdates (note, statut, genres), Google Books (fiche et prix
  catalogue ; une clé facultative `GOOGLE_BOOKS_API_KEY` est conseillée, le quota sans clé étant nul), AniList
  (casting).
- **Migrations** v10 (cache `book_info`), v11 (envie par série, démographie des séries locales), v12
  (`prices.source` : relevé automatique ou capture). Sauvegarde automatique avant chaque migration.

## 4.0.0 — 2026-11-29 (branche main) — refonte complète

Issue d'audits menés en parallèle par des agents dans le navigateur, sur des jeux de 0 à 4 400 tomes
(`docs/audit-4.0/`), puis d'arbitrages (`docs/REFONTE-PLAN.md`) et d'une validation design, QA et utilisateurs.

- **Nouvelle interface** (modules ES sans build, CSP stricte conservée) : navigation Accueil · Collection · ＋ ·
  Achats · Stats, avec barre en bas sur mobile et rail sur ordinateur ; recherche globale dans l'en-tête ;
  Paramètres à part, avec un mode Avancé pour les outils techniques. Design system documenté
  (`docs/DESIGN-SYSTEM.md`), thèmes clair et sombre.
- **Possession ≠ lecture** : 7 états de tome (lu, possédé non lu, manquant, commandé, précommandé, non paru,
  prêté), distingués par la forme et l'icône en plus de la couleur, avec une légende commune. En mode Lecture,
  seuls les tomes lus sont verts.
- **Fiche série en page** (`#/serie/<id>`, bouton Retour, filtres, recherche et défilement de la collection
  conservés) : descriptif, auteurs, éditions, coffrets, prochaines sorties, achats et dépenses, coût pour
  compléter, notes, priorité, favori. Panneau tome (`#/serie/<id>/tome/<vid>`) pour les actions courtes.
- **Collection = ce que je possède** : la recherche globale trouve aussi les séries non possédées (catalogue
  local et connecteurs actifs). Elle propose de les **suivre** ou de les **mettre en liste d'achats**, sans les
  ajouter à la collection. Les séries suivies sont dans Achats › Suivies.
- **Bibliothèque pour les grosses collections** : modes grille, compacte, liste et tableau, densité réglable,
  filtres combinés et sauvegardés, favoris, listes personnelles, actions groupées.
- **Accueil assistant** : widgets actionnables (quoi acheter, sorties, manquants, presque complètes, budget,
  reste à lire) qu'on peut réordonner et masquer.
- **Achats et budget** : registre des dépenses (source unique du « payé », sans double comptage),
  commandes, précommandes imputées à leur mois de sortie, remboursements, frais de port, achat direct, plan
  d'achat expliqué, calendrier des sorties, budgets par série.
- **Statistiques centralisées** : vue d'ensemble, collection, lecture, finances, auteurs, éditeurs, genres,
  éditions, temps, avec filtres de période, éditeur, catégorie et série.
- **Mode magasin** : « Je l'ai déjà ? » et « Ça rentre dans mon budget ? » par titre ou ISBN, avec un panier du
  jour.
- **Performances** : `/api/data` 864 → 115 ms, `/api/plan` 1 112 → 59 ms, `/api/stats` 592 → 83 ms sur
  4 400 tomes ; ETag et réponse 304 sur les données.
- **Migrations** v6 (registre), v7 (précommandes), v8 (listes, priorité, favori), avec sauvegarde automatique
  avant migration. À noter après la mise à jour : le « payé » du mois peut augmenter, car les exemplaires
  supplémentaires entrent au registre. L'« engagé » peut baisser, car une précommande compte au mois de sa sortie.
- **Migration v9** : toute dépense du registre reçoit une date de débit (date d'achat, sinon date de saisie).
  Un prix saisi sans date compte donc désormais dans un mois, et le « payé » est identique dans l'Accueil, le
  Budget, les Stats et la fiche série. La sauvegarde avant migration est écrite dans `BACKUP_DIR` (`/backups`),
  hors du volume de la base, avec repli sur `DATA_DIR/backups`.
- **Budget non défini** : le budget de 60 € n'était qu'une valeur par défaut. Sur une base où il n'a jamais été
  saisi, l'application affiche désormais « Définir mon budget ». Un budget enregistré est conservé.
- **Import CSV** : les colonnes Lu, Prix payé, Emplacement et Note sont reprises. L'aperçu signale les colonnes
  ignorées et les conflits de prix. Réimporter son propre export ne change rien.
- **Hors ligne** : tous les modules sont mis en cache à l'installation. Un écran resté en erreur se recharge
  au retour du réseau.
- **Contrôle automatique** : un test échoue si une classe utilisée par l'interface n'a aucun style
  (`tools/check_css_classes.py`).

## 3.2.0 — 2026-11-29 (branche feature/standalone-v3)

Issue du brainstorming `docs/BRAINSTORM-3.2.md` (audit collectionneur + comparatif BetaSeries,
Trakt, MyAnimeList, StoryGraph, Letterboxd, BDGest…).

- **Couleurs enfin visibles après déploiement** : adresses des fichiers versionnées
  (`style.css?v=…`) ; un navigateur ne peut plus garder l'ancienne feuille de style.
- **Thème au choix** : automatique / clair / sombre (bouton dans l'en-tête, Réglages → Apparence),
  appliqué avant l'affichage, mémorisé sur l'appareil.
- **Lecture en masse façon « vu jusqu'ici »** : fiche série ou édition en mode *Lecture*,
  toucher le tome N marque 1→N lus ; retoucher un tome lu annule à partir de lui. Fiche tome :
  « ✓ Lu », « Lu jusqu'ici », « Marquer non lu ». Lecture indépendante de la possession.
- **Lu partout** : coche « lu » dans toutes les grilles de tomes, badge « Lus N / Lu » sur le
  mur, filtre « Lecture », recherche `lu:oui`, `lecture:"en cours"`, `note>7`, `prete:oui`.
- **Mur de couvertures** : libellés clairs (« Manque 2 », « Complète »…), tri par titre,
  derniers ajouts, manquants, à lire, valeur.
- **Statistiques** (Collection → Statistiques) : par auteur, série, éditeur, genre, type
  (possédés, lus, à lire, % lu, manquants, à paraître, valeur, payé ; triables, exportables)
  et par année (ajoutés, lus, pages, dépensé, parutions).
- **Auteurs** saisissables à la création manuelle d'une série (réutilise un auteur connu).
- **Découvrir** : « Voir la fiche » remplace la recherche Google — résumé (Wikipédia FR ou
  AniList), infos, pourquoi c'est proposé, où l'acheter, liens, ajout à la collection ou aux envies.
- **Prix** : « N offres dès X € » quand l'aperçu est possible ; pour les sites qui refusent la
  lecture automatique, bouton « Voir les offres sur … » (plus de message « bloqué »).
- **Réglages** en 5 rubriques (Ma collection, Prix et boutiques, Alertes, Connecteurs,
  Compte et appareil) avec sommaire ; les rubriques ouvertes restent ouvertes après une action.

## 3.1.0 — 2026-11-28 (branche feature/standalone-v3, non déployée)

**ManaKura** : nouveau nom affiché, nouvelle identité visuelle, lecture suivie.

- **Nom** : ManaKura (titres, logo, manifeste, notifications, calendrier, signature HTTP).
  Identifiants techniques inchangés (projet compose, volume Docker, chemin Ansible, base)
  pour ne pas couper le déploiement ni les données.
- **Palette** sobre neutres « zinc » + accent indigo-violet, clair et sombre ; pictogrammes
  au trait au lieu des émojis ; nouveau logo et icônes PNG (192, 512, maskable).
- **MangaCollec n'est plus qu'un connecteur** : liens, popularité, synchronisation, pseudo et
  adoption n'apparaissent que s'il est actif ; l'outil de report « MangaCollec » est inactif
  par défaut ; rien à « reporter » tant qu'aucun outil n'est actif.
- **Lecture** (Collection → Lecture) : pile à lire, ma liste de lecture ordonnée, en cours,
  pas commencées, « ✓ Lu t.N » ; statistiques (lus, % de la collection, pages, rythme
  mensuel, durée estimée pour finir la pile, genres et auteurs lus, séries terminées,
  historique 12 mois). Lectures datées tome par tome (migration v5, reprise de « lu jusqu'au tome N »).
- **Installer l'application** : bouton « Installer l'app » (Chrome, Edge, Android) et
  marche à suivre iPhone/iPad dans Réglages → Application mobile.
- **Base tarifaire** : prix moyen **par éditeur** (proposé depuis vos prix payés et relevés,
  médiane, à valider) ; **achat direct** : bouton « Acheter sur Amazon » vers la fiche produit par ISBN.
- **Mode magasin** (Achats → Mode magasin, ou ＋ Ajouter) : ISBN au clavier, à la douchette
  ou à la caméra en rafale, panier « il vous manque / déjà possédé / déjà commandé », total,
  budget restant, « J'ai acheté ces tomes » (ajoutés à la collection et au budget).
- **Posséder une plage de tomes** (« 3-12, 15 ») depuis la fiche édition.
- Correctifs : compte rendu d'import qui disparaissait au rechargement ; panier du mode
  magasin écrasé par un rendu plus ancien lors d'un scan rapide.

## 3.0.0 — 2026-11-28 (branche feature/standalone-v3, non déployée)

Application autonome : la collection ne dépend plus d'aucun site.

- **Migrations versionnées** (`app/migrations.py`, schéma v4) : sauvegarde automatique
  `backups/pre-migration-vN-*.db`, une transaction par migration, retentative après échec.
- **Corrections manuelles verrouillées** des séries, éditions et tomes MangaCollec (date,
  ISBN, titre…) : prioritaires sur les synchronisations, annulables. Écriture directe pour les séries locales.
- **Connecteurs** : registre avec capacités, activation individuelle, état de santé
  (Réglages → Connecteurs externes). Installation neuve : aucun appel réseau externe.
- **Exemplaires multiples** (doublons volontaires, revente), **coffrets** (contenu, possession → tomes possédés),
  **nouvelle édition** d'une série existante.
- **Commandes** : Commander (montant engagé, port, référence) → Reçu (tome possédé une seule
  fois) → Remboursement ; Annuler ; **prix cible**. « Acheté » rend désormais le tome possédé.
- **Budget** calculé par le serveur : payé / engagé / estimé, remboursements, revente, report,
  budget strict, annuel, exceptionnel, par série, prévisionnel 12 mois avec prix estimés signalés.
- **Plan d'achat** à 4 stratégies (équilibré, ne rien rater, compléter, économies),
  justification par tome, éléments écartés, comparaison, simulation de panier.
- **Imports prévisualisés** (aucune écriture avant confirmation) ; un « non possédé » ne retire
  plus un tome possédé sans case explicite (**changement de comportement**) ; limites de taille.
- **PWA hors serveur** : service worker (coquille), instantané IndexedDB par compte,
  modifications en file rejouées au retour, conflits visibles, purge à la déconnexion.
- Tome sans date : état « Date inconnue » (plus compté manquant) ; séries saisies à la main :
  tomes « parus, date inconnue » (plus de fausses « sorties du mois » ni d'alertes jour J).
- Correctifs : sauvegarde personnelle `personal-v2` incluant les séries créées localement
  (la v1 les perdait à la restauration) ; adoption MangaCollec copiant aussi les coffrets ;
  import Excel depuis l'interface (le fichier était envoyé vide).
- Qualité : 103 tests (dont 7 navigateur Playwright, 1280 et 390 px, réseau externe bloqué), `pip-audit` sans alerte.

## 2.2.0 — 2026-11-28

Interface simplifiée : moins d'écrans, l'essentiel d'abord.

- **4 onglets** au lieu de 8 : Accueil, Collection, **Achats** (À compléter, Sorties,
  Liste & budget, Prix réunis avec compteurs), Découvrir ; Réglages derrière ⚙.
- Bouton **＋ Ajouter** global : scanner un tome, ajouter une série, importer.
- **Collection en mur de couvertures** (état en couleur, progression), puces d'état en
  langage courant, filtres repliés, exports dans un menu « ⤓ Exporter ».
- **Accueil épuré** : 4 chiffres clés, sorties à venir, séries presque complètes,
  derniers ajouts ; statistiques détaillées repliées.
- Fiche série : tomes et actions d'abord, infos AniList/Wikipédia ensuite.
- **Réglages en accordéon** ; anciennes adresses (`#manquants`…) conservées.

## 2.1.0 — 2026-11-28

L'addon devient la référence de la collection ; les sites sont des connecteurs.

- **＋ Ajouter une série** : catalogue connu, AniList (pré-remplissage), lien MangaCollec,
  création manuelle ; tome scanné inconnu → identification Open Library / Google Books.
- **Retirer de ma collection** (toute source, survit aux synchros, annulable) ; séries
  locales : nouveau tome, suppression.
- **Sources et connecteurs** : MangaCollec activable, **adoption** en local, import CSV /
  Excel / liste d'ISBN avec rapprochement et création, **export CSV réimportable**,
  historique des imports.
- **⇄ À reporter** : propagation assistée des changements vers les autres outils
  (MangaCollec, Nautiljon, Manga-news, configurables), regroupée par série.

## 2.0.0 — 2026-11-28

Fonctions issues de l'analyse comparative (`docs/comparatif.md`).

- **Infos de série** : note et popularité AniList, statut et nombre de tomes au Japon
  (« N à venir » en France), genres et thèmes, résumé Wikipédia FR ; correspondance
  AniList contrôlée et corrigeable.
- **Les fans aiment aussi** : recommandations de la communauté AniList agrégées sur toute
  la collection, pondérées par vos notes ; profil de lecteur.
- **Ma note et mon avis** par série.
- **Mon exemplaire** : prix payé, date, boutique, état, particularités (EO, collector,
  dédicace…), emplacement, note ; **prêts** ; **historique des prix**.
- **Mode local** : posséder / ne plus posséder, suivre une édition ou une série par son
  lien MangaCollec, fonctionnement sans profil MangaCollec.
- **Scanner ISBN** (caméra) : « Vous l'avez déjà ! », « Il vous manque », achat immédiat.
- **Liste cadeaux** publique en lecture seule, partageable par lien.
- **Sauvegardes** : base complète, données personnelles (JSON), restauration, sauvegarde
  nocturne vers un dossier (NAS) avec rétention.
- Boutiques Cultura et Decitre (liens).

## 1.3.0 — 2026-11-28

- Structure de page commune : en-tête (titre, résumé, actions), recherche intégrée à la page,
  panneau **Filtres** en listes déroulantes (éditeur, genre, type, parution, auteur, suivi)
  avec compteurs et filtres actifs retirables.
- **Fiche série** au clic : éditions en grilles de tomes, univers (extras et dérivés avec
  leurs grilles), extras à trouver.
- **Manquants groupés par série** (par défaut) avec grille, coût, épuisement et tri ; vue liste conservée.
- Accueil allégé : répartitions et classements regroupés dans deux cartes à sélecteur.
- « Éditeur inconnu » au lieu de « ? ».
- `docs/PROMPT-PRODUIT.md` : prompt produit évolutif.

## 1.2.0 — 2026-11-28

- Onglet « Budget » : budget mensuel, dépenses réelles (date d'achat), commandé, sorties du
  mois, reste, prévisionnel 6 mois, historique 12 mois.
- Plan d'achat automatique dans le budget : sorties du mois, risque d'épuisement, éditions
  presque complètes, rattrapage ; ajout en un clic à la liste.
- Badge « ⚠ épuisement » sur les tomes manquants des éditions en arrêt de commercialisation.
- Pile à lire : « lu jusqu'au tome N » par édition, nombre et valeur des tomes non lus.
- Calendrier des sorties (.ics) sur une adresse secrète révocable.
- Discord : récapitulatif budget le 1er du mois.
- États de collection : ★ collection complète (série + databooks, guides, hors-séries,
  dérivés), ✓ série complète, ↻ à jour, ◌ incomplète ; filtres avec compteurs, badges,
  bande de couleur ; extras rangés sous leur série principale avec la liste de l'univers.

## 1.1.0 — 2026-11-27

- Assistant de première installation (compte, pseudo, Discord) ; aucun secret à préparer.
- Collection regroupée par série, dépliable pour voir les éditions.
- Fiche d'édition : mangas liés avec l'état dans la collection ; idées marquées « déjà possédé ».
- Accueil : évolution des achats (jour, semaine, mois, année ; tomes ou €), cumul, journal des ajouts.
- Onglet « Prix » : recherche multi-boutiques par ISBN ou « série tome N » avec aperçu
  (BDfugue, Vinted), repli par moteur (API Brave, opérateurs `site:`/guillemets) pour les
  sites bloqués, lien « Chercher via Google », filtre regex ISBN / tome, cache 6 h.

## 1.0.0 — 2026-11-27

Première version.

- Synchronisation du profil public MangaCollec (collection, séries, auteurs) avec cache et planification nocturne.
- Tableau de bord : valeur neuf/occasion, complétion, rythme, répartitions et classements.
- Collection, manquants, planning des sorties, idées de séries, liste d'achats.
- Recherche par mots-clés et filtres `champ:valeur`, `prix>`, `tome<`.
- Exports Excel par tableau et classeur complet ; envoi par e-mail (SMTP).
- Liens boutiques et relevé de prix à la demande (JSON-LD).
- Alertes Discord : rappels de sortie, nouveaux tomes, planning.
- Connexion par mot de passe, HTTPS Caddy, interface mobile installable.

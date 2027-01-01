# Licence de ManaKura : comparaison et recommandation

Étude du 26 décembre 2026. **Aucune licence n'est appliquée** : le choix revient au propriétaire du dépôt. Ce document n'est pas un avis
juridique ; pour une exploitation commerciale ou un litige, consulter un professionnel du droit.

## Besoin

Consulter le code, l'utiliser gratuitement, le modifier et l'auto-héberger : oui pour les particuliers. Vendre ManaKura ou en faire un
service payant : seulement avec autorisation. Revendre ses propres mangas avec la gestion des doubles : oui.

## Situation actuelle

Le dépôt n'a pas de fichier de licence. Tous les droits sont donc réservés : GitHub permet de voir et de dupliquer un dépôt public
dans GitHub, pas d'utiliser, modifier ou redistribuer le code ([aide GitHub][gh-lic], [No License][nolic]). **Tant que rien n'est choisi, les
utilisateurs n'ont pas l'autorisation que vous souhaitez leur donner.**

## Les deux voies

| | AGPL-3.0 (open source à copyleft) | PolyForm Noncommercial 1.0.0 (code accessible, usage non commercial) |
| --- | --- | --- |
| Utiliser, modifier, auto-héberger chez soi | Oui | Oui |
| **Vendre ManaKura ou un service payant** | **Autorisé à tous**, à condition de fournir le code | **Interdit** sans accord séparé |
| Fork et redistribution | Oui, sous AGPL, avec les sources | Oui, usage non commercial, avec les conditions jointes |
| Service en ligne modifié | Doit proposer son code à ses utilisateurs (article 13) | Non commercial seulement ; pas d'obligation de publier le code |
| Usage interne dans une entreprise | Oui | Non, sauf accord ; associations, écoles et organismes publics autorisés |
| Dons au projet | Oui | Oui pour le titulaire ; un tiers qui en tirerait un revenu sort du cadre non commercial |
| Contributions reçues | Sous AGPL ; accord supplémentaire pour vendre aussi une licence commerciale | Accord nécessaire pour accorder une licence commerciale sur le code d'autrui |
| Futur hébergement officiel payant | Possible ; un concurrent peut faire de même | Possible pour le titulaire seul |
| Peut s'appeler « open source » | Oui | **Non** : « code source accessible », « usage non commercial » |

L'AGPL n'interdit pas le commerce ; elle oblige à partager le code ([texte][agpl], [FAQ de la FSF][gplfaq]). À l'inverse, une interdiction
d'usage commercial contredit le point 6 de la définition de l'OSI : « *The license must not restrict anyone from making use of the
program in a specific field of endeavor* » ([définition][osd]). On ne peut pas avoir les deux.

## Recommandation

**PolyForm Noncommercial 1.0.0, avec accord commercial séparé sur demande.** C'est la seule des deux voies qui réponde à votre priorité,
empêcher la vente et le service payant. Le texte est court, public, rédigé par des juristes et réutilisable tel quel ([texte][poly]).

Deux précisions à publier à côté, sans modifier le texte de la licence :

1. **Revente de ses mangas.** La licence vise l'usage personnel « sans application commerciale envisagée ». Vendre ses doubles pourrait
   prêter à discussion, d'où une permission explicite : « Gérer et revendre des mangas de sa propre collection avec ManaKura est un usage
   autorisé. »
2. **Libraires et revendeurs professionnels** : usage commercial, donc accord séparé. À confirmer par vous.

Ce que vous perdez : le mot « open source », l'accès à certains dépôts d'applications et services réservés aux projets libres, et une
partie des contributeurs. Si ces points comptent plus que l'interdiction de vendre, prenez l'AGPL-3.0.

Aucune licence ne garantit une protection absolue : elle donne un droit à faire valoir, encore faut-il constater l'abus et agir. Elle ne
retire pas non plus les droits accordés sur une version déjà publiée.

## Qui peut accorder quels droits

| Élément | Titulaire | Conséquence |
| --- | --- | --- |
| Code | Un seul auteur dans l'historique Git (Damsensei) ; commits co-signés par des outils d'IA (Claude) | Vous pouvez choisir la licence. La protection du code surtout généré par une IA est incertaine selon les pays. |
| Travail pour un employeur | À vérifier par vous | Si du code a été écrit dans le cadre de votre emploi, l'employeur peut en être titulaire. |
| Logo, bannières, icônes | Origine et conditions à confirmer | Conserver la preuve de leur création et les conditions de l'outil ou du graphiste. |
| Nom « ManaKura » | Aucun dépôt de marque trouvé dans le dépôt ; disponibilité non vérifiée | Une licence de code n'accorde pas la marque. Faire une recherche d'antériorité (INPI, EUIPO) avant tout service payant. |
| Inter, Nunito | Leurs auteurs, SIL OFL 1.1 | Textes joints dans `app/static/v4/fonts/`. Ne pas vendre les polices seules. Non couvertes par la licence de ManaKura. |
| Dessins des pouvoirs et du lexique | game-icons.net, CC BY 3.0 | Usage commercial permis si les auteurs restent cités (Paramètres › Crédits). Non couverts par la licence de ManaKura. |
| Dépendances Python | Licences MIT, BSD-3-Clause, Apache-2.0, PSF-2.0 (certifi : MPL-2.0) | Compatibles avec les deux voies. L'APK et l'image les redistribuent : joindre leurs notices. |
| Chaquopy, ZXing, AndroidX | Licences propres (voir leurs projets) | À joindre aux notices de l'APK ; à relever sur les versions réellement embarquées. |
| Fiches, dates, résumés, couvertures | MangaCollec, AniList, Wikipédia, BnF, éditeurs… | **Aucun droit à redistribuer.** Les conditions de chaque source s'appliquent, y compris pour un hébergement officiel. |

## Contributions

Avant d'accepter la première contribution extérieure, demander dans `CONTRIBUTING.md` que l'auteur certifie en avoir le droit (Developer
Certificate of Origin) **et** vous autorise à la distribuer aussi sous licence commerciale. Sans cette seconde autorisation, vous ne
pourriez plus accorder seul un accord commercial sur l'ensemble.

## Textes proposés (à activer après votre choix)

**README**

> ManaKura est un logiciel à code source accessible, gratuit pour un usage non commercial : vous pouvez l'utiliser, le modifier et
> l'héberger pour vous. Vendre ManaKura ou un service fondé dessus demande un accord écrit. Gérer et revendre les mangas de votre propre
> collection est autorisé. Licence : PolyForm Noncommercial 1.0.0 (`LICENSE`). Le nom et le logo ManaKura ne sont pas couverts.

**Écran « À propos »**

> Code source accessible, usage non commercial (PolyForm Noncommercial 1.0.0). Polices : Inter et Nunito, SIL OFL 1.1.
> Les informations et couvertures appartiennent à leurs sources.

**Fichier `LICENSE`** : texte officiel sans modification, précédé de « Required Notice: Copyright Damsensei (https://github.com/Damsensei/ManaKura) ».

**Marque**

> Un fork peut dire « fondé sur ManaKura ». Il ne reprend ni le nom ni le logo pour se présenter comme ManaKura ou comme une version
> officielle.

## À décider

1. PolyForm Noncommercial (recommandé) ou AGPL-3.0.
2. Nom du titulaire à afficher : pseudonyme ou nom civil.
3. Libraires et vendeurs professionnels : accord séparé, gratuit ou payant ?
4. Associations, écoles, médiathèques : la licence recommandée les autorise. Cela vous convient-il ?
5. Origine du logo et recherche d'antériorité sur le nom.

[osd]: https://opensource.org/osd
[agpl]: https://www.gnu.org/licenses/agpl-3.0.txt
[gplfaq]: https://www.gnu.org/licenses/gpl-faq.html#DoesTheGPLAllowMoney
[poly]: https://polyformproject.org/licenses/noncommercial/1.0.0
[gh-lic]: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository
[nolic]: https://choosealicense.com/no-permission/

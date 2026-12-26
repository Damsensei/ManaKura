"""Même tome dans une autre édition (B-41) : ne pas proposer de racheter un contenu déjà possédé.

Un tome non possédé est « couvert » quand le même numéro de la même série est possédé dans une autre
édition **de même découpage** (édition simple ↔ collector, spéciale, réédition…). Une édition qui
regroupe ou redécoupe les tomes (perfect, intégrale, 2-en-1, kanzenban…) n'a pas la même numérotation :
elle n'est rapprochée que d'une édition du même genre. Dans le doute, le tome reste proposé.

Exception voulue par l'utilisateur : un tome (ou son édition) mis dans la liste d'achats est voulu en
plus de celui déjà possédé ; il redevient un tome manquant ordinaire."""
import re
from collections import defaultdict

from .catalog import normalize

# Mots du titre d'édition (normalisé) qui annoncent un autre découpage ou un autre contenu.
_CUTS = (
    ("perfect", r"perfect|kanzenban|aizoban"),
    ("luxe", r"deluxe|luxe|prestige|ultimate|master|grand format|big|maxi|bunko|bunkoban|remastered"),
    ("regroupe", r"integrales?|omnibus|double|triple|volumes? doubles?|\d (?:en|in) \d|\d tomes en \d"),
    ("couleur", r"full color|couleurs?|colou?r"),
    ("roman", r"romans?|light novel|novel"),
    ("annexe", r"hors series?|guide ?books?|guides?|art ?books?|fan ?books?|data ?books?|anime comics|film"),
    ("lot", r"coffrets?|box ?set|packs?|starter|decouverte"),
)
_PART = re.compile(r"\b(?:saisons?|parties?|cycles?|arcs?|part|season)\b")
_SPECIAL = re.compile(r"\b(?:edition|collector|speciale?|limitee?|exclusi\w*|nouvelle|standard|simple|variant\w*)\b")
PAGES_RATIO = 1.5   # au-delà, deux tomes de même numéro n'ont pas le même contenu


def cut(title):
    """Genre de découpage d'une édition ; "" = tomes ordinaires (simple, collector, spéciale…)."""
    text = normalize(title)
    for key, words in _CUTS:
        if re.search(rf"\b(?:{words})\b", text):
            return key
    # « Saison 2 » recommence à 1 : comparable seulement à une édition de la même saison.
    return " ".join(_SPECIAL.sub(" ", text).split()) if _PART.search(text) else ""


def _full_length(cat, edition):
    """Dernier numéro d'une édition terminée dont presque tous les tomes sont connus, sinon None."""
    last = edition["last_volume_number"]
    return last if last and len(cat.volumes_by_edition.get(edition["id"], ())) >= 0.8 * last else None


def _comparable(cat, one, other):
    if one["id"] == other["id"]:
        return True
    if cut(one["title"]) != cut(other["title"]):
        return False
    lengths = _full_length(cat, one), _full_length(cat, other)
    return None in lengths or lengths[0] == lengths[1]


def _same_pages(one, other):
    pages = sorted((one["nb_pages"] or 0, other["nb_pages"] or 0))
    return not pages[0] or pages[1] <= PAGES_RATIO * pages[0]


def covered(cat, wanted):
    """{tome non possédé: tome possédé équivalent}. `wanted` : références (tomes, éditions) de la
    liste d'achats, jamais couvertes."""
    owned = defaultdict(list)
    for volume_id in cat.possessions:
        volume = cat.volumes.get(volume_id)
        edition = volume and cat.editions.get(volume["edition_id"])
        if edition and volume["number"] is not None:
            owned[edition["series_id"]].append((volume, edition))
    found, pairs = {}, {}
    for series_id, mine in owned.items():
        by_number = defaultdict(list)
        for volume, edition in mine:
            by_number[volume["number"]].append((volume, edition))
        for edition in cat.editions_by_series.get(series_id, ()):
            if edition["id"] in wanted:
                continue
            for volume in cat.volumes_by_edition.get(edition["id"], ()):
                if volume["id"] in cat.possessions or volume["id"] in wanted:
                    continue
                for other, other_edition in by_number.get(volume["number"], ()):
                    pair = (edition["id"], other_edition["id"])
                    if pair not in pairs:
                        pairs[pair] = _comparable(cat, edition, other_edition)
                    if pairs[pair] and _same_pages(volume, other):
                        found[volume["id"]] = other
                        break
    return found

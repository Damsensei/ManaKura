"""Rapprochements entre collections : ce qu'une personne a décidé pour sa vue « Toutes les collections ».

Deux questions, jamais tranchées d'office (docs/CONTRATS.md, « Rapprochements ») :
- deux séries de même titre et d'identifiants différents : la même série, ou deux séries distinctes ?
- un achat identique noté dans deux collections : compté une fois, ou deux achats réels ?

Une décision change seulement la vue réunie de cette personne : aucune collection n'est modifiée, et elle s'annule. Elle est
rangée avec son compte (`meta` de comptes.db), pas dans une collection : elle en relie plusieurs."""
import json

from . import registry

KEY = "rapprochements:"
KINDS = ("series", "depenses")
CHOICES = ("reunir", "distinct", "oublier")
MOST = 2000  # décisions gardées par personne et par sorte



def of(user_id):
    """{series: {reunir: [[id…]], distinct: […]}, depenses: …}"""
    stored = json.loads(registry.get_meta(KEY + user_id) or "{}")
    return {kind: {choice: stored.get(kind, {}).get(choice, []) for choice in ("reunir", "distinct")} for kind in KINDS}


def decide(user_id, kind, ids, choice):
    """Enregistre un choix ; il remplace celui qui portait sur les mêmes éléments. « oublier » : la question se repose."""
    if kind not in KINDS or choice not in CHOICES:
        raise ValueError("Choix inconnu.")
    wanted = sorted(set(ids))
    if len(wanted) < 2:
        raise ValueError("Il faut au moins deux éléments.")
    with registry.session():  # lire puis écrire sous le même verrou
        found = of(user_id)
        for lines in found[kind].values():
            lines[:] = [line for line in lines if line != wanted]
        if choice != "oublier":
            found[kind][choice].append(wanted)
            if len(found[kind][choice]) > MOST:
                raise ValueError("Trop de rapprochements enregistrés.")
        registry.set_meta(KEY + user_id, json.dumps(found, ensure_ascii=False))
    return found


def forget(connection, user_id):
    """Compte supprimé (app/erase.py), dans la transaction ouverte."""
    connection.execute("DELETE FROM meta WHERE key=?", (KEY + user_id,))

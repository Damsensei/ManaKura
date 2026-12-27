"""Un tome ajouté à la main dans l'édition d'une source, puis cité par cette source : un seul des deux reste.

Le tome de la source garde son identifiant (chaque lecture le réécrit) et reçoit tout ce qui était attaché au tome
local. La trace « tel tome local est devenu tel tome » reste dans `external_ids` (source « fusion ») : elle circule entre
téléphone et serveur et permet de rattacher ce qui désignerait encore l'ancien (échange tardif, sauvegarde, import annulé).

Rapprochement par ISBN, puis par numéro, dans la même édition. Au moindre doute rien n'est réuni : `doubts` le signale
sur la fiche de la série, et l'utilisateur tranche (`decide`)."""
import json
import logging
import re

from . import backup, catalog as catalog_module, db, ledger, overrides, timeutil

log = logging.getLogger("mangatrack.rejoin")
SOURCE = "fusion"
# Ce qui désigne un tome. (table, colonne, condition)
REFERENCES = (("volumes", "id", ""), ("local_possessions", "volume_id", ""), ("volume_notes", "volume_id", ""), ("reads", "volume_id", ""),
              ("copies", "volume_id", ""), ("sales", "volume_id", ""), ("loans", "volume_id", ""), ("ledger", "volume_id", ""),
              ("prices", "volume_id", ""), ("price_history", "volume_id", ""), ("notified", "volume_id", ""),
              ("todos", "ref_id", "AND kind='volume'"), ("list_items", "ref_id", "AND ref_kind='volume'"),
              ("source_decisions", "ref_id", "AND kind='volume'"), ("overrides", "entity_id", "AND entity='volume'"),
              ("external_ids", "entity_id", "AND entity='volume' AND source<>'fusion'"), ("dismissed", "ref_id", "AND kind<>'fusion'"))
NOTES = {"paid_price": "prix payé", "purchase_date": "acheté le", "shop": "boutique", "condition": "état", "special": "particularité",
         "location": "emplacement", "note": ""}


def isbn13(value):
    """Un même livre porte parfois un ISBN à 10 chiffres d'un côté, à 13 de l'autre."""
    digits = catalog_module.isbn_key(value)
    if len(digits) != 10:
        return digits
    core = "978" + digits[:9]
    return core + str(-sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(core)) % 10)


# ---- rapprochement -------------------------------------------------------------------------------
def _pairs(connection):
    """[(tome local, tomes de la source, doute)] ; doute None : un seul candidat, sans contradiction."""
    mine = [dict(r) for r in connection.execute(
        """SELECT * FROM volumes WHERE id LIKE 'local-%' AND edition_id NOT LIKE 'local-%'
             AND id NOT IN (SELECT ref_id FROM dismissed WHERE kind=?)""", (SOURCE,))]
    if not mine:
        return []
    fixes, theirs = overrides.load(connection), {}
    for edition_id in {v["edition_id"] for v in mine}:
        theirs[edition_id] = [overrides.apply(dict(r), "volume", fixes) for r in connection.execute(
            "SELECT * FROM volumes WHERE edition_id=? AND id NOT LIKE 'local-%'", (edition_id,))]
    found = [(v, *_match(connection, v, theirs[v["edition_id"]])) for v in mine]
    targets = [others[0]["id"] for _, others, doubt in found if others and not doubt]
    return [(v, others, doubt or ("plusieurs tomes ajoutés à la main lui correspondent" if targets.count(others[0]["id"]) > 1 else None))
            for v, others, doubt in found if others]


def _title(volume):
    """« Tome 4 » pour le tome 4 n'est pas un titre."""
    title = catalog_module.normalize(volume["title"] or "")
    return "" if re.fullmatch(rf"(?:tome|t|vol|volume|n°)?[ .]*0*{volume['number']}", title) else title


def _match(connection, volume, others):
    isbn = isbn13(volume["isbn"])
    same = [o for o in others if isbn and isbn13(o["isbn"]) == isbn]
    if not same:
        same = [o for o in others if o["number"] == volume["number"]]
        if volume["number"] is None:
            same = [o for o in same if not (isbn and isbn13(o["isbn"]))]  # deux ISBN différents : deux hors-séries
            return same, "tome sans numéro"
        if len(same) == 1:
            if isbn and isbn13(same[0]["isbn"]):
                return same, "même numéro, mais ISBN différents"
            if _title(volume) != _title(same[0]):  # « Coffret », « Artbook »… : même numéro, autre livre
                return same, "même numéro, mais titres différents"
    if len(same) > 1:
        return same, "plusieurs tomes de la source lui correspondent"
    if same and volume["number"] is not None and same[0]["number"] is None:
        return same, "même ISBN, mais la source ne donne pas de numéro"
    if same and all(_lent(connection, v["id"]) for v in (volume, same[0])):
        return same, "un prêt en cours est noté sur chacun"
    if same and all(_bought(connection, v["id"]) for v in (volume, same[0])):
        return same, "un achat est noté sur chacun"
    return same, None


def _bought(connection, volume_id):
    return connection.execute("SELECT 1 FROM ledger WHERE volume_id=? AND kind='achat' AND source<>'copie' LIMIT 1", (volume_id,)).fetchone()


def _lent(connection, volume_id):
    return connection.execute("SELECT 1 FROM loans WHERE volume_id=? AND copy_uid IS NULL AND returned_at IS NULL LIMIT 1", (volume_id,)).fetchone()


def doubts(connection, edition_ids):
    """Doublons possibles à trancher, pour la fiche d'une série."""
    def view(volume):
        known_day = volume["date_precision"] != "paru"  # sinon : jour de la saisie, pas une date de sortie
        return {**{k: volume[k] for k in ("id", "number", "title", "isbn")}, "release_date": volume["release_date"] if known_day else None}
    return [{**view(v), "edition_id": v["edition_id"], "why": why, "candidates": [view(o) for o in others]}
            for v, others, why in _pairs(connection) if why and v["edition_id"] in edition_ids]


def places(connection):
    """« Naruto t.4 » pour chaque doublon à trancher."""
    result = []
    for volume, _, why in _pairs(connection):
        if why:
            result.append(name(connection, volume))
    return result


def name(connection, volume):
    """« Naruto t.4 »"""
    title = connection.execute("SELECT s.title FROM editions e JOIN series s ON s.id=e.series_id WHERE e.id=?", (volume["edition_id"],)).fetchone()
    return f"{title[0] if title else '?'} " + (f"t.{volume['number']}" if volume["number"] is not None else volume["title"] or "tome sans numéro")


# ---- réunion ---------------------------------------------------------------------------------------
def known(connection):
    """{ancien tome local: tome de la source}"""
    return {r["entity_id"]: r["external_id"] for r in connection.execute(
        "SELECT entity_id, external_id FROM external_ids WHERE entity='volume' AND source=?", (SOURCE,))}


def _late(connection):
    """Tomes déjà réunis que quelque chose désigne encore."""
    return [(old, new) for old, new in known(connection).items()
            if connection.execute("SELECT 1 FROM volumes WHERE id=?", (new,)).fetchone()
            and any(connection.execute(f"SELECT 1 FROM {t} WHERE {c}=? {w} LIMIT 1", (old,)).fetchone() for t, c, w in REFERENCES)]  # noqa: S608 - noms internes


def run(once=None):
    """Réunit ce qui peut l'être sans doute, en une transaction, après une copie de la base. → tomes réunis.
    `once` : dictionnaire gardé d'un appel à l'autre par une synchronisation, qui ne copie (ou n'essaie) alors qu'une fois."""
    try:
        return _run({} if once is None else once)
    except db.Replaced:
        raise
    except Exception:  # noqa: BLE001 - un doublon de plus vaut mieux qu'une synchronisation ou une restauration perdue
        log.exception("Réunion des tomes ajoutés à la main en échec")
        return []


def _run(once):
    if once.get("copy") == "impossible":  # jamais de réunion sans copie
        return []
    with db.session() as connection:
        if not (_late(connection) or any(why is None for *_, why in _pairs(connection))):
            return []
    if "copy" not in once:
        once["copy"] = "impossible"
        backup.snapshot("pre-fusion", keep=3)
        once["copy"] = "faite"
    with db.session() as connection:  # relu : la base a pu changer pendant la copie
        pairs = {v["id"]: others[0]["id"] for v, others, why in _pairs(connection) if why is None}
        pairs.update(_late(connection))
        for old, new in pairs.items():
            _join(connection, old, new)
    log.info("%s tome(s) ajouté(s) à la main réuni(s) avec leur source", len(pairs))
    return list(pairs.values())


def decide(volume_id, into=None):
    """Réponse de l'utilisateur : même tome que `into`, ou (None) deux tomes différents."""
    with db.session() as connection:
        others = next((others for v, others, _ in _pairs(connection) if v["id"] == volume_id), None)
        if others is None:
            raise LookupError("Doublon déjà réglé.")
        if into is None:
            connection.execute("INSERT OR IGNORE INTO dismissed VALUES(?,?)", (SOURCE, volume_id))
            return {"status": "ok"}
        if into not in [o["id"] for o in others]:
            raise ValueError("Ce tome ne correspond pas.")
        if _lent(connection, volume_id) and _lent(connection, into):
            raise ValueError("Un prêt est en cours sur chacun des deux tomes, pour un seul exemplaire : enregistrez d'abord le retour de l'un des deux.")
    backup.snapshot("pre-fusion", keep=3)
    with db.session() as connection:
        _join(connection, volume_id, into)
    return {"status": "ok"}


def _join(connection, old, new):
    def one(table, volume_id):
        return connection.execute(f"SELECT * FROM {table} WHERE volume_id=?", (volume_id,)).fetchone()  # noqa: S608 - noms internes

    def move(table, column="volume_id", where=""):
        """Déplace ; ce que le tome de la source a déjà à l'identique (même clé) ne se dédouble pas."""
        connection.execute(f"UPDATE OR IGNORE {table} SET {column}=? WHERE {column}=? {where}", (new, old))  # noqa: S608
        connection.execute(f"DELETE FROM {table} WHERE {column}=? {where}", (old,))  # noqa: S608

    _volume(connection, old, new)
    a, b = one("local_possessions", old), one("local_possessions", new)
    if a and b and a["owned"] and not b["owned"]:
        connection.execute("DELETE FROM local_possessions WHERE volume_id=?", (new,))
    a, b = one("reads", old), one("reads", new)
    if a and b:
        connection.execute("UPDATE reads SET read_at=COALESCE(read_at, ?) WHERE volume_id=?", (a["read_at"], new))
    a, b = one("volume_notes", old), one("volume_notes", new)
    if a and b:
        _notes(connection, a, b)
    _todos(connection, old, new)
    connection.execute("""DELETE FROM prices WHERE volume_id=:new AND EXISTS (SELECT 1 FROM prices o WHERE o.volume_id=:old AND o.shop=prices.shop
        AND o.condition=prices.condition AND COALESCE(o.fetched_at, '') > COALESCE(prices.fetched_at, ''))""", {"new": new, "old": old})
    connection.execute("""DELETE FROM price_history WHERE volume_id=:old AND EXISTS (SELECT 1 FROM price_history h WHERE h.volume_id=:new
        AND h.shop=price_history.shop AND h.condition=price_history.condition AND h.fetched_at=price_history.fetched_at)""", {"new": new, "old": old})
    connection.execute("UPDATE OR IGNORE ledger SET source_id=? WHERE source='exemplaire' AND source_id=?", (new, old))
    connection.execute("DELETE FROM ledger WHERE source='exemplaire' AND source_id=?", (old,))  # prix repris dans la note du tome
    connection.execute("DELETE FROM dismissed WHERE kind=? AND ref_id=?", (SOURCE, old))
    for table, column, where in REFERENCES[1:]:
        move(table, column, where)
    if ledger.has_list_purchase(connection, new):  # sinon rien à refaire : les lignes gardent leur date de saisie
        ledger.sync_volume_note(connection, new)
    # Écarts entre appareils : comparés de nouveau au prochain échange, sauf une vente à vérifier.
    connection.execute("""UPDATE OR IGNORE sync_conflicts SET key=replace(key, :old, :new), mine=replace(mine, :old, :new),
        theirs=replace(theirs, :old, :new), merged=replace(merged, :old, :new) WHERE key LIKE 'a-verifier|%'""", {"new": new, "old": old})
    connection.execute("DELETE FROM sync_conflicts WHERE instr(key || COALESCE(mine, '') || COALESCE(theirs, ''), ?)", (old,))
    # Sans date : la même trace, faite sur deux appareils, doit être la même fiche.
    connection.execute("INSERT OR REPLACE INTO external_ids(entity, entity_id, source, external_id, seen_at) VALUES('volume',?,?,?,NULL)",
                       (old, SOURCE, new))


def _volume(connection, old, new):
    """Fiche du tome : la source complète les vides ; une valeur saisie ici reste, comme toute correction. Exception, la
    date de sortie : saisie en attendant la source, elle ne doit pas masquer un report annoncé ensuite."""
    mine, theirs = (connection.execute("SELECT * FROM volumes WHERE id=?", (v,)).fetchone() for v in (old, new))
    if mine is None:
        return
    fields = ["title", "isbn", "image_url", "nb_pages", "asin"] + (["release_date"] if mine["date_precision"] != "paru" else [])
    if theirs["number"] is None:  # complété, jamais corrigé : la source fait foi sur un numéro qu'elle donne
        fields.append("number")
    for field in fields:
        value = mine[field]
        if value in (None, "") or value == theirs[field]:
            continue
        if theirs[field] in (None, ""):
            connection.execute(f"UPDATE volumes SET {field}=? WHERE id=?", (value, new))  # noqa: S608 - liste ci-dessus
        elif field not in ("asin", "release_date") and not (field == "isbn" and isbn13(value) == isbn13(theirs[field])):
            _correct(connection, new, field, value)
    if mine["not_sold"] and not theirs["not_sold"]:
        _correct(connection, new, "not_sold", 1)
    connection.execute("DELETE FROM volumes WHERE id=?", (old,))


def _correct(connection, volume_id, field, value):
    connection.execute("INSERT OR IGNORE INTO overrides(entity, entity_id, field, value, updated_at) VALUES('volume',?,?,?,?)",
                       (volume_id, field, str(value), timeutil.now_iso()))


def _notes(connection, mine, theirs):
    """Deux fiches d'exemplaire : les vides se complètent, une valeur différente est gardée dans la note."""
    kept, other = {}, []
    for field, label in NOTES.items():
        a, b = mine[field], theirs[field]
        kept[field] = a if b in (None, "") else b
        if a not in (None, "") and a != kept[field]:
            other.append(f"{label} : {a}" if label else a)
    kept["note"] = "\n".join(filter(None, [kept["note"], "Autre saisie du même tome — " + " ; ".join(other) if other else None]))
    connection.execute(f"UPDATE volume_notes SET {', '.join(f'{f}=?' for f in kept)} WHERE volume_id=?",  # noqa: S608 - liste fixe
                       [v if v != "" else None for v in kept.values()] + [theirs["volume_id"]])


def _todos(connection, old, new):
    """Un seul article par tome dans la liste d'achats : un simple souhait s'efface devant une commande ou un achat.
    Deux achats réels restent deux dépenses ; le second n'est plus rattaché au tome dans la liste, mais il l'est au registre."""
    rows = {r["ref_id"]: r for r in connection.execute("SELECT id, ref_id, status FROM todos WHERE kind='volume' AND ref_id IN (?,?)", (old, new))}
    if len(rows) < 2:
        return
    if rows[old]["status"] == "a_acheter":
        connection.execute("DELETE FROM todos WHERE id=?", (rows[old]["id"],))
    elif rows[new]["status"] == "a_acheter":
        connection.execute("DELETE FROM todos WHERE id=?", (rows[new]["id"],))
    else:
        connection.execute("UPDATE todos SET ref_id=NULL WHERE id=?", (rows[old]["id"],))


def journal(connection, changes):
    """Journal d'un import dont des tomes ont été réunis depuis : ce que l'import a écrit se trouve sur le tome de la source."""
    moved = {old: new for old, new in known(connection).items() if json.dumps([old]) in changes.get("volumes", {})}
    if not moved:
        return changes
    for old, new in moved.items():  # valeurs venues du fichier, devenues des corrections
        _, row = changes["volumes"][json.dumps([old])]
        connection.executemany("DELETE FROM overrides WHERE entity='volume' AND entity_id=? AND field=? AND value=?",
                               [(new, field, str(value)) for field, value in (row or {}).items()])
    changes = {**changes, "volumes": {k: v for k, v in changes["volumes"].items() if json.loads(k)[0] not in moved}}
    text = json.dumps(changes, ensure_ascii=False)
    for old, new in moved.items():
        text = text.replace(old, new)
    return json.loads(text)

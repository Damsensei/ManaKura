"""Suppression d'un tome ajouté à la main (fiche, série créée ici, fichier importé), avec tout ce qui lui est attaché.

Un tome venu d'une source ne se supprime pas : elle le citerait de nouveau. Rien n'est effacé sans la liste de ce qui sera
perdu ; un exemplaire vendu ou prêté bloque. Les lignes effacées restent un moment en mémoire pour « Annuler »."""
import hashlib
import json
import secrets

from . import covers, db, library, reading, rejoin

KEPT = 5
_removed = db.PerCollection()  # jeton → lignes effacées


def _rows(connection, volume_id):
    """{table: lignes} de tout ce qui désigne ce tome."""
    found = {}
    for table, column, where in rejoin.REFERENCES:
        rows = [dict(r) for r in connection.execute(f"SELECT * FROM {table} WHERE {column}=? {where}", (volume_id,))]  # noqa: S608 - noms internes
        if rows:
            found[table] = rows
    if "volumes" not in found:
        raise LookupError("Tome inconnu.")
    return found


def _check(rows):
    return hashlib.sha256(json.dumps({t: r for t, r in rows.items() if t not in ("prices", "price_history", "notified")},
                                     sort_keys=True).encode()).hexdigest()[:16]


def _euros(amount):
    return f"{amount:.2f} €".replace(".", ",")


def _count(number, one, many):
    return f"{number} {one if number == 1 else many}"


def _refusal(connection, rows):
    if not library.is_local(rows["volumes"][0]["id"]):
        return "Ce tome vient d'une source connectée : il ne se supprime pas. « Retirer de la collection » suffit s'il n'est pas à vous."
    if any(not s["cancelled_at"] for s in rows.get("sales", ())) or any(c["status"] == "vendu" for c in rows.get("copies", ())):
        return "Un exemplaire de ce tome a été vendu : annulez d'abord la vente (Collection › À vendre › Vendus)."
    lent = next((loan["borrower"] for loan in rows.get("loans", ()) if not loan["returned_at"]), None)
    return f"Ce tome est prêté à {lent} : enregistrez d'abord son retour." if lent else None


def _lost(connection, rows):
    """Ce que l'utilisateur perd, en clair. Les relevés de prix, qui se refont, ne sont pas cités."""
    lost = []
    if any(r["owned"] for r in rows.get("local_possessions", ())):
        lost.append("votre possession")
    if rows.get("copies"):
        lost.append(_count(len(rows["copies"]), "exemplaire en plus", "exemplaires en plus"))
    if rows.get("ledger"):
        total = _euros(sum(line["amount"] for line in rows["ledger"]))
        lost.append(f"{_count(len(rows['ledger']), 'ligne', 'lignes')} de dépenses ({total}), retirée{'s' if len(rows['ledger']) > 1 else ''} du budget et des statistiques")
    ordered = [t for t in rows.get("todos", ()) if t["status"] in ("commande", "precommande")]
    if ordered:
        lost.append("sa commande en cours")
    if len(rows.get("todos", ())) > len(ordered):
        lost.append("sa place dans la liste d'achats")
    if rows.get("reads"):
        lost.append("sa lecture")
    if any(note[k] not in (None, "") for note in rows.get("volume_notes", ()) for k in rejoin.NOTES if k != "paid_price"):
        lost.append("votre fiche d'exemplaire (état, emplacement, note…)")
    if rows.get("loans"):
        lost.append(_count(len(rows["loans"]), "prêt passé", "prêts passés"))
    if rows.get("list_items"):
        ids = [item["list_id"] for item in rows["list_items"]]
        names = [r[0] for r in connection.execute(f"SELECT name FROM lists WHERE id IN ({','.join('?' * len(ids))})", ids)]  # noqa: S608
        lost.append("sa présence dans " + ", ".join(f"« {n} »" for n in names))
    if str(rows["volumes"][0]["image_url"] or "").startswith(covers.PREFIX):
        lost.append("la couverture que vous aviez choisie")
    return lost


def preview(volume_id):
    with db.session() as connection:
        rows = _rows(connection, volume_id)
        return {"refused": _refusal(connection, rows), "lost": _lost(connection, rows), "check": _check(rows)}


def remove(volume_id, check):
    """`check` : état montré avant de confirmer ; s'il a changé, la liste de ce qui sera perdu n'est plus la bonne."""
    with db.session() as connection:
        rows = _rows(connection, volume_id)
        refused = _refusal(connection, rows)
        if refused:
            raise ValueError(refused)
        if check != _check(rows):
            raise ValueError("Ce tome a changé entre-temps : relisez ce qui sera supprimé, puis confirmez.")
        volume = rows["volumes"][0]
        edition = connection.execute("SELECT * FROM editions WHERE id=?", (volume["edition_id"],)).fetchone()
        for table, column, where in rejoin.REFERENCES:
            connection.execute(f"DELETE FROM {table} WHERE {column}=? {where}", (volume_id,))  # noqa: S608 - noms internes
        connection.execute("DELETE FROM dismissed WHERE ref_id=?", (volume_id,))
        counts = _recount(connection, edition, volume["number"])
        reading._sync_upto(connection, volume["edition_id"])
        if any(r["owned"] for r in rows.get("local_possessions", ())):
            library._unrecord(connection, "possede", edition["series_id"], f"t.{volume['number']}")
        name = str(volume["image_url"] or "").removeprefix(covers.PREFIX)
        picture = covers.path_of(name)
        content = picture.read_bytes() if picture else None
    covers.discard(volume["image_url"])
    token = secrets.token_hex(16)
    _removed[token] = {"rows": rows, "counts": counts, "cover": (name, content) if content else None}
    for old in list(_removed)[:-KEPT]:
        del _removed[old]
    return {"undo": token, "number": volume["number"]}


def _recount(connection, edition, number):
    """Un numéro saisi par erreur (44 pour 4) avait porté le total de l'édition à 44. → valeurs changées {colonne: (avant, après)}"""
    if number is None:
        return {}
    last = connection.execute("SELECT MAX(number) FROM volumes WHERE edition_id=?", (edition["id"],)).fetchone()[0] or 0
    changed = {c: (number, last) for c in ("volumes_count", "last_volume_number") if edition[c] == number and last < number}
    for column in changed:
        connection.execute(f"UPDATE editions SET {column}=? WHERE id=?", (last, edition["id"]))  # noqa: S608 - deux colonnes fixes
    return changed


def undo(token):
    if token not in _removed:
        raise LookupError("Cette suppression ne peut plus être annulée.")
    kept = _removed[token]
    rows, volume = kept["rows"], kept["rows"]["volumes"][0]
    with db.session() as connection:
        if not connection.execute("SELECT 1 FROM editions WHERE id=?", (volume["edition_id"],)).fetchone():
            raise ValueError("L'édition de ce tome n'existe plus.")
        if connection.execute("SELECT 1 FROM volumes WHERE id=? OR (edition_id=? AND number=? AND id LIKE 'local-%')",
                              (volume["id"], volume["edition_id"], volume["number"])).fetchone():
            raise ValueError("Ce tome a déjà été ajouté de nouveau.")
        for table, lines in rows.items():
            for line in lines:
                if table == "list_items" and not connection.execute("SELECT 1 FROM lists WHERE id=?", (line["list_id"],)).fetchone():
                    continue  # liste supprimée depuis
                connection.execute(f"INSERT INTO {table}({','.join(line)}) VALUES({','.join('?' * len(line))})", tuple(line.values()))  # noqa: S608
        for column, (before, after) in kept["counts"].items():
            connection.execute(f"UPDATE editions SET {column}=? WHERE id=? AND {column}=?", (before, volume["edition_id"], after))  # noqa: S608
        reading._sync_upto(connection, volume["edition_id"])
        series_id = connection.execute("SELECT series_id FROM editions WHERE id=?", (volume["edition_id"],)).fetchone()[0]
    if kept["cover"]:
        covers.receive(*kept["cover"])
    del _removed[token]
    if any(r["owned"] for r in rows.get("local_possessions", ())):
        library.record("possede", series_id, f"t.{volume['number']}")
    rejoin.run()  # la source a pu citer ce tome entre-temps
    return {"status": "ok"}


def journal(connection, changes):
    """Journal d'un import dont des tomes ont été supprimés depuis : ce qui est déjà parti avec eux n'est plus à retirer."""
    def mentions(row):
        return {row.get(k) for k in ("volume_id", "ref_id", "entity_id") if row} | ({row.get("id")} if row and "edition_id" in row else set())
    alive = {r[0] for r in connection.execute("SELECT id FROM volumes WHERE id LIKE 'local-%'")}
    volumes = {json.loads(k)[0]: before or after for k, (before, after) in changes.get("volumes", {}).items()}
    gone = {v for v in volumes if library.is_local(v) and v not in alive}
    if not gone:
        return changes
    editions = {volumes[v]["edition_id"] for v in gone}
    result = {t: {k: pair for k, pair in rows.items() if not (mentions(pair[1] or pair[0]) & gone)} for t, rows in changes.items()}
    for key, pair in result.get("editions", {}).items():
        now = connection.execute("SELECT * FROM editions WHERE id=?", (json.loads(key)[0],)).fetchone()
        if now and pair[1] and now["id"] in editions:  # total de l'édition recalculé par la suppression (_recount)
            pair[1].update(volumes_count=now["volumes_count"], last_volume_number=now["last_volume_number"])
    return result

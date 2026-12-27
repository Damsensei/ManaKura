"""Vente des exemplaires en double : mise en vente, vente, annulation (tables `copies` et `sales`, v22).

Seuls les exemplaires « en plus » se vendent : le premier exemplaire d'un tome (volume_notes) n'est pas dans
`copies`, il ne peut donc jamais sortir du stock par une vente. Un exemplaire en vente reste en stock.

`sales` fait foi : une vente non annulée = l'exemplaire est vendu, et une seule est possible (index unique).
`copies.status`, `sold_price`, `sold_at` et la ligne « revente » du registre s'en déduisent (`settle`), après
une vente, une annulation ou un échange entre deux appareils.

Une demande est acceptée ou refusée en entier. Rejouée avec le même `request_id`, elle ne refait rien ; avec un autre
contenu, elle est refusée.

Une vente reste valable, comptée et annulable même si son exemplaire a été supprimé sur un autre appareil : elle est
alors signalée « à vérifier »."""
import secrets
from collections import defaultdict

from . import catalog as catalog_module, db, ledger, timeutil

IN_STOCK = ("possede", "a_vendre")
IN_STOCK_SQL = "status IN ('possede','a_vendre')"


class Conflict(ValueError):
    """Demande refusée ; `conflicts` = [{copy, reason}], rien n'a été écrit."""

    def __init__(self, message, conflicts=()):
        super().__init__(message)
        self.conflicts = list(conflicts)


def active(connection, copy_uid):
    return connection.execute("SELECT * FROM sales WHERE copy_uid=? AND cancelled_at IS NULL", (copy_uid,)).fetchone()


def borrower(connection, copy_uid):
    row = connection.execute("SELECT borrower FROM loans WHERE copy_uid=? AND returned_at IS NULL", (copy_uid,)).fetchone()
    return row[0] if row else None


def stock(connection, volume_ids):
    """{tome: exemplaires en stock}, premier exemplaire compris."""
    owned = catalog_module.Catalog(connection).possessions
    extra = {r[0]: r[1] for r in connection.execute(f"SELECT volume_id, COUNT(*) FROM copies WHERE {IN_STOCK_SQL} GROUP BY volume_id")}  # noqa: S608
    return {v: (v in owned) + extra.get(v, 0) for v in volume_ids}


def _checked(connection, uids, listing):
    """Exemplaires demandés, ou `Conflict` si l'un d'eux ne peut pas être vendu (ou mis en vente)."""
    found, conflicts, by_volume = {}, [], defaultdict(list)
    for uid in uids:
        copy = connection.execute("SELECT * FROM copies WHERE uid=?", (uid,)).fetchone()
        lent = borrower(connection, uid)
        if copy is None:
            conflicts.append({"copy": uid, "reason": "Exemplaire introuvable dans cette collection, ou seul exemplaire du tome."})
        elif copy["status"] == "vendu":
            conflicts.append({"copy": uid, "reason": "Exemplaire déjà vendu."})
        elif lent:
            conflicts.append({"copy": uid, "reason": f"Exemplaire prêté à {lent} : à vendre après son retour."})
        else:
            found[uid] = copy
            by_volume[copy["volume_id"]].append(uid)
    # Un tome doit toujours garder un exemplaire : cas d'un tome décoché dont il reste des exemplaires en plus.
    left = stock(connection, by_volume)
    for volume_id, chosen in by_volume.items():
        gone = set(chosen)
        if listing:
            gone |= {r[0] for r in connection.execute("SELECT uid FROM copies WHERE volume_id=? AND status='a_vendre'", (volume_id,))}
        if left[volume_id] - len(gone) < 1:
            conflicts += [{"copy": uid, "reason": "Dernier exemplaire en stock : seuls les doubles se vendent."} for uid in chosen]
    if conflicts:
        raise Conflict(conflicts[0]["reason"] if len(conflicts) == 1 else f"{len(conflicts)} exemplaires ne peuvent pas être vendus.", conflicts)
    return found


def settle(connection, copy_uid):
    """Accorde l'exemplaire et le registre avec la vente."""
    copy = connection.execute("SELECT id, status FROM copies WHERE uid=?", (copy_uid,)).fetchone()
    if copy is None:
        ledger.sync_sale(connection, copy_uid)
        return
    sale = active(connection, copy_uid)
    if sale:
        connection.execute("UPDATE copies SET status='vendu', sold_price=?, sold_at=? WHERE id=?", (sale["price"], sale["sold_at"], copy["id"]))
    elif copy["status"] == "vendu":
        last = connection.execute("SELECT previous_status FROM sales WHERE copy_uid=? ORDER BY cancelled_at DESC LIMIT 1", (copy_uid,)).fetchone()
        if last:
            connection.execute("UPDATE copies SET status=?, sold_price=NULL, sold_at=NULL WHERE id=?",
                               (last[0] if last[0] in IN_STOCK else "possede", copy["id"]))
    else:  # annulation reçue d'un autre appareil : le statut est déjà juste
        connection.execute("UPDATE copies SET sold_price=NULL, sold_at=NULL WHERE id=?", (copy["id"],))
    ledger.sync_copy(connection, copy["id"])


# ---- mise en vente ---------------------------------------------------------------------------
def announce(connection, uids, asking_price=None, channel=None):
    uids = list(dict.fromkeys(uids))
    _checked(connection, uids, listing=True)
    connection.executemany("UPDATE copies SET status='a_vendre', asking_price=?, channel=? WHERE uid=?",
                           [(asking_price, channel, uid) for uid in uids])
    return {"listed": len(uids)}


def withdraw(connection, uids):
    """« Retirer de la liste » : l'exemplaire reste en stock. Sans effet s'il n'était pas en vente."""
    count = 0
    for uid in dict.fromkeys(uids):
        count += connection.execute("UPDATE copies SET status='possede', asking_price=NULL, channel=NULL WHERE uid=? AND status='a_vendre'",
                                    (uid,)).rowcount
    return {"withdrawn": count}


# ---- vente -------------------------------------------------------------------------------------
def _answer(rows):
    return {"sales": [{"uid": r["uid"], "copy": r["copy_uid"], "volume_id": r["volume_id"], "price": r["price"], "fees": r["fees"],
                       "channel": r["channel"], "sold_at": r["sold_at"], "cancelled_at": r["cancelled_at"]} for r in rows]}


def _done(connection, request_id):
    return connection.execute("SELECT * FROM sales WHERE request_id=? ORDER BY rowid", (request_id,)).fetchall()


def _same(row, item):
    """La vente enregistrée correspond-elle à la demande ? Date et canal absents de la demande : choisis ici, donc admis."""
    price = item.get("price")
    return ((row["price"] is None) == (price is None) and abs((row["price"] or 0) - (price or 0)) < 0.005
            and abs((row["fees"] or 0) - (item.get("fees") or 0)) < 0.005
            and all(not item.get(name) or item[name] == row[name] for name in ("sold_at", "channel")))


def sell(connection, request_id, items):
    """`items` = [{copy, price, sold_at, fees, channel}]. Prix inconnu : laissé vide."""
    uids = [item["copy"] for item in items]
    if len(set(uids)) != len(uids):
        raise Conflict("Le même exemplaire figure deux fois dans la demande.")
    done = _done(connection, request_id)
    if done:
        if {r["copy_uid"] for r in done} != set(uids):
            raise Conflict("Cette demande a déjà servi pour d'autres exemplaires.")
        asked = {item["copy"]: item for item in items}
        if not all(_same(r, asked[r["copy_uid"]]) for r in done):
            raise Conflict("Cette vente est déjà enregistrée avec un autre prix, d'autres frais, une autre date ou un autre canal. "
                           "Rien n'a été modifié : vérifiez-la dans « Vendus ».")
        return _answer(done)
    copies = _checked(connection, uids, listing=False)
    now = timeutil.now_iso()
    for item in items:
        copy = copies[item["copy"]]
        connection.execute(
            """INSERT INTO sales(uid, copy_uid, volume_id, price, fees, channel, sold_at, request_id, created_at, previous_status)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (secrets.token_hex(16), copy["uid"], copy["volume_id"], item.get("price"), item.get("fees") or 0,
             item.get("channel") or copy["channel"], item.get("sold_at") or timeutil.today(), request_id, now, copy["status"]))
        settle(connection, copy["uid"])
    return _answer(_done(connection, request_id))


def cancel(connection, uid):
    """Annule une vente : le même exemplaire revient dans son état précédent, sa recette et ses frais quittent le
    registre. Exemplaire supprimé entre-temps : la vente s'annule quand même, rien ne revient en stock."""
    sale = connection.execute("SELECT * FROM sales WHERE uid=?", (uid,)).fetchone()
    if sale is None:
        raise LookupError("Vente introuvable.")
    if not sale["cancelled_at"]:
        connection.execute("UPDATE sales SET cancelled_at=? WHERE uid=?", (timeutil.now_iso(), uid))
        settle(connection, sale["copy_uid"])
    return {"copy": sale["copy_uid"], "volume_id": sale["volume_id"], "stock": stock(connection, [sale["volume_id"]])[sale["volume_id"]]}


def modify(connection, uid, values, seen):
    """Corrige une vente valable. `values` et `seen` = {price, fees, sold_at, channel} : ce qui est demandé, et ce qui était
    affiché. Si la vente a changé depuis, rien n'est écrit ; la même demande renvoyée est acceptée sans effet."""
    sale = connection.execute("SELECT * FROM sales WHERE uid=?", (uid,)).fetchone()
    if sale is None:
        raise LookupError("Vente introuvable.")
    if sale["cancelled_at"]:
        raise Conflict("Cette vente a été annulée : il n'y a plus rien à modifier.")
    if sale["sold_at"] and not values["sold_at"]:
        raise Conflict("Indiquez la date de la vente.")

    now = _details(sale)
    if _details(values) != now:
        if _details(seen) != now:
            raise Conflict("Cette vente vient d'être modifiée ailleurs. Rien n'a été enregistré : fermez cette fenêtre pour voir ses valeurs actuelles.")
        connection.execute("UPDATE sales SET price=?, fees=?, sold_at=?, channel=? WHERE uid=?",
                           (*_details(values), uid))
        settle(connection, sale["copy_uid"])
    return _answer(connection.execute("SELECT * FROM sales WHERE uid=?", (uid,)).fetchall())


def _details(sale):
    """(prix, frais, date, canal) comparables, au centime. Prix inconnu : None, jamais zéro."""
    return None if sale["price"] is None else _money(sale["price"]), _money(sale["fees"]), sale["sold_at"] or None, sale["channel"] or None


def amend(connection, copy_uid, changes):
    """Prix ou date corrigés depuis la fiche de l'exemplaire (ancienne route)."""
    for name, column in (("sold_price", "price"), ("sold_at", "sold_at")):
        if name in changes:
            connection.execute(f"UPDATE sales SET {column}=? WHERE copy_uid=? AND cancelled_at IS NULL", (changes[name], copy_uid))  # noqa: S608
    settle(connection, copy_uid)


# ---- lecture -------------------------------------------------------------------------------------
def _money(value):
    return round(float(value or 0), 2)


def overview(connection):
    data = catalog_module.Catalog(connection)

    def place(volume_id):
        volume = data.volumes.get(volume_id) or {}
        edition = data.editions.get(volume.get("edition_id")) or {}
        series = data.series.get(edition.get("series_id")) or {}
        return {"volume_id": volume_id, "series_id": edition.get("series_id"), "series": series.get("title") or "Tome retiré du catalogue",
                "edition": edition.get("title"), "number": volume.get("number"), "isbn": volume.get("isbn")}

    lent = {r["copy_uid"]: r["borrower"] for r in connection.execute("SELECT copy_uid, borrower FROM loans WHERE returned_at IS NULL AND copy_uid IS NOT NULL")}
    rows = connection.execute("SELECT * FROM copies ORDER BY volume_id, id").fetchall()
    counts = defaultdict(int)
    for row in rows:
        counts[row["volume_id"]] += row["status"] in IN_STOCK
    for volume_id in counts:
        counts[volume_id] += volume_id in data.possessions
    copies = []
    for row in rows:
        if row["status"] not in IN_STOCK:
            continue
        reason = (f"Prêté à {lent[row['uid']]}" if row["uid"] in lent
                  else "Dernier exemplaire en stock" if counts[row["volume_id"]] < 2 else None)
        copies.append({**place(row["volume_id"]), "uid": row["uid"], "id": row["id"], "status": row["status"], "condition": row["condition"],
                       "location": row["location"], "special": row["special"], "note": row["note"], "paid_price": row["paid_price"],
                       "purchase_date": row["purchase_date"], "asking_price": row["asking_price"], "channel": row["channel"],
                       "stock": counts[row["volume_id"]], "blocked": reason})
    known = {row["uid"] for row in rows}

    def check(sale):
        if sale["cancelled_at"]:
            return None
        if sale["copy_uid"] not in known:
            return "Exemplaire supprimé depuis la vente : à vérifier."
        borrowed = lent.get(sale["copy_uid"])
        return f"Noté prêté à {borrowed} sur un autre appareil : à vérifier." if borrowed else None
    sales = [{**place(r["volume_id"]), "uid": r["uid"], "copy": r["copy_uid"], "price": r["price"], "fees": r["fees"], "channel": r["channel"],
              "net": None if r["price"] is None else _money(r["price"] - (r["fees"] or 0)), "sold_at": r["sold_at"], "cancelled_at": r["cancelled_at"],
              "copy_exists": r["copy_uid"] in known, "lent": None if r["cancelled_at"] else lent.get(r["copy_uid"]), "check": check(r)}
             for r in connection.execute("SELECT * FROM sales ORDER BY COALESCE(sold_at, created_at) DESC, created_at DESC, uid")]
    valid = [s for s in sales if not s["cancelled_at"]]
    listed = [c for c in copies if c["status"] == "a_vendre"]
    unknown = [s for s in valid if s["price"] is None]
    # Même compte que le registre : les frais d'une vente au prix inconnu sont dépensés. Aucun prix connu : recette inconnue, pas zéro.
    lost = _money(sum(s["fees"] or 0 for s in unknown))
    silent = len(unknown) == len(valid) > 0
    copies.sort(key=lambda c: (c["series"].casefold(), c["edition"] or "", c["number"] or 0))
    return {"copies": copies, "sales": sales, "summary": {
        "doubles": len(copies), "listed": len(listed), "asking": _money(sum(c["asking_price"] or 0 for c in listed)),
        "sold": len(valid), "revenue": None if silent else _money(sum(s["price"] or 0 for s in valid)), "fees": _money(sum(s["fees"] or 0 for s in valid)),
        "net": None if silent and not lost else _money(sum(s["net"] or 0 for s in valid) - lost), "unknown_price": len(unknown),
        "to_check": sum(1 for s in valid if s["check"])}}


def with_session(function, *args):
    """Une demande = une transaction : au premier refus, rien n'est écrit."""
    with db.session() as connection:
        return function(connection, *args)

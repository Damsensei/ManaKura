"""Importer / exporter une collection : analyse d'un fichier, aperçu, confirmation, annulation.

Le fichier analysé reste en mémoire, attaché à la collection où il a été ouvert : confirmer après avoir changé
de collection est refusé, il ne peut pas être écrit ailleurs."""
import hashlib
import json
import re
import secrets
import time

from . import backup, catalog as catalog_module, db, library, timeutil, transfer_apply, transfer_csv as fmt

KEEP_PENDING, PENDING_SECONDS = 8, 3600
KEEP_JOURNALS = 5
PROFILES = "transfer_profiles"
_pending = {}

# Champs proposés par l'assistant de correspondance, et en-têtes reconnus d'office.
FIELDS = {
    "series": ("Série", ("serie", "series", "nom de la serie", "manga", "nom", "titre de la serie")),
    "number": ("Tome (numéro)", ("tome", "numero", "volume", "vol", "n", "number", "num")),
    "title": ("Titre du tome", ("titre", "title", "titre de l album", "titre du tome")),
    "isbn": ("ISBN ou EAN", ("isbn", "ean", "isbn13", "isbn ean", "ean13", "ean isbn", "code barre", "code barres")),
    "edition": ("Édition", ("edition", "collection editeur")),
    "publisher": ("Éditeur", ("editeur", "publisher")),
    "type": ("Type", ("type", "categorie")),
    "creators": ("Auteurs", ("auteur", "auteurs", "author", "authors", "createurs", "scenariste")),
    "released": ("Date de sortie", ("date de sortie", "date de parution", "parution", "sortie", "release date")),
    "owned": ("Possédé (oui / non)", ("possede", "owned", "statut", "status", "etat collection")),
    "quantity": ("Nombre d'exemplaires", ("quantite", "exemplaires", "nombre d exemplaires", "quantity", "qte")),
    "added": ("Ajouté le", ("ajoute le", "date d ajout", "added", "acquired at")),
    "read": ("Lu (oui / non)", ("lu", "read")),
    "read_at": ("Date de lecture", ("date de lecture", "lu le", "read at")),
    "paid": ("Prix payé", ("prix paye", "paid", "prix d achat", "paid price")),
    "bought": ("Date d'achat", ("date d achat", "achete le", "purchase date")),
    "currency": ("Devise", ("devise", "currency", "monnaie")),
    "shop": ("Boutique", ("boutique", "shop", "lieu d achat", "magasin")),
    "condition": ("État", ("etat", "condition")),
    "special": ("Particularités", ("particularites", "special")),
    "location": ("Emplacement", ("emplacement", "rangement", "location")),
    "borrower": ("Prêté à", ("prete a", "emprunteur", "pret", "borrower")),
    "lent": ("Prêté le", ("prete le", "date de pret")),
    "note": ("Note", ("note", "notes", "commentaire", "commentaires", "remarque")),
}
_TITLE_NUMBER = re.compile(r"(.+?)[\s,:–-]+(?:tome|t|vol|volume)\.?\s*0*(\d{1,4})\b.*", re.I)


class Expired(LookupError):
    """Analyse oubliée (redémarrage, délai) : le fichier est à rouvrir."""


class Conflict(Exception):
    """Confirmation impossible en l'état ; `preview` porte l'aperçu à jour s'il y en a un."""

    def __init__(self, message, preview=None):
        super().__init__(message)
        self.preview = preview


# ---- correspondance de colonnes ---------------------------------------------------------------
def suggest(headers):
    """{en-tête: champ ou ""} ; un champ n'est proposé qu'une fois."""
    mapping, used = {}, set()
    for header in headers:
        key = catalog_module.normalize(header)
        field = next((f for f, (_, aliases) in FIELDS.items() if key in aliases and f not in used), "")
        mapping[header] = field
        used.add(field)
    if "series" not in used:  # « Titre » seul : c'est la série
        header = next((h for h, f in mapping.items() if f == "title"), None)
        if header:
            mapping[header] = "series"
    return mapping


def check_mapping(headers, mapping):
    clean = {h: mapping.get(h) or "" for h in headers}
    fields = [f for f in clean.values() if f]
    if any(f not in FIELDS for f in fields):
        raise ValueError("Champ de destination inconnu.")
    if len(fields) != len(set(fields)):
        raise ValueError("Un même champ est choisi pour deux colonnes.")
    if "series" not in fields and "isbn" not in fields:
        raise ValueError("Indiquez au moins la colonne de la série ou celle de l'ISBN.")
    return clean


def mapped_rows(headers, rows, mapping, options, boxes):
    """Tableau d'un autre logiciel -> lignes de notre format (tome, exemplaire, prêt, coffret)."""
    columns = [(index, mapping[h]) for index, h in enumerate(headers) if mapping.get(h)]
    result = []
    for line, cells in rows:
        # Champ vide = information absente, comme si la colonne n'existait pas ; sauf l'édition, où vide = simple.
        row = {field: fmt.unprotect(str(cells[i])).strip() for i, field in columns if i < len(cells)}
        row = {k: v for k, v in row.items() if v or k == "edition"}
        row["_line"] = line
        if row.get("series") and not row.get("number"):
            found = _TITLE_NUMBER.fullmatch(row["series"])
            if found:
                row["series"], row["number"] = found[1], found[2]
        if "owned" not in row:
            row["owned"] = "oui" if options.get("default_owned", True) else "non"
        owned = catalog_module.normalize(row["owned"]) not in transfer_apply._NOT_OWNED
        if row.get("quantity") in ("0", "0.0"):
            owned, row["owned"] = False, "non"
        if catalog_module.isbn_key(row.get("isbn")) in boxes:
            result.append({**row, "level": "coffret"})
            continue
        result.append({**row, "level": "tome"})
        if owned:
            result.append({**row, "level": "exemplaire"})
        if row.get("borrower"):
            result.append({**row, "level": "pret"})
    return result


def profiles(connection):
    return json.loads(db.get_meta(connection, PROFILES) or "{}")


def save_profile(name, headers, mapping, options):
    name = (name or "").strip()[:60]
    if not name:
        raise ValueError("Donnez un nom à ce modèle.")
    mapping = check_mapping(headers, mapping)
    with db.session() as connection:
        known = profiles(connection)
        if name not in known and len(known) >= 30:
            raise ValueError("30 modèles au maximum : supprimez-en un.")
        known[name] = {"headers": headers, "mapping": mapping, "options": _options(options)}
        db.set_meta(connection, PROFILES, json.dumps(known, ensure_ascii=False))
    return {"name": name}


def delete_profile(name):
    with db.session() as connection:
        known = profiles(connection)
        if known.pop(name, None) is None:
            raise LookupError("Modèle inconnu.")
        db.set_meta(connection, PROFILES, json.dumps(known, ensure_ascii=False))


def _options(options):
    return {k: bool((options or {}).get(k, default)) for k, default in transfer_apply.OPTIONS.items()}


# ---- analyse ----------------------------------------------------------------------------------
def open_file(content, name):
    headers, rows, warnings = fmt.read(content)
    pending = {"collection": db.COLLECTION.get(), "name": (name or "fichier")[:80], "headers": headers, "at": time.monotonic(),
               "warnings": warnings, "mapping": None, "options": dict(transfer_apply.OPTIONS), "choices": {}, "digest": None}
    if fmt.is_ours(headers):
        parsed, errors, unknown, complete = fmt.parse(headers, rows)
        pending.update(format="mangatrack", parsed=parsed, errors=errors, unknown=unknown, complete=complete, rows=rows[:5])
    else:
        with db.session() as connection:
            saved = next(((n, p) for n, p in profiles(connection).items() if p["headers"] == headers), None)
        pending.update(format="tableau", rows=rows, errors=[], unknown=[], complete=True, profile=saved[0] if saved else None,
                       mapping=saved[1]["mapping"] if saved else suggest(headers))
        if saved:
            pending["options"] = _options(saved[1]["options"])
    _purge()
    token = secrets.token_urlsafe(16)
    _pending[token] = pending
    return {"token": token, "name": pending["name"], "format": pending["format"], "headers": headers, "rows": len(rows),
            "sample": [cells[:len(headers)] for _, cells in rows[:5]], "mapping": pending["mapping"], "profile": pending.get("profile"),
            "options": pending["options"], "warnings": warnings, "complete": pending["complete"]}


def _purge():
    limit = time.monotonic() - PENDING_SECONDS
    for token in [t for t, p in _pending.items() if p["at"] < limit]:
        _pending.pop(token, None)
    while len(_pending) >= KEEP_PENDING:
        _pending.pop(min(_pending, key=lambda t: _pending[t]["at"]), None)


def _get(token):
    pending = _pending.get(token)
    if pending is None or pending["at"] < time.monotonic() - PENDING_SECONDS:
        raise Expired("Cette analyse a expiré : choisissez de nouveau le fichier.")
    if pending["collection"] != db.COLLECTION.get():
        raise Conflict("Ce fichier a été analysé pour une autre collection. Revenez à celle-ci, ou analysez-le de nouveau ici.")
    return pending


def cancel(token):
    if token in _pending:
        _get(token)
        del _pending[token]


def _run(connection, pending):
    """Applique le fichier dans la transaction ouverte et rend le rapport."""
    if pending["format"] == "mangatrack":
        rows, own = pending["parsed"], True
    else:
        boxes = {catalog_module.isbn_key(r["isbn"]) for r in connection.execute("SELECT isbn FROM boxes WHERE isbn IS NOT NULL")} - {""}
        rows, own = mapped_rows(pending["headers"], pending["rows"], pending["mapping"], pending["options"], boxes), False
    engine = transfer_apply.Import(connection, rows, pending["options"], pending["choices"], own)
    engine.errors += pending["errors"]
    report = engine.run()
    ignored = pending["unknown"] if own else [h for h, field in pending["mapping"].items() if not field]
    return {**report, "ignored_columns": ignored, "incomplete": not pending["complete"], "warnings": pending["warnings"]}


def _digest(report):
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _simulate(pending):
    with db.session() as connection:
        connection.commit()
        connection.execute("SAVEPOINT transfer")
        try:
            report = _run(connection, pending)
        finally:
            connection.execute("ROLLBACK TO transfer")
            connection.execute("RELEASE transfer")
    pending["digest"] = _digest(report)
    return {**report, "collection": pending["collection"], "name": pending["name"], "format": pending["format"]}


def preview(token, mapping=None, options=None, choices=None):
    pending = _get(token)
    if pending["format"] == "tableau" and mapping is not None:
        pending["mapping"] = check_mapping(pending["headers"], mapping)
    elif pending["format"] == "tableau":
        check_mapping(pending["headers"], pending["mapping"])
    if options is not None:
        pending["options"] = _options(options)
    if choices is not None:
        pending["choices"] = {str(k): str(v) for k, v in choices.items() if v}
    return _simulate(pending)


def confirm(token, accept_incomplete=False):
    pending = _get(token)
    if pending["digest"] is None:
        raise Conflict("Regardez d'abord l'aperçu.")
    if not pending["complete"] and not accept_incomplete:
        raise Conflict("Ce fichier est incomplet : confirmez explicitement l'import des lignes présentes.")
    with db.LOCK:  # rien d'autre n'écrit entre l'instantané, la vérification et l'écriture
        fresh = pending["digest"]
        checked = _simulate(pending)
        if pending["digest"] != fresh:
            raise Conflict("La collection a changé depuis l'aperçu : vérifiez-le de nouveau.", checked)
        if not checked["changes"]:
            _pending.pop(token, None)
            return {**checked, "import_id": None, "summary": "Rien à importer : tout est déjà dans la collection."}
        snapshot = backup.snapshot("pre-import")
        with db.session() as connection:
            before = _dump(connection)
            report = _run(connection, pending)
            summary = summarize(report)
            library.log_import(connection, "import", pending["name"], summary)
            import_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
            _write_journal(connection, import_id, before, snapshot.name)
        _pending.pop(token, None)
    library.record("import", None, f"{pending['name']} : {summary}")
    return {**report, "collection": pending["collection"], "name": pending["name"], "format": pending["format"],
            "import_id": import_id, "summary": summary, "snapshot": snapshot.name}


LABELS = {"series": "séries créées", "editions": "éditions créées", "volumes": "tomes créés", "owned": "tomes ajoutés à la collection",
          "copies": "exemplaires de plus", "boxes": "coffrets créés", "owned_boxes": "coffrets possédés", "reads": "lectures", "loans": "prêts",
          "todos": "achats et commandes", "sales": "ventes", "expenses": "dépenses", "follows": "suivis", "creators": "créateurs",
          "completed": "fiches complétées", "unowned": "tomes retirés"}


def summarize(report):
    parts = [f"{report['counts'][k]} {label}" for k, label in LABELS.items() if report["counts"].get(k)]
    parts += [f"{report[k]} {label}" for k, label in (("conflicts_count", "conflits non appliqués"), ("errors_count", "erreurs"),
                                                     ("unmatched_count", "lignes non importées"), ("groups_count", "éditions non confirmées")) if report[k]]
    return ", ".join(parts) or "aucun changement"


# ---- annulation -------------------------------------------------------------------------------
TRACKED = ("types", "publishers", "jobs", "authors", "series", "tasks", "editions", "volumes", "boxes", "local_follows", "local_possessions",
           "local_box_possessions", "volume_notes", "copies", "sales", "reads", "reading", "todos", "loans", "ledger")
# Ce qui peut s'être attaché depuis à une série, une édition ou un tome créé par l'import.
REFERENCES = {
    "volumes": (("local_possessions", "volume_id"), ("volume_notes", "volume_id"), ("copies", "volume_id"), ("sales", "volume_id"),
                ("reads", "volume_id"), ("loans", "volume_id"), ("todos", "ref_id"), ("ledger", "volume_id"), ("list_items", "ref_id")),
    "editions": (("volumes", "edition_id"), ("boxes", "edition_id"), ("local_follows", "edition_id"), ("reading", "edition_id"),
                 ("reading_queue", "edition_id"), ("todos", "ref_id"), ("list_items", "ref_id")),
    "series": (("editions", "series_id"), ("tasks", "series_id"), ("series_personal", "series_id"), ("list_items", "ref_id")),
    "boxes": (("local_box_possessions", "box_id"), ("ledger", "box_id")),
    "copies": (),
}


def _dump(connection):
    """{table: {clé: ligne}} des tables qu'un import peut écrire."""
    result = {}
    for table in TRACKED:
        info = connection.execute(f"PRAGMA table_info({table})").fetchall()  # noqa: S608 - liste fixe
        keys = [r["name"] for r in sorted(info, key=lambda r: r["pk"]) if r["pk"]]
        if info:
            result[table] = {json.dumps([row[k] for k in keys]): dict(row) for row in connection.execute(f"SELECT * FROM {table}")}  # noqa: S608
    return result


def _journals():
    return db.path().parent / "backups"


def _write_journal(connection, import_id, before, snapshot):
    changes = {}
    for table, rows in _dump(connection).items():
        old = before[table]
        touched = {k: [old.get(k), row] for k, row in rows.items() if old.get(k) != row}
        touched.update({k: [row, None] for k, row in old.items() if k not in rows})
        if touched:
            changes[table] = touched
    directory = _journals()
    (directory / f"import-{import_id}.json").write_text(json.dumps({"snapshot": snapshot, "changes": changes}, ensure_ascii=False), encoding="utf-8")
    for old in sorted(directory.glob("import-*.json"), key=lambda p: int(p.stem.split("-")[1]))[:-KEEP_JOURNALS]:
        old.unlink(missing_ok=True)


def undo(import_id):
    """Retire exactement ce qu'un import a écrit. Refusé si une de ces données a servi depuis."""
    path = _journals() / f"import-{int(import_id)}.json"
    if not path.is_file():
        raise LookupError("Cet import ne peut plus être annulé.")
    journal = json.loads(path.read_text(encoding="utf-8"))
    changes = journal["changes"]
    refused = Conflict("Des données de cet import ont été modifiées depuis : annulation impossible sans les perdre. "
                       f"L'instantané d'avant l'import est conservé ({journal['snapshot']}).")
    with db.session() as connection:
        current = _dump(connection)
        for table, rows in changes.items():
            if any(current.get(table, {}).get(k) != after for k, (_, after) in rows.items()):
                raise refused
        for table, references in REFERENCES.items():
            created = {after["id"] for before, after in changes.get(table, {}).values() if before is None}
            for other, column in references if created else ():
                mine = {json.dumps(after, sort_keys=True) for _, after in changes.get(other, {}).values() if after}
                if not fmt.columns_of(connection, other):
                    continue
                for row in connection.execute(f"SELECT * FROM {other} WHERE {column} IS NOT NULL"):  # noqa: S608 - noms internes
                    if row[column] in created and json.dumps(dict(row), sort_keys=True) not in mine:
                        raise refused
        for table, rows in changes.items():
            keys = [r["name"] for r in sorted(connection.execute(f"PRAGMA table_info({table})"), key=lambda r: r["pk"]) if r["pk"]]  # noqa: S608
            where = " AND ".join(f"{k}=?" for k in keys)
            for key, (before, _) in rows.items():
                connection.execute(f"DELETE FROM {table} WHERE {where}", json.loads(key))  # noqa: S608
                if before is not None:
                    connection.execute(f"INSERT INTO {table}({','.join(before)}) VALUES({','.join('?' * len(before))})", tuple(before.values()))  # noqa: S608
        connection.execute("UPDATE imports SET summary='Annulé — ' || summary WHERE id=?", (import_id,))
        connection.execute("INSERT INTO imports(kind, label, at, summary) SELECT 'annulation', label, ?, 'Import annulé' FROM imports WHERE id=?",
                           (timeutil.now_iso(), import_id))
    path.unlink(missing_ok=True)
    return {"status": "ok"}


# ---- vue d'ensemble et export -----------------------------------------------------------------
def overview():
    undoable = {int(p.stem.split("-")[1]) for p in _journals().glob("import-*.json")} if _journals().is_dir() else set()
    with db.session() as connection:
        cat = catalog_module.Catalog(connection)
        history = [{**dict(r), "undoable": r["id"] in undoable} for r in connection.execute("SELECT * FROM imports ORDER BY id DESC LIMIT 10")]
        saved = [{"name": n, "headers": p["headers"]} for n, p in sorted(profiles(connection).items())]
    series = sorted(({"id": s, "title": cat.series[s]["title"], "owned": cat.owned_by_series.get(s, 0)} for s in cat.collection_series),
                    key=lambda s: catalog_module.normalize(s["title"]))
    return {"collection": db.COLLECTION.get(), "series": series, "owned": sum(s["owned"] for s in series), "imports": history, "profiles": saved,
            "fields": [{"id": k, "label": label} for k, (label, _) in FIELDS.items()], "max_mb": fmt.MAX_MB}


def export(kind="mangatrack", series=None):
    with db.session() as connection:
        return (fmt.export_isbn if kind == "isbn" else fmt.export)(connection, series)

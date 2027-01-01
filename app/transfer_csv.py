"""CSV ManaKura v1 : colonnes, écriture, lecture des tableaux (docs/FORMAT-CSV.md).

Une ligne = une chose, dite par la première colonne : édition, tome, exemplaire, coffret, prêt, commande,
vente, dépense. Chaque information n'est portée que par un seul niveau : additionner une colonne de
montants ne compte jamais deux fois la même somme."""
import csv
import io
import json
import re
from datetime import date

from . import catalog as catalog_module, legacy, library

VERSION = 1
MARK = f"Ligne ManaKura v{VERSION}"
PREFIXES = ("Ligne ManaKura", legacy.CSV_MARK.rsplit(" ", 1)[0])
MAX_ROWS = 100_000
MAX_CELL = 10_000
MAX_MB = 30
CURRENCY = "EUR"

# Ordre des colonnes du fichier. Les libellés font partie du format : ne pas les changer sans nouvelle version.
COLUMNS = [
    ("level", MARK), ("id", "Identifiant"), ("series", "Série"), ("edition", "Édition"), ("publisher", "Éditeur"),
    ("number", "Tome"), ("title", "Titre"), ("isbn", "ISBN/EAN"), ("type", "Type"), ("creators", "Créateurs"),
    ("released", "Date de sortie"), ("pages", "Pages"), ("cover", "Couverture"), ("total", "Nombre de tomes"),
    ("edition_status", "Statut de l'édition"), ("followed", "Suivie"), ("owned", "Possédé"), ("quantity", "Quantité"),
    ("read", "Lu"), ("read_at", "Date de lecture"), ("added", "Ajouté le"), ("status", "Statut"), ("condition", "État"),
    ("special", "Particularités"), ("location", "Emplacement"), ("shop", "Boutique"), ("paid", "Prix payé"),
    ("bought", "Date d'achat"), ("booked", "Date de débit"), ("planned", "Prix prévu"), ("shipping", "Frais de port"),
    ("refund", "Remboursement"), ("refunded", "Remboursé le"), ("ordered", "Commandé le"), ("expected", "Sortie attendue"),
    ("received", "Reçu le"), ("order_ref", "Référence de commande"), ("priority", "Priorité"), ("target", "Prix cible"),
    ("asking", "Prix demandé"), ("channel", "Canal de vente"), ("sold", "Prix de vente"), ("fees", "Frais de vente"),
    ("sold_at", "Vendu le"), ("cancelled", "Vente annulée le"), ("contents", "Contenu du coffret"),
    ("list_price", "Prix public"), ("borrower", "Emprunteur"), ("lent", "Prêté le"), ("returned", "Rendu le"),
    ("nature", "Nature"), ("amount", "Montant"), ("currency", "Devise"), ("note", "Note"),
    ("series_id", "ID série"), ("edition_id", "ID édition"), ("volume_id", "ID tome"), ("copy_id", "ID exemplaire"),
    ("creator_ids", "ID créateurs"),
]
# Ordre d'écriture à l'import : une ligne vient après celles dont elle dépend.
LEVELS = ("edition", "tome", "coffret", "exemplaire", "pret", "commande", "vente", "depense")
END = "fin"
FIRST = "premier:"  # premier exemplaire d'un tome : décrit par le tome lui-même, il n'a pas d'uid

_GUARDED = ("=", "+", "-", "@", "\t", "\r", "'")


# ---- cellules ---------------------------------------------------------------------------------
def protect(text):
    """Texte libre qu'un tableur prendrait pour une formule : apostrophe devant. Une apostrophe déjà
    présente est doublée, pour que `unprotect` rende toujours le texte d'origine."""
    return "'" + text if text.startswith(_GUARDED) else text


def unprotect(text):
    return text[1:] if len(text) > 1 and text[0] == "'" and text[1] in _GUARDED else text


def isbn_text(isbn):
    """« 978-2505000000 » : le tiret garde le code en texte (sans lui, Excel écrit 9,78E+12)."""
    digits = catalog_module.isbn_key(isbn)
    if not digits:
        return ""
    cut = 3 if len(digits) == 13 else 1
    return f"{digits[:cut]}-{digits[cut:]}"


def amount_text(value):
    return "" if value is None else f"{value:.2f}".replace(".", ",")


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, float):
        return amount_text(value)
    return protect(value) if isinstance(value, str) else str(value)


# ---- écriture ---------------------------------------------------------------------------------
def _day(value):
    return value[:10] if value else None


def _group(rows, key):
    found = {}
    for row in rows:
        found.setdefault(row[key], []).append(row)
    return found


def _sum(value):
    return None if value is None else float(value)


class Export:
    def __init__(self, connection, series=None):
        q = lambda sql: connection.execute(sql).fetchall()  # noqa: E731
        self.cat = catalog_module.Catalog(connection)
        self.only = set(series) if series else None
        self.notes = {r["volume_id"]: r for r in q("SELECT * FROM volume_notes")}
        self.copies = _group(q("SELECT * FROM copies ORDER BY id"), "volume_id")
        self.loans = _group(q("SELECT * FROM loans ORDER BY id"), "volume_id")
        self.sales = _group(q("SELECT * FROM sales ORDER BY created_at, uid"), "volume_id")
        self.todos = q("SELECT * FROM todos ORDER BY id")
        self.box_notes = {r["box_id"]: r for r in q("SELECT * FROM local_box_possessions WHERE owned=1")}
        self.booked = {(r["source"], r["source_id"]): r["booked_on"] for r in q("SELECT * FROM ledger WHERE kind='achat'")}
        self.listed = {r["volume_id"] for r in q("SELECT volume_id FROM ledger WHERE source='todo' AND kind='achat'")}
        known = {str(t["id"]) for t in self.todos}
        # Dépenses sans autre ligne pour les porter : saisies à la main, ou article supprimé de la liste.
        self.expenses = [r for r in q("SELECT * FROM ledger ORDER BY id") if r["source"] == "manuel"
                         or (r["source"] == "todo" and r["source_id"] not in known)]
        self.rows = []

    def editions(self):
        """Éditions de la collection, et celles auxquelles se rattache une donnée personnelle."""
        cat = self.cat
        volumes = set(self.copies) | set(self.loans) | set(self.sales) | set(self.notes) | set(cat.reads)
        volumes |= {t["ref_id"] for t in self.todos if t["kind"] == "volume"} | {e["volume_id"] for e in self.expenses}
        wanted = set(cat.collection_editions) | {cat.volumes[v]["edition_id"] for v in volumes if v in cat.volumes}
        wanted |= {cat.boxes[b]["edition_id"] for b in cat.box_possessions if b in cat.boxes}
        wanted = [cat.editions[e] for e in wanted if e in cat.editions and cat.editions[e]["series_id"] not in cat.removed_series]
        if self.only is not None:
            wanted = [e for e in wanted if e["series_id"] in self.only]
        return sorted(wanted, key=lambda e: (catalog_module.normalize(cat.series.get(e["series_id"], {}).get("title")),
                                             catalog_module.normalize(e.get("title")), e["id"]))

    def add(self, level, common, **values):
        self.rows.append({"level": level, **common, **values})

    def build(self):
        cat, done = self.cat, set()
        todos = _group([t for t in self.todos if t["kind"] == "volume"], "ref_id")
        expenses = _group(self.expenses, "volume_id")
        boxes = _group(cat.boxes.values(), "edition_id")
        for edition in self.editions():
            series_id = edition["series_id"]
            series = cat.series.get(series_id, {})
            common = {"series": series.get("title") or "?", "edition": edition.get("title") or "",
                      "publisher": cat.publishers.get(edition["publisher_id"]) or "", "series_id": series_id, "edition_id": edition["id"]}
            people = [(a, cat.authors[a], job) for a, job in cat.series_authors.get(series_id, []) if a in cat.authors]
            self.add("edition", common, id=edition["id"], type=cat.types.get(series.get("type_id")), total=edition["volumes_count"],
                     edition_status=catalog_module.edition_status(edition), followed=cat.follows.get(edition["id"]),
                     creators=" | ".join(f"{name} : {job}" if job else name for _, name, job in people),
                     creator_ids="|".join(a for a, _, _ in people))
            for volume in cat.volumes_by_edition.get(edition["id"], []):
                self.volume(volume, common, todos, expenses, done)
            for box in boxes.get(edition["id"], []):
                self.box(box, common)
        if self.only is None:
            for todo in self.todos:
                if todo["id"] not in done and (todo["kind"] != "volume" or todo["ref_id"] not in cat.volumes):
                    self.todo(todo, {})
            for line in self.expenses:
                if line["id"] not in done and line["volume_id"] not in cat.volumes:
                    self.expense(line, {})
        return self.rows

    def volume(self, volume, common, todos, expenses, done):
        cat, vid = self.cat, volume["id"]
        release = "paru" if volume["release_date"] == catalog_module.PAST else volume["release_date"]
        cover = volume["image_url"] if (volume["image_url"] or "").startswith("https://") else None
        common = {**common, "number": volume["number"], "isbn": isbn_text(volume["isbn"]), "volume_id": vid}
        owned = vid in cat.possessions
        self.add("tome", common, id=vid, title=volume.get("title"), released=release, pages=volume["nb_pages"], cover=cover,
                 owned=owned, read=vid in cat.reads, read_at=cat.reads.get(vid))
        if owned:
            note = self.notes.get(vid)
            # Achat venu de la liste : son prix est sur la ligne « commande », pas ici.
            paid = _sum(note["paid_price"]) if note and vid not in self.listed else None
            details = {k: note[c] for k, c in (("condition", "condition"), ("special", "special"), ("location", "location"),
                                               ("shop", "shop"), ("bought", "purchase_date"), ("note", "note"))} if note else {}
            self.add("exemplaire", common, id=FIRST + vid, quantity=1, status="possede", added=_day(cat.possessions[vid]), paid=paid,
                     booked=self.booked.get(("exemplaire", vid)), currency=CURRENCY if paid is not None else None, **details)
        for copy in self.copies.get(vid, []):
            paid, asking = _sum(copy["paid_price"]), _sum(copy["asking_price"])
            self.add("exemplaire", common, id=copy["uid"], quantity=0 if copy["status"] == "vendu" else 1, status=copy["status"],
                     added=_day(copy["created_at"]), condition=copy["condition"], special=copy["special"], location=copy["location"],
                     shop=copy["shop"], paid=paid, bought=copy["purchase_date"], booked=self.booked.get(("copie", str(copy["id"]))),
                     asking=asking, channel=copy["channel"], note=copy["note"],
                     currency=CURRENCY if paid is not None or asking is not None else None)
        for loan in self.loans.get(vid, []):
            self.add("pret", common, id=loan["uid"], copy_id=loan["copy_uid"], borrower=loan["borrower"],
                     lent=_day(loan["lent_at"]), returned=_day(loan["returned_at"]))
        for todo in todos.get(vid, []):
            done.add(todo["id"])
            self.todo(todo, common)
        for sale in self.sales.get(vid, []):
            self.add("vente", common, id=sale["uid"], copy_id=sale["copy_uid"], sold=_sum(sale["price"]), fees=_sum(sale["fees"]),
                     channel=sale["channel"], sold_at=_day(sale["sold_at"]), added=_day(sale["created_at"]),
                     cancelled=_day(sale["cancelled_at"]), currency=CURRENCY)
        for line in expenses.get(vid, []):
            done.add(line["id"])
            self.expense(line, common)

    def box(self, box, common):
        owned = box["id"] in self.cat.box_possessions
        note = self.box_notes.get(box["id"])
        paid, price = _sum(note["paid_price"]) if note else None, _sum(box["price"])
        numbers = json.loads(box["numbers"]) if box["numbers"] else []
        self.add("coffret", common, id=box["id"], title=box["title"], isbn=isbn_text(box["isbn"]), released=box["release_date"],
                 contents=library._ranges(numbers), owned=owned, quantity=int(owned), added=_day(self.cat.box_possessions.get(box["id"])),
                 list_price=price, paid=paid, bought=note["purchase_date"] if note else None, shop=note["shop"] if note else None,
                 booked=self.booked.get(("coffret", box["id"])), currency=CURRENCY if paid is not None or price is not None else None)

    def todo(self, todo, common):
        bought, price = todo["status"] == "achete", _sum(todo["price"])
        edition = common.get("edition_id") or (todo["ref_id"] if todo["kind"] == "suggestion" else None)
        self.add("commande", {**common, "edition_id": edition},
                 id=todo["uid"], title=todo["label"], nature=todo["kind"], status=todo["status"], condition=todo["condition"],
                 shop=todo["shop"], paid=price if bought else None, planned=None if bought else price, bought=todo["purchased_at"],
                 booked=self.booked.get(("todo", str(todo["id"]))), shipping=_sum(todo["shipping"]), refund=_sum(todo["refund"]),
                 refunded=todo["refunded_at"], ordered=todo["ordered_at"], expected=todo["expected_at"], received=todo["received_at"],
                 order_ref=todo["order_ref"], priority=todo["priority"], target=_sum(todo["target_price"]), added=_day(todo["created_at"]),
                 currency=CURRENCY if price is not None else None, note=todo["note"])

    def expense(self, line, common):
        self.add("depense", common, id=line["uid"], title=line["label"], nature=line["kind"], amount=_sum(line["amount"]),
                 booked=line["booked_on"], shop=line["shop"], currency=CURRENCY)


def _write(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def export(connection, series=None):
    rows = Export(connection, series).build()
    keys = [key for key, _ in COLUMNS]
    # Dernière ligne : nombre de lignes attendu, pour reconnaître un fichier tronqué à l'import.
    rows.append({"level": END, "id": str(len(rows))})
    return _write([label for _, label in COLUMNS], ([_cell(row.get(key)) for key in keys] for row in rows))


def export_isbn(connection, series=None):
    """Tomes possédés, une ligne par ISBN : le nécessaire des outils qui reconnaissent un livre à son code."""
    rows = [r for r in Export(connection, series).build() if r["level"] == "exemplaire" and r["id"].startswith(FIRST) and r["isbn"]]
    return _write(["EAN", "Série", "Édition", "Éditeur", "Tome"],
                  ([r["isbn"].replace("-", "")] + [_cell(r.get(k)) for k in ("series", "edition", "publisher", "number")] for r in rows))


# ---- lecture ----------------------------------------------------------------------------------
def decode(content, encoding=None):
    """(texte, avertissement). Un tableur réenregistre volontiers en ANSI ou en « Texte Unicode »."""
    if encoding:
        try:
            return content.decode(encoding), None
        except UnicodeDecodeError as error:
            raise ValueError("Ce fichier n'a pas l'encodage annoncé par le format.") from error
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16", errors="replace"), None
    try:
        return content.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace"), "Fichier lu comme texte Windows (ANSI) : vérifiez les accents."


def read(content, delimiter=None, encoding=None, header=True, skip=0):
    """(en-têtes, [(n° de ligne, cellules)], avertissements). ValueError si le fichier est illisible.
    Séparateur, encodage, absence d'en-têtes et lignes à sauter : donnés par un format décrit (transfer_format)."""
    if not content.strip():
        raise ValueError("Fichier vide.")
    warnings = []
    if content[:4] == b"PK\x03\x04":
        try:
            rows = list(enumerate(library.rows_from_xlsx(content), start=1))
        except ValueError:
            raise
        except Exception as error:  # noqa: BLE001 - archive quelconque ou classeur abîmé
            raise ValueError("Classeur Excel illisible ou incomplet (.xlsx attendu).") from error
    elif b"\x00" in content[:1000] and content[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        raise ValueError("Format non reconnu : fichier CSV, texte ou Excel (.xlsx) attendu.")
    else:
        text, warning = decode(content, encoding)
        warnings += [warning] if warning else []
        if not text.strip():
            raise ValueError("Fichier vide.")
        lines = text.lstrip().splitlines()
        first_line = lines[min(skip, len(lines) - 1)]
        delimiter = delimiter or max(";,\t", key=first_line.count)
        # Guillemets contrôlés pour notre format seulement : un autre logiciel peut les écrire autrement.
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=first_line.lstrip('"').startswith(PREFIXES))
        rows, start = [], 1
        try:
            for cells in reader:
                if len(rows) > MAX_ROWS:
                    raise ValueError(f"Fichier trop long : {MAX_ROWS} lignes au maximum.")
                rows.append((start, cells))
                start = reader.line_num + 1
        except csv.Error as error:
            raise ValueError(f"Fichier tronqué ou abîmé à partir de la ligne {start} (guillemet non fermé ?).") from error
    rows = [(line, cells) for line, cells in rows[skip:] if any(str(c).strip() for c in cells)]
    if rows and not header:
        rows.insert(0, (0, [f"Colonne {i + 1}" for i in range(max(len(cells) for _, cells in rows))]))
    if not rows:
        raise ValueError("Fichier vide.")
    for line, cells in rows:
        if any(len(c) > MAX_CELL for c in cells):
            raise ValueError(f"Ligne {line} : texte trop long ({MAX_CELL} caractères au maximum par cellule).")
    first = rows[0][1]
    kept = [i for i, cell in enumerate(first) if cell.strip()]
    if not str(first[0]).startswith(PREFIXES):
        # Sans en-tête mais avec des valeurs : à montrer. Sans l'un ni l'autre : simple mise en forme du tableur.
        kept = sorted({*kept, *(i for _, cells in rows[1:] for i, cell in enumerate(cells) if cell.strip())})
    headers, seen = [], {}
    for index in kept:
        label = (first[index].strip()[:200] if index < len(first) else "") or f"Colonne {index + 1}"  # rang dans le fichier
        seen[label] = seen.get(label, 0) + 1
        headers.append(label if seen[label] == 1 else f"{label} ({seen[label]})")
    if headers[0] == legacy.CSV_MARK:
        headers[0] = MARK
    return headers, [(line, [cells[i] for i in kept if i < len(cells)]) for line, cells in rows[1:]], warnings


def is_ours(headers):
    if not headers[0].startswith(PREFIXES):
        return False
    if headers[0] != MARK:
        raise ValueError(f"Format « {headers[0]} » inconnu de cette version : mettez ManaKura à jour.")
    return True


def parse(headers, rows):
    """Notre format : ([ligne], erreurs, colonnes inconnues, fichier complet ?)."""
    keys = {label: key for key, label in COLUMNS}
    unknown = [label for label in headers if label not in keys]
    result, errors, expected = [], [], None
    for line, cells in rows:
        if len(cells) < len(headers) and cells[0].strip() != END:
            errors.append((line, f"ligne incomplète ({len(cells)} colonnes sur {len(headers)}), non importée"))
            continue
        # Un tableur ou git peut changer les fins de ligne à l'intérieur d'une cellule.
        row = {keys[label]: unprotect(cell).replace("\r\n", "\n").strip() for label, cell in zip(headers, cells) if label in keys}
        level = catalog_module.normalize(row.get("level"))
        if level == END:
            expected = row.get("id")
        elif level in LEVELS:
            result.append({**row, "level": level, "_line": line})
        else:
            errors.append((line, f"niveau de ligne inconnu : « {row.get('level')} »"))
    return result, errors, unknown, expected == str(len(result) + len(errors))


# ---- valeurs ----------------------------------------------------------------------------------
class Invalid(ValueError):
    """Valeur illisible : la cellule est ignorée et signalée, le reste de la ligne est importé."""


def money(text, signed=False):
    raw = re.sub(r"[\s\u00a0\u202f]|€|EUR", "", text or "", flags=re.I)
    if not raw:
        return None
    if "," in raw and "." in raw:  # 1.234,50 ou 1,234.50 : le dernier signe est la virgule décimale
        raw = raw.replace("." if raw.rfind(",") > raw.rfind(".") else ",", "")
    if not re.fullmatch(r"[+-]?\d{1,7}([.,]\d+)?", raw):
        raise Invalid(f"montant illisible « {text} »")
    value = round(float(raw.replace(",", ".")), 2)
    if abs(value) > 100_000 or (value < 0 and not signed):
        raise Invalid(f"montant hors limites « {text} »")
    return value


def day(text):
    if not text:
        return None
    try:
        return date.fromisoformat(library._date(text)).isoformat()
    except (TypeError, ValueError):
        raise Invalid(f"date illisible « {text} » (AAAA-MM-JJ ou JJ/MM/AAAA)") from None


def isbn(text):
    if re.search(r"\dE\+?\d", text or "", re.I):
        raise Invalid(f"ISBN abîmé par le tableur « {text} » : réimportez la colonne au format Texte")
    digits = catalog_module.isbn_key(re.sub(r"\.0$", "", (text or "").strip()))
    if digits and len(digits) not in (8, 10, 12, 13):
        raise Invalid(f"ISBN/EAN illisible « {text} »")
    return digits or None


_NUMBER = re.compile(r"(?:tome|t|vol|volume|n°|no|#)?\.?\s*0*(\d{1,4})(?:[.,]0+)?", re.I)


def number(text):
    """(numéro, titre) : « 0 », « T.03 » → numéro ; « HS 1 », « 3,5 » → tome sans numéro, désigné par ce texte."""
    text = (text or "").strip()
    found = _NUMBER.fullmatch(text)
    return (int(found[1]), "") if found else (None, text)


def yes(text):
    return catalog_module.normalize(text) in library.YES

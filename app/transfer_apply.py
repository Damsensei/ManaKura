"""Import : applique des lignes normalisées à la collection courante (docs/FORMAT-CSV.md).

Une seule procédure pour l'aperçu et pour l'écriture : l'aperçu applique tout dans un point de reprise puis
l'annule (app/transfer.py). Ce qui est annoncé est donc exactement ce qui sera écrit.

Règles : ce qui manque est créé, une valeur vide est complétée, une valeur différente est un conflit signalé
et non appliqué. Rien n'est effacé. Un même fichier importé deux fois ne change rien la seconde fois."""
import hashlib
import re
from collections import Counter

from . import catalog as catalog_module, db, ledger, library, migrations, reading, sales, timeutil, transfer_csv as fmt

NEW, SKIP = "nouvelle", "ignorer"
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
_NOT_OWNED = {"non", "no", "0", "false", "faux", "manquant", "a acheter", "souhait", "envie", "wishlist"}
COPY_STATUSES = ("possede", "a_vendre", "vendu")
TODO_STATUSES = ("a_acheter", "commande", "precommande", "achete", "abandonne")
EDITION_STATUSES = {"terminee": "terminee", "en cours": "en_cours", "arret": "arret", "inachevee": "inachevee"}

OPTIONS = {"create": True, "duplicates": False, "unown": False, "overwrite": False, "default_owned": True}


def normalize(text):
    """Clé de comparaison ; un titre sans aucune lettre latine (« 進撃の巨人 ») garde ses caractères."""
    text = str(text or "").replace("’", "'")
    return catalog_module.normalize(text) or text.strip().casefold()


def edition_name(title):
    key = normalize(title)
    return "" if key in ("edition simple", "simple", "standard") else key


class Skip(Exception):
    """Ligne non importée ; le motif est déjà au rapport, ou porté par le message."""


def stable_id(*parts):
    """Identifiant local tiré du contenu : réimporter la même ligne retrouve la même chose."""
    return library.LOCAL + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


class Import:
    def __init__(self, connection, rows, options=None, choices=None, own=True):
        self.c = connection
        self.rows, self.own = rows, own
        self.listed_copies = {r.get("id") for r in rows if r["level"] == "exemplaire"}
        self.options = {**OPTIONS, **(options or {})}
        self.choices = choices or {}
        self.cat = catalog_module.Catalog(connection)
        self.now, self.today = timeutil.now_iso(), timeutil.today()
        self.counts = Counter()
        self.created, self.conflicts, self.errors, self.unmatched = [], [], [], []
        self.groups = {}            # édition à confirmer : clé -> description
        self.editions = {}          # clé d'édition du fichier -> identifiant ici
        self.claimed = {}           # édition d'ici -> identifiant d'édition du fichier qui l'a prise
        self.volumes = {}           # clé de tome du fichier -> identifiant ici
        self.seen = Counter()       # exemplaires sans identifiant déjà vus, par tome
        self.imported_reads = {}
        self.owned_now = set()      # possessions ajoutées par cet import
        self.new_editions, self.reads_changed = set(), set()
        self.personal = Counter()   # détail affiché des fiches complétées
        self.waiting, self.ignored = set(), set()   # lignes à confirmer, lignes écartées par choix
        self.by_isbn = {}
        for volume in self.cat.volumes.values():
            key = catalog_module.isbn_key(volume["isbn"])
            if key:
                self.by_isbn.setdefault(key, set()).add(volume["id"])
        self.series_by_title = {}
        for series_id, series in self.cat.series.items():
            self.series_by_title.setdefault(normalize(series["title"]), []).append(series_id)
        self.unreliable = self._repeated_isbns()

    # ---- rapport --------------------------------------------------------------------------------
    def error(self, row, text):
        self.errors.append((row["_line"], text))

    def conflict(self, row, text):
        self.conflicts.append((row["_line"], text))

    def value(self, row, key, parse, **kwargs):
        try:
            return parse(row.get(key), **kwargs)
        except fmt.Invalid as error:
            self.error(row, f"{dict(fmt.COLUMNS)[key]} : {error}")
            return None

    def money(self, row, key, **kwargs):
        if (row.get("currency") or fmt.CURRENCY).upper() not in (fmt.CURRENCY, "€"):
            if row.get(key):
                self.error(row, f"montant en {row['currency']} non importé (euros seulement)")
            return None
        return self.value(row, key, fmt.money, **kwargs)

    def label(self, row):
        number = row.get("number")
        name = row.get("series") or row.get("title") or row.get("isbn") or "?"
        return f"{name} t.{number}" if number else " · ".join(filter(None, [name, row.get("title") if row.get("series") else None]))

    def report(self):
        limit = 200
        # Une ligne d'un autre tableau se lit en plusieurs temps (tome, exemplaire, prêt) : son motif n'est dit qu'une fois.
        self.unmatched, self.errors, self.conflicts = (list(dict.fromkeys(rows)) for rows in (self.unmatched, self.errors, self.conflicts))
        self.counts["waiting"], self.counts["ignored"] = len(self.waiting), len(self.ignored)
        shown = lambda rows: [{"line": line, "text": text} for line, text in rows[:limit]]  # noqa: E731
        return {"counts": {k: v for k, v in sorted(self.counts.items()) if v}, "changes": sum(v for k, v in self.counts.items() if k not in ("same", "waiting", "ignored")),
                "personal": dict(sorted(self.personal.items())), "created": self.created[:limit], "created_count": len(self.created),
                "conflicts": shown(self.conflicts), "conflicts_count": len(self.conflicts),
                "errors": shown(sorted(self.errors)), "errors_count": len(self.errors),
                "unmatched": shown(self.unmatched), "unmatched_count": len(self.unmatched),
                "groups": list(self.groups.values())[:limit], "groups_count": len(self.groups)}

    # ---- rapprochement --------------------------------------------------------------------------
    def _repeated_isbns(self):
        """ISBN portés par plusieurs tomes différents du fichier : ils n'identifient plus rien."""
        seen = {}
        for row in self.rows:
            key = catalog_module.isbn_key(row.get("isbn"))
            if key and row["level"] != "coffret":
                name = (normalize(row.get("series")), edition_name(row.get("edition")), normalize(row.get("number")))
                seen.setdefault(key, {}).setdefault(name, row)
        repeated = {key: names for key, names in seen.items() if len({n for n in names if any(n)}) > 1}
        for key, names in repeated.items():
            self.error(list(names.values())[1], f"ISBN {key} donné à plusieurs tomes : non utilisé pour les reconnaître")
        return set(repeated)

    def edition_key(self, row):
        if row.get("edition_id"):
            return row["edition_id"]
        # Sans colonne Édition, l'édition est inconnue : ce n'est pas « l'édition simple ».
        edition = edition_name(row["edition"]) if "edition" in row else "?"
        return "|".join((normalize(row.get("series")), edition, normalize(row.get("publisher"))))

    def edition(self, row):
        """Édition d'une ligne, trouvée ou créée. Skip si elle reste à confirmer."""
        key = self.edition_key(row)
        if key not in self.editions:
            self.editions[key] = self._find_edition(key, row)
        found = self.editions[key]
        if found == SKIP:
            self.ignored.add(row["_line"])
            raise Skip
        if found is None:
            self.waiting.add(row["_line"])
            raise Skip
        return found

    def _find_edition(self, key, row):
        cat, choice = self.cat, self.choices.get(key)
        if choice == SKIP:
            return SKIP
        if choice == NEW:
            return self._create_edition(row, forced=True)
        if choice:
            if choice not in cat.editions:
                raise ValueError("Édition choisie inconnue : refaites l'aperçu.")
            return choice
        if row.get("edition_id") in cat.editions:
            return self._claim(row["edition_id"], row)
        title = normalize(row.get("series"))
        if not title:
            raise Skip(f"{self.label(row)} : série absente")
        candidates = [e for s in self.series_by_title.get(title, []) for e in cat.editions_by_series.get(s, [])]
        if "edition" in row:
            wanted = edition_name(row["edition"])
            candidates = [e for e in candidates if edition_name(e.get("title")) == wanted]
        publisher = normalize(row.get("publisher"))
        same = [e for e in candidates if not publisher or normalize(cat.publishers.get(e["publisher_id"])) in ("", publisher)]
        if len(same) == 1:
            if self.claimed.get(same[0]["id"], row.get("edition_id")) == row.get("edition_id"):
                return self._claim(same[0]["id"], row)
            return self._ask(key, row, same, "déjà rapprochée d'une autre édition de ce fichier")
        if same:
            return self._ask(key, row, same, "plusieurs éditions possibles")
        if candidates:
            return self._ask(key, row, candidates, "même titre, éditeur différent")
        if row.get("series_id") not in cat.series and len(self.series_by_title.get(title, [])) > 1:
            every = [e for s in self.series_by_title[title] for e in cat.editions_by_series.get(s, [])]
            return self._ask(key, row, every, "plusieurs séries portent ce titre")
        return self._create_edition(row)

    def _claim(self, edition_id, row):
        if row.get("edition_id"):
            self.claimed.setdefault(edition_id, row["edition_id"])
        return edition_id

    def _ask(self, key, row, candidates, reason):
        cat = self.cat
        name = " — ".join(filter(None, [row.get("series"), row.get("edition"), row.get("publisher")]))
        ranked = sorted(candidates, key=lambda e: (e["id"] not in cat.collection_editions, normalize(e.get("title")), e["id"]))
        self.groups[key] = {"key": key, "line": row["_line"], "label": name, "reason": reason, "candidates": [
            {"id": e["id"], "label": " — ".join(filter(None, [cat.series[e["series_id"]]["title"], e.get("title") or "Édition simple",
                                                              cat.publishers.get(e["publisher_id"])])),
             "volumes": len(cat.volumes_by_edition.get(e["id"], [])), "in_collection": e["id"] in cat.collection_editions}
            for e in ranked[:12]]}
        return None

    def _create_edition(self, row, forced=False):
        if not self.options["create"]:
            raise Skip(f"{self.label(row)} : série ou édition inconnue ici")
        cat, title = self.cat, (row.get("series") or "").strip()
        if not title:
            raise Skip(f"{self.label(row)} : série absente")
        known = self.series_by_title.get(normalize(title), [])
        series_id = row.get("series_id") if row.get("series_id") in cat.series else (known[0] if known else None)
        if series_id is None:
            series_id = self._free_id(row.get("series_id"), cat.series) or stable_id("serie", normalize(title))
            type_name = row.get("type") or "Manga"
            self.c.execute("INSERT INTO series(id, title, type_id, adult, kinds_ids, editions_count, fetched_at) VALUES(?,?,?,0,NULL,1,?)",
                           (series_id, title, library._type_id(self.c, type_name[:60]), self.now))
            cat.series[series_id] = {"id": series_id, "title": title}
            self.series_by_title.setdefault(normalize(title), []).append(series_id)
            self.counts["series"] += 1
        edition_title, publisher = (row.get("edition") or "").strip() or None, (row.get("publisher") or "").strip()
        edition_id = self._free_id(row.get("edition_id"), cat.editions)
        if not edition_id:
            edition_id = stable_id("edition", series_id, edition_name(edition_title), normalize(publisher), "nouvelle" if forced else "")
            if edition_id in cat.editions:
                return edition_id
        status = EDITION_STATUSES.get(normalize(row.get("edition_status")), "en_cours")
        total = self.value(row, "total", _count)
        publisher_id = library._publisher_id(self.c, publisher)
        self.c.execute("INSERT INTO editions VALUES(?,?,?,?,NULL,?,?,?,?,0)",
                       (edition_id, series_id, edition_title, publisher_id, total, (total or 0) if status == "terminee" else None,
                        int(status == "arret"), int(status == "inachevee")))
        cat.publishers.setdefault(publisher_id, publisher)
        edition = {"id": edition_id, "series_id": series_id, "title": edition_title, "publisher_id": publisher_id, "volumes_count": total}
        cat.editions[edition_id] = edition
        cat.editions_by_series[series_id].append(edition)
        self.new_editions.add(edition_id)
        self.counts["editions"] += 1
        self.created.append(" — ".join(filter(None, [title, edition_title])))
        return self._claim(edition_id, row)

    @staticmethod
    def _free_id(identifier, known):
        """Identifiant du fichier gardé s'il est bien formé et libre : c'est ce qui rend un réimport sans effet."""
        return identifier if identifier and _SAFE_ID.fullmatch(identifier) and identifier not in known else None

    def volume(self, row):
        """Tome d'une ligne, trouvé ou créé : identifiant, puis ISBN, puis édition et numéro."""
        number, text = fmt.number(row.get("number"))
        name = text or (row.get("title") if number is None else "") or ""
        key = row.get("volume_id") or (self.edition_key(row), number, normalize(name), catalog_module.isbn_key(row.get("isbn")))
        if key not in self.volumes:
            self.volumes[key] = self._find_volume(row, number, name)
        return self.volumes[key]

    def _find_volume(self, row, number, name):
        cat = self.cat
        known = cat.volumes.get(row.get("volume_id"))
        if known:
            if number is not None and known["number"] is not None and known["number"] != number:
                raise Skip(f"{self.label(row)} : l'identifiant désigne ici le tome {known['number']}")
            return known["id"]
        isbn = self.value(row, "isbn", fmt.isbn)
        by_isbn = self.by_isbn.get(isbn, ()) if isbn and isbn not in self.unreliable else ()
        if len(by_isbn) == 1:
            found = cat.volumes[next(iter(by_isbn))]
            if number is not None and found["number"] is not None and found["number"] != number:
                raise Skip(f"{self.label(row)} : cet ISBN est ici celui du tome {found['number']}")
            return found["id"]
        if number is None and not name:
            raise Skip(f"{self.label(row)} : ni numéro ni titre de tome" if row.get("series") else f"ISBN {isbn or '?'} inconnu ici")
        edition_id = self.edition(row)
        volumes = cat.volumes_by_edition[edition_id]
        if number is not None:
            same = [v for v in volumes if v["number"] == number]
        else:
            same = [v for v in volumes if v["number"] is None and normalize(v.get("title")) == normalize(name)]
        if len(same) > 1:
            raise Skip(f"{self.label(row)} : plusieurs tomes de cette édition portent ce numéro")
        if same:
            here = catalog_module.isbn_key(same[0]["isbn"])
            if isbn and here and isbn != here:
                # Un autre ISBN peut être une réimpression ou une autre édition : on le dit.
                self.conflict(row, f"{self.label(row)} : ISBN {isbn} dans le fichier, {here} ici (rapproché par édition et numéro)")
            elif isbn and not here and library.is_local(same[0]["id"]):
                self.c.execute("UPDATE volumes SET isbn=? WHERE id=?", (isbn, same[0]["id"]))
                same[0]["isbn"] = isbn
                self.counts["completed"] += 1
            return same[0]["id"]
        return self._create_volume(edition_id, row, number, name, isbn)

    def _create_volume(self, edition_id, row, number, name, isbn=None):
        if not self.options["create"]:
            raise Skip(f"{self.label(row)} : tome inconnu ici")
        volume_id = self._free_id(row.get("volume_id"), self.cat.volumes) or stable_id("tome", edition_id, number, normalize(name))
        # Sans date, un tome d'un autre tableau est présumé paru ; notre format, lui, dit « paru » quand il l'est.
        released, precision = row.get("released") or ("" if self.own else "paru"), None
        if normalize(released) == "paru":
            released, precision = self.today, "paru"
        else:
            released = self.value({**row, "released": released}, "released", fmt.day)
        cover = row.get("cover") if (row.get("cover") or "").startswith("https://") else None
        title = (row.get("title") or (name if number is None else "") or "")[:300] or None
        volume = {"id": volume_id, "edition_id": edition_id, "number": number, "title": title, "isbn": isbn}
        self.c.execute(
            "INSERT INTO volumes(id, edition_id, number, title, release_date, isbn, asin, image_url, nb_pages, not_sold, popularity, first_seen, date_precision) "
            "VALUES(?,?,?,?,?,?,NULL,?,?,0,0,?,?)",
            (volume_id, edition_id, number, title, released, isbn, cover, self.value(row, "pages", _count), self.now, precision))
        self.cat.volumes[volume_id] = volume
        self.cat.volumes_by_edition[edition_id].append(volume)
        self.counts["volumes"] += 1
        return volume_id

    # ---- écriture -------------------------------------------------------------------------------
    def run(self):
        handlers = {"edition": self.do_edition, "tome": self.do_volume, "coffret": self.do_box, "exemplaire": self.do_copy,
                    "pret": self.do_loan, "commande": self.do_todo, "vente": self.do_sale, "depense": self.do_expense}
        by_level = {}
        for row in self.rows:
            by_level.setdefault(row["level"], []).append(row)
        for level in fmt.LEVELS:
            for row in by_level.get(level, []):
                try:
                    handlers[level](row)
                except Skip as reason:
                    if str(reason):
                        self.unmatched.append((row["_line"], str(reason)))
        if self.imported_reads:
            db.set_setting(self.c, "character_imports", {**(db.get_setting(self.c, "character_imports") or {}), **self.imported_reads})
        self._finish()
        return self.report()

    def _finish(self):
        migrations.adopt_sales(self.c)  # exemplaire vendu dont le fichier n'a pas la ligne de vente
        for edition_id in self.reads_changed:
            reading._sync_upto(self.c, edition_id)
        for edition_id in self.new_editions:
            numbers = {v["number"] for v in self.cat.volumes_by_edition[edition_id] if v["number"] is not None}
            top = max(numbers, default=0)
            if not self.own:
                # Un autre logiciel ne liste souvent que les tomes possédés : ceux d'avant sont connus et manquants.
                for number in sorted(set(range(1, min(top, 2000))) - numbers):
                    self._create_volume(edition_id, {"_line": 0}, number, "")
            self.c.execute("UPDATE editions SET volumes_count=MAX(COALESCE(volumes_count,0), ?), "
                           "last_volume_number=CASE WHEN last_volume_number IS NULL THEN NULL ELSE MAX(last_volume_number, ?) END WHERE id=?",
                           (top, top, edition_id))

    def fill(self, row, table, where, current, values):
        """Complète les colonnes vides ; une valeur différente est un conflit (ou remplacée si demandé)."""
        changes = {}
        for column, value in values.items():
            if value in (None, ""):
                continue
            here = current[column] if current is not None and column in current.keys() else None
            if here in (None, ""):
                changes[column] = value
            elif here != value and not (isinstance(here, str) and here.replace("\r\n", "\n") == value):
                if self.options["overwrite"]:
                    changes[column] = value
                else:
                    self.conflict(row, f"{self.label(row)} : « {_show(here)} » ici, « {_show(value)} » dans le fichier (conservé)")
        if changes:
            self.c.execute(f"UPDATE {table} SET {', '.join(c + '=?' for c in changes)} WHERE {where[0]}=?",  # noqa: S608 - noms internes
                           (*changes.values(), where[1]))
            self.counts["completed"] += 1
            self.personal.update(changes.keys() & {"paid_price", "location", "note"})
        else:
            self.counts["same"] += 1
        return changes

    def do_edition(self, row):
        edition_id = self.edition(row)
        if row.get("followed"):
            followed, here = fmt.yes(row["followed"]), self.cat.follows.get(edition_id)
            if here is None and edition_id not in self.cat.removed_editions:
                self.c.execute("INSERT OR REPLACE INTO local_follows VALUES(?,?,?)", (edition_id, int(followed), self.now))
                self.cat.follows[edition_id] = followed
                self.counts["follows"] += 1
            elif here != followed:
                self.conflict(row, f"{row.get('series')} : suivi différent ici (conservé)")
        self._creators(row, self.cat.editions[edition_id]["series_id"])

    def _creators(self, row, series_id):
        """Créateurs d'une série qui n'en a pas. Rapprochés par identifiant, jamais sur le seul nom."""
        if not row.get("creators") or self.cat.series_authors.get(series_id):
            return
        ids = (row.get("creator_ids") or "").split("|")
        for index, entry in enumerate(row["creators"].split(" | ")[:40]):
            name, _, job = entry.partition(" : ")
            name, job = name.strip()[:120], job.strip()[:60] or "Auteur"
            if not name:
                continue
            given = ids[index] if index < len(ids) and _SAFE_ID.fullmatch(ids[index]) else None
            if given and normalize(self.cat.authors.get(given, name)) != normalize(name):
                given = None  # l'identifiant désigne ici quelqu'un d'autre
            author_id = given or stable_id("auteur", series_id, normalize(name))
            if author_id not in self.cat.authors:
                first, _, last = name.rpartition(" ")
                self.c.execute("INSERT INTO authors(id, name, first_name, fetched_at) VALUES(?,?,?,NULL)", (author_id, last, first or None))
                self.cat.authors[author_id] = name
            found = self.c.execute("SELECT id FROM jobs WHERE title=?", (job,)).fetchone()
            job_id = found["id"] if found else library.LOCAL + "job-" + normalize(job).replace(" ", "-")
            self.c.execute("INSERT OR IGNORE INTO jobs VALUES(?,?)", (job_id, job))
            self.c.execute("INSERT OR IGNORE INTO tasks VALUES(?,?,?,?)", (stable_id("tache", series_id, author_id, job_id), series_id, author_id, job_id))
            self.cat.series_authors[series_id].append((author_id, job))
            self.counts["creators"] += 1

    def do_volume(self, row):
        volume_id = self.volume(row)
        if row.get("owned"):
            if normalize(row["owned"]) not in _NOT_OWNED:
                self.own_volume(row, volume_id)
            elif volume_id in self.cat.possessions:
                if self.options["unown"]:
                    self.c.execute("INSERT OR REPLACE INTO local_possessions VALUES(?,0,?)", (volume_id, self.now))
                    self.cat.possessions.pop(volume_id)
                    self.counts["unowned"] += 1
                else:
                    self.conflict(row, f"{self.label(row)} : possédé ici, « non possédé » dans le fichier (conservé)")
        if row.get("read"):
            self._read(row, volume_id)

    def _read(self, row, volume_id):
        if not fmt.yes(row["read"]):
            if volume_id in self.cat.reads and self.own:
                self.conflict(row, f"{self.label(row)} : lu ici, non lu dans le fichier (conservé)")
            return
        day = self.value(row, "read_at", fmt.day)
        if volume_id in self.cat.reads:
            self.fill(row, "reads", ("volume_id", volume_id), {"read_at": self.cat.reads[volume_id]}, {"read_at": day})
            return
        self.c.execute("INSERT INTO reads(volume_id, read_at, created_at) VALUES(?,?,?)", (volume_id, day, self.now))
        self.imported_reads[volume_id] = self.now
        self.cat.reads[volume_id] = day
        self.reads_changed.add(self.cat.volumes[volume_id]["edition_id"])
        self.counts["reads"] += 1

    def own_volume(self, row, volume_id):
        """Possession du premier exemplaire. False si le tome a été retiré ici : l'import ne le ressuscite pas."""
        cat = self.cat
        added = self.value(row, "added", fmt.day)
        if volume_id in cat.possessions:
            if volume_id in self.owned_now and added:
                self.c.execute("UPDATE local_possessions SET updated_at=? WHERE volume_id=?", (added, volume_id))
            return True
        if volume_id in cat.local_possessions and not self.options["overwrite"]:
            if volume_id not in self.seen:
                self.conflict(row, f"{self.label(row)} : retiré ou vendu ici, possédé dans le fichier (non remis)")
            self.seen[volume_id] += 0
            return False
        self.c.execute("INSERT OR REPLACE INTO local_possessions VALUES(?,1,?)", (volume_id, added or self.now))
        cat.possessions[volume_id] = added or self.now
        self.owned_now.add(volume_id)
        self.counts["owned"] += 1
        edition_id = cat.volumes[volume_id]["edition_id"]
        if not self.own and edition_id not in cat.follows and edition_id not in cat.removed_editions:
            self.c.execute("INSERT OR IGNORE INTO local_follows VALUES(?,1,?)", (edition_id, self.now))
            cat.follows[edition_id] = True
        return True

    def do_copy(self, row):
        volume_id, identifier = self.volume(row), row.get("id") or ""
        if identifier.startswith(fmt.FIRST):
            return self._first_copy(row, volume_id)
        if identifier:
            return self._extra_copy(row, volume_id, identifier)
        quantity = self.value(row, "quantity", _count) if row.get("quantity") else 1
        if not quantity:
            return None
        if quantity > 50:
            raise Skip(f"{self.label(row)} : quantité {quantity} trop grande")
        for index in range(quantity):
            self.seen[volume_id] += 1
            rank = self.seen[volume_id]
            # Prix, état et note décrivent un exemplaire : portés une seule fois quand la ligne en compte plusieurs.
            detail = row if index == 0 else {k: row[k] for k in ("_line", "series", "number", "added") if k in row}
            if rank == 1:
                self._first_copy(detail, volume_id)
            elif index == 0 and not self.options["duplicates"]:
                self.seen[volume_id] -= 1
                self.unmatched.append((row["_line"], f"{self.label(row)} : ligne répétée, non comptée comme un exemplaire de plus"))
                return None
            elif rank > 1 + self._copies(volume_id):
                self._extra_copy(detail, volume_id, stable_id("exemplaire", volume_id, rank)[len(library.LOCAL):])
            else:
                self.counts["same"] += 1
        return None

    def _copies(self, volume_id):
        return self.c.execute("SELECT COUNT(*) FROM copies WHERE volume_id=?", (volume_id,)).fetchone()[0]

    def _details(self, row):
        return {k: (row.get(k) or "")[:500] or None for k in ("condition", "special", "location", "shop", "note")}

    def _first_copy(self, row, volume_id):
        if not self.own_volume(row, volume_id):
            return
        values = {**self._details(row), "purchase_date": self.value(row, "bought", fmt.day)}
        paid = self.money(row, "paid")
        note = self.c.execute("SELECT * FROM volume_notes WHERE volume_id=?", (volume_id,)).fetchone()
        spent = ledger.paid_by_volume_one(self.c, volume_id)["first"]
        if paid is not None and spent is not None and (note is None or note["paid_price"] is None):
            # Déjà payé par la liste d'achats : un second prix compterait la même somme deux fois.
            if abs(spent - paid) >= 0.005:
                self.conflict(row, f"{self.label(row)} : payé {spent:.2f} € ici, {paid:.2f} € dans le fichier (conservé)")
            paid = None
        values["paid_price"] = paid
        if not any(v not in (None, "") for v in values.values()):
            self.counts["same"] += 1
            return
        if note is None:
            self.c.execute("INSERT INTO volume_notes(volume_id, updated_at) VALUES(?,?)", (volume_id, self.now))
        changes = self.fill(row, "volume_notes", ("volume_id", volume_id), note, values)
        if changes:
            ledger.sync_volume_note(self.c, volume_id)
            self._booked(row, "exemplaire", volume_id, "paid_price" in changes and not values["purchase_date"])

    def _booked(self, row, source, source_id, allowed):
        """Date de débit d'origine : sans elle, une somme sans date d'achat tomberait au jour de l'import."""
        day = self.value(row, "booked", fmt.day)
        if allowed and day:
            self.c.execute("UPDATE ledger SET booked_on=? WHERE source=? AND source_id=? AND kind IN ('achat','port')", (day, source, str(source_id)))

    def _extra_copy(self, row, volume_id, uid):
        status = row.get("status") or "possede"
        if status not in COPY_STATUSES:
            raise Skip(f"{self.label(row)} : statut d'exemplaire « {status} » inconnu")
        values = {**self._details(row), "paid_price": self.money(row, "paid"), "purchase_date": self.value(row, "bought", fmt.day),
                  "asking_price": self.money(row, "asking"), "channel": (row.get("channel") or "")[:120] or None}
        copy = self.c.execute("SELECT * FROM copies WHERE uid=?", (uid,)).fetchone()
        if copy is not None:
            if copy["volume_id"] != volume_id:
                raise Skip(f"{self.label(row)} : cet exemplaire est rattaché ici à un autre tome")
            if copy["status"] != status:
                self.conflict(row, f"{self.label(row)} : exemplaire « {_show(copy['status'])} » ici, « {_show(status)} » dans le fichier (conservé)")
            changes = self.fill(row, "copies", ("id", copy["id"]), copy, values)
            if changes:
                ledger.sync_copy(self.c, copy["id"])
            return
        columns = {"uid": uid, "volume_id": volume_id, "status": status, "created_at": self.value(row, "added", fmt.day) or self.now, **values}
        if not _SAFE_ID.fullmatch(uid):
            raise Skip(f"{self.label(row)} : identifiant d'exemplaire illisible")
        copy_id = self._insert("copies", columns)
        ledger.sync_copy(self.c, copy_id)
        self._booked(row, "copie", copy_id, not values["purchase_date"])
        self.counts["copies"] += 1
        if status != "vendu" and sales.active(self.c, uid):  # vendu ici, puis supprimé : il ne revient pas en stock
            sales.settle(self.c, uid)
            self.conflict(row, f"{self.label(row)} : exemplaire vendu ici (vente conservée)")

    def _insert(self, table, columns):
        columns = {k: v for k, v in columns.items() if v is not None}
        return self.c.execute(f"INSERT INTO {table}({', '.join(columns)}) VALUES({','.join('?' * len(columns))})",  # noqa: S608 - noms internes
                              tuple(columns.values())).lastrowid

    def do_box(self, row):
        cat, isbn = self.cat, self.value(row, "isbn", fmt.isbn)
        box = cat.boxes.get(row.get("id"))
        if box is None and isbn:
            same = [b for b in cat.boxes.values() if catalog_module.isbn_key(b["isbn"]) == isbn]
            box = same[0] if len(same) == 1 else None
        if box is None:
            title = (row.get("title") or "").strip()[:300]
            if not title:
                raise Skip(f"{self.label(row)} : coffret sans titre")
            edition_id = self.edition(row)
            box = next((b for b in cat.boxes.values() if b["edition_id"] == edition_id and normalize(b["title"]) == normalize(title)), None)
        if box is None:
            if not self.options["create"]:
                raise Skip(f"{self.label(row)} : coffret inconnu ici")
            try:
                numbers = sorted(library.parse_numbers(row.get("contents")))
            except ValueError as error:
                self.error(row, str(error))
                numbers = []
            box = {"id": self._free_id(row.get("id"), cat.boxes) or stable_id("coffret", edition_id, normalize(title)), "edition_id": edition_id,
                   "title": title, "numbers": "[" + ", ".join(map(str, numbers)) + "]" if numbers else None, "isbn": isbn,
                   "release_date": self.value(row, "released", fmt.day), "price": self.money(row, "list_price")}
            self._insert("boxes", box)
            cat.boxes[box["id"]] = box
            self.counts["boxes"] += 1
            self.created.append(f"{row.get('series') or ''} — {title}".strip(" —"))
        if row.get("owned") and normalize(row["owned"]) not in _NOT_OWNED:
            self._own_box(row, box["id"])

    def _own_box(self, row, box_id):
        here = self.c.execute("SELECT * FROM local_box_possessions WHERE box_id=?", (box_id,)).fetchone()
        if here is not None and not here["owned"] and not self.options["overwrite"]:
            self.conflict(row, f"{self.label(row)} : coffret retiré ici, possédé dans le fichier (non remis)")
            return
        values = {"paid_price": self.money(row, "paid"), "purchase_date": self.value(row, "bought", fmt.day), "shop": row.get("shop")}
        if box_id not in self.cat.box_possessions:
            self.c.execute("INSERT OR REPLACE INTO local_box_possessions(box_id, owned, updated_at) VALUES(?,1,?)",
                           (box_id, self.value(row, "added", fmt.day) or self.now))
            self.cat.box_possessions[box_id] = self.now
            self.counts["owned_boxes"] += 1
        elif here is None:
            if not any(values.values()):
                return
            self.c.execute("INSERT INTO local_box_possessions(box_id, owned, updated_at) VALUES(?,1,?)", (box_id, self.cat.box_possessions[box_id]))
        changes = self.fill(row, "local_box_possessions", ("box_id", box_id), here, values)
        if changes:
            ledger.sync_box(self.c, box_id)
            self._booked(row, "coffret", box_id, "paid_price" in changes and not values["purchase_date"])

    def do_loan(self, row):
        volume_id, borrower = self.volume(row), (row.get("borrower") or "").strip()[:120]
        if not borrower:
            raise Skip(f"{self.label(row)} : prêt sans emprunteur")
        lent, returned = self.value(row, "lent", fmt.day), self.value(row, "returned", fmt.day)
        found = self.c.execute("SELECT * FROM loans WHERE uid=?", (row.get("id") or "",)).fetchone()
        if found is None:
            found = next((loan for loan in self.c.execute("SELECT * FROM loans WHERE volume_id=?", (volume_id,)).fetchall()
                          if normalize(loan["borrower"]) == normalize(borrower) and (lent is None or loan["lent_at"][:10] == lent)), None)
        if found is not None:
            self.fill(row, "loans", ("id", found["id"]), {"returned_at": (found["returned_at"] or "")[:10]}, {"returned_at": returned})
            return
        copy_uid = row.get("copy_id") or None
        if copy_uid:
            copy = self.c.execute("SELECT volume_id, status FROM copies WHERE uid=?", (copy_uid,)).fetchone()
            # Un prêt rendu est de l'historique : l'exemplaire a pu être vendu ou retiré depuis.
            if copy is not None and copy["volume_id"] != volume_id or copy is None and not returned:
                raise Skip(f"{self.label(row)} : prêt d'un exemplaire inconnu pour ce tome")
            if not returned and copy["status"] != "possede":
                raise Skip(f"{self.label(row)} : prêt d'un exemplaire « {_show(copy['status'])} »")
        columns = {"uid": row.get("id") if _SAFE_ID.fullmatch(row.get("id") or "") else None, "volume_id": volume_id, "borrower": borrower,
                   "lent_at": lent or self.today, "returned_at": returned,
                   "copy_uid": copy_uid}
        self._insert("loans", columns)
        self.counts["loans"] += 1

    def do_todo(self, row):
        kind, status = row.get("nature") or "volume", row.get("status") or "a_acheter"
        if kind not in ("volume", "suggestion", "libre") or status not in TODO_STATUSES:
            raise Skip(f"{self.label(row)} : ligne d'achat de nature ou de statut inconnu")
        uid = row.get("id") or ""
        found = self.c.execute("SELECT * FROM todos WHERE uid=?", (uid,)).fetchone()
        ref = None
        if found is None and kind == "volume" and (row.get("series") or row.get("volume_id") in self.cat.volumes):
            ref = self.volume(row)
        elif found is None and kind == "suggestion":
            ref = self.editions.get(row.get("edition_id")) or (row.get("edition_id") if row.get("edition_id") in self.cat.editions else None)
        if found is None and ref:
            found = self.c.execute("SELECT * FROM todos WHERE kind=? AND ref_id=?", (kind, ref)).fetchone()
        bought = status == "achete"
        price = self.money(row, "paid" if bought else "planned")
        if found is not None:
            # Commandes et achats portent de l'argent : jamais modifiés par un import, même en mode « remplacer ».
            if found["status"] != status:
                self.conflict(row, f"{found['label']} : « {_show(found['status'])} » ici, « {_show(status)} » dans le fichier (conservé)")
            elif price is not None and abs((found["price"] or 0) - price) >= 0.005:
                self.conflict(row, f"{found['label']} : prix différent ici (conservé)")
            else:
                self.counts["same"] += 1
            return
        priority = self.value(row, "priority", _count)
        columns = {"uid": uid if _SAFE_ID.fullmatch(uid) else stable_id("achat", kind, ref or normalize(row.get("title"))), "kind": kind if ref else "libre",
                   "ref_id": ref, "label": (row.get("title") or self.label(row))[:300], "status": status, "priority": priority if priority in (1, 2, 3) else 2,
                   "price": price, "shop": row.get("shop"), "note": row.get("note"), "condition": row.get("condition"),
                   "order_ref": row.get("order_ref"), "shipping": self.money(row, "shipping"), "refund": self.money(row, "refund"),
                   "target_price": self.money(row, "target"), "created_at": self.value(row, "added", fmt.day) or self.now, "updated_at": self.now}
        for column, key in (("purchased_at", "bought"), ("refunded_at", "refunded"), ("ordered_at", "ordered"), ("expected_at", "expected"),
                            ("received_at", "received")):
            columns[column] = self.value(row, key, fmt.day)
        if self.c.execute("SELECT 1 FROM todos WHERE uid=?", (columns["uid"],)).fetchone():
            self.counts["same"] += 1
            return
        todo_id = self._insert("todos", {k: v for k, v in columns.items() if v != ""})
        ledger.sync_todo(self.c, todo_id)
        self._booked(row, "todo", todo_id, not columns["purchased_at"] and not columns["received_at"])
        self.counts["todos"] += 1

    def do_sale(self, row):
        volume_id, uid, copy_uid = self.volume(row), row.get("id") or "", row.get("copy_id") or ""
        copy = self.c.execute("SELECT * FROM copies WHERE uid=?", (copy_uid,)).fetchone()
        price, sold_at = self.money(row, "sold"), self.value(row, "sold_at", fmt.day)
        cancelled = self.value(row, "cancelled", fmt.day)
        # Exemplaire absent aussi du fichier : supprimé depuis la vente, qui reste valable et « à vérifier » (app/sales.py).
        orphan = copy is None and copy_uid not in self.listed_copies
        if not orphan and (copy is None or copy["volume_id"] != volume_id):
            raise Skip(f"{self.label(row)} : vente sans son exemplaire")
        known = self.c.execute("SELECT * FROM sales WHERE uid=?", (uid,)).fetchone()
        if known is not None:
            if (known["price"] is None) != (price is None) or abs((known["price"] or 0) - (price or 0)) >= 0.005:
                self.conflict(row, f"{self.label(row)} : prix de vente différent ici (conservé)")
            elif bool(known["cancelled_at"]) != bool(cancelled):
                self.conflict(row, f"{self.label(row)} : vente annulée d'un seul côté (conservée telle quelle ici)")
            else:
                self.counts["same"] += 1
            return
        if not _SAFE_ID.fullmatch(uid) or not _SAFE_ID.fullmatch(copy_uid):
            raise Skip(f"{self.label(row)} : vente sans identifiant")
        if not cancelled and (not orphan and copy["status"] != "vendu" or sales.active(self.c, copy_uid)):
            self.conflict(row, f"{self.label(row)} : exemplaire en stock ou déjà vendu autrement ici (vente non importée)")
            return
        self._insert("sales", {"uid": uid, "copy_uid": copy_uid, "volume_id": volume_id, "price": price, "fees": self.money(row, "fees") or 0,
                               "channel": row.get("channel") or None, "sold_at": sold_at, "previous_status": "possede",
                               "created_at": self.value(row, "added", fmt.day) or self.now, "cancelled_at": cancelled})
        self.counts["sales"] += 1
        if not cancelled:  # une vente annulée ne dit rien de l'état actuel de l'exemplaire
            sales.settle(self.c, copy_uid)

    def do_expense(self, row):
        kind, amount = row.get("nature") or "achat", self.money(row, "amount", signed=True)
        if kind not in ledger.KINDS or amount is None:
            raise Skip(f"{self.label(row)} : dépense sans montant ou de nature inconnue")
        amount = -abs(amount) if kind == "remboursement" else abs(amount)
        volume_id = self.volume(row) if row.get("series") else None
        day = self.value(row, "booked", fmt.day)
        uid = row.get("id") or ""
        if not _SAFE_ID.fullmatch(uid):
            self.seen[(kind, amount, day, row.get("title"))] += 1
            uid = stable_id("depense", kind, amount, day, normalize(row.get("title")), self.seen[(kind, amount, day, row.get("title"))])
        known = self.c.execute("SELECT * FROM ledger WHERE uid=?", (uid,)).fetchone()
        if known is not None:
            if abs(known["amount"] - amount) >= 0.005:
                self.conflict(row, f"{self.label(row)} : montant différent ici (conservé)")
            else:
                self.counts["same"] += 1
            return
        ledger._put(self.c, "manuel", uid, kind, amount, day, volume_id=volume_id, shop=row.get("shop") or None, label=row.get("title") or None)
        self.c.execute("UPDATE ledger SET uid=? WHERE source='manuel' AND source_id=? AND kind=?", (uid, uid, kind))
        self.counts["expenses"] += 1


def _count(text):
    text = re.sub(r"[.,]0+$", "", (text or "").strip())
    if not text:
        return None
    if not text.isdigit() or int(text) > 1_000_000:
        raise fmt.Invalid(f"nombre illisible « {text} »")
    return int(text)


def _show(value):
    return fmt.amount_text(value) if isinstance(value, float) else str(value).replace("_", " ")

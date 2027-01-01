"""Déplacer des séries d'une collection à une autre, avec tout ce qui leur est attaché.

Les fiches sont celles de l'échange entre appareils (app/records.py) : leurs clés ne dépendent pas de la base, et `apply`
refait le registre des dépenses. Partent avec la série : possessions, doubles, notes, lectures, prêts, ventes, achats et
commandes, listes, corrections, couvertures. Le nom et la voie du personnage appartiennent à la collection : ils restent.

Si la série est déjà dans l'autre collection, les deux se réunissent sans rien perdre : un tome possédé des deux côtés
y devient un double, une note déjà saisie là-bas est gardée, une dépense en trop devient une ligne saisie à la main.

Les deux bases sont écrites ensemble ou pas du tout, sauf coupure entre les deux validations : la série serait alors des deux
côtés, jamais perdue. Une copie de chacune est faite juste avant."""
import hashlib
import json
import shutil
from collections import Counter, defaultdict

from . import backup, catalog as catalog_module, covers, db, library, records, timeutil

MAX_SERIES = 5000
ORDERED = ("commande", "precommande")
_URGENCY = {"commande": 3, "precommande": 3, "a_acheter": 2}  # deux articles pour le même tome : le plus engagé reste
IMPORTS = "character_imports"  # lectures importées, sans date dans le parcours (app/catalog.py)
# Données de la personne : quittent la collection d'origine. Le reste est du catalogue ou du cache : copié, et retiré de
# l'origine seulement si la série a été créée dans l'application (personne d'autre ne la citera de nouveau).
PERSONAL = ("local_follows", "local_possessions", "local_box_possessions", "series_personal", "volume_notes", "edition_prices", "reads",
            "reading", "reading_queue", "loans", "copies", "sales", "todos", "list_items", "ledger", "budgets")
COPIED = ("types", "kinds", "publishers", "jobs", "authors", "official_prices", "book_info")
SHEETS = ("series", "editions", "volumes", "boxes", "tasks", "external_ids", "overrides", "prices", "price_history", "series_info",
          "new_editions", "dismissed", "source_decisions")
FLAGS = ("favorite", "wish")  # oui d'un côté suffit


class Refused(ValueError):
    """Message affiché tel quel ; rien n'a été écrit."""


class Changed(Refused):
    """L'une des collections a changé depuis l'aperçu."""


def _all(connection):
    parents = records._parents(connection)
    return {t: {k: c for k, _, c in records.rows(connection, t, parents)} for t in (*COPIED, *SHEETS, *PERSONAL, "lists", "follows", "possessions",
                                                                                 "box_possessions")}


class _Scope:
    """Ce que désignent ces séries dans une collection."""

    def __init__(self, found, series):
        self.series = set(series) & set(found["series"])
        self.editions = {k for k, c in found["editions"].items() if c["series_id"] in self.series}
        self.volumes = {k for k, c in found["volumes"].items() if c["edition_id"] in self.editions}
        self.boxes = {k for k, c in found["boxes"].items() if c["edition_id"] in self.editions}
        self.by_kind = {"series": self.series, "edition": self.editions, "volume": self.volumes, "box": self.boxes}
        self.any = self.series | self.editions | self.volumes | self.boxes
        self.home = {**{s: s for s in self.series}, **{e: found["editions"][e]["series_id"] for e in self.editions}}  # élément → sa série
        self.home.update({k: self.home[found[t][k]["edition_id"]] for t, keys in (("volumes", self.volumes), ("boxes", self.boxes)) for k in keys})
        self.todos = {k for k, c in found["todos"].items() if c["ref_id"] and c["ref_id"] in (self.volumes if c["kind"] == "volume" else self.any)}

    def has(self, table, key, content):
        if table in ("series", "editions", "volumes", "boxes"):
            return key in {"series": self.series, "editions": self.editions, "volumes": self.volumes, "boxes": self.boxes}[table]
        if table == "todos":
            return key in self.todos
        if table == "ledger":
            return content["volume_id"] in self.volumes or content["box_id"] in self.boxes or (content["source"] == "todo" and content["source_id"] in self.todos)
        if table == "budgets":
            return content["scope"] == "series" and content["scope_id"] in self.series
        if table in ("external_ids", "overrides"):
            return content["entity_id"] in self.by_kind.get(content["entity"], ())
        if table == "dismissed":
            return content["kind"] != catalog_module.COLLECTION_REMOVED and content["ref_id"] in self.any
        if table in ("source_decisions", "list_items"):
            return content["ref_id"] in self.any
        for column, known in (("volume_id", self.volumes), ("edition_id", self.editions), ("box_id", self.boxes), ("series_id", self.series)):
            if column in content:
                return content[column] in known
        return False

    def owned(self, found, enabled):
        """{tome: date}, comme app/catalog.py : source active, puis saisies locales prioritaires."""
        return _effective(found["possessions"] if enabled else {}, found["local_possessions"], self.volumes)

    def owned_boxes(self, found, enabled):
        return _effective(found["box_possessions"] if enabled else {}, found["local_box_possessions"], self.boxes)


def _effective(mirror, local, scope):
    result = {k: c["created_at"] for k, c in mirror.items() if k in scope}
    for key, content in local.items():
        if key in scope and content["owned"]:
            result.setdefault(key, content["updated_at"])
        elif key in scope:
            result.pop(key, None)
    return result


def _filled(mine, theirs):
    """Une fiche présente des deux côtés : celle d'arrivée, complétée là où elle est vide."""
    merged, _ = records.merge(None, mine, theirs)
    for flag in FLAGS:
        if flag in merged and (mine.get(flag) or theirs.get(flag)):
            merged[flag] = max(mine.get(flag) or 0, theirs.get(flag) or 0)
    return merged


def _name(table, content):
    return catalog_module.normalize((catalog_module.author_label(content) if table == "authors" else content["title"]) or "")


class _Plan:
    """Écritures des deux côtés. Rien n'est lu ni écrit ailleurs que dans les fiches déjà chargées."""

    def __init__(self, source, target, here, there, asked):
        self.here, self.there = here, there
        self.on = [db.get_meta(c, "mangacollec_disabled") != "1" for c in (source, target)]
        self.hidden = [{r[0] for r in c.execute("SELECT ref_id FROM dismissed WHERE kind=?", (catalog_module.COLLECTION_REMOVED,))} for c in (source, target)]
        unknown = [s for s in asked if s not in here["series"] or s in self.hidden[0]]
        if unknown:
            raise Refused("Une de ces séries n'est plus dans la collection.")
        self.blocked = self._blocked(asked)
        self.series = [s for s in asked if s not in self.blocked]
        self.mine, self.theirs = _Scope(here, self.series), _Scope(there, self.series)
        self.owned, self.known = self.mine.owned(here, self.on[0]), self.theirs.owned(there, self.on[1])
        self.twice = set(self.owned) & set(self.known)
        self.arriving = {t: {k: dict(c) for k, c in here[t].items() if self.mine.has(t, k, c)} for t in (*SHEETS, *PERSONAL)}
        self.leaving = {t: list(items) for t, items in self.arriving.items()}
        self.writes = defaultdict(dict)
        self._catalog()
        self._possessions()
        self._second_copies()
        self._purchases()
        self._lists()
        self._merge()
        self._departure()

    def _title(self, series_id):
        return self.here["series"][series_id]["title"] or "Sans titre"

    def _blocked(self, asked):
        """Ce qui ne peut pas se réunir sans perdre quelque chose : la série reste, avec la raison."""
        mine, theirs = _Scope(self.here, asked), _Scope(self.there, asked)
        boxes = set(mine.owned_boxes(self.here, self.on[0])) & set(theirs.owned_boxes(self.there, self.on[1]))
        orders = [self.here["todos"][k]["ref_id"] for k in mine.todos if k in self.there["todos"]
                  and self.here["todos"][k]["status"] in ORDERED and self.there["todos"][k]["status"] in ORDERED]
        result = {mine.home[k]: "le même tome est commandé des deux côtés" for k in orders}
        result.update({mine.home[k]: "le même coffret est possédé des deux côtés" for k in boxes})
        return result

    def _catalog(self):
        here, used = self.here, defaultdict(set)
        for content in self.arriving["series"].values():
            used["types"].add(content["type_id"])
            used["kinds"].update(json.loads(content["kinds_ids"] or "[]"))
        used["publishers"] = {c["publisher_id"] for c in self.arriving["editions"].values()}
        for content in self.arriving["tasks"].values():
            used["authors"].add(content["author_id"])
            used["jobs"].add(content["job_id"])
        isbns = {catalog_module.isbn_key(c["isbn"]) for t in ("volumes", "boxes") for c in self.arriving[t].values()} - {""}
        for table in COPIED:
            for key, content in here[table].items():
                if (catalog_module.isbn_key(key) in isbns if table in ("official_prices", "book_info") else key in used[table]) and key not in self.there[table]:
                    self.writes[table][key] = content
        # Même éditeur, type ou auteur sous un autre identifiant là-bas : c'est le sien qui sert, pas de doublon.
        for table, owner, column in (("types", "series", "type_id"), ("publishers", "editions", "publisher_id"), ("jobs", "tasks", "job_id"), ("authors", "tasks", "author_id")):
            known = {_name(table, c): k for k, c in self.there[table].items()}
            same = {k: known[_name(table, c)] for k, c in self.writes[table].items() if _name(table, c) in known}
            for key in same:
                del self.writes[table][key]
            for content in self.arriving[owner].values():
                content[column] = same.get(content[column], content[column])

    def _possessions(self):
        """Ce qui vient d'une source connectée devient une saisie : l'autre collection n'a pas forcément cette source."""
        self.arriving["local_possessions"] = {v: {"volume_id": v, "owned": 1, "updated_at": at} for v, at in self.owned.items()}
        follows = self.arriving["local_follows"]
        if self.on[0]:
            for key, content in self.here["follows"].items():
                if key in self.mine.editions:
                    follows.setdefault(key, {"edition_id": key, "following": int(bool(content["following"])), "updated_at": None})
        boxes = self.arriving["local_box_possessions"]
        for key, at in self.mine.owned_boxes(self.here, self.on[0]).items():
            boxes.setdefault(key, {"box_id": key, "owned": 1, "updated_at": at, "paid_price": None, "purchase_date": None, "shop": None})

    def _by_hand(self, line):
        """Dépense gardée sans sa fiche d'origine, à la même date."""
        name = hashlib.sha256(f"{line['source']}|{line['source_id']}|{line['volume_id']}|{line['created_at']}|{line['amount']}".encode()).hexdigest()
        number = next(n for n in (name[i:i + 16] for i in range(49)) if f"manuel|{n}|{line['kind']}" not in self.there["ledger"])
        volume = self.here["volumes"].get(line["volume_id"]) or self.there["volumes"].get(line["volume_id"]) or {}
        edition = self.here["editions"].get(volume.get("edition_id")) or {}
        label = line["label"] or (f"{self._title(edition['series_id'])} t.{volume['number']}" if edition else None)
        self.writes["ledger"][f"manuel|{number}|{line['kind']}"] = {**line, "source": "manuel", "source_id": number, "label": label}

    def _second_copies(self):
        """Tome possédé des deux côtés : le premier exemplaire d'ici devient un double là-bas, avec son prix, son état et ses prêts."""
        ledger, notes = self.arriving["ledger"], self.arriving["volume_notes"]
        for volume in sorted(self.twice):
            self.arriving["local_possessions"].pop(volume)
            note, line = notes.pop(volume, {}), ledger.pop(f"exemplaire|{volume}|achat", None)
            seed = f"{volume}|{note.get('updated_at')}|{self.owned[volume]}"
            uid = next(u for u in (hashlib.sha256(f"{seed}|{n}".encode()).hexdigest()[:32] for n in range(10_000)) if u not in self.there["copies"] and u not in self.here["copies"])
            # Prix venu de la liste d'achats : la dépense part à part (_purchases), elle ne compte pas deux fois.
            self.arriving["copies"][uid] = {
                "volume_id": volume, **{k: note.get(k) for k in ("condition", "location", "purchase_date", "shop", "special", "note")},
                "paid_price": note.get("paid_price") if line else None, "status": "possede", "created_at": self.owned[volume] or note.get("updated_at") or timeutil.now_iso(),
                "asking_price": None, "channel": None}
            if line:
                ledger[f"copie|{uid}|achat"] = {**line, "source": "copie", "source_id": uid}
            for loan in self.arriving["loans"].values():
                if loan["volume_id"] == volume and not loan["copy_uid"]:
                    loan["copy_uid"] = uid

    def _purchases(self):
        """Deux achats du même tome : chaque dépense reste comptée, une fois."""
        ledger, todos, theirs = self.arriving["ledger"], self.arriving["todos"], self.there
        priced = {c["volume_id"] for c in theirs["ledger"].values() if c["source"] == "exemplaire"}
        listed = {c["volume_id"] for c in theirs["ledger"].values() if c["source"] == "todo" and c["kind"] == "achat"}

        def detach(lines, origin, keep=None):
            for key in [k for k, c in lines.items() if c["source"] == "todo" and c["source_id"] == origin]:
                self._by_hand(lines[key] if keep is None else theirs["ledger"][key])
                if keep is None:
                    lines.pop(key)
                else:
                    self.writes["ledger"][key] = None

        for key, content in list(todos.items()):
            other = theirs["todos"].get(key)
            volume = content["ref_id"] if content["kind"] == "volume" else None
            if other and _URGENCY.get(content["status"], 1) > _URGENCY.get(other["status"], 1):  # le leur est terminé, le nôtre est en cours
                detach(theirs["ledger"], key, keep=True)
                self.writes["todos"][key] = {**content, "created_at": other["created_at"]}
                todos.pop(key)
            elif other or (content["status"] == "achete" and volume in priced):
                detach(ledger, key)
                todos.pop(key)
        for key in [k for k, c in ledger.items() if c["source"] == "exemplaire" and (c["volume_id"] in priced or c["volume_id"] in listed)]:
            line = ledger.pop(key)
            self._by_hand(line)
            self.arriving["volume_notes"][line["volume_id"]]["paid_price"] = None
        for key in [k for k, c in ledger.items() if c["source"] == "coffret" and k in theirs["ledger"]]:
            self._by_hand(ledger.pop(key))
            self.arriving["local_box_possessions"][key.split("|")[1]]["paid_price"] = None

    def _lists(self):
        """Favoris et listes : même nom, même liste ; sinon elle est créée."""
        known = {(c["kind"], c["name"]): k for k, c in self.there["lists"].items()}
        place = max((c["position"] for c in self.there["lists"].values()), default=-1)
        moved = {}
        for content in self.arriving["list_items"].values():
            origin = self.here["lists"][content["list"]]
            uid = content["list"] if content["list"] in self.there["lists"] else known.get((origin["kind"], origin["name"]))
            if uid is None:
                uid = known[(origin["kind"], origin["name"])] = content["list"]
                place += 1
                self.writes["lists"][uid] = {**origin, "position": place}
            moved[f"{uid}|{content['ref_kind']}|{content['ref_id']}"] = {**content, "list": uid}
        self.arriving["list_items"] = moved
        last = max((c["position"] for c in self.there["reading_queue"].values()), default=0)
        for content in sorted(self.arriving["reading_queue"].values(), key=lambda c: c["position"]):
            last += 1
            content["position"] = last

    def _merge(self):
        for table, items in self.arriving.items():
            for key, content in items.items():
                other = self.there[table].get(key)
                if other is None:
                    self.writes[table][key] = content
                elif table == "local_possessions":  # elle y était notée « pas possédée »
                    self.writes[table][key] = content
                elif table == "local_follows":
                    if other["following"] < 0:
                        self.writes[table][key] = content
                elif table == "reading":
                    self.writes[table][key] = {**other, "read_upto": max(other["read_upto"], content["read_upto"])}
                elif table == "local_box_possessions":
                    self.writes[table][key] = {**_filled(content, other), "owned": max(content["owned"], other["owned"])}
                elif table in ("series_personal", "volume_notes", "edition_prices", "overrides", "series_info") or key.startswith(records.LOCAL):
                    self.writes[table][key] = _filled(content, other)
                # Ailleurs (catalogue d'une source, prix relevés, lectures, dépense déjà là) : la fiche d'arrivée vaut celle d'ici.
        # Série retirée là-bas par le passé : elle revient, avec ce qui arrive.
        for key, content in self.there["local_follows"].items():
            if key in self.theirs.editions and content["following"] < 0 and key not in self.writes["local_follows"] and self.theirs.home[key] in self.hidden[1]:
                self.writes["local_follows"][key] = None
        for table in list(self.writes):
            self.writes[table] = {k: c for k, c in self.writes[table].items() if c is None or c != self.there[table].get(k)}

    def _departure(self):
        here, self.gone = self.here, defaultdict(dict)
        local = _Scope(here, [s for s in self.series if library.is_local(s)])
        for table, keys in self.leaving.items():
            for key in keys:
                if table in PERSONAL or local.has(table, key, here[table][key]):
                    self.gone[table][key] = None
        # Série citée par une source : elle reviendrait à la prochaine lecture. Ses tomes sont marqués partis, elle est masquée.
        now, self.hide = timeutil.now_iso(), set()
        held, boxes = set(here["possessions"]) & self.mine.volumes, set(here["box_possessions"]) & self.mine.boxes
        self.hide.update(self.mine.home[k] for k in held | boxes | (set(here["follows"]) & self.mine.editions))
        self.gone["local_possessions"].update({v: {"volume_id": v, "owned": 0, "updated_at": now} for v in held})
        self.gone["local_box_possessions"].update({b: {"box_id": b, "owned": 0, "updated_at": now, "paid_price": None, "purchase_date": None, "shop": None} for b in boxes})

    # ---- résultat
    def check(self):
        """Empreinte de tout ce qui serait écrit : l'aperçu confirmé doit être celui qui est appliqué."""
        both = [{t: {k: c and records.fingerprint(c) for k, c in items.items()} for t, items in side.items() if items} for side in (self.writes, self.gone)]
        return hashlib.sha256(json.dumps([both, sorted(self.hide), self.blocked], sort_keys=True).encode()).hexdigest()[:16]

    def report(self):
        moved, here = self.mine, self.here
        orders = Counter(here["todos"][k]["status"] in ORDERED for k in moved.todos)
        followed = {k for t in ("local_follows", *(["follows"] if self.on[1] else [])) for k, c in self.there[t].items() if k in self.theirs.editions and c["following"] > 0}
        present = {self.theirs.home[k] for k in {*self.known, *followed}}  # déjà dans l'autre collection
        copies = [c for c in here["copies"].values() if c["volume_id"] in moved.volumes and c["status"] != "vendu"]
        return {"series": len(self.series), "volumes": len(self.owned), "copies": len(copies), "read": sum(k in moved.volumes for k in here["reads"]),
                "loans": sum(c["volume_id"] in moved.volumes and not c["returned_at"] for c in here["loans"].values()),
                "orders": orders[True], "listed": sum(here["todos"][k]["status"] == "a_acheter" for k in moved.todos),
                "purchases": sum(c["kind"] == "achat" for c in (here["ledger"][k] for k in self.leaving["ledger"])),
                "sales": sum(c["volume_id"] in moved.volumes and not c["cancelled_at"] for c in here["sales"].values()),
                "joined": sorted(self._title(s) for s in present - self.hidden[1]),
                "doubles": len(self.twice), "blocked": [{"id": s, "title": self._title(s), "reason": why} for s, why in self.blocked.items()],
                "check": self.check()}


def _apply(connection, before, changes):
    expected = {t: {k: records.fingerprint(before[t][k]) for k in items if k in before[t]} for t, items in changes.items()}
    skipped = records.apply(connection, changes, expected)
    if skipped:
        raise Refused("Une fiche de cette série est incomplète : rien n'a été déplacé.")


def _imports(source, target, volumes):
    """Lectures importées : elles restent sans date dans le parcours."""
    mine, theirs = (db.get_setting(c, IMPORTS) or {} for c in (source, target))
    moved = {v: at for v, at in mine.items() if v in volumes}
    if moved:
        db.set_setting(target, IMPORTS, {**moved, **theirs})
        db.set_setting(source, IMPORTS, {v: at for v, at in mine.items() if v not in moved})


def _cover_files(origin, target, writes):
    """Couvertures choisies par la personne : le fichier suit la fiche."""
    names = {n[len(covers.PREFIX):] for t, column in (("volumes", "image_url"), ("overrides", "value")) for c in writes.get(t, {}).values()
             if c and isinstance(n := c[column], str) and n.startswith(covers.PREFIX)}
    with db.use(origin):
        files = [found for found in map(covers.path_of, sorted(names)) if found]
    with db.use(target):
        folder = covers.directory()
    folder.mkdir(parents=True, exist_ok=True) if files else None
    for path in files:
        if not (folder / path.name).exists():
            shutil.copyfile(path, folder / path.name)
    return names


def move(origin, target, series, check=None):
    """Sans `check` : ce qui se passerait. Avec celui de l'aperçu : le fait, ou `Changed` si une collection a bougé depuis."""
    series = list(dict.fromkeys(series))
    with db.LOCK:  # rien d'autre n'écrit entre les copies, la vérification et l'écriture
        if check is None:
            return _run(origin, target, series, None)
        for collection in (origin, target):
            with db.use(collection):
                backup.snapshot("avant-deplacement", keep=3)
        return _run(origin, target, series, check)


def _run(origin, target, series, check):
    with db.use(origin), db.session() as source:
        with db.use(target), db.session() as destination:
            here, there = _all(source), _all(destination)
            plan = _Plan(source, destination, here, there, series)
            report = plan.report()
            if check is None:
                return report
            if check != report["check"]:
                raise Changed("Une des collections a changé depuis l'aperçu : vérifiez-le de nouveau.")
            if not plan.series:
                raise Refused("Aucune de ces séries ne peut être déplacée.")
            files = _cover_files(origin, target, plan.writes)
            _apply(destination, there, plan.writes)
            destination.executemany("DELETE FROM dismissed WHERE kind=? AND ref_id=?", [(catalog_module.COLLECTION_REMOVED, s) for s in plan.series])
            destination.executemany("INSERT OR IGNORE INTO notified VALUES(?,?,?)", [
                tuple(r) for r in source.execute("SELECT volume_id, kind, sent_at FROM notified") if r[0] in plan.mine.volumes])  # pas d'alerte déjà envoyée
            _imports(source, destination, plan.mine.volumes)
            _apply(source, here, plan.gone)
            source.executemany("INSERT OR IGNORE INTO dismissed VALUES(?,?)", [(catalog_module.COLLECTION_REMOVED, s) for s in plan.hide])
    with db.use(origin), db.session() as source:
        unused = files - covers.referenced(source)
        for name in unused:
            covers.discard(covers.PREFIX + name)
    return report

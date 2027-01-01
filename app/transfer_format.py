"""Format de fichier décrit par l'utilisateur : lire le CSV d'un autre logiciel sans associer ses colonnes à la main.

La description est un texte court, une ligne par règle (docs/ECHANGES.md, « Décrire un format »). `compile` la vérifie et
dit la ligne fautive ; `apply` lit le fichier d'après elle et rend le tableau attendu par transfer.py : une colonne par champ.
Ce qui ne suit pas la description est signalé, jamais deviné."""
import re
from datetime import datetime

from . import catalog as catalog_module, transfer_csv as fmt

MAX_TEXT = 8000
SEPARATORS = {"point virgule": ";", "virgule": ",", "tabulation": "\t", "barre": "|"}
ENCODINGS = {"utf 8": "utf-8-sig", "windows 1252": "cp1252", "ansi": "cp1252", "iso 8859 1": "latin-1", "latin 1": "latin-1", "utf 16": "utf-16"}
_DATE = {"JJ": "%d", "MM": "%m", "AAAA": "%Y", "AA": "%y"}
_DATE_FIELDS = ("released", "added", "read_at", "bought", "lent")
_COLUMN = re.compile(r"colonne (\d{1,3})")
_normal = catalog_module.normalize


def _on(value):
    key = _normal(value)
    if key not in ("oui", "non"):
        raise ValueError("répondez oui ou non")
    return key == "oui"


def _names(fields):
    """Noms acceptés pour chaque champ : son intitulé, sans la parenthèse, ses autres noms et son identifiant."""
    names = {}
    for field, (label, aliases) in fields.items():
        for name in (field, label, label.split("(")[0], *aliases):
            names.setdefault(_normal(name), field)
    return names


def _pattern(text, names):
    """« {série} - Tome {tome} » -> (expression, [champs]). `{}` : partie à ignorer."""
    parts, found = [], []
    for piece in re.split(r"(\{[^{}]*\})", text):
        if not piece.startswith("{"):
            # Espaces du modèle : autant que le fichier en met.
            parts.append(r"\s+".join(re.escape(x) for x in re.split(r"\s+", piece)))
            continue
        name = piece[1:-1].strip()
        if not name:
            parts.append(".*?")
            continue
        field = names.get(_normal(name))
        if not field:
            raise ValueError(f"champ inconnu « {name} »")
        if field in found:
            raise ValueError(f"le champ « {name} » est cité deux fois")
        found.append(field)
        parts.append(r"(\d+(?:[.,]\d+)?)" if field == "number" else "(.+?)")
    if not found:
        raise ValueError("aucun champ entre accolades")
    return re.compile("".join(parts), re.I), found


def compile(text, fields):  # noqa: A001 - même sens que re.compile
    """Description vérifiée. ValueError avec le numéro de la ligne fautive."""
    text = text or ""
    if len(text) > MAX_TEXT:
        raise ValueError(f"Description trop longue : {MAX_TEXT} caractères au maximum.")
    names, used = _names(fields), {}
    spec = {"separator": None, "encoding": None, "header": True, "skip": 0, "dates": None, "owned_if": None, "read_if": None,
            "default_owned": True, "columns": []}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        try:
            if "=" in line:
                column, target = (x.strip() for x in line.rsplit("=", 1))
                if not column or not target:
                    raise ValueError("écrivez « Colonne du fichier = Champ »")
                if "{" in target:
                    pattern, found = _pattern(target, names)
                else:
                    pattern, field = None, names.get(_normal(target))
                    if not field:
                        raise ValueError(f"champ inconnu « {target} »")
                    found = [field]
                for field in found:
                    if field in used:
                        raise ValueError(f"« {fields[field][0]} » est déjà donné à la ligne {used[field]}")
                    used[field] = number
                spec["columns"].append({"column": column, "shape": target, "pattern": pattern, "fields": found})
            elif ":" in line:
                _setting(spec, *(x.strip() for x in line.split(":", 1)))
            else:
                raise ValueError("ni « Colonne = Champ », ni « réglage : valeur »")
        except ValueError as error:
            raise ValueError(f"Ligne {number} : {error}.") from error
    if "series" not in used and "isbn" not in used:
        raise ValueError("Indiquez au moins la colonne de la série ou celle de l'ISBN.")
    return spec


def _setting(spec, name, value):
    key = _normal(name)
    if key == "separateur":
        spec["separator"] = SEPARATORS.get(_normal(value)) or (value if value in (";", ",", "|") else None)
        if not spec["separator"]:
            raise ValueError("séparateur inconnu : point-virgule, virgule, tabulation ou barre")
    elif key == "encodage":
        spec["encoding"] = ENCODINGS.get(_normal(value))
        if not spec["encoding"]:
            raise ValueError("encodage inconnu : UTF-8, Windows-1252, ISO-8859-1 ou UTF-16")
    elif key in ("en tetes", "en tete"):
        spec["header"] = _on(value)
    elif key == "lignes a ignorer":
        if not re.fullmatch(r"\d{1,2}", value):
            raise ValueError("donnez un nombre de lignes, 99 au maximum")
        spec["skip"] = int(value)
    elif key == "dates":
        pieces = re.split(r"(AAAA|AA|MM|JJ)", value.upper())
        tokens = [p for p in pieces if p in _DATE]
        if sorted(t[0] for t in tokens) != ["A", "J", "M"] or any(re.search(r"[\w%]", p) for p in pieces if p not in _DATE):
            raise ValueError("date à décrire avec JJ, MM et AAAA (ou AA), par exemple JJ/MM/AAAA")
        spec["dates"] = ("".join(_DATE.get(p, p) for p in pieces), value.upper())
    elif key in ("possede si", "lu si"):
        values = {_normal(v) or v.strip() for v in value.split(",") if v.strip()}
        if not values:
            raise ValueError("donnez au moins une valeur")
        spec["owned_if" if key == "possede si" else "read_if"] = values
    elif key == "tous possedes":
        spec["default_owned"] = _on(value)
    else:
        raise ValueError(f"réglage inconnu « {name} »")


def _place(column, headers):
    """Rang de la colonne citée : son nom exact, puis sans tenir compte des accents ni de la casse, puis « colonne N »."""
    if column in headers:
        return headers.index(column)
    close = [i for i, h in enumerate(headers) if _normal(h) and _normal(h) == _normal(column)]
    if len(close) == 1:
        return close[0]
    if len(close) > 1:
        raise ValueError(f"Plusieurs colonnes ressemblent à « {column} » dans ce fichier : écrivez son nom exact.")
    found = _COLUMN.fullmatch(_normal(column))
    if found and 1 <= int(found[1]) <= len(headers):
        return int(found[1]) - 1
    raise ValueError(f"La colonne « {column} » du format n'est pas dans ce fichier. Colonnes lues : {', '.join(headers[:30])}.")


def apply(content, spec, fields):
    """(intitulés des champs, champs, lignes, erreurs, colonnes non reprises, avertissements)."""
    headers, rows, warnings = fmt.read(content, delimiter=spec["separator"], encoding=spec["encoding"], header=spec["header"], skip=spec["skip"])
    places = [(_place(c["column"], headers), c) for c in spec["columns"]]
    order = [field for _, c in places for field in c["fields"]]
    result, errors = [], []
    for line, cells in rows:
        row, refused = {}, False
        for index, column in places:
            text = fmt.unprotect(str(cells[index])).strip() if index < len(cells) else ""
            if column["pattern"] is None:
                row[column["fields"][0]] = text
            elif text:
                found = column["pattern"].fullmatch(text)
                if not found:
                    errors.append((line, f"« {text[:80]} » ne suit pas la forme {column['shape']}, ligne non importée"))
                    refused = True
                    break
                row.update(zip(column["fields"], (g.strip() for g in found.groups())))
        if refused:
            continue
        for field, wanted in (("owned", spec["owned_if"]), ("read", spec["read_if"])):
            if wanted and row.get(field) is not None:
                row[field] = "oui" if (_normal(row[field]) or row[field]) in wanted else "non"
        if spec["dates"]:
            for field in _DATE_FIELDS:
                if row.get(field):
                    try:
                        row[field] = datetime.strptime(row[field], spec["dates"][0]).date().isoformat()
                    except ValueError:
                        errors.append((line, f"date illisible « {row[field][:40]} » ({spec['dates'][1]} attendu)"))
                        row[field] = ""
        result.append((line, [row.get(field, "") for field in order]))
    taken = {index for index, _ in places}
    return [fields[f][0] for f in order], order, result, errors, [h for i, h in enumerate(headers) if i not in taken], warnings

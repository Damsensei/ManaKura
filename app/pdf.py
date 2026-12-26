"""PDF minimal (A4, texte et liens cliquables), sans dépendance : une liste à lire ou à imprimer.

Polices standard Helvetica (aucun fichier à embarquer), encodage WinAnsi (cp1252) : les accents
français passent, un caractère absent (macron, kana) perd son accent ou devient « ? »."""
import re
import unicodedata

WIDTH, HEIGHT, MARGIN = 595, 842, 50
_REGULAR = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
            556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
            556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
            556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
            500, 500, 500, 334, 260, 334, 584]
_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
         556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722,
         611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556,
         611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778,
         556, 556, 500, 389, 280, 389, 584]


def _clean(text):
    """Texte imprimable en cp1252, sans caractère de contrôle."""
    out = []
    for char in re.sub(r"\s+", " ", str(text)).strip():
        try:
            char.encode("cp1252")
        except UnicodeEncodeError:
            char = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
            char = char.encode("cp1252", "replace").decode("cp1252")
        out.append(char)
    return "".join(c for c in "".join(out) if c.isprintable() or c == "\xa0")


def text_width(text, size, bold=False):
    """Largeur en points (accents : largeur de la lettre de base ; autres signes : largeur moyenne)."""
    table, total = (_BOLD if bold else _REGULAR), 0
    for char in text:
        code = ord(unicodedata.normalize("NFKD", char)[0])
        total += table[code - 32] if 32 <= code <= 126 else 600
    return total * size / 1000


def wrap(text, size, width, bold=False):
    lines, line = [], ""
    for word in _clean(text).split(" "):
        while text_width(word, size, bold) > width:  # mot plus long que la ligne (adresse) : coupé
            cut = len(word)
            while cut > 1 and text_width(word[:cut], size, bold) > width:
                cut -= 1
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:cut])
            word = word[cut:]
        trial = f"{line} {word}".strip()
        if line and text_width(trial, size, bold) > width:
            lines.append(line)
            trial = word
        line = trial
    return lines + [line] if line else lines


def _literal(text):
    raw = text.encode("cp1252", "replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


class Document:
    """Écriture de haut en bas, avec saut de page automatique."""

    def __init__(self, title):
        self.title, self.pages = _clean(title), []
        self._new_page()

    def _new_page(self):
        self.pages.append({"ops": [], "links": []})
        self.y = HEIGHT - MARGIN

    def ensure(self, height):
        """Saut de page si le bloc à venir ne tient pas (évite de couper un article en deux)."""
        if self.y - height < MARGIN and self.y < HEIGHT - MARGIN:
            self._new_page()

    def _draw(self, x, text, size, bold, color):
        self.pages[-1]["ops"].append(b"BT /F%d %d Tf %s rg %d %d Td %s Tj ET" % (
            2 if bold else 1, size, " ".join(f"{c:.2f}" for c in color).encode(), round(x), round(self.y), _literal(text)))

    def text(self, value, size=10, bold=False, color=(0.1, 0.1, 0.15)):
        for line in wrap(value, size, WIDTH - 2 * MARGIN, bold):
            self.ensure(size * 1.4)
            self.y -= size * 1.4
            self._draw(MARGIN, line, size, bold, color)

    def links(self, items, size=10):
        """Liens cliquables [(texte, adresse)] à la suite, à la ligne si besoin."""
        x, first = MARGIN, True
        for label, url in items:
            label = _clean(label)
            width = text_width(label, size)
            if first or x + width > WIDTH - MARGIN:
                self.ensure(size * 1.5)
                self.y -= size * 1.5
                x, first = MARGIN, False
            self._draw(x, label, size, False, (0.1, 0.3, 0.75))
            self.pages[-1]["links"].append((round(x), round(self.y - 2), round(x + width), round(self.y + size), url))
            x += width + 14

    def space(self, height):
        self.y -= height

    def rule(self):
        self.pages[-1]["ops"].append(b"0.85 0.85 0.88 RG 0.5 w %d %d m %d %d l S" % (MARGIN, round(self.y), WIDTH - MARGIN, round(self.y)))

    def render(self):
        objects = [b"<< /Type /Catalog /Pages 2 0 R /Lang (fr-FR) >>", None,
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
                   b"<< /Title " + _literal(self.title) + b" /Producer (MangaTrack) >>"]
        kids = []
        for number, page in enumerate(self.pages, start=1):
            foot = f"{number} / {len(self.pages)}"
            stream = b"\n".join(page["ops"] + [b"BT /F1 8 Tf 0.45 0.45 0.5 rg %d 28 Td %s Tj ET" % (
                WIDTH - MARGIN - round(text_width(foot, 8)), _literal(foot))])
            objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
            content = len(objects)
            annots = b" ".join(b"<< /Type /Annot /Subtype /Link /Rect [%d %d %d %d] /Border [0 0 0] /A << /S /URI /URI %s >> >>" % (
                *link[:4], _literal(link[4])) for link in page["links"])
            objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                           b"/Contents %d 0 R /Annots [%s] >>" % (WIDTH, HEIGHT, content, annots))
            kids.append(b"%d 0 R" % len(objects))
        objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
        out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        start = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        for offset in offsets:
            out += b"%010d 00000 n \n" % offset
        out += b"trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
        return bytes(out)

"""Illustrations des pouvoirs, des caractéristiques et du lexique : tirées de game-icons.net (CC BY 3.0), copiées dans l'application.

Usage : python tools/illustrations.py DOSSIER
DOSSIER contient `icons.json` (paquet npm @iconify-json/game-icons) et `tree.json`
(https://api.github.com/repos/game-icons/icons/git/trees/master?recursive=1, qui donne l'auteur de chaque dessin).

Changer un dessin : changer son nom ci-dessous, relancer. Produit app/static/v4/glyphs/{pouvoirs,lexique}.json ; les auteurs y sont,
la page Crédits les lit. tests/test_illustrations.py échoue si un pouvoir ou un mot du lexique n'a pas le sien.
"""
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "static" / "v4" / "glyphs"
RANKS = "EDCBAS"

# Archétype (03-titres.json) → un dessin par rang, de E à S, d'après les techniques de 06-competences.json.
POWERS = {
    "a01": "quick-slash sword-clash wave-strike burning-passion mountaintop lightning-slashes",
    "a02": "wind-slap bamboo high-kick drum wave-crest meditation",
    "a03": "round-shield shield-bash wing-cloak shield-echoes cavalry bolt-shield",
    "a04": "tripwire stakes-fence cave-entrance watchtower castle tree-roots",
    "a05": "candle-holder ringing-bell water-fountain sunbeams candles church",
    "a06": "drop nest-eggs plant-seed tree-branch dandelion-flower forest",
    "a07": "musical-notes jester-hat sing leather-boot musical-score lightning-storm",
    "a08": "wool heart-beats conversation inner-self world star-swirl",
    "a09": "sparkles flame-spin tornado lightning-helix meteor-impact explosion-rays",
    "a10": "dragonfly fox-head manta-ray deer-head hydra whale-tail",
    "a11": "powder ribbon mirror-mirror paper-windmill big-wave breaking-chain",
    "a12": "candle-flame ghost canoe lantern-flame haunting soul",
    "a13": "footprint human-ear frozen-orb hawk-emblem wolf-head treasure-map",
    "a14": "compass stairs moon-orbit sailboat fluffy-cloud scroll-unfurled",
    "a15": "keyring footsteps bird-cage domino-mask secret-door robber",
    "a16": "sewing-needle plain-dagger ninja-heroic-stance daggers night-sky shadow-follower",
    "a17": "finger-print magnifying-glass sewing-string semi-closed-eye pocket-watch light-bulb",
    "a18": "chess-pawn handheld-fan empty-chessboard chess-knight galleon all-seeing-eye",
    "a19": "spring scarab-beetle heron mechanical-arm robot-golem gears",
    "a20": "quill-ink open-book book-aura ancient-ruins visored-helm bookshelf",
    "a21": "salt-shaker teapot bread round-bottom-flask cauldron meal",
    "a22": "walking-boot rabbit jump-across torch run sunrise",
}
TRAITS = {"force": "biceps", "defense": "shield", "coeur": "hearts", "magie": "wizard-staff", "agilite": "wingfoot", "savoir": "brain"}
# Repère donné à chaque mot dans pages/parametres-lexique.js → son dessin.
WORDS = {
    "personnage": "hooded-figure", "butin": "open-treasure-chest", "xp": "upgrade", "niveau": "stairs-goal", "ascendance": "angel-wings",
    "mana": "crystal-shine", "potion": "standing-potion", "classe": "crown", "famille": "family-tree", "voie": "direction-signs",
    "consacrer": "wax-seal", "renaissance": "star-cycle", "pouvoir": "magic-palm", "technique": "swords-power", "rang": "rank-3", 
    "forts": "star-formation", "resonance": "linked-rings", "grimoire": "spell-book", "haut-fait": "medal",
    "quete": "tied-scroll", "chemin": "open-gate", "parcours": "trail", "voie-libre": "crossroad",
    "serie": "book-pile", "deplacer": "hand-truck", "edition": "white-book", "tome": "book-cover", "coffret": "cardboard-box-closed",
    "exemplaire": "bookmarklet", "doublon": "card-exchange", "suivie": "pin", "manquant": "jigsaw-piece", "commande": "truck",
    "autre-edition": "interleaved-arrows", "prete": "shaking-hands", "demographie": "meeple-group", "isbn": "price-tag",
    "lu": "check-mark", "a-lire": "stack", "pas-commencee": "closed-doors", "lu-jusqu-au": "fast-forward-button",
    "liste": "shopping-cart", "envies": "glass-heart", "paye": "coins", "engage": "hourglass", "reste": "piggy-bank",
    "report": "calendar", "valeur": "scales", "alerte": "ringing-alarm",
    "admin": "queen-crown", "utilisateur": "person", "viewer": "spectacles", "lien": "crossed-chains", "archive": "person-in-bed",
    "serveur": "server-rack", "synchro": "cycle", "connecteur": "plug", "ecart": "split-arrows", "sauvegarde": "save", "retour": "anticlockwise-rotation",
}

# Dossier de l'auteur → son nom, tel que la licence demande de l'écrire (license.txt du dépôt game-icons).
AUTHORS = {
    "lorc": "Lorc", "delapouite": "Delapouite", "john-colburn": "John Colburn", "felbrigg": "Felbrigg", "john-redman": "John Redman",
    "carl-olsen": "Carl Olsen", "sbed": "Sbed", "priorblue": "PriorBlue", "willdabeast": "Willdabeast", "viscious-speed": "Viscious Speed",
    "lord-berandas": "Lord Berandas", "irongamer": "Irongamer", "heavenly-dog": "HeavenlyDog", "lucasms": "Lucas", "faithtoken": "Faithtoken",
    "skoll": "Skoll", "andymeneely": "Andy Meneely", "cathelineau": "Cathelineau", "kier-heyl": "Kier Heyl", "aussiesim": "Aussiesim",
    "sparker": "Sparker", "zeromancer": "Zeromancer", "rihlsul": "Rihlsul", "quoting": "Quoting", "guard13007": "Guard13007",
    "darkzaitzev": "DarkZaitzev", "spencerdub": "SpencerDub", "generalace135": "GeneralAce135", "zajkonur": "Zajkonur", "catsu": "Catsu",
    "starseeker": "Starseeker", "pepijn-poolman": "Pepijn Poolman", "pierre-leducq": "Pierre Leducq", "caro-asercion": "Caro Asercion",
    "seregacthtuf": "SeregaCthtuf",
}


def build(folder):
    folder = Path(folder)
    icons = json.loads((folder / "icons.json").read_text(encoding="utf-8"))["icons"]
    authors = {}
    for entry in json.loads((folder / "tree.json").read_text(encoding="utf-8"))["tree"]:
        if entry["path"].endswith(".svg"):
            author, _, name = entry["path"].partition("/")
            if author in AUTHORS:  # les autres dossiers ne portent pas le nom d'une personne
                authors.setdefault(Path(name).stem, author)

    def draw(name):
        body = icons[name]["body"]
        paths = re.findall(r'<path fill="currentColor" d="([^"]+)"/>', body)
        if len(re.findall("<(?!/)", body)) != len(paths):  # un tracé seul, rien d'autre : jamais de balisage venu d'ailleurs
            raise SystemExit(f"{name} : dessin trop complexe, en choisir un autre")
        return {"d": "".join(paths), "nom": name, "auteur": AUTHORS[authors[name]]}

    powers = {archetype: dict(zip(RANKS, map(draw, names.split()), strict=True)) for archetype, names in POWERS.items()}
    write("pouvoirs", powers)
    write("lexique", {"mots": {k: draw(v) for k, v in WORDS.items()}, "caracteristiques": {k: draw(v) for k, v in TRAITS.items()}})


def write(name, value):
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build(sys.argv[1])

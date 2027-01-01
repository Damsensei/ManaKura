"""Usage : py etude.py chemin/vers/manga.csv > resultats.txt"""
import csv
import hashlib
import math
import sys
from collections import Counter
from pathlib import Path
from statistics import median, mean

source = Path(sys.argv[1])
raw = source.read_bytes()
print("Empreinte Git", hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest())
with source.open(encoding="utf-8", newline="") as stream:
    rows = list(csv.DictReader(stream))
assert len(rows) == len({r["id"] for r in rows})
print("Fiches uniques", len(rows))
closed = [r for r in rows if r["media_type"] == "manga" and r["status"] in ("finished","discontinued")]
print("Statut et longueur connue", Counter((r["status"], int(r["num_volumes"] or 0)>0) for r in closed))
volumes = sorted(int(r["num_volumes"] or 0) for r in closed)
print("Minimum | Effectif | Moyenne | Médiane | P25 P50 P75 P90 | Part au plafond médian et au P90")
for low in (1,2,3):
    v = [x for x in volumes if x >= low]
    p = [v[math.ceil(len(v)*k/100)-1] for k in (25,50,75,90)]
    print(low,len(v),round(mean(v),2),median(v),p,*[f"{sum(x>=a for x in v)/len(v):.1%}" for a in (median(v),p[-1])])
print("Répartition de 1 à 12 tomes", [volumes.count(i) for i in range(1,13)])
print("Plus de 12",sum(x>12 for x in volumes))
print("Récits isolés exclus, par statut et volume",Counter((r["status"],r["num_volumes"]) for r in rows if r["media_type"]=="one_shot").most_common(5))

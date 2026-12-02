"""Note l'heure à laquelle chaque cinéma publie les horaires d'une nouvelle semaine (tourne dans la GitHub Action).

Usage : python3 scripts/publications.py
Tient data/publications.json :
  {"suivi_depuis": ..., "dernier_passage": ...,
   "semaines": {"<code cinéma>": {"<mercredi AAAA-MM-JJ>": {"vu": "<date heure>", "passage_precedent": "<date heure>"}}}}
La publication a eu lieu entre "passage_precedent" et "vu". Les semaines déjà publiées au tout
premier passage du suivi ont "passage_precedent": null (heure inconnue).
Une semaine de cinéma va du mercredi au mardi ; elle compte comme publiée à partir de SEUIL séances
(les avant-premières et préventes isolées ne suffisent pas).
"""
import datetime as dt, json, re, zoneinfo
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
SEUIL = 40
SOURCES = {"erm": ("ermitage.json", r'"date":"(\d{4})(\d{2})(\d{2})\d{4}"'),
           "par": ("cineparadis.json", r'"date":"(\d{4})(\d{2})(\d{2})\d{4}"'),
           "mel": ("melies.json", r'"date":"(\d{4})(\d{2})(\d{2})\d{4}"'),
           "alt": ("alticine-seances.json", r'"(\d{4})-(\d{2})-(\d{2})T\d{2}:\d{2}')}


def mercredi(d):
    return d - dt.timedelta(days=(d.weekday() - 2) % 7)


def main():
    maintenant = dt.datetime.now(zoneinfo.ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    fichier = DATA / "publications.json"
    try:
        journal = json.loads(fichier.read_text())
    except Exception:
        journal = {"suivi_depuis": maintenant, "dernier_passage": None, "semaines": {}}
    precedent = journal.get("dernier_passage")
    for code, (nom, motif) in SOURCES.items():
        try:
            texte = (DATA / nom).read_text()
        except Exception:
            continue
        semaines = Counter()
        for a, m, j in re.findall(motif, texte):
            try:
                semaines[mercredi(dt.date(int(a), int(m), int(j))).isoformat()] += 1
            except ValueError:
                pass
        connues = journal["semaines"].setdefault(code, {})
        for sem, n in sorted(semaines.items()):
            if n >= SEUIL and sem not in connues:
                connues[sem] = {"vu": maintenant, "passage_precedent": precedent}
                print(f"{code} : semaine du {sem} publiée ({n} séances), vue le {maintenant}")
    journal["dernier_passage"] = maintenant
    fichier.write_text(json.dumps(journal, ensure_ascii=False, indent=1), encoding="utf8")


if __name__ == "__main__":
    main()

"""Repère ce qui est nouveau entre deux passages (tourne dans la GitHub Action).

Usage : python3 scripts/changements.py ANCIEN_etat.json NOUVEL_etat.json
Ajoute une entrée à data/changements.json : {"date": ..., "envoye": false, "changements": [...]}
Chaque changement : {"texte": "...", "cat": 0|2}. Une entrée vide n'est pas ajoutée.

Ce qui compte comme nouveau :
  - un film qui apparaît (à l'affiche ou annoncé), ou un film annoncé qui sort ;
  - une séance unique (événement) ajoutée ou déplacée ;
  - un film qui arrive dans une salle de plus ; une date de sortie qui change ;
  - des séances ajoutées ou supprimées pour les jours à venir déjà publiés au passage précédent.
Ce qui ne compte pas : les séances passées qui disparaissent, la publication en bloc des
horaires d'une nouvelle semaine, les notes Allociné.
"""
import re
import datetime as dt, json, sys, zoneinfo
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
# toujours le nom du cinéma suivi de sa ville
SALLES = {"erm": "à l'Ermitage Fontainebleau", "par": "au CinéParadis Fontainebleau", "mel": "au Méliès Nemours",
          "alt": "à l'AlTiCiné Montargis"}
NOMS = {"erm": "Ermitage Fontainebleau", "par": "CinéParadis Fontainebleau", "mel": "Méliès Nemours",
        "alt": "AlTiCiné Montargis"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
        "octobre", "novembre", "décembre"]


def jour(iso):
    d = dt.date.fromisoformat(iso[:10])
    return f"{JOURS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]}"


def seance(s):  # "2026-12-01 16h45 VO" -> "mardi 1er décembre à 16h45 (VO)"
    d, h, *v = s.split(" ")
    return f"{jour(d)} à {h}" + (" (VO)" if v else "")


def horaire(s):  # "2026-12-01 16h45 VO", "2026-12-02 18h VO" ou "2026-12-01" -> datetime
    d = dt.datetime.strptime(s[:10], "%Y-%m-%d")
    m = re.match(r"\s*(\d{1,2})\s*[h:]\s*(\d{2})?", s[10:])
    return d.replace(hour=int(m[1]), minute=int(m[2] or 0)) if m else d


def dans(code):
    return SALLES[code]


def comparer(a, b, maintenant):
    out = []
    ajout = lambda t, c: out.append({"texte": t, "cat": c})
    fa, fb, pa, pb = a.get("films", {}), b.get("films", {}), a.get("prochainement", {}), b.get("prochainement", {})
    # jours comparables : publiés aux deux passages, et pas encore passés
    limite = min(a.get("fin", ""), b.get("fin", ""))
    futur = lambda s: s[:10] <= limite and horaire(s) > maintenant
    for t, f in fb.items():
        cat = f.get("cat", 0)
        if t not in fa:
            salles = ", ".join(NOMS[k] for k in f["seances"])
            if t in pa:  # film annoncé qui sort : on le signale quand même
                ajout(f"Sort cette semaine : « {t} » ({salles})", cat)
            else:
                ajout(f"Nouveau à l'affiche : « {t} » ({salles})", cat)
            continue
        for k, ss in f["seances"].items():
            anc = fa[t]["seances"].get(k)
            if anc is None:
                if any(futur(s) for s in ss):
                    ajout(f"« {t} » arrive aussi {dans(k)}", cat)
                continue
            plus = [s for s in ss if s not in anc and futur(s)]
            moins = [s for s in anc if s not in ss and futur(s)]
            if plus:
                ajout(f"« {t} » {dans(k)} : séance(s) ajoutée(s) — " + ", ".join(seance(s) for s in plus), cat)
            if moins:
                ajout(f"« {t} » {dans(k)} : séance(s) supprimée(s) — " + ", ".join(seance(s) for s in moins), cat)
    for t, x in pb.items():
        cat = x.get("cat", 0)
        salles = ", ".join(NOMS[k] for k in x["salles"])
        quand = f"séance unique le {jour(x['date'])}" + (f" à {x['heure']}" if x.get("heure") else "") \
            if x.get("evt") else f"sortie le {jour(x['date'])}"
        if t not in pa and t not in fa:
            ajout(f"Annoncé : « {t} » ({salles}) — {quand}", cat)
            continue
        if t not in pa:
            continue
        old = pa[t]
        if (x["date"], x.get("heure")) != (old["date"], old.get("heure")):
            ajout(f"« {t} » ({salles}) : nouvelle date — {quand} (au lieu du {jour(old['date'])})", cat)
        for k in set(x["salles"]) - set(old["salles"]):
            ajout(f"« {t} » sera aussi projeté {dans(k)} — {quand}", cat)
    for t, x in pa.items():
        if t not in pb and t not in fb and x["date"] >= maintenant.date().isoformat():
            ajout(f"« {t} » n'est plus annoncé ({', '.join(NOMS[k] for k in x['salles'])})", x.get("cat", 0))
    return out


def main(ancien, nouveau):
    maintenant = dt.datetime.now(zoneinfo.ZoneInfo("Europe/Paris")).replace(tzinfo=None)
    try:
        a = json.loads(Path(ancien).read_text())
    except Exception:
        print("Pas d'état précédent : rien à comparer.")
        return
    b = json.loads(Path(nouveau).read_text())
    ch = comparer(a, b, maintenant)
    print(len(ch), "changement(s)")
    for c in ch:
        print(" -", c["texte"])
    if not ch:
        return
    fichier = DATA / "changements.json"
    try:
        journal = json.loads(fichier.read_text())
    except Exception:
        journal = []
    journal.append({"date": maintenant.strftime("%Y-%m-%d %H:%M"), "envoye": False, "changements": ch})
    fichier.write_text(json.dumps(journal[-60:], ensure_ascii=False, indent=1), encoding="utf8")


if __name__ == "__main__":
    main(*sys.argv[1:3])

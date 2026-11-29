"""Récupère la note des spectateurs Allociné de chaque film (tourne dans la GitHub Action).

Lit les id Allociné de films.json et des données des cinémas (data/), lit la fiche
https://www.allocine.fr/film/fichefilm_gen_cfilm=<id>.html et écrit data/notes-allocine.json :
  {"<id>": {"note": 3.7, "nb": 4012, "date": "AAAA-MM-JJ"}}
Une note déjà relevée il y a moins de 3 jours n'est pas redemandée.
"""
import datetime as dt, json, re, time, urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
SORTIE = DATA / "notes-allocine.json"


def ids():
    out = {str(v.get("allocine")) for v in json.loads((RACINE / "films.json").read_text()).values() if v.get("allocine")}
    for nom in ("ermitage", "cineparadis", "melies"):
        try:
            for x in json.loads((DATA / f"{nom}.json").read_text()):
                r = x["body"].get("result") if isinstance(x["body"], dict) else None
                if isinstance(r, dict) and "schedule" in r:
                    out |= {str(e["allocine_id"]) for e in r["schedule"]["events"] + r["schedule"]["planned_events"]
                            if e.get("allocine_id")}
        except Exception:
            pass
    for f in ("alticine-films.json",):
        try:
            out |= {m["id"] for m in json.loads((DATA / f).read_text())}
        except Exception:
            pass
    return sorted(i for i in out if i.isdigit())


def note(id_):
    req = urllib.request.Request(f"https://www.allocine.fr/film/fichefilm_gen_cfilm={id_}.html",
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "fr-FR"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf8", "replace")
    i = html.find(">Spectateurs<")
    if i < 0:
        return None
    bloc = html[i:i + 2500]
    m = re.search(r'stareval-note[^>]*>\s*([0-9],[0-9])\s*<', bloc)
    if not m:
        return None
    n = re.search(r'stareval-review[^>]*>\s*([0-9][0-9\s  ]*)\s*note', bloc)
    nb = int(re.sub(r"\D", "", n[1])) if n else None
    return {"note": float(m[1].replace(",", ".")), "nb": nb}


def main():
    try:
        notes = json.loads(SORTIE.read_text())
    except Exception:
        notes = {}
    auj = dt.date.today()
    for id_ in ids():
        deja = notes.get(id_)
        if deja and (auj - dt.date.fromisoformat(deja["date"])).days < 3:
            continue
        try:
            r = note(id_)
        except Exception as e:
            print(id_, "erreur", e)
            continue
        notes[id_] = {**(r or {"note": None, "nb": None}), "date": auj.isoformat()}
        print(id_, notes[id_])
        time.sleep(1.5)
    SORTIE.write_text(json.dumps(notes, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()

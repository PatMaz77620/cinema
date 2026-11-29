"""Récupère la note des spectateurs Allociné, « De », « Avec » et le synopsis de chaque film (tourne dans la GitHub Action).

Lit les id Allociné de films.json et des données des cinémas (data/), lit la fiche
https://www.allocine.fr/film/fichefilm_gen_cfilm=<id>.html et écrit data/notes-allocine.json :
  {"<id>": {"note": 3.7, "nb": 4012, "date": "AAAA-MM-JJ"}}
Une note déjà relevée il y a moins de 3 jours n'est pas redemandée.
"""
import datetime as dt, html as H, json, re, time, urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
SORTIE = DATA / "notes-allocine.json"
DEBUG = ""  # id Allociné dont on garde la page brute, pour contrôle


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


def noms(bloc):
    return [H.unescape(re.sub(r"<[^>]+>", "", x)).strip()
            for x in re.findall(r'<(?:span|a)[^>]*dark-grey-link[^>]*>(.*?)</(?:span|a)>', bloc)]


def fiche(html):
    """De, Avec (3 premiers) et synopsis de la fiche Allociné."""
    out = {}
    m = re.search(r'meta-body-direction[^"]*">\s*<span class="light">\s*De\s*</span>(.*?)</div>', html, re.S)
    if m:
        out["de"] = ", ".join(noms(m[1]))
    m = re.search(r'meta-body-actor[^"]*">\s*<span class="light">\s*Avec\s*</span>(.*?)</div>', html, re.S)
    if m:
        out["avec"] = ", ".join(noms(m[1])[:3])
    for bloc in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(bloc)
        except Exception:
            continue
        objets = d.get("@graph", [d]) if isinstance(d, dict) else d
        film = next((o for o in objets if isinstance(o, dict) and o.get("@type") == "Movie" and o.get("description")), None)
        if film:
            out["synopsis"] = H.unescape(film["description"]).strip()
            break
    return out


def note(id_):
    req = urllib.request.Request(f"https://www.allocine.fr/film/fichefilm_gen_cfilm={id_}.html",
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "fr-FR"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf8", "replace")
    if id_ == DEBUG:
        (DATA / "debug-allocine.html").write_text(html)
    infos = fiche(html)
    r = notation(html)
    return {**(r or {"note": None, "nb": None}), **infos}


def notation(html):
    for m in re.finditer(r">\s*Spectateurs\s*<", html):
        bloc = html[m.end():m.end() + 12000]
        n = re.search(r'stareval-note[^>]*>\s*([0-9],[0-9])\s*<', bloc)
        if n:
            r = re.search(r'stareval-review[^>]*>\s*([0-9][0-9\s\u202f\u00a0.]*)\s*note', bloc)
            nb = int(re.sub(r"\D", "", r[1])) if r else None
            return {"note": float(n[1].replace(",", ".")), "nb": nb}
    # secours : données structurées (JSON-LD) de la fiche
    m = re.search(r'"aggregateRating"\s*:\s*\{[^}]*"ratingValue"\s*:\s*"?([0-9][.,][0-9]+)"?[^}]*?"ratingCount"\s*:\s*"?(\d+)', html)
    if m:
        return {"note": round(float(m[1].replace(",", ".")), 1), "nb": int(m[2])}
    return None

def main():
    try:
        notes = json.loads(SORTIE.read_text())
    except Exception:
        notes = {}
    auj = dt.date.today()
    for id_ in ids():
        deja = notes.get(id_)
        if deja and "synopsis" in deja and (deja.get("note") or deja.get("synopsis")) \
                and (auj - dt.date.fromisoformat(deja["date"])).days < 3:
            continue
        try:
            r = note(id_)
        except Exception as e:
            print(id_, "erreur", e)
            continue
        notes[id_] = {**r, "date": auj.isoformat()}
        print(id_, notes[id_])
        time.sleep(1.5)
    SORTIE.write_text(json.dumps(notes, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()

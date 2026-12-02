"""Récupère la note des spectateurs Allociné, « De », « Avec » et le synopsis de chaque film (tourne dans la GitHub Action).

Lit les id Allociné de films.json et des données des cinémas (data/), lit la fiche
https://www.allocine.fr/film/fichefilm_gen_cfilm=<id>.html et la page des vidéos
https://www.allocine.fr/videos/fichefilm-<id>/toutes/, et écrit data/notes-allocine.json :
  {"<id>": {"note": 3.7, "nb": 4012, "de": ..., "avec": ..., "synopsis": ..., "nationalite": "U.S.A.",
            "ba_vostfr": "https://www.allocine.fr/video/player_gen_cmedia=<n>&cfilm=<id>.html", "ba_vf": ...,
            "date": "AAAA-MM-JJ"}}
Une note déjà relevée il y a moins de 3 jours n'est pas redemandée.
"""
import base64, datetime as dt, html as H, json, re, time, urllib.request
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


def page(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "fr-FR"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf8", "replace")


def nationalite(html):
    m = re.search(r">\s*Nationalit[ée]s?\s*<(.*?)</div>", html, re.S)
    if not m:
        return ""
    pays = [H.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r'nationality[^>]*>(.*?)</', m[1], re.S)]
    return ", ".join(p for p in pays if p)


def _texte(fragment):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def bandes_annonces(html, id_):
    """-> {"ba_vostfr": url, "ba_vf": url} d'après les titres des vidéos (« Bande-annonce VO STFR », « … VF »).
    Les liens Allociné sont parfois masqués (classe « ACr… » encodée en base64) : on lit les deux formes."""
    motif = re.compile(r"player_gen_cmedia=(\d+)&(?:amp;)?cfilm=%s\.html" % re.escape(id_))
    vus = []  # (position, cmedia)
    for m in motif.finditer(html):
        vus.append((m.start(), m[1]))
    for m in re.finditer(r'class="([^"]+)"', html):
        for tok in m[1].split():
            if "ACr" not in tok or len(tok) < 20:
                continue
            try:
                dec = base64.b64decode(tok.replace("ACr", "") + "==").decode("utf8", "ignore")
            except Exception:
                continue
            d = motif.search(dec)
            if d:
                vus.append((m.start(), d[1]))
    titres = {}  # cmedia -> titres trouvés autour de ses liens (vignette, titre de la carte…)
    for pos, cm in sorted(vus):
        debut, fin = html.rfind("<", 0, pos), html.find(">", pos)
        balise = html[debut:fin + 1]
        t = re.search(r'(?:title|alt)="([^"]+)"', balise)
        ferme = html.find("</", fin)
        titres.setdefault(cm, []).append(H.unescape(t[1]) if t else _texte(html[fin + 1:ferme]))
    candidats = []  # (rang, ordre, cmedia, titre)
    for i, (cm, liste) in enumerate(titres.items()):
        for titre in liste:
            tl = titre.lower()
            rang = 0 if "bande-annonce" in tl else (2 if "teaser" in tl else None)
            if rang is None:
                continue
            if re.search(r"\(\d+\)", titre):  # « Bande-annonce (2) » après la première
                rang += 1
            candidats.append((rang, i, cm, titre))
    out = {}
    for _, _, cm, titre in sorted(candidats):
        url = f"https://www.allocine.fr/video/player_gen_cmedia={cm}&cfilm={id_}.html"
        if re.search(r"\bVO\s*-?\s*ST\s*FR\b|\bVOSTFR\b", titre, re.I):
            out.setdefault("ba_vostfr", url)
        elif re.search(r"\bVF\b", titre):
            out.setdefault("ba_vf", url)
    return out


def note(id_):
    html = page(f"https://www.allocine.fr/film/fichefilm_gen_cfilm={id_}.html")
    if id_ == DEBUG:
        (DATA / "debug-allocine.html").write_text(html)
    infos = fiche(html)
    infos["nationalite"] = nationalite(html)
    r = notation(html)
    try:
        time.sleep(1)
        vid = page(f"https://www.allocine.fr/videos/fichefilm-{id_}/toutes/")
        if id_ == DEBUG:
            (DATA / "debug-videos.html").write_text(vid)
        infos.update(bandes_annonces(vid, id_))
        infos["videos"] = 2  # version de la lecture des vidéos (relire tout si on la change)
    except Exception as e:
        print(id_, "vidéos : erreur", e)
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
        if deja and "synopsis" in deja and deja.get("videos") == 2 and (deja.get("note") or deja.get("synopsis")) \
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

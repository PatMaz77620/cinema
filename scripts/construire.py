"""Construit programme.js à partir des sources officielles rangées dans data/.

  - data/ermitage.json, cineparadis.json, melies.json : séances TicketingCiné (sites cineparadis.fr)
  - data/alticine-grille.pdf : grille de la semaine de l'AlTiCiné
  - films.json : catalogue tenu à la main (genre, durée, affiche, id Allociné, catégorie)
        cat : 1 = nouveauté, 0 = toujours à l'affiche, 2 = sûrement pas

Usage : python3 scripts/construire.py AAAA-MM-JJ AAAA-MM-JJ  (premier et dernier jour affichés)
Affiche en fin de course les films absents du catalogue, à ajouter dans films.json.
"""
import datetime as dt, json, re, sys, unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import alticine

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
JOURS_LONGS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def cle(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"\(.*?\)", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def heure(h, m):
    return f"{int(h)}h" + (m if m != "00" else "")


def resume(seances):
    """seances : liste de (date, 'HhMM', complément) -> '· '-joined par jour."""
    par_jour = defaultdict(list)
    for d, h, c in sorted(seances, key=lambda s: (s[0], int(s[1].split("h")[0]), s[1])):
        par_jour[d].append(h + (f" ({c})" if c else ""))
    jours = sorted(par_jour.items())
    if len(jours) > 1 and all(v == jours[0][1] for _, v in jours) and \
            (jours[-1][0] - jours[0][0]).days == len(jours) - 1:
        return f"{JOURS[jours[0][0].weekday()]} → {JOURS[jours[-1][0].weekday()]} : {', '.join(jours[0][1])}"
    return " · ".join(f"{JOURS[d.weekday()]} {', '.join(v)}" for d, v in jours)


def cineparadis(nom, debut, fin):
    """-> {titre: {version: [(date, heure, '')]}}, meta par titre"""
    brut = json.loads((DATA / f"{nom}.json").read_text())
    sch = next(x["body"]["result"]["schedule"] for x in brut
               if isinstance(x["body"], dict) and isinstance(x["body"].get("result"), dict)
               and "schedule" in x["body"]["result"])
    films, meta = {}, {}
    for e in sch["events"]:
        for s in e["sessions"]:
            d = dt.datetime.strptime(s["date"], "%Y%m%d%H%M")
            if not debut <= d.date() <= fin:
                continue
            v = "VF" if s["version"] == "VF" else "VO"
            films.setdefault(e["title"], {}).setdefault(v, []).append((d.date(), heure(d.hour, f"{d.minute:02d}"), ""))
        meta[e["title"]] = {"allocine": str(e.get("allocine_id") or ""), "youtube": e.get("youtube_id") or "",
                            "duree": e.get("duration"), "genre": e.get("localized_genres") or "",
                            "affiche_ms": e.get("bill_url") or "", "sortie": e.get("release_date") or ""}
    return films, meta


def grille_alticine(debut, fin):
    g = alticine.lire(DATA / "alticine-grille.pdf")
    m = re.search(r"MERCREDI (\d+) (\w+)", g["periode"])
    mois = [cle(x) for x in MOIS].index(cle(m[2])) + 1
    annee = int(re.search(r"(20\d\d)", g["periode"])[1])
    mercredi = dt.date(annee, mois, int(m[1]))
    noms = ["mercredi", "jeudi", "vendredi", "samedi", "dimanche", "lundi", "mardi"]
    films = {}
    for titre, jours in g["films"].items():
        v = "VO" if re.search(r"\bVO\b", titre) else ("VF" if re.search(r"\bVF\b", titre) else "")
        nom = re.split(r"\s*\(", titre)[0]
        for j, hs in jours.items():
            d = mercredi + dt.timedelta(days=noms.index(j))
            if not debut <= d <= fin:
                continue
            for h in hs:
                hh, *suite = h.split(" ", 1)
                films.setdefault(nom, {}).setdefault(v, []).append((d, hh, suite[0] if suite else ""))
    return films, f"{mercredi:%d/%m}"


def alticine_api(debut, fin):
    """Séances officielles de l'AlTiCiné (API de alticine.com) -> {titre: {version: [...]}}, ou None."""
    try:
        sch = json.loads((DATA / "alticine-seances.json").read_text())["P0512"]["schedule"]
        fiches = {m["id"]: m for m in json.loads((DATA / "alticine-films.json").read_text())}
    except Exception:
        return None, {}
    films, meta = {}, {}
    for mid, jours in sch.items():
        titre = fiches.get(mid, {}).get("title", mid)
        meta[titre] = {"allocine": mid, "affiche": fiches.get(mid, {}).get("poster") or ""}
        for j, seances in jours.items():
            for x in seances:
                if x.get("isExpired"):
                    continue
                d = dt.datetime.fromisoformat(x["startsAt"])
                if not debut <= d.date() <= fin:
                    continue
                v = "VO" if "Localization.Version.Original" in x["tags"] else "VF"
                films.setdefault(titre, {}).setdefault(v, []).append((d.date(), heure(d.hour, f"{d.minute:02d}"), ""))
    return films, meta


def trouver(nom, catalogue, allocine=""):
    if allocine:
        for titre, info in catalogue.items():
            if info.get("allocine") == allocine:
                return titre
    k = cle(nom).replace(" ", "")
    for titre in catalogue:
        t = cle(titre).replace(" ", "")
        if k == t or (nom.endswith("...") and t.startswith(cle(nom).replace(" ", ""))) or \
           (len(k) > 6 and (t.startswith(k) or k.startswith(t))) or (len(t) > 8 and t in k):
            return titre
    return None


def main(debut, fin, maj):
    catalogue = json.loads((RACINE / "films.json").read_text())
    rangs = defaultdict(list)
    youtube, inconnus = {}, []
    sources = [("erm", "ermitage"), ("par", "cineparadis"), ("mel", "melies")]
    for code, nom in sources:
        films, meta = cineparadis(nom, debut, fin)
        for titre, versions in films.items():
            t = trouver(titre, catalogue)
            if not t:
                inconnus.append((code, titre, meta[titre]))
                continue
            youtube.setdefault(t, meta[titre]["youtube"])
            for v, s in versions.items():
                rangs[t].append([code, v, resume(s)])
    films, meta_alt = alticine_api(debut, fin)
    if films is None:  # secours : grille PDF
        films, _ = grille_alticine(debut, fin)
    for titre, versions in films.items():
        t = trouver(titre, catalogue, meta_alt.get(titre, {}).get("allocine", ""))
        if not t:
            inconnus.append(("alt", titre, meta_alt.get(titre, {})))
            continue
        for v, s in sorted(versions.items()):
            rangs[t].append(["alt", v, resume(s)])
    ordre = {"erm": 0, "par": 1, "mel": 2, "alt": 3}
    sortie = []
    for t, info in catalogue.items():
        if t in rangs:
            r = sorted(rangs[t], key=lambda x: (ordre[x[0]], x[1]))
            sortie.append([t, info["genre"], info["duree"], info["affiche"], info["allocine"], r,
                           info["cat"], youtube.get(t, "")])
    j = lambda d: f"{JOURS_LONGS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]}"
    prog = {"semaine": f"Du {j(debut)} au {j(fin)} {fin.year}".replace(f" {debut.year} au", " au"),
            "maj": maj, "note": "", "films": sortie}
    (RACINE / "programme.js").write_text(
        "// Programme généré par scripts/construire.py — ne pas modifier à la main.\n"
        "// Films : [titre, genre, durée, affiche, id Allociné, séances, catégorie, id YouTube]\n"
        "window.PROGRAMME = " + json.dumps(prog, ensure_ascii=False, indent=0, separators=(",", ":")) + ";\n", encoding="utf8")
    print(f"{len(sortie)} films publiés")
    for code, titre, meta in inconnus:
        print("ABSENT DU CATALOGUE :", code, titre, json.dumps(meta, ensure_ascii=False)[:300])


if __name__ == "__main__":
    d1, d2 = (dt.date.fromisoformat(x) for x in sys.argv[1:3])
    maj = sys.argv[3] if len(sys.argv) > 3 else dt.datetime.now().strftime("%d/%m/%Y à %Hh%M")
    main(d1, d2, maj)

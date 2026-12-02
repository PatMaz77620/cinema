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


def par_jour(seances):
    """seances : liste de (date, 'HhMM', complément) -> {'AAAA-MM-JJ': ['HhMM', ...]} (filtre « par jour » de la page)."""
    jours = defaultdict(list)
    for d, h, c in sorted(seances, key=lambda s: (s[0], int(s[1].split("h")[0]), s[1])):
        jours[d.isoformat()].append(h + (f" ({c})" if c else ""))
    return dict(jours)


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
                            "affiche_ms": e.get("bill_url") or "", "sortie": e.get("release_date") or "",
                            "pays": e.get("prod_countries") or "",
                            "de": e.get("director") or "", "synopsis": e.get("synopsis") or "",
                            "avec": ", ".join([a.strip() for a in re.split(r"[,|]", e.get("actors") or "") if a.strip()][:3])}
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
        f = fiches.get(mid, {})
        rt = round((f.get("runtime") or 0) / 60)
        meta[titre] = {"allocine": mid, "affiche": f.get("poster") or "", "genre": f.get("genres") or "",
                       "duree": rt or None, "sortie": (f.get("release") or "")[:10].replace("-", ""),
                       "youtube": "", "pays": "", "mp4": (f.get("trailer") or {}).get("HD") or ""}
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


HORS_GOUTS = re.compile(r"animation|famil|enfant|jeunesse|jeune public|horreur|épouvante|epouvante")
SUPER_HEROS = re.compile(r"avengers|spider|batman|superman|marvel|x-men|deadpool|\bthor\b|captain|justice league|venom", re.I)


def tri_auto(titre, genres):
    """2 = sûrement pas (animation, jeune public, horreur, super-héros), 0 = possible."""
    return 2 if HORS_GOUTS.search((genres or "").lower()) or SUPER_HEROS.search(titre) else 0


def bande_annonce(titre, info, youtube, etranger, mp4=""):
    """-> (url, libellé). VOSTFR pour les films étrangers, sinon VF ; jamais de simple recherche si on peut l'éviter."""
    if info.get("ba"):
        return info["ba"], "Bande-annonce " + info.get("ba_label", "")
    allo = info.get("allocine", "")
    n = NOTES.get(str(allo or ""), {})  # relevé automatique d'Allociné (scripts/notes.py)
    if etranger and n.get("ba_vostfr"):
        return n["ba_vostfr"], "Bande-annonce VOSTFR"
    if etranger:  # pas de VOSTFR connue : la VF
        if info.get("ba_vf") or n.get("ba_vf"):
            return info.get("ba_vf") or n["ba_vf"], "Bande-annonce VF"
        if allo:
            return f"https://www.allocine.fr/videos/fichefilm-{allo}/toutes/", "Bandes-annonces (Allociné)"
    if youtube and not etranger:
        return f"https://www.youtube.com/watch?v={youtube}", "Bande-annonce"
    if mp4:
        return mp4, "Bande-annonce"
    if allo:
        return f"https://www.allocine.fr/videos/fichefilm-{allo}/toutes/", "Bandes-annonces (Allociné)"
    return ("https://www.youtube.com/results?search_query=" + re.sub(r"\s+", "+", f"{titre} bande annonce"),
            "Bande-annonce")


def etranger_par_pays(pays, allocine=""):
    """Pays de production des cinémas (« FR,BE ») ; à défaut, nationalité relevée sur Allociné."""
    p = [x for x in (pays or "").split(",") if x]
    if p:
        return p[0] not in ("FR",)
    nat = NOTES.get(str(allocine or ""), {}).get("nationalite", "")
    return bool(nat) and not nat.lower().startswith("fran")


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


def prochainement(fin, catalogue, deja):
    """Films et séances uniques annoncés après la semaine affichée, toutes salles confondues."""
    items = {}

    def ajouter(cle_f, **kw):
        it = items.setdefault(cle_f, {"salles": set(), "dates": [], **kw})
        it["salles"].add(kw["salle"])
        for k, v in kw.items():
            if v and not it.get(k):
                it[k] = v

    lendemain = fin + dt.timedelta(days=1)
    for code, nom in [("erm", "ermitage"), ("par", "cineparadis"), ("mel", "melies")]:
        brut = json.loads((DATA / f"{nom}.json").read_text())
        sch = next(x["body"]["result"]["schedule"] for x in brut
                   if isinstance(x["body"], dict) and isinstance(x["body"].get("result"), dict)
                   and "schedule" in x["body"]["result"])
        for e in sch["planned_events"] + sch["events"]:
            seances = sorted(dt.datetime.strptime(x["date"], "%Y%m%d%H%M") for x in e.get("sessions", []))
            futures = [d for d in seances if d.date() >= lendemain]
            dans_semaine = [d for d in seances if d.date() < lendemain]
            if e.get("sessions") and (dans_semaine or not futures):
                continue
            sortie = dt.datetime.strptime(e["release_date"], "%Y%m%d").date() if e.get("release_date") else None
            k = str(e.get("allocine_id") or cle(e["title"]))
            ajouter(k, titre=e["title"], genre=e.get("localized_genres") or "", duree=e.get("duration"),
                    de=e.get("director") or "", synopsis=e.get("synopsis") or "",
                    avec=", ".join([a.strip() for a in re.split(r"[,|]", e.get("actors") or "") if a.strip()][:3]),
                    affiche=e.get("bill_url") or "", allocine=str(e.get("allocine_id") or ""),
                    youtube=e.get("youtube_id") or "", pays=e.get("prod_countries") or "", salle=code)
            items[k]["dates"] += futures
            if sortie:
                items[k].setdefault("sortie", sortie)
    try:
        fiches = {m["id"]: m for m in json.loads((DATA / "alticine-films.json").read_text())}
        avenir = json.loads((DATA / "alticine-prochainement.json").read_text())
    except Exception:
        fiches, avenir = {}, []
    for a in avenir:
        mid = a["movie"]["id"]; m = fiches.get(mid, {})
        sortie = dt.date.fromisoformat(a["movie"]["releaseDate"][:10]) if a["movie"].get("releaseDate") else None
        tr = (m.get("trailer") or {}).get("HD") or ""
        ajouter(mid, titre=m.get("title", mid), genre=m.get("genres") or "",
                duree=round((m.get("runtime") or 0) / 60) or None, affiche=m.get("poster") or "",
                allocine=mid, youtube="", trailer_mp4=tr, pays="", salle="alt")
        if sortie:
            items[mid].setdefault("sortie", sortie)
    sortie_liste = []
    for k, it in items.items():
        t_cat = trouver(it["titre"], catalogue, it.get("allocine", ""))
        if t_cat in deja:
            continue
        info = catalogue.get(t_cat, {}) if t_cat else {}
        dates = sorted(set(it["dates"]))
        evenement = 0 < len(dates) <= 2 and len(it["salles"]) == 1
        if re.search(r"opera|opéra|ballet|concert|débat|rencontre", (it["titre"] + " " + it["genre"]).lower()):
            evenement = bool(dates)
        quand = dates[0].date() if dates else it.get("sortie")
        if not quand or quand < lendemain:
            quand = lendemain + dt.timedelta(days=(2 - lendemain.weekday()) % 7)  # prochain mercredi
        hh = heure(dates[0].hour, f"{dates[0].minute:02d}") if evenement and dates else ""
        cat = info.get("cat", tri_auto(it["titre"], it["genre"]))
        etr = info.get("etranger", etranger_par_pays(it.get("pays"), it.get("allocine", "")))
        info2 = dict(info); info2.setdefault("allocine", it.get("allocine", ""))
        url, lib = bande_annonce(it["titre"], info2, it.get("youtube", ""), etr, it.get("trailer_mp4", ""))
        d = it.get("duree")
        duree = info.get("duree") or (f"{d // 60}h{d % 60:02d}" if isinstance(d, int) and d else "")
        affiche = info.get("affiche") or it.get("affiche") or ""
        if evenement and len(dates) == 2:
            hh += " (+ 1 autre séance)"
        sortie_liste.append([info and t_cat or it["titre"], it["genre"], duree, affiche, it.get("allocine", ""),
                             sorted(it["salles"], key=lambda c: ["erm", "par", "mel", "alt"].index(c)),
                             quand.isoformat(), hh, cat, url, lib, 1 if evenement else 0]
                            + note_de(it.get("allocine", ""), it))
    sortie_liste.sort(key=lambda x: (x[6], x[7] == "", x[0]))
    return sortie_liste


NOTES = {}


def note_de(allocine, secours=None):
    """[note, nb notes, de, avec, synopsis] : Allociné d'abord, données du cinéma à défaut."""
    n = NOTES.get(str(allocine or ""), {})
    sec = secours or {}
    return [n.get("note"), n.get("nb") if n.get("note") else None,
            n.get("de") or sec.get("de", ""), n.get("avec") or sec.get("avec", ""),
            n.get("synopsis") or sec.get("synopsis", "")]


def duree_txt(d):
    return f"{d // 60}h{d % 60:02d}" if isinstance(d, int) and d else ""


def notes_allocine():
    try:
        return json.loads((DATA / "notes-allocine.json").read_text())
    except Exception:
        return {}


def main(debut, fin, maj):
    NOTES.update(notes_allocine())
    fichier = RACINE / "films.json"
    catalogue = json.loads(fichier.read_text())
    rangs = defaultdict(list)
    brut = defaultdict(dict)  # séances détaillées, pour repérer les changements
    youtube, pays, nouveaux, mp4s, credits = {}, {}, [], {}, {}

    def rattacher(code, titre, m):
        t = trouver(titre, catalogue, m.get("allocine", ""))
        if not t:  # film inconnu : ajouté automatiquement, à vérifier par la revue du mercredi
            t = titre if not titre.isupper() else titre.title()
            catalogue[t] = {"genre": m.get("genre", ""), "duree": duree_txt(m.get("duree")),
                            "affiche": m.get("affiche") or m.get("affiche_ms", ""), "allocine": m.get("allocine", ""),
                            "cat": tri_auto(t, m.get("genre", "")), "sortie": m.get("sortie", ""), "auto": True}
            nouveaux.append(t)
        info = catalogue[t]
        if m.get("sortie") and not info.get("sortie"):
            info["sortie"] = m["sortie"]
        if not info.get("affiche") and (m.get("affiche") or m.get("affiche_ms")):
            info["affiche"] = m.get("affiche") or m.get("affiche_ms")
        return t

    for code, nom in [("erm", "ermitage"), ("par", "cineparadis"), ("mel", "melies")]:
        films, meta = cineparadis(nom, debut, fin)
        for titre, versions in films.items():
            m = dict(meta[titre]); m["affiche_ms"] = m.pop("affiche_ms", "")
            t = rattacher(code, titre, m)
            youtube.setdefault(t, meta[titre]["youtube"])
            pays.setdefault(t, meta[titre]["pays"])
            credits.setdefault(t, meta[titre])
            for v, se in versions.items():
                rangs[t].append([code, v, resume(se), par_jour(se)])
                brut[t].setdefault(code, []).extend(f"{d.isoformat()} {h}" + (" VO" if v == "VO" else "") for d, h, _ in se)
    films, meta_alt = alticine_api(debut, fin)
    if films is None:  # secours : grille PDF
        films, meta_alt = grille_alticine(debut, fin)[0], {}
    for titre, versions in films.items():
        t = rattacher("alt", titre, meta_alt.get(titre, {}))
        if meta_alt.get(titre, {}).get("mp4"):
            mp4s.setdefault(t, meta_alt[titre]["mp4"])
        for v, se in sorted(versions.items()):
            rangs[t].append(["alt", v, resume(se), par_jour(se)])
            brut[t].setdefault("alt", []).extend(f"{d.isoformat()} {h}" + (" VO" if v == "VO" else "") for d, h, _ in se)
    # semaine de cinéma en cours : du mercredi au mardi
    mercredi = debut - dt.timedelta(days=(debut.weekday() - 2) % 7)
    ordre = {"erm": 0, "par": 1, "mel": 2, "alt": 3}
    sortie = []
    for t, info in catalogue.items():
        if t not in rangs:
            continue
        r = sorted(rangs[t], key=lambda x: (ordre[x[0]], x[1]))
        etr = info.get("etranger", etranger_par_pays(pays.get(t), info.get("allocine", "")))
        url, lib = bande_annonce(t, info, youtube.get(t, ""), etr, mp4s.get(t, ""))
        so = info.get("sortie", "")
        nouveau = bool(so) and mercredi <= dt.datetime.strptime(so, "%Y%m%d").date() <= fin
        cat = 2 if info.get("cat") == 2 else (1 if nouveau else 0)
        sortie.append([t, info["genre"], info["duree"], info["affiche"], info["allocine"], r, cat, url, lib]
                      + note_de(info["allocine"], credits.get(t)))
    sortie.sort(key=lambda f: (f[6] == 2, -len(f[5]), f[0]))
    j = lambda d: f"{JOURS_LONGS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]}"
    prog = {"semaine": f"Du {j(debut)} au {j(fin)} {fin.year}", "maj": maj, "note": "", "films": sortie,
            "prochainement": prochainement(fin, catalogue, set(rangs))}
    (RACINE / "programme.js").write_text(
        "// Programme généré par scripts/construire.py — ne pas modifier à la main.\n"
        "// films : [titre, genre, durée, affiche, id Allociné, séances (salle, version, résumé, heures par jour), catégorie, url bande-annonce, libellé, note spectateurs, nb notes, de, avec, synopsis]\n"
        "// prochainement : [titre, genre, durée, affiche, id Allociné, salles, date, heure, catégorie, url BA, libellé, événement, note spectateurs, nb notes, de, avec, synopsis]\n"
        "window.PROGRAMME = " + json.dumps(prog, ensure_ascii=False, indent=0, separators=(",", ":")) + ";\n", encoding="utf8")
    fichier.write_text(json.dumps(catalogue, ensure_ascii=False, indent=1), encoding="utf8")
    # état détaillé, comparé d'un passage à l'autre par scripts/changements.py
    etat = {"debut": debut.isoformat(), "fin": fin.isoformat(),
            "films": {f[0]: {"cat": f[6], "seances": {k: sorted(set(v)) for k, v in brut[f[0]].items()}} for f in sortie},
            "prochainement": {x[0]: {"cat": x[8], "salles": x[5], "date": x[6], "heure": x[7], "evt": x[11]}
                              for x in prog["prochainement"]}}
    (DATA / "etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=0), encoding="utf8")
    print(f"{len(sortie)} films publiés, {len(prog['prochainement'])} à venir")
    for t in nouveaux:
        print("NOUVEAU FILM AJOUTÉ AU CATALOGUE (à vérifier) :", t)


if __name__ == "__main__":
    import zoneinfo
    maintenant = dt.datetime.now(zoneinfo.ZoneInfo("Europe/Paris"))
    if len(sys.argv) >= 3:
        d1, d2 = (dt.date.fromisoformat(x) for x in sys.argv[1:3])
    else:  # d'aujourd'hui au mardi qui suit (fin de la semaine de cinéma)
        d1 = maintenant.date(); d2 = d1 + dt.timedelta(days=(1 - d1.weekday()) % 7)
    jl = JOURS_LONGS[maintenant.weekday()]
    maj = sys.argv[3] if len(sys.argv) > 3 else \
        f"{jl} {maintenant.day}{'er' if maintenant.day == 1 else ''} {MOIS[maintenant.month - 1]} {maintenant.year} à {maintenant:%Hh%M}"
    main(d1, d2, maj)

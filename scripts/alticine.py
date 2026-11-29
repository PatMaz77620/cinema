"""Lit la grille horaire PDF de l'AlTiCiné et sort les séances jour par jour (JSON).

Usage : python3 scripts/alticine.py data/alticine-grille.pdf
Sortie : {"periode": "...", "films": {"TITRE": {"mercredi": ["14h10 VF", ...], ...}}}
"""
import json, re, sys
import pdfplumber

JOURS = ["mercredi", "jeudi", "vendredi", "samedi", "dimanche", "lundi", "mardi"]
HEURE = re.compile(r"^\d{1,2}h(\d{2})?$")


def lire(chemin):
    with pdfplumber.open(chemin) as pdf:
        mots = [w for p in pdf.pages for w in p.extract_words(keep_blank_chars=False)]
    periode = " ".join(w["text"] for w in mots if abs(w["top"] - mots[0]["top"]) < 3)
    # colonnes des jours : chaque jour couvre deux sous-colonnes d'horaires
    ligne_jours = next(w["top"] for w in mots if w["text"] == "mercredi")
    entetes = sorted((w["x0"], w["text"]) for w in mots
                     if w["text"] in JOURS and abs(w["top"] - ligne_jours) < 2)
    bornes = [(x - 15, j) for x, j in entetes]
    x_min = bornes[0][0] - 5
    # titres : lignes à gauche de la grille qui contiennent une durée « (1h45) »
    lignes = {}
    for w in mots:
        if w["x1"] < x_min:
            lignes.setdefault(round(w["top"]), []).append(w)
    titres = []
    for top, ws in sorted(lignes.items()):
        txt = " ".join(x["text"] for x in sorted(ws, key=lambda x: x["x0"]))
        if re.search(r"\(\d+h\d*\)", txt):
            titres.append((top, txt))
    films = {}
    for w in mots:
        if not HEURE.match(w["text"]) or w["x0"] < x_min:
            continue
        jour = [j for b, j in bornes if w["x0"] >= b][-1]
        top, titre = min(titres, key=lambda t: abs(t[0] - w["top"]))
        if abs(top - w["top"]) > 9:
            continue
        suite = [x["text"] for x in mots if abs(x["top"] - w["top"]) < 2
                 and 0 < x["x0"] - w["x1"] < 8 and not HEURE.match(x["text"])]
        films.setdefault(titre, {j: [] for j in JOURS})[jour].append(
            (w["text"] + (" " + suite[0] if suite else ""), w["x0"], w["top"]))
    # tri des séances de chaque jour par heure
    def cle(h):
        m = re.match(r"(\d+)h(\d*)", h[0]); return int(m[1]) * 60 + int(m[2] or 0)
    films = {t: {j: [h[0] for h in sorted(v, key=cle)] for j, v in d.items() if v} for t, d in films.items()}
    return {"periode": periode, "films": films}


if __name__ == "__main__":
    print(json.dumps(lire(sys.argv[1]), ensure_ascii=False, indent=1))

#!/usr/bin/env python3
"""
Compute a set of aggregate statistics/overviews from the begraafplaatsen
dataset + RCE-extracten, for a standalone statistiekenpagina (wens van
de opdrachtgever, 2026-08-26: "zoveel mogelijk overzichten, tabellen enzo... meeste
kerkhoven liggen bij een molen, etc").

Input:
  data/generated/analyse.geojson
  data/rce/rijksmonumenten.geojson

Output:
  data/generated/statistieken.json

Alle metrische berekeningen (afstand) draaien in EPSG:28992 (RD New), net
als scripts/analyse_spatial.py -- nooit in WGS84-graden.

De bron zelf heeft geen "gemeente"-veld, alleen "plaats" (dorp/stad) -- dat
is niet hetzelfde na een herindeling (meerdere plaatsen kunnen bij één
gemeente horen, en een plaatsnaam kan bij een andere gemeente horen dan
zijn eigen naam doet vermoeden, bv. Oudenhoorn -> Voorne aan Zee). Sinds
2026-08-27 (wens van de opdrachtgever) voegt scripts/analyse_spatial.py een echt
`gemeente`-veld toe via een spatial join tegen
data/pdok/gemeenten-zuid-holland.geojson (scripts/fetch_gemeentegrenzen.py),
dus dit script levert tabellen zowel per plaats als per gemeente.

Run bij elke build, na scripts/analyse_spatial.py. Alleen lezen + 1
outputbestand wegschrijven, idempotent.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform
from shapely.strtree import STRtree

from excel_koppeling import load_excel_rijen, plaats_sleutel

REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATED_DIR = REPO_ROOT / "data" / "generated"
RCE_DIR = REPO_ROOT / "data" / "rce"
KROONJUWELEN_PATH = REPO_ROOT / "data" / "zuid-holland" / "chs-kroonjuwelen.geojson"
WERELDERFGOED_PATH = REPO_ROOT / "data" / "zuid-holland" / "werelderfgoed.geojson"
OUT_PATH = GENERATED_DIR / "statistieken.json"
COMPLEXEN_JSON = RCE_DIR / "complexen.json"

to_rd = Transformer.from_crs("EPSG:4326", "EPSG:28992", always_xy=True).transform

# Functiecategorieen (RCE oorspronkelijke_functie_kort) voor de aparte
# "nabijheid tot landmark X"-tabellen. Woningen van de beheerder/molenaar
# bewust uitgesloten -- dat is niet de molen/het kasteel zelf.
MOLEN_FUNCTIES = {
    "Molen", "Industrie- en poldermolen", "Korenmolen",
    "Ondermolen", "Bovenmolen", "Boezemmolen",
}
KASTEEL_FUNCTIES = {"Kasteel, buitenplaats"}
KERK_FUNCTIES = {"Kerk", "Kerk en kerkonderdeel"}
# Voor de "begraafplaats is zelf een rijksmonument"-tabel: functies die een
# begraafplaats of een integraal onderdeel ervan aanduiden.
BEGRAAFPLAATS_FUNCTIES = {
    "Begraafplaats", "Begraafplaats en -onderdelen", "Begraafplaatshek",
    "Begraafplaatsaula", "Dierenbegraafplaats",
}

def load(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)["features"]


def beschermd_volgens_excel(begraafplaatsen: list[dict]) -> dict | None:
    """Begraafplaatsen die volgens de Excel van de domeinexpert (kolom
    "Rijksmonument" = Ja) zelf rijksmonument zijn of een beschermd onderdeel
    bevatten. Naast `begraafplaats_als_rijksmonument` (die uit de RCE-data
    komt en alleen monumenten met een begraafplaats-functie telt die op of
    aan het terrein liggen) -- de domeinexpert vroeg 2026-10-19 om dit
    onderscheid, omdat ook onderdelen (hek, poortgebouw, kapel, baarhuisje,
    grafkelder) beschermd kunnen zijn. De kolom "Beschermd deel" wordt
    ongewijzigd overgenomen: geen eigen indeling, de Excel is leidend.

    Het nummer in de Excel is een rijksmonumentnummer OF een complexnummer
    (2026-10-20: "inclusief complexnummers zou mooi zijn"). Complexen worden
    opgelost via data/rce/complexen.json (scripts/fetch_complexen.py); per rij
    staat hoeveel onderdelen er zijn en hoeveel daarvan op of vlak bij het
    terrein liggen (uit `rijksmonument_relations`, gebouwde monumenten tot
    250 m).

    Leest de PII-vrije datering-CSV; None als die niet bestaat."""
    rijen = load_excel_rijen()
    if not rijen:
        return None
    complexen = json.loads(COMPLEXEN_JSON.read_text(encoding="utf-8"))["complexen"] if COMPLEXEN_JSON.exists() else {}

    # terrein per Excel-rij (Nr is niet uniek: de plaats beslist bij dubbele nummers)
    terrein_per_rij: dict = {}
    for f in begraafplaatsen:
        e = f["properties"].get("excel")
        if e:
            terrein_per_rij.setdefault(e["nr"], []).append(f["properties"])

    lijst = []
    for r in rijen:
        if not r["rijksmonument"]:
            continue
        kandidaten = terrein_per_rij.get(r["nr"], [])
        if len(kandidaten) > 1:
            kandidaten = [p for p in kandidaten if plaats_sleutel(p["plaats"]) == plaats_sleutel(r["plaats"])] or kandidaten
        terrein = kandidaten[0] if len(kandidaten) == 1 else None
        complex_ = complexen.get(r["rmonr"]) if r["rmonr"] else None
        nummers = complex_["onderdelen"] if complex_ else ([r["rmonr"]] if r["rmonr"] else [])
        afstand_per_nummer = {
            rel["rijksmonumentnummer"]: rel["distance_m"] for rel in (terrein["rijksmonument_relations"] if terrein else [])
        }
        afstanden = [afstand_per_nummer[n] for n in nummers if n in afstand_per_nummer]
        lijst.append({
            "nr": r["nr"],
            # naam van het gekoppelde terrein: daar zijn naamcorrecties al toegepast
            "naam": terrein["naam"] if terrein else r["naam_verordening"],
            "plaats": r["plaats"],
            "gemeente": r["gemeente"],
            "rmonr": r["rmonr"],
            "soort": "complex" if complex_ else "rijksmonument",
            "complex_naam": complex_["naam"] if complex_ else None,
            "onderdelen_aantal": len(nummers),
            "onderdelen_op_terrein": sum(1 for d in afstanden if d == 0),
            "onderdelen_binnen_50m": sum(1 for d in afstanden if d <= 50),
            "dichtstbij_m": min(afstanden) if afstanden else None,
            "terrein_gekoppeld": terrein is not None,
            "beschermd_deel": r["beschermd_deel"],
        })
    lijst.sort(key=lambda x: (x["plaats"].lower(), x["naam"].lower()))
    delen = Counter(x["beschermd_deel"] or "(niet ingevuld)" for x in lijst)
    return {
        "aantal": len(lijst),
        "totaal_begraafplaatsen_in_excel": len(rijen),
        "aantal_complexen": sum(1 for x in lijst if x["soort"] == "complex"),
        "onderdelen_in_complexen": sum(x["onderdelen_aantal"] for x in lijst if x["soort"] == "complex"),
        "gemeentelijk_monument_aantal": sum(1 for r in rijen if r["gemeentelijk_monument"]),
        "lijst": lijst,
        "beschermd_deel_aantallen": [{"tekst": k, "aantal": v} for k, v in delen.most_common()],
    }


def terrain_rd_geom(feature: dict):
    return transform(to_rd, shape(feature["geometry"]))


def monument_point_rd(feature: dict):
    geom = shape(feature["geometry"])
    if geom.geom_type != "Point":
        geom = geom.centroid
    return transform(to_rd, geom)


def nabijheid_tot_categorie(begraafplaatsen: list[dict], terrain_geoms: list, rijksmonumenten: list[dict], functies: set[str], thresholds=(25, 50, 100)) -> dict | None:
    """Voor elke begraafplaats de afstand tot het dichtstbijzijnde
    rijksmonument in `functies`, ongeacht de 250m-grens van de al
    opgeslagen rijksmonument_relations (die dekt dit niet voor bv. een
    molen op 600m die nog steeds relevant/zichtbaar is). Drempels op
    25/50/100m (2026-08-27, wens van de opdrachtgever: "> 100 is niet interessant
    genoeg") -- de eerdere 250/500/1000m-drempels zaten te ruim voor een
    zinvolle "dichtbij"-vraag."""
    cat_feats = [f for f in rijksmonumenten if f["properties"].get("oorspronkelijke_functie_kort") in functies]
    if not cat_feats:
        return None
    cat_geoms = [monument_point_rd(f) for f in cat_feats]
    tree = STRtree(cat_geoms)
    rows = []
    for f, terrain_rd in zip(begraafplaatsen, terrain_geoms):
        i = tree.nearest(terrain_rd)
        rows.append({
            "naam": f["properties"]["naam"],
            "plaats": f["properties"]["plaats"],
            "monument_naam": cat_feats[i]["properties"].get("naam"),
            "distance_m": round(terrain_rd.distance(cat_geoms[i]), 1),
        })
    rows.sort(key=lambda r: r["distance_m"])
    return {
        "aantal_in_categorie": len(cat_feats),
        "binnen": {str(t): sum(1 for r in rows if r["distance_m"] <= t) for t in thresholds},
        "dichtstbij": rows[:10],
        "verste": rows[-1],
    }


# Histogrambuckets voor de datering-overzichten (wens van de opdrachtgever
# na een xlsx/csv van de domeinexpert, 2026-09-01) -- gebaseerd op de
# feitelijke spreiding van de bekende jaartallen (1524-2022, met een
# duidelijke concentratie 1800-1949) plus een aparte bucket voor punten die
# alleen een periode ("Middeleeuwen") hebben, geen jaartal. De knip bij 1829
# is bewust, geen ronde eeuwgrens: het Koninklijk Besluit van 1829 verbood
# begraven in en rond de kerk binnen de bebouwde kom, de aanleiding voor de
# aanleg van losse begraafplaatsen buiten de dorpskern (wens van de
# opdrachtgever, 2026-09-07: "1829 is een watershed, die scheiding moet te
# zien zijn"). Zelfde buckets als de datering-filter in src/app.js
# (DATERING_BUCKETS) -- hou ze gesynchroniseerd als een van de twee wijzigt.
DATERING_BUCKETS = [
    ("Middeleeuws (periode bekend, geen jaartal)", None, None),
    ("voor 1829 (verbod op kerkbegraving)", None, 1829),
    ("1829-1849", 1829, 1850),
    ("1850-1899", 1850, 1900),
    ("1900-1949", 1900, 1950),
    ("1950-1999", 1950, 2000),
    ("2000-heden", 2000, None),
]


def datering_stats(begraafplaatsen: list[dict]) -> dict:
    """Datering van de 448 begraafplaatsen zelf (via de nearest-match-koppeling
    in scripts/analyse_spatial.py, properties["datering"]) -- dezelfde bron
    als het jaartal/periode-veld in het begraafplaats-popup en de
    datering-filter, dus deze cijfers kloppen 1-op-1 met wat de kaart toont."""
    dateringen = [f["properties"].get("datering") for f in begraafplaatsen]

    met_jaartal = [d for d in dateringen if d and d.get("jaartal")]
    met_alleen_periode = [d for d in dateringen if d and d.get("periode") and not d.get("jaartal")]
    onbekend = len(dateringen) - len(met_jaartal) - len(met_alleen_periode)

    histogram = []
    for label, lo, hi in DATERING_BUCKETS:
        if lo is None and hi is None:
            aantal = len(met_alleen_periode)
        elif lo is None:
            aantal = sum(1 for d in met_jaartal if d["jaartal"] < hi)
        elif hi is None:
            aantal = sum(1 for d in met_jaartal if d["jaartal"] >= lo)
        else:
            aantal = sum(1 for d in met_jaartal if lo <= d["jaartal"] < hi)
        histogram.append({"label": label, "aantal": aantal})

    oudste_feats = sorted(
        (f for f in begraafplaatsen if (f["properties"].get("datering") or {}).get("jaartal")),
        key=lambda f: f["properties"]["datering"]["jaartal"],
    )[:10]
    return {
        "aantal": len(begraafplaatsen),
        "aantal_met_jaartal": len(met_jaartal),
        "aantal_met_alleen_periode": len(met_alleen_periode),
        "aantal_onbekend": onbekend,
        "histogram": histogram,
        "oudste": [
            {
                "naam": f["properties"]["naam"],
                "plaats": f["properties"]["plaats"],
                "jaartal": f["properties"]["datering"]["jaartal"],
                "circa": f["properties"]["datering"].get("jaartal_circa", False),
            }
            for f in oudste_feats
        ],
    }


def main() -> None:
    begraafplaatsen = load(GENERATED_DIR / "analyse.geojson")
    rijksmonumenten = load(RCE_DIR / "rijksmonumenten.geojson")
    terrain_geoms = [terrain_rd_geom(f) for f in begraafplaatsen]

    functie_by_nummer = {
        f["properties"]["rijksmonumentnummer"]: f["properties"].get("oorspronkelijke_functie_kort")
        for f in rijksmonumenten
    }

    # --- Basisstatistieken ---
    n = len(begraafplaatsen)
    areas = [f["properties"]["oppervlakte_m2"] for f in begraafplaatsen]
    geruimd = [f for f in begraafplaatsen if f["properties"]["geruimd"] is True]
    niet_geruimd = [f for f in begraafplaatsen if f["properties"]["geruimd"] is False]
    conflict = [f for f in begraafplaatsen if f["properties"].get("status_conflict")]
    largest = max(begraafplaatsen, key=lambda f: f["properties"]["oppervlakte_m2"])
    smallest = min(begraafplaatsen, key=lambda f: f["properties"]["oppervlakte_m2"])
    basis = {
        "totaal": n,
        "totaal_ha": round(sum(areas) / 10000, 1),
        "niet_geruimd": len(niet_geruimd),
        "geruimd": len(geruimd),
        "geruimd_pct": round(100 * len(geruimd) / n, 1),
        "statusconflict": len(conflict),
        "gemiddelde_m2": round(statistics.mean(areas), 1),
        "mediaan_m2": round(statistics.median(areas), 1),
        "grootste": {
            "naam": largest["properties"]["naam"], "plaats": largest["properties"]["plaats"],
            "m2": largest["properties"]["oppervlakte_m2"], "ha": largest["properties"]["oppervlakte_ha"],
        },
        "kleinste": {
            "naam": smallest["properties"]["naam"], "plaats": smallest["properties"]["plaats"],
            "m2": smallest["properties"]["oppervlakte_m2"],
        },
    }

    # --- Per plaats / per gemeente (zelfde rijvorm, dus 1 helper) ---
    def group_rows(group_key: str) -> dict:
        by_group = defaultdict(list)
        for f in begraafplaatsen:
            by_group[f["properties"][group_key]].append(f["properties"])
        rows = []
        for value, feats in by_group.items():
            g = sum(1 for p in feats if p["geruimd"] is True)
            rows.append({
                group_key: value,
                "aantal": len(feats),
                "geruimd": g,
                "totaal_m2": round(sum(p["oppervlakte_m2"] for p in feats), 0),
            })
        return {
            "meeste_begraafplaatsen": sorted(rows, key=lambda r: -r["aantal"])[:10],
            "meeste_geruimd": sorted(rows, key=lambda r: (-r["geruimd"], -r["aantal"]))[:10],
            "volledig_geruimd": sorted(
                [r for r in rows if r["aantal"] >= 2 and r["geruimd"] == r["aantal"]],
                key=lambda r: -r["aantal"],
            ),
            "grootste_totale_oppervlakte": sorted(rows, key=lambda r: -r["totaal_m2"])[:10],
        }

    per_plaats = group_rows("plaats")
    per_gemeente = group_rows("gemeente")

    # --- Beschermd gezicht ---
    in_gezicht = [f for f in begraafplaatsen if f["properties"]["in_beschermd_gezicht"] != "none"]
    top_plaats_gezicht = [
        {"plaats": p, "aantal": c} for p, c in Counter(f["properties"]["plaats"] for f in in_gezicht).most_common(10)
    ]
    top_gemeente_gezicht = [
        {"gemeente": g, "aantal": c} for g, c in Counter(f["properties"]["gemeente"] for f in in_gezicht).most_common(10)
    ]
    beschermd_gezicht = {
        "totaal": len(in_gezicht),
        "pct": round(100 * len(in_gezicht) / n, 1),
        "top_plaatsen": top_plaats_gezicht,
        "top_gemeenten": top_gemeente_gezicht,
    }

    # --- Rijksmonumenten nabijheid (bestaande relaties, tot 250m bewaard) ---
    def rm_count_100m(props):
        return len([r for r in props["rijksmonument_relations"] if r["distance_m"] <= 100])

    ranked_rm = sorted(begraafplaatsen, key=lambda f: -rm_count_100m(f["properties"]))[:10]
    functie_counter = Counter()
    for f in begraafplaatsen:
        for r in f["properties"]["rijksmonument_relations"]:
            if r["distance_m"] > 100:
                continue
            functie = functie_by_nummer.get(r["rijksmonumentnummer"])
            if functie:
                functie_counter[functie] += 1
    # ceo:heeftMonumentAard, los van nabijheid tot een begraafplaats -- gewoon
    # de verdeling van alle rijksmonumenten in de bbox (wens van de opdrachtgever,
    # 2026-08-27: aan/uit-toggle gebouwd/archeologisch in de viewer, zelfde
    # veld ook hier als simpel overzicht).
    aard_counter = Counter(f["properties"].get("monument_aard") or "onbekend" for f in rijksmonumenten)
    rijksmonumenten_stats = {
        "gemiddeld_binnen_100m": round(statistics.mean(rm_count_100m(f["properties"]) for f in begraafplaatsen), 2),
        "meeste_binnen_100m": [
            {"naam": f["properties"]["naam"], "plaats": f["properties"]["plaats"], "aantal_100m": rm_count_100m(f["properties"])}
            for f in ranked_rm
        ],
        "zonder_rijksmonument_binnen_250m": sum(1 for f in begraafplaatsen if not f["properties"]["rijksmonument_relations"]),
        "top_functies_nabij_100m": [{"functie": k, "aantal": v} for k, v in functie_counter.most_common(10)],
        "aantal_naar_aard": [{"aard": k, "aantal": v} for k, v in aard_counter.most_common()],
    }

    # --- Begraafplaats is zelf een rijksmonument ---
    zelf_rijksmonument = {}
    for f in begraafplaatsen:
        p = f["properties"]
        for r in p["rijksmonument_relations"]:
            if r["relation"] not in ("inside_on_site", "touches"):
                continue
            functie = functie_by_nummer.get(r["rijksmonumentnummer"])
            if functie in BEGRAAFPLAATS_FUNCTIES:
                key = (p["naam"], p["plaats"])
                zelf_rijksmonument[key] = functie
    begraafplaats_als_rijksmonument = {
        "aantal": len(zelf_rijksmonument),
        "lijst": [{"naam": k[0], "plaats": k[1], "functie": v} for k, v in sorted(zelf_rijksmonument.items())],
    }

    # --- Nabijheid tot molen / kasteel / kerk (eigen berekening, los van de
    # 100/250m-grenzen van rijksmonument_relations) ---
    molen = nabijheid_tot_categorie(begraafplaatsen, terrain_geoms, rijksmonumenten, MOLEN_FUNCTIES)
    kasteel = nabijheid_tot_categorie(begraafplaatsen, terrain_geoms, rijksmonumenten, KASTEEL_FUNCTIES)
    kerk = nabijheid_tot_categorie(begraafplaatsen, terrain_geoms, rijksmonumenten, KERK_FUNCTIES)

    # --- Archeologie ---
    nearest_arch = sorted(
        (f for f in begraafplaatsen if f["properties"].get("archeologische_rm_nearest")),
        key=lambda f: f["properties"]["archeologische_rm_nearest"]["distance_m"],
    )[:5]
    archeologie = {
        "overlapt_aantal": sum(1 for f in begraafplaatsen if f["properties"]["archeologische_rm_count"] > 0),
        "dichtstbij": [
            {
                "naam": f["properties"]["naam"], "plaats": f["properties"]["plaats"],
                "distance_m": f["properties"]["archeologische_rm_nearest"]["distance_m"],
            }
            for f in nearest_arch
        ],
    }

    # --- Ingangen ---
    afstanden = [
        f["properties"]["ingang_afstand_tot_terrein_m"] for f in begraafplaatsen
        if f["properties"].get("ingang_afstand_tot_terrein_m") is not None
    ]
    verste_ingang = max(
        begraafplaatsen, key=lambda f: f["properties"].get("ingang_afstand_tot_terrein_m") or 0
    )
    ingangen = {
        "gedeeld_aantal": sum(1 for f in begraafplaatsen if f["properties"].get("ingang_gedeeld")),
        "gemiddelde_afstand_m": round(statistics.mean(afstanden), 1) if afstanden else None,
        "verste": {
            "naam": verste_ingang["properties"]["naam"],
            "plaats": verste_ingang["properties"]["plaats"],
            "afstand_m": verste_ingang["properties"].get("ingang_afstand_tot_terrein_m"),
        },
    }

    datering = datering_stats(begraafplaatsen)

    # --- Kroonjuwelen cultureel erfgoed (CHS Provincie Zuid-Holland) ---
    # Alle twaalf gebieden in de tabel, ook die zonder begraafplaats: een nul
    # is hier een uitkomst, geen ontbrekend gegeven.
    in_kroonjuweel = [f["properties"] for f in begraafplaatsen if f["properties"]["in_kroonjuweel"] != "none"]
    kroonjuwelen = {
        "totaal": len(in_kroonjuweel),
        "pct": round(100 * len(in_kroonjuweel) / n, 1),
        "gebieden": [
            {
                "nummer": k["properties"]["Nummer"],
                "naam": k["properties"]["Naam"],
                "begraafplaatsen": sorted(
                    (
                        {
                            "naam": p["naam"],
                            "plaats": p["plaats"],
                            "deels": r["relation"] != "within",
                            "aandeel_binnen": r["aandeel_binnen"],
                        }
                        for p in in_kroonjuweel
                        for r in p["kroonjuweel_relaties"]
                        if r["nummer"] == k["properties"]["Nummer"]
                    ),
                    key=lambda x: (x["plaats"].lower(), x["naam"].lower()),
                ),
            }
            for k in load(KROONJUWELEN_PATH)
        ],
    }

    # --- Drie gebiedslagen van de provincie (2026-12-21) ---
    props_alle = [f["properties"] for f in begraafplaatsen]
    verdwenen = [f["properties"] for f in load(GENERATED_DIR / "verdwenen-begraafplaatsen.geojson")]

    def naam_plaats(p: dict) -> dict:
        return {"naam": p["naam"], "plaats": p["plaats"]}

    in_kern = [p for p in props_alle if p["in_oude_kern"] != "none"]
    oude_kernen = {
        "totaal": len(in_kern),
        "pct": round(100 * len(in_kern) / n, 1),
        "geheel": sum(1 for p in in_kern if p["in_oude_kern"] == "within"),
        "deels": sum(1 for p in in_kern if p["in_oude_kern"] == "intersects"),
        "geruimd": sum(1 for p in in_kern if p["geruimd"]),
        "niet_geruimd": sum(1 for p in in_kern if not p["geruimd"]),
        "per_denominatie": [
            {"denominatie": d, "aantal": c} for d, c in Counter(p["denominatie"] or "(onbekend)" for p in in_kern).most_common()
        ],
        "verdwenen_totaal": len(verdwenen),
        "verdwenen_in_kern": sum(1 for v in verdwenen if v["in_oude_kern"]),
    }

    # Werelderfgoed: per gebied en zone. "property" = het werelderfgoed zelf.
    we_groepen: dict = {}
    for p in props_alle:
        for r in p["werelderfgoed_relaties"]:
            we_groepen.setdefault((r["naam"], r["zone"]), []).append(
                {**naam_plaats(p), "deels": r["relation"] != "within", "aandeel_binnen": r["aandeel_binnen"]}
            )
    we_verdwenen: dict = {}
    for v in verdwenen:
        for r in v["werelderfgoed"]:
            we_verdwenen.setdefault((r["naam"], r["zone"]), []).append(naam_plaats(v))
    werelderfgoed_lagen = sorted(
        {(f["properties"]["naam"], f["properties"]["zone"]) for f in load(WERELDERFGOED_PATH)},
        key=lambda k: (k[0], k[1] != "property"),
    )
    werelderfgoed = {
        "totaal": sum(1 for p in props_alle if p["in_werelderfgoed"] != "none"),
        "in_property": sum(1 for p in props_alle if p["in_werelderfgoed"] == "property"),
        "alleen_bufferzone": sum(1 for p in props_alle if p["in_werelderfgoed"] == "bufferzone"),
        "gebieden": [
            {
                "naam": naam,
                "zone": zone,
                "begraafplaatsen": sorted(we_groepen.get((naam, zone), []), key=lambda x: (x["plaats"].lower(), x["naam"].lower())),
                "verdwenen": we_verdwenen.get((naam, zone), []),
            }
            for naam, zone in werelderfgoed_lagen
        ],
    }

    # Overstroomd gebied 1953: de laag dekt alleen Goeree-Overflakkee, dus de
    # vergelijking is "van de begraafplaatsen op het eiland".
    op_eiland = [p for p in props_alle if p["gemeente"] == "Goeree-Overflakkee"]
    overstroomd = [p for p in props_alle if p["in_overstroomd_1953"] != "none"]
    assert all(p["gemeente"] == "Goeree-Overflakkee" for p in overstroomd), "overstroomd gebied 1953 buiten Goeree-Overflakkee"
    watersnood_1953 = {
        "dekking": "Goeree-Overflakkee",
        "op_eiland": len(op_eiland),
        "overstroomd": len(overstroomd),
        "deels": [
            {**naam_plaats(p), "aandeel_binnen": p["overstroomd_1953_aandeel"]}
            for p in overstroomd
            if p["in_overstroomd_1953"] == "intersects"
        ],
        "niet_overstroomd": sorted(
            (naam_plaats(p) for p in op_eiland if p["in_overstroomd_1953"] == "none"),
            key=lambda x: (x["plaats"].lower(), x["naam"].lower()),
        ),
        "verdwenen": [naam_plaats(v) for v in verdwenen if v["in_overstroomd_1953"]],
    }

    stats = {
        "basis": basis,
        "per_plaats": per_plaats,
        "per_gemeente": per_gemeente,
        "beschermd_gezicht": beschermd_gezicht,
        "kroonjuwelen": kroonjuwelen,
        "oude_kernen": oude_kernen,
        "werelderfgoed": werelderfgoed,
        "watersnood_1953": watersnood_1953,
        "rijksmonumenten": rijksmonumenten_stats,
        "begraafplaats_als_rijksmonument": begraafplaats_als_rijksmonument,
        "beschermd_volgens_excel": beschermd_volgens_excel(begraafplaatsen),
        "molen": molen,
        "kasteel": kasteel,
        "kerk": kerk,
        "archeologie": archeologie,
        "ingangen": ingangen,
        "datering": datering,
    }

    OUT_PATH.write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"statistieken geschreven -> {OUT_PATH}")
    print(f"  {basis['totaal']} begraafplaatsen, {begraafplaats_als_rijksmonument['aantal']} zelf rijksmonument, "
          f"{molen['binnen']['100']} binnen 100m van een molen, {kerk['binnen']['100']} binnen 100m van een kerk")


if __name__ == "__main__":
    main()

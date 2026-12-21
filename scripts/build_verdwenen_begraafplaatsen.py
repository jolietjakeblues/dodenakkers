#!/usr/bin/env python3
"""
Verwerkt "Verdwenen begraafplaatsen" van de domeinexpert (data/Verdwenen.kmz, 907
punten landelijk) tot een aparte referentielaag voor de viewer -- niet de
tekstzoekactie/rijksmonument-heuristieken van
scripts/compute_kandidaat_begraafplaatsen.py, maar de eigen, geverifieerde
kennis van de domeinexpert over begraafplaatsen die niet meer bestaan.

Andere aard dan zowel de hoofddataset (Begraafplaatsen Zuid-Holland: actueel
bestaande terreinen met polygoon+ingang) als de EXPERIMENTELE kandidatenpagina
(onzekere, automatisch gevonden aanwijzingen): dit zijn punten, geen
polygonen (er is geen terrein meer om te tonen), en ze zijn niet
"experimenteel" -- het is eigen historische kennis van de domeinexpert, alleen niet
(per se) verwerkt in de hoofdbron.

Elk placemark heeft alleen een naam ("Verdwenen NNNN", betekenisloos) en een
description-veld met de eigenlijke naam + plaats, bv. "Oude joodse
begraafplaats, Leiden" of "NH kerkhof, Giessenburg (verdwenen)". Plaats =
tekst na de laatste komma; eventuele "(geruimd)"/"(verdwenen)"-annotatie
wordt er als apart veld uitgehaald.

Filtert tot Zuid-Holland via de provinciepolygoon (907 landelijk -> 92 in
ZH).

Had tot 2026-08-28 ook een ruwe naam+plaats-heuristiek (in_hoofddataset) die
liet zien welke punten "al bekend" leken in Begraafplaatsen Zuid-Holland --
verwijderd op verzoek van de opdrachtgever: dit zijn stuk voor stuk
geverifieerde locaties, geen kandidaat-indicatie zoals de kandidatenpagina.
Ook wanneer zo'n punt vlak bij een bestaand restant ligt, staat het op
zichzelf. Alle 92 punten tonen dus nu gelijk, zonder onderscheid.

Aanvullingen (2026-12-14, wijzigingenlijst van de domeinexpert, punten 24 en 25):
  - data/Wijzigingen 2026-12-14 Zuid-Holland.kmz: 6 nieuwe verdwenen kerkhoven
    ("Verdwenen 0925/0929/0930/0931/0932/0933": Bleiswijk, Nieuwenhoorn,
    Monster, Poeldijk, Boven-Hardinxveld, Hardinxveld-Giessendam). Alleen de
    placemarks met een description tellen mee; de terreinen/ingangen in
    dezelfde kmz horen bij de hoofddataset (scripts/fix_wijzigingen_2026_12_14.py).
  - data/verdwenen-aanvullingen.csv: punten zonder kmz-bron, met reden en
    herkomst per rij. Nu 1: RK begraafplaats, Oude Wetering (was een geruimd
    terrein in de hoofddataset, inmiddels bebouwd).
Samen 92 -> 99 in Zuid-Holland.

Output:
  data/generated/verdwenen-begraafplaatsen.geojson
"""
from __future__ import annotations

import csv
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely.geometry import Point, shape

from plaatsnamen import officiele_plaats

REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATED_DIR = REPO_ROOT / "data" / "generated"
PDOK_DIR = REPO_ROOT / "data" / "pdok"
KMZ_PATH = REPO_ROOT / "data" / "Verdwenen.kmz"
# Nagestuurde kmz's met extra verdwenen punten (zelfde opzet als Verdwenen.kmz).
AANVULLENDE_KMZS = [REPO_ROOT / "data" / "Wijzigingen 2026-12-14 Zuid-Holland.kmz"]
AANVULLINGEN_CSV = REPO_ROOT / "data" / "verdwenen-aanvullingen.csv"
# Bevestigde correcties op een naam uit de kmz (id, veld, oude_waarde,
# nieuwe_waarde, reden, datum, bron). De id blijft die van de oude naam.
CORRECTIES_CSV = REPO_ROOT / "data" / "verdwenen-correcties.csv"
# Gebiedslagen van de provincie (scripts/fetch_chs_kroonjuwelen.py en
# fetch_chs_gebieden.py): in welk gebied ligt het punt? Geen vergelijking met
# de hoofddataset, alleen punt-in-vlak. Een verdwenen punt is een plek bij
# benadering, dus een punt vlak bij een grens kan aan de verkeerde kant vallen.
ZH_DIR = REPO_ROOT / "data" / "zuid-holland"
OUT_PATH = GENERATED_DIR / "verdwenen-begraafplaatsen.geojson"

KML_NS = {"kml": "http://www.opengis.net/kml/2.2"}

STATUS_PATTERN = re.compile(r"\((geruimd|verdwenen)\)", re.IGNORECASE)

# Alleen voor de sleutel (id): de id's zijn ooit gemaakt met "Den Haag" voor
# "'s-Gravenhage" en moeten gelijk blijven (oude_kaarten.json, permalinks). De
# getoonde plaatsnaam volgt daarna de officiele spelling, zie main().
PLAATS_ALIASEN = {"'s-gravenhage": "Den Haag"}


def slug(tekst: str) -> str:
    tekst = unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", tekst.lower()).strip("-")


def parse_kmz(path: Path) -> list[dict]:
    with zipfile.ZipFile(path) as z:
        kml_name = next(n for n in z.namelist() if n.endswith(".kml"))
        with z.open(kml_name) as f:
            root = ET.parse(f).getroot()

    items = []
    for pm in root.findall(".//kml:Placemark", KML_NS):
        desc_el = pm.find("kml:description", KML_NS)
        desc = (desc_el.text or "").strip() if desc_el is not None else ""
        coords_el = pm.find("kml:Point/kml:coordinates", KML_NS)
        if coords_el is None or not desc:
            continue
        lon_str, lat_str, *_ = coords_el.text.strip().split(",")
        items.append({"omschrijving": desc, "lon": float(lon_str), "lat": float(lat_str)})
    return items


def load_aanvullingen(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return [
            {"omschrijving": r["omschrijving"].strip(), "lon": float(r["lon"]), "lat": float(r["lat"])}
            for r in csv.DictReader(f)
        ]


def split_naam_plaats(omschrijving: str) -> tuple[str, str, str | None]:
    status_match = STATUS_PATTERN.search(omschrijving)
    status = status_match.group(1).lower() if status_match else None
    tekst = STATUS_PATTERN.sub("", omschrijving).strip()
    if "," in tekst:
        naam, plaats = tekst.rsplit(",", 1)
        plaats = plaats.strip()
        plaats = PLAATS_ALIASEN.get(plaats.lower(), plaats)
        return naam.strip(), plaats, status
    return tekst, "", status


def main() -> None:
    landelijk = parse_kmz(KMZ_PATH)
    assert len(landelijk) == 907, f"Verdwenen.kmz: verwacht 907 punten, gevonden {len(landelijk)}"
    aanvullend = [item for kmz in AANVULLENDE_KMZS for item in parse_kmz(kmz)]
    assert len(aanvullend) == 6, f"aanvullende kmz's: verwacht 6 verdwenen punten, gevonden {len(aanvullend)}"
    handmatig = load_aanvullingen(AANVULLINGEN_CSV)
    assert len(handmatig) == 1, f"{AANVULLINGEN_CSV.name}: verwacht 1 rij, gevonden {len(handmatig)}"
    alle_items = landelijk + aanvullend + handmatig

    provincie = json.load(open(PDOK_DIR / "provincie-zuid-holland.geojson", encoding="utf-8"))
    provincie_geom = shape(provincie["features"][0]["geometry"])

    punten = []
    for item in alle_items:
        punt = Point(item["lon"], item["lat"])
        if not provincie_geom.contains(punt):
            continue
        naam, plaats, status = split_naam_plaats(item["omschrijving"])
        punten.append({
            "id": None,  # onderaan ingevuld, na het sorteren
            "naam": naam,
            "plaats": plaats,
            "status_vermeld": status,
            "lon": round(item["lon"], 6),
            "lat": round(item["lat"], 6),
        })

    # Aanvullingen liggen per definitie in Zuid-Holland: valt er een buiten de
    # provinciepolygoon, dan klopt een coordinaat niet.
    assert len(punten) == 99, f"verdwenen in Zuid-Holland: verwacht 99 (92 + 6 + 1), gevonden {len(punten)}"

    punten.sort(key=lambda k: (k["plaats"], k["naam"]))

    # Leesbare, stabiele sleutel (voor oude_kaarten.json en permalinks): plaats + naam.
    for punt in punten:
        punt["id"] = "vd-" + slug(f"{punt['plaats']} {punt['naam']}")
    assert len({p["id"] for p in punten}) == len(punten), "dubbele sleutel bij verdwenen begraafplaatsen"

    def vlakken(bestand: str) -> list[tuple[dict, object]]:
        fc = json.load(open(ZH_DIR / bestand, encoding="utf-8"))
        return [(f["properties"], shape(f["geometry"]).buffer(0)) for f in fc["features"]]

    oude_kernen = vlakken("chs-oude-kernen.geojson")
    watersnood = vlakken("chs-watersnood-1953.geojson")
    werelderfgoed = vlakken("werelderfgoed.geojson")
    kroonjuwelen = vlakken("chs-kroonjuwelen.geojson")
    for punt in punten:
        p = Point(punt["lon"], punt["lat"])
        punt["in_oude_kern"] = any(g.contains(p) for _, g in oude_kernen)
        punt["in_overstroomd_1953"] = any(g.contains(p) for _, g in watersnood)
        punt["werelderfgoed"] = [
            {"naam": props["naam"], "zone": props["zone"]} for props, g in werelderfgoed if g.contains(p)
        ]
        punt["kroonjuweel"] = [
            {"nummer": props["Nummer"], "naam": props["Naam"]} for props, g in kroonjuwelen if g.contains(p)
        ]

    # Naamcorrecties van de domeinexpert, NA het maken van de sleutel: de id
    # (oude_kaarten.json, permalinks) blijft gelijk. De naam uit de kmz blijft
    # bewaard als `naam_bron`. Een correctie die niet (meer) past is een fout.
    per_id = {p["id"]: p for p in punten}
    with CORRECTIES_CSV.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            assert r["veld"] == "naam", f"{CORRECTIES_CSV.name}: alleen het veld naam wordt ondersteund"
            punt = per_id.get(r["id"])
            assert punt is not None, f"{CORRECTIES_CSV.name}: onbekende id {r['id']}"
            assert punt["naam"] == r["oude_waarde"], f"{r['id']}: naam is {punt['naam']!r}, verwacht {r['oude_waarde']!r}"
            punt["naam_bron"] = punt["naam"]
            punt["naam"] = r["nieuwe_waarde"]

    # Plaatsnaam in officiele spelling (BAG-woonplaatsen, scripts/plaatsnamen.py),
    # pas NA het maken van de sleutel: de id's (en daarmee oude_kaarten.json en
    # permalinks) blijven op de oude schrijfwijze gebaseerd en dus gelijk.
    for punt in punten:
        punt["plaats_kaart"] = punt["plaats"]
        punt["plaats"], _ = officiele_plaats(punt["plaats"])
    punten.sort(key=lambda k: (k["plaats"], k["naam"]))

    out = {
        "type": "FeatureCollection",
        "waarschuwing": (
            "Bron: de domeinexpert (data/Verdwenen.kmz en latere aanvullingen), niet de automatische "
            "kandidaat-signalen op kandidaten.html. Dit zijn geverifieerde "
            "locaties, geen kandidaat-indicatie -- ook een punt vlak bij een "
            "bestaand restant staat op zichzelf. Punten, geen "
            "terreinpolygoon: de begraafplaats bestaat niet meer, alleen de "
            "historische locatie is bekend."
        ),
        "aantal_landelijk": len(landelijk),
        "aantal_aanvullingen": len(aanvullend) + len(handmatig),
        "features": [
            {
                "type": "Feature",
                "properties": {k: v for k, v in punt.items() if k not in ("lon", "lat")},
                "geometry": {"type": "Point", "coordinates": [punt["lon"], punt["lat"]]},
            }
            for punt in punten
        ],
    }
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"verdwenen begraafplaatsen geschreven -> {OUT_PATH}")
    print(f"  {len(landelijk)} landelijk + {len(aanvullend) + len(handmatig)} aanvullingen, {len(punten)} in Zuid-Holland")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Spatial join between the base cemetery dataset and the RCE extracts.

Input:
  data/generated/begraafplaatsen.geojson  (terrain, WGS84)
  data/rce/beschermde-gezichten.geojson
  data/rce/rijksmonumenten.geojson
  data/rce/archeologische-rijksmonumenten.geojson
  data/pdok/gemeenten-zuid-holland.geojson (scripts/fetch_gemeentegrenzen.py)
  data/generated/datering.geojson (scripts/build_datering.py, optioneel -- draai dat
    script eerst als de datering-koppeling ook bijgewerkt moet worden)
  data/datering-correcties.json (optioneel -- handmatige bevestigingen door de
    domeinexpert die de automatische koppeling overschrijven, zie dat bestand)

Output:
  data/generated/analyse.geojson          (begraafplaatsen + erfgoedrelaties)
  docs/data/005-erfgoedrelaties-resultaten.md

All metric operations (contains/intersects/distance/area) run in EPSG:28992
(RD New), never in WGS84 degrees (section 8/16 of the briefing). Output
geometry stays in the original WGS84 terrain geometry.

Categories for "aangrenzend rijksmonument" (inside_on_site / touches /
intersects / 0-25m / 25-100m) are provisional working hypotheses (section
18): the raw distance_m is always kept so they can be recomputed later.
Monuments beyond 100m are not included in rijksmonument_relations.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import Point, shape, mapping
from shapely.ops import transform, unary_union
from shapely.strtree import STRtree

from excel_koppeling import koppel_terreinen, load_excel_rijen
from plaatsnamen import officiele_plaats

REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATED_DIR = REPO_ROOT / "data" / "generated"
RCE_DIR = REPO_ROOT / "data" / "rce"
PDOK_DIR = REPO_ROOT / "data" / "pdok"
KROONJUWELEN_PATH = REPO_ROOT / "data" / "zuid-holland" / "chs-kroonjuwelen.geojson"
# Drie gebiedslagen van de provincie (scripts/fetch_chs_gebieden.py, 2026-12-21)
OUDE_KERNEN_PATH = REPO_ROOT / "data" / "zuid-holland" / "chs-oude-kernen.geojson"
WATERSNOOD_1953_PATH = REPO_ROOT / "data" / "zuid-holland" / "chs-watersnood-1953.geojson"
WERELDERFGOED_PATH = REPO_ROOT / "data" / "zuid-holland" / "werelderfgoed.geojson"

# 100m was de eerste werkhypothese (sectie 18 van de briefing); de viewer
# heeft nu een schuifregelaar (stappen van 50m) zodat de domeinexpert zelf kan
# verkennen welke afstand de juiste is, dus de dataset bewaart alvast tot
# 250m aan ruwe afstanden -- de viewer filtert daarna client-side.
RM_NEARBY_BUFFER_M = 250

# Datering-koppeling (2026-09-07, wens van de opdrachtgever: "neem datum/
# datering op in de originele popup"). data/generated/datering.geojson is een
# los gegeocodeerd puntenbestand (scripts/build_datering.py, bezoekadres via
# PDOK Locatieserver) zonder gegarandeerde 1-op-1 relatie tot deze 448
# terreinen -- zie de toelichting in dat script. Nearest-match op de
# ingang-coordinaat (net als het adres, meestal bij de hoofdingang), met een
# afstandsdrempel: verificatie tijdens het bouwen liet zien dat 90% van de
# gegeocodeerde adressen binnen 150m van de bijbehorende ingang valt, en 429
# van de 448 (96%) binnen 300m -- daarboven wordt de kans op een verkeerde
# (naburige) koppeling te groot. Geen match binnen de drempel = geen
# datering getoond, in lijn met "eerder niet gevonden dan een foute match".
DATERING_MATCH_THRESHOLD_M = 300

# Handmatige correcties (2026-09-08): de domeinexpert kreeg de lijst van 18
# begraafplaatsen zonder automatische koppeling (docs/data/008-datering-
# ontbrekend.md) en bevestigde het echte jaartal voor 17 daarvan -- soms
# omdat de kandidaat net buiten de 300m-drempel viel (bv. Strijen, 402m),
# soms omdat er helemaal geen bruikbare kandidaat in de buurt lag. Een
# directe bevestiging van de domeinexpert weegt zwaarder dan een geocodeerde
# nabijheidsmatch, dus dit overschrijft nearest_datering() voor deze
# specifieke terreinen. Zie data/datering-correcties.json voor de herkomst
# per terrein.
DATERING_CORRECTIES_PATH = REPO_ROOT / "data" / "datering-correcties.json"

# 2026-10-19: aanvulling met de antwoorden op docs/data/009-vragen-
# domeinexpert.md. Bij 14 begraafplaatsen lagen twee Excel-rijen op dezelfde
# plek met een verschillend jaartal; nearest() koos dan willekeurig (afhankelijk
# van rijvolgorde en shapely-versie). Die zijn nu allemaal vastgezet, net als
# de drie zonder koppeling binnen de drempel.

# De Excel van de domeinexpert schrijft de periode Middeleeuwen als "ME".
# Voluit tonen mocht (2026-10-19: "dat mag je er wel van maken"); de ruwe
# waarde blijft als periode_bron naast het label bewaard.
PERIODE_LABELS = {"ME": "Middeleeuwen"}


def periode_label(raw: str | None) -> str | None:
    return PERIODE_LABELS.get(raw, raw)


# Koppeling op naam + plaats (2026-10-19). nearest_datering() koppelt op
# nabijheid van een geocodeerd adres; dat gaat mis zodra twee begraafplaatsen
# dicht bij elkaar liggen (bv. een Joodse begraafplaats in Wassenaar kreeg het
# jaartal van de gemeentelijke begraafplaats ernaast, Kerkhof Groene Kerkje in
# Oegstgeest dat van de Nieuwe Begraafplaats). De Excel is leidend ("de excel
# heeft altijd gelijk"), dus als naam en plaats van een terrein eenduidig met
# een Excel-rij overeenkomen, wint die rij van de nabijheid. Bewust streng: de
# naamwoorden (zonder 'begraafplaats'/'kerkhof' en bekende afkortingen
# uitgeschreven) moeten gelijk zijn en de plaats ook; bij meerdere rijen met
# een verschillende waarde valt het terug op nearest_datering(). Volgorde:
# handmatige correctie > naam+plaats > nabijheid.
# naam_woorden/plaats_sleutel staan in scripts/excel_koppeling.py, dat ook de
# koppeling aan de Excel-rij voor de beschermingsstatus (gemeentelijk monument)
# doet.


to_rd = Transformer.from_crs("EPSG:4326", "EPSG:28992", always_xy=True).transform


def load_features(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)["features"]


def to_rd_geom(feature: dict):
    return transform(to_rd, shape(feature["geometry"]))


def classify_kroonjuweel(terrain_rd, kroon_index: STRtree, kroonjuwelen: list[dict], kroon_geoms: list):
    """Kroonjuwelen cultureel erfgoed (CHS Provincie Zuid-Holland, 2026-12-18):
    in welk gebied ligt het terrein? Zelfde indeling als bij de beschermde
    gezichten (within / intersects / none). Alleen feitelijke overlap: een
    terrein dat er net buiten ligt telt niet mee. `aandeel_binnen` bewaart hoe
    groot de overlap is, zodat een randgeval herkenbaar blijft."""
    matches = []
    best = "none"
    for i in kroon_index.query(terrain_rd):
        geom = kroon_geoms[i]
        if not terrain_rd.intersects(geom):
            continue
        aandeel = terrain_rd.intersection(geom).area / terrain_rd.area if terrain_rd.area else 0.0
        relation = "within" if terrain_rd.within(geom) else "intersects"
        props = kroonjuwelen[i]["properties"]
        matches.append(
            {
                "nummer": props.get("Nummer"),
                "naam": props.get("Naam"),
                "relation": relation,
                "aandeel_binnen": round(aandeel, 3),
            }
        )
        if relation == "within" or best == "none":
            best = relation
    return best, matches


def classify_vlak(terrain_rd, vlak_rd):
    """Ligt het terrein in een gebied zonder eigen naam (oude kernen, overstroomd
    gebied 1953)? `vlak_rd` is de vereniging van alle vlakken van die laag.
    Geeft (within / intersects / none, aandeel van het terrein dat erin ligt)."""
    if not terrain_rd.intersects(vlak_rd):
        return "none", 0.0
    aandeel = terrain_rd.intersection(vlak_rd).area / terrain_rd.area if terrain_rd.area else 0.0
    return ("within" if terrain_rd.within(vlak_rd) else "intersects"), round(aandeel, 3)


def classify_werelderfgoed(terrain_rd, index: STRtree, features: list[dict], geoms: list):
    """Werelderfgoed (UNESCO): per overlappend gebied naam en zone. `zone` is de
    ruwe waarde van de bron: "property" (het werelderfgoed zelf) of
    "bufferzone" (de beschermende zone eromheen) -- dat verschil is wezenlijk
    en blijft daarom altijd zichtbaar."""
    matches = []
    for i in index.query(terrain_rd):
        geom = geoms[i]
        if not terrain_rd.intersects(geom):
            continue
        props = features[i]["properties"]
        matches.append(
            {
                "naam": props.get("naam"),
                "zone": props.get("zone"),
                "relation": "within" if terrain_rd.within(geom) else "intersects",
                "aandeel_binnen": round(terrain_rd.intersection(geom).area / terrain_rd.area, 3) if terrain_rd.area else 0.0,
            }
        )
    matches.sort(key=lambda m: (m["zone"] != "property", m["naam"] or ""))
    if not matches:
        return "none", matches
    # "property" als het terrein (deels) in het werelderfgoed zelf ligt, anders "bufferzone"
    return ("property" if any(m["zone"] == "property" for m in matches) else "bufferzone"), matches


def classify_gezicht(terrain_rd, gezichten_index: STRtree, gezichten: list[dict], gezichten_geoms: list):
    candidate_idx = gezichten_index.query(terrain_rd)
    matches = []
    best = "none"
    for i in candidate_idx:
        geom = gezichten_geoms[i]
        if terrain_rd.within(geom):
            relation = "within"
        elif terrain_rd.intersects(geom):
            relation = "intersects"
        else:
            continue
        props = gezichten[i]["properties"]
        matches.append(
            {
                "gezichtsnummer": props.get("gezichtsnummer"),
                "naam": props.get("naam"),
                "gezicht_uri": props.get("gezicht_uri"),
                "relation": relation,
            }
        )
        if relation == "within":
            best = "within"
        elif relation == "intersects" and best != "within":
            best = "intersects"
    return best, matches


def classify_gemeente(terrain_rd, gemeenten_index: STRtree, gemeenten: list[dict], gemeenten_geoms: list) -> str:
    """Welke gemeente (2026-08-27, wens van de opdrachtgever -- de bron heeft alleen
    "plaats", geen gemeente) het terrein in ligt.

    Puntligging (representative_point i.p.v. centroid, want een centroid van
    een niet-convexe polygoon kan buiten de polygoon zelf vallen) i.p.v. de
    hele terreinpolygoon, want een enkel terrein straddled in de praktijk
    nooit een gemeentegrens. Bij geen directe treffer (afronding op een
    gemeentegrens, kustlijn) valt dit terug op de dichtstbijzijnde gemeente
    i.p.v. een terrein zonder gemeente achter te laten.
    """
    point = terrain_rd.representative_point()
    for i in gemeenten_index.query(point):
        if gemeenten_geoms[i].contains(point):
            return gemeenten[i]["properties"]["naam"]
    i = gemeenten_index.nearest(point)
    return gemeenten[i]["properties"]["naam"]


def nearest_datering(ingang_rd, datering_index: STRtree, datering: list[dict], datering_geoms: list):
    """Dichtstbijzijnde datering-punt bij de ingang-coordinaat, binnen
    DATERING_MATCH_THRESHOLD_M. None als er geen datering-laag is geladen of
    niets binnen de drempel valt -- zie de toelichting hierboven."""
    if not datering_geoms or ingang_rd is None:
        return None
    i = datering_index.nearest(ingang_rd)
    distance = ingang_rd.distance(datering_geoms[i])
    if distance > DATERING_MATCH_THRESHOLD_M:
        return None
    props = datering[i]["properties"]
    return {
        "jaartal": props.get("jaartal"),
        "jaartal_circa": props.get("jaartal_circa", False),
        "periode": periode_label(props.get("periode")),
        "periode_bron": props.get("periode"),
        "distance_m": round(distance, 1),
    }


def nearest_archeologie(terrain_rd, arch_index: STRtree, arch: list[dict], arch_geoms: list):
    """Informational nearest archeologisch rijksmonument, regardless of overlap.

    Not a "relation" in the sense of section 20 (no overlap implied) -- kept
    so near-misses (e.g. a monument a few metres from a terrain boundary)
    stay visible instead of silently reading as "none". See section 18: the
    raw distance is what matters, categories are working hypotheses.
    """
    if len(arch_geoms) == 0:
        return None
    i = arch_index.nearest(terrain_rd)
    geom = arch_geoms[i]
    props = arch[i]["properties"]
    return {
        "rijksmonumentnummer": props.get("rijksmonumentnummer"),
        "naam": props.get("naam"),
        "cho_uri": props.get("cho_uri"),
        "distance_m": round(terrain_rd.distance(geom), 1),
    }


def archeologie_nabij(terrain_rd, arch_index: STRtree, arch: list[dict], arch_geoms: list) -> list[dict]:
    """Alle archeologische rijksmonumenten binnen RM_NEARBY_BUFFER_M van het terrein.

    Zelfde idee als classify_rijksmonumenten() voor de gebouwde monumenten: ruwe
    afstanden tot 250 m, waarna de viewer client-side filtert op de gekozen
    drempel. Zonder deze lijst bleef een archeologisch monument op 6 m van een
    terrein onzichtbaar in de laag "Rijksmonumenten (relevant)": die laag toonde
    alleen monumenten uit `rijksmonument_relations`, en dat zijn per ontwerp alleen
    de gebouwde (zie `rijksmonumenten_gebouwd`). Geen overlap-relatie: dat blijft
    `archeologische_rm_relations`."""
    nabij = []
    for i in arch_index.query(terrain_rd.buffer(RM_NEARBY_BUFFER_M)):
        distance_m = terrain_rd.distance(arch_geoms[i])
        if distance_m > RM_NEARBY_BUFFER_M:
            continue
        props = arch[i]["properties"]
        nabij.append(
            {
                "rijksmonumentnummer": props.get("rijksmonumentnummer"),
                "naam": props.get("naam"),
                "cho_uri": props.get("cho_uri"),
                "distance_m": round(distance_m, 1),
            }
        )
    nabij.sort(key=lambda r: (r["distance_m"], str(r["rijksmonumentnummer"])))
    return nabij


def classify_archeologie(terrain_rd, arch_index: STRtree, arch: list[dict], arch_geoms: list):
    candidate_idx = arch_index.query(terrain_rd)
    relations = []
    terrain_area = terrain_rd.area
    for i in candidate_idx:
        geom = arch_geoms[i]
        props = arch[i]["properties"]
        entry = {
            "rijksmonumentnummer": props.get("rijksmonumentnummer"),
            "naam": props.get("naam"),
            "cho_uri": props.get("cho_uri"),
        }
        if geom.geom_type == "Point":
            if not terrain_rd.contains(geom):
                continue
            entry["relation"] = "point_inside"
            entry["point_inside"] = True
        else:
            if terrain_rd.contains(geom):
                entry["relation"] = "contains"
            elif geom.contains(terrain_rd):
                entry["relation"] = "within"
            elif terrain_rd.intersects(geom):
                entry["relation"] = "intersects"
            else:
                continue
            overlap_area = terrain_rd.intersection(geom).area
            entry["overlap_area_m2"] = round(overlap_area, 2)
            entry["overlap_pct_cemetery"] = round(100 * overlap_area / terrain_area, 2) if terrain_area else None
        relations.append(entry)
    return relations


def classify_rijksmonumenten(terrain_rd, rm_index: STRtree, rm: list[dict], rm_geoms: list):
    search_area = terrain_rd.buffer(RM_NEARBY_BUFFER_M)
    candidate_idx = rm_index.query(search_area)
    relations = []
    for i in candidate_idx:
        geom = rm_geoms[i]
        distance_m = terrain_rd.distance(geom)
        if distance_m > RM_NEARBY_BUFFER_M:
            continue
        if distance_m == 0:
            if terrain_rd.contains(geom):
                relation = "inside_on_site"
            elif terrain_rd.touches(geom):
                relation = "touches"
            else:
                relation = "intersects"
        elif distance_m <= 25:
            relation = "0-25m"
        elif distance_m <= 100:
            relation = "25-100m"
        else:
            relation = "100-250m"
        props = rm[i]["properties"]
        relations.append(
            {
                "rijksmonumentnummer": props.get("rijksmonumentnummer"),
                "naam": props.get("naam"),
                "cho_uri": props.get("cho_uri"),
                "relation": relation,
                "distance_m": round(distance_m, 1),
            }
        )
    # Tweede sleutel: bij gelijke afstand hing de volgorde anders van de
    # STRtree-volgorde (en dus van de shapely-versie) af.
    relations.sort(key=lambda r: (r["distance_m"], str(r["rijksmonumentnummer"] or "")))
    return relations


def main() -> None:
    begraafplaatsen = load_features(GENERATED_DIR / "begraafplaatsen.geojson")
    gezichten = load_features(RCE_DIR / "beschermde-gezichten.geojson")
    rijksmonumenten_all = load_features(RCE_DIR / "rijksmonumenten.geojson")
    archeologisch = load_features(RCE_DIR / "archeologische-rijksmonumenten.geojson")
    gemeenten = load_features(PDOK_DIR / "gemeenten-zuid-holland.geojson")
    kroonjuwelen = load_features(KROONJUWELEN_PATH)
    datering_path = GENERATED_DIR / "datering.geojson"
    datering = load_features(datering_path) if datering_path.exists() else []
    def zonder_dubbele_sleutels(paren):
        # json.loads laat bij een dubbele sleutel stil de laatste winnen; een
        # tweede regel voor hetzelfde terrein wist dan de eerste correctie uit.
        sleutels = [k for k, _ in paren]
        dubbel = sorted({k for k in sleutels if sleutels.count(k) > 1})
        assert not dubbel, f"{DATERING_CORRECTIES_PATH.name}: dubbele sleutel(s) {dubbel}; voeg samen tot een regel"
        return dict(paren)

    datering_correcties = (
        json.loads(DATERING_CORRECTIES_PATH.read_text(encoding="utf-8"), object_pairs_hook=zonder_dubbele_sleutels)["correcties"]
        if DATERING_CORRECTIES_PATH.exists()
        else {}
    )

    # "gebouwde rijksmonumenten" excludes the archeologisch subset -- those
    # are handled separately via the dedicated archeologische-rijksmonumenten
    # extract (section 21 vs section 20 of the briefing).
    rijksmonumenten_gebouwd = [
        f for f in rijksmonumenten_all if f["properties"].get("monument_aard") != "archeologisch"
    ]
    skipped_null_aard = sum(1 for f in rijksmonumenten_all if f["properties"].get("monument_aard") is None)

    gezichten_geoms = [to_rd_geom(f) for f in gezichten]
    arch_geoms = [to_rd_geom(f) for f in archeologisch]
    rm_geoms = [to_rd_geom(f) for f in rijksmonumenten_gebouwd]
    gemeenten_geoms = [to_rd_geom(f) for f in gemeenten]
    datering_geoms = [to_rd_geom(f) for f in datering]

    gezichten_index = STRtree(gezichten_geoms)
    # buffer(0): een enkele provinciale polygoon is niet geldig zoals geleverd
    kroon_geoms = [to_rd_geom(f).buffer(0) for f in kroonjuwelen]
    kroon_index = STRtree(kroon_geoms)
    oude_kernen_rd = unary_union([to_rd_geom(f).buffer(0) for f in load_features(OUDE_KERNEN_PATH)])
    watersnood_rd = unary_union([to_rd_geom(f).buffer(0) for f in load_features(WATERSNOOD_1953_PATH)])
    werelderfgoed = load_features(WERELDERFGOED_PATH)
    werelderfgoed_geoms = [to_rd_geom(f).buffer(0) for f in werelderfgoed]
    werelderfgoed_index = STRtree(werelderfgoed_geoms)
    arch_index = STRtree(arch_geoms)
    rm_index = STRtree(rm_geoms)
    gemeenten_index = STRtree(gemeenten_geoms)
    datering_index = STRtree(datering_geoms) if datering_geoms else None

    # Koppeling terrein <-> Excel-rij (voor beschermingsstatus, o.a. gemeentelijk
    # monument), zie scripts/excel_koppeling.py. Het punt van een Excel-rij is
    # het gegeocodeerde datering-punt met dezelfde naam/plaats/gemeente.
    excel_rijen = load_excel_rijen()
    punt_per_sleutel = {
        (f["properties"]["naam"].lower(), f["properties"]["plaats"].lower(), f["properties"]["gemeente"].lower()): g
        for f, g in zip(datering, datering_geoms)
    }
    rij_punten = [punt_per_sleutel.get((r["naam"].lower(), r["plaats"].lower(), r["gemeente"].lower())) for r in excel_rijen]
    terreinen_voor_koppeling = []
    for feature in begraafplaatsen:
        lon, lat = feature["properties"].get("ingang_lon"), feature["properties"].get("ingang_lat")
        terreinen_voor_koppeling.append(
            {
                "id": feature["properties"]["id"],
                "naam": feature["properties"]["naam"],
                "plaats": feature["properties"]["plaats"],
                "ingang_rd": transform(to_rd, Point(lon, lat)) if lon is not None and lat is not None else None,
            }
        )
    excel_koppeling = koppel_terreinen(terreinen_voor_koppeling, excel_rijen, rij_punten, datering_correcties) if excel_rijen else {}
    excel_koppeling_telling: dict = defaultdict(int)
    excel_zonder_koppeling: list = []

    out_features = []
    stats = {
        "within_gezicht": 0,
        "intersects_gezicht": 0,
        "met_archeologie": 0,
        "met_rijksmonument_100m": 0,
        "met_rijksmonument_250m": 0,
        "met_datering": 0,
        "met_datering_correctie": 0,
        "datering_via_excel_rij": 0,
        "datering_excel_wijkt_af_van_nabijheid": 0,
    }
    gemeente_via_fallback = 0

    for feature in begraafplaatsen:
        terrain_rd = to_rd_geom(feature)

        in_gezicht, gezicht_matches = classify_gezicht(terrain_rd, gezichten_index, gezichten, gezichten_geoms)
        in_kroonjuweel, kroonjuweel_matches = classify_kroonjuweel(terrain_rd, kroon_index, kroonjuwelen, kroon_geoms)
        in_oude_kern, oude_kern_aandeel = classify_vlak(terrain_rd, oude_kernen_rd)
        in_overstroomd, overstroomd_aandeel = classify_vlak(terrain_rd, watersnood_rd)
        in_werelderfgoed, werelderfgoed_matches = classify_werelderfgoed(
            terrain_rd, werelderfgoed_index, werelderfgoed, werelderfgoed_geoms
        )
        arch_relations = classify_archeologie(terrain_rd, arch_index, archeologisch, arch_geoms)
        arch_nearest = nearest_archeologie(terrain_rd, arch_index, archeologisch, arch_geoms)
        arch_nabij = archeologie_nabij(terrain_rd, arch_index, archeologisch, arch_geoms)
        rm_relations = classify_rijksmonumenten(terrain_rd, rm_index, rijksmonumenten_gebouwd, rm_geoms)
        gemeente = classify_gemeente(terrain_rd, gemeenten_index, gemeenten, gemeenten_geoms)
        rep_point = terrain_rd.representative_point()
        if not any(gemeenten_geoms[i].contains(rep_point) for i in gemeenten_index.query(rep_point)):
            gemeente_via_fallback += 1

        ingang_lon = feature["properties"].get("ingang_lon")
        ingang_lat = feature["properties"].get("ingang_lat")
        ingang_rd = transform(to_rd, Point(ingang_lon, ingang_lat)) if ingang_lon is not None and ingang_lat is not None else None
        # Volgorde (2026-10-19/20): 1. bevestiging van de domeinexpert, 2. de
        # aan dit terrein toegewezen Excel-rij (scripts/excel_koppeling.py; de
        # Excel is leidend), 3. pas dan het dichtstbijzijnde geocodeerde adres.
        koppeling = excel_koppeling.get(feature["properties"]["id"])
        excel_rij = koppeling["rij"] if koppeling else None
        excel_via = koppeling["via"] if koppeling else None
        nabij = nearest_datering(ingang_rd, datering_index, datering, datering_geoms) if datering_index else None
        datering_match = nabij
        if excel_rij is not None:
            if nabij is None or (nabij["jaartal"], nabij["periode_bron"]) != (excel_rij["jaartal"], excel_rij["periode"]):
                stats["datering_excel_wijkt_af_van_nabijheid"] += 1
            datering_match = {
                "jaartal": excel_rij["jaartal"],
                "jaartal_circa": excel_rij["jaartal_circa"],
                "periode": periode_label(excel_rij["periode"]),
                "periode_bron": excel_rij["periode"],
                "distance_m": None,
                "bron": "Excel van de domeinexpert (toegewezen rij)",
            }
            stats["datering_via_excel_rij"] += 1
        correctie = datering_correcties.get(feature["properties"]["id"])
        # Een entry met alleen `excel_nr` zet alleen de koppeling vast, geen datering.
        if correctie and ("jaartal" in correctie or "periode" in correctie):
            datering_match = {
                "jaartal": correctie.get("jaartal"),
                "jaartal_circa": correctie.get("jaartal_circa", False),
                "periode": periode_label(correctie.get("periode")),
                "periode_bron": correctie.get("periode"),
                "distance_m": None,
                "bron": "handmatig bevestigd door de domeinexpert",
            }
            stats["met_datering_correctie"] += 1
        if datering_match:
            stats["met_datering"] += 1

        excel_koppeling_telling[excel_via or "geen"] += 1
        if excel_rijen and excel_rij is None:
            excel_zonder_koppeling.append(feature["properties"]["id"])

        if in_gezicht == "within":
            stats["within_gezicht"] += 1
        elif in_gezicht == "intersects":
            stats["intersects_gezicht"] += 1
        if arch_relations:
            stats["met_archeologie"] += 1
        if rm_relations:
            stats["met_rijksmonument_250m"] += 1
        if any(r["distance_m"] <= 100 for r in rm_relations):
            stats["met_rijksmonument_100m"] += 1

        props = dict(feature["properties"])
        props["gemeente"] = gemeente
        props["in_beschermd_gezicht"] = in_gezicht
        props["beschermd_gezicht_relaties"] = gezicht_matches
        props["in_kroonjuweel"] = in_kroonjuweel
        props["kroonjuweel_relaties"] = kroonjuweel_matches
        props["in_oude_kern"] = in_oude_kern
        props["oude_kern_aandeel"] = oude_kern_aandeel
        # Let op: de bronlaag dekt alleen Goeree-Overflakkee. "none" buiten dat
        # eiland betekent dus "niet in de laag", niet "bleef droog in 1953".
        props["in_overstroomd_1953"] = in_overstroomd
        props["overstroomd_1953_aandeel"] = overstroomd_aandeel
        props["in_werelderfgoed"] = in_werelderfgoed
        props["werelderfgoed_relaties"] = werelderfgoed_matches
        props["archeologische_rm_count"] = len(arch_relations)
        props["archeologische_rm_relations"] = arch_relations
        props["archeologische_rm_nearest"] = arch_nearest
        props["archeologische_rm_nabij"] = arch_nabij
        props["rijksmonument_count"] = len(rm_relations)
        props["rijksmonument_relations"] = rm_relations
        props["datering"] = datering_match
        # Beschermingsstatus volgens de Excel (None = niet eenduidig te koppelen,
        # dus onbekend, geen gok). `gemeentelijk_monument` staat plat zodat de
        # viewer erop kan filteren; de rest zit in `excel`.
        props["gemeentelijk_monument"] = excel_rij["gemeentelijk_monument"] if excel_rij else None
        # Namen gelijkgetrokken met de Excel (2026-12-14, punt 23 van de
        # wijzigingenlijst van de domeinexpert: de namen in de Excel zijn de
        # juiste). De naam uit de KML/bron-CSV blijft bewaard als `naam_kaart`
        # (herkomst, en de viewer zoekt er ook op). De bron-CSV zelf houdt de
        # oude naam: die is de sleutel tussen terrein- en ingangrij. Zonder
        # Excel-rij blijft de kaartnaam staan.
        # Plaatsnaam in officiele spelling (BAG-woonplaatsen, zie
        # scripts/plaatsnamen.py); de schrijfwijze uit de bron blijft bewaard
        # als `plaats_kaart`. De Excel-koppeling hierboven werkt nog met de
        # bronnaam (feature["properties"]), dus die verandert hier niet door.
        props["plaats_kaart"] = props["plaats"]
        props["plaats"], props["plaats_spelling"] = officiele_plaats(props["plaats"])
        # 2026-12-15: de juiste naam staat in kolom AL (Naam verordening), niet
        # in kolom Naam; die oude Excel-naam blijft bewaard als `naam_excel_oud`
        # (stond een dag als naam op de kaart, de viewer zoekt er ook op).
        props["naam_kaart"] = props["naam"]
        if excel_rij:
            props["naam"] = excel_rij["naam_verordening"]
        # Een bevestigde fout in de Excel-naam wordt hier hersteld, niet in de
        # bron: `naam` in data/datering-correcties.json (met `naam_reden`). De
        # naam zoals de Excel hem geeft blijft bewaard als `naam_excel`.
        if correctie and correctie.get("naam"):
            assert excel_rij, f"{props['id']}: naamcorrectie zonder Excel-rij"
            props["naam_excel"] = props["naam"]
            props["naam"] = correctie["naam"]
            stats["met_naam_correctie"] = stats.get("met_naam_correctie", 0) + 1
        props["naam_excel_oud"] = excel_rij["naam"] if excel_rij else None
        # Denominatie uit de Excel (kolom Sign), ruwe waarde; plat zodat de
        # viewer erop kan filteren. Akkoord domeinexpert 2026-12-15.
        props["denominatie"] = excel_rij["denominatie"] if excel_rij else None
        # Bevestigde fout in de denominatie: zelfde correctielaag als de naam.
        # De waarde uit de Excel blijft bewaard als `denominatie_excel`.
        if correctie and correctie.get("denominatie"):
            assert excel_rij, f"{props['id']}: denominatiecorrectie zonder Excel-rij"
            assert correctie["denominatie"] != props["denominatie"], (
                f"{props['id']}: denominatiecorrectie is overbodig, de Excel zegt al {props['denominatie']}"
            )
            props["denominatie_excel"] = props["denominatie"]
            props["denominatie"] = correctie["denominatie"]
            stats["met_denominatie_correctie"] = stats.get("met_denominatie_correctie", 0) + 1
        props["excel"] = (
            {
                "nr": excel_rij["nr"],
                "koppeling": excel_via,
                "naam_gewijzigd": excel_rij["naam_gewijzigd"],
                "rijksmonument": excel_rij["rijksmonument"],
                "rmonr": excel_rij["rmonr"],
                "beschermd_deel": excel_rij["beschermd_deel"],
            }
            if excel_rij
            else None
        )

        out_features.append({"type": "Feature", "properties": props, "geometry": feature["geometry"]})

    out_fc = {
        "type": "FeatureCollection",
        "name": "begraafplaatsen_zuid_holland_analyse",
        "features": out_features,
    }
    out_path = GENERATED_DIR / "analyse.geojson"
    out_path.write_text(json.dumps(out_fc, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{len(out_features)} begraafplaatsen geanalyseerd -> {out_path}")
    print(f"  binnen beschermd gezicht: {stats['within_gezicht']}")
    print(f"  overlapt beschermd gezicht (intersects): {stats['intersects_gezicht']}")
    in_kj = [f["properties"]["in_kroonjuweel"] for f in out_features]
    print(f"  in een kroonjuweel (CHS provincie): {in_kj.count('within')} geheel, {in_kj.count('intersects')} deels")
    for veld, label in (("in_oude_kern", "in een oude stads- of dorpskern"), ("in_overstroomd_1953", "in overstroomd gebied 1953 (alleen Goeree-Overflakkee)")):
        w = [f["properties"][veld] for f in out_features]
        print(f"  {label}: {w.count('within')} geheel, {w.count('intersects')} deels")
    w = [f["properties"]["in_werelderfgoed"] for f in out_features]
    print(f"  werelderfgoed: {w.count('property')} in het werelderfgoed zelf, {w.count('bufferzone')} alleen in een bufferzone")
    print(f"  overlapt archeologisch rijksmonument: {stats['met_archeologie']}")
    print(f"  rijksmonument binnen 100m: {stats['met_rijksmonument_100m']}")
    print(f"  rijksmonument binnen {RM_NEARBY_BUFFER_M}m (opgeslagen bereik voor de schuifregelaar): {stats['met_rijksmonument_250m']}")
    print(f"  rijksmonumenten zonder monument_aard (uitgesloten van gebouwd-set): {skipped_null_aard}")
    print(f"  gemeente via nearest-fallback i.p.v. directe puntligging: {gemeente_via_fallback}")
    if datering:
        print(f"  datering gekoppeld (correctie, toegewezen Excel-rij of binnen {DATERING_MATCH_THRESHOLD_M}m van de ingang): {stats['met_datering']} van {len(begraafplaatsen)}")
        print(f"  waarvan via de toegewezen Excel-rij: {stats['datering_via_excel_rij']} (bij {stats['datering_excel_wijkt_af_van_nabijheid']} wijkt dat af van de dichtstbijzijnde punt-koppeling)")
    else:
        print("  datering.geojson niet gevonden -- geen datering-koppeling (draai eerst scripts/build_datering.py)")
    if datering_correcties:
        print(f"  waarvan handmatige correctie door de domeinexpert: {stats['met_datering_correctie']} van {sum(1 for c in datering_correcties.values() if 'jaartal' in c or 'periode' in c)} beschikbare datering-correcties toegepast")
    if excel_rijen:
        print(f"  koppeling aan Excel-rij (voor beschermingsstatus): {dict(excel_koppeling_telling)}")
        if excel_zonder_koppeling:
            print(f"  zonder eenduidige Excel-rij ({len(excel_zonder_koppeling)}): {', '.join(excel_zonder_koppeling)}")

    write_audit(out_features, stats, skipped_null_aard)


def write_audit(features: list[dict], stats: dict, skipped_null_aard: int) -> None:
    lines = [
        "# Data 005: erfgoedrelaties resultaten",
        "",
        "## Samenvatting",
        "",
        f"- {len(features)} begraafplaatsen geanalyseerd tegen de RCE-extracten uit `data/rce/`;",
        f"- **{stats['within_gezicht']}** volledig binnen een rijksbeschermd gezicht (`in_beschermd_gezicht = within`);",
        f"- **{stats['intersects_gezicht']}** deels overlappend met een rijksbeschermd gezicht (`intersects`);",
        f"- **{stats['met_archeologie']}** met minstens één overlappend archeologisch rijksmonument;",
        f"- **{stats['met_rijksmonument_100m']}** met minstens één gebouwd rijksmonument binnen 100 m "
        f"(**{stats['met_rijksmonument_250m']}** binnen {RM_NEARBY_BUFFER_M} m -- de dataset bewaart relaties tot "
        f"{RM_NEARBY_BUFFER_M} m zodat de schuifregelaar in de viewer verder dan 100 m kan verkennen). "
        "Categorieën `inside_on_site`/`touches`/`intersects`/`0-25m`/`25-100m`/`100-250m`, zie sectie 18 van de "
        "briefing - voorlopige werkhypothesen, ruwe afstand blijft altijd bewaard.",
        "",
        f"{skipped_null_aard} rijksmonumenten zonder `monument_aard` zijn uitgesloten van de "
        "'gebouwd'-set in `data/rce/rijksmonumenten.geojson` (noch als gebouwd, noch als archeologisch geteld).",
        "",
        "## Voorbeelden binnen een beschermd gezicht",
        "",
    ]
    examples = [f for f in features if f["properties"]["in_beschermd_gezicht"] == "within"][:10]
    for f in examples:
        p = f["properties"]
        gezicht_namen = ", ".join(g["naam"] or "?" for g in p["beschermd_gezicht_relaties"])
        lines.append(f"- `{p['id']}` {p['naam']} ({p['plaats']}) - gezicht: {gezicht_namen}")

    lines += ["", "## Voorbeelden met archeologische overlap", ""]
    examples = [f for f in features if f["properties"]["archeologische_rm_count"] > 0][:10]
    if not examples:
        lines.append(
            "Geen enkel terrein overlapt een archeologisch rijksmonument (zie 'Bijna-overlap' hieronder voor "
            "de dichtstbijzijnde niet-overlappende gevallen)."
        )
    for f in examples:
        p = f["properties"]
        rels = ", ".join(
            f"{r['naam'] or r['rijksmonumentnummer']} ({r['relation']})" for r in p["archeologische_rm_relations"]
        )
        lines.append(f"- `{p['id']}` {p['naam']} ({p['plaats']}) - {rels}")

    lines += [
        "",
        "## Bijna-overlap met archeologische rijksmonumenten",
        "",
        "Geen overlap (dus niet in `archeologische_rm_relations`), maar wel de dichtstbijzijnde "
        "archeologische rijksmonumenten per terrein - puur informatief (`archeologische_rm_nearest`), "
        "om te laten zien wanneer 'geen overlap' een randgeval is in plaats van 'ver weg'.",
        "",
    ]
    with_nearest = [f for f in features if f["properties"].get("archeologische_rm_nearest")]
    with_nearest.sort(key=lambda f: f["properties"]["archeologische_rm_nearest"]["distance_m"])
    for f in with_nearest[:10]:
        p = f["properties"]
        n = p["archeologische_rm_nearest"]
        lines.append(
            f"- `{p['id']}` {p['naam']} ({p['plaats']}) - {n['distance_m']} m tot "
            f"{n['naam'] or n['rijksmonumentnummer']}"
        )

    lines += [
        "",
        "## Gegenereerde bestanden",
        "",
        "- `data/generated/analyse.geojson` - `begraafplaatsen.geojson` verrijkt met "
        "`in_beschermd_gezicht`, `beschermd_gezicht_relaties`, `in_kroonjuweel`, `kroonjuweel_relaties`, "
        "`in_oude_kern`, `in_overstroomd_1953`, `in_werelderfgoed`, `werelderfgoed_relaties`, "
        "`archeologische_rm_*` en `rijksmonument_*`.",
        "",
        "## Open punten",
        "",
        "1. De 100 m-grens voor 'nabij gebouwd rijksmonument' is een werkhypothese (sectie 18), nog niet door "
        "de domeinexpert bevestigd. Wel al bevestigd (2026-08-19): 'annex aan een rijksmonument' betekent grenscontact "
        "-- de relatie `touches` -- niet zomaar 'binnen X meter'; de viewer toont dit nu als 'annex (grenst aan)'.",
        "2. `rijksmonument_relations` gebruikt alleen de punt/polygoon-geometrie uit `data/rce/rijksmonumenten.geojson`; "
        "monumenten zonder geometrie in die extractie ontbreken hier per definitie.",
        "3. Kadastrale percelen (fase 2, sectie 22) zijn nog niet meegenomen. Zonder percelen kunnen we ook niet "
        "zien of meerdere rijksmonumenten (zoals de cluster bij NH Kerkhof Wassenaar) op hetzelfde perceel liggen "
        "en dus als 1 site geclusterd zouden moeten worden i.p.v. als losse punten -- dat is precies waar sectie "
        "42-vraag 4 van de briefing over gaat.",
    ]

    out_path = REPO_ROOT / "docs" / "data" / "005-erfgoedrelaties-resultaten.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"audit geschreven -> {out_path}")


if __name__ == "__main__":
    main()

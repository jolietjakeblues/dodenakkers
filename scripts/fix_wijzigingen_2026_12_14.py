#!/usr/bin/env python3
"""
Eenmalig: verwerkt de wijzigingen van de domeinexpert van 2026-12-14 (punten 24
en 25 uit zijn wijzigingenlijst) in de bron-CSV. De kmz bevat 12 objecten:

Terreinen/ingangen (dit script):
  - NH Kerkhof, Nieuwerkerk aan den IJssel (geruimd): NIEUW, terrein + ingang.
  - Laurentiuskerkhof, Voorschoten: terrein vervangen.
  - Sint Petrus' Bandenbegraafplaats, Roelofarendsveen: terrein vervangen.
  - Begraafplaats Neder-Hardinxveld, Giessendam: terrein vervangen.
  - Gemeentelijke begraafplaats, Leimuiden: ingang verplaatst.
  - RK begraafplaats, Oude Wetering (geruimd): VERVALT als terrein ("is
    inmiddels bebouwd") en gaat naar de verdwenen begraafplaatsen, met een
    puntlocatie midden op het oude terrein (zo gevraagd; er is geen punt
    aangeleverd). Dat punt komt in data/verdwenen-aanvullingen.csv.

Verdwenen punten ("Verdwenen 0925/0929/0930/0931/0932/0933"): NIET hier, die
leest scripts/build_verdwenen_begraafplaatsen.py rechtstreeks uit de kmz.

Stabiele id's: de id's (zh-0001 ...) volgen de volgorde van de terreinrijen in
de bron-CSV, en data/datering-correcties.json en permalinks hangen daaraan.
Een rij schrappen zou 447 id's een plek opschuiven. Daarom komt het nieuwe
terrein van Nieuwerkerk aan den IJssel OP DE PLEK van het vervallen terrein
van Oude Wetering (en de nieuwe ingang op de plek van de vervallen ingang):
het aantal rijen blijft 899 (450 terreinen, 449 ingangen) en alleen zh-0003
verandert van betekenis.

De kmz van de domeinexpert draagt een naam in de bestandsnaam en in de
KML-metadata; dit script maakt er eerst de opgeschoonde, te committen versie
van (data/Wijzigingen 2026-12-14 Zuid-Holland.kmz) en werkt daarna alleen nog
daarmee.

Regel voor regel herschreven (niet via pandas): zo blijven de regeleinden en
alle andere rijen byte-voor-byte gelijk en toont `git diff --stat` alleen de
echte wijzigingen.

Eenmalig gedraaid. Daarna: build_base_dataset.py, build_verdwenen_begraafplaatsen.py
en de rest van de pipeline.
"""
from __future__ import annotations

import csv
import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pyproj import Transformer
from shapely import wkt as shapely_wkt
from shapely.ops import transform

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_KMZ = REPO_ROOT / "data" / "data_14-12" / "Voor Joop Zuid-Holland.kmz"
KMZ_PATH = REPO_ROOT / "data" / "Wijzigingen 2026-12-14 Zuid-Holland.kmz"
CSV_PATH = REPO_ROOT / "data" / "Begraafplaatsen Zuid-Holland- Zuid-Holland.csv"
AANVULLINGEN_PATH = REPO_ROOT / "data" / "verdwenen-aanvullingen.csv"

NS = {"k": "http://www.opengis.net/kml/2.2"}
RAW_NAAM = "Voor Joop Zuid-Holland"
SCHONE_NAAM = "Wijzigingen 2026-12-14 Zuid-Holland"

VERVALLEN = ("RK begraafplaats", "Oude Wetering")  # (naam, plaats (opgeschoon)) -> naar verdwenen
NIEUW = "NH Kerkhof, Nieuwerkerk aan den IJssel"
TERREIN_VERVANGEN = [
    ("Laurentiuskerkhof", "Voorschoten"),
    ("Sint Petrus' Bandenbegraafplaats", "Roelofarendsveen"),
    ("Begraafplaats Neder-Hardinxveld", "Giessendam"),
]
INGANG_VERPLAATST = [("Gemeentelijke begraafplaats", "Leimuiden")]

to_rd = Transformer.from_crs("EPSG:4326", "EPSG:28992", always_xy=True).transform
to_wgs = Transformer.from_crs("EPSG:28992", "EPSG:4326", always_xy=True).transform


def maak_schone_kmz() -> None:
    if KMZ_PATH.exists():
        return
    with zipfile.ZipFile(RAW_KMZ) as zf:
        assert zf.namelist() == ["doc.kml"], zf.namelist()
        kml = zf.read("doc.kml").decode("utf-8")
    assert kml.count(RAW_NAAM) == 2, "onverwacht aantal naamvermeldingen in de kmz"
    kml = kml.replace(RAW_NAAM, SCHONE_NAAM)
    assert "Joop" not in kml
    with zipfile.ZipFile(KMZ_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml)
    print(f"opgeschoonde kmz geschreven -> {KMZ_PATH}")


def polygon_wkt(text: str) -> str:
    return "POLYGON ((" + ", ".join(" ".join(t.split(",")[:2]) for t in text.split()) + "))"


def point_wkt(text: str) -> str:
    lon, lat, *_ = text.strip().split(",")
    return f"POINT ({lon} {lat})"


def parse_kmz() -> tuple[dict[str, str], dict[str, str], int]:
    """-> (polygonen per naam, punten per naam, aantal 'Verdwenen NNNN'-punten)."""
    with zipfile.ZipFile(KMZ_PATH) as zf:
        root = ET.fromstring(zf.read("doc.kml"))
    polygonen: dict[str, str] = {}
    punten: dict[str, str] = {}
    verdwenen = 0
    for pm in root.iter("{http://www.opengis.net/kml/2.2}Placemark"):
        name = pm.findtext("k:name", namespaces=NS).strip()
        point = pm.find(".//k:Point/k:coordinates", NS)
        poly = pm.find(".//k:Polygon//k:coordinates", NS)
        if name.startswith("Verdwenen "):
            assert point is not None
            verdwenen += 1
            continue
        # "(geruimd)" staat bij Nieuwerkerk alleen op de polygoon, niet op het punt.
        sleutel = name.replace("(geruimd)", "").strip()
        if poly is not None:
            assert sleutel not in polygonen, f"{name}: dubbele polygoon"
            polygonen[sleutel] = polygon_wkt(poly.text)
        else:
            assert point is not None and sleutel not in punten, f"{name}: dubbel punt"
            punten[sleutel] = point_wkt(point.text)
    return polygonen, punten, verdwenen


def csv_regel(velden: list[str]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(velden)
    return buf.getvalue()


def main() -> None:
    maak_schone_kmz()
    polygonen, punten, n_verdwenen = parse_kmz()
    assert n_verdwenen == 6, n_verdwenen
    assert set(polygonen) == {NIEUW} | {f"{n}, {p}" for n, p in TERREIN_VERVANGEN}, sorted(polygonen)
    assert set(punten) == {NIEUW} | {f"{n}, {p}" for n, p in INGANG_VERPLAATST}, sorted(punten)

    raw = CSV_PATH.read_bytes().decode("utf-8-sig")
    regels = raw.splitlines(keepends=True)
    assert len(regels) == 900, len(regels)

    def zoek(naam: str, plaats: str, soort: str) -> int:
        """Regelindex van de terrein- of ingangrij met deze naam + plaats (opgeschoond)."""
        hits = []
        for i, regel in enumerate(regels[1:], start=1):
            r = next(csv.reader([regel]))
            is_soort = r[6] == "begraafplaats" if soort == "terrein" else r[5] == "ingang"
            if is_soort and r[1] == naam and r[3] == plaats:
                hits.append(i)
        assert len(hits) == 1, f"{naam}/{plaats}/{soort}: verwacht 1 rij, gevonden {len(hits)}"
        return hits[0]

    def vervang(i: int, velden: list[str]) -> None:
        einde = regels[i][len(regels[i].rstrip("\r\n")):]
        regels[i] = csv_regel(velden) + einde

    log = []

    # 1. Oude Wetering vervalt; Nieuwerkerk aan den IJssel komt op dezelfde plek.
    ti = zoek(*VERVALLEN, "terrein")
    ii = zoek(*VERVALLEN, "ingang")
    oud_terrein = next(csv.reader([regels[ti]]))
    oud_rd = transform(to_rd, shapely_wkt.loads(oud_terrein[0]))
    midden_rd = oud_rd.centroid if oud_rd.contains(oud_rd.centroid) else oud_rd.representative_point()
    midden = transform(to_wgs, midden_rd)

    naam, plaats = (s.strip() for s in NIEUW.split(",", 1))
    for r in (next(csv.reader([regel])) for regel in regels[1:]):
        assert not (r[1].lower() == naam.lower() and r[3] == plaats), f"{NIEUW} staat al in de bron"
    vervang(ti, [polygonen[NIEUW], naam, f"{plaats} (geruimd)", plaats, "geruimd", "", "begraafplaats"])
    vervang(ii, [punten[NIEUW], naam, f"{plaats} (geruimd)", plaats, "geruimd", "ingang", ""])
    log.append(f"regel {ti + 1} (terrein) en {ii + 1} (ingang): {', '.join(VERVALLEN)} -> {NIEUW} (geruimd)")

    # 2. Terreinen vervangen.
    for n, p in TERREIN_VERVANGEN:
        i = zoek(n, p, "terrein")
        r = next(csv.reader([regels[i]]))
        oud = transform(to_rd, shapely_wkt.loads(r[0]))
        nieuw = transform(to_rd, shapely_wkt.loads(polygonen[f"{n}, {p}"]))
        assert nieuw.is_valid and nieuw.intersects(oud), f"{n}, {p}: nieuwe shape raakt de oude niet"
        vervang(i, [polygonen[f"{n}, {p}"], *r[1:]])
        log.append(f"regel {i + 1}: terrein {n}, {p}: {oud.area:.0f} m2 -> {nieuw.area:.0f} m2")

    # 3. Ingang verplaatst.
    for n, p in INGANG_VERPLAATST:
        i = zoek(n, p, "ingang")
        r = next(csv.reader([regels[i]]))
        oud = transform(to_rd, shapely_wkt.loads(r[0]))
        nieuw = transform(to_rd, shapely_wkt.loads(punten[f"{n}, {p}"]))
        assert oud.distance(nieuw) < 250, f"{n}, {p}: ingang verspringt {oud.distance(nieuw):.0f} m"
        vervang(i, [punten[f"{n}, {p}"], *r[1:]])
        log.append(f"regel {i + 1}: ingang {n}, {p}: {oud.distance(nieuw):.0f} m verplaatst")

    assert len(regels) == 900
    CSV_PATH.write_bytes(("﻿" + "".join(regels)).encode("utf-8"))

    # 4. Oude Wetering als verdwenen punt (midden op het oude terrein).
    assert not AANVULLINGEN_PATH.exists(), f"{AANVULLINGEN_PATH} bestaat al"
    with AANVULLINGEN_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["omschrijving", "lon", "lat", "reden", "datum", "bron"])
        w.writerow([
            f"{VERVALLEN[0]}, {VERVALLEN[1]}",
            f"{midden.x:.6f}",
            f"{midden.y:.6f}",
            "Terrein is inmiddels bebouwd; van geruimd naar verdwenen. Geen punt aangeleverd: "
            "zwaartepunt van het oude terrein (zh-0003 tot 2026-12-14), zoals gevraagd.",
            "2026-12-14",
            "wijzigingenlijst domeinexpert, punt 24",
        ])
    log.append(f"verdwenen-aanvulling: {', '.join(VERVALLEN)} op {midden.x:.6f}, {midden.y:.6f} -> {AANVULLINGEN_PATH.name}")

    print("Wijzigingen:")
    for regel in log:
        print("  -", regel)


if __name__ == "__main__":
    main()

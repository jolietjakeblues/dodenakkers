#!/usr/bin/env python3
"""
Fetch drie gebiedslagen uit de WFS van Provincie Zuid-Holland (wens van de
opdrachtgever, 2026-12-21, na de kroonjuwelen van scripts/fetch_chs_kroonjuwelen.py):

  1. Oude stads- en dorpskernen (CHS, 161 vlakken zonder naam).
  2. Overstroomd gebied watersnoodramp 1953. LET OP: de laag van de provincie
     dekt alleen Goeree-Overflakkee ("GO" in de laagnaam), niet de andere
     gebieden in Zuid-Holland die in 1953 onder water stonden.
  3. Werelderfgoed (UNESCO), door de provincie overgenomen van de RCE. De laag
     is landelijk: alleen wat Zuid-Holland raakt blijft over, afgeknipt op de
     provinciegrens (+500 m) en licht vereenvoudigd (de Hollandse Waterlinies
     alleen al zijn anders 1,9 MB). Elk werelderfgoed heeft een kerngebied
     ("property") en soms een bufferzone: beide blijven apart bewaard.

Output: data/zuid-holland/chs-oude-kernen.geojson, chs-watersnood-1953.geojson
en werelderfgoed.geojson, elk met metadata.
"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = REPO_ROOT / "data" / "zuid-holland"
METADATA_DIR = OUTPUT_DIR / "metadata"
PROVINCIE = REPO_ROOT / "data" / "pdok" / "provincie-zuid-holland.geojson"

ENDPOINT = "https://geodata.zuid-holland.nl/geoserver/cultuur/wfs"
TO_RD = Transformer.from_crs("EPSG:4326", "EPSG:28992", always_xy=True).transform
TO_WGS = Transformer.from_crs("EPSG:28992", "EPSG:4326", always_xy=True).transform
VEREENVOUDIG_M = 3.0
PROVINCIE_MARGE_M = 500.0


def fetch(layer: str) -> list[dict]:
    url = (
        f"{ENDPOINT}?service=WFS&version=2.0.0&request=GetFeature"
        f"&typeNames={layer}&outputFormat=application/json&srsName=EPSG:4326"
    )
    with urllib.request.urlopen(url) as resp:
        return json.load(resp)["features"]


def rond(geom) -> dict:
    """GeoJSON-geometrie met 6 decimalen (ca. 10 cm)."""
    def r(c):
        return [round(c[0], 6), round(c[1], 6)] if isinstance(c[0], (int, float)) else [r(x) for x in c]
    g = mapping(geom)
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


def schrijf(naam: str, features: list[dict], layer: str, toelichting: str, bron_aantal: int) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    pad = OUTPUT_DIR / f"{naam}.geojson"
    pad.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (METADATA_DIR / f"{naam}.json").write_text(
        json.dumps(
            {
                "source": "Provincie Zuid-Holland, geodata.zuid-holland.nl (workspace cultuur)",
                "endpoint": ENDPOINT,
                "layer": layer,
                "toelichting": toelichting,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "aantal_in_bron": bron_aantal,
                "aantal_features": len(features),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(features)} van {bron_aantal} -> {pad} ({pad.stat().st_size // 1024} KB)")


def main() -> None:
    # 1. Oude stads- en dorpskernen: geen naam of nummer in de bron; alle 161
    # hebben dezelfde kenmerken (waarde Hoog, grote kans op archeologische sporen).
    layer = "cultuur:CHS_2015_ARCHEOLOGIE_KERNEN"
    kernen = fetch(layer)
    assert len(kernen) == 161, f"oude kernen: verwacht 161, gevonden {len(kernen)}"
    schrijf(
        "chs-oude-kernen",
        [
            {
                "type": "Feature",
                "properties": {"kenmerk": f["properties"].get("KENMERK_D0"), "waarde": f["properties"].get("WAARDE_B")},
                "geometry": f["geometry"],
            }
            for f in kernen
        ],
        layer,
        "CHS: oude stads- en dorpskernen. De bron geeft geen naam per kern.",
        len(kernen),
    )

    # 2. Overstroomd gebied 1953: twee features in de bron, waarvan een leeg.
    layer = "cultuur:WATERSNOODRAMP_1953_GO_OVERSTROOMD_GEBIED"
    ruw = fetch(layer)
    overstroomd = [f for f in ruw if not shape(f["geometry"]).is_empty and shape(f["geometry"]).area > 0]
    assert len(overstroomd) == 1, f"overstroomd gebied 1953: verwacht 1 gevuld vlak, gevonden {len(overstroomd)}"
    schrijf(
        "chs-watersnood-1953",
        [{"type": "Feature", "properties": {"gebied": "Goeree-Overflakkee"}, "geometry": overstroomd[0]["geometry"]}],
        layer,
        "Sporen van de watersnoodramp 1953: overstroomd gebied. Dekt ALLEEN Goeree-Overflakkee.",
        len(ruw),
    )

    # 3. Werelderfgoed: landelijk -> alleen Zuid-Holland.
    layer = "cultuur:RCE_UNESCO"
    ruw = fetch(layer)
    provincie = transform(TO_RD, shape(json.loads(PROVINCIE.read_text(encoding="utf-8"))["features"][0]["geometry"]))
    knip = provincie.buffer(0).buffer(PROVINCIE_MARGE_M)
    werelderfgoed = []
    for f in ruw:
        geom = transform(TO_RD, shape(f["geometry"])).buffer(0)
        if not geom.intersects(provincie):
            continue
        geom = geom.intersection(knip).simplify(VEREENVOUDIG_M, preserve_topology=True)
        p = f["properties"]
        werelderfgoed.append(
            {
                "type": "Feature",
                "properties": {
                    "naam": p.get("NAAM"),
                    # ruwe waarde van de bron: "property" (het werelderfgoed zelf) of "bufferzone"
                    "zone": p.get("WAARDE"),
                    "jaar": p.get("JAAR"),
                    "type": p.get("TYPE"),
                    "url": p.get("URL"),
                },
                "geometry": rond(transform(TO_WGS, geom)),
            }
        )
    werelderfgoed.sort(key=lambda f: (f["properties"]["naam"], f["properties"]["zone"] != "property"))
    assert {f["properties"]["zone"] for f in werelderfgoed} <= {"property", "bufferzone"}
    schrijf(
        "werelderfgoed",
        werelderfgoed,
        layer,
        "Werelderfgoed (UNESCO), RCE-laag via de provincie. Afgeknipt op Zuid-Holland + 500 m en vereenvoudigd (3 m).",
        len(ruw),
    )


if __name__ == "__main__":
    main()

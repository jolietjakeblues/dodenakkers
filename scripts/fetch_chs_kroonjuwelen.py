#!/usr/bin/env python3
"""
Fetch de laag "Kroonjuwelen cultureel erfgoed" uit de Cultuurhistorische
Hoofdstructuur (CHS) van Provincie Zuid-Holland (wens van de opdrachtgever,
2026-12-18): twaalf gebieden die de provincie als cultuurhistorisch topgebied
aanwijst. Toggelbare laag op de hoofdkaart; scripts/analyse_spatial.py legt de
begraafplaatsen ernaast.

Zelfde provinciale WFS-dienst als scripts/fetch_chs_archeologie.py (dekt per
definitie alleen Zuid-Holland, open data, geen API-key).

Output: data/zuid-holland/chs-kroonjuwelen.geojson
"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = REPO_ROOT / "data" / "zuid-holland"
METADATA_DIR = OUTPUT_DIR / "metadata"

ENDPOINT = "https://geodata.zuid-holland.nl/geoserver/cultuur/wfs"
LAYER = "cultuur:CHS_BELEID_KROONJUWELEN"
URL = (
    f"{ENDPOINT}?service=WFS&version=2.0.0&request=GetFeature"
    f"&typeNames={LAYER}&outputFormat=application/json&srsName=EPSG:4326"
)

# Legenda is bij alle gebieden dezelfde tekst, GDB_GEOMATTR_DATA is leeg, en
# Foto/Bijschrift verwijzen naar een bestandsnaam zonder publieke URL: de
# foto's tonen we niet.
KEEP_PROPERTIES = ["Nummer", "Naam", "Naam_lang", "Beschrijving"]
VERWACHT_AANTAL = 12

ROMEINS = {"I": 1, "V": 5, "X": 10}


def romeins_naar_getal(tekst: str) -> int:
    totaal = 0
    for i, c in enumerate(tekst):
        waarde = ROMEINS[c]
        totaal += -waarde if i + 1 < len(tekst) and ROMEINS[tekst[i + 1]] > waarde else waarde
    return totaal


def main() -> None:
    with urllib.request.urlopen(URL) as resp:
        data = json.load(resp)

    features = data["features"]
    assert len(features) == VERWACHT_AANTAL, f"verwacht {VERWACHT_AANTAL} kroonjuwelen, gevonden {len(features)}"
    assert len({f["properties"]["Nummer"] for f in features}) == len(features), "kroonjuweelnummers zijn niet uniek"
    features.sort(key=lambda f: romeins_naar_getal(f["properties"]["Nummer"]))
    out = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {k: f["properties"].get(k) for k in KEEP_PROPERTIES},
                "geometry": f["geometry"],
            }
            for f in features
        ],
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    geojson_path = OUTPUT_DIR / "chs-kroonjuwelen.geojson"
    geojson_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")

    metadata = {
        "source": "Provincie Zuid-Holland, Cultuurhistorische Hoofdstructuur (CHS)",
        "viewer": "https://apps.vertigisstudio.com/web/?app=9f054461f565485086e16b91240c01e3",
        "endpoint": ENDPOINT,
        "layer": LAYER,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "aantal_features": len(features),
    }
    (METADATA_DIR / "chs-kroonjuwelen.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"{len(features)} kroonjuwelen -> {geojson_path}")


if __name__ == "__main__":
    main()

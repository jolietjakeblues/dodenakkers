#!/usr/bin/env python3
"""
Haalt de officiele woonplaatsnamen in Zuid-Holland op: de woonplaatsen uit de
Basisregistratie Adressen en Gebouwen (BAG), via de PDOK Locatieserver.

Waarvoor: de plaatsnamen op de kaart volgen de officiele spelling (wens van
de opdrachtgever, 2026-12-14). scripts/plaatsnamen.py gebruikt deze lijst om
een plaatsnaam uit de bron ("Oude Tonge", "Nieuw Lekkerland") om te zetten
naar de officiele schrijfwijze ("Oude-Tonge", "Nieuw-Lekkerland").

Alle woonplaatsen worden opgehaald en hier op provincie gefilterd (zelfde
voorzichtigheid als bij de andere PDOK-scripts: niet op een filter aan de
serverkant vertrouwen).

Output: data/pdok/woonplaatsen-zuid-holland.json + metadata/woonplaatsen-zuid-holland.json
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = REPO_ROOT / "data" / "pdok"
METADATA_DIR = OUTPUT_DIR / "metadata"

ENDPOINT = "https://api.pdok.nl/bzk/locatieserver/search/v3_1/free"
PROVINCIE = "Zuid-Holland"
PER_PAGINA = 100


def main() -> None:
    docs: list[dict] = []
    start = 0
    while True:
        params = {
            "q": "*:*",
            "fq": "type:woonplaats",
            "fl": "identificatie,woonplaatsnaam,gemeentenaam,provincienaam",
            "sort": "woonplaatsnaam asc, identificatie asc",
            "rows": PER_PAGINA,
            "start": start,
        }
        with urllib.request.urlopen(f"{ENDPOINT}?{urllib.parse.urlencode(params)}", timeout=30) as resp:
            response = json.load(resp)["response"]
        docs.extend(response["docs"])
        start += PER_PAGINA
        if start >= response["numFound"]:
            break
    assert len(docs) == response["numFound"], (len(docs), response["numFound"])
    assert len({d["identificatie"] for d in docs}) == len(docs), "dubbele woonplaats-identificatie"

    woonplaatsen = sorted(
        (
            {"woonplaats": d["woonplaatsnaam"], "gemeente": d["gemeentenaam"], "identificatie": d["identificatie"]}
            for d in docs
            if d.get("provincienaam") == PROVINCIE
        ),
        key=lambda w: (w["woonplaats"], w["gemeente"]),
    )
    assert 150 < len(woonplaatsen) < 600, f"onverwacht aantal woonplaatsen in {PROVINCIE}: {len(woonplaatsen)}"

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    pad = OUTPUT_DIR / "woonplaatsen-zuid-holland.json"
    pad.write_text(json.dumps({"woonplaatsen": woonplaatsen}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (METADATA_DIR / "woonplaatsen-zuid-holland.json").write_text(
        json.dumps(
            {
                "bron": "BAG-woonplaatsen via PDOK Locatieserver",
                "endpoint": ENDPOINT,
                "filter": f"type:woonplaats, provincienaam == {PROVINCIE} (aan deze kant gefilterd)",
                "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "aantal_landelijk": len(docs),
                "aantal": len(woonplaatsen),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(woonplaatsen)} woonplaatsen in {PROVINCIE} (van {len(docs)} landelijk) -> {pad}")


if __name__ == "__main__":
    main()

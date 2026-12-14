#!/usr/bin/env python3
"""
Eenmalig: twee begraafplaatsen op geruimd zetten, naar de Excel van de
domeinexpert van 2026-12-14 (Status "Geruimd", rijen hernummerd naar de
geruimd-reeks):

  - NH Kerkhof, Koudekerk aan den Rijn (Excel Nr 319, was 1617 "Gesloten")
  - RK begraafplaats, Nieuwerkerk aan den IJssel (Excel Nr 320, was 814 "In gebruik")

Op de kaart stonden beide nog als niet geruimd. Besluit van de opdrachtgever
(2026-12-14): de Excel volgen. Terrein- en ingangrij krijgen allebei
geruimd="geruimd" en "(geruimd)" achter `plaats (origineel)`, zelfde conventie
als scripts/fix_antwoorden_domeinexpert_2026_10_19.py.

Regel voor regel herschreven, zodat de rest van de bron-CSV byte-gelijk blijft.
Eenmalig gedraaid; daarna scripts/build_base_dataset.py en verder.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = REPO_ROOT / "data" / "Begraafplaatsen Zuid-Holland- Zuid-Holland.csv"

GERUIMD = [
    ("NH Kerkhof", "Koudekerk aan den Rijn"),
    ("RK begraafplaats", "Nieuwerkerk aan den IJssel"),
]


def main() -> None:
    regels = CSV_PATH.read_bytes().decode("utf-8-sig").splitlines(keepends=True)
    gewijzigd = []
    for naam, plaats in GERUIMD:
        hits = []
        for i, regel in enumerate(regels[1:], start=1):
            r = next(csv.reader([regel]))
            if r[1] == naam and r[3] == plaats:
                hits.append((i, r))
        assert len(hits) == 2, f"{naam}/{plaats}: verwacht 2 rijen (terrein + ingang), gevonden {len(hits)}"
        assert sorted((r[5], r[6]) for _, r in hits) == [("", "begraafplaats"), ("ingang", "")]
        for i, r in hits:
            assert r[4] == "" and "(geruimd)" not in r[2], f"{naam}/{plaats}: staat al op geruimd"
            r[2], r[4] = f"{r[2]} (geruimd)", "geruimd"
            buf = io.StringIO()
            csv.writer(buf, lineterminator="").writerow(r)
            einde = regels[i][len(regels[i].rstrip("\r\n")):]
            regels[i] = buf.getvalue() + einde
            gewijzigd.append(f"regel {i + 1}: {naam}, {plaats} -> geruimd")
    assert len(gewijzigd) == 4
    CSV_PATH.write_bytes(("﻿" + "".join(regels)).encode("utf-8"))
    print("\n".join(gewijzigd))


if __name__ == "__main__":
    main()

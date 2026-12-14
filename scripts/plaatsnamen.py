#!/usr/bin/env python3
"""
Officiele spelling van plaatsnamen (wens van de opdrachtgever, 2026-12-14).

Maatstaf: de woonplaatsnamen uit de BAG (data/pdok/woonplaatsen-zuid-holland.json,
scripts/fetch_woonplaatsen.py). Een plaatsnaam uit de bron die op hoofdletters,
spaties, streepjes en apostroffen na gelijk is aan een BAG-woonplaats krijgt
de BAG-schrijfwijze ("Oude Tonge" -> "Oude-Tonge"). Wat niet mechanisch te
herleiden is staat in ALIASSEN, met de reden erbij.

Bewust NIET gedaan:
  - Een dorp, buurtschap of wijk dat zelf geen BAG-woonplaats is (Katwijk aan
    Zee, Stompwijk, Scheveningen, Kethel, ...) blijft staan. Het vervangen door
    de woonplaats waar het in ligt (Katwijk, Leidschendam, 's-Gravenhage,
    Schiedam) is geen spelling maar een andere, grovere plaatsaanduiding.
  - "Den Haag" blijft "Den Haag" (besluit van de opdrachtgever, 2026-12-14),
    ook al heet de BAG-woonplaats "'s-Gravenhage". Komt "'s-Gravenhage" uit een
    bron, dan wordt het "Den Haag" (UITZONDERINGEN).
  - De administratieve BAG-namen "Bleskensgraaf ca", "Hoogvliet Rotterdam" en
    "Pernis Rotterdam" worden niet overgenomen; de gangbare naam blijft staan.

Alleen stdlib, zodat ook build-scripts zonder extra pakketten dit kunnen gebruiken.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WOONPLAATSEN_PATH = REPO_ROOT / "data" / "pdok" / "woonplaatsen-zuid-holland.json"

# bronnaam (kleine letters) -> officiele BAG-woonplaatsnaam
ALIASSEN = {
    # "aan de" in de bron, officieel "aan den".
    "ouderkerk aan de ijssel": "Ouderkerk aan den IJssel",
    # Tikfout in de bron.
    "berkel en rodenrijd": "Berkel en Rodenrijs",
}


# Plaatsen waar de kaart bewust NIET de BAG-naam toont: bronnaam of BAG-naam
# (kleine letters) -> naam op de kaart.
UITZONDERINGEN = {
    "den haag": "Den Haag",
    "'s-gravenhage": "Den Haag",
}


def _sleutel(naam: str) -> str:
    return re.sub(r"[^a-z]", "", naam.lower())


@lru_cache(maxsize=1)
def _woonplaatsen() -> tuple[frozenset[str], dict[str, str]]:
    namen = [w["woonplaats"] for w in json.loads(WOONPLAATSEN_PATH.read_text(encoding="utf-8"))["woonplaatsen"]]
    per_sleutel: dict[str, str] = {}
    for naam in namen:
        assert per_sleutel.setdefault(_sleutel(naam), naam) == naam, f"dubbelzinnige woonplaatsnaam: {naam}"
    for doel in ALIASSEN.values():
        assert doel in namen, f"alias verwijst naar onbekende woonplaats: {doel}"
    return frozenset(namen), per_sleutel


def officiele_plaats(plaats: str | None) -> tuple[str | None, str]:
    """-> (plaatsnaam in officiele spelling, herkomst).

    herkomst: "bag" (stond al goed), "bag_spelling" (schrijfwijze aangepast),
    "bag_alias" (via ALIASSEN), "uitzondering" (UITZONDERINGEN) of
    "geen_bag_woonplaats" (ongewijzigd)."""
    if not plaats or not plaats.strip():
        return plaats, "geen_bag_woonplaats"
    plaats = plaats.strip()
    if plaats.lower() in UITZONDERINGEN:
        return UITZONDERINGEN[plaats.lower()], "uitzondering"
    namen, per_sleutel = _woonplaatsen()
    if plaats in namen:
        return plaats, "bag"
    if plaats.lower() in ALIASSEN:
        return ALIASSEN[plaats.lower()], "bag_alias"
    if _sleutel(plaats) in per_sleutel:
        return per_sleutel[_sleutel(plaats)], "bag_spelling"
    return plaats, "geen_bag_woonplaats"

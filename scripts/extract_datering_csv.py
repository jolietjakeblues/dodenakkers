#!/usr/bin/env python3
"""
Maakt de PII-vrije extractie data/Begraafplaatsen Zuid-Holland - datering.csv
uit de master-Excel van de domeinexpert (tabblad "Alle begraafplaatsen").

De Excel zelf staat niet in git (contactgegevens op andere tabbladen en in
oudere versies ook op dit tabblad). Dit script neemt alleen kolommen van een
vaste lijst over (TOEGESTAAN) en stopt bij een onbekende kolom: een nieuwe
kolom komt dus nooit ongezien in de repo. Kolommen met contactgegevens
(GEWEIGERD) worden altijd overgeslagen. Na het schrijven volgt een scan op
e-mailadressen en telefoonnummers.

Tot 2026-12-14 werd deze extractie met de hand gemaakt; de Excel van die datum
heeft een andere kolomindeling (o.a. nieuw: Kerkhof, Stads-Dorpsgezicht,
Overige bebouwing, Stedenbouwkundige context, waterpartij, Monument, Naam
verordening, Wijzigen, Indicatie; vervallen: Provincie, Postadres, PC Eig.,
tweede Plaats, wc, Kadaster). De scripts die de CSV lezen zoeken kolommen op
naam.

Gebruik:
  python scripts/extract_datering_csv.py "data/data_14-12/Begraafplaatsen Zuid-Holland.xlsx"
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import openpyxl

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "data" / "Begraafplaatsen Zuid-Holland - datering.csv"
TABBLAD = "Alle begraafplaatsen"

TOEGESTAAN = [
    "Nr", "Naam", "Kerkhof", "Gem/Bijz.", "Sign", "Bezoekadres", "Huisnummer", "NA", "PC", "Plaats", "Gemeente",
    "Provincie", "Status", "Verbijzondering status", "MIP", "Stads-Dorpsgezicht", "Rijksmonument",
    "Gemeentelijk monument", "Rmonr.", "Link", "Beschermd deel", "Eigenaar", "Jaartal", "Circa", "Periode",
    "Ontwerp van", "Grondvorm", "wc", "lijk", "aula", "Overige bebouwing", "Stedenbouwkundige context",
    "waterpartij", "KASKI", "Bijzonderheden", "Grootte", "Isl.", "Kadaster", "Groenaanleg voor SIM", "Monument",
    "Naam verordening", "Wijzigen", "Indicatie",
]
GEWEIGERD = {"Check", "Rene", "Laatste bezoek", "Contactpersoon", "Telefoon", "E-mail", "Website", "Postadres", "PC Eig."}
VERPLICHT = ["Nr", "Naam", "Bezoekadres", "Huisnummer", "PC", "Plaats", "Gemeente", "Status", "Rijksmonument",
             "Gemeentelijk monument", "Rmonr.", "Beschermd deel", "Jaartal", "Circa", "Periode"]

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
TELEFOON = re.compile(r"(?<!\d)(?:\+31|0)[\s-]?\d{1,3}[\s-]?\d{6,8}(?!\d)|(?<!\d)06[\s-]?\d{8}(?!\d)")


def als_tekst(waarde) -> str:
    if waarde is None:
        return ""
    if isinstance(waarde, float) and waarde.is_integer():
        waarde = int(waarde)
    # geen regeleinden of scheidingstekens in een cel: een rij blijft een regel
    return re.sub(r"\s*[\r\n]+\s*", "; ", str(waarde)).replace("|", "/").strip()


def main() -> None:
    assert len(sys.argv) == 2, __doc__
    wb = openpyxl.load_workbook(sys.argv[1], data_only=True)
    ws = wb[TABBLAD]

    kop = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    kolommen: list[tuple[int, str]] = []
    gezien: set[str] = set()
    for i, naam in enumerate(kop):
        if naam is None:
            continue
        naam = str(naam).strip()
        if naam in GEWEIGERD:
            continue
        if naam in gezien:
            # tweede "Plaats" = plaats van de eigenaar (oude indeling): niet overnemen
            assert naam == "Plaats", f"dubbele kolom {naam!r}"
            continue
        assert naam in TOEGESTAAN, f"onbekende kolom {naam!r}: eerst beoordelen (persoonsgegevens?) en dan toevoegen aan TOEGESTAAN"
        gezien.add(naam)
        kolommen.append((i, naam))
    ontbreekt = [n for n in VERPLICHT if n not in gezien]
    assert not ontbreekt, f"verplichte kolommen ontbreken: {ontbreekt}"

    rijen = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if all(v in (None, "") for v in r):
            continue
        rijen.append([als_tekst(r[i]) for i, _ in kolommen])
    i_naam = [n for _, n in kolommen].index("Naam")
    assert all(rij[i_naam] for rij in rijen), "rij zonder naam"

    for rij in rijen:
        for cel in rij:
            assert not EMAIL.search(cel), f"e-mailadres in de extractie: rij {rij[0]} {rij[i_naam]}"
            assert not TELEFOON.search(cel), f"telefoonnummer in de extractie: rij {rij[0]} {rij[i_naam]}"

    with OUT_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter="|", lineterminator="\n")
        w.writerow([n for _, n in kolommen])
        w.writerows(rijen)
    print(f"{len(rijen)} rijen, {len(kolommen)} kolommen -> {OUT_PATH}")
    print("  overgeslagen kolommen:", sorted(str(k).strip() for k in kop if k is not None and str(k).strip() in GEWEIGERD) or "geen")


if __name__ == "__main__":
    main()

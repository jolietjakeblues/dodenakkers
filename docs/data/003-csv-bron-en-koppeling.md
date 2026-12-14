# Data 003: CSV als genormaliseerde bronlaag

## Besluit

Voor de verdere verwerking gebruiken we de aangeleverde CSV als primaire genormaliseerde invoerlaag.

De KML blijft behouden als oorspronkelijke kaartbron en controlemateriaal.

## Beschikbare velden

De CSV bevat:

```text
WKT
naam
plaats (origineel)
plaats (opgeschoon)
geruimd
ingang
begraafplaats
```

Hierdoor hoeven drie betekenissen niet meer uit naam of geometrie te worden geraden:

- `geruimd`: bronstatus;
- `ingang`: het record is een toegangspunt;
- `begraafplaats`: het record is een terrein.

## Brongeometrie

- record met `begraafplaats` bevat de terreinpolygoon;
- record met `ingang` bevat het toegangspunt;
- terrein en ingang blijven afzonderlijke geometrieën met een eigen betekenis.

## Koppelstrategie

We koppelen in deze volgorde:

1. unieke combinatie van genormaliseerde `naam` + `plaats (opgeschoon)`;
2. voor resterende naamvarianten: ruimtelijke nabijheid van ingang tot terrein;
3. bijzondere gevallen expliciet markeren;
4. geen ontbrekende ingang verzinnen.

De bronvelden blijven altijd bewaard zodat elke automatische koppeling controleerbaar is.

## Bijzondere gevallen

### Duinrust, Katwijk aan Zee

Eén ingangspunt heet:

`Gem. begraafplaats Duinrust en NH begraafplaats`

Dit punt ligt bij twee afzonderlijke terreinrecords. We behandelen dit als een gedeelde ingang en bewaren beide terreinen als afzonderlijke records.

### Oudenhoorn (2026-08-23, opgelost -- in twee stappen, tweede stap definitief)

Voor `Gem. begraafplaats, Oudenhoorn` was in de bron geen ingangspunt
gevonden (`koppelwijze = missing`). Bij het uitzoeken bleek de bron wél een
ingangpunt te bevatten, maar verkeerd gelabeld: getagd als `NH Kerkhof,
Oudenhoorn` (koppelde dus via exacte naam+plaats aan het NH Kerkhof-terrein),
terwijl het punt ruimtelijk 132 m van het NH Kerkhof-terrein ligt en 0 m van
-- dus binnen -- het terrein van Gem. begraafplaats.

**Eerste poging** (de opdrachtgever, tegen zijn eigen database bevestigd): het
verkeerd-gelabelde punt hernoemd naar `Gem. begraafplaats, Oudenhoorn` en
`Gem. begraafplaats` op `geruimd` gezet (dit was zelf al een eerdere
correctie, van 2026-08-22, zie hieronder), met een nieuwe tweede ingang op
de zuidwesthoek van het terrein (`POINT (4.191578 51.826529)`, "ter
linkerzijde (west)"). Uitgevoerd via `scripts/fix_oudenhoorn_ingang.py`.
Dit vereiste tijdelijk een `EXTRA_INGANG_EXCEPTIONS`-mechanisme in
`scripts/build_base_dataset.py` (één terrein met twee eigen ingangen).

**de domeinexpert corrigeerde dit dezelfde dag** na het zien van de live kaart (WhatsApp
naar de opdrachtgever, met een satellietscreenshot van beide terreinen): "De groene moet
geruimd en de bruine niet. Ingang aan westzijde van de bruine moet naar de
groene, nagenoeg zelfde locatie." Groen = `NH Kerkhof`, bruin = `Gem.
begraafplaats`. Uitgevoerd via `scripts/fix_oudenhoorn_reversed.py`
(eenmalig gedraaid):

1. `NH Kerkhof, Oudenhoorn` -> `geruimd`; `Gem. begraafplaats, Oudenhoorn`
   -> niet-geruimd (de omgekeerde van de eerdere, foutieve
   2026-08-22-correctie -- "Kerkhof" in de oorspronkelijke foutmelding van de domeinexpert
   bleek dus letterlijk `NH Kerkhof` te betekenen, niet `Gem.
   begraafplaats`);
2. de nieuwe west-ingang (`POINT (4.191578 51.826529)`) hertoegewezen van
   `Gem. begraafplaats` naar `NH Kerkhof`, geruimd-status volgt het nieuwe
   terrein;
3. de andere ingang (`POINT (4.192397 51.826557)`, de oorspronkelijk
   verkeerd-gelabelde) blijft bij `Gem. begraafplaats` (de domeinexpert noemde alleen
   "de ingang aan westzijde"), nu terug naar niet-geruimd.

Resultaat: beide terreinen hebben weer precies 1 eigen ingang, zoals elk
ander record in de dataset. Het `EXTRA_INGANG_EXCEPTIONS`-mechanisme was
dus niet meer nodig en is teruggedraaid (`properties.ingang_extra` bestaat
niet meer).

### NH Kerkhof, Oudenhoorn: eigen ingang (2026-08-24)

Na stap 2 hierboven had `NH Kerkhof, Oudenhoorn` weliswaar een ingang, maar
die lag ~130 m van zijn eigen terrein -- feitelijk de zuidwesthoek van het
*andere* terrein (Gem. begraafplaats). NH Kerkhof blijkt een ommuurde/
omgrachte kerkterp te zijn met eigen voetbruggen over de gracht. Opgezocht
via de echte BGT-brondata (PDOK OGC API,
`https://api.pdok.nl/lv/bgt/ogc/v1/collections/overbruggingsdeel/items`,
laag `overbruggingsdeel` met `hoort_bij_typeoverbrugging = brug`, elk met
een aansluitend `voetpad` in de laag `wegdeel`) in plaats van pixels te
schatten op een screenshot: precies 3 actieve bruggen over de gracht --
zuid (4.19132, 51.82773), noordoost (4.19145, 51.82833), west (4.19094,
51.82804).

Eerste keuze: de noordoostbrug, overeenkomstig het toegangspad dat zowel op
de satellietfoto van de opdrachtgever als op een BGT-laagscreenshot
zichtbaar leek (pad vanaf de noordzijde van de ring naar het kerkgebouw).
Uitgevoerd via `scripts/fix_oudenhoorn_nh_kerkhof_ingang.py` (eenmalig
gedraaid): ingang-WKT van `POINT (4.191578 51.826529)` naar
`POINT (4.19145 51.82833)`.

**Correctie (zelfde dag):** verkeerde brug gekozen. De opdrachtgever
deelde een Google Maps-pin
(`https://maps.app.goo.gl/sjR4CcPvCResN9Ns5`, resolvet naar
`51.8280348,4.1908791999999995`) voor de echte ingang -- 4,2 m van de
westbrug-kandidaat, 51,3 m van de gekozen noordoostbrug. Uitgevoerd via
`scripts/fix_oudenhoorn_nh_kerkhof_ingang2.py` (eenmalig gedraaid):
ingang-WKT naar `POINT (4.190879 51.828035)` -- de exacte, geresolvede
Google Maps-coördinaat, niet de afgeronde BGT-brugcentroïde. Nu ~7 m van
het eigen terrein (nog steeds de gracht/wal-breedte). Alleen de coördinaat
is gewijzigd, geen rijen toegevoegd of verwijderd.

### Vijfheerenlanden (2026-08-19, bronwijziging)

Bij de gemeentelijke herindeling van 2019 ging Vijfheerenlanden (Ameide,
Hei en Boeicop, Kedichem, Leerbroek, Leerdam, Lexmond, Meerkerk, Nieuwland,
Oosterwijk, Schoonrewoerd, Tienhoven) van provincie Zuid-Holland naar
provincie Utrecht. De domeinexpert had deze 20 begraafplaatsen destijds al uit een
Excel-versie van de bron verwijderd, maar die correctie had de KML/CSV die
deze build leest nooit bereikt.

Verwijderd via `scripts/fix_vijfheerenlanden.py` (eenmalig gedraaid,
2026-08-19): 20 terreinen + hun 20 gekoppelde ingangen (40 bronregels),
op naam+plaats geverifieerd tegen de opgave van de domeinexpert voordat er iets verwijderd
werd. Bron ging van 924 naar 884 records; basisdataset van 463 naar 443
begraafplaatsen. Zie `git log -- "data/Begraafplaatsen Zuid-Holland- Zuid-Holland.csv"`
voor de exacte verwijderde rijen (provenance via git-historie, niet apart
gearchiveerd).

## Statusconflicten

Wanneer de status van terrein en ingang verschilt:

```text
geruimd = null
status_conflict = true
```

Beide bronwaarden blijven aanwezig:

```text
geruimd_bron_terrein
geruimd_bron_ingang
```

Dit maakt handmatige validatie mogelijk zonder informatieverlies.

### Statusconflicten (2026-08-20, opgelost)

De 4 conflicten die zich in de bron voordeden (RK begraafplaats Oude
Wetering, Oud NH kerkhof Schoonhoven, NH Kerkhof Zwammerdam, Vm. NH kerkhof
Maasland) zijn door de domeinexpert bevestigd als geruimd. Opgelost via
`scripts/fix_statusconflicten.py` (eenmalig gedraaid, 2026-08-20): voor elk
conflict is de rij (terrein of ingang) die nog niet `geruimd` had daarop
gezet, en heeft `plaats (origineel)` de bestaande `(geruimd)`-suffixconventie
gekregen. `data/generated/statusconflicten.csv` is nu leeg; het mechanisme
in `scripts/build_base_dataset.py` blijft bestaan voor eventuele toekomstige
conflicten.

### Losse geruimd-correcties (2026-08-22)

Opdrachtgever de domeinexpert meldde twee losstaande fouten in de bron (niet gerelateerd
aan de statusconflicten hierboven -- deze twee hadden helemaal geen
`geruimd`-waarde, dus geen conflict, gewoon een ontbrekende waarde):

- Oudenhoorn, `Gem. begraafplaats` (de variant zonder ingang, zie "Bijzondere
  gevallen" hieronder -- niet de andere Oudenhoorn-begraafplaats, `NH
  Kerkhof`, die wel een ingang heeft);
- Stad aan 't Haringvliet, `NH kerkhof` (niet de andere begraafplaats in dat
  dorp, `Gem. Begraafplaats`).

Beide zijn nu `geruimd`. Opgelost via
`scripts/fix_geruimd_oudenhoorn_haringvliet.py` (eenmalig gedraaid).

### Tijdelijk Zuid-Holland.kmz (2026-08-23, bronwijziging)

de domeinexpert leverde een aparte KMZ (`data/Tijdelijk Zuid-Holland.kmz`, bewaard voor
provenance naast de KML) met 3 nieuwe begraafplaatsen die nog niet in de
hoofdbron zaten:

- Nieuwe Joodse begraafplaats, Schiedam (geruimd);
- Grafmonument juffrouw Begeer, Voorschoten (niet geruimd);
- NH Kerkhof, Oud-Alblas (geruimd).

Elk placemark leverde een terrein-Polygon en een ingang-Point, dezelfde
structuur als de bestaande bron. Toegevoegd via
`scripts/add_tijdelijk_zuidholland_kmz.py` (eenmalig gedraaid, 2026-08-23):
6 rijen (3 terreinen + 3 ingangen) achteraan de CSV. Alle 3 koppelen exact
op naam + opgeschoonde plaats (geen van de drie botst met een bestaande
naam+plaats-combinatie in de bron). Bron ging van 884 naar 890 records;
basisdataset van 443 naar 446 begraafplaatsen.

### Tijdelijk Zuid-Holland 2.kmz (2026-08-26, bronwijziging)

de domeinexpert leverde een tweede, losstaande KMZ met dezelfde bestandsnaam als
hierboven -- bewaard als `data/Tijdelijk Zuid-Holland 2.kmz` om de eerste
niet te overschrijven -- met 2 nieuwe begraafplaatsen die nog niet in de
hoofdbron zaten:

- NH kerkhof, De Lier (geruimd);
- NH Kerkhof, Oostvoorne (geruimd).

Beide namen zijn onafhankelijk van de al bestaande begraafplaatsen in
diezelfde plaatsen (`Gem. begraafplaats, De Lier` en `Gem. begraafplaats
Westvoorne, Oostvoorne`) -- geen naamsbotsing, echt 2 nieuwe records.
Elk placemark leverde weer een terrein-Polygon en een ingang-Point.
Toegevoegd via `scripts/add_tijdelijk_zuidholland_kmz2.py` (eenmalig
gedraaid, 2026-08-26): 4 rijen (2 terreinen + 2 ingangen) achteraan de CSV.
Beide koppelen exact op naam + opgeschoonde plaats. Bron ging van 891 naar
895 records; basisdataset van 446 naar 448 begraafplaatsen.

### Twee plaats-velden gecorrigeerd (2026-08-26, bijvangst)

Gevonden als bijvangst bij het bouwen van de statistiekenpagina (een
"meeste totale oppervlakte per plaats"-tabel groepeerde Den Haag in twee
stukken, en een begraafplaats zonder plaats verscheen als "(onbekend)" in
elke per-plaats-tabel):

- `Gem. begraafplaats Westduin` (terrein + ingang) had `plaats (origineel)`
  = `plaats (opgeschoon)` = `"Dan Haag"` -- een tikfout in de bron, geen
  andere `Gem. begraafplaats Westduin, Den Haag` bestond om mee te botsen.
- `RK begraafplaats Schiedam` (terrein) had een lege `plaats`-kolom -- de
  plaatsnaam stond alleen in `naam` gebakken. De gekoppelde ingang (`RK
  begraafplaats`, plaats `Schiedam`) had het al wel correct, en de koppeling
  liep toch al via `spatial_name_variant` (de naam-strings verschillen
  sowieso), dus dit vult alleen de ontbrekende waarde aan.

Beide gecorrigeerd via `scripts/fix_plaats_typos.py` (eenmalig gedraaid).
Geen rijen toegevoegd/verwijderd, geen koppelcategorie veranderd
(`exact_name_place`/`spatial_name_variant`-tellingen blijven gelijk).

### Antwoorden van de domeinexpert op de vragenlijst (2026-10-19)

Naar aanleiding van [009 Vragen aan de domeinexpert](009-vragen-domeinexpert.md)
zijn twee dingen in de bron-CSV aangepast, via
`scripts/fix_antwoorden_domeinexpert_2026_10_19.py` (eenmalig gedraaid; telkens
terrein- én ingangrij):

- **Status**: NH Kerkhof, Middelharnis en NH kerkhof, Hoogblokland zijn
  `geruimd` ("de excel gaat hier boven wat er op de kaart staat"). Beide hadden
  een lege `geruimd`-waarde (dus geen statusconflict). Daarmee komen de totalen
  exact overeen met de Excel: 50 geruimd en 400 niet-geruimd (316 in gebruik +
  84 gesloten).
- **Naam**: de `NH begraafplaats` in Puttershoek is `Nieuwe gemeentelijke
  begraafplaats` (de naam uit de Excel). Beide rijen zijn samen hernoemd, anders
  breekt de koppeling op naam + plaats tussen terrein en ingang.

De jaartallen/perioden uit dezelfde antwoorden staan niet in de CSV maar in
`data/datering-correcties.json` (zie [007](007-datering-bevindingen.md)). Over
de drie dubbele nummers in de Excel (66, 67, 74) zei de domeinexpert dat het zo
klopt: de geruimde begraafplaatsen (NH Kerkhof Zwammerdam, H Jacobusbegraafplaats
Oude Wetering, NH Kerkhof 's-Gravendeel) komen uit een aparte lijst en zijn in de
Excel geel gemarkeerd. Nr is dus geen unieke sleutel en wordt niet als zodanig
gebruikt.

### Wijzigingen van de domeinexpert (2026-12-14, bronwijziging)

Kmz met 12 objecten (punten 24 en 25 van de wijzigingenlijst), verwerkt met
`scripts/fix_wijzigingen_2026_12_14.py`:

| Begraafplaats | Wijziging |
|---|---|
| NH Kerkhof, Nieuwerkerk aan den IJssel (geruimd) | nieuw: terrein + ingang |
| Laurentiuskerkhof, Voorschoten | terrein vervangen (1.908 -> 2.222 m2) |
| Sint Petrus' Bandenbegraafplaats, Roelofarendsveen | terrein vervangen (2.584 -> 6.813 m2) |
| Begraafplaats Neder-Hardinxveld, Giessendam | terrein vervangen (22.241 -> 23.059 m2) |
| Gemeentelijke begraafplaats, Leimuiden | ingang 38 m verplaatst |
| RK begraafplaats, Oude Wetering (geruimd) | vervallen, naar de verdwenen begraafplaatsen |

Het aantal bronrecords blijft 899 (450 terreinen, 449 ingangen). De rijen van
Nieuwerkerk staan op de plek van de vervallen rijen van Oude Wetering, omdat de
id's (`zh-NNNN`) de rijvolgorde volgen: een rij schrappen zou 447 id's
verschuiven, en `data/datering-correcties.json` en permalinks hangen daaraan.
Alleen `zh-0003` heeft dus een andere betekenis gekregen.

De polygoon van Nieuwerkerk heet in de kmz "... (geruimd)", het punt niet; beide
rijen zijn als geruimd opgenomen (de wijzigingenlijst zegt "geruimd").

De 6 "Verdwenen NNNN"-punten in dezelfde kmz en het punt voor Oude Wetering
(`data/verdwenen-aanvullingen.csv`, zwaartepunt van het oude terrein) worden
gelezen door `scripts/build_verdwenen_begraafplaatsen.py`: 92 -> 99.

## Rol van de KML

De KML blijft nuttig voor:

- vergelijking met de oorspronkelijke My Maps-weergave;
- controle dat geometrieën correct zijn overgenomen;
- provenance;
- eventueel reproduceren van oorspronkelijke styling.

Voor de build gebruiken we echter de expliciet gestructureerde CSV.

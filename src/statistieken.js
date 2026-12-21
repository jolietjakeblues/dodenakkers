// Dodenakkers Zuid-Holland - statistiekenpagina (2026-08-26, wens van de opdrachtgever).
//
// Leest het vooraf berekende data/generated/statistieken.json (zie
// scripts/compute_statistics.py) en rendert het als losse secties met
// key/value-blokken en tabellen. Geen berekeningen hier -- alleen weergave,
// dezelfde scheiding tussen scripts/ (rekenen) en src/ (tonen) als de rest
// van de site.

const statusEl = document.getElementById("stats-status");

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  if (tag === "th" && !Object.hasOwn(props, "scope")) node.setAttribute("scope", "col");
  Object.entries(props).forEach(([k, v]) => {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  });
  children.forEach((c) => node.appendChild(c));
  return node;
}

function fmt(n) {
  if (n === null || n === undefined) return "-";
  return new Intl.NumberFormat("nl-NL").format(n);
}

function renderSection(container, title, note, bodyNodes) {
  const section = el("div", { class: "stats-section" });
  section.appendChild(el("h2", { text: title }));
  if (note) section.appendChild(el("p", { class: "hint" , text: note }));
  bodyNodes.forEach((n) => section.appendChild(n));
  container.appendChild(section);
}

function kv(pairs) {
  const dl = el("dl", { class: "stats-kv" });
  for (const [k, v] of pairs) {
    if (v === null || v === undefined) continue;
    dl.appendChild(el("dt", { text: k }));
    dl.appendChild(el("dd", { text: v }));
  }
  return dl;
}

function table(headers, rows) {
  const wrap = el("div", { class: "stats-table-wrap" });
  const t = el("table", { class: "stats-table" });
  t.appendChild(el("caption", { class: "visually-hidden", text: `Tabel met ${headers.join(", ")}` }));
  const thead = el("tr", {}, headers.map((h) => el("th", { text: h })));
  t.appendChild(el("thead", {}, [thead]));
  const tbody = el("tbody");
  rows.forEach((row) => {
    tbody.appendChild(el("tr", {}, row.map((cell) => el("td", { text: cell }))));
  });
  t.appendChild(tbody);
  wrap.appendChild(t);
  return wrap;
}

function plaatsNaam(p) {
  return p || "(onbekend)";
}

function histogramBars(buckets) {
  const wrap = el("div", { class: "datering-histogram" });
  const max = Math.max(1, ...buckets.map((b) => b.aantal));
  for (const b of buckets) {
    const row = el("div", { class: "histogram-row" });
    row.appendChild(el("span", { class: "histogram-label", text: b.label }));
    const barWrap = el("span", { class: "histogram-bar-wrap" });
    const bar = el("span", { class: "histogram-bar" });
    bar.style.width = `${Math.round((b.aantal / max) * 100)}%`;
    barWrap.appendChild(bar);
    row.appendChild(barWrap);
    row.appendChild(el("span", { class: "histogram-count", text: fmt(b.aantal) }));
    wrap.appendChild(row);
  }
  return wrap;
}

async function main() {
  const res = await fetch("../data/generated/statistieken.json");
  if (!res.ok) throw new Error(`statistieken.json: HTTP ${res.status}`);
  const s = await res.json();

  // --- Basis ---
  renderSection(
    document.getElementById("stats-basis"),
    "Basisstatistieken",
    null,
    [
      kv([
        ["Totaal aantal begraafplaatsen", fmt(s.basis.totaal)],
        ["Totale oppervlakte", `${fmt(s.basis.totaal_ha)} ha`],
        ["Niet-geruimd", fmt(s.basis.niet_geruimd)],
        ["Geruimd", `${fmt(s.basis.geruimd)} (${s.basis.geruimd_pct}%)`],
        ["Statusconflicten", fmt(s.basis.statusconflict)],
        ["Gemiddelde oppervlakte", `${fmt(s.basis.gemiddelde_m2)} m²`],
        ["Mediaan oppervlakte", `${fmt(s.basis.mediaan_m2)} m²`],
        ["Grootste begraafplaats", `${s.basis.grootste.naam}, ${plaatsNaam(s.basis.grootste.plaats)} (${fmt(s.basis.grootste.m2)} m² / ${s.basis.grootste.ha} ha)`],
        ["Kleinste begraafplaats", `${s.basis.kleinste.naam}, ${plaatsNaam(s.basis.kleinste.plaats)} (${fmt(s.basis.kleinste.m2)} m²)`],
      ]),
    ]
  );

  // --- Per plaats / per gemeente (zelfde tabelvorm, dus 1 helper -- zie
  // scripts/compute_statistics.py voor waarom er nu 2 groeperingen zijn:
  // de bron heeft alleen "plaats", "gemeente" komt uit een aparte spatial
  // join tegen echte PDOK-gemeentegrenzen) ---
  function groupNodes(group, label) {
    const key = label === "Plaats" ? "plaats" : "gemeente";
    const naam = (v) => v || "(onbekend)";
    const nodes = [
      el("h3", { text: "Meeste begraafplaatsen" }),
      table(
        [label, "Aantal", "Waarvan geruimd", "Totale oppervlakte"],
        group.meeste_begraafplaatsen.map((r) => [naam(r[key]), fmt(r.aantal), fmt(r.geruimd), `${fmt(r.totaal_m2)} m²`])
      ),
      el("h3", { text: "Meeste geruimde begraafplaatsen" }),
      table(
        [label, "Geruimd", `Totaal in ${label.toLowerCase()}`],
        group.meeste_geruimd.map((r) => [naam(r[key]), fmt(r.geruimd), fmt(r.aantal)])
      ),
      el("h3", { text: "Grootste totale oppervlakte" }),
      table(
        [label, "Aantal", "Totale oppervlakte"],
        group.grootste_totale_oppervlakte.map((r) => [naam(r[key]), fmt(r.aantal), `${fmt(r.totaal_m2)} m²`])
      ),
    ];
    if (group.volledig_geruimd.length) {
      nodes.push(
        el("h3", { text: `${label === "Plaats" ? "Plaatsen" : "Gemeenten"} volledig geruimd (2+ begraafplaatsen)` }),
        table(
          [label, "Aantal begraafplaatsen"],
          group.volledig_geruimd.map((r) => [naam(r[key]), fmt(r.aantal)])
        )
      );
    } else {
      nodes.push(
        el("p", { class: "hint", text: `Geen enkele ${label.toLowerCase()} met 2 of meer begraafplaatsen heeft ze allemaal geruimd.` })
      );
    }
    return nodes;
  }
  renderSection(document.getElementById("stats-per-plaats"), "Per plaats", "\"Plaats\" is dorp/stad, zoals in de bron -- zie hiernaast voor de gemeente-indeling.", groupNodes(s.per_plaats, "Plaats"));
  renderSection(
    document.getElementById("stats-per-gemeente"),
    "Per gemeente",
    "Echte gemeentegrenzen (PDOK bestuurlijkegebieden), niet in de bron zelf -- via een spatial join toegevoegd.",
    groupNodes(s.per_gemeente, "Gemeente")
  );

  // --- Kroonjuwelen cultureel erfgoed (CHS Provincie Zuid-Holland) ---
  renderSection(
    document.getElementById("stats-kroonjuwelen"),
    "Kroonjuwelen cultureel erfgoed (provincie)",
    "Twaalf gebieden die de provincie Zuid-Holland in haar Cultuurhistorische Hoofdstructuur als topgebied aanwijst. Geteld is feitelijke overlap van het terrein met het gebied.",
    [
      kv([["Begraafplaatsen in een kroonjuweel", `${fmt(s.kroonjuwelen.totaal)} (${s.kroonjuwelen.pct}%)`]]),
      table(
        ["Nr.", "Kroonjuweel", "Aantal", "Begraafplaatsen"],
        s.kroonjuwelen.gebieden.map((g) => [
          g.nummer,
          g.naam,
          fmt(g.begraafplaatsen.length),
          g.begraafplaatsen
            .map((b) => `${b.naam}, ${plaatsNaam(b.plaats)}${b.deels ? ` (deels, ${Math.round(b.aandeel_binnen * 100)}%)` : ""}`)
            .join("; "),
        ])
      ),
    ]
  );

  // --- Oude stads- en dorpskernen, werelderfgoed, overstroomd gebied 1953
  // (gebiedslagen van de provincie, 2026-12-21) ---
  const lijstje = (items) =>
    items.map((b) => `${b.naam}, ${plaatsNaam(b.plaats)}${b.deels ? ` (deels, ${Math.round(b.aandeel_binnen * 100)}%)` : ""}`).join("; ");
  const ok = s.oude_kernen;
  renderSection(
    document.getElementById("stats-oude-kernen"),
    "Oude stads- en dorpskernen (provincie)",
    "De 161 oude stads- en dorpskernen uit de Cultuurhistorische Hoofdstructuur van de provincie. Geteld is feitelijke overlap van het terrein met een kern; bij de verdwenen begraafplaatsen of het punt in een kern ligt.",
    [
      kv([
        ["Begraafplaatsen in een oude kern", `${fmt(ok.totaal)} (${ok.pct}%)`],
        ["Waarvan geheel / deels in de kern", `${fmt(ok.geheel)} / ${fmt(ok.deels)}`],
        ["Waarvan geruimd / niet-geruimd", `${fmt(ok.geruimd)} / ${fmt(ok.niet_geruimd)}`],
        ["Verdwenen begraafplaatsen in een oude kern", `${fmt(ok.verdwenen_in_kern)} van ${fmt(ok.verdwenen_totaal)}`],
      ]),
      el("h3", { text: "Begraafplaatsen in een oude kern, per denominatie" }),
      table(["Denominatie", "Aantal"], ok.per_denominatie.map((r) => [r.denominatie, fmt(r.aantal)])),
    ]
  );
  const we = s.werelderfgoed;
  renderSection(
    document.getElementById("stats-werelderfgoed"),
    "Werelderfgoed (UNESCO)",
    "Een werelderfgoed heeft een kerngebied en vaak een bufferzone eromheen. De meeste begraafplaatsen hieronder liggen in een bufferzone, niet in het werelderfgoed zelf.",
    [
      kv([
        ["Begraafplaatsen in werelderfgoed of bufferzone", fmt(we.totaal)],
        ["Waarvan in het werelderfgoed zelf", fmt(we.in_property)],
        ["Waarvan alleen in een bufferzone", fmt(we.alleen_bufferzone)],
      ]),
      table(
        ["Werelderfgoed", "Zone", "Aantal", "Begraafplaatsen", "Verdwenen begraafplaatsen"],
        we.gebieden.map((g) => [
          g.naam,
          g.zone === "property" ? "werelderfgoed zelf" : "bufferzone",
          fmt(g.begraafplaatsen.length),
          lijstje(g.begraafplaatsen),
          lijstje(g.verdwenen),
        ])
      ),
    ]
  );
  const ws = s.watersnood_1953;
  renderSection(
    document.getElementById("stats-watersnood-1953"),
    "Overstroomd gebied watersnoodramp 1953",
    `De laag van de provincie dekt alleen ${ws.dekking}. Over andere gebieden in Zuid-Holland die in 1953 onder water stonden zegt deze telling niets. Het gebied is in de bron grof ingetekend (rechte lijnen): voor een begraafplaats vlak bij de rand is de uitkomst een aanwijzing, geen vaststelling.`,
    [
      kv([
        [`Begraafplaatsen op ${ws.dekking}`, fmt(ws.op_eiland)],
        ["Waarvan in het overstroomde gebied", fmt(ws.overstroomd)],
        ["Waarvan maar deels", ws.deels.length ? lijstje(ws.deels.map((d) => ({ ...d, deels: true }))) : "geen"],
        ["Niet in het overstroomde gebied", lijstje(ws.niet_overstroomd)],
        ["Verdwenen begraafplaatsen in het overstroomde gebied", ws.verdwenen.length ? lijstje(ws.verdwenen) : "geen"],
      ]),
    ]
  );

  // --- Beschermd gezicht ---
  renderSection(
    document.getElementById("stats-gezicht"),
    "Beschermde stads- en dorpsgezichten",
    null,
    [
      kv([
        ["Begraafplaatsen binnen/overlappend een beschermd gezicht", `${fmt(s.beschermd_gezicht.totaal)} (${s.beschermd_gezicht.pct}%)`],
      ]),
      el("h3", { text: "Meeste begraafplaatsen in een beschermd gezicht (per plaats)" }),
      table(
        ["Plaats", "Aantal"],
        s.beschermd_gezicht.top_plaatsen.map((r) => [plaatsNaam(r.plaats), fmt(r.aantal)])
      ),
      el("h3", { text: "Meeste begraafplaatsen in een beschermd gezicht (per gemeente)" }),
      table(
        ["Gemeente", "Aantal"],
        s.beschermd_gezicht.top_gemeenten.map((r) => [plaatsNaam(r.gemeente), fmt(r.aantal)])
      ),
    ]
  );

  // --- Rijksmonumenten nabij ---
  renderSection(
    document.getElementById("stats-rijksmonumenten"),
    "Rijksmonumenten in de buurt",
    "Relaties tot 250m worden bewaard (zie de schuifregelaar op de kaart); hieronder steeds binnen 100m tenzij anders vermeld.",
    [
      kv([
        ["Gemiddeld aantal rijksmonumenten binnen 100m", s.rijksmonumenten.gemiddeld_binnen_100m],
        ["Begraafplaatsen zonder rijksmonument binnen 250m", fmt(s.rijksmonumenten.zonder_rijksmonument_binnen_250m)],
      ]),
      el("h3", { text: "Meeste rijksmonumenten binnen 100m" }),
      table(
        ["Begraafplaats", "Plaats", "Aantal binnen 100m"],
        s.rijksmonumenten.meeste_binnen_100m.map((r) => [r.naam, plaatsNaam(r.plaats), fmt(r.aantal_100m)])
      ),
      el("h3", { text: "Meest voorkomende functie van rijksmonumenten binnen 100m" }),
      table(
        ["Oorspronkelijke functie", "Aantal"],
        s.rijksmonumenten.top_functies_nabij_100m.map((r) => [r.functie, fmt(r.aantal)])
      ),
      el("h3", { text: "Alle rijksmonumenten naar aard (ceo:monumentAard)" }),
      el("p", { class: "hint", text: "Los van nabijheid tot een begraafplaats -- de volledige verdeling in de bbox. Op de kaart apart aan/uit te zetten." }),
      table(
        ["Aard", "Aantal"],
        s.rijksmonumenten.aantal_naar_aard.map((r) => [r.aard, fmt(r.aantal)])
      ),
    ]
  );

  // --- Begraafplaats is zelf rijksmonument ---
  renderSection(
    document.getElementById("stats-zelf-rijksmonument"),
    "Begraafplaatsen die zelf een rijksmonument zijn",
    "Op het terrein of grenzend eraan staat een rijksmonument met een begraafplaats-gerelateerde functie (begraafplaats zelf, hek, aula, ...). Dit komt uit de RCE-gegevens en telt alleen monumenten met zo'n functie die op of aan het terrein liggen. Begraafplaatsen die alleen via een ander onderdeel beschermd zijn (kapel, poortgebouw, baarhuisje, grafkelder, ...), of waarvan het monument net buiten de terreingrens ligt, staan hier niet bij: zie de telling volgens de Excel hieronder.",
    [
      kv([["Aantal", fmt(s.begraafplaats_als_rijksmonument.aantal)]]),
      table(
        ["Begraafplaats", "Plaats", "Rijksmonument-functie"],
        s.begraafplaats_als_rijksmonument.lijst.map((r) => [r.naam, plaatsNaam(r.plaats), r.functie])
      ),
    ]
  );

  // --- Beschermd volgens de Excel van de domeinexpert ---
  // Wens van de domeinexpert (2026-10-19): ook begraafplaatsen die alleen een
  // beschermd onderdeel bevatten. Kolom "Beschermd deel" is ongewijzigd uit de
  // Excel overgenomen -- zie beschermd_volgens_excel() in compute_statistics.py.
  const excel = s.beschermd_volgens_excel;
  if (excel) {
    renderSection(
      document.getElementById("stats-excel-rijksmonument"),
      "Rijksmonument of beschermd onderdeel volgens de Excel",
      "In de Excel van de domeinexpert staat per begraafplaats of die rijksmonument is (kolom Rijksmonument) en wat er precies beschermd is (kolom Beschermd deel, ongewijzigd overgenomen). Dat zijn er meer dan hierboven, omdat daar alleen een monument met een begraafplaats-functie meetelt dat op of aan het terrein ligt. Het nummer in de Excel is soms een complexnummer: dan staan de onderdelen uit de RCE-gegevens erbij en hoeveel daarvan op of aan het terrein liggen. Rijksmonumenten staan in de RCE vaak op een adres in plaats van op de begraafplaats zelf, dus de afstand tot het terrein kan afwijken van de werkelijkheid.",
      [
        kv([
          ["Aantal", fmt(excel.aantal)],
          ["Waarvan complexen", `${fmt(excel.aantal_complexen)} (met samen ${fmt(excel.onderdelen_in_complexen)} onderdelen)`],
          ["Van totaal in de Excel", fmt(excel.totaal_begraafplaatsen_in_excel)],
          ["Gemeentelijk monument (Excel)", fmt(excel.gemeentelijk_monument_aantal)],
        ]),
        table(
          ["Begraafplaats", "Plaats", "Nr.", "Soort", "Beschermd deel (volgens de Excel)", "Op of aan het terrein"],
          excel.lijst.map((r) => [
            r.naam,
            plaatsNaam(r.plaats),
            r.rmonr || "",
            r.soort === "complex" ? `Complex: ${r.complex_naam || "naamloos"}, ${r.onderdelen_aantal} onderdelen` : "Rijksmonument",
            r.beschermd_deel || "(niet ingevuld)",
            r.soort === "complex"
              ? `${r.onderdelen_op_terrein} van ${r.onderdelen_aantal} onderdelen (${r.onderdelen_binnen_50m} binnen 50 m)`
              : r.dichtstbij_m === null
              ? "geen monument binnen 250 m"
              : r.dichtstbij_m === 0
              ? "ja"
              : `nee, ${String(r.dichtstbij_m).replace(".", ",")} m ernaast`,
          ])
        ),
      ]
    );
  }

  // --- Molen ---
  // Molen/kasteel/kerk delen dezelfde vorm (aantal_in_categorie, binnen
  // 25/50/100m, dichtstbij-lijst, verste) -- zie nabijheid_tot_categorie()
  // in scripts/compute_statistics.py.
  function proximitySection(containerId, title, category, noteExtra, dichtstbijLabel) {
    if (!category) return;
    renderSection(
      document.getElementById(containerId),
      title,
      `${fmt(category.aantal_in_categorie)} rijksmonumenten in de bbox ${noteExtra}.`,
      [
        kv([
          ["Binnen 25m", fmt(category.binnen["25"])],
          ["Binnen 50m", fmt(category.binnen["50"])],
          ["Binnen 100m", fmt(category.binnen["100"])],
          ["Verste begraafplaats", `${category.verste.naam}, ${plaatsNaam(category.verste.plaats)} (${fmt(category.verste.distance_m)} m)`],
        ]),
        el("h3", { text: dichtstbijLabel }),
        table(
          ["Begraafplaats", "Plaats", "Afstand"],
          category.dichtstbij.map((r) => [r.naam, plaatsNaam(r.plaats), `${fmt(r.distance_m)} m`])
        ),
      ]
    );
  }
  proximitySection("stats-molen", "Nabijheid tot een molen", s.molen, "zijn een molen (molenaarswoningen niet meegeteld)", "Dichtstbij een molen");
  proximitySection("stats-kasteel", "Nabijheid tot een kasteel of buitenplaats", s.kasteel, "zijn een kasteel/buitenplaats", "Dichtstbij een kasteel/buitenplaats");
  proximitySection("stats-kerk", "Nabijheid tot een kerk", s.kerk, "zijn een kerk", "Dichtstbij een kerk");

  // --- Archeologie ---
  renderSection(
    document.getElementById("stats-archeologie"),
    "Archeologische rijksmonumenten",
    null,
    [
      kv([["Begraafplaatsen die een archeologisch rijksmonument overlappen", fmt(s.archeologie.overlapt_aantal)]]),
      el("h3", { text: "Dichtstbij een archeologisch rijksmonument (zonder overlap)" }),
      table(
        ["Begraafplaats", "Plaats", "Afstand"],
        s.archeologie.dichtstbij.map((r) => [r.naam, plaatsNaam(r.plaats), `${fmt(r.distance_m)} m`])
      ),
    ]
  );

  // --- Ingangen ---
  renderSection(
    document.getElementById("stats-ingangen"),
    "Ingangen",
    null,
    [
      kv([
        ["Gedeelde ingang (begraafplaatsen)", fmt(s.ingangen.gedeeld_aantal)],
        ["Gemiddelde afstand ingang tot terrein", `${fmt(s.ingangen.gemiddelde_afstand_m)} m`],
        ["Verste ingang van het eigen terrein", `${s.ingangen.verste.naam}, ${plaatsNaam(s.ingangen.verste.plaats)} (${fmt(s.ingangen.verste.afstand_m)} m)`],
      ]),
    ]
  );

  // --- Datering (eigen laag, zie methode.html) ---
  if (s.datering) {
    const bekend = s.datering.aantal_met_jaartal + s.datering.aantal_met_alleen_periode;
    renderSection(
      document.getElementById("stats-datering"),
      "Datering",
      `Jaartal/periode uit een aparte bron van de domeinexpert, gekoppeld aan de hoofddataset op het dichtstbijzijnde adres (zie methode.html) -- ook zichtbaar in het begraafplaats-popup en als filter op de kaart. ${fmt(bekend)} van de ${fmt(s.datering.aantal)} begraafplaatsen hebben een jaartal of periode bekend.`,
      [
        histogramBars(s.datering.histogram),
        el("h3", { text: "Oudste bekende jaartallen" }),
        table(
          ["Naam", "Plaats", "Jaartal"],
          s.datering.oudste.map((p) => [p.naam, plaatsNaam(p.plaats), p.circa ? `circa ${p.jaartal}` : String(p.jaartal)])
        ),
      ]
    );
  }

  statusEl.textContent = "";
}

main().catch((err) => {
  console.error(err);
  statusEl.textContent = `Fout bij laden: ${err.message}`;
  statusEl.style.color = "#e03131";
});

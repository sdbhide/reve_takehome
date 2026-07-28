# Operational MSA Generation

Take-home project for Revelio Labs. Two phases: the data cleaning described in
[`MSA_Data_Cleaning_Roadmap.md`](MSA_Data_Cleaning_Roadmap.md), then the
metropolitan-area model described in
[`MSA_Modelling_Blueprint.md`](MSA_Modelling_Blueprint.md).

```
data/raw/RevelioLabs_LocationSample_Nov22.csv     25,410 source records
                    │
                    │  run_cleaning.py     Roadmap stages 0-9
                    ▼
data/processed/msa_model_nodes.csv                25,385 settlement nodes
                    │
                    │  run_modelling.py    Blueprint stages 2-7
                    ▼
data/output/msa_assignments.csv                   25,410 rows, 7 columns
```

**The deliverable is [`data/output/msa_assignments.csv`](data/output/msa_assignments.csv)**
— one row for every record in the supplied file, with the required columns:
`City`, `State`, `Latitude`, `Longitude`, `Population`, `Traditional MSA`,
`Your MSA`.

---

## Quick start

```bash
pip install -r requirements.txt

python run_cleaning.py                  # cleaned dataset + governance reports
python run_modelling.py                 # generates the metros, writes the CSV
python -m pytest tests -q               # 66 behavioural tests

python run_cleaning.py --all-variants   # the five cleaning sensitivity sets
python run_modelling.py --tune          # parameter sweep + selection report
```

About ten seconds per phase on the supplied sample. Only `pandas` and `numpy`
are required — the spatial index, entity resolution and clustering metrics are
implemented in-repo.

---

## The result

| | |
|---|---:|
| Metros generated | 2,420 |
| ...of them polycentric | 452 |
| ...of them spanning a national border | 90 |
| US metros | 214 |
| Settlements placed in a metro | 19,524 (76.9%) |
| Settlements left non-metro | 5,861 |
| Share of world population in a metro | 95.2% |
| Longest spoke-to-core distance | 105 km |

Against the higher-confidence US benchmark the cleaning phase produced
(6,025 records):

| Measure | Value |
|---|---:|
| Metro / non-metro agreement | 85.1% |
| ...recall of traditional metro records | 0.843 |
| ...recall of traditional non-metro records | 0.876 |
| Pairwise F1 (clustering) | 0.845 |
| Adjusted Rand index | 0.840 |
| Official MSAs reproduced as a single cluster | 237 of 289 |

Sample of the delivered file:

| City | State | Population | Traditional MSA | Your MSA |
|---|---|---:|---|---|
| Mahopac | New York | 8,369 | New York-Northern New Jersey-Long Island NY-NJ-PA MSA | New York City MSA |
| Gibbsboro | New Jersey | 2,244 | Philadelphia-Camden-Wilmington PA-NJ-DE-MD MSA | Philadelphia MSA |
| New Martinsville | West Virginia | 5,218 | WV NONMETROPOLITAN AREA | Non-Metro: New Martinsville |
| Jacksonville | Oregon | 2,883 | Jacksonville FL MSA | Medford-Ashland MSA |

That last row is the model disagreeing with the benchmark and being right: the
supplied label matched an Oregon town to a Florida metro by name, which is one
of the 915 label errors the cleaning phase flagged.

---

## The handoff to modelling

`data/processed/msa_model_nodes.csv` is the input for the modelling phase.
`src/msa_cleaning/model_input.py` is the contract around it:

```python
from msa_cleaning.model_input import (
    load_model_nodes, anchor_candidates, local_mass_nodes,
    assignable_nodes, label_candidates, validation_subset, model_features,
)

nodes    = load_model_nodes()          # dtypes guaranteed, names not mangled
anchors  = anchor_candidates(nodes)    # Blueprint Stage 2 — candidate cores
mass     = local_mass_nodes(nodes)     # Blueprint Stage 2 — LocalMass_i
spokes   = assignable_nodes(nodes)     # Blueprint Stage 4 — core attraction
labels   = label_candidates(nodes)     # Blueprint Stage 6 — metro naming
bench    = validation_subset(nodes)    # Blueprint Stage 7 — US benchmarking
features = model_features(nodes)       # the only permitted input columns
```

| Blueprint stage | What it asks the cleaning phase for | Column | Nodes |
|---|---|---|---:|
| 2. Candidate cores | Which settlements may anchor a metro | `Eligible_For_Anchor_Detection` | 23,912 |
| 2. Local population mass | Whose population may be summed | `Eligible_For_Local_Mass` | 23,913 |
| 2. Country-relative context | Where percentiles are statistically supported | `Country_Relative_Statistics_Eligible` | 56 countries |
| 4. Spoke assignment | Which nodes get placed geographically | `Eligible_For_Metro_Assignment` | 25,385 |
| 6. Label generation | Whose name may appear in a metro label | `Eligible_For_Metro_Label` | 23,911 |
| 7. Validation | Which US rows are higher-confidence benchmarks | `Eligible_For_Validation` | 6,025 |

Two columns say *why* a node may or may not carry mass, so the modelling phase
can reason about it rather than trusting a bare boolean:
`Population_Overlap_Status` (`Independent_Populations`, `Duplicate_Population`,
`Nested_Population`, `Unresolved_Overlap`, `Not_Applicable`) and
`Administrative_Unit_Class` (`Not_Administrative`,
`Pure_Administrative_Region_Total`, `Metro_Relevant_City_Region`,
`Unresolved_Geographic_Unit`).

**Traditional MSA is quarantined.** It travels through the pipeline in three
clearly named validation-only columns and is excluded from
`MODEL_FEATURE_COLUMNS`; a blocking acceptance gate (`QA-MSA-01`) asserts that
no feature column derives from it. No cleaning rule in Stages 1–5 reads it. The
benchmark subset it produces is *higher confidence*, not ground truth: the
state-code screen cannot detect a wrong match inside the correct state.

**One node per settlement, one destination per source record.** The model-node
table holds only primary nodes. Aliases, blocked records and unusable geography
leave through `source_to_node_crosswalk.csv`, so the modelling phase can still
emit a row for all 25,410 source records:

```python
from msa_cleaning.model_input import expand_to_source_records, load_crosswalk
final = expand_to_source_records(clustered_nodes, load_crosswalk())
```

---

## What the cleaning actually found

The roadmap's five modelling-critical questions, answered against this file:

**Is the population safe to use as mass?** 1,351 records report a population of
zero. They are treated as *unknown*, not as empty settlements: excluded from
anchor detection and local mass, still assignable to a metro, never imputed.

**Is a record a settlement at all?** 25 records describe an administrative area
rather than a settlement, and "looks administrative" is deliberately not one
category:

| Class | Records | Treatment |
|---|---:|---|
| `Pure_Administrative_Region_Total` | 19 | No anchor, no mass, retained in output |
| `Metro_Relevant_City_Region` | 2 | Anchors and carries mass, with a boundary warning |
| `Unresolved_Geographic_Unit` | 4 | Held back in baseline, admitted by the inclusive variant |

`sao paulo` at (−22, −49) with 41.2 M people is the state, 450 km from the city,
so it anchors nothing — without that, the model grows a 41-million-person
"metro" in farmland. But `hanoi` at (21.0, 105.75) is a rounded form of the real
city centre and the only record representing Vietnam's principal metro, so it
*keeps* its anchor and its mass. A broad municipal boundary is not by itself a
reason to delete a capital city from the model. Naming patterns and rounded
coordinates raise candidates; the class is settled by the declared registry in
`reference.py` and by the settlement structure around the coordinate — which is
what returned `santo domingo oeste`, embedded in 5.9 M of neighbouring
population, to being an ordinary municipality.

**Is the record where it claims to be?** 24 coordinates look like regional
centroids. Undeclared ones are barred from anchoring; a five-decimal coordinate
that merely lands near a round number is *not* flagged — that test alone would
have disqualified Surabaya, Tijuana and Jiaxing.

**Is it distinct from other records?** Identity and population overlap are
answered separately, because they are different questions. 25 records were
merged as aliases of an existing settlement, including `i stanbul`/`istanbul`
(14.2 M — a broken transliteration), `the bronx`/`bronx`, `gießen`/`giessen`,
and `morelia` filed under both `michoacan` and `michoacan de ocampo`.

Where two same-named records could not be merged, the deciding question is
whether their two region labels cover the same ground:

- `kansas city` MO and `kansas city` KS sit in regions whose centres are 369 km
  apart. Two jurisdictions, two real populations, **both counted** — this is the
  polycentric structure the model exists to find. Same for `bristol` VA/TN.
- `santiago` appears twice 1.9 km apart under two spellings of *one* region
  (7.0 M and 4.8 M). Same ground, so one authoritative population is kept.

117 records lose mass eligibility on that basis or through declared containment
(London's boroughs sit inside London's own 9.0 M; Shanghai's Pudong sits inside
Shanghai). Containment always follows the declared direction in the registry,
never population size — a district often reports a larger number than its parent
when the two figures come from different boundary definitions.

**How far can the benchmark be trusted?** 86 non-US records carry US MSA labels
(`rialto`, Ireland → *Riverside–San Bernardino–Ontario CA MSA*) and 915 US
records carry a label whose state codes exclude their own state (`manhattan`,
New York → *Manhattan KS MSA*). Excluding them leaves 6,025 rows — labelled
*higher confidence*, not trusted: the screen is one-sided and cannot catch a
wrong match inside the correct state.

Two smaller findings worth the space: four countries appear under two spellings
(`czech republic`/`czechia`, `macedonia`/`north macedonia`,
`swaziland`/`eswatini`, `congo`/`republic of the congo`) and would otherwise
have produced two national baselines each; and a record whose city is literally
named `none` turned out to be the comune of None in Piedmont, so a
placeholder-looking name is flagged and barred from naming a metro rather than
being discarded.

---

## How the model works

Each stage is one module under `src/msa_modelling/stages/`, mapped onto the
blueprint.

**Stage 2 — candidate cores.** For every settlement, the population within 15,
30 and 50 miles plus a distance-decayed total, `Σ pop_j · e^(−d/25km)`. Local
mass is *not* restricted by country: the objective is a border-agnostic model,
so a town across a national border still contributes.

A core must clear an absolute floor — 50,000 of its own people, or 250,000
within 15 miles — and then score above the anchor threshold. The catchment band
is deliberately tight: measured over 50 miles, *any* village near a city clears
250,000, and an early version made 21,166 of 25,385 settlements metropolitan
anchors.

Regional prominence enters as a **discount, not a bonus**. Prominence is a
city's population as a share of its strongest neighbour's, so an isolated hamlet
scores 1.0 — in nobody's shadow — and an additive term would hand it the same
credit as Tokyo. As a multiplier it leaves size to carry the score and only
demotes cities standing next to something much larger, which is what the
blueprint asks for.

**Stage 3 — polycentric hubs.** Cores merge when they are within 15 miles, or
within 35 miles *with* built-up area continuing between them. Merging is
transitive, so proximity alone chains a dense corridor into one hub: an early
run produced a "Cologne-Koln-Amsterdam MSA" of 44 cores spanning three
countries. A hub is now capped at 50 miles core-to-core, which keeps
Dallas–Fort Worth (67 km) and San Jose–San Francisco–Oakland (67 km) whole while
refusing the Rhine–Randstad chain.

**Stages 4 and 5 — assignment, or non-metro.** Each city joins the hub with the
greatest `CoreMass / Distance²` within 65 miles, provided the pull clears a
minimum. The spoke's own population is deliberately absent from that expression:
it is constant across every candidate hub so it cannot change the winner, and
including it would score every unknown-population settlement at zero — the
1,478 records the cleaning phase kept precisely so they could still be placed.
Confidence combines the strength of the pull, the margin over the runner-up, and
proximity.

**Stage 6 — labels.** The leading one to three cities of a cluster, by
population, joined with hyphens and suffixed "MSA"; only cities the cleaning
phase marked `Eligible_For_Metro_Label` may appear. Two candidates within 8 km
are one place under two names — Cologne and Köln, St Paul and Saint Paul — and
only the larger is named. Where two clusters would still collide, the leading
city's region disambiguates, so every label in the delivered file identifies
exactly one cluster.

**Stage 7 — evaluation.** Structural metrics apply to all 215 countries and need
no benchmark. Benchmark agreement is measured only on the US higher-confidence
subset, and as a *clustering* comparison rather than a string match: generated
labels are new strings, so what is compared is whether the two schemes agree, for
each pair of benchmark cities, on belonging together.

### Tuning, and one metric that lies

`python run_modelling.py --tune` sweeps the maximum assignment distance against
the minimum attraction and ranks runs by the **mean of the two benchmark
recalls** — not by pairwise F1.

F1 is computed only over records that *both* schemes call metropolitan, so it
improves as the model gives up on assigning cities at all. The sweep's highest
F1 (0.968) comes from a configuration that leaves 62% of the world non-metro and
agrees with the benchmark on barely half of all records. Balanced recall cannot
be gamed that way, because shrinking the metro side costs metro recall directly.
The chosen operating point — 65 miles, attraction 150 — scores 0.859 balanced
recall with F1 0.845.

The benchmark itself is *higher confidence, not ground truth*. It cannot detect
a wrong MSA match inside the correct state, so disagreement is a prompt to look
at a case, not proof the model is wrong.

### Known limitations

1. **Coverage bounds the labels.** Paris, France is not in the supplied sample,
   so the Île-de-France cluster is named after the largest French city that is
   (`Cergy Pontoise-Saint Quentin en Yvelines-Boulogne Billancourt MSA`). The
   labels describe the sample, not the world.
2. **Some official MSAs are split or absorbed.** Riverside–San Bernardino–
   Ontario becomes five clusters — that official area extends far into the
   desert — and Allentown is absorbed into Philadelphia at 80 km. Both are
   visible in `data/reports/modelling_per_traditional_msa.csv`.
3. **Dense corridors are a judgement call.** Manchester, Liverpool and Leeds end
   up in one hub. There is no benchmark outside the US to adjudicate that, and
   the hub-span cap is the lever if a reviewer disagrees.
4. **The model inherits the cleaning phase's open items**, including 1,413
   records still marked `Pending_Review`.

---

## Repository layout

```
run_cleaning.py                    phase 1 entry point
run_modelling.py                   phase 2 entry point
examples/modelling_entrypoint.py   the handoff contract, demonstrated

src/msa_cleaning/
    config.py         every threshold and the sensitivity variants
    reference.py      declared reference data (country aliases, US state codes,
                      parent/child settlements, administrative overrides)
    registry.py       cleaning-rule registry, severities, decision log
    normalize.py      raw / display / match / core / compact string forms
    geo.py            Haversine + a grid spatial index (no scipy needed)
    stages/           one module per roadmap stage, 0 through 9
    pipeline.py       orchestration
    model_input.py    the handoff API for the modelling phase

src/msa_modelling/
    config.py         every tunable parameter, in miles where the blueprint is
    spatial.py        vectorised neighbourhood sums and nearest-hub search
    stages/           one module per blueprint stage, 2 through 7
    pipeline.py       orchestration
    output.py         the delivered seven-column CSV

tests/                66 behavioural tests across both phases
data/raw/             the immutable source file
data/processed/       cleaned datasets
data/output/          the deliverable and the generated metro table
data/reports/         diagnostics, decision log, QA and modelling reports
```

| Blueprint stage | Module | Produces |
|---|---|---|
| 1 Clean and validate | *(phase 1)* | `msa_model_nodes.csv` |
| 2 Candidate cores | `stage2_cores.py` | Local mass, prominence, anchor score, `Is_Metro_Core` |
| 3 Merge related cores | `stage3_hubs.py` | Polycentric hubs, merge decisions with reasons |
| 4/5 Assign or leave non-metro | `stage4_assignment.py` | `Metro_ID`, classification, confidence |
| 6 Generate labels | `stage6_labels.py` | `Your MSA` labels, cluster summaries |
| 7 Evaluate | `stage7_evaluate.py` | Structural metrics, benchmark agreement |

Each stage module maps one-to-one onto a roadmap stage:

| Stage | Module | Produces |
|---|---|---|
| 0 Freeze and govern | `stage0_source.py` | Source IDs, SHA-256 fingerprint, data dictionary, rule registry |
| 1 Schema integrity | `stage1_schema.py` | Typed fields, missing/placeholder flags, completeness tables |
| 2 String standardisation | `stage2_strings.py` | Raw/display/match forms, canonical country map |
| 3 Population quality | `stage3_population.py` | Population statuses, extremes, administrative-unit taxonomy |
| 4 Coordinate validity | `stage4_coordinates.py` | Bounds, precision, duplicates, centroid suspicion |
| 5 Entity resolution | `stage5_entities.py` | Duplicate candidates, relationships, merges, population-overlap status |
| 6 Traditional MSA | `stage6_traditional_msa.py` | Normalised labels, validation confidence, US benchmark subset |
| 7 Country sample support | `stage7_country_coverage.py` | Sample-support tiers, country-relative statistics eligibility |
| 8 Model nodes | `stage8_model_nodes.py` | **`msa_model_nodes.csv`**, crosswalk, exception tables |
| 9 QA gates | `stage9_qa.py` | 25 acceptance checks with pass / pass-with-exceptions / fail, acceptance report |

All 15 cleaning deliverables listed in roadmap section 11 are written to
`data/processed/` and `data/reports/`.

---

## Cleaning principles as implemented

- **The raw file is immutable.** It is read as text, fingerprinted with SHA-256
  and never written back to. Every derived value is a new column beside the
  original.
- **Flag before deleting.** Nothing is deleted anywhere in the pipeline. Two
  records leave the node table (both blocked for an empty city) and stay in the
  exception layer; everything else is retained with eligibility flags.
- **Unknown stays unknown.** Zero, blank and non-numeric populations become
  `Population_Clean = NA` with an explicit status. No imputation, by design.
- **Retention is separate from eligibility.** Six independent eligibility flags
  mean a record can be assigned to a metro without being allowed to anchor one
  or to name it.
- **Merging is conservative, and identity ambiguity is not evidence of
  population overlap.** A merge requires an equivalent name, a compatible region
  and a consistent population within 25 km. Anything weaker is retained as two
  nodes — and those two nodes keep *both* populations unless the geography shows
  their region labels cover the same ground, or containment is declared. Two
  same-named cities in two jurisdictions are a polycentric metro, not a
  duplicate.
- **A declared direction beats an inferred one.** Parent/child containment comes
  from the registry in `reference.py`, never from which record reports more
  people. Administrative classifications for high-impact cases are declared with
  a written rationale that ships in the output.
- **A passing gate means the criterion was met.** Checks report `pass`,
  `pass with documented exceptions`, or `fail`, and every flagged record carries
  a `Review_Disposition` — `Auto_Resolved`, `Accepted_For_Baseline`,
  `Pending_Review` or `Not_Required`. A duplicate candidate labelled
  `Ambiguous_Relationship` is classified, not resolved, and the QA report says so.
- **Everything is auditable.** 61 registered rules with severities, a decision
  log recording every judgement call with its rationale and row count, and a
  `Cleaning_Action_Summary` on each record listing the rule IDs that touched it.
  21,031 of 25,385 nodes come out marked `clean`.

## Sensitivity sets

Roadmap section 10 asks for alternate model-input sets rather than forcing a
single answer where the data cannot support one. `--all-variants` produces them
from the same code path — only eligibility changes, never the standardized
values:

| Variant | Nodes | Anchor-eligible | Local-mass-eligible |
|---|---:|---:|---:|
| `baseline` | 25,385 | 23,912 | 23,913 |
| `strict_population` | 25,385 | 23,501 | 23,911 |
| `inclusive_population` | 25,385 | 25,363 | 24,035 |
| `conservative_entity` | 25,392 | 23,919 | 23,920 |
| `aggressive_entity` | 25,278 | 23,906 | 23,907 |
| `high_confidence_geography` | 25,385 | 23,501 | 23,913 |

A metro structure that changes materially across these is a signal that a
cleaning assumption needs review, not that the model needs more tuning.

## Open issues carried into modelling

Recorded in `data/reports/qa_acceptance_report.md` and the review queue rather
than silently resolved:

1. **1,413 records marked `Pending_Review`**, tiered by modelling impact:
   103 tier‑1 (high-population entity or geography risk), 915 tier‑2
   (Traditional MSA label implausible), 395 tier‑3. A further 2,518 are
   `Accepted_For_Baseline` — flagged and knowingly accepted under a documented
   default rather than a human decision.
2. **94 high-population duplicate candidates remain `Ambiguous_Relationship`.**
   They are classified, not resolved, and `QA-ENT-01` reports that as a
   documented exception rather than a clean pass.
3. **117 records with suppressed population mass** pending an entity decision,
   and **4 geographic units** that could be either a regional total or a
   city-region (Balıkesir, Aydın, Turkana, Sikkim). The baseline holds their
   population back; `--variant inclusive_population` admits it.
4. **159 of 215 countries** lack the 30 positive-population records needed for
   stable country-relative thresholds; the model should fall back to absolute
   thresholds there. That tier measures *sample support*, not coverage of a
   country's real settlement system, which would need an external denominator.
5. **No boundary validation.** The country-centroid screen is a weak
   plausibility check that skips dispersed territories entirely — zero flags
   would not mean country assignments are verified. Real containment tests need
   external geometry (Roadmap Priority 2).
6. **No population imputation**, deliberately (Roadmap Stage 3).

Any issue the modelling phase discovers should come back here as a rule in
`registry.py`, not as an ad-hoc fix in the model.

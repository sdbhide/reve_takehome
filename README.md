# MSA Generation — Data Cleaning Phase

Take-home project for Revelio Labs. This repository implements the data-cleaning
phase described in [`MSA_Data_Cleaning_Roadmap.md`](MSA_Data_Cleaning_Roadmap.md)
and produces the single input file that the modelling phase in
[`MSA_Modelling_Blueprint.md`](MSA_Modelling_Blueprint.md) consumes.

```
data/raw/RevelioLabs_LocationSample_Nov22.csv   →   data/processed/msa_model_nodes.csv
              25,410 source records                     25,385 settlement nodes
```

The cleaning phase is finished when the modelling phase can begin **without
making hidden data decisions**. Every node in the output carries its own
eligibility for each modelling function — anchor detection, local mass,
assignment, labelling, validation — so the model never has to re-decide what a
zero population or a duplicated city means.

---

## Quick start

```bash
pip install -r requirements.txt

python run_cleaning.py                  # writes the cleaned dataset + reports
python run_cleaning.py --all-variants   # plus the five sensitivity sets
python run_cleaning.py --strict         # non-zero exit on a blocking QA gate
python -m pytest tests -q               # 27 behavioural tests

python examples/modelling_entrypoint.py # how the modelling phase picks it up
```

Runs in about ten seconds on the supplied sample. Only `pandas` and `numpy` are
required — the spatial index and entity resolution are implemented in-repo.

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
spokes   = assignable_nodes(nodes)     # Blueprint Stage 4 — gravity assignment
labels   = label_candidates(nodes)     # Blueprint Stage 6 — metro naming
bench    = validation_subset(nodes)    # Blueprint Stage 7 — US benchmarking
features = model_features(nodes)       # the only permitted input columns
```

| Blueprint stage | What it asks the cleaning phase for | Column | Nodes |
|---|---|---|---:|
| 2. Candidate cores | Which settlements may anchor a metro | `Eligible_For_Anchor_Detection` | 23,935 |
| 2. Local population mass | Whose population may be summed | `Eligible_For_Local_Mass` | 23,935 |
| 2. Country-relative context | Where percentiles are statistically supported | `Country_Relative_Statistics_Eligible` | 56 countries |
| 4. Spoke assignment | Which nodes get placed geographically | `Eligible_For_Metro_Assignment` | 25,385 |
| 6. Label generation | Whose name may appear in a metro label | `Eligible_For_Metro_Label` | 23,934 |
| 7. Validation | Which US rows are trustworthy benchmarks | `Eligible_For_Validation` | 6,025 |

**Traditional MSA is quarantined.** It travels through the pipeline in three
clearly named validation-only columns and is excluded from
`MODEL_FEATURE_COLUMNS`; a blocking acceptance gate (`QA-MSA-01`) asserts that
no feature column derives from it. No cleaning rule in Stages 1–5 reads it.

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

**Is a record a settlement at all?** 26 records are administrative units wearing
a city's clothes — `sao paulo` at (−22, −49) with 41.2 M people, `estado de
mexico` with 16.6 M, `state of queensland`, `niger state`, `provinsi lampung`,
the province of `quebec`. They are detected from administrative naming, or from
a population above 250 k sitting within 0.005° of a 0.25° grid node while also
repeating its region name or carrying a rounded coordinate. They stay in the
dataset but may not contribute mass or anchor a metro. Without this, the model
would grow a 41-million-person "metro" in rural São Paulo state.

**Is the record where it claims to be?** 24 coordinates look like regional
centroids and are barred from anchoring. A five-decimal coordinate that merely
lands near a round number is *not* flagged — that test alone would have
disqualified Surabaya, Tijuana and Jiaxing.

**Is it distinct from other records?** 25 records were merged as aliases of an
existing settlement, including `i stanbul`/`istanbul` (14.2 M — a broken
transliteration), `the bronx`/`bronx`, `gießen`/`giessen`, and `morelia` filed
under both `michoacan` and `michoacan de ocampo`. A further 95 records keep
their identity but lose population-mass eligibility because their population is
already counted elsewhere: `santiago` appears twice 1.9 km apart under two
spellings of its region (7.0 M and 4.8 M), and London's boroughs sit inside
London's own 9.0 M.

**Is the benchmark trustworthy?** 86 non-US records carry US MSA labels
(`rialto`, Ireland → *Riverside–San Bernardino–Ontario CA MSA*) and 915 US
records carry a label whose state codes exclude their own state (`manhattan`,
New York → *Manhattan KS MSA*). All are excluded from benchmarking, leaving a
trusted subset of 6,025 rows.

Two smaller findings worth the space: four countries appear under two spellings
(`czech republic`/`czechia`, `macedonia`/`north macedonia`,
`swaziland`/`eswatini`, `congo`/`republic of the congo`) and would otherwise
have produced two national baselines each; and a record whose city is literally
named `none` turned out to be the comune of None in Piedmont, so a
placeholder-looking name is flagged and barred from naming a metro rather than
being discarded.

---

## Repository layout

```
run_cleaning.py                    CLI entry point
examples/modelling_entrypoint.py   how modelling consumes the output
src/msa_cleaning/
    config.py         every threshold and the sensitivity variants
    reference.py      declared reference data (country aliases, US state codes,
                      parent/child settlements, administrative name patterns)
    registry.py       cleaning-rule registry, severities, decision log
    normalize.py      raw / display / match / core / compact string forms
    geo.py            Haversine + a grid spatial index (no scipy needed)
    stages/           one module per roadmap stage, 0 through 9
    pipeline.py       orchestration
    model_input.py    the handoff API for the modelling phase
tests/                27 behavioural tests over a synthetic sample
data/raw/             the immutable source file
data/processed/       cleaned datasets
data/reports/         diagnostics, decision log, QA acceptance report
```

Each stage module maps one-to-one onto a roadmap stage:

| Stage | Module | Produces |
|---|---|---|
| 0 Freeze and govern | `stage0_source.py` | Source IDs, SHA-256 fingerprint, data dictionary, rule registry |
| 1 Schema integrity | `stage1_schema.py` | Typed fields, missing/placeholder flags, completeness tables |
| 2 String standardisation | `stage2_strings.py` | Raw/display/match forms, canonical country map |
| 3 Population quality | `stage3_population.py` | Population statuses, extremes, administrative totals |
| 4 Coordinate validity | `stage4_coordinates.py` | Bounds, precision, duplicates, centroid suspicion |
| 5 Entity resolution | `stage5_entities.py` | Duplicate candidates, relationships, merges, overlap risk |
| 6 Traditional MSA | `stage6_traditional_msa.py` | Normalised labels, validation trust, US benchmark subset |
| 7 Country coverage | `stage7_country_coverage.py` | Coverage tiers, country-relative statistics eligibility |
| 8 Model nodes | `stage8_model_nodes.py` | **`msa_model_nodes.csv`**, crosswalk, exception tables |
| 9 QA gates | `stage9_qa.py` | 21 acceptance checks, acceptance report |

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
- **Merging is conservative; mass suppression is not.** A merge requires an
  equivalent name, a compatible region and a consistent population within
  25 km. Anything weaker is retained as two nodes, but only the authoritative
  record contributes population — the roadmap's population-aggregation policy.
  The cost is symmetric and known: two genuinely distinct same-named neighbours
  (Bristol VA / Bristol TN, 0.15 km apart) have the smaller population
  suppressed. Both records stay in the dataset and are queued for review.
- **Everything is auditable.** 60 registered rules with severities, a decision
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
| `baseline` | 25,385 | 23,935 | 23,935 |
| `strict_population` | 25,385 | 23,527 | 23,935 |
| `inclusive_population` | 25,385 | 25,361 | 24,035 |
| `conservative_entity` | 25,392 | 23,942 | 23,942 |
| `aggressive_entity` | 25,267 | 23,893 | 23,893 |
| `high_confidence_geography` | 25,385 | 23,527 | 23,935 |

A metro structure that changes materially across these is a signal that a
cleaning assumption needs review, not that the model needs more tuning.

## Open issues carried into modelling

Recorded in `data/reports/qa_acceptance_report.md` and the review queue rather
than silently resolved:

1. **1,452 records queued for manual review**, tiered by modelling impact:
   106 tier‑1 (high-population entity or geography risk), 915 tier‑2
   (Traditional MSA label implausible), 431 tier‑3.
2. **95 records with suppressed population mass** pending an entity decision —
   mostly same-name overlaps with inconsistent region spellings.
3. **159 of 215 countries** lack the 30 positive-population records needed for
   stable country-relative thresholds; the model should fall back to absolute
   thresholds there.
4. **No boundary validation.** Country and region containment need external
   geometry and are deferred to a sourced enrichment layer (Roadmap Priority 2).
5. **No population imputation**, deliberately (Roadmap Stage 3).

Any issue the modelling phase discovers should come back here as a rule in
`registry.py`, not as an ad-hoc fix in the model.

# MSA Cleaning - Acceptance Report

- Variant: `baseline`
- Source records: 25,410
- Model nodes: 25,385
- Acceptance checks passed: 25/25 (4 with documented exceptions)
- Blocking failures: 0
- Records still awaiting human review: 1,420

> These gates test the implemented structural and policy criteria. They do not certify that the open semantic questions below have been answered, so this output is an exploratory modelling baseline rather than an approved final model input.

## Eligibility

| Modelling function | Nodes |
|---|---:|
| Eligible For Anchor Detection | 23,906 |
| Eligible For Local Mass | 23,907 |
| Eligible For Metro Assignment | 25,385 |
| Eligible For Metro Label | 23,905 |
| Eligible For Validation | 6,025 |

## Record destinations

| Destination | Records |
|---|---:|
| Model_Node | 25,385 |
| Alias_Mapped_To_Primary_Node | 25 |

## Checks

| Check | Group | Result | Severity | Detail |
|---|---|---|---|---|
| QA-STRUCT-01 Every source record has a documented destination. | structural | PASS | blocking | 25410 of 25410 records routed. |
| QA-STRUCT-02 Model node identifiers are unique and complete. | structural | PASS | blocking | 25385 node ids. |
| QA-STRUCT-03 Model node table exposes every required field. | structural | PASS | blocking | all present. |
| QA-STRUCT-04 No undocumented column enters the model node table. | structural | PASS | high | extra: [] |
| QA-STRUCT-05 Every alias points at an existing source record. | structural | PASS | blocking | 25 aliases checked. |
| QA-GEO-01 No model-eligible node has invalid coordinates. | geographic | PASS | blocking | 25385 assignable nodes checked. |
| QA-GEO-02 Every exact coordinate duplicate group is classified and dispositioned. | geographic | PASS (exceptions) | high | 6 co-located records: 0 merged, 6 retained as independent, 6 pending review. |
| QA-GEO-03 Undeclared administrative centroids are barred from anchoring. | geographic | PASS | high | 24 centroid-like nodes, 2 of them declared city-regions that may anchor, 0 undeclared and still anchor-eligible. |
| QA-POP-01 No negative population enters the model. | population | PASS | blocking | smallest modelled population = 1 |
| QA-POP-02 Every record carries an explicit population status. | population | PASS | blocking | 5 distinct statuses. |
| QA-POP-03 No unknown population contributes to local mass. | population | PASS | blocking | 0 violations. |
| QA-POP-04 No knowingly duplicated population contributes to local mass. | population | PASS | high | 0 overlapping nodes still contributing. |
| QA-POP-05 Every high-impact extreme population carries a review disposition. | population | PASS (exceptions) | high | 411 extremes at or above 250,000; 0 without a disposition, 45 awaiting a human decision. |
| QA-ENT-01 High-population duplicate candidates are classified, and resolution is reported separately from classification. | entity | PASS (exceptions) | high | 115 high-population candidates, 12 resolved or accepted, 103 still ambiguous. |
| QA-ENT-02 Aliases never create separate population mass. | entity | PASS | blocking | 25 aliases checked. |
| QA-ENT-04 Records found to hold independent populations keep their mass. | entity | PASS | blocking | 30 independent-population records, 0 wrongly suppressed. |
| QA-ENT-03 Nested geographies do not contribute population mass. | entity | PASS | high | 32 nested records. |
| QA-ADM-01 A pure administrative region total can neither anchor nor carry mass. | entity | PASS | blocking | 19 pure region totals. |
| QA-ADM-02 A reviewed metro-relevant city-region is not removed from every modelling role. | entity | PASS | high | 2 declared city-regions, 2 still anchor-eligible. |
| QA-ADM-03 Unresolved geographic units are held back and queued, not silently kept. | entity | PASS (exceptions) | medium | 4 unresolved units awaiting review. |
| QA-MSA-01 Traditional MSA is absent from the declared model feature set. | traditional_msa | PASS | blocking | feature columns: City_Display, State_Display, Country_Display, Latitude_Clean, Longitude_Clean, Population_Clean |
| QA-MSA-02 Non-US MSA values are excluded from benchmarking. | traditional_msa | PASS | blocking | 86 non-US labelled records. |
| QA-MSA-03 Explicit non-metro labels remain distinguishable from missing labels. | traditional_msa | PASS | medium | 1782 non-metro labels, 18383 missing labels. |
| QA-INT-01 Every country has a sample-support assessment. | international | PASS | high | 215 canonical countries profiled. |
| QA-INT-02 No country present in the source is missing from the model nodes. | international | PASS | high | 215 source countries, 215 in the model node table. |

## Review dispositions

| Disposition | Records |
|---|---:|
| Not_Required | 21,406 |
| Accepted_For_Baseline | 2,515 |
| Pending_Review | 1,420 |
| Auto_Resolved | 69 |

## Open issues carried into modelling

- 1,420 record(s) still marked `Pending_Review` (see `manual_review_queue.csv`).
- 124 record(s) with suppressed population mass pending an entity decision.
- 4 geographic unit(s) that could be either a regional total or a city-region; the baseline holds their population back and the `inclusive_population` variant admits it.
- 0 record(s) flagged by the country-centroid plausibility screen. That screen is a weak sanity check, not boundary validation: zero flags would not mean country assignments are verified.
- The Traditional MSA benchmark is higher-confidence, not ground truth; it cannot detect a wrong match inside the correct state.
- Population imputation deliberately deferred (Roadmap 3).

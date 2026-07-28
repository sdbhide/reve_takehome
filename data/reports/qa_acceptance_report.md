# MSA Cleaning - Acceptance Report

- Variant: `baseline`
- Source records: 25,410
- Model nodes: 25,385
- Acceptance checks passed: 21/21
- Blocking failures: 0

## Eligibility

| Modelling function | Nodes |
|---|---:|
| Eligible For Anchor Detection | 23,935 |
| Eligible For Local Mass | 23,935 |
| Eligible For Metro Assignment | 25,385 |
| Eligible For Metro Label | 23,934 |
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
| QA-GEO-02 Every exact coordinate duplicate has a relationship classification. | geographic | PASS | high | 6 co-located records, 6 classified. |
| QA-GEO-03 Suspected administrative centroids are flagged and barred from anchoring. | geographic | PASS | high | 24 centroid-like nodes, 0 still anchor-eligible. |
| QA-POP-01 No negative population enters the model. | population | PASS | blocking | smallest modelled population = 1 |
| QA-POP-02 Every record carries an explicit population status. | population | PASS | blocking | 5 distinct statuses. |
| QA-POP-03 No unknown population contributes to local mass. | population | PASS | blocking | 0 violations. |
| QA-POP-04 No knowingly duplicated population contributes to local mass. | population | PASS | high | 0 overlapping nodes still contributing. |
| QA-POP-05 Extreme populations are surfaced for review. | population | PASS | medium | 917 extreme records, 50 already queued for review. |
| QA-ENT-01 High-population duplicate candidates are classified, not left open. | entity | PASS | high | 113 high-population candidates. |
| QA-ENT-02 Aliases never create separate population mass. | entity | PASS | blocking | 25 aliases checked. |
| QA-ENT-03 Nested geographies do not contribute population mass. | entity | PASS | high | 28 nested records. |
| QA-MSA-01 Traditional MSA is absent from the declared model feature set. | traditional_msa | PASS | blocking | feature columns: City_Display, State_Display, Country_Display, Latitude_Clean, Longitude_Clean, Population_Clean |
| QA-MSA-02 Non-US MSA values are excluded from benchmarking. | traditional_msa | PASS | blocking | 86 non-US labelled records. |
| QA-MSA-03 Explicit non-metro labels remain distinguishable from missing labels. | traditional_msa | PASS | medium | 1782 non-metro labels, 18383 missing labels. |
| QA-INT-01 Every country has a coverage assessment. | international | PASS | high | 215 canonical countries profiled. |
| QA-INT-02 No country was dropped for weak coverage. | international | PASS | medium | 215 countries retained. |

## Open issues carried into modelling

- 1,452 record(s) queued for manual review (see `manual_review_queue.csv`).
- 95 record(s) with suppressed population mass pending entity review.
- 0 record(s) far from their country centre; boundary validation deferred to a later enrichment layer.
- Population imputation deliberately deferred (Roadmap 3).

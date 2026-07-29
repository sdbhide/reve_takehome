# Data Cleaning Roadmap for Operational MSA Generation

## Index

- [Document Status](#document-status)
- [1. Purpose](#1-purpose)
- [2. Relationship to the Modelling Blueprint](#2-relationship-to-the-modelling-blueprint)
- [3. Initial Dataset Profile](#3-initial-dataset-profile)
- [4. Cleaning Principles](#4-cleaning-principles)
  - [4.1 Preserve the raw data](#41-preserve-the-raw-data)
  - [4.2 Flag before deleting](#42-flag-before-deleting)
  - [4.3 Separate record retention from modelling eligibility](#43-separate-record-retention-from-modelling-eligibility)
  - [4.4 Treat unknown values as unknown](#44-treat-unknown-values-as-unknown)
  - [4.5 Clean for the modelling objective](#45-clean-for-the-modelling-objective)
  - [4.6 Keep the generated model independent of Traditional MSA](#46-keep-the-generated-model-independent-of-traditional-msa)
  - [4.7 Prefer conservative entity resolution](#47-prefer-conservative-entity-resolution)
    - [4.7.1 Identity ambiguity does not prove population overlap](#471-identity-ambiguity-does-not-prove-population-overlap)
  - [4.8 Make every transformation auditable](#48-make-every-transformation-auditable)
- [5. Target Data Layers](#5-target-data-layers)
  - [5.1 Raw snapshot](#51-raw-snapshot)
  - [5.2 Standardized record layer](#52-standardized-record-layer)
  - [5.3 Entity-resolution layer](#53-entity-resolution-layer)
  - [5.4 Model-node layer](#54-model-node-layer)
  - [5.5 Traditional-MSA validation layer](#55-traditional-msa-validation-layer)
  - [5.6 Exception and review tables](#56-exception-and-review-tables)
- [6. Cleaning Stages](#6-cleaning-stages)
  - [Stage 0: Freeze the Source and Establish Governance](#stage-0-freeze-the-source-and-establish-governance)
  - [Stage 1: Validate Schema and Basic Field Integrity](#stage-1-validate-schema-and-basic-field-integrity)
  - [Stage 2: Standardize City, Region, and Country Strings](#stage-2-standardize-city-region-and-country-strings)
  - [Stage 3: Assess Population Quality](#stage-3-assess-population-quality)
  - [Stage 4: Validate Coordinates and Geographic Plausibility](#stage-4-validate-coordinates-and-geographic-plausibility)
  - [Stage 5: Resolve Duplicates, Aliases, and Overlapping Geographies](#stage-5-resolve-duplicates-aliases-and-overlapping-geographies)
  - [Stage 6: Isolate and Prepare the Traditional MSA Field](#stage-6-isolate-and-prepare-the-traditional-msa-field)
  - [Stage 7: Assess Country-Level Coverage and Comparability](#stage-7-assess-country-level-coverage-and-comparability)
  - [Stage 8: Construct the Model-Ready Settlement Nodes](#stage-8-construct-the-model-ready-settlement-nodes)
  - [Stage 9: Quality Assurance and Acceptance Gates](#stage-9-quality-assurance-and-acceptance-gates)
- [7. Prioritization](#7-prioritization)
  - [Priority 0: Required before any baseline model](#priority-0-required-before-any-baseline-model)
  - [Priority 1: Required before serious model evaluation](#priority-1-required-before-serious-model-evaluation)
  - [Priority 2: Refinements after the baseline exposes material issues](#priority-2-refinements-after-the-baseline-exposes-material-issues)
- [8. Recommended Cleaning Decisions](#8-recommended-cleaning-decisions)
- [9. Manual Review Strategy](#9-manual-review-strategy)
  - [Review tier 1: Highest impact](#review-tier-1-highest-impact)
  - [Review tier 2: Validation impact](#review-tier-2-validation-impact)
  - [Review tier 3: Lower impact](#review-tier-3-lower-impact)
- [10. Sensitivity Sets](#10-sensitivity-sets)
  - [Strict population set](#strict-population-set)
  - [Inclusive population set](#inclusive-population-set)
  - [Conservative entity set](#conservative-entity-set)
  - [Aggressive entity set](#aggressive-entity-set)
  - [High-confidence geography set](#high-confidence-geography-set)
- [11. Cleaning Deliverables](#11-cleaning-deliverables)
- [12. Handoff to Modelling](#12-handoff-to-modelling)
- [13. Questions to Revisit After the First Baseline](#13-questions-to-revisit-after-the-first-baseline)

---

## Document Status

**Phase:** Ideation and design  
**Scope:** Data cleaning and validation only  
**Implementation:** No coding in this phase  
**Downstream use:** Metropolitan-core detection, polycentric-core merging, city assignment, non-metro classification, labeling, and validation

---

## 1. Purpose

The objective of the cleaning process is to produce a reliable, auditable set of geographic settlement nodes for the MSA-generation algorithm.

Each cleaned node should represent a distinct city or settlement with:

- a usable identity;
- a defensible geographic location;
- a clearly interpreted population value;
- a known relationship to any duplicate or overlapping records;
- and an explicit eligibility status for the different modelling stages.

The cleaning process is not intended to make every row perfect. Its purpose is to prevent known data problems from distorting:

- metropolitan anchor detection;
- surrounding population calculations;
- gravity or catchment assignment;
- metro versus non-metro classification;
- metro naming;
- and validation against traditional US MSAs.

The original records must remain traceable throughout the process.

---

## 2. Relationship to the Modelling Blueprint

The modelling blueprint defines one cleaned city or settlement as the unit of analysis and uses city identity, administrative region, country, coordinates, and population as the core inputs.

The cleaning roadmap therefore needs to answer five modelling-critical questions:

1. Does each row represent a usable geographic settlement?
2. Is the settlement located where the record claims it is?
3. Can its population safely contribute to metropolitan mass?
4. Is it distinct from the other records in the dataset?
5. Should the record participate in anchor detection, assignment only, labeling only, or validation only?

The `Traditional MSA` field will be preserved but isolated from all cleaning and feature decisions that could influence the generated clusters.

---

## 3. Initial Dataset Profile

The supplied sample currently contains:

| Measure | Initial observation |
|---|---:|
| Total rows | 25,410 |
| Countries represented | 219 |
| US rows | 7,484 |
| Rows with zero population | 1,351 |
| Rows with missing state or administrative region | 21 |
| Rows with missing traditional MSA | 18,383 |
| Rows outside the US with a populated traditional MSA | 86 |
| Invalid latitude values | 0 |
| Invalid longitude values | 0 |
| Rows involved in exact coordinate duplication | 6 |
| Exact duplicates across city, state, and country | 0 |

These counts describe the starting file, not the final quality assessment. Additional near-duplicates, aliases, nested administrative records, inaccurate population values, and geographic mismatches may exist even where the basic schema is valid.

---

## 4. Cleaning Principles

### 4.1 Preserve the raw data

The raw file must remain immutable. Cleaning should create new fields and derived tables rather than overwrite the original values.

For every important field, retain:

- the raw value;
- the standardized display value;
- the normalized matching value, where needed;
- the quality flag;
- and the cleaning action taken.

### 4.2 Flag before deleting

A suspicious record should normally be retained and flagged unless it is unusable for all downstream purposes.

Examples of records that may remain useful despite quality problems include:

- a city with unknown population but valid coordinates;
- a settlement with a missing administrative region;
- a duplicate alias that can still help produce a recognizable label;
- or a record that cannot become an anchor but can still be assigned geographically.

### 4.3 Separate record retention from modelling eligibility

A row can be retained in the cleaned master dataset without being allowed to influence every stage of the model.

Each record should receive separate eligibility flags, such as:

- eligible for anchor detection;
- eligible to contribute population to local mass;
- eligible for assignment to a metro;
- eligible to name a metro;
- eligible for validation;
- and eligible for final output.

This is especially important for zero-population records, duplicates, aliases, boroughs, and suspected administrative-region records.

### 4.4 Treat unknown values as unknown

A population of zero should not automatically be interpreted as a settlement with literally no residents.

Likewise, a missing state or region should remain missing unless it can be corrected from a reliable source. Unknown values should not be silently replaced with convenient assumptions.

### 4.5 Clean for the modelling objective

Cleaning decisions should be evaluated by their effect on metropolitan categorization.

For example:

- duplicate population can inflate local mass;
- inaccurate coordinates can attach a city to the wrong metro;
- inconsistent country names can corrupt country-level diagnostics;
- and nested city records can cause the same population to be counted multiple times.

Cosmetic inconsistencies that do not affect matching, labeling, grouping, or modelling should receive lower priority.

### 4.6 Keep the generated model independent of Traditional MSA

The traditional MSA value is noisy and US-specific. It must not be used to:

- correct city identity;
- impute coordinates;
- infer population;
- resolve duplicates;
- determine anchor eligibility;
- or assign cities to generated metros.

It may only be cleaned in a separate validation layer.

### 4.7 Prefer conservative entity resolution

Two nearby records should not be merged merely because their names are similar. Two records with the same coordinates should not automatically be merged merely because they are co-located.

A merge should require strong evidence that the records refer to the same settlement or represent duplicate measurements of the same population.

### 4.7.1 Identity ambiguity does not prove population overlap

Whether two records are the same entity and whether their populations overlap are separate questions, and they must be decided separately.

Two records can be impossible to tell apart by name and still describe two independent populations. Kansas City, Missouri and Kansas City, Kansas are distinct municipalities of one polycentric metropolitan area; both populations belong in local mass, and suppressing either weakens exactly the structure the model exists to find. The same applies to Bristol, Virginia and Bristol, Tennessee, to cross-border twin cities, and to distinct municipalities inside one continuous urban area.

Conversely, two records with obviously different names can describe one population, as a borough does inside its parent city.

**Records in different administrative jurisdictions should be treated as holding independent populations** unless there is positive evidence of overlap. Population should lose its eligibility only for:

- verified duplicate settlement identity;
- verified alias identity;
- declared parent-child geographic containment;
- administrative-unit containment;
- geography showing that two labels cover the same ground;
- or a manually approved overlap decision.

Where the region labels of two same-named records describe the same ground under different spellings, the overlap is real and one authoritative population should be kept. Where the regions cover genuinely different ground, both populations stand.

### 4.8 Make every transformation auditable

Every modification should be explainable through a rule, flag, or documented review decision. The cleaned dataset should be reproducible from the raw file and the cleaning-rule registry.

---

## 5. Target Data Layers

The cleaning process should produce several related data layers rather than one overwritten table.

### 5.1 Raw snapshot

An immutable copy of the supplied data with a stable source-row identifier.

### 5.2 Standardized record layer

All original records with standardized field representations and data-quality flags.

### 5.3 Entity-resolution layer

Duplicate groups, alias relationships, nested-geography relationships, and merge decisions.

### 5.4 Model-node layer

One row per settlement node used by the clustering algorithm.

### 5.5 Traditional-MSA validation layer

A US-focused benchmark table derived from the original `Traditional MSA` field but isolated from the model features.

### 5.6 Exception and review tables

Separate outputs for unresolved or high-risk cases that require manual review or sensitivity testing.

---

# 6. Cleaning Stages

## Stage 0: Freeze the Source and Establish Governance

### Objective

Create a stable and traceable starting point before any cleaning decisions are made.

### Actions

- Preserve the original CSV unchanged.
- Record the source filename, file date, row count, and column count.
- Create a stable `Source_Record_ID` for every row.
- Evaluate whether the existing `Unnamed: 0` field is a source index.
- Retain the existing index as source metadata if it is useful, but exclude it from modelling.
- Create a data dictionary describing the meaning and intended use of every source column.
- Create a cleaning decision log.
- Create a cleaning-rule registry with a unique identifier for each rule.
- Define severity levels for quality issues:
  - informational;
  - low;
  - medium;
  - high;
  - blocking.

### Required decisions

- Whether the source index is reliable enough to retain as an external reference.
- How future versions of the source file will be versioned and compared.

### Outputs

- Raw data snapshot
- Data dictionary
- Dataset version record
- Cleaning decision log
- Cleaning-rule registry

### Exit criteria

- Every source row has a stable identifier.
- The original data can be reconstructed exactly.
- No cleaning rule exists only as an undocumented manual action.

---

## Stage 1: Validate Schema and Basic Field Integrity

### Objective

Confirm that each required field exists and can be interpreted consistently.

### Fields in scope

- `city`
- `state`
- `country`
- `latitude`
- `longitude`
- `population`
- `msa`

### Actions

- Confirm expected columns and identify unexpected columns.
- Standardize internal column names without changing the required final output names.
- Validate data types.
- Confirm that city and country are present.
- Confirm that latitude and longitude are numeric.
- Confirm that population is numeric and non-negative.
- Identify missing state or administrative-region values.
- Identify blank strings, whitespace-only values, placeholder strings, and null equivalents.
- Distinguish true missing values from strings such as:
  - `unknown`;
  - `n/a`;
  - `none`;
  - `null`;
  - or `0` used as a placeholder.
- Produce global and country-level completeness summaries.

### Recommended quality flags

- `Missing_City`
- `Missing_State`
- `Missing_Country`
- `Missing_Latitude`
- `Missing_Longitude`
- `Missing_Population`
- `Invalid_Population_Type`
- `Negative_Population`
- `Unexpected_Schema_Field`

### Recommended default treatment

- Missing city or country: blocking until resolved.
- Missing state: retain the record and flag it.
- Missing coordinates: retain in the standardized layer but exclude from geographic modelling.
- Invalid or negative population: retain and exclude from population-based calculations until resolved.
- Extra source index: retain as metadata, not as a modelling feature.

### Outputs

- Schema-validation report
- Field-completeness table
- Blocking-record exception table
- Standardized internal schema

### Exit criteria

- Every required field has a documented type and missing-value policy.
- All records that cannot enter geographic modelling are explicitly identified.
- No invalid value is silently coerced into a plausible value.

---

## Stage 2: Standardize City, Region, and Country Strings

### Objective

Create consistent geographic identifiers while preserving human-readable names.

### Actions

For city, state, and country, maintain separate representations:

1. **Raw value**  
   The value exactly as supplied.

2. **Display value**  
   A cleaned, readable form used in outputs and labels.

3. **Matching value**  
   A normalized form used for duplicate detection and joins.

Normalization may include:

- trimming leading and trailing whitespace;
- collapsing repeated internal whitespace;
- Unicode normalization;
- consistent case handling;
- consistent treatment of punctuation;
- consistent treatment of hyphens and apostrophes;
- transliteration or diacritic-insensitive matching in a separate field;
- and removal of purely decorative characters.

### Important safeguards

- Do not remove diacritics from the display name.
- Do not translate settlement names unless a separate alias field is created.
- Do not assume that two cities with the same normalized name are the same entity.
- Do not collapse countries, territories, or disputed regions without an explicit canonicalization policy.
- Do not infer a missing state solely from the city name.
- Preserve local administrative terminology even when it does not correspond exactly to a US state.

### Country standardization

Create a canonical country map that identifies:

- spelling variants;
- abbreviations;
- alternate official names;
- territories;
- and country codes, if adopted.

The canonical country field should support consistent grouping without erasing the source wording.

### State or administrative-region standardization

Create a country-aware region mapping. The word `state` should be treated as a generic administrative-region field, because the source contains provinces, regions, counties, territories, and other subdivision types.

### Recommended quality flags

- `City_Name_Normalized`
- `Region_Name_Normalized`
- `Country_Name_Normalized`
- `Ambiguous_Country_Name`
- `Ambiguous_Region_Name`
- `Nonstandard_Administrative_Level`
- `Missing_Administrative_Region`

### Outputs

- Canonical country mapping
- Country-aware administrative-region mapping
- Raw, display, and matching versions of geographic strings
- Unresolved geographic-name table

### Exit criteria

- Country grouping is consistent.
- Display names remain readable and culturally faithful.
- Matching fields are available without replacing the source values.
- Unresolved country or region identities are isolated for review.

---

## Stage 3: Assess Population Quality

### Objective

Determine when population can safely represent settlement mass.

### Key issue

Population is the primary mass variable in the proposed model. Errors in population directly affect:

- anchor eligibility;
- local population mass;
- gravity scores;
- core dominance;
- metro labels;
- and assignment confidence.

### Actions

- Separate valid positive populations from zero, missing, negative, and invalid values.
- Treat zero populations as potentially unknown unless there is evidence that they are literal.
- Profile population distributions globally and by country.
- Review the largest values globally and within each country.
- Identify extreme discontinuities that may indicate:
  - administrative-region populations;
  - metro-area populations recorded as city populations;
  - misplaced decimal points;
  - stale estimates;
  - or inconsistent units.
- Compare records sharing the same coordinates or suspected entity group.
- Identify populations that may represent nested geographies.
- Record the apparent precision of each population estimate.
- Preserve the original population value separately from any cleaned value.

### Recommended population statuses

- `Valid_Positive`
- `Zero_Reported`
- `Missing`
- `Invalid`
- `Suspected_Administrative_Total`
- `Suspected_Duplicate_Count`
- `Suspected_Nested_Count`
- `Extreme_Review_Required`

### Recommended default treatment

#### Valid positive population

Eligible to contribute to the model unless another quality issue overrides it.

#### Zero population

- Keep the record.
- Treat the population as unknown for modelling purposes.
- Do not replace it with a national median or arbitrary small value.
- Exclude it from anchor detection.
- Exclude it from population-mass calculations unless a reliable value is later sourced.
- Allow the city to be assigned geographically to a metro.
- Prevent it from naming a metro unless there is no better alternative.

#### Missing population

Apply the same default treatment as a zero-reported population.

#### Suspected administrative or nested population

Retain the record but prevent double-counting until its geographic relationship is resolved.

#### Administrative-unit taxonomy

"Looks administrative" is not one category. A broad municipal population definition is not disqualifying on its own: a consolidated municipality, city-prefecture, capital district or metropolitan municipality can be the only record representing a major metropolitan anchor, and treating it like a state total makes an important international metro disappear from anchor detection.

Records that trip the administrative heuristics should be sorted into:

**`Pure_Administrative_Region_Total`** - a state, province, region, county or governorate that is not a settlement node. It cannot anchor and contributes no local mass, but remains in the final output.

**`Metro_Relevant_City_Region`** - a consolidated municipality or city-region whose population is broad but which still represents a major urban centre. It remains a candidate anchor and may contribute mass, carrying a boundary-definition warning and reduced confidence, and it should be exercised in the sensitivity variants.

**`Unresolved_Geographic_Unit`** - evidence is mixed. Manual review is required; the conservative baseline holds its population back and an inclusive variant admits it. No permanent conclusion is drawn without stronger evidence.

Name patterns and coordinate rounding should generate review candidates, not final classifications. Useful combined evidence includes name-pattern matches, whether the city repeats its region name, coordinate precision, the settlement structure around the coordinate, and a short declared registry for high-impact cases. That registry should stay transparent and limited to cases that would visibly distort the model, rather than attempting to encode every country's administrative system.

### Population imputation policy

Population imputation should not be part of the first cleaning pass.

If imputation is considered later, it must:

- be documented as a separate experimental layer;
- preserve the original value;
- include an imputation-confidence flag;
- and be tested through sensitivity analysis.

### Recommended quality flags

- `Population_Zero`
- `Population_Unknown`
- `Population_Extreme`
- `Population_Possible_Administrative_Total`
- `Population_Possible_Duplicate`
- `Population_Possible_Nested_Geography`
- `Population_Eligible_For_Model`

### Outputs

- Population-quality profile
- Country-level population diagnostics
- Extreme-population review table
- Population eligibility field
- Population treatment decision log

### Exit criteria

- Every record has a population status.
- No unknown population is silently treated as literal zero.
- Every population excluded from modelling has an explicit reason.
- Potential double-counting is visible before local mass is calculated.

---

## Stage 4: Validate Coordinates and Geographic Plausibility

### Objective

Ensure that each settlement is located accurately enough for distance-based modelling.

### Actions

- Confirm latitude is between -90 and 90.
- Confirm longitude is between -180 and 180.
- Identify null coordinates.
- Identify placeholder coordinates, including possible `(0, 0)` values.
- Identify exact coordinate duplicates.
- Identify coordinates repeated across differently named records.
- Measure coordinate precision based on the number of decimal places.
- Identify unusually coarse coordinates that may represent:
  - a regional centroid;
  - a country centroid;
  - a rounded location;
  - or an administrative headquarters rather than the settlement.
- Identify high-population settlements with suspiciously shared or rounded coordinates.
- Where reliable geographic boundary data is later available, test whether coordinates fall inside the claimed country and administrative region.
- Until then, any country-level screen based on distance from a country's own centroid is a weak plausibility check, not boundary validation. It must be named as such, and a result of zero flagged records must never be read as proof that country assignments are geographically correct.
- Preserve the original coordinates even when corrected coordinates are introduced.

### Coordinate corrections

A correction should require a documented source or a clear deterministic rule.

Do not move a city merely because its coordinate looks inconvenient for the model.

### Recommended quality flags

- `Invalid_Latitude`
- `Invalid_Longitude`
- `Missing_Coordinates`
- `Zero_Zero_Coordinates`
- `Exact_Coordinate_Duplicate`
- `Low_Coordinate_Precision`
- `Possible_Region_Centroid`
- `Country_Centroid_Plausibility_Flag`
- `Possible_Region_Mismatch`
- `Coordinate_Eligible_For_Model`

### Outputs

- Coordinate-quality report
- Exact-coordinate duplicate table
- Low-precision coordinate table
- Geographic mismatch review table
- Coordinate eligibility field

### Exit criteria

- Every model-eligible record has valid coordinates.
- All exact coordinate duplication is classified.
- Coordinate corrections are traceable to their source.
- Suspected centroids and coarse coordinates are identified before distance calculations begin.

---

## Stage 5: Resolve Duplicates, Aliases, and Overlapping Geographies

### Objective

Prevent one settlement or population from being represented multiple times while preserving genuinely distinct nearby cities.

### Why this stage is critical

Simple duplicate checks will not capture all problematic relationships. The dataset may contain:

- spelling variants;
- alternate-language names;
- aliases;
- boroughs and parent cities;
- municipalities and urban districts;
- administrative regions represented as cities;
- separate settlements sharing coordinates;
- or multiple names for one location.

These issues can substantially inflate local population mass.

### Candidate-generation rules

Create duplicate or overlap candidates using combinations of:

- identical normalized city, state, and country;
- highly similar city names within the same region;
- identical coordinates;
- very small geographic distance;
- similar population values;
- alternate-language or alias mappings;
- and known parent-child naming patterns.

Candidate generation should be deliberately broad. Final merging should remain conservative.

### Relationship classes

Every candidate pair or group should be assigned one of the following relationships:

- `Exact_Duplicate`
- `Alias_Of_Same_Settlement`
- `Alternate_Language_Name`
- `Co_Located_Distinct_Settlement`
- `Parent_Child_Geography`
- `Nested_Administrative_Geography`
- `Adjacent_Distinct_Cities`
- `Ambiguous_Relationship`
- `Not_A_Duplicate`

### Merge policy

#### Merge automatically only when:

- identity is highly certain;
- coordinates are identical or nearly identical;
- names are equivalent or verified aliases;
- and populations do not appear to represent separate valid geographies.

#### Do not automatically merge when:

- cities are merely close together;
- names are similar but not equivalent;
- two valid municipalities share an urban area;
- records may represent borough and parent-city populations;
- or one record may be a larger administrative unit.

### Population aggregation policy

Do not sum duplicate or nested populations by default.

For each resolved entity group, choose one of these treatments:

- select one authoritative population;
- retain one record as the population-bearing node and others as aliases;
- retain multiple distinct nodes;
- or classify the group as unresolved and exclude overlapping populations from local-mass calculations.

### Model-node policy

A source record may become:

- a primary model node;
- an alias mapped to another node;
- an assignment-only node;
- a label-only alias;
- an excluded duplicate;
- or an unresolved review record.

### Required manual-review priority

Manual review should focus first on cases with the greatest potential effect on the model:

1. Very high-population duplicate candidates
2. Parent-city and borough relationships
3. Multiple records at the same coordinate
4. High-population administrative-region records
5. Duplicate candidates near likely metropolitan cores
6. Ambiguous records that could bridge two metros

### Recommended quality flags

- `Duplicate_Candidate`
- `Duplicate_Group_ID`
- `Entity_Relationship`
- `Primary_Model_Node`
- `Alias_Record`
- `Nested_Geography`
- `Population_Double_Count_Risk`
- `Manual_Entity_Review_Required`

### Outputs

- Duplicate-candidate table
- Entity-resolution table
- Raw-to-model-node crosswalk
- Alias table
- Unresolved overlap table
- Population double-count risk table

### Exit criteria

- Every duplicate candidate has a relationship status.
- Every source record maps to a model node or a documented exclusion.
- High-population overlap risks are reviewed.
- No population is knowingly counted twice without an explicit decision.

---

## Stage 6: Isolate and Prepare the Traditional MSA Field

### Objective

Preserve the supplied US MSA information for benchmarking without allowing it to contaminate the generated model.

### Actions

- Retain the raw `msa` value.
- Create a separate normalized MSA label for comparison.
- Distinguish:
  - named traditional MSAs;
  - explicit non-metropolitan labels;
  - missing values;
  - non-US records with MSA values;
  - and suspected erroneous matches.
- Identify MSA labels attached to records outside the US.
- Identify obvious city-name matching errors.
- Identify records whose traditional MSA is geographically implausible.
- Create a validation-trust status rather than treating every MSA value as ground truth.
- Build a US validation subset containing only records considered suitable for benchmarking.

### Recommended validation statuses

Matching a record's state against the state codes carried in its label removes obvious name-match errors, but it cannot detect a wrong match inside the correct state, a stale MSA definition, or an incorrect non-metro label. The retained subset is therefore *higher confidence*, not ground truth, and the model must not be tuned against it alone. A small set of manually reviewed case studies and structural geographic metrics should sit alongside it.

- `Higher_Confidence_Metro_Label`
- `Higher_Confidence_Non_Metro_Label`
- `Missing_Label`
- `Suspected_Name_Match_Error`
- `Suspected_Geographic_Mismatch`
- `Non_US_Label`
- `Ambiguous_Label`
- `Excluded_From_Validation`

### Safeguards

Traditional MSA must not be used to:

- determine duplicate identity;
- correct country or state;
- alter coordinates;
- fill population;
- select anchors;
- or assign metro membership.

It may be used only after generated clusters exist.

### Recommended quality flags

- `Traditional_MSA_Present`
- `Traditional_MSA_Non_Metro`
- `Traditional_MSA_Non_US`
- `Traditional_MSA_Suspected_Error`
- `Traditional_MSA_Validation_Eligible`

### Outputs

- Standardized traditional-MSA table
- Validation-trust table
- US benchmark subset
- Traditional-MSA exception table

### Exit criteria

- All traditional MSA values are isolated from model inputs.
- Non-US MSA contamination is identified.
- Validation uses a documented trusted subset rather than the full noisy field.
- Explicit non-metro labels remain distinguishable from missing values.

---

## Stage 7: Assess Country-Level Coverage and Comparability

### Objective

Understand how differences in source coverage may affect international modelling.

### Why this matters

The dataset contains countries with very different:

- numbers of represented settlements;
- population completeness;
- administrative systems;
- city definitions;
- coordinate precision;
- and settlement-density coverage.

A country with thousands of records cannot be treated as statistically equivalent to a country represented by only a few cities.

### Actions

For each country, calculate a descriptive coverage profile containing:

- number of records;
- number and share of positive-population records;
- number and share of zero or unknown populations;
- population distribution;
- coordinate precision distribution;
- missing-region rate;
- duplicate-candidate rate;
- share of records eligible for modelling;
- and likely settlement coverage.

### Country sample-support tiers

The tiers below count records. They measure whether country-relative statistics are numerically supportable; they do not measure how completely the source represents a country's real settlement system, which would require an external denominator. They should therefore be named for sample support rather than coverage until such a denominator exists.

- `High_Sample_Support`
- `Moderate_Sample_Support`
- `Limited_Sample_Support`
- `Sparse_Sample_Support`
- `Insufficient_For_Country_Relative_Statistics`

The tier reflects data support, not the country's actual level of urbanization. Weak sample support lowers confidence; it never implies that a country is rural or poorly urbanized.

### Modelling implications to record

- Countries with few records should not receive unstable median or MAD-based thresholds.
- Sparse country coverage may reduce confidence in non-metro classifications.
- Missing small settlements may make a major city appear more isolated than it is.
- Dense municipal coverage may create many legitimate nearby nodes and raise local-mass estimates.
- Parameter tuning should not be driven solely by the countries with the most records.

### Recommended quality flags

- `Country_Sample_Support_Tier`
- `Country_Sparse_Sample`
- `Country_High_Zero_Population_Rate`
- `Country_Low_Coordinate_Precision`
- `Country_Relative_Statistics_Eligible`

### Outputs

- Country coverage profile
- Country quality-tier table
- International comparability notes
- Countries requiring special validation

### Exit criteria

- Every country has a coverage assessment.
- Countries with insufficient records for relative statistics are identified.
- Data coverage is not confused with actual metropolitan structure.
- International confidence limitations are ready to be carried into modelling.

---

## Stage 8: Construct the Model-Ready Settlement Nodes

### Objective

Create the final cleaned input table for the modelling pipeline.

### One-row requirement

The model-node table should contain one row per distinct settlement node that the algorithm is permitted to process.

### Recommended fields

#### Identity fields

- `Model_Node_ID`
- `Source_Record_ID`
- `Duplicate_Group_ID`
- `City_Raw`
- `City_Display`
- `City_Match`
- `State_Raw`
- `State_Display`
- `State_Match`
- `Country_Raw`
- `Country_Display`
- `Country_Match`

#### Geographic fields

- `Latitude_Raw`
- `Longitude_Raw`
- `Latitude_Clean`
- `Longitude_Clean`
- `Coordinate_Quality_Status`
- `Coordinate_Precision_Status`

#### Population fields

- `Population_Raw`
- `Population_Clean`
- `Population_Status`
- `Population_Eligible_For_Model`
- `Population_Double_Count_Risk`

#### Eligibility fields

- `Eligible_For_Anchor_Detection`
- `Eligible_For_Local_Mass`
- `Eligible_For_Metro_Assignment`
- `Eligible_For_Metro_Label`
- `Eligible_For_Validation`
- `Eligible_For_Final_Output`

#### Quality fields

- `Overall_Data_Quality_Status`
- `Manual_Review_Required`
- `Quality_Flag_Count`
- `Cleaning_Action_Summary`

#### Validation-only fields

- `Traditional_MSA_Raw`
- `Traditional_MSA_Normalized`
- `Traditional_MSA_Validation_Status`

### Recommended eligibility defaults

| Record condition | Anchor detection | Local mass | Metro assignment | Metro labeling | Final output |
|---|---:|---:|---:|---:|---:|
| Valid distinct settlement | Yes | Yes | Yes | Yes | Yes |
| Zero or unknown population | No | No | Yes | Normally no | Yes |
| Alias duplicate | No | No | No, mapped to primary | Optional alias only | Yes or mapped |
| Nested population record | No until resolved | No until resolved | Case-dependent | Case-dependent | Yes |
| Missing state but valid city/country/coordinates | Yes, if population valid | Yes | Yes | Yes | Yes |
| Invalid coordinates | No | No | No | No | Yes in exception output |
| Suspected administrative centroid | No until reviewed | No until reviewed | Case-dependent | No | Yes |
| Non-US record with traditional MSA | Based on clean geography only | Based on clean population only | Yes | Yes | Yes |

### Outputs

- Model-ready settlement-node table
- Source-to-node crosswalk
- Eligibility summary
- Excluded and assignment-only record tables
- Final cleaning metadata

### Exit criteria

- Every model node has a stable ID.
- Every source record has a documented destination.
- Model eligibility is separated by modelling function.
- Traditional MSA remains validation-only.
- The modelling team can calculate distances and population mass without revisiting raw cleaning assumptions.

---

## Stage 9: Quality Assurance and Acceptance Gates

### Objective

Confirm that the cleaned data is fit for baseline modelling.

### Structural checks

- Source and cleaned row reconciliation is complete.
- Every source record maps to a model node, alias, or documented exclusion.
- Model-node IDs are unique.
- Required fields exist.
- No undocumented columns enter the model.

### Geographic checks

- No model-eligible record has invalid coordinates.
- Exact coordinate duplication is resolved or explicitly retained.
- Suspected centroids are flagged.
- Coordinate corrections preserve raw values and sources.

### Population checks

- No negative population enters the model.
- Every zero or missing population has an explicit treatment.
- Potential duplicate population is not knowingly counted twice.
- Extreme values have been reviewed.
- Population eligibility is documented.

### Entity checks

- High-population duplicate candidates are resolved.
- Borough, parent-city, and nested-geography cases are reviewed where they could materially affect major metros.
- Aliases do not create separate population mass.
- Nearby independent cities remain separate nodes unless there is evidence of duplicate identity.

### Traditional-MSA checks

- Traditional MSA is absent from all model feature sets.
- Non-US MSA values are excluded from benchmarking.
- Missing MSA and explicit non-metro labels remain distinct.
- The trusted US validation subset is documented.

### International checks

- Country coverage profiles are complete.
- Countries with sparse data are marked.
- Country-relative statistics eligibility is documented.
- No country is removed merely because its coverage is weak.

### Review dispositions

A check should pass only when its stated criterion is genuinely met. Detection and classification are not resolution: a duplicate candidate labelled `Ambiguous_Relationship` has been *classified*, not *resolved*, and a QA report that counts it as resolved overstates the state of the data.

Every flagged record should therefore carry an explicit disposition:

- `Not_Required` - nothing was flagged.
- `Auto_Resolved` - an evidence-backed rule decided the case (merged as an alias, containment declared, populations shown to be independent).
- `Accepted_For_Baseline` - flagged and knowingly accepted under a documented default rather than a human decision.
- `Pending_Review` - still needs a person.

Acceptance checks should distinguish `pass`, `pass with documented exceptions`, and `fail`, so that open semantic risk stays visible even when no blocking structural gate fails. Passing all structural gates does not make an output an approved model input; it makes it an interpretable baseline with a known list of open questions.

Two checks in particular must be written carefully:

- **Country retention** must compare the pre-cleaning record layer with the model-node layer. Comparing a count with itself proves nothing.
- **Extreme populations** must require every high-impact extreme to carry a disposition, not merely to appear somewhere in a review table.

### Recommended acceptance criteria

The data is ready for baseline modelling when:

1. All model-eligible nodes have valid city, country, and coordinates.
2. All populations have an explicit quality status.
3. All exact duplicate-coordinate groups are classified.
4. All high-impact duplicate and nested-geography cases are reviewed.
5. Every source record is traceable.
6. Traditional MSA is fully quarantined from model inputs.
7. Country coverage quality is available for interpreting international results.
8. Remaining unresolved issues are documented and suitable for sensitivity testing.

### Outputs

- Final data-quality report
- Acceptance-gate checklist
- Open-issues register
- Approved model-input version

---

# 7. Prioritization

## Priority 0: Required before any baseline model

- Freeze and version the raw file.
- Create stable record IDs.
- Validate schema and data types.
- Validate coordinate bounds.
- Flag zero and unknown populations.
- Standardize country names.
- Identify exact coordinate duplicates.
- Quarantine Traditional MSA.
- Create anchor, local-mass, assignment, and output eligibility fields.
- Preserve full source-to-clean traceability.

## Priority 1: Required before serious model evaluation

- Standardize city and administrative-region matching fields.
- Resolve high-population duplicate candidates.
- Review nested city, borough, and administrative-geography records.
- Profile population extremes.
- Assess coordinate precision and centroid risk.
- Build country coverage tiers.
- Build a trusted US validation subset.
- Create the final model-node layer.

## Priority 2: Refinements after the baseline exposes material issues

- Broader near-duplicate detection.
- External coordinate verification.
- External population enrichment.
- Alias and alternate-language expansion.
- Detailed country-specific administrative mappings.
- Experimental population imputation.
- Automated country or region boundary validation.

Priority 2 work should be added only when it improves a known modelling weakness. It should not delay creation of the first interpretable baseline.

---

# 8. Recommended Cleaning Decisions

The following defaults are recommended for the first model version.

| Issue | Recommended first-version decision |
|---|---|
| Zero population | Treat as unknown; retain for assignment; exclude from anchor and population-mass calculations |
| Same name, different jurisdictions | Retain both populations; identity ambiguity alone is not evidence of overlap |
| Same name, region labels covering the same ground | Keep one authoritative population; flag the rest for review |
| Broad municipal population (city-region) | Retain as an anchor candidate with a boundary-definition warning; test in sensitivity variants |
| Missing state or region | Retain and flag; do not impute without a reliable source |
| Invalid coordinates | Retain in exception layer; exclude from geographic modelling |
| Exact duplicate | Merge only when identity is clear; preserve source crosswalk |
| Same coordinate, different names | Review; do not automatically merge |
| Similar names nearby | Generate as duplicate candidates; require stronger evidence to merge |
| Parent city and borough records | Flag as nested-geography risk; prevent double-counting until resolved |
| Pure administrative-region population | Exclude from population mass until verified as a settlement-level value |
| Country-relative cleaning thresholds | Use only where country coverage is sufficient |
| Traditional MSA | Preserve for validation only |
| Non-US Traditional MSA | Mark invalid for benchmarking; do not use in modelling |
| Population imputation | Defer from first version |
| External data correction | Use only in a separate, sourced enrichment layer |
| Deletion | Avoid unless a row has no usable identity or geography and cannot support final output |

---

# 9. Manual Review Strategy

Manual review should be limited to cases with high expected modelling impact.

## Review tier 1: Highest impact

- Top-population records globally
- Top-population records within each country
- Duplicate candidates involving major cities
- Nested records around likely metropolitan cores
- Exact-coordinate duplicates
- Records that could connect two otherwise separate urban regions
- Large populations at coarse or suspicious coordinates

## Review tier 2: Validation impact

- US cities with implausible Traditional MSA labels
- Explicit non-metropolitan labels near major cores
- Missing MSA labels in obvious large urban areas
- Non-US records carrying US MSA values

## Review tier 3: Lower impact

- Small duplicate candidates in isolated areas
- Missing administrative regions where city, country, and coordinates are valid
- Minor naming inconsistencies that do not affect identity

Every manual decision should be written to the entity-resolution table or cleaning decision log. Direct spreadsheet edits without a recorded rule should be avoided.

---

# 10. Sensitivity Sets

Some cleaning decisions cannot be resolved confidently from the supplied fields alone. Instead of forcing a single answer, create alternate model-input sets for sensitivity testing.

Recommended variants include:

### Strict population set

Only records with positive, credible, non-overlapping population values contribute to anchor detection and local mass.

### Inclusive population set

Includes selected uncertain population records after review.

### Conservative entity set

Only certain duplicates are merged.

### Aggressive entity set

Probable aliases and nested records are consolidated more extensively.

### High-confidence geography set

Only records with precise, plausible coordinates are eligible for anchors.

The final modelling approach should be stable across reasonable cleaning variants. Large changes in metro structure would indicate that a cleaning assumption requires further review.

---

# 11. Cleaning Deliverables

The data-cleaning phase should produce:

1. **Raw source snapshot**
2. **Data dictionary**
3. **Cleaning-rule registry**
4. **Cleaning decision log**
5. **Standardized record table**
6. **Population-quality report**
7. **Coordinate-quality report**
8. **Duplicate and entity-resolution table**
9. **Raw-to-model-node crosswalk**
10. **Country coverage profile**
11. **Traditional-MSA validation table**
12. **Trusted US benchmark subset**
13. **Model-ready settlement-node table**
14. **Exception and unresolved-review tables**
15. **Final QA and acceptance report**

---

# 12. Handoff to Modelling

The data-cleaning phase is complete when the modelling phase can begin without making hidden data decisions.

The handoff package should state:

- which records can become anchors;
- which records contribute population mass;
- which records can only be assigned;
- which records may name a cluster;
- which records are suitable for validation;
- which records remain unresolved;
- and how every cleaned node maps back to the source file.

The first modelling baseline should then use the approved model-node table without additional ad hoc cleaning.

Any new issue discovered during modelling should be returned to the cleaning decision log, resolved as a reproducible rule, and incorporated into a new version of the cleaned dataset.

---

# 13. Questions to Revisit After the First Baseline

The following questions should remain open until the baseline reveals their practical effect:

1. How much do zero-population records affect geographic assignment coverage?
2. Which countries have insufficient settlement coverage for reliable non-metro classification?
3. How often do nested city and borough records materially inflate local population mass?
4. Are external population values necessary for major international cities?
5. How sensitive are anchor candidates to conservative versus aggressive duplicate resolution?
6. Should low-precision coordinates be permitted for assignment but not anchor formation?
7. Which Traditional MSA records are reliable enough to support parameter evaluation?
8. Does country-level data quality need to influence assignment confidence?
9. Are any source records better interpreted as regions rather than settlements?
10. Which unresolved cleaning issues have enough business impact to justify external enrichment?

These questions belong at the boundary between cleaning and modelling. They should be answered through baseline results and sensitivity testing rather than assumptions made during the initial cleaning pass.

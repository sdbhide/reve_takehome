# Metropolitan Statistical Area (MSA) Generation: Modelling Blueprint

## Index

- [1. Objective](#1-objective)
- [2. Unit of Analysis](#2-unit-of-analysis)
- [3. Inputs](#3-inputs)
- [4. Expected Outputs](#4-expected-outputs)
  - [Required Final CSV Columns](#required-final-csv-columns)
- [5. Modelling Stages](#5-modelling-stages)
  - [Stage 1: Clean and Validate Records](#stage-1-clean-and-validate-records)
  - [Stage 2: Identify Candidate Metropolitan Cores](#stage-2-identify-candidate-metropolitan-cores)
  - [Stage 3: Merge Related Cores](#stage-3-merge-related-cores)
  - [Stage 4: Assign Surrounding Cities (Spokes)](#stage-4-assign-surrounding-cities-spokes)
  - [Stage 5: Leave Weakly Connected Cities as Non-Metro](#stage-5-leave-weakly-connected-cities-as-non-metro)
  - [Stage 6: Generate Labels](#stage-6-generate-labels)
  - [Stage 7: Evaluate and Tune the Results](#stage-7-evaluate-and-tune-the-results)
- [6. What This Method Is](#6-what-this-method-is)
- [7. What the Model Measures - and What It Does Not](#7-what-the-model-measures---and-what-it-does-not)
- [8. Known Failure Modes](#8-known-failure-modes)
- [9. Parameter Selection as Sensitivity Analysis](#9-parameter-selection-as-sensitivity-analysis)

---

## 1. Objective
Create operational metropolitan clusters using city location, population, and surrounding settlement density, while explicitly identifying non-metro locations. The objective is to build a programmatic, border-agnostic algorithm that mirrors real-world economic and commuting gravity rather than relying on static political boundaries.

## 2. Unit of Analysis
**One cleaned city or settlement record.** Each row represents a distinct geographic node that will either act as a metropolitan anchor, a subordinate spoke, or an independent non-metro entity.

## 3. Inputs
The algorithm will strictly rely on geospatial and demographic dimensions.
*   **City:** Name of the settlement.
*   **State or Administrative Region:** Used for labeling and geographic grouping.
*   **Country:** Essential for calculating national density baselines.
*   **Latitude:** Y-coordinate for spatial distance calculations.
*   **Longitude:** X-coordinate for spatial distance calculations.
*   **Population:** The mass variable used to calculate density and gravitational pull.

*Note: The **Traditional MSA** column will be carried through the pipeline but is strictly excluded as an input feature. It is reserved exclusively for post-modelling US validation and benchmarking, and even there it is a higher-confidence reference rather than ground truth.*

## 4. Expected Outputs
The pipeline will output a categorized and labeled dataset with the following derivations:
*   **Classification:** Boolean or categorical flag indicating Metro vs. Non-Metro.
*   **Assigned Metro ID:** A unique identifier for the generated cluster.
*   **Human-Readable Metro Label:** Programmatically generated string (e.g., "Chicago-Naperville MSA").
*   **Assignment Confidence:** A continuous score evaluating the strength of a city's bind to its assigned core, based on the core's mass, the distance between them, and the margin over the next-strongest core.

### Required Final CSV Columns
As per the assignment requirements, the final output will contain:
1.  `City`
2.  `State`
3.  `Latitude`
4.  `Longitude`
5.  `Population`
6.  `Traditional MSA`
7.  `Your MSA` *(Will contain the Human-Readable Metro Label or a "Non-Metro: [City]" designation)*

## 5. Modelling Stages

### Stage 1: Clean and Validate Records

Delivered by the cleaning pipeline in this repository (`MSA_Data_Cleaning_Roadmap.md`, `src/msa_cleaning/`). The modelling phase consumes `data/processed/msa_model_nodes.csv` and makes no further data decisions of its own. What arrives is:

*   Standardized geographic strings in three forms - raw, display and matching.
*   Zero and missing populations recorded as *unknown* rather than imputed or removed, and excluded from mass while remaining assignable.
*   Verified coordinate bounds, measured coordinate precision, and administrative centroids flagged.
*   Per-function eligibility flags, so the model never has to re-decide what a zero population or a duplicated city means: `Eligible_For_Anchor_Detection`, `Eligible_For_Local_Mass`, `Eligible_For_Metro_Assignment`, `Eligible_For_Metro_Label`, `Eligible_For_Validation`.
*   `Population_Overlap_Status` and `Administrative_Unit_Class`, which say *why* a record may or may not carry mass.

Load it through `msa_cleaning.model_input`; `model_features()` returns the only columns permitted as model inputs.

### Stage 2: Identify Candidate Metropolitan Cores

Metropolitan cores will be identified using a combination of settlement population, surrounding population mass, and regional prominence. National statistics may be used as supporting context, but cities will not be classified as cores solely because they are statistical outliers within their country.

**Local Population Mass**

For each city, calculate the total population represented by settlements within multiple distance bands, such as 15, 30, and 50 miles. Nearby cities may be weighted using a distance-decay function so that closer population contributes more strongly than population near the edge of the search area.

$$LocalMass_i = \sum_{j} Population_j \cdot e^{-d_{ij}/s}$$

where $d_{ij}$ is the Haversine distance between cities $i$ and $j$, and $s$ controls the rate of distance decay.

Only nodes flagged `Eligible_For_Local_Mass` in the cleaned input contribute to this sum. That flag already excludes unknown populations, administrative-region totals, and populations counted elsewhere, so no de-duplication is needed here.

**Regional Prominence**

Measure whether the city is a meaningful center relative to nearby settlements. Cities located close to a substantially stronger core should generally be treated as secondary-core candidates rather than independent metropolitan anchors.

**Minimum Core Eligibility**

A city must meet an absolute minimum requirement based on either:

* its own population;
* the aggregate population within its surrounding catchment;
* or a combination of both.

This prevents small settlements from becoming metropolitan anchors merely because they are unusual relative to a sparse national baseline.

**Country-Relative Context**

Within each country, calculate population and local-mass percentiles to identify nationally or regionally important centers. These relative measures will supplement the absolute thresholds, particularly in countries with smaller populations, but will not independently determine anchor status.

**Candidate Anchor Score**

Create a composite score using transformed city population, surrounding population mass, and regional prominence. Cities exceeding the eligibility requirements and anchor-score threshold will be flagged as candidate metropolitan cores.

The resulting anchors may include nearby primary and secondary centers. These will be reconciled during Stage 3 to form polycentric metropolitan hubs where appropriate.

### Stage 3: Merge Related Cores
*   Identify Metropolitan Cores that exist in close physical proximity to one another (e.g., Dallas and Fort Worth, or San Francisco and Oakland).
*   Merge these adjacent cores into a single, polycentric anchor hub to prevent the artificial fracturing of continuous urban zones.

### Stage 4: Assign Surrounding Cities (Spokes)

*   For every non-anchor city, compute the attraction exerted by each nearby core:

    $$Attraction_{ic} = \frac{CoreMass_c}{f(Distance_{ic})}$$

    where $CoreMass_c$ is the merged mass of hub $c$ from Stage 3 and $f$ is a distance-decay function; inverse square, $Distance^2$, is the natural starting point.

*   Distance is measured to the hub's **population-weighted centre**, and the recorded field is named `Distance_To_Hub_Centre_Km` for that reason. For a single-core hub the centre is the core. For a polycentric hub it is a point between the cores that may be no settlement at all, so the field must not be read as the distance to a city.

*   Assign the city to the core with the maximum attraction.

*   **The spoke's own population is deliberately absent from this expression.** For a given city it is constant across every candidate core, so it cannot change which core wins - but including it would make the score zero for every settlement whose population is unknown. Cleaning keeps those records precisely so they can still be placed geographically: 25,385 nodes are assignment-eligible while only 23,913 carry usable population. All of them must receive a metro or non-metro result.

*   Spoke population remains useful *after* assignment - for aggregate cluster population, for weighting evaluation metrics, and for interpreting assignment confidence.

### Stage 5: Leave Weakly Connected Cities as Non-Metro
*   Establish a minimum attraction threshold or a maximum absolute distance constraint (e.g., maximum commutable distance of 75 miles).
*   If a city's maximum attraction falls below the threshold, or the nearest core is too far away, abort the assignment.
*   Tag these isolated records explicitly as "Non-Metro".
*   Apply this to every assignment-eligible node, including those with unknown population.

### Stage 6: Generate Labels
*   For each fully formed MSA cluster, rank the constituent cities by Population in descending order.
*   Use only cities flagged `Eligible_For_Metro_Label`; that flag already excludes unknown populations, administrative units and placeholder names, so a cluster is never named after a record that cannot represent a settlement.
*   Concatenate the names of the top 1 to 3 most populous cities.
*   Append "MSA" to the string (e.g., "New York-Newark MSA") and map this label back to all cities within the cluster's ID.

### Stage 7: Evaluate and Tune the Results

**Validation.** Comparison against the `Traditional MSA` column is one input, not the objective:

*   Compare the US subset of the generated clusters against the higher-confidence benchmark subset produced by cleaning (`us_higher_confidence_benchmark.csv`).
*   Treat that subset as higher confidence, not ground truth. It has been screened for non-US labels and for labels naming a state the record is not in, but it cannot detect a wrong match inside the correct state, a stale MSA definition, or an incorrect non-metro label.
*   Add a small set of **manually reviewed case studies** - a few large polycentric metros, a few isolated small cities, and a few known cross-border pairs - and inspect them directly.
*   Report structural metrics that do not depend on the benchmark at all: cluster count and size distribution, share of population assigned versus non-metro, maximum spoke distance, and the stability of the results across the cleaning sensitivity variants.
*   **Name each metric for the records it actually covers.** Pairwise precision, recall, F1 and the Adjusted Rand Index can only be computed where both schemes place a record in *some* metro, which drops every metro/non-metro disagreement before scoring. They are reported as `conditional_*` alongside `conditional_share_of_benchmark`, the fraction of the benchmark they were computed on.
*   **Separate the records that choose parameters from the records that test them.** The benchmark is split by US census region: the calibration regions rank tuning runs, the held-out region (West) is reported but never ranks anything. The split is geographic rather than random because settlements of one metropolitan area would otherwise land on both sides of it, and a held-out suburb whose core was tuned on is not held out.

**Hyperparameter tuning.** The parameters that actually exist in Stages 2 to 5:

*   *Local mass:* the distance bands and the decay scale $s$.
*   *Anchor eligibility:* the absolute minimum settlement population and the absolute minimum catchment population.
*   *Regional prominence:* how much stronger a neighbour must be before a city becomes a secondary rather than a primary core.
*   *Anchor score:* the weights on transformed settlement population, local mass and prominence, and the score threshold.
*   *Core merging:* the maximum distance between cores that may form one polycentric hub, and any continuity requirement between them.
*   *Assignment:* the distance-decay form $f$, the maximum commutable distance, and the minimum attraction threshold.
*   *Confidence:* the margin between the strongest and second-strongest core at which an assignment is called uncertain.

Country-relative percentiles should only be used where `Country_Relative_Statistics_Eligible` is true (56 of 215 countries in the current sample); elsewhere the absolute thresholds carry the decision.

**Stability.** Rerun the chosen parameters against the cleaning sensitivity variants. A metro structure that changes materially between `baseline`, `strict_population` and `inclusive_population` is a signal that a cleaning assumption needs review rather than that the model needs more tuning.

---

## 6. What This Method Is

> A deterministic geospatial clustering and allocation algorithm with calibrated, interpretable parameters.

It is not a supervised model, and forcing it into that framing would misrepresent it. There is no reliable global target to learn: the supplied `Traditional MSA` column is noisy, covers one country, and encodes a definition that country's statistical agency chose for its own purposes. Fitting to it would produce a US-shaped model with no defensible behaviour anywhere else.

What the deterministic approach buys, and why it is the right trade here:

*   **Every result is traceable.** A cluster exists because specific settlements cleared specific thresholds; any assignment can be explained by a population, a distance and a rule.
*   **It transfers without retraining.** The same parameters run over all 215 countries in the sample; nothing about the method assumes US geography or US data density.
*   **It is robust to a noisy benchmark.** The benchmark informs parameter choice and is then reported honestly. It never becomes the target.
*   **Non-metro is a real output.** A settlement can fail to join anything, which is a positive result rather than a residual category.

The cost is equally explicit: the parameters encode judgement rather than estimation, and a different reviewer could reasonably choose different ones. Section 9 is about making that visible rather than hiding it.

## 7. What the Model Measures - and What It Does Not

**Measured, directly, from the supplied dimensions:**

*   settlement population, as reported and after cleaning;
*   surrounding population concentration, in distance bands and distance-decayed;
*   great-circle proximity between settlements;
*   relative prominence against the strongest nearby settlement;
*   modelled metropolitan attraction, $CoreMass / Distance^2$;
*   the confidence of each assignment under the stated rules.

**Not measured, and not inferable from what was supplied:**

*   observed commuting flows, or any flow at all;
*   travel time, road or rail access, or transport connectivity;
*   employment exchange or any economic relationship;
*   national-border friction, visa regimes or labour-mobility law;
*   mountains, water and other geographic barriers that make straight-line distance misleading;
*   official administrative or statistical metropolitan definitions;
*   consistent urban-boundary definitions across countries.

The honest statement of the result is therefore:

> The model approximates metropolitan settlement systems from population concentration and geographic proximity. It does not observe commuting, and cross-border clusters represent demographic and geographic continuity rather than proven labour-market integration.

## 8. Known Failure Modes

These are the situations where the output should be treated with suspicion. None of them are hypothetical; each is visible in the current run.

| Failure mode | What happens | Where to look |
|---|---|---|
| **Missing settlement coverage** | A city absent from the sample cannot anchor, be assigned, or appear in a label. Paris is not in the sample, so the Île-de-France cluster is named after the largest French city that is. | `README` limitations |
| **Inconsistent population definitions** | Municipal, urban-area, district and regional populations are not directly comparable, so the same real city can be an anchor in one country and a spoke in another. | `Boundary_Definition_Warning`, `Administrative_Unit_Class` |
| **Dense urban corridors** | Merging is transitive, so proximity alone chains a corridor into one hub. The hub-span cap prevents the extreme case and forces an arbitrary cut somewhere. | `modelling_core_merge_decisions.csv` |
| **Elongated polycentric metros** | Attraction is measured to one hub centre, so a settlement near an outer core is scored on a longer distance than it would travel. | `Distance_To_Hub_Centre_Km` |
| **Cross-border clusters** | Geographic continuity is not labour-market integration; a border may be effectively closed. | `Is_Cross_Border` in `generated_metros.csv` |
| **Geographic barriers** | Haversine distance ignores mountains, water and the absence of a road. | everywhere; not detectable in-model |
| **Sparse countries** | Missing small settlements make an urban centre look more isolated than it is, and it becomes a singleton. | `modelling_singleton_metros.csv` |
| **Singleton metros** | A one-node metro can mean isolation, a broad municipal boundary, thin coverage, or a strict assignment threshold - four different things. The singleton report separates them by what surrounds each one. | `modelling_singleton_metros.csv` |
| **Benchmark noise** | Agreement with `Traditional MSA` is a sanity check. The benchmark cannot detect a wrong match inside the correct state, and disagreement is sometimes the model being right. | `modelling_per_traditional_msa.csv` |

## 9. Parameter Selection as Sensitivity Analysis

The chosen values are an operating point, not an optimum, and the submission should say so:

> Parameters were selected by examining nearby alternatives and choosing a point that avoided obvious pathologies while balancing metropolitan and non-metropolitan behaviour on a screened US reference subset.

The calibration evidence that supports the current values:

*   a broad (50-mile) core catchment made 21,166 of 25,385 settlements metropolitan anchors; the tight 15-mile band is what makes the catchment floor mean anything;
*   unrestricted transitive merging produced a 44-core hub spanning three countries, which is what the hub-span cap exists to refuse;
*   maximising conditional pairwise F1 selects a model that leaves 62% of the world non-metro - the metric improves as the model gives up, so it cannot be the selection criterion;
*   balanced recall on the calibration regions is the criterion instead, because shrinking the metropolitan side costs metro recall directly.

`run_modelling.py --sensitivity` moves one parameter at a time across all three stages - anchor formation, hub formation and assignment - and reports metros generated, singleton metros, coverage, held-out recall and the conditional clustering metrics for each. The table describes behaviour near the operating point; it deliberately does not nominate a winner.

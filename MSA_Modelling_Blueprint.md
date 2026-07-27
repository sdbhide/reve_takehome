# Metropolitan Statistical Area (MSA) Generation: Modelling Blueprint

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

*Note: The **Traditional MSA** column will be carried through the pipeline but is strictly excluded as an input feature. It is reserved exclusively for post-modelling US validation and benchmarking.*

## 4. Expected Outputs
The pipeline will output a categorized and labeled dataset with the following derivations:
*   **Classification:** Boolean or categorical flag indicating Metro vs. Non-Metro.
*   **Assigned Metro ID:** A unique identifier for the generated cluster.
*   **Human-Readable Metro Label:** Programmatically generated string (e.g., "Chicago-Naperville MSA").
*   **Assignment Confidence:** A continuous score evaluating the strength of a city's gravitational bind to its assigned core (based on distance and population).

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
*   Standardize geographic strings (e.g., lowercasing, stripping whitespace, handling special characters).
*   Handle missing or zero-population values (imputation or removal).
*   Verify Latitude and Longitude bounds (e.g., Lat between -90 and 90, Lon between -180 and 180).

### Stage 2: Detect Metropolitan Cores (Anchors)
*   **Local Density:** Calculate the radial population density for each city using a fixed search radius (e.g., a 15-mile Haversine distance).
*   **National Baseline:** Group by `Country` and calculate the Median Local Density and the Median Absolute Deviation (MAD) for each nation.
*   **Thresholding:** Calculate the Modified Z-Score for each city. Flag cities with a Modified Z-Score > 1 as Metropolitan Cores (`Is_Anchor = True`).

### Stage 3: Merge Related Cores
*   Identify Metropolitan Cores that exist in close physical proximity to one another (e.g., Dallas and Fort Worth, or San Francisco and Oakland).
*   Merge these adjacent cores into a single, polycentric anchor hub to prevent the artificial fracturing of continuous urban zones.

### Stage 4: Assign Surrounding Cities (Spokes)
*   Implement a Population-Weighted Gravity Model.
*   For every non-anchor city, compute the gravitational pull exerted by all nearby cores: 
    $$Gravity = rac{Population_{core} \cdot Population_{city}}{Distance^2}$$
*   Assign the city to the Metropolitan Core that exerts the maximum gravitational force.

### Stage 5: Leave Weakly Connected Cities as Non-Metro
*   Establish a minimum gravitational threshold or maximum absolute distance constraint (e.g., maximum commutable distance of 75 miles).
*   If a city's maximum gravitational pull falls below the threshold (or the nearest core is too far away), abort the assignment.
*   Tag these isolated records explicitly as "Non-Metro".

### Stage 6: Generate Labels
*   For each fully formed MSA cluster, rank the constituent cities by Population in descending order.
*   Concatenate the names of the top 1 to 3 most populous cities.
*   Append "MSA" to the string (e.g., "New York-Newark MSA") and map this label back to all cities within the cluster's ID.

### Stage 7: Evaluate and Tune the Results
*   **Validation:** Compare the US subset of our generated clusters against the `Traditional MSA` column to gauge alignment.
*   **Hyperparameter Tuning:** Iteratively tune the parameters to optimize the output:
    *   The Modified Z-score threshold (e.g., shifting from 1 to 1.5 if MSAs are too fragmented).
    *   The fixed search radius for local density.
    *   The distance/gravity cutoff for non-metro assignment.

"""The delivered CSV.

One row per record in the supplied file - all 25,410 of them - with exactly the
seven required columns:

    City, State, Latitude, Longitude, Population, Traditional MSA, Your MSA

The model works on settlement *nodes*, of which there are fewer than source
records because verified duplicates were merged. The cleaning phase's crosswalk
maps every source record to the node that represents it, so an alias inherits
the metro of the settlement it was merged into and nothing is dropped.

Latitude, longitude and population are the values as supplied; city and state
use the cleaned display form, which differs only in capitalisation.
"""

from __future__ import annotations

import pandas as pd

from msa_cleaning.model_input import FINAL_OUTPUT_COLUMNS

#: Extra columns for the analytical companion file.
DETAIL_COLUMNS: tuple[str, ...] = (
    "Source_Record_ID",
    "Model_Node_ID",
    "Country",
    "Metro_ID",
    "Metro_Classification",
    "Assignment_Confidence",
    "Distance_To_Hub_Centre_Km",
    "Core_Attraction",
    "Population_Used_For_Modelling",
    "Population_Status",
    "Record_Destination",
    "Traditional_MSA_Validation_Status",
)


def build_final_output(
    nodes: pd.DataFrame, crosswalk: pd.DataFrame, records: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (deliverable, detailed) frames, one row per source record."""
    node_columns = [
        "Model_Node_ID",
        "Metro_ID",
        "Metro_Label",
        "Metro_Classification",
        "Assignment_Confidence",
        "Distance_To_Hub_Centre_Km",
        "Core_Attraction",
        "Population_Clean",
    ]
    keyed = nodes.set_index("Model_Node_ID")[
        [column for column in node_columns if column != "Model_Node_ID"]
    ]

    # Take only what the deliverable needs from the source layer, so the node
    # join cannot collide with a same-named cleaning column.
    record_columns = [
        "Source_Record_ID",
        "City_Display",
        "State_Display",
        "Country_Display",
        "Latitude_Raw",
        "Longitude_Raw",
        "Population_Raw",
        "Traditional_MSA_Raw",
        "Population_Status",
        "Record_Destination",
        "Traditional_MSA_Validation_Status",
    ]
    joined = crosswalk[["Source_Record_ID", "Resolved_Model_Node_ID"]].merge(
        records[record_columns], on="Source_Record_ID", how="left"
    ).join(keyed, on="Resolved_Model_Node_ID")

    missing = joined["Metro_Label"].isna()
    if missing.any():
        # Cannot happen while every source record resolves to a node, but a
        # silently blank label would be worse than an explicit one.
        joined.loc[missing, "Metro_Label"] = [
            f"Non-Metro: {city}" for city in joined.loc[missing, "City_Display"]
        ]
        joined.loc[missing, "Metro_Classification"] = "Non_Metro"

    deliverable = pd.DataFrame(
        {
            "City": joined["City_Display"],
            "State": joined["State_Display"].fillna(""),
            "Latitude": pd.to_numeric(joined["Latitude_Raw"], errors="coerce"),
            "Longitude": pd.to_numeric(joined["Longitude_Raw"], errors="coerce"),
            "Population": pd.to_numeric(joined["Population_Raw"], errors="coerce")
            .astype("Int64"),
            "Traditional MSA": joined["Traditional_MSA_Raw"].fillna(""),
            "Your MSA": joined["Metro_Label"],
        }
    )[list(FINAL_OUTPUT_COLUMNS)]

    detailed = pd.DataFrame(
        {
            "Source_Record_ID": joined["Source_Record_ID"],
            "Model_Node_ID": joined["Resolved_Model_Node_ID"],
            "Country": joined["Country_Display"],
            "Metro_ID": joined["Metro_ID"],
            "Metro_Classification": joined["Metro_Classification"],
            "Assignment_Confidence": joined["Assignment_Confidence"],
            "Distance_To_Hub_Centre_Km": joined["Distance_To_Hub_Centre_Km"],
            "Core_Attraction": joined["Core_Attraction"].round(2),
            "Population_Used_For_Modelling": joined["Population_Clean"],
            "Population_Status": joined["Population_Status"],
            "Record_Destination": joined["Record_Destination"],
            "Traditional_MSA_Validation_Status": joined[
                "Traditional_MSA_Validation_Status"
            ],
        }
    )
    detailed = pd.concat([deliverable, detailed], axis=1)
    return deliverable, detailed

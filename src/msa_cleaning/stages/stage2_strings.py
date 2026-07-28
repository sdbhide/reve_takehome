"""Stage 2 - standardize city, region and country strings.

Each geographic string is carried in three forms (raw / display / match) plus two
derived matching keys used only for duplicate-candidate generation.  Country
names are canonicalised through the declared alias table so that country-level
statistics group correctly without erasing the source wording.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts
from ..normalize import (
    canonical_country,
    compact_key,
    core_key,
    display_name,
    has_administrative_name_pattern,
    match_key,
)
from ..registry import DecisionLog


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()

    for prefix, raw_column in (
        ("City", "City_Raw"),
        ("State", "State_Raw"),
        ("Country", "Country_Raw"),
    ):
        values = out[raw_column].fillna("")
        out[f"{prefix}_Display"] = values.map(display_name)
        out[f"{prefix}_Match"] = values.map(match_key)

    out["City_Match_Core"] = out["City_Raw"].fillna("").map(core_key)
    out["City_Match_Compact"] = out["City_Raw"].fillna("").map(compact_key)
    out["State_Match_Core"] = out["State_Raw"].fillna("").map(core_key)

    # ------------------------------------------------------------- countries
    out["Country_Canonical"] = out["Country_Raw"].fillna("").map(canonical_country)
    out["Country_Display"] = out["Country_Canonical"].map(display_name)
    out["Country_Match"] = out["Country_Canonical"]
    out["Ambiguous_Country_Name"] = (
        out["Country_Match"] != out["Country_Raw"].fillna("").map(match_key)
    ).to_numpy()

    country_map = (
        out.groupby(["Country_Raw", "Country_Canonical"], dropna=False)
        .size()
        .reset_index(name="records")
        .sort_values(["Country_Canonical", "records"], ascending=[True, False])
    )
    country_map["alias_applied"] = (
        country_map["Country_Raw"].fillna("").map(match_key)
        != country_map["Country_Canonical"]
    )
    country_map["spellings_for_canonical"] = country_map.groupby("Country_Canonical")[
        "Country_Raw"
    ].transform("size")
    artifacts.output("country_canonical_map.csv", country_map)

    # ------------------------------------------------------- regions / cities
    out["Missing_Administrative_Region"] = out["Missing_State"].to_numpy()
    region_repeats_city = (
        (out["State_Match_Core"] == out["City_Match_Core"])
        & (out["City_Match_Core"] != "")
    ).to_numpy()
    out["Region_Repeats_City"] = region_repeats_city
    out["Administrative_Name_Pattern"] = (
        out["City_Raw"].fillna("").map(has_administrative_name_pattern).to_numpy()
    )
    out["Nonstandard_Administrative_Level"] = (
        region_repeats_city | out["Administrative_Name_Pattern"]
    )
    out["City_Name_Normalized"] = (out["City_Match"] != "").to_numpy()
    out["Region_Name_Normalized"] = (out["State_Match"] != "").to_numpy()
    out["Country_Name_Normalized"] = (out["Country_Match"] != "").to_numpy()
    out["Ambiguous_Region_Name"] = np.zeros(len(out), dtype=bool)

    # Regions whose normalized name appears under more than one country are
    # ambiguous for joining purposes (e.g. "georgia").
    region_counts = (
        out.loc[out["State_Match"] != ""]
        .groupby("State_Match")["Country_Match"]
        .nunique()
    )
    ambiguous_regions = set(region_counts[region_counts > 1].index)
    out["Ambiguous_Region_Name"] = out["State_Match"].isin(ambiguous_regions).to_numpy()

    unresolved = out.loc[
        out["Missing_Administrative_Region"]
        | out["Ambiguous_Region_Name"]
        | out["Ambiguous_Country_Name"],
        [
            "Source_Record_ID",
            "City_Raw",
            "State_Raw",
            "Country_Raw",
            "Country_Canonical",
            "Missing_Administrative_Region",
            "Ambiguous_Region_Name",
            "Ambiguous_Country_Name",
        ],
    ]
    artifacts.report("unresolved_geographic_names.csv", unresolved)

    aliased = int(out["Ambiguous_Country_Name"].sum())
    collapsed = country_map.loc[
        country_map["spellings_for_canonical"] > 1, "Country_Canonical"
    ].unique()
    log.record(
        stage=2,
        rule_id="S2.04",
        decision=(
            f"{aliased} record(s) had their country name canonicalised; "
            f"{len(collapsed)} canonical countries were represented by more than "
            "one source spelling."
        ),
        rationale=(
            "Country grouping drives national baselines, so variants such as "
            "'czech republic'/'czechia' must not create two countries. Source "
            "wording is preserved in Country_Raw."
        ),
        rows_affected=aliased,
    )
    log.record(
        stage=2,
        rule_id="S2.01",
        decision="Display names title-cased; matching keys diacritic-folded.",
        rationale=(
            "Display values are used for metro labels, matching values for joins "
            "and duplicate detection. Names are never translated and diacritics "
            "are never removed from the display form."
        ),
        rows_affected=len(out),
    )
    return out

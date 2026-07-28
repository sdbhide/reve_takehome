"""Stage 7 - assess country-level sample support and comparability.

A country represented by 7,484 settlements and one represented by 3 are not
statistically equivalent.  This stage measures how much *sample* each country
provides, so the modelling phase knows where country-relative thresholds are
stable.

The tier is deliberately named "sample support" rather than "coverage": it
counts records, and cannot say how completely the source represents a country's
real settlement system.  That would need an external denominator and belongs to
a later enrichment layer.  Weak sample support lowers confidence; it never
implies a country is rural or poorly urbanised.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..io_utils import Artifacts
from ..registry import DecisionLog

TIER_INSUFFICIENT = "Insufficient_For_Country_Relative_Statistics"


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()
    grouped = out.groupby("Country_Match")

    profile = pd.DataFrame(
        {
            "records": grouped.size(),
            "model_eligible_records": grouped["Coordinate_Eligible_For_Model"].sum(),
            "positive_population_records": grouped["Population_Eligible_For_Model"].sum(),
            "unknown_population_records": grouped["Population_Unknown"].sum(),
            "missing_region_records": grouped["Missing_Administrative_Region"].sum(),
            "low_precision_records": grouped["Low_Coordinate_Precision"].sum(),
            "duplicate_candidate_records": grouped["Duplicate_Candidate"].sum(),
            "alias_records": grouped["Alias_Record"].sum(),
            "population_sum": grouped["Population_Clean"].sum(),
            "population_median": grouped["Population_Clean"].median(),
            "population_max": grouped["Population_Clean"].max(),
        }
    ).reset_index(names="country")

    profile["positive_population_share"] = _share(
        profile["positive_population_records"], profile["records"]
    )
    profile["unknown_population_share"] = _share(
        profile["unknown_population_records"], profile["records"]
    )
    profile["missing_region_share"] = _share(
        profile["missing_region_records"], profile["records"]
    )
    profile["low_precision_share"] = _share(
        profile["low_precision_records"], profile["records"]
    )
    profile["duplicate_candidate_share"] = _share(
        profile["duplicate_candidate_records"], profile["records"]
    )
    profile["model_eligible_share"] = _share(
        profile["model_eligible_records"], profile["records"]
    )

    profile["Country_Sample_Support_Tier"] = [
        _tier(int(records), config) for records in profile["records"]
    ]
    profile["Country_Sparse_Sample"] = (
        profile["records"] < config.country_relative_stats_min_records
    )
    profile["Country_High_Zero_Population_Rate"] = (
        profile["unknown_population_share"] > config.country_high_zero_population_rate
    )
    profile["Country_Low_Coordinate_Precision"] = (
        profile["low_precision_share"] > config.country_low_precision_rate
    )
    profile["Country_Relative_Statistics_Eligible"] = (
        profile["positive_population_records"]
        >= config.country_relative_stats_min_records
    )
    profile = profile.sort_values("records", ascending=False)

    country_columns = [
        "Country_Sample_Support_Tier",
        "Country_Sparse_Sample",
        "Country_High_Zero_Population_Rate",
        "Country_Low_Coordinate_Precision",
        "Country_Relative_Statistics_Eligible",
    ]
    lookup = profile.set_index("country")[country_columns]
    joined = out[["Country_Match"]].join(lookup, on="Country_Match")
    for column in country_columns:
        out[column] = joined[column].to_numpy()

    artifacts.output("country_sample_support_profile.csv", profile)
    artifacts.report(
        "countries_requiring_special_validation.csv",
        profile.loc[
            profile["Country_Sparse_Sample"]
            | profile["Country_High_Zero_Population_Rate"]
            | profile["Country_Low_Coordinate_Precision"],
            [
                "country",
                "records",
                "Country_Sample_Support_Tier",
                "unknown_population_share",
                "low_precision_share",
                "model_eligible_share",
            ],
        ],
    )

    ineligible = int((~profile["Country_Relative_Statistics_Eligible"]).sum())
    log.record(
        stage=7,
        rule_id="S7.04",
        decision=(
            f"{ineligible} of {len(profile)} countries lack the "
            f"{config.country_relative_stats_min_records} positive-population "
            "records needed for country-relative statistics."
        ),
        rationale=(
            "Median and MAD-based thresholds are unstable on small samples, so the "
            "modelling phase must fall back to absolute thresholds for these "
            "countries rather than declaring small towns to be national outliers."
        ),
        rows_affected=int((~out["Country_Relative_Statistics_Eligible"]).sum()),
    )
    log.record(
        stage=7,
        rule_id="S7.01",
        decision="No country was removed for weak coverage.",
        rationale=(
            "Roadmap Stage 7 exit criteria: coverage weakness is recorded as "
            "context for interpreting results, not as grounds for exclusion."
        ),
        rows_affected=0,
    )
    return out


def _share(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    return (numerator.astype(float) / denominator.replace(0, np.nan)).round(4)


def _tier(records: int, config: CleaningConfig) -> str:
    for name, minimum in config.sample_support_tiers:
        if records >= minimum:
            return name
    return TIER_INSUFFICIENT

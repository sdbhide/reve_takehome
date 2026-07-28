"""Stage 3 - assess population quality.

Population is the mass variable for the whole model, so this stage decides only
one thing: when a population value may safely represent settlement mass.  Nothing
is imputed.  Zero is treated as unknown, and values that look like administrative
totals are identified before they can inflate a metropolitan core.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..geo import distance_to_grid_degrees, haversine_km
from ..io_utils import Artifacts
from ..normalize import decimal_places
from ..reference import (
    ADMIN_CLASS_CITY_REGION,
    ADMIN_CLASS_NONE,
    ADMIN_CLASS_PURE_REGION,
    ADMIN_CLASS_UNRESOLVED,
    ADMINISTRATIVE_UNIT_OVERRIDES,
)
from ..registry import DecisionLog

STATUS_VALID = "Valid_Positive"
STATUS_ZERO = "Zero_Reported"
STATUS_MISSING = "Missing"
STATUS_INVALID = "Invalid"
STATUS_ADMIN = "Suspected_Administrative_Total"


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()
    population = out["Population_Numeric"]

    invalid = (out["Invalid_Population_Type"] | out["Negative_Population"]).to_numpy()
    missing = out["Missing_Population"].to_numpy() & ~invalid
    zero = (population.fillna(-1) == 0).to_numpy() & ~invalid & ~missing
    valid = (population.fillna(-1) > 0).to_numpy() & ~invalid

    status = np.full(len(out), STATUS_VALID, dtype=object)
    status[zero] = STATUS_ZERO
    status[missing] = STATUS_MISSING
    status[invalid] = STATUS_INVALID

    out["Population_Zero"] = zero
    out["Population_Unknown"] = zero | missing | invalid

    # -------------------------------------------- administrative unit taxonomy
    on_round_grid = _on_round_grid(out, config)
    coarse = _coarse_coordinates(out, config)
    large = population.fillna(0).to_numpy() >= config.admin_total_min_population
    # Name evidence, or a record sitting on a round coordinate grid node while
    # also repeating its region name or carrying a rounded coordinate, only
    # makes a record a *candidate*: the classification below decides what it is.
    candidate = out["Administrative_Name_Pattern"].to_numpy() & large
    candidate |= on_round_grid & large & (out["Region_Repeats_City"].to_numpy() | coarse)
    candidate &= valid

    unit_class, rationale = _classify_administrative_units(out, candidate, config)
    out["Administrative_Unit_Class"] = unit_class
    out["Administrative_Unit_Rationale"] = rationale
    out["Administrative_Unit_Candidate"] = candidate
    out["Boundary_Definition_Warning"] = unit_class == ADMIN_CLASS_CITY_REGION
    out["Population_On_Round_Grid"] = on_round_grid

    # The roadmap's flag name is kept, but it now means "this record's
    # population describes an administrative area rather than a settlement",
    # which a declared metro-relevant city-region is not.
    admin_total = np.isin(unit_class, [ADMIN_CLASS_PURE_REGION, ADMIN_CLASS_UNRESOLVED])
    status[admin_total] = STATUS_ADMIN
    out["Population_Possible_Administrative_Total"] = admin_total

    # ------------------------------------------------------ extreme values
    out["Population_Extreme"] = _extreme_mask(out, config, valid)

    # ------------------------------------------------- cleaned value + status
    cleaned = population.astype("Float64")
    cleaned[~valid] = pd.NA
    out["Population_Clean"] = cleaned
    out["Population_Status"] = status
    out["Population_Precision_Digits"] = _trailing_zero_precision(population)

    # Stage 5 may downgrade these two; they are initialised here so the column
    # set is stable regardless of how many duplicate candidates exist.
    out["Population_Possible_Duplicate"] = np.zeros(len(out), dtype=bool)
    out["Population_Possible_Nested_Geography"] = np.zeros(len(out), dtype=bool)
    out["Population_Eligible_For_Model"] = valid & ~admin_total

    # ------------------------------------------------------------- reporting
    artifacts.report("population_quality_report.csv", _status_report(out))
    country_profile = _country_profile(out)
    artifacts.report("population_country_diagnostics.csv", country_profile)
    artifacts.report("population_extreme_review.csv", _extreme_table(out))

    log.record(
        stage=3,
        rule_id="S3.01",
        decision=(
            f"{int(zero.sum())} zero-population record(s) treated as unknown, not "
            "as literal zero."
        ),
        rationale=(
            "Roadmap 3 default treatment: keep the record, exclude it from anchor "
            "detection and local mass, still allow geographic assignment, and do "
            "not impute a national median."
        ),
        rows_affected=int(zero.sum()),
    )
    log.record(
        stage=3,
        rule_id="S3.04",
        decision=(
            f"{int(candidate.sum())} administratively suspicious record(s) "
            "classified: "
            + ", ".join(
                f"{int((unit_class == name).sum())} {name}"
                for name in (
                    ADMIN_CLASS_PURE_REGION,
                    ADMIN_CLASS_CITY_REGION,
                    ADMIN_CLASS_UNRESOLVED,
                )
            )
            + f", {int((candidate & (unit_class == ADMIN_CLASS_NONE)).sum())} "
            "returned to ordinary settlements."
        ),
        rationale=(
            "Name patterns and rounded coordinates raise candidates; the class "
            "is decided by declared overrides and by the settlement structure "
            f"within {config.admin_structure_km:.0f} km. A pure region total "
            "loses anchor and mass eligibility, a declared city-region keeps "
            "both with a boundary-definition warning, and an unresolved unit "
            "follows the conservative default until reviewed."
        ),
        rows_affected=int(candidate.sum()),
    )
    log.record(
        stage=3,
        rule_id="S3.02",
        decision="No population imputation performed.",
        rationale=(
            "Roadmap 3 imputation policy: imputation is deferred from the first "
            "cleaning pass and would require its own confidence flag and "
            "sensitivity analysis."
        ),
        rows_affected=int(out["Population_Unknown"].sum()),
    )
    return out


# --------------------------------------------------------------------- helpers
def _on_round_grid(frame: pd.DataFrame, config: CleaningConfig) -> np.ndarray:
    latitude = frame["Latitude_Numeric"].to_numpy(dtype=float)
    longitude = frame["Longitude_Numeric"].to_numpy(dtype=float)
    tolerance = config.centroid_grid_tolerance_degrees
    grid = config.centroid_grid_degrees
    with np.errstate(invalid="ignore"):
        near_lat = distance_to_grid_degrees(latitude, grid) <= tolerance
        near_lon = distance_to_grid_degrees(longitude, grid) <= tolerance
    return np.nan_to_num(near_lat & near_lon, nan=False).astype(bool)


def _classify_administrative_units(
    frame: pd.DataFrame, candidate: np.ndarray, config: CleaningConfig
) -> tuple[np.ndarray, np.ndarray]:
    """Sort administratively suspicious records into the Stage 3 taxonomy.

    A broad municipal population is not disqualifying on its own: a
    consolidated municipality or capital district can be the only record
    representing a major metropolitan anchor.  The evidence used, in order:

    1. an explicit administrative name ("estado de", "... province");
    2. a declared decision in ``ADMINISTRATIVE_UNIT_OVERRIDES``;
    3. the settlement structure around the coordinate - a record already
       surrounded by at least its own population is an ordinary city inside a
       metro, while one with no neighbouring population at all is a
       territorial centroid;
    4. otherwise the record stays ``Unresolved_Geographic_Unit`` for review.
    """
    unit_class = np.full(len(frame), ADMIN_CLASS_NONE, dtype=object)
    rationale = np.full(len(frame), "", dtype=object)
    if not candidate.any():
        return unit_class, rationale

    latitude = frame["Latitude_Numeric"].to_numpy(dtype=float)
    longitude = frame["Longitude_Numeric"].to_numpy(dtype=float)
    population = frame["Population_Numeric"].fillna(0).to_numpy(dtype=float)
    countries = frame["Country_Match"].to_numpy()
    cities = frame["City_Match"].to_numpy()
    name_pattern = frame["Administrative_Name_Pattern"].to_numpy()

    for position in np.flatnonzero(candidate):
        override = ADMINISTRATIVE_UNIT_OVERRIDES.get(
            (countries[position], cities[position])
        )
        if override is not None:
            unit_class[position], rationale[position] = override
            continue
        if name_pattern[position]:
            unit_class[position] = ADMIN_CLASS_PURE_REGION
            rationale[position] = "Name explicitly denotes an administrative unit."
            continue

        distances = haversine_km(
            latitude[position], longitude[position], latitude, longitude
        )
        near = (
            (np.nan_to_num(distances, nan=np.inf) <= config.admin_structure_km)
            & (countries == countries[position])
        )
        near[position] = False
        neighbour_population = float(population[near].sum())

        if neighbour_population >= (
            config.admin_embedded_population_ratio * population[position]
        ):
            unit_class[position] = ADMIN_CLASS_NONE
            rationale[position] = (
                f"Embedded in {neighbour_population:,.0f} people of neighbouring "
                f"settlement within {config.admin_structure_km:.0f} km; this is a "
                "municipality inside a metro, not a regional total."
            )
        elif neighbour_population == 0.0:
            unit_class[position] = ADMIN_CLASS_PURE_REGION
            rationale[position] = (
                f"No neighbouring population at all within "
                f"{config.admin_structure_km:.0f} km; the coordinate is a "
                "territorial centroid rather than a settlement."
            )
        else:
            unit_class[position] = ADMIN_CLASS_UNRESOLVED
            rationale[position] = (
                f"Administratively suspicious but supported by "
                f"{neighbour_population:,.0f} nearby people; needs review before "
                "its population is trusted or discarded."
            )
    return unit_class, rationale


def _coarse_coordinates(frame: pd.DataFrame, config: CleaningConfig) -> np.ndarray:
    """Coordinates rounded to at most ``low_precision_max_decimals`` places."""
    latitude = frame["Latitude_Numeric"].map(decimal_places).to_numpy()
    longitude = frame["Longitude_Numeric"].map(decimal_places).to_numpy()
    return np.minimum(latitude, longitude) <= config.low_precision_max_decimals


def _extreme_mask(
    frame: pd.DataFrame, config: CleaningConfig, valid: np.ndarray
) -> np.ndarray:
    population = frame["Population_Numeric"].where(pd.Series(valid, index=frame.index))
    extreme = np.zeros(len(frame), dtype=bool)
    if valid.any():
        top_global = population.nlargest(config.population_global_review_top_n).index
        extreme[frame.index.get_indexer(top_global)] = True

        ranks = population.groupby(frame["Country_Match"]).rank(
            ascending=False, method="first"
        )
        extreme |= (ranks <= config.population_country_review_top_n).fillna(False).to_numpy()

        logged = np.log10(population.astype(float).to_numpy(), where=valid,
                          out=np.full(len(frame), np.nan))
        series = pd.Series(logged, index=frame.index)
        grouped = series.groupby(frame["Country_Match"])
        median = grouped.transform("median")
        mad = grouped.transform(lambda s: (s - s.median()).abs().median())
        counts = grouped.transform("size")
        with np.errstate(divide="ignore", invalid="ignore"):
            modified_z = 0.6745 * (series - median) / mad.replace(0.0, np.nan)
        eligible = counts >= config.population_min_country_n_for_stats
        extreme |= (
            (modified_z.abs() >= config.population_modified_z_threshold) & eligible
        ).fillna(False).to_numpy()
    return extreme & valid


def _trailing_zero_precision(population: pd.Series) -> pd.Series:
    """Apparent rounding of the estimate, as a power of ten (Roadmap Stage 3)."""

    def digits(value: float) -> int:
        if pd.isna(value) or value <= 0:
            return 0
        number = int(value)
        power = 0
        while number % 10 == 0 and power < 9:
            number //= 10
            power += 1
        return power

    return population.map(digits).astype("Int64")


def _status_report(frame: pd.DataFrame) -> pd.DataFrame:
    counts = frame["Population_Status"].value_counts(dropna=False).rename_axis(
        "population_status"
    ).reset_index(name="records")
    counts["share"] = (counts["records"] / len(frame)).round(4)
    flags = pd.DataFrame(
        [
            {
                "population_status": flag,
                "records": int(frame[flag].sum()),
                "share": round(float(frame[flag].mean()), 4),
            }
            for flag in (
                "Population_Zero",
                "Population_Unknown",
                "Population_Extreme",
                "Administrative_Unit_Candidate",
                "Population_Possible_Administrative_Total",
                "Boundary_Definition_Warning",
                "Population_Eligible_For_Model",
            )
        ]
    )
    return pd.concat([counts, flags], ignore_index=True)


def _country_profile(frame: pd.DataFrame) -> pd.DataFrame:
    grouped = frame.groupby("Country_Match")
    profile = pd.DataFrame(
        {
            "records": grouped.size(),
            "positive_population_records": grouped["Population_Eligible_For_Model"].sum(),
            "unknown_population_records": grouped["Population_Unknown"].sum(),
            "population_sum": grouped["Population_Clean"].sum(),
            "population_median": grouped["Population_Clean"].median(),
            "population_p90": grouped["Population_Clean"].quantile(0.9),
            "population_max": grouped["Population_Clean"].max(),
            "admin_total_records": grouped[
                "Population_Possible_Administrative_Total"
            ].sum(),
        }
    ).reset_index(names="country")
    profile["unknown_population_share"] = (
        profile["unknown_population_records"] / profile["records"]
    ).round(4)
    return profile.sort_values("records", ascending=False)


def _extreme_table(frame: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "Source_Record_ID",
        "City_Display",
        "State_Display",
        "Country_Display",
        "Latitude_Numeric",
        "Longitude_Numeric",
        "Population_Raw",
        "Population_Status",
        "Population_Extreme",
        "Administrative_Unit_Class",
        "Administrative_Unit_Rationale",
        "Population_Possible_Administrative_Total",
        "Population_On_Round_Grid",
        "Region_Repeats_City",
        "Administrative_Name_Pattern",
    ]
    table = frame.loc[
        frame["Population_Extreme"] | frame["Administrative_Unit_Candidate"],
        columns,
    ].copy()
    return table.sort_values(
        "Population_Raw",
        key=lambda s: pd.to_numeric(s, errors="coerce").fillna(-1.0),
        ascending=False,
    )

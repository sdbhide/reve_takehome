"""Stage 4 - validate coordinates and geographic plausibility.

Distance is the backbone of the model, so this stage decides which records may
take part in distance calculations at all, and marks the ones whose position is
too coarse or too suspicious to anchor a metro.  Coordinates are never moved:
corrections would require a documented external source.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..geo import (
    country_centroid_distances,
    distance_to_grid_degrees,
    in_latitude_bounds,
    in_longitude_bounds,
)
from ..io_utils import Artifacts
from ..normalize import decimal_places
from ..reference import WIDE_TERRITORY_COUNTRIES
from ..registry import DecisionLog

PRECISION_HIGH = "High"
PRECISION_MEDIUM = "Medium"
PRECISION_LOW = "Low"
PRECISION_UNUSABLE = "Unusable"


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()
    latitude = out["Latitude_Numeric"].to_numpy(dtype=float)
    longitude = out["Longitude_Numeric"].to_numpy(dtype=float)

    present = np.isfinite(latitude) & np.isfinite(longitude)
    with np.errstate(invalid="ignore"):
        lat_ok = present & in_latitude_bounds(latitude)
        lon_ok = present & in_longitude_bounds(longitude)
    zero_zero = present & (latitude == 0.0) & (longitude == 0.0)

    out["Invalid_Latitude"] = np.isfinite(latitude) & ~in_latitude_bounds(
        np.nan_to_num(latitude)
    )
    out["Invalid_Longitude"] = np.isfinite(longitude) & ~in_longitude_bounds(
        np.nan_to_num(longitude)
    )
    out["Missing_Coordinates"] = ~present
    out["Zero_Zero_Coordinates"] = zero_zero

    usable = lat_ok & lon_ok & ~zero_zero
    out["Coordinate_Eligible_For_Model"] = usable
    out["Latitude_Clean"] = np.where(usable, latitude, np.nan)
    out["Longitude_Clean"] = np.where(usable, longitude, np.nan)

    # ----------------------------------------------------------- precision
    lat_decimals = out["Latitude_Numeric"].map(decimal_places).to_numpy()
    lon_decimals = out["Longitude_Numeric"].map(decimal_places).to_numpy()
    decimals = np.minimum(lat_decimals, lon_decimals)
    out["Coordinate_Decimal_Places"] = decimals
    out["Low_Coordinate_Precision"] = usable & (
        decimals <= config.low_precision_max_decimals
    )

    precision = np.full(len(out), PRECISION_UNUSABLE, dtype=object)
    precision[usable] = PRECISION_HIGH
    precision[usable & (decimals <= config.medium_precision_max_decimals)] = (
        PRECISION_MEDIUM
    )
    precision[usable & (decimals <= config.low_precision_max_decimals)] = PRECISION_LOW
    out["Coordinate_Precision_Status"] = precision

    # ------------------------------------------------- exact duplicate coords
    coordinate_key = pd.Series(
        [
            f"{lat:.6f}|{lon:.6f}" if ok else ""
            for lat, lon, ok in zip(latitude, longitude, usable)
        ],
        index=out.index,
    )
    duplicated = coordinate_key.duplicated(keep=False) & (coordinate_key != "")
    out["Exact_Coordinate_Duplicate"] = duplicated.to_numpy()
    out["Coordinate_Key"] = coordinate_key

    # --------------------------------------------------- centroid suspicion
    with np.errstate(invalid="ignore"):
        on_grid = (
            distance_to_grid_degrees(latitude, config.centroid_grid_degrees)
            <= config.centroid_grid_tolerance_degrees
        ) & (
            distance_to_grid_degrees(longitude, config.centroid_grid_degrees)
            <= config.centroid_grid_tolerance_degrees
        )
    on_grid = np.nan_to_num(on_grid, nan=False).astype(bool) & usable
    big = out["Population_Numeric"].fillna(0).to_numpy() >= config.admin_total_min_population
    coarse = out["Low_Coordinate_Precision"].to_numpy()
    # Landing near a grid node is not by itself suspicious: a five-decimal
    # coordinate is a surveyed point that happens to be close to a round number
    # (Surabaya, Tijuana). A centroid also looks *rounded*, repeats its region
    # name, or is explicitly named as an administrative unit.
    out["Possible_Region_Centroid"] = on_grid & (
        out["Administrative_Name_Pattern"].to_numpy()
        | out["Region_Repeats_City"].to_numpy()
        | (coarse & big)
    )

    # -------------------------------------------- country plausibility screen
    # A weak sanity screen, not boundary validation: it compares each record
    # with the median coordinate of its own country and skips countries with
    # dispersed territories entirely. Zero flags here does not mean country
    # assignments were verified.
    out["Country_Centroid_Plausibility_Flag"] = _country_outliers(out, config)
    out["Possible_Region_Mismatch"] = np.zeros(len(out), dtype=bool)

    # ------------------------------------------------------------- reporting
    artifacts.report("coordinate_quality_report.csv", _quality_report(out))
    artifacts.report(
        "coordinate_low_precision.csv",
        _subset(out, out["Low_Coordinate_Precision"].to_numpy()),
    )
    artifacts.output(
        "exact_coordinate_duplicates.csv",
        _subset(out, out["Exact_Coordinate_Duplicate"].to_numpy()).sort_values(
            "Coordinate_Key"
        ),
    )
    artifacts.report(
        "geographic_mismatch_review.csv",
        _subset(
            out,
            (out["Country_Centroid_Plausibility_Flag"] | out["Possible_Region_Centroid"]).to_numpy(),
        ),
    )

    log.record(
        stage=4,
        rule_id="S4.05",
        decision=(
            f"{int(duplicated.sum())} record(s) share an exact coordinate with "
            "another record."
        ),
        rationale=(
            "Co-location is a duplicate *candidate*, not proof of duplication; "
            "Stage 5 classifies each group and never merges on coordinates alone."
        ),
        rows_affected=int(duplicated.sum()),
    )
    log.record(
        stage=4,
        rule_id="S4.07",
        decision=(
            f"{int(out['Possible_Region_Centroid'].sum())} record(s) flagged as "
            "possible administrative centroids."
        ),
        rationale=(
            "Their coordinates fall on a round "
            f"{config.centroid_grid_degrees}-degree grid node while carrying a "
            "large population or an administrative name - a settlement is very "
            "unlikely to sit exactly on such a node."
        ),
        rows_affected=int(out["Possible_Region_Centroid"].sum()),
    )
    log.record(
        stage=4,
        rule_id="S4.01",
        decision="No coordinate was corrected or moved.",
        rationale=(
            "Roadmap 4: a correction requires a documented source or a clear "
            "deterministic rule; neither is available in this version."
        ),
        rows_affected=0,
    )
    return out


# --------------------------------------------------------------------- helpers
def _country_outliers(frame: pd.DataFrame, config: CleaningConfig) -> np.ndarray:
    """Cheap screen for records far from the centre of their stated country."""
    flags = np.zeros(len(frame), dtype=bool)
    latitude = frame["Latitude_Clean"].to_numpy(dtype=float)
    longitude = frame["Longitude_Clean"].to_numpy(dtype=float)
    for country, positions in frame.groupby("Country_Match").indices.items():
        if country in WIDE_TERRITORY_COUNTRIES:
            continue
        if len(positions) < config.country_outlier_min_records:
            continue
        distances, _, _ = country_centroid_distances(
            latitude[positions], longitude[positions]
        )
        finite = np.isfinite(distances)
        if finite.sum() < config.country_outlier_min_records:
            continue
        spread = float(np.nanpercentile(distances[finite], 95))
        threshold = max(
            config.country_outlier_min_km, config.country_outlier_spread_multiple * spread
        )
        flags[positions[np.nan_to_num(distances, nan=0.0) > threshold]] = True
    return flags


def _quality_report(frame: pd.DataFrame) -> pd.DataFrame:
    checks = (
        "Missing_Coordinates",
        "Invalid_Latitude",
        "Invalid_Longitude",
        "Zero_Zero_Coordinates",
        "Exact_Coordinate_Duplicate",
        "Low_Coordinate_Precision",
        "Possible_Region_Centroid",
        "Country_Centroid_Plausibility_Flag",
        "Coordinate_Eligible_For_Model",
    )
    rows = [
        {
            "check": check,
            "records": int(frame[check].sum()),
            "share": round(float(frame[check].mean()), 4),
        }
        for check in checks
    ]
    precision = (
        frame["Coordinate_Precision_Status"]
        .value_counts()
        .rename_axis("check")
        .reset_index(name="records")
    )
    precision["check"] = "Precision_" + precision["check"].astype(str)
    precision["share"] = (precision["records"] / len(frame)).round(4)
    return pd.concat([pd.DataFrame(rows), precision], ignore_index=True)


def _subset(frame: pd.DataFrame, mask: np.ndarray) -> pd.DataFrame:
    columns = [
        "Source_Record_ID",
        "City_Display",
        "State_Display",
        "Country_Display",
        "Latitude_Numeric",
        "Longitude_Numeric",
        "Coordinate_Decimal_Places",
        "Coordinate_Precision_Status",
        "Coordinate_Key",
        "Population_Raw",
        "Population_Status",
        "Exact_Coordinate_Duplicate",
        "Possible_Region_Centroid",
        "Country_Centroid_Plausibility_Flag",
    ]
    return frame.loc[mask, [c for c in columns if c in frame.columns]].copy()

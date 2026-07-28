"""Blueprint Stage 2 - identify candidate metropolitan cores.

A core is not simply a big city.  It is a settlement that carries enough of its
own population *or* sits at the centre of enough surrounding population, and
that is not standing in the shadow of a much stronger neighbour.  National
statistics supply context but never decide the question on their own.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import ModellingConfig
from ..spatial import neighbourhood_sums, strongest_neighbour


def run(nodes: pd.DataFrame, config: ModellingConfig) -> pd.DataFrame:
    out = nodes.copy()
    latitudes = out["Latitude_Clean"].to_numpy(dtype=float)
    longitudes = out["Longitude_Clean"].to_numpy(dtype=float)
    populations = out["Population_Clean"].fillna(0.0).to_numpy(dtype=float)
    contributes = out["Eligible_For_Local_Mass"].to_numpy(dtype=bool)

    # ------------------------------------------------- local population mass
    # Deliberately not restricted by country: the objective is a border-agnostic
    # model, so a settlement across a national border still contributes mass.
    aggregates = neighbourhood_sums(
        latitudes,
        longitudes,
        weights=populations,
        contributes=contributes,
        radius_km=config.local_mass_radius_km,
        band_radii_km=config.local_mass_band_km,
        decay_km=config.local_mass_decay_km,
    )
    for miles_band, values in zip(config.local_mass_band_miles, aggregates["band_sums"]):
        out[f"Local_Mass_{int(miles_band)}mi"] = values
    out["Local_Mass_Decay"] = aggregates["decay_sum"]
    out["Neighbour_Count"] = aggregates["neighbour_count"]

    catchment = out[f"Local_Mass_{int(config.core_catchment_band_miles)}mi"].to_numpy()

    # ---------------------------------------------------- regional prominence
    # 1.0 means nothing nearby is larger; 0.1 means a neighbour is ten times
    # this city's size, which makes it a secondary centre rather than an anchor.
    # The shadow radius is its own parameter: how far a larger city's dominance
    # reaches is a different question from how far its population counts as
    # local mass, even though both default to 50 miles here.
    strongest = strongest_neighbour(
        latitudes,
        longitudes,
        weights=populations,
        contributes=contributes,
        radius_km=config.prominence_radius_km,
    )
    own = np.where(contributes, populations, 0.0)
    out["Strongest_Neighbour_Population"] = strongest
    out["Regional_Prominence"] = np.where(
        np.maximum(strongest, own) > 0,
        own / np.maximum(np.maximum(strongest, own), 1.0),
        0.0,
    )

    # ------------------------------------------------------ absolute floors
    meets_population = populations >= config.min_core_population
    meets_catchment = catchment >= config.min_core_catchment
    out["Meets_Core_Population_Floor"] = meets_population
    out["Meets_Core_Catchment_Floor"] = meets_catchment
    out["Meets_Core_Minimum"] = meets_population | meets_catchment

    # ------------------------------------------------ country-relative context
    out["Country_Population_Percentile"] = _country_percentile(
        out, "Population_Clean", contributes
    )
    out["Country_Local_Mass_Percentile"] = _country_percentile(
        out, "Local_Mass_Decay", contributes
    )

    # ------------------------------------------------------- anchor score
    population_component = _log_scale(populations, config.population_reference)
    mass_component = _log_scale(
        out["Local_Mass_Decay"].to_numpy(), config.local_mass_reference
    )
    prominence_component = out["Regional_Prominence"].to_numpy()
    country_component = np.where(
        out["Country_Relative_Statistics_Eligible"].to_numpy(),
        0.5
        * (
            out["Country_Population_Percentile"].fillna(0.0).to_numpy()
            + out["Country_Local_Mass_Percentile"].fillna(0.0).to_numpy()
        ),
        # Without enough national sample, fall back on the absolute signal
        # rather than declaring a small town a national outlier.
        population_component,
    )

    # Prominence discounts rather than rewards. An isolated hamlet is in
    # nobody's shadow, so an additive prominence term would hand it the same
    # bonus as Tokyo; as a multiplier it leaves size to carry the score and only
    # demotes cities standing next to something much larger.
    shadow_factor = np.clip(
        prominence_component / config.prominence_full_credit,
        config.min_shadow_factor,
        1.0,
    )
    base_score = (
        config.weight_population * population_component
        + config.weight_local_mass * mass_component
        + config.weight_country_rank * country_component
    )

    out["Anchor_Score_Population"] = population_component
    out["Anchor_Score_Local_Mass"] = mass_component
    out["Anchor_Score_Prominence"] = prominence_component
    out["Anchor_Score_Country_Rank"] = country_component
    out["Anchor_Score_Base"] = base_score
    out["Anchor_Shadow_Factor"] = shadow_factor
    out["Anchor_Score"] = base_score * shadow_factor

    out["Is_Metro_Core"] = (
        out["Eligible_For_Anchor_Detection"].to_numpy()
        & out["Meets_Core_Minimum"].to_numpy()
        & (out["Anchor_Score"].to_numpy() >= config.anchor_score_threshold)
    )
    return out


def _log_scale(values: np.ndarray, reference: float) -> np.ndarray:
    """Map a heavy-tailed magnitude onto 0-1 without letting outliers dominate."""
    scaled = np.log10(1.0 + np.maximum(values, 0.0)) / np.log10(1.0 + reference)
    return np.clip(scaled, 0.0, 1.0)


def _country_percentile(
    frame: pd.DataFrame, column: str, eligible: np.ndarray
) -> pd.Series:
    values = frame[column].where(pd.Series(eligible, index=frame.index))
    return values.groupby(frame["Country_Match"]).rank(pct=True)

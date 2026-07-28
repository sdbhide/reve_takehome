"""Blueprint Stages 4 and 5 - assign spokes, or declare a city non-metro.

Every assignment-eligible node is pulled towards each hub within commuting
range by

    Attraction = CoreMass / Distance^2

where ``Distance`` is measured to the hub's population-weighted *centre*, not to
any particular core.  For a monocentric hub the two are the same point; for a
polycentric one the centre sits between the cores and may be no city at all,
which is why the recorded field is named ``Distance_To_Hub_Centre_Km``.  A
settlement close to an outer core of an elongated hub is therefore scored on a
longer distance than the one it would actually commute - a known limitation,
recorded in the README rather than hidden behind a friendlier field name.

The node joins the hub that pulls hardest.  The spoke's own population is not in the
expression: it is constant across every candidate hub so it cannot change the
winner, and including it would score every unknown-population settlement at
zero - exactly the records the cleaning phase preserved so they could still be
placed geographically.

Stage 5 is the same computation seen from the other side: a city whose strongest
pull is too weak, or whose nearest hub is beyond the maximum commutable
distance, is left as its own non-metro entity.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import ModellingConfig
from ..spatial import strongest_targets

CLASSIFICATION_CORE = "Metro_Core"
CLASSIFICATION_SPOKE = "Metro_Spoke"
CLASSIFICATION_NON_METRO = "Non_Metro"


def run(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> pd.DataFrame:
    out = nodes.copy()
    count = len(out)

    metro_id = pd.Series([pd.NA] * count, dtype="object")
    classification = np.full(count, CLASSIFICATION_NON_METRO, dtype=object)
    distance_to_centre = np.full(count, np.nan)
    attraction = np.zeros(count)
    runner_up = np.zeros(count)
    confidence = np.zeros(count)

    assignable = out["Eligible_For_Metro_Assignment"].to_numpy(dtype=bool)
    core_hub = out["Core_Hub_ID"]
    is_core = core_hub.notna().to_numpy()

    # Cores belong to their own hub by construction, so their distance is
    # recorded as zero: they were not placed by the distance rule at all.
    # For a polycentric hub that is a convention, not a measurement - a core
    # can sit tens of kilometres from the centre its hub is summarised by.
    metro_id[is_core] = core_hub[is_core]
    classification[is_core] = CLASSIFICATION_CORE
    distance_to_centre[is_core] = 0.0
    confidence[is_core] = 1.0

    candidates = np.flatnonzero(assignable & ~is_core)
    if len(hubs) and candidates.size:
        result = strongest_targets(
            out["Latitude_Clean"].to_numpy(dtype=float)[candidates],
            out["Longitude_Clean"].to_numpy(dtype=float)[candidates],
            hubs["Centre_Latitude"].to_numpy(dtype=float),
            hubs["Centre_Longitude"].to_numpy(dtype=float),
            hubs["Core_Mass"].to_numpy(dtype=float),
            radius_km=config.max_assignment_km,
            distance_floor_km=config.attraction_distance_floor_km,
        )
        best = result["best_index"]
        bound = (best >= 0) & (result["best_score"] >= config.min_attraction)

        hub_ids = hubs["Metro_ID"].to_numpy()
        assigned_positions = candidates[bound]
        metro_id.iloc[assigned_positions] = hub_ids[best[bound]]
        classification[assigned_positions] = CLASSIFICATION_SPOKE
        distance_to_centre[candidates] = result["best_distance"]
        attraction[candidates] = result["best_score"]
        runner_up[candidates] = result["second_score"]

        confidence[assigned_positions] = _confidence(
            result["best_score"][bound],
            result["second_score"][bound],
            result["best_distance"][bound],
            config,
        )

    # A node that cannot be placed geographically at all is non-metro by
    # definition, and keeps a NaN distance rather than a misleading zero.
    distance_to_centre[~assignable] = np.nan

    out["Metro_ID"] = metro_id
    out["Metro_Classification"] = classification
    out["Is_Metro"] = classification != CLASSIFICATION_NON_METRO
    out["Distance_To_Hub_Centre_Km"] = distance_to_centre
    out["Core_Attraction"] = attraction
    out["Runner_Up_Attraction"] = runner_up
    out["Assignment_Confidence"] = np.round(confidence, 4)
    return out


def _confidence(
    best: np.ndarray,
    second: np.ndarray,
    distance: np.ndarray,
    config: ModellingConfig,
) -> np.ndarray:
    """How firmly a city is bound to the hub it was assigned to.

    Combines how strong the pull is, how much stronger it is than the runner-up,
    and how close the hub is.  A city midway between two equal metros scores low
    on margin even when both pulls are strong - which is exactly the case a
    reviewer should look at.
    """
    strength = np.clip(
        np.log10(1.0 + np.maximum(best, 0.0)) / np.log10(1.0 + config.attraction_reference),
        0.0,
        1.0,
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        margin = np.where(best > 0, (best - second) / best, 0.0)
    margin = np.clip(np.nan_to_num(margin, nan=0.0), 0.0, 1.0)
    proximity = np.clip(1.0 - distance / config.max_assignment_km, 0.0, 1.0)
    return (
        config.confidence_weight_strength * strength
        + config.confidence_weight_margin * margin
        + config.confidence_weight_proximity * proximity
    )

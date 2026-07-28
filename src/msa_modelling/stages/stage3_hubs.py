"""Blueprint Stage 3 - merge related cores into polycentric hubs.

Dallas and Fort Worth, San Francisco and Oakland, Minneapolis and Saint Paul are
one metropolitan economy each.  Left alone, Stage 2 detects them as separate
cores and the model fractures a continuous urban zone.

Two cores merge when they are very close, or when they are moderately close
*and* built-up area continues between them - a settlement of some size near the
midpoint.  The second test is what stops two independent cities 30 miles apart
across empty country from being welded together.
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from msa_cleaning.geo import haversine_km, neighbour_pairs

from ..config import ModellingConfig
from ..population import counted_population
from ..spatial import any_settlement_near, mean_longitude, midpoint


def _group_span_km(
    members: list[int], latitudes: np.ndarray, longitudes: np.ndarray
) -> float:
    """Greatest core-to-core distance inside a proposed hub."""
    if len(members) < 2:
        return 0.0
    index = np.asarray(members)
    left, right = np.triu_indices(index.size, k=1)
    return float(
        haversine_km(
            latitudes[index[left]],
            longitudes[index[left]],
            latitudes[index[right]],
            longitudes[index[right]],
        ).max()
    )


def _hub_key(nodes: pd.DataFrame, members: list[int]) -> str:
    """An identifier derived from which cores a hub is made of.

    ``Metro_ID`` is a rank: hubs are numbered by size, so one metro gaining
    population renumbers every metro below it and two runs cannot be compared
    row by row.  The hub key is a hash of the sorted node IDs of the constituent
    cores instead, so it stays the same across parameter changes, cleaning
    variants and source updates *as long as the core composition does* - which
    is exactly the condition under which comparing two runs means anything.
    """
    composition = "|".join(sorted(str(nodes.at[position, "Model_Node_ID"]) for position in members))
    return "HUB-" + hashlib.sha1(composition.encode("utf-8")).hexdigest()[:12]


class _DisjointSet:
    def __init__(self) -> None:
        self._parent: dict[int, int] = {}

    def find(self, item: int) -> int:
        parent = self._parent.setdefault(item, item)
        while parent != item:
            item, parent = parent, self._parent.setdefault(parent, parent)
            self._parent[item] = parent
        return item

    def union(self, left: int, right: int) -> None:
        root_left, root_right = self.find(left), self.find(right)
        if root_left != root_right:
            self._parent[root_right] = root_left


def run(
    nodes: pd.DataFrame, config: ModellingConfig
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (nodes, hubs, merge_decisions)."""
    out = nodes.reset_index(drop=True).copy()
    cores = np.flatnonzero(out["Is_Metro_Core"].to_numpy())

    latitudes = out["Latitude_Clean"].to_numpy(dtype=float)
    longitudes = out["Longitude_Clean"].to_numpy(dtype=float)
    populations = out["Population_Clean"].fillna(0.0).to_numpy(dtype=float)
    # Evidence of urban continuity has to come from population the model is
    # allowed to count.  An administrative region total or a population already
    # counted under another name is not a town between two cities, and must not
    # be able to weld two metropolitan systems together on its own.
    continuity_population = counted_population(out).to_numpy(dtype=float)

    dsu = _DisjointSet()
    for position in cores:
        dsu.find(int(position))

    # Members of the group each core currently belongs to, so a proposed merge
    # can be tested against the span of the *resulting* hub.
    members_of: dict[int, list[int]] = {int(position): [int(position)] for position in cores}

    decisions: list[dict] = []
    if cores.size > 1:
        # A grid search over the cores only. Enumerating every core pair would
        # be quadratic in a number the anchor threshold controls, so a loose
        # threshold could exhaust memory before anyone noticed the calibration
        # was wrong.
        candidate_pairs = sorted(
            neighbour_pairs(latitudes[cores], longitudes[cores], config.core_merge_km),
            key=lambda pair: pair[2],
        )
        for left, right, distance in candidate_pairs:
            a, b = int(cores[left]), int(cores[right])
            root_a, root_b = dsu.find(a), dsu.find(b)
            if root_a == root_b:
                continue

            if distance <= config.core_merge_close_km:
                merged, reason = True, "cores within the close-merge distance"
            else:
                midpoint_lat, midpoint_lon = midpoint(
                    latitudes[a], longitudes[a], latitudes[b], longitudes[b]
                )
                merged = any_settlement_near(
                    midpoint_lat,
                    midpoint_lon,
                    latitudes,
                    longitudes,
                    continuity_population,
                    config.continuity_probe_km,
                    config.continuity_min_population,
                )
                reason = (
                    "built-up area continues between the cores"
                    if merged
                    else "no settlement continuity between the cores"
                )

            # Merging is transitive, so proximity alone would let a dense
            # corridor chain into a single hub hundreds of kilometres across.
            # The hub is capped by how far apart its outermost cores end up.
            if merged:
                union = members_of[root_a] + members_of[root_b]
                span = _group_span_km(union, latitudes, longitudes)
                if span > config.max_hub_span_km:
                    merged = False
                    reason = (
                        f"merging would stretch the hub to {span:.0f} km, beyond "
                        f"the {config.max_hub_span_km:.0f} km limit"
                    )

            if merged:
                dsu.union(a, b)
                new_root = dsu.find(a)
                combined = members_of.pop(root_a) + members_of.pop(root_b)
                members_of[new_root] = combined
            decisions.append(
                {
                    "left_city": out.at[a, "City_Display"],
                    "left_region": out.at[a, "State_Display"],
                    "right_city": out.at[b, "City_Display"],
                    "right_region": out.at[b, "State_Display"],
                    "country": out.at[a, "Country_Display"],
                    "distance_km": round(float(distance), 2),
                    "merged": merged,
                    "reason": reason,
                }
            )

    # ------------------------------------------------------------- hub table
    groups: dict[int, list[int]] = {}
    for position in cores:
        groups.setdefault(dsu.find(int(position)), []).append(int(position))

    hub_rows = []
    hub_of_core = {}
    for number, (_, members) in enumerate(
        sorted(groups.items(), key=lambda item: -sum(populations[m] for m in item[1])),
        start=1,
    ):
        hub_id = f"MSA-{number:05d}"
        mass = float(populations[members].sum())
        weights = populations[members]
        weight_total = weights.sum()
        if weight_total > 0:
            centre_lat = float((latitudes[members] * weights).sum() / weight_total)
            centre_lon = mean_longitude(longitudes[members], weights=weights)
        else:  # pragma: no cover - a hub always has population in practice
            centre_lat = float(latitudes[members].mean())
            centre_lon = mean_longitude(longitudes[members])
        primary = max(members, key=lambda position: populations[position])
        for position in members:
            hub_of_core[position] = hub_id
        hub_rows.append(
            {
                "Metro_ID": hub_id,
                "Hub_Key": _hub_key(out, members),
                "Core_Count": len(members),
                "Core_Mass": mass,
                "Centre_Latitude": centre_lat,
                "Centre_Longitude": centre_lon,
                "Primary_Core_City": out.at[primary, "City_Display"],
                "Primary_Core_Region": out.at[primary, "State_Display"],
                "Primary_Core_Country": out.at[primary, "Country_Display"],
                "Primary_Core_Population": float(populations[primary]),
                "Hub_Span_Km": round(_group_span_km(members, latitudes, longitudes), 2),
                "Is_Polycentric": len(members) > 1,
            }
        )

    hubs = pd.DataFrame(
        hub_rows,
        columns=[
            "Metro_ID",
            "Hub_Key",
            "Core_Count",
            "Core_Mass",
            "Centre_Latitude",
            "Centre_Longitude",
            "Primary_Core_City",
            "Primary_Core_Region",
            "Primary_Core_Country",
            "Primary_Core_Population",
            "Hub_Span_Km",
            "Is_Polycentric",
        ],
    )

    out["Core_Hub_ID"] = pd.Series(
        [hub_of_core.get(position, pd.NA) for position in range(len(out))],
        dtype="object",
    )
    merge_decisions = pd.DataFrame(
        decisions,
        columns=[
            "left_city",
            "left_region",
            "right_city",
            "right_region",
            "country",
            "distance_km",
            "merged",
            "reason",
        ],
    )
    return out, hubs, merge_decisions

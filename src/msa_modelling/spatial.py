"""Vectorised neighbourhood queries for 25k settlements.

Local mass needs "the population within 50 miles of every city", and assignment
needs "the strongest core within 75 miles of every city".  Both are quadratic if
written naively.  The helpers here bucket points into a latitude/longitude grid
and evaluate whole cells at a time with numpy, which keeps a full modelling run
to a few seconds without pulling in a spatial library.

Distances are Haversine kilometres, reusing the cleaning phase's implementation
so both phases measure distance identically.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from msa_cleaning.geo import KM_PER_DEGREE_LAT, haversine_km


def _grid(latitudes: np.ndarray, longitudes: np.ndarray, cell_degrees: float):
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    finite = np.isfinite(latitudes) & np.isfinite(longitudes)
    for position in np.flatnonzero(finite):
        buckets[
            (
                int(latitudes[position] // cell_degrees),
                int(longitudes[position] // cell_degrees),
            )
        ].append(int(position))
    return {cell: np.asarray(members) for cell, members in buckets.items()}


def _longitude_window(lat_cell: int, cell_degrees: float, cap: int = 90) -> int:
    """Cells to scan east/west, widened towards the poles.

    Computed over the whole three-row band that will be scanned so the relation
    stays symmetric: if cell A reaches cell B then B also reaches A.
    """
    band_lat = max(
        abs(row * cell_degrees) for row in (lat_cell - 1, lat_cell, lat_cell + 2)
    )
    span = 1.0 / max(math.cos(math.radians(min(band_lat, 89.5))), 1e-3)
    return min(int(math.ceil(span)), cap)


def neighbourhood_sums(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    weights: np.ndarray,
    contributes: np.ndarray,
    radius_km: float,
    band_radii_km: tuple[float, ...],
    decay_km: float,
) -> dict[str, np.ndarray]:
    """Population within distance bands, and a distance-decayed total.

    ``weights`` is the population of each point and ``contributes`` says which
    points may be counted - the cleaning phase's ``Eligible_For_Local_Mass``.
    Every point receives an answer, including the ones that do not contribute.

    Returns ``band_sums`` (one array per band), ``decay_sum`` implementing
    ``sum_j pop_j * exp(-d_ij / s)``, ``neighbour_count`` and ``max_neighbour``
    (largest contributing population within ``radius_km``, self excluded).
    """
    count = latitudes.size
    cell_degrees = max(radius_km / KM_PER_DEGREE_LAT, 1e-6)
    cells = _grid(latitudes, longitudes, cell_degrees)

    band_sums = [np.zeros(count) for _ in band_radii_km]
    decay_sum = np.zeros(count)
    neighbour_count = np.zeros(count, dtype=int)
    max_neighbour = np.zeros(count)

    for (lat_cell, lon_cell), members in cells.items():
        window = _longitude_window(lat_cell, cell_degrees)
        candidates = [
            cells[(lat_cell + dlat, lon_cell + dlon)]
            for dlat in (-1, 0, 1)
            for dlon in range(-window, window + 1)
            if (lat_cell + dlat, lon_cell + dlon) in cells
        ]
        if not candidates:
            continue
        neighbours = np.concatenate(candidates)
        contributing = neighbours[contributes[neighbours]]
        if contributing.size == 0:
            continue

        distances = haversine_km(
            latitudes[members][:, None],
            longitudes[members][:, None],
            latitudes[contributing][None, :],
            longitudes[contributing][None, :],
        )
        within = distances <= radius_km
        populations = weights[contributing][None, :]

        for index, band in enumerate(band_radii_km):
            band_sums[index][members] = np.where(
                distances <= band, populations, 0.0
            ).sum(axis=1)

        decay = np.where(within, populations * np.exp(-distances / decay_km), 0.0)
        decay_sum[members] = decay.sum(axis=1)
        neighbour_count[members] = within.sum(axis=1)

        # Largest neighbour excluding the point itself.
        not_self = members[:, None] != contributing[None, :]
        others = np.where(within & not_self, populations, 0.0)
        max_neighbour[members] = others.max(axis=1) if others.size else 0.0

    return {
        "band_sums": band_sums,
        "decay_sum": decay_sum,
        "neighbour_count": neighbour_count,
        "max_neighbour": max_neighbour,
    }


def strongest_targets(
    source_lat: np.ndarray,
    source_lon: np.ndarray,
    target_lat: np.ndarray,
    target_lon: np.ndarray,
    target_mass: np.ndarray,
    radius_km: float,
    distance_floor_km: float,
    chunk: int = 512,
) -> dict[str, np.ndarray]:
    """Best and second-best target by ``mass / distance^2`` within ``radius_km``.

    Assignment compares each city against every candidate hub, of which there
    are only a few thousand, so a chunked dense scan is both simpler and faster
    than a second spatial index.
    """
    count = source_lat.size
    best_index = np.full(count, -1, dtype=int)
    best_score = np.zeros(count)
    best_distance = np.full(count, np.nan)
    second_score = np.zeros(count)

    if target_lat.size == 0:
        return {
            "best_index": best_index,
            "best_score": best_score,
            "best_distance": best_distance,
            "second_score": second_score,
        }

    for start in range(0, count, chunk):
        stop = min(start + chunk, count)
        distances = haversine_km(
            source_lat[start:stop][:, None],
            source_lon[start:stop][:, None],
            target_lat[None, :],
            target_lon[None, :],
        )
        clamped = np.maximum(distances, distance_floor_km)
        scores = np.where(distances <= radius_km, target_mass[None, :] / clamped**2, 0.0)

        order = np.argsort(-scores, axis=1)
        top = order[:, 0]
        rows = np.arange(stop - start)
        top_score = scores[rows, top]

        best_index[start:stop] = np.where(top_score > 0, top, -1)
        best_score[start:stop] = top_score
        best_distance[start:stop] = np.where(top_score > 0, distances[rows, top], np.nan)
        if scores.shape[1] > 1:
            second = order[:, 1]
            second_score[start:stop] = scores[rows, second]

    return {
        "best_index": best_index,
        "best_score": best_score,
        "best_distance": best_distance,
        "second_score": second_score,
    }


def any_settlement_near(
    probe_lat: float,
    probe_lon: float,
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    populations: np.ndarray,
    radius_km: float,
    min_population: float,
) -> bool:
    """Whether built-up area exists near a point - the core-merge continuity test."""
    distances = haversine_km(probe_lat, probe_lon, latitudes, longitudes)
    near = np.nan_to_num(distances, nan=np.inf) <= radius_km
    return bool((populations[near] >= min_population).any())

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


def wrap_longitude(values):
    """Fold a longitude back into [-180, 180)."""
    return ((np.asarray(values, dtype=float) + 180.0) % 360.0) - 180.0


def mean_longitude(longitudes: np.ndarray, weights: np.ndarray | None = None) -> float:
    """Weighted mean longitude that survives the International Date Line.

    An arithmetic mean of 179 and -179 is 0 - the wrong side of the planet. When
    the points straddle the Date Line the eastern ones are shifted by 360 before
    averaging and the answer folded back.  Points that do not straddle it get
    the plain arithmetic mean, unchanged to the last bit.
    """
    values = np.asarray(longitudes, dtype=float)
    if values.size == 0:  # pragma: no cover - callers always pass members
        return 0.0
    if float(values.max() - values.min()) > 180.0:
        values = np.where(values < 0.0, values + 360.0, values)
        return float(wrap_longitude(np.average(values, weights=weights)))
    return float(np.average(values, weights=weights))


def midpoint(
    lat_a: float, lon_a: float, lat_b: float, lon_b: float
) -> tuple[float, float]:
    """Midpoint of two points, Date Line included."""
    return (lat_a + lat_b) / 2.0, mean_longitude(np.array([lon_a, lon_b]))


def _grid(latitudes: np.ndarray, longitudes: np.ndarray, cell_degrees: float):
    """Bucket points into a lat/lon grid.

    Longitude cells are numbered from -180 eastwards so that the column index
    is cyclic: column 0 and the last column are neighbours across the Date Line,
    and a lookup can reach across it with a modulo.
    """
    columns = max(int(math.ceil(360.0 / cell_degrees)), 1)
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    finite = np.isfinite(latitudes) & np.isfinite(longitudes)
    for position in np.flatnonzero(finite):
        column = int((wrap_longitude(longitudes[position]) + 180.0) // cell_degrees)
        buckets[
            (int(latitudes[position] // cell_degrees), min(column, columns - 1))
        ].append(int(position))
    return {cell: np.asarray(members) for cell, members in buckets.items()}, columns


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


def _neighbour_blocks(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    contributes: np.ndarray,
    radius_km: float,
):
    """Yield ``(members, contributing, distances)`` per populated grid cell.

    ``members`` are the points in one cell, ``contributing`` the points in the
    surrounding cells that are allowed to be counted, and ``distances`` the
    full block between them.  Both neighbourhood queries below are the same
    scan with a different reduction applied to that block.
    """
    cell_degrees = max(radius_km / KM_PER_DEGREE_LAT, 1e-6)
    cells, columns = _grid(latitudes, longitudes, cell_degrees)

    for (lat_cell, lon_cell), members in cells.items():
        window = _longitude_window(lat_cell, cell_degrees)
        # Past halfway round the globe the wrapped window would visit a column
        # twice and count it twice; at that width, scan every column once.
        offsets = (
            range(-window, window + 1)
            if 2 * window + 1 < columns
            else range(columns)
        )
        candidates = [
            cells[cell]
            for dlat in (-1, 0, 1)
            for dlon in offsets
            if (cell := (lat_cell + dlat, (lon_cell + dlon) % columns)) in cells
        ]
        if not candidates:  # pragma: no cover - a cell always contains itself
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
        yield members, contributing, distances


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
    ``sum_j pop_j * exp(-d_ij / s)`` and ``neighbour_count``.  The largest
    neighbouring population is *not* returned here: prominence is a separate
    question asked over its own radius, so it has its own query below.
    """
    count = latitudes.size
    band_sums = [np.zeros(count) for _ in band_radii_km]
    decay_sum = np.zeros(count)
    neighbour_count = np.zeros(count, dtype=int)

    for members, contributing, distances in _neighbour_blocks(
        latitudes, longitudes, contributes, radius_km
    ):
        within = distances <= radius_km
        populations = weights[contributing][None, :]

        for index, band in enumerate(band_radii_km):
            band_sums[index][members] = np.where(
                distances <= band, populations, 0.0
            ).sum(axis=1)

        decay = np.where(within, populations * np.exp(-distances / decay_km), 0.0)
        decay_sum[members] = decay.sum(axis=1)
        neighbour_count[members] = within.sum(axis=1)

    return {
        "band_sums": band_sums,
        "decay_sum": decay_sum,
        "neighbour_count": neighbour_count,
    }


def strongest_neighbour(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    weights: np.ndarray,
    contributes: np.ndarray,
    radius_km: float,
) -> np.ndarray:
    """Largest contributing population within ``radius_km``, self excluded.

    Separate from :func:`neighbourhood_sums` because it answers a different
    question.  Local mass asks *how much population surrounds this settlement*,
    and the radius that suits it is the one beyond which the decay term stops
    mattering.  Prominence asks *is this settlement standing in something
    else's shadow*, and how far a shadow reaches is not the same distance.
    Sharing one radius between the two would be a modelling choice; it should be
    one a reviewer can change, not one the code makes silently.
    """
    largest = np.zeros(latitudes.size)
    for members, contributing, distances in _neighbour_blocks(
        latitudes, longitudes, contributes, radius_km
    ):
        within = distances <= radius_km
        not_self = members[:, None] != contributing[None, :]
        others = np.where(within & not_self, weights[contributing][None, :], 0.0)
        largest[members] = others.max(axis=1) if others.size else 0.0
    return largest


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

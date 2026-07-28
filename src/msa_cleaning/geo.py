"""Geographic helpers: Haversine distance and a dependency-free spatial index.

Duplicate detection needs "every pair of records within N km", which is
quadratic if done naively over 25k rows.  :func:`neighbour_pairs` buckets
records into a latitude/longitude grid so only nearby cells are compared,
keeping the whole cleaning run to a few seconds with numpy and pandas alone.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator, Sequence

import numpy as np

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEGREE_LAT = 111.32
KM_PER_MILE = 1.609344

LATITUDE_BOUNDS = (-90.0, 90.0)
LONGITUDE_BOUNDS = (-180.0, 180.0)


def haversine_km(
    lat1: np.ndarray | float,
    lon1: np.ndarray | float,
    lat2: np.ndarray | float,
    lon2: np.ndarray | float,
) -> np.ndarray | float:
    """Great-circle distance in kilometres; accepts scalars or arrays."""
    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)
    dphi = phi2 - phi1
    dlambda = np.radians(np.asarray(lon2, dtype=float) - np.asarray(lon1, dtype=float))
    a = np.sin(dphi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def in_latitude_bounds(values: np.ndarray) -> np.ndarray:
    return (values >= LATITUDE_BOUNDS[0]) & (values <= LATITUDE_BOUNDS[1])


def in_longitude_bounds(values: np.ndarray) -> np.ndarray:
    return (values >= LONGITUDE_BOUNDS[0]) & (values <= LONGITUDE_BOUNDS[1])


def distance_to_grid_degrees(values: np.ndarray, grid: float) -> np.ndarray:
    """Absolute distance from each value to the nearest multiple of ``grid``."""
    remainder = np.abs(values) % grid
    return np.minimum(remainder, grid - remainder)


def neighbour_pairs(
    latitudes: Sequence[float],
    longitudes: Sequence[float],
    radius_km: float,
    labels: Sequence[object] | None = None,
    max_longitude_cells: int = 60,
) -> Iterator[tuple[int, int, float]]:
    """Yield ``(i, j, distance_km)`` for every pair within ``radius_km``.

    ``i < j`` refer to positions in the input arrays.  When ``labels`` is given,
    only pairs sharing a label (typically the canonical country) are returned,
    which both matches the cleaning policy - settlements are never merged across
    countries - and cuts the candidate space substantially.
    """
    lat = np.asarray(latitudes, dtype=float)
    lon = np.asarray(longitudes, dtype=float)
    if lat.size != lon.size:
        raise ValueError("latitude and longitude arrays must be the same length")
    label_values = None if labels is None else np.asarray(labels)

    valid = np.isfinite(lat) & np.isfinite(lon)
    cell_deg = max(radius_km / KM_PER_DEGREE_LAT, 1e-6)

    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for pos in np.flatnonzero(valid):
        buckets[(int(lat[pos] // cell_deg), int(lon[pos] // cell_deg))].append(int(pos))
    cells = {cell: np.asarray(members) for cell, members in buckets.items()}

    for (lat_cell, lon_cell), members in cells.items():
        # Longitude degrees shrink towards the poles, so widen the longitude
        # window.  The widening is computed over the whole three-row band that
        # will be scanned, which makes the neighbourhood relation symmetric:
        # if cell A reaches cell B then B also reaches A, so emitting only
        # ``i < j`` pairs yields every pair exactly once.
        band_lat = max(
            abs(row * cell_deg)
            for row in (lat_cell - 1, lat_cell, lat_cell + 2)
        )
        span = 1.0 / max(math.cos(math.radians(min(band_lat, 89.5))), 1e-3)
        lon_span = min(int(math.ceil(span)), max_longitude_cells)
        for dlat in (-1, 0, 1):
            for dlon in range(-lon_span, lon_span + 1):
                other = cells.get((lat_cell + dlat, lon_cell + dlon))
                if other is None:
                    continue
                left = np.repeat(members, other.size)
                right = np.tile(other, members.size)
                keep = left < right
                if label_values is not None:
                    keep &= label_values[left] == label_values[right]
                if not keep.any():
                    continue
                left, right = left[keep], right[keep]
                distances = haversine_km(
                    lat[left], lon[left], lat[right], lon[right]
                )
                within = distances <= radius_km
                for i, j, distance in zip(
                    left[within], right[within], distances[within]
                ):
                    yield int(i), int(j), float(distance)


def country_centroid_distances(
    latitudes: np.ndarray, longitudes: np.ndarray
) -> tuple[np.ndarray, float, float]:
    """Distance of each record from the median coordinate of its group."""
    finite = np.isfinite(latitudes) & np.isfinite(longitudes)
    if not finite.any():
        return np.full(latitudes.shape, np.nan), math.nan, math.nan
    centre_lat = float(np.median(latitudes[finite]))
    centre_lon = float(np.median(longitudes[finite]))
    distances = np.full(latitudes.shape, np.nan)
    distances[finite] = haversine_km(
        latitudes[finite], longitudes[finite], centre_lat, centre_lon
    )
    return distances, centre_lat, centre_lon

"""Shared fixtures: one cleaning run over a small synthetic dataset."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from msa_cleaning.config import CleaningConfig  # noqa: E402
from msa_cleaning.pipeline import run_cleaning  # noqa: E402

# city, state, country, lat, lon, population, msa
SAMPLE_ROWS = [
    # A clean US metro core with a plausible MSA label.
    ("springfield", "illinois", "united states", 39.79916, -89.64371, 116250,
     "Springfield IL MSA"),
    # Zero population: unknown, assignable, never an anchor.
    ("riverton", "illinois", "united states", 39.84505, -89.53537, 0,
     "Springfield IL MSA"),
    # Exact duplicate of Springfield: same name, same state, 0.2 km away.
    ("springfield", "illinois", "united states", 39.79750, -89.64500, 121000,
     "Springfield IL MSA"),
    # Same name, different state, close by: distinct municipality, not merged.
    ("springfield", "missouri", "united states", 39.79800, -89.64200, 88000,
     "Springfield MO MSA"),
    # MSA label naming a state the record is not in.
    ("manhattan", "new york", "united states", 40.78343, -73.96625, 1487536,
     "Manhattan KS MSA"),
    # Non-US record carrying a US MSA label.
    ("rialto", "leinster", "ireland", 53.33306, -6.30250, 12000,
     "Riverside-San Bernardino-Ontario CA MSA"),
    # Administrative total on a round grid node.
    ("sao paulo", "sao paulo", "brazil", -22.0, -49.0, 41252160, ""),
    # The real city inside that administrative unit.
    ("sao paulo", "sao paulo state", "brazil", -23.5475, -46.63611, 10021295, ""),
    # Region spelt two ways for one settlement -> alias merge.
    ("morelia", "michoacan", "mexico", 19.70078, -101.18443, 597511, ""),
    ("morelia", "michoacan de ocampo", "mexico", 19.76666, -101.15, 784776, ""),
    # Country spelling variants that must canonicalise together.
    ("brno", "south moravian", "czech republic", 49.19522, 16.60796, 369559, ""),
    ("ostrava", "moravskoslezsky", "czechia", 49.83465, 18.28204, 313088, ""),
    # Distinct settlements sharing one rounded coordinate.
    ("temperley", "buenos aires", "argentina", -34.7667, -58.3833, 121451, ""),
    ("llavallol", "buenos aires", "argentina", -34.7667, -58.3833, 0, ""),
    # Explicit non-metro label.
    ("kanab", "utah", "united states", 37.04749, -112.52630, 4312,
     "UT NONMETROPOLITAN AREA"),
    # A real comune whose name collides with a null placeholder.
    ("none", "piedmont", "italy", 44.93645, 7.54015, 7507, ""),
    # A city field genuinely used as a placeholder.
    ("unknown", "rangpur", "bangladesh", 25.8511, 88.2413, 0, ""),

    # --- polycentric metros: same name, genuinely different jurisdictions ---
    # Both populations must survive; this is the structure the model exists to
    # find, and suppressing either one weakens it.
    ("kansas city", "missouri", "united states", 39.09973, -94.57857, 475378, ""),
    ("kansas city", "kansas", "united states", 39.11417, -94.62746, 151306, ""),
    ("bristol", "virginia", "united states", 36.59649, -82.18847, 17141, ""),
    ("bristol", "tennessee", "united states", 36.59511, -82.18874, 26666, ""),
    # Filler so the four regions above have a measurable geographic footprint -
    # the rule compares region extents, so a region needs more than one point.
    ("st louis", "missouri", "united states", 38.62700, -90.19940, 300576, ""),
    ("columbia", "missouri", "united states", 38.95171, -92.33407, 108500, ""),
    ("joplin", "missouri", "united states", 37.08422, -94.51330, 50150, ""),
    ("wichita", "kansas", "united states", 37.69224, -97.33754, 389938, ""),
    ("topeka", "kansas", "united states", 39.04833, -95.67804, 126587, ""),
    ("salina", "kansas", "united states", 38.84028, -97.61142, 46889, ""),
    ("richmond", "virginia", "united states", 37.55376, -77.46026, 204214, ""),
    ("norfolk", "virginia", "united states", 36.84681, -76.28522, 242742, ""),
    ("roanoke", "virginia", "united states", 37.27097, -79.94143, 99143, ""),
    ("nashville", "tennessee", "united states", 36.16589, -86.78444, 670820, ""),
    ("memphis", "tennessee", "united states", 35.14953, -90.04898, 633104, ""),
    ("knoxville", "tennessee", "united states", 35.96064, -83.92074, 187603, ""),

    # --- administrative unit taxonomy -------------------------------------
    # Declared metro-relevant city-region: rounded coordinate, broad municipal
    # population, but the only record representing the metro.
    ("hanoi", "hanoi", "vietnam", 21.0, 105.75, 7067000, ""),
    ("bac ninh", "bac ninh", "vietnam", 21.18611, 106.07639, 50877, ""),
    # Pure administrative region total, by explicit naming.
    ("state of queensland", "queensland", "australia", -20.0, 145.0, 5052800, ""),
    # Unresolved geographic unit: administratively suspicious, but with real
    # settlement structure around it.
    ("balikesir", "balikesir", "turkey", 39.75, 28.0, 1162761, ""),
    ("susurluk", "balikesir", "turkey", 39.91361, 28.15833, 34000, ""),
    ("bigadic", "balikesir", "turkey", 39.39250, 28.13056, 25000, ""),

    # --- one city filed under two spellings of its own region --------------
    # Region labels differ, but they cover the same ground, so the smaller
    # population must not be added on top of the larger one.
    ("santiago", "santiago metropolitan", "chile", -33.45694, -70.64827, 4837295, ""),
    ("santiago", "region metropolitana", "chile", -33.45000, -70.66670, 7007000, ""),

    # --- parent / child where the child reports the larger population ------
    # Population size must not decide containment; the registry does.
    ("shanghai", "shanghai", "china", 31.22222, 121.45806, 4000000, ""),
    ("pudong", "shanghai", "china", 31.22167, 121.53333, 5187200, ""),
]


@pytest.fixture(scope="session")
def sample_csv(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("raw")
    path = directory / "sample.csv"
    frame = pd.DataFrame(
        SAMPLE_ROWS,
        columns=["city", "state", "country", "latitude", "longitude", "population",
                 "msa"],
    )
    frame.index.name = None
    frame.to_csv(path, index=True)
    return path


@pytest.fixture(scope="session")
def result(sample_csv, tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    config = CleaningConfig(
        input_path=sample_csv,
        processed_dir=out / "processed",
        report_dir=out / "reports",
    )
    return run_cleaning(config)


@pytest.fixture(scope="session")
def records(result) -> pd.DataFrame:
    return result.records.set_index("City_Match", drop=False)


@pytest.fixture(scope="session")
def nodes(result) -> pd.DataFrame:
    return result.model_nodes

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

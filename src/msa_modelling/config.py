"""Configuration for the MSA generation model.

Every parameter the blueprint's Stage 7 lists as tunable lives here, so a tuning
run changes one object rather than editing the algorithm.  Distances are stored
in kilometres; the blueprint speaks in miles, so the conversions are explicit.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

KM_PER_MILE = 1.609344

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "output"
DEFAULT_REPORT_DIR = REPO_ROOT / "data" / "reports"

#: The deliverable: one row per source record, seven columns.
FINAL_OUTPUT_FILENAME = "msa_assignments.csv"


def miles(value: float) -> float:
    """Miles to kilometres, so the blueprint's numbers stay readable in code."""
    return value * KM_PER_MILE


@dataclass(frozen=True)
class ModellingConfig:
    """All tunables for one modelling run."""

    # ------------------------------------------------------------------ paths
    #: The cleaning run to consume.  ``processed_dir`` names the directory a
    #: cleaning run wrote to; the three per-file paths override it individually.
    #: Leaving all four unset consumes the repository's own cleaning output.
    processed_dir: Path | None = None
    model_node_path: Path | None = None
    crosswalk_path: Path | None = None
    standardized_records_path: Path | None = None
    output_dir: Path = DEFAULT_OUTPUT_DIR
    report_dir: Path = DEFAULT_REPORT_DIR
    cleaning_variant: str = "baseline"
    run_label: str = "baseline"

    # ------------------------------------------ Stage 2: local population mass
    #: Distance bands reported for every node (blueprint: 15, 30 and 50 miles).
    local_mass_band_miles: tuple[float, ...] = (15.0, 30.0, 50.0)
    #: Decay scale s in ``exp(-d/s)``; population at ~15 miles counts about 40%.
    local_mass_decay_km: float = 25.0
    #: Radius searched for local mass. Beyond 50 miles the decay term is tiny.
    local_mass_radius_miles: float = 50.0

    # ------------------------------------------------ Stage 2: core detection
    #: Radius within which a city is compared with its strongest neighbour.
    prominence_radius_miles: float = 50.0
    #: Absolute floor 1: a core is this large on its own ...
    min_core_population: int = 50_000
    #: ... or absolute floor 2: its own agglomeration is this large.  The band
    #: is deliberately tight: a 50-mile catchment is satisfied by any village
    #: near a city, which would make every village a metropolitan anchor.
    min_core_catchment: int = 250_000
    core_catchment_band_miles: float = 15.0
    #: Composite anchor-score weights (must sum to 1).
    weight_population: float = 0.45
    weight_local_mass: float = 0.40
    weight_country_rank: float = 0.15
    #: Scale references that map raw magnitudes onto a 0-1 score.
    population_reference: int = 5_000_000
    local_mass_reference: int = 10_000_000
    #: Regional prominence *discounts* a shadowed city rather than rewarding an
    #: isolated one: a city at least this fraction of its strongest neighbour
    #: keeps full credit, and the discount never falls below the floor.
    prominence_full_credit: float = 0.5
    min_shadow_factor: float = 0.25
    #: Anchor-score threshold; the main lever on how many metros are generated.
    anchor_score_threshold: float = 0.35

    # -------------------------------------------------- Stage 3: merged hubs
    #: Cores this close always merge into one polycentric hub.
    core_merge_close_miles: float = 15.0
    #: Cores this close merge when built-up area continues between them.
    core_merge_miles: float = 35.0
    #: Radius probed around the midpoint of two cores for that continuity.
    continuity_probe_miles: float = 12.0
    #: Population a settlement near the midpoint needs to count as continuity.
    continuity_min_population: int = 5_000
    #: A polycentric hub may not span more than this core-to-core.  Without it,
    #: merging is transitive and a dense corridor chains into one hub: Cologne
    #: reaches Dusseldorf reaches Utrecht reaches Amsterdam, 230 km away.
    max_hub_span_miles: float = 50.0

    # --------------------------------------------- Stage 4/5: spoke assignment
    #: Maximum commutable distance; beyond this a city cannot join a metro.
    #: The blueprint offers 75 miles as an example; 65 scored best on the
    #: balanced benchmark criterion (see `--tune`).
    max_assignment_miles: float = 65.0
    #: Distances below this are clamped, so attraction never divides by ~zero.
    attraction_distance_floor_km: float = 2.0
    #: Minimum attraction (hub mass / km^2) for a metro assignment to stand.
    #: This, not the distance cap, is the lever that decides how much of the
    #: world is metropolitan: 150 means roughly a 500k core at 58 km, a 1M core
    #: at 82 km, or a 100k core at 26 km.
    min_attraction: float = 150.0
    #: Attraction that counts as a fully confident bind.
    attraction_reference: float = 5_000.0
    #: Confidence weights (must sum to 1).
    confidence_weight_strength: float = 0.4
    confidence_weight_margin: float = 0.3
    confidence_weight_proximity: float = 0.3

    # -------------------------------------------------- Stage 6: metro labels
    label_max_cities: int = 3
    #: A secondary name must be at least this share of the leading city.
    label_min_share: float = 0.15
    #: Two label candidates this close are the same place under two names
    #: (Cologne/Koln, St Paul/Saint Paul); only the larger is named.
    label_dedup_km: float = 8.0
    label_suffix: str = "MSA"
    non_metro_prefix: str = "Non-Metro"

    # ----------------------------------------------------- Stage 7: evaluation
    #: Metros below this size are listed separately in the evaluation report.
    small_metro_population: int = 50_000
    #: US census regions held out of parameter selection, so the reported
    #: benchmark figures include a subset the parameters were not chosen on.
    #: The split is geographic and fixed rather than random: a random split
    #: would put suburbs of the same metro on both sides and leak the answer.
    benchmark_holdout_regions: tuple[str, ...] = ("West",)

    # ------------------------------------------------------------------ API
    @property
    def local_mass_radius_km(self) -> float:
        return miles(self.local_mass_radius_miles)

    @property
    def local_mass_band_km(self) -> tuple[float, ...]:
        return tuple(miles(band) for band in self.local_mass_band_miles)

    @property
    def prominence_radius_km(self) -> float:
        return miles(self.prominence_radius_miles)

    @property
    def core_merge_close_km(self) -> float:
        return miles(self.core_merge_close_miles)

    @property
    def core_merge_km(self) -> float:
        return miles(self.core_merge_miles)

    @property
    def continuity_probe_km(self) -> float:
        return miles(self.continuity_probe_miles)

    @property
    def max_hub_span_km(self) -> float:
        return miles(self.max_hub_span_miles)

    @property
    def max_assignment_km(self) -> float:
        return miles(self.max_assignment_miles)

    def with_overrides(self, **overrides) -> "ModellingConfig":
        """Return a copy with parameters replaced (used by the tuning sweep)."""
        unknown = set(overrides) - {field.name for field in self.__dataclass_fields__.values()}
        if unknown:
            raise ValueError(f"Unknown modelling parameters: {sorted(unknown)}")
        return replace(self, **overrides)

    def output_suffix(self) -> str:
        return "" if self.run_label == "baseline" else f"__{self.run_label}"

    def output_path(self, filename: str) -> Path:
        stem, _, ext = filename.rpartition(".")
        return self.output_dir / f"{stem}{self.output_suffix()}.{ext}"

    def report_path(self, filename: str) -> Path:
        stem, _, ext = filename.rpartition(".")
        return self.report_dir / f"{stem}{self.output_suffix()}.{ext}"

    def tunable_parameters(self) -> dict[str, float | int]:
        """The Stage 7 tuning surface, for the run manifest."""
        return {
            "local_mass_decay_km": self.local_mass_decay_km,
            "local_mass_radius_miles": self.local_mass_radius_miles,
            "prominence_radius_miles": self.prominence_radius_miles,
            "min_core_population": self.min_core_population,
            "min_core_catchment": self.min_core_catchment,
            "core_catchment_band_miles": self.core_catchment_band_miles,
            "weight_population": self.weight_population,
            "weight_local_mass": self.weight_local_mass,
            "weight_country_rank": self.weight_country_rank,
            "prominence_full_credit": self.prominence_full_credit,
            "min_shadow_factor": self.min_shadow_factor,
            "anchor_score_threshold": self.anchor_score_threshold,
            "core_merge_close_miles": self.core_merge_close_miles,
            "core_merge_miles": self.core_merge_miles,
            "max_hub_span_miles": self.max_hub_span_miles,
            "max_assignment_miles": self.max_assignment_miles,
            "min_attraction": self.min_attraction,
        }

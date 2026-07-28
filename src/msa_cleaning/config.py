"""Configuration for the MSA data-cleaning pipeline.

Every threshold used by the cleaning stages lives here so that cleaning
decisions are explicit, reviewable and reproducible (Roadmap 4.8).

The ``variant`` field implements the sensitivity sets described in Roadmap
section 10.  Variants only change *eligibility*, never the underlying
standardized values, so all variants are produced by the same code path.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_INPUT = REPO_ROOT / "data" / "raw" / "RevelioLabs_LocationSample_Nov22.csv"
DEFAULT_PROCESSED_DIR = REPO_ROOT / "data" / "processed"
DEFAULT_REPORT_DIR = REPO_ROOT / "data" / "reports"

#: Name of the single file that the modelling phase consumes.
MODEL_NODE_FILENAME = "msa_model_nodes.csv"

#: Sensitivity variants (Roadmap section 10).
VARIANTS = (
    "baseline",
    "strict_population",
    "inclusive_population",
    "conservative_entity",
    "aggressive_entity",
    "high_confidence_geography",
)


@dataclass(frozen=True)
class CleaningConfig:
    """All tunables for one cleaning run."""

    # ------------------------------------------------------------------ paths
    input_path: Path = DEFAULT_INPUT
    processed_dir: Path = DEFAULT_PROCESSED_DIR
    report_dir: Path = DEFAULT_REPORT_DIR
    variant: str = "baseline"

    # ------------------------------------------------------- Stage 1: schema
    expected_columns: tuple[str, ...] = (
        "city",
        "state",
        "country",
        "latitude",
        "longitude",
        "population",
        "msa",
    )
    #: Strings that must be read as "unknown", not as literal values (Roadmap 4.4).
    null_tokens: tuple[str, ...] = (
        "",
        "-",
        "--",
        "?",
        "n/a",
        "na",
        "n.a.",
        "none",
        "null",
        "nil",
        "nan",
        "unknown",
        "not available",
        "not applicable",
        "#n/a",
    )

    # --------------------------------------------------- Stage 3: population
    #: Records at or above this population enter the manual review table.
    population_global_review_top_n: int = 100
    #: Per country, this many largest records enter the manual review table.
    population_country_review_top_n: int = 3
    #: Minimum records in a country before country-relative outlier stats are used.
    population_min_country_n_for_stats: int = 30
    #: Modified z-score (MAD based, log10 population) above which a record is extreme.
    population_modified_z_threshold: float = 3.5
    #: A record must be at least this large before administrative-unit heuristics fire.
    admin_total_min_population: int = 250_000
    #: Radius used to measure the settlement structure supporting a suspected
    #: administrative unit.  A unit with no neighbouring population at all is a
    #: territorial centroid; one embedded in a larger mass is an ordinary city.
    admin_structure_km: float = 50.0
    #: A flagged record whose neighbours already carry this multiple of its own
    #: population is embedded in a metro and is not an administrative total.
    admin_embedded_population_ratio: float = 1.0

    # -------------------------------------------------- Stage 4: coordinates
    #: <= this many decimals on either axis counts as low precision (~11 km at 1 dp).
    low_precision_max_decimals: int = 1
    #: <= this many decimals counts as medium precision (~1.1 km at 2 dp).
    medium_precision_max_decimals: int = 3
    #: Grid used to detect coordinates that look like administrative centroids.
    centroid_grid_degrees: float = 0.25
    #: Distance (degrees) to a grid node that counts as "suspiciously round".
    centroid_grid_tolerance_degrees: float = 0.005
    #: Country-centroid outlier screen; only applied to countries with enough records.
    country_outlier_min_records: int = 20
    country_outlier_min_km: float = 1500.0
    country_outlier_spread_multiple: float = 3.0

    # ------------------------------------------------------ Stage 5: entities
    #: Same name + same region within this distance is an exact duplicate.
    exact_duplicate_km: float = 1.0
    #: Same name within this distance is an alias candidate.
    alias_km: float = 25.0
    #: Fuzzy-name candidates are only generated within this distance.
    similar_name_km: float = 5.0
    #: Minimum SequenceMatcher ratio for a fuzzy-name candidate.
    similar_name_ratio: float = 0.88
    #: Minimum similarity before two region spellings count as the same region.
    region_similarity_ratio: float = 0.85
    #: Two regions count as covering the same ground when their centroids are
    #: within max(floor, factor x (radiusA + radiusB)).  This is what separates
    #: "Kansas City MO / Kansas City KS" - two jurisdictions 369 km apart - from
    #: "Santiago Metropolitan / Region Metropolitana", one region spelt twice.
    region_coextent_floor_km: float = 40.0
    region_coextent_proximity_factor: float = 0.6
    #: A region this much smaller than another, sitting inside it, is a nested
    #: administrative level rather than a separate jurisdiction (Manchester
    #: inside England).
    region_nesting_size_factor: float = 0.35
    #: Populations may differ by at most this factor for an automatic alias merge.
    alias_population_ratio: float = 3.0
    #: Radius searched around a suspected administrative total for nested records.
    admin_nested_km: float = 100.0
    #: Radius searched for curated parent/child settlement relationships.
    parent_child_km: float = 60.0
    #: Candidates beyond alias_km but within this distance are "adjacent distinct".
    adjacent_km: float = 30.0
    #: Population above which a duplicate candidate is escalated for manual review.
    manual_review_population: int = 250_000

    # ---------------------------------------- Stage 7: country sample support
    #: These tiers measure how much *sample* a country provides for country-
    #: relative statistics.  They are not coverage of the real settlement
    #: system, which would need an external denominator (Roadmap Priority 2).
    sample_support_tiers: tuple[tuple[str, int], ...] = (
        ("High_Sample_Support", 500),
        ("Moderate_Sample_Support", 100),
        ("Limited_Sample_Support", 30),
        ("Sparse_Sample_Support", 5),
    )
    #: Minimum model-eligible records before country-relative statistics are stable.
    country_relative_stats_min_records: int = 30
    #: Share of zero/unknown populations above which a country is flagged.
    country_high_zero_population_rate: float = 0.30
    #: Share of low-precision coordinates above which a country is flagged.
    country_low_precision_rate: float = 0.30

    # ---------------------------------------------------- Stage 8: variants
    #: Suppress population mass where the geography says two records cover the
    #: same ground but identity is unresolved.  This never applies to records
    #: whose populations were found to be independent.
    suppress_unresolved_overlap_mass: bool = True
    #: Merge only Exact_Duplicate relationships (conservative entity variant).
    merge_relationships: tuple[str, ...] = (
        "Exact_Duplicate",
        "Alias_Of_Same_Settlement",
    )
    #: Allow zero/unknown-population records to act as anchors (never in baseline).
    allow_unknown_population_anchors: bool = False
    #: Require high coordinate precision for anchor eligibility.
    require_precise_coordinates_for_anchors: bool = False
    #: Allow a pure administrative region total to contribute population mass.
    allow_pure_region_total_mass: bool = False
    #: Allow a declared metro-relevant city-region to anchor and carry mass.
    allow_city_region_mass: bool = True
    #: Allow an unresolved geographic unit to anchor and carry mass.
    allow_unresolved_unit_mass: bool = False

    # ----------------------------------------------------------- Stage 9: QA
    #: Fail the run (non-zero exit) when a blocking acceptance gate fails.
    strict_qa: bool = False

    random_seed: int = 20221101

    # ------------------------------------------------------------------ API
    def with_variant(self, variant: str) -> "CleaningConfig":
        """Return a copy of this config with a sensitivity variant applied."""
        if variant not in VARIANTS:
            raise ValueError(
                f"Unknown variant {variant!r}; expected one of {', '.join(VARIANTS)}"
            )
        overrides: dict = {"variant": variant}
        if variant == "strict_population":
            # Only credible, non-overlapping populations may drive the model;
            # even declared city-regions are held back for their broad
            # boundary definition.
            overrides.update(
                suppress_unresolved_overlap_mass=True,
                allow_pure_region_total_mass=False,
                allow_city_region_mass=False,
                allow_unresolved_unit_mass=False,
                require_precise_coordinates_for_anchors=True,
            )
        elif variant == "inclusive_population":
            # Keep uncertain population records in the mass calculation.
            overrides.update(
                suppress_unresolved_overlap_mass=False,
                allow_pure_region_total_mass=True,
                allow_city_region_mass=True,
                allow_unresolved_unit_mass=True,
                allow_unknown_population_anchors=True,
            )
        elif variant == "conservative_entity":
            overrides.update(merge_relationships=("Exact_Duplicate",))
        elif variant == "aggressive_entity":
            overrides.update(
                merge_relationships=(
                    "Exact_Duplicate",
                    "Alias_Of_Same_Settlement",
                    "Ambiguous_Relationship",
                    "Parent_Child_Geography",
                ),
                alias_population_ratio=5.0,
            )
        elif variant == "high_confidence_geography":
            overrides.update(require_precise_coordinates_for_anchors=True)
        return replace(self, **overrides)

    def output_suffix(self) -> str:
        """Filename suffix so variants never overwrite the baseline outputs."""
        return "" if self.variant == "baseline" else f"__{self.variant}"

    def processed_path(self, filename: str) -> Path:
        stem, _, ext = filename.rpartition(".")
        return self.processed_dir / f"{stem}{self.output_suffix()}.{ext}"

    def report_path(self, filename: str) -> Path:
        stem, _, ext = filename.rpartition(".")
        return self.report_dir / f"{stem}{self.output_suffix()}.{ext}"

    @property
    def model_node_path(self) -> Path:
        return self.processed_path(MODEL_NODE_FILENAME)

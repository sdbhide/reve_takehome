"""Stage 5 - resolve duplicates, aliases and overlapping geographies.

Candidate generation is deliberately broad; merging is deliberately conservative.
Two records are merged only when their identity is effectively certain.  Records
that merely overlap - co-located municipalities, boroughs of a parent city,
administrative units containing other records - keep their identity but lose the
right to contribute population mass twice.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import CleaningConfig
from ..geo import haversine_km, neighbour_pairs
from ..io_utils import Artifacts
from ..normalize import name_similarity
from ..reference import PARENT_CHILD_SETTLEMENTS
from ..registry import DecisionLog

REL_EXACT = "Exact_Duplicate"
REL_ALIAS = "Alias_Of_Same_Settlement"
REL_ALT_LANGUAGE = "Alternate_Language_Name"
REL_CO_LOCATED = "Co_Located_Distinct_Settlement"
REL_PARENT_CHILD = "Parent_Child_Geography"
REL_NESTED_ADMIN = "Nested_Administrative_Geography"
REL_ADJACENT = "Adjacent_Distinct_Cities"
REL_AMBIGUOUS = "Ambiguous_Relationship"
REL_NONE = "Not_A_Duplicate"

#: Most to least severe, used when a record takes part in several pairs.
RELATIONSHIP_PRECEDENCE: tuple[str, ...] = (
    REL_EXACT,
    REL_ALIAS,
    REL_ALT_LANGUAGE,
    REL_NESTED_ADMIN,
    REL_PARENT_CHILD,
    REL_AMBIGUOUS,
    REL_CO_LOCATED,
    REL_ADJACENT,
    REL_NONE,
)

REVIEW_RELATIONSHIPS = frozenset(
    {REL_AMBIGUOUS, REL_CO_LOCATED, REL_PARENT_CHILD, REL_NESTED_ADMIN}
)


class _DisjointSet:
    """Minimal union-find used to turn duplicate pairs into groups."""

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

    def groups(self) -> dict[int, list[int]]:
        clusters: dict[int, list[int]] = {}
        for item in self._parent:
            clusters.setdefault(self.find(item), []).append(item)
        return {root: sorted(members) for root, members in clusters.items()
                if len(members) > 1}


@dataclass(frozen=True)
class _Side:
    compact: str
    core: str
    region: str
    country: str
    population: float
    admin_total: bool


def run(
    frame: pd.DataFrame,
    config: CleaningConfig,
    artifacts: Artifacts,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.reset_index(drop=True).copy()
    sides = _build_sides(out)

    candidates = _generate_candidates(out, config)
    pairs = _classify(candidates, sides, config)

    out = _apply_merges(out, pairs, config, log)
    out = _apply_overlaps(out, pairs, sides, config, log)
    out = _summarise_relationships(out, pairs)

    _write_artifacts(out, pairs, artifacts, config)
    return out


# ------------------------------------------------------------------- candidates
def _build_sides(frame: pd.DataFrame) -> list[_Side]:
    populations = frame["Population_Clean"].astype("Float64").to_numpy(
        dtype=float, na_value=np.nan
    )
    return [
        _Side(
            compact=compact,
            core=core,
            region=region,
            country=country,
            population=population,
            admin_total=bool(admin_total),
        )
        for compact, core, region, country, population, admin_total in zip(
            frame["City_Match_Compact"],
            frame["City_Match_Core"],
            frame["State_Match_Core"],
            frame["Country_Match"],
            populations,
            frame["Population_Possible_Administrative_Total"],
        )
    ]


def _pairs_from_groups(keys: Iterable[str]) -> Iterator[tuple[int, int]]:
    buckets: dict[str, list[int]] = {}
    for position, key in enumerate(keys):
        if key:
            buckets.setdefault(key, []).append(position)
    for members in buckets.values():
        if len(members) < 2:
            continue
        for index, left in enumerate(members):
            for right in members[index + 1:]:
                yield left, right


def _generate_candidates(
    frame: pd.DataFrame, config: CleaningConfig
) -> dict[tuple[int, int], dict]:
    """Broad candidate generation (Roadmap 5, candidate-generation rules)."""
    latitude = frame["Latitude_Clean"].to_numpy(dtype=float)
    longitude = frame["Longitude_Clean"].to_numpy(dtype=float)
    countries = frame["Country_Match"].to_numpy()
    candidates: dict[tuple[int, int], dict] = {}

    def add(left: int, right: int, source: str, distance: float | None = None) -> None:
        key = (min(left, right), max(left, right))
        entry = candidates.setdefault(key, {"sources": set(), "distance_km": None})
        entry["sources"].add(source)
        if distance is not None and (
            entry["distance_km"] is None or distance < entry["distance_km"]
        ):
            entry["distance_km"] = distance

    # 1. identical normalized city + region + country
    identity_key = (
        frame["City_Match"] + "|" + frame["State_Match"] + "|" + frame["Country_Match"]
    ).where(frame["City_Match"] != "", "")
    for left, right in _pairs_from_groups(identity_key):
        add(left, right, "identical_city_region_country")

    # 2. identical coordinates (regardless of name or country)
    for left, right in _pairs_from_groups(frame["Coordinate_Key"]):
        add(left, right, "identical_coordinates", 0.0)

    # 3/4. spatial neighbours: same name nearby, or similar name very close
    radius = max(config.alias_km, config.similar_name_km)
    compact = frame["City_Match_Compact"].to_numpy()
    core = frame["City_Match_Core"].to_numpy()
    for left, right, distance in neighbour_pairs(
        latitude, longitude, radius, labels=countries
    ):
        if compact[left] and compact[left] == compact[right]:
            if distance <= config.alias_km:
                add(left, right, "same_name_nearby", distance)
            else:
                add(left, right, "same_name_adjacent", distance)
        elif distance <= config.similar_name_km:
            if name_similarity(core[left], core[right]) >= config.similar_name_ratio:
                add(left, right, "similar_name_nearby", distance)

    # 5. curated parent/child settlement relationships
    exact_names = frame["City_Match"].to_numpy()
    for (country, parent), children in PARENT_CHILD_SETTLEMENTS.items():
        in_country = np.flatnonzero(countries == country)
        if in_country.size == 0:
            continue
        parents = in_country[exact_names[in_country] == parent]
        if parents.size == 0:
            continue
        child_positions = in_country[np.isin(exact_names[in_country], list(children))]
        for parent_position in parents:
            for child_position in child_positions:
                distance = float(
                    haversine_km(
                        latitude[parent_position],
                        longitude[parent_position],
                        latitude[child_position],
                        longitude[child_position],
                    )
                )
                if distance <= config.parent_child_km:
                    add(parent_position, child_position, "parent_child_registry", distance)

    # 6. records nested inside a suspected administrative total
    admin_positions = np.flatnonzero(
        frame["Population_Possible_Administrative_Total"].to_numpy()
    )
    for admin_position in admin_positions:
        same_country = np.flatnonzero(countries == countries[admin_position])
        distances = haversine_km(
            latitude[admin_position],
            longitude[admin_position],
            latitude[same_country],
            longitude[same_country],
        )
        within = same_country[np.nan_to_num(distances, nan=np.inf) <= config.admin_nested_km]
        for position in within:
            if position != admin_position:
                add(
                    admin_position,
                    position,
                    "administrative_containment",
                    float(
                        haversine_km(
                            latitude[admin_position],
                            longitude[admin_position],
                            latitude[position],
                            longitude[position],
                        )
                    ),
                )
    return candidates


# ---------------------------------------------------------------- classification
def _classify(
    candidates: dict[tuple[int, int], dict],
    sides: list[_Side],
    config: CleaningConfig,
) -> pd.DataFrame:
    rows = []
    for (left, right), meta in candidates.items():
        a, b = sides[left], sides[right]
        distance = meta["distance_km"]
        if distance is None:
            distance = float("nan")
        sources = ",".join(sorted(meta["sources"]))
        similarity = name_similarity(a.core, b.core)
        relationship, rationale = _relationship(
            a, b, distance, sources, similarity, config
        )
        rows.append(
            {
                "left_position": left,
                "right_position": right,
                "candidate_sources": sources,
                "distance_km": round(float(distance), 4)
                if distance == distance
                else np.nan,
                "name_similarity": round(similarity, 4),
                "same_compact_name": bool(a.compact and a.compact == b.compact),
                "same_region": _same_region(a, b, config.region_similarity_ratio),
                "left_population": a.population,
                "right_population": b.population,
                "Entity_Relationship": relationship,
                "classification_rationale": rationale,
            }
        )
    pairs = pd.DataFrame(rows)
    if pairs.empty:
        pairs = pd.DataFrame(
            columns=[
                "left_position",
                "right_position",
                "candidate_sources",
                "distance_km",
                "name_similarity",
                "same_compact_name",
                "same_region",
                "left_population",
                "right_population",
                "Entity_Relationship",
                "classification_rationale",
            ]
        )
    pairs["merge_decision"] = pairs["Entity_Relationship"].isin(
        config.merge_relationships
    )
    return pairs


def _same_region(a: _Side, b: _Side, ratio: float = 0.85) -> bool:
    """Whether two region strings plausibly name the same administrative unit.

    The source spells regions inconsistently ("michoacan" / "michoacan de
    ocampo", "marrakech safi" / "marrakesh safi"), so an exact string test would
    treat obvious spelling variants as evidence that two records are different
    places.  Prefix containment is required rather than token overlap, which
    keeps genuinely distinct neighbours apart ("virginia" is not a prefix of
    "west virginia", "york" is not a prefix of "new york").
    """
    if not a.region or not b.region:
        return True  # a missing region is not evidence of a different place
    if a.region == b.region:
        return True
    shorter, longer = sorted((a.region, b.region), key=len)
    if longer.startswith(shorter + " "):
        return True
    return name_similarity(a.region, b.region) >= ratio


def _population_consistent(a: _Side, b: _Side, config: CleaningConfig) -> bool:
    if not np.isfinite(a.population) or not np.isfinite(b.population):
        return True  # one side unknown - population cannot contradict identity
    if a.population <= 0 or b.population <= 0:
        return True
    larger, smaller = max(a.population, b.population), min(a.population, b.population)
    return larger / smaller <= config.alias_population_ratio


def _relationship(
    a: _Side,
    b: _Side,
    distance: float,
    sources: str,
    similarity: float,
    config: CleaningConfig,
) -> tuple[str, str]:
    same_country = a.country == b.country
    same_name = bool(a.compact) and a.compact == b.compact
    same_region = _same_region(a, b, config.region_similarity_ratio)
    finite = distance == distance

    if (a.admin_total or b.admin_total) and same_country and finite:
        if distance <= config.admin_nested_km:
            return (
                REL_NESTED_ADMIN,
                "One side is a suspected administrative total containing the other.",
            )
    if "parent_child_registry" in sources:
        return (
            REL_PARENT_CHILD,
            "Declared parent settlement / constituent district relationship.",
        )
    if same_name and same_country and same_region and finite and distance <= config.exact_duplicate_km:
        return (
            REL_EXACT,
            f"Identical name and region within {config.exact_duplicate_km} km.",
        )
    if same_name and same_country and finite and distance <= config.alias_km:
        if same_region and _population_consistent(a, b, config):
            return (
                REL_ALIAS,
                "Equivalent name in the same region with consistent population.",
            )
        reason = (
            "different administrative region"
            if not same_region
            else "populations differ by more than the alias ratio"
        )
        return (
            REL_AMBIGUOUS,
            f"Identical name within {config.alias_km} km but {reason}.",
        )
    if finite and distance == 0.0 and not same_name:
        return (
            REL_CO_LOCATED,
            "Distinct names sharing one coordinate; not merged automatically.",
        )
    if (
        finite
        and distance <= config.similar_name_km
        and similarity >= config.similar_name_ratio
    ):
        return (
            REL_AMBIGUOUS,
            "Similar names in close proximity; stronger evidence required to merge.",
        )
    if finite and distance <= config.adjacent_km:
        return (REL_ADJACENT, "Nearby but distinct settlements; retained separately.")
    return (REL_NONE, "Candidate rejected by all duplicate rules.")


# --------------------------------------------------------------------- outcomes
def _apply_merges(
    frame: pd.DataFrame,
    pairs: pd.DataFrame,
    config: CleaningConfig,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()
    out["Duplicate_Group_ID"] = pd.Series([pd.NA] * len(out), dtype="object")
    out["Primary_Model_Node"] = np.ones(len(out), dtype=bool)
    out["Alias_Record"] = np.zeros(len(out), dtype=bool)
    out["Mapped_To_Source_Record_ID"] = pd.Series([pd.NA] * len(out), dtype="object")
    out["Merged_Record_Count"] = np.ones(len(out), dtype=int)

    merges = pairs.loc[pairs["merge_decision"]]
    dsu = _DisjointSet()
    for left, right in zip(merges["left_position"], merges["right_position"]):
        dsu.union(int(left), int(right))

    population = out["Population_Clean"].astype("Float64").to_numpy(
        dtype=float, na_value=-1.0
    )
    decimals = out["Coordinate_Decimal_Places"].to_numpy()
    usable = out["Coordinate_Eligible_For_Model"].to_numpy()
    source_ids = out["Source_Record_ID"].to_numpy()

    for group_number, (_, members) in enumerate(sorted(dsu.groups().items()), start=1):
        group_id = f"DUP-{group_number:06d}"
        primary = max(
            members,
            key=lambda position: (
                bool(usable[position]),
                population[position],
                int(decimals[position]),
                # Deterministic tie-break: earliest source record wins.
                -int(str(source_ids[position]).split("-")[-1]),
            ),
        )
        for position in members:
            out.loc[position, "Duplicate_Group_ID"] = group_id
            out.loc[position, "Merged_Record_Count"] = len(members)
            if position != primary:
                out.loc[position, "Primary_Model_Node"] = False
                out.loc[position, "Alias_Record"] = True
                out.loc[position, "Mapped_To_Source_Record_ID"] = source_ids[primary]

    merged_groups = len(dsu.groups())
    aliases = int(out["Alias_Record"].sum())
    log.record(
        stage=5,
        rule_id="S5.02",
        decision=(
            f"{merged_groups} duplicate group(s) merged, retiring {aliases} record(s) "
            "into aliases."
        ),
        rationale=(
            "Merging is restricted to "
            f"{', '.join(config.merge_relationships)}. Within a group the record "
            "with a usable coordinate and the largest population is kept as the "
            "authoritative node; the others remain available as label aliases and "
            "in the crosswalk, so no population is summed."
        ),
        rows_affected=aliases,
    )
    return out


def _apply_overlaps(
    frame: pd.DataFrame,
    pairs: pd.DataFrame,
    sides: list[_Side],
    config: CleaningConfig,
    log: DecisionLog,
) -> pd.DataFrame:
    out = frame.copy()
    out["Population_Double_Count_Risk"] = np.zeros(len(out), dtype=bool)
    out["Nested_Geography"] = np.zeros(len(out), dtype=bool)
    out["Manual_Entity_Review_Required"] = np.zeros(len(out), dtype=bool)

    population = out["Population_Clean"].astype("Float64").to_numpy(
        dtype=float, na_value=-1.0
    )

    # 1. Unresolved same-name overlaps: keep one authoritative population.
    unresolved = pairs.loc[
        (pairs["Entity_Relationship"] == REL_AMBIGUOUS)
        & pairs["same_compact_name"]
        & (pairs["left_population"] > 0)
        & (pairs["right_population"] > 0)
    ]
    dsu = _DisjointSet()
    for left, right in zip(unresolved["left_position"], unresolved["right_position"]):
        dsu.union(int(left), int(right))
    suppressed = 0
    for members in dsu.groups().values():
        keeper = max(members, key=lambda position: population[position])
        for position in members:
            out.loc[position, "Manual_Entity_Review_Required"] = True
            if position != keeper and config.suppress_unresolved_overlap_mass:
                out.loc[position, "Population_Double_Count_Risk"] = True
                out.loc[position, "Population_Possible_Duplicate"] = True
                out.loc[position, "Population_Status"] = "Suspected_Duplicate_Count"
                suppressed += 1

    # 2. Parent / child settlements: the child population sits inside the parent.
    nested_children = 0
    for _, row in pairs.loc[pairs["Entity_Relationship"] == REL_PARENT_CHILD].iterrows():
        left, right = int(row["left_position"]), int(row["right_position"])
        child = left if population[left] < population[right] else right
        parent = right if child == left else left
        out.loc[child, "Population_Double_Count_Risk"] = True
        out.loc[child, "Population_Possible_Nested_Geography"] = True
        out.loc[child, "Population_Status"] = "Suspected_Nested_Count"
        out.loc[child, "Nested_Geography"] = True
        out.loc[[child, parent], "Manual_Entity_Review_Required"] = True
        nested_children += 1

    # 3. Administrative units containing other records in the file.
    nested_admin = pairs.loc[pairs["Entity_Relationship"] == REL_NESTED_ADMIN]
    admin_positions: set[int] = set()
    for left, right in zip(nested_admin["left_position"], nested_admin["right_position"]):
        for position in (int(left), int(right)):
            if sides[position].admin_total:
                admin_positions.add(position)
    for position in admin_positions:
        out.loc[position, "Nested_Geography"] = True
        out.loc[position, "Population_Possible_Nested_Geography"] = True
        out.loc[position, "Population_Double_Count_Risk"] = True
        out.loc[position, "Manual_Entity_Review_Required"] = True

    # 4. Co-located distinct settlements are kept whole but escalated when large.
    co_located = pairs.loc[pairs["Entity_Relationship"] == REL_CO_LOCATED]
    for left, right in zip(co_located["left_position"], co_located["right_position"]):
        for position in (int(left), int(right)):
            if population[position] >= config.manual_review_population:
                out.loc[position, "Manual_Entity_Review_Required"] = True

    log.record(
        stage=5,
        rule_id="S5.09",
        decision=(
            f"{suppressed} record(s) lost population-mass eligibility to unresolved "
            f"same-name overlap, {nested_children} to parent/child nesting and "
            f"{len(admin_positions)} to administrative containment."
        ),
        rationale=(
            "Roadmap 5 population-aggregation policy: overlapping populations are "
            "never summed. One authoritative record keeps the population and the "
            "rest stay in the dataset as assignable nodes."
            if config.suppress_unresolved_overlap_mass
            else "Variant setting keeps overlapping populations in local mass."
        ),
        rows_affected=int(out["Population_Double_Count_Risk"].sum()),
    )
    return out


def _summarise_relationships(frame: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    candidate = np.zeros(len(out), dtype=bool)
    rank = {name: index for index, name in enumerate(RELATIONSHIP_PRECEDENCE)}
    best = np.full(len(out), len(RELATIONSHIP_PRECEDENCE) - 1, dtype=int)

    if not pairs.empty:
        positions = np.concatenate(
            [
                pairs["left_position"].to_numpy(dtype=int),
                pairs["right_position"].to_numpy(dtype=int),
            ]
        )
        ranks = np.tile(
            pairs["Entity_Relationship"].map(rank).to_numpy(dtype=int), 2
        )
        candidate[positions] = True
        np.minimum.at(best, positions, ranks)

    out["Entity_Relationship"] = np.asarray(RELATIONSHIP_PRECEDENCE, dtype=object)[best]
    relationship = out["Entity_Relationship"].to_numpy()
    out["Duplicate_Candidate"] = candidate
    for name in RELATIONSHIP_PRECEDENCE[:-1]:
        out[name] = relationship == name
    out.loc[
        out["Entity_Relationship"].isin(REVIEW_RELATIONSHIPS),
        "Manual_Entity_Review_Required",
    ] = True
    return out


def _write_artifacts(
    frame: pd.DataFrame,
    pairs: pd.DataFrame,
    artifacts: Artifacts,
    config: CleaningConfig,
) -> None:
    identity = frame[
        ["Source_Record_ID", "City_Display", "State_Display", "Country_Display",
         "Latitude_Clean", "Longitude_Clean", "Population_Clean"]
    ]
    detailed = pairs.copy()
    if not detailed.empty:
        left = identity.add_prefix("left_").reset_index(drop=True)
        right = identity.add_prefix("right_").reset_index(drop=True)
        detailed = detailed.join(
            left.loc[detailed["left_position"].to_numpy()].reset_index(drop=True)
        ).join(
            right.loc[detailed["right_position"].to_numpy()].reset_index(drop=True)
        )
        detailed["review_priority"] = np.where(
            detailed[["left_population", "right_population"]].max(axis=1)
            >= config.manual_review_population,
            1,
            2,
        )
        detailed = detailed.sort_values(
            ["review_priority", "Entity_Relationship", "distance_km"]
        )

    artifacts.output("duplicate_candidates.csv", detailed)
    artifacts.output(
        "entity_resolution.csv",
        frame[
            [
                "Source_Record_ID",
                "City_Display",
                "State_Display",
                "Country_Display",
                "Duplicate_Group_ID",
                "Entity_Relationship",
                "Duplicate_Candidate",
                "Primary_Model_Node",
                "Alias_Record",
                "Mapped_To_Source_Record_ID",
                "Nested_Geography",
                "Population_Double_Count_Risk",
                "Manual_Entity_Review_Required",
            ]
        ],
    )
    artifacts.output(
        "alias_table.csv",
        frame.loc[
            frame["Alias_Record"],
            [
                "Source_Record_ID",
                "Mapped_To_Source_Record_ID",
                "Duplicate_Group_ID",
                "City_Display",
                "City_Match",
                "State_Display",
                "Country_Display",
                "Population_Raw",
            ],
        ],
    )
    artifacts.report(
        "unresolved_overlaps.csv",
        detailed.loc[detailed["Entity_Relationship"].isin(REVIEW_RELATIONSHIPS)]
        if not detailed.empty
        else detailed,
    )
    artifacts.report(
        "population_double_count_risk.csv",
        frame.loc[
            frame["Population_Double_Count_Risk"],
            [
                "Source_Record_ID",
                "City_Display",
                "State_Display",
                "Country_Display",
                "Population_Raw",
                "Population_Status",
                "Entity_Relationship",
                "Duplicate_Group_ID",
            ],
        ],
    )

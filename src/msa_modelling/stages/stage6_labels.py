"""Blueprint Stage 6 - generate human-readable metro labels.

Rank a cluster's cities by population, concatenate the leading one to three, and
append "MSA": "New York-Newark MSA".  Only cities the cleaning phase marked
``Eligible_For_Metro_Label`` may appear, so a cluster is never named after an
administrative region total, a placeholder name, or a settlement whose
population is unknown.

Cities that join no cluster are labelled "Non-Metro: <City>".
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from msa_cleaning.geo import haversine_km

from ..config import ModellingConfig
from ..population import COUNTED_POPULATION, with_counted_population
from .stage4_assignment import CLASSIFICATION_NON_METRO


def run(
    nodes: pd.DataFrame, hubs: pd.DataFrame, config: ModellingConfig
) -> tuple[pd.DataFrame, pd.DataFrame]:
    out = nodes.copy()
    labels = _cluster_labels(out, config)

    out["Metro_Label"] = out["Metro_ID"].map(labels).astype("object")
    non_metro = out["Metro_Classification"].to_numpy() == CLASSIFICATION_NON_METRO
    out.loc[non_metro, "Metro_Label"] = [
        f"{config.non_metro_prefix}: {city}"
        for city in out.loc[non_metro, "City_Display"]
    ]

    hubs = hubs.copy()
    if len(hubs):
        hubs["Metro_Label"] = hubs["Metro_ID"].map(labels)
        summary = _cluster_summary(out)
        hubs = hubs.merge(summary, on="Metro_ID", how="left")
    else:  # pragma: no cover - only when no core is detected at all
        hubs["Metro_Label"] = pd.Series(dtype="object")
    return out, hubs


def _cluster_labels(nodes: pd.DataFrame, config: ModellingConfig) -> dict[str, str]:
    """One label per cluster, disambiguated when two clusters would collide."""
    members = nodes.loc[nodes["Metro_ID"].notna()]
    labels: dict[str, str] = {}
    context: dict[str, str] = {}

    for metro_id, group in members.groupby("Metro_ID"):
        namers = group.loc[group["Eligible_For_Metro_Label"]]
        if namers.empty:
            namers = group
        ranked = namers.sort_values("Population_Clean", ascending=False)
        leader = ranked.iloc[0]
        chosen = [str(leader["City_Display"])]
        chosen_points = [(float(leader["Latitude_Clean"]), float(leader["Longitude_Clean"]))]
        threshold = float(leader["Population_Clean"] or 0.0) * config.label_min_share

        for _, row in ranked.iloc[1:].iterrows():
            if len(chosen) >= config.label_max_cities:
                break
            population = float(row["Population_Clean"] or 0.0)
            name = str(row["City_Display"])
            if population < threshold or name in chosen:
                continue
            # Two records almost on top of each other are one place under two
            # names - Cologne and Koln, St Paul and Saint Paul - and naming both
            # makes the label look like a mistake. Genuine polycentric pairs
            # (Minneapolis and St Paul, 14 km apart) survive this test.
            point = (float(row["Latitude_Clean"]), float(row["Longitude_Clean"]))
            if any(
                float(haversine_km(point[0], point[1], other[0], other[1]))
                <= config.label_dedup_km
                for other in chosen_points
            ):
                continue
            chosen.append(name)
            chosen_points.append(point)

        labels[str(metro_id)] = f"{'-'.join(chosen)} {config.label_suffix}"
        context[str(metro_id)] = str(leader["State_Display"] or leader["Country_Display"])

    # Two distant clusters can legitimately produce the same name (several
    # "Springfield MSA"). Append the leading city's region so every label in the
    # delivered file identifies exactly one cluster.
    counts: dict[str, int] = {}
    for label in labels.values():
        counts[label] = counts.get(label, 0) + 1
    for metro_id, label in list(labels.items()):
        if counts[label] > 1 and context[metro_id]:
            labels[metro_id] = f"{label} ({context[metro_id]})"
    return labels


def _cluster_summary(nodes: pd.DataFrame) -> pd.DataFrame:
    # Only mass-eligible population counts. A nested borough or an
    # administrative region total keeps its cleaned value but must not be added
    # back into the cluster total through the side door.  The same rule governs
    # the evaluation stage's population share - see ``msa_modelling.population``.
    members = with_counted_population(nodes.loc[nodes["Metro_ID"].notna()])
    grouped = members.groupby("Metro_ID")
    summary = pd.DataFrame(
        {
            "Member_Count": grouped.size(),
            "Cluster_Population": grouped[COUNTED_POPULATION].sum(),
            "Max_Spoke_Distance_Km": grouped["Distance_To_Hub_Centre_Km"].max().round(2),
            "Mean_Assignment_Confidence": grouped["Assignment_Confidence"]
            .mean()
            .round(4),
            "Country_Count": grouped["Country_Match"].nunique(),
        }
    ).reset_index()
    summary["Is_Cross_Border"] = summary["Country_Count"] > 1
    summary["Cluster_Population"] = summary["Cluster_Population"].astype(float)
    return summary


def non_metro_label(city: str, config: ModellingConfig) -> str:
    return f"{config.non_metro_prefix}: {city}"


def label_collisions(nodes: pd.DataFrame) -> np.ndarray:
    """Metro labels shared by more than one cluster (should be empty)."""
    metro = nodes.loc[nodes["Metro_ID"].notna(), ["Metro_ID", "Metro_Label"]]
    per_label = metro.drop_duplicates().groupby("Metro_Label")["Metro_ID"].nunique()
    return per_label[per_label > 1].index.to_numpy()

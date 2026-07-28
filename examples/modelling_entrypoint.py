#!/usr/bin/env python3
"""How the modelling phase starts from the cleaned data.

This is not the model - that lives in ``src/msa_modelling`` and runs via
``python run_modelling.py``.  This is the handoff itself: the few lines the MSA
generation pipeline begins with, printed as a summary so the contract between
the two phases stays concrete and checkable.

    python examples/modelling_entrypoint.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from msa_cleaning.model_input import (  # noqa: E402
    MODEL_FEATURE_COLUMNS,
    anchor_candidates,
    assignable_nodes,
    label_candidates,
    load_crosswalk,
    load_model_nodes,
    local_mass_nodes,
    model_features,
    validation_subset,
)


def main() -> int:
    nodes = load_model_nodes()          # data/processed/msa_model_nodes.csv
    crosswalk = load_crosswalk()        # every source record -> its node

    print(f"Model nodes                 : {len(nodes):,}")
    print(f"Source records covered      : {len(crosswalk):,}")
    print()
    print("Blueprint Stage 2 - candidate metropolitan cores")
    print(f"  anchor candidates         : {len(anchor_candidates(nodes)):,}")
    print(f"  local-mass contributors   : {len(local_mass_nodes(nodes)):,}")
    print("Blueprint Stage 4 - spoke assignment")
    print(f"  assignable nodes          : {len(assignable_nodes(nodes)):,}")
    print("Blueprint Stage 6 - labelling")
    print(f"  label candidates          : {len(label_candidates(nodes)):,}")
    print("Blueprint Stage 7 - validation")
    print(f"  higher-confidence rows    : {len(validation_subset(nodes)):,}")
    print()

    features = model_features(nodes)
    print(f"Permitted model features    : {', '.join(MODEL_FEATURE_COLUMNS)}")
    print(f"Traditional MSA in features : {any('msa' in c.lower() for c in features)}")
    print()

    countries = nodes.loc[
        nodes["Country_Relative_Statistics_Eligible"], "Country_Match"
    ].nunique()
    print(
        f"Countries with enough support for country-relative thresholds: {countries}"
    )
    print(
        "Everything else the model needs - distance, mass, gravity - is computed "
        "from Latitude_Clean, Longitude_Clean and Population_Clean."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

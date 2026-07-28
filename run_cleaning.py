#!/usr/bin/env python3
"""Run the MSA data-cleaning pipeline.

    python run_cleaning.py                       # baseline cleaned dataset
    python run_cleaning.py --all-variants        # plus the sensitivity sets
    python run_cleaning.py --strict              # fail on a blocking QA gate

Writes ``data/processed/msa_model_nodes.csv`` - the input for the modelling
phase - along with the supporting cleaning deliverables and QA reports.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from msa_cleaning.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

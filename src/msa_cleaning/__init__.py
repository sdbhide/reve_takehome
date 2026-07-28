"""Data cleaning for operational MSA generation.

Implements the ten stages of ``MSA_Data_Cleaning_Roadmap.md`` and produces the
model-ready settlement-node table that ``MSA_Modelling_Blueprint.md`` consumes.

Typical use::

    python run_cleaning.py                     # writes data/processed/msa_model_nodes.csv

    from msa_cleaning.model_input import load_model_nodes, anchor_candidates
    nodes = load_model_nodes()
    anchors = anchor_candidates(nodes)
"""

from __future__ import annotations

from .config import VARIANTS, CleaningConfig
from .pipeline import CleaningResult, run_cleaning

__all__ = ["CleaningConfig", "CleaningResult", "VARIANTS", "run_cleaning"]
__version__ = "1.0.0"

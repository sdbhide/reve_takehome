"""Operational MSA generation.

Implements `MSA_Modelling_Blueprint.md` Stages 2-7 over the settlement nodes
produced by the cleaning phase, and writes the delivered CSV:

    City, State, Latitude, Longitude, Population, Traditional MSA, Your MSA

Typical use::

    python run_modelling.py

    from msa_modelling import ModellingConfig, run_modelling
    result = run_modelling(ModellingConfig(anchor_score_threshold=0.40))
"""

from __future__ import annotations

from .config import ModellingConfig
from .pipeline import ModellingResult, run_modelling

__all__ = ["ModellingConfig", "ModellingResult", "run_modelling"]
__version__ = "1.0.0"

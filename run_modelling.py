#!/usr/bin/env python3
"""Run the MSA generation model over the cleaned settlement nodes.

    python run_modelling.py                  # writes data/output/msa_assignments.csv
    python run_modelling.py --tune           # parameter sweep + evaluation report
    python run_modelling.py --cleaning-variant strict_population

Requires `python run_cleaning.py` to have produced the cleaned input first.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from msa_modelling.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

# Notebook blocks

The four cells of `MSA_Demonstration.ipynb`, kept as plain files so they can be
reviewed and edited before being assembled into the notebook.

| Order | File | Cell type |
|---|---|---|
| 1 | [`01_data_cleaning.md`](01_data_cleaning.md) | markdown |
| 2 | [`02_data_cleaning.py`](02_data_cleaning.py) | code |
| 3 | [`03_data_modelling.md`](03_data_modelling.md) | markdown |
| 4 | [`04_data_modelling.py`](04_data_modelling.py) | code |

Each file is one cell — paste its full contents into a single cell of that
type, in this order, and run all. That regenerates
`data/output/msa_assignments.csv`, the deliverable.

## How the cells depend on each other

Cell 2 sets up everything cell 4 reuses: `ROOT`, `PROCESSED_DIR`,
`REPORT_DIR`, the `raw` source frame, and the `show()` / `counts()` display
helpers. Cell 4 runs on the cleaned nodes cell 2 wrote. So the notebook must be
run in order, from a fresh kernel, top to bottom.

Cell 2 locates the repository by walking up from the working directory until it
finds `src/msa_cleaning`, so the notebook works from the repository root or
from a subfolder such as `notebooks/`.

## Requirements

`pandas`, `numpy` (from [`requirements.txt`](../requirements.txt)) and
`ipython`, which Jupyter already provides. No plotting library is used, so the
notebook runs on the repository's stated dependencies.

Cell 4 reads `data/reports/modelling_sensitivity_results.csv` if it is present
and says how to generate it if it is not — the notebook never runs the
sensitivity sweep itself, which takes considerably longer than a single run.

## Runtime

About 13 seconds for cell 2 and 12 seconds for cell 4 on the supplied sample.

## What is not here

An FAQ markdown section, which will be written separately. The two markdown
cells are deliberately short and point detail elsewhere.

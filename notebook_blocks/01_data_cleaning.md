# 1. Data Cleaning

Everything the metropolitan model can conclude is decided here. The model reads
only three things from each record — where a settlement is, how many people it
holds, and whether it is a distinct settlement at all — so a misreading of any
of them propagates straight into the metros.

Three failure modes matter most:

- A **duplicate or alias** counted twice inflates local population mass and can
  manufacture a metropolitan core out of one city listed under two names.
- An **administrative-region total** — a province, a prefecture — sits at a
  territorial centroid carrying the population of the cities inside it, and
  looks exactly like one very large city.
- A **zero population** may mean "nobody lives here" or "not supplied". Read as
  the first, it silently deletes mass; imputed, it invents mass that was never
  measured.

The pipeline therefore never edits or drops a source record. It standardises
values alongside the originals, then decides *separately* whether each
settlement may:

- become a metropolitan anchor,
- contribute population mass,
- be assigned to a metro,
- appear in a generated label,
- or be used for validation.

Those five eligibility flags are the entire contract with the modelling phase.
`Traditional MSA` is held out of all of them and used only afterwards as a
screened US reference, so the field the model is checked against can never leak
into the model itself.

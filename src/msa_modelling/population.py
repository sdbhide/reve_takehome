"""One definition of the population the model is allowed to count.

The cleaning phase keeps every population it was given, including the ones it
decided must not be added up: an administrative region total that already
contains its own cities, a nested borough, a duplicate reported twice under two
spellings.  ``Eligible_For_Local_Mass`` is the flag that says which of them may
enter a sum.

Anything that aggregates population - cluster totals, the share of the world
placed in a metro, the population column of a sensitivity table - has to apply
that flag, or the numbers quietly re-admit the records the cleaning phase spent
its effort excluding.  Keeping the rule in one function is what stops the
labelling stage and the evaluation stage from drifting apart.

Settlements whose population is unknown still count in *settlement* metrics -
they are placed geographically like any other node - but contribute nothing to
population totals, which is the honest treatment of an unknown value.
"""

from __future__ import annotations

import pandas as pd

#: Name of the column the helpers below add to a working frame.
COUNTED_POPULATION = "Counted_Population"


def counted_population(nodes: pd.DataFrame) -> pd.Series:
    """The population of each node that may be summed, zero where it may not."""
    return (
        nodes["Population_Clean"]
        .where(nodes["Eligible_For_Local_Mass"], other=0.0)
        .fillna(0.0)
        .astype(float)
    )


def with_counted_population(nodes: pd.DataFrame) -> pd.DataFrame:
    """A copy of ``nodes`` carrying the counted-population column."""
    out = nodes.copy()
    out[COUNTED_POPULATION] = counted_population(out)
    return out

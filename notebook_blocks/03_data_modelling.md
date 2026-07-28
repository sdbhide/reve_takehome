# 2. Metropolitan-Area Modelling

A deterministic geospatial clustering and allocation algorithm — no training,
no fitted labels. It approximates metropolitan settlement systems from the two
signals the supplied data actually contains: population concentration and
great-circle distance.

**Find the cores.** Surrounding population is measured for every settlement at
several distance scales. A candidate core must clear an absolute floor — on its
own population or on the population within a tight 15-mile catchment — and then
score highly enough on a composite of settlement population, distance-decayed
local mass, and limited country-relative context, discounted when a much larger
neighbour overshadows it.

**Merge into hubs.** Cores close enough to each other, with settlement
continuity between them, merge into one polycentric hub (Dallas–Fort Worth,
Minneapolis–Saint Paul). A maximum hub span stops merging from chaining an
entire dense corridor into a single metro.

**Attach the rest.** Every remaining settlement is scored against each nearby
hub:

$$
\text{Attraction}_{ic}
=
\frac{\text{CoreMass}_{c}}{\text{DistanceToHubCentre}_{ic}^{\,2}}
$$

It joins the strongest qualifying hub, or — if no hub is close and heavy enough
— stays explicitly **non-metro**, which is a result of the model rather than a
leftover bucket. Each assignment carries a confidence score, and each cluster
gets a readable label.

The model observes no commuting flows, employment exchange, transport networks,
national borders, or terrain. Read the output as a population-and-distance
approximation of metropolitan settlement systems, not as an observed
labour-market definition.

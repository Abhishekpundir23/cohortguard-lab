# What information does a placement rule need?

27 December 2026. The [placement experiment](../PLACEMENT_RESULTS.md) asks which warm worker should share a new generation. Three precedents help separate common scheduling techniques from the remaining research question.

- [Gill's FAST paper on multilevel caching](https://www.usenix.org/legacy/event/fast08/tech/full_papers/gill/gill_html/node13.html) describes Bélády's single-level rule for evicting the item used farthest in the future. Our control looks only at jobs already ready in EDF order. Here a later first use also bounds which acknowledgments a cold reload can delay. The objective is timely delivery under changed grants, so a general optimality claim for caching would not transfer.
- [Kasperski and Zieliński](https://cs.pwr.edu.pl/zielinski/publications/papers/OR2014_id20.pdf#page=1) study scheduling with uncertain parameters and weighted late-job counts across scenarios. Their minimax formulation concerns job order. This fixture fixes the order, chooses a worker and weights several single-withdrawal scenarios equally. Counting late jobs across possible futures has clear precedent.
- [DieHard](https://research.google/pubs/diehard-reliable-scheduling-to-survive-correlated-failures-in-cloud-data-centers/) considers replica placement when power or network failures affect several machines together. In this lab sharing a generation couples report outcomes through a permission change. The correlation comes from input history and the conservative release gate. This experiment contains no redundant replicas.

See also the earlier [deadline, cache and information-flow precedents](wall-clock-prior-art.md). This targeted review establishes useful controls. It cannot establish a first invention.

## Next falsification

An empty cache entry does not remove an earlier observed read from an active worker epoch. To ask whether that history helps scheduling, hold the current cache contents, deadlines, service estimates, worker age and number of origins per worker fixed. Vary the identity of a source read earlier and subsequently evicted from the application cache. Keep the authority history intact.

One possible pair has hot inputs A and B in that order. In the first history the workers previously read B and D respectively. In the second they read D and A. Each worker has exactly two recorded sources and one warm payload at dispatch. Give both histories a fresh C report and the same ready A/B queue. The controller must check all origins for every arm, even when a rule sees only warm keys or origin counts.

Compare a history-aware choice with next use, fewer origins, the two loss rules, and both proactive reset actions. Use matched unchanged and mirrored withdrawal schedules. Search for a choice that changes with history and yields more timely authorized acknowledgments after charging setup and retries. A different decision on a score tie is insufficient. If all improvement is supplied by a simple reset, or disappears when the event moves later, record that negative result.

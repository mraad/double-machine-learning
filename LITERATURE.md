# Literature: how an older well changes a new well in the same rock

Date: 2026-11-30. Companion to `GEOSPATIAL_DML_APPLICATIONS.md` (method literature). This file covers the physical and empirical literature on parent–child wells and compares it with the results of `dml.py`.

Terms: a **parent** is a well that already produces. A **child** (or infill well) is a new well drilled near it, in the same play. A **frac hit** (fracture-driven interaction, FDI) is when the child's hydraulic fractures reach the parent.

Source quality: many SPE and URTeC papers are paywalled. Where only an abstract or a trade-press summary (JPT, AOGR, Bloomberg) was read, the row says "summary". Check the original before quoting a number.

## 1. The consensus in one paragraph

Child wells usually produce less than their parents. The main cause is **depletion**: the parent has lowered the pressure and changed the stress around it, so the child's fractures grow toward the drained rock and stimulate less new rock. The loss grows as spacing shrinks and as the parent gets older (more cumulative production before the child is completed). It fades beyond about 800–1,200 ft (250–370 m) in the Permian. The Bakken is the main exception: frac hits there often *raise* the parent's output, mostly because old parents were under-stimulated. Most published numbers are raw parent-versus-child comparisons, which mix the interference effect with changes in completion design and with where operators choose to drill.

## 2. Size of the effect

| Source | Basins | Finding | Read |
|---|---|---|---|
| Lindsay et al. 2018, [SPE-189875](https://www.slb.com/resource-library/technical-paper/ost/spe-189875) | 10 US plays incl. Wolfcamp, Bone Spring, Bakken | Raw: child beats parent about 50% of the time. Normalised to lateral length and proppant: parent wins about 70% (near 80% in the Wolfcamp). Cause: depletion and competition between wells. | abstract + [JPT summary](https://jpt.spe.org/keeping-older-generation-proves-costly-and-futile-permian) |
| Zheng et al. 2019, [SPE-194310](https://www.slb.com/resource-library/technical-paper/ost/spe-194310) | Midland and Delaware, 5 plays | Parent and child produce about the same beyond 800 ft. 800–1,200 ft is the transition where the child catches up (first 12 months). | [JPT summary](https://jpt.spe.org/keeping-older-generation-proves-costly-and-futile-permian) |
| SPE-191799 (SLB) | Delaware Wolfcamp | Space children at least 900 ft from parents older than 36 months, 750 ft from parents under 12 months. | [JPT summary](https://pubs.spe.org/en/jpt/jpt-article-detail/?art=4852) |
| Unnamed Delaware study | Delaware | Child within 1,000 ft of a parent: parent outperforms by 66%. | [AOGR](https://www.aogr.com/web-exclusives/exclusive-story/model-predicts-optimal-wolfcamp-well-spacing), secondary |
| SLB, Avalon Shale | Delaware | Children about 30% less productive than parents. Simulation: 1,320 ft spacing loses 5% over 5 years, 660 ft loses 24%. | [JPT summary](https://jpt.spe.org/frac-hits-reveal-well-spacing-may-be-too-tight-completion-volumes-too-large) |
| Enverus, "The children need space" | Southern Delaware, Wolfcamp A | 11 pilots: keep infill ~1,760 ft from legacy wells. One co-completed infill forecast at about half the legacy well's volume. | [Enverus blog](https://www.enverus.com/blog/southern-delaware-the-children-need-space/) |
| Wood Mackenzie 2018 | Permian | Forecast: child EUR 20–40% below parents. | [press release](https://woodmac.com/press-releases/geology-vs-technology-how-sustainable-is-permian-tight-oil-growth), forecast not measurement |
| Tudor, Pickering, Holt 2019 | Permian | 15–20% of recoverable oil at risk from parent–child development. | [Bloomberg](https://www.bloomberg.com/news/articles/2019-09-19/permian-child-wells-may-cut-oil-recovery-up-to-20-bank-says), secondary |
| Cozby & Sharma 2022 (HFTC) | 9 US basins, public data | Child performance rises with spacing, falls with infill delay. **Parent cumulative BOE at child completion** predicts child loss better than time alone. | [abstract](https://sharma.pge.utexas.edu/bibcite/reference/551), [JPT](https://jpt.spe.org/data-analytics-study-clarifies-parent-child-well-relationships-in-unconventional-basins) |
| JPT Midland case study | Midland, ~60,000 parent–child pairs | Empirical model: child loss = sum over parents of overlap × depletion intensity × exp(−distance) × vertical-position term. | [JPT](https://jpt.spe.org/case-study-predicting-child-well-performance-degradation-in-the-midland-basin) |
| UT Austin BEG 2026, SPE Journal 31(3) | Midland | Coupled flow–geomechanics plus XGBoost/SHAP: since 2018, spacing and depletion drive productivity next to the usual factors. Later infill (5 years) gives more asymmetric fractures, so earlier infill is better. | [JPT](https://jpt.spe.org/strategic-placement-of-infill-wells-in-the-midland-basin-addressing-stress-depletion-from-parent-well-production) |
| *Fuels* 2025 | — | No child impact seen when the parent had produced under 5 months. | [MDPI](https://mdpi.com/2673-3994/6/2/29), not read in full |

## 3. The Bakken is different

| Source | Finding | Read |
|---|---|---|
| SLB, [SPE-195927](https://slb.com/resource-library/technical-paper/ost/spe-195927), "Frac hits: good or bad?" | Positive frac hits on parents are linked to under-stimulated parents. | abstract |
| EERC (Min et al.), URTeC 3862589 (2023) | ML on 17,000+ horizontal wells; about half show parent–child interaction. Beneficial hits mostly in parents with < 450 lb proppant per ft (83% of Bakken parents). | [JPT](https://jpt.spe.org/data-from-17-000-wells-tells-a-new-tale-on-bakkens-oil-boosting-frac-hits) |
| EERC, URTeC 4242737 (2025) | Child impact by spacing, parent not refractured: −15.4% (< 400 ft) to +0.6% (> 1,200 ft). Refractured parent: −9% to +5%. Modelled child 400 ft from a parent loses ~40,000 bbl in year one. | [UND Commons](https://commons.und.edu/eerc-publications/43), secondary for the numbers |
| SLB, [SPE-197078](https://www.slb.com/resource-library/technical-paper/ost/spe-197078) | One pad: child at 1,300 ft beat child at 800 ft. | abstract |
| Enverus | 2018 Bakken children ~25% below parents. | secondary |

## 4. Mechanisms

- **Depletion and stress change.** Parent production lowers pore pressure and horizontal stress. Child fractures grow asymmetrically toward the drained zone. Field evidence: asymmetric growth at the heel nearest the parent in Midland Wolfcamp B ([JPT](https://jpt.spe.org/case-study-predicting-child-well-performance-degradation-in-the-midland-basin)).
- **Shared drainage.** Even without frac hits, close wells split the same oil. More wells raise section output while each well gets "a smaller slice of the pie".
- **Frac hit damage to the parent.** King et al. (Apache, SPE-187192, 2017) list causes: stress change, proppant loss, liquid loading, rock–fluid reactions, sludge. Shut-in or pre-loading the parent "is not very effective" ([JPT](https://jpt.spe.org/oil-and-gas-producers-find-frac-hits-shale-wells-major-challenge)). ResFrac argues these alone do not explain the losses and adds conductivity and fracture-skin damage ([ResFrac](https://www.resfrac.com/blog/modeling-frac-hit-damage-resfrac)).
- **Mitigation.** Refracturing or pre-loading parents, far-field diverters, zipper fracs, co-completing wells (cube development) instead of sequential infill. One zipper-pad study with diversion found children on par with parents after normalising for lateral length and stimulation size.

## 5. Confounding and causal methods

The core problem `dml.py` addresses is recognised in the field:

- **Sweet-spotting.** Montgomery & O'Sullivan 2017, *Applied Energy* 195:344 ([MIT](https://erlweb.mit.edu/spatial-variability-tight-oil-well-productivity-and-impact-technology)): in ~4,000 Bakken/Three Forks wells, only about half of productivity gains came from technology; the rest came from location. Ignoring spatial dependence overstates technology effects.
- **Propensity scores.** Bertoncello, Oppenheim & Cordier, *Math. Geosciences* 52:619 (2020), [doi:10.1007/s11004-019-09847-z](https://link.springer.com/doi/10.1007/s11004-019-09847-z): in the Marcellus a raw 31% gain from ceramic proppant is partly location and fracture spacing.
- **Causal analysis of spacing.** SPE-204165 and SPE-205279 ([1](https://www.sciencegate.app/document/10.2118/204165-ms), [2](https://www.sciencegate.app/document/10.2118/205279-ms)) and Sakhardande 2020 ([OU thesis](https://shareok.org/handle/11244/326629)): covariate balancing by spacing group; naive averages give counterintuitive spacing curves.
- **DML in industry.** Novi Labs describes DML for spacing: production on geology, layout on geology, residual on residual ([blog](https://novilabs.com/blog/how-to-build-a-physically-sensible-model-in-world-of-biased-data-double-machine-learning/)). No results table is public. Novi separately reports minimum-spacing optima of 900 ft (Midland) and 500 ft (Delaware); the method behind those is not stated.
- **Economics.** Balthrop 2012 ([GSU dissertation](https://scholarworks.gsu.edu/econ_diss/80)) estimates common-pool production spillovers with a spatial model. Covert & Sweeney ([NBER w30548](https://www.nber.org/papers/w30548)) study *information* spillovers between neighbours, not depletion. No peer-reviewed economics paper estimating per-parent depletion in shale was found.

## 6. How `dml.py` compares

| `dml.py` result | Literature | Agreement |
|---|---|---|
| Naive slope positive, DML slope negative in both plays | Sweet-spotting (Montgomery & O'Sullivan; Bertoncello et al.; Novi) | Yes: the sign flip is what the confounding story predicts. |
| Wolfcamp Delaware: −4.3% per parent at 400 m, −2.3% at 800 m | Delaware children 30–66% below parents at close spacing | Same direction. Not the same estimand: ours is per parent, on the child, after removing confounders; theirs is a raw child-vs-parent gap. Raw gaps also include completion-design change and the parent's head start in the best rock. |
| Loss only within 400 m (rings); nothing measurable beyond | Transition at 800–1,200 ft (250–370 m) in the Permian; EERC Bakken flat beyond 1,200 ft | Yes, close match. Enverus' 1,760 ft (540 m) for Wolfcamp A is wider. |
| Bakken effect smaller (−1.0% per parent at 800 m) | Bakken interactions milder, sometimes positive | Yes. |
| "Any parent vs none" (IRM) negative; interval excludes zero within 400 m, touches or includes zero at 800 m | ~50% raw chance a child beats its parent (Lindsay) | Consistent: a binary treatment hides the distance and count gradient. |

## 7. Gaps the literature points to in `dml.py`

1. **Parent age and depletion.** The literature's strongest predictor is parent cumulative production at child completion (Cozby & Sharma; SPE-191799; Midland model). `dml.py` counts parents equally once they are 180 days old. A depletion-weighted treatment (sum of parent cumulative output before the child, or parent age bands) would match the physics better. The *Fuels* 2025 result (no impact under 5 months) supports 180 days as a minimum.
2. **Same bench versus stacked.** "Same rock" in the literature means same landing zone. `dml.py` counts parents across all zones of a play and uses zone only as a confounder. Splitting D into same-zone and other-zone parents is cheap and testable.
3. **Lateral overlap and bottom-hole spacing.** The Midland model weights each parent by lateral overlap. ERGIS has surface points only, so this stays a stated limit.
4. **Effect on the parent.** Frac hits damage (or, in the Bakken, boost) the parent. `dml.py` measures only the child. The total effect on a section is not estimated.
5. **Completion intensity.** Proppant per foot drives both child performance and Bakken frac-hit sign. ERGIS has no proppant field; completion year is the only proxy.
6. **Co-completed wells.** Cube developments complete wells together, so they are not parents of each other under the 180-day rule. They enter the control group, which may make the per-parent loss look smaller than sequential infill would give.

## Sources

- https://www.slb.com/resource-library/technical-paper/ost/spe-189875
- https://jpt.spe.org/keeping-older-generation-proves-costly-and-futile-permian
- https://www.slb.com/resource-library/technical-paper/ost/spe-194310
- https://pubs.spe.org/en/jpt/jpt-article-detail/?art=4852
- https://www.aogr.com/web-exclusives/exclusive-story/model-predicts-optimal-wolfcamp-well-spacing
- https://jpt.spe.org/frac-hits-reveal-well-spacing-may-be-too-tight-completion-volumes-too-large
- https://www.enverus.com/blog/southern-delaware-the-children-need-space/
- https://woodmac.com/press-releases/geology-vs-technology-how-sustainable-is-permian-tight-oil-growth
- https://www.bloomberg.com/news/articles/2019-09-19/permian-child-wells-may-cut-oil-recovery-up-to-20-bank-says
- https://sharma.pge.utexas.edu/bibcite/reference/551
- https://jpt.spe.org/data-analytics-study-clarifies-parent-child-well-relationships-in-unconventional-basins
- https://jpt.spe.org/case-study-predicting-child-well-performance-degradation-in-the-midland-basin
- https://jpt.spe.org/strategic-placement-of-infill-wells-in-the-midland-basin-addressing-stress-depletion-from-parent-well-production
- https://mdpi.com/2673-3994/6/2/29
- https://slb.com/resource-library/technical-paper/ost/spe-195927
- https://jpt.spe.org/data-from-17-000-wells-tells-a-new-tale-on-bakkens-oil-boosting-frac-hits
- https://commons.und.edu/eerc-publications/43
- https://www.slb.com/resource-library/technical-paper/ost/spe-197078
- https://jpt.spe.org/oil-and-gas-producers-find-frac-hits-shale-wells-major-challenge
- https://www.resfrac.com/blog/modeling-frac-hit-damage-resfrac
- https://erlweb.mit.edu/spatial-variability-tight-oil-well-productivity-and-impact-technology
- https://link.springer.com/doi/10.1007/s11004-019-09847-z
- https://www.sciencegate.app/document/10.2118/204165-ms
- https://www.sciencegate.app/document/10.2118/205279-ms
- https://shareok.org/handle/11244/326629
- https://novilabs.com/blog/how-to-build-a-physically-sensible-model-in-world-of-biased-data-double-machine-learning/
- https://scholarworks.gsu.edu/econ_diss/80
- https://www.nber.org/papers/w30548

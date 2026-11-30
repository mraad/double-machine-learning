# Spatial Double Machine Learning on ERGIS wells and US wind turbines

How much does a new oil well's production change for each older well ("parent") drilled nearby?

Operators drill the best rock most densely, so a plain comparison says nearby wells *help* production. This project uses Double Machine Learning (DML) to remove that confounding. The answer flips: each parent costs a small share of production.

Read online: [full reference](https://mraad.github.io/double-machine-learning/) · [plain-language explainer](https://mraad.github.io/double-machine-learning/explainer.html) · [wind study docs](https://mraad.github.io/double-machine-learning/wind.html) · [wind web app](https://mraad.github.io/double-machine-learning/wind-app/) · [wind explainer](https://mraad.github.io/double-machine-learning/wind-explainer.html)

![Web map of per-area effects, Wolfcamp Delaware](docs/images/map-wolfcamp-delaware.png)

## Results

Effect on log peak-month oil, wells completed 2012–2023, standard errors clustered on 10 km blocks. Each DML estimate is the median of 10 cross-fitting splits.

| Play | Radius | Wells | Naive, per parent | DML, per parent | 95% interval | Percent |
|---|---|---|---|---|---|---|
| Wolfcamp Delaware | 800 m | 7,882 | +0.0213 | −0.0231 | −0.0327 to −0.0134 | −2.28% |
| Wolfcamp Delaware | 400 m | 7,882 | +0.0281 | −0.0438 | −0.0587 to −0.0289 | −4.29% |
| Bakken Shale | 800 m | 14,778 | +0.0619 | −0.0099 | −0.0154 to −0.0043 | −0.98% |

The "any parent vs none" (IRM) estimate points the same way; its interval excludes zero within 400 m and touches or includes zero at 800 m.

With `--rings`, one model gives a separate effect per distance band. In both plays the loss comes from parents within 400 m (−4% to −6% per parent within 200 m); parents farther away show no measurable effect. So the 800 m figure is an average of a near loss and a far zero.

Treat these as a first estimate. See [Limits](#limits).

A derivative on public US wind data (`wind.py`, report in [WIND.md](WIND.md)) tests the same method plus a cross-validated GWR step; other public datasets are listed in [DATASETS.md](DATASETS.md).

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and the DuckDB file `~/Documents/ArcGIS/Projects/ERGIS/ERGIS.ddb` (not in this repo; opened read-only).

```
uv sync
uv run dml.py --selftest        # synthetic data with a known effect; ends with "selftest ok"
uv run dml.py                   # Wolfcamp Delaware, about 30 s
uv run dml.py --play "BAKKEN SHALE" --radius-m 400
uv run dml.py --rings 200 400 800 1600   # adds one effect per distance band
```

Options: `--ddb`, `--play`, `--outcome`, `--radius-m`, `--rings`, `--years FROM TO`, `--map`, `--map-km`. Run `uv run dml.py --help`.

## Web map

```
uv run dml.py --rings 200 400 --map web/data/wolfcamp-delaware.geojson
uv run dml.py --play "BAKKEN SHALE" --rings 200 400 --map web/data/bakken-shale.geojson
python3 -m http.server -d web 8000
```

Open http://localhost:8000. Each 20 km cell shows the local effect: red is a loss per parent, blue a gain, solid means the cell differs from the overall effect. Cells borrow from their neighbours (see below), so a patch of solid cells is one finding, not several. The "Older wells counted" list switches between all parents within 800 m and the 0–200 m or 200–400 m band; band cells are much noisier, so read them as patterns, not as single-cell results. The page is plain JavaScript on the ArcGIS Maps SDK for JavaScript 5.2, loaded from the CDN.

## How it works

1. **Load** one play's wells from DuckDB.
2. **Build** the study table. Treatment: parents within the radius, completed 180+ days earlier. Confounders: location, completion year, depths, operator, producing zone, and the average output of wells within 5 km that are 2+ years older (a rock-quality proxy).
3. **Estimate** the outcome and the parent count from the confounders, cross-fitted on 10 km spatial blocks. Each prediction uses gradient boosting or additive splines, whichever predicts better out of fold, and the cross-fitting is repeated over 10 random block splits. A residual-on-residual regression gives the per-parent effect (median over the splits); an AIPW estimator gives any parent vs none.
4. **Map** the same residuals per 20 km cell. As in geographically weighted regression, every well is weighted by a Gaussian of its distance to the cell centre. Block cross-validation picks the bandwidth; for both plays it picks one global slope, so the maps are flat. Cells are flagged with HC3 standard errors and a multiple-testing correction.

## Limits

- **No well-design data.** Lateral length, proppant and fluid volume are missing and drive production.
- **Surface locations only.** No bottom-hole positions, so spacing between horizontal wells is approximate.
- **Intervals were too narrow under strong confounding.** The model choice and repeated splits fixed this on the self-test (coverage 0% → 97% over 30 seeds), but real data can hold confounding the models do not learn.
- **Weak treatment model.** The confounders explain 13–40% of where parents sit.
- **Undocumented units.** The volume columns have no stated units, so results are given in percent only.

## More

- [`docs/explainer.html`](docs/explainer.html): plain-language explainer for readers new to the project.
- [`docs/index.html`](docs/index.html): full reference: configuration, all results, troubleshooting, file and function tables.
- [`DML.md`](DML.md): the method and its adjustments for spatial data.
- [`GEOSPATIAL_DML_APPLICATIONS.md`](GEOSPATIAL_DML_APPLICATIONS.md): literature, the three candidate datasets, study design.
- [`CLAUDE.md`](CLAUDE.md): invariants to keep when changing the code.

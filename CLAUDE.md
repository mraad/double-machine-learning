# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A causal study on oil wells: how much does a new well's production change per older well ("parent") nearby? One script, `dml.py`, estimates it with spatial Double Machine Learning and can write per-area estimates for a small web map (`web/index.html`). A second script, `wind.py`, runs the same method on public US wind turbine data, with a GWR step and a web app (`docs/wind-app/`).

Background reading, in order: `DML.md` (the method), `GEOSPATIAL_DML_APPLICATIONS.md` (literature, why ERGIS was chosen over NorthSea and Naperville, study design, threats), `LITERATURE.md` (parent–child well studies compared with our results), `docs/index.html` (full reference with measured results).

## Commands

```
uv sync                                   # install (duckdb, numpy, scikit-learn; Python 3.12-3.13)
uv run dml.py --selftest                  # the oil test: synthetic data + hand-made wells, asserts inside selftest()
uv run dml.py                             # Wolfcamp Delaware, ~30 s
uv run dml.py --play "BAKKEN SHALE" --radius-m 400
uv run dml.py --rings 200 400 800 1600      # adds a joint per-ring PLR after the usual output
uv run dml.py --rings 200 400 --map web/data/wolfcamp-delaware.geojson          # also writes map data, with 2 bands
uv run dml.py --play "BAKKEN SHALE" --rings 200 400 --map web/data/bakken-shale.geojson
python3 -m http.server -d web 8000        # then open http://localhost:8000
```

Wind derivative (public data, no ERGIS needed; see `WIND.md`):

```
uv run wind.py --selftest                 # hand-made plants for build(), then real geometry with synthetic outcomes; downloads ~300 MB once into data/wind/
uv run wind.py                            # naive, DML, IRM, rings, GWR with block-CV bandwidth, shuffle placebo; ~25 s
uv run wind.py --neighbours 100           # force a local GWR bandwidth
uv run wind.py --geojson docs/wind-app/data/wind-cv.geojson --geojson-forced 100 docs/wind-app/data/wind-k100.geojson  # web app data, one run
python3 -m http.server -d docs 8000       # then open http://localhost:8000/wind-app/
```

There is no linter config and no test runner. To run one check, edit or call the relevant part of `selftest()`.

## Data

- Input is the DuckDB file `~/Documents/ArcGIS/Projects/ERGIS/ERGIS.ddb` (table `Wells`, 4.2M rows), outside this repo. Open it read-only; never write to it. Column documentation: `~/Documents/ArcGIS/Projects/ERGIS/knowledge/datasets/Wells.md`.
- `completion_date` contains placeholders (`1801-01-01`, `1901-01-01`); `load()` drops everything before 1950. The `--years` filter uses the SQL calendar year (`cy`), not `day / 365.25`, which moved 1 January wells across the edges.
- `well_api` is not unique; `load()` keeps one row per API.
- `current_operator_name` is today's owner, not the driller. A sensitivity run showed it changes the estimate by under half a standard error, so it stays in.
- Volume units are undocumented. Do not state magnitudes in barrels.

## Architecture

`load()` → `build()` → `plr()` and `irm()` → `map_bandwidth()`, `map_tcrit()`, `local_effects()` → `write_map()` → `web/index.html`.

- `build()` defines everything causal: the study wells, the treatment D (parents within the radius, completed `LAG_DAYS` earlier), and the confounders X, including a pre-treatment rock-quality proxy from wells within 5 km that are 2+ years older. Time ordering here is what keeps future wells out of the features; `selftest()` checks it with five hand-made wells.
- Folds and clustered standard errors both use 10 km blocks (`BLOCK_KM`), never random rows. Spatial leakage is the reason.
- `plr()` repeats cross-fitting `REPEATS` (10) times with reshuffled block folds and reports the median θ, with an SE that adds the between-split spread. For each prediction (Y, each D column) `nuisance()` keeps HGB or additive splines + ridge (`SPLINE`), whichever has the higher out-of-fold R². Before both changes the self-test estimate sat ~4 SE from the truth; now 0.494 (SE 0.013). `irm()` uses the same repeats; one outcome family (HGB or splines) for both arms, counterfactual predictions clipped to the observed outcome range; propensity from `PROPENSITY` (HGB or spline logistic at fixed C) by block-fold log loss. No estimator may tune itself on random-row folds. The splines extrapolate linearly: the default flat tail biased `irm()` (1.13 vs 1.0).
- `plr()` returns residuals from the predictions averaged over the splits; the map reuses them. `map_bandwidth()` picks the Gaussian bandwidth by leave-one-block-out CV over `MAP_BANDWIDTHS_KM` (5, 10, 20, 40 km, global) on a sample of wells; it picks global for both plays, so the maps are flat. `local_effects()` fits each cell with `wls()` (intercept + HC3 SEs, every well its own cluster: block clusters flagged 12% of cells in a placebo). `map_tcrit()` gives the da Silva-Fotheringham critical t that `differs` uses. Neighbour cells share wells, so `differs` means "differs from the overall effect", not "differs from zero".
- The web page is plain JS on ArcGIS Maps SDK for JavaScript 5.2 from the CDN (`<arcgis-map>` component, `$arcgis.import`). It reads the `meta` member of each GeoJSON for the panel and legend; `meta.bands` (from `--rings`) fills the "Older wells counted" list, and each band's cell fields carry a `_<key>` suffix. The play list is hardcoded `<option>` lines.

- `wind.py` imports `interval_pct`, `plr`, `run`, `run_rings`, `slope` from `dml.py`; renaming them breaks it. Its GWR (`gwr`, `local_gwr`) uses adaptive k-neighbour bandwidths, HC3 local SEs and the da Silva-Fotheringham adjusted alpha; when the placebo runs, `calibrate()` raises the critical t to the shuffled-|t| quantile (the analytic one flagged 6.1% of shuffled plants) and a second, fresh placebo checks it; `gwr()` with the classic SE matched PySAL mgwr to 1e-8 (mgwr bw = k + 1). Its D is older capacity in MW, not turbine count (Tehachapi), measured from each of the plant's own turbines and averaged (half of all plants span more than 10 km). `run()`/`run_rings()` take a `lab` dict for the printed wording; the oil defaults (`LABELS`) must keep `dml.py` output unchanged. `data/wind/VERSION` records which USGS release and EIA download the numbers in `WIND.md` come from.
- Docs are split: `docs/index.html` is the ERGIS study only, `docs/wind.html` the wind study (both STE style, on GitHub Pages from `main` `/docs`). `docs/wind-app/` is a vanilla-JS SPA (ArcGIS Maps SDK 5.2 CDN, hash routes `#/map|results|about`, the map stays loaded under the overlays). It reads `meta` and the per-plant fields that `wind.py write_geojson()` writes; rename a field there and the app breaks. Regenerate both app data files after changing `wind.py`. Headless Chrome with `--virtual-time-budget` cannot load the SDK's workers (no dots); test with `playwright-cli` in real time.

## Invariants (each one was a real bug)

- Keep `ORDER BY objectid` in the SQL. Fold and early-stopping splits depend on row order; without it, runs with more than 10,000 wells do not repeat.
- Keep `random_state` in `HGB`.
- Keep `threadpool_limits(1)` in `dml.py`: one OpenMP thread is 12-20x faster on these data sizes.
- Keep `SET threads = 1` in `wind.load()`: DuckDB's parallel aggregation sums floats (`avg`) in a varying order and breaks `mode()` ties arbitrarily, so wind runs differed in the 4th decimal.
- No cumulative outcomes (`cumulative_boe`): they include production after the study well, so the rock-quality proxy stops being pre-treatment.
- `irm()` needs both groups in every fold; `run()` skips it when one group is under 5%.
- `build()` with a single radius must return a 1-D D, and `slope()`/`plr()` must return scalars for it: the map, IRM and the single-radius output rely on that. Ring edges give a 2-D D.
- `--outcome` is interpolated into SQL. It is safe only because argparse restricts it to `OUTCOMES`.

## Known limits to state with any result

- The PLR intervals were too narrow under strong confounding (self-test ~4 SE off). The learner choice and repeated splits fixed that on the self-test design (coverage 0% to 97%), but strong confounding with few units still biases DML: the wind design with ~780 plants keeps two thirds of its bias. The self-test still asserts "90% of the naive bias removed"; do not tighten or loosen that assert to make a change pass.
- No lateral length, proppant or bottom-hole location in the data. Surface-point distance only.
- Report the naive estimate next to the DML one, and keep unfavorable results.

## After changing `dml.py`

Run the self-test, regenerate both GeoJSON files (with `--rings 200 400`, see Commands), and update the result tables in `docs/index.html` (sections 6.1 and 7) if numbers moved.

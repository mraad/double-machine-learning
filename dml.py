"""Spatial Double Machine Learning on ERGIS wells.

Question: how much does a new well's production change per older well ("parent")
already drilled within RADIUS metres?  See GEOSPATIAL_DML_APPLICATIONS.md.

    uv run dml.py                              # Wolfcamp Delaware, peak-month oil
    uv run dml.py --play "BAKKEN SHALE" --radius-m 400
    uv run dml.py --map web/data/wolfcamp-delaware.geojson   # per-area effects for the web map
    uv run dml.py --selftest                   # synthetic data with a known effect

Web map: python3 -m http.server -d web 8000, then open http://localhost:8000
"""

import argparse
import json
import os

import duckdb
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import r2_score
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.neighbors import KDTree

# no cumulative volumes: they keep growing after a neighbour is drilled, so they are not a "before" measure
OUTCOMES = ["max_oil_production_volume", "first_month_oil_volume"]
LAG_DAYS = 180  # a parent must be completed this long before the child
QUALITY_KM, QUALITY_LAG_DAYS = 5.0, 730  # pre-treatment "sweet spot" proxy
BLOCK_KM = 10.0  # spatial block size for cross-fitting folds and clustered SEs
CV = GroupKFold(n_splits=5)
HGB = dict(random_state=0)
MAP_MIN_WELLS = 30  # cells with fewer wells are left off the map
MAP_BANDWIDTH_KM = 10.0  # Gaussian bandwidth of the map weights; 20 km and more flattens the map to the overall effect


def load(ddb, play, outcome):
    """All wells of one play: coordinates in km, completion day, outcome, covariates."""
    con = duckdb.connect(ddb, read_only=True)
    con.execute("INSTALL spatial; LOAD spatial; SET TimeZone='UTC'")
    # outcome is interpolated into SQL: argparse restricts it to OUTCOMES
    w = con.execute(
        f"""
        SELECT ST_X(geometry) lon, ST_Y(geometry) lat,
               epoch(completion_date) / 86400 AS day,
               {outcome} AS y,
               nullif(total_depth, 0) total_depth,
               nullif(production_top_depth, 0) top_depth,
               nullif(production_base_depth, 0) base_depth,
               dense_rank() OVER (ORDER BY current_operator_name) op,
               dense_rank() OVER (ORDER BY production_zone_name) zone
        FROM Wells
        WHERE entity_type = 'WELL' AND play_name = ? AND geometry IS NOT NULL
          AND completion_date >= TIMESTAMP '1950-01-01'  -- drops 1801/1901 placeholders
        QUALIFY row_number() OVER (PARTITION BY coalesce(well_api, objectid::VARCHAR) ORDER BY objectid) = 1
        ORDER BY objectid  -- fold and validation splits depend on row order
        """,
        [play],
    ).fetchnumpy()
    w = {k: np.ma.filled(v.astype(float), np.nan) for k, v in w.items()}
    # shortcut: equirectangular km, ~3% distance error across a play; use a projected CRS if radius precision matters
    w["kx"] = 111.32 * np.cos(np.radians(np.nanmean(w["lat"])))  # km per degree of longitude
    w["x"] = w["lon"] * w["kx"]
    w["ykm"] = w["lat"] * 110.57
    return w


def build(w, radius_km, year_from, year_to):
    """Study wells -> (Y, D, X, block ids, xy in km). D = count of parents within radius_km."""
    xy = np.column_stack([w["x"], w["ykm"]])
    year = 1970 + w["day"] / 365.25
    study = np.flatnonzero((year >= year_from) & (year < year_to + 1) & (w["y"] > 0))
    if not len(study):
        raise SystemExit(f"no producing wells completed {year_from}-{year_to}")
    logy = np.log(np.where(w["y"] > 0, w["y"], np.nan))
    tree = KDTree(xy)
    near = tree.query_radius(xy[study], r=radius_km)
    wide = tree.query_radius(xy[study], r=QUALITY_KM)

    d = np.empty(len(study))
    q_mean, q_n = np.full(len(study), np.nan), np.empty(len(study))
    for k, i in enumerate(study):
        d[k] = (w["day"][near[k]] <= w["day"][i] - LAG_DAYS).sum()
        old = wide[k][w["day"][wide[k]] <= w["day"][i] - QUALITY_LAG_DAYS]
        vals = logy[old][~np.isnan(logy[old])]
        q_n[k] = len(vals)
        if len(vals):
            q_mean[k] = vals.mean()

    cols = ["x", "ykm", "total_depth", "top_depth", "base_depth", "op", "zone"]
    X = np.column_stack([w[c][study] for c in cols] + [year[study], q_mean, q_n])
    cell = np.floor(xy[study] / BLOCK_KM).astype(np.int64)
    groups = np.unique(cell, axis=0, return_inverse=True)[1].ravel()
    return logy[study], d, X, groups, xy[study]


def slope(u, v, groups):
    """Slope of u on v with standard error clustered on groups."""
    theta = (u @ v) / (v @ v)
    per_group = np.bincount(groups, weights=v * (u - theta * v))
    return theta, np.sqrt((per_group**2).sum()) / (v @ v)


def plr(y, d, X, groups):
    """Partially linear DML: residual-on-residual, block cross-fitted."""
    yhat = cross_val_predict(HistGradientBoostingRegressor(**HGB), X, y, groups=groups, cv=CV)
    dhat = cross_val_predict(HistGradientBoostingRegressor(**HGB), X, d, groups=groups, cv=CV)
    u, v = y - yhat, d - dhat
    return (*slope(u, v, groups), r2_score(y, yhat), r2_score(d, dhat), u, v)


def local_effects(u, v, xy, cell_km, h=MAP_BANDWIDTH_KM):
    """Weighted residual-on-residual slope at each map cell centre: [(cell x, cell y, theta, se, wells in cell)].

    As in geographically weighted regression, wells near the centre count most and wells in
    neighbour cells count a little, so neighbour cells share data and are not independent.
    """
    cells, counts = np.unique(np.floor(xy / cell_km).astype(np.int64), axis=0, return_counts=True)
    out = []
    for (cx, cy), n in zip(cells, counts):
        if n >= MAP_MIN_WELLS:
            d2 = ((xy - (np.array([cx, cy]) + 0.5) * cell_km) ** 2).sum(1)
            m = d2 < (3 * h) ** 2  # weights past 3 bandwidths are under 1.2%
            w = np.exp(-d2[m] / (2 * h * h))
            # demean: residuals do not average zero around one cell, and that offset would leak into the slope
            um, vm = u[m] - np.average(u[m], weights=w), v[m] - np.average(v[m], weights=w)
            r = np.sqrt(w)  # slope() on sqrt-weighted residuals is the weighted slope
            # every well is its own cluster: block clusters are too few here and flagged 12% of cells in a
            # shuffled-location placebo (wells: 3-6%)
            out.append((int(cx), int(cy), *slope(r * um, r * vm, np.arange(m.sum())), int(n)))
    return out


def write_map(path, effects, cell_km, kx, meta, th0, se0):
    """GeoJSON grid of local effects, as percent change in the outcome per parent. th0, se0: the overall effect."""
    pct = lambda t: round(100 * float(np.expm1(t)), 2)
    meta = {**meta, "effect_pct": pct(th0), "lo_pct": pct(th0 - 1.96 * se0), "hi_pct": pct(th0 + 1.96 * se0)}
    feats = []
    for cx, cy, th, se, n in effects:
        x0, x1 = cx * cell_km / kx, (cx + 1) * cell_km / kx
        y0, y1 = cy * cell_km / 110.57, (cy + 1) * cell_km / 110.57
        lo, hi = th - 1.96 * se, th + 1.96 * se
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]},
            "properties": {"effect_pct": pct(th), "lo_pct": pct(lo), "hi_pct": pct(hi), "wells": n,
                           # smoothed cells inherit the overall effect, so "differs from zero" would mark nearly all of them
                           "differs": int(abs(th - th0) > 1.96 * se)},
        })
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"type": "FeatureCollection", "meta": meta, "features": feats}, f)
    print(f"wrote {path}: {len(feats)} cells of {cell_km:g} km")


def irm(y, t, X, groups, clip=0.02):
    """Interactive DML (AIPW) for a binary treatment: ATE, clustered SE, share of clipped propensities."""
    n = len(y)
    e, g0, g1 = np.empty(n), np.empty(n), np.empty(n)
    for train, test in CV.split(X, y, groups):
        e[test] = HistGradientBoostingClassifier(**HGB).fit(X[train], t[train]).predict_proba(X[test])[:, 1]
        for arm, g in ((0, g0), (1, g1)):
            rows = train[t[train] == arm]
            g[test] = HistGradientBoostingRegressor(**HGB).fit(X[rows], y[rows]).predict(X[test])
    clipped = ((e < clip) | (e > 1 - clip)).mean()
    e = e.clip(clip, 1 - clip)
    psi = g1 - g0 + t * (y - g1) / e - (1 - t) * (y - g0) / (1 - e)
    theta = psi.mean()
    per_group = np.bincount(groups, weights=psi - theta)
    return theta, np.sqrt((per_group**2).sum()) / n, clipped


def row(name, theta, se, note=""):
    print(f"{name:<34}{theta:+.4f}  se {se:.4f}  95% CI [{theta - 1.96 * se:+.4f}, {theta + 1.96 * se:+.4f}]  {note}")


def run(y, d, X, groups):
    """Print the estimates. Returns the PLR (theta, se, outcome residuals, treatment residuals)."""
    t = (d > 0).astype(float)
    print(f"wells {len(y):,}  blocks {groups.max() + 1:,}  mean parents {d.mean():.2f}  share with a parent {t.mean():.2f}")
    print("effect on log(outcome):")
    row("naive OLS, per parent", *slope(y - y.mean(), d - d.mean(), groups))
    plr_th, plr_se, r2y, r2d, u, v = plr(y, d, X, groups)
    row("DML PLR, per parent", plr_th, plr_se, f"out-of-fold R2: Y {r2y:.2f}, D {r2d:.2f}")
    if min(t.mean(), 1 - t.mean()) < 0.05:
        print("child vs parent skipped: fewer than 5% of wells are in one group")
    else:
        row("naive difference, child vs parent", *slope(y - y.mean(), t - t.mean(), groups))
        th, se, clipped = irm(y, t, X, groups)
        row("DML IRM (ATE), child vs parent", th, se, f"propensities clipped: {clipped:.1%}")
    return plr_th, plr_se, u, v


def selftest():
    """Synthetic confounded data with known effects: naive must miss, DML must recover."""
    rng = np.random.default_rng(0)
    n = 6000
    X = rng.normal(size=(n, 5))
    groups = rng.integers(0, 60, n)
    conf = np.sin(2 * X[:, 0]) + X[:, 1] ** 2
    d = conf + rng.normal(size=n)
    y = 0.5 * d + 2 * conf + rng.normal(size=n)
    naive, _ = slope(y - y.mean(), d - d.mean(), groups)
    th, se, _, _, u, v = plr(y, d, X, groups)
    print(f"PLR: true 0.5, naive {naive:.3f}, DML {th:.3f} (se {se:.3f})")
    xy = rng.uniform(0, 40, size=(n, 2))
    local = local_effects(u, v, xy, 10.0)
    assert len(local) == 16 and sum(e[4] for e in local) == n, "4x4 cells must cover every well"
    # effect 0 west of x=20, 1 east of it: cells at the border must borrow from the other side
    step = {e[0]: e[2] for e in local_effects((xy[:, 0] >= 20) * v, v, xy, 10.0, h=5.0) if e[1] == 0}
    assert step[0] < 0.05 < step[1] < 0.5 < step[2] < 0.95 < step[3], f"neighbour cells must contribute a little: {step}"
    assert abs(np.median([e[2] for e in local]) - th) < 0.05, "local effects should centre on the global one"
    assert abs(naive - 0.5) > 0.5, "naive should be badly biased"
    # Confounding here is extreme and both nuisances learn the same function, so their errors correlate.
    # About 7% of the naive bias survives and the CI misses 0.5; model tuning does not close it.
    assert abs(th - 0.5) < 0.1 * abs(naive - 0.5), "PLR should remove at least 90% of the naive bias"

    t = (rng.random(n) < 1 / (1 + np.exp(-conf + 1))).astype(float)
    y = 1.0 * t + 2 * conf + rng.normal(size=n)
    naive, _ = slope(y - y.mean(), t - t.mean(), groups)
    th, se, _ = irm(y, t, X, groups)
    print(f"IRM: true 1.0, naive {naive:.3f}, DML {th:.3f} (se {se:.3f})")
    assert abs(naive - 1.0) > 0.5, "naive should be badly biased"
    assert abs(th - 1.0) < 3 * se, "IRM should recover 1.0 within its own error"

    # parent counting: A is the study well; only B is near enough and old enough
    day0 = (2015.5 - 1970) * 365.25
    wells = {  #        A     B (parent)  C (far, old)  E (newer)  F (inside the lag)
        "x": np.array([0.0, 0.1, 3.0, 0.1, 0.0]),
        "ykm": np.zeros(5),
        "day": day0 + np.array([0.0, -200, -1000, 10, -100]),
        "y": np.array([100.0, 50, 200, 80, 60]),
    }
    wells |= {c: np.ones(5) for c in ("total_depth", "top_depth", "base_depth", "op", "zone")}
    _, d, X, _, _ = build(wells, 0.8, 2015, 2015)  # study wells in row order: A, E, F
    assert d.tolist() == [1, 1, 0], f"parents must be within the radius and {LAG_DAYS}+ days older, got {d}"
    assert X[0, -1] == 1 and np.isclose(X[0, -2], np.log(200)), "quality proxy must use only wells 2+ years older"
    print("selftest ok")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ddb", default=os.path.expanduser("~/Documents/ArcGIS/Projects/ERGIS/ERGIS.ddb"))
    p.add_argument("--play", default="WOLFCAMP DELAWARE")
    p.add_argument("--outcome", default=OUTCOMES[0], choices=OUTCOMES)
    p.add_argument("--radius-m", type=float, default=800)
    p.add_argument("--years", type=int, nargs=2, default=[2012, 2023], metavar=("FROM", "TO"))
    p.add_argument("--map", metavar="GEOJSON", help="write per-area effects for the web map")
    p.add_argument("--map-km", type=float, default=20.0, help="map cell size")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    w = load(a.ddb, a.play, a.outcome)
    if not len(w["y"]):
        raise SystemExit(f"no wells for play {a.play!r}")
    print(f"{a.play}: {a.outcome}, parents within {a.radius_m:.0f} m, completed {a.years[0]}-{a.years[1]}")
    y, d, X, groups, xy = build(w, a.radius_m / 1000, *a.years)
    th, se, u, v = run(y, d, X, groups)
    if a.map:
        meta = {"play": a.play, "outcome": a.outcome, "radius_m": a.radius_m, "years": a.years, "wells": len(y)}
        write_map(a.map, local_effects(u, v, xy, a.map_km), a.map_km, w["kx"], meta, th, se)


if __name__ == "__main__":
    main()

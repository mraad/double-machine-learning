"""Spatial Double Machine Learning on ERGIS wells.

Question: how much does a new well's production change per older well ("parent")
already drilled within RADIUS metres?  See GEOSPATIAL_DML_APPLICATIONS.md.

    uv run dml.py                              # Wolfcamp Delaware, peak-month oil
    uv run dml.py --play "BAKKEN SHALE" --radius-m 400
    uv run dml.py --rings 200 400 800 1600     # also: one effect per distance band, fitted together
    uv run dml.py --map web/data/wolfcamp-delaware.geojson   # per-area effects for the web map
    uv run dml.py --selftest                   # synthetic data with a known effect

Web map: python3 -m http.server -d web 8000, then open http://localhost:8000
"""

import argparse
import json
import os
import tempfile

import duckdb
import numpy as np
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.feature_selection import VarianceThreshold
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.metrics import log_loss, r2_score
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.neighbors import KDTree
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import SplineTransformer, StandardScaler
from scipy import stats
from threadpoolctl import threadpool_limits

# one OpenMP thread for HGB: 12-20x faster on 1-15k rows than with all 16 cores (thread overhead)
threadpool_limits(1)

# no cumulative volumes: they keep growing after a neighbour is drilled, so they are not a "before" measure
OUTCOMES = ["max_oil_production_volume", "first_month_oil_volume"]
LAG_DAYS = 180  # a parent must be completed this long before the child
QUALITY_KM, QUALITY_LAG_DAYS = 5.0, 730  # pre-treatment "sweet spot" proxy
BLOCK_KM = 10.0  # spatial block size for cross-fitting folds and clustered SEs
REPEATS = 10  # cross-fitting splits in plr() and irm(): median theta, SE with the between-split spread (Chernozhukov et al. 2018, 3.4)
HGB = dict(random_state=0)
# additive splines + ridge: learns smooth confounders from far fewer rows than trees (wind, ~780 plants). Linear
# extrapolation: held-out rows beyond the training range otherwise get a flat tail, which biased irm() (1.13 vs 1.0)
SPLINE = make_pipeline(SimpleImputer(add_indicator=True), VarianceThreshold(), StandardScaler(),
                       SplineTransformer(n_knots=8, extrapolation="linear"), RidgeCV(alphas=np.logspace(-3, 4, 15)))
# propensity candidates for irm(): HGB, or spline logistic regression at fixed strengths; the out-of-fold log loss on
# block folds picks one (an inner LogisticRegressionCV tuned on random rows, for accuracy)
PROPENSITY = [HistGradientBoostingClassifier(**HGB)] + [
    make_pipeline(SimpleImputer(add_indicator=True), VarianceThreshold(), StandardScaler(),
                  SplineTransformer(n_knots=8, extrapolation="linear"), LogisticRegression(C=c, max_iter=2000))
    for c in (0.01, 0.1, 1.0, 10.0)]
MAP_MIN_WELLS = 30  # cells with fewer wells are left off the map
MAP_BANDWIDTHS_KM = [5.0, 10.0, 20.0, 40.0, np.inf]  # map bandwidth candidates, chosen by block CV; inf = one global slope
MAP_CV_WELLS = 2000  # wells sampled for the bandwidth CV and the ENP estimate


def load(ddb, play, outcome):
    """All wells of one play: coordinates in km, completion day, outcome, covariates."""
    con = duckdb.connect(ddb, read_only=True)
    con.execute("INSTALL spatial; LOAD spatial; SET TimeZone='UTC'")
    # outcome is interpolated into SQL: argparse restricts it to OUTCOMES
    w = con.execute(
        f"""
        SELECT ST_X(geometry) lon, ST_Y(geometry) lat,
               epoch(completion_date) / 86400 AS day,
               year(completion_date) AS cy,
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
    """Study wells -> (Y, D, X, block ids, xy in km). D = count of parents within radius_km.

    radius_km can also be increasing ring edges: then D has one column per ring (0-r1, r1-r2, ...).
    """
    xy = np.column_stack([w["x"], w["ykm"]])
    year = 1970 + w["day"] / 365.25
    # calendar year from SQL: day / 365.25 drifts and moved 1 January wells across the window edges
    study = np.flatnonzero((w["cy"] >= year_from) & (w["cy"] <= year_to) & (w["y"] > 0))
    if not len(study):
        raise SystemExit(f"no producing wells completed {year_from}-{year_to}")
    logy = np.log(np.where(w["y"] > 0, w["y"], np.nan))
    tree = KDTree(xy)
    edges = np.atleast_1d(radius_km)
    near, dist = tree.query_radius(xy[study], r=edges[-1], return_distance=True)
    wide = tree.query_radius(xy[study], r=QUALITY_KM)

    d = np.empty((len(study), len(edges)))
    q_mean, q_n = np.full(len(study), np.nan), np.empty(len(study))
    for k, i in enumerate(study):
        old = w["day"][near[k]] <= w["day"][i] - LAG_DAYS
        # ring j holds edges[j-1] < distance <= edges[j], the same closed edge query_radius uses
        d[k] = np.bincount(np.searchsorted(edges, dist[k][old]), minlength=len(edges))
        old = wide[k][w["day"][wide[k]] <= w["day"][i] - QUALITY_LAG_DAYS]
        vals = logy[old][~np.isnan(logy[old])]
        q_n[k] = len(vals)
        if len(vals):
            q_mean[k] = vals.mean()

    cols = ["x", "ykm", "total_depth", "top_depth", "base_depth", "op", "zone"]
    X = np.column_stack([w[c][study] for c in cols] + [year[study], q_mean, q_n])
    cell = np.floor(xy[study] / BLOCK_KM).astype(np.int64)
    groups = np.unique(cell, axis=0, return_inverse=True)[1].ravel()
    return logy[study], d[:, 0] if np.ndim(radius_km) == 0 else d, X, groups, xy[study]


def slope(u, v, groups):
    """Slope of u on v with standard error clustered on groups. v with k columns: k slopes and SEs, fitted jointly."""
    V = v.reshape(len(u), -1)
    inv = np.linalg.inv(V.T @ V)
    theta = inv @ (V.T @ u)
    scores = np.column_stack([np.bincount(groups, weights=c) for c in (V * (u - V @ theta)[:, None]).T])
    se = np.sqrt(np.diag(inv @ scores.T @ scores @ inv))
    return (theta[0], se[0]) if v.ndim == 1 else (theta, se)


def nuisance(X, t, groups, cv):
    """Out-of-fold predictions of t from X by HGB or additive splines + ridge, whichever has the higher out-of-fold R2.

    Neither wins everywhere: HGB predicts the outcomes better (codes, interactions), splines predict Wolfcamp's
    parent count better and remove 99% of the self-test's naive bias against HGB's 94% (wind design: 33% vs 19%).
    """
    preds = [cross_val_predict(m, X, t, groups=groups, cv=cv) for m in (HistGradientBoostingRegressor(**HGB), clone(SPLINE))]
    return max(preds, key=lambda p: r2_score(t, p))


def plr(y, d, X, groups, repeats=REPEATS):
    """Partially linear DML: residual-on-residual, block cross-fitted, repeated over `repeats` random block splits.

    theta is the median over splits; its SE adds each split's distance from that median, so it carries the fold
    uncertainty (one Bakken well once moved every estimate by up to half an SE). Residuals and R2 use the
    out-of-fold predictions averaged over the splits.
    """
    D = d.reshape(len(y), -1)
    yhat, dhat, ths, ses = np.zeros(len(y)), np.zeros(D.shape), [], []
    for s in range(repeats):
        cv = GroupKFold(n_splits=5, shuffle=True, random_state=s)
        ys = nuisance(X, y, groups, cv)
        ds = np.column_stack([nuisance(X, c, groups, cv) for c in D.T])  # one nuisance model per treatment
        th, se = slope(y - ys, (D - ds).reshape(d.shape), groups)
        ths.append(np.atleast_1d(th))
        ses.append(np.atleast_1d(se))
        yhat, dhat = yhat + ys / repeats, dhat + ds / repeats
    ths, ses = np.array(ths), np.array(ses)
    theta = np.median(ths, 0)
    se = np.sqrt(np.median(ses**2 + (ths - theta) ** 2, 0))
    u, v = y - yhat, (D - dhat).reshape(d.shape)
    r2d = r2_score(D, dhat, multioutput="raw_values")
    if d.ndim == 1:
        return theta[0], se[0], r2_score(y, yhat), r2d[0], u, v
    return theta, se, r2_score(y, yhat), r2d, u, v


def wls(u, V, w):
    """Weighted LS of u on (1, V): slopes, their HC3 SEs, and x_i' (X'WX)^-1 for each row (to predict or get leverage).

    HC3 inflates each residual by 1 / (1 - leverage): the few wells with many parents otherwise get too-small SEs
    (wind shuffle placebo: classic GWR SEs flagged 7.2%, HC0 6.2%, HC3 4.2-4.5%).
    """
    X = np.column_stack([np.ones(len(u)), V])
    A = np.linalg.inv((X.T * w) @ X)
    beta = A @ ((X.T * w) @ u)
    XA = X @ A
    lev = w * (XA * X).sum(1)
    r = w * (u - X @ beta) / (1 - lev)
    cov = A @ ((X.T * r * r) @ X) @ A
    return beta[1:], np.sqrt(np.diag(cov))[1:], beta


def gauss(d2, h):
    """GWR kernel weights for squared distances; weights past 3 bandwidths (under 1.2%) are dropped. h = inf: all 1."""
    m = d2 < (3 * h) ** 2
    return m, np.exp(-d2[m] / (2 * h * h))


def local_effects(u, v, xy, cell_km, h):
    """Weighted residual-on-residual slope at each map cell centre: [(cell x, cell y, theta, se, wells in cell)].
    v with k columns (rings): theta and se are arrays of k, fitted jointly per cell.

    As in geographically weighted regression, wells near the centre count most and wells in neighbour cells count
    a little, so neighbour cells share data and are not independent. The intercept absorbs residuals that do not
    average zero around one cell. SEs are HC3 with every well its own cluster: 10 km block clusters are too few per
    cell and flagged 12% of cells in a shuffled-location placebo.
    """
    cells, counts = np.unique(np.floor(xy / cell_km).astype(np.int64), axis=0, return_counts=True)
    out = []
    for (cx, cy), n in zip(cells, counts):
        if n >= MAP_MIN_WELLS:
            m, w = gauss(((xy - (np.array([cx, cy]) + 0.5) * cell_km) ** 2).sum(1), h)
            th, se, _ = wls(u[m], v[m], w)
            out.append((int(cx), int(cy), *((th[0], se[0]) if v.ndim == 1 else (th, se)), int(n)))
    return out


def map_bandwidth(u, v, xy, groups, seed=0):
    """Map bandwidth by leave-one-block-out CV over MAP_BANDWIDTHS_KM: each sampled well's residual u is predicted
    by a local fit on wells outside its 10 km block. Returns (bandwidth km, [CV mean squared error per candidate])."""
    rng = np.random.default_rng(seed)
    sample = rng.choice(len(u), min(len(u), MAP_CV_WELLS), replace=False)  # shortcut: n x n distances do not fit
    V = v.reshape(len(u), -1)
    d2s = []
    for i in sample:
        d2 = ((xy - xy[i]) ** 2).sum(1)
        d2[groups == groups[i]] = np.inf  # leave the well's own block out
        d2s.append(d2)
    # score every candidate on the same wells: those with a mappable neighbourhood (MAP_MIN_WELLS out-of-block wells
    # within 3 x the smallest bandwidth); isolated wells have no defined fit at 5 km and are never mapped anyway
    pairs = [(i, d2) for i, d2 in zip(sample, d2s) if gauss(d2, min(MAP_BANDWIDTHS_KM))[0].sum() >= MAP_MIN_WELLS]
    cv = []
    for h in MAP_BANDWIDTHS_KM:
        err = []
        for i, d2 in pairs:
            m, w = gauss(d2, h)
            *_, beta = wls(u[m], V[m], w)
            err.append(u[i] - beta[0] - V[i] @ beta[1:])
        cv.append(float(np.mean(np.square(err))))
    return MAP_BANDWIDTHS_KM[int(np.argmin(cv))], cv


def map_tcrit(v, xy, h, alpha=0.05, seed=0):
    """Critical |t| for the map cells: da Silva-Fotheringham alpha * p / ENP, p = parameters per local fit (1 + rings).

    ENP, the trace of the hat matrix of a GWR at every well, is estimated from a random sample of wells.
    Returns (ENP, critical t)."""
    rng = np.random.default_rng(seed)
    n = len(v)
    V = v.reshape(n, -1)
    hii = []
    for i in rng.choice(n, min(n, MAP_CV_WELLS), replace=False):
        m, w = gauss(((xy - xy[i]) ** 2).sum(1), h)
        X = np.column_stack([np.ones(m.sum()), V[m]])
        x = np.concatenate([[1.0], V[i]])
        hii.append(x @ np.linalg.pinv((X.T * w) @ X) @ x)  # well i's weight on its own fit is 1; pinv: isolated wells
    enp = n * float(np.mean(hii))
    p = 1 + V.shape[1]
    return enp, float(stats.t.ppf(1 - alpha * p / enp / 2, n - enp))


def pct(t):
    """Effect on log(outcome) as percent change."""
    return round(100 * float(np.expm1(t)), 2)


def interval_pct(th, se):
    """Effect and 95% interval as percent change: effect_pct, lo_pct, hi_pct."""
    return {"effect_pct": pct(th), "lo_pct": pct(th - 1.96 * se), "hi_pct": pct(th + 1.96 * se)}


def write_map(path, effects, cell_km, kx, meta, th0, se0, t_crit, bands=()):
    """GeoJSON grid of local effects, as percent change in the outcome per parent. th0, se0: the overall effect;
    t_crit: the adjusted critical |t| for `differs`.

    bands: [(key, label, per-cell thetas, per-cell SEs, overall theta, overall SE, critical t)] for the same cells,
    written as extra fields with a _key suffix.
    """
    def fields(th, se, ref, tc, key=""):
        s = f"_{key}" if key else ""
        return {f"{k}{s}": v for k, v in interval_pct(th, se).items()} | {
            # smoothed cells inherit the overall effect, so "differs from zero" would mark nearly all of them
            f"differs{s}": int(abs(th - ref) > tc * se)}

    meta = {**meta, **interval_pct(th0, se0), "t_crit": round(t_crit, 3),
            "bands": [{"key": k, "label": lab, **interval_pct(t, e), "t_crit": round(tc, 3)} for k, lab, _, _, t, e, tc in bands]}
    feats = []
    for i, (cx, cy, th, se, n) in enumerate(effects):
        x0, x1 = cx * cell_km / kx, (cx + 1) * cell_km / kx
        y0, y1 = cy * cell_km / 110.57, (cy + 1) * cell_km / 110.57
        props = fields(th, se, th0, t_crit) | {"wells": n}
        for k, _, ths, ses, t, _, tc in bands:
            props |= fields(ths[i], ses[i], t, tc, k)
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]},
            "properties": props,
        })
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"type": "FeatureCollection", "meta": meta, "features": feats}, f)
    print(f"wrote {path}: {len(feats)} cells of {cell_km:g} km" + (f", {len(bands)} distance bands" if bands else ""))


def oof(model, X, target, splits, rows=None, proba=False):
    """Out-of-fold predictions for every row; each fold's model is fitted on its training rows (only `rows` if given)."""
    out = np.empty(len(X))
    for train, test in splits:
        fit = train if rows is None else train[rows[train]]
        m = clone(model).fit(X[fit], target[fit])
        out[test] = m.predict_proba(X[test])[:, 1] if proba else m.predict(X[test])
    return out


def irm(y, t, X, groups, clip=0.02, repeats=REPEATS):
    """Interactive DML (AIPW) for a binary treatment, repeated over `repeats` random block splits like plr():
    median ATE, SE with the between-split spread, median share of clipped propensities.

    Outcome models: one family (HGB or splines + ridge) for both arms, the one with the lower out-of-fold error over
    all wells, each scored by its own arm's model. The other arm's predictions (the counterfactuals) cannot be
    scored, so they are clipped to the observed outcome range: a spline extrapolating into a region where that arm
    has no wells could otherwise run off. Propensity: the PROPENSITY candidate with the lowest out-of-fold log loss.
    """
    n = len(y)
    ths, ses, clips = [], [], []
    for s in range(repeats):
        splits = list(GroupKFold(n_splits=5, shuffle=True, random_state=s).split(X, y, groups))
        e = min((oof(m, X, t, splits, proba=True) for m in PROPENSITY), key=lambda p: log_loss(t, np.clip(p, 1e-6, 1 - 1e-6)))
        fams = [[oof(m, X, y, splits, rows=t == arm) for arm in (0, 1)]
                for m in (HistGradientBoostingRegressor(**HGB), SPLINE)]
        g0, g1 = min(fams, key=lambda g: np.mean((y - np.where(t == 1, g[1], g[0])) ** 2))
        g0, g1 = np.clip(g0, y.min(), y.max()), np.clip(g1, y.min(), y.max())
        clips.append(((e < clip) | (e > 1 - clip)).mean())
        e = e.clip(clip, 1 - clip)
        psi = g1 - g0 + t * (y - g1) / e - (1 - t) * (y - g0) / (1 - e)
        ths.append(psi.mean())
        ses.append(np.sqrt((np.bincount(groups, weights=psi - psi.mean()) ** 2).sum()) / n)
    ths, ses = np.array(ths), np.array(ses)
    theta = float(np.median(ths))
    return theta, float(np.sqrt(np.median(ses**2 + (ths - theta) ** 2))), float(np.median(clips))


def row(name, theta, se, note=""):
    print(f"{name:<34} {theta:+.4f}  se {se:.4f}  95% CI [{theta - 1.96 * se:+.4f}, {theta + 1.96 * se:+.4f}]  {note}")


# printed wording; wind.py passes its own
LABELS = dict(unit="wells", count="parents", per="per parent", pair="child vs parent", any="a parent")


def run(y, d, X, groups, lab=LABELS):
    """Print the estimates. Returns the PLR (theta, se, outcome residuals, treatment residuals)."""
    t = (d > 0).astype(float)
    print(f"{lab['unit']} {len(y):,}  blocks {groups.max() + 1:,}  mean {lab['count']} {d.mean():.2f}  share with {lab['any']} {t.mean():.2f}")
    print("effect on log(outcome):")
    row(f"naive OLS, {lab['per']}", *slope(y - y.mean(), d - d.mean(), groups))
    plr_th, plr_se, r2y, r2d, u, v = plr(y, d, X, groups)
    row(f"DML PLR, {lab['per']}", plr_th, plr_se, f"out-of-fold R2: Y {r2y:.2f}, D {r2d:.2f}")
    if min(t.mean(), 1 - t.mean()) < 0.05:
        print(f"{lab['pair']} skipped: fewer than 5% of {lab['unit']} are in one group")
    else:
        row(f"naive difference, {lab['pair']}", *slope(y - y.mean(), t - t.mean(), groups))
        th, se, clipped = irm(y, t, X, groups)
        row(f"DML IRM (ATE), {lab['pair']}", th, se, f"propensities clipped: {clipped:.1%}")
    return plr_th, plr_se, u, v


def run_rings(y, D, X, groups, edges, lab=LABELS, unit="m"):
    """Print one effect per distance ring (edges in unit); the rings enter one model together.
    Returns (ring labels, ring keys, theta, se, outcome residuals, ring-count residuals)."""
    pairs = list(zip([0, *edges[:-1]], edges))
    names = [f"{a:.0f}–{b:.0f} {unit}" for a, b in pairs]
    keys = [f"r{a:.0f}_{b:.0f}" for a, b in pairs]  # GeoJSON field suffix; the web page reads it from meta.bands
    flat = [n for n, c in zip(names, D.T) if np.ptp(c) == 0]
    if flat:
        raise SystemExit(f"ring {', '.join(flat)} has the same {lab['count']} for all {lab['unit']}; change --rings")
    print(f"rings, mean {lab['count']}: " + ", ".join(f"{n} {m:.2f}" for n, m in zip(names, D.mean(0))))
    naive = slope(y - y.mean(), D - D.mean(0), groups)
    th, se, _, r2d, u, v = plr(y, D, X, groups)
    for k, n in enumerate(names):
        row(f"naive OLS, {lab['per']} {n}", naive[0][k], naive[1][k])
        row(f"DML PLR, {lab['per']} {n}", th[k], se[k], f"out-of-fold R2 D {r2d[k]:.2f}")
    return names, keys, th, se, u, v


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
    local = local_effects(u, v, xy, 10.0, 10.0)
    assert len(local) == 16 and sum(e[4] for e in local) == n, "4x4 cells must cover every well"
    # effect 0 west of x=20, 1 east of it: cells at the border must borrow from the other side
    step = {e[0]: e[2] for e in local_effects((xy[:, 0] >= 20) * v, v, xy, 10.0, h=5.0) if e[1] == 0}
    assert step[0] < 0.05 < step[1] < 0.5 < step[2] < 0.95 < step[3], f"neighbour cells must contribute a little: {step}"
    V = np.column_stack([v, rng.normal(size=n)])  # a second, unrelated ring must not disturb the first
    step2 = {e[0]: e[2] for e in local_effects((xy[:, 0] >= 20) * v, V, xy, 10.0, h=5.0) if e[1] == 0}
    assert all(np.allclose(step2[c], [step[c], 0], atol=0.03) for c in step), f"joint local slopes: {step2}"
    assert abs(np.median([e[2] for e in local]) - th) < 0.05, "local effects should centre on the global one"
    # map bandwidth and multiple testing: a sharp step needs a local bandwidth and shows; a constant effect flags no cell
    blocks = np.unique(np.floor(xy / BLOCK_KM).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    noise = np.random.default_rng(1).normal(size=n)  # own stream: the IRM and two-treatment data below stay as they were
    for name, us in (("step", (xy[:, 0] >= 20) * v + noise), ("constant", 0.5 * v + noise)):
        h, _ = map_bandwidth(us, v, xy, blocks)
        tc = map_tcrit(v, xy, h)[1]
        th0 = slope(us - us.mean(), v - v.mean(), blocks)[0]
        flagged = np.mean([abs(c[2] - th0) > tc * c[3] for c in local_effects(us, v, xy, 10.0, h)])
        print(f"map, {name} effect: bandwidth {h:g} km, adjusted |t| > {tc:.2f}, cells that differ {flagged:.0%}")
        assert name == "constant" or (np.isfinite(h) and flagged >= 0.5), "a step needs a local fit, and most cells differ"
        assert name == "step" or flagged <= 0.05, "the adjusted alpha should flag (almost) no cell for a constant effect"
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

    # two treatments fitted together: each must lose most of its naive bias
    d2 = np.column_stack([conf + rng.normal(size=n), 0.5 * conf + rng.normal(size=n)])
    y2 = -0.3 * d2[:, 0] + 0.2 * d2[:, 1] + 2 * conf + rng.normal(size=n)
    naive2, _ = slope(y2 - y2.mean(), d2 - d2.mean(0), groups)
    th2, se2, *_ = plr(y2, d2, X, groups)
    print(f"PLR, two treatments: true [-0.3, 0.2], naive {naive2.round(3)}, DML {th2.round(3)} (se {se2.round(3)})")
    true2 = np.array([-0.3, 0.2])
    assert np.all(np.abs(th2 - true2) < 0.15 * np.abs(naive2 - true2)), "joint PLR should remove 85% of each naive bias"

    # parent counting: A is the study well; only B is near enough and old enough
    day0 = (2015.5 - 1970) * 365.25
    wells = {  #        A     B (parent)  C (far, old)  E (newer)  F (inside the lag)
        "x": np.array([0.0, 0.1, 3.0, 0.1, 0.0]),
        "ykm": np.zeros(5),
        "day": day0 + np.array([0.0, -200, -1000, 10, -100]),
        "cy": np.array([2015.0, 2014, 2012, 2015, 2015]),
        "y": np.array([100.0, 50, 200, 80, 60]),
    }
    wells |= {c: np.ones(5) for c in ("total_depth", "top_depth", "base_depth", "op", "zone")}
    _, d, X, _, _ = build(wells, 0.8, 2015, 2015)  # study wells in row order: A, E, F
    assert d.tolist() == [1, 1, 0], f"parents must be within the radius and {LAG_DAYS}+ days older, got {d}"
    assert X[0, -1] == 1 and np.isclose(X[0, -2], np.log(200)), "quality proxy must use only wells 2+ years older"
    _, D, _, _, _ = build(wells, [0.05, 0.1, 0.8, 4.0], 2015, 2015)  # B sits exactly on the 0.1 km edge
    assert D[0].tolist() == [0, 1, 0, 1], f"rings must split parents by distance, got {D[0]}"
    assert build(wells, [0.8], 2015, 2015)[1].shape == (3, 1), "one ring must still give one column per ring"

    # map file: the web page builds field names from meta.bands[].key, so they must match the feature fields
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "map.geojson")
        write_map(path, [(0, 0, 0.05, 0.05, 40)], 20.0, 100.0, {}, 0.0, 0.01, 1.96, [("r0_200", "0–200 m", [-0.05], [0.01], 0.0, 0.01, 1.96)])
        with open(path) as f:
            j = json.load(f)
    p = j["features"][0]["properties"]
    assert j["meta"]["bands"][0]["key"] == "r0_200", j["meta"]
    assert {"effect_pct", "differs", "wells", "effect_pct_r0_200", "lo_pct_r0_200", "hi_pct_r0_200"} <= p.keys(), p
    assert p["differs_r0_200"] == 1 and p["differs"] == 0, "differs compares each cell with its own overall effect"

    print("selftest ok")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ddb", default=os.path.expanduser("~/Documents/ArcGIS/Projects/ERGIS/ERGIS.ddb"))
    p.add_argument("--play", default="WOLFCAMP DELAWARE")
    p.add_argument("--outcome", default=OUTCOMES[0], choices=OUTCOMES)
    p.add_argument("--radius-m", type=float, default=800)
    p.add_argument("--years", type=int, nargs=2, default=[2012, 2023], metavar=("FROM", "TO"))
    p.add_argument("--rings", type=float, nargs="+", metavar="M",
                   help="also estimate one effect per distance ring, e.g. --rings 200 400 800 1600")
    p.add_argument("--map", metavar="GEOJSON", help="write per-area effects for the web map")
    p.add_argument("--map-km", type=float, default=20.0, help="map cell size")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    if a.rings and (min(a.rings) <= 0 or list(a.rings) != sorted(set(a.rings))):
        p.error("--rings must be positive and strictly increasing")
    w = load(a.ddb, a.play, a.outcome)
    if not len(w["y"]):
        raise SystemExit(f"no wells for play {a.play!r}")
    print(f"{a.play}: {a.outcome}, parents within {a.radius_m:.0f} m, completed {a.years[0]}-{a.years[1]}")
    y, d, X, groups, xy = build(w, a.radius_m / 1000, *a.years)
    if np.ptp(d) == 0:  # slope() cannot divide by a treatment that never varies
        raise SystemExit(f"every well has the same parent count within {a.radius_m:.0f} m; change --radius-m")
    th, se, u, v = run(y, d, X, groups)
    rings = None
    if a.rings:
        yr, D, Xr, gr, _ = build(w, np.array(a.rings) / 1000, *a.years)  # same study wells, same order
        rings = run_rings(yr, D, Xr, gr, a.rings)
    if a.map:
        h, cv = map_bandwidth(u, v, xy, groups)
        enp, tc = map_tcrit(v, xy, h)
        print(f"map bandwidth by block CV: {h:g} km (CV MSE " + ", ".join(f"{b:g} km {c:.4f}" for b, c in zip(MAP_BANDWIDTHS_KM, cv))
              + f"), effective parameters {enp:.1f}, adjusted |t| > {tc:.2f}")
        bands = []
        if rings:
            names, keys, thr, ser, ur, vr = rings
            cells = local_effects(ur, vr, xy, a.map_km, h)  # the single-radius bandwidth; t_crit for k + 1 parameters
            tcr = map_tcrit(vr, xy, h)[1]
            bands = [(keys[k], names[k], [c[2][k] for c in cells], [c[3][k] for c in cells], thr[k], ser[k], tcr)
                     for k in range(len(names))]
        meta = {"play": a.play, "outcome": a.outcome, "radius_m": a.radius_m, "years": a.years, "wells": len(y),
                "bandwidth_km": h if np.isfinite(h) else None, "enp": round(enp, 1)}
        write_map(a.map, local_effects(u, v, xy, a.map_km, h), a.map_km, w["kx"], meta, th, se, tc, bands)


if __name__ == "__main__":
    main()

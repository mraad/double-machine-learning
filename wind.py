"""Spatial DML + GWR on public US wind data.

Question: how much does a new wind plant's capacity factor change per 100 MW of older turbines
already standing within RADIUS km (wakes, plus grid congestion)?  See WIND.md.

Data, downloaded to data/wind/ on first run (about 300 MB fetched, 15 MB kept; public domain):
USGS US Wind Turbine Database (every turbine: location, year, size) and EIA-923 (plant generation).

    uv run wind.py                         # naive, DML PLR, IRM, rings, GWR map of the PLR residuals
    uv run wind.py --geojson docs/wind-app/data/wind-cv.geojson --geojson-forced 100 docs/wind-app/data/wind-k100.geojson  # web app data
    uv run wind.py --selftest              # real plant geometry, synthetic outcome with a known theta(s)
"""

import argparse
import datetime
import json
import os
import urllib.request
import zipfile

import duckdb
import numpy as np
from scipy import stats
from sklearn.metrics.pairwise import haversine_distances
from sklearn.neighbors import BallTree

from dml import interval_pct, plr, run, run_rings, slope

LABELS = dict(unit="plants", count="100 MW of older turbines", per="per 100 MW older turbines",
              pair="older turbines nearby vs none", any="older turbines")

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "wind")
USWTDB = "https://energy.usgs.gov/uswtdb/assets/data/uswtdbCSV.zip"
EIA923 = "https://www.eia.gov/electricity/data/eia923/archive/xls/f923_{}.zip"
GEN_YEARS = range(2011, 2025)  # EIA-923 before 2011 is .xls, which DuckDB cannot read
R_EARTH = 6371.0
PER = 100.0  # D is in 100 MW of older capacity: about one typical plant
# capacity, not turbine count: Tehachapi's ~2,000 small 1980s turbines would otherwise dominate every slope
RESOURCE_KM = 50.0  # pre-treatment wind-resource proxy: older plants' capacity factor within this distance
BLOCK_KM = 100.0  # folds and clustered SEs; wider than the outer ring so neighbours share a block
NEIGHBOURS = [25, 50, 100, 200, 400, 0]  # adaptive bandwidths: distance to the k-th nearest plant; 0 = one global slope


def fetch():
    """Download once; cache turbines as uswtdb.csv, EIA-923 wind generation as gen.csv (plant, year, mwh), and what
    was downloaded as VERSION: the USGS link always serves the newest release, and EIA revises recent years."""
    os.makedirs(DATA, exist_ok=True)

    def get(url, path):
        if not os.path.exists(path):
            print(f"downloading {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})  # eia.gov rejects urllib's default
            with urllib.request.urlopen(req, timeout=60) as r, open(path + ".part", "wb") as f:
                f.write(r.read())
            os.replace(path + ".part", path)

    if not os.path.exists(f"{DATA}/uswtdb.csv"):
        get(USWTDB, f"{DATA}/uswtdb.zip")
        with zipfile.ZipFile(f"{DATA}/uswtdb.zip") as z, open(f"{DATA}/uswtdb.csv", "wb") as f:
            name = next(n for n in z.namelist() if n.endswith(".csv"))  # e.g. uswtdb_V9_1_20260928.csv
            f.write(z.read(name))
        with open(f"{DATA}/VERSION", "w") as f:
            f.write(name + "\n")
        os.remove(f"{DATA}/uswtdb.zip")
    if os.path.exists(f"{DATA}/gen.csv"):
        return
    con = duckdb.connect()
    con.execute("INSTALL excel; LOAD excel")
    parts = []
    for y in GEN_YEARS:
        get(EIA923.format(y), f"{DATA}/f923_{y}.zip")
        with zipfile.ZipFile(f"{DATA}/f923_{y}.zip") as z:
            xlsx = z.extract(next(n for n in z.namelist() if "2_3_4_5" in n and n.endswith(".xlsx")), DATA)
        sheet = f"read_xlsx('{xlsx}', sheet='Page 1 Generation and Fuel Data', header=false, all_varchar=true"
        hdr = [" ".join((c or "").split()).lower() for c in con.execute(f"SELECT A, O, CR FROM {sheet}, range='A6:CR6')").fetchone()]
        assert hdr == ["plant id", "reported fuel type code", "net generation (megawatthours)"], f"{y}: layout changed {hdr}"
        parts.append(con.execute(f"""SELECT {y} AS year, CAST(A AS INTEGER) AS plant, sum(TRY_CAST(CR AS DOUBLE)) AS mwh
                                     FROM {sheet}, range='A7:CR100000') WHERE O = 'WND' GROUP BY ALL ORDER BY plant""").fetchall())
        os.remove(xlsx)
    with open(f"{DATA}/gen.csv", "w") as f:
        f.write("year,plant,mwh\n" + "".join(f"{y},{p},{m}\n" for part in parts for y, p, m in part if m is not None))
    with open(f"{DATA}/VERSION", "a") as f:
        f.write(f"EIA-923 {GEN_YEARS[0]}-{GEN_YEARS[-1]} downloaded {datetime.date.today()}\n")
    for y in GEN_YEARS:  # kept until now, so a failed run resumes without downloading them again
        os.remove(f"{DATA}/f923_{y}.zip")


def load():
    """Turbines (plant, lon, lat, year, MW), plants (one row per EIA plant), and capacity factor per plant-year."""
    fetch()
    con = duckdb.connect()
    # one thread: parallel aggregation sums floats (avg) in a varying order and breaks mode() ties arbitrarily
    # (manufacturer code), so plant features, and every estimate, changed between runs
    con.execute("SET threads = 1")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_csv('{DATA}/uswtdb.csv') WHERE t_offshore = 0")
    con.execute(f"CREATE VIEW g AS SELECT * FROM read_csv('{DATA}/gen.csv')")
    # unknown size: the average turbine built within 2 years, not 0 MW (2,990 turbines in v9.1; 1983 has no known size)
    turb = con.execute("""SELECT eia_id, xlong, ylat, p_year,
                                 coalesce(t_cap, 1000.0 * p_cap / p_tnum,
                                          avg(t_cap) OVER (ORDER BY p_year RANGE BETWEEN 2 PRECEDING AND 2 FOLLOWING)) / 1000.0 AS mw
                          FROM t WHERE p_year IS NOT NULL""").fetchnumpy()
    con.execute("""
        CREATE TEMP TABLE p AS
        SELECT eia_id AS plant, min(p_year) y0, max(p_year) y1, avg(xlong) lon, avg(ylat) lat, count(*) n,
               sum(t_cap) / 1000.0 AS mw, avg(t_hh) hh, avg(t_rd) rd, avg(t_cap * 1000.0 / t_rsa) sp,
               dense_rank() OVER (ORDER BY mode(t_manu)) manu, min(t_retro_yr) retro, mode(p_name) name, mode(t_state) state
        FROM t WHERE eia_id IS NOT NULL
        GROUP BY eia_id HAVING count(t_cap) = count(*) AND count(p_year) = count(*)  -- size and year of every turbine
        """)
    plants = con.execute("SELECT * EXCLUDE (retro) FROM p ORDER BY plant").fetchnumpy()  # folds depend on row order
    # capacity factor only once every phase is online and before any repowering changed the capacity
    cf = con.execute("""
        SELECT plant, g.year, g.mwh / (p.mw * 8760) AS cf FROM g JOIN p USING (plant)
        WHERE g.year > p.y1 AND (p.retro IS NULL OR g.year < p.retro) ORDER BY plant, g.year
        """).fetchnumpy()
    turb, plants, cf = ({k: v if v.dtype.kind in "OU" else np.ma.filled(v.astype(float), np.nan) for k, v in r.items()}  # text stays text
                        for r in (turb, plants, cf))
    assert not np.isnan(turb["mw"]).any(), "a turbine size is still unknown"
    ok = (cf["cf"] > 0.05) & (cf["cf"] < 0.7)  # outside this: partial reporting or a capacity mismatch
    return turb, plants, {k: v[ok] for k, v in cf.items()}


def build(turb, plants, cf, radius_km, years=(2010, 2023)):
    """Study plants -> (Y, D, X, block ids, lon/lat, row indices into plants). Y = log capacity factor in the first full year.

    D = capacity (in 100 MW) of turbines from earlier years within radius_km of each of the plant's own turbines,
    averaged over them: half of all plants span more than 10 km, so a circle round the centre misses neighbours.
    Ring edges give one column per ring.
    """
    pcf = {(int(p), int(y)): c for p, y, c in zip(cf["plant"], cf["year"], cf["cf"])}
    y0 = plants["y0"]
    first = np.array([pcf.get((int(p), int(y) + 1), np.nan) for p, y in zip(plants["plant"], y0)])
    # repowered plants need no filter here: load() drops capacity factors from the repower year on
    study = np.flatnonzero((y0 == plants["y1"]) & (y0 >= years[0]) & (y0 <= years[1]) & ~np.isnan(first))
    ll = np.column_stack([plants["lon"], plants["lat"]])[study]
    rad = lambda lonlat: np.radians(lonlat[:, ::-1])  # BallTree haversine wants (lat, lon) in radians

    edges = np.atleast_1d(radius_km)
    tll = np.column_stack([turb["xlong"], turb["ylat"]])
    tree = BallTree(rad(tll), metric="haversine")
    own = {}
    for j, e in enumerate(turb["eia_id"]):
        if not np.isnan(e):
            own.setdefault(int(e), []).append(j)
    pl = np.column_stack([plants["lon"], plants["lat"]])
    wide = BallTree(rad(pl), metric="haversine").query_radius(rad(ll), r=RESOURCE_KM / R_EARTH)
    cf_by_plant = {}
    for p, y, c in zip(cf["plant"], cf["year"], cf["cf"]):
        cf_by_plant.setdefault(int(p), []).append((y, np.log(c)))

    d = np.empty((len(study), len(edges)))
    q_mean, q_n = np.full(len(study), np.nan), np.zeros(len(study))
    for k, i in enumerate(study):
        near, dist = tree.query_radius(rad(tll[own[int(plants["plant"][i])]]), r=edges[-1] / R_EARTH, return_distance=True)
        per_turbine = []
        for nb, db in zip(near, dist):
            old = turb["p_year"][nb] < y0[i]  # a plant's own turbines share its year, so they never count
            # ring j holds edges[j-1] < distance <= edges[j], the closed edge query_radius uses
            per_turbine.append(np.bincount(np.searchsorted(edges, db[old] * R_EARTH), weights=turb["mw"][nb][old],
                                           minlength=len(edges)))
        d[k] = np.mean(per_turbine, axis=0) / PER
        # only years before this plant existed: its own wakes cannot reach the proxy
        vals = [c for j in wide[k] if j != i for yr, c in cf_by_plant.get(int(plants["plant"][j]), []) if yr < y0[i]]
        q_n[k] = len(vals)
        if vals:
            q_mean[k] = np.mean(vals)

    cols = ["lon", "lat", "y0", "n", "hh", "rd", "sp", "manu"]
    X = np.column_stack([plants[c][study] for c in cols] + [np.log(plants["mw"][study]), q_mean, q_n])
    xkm = np.column_stack([ll[:, 0] * 111.32 * np.cos(np.radians(ll[:, 1])), ll[:, 1] * 110.57])  # sinusoidal, blocks only
    groups = np.unique(np.floor(xkm / BLOCK_KM).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    return np.log(first[study]), d[:, 0] if np.ndim(radius_km) == 0 else d, X, groups, ll, study


def bandwidth(dkm, k):
    """Adaptive bandwidth per unit: distance to its k-th nearest neighbour (k = 0: infinite, a global fit).
    Fixed distances fail here: plants in Maine or Wyoming have no neighbour within 50 km."""
    return np.full(len(dkm), np.inf) if k == 0 else np.sort(dkm, axis=1)[:, k]


def gwr(u, v, dkm, h, exclude=None):
    """Local regression of u on (1, v) at every unit, Gaussian kernel exp(-d^2 / 2h_i^2), h: one bandwidth per unit.

    Returns slope, its robust SE, hat-matrix diagonal, and fitted values. Slopes and hat diagonal match PySAL
    mgwr to 1e-8 (its adaptive bw = k + 1, as it counts the unit itself). The SE is an HC3 sandwich on each local
    fit's own residuals. In the shuffle placebo at k = 100 with the adjusted alpha, HC3 flags 4.5% of plants; before the
    D fix, classic GWR's sigma^2 C C' flagged 7.2% and HC0 6.2% (heavy-tailed v, unequal residual variance).
    exclude: boolean matrix of pairs to leave out, for block cross-validation.
    """
    W = np.exp(-0.5 * (dkm / h[:, None]) ** 2)
    if exclude is not None:
        W = np.where(exclude, 0.0, W)
    s0, s1, s2 = W.sum(1), W @ v, W @ (v * v)
    det = s0 * s2 - s1 * s1
    a = (s2 * (W @ u) - s1 * (W @ (u * v))) / det
    b = (s0 * (W @ (u * v)) - s1 * (W @ u)) / det
    fit = a + b * v
    hii = (s2 - 2 * s1 * v + s0 * v * v) / det  # x_i' (X'W_i X)^-1 x_i, with w_ii = 1
    lev = W * (s2[:, None] - 2 * s1[:, None] * v + s0[:, None] * v * v) / det[:, None]  # leverage of j in fit i
    # HC3: residuals inflated by 1 / (1 - leverage); the few plants with huge v otherwise get too-small SEs
    R = (W * (u[None, :] - a[:, None] - b[:, None] * v[None, :]) / (1 - lev)) ** 2
    q0, q1, q2 = R.sum(1), R @ v, R @ (v * v)
    var_b = (s1 * s1 * q0 - 2 * s1 * s0 * q1 + s0 * s0 * q2) / det**2  # [(X'WX)^-1 X'W E^2 W X (X'WX)^-1]_bb
    return b, np.sqrt(var_b), hii, fit


def local_gwr(u, v, ll, groups, alpha=0.05, k=None):
    """Pick the neighbour count by leave-one-block-out CV (or take k), then GWR with da Silva-Fotheringham adjusted alpha.

    Returns dict: k, h (km per unit), cv scores, theta, se, t (local vs global theta), enp, t_crit (adjusted), global theta, distances.
    """
    dkm = haversine_distances(np.radians(ll[:, ::-1])) * R_EARTH
    same = groups[:, None] == groups[None, :]
    ks = [c for c in NEIGHBOURS if c < len(u)]  # few plants (a narrow --years) cannot have a 400th neighbour
    cv = [np.mean((u - gwr(u, v, dkm, bandwidth(dkm, c), same)[3]) ** 2) for c in ks]
    assert np.all(np.isfinite(cv)), f"undefined local fit in CV: {cv}"
    k = ks[int(np.argmin(cv))] if k is None else k
    h = bandwidth(dkm, k)
    theta, se, hii, fit = gwr(u, v, dkm, h)
    n, enp = len(u), hii.sum()
    # family-wise alpha for ENP effective parameters spread over p = 2 per local model
    t_crit = stats.t.ppf(1 - alpha * 2 / enp / 2, n - enp)
    th0 = slope(u - u.mean(), v - v.mean(), groups)[0]
    return dict(k=k, h=h, ks=ks, cv=cv, theta=theta, se=se, t=(theta - th0) / se, enp=enp, t_crit=t_crit, th0=th0, dkm=dkm)


def report_gwr(g):
    print("GWR on the PLR residuals (per 100 MW older capacity):")
    print("  block-CV MSE by neighbours: " + ", ".join(f"{k or 'global'} {c:.5f}" for k, c in zip(g["ks"], g["cv"])))
    t = g["t"]
    print(f"  chosen {g['k'] or 'global'} (median bandwidth {np.median(g['h']):.0f} km), effective parameters {g['enp']:.1f}, adjusted |t| > {g['t_crit']:.2f} "
          f"(unadjusted 1.96)")
    print(f"  local slopes: median {np.median(g['theta']):+.4f}, 10-90% [{np.percentile(g['theta'], 10):+.4f}, "
          f"{np.percentile(g['theta'], 90):+.4f}]")
    print(f"  plants that differ from the overall {g['th0']:+.4f}: adjusted {np.mean(abs(t) > g['t_crit']):.1%}, "
          f"unadjusted {np.mean(abs(t) > 1.96):.1%}")


def placebo(u, v, g, reps=50, seed=0):
    """Shuffle (u, v) pairs over plant locations: no real local difference remains.
    Returns the share flagged at g's critical t, the share at 1.96, and all shuffled |t| (for calibrate())."""
    rng = np.random.default_rng(seed)
    th0 = np.cov(u, v)[0, 1] / np.var(v, ddof=1)  # this data's own overall slope; shuffling does not change it
    adj, raw, tnull = [], [], []
    for _ in range(reps):
        p = rng.permutation(len(u))
        th, se, hii, fit = gwr(u[p], v[p], g["dkm"], g["h"])
        t = np.abs(th - th0) / se
        adj.append(np.mean(t > g["t_crit"]))
        raw.append(np.mean(t > 1.96))
        tnull.append(t)
    return np.mean(adj), np.mean(raw), np.concatenate(tnull)


def calibrate(g, tnull, alpha=0.05):
    """Critical |t| from the shuffle placebo: the quantile of the shuffled |t| at the adjusted level alpha * 2 / ENP,
    never below the analytic value. HC3 SEs are still too small for the plants with very large v: the analytic
    critical t flagged 6.1% of shuffled plants at k = 100 where the adjusted level allows 1%.
    shortcut: one pooled threshold for all plants, not one per plant (that needs far more shuffles); WIND.md gives the
    per-location false-flag rates it leaves, upgrade if a forced local map is ever used as a result."""
    return max(g["t_crit"], float(np.quantile(tnull, 1 - alpha * 2 / g["enp"])))


def write_geojson(path, ll, y, d, study, plants, g, meta):
    """One point per study plant with its outcome, treatment and local GWR effect; meta holds the run's results."""
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lo, 4), round(la, 4)]},
              "properties": {"plant": int(plants["plant"][i]), "name": plants["name"][i], "state": plants["state"][i],
                             "year": int(plants["y0"][i]), "mw": round(float(plants["mw"][i]), 1),
                             "cf": round(float(np.exp(yi)), 4), "older_mw": round(float(di * PER), 1),
                             **interval_pct(th, se), "differs": int(abs(ti) > g["t_crit"])}}
             for (lo, la), yi, di, i, th, se, ti in zip(ll, y, d, study, g["theta"], g["se"], g["t"])]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"type": "FeatureCollection", "meta": meta, "features": feats}, f, allow_nan=False)
    print(f"wrote {path}: {len(feats)} plants")


def selftest():
    """Hand-made plants for build(), then real plant geometry with synthetic outcomes; DML and GWR checked apart."""
    # 0. build() on five plants at lat 40 (0.01 deg lon = 0.85 km). Plant 1 is the study plant, online 2015,
    # turbines at -100.06 and -99.94: older plant 2 is 6.8 km from the east one, 17 km from the west one, 11.9 km from
    # the centre. Plant 3 is older but 30 km away; plant 4 is newer; plant 5 shares plant 1's year.
    ids = np.array([1, 1, 2, 3, 4, 5.0])
    turb0 = {"eia_id": ids, "xlong": np.array([-100.06, -99.94, -99.86, -100.0, -99.95, -99.93]),
             "ylat": np.array([40, 40, 40, 40.27, 40, 40]), "p_year": np.array([2015, 2015, 2012, 2012, 2016, 2015.0]),
             "mw": np.array([2, 2, 3, 50, 5, 7.0])}
    pid = np.arange(1, 6.0)
    plants0 = {"plant": pid, "y0": np.array([2015, 2012, 2012, 2016, 2015.0]), "lon": np.array([-100, -99.86, -100, -99.95, -99.93]),
               "lat": np.array([40, 40, 40.27, 40, 40])} | {c: np.ones(5) for c in ("n", "hh", "rd", "sp", "manu", "mw")}
    plants0["y1"] = plants0["y0"]
    cf0 = {"plant": np.array([1, 2, 2, 2, 3, 4.0]), "year": np.array([2016, 2013, 2014, 2015, 2013, 2017.0]),
           "cf": np.array([0.4, 0.3, 0.3, 0.5, 0.2, 0.35])}
    y0_, d0_, X0, *_ = build(turb0, plants0, cf0, 10.0, (2015, 2015))  # plant 5 has no outcome, so only plant 1
    assert np.allclose(y0_, np.log([0.4])), y0_
    assert np.allclose(d0_, [3 / 2 / PER]), f"D: older, within 10 km of each own turbine, averaged; got {d0_ * PER} MW"
    assert X0[0, -1] == 3 and np.isclose(X0[0, -2], np.mean(np.log([0.3, 0.3, 0.2]))), "proxy: only years before 2015"
    D0 = build(turb0, plants0, cf0, [5, 10, 40], (2015, 2015))[1]
    assert np.allclose(D0 * PER, [[0, 1.5, 51.5]]), f"rings per own turbine, averaged: {D0 * PER}"

    turb, plants, cf = load()
    _, d0, X, groups, ll, _ = build(turb, plants, cf, 10.0)
    rng = np.random.default_rng(0)
    theta = -0.10 * (1 + np.tanh((ll[:, 0] + 100) / 2)) / 2  # per 100 MW: -0.10 east of -100°, 0 west
    # confounders, nonlinear but observed: the resource proxy, and a regional field at 300+ km scale
    z = lambda a: (a - np.nanmean(a)) / np.nanstd(a)
    conf = np.nan_to_num(z(X[:, -2])) ** 2 + np.sin(ll[:, 0] / 3) * np.cos(ll[:, 1] / 3)

    # 1. DML, moderate confounding. Stronger confounding leaves most of the bias at this sample size
    # (about 780 plants), with any tree learner tried; WIND.md has the scan. Thresholds set after that scan.
    d = d0 + 0.5 * np.clip(conf, 0, None)
    y = 0.15 * conf + theta * d + rng.normal(0, 0.1, len(d))
    naive, naive_se = slope(y - y.mean(), d - d.mean(), groups)
    th, se, _, _, u, v = plr(y, d, X, groups)
    target = np.sum(theta * v * v) / np.sum(v * v)  # what PLR estimates when theta varies: variance-weighted mean
    print(f"PLR: target {target:+.4f}, naive {naive:+.4f} (se {naive_se:.4f}), DML {th:+.4f} (se {se:.4f})")
    assert naive - target > naive_se, "the synthetic data must bias the naive slope upward"
    assert abs(th - target) < 0.5 * abs(naive - target), "PLR should remove at least half of the naive bias"

    # 2. GWR alone, on residuals with a known surface: the real treatment residuals v, synthetic u
    us = theta * v + rng.normal(0, u.std(), len(v))
    g = local_gwr(us, v, ll, groups)
    report_gwr(g)
    east, west = ll[:, 0] > -98, ll[:, 0] < -102
    print(f"  true east {theta[east].mean():+.3f} west {theta[west].mean():+.3f}; "
          f"GWR east {g['theta'][east].mean():+.3f} west {g['theta'][west].mean():+.3f}")
    assert g["k"] > 0, "CV should prefer a local fit when the effect varies"
    assert g["theta"][east].mean() < g["theta"][west].mean() - 0.03, "GWR should find the east-west difference"

    # 3. constant effect, shuffled over locations, at the local bandwidth just chosen: chance flags only
    uc = -0.05 * v + rng.normal(0, u.std(), len(v))
    adj, raw, tnull = placebo(uc, v, g, reps=20)
    gc = g | {"t_crit": calibrate(g, tnull)}
    fresh = placebo(uc, v, gc, reps=20, seed=1)[0]
    print(f"constant effect, shuffle placebo: flagged adjusted {adj:.1%}, unadjusted {raw:.1%}; "
          f"calibrated |t| > {gc['t_crit']:.2f} flags {fresh:.1%} of fresh shuffles")
    assert adj <= 0.05, "adjusted alpha must keep chance flags at or under 5%"
    target = 0.05 * 2 / g["enp"]  # the adjusted per-plant level that calibrate() aims at
    assert gc["t_crit"] >= g["t_crit"] and fresh <= 2 * target, f"calibrated t must hold on fresh shuffles (target {target:.1%})"

    # 4. gwr() with an infinite bandwidth is the global slope with an intercept
    b, *_ = gwr(us, v, g["dkm"], bandwidth(g["dkm"], 0))
    assert np.allclose(b, slope(us - us.mean(), v - v.mean(), groups)[0]), "infinite bandwidth must equal OLS"
    print("selftest ok")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--radius-km", type=float, default=10.0)
    p.add_argument("--rings", type=float, nargs="+", default=[5, 10, 20, 40], metavar="KM")
    p.add_argument("--years", type=int, nargs=2, default=[2010, 2023], metavar=("FROM", "TO"),
                   help="year the plant came online; the outcome is the next calendar year")
    p.add_argument("--geojson", metavar="PATH", help="write per-plant GWR effects")
    p.add_argument("--neighbours", type=int, help="force the GWR bandwidth to this neighbour count (0 = global)")
    p.add_argument("--geojson-forced", nargs=2, metavar=("K", "PATH"),
                   help="also write a GWR fit forced to K neighbours, reusing this run's DML and rings")
    p.add_argument("--placebo", type=int, default=50, help="shuffle placebo repetitions (0 to skip)")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    if min(a.rings) <= 0 or list(a.rings) != sorted(set(a.rings)):
        p.error("--rings must be positive and strictly increasing")
    turb, plants, cf = load()
    y, d, X, groups, ll, study = build(turb, plants, cf, a.radius_km, a.years)
    forced = int(a.geojson_forced[0]) if a.geojson_forced else None
    for name, k in (("--neighbours", a.neighbours), ("--geojson-forced K", forced)):
        if k is not None and not 0 <= k < len(y):
            p.error(f"{name} must be 0 (global) or 1 to {len(y) - 1}: there are {len(y)} plants")
    with open(f"{DATA}/VERSION") as f:
        version = "; ".join(f.read().split("\n")).strip("; ")
    print("data: " + version)
    print(f"US onshore wind: log capacity factor in the first full year, older turbine capacity within {a.radius_km:g} km "
          f"of each of the plant's turbines, online {a.years[0]}-{a.years[1]}")
    mean_cf = round(float(np.exp(y).mean()), 3)
    print(f"mean capacity factor {mean_cf:.3f}")
    th, se, u, v = run(y, d, X, groups, LABELS)
    _, D, Xr, gr, *_ = build(turb, plants, cf, a.rings, a.years)
    ring_names, _, ring_th, ring_se, _, _ = run_rings(y, D, Xr, gr, a.rings, LABELS, "km")
    fits = [(a.geojson, a.neighbours, "cv" if a.neighbours is None else "forced")]
    if a.geojson_forced:
        fits.append((a.geojson_forced[1], forced, "forced"))
    for path, k, selected_by in fits:
        g = local_gwr(u, v, ll, groups, k=k)
        report_gwr(g)
        adj = raw = fresh = None
        t_analytic = g["t_crit"]
        if a.placebo:
            adj, raw, tnull = placebo(u, v, g, a.placebo)
            print(f"  shuffle placebo ({a.placebo}x): flagged adjusted {adj:.1%}, unadjusted {raw:.1%}")
            g["t_crit"] = calibrate(g, tnull)
            fresh = placebo(u, v, g, a.placebo, seed=1)[0]
            print(f"  calibrated |t| > {g['t_crit']:.2f}: plants that differ {np.mean(np.abs(g['t']) > g['t_crit']):.1%}; "
                  f"fresh shuffles ({a.placebo}x) flag {fresh:.1%}")
        if path:
            h = float(np.median(g["h"]))
            meta = {"data": version, "radius_km": a.radius_km, "years": a.years, "plants": len(y), "mean_cf": mean_cf,
                    **interval_pct(th, se), "theta": round(float(th), 4), "se": round(float(se), 4),
                    "rings": [{"label": n, "theta": round(float(t), 4), "se": round(float(e), 4)} for n, t, e in zip(ring_names, ring_th, ring_se)],
                    "gwr": {"neighbours": g["k"], "selected_by": selected_by,
                            "bandwidth_km_median": round(h, 1) if np.isfinite(h) else None,  # JSON has no Infinity
                            "cv": [{"k": c, "mse": round(float(m), 5)} for c, m in zip(g["ks"], g["cv"])],
                            "enp": round(float(g["enp"]), 2), "t_crit": round(float(g["t_crit"]), 3),
                            "t_crit_analytic": round(float(t_analytic), 3),
                            # adjusted: share of fresh shuffles flagged at the calibrated t; analytic: at the analytic t
                            "placebo": {"reps": a.placebo, "adjusted": fresh and round(fresh, 4),
                                        "analytic": adj and round(adj, 4), "unadjusted": raw and round(raw, 4)}}}
            write_geojson(path, ll, y, d, study, plants, g, meta)


if __name__ == "__main__":
    main()

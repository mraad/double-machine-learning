# Candidate public datasets

Datasets for testing and replicating the spatial DML + GWR method without the ERGIS (ArcGIS) wells. Real data never contains the true effect: validation needs synthetic outcomes with a known effect, real data gives replication. Status as of 2026-11-30; entries marked *unchecked* were described from memory and their access terms not opened.

## Validation (known truth)

| Dataset | What it is | Use |
|---|---|---|
| [SpaCE](https://arxiv.org/abs/2312.00710) ([data](https://www.github.com/NSAPH-Projects/space-data)) | Semi-synthetic benchmarks: real treatment and covariates, model-generated outcomes, true counterfactuals, coordinates, confounding scores | External test that DML + GWR removes spatial confounding. Counties and grid cells, no interference |
| MGWR simulation design (Fotheringham et al. 2017) | 25×25 grid with known coefficient surfaces | Test that a bandwidth rule recovers a surface |
| Real geometry + synthetic outcome | Real unit locations, dates and treatment, outcome generated with a known θ(s) | Strongest test for this project; used by `wind.py --selftest` |

## Oil and gas (replication)

| Dataset | Free content | Notes |
|---|---|---|
| [Colorado ECMC](https://ecmc.colorado.gov/data-maps-reports/downloadable-data-documents) | Well surface and bottom-hole locations, production by formation since 1999, completions | Bottom-hole points approximate lateral length |
| [Texas RRC](https://www.rrc.texas.gov/resource-center/research/data-sets-available-for-download/) | Production Data Query dump (CSV, 1993 on), wellbore files | Wolfcamp Delaware replication; production by lease, not well; check current terms |
| [North Dakota NDIC](https://www.dmr.nd.gov/oilgas/mprindex.asp) | Monthly production per well as PDF | Bakken replication; paid tiers give clean files |
| FracFocus *unchecked* | Frac disclosures with total water volume | Completion-size proxy, join on API number |

## Outside oil and gas (same structure: older neighbours within a radius → newcomer's outcome)

| Dataset | Treatment | Outcome | Notes |
|---|---|---|---|
| **Wind farms**: [USGS USWTDB](https://energy.usgs.gov/uswtdb/data/) + [EIA-923](https://www.eia.gov/electricity/data/eia923/) | Older turbines within r | Capacity factor of a new plant | Implemented in `wind.py`, report in `WIND.md`. Wake losses documented by [Lundquist et al.](https://www.osti.gov/pages/servlets/purl/1484339) |
| Kansas WIMAS groundwater *unchecked* | Older permitted wells within r | Pumping or water-level change | Priority dates give time order |
| Barro Colorado Island ForestGEO plot *unchecked* | Older or larger neighbours within r | Tree growth between censuses | Neighbourhood crowding index; very large n |
| Citi Bike trips and stations *unchecked* | Stations opened earlier within r | Rides at a new station | Cannibalisation |

## GWR code checks (no causal question)

| Dataset | Use |
|---|---|
| Georgia counties (ships with PySAL `mgwr`; [Esri MGWR blog](https://www.esri.com/arcgis-blog/products/arcgis-pro/analytics/discovering-spatial-relationships-with-multiscale-geographically-weighted-regression/)) | Match our kernel slope to `mgwr` numbers |
| King County house sales (Kaggle) *unchecked* | ~21k points, runtime check |

# Double Machine Learning (DML)

Double Machine Learning estimates a causal effect from observational data. It splits the work in two: machine learning models predict the influence of the confounders, and a simple regression then estimates the causal parameter. Two devices, orthogonalization and cross-fitting, keep the errors of the ML models out of the final estimate.

## The problem it solves

Suppose many confounders $X$ drive both a treatment $D$ and an outcome $Y$. A single ML model that predicts $Y$ from $(D, X)$ gives a poor estimate of the treatment effect $\theta$. Regularization (Lasso penalties, tree pruning) shrinks coefficients, and that shrinkage biases $\theta$. DML avoids this: it first removes the influence of $X$ from both $Y$ and $D$, and only then relates the two.

## How it works

Take the partially linear model:

$$Y = \theta D + g(X) + \epsilon, \qquad D = m(X) + \eta$$

$\theta$ is the causal effect to estimate. $g$ and $m$ are unknown functions, called nuisance functions.

1. **Split the data (cross-fitting).** Divide the data into $K$ folds, as in $K$-fold cross-validation. Train the ML models on $K-1$ folds and predict on the held-out fold. Every prediction is then out-of-sample, so overfitting does not leak into the estimate.
2. **Predict the outcome from the confounders.** Train a flexible model (random forest, gradient boosted trees, neural network) to predict $Y$ from $X$ alone, without $D$. Compute the outcome residual $\tilde{Y} = Y - \hat{g}(X)$: the part of the outcome the confounders do not explain.
3. **Predict the treatment from the confounders.** Train a second model to predict $D$ from the same $X$. Compute the treatment residual $\tilde{D} = D - \hat{m}(X)$: the part of the treatment the confounders do not explain, which behaves "as if random".
4. **Regress residual on residual.** Fit the linear regression $\tilde{Y} = \theta \tilde{D} + \epsilon$. The slope is $\hat{\theta}$.

This last step is Neyman-orthogonal: errors in $\hat{g}$ and $\hat{m}$ enter $\hat{\theta}$ only as their product. So $\hat{\theta}$ is root-$N$ consistent and asymptotically normal even when each ML model converges slowly (a rate of $n^{-1/4}$ each is enough). It is asymptotically unbiased, not exactly unbiased: with small samples or poor nuisance fits, some bias remains.

For a **binary** treatment with effects that vary across units, use the interactive model (IRM / AIPW) instead. The partially linear slope is then a variance-weighted average of effects, not the average treatment effect.

## Compared with naive approaches

| Approach | How it handles confounders | Main limitation |
|---|---|---|
| Linear regression | Controls linearly for $X$ next to $D$ | Fails when the relations between $X$, $D$ and $Y$ are non-linear or interact. |
| Single ML model | Predicts $Y$ directly from $(D, X)$ | Regularization shrinks the effect of $D$ or mixes it with correlated confounders. The bias can be severe. |
| Double Machine Learning | Two ML models residualize $Y$ and $D$; a regression relates the residuals | Needs unconfoundedness: every relevant confounder must be observed in $X$. |

## Practical caveats

- **No unobserved confounders.** DML handles complex, non-linear relations among the variables you observe. It cannot repair omitted-variable bias. If an important confounder is missing from the data, the estimate is biased.
- **Overlap (positivity).** Given $X$, every unit must have a real chance of each treatment level. Without overlap, the treatment residuals shrink toward zero and the variance of $\hat{\theta}$ explodes.
- **Libraries.** You rarely write the cross-fitting loop yourself. EconML (`LinearDML`, `CausalForestDML`) and DoubleML do the cross-fitting, the nuisance fits and the confidence intervals.
- **Design choices to settle first.** Is the treatment binary or continuous? Do you need one average effect, or effects that vary across subgroups (CATE)?

# DML for geospatial data

Geospatial analysis uses DML to separate the effect of an environmental, urban or policy intervention from spatial confounders such as elevation, climate, soil type and socioeconomic conditions.

These confounders seldom act linearly. Example: does a conservation policy reduce deforestation? The answer must control for slope, rainfall, distance to roads and land-use history, and these interact. DML lets flexible models, including deep learning on satellite imagery, absorb that background before the treatment effect is measured.

## Use cases

- **Environment and remote sensing.** The effect of protected areas, carbon offset programs or farm subsidies on vegetation indices (NDVI) or forest cover, controlling for topography, microclimate and past land trends.
- **Urban planning and real estate.** The effect of new transit lines, green spaces or zoning changes on property values or urban heat islands, separated from neighborhood demographics and existing infrastructure.
- **Public health and environmental justice.** The health effect of local pollution or heat exposure across census tracts, controlling for hundreds of correlated socioeconomic and built-environment variables.
- **Satellite imagery as confounders.** Raw multi-band imagery (Landsat, Sentinel) or image embeddings feed convolutional networks or vision transformers that serve as the nuisance models $g(X)$ and $m(X)$. This controls for the geographic context the image shows. It does not control for confounders the image cannot see.

## Adjustments for spatial data

Standard DML assumes independent, identically distributed observations. Spatial data breaks that assumption through spatial autocorrelation (Tobler's First Law: near things are more related than distant things). Three adaptations follow.

| Standard assumption | Spatial reality | Adaptation |
|---|---|---|
| Random $K$-fold splits | Nearby pixels or polygons share unmeasured traits. Random splits leak spatial information from training folds into test folds. | **Spatial cross-fitting.** Use spatial blocks, buffered folds or administrative clusters, so test folds are geographically separate from training folds. |
| No spillover (SUTVA) | A treatment in one place often affects its neighbors. A logging ban can push deforestation into adjacent unprotected land. | **Spatial lags.** Add spatially lagged treatment terms ($W \cdot D$) or buffer zones to measure or block spillover. |
| Independent errors | Residuals stay spatially correlated after orthogonalization, so naive standard errors are too small. | **Clustered or Conley standard errors.** Cluster by region (watershed, county) or use Conley spatial HAC errors. |

Adding coordinates or a spatial basis to $X$ also removes unmeasured confounding, but only the part that varies smoothly over space.

## Typical workflow

1. **Feature engineering.** For each spatial unit (grid cell, parcel, polygon), extract raster values (elevation, precipitation, spectral bands) and proximity measures (distance to roads, rivers, urban centers).
2. **Spatial block assignment.** Group observations into contiguous blocks (`spatialsample` in R; Verde or scikit-learn `GroupKFold` in Python). Cross-fit on these blocks to prevent spatial leakage.
3. **Nuisance estimation.** Fit gradient boosted trees (LightGBM, XGBoost) or spatial neural networks to predict both $Y$ and $D$ from coordinates, environmental covariates and spatial lags.
4. **Causal estimation.** Regress $\tilde{Y}$ on $\tilde{D}$ with standard errors clustered on the spatial blocks. To map where an intervention worked best, use `CausalForestDML` in EconML for effects that vary over space.

Before you start, fix three things: the unit of analysis (pixels, polygons or points), the treatment, and the outcome.

# AquaShield AI — Model Training Notes

**Model:** one multiclass Logistic Regression per stage (after June+July, after June–August)
**Predicts:** how wet a monsoon season will turn out for an IMD region: **Low / Medium / High**
**Data:** IMD sub-division rainfall, 1901–2015
**Final model:** `backend/aquashield_flood_model.joblib` (made by `training/train_model.py`)
**Test results:** `backend/evaluation.json`

> **Scope.** Low / Medium / High are rainfall-anomaly bands (how wet the season is versus the region's
> own history). They are **not** validated against recorded flood events.

## 1. What changed from version 1, and why

Version 1 used the four monthly rainfall values (+ region) to predict a label that was itself computed
from the June–September total. A label that is a formula of the inputs can be recovered without any
learning. Checked on this dataset:

| Approach | Accuracy |
|---|---|
| Recompute the label from the four months (no ML) | **100%** |
| Logistic Regression on the season z-score alone | **99.6%** |
| Version 1 setup (months + region one-hot, random split) | 73.6% (reported 77% originally) |

So version 1's ~77% measured how poorly a linear model imitates a formula, not predictive skill. Excluding
the `Jun-Sep` column did not help, because JUN+JUL+AUG+SEP is the same number.

**Fix:** when the season is complete the class is **computed directly** (no model needed). The ML task
is now a genuine prediction problem: **forecast the full-season class from the early months only**,
before the rest of the rain has fallen.

## 2. Dataset

**Source:** India Meteorological Department (IMD), via Kaggle "Rainfall in India"
**File:** `rainfall in india 1901-2015.csv`

* 4,116 rows, 36 subdivisions, 1901–2015, rainfall in mm
* Rows with a missing June–September value were dropped: **4,106** rows used
* No negative or impossible rainfall values

## 3. Label

For each region and year: `z = (JUN+JUL+AUG+SEP − region mean) / region std`.

* `z < 0` → **Low**
* `0 ≤ z < 1` → **Medium**
* `z ≥ 1` → **High**

Over 1901–2015 this gives roughly 52% Low, 32% Medium, 16% High. The thresholds are a design choice
(roughly "below average / above average / well above average"), not a flood definition.

## 4. Early-season outlook (the ML model)

| Stage | Months the model sees | Target |
|---|---|---|
| 1 | June | class of the full Jun–Sep season |
| 2 | June, July | same |
| 3 | June, July, August | same |

**Features:** each known month's rainfall as a z-score against that region's own history for that
month, plus the average of those z-scores. Region-relative features make one model work across all 36
regions without a 36-column one-hot.

**Evaluation (no look-ahead):**
* Temporal split: train 1901–1985, validate 1986–2000, **test 2001–2015** (539 region-years).
* Region means/stds used for features and labels come from the **training years only** during
  evaluation. The deployed model is refit on all years.
* Class weighting (none vs balanced) was chosen on the validation years, not on the test set:
  balanced for stages 1–2, none for stage 3.
* Baselines: always predict the most common class, and a **no-learning rule** that bands the average
  anomaly of the months so far.

## 5. Results (test years 2001–2015)

The test period was drier than history: **62.7% Low, 22.8% Medium, 14.5% High**, so "always Low"
already scores **62.7%**. Accuracy alone is therefore a weak yardstick; macro-F1 and recall on High
(the class that matters most) are reported too.

| Months known | Model accuracy | Model macro-F1 | Model High recall | Rule accuracy | Rule macro-F1 | Rule High recall |
|---|---|---|---|---|---|---|
| Jun | 52.7% | 0.432 | 57.7% | 54.9% | 0.456 | 44.9% |
| Jun–Jul | 67.0% | 0.586 | 70.5% | 67.7% | 0.571 | 41.0% |
| Jun–Aug | 79.2% | 0.723 | 60.3% | 75.1% | 0.653 | 35.9% |

Confusion matrix, Jun–Aug stage (rows = actual, columns = predicted: Low, Medium, High):

```
Low     [304  34   0]
Medium  [ 37  76  10]
High    [  3  28  47]
```

### How to read it
* **June alone has no skill.** It is below the 62.7% always-Low baseline and no better than the rule, so
  the API rejects June-only input rather than pretending to forecast.
* **Jun–Jul:** accuracy is only on par with the simple rule, but the model catches **70.5%** of High
  seasons versus **41.0%** for the rule, at the price of more false alarms.
* **Jun–Aug:** the model beats the rule on every metric (79.2% vs 75.1% accuracy, 0.72 vs 0.65 macro-F1,
  60% vs 36% High recall). It never confuses Low with High in the matrix above (3 High→Low misses,
  0 Low→High), though that is partly because the classes are ordered by rainfall.
* Skill rises as more of the season is observed, as expected: the unseen part of the season shrinks.

## 6. Limitations

* **Labels are rainfall-based, not floods.** Real floods depend on terrain, drainage, soil moisture,
  dams and urbanisation. The model says nothing about specific locations inside a region.
* **One split, small test set.** 539 rows from 15 years, strongly correlated across neighbouring
  regions. No confidence intervals, so small differences (for example Jun–Jul accuracy 67.0% vs 67.7%)
  are not meaningful.
* **Test period is not representative of the whole record** (drier than 1901–2000), which shifts the
  baseline.
* **Data-source mismatch:** trained on IMD gauge-based sub-division totals; the live app feeds it
  Open-Meteo reanalysis rainfall for one point, which can differ from the IMD average for the region.
* The z-score thresholds (0 and 1) are arbitrary.
* Only a linear model was tried. Gradient boosting or extra features (for example ENSO or monsoon-onset
  indices) are untested.

## 7. Next step: real flood labels

The honest way to claim "flood risk" is to test whether these rainfall bands predict **recorded floods**.
A suitable source is the **India Flood Inventory (IFI-Impacts)**, 1967–2023 (Zenodo,
DOI 10.5281/zenodo.4742142): match events to IMD subdivisions, label each region-year by whether a flood
was recorded in June–September, and compare the rainfall bands against that label with the same temporal
split.

## 8. Reproduce

```bash
python training/train_model.py --csv "path/to/rainfall in india 1901-2015.csv"
```

Requires the packages in `backend/requirements.txt` (scikit-learn 1.8.0 pinned so the saved model loads).
Fixed random seed 42; the script prints validation scores and test metrics and rewrites
`backend/aquashield_flood_model.joblib` and `backend/evaluation.json`.

# AquaShield AI — Flood Risk Model: Training Notes

**Model:** Logistic Regression (multiclass)
**Predicts:** Low / Medium / High risk of flooding of a particular area
**Dataset:** IMD rainfall records, 1901–2015
**Final model:** `aquashield_flood_model.joblib`

## 1. Dataset

**Source:** India Meteorological Department (IMD)
**File:** `data/rainfall_india_1901_2015.csv`

* 4,116 rows from 36 Indian subdivisions
* 1901–2015
* Rainfall measured in mm
* 134 missing values
* 4,106 rows remained after removing missing Jun-Sep values
* No negative/impossible rainfall values found

The raw dataset contains rainfall but **no flood-risk label**, so we created one.

### Label Creation

We used June–September (monsoon) rainfall.

For each subdivision:

1. Calculate historical mean Jun-Sep rainfall.
2. Calculate standard deviation.
3. Calculate each year's rainfall z-score.
4. Convert the z-score into a risk category.

| Z-score    | Risk   |
| ---------- | ------ |
| `< 0`      | Low    |
| `0 to < 1` | Medium |
| `>= 1`     | High   |

Class distribution:

**Low 51.9% / Medium 32.4% / High 15.7%**

The label is **region-relative** because rainfall levels differ greatly between regions.

**Important:** These are rainfall-based risk labels, not confirmed historical flood-event labels.

## 2. Features and Target

**Target:** `flood_risk`

Values: `Low`, `Medium`, `High`

**40 features:**

* `JUN`, `JUL`, `AUG`, `SEP`
* 36 one-hot encoded subdivision columns

The four rainfall months were kept separately so the model can learn rainfall patterns, not only the total.

### Excluded Features

`Jun-Sep`, `rain_zscore`, `sub_mean`, and `sub_std` were excluded because they were used to create the target.

Including them would cause **data leakage**.

`YEAR` was also excluded because it was not useful for this model.

## 3. Train/Test Split

Used an **80/20 split**:

* Training: 3,284 rows(80%)
* Testing: 822 rows(20%)

```python
train_test_split(
    X, y,
    test_size=0.2,
    stratify=y,
    random_state=42
)
```

`stratify=y` keeps the class proportions similar in training and testing.

## 4. Feature Scaling

Feature scaling converts features to a similar numerical range so Logistic Regression can learn weights effectively without larger-valued features dominating.

StandardScaler standardizes using the training data’s mean and standard deviation; transform() applies those same values to test data to prevent data leakage.

Logistic Regression is sensitive to feature scale.

Only these columns were standardized:

`JUN`, `JUL`, `AUG`, `SEP`

using `StandardScaler`.

```python
scaler.fit_transform(X_train)
scaler.transform(X_test)
```

`fit_transform()` was used only on training data so the scaler learns its statistics from training data.

`transform()` was then used on test data with the same statistics.

This prevents data leakage.

## 5. Model

Logistic Regression was chosen as a simple, interpretable first model for multiclass classification.

Initial model:

```python
LogisticRegression(
    max_iter=1000,
    random_state=42
)
```

## 6. Evaluation

A model that always predicts Low would achieve **51.9% accuracy** because Low is the majority class.

### v1 — Unweighted Logistic Regression

**Accuracy: 74.6%**

| Class  | Precision | Recall |
| ------ | --------: | -----: |
| Low    |      0.80 |   0.96 |
| Medium |      0.61 |   0.59 |
| High   |      0.86 |   0.38 |

**Problem:** High recall was only **38%**. The model missed many actual High-risk years.

### v2 — `class_weight="balanced"` (an earlier tuning step of this same model)

**Accuracy: 75.8%**

High:

* Precision: **0.65**
* Recall: **0.88**

This greatly improved High recall but caused too many High predictions, reducing precision.

### v3 — Partial Class Weighting — FINAL

We used 50% of the balancing adjustment.

Weights:

```text
Low     = 0.82
Medium  = 1.01
High    = 1.56
```

**Accuracy: 77.3%**

| Class  | Precision | Recall |   F1 |
| ------ | --------: | -----: | ---: |
| Low    |      0.82 |   0.92 | 0.87 |
| Medium |      0.69 |   0.54 | 0.61 |
| High   |      0.75 |   0.75 | 0.75 |

Confusion matrix:

| Actual | Pred Low | Pred Medium | Pred High |
| ------ | -------: | ----------: | --------: |
| Low    |      394 |          33 |         0 |
| Medium |       89 |         144 |        33 |
| High   |        0 |          32 |        97 |

The model never confused **Low directly with High**. Errors occurred between adjacent classes.

## 7. Problems Faced and Fixes

### Problem 1 — Class Imbalance

Only about 16% of examples were High.(less examples of high)

The unweighted model therefore learned the common classes better and had poor High recall.

**Fix:** Class weighting.

`class_weight="balanced"` improved High recall from **38% → 88%**, but overcorrected and reduced High precision to 65%.

**Final fix:** Partial 50% class weighting.
we told the model that it would loose alot of points if it gave a high prediction wrong becuase of which it started staying accurate with all the 3 classes

This produced the best balance:

**77.3% accuracy and 75% High precision/recall.**

### Problem 2 — Fuzzy Medium/High Boundary

The label uses:
z-score:
```text
z < 1.0  → Medium
z >= 1.0 → High
```

Therefore:

```text
z = 0.99 → Medium
z = 1.01 → High
```
0.99 and 1.01 have very less diff but they come under different classes of the z-score. 
can produce different labels for almost identical rainfall.

This makes some Medium/High errors unavoidable because the target itself has a hard boundary.

**Status:** Not fixed; recorded as a known limitation.

## 8. Model Packaging

Final model:

`aquashield_flood_model.joblib`

It contains:

* Trained Logistic Regression model
* Fitted StandardScaler
* Exact 40 feature columns/order
* Rainfall columns
* 36 subdivisions
* Output classes

`predict.py` provides:

```python
predict_flood_risk(
    subdivision,
    jun,
    jul,
    aug,
    sep
)
```

It returns the predicted risk and class probabilities.

## 9. Flask Backend

`backend/app.py` provides a `/predict` endpoint.

The backend:

1. Receives subdivision and rainfall.
2. Builds the required features.
3. Applies the saved scaler.
4. Runs the model.
5. Returns risk and probabilities.

The API was tested locally using `curl`.

## 10. Current Status

### Completed

* IMD dataset obtained and cleaned
* Risk labels created
* Features prepared
* Train/test split
* Scaling
* Logistic Regression training
* Class imbalance analysis
* Final class weighting
* Model evaluation
* Model packaging
* Flask `/predict` API
* Local API testing

* Frontend → backend connection
* Location → IMD subdivision mapping
* Live monsoon rainfall (Jun–Sep monthly totals) fed to the model automatically

### Not Yet Completed

* Backend deployment

## 11. Limitations

* Labels are rainfall-based, not confirmed flood events.
* Training data ends in 2015.
* Live rainfall comes from Open-Meteo (a reanalysis/forecast blend, not rain gauges), not IMD records.
* Only four rainfall features + region are used.
* No elevation, drainage, soil, river-level, or infrastructure data.
* Coverage is limited to 36 IMD subdivisions.
* Medium/High boundary remains a limitation.

## 12. Next Steps

1. Deploy the Flask backend.
2. Later, consider actual historical flood-event labels.
3. Optionally test more advanced models and softer risk boundaries.

## Final Model

```text
Dataset:          IMD rainfall, 1901–2015
Features:         JUN + JUL + AUG + SEP + region
Target:           Low / Medium / High
Algorithm:        Logistic Regression
Class weighting:  Partial (50% blend)
Accuracy:         77.3%
High precision:   75%
High recall:      75%
```

**Current state:** The model is trained, packaged, and integrated with the Flask backend and the frontend (location search → IMD region → monsoon rainfall → risk).

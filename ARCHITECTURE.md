# Crossing Shift architecture

```mermaid
flowchart LR
    S[Public source] --> C[Validated local cache]
    C --> N[Normalized dated observations]
    N --> A[Exploratory analysis]
    N --> M[Chronological forecast evaluation]
    M --> D[Offline artifacts]
    D --> F[FastAPI replay and scenarios]
    F --> W[Interactive web client]
    W --> X[CSV and PDF]
```

Source ingestion must use timeouts, retries, caching and integrity checks. Record dates, units, coverage, original URLs, digests, missing data and exclusions. Raw caches, credentials, environments and large artifacts stay out of Git. Provide runnable EDA with distribution and missingness checks, deterministic out-of-sample scoring and baseline. Training and calibration use earlier observations only. Score on the same dates and label assumptions and revised series. Test invalid input, data invariants, model performance calculations, information cutoff and real API responses. Keep test fixtures out of production.

## Methods and reproducibility

### Data ingestion and provenance (`engine/ingest.py`, `data/source.json`)
- **Source**: BTS Border Crossing Entry Data (`https://data.bts.gov/resource/keg4-3bc2.csv`, `measure='Trucks'`, `2010-01-01 <= date < 2026-01-01`), bounded to six monitored ports across both US land borders:
  - US–Canada: `0708` Alexandria Bay, `0901` Buffalo Niagara Falls, `3801` Detroit, `3802` Port Huron (chosen over Otay Mesa, which had a missing November 2021 BTS observation).
  - US–Mexico: `2304` Laredo, `2402` El Paso.
- **Integrity**: Downloads use a 45s timeout, 3 retries with exponential backoff, atomic temp-file replacement, and schema/coordinate/panel checks (1,152 complete observations, 0 missing cells). Checked-in snapshot `data/source/trucks-bbbbfafb66ce.csv` is verified against `data/source.json` (`sha256: bbbbfafb66ceded64151a4c934049008cbfaf2f73b953f36ed3b1e1abfa02589`).

### Exploratory analysis (`engine/eda.py`)
- Computes panel completeness checks, non-negativity/zero counts, quartiles, IQR, annual totals (`2010`–`2025`), 12-month seasonal averages, and pre-2020 (`2017`–`2019`) vs recent (`2023`–`2025`) shifts.
- Aggregate monthly volume shifted `-2.28%` (`550,208.6` to `537,652.5`), masking large port-level redistributions (`2304` Laredo `+29.83%`, `2402` El Paso `-83.72%`, `3801` Detroit `-12.88%`, `3802` Port Huron `+11.87%`).

### Causal forecasting and conformal intervals (`engine/model.py`, `data/replay.json`)
- **Information cutoff**: Fixed 3-month forecast horizon plus a 3-month conservative publication buffer (`LAG = 6`). For target month `t`, features and training targets only access observations at indices `<= t - 6` alongside deterministic calendar weekday counts (`weekdays(month)`).
- **Model**: Pooled `HistGradientBoostingRegressor` with `loss="quantile"` (`0.05`, `0.50`, `0.95`, `random_state=42`, `categorical_features=[0]`) predicting `log(y[t] / anchor[t])` relative to calendar-adjusted lag-12 anchor `(y[t-12] / weekdays(t-12)) * weekdays(t)`. Refit quarterly on an expanding window starting `2017-01-01` with training cutoff `refit_t - 6`.
- **Calibration & evaluation**: Causal conformalized quantile regression (CQR) over a rolling 36-month out-of-sample window (`<= t - 6`) targets `90%` inclusive interval coverage. Scored against seasonal lag-12 (`y[t-12]`) over `2020-01-01`..`2025-12-01` (`n = 72`): aggregate MAE `33,076.38` vs baseline `35,732.42` (`0.875` coverage), beating the baseline on `"all"` and all six individual ports.

### Allocation simulator and API (`engine/api.py`)
- **Policy**: Apportions monthly handling slots `level` (`100,000`–`900,000`, step `1,000`, default `600,000`) proportional to prior forecasts using exact `Fraction` quotas and Hamilton largest-remainder rounding with ascending port-code tie-breaking (`sum(allocated) == level`). Compares shortfalls `max(0, actual - allocated)` against fixed historical shares from `2016-08-01`..`2019-07-01` (`202,382` vs `2,227,617` at `level=600,000`).
- **Verification commands**:
  - `uv run --locked python -m engine.eda`
  - `uv run --locked python -m engine.model`
  - `uv run --locked pytest -v`
  - `uv run --locked ruff check .` and `uv run --locked ruff format --check .`

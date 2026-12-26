# Crossing Shift · shared contract

Read this and ARCHITECTURE.md first, check Git status. Stay inside this independent project. The backend specialist owns `feat/foundation` and all Python files, dependencies, normalized datasets and analysis. Record completed modules, schema, results, commands and limitations below. The lead alone implements the UI and owns final QA and publication. No PRs or pushes by contributors.

## Question and model

Forecast monthly inbound truck crossings at a set of US land ports, compare and allocate a limited handling budget across them. Use real BTS Border Crossing Entry Data https://data.bts.gov/resource/keg4-3bc2.json or https://data.bts.gov/api/views/keg4-3bc2/rows.csv?accessType=DOWNLOAD, trucks only. At least 6 large ports across both borders. Model monthly volumes with calendar and lagged features, gradient boosting quantiles or another statistically justified model against a seasonal lag-12 baseline. Use a conservative 3-month lag or more for publication. Score several held-out years. Historical revised series. No wait-time claims.
Groups are named individual ports plus an aggregate 'all' group for the monitored ports (default). Horizon is fixed at 3 months. Level is total assumed handling slots per month across all ports. For each month split that budget by prior forecasts and an explicit planning policy, compare with fixed historical-share allocation and observed inbound volume. In each row add ports array with objects {id,label,actual,forecast,allocated,shortfall,fixed_allocated,fixed_shortfall}, full network for that month. Include lat,lon if available. Actual/forecast/lower/upper/baseline in the main row match group. Each row also has allocated, shortfall, fixed_shortfall for group (for all=sum of port gaps). Summary add shortfall and fixed_shortfall as total gaps over selection. Explain rounding and model risk.

## Service contract

Python 3.11 with uv, pyproject.toml (package=false), uv.lock, FastAPI, pytest, Ruff. Module `engine.api:app` lives in engine/api.py. The app runs offline against checked-in public/derived artifacts. No UI or static hosting code. The lead integrates serving and Docker.
- GET /health returns status.
- GET /api/v1/meta returns JSON {groups:[{id:string,label:string}], horizons:[number], default_group:string, default_horizon:number, source:string, source_url:string, methodology:string, limitations:string}.
- GET /api/v1/replay accepts query group (ID), horizon (integer), start and end (inclusive ISO YYYY-MM-DD), level (number), all optional. Defaults use all held-out dates. Reject invalid and empty combinations with 4xx. Return {group,horizon,level,bounds:{start,end},control:{min,max,step,default},rows,summary}. Bounds describe full available dates for group/horizon, independent of filters. Control is level slider limits. Every row has date:ISO, actual, forecast, lower, upper, baseline (finite numbers) plus the domain fields above. Rows chronological, unique. Summary {n,mae,baseline_mae,coverage,...} for selected rows, coverage as fraction within inclusive lower and upper. No strings for numbers. Use consistent units. GET /api/v1/evidence returns JSON with source provenance and evaluation results.
- Validate against real responses and record any contract deviations. Never generate fake production observations.

## Handoffs

### Completed foundation (`feat/foundation`)

- **Modules & artifacts**:
  - `engine/ingest.py`: Bounded BTS Socrata CSV extraction with 45s timeout, 3x exponential backoff retries, atomic writes, SHA-256 + URL receipt verification (`data/source.json`), and full panel validation against `data/source/trucks-bbbbfafb66ce.csv` (`sha256: bbbbfafb66ceded64151a4c934049008cbfaf2f73b953f36ed3b1e1abfa02589`, 1,152 rows = 6 ports x 192 months `2010-01-01`..`2025-12-01`, 0 missing cells). Port Huron (`3802`) is included instead of Otay Mesa to avoid the missing November 2021 BTS observation.
  - `engine/eda.py`: Runnable EDA diagnostics (`check_panel`, `describe`, `run_eda`) covering completeness, missingness, zeros, negatives, quartiles, annual totals, calendar-month seasonality, and pre-2020 (`2017-2019`) vs recent (`2023-2025`) corridor shifts (e.g. Laredo `+29.83%`, El Paso `-83.72%`, Detroit `-12.88%`, Port Huron `+11.87%`, aggregate `-2.28%`).
  - `engine/model.py`: Strictly causal walk-forward forecasting (`LAG=6` = 3-month horizon + 3-month conservative publication lag) using pooled `HistGradientBoostingRegressor(loss="quantile")` at `0.05/0.50/0.95` on log seasonal daily-rate ratios with quarterly expanding refits (`WARMUP_START=2017-01-01`) and rolling 36-month conformalized quantile calibration (`CONFORMAL_LEVEL=0.90`). Emits `data/replay.json`.
  - `engine/api.py`: Offline FastAPI app (`engine.api:app`) serving `/health`, `/api/v1/meta`, `/api/v1/replay`, and `/api/v1/evidence` against `data/replay.json`. Rejects invalid/empty `group`, `horizon`, `start`/`end` ISO dates, and `level` queries with HTTP `422`.
  - `tests/`: Unit, leakage/information-cutoff, and FastAPI integration tests (`tests/test_ingest.py`, `tests/test_eda.py`, `tests/test_model.py`, `tests/test_api.py`).

- **Verified backtest & allocation results (`2020-01-01`..`2025-12-01`, `n=72`)**:
  - `all`: MAE `33,076.38` vs seasonal lag-12 baseline `35,732.42`, coverage `0.875`.
  - Per-port MAE vs lag-12 baseline: `0708` Alexandria Bay `992.7` vs `1,019.0` (cov `0.819`), `0901` Buffalo Niagara Falls `3,738.1` vs `4,139.4` (cov `0.889`), `2304` Laredo `12,149.1` vs `14,794.8` (cov `0.903`), `2402` El Paso `11,006.1` vs `11,330.0` (cov `0.875`), `3801` Detroit `13,669.9` vs `14,663.6` (cov `0.847`), `3802` Port Huron `8,084.8` vs `9,018.0` (cov `0.806`).
  - Default scenario (`level=600,000` slots/month, `control={min:100000, max:900000, step:1000, default:600000}`): forecast-share `shortfall=202,382` vs fixed Aug 2016–Jul 2019 share `fixed_shortfall=2,227,617` (`90.9%` reduction).

- **Commands**:
  - Validate pinned BTS snapshot: `uv run --locked python -m engine.ingest`
  - Run EDA summary: `uv run --locked python -m engine.eda`
  - Rebuild `data/replay.json`: `uv run --locked python -m engine.model`
  - Run API locally: `uv run --locked uvicorn engine.api:app --port 8000`
  - Verify tests & lint: `uv run --locked pytest -v`, `uv run --locked ruff check .`, `uv run --locked ruff format --check .`

- **Rounding, risk, and contract notes**:
  - Monthly allocations use exact rational quotas (`fractions.Fraction`) and largest-remainder (Hamilton) integer rounding with deterministic ascending port-code tie-breaking so `sum(allocated) == level`.
  - No contract deviations on `/health`, `/api/v1/meta`, `/api/v1/replay`, or `/api/v1/evidence`. `ports` entries also include `border` alongside `id`, `label`, `lat`, `lon`, `actual`, `forecast`, `allocated`, `shortfall`, `fixed_allocated`, `fixed_shortfall`.
  - Historical revised BTS series only; assumed slots are hypothetical budget units, not queues or wait times; conformal bands do not guarantee coverage during sudden regime shifts (e.g., 2020 COVID shock where aggregate coverage fell to `0.417`).

## Web application

The lead implemented the React and TypeScript client in `web/src`. The scenario controls query the service with the selected assumptions. The record explorer, case view, charts and exports share a single response. `serve.py` mounts compiled assets after the API routes. Run `npm --prefix web run build` and `npm --prefix web test` to exercise the production bundle.

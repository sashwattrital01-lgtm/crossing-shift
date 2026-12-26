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

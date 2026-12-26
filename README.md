# Crossing Shift

[![Verify](https://github.com/sashwattrital01-lgtm/crossing-shift/actions/workflows/ci.yml/badge.svg)](https://github.com/sashwattrital01-lgtm/crossing-shift/actions/workflows/ci.yml)

How can a network have enough capacity and still leave trucks uncovered? Crossing Shift lets a planner divide a monthly pool of handling slots across six US land ports. It compares a forecast-based allocation with a fixed split learned from earlier traffic.

![Crossing Shift interactive dashboard](docs/overview.png)

[Mobile view](docs/mobile.png) · [Architecture and reproduction notes](ARCHITECTURE.md) · [Data and API contract](CONTEXT.md)

## What the backtest shows

In March 2025, the six ports recorded **580,719** inbound truck crossings. A network budget of 600,000 slots still left **19,356** crossings above their local allocation. Fixed shares left 82,395 above allocation. These are hypothetical gaps. The data do not measure staffing, wait times or actual queues.

Across the 72 months from January 2020 through December 2025, network mean absolute error was 33,076 crossings, compared with 35,732 for the same month a year earlier. The nominal 90% interval covered 87.5% of outcomes. With 600,000 slots each month, cumulative uncovered demand was 202,382 under forecast shares and 2,227,617 under fixed shares. The size of the difference depends on the fixed allocation period and the chosen budget.

## Try a decision

Open **Allocation** and leave the network at 600,000 slots. Use the map or **Port table** to select Laredo. Compare the gap with the fixed split, change the monthly budget, then select the same port again to see the entire network. A port filter changes the view while the budget still applies to all six ports.

Use the date picker or its two sliders to narrow the evaluation window. Hover a chart or focus it and use the arrow keys. Press Enter on the history chart to select a record. **Export** downloads the current selection as CSV or a one-page PDF with assumptions and model results. **Method** compares errors on the same observations.

## Run locally

The checked-in snapshot supports offline analysis after installation. Use Python 3.11, uv, Node.js 24 and npm. On Windows, `./run.ps1` installs the locked dependencies, builds the client and starts the server. The equivalent commands work across platforms.

```sh
git clone https://github.com/sashwattrital01-lgtm/crossing-shift.git
cd crossing-shift
uv sync --locked --python 3.11
npm --prefix web ci
npm --prefix web run build
uv run --locked uvicorn serve:app --host 127.0.0.1 --port 8000
```

Open [the dashboard](http://127.0.0.1:8000) or [interactive API documentation](http://127.0.0.1:8000/docs). Request [an example scenario](http://127.0.0.1:8000/api/v1/replay?group=all&level=600000) or inspect [evaluation metadata](http://127.0.0.1:8000/api/v1/evidence).

### Docker

```sh
docker build -t crossing-shift .
docker run --rm -p 127.0.0.1:8000:8000 crossing-shift
```

The image bundles the compiled client, service and snapshot for one origin. It runs as a non-root user. The health endpoint is `/health`.

## Data and methods

[BTS Border Crossing Entry Data](https://data.bts.gov/Research-and-Statistics/Border-Crossing-Entry-Data/keg4-3bc2) supplies 1,152 monthly observations from January 2010 through December 2025. The panel covers trucks entering the United States at Alexandria Bay, Buffalo Niagara Falls, Detroit, Port Huron, El Paso and Laredo. This is a selected panel, with no outbound data. The map uses [US Atlas](https://github.com/topojson/us-atlas) state geometry from the US Census Bureau. See the [map license](web/public/us-atlas-license.txt).

For target month $t$, a three-month forecast horizon and a three-month publication buffer put the last eligible observation at $t-6$. The anchor is $a_t=y_{t-12} w_t/w_{t-12}$, where $w$ counts weekdays. Quantile gradient boosting fits $\log(y_t/a_t)$ at the 5th, 50th and 95th percentiles. Quarterly refits and a trailing 36-month calibration window use only eligible data. The reporting delay is an assumption. Later revisions of the source series can still affect the replay.

For budget $B$ and forecast $f_i$, each port receives a quota $B f_i / \sum_j f_j$. Hamilton rounding assigns leftover slots by largest fractional remainder. Monthly unmet demand is $\sum_i \max(0,y_i-b_i)$ for integer allocations $b_i$. The fixed policy uses shares from August 2016 through July 2019.

## Architecture

```mermaid
flowchart LR
    A["BTS border entries"] --> B["Retry, cache and validate"]
    B --> C["Dated observations"]
    C --> D["EDA and quality checks"]
    C --> E["Forecast and baseline"]
    E --> F["Out-of-sample records"]
    F --> G["FastAPI scenarios"]
    G --> H["React and TypeScript"]
    H --> I["CSV and PDF"]
```

### Reproduce the analysis

Run from the repository root after installation. Rebuilding can fetch historical files and replace derived outputs. A changed upstream snapshot can produce different results. Use a separate checkout to preserve the published analysis.

```sh
uv run --locked python -m engine.ingest
uv run --locked python -m engine.eda
uv run --locked python -m engine.model
# To request the upstream panel again, add --refresh to engine.ingest.
```

### Verify the build

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
cd web
npm ci
npm run build
npx playwright install chromium
npm test
```

Playwright launches the real service on a temporary local port. To refresh the screenshots, run the final command with `CAPTURE=1` in the environment. For a hosted demo, deploy the container on port 8000 and check both the dashboard and the health endpoint before adding the public demo link here. This repository provides a local demo.

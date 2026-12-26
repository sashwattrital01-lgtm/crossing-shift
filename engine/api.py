"""Offline FastAPI replay and scenario allocation service for Crossing Shift."""

import json
from datetime import date
from fractions import Fraction
from functools import lru_cache
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query

from engine.ingest import DATA, PORTS
from engine.model import metrics

CONTROL = {"min": 100_000, "max": 900_000, "step": 1_000, "default": 600_000}
METHODOLOGY = (
    "Three-month forecast horizon with a further three-month conservative publication "
    "buffer (6-month total information lag). Pooled HistGradientBoostingRegressor quantile "
    "models (0.05/0.50/0.95) predict log seasonal daily-rate ratios from calendar and "
    "lagged features, paired with causal rolling 36-month conformal interval calibration. "
    "Monthly slot budgets are apportioned across ports using largest-remainder (Hamilton) "
    "integer rounding with deterministic port-code tie-breaking so port allocations sum "
    "exactly to the selected level; fixed shares use August 2016-July 2019 totals."
)
LIMITATIONS = (
    "Historical revised BTS Border Crossing Entry Data for six monitored truck ports "
    "only. Assumed handling slots are hypothetical budget units; shortfalls measure "
    "unmatched monthly crossings rather than observed capacity, queues, or wait times. "
    "Prediction intervals carry no guaranteed coverage during abrupt structural shifts "
    "(e.g., 2020 pandemic disruption and post-2020 corridor shifts at El Paso, Detroit, "
    "and Port Huron)."
)
ISO_DATE = Annotated[str, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]

app = FastAPI(title="Crossing Shift")


@lru_cache(maxsize=1)
def get_artifact() -> dict:
    """Load the checked-in offline replay artifact from disk."""
    path = DATA / "replay.json"
    if not path.exists():
        raise RuntimeError("Missing data/replay.json; run python -m engine.model first")
    return json.loads(path.read_bytes())


@app.get("/health")
def health() -> dict:
    """Return service health status."""
    return {"status": "ok"}


@app.get("/api/v1/meta")
def meta() -> dict:
    """Return available groups, horizons, source provenance, and method notes."""
    ports = get_artifact()["ports"]
    return {
        "groups": [{"id": "all", "label": "All monitored ports"}]
        + [{"id": port, "label": ports[port]["label"]} for port in PORTS],
        "horizons": [3],
        "default_group": "all",
        "default_horizon": 3,
        "source": "BTS Border Crossing Entry Data",
        "source_url": "https://data.bts.gov/d/keg4-3bc2",
        "methodology": METHODOLOGY,
        "limitations": LIMITATIONS,
    }


def allocate(level: int, weights: dict[str, int | float]) -> dict[str, int]:
    """Apportion integer slots across ports via largest-remainder rounding."""
    total = sum(weights.values())
    if total <= 0:
        effective = {port: 1 for port in weights}
        total = len(effective)
    else:
        effective = weights
    quotas = {
        port: Fraction(level * weight, total) for port, weight in effective.items()
    }
    seats = {port: int(quota) for port, quota in quotas.items()}
    order = sorted(effective, key=lambda port: (seats[port] - quotas[port], port))
    for port in order[: level - sum(seats.values())]:
        seats[port] += 1
    return seats


def scenario(
    month: str,
    groups: dict[str, dict],
    group: str,
    level: int,
    fixed: dict[str, int],
    ports: dict[str, dict],
) -> dict:
    """Build one monthly replay row with full-network and group-level allocations."""
    allocation = allocate(level, {port: groups[port]["forecast"] for port in PORTS})
    network = [
        {
            **ports[port],
            "actual": groups[port]["actual"],
            "forecast": groups[port]["forecast"],
            "allocated": allocation[port],
            "shortfall": max(0, groups[port]["actual"] - allocation[port]),
            "fixed_allocated": fixed[port],
            "fixed_shortfall": max(0, groups[port]["actual"] - fixed[port]),
        }
        for port in PORTS
    ]
    selected = (
        network
        if group == "all"
        else [next(row for row in network if row["id"] == group)]
    )
    return {
        "date": month,
        **groups[group],
        **{
            key: sum(row[key] for row in selected)
            for key in ("allocated", "shortfall", "fixed_shortfall")
        },
        "ports": network,
    }


@app.get("/api/v1/replay")
def replay(
    group: str = "all",
    horizon: int = 3,
    start: ISO_DATE | None = None,
    end: ISO_DATE | None = None,
    level: Annotated[int, Query(ge=CONTROL["min"], le=CONTROL["max"])] = CONTROL[
        "default"
    ],
) -> dict:
    """Replay out-of-sample forecasts and budget allocations over selected dates."""
    if group not in (*PORTS, "all") or horizon != 3:
        raise HTTPException(422, "Unsupported group or horizon")
    artifact = get_artifact()
    months = artifact["months"]
    ports = artifact["ports"]
    bounds = {"start": min(months), "end": max(months)}
    start_date = start or bounds["start"]
    end_date = end or bounds["end"]
    try:
        parsed_start = date.fromisoformat(start_date)
        parsed_end = date.fromisoformat(end_date)
    except ValueError as exc:
        raise HTTPException(422, "Invalid calendar date") from exc
    if parsed_start > parsed_end:
        raise HTTPException(422, "Start date must not exceed end date")
    fixed = allocate(level, artifact["fixed_weights"])
    rows = [
        scenario(month, groups, group, level, fixed, ports)
        for month, groups in months.items()
        if start_date <= month <= end_date
    ]
    if not rows:
        raise HTTPException(422, "No replay dates selected")
    summary = {
        **metrics(rows),
        **{
            key: sum(row[key] for row in rows)
            for key in ("shortfall", "fixed_shortfall")
        },
    }
    return {
        "group": group,
        "horizon": horizon,
        "level": level,
        "bounds": bounds,
        "control": CONTROL,
        "rows": rows,
        "summary": summary,
    }


@app.get("/api/v1/evidence")
def evidence() -> dict:
    """Return data provenance, EDA diagnostics, backtest scores, and default scenario."""
    artifact = get_artifact()
    return {
        **artifact["evidence"],
        "default_scenario": replay()["summary"],
        "methodology": METHODOLOGY,
        "limitations": LIMITATIONS,
    }

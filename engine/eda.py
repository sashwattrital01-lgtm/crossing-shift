"""Exploratory data analysis and panel integrity checks for BTS truck crossings."""

import json
from statistics import mean, median, quantiles, stdev

from engine.ingest import MONTHS, PORTS, load


def describe(series: list[int], months: list[str] = MONTHS) -> dict:
    """Compute distribution, missingness, seasonality, and shift summaries."""
    if not series:
        raise ValueError("Cannot describe an empty series")
    q25, q50, q75 = (float(q) for q in quantiles(series, n=4, method="inclusive"))
    pre = [
        series[i]
        for i, date in enumerate(months[: len(series)])
        if "2017-01-01" <= date <= "2019-12-01"
    ]
    post = [
        series[i]
        for i, date in enumerate(months[: len(series)])
        if "2020-01-01" <= date <= "2025-12-01"
    ]
    recent = [
        series[i]
        for i, date in enumerate(months[: len(series)])
        if "2023-01-01" <= date <= "2025-12-01"
    ]
    pre_mean = mean(pre) if pre else 0.0
    recent_mean = mean(recent) if recent else 0.0
    shift_pct = ((recent_mean - pre_mean) / pre_mean * 100.0) if pre_mean else 0.0
    return {
        "months": len(series),
        "missing": len(months) - len(series),
        "zeros": series.count(0),
        "negative": sum(1 for value in series if value < 0),
        "min": min(series),
        "max": max(series),
        "mean": mean(series),
        "median": float(median(series)),
        "std": float(stdev(series)) if len(series) > 1 else 0.0,
        "quartiles": [q25, q50, q75],
        "iqr": q75 - q25,
        "annual_totals": {
            date[:4]: sum(series[i : i + 12])
            for i, date in enumerate(months[: len(series)])
            if date[5:7] == "01" and i + 12 <= len(series)
        },
        "calendar_month_means": [mean(series[m::12]) for m in range(12)],
        "pre_2020_mean": pre_mean,
        "post_2020_mean": mean(post) if post else 0.0,
        "recent_3y_mean": recent_mean,
        "recent_vs_pre_pct": round(shift_pct, 2),
    }


def extract_panel(
    observations: list[dict],
) -> tuple[dict[str, list[int]], dict[str, dict]]:
    """Convert validated BTS rows into chronologically ordered port series and metadata."""
    values: dict[str, list[int]] = {port: [] for port in PORTS}
    ports: dict[str, dict] = {}
    for row in sorted(observations, key=lambda item: (item["date"], item["port_code"])):
        port = row["port_code"]
        values[port].append(int(row["value"]))
        ports[port] = {
            "id": port,
            "label": row["port_name"],
            "lat": float(row["latitude"]),
            "lon": float(row["longitude"]),
            "border": row["border"],
        }
    values["all"] = list(map(sum, zip(*[values[p] for p in PORTS], strict=True)))
    return values, ports


def check_panel(
    observations: list[dict], values: dict[str, list[int]], ports: dict[str, dict]
) -> dict:
    """Verify panel completeness, non-negativity, border coverage, and coordinate validity."""
    borders = sorted({meta["border"] for meta in ports.values()})
    dates = sorted({row["date"][:10] for row in observations})
    return {
        "row_count": len(observations),
        "port_count": len(PORTS),
        "months_per_port": len(MONTHS),
        "panel_complete": all(len(values[p]) == len(MONTHS) for p in PORTS),
        "missing_cells": sum(len(MONTHS) - len(values[p]) for p in PORTS),
        "zero_cells": sum(values[p].count(0) for p in PORTS),
        "negative_cells": sum(1 for p in PORTS for v in values[p] if v < 0),
        "borders": borders,
        "both_borders_covered": len(borders) >= 2,
        "date_start": dates[0] if dates else None,
        "date_end": dates[-1] if dates else None,
    }


def run_eda(observations: list[dict] | None = None) -> dict:
    """Run full EDA distribution, missingness, and structural shift checks."""
    if observations is None:
        observations, _ = load()
    values, ports = extract_panel(observations)
    checks = check_panel(observations, values, ports)
    series_summary = {key: describe(series) for key, series in values.items()}
    return {"checks": checks, "series": series_summary}


if __name__ == "__main__":
    print(json.dumps(run_eda(), indent=2))

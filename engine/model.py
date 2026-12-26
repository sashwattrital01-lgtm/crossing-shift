"""Build the pinned historical replay using causal quantile gradient boosting."""

import calendar
import json
import math
from collections.abc import Sequence
from statistics import mean

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from engine.eda import check_panel, describe, extract_panel
from engine.ingest import DATA, MONTHS, PORTS, atomic, load

FIRST_TEST = MONTHS.index("2020-01-01")
WARMUP_START = MONTHS.index("2017-01-01")
LAG = 6  # 3-month forecast horizon + 3-month conservative publication lag.
REFIT_STEP = 3  # Quarterly expanding-window refit using observations <= refit_t - LAG.
CONFORMAL_WINDOW = 36
CONFORMAL_LEVEL = 0.90
QUANTILES = (0.05, 0.50, 0.95)


def weekdays(month: str) -> int:
    """Return deterministic Monday-Friday count for a YYYY-MM-DD month string."""
    year, number, _ = map(int, month.split("-"))
    return sum(
        day != 0
        for week in calendar.Calendar().monthdayscalendar(year, number)
        for day in week[:5]
    )


DAYS = [weekdays(month) for month in MONTHS]
MONTH_NUM = [int(month.split("-")[1]) for month in MONTHS]


def seasonal_anchor(series: Sequence[int], t: int, days: Sequence[int] = DAYS) -> float:
    """Calendar-adjusted lag-12 volume anchor, strictly using t-12 observation."""
    return max(1.0, (series[t - 12] / days[t - 12]) * days[t])


def build_features(
    port_index: int,
    series: Sequence[int],
    t: int,
    days: Sequence[int] = DAYS,
    month_nums: Sequence[int] = MONTH_NUM,
) -> list[float]:
    """Build strictly causal calendar and lagged features using only indices <= t - LAG."""
    month = month_nums[t]
    r6 = series[t - 6] / days[t - 6]
    r7 = series[t - 7] / days[t - 7]
    r8 = series[t - 8] / days[t - 8]
    r9 = series[t - 9] / days[t - 9]
    r12 = series[t - 12] / days[t - 12]
    r18 = series[t - 18] / days[t - 18]
    r19 = series[t - 19] / days[t - 19]
    r20 = series[t - 20] / days[t - 20]
    r24 = series[t - 24] / days[t - 24]
    mean3 = (r6 + r7 + r8) / 3.0
    mean3_prev = (r18 + r19 + r20) / 3.0
    mean6 = sum(series[t - k] / days[t - k] for k in range(6, 12)) / 6.0
    mean6_prev = sum(series[t - k] / days[t - k] for k in range(18, 24)) / 6.0
    mean12 = sum(series[t - k] / days[t - k] for k in range(6, 18)) / 12.0
    return [
        float(port_index),
        float(month),
        math.sin(2.0 * math.pi * month / 12.0),
        math.cos(2.0 * math.pi * month / 12.0),
        float(days[t]),
        days[t] / days[t - 12],
        math.log(max(r6, 1.0) / max(r18, 1.0)),
        math.log(max(r7, 1.0) / max(r19, 1.0)),
        math.log(max(r8, 1.0) / max(r20, 1.0)),
        math.log(max(mean3, 1.0) / max(mean3_prev, 1.0)),
        math.log(max(mean6, 1.0) / max(mean6_prev, 1.0)),
        math.log(max(r12, 1.0) / max(r24, 1.0)),
        math.log(max(r6, 1.0) / max(mean12, 1.0)),
        math.log(max(r12, 1.0) / max(mean12, 1.0)),
        math.log(max(r6, 1.0)),
        math.log(max(r12, 1.0)),
        math.log(max(r9, 1.0) / max(mean12, 1.0)),
    ]


def fit_quantile_ensemble(
    X_train: np.ndarray, y_train: np.ndarray
) -> dict[float, HistGradientBoostingRegressor]:
    """Fit deterministic pooled HistGradientBoostingRegressor quantile models."""
    params = {
        "max_iter": 100,
        "max_depth": 3,
        "learning_rate": 0.05,
        "min_samples_leaf": 15,
        "l2_regularization": 2.0,
        "categorical_features": [0],
        "random_state": 42,
    }
    return {
        q: HistGradientBoostingRegressor(loss="quantile", quantile=q, **params).fit(
            X_train, y_train
        )
        for q in QUANTILES
    }


def conformal_margin(
    actuals: Sequence[int],
    lows: dict[int, int],
    highs: dict[int, int],
    start_idx: int,
    cutoff_idx: int,
    level: float = CONFORMAL_LEVEL,
) -> int:
    """Compute finite-sample conformal margin from causal out-of-sample errors."""
    scores = sorted(
        max(lows[i] - actuals[i], actuals[i] - highs[i])
        for i in range(start_idx, cutoff_idx + 1)
    )
    if not scores:
        return 0
    rank = min(len(scores) - 1, math.ceil(level * (len(scores) + 1)) - 1)
    return max(0, int(scores[rank]))


def metrics(rows: list[dict]) -> dict:
    """Compute count, MAE, baseline MAE, and inclusive interval coverage."""
    return {
        "n": len(rows),
        "mae": mean(abs(r["forecast"] - r["actual"]) for r in rows),
        "baseline_mae": mean(abs(r["baseline"] - r["actual"]) for r in rows),
        "coverage": mean(int(r["lower"] <= r["actual"] <= r["upper"]) for r in rows),
    }


def generate_forecasts(values: dict[str, list[int]]) -> tuple[dict, dict, dict]:
    """Run strictly causal walk-forward quantile predictions and conformal intervals."""
    raw_med: dict[str, dict[int, int]] = {port: {} for port in PORTS}
    raw_lo: dict[str, dict[int, int]] = {port: {} for port in PORTS}
    raw_hi: dict[str, dict[int, int]] = {port: {} for port in PORTS}

    for refit_t in range(WARMUP_START, len(MONTHS), REFIT_STEP):
        cutoff = refit_t - LAG
        X_rows, y_rows = [], []
        for p_idx, port in enumerate(PORTS):
            series = values[port]
            for i in range(24, cutoff + 1):
                X_rows.append(build_features(p_idx, series, i))
                y_rows.append(
                    math.log(max(1.0, series[i]) / seasonal_anchor(series, i))
                )
        models = fit_quantile_ensemble(np.array(X_rows), np.array(y_rows))
        for t in range(refit_t, min(refit_t + REFIT_STEP, len(MONTHS))):
            X_test = np.array(
                [
                    build_features(p_idx, values[port], t)
                    for p_idx, port in enumerate(PORTS)
                ]
            )
            pred_q = {q: models[q].predict(X_test) for q in QUANTILES}
            for p_idx, port in enumerate(PORTS):
                anchor = seasonal_anchor(values[port], t)
                fc = max(0, round(anchor * math.exp(float(pred_q[0.50][p_idx]))))
                lo = max(0, round(anchor * math.exp(float(pred_q[0.05][p_idx]))))
                hi = max(0, round(anchor * math.exp(float(pred_q[0.95][p_idx]))))
                raw_med[port][t] = fc
                raw_lo[port][t] = min(lo, fc)
                raw_hi[port][t] = max(hi, fc)

    raw_med["all"] = {
        t: sum(raw_med[port][t] for port in PORTS)
        for t in range(WARMUP_START, len(MONTHS))
    }
    raw_lo["all"] = {
        t: sum(raw_lo[port][t] for port in PORTS)
        for t in range(WARMUP_START, len(MONTHS))
    }
    raw_hi["all"] = {
        t: sum(raw_hi[port][t] for port in PORTS)
        for t in range(WARMUP_START, len(MONTHS))
    }

    cal_lo: dict[str, dict[int, int]] = {group: {} for group in values}
    cal_hi: dict[str, dict[int, int]] = {group: {} for group in values}
    for t in range(FIRST_TEST, len(MONTHS)):
        cutoff = t - LAG
        start_idx = max(WARMUP_START, cutoff - (CONFORMAL_WINDOW - 1))
        for group, series in values.items():
            margin = conformal_margin(
                series, raw_lo[group], raw_hi[group], start_idx, cutoff
            )
            cal_lo[group][t] = max(0, min(raw_med[group][t], raw_lo[group][t] - margin))
            cal_hi[group][t] = max(raw_med[group][t], raw_hi[group][t] + margin)

    return raw_med, cal_lo, cal_hi


def build() -> dict:
    """Build the complete offline replay and evidence artifact from pinned BTS data."""
    observations, receipt = load()
    values, ports = extract_panel(observations)
    eda_checks = check_panel(observations, values, ports)
    forecasts, cal_lo, cal_hi = generate_forecasts(values)

    months = {}
    for t in range(FIRST_TEST, len(MONTHS)):
        groups = {}
        for group, series in values.items():
            groups[group] = {
                "actual": series[t],
                "forecast": forecasts[group][t],
                "lower": cal_lo[group][t],
                "upper": cal_hi[group][t],
                "baseline": series[t - 12],
            }
        months[MONTHS[t]] = groups

    scores = {}
    for group in values:
        scores[group] = {
            "overall": metrics([g[group] for g in months.values()]),
            "years": {
                str(year): metrics(
                    [
                        g[group]
                        for date, g in months.items()
                        if date.startswith(str(year))
                    ]
                )
                for year in range(2020, 2026)
            },
        }

    cutoff = FIRST_TEST - LAG
    weights = {port: sum(values[port][cutoff - 35 : cutoff + 1]) for port in PORTS}
    return {
        "ports": ports,
        "fixed_weights": weights,
        "months": months,
        "evidence": {
            "source": receipt,
            "model_spec": {
                "family": "Pooled HistGradientBoostingRegressor (quantile loss 0.05/0.50/0.95) on log seasonal rate ratios + conformalized quantile calibration",
                "horizon_months": 3,
                "publication_lag_months": 3,
                "total_information_lag_months": LAG,
                "refit_cadence_months": REFIT_STEP,
                "conformal_window_months": CONFORMAL_WINDOW,
                "conformal_target_coverage": CONFORMAL_LEVEL,
                "held_out_start": MONTHS[FIRST_TEST],
                "held_out_end": MONTHS[-1],
                "fixed_share_window": f"{MONTHS[cutoff - 35]} to {MONTHS[cutoff]}",
            },
            "eda_checks": eda_checks,
            "eda": {group: describe(series) for group, series in values.items()},
            "evaluation": scores,
        },
    }


if __name__ == "__main__":
    artifact = build()
    atomic(
        DATA / "replay.json",
        json.dumps(artifact, separators=(",", ":"), allow_nan=False).encode(),
    )
    print(json.dumps(artifact["evidence"]["evaluation"]["all"], indent=2))

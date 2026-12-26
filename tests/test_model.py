"""Unit and leakage tests for forecasting, conformal intervals, and metrics."""

import json
import math

import numpy as np

from engine.eda import extract_panel
from engine.ingest import DATA, MONTHS, PORTS, load
from engine.model import (
    CONFORMAL_WINDOW,
    FIRST_TEST,
    LAG,
    QUANTILES,
    WARMUP_START,
    build_features,
    conformal_margin,
    fit_quantile_ensemble,
    metrics,
    seasonal_anchor,
    weekdays,
)


def test_weekdays_deterministic():
    assert weekdays("2020-01-01") == 23
    assert weekdays("2020-02-01") == 20
    assert weekdays("2024-02-01") == 21


def test_metrics_computation():
    rows = [
        {"actual": 100, "forecast": 110, "baseline": 80, "lower": 95, "upper": 115},
        {"actual": 200, "forecast": 190, "baseline": 220, "lower": 195, "upper": 210},
    ]
    result = metrics(rows)
    assert result["n"] == 2
    assert result["mae"] == 10.0
    assert result["baseline_mae"] == 20.0
    assert result["coverage"] == 1.0


def test_strict_information_cutoff_no_future_leakage():
    """Mutating any observation after t - LAG must leave t's forecast unchanged."""
    observations, _ = load()
    values, _ = extract_panel(observations)
    target_t = FIRST_TEST  # 2020-01-01
    cutoff = target_t - LAG  # 2019-07-01

    mutated = {p: list(s) for p, s in values.items()}
    for p in PORTS:
        for i in range(cutoff + 1, len(MONTHS)):
            mutated[p][i] = 9_999_999 if i % 2 == 0 else 1

    # 1. Feature and anchor invariance at target_t
    for p_idx, port in enumerate(PORTS):
        assert seasonal_anchor(values[port], target_t) == seasonal_anchor(
            mutated[port], target_t
        )
        assert build_features(p_idx, values[port], target_t) == build_features(
            p_idx, mutated[port], target_t
        )

    # 2. Training and prediction invariance at target_t
    def predict_at_cutoff(
        panel: dict[str, list[int]],
    ) -> dict[str, tuple[int, int, int]]:
        X_tr, y_tr = [], []
        for p_idx, port in enumerate(PORTS):
            s = panel[port]
            for i in range(24, cutoff + 1):
                X_tr.append(build_features(p_idx, s, i))
                y_tr.append(math.log(max(1.0, s[i]) / seasonal_anchor(s, i)))
        models = fit_quantile_ensemble(np.array(X_tr), np.array(y_tr))
        X_te = np.array(
            [
                build_features(p_idx, panel[port], target_t)
                for p_idx, port in enumerate(PORTS)
            ]
        )
        preds = {q: models[q].predict(X_te) for q in QUANTILES}
        out = {}
        for p_idx, port in enumerate(PORTS):
            anc = seasonal_anchor(panel[port], target_t)
            fc = max(0, round(anc * math.exp(float(preds[0.50][p_idx]))))
            lo = max(0, round(anc * math.exp(float(preds[0.05][p_idx]))))
            hi = max(0, round(anc * math.exp(float(preds[0.95][p_idx]))))
            out[port] = (lo, fc, hi)
        return out

    assert predict_at_cutoff(values) == predict_at_cutoff(mutated)


def test_conformal_margin_ordering():
    actuals = [100, 120, 90, 150, 110]
    lows = {i: 95 for i in range(5)}
    highs = {i: 115 for i in range(5)}
    margin = conformal_margin(actuals, lows, highs, 0, 4, level=0.90)
    assert margin >= 5
    assert WARMUP_START < FIRST_TEST
    assert CONFORMAL_WINDOW == 36


def test_pinned_replay_artifact_invariants():
    artifact = json.loads((DATA / "replay.json").read_bytes())
    months = artifact["months"]
    assert list(months) == MONTHS[FIRST_TEST:]
    assert len(months) == 72

    for groups in months.values():
        assert set(groups) == {*PORTS, "all"}
        for row in groups.values():
            assert 0 <= row["lower"] <= row["forecast"] <= row["upper"]
            assert row["actual"] >= 0
            assert row["baseline"] >= 0
        assert groups["all"]["actual"] == sum(groups[p]["actual"] for p in PORTS)
        assert groups["all"]["forecast"] == sum(groups[p]["forecast"] for p in PORTS)
        assert groups["all"]["baseline"] == sum(groups[p]["baseline"] for p in PORTS)

    # Every port and the aggregate must beat the seasonal lag-12 baseline overall.
    evaluation = artifact["evidence"]["evaluation"]
    for group in (*PORTS, "all"):
        overall = evaluation[group]["overall"]
        assert overall["n"] == 72
        assert overall["mae"] < overall["baseline_mae"]
        assert 0.75 <= overall["coverage"] <= 1.0

    # Verify fixed weights strictly use the pre-cutoff window (Aug 2016 - Jul 2019).
    observations, _ = load()
    values, _ = extract_panel(observations)
    cutoff = FIRST_TEST - LAG
    for port in PORTS:
        assert artifact["fixed_weights"][port] == sum(
            values[port][cutoff - 35 : cutoff + 1]
        )

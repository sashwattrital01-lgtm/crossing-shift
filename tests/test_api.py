"""Integration and contract tests for the offline FastAPI replay service."""

import math

from fastapi.testclient import TestClient

from engine.api import CONTROL, allocate, app
from engine.ingest import PORTS

client = TestClient(app)


def _is_finite_number(val: object) -> bool:
    return (
        isinstance(val, (int, float))
        and not isinstance(val, bool)
        and math.isfinite(val)
    )


def test_allocate_conservation_and_deterministic_ties():
    weights = {"3801": 1, "0708": 1, "2304": 1}
    seats = allocate(10, weights)
    assert sum(seats.values()) == 10
    # Tie-break sorts by port code ascending: 0708 receives the extra seat.
    assert seats == {"0708": 4, "2304": 3, "3801": 3}

    # Zero-weight fallback never divides by zero and conserves total slots.
    even = allocate(7, {"0708": 0, "0901": 0, "2304": 0})
    assert sum(even.values()) == 7


def test_health_and_meta_contract():
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    meta = client.get("/api/v1/meta")
    assert meta.status_code == 200
    body = meta.json()
    assert set(body) == {
        "groups",
        "horizons",
        "default_group",
        "default_horizon",
        "source",
        "source_url",
        "methodology",
        "limitations",
    }
    assert body["default_group"] == "all"
    assert body["default_horizon"] == 3
    assert body["horizons"] == [3]
    group_ids = [g["id"] for g in body["groups"]]
    assert group_ids == ["all", *PORTS]


def test_replay_default_contract_and_invariants():
    resp = client.get("/api/v1/replay")
    assert resp.status_code == 200
    data = resp.json()

    assert data["group"] == "all"
    assert data["horizon"] == 3
    assert data["level"] == CONTROL["default"]
    assert data["bounds"] == {"start": "2020-01-01", "end": "2025-12-01"}
    assert data["control"] == CONTROL

    rows = data["rows"]
    assert len(rows) == 72
    dates = [row["date"] for row in rows]
    assert dates == sorted(dates)
    assert len(set(dates)) == 72

    for row in rows:
        for field in (
            "actual",
            "forecast",
            "lower",
            "upper",
            "baseline",
            "allocated",
            "shortfall",
            "fixed_shortfall",
        ):
            assert _is_finite_number(row[field])
        assert row["lower"] <= row["forecast"] <= row["upper"]
        assert len(row["ports"]) == 6
        assert sum(p["allocated"] for p in row["ports"]) == CONTROL["default"]
        assert sum(p["fixed_allocated"] for p in row["ports"]) == CONTROL["default"]
        assert row["allocated"] == CONTROL["default"]
        assert row["shortfall"] == sum(p["shortfall"] for p in row["ports"])
        assert row["fixed_shortfall"] == sum(p["fixed_shortfall"] for p in row["ports"])
        for port_row in row["ports"]:
            assert set(port_row) >= {
                "id",
                "label",
                "lat",
                "lon",
                "actual",
                "forecast",
                "allocated",
                "shortfall",
                "fixed_allocated",
                "fixed_shortfall",
            }
            assert _is_finite_number(port_row["lat"])
            assert _is_finite_number(port_row["lon"])

    summary = data["summary"]
    assert summary["n"] == 72
    assert 0.0 <= summary["coverage"] <= 1.0
    assert summary["mae"] < summary["baseline_mae"]
    assert summary["shortfall"] == sum(r["shortfall"] for r in rows)
    assert summary["fixed_shortfall"] == sum(r["fixed_shortfall"] for r in rows)
    assert summary["shortfall"] < summary["fixed_shortfall"]


def test_replay_port_filter_date_slice_and_budget_level():
    resp = client.get(
        "/api/v1/replay",
        params={
            "group": "2304",
            "start": "2023-01-01",
            "end": "2024-12-01",
            "level": 450000,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["group"] == "2304"
    assert data["level"] == 450000
    # Bounds reflect full available dates independent of date filters.
    assert data["bounds"] == {"start": "2020-01-01", "end": "2025-12-01"}
    assert len(data["rows"]) == 24
    assert data["summary"]["n"] == 24

    for row in data["rows"]:
        laredo = next(p for p in row["ports"] if p["id"] == "2304")
        assert row["actual"] == laredo["actual"]
        assert row["forecast"] == laredo["forecast"]
        assert row["allocated"] == laredo["allocated"]
        assert row["shortfall"] == laredo["shortfall"]
        assert row["fixed_shortfall"] == laredo["fixed_shortfall"]
        assert sum(p["allocated"] for p in row["ports"]) == 450000


def test_replay_rejects_invalid_and_empty_queries():
    invalid_queries = [
        {"group": "9999"},
        {"horizon": 1},
        {"horizon": 6},
        {"start": "2020-1-1"},
        {"start": "2020-02-30"},
        {"end": "not-a-date"},
        {"start": "2024-01-01", "end": "2023-01-01"},
        {"start": "2018-01-01", "end": "2018-12-01"},
        {"start": "2026-01-01", "end": "2026-12-01"},
        {"level": 50_000},
        {"level": 1_000_000},
        {"level": "invalid"},
    ]
    for params in invalid_queries:
        resp = client.get("/api/v1/replay", params=params)
        assert 400 <= resp.status_code < 500, (
            f"Expected 4xx for {params}, got {resp.status_code}"
        )


def test_evidence_endpoint_contract():
    resp = client.get("/api/v1/evidence")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"]["source"] == "BTS Border Crossing Entry Data"
    assert len(body["source"]["sha256"]) == 64
    assert body["eda_checks"]["panel_complete"] is True
    assert set(body["eda"]) == {*PORTS, "all"}
    assert set(body["evaluation"]) == {*PORTS, "all"}
    assert body["default_scenario"] == client.get("/api/v1/replay").json()["summary"]
    assert body["methodology"]
    assert body["limitations"]

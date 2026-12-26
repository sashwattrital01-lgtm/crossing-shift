"""Unit tests for exploratory data analysis and panel checks."""

import pytest

from engine.eda import describe, run_eda
from engine.ingest import MONTHS, PORTS


def test_run_eda_checks_pinned_panel():
    report = run_eda()
    checks = report["checks"]
    assert checks["row_count"] == 1152
    assert checks["port_count"] == len(PORTS) == 6
    assert checks["months_per_port"] == len(MONTHS) == 192
    assert checks["panel_complete"] is True
    assert checks["missing_cells"] == 0
    assert checks["zero_cells"] == 0
    assert checks["negative_cells"] == 0
    assert checks["both_borders_covered"] is True
    assert checks["date_start"] == "2010-01-01"
    assert checks["date_end"] == "2025-12-01"
    assert set(report["series"]) == {*PORTS, "all"}


def test_describe_statistics_and_empty_guard():
    series = [100 + (i % 12) * 10 for i in range(192)]
    summary = describe(series)
    assert summary["months"] == 192
    assert summary["missing"] == 0
    assert summary["zeros"] == 0
    assert summary["negative"] == 0
    assert summary["min"] == 100
    assert summary["max"] == 210
    assert len(summary["annual_totals"]) == 16
    assert len(summary["calendar_month_means"]) == 12
    assert summary["quartiles"][0] <= summary["quartiles"][1] <= summary["quartiles"][2]

    with pytest.raises(ValueError, match="empty"):
        describe([])

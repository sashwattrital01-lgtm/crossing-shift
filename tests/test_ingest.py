"""Unit tests for BTS data ingestion, integrity checks, and validation."""

import csv
import io
import json

import pytest

from engine import ingest


def _raw_csv_from_rows(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def test_load_pinned_snapshot_integrity():
    rows, receipt = ingest.load()
    assert len(rows) == len(ingest.MONTHS) * len(ingest.PORTS) == 1152
    assert receipt["source"] == "BTS Border Crossing Entry Data"
    assert receipt["url"] == ingest.URL
    assert len(receipt["sha256"]) == 64


def test_validate_rejects_panel_holes_and_duplicates():
    rows, _ = ingest.load()
    with pytest.raises(ValueError, match="Unexpected panel"):
        ingest.validate(_raw_csv_from_rows(rows[:-1]))

    dup_rows = [*rows[:-1], dict(rows[0])]
    with pytest.raises(ValueError, match="Invalid BTS observation"):
        ingest.validate(_raw_csv_from_rows(dup_rows))


def test_validate_rejects_bad_values_and_coordinates():
    rows, _ = ingest.load()

    neg = [dict(r) for r in rows]
    neg[0]["value"] = "-5"
    with pytest.raises(ValueError, match="Invalid BTS observation"):
        ingest.validate(_raw_csv_from_rows(neg))

    bad_measure = [dict(r) for r in rows]
    bad_measure[0]["measure"] = "Trains"
    with pytest.raises(ValueError, match="Invalid BTS observation"):
        ingest.validate(_raw_csv_from_rows(bad_measure))

    bad_coord = [dict(r) for r in rows]
    bad_coord[0]["latitude"] = "10.0"
    with pytest.raises(ValueError, match="Invalid coordinates"):
        ingest.validate(_raw_csv_from_rows(bad_coord))


def test_load_rejects_sha256_mismatch(tmp_path, monkeypatch):
    receipt = json.loads((ingest.DATA / "source.json").read_text())
    snapshot_path = tmp_path / receipt["snapshot"]
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_bytes(b"corrupted")
    receipt["sha256"] = "0" * 64
    (tmp_path / "source.json").write_text(json.dumps(receipt))

    monkeypatch.setattr(ingest, "DATA", tmp_path)
    with pytest.raises(ValueError, match="Source integrity mismatch"):
        ingest.load()

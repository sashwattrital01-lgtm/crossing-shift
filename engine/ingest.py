"""Fetch one bounded BTS extract; commit the validated snapshot and receipt."""

import csv
import hashlib
import io
import json
import os
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

DATA = Path(__file__).resolve().parents[1] / "data"
PORTS = ("0708", "0901", "2304", "2402", "3801", "3802")
FIELDS = "port_code,port_name,border,date,measure,value,latitude,longitude"
BASE = "https://data.bts.gov/resource/keg4-3bc2.csv"
WHERE = (
    "measure='Trucks' AND date >= '2010-01-01' AND date < '2026-01-01' AND port_code in ("
    + ",".join(repr(p) for p in PORTS)
    + ")"
)
URL = (
    BASE
    + "?"
    + urlencode(
        {"$select": FIELDS, "$where": WHERE, "$order": "date,port_code", "$limit": 2000}
    )
)
MONTHS = [f"{y}-{m:02}-01" for y in range(2010, 2026) for m in range(1, 13)]


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(content)
    os.replace(handle.name, path)


def validate(raw):
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    seen = set()
    for row in rows:
        date = datetime.fromisoformat(row["date"]).date().isoformat()
        key = (date, row["port_code"])
        if (
            key in seen
            or row["measure"] != "Trucks"
            or int(row["value"]) < 0
            or not row["port_name"]
        ):
            raise ValueError(f"Invalid BTS observation: {key}")
        if not (
            20 < float(row["latitude"]) < 55 and -130 < float(row["longitude"]) < -65
        ):
            raise ValueError(f"Invalid coordinates: {key}")
        seen.add(key)
    expected = {(month, port) for month in MONTHS for port in PORTS}
    if seen != expected:
        raise ValueError(
            f"Unexpected panel; missing {sorted(expected - seen)[:12]}, extra {sorted(seen - expected)[:12]}"
        )
    return rows


def download():
    for attempt in range(3):
        try:
            with urlopen(URL, timeout=45) as response:
                raw = response.read()
            validate(raw)
            return raw
        except (OSError, ValueError) as exc:
            if attempt == 2:
                raise RuntimeError("BTS extract unavailable or invalid") from exc
            time.sleep(2**attempt)


def load():
    receipt = json.loads((DATA / "source.json").read_text())
    raw = (DATA / receipt["snapshot"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt["sha256"] or receipt["url"] != URL:
        raise ValueError("Source integrity mismatch")
    return validate(raw), receipt


def ingest(refresh=False):
    if not refresh and (DATA / "source.json").exists():
        return load()[1]
    raw = download()
    digest = hashlib.sha256(raw).hexdigest()
    snapshot = f"source/trucks-{digest[:12]}.csv"
    receipt = {
        "url": URL,
        "retrieved_utc": datetime.now(UTC).isoformat(),
        "sha256": digest,
        "snapshot": snapshot,
        "source": "BTS Border Crossing Entry Data",
        "units": "monthly inbound truck crossings",
    }
    atomic(DATA / snapshot, raw)
    atomic(DATA / "source.json", json.dumps(receipt, indent=2).encode())
    return receipt


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    print(ingest(parser.parse_args().refresh))

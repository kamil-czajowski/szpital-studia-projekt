"""Import and clean MQTT telemetry captured by the existing HVK-01 lab tests.

The captured repository logs contain only a handful of dp_pa observations. They
are preserved as evidence and are deliberately NOT used to train the detector.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import csv

RECEIVER_RE = re.compile(r"^(?P<topic>\S+)\s+(?P<payload>\{.*\})\s*$")
TIMESTAMP_RE = re.compile(r"(?P<ts>\d{4}-\d\d-\d\dT[^\s|]+)")
CLIENT_RE = re.compile(r"klient=(?P<client>[^ |]+)")

FIELDS = [
    "timestamp", "topic", "metric", "value", "unit", "quality", "seq",
    "source_client", "security_profile", "cleaning_status",
]


def _read_clients(path: Path, protected: bool = False) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        ts_match = TIMESTAMP_RE.search(line)
        client_match = CLIENT_RE.search(line)
        if ts_match and client_match:
            result[ts_match.group("ts")] = client_match.group("client")
    return result


def _parse_receiver(receiver: Path, sender_log: Path, profile: str) -> list[dict[str, Any]]:
    clients = _read_clients(sender_log, protected=(profile == "mTLS+ACL"))
    rows: list[dict[str, Any]] = []
    if not receiver.exists():
        return rows
    for line_no, line in enumerate(receiver.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        match = RECEIVER_RE.match(line.strip())
        if not match:
            continue
        try:
            payload = json.loads(match.group("payload"))
        except json.JSONDecodeError:
            continue
        topic = match.group("topic")
        metric = topic.rsplit("/", 1)[-1]
        ts = str(payload.get("ts", ""))
        value = payload.get("v")
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if not ts or not (value == value and abs(value) != float("inf")):
            continue
        quality = str(payload.get("q", "unknown"))
        status = "valid" if quality == "good" else "quality_not_good"
        rows.append({
            "timestamp": ts,
            "topic": topic,
            "metric": metric,
            "value": value,
            "unit": str(payload.get("u", "")),
            "quality": quality,
            "seq": payload.get("seq", ""),
            "source_client": clients.get(ts, "unknown"),
            "security_profile": profile,
            "cleaning_status": status,
        })
    return rows


def import_repository_logs(repository_root: Path, output_path: Path) -> int:
    tests = repository_root / "test-HVK01"
    rows: list[dict[str, Any]] = []
    rows += _parse_receiver(
        tests / "odbiornik.log", tests / "przebieg.log", "MQTT-open-lab"
    )
    rows += _parse_receiver(
        tests / "post-mtls-acl-emqx" / "odbiornik-post.log",
        tests / "post-mtls-acl-emqx" / "przebieg-post.log",
        "mTLS+ACL",
    )

    # Stable deduplication: the exact same receiver record should not be counted twice.
    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        key = (row["timestamp"], row["topic"], row["seq"], row["value"])
        unique[key] = row
    rows = sorted(unique.values(), key=lambda r: r["timestamp"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)

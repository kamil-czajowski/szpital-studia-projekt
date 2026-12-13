"""Deterministic telemetry integrity checks complementing the local TinyML model."""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


def _timestamp(value: str) -> datetime | None:
    try:
        # PowerShell logs have 7 fractional digits; Python 3.10 accepts at most 6.
        value = re.sub(r"(\.\d{6})\d+", r"\1", value)
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def analyse_imported_telemetry(
    csv_path: Path,
    output_path: Path,
    expected_client: str = "gw-hvk-01",
    session_gap_seconds: int = 60,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    sequence_state: dict[str, tuple[int, datetime | None]] = {}
    with csv_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            client = row.get("source_client", "unknown")
            topic = row.get("topic", "")
            timestamp = row.get("timestamp", "")
            ts = _timestamp(timestamp)
            seq_text = row.get("seq", "")
            if client == "unknown":
                findings.append({
                    "timestamp": timestamp, "topic": topic,
                    "severity": "warning", "code": "SOURCE_IDENTITY_UNKNOWN",
                    "detail": "Nie można potwierdzić nadawcy w logu eksperymentalnym.",
                })
            elif client != expected_client:
                findings.append({
                    "timestamp": timestamp, "topic": topic,
                    "severity": "high", "code": "UNEXPECTED_PUBLISHER",
                    "detail": f"Temat urządzenia {expected_client} opublikował klient {client}.",
                })
                # Do not let an untrusted sender alter the legitimate device sequence state.
                continue

            if client == expected_client and seq_text:
                try:
                    seq = int(seq_text)
                except ValueError:
                    findings.append({
                        "timestamp": timestamp, "topic": topic,
                        "severity": "warning", "code": "INVALID_SEQUENCE",
                        "detail": f"Niepoprawny numer seq: {seq_text}",
                    })
                    continue
                previous = sequence_state.get(topic)
                if previous is not None:
                    previous_seq, previous_ts = previous
                    elapsed = (ts - previous_ts).total_seconds() if ts and previous_ts else 0
                    # The repository contains multiple independent test runs; reset the
                    # counter after a clear session break rather than flagging seq=1.
                    if elapsed > session_gap_seconds:
                        previous = None
                    elif seq <= previous_seq:
                        findings.append({
                            "timestamp": timestamp, "topic": topic,
                            "severity": "high", "code": "DUPLICATE_OR_OLD_SEQUENCE",
                            "detail": f"seq={seq} nie jest większe od poprzedniego seq={previous_seq}.",
                        })
                    elif seq > previous_seq + 1:
                        findings.append({
                            "timestamp": timestamp, "topic": topic,
                            "severity": "warning", "code": "SEQUENCE_GAP",
                            "detail": f"Brak ciągłości seq: {previous_seq} -> {seq}; możliwa utrata lub odrzucenie wiadomości.",
                        })
                if previous is None:
                    sequence_state[topic] = (seq, ts)
                elif seq > previous[0]:
                    sequence_state[topic] = (seq, ts)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps({
        "expected_client": expected_client,
        "findings_count": len(findings),
        "findings": findings,
        "note": "Wynik dotyczy logów laboratoryjnych; wiarygodność tożsamości nadawcy w produkcji wymaga powiązania z certyfikatem mTLS.",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return findings

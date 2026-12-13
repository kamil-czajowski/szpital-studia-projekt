"""Generate labelled time-series samples from the Smart-Med HVAC simulator model.

This is reproducible synthetic data, not a claim that the values were measured
in a real hospital. Every sample comes from the lab simulator itself (lab_room.py).
"""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .lab_room import ATTACKS, DT_SECONDS, FAILURES, METRICS as RAW_FEATURES, LabRoom, normal_run

DELTA_FEATURES = ["d_dp_pa", "d_t_c", "d_rh_pct", "d_flow_m3h"]
FEATURES = RAW_FEATURES + DELTA_FEATURES
BASE_TIME = datetime(2026, 12, 1, tzinfo=timezone.utc)
DP = RAW_FEATURES.index("dp_pa")

# Every attack and failure from the simulator panel, plus an attack that hides a real problem:
# airflow drops by 8%, and the attacker replays old pressure readings. Each value still looks normal.
SCENARIOS = ATTACKS + FAILURES + ["hidden_airflow_drop"]
EPISODES_PER_SCENARIO = 10


def features(values) -> np.ndarray:
    # Feature engineering is causal: each delta uses only the previous sample in
    # the same episode, so there is no leakage across episode boundaries.
    values = np.asarray(values, dtype=np.float64)
    deltas = np.vstack([np.zeros((1, 4)), np.diff(values, axis=0)])
    return np.hstack([values, deltas])


def long_normal_features(seed: int, length: int) -> np.ndarray:
    """One continuous run of normal operation, kept in memory (not saved to CSV).

    Rare false alarms are only visible in long runs: the threshold is calibrated on
    one such run and the false alarm rate is measured on another (different seeds).
    """
    return features(normal_run(seed, length))


def _event_episode(scenario: str, onset: int) -> list[list[float]]:
    """Normal operation, then one event; the episode ends together with the event."""
    room = LabRoom()
    values = [room.read() for _ in range(onset)]
    if scenario == "hidden_airflow_drop":
        for i in range(30):
            room.params["flow_m3h"].value = 2400.0 * 0.92
            sample = room.read()
            sample[DP] = values[i % onset][DP]
            values.append(sample)
        return values
    room.press(scenario)
    while True:
        sample = room.read()
        if not room.device.forged and not room.device.failure:
            return values
        values.append(sample)


def _rows(values, episode_id: str, scenario: str, onset: int, start_offset: int) -> list[dict]:
    rows: list[dict] = []
    for i, sample in enumerate(features(values)):
        ts = BASE_TIME + timedelta(seconds=(start_offset + i) * DT_SECONDS)
        row = {
            "timestamp": ts.isoformat().replace("+00:00", "Z"),
            "episode_id": episode_id,
            "scenario": scenario,
            "sample_index": i,
            "anomaly_start_index": onset,
            "label": int(0 <= onset <= i),
        }
        row.update({name: round(float(v), 2) for name, v in zip(FEATURES, sample)})
        rows.append(row)
    return rows


def generate_splits(output_dir: Path, seed: int = 20261212, length: int = 150) -> dict[str, int]:
    random.seed(seed)
    splits: dict[str, list[dict]] = {"train": [], "setpoints": [], "validation": [], "test": []}
    cursor = 0

    def add(split: str, values, episode_id: str, scenario: str = "normal", onset: int = -1) -> None:
        nonlocal cursor
        splits[split] += _rows(values, episode_id, scenario, onset, cursor)
        cursor += len(values)

    def normal(**setpoints) -> list[list[float]]:
        room = LabRoom(**setpoints)
        return [room.read() for _ in range(length)]

    for i in range(24):
        add("train", normal(), f"train-normal-{i:02d}")
    # Commissioning run: healthy room at different set points. It shows the network how the
    # sensors move together in a wide range; there are no faults or attacks in it.
    for i in range(48):
        add("setpoints", normal(temperature=random.uniform(17, 26), airflow=random.uniform(1200, 2700)),
            f"train-setpoints-{i:02d}")
    for i in range(6):
        add("validation", normal(), f"validation-normal-{i:02d}")
    for i in range(6):
        add("test", normal(), f"test-normal-{i:02d}")
    onset = max(10, length // 5)
    for scenario in SCENARIOS:
        for i in range(EPISODES_PER_SCENARIO):
            add("test", _event_episode(scenario, onset), f"test-{scenario}-{i:02d}", scenario, onset)

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "train_normal.csv", splits["train"])
    _write_csv(output_dir / "train_setpoints.csv", splits["setpoints"])
    _write_csv(output_dir / "validation_normal.csv", splits["validation"])
    _write_csv(output_dir / "test_labeled.csv", splits["test"])

    # Flat sensor export: suitable as a neutral CSV interchange file for an
    # Edge Impulse data-import workflow; no Edge Impulse account is contacted here.
    _write_csv(output_dir / "edge_impulse_import.csv", [{
        "timestamp": row["timestamp"],
        **{m: row[m] for m in RAW_FEATURES},
        "label": "anomaly" if row["label"] else "normal",
        "scenario": row["scenario"],
        "episode_id": row["episode_id"],
    } for split in splits.values() for row in split])
    return {"train_normal": len(splits["train"]), "train_setpoints": len(splits["setpoints"]),
            "validation_normal": len(splits["validation"]), "test": len(splits["test"])}


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

"""Generate labelled time-series samples from the Smart-Med HVAC simulator model.

This is reproducible synthetic data, not a claim that the values were measured
in a real hospital. Dynamics mirror the Ornstein-Uhlenbeck process and operating
setpoints in Broker mqtt i symulator telemetrii/simulator/app/sensor.py.
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import numpy as np

RAW_FEATURES = ["dp_pa", "t_c", "rh_pct", "flow_m3h"]
DELTA_FEATURES = ["d_dp_pa", "d_t_c", "d_rh_pct", "d_flow_m3h"]
FEATURES = RAW_FEATURES + DELTA_FEATURES
DT_SECONDS = 2.0  # simulator publishes every 2 seconds
BASE_TIME = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _normal_episode(rng: np.random.Generator, length: int) -> np.ndarray:
    # (setpoint, theta, process sigma, sensor noise), matching sensor.py's O-U model.
    params = [
        (15.0, 0.05, 0.35, 0.15),
        (20.0, 0.03, 0.02, 0.02),
        (50.0, 0.05, 0.25, 0.10),
        (2400.0, 0.08, 10.0, 5.0),
    ]
    result = np.zeros((length, 4), dtype=np.float64)
    state = np.array([p[0] for p in params], dtype=np.float64)
    for i in range(length):
        for j, (setpoint, theta, sigma, noise) in enumerate(params):
            decay = np.exp(-theta * DT_SECONDS)
            spread = sigma * np.sqrt((1.0 - decay ** 2) / (2.0 * theta))
            state[j] = setpoint + (state[j] - setpoint) * decay + spread * rng.normal()
            result[i, j] = state[j] + noise * rng.normal()
    return result


def _features(values: np.ndarray) -> np.ndarray:
    # Match the decimal precision returned by the existing simulator: dp=0.1 Pa,
    # temperature=0.01 C, humidity=0.1%, airflow=1 m3/h.
    values = values.copy()
    for column, decimals in enumerate((1, 2, 1, 0)):
        values[:, column] = np.round(values[:, column], decimals)
    # Feature engineering is causal: each delta uses only the previous sample in
    # this episode. The first delta is zero, not a value from a different session.
    deltas = np.vstack([np.zeros((1, 4)), np.diff(values, axis=0)])
    return np.hstack([values, deltas])


def long_normal_features(seed: int, length: int) -> np.ndarray:
    """One continuous run of normal operation, kept in memory (not saved to CSV).

    Rare false alarms are only visible in long runs: the threshold is calibrated on
    one such run and the false alarm rate is measured on another (different seeds).
    """
    return _features(_normal_episode(np.random.default_rng(seed), length))


def _make_episode(
    rng: np.random.Generator,
    episode_id: str,
    scenario: str,
    length: int,
    start_offset: int = 0,
) -> list[dict]:
    values = _normal_episode(rng, length)
    labels = np.zeros(length, dtype=np.int8)
    onset = -1

    if scenario != "normal":
        onset = 30
        if scenario == "door_open":
            # Doors opened: room differential pressure almost disappears for ~10 s,
            # then the ventilation control loop restores the setpoint.
            values[onset:onset + 5, 0] = rng.normal(1.5, 0.25, 5)
            labels[onset:onset + 5] = 1
            for i in range(onset + 5, min(length, onset + 30)):
                previous = values[i - 1, 0]
                values[i, 0] = 15.0 + (previous - 15.0) * np.exp(-0.25 * DT_SECONDS) + rng.normal(0, 0.25)
                labels[i] = 1 if values[i, 0] < 12.0 else 0
        elif scenario == "fan_failure":
            # Fan failure: airflow and room pressure fall, temperature rises.
            target = np.array([3.0, 23.0, 50.0, 1350.0])
            for i in range(onset, length):
                values[i] = target + rng.normal(0, [0.25, 0.04, 0.15, 8.0])
                labels[i] = 1
        elif scenario == "humidifier_failure":
            # Humidifier malfunction: persistent humidity step.
            for i in range(onset, length):
                values[i, 2] = 66.0 + rng.normal(0, 0.2)
                labels[i] = 1
        elif scenario == "spoofed_pressure":
            # One injected false reading, inspired by the documented +15 -> +2 Pa
            # test sequence. A single sample is deliberately treated as anomalous.
            values[onset, 0] = 2.0
            labels[onset] = 1
        else:
            raise ValueError(f"Unknown scenario: {scenario}")

    features = _features(values)
    rows: list[dict] = []
    for i in range(length):
        ts = BASE_TIME + timedelta(seconds=(start_offset + i) * DT_SECONDS)
        row = {
            "timestamp": ts.isoformat().replace("+00:00", "Z"),
            "episode_id": episode_id,
            "scenario": scenario,
            "sample_index": i,
            "anomaly_start_index": onset,
            "label": int(labels[i]),
        }
        row.update({name: float(features[i, j]) for j, name in enumerate(FEATURES)})
        rows.append(row)
    return rows


def generate_splits(output_dir: Path, seed: int = 20261212, length: int = 150) -> dict[str, int]:
    rng = np.random.default_rng(seed)
    train: list[dict] = []
    validation: list[dict] = []
    test: list[dict] = []
    cursor = 0

    for i in range(24):
        train += _make_episode(rng, f"train-normal-{i:02d}", "normal", length, cursor)
        cursor += length
    for i in range(6):
        validation += _make_episode(rng, f"validation-normal-{i:02d}", "normal", length, cursor)
        cursor += length
    for i in range(6):
        test += _make_episode(rng, f"test-normal-{i:02d}", "normal", length, cursor)
        cursor += length

    attack_scenarios = ["door_open", "fan_failure", "humidifier_failure", "spoofed_pressure"]
    for scenario in attack_scenarios:
        for i in range(5):
            test += _make_episode(rng, f"test-{scenario}-{i:02d}", scenario, length, cursor)
            cursor += length

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "train_normal.csv", train)
    _write_csv(output_dir / "validation_normal.csv", validation)
    _write_csv(output_dir / "test_labeled.csv", test)

    # Flat sensor export: suitable as a neutral CSV interchange file for an
    # Edge Impulse data-import workflow; no Edge Impulse account is contacted here.
    impulse_rows = []
    for row in train + validation + test:
        impulse_rows.append({
            "timestamp": row["timestamp"],
            "dp_pa": row["dp_pa"],
            "t_c": row["t_c"],
            "rh_pct": row["rh_pct"],
            "flow_m3h": row["flow_m3h"],
            "label": "anomaly" if row["label"] else "normal",
            "scenario": row["scenario"],
            "episode_id": row["episode_id"],
        })
    _write_csv(output_dir / "edge_impulse_import.csv", impulse_rows)
    return {"train_normal": len(train), "validation_normal": len(validation), "test": len(test)}


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

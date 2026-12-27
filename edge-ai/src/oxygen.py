"""Train the oxygen + door model: INT8 K-means, trained only on normal operation.

Two inputs: oxygen pressure and "has the door of the OT server room been open in the last 2 minutes".
Normal operation is calm, visits to the server room and periods of higher oxygen use, but in training
never two of them at once: that is exactly what the model must find unusual.
The container runs the result with guard/oxygen.py. Usage: python -m src.oxygen
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans

ROOT = Path(__file__).resolve().parents[1]
SIMULATOR = ROOT.parent / "Broker mqtt i symulator telemetrii" / "simulator"
if str(SIMULATOR) not in sys.path:
    sys.path.insert(0, str(SIMULATOR))

from app.oxygen import OxygenSite  # noqa: E402  the same simulator as in the lab

DT_SECONDS = 2.0
DOOR_MEMORY_SECONDS = 120.0  # an attacker needs a moment inside; a longer memory means more coincidences
CLUSTERS = 6
QUANT_HEADROOM = 2.0         # like the first K-means: INT8 range relative to the largest normal value
THRESHOLD_QUANTILE = 0.9999
TRAIN_SEED, CALIBRATION_SEED = 20261227, 20261228
TRAIN_EPISODES, CALIBRATION_EPISODES = 600, 3000


def visit(site: OxygenSite) -> float:
    """Somebody enters the server room. Returns the length of the event."""
    seconds = random.uniform(10, 90)
    site.open_door(seconds)
    return seconds


def demand(site: OxygenSite) -> float:
    """Several ventilators take more oxygen: the pressure drops, but stays far above the alarm limit."""
    seconds = random.uniform(60, 300)
    site.dip(0, shift=-random.uniform(8, 25), tau=random.uniform(6, 20), seconds=seconds)
    return seconds


def episode(event) -> list[tuple[float, float]]:
    """(pressure, door) of one normal episode: a calm minute, at most one event, the return to normal."""
    site, rows, opened = OxygenSite(), [], None
    end = 60.0
    for i in range(int(900 / DT_SECONDS)):
        if i * DT_SECONDS == 60 and event:
            end = 60 + event(site) + DOOR_MEMORY_SECONDS
        reading = site.read(DT_SECONDS)
        if site.door == "open":
            opened = site.clock
        door = opened is not None and site.clock - opened <= DOOR_MEMORY_SECONDS
        rows.append((reading["pressure"]["v"], float(door)))
        if i * DT_SECONDS > end:
            break
    return rows


def normal_set(seed: int, episodes: int) -> tuple[np.ndarray, np.ndarray]:
    """All samples and, separately, the calm ones."""
    random.seed(seed)
    kinds = [None, visit, demand]
    data = {kind: [row for _ in range(episodes // 3) for row in episode(kind)] for kind in kinds}
    # Calm episodes are short, so the three kinds of normal operation are balanced by repetition.
    calm = np.asarray(data[None])
    longest = max(map(len, data.values()))
    return np.vstack([np.resize(np.asarray(rows), (longest, 2)) for rows in data.values()]), calm


def train(model_path: Path) -> dict:
    x, calm = normal_set(TRAIN_SEED, TRAIN_EPISODES)
    mean, std = x.mean(axis=0), x.std(axis=0)
    z = (x - mean) / std
    kmeans = KMeans(n_clusters=CLUSTERS, random_state=42, n_init=10).fit(z)
    scale = QUANT_HEADROOM * float(np.abs(z).max()) / 127
    centroids = np.clip(np.rint(kmeans.cluster_centers_ / scale), -127, 127).astype(int)

    calibration, _ = normal_set(CALIBRATION_SEED, CALIBRATION_EPISODES)
    q = np.clip(np.rint((calibration - mean) / std / scale), -127, 127).astype(int)
    distance = ((q[:, None, :] - centroids[None]) ** 2).sum(axis=2).min(axis=1)
    threshold = int(np.ceil(np.quantile(distance, THRESHOLD_QUANTILE)))
    order = np.lexsort((centroids[:, 0], centroids[:, 1]))
    model = {
        "model": "Smart-Med oxygen pressure and server room door",
        "algorithm": f"K-means, {CLUSTERS} centroids, trained on normal operation only",
        "quantization": "INT8 inputs and centroids, INT32 squared distance",
        "raw_features": ["p_kpa", "door_recent"],
        "normal_kpa": round(float(np.median(calm[:, 0])), 1),
        "door_memory_seconds": DOOR_MEMORY_SECONDS,
        # Detector always appends changes since the previous sample; they are not used here (zeros).
        "feature_mean": [*map(float, mean), 0.0, 0.0],
        "feature_std": [*map(float, std), 1.0, 1.0],
        "input_quantization_scale": scale,
        "centroids_int8": [[int(p), int(d), 0, 0] for p, d in centroids[order]],
        "centroids_readable": [{"p_kpa": round(float(p * scale * std[0] + mean[0]), 1),
                                "door_recent": round(float(d * scale * std[1] + mean[1]), 2)} for p, d in centroids[order]],
        "anomaly_threshold_int32": threshold,
        "training_samples": len(x),
        "calibration_samples": len(calibration),
        "threshold_quantile": THRESHOLD_QUANTILE,
    }
    model_path.write_text(json.dumps(model, indent=1), encoding="utf-8")
    return model


if __name__ == "__main__":
    trained = train(ROOT / "models" / "oxygen_int8.json")
    print(json.dumps({k: trained[k] for k in ("normal_kpa", "anomaly_threshold_int32", "training_samples",
                                              "calibration_samples", "centroids_readable")}, indent=1))

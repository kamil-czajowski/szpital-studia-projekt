"""Train an unsupervised K-means anomaly detector and export an INT8 model."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.cluster import KMeans

from .dataset import FEATURES, RAW_FEATURES, DT_SECONDS, long_normal_features

# INT8 range relative to the largest normal value. With 1.0, every stronger deviation
# is clipped to 127 and a real fault can score below the alarm threshold.
QUANT_HEADROOM = 2.0
# A sample arrives every 2 s (43 200 per day), so a 99th percentile threshold would mean
# hundreds of false alarms a day. 99.99 needs a long run: 50 000 samples = 28 hours.
THRESHOLD_QUANTILE = 0.9999
CALIBRATION_SAMPLES = 50_000
CALIBRATION_SEED = 20261213
# Independent normal run used only to count false alarms.
FALSE_ALARM_DAYS = 5
FALSE_ALARM_SEED = 20261214
NORMAL_SAMPLES_TO_CLEAR = 3  # same alarm latch as in guard/monitor.py


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _matrix(rows: list[dict[str, str]]) -> np.ndarray:
    return np.asarray([[float(row[f]) for f in FEATURES] for row in rows], dtype=np.float64)


def _quantize(z: np.ndarray, q_scale: float) -> np.ndarray:
    return np.clip(np.rint(z / q_scale), -127, 127).astype(np.int8)


def _scores(qx: np.ndarray, centers_q: np.ndarray) -> np.ndarray:
    # int32 accumulator prevents overflow when summing 8 squared int8 differences.
    diffs = qx.astype(np.int32)[:, None, :] - centers_q.astype(np.int32)[None, :, :]
    return np.sum(diffs * diffs, axis=2, dtype=np.int32).min(axis=1)


def _alarm_episodes(predictions: np.ndarray) -> int:
    """Count alarms as the guard does: an alarm ends after 3 normal samples in a row."""
    episodes, active, normal_in_row = 0, False, 0
    for anomaly in predictions:
        if anomaly:
            normal_in_row = 0
            if not active:
                active = True
                episodes += 1
        else:
            normal_in_row += 1
            if normal_in_row >= NORMAL_SAMPLES_TO_CLEAR:
                active = False
    return episodes


def train_and_evaluate(data_dir: Path, model_dir: Path, reports_dir: Path) -> dict[str, Any]:
    train_rows = _read_csv(data_dir / "train_normal.csv")
    val_rows = _read_csv(data_dir / "validation_normal.csv")
    test_rows = _read_csv(data_dir / "test_labeled.csv")
    if not train_rows or not val_rows or not test_rows:
        raise RuntimeError("Dataset files are empty. Run dataset generation first.")
    if any(int(r["label"]) != 0 for r in train_rows + val_rows):
        raise RuntimeError("Training and validation sets must contain normal samples only.")

    x_train = _matrix(train_rows)
    x_val = _matrix(val_rows)
    x_test = _matrix(test_rows)
    mean = x_train.mean(axis=0)
    std = x_train.std(axis=0)
    std[std < 1e-9] = 1.0
    z_train = (x_train - mean) / std
    z_val = (x_val - mean) / std
    z_test = (x_test - mean) / std

    kmeans = KMeans(n_clusters=3, random_state=42, n_init=10, max_iter=300)
    kmeans.fit(z_train)  # strictly normal-only training
    # Symmetric per-tensor int8 quantization calibrated from the normal training set.
    q_scale = max(QUANT_HEADROOM * float(np.max(np.abs(z_train))) / 127.0, 1e-6)
    centers_q = _quantize(kmeans.cluster_centers_, q_scale)
    val_q = _quantize(z_val, q_scale)
    test_q = _quantize(z_test, q_scale)
    val_scores = _scores(val_q, centers_q)
    test_scores = _scores(test_q, centers_q)

    def score_long_run(seed: int, length: int) -> np.ndarray:
        return _scores(_quantize((long_normal_features(seed, length) - mean) / std, q_scale), centers_q)

    calibration_scores = score_long_run(CALIBRATION_SEED, CALIBRATION_SAMPLES)
    threshold = int(np.ceil(np.quantile(calibration_scores, THRESHOLD_QUANTILE)))
    validation_fpr = float(np.mean(val_scores > threshold))
    samples_per_day = int(24 * 3600 / DT_SECONDS)
    long_run_scores = score_long_run(FALSE_ALARM_SEED, FALSE_ALARM_DAYS * samples_per_day)
    false_alarms_per_day = _alarm_episodes(long_run_scores > threshold) / FALSE_ALARM_DAYS
    predictions = (test_scores > threshold).astype(np.int8)
    y_true = np.asarray([int(r["label"]) for r in test_rows], dtype=np.int8)

    tp = int(np.sum((y_true == 1) & (predictions == 1)))
    tn = int(np.sum((y_true == 0) & (predictions == 0)))
    fp = int(np.sum((y_true == 0) & (predictions == 1)))
    fn = int(np.sum((y_true == 1) & (predictions == 0)))
    accuracy = (tp + tn) / max(tp + tn + fp + fn, 1)
    detection_rate = tp / max(tp + fn, 1)
    false_positive_rate = fp / max(fp + tn, 1)
    precision = tp / max(tp + fp, 1)
    f1 = 2 * precision * detection_rate / max(precision + detection_rate, 1e-12)

    # Episode-level detection and latency: from the configured anomaly onset to
    # the first positive prediction, sampled at the simulator's 2-second rate.
    episode_stats = []
    by_scenario: dict[str, list[dict]] = {}
    grouped: dict[str, list[int]] = {}
    for i, row in enumerate(test_rows):
        grouped.setdefault(row["episode_id"], []).append(i)
    for episode_id, indices in grouped.items():
        first = test_rows[indices[0]]
        scenario = first["scenario"]
        if scenario == "normal":
            continue
        onset = int(first["anomaly_start_index"])
        relevant = [i for i in indices if int(test_rows[i]["sample_index"]) >= onset and predictions[i] == 1]
        delay = None
        detected = bool(relevant)
        if detected:
            detected_index = int(test_rows[relevant[0]]["sample_index"])
            delay = max(0, detected_index - onset) * DT_SECONDS
        item = {"episode_id": episode_id, "scenario": scenario, "detected": detected, "latency_seconds": delay}
        episode_stats.append(item)
        by_scenario.setdefault(scenario, []).append(item)

    detected_episodes = sum(1 for x in episode_stats if x["detected"])
    episode_detection_rate = detected_episodes / max(len(episode_stats), 1)
    observed_latencies = [x["latency_seconds"] for x in episode_stats if x["latency_seconds"] is not None]
    mean_latency = float(np.mean(observed_latencies)) if observed_latencies else None

    model_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    model = {
        "model": "Smart-Med K-means anomaly detector",
        "algorithm": "KMeans distance-to-nearest-centroid",
        "clusters": int(centers_q.shape[0]),
        "features": FEATURES,
        "raw_features": RAW_FEATURES,
        "feature_mean": mean.tolist(),
        "feature_std": std.tolist(),
        "quantization": "symmetric int8 centroids and int8 feature vector; int32 squared-distance accumulator",
        "input_quantization_scale": q_scale,
        "centroids_int8": centers_q.astype(int).tolist(),
        "anomaly_threshold_int32": threshold,
        "threshold_quantile": THRESHOLD_QUANTILE,
        "threshold_calibration_samples": CALIBRATION_SAMPLES,
        "sampling_interval_seconds": DT_SECONDS,
        "training_samples_normal_only": len(train_rows),
        "validation_samples_normal_only": len(val_rows),
        "random_state": 42,
    }
    (model_dir / "model_int8.json").write_text(json.dumps(model, indent=2), encoding="utf-8")
    _write_header(model, model_dir / "model_int8.h")

    prediction_path = reports_dir / "test_predictions.csv"
    with prediction_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "episode_id", "scenario", "sample_index", "label", "prediction", "int32_distance"])
        writer.writeheader()
        for i, row in enumerate(test_rows):
            writer.writerow({"timestamp": row["timestamp"], "episode_id": row["episode_id"], "scenario": row["scenario"],
                             "sample_index": row["sample_index"], "label": y_true[i], "prediction": predictions[i],
                             "int32_distance": test_scores[i]})

    per_scenario = {}
    for scenario, items in by_scenario.items():
        lats = [x["latency_seconds"] for x in items if x["latency_seconds"] is not None]
        per_scenario[scenario] = {
            "episodes": len(items),
            "detected_episodes": sum(x["detected"] for x in items),
            "episode_detection_rate": sum(x["detected"] for x in items) / len(items),
            "mean_detection_latency_seconds": float(np.mean(lats)) if lats else None,
        }

    metrics = {
        "dataset_note": "Metrics are from reproducible simulator-generated data; they are not real-hospital or physical-ESP32 measurements.",
        "train_samples_normal_only": len(train_rows),
        "validation_samples_normal_only": len(val_rows),
        "test_samples": len(test_rows),
        "test_anomaly_samples": int(np.sum(y_true)),
        "test_normal_samples": int(len(y_true) - np.sum(y_true)),
        "confusion_matrix": {"TP": tp, "TN": tn, "FP": fp, "FN": fn},
        "accuracy": accuracy,
        "detection_rate_sample_level": detection_rate,
        "false_positive_rate": false_positive_rate,
        "precision": precision,
        "f1_score": f1,
        "episode_detection_rate": episode_detection_rate,
        "mean_detection_latency_seconds_detected_episodes_only": mean_latency,
        "sampling_interval_seconds": DT_SECONDS,
        "threshold_int32": threshold,
        "threshold_quantile": THRESHOLD_QUANTILE,
        "threshold_calibration_samples": CALIBRATION_SAMPLES,
        "validation_false_positive_rate": validation_fpr,
        "false_alarms_per_day_normal_operation": false_alarms_per_day,
        "false_alarm_test_days": FALSE_ALARM_DAYS,
        "quantization": "INT8 (centroids/input) + INT32 (squared distance)",
        "per_scenario": per_scenario,
        "episodes": episode_stats,
    }
    (reports_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    _write_metrics_markdown(metrics, reports_dir / "metrics.md")
    _plot_scores(test_rows, test_scores, threshold, reports_dir / "anomaly_scores.png")
    return metrics


def _write_header(model: dict, path: Path) -> None:
    def arr(name: str, values: list[float]) -> str:
        return f"static constexpr float {name}[{len(values)}] = {{\n    " + ", ".join(f"{v:.9g}f" for v in values) + "\n};\n"

    centers = model["centroids_int8"]
    lines = [
        "// Generated by edge-ai/src/model.py. Do not edit by hand.",
        "#pragma once", "#include <stdint.h>",
        f"static constexpr int SMARTMED_FEATURE_COUNT = {len(model['features'])};",
        f"static constexpr int SMARTMED_CENTROID_COUNT = {len(centers)};",
        arr("SMARTMED_FEATURE_MEAN", model["feature_mean"]),
        arr("SMARTMED_FEATURE_STD", model["feature_std"]),
        f"static constexpr float SMARTMED_INPUT_Q_SCALE = {model['input_quantization_scale']:.9g}f;",
        "static constexpr int8_t SMARTMED_CENTROIDS_INT8[SMARTMED_CENTROID_COUNT][SMARTMED_FEATURE_COUNT] = {",
    ]
    for center in centers:
        lines.append("    {" + ", ".join(str(int(v)) for v in center) + "},")
    lines += [
        "};",
        f"static constexpr int32_t SMARTMED_ANOMALY_THRESHOLD = {model['anomaly_threshold_int32']};",
        f"static constexpr float SMARTMED_SAMPLE_INTERVAL_SECONDS = {model['sampling_interval_seconds']:.1f}f;",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def _write_metrics_markdown(m: dict, path: Path) -> None:
    cm = m["confusion_matrix"]
    def pct(x: float) -> str:
        return f"{100*x:.2f}%"
    lines = [
        "# Wyniki ewaluacji modelu Edge AI", "",
        "> Wyniki uzyskano na zbiorze wygenerowanym przez symulator Smart-Med. Nie są to pomiary z fizycznego ESP32 ani z rzeczywistego szpitala.", "",
        "## Podział danych", "",
        f"- Trening (wyłącznie normalna praca): **{m['train_samples_normal_only']}** próbek.",
        f"- Walidacja (wyłącznie normalna praca): **{m['validation_samples_normal_only']}** próbek.",
        f"- Kalibracja progu (osobny, ciągły przebieg normalnej pracy): **{m['threshold_calibration_samples']}** próbek.",
        f"- Test: **{m['test_samples']}** próbek, w tym {m['test_normal_samples']} normalnych i {m['test_anomaly_samples']} anomalnych.", "",
        "## Metryki", "",
        "| Metryka | Wynik |", "|---|---:|",
        f"| Accuracy | {pct(m['accuracy'])} |",
        f"| Detection Rate (sample-level) | {pct(m['detection_rate_sample_level'])} |",
        f"| False Positive Rate | {pct(m['false_positive_rate'])} |",
        f"| False Positive Rate na zbiorze walidacyjnym | {pct(m['validation_false_positive_rate'])} |",
        f"| Fałszywe alarmy przy normalnej pracy | {m['false_alarms_per_day_normal_operation']:.1f} na dobę |",
        f"| Precision | {pct(m['precision'])} |",
        f"| F1-score | {pct(m['f1_score'])} |",
        f"| Detection Rate (episode-level) | {pct(m['episode_detection_rate'])} |",
        f"| Średnia latencja wykrycia (wykryte epizody) | {m['mean_detection_latency_seconds_detected_episodes_only']} s |", "",
        "### Macierz pomyłek", "",
        f"- TP: {cm['TP']}; TN: {cm['TN']}; FP: {cm['FP']}; FN: {cm['FN']}.", "",
        "### Wyniki według scenariusza", "",
        "| Scenariusz | Epizody wykryte | Detection Rate | Średnia latencja |", "|---|---:|---:|---:|",
    ]
    for name, row in m["per_scenario"].items():
        latency = "—" if row["mean_detection_latency_seconds"] is None else f"{row['mean_detection_latency_seconds']:.2f} s"
        lines.append(f"| {name} | {row['detected_episodes']}/{row['episodes']} | {pct(row['episode_detection_rate'])} | {latency} |")
    lines += ["", "## Interpretacja", "", 
        "- Detection Rate określa odsetek oznaczonych próbek anomalii, które model zaklasyfikował jako anomalię.",
        "- False Positive Rate określa odsetek normalnych próbek błędnie oznaczonych jako anomalia.",
        f"- Fałszywe alarmy na dobę policzono na {m['false_alarm_test_days']} symulowanych dobach normalnej pracy; alarm kończy się po 3 normalnych próbkach z rzędu, tak jak w kontenerze ai-guard.",
        "- Latencja jest liczona od pierwszej próbki scenariusza anomalii do pierwszego alarmu; próbki są generowane co 2 sekundy.",
        "- Wartości są wynikiem deterministycznego eksperymentu symulacyjnego. Przed zastosowaniem w obiekcie trzeba zebrać dane z urządzeń, sprawdzić progi i przeprowadzić testy na docelowym ESP32.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def _plot_scores(rows: list[dict[str, str]], scores: np.ndarray, threshold: int, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = ["normal", "door_open", "fan_failure", "humidifier_failure", "spoofed_pressure"]
    # Fault scenarios show only samples labelled as anomalous; the normal part of those
    # episodes would otherwise dominate the box and hide the detected fault.
    groups = [[float(scores[i]) for i, row in enumerate(rows)
               if row["scenario"] == name and (name == "normal" or row["label"] == "1")] for name in names]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.boxplot(groups, tick_labels=names)
    ax.axhline(threshold, linestyle="--", label=f"Próg alarmu = {threshold}")
    ax.set_ylabel("Odległość od najbliższego centroidu (INT32)")
    ax.set_title("Wynik detekcji K-means według scenariusza")
    ax.tick_params(axis="x", rotation=15)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)

"""Train the three models, evaluate them and export the INT8 versions.

K-means (here)              : is this a typical state of the room?
Correlation network         : do the four sensors agree with each other? (correlation.py)
Event network               : which attack or failure is it? (events.py)
A sample is an anomaly when either of the first two says so; the third one only names it.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.cluster import KMeans

from .correlation import CorrelationNetwork
from .dataset import DT_SECONDS, FEATURES, RAW_FEATURES, SCENARIOS, features, long_normal_features
from .events import SESSIONS, TEST_SEED, TEST_SESSIONS, TRAINING_SEED, EventNetwork, inputs, labelled_set
from .lab_room import EVENTS

# INT8 range relative to the largest normal value. With 1.0, every stronger deviation
# is clipped to 127 and a real fault can score below the alarm threshold.
QUANT_HEADROOM = 2.0
# A sample arrives every 2 s (43 200 per day), so a 99th percentile threshold would mean
# hundreds of false alarms a day. 99.995 for each model (two samples a day) needs a long run:
# 200 000 samples = 4.6 days.
THRESHOLD_QUANTILE = 0.99995
CALIBRATION_SAMPLES = 200_000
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


def _quality(predictions: np.ndarray, y_true: np.ndarray) -> dict[str, float]:
    tp = int(np.sum((y_true == 1) & predictions))
    tn = int(np.sum((y_true == 0) & ~predictions))
    fp = int(np.sum((y_true == 0) & predictions))
    fn = int(np.sum((y_true == 1) & ~predictions))
    recall, precision = tp / max(tp + fn, 1), tp / max(tp + fp, 1)
    return {
        "confusion_matrix": {"TP": tp, "TN": tn, "FP": fp, "FN": fn},
        "accuracy": (tp + tn) / max(len(y_true), 1),
        "detection_rate_sample_level": recall,
        "false_positive_rate": fp / max(fp + tn, 1),
        "precision": precision,
        "f1_score": 2 * precision * recall / max(precision + recall, 1e-12),
    }


def _naming(found: np.ndarray, truth: np.ndarray) -> dict[str, Any]:
    """Quality of the event network on samples that are already known to be anomalies."""
    hits = (found & truth).sum(axis=0)
    return {
        "samples": len(truth),
        "all_events_right": float((found == truth).all(axis=1).mean()),
        "per_event": {event: {"recall": float(h / max(t, 1)), "precision": float(h / max(f, 1))}
                      for event, h, t, f in zip(EVENTS, hits, truth.sum(axis=0), found.sum(axis=0))},
    }


def train_and_evaluate(data_dir: Path, model_dir: Path, reports_dir: Path) -> dict[str, Any]:
    train_rows = _read_csv(data_dir / "train_normal.csv")
    setpoint_rows = _read_csv(data_dir / "train_setpoints.csv")
    val_rows = _read_csv(data_dir / "validation_normal.csv")
    test_rows = _read_csv(data_dir / "test_labeled.csv")
    if not train_rows or not setpoint_rows or not val_rows or not test_rows:
        raise RuntimeError("Dataset files are empty. Run dataset generation first.")
    if any(int(r["label"]) != 0 for r in train_rows + setpoint_rows + val_rows):
        raise RuntimeError("Training and validation sets must contain normal samples only.")

    raw = len(RAW_FEATURES)
    x_train, x_val, x_test = _matrix(train_rows), _matrix(val_rows), _matrix(test_rows)
    calibration = long_normal_features(CALIBRATION_SEED, CALIBRATION_SAMPLES)
    samples_per_day = int(24 * 3600 / DT_SECONDS)
    long_run = long_normal_features(FALSE_ALARM_SEED, FALSE_ALARM_DAYS * samples_per_day)

    # Model 1: K-means on the usual set point (values and changes).
    mean, std = x_train.mean(axis=0), x_train.std(axis=0)
    std[std < 1e-9] = 1.0
    z_train = (x_train - mean) / std
    kmeans = KMeans(n_clusters=3, random_state=42, n_init=10, max_iter=300)
    kmeans.fit(z_train)  # strictly normal-only training
    # Symmetric per-tensor int8 quantization calibrated from the normal training set.
    q_scale = max(QUANT_HEADROOM * float(np.max(np.abs(z_train))) / 127.0, 1e-6)
    centers_q = _quantize(kmeans.cluster_centers_, q_scale)

    def distance(x: np.ndarray) -> np.ndarray:
        return _scores(_quantize((x - mean) / std, q_scale), centers_q)

    def distance_float(x: np.ndarray) -> np.ndarray:
        return (kmeans.transform((x - mean) / std) ** 2).min(axis=1)

    threshold = int(np.ceil(np.quantile(distance(calibration), THRESHOLD_QUANTILE)))
    threshold_float = float(np.quantile(distance_float(calibration), THRESHOLD_QUANTILE))

    # Model 2: correlation network on the usual set point and the commissioning run.
    network = CorrelationNetwork(np.vstack([x_train, _matrix(setpoint_rows)])[:, :raw])
    network.calibrate(calibration[:, :raw], THRESHOLD_QUANTILE)

    def detectors(x: np.ndarray) -> dict[str, np.ndarray]:
        state, relation = distance(x) > threshold, network.scores(x[:, :raw]) > 1
        return {"kmeans": state, "correlation": relation, "both": state | relation}

    # Model 3: event network on simulated rooms with attacks and failures. Tested on other rooms.
    normal = calibration[:, :raw].mean(axis=0)

    def judge(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return detectors(features(values))["both"], network.errors(values)

    events = EventNetwork(*labelled_set(TRAINING_SEED, SESSIONS, judge, normal), normal)
    x_events, y_events, _ = labelled_set(TEST_SEED, TEST_SESSIONS, judge, normal)

    y_true = np.asarray([int(r["label"]) for r in test_rows], dtype=np.int8)
    scenarios = np.asarray([r["scenario"] for r in test_rows])
    test_scores, test_relation = distance(x_test), network.scores(x_test[:, :raw])
    test_detected, quiet = detectors(x_test), detectors(long_run)
    predictions = test_detected["both"]
    comparison = {name: {
        "detection_rate": float(np.mean(found[y_true == 1])),
        "false_positive_rate": float(np.mean(found[y_true == 0])),
        "false_alarms_per_day": _alarm_episodes(quiet[name]) / FALSE_ALARM_DAYS,
        "per_scenario": {s: float(np.mean(found[(y_true == 1) & (scenarios == s)])) for s in SCENARIOS},
    } for name, found in test_detected.items()}

    sizes = network.size_bytes()
    # The same thresholds quantile in both versions, so only the number format differs.
    float_scores = network.scores(x_test[:, :raw], quantized=False)
    float_limit = np.quantile(network.scores(calibration[:, :raw], quantized=False), THRESHOLD_QUANTILE)
    quantization = {
        "kmeans": {
            "float32_bytes": 4 * kmeans.cluster_centers_.size, "int8_bytes": int(centers_q.size),
            "float32": _quality(distance_float(x_test) > threshold_float, y_true),
            "int8": _quality(test_detected["kmeans"], y_true),
        },
        "correlation": {
            "float32_bytes": sizes["float32"], "int8_bytes": sizes["int8"],
            "float32": _quality(float_scores > float_limit, y_true),
            "int8": _quality(test_detected["correlation"], y_true),
        },
        "events": {**{f"{kind}_bytes": size for kind, size in events.size_bytes().items()},
                   **{kind: _naming(events.scores(x_events, kind == "int8") > 0, y_events)
                      for kind in ("float32", "int8")}},
    }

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
        hits = [int(test_rows[i]["sample_index"]) for i in indices
                if int(test_rows[i]["sample_index"]) >= onset and predictions[i]]
        delay = (hits[0] - onset) * DT_SECONDS if hits else None
        item = {"episode_id": episode_id, "scenario": scenario, "detected": bool(hits), "latency_seconds": delay}
        episode_stats.append(item)
        by_scenario.setdefault(scenario, []).append(item)
    episode_detection_rate = sum(x["detected"] for x in episode_stats) / max(len(episode_stats), 1)
    observed_latencies = [x["latency_seconds"] for x in episode_stats if x["detected"]]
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
    network.export(model_dir / "correlation_int8.json", calibration[:, :raw], calibration[:, raw:], THRESHOLD_QUANTILE)
    events.export(model_dir / "events_int8.json")

    recognized = np.zeros((len(test_rows), len(EVENTS)), dtype=bool)
    for indices in grouped.values():
        values = x_test[indices, :raw]
        recognized[indices] = events.scores(inputs(values, normal, network.errors(values))) > 0

    with (reports_dir / "test_predictions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["timestamp", "episode_id", "scenario", "sample_index", "label", "prediction",
                         "int32_distance", "correlation_score", "recognized_events"])
        for row, predicted, score, relation, names in zip(test_rows, predictions, test_scores, test_relation, recognized):
            writer.writerow([row["timestamp"], row["episode_id"], row["scenario"], row["sample_index"], row["label"],
                             int(predicted), score, f"{relation:.6f}",
                             " ".join(event for event, found in zip(EVENTS, names) if found and predicted)])

    per_scenario = {}
    for scenario, items in by_scenario.items():
        lats = [x["latency_seconds"] for x in items if x["detected"]]
        per_scenario[scenario] = {
            "episodes": len(items),
            "detected_episodes": len(lats),
            "episode_detection_rate": len(lats) / len(items),
            "mean_detection_latency_seconds": float(np.mean(lats)) if lats else None,
        }

    normal_values = calibration[:, :raw]
    metrics = {
        "dataset_note": "Metrics are from reproducible simulator-generated data; they are not real-hospital or physical-ESP32 measurements.",
        "train_samples_normal_only": len(train_rows),
        "train_samples_other_setpoints": len(setpoint_rows),
        "validation_samples_normal_only": len(val_rows),
        "test_samples": len(test_rows),
        "test_anomaly_samples": int(np.sum(y_true)),
        "test_normal_samples": int(len(y_true) - np.sum(y_true)),
        **_quality(predictions, y_true),
        "episode_detection_rate": episode_detection_rate,
        "mean_detection_latency_seconds_detected_episodes_only": mean_latency,
        "sampling_interval_seconds": DT_SECONDS,
        "threshold_int32": threshold,
        "threshold_quantile": THRESHOLD_QUANTILE,
        "threshold_calibration_samples": CALIBRATION_SAMPLES,
        "validation_false_positive_rate": float(np.mean(detectors(x_val)["both"])),
        "false_alarms_per_day_normal_operation": comparison["both"]["false_alarms_per_day"],
        "false_alarm_test_days": FALSE_ALARM_DAYS,
        "comparison": comparison,
        "quantization": quantization,
        "sensor_correlation": np.corrcoef(normal_values.T).round(3).tolist(),
        "network_influence": network.influence(normal_values).round(3).tolist(),
        "network_error_limits": dict(zip(RAW_FEATURES, network.limits.round(3).tolist())),
        "event_network": {"training_rooms": SESSIONS, "training_samples": events.samples, "test_rooms": TEST_SESSIONS,
                          **quantization["events"]["int8"]},
        "per_scenario": per_scenario,
        "episodes": episode_stats,
    }
    (reports_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    _write_metrics_markdown(metrics, reports_dir / "metrics.md")
    _plot_scores(scenarios, y_true, test_scores / threshold, test_relation, reports_dir / "anomaly_scores.png")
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


SCENARIO_NAMES = {
    "atk_dp": "Atak: Δp ok. 0 Pa",
    "atk_flow": "Atak: nawiew −1000 m³/h",
    "atk_rh": "Atak: wilgotność +15%",
    "sensor1000": "Atak: temperatura 1000°C",
    "sensor35": "Atak: temperatura 35°C",
    "sensor_bias": "Atak: temperatura +1,2°C",
    "f_fan": "Awaria wentylatora",
    "f_filter": "Zatkany filtr HEPA",
    "f_cooling": "Awaria chłodnicy",
    "f_heating": "Awaria nagrzewnicy",
    "f_window": "Otwarte okno",
    "hidden_airflow_drop": "Atak: nawiew spada o 8%, napastnik podaje stare Δp",
}
EVENT_NAMES = {
    "false_dp_pa": "Fałszywe Δp", "false_t_c": "Fałszywa temperatura", "false_rh_pct": "Fałszywa wilgotność",
    "false_flow_m3h": "Fałszywy nawiew", "f_fan": "Awaria wentylatora", "f_filter": "Zatkany filtr HEPA",
    "f_cooling": "Awaria chłodnicy", "f_heating": "Awaria nagrzewnicy", "f_window": "Otwarte okno",
    "mode_standby": "Tryb dyżurny", "mode_septic_negative": "Tryb septyczny",
}


def _write_metrics_markdown(m: dict, path: Path) -> None:
    cm, compared = m["confusion_matrix"], m["comparison"]

    def pct(x: float, digits: int = 1) -> str:
        return f"{100 * x:.{digits}f}%"

    lines = [
        "# Wyniki ewaluacji modeli Edge AI", "",
        "> Wyniki uzyskano na danych z symulatora Smart-Med. Nie są to pomiary z fizycznego ESP32 ani z rzeczywistego szpitala.", "",
        "## Podział danych", "",
        f"- Trening, zwykłe nastawy (tylko normalna praca): **{m['train_samples_normal_only']}** próbek.",
        f"- Trening sieci korelacji, różne nastawy temperatury i nawiewu (tylko normalna praca): **{m['train_samples_other_setpoints']}** próbek.",
        f"- Trening sieci zdarzeń: **{m['event_network']['training_samples']}** próbek z {m['event_network']['training_rooms']} symulowanych sal z atakami, awariami i zmianami trybu (w pamięci, bez zapisu do CSV).",
        f"- Walidacja (tylko normalna praca): **{m['validation_samples_normal_only']}** próbek.",
        f"- Kalibracja progów (osobny, ciągły przebieg normalnej pracy): **{m['threshold_calibration_samples']}** próbek.",
        f"- Test: **{m['test_samples']}** próbek, w tym {m['test_normal_samples']} normalnych i {m['test_anomaly_samples']} anomalnych.", "",
        "## Co daje sieć korelacji", "",
        "Odsetek wykrytych próbek anomalii (Detection Rate):", "",
        "| Zdarzenie | Sam K-means | Sama sieć korelacji | Razem |", "|---|---:|---:|---:|",
    ]
    for s in SCENARIOS:
        lines.append(f"| {SCENARIO_NAMES[s]} | " + " | ".join(
            pct(compared[k]["per_scenario"][s]) for k in ("kmeans", "correlation", "both")) + " |")
    for name, key, digits in (("**Wszystkie anomalie**", "detection_rate", 1), ("False Positive Rate", "false_positive_rate", 2)):
        lines.append(f"| {name} | " + " | ".join(
            pct(compared[k][key], digits) for k in ("kmeans", "correlation", "both")) + " |")
    lines.append("| Fałszywe alarmy na dobę | " + " | ".join(
        f"{compared[k]['false_alarms_per_day']:.1f}" for k in ("kmeans", "correlation", "both")) + " |")
    lines += [
        "", "Przy awarii wentylatora, filtra i nagrzewnicy sieć korelacji prawie milczy i tak ma być: czujniki zmieniły się razem, więc mówią prawdę.",
        "Filtr, chłodnica i nagrzewnica psują salę powoli, więc pierwsze próbki awarii są jeszcze w normie i obniżają wynik.", "",
        "## Wykrywanie: K-means i sieć korelacji razem", "",
        "| Metryka | Wynik |", "|---|---:|",
        f"| Accuracy | {pct(m['accuracy'], 2)} |",
        f"| Detection Rate (sample-level) | {pct(m['detection_rate_sample_level'], 2)} |",
        f"| False Positive Rate | {pct(m['false_positive_rate'], 2)} |",
        f"| False Positive Rate na zbiorze walidacyjnym | {pct(m['validation_false_positive_rate'], 2)} |",
        f"| Fałszywe alarmy przy normalnej pracy | {m['false_alarms_per_day_normal_operation']:.1f} na dobę |",
        f"| Precision | {pct(m['precision'], 2)} |",
        f"| F1-score | {pct(m['f1_score'], 2)} |",
        f"| Detection Rate (episode-level) | {pct(m['episode_detection_rate'], 2)} |",
        f"| Średnia latencja wykrycia (wykryte epizody) | {m['mean_detection_latency_seconds_detected_episodes_only']:.2f} s |", "",
        f"Macierz pomyłek: TP = {cm['TP']}, TN = {cm['TN']}, FP = {cm['FP']}, FN = {cm['FN']}.", "",
        "| Zdarzenie | Epizody wykryte | Średnia latencja |", "|---|---:|---:|",
    ]
    for name, row in m["per_scenario"].items():
        latency = "—" if row["mean_detection_latency_seconds"] is None else f"{row['mean_detection_latency_seconds']:.1f} s"
        lines.append(f"| {SCENARIO_NAMES[name]} | {row['detected_episodes']}/{row['episodes']} | {latency} |")
    e = m["event_network"]
    lines += ["", "## Czy sieć zdarzeń dobrze nazywa anomalie", "",
              f"{e['samples']} anomalnych próbek z {e['test_rooms']} innych symulowanych sal, w tym nakładające się ataki i awarie. "
              f"Komplet nazw jest poprawny w **{pct(e['all_events_right'])}** próbek.", "",
              "| Zdarzenie | Rozpoznane (recall) | Trafne (precision) |", "|---|---:|---:|"]
    for event, q in e["per_event"].items():
        lines.append(f"| {EVENT_NAMES[event]} | {pct(q['recall'])} | {pct(q['precision'])} |")
    lines += ["", "To wynik pojedynczych próbek. Strażnik zgłasza alarm dopiero po potwierdzeniu, więc myli się rzadziej: zob. `diagnosis.md`."]
    lines += ["", "## Czego nauczyła się sieć korelacji", "",
              "O ile zmienia się przewidywanie czujnika w wierszu, gdy czujnik w kolumnie zmieni się o swój typowy rozrzut:", "",
              "| Przewiduje | z Δp | z temperatury | z wilgotności | z nawiewu |", "|---|---:|---:|---:|---:|"]
    for i, name in enumerate(("Δp", "Temperatura", "Wilgotność", "Nawiew")):
        lines.append(f"| {name} | " + " | ".join(
            "–" if i == j else f"{v:+.2f}" for j, v in enumerate(m["network_influence"][i])) + " |")
    lines += ["", "## Kwantyzacja: float32 i INT8", "",
              "| Model | Format | Wagi | Detection Rate | False Positive Rate |", "|---|---|---:|---:|---:|"]
    for key, name in (("kmeans", "K-means"), ("correlation", "Sieć korelacji")):
        for kind in ("float32", "int8"):
            q = m["quantization"][key]
            lines.append(f"| {name} | {kind.upper() if kind == 'int8' else kind} | {q[kind + '_bytes']} B | "
                         f"{pct(q[kind]['detection_rate_sample_level'], 2)} | {pct(q[kind]['false_positive_rate'], 2)} |")
    lines += ["", "| Model | Format | Wagi | Poprawny komplet nazw |", "|---|---|---:|---:|"]
    for kind in ("float32", "int8"):
        q = m["quantization"]["events"]
        lines.append(f"| Sieć zdarzeń | {kind.upper() if kind == 'int8' else kind} | {q[kind + '_bytes']} B | "
                     f"{pct(q[kind]['all_events_right'], 2)} |")
    lines += ["", "W wagach INT8 sieci liczone są też przesunięcia (bias) w INT32.", "",
              "## Interpretacja", "",
              "- Detection Rate to odsetek próbek anomalii, które model uznał za anomalię; False Positive Rate to odsetek normalnych próbek uznanych za anomalię.",
              f"- Fałszywe alarmy na dobę policzono na {m['false_alarm_test_days']} symulowanych dobach normalnej pracy; alarm kończy się po 3 normalnych próbkach z rzędu, tak jak w kontenerze ai-guard.",
              "- Latencja jest liczona od pierwszej próbki anomalii do pierwszego wykrycia; próbki są co 2 sekundy.",
              "- To deterministyczny eksperyment na symulatorze. Przed zastosowaniem w obiekcie trzeba zebrać dane z prawdziwych urządzeń i nauczyć modele od nowa.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def _plot_scores(scenarios: np.ndarray, labels: np.ndarray, state: np.ndarray, relation: np.ndarray, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = ["normal"] + SCENARIOS
    ticks = ["normalna\npraca", "Δp 0 Pa", "nawiew\n−1000", "RH +15%", "1000°C", "35°C", "+1,2°C",
             "wentylator", "filtr", "chłodnica", "nagrzewnica", "okno", "ukryty spadek\nnawiewu"]
    fig, axes = plt.subplots(2, 1, figsize=(13, 7), sharex=True)
    for ax, scores, title in ((axes[0], state, "K-means: czy stan sali jest typowy?"),
                              (axes[1], relation, "Sieć korelacji: czy czujniki do siebie pasują?")):
        # Attacks and failures show only samples from the moment they start.
        ax.boxplot([scores[(scenarios == n) & (labels == (n != "normal"))] for n in names], tick_labels=ticks, sym=".")
        ax.axhline(1, linestyle="--", color="tab:red", label="próg alarmu")
        ax.set_yscale("log")
        ax.set_ylabel("wynik / próg")
        ax.set_title(title)
        ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)

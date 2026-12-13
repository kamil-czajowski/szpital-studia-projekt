"""Train the event network and quantize it to INT8: which attack or failure is it?

Unlike the other two models it learns from labelled examples: simulated rooms with the attacks,
failures and mode changes of the simulator panel (lab_room.event_session). Only samples that the
other two models call an anomaly are used, because only then the guard asks this network.
"""
from __future__ import annotations

import json
import random
import warnings
from pathlib import Path

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.neural_network import MLPClassifier

from .lab_room import EVENTS, METRICS, event_session

LAGS = [1, 2, 3, 5, 10, 20, 30]  # samples: from 2 s to 60 s back
HIDDEN = (64, 64, 32)
SESSIONS, TEST_SESSIONS = 16_000, 1000
TRAINING_SEED, TEST_SEED = 20261215, 20261216
# One INT8 step of the inputs. Anything further than 127 steps is clipped: it is "far off" anyway.
INPUT_STEP = np.array([0.2, 0.06, 0.2, 14.0])
ERROR_STEP = 0.1  # of the limit of the correlation network
# Alarms are named in the first samples, and an attack is short next to a failure: both count more.
FIRST_SAMPLES, FIRST_SAMPLES_WEIGHT, ATTACK_WEIGHT = 3, 6, 2


def _rint(x) -> np.ndarray:
    return np.rint(x).astype(np.int64)


def inputs(values: np.ndarray, normal: np.ndarray, errors: np.ndarray) -> np.ndarray:
    """INT8 inputs for every sample of one continuous run (same as guard/events.py)."""
    index = np.arange(len(values))
    parts = [(values - normal) / INPUT_STEP]
    parts += [(values - values[np.maximum(index - lag, 0)]) / INPUT_STEP for lag in LAGS]
    return np.clip(np.rint(np.hstack([*parts, errors / ERROR_STEP])), -127, 127)


def labelled_set(seed: int, sessions: int, judge, normal: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """judge(values) -> (is it an anomaly, errors of the correlation network) for every sample.
    Returns inputs, labels and a mask of the first samples after something started."""
    random.seed(seed)
    xs, ys, firsts = [], [], []
    for _ in range(sessions):
        values, truth = event_session()
        skipped = random.choice((0, 0, 0, random.randint(0, len(values) // 2)))  # the guard may start in the middle
        values = np.asarray(values[skipped:])
        y = np.array([[event in now for event in EVENTS] for now in truth[skipped:]])
        anomaly, errors = judge(values)
        first = np.zeros(len(y), dtype=bool)
        for i in np.flatnonzero(np.any(y[1:] & ~y[:-1], axis=1)) + 1:
            first[i:i + FIRST_SAMPLES] = True
        xs.append(inputs(values, normal, errors)[anomaly])
        ys.append(y[anomaly])
        firsts.append(first[anomaly])
    return np.vstack(xs), np.vstack(ys), np.concatenate(firsts)


class EventNetwork:
    def __init__(self, x: np.ndarray, y: np.ndarray, first: np.ndarray, normal: np.ndarray):
        self.normal, self.samples = normal, len(x)
        attack = y[:, [event.startswith("false_") for event in EVENTS]].any(axis=1)
        repeat = np.where(first, FIRST_SAMPLES_WEIGHT, np.where(attack, ATTACK_WEIGHT, 1))
        inputs_, labels = np.repeat(x, repeat, axis=0) / 127, np.repeat(y, repeat, axis=0).astype(int)
        net = MLPClassifier(hidden_layer_sizes=HIDDEN, activation="relu", solver="adam", alpha=1e-4, batch_size=512,
                            random_state=42, warm_start=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)  # a fixed number of epochs on purpose
            for rate, epochs in ((2e-3, 25), (3e-4, 10)):  # the smaller steps at the end smooth the result out
                net.set_params(learning_rate_init=rate, max_iter=epochs).fit(inputs_, labels)
        self.float = list(zip(net.coefs_, net.intercepts_))
        # INT8, one scale per neuron. The scale of the inputs is folded into the weights.
        self.layers, values, scale = [], x / 127, np.full(x.shape[1], 1 / 127)
        for i, (w, b) in enumerate(self.float):
            w = w * scale[:, None]
            step = np.maximum(np.abs(w).max(axis=0), 1e-12) / 127
            values = np.maximum(0, values @ self.float[i][0] + b)
            scale = np.maximum(values.max(axis=0), 1e-9) / 127
            self.layers.append({"weights": _rint(w / step), "bias": _rint(b / step), "step": step,
                                "multiplier": step / scale})

    def scores(self, x: np.ndarray, quantized: bool = True) -> np.ndarray:
        """Above 0 = this event is going on (probability above 50%)."""
        if not quantized:
            x = x / 127
            for w, b in self.float[:-1]:
                x = np.maximum(0, x @ w + b)
            return x @ self.float[-1][0] + self.float[-1][1]
        for layer in self.layers[:-1]:
            x = np.minimum(127, np.rint(np.maximum(0, x @ layer["weights"] + layer["bias"]) * layer["multiplier"]))
        return (x @ self.layers[-1]["weights"] + self.layers[-1]["bias"]) * self.layers[-1]["step"]

    def export(self, path: Path) -> None:
        def named(layer, last) -> dict:
            return {"weights": layer["weights"].T.tolist(), "bias": layer["bias"].tolist(),
                    **({"scale": layer["step"].tolist()} if last else {"multiplier": layer["multiplier"].tolist()})}
        sizes = "-".join(map(str, (len(self.layers[0]["weights"]), *HIDDEN, len(EVENTS))))
        path.write_text(json.dumps({
            "model": "Smart-Med event network",
            "algorithm": f"{sizes} ReLU network, one sigmoid output per event",
            "quantization": "INT8 inputs, weights and activations; INT32 accumulators and biases",
            "metrics": METRICS, "events": EVENTS, "lags": LAGS, "training_samples": self.samples,
            "normal": self.normal.tolist(), "input_step": INPUT_STEP.tolist(), "error_step": ERROR_STEP,
            "hidden_layers": [named(layer, False) for layer in self.layers[:-1]],
            "output_layer": named(self.layers[-1], True),
        }), encoding="utf-8")

    def size_bytes(self) -> dict[str, int]:
        weights = sum(layer["weights"].size for layer in self.layers)
        biases = sum(layer["bias"].size for layer in self.layers)
        return {"float32": 4 * (weights + biases), "int8": weights + 4 * biases}

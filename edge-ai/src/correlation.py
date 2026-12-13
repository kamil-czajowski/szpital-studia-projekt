"""Train the correlation network and quantize it to INT8.

One small network per sensor predicts it from the other three (3 -> 8 ReLU -> 1). It is trained
only on normal operation: the usual set point and a commissioning run at different set points.
The container runs the result with guard/correlation.py, which must give the same numbers.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.neural_network import MLPRegressor

from .dataset import RAW_FEATURES

HIDDEN = 8
INPUT_HEADROOM = 1.3  # INT8 range relative to the widest normal value, so a real fault still fits


def _rint(x) -> np.ndarray:
    return np.rint(x).astype(np.int64)


class CorrelationNetwork:
    def __init__(self, x: np.ndarray):
        """x: normal samples, columns as in RAW_FEATURES."""
        low, high = x.min(axis=0), x.max(axis=0)
        self.center = (low + high) / 2
        self.scale = INPUT_HEADROOM * (high - low) / 2 / 127
        self.nets = [self._train(x, i) for i in range(len(RAW_FEATURES))]
        self.limits = np.ones(len(RAW_FEATURES))

    def _others(self, i: int) -> list[int]:
        return [j for j in range(len(RAW_FEATURES)) if j != i]

    def _train(self, x: np.ndarray, i: int) -> dict:
        inputs = (x[:, self._others(i)] - self.center[self._others(i)]) / (127 * self.scale[self._others(i)])
        mean, std = x[:, i].mean(), x[:, i].std()
        net = MLPRegressor(hidden_layer_sizes=(HIDDEN,), activation="relu", solver="lbfgs", alpha=1e-4,
                           max_iter=3000, random_state=42)
        net.fit(inputs, (x[:, i] - mean) / std)
        (w1, w2), (b1, b2) = net.coefs_, net.intercepts_
        s1 = np.abs(w1).max() / 127                          # INT8 weights of the hidden layer
        acc_scale = s1 / 127                                 # INT32 accumulator: weight scale * input scale
        hidden = np.maximum(0, inputs @ w1 + b1)
        sh = INPUT_HEADROOM * hidden.max() / 127             # INT8 output of the hidden layer
        s2 = np.abs(w2).max() / 127
        return {
            "float": (w1, b1, w2[:, 0], b2[0], mean, std),
            "w1": _rint(w1 / s1), "b1": _rint(b1 / acc_scale), "multiplier": float(acc_scale / sh),
            "w2": _rint(w2[:, 0] / s2), "b2": int(_rint(b2[0] / (s2 * sh))),
            "out_scale": float(s2 * sh * std), "out_center": float(mean),
        }

    def predict(self, x: np.ndarray, quantized: bool = True) -> np.ndarray:
        result = np.zeros_like(x, dtype=np.float64)
        for i, net in enumerate(self.nets):
            others = self._others(i)
            z = (x[:, others] - self.center[others]) / self.scale[others]
            if quantized:
                q = np.clip(np.rint(z), -127, 127)
                hidden = np.minimum(127, np.rint(np.maximum(0, q @ net["w1"] + net["b1"]) * net["multiplier"]))
                result[:, i] = (hidden @ net["w2"] + net["b2"]) * net["out_scale"] + net["out_center"]
            else:
                w1, b1, w2, b2, mean, std = net["float"]
                inputs = np.clip(z, -127, 127) / 127  # same range as INT8, only without rounding
                result[:, i] = (np.maximum(0, inputs @ w1 + b1) @ w2 + b2) * std + mean
        return result

    def errors(self, x: np.ndarray, quantized: bool = True) -> np.ndarray:
        """Signed prediction error of each sensor, relative to its limit."""
        return (x - self.predict(x, quantized)) / self.limits

    def scores(self, x: np.ndarray, quantized: bool = True) -> np.ndarray:
        """Largest prediction error in each sample; above 1 = sensors disagree."""
        return np.abs(self.errors(x, quantized)).max(axis=1)

    def calibrate(self, normal: np.ndarray, quantile: float) -> None:
        """Limits such that only (1 - quantile) of normal samples exceed any of them."""
        self.limits = np.sqrt(np.mean((normal - self.predict(normal)) ** 2, axis=0))  # typical error
        self.limits = self.limits * np.quantile(self.scores(normal), quantile)

    def influence(self, around: np.ndarray) -> np.ndarray:
        """How much prediction i moves when sensor j moves by its normal spread (in spreads of i)."""
        spread, base = around.std(axis=0), around.mean(axis=0)
        effect = np.zeros((len(RAW_FEATURES),) * 2)
        for j in range(len(RAW_FEATURES)):
            up, down = base.copy(), base.copy()
            up[j] += 2 * spread[j]
            down[j] -= 2 * spread[j]
            effect[:, j] = (self.predict(up[None])[0] - self.predict(down[None])[0]) / (4 * spread)
        return effect

    def export(self, path: Path, normal: np.ndarray, steps: np.ndarray, quantile: float) -> None:
        influence = self.influence(normal)
        mean = normal.mean(axis=0)
        limits = np.quantile(np.abs(normal - mean), quantile, axis=0), np.quantile(np.abs(steps), quantile, axis=0)
        def named(values) -> dict:
            return {m: float(v) for m, v in zip(RAW_FEATURES, values)}
        path.write_text(json.dumps({
            "model": "Smart-Med sensor correlation network",
            "algorithm": f"one 3-{HIDDEN}-1 ReLU network per sensor, predicts it from the other three",
            "quantization": "INT8 inputs, weights and activations; INT32 accumulators and biases",
            "metrics": RAW_FEATURES,
            "inputs": {m: {"center": float(c), "scale": float(s)}
                       for m, c, s in zip(RAW_FEATURES, self.center, self.scale)},
            "normal_mean": named(mean), "normal_range": named(limits[0]), "normal_step": named(limits[1]),
            "networks": {m: {
                "partner": RAW_FEATURES[int(np.abs(influence[i]).argmax())],
                "limit": float(self.limits[i]),
                "hidden_weights": net["w1"].T.tolist(), "hidden_bias": net["b1"].tolist(),
                "hidden_multiplier": net["multiplier"],
                "output_weights": net["w2"].tolist(), "output_bias": net["b2"],
                "output_scale": net["out_scale"], "output_center": net["out_center"],
            } for i, (m, net) in enumerate(zip(RAW_FEATURES, self.nets))},
        }, indent=1), encoding="utf-8")

    def size_bytes(self) -> dict[str, int]:
        weights = sum(net["w1"].size + net["w2"].size for net in self.nets)
        biases = sum(net["b1"].size + 1 for net in self.nets)
        return {"float32": 4 * (weights + biases), "int8": weights + 4 * biases}

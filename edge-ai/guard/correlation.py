"""Do the sensors agree with each other? A small INT8 neural network, learned from normal data.

There is one tiny network per sensor (3 inputs -> 8 ReLU -> 1 output). It predicts the sensor from
the other three. In a healthy room the prediction is close; when one sensor lies, it is not.
Nobody typed in "less airflow means less pressure": the network found it in the data.

Plain Python, no numpy, no network access. Same arithmetic as src/correlation.py (training).
"""
import json
from pathlib import Path


def _int8(x: float) -> int:
    return max(-127, min(127, round(x)))


class Correlation:
    def __init__(self, model_path: Path):
        model = json.loads(Path(model_path).read_text(encoding="utf-8"))
        self.metrics: list[str] = model["metrics"]
        self._inputs = model["inputs"]      # sensor -> {"center", "scale"} of the INT8 input
        self._networks = model["networks"]  # sensor -> weights of its network and the learned limit
        # Learned from normal operation: how far and how fast each sensor moves on its own.
        self.normal: dict[str, float] = model["normal_mean"]
        self.range: dict[str, float] = model["normal_range"]
        self.step: dict[str, float] = model["normal_step"]
        # Learned: which other sensor each one depends on the most.
        self.partner: dict[str, str] = {m: n["partner"] for m, n in self._networks.items()}

    def predict(self, sample: dict) -> dict[str, float]:
        """What each sensor should show, judging by the other three."""
        quantized = {m: _int8((sample[m] - i["center"]) / i["scale"]) for m, i in self._inputs.items()}
        expected = {}
        for metric, net in self._networks.items():
            x = [quantized[m] for m in self.metrics if m != metric]
            hidden = [
                min(127, round(max(0, sum(w * v for w, v in zip(weights, x)) + bias) * net["hidden_multiplier"]))
                for weights, bias in zip(net["hidden_weights"], net["hidden_bias"])
            ]
            total = sum(w * h for w, h in zip(net["output_weights"], hidden)) + net["output_bias"]
            expected[metric] = total * net["output_scale"] + net["output_center"]
        return expected

    def mismatch(self, sample: dict, expected: dict) -> dict[str, float]:
        """Prediction error relative to the learned limit; above 1 the sensor does not fit the others."""
        return {m: abs(sample[m] - expected[m]) / self._networks[m]["limit"] for m in self.metrics}

"""INT8 K-means inference in plain Python: no numpy, no network, no cloud.

Same arithmetic as src/model.py (training) and firmware/edge_ai_esp32/EdgeAIDetector.h.
"""
import json
from pathlib import Path


class Detector:
    def __init__(self, model_path: Path):
        model = json.loads(Path(model_path).read_text(encoding="utf-8"))
        self.metrics: list[str] = model["raw_features"]
        self.threshold: int = model["anomaly_threshold_int32"]
        self._mean = model["feature_mean"]
        self.normal = dict(zip(self.metrics, self._mean))  # learned typical values
        self._std = model["feature_std"]
        self._scale = model["input_quantization_scale"]
        self._centroids = model["centroids_int8"]

    def distance(self, values: list[float], previous: list[float] | None) -> int:
        """Squared INT8 distance to the nearest centroid; an anomaly is distance > threshold."""
        deltas = [v - p for v, p in zip(values, previous)] if previous else [0.0] * len(values)
        quantized = [
            max(-127, min(127, round((x - mean) / std / self._scale)))
            for x, mean, std in zip(values + deltas, self._mean, self._std)
        ]
        return min(sum((q - c) ** 2 for q, c in zip(quantized, centroid)) for centroid in self._centroids)

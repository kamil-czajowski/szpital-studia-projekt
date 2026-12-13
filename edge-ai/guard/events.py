"""Which event is it? A small INT8 neural network taught on the attacks and failures of our simulator.

It is asked only when one of the other two models (detector.py, correlation.py) found an anomaly.
Input: the 4 measurements compared with normal, with what they were from 2 to 60 s ago, and with
what the correlation network expected. Output: one score per event; several events may be
true at once, e.g. a failure hidden by an attack.

Plain Python, no numpy, no network access. Same arithmetic as src/events.py (training).
"""
import json
import math
from pathlib import Path


class EventNetwork:
    def __init__(self, model_path: Path):
        model = json.loads(Path(model_path).read_text(encoding="utf-8"))
        self.events: list[str] = model["events"]
        self.history: int = max(model["lags"]) + 1  # how many samples it looks at
        self._lags = model["lags"]
        self._normal, self._step, self._error_step = model["normal"], model["input_step"], model["error_step"]
        self._hidden, self._output = model["hidden_layers"], model["output_layer"]

    def probabilities(self, history: list[list[float]], errors: list[float]) -> dict[str, float]:
        """history: complete samples, the newest last (a short one is fine).
        errors: signed errors of the correlation network for the newest sample, relative to their limits."""
        now, last = history[-1], len(history) - 1
        x = [(v - n) / s for v, n, s in zip(now, self._normal, self._step)]
        for lag in self._lags:
            x += [(v - before) / s for v, before, s in zip(now, history[max(0, last - lag)], self._step)]
        x += [e / self._error_step for e in errors]
        x = [max(-127, min(127, round(v))) for v in x]
        for layer in self._hidden:
            x = [min(127, round(max(0, sum(w * v for w, v in zip(weights, x)) + bias) * multiplier))
                 for weights, bias, multiplier in zip(layer["weights"], layer["bias"], layer["multiplier"])]
        out = self._output
        scores = [(sum(w * v for w, v in zip(weights, x)) + bias) * scale
                  for weights, bias, scale in zip(out["weights"], out["bias"], out["scale"])]
        return {event: 1 / (1 + math.exp(-max(-60.0, min(60.0, s)))) for event, s in zip(self.events, scores)}

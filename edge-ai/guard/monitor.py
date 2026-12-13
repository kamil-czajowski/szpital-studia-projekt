"""Alarm logic of the guard: builds 4-channel samples from MQTT messages and raises alarms.

No MQTT and no clock in here (time is passed in), so it can be tested directly.
One Source = one gateway in one room, e.g. or1/gw-hvk-01.
"""
from collections import deque
from dataclasses import dataclass, field

from guard.correlation import Correlation
from guard.crosscheck import NAMES, UNITS, check
from guard.detector import Detector

NO_DATA_SECONDS = 10.0
NORMAL_SAMPLES_TO_CLEAR = 3
# A jump raises the alarm at once. Without a jump (slow drift, a value wobbling at the threshold)
# the same finding has to repeat in this many samples in a row.
SAMPLES_TO_CONFIRM = 3
# Broad engineering limits: a value outside them means a broken sensor, not a process fault.
PLAUSIBLE = {"dp_pa": (-100, 100), "t_c": (-10, 60), "rh_pct": (0, 100), "flow_m3h": (0, 10000)}

MAX_NUMBER = 1e9  # anything bigger (or NaN) is not a measurement at all

ANOMALY, MISMATCH, NO_DATA, BAD_VALUE, OLD_SEQ = "anomaly", "mismatch", "no_data", "bad_value", "old_seq"


@dataclass
class Source:
    name: str
    sample_seq: int | None = None
    sample: dict = field(default_factory=dict)
    last_seq: dict = field(default_factory=dict)
    previous: list[float] | None = None
    last_sample_at: float | None = None
    values: list[float] | None = None
    expected: dict[str, float] = field(default_factory=dict)  # what the other sensors imply
    distance: int | None = None
    samples: int = 0
    anomalies: int = 0
    seq_gaps: int = 0
    gap_seq: int | None = None
    alarms: dict = field(default_factory=dict)  # current alarm: key -> (cause, detail), first one first
    false_metrics: set = field(default_factory=set)  # measurements not trusted during the current alarm
    explained: set = field(default_factory=set)      # measurements the current alarm already accounts for
    doubtful: set = field(default_factory=set)       # measurements the network does not rely on now
    normal_in_row: int = 0
    slow: tuple = (None, 0)  # (finding without a jump, how many samples in a row)
    scores: deque = field(default_factory=lambda: deque(maxlen=150))  # (K-means, correlation), alarm > 1


class Monitor:
    """on_event(event) gets dicts with "type": "score", "alarm", "clear" or "gap"."""

    def __init__(self, detector: Detector, correlation: Correlation, on_event):
        self.detector = detector
        self.correlation = correlation
        self.on_event = on_event
        self.sources: dict[str, Source] = {}

    def message(self, name: str, metric: str, payload: dict, now: float) -> None:
        if metric not in self.detector.metrics:
            return
        src = self.sources.setdefault(name, Source(name))
        value, seq = payload.get("v"), payload.get("seq")
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= MAX_NUMBER
        if not is_number or payload.get("q") != "good" or not isinstance(seq, int) or isinstance(seq, bool):
            return self._raise(src, BAD_VALUE, f"{metric}={value!r} q={payload.get('q')!r} seq={seq!r}")
        low, high = PLAUSIBLE[metric]
        if not low <= value <= high:
            # Alarm at once; the full sample is still compared with the other sensors below.
            self._raise(src, BAD_VALUE, f"{NAMES[metric]} {value:g} {UNITS[metric]}, możliwy zakres od {low} do {high}")

        last = src.last_seq.get(metric)
        if last is not None and seq <= last:
            # Replayed or injected message. It never reaches the model and does not move the counter.
            return self._raise(src, OLD_SEQ, f"{metric}: seq={seq} po seq={last}")
        if last is not None and seq > last + 1 and seq != src.gap_seq:  # once per cycle, not per metric
            src.gap_seq = seq
            src.seq_gaps += 1
            self.on_event({"type": "gap", "source": name, "detail": f"{metric}: seq {last} -> {seq}"})
        src.last_seq[metric] = seq

        if seq != src.sample_seq:
            src.sample_seq, src.sample = seq, {}
        src.sample[metric] = float(value)
        if len(src.sample) == len(self.detector.metrics):
            self._evaluate(src, {m: src.sample[m] for m in self.detector.metrics}, seq, payload.get("ts"), now)

    def tick(self, now: float) -> None:
        """Call about once a second: silence is an alarm too."""
        for src in self.sources.values():
            if src.last_sample_at is not None and now - src.last_sample_at > NO_DATA_SECONDS:
                self._raise(src, NO_DATA, f"brak kompletnej próbki od ponad {NO_DATA_SECONDS:.0f} s")
                # After a break the gateway may have restarted: new seq, no delta across the gap.
                src.last_sample_at, src.previous, src.last_seq = None, None, {}

    def _evaluate(self, src: Source, sample: dict, seq: int, ts, now: float) -> None:
        values = [sample[m] for m in self.detector.metrics]
        before, previous = src.previous, None
        if before:
            previous = dict(zip(self.detector.metrics, before))
        src.distance = self.detector.distance(values, before)
        src.previous = src.values = values
        src.last_sample_at = now
        src.samples += 1
        src.expected = self.correlation.predict(sample)
        mismatch = self.correlation.mismatch(sample, src.expected)
        state, relation = src.distance / self.detector.threshold, max(mismatch.values())
        anomaly = state > 1 or relation > 1
        src.scores.append((round(state, 3), round(relation, 3)))
        self.on_event({"type": "score", "source": src.name, "ts": ts, "seq": seq, "score": round(max(state, relation), 3),
                       "kmeans": round(state, 3), "correlation": round(relation, 3), "anomaly": anomaly})
        if anomaly:
            src.anomalies += 1
            self._explain(src, previous, sample)
        else:
            src.slow = (None, 0)
            src.normal_in_row += 1
            if src.alarms and src.normal_in_row >= NORMAL_SAMPLES_TO_CLEAR:
                self.on_event({"type": "clear", "source": src.name, "cause": next(iter(src.alarms.values()))[0],
                               "detail": f"{NORMAL_SAMPLES_TO_CLEAR} normalne próbki z rzędu"})
                src.alarms, src.false_metrics, src.explained, src.doubtful = {}, set(), set(), set()

    def _explain(self, src: Source, previous: dict | None, sample: dict) -> None:
        """The models found an anomaly: is it the room or a false measurement?"""
        src.normal_in_row = 0
        found = check(self.correlation, previous, sample, src.false_metrics, src.doubtful, src.explained)
        if not found.sudden:
            what = (found.fault, *found.false_metrics)
            src.slow = (what, src.slow[1] + 1 if src.slow[0] == what else 1)
            if src.slow[1] < SAMPLES_TO_CONFIRM:
                return
        src.explained |= found.explains
        src.doubtful |= found.doubtful
        detail = f"{found.text} [{', '.join(f'{m}={v:g}' for m, v in sample.items())}]"
        if found.false_metrics:
            src.false_metrics.update(found.false_metrics)
            self._raise(src, MISMATCH, detail, key=(MISMATCH, *found.false_metrics))
        elif found.fault:
            self._raise(src, ANOMALY, detail, key=(ANOMALY, found.fault))
        elif any(cause == ANOMALY for cause, _ in src.alarms.values()):
            pass  # the same fault is still going on
        elif not src.false_metrics or set(found.off) - src.false_metrics:
            self._raise(src, ANOMALY, detail)

    def _raise(self, src: Source, cause: str, detail: str, key=None) -> None:
        src.normal_in_row = 0
        if (key or cause) not in src.alarms:  # report each cause once per alarm
            src.alarms[key or cause] = (cause, detail)
            self.on_event({"type": "alarm", "source": src.name, "cause": cause, "detail": detail})

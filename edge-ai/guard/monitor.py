"""Alarm logic of the guard: builds 4-channel samples from MQTT messages and raises alarms.

Two models decide whether something is wrong (K-means, correlation network), the third one
(event network) says what it is. No MQTT and no clock in here (time is passed in), so it can be
tested directly. One Source = one gateway in one room, e.g. or1/gw-hvk-01.
"""
from collections import deque
from dataclasses import dataclass, field

from guard.alerts import ALERTS, NAMES, UNITS, show, summary
from guard.correlation import Correlation
from guard.detector import Detector
from guard.events import EventNetwork

NO_DATA_SECONDS = 10.0
# An attack ends at once, but after a failure the room hovers around the limit for minutes:
# without the longer wait the same alarm would go on and off again and again.
NORMAL_SAMPLES_TO_CLEAR = 3
NORMAL_SAMPLES_AFTER_FAILURE = 30
# A jump that the event network recognizes with this certainty raises the alarm at once. Otherwise the
# same event has to be recognized in several samples in a row: 3 after a jump, more when the change is
# slow, because at first every slow failure looks alike.
CERTAIN = 0.98
CONFIRM_AFTER_JUMP, CONFIRM_WHEN_SLOW = 3, 5
SECOND_EVENT = 0.9  # probability needed to name another event next to the first one (the first needs 0.5)
# Still no name after so many anomalies in a row: report an unknown event.
GIVE_UP_AFTER_JUMP, GIVE_UP_WHEN_SLOW = 5, 20
# A mismatch this many times over the limit is never noise: report it even if it is already over
# and there was no time to confirm what it was (e.g. a single injected message).
CLEAR_MISMATCH = 2.0
# Broad engineering limits: a value outside them means a broken sensor, not a process fault.
PLAUSIBLE = {"dp_pa": (-100, 100), "t_c": (-10, 60), "rh_pct": (0, 100), "flow_m3h": (0, 10000)}

MAX_NUMBER = 1e9  # anything bigger (or NaN) is not a measurement at all

ANOMALY, MISMATCH, NO_DATA, BAD_VALUE, OLD_SEQ = "anomaly", "mismatch", "no_data", "bad_value", "old_seq"
UNKNOWN = {ANOMALY, MISMATCH}        # named by the models, but not recognized
RULES = {NO_DATA, BAD_VALUE, OLD_SEQ}  # found without the models


@dataclass
class Source:
    name: str
    history: deque                                       # complete samples, the newest last
    sample_seq: int | None = None
    sample: dict = field(default_factory=dict)
    last_seq: dict = field(default_factory=dict)
    last_sample_at: float | None = None
    values: list[float] | None = None
    expected: dict[str, float] = field(default_factory=dict)  # what the other sensors imply
    distance: int | None = None
    samples: int = 0
    anomalies: int = 0
    seq_gaps: int = 0
    gap_seq: int | None = None
    alarms: dict = field(default_factory=dict)           # what is going on now: key of ALERTS -> detail
    seen: dict = field(default_factory=dict)             # event -> anomalies in a row in which it was recognized
    missing: dict = field(default_factory=dict)          # event -> anomalies in a row in which it was not
    quiet: dict = field(default_factory=dict)            # alarm of a rule -> complete samples since it was last broken
    anomalies_in_row: int = 0
    jumped: bool = False                                 # did this series of anomalies start with a jump
    normal_in_row: int = 0
    worst: tuple = (CLEAR_MISMATCH, None, "")            # worst mismatch of this series: (score, event, detail)
    scores: deque = field(default_factory=lambda: deque(maxlen=150))  # (K-means, correlation), alarm > 1

    @property
    def false_metrics(self) -> list[str]:
        return [key.removeprefix("false_") for key in self.alarms if key.startswith("false_")]


class Reporter:
    """Turns alarms on and off. on_event(event) gets dicts with "type": "score", "alarm", "clear" or "gap".

    src needs: name, alarms (key of ALERTS -> detail) and quiet (key -> good samples since it was last raised).
    """

    def __init__(self, on_event):
        self.on_event = on_event

    def _raise(self, src, key: str, detail: str) -> None:
        src.quiet[key] = 0
        if key not in src.alarms:  # report each event once per alarm
            src.alarms[key] = detail
            self._report("alarm", src, key, detail)

    def _clear(self, src, key: str, reason: str) -> None:
        del src.alarms[key]
        self._report("clear", src, key, reason)

    def _report(self, kind: str, src, key: str, detail: str) -> None:
        status, todo = summary(src.alarms)  # everything that is going on at this source after this event
        self.on_event({"type": kind, "source": src.name, "cause": ALERTS[key].cause, "event": key,
                       "title": ALERTS[key].title, "detail": detail, "advice": ALERTS[key].advice,
                       "status": status, "todo": todo})

    def _score(self, src, ts, seq: int, score: float, **parts: float) -> None:
        """parts: results of the single models, for the charts."""
        status, todo = summary(src.alarms)
        self.on_event({"type": "score", "source": src.name, "ts": ts, "seq": seq, "score": round(score, 3),
                       "anomaly": score > 1, "models": parts, "status": status, "todo": todo})


class Monitor(Reporter):
    def __init__(self, detector: Detector, correlation: Correlation, events: EventNetwork, on_event):
        super().__init__(on_event)
        self.detector = detector
        self.correlation = correlation
        self.events = events
        self.sources: dict[str, Source] = {}

    def message(self, name: str, metric: str, payload: dict, now: float) -> None:
        if metric not in self.detector.metrics:
            return
        src = self.sources.setdefault(name, Source(name, deque(maxlen=self.events.history)))
        value, seq = payload.get("v"), payload.get("seq")
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= MAX_NUMBER
        if not is_number or payload.get("q") != "good" or not isinstance(seq, int) or isinstance(seq, bool):
            return self._raise(src, BAD_VALUE, f"{metric}={value!r} q={payload.get('q')!r} seq={seq!r}")
        low, high = PLAUSIBLE[metric]
        if not low <= value <= high:
            # Alarm at once; the full sample is still judged by the models below.
            self._raise(src, BAD_VALUE, f"{NAMES[metric]} {value:g} {UNITS[metric]}, możliwy zakres od {low} do {high}")

        last = src.last_seq.get(metric)
        if last is not None and seq <= last:
            # Replayed or injected message. It never reaches the models and does not move the counter.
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
                # After a break the gateway may have restarted: new seq, no comparison across the gap.
                src.last_sample_at, src.last_seq = None, {}
                src.history.clear()

    def _evaluate(self, src: Source, sample: dict, seq: int, ts, now: float) -> None:
        src.values, src.last_sample_at = list(sample.values()), now
        src.samples += 1
        previous = src.history[-1] if src.history else None
        src.history.append(src.values)
        src.distance = self.detector.distance(src.values, previous)
        src.expected = self.correlation.predict(sample)
        errors = self.correlation.errors(sample, src.expected)
        state, relation = src.distance / self.detector.threshold, max(map(abs, errors.values()))
        src.scores.append((round(state, 3), round(relation, 3)))
        if state > 1 or relation > 1:
            src.anomalies += 1
            src.anomalies_in_row += 1
            src.normal_in_row = 0
            self._name(src, sample, errors, previous)
        else:
            _, event, detail = src.worst
            if event and not self._named(src):
                self._raise(src, event, detail)
            src.seen, src.missing, src.anomalies_in_row, src.jumped, src.worst = {}, {}, 0, False, Source.worst
            src.normal_in_row += 1
            for key in set(src.alarms) - RULES:
                slow = ALERTS[key].cause in ("failure", "mode", ANOMALY)
                if src.normal_in_row >= (NORMAL_SAMPLES_AFTER_FAILURE if slow else NORMAL_SAMPLES_TO_CLEAR):
                    self._clear(src, key, f"pomiary w normie od {src.normal_in_row} próbek")
        for key in RULES & set(src.alarms):  # these end on their own, even while a failure goes on
            src.quiet[key] += 1
            if src.quiet[key] > NORMAL_SAMPLES_TO_CLEAR:
                self._clear(src, key, f"{NORMAL_SAMPLES_TO_CLEAR} poprawne próbki z rzędu")
        self._score(src, ts, seq, max(state, relation), kmeans=round(state, 3), correlation=round(relation, 3))

    def _name(self, src: Source, sample: dict, errors: dict, previous: list[float] | None) -> None:
        """The models found an anomaly. What is it?"""
        probabilities = self.events.probabilities(list(src.history), list(errors.values()))
        named = self._named(src)
        recognized = {event: p for event, p in probabilities.items()
                      if p > (0.5 if event in named or not named else SECOND_EVENT)}
        src.seen = {event: src.seen.get(event, 0) + 1 for event in recognized}
        src.missing = {key: src.missing.get(key, 0) + 1 for key in src.alarms if key not in recognized}
        relation = max(map(abs, errors.values()))
        if relation > src.worst[0]:
            lie = max((event for event in recognized if event.startswith("false_")), key=probabilities.get, default=MISMATCH)
            src.worst = relation, lie, self._describe(lie, probabilities.get(lie), sample, src.expected, errors)
        jump = previous is None or any(  # the very first sample: nobody knows how long this has been going on
            abs(v - p) > self.correlation.step[m] for (m, v), p in zip(sample.items(), previous))
        src.jumped |= jump
        enough = CONFIRM_AFTER_JUMP if src.jumped else CONFIRM_WHEN_SLOW
        confirmed = [event for event, p in recognized.items() if src.seen[event] >= enough or (jump and p >= CERTAIN)]
        for event in confirmed:
            self._raise(src, event, self._describe(event, probabilities[event], sample, src.expected))
        patience = GIVE_UP_AFTER_JUMP if src.jumped else GIVE_UP_WHEN_SLOW
        if not named and not confirmed and src.anomalies_in_row >= patience:
            unknown = MISMATCH if relation > 1 else ANOMALY
            self._raise(src, unknown, self._describe(unknown, None, sample, src.expected, errors))
        # An event that ended, or was named wrongly at first, gives way to the one seen now.
        if confirmed:
            for key in named:
                if key not in recognized and (key in UNKNOWN or src.missing[key] >= CONFIRM_AFTER_JUMP):
                    self._clear(src, key, "pomiary już na to nie wskazują")

    def _named(self, src: Source) -> list[str]:
        """Alarms raised by the models (not by the rules) that are going on now."""
        return [key for key in src.alarms if key in self.events.events or key in UNKNOWN]

    def _describe(self, key: str, probability, sample: dict, expected: dict, errors: dict | None = None) -> str:
        if key.startswith("false_") or key == MISMATCH:
            metric = key.removeprefix("false_") if key != MISMATCH else max(errors, key=lambda m: abs(errors[m]))
            text = f"{NAMES[metric]} {sample[metric]:g} {UNITS[metric]}, a z pozostałych czujników wychodzi " \
                   f"{show(metric, expected[metric])}"
        else:
            normal, usual = self.correlation.normal, self.correlation.range
            off = sorted(sample, key=lambda m: -abs(sample[m] - normal[m]) / usual[m])
            off = [m for m in off if abs(sample[m] - normal[m]) > 0.5 * usual[m]] or off[:1]
            text = ", ".join(f"{NAMES[m]} {sample[m]:g} {UNITS[m]} (norma {show(m, normal[m])})" for m in off)
        if probability is not None:
            text += f"; pewność {100 * probability:.0f}%"
        return f"{text} [{', '.join(f'{m}={v:g}' for m, v in sample.items())}]"

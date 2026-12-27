"""Door of the OT server room + oxygen pressure: each alone is routine, both together are not.

The model is the same INT8 K-means as in detector.py, trained only on normal operation: calm, somebody
visits the server room, more oxygen is used. It answers one question: how far is this from a typical state?
We ask it twice, with the real door and with the door "closed":
  * far even with the door closed   -> the pressure itself is wrong (a leak, a false reading),
  * far only because of the door    -> the combination is wrong: possible attack.

Like monitor.py: no MQTT and no clock in here, time is passed in.
"""
import json
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from guard.detector import Detector
from guard.monitor import BAD_VALUE, MAX_NUMBER, OLD_SEQ, Reporter

NO_DATA_SECONDS = 10.0
CONFIRM = 2            # atypical samples in a row before the alarm (4 s)
SAMPLES_TO_CLEAR = 5   # typical samples in a row after which it ends (10 s)
DOOR_ALARM_SECONDS = 30.0  # a broken or repeated door message: how long the alarm stays on
PLAUSIBLE = (0, 1000)      # kPa; anything else is a broken sensor
DOOR_PLACE = "serwerownia-ot"

PRESSURE, WITH_DOOR, NO_DATA = "o2_pressure", "o2_door", "o2_no_data"


class OxygenModel:
    def __init__(self, model_path: Path):
        model = json.loads(Path(model_path).read_text(encoding="utf-8"))
        self._detector = Detector(model_path)
        self.normal: float = model["normal_kpa"]
        self.door_memory: float = model["door_memory_seconds"]  # how long an opened door is still remembered

    def score(self, pressure: float, door: bool) -> float:
        """Distance from the nearest typical state, relative to the learned limit; above 1 = atypical."""
        return self._detector.distance([pressure, float(door)], None) / self._detector.threshold


@dataclass
class Sensor:
    """One pressure node, or the access control server (then only name, last_seq and alarms are used)."""
    name: str
    last_seq: int | None = None
    pressure: float | None = None
    last_at: float | None = None
    samples: int = 0
    anomalies: int = 0
    seq_gaps: int = 0
    typical_in_row: int = 0
    seen: dict = field(default_factory=dict)    # alarm -> atypical samples in a row
    alarms: dict = field(default_factory=dict)  # what is going on now: key of ALERTS -> detail
    quiet: dict = field(default_factory=dict)   # alarm of a rule -> good samples since it was last broken
    until: dict = field(default_factory=dict)   # alarm of the door -> when it ends
    scores: deque = field(default_factory=lambda: deque(maxlen=150))


class OxygenWatch(Reporter):
    """Emits the same events as Monitor: "score", "alarm", "clear", "gap"."""

    def __init__(self, model: OxygenModel, on_event):
        super().__init__(on_event)
        self.model = model
        self.sensors: dict[str, Sensor] = {}
        self.doors: dict[str, Sensor] = {}
        self.door_open = False
        self.door_known = False                 # no message from the door yet
        self.last_open_at: float | None = None  # when it was last seen open

    # ------------------------------------------------------------------ door
    def door(self, name: str, payload: dict, now: float) -> None:
        src = self.doors.setdefault(name, Sensor(name))
        state, seq = payload.get("state"), payload.get("seq")
        if state not in ("open", "closed") or not isinstance(seq, int) or isinstance(seq, bool):
            return self._door_alarm(src, BAD_VALUE, f"drzwi: state={state!r} seq={seq!r}", now)
        if src.last_seq is not None and seq <= src.last_seq:
            return self._door_alarm(src, OLD_SEQ, f"drzwi: seq={seq} po seq={src.last_seq}", now)
        src.last_seq = seq
        if state == "open" or self.door_open:
            self.last_open_at = now
        if not self.door_known or (state == "open") != self.door_open:
            self.door_known, self.door_open = True, state == "open"
            self.on_event({"type": "door", "source": name, "state": state, "door": payload.get("door")})

    def _door_alarm(self, src: Sensor, key: str, detail: str, now: float) -> None:
        src.until[key] = now + DOOR_ALARM_SECONDS
        self._raise(src, key, detail)

    def door_recent(self, now: float) -> bool:
        """Open now, or closed so recently that whoever was inside may still matter."""
        return self.door_open or (self.last_open_at is not None and now - self.last_open_at <= self.model.door_memory)

    # ------------------------------------------------------------------ pressure
    def message(self, name: str, payload: dict, now: float) -> None:
        src = self.sensors.setdefault(name, Sensor(name))
        value, seq = payload.get("v"), payload.get("seq")
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= MAX_NUMBER
        if not is_number or payload.get("q") != "good" or not isinstance(seq, int) or isinstance(seq, bool):
            return self._raise(src, BAD_VALUE, f"p_kpa={value!r} q={payload.get('q')!r} seq={seq!r}")
        low, high = PLAUSIBLE
        if not low <= value <= high:
            self._raise(src, BAD_VALUE, f"ciśnienie {value:g} kPa, możliwy zakres od {low} do {high}")
        if src.last_seq is not None and seq <= src.last_seq:
            return self._raise(src, OLD_SEQ, f"p_kpa: seq={seq} po seq={src.last_seq}")
        if src.last_seq is not None and seq > src.last_seq + 1:
            src.seq_gaps += 1
            self.on_event({"type": "gap", "source": name, "detail": f"p_kpa: seq {src.last_seq} -> {seq}"})
        src.last_seq, src.pressure, src.last_at = seq, float(value), now
        self._evaluate(src, seq, payload.get("ts"), now)

    def tick(self, now: float) -> None:
        """Call about once a second: silence is an alarm too."""
        for src in self.sensors.values():
            if src.last_at is not None and now - src.last_at > NO_DATA_SECONDS:
                self._raise(src, NO_DATA, f"brak pomiaru od ponad {NO_DATA_SECONDS:.0f} s")
                src.last_at = src.last_seq = None  # the node may have restarted and count from 1 again
        for src in self.doors.values():
            for key in [key for key, until in src.until.items() if now >= until]:
                del src.until[key]
                self._clear(src, key, "kolejne wiadomości są poprawne")

    def _evaluate(self, src: Sensor, seq: int, ts, now: float) -> None:
        # While the alarm lasts, the door is remembered until the pressure is back to normal:
        # the alarm must not end only because somebody closed the door two minutes ago.
        door = self.door_recent(now) or WITH_DOOR in src.alarms
        alone = self.model.score(src.pressure, False)
        score = max(alone, self.model.score(src.pressure, True)) if door else alone
        src.samples += 1
        src.scores.append(round(score, 3))

        found = {PRESSURE} if alone > 1 else set()
        if score - alone > 1 and src.pressure < self.model.normal:
            found.add(WITH_DOOR)
        if score > 1:
            src.anomalies += 1
            src.typical_in_row = 0
        else:
            src.typical_in_row += 1
        src.seen = {key: src.seen.get(key, 0) + 1 for key in found}
        for key, times in src.seen.items():
            if times >= CONFIRM:
                self._raise(src, key, self._describe(src, key, alone, now))
        if src.typical_in_row >= SAMPLES_TO_CLEAR:
            for key in {PRESSURE, WITH_DOOR} & set(src.alarms):
                self._clear(src, key, f"ciśnienie {src.pressure:g} kPa, w normie od {src.typical_in_row} próbek")
        for key in {BAD_VALUE, OLD_SEQ, NO_DATA} & set(src.alarms):
            src.quiet[key] += 1
            if src.quiet[key] >= SAMPLES_TO_CLEAR:
                self._clear(src, key, f"{SAMPLES_TO_CLEAR} poprawnych próbek z rzędu")
        self._score(src, ts, seq, score, kmeans=round(score, 3))

    def _describe(self, src: Sensor, key: str, alone: float, now: float) -> str:
        text = f"ciśnienie {src.pressure:g} kPa (norma {self.model.normal:g} kPa)"
        if key != WITH_DOOR:
            return text
        door = "są otwarte" if self.door_open else f"były otwarte {now - self.last_open_at:.0f} s temu"
        return f"{text}, a drzwi serwerowni {door}" + ("; osobno żadne z tych zdarzeń nie byłoby alarmem"
                                                       if alone <= 1 else "")

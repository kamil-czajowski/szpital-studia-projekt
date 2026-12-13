"""The lab simulator (sensor.py) driven by a simulated clock: hours of telemetry in seconds.

Training data, metrics and evaluate_diagnosis.py all use it, so there is one room model, not two.
"""
from __future__ import annotations

import copy
import importlib.util
import random
from pathlib import Path
from types import SimpleNamespace

SENSOR_PY = (Path(__file__).resolve().parents[2] / "Broker mqtt i symulator telemetrii" / "simulator" / "app"
             / "sensor.py")
DT_SECONDS = 2.0  # simulator publishes every 2 seconds
METRICS = ["dp_pa", "t_c", "rh_pct", "flow_m3h"]

_spec = importlib.util.spec_from_file_location("lab_sensor", SENSOR_PY)
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)
_clock = 0.0
lab.time = SimpleNamespace(monotonic=lambda: _clock)

ATTACKS, FAILURES = list(lab.ATTACKS), list(lab.FAILURES)  # the buttons of the simulator panel
MODES = [m for m in lab.MODES if m != "operation"]
# Labels of the event network: which sensor lies, which failure, which mode.
EVENTS = [f"false_{m}" for m in METRICS] + FAILURES + [f"mode_{m}" for m in MODES]
# An event counts from the moment it moves any sensor by this much. A smaller change drowns in normal wobble.
VISIBLE_LIE = {"dp_pa": 1.5, "t_c": 0.7, "rh_pct": 2.5, "flow_m3h": 130.0}
VISIBLE_FAILURE = {"dp_pa": 0.4, "t_c": 0.12, "rh_pct": 0.4, "flow_m3h": 30.0}  # it moves several sensors at once
_PANEL_FAILURES = copy.deepcopy(lab.FAILURES)


class LabRoom:
    """One operating room. Uses Python's `random`, so seed it before creating rooms."""

    def __init__(self, temperature: float | None = None, airflow: float | None = None):
        lab.FAILURES.update(copy.deepcopy(_PANEL_FAILURES))
        self.device = lab.RoomDevice()
        self.params = self.device.metrics
        self._lies: dict[str, float] = {}       # metric -> how far the published value was from the real one
        if temperature is not None:
            self.params["t_c"].setpoint = self.params["t_c"].value = temperature
        if airflow is not None:  # lower airflow means lower pressure, as in the standby mode
            self.params["flow_m3h"].setpoint = self.params["flow_m3h"].value = airflow
            self.params["dp_pa"].setpoint = 15.0 * (airflow / lab.NOMINAL_FLOW) ** 2

    def read(self) -> list[float]:
        global _clock
        _clock += DT_SECONDS
        self._lies.clear()
        return [x["payload"]["v"] for x in self.device.read(DT_SECONDS)["metrics"].values()]

    # ---------------------------------------------------------------- events
    def press(self, button: str) -> None:
        """Exactly what a button in the simulator panel does: an attack, a failure or a mode."""
        if button in lab.MODES:
            return self.device.set_mode(button)
        self.device.disturb(button)
        if button in lab.ATTACKS:
            metric = lab.ATTACKS[button]["metric"]
            fake, until, _ = self.device.forged[metric]
            self.forge(metric, fake, until - _clock)

    def forge(self, metric: str, fake, seconds: float) -> None:
        """Any false measurement: fake(real value) is published instead of the real value."""
        def tracked(real: float) -> float:
            value = fake(real)
            self._lies[metric] = abs(value - real)
            return value
        self.device.forged[metric] = (tracked, _clock + seconds, metric)

    def fail(self, kind: str, severity: float, slowness: float, length: float) -> None:
        """A failure from the panel, but stronger or weaker, slower or faster, longer or shorter."""
        f = copy.deepcopy(_PANEL_FAILURES[kind])
        for channel, rest in lab.NEUTRAL.items():
            f["target"][channel] = rest + (f["target"][channel] - rest) * severity
            f["tau"][channel] *= slowness
            f["back"][channel] *= slowness
        f["target"]["dp"], f["target"]["flow"] = max(f["target"]["dp"], 0.0), max(f["target"]["flow"], 0.0)
        f["seconds"] *= length
        lab.FAILURES[kind] = f
        self.device.disturb(kind)

    def truth(self) -> set[str]:
        """What is visible in the last sample. A failure lasts until the room is back to normal."""
        d = self.device
        labels = {f"false_{m}" for m, lie in self._lies.items() if lie >= VISIBLE_LIE[m]}
        failure = d.failure[0] if d.failure else d.recovering
        if failure:
            with_failure, shift = d.room_state(), d.shift
            d.shift = dict(lab.NEUTRAL)
            without, d.shift = d.room_state(), shift
            if any(abs(with_failure[m] - without[m]) >= VISIBLE_FAILURE[m] for m in METRICS):
                labels.add(failure)
        # A mode moves the process slowly, both when it starts and on the way back.
        if self.params["dp_pa"].value < (14 if d.mode == "septic_negative" else 12):
            labels.add("mode_septic_negative")
        elif self.params["flow_m3h"].value < (2300 if d.mode == "standby" else 2150):
            labels.add("mode_standby")
        return labels


def normal_run(seed: int, length: int) -> list[list[float]]:
    """One continuous run of normal operation."""
    random.seed(seed)
    room = LabRoom()
    return [room.read() for _ in range(length)]


def event_of(button: str) -> str:
    """Label of what a panel button causes, e.g. sensor35 -> false_t_c."""
    return f"false_{lab.ATTACKS[button]['metric']}" if button in lab.ATTACKS else (
        f"mode_{button}" if button in lab.MODES else button)


def calm_value(room: LabRoom, metric: str):
    """What an attacker publishes to hide a failure: the usual value with a little noise."""
    usual, wobble = room.params[metric].setpoint, 0.1 * VISIBLE_LIE[metric]
    return lambda real: usual + random.gauss(0, wobble)


def random_lie(room: LabRoom) -> None:
    """One sensor lies in any way: a shift, a constant, or a calm value that hides a failure."""
    metric = random.choice(METRICS)
    usual, smallest = room.params[metric].setpoint, 1.1 * VISIBLE_LIE[metric]
    largest = {"dp_pa": 50.0, "t_c": 30.0, "rh_pct": 50.0, "flow_m3h": 2400.0}[metric]
    size = random.choice((-1, 1)) * smallest * (largest / smallest) ** random.random()
    fake = random.choice((lambda real: real + size, lambda real: usual + size, calm_value(room, metric)))
    low = 0.0 if metric in ("rh_pct", "flow_m3h") else -100.0
    high = 100.0 if metric == "rh_pct" else 1e4
    room.forge(metric, lambda real: min(max(fake(real), low), high), random.uniform(4, 90))


def event_session() -> tuple[list[list[float]], list[set[str]]]:
    """One room, one story: at most one failure or mode change, plus attacks at random moments.

    Some events are exactly those from the panel, the rest are random variants of them.
    Returns the published samples and what was really going on.
    """
    room, plan, story = LabRoom(), [], random.random()   # plan: (sample number, what happens)
    start, length = random.choice((0, random.randint(1, 60))), 250
    if story < 0.5:
        kind = random.choice(FAILURES)
        length = start + int(_PANEL_FAILURES[kind]["seconds"] / DT_SECONDS) + random.randint(0, 500)
        variant = random.uniform(0.7, 1.15), random.uniform(0.7, 1.4), random.uniform(0.5, 1.5)
        plan.append((start, random.choice((lambda: room.press(kind), lambda: room.fail(kind, *variant)))))
        if random.random() < 0.15:
            plan.append((random.randint(start + 1, length), room.device.reset))
        if random.random() < 0.25:  # the attacker hides the failure, from its start or a little later
            metric = random.choice(METRICS)
            plan.append((start + random.choice((0, 0, random.randint(1, 30))),
                         lambda: room.forge(metric, calm_value(room, metric), random.uniform(60, 300))))
    elif story < 0.65:
        mode, length = random.choice(MODES), random.randint(60, 400)
        plan += [(start, lambda: room.press(mode)),
                 (start + random.randint(20, length), lambda: room.press("operation"))]
    for _ in range(random.choice((0, 0, 1, 2) if plan else (2, 3, 4))):
        button = random.choice(ATTACKS)
        plan.append((random.randint(0, length - 1),
                     random.choice((lambda b=button: room.press(b), *2 * [lambda: random_lie(room)]))))
    values, labels = [], []
    for i in range(length):
        for at, happens in plan:
            if at == i:
                happens()
        values.append(room.read())
        labels.append(room.truth())
    return values, labels

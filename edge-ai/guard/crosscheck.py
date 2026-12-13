"""Turns the verdict of the correlation network into words: did the room change, or does a sensor lie?

Which sensors should move together, and by how much, is learned (guard/correlation.py).
Typed in by hand are only the things no healthy-room data can teach: what an open door, a broken
humidifier and a broken fan look like. They name the alarm; they do not decide whether to raise it.
"""
from dataclasses import dataclass, field

from guard.correlation import Correlation

NAMES = {"dp_pa": "Δp", "t_c": "temperatura", "rh_pct": "wilgotność", "flow_m3h": "nawiew"}
UNITS = {"dp_pa": "Pa", "t_c": "°C", "rh_pct": "%", "flow_m3h": "m³/h"}
OPEN_DOOR_DP = (-1.0, 5.0)   # an open door levels the pressure, it does not reverse it
MAX_HUMIDIFIER_JUMP = 35.0


@dataclass
class Finding:
    text: str
    false_metrics: list[str] = field(default_factory=list)  # measurements that contradict the other sensors
    fault: str | None = None                                # what the change looks like, if it is the room
    explains: set[str] = field(default_factory=set)         # sensors this finding accounts for
    doubtful: set[str] = field(default_factory=set)         # sensors the network should not rely on from now on
    sudden: bool = False                                    # something jumped in this very sample
    off: list[str] = field(default_factory=list)            # parameters far from normal


def join(metrics) -> str:
    names = [NAMES[m] for m in metrics]
    return " i ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def show(metric: str, value: float) -> str:
    digits = 1 if metric in ("dp_pa", "t_c") else 0
    return f"{round(value, digits):g} {UNITS[metric]}"


def check(net: Correlation, previous: dict | None, now: dict, false_before=frozenset(), doubtful=frozenset(),
          explained=frozenset()) -> Finding:
    """The last three describe the current alarm: what is already known to be false, unreliable, explained."""
    change = {m: now[m] - previous[m] if previous else 0.0 for m in now}
    off = [m for m in now if abs(now[m] - net.normal[m]) > net.range[m]]
    jumps = {m for m in now if abs(change[m]) > net.step[m]}
    # A quick way back to normal is how faults end. It is suspicious only if it breaks the relations.
    moved = {m for m in jumps if change[m] * (now[m] - net.normal[m]) > 0}

    # A lying sensor also spoils the predictions made from it. Once known, it is replaced with
    # what the other sensors imply, and only the rest is checked.
    expected = net.predict(now)
    mismatch = net.mismatch(now, expected)
    if doubtful:
        corrected = {m: expected[m] if m in doubtful else v for m, v in now.items()}
        mismatch = net.mismatch(corrected, net.predict(corrected))
        mismatch.update(dict.fromkeys(doubtful, 0.0))

    broken = []  # pairs of related sensors that contradict each other
    for m in sorted(mismatch, key=mismatch.get, reverse=True):
        pair = {m, net.partner[m]}
        if mismatch[m] > 1 and pair not in broken:
            broken.append(pair)
    agree = [p for p in ({m, net.partner[m]} for m in now) if p not in broken and not p & set(false_before)]
    room_changed = any(p <= moved for p in agree)  # two related sensors moved together: that was real

    for pair in broken:
        jumped = pair & jumps
        if not jumped:
            ordered = [m for m in now if m in pair]
            values = ", ".join(f"{NAMES[m]} {show(m, now[m])}" for m in ordered)
            return Finding(f"{values}: te pomiary się wykluczają, jeden z czujników kłamie", ordered, doubtful=pair,
                           off=off)
        liar = max(jumped, key=lambda m: abs(change[m]) / net.step[m])
        if room_changed and len(jumped) == 1:
            (liar,) = pair - jumped  # the rest of the room confirms the change, so the still sensor lies
        elif liar == "dp_pa" and change[liar] < 0 and OPEN_DOOR_DP[0] <= now[liar] <= OPEN_DOOR_DP[1]:
            return Finding("wygląda na otwarte drzwi: spadło tylko Δp (drzwi zamknięte? sprawdź czujnik)",
                           fault="door", explains=pair, doubtful={liar}, off=off, sudden=True)
        elif liar == "rh_pct" and 0 < change[liar] <= MAX_HUMIDIFIER_JUMP:
            return Finding("wygląda na awarię nawilżacza: wzrosła tylko wilgotność "
                           "(nawilżacz działa? sprawdź czujnik)",
                           fault="humidifier", explains=pair, doubtful={liar}, off=off, sudden=True)
        was = f"{previous[liar]:g} → " if liar in jumps else ""
        return Finding(f"{NAMES[liar]} {was}{now[liar]:g} {UNITS[liar]}, a z pozostałych czujników wychodzi "
                       f"{show(liar, expected[liar])}", [liar], doubtful={liar}, off=off, sudden=True)

    # The sensors agree (or the lie is already reported), so the rest is a real change in the room.
    low_airflow = "flow_m3h" in off and now["flow_m3h"] < net.normal["flow_m3h"]
    warmer = now["t_c"] - net.normal["t_c"] > net.range["t_c"]
    for metric, applies, fault, explains, text in (
        ("flow_m3h", low_airflow and warmer, "fan", set(now),
         "wygląda na awarię wentylatora: nawiew spadł, a sala się grzeje"),
        ("flow_m3h", low_airflow, "airflow", {"flow_m3h", "dp_pa"},
         "nawiew i Δp spadły razem, temperatura bez zmian: tryb dyżurny albo słabszy nawiew"),
        ("t_c", "t_c" in off, "air", {"t_c", "rh_pct"},
         "temperatura i wilgotność zmieniły się razem, czyli to prawdziwa zmiana w sali"),
    ):
        if applies and metric not in false_before and (metric in moved or metric not in explained):
            return Finding(text, fault=fault, explains=explains, off=off, sudden=bool(moved))
    if off:
        return Finding(f"poza normą: {join(off)}", off=off, sudden=bool(moved))
    most = max(now, key=lambda m: max(abs(now[m] - net.normal[m]) / net.range[m], abs(change[m]) / net.step[m]))
    return Finding(f"lekkie odchylenie, najbardziej odstaje {NAMES[most]}", sudden=bool(moved))

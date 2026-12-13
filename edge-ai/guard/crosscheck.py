"""Compares sensors with each other: did the room change, or is one measurement false?

The model says THAT a sample is unusual. These rules say WHAT it looks like. Parameters of one
room are linked, so a real fault leaves a trace in more than one sensor:
  airflow drops      -> differential pressure drops too (the fan creates it)
  air gets warmer    -> relative humidity drops (same water, warmer air), or the fan has stopped
A jump without its trace means a broken sensor or a forged message.
"""
from dataclasses import dataclass

# A bigger change between two samples (2 s) is a jump; a bigger distance from normal is "off".
LIMIT = {"dp_pa": 5.0, "t_c": 1.0, "rh_pct": 5.0, "flow_m3h": 300.0}
NAMES = {"dp_pa": "Δp", "t_c": "temperatura", "rh_pct": "wilgotność", "flow_m3h": "nawiew"}
UNITS = {"dp_pa": "Pa", "t_c": "°C", "rh_pct": "%", "flow_m3h": "m³/h"}
MAX_TEMPERATURE_JUMP = 8.0   # nothing in the room can heat the air faster
MAX_HUMIDIFIER_JUMP = 35.0
LOWEST_OPEN_DOOR_DP = -1.0   # an open door levels the pressure, it does not reverse it


@dataclass
class Finding:
    false_metrics: list[str]  # measurements that do not match the other sensors
    fault: str | None         # known process fault that the jump looks like
    off: list[str]            # parameters far from normal, jump or not
    text: str


def _sign(change: float, limit: float) -> int:
    return 0 if abs(change) <= limit else (1 if change > 0 else -1)


def _join(metrics) -> str:
    names = [NAMES[m] for m in metrics]
    return " i ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def check(normal: dict, previous: dict | None, now: dict) -> Finding:
    change = {m: now[m] - previous[m] if previous else 0.0 for m in LIMIT}
    jump = {m: _sign(change[m], LIMIT[m]) for m in LIMIT}
    state = {m: _sign(now[m] - normal[m], LIMIT[m]) for m in LIMIT}
    off = [m for m in LIMIT if state[m]]
    dp, temp, rh, flow = (state[m] for m in ("dp_pa", "t_c", "rh_pct", "flow_m3h"))
    # Only a jump away from normal needs an explanation; a quick way back is how faults end.
    away = {m: state[m] if jump[m] == state[m] else 0 for m in LIMIT}

    false = []
    if jump["dp_pa"] < 0 and now["dp_pa"] < LOWEST_OPEN_DOOR_DP:
        false.append("dp_pa")
    elif jump["dp_pa"] > 0 and (dp > 0 >= flow or dp == 0 > flow):  # too high, or "fine" with no airflow
        false.append("dp_pa")
    if away["t_c"]:
        explained = (temp > 0 and flow < 0) or rh == -temp
        if abs(change["t_c"]) > MAX_TEMPERATURE_JUMP or not explained:
            false.append("t_c")
    if away["rh_pct"] and rh != -temp and not 0 < change["rh_pct"] <= MAX_HUMIDIFIER_JUMP:
        false.append("rh_pct")
    if away["flow_m3h"] and dp != flow:
        false.append("flow_m3h")

    if false:
        jumps = ", ".join(f"{NAMES[m]} {previous[m]:g} → {now[m]:g} {UNITS[m]}" for m in false)
        others = [m for m in LIMIT if m not in false]
        if any(jump[m] or state[m] for m in others):
            return Finding(false, None, off, f"{jumps}, a to nie pasuje do pozostałych czujników")
        return Finding(false, None, off, f"{jumps}, a {_join(others)} bez zmian" if others else jumps)

    fault = text = None
    if away["flow_m3h"] < 0:
        fault, text = "fan", "wygląda na awarię wentylatora: nawiew i Δp są za niskie"
    elif away["dp_pa"] < 0:
        fault, text = "door", "wygląda na otwarte drzwi: spadło tylko Δp (drzwi zamknięte? sprawdź czujnik)"
    elif away["t_c"]:
        fault, text = "air", "temperatura i wilgotność zmieniły się razem, czyli to prawdziwa zmiana w sali"
    elif away["rh_pct"] > 0:
        fault, text = "humidifier", \
            "wygląda na awarię nawilżacza: wzrosła tylko wilgotność (nawilżacz działa? sprawdź czujnik)"
    if not text and off:
        text = f"poza normą: {_join(off)}"
    elif not text:
        most = max(LIMIT, key=lambda m: max(abs(now[m] - normal[m]), abs(change[m])) / LIMIT[m])
        text = f"lekkie odchylenie, najbardziej odstaje {NAMES[most]}"
    return Finding([], fault, off, text)

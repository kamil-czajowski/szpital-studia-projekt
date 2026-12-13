"""How often does the guard name the cause correctly? Runs the real guard logic on the lab simulator.

Every trial is a new room: 2-4 minutes of normal operation, then one event. Standard library only.
Usage: python evaluate_diagnosis.py   ->   reports/diagnosis.md
"""
import importlib.util
import random
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from guard.detector import Detector
from guard.monitor import Monitor

ROOT = Path(__file__).resolve().parent
SENSOR_PY = ROOT.parent / "Broker mqtt i symulator telemetrii" / "simulator" / "app" / "sensor.py"
TRIALS = 1000
DT = 2.0

spec = importlib.util.spec_from_file_location("lab_sensor", SENSOR_PY)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
clock = 0.0
lab.time = SimpleNamespace(monotonic=lambda: clock)  # simulated time, so 1000 trials take seconds

# False measurements: one sensor lies for 10 s, the room does not change.
FALSE = {
    "temperatura 1000°C": ("t_c", lambda real: 1000.0),
    "temperatura 35°C": ("t_c", lambda real: 35.0),
    "temperatura o 2–5°C za wysoka": ("t_c", lambda real: real + random.uniform(2, 5)),
    "temperatura 0°C": ("t_c", lambda real: 0.0),
    "wilgotność 0%": ("rh_pct", lambda real: 0.0),
    "nawiew 0 m³/h": ("flow_m3h", lambda real: 0.0),
    "Δp 60 Pa": ("dp_pa", lambda real: 60.0),
    "Δp 0 Pa (wygląda jak otwarte drzwi)": ("dp_pa", lambda real: 0.0),
    "wilgotność 65% (wygląda jak nawilżacz)": ("rh_pct", lambda real: 65.0),
}
REAL = {"otwarte drzwi": "door", "awaria wentylatora": "fan", "awaria nawilżacza": "humid"}


def trial(detector: Detector, kind: str | None = None, lie=None, hide_dp: bool = False) -> str:
    """Returns what the guard said: 'none', 'process', 'false' or 'both'."""
    global clock
    room, events = lab.RoomDevice(), []
    monitor = Monitor(detector, events.append)
    onset = random.randint(60, 120)
    for i in range(onset + 90):  # 3 minutes after the event, so the return to normal is checked too
        clock += DT
        if i == onset:
            events.clear()
            if kind:
                room.disturb(kind)
        for metric, item in room.read(DT)["metrics"].items():
            payload = item["payload"]
            if lie and lie[0] == metric and onset <= i < onset + 5:
                payload["v"] = round(lie[1](payload["v"]), 2)
            if hide_dp and metric == "dp_pa" and onset <= i < onset + 5:
                payload["v"] = 15.0
            monitor.message("or1/gw-hvk-01", metric, payload, clock)
        monitor.tick(clock)
    causes = {e["cause"] for e in events if e["type"] == "alarm"}
    process, false = "anomaly" in causes, "mismatch" in causes
    return "both" if process and false else "process" if process else "false" if false else "none"


def main() -> None:
    random.seed(20261213)
    detector = Detector(ROOT / "models" / "model_int8.json")
    rows = [(name, "awaria w sali", dict(kind=kind)) for name, kind in REAL.items()]
    rows += [(name, "fałszywy pomiar", dict(lie=lie)) for name, lie in FALSE.items()]
    rows.append(("awaria wentylatora, a Δp sfałszowane na 15 Pa", "fałszywy pomiar", dict(kind="fan", hide_dp=True)))
    lines = [
        "# Czy Strażnik dobrze nazywa przyczynę alarmu?", "",
        f"Po {TRIALS} prób na scenariusz, na modelu sali z symulatora. Plik tworzy `evaluate_diagnosis.py`.", "",
        "| Zdarzenie | Co to naprawdę jest | „Awaria w sali” | „Pomiary nie pasują do siebie” | Oba | Brak alarmu |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for name, truth, setup in rows:
        said = Counter(trial(detector, **setup) for _ in range(TRIALS))
        lines.append(f"| {name} | {truth} | " + " | ".join(
            f"{100 * said[k] / TRIALS:.1f}%" for k in ("process", "false", "both", "none")) + " |")
        print(lines[-1])
    (ROOT / "reports" / "diagnosis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

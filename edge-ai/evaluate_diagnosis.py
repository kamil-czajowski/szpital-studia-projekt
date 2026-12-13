"""How often does the guard name the cause correctly? Runs the real guard logic on the lab simulator.

Every trial is a new room: 2-4 minutes of normal operation, then one event. Standard library only.
Usage: python evaluate_diagnosis.py   ->   reports/diagnosis.md
"""
import random
from collections import Counter
from pathlib import Path

from guard.correlation import Correlation
from guard.detector import Detector
from guard.monitor import Monitor
from src.lab_room import DT_SECONDS, METRICS, LabRoom

ROOT = Path(__file__).resolve().parent
TRIALS = 1000
QUIET_DAYS = 5

# False measurements: one sensor lies for 10 s, the room does not change.
FALSE = {
    "temperatura 1000°C": ("t_c", lambda real: 1000.0),
    "temperatura 35°C": ("t_c", lambda real: 35.0),
    "temperatura o 2–5°C za wysoka": ("t_c", lambda real: real + random.uniform(2, 5)),
    "temperatura o 1,2°C za wysoka (w normie)": ("t_c", lambda real: real + 1.2),
    "temperatura 0°C": ("t_c", lambda real: 0.0),
    "wilgotność 0%": ("rh_pct", lambda real: 0.0),
    "nawiew 0 m³/h": ("flow_m3h", lambda real: 0.0),
    "nawiew o 10% za niski (w normie)": ("flow_m3h", lambda real: real * 0.9),
    "Δp 60 Pa": ("dp_pa", lambda real: 60.0),
    "Δp 0 Pa (wygląda jak otwarte drzwi)": ("dp_pa", lambda real: 0.0),
    "wilgotność 65% (wygląda jak nawilżacz)": ("rh_pct", lambda real: 65.0),
}
REAL = {"otwarte drzwi": "door", "awaria wentylatora": "fan", "awaria nawilżacza": "humid"}


def trial(models, kind: str | None = None, lie=None, hide_dp: bool = False) -> str:
    """Returns what the guard said: 'none', 'process', 'false' or 'both'."""
    room, events, now = LabRoom(), [], 0.0
    monitor = Monitor(*models, events.append)
    onset = random.randint(60, 120)
    for i in range(onset + 90):  # 3 minutes after the event, so the return to normal is checked too
        now += DT_SECONDS
        if i == onset:
            events.clear()
            if kind:
                room.device.disturb(kind)
        for metric, value in zip(METRICS, room.read()):
            if onset <= i < onset + 5:
                if lie and lie[0] == metric:
                    value = round(lie[1](value), 2)
                if hide_dp and metric == "dp_pa":
                    value = 15.0
            monitor.message("or1/gw-hvk-01", metric, {"v": value, "q": "good", "seq": i + 1}, now)
        monitor.tick(now)
    causes = {e["cause"] for e in events if e["type"] == "alarm"}
    process, false = "anomaly" in causes, "mismatch" in causes
    return "both" if process and false else "process" if process else "false" if false else "none"


def false_alarms(models) -> int:
    """Alarms of the complete guard during QUIET_DAYS of normal operation."""
    room, events, now = LabRoom(), [], 0.0
    monitor = Monitor(*models, events.append)
    for i in range(int(QUIET_DAYS * 24 * 3600 / DT_SECONDS)):
        now += DT_SECONDS
        for metric, value in zip(METRICS, room.read()):
            monitor.message("or1/gw-hvk-01", metric, {"v": value, "q": "good", "seq": i + 1}, now)
    return sum(e["type"] == "alarm" for e in events)


def main() -> None:
    random.seed(20261213)
    models = Detector(ROOT / "models" / "model_int8.json"), Correlation(ROOT / "models" / "correlation_int8.json")
    rows = [(name, "awaria w sali", dict(kind=kind)) for name, kind in REAL.items()]
    rows += [(name, "fałszywy pomiar", dict(lie=lie)) for name, lie in FALSE.items()]
    rows.append(("awaria wentylatora, a Δp sfałszowane na 15 Pa", "awaria i fałszywy pomiar", dict(kind="fan", hide_dp=True)))
    lines = [
        "# Czy Strażnik dobrze nazywa przyczynę alarmu?", "",
        f"Po {TRIALS} prób na scenariusz, na modelu sali z symulatora. Plik tworzy `evaluate_diagnosis.py`.", "",
        "| Zdarzenie | Co to naprawdę jest | „Awaria w sali” | „Pomiary nie pasują do siebie” | Oba | Brak alarmu |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for name, truth, setup in rows:
        said = Counter(trial(models, **setup) for _ in range(TRIALS))
        lines.append(f"| {name} | {truth} | " + " | ".join(
            f"{100 * said[k] / TRIALS:.1f}%" for k in ("process", "false", "both", "none")) + " |")
        print(lines[-1])
    quiet = false_alarms(models)
    lines += ["", f"Normalna praca przez {QUIET_DAYS} symulowanych dób, fałszywe alarmy całego Strażnika: {quiet}, "
              f"czyli {quiet / QUIET_DAYS:.1f} na dobę."]
    print(lines[-1])
    (ROOT / "reports" / "diagnosis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

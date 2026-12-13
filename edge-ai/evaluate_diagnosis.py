"""How often does the guard name the cause correctly? Runs the real guard logic on the lab simulator.

Every trial is a new room: 2-4 minutes of normal operation, then an event from the simulator panel,
then the return to normal. Standard library only.
Usage: python evaluate_diagnosis.py   ->   reports/diagnosis.md
"""
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from guard.correlation import Correlation
from guard.detector import Detector
from guard.events import EventNetwork
from guard.monitor import Monitor
from src.lab_room import ATTACKS, DT_SECONDS, FAILURES, METRICS, MODES, LabRoom, event_of, lab

ROOT = Path(__file__).resolve().parent
TRIALS = 500
QUIET_DAYS = 5

# False values that are not in the simulator panel: the sensor lies for 20 s.
OTHER_LIES = {
    "temperatura 0°C": ("t_c", lambda real: 0.0),
    "temperatura o 2–5°C za wysoka": ("t_c", lambda real: real + random.uniform(2, 5)),
    "temperatura o 2–5°C za niska": ("t_c", lambda real: real - random.uniform(2, 5)),
    "wilgotność 0%": ("rh_pct", lambda real: 0.0),
    "wilgotność o 10% za niska": ("rh_pct", lambda real: real - 10),
    "nawiew 0 m³/h": ("flow_m3h", lambda real: 0.0),
    "nawiew o 10% za niski (w normie)": ("flow_m3h", lambda real: real * 0.9),
    "Δp 60 Pa": ("dp_pa", lambda real: 60.0),
    "Δp o 4 Pa za niskie (w normie)": ("dp_pa", lambda real: real - 4),
}


def models():
    folder = ROOT / "models"
    return (Detector(folder / "model_int8.json"), Correlation(folder / "correlation_int8.json"),
            EventNetwork(folder / "events_int8.json"))


def watch(plan: dict, seconds: float, loaded) -> list[tuple[float, str]]:
    """plan: second after the start of the trial -> what to do with the room. Returns (second, event) of every alarm."""
    room, events, alarms, now = LabRoom(), [], [], 0.0
    monitor = Monitor(*loaded, events.append)
    start = random.randint(60, 120)
    plan = {start + int(at / DT_SECONDS): action for at, action in plan.items()}
    for i in range(start + int(seconds / DT_SECONDS)):
        now += DT_SECONDS
        plan.get(i, lambda room: None)(room)
        for metric, value in zip(METRICS, room.read()):
            monitor.message("or1/gw-hvk-01", metric, {"v": value, "q": "good", "seq": i + 1}, now)
        monitor.tick(now)
        alarms += [((i - start) * DT_SECONDS, e["event"]) for e in events if e["type"] == "alarm" and i >= start]
        events.clear()
    return alarms


def scenario(name: str, kind: str) -> tuple[dict, float, set[str]]:
    """(plan, length of the trial, events the guard should report)"""
    if kind == "panel":
        length = 1300 if name in FAILURES else 600 if name in MODES else 200
        return {0: lambda room: room.press(name)}, length, {event_of(name)}
    if kind == "lie":
        metric, fake = OTHER_LIES[name]
        return {0: lambda room: room.forge(metric, fake, 20)}, 200, {f"false_{metric}"}
    failure, metric, calm = name.split()   # the attacker hides a failure with a calm value from its start
    seconds = lab.FAILURES[failure]["seconds"]
    return ({0: lambda room: (room.press(failure), room.forge(metric, lambda real: float(calm), seconds))}, 1300,
            {failure, f"false_{metric}"})


def check(job) -> dict:
    name, kind = job
    random.seed(f"{name} {kind}")
    loaded, first, exact, missed, delays = models(), 0, 0, 0, []
    for _ in range(TRIALS):
        plan, seconds, expected = scenario(name, kind)
        # 1000°C is also reported by the rule "impossible value"; here only the names given by AI count.
        alarms = [(at, event) for at, event in watch(plan, seconds, loaded) if event != "bad_value"]
        said = {event for _, event in alarms}
        missed += not expected <= said
        exact += said == expected
        if alarms:
            first += alarms[0][1] in expected
            delays.append(alarms[0][0])
    return {"first": first, "exact": exact, "missed": missed, "delay": sum(delays) / max(len(delays), 1)}


def quiet_day(day: int) -> int:
    """Alarms of the complete guard during one day of normal operation."""
    random.seed(20261213 + day)
    return len(watch({}, 24 * 3600, models()))


def panel_label(button: str) -> str:
    if button in lab.ATTACKS:
        return f"ATAK: {lab.ATTACKS[button]['label']}"
    return f"AWARIA: {lab.FAILURES[button]['label']}" if button in lab.FAILURES else f"TRYB: {lab.MODES[button]['label']}"


def main() -> None:
    hidden = {"f_fan dp_pa 15": "Awaria wentylatora, a Δp sfałszowane na 15 Pa",
              "f_fan flow_m3h 2400": "Awaria wentylatora, a nawiew sfałszowany na 2400 m³/h",
              "f_window dp_pa 15": "Otwarte okno, a Δp sfałszowane na 15 Pa"}
    sections = [
        ("Przyciski z panelu symulatora", "panel", {b: panel_label(b) for b in ATTACKS + FAILURES + MODES}),
        ("Inne fałszywe pomiary (20 s), których w panelu nie ma", "lie", {name: name for name in OTHER_LIES}),
        ("Awaria ukryta atakiem: Strażnik ma zgłosić jedno i drugie", "hidden", hidden),
    ]
    lines = [
        "# Czy Strażnik dobrze nazywa przyczynę alarmu?", "",
        f"Po {TRIALS} prób na zdarzenie, na modelu sali z symulatora, od zdarzenia do powrotu sali do normy. "
        "Plik tworzy `evaluate_diagnosis.py`.", "",
        "- **Pierwsza nazwa** – pierwszy alarm od razu dobrze nazwał zdarzenie.",
        "- **Bez pomyłki** – przez całe zdarzenie nie padła żadna błędna ani zbędna nazwa.",
        "- **Pominięte** – właściwa nazwa nie padła wcale.",
        "- **Czas** – średnio od początku zdarzenia do pierwszego alarmu.",
    ]
    with ProcessPoolExecutor() as pool:
        for title, kind, names in sections:
            lines += ["", f"## {title}", "", "| Zdarzenie | Pierwsza nazwa | Bez pomyłki | Pominięte | Czas |",
                      "|---|---:|---:|---:|---:|"]
            for label, r in zip(names.values(), pool.map(check, [(name, kind) for name in names])):
                lines.append(f"| {label} | " + " | ".join(f"{100 * r[k] / TRIALS:.1f}%" for k in ("first", "exact", "missed"))
                             + f" | {r['delay']:.0f} s |")
                print(lines[-1], flush=True)
        quiet = sum(pool.map(quiet_day, range(QUIET_DAYS)))
    lines += ["", "## Normalna praca", "",
              f"Przez {QUIET_DAYS} symulowanych dób normalnej pracy cały Strażnik zgłosił fałszywych alarmów: {quiet}, "
              f"czyli {quiet / QUIET_DAYS:.1f} na dobę."]
    print(lines[-1])
    (ROOT / "reports" / "diagnosis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

"""Door of the server room + oxygen pressure: does the guard react to both together and only to both?

Runs the real guard logic (guard/oxygen.py) on the lab simulator. Standard library only.
Usage: python evaluate_oxygen.py   ->   reports/oxygen.md
"""
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "Broker mqtt i symulator telemetrii" / "simulator"))

from app.oxygen import OxygenSite  # noqa: E402
from guard.oxygen import PRESSURE, WITH_DOOR, OxygenModel, OxygenWatch  # noqa: E402

DT = 2.0
TRIALS = 1000
QUIET_DAYS = 100
VISITS_PER_DAY, DEMANDS_PER_DAY = 2, 6  # our assumption about normal life of the hospital


def model() -> OxygenModel:
    return OxygenModel(ROOT / "models" / "oxygen_int8.json")


def watch(actions: dict[int, list], samples: int, loaded, fake=None) -> tuple[list[tuple[float, str]], bool]:
    """actions: sample number -> what happens. Returns (second, alarm) and: would a plain ±20% limit have reacted?"""
    site, events, alarms, limit = OxygenSite(), [], [], False
    guard = OxygenWatch(loaded, events.append)
    for i in range(samples):
        now = i * DT
        for action in actions.get(i, ()):
            action(site)
        reading = site.read(DT)
        if reading["door"]:
            guard.door("serwerownia-ot/kd-srv-01", reading["door"], now)
        payload = reading["pressure"]
        if fake and fake[0] <= now < fake[1]:
            payload = {**payload, "v": fake[2](payload["v"])}
        limit |= site.pressure.status(payload["v"]) != "OK"
        guard.message("zsw-bo/esp-gaz-p-03", payload, now)
        guard.tick(now)
        alarms += [(now, e["event"]) for e in events if e["type"] == "alarm"]
        events.clear()
    return alarms, limit


def visit(site):
    site.open_door(random.uniform(10, 90))


def demand(site):
    site.dip(0, -random.uniform(8, 25), random.uniform(6, 20), random.uniform(60, 300))


def leak(site):
    site.dip(0, -random.uniform(60, 150), random.uniform(20, 60), 180)


# name -> (what happens and when [s after minute 1], alarms expected, when the last of them can be recognized)
def scenario(name: str):
    if name == "Samo otwarcie drzwi":
        return [(0, visit)], set(), None
    if name == "Sam większy pobór tlenu":
        return [(0, demand)], set(), None
    if name == "Pobór tlenu 5 min po zamknięciu drzwi":
        return [(0, lambda s: s.open_door(30)), (330, demand)], set(), None
    if name == "Drzwi, a potem taki sam spadek ciśnienia":
        delay = random.uniform(4, 90)
        return [(0, visit), (delay, demand)], {WITH_DOOR}, delay
    if name == "Spadek ciśnienia, a w jego trakcie drzwi":
        return [(0, lambda s: s.dip(0, -random.uniform(8, 25), 8, 240)), (90, visit)], {WITH_DOOR}, 90
    if name == "Nieszczelność przy zamkniętych drzwiach":
        return [(0, leak)], {PRESSURE}, 0
    if name == "Nieszczelność i otwarte drzwi":
        return [(0, lambda s: s.open_door(60)), (10, leak)], {PRESSURE, WITH_DOOR}, 10
    raise ValueError(name)


SCENARIOS = ["Samo otwarcie drzwi", "Sam większy pobór tlenu", "Pobór tlenu 5 min po zamknięciu drzwi",
             "Drzwi, a potem taki sam spadek ciśnienia", "Spadek ciśnienia, a w jego trakcie drzwi",
             "Nieszczelność przy zamkniętych drzwiach", "Nieszczelność i otwarte drzwi"]


def check(name: str) -> dict:
    random.seed(name)
    loaded, right, wrong, limits, delays = model(), 0, 0, 0, []
    for _ in range(TRIALS):
        plan, expected, start = scenario(name)
        actions: dict[int, list] = {}
        for at, action in plan:
            actions.setdefault(int((60 + at) / DT), []).append(action)
        alarms, limit = watch(actions, int(900 / DT), loaded)
        said = {key for _, key in alarms}
        right += said == expected
        wrong += bool(said - expected)
        limits += limit
        if expected and expected <= said:
            delays.append(max(min(at for at, key in alarms if key == e) for e in expected) - 60 - start)
    return {"right": right, "wrong": wrong, "limits": limits, "delay": sum(delays) / len(delays) if delays else None}


def quiet_day(day: int) -> list[str]:
    """Normal life: visits and periods of higher use happen independently, so sometimes they meet by chance."""
    random.seed(20261230 + day)
    samples = int(24 * 3600 / DT)
    actions: dict[int, list] = {}
    for action, per_day in ((visit, VISITS_PER_DAY), (demand, DEMANDS_PER_DAY)):
        for i in range(samples):
            if random.random() < per_day / samples:
                actions.setdefault(i, []).append(action)
    return [key for _, key in watch(actions, samples, model())[0]]


def main() -> None:
    loaded = model()
    lines = [
        "# Drzwi serwerowni i ciśnienie tlenu: czy Strażnik reaguje tylko na połączenie?", "",
        f"Po {TRIALS} prób na zdarzenie, na symulatorze z labu. Plik tworzy `evaluate_oxygen.py`.", "",
        "Zwykły próg to alarm ±20% ciśnienia nominalnego (320–480 kPa), jak w panelu alarmowym gazów.", "",
        "| Zdarzenie | Oczekiwany alarm | Strażnik zareagował dobrze | Zbędny alarm | Zwykły próg zareagował | Średni czas |",
        "|---|---|---:|---:|---:|---:|",
    ]
    words = {frozenset(): "brak", frozenset({WITH_DOOR}): "możliwy atak", frozenset({PRESSURE}): "awaria",
             frozenset({PRESSURE, WITH_DOOR}): "awaria i możliwy atak"}
    with ProcessPoolExecutor() as pool:
        for name, r in zip(SCENARIOS, pool.map(check, SCENARIOS)):
            expected = words[frozenset(scenario(name)[1])]
            delay = "–" if r["delay"] is None else f"{r['delay']:.0f} s"
            lines.append(f"| {name} | {expected} | " + " | ".join(f"{100 * r[k] / TRIALS:.1f}%" for k in ("right", "wrong", "limits"))
                         + f" | {delay} |")
            print(lines[-1], flush=True)
        alarms = [key for day in pool.map(quiet_day, range(QUIET_DAYS)) for key in day]
    lines += ["", "Czas liczony jest od chwili, w której zaczęło się drugie ze zdarzeń (przy samej nieszczelności: od jej początku).",
              "", "## Normalne życie szpitala", "",
              f"{QUIET_DAYS} symulowanych dób, średnio {VISITS_PER_DAY} wejścia do serwerowni i {DEMANDS_PER_DAY} okresów większego "
              f"poboru tlenu na dobę, niezależnie od siebie (to nasze założenie). Alarmy: {len(alarms)}, czyli "
              f"{len(alarms) / QUIET_DAYS:.2f} na dobę; z tego {alarms.count(WITH_DOOR)} „drzwi i spadek ciśnienia” "
              f"oraz {alarms.count(PRESSURE)} „nietypowe ciśnienie”.", "",
              "Alarmy „drzwi i spadek ciśnienia” to przypadkowe zbiegi obu zdarzeń. Model ma je zgłaszać: "
              "z samych danych nie wynika, czy to przypadek, więc ktoś powinien to sprawdzić.", "",
              "## Wynik modelu (powyżej 1 = alarm)", "",
              "| Ciśnienie | Drzwi zamknięte | Drzwi otwarte |", "|---:|---:|---:|"]
    for p in (400, 395, 392, 390, 385, 378, 370, 350, 320):
        lines.append(f"| {p} kPa | {loaded.score(p, False):.2f} | {loaded.score(p, True):.2f} |")
    print("\n".join(lines[-24:]))
    (ROOT / "reports" / "oxygen.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

"""Tlen medyczny i drzwi serwerowni OT: dwa urządzenia spoza sali operacyjnej.

    esp-gaz-p-03 (GAZ-05)  ciśnienie tlenu w skrzynce zaworowej bloku operacyjnego
        smartmed/gaz/zsw-bo/esp-gaz-p-03/tele/p_kpa   {"ts","v","u","q","seq"}
    kd-srv-01 (KD-03)      serwer kontroli dostępu, zdarzenia z kontaktronu drzwi (KD-02)
        smartmed/kd/serwerownia-ot/kd-srv-01/evt/door {"ts","state":"open"|"closed","door","seq"}

Każde ma własny certyfikat i własną gałąź tematów (docs/02 § 5 i 6). Treść scenariusza: samo wejście
do serwerowni i sam niewielki spadek ciśnienia to codzienność, ale jedno zaraz po drugim już nie.
Dlatego przyciski "o2_demand" i "o2_door" dają DOKŁADNIE ten sam spadek ciśnienia.
"""
import math
import time
from datetime import datetime, timezone

from app.sensor import Metric

GAS_ID, GAS_PLACE = "esp-gaz-p-03", "zsw-bo"
DOOR_ID, DOOR_PLACE, DOOR = "kd-srv-01", "serwerownia-ot", "D-OT-01"
GAS_BASE = f"smartmed/gaz/{GAS_PLACE}/{GAS_ID}"
DOOR_BASE = f"smartmed/kd/{DOOR_PLACE}/{DOOR_ID}"

DIP = {"shift": -22.0, "tau": 8.0, "seconds": 60}   # większy pobór tlenu: 400 -> ok. 378 kPa, daleko od progu 320
TAU_BACK = 15.0                                     # powrót ciśnienia do normy [s]
EVENTS = {
    "door": {
        "group": "normal", "label": "Ktoś wchodzi do serwerowni", "door": 30,
        "tip": "Drzwi serwerowni OT (KD-02) są otwarte przez 30 s, np. planowy serwis.\n"
               "Ciśnienie tlenu bez zmian.\n"
               "Strażnik widzi otwarcie, ale nie zgłasza alarmu.",
    },
    "o2_demand": {
        "group": "normal", "label": "Większy pobór tlenu (−22 kPa)", "dip": (0, DIP),
        "tip": "Kilka respiratorów naraz bierze więcej tlenu: ciśnienie spada na minutę z 400 do ok. 378 kPa.\n"
               "To dużo powyżej progu alarmowego (320 kPa). Drzwi serwerowni są zamknięte.\n"
               "Strażnik nie zgłasza alarmu.",
    },
    "o2_door": {
        "group": "attack", "label": "Drzwi serwerowni + spadek ciśnienia O₂", "door": 30, "dip": (10, DIP),
        "tip": "Ktoś otwiera drzwi serwerowni OT, a po 10 s ciśnienie tlenu spada z 400 do ok. 378 kPa.\n"
               "To ten sam spadek, co przy większym poborze. Żaden próg alarmowy go nie zauważy.\n"
               "Jak rozpoznać: każde zdarzenie osobno jest normalne, podejrzane jest dopiero ich połączenie. "
               "Ktoś w serwerowni może właśnie podmieniać dane albo odwracać uwagę od instalacji tlenu.",
    },
    "o2_leak": {
        "group": "failure", "label": "Nieszczelność instalacji tlenu", "dip": (0, {"shift": -120.0, "tau": 40.0, "seconds": 120}),
        "tip": "Pęknięty przewód: ciśnienie spada w 2 minuty z 400 do ok. 290 kPa. Drzwi serwerowni są zamknięte.\n"
               "Strażnik zgłasza awarię, zanim ciśnienie dojdzie do progu alarmowego 320 kPa.",
    },
}


class OxygenSite:
    """Ciśnienie tlenu i drzwi serwerowni. Czas liczy się tylko w read(dt), więc da się go przyspieszyć w treningu AI."""

    def __init__(self):
        # Alarm ±20% ciśnienia nominalnego, jak w panelach alarmowych gazów (GAZ-04).
        self.pressure = Metric("p_kpa", "Ciśnienie tlenu (blok operacyjny)", "kPa", 400.0, 80.0, 0.02, 0.2, 0.2, 1)
        self.clock = 0.0
        self.shift = 0.0                      # bieżący spadek ciśnienia [kPa]
        self.dips: list[tuple] = []           # (od, do, docelowy spadek, stała czasowa)
        self.door_open_until = 0.0
        self.seq = 0
        # Zdarzeń drzwi jest mało, więc po restarcie licznik od zera długo wyglądałby na powtórzone wiadomości.
        # Start od bieżącego czasu sprawia, że numer zawsze rośnie, jak licznik zapisany w serwerze KD.
        self.door_seq = int(time.time())
        self._door_sent: str | None = None    # ostatnio wysłany stan drzwi
        self.running: dict[str, float] = {}   # zdarzenie -> do kiedy trwa

    # ------------------------------------------------------------------ zdarzenia
    def open_door(self, seconds: float) -> None:
        self.door_open_until = max(self.door_open_until, self.clock + seconds)

    def dip(self, delay: float, shift: float, tau: float, seconds: float) -> None:
        self.dips.append((self.clock + delay, self.clock + delay + seconds, shift, tau))

    def trigger(self, kind: str) -> str:
        event = EVENTS[kind]
        seconds = 0.0
        if "door" in event:
            self.open_door(event["door"])
            seconds = event["door"]
        if "dip" in event:
            delay, dip = event["dip"]
            self.dip(delay, **dip)
            seconds = max(seconds, delay + dip["seconds"])
        self.running[kind] = self.clock + seconds
        return event["label"]

    def reset(self) -> None:
        """Drzwi zamknięte, przyczyna spadku usunięta; ciśnienie wraca do normy w kilkanaście sekund."""
        self.dips, self.running, self.door_open_until = [], {}, self.clock

    def announce_door(self) -> None:
        """Po ponownym połączeniu wyślij stan drzwi jeszcze raz, nawet jeśli się nie zmienił."""
        self._door_sent = None

    @property
    def door(self) -> str:
        return "open" if self.clock < self.door_open_until else "closed"

    # ------------------------------------------------------------------ pomiar
    def read(self, dt: float) -> dict:
        """Jeden cykl: pomiar ciśnienia i - tylko przy zmianie - zdarzenie drzwi (inaczej None)."""
        dt = max(0.1, min(dt, 10.0))
        self.clock += dt
        self.dips = [d for d in self.dips if d[1] > self.clock]
        active = [d for d in self.dips if d[0] <= self.clock]
        target, tau = min(((d[2], d[3]) for d in active), default=(0.0, TAU_BACK))
        self.shift += (target - self.shift) * (1 - math.exp(-dt / tau))
        self.pressure.advance(dt)
        value = self.pressure.measure(max(0.0, self.pressure.value + self.shift))
        ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        self.seq += 1
        event = None
        if self.door != self._door_sent:
            self._door_sent = self.door
            self.door_seq += 1
            event = {"ts": ts, "state": self.door, "door": DOOR, "seq": self.door_seq}
        return {"pressure": {"ts": ts, "v": value, "u": self.pressure.unit, "q": "good", "seq": self.seq},
                "status": self.pressure.status(value), "door": event}

    def active(self) -> list[dict]:
        """Trwające zdarzenia, do pokazania w panelu."""
        self.running = {k: until for k, until in self.running.items() if until > self.clock}
        return [{"type": EVENTS[k]["group"], "label": EVENTS[k]["label"], "left": round(until - self.clock)}
                for k, until in self.running.items()]


def scenarios() -> list[dict]:
    return [{"kind": k, "group": e["group"], "label": e["label"], "tip": e["tip"]} for k, e in EVENTS.items()]

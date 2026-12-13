"""Model fizyczny sali operacyjnej widziany przez bramę GW-HVK (HVK-08).

Brama zbiera z czujników sali (HVK-01, HVK-02) i regulatora VAV (HVK-03) cztery parametry
i publikuje je jako osobne tematy (docs/02 § 5):
    smartmed/hvk/<sala>/<id-bramy>/tele/<metryka>   {"ts":..., "v":..., "u":..., "q":"good", "seq":...}
"""
import math
import random
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Tryby pracy sali (HVK-09): wartość zadana Δp sala–korytarz w Pa.
# Sala septyczna/izolacyjna pracuje w podciśnieniu (docs/00 § 3).
MODES = {
    "operation": {"label": "operacja (nadciśnienie)", "dp": 15.0},
    "standby": {"label": "dyżur (obniżony nawiew)", "dp": 5.0},
    "septic_negative": {"label": "septyczny (podciśnienie)", "dp": -15.0},
}


@dataclass
class Metric:
    key: str           # nazwa metryki w temacie
    name: str          # opis w panelu
    unit: str
    setpoint: float
    band: float        # odchyłka od wartości zadanej, po której jest alarm
    theta: float       # szybkość powrotu do wartości zadanej (proces Ornsteina-Uhlenbecka)
    sigma: float       # zmienność procesu
    noise: float       # szum przetwornika
    decimals: int
    value: float = field(init=False)

    def __post_init__(self):
        self.value = self.setpoint

    @property
    def alarm_low(self) -> float:
        return round(self.setpoint - self.band, self.decimals)

    @property
    def alarm_high(self) -> float:
        return round(self.setpoint + self.band, self.decimals)

    def step(self, dt: float) -> float:
        # dokładna dyskretyzacja procesu O-U: stabilna dla każdego interwału, zakłócenie wygasa
        # ze stałą czasową 1/theta (kilka cykli pomiarowych - widać je w panelu i w danych)
        decay = math.exp(-self.theta * dt)
        spread = self.sigma * math.sqrt((1 - decay ** 2) / (2 * self.theta))
        self.value = self.setpoint + (self.value - self.setpoint) * decay + spread * random.gauss(0, 1)
        return round(self.value + random.gauss(0, self.noise), self.decimals)

    def status(self, v: float) -> str:
        if v <= self.alarm_low:
            return "ALARM_LOW"
        if v >= self.alarm_high:
            return "ALARM_HIGH"
        return "OK"


class RoomDevice:
    """Cztery parametry sali operacyjnej; można wymusić zakłócenia i zmienić tryb sali."""

    def __init__(self, device_id: str = "gw-hvk-01", room: str = "or1"):
        self.device_id = device_id
        self.room = room
        self.mode = "operation"
        self.metrics = {m.key: m for m in (
            #      klucz      opis                               jedn.   zadana  pasmo  theta sigma szum  miejsca
            Metric("dp_pa", "Δp sala–korytarz", "Pa", 15.0, 10.0, 0.05, 0.35, 0.15, 1),
            Metric("t_c", "Temperatura", "°C", 20.0, 3.0, 0.03, 0.02, 0.02, 2),
            Metric("rh_pct", "Wilgotność wzgl.", "%", 50.0, 10.0, 0.05, 0.25, 0.1, 1),
            Metric("flow_m3h", "Przepływ nawiewu", "m³/h", 2400.0, 400.0, 0.08, 10.0, 5.0, 0),
        )}
        self.seq = 0
        self.door_open_until = 0.0
        self.sensor_fault = (0.0, 0.0)  # (fałszywa temperatura, do kiedy)
        self.last_status = {k: "OK" for k in self.metrics}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ sterowanie
    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"nieznany tryb: {mode}")
        with self._lock:
            self.mode = mode
            self.metrics["dp_pa"].setpoint = MODES[mode]["dp"]
            self.metrics["flow_m3h"].setpoint = 1600.0 if mode == "standby" else 2400.0

    def disturb(self, kind: str) -> str:
        """Zakłócenia procesu do obserwacji w panelu (i później w danych dla AI)."""
        with self._lock:
            m = self.metrics
            if kind == "door":      # drzwi sali otwarte przez 10 s: Δp prawie znika, potem sala wraca do nastawy
                self.door_open_until = time.monotonic() + 10
                m["dp_pa"].value = random.uniform(0.5, 2.0) * (1 if m["dp_pa"].setpoint >= 0 else -1)
                return "Drzwi sali otwarte na 10 s – Δp spada prawie do zera"
            if kind == "fan":       # awaria wentylatora nawiewu: spada przepływ i Δp, rośnie temperatura
                m["flow_m3h"].value -= random.uniform(900, 1200)
                m["dp_pa"].value *= 0.2
                m["t_c"].value += random.uniform(2.5, 3.5)
                return "Awaria wentylatora nawiewu – spadek przepływu i Δp, wzrost temperatury"
            if kind == "humid":     # awaria nawilżacza
                m["rh_pct"].value += random.uniform(14, 18)
                return "Awaria nawilżacza – skok wilgotności"
            if kind in ("sensor1000", "sensor35"):  # kłamie sam czujnik temperatury, sala się nie zmienia
                value = float(kind.removeprefix("sensor"))
                self.sensor_fault = (value, time.monotonic() + 10)
                return f"Awaria czujnika temperatury – przez 10 s pokazuje {value:g}°C, sala bez zmian"
            raise ValueError(f"nieznane zakłócenie: {kind}")

    # ------------------------------------------------------------------ pomiar
    def read(self, dt: float = 1.0) -> dict:
        """Jeden cykl pomiarowy: wartości wszystkich metryk z tym samym ts i seq."""
        with self._lock:
            dt = max(0.1, min(dt, 10.0))
            self.seq += 1
            ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            out = {}
            door_open = time.monotonic() < self.door_open_until
            for k, m in self.metrics.items():
                if k == "dp_pa" and door_open:   # przy otwartych drzwiach ciśnienia sali i korytarza się wyrównują
                    m.value = random.uniform(0.5, 2.0) * (1 if m.setpoint >= 0 else -1)
                v = m.step(dt)
                if k == "t_c" and time.monotonic() < self.sensor_fault[1]:
                    v = self.sensor_fault[0]
                out[k] = {"payload": {"ts": ts, "v": v, "u": m.unit, "q": "good", "seq": self.seq},
                          "status": m.status(v)}
            return {"ts": ts, "seq": self.seq, "metrics": out}

    def describe(self) -> list[dict]:
        return [{"key": m.key, "name": m.name, "unit": m.unit, "setpoint": m.setpoint,
                 "alarm_low": m.alarm_low, "alarm_high": m.alarm_high, "decimals": m.decimals}
                for m in self.metrics.values()]

"""Model fizyczny sali operacyjnej widziany przez bramę GW-HVK (HVK-08).

Brama zbiera z czujników sali (HVK-01, HVK-02) i regulatora VAV (HVK-03) cztery parametry
i publikuje je jako osobne tematy (docs/02 § 5):
    smartmed/hvk/<sala>/<id-bramy>/tele/<metryka>   {"ts":..., "v":..., "u":..., "q":"good", "seq":...}

Parametry jednej sali są ze sobą powiązane (na tym uczy się sieć korelacji z etapu 5, ../../../edge-ai):
    Δp = szczelność sali · (nawiew / 2400)²         ciśnienie wytwarza wentylator
    RH = para w powietrzu · es(20°C) / es(T)        cieplejsze powietrze mieści więcej pary (wzór Magnusa)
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
    "operation": {"label": "operacja (nadciśnienie)", "dp": 15.0, "flow": 2400.0},
    "standby": {"label": "dyżur (obniżony nawiew)", "dp": 5.0, "flow": 1400.0},
    "septic_negative": {"label": "septyczny (podciśnienie)", "dp": -15.0, "flow": 2400.0},
}
NOMINAL_FLOW = 2400.0   # m³/h
REFERENCE_T = 20.0      # °C, dla niej podana jest wilgotność zadana
SENSOR_BIAS = 1.2       # °C, błąd rozkalibrowanego czujnika: mieści się w dopuszczalnym paśmie ±3°C


def saturation_pressure(t_c: float) -> float:
    """Ciśnienie pary nasyconej [hPa], wzór Magnusa."""
    return 6.112 * math.exp(17.62 * t_c / (243.12 + t_c))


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

    def advance(self, dt: float, target: float | None = None) -> None:
        """Krok procesu. target - wartość, do której wraca proces (domyślnie wartość zadana)."""
        target = self.setpoint if target is None else target
        # dokładna dyskretyzacja procesu O-U: stabilna dla każdego interwału, zakłócenie wygasa
        # ze stałą czasową 1/theta (kilka cykli pomiarowych - widać je w panelu i w danych)
        decay = math.exp(-self.theta * dt)
        spread = self.sigma * math.sqrt((1 - decay ** 2) / (2 * self.theta))
        self.value = target + (self.value - target) * decay + spread * random.gauss(0, 1)

    def measure(self, true_value: float) -> float:
        """Odczyt przetwornika: prawdziwa wartość + szum, zaokrąglone do rozdzielczości czujnika."""
        return round(true_value + random.gauss(0, self.noise), self.decimals)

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
            # value dla dp_pa to Δp przy nominalnym nawiewie (szczelność sali), a dla rh_pct wilgotność
            # przy 20°C (ilość pary); prawdziwe wartości liczy room_state() z nawiewu i temperatury
            Metric("dp_pa", "Δp sala–korytarz", "Pa", 15.0, 10.0, 0.05, 0.08, 0.15, 1),
            Metric("t_c", "Temperatura", "°C", 20.0, 3.0, 0.03, 0.08, 0.02, 2),
            Metric("rh_pct", "Wilgotność wzgl.", "%", 50.0, 10.0, 0.05, 0.12, 0.1, 1),
            Metric("flow_m3h", "Przepływ nawiewu", "m³/h", 2400.0, 400.0, 0.08, 24.0, 5.0, 0),
        )}
        self.seq = 0
        self.door_open_until = 0.0
        self.sensor_fault = (None, 0.0)  # (co pokazuje czujnik temperatury zamiast prawdy, do kiedy)
        self.last_status = {k: "OK" for k in self.metrics}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ sterowanie
    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"nieznany tryb: {mode}")
        with self._lock:
            self.mode = mode
            self.metrics["dp_pa"].setpoint = MODES[mode]["dp"]
            self.metrics["flow_m3h"].setpoint = MODES[mode]["flow"]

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
                m["t_c"].value += random.uniform(2.5, 3.5)   # Δp i wilgotność spadną same (room_state)
                return "Awaria wentylatora nawiewu – spadek przepływu i Δp, wzrost temperatury, spadek wilgotności"
            if kind == "humid":     # awaria nawilżacza
                m["rh_pct"].value += random.uniform(14, 18)
                return "Awaria nawilżacza – skok wilgotności"
            if kind in ("sensor1000", "sensor35"):  # kłamie sam czujnik temperatury, sala się nie zmienia
                value = float(kind.removeprefix("sensor"))
                self.sensor_fault = (lambda real: value, time.monotonic() + 10)
                return f"Awaria czujnika temperatury – przez 10 s pokazuje {value:g}°C, sala bez zmian"
            if kind == "sensor_bias":   # wartość wygląda normalnie, ale nie pasuje do wilgotności
                self.sensor_fault = (lambda real: round(real + SENSOR_BIAS, 2), time.monotonic() + 30)
                return f"Rozkalibrowany czujnik temperatury – przez 30 s zawyża o {SENSOR_BIAS:g}°C, sala bez zmian"
            raise ValueError(f"nieznane zakłócenie: {kind}")

    # ------------------------------------------------------------------ fizyka sali
    def room_state(self) -> dict[str, float]:
        """Prawdziwe wartości w sali (bez szumu czujników), z zależnościami między parametrami."""
        m = self.metrics
        t, flow = m["t_c"].value, max(m["flow_m3h"].value, 0.0)
        dp = m["dp_pa"].value * (flow / NOMINAL_FLOW) ** 2
        rh = m["rh_pct"].value * saturation_pressure(REFERENCE_T) / saturation_pressure(t)
        return {"dp_pa": dp, "t_c": t, "rh_pct": min(max(rh, 0.0), 100.0), "flow_m3h": flow}

    # ------------------------------------------------------------------ pomiar
    def read(self, dt: float = 1.0) -> dict:
        """Jeden cykl pomiarowy: wartości wszystkich metryk z tym samym ts i seq."""
        with self._lock:
            dt = max(0.1, min(dt, 10.0))
            self.seq += 1
            ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            out = {}
            m = self.metrics
            # Δp przy nominalnym nawiewie dla bieżącego trybu: 15 Pa (operacja, dyżur) albo -15 Pa (septyczny)
            tightness = m["dp_pa"].setpoint * (NOMINAL_FLOW / m["flow_m3h"].setpoint) ** 2
            for k, metric in m.items():
                metric.advance(dt, tightness if k == "dp_pa" else None)
            if time.monotonic() < self.door_open_until:   # przez otwarte drzwi ciśnienia sali i korytarza się wyrównują
                m["dp_pa"].value = random.uniform(0.5, 2.0) * (1 if m["dp_pa"].setpoint >= 0 else -1)
            for k, real in self.room_state().items():
                v = m[k].measure(real)
                if k == "t_c" and time.monotonic() < self.sensor_fault[1]:
                    v = self.sensor_fault[0](v)
                out[k] = {"payload": {"ts": ts, "v": v, "u": m[k].unit, "q": "good", "seq": self.seq},
                          "status": m[k].status(v)}
            return {"ts": ts, "seq": self.seq, "metrics": out}

    def describe(self) -> list[dict]:
        return [{"key": m.key, "name": m.name, "unit": m.unit, "setpoint": m.setpoint,
                 "alarm_low": m.alarm_low, "alarm_high": m.alarm_high, "decimals": m.decimals}
                for m in self.metrics.values()]

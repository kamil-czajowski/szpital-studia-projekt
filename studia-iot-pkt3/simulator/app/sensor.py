"""Model fizyczny czujnika ciśnienia (np. przetwornik PT-101 na rurociągu)."""
import math
import random
import threading
from datetime import datetime, timezone


class PressureSensor:
    """Ciśnienie oscyluje wokół wartości zadanej (proces Ornsteina-Uhlenbecka)
    z drobnym szumem pomiarowym; można wymusić chwilowy skok ciśnienia."""

    def __init__(self, sensor_id: str = "PT-101", setpoint: float = 6.0):
        self.sensor_id = sensor_id
        self.setpoint = setpoint          # bar
        self.alarm_low = 4.5              # bar
        self.alarm_high = 7.5             # bar
        self.theta = 0.35                 # szybkość powrotu do wartości zadanej
        self.sigma = 0.12                 # zmienność procesu
        self.noise = 0.01                 # szum przetwornika
        self.value = setpoint
        self.seq = 0
        self._lock = threading.Lock()

    def spike(self, delta: float | None = None) -> None:
        with self._lock:
            self.value += delta if delta is not None else random.choice([-1, 1]) * random.uniform(1.8, 2.6)

    def read(self, dt: float = 1.0) -> dict:
        with self._lock:
            dt = max(0.1, min(dt, 10.0))
            self.value += self.theta * (self.setpoint - self.value) * dt \
                + self.sigma * math.sqrt(dt) * random.gauss(0, 1)
            self.value = max(0.0, self.value)
            measured = max(0.0, self.value + random.gauss(0, self.noise))
            self.seq += 1
            if measured >= self.alarm_high:
                status = "ALARM_HIGH"
            elif measured <= self.alarm_low:
                status = "ALARM_LOW"
            else:
                status = "OK"
            return {
                "sensor_id": self.sensor_id,
                "seq": self.seq,
                "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "pressure": round(measured, 3),
                "unit": "bar",
                "setpoint": self.setpoint,
                "status": status,
            }

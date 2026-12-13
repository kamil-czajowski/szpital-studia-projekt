"""The lab simulator (sensor.py) driven by a simulated clock: hours of telemetry in seconds.

Training data, metrics and evaluate_diagnosis.py all use it, so there is one room model, not two.
"""
from __future__ import annotations

import importlib.util
import random
from pathlib import Path
from types import SimpleNamespace

SENSOR_PY = (Path(__file__).resolve().parents[2] / "Broker mqtt i symulator telemetrii" / "simulator" / "app"
             / "sensor.py")
DT_SECONDS = 2.0  # simulator publishes every 2 seconds
METRICS = ["dp_pa", "t_c", "rh_pct", "flow_m3h"]

_spec = importlib.util.spec_from_file_location("lab_sensor", SENSOR_PY)
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)
_clock = 0.0
lab.time = SimpleNamespace(monotonic=lambda: _clock)


class LabRoom:
    """One operating room. Uses Python's `random`, so seed it before creating rooms."""

    def __init__(self, temperature: float | None = None, airflow: float | None = None):
        self.device = lab.RoomDevice()
        self.params = self.device.metrics
        if temperature is not None:
            self.params["t_c"].setpoint = self.params["t_c"].value = temperature
        if airflow is not None:  # lower airflow means lower pressure, as in the standby mode
            self.params["flow_m3h"].setpoint = self.params["flow_m3h"].value = airflow
            self.params["dp_pa"].setpoint = 15.0 * (airflow / lab.NOMINAL_FLOW) ** 2

    def read(self) -> list[float]:
        global _clock
        _clock += DT_SECONDS
        return [x["payload"]["v"] for x in self.device.read(DT_SECONDS)["metrics"].values()]


def normal_run(seed: int, length: int) -> list[list[float]]:
    """One continuous run of normal operation."""
    random.seed(seed)
    room = LabRoom()
    return [room.read() for _ in range(length)]

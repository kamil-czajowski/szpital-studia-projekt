"""Symulator bramy GW-HVK sali operacyjnej (4 parametry) z panelem WWW (FastAPI).

Tematy wg docs/02 § 5:  smartmed/hvk/<sala>/<id>/{tele/<metryka>, state, evt/alarm, cmd/#, ack/<polecenie>}

Obok bramy działają dwa osobne urządzenia (app/oxygen.py): czujnik ciśnienia tlenu esp-gaz-p-03
i serwer kontroli dostępu kd-srv-01. Każde łączy się własnym certyfikatem, bo ACL nie pozwala
bramie pisać w cudzej gałęzi.
"""
import json
import os
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.mqtt_manager import EventLog, MqttManager, available_client_certs
from app.oxygen import DOOR_BASE, DOOR_ID, EVENTS, GAS_BASE, GAS_ID, OxygenSite
from app.oxygen import scenarios as oxygen_scenarios
from app.sensor import ATTACKS, FAILURES, MODES, RoomDevice, scenarios

STATIC = Path(__file__).resolve().parent.parent / "static"


def env(name: str, default: str) -> str:
    return os.getenv(name, default)


DEVICE_ID = env("DEVICE_ID", "gw-hvk-01")
ROOM = env("ROOM", "or1")
BASE = f"smartmed/hvk/{ROOM}/{DEVICE_ID}"

DEFAULTS = {
    "host": env("MQTT_HOST", "emqx"),
    "plain_port": int(env("MQTT_PLAIN_PORT", "1883")),
    "tls_port": int(env("MQTT_TLS_PORT", "8883")),
    "tls": env("MQTT_TLS", "true").lower() in ("1", "true", "yes"),
    "tls_version": env("MQTT_TLS_VERSION", "1.2"),
    "verify": True,
    "ca_file": env("MQTT_CA_FILE", "/certs/ca.crt"),
    "client_id": env("MQTT_CLIENT_ID", f"{DEVICE_ID}-{socket.gethostname()[:6]}"),
    "username": env("MQTT_USERNAME", DEVICE_ID),
    "client_cert": env("MQTT_CLIENT_CERT", DEVICE_ID),
    "password": env("MQTT_PASSWORD", ""),
    "scada_user": env("SCADA_USERNAME", "nodered-01"),
    "scada_password": env("SCADA_PASSWORD", ""),
    "device_id": DEVICE_ID,
    "room": ROOM,
    "telemetry_prefix": f"{BASE}/tele",
    "status_topic": f"{BASE}/state",
    "command_topic": f"{BASE}/cmd/#",
    "event_topic": f"{BASE}/evt/alarm",
    "ack_prefix": f"{BASE}/ack",
    "interval": float(env("PUBLISH_INTERVAL", "2")),
    "qos": int(env("PUBLISH_QOS", "1")),
    "modes": {k: v["label"] for k, v in MODES.items()},
    "scenarios": scenarios(),
    "oxygen_scenarios": oxygen_scenarios(),
}

log = EventLog()
device = RoomDevice(DEVICE_ID, ROOM)
site = OxygenSite()
site_history: list[dict] = []
history: list[dict] = []
history_lock = threading.Lock()


def now_ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Publisher:
    """Wątek cyklicznie wysyłający pomiary: w każdym cyklu 4 publikacje bramy (po jednej na metrykę)
    i ciśnienie tlenu; stan drzwi serwerowni tylko przy zmianie."""

    def __init__(self):
        self.running = False
        self.interval = DEFAULTS["interval"]
        self.qos = DEFAULTS["qos"]
        self.prefix = DEFAULTS["telemetry_prefix"]
        self._wake = threading.Event()
        self._last = time.monotonic()
        threading.Thread(target=self._loop, daemon=True, name="publisher").start()

    def publish_once(self) -> dict:
        now = time.monotonic()
        dt, self._last = now - self._last, now
        self._publish_site(dt)
        reading = device.read(dt)
        for note in device.pop_notes():
            log.add("info", note)
        with history_lock:
            history.append({"t": time.time(), "seq": reading["seq"],
                            "v": {k: x["payload"]["v"] for k, x in reading["metrics"].items()},
                            "s": {k: x["status"] for k, x in reading["metrics"].items()}})
            del history[:-120]
        result = {"ok": True}
        for key, x in reading["metrics"].items():
            res = mqtt_mgr.publish(f"{self.prefix}/{key}", x["payload"], qos=self.qos, kind="telemetry")
            if not res["ok"]:
                result = res
                break
            self._alarm_event(key, x)
        return result

    def _publish_site(self, dt: float) -> None:
        """Tlen i drzwi: osobne urządzenia, więc ich błąd nie zatrzymuje pomiarów sali."""
        if not site_connected():
            return
        with site_lock:
            reading = site.read(dt)
            site_history.append({"v": reading["pressure"]["v"], "s": reading["status"]})
            del site_history[:-120]
        site_mqtt[GAS_ID].publish(f"{GAS_BASE}/tele/p_kpa", reading["pressure"], qos=self.qos, kind="telemetry")
        if reading["door"]:
            site_mqtt[DOOR_ID].publish(f"{DOOR_BASE}/evt/door", reading["door"], qos=1, kind="event")

    def _alarm_event(self, key: str, x: dict) -> None:
        """Zdarzenie evt/alarm przy wejściu metryki w alarm i powrocie do normy."""
        prev, cur = device.last_status[key], x["status"]
        if prev == cur:
            return
        device.last_status[key] = cur
        evt = {"ts": x["payload"]["ts"], "metric": key, "state": cur, "v": x["payload"]["v"],
               "u": x["payload"]["u"], "seq": x["payload"]["seq"]}
        mqtt_mgr.publish(DEFAULTS["event_topic"], evt, qos=1, kind="event")

    def _loop(self):
        while True:
            self._wake.wait(self.interval)
            self._wake.clear()
            if self.running:
                res = self.publish_once()
                if not res["ok"] and mqtt_mgr.state == "disconnected":
                    self.running = False
                    log.add("warn", "Zatrzymano wysyłanie pomiarów - brak połączenia")

    def poke(self):
        self._wake.set()


# ---------------------------------------------------------------- polecenia z SCADA (Node-RED)
last_mode_seq = 0


def ack(name: str, req, result: str, reason: str | None = None) -> None:
    body = {"ts": now_ts(), "req": req, "result": result}
    if reason:
        body["reason"] = reason
    mqtt_mgr.publish(f"{DEFAULTS['ack_prefix']}/{name}", body, qos=1, kind="ack")


def handle_command(topic: str, text: str) -> None:
    """cmd/config: {"cmd":"set_interval","value":1} | {"cmd":"start"} | {"cmd":"stop"}
    cmd/mode:   {"mode":"septic_negative","req":"CHG-0142","approved_by":["op.kowalski","kier.nowak"],"seq":312}
                (ADR-06: dwie różne osoby zatwierdzające, rosnący seq = ochrona przed powtórzeniem)"""
    base = DEFAULTS["command_topic"][:-1]          # ".../cmd/"
    if not topic.startswith(base):
        return
    name = topic[len(base):]
    try:
        cmd = json.loads(text)
        if not isinstance(cmd, dict):
            raise ValueError
    except ValueError:
        log.add("warn", f"Polecenie na '{topic}' nie jest obiektem JSON - zignorowano")
        return
    req = cmd.get("req")

    if name == "config":
        c, value = cmd.get("cmd"), cmd.get("value")
        if c == "set_interval" and isinstance(value, (int, float)) and 0.2 <= value <= 3600:
            publisher.interval = float(value)
            publisher.poke()
            log.add("ok", f"Polecenie SCADA: interwał pomiarów = {value} s")
        elif c == "start":
            publisher.running = True
            publisher.poke()
            log.add("ok", "Polecenie SCADA: start pomiarów")
        elif c == "stop":
            publisher.running = False
            log.add("ok", "Polecenie SCADA: stop pomiarów")
        else:
            log.add("warn", f"Odrzucono nieznane polecenie konfiguracji: {text}")
            return ack("config", req, "rejected", "unknown_command")
        return ack("config", req, "accepted")

    if name == "mode":
        global last_mode_seq
        mode, seq, approvers = cmd.get("mode"), cmd.get("seq"), cmd.get("approved_by")
        reason = None
        if mode not in MODES:
            reason = "unknown_mode"
        elif not isinstance(approvers, list) or len({str(a) for a in approvers}) < 2:
            reason = "dual_approval_required"
        elif not isinstance(seq, int) or seq <= last_mode_seq:
            reason = "replayed_or_missing_seq"
        if reason:
            log.add("error", f"Brama odrzuciła zmianę trybu sali: {reason}", text)
            return ack("mode", req, "rejected", reason)
        last_mode_seq = seq
        device.set_mode(mode)
        log.add("ok", f"Polecenie SCADA: tryb sali {ROOM.upper()} = {MODES[mode]['label']}",
                f"zlecenie {req}, zatwierdzili: {', '.join(map(str, approvers))}")
        return ack("mode", req, "accepted")

    log.add("warn", f"Nieobsługiwany temat polecenia: {topic}")


class DeviceLog:
    """Dziennik z nazwą urządzenia przed komunikatem - w panelu widać, które z trzech się odezwało."""

    def __init__(self, name: str):
        self.name = name

    def add(self, level: str, message: str, detail: str | None = None) -> None:
        log.add(level, f"[{self.name}] {message}", detail)


mqtt_mgr = MqttManager(log, on_message=handle_command)
site_mqtt = {cn: MqttManager(DeviceLog(cn)) for cn in (GAS_ID, DOOR_ID)}
site_lock = threading.Lock()


def site_connected() -> bool:
    return all(m.state == "connected" for m in site_mqtt.values())


def connect_site(main: dict) -> None:
    """Tlen i drzwi łączą się z tym samym brokerem, ale zawsze własnymi certyfikatami (mTLS)."""
    for cn, base in ((GAS_ID, GAS_BASE), (DOOR_ID, DOOR_BASE)):
        res = site_mqtt[cn].connect({**main, "client_cert": cn, "username": cn, "password": "",
                                     "client_id": f"{cn}-{socket.gethostname()[:6]}",
                                     "status_topic": f"{base}/state", "command_topic": ""})
        if not res["ok"] and "Brak certyfikatu klienta" in res["error"]:
            log.add("warn", f"Brak certyfikatu {cn} - uruchom ./scripts/generate-certs.sh i połącz ponownie")
    with site_lock:
        site.announce_door()


def disconnect_site() -> None:
    for m in site_mqtt.values():
        m.disconnect(quiet=True)


publisher = Publisher()

app = FastAPI(title="Symulator bramy GW-HVK sali operacyjnej")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_stale_panel(request, call_next):
    """Panel zawsze pyta serwer o aktualne pliki (po przebudowie obrazu przeglądarka nie bierze starych z cache)."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ---------------------------------------------------------------- modele żądań
class ConnectReq(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    tls: bool = False
    tls_version: str = "1.2"
    verify: bool = True
    ca_file: str = "/certs/ca.crt"
    client_cert: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_.-]*$")  # CN; "" = bez certyfikatu
    client_id: str = Field(min_length=1, max_length=64)
    username: str = ""
    password: str = ""
    status_topic: str = ""
    command_topic: str = ""


class SensorReq(BaseModel):
    prefix: str | None = None
    interval: float | None = Field(default=None, ge=0.2, le=3600)
    qos: int | None = Field(default=None, ge=0, le=2)
    mode: str | None = None


class DisturbReq(BaseModel):
    kind: str = Field(max_length=32)


class PublishReq(BaseModel):
    topic: str = Field(min_length=1)
    payload: str = ""
    qos: int = Field(default=1, ge=0, le=2)
    retain: bool = False


class SubscribeReq(BaseModel):
    topic: str = Field(min_length=1)
    qos: int = Field(default=1, ge=0, le=2)


# ---------------------------------------------------------------- endpointy
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/defaults")
def defaults():
    return {**DEFAULTS, "client_certs": available_client_certs()}


def site_state() -> dict:
    with site_lock:
        p = site.pressure
        return {"connected": site_connected(), "door": site.door, "active": site.active(),
                "last": site_history[-1] if site_history else None, "history": [x["v"] for x in site_history],
                "pressure": {"unit": p.unit, "setpoint": p.setpoint, "alarm_low": p.alarm_low,
                             "alarm_high": p.alarm_high, "decimals": p.decimals},
                "gas_topic": f"{GAS_BASE}/tele/p_kpa", "door_topic": f"{DOOR_BASE}/evt/door"}


@app.get("/api/state")
def state(after: int = 0):
    with history_lock:
        hist = list(history)
    return {
        "mqtt": mqtt_mgr.status(),
        "sensor": {
            "running": publisher.running,
            "interval": publisher.interval,
            "qos": publisher.qos,
            "prefix": publisher.prefix,
            "device_id": device.device_id,
            "room": device.room,
            "mode": device.mode,
            "metrics": device.describe(),
            "last": hist[-1] if hist else None,
            "active": device.active(),
        },
        "site": site_state(),
        "history": hist,
        "events": log.since(after),
    }


@app.post("/api/connect")
def connect(req: ConnectReq):
    publisher.running = False
    device.last_status = {k: "OK" for k in device.metrics}
    disconnect_site()
    res = mqtt_mgr.connect(req.model_dump())
    if res["ok"] and req.tls:   # na 1883 (dowód „przed”) te urządzenia nie mają kont
        connect_site(req.model_dump())
    return JSONResponse(res, status_code=200 if res["ok"] else 400)


@app.post("/api/disconnect")
def disconnect():
    publisher.running = False
    mqtt_mgr.disconnect()
    disconnect_site()
    return {"ok": True}


@app.post("/api/sensor/config")
def sensor_config(req: SensorReq):
    if req.prefix is not None:
        publisher.prefix = req.prefix.strip().rstrip("/")
    if req.interval is not None:
        publisher.interval = req.interval
        publisher.poke()
    if req.qos is not None:
        publisher.qos = req.qos
    if req.mode is not None and req.mode != device.mode:
        if req.mode not in MODES:
            return JSONResponse({"ok": False, "error": "Nieznany tryb sali"}, status_code=400)
        device.set_mode(req.mode)
        log.add("info", f"Lokalna zmiana trybu sali (panel sali): {MODES[req.mode]['label']}")
    return {"ok": True}


@app.post("/api/sensor/start")
def sensor_start():
    if mqtt_mgr.state != "connected":
        return JSONResponse({"ok": False, "error": "Najpierw połącz się z brokerem"}, status_code=400)
    publisher.running = True
    publisher.poke()
    log.add("info", f"Start cyklicznego wysyłania co {publisher.interval:g} s na '{publisher.prefix}/#' (4 metryki)")
    return {"ok": True}


@app.post("/api/sensor/stop")
def sensor_stop():
    if publisher.running:
        log.add("info", "Zatrzymano cykliczne wysyłanie")
    publisher.running = False
    return {"ok": True}


@app.post("/api/sensor/once")
def sensor_once():
    res = publisher.publish_once()
    return JSONResponse(res, status_code=200 if res["ok"] else 400)


@app.post("/api/sensor/disturb")
def sensor_disturb(req: DisturbReq):
    if req.kind in ATTACKS:
        log.add("error", device.disturb(req.kind))
    elif req.kind in FAILURES:
        log.add("warn", f"AWARIA: {device.disturb(req.kind)}")
    elif req.kind in EVENTS:
        if not site_connected():
            return JSONResponse({"ok": False, "error": "Czujnik tlenu i drzwi nie są połączone (potrzebne mTLS)"},
                                status_code=400)
        level, name = {"normal": ("info", "Zdarzenie"), "attack": ("error", "ATAK"),
                       "failure": ("warn", "AWARIA")}[EVENTS[req.kind]["group"]]
        with site_lock:
            log.add(level, f"{name}: {site.trigger(req.kind)}")
    else:
        return JSONResponse({"ok": False, "error": "Nieznany scenariusz"}, status_code=400)
    if not publisher.running:
        log.add("info", "Pomiary są zatrzymane – kliknij Start, żeby zobaczyć przebieg")
    return {"ok": True}


@app.post("/api/sensor/reset")
def sensor_reset():
    with site_lock:
        site.reset()
    log.add("ok", device.reset())
    return {"ok": True}


@app.post("/api/publish")
def publish(req: PublishReq):
    res = mqtt_mgr.publish(req.topic.strip(), req.payload, qos=req.qos, retain=req.retain)
    return JSONResponse(res, status_code=200 if res["ok"] else 400)


@app.post("/api/subscribe")
def subscribe(req: SubscribeReq):
    res = mqtt_mgr.subscribe(req.topic.strip(), qos=req.qos)
    return JSONResponse(res, status_code=200 if res["ok"] else 400)


@app.post("/api/log/clear")
def clear_log():
    log.clear()
    return {"ok": True}

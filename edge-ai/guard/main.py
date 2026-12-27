"""Smart-Med AI guard (ai-guard-01): reads telemetry from EMQX over mTLS, raises alarms.

Reads:   smartmed/hvk/+/+/tele/#   operating rooms (monitor.py)
         smartmed/gaz/+/+/tele/#   oxygen pressure (oxygen.py)
         smartmed/kd/+/+/evt/#     door of the OT server room (oxygen.py)
Writes:  smartmed/mon/<place>/ai-guard-01/{ai/anomaly_score, evt/alarm, state}
It has no right to publish commands (cmd), so it cannot control the ventilation.
"""
import json
import os
import ssl
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import paho.mqtt.client as mqtt

from guard.alerts import ALERTS
from guard.correlation import Correlation
from guard.detector import Detector
from guard.events import EventNetwork
from guard.monitor import Monitor
from guard.oxygen import DOOR_PLACE, OxygenModel, OxygenWatch

HERE = Path(__file__).resolve().parent
CN = os.getenv("GUARD_CN", "ai-guard-01")
BASE = f"smartmed/mon/{os.getenv('GUARD_PLACE', 'serwerownia-ot')}/{CN}"
TOPICS = ["smartmed/hvk/+/+/tele/#", "smartmed/gaz/+/+/tele/#", "smartmed/kd/+/+/evt/#"]

lock = threading.Lock()
history: deque = deque(maxlen=50)
broker = {"connected": False, "problem": None}


def now_ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log(text: str) -> None:
    print(f"{now_ts()} {text}", flush=True)


def broker_problem(text: str) -> None:
    broker["connected"] = False
    if broker["problem"] != text:  # paho retries every few seconds; log each problem once
        broker["problem"] = text
        log(f"Brak połączenia z brokerem: {text}")


def publish(topic: str, body: dict) -> None:
    # Offline: the local alarm (log and panel) still works, old scores are not queued.
    if broker["connected"]:
        client.publish(f"{BASE}/{topic}", json.dumps(body, ensure_ascii=False), qos=1)


def on_event(event: dict) -> None:
    kind, source = event["type"], event["source"]
    if kind == "score":
        publish("ai/anomaly_score", {"ts": event["ts"], "v": event["score"], "u": "x_threshold", "q": "good",
                                     "seq": event["seq"], "src": source, "anomaly": event["anomaly"],
                                     **event["models"], "status": event["status"], "todo": event["todo"]})
        return
    if kind == "door":
        log(f"DRZWI  {source}  {event['door']}: {'otwarte' if event['state'] == 'open' else 'zamknięte'}")
        return
    if kind == "gap":
        log(f"UWAGA  {source}  luka w numeracji: {event['detail']}")
        return
    state = "ALARM" if kind == "alarm" else "OK"
    log(f"{state:<6} {source}  {event['title']}: {event['detail']}")
    # status and todo describe the whole room after this event, the other fields only this alarm.
    entry = {"ts": now_ts(), "src": source, "state": state, "cause": event["cause"], "diagnosis": event["event"],
             **{key: event[key] for key in ("title", "detail", "advice", "status", "todo")}}
    history.appendleft(entry)
    publish("evt/alarm", entry)


MODELS = HERE.parent / "models"
monitor = Monitor(Detector(MODELS / "model_int8.json"), Correlation(MODELS / "correlation_int8.json"),
                  EventNetwork(MODELS / "events_int8.json"), on_event)
oxygen = OxygenWatch(OxygenModel(MODELS / "oxygen_int8.json"), on_event)


def on_connect(c, userdata, flags, reason, properties) -> None:
    if reason.is_failure:
        return broker_problem(f"odrzucone ({reason})")
    broker.update(connected=True, problem=None)
    c.subscribe([(topic, 1) for topic in TOPICS])
    c.publish(f"{BASE}/state", "online", qos=1, retain=True)
    log(f"Połączono z brokerem (mTLS, CN={CN}), subskrypcje: {', '.join(TOPICS)}")


def on_subscribe(c, userdata, mid, reasons, properties) -> None:
    for topic, reason in zip(TOPICS, reasons):
        if reason.is_failure:
            log(f"Broker odrzucił subskrypcję {topic}: {reason} (sprawdź acl.conf)")


def on_disconnect(c, userdata, flags, reason, properties) -> None:
    broker_problem(str(reason))


def on_connect_fail(c, userdata) -> None:
    broker_problem("broker nie odpowiada albo odrzucił certyfikat")


def on_message(c, userdata, msg) -> None:
    _, zone, place, device, _, metric = (msg.topic.split("/", 5) + [""] * 6)[:6]
    try:
        payload = json.loads(msg.payload)
    except (ValueError, RecursionError):
        payload = None
    if not isinstance(payload, dict):
        payload = {}  # not JSON: the monitor reports it as a bad value
    name, now = f"{place}/{device}", time.monotonic()
    with lock:
        if zone == "hvk":
            monitor.message(name, metric, payload, now)
        elif zone == "gaz" and metric == "p_kpa":
            oxygen.message(name, payload, now)
        elif zone == "kd" and place == DOOR_PLACE and metric == "door":
            oxygen.door(name, payload, now)


def alarm_list(source) -> list[dict]:
    return [{"title": ALERTS[key].title, "cause": ALERTS[key].cause, "detail": detail, "advice": ALERTS[key].advice}
            for key, detail in source.alarms.items()]


def oxygen_snapshot() -> dict | None:
    if not oxygen.sensors:
        return None
    now = time.monotonic()
    open_ago = None if oxygen.last_open_at is None else round(now - oxygen.last_open_at)
    return {
        "normal": oxygen.model.normal,
        "door": {"known": oxygen.door_known, "open": oxygen.door_open, "open_ago": open_ago,
                 "recent": oxygen.door_recent(now), "alarms": [a for s in oxygen.doors.values() for a in alarm_list(s)]},
        "sensors": [{"name": s.name, "pressure": s.pressure, "samples": s.samples, "anomalies": s.anomalies,
                     "seq_gaps": s.seq_gaps, "alarms": alarm_list(s), "scores": [[v] for v in s.scores]}
                    for s in sorted(oxygen.sensors.values(), key=lambda s: s.name)],
    }


def snapshot() -> dict:
    with lock:
        return {
            "broker": broker["connected"],
            "metrics": monitor.detector.metrics,
            "sources": [{
                "name": s.name, "values": s.values, "expected": s.expected, "samples": s.samples, "anomalies": s.anomalies,
                "seq_gaps": s.seq_gaps, "false_metrics": s.false_metrics,
                "alarms": alarm_list(s),
                "scores": list(s.scores),
            } for s in sorted(monitor.sources.values(), key=lambda s: s.name)],
            "oxygen": oxygen_snapshot(),
            "history": list(history),
        }


class Panel(BaseHTTPRequestHandler):
    """Read-only panel: the lab stand-in for the alarm lamp (MON-02)."""

    def do_GET(self):
        if self.path == "/":
            body, kind = (HERE / "index.html").read_bytes(), "text/html; charset=utf-8"
        elif self.path == "/api/state":
            body, kind = json.dumps(snapshot(), ensure_ascii=False).encode(), "application/json; charset=utf-8"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CN, protocol=mqtt.MQTTv5)


def main() -> None:
    certs = Path(os.getenv("CERT_DIR", "/certs"))
    client.tls_set(ca_certs=str(certs / "ca.crt"), certfile=str(certs / f"{CN}.crt"), keyfile=str(certs / f"{CN}.key"),
                   tls_version=ssl.PROTOCOL_TLS_CLIENT)
    client.will_set(f"{BASE}/state", "offline", qos=1, retain=True)
    client.on_connect, client.on_disconnect, client.on_connect_fail = on_connect, on_disconnect, on_connect_fail
    client.on_subscribe, client.on_message = on_subscribe, on_message
    client.reconnect_delay_set(1, 15)
    client.connect_async(os.getenv("MQTT_HOST", "emqx"), int(os.getenv("MQTT_TLS_PORT", "8883")), keepalive=15)
    client.loop_start()
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 8001), Panel).serve_forever, daemon=True).start()
    log(f"Strażnik AI działa, panel: http://localhost:8001, próg modelu = {monitor.detector.threshold}")
    while True:
        time.sleep(1)
        with lock:
            monitor.tick(time.monotonic())
            oxygen.tick(time.monotonic())


if __name__ == "__main__":
    main()

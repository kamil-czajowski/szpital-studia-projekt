"""Smart-Med AI guard (ai-guard-01): reads telemetry from EMQX over mTLS, raises alarms.

Reads:   smartmed/hvk/+/+/tele/#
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

from guard.correlation import Correlation
from guard.detector import Detector
from guard.monitor import Monitor

HERE = Path(__file__).resolve().parent
CN = os.getenv("GUARD_CN", "ai-guard-01")
BASE = f"smartmed/mon/{os.getenv('GUARD_PLACE', 'serwerownia-ot')}/{CN}"
TELEMETRY = "smartmed/hvk/+/+/tele/#"
CAUSES = {
    "anomaly": "anomalia procesu (model AI)",
    "mismatch": "pomiary nie pasują do siebie (awaria czujnika albo atak)",
    "no_data": "brak danych z bramy",
    "bad_value": "niemożliwa albo uszkodzona wartość",
    "old_seq": "powtórzony albo stary numer seq (możliwe wstrzyknięcie)",
}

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
                                     "kmeans": event["kmeans"], "correlation": event["correlation"]})
        return
    if kind == "gap":
        log(f"UWAGA  {source}  luka w numeracji: {event['detail']}")
        return
    state = "ALARM" if kind == "alarm" else "OK"
    cause = CAUSES[event["cause"]]
    log(f"{state:<6} {source}  {cause}: {event['detail']}")
    entry = {"ts": now_ts(), "src": source, "state": state, "cause": event["cause"], "detail": event["detail"]}
    history.appendleft({**entry, "cause_text": cause})
    publish("evt/alarm", entry)


MODELS = HERE.parent / "models"
monitor = Monitor(Detector(MODELS / "model_int8.json"), Correlation(MODELS / "correlation_int8.json"), on_event)


def on_connect(c, userdata, flags, reason, properties) -> None:
    if reason.is_failure:
        return broker_problem(f"odrzucone ({reason})")
    broker.update(connected=True, problem=None)
    c.subscribe(TELEMETRY, qos=1)
    c.publish(f"{BASE}/state", "online", qos=1, retain=True)
    log(f"Połączono z brokerem (mTLS, CN={CN}), subskrypcja {TELEMETRY}")


def on_subscribe(c, userdata, mid, reasons, properties) -> None:
    for reason in reasons:
        if reason.is_failure:
            log(f"Broker odrzucił subskrypcję {TELEMETRY}: {reason} (sprawdź acl.conf)")


def on_disconnect(c, userdata, flags, reason, properties) -> None:
    broker_problem(str(reason))


def on_connect_fail(c, userdata) -> None:
    broker_problem("broker nie odpowiada albo odrzucił certyfikat")


def on_message(c, userdata, msg) -> None:
    _, _, room, device, _, metric = (msg.topic.split("/", 5) + [""] * 6)[:6]
    try:
        payload = json.loads(msg.payload)
    except (ValueError, RecursionError):
        payload = None
    if not isinstance(payload, dict):
        payload = {}  # not JSON: the monitor reports it as a bad value
    with lock:
        monitor.message(f"{room}/{device}", metric, payload, time.monotonic())


def snapshot() -> dict:
    with lock:
        return {
            "broker": broker["connected"],
            "metrics": monitor.detector.metrics,
            "sources": [{
                "name": s.name, "values": s.values, "expected": s.expected, "samples": s.samples, "anomalies": s.anomalies,
                "seq_gaps": s.seq_gaps, "alarm": ", ".join(dict.fromkeys(CAUSES[c] for c, _ in s.alarms.values())),
                "details": [d for _, d in s.alarms.values()], "false_metrics": sorted(s.false_metrics),
                "scores": list(s.scores),
            } for s in sorted(monitor.sources.values(), key=lambda s: s.name)],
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


if __name__ == "__main__":
    main()

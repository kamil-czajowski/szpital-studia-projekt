"use strict";

const $ = (id) => document.getElementById(id);
let D = {};             // wartości domyślne z serwera
let mode = "plain";     // plain | tls
let lastEventId = 0;
let lastState = null;
let formDirty = false;  // nie nadpisuj pól czujnika, gdy użytkownik je edytuje

// ------------------------------------------------------------------ helpers
async function api(path, body) {
  const opts = body === undefined ? { method: "POST" } :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (_) { /* brak treści */ }
  if (!res.ok) {
    const msg = data.error || (data.detail && JSON.stringify(data.detail)) || res.statusText;
    toast(msg, true);
    throw new Error(msg);
  }
  return data;
}

let toastTimer;
function toast(msg, isErr = false) {
  const t = $("toast");
  t.textContent = msg;
  t.className = "toast" + (isErr ? " err" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 4500);
}

// ------------------------------------------------------------------ połączenie
function setMode(m, setPort = true) {
  mode = m;
  document.querySelectorAll(".seg").forEach((b) =>
    b.setAttribute("aria-checked", String(b.dataset.mode === m)));
  $("tlsBox").hidden = m !== "tls";
  if (setPort) $("port").value = m === "tls" ? D.tls_port : D.plain_port;
  $("modeHint").textContent = m === "tls"
    ? "Ruch szyfrowany, obustronne uwierzytelnienie: broker wymaga certyfikatu klienta, a loginem jest jego CN " +
      "(login i hasło z formularza są na 8883 ignorowane). W Wiresharku: handshake TLS i „Application Data”."
    : "Ruch jawny (port domyślnie wyłączony – MQTT_PLAIN_ENABLE=true): temat, treść oraz login i hasło " +
      "widać w Wiresharku jako zwykły tekst.";
}

// [login, hasło (tylko 1883), certyfikat klienta (CN, tylko 8883)]
const ACCOUNTS = () => ({
  device: [D.username, D.password, D.device_id],
  scada: [D.scada_user, D.scada_password, D.scada_user],
  injector: ["test-injector-01", "", "test-injector-01"],
  nocert: [D.username, D.password, ""],
  bad: [D.username, "zle-haslo", D.device_id],
  anon: ["", "", ""],
});

function fillClientCerts() {
  const sel = $("clientCert");
  sel.innerHTML = "";
  const none = document.createElement("option");
  none.value = "";
  none.textContent = "(brak – test odrzucenia przez broker)";
  sel.append(none);
  for (const cn of D.client_certs || []) {
    const o = document.createElement("option");
    o.value = cn;
    o.textContent = `CN=${cn}`;
    sel.append(o);
  }
}

function applyAccount() {
  const acc = ACCOUNTS()[$("account").value];
  if (!acc) return;
  [$("username").value, $("password").value] = acc;
  const cert = acc[2];
  $("clientCert").value = (D.client_certs || []).includes(cert) ? cert : "";
}

function identity() {
  return mode === "tls" ? $("clientCert").value : $("username").value.trim();
}

async function connect() {
  const btn = $("btnConnect");
  btn.disabled = true;
  btn.textContent = "Łączenie…";
  try {
    await api("/api/connect", {
      host: $("host").value.trim(),
      port: Number($("port").value),
      tls: mode === "tls",
      tls_version: $("tlsVersion").value,
      verify: $("verify").checked,
      ca_file: $("caFile").value.trim(),
      client_cert: $("clientCert").value,
      client_id: $("clientId").value.trim(),
      username: $("username").value.trim(),
      password: $("password").value,
      // stan (LWT) i polecenia tylko dla tożsamości bramy (inne konta nie mają do nich praw);
      // na 8883 tożsamością jest CN certyfikatu, na 1883 - login
      status_topic: identity() === D.device_id ? D.status_topic : "",
      command_topic: identity() === D.device_id ? D.command_topic : "",
    });
    toast(mode === "tls" ? "Połączono przez mTLS" : "Połączono (bez szyfrowania)");
  } catch (_) { /* toast już pokazany */ }
  finally {
    btn.disabled = false;
    btn.textContent = "Połącz";
    poll();
  }
}

// ------------------------------------------------------------------ czujnik
async function pushSensorConfig() {
  await api("/api/sensor/config", {
    prefix: $("prefix").value.trim(),
    interval: Number($("interval").value),
    qos: Number($("qos").value),
    mode: $("mode").value,
  });
  formDirty = false;
}

// ------------------------------------------------------------------ render
function renderConn(m) {
  const pill = $("connPill");
  let cls = "pill-off", txt = "Rozłączono";
  if (m.state === "connecting") { cls = "pill-wait"; txt = "Łączenie…"; }
  if (m.state === "connected") {
    cls = m.tls ? "pill-tls" : "pill-plain";
    const who = m.tls ? (m.client_cert ? `CN=${m.client_cert}` : "bez certyfikatu") : (m.username || "anonim");
    txt = `${m.tls ? "mTLS" : "Bez szyfrowania"} · ${m.host}:${m.port} · ${who}`;
  }
  pill.className = "pill " + cls;
  $("connText").textContent = txt;
  $("btnDisconnect").disabled = m.state === "disconnected";

  const info = $("tlsInfo");
  if (m.state === "connected" && m.tls_info) {
    const t = m.tls_info;
    info.innerHTML = "";
    for (const [k, v] of [["Protokół", t.version], ["Szyfr", t.cipher], ["Certyfikat brokera", t.subject],
                          ["Wystawca", t.issuer], ["Ważny do", t.not_after || "—"],
                          ["Certyfikat klienta", t.client_cert || "brak"]]) {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = v;
      info.append(dt, dd);
    }
    info.hidden = false;
  } else {
    info.hidden = true;
  }
}

const METRIC_TOPIC = (s, k) => `${s.prefix}/${k}`;

function buildMetrics(s) {
  const box = $("metrics");
  if (box.dataset.ready === s.metrics.map((x) => x.key).join()) return;
  box.innerHTML = "";
  for (const mt of s.metrics) {
    const el = document.createElement("div");
    el.className = "metric";
    el.id = "m-" + mt.key;
    el.innerHTML = `<div class="metric-head"><span class="metric-name"></span><span class="badge">—</span></div>
      <div class="value"><span class="v">—</span><span class="unit"></span></div>
      <div class="meta"></div><canvas></canvas><code></code>`;
    el.querySelector(".metric-name").textContent = mt.name;
    el.querySelector(".unit").textContent = mt.unit;
    box.append(el);
  }
  box.dataset.ready = s.metrics.map((x) => x.key).join();
}

function renderSensor(s, m) {
  $("sensorIdLabel").textContent = s.device_id;
  $("roomLabel").textContent = s.room.toUpperCase();
  const ml = $("modeLabel");
  ml.textContent = "tryb: " + (D.modes?.[s.mode] || s.mode);
  ml.className = "mode-pill" + (s.mode === "septic_negative" ? " neg" : "");
  buildMetrics(s);
  for (const mt of s.metrics) {
    const el = $("m-" + mt.key);
    const v = s.last?.v?.[mt.key], st = s.last?.s?.[mt.key];
    if (v !== undefined) el.querySelector(".v").textContent = v.toFixed(mt.decimals);
    const b = el.querySelector(".badge");
    b.textContent = st || "—";
    b.className = "badge" + (st ? (st === "OK" ? " ok" : " alarm") : "");
    el.classList.toggle("alarm", !!st && st !== "OK");
    el.querySelector(".meta").textContent =
      `zadana ${mt.setpoint} · alarm < ${mt.alarm_low} / > ${mt.alarm_high} ${mt.unit}`;
    el.querySelector("code").textContent = METRIC_TOPIC(s, mt.key);
  }
  if (!formDirty && document.activeElement?.closest("#sensorCard") == null) {
    $("prefix").value = s.prefix;
    $("interval").value = s.interval;
    $("qos").value = String(s.qos);
    $("mode").value = s.mode;
  }
  $("btnStart").disabled = s.running || m.state !== "connected";
  $("btnStop").disabled = !s.running;
  $("btnStart").textContent = s.running ? "Wysyłanie…" : "Start";
  const st = m.stats;
  $("stats").textContent =
    `Wysłane: ${st.sent} · potwierdzone (PUBACK): ${st.acked} · odrzucone: ${st.denied} · odebrane: ${st.received}` +
    (m.subscriptions.length ? ` · subskrypcje: ${m.subscriptions.join(", ")}` : "");
}

const LV = { ok: "OK", info: "info", warn: "uwaga", error: "błąd", tx: "TX", rx: "RX" };

function renderEvents(events) {
  const ol = $("log");
  if (events.length === 0 && ol.children.length === 0) {
    ol.innerHTML = '<li class="empty">Brak zdarzeń — połącz się z brokerem.</li>';
    return;
  }
  const empty = ol.querySelector(".empty");
  if (events.length && empty) empty.remove();
  const atTop = ol.scrollTop < 10;
  for (const e of events) {
    const li = document.createElement("li");
    li.className = "e-" + e.level;
    if (e.level === "tx" && e.message.includes("/tele/")) li.dataset.telemetry = "1";
    const t = document.createElement("span"); t.className = "t"; t.textContent = e.time;
    const lv = document.createElement("span"); lv.className = "lv lv-" + e.level; lv.textContent = LV[e.level] || e.level;
    const msg = document.createElement("span"); msg.className = "msg"; msg.textContent = e.message;
    if (e.detail) {
      const d = document.createElement("span"); d.className = "det"; d.textContent = e.detail;
      msg.append(d);
    }
    li.append(t, lv, msg);
    li.hidden = $("hideTelemetry").checked && li.dataset.telemetry === "1";
    ol.prepend(li);
    lastEventId = Math.max(lastEventId, e.id);
  }
  while (ol.children.length > 400) ol.lastElementChild.remove();
  if (atTop) ol.scrollTop = 0;
}

function drawSpark(c, vals, mt) {
  const dpr = window.devicePixelRatio || 1;
  const w = c.clientWidth, h = c.clientHeight;
  if (!w) return;
  if (c.width !== w * dpr) { c.width = w * dpr; c.height = h * dpr; }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const css = getComputedStyle(document.documentElement);
  const col = (n) => css.getPropertyValue(n).trim();
  const span = mt.alarm_high - mt.alarm_low;
  const lo = Math.min(mt.alarm_low - span * 0.15, ...vals), hi = Math.max(mt.alarm_high + span * 0.15, ...vals);
  const y = (v) => h - 3 - ((v - lo) / (hi - lo || 1)) * (h - 6);
  for (const [v, c2] of [[mt.alarm_high, "--err"], [mt.setpoint, "--muted"], [mt.alarm_low, "--err"]]) {
    g.strokeStyle = col(c2); g.globalAlpha = 0.45; g.setLineDash([3, 3]); g.lineWidth = 1;
    g.beginPath(); g.moveTo(0, y(v)); g.lineTo(w, y(v)); g.stroke();
  }
  g.globalAlpha = 1; g.setLineDash([]);
  if (vals.length < 2) return;
  const n = 60, pts = vals.slice(-n);
  const x = (i) => (i / (n - 1)) * (w - 4);
  g.strokeStyle = col("--accent"); g.lineWidth = 1.8; g.lineJoin = "round";
  g.beginPath();
  pts.forEach((v, i) => (i ? g.lineTo(x(i), y(v)) : g.moveTo(x(i), y(v))));
  g.stroke();
  g.fillStyle = col("--accent");
  g.beginPath(); g.arc(x(pts.length - 1), y(pts[pts.length - 1]), 3, 0, Math.PI * 2); g.fill();
}

function drawChart(hist, s) {
  for (const mt of s.metrics) {
    const c = document.querySelector(`#m-${mt.key} canvas`);
    if (c) drawSpark(c, hist.map((x) => x.v[mt.key]).filter((v) => v !== undefined), mt);
  }
}

// ------------------------------------------------------------------ testy ACL (presety)
function presets() {
  const base = D.telemetry_prefix.replace(/\/tele$/, "");
  const ts = () => new Date().toISOString();
  const seq = () => Math.floor(Date.now() / 1000);
  const mode = (approvers) => JSON.stringify({ ts: ts(), mode: "septic_negative", req: "CHG-0142", approved_by: approvers, seq: seq() });
  return [
    ["ok", "brama: telemetria ✓", `${base}/tele/dp_pa`, () => JSON.stringify({ ts: ts(), v: 15.0, u: "Pa", q: "good", seq: seq() })],
    ["deny", "brama → polecenie ✕", `${base}/cmd/mode`, () => mode(["op.kowalski", "kier.nowak"])],
    ["deny", "fałszywe ciśnienie O₂ ✕", "smartmed/gaz/zsw-bo/esp-gaz-p-03/tele/p_kpa",
      () => JSON.stringify({ ts: ts(), v: 250.0, u: "kPa", q: "good", seq: seq() })],
    ["ok", "SCADA: tryb sali ✓", `${base}/cmd/mode`, () => mode(["op.kowalski", "kier.nowak"])],
    ["", "SCADA: 1 zatwierdzenie (brama odrzuci)", `${base}/cmd/mode`, () => mode(["op.kowalski"])],
    ["", "SCADA: interwał 1 s", `${base}/cmd/config`, () => JSON.stringify({ cmd: "set_interval", value: 1, req: "CFG-1" })],
    ["deny", "SCADA → fałszywy pomiar ✕", `${base}/tele/dp_pa`, () => JSON.stringify({ ts: ts(), v: 15.0, u: "Pa", q: "good", seq: seq() })],
  ];
}

function buildPresets() {
  const box = $("pubPresets");
  for (const [cls, label, topic, payload] of presets()) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip " + cls;
    b.textContent = label;
    b.addEventListener("click", () => { $("pubTopic").value = topic; $("pubPayload").value = payload(); });
    box.append(b);
  }
}

// ------------------------------------------------------------------ ataki i awarie
function buildScenarios() {
  const site = (group) => D.oxygen_scenarios.filter((x) => x.group === group);
  const groups = [["attackButtons", D.scenarios.attacks], ["failureButtons", D.scenarios.failures],
                  ["siteNormal", site("normal")], ["siteAttack", site("attack")], ["siteFailure", site("failure")]];
  for (const [boxId, list] of groups) {
    for (const sc of list) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn ghost disturb";
      b.textContent = sc.label;
      b.dataset.tip = (sc.device ? `Cel: ${sc.device}\n` : "") + sc.tip;
      b.setAttribute("aria-describedby", "tip");
      b.addEventListener("click", () => api("/api/sensor/disturb", { kind: sc.kind }).then(poll).catch(() => {}));
      for (const ev of ["mouseenter", "focus"]) b.addEventListener(ev, () => showTip(b));
      for (const ev of ["mouseleave", "blur"]) b.addEventListener(ev, hideTip);
      $(boxId).append(b);
    }
  }
}

function showTip(el) {
  const tip = $("tip");
  tip.textContent = el.dataset.tip;
  tip.className = "tip " + (el.closest(".attack") ? "attack" : el.closest(".normal") ? "normal" : "failure");
  tip.hidden = false;
  const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
  const left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
  const top = r.top - h - 8 >= 8 ? r.top - h - 8 : r.bottom + 8;   // nad przyciskiem, a gdy brak miejsca – pod
  tip.style.left = `${left + window.scrollX}px`;
  tip.style.top = `${top + window.scrollY}px`;
}

function hideTip() { $("tip").hidden = true; }

const ACTIVE = { attack: "ATAK", failure: "AWARIA", recovery: "powrót do normy", normal: "trwa" };

function renderActive(list, boxId = "activeEvents") {
  const box = $(boxId);
  box.replaceChildren(...(list || []).map((e) => {
    const s = document.createElement("span");
    s.className = "ev " + e.type;
    s.textContent = `${ACTIVE[e.type]}: ${e.label}` + (e.left != null ? ` · ${Math.max(0, e.left)} s` : "");
    return s;
  }));
  if (!box.children.length) box.textContent = "Brak aktywnych zdarzeń";
}

// ------------------------------------------------------------------ tlen i drzwi serwerowni
function renderSite(s) {
  const pill = $("sitePill");
  pill.textContent = s.connected ? "2 urządzenia, własne certyfikaty" : "niepołączone (tylko mTLS)";
  const el = $("m-p_kpa"), mt = s.pressure, st = s.last?.s;
  if (s.last) el.querySelector(".v").textContent = s.last.v.toFixed(mt.decimals);
  const b = el.querySelector(".badge");
  b.textContent = st || "—";
  b.className = "badge" + (st ? (st === "OK" ? " ok" : " alarm") : "");
  el.classList.toggle("alarm", !!st && st !== "OK");
  el.querySelector(".meta").textContent = `nominalne ${mt.setpoint} · alarm < ${mt.alarm_low} / > ${mt.alarm_high} ${mt.unit}`;
  el.querySelector("code").textContent = s.gas_topic;
  drawSpark(el.querySelector("canvas"), s.history, mt);
  const door = $("m-door");
  door.querySelector(".v").textContent = !s.last ? "—" : s.door === "open" ? "otwarte" : "zamknięte";
  door.classList.toggle("door-open", s.door === "open");
  door.querySelector("code").textContent = s.door_topic;
  renderActive(s.active, "siteEvents");
  document.querySelectorAll("#siteCard .disturb").forEach((x) => { x.disabled = !s.connected; });
}

// ------------------------------------------------------------------ polling
async function poll() {
  try {
    const res = await fetch(`/api/state?after=${lastEventId}`);
    const st = await res.json();
    lastState = st;
    renderConn(st.mqtt);
    renderSensor(st.sensor, st.mqtt);
    renderActive(st.sensor.active);
    renderSite(st.site);
    renderEvents(st.events);
    drawChart(st.history, st.sensor);
  } catch (_) {
    $("connText").textContent = "Brak kontaktu z symulatorem";
  }
}

// ------------------------------------------------------------------ init
async function init() {
  D = await (await fetch("/api/defaults")).json();
  $("host").value = D.host;
  $("tlsVersion").value = D.tls_version;
  $("verify").checked = D.verify;
  $("caFile").value = D.ca_file;
  $("clientId").value = D.client_id;
  fillClientCerts();
  applyAccount();
  setMode(D.tls ? "tls" : "plain");
  for (const [k, label] of Object.entries(D.modes)) {
    const o = document.createElement("option"); o.value = k; o.textContent = label; $("mode").append(o);
  }
  buildPresets();
  $("pubTopic").value = D.command_topic.replace(/#$/, "mode");
  $("pubPayload").value = JSON.stringify({ mode: "septic_negative", req: "CHG-0142", approved_by: ["op.kowalski", "kier.nowak"], seq: 1 });

  document.querySelectorAll(".seg").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $("account").addEventListener("change", applyAccount);
  ["username", "password"].forEach((id) => $(id).addEventListener("input", () => { $("account").value = "custom"; }));
  $("clientCert").addEventListener("change", () => { $("account").value = "custom"; });
  $("btnConnect").addEventListener("click", connect);
  $("btnDisconnect").addEventListener("click", () => api("/api/disconnect").then(poll));

  ["prefix", "interval", "qos", "mode"].forEach((id) => {
    $(id).addEventListener("input", () => { formDirty = true; });
    $(id).addEventListener("change", () => pushSensorConfig().catch(() => {}));
  });
  $("btnStart").addEventListener("click", async () => {
    if (formDirty) await pushSensorConfig();
    await api("/api/sensor/start").catch(() => {});
    poll();
  });
  $("btnStop").addEventListener("click", () => api("/api/sensor/stop").then(poll));
  $("btnOnce").addEventListener("click", async () => {
    if (formDirty) await pushSensorConfig();
    await api("/api/sensor/once").catch(() => {});
    poll();
  });
  buildScenarios();
  $("btnReset").addEventListener("click", () => api("/api/sensor/reset").then(poll).catch(() => {}));
  $("btnPublish").addEventListener("click", () => api("/api/publish", {
    topic: $("pubTopic").value, payload: $("pubPayload").value,
    qos: Number($("pubQos").value), retain: $("pubRetain").checked,
  }).then(poll).catch(() => {}));
  $("btnSubscribe").addEventListener("click", () =>
    api("/api/subscribe", { topic: $("subTopic").value, qos: 1 }).then(poll).catch(() => {}));

  $("hideTelemetry").addEventListener("change", () => {
    document.querySelectorAll("#log li[data-telemetry]").forEach((li) => { li.hidden = $("hideTelemetry").checked; });
  });
  $("btnClear").addEventListener("click", () => api("/api/log/clear").then(() => { $("log").innerHTML = ""; }));
  window.addEventListener("resize", () => lastState && drawChart(lastState.history, lastState.sensor));

  await poll();
  // po odświeżeniu strony pokaż ustawienia aktywnego połączenia
  const m = lastState?.mqtt;
  if (m && m.state !== "disconnected") {
    setMode(m.tls ? "tls" : "plain", false);
    $("host").value = m.host;
    $("port").value = m.port;
    $("clientId").value = m.client_id;
    if (m.username) $("username").value = m.username;
    if (m.tls) $("clientCert").value = m.client_cert || "";
  }
  setInterval(poll, 1000);
}

init();

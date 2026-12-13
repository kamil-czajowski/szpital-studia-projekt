"""Model fizyczny sali operacyjnej widziany przez bramę GW-HVK (HVK-08).

Brama zbiera z czujników sali (HVK-01, HVK-02) i regulatora VAV (HVK-03) cztery parametry
i publikuje je jako osobne tematy (docs/02 § 5):
    smartmed/hvk/<sala>/<id-bramy>/tele/<metryka>   {"ts":..., "v":..., "u":..., "q":"good", "seq":...}

Parametry jednej sali są ze sobą powiązane (na tym uczy się sieć korelacji z etapu 5, ../../../edge-ai):
    Δp = szczelność sali · (nawiew / 2400)²         ciśnienie wytwarza wentylator
    RH = para w powietrzu · es(20°C) / es(T)        cieplejsze powietrze mieści więcej pary (wzór Magnusa)

Panel pozwala wywołać dwa rodzaje zdarzeń (opisy dla przycisków są w ATTACKS i FAILURES):
  * ATAK   - ktoś fałszuje odczyt JEDNEGO urządzenia; sala fizycznie się nie zmienia, więc pozostałe
             czujniki niczego nie potwierdzają (zmiana jednego parametru bez śladu w pozostałych).
  * AWARIA - prawdziwe zdarzenie w sali; zmienia kilka powiązanych fizycznie parametrów naraz,
             z bezwładnością sali (sekundy dla Δp i nawiewu, minuty dla temperatury i wilgotności).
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


def abs_humidity(t: float, rh: float) -> float:
    """Wilgotność bezwzględna x [g wody / kg suchego powietrza], ciśnienie 1013 hPa."""
    e = rh / 100 * saturation_pressure(t)
    return 622 * e / (1013.25 - e)


def rel_humidity(t: float, x: float) -> float:
    """Wilgotność względna [%] powietrza o temperaturze t i zawartości wody x [g/kg]."""
    e = x * 1013.25 / (622 + x)
    return 100 * e / saturation_pressure(t)


# ---------------------------------------------------------------- ATAK: fałszowanie jednego urządzenia
# Atak zmienia tylko to, co brama dostaje od jednego urządzenia. Powietrze w sali się nie zmienia,
# więc parametry fizycznie z nim związane zostają w normie - to jest ślad ataku.
ATTACKS = {
    "atk_dp": {
        "label": "Δp ≈ 0 Pa (udaje otwarte drzwi)", "device": "HVK-01 czujnik Δp", "metric": "dp_pa", "seconds": 10,
        "tip": "Atakujący podmienia odczyt czujnika Δp (HVK-01) na ok. 0 Pa przez 10 s.\n"
               "Zmienia się TYLKO Δp. Nawiew, temperatura i wilgotność bez zmian.\n"
               "Jak rozpoznać: prawdziwe otwarte drzwi trwają chwilę i nie zmieniają nawiewu, ale "
               "sam spadek Δp bez potwierdzenia z kontaktronu drzwi jest podejrzany. "
               "Utrata Δp przy awarii (wentylator, filtr, okno) zawsze ma ślad w innym parametrze.",
    },
    "atk_flow": {
        "label": "Nawiew −1000 m³/h (udaje awarię wentylatora)", "device": "HVK-03 regulator VAV", "metric": "flow_m3h",
        "seconds": 20,
        "tip": "Atakujący fałszuje odczyt przepływu z regulatora VAV (HVK-03): przez 20 s o ok. 1000 m³/h mniej.\n"
               "Zmienia się TYLKO nawiew. Δp zostaje ok. 15 Pa, temperatura i wilgotność bez zmian.\n"
               "Jak rozpoznać: to wentylator wytwarza nadciśnienie, więc przy prawdziwym spadku nawiewu "
               "Δp spada w tej samej sekundzie. Nawiew ↓ przy stałym Δp jest fizycznie niemożliwy.",
    },
    "atk_rh": {
        "label": "Wilgotność +15% (udaje awarię nawilżacza)", "device": "HVK-02 czujnik RH", "metric": "rh_pct",
        "seconds": 20,
        "tip": "Atakujący dodaje ok. 15 punktów procentowych do odczytu wilgotności (HVK-02) przez 20 s.\n"
               "Zmienia się TYLKO wilgotność, i to skokiem w ciągu jednego pomiaru. Temperatura bez zmian.\n"
               "Jak rozpoznać: woda w powietrzu sali (ok. 150 m³) przybywa przez minuty, a nie w 2 s. "
               "Skok RH bez zmiany temperatury i bez narastania jest podejrzany.",
    },
    "sensor1000": {
        "label": "Temperatura 1000°C", "device": "HVK-02 czujnik T", "metric": "t_c", "seconds": 10,
        "tip": "Atakujący podmienia odczyt temperatury na 1000°C przez 10 s.\n"
               "Wartość poza zakresem przetwornika - brak fizycznego sensu. Wilgotność, Δp, nawiew bez zmian.\n"
               "Jak rozpoznać: pożar zmieniłby wszystko naraz (RH ↓↓, Δp), a powietrza nie da się "
               "ogrzać o setki stopni w 2 s.",
    },
    "sensor35": {
        "label": "Temperatura 35°C", "device": "HVK-02 czujnik T", "metric": "t_c", "seconds": 10,
        "tip": "Atakujący podmienia odczyt temperatury na 35°C przez 10 s - wartość wiarygodna, ale skokowa.\n"
               "Zmienia się TYLKO temperatura.\n"
               "Jak rozpoznać: ogrzanie powietrza o 15°C przy tej samej ilości wody obniżyłoby RH z 50% do ok. 20%. "
               "Wilgotność się nie zmienia, więc sala nie zrobiła się cieplejsza - kłamie czujnik.",
    },
    "sensor_bias": {
        "label": "Temperatura +1,2°C (w normie)", "device": "HVK-02 czujnik T", "metric": "t_c", "seconds": 30,
        "tip": "Atakujący (albo fałszywa kalibracja) zawyża odczyt temperatury o 1,2°C przez 30 s.\n"
               "Wartość dalej mieści się w normie (17–23°C), więc progi alarmowe milczą.\n"
               "Jak rozpoznać: gdyby sala naprawdę ogrzała się o 1,2°C, wilgotność względna spadłaby o ok. 4 punkty "
               "(ta sama woda w cieplejszym powietrzu). RH stoi w miejscu, więc temperatura nie pasuje do "
               "wilgotności - to wykrywa sieć korelacji Strażnika AI.",
    },
}

# ---------------------------------------------------------------- AWARIA: prawdziwe zdarzenie w sali
# Każda awaria przesuwa kilka parametrów naraz, a każdy kanał goni swój cel z własną stałą czasową:
#   flow     - mnożnik nawiewu; Δp wynika z nawiewu sam (room_state: Δp ~ nawiew²),
#   dp       - mnożnik szczelności sali (okno/nieszczelność: ciśnienie ucieka przy pełnym nawiewie),
#   t        - przesunięcie temperatury [°C],
#   x        - przesunięcie wilgotności bezwzględnej [g/kg]; RH wynika z t i x (psychrometria).
# tau - stałe czasowe w czasie awarii, back - przy powrocie do normy (naprawa, zamknięcie okna).
NEUTRAL = {"dp": 1.0, "flow": 1.0, "t": 0.0, "x": 0.0}
SETTLED = {"dp": 0.02, "flow": 0.02, "t": 0.1, "x": 0.1}   # tak blisko normy kończy się powrót
FAILURES = {
    "f_fan": {
        "label": "Awaria wentylatora nawiewu", "seconds": 120,
        "target": {"dp": 1.0, "flow": 0.45, "t": 4.0, "x": 0.2},
        "tau": {"dp": 4, "flow": 4, "t": 70, "x": 120}, "back": {"dp": 6, "flow": 6, "t": 90, "x": 150},
        "tip": "Falownik wentylatora nawiewu (HVK-04) staje na 2 min.\n"
               "Od razu, w tej samej sekundzie: nawiew ↓ (ok. 1100 m³/h) i Δp ↓ (ok. 3 Pa) - "
               "to wentylator wytwarza różnicę ciśnień (Δp rośnie z kwadratem nawiewu).\n"
               "Potem przez minuty: temperatura ↑ (+3–4°C, lampy, ludzie i aparatura grzeją, a nikt nie "
               "odbiera ciepła) i wilgotność ↓ (do ok. 42%: ta sama woda w cieplejszym powietrzu).\n"
               "Korelacja: nawiew↓ + Δp↓ razem, potem T↑ i RH↓ razem.",
    },
    "f_filter": {
        "label": "Zatkany filtr HEPA nawiewu", "seconds": 180,
        "target": {"dp": 1.0, "flow": 0.75, "t": 1.0, "x": 0.0},
        "tau": {"dp": 60, "flow": 60, "t": 120, "x": 60}, "back": {"dp": 20, "flow": 20, "t": 120, "x": 60},
        "tip": "Filtr HEPA zarasta - opór rośnie i wentylator podaje coraz mniej powietrza (3 min).\n"
               "Nawiew ↓ i Δp ↓ powoli, krok w krok (minuty, nie sekundy). Temperatura lekko ↑ (ok. +1°C), "
               "wilgotność prawie bez zmian.\n"
               "Korelacja: nawiew i Δp opadają razem i stopniowo. W rzeczywistości rośnie też Δp na "
               "samym filtrze (HVK-02), którego ten symulator nie publikuje.\n"
               "Różnica od awarii wentylatora: tempo zmian.",
    },
    "f_cooling": {
        "label": "Awaria chłodnicy (lato, 28°C / 60%)", "seconds": 180,
        "target": {"dp": 1.0, "flow": 1.0, "t": 4.5, "x": 3.2},
        "tau": {"dp": 1, "flow": 1, "t": 90, "x": 90}, "back": {"dp": 1, "flow": 1, "t": 120, "x": 180},
        "tip": "Agregat chłodniczy centrali staje latem. Powietrze z zewnątrz (28°C, 60%) przestaje "
               "być schładzane i OSUSZANE (chłodnica wykrapla wodę).\n"
               "Temperatura ↑ (+4–5°C) i wilgotność bezwzględna ↑, więc RH też lekko ↑ (ok. 55%). "
               "Nawiew i Δp bez zmian - wentylator pracuje.\n"
               "Korelacja: T↑ i RH↑ razem. Gdyby tylko podgrzać powietrze sali o 4,5°C, RH spadłoby do ok. 38% - "
               "nie spada, bo do sali wchodzi wilgotne powietrze z zewnątrz.",
    },
    "f_heating": {
        "label": "Awaria nagrzewnicy (zima)", "seconds": 180,
        "target": {"dp": 1.0, "flow": 1.0, "t": -4.5, "x": -0.2},
        "tau": {"dp": 1, "flow": 1, "t": 90, "x": 90}, "back": {"dp": 1, "flow": 1, "t": 120, "x": 120},
        "tip": "Zawór nagrzewnicy centrali zawodzi zimą, do sali płynie zbyt zimne powietrze.\n"
               "Temperatura ↓ (ok. −4,5°C), wilgotność względna ↑ (do ok. 62%): woda w powietrzu ta sama, "
               "ale chłodniejsze powietrze mieści jej mniej. Nawiew i Δp bez zmian.\n"
               "Korelacja: T↓ i RH↑ razem (przeciwne kierunki), przepływy w normie.",
    },
    "f_window": {
        "label": "Otwarte okno / rozszczelnienie (zima, −5°C)", "seconds": 60,
        # wilgoć ucieka z wymienionym powietrzem; temperaturę hamuje ciepło zgromadzone w ścianach i sprzęcie
        "target": {"dp": 0.05, "flow": 1.0, "t": -5.0, "x": -1.6},
        "tau": {"dp": 2, "flow": 1, "t": 60, "x": 60}, "back": {"dp": 4, "flow": 1, "t": 70, "x": 400},
        "tip": "Okno (lub nieszczelność przegrody) otwarte na 1 min, na zewnątrz −5°C i 80% RH. "
               "Sale operacyjne mają zwykle okna nieotwieralne - to raczej uszkodzone uszczelnienie.\n"
               "Od razu: Δp → ok. 0 Pa (ciśnienia się wyrównują). Potem: temperatura ↓.\n"
               "Wilgotność względna NAJPIERW ROŚNIE (do ok. 53%), a nie spada: zimne powietrze z zewnątrz "
               "ma mało wody, ale po zmieszaniu sala jest chłodniejsza, a RH silnie zależy od temperatury.\n"
               "Po zamknięciu: Δp wraca w kilka sekund, temperatura w minuty, a RH spada PONIŻEJ normy (ok. 46–47%) - "
               "sala ogrzewa się szybciej niż nawilżacz uzupełnia wodę. Dopiero wtedy jest „sucho”.\n"
               "Korelacja: Δp↓ + T↓ razem (same drzwi nie zmieniają T), RH najpierw ↑, potem ↓.",
    },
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
    """Cztery parametry sali operacyjnej; można wywołać atak, awarię i zmienić tryb sali."""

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
        self.forged: dict[str, tuple] = {}            # metryka -> (fałszywa wartość(prawdziwa), do kiedy, nazwa)
        self.failure: tuple[str, float] | None = None  # (rodzaj awarii, do kiedy)
        self.recovering: str | None = None            # awaria, po której sala wraca do normy
        self.shift = dict(NEUTRAL)                    # skutki awarii (patrz FAILURES)
        self.notes: list[str] = []                    # komunikaty do dziennika (koniec ataku/awarii)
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
        """Wywołuje atak (ATTACKS), awarię (FAILURES) albo dawne zakłócenie procesu."""
        with self._lock:
            now = time.monotonic()
            if kind in ATTACKS:
                return self._attack(kind, now)
            if kind in FAILURES:
                f = FAILURES[kind]
                self.failure = (kind, now + f["seconds"])
                self.recovering = None
                return f"{f['label']} – sala reaguje przez {f['seconds']} s"
            # Dawne, natychmiastowe zakłócenia procesu: używa ich Strażnik AI
            # (edge-ai/evaluate_diagnosis.py, dane treningowe), w panelu ich już nie ma.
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
            raise ValueError(f"nieznane zdarzenie: {kind}")

    def _attack(self, kind: str, now: float) -> str:
        a = ATTACKS[kind]
        if kind == "atk_dp":
            sign = 1 if self.metrics["dp_pa"].setpoint >= 0 else -1
            fake = lambda real: random.uniform(0.5, 2.0) * sign  # noqa: E731
        elif kind == "atk_flow":
            cut = random.uniform(900, 1100)
            fake = lambda real: real - cut  # noqa: E731
        elif kind == "atk_rh":
            add = random.uniform(14, 18)
            fake = lambda real: real + add  # noqa: E731
        elif kind == "sensor_bias":  # wartość wygląda normalnie, ale nie pasuje do wilgotności
            fake = lambda real: real + SENSOR_BIAS  # noqa: E731
        else:  # sensor1000 / sensor35: czujnik pokazuje stałą wartość
            value = float(kind.removeprefix("sensor"))
            fake = lambda real: value  # noqa: E731
        self.forged[a["metric"]] = (fake, now + a["seconds"], a["label"])
        return f"ATAK na {a['device']}: {a['label']} przez {a['seconds']} s – sala bez zmian"

    def reset(self) -> str:
        """Koniec ataków i awarii: fałszywe odczyty znikają od razu, sala wraca do normy z bezwładnością."""
        with self._lock:
            self.forged.clear()
            self.door_open_until = 0.0
            if self.failure:
                self.recovering, self.failure = self.failure[0], None
            return "Przywrócono normalną pracę – sala wraca do wartości zadanych"

    def active(self) -> list[dict]:
        """Trwające zdarzenia, do pokazania w panelu."""
        now = time.monotonic()
        with self._lock:
            out = [{"type": "attack", "label": label, "left": round(until - now)}
                   for _, until, label in self.forged.values() if until > now]
            if self.failure and self.failure[1] > now:
                out.append({"type": "failure", "label": FAILURES[self.failure[0]]["label"],
                            "left": round(self.failure[1] - now)})
            elif self.failure or self.recovering:
                kind = self.failure[0] if self.failure else self.recovering
                out.append({"type": "recovery", "label": FAILURES[kind]["label"], "left": None})
            return out

    def pop_notes(self) -> list[str]:
        with self._lock:
            notes, self.notes = self.notes, []
            return notes

    # ------------------------------------------------------------------ fizyka awarii
    def _advance_failure(self, dt: float, now: float) -> None:
        """Skutki awarii gonią swój cel (w czasie awarii) albo wartości neutralne (po niej)."""
        if self.failure and now >= self.failure[1]:
            self.recovering, self.failure = self.failure[0], None
            self.notes.append(f"Koniec awarii: {FAILURES[self.recovering]['label']} – sala wraca do normy")
        kind = self.failure[0] if self.failure else self.recovering
        if not kind:
            return
        f, active = FAILURES[kind], self.failure is not None
        settled = True
        for ch, rest in NEUTRAL.items():
            target = f["target"][ch] if active else rest
            tau = (f["tau"] if active else f["back"])[ch]
            self.shift[ch] += (target - self.shift[ch]) * (1 - math.exp(-dt / tau))
            settled &= abs(self.shift[ch] - rest) < SETTLED[ch]
        if not active and settled:
            self.shift = dict(NEUTRAL)
            self.recovering = None

    # ------------------------------------------------------------------ fizyka sali
    def room_state(self) -> dict[str, float]:
        """Prawdziwe wartości w sali (bez szumu czujników), z zależnościami między parametrami."""
        m, s = self.metrics, self.shift
        t, flow = m["t_c"].value + s["t"], max(m["flow_m3h"].value * s["flow"], 0.0)
        dp = m["dp_pa"].value * s["dp"] * (flow / NOMINAL_FLOW) ** 2
        rh20 = m["rh_pct"].value + self._vapour_shift(s["x"])   # ilość pary jako RH przy 20°C
        rh = rh20 * saturation_pressure(REFERENCE_T) / saturation_pressure(t)
        return {"dp_pa": dp, "t_c": t, "rh_pct": min(max(rh, 0.0), 100.0), "flow_m3h": flow}

    def _vapour_shift(self, dx: float) -> float:
        """Zmiana ilości pary o dx [g/kg] wyrażona jako zmiana RH przy 20°C."""
        if not dx:
            return 0.0
        rh0 = self.metrics["rh_pct"].setpoint
        return rel_humidity(REFERENCE_T, abs_humidity(REFERENCE_T, rh0) + dx) - rh0

    # ------------------------------------------------------------------ pomiar
    def read(self, dt: float = 1.0) -> dict:
        """Jeden cykl pomiarowy: wartości wszystkich metryk z tym samym ts i seq."""
        with self._lock:
            dt = max(0.1, min(dt, 10.0))
            now = time.monotonic()
            self.seq += 1
            self._advance_failure(dt, now)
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
                forged = self.forged.get(k)
                if forged and now < forged[1]:   # atak: brama dostaje fałszywą wartość, sala bez zmian
                    v = round(forged[0](v), m[k].decimals)
                elif forged:
                    del self.forged[k]
                    self.notes.append(f"Koniec ataku: {forged[2]} – odczyt znów prawdziwy")
                out[k] = {"payload": {"ts": ts, "v": v, "u": m[k].unit, "q": "good", "seq": self.seq},
                          "status": m[k].status(v)}
            return {"ts": ts, "seq": self.seq, "metrics": out}

    def describe(self) -> list[dict]:
        return [{"key": m.key, "name": m.name, "unit": m.unit, "setpoint": m.setpoint,
                 "alarm_low": m.alarm_low, "alarm_high": m.alarm_high, "decimals": m.decimals}
                for m in self.metrics.values()]


def scenarios() -> dict:
    """Opisy przycisków panelu: ataki i awarie."""
    return {
        "attacks": [{"kind": k, "label": a["label"], "device": a["device"], "tip": a["tip"]} for k, a in ATTACKS.items()],
        "failures": [{"kind": k, "label": f["label"], "tip": f["tip"]} for k, f in FAILURES.items()],
    }

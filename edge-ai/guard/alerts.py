"""Words of the alarms: what is shown in the panel, in the log and in Grafana, and what to do about it."""
from dataclasses import dataclass

NAMES = {"dp_pa": "Δp", "t_c": "temperatura", "rh_pct": "wilgotność", "flow_m3h": "nawiew"}
UNITS = {"dp_pa": "Pa", "t_c": "°C", "rh_pct": "%", "flow_m3h": "m³/h"}


@dataclass(frozen=True)
class Alert:
    cause: str   # attack, failure, mode, or one of the general causes below
    title: str
    advice: str


_DISTRUST = "Nie zmieniaj nastaw na podstawie tego odczytu. "
ALERTS = {
    # One sensor lies. A broken sensor looks the same, so the advice starts with checking it.
    "false_dp_pa": Alert("attack", "ATAK: fałszywy odczyt Δp (HVK-01)",
                         "Sprawdź drzwi sali. Jeśli są zamknięte, odczyt jest fałszywy: "
                         "sprawdź czujnik HVK-01 i logi brokera."),
    "false_t_c": Alert("attack", "ATAK: fałszywy odczyt temperatury (HVK-02)",
                       _DISTRUST + "Sprawdź czujnik HVK-02 i logi brokera."),
    "false_rh_pct": Alert("attack", "ATAK: fałszywy odczyt wilgotności (HVK-02)",
                          _DISTRUST + "Sprawdź czujnik HVK-02 i logi brokera."),
    "false_flow_m3h": Alert("attack", "ATAK: fałszywy odczyt nawiewu (HVK-03)",
                            _DISTRUST + "Sprawdź regulator HVK-03 i logi brokera."),
    # Something really happened in the room.
    "f_fan": Alert("failure", "AWARIA: wentylator nawiewu (HVK-04)",
                   "Powiadom blok operacyjny: sala traci nadciśnienie. Sprawdź wentylator i falownik HVK-04."),
    "f_filter": Alert("failure", "AWARIA: zatkany filtr HEPA nawiewu",
                      "Sprawdź Δp na filtrze (HVK-02) i zaplanuj wymianę filtra HEPA."),
    "f_cooling": Alert("failure", "AWARIA: chłodnica (sala się grzeje i wilgotnieje)",
                       "Sprawdź agregat chłodniczy i zawór chłodnicy w centrali."),
    "f_heating": Alert("failure", "AWARIA: nagrzewnica (sala się wychładza)",
                       "Sprawdź zawór i pompę nagrzewnicy w centrali."),
    "f_window": Alert("failure", "AWARIA: otwarte okno albo rozszczelnienie sali",
                      "Powiadom blok operacyjny: sala traci nadciśnienie. Sprawdź okna i uszczelnienia."),
    "mode_standby": Alert("mode", "TRYB: dyżur (obniżony nawiew)",
                          "Sprawdź, czy tryb zmienił personel. Przed zabiegiem wróć do trybu „operacja”."),
    "mode_septic_negative": Alert("mode", "TRYB: septyczny (podciśnienie)",
                                  "Sprawdź, czy tryb zmienił personel. Przed zwykłym zabiegiem wróć do trybu „operacja”."),
    # Oxygen and the door of the OT server room (oxygen.py).
    "o2_door": Alert("attack", "MOŻLIWY ATAK: drzwi serwerowni i spadek ciśnienia tlenu",
                     "Sprawdź ciśnienie na panelu alarmowym gazów (GAZ-04). Wyślij kogoś do serwerowni OT "
                     "i sprawdź w kontroli dostępu (KD-03), kto wszedł."),
    "o2_pressure": Alert("failure", "AWARIA: nietypowe ciśnienie tlenu (GAZ-05)",
                         "Potwierdź ciśnienie na panelu alarmowym gazów (GAZ-04). Jeśli spada, powiadom oddziały "
                         "i przygotuj rampę rezerwową (GAZ-02)."),
    # The models see an anomaly, but it does not look like any known event.
    "anomaly": Alert("anomaly", "NIEZNANE ZDARZENIE: nietypowy stan sali", "Sprawdź salę i centralę wentylacyjną."),
    "mismatch": Alert("mismatch", "NIEZNANE ZDARZENIE: pomiary nie pasują do siebie",
                      "Porównaj odczyty z panelem sali (HVK-07), sprawdź czujniki i logi brokera."),
    # Rules, without AI.
    "bad_value": Alert("bad_value", "BŁĘDNY ODCZYT: wartość niemożliwa albo uszkodzona",
                       _DISTRUST + "Sprawdź czujnik i urządzenie, które wysyła jego dane."),
    "old_seq": Alert("old_seq", "MOŻLIWY ATAK: powtórzony albo stary numer seq",
                     "Sprawdź w logach brokera, kto jeszcze publikuje w tematach tego urządzenia."),
    "no_data": Alert("no_data", "BRAK DANYCH z bramy (HVK-08)",
                     "Sprawdź bramę HVK-08 i sieć. Do tego czasu odczytuj Δp na panelu sali (HVK-07)."),
    "o2_no_data": Alert("no_data", "BRAK DANYCH o ciśnieniu tlenu (GAZ-05)",
                        "Sprawdź czujnik esp-gaz-p-03 i sieć. Do tego czasu odczytuj ciśnienie na panelu alarmowym "
                        "gazów (GAZ-04)."),
}
ALL_CLEAR = "Praca normalna"
ORDER = list(ALERTS)


def show(metric: str, value: float) -> str:
    digits = 1 if metric in ("dp_pa", "t_c") else 0
    return f"{round(value, digits):g} {UNITS[metric]}"


def summary(active) -> tuple[str, str]:
    """(status, what to do) for everything that is going on now; attacks and failures first."""
    alerts = [ALERTS[key] for key in sorted(active, key=ORDER.index)]
    return (" + ".join(a.title for a in alerts) or ALL_CLEAR,
            " ".join(dict.fromkeys(a.advice for a in alerts)) or "Nic nie trzeba robić.")

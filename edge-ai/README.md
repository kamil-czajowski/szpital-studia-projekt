# Smart-Med – Edge AI / TinyML (Strażnik AI)

Moduł wykrywa anomalie w telemetrii HVAC sali operacyjnej (HVK). Działa w naszym laboratorium jako kontener `ai-guard`: czyta pomiary z brokera EMQX przez mTLS, ocenia je dwoma modelami INT8 i zgłasza alarm. K-means sprawdza, czy stan sali jest typowy, a mała sieć neuronowa, czy czujniki do siebie pasują. Strażnik jest **nadzorczy**: ostrzega, ale nie steruje wentylacją ani nastawami procesu.

## Uruchomienie w laboratorium (Docker)

Strażnik startuje razem z brokerem i symulatorem z etapu 3. Przy pierwszym uruchomieniu trzeba jeszcze utworzyć `.env` ([instrukcja labu](../Broker%20mqtt%20i%20symulator%20telemetrii/INSTRUKCJA.md)).

```bash
cd "Broker mqtt i symulator telemetrii"
docker compose down                  # tylko jeśli lab już działał: broker wczyta nowe ACL
./scripts/generate-certs.sh          # dogeneruje certyfikat ai-guard-01, resztę zostawi
docker compose up -d --build
```

1. Otwórz panel symulatora <http://localhost:8000>, kliknij **Połącz**, a potem **Start**.
2. Otwórz panel Strażnika <http://localhost:8001>. Po chwili pokaże „Praca normalna”.
3. W panelu symulatora wywołaj zakłócenie (drzwi, wentylator albo nawilżacz). Strażnik zgłosi alarm przy najbliższym pomiarze i napisze, na co to wygląda.
4. Kliknij **Czujnik temp. pokazuje 1000°C** albo **35°C**. Strażnik napisze, że pomiary nie pasują do siebie, i poda temperaturę, która wynika z pozostałych czujników.
5. Kliknij **Czujnik temp. zawyża o 1,2°C**. Wartość wygląda normalnie, ale nie zgadza się z wilgotnością, więc sieć i tak ją wyłapie.
6. Kliknij **Stop**. Po 10 sekundach pojawi się alarm „brak danych z bramy”.

Alarmy są też w logu: `docker logs -f ai-guard`.

| Alarm | Kiedy |
|---|---|
| Anomalia procesu | stan sali jest nietypowy, ale czujniki do siebie pasują (`anomaly_score` > 1) |
| Pomiary nie pasują do siebie | czujnik pokazuje co innego, niż wynika z pozostałych: awaria czujnika albo atak |
| Brak danych z bramy | brak kompletnej próbki od ponad 10 s |
| Niemożliwa albo uszkodzona wartość | wartość spoza zakresu czujnika, `q` inne niż `good`, błędny JSON |
| Powtórzony albo stary numer `seq` | możliwe wstrzyknięcie lub powtórzenie wiadomości |

Nagła zmiana włącza alarm od razu, powolna po 3 próbkach z rzędu (6 s). Alarm kończy się po 3 normalnych próbkach z rzędu. Luka w numerach `seq` to tylko ostrzeżenie w logu.

Strażnik publikuje w `smartmed/mon/serwerownia-ot/ai-guard-01/`:

```text
ai/anomaly_score   {"ts":"…","v":0.27,"u":"x_threshold","q":"good","seq":42,"src":"or1/gw-hvk-01","anomaly":false,"kmeans":0.09,"correlation":0.27}
evt/alarm          {"ts":"…","src":"or1/gw-hvk-01","state":"ALARM","cause":"mismatch","detail":"temperatura 20 → 35 °C, a z pozostałych czujników wychodzi 20 °C […]"}
state              "online" / "offline" (LWT, retained)
```

`cause` to jedna z wartości: `anomaly`, `mismatch`, `bad_value`, `old_seq`, `no_data`.

## Awaria w sali czy fałszywy pomiar?

Rozstrzyga **sieć korelacji** (`guard/correlation.py`). Każdy czujnik ma małą sieć neuronową, która przewiduje go z trzech pozostałych. Nauczyła się tego z normalnej pracy, nikt zależności nie wpisywał:

| Zależność, którą znalazła sieć | Skąd się bierze |
|---|---|
| Δp ↔ nawiew | ciśnienie wytwarza wentylator |
| temperatura ↔ wilgotność (odwrotnie) | cieplejsze powietrze mieści więcej pary |

Gdy odczyty się zgadzają, zmieniła się sala. Gdy nie, któryś czujnik kłamie: Strażnik wskazuje go w panelu i podaje wartość, która wynika z pozostałych.

`guard/crosscheck.py` zamienia wynik sieci na opis alarmu. Ręcznie wpisane jest w nim tylko to, jak wyglądają otwarte drzwi, awaria nawilżacza i awaria wentylatora, bo tego nie da się nauczyć z normalnej pracy.

Skuteczność sprawdza `python evaluate_diagnosis.py` (wynik: [`reports/diagnosis.md`](reports/diagnosis.md)), a porównanie „bez sieci / z siecią” jest w [`reports/metrics.md`](reports/metrics.md).

## Co znajduje się w module

- `guard/` – kontener Strażnika: `detector.py` (K-means), `correlation.py` (sieć korelacji), `monitor.py` (próbki i alarmy), `crosscheck.py` (opis przyczyny), `main.py` (MQTT i panel), `index.html`.
- `src/log_import.py` – import i czyszczenie logów MQTT z `test-HVK01/`.
- `src/lab_room.py` – symulator sali z labu (`simulator/app/sensor.py`) z przyspieszonym zegarem.
- `src/dataset.py` – powtarzalne dane normalne i scenariusze anomalii z tego symulatora.
- `src/correlation.py` – trening sieci korelacji i kwantyzacja do INT8.
- `src/model.py` – trening K-means, kalibracja progów i ewaluacja obu modeli na osobnym teście.
- `src/integrity_guard.py` – kontrola nadawcy i numeracji `seq` w zapisanych logach z etapu 4.
- `models/` – K-means: `model_int8.json` (dla kontenera) i `model_int8.h` (dla ESP32); sieć korelacji: `correlation_int8.json`.
- `data/`, `reports/` – dane, metryki, predykcje, wykres i zapis testu na żywo.
- `tests/` – testy Pythona, `firmware/` – opcjonalna wersja dla ESP32.

## Trening modelu

Potrzebny tylko wtedy, gdy zmieniasz dane albo model. Wymagany Python 3.10+.

```bash
cd edge-ai
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate
pip install -r requirements.txt
python run_pipeline.py          # kilka sekund
python evaluate_diagnosis.py    # ok. 2 minuty
python -m unittest discover -s tests -v
```

Skrypt importuje logi z etapu 4, generuje zbiory, trenuje oba modele, wyznacza progi, zapisuje metryki i wykres oraz eksportuje modele. Po treningu przebuduj kontener: `docker compose up -d --build ai-guard`.

## Dane i etykiety

Zaimportowane logi z testu HVK-01 zawierają 8 obserwacji i tylko jeden kanał – `dp_pa`. Zostały zachowane jako osobny zbiór; nie wystarczają do trenowania modelu wielokanałowego.

Dlatego trening i ewaluacja używają **danych symulowanych** z labowego symulatora (`sensor.py`). Przyjęto tryb `operation`: 15 Pa, 20°C, 50% RH, 2400 m³/h, próbka co 2 sekundy. Scenariusze anomalii: otwarte drzwi, awaria wentylatora, awaria nawilżacza, fałszywe Δp = 2 Pa, fałszywe 35°C, czujnik temperatury zawyżający o 1,2°C i spadek nawiewu o 8% ukryty starymi odczytami Δp. Podział odbywa się na poziomie osobnych epizodów, a nie losowych wierszy.

- `train_normal.csv` – normalna praca przy zwykłych nastawach (oba modele).
- `train_setpoints.csv` – normalna praca przy różnych nastawach temperatury i nawiewu (tylko sieć korelacji, żeby znała zależności w szerokim zakresie).
- `validation_normal.csv` – wyłącznie normalne próbki do kontroli progu alarmu.
- `test_labeled.csv` – osobne epizody normalne i anomalne.

Progi są kalibrowane na osobnym przebiegu 200 000 normalnych próbek, który powstaje w pamięci i nie jest zapisywany.

`edge_impulse_import.csv` to eksport do dalszego importu do platformy Edge Impulse. Importu przez konto Edge Impulse nie wykonano.

## Modele i kwantyzacja

**K-means** ma 3 centroidy i 8 cech: cztery wartości i ich różnice względem poprzedniej próbki. Wejście i centroidy są w INT8, suma kwadratów odległości w INT32.

**Sieć korelacji** to cztery sieci 3 → 8 (ReLU) → 1. Wejścia, wagi i wyjścia neuronów są w INT8, sumy i przesunięcia (bias) w INT32. Wynik to największy błąd przewidywania podzielony przez jego próg.

Progi obu modeli to percentyl 99,995 dla normalnej pracy. Porównanie float32 i INT8 jest w [`reports/metrics.md`](reports/metrics.md).

Kontener i trening liczą to samo: `tests/test_guard.py` porównuje oba modele dla wszystkich 5100 próbek testowych.

## Opcjonalnie: ESP32

`firmware/edge_ai_esp32/` to K-means w C++ ze szkicem Arduino (bez sieci korelacji), który czyta próbki z portu szeregowego. Laboratorium go nie potrzebuje. Szkicu nie uruchomiono na fizycznej płytce. Dioda alarmu jest domyślnie wyłączona (`SMARTMED_ALARM_LED_PIN`), a brak danych i wartości spoza zakresu dają tylko komunikat tekstowy.

Test obliczeń C++ na komputerze (wymaga `g++` albo `clang++`):

```bash
bash firmware/host-test/run_host_test.sh
```

## Ważne ograniczenia

- Wyniki są z eksperymentu symulacyjnego, nie z fizycznych czujników szpitalnych.
- Sieć nauczyła się fizyki zapisanej w naszym symulatorze. W prawdziwej sali trzeba ją nauczyć na prawdziwych pomiarach.
- K-means zna tylko tryb `operation`. W trybie dyżurnym i septycznym alarm trwa cały czas.
- Modele potrzebują wszystkich 4 parametrów. Sala, która wysyła samo Δp (test HVK-01), nie jest oceniana.
- Model zakłada pomiar co 2 sekundy. Przy przerwach ponad 10 sekund włącza się alarm braku danych.
- Fałszywe Δp bliskie 0 wygląda jak otwarte drzwi, a fałszywa wilgotność ok. 65% jak awaria nawilżacza. Strażnik zgłosi alarm, ale nie rozpozna fałszu.
- Cztery fałszywe, ale pasujące do siebie pomiary z poprawnym `seq` nie zostaną wykryte. Dlatego Strażnik nie zastępuje mTLS i ACL.
- AI jest warstwą nadzorczą. Nie może blokować niezależnych, certyfikowanych alarmów gazowych ani lokalnych pętli regulacji HVAC.

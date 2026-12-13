# Smart-Med – Edge AI / TinyML (Strażnik AI)

Moduł wykrywa anomalie w telemetrii HVAC sali operacyjnej (HVK). Działa w naszym laboratorium jako kontener `ai-guard`: czyta pomiary z brokera EMQX przez mTLS, ocenia je modelem INT8 i zgłasza alarm. Model jest **nadzorczy**: ostrzega, ale nie steruje wentylacją ani nastawami procesu.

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
4. Kliknij **Czujnik temp. pokazuje 1000°C** albo **35°C**. Strażnik napisze, że pomiary nie pasują do siebie, bo reszta czujników stoi w miejscu.
5. Kliknij **Stop**. Po 10 sekundach pojawi się alarm „brak danych z bramy”.

Alarmy są też w logu: `docker logs -f ai-guard`.

| Alarm | Kiedy |
|---|---|
| Anomalia procesu | model ocenił próbkę jako nietypową (`anomaly_score` > 1) |
| Pomiary nie pasują do siebie | skoczył jeden czujnik, a powiązane z nim nie zareagowały: awaria czujnika albo atak |
| Brak danych z bramy | brak kompletnej próbki od ponad 10 s |
| Niemożliwa albo uszkodzona wartość | wartość spoza zakresu czujnika, `q` inne niż `good`, błędny JSON |
| Powtórzony albo stary numer `seq` | możliwe wstrzyknięcie lub powtórzenie wiadomości |

Alarm kończy się po 3 normalnych próbkach z rzędu. Luka w numerach `seq` to tylko ostrzeżenie w logu.

Strażnik publikuje w `smartmed/mon/serwerownia-ot/ai-guard-01/`:

```text
ai/anomaly_score   {"ts":"…","v":0.27,"u":"x_threshold","q":"good","seq":42,"src":"or1/gw-hvk-01","anomaly":false}
evt/alarm          {"ts":"…","src":"or1/gw-hvk-01","state":"ALARM","cause":"mismatch","detail":"temperatura 20 → 35 °C, a Δp, wilgotność i nawiew bez zmian […]"}
state              "online" / "offline" (LWT, retained)
```

`cause` to jedna z wartości: `anomaly`, `mismatch`, `bad_value`, `old_seq`, `no_data`.

## Awaria w sali czy fałszywy pomiar?

Model mówi tylko, że próbka jest nietypowa. Przyczynę podpowiada `guard/crosscheck.py`, który porównuje czujniki ze sobą. To stałe reguły, a nie część uczona.

| Co nagle się zmieniło | Co powinno zmienić się razem z tym |
|---|---|
| Nawiew spada | Δp też spada |
| Temperatura rośnie | wilgotność względna spada albo stoi wentylator; nigdy więcej niż 8°C w 2 s |
| Δp rośnie | nawiew też rośnie |
| Δp spada do ok. 0 | nic: tak wyglądają otwarte drzwi |
| Wilgotność rośnie | nic: tak wygląda awaria nawilżacza |

Gdy zależność się nie zgadza, Strażnik zgłasza „pomiary nie pasują do siebie” i oznacza podejrzany pomiar w panelu. Skuteczność sprawdza `python evaluate_diagnosis.py` (wynik: [`reports/diagnosis.md`](reports/diagnosis.md)).

## Co znajduje się w module

- `guard/` – kontener Strażnika: `detector.py` (inferencja INT8), `monitor.py` (próbki i alarmy), `crosscheck.py` (porównanie czujników), `main.py` (MQTT i panel), `index.html`.
- `src/log_import.py` – import i czyszczenie logów MQTT z `test-HVK01/`.
- `src/dataset.py` – powtarzalne dane normalne i scenariusze anomalii na podstawie modelu procesu z `Broker mqtt i symulator telemetrii/simulator/app/sensor.py`.
- `src/model.py` – trening K-means wyłącznie na normalnych próbkach, kalibracja progu i ewaluacja na osobnym teście.
- `src/integrity_guard.py` – kontrola nadawcy i numeracji `seq` w zapisanych logach z etapu 4.
- `models/` – parametry modelu: `model_int8.json` (dla kontenera) i `model_int8.h` (dla ESP32).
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
python run_pipeline.py
python -m unittest discover -s tests -v
```

Skrypt importuje logi z etapu 4, generuje zbiory, trenuje model, wyznacza próg, zapisuje metryki i wykres oraz eksportuje model. Po treningu przebuduj kontener: `docker compose up -d --build ai-guard`.

## Dane i etykiety

Zaimportowane logi z testu HVK-01 zawierają 8 obserwacji i tylko jeden kanał – `dp_pa`. Zostały zachowane jako osobny zbiór; nie wystarczają do trenowania modelu wielokanałowego.

Dlatego trening i ewaluacja używają **danych symulowanych** zgodnie z równaniami, wartościami zadanymi i dynamiką z istniejącego symulatora (`sensor.py`). Przyjęto tryb `operation`: 15 Pa, 20°C, 50% RH, 2400 m³/h, próbka co 2 sekundy. Scenariusze anomalii: otwarcie drzwi, awaria wentylatora, awaria nawilżacza i pojedynczy fałszywy odczyt ciśnienia. Podział odbywa się na poziomie osobnych epizodów, a nie losowych wierszy.

- `train_normal.csv` – wyłącznie normalne próbki.
- `validation_normal.csv` – wyłącznie normalne próbki do kontroli progu alarmu.
- `test_labeled.csv` – osobne epizody normalne i anomalne.

Próg alarmu jest kalibrowany na osobnym przebiegu 50 000 normalnych próbek, który powstaje w pamięci i nie jest zapisywany.

`edge_impulse_import.csv` to eksport do dalszego importu do platformy Edge Impulse. Importu przez konto Edge Impulse nie wykonano.

## Model i kwantyzacja

Model wykorzystuje K-means z 3 centroidami. Osiem cech to cztery wartości czujników oraz ich różnice względem poprzedniej próbki. Cechy są standaryzowane parametrami wyliczonymi z treningu. Wektor wejściowy i centroidy są kwantyzowane do INT8, a sumę kwadratów odległości liczy się akumulatorem INT32. Alarm występuje, gdy odległość do najbliższego centroidu przekroczy próg, czyli percentyl 99,99 dla normalnej pracy.

Kontener, trening i wersja C++ liczą to samo. Test `tests/test_guard.py` porównuje kontener z wynikami treningu dla wszystkich 3900 próbek testowych.

## Opcjonalnie: ESP32

`firmware/edge_ai_esp32/` to ten sam model w C++ ze szkicem Arduino, który czyta próbki z portu szeregowego. Laboratorium go nie potrzebuje. Szkicu nie uruchomiono na fizycznej płytce. Dioda alarmu jest domyślnie wyłączona (`SMARTMED_ALARM_LED_PIN`), a brak danych i wartości spoza zakresu dają tylko komunikat tekstowy.

Test obliczeń C++ na komputerze (wymaga `g++` albo `clang++`):

```bash
bash firmware/host-test/run_host_test.sh
```

## Ważne ograniczenia

- Wyniki są z eksperymentu symulacyjnego, nie z fizycznych czujników szpitalnych.
- Model zna tylko tryb `operation`. W trybie dyżurnym i septycznym alarm trwa cały czas.
- Dane treningowe mają mały rozrzut: temperatura stale wyższa o 0,5°C jest zgłaszana jako anomalia.
- Model zakłada pomiar co 2 sekundy. Przy przerwach ponad 10 sekund włącza się alarm braku danych.
- Fałszywe Δp bliskie 0 wygląda jak otwarte drzwi, a fałszywa wilgotność ok. 65% jak awaria nawilżacza. Strażnik zgłosi alarm, ale nie rozpozna fałszu.
- Wiarygodny, lecz fałszywy pomiar z poprawnym `seq` może nie zostać wykryty. Dlatego Strażnik nie zastępuje mTLS i ACL.
- AI jest warstwą nadzorczą. Nie może blokować niezależnych, certyfikowanych alarmów gazowych ani lokalnych pętli regulacji HVAC.

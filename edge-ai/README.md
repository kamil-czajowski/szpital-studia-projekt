# Smart-Med – Edge AI / TinyML (Strażnik AI)

Moduł wykrywa anomalie w telemetrii HVAC sali operacyjnej (HVK) i podejrzane połączenie zdarzeń: otwarcie drzwi serwerowni i spadek ciśnienia tlenu. Działa w naszym laboratorium jako kontener `ai-guard`: czyta pomiary z brokera EMQX przez mTLS, ocenia je czterema modelami INT8 i zgłasza alarm: który to atak albo która awaria i co zrobić. Te same komunikaty widać w Grafanie. Strażnik jest **nadzorczy**: ostrzega, ale nie steruje wentylacją ani nastawami procesu.

## Uruchomienie w laboratorium (Docker)

Strażnik startuje razem z brokerem i symulatorem z etapu 3. Przy pierwszym uruchomieniu trzeba jeszcze utworzyć `.env` ([instrukcja labu](../Broker%20mqtt%20i%20symulator%20telemetrii/INSTRUKCJA.md)).

```bash
cd "Broker mqtt i symulator telemetrii"
docker compose down                  # tylko jeśli lab już działał: broker wczyta nowe ACL
./scripts/generate-certs.sh          # dogeneruje brakujące certyfikaty, resztę zostawi
docker compose up -d --build
```

1. Otwórz panel symulatora <http://localhost:8000>, kliknij **Połącz**, a potem **Start**.
2. Otwórz panel Strażnika <http://localhost:8001>. Po chwili pokaże „Praca normalna”.
3. W panelu symulatora kliknij dowolny **ATAK**, np. **Δp ≈ 0 Pa**. Strażnik przy najbliższym pomiarze napisze, który odczyt jest fałszywy i jaka wartość wynika z pozostałych czujników.
4. Kliknij dowolną **AWARIĘ**. Wentylator i okno Strażnik rozpozna od razu, a filtr, chłodnicę i nagrzewnicę po 20–60 s, bo psują salę powoli.
5. Otwórz Grafanę <http://localhost:3000>. Na górze jest to samo: co się dzieje w sali i co zrobić. Na wykresach czas ataku jest fioletowy, a awarii czerwony.
6. Przejdź do sekcji **3. Tlen medyczny i serwerownia OT** i pokaż [cztery kroki poniżej](#drzwi-serwerowni-i-tlen).
7. Kliknij **Stop**. Po 10 sekundach pojawi się alarm „BRAK DANYCH” z bramy i z czujnika tlenu.

Alarmy są też w logu: `docker logs -f ai-guard`.

| Alarm (`cause`) | Kiedy |
|---|---|
| ATAK: fałszywy odczyt Δp, temperatury, wilgotności albo nawiewu (`attack`) | jeden czujnik pokazuje co innego, niż wynika z pozostałych |
| AWARIA: wentylator, filtr HEPA, chłodnica, nagrzewnica, otwarte okno (`failure`) | kilka parametrów zmienia się razem, tak jak przy tej awarii |
| TRYB: dyżur albo septyczny (`mode`) | ktoś zmienił tryb sali |
| MOŻLIWY ATAK: drzwi serwerowni i spadek ciśnienia tlenu (`attack`) | ciśnienie spadło, gdy drzwi były otwarte albo do 2 minut po ich zamknięciu |
| AWARIA: nietypowe ciśnienie tlenu (`failure`) | spadek albo wzrost większy niż przy zwykłym poborze, niezależnie od drzwi |
| NIEZNANE ZDARZENIE (`anomaly`, `mismatch`) | modele widzą anomalię, ale nie przypomina ona żadnego znanego zdarzenia |
| BŁĘDNY ODCZYT (`bad_value`) | wartość spoza zakresu czujnika, `q` inne niż `good`, błędny JSON |
| MOŻLIWY ATAK: powtórzony albo stary numer `seq` (`old_seq`) | ktoś mógł wstrzyknąć albo powtórzyć wiadomość |
| BRAK DANYCH z bramy albo o ciśnieniu tlenu (`no_data`) | brak kompletnej próbki od ponad 10 s |

Kilka alarmów może trwać naraz, np. awaria wentylatora i fałszywe Δp, które ją ukrywa. Alarm o ataku kończy się po 3 normalnych próbkach (6 s), a o awarii po 30 (1 min), bo sala wraca do normy powoli. Luka w numerach `seq` to tylko ostrzeżenie w logu.

Strażnik publikuje w `smartmed/mon/serwerownia-ot/ai-guard-01/`:

```text
ai/anomaly_score   {"ts":"…","v":6.4,"u":"x_threshold","q":"good","seq":42,"src":"or1/gw-hvk-01","anomaly":true,"kmeans":3.1,"correlation":6.4,
                    "status":"ATAK: fałszywy odczyt Δp (HVK-01)","todo":"Sprawdź drzwi sali. […]"}
evt/alarm          {"ts":"…","src":"or1/gw-hvk-01","state":"ALARM","cause":"attack","diagnosis":"false_dp_pa","title":"ATAK: fałszywy odczyt Δp (HVK-01)",
                    "detail":"Δp 1.5 Pa, a z pozostałych czujników wychodzi 15 Pa […]","advice":"Sprawdź drzwi sali. […]","status":"…","todo":"…"}
state              "online" / "offline" (LWT, retained)
```

`title` i `advice` dotyczą jednego alarmu, a `status` i `todo` wszystkiego, co właśnie trwa w sali.

## Skąd Strażnik wie, co się stało?

| Pytanie | Model | Uczony na |
|---|---|---|
| Czy stan sali jest typowy? | K-means (`guard/detector.py`) | normalnej pracy |
| Czy czujniki do siebie pasują? | sieć korelacji (`guard/correlation.py`) | normalnej pracy |
| Który to atak albo awaria? | sieć zdarzeń (`guard/events.py`) | symulowanych atakach, awariach i zmianach trybu |
| Czy drzwi serwerowni i ciśnienie tlenu to typowe połączenie? | drugi K-means (`guard/oxygen.py`) | normalnej pracy |

O tym, **czy** w sali jest anomalia, decydują tylko dwa pierwsze modele. Trzeci nadaje jej nazwę. Dzięki temu Strażnik zgłosi też zdarzenie, którego nie zna.

Sieć korelacji przewiduje każdy czujnik z trzech pozostałych. Zależności znalazła sama w danych:

| Zależność | Skąd się bierze |
|---|---|
| Δp ↔ nawiew | ciśnienie wytwarza wentylator |
| temperatura ↔ wilgotność (odwrotnie) | cieplejsze powietrze mieści więcej pary |

Sieć zdarzeń patrzy na ostatnią minutę pomiarów i na błędy sieci korelacji. Przy ataku zmienia się jeden czujnik, a przy awarii kilka naraz, każda w swoim tempie.

Skuteczność sprawdza `python evaluate_diagnosis.py` (wynik: [`reports/diagnosis.md`](reports/diagnosis.md)), a metryki modeli są w [`reports/metrics.md`](reports/metrics.md).

## Drzwi serwerowni i tlen

Wejście do serwerowni to codzienność. Niewielki spadek ciśnienia tlenu też, bo kilka respiratorów naraz bierze go więcej. Podejrzane jest dopiero jedno zaraz po drugim. Pokaz w panelu symulatora, sekcja **3**:

| Krok | Przycisk | Co mówi Strażnik |
|---|---|---|
| 1 | **Większy pobór tlenu** (400 → ok. 378 kPa) | Praca normalna |
| 2 | **Nieszczelność instalacji tlenu** (400 → ok. 290 kPa) | AWARIA: nietypowe ciśnienie tlenu |
| 3 | **Ktoś wchodzi do serwerowni** | Praca normalna |
| 4 | **Drzwi serwerowni + spadek ciśnienia O₂** (ten sam spadek co w kroku 1) | MOŻLIWY ATAK: drzwi serwerowni i spadek ciśnienia tlenu |

Zwykły próg alarmowy (320 kPa) w kroku 4 w ogóle nie reaguje. Po krokach 1 i 2 kliknij **Przywróć normalną pracę** (sekcja 2) i poczekaj ok. pół minuty, aż ciśnienie wróci do 400 kPa. Nie zmieniaj kolejności: Strażnik pamięta otwarte drzwi przez 2 minuty, więc nieszczelność tuż po nich da oba alarmy naraz.

Model dostaje dwie liczby: ciśnienie i informację, czy drzwi były otwarte w ostatnich 2 minutach. Uczył się tylko na spokojnej pracy, wizytach w serwerowni i okresach większego poboru, nigdy na obu zdarzeniach naraz. Nikt nie wpisał reguły „drzwi i spadek = alarm”. Żeby nazwać zdarzenie, Strażnik pyta model drugi raz, udając, że drzwi są zamknięte: jeśli wtedy wynik jest w normie, to niezwykłe było samo połączenie.

![Panel Strażnika: możliwy atak, drzwi serwerowni i spadek ciśnienia tlenu](reports/panel-tlen.jpg)

Skuteczność sprawdza `python evaluate_oxygen.py` (wynik: [`reports/oxygen.md`](reports/oxygen.md)).

## Co znajduje się w module

- `guard/` – kontener Strażnika: `detector.py` (K-means), `correlation.py` (sieć korelacji), `events.py` (sieć zdarzeń), `monitor.py` (próbki i alarmy), `oxygen.py` (drzwi serwerowni i tlen), `alerts.py` (teksty alarmów i porad), `main.py` (MQTT i panel), `index.html`.
- `src/log_import.py` – import i czyszczenie logów MQTT z `test-HVK01/`.
- `src/lab_room.py` – symulator sali z labu (`simulator/app/sensor.py`) z przyspieszonym zegarem; „naciska” te same przyciski, co w panelu.
- `src/dataset.py` – powtarzalne dane normalne i scenariusze anomalii z tego symulatora.
- `src/correlation.py` – trening sieci korelacji i kwantyzacja do INT8.
- `src/events.py` – trening sieci zdarzeń i kwantyzacja do INT8.
- `src/oxygen.py` – trening modelu drzwi i tlenu na symulatorze z labu (`simulator/app/oxygen.py`).
- `src/model.py` – trening K-means, kalibracja progów i ewaluacja wszystkich modeli na osobnym teście.
- `src/integrity_guard.py` – kontrola nadawcy i numeracji `seq` w zapisanych logach z etapu 4.
- `models/` – K-means: `model_int8.json` (dla kontenera) i `model_int8.h` (dla ESP32); sieć korelacji: `correlation_int8.json`; sieć zdarzeń: `events_int8.json`; drzwi i tlen: `oxygen_int8.json`.
- `data/`, `reports/` – dane, metryki, predykcje, wykres, zrzuty i zapisy testów na żywo.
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
python run_pipeline.py          # ok. 3 minuty
python evaluate_diagnosis.py    # ok. 5 minut
python evaluate_oxygen.py       # poniżej minuty
python -m unittest discover -s tests -v
```

Skrypt importuje logi z etapu 4, generuje zbiory, trenuje cztery modele, wyznacza progi, zapisuje metryki i wykres oraz eksportuje modele. Po treningu przebuduj kontener: `docker compose up -d --build ai-guard`.

## Dane i etykiety

Zaimportowane logi z testu HVK-01 zawierają 8 obserwacji i tylko jeden kanał – `dp_pa`. Zostały zachowane jako osobny zbiór; nie wystarczają do trenowania modelu wielokanałowego.

Dlatego trening i ewaluacja używają **danych symulowanych** z labowego symulatora (`sensor.py`). Przyjęto tryb `operation`: 15 Pa, 20°C, 50% RH, 2400 m³/h, próbka co 2 sekundy. Scenariusze testowe to wszystkie przyciski z panelu (6 ataków i 5 awarii) oraz spadek nawiewu o 8% ukryty starymi odczytami Δp. Podział odbywa się na poziomie osobnych epizodów, a nie losowych wierszy.

- `train_normal.csv` – normalna praca przy zwykłych nastawach (K-means i sieć korelacji).
- `train_setpoints.csv` – normalna praca przy różnych nastawach temperatury i nawiewu (tylko sieć korelacji, żeby znała zależności w szerokim zakresie).
- `validation_normal.csv` – wyłącznie normalne próbki do kontroli progu alarmu.
- `test_labeled.csv` – osobne epizody normalne i anomalne.

W pamięci, bez zapisu do pliku, powstają jeszcze: przebieg 200 000 normalnych próbek do kalibracji progów i 16 000 symulowanych sal dla sieci zdarzeń. W tych salach są przyciski z panelu, inne fałszywe wartości, zmiany trybu i awarie ukryte atakiem.

`edge_impulse_import.csv` to eksport do dalszego importu do platformy Edge Impulse. Importu przez konto Edge Impulse nie wykonano.

## Modele i kwantyzacja

**K-means** ma 3 centroidy i 8 cech: cztery wartości i ich różnice względem poprzedniej próbki. Wejście i centroidy są w INT8, suma kwadratów odległości w INT32.

**Sieć korelacji** to cztery sieci 3 → 8 (ReLU) → 1. Wejścia, wagi i wyjścia neuronów są w INT8, sumy i przesunięcia (bias) w INT32. Wynik to największy błąd przewidywania podzielony przez jego próg.

**Sieć zdarzeń** ma 36 wejść, trzy warstwy ukryte (64, 64 i 32 neurony ReLU) i 11 wyjść: po jednym na fałszywy czujnik, awarię i tryb. Wagi INT8 zajmują ok. 9,5 kB.

**Drzwi i tlen** to K-means z 6 centroidami i 2 cechami. Próg to percentyl 99,99 dla normalnej pracy.

Progi dwóch pierwszych modeli to percentyl 99,995 dla normalnej pracy. Porównanie float32 i INT8 jest w [`reports/metrics.md`](reports/metrics.md).

Kontener i trening liczą to samo: `tests/test_guard.py` porównuje modele dla wszystkich 8790 próbek testowych.

## Opcjonalnie: ESP32

`firmware/edge_ai_esp32/` to K-means w C++ ze szkicem Arduino (bez obu sieci), który czyta próbki z portu szeregowego. Laboratorium go nie potrzebuje. Szkicu nie uruchomiono na fizycznej płytce. Dioda alarmu jest domyślnie wyłączona (`SMARTMED_ALARM_LED_PIN`), a brak danych i wartości spoza zakresu dają tylko komunikat tekstowy.

Test obliczeń C++ na komputerze (wymaga `g++` albo `clang++`):

```bash
bash firmware/host-test/run_host_test.sh
```

## Ważne ograniczenia

- Wyniki są z eksperymentu symulacyjnego, nie z fizycznych czujników szpitalnych.
- Sieci nauczyły się fizyki i awarii zapisanych w naszym symulatorze. W prawdziwej sali trzeba je nauczyć na prawdziwych pomiarach.
- W trybie dyżurnym i septycznym alarm „TRYB” trwa cały czas. Awarii w tych trybach Strażnik nie był uczony.
- Modele potrzebują wszystkich 4 parametrów. Sala, która wysyła samo Δp (test HVK-01), nie jest oceniana.
- Model zakłada pomiar co 2 sekundy. Przy przerwach ponad 10 sekund włącza się alarm braku danych.
- Zepsuty czujnik wygląda tak samo jak atak. Prawdziwe otwarte drzwi też: spada tylko Δp. Strażnik pisze wtedy „ATAK” i prosi, żeby najpierw sprawdzić drzwi. Rozróżniłby to dopiero czujnik otwarcia drzwi.
- Gdy atak ukrywa awarię, pierwsza nazwa bywa błędna. Awaria i tak zostaje zgłoszona, zwykle po kilku sekundach (zob. [`reports/diagnosis.md`](reports/diagnosis.md)).
- Cztery fałszywe, ale pasujące do siebie pomiary z poprawnym `seq` nie zostaną wykryte. Dlatego Strażnik nie zastępuje mTLS i ACL.
- AI jest warstwą nadzorczą. Nie może blokować niezależnych, certyfikowanych alarmów gazowych ani lokalnych pętli regulacji HVAC.

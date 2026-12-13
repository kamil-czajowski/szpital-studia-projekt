# Etap 5 – Edge AI / TinyML dla systemu Smart-Med

## 1. Cel i zakres

Celem etapu jest przygotowanie lokalnej detekcji anomalii w telemetrii sali operacyjnej HVK. Model działa w naszym laboratorium Docker jako Strażnik AI (`ai-guard-01`, MON-01), obok brokera EMQX i symulatora z etapu 3, bez połączenia z chmurą. Model pełni funkcję nadzorczą: analizuje pomiary, zgłasza alarm i nie wydaje poleceń sterujących wentylacją. Rozwiązanie uzupełnia segmentację, mTLS i ACL, ale ich nie zastępuje.

Zakres demonstratora obejmuje cztery kanały używane przez istniejący symulator: różnicę ciśnień sala–korytarz (`dp_pa`), temperaturę (`t_c`), wilgotność względną (`rh_pct`) i przepływ nawiewu (`flow_m3h`). Przyjęto tryb `operation` z wartościami zadanymi odpowiednio 15 Pa, 20°C, 50% i 2400 m³/h oraz częstotliwość próbkowania 1 próbka / 2 sekundy.

## 2. Przygotowanie i oczyszczenie danych

Przeanalizowano dostępne logi `test-HVK01/odbiornik.log`, `test-HVK01/przebieg.log` oraz wariant po mTLS/ACL. Skrypt `edge-ai/src/log_import.py` wydobywa temat MQTT, czas, wartość, jednostkę, jakość, numer `seq`, nadawcę i profil zabezpieczeń. Odrzuca niepoprawne rekordy, sprawdza jakość i usuwa dokładne duplikaty.

Z obu wariantów testu HVK-01 zaimportowano 8 poprawnych obserwacji, wszystkie dotyczą kanału `dp_pa`. W otwartym wariancie log wskazuje publikację w temacie bramy przez klienta `test-injector-01`. Po zabezpieczeniu mTLS/ACL w odbiorniku nie ma próbki z odrzuconej publikacji. Są to dowody laboratoryjne, a nie pełny zbiór czasowy czterech sygnałów, więc nie wykorzystano ich do trenowania wielokanałowego modelu.

W celu zbudowania powtarzalnego zbioru uczącego przygotowano generator danych na podstawie dynamiki procesu z `Broker mqtt i symulator telemetrii/simulator/app/sensor.py`. Generator wykorzystuje proces Ornsteina–Uhlenbecka i szum przetworników z symulatora. Dane syntetyczne są przechowywane oddzielnie od zaimportowanych logów rzeczywistych.

## 3. Podział danych

Podział wykonano na odrębne epizody, aby próbki z tej samej sesji nie trafiały równocześnie do treningu i testu.

| Zbiór | Liczba próbek | Zawartość |
|---|---:|---|
| Trening | 3600 | wyłącznie normalna praca |
| Kalibracja progu | 50 000 | jeden ciągły przebieg normalnej pracy (ok. 28 h), generowany w pamięci, bez zapisu do CSV |
| Walidacja | 900 | wyłącznie normalna praca; kontrola progu na osobnych danych |
| Test | 3900 | normalna praca i scenariusze anomalii |

Zbiór testowy zawiera 2658 próbek normalnych i 1242 próbki oznaczone jako anomalne. Uwzględniono cztery scenariusze: otwarcie drzwi sali, awarię wentylatora nawiewu, awarię nawilżacza oraz pojedynczy fałszywy odczyt ciśnienia. Każdy scenariusz anomalii występuje w pięciu niezależnych epizodach.

Pliki CSV znajdują się w `edge-ai/data/generated/`. Dodatkowo wygenerowano `edge_impulse_import.csv` z kanałami pomiarowymi, etykietą, nazwą scenariusza i identyfikatorem epizodu. To przygotowany plik wymiany do importu do platformy takiej jak Edge Impulse; nie deklaruje się importu wykonanego na koncie zewnętrznym.

## 4. Model detekcji anomalii

Zastosowano nienadzorowany algorytm K-means z trzema centroidami. Model jest uczony wyłącznie na próbkach normalnej pracy. Wejście zawiera osiem cech: cztery bieżące wartości pomiarowe i cztery różnice względem poprzedniej próbki. Dzięki temu model reaguje zarówno na nietypowy poziom sygnału, jak i na nagłą zmianę.

Parametry standaryzacji wyznaczono na zbiorze treningowym. Próg alarmu to percentyl 99,99 odległości próbek normalnych od najbliższego centroidu, policzony na przebiegu kalibracyjnym. Próbka jest oznaczana jako anomalia, gdy jej odległość przekroczy ten próg.

Tak wysoki percentyl wynika z częstotliwości pomiarów: próbka przychodzi co 2 sekundy, czyli 43 200 razy na dobę. Pierwsza wersja z percentylem 99 dawała ok. 435 fałszywych alarmów na dobę.

## 5. Kwantyzacja i uruchomienie w laboratorium

Wykonano kwantyzację symetryczną do INT8 wejściowego wektora cech i centroidów. Odległość euklidesowa jest liczona jako suma kwadratów różnic z akumulatorem INT32. Zakres INT8 jest dwa razy szerszy niż największe odchylenie w danych treningowych, żeby silne anomalie nie były ucinane do wartości granicznej.

Model działa w kontenerze `ai-guard` uruchamianym razem z resztą laboratorium (`docker compose up -d --build`). Sama inferencja to czysty Python bez bibliotek ML; kontener zajmuje ok. 23 MB pamięci.

| Element | Rozwiązanie |
|---|---|
| Tożsamość | certyfikat klienta `ai-guard-01` (mTLS, port 8883), bez hasła |
| Wejście | `smartmed/hvk/+/+/tele/#`; cztery parametry z tym samym `seq` tworzą jedną próbkę |
| Wyjście | `smartmed/mon/serwerownia-ot/ai-guard-01/`: `ai/anomaly_score`, `evt/alarm`, `state` |
| Uprawnienia | ACL wg [docs/02 § 6](../docs/02-przeplywy-danych-dfd.md); brak prawa do poleceń `cmd` |
| Lokalny alarm | panel <http://localhost:8001> i log kontenera; działają także bez brokera |

Wynik `anomaly_score` to odległość podzielona przez próg, więc wartość powyżej 1 oznacza anomalię. Alarm ma pięć możliwych przyczyn: anomalia wykryta przez model, pomiary niepasujące do siebie (§ 7), brak danych przez 10 sekund, niemożliwa albo uszkodzona wartość oraz powtórzony lub stary numer `seq`. Alarm kończy się po trzech kolejnych próbkach normalnych.

W `edge-ai/firmware/` jest też wersja tego samego modelu dla ESP32 (C++ i szkic Arduino). To wariant dodatkowy: arytmetykę sprawdza test na komputerze, ale szkicu nie uruchomiono na fizycznej płytce.

## 6. Wyniki ewaluacji

Wyniki pochodzą z wygenerowanego, deterministycznego zbioru testowego; nie są pomiarami z rzeczywistego szpitala ani testem na fizycznym ESP32.

| Metryka | Wynik |
|---|---:|
| Accuracy | 99,79% |
| Detection Rate – poziom próbki | 99,92% |
| False Positive Rate | 0,26% |
| Fałszywe alarmy przy normalnej pracy (5 symulowanych dób) | 4,8 na dobę |
| Precision | 99,44% |
| F1-score | 99,68% |
| Detection Rate – poziom epizodu | 100,00% (20/20) |
| Średnia latencja wykrycia w wykrytych epizodach | 0,0 s od pierwszej próbki anomalii |

Macierz pomyłek: TP = 1241, TN = 2651, FP = 7, FN = 1.

| Scenariusz | Wykryte epizody | Detection Rate epizodów | Średnia latencja |
|---|---:|---:|---:|
| Otwarcie drzwi | 5/5 | 100% | 0,0 s |
| Awaria wentylatora | 5/5 | 100% | 0,0 s |
| Awaria nawilżacza | 5/5 | 100% | 0,0 s |
| Fałszywy odczyt ciśnienia | 5/5 | 100% | 0,0 s |

Latencję liczono od pierwszej próbki scenariusza anomalii do pierwszej próbki oznaczonej przez model. Wynik 0,0 s oznacza wykrycie już w pierwszej dostępnej próbce anomalii. Ponieważ próbki są pobierane co 2 sekundy, w rzeczywistym zastosowaniu czas reakcji zależy także od fazy cyklu próbkowania i czasu odczytu czujników.

Szczegółowe wyniki znajdują się w `edge-ai/reports/metrics.md`, predykcje w `edge-ai/reports/test_predictions.csv`, a wykres wyników w `edge-ai/reports/anomaly_scores.png`.

### Test na żywo w laboratorium

Strażnika sprawdzono 13.12.2026 w Dockerze, z symulatorem wysyłającym pomiary co 2 sekundy przez mTLS.

| Scenariusz | Reakcja Strażnika | Koniec alarmu |
|---|---|---:|
| Normalna praca przez 10 minut (300 próbek) | brak alarmu | – |
| Czujnik temperatury pokazuje 1000°C przez 10 s | niemożliwa wartość; pomiary nie pasują do siebie | po 16 s |
| Czujnik temperatury pokazuje 35°C przez 10 s | pomiary nie pasują do siebie | po 16 s |
| Otwarte drzwi | anomalia, „wygląda na otwarte drzwi” | po 34 s |
| Awaria nawilżacza | anomalia, „wygląda na awarię nawilżacza” | po 26 s |
| Awaria wentylatora | anomalia, „wygląda na awarię wentylatora” | po 78 s |
| Zatrzymanie symulatora | brak danych (po 10 s) | 4 s po wznowieniu |
| Wyłączony broker | brak danych, panel działa dalej | 6 s po ponownym połączeniu |
| Atak: fałszywe 35°C z kolejnym `seq`, port 1883 otwarty | powtórzony `seq`; pomiary nie pasują do siebie | po 8 s |
| Atak: fałszywe 15 Pa z `seq=1` przy otwartych drzwiach, port 1883 otwarty | stary numer `seq`; alarm o drzwiach trwa dalej | razem z alarmem o drzwiach |
| Atak po włączeniu mTLS i ACL (`hvk01-post.sh`) | wiadomość odrzuca broker, do Strażnika nie dociera | – |

Awarie były zgłaszane przy najbliższym pomiarze, czyli w ciągu 2 sekund. Alarm trwa tak długo, jak długo parametr wraca do normy. Gdy wraca powoli i waha się przy progu, alarm może na chwilę włączyć się drugi raz. Zapis testu: [`edge-ai/reports/test-na-zywo.log`](../edge-ai/reports/test-na-zywo.log); ostatni wiersz tabeli pochodzi z osobnego przebiegu tego samego dnia.

![Panel Strażnika AI: czujnik temperatury pokazuje 35°C, reszta bez zmian](../edge-ai/reports/panel-alarm.jpg)

## 7. Kontrola integralności i ograniczenia

Sam model ML nie jest wiarygodnym mechanizmem uwierzytelniania danych. Fałszywy pomiar mieszczący się w normalnym zakresie może nie zostać wykryty przez analizę procesu. Dlatego Strażnik osobno sprawdza numery `seq`: powtórzony lub cofnięty numer od razu wywołuje alarm, a taka wiadomość nie trafia do modelu. O tym, kto w ogóle może publikować w gałęzi bramy, decydują certyfikat mTLS i ACL. Zapisane logi z etapu 4 analizuje moduł `integrity_guard.py`.

### Awaria w sali czy fałszywy pomiar?

Model wykrywa, że próbka jest nietypowa, ale nie wyjaśnia przyczyny. Dlatego po wykryciu anomalii Strażnik porównuje czujniki ze sobą. Parametry jednej sali są powiązane, więc prawdziwa awaria zostawia ślad w więcej niż jednym miejscu:

- gdy spada nawiew, spada też Δp, bo to wentylator je wytwarza;
- gdy powietrze się ogrzewa, spada wilgotność względna, bo cieplejsze powietrze mieści więcej pary.

Przykład: temperatura skacze z 20 na 1000°C, a wilgotność, Δp i nawiew stoją w miejscu. Sala się nie nagrzała, więc albo zepsuł się czujnik, albo ktoś podrzucił pomiar. Strażnik zgłasza „pomiary nie pasują do siebie (awaria czujnika albo atak)” i podaje, co skoczyło, a co się nie zmieniło. Tak samo działa to dla 35°C, czyli wartości, której zwykła kontrola zakresu nie odrzuci.

Z samych wartości nie da się odróżnić awarii czujnika od ataku. Pomaga numer `seq`: jeśli razem z tym alarmem pojawia się powtórzony numer, ktoś nadaje obok bramy, więc to prawdopodobnie atak. Gdy numeracja jest poprawna, bardziej prawdopodobny jest zepsuty czujnik, ale przejęta brama wyglądałaby tak samo.

Reguły są stałe i zapisane w `edge-ai/guard/crosscheck.py`. Nie są częścią uczoną modelu. Sprawdzono je na modelu sali z symulatora, po 1000 prób na scenariusz (`edge-ai/evaluate_diagnosis.py`):

| Zdarzenie | Poprawnie nazwana przyczyna |
|---|---:|
| Otwarte drzwi, awaria wentylatora, awaria nawilżacza | 100% |
| Fałszywa temperatura: 0, 35 i 1000°C albo o 2–5°C za wysoka | 100% |
| Fałszywe: wilgotność 0%, nawiew 0 m³/h, Δp 60 Pa | 100% |
| Awaria wentylatora ukryta fałszywym Δp = 15 Pa | 100% |
| Fałszywe Δp = 0 Pa (wygląda jak otwarte drzwi) | 0% |
| Fałszywa wilgotność 65% (wygląda jak awaria nawilżacza) | 0% |

W dwóch ostatnich przypadkach alarm jest, ale Strażnik uznaje go za awarię w sali i dopisuje, żeby sprawdzić czujnik. Do rozróżnienia potrzebny byłby dodatkowy sygnał, np. czujnik otwarcia drzwi. Reguły powstały na tym samym symulatorze, na którym je sprawdzono, więc w prawdziwej sali wynik byłby gorszy.

Ograniczenia:

- Strażnik nie odróżni przejętej bramy, która sama wysyła wiarygodne wartości z kolejnymi numerami `seq`.
- Model zna tylko tryb `operation`. W trybie `standby` i `septic_negative` alarm trwa cały czas, a przy szybkich zmianach trybu Strażnik może błędnie zgłosić niepasujące pomiary.
- Dane treningowe mają bardzo mały rozrzut. Temperatura stale wyższa o 0,5°C jest zgłaszana jako anomalia, choć mieści się w normie symulatora (±3°C).
- Nie zrealizowano jeszcze korelacji otwarcia drzwi serwerowni ze spadkiem ciśnienia tlenu (issue #21).
- Wyniki należy ponownie zweryfikować na danych z docelowych czujników, uwzględniając różnice urządzeń, kalibrację, szum, dryft i awarie.

## 8. Znaczenie pracy offline

Strażnik nie korzysta z Internetu: model jest wbudowany w obraz kontenera, a inferencja odbywa się lokalnie. Gdy zniknie broker, po 10 sekundach włącza się alarm „brak danych”, a panel działa dalej. Po powrocie brokera Strażnik sam wznawia połączenie. Historia 50 ostatnich zdarzeń jest w pamięci i znika po restarcie; log kontenera zostaje do jego usunięcia.

Zgodnie z zasadą safety-first model nie może wyłączać wentylatorów, zmieniać nastaw ani zastępować niezależnych i certyfikowanych alarmów instalacji gazów medycznych. Utrata sieci nie może zatrzymać lokalnych funkcji regulacyjnych i alarmowych.

## 9. Odtworzenie eksperymentu

Strażnik w laboratorium (pliki `.env` i certyfikaty: [instrukcja labu](../Broker%20mqtt%20i%20symulator%20telemetrii/INSTRUKCJA.md)):

```bash
cd "Broker mqtt i symulator telemetrii"
./scripts/generate-certs.sh
docker compose up -d --build
```

Potem w panelu symulatora (<http://localhost:8000>) **Połącz** i **Start**, a w panelu Strażnika (<http://localhost:8001>) widać wynik modelu i alarmy.

Trening modelu i testy:

```bash
cd edge-ai
python -m venv .venv
# aktywacja środowiska zależnie od systemu
pip install -r requirements.txt
python run_pipeline.py
python -m unittest discover -s tests -v
```

Wyniki są deterministyczne dla ziaren generatora zapisanych w `dataset.py` i `model.py`.

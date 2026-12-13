# Etap 5 – Edge AI / TinyML dla systemu Smart-Med

## 1. Cel i zakres

Celem etapu jest przygotowanie lokalnej detekcji anomalii w telemetrii sali operacyjnej HVK. Model działa w naszym laboratorium Docker jako Strażnik AI (`ai-guard-01`, MON-01), obok brokera EMQX i symulatora z etapu 3, bez połączenia z chmurą. Model pełni funkcję nadzorczą: analizuje pomiary, zgłasza alarm i nie wydaje poleceń sterujących wentylacją. Rozwiązanie uzupełnia segmentację, mTLS i ACL, ale ich nie zastępuje.

Zakres demonstratora obejmuje cztery kanały używane przez istniejący symulator: różnicę ciśnień sala–korytarz (`dp_pa`), temperaturę (`t_c`), wilgotność względną (`rh_pct`) i przepływ nawiewu (`flow_m3h`). Przyjęto tryb `operation` z wartościami zadanymi odpowiednio 15 Pa, 20°C, 50% i 2400 m³/h oraz częstotliwość próbkowania 1 próbka / 2 sekundy.

## 2. Przygotowanie i oczyszczenie danych

Przeanalizowano dostępne logi `test-HVK01/odbiornik.log`, `test-HVK01/przebieg.log` oraz wariant po mTLS/ACL. Skrypt `edge-ai/src/log_import.py` wydobywa temat MQTT, czas, wartość, jednostkę, jakość, numer `seq`, nadawcę i profil zabezpieczeń. Odrzuca niepoprawne rekordy, sprawdza jakość i usuwa dokładne duplikaty.

Z obu wariantów testu HVK-01 zaimportowano 8 poprawnych obserwacji, wszystkie dotyczą kanału `dp_pa`. W otwartym wariancie log wskazuje publikację w temacie bramy przez klienta `test-injector-01`. Po zabezpieczeniu mTLS/ACL w odbiorniku nie ma próbki z odrzuconej publikacji. Są to dowody laboratoryjne, a nie pełny zbiór czasowy czterech sygnałów, więc nie wykorzystano ich do trenowania wielokanałowego modelu.

Dane uczące pochodzą z symulatora sali z naszego labu (`Broker mqtt i symulator telemetrii/simulator/app/sensor.py`), uruchamianego z przyspieszonym zegarem. Parametry wahają się wokół nastaw (proces Ornsteina–Uhlenbecka) i są powiązane fizyką sali:

- **Δp = szczelność sali · (nawiew / 2400)²**, bo ciśnienie wytwarza wentylator;
- **wilgotność względna = ilość pary · es(20°C) / es(T)**, bo cieplejsze powietrze mieści więcej pary (wzór Magnusa).

W normalnej pracy daje to korelację +0,93 między Δp i nawiewem oraz −0,93 między temperaturą i wilgotnością. Dane z symulatora są przechowywane oddzielnie od zaimportowanych logów z etapu 4.

## 3. Podział danych

Podział wykonano na odrębne epizody, aby próbki z tej samej sesji nie trafiały równocześnie do treningu i testu.

| Zbiór | Liczba próbek | Zawartość |
|---|---:|---|
| Trening: zwykłe nastawy | 3600 | wyłącznie normalna praca |
| Trening: różne nastawy | 7200 | wyłącznie normalna praca, temperatura 17–26°C, nawiew 1200–2700 m³/h (jak przy rozruchu instalacji) |
| Walidacja | 900 | wyłącznie normalna praca |
| Kalibracja progów | 200 000 | ciągły przebieg normalnej pracy (4,6 doby), w pamięci, bez zapisu do CSV |
| Test | 5100 | 3000 próbek normalnych i 2100 z anomalią |

W teście jest siedem scenariuszy po 10 epizodów: trzy awarie w sali (drzwi, wentylator, nawilżacz) i cztery fałszywe pomiary. W dwóch ostatnich **każda wartość z osobna wygląda normalnie**, a nie zgadza się tylko zależność między czujnikami. Dane z ataku i awarii nie trafiają do treningu.

Pliki CSV są w `edge-ai/data/generated/`. `edge_impulse_import.csv` to plik wymiany gotowy do importu do Edge Impulse; samego importu nie wykonano.

## 4. Dwa modele

Oba uczą się bez nadzoru, tylko na normalnej pracy. Próbka jest anomalią, gdy zgłosi ją którykolwiek.

**K-means (3 centroidy) – czy stan sali jest typowy?** Wejście to cztery pomiary i cztery różnice względem poprzedniej próbki. Wynik to odległość od najbliższego centroidu.

**Sieć korelacji – czy czujniki do siebie pasują?** To cztery małe sieci neuronowe, po jednej na czujnik (3 wejścia → 8 neuronów ReLU → 1 wyjście). Każda przewiduje swój czujnik na podstawie trzech pozostałych. Gdy sala jest zdrowa, przewidywanie się zgadza. Gdy jeden czujnik kłamie, odczyt odbiega od tego, co wynika z reszty.

Zależności nikt do sieci nie wpisał, znalazła je w danych. Tabela pokazuje, jak mocno każdy czujnik wpływa na przewidywanie:

| Przewiduje | z Δp | z temperatury | z wilgotności | z nawiewu |
|---|---:|---:|---:|---:|
| Δp | – | +0,04 | -0,01 | +0,97 |
| Temperatura | -0,02 | – | -1,03 | +0,04 |
| Wilgotność | +0,03 | -1,00 | – | -0,06 |
| Nawiew | +1,05 | -0,04 | -0,04 | – |

Próg każdego modelu to percentyl 99,995 na przebiegu kalibracyjnym. Tak wysoki, bo próbka przychodzi co 2 sekundy, czyli 43 200 razy na dobę: percentyl 99 dawałby setki fałszywych alarmów dziennie.

## 5. Kwantyzacja i uruchomienie w laboratorium

Oba modele działają w INT8: wejścia, centroidy, wagi i wyjścia neuronów mają po 1 bajcie, a sumy są liczone w INT32.

| Model | Wagi float32 | Wagi INT8 | Detection Rate float32 → INT8 |
|---|---:|---:|---:|
| K-means | 96 B | 24 B | 72,2% → 72,1% |
| Sieć korelacji | 656 B | 272 B | 84,1% → 84,0% |

Modele działają w kontenerze `ai-guard` uruchamianym razem z resztą laboratorium (`docker compose up -d --build`). Inferencja to czysty Python bez bibliotek ML; kontener zajmuje 23–36 MB pamięci.

| Element | Rozwiązanie |
|---|---|
| Tożsamość | certyfikat klienta `ai-guard-01` (mTLS, port 8883), bez hasła |
| Wejście | `smartmed/hvk/+/+/tele/#`; cztery parametry z tym samym `seq` tworzą jedną próbkę |
| Wyjście | `smartmed/mon/serwerownia-ot/ai-guard-01/`: `ai/anomaly_score`, `evt/alarm`, `state` |
| Uprawnienia | ACL wg [docs/02 § 6](../docs/02-przeplywy-danych-dfd.md); brak prawa do poleceń `cmd` |
| Lokalny alarm | panel <http://localhost:8001> i log kontenera; działają także bez brokera |

`anomaly_score` to wyższy z dwóch wyników podzielonych przez próg, więc wartość powyżej 1 oznacza anomalię. Nagła zmiana włącza alarm od razu. Zmiana powolna musi się utrzymać przez 3 próbki (6 s), żeby alarm nie mrugał przy progu. Alarm kończy się po trzech kolejnych próbkach normalnych.

W `edge-ai/firmware/` jest też K-means dla ESP32 (C++ i szkic Arduino). To dodatek: arytmetykę sprawdza test na komputerze, szkicu nie uruchomiono na płytce, a sieci korelacji w nim nie ma.

## 6. Wyniki ewaluacji

Wyniki pochodzą z powtarzalnego zbioru testowego z symulatora; nie są pomiarami z rzeczywistego szpitala ani testem na fizycznym ESP32.

### Co daje sieć korelacji

Odsetek wykrytych próbek anomalii:

| Zdarzenie | Sam K-means | Sama sieć | Razem |
|---|---:|---:|---:|
| Otwarte drzwi | 100,0% | 100,0% | 100,0% |
| Awaria wentylatora | 100,0% | 0,0% | 100,0% |
| Awaria nawilżacza | 100,0% | 100,0% | 100,0% |
| Fałszywe Δp = 2 Pa (atak z etapu 4) | 100,0% | 100,0% | 100,0% |
| Czujnik temperatury pokazuje 35°C | 100,0% | 100,0% | 100,0% |
| Czujnik temperatury zawyża o 1,2°C | 4,3% | 100,0% | 100,0% |
| Nawiew spada o 8%, napastnik podaje stare Δp | 0,7% | 88,0% | 88,0% |
| **Wszystkie anomalie** | 72,1% | 84,0% | 98,3% |
| False Positive Rate | 0,00% | 0,03% | 0,03% |
| Fałszywe alarmy na dobę | 0,4 | 1,8 | 2,2 |

- **Wentylator:** sieć milczy i tak ma być. Czujniki zmieniły się razem, więc mówią prawdę; awarię zgłasza K-means.
- **Fałszywe alarmy:** 2,2 na dobę to wynik samych modeli. Cały Strażnik, który czeka na potwierdzenie powolnych zmian, miał 1 fałszywy alarm przez 5 symulowanych dób.
- **Dwa ostatnie przypadki:** K-means zauważa najwyżej sam moment skoku, potem uznaje wartości za normalne. Fałsz zdradza dopiero zależność między czujnikami.

### Metryki obu modeli razem

| Metryka | Wynik |
|---|---:|
| Accuracy | 99,27% |
| Detection Rate (sample-level) | 98,29% |
| False Positive Rate | 0,03% |
| False Positive Rate na zbiorze walidacyjnym | 0,00% |
| Fałszywe alarmy przy normalnej pracy | 2,2 na dobę |
| Precision | 99,95% |
| F1-score | 99,11% |
| Detection Rate (episode-level) | 100,00% |
| Średnia latencja wykrycia (wykryte epizody) | 0,03 s |

Macierz pomyłek: TP = 2064, TN = 2999, FP = 1, FN = 36.

![Wyniki obu modeli w scenariuszach testowych](../edge-ai/reports/anomaly_scores.png)

Latencję liczono od pierwszej próbki anomalii do pierwszego wykrycia. Próbki są co 2 sekundy, więc w praktyce dochodzi do 2 s czekania na pomiar. Szczegóły: `edge-ai/reports/metrics.md` i `test_predictions.csv`.

### Test na żywo w laboratorium

Strażnika sprawdzono 13.12.2026 w Dockerze, z symulatorem wysyłającym pomiary co 2 sekundy przez mTLS.

| Scenariusz | Reakcja Strażnika | Koniec alarmu |
|---|---|---:|
| Normalna praca przez 5 minut (ok. 150 próbek) | brak alarmu | – |
| Czujnik temperatury pokazuje 1000°C przez 10 s | niemożliwa wartość; pomiary nie pasują do siebie | po 16 s |
| Czujnik temperatury pokazuje 35°C przez 10 s | pomiary nie pasują do siebie | po 16 s |
| **Czujnik temperatury zawyża o 1,2°C przez 30 s** | pomiary nie pasują do siebie: jest 20,9°C, a z pozostałych wychodzi 19,7°C | po 36 s |
| Otwarte drzwi przez 10 s | anomalia, „wygląda na otwarte drzwi” | po 64 s |
| Awaria nawilżacza | anomalia, „wygląda na awarię nawilżacza” | po 44 s |
| Awaria wentylatora | anomalia, „wygląda na awarię wentylatora” | po 32 s |
| Zatrzymanie symulatora | brak danych (po 10 s) | po 7 s |
| Wyłączony broker | brak danych, panel działa dalej | 6 s po ponownym połączeniu |
| Tryb dyżurny (`standby`) | anomalia, „tryb dyżurny albo słabszy nawiew” (po 10 s) | trwa cały czas |
| Atak: fałszywe 35°C z kolejnym `seq`, port 1883 otwarty | powtórzony `seq`; pomiary nie pasują do siebie | po 8 s |
| **Atak: fałszywe, ale normalnie wyglądające 21,5°C**, port 1883 otwarty | powtórzony `seq`; pomiary nie pasują do siebie | po 8 s |
| Atak: fałszywe 15 Pa z `seq=1` przy otwartych drzwiach, port 1883 otwarty | stary numer `seq`; alarm o drzwiach trwa dalej | razem z alarmem o drzwiach |
| Atak po włączeniu mTLS i ACL (`hvk01-post.sh`) | wiadomość odrzuca broker, do Strażnika nie dociera | – |

Nagłe awarie były zgłaszane przy najbliższym pomiarze, czyli w ciągu 2 sekund. Alarm trwa, dopóki parametr nie wróci do normy. Zapis testu: [`edge-ai/reports/test-na-zywo.log`](../edge-ai/reports/test-na-zywo.log); ostatni wiersz tabeli pochodzi z osobnego przebiegu tego samego dnia.

![Panel Strażnika AI: 21,35°C wygląda normalnie, ale z pozostałych czujników wychodzi 20°C](../edge-ai/reports/panel-alarm.jpg)

Na zrzucie widać, po co jest sieć: temperatura 21,35°C mieści się w normie i K-means jej nie zgłasza (0,45), a sieć tak (2,63).

## 7. Kontrola integralności i ograniczenia

Sam model ML nie jest wiarygodnym mechanizmem uwierzytelniania danych. Kto poda wartości pasujące do siebie nawzajem, oszuka oba modele. Dlatego Strażnik osobno sprawdza numery `seq`: powtórzony lub cofnięty numer od razu wywołuje alarm, a taka wiadomość nie trafia do modelu. O tym, kto w ogóle może publikować w gałęzi bramy, decydują certyfikat mTLS i ACL. Zapisane logi z etapu 4 analizuje moduł `integrity_guard.py`.

### Awaria w sali czy fałszywy pomiar?

Rozstrzyga sieć korelacji. Jeśli czujniki do siebie pasują, zmieniła się sala. Jeśli nie, któryś kłamie: najczęściej ten, który skoczył. Strażnik podaje wtedy wartość, która wynika z pozostałych czujników, np. „temperatura 20 → 35 °C, a z pozostałych czujników wychodzi 20 °C”.

Ręcznie wpisana została tylko wiedza, jak wyglądają otwarte drzwi, awaria nawilżacza i awaria wentylatora (`guard/crosscheck.py`). Tego nie da się nauczyć z normalnej pracy. Te reguły nazywają alarm, ale nie decydują o jego włączeniu.

Z samych wartości nie da się odróżnić awarii czujnika od ataku. Pomaga numer `seq`: jeśli razem z tym alarmem pojawia się powtórzony numer, ktoś nadaje obok bramy, więc to prawdopodobnie atak. Przy poprawnej numeracji bardziej prawdopodobny jest zepsuty czujnik, ale przejęta brama wyglądałaby tak samo.

Sprawdzono po 1000 prób na scenariusz (`edge-ai/evaluate_diagnosis.py`):

| Zdarzenie | Poprawnie nazwana przyczyna |
|---|---:|
| Otwarte drzwi, awaria wentylatora, awaria nawilżacza | ponad 99% |
| Fałszywa temperatura: 0, 35 i 1000°C albo o 2–5°C za wysoka | 100% |
| Fałszywe wartości w normie: temperatura +1,2°C, nawiew −10% | ponad 99% |
| Fałszywe: wilgotność 0%, nawiew 0 m³/h, Δp 60 Pa | ponad 99% |
| Awaria wentylatora ukryta fałszywym Δp = 15 Pa (zgłoszone jedno i drugie) | ponad 99% |
| Fałszywe Δp = 0 Pa (wygląda jak otwarte drzwi) | 0% |
| Fałszywa wilgotność 65% (wygląda jak awaria nawilżacza) | 0% |

W dwóch ostatnich przypadkach alarm jest, ale Strażnik uznaje go za awarię w sali i dopisuje, żeby sprawdzić czujnik. Do rozróżnienia potrzebny byłby dodatkowy sygnał, np. czujnik otwarcia drzwi.

Ograniczenia:

- **Dane z symulatora.** Sieć nauczyła się fizyki, którą sami zapisaliśmy w symulatorze, i na nim była sprawdzana. W prawdziwej sali zależności są słabsze i trzeba by ją nauczyć na prawdziwych pomiarach.
- **Spójne kłamstwo.** Kto poda cztery pasujące do siebie wartości z kolejnymi numerami `seq` (np. z przejętej bramy), nie zostanie wykryty.
- **Komplet pomiarów.** Model ocenia salę dopiero, gdy ma wszystkie cztery parametry. W teście HVK-01 z etapu 4 sala OR3 wysyła samo Δp, więc spadek do 2 Pa nie daje alarmu Strażnika.
- **Tryby sali.** K-means zna tylko tryb `operation`, więc w `standby` alarm trwa cały czas, ale z opisem „tryb dyżurny albo słabszy nawiew”. Podciśnienia (`septic_negative`) nie zna żaden z modeli.
- **Drzwi serwerowni i tlen.** Korelacji otwarcia drzwi ze spadkiem ciśnienia tlenu jeszcze nie ma (issue #21).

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
python run_pipeline.py           # dane, trening obu modeli, metryki
python evaluate_diagnosis.py     # czy przyczyna alarmu jest dobrze nazywana (ok. 2 min)
python -m unittest discover -s tests -v
```

Wyniki są powtarzalne: ziarna generatora są zapisane w `dataset.py` i `model.py`.

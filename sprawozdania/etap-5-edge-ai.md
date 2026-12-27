# Etap 5 – Edge AI / TinyML dla systemu Smart-Med

## 1. Cel i zakres

Celem etapu jest przygotowanie lokalnej detekcji anomalii w telemetrii sali operacyjnej HVK. Model działa w naszym laboratorium Docker jako Strażnik AI (`ai-guard-01`, MON-01), obok brokera EMQX i symulatora z etapu 3, bez połączenia z chmurą. Model pełni funkcję nadzorczą: analizuje pomiary, zgłasza alarm i nie wydaje poleceń sterujących wentylacją. Rozwiązanie uzupełnia segmentację, mTLS i ACL, ale ich nie zastępuje.

Strażnik wykrywa też anomalię złożoną ze scenariusza: **otwarcie drzwi serwerowni OT i jednoczesny spadek ciśnienia tlenu** (sekcja 5).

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
| Sieć zdarzeń | 1 614 060 | 16 000 symulowanych sal z atakami, awariami i zmianami trybu, w pamięci |
| Test | 8790 | 4500 próbek normalnych i 4290 z anomalią |

W teście jest 12 scenariuszy po 10 epizodów: wszystkie przyciski z panelu symulatora (6 ataków i 5 awarii) i dodatkowy atak, w którym nawiew spada o 8%, a napastnik podaje stare Δp. W dwóch atakach (temperatura +1,2°C i stare Δp) **każda wartość z osobna wygląda normalnie**, a nie zgadza się tylko zależność między czujnikami.

K-means i sieć korelacji uczą się tylko na normalnej pracy. Ataki i awarie widzi w treningu jedynie sieć zdarzeń, w innych salach niż te z testu.

Pliki CSV są w `edge-ai/data/generated/`. `edge_impulse_import.csv` to plik wymiany gotowy do importu do Edge Impulse; samego importu nie wykonano.

## 4. Trzy modele sali

Dwa pierwsze decydują, **czy** jest anomalia: wystarczy, że zgłosi ją jeden z nich. Trzeci mówi, **co** się stało.

**K-means (3 centroidy) – czy stan sali jest typowy?** Wejście to cztery pomiary i cztery różnice względem poprzedniej próbki. Wynik to odległość od najbliższego centroidu.

**Sieć korelacji – czy czujniki do siebie pasują?** To cztery małe sieci neuronowe, po jednej na czujnik (3 wejścia → 8 neuronów ReLU → 1 wyjście). Każda przewiduje swój czujnik na podstawie trzech pozostałych. Gdy sala jest zdrowa, przewidywanie się zgadza. Gdy jeden czujnik kłamie, odczyt odbiega od tego, co wynika z reszty.

Zależności nikt do sieci nie wpisał, znalazła je w danych. Tabela pokazuje, jak mocno każdy czujnik wpływa na przewidywanie:

| Przewiduje | z Δp | z temperatury | z wilgotności | z nawiewu |
|---|---:|---:|---:|---:|
| Δp | – | +0,04 | -0,01 | +0,97 |
| Temperatura | -0,02 | – | -1,03 | +0,04 |
| Wilgotność | +0,03 | -1,00 | – | -0,06 |
| Nawiew | +1,05 | -0,04 | -0,04 | – |

**Sieć zdarzeń – który to atak albo awaria?** Sieć neuronowa 36 → 64 → 64 → 32 → 11 patrzy na ostatnią minutę pomiarów i na błędy sieci korelacji. Ma 11 wyjść: cztery fałszywe odczyty (Δp, temperatura, wilgotność, nawiew), pięć awarii (wentylator, filtr HEPA, chłodnica, nagrzewnica, okno) i dwa tryby (dyżur, septyczny). Wyjścia są niezależne, więc może zgłosić dwa zdarzenia naraz. Różnica, której się nauczyła: przy ataku zmienia się jeden czujnik, a przy awarii kilka, każda w swoim tempie.

Gdy sieć zdarzeń nie jest pewna, Strażnik pisze „NIEZNANE ZDARZENIE”, zamiast zgadywać.

Próg dwóch pierwszych modeli to percentyl 99,995 na przebiegu kalibracyjnym. Tak wysoki, bo próbka przychodzi co 2 sekundy, czyli 43 200 razy na dobę: percentyl 99 dawałby setki fałszywych alarmów dziennie.

## 5. Drzwi serwerowni i ciśnienie tlenu

Wejście do serwerowni to codzienność, a niewielki spadek ciśnienia tlenu też (kilka respiratorów naraz bierze go więcej). Podejrzane jest dopiero jedno zaraz po drugim: ktoś w serwerowni może właśnie podmieniać dane albo odwracać uwagę od instalacji tlenu.

Dane wysyłają dwa osobne urządzenia z własnymi certyfikatami: czujnik ciśnienia `esp-gaz-p-03` (GAZ-05) i kontrola dostępu `kd-srv-01` (KD-02, KD-03).

**Model: K-means (6 centroidów, INT8).** Dostaje ciśnienie i informację, czy drzwi były otwarte w ostatnich 2 minutach. Uczył się tylko na normalnej pracy: spokój, wizyty w serwerowni i okresy większego poboru, nigdy oba naraz. Reguły „drzwi i spadek = alarm” nikt nie wpisał.

| Ciśnienie | Drzwi zamknięte | Drzwi otwarte |
|---:|---:|---:|
| 400 kPa | 0,00 | 0,00 |
| 390 kPa | 0,02 | **3,00** |
| 378 kPa | 0,02 | **6,10** |
| 350 kPa | **24,34** | **30,42** |

To wynik modelu; powyżej 1 jest alarm. Żeby nazwać zdarzenie, Strażnik pyta model drugi raz, jakby drzwi były zamknięte. Jeśli wtedy wynik jest w normie, niezwykłe było samo połączenie („MOŻLIWY ATAK”). Jeśli nie, złe jest samo ciśnienie („AWARIA”).

Po 1000 prób na zdarzenie (`edge-ai/evaluate_oxygen.py`, pełna tabela: [`oxygen.md`](../edge-ai/reports/oxygen.md)). Zwykły próg to alarm ±20% (320–480 kPa), jak w panelu alarmowym gazów:

| Zdarzenie | Strażnik zareagował dobrze | Zwykły próg zareagował | Średni czas |
|---|---:|---:|---:|
| Samo otwarcie drzwi | 100% (milczy) | – | – |
| Sam większy pobór tlenu | 99,7% (milczy) | – | – |
| **Drzwi, a potem taki sam spadek ciśnienia** | **99,7%** (możliwy atak) | **0%** | 8 s |
| Spadek ciśnienia, a w jego trakcie drzwi | 99,6% (możliwy atak) | 0% | 2 s |
| Nieszczelność przy zamkniętych drzwiach | 100% (awaria) | 75,4% | 15 s |
| Nieszczelność i otwarte drzwi | 100% (oba alarmy) | 78,7% | 14 s |

W 100 symulowanych dobach zwykłego życia szpitala (założyliśmy 2 wejścia i 6 okresów większego poboru na dobę) były 3 zbędne alarmy, w tym 2 przypadkowe zbiegi obu zdarzeń.

**Test na żywo (27.12.2026, Docker, mTLS)**, przyciski z sekcji 3 panelu symulatora:

| Zdarzenie | Monit Strażnika (panel i Grafana) | Po jakim czasie |
|---|---|---:|
| Większy pobór tlenu: 400 → 377 kPa | Praca normalna | – |
| Nieszczelność instalacji | AWARIA: nietypowe ciśnienie tlenu (GAZ-05), jeszcze przy 366 kPa | 10 s |
| Ktoś wchodzi do serwerowni | Praca normalna | – |
| **Drzwi serwerowni, a po 10 s ten sam spadek co przy poborze** | MOŻLIWY ATAK: drzwi serwerowni i spadek ciśnienia tlenu, przy 389 kPa | 12 s od otwarcia drzwi |
| Brama sali podaje fałszywe ciśnienie tlenu | wiadomość odrzuca broker (ACL), do Strażnika nie dociera | – |
| Stara wiadomość wysłana certyfikatem `kd-srv-01` albo `esp-gaz-p-03` | MOŻLIWY ATAK: powtórzony albo stary numer `seq` | od razu |
| Zatrzymanie symulatora | BRAK DANYCH o ciśnieniu tlenu | 10 s |

![Grafana: ten sam spadek ciśnienia bez alarmu (11:39) i z alarmem przy otwartych drzwiach (11:41)](../edge-ai/reports/grafana-tlen.jpg)

Na wykresie widać sedno: spadek o 11:39 nie dał alarmu, a taki sam o 11:41, przy otwartych drzwiach (pomarańczowe tło), już tak. Oba są daleko od zwykłego progu 320 kPa. Zapis testu: [`test-na-zywo-tlen.log`](../edge-ai/reports/test-na-zywo-tlen.log).

## 6. Kwantyzacja i uruchomienie w laboratorium

Wszystkie modele działają w INT8: wejścia, centroidy, wagi i wyjścia neuronów mają po 1 bajcie, a sumy są liczone w INT32.

| Model | Wagi float32 | Wagi INT8 | Wynik float32 → INT8 |
|---|---:|---:|---:|
| K-means | 96 B | 24 B | Detection Rate 74,5% → 74,4% |
| Sieć korelacji | 656 B | 272 B | Detection Rate 44,8% → 43,9% |
| Sieć zdarzeń | 35 884 B | 9484 B | poprawny komplet nazw 93,8% → 93,6% |
| Drzwi i tlen (K-means) | 48 B | 12 B | Detection Rate 99,91% → 99,85% |

Sieć korelacji ma niski Detection Rate, bo w teście dużo jest awarii, przy których czujniki mówią prawdę. Ma wtedy milczeć, a awarię zgłasza K-means.

Modele działają w kontenerze `ai-guard` uruchamianym razem z resztą laboratorium (`docker compose up -d --build`). Inferencja to czysty Python bez bibliotek ML; kontener zajmuje 23–36 MB pamięci.

| Element | Rozwiązanie |
|---|---|
| Tożsamość | certyfikat klienta `ai-guard-01` (mTLS, port 8883), bez hasła |
| Wejście | `smartmed/hvk/+/+/tele/#` (cztery parametry z tym samym `seq` tworzą jedną próbkę), `smartmed/gaz/+/+/tele/#`, `smartmed/kd/+/+/evt/#` |
| Wyjście | `smartmed/mon/serwerownia-ot/ai-guard-01/`: `ai/anomaly_score`, `evt/alarm`, `state` |
| Uprawnienia | ACL wg [docs/02 § 6](../docs/02-przeplywy-danych-dfd.md); brak prawa do poleceń `cmd` |
| Lokalny alarm | panel <http://localhost:8001> i log kontenera; działają także bez brokera |
| Grafana | te same komunikaty na górze dashboardu (sekcja 7) |

`anomaly_score` to wyższy z dwóch wyników podzielonych przez próg, więc wartość powyżej 1 oznacza anomalię. Nagła, wyraźna zmiana włącza alarm od razu. Powolną Strażnik musi rozpoznać w 5 próbkach z rzędu (10 s), bo na początku wszystkie powolne awarie wyglądają podobnie. Alarm o ataku kończy się po 3 normalnych próbkach, a o awarii po 30 (1 min), bo sala wraca do normy powoli.

W `edge-ai/firmware/` jest też K-means dla ESP32 (C++ i szkic Arduino). To dodatek: arytmetykę sprawdza test na komputerze, szkicu nie uruchomiono na płytce, a obu sieci w nim nie ma.

## 7. Wyniki ewaluacji

Wyniki pochodzą z powtarzalnego zbioru testowego z symulatora; nie są pomiarami z rzeczywistego szpitala ani testem na fizycznym ESP32.

### Co daje sieć korelacji

Odsetek wykrytych próbek anomalii:

| Zdarzenie | Sam K-means | Sama sieć | Razem |
|---|---:|---:|---:|
| Atak: Δp ok. 0 Pa | 100,0% | 100,0% | 100,0% |
| Atak: nawiew −1000 m³/h | 100,0% | 100,0% | 100,0% |
| Atak: wilgotność +15% | 100,0% | 100,0% | 100,0% |
| Atak: temperatura 1000°C albo 35°C | 100,0% | 100,0% | 100,0% |
| Atak: temperatura +1,2°C | 7,1% | 100,0% | 100,0% |
| Atak: nawiew spada o 8%, napastnik podaje stare Δp | 0,3% | 83,0% | 83,0% |
| Awaria wentylatora | 100,0% | 5,1% | 100,0% |
| Zatkany filtr HEPA | 73,0% | 0,0% | 73,0% |
| Awaria chłodnicy | 74,5% | 96,2% | 96,2% |
| Awaria nagrzewnicy | 77,4% | 2,2% | 77,5% |
| Otwarte okno | 100,0% | 100,0% | 100,0% |
| **Wszystkie anomalie** | 74,4% | 43,9% | 87,8% |
| False Positive Rate | 0,00% | 0,02% | 0,02% |
| Fałszywe alarmy na dobę | 0,4 | 1,8 | 2,2 |

- **Wentylator, filtr i nagrzewnica:** sieć prawie milczy i tak ma być. Czujniki zmieniły się razem, więc mówią prawdę; awarię zgłasza K-means.
- **Filtr, chłodnica i nagrzewnica** psują salę powoli. Pierwsze próbki awarii są jeszcze w normie, dlatego wynik jest niższy niż 100%. Każda z tych awarii została wykryta.
- **Temperatura +1,2°C i stare Δp:** K-means zauważa najwyżej sam moment skoku, potem uznaje wartości za normalne. Fałsz zdradza dopiero zależność między czujnikami.
- **Fałszywe alarmy:** 2,2 na dobę to wynik samych modeli. Cały Strażnik, który czeka na potwierdzenie powolnych zmian, nie miał ani jednego przez 5 symulowanych dób.

### Metryki wykrywania (K-means i sieć korelacji razem)

| Metryka | Wynik |
|---|---:|
| Accuracy | 94,02% |
| Detection Rate (sample-level) | 87,76% |
| False Positive Rate | 0,02% |
| False Positive Rate na zbiorze walidacyjnym | 0,00% |
| Fałszywe alarmy przy normalnej pracy | 2,2 na dobę |
| Precision | 99,97% |
| F1-score | 93,47% |
| Detection Rate (episode-level) | 100,00% |
| Średnia latencja wykrycia (wykryte epizody) | 7,55 s |

Macierz pomyłek: TP = 3765, TN = 4499, FP = 1, FN = 525.

![Wyniki modeli w scenariuszach testowych](../edge-ai/reports/anomaly_scores.png)

Latencję liczono od pierwszej próbki anomalii do pierwszego wykrycia. Ataki, wentylator i okno są wykrywane od razu, a średnią podnoszą powolne awarie: filtr (45 s), nagrzewnica (38 s) i chłodnica (7 s). Próbki są co 2 sekundy, więc w praktyce dochodzi do 2 s czekania na pomiar. Szczegóły: `edge-ai/reports/metrics.md` i `test_predictions.csv`.

### Test na żywo w laboratorium

Strażnika sprawdzono 13.12.2026 w Dockerze, z symulatorem wysyłającym pomiary co 2 sekundy przez mTLS. Kliknięto wszystkie przyciski z panelu.

| Zdarzenie | Monit Strażnika (panel i Grafana) | Po jakim czasie | Alarm trwał |
|---|---|---:|---:|
| Atak: Δp ≈ 0 Pa przez 10 s | ATAK: fałszywy odczyt Δp (HVK-01) | 1 s | 16 s |
| Atak: nawiew −1000 m³/h przez 20 s | ATAK: fałszywy odczyt nawiewu (HVK-03) | 2 s | 26 s |
| Atak: wilgotność +15% przez 20 s | ATAK: fałszywy odczyt wilgotności (HVK-02) | 2 s | 26 s |
| Atak: temperatura 1000°C przez 10 s | ATAK: fałszywy odczyt temperatury (HVK-02) i BŁĘDNY ODCZYT | 1 s | 16 s |
| Atak: temperatura 35°C przez 10 s | ATAK: fałszywy odczyt temperatury (HVK-02) | 2 s | 16 s |
| **Atak: temperatura +1,2°C przez 30 s** | ATAK: fałszywy odczyt temperatury (HVK-02) | 2 s | 36 s |
| Awaria wentylatora | AWARIA: wentylator nawiewu (HVK-04) | 4 s | 4 min |
| Otwarte okno | AWARIA: otwarte okno albo rozszczelnienie sali | 4 s | 13 min |
| Awaria chłodnicy | AWARIA: chłodnica (sala się grzeje i wilgotnieje) | 37 s | 11 min |
| Zatkany filtr HEPA | AWARIA: zatkany filtr HEPA nawiewu | 58 s | 3 min |
| Awaria nagrzewnicy | AWARIA: nagrzewnica (sala się wychładza) | 63 s | 4 min |
| Tryb dyżurny / septyczny | TRYB: dyżur / TRYB: septyczny | 13 s / 4 s | do powrotu trybu „operacja” |
| **Awaria wentylatora, a po 20 s fałszywa wilgotność** | oba alarmy naraz | 2 s | wentylator do końca awarii |
| Wstrzyknięta jedna temperatura 35°C albo 21,5°C z kolejnym `seq` | ATAK: fałszywy odczyt temperatury i MOŻLIWY ATAK: powtórzony `seq` | do 6 s | 8 s |
| Wstrzyknięty pomiar ze starym `seq` | MOŻLIWY ATAK: powtórzony albo stary numer `seq` | od razu | 8 s |
| Zatrzymanie symulatora albo brokera | BRAK DANYCH z bramy; panel działa dalej | 10 s | do 7 s po powrocie |
| Atak po włączeniu mTLS i ACL (`hvk01-post.sh`) | wiadomość odrzuca broker, do Strażnika nie dociera | – | – |

Każdy przycisk dostał od razu właściwą nazwę, a podczas całego testu (1,5 godziny) nie było fałszywego alarmu. Awarie trwają długo, bo sala wraca do normy z bezwładnością. Zapis testu: [`edge-ai/reports/test-na-zywo.log`](../edge-ai/reports/test-na-zywo.log).

Test wykrył też jeden błąd: gdy w ciągu minuty po jednym ataku przyszedł drugi, trwający jedną próbkę, sieć zdarzeń nie miała pewności i był tylko alarm o `seq`. Strażnik ma teraz regułę, że wyraźna niezgodność czujników zawsze kończy się alarmem. Ostatnie trzy wstrzyknięcia w logu są już po poprawce.

![Panel Strażnika AI: 21,28°C wygląda normalnie, ale z pozostałych czujników wychodzi 20,1°C](../edge-ai/reports/panel-alarm.jpg)

Na zrzucie widać, po co jest sieć korelacji: temperatura 21,28°C mieści się w normie i K-means jej nie zgłasza (0,43), a sieć tak (2,21).

### Monity w Grafanie

Na górze dashboardu jest to samo, co w panelu Strażnika: co się dzieje w sali i co zrobić. Kolor kafelka mówi, jakie to zdarzenie: fioletowy – atak, czerwony – awaria, niebieski – zmiana trybu, zielony – praca normalna. Czas ataków i awarii jest zaznaczony na wykresach, a historia alarmów z poradami jest w tabeli na dole.

![Grafana: monit o awarii wentylatora, wcześniejsze ataki zaznaczone na fioletowo](../edge-ai/reports/grafana-monit.jpg)

## 8. Kontrola integralności i ograniczenia

Sam model ML nie jest wiarygodnym mechanizmem uwierzytelniania danych. Kto poda wartości pasujące do siebie nawzajem, oszuka modele. Dlatego Strażnik osobno sprawdza numery `seq`: powtórzony lub cofnięty numer od razu wywołuje alarm, a taka wiadomość nie trafia do modelu. O tym, kto w ogóle może publikować w gałęzi bramy, decydują certyfikat mTLS i ACL. Zapisane logi z etapu 4 analizuje moduł `integrity_guard.py`.

### Czy Strażnik dobrze nazywa zdarzenie?

Sprawdzono po 500 prób na zdarzenie, od kliknięcia przycisku do powrotu sali do normy (`edge-ai/evaluate_diagnosis.py`, pełna tabela: [`diagnosis.md`](../edge-ai/reports/diagnosis.md)):

| Zdarzenie | Pierwszy alarm ma dobrą nazwę | Średni czas do alarmu |
|---|---:|---:|
| 6 ataków z panelu (Δp, nawiew, wilgotność, trzy razy temperatura) | 100% | od razu |
| Awaria wentylatora | 100% | od razu |
| Otwarte okno | 100% | 2 s |
| Awaria chłodnicy | 97,8% | 21 s |
| Awaria nagrzewnicy | 100% | 48 s |
| Zatkany filtr HEPA | 100% | 54 s |
| Tryb dyżurny / septyczny | 99,8% / 99,0% | 6 s / 3 s |
| Inne fałszywe wartości, których nie ma w panelu (9 rodzajów) | 97,6–100% | do 5 s |
| Awaria wentylatora ukryta fałszywym Δp = 15 Pa | 73,0% | 5 s |
| Awaria wentylatora ukryta fałszywym nawiewem 2400 m³/h | 10,6% | 8 s |
| Otwarte okno ukryte fałszywym Δp = 15 Pa | 79,6% | 26 s |

Żadna awaria ani atak z panelu nie zostały pominięte. Przy awariach ukrytych atakiem pierwsza nazwa bywa błędna, ale właściwa pojawia się później w ponad 99% prób. Przez 5 symulowanych dób normalnej pracy nie było żadnego fałszywego alarmu.

Atak i zepsuty czujnik wyglądają w danych tak samo. Dlatego przy każdym ataku Strażnik radzi najpierw sprawdzić czujnik i logi brokera. Pomaga też numer `seq`: jeśli razem z alarmem pojawia się powtórzony numer, ktoś nadaje obok bramy.

Ograniczenia:

- **Dane z symulatora.** Sieci nauczyły się fizyki i awarii, które sami zapisaliśmy w symulatorze, i na nim były sprawdzane. W prawdziwej sali zależności są słabsze i trzeba by je nauczyć na prawdziwych pomiarach.
- **Spójne kłamstwo.** Kto poda cztery pasujące do siebie wartości z kolejnymi numerami `seq` (np. z przejętej bramy), nie zostanie wykryty.
- **Komplet pomiarów.** Model ocenia salę dopiero, gdy ma wszystkie cztery parametry. W teście HVK-01 z etapu 4 sala OR3 wysyła samo Δp, więc spadek do 2 Pa nie daje alarmu Strażnika.
- **Otwarte drzwi sali.** Przy prawdziwych otwartych drzwiach też spada tylko Δp, tak jak przy ataku „Δp ≈ 0 Pa”. Strażnik pisze wtedy „ATAK” i prosi, żeby najpierw sprawdzić drzwi. Pewność dałby dopiero czujnik ich otwarcia.
- **Awaria ukryta atakiem.** Gdy napastnik zasłania awarię spokojną wartością, pierwsza nazwa alarmu bywa błędna, ale awaria i tak zostaje zgłoszona.
- **Tryby sali.** W trybie dyżurnym i septycznym alarm „TRYB” trwa cały czas. Awarii w tych trybach Strażnik nie był uczony.
- **Drzwi serwerowni i tlen.** Planowy serwis, w trakcie którego akurat wzrośnie pobór tlenu, też da alarm. Z samych danych nie da się odróżnić przypadku od ataku, więc ktoś musi to sprawdzić.
- **Cisza z kontroli dostępu.** Drzwi wysyłają wiadomość tylko przy zmianie, więc Strażnik nie zauważy, że `kd-srv-01` przestał działać, a po własnym restarcie pozna stan drzwi dopiero przy najbliższej zmianie. Docelowo kontaktron ma być też podłączony do Strażnika przewodem (F-12 w docs/02).

## 9. Znaczenie pracy offline

Strażnik nie korzysta z Internetu: model jest wbudowany w obraz kontenera, a inferencja odbywa się lokalnie. Gdy zniknie broker, po 10 sekundach włącza się alarm „BRAK DANYCH”, a panel działa dalej. Po powrocie brokera Strażnik sam wznawia połączenie. Historia 50 ostatnich zdarzeń jest w pamięci i znika po restarcie; log kontenera zostaje do jego usunięcia.

Zgodnie z zasadą safety-first model nie może wyłączać wentylatorów, zmieniać nastaw ani zastępować niezależnych i certyfikowanych alarmów instalacji gazów medycznych. Utrata sieci nie może zatrzymać lokalnych funkcji regulacyjnych i alarmowych.

## 10. Odtworzenie eksperymentu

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
python run_pipeline.py           # dane, trening czterech modeli, metryki (ok. 3 min)
python evaluate_diagnosis.py     # czy przyczyna alarmu jest dobrze nazywana (ok. 5 min)
python evaluate_oxygen.py        # drzwi serwerowni i tlen (poniżej minuty)
python -m unittest discover -s tests -v
```

Wyniki są powtarzalne: ziarna generatora są zapisane w `dataset.py`, `model.py` i `oxygen.py`.

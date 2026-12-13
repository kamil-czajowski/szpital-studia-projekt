# Wyniki ewaluacji modeli Edge AI

> Wyniki uzyskano na danych z symulatora Smart-Med. Nie są to pomiary z fizycznego ESP32 ani z rzeczywistego szpitala.

## Podział danych

- Trening, zwykłe nastawy (tylko normalna praca): **3600** próbek.
- Trening sieci korelacji, różne nastawy temperatury i nawiewu (tylko normalna praca): **7200** próbek.
- Trening sieci zdarzeń: **1614060** próbek z 16000 symulowanych sal z atakami, awariami i zmianami trybu (w pamięci, bez zapisu do CSV).
- Walidacja (tylko normalna praca): **900** próbek.
- Kalibracja progów (osobny, ciągły przebieg normalnej pracy): **200000** próbek.
- Test: **8790** próbek, w tym 4500 normalnych i 4290 anomalnych.

## Co daje sieć korelacji

Odsetek wykrytych próbek anomalii (Detection Rate):

| Zdarzenie | Sam K-means | Sama sieć korelacji | Razem |
|---|---:|---:|---:|
| Atak: Δp ok. 0 Pa | 100.0% | 100.0% | 100.0% |
| Atak: nawiew −1000 m³/h | 100.0% | 100.0% | 100.0% |
| Atak: wilgotność +15% | 100.0% | 100.0% | 100.0% |
| Atak: temperatura 1000°C | 100.0% | 100.0% | 100.0% |
| Atak: temperatura 35°C | 100.0% | 100.0% | 100.0% |
| Atak: temperatura +1,2°C | 7.1% | 100.0% | 100.0% |
| Awaria wentylatora | 100.0% | 5.1% | 100.0% |
| Zatkany filtr HEPA | 73.0% | 0.0% | 73.0% |
| Awaria chłodnicy | 74.5% | 96.2% | 96.2% |
| Awaria nagrzewnicy | 77.4% | 2.2% | 77.5% |
| Otwarte okno | 100.0% | 100.0% | 100.0% |
| Atak: nawiew spada o 8%, napastnik podaje stare Δp | 0.3% | 83.0% | 83.0% |
| **Wszystkie anomalie** | 74.4% | 43.9% | 87.8% |
| False Positive Rate | 0.00% | 0.02% | 0.02% |
| Fałszywe alarmy na dobę | 0.4 | 1.8 | 2.2 |

Przy awarii wentylatora, filtra i nagrzewnicy sieć korelacji prawie milczy i tak ma być: czujniki zmieniły się razem, więc mówią prawdę.
Filtr, chłodnica i nagrzewnica psują salę powoli, więc pierwsze próbki awarii są jeszcze w normie i obniżają wynik.

## Wykrywanie: K-means i sieć korelacji razem

| Metryka | Wynik |
|---|---:|
| Accuracy | 94.02% |
| Detection Rate (sample-level) | 87.76% |
| False Positive Rate | 0.02% |
| False Positive Rate na zbiorze walidacyjnym | 0.00% |
| Fałszywe alarmy przy normalnej pracy | 2.2 na dobę |
| Precision | 99.97% |
| F1-score | 93.47% |
| Detection Rate (episode-level) | 100.00% |
| Średnia latencja wykrycia (wykryte epizody) | 7.55 s |

Macierz pomyłek: TP = 3765, TN = 4499, FP = 1, FN = 525.

| Zdarzenie | Epizody wykryte | Średnia latencja |
|---|---:|---:|
| Atak: Δp ok. 0 Pa | 10/10 | 0.0 s |
| Atak: nawiew −1000 m³/h | 10/10 | 0.0 s |
| Atak: wilgotność +15% | 10/10 | 0.0 s |
| Atak: temperatura 1000°C | 10/10 | 0.0 s |
| Atak: temperatura 35°C | 10/10 | 0.0 s |
| Atak: temperatura +1,2°C | 10/10 | 0.0 s |
| Awaria wentylatora | 10/10 | 0.0 s |
| Zatkany filtr HEPA | 10/10 | 45.2 s |
| Awaria chłodnicy | 10/10 | 6.8 s |
| Awaria nagrzewnicy | 10/10 | 37.8 s |
| Otwarte okno | 10/10 | 0.0 s |
| Atak: nawiew spada o 8%, napastnik podaje stare Δp | 10/10 | 0.8 s |

## Czy sieć zdarzeń dobrze nazywa anomalie

100006 anomalnych próbek z 1000 innych symulowanych sal, w tym nakładające się ataki i awarie. Komplet nazw jest poprawny w **93.6%** próbek.

| Zdarzenie | Rozpoznane (recall) | Trafne (precision) |
|---|---:|---:|
| Fałszywe Δp | 86.0% | 88.8% |
| Fałszywa temperatura | 88.5% | 89.5% |
| Fałszywa wilgotność | 90.2% | 86.6% |
| Fałszywy nawiew | 92.6% | 90.7% |
| Awaria wentylatora | 94.7% | 98.9% |
| Zatkany filtr HEPA | 93.4% | 95.8% |
| Awaria chłodnicy | 97.8% | 98.7% |
| Awaria nagrzewnicy | 97.2% | 97.7% |
| Otwarte okno | 96.8% | 97.3% |
| Tryb dyżurny | 98.2% | 98.5% |
| Tryb septyczny | 97.8% | 98.0% |

To wynik pojedynczych próbek. Strażnik zgłasza alarm dopiero po potwierdzeniu, więc myli się rzadziej: zob. `diagnosis.md`.

## Czego nauczyła się sieć korelacji

O ile zmienia się przewidywanie czujnika w wierszu, gdy czujnik w kolumnie zmieni się o swój typowy rozrzut:

| Przewiduje | z Δp | z temperatury | z wilgotności | z nawiewu |
|---|---:|---:|---:|---:|
| Δp | – | +0.04 | -0.01 | +0.97 |
| Temperatura | -0.02 | – | -1.03 | +0.04 |
| Wilgotność | +0.03 | -1.00 | – | -0.06 |
| Nawiew | +1.05 | -0.04 | -0.04 | – |

## Kwantyzacja: float32 i INT8

| Model | Format | Wagi | Detection Rate | False Positive Rate |
|---|---|---:|---:|---:|
| K-means | float32 | 96 B | 74.48% | 0.00% |
| K-means | INT8 | 24 B | 74.43% | 0.00% |
| Sieć korelacji | float32 | 656 B | 44.80% | 0.00% |
| Sieć korelacji | INT8 | 272 B | 43.94% | 0.02% |

| Model | Format | Wagi | Poprawny komplet nazw |
|---|---|---:|---:|
| Sieć zdarzeń | float32 | 35884 B | 93.79% |
| Sieć zdarzeń | INT8 | 9484 B | 93.58% |

W wagach INT8 sieci liczone są też przesunięcia (bias) w INT32.

## Interpretacja

- Detection Rate to odsetek próbek anomalii, które model uznał za anomalię; False Positive Rate to odsetek normalnych próbek uznanych za anomalię.
- Fałszywe alarmy na dobę policzono na 5 symulowanych dobach normalnej pracy; alarm kończy się po 3 normalnych próbkach z rzędu, tak jak w kontenerze ai-guard.
- Latencja jest liczona od pierwszej próbki anomalii do pierwszego wykrycia; próbki są co 2 sekundy.
- To deterministyczny eksperyment na symulatorze. Przed zastosowaniem w obiekcie trzeba zebrać dane z prawdziwych urządzeń i nauczyć modele od nowa.

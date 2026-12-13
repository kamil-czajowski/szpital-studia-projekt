# Wyniki ewaluacji modeli Edge AI

> Wyniki uzyskano na danych z symulatora Smart-Med. Nie są to pomiary z fizycznego ESP32 ani z rzeczywistego szpitala.

## Podział danych

- Trening, zwykłe nastawy (tylko normalna praca): **3600** próbek.
- Trening sieci korelacji, różne nastawy temperatury i nawiewu (tylko normalna praca): **7200** próbek.
- Walidacja (tylko normalna praca): **900** próbek.
- Kalibracja progów (osobny, ciągły przebieg normalnej pracy): **200000** próbek.
- Test: **5100** próbek, w tym 3000 normalnych i 2100 anomalnych.

## Co daje sieć korelacji

Odsetek wykrytych próbek anomalii (Detection Rate):

| Zdarzenie | Sam K-means | Sama sieć korelacji | Razem |
|---|---:|---:|---:|
| Otwarte drzwi | 100.0% | 100.0% | 100.0% |
| Awaria wentylatora | 100.0% | 0.0% | 100.0% |
| Awaria nawilżacza | 100.0% | 100.0% | 100.0% |
| Fałszywe Δp = 2 Pa (atak z etapu 4) | 100.0% | 100.0% | 100.0% |
| Czujnik temperatury pokazuje 35°C | 100.0% | 100.0% | 100.0% |
| Czujnik temperatury zawyża o 1,2°C | 4.3% | 100.0% | 100.0% |
| Nawiew spada o 8%, napastnik podaje stare Δp | 0.7% | 88.0% | 88.0% |
| **Wszystkie anomalie** | 72.1% | 84.0% | 98.3% |
| False Positive Rate | 0.00% | 0.03% | 0.03% |
| Fałszywe alarmy na dobę | 0.4 | 1.8 | 2.2 |

Przy awarii wentylatora sieć milczy i tak ma być: czujniki zmieniły się razem, więc mówią prawdę.

## Metryki obu modeli razem

| Metryka | Wynik |
|---|---:|
| Accuracy | 99.27% |
| Detection Rate (sample-level) | 98.29% |
| False Positive Rate | 0.03% |
| False Positive Rate na zbiorze walidacyjnym | 0.00% |
| Fałszywe alarmy przy normalnej pracy | 2.2 na dobę |
| Precision | 99.95% |
| F1-score | 99.11% |
| Detection Rate (episode-level) | 100.00% |
| Średnia latencja wykrycia (wykryte epizody) | 0.03 s |

Macierz pomyłek: TP = 2064, TN = 2999, FP = 1, FN = 36.

| Zdarzenie | Epizody wykryte | Średnia latencja |
|---|---:|---:|
| Otwarte drzwi | 10/10 | 0.0 s |
| Awaria wentylatora | 10/10 | 0.0 s |
| Awaria nawilżacza | 10/10 | 0.0 s |
| Fałszywe Δp = 2 Pa (atak z etapu 4) | 10/10 | 0.0 s |
| Czujnik temperatury pokazuje 35°C | 10/10 | 0.0 s |
| Czujnik temperatury zawyża o 1,2°C | 10/10 | 0.0 s |
| Nawiew spada o 8%, napastnik podaje stare Δp | 10/10 | 0.2 s |

## Czego nauczyła się sieć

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
| K-means | float32 | 96 B | 72.19% | 0.00% |
| K-means | INT8 | 24 B | 72.14% | 0.00% |
| Sieć korelacji | float32 | 656 B | 84.10% | 0.00% |
| Sieć korelacji | INT8 | 272 B | 84.00% | 0.03% |

W wagach INT8 sieci liczone są też przesunięcia (bias) w INT32.

## Interpretacja

- Detection Rate to odsetek próbek anomalii, które model uznał za anomalię; False Positive Rate to odsetek normalnych próbek uznanych za anomalię.
- Fałszywe alarmy na dobę policzono na 5 symulowanych dobach normalnej pracy; alarm kończy się po 3 normalnych próbkach z rzędu, tak jak w kontenerze ai-guard.
- Latencja jest liczona od pierwszej próbki anomalii do pierwszego wykrycia; próbki są co 2 sekundy.
- To deterministyczny eksperyment na symulatorze. Przed zastosowaniem w obiekcie trzeba zebrać dane z prawdziwych urządzeń i nauczyć modele od nowa.

# Wyniki ewaluacji modelu Edge AI

> Wyniki uzyskano na zbiorze wygenerowanym przez symulator Smart-Med. Nie są to pomiary z fizycznego ESP32 ani z rzeczywistego szpitala.

## Podział danych

- Trening (wyłącznie normalna praca): **3600** próbek.
- Walidacja (wyłącznie normalna praca): **900** próbek.
- Kalibracja progu (osobny, ciągły przebieg normalnej pracy): **50000** próbek.
- Test: **3900** próbek, w tym 2658 normalnych i 1242 anomalnych.

## Metryki

| Metryka | Wynik |
|---|---:|
| Accuracy | 99.79% |
| Detection Rate (sample-level) | 99.92% |
| False Positive Rate | 0.26% |
| False Positive Rate na zbiorze walidacyjnym | 0.00% |
| Fałszywe alarmy przy normalnej pracy | 4.8 na dobę |
| Precision | 99.44% |
| F1-score | 99.68% |
| Detection Rate (episode-level) | 100.00% |
| Średnia latencja wykrycia (wykryte epizody) | 0.0 s |

### Macierz pomyłek

- TP: 1241; TN: 2651; FP: 7; FN: 1.

### Wyniki według scenariusza

| Scenariusz | Epizody wykryte | Detection Rate | Średnia latencja |
|---|---:|---:|---:|
| door_open | 5/5 | 100.00% | 0.00 s |
| fan_failure | 5/5 | 100.00% | 0.00 s |
| humidifier_failure | 5/5 | 100.00% | 0.00 s |
| spoofed_pressure | 5/5 | 100.00% | 0.00 s |

## Interpretacja

- Detection Rate określa odsetek oznaczonych próbek anomalii, które model zaklasyfikował jako anomalię.
- False Positive Rate określa odsetek normalnych próbek błędnie oznaczonych jako anomalia.
- Fałszywe alarmy na dobę policzono na 5 symulowanych dobach normalnej pracy; alarm kończy się po 3 normalnych próbkach z rzędu, tak jak w kontenerze ai-guard.
- Latencja jest liczona od pierwszej próbki scenariusza anomalii do pierwszego alarmu; próbki są generowane co 2 sekundy.
- Wartości są wynikiem deterministycznego eksperymentu symulacyjnego. Przed zastosowaniem w obiekcie trzeba zebrać dane z urządzeń, sprawdzić progi i przeprowadzić testy na docelowym ESP32.

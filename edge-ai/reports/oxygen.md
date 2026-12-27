# Drzwi serwerowni i ciśnienie tlenu: czy Strażnik reaguje tylko na połączenie?

Po 1000 prób na zdarzenie, na symulatorze z labu. Plik tworzy `evaluate_oxygen.py`.

Zwykły próg to alarm ±20% ciśnienia nominalnego (320–480 kPa), jak w panelu alarmowym gazów.

| Zdarzenie | Oczekiwany alarm | Strażnik zareagował dobrze | Zbędny alarm | Zwykły próg zareagował | Średni czas |
|---|---|---:|---:|---:|---:|
| Samo otwarcie drzwi | brak | 100.0% | 0.0% | 0.0% | – |
| Sam większy pobór tlenu | brak | 99.7% | 0.3% | 0.0% | – |
| Pobór tlenu 5 min po zamknięciu drzwi | brak | 99.6% | 0.4% | 0.0% | – |
| Drzwi, a potem taki sam spadek ciśnienia | możliwy atak | 99.7% | 0.3% | 0.0% | 8 s |
| Spadek ciśnienia, a w jego trakcie drzwi | możliwy atak | 99.6% | 0.4% | 0.0% | 2 s |
| Nieszczelność przy zamkniętych drzwiach | awaria | 100.0% | 0.0% | 75.4% | 15 s |
| Nieszczelność i otwarte drzwi | awaria i możliwy atak | 100.0% | 0.0% | 78.7% | 14 s |

Czas liczony jest od chwili, w której zaczęło się drugie ze zdarzeń (przy samej nieszczelności: od jej początku).

## Normalne życie szpitala

100 symulowanych dób, średnio 2 wejścia do serwerowni i 6 okresów większego poboru tlenu na dobę, niezależnie od siebie (to nasze założenie). Alarmy: 3, czyli 0.03 na dobę; z tego 2 „drzwi i spadek ciśnienia” oraz 1 „nietypowe ciśnienie”.

Alarmy „drzwi i spadek ciśnienia” to przypadkowe zbiegi obu zdarzeń. Model ma je zgłaszać: z samych danych nie wynika, czy to przypadek, więc ktoś powinien to sprawdzić.

## Wynik modelu (powyżej 1 = alarm)

| Ciśnienie | Drzwi zamknięte | Drzwi otwarte |
|---:|---:|---:|
| 400 kPa | 0.00 | 0.00 |
| 395 kPa | 0.44 | 0.75 |
| 392 kPa | 0.07 | 1.78 |
| 390 kPa | 0.02 | 3.00 |
| 385 kPa | 0.00 | 6.08 |
| 378 kPa | 0.02 | 6.10 |
| 370 kPa | 2.35 | 8.44 |
| 350 kPa | 24.34 | 30.42 |
| 320 kPa | 28.44 | 34.53 |

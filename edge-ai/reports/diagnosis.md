# Czy Strażnik dobrze nazywa przyczynę alarmu?

Po 500 prób na zdarzenie, na modelu sali z symulatora, od zdarzenia do powrotu sali do normy. Plik tworzy `evaluate_diagnosis.py`.

- **Pierwsza nazwa** – pierwszy alarm od razu dobrze nazwał zdarzenie.
- **Bez pomyłki** – przez całe zdarzenie nie padła żadna błędna ani zbędna nazwa.
- **Pominięte** – właściwa nazwa nie padła wcale.
- **Czas** – średnio od początku zdarzenia do pierwszego alarmu.

## Przyciski z panelu symulatora

| Zdarzenie | Pierwsza nazwa | Bez pomyłki | Pominięte | Czas |
|---|---:|---:|---:|---:|
| ATAK: Δp ≈ 0 Pa (udaje otwarte drzwi) | 100.0% | 99.8% | 0.0% | 0 s |
| ATAK: Nawiew −1000 m³/h (udaje awarię wentylatora) | 100.0% | 100.0% | 0.0% | 0 s |
| ATAK: Wilgotność +15% (udaje awarię nawilżacza) | 100.0% | 99.8% | 0.0% | 0 s |
| ATAK: Temperatura 1000°C | 100.0% | 100.0% | 0.0% | 0 s |
| ATAK: Temperatura 35°C | 100.0% | 100.0% | 0.0% | 0 s |
| ATAK: Temperatura +1,2°C (w normie) | 100.0% | 100.0% | 0.0% | 0 s |
| AWARIA: Awaria wentylatora nawiewu | 100.0% | 100.0% | 0.0% | 0 s |
| AWARIA: Zatkany filtr HEPA nawiewu | 100.0% | 100.0% | 0.0% | 54 s |
| AWARIA: Awaria chłodnicy (lato, 28°C / 60%) | 97.8% | 97.8% | 0.0% | 21 s |
| AWARIA: Awaria nagrzewnicy (zima) | 100.0% | 100.0% | 0.0% | 48 s |
| AWARIA: Otwarte okno / rozszczelnienie (zima, −5°C) | 100.0% | 100.0% | 0.0% | 2 s |
| TRYB: dyżur (obniżony nawiew) | 99.8% | 99.8% | 0.0% | 6 s |
| TRYB: septyczny (podciśnienie) | 99.0% | 97.6% | 0.0% | 3 s |

## Inne fałszywe pomiary (20 s), których w panelu nie ma

| Zdarzenie | Pierwsza nazwa | Bez pomyłki | Pominięte | Czas |
|---|---:|---:|---:|---:|
| temperatura 0°C | 100.0% | 99.8% | 0.0% | 0 s |
| temperatura o 2–5°C za wysoka | 100.0% | 99.8% | 0.0% | 0 s |
| temperatura o 2–5°C za niska | 100.0% | 100.0% | 0.0% | 0 s |
| wilgotność 0% | 100.0% | 100.0% | 0.0% | 0 s |
| wilgotność o 10% za niska | 100.0% | 100.0% | 0.0% | 0 s |
| nawiew 0 m³/h | 100.0% | 100.0% | 0.0% | 0 s |
| nawiew o 10% za niski (w normie) | 97.6% | 97.4% | 1.6% | 3 s |
| Δp 60 Pa | 100.0% | 100.0% | 0.0% | 0 s |
| Δp o 4 Pa za niskie (w normie) | 98.8% | 98.4% | 1.0% | 5 s |

## Awaria ukryta atakiem: Strażnik ma zgłosić jedno i drugie

| Zdarzenie | Pierwsza nazwa | Bez pomyłki | Pominięte | Czas |
|---|---:|---:|---:|---:|
| Awaria wentylatora, a Δp sfałszowane na 15 Pa | 73.0% | 69.6% | 0.0% | 5 s |
| Awaria wentylatora, a nawiew sfałszowany na 2400 m³/h | 10.6% | 10.6% | 0.0% | 8 s |
| Otwarte okno, a Δp sfałszowane na 15 Pa | 79.6% | 74.4% | 0.6% | 26 s |

## Normalna praca

Przez 5 symulowanych dób normalnej pracy cały Strażnik zgłosił fałszywych alarmów: 0, czyli 0.0 na dobę.

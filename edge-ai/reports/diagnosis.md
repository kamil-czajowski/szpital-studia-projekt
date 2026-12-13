# Czy Strażnik dobrze nazywa przyczynę alarmu?

Po 1000 prób na scenariusz, na modelu sali z symulatora. Plik tworzy `evaluate_diagnosis.py`.

| Zdarzenie | Co to naprawdę jest | „Awaria w sali” | „Pomiary nie pasują do siebie” | Oba | Brak alarmu |
|---|---|---:|---:|---:|---:|
| otwarte drzwi | awaria w sali | 99.6% | 0.0% | 0.4% | 0.0% |
| awaria wentylatora | awaria w sali | 99.9% | 0.0% | 0.1% | 0.0% |
| awaria nawilżacza | awaria w sali | 99.9% | 0.0% | 0.1% | 0.0% |
| temperatura 1000°C | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| temperatura 35°C | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| temperatura o 2–5°C za wysoka | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| temperatura o 1,2°C za wysoka (w normie) | fałszywy pomiar | 0.0% | 99.8% | 0.2% | 0.0% |
| temperatura 0°C | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| wilgotność 0% | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| nawiew 0 m³/h | fałszywy pomiar | 0.0% | 99.9% | 0.1% | 0.0% |
| nawiew o 10% za niski (w normie) | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| Δp 60 Pa | fałszywy pomiar | 0.0% | 100.0% | 0.0% | 0.0% |
| Δp 0 Pa (wygląda jak otwarte drzwi) | fałszywy pomiar | 100.0% | 0.0% | 0.0% | 0.0% |
| wilgotność 65% (wygląda jak nawilżacz) | fałszywy pomiar | 100.0% | 0.0% | 0.0% | 0.0% |
| awaria wentylatora, a Δp sfałszowane na 15 Pa | awaria i fałszywy pomiar | 0.0% | 0.1% | 99.9% | 0.0% |

Normalna praca przez 5 symulowanych dób, fałszywe alarmy całego Strażnika: 1, czyli 0.2 na dobę.

# Smart-Med – cyberochrona infrastruktury krytycznej szpitala (IoT/OT)

Projekt laboratoryjny **Cyber-Ochrona IoT/OT**, scenariusz 5: duży szpital wojewódzki, który zintegrował system zarządzania budynkiem (BMS) z infrastrukturą medyczną – wentylacją sal operacyjnych, instalacją tlenu medycznego i zasilaniem gwarantowanym. Cel: zaprojektować i zabezpieczyć to środowisko zgodnie z IEC 62443 (najwyższy SL-T dla stref krytycznych, mTLS, ACL), a następnie dodać detekcję anomalii Edge AI na ESP32.

![Schemat sieci docelowej](diagramy/schemat-sieci.png)

## Status etapów

| Spotkanie | Etap | Zakres | Oddanie | Status |
|---|---|---|---|---|
| 1 | 1–2 | Inwentaryzacja, DFD, Purdue, strefy i kanały, SL-T | Tabela inwentaryzacji + graficzny schemat sieci | ✅ dokumentacja gotowa, do przeglądu zespołu |
| 2 | 3 | MQTT + TLS/mTLS, PKI, ACL | Dowód w Wiresharku + plik ACL | ⏳ |
| 3 | 4 | STRIDE, MITRE ATT&CK for ICS, kontrolowany atak | Macierz zagrożeń + logi incydentu | ⏳ |
| 4 | 5 | Edge AI (Edge Impulse, TinyML, ESP32) | Metryki DR/FPR/latencja + lokalny alarm | ⏳ |
| 5 | – | Obrona projektu | Prezentacja, ograniczenia rozwiązania | ⏳ |

Zadania do zrobienia są w **GitHub Issues**, pogrupowane w kamienie milowe odpowiadające spotkaniom.

## Dokumentacja (etapy 1–2)

| Dokument | Zawartość |
|---|---|
| [00 – Scenariusz i założenia](docs/00-scenariusz-i-zalozenia.md) | SUC, założenia o obiekcie, stan obecny, normy, zasady projektowe, słownik |
| [01 – Inwentaryzacja aktywów](docs/01-inwentaryzacja-aktywow.md) | **Tabela inwentaryzacji** (51 klas aktywów) z oceną C/I/A/S i krytycznością K1–K4 |
| [02 – Przepływy danych (DFD)](docs/02-przeplywy-danych-dfd.md) | DFD poziomu 0 i 1 z granicami zaufania, 26 przepływów, przestrzeń tematów MQTT, macierz uprawnień pod ACL |
| [03 – Model Purdue](docs/03-model-purdue.md) | Rozmieszczenie aktywów na poziomach 0–5 i odstępstwa |
| [04 – Strefy i kanały](docs/04-strefy-i-kanaly.md) | 12 stref, 13 kanałów, granice zaufania, przepływy zabronione |
| [05 – Analiza ryzyka i SL-T](docs/05-analiza-ryzyka-i-sl-t.md) | Rejestr 12 ryzyk, reguła wyznaczania SL-T, wektory FR1–FR7, luka SL-C → SL-T, ograniczenia |
| [06 – Schemat sieci](docs/06-schemat-sieci.md) | **Graficzny schemat sieci**, VLAN-y i adresacja, reguły zapór, utwardzenie, odwzorowanie w labie |
| [07 – Decyzje projektowe](docs/07-decyzje-projektowe.md) | 10 decyzji (ADR) z uzasadnieniem – ściąga na obronę |

**Oddanie spotkania 1:**

- tabela inwentaryzacji – [docs/01-inwentaryzacja-aktywow.md](docs/01-inwentaryzacja-aktywow.md) oraz [inwentaryzacja/aktywa.csv](inwentaryzacja/aktywa.csv) (do otwarcia w Excelu / Google Sheets),
- graficzny schemat sieci – [diagramy/schemat-sieci.png](diagramy/schemat-sieci.png) (+ [strefy i kanały](diagramy/strefy-i-kanaly.png), [Purdue](diagramy/model-purdue.png), [DFD](diagramy/dfd-poziom-1.png)).

## Najważniejsze decyzje w skrócie

- **SL-T 4** dla stref Z5 (HVAC sal operacyjnych i izolatek) i Z6 (tlen medyczny), SL-T 3 dla usług OT, zasilania, IDMZ i monitoringu, SL-T 2 dla HVAC ogólnego.
- **Brak połączeń przychodzących do stref krytycznych** – bramy same łączą się z brokerem MQTT (TCP 8883, mTLS).
- **Gazy medyczne i zasilanie tylko do odczytu** – sieć nie może zamknąć tlenu ani wyłączyć agregatu.
- **Lokalna autonomia** – pętle regulacji i certyfikowane alarmy działają bez sieci; MQTT i AI tylko nadzorują.
- **Podwójne zatwierdzanie** zmiany trybu sali (odwrócenie kierunku ciśnienia).
- **IDMZ z dwiema zaporami** – IT widzi tylko kopię telemetrii, serwis wchodzi przez bastion z MFA.

## Struktura repozytorium

```text
docs/              dokumentacja projektu (źródło diagramów Mermaid)
inwentaryzacja/    aktywa.csv – źródło prawdy dla tabeli inwentaryzacji
diagramy/          diagramy wyeksportowane do PNG/SVG (do raportu i prezentacji)
scripts/           generator tabel inwentaryzacji, eksport diagramów
```

## Jak pracować z repozytorium

Zmiana inwentaryzacji – edytuj CSV, potem odśwież tabele w dokumencie (skrypt sprawdza też regułę krytyczności):

```bash
python3 scripts/generuj_inwentaryzacje.py
```

Zmiana diagramu – edytuj blok `mermaid` w `docs/*.md` (GitHub renderuje go automatycznie), potem odśwież obrazy (wymaga Node.js):

```bash
python3 scripts/eksportuj_diagramy.py
```

## Zespół

| Osoba | Obszar odpowiedzialności |
|---|---|
| _do uzupełnienia_ | Architektura OT, inwentaryzacja, strefy i kanały |
| _do uzupełnienia_ | Komunikacja: MQTT, TLS/mTLS, PKI, ACL |
| _do uzupełnienia_ | Modelowanie zagrożeń, eksperyment, logi |
| _do uzupełnienia_ | Edge AI: dane, model, ESP32 |

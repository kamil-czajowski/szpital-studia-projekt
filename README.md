# Smart-Med – cyberochrona infrastruktury krytycznej szpitala (IoT/OT)

Projekt laboratoryjny **Cyber-Ochrona IoT/OT**, scenariusz 5: szpital wojewódzki, który zintegrował system zarządzania budynkiem (BMS) z wentylacją sal operacyjnych, instalacją tlenu medycznego i zasilaniem gwarantowanym. Cel: zaprojektować i zabezpieczyć to środowisko zgodnie z IEC 62443 (najwyższy SL-T dla stref krytycznych, mTLS, ACL), a następnie dodać detekcję anomalii Edge AI na ESP32.

![Mapa architektury: poziomy Purdue 0–3, strefy i kanały](diagramy/architektura-purdue.png)

## Sprawozdania

| Spotkanie | Zakres | Oddanie | Status |
|---|---|---|---|
| 1 | [Etap 0 – Inwentaryzacja i ryzyko](sprawozdania/etap-0-inwentaryzacja-i-ryzyko.md) · [Etap 1 – Model Purdue i architektura](sprawozdania/etap-1-architektura.md) | Tabela inwentaryzacji + schemat sieci | ✅ gotowe, do przeglądu zespołu |
| 2 | [MQTT: TLS/mTLS, PKI, ACL](Broker%20mqtt%20i%20symulator%20telemetrii/sprawozdanie-pkt3.md) | Dowód w Wiresharku + plik ACL · lab: [`Broker mqtt i symulator telemetrii/`](Broker%20mqtt%20i%20symulator%20telemetrii/README.md) | ✅ wspólny broker EMQX (ADR-12): mTLS na 8883 (CN = login), 1883 zamknięty, PKI Root CA + Issuing CA, ACL; sprawozdanie z dowodami z Wiresharka (1883 jawnie / 8883 mTLS) i logów ACL; test HVK-01 powtórzony na EMQX (`test-HVK01/post-mtls-acl-emqx/`) |
| 3 | STRIDE, MITRE ATT&CK for ICS, kontrolowany atak | [Raport Markdown](sprawozdania/etap-4-sprawozdanie-HVK-01-z-Wiresharkiem.md) · dowody: `test-HVK01/` | 🟡 oba warianty testu HVK-01 udokumentowane; zakres całego DFD do uzgodnienia |
| 4 | Edge AI (Edge Impulse, TinyML, ESP32) | [Raport](sprawozdania/etap-5-edge-ai.md) · [Kod, dane i instrukcja](edge-ai/README.md) | ✅ cztery modele INT8 działają w labie jako kontener `ai-guard` (mTLS, ACL, panel z alarmem, monity w Grafanie): K-means i sieć korelacji pilnują sali, sieć zdarzeń nazywa atak albo awarię, a czwarty model łączy otwarcie drzwi serwerowni ze spadkiem ciśnienia O₂ |
| 5 | Obrona projektu | Pokaz działającego laboratorium, ograniczenia rozwiązania | ⏳ |

Etap 0 i Etap 1 to nazwy z dashboardu prowadzącego. W GitHub Issues (kamienie milowe = spotkania) i w dokumentacji szczegółowej ten sam zakres to „etapy 1–2”; etapy 3, 4 i 5 odpowiadają spotkaniom 2, 3 i 4.

## Dokumentacja szczegółowa

Zaplecze sprawozdań – na obronę i kolejne spotkania:

| Dokument | Zawartość |
|---|---|
| [00 – Scenariusz i założenia](docs/00-scenariusz-i-zalozenia.md) | Zakres (SUC), założenia A-01…A-09, stan obecny S-01…S-07, normy, słownik |
| [01 – Inwentaryzacja aktywów](docs/01-inwentaryzacja-aktywow.md) | 54 klasy aktywów, ocena C/I/A/S, krytyczność K1–K4, MTD, adresy IP/MAC |
| [02 – Przepływy danych (DFD)](docs/02-przeplywy-danych-dfd.md) | DFD z granicami zaufania, tematy MQTT, macierz uprawnień pod ACL |
| [03 – Model Purdue](docs/03-model-purdue.md) | Rozmieszczenie aktywów na poziomach 0–3, odstępstwa |
| [04 – Strefy i kanały](docs/04-strefy-i-kanaly.md) | 12 stref, 14 kanałów, granice zaufania, przepływy zabronione |
| [05 – Analiza ryzyka i SL-T](docs/05-analiza-ryzyka-i-sl-t.md) | Rejestr 13 ryzyk (R-01–R-13), reguła SL-T, wektory FR1–FR7, luka SL-C → SL-T |
| [06 – Schemat sieci](docs/06-schemat-sieci.md) | VLAN-y, adresacja IP, reguły zapór, odwzorowanie w labie |
| [07 – Decyzje projektowe](docs/07-decyzje-projektowe.md) | 12 decyzji (ADR) z uzasadnieniem – ściąga na obronę |
| [Etap 5 – Edge AI](sprawozdania/etap-5-edge-ai.md) | Zbiór danych, cztery modele INT8, metryki, Strażnik AI w Dockerze i ograniczenia |

## Repozytorium

```text
sprawozdania/      krótkie sprawozdania do oddania
docs/              dokumentacja szczegółowa
inwentaryzacja/    aktywa.csv – źródło prawdy dla inwentaryzacji
diagramy/          PNG/SVG do raportów; źródła: diagramy/zrodla/*.mmd i bloki mermaid w docs/
scripts/           generator tabel inwentaryzacji, eksport diagramów
edge-ai/           Strażnik AI: kontener, trening modelu INT8, dane, testy i metryki
```

Po zmianie `inwentaryzacja/aktywa.csv` odśwież tabele w docs/01 (skrypt sprawdza też regułę krytyczności):

```bash
python3 scripts/generuj_inwentaryzacje.py
```

Po zmianie diagramu odśwież obrazy (wymaga Node.js; można podać nazwy, np. `architektura-purdue`):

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

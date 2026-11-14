# Etap 1 – Model Purdue i architektura

Projekt bezpiecznej architektury według IEC 62443-3-2: podział na strefy (zones) i kanały komunikacyjne (conduits) oraz docelowe poziomy bezpieczeństwa (SL-T). Punkt wyjścia: płaska sieć i ryzyka z [Etapu 0](etap-0-inwentaryzacja-i-ryzyko.md).

## Strefy (Zones) i kanały (Conduits)

- **Model Purdue (poziomy 0–3):** 3 – DMZ i sieć biurowa (IT), 2 – nadzór OT (broker, serwery, stacje operatorskie, bramy), 1 – sterowanie (sterowniki, panele sal), 0 – proces fizyczny (czujniki, siłowniki, węzły ESP32). Granica IT/OT biegnie między poziomami 3 i 2 i prowadzi tylko przez **IDMZ** i zaporę FW-2 – nie ma bezpośredniego ruchu IT ↔ OT.
- **Strefa** grupuje aktywa o tej samej krytyczności i funkcji. Sale operacyjne i tlen nie dzielą sieci z wentylacją komfortu.
- **Kanał** to jedyna dozwolona droga między strefami. Resztę blokuje zapora FW-2 (filtruje też ruch między strefami OT) i ACL brokera.
- **Do stref krytycznych nikt się nie łączy.** Bramy w Z5 i Z6 same łączą się z brokerem (MQTT 8883, mTLS). BACnet i Modbus nie wychodzą poza strefę.
- **Sieć tylko nadzoruje.** Regulacja ciśnień, alarmy tlenowe i SZR działają lokalnie, bez sieci; tlen i zasilanie są w sieci tylko do odczytu.
- **Redundancja alarmów.** Strefy Z5, Z6 i Z7 mają zapasową ścieżkę alarmową przez GSM (C-14): moduł dostaje alarm stykami z paneli i sterowników i wysyła SMS oraz połączenie do dyżurnych – także gdy sieć OT, zapory lub broker nie działają.

## Mapa architektury

![Mapa architektury: poziomy Purdue 0–3, strefy i kanały](../diagramy/architektura-purdue.png)

Gruba linia – kanał SL 4; przerywana – kanał otwierany tylko na okno serwisowe. Każda strefa obiektowa (Z5–Z9) ma własną kolumnę: czujniki (0) → sterowniki (1) → brama MQTT (2; w Z9 serwer KD), a z brokerem łączy się tylko element poziomu 2. Odstępstwo od Purdue: węzły ESP32 (poziom 0) publikują wprost do brokera (poziom 2), z pominięciem poziomu 1 – kompensuje to mTLS i ACL pozwalające tylko na publikację. Pełne mapowanie aktywów: [docs/03](../docs/03-model-purdue.md); schemat sieci z adresacją IP i regułami zapór: [docs/06](../docs/06-schemat-sieci.md).

### Strefy

| Strefa | Co zawiera | Purdue | SL-T |
|---|---|:-:|:-:|
| Z0 Internet | serwisanci, dostawca tlenu, chmura Edge Impulse | 3 | niezaufana |
| Z1 IT szpitala | HIS, stacje robocze | 3 | niezaufana |
| Z2 IDMZ | broker tylko do odczytu, bastion z MFA, mirror aktualizacji | 3 | 3 |
| Z3 Usługi OT | broker MQTT, Node-RED, historian, PKI, NTP, kopie zapasowe | 2 | 3* |
| Z4 Nadzór i inżynieria | stacje operatorskie, stacja inżynierska | 2 | 3 |
| **Z5 HVAC krytyczny** | czujniki, sterowniki, panele i brama sal operacyjnych i izolatek | 0–2 | **4** |
| **Z6 Tlen medyczny** | zbiornik, rampy, panele alarmowe, węzły ESP32, brama | 0–2 | **4** |
| Z7 Zasilanie | agregaty, SZR, UPS, brama | 0–2 | 3 |
| Z8 HVAC ogólny | sterowniki i czujniki oddziałów, brama | 0–2 | 2 |
| Z9 Kontrola dostępu | kontrolery, kontaktrony, serwer KD | 0–2 | 3 |
| Z10 Monitoring i Edge AI | SIEM, IDS, Strażnik ESP32 | 0–2 | 3 |
| Z11 Zarządzanie siecią | stacja zarządzania poza pasmem produkcyjnym | – | 3 |

\* Z3 ma SL-T 3, ale w uwierzytelnianiu, autoryzacji i integralności (FR1–FR3) poziom 4 – broker i PKI nadają tożsamości i uprawnienia urządzeniom ze stref SL-T 4.

### Kanały

| Kanał | Trasa | Co wolno | Zabezpieczenie |
|---|---|---|---|
| **C-03** | Z5 → Z3 | MQTT 8883 | mTLS, ACL, brama odrzuca nastawy spoza zakresu · **SL 4** |
| **C-04** | Z6 → Z3 | MQTT 8883, tylko publikacja | mTLS, żadnych poleceń do strefy · **SL 4** |
| C-05…C-07 | Z7, Z8, Z9 → Z3 | MQTT 8883 | mTLS, ACL; zasilanie tylko do odczytu |
| C-08 | Z10 → Z3 | odczyt MQTT, logi, kopia ruchu dla IDS | tylko odczyt |
| C-02 | Z4 → Z3 | HTTPS, SSH | konta imienne + MFA; zmiana trybu sali wymaga zgody drugiej osoby |
| **C-09** | Z4 → Z5…Z8 | BACnet, Modbus (serwis) | domyślnie wyłączony, otwierany na okno serwisowe · **SL 4** |
| C-01 | Z3 → Z2, Z2 → Z4 | most MQTT, aktualizacje; bastion → stacja inżynierska | dane tylko z OT na zewnątrz; bastion tylko w oknie serwisowym, sesje nagrywane |
| C-11 | Z0 → Z2 | VPN | MFA, wyłącznie do bastionu |
| C-12 | Z1 → Z2 | HTTPS, MQTT | tylko odczyt kopii danych |
| C-13 | Z11 → urządzenia sieciowe | SSH, HTTPS, SNMPv3 | osobny VLAN zarządzania |
| **C-14** | Z5, Z6, Z7 → sieć GSM | alarmy krytyczne: SMS i połączenie do dyżurnych | bez IP i bez wpięcia w sieć strefy, tylko wychodzący, 2 operatorów · **SL 4** |

**Zabronione:** ruch IT → OT z pominięciem IDMZ, Internet ze stref OT (także przez modemy komórkowe), połączenia nawiązywane do Z5 i Z6, ruch bezpośredni między strefami obiektowymi, Wi-Fi w Z5 i Z6. Modem GSM dostawcy odłączamy od sieci tlenu – dostawca odczytuje poziom tlenu przez API w IDMZ. GSM zostaje tylko jako zapasowa ścieżka alarmowa C-14, która nie daje dostępu do sieci strefy.

## Uzasadnienie (SL-T)

Dla szpitala Smart-Med określamy **Security Level – Target (SL-T) = 4** dla stref Z5 (wentylacja sal operacyjnych i izolatek) i Z6 (tlen medyczny).

*Dlaczego?* Skutkiem ataku jest bezpośrednie zagrożenie życia, ryzyka w tych strefach są krytyczne (Etap 0), a szpitale są celem grup ransomware i ataków na infrastrukturę krytyczną. Scenariusz wymaga najwyższego SL-T dla stref krytycznych. SL-T 4 oznacza obronę przed napastnikiem z wiedzą o systemach OT i dużymi zasobami, dlatego: osobny certyfikat dla każdego urządzenia (mTLS), ACL per urządzenie, brak połączeń przychodzących, podwójne zatwierdzanie zmiany trybu sali i przewodowe węzły IoT zamiast Wi-Fi.

- **SL-T 3** – strefy, przez które można dostać się do stref krytycznych (IDMZ, usługi OT, nadzór, monitoring, zarządzanie siecią, kontrola dostępu), oraz zasilanie: skutek awarii jest poważny, ale sieć tylko je odczytuje, a SZR i rozruch agregatów działają sprzętowo.
- **SL-T 2** – HVAC ogólny: skutkiem jest brak komfortu; strefę wydzielamy, żeby nie obniżała poziomu sal.
- **Kanał** ma SL najwyższej z łączonych stref – dlatego C-03, C-04, C-09 i C-14 mają SL 4 (C-14 konstrukcyjnie: alarm wychodzi stykami, z sieci GSM nie ma drogi do strefy).

Pełne uzasadnienie (rejestr ryzyk, wektory FR1–FR7, luka SL-C → SL-T): [docs/05](../docs/05-analiza-ryzyka-i-sl-t.md).

# 01. Inwentaryzacja aktywów (Asset Inventory) z oceną krytyczności

> Pełna tabela inwentaryzacji; wyciąg jest w sprawozdaniu [Etapu 0](../sprawozdania/etap-0-inwentaryzacja-i-ryzyko.md). Inwentaryzacja realizuje też wymaganie IEC 62443-3-3 **SR 7.8 (Control system component inventory)**: nie da się chronić aktywa, o którym nie wiemy.

## 1. Zakres i źródło danych

- Pozycja w tabeli to **klasa aktywów** (np. „czujniki Δp sal – 12 szt.”), a nie pojedyncze urządzenie. Dla dużego szpitala to jedyny czytelny poziom szczegółowości na etapie architektury.
- Inwentaryzacja obejmuje urządzenia, aplikacje, **dane** (nastawy, harmonogramy) oraz urządzenia sieciowe, bo wszystkie mogą być celem ataku.
- **Adresy IP i MAC** podajemy tam, gdzie aktywo ma interfejs sieciowy (tabela „Adresacja” w § 4):
  - *stan obecny* – wszystko w jednej płaskiej podsieci **192.168.10.0/24**, routowanej z sieci IT; ESP32 dostają adresy z DHCP przez Wi-Fi, a modem GSM dostawcy (`GAZ-08`) wykryliśmy dopiero skanem,
  - *docelowo* – podsieć VLAN strefy wg [06-schemat-sieci.md](06-schemat-sieci.md#2-plan-vlan-i-adresacji) (trzeci oktet = numer VLAN); te adresy są w regułach zapory FW-2,
  - urządzenia na magistralach szeregowych mają zamiast MAC adres na magistrali (BACnet MS/TP MAC, Modbus RTU ID), a czujniki analogowe (4–20 mA, 0–10 V) i dane – żadnego adresu,
  - adresy MAC są **przykładowe**, z puli dokumentacyjnej `00:00:5E:00:53:xx` (RFC 7042); pierwsza cyfra ostatniego bajtu odpowiada strefie (`5x` – Z5, `6x`/`7x` – Z6, `8x` – Z7…). W realnym wdrożeniu MAC-i odczytuje się z tablic MAC przełączników lub pasywnym skanem; dla Z5, Z6 i Z9 są listą dozwolonych urządzeń dla 802.1X/MAB.
- Źródło prawdy: [`inwentaryzacja/aktywa.csv`](../inwentaryzacja/aktywa.csv). Tabele poniżej są generowane skryptem – **nie edytuj ich ręcznie** (patrz § 6).

## 2. Konwencja identyfikatorów

| Prefiks | Grupa | Strefa |
|---|---|---|
| `HVK-` | HVAC krytyczny (sale operacyjne, izolatki) | Z5 |
| `GAZ-` | Gazy medyczne – tlen | Z6 |
| `ZAS-` | Zasilanie gwarantowane | Z7 |
| `HVO-` | HVAC ogólny | Z8 |
| `KD-` | Kontrola dostępu | Z9 |
| `OT-` | Usługi centralne OT (broker, Node-RED, PKI…) | Z3 |
| `NAD-` | Nadzór i inżynieria (stacje operatorskie, EWS) | Z4 |
| `MON-` | Monitoring bezpieczeństwa i Edge AI | Z10 |
| `DMZ-` | Przemysłowa strefa zdemilitaryzowana | Z2 |
| `NET-` | Infrastruktura sieciowa (zapory, przełączniki) | granice stref, Z11 |
| `IT-`, `EXT-` | Kontekst: sieć IT szpitala, usługi zewnętrzne | Z1, Z0 |

Strefy są opisane w [04-strefy-i-kanaly.md](04-strefy-i-kanaly.md), poziomy Purdue w [03-model-purdue.md](03-model-purdue.md).

## 3. Metodyka oceny krytyczności

Każde aktywo oceniamy w czterech wymiarach. Pytanie brzmi zawsze: *jaki jest najgorszy realny skutek utraty danej cechy?*

| Ocena | C – poufność | I – integralność | A – dostępność | S – bezpieczeństwo ludzi |
|---|---|---|---|---|
| 0 | – | – | – | brak wpływu |
| 1 | dane jawne / techniczne | błąd bez wpływu na proces | przestój > 24 h akceptowalny | wpływ pośredni, odległy |
| 2 | dane wewnętrzne; ułatwiają rekonesans | błąd pogarsza warunki pracy procesu | przestój do kilku godzin | możliwy uszczerbek na zdrowiu |
| 3 | dane osobowe, klucze, informacje o oknach podatności | błąd zmienia fizyczne zachowanie procesu krytycznego | wymagana praca ciągła lub odtworzenie w minutach | bezpośrednie zagrożenie życia |

**Ocena S obejmuje też wpływ pośredni**: aktywo, które *steruje* aktywem krytycznym albo *nadaje mu zaufanie* (broker przekazujący polecenia, PKI wystawiające certyfikaty, stacja inżynierska programująca sterowniki), dziedziczy jego ocenę S. Dzięki temu najwyższą klasę dostają nie tylko czujniki i sterowniki, ale też elementy, przez które da się je zaatakować.

**Reguła klasy krytyczności** (stosowana mechanicznie, sprawdzana skryptem):

| Klasa | Warunek | Znaczenie operacyjne |
|---|---|---|
| 🔴 **K1 – krytyczna** | S = 3 | Utrata C/I/A może kosztować życie. Najwyższy priorytet zabezpieczeń, strefy SL-T 4 lub kanały SL 4 |
| 🟠 **K2 – wysoka** | S = 2 **lub** I = 3 **lub** A = 3 | Poważny wpływ na zdrowie lub na działanie szpitala |
| 🟡 **K3 – średnia** | max(C, I, A) = 2 | Wpływ na komfort, raportowanie, wygodę |
| 🟢 **K4 – niska** | pozostałe | Brak istotnego wpływu |

**MTD** (maksymalny tolerowany czas niedostępności) opisuje, jak długo szpital przeżyje bez danego aktywa przy działających procedurach awaryjnych. MTD = 0 oznacza, że funkcja musi działać nieprzerwanie (dlatego realizują ją lokalne pętle regulacji, a nie sieć).

> Krytyczność ≠ ekspozycja. Broker w IDMZ (`DMZ-01`) ma niską krytyczność (K3), ale jest wystawiony na styku z IT, więc jego strefa ma SL-T 3. Krytyczność mówi, *co stracimy*; poziom SL-T strefy uwzględnia też, *kto i jak łatwo może zaatakować*.

## 4. Tabela inwentaryzacji

Oznaczenia: C/I/A/S wg § 3; Purdue wg [03-model-purdue.md](03-model-purdue.md); strefy wg [04-strefy-i-kanaly.md](04-strefy-i-kanaly.md).

<!-- INWENTARYZACJA:START -->
**Liczba pozycji (klas aktywów): 54** — 🔴 K1: 26, 🟠 K2: 20, 🟡 K3: 8, 🟢 K4: 0

#### Podsumowanie: strefy × krytyczność

| Strefa | K1 | K2 | K3 | K4 | Razem |
|---|---:|---:|---:|---:|---:|
| Z0 Internet i podmioty zewnętrzne | · | · | 1 | · | 1 |
| Z1 IT szpitala | · | 1 | 1 | · | 2 |
| Z2 IDMZ | 1 | 1 | 2 | · | 4 |
| Z3 Usługi centralne OT | 3 | 3 | · | · | 6 |
| Z4 Nadzór i inżynieria | 1 | 1 | · | · | 2 |
| Z5 HVAC krytyczny | 8 | 2 | · | · | 10 |
| Z6 Gazy medyczne | 7 | 2 | · | · | 9 |
| Z7 Zasilanie gwarantowane | 4 | 2 | · | · | 6 |
| Z8 HVAC ogólny | · | · | 3 | · | 3 |
| Z9 Kontrola dostępu | · | 3 | · | · | 3 |
| Z10 Monitoring i Edge AI | · | 3 | 1 | · | 4 |
| Z11 Zarządzanie siecią | · | 1 | · | · | 1 |
| Granice stref (zapory, przełączniki) | 2 | 1 | · | · | 3 |

#### Tabela inwentaryzacji

| ID | Aktywo | Szt. | Purdue | Strefa | Protokoły / porty | C | I | A | S | Krytyczność | MTD |
|---|---|---:|---|---|---|:-:|:-:|:-:|:-:|---|---|
| **HVK-01** | Czujniki różnicy ciśnień Δp (sale operacyjne i izolatki) | 12 | L0 | Z5 | 4–20 mA → HVK-05 | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **HVK-02** | Czujniki temperatury, wilgotności i Δp filtrów HEPA | 17 | L0 | Z5 | 4–20 mA / BACnet MS/TP | 1 | 2 | 2 | 2 | 🟠 K2 | ≤ 15 min |
| **HVK-03** | Siłowniki przepustnic i regulatory VAV (nawiew/wywiew) | 24 | L0 | Z5 | 0–10 V / BACnet MS/TP | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **HVK-04** | Wentylatory central AHU-OR1…OR4 i AHU-IZ z falownikami | 10 | L0 | Z5 | Modbus RTU (RS-485) → HVK-06 | 1 | 3 | 3 | 3 | 🔴 K1 | ≤ 1 min |
| **HVK-05** | Sterowniki pomieszczeniowe sal (regulacja Δp i przepływu) | 12 | L1 | Z5 | BACnet MS/TP → router BACnet/IP (UDP 47808) | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **HVK-06** | Sterowniki DDC/PLC central AHU-OR1…OR4 i AHU-IZ | 5 | L1 | Z5 | BACnet/IP UDP 47808, HTTP 80 (serwer WWW) | 2 | 3 | 3 | 3 | 🔴 K1 | ≤ 1 min |
| **HVK-07** | Panele HMI sal operacyjnych (panel chirurga) | 8 | L1 | Z5 | BACnet/IP UDP 47808 | 1 | 3 | 2 | 3 | 🔴 K1 | ≤ 15 min |
| **HVK-08** | Brama protokołów GW-HVK (BACnet/IP → MQTT) | 1 | L2 | Z5 | BACnet/IP (wewnątrz strefy), MQTT/TLS 8883 (wyjście do OT-01) | 2 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **HVK-09** | Nastawy i definicje trybów pracy sal (operacja / dyżur / septyczny) | — | L1 | Z5 | — | 1 | 3 | 2 | 3 | 🔴 K1 | ≤ 4 h (odtworzenie z kopii) |
| **HVK-10** | Moduł powiadamiania alarmowego GSM (SMS + połączenie głosowe) | 1 | L1 | Z5 | Wejścia stykowe ← HVK-06; GSM: SMS i połączenie głosowe, tylko wychodzące (kanał C-14) | 1 | 1 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **GAZ-01** | Zbiornik ciekłego tlenu (VIE) z parownikami | 1 | L0 | Z6 | 4–20 mA (poziom, ciśnienie) → GAZ-04 | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **GAZ-02** | Rampy butlowe O₂ (zasilanie rezerwowe) z automatycznym przełączaniem | 2 | L0 | Z6 | Styki bezpotencjałowe → GAZ-04 | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **GAZ-03** | Przetworniki ciśnienia O₂ w strefowych skrzynkach zaworowych | 10 | L0 | Z6 | 4–20 mA → GAZ-04 | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **GAZ-04** | Panele alarmowe gazów medycznych (strefowe + centralny) | 11 | L1 | Z6 | Modbus RTU/TCP 502, styki | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **GAZ-05** | Węzły IoT ESP32 – ciśnienie O₂ (monitoring nadzorczy, Edge AI) | 10 | L0 | Z6 | MQTT/TLS 8883 (Ethernet PoE) | 1 | 3 | 3 | 3 | 🔴 K1 | ≤ 1 min |
| **GAZ-06** | Węzły IoT ESP32 – stężenie O₂ w powietrzu | 4 | L0 | Z6 | MQTT/TLS 8883 (Ethernet PoE) | 1 | 3 | 3 | 3 | 🔴 K1 | ≤ 1 min |
| **GAZ-07** | Brama protokołów GW-GAZ (Modbus → MQTT) | 1 | L2 | Z6 | Modbus TCP 502 (odczyt), MQTT/TLS 8883 (wyjście do OT-01) | 1 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **GAZ-08** | Modem telemetryczny dostawcy tlenu (GSM/LTE) | 1 | L1 | Z6 | GSM/LTE, protokół dostawcy | 2 | 2 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **GAZ-09** | Moduł powiadamiania alarmowego GSM (SMS + połączenie głosowe) | 1 | L1 | Z6 | Wejścia stykowe ← wyjścia przekaźnikowe GAZ-04; GSM: SMS i połączenie głosowe, tylko wychodzące (kanał C-14) | 1 | 1 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **ZAS-01** | Agregaty prądotwórcze ze sterownikami | 2 | L1 | Z7 | Modbus TCP 502, HTTP 80 | 2 | 3 | 3 | 3 | 🔴 K1 | 0 (przy zaniku sieci) |
| **ZAS-02** | Rozdzielnica główna z SZR (samoczynne załączanie rezerwy) | 1 | L1 | Z7 | Modbus TCP 502, sygnały twarde | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **ZAS-03** | UPS bloku operacyjnego i OIOM | 4 | L1 | Z7 | SNMP v2c (UDP 161), HTTP 80 | 1 | 3 | 3 | 3 | 🔴 K1 | 0 (praca ciągła) |
| **ZAS-04** | Brama protokołów GW-ZAS (Modbus/SNMP → MQTT) | 1 | L2 | Z7 | Modbus TCP 502, SNMPv3, MQTT/TLS 8883 (wyjście do OT-01) | 1 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **ZAS-05** | Harmonogramy testów i przeglądów agregatów | — | L1–L3 | Z7 | — | 3 | 3 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **ZAS-06** | Moduł powiadamiania alarmowego GSM (SMS + połączenie głosowe) | 1 | L1 | Z7 | Wejścia stykowe ← ZAS-01/02/03; GSM: SMS i połączenie głosowe, tylko wychodzące (kanał C-14) | 1 | 1 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **HVO-01** | Sterowniki DDC central ogólnych (oddziały, administracja) | 20 | L1 | Z8 | BACnet/IP UDP 47808 | 1 | 2 | 2 | 1 | 🟡 K3 | ≤ 4 h |
| **HVO-02** | Czujniki i siłowniki HVAC ogólnego | ok. 300 | L0 | Z8 | 0–10 V, BACnet MS/TP | 1 | 2 | 2 | 1 | 🟡 K3 | ≤ 24 h |
| **HVO-03** | Brama protokołów GW-HVO (BACnet → MQTT) | 1 | L2 | Z8 | BACnet/IP, MQTT/TLS 8883 (wyjście do OT-01) | 1 | 2 | 2 | 1 | 🟡 K3 | ≤ 4 h |
| **KD-01** | Kontrolery kontroli dostępu | 12 | L1 | Z9 | TCP (protokół producenta), OSDP v2 (RS-485) do czytników | 2 | 3 | 2 | 1 | 🟠 K2 | ≤ 4 h |
| **KD-02** | Kontaktrony drzwi pomieszczeń krytycznych | 6 | L0 | Z9 | Wejście cyfrowe → KD-01 (równolegle MON-01) | 1 | 3 | 2 | 1 | 🟠 K2 | ≤ 4 h |
| **KD-03** | Serwer kontroli dostępu | 1 | L2 | Z9 | HTTPS 443, MQTT/TLS 8883 (wyjście do OT-01) | 3 | 3 | 2 | 1 | 🟠 K2 | ≤ 4 h |
| **OT-01** | Broker MQTT (Mosquitto) – klaster 2 węzłów | 2 | L2 | Z3 | MQTT/TLS 8883 (mTLS); obecnie MQTT 1883 | 2 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **OT-02** | Node-RED – integracja, logika BMS, dashboard operatora | 1 (+1 rezerwowy) | L2 | Z3 | HTTPS 1880 (edytor), MQTT/TLS 8883, HTTPS 8086 do OT-03 | 2 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **OT-03** | Historian szeregów czasowych (InfluxDB) | 1 | L2 | Z3 | HTTPS 8086 | 2 | 3 | 2 | 1 | 🟠 K2 | ≤ 24 h |
| **OT-04** | PKI OT – Root CA (offline) i Issuing CA | 2 | L2 | Z3 | Offline / HTTP 80 (publikacja CRL) | 3 | 3 | 2 | 3 | 🔴 K1 | ≤ 24 h (wydawanie) |
| **OT-05** | Serwer czasu NTP (stratum 1, odbiornik GNSS) | 1 | L2 | Z3 | NTP UDP 123 | 1 | 3 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **OT-06** | Serwer kopii zapasowych OT | 1 | L2 | Z3 | SSH/SFTP 22 | 3 | 3 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **NAD-01** | Stacje operatorskie BMS | 2 | L2 | Z4 | HTTPS 443 → OT-02 | 2 | 3 | 3 | 2 | 🟠 K2 | ≤ 15 min |
| **NAD-02** | Stacja inżynierska (EWS) | 1 | L2 | Z4 | BACnet/IP, Modbus TCP, SSH 22, USB (programowanie ESP32) | 3 | 3 | 2 | 3 | 🔴 K1 | ≤ 24 h |
| **MON-01** | Edge AI „Strażnik” (ESP32-S3, model TinyML) | 1 | L2 | Z10 | MQTT/TLS 8883 (subskrypcja tylko-do-odczytu), wejście cyfrowe z KD-02 | 1 | 3 | 2 | 2 | 🟠 K2 | ≤ 4 h |
| **MON-02** | Lokalny sygnalizator alarmu (syrena, lampa, przekaźnik) | 2 | L0 | Z10 | GPIO / przekaźnik ← MON-01 | 1 | 2 | 2 | 2 | 🟠 K2 | ≤ 4 h |
| **MON-03** | Kolektor logów / SIEM OT | 1 | L2 | Z10 | Syslog TLS 6514, HTTPS 443 | 2 | 3 | 2 | 1 | 🟠 K2 | ≤ 24 h |
| **MON-04** | Pasywny sensor IDS OT (SPAN/TAP) | 1 | L2 | Z10 | Kopia ruchu (jednokierunkowo), interfejs nasłuchu bez IP | 2 | 2 | 2 | 1 | 🟡 K3 | ≤ 24 h |
| **DMZ-01** | Broker MQTT w IDMZ (replika tylko-do-odczytu) | 1 | L3 | Z2 | MQTT/TLS 8883 | 2 | 2 | 2 | 1 | 🟡 K3 | ≤ 24 h |
| **DMZ-02** | Jump host / bastion zdalnego dostępu | 1 | L3 | Z2 | HTTPS 443 (portal), RDP 3389 / SSH 22 (do Z4) | 3 | 3 | 2 | 3 | 🔴 K1 | ≤ 24 h |
| **DMZ-03** | Serwer dystrybucji aktualizacji i sygnatur AV | 1 | L3 | Z2 | HTTPS 443 | 1 | 3 | 1 | 2 | 🟠 K2 | > 24 h |
| **DMZ-04** | Reverse proxy + dashboard tylko-do-odczytu dla IT | 1 | L3 | Z2 | HTTPS 443 | 2 | 2 | 1 | 1 | 🟡 K3 | > 24 h |
| **NET-01** | Zapora brzegowa FW-1 (Internet/IT ↔ IDMZ, VPN z MFA) | 2 (HA) | L3 (granica Internet/IT ↔ IDMZ) | Z0/Z1/Z2 | IPsec/SSL VPN, HTTPS 443 | 2 | 3 | 3 | 2 | 🟠 K2 | ≤ 4 h |
| **NET-02** | Zapora OT FW-2 z DPI protokołów przemysłowych | 2 (HA) | granica L3/L2 i stref OT | Z2–Z11 | — (filtracja L3–L7) | 2 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **NET-03** | Przełączniki zarządzalne OT (rdzeń + dostęp; VLAN, 802.1X/MAB) | 15 | — | Z3–Z10 | 802.1Q, 802.1X, SSH (zarządzanie z Z11) | 1 | 3 | 3 | 3 | 🔴 K1 | ≤ 15 min |
| **NET-04** | Stacja zarządzania siecią (OOB) | 1 | — | Z11 | SSH 22, HTTPS 443, SNMPv3 | 3 | 3 | 2 | 2 | 🟠 K2 | ≤ 24 h |
| **IT-01** | System HIS (system informacji szpitalnej) | 1 | L3 | Z1 | HTTPS 443 | 3 | 3 | 3 | 2 | 🟠 K2 | ≤ 4 h |
| **IT-02** | Stacje robocze i sieć biurowa (w tym biuro DT) | ok. 1500 | L3 | Z1 | Różne | 2 | 2 | 2 | 1 | 🟡 K3 | ≤ 24 h |
| **EXT-01** | Platforma Edge Impulse (chmura) | — | L3 | Z0 | HTTPS 443 (tylko ze środowiska deweloperskiego) | 2 | 2 | 1 | 1 | 🟡 K3 | > 24 h |

#### Adresacja: IP i MAC

| ID | Aktywo | Szt. | IP – stan obecny (płaska sieć) | IP – docelowo (VLAN strefy) | MAC / adres na magistrali |
|---|---|---:|---|---|---|
| **HVK-01** | Czujniki różnicy ciśnień Δp (sale operacyjne i izolatki) | 12 | — (analogowe 4–20 mA) | — | — |
| **HVK-02** | Czujniki temperatury, wilgotności i Δp filtrów HEPA | 17 | — (4–20 mA do sterowników) | — | — |
| **HVK-03** | Siłowniki przepustnic i regulatory VAV (nawiew/wywiew) | 24 | — (0–10 V z HVK-05) | — | — |
| **HVK-04** | Wentylatory central AHU-OR1…OR4 i AHU-IZ z falownikami | 10 | — (Modbus RTU za HVK-06) | — | Modbus RTU ID 1–10 |
| **HVK-05** | Sterowniki pomieszczeniowe sal (regulacja Δp i przepływu) | 12 | — (MS/TP za routerem 192.168.10.36) | — (MS/TP za routerem 10.50.0.30) | BACnet MS/TP MAC 1–12 |
| **HVK-06** | Sterowniki DDC/PLC central AHU-OR1…OR4 i AHU-IZ | 5 | 192.168.10.31–.35; router MS/TP .36 | 10.50.0.21–.25; router MS/TP .30 | 00:00:5E:00:53:51–55; router :56 |
| **HVK-07** | Panele HMI sal operacyjnych (panel chirurga) | 8 | 192.168.10.41–.48 | 10.50.0.41–.48 | 00:00:5E:00:53:58–5F |
| **HVK-08** | Brama protokołów GW-HVK (BACnet/IP → MQTT) | 1 | 192.168.10.30 | 10.50.0.10 | 00:00:5E:00:53:50 |
| **HVK-09** | Nastawy i definicje trybów pracy sal (operacja / dyżur / septyczny) | — | — (dane) | — | — |
| **HVK-10** | Moduł powiadamiania alarmowego GSM (SMS + połączenie głosowe) | 1 | — (nie istnieje) | — (bez IP, niewpięty w LAN strefy) | — (brak Ethernetu) |
| **GAZ-01** | Zbiornik ciekłego tlenu (VIE) z parownikami | 1 | — (analogowe 4–20 mA) | — | — |
| **GAZ-02** | Rampy butlowe O₂ (zasilanie rezerwowe) z automatycznym przełączaniem | 2 | — (styki bezpotencjałowe) | — | — |
| **GAZ-03** | Przetworniki ciśnienia O₂ w strefowych skrzynkach zaworowych | 10 | — (analogowe 4–20 mA) | — | — |
| **GAZ-04** | Panele alarmowe gazów medycznych (strefowe + centralny) | 11 | 192.168.10.51–.61 | 10.60.0.21–.31 | 00:00:5E:00:53:61–6B |
| **GAZ-05** | Węzły IoT ESP32 – ciśnienie O₂ (monitoring nadzorczy, Edge AI) | 10 | DHCP 192.168.10.150–.199 (Wi-Fi, adresy zmienne) | 10.60.0.101–.110 | 00:00:5E:00:53:70–79 |
| **GAZ-06** | Węzły IoT ESP32 – stężenie O₂ w powietrzu | 4 | DHCP 192.168.10.150–.199 (Wi-Fi, adresy zmienne) | 10.60.0.121–.124 | 00:00:5E:00:53:7A–7D |
| **GAZ-07** | Brama protokołów GW-GAZ (Modbus → MQTT) | 1 | 192.168.10.50 | 10.60.0.10 | 00:00:5E:00:53:60 |
| **GAZ-08** | Modem telemetryczny dostawcy tlenu (GSM/LTE) | 1 | 192.168.10.250 (wykryty skanem, nieudokumentowany) | — (odłączony od sieci Z6) | 00:00:5E:00:53:7F |
| **GAZ-09** | Moduł powiadamiania alarmowego GSM (SMS + połączenie głosowe) | 1 | — (nie istnieje) | — (bez IP, niewpięty w LAN strefy) | — (brak Ethernetu) |
| **ZAS-01** | Agregaty prądotwórcze ze sterownikami | 2 | 192.168.10.71–.72 | 10.70.0.21–.22 | 00:00:5E:00:53:81–82 |
| **ZAS-02** | Rozdzielnica główna z SZR (samoczynne załączanie rezerwy) | 1 | 192.168.10.73 | 10.70.0.23 | 00:00:5E:00:53:83 |
| **ZAS-03** | UPS bloku operacyjnego i OIOM | 4 | 192.168.10.74–.77 | 10.70.0.31–.34 | 00:00:5E:00:53:84–87 |
| **ZAS-04** | Brama protokołów GW-ZAS (Modbus/SNMP → MQTT) | 1 | 192.168.10.70 | 10.70.0.10 | 00:00:5E:00:53:80 |
| **ZAS-05** | Harmonogramy testów i przeglądów agregatów | — | — (dane) | — | — |
| **ZAS-06** | Moduł powiadamiania alarmowego GSM (SMS + połączenie głosowe) | 1 | — (nie istnieje) | — (bez IP, niewpięty w LAN strefy) | — (brak Ethernetu) |
| **HVO-01** | Sterowniki DDC central ogólnych (oddziały, administracja) | 20 | 192.168.10.81–.100 | 10.80.0.21–.40 | 00:00:5E:00:53:91–A4 |
| **HVO-02** | Czujniki i siłowniki HVAC ogólnego | ok. 300 | — (0–10 V / BACnet MS/TP za HVO-01) | — | — |
| **HVO-03** | Brama protokołów GW-HVO (BACnet → MQTT) | 1 | 192.168.10.80 | 10.80.0.10 | 00:00:5E:00:53:90 |
| **KD-01** | Kontrolery kontroli dostępu | 12 | 192.168.10.111–.122 | 10.90.0.21–.32 | 00:00:5E:00:53:B1–BC |
| **KD-02** | Kontaktrony drzwi pomieszczeń krytycznych | 6 | — (wejście cyfrowe KD-01) | — | — |
| **KD-03** | Serwer kontroli dostępu | 1 | 192.168.10.110 | 10.90.0.10 | 00:00:5E:00:53:B0 |
| **OT-01** | Broker MQTT (Mosquitto) – klaster 2 węzłów | 2 | 192.168.10.10–.11 | VIP 10.30.0.10; węzły .11, .12 | 00:00:5E:00:53:30–31 |
| **OT-02** | Node-RED – integracja, logika BMS, dashboard operatora | 1 (+1 rezerwowy) | 192.168.10.12 | 10.30.0.20 (rezerwa przejmuje adres) | 00:00:5E:00:53:32; rezerwa :33 |
| **OT-03** | Historian szeregów czasowych (InfluxDB) | 1 | 192.168.10.13 | 10.30.0.30 | 00:00:5E:00:53:34 |
| **OT-04** | PKI OT – Root CA (offline) i Issuing CA | 2 | — (nie istnieje) | Issuing CA 10.30.0.40; Root CA offline, bez sieci | 00:00:5E:00:53:35 (Issuing CA) |
| **OT-05** | Serwer czasu NTP (stratum 1, odbiornik GNSS) | 1 | — (nie istnieje; czas z Internetu) | 10.30.0.5 | 00:00:5E:00:53:36 |
| **OT-06** | Serwer kopii zapasowych OT | 1 | — (nie istnieje; kopie na udziale IT) | 10.30.0.50 | 00:00:5E:00:53:37 |
| **NAD-01** | Stacje operatorskie BMS | 2 | 192.168.10.20–.21 | 10.40.0.11–.12 | 00:00:5E:00:53:40–41 |
| **NAD-02** | Stacja inżynierska (EWS) | 1 | 192.168.10.25 | 10.40.0.20 | 00:00:5E:00:53:42 |
| **MON-01** | Edge AI „Strażnik” (ESP32-S3, model TinyML) | 1 | — (nie istnieje) | 10.100.0.10 | 00:00:5E:00:53:C0 |
| **MON-02** | Lokalny sygnalizator alarmu (syrena, lampa, przekaźnik) | 2 | — (GPIO z MON-01) | — | — |
| **MON-03** | Kolektor logów / SIEM OT | 1 | — (nie istnieje) | 10.100.0.20 | 00:00:5E:00:53:C1 |
| **MON-04** | Pasywny sensor IDS OT (SPAN/TAP) | 1 | — (nie istnieje) | — (nasłuch SPAN bez IP) | — |
| **DMZ-01** | Broker MQTT w IDMZ (replika tylko-do-odczytu) | 1 | — (nie istnieje) | 172.20.0.10 | 00:00:5E:00:53:20 |
| **DMZ-02** | Jump host / bastion zdalnego dostępu | 1 | — (nie istnieje) | 172.20.0.20 | 00:00:5E:00:53:21 |
| **DMZ-03** | Serwer dystrybucji aktualizacji i sygnatur AV | 1 | — (nie istnieje) | 172.20.0.30 | 00:00:5E:00:53:22 |
| **DMZ-04** | Reverse proxy + dashboard tylko-do-odczytu dla IT | 1 | — (nie istnieje) | 172.20.0.40 | 00:00:5E:00:53:23 |
| **NET-01** | Zapora brzegowa FW-1 (Internet/IT ↔ IDMZ, VPN z MFA) | 2 (HA) | adresy sieci IT (poza zakresem) | 172.20.0.1 (strona IDMZ, VIP klastra) | 00:00:5E:00:53:10–11 |
| **NET-02** | Zapora OT FW-2 z DPI protokołów przemysłowych | 2 (HA) | — (nie istnieje) | bramy .1 w VLAN 30–110; 172.20.0.254; zarządzanie 10.110.0.2–.3 | 00:00:5E:00:53:D1–D2 |
| **NET-03** | Przełączniki zarządzalne OT (rdzeń + dostęp; VLAN, 802.1X/MAB) | 15 | — (przełączniki niezarządzalne, bez IP) | 10.110.0.21–.35 (zarządzanie) | 00:00:5E:00:53:E1–EF |
| **NET-04** | Stacja zarządzania siecią (OOB) | 1 | — (nie istnieje) | 10.110.0.10 | 00:00:5E:00:53:D0 |
| **IT-01** | System HIS (system informacji szpitalnej) | 1 | 10.10.0.0/16 (sieć IT) | 10.10.0.0/16 (bez zmian) | — (poza zakresem) |
| **IT-02** | Stacje robocze i sieć biurowa (w tym biuro DT) | ok. 1500 | 10.10.0.0/16 (sieć IT) | 10.10.0.0/16 (bez zmian) | — (poza zakresem) |
| **EXT-01** | Platforma Edge Impulse (chmura) | — | adresy publiczne (chmura) | adresy publiczne (chmura) | — |

#### Szczegóły: dane, właściciel, uzasadnienie krytyczności, słabości stanu obecnego

| ID | Typ | Lokalizacja | Przetwarzane dane | Właściciel | Uzasadnienie krytyczności | Stan obecny – słabości |
|---|---|---|---|---|---|---|
| **HVK-01** | Czujnik | Blok operacyjny OR1–OR8, oddział zakaźny IZ1–IZ4 | Δp sala–otoczenie [Pa] | Dział Techniczny | Bezpośredni pomiar parametru krytycznego dla życia; błędna wartość oznacza błędną regulację kaskady ciśnień i ryzyko zakażeń | Sygnał analogowy bez uwierzytelnienia; czujniki dostępne fizycznie od strony korytarza i śluz |
| **HVK-02** | Czujnik | Sale OR/IZ, centrale AHU | T [°C], RH [%], Δp filtra [Pa] | Dział Techniczny | Parametry aseptyki i komfortu zabiegu; odchylenie pogarsza warunki, ale nie zagraża życiu natychmiast | Brak uwierzytelnienia; kalibracja nieewidencjonowana |
| **HVK-03** | Aktuator | Sale OR/IZ | Pozycja przepustnicy [%], przepływ [m³/h] | Dział Techniczny | Bezpośrednio realizują kaskadę ciśnień; manipulacja może odwrócić kierunek przepływu powietrza | Część starszych siłowników bez sygnału zwrotnego pozycji |
| **HVK-04** | Aktuator | Maszynownia wentylacyjna bloku operacyjnego | Prędkość [Hz], stan, alarmy falownika | Dział Techniczny | Zatrzymanie wentylatora oznacza utratę nad-/podciśnienia w ciągu sekund–minut | Modbus RTU bez uwierzytelnienia; panel falownika bez PIN |
| **HVK-05** | Sterownik | Sale OR/IZ (sufit techniczny) | Nastawy Δp, tryb sali, pętle PID | Dział Techniczny | Realizują lokalną pętlę regulacji kaskady ciśnień | BACnet bez uwierzytelnienia (brak BACnet/SC); zapis nastaw możliwy z dowolnego hosta w sieci |
| **HVK-06** | Sterownik | Maszynownia wentylacyjna bloku operacyjnego | Logika central, harmonogramy, nastawy | Dział Techniczny | Sterują centralami zasilającymi sale krytyczne | Domyślne hasła serwera WWW; HTTP bez TLS; firmware nieaktualizowany |
| **HVK-07** | HMI | Sale OR1–OR8 | Odczyt T/RH/Δp; zmiana trybu sali i nastaw w zakresie | Dział Techniczny / Kierownik bloku operacyjnego | Umożliwia zmianę trybu pracy sali (zapis do HVK-05) | Brak uwierzytelnienia operatora; fizycznie dostępny dla całego personelu |
| **HVK-08** | Brama | Szafa OT bloku operacyjnego | Telemetria HVAC krytycznego; polecenia trybu sali | Dział Techniczny | Jedyny punkt styku Z5 z siecią nadrzędną; przenosi polecenia do sterowników | MQTT 1883 bez TLS; konto współdzielone z GW-HVO; brak walidacji zakresu nastaw |
| **HVK-09** | Dane konfiguracyjne | HVK-05, HVK-06; kopia w OT-06 | Wartości zadane Δp, przepływu, T/RH dla każdego trybu | Dział Techniczny | Zmiana nastaw zmienia fizyczne zachowanie sali (np. kierunek ciśnienia) | Brak kontroli wersji i sum kontrolnych konfiguracji |
| **HVK-10** | Urządzenie komunikacyjne | Maszynownia wentylacyjna bloku operacyjnego (szafa OT) | Alarmy: awaria centrali AHU, utrata Δp sali OR/IZ | Dział Techniczny | Zapasowa ścieżka alarmowa do dyżurnych DT, niezależna od sieci OT (działa przy awarii LAN, FW-2 lub brokera) | Nie istnieje – poza panelami sal i maszynownią alarm dociera do dyżurnych tylko przez sieć |
| **GAZ-01** | Instalacja procesowa | Stacja zgazowania tlenu (teren zewnętrzny) | Poziom LOX [%], ciśnienie [bar] | Dział Techniczny / Apteka szpitalna | Podstawowe źródło tlenu dla całego szpitala | Telemetria dostawcy przez niezależny modem GSM (GAZ-08) |
| **GAZ-02** | Instalacja procesowa | Magazyn butli przy stacji zgazowania | Stan rampy, przełączenie na rezerwę | Dział Techniczny | Drugie i trzecie źródło zasilania tlenem | Stan przełączenia widoczny tylko lokalnie |
| **GAZ-03** | Czujnik | Blok operacyjny, OIOM, SOR, oddziały | Ciśnienie w sieci O₂ [kPa] (nominalnie 400 kPa) | Dział Techniczny | Spadek ciśnienia oznacza brak tlenu u pacjentów wentylowanych | Brak redundancji pomiaru w części stref |
| **GAZ-04** | Sterownik / sygnalizacja | Strefy kliniczne, dyspozytornia techniczna | Alarmy kliniczne i techniczne, wartości ciśnień | Dział Techniczny | Certyfikowany system alarmowy (wyrób medyczny, PN-EN ISO 7396-1) | Modbus TCP przyjmuje zapis rejestrów (FC 6/16) z dowolnego hosta |
| **GAZ-05** | Czujnik IoT | Przy skrzynkach zaworowych (jak GAZ-03) | Ciśnienie O₂, anomaly_score (etap 5) | Dział Techniczny | Niezależny, gęstszy pomiar parametru krytycznego; źródło danych dla AI | Wi-Fi WPA2-PSK; MQTT 1883 bez TLS; wspólne hasło; brak secure boot i szyfrowania flash |
| **GAZ-06** | Czujnik IoT | Stacja zgazowania, magazyn butli, rozdzielnia gazów medycznych | Stężenie O₂ [% obj.] (norma 20,9%; alarm > 23,5% / < 19,5%) | Dział Techniczny / BHP | Wzbogacenie atmosfery w O₂ grozi pożarem, niedobór – uduszeniem | Jak GAZ-05 |
| **GAZ-07** | Brama | Rozdzielnia gazów medycznych (szafa OT) | Alarmy i ciśnienia z GAZ-04 | Dział Techniczny | Jedyny punkt styku Z6 z siecią nadrzędną | Brama ma uprawnienia zapisu Modbus i subskrybuje dowolne tematy |
| **GAZ-08** | Urządzenie komunikacyjne | Stacja zgazowania tlenu | Poziom LOX dla logistyki dostaw | Dostawca gazów (umowa) / Dział Techniczny | Niekontrolowany kanał zewnętrzny do strefy krytycznej (shadow conduit) | Poza nadzorem DT/DIT; nieznana konfiguracja i hasła; podłączony do sieci Z6 |
| **GAZ-09** | Urządzenie komunikacyjne | Rozdzielnia gazów medycznych (szafa OT) | Alarmy: spadek ciśnienia O₂, niski poziom LOX, przełączenie na rampę rezerwową | Dział Techniczny | Zapasowa ścieżka alarmowa do dyżurnych DT, niezależna od sieci OT; bez ingerencji w certyfikowany system alarmowy (wyjścia przewidziane przez producenta) | Nie istnieje – poza panelami GAZ-04 alarm dociera do dyżurnych tylko przez sieć |
| **ZAS-01** | Instalacja + sterownik | Budynek agregatów | Stan, napięcie, obciążenie, paliwo, tryb AUTO/MAN/OFF | Dział Techniczny | Zasilanie bloku operacyjnego, OIOM i HVAC przy zaniku sieci | Zdalna zmiana trybu na OFF przez Modbus; serwer WWW z domyślnym hasłem |
| **ZAS-02** | Sterownik | Rozdzielnia główna nn | Stan łączników, pomiary sieci | Dział Techniczny | Automatyczne przełączenie zasilania na agregaty | Brak rejestracji zmian konfiguracji |
| **ZAS-03** | Urządzenie zasilające | Pomieszczenia UPS | Stan baterii, autonomia, alarmy | Dział Techniczny | Podtrzymanie zasilania urządzeń krytycznych do czasu rozruchu agregatów | SNMP v2c z community public; HTTP bez TLS |
| **ZAS-04** | Brama | Rozdzielnia główna (szafa OT) | Telemetria zasilania | Dział Techniczny | Jedyny punkt styku Z7; fałszywe dane mogą ukryć awarię zasilania gwarantowanego | MQTT 1883 bez TLS |
| **ZAS-05** | Dane | ZAS-01, OT-02, arkusz na stacji DT | Terminy testów pod obciążeniem, okna serwisowe | Dział Techniczny | Ujawnienie wskazuje okna bez zasilania rezerwowego; modyfikacja może pominąć wymagane testy | Arkusz na stacji DT i kopia w sterowniku, bez kontroli zmian |
| **ZAS-06** | Urządzenie komunikacyjne | Rozdzielnia główna nn (szafa OT) | Alarmy: zanik sieci i praca z agregatu, awaria agregatu, UPS na baterii | Dział Techniczny | Zapasowa ścieżka alarmowa do dyżurnych DT, niezależna od sieci OT – działa też przy zaniku zasilania (UPS + akumulator modułu) | Nie istnieje – poza rozdzielnią i UPS-ami alarm dociera do dyżurnych tylko przez sieć |
| **HVO-01** | Sterownik | Maszynownie wentylacyjne | Nastawy komfortu, harmonogramy | Dział Techniczny | Wpływ na komfort; brak bezpośredniego wpływu na życie | BACnet bez uwierzytelnienia; ta sama sieć co Z5 |
| **HVO-02** | Czujnik / aktuator | Cały szpital | T, RH, CO₂, pozycje przepustnic | Dział Techniczny | Wpływ na komfort | — |
| **HVO-03** | Brama | Szafa OT budynku głównego | Telemetria i polecenia komfortu | Dział Techniczny | Wpływ na komfort | Konto MQTT współdzielone z GW-HVK |
| **KD-01** | Sterownik | Serwerownia OT, stacja zgazowania, rozdzielnie, blok operacyjny | Decyzje dostępu, stany drzwi | Dział Bezpieczeństwa | Chronią dostęp fizyczny do aktywów K1 | Czytniki Wiegand – podatne na podsłuch i klonowanie kart |
| **KD-02** | Czujnik | Serwerownia OT, stacja zgazowania, rozdzielnia gazów, rozdzielnia główna | Stan drzwi otwarte/zamknięte | Dział Bezpieczeństwa | Kluczowe wejście korelacji AI (drzwi serwerowni ↔ ciśnienie O₂) | Brak nadzoru linii (EOL) – możliwe zmostkowanie |
| **KD-03** | Serwer / aplikacja | Serwerownia OT | Uprawnienia, zdarzenia wejść (dane osobowe pracowników) | Dział Bezpieczeństwa | Dane osobowe (RODO) i źródło zdarzeń bezpieczeństwa | Konto administratora współdzielone |
| **OT-01** | Usługa / serwer | Serwerownia OT | Cała telemetria, zdarzenia i polecenia | Dział IT / Dział Techniczny | Pośredniczy w poleceniach do Z5 i w telemetrii Z6 (krytyczność dziedziczona) | Port 1883 bez TLS; allow_anonymous true; brak ACL |
| **OT-02** | Aplikacja | Serwerownia OT (VM) | Logika alarmów, polecenia do Z5 i Z8 | Dział Techniczny | Jedyny wydawca poleceń do Z5 (krytyczność dziedziczona) | Edytor bez uwierzytelnienia (adminAuth wyłączone); węzły exec; brak kontroli wersji flow |
| **OT-03** | Baza danych | Serwerownia OT (VM) | Historia telemetrii, zbiory treningowe AI | Dział Techniczny | Dane dowodowe i treningowe; zatrucie danych daje wadliwy model AI | Token administracyjny zapisany w flow Node-RED |
| **OT-04** | Usługa kryptograficzna | Root CA: sejf (offline); Issuing CA: serwerownia OT | Klucze CA, certyfikaty urządzeń i usług | Dział IT / Pełnomocnik ds. cyberbezpieczeństwa | Wystawia tożsamości wszystkich aktywów K1 (krytyczność dziedziczona) | Nie istnieje – do wdrożenia w etapie 3 |
| **OT-05** | Usługa | Serwerownia OT | Czas referencyjny | Dział IT | Ważność certyfikatów mTLS i korelacja zdarzeń; przesunięcie czasu może unieważnić certyfikaty | Czas pobierany z Internetu przez sieć IT |
| **OT-06** | Serwer | Serwerownia OT | Kopie konfiguracji DDC/PLC, flow Node-RED, nastawy HVK-09 | Dział Techniczny / Dział IT | Warunek odtworzenia po incydencie; podmieniona kopia może przywrócić złośliwą konfigurację | Kopie ręczne, nieweryfikowane, na udziale w sieci IT |
| **NAD-01** | Stacja robocza | Dyspozytornia techniczna | Wizualizacja, potwierdzanie alarmów, zlecanie zmian nastaw | Dział Techniczny | Nadzór 24/7 nad strefami krytycznymi; polecenia wymagają drugiego zatwierdzenia | Konto współdzielone; przeglądarka z dostępem do Internetu |
| **NAD-02** | Stacja robocza | Dyspozytornia techniczna (szafa zamykana) | Projekty sterowników, firmware, konfiguracje bram | Dział Techniczny | Może zmienić logikę sterowników K1 (krytyczność dziedziczona) | Używana także do poczty i Internetu; zdalny dostęp serwisu przez TeamViewer |
| **MON-01** | Urządzenie brzegowe | Serwerownia OT | Korelacja: drzwi + ciśnienie O₂ + Δp sal; anomaly_score | Dział Techniczny / Pełnomocnik ds. cyberbezpieczeństwa | Wykrywa anomalie złożone; nie uczestniczy w sterowaniu | Nie istnieje – etap 5 |
| **MON-02** | Aktuator | Dyspozytornia techniczna, serwerownia OT | Alarm lokalny | Dział Techniczny | Alarm działa bez sieci i bez chmury | Nie istnieje – etap 5 |
| **MON-03** | Serwer / aplikacja | Serwerownia OT | Logi brokera, zapór, bram, Node-RED | Dział IT / Pełnomocnik ds. cyberbezpieczeństwa | Dowody incydentów i dane wejściowe dla AI (etap 4) | Nie istnieje – logi tylko lokalnie na urządzeniach |
| **MON-04** | Sensor | Serwerownia OT | Metadane ruchu MQTT/BACnet/Modbus | Dział IT | Widoczność ruchu wschód–zachód | Nie istnieje |
| **DMZ-01** | Usługa | Segment IDMZ | Wybrane tematy telemetrii (bez poleceń) | Dział IT | Udostępnia dane systemom IT bez dostępu do OT | Nie istnieje – systemy IT łączą się bezpośrednio z OT-01 |
| **DMZ-02** | Serwer | Segment IDMZ | Sesje serwisowe, nagrania sesji | Dział IT | Jedyna ścieżka zdalna do Z4, a przez nią do stref krytycznych | Nie istnieje – serwis łączy się TeamViewerem na EWS |
| **DMZ-03** | Serwer | Segment IDMZ | Poprawki, firmware, sygnatury | Dział IT | Integralność oprogramowania trafiającego do OT (łańcuch dostaw) | Nie istnieje |
| **DMZ-04** | Aplikacja | Segment IDMZ | Podgląd stanu technicznego dla IT i kierownictwa | Dział IT | Raportowanie | Nie istnieje |
| **NET-01** | Urządzenie sieciowe | Serwerownia IT | Reguły kanałów C-11, C-12 | Dział IT | Egzekwuje granicę z Internetem i siecią IT | — |
| **NET-02** | Urządzenie sieciowe | Serwerownia OT | Reguły kanałów C-01…C-10, C-13 | Dział IT / Dział Techniczny | Egzekwuje kanały do stref K1 | Nie istnieje – sieć płaska, routing bez filtracji |
| **NET-03** | Urządzenie sieciowe | Szafy OT | — | Dział IT | Transport ruchu stref krytycznych | Przełączniki niezarządzalne w szafach BMS |
| **NET-04** | Stacja robocza | Serwerownia OT | Konfiguracje urządzeń sieciowych | Dział IT | Konfiguruje FW-2 i przełączniki; sama nie zmienia procesu | Nie istnieje |
| **IT-01** | Aplikacja | Serwerownia IT | Dane pacjentów, harmonogram zabiegów | Dział IT | Poza zakresem projektu; opcjonalne źródło harmonogramu sal | Poza zakresem |
| **IT-02** | Stacja robocza | Cały szpital | Dokumenty, poczta | Dział IT | Główne źródło zagrożeń dla OT (phishing, ransomware) – traktowane jako niezaufane | Bezpośrednia trasa do sieci BMS |
| **EXT-01** | Usługa zewnętrzna | Internet | Dane treningowe (techniczne), model | Zespół projektowy | Używana wyłącznie do trenowania; model wdrażany offline, brak połączenia z produkcyjnym OT | Dane opuszczają organizację – dopuszczalne tylko dane techniczne, bez danych osobowych |
<!-- INWENTARYZACJA:END -->

## 5. Wnioski z inwentaryzacji

1. **Aktywa K1 to nie tylko czujniki.** Najwyższą klasę dziedziczą broker MQTT (`OT-01`), Node-RED (`OT-02`), PKI (`OT-04`), stacja inżynierska (`NAD-02`), bastion (`DMZ-02`), zapora OT (`NET-02`) i przełączniki (`NET-03`). Te elementy muszą być chronione na poziomie stref, którym służą.
2. **Ukryty kanał do strefy krytycznej.** Modem GSM dostawcy tlenu (`GAZ-08`) omija całą segmentację – trzeba go wyprowadzić ze strefy Z6 (kanał C-10).
3. **Brak uwierzytelnienia w protokołach obiektowych** (BACnet, Modbus, SNMP v2c) oznacza, że dziś każdy host w płaskiej sieci może zmienić nastawy sal (`HVK-05`, `HVK-06`) albo przełączyć agregat na OFF (`ZAS-01`). Tych protokołów nie da się łatwo naprawić, więc **izolujemy je wewnątrz stref**, a na zewnątrz wystawiamy tylko MQTT z mTLS.
4. **Najsłabsze ogniwa po stronie ludzi i narzędzi:** Node-RED bez logowania (`OT-02`), stacja inżynierska z pocztą, Internetem i TeamViewerem (`NAD-02`), wspólne konta MQTT bram.
5. **Dane też są aktywami K1/K2.** Nastawy trybów sal (`HVK-09`) zmieniają fizyczne zachowanie sali. Harmonogramy agregatów (`ZAS-05`) mają poufność 3, bo zdradzają okna bez zasilania rezerwowego.
6. **Elementów bezpieczeństwa jeszcze nie ma** (PKI, logi, IDS, bastion, IDMZ, Edge AI). Ich wdrożenie to treść kolejnych etapów projektu (issues na GitHubie).

## 6. Jak aktualizować inwentaryzację

1. Edytuj [`inwentaryzacja/aktywa.csv`](../inwentaryzacja/aktywa.csv) (Excel/Google Sheets → eksport CSV UTF-8, separator przecinek).
2. Uruchom:

   ```bash
   python3 scripts/generuj_inwentaryzacje.py
   ```

   Skrypt sprawdzi, czy klasy K1–K4 zgadzają się z regułą z § 3, i przepisze tabele w tym dokumencie.

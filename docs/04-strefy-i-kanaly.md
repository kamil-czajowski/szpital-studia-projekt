# 04. Strefy (Zones), kanały (Conduits) i granice zaufania

> Zaplecze sprawozdania [Etapu 1](../sprawozdania/etap-1-architektura.md) – podział SUC na strefy i kanały wg IEC 62443-3-2 (ZCR 3). **Strefa** to grupa aktywów o wspólnych wymaganiach bezpieczeństwa; **kanał** to jedyna dozwolona droga komunikacji między strefami, z określonymi protokołami, kierunkiem i urządzeniem, które go egzekwuje.

## 1. Kryteria podziału

1. **Krytyczność i skutek dla życia** – aktywa K1 związane z salami i tlenem nie mogą dzielić strefy z aktywami komfortowymi (dziś HVAC krytyczny i ogólny są w jednej sieci – słabość S-01).
2. **Funkcja i właściciel** – HVAC, gazy, zasilanie i kontrola dostępu mają różnych właścicieli, dostawców i serwisantów.
3. **Technologia** – protokoły bez uwierzytelnienia (BACnet, Modbus, SNMP v2c) zostają wewnątrz strefy; na zewnątrz wychodzi tylko MQTT z mTLS.
4. **Ekspozycja** – aktywa dostępne z zewnątrz (bastion, broker dla IT) trafiają do IDMZ, a nie do OT.
5. **Lokalizacja fizyczna** – strefa powinna pokrywać się z szafą/pomieszczeniem, które da się zamknąć.

## 2. Strefy

| Strefa | Nazwa | Purdue | Aktywa | Maks. krytyczność | SL-T | Uzasadnienie wydzielenia |
|---|---|---|---|---|---|---|
| **Z0** | Internet i podmioty zewnętrzne | 3 | EXT-01, serwisanci, dostawca tlenu, sieć GSM operatorów | K3 | – (niezaufana) | Poza kontrolą szpitala |
| **Z1** | IT szpitala | 3 | IT-01, IT-02 | K2 | – (poza SUC, niezaufana) | Główne źródło zagrożeń (phishing, ransomware); zarządzana przez Dział IT |
| **Z2** | IDMZ | 3 | DMZ-01…DMZ-04 | K1 (bastion) | **3** | Bufor: żaden przepływ nie przechodzi wprost z IT do OT |
| **Z3** | Usługi centralne OT | 2 | OT-01…OT-06 | K1 | **3** (FR1–FR3: 4) | Broker, Node-RED, PKI i NTP obsługują wszystkie strefy; egzekwują ACL i tożsamość dla stref SL-T 4 |
| **Z4** | Nadzór i inżynieria | 2 | NAD-01, NAD-02 | K1 (EWS) | **3** | Ludzie i narzędzia o szerokich uprawnieniach; dostęp do stref krytycznych tylko kanałem C-09 |
| **Z5** | HVAC krytyczny – blok operacyjny i izolatki | 0–2 | HVK-01…HVK-10 | K1 | **4** | Kaskada ciśnień sal – bezpośrednie zagrożenie życia; wymaganie scenariusza |
| **Z6** | Gazy medyczne – tlen | 0–2 | GAZ-01…GAZ-09 | K1 | **4** | Zasilanie tlenem pacjentów; system alarmowy jest wyrobem medycznym; wymaganie scenariusza |
| **Z7** | Zasilanie gwarantowane | 0–2 | ZAS-01…ZAS-06 | K1 | **3** | Automatyka SZR działa lokalnie i sprzętowo; sieć służy tylko do nadzoru (bez zapisu) |
| **Z8** | HVAC ogólny | 0–2 | HVO-01…HVO-03 | K3 | **2** | Komfort oddziałów i biur; wydzielony, żeby nie obniżał poziomu Z5 |
| **Z9** | Kontrola dostępu | 0–2 | KD-01…KD-03 | K2 | **3** | Chroni fizyczny dostęp do Z3, Z6, Z7; dane osobowe pracowników |
| **Z10** | Monitoring bezpieczeństwa i Edge AI | 0–2 | MON-01…MON-04 | K2 | **3** | Detekcja musi być niezależna od monitorowanych systemów i odporna na wyłączenie przez intruza |
| **Z11** | Zarządzanie siecią (OOB) | – | NET-04 (+ interfejsy zarządzania NET-01…03) | K2 | **3** | Kto zarządza siecią, ten otwiera kanały – zarządzanie poza pasmem produkcyjnym |

Uzasadnienie poziomów SL-T: [05-analiza-ryzyka-i-sl-t.md](05-analiza-ryzyka-i-sl-t.md).

## 3. Granice zaufania

| ID | Granica | Co zmienia się na granicy | Gdzie egzekwowana |
|---|---|---|---|
| TB-1 | Internet ↔ szpital | Anonimowy świat → znani użytkownicy | FW-1 (VPN z MFA) |
| TB-2 | IT ↔ IDMZ | Sieć biurowa (niezaufana dla OT) → bufor | FW-1 |
| TB-3 | IDMZ ↔ OT | Bufor → systemy sterowania | FW-2 |
| TB-4 | Usługi OT (Z3) ↔ strefy obiektowe (Z5–Z9) | Serwery → procesy fizyczne o różnych SL-T | FW-2 (segmentacja), ACL brokera |
| TB-5 | Sieć ↔ urządzenie | Urządzenie nie ufa sieci i odwrotnie – zaufanie tylko przez tożsamość kryptograficzną | mTLS (certyfikat na urządzenie), ACL |
| TB-6 | Przestrzeń publiczna ↔ pomieszczenia zamknięte | Czujniki w salach i korytarzach są dostępne fizycznie dla setek osób dziennie | Obudowy z plombą, nadzór linii, secure boot, szyfrowanie flash, kontrola dostępu Z9 |
| TB-7 | Człowiek ↔ system | Operator, chirurg na panelu sali, serwisant | Konta imienne, MFA, PIN/karta na panelu, podwójne zatwierdzanie |
| TB-8 | Łańcuch dostaw ↔ OT | Firmware, model AI, aktualizacje, modem dostawcy | Mirror w IDMZ, weryfikacja podpisów, transfer offline, likwidacja C-10 |

## 4. Diagram stref i kanałów

Strzałka pokazuje **kierunek nawiązywania połączenia**. Linia gruba = kanał SL 4, przerywana = kanał otwierany na żądanie lub do likwidacji. C-14 do sieci GSM to jedyny kanał bez IP – sam alarm, w jedną stronę.

```mermaid
flowchart TB
    classDef untrusted fill:#f1f5f9,stroke:#64748b,color:#0f172a,stroke-dasharray:5 3
    classDef sl4 fill:#fee2e2,stroke:#b91c1c,color:#0f172a,stroke-width:3px
    classDef sl3 fill:#ffedd5,stroke:#c2410c,color:#0f172a,stroke-width:2px
    classDef sl2 fill:#fef9c3,stroke:#a16207,color:#0f172a

    Z0["Z0 · Internet i podmioty zewnętrzne<br/>niezaufana"]:::untrusted
    Z1["Z1 · IT szpitala<br/>poza SUC · niezaufana"]:::untrusted
    Z2["Z2 · IDMZ<br/>SL-T 3"]:::sl3
    Z11["Z11 · Zarządzanie siecią OOB<br/>SL-T 3"]:::sl3
    Z3["Z3 · Usługi centralne OT<br/>broker · Node-RED · PKI · NTP<br/>SL-T 3 · FR1–FR3: 4"]:::sl3
    Z4["Z4 · Nadzór i inżynieria<br/>SL-T 3"]:::sl3
    Z10["Z10 · Monitoring i Edge AI<br/>SL-T 3"]:::sl3
    Z5["Z5 · HVAC krytyczny<br/>sale OR, izolatki<br/>SL-T 4"]:::sl4
    Z6["Z6 · Gazy medyczne O₂<br/>SL-T 4"]:::sl4
    Z7["Z7 · Zasilanie gwarantowane<br/>SL-T 3"]:::sl3
    Z8["Z8 · HVAC ogólny<br/>SL-T 2"]:::sl2
    Z9["Z9 · Kontrola dostępu<br/>SL-T 3"]:::sl3

    Z0 -- "C-11 · VPN + MFA → bastion" --> Z2
    Z1 -- "C-12 · HTTPS, MQTT/TLS tylko odczyt" --> Z2
    Z3 -- "C-01 · most MQTT, pull aktualizacji" --> Z2
    Z2 -. "C-01 · RDP bastion → EWS, okno serwisowe" .-> Z4
    Z4 -- "C-02 · HTTPS, SSH" --> Z3
    Z11 -- "C-13 · SSH, HTTPS, SNMPv3" --> Z3
    Z10 -- "C-08 · MQTT/mTLS tylko odczyt" --> Z3
    Z5 == "C-03 · MQTT/mTLS · SL 4" ==> Z3
    Z6 == "C-04 · MQTT/mTLS tylko publikacja · SL 4" ==> Z3
    Z7 -- "C-05 · MQTT/mTLS" --> Z3
    Z8 -- "C-06 · MQTT/mTLS" --> Z3
    Z9 -- "C-07 · MQTT/mTLS" --> Z3
    Z4 -. "C-09 · inżynieria na żądanie · SL 4" .-> Z5
    Z4 -. "C-09" .-> Z6
    Z4 -. "C-09" .-> Z7
    Z4 -. "C-09" .-> Z8
    Z6 -. "C-10 · modem GSM – do likwidacji" .-> Z0
    Z5 -- "C-14 · alarm GSM, bez IP" --> Z0
    Z6 -- "C-14" --> Z0
    Z7 -- "C-14" --> Z0
```

## 5. Kanały

| Kanał | Łączy | Inicjuje | Dozwolony ruch | Egzekwuje | SL kanału | Środki bezpieczeństwa |
|---|---|---|---|---|---|---|
| **C-01** | Z3 ↔ Z2, Z2 → Z4 | Z3 (wyjątek: bastion) | OT-01 → DMZ-01 TCP 8883 (most); OT → DMZ-03 TCP 443 (pull aktualizacji); DMZ-02 → NAD-02 TCP 3389 tylko w oknie serwisowym | FW-2 | 3 | Most tylko wychodzący, bez tematów `cmd` i `kd`; zero ruchu inicjowanego z IT; nagrywanie sesji bastionu |
| **C-02** | Z4 ↔ Z3 | Z4 | NAD-01 → OT-02 TCP 443; NAD-02 → serwery Z3 TCP 22; Z4 → OT-05 UDP 123; Z4 → OT-04 TCP 80 (CRL) | FW-2 | 3 | Konta imienne + MFA do dashboardu i SSH; podwójne zatwierdzanie poleceń krytycznych w OT-02 |
| **C-03** | Z5 ↔ Z3 | **Z5** | HVK-08 → OT-01 TCP 8883; HVK-08 → OT-05 UDP 123; HVK-08 → MON-03 TCP 6514 | FW-2 + ACL brokera | **4** | mTLS (klucz w sprzęcie bramy), ACL z § 6 dokumentu 02, polecenia tylko w sesji zestawionej przez bramę, walidacja zakresów nastaw w bramie, numer sekwencyjny i znacznik czasu (anty-replay), limit częstości poleceń |
| **C-04** | Z6 ↔ Z3 | **Z6** | GAZ-05, GAZ-06, GAZ-07 → OT-01 TCP 8883; → OT-05 UDP 123; → MON-03 TCP 6514 | FW-2 + ACL brokera | **4** | mTLS, **tylko publikacja** (żadnej subskrypcji `cmd`), ESP32-S3 z secure boot i szyfrowaniem flash, Ethernet zamiast Wi-Fi |
| **C-05** | Z7 ↔ Z3 | Z7 | ZAS-04 → OT-01 TCP 8883; NTP; syslog | FW-2 + ACL | 3 | mTLS; brama czyta Modbus wyłącznie funkcjami 3/4 i SNMPv3 (authPriv) |
| **C-06** | Z8 ↔ Z3 | Z8 | HVO-03 → OT-01 TCP 8883; NTP; syslog | FW-2 + ACL | 2 | mTLS; osobna tożsamość – koniec z kontem współdzielonym z GW-HVK |
| **C-07** | Z9 ↔ Z3 | Z9 | KD-03 → OT-01 TCP 8883; NTP; syslog | FW-2 + ACL | 3 | mTLS; w MQTT tylko identyfikator drzwi i stan, bez danych osobowych |
| **C-08** | Z10 ↔ Z3 | Z10 | MON-01 → OT-01 TCP 8883 (subskrypcja RO, publikacja `ai`); logi z Z3 → MON-03 TCP 6514; kopia ruchu (SPAN) → MON-04 jednokierunkowo | FW-2 + ACL | 3 | Strażnik nie ma uprawnień `cmd`; sensor IDS bez adresu IP na interfejsie nasłuchu |
| **C-09** | Z4 → Z5, Z6, Z7, Z8 | Z4 | NAD-02 → sterowniki i bramy: UDP 47808 (BACnet/IP), TCP 502 (Modbus), TCP 22/443 (bramy) | FW-2 | **4** (do Z5/Z6) | **Domyślnie wyłączony.** Włączany na okno serwisowe (maks. 4 h) po podwójnym zatwierdzeniu, tylko z adresu NAD-02, z pełnym logowaniem; alternatywnie laptop serwisowy podłączany fizycznie w strefie |
| **C-10** | Z6 → Z0 (dostawca tlenu) | Z6 | Stan obecny: modem GSM w sieci Z6. **Docelowo:** modem odłączony od sieci Z6; poziom LOX trafia mostem do DMZ-01, a dostawca pobiera go przez API w IDMZ (HTTPS z certyfikatem klienta) | FW-1, FW-2 | 3 | Likwidacja ukrytego kanału; jeśli dostawca wymaga własnej telemetrii – osobny czujnik dostawcy bez połączenia z siecią szpitala |
| **C-11** | Z0 → Z2 | Z0 | VPN (IPsec/SSL) z MFA kończony na FW-1 → wyłącznie DMZ-02 TCP 443 | FW-1 | 3 | Konta imienne serwisantów, dostęp czasowy po zgłoszeniu, nagrywanie sesji |
| **C-12** | Z1 → Z2 | Z1 | IT-02 → DMZ-04 TCP 443; konsumenci IT → DMZ-01 TCP 8883 (tylko subskrypcja) | FW-1 | 3 | Dane wyłącznie do odczytu; brak trasy z Z1 do OT |
| **C-13** | Z11 → urządzenia sieciowe | Z11 | NET-04 → interfejsy zarządzania NET-02, NET-03: TCP 22, TCP 443, UDP 161 (SNMPv3) | FW-2 (interfejs zarządzania) | 3 | Osobny VLAN zarządzania, konta imienne, kopie konfiguracji |
| **C-14** | Z5, Z6, Z7 → Z0 (sieć GSM → dyżurni DT) | Z5, Z6, Z7 | HVK-10, GAZ-09, ZAS-06: SMS i połączenie głosowe do stałej listy numerów; **bez IP i bez transmisji danych** | Brak połączenia modułu z LAN strefy (wejścia stykowe), SIM bez danych | **4** (konstrukcyjnie) | **Zapasowa ścieżka alarmowa** – działa przy awarii LAN, FW-2 i brokera. Tylko wychodzący: przychodzące SMS i połączenia ignorowane, konfiguracja tylko lokalnie; dual-SIM (2 operatorów), codzienny SMS testowy, zasilanie z UPS + akumulator |

Reguła SL kanału: kanał musi spełniać **najwyższy SL-T ze stref, które łączy** – dlatego C-03, C-04 i C-09 mają SL 4, mimo że strefy Z3 i Z4 mają SL-T 3. C-14 spełnia SL 4 konstrukcyjnie: moduł GSM dostaje alarm stykami i nie ma połączenia z siecią strefy, więc z sieci GSM nie da się do niej dotrzeć (jak w diodzie danych).

## 6. Przepływy zabronione (jawnie)

| ID | Zakaz | Dlaczego |
|---|---|---|
| X-01 | Jakikolwiek ruch z Z1 (IT) bezpośrednio do Z3–Z11 | Ransomware z sieci biurowej to najbardziej prawdopodobny scenariusz ataku |
| X-02 | Jakikolwiek ruch z Internetu poza C-11 | Brak wystawionych usług OT |
| X-03 | Wyjście do Internetu ze stref OT (Z3–Z11), także przez modemy i routery komórkowe | Brak kanału C2 i eksfiltracji; aktualizacje tylko przez mirror DMZ-03. Jedyny wyjątek to C-14 – SMS i połączenie głosowe, bez transmisji danych |
| X-04 | Połączenia nawiązywane **do** Z5 i Z6 (poza C-09 w oknie serwisowym) | Strefy krytyczne same decydują, z kim rozmawiają |
| X-05 | Ruch bezpośredni między strefami obiektowymi (Z5 ↔ Z6 ↔ Z7 ↔ Z8 ↔ Z9) | Wymiana danych wyłącznie przez broker i ACL |
| X-06 | BACnet, Modbus, SNMP przez granicę strefy (poza C-09) | Protokoły bez uwierzytelnienia nie opuszczają strefy |
| X-07 | Wi-Fi w Z5 i Z6 | Zagłuszanie i ataki deauth to tani DoS na urządzenia krytyczne |
| X-08 | Polecenia (`cmd`) do Z6 i Z7 | Te strefy są w sieci tylko do odczytu |

# 03. Mapowanie na model Purdue (poziomy 0–3)

> Zaplecze sprawozdania [Etapu 1](../sprawozdania/etap-1-architektura.md) – rozmieszczenie aktywów z [inwentaryzacji](01-inwentaryzacja-aktywow.md) na poziomach modelu Purdue w wersji z zajęć: 3 – DMZ i sieć biurowa (IT), 2 – nadzór (OT), 1 – sterowanie podstawowe, 0 – proces fizyczny. Model Purdue mówi, **na jakim poziomie działa aktywo**; podział na strefy ([04](04-strefy-i-kanaly.md)) mówi, **z kim dzieli wymagania bezpieczeństwa**. To dwie różne osie – np. strefa Z5 obejmuje poziomy 0–2.

## 1. Diagram

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 820}}}%%
flowchart TB
    classDef l3 fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef dmz fill:#ffedd5,stroke:#c2410c,color:#0f172a
    classDef l2 fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef l1 fill:#ede9fe,stroke:#6d28d9,color:#0f172a
    classDef l0 fill:#fee2e2,stroke:#b91c1c,color:#0f172a
    classDef fw fill:#0f172a,stroke:#020617,color:#ffffff

    L3IT["<b>Poziom 3 – sieć biurowa (IT) i Internet · Z0, Z1</b><br/>IT-01 HIS · IT-02 stacje robocze · EXT-01 Edge Impulse · serwisanci zewnętrzni · dostawca tlenu"]:::l3
    FW1{{"FW-1 · NET-01"}}:::fw
    L3DMZ["<b>Poziom 3 – IDMZ · Z2</b><br/>DMZ-01 broker tylko-do-odczytu · DMZ-02 bastion<br/>DMZ-03 mirror aktualizacji · DMZ-04 dashboard RO"]:::dmz
    FW2{{"FW-2 · NET-02 · granica IT/OT"}}:::fw
    L2["<b>Poziom 2 – Nadzór (OT) · Z3, Z4, Z10 oraz bramy stref</b><br/>OT-01 broker MQTT · OT-02 Node-RED/BMS · OT-03 historian · OT-04 PKI · OT-05 NTP · OT-06 kopie zapasowe<br/>NAD-01 stacje operatorskie · NAD-02 stacja inżynierska · KD-03 serwer KD<br/>bramy MQTT: HVK-08 · GAZ-07 · ZAS-04 · HVO-03 · MON-01 Strażnik Edge AI · MON-03 SIEM · MON-04 IDS"]:::l2
    L1["<b>Poziom 1 – Sterowanie podstawowe · Z5–Z9</b><br/>HVK-05/06 sterowniki sal i AHU · HVK-07 panele sal (HMI) · GAZ-04 panele alarmowe O₂<br/>ZAS-01/02/03 agregaty, SZR, UPS · HVO-01 DDC HVAC ogólny · KD-01 kontrolery KD<br/>HVK-10 · GAZ-09 · ZAS-06 moduły alarmowe GSM (bez IP)"]:::l1
    L0["<b>Poziom 0 – Proces fizyczny · Z5–Z10</b><br/>HVK-01…04 czujniki Δp, przepustnice, wentylatory · GAZ-01/02/03 VIE, rampy, przetworniki<br/>GAZ-05/06 węzły IoT ESP32 · HVO-02 czujniki HVAC ogólnego · KD-02 kontaktrony · MON-02 sygnalizator"]:::l0

    L3IT --- FW1
    FW1 --- L3DMZ
    L3DMZ --- FW2
    FW2 ---|"segmentacja stref, kanały C-02…C-08"| L2
    L2 ---|"wewnątrz stref: BACnet, Modbus"| L1
    L1 ---|"4–20 mA, 0–10 V, RS-485"| L0
    L0 -. "P-01: ESP32 → broker, kanał C-04" .-> L2
    L0 -. "P-03: kontaktron → Strażnik, przewód" .-> L2
    L1 -. "P-05: alarm SMS przez GSM, kanał C-14" .-> L3IT
```

Kolory oznaczają poziomy; krytyczność poszczególnych aktywów jest w [inwentaryzacji](01-inwentaryzacja-aktywow.md), a odstępstwa P-01…P-05 opisuje § 3.

## 2. Tabela mapowania

| Poziom | Funkcja | Aktywa | Strefy |
|---|---|---|---|
| 3 | IT: sieć biurowa, IDMZ (bufor IT/OT), dostęp z Internetu | IT-01, IT-02, DMZ-01…DMZ-04, EXT-01, serwisanci, dostawca tlenu | Z0, Z1, Z2 |
| 2 | Nadzór OT: broker, logika BMS, historia, tożsamość, czas, stacje operatorskie i inżynierska, bramy protokołów, monitoring | OT-01…OT-06, NAD-01, NAD-02, KD-03, HVK-08, GAZ-07, ZAS-04, HVO-03, MON-01, MON-03, MON-04 | Z3, Z4, Z5–Z10 |
| 1 | Sterowanie podstawowe: DDC/PLC, panele sal (HMI), panele alarmowe, sterowniki agregatów, moduły alarmowe GSM | HVK-05, HVK-06, HVK-07, HVK-09, HVK-10, GAZ-04, GAZ-08, GAZ-09, ZAS-01…ZAS-03, ZAS-06, HVO-01, KD-01 | Z5, Z6, Z7, Z8, Z9 |
| 0 | Proces fizyczny: czujniki, elementy wykonawcze, węzły IoT | HVK-01…HVK-04, GAZ-01…GAZ-03, GAZ-05, GAZ-06, HVO-02, KD-02, MON-02 | Z5, Z6, Z8, Z9, Z10 |
| – | Infrastruktura sieciowa (granice poziomów) | NET-01…NET-04 | granice, Z11 |

W pełnym modelu Purdue są jeszcze poziomy 4–5 i strefa 3.5 (IDMZ). Na zajęciach poziom 3 obejmuje całą stronę IT, dlatego serwery OT (broker, Node-RED, historian), które w pełnym modelu byłyby na poziomie 3, są u nas na poziomie 2. Panele sal (HMI) i węzły ESP32 umieszczamy tak jak w przykładzie z zajęć: panel HMI na poziomie 1, czujnik ESP32 na poziomie 0.

## 3. Zasada komunikacji i odstępstwa

Zasada: **ruch tylko między sąsiednimi poziomami**, a granica IT/OT (poziom 3 ↔ 2) prowadzi wyłącznie przez IDMZ i zaporę FW-2. Odstępstwa są świadome i opisane:

| ID | Odstępstwo | Uzasadnienie | Środek kompensujący |
|---|---|---|---|
| P-01 | Węzły IoT ESP32 (L0) publikują bezpośrednio do brokera (L2), z pominięciem L1 | IIoT spłaszcza model Purdue: czujnik i komunikacja IP są w jednym urządzeniu | Kanał C-04: tylko port 8883 do OT-01, mTLS, ACL tylko publikacji we własnej gałęzi |
| P-02 | Bastion w IDMZ (L3) nawiązuje połączenie ze stacją inżynierską (L2) – jedyny ruch inicjowany z poziomu 3 do OT | Serwis zdalny musi dotrzeć do narzędzi inżynierskich | Tylko RDP do NAD-02, sesja zatwierdzana i nagrywana, kanał zamknięty poza oknem serwisowym |
| P-03 | Kontaktron (L0) podłączony przewodem do Strażnika (L2) | Wykrycie otwarcia drzwi serwerowni nie może zależeć od sieci, którą intruz może wyłączyć | Połączenie fizyczne, nadzór linii (rezystor EOL) |
| P-04 | Model AI powstaje w chmurze (Internet, L3) i trafia do urządzeń L0/L2 | Edge Impulse jest narzędziem treningowym | Transfer offline przez EWS (USB), podpisany firmware, brak połączenia sieciowego z Internetu do OT |
| P-05 | Moduły GSM (L1) wysyłają alarmy wprost do sieci komórkowej (Z0), z pominięciem L2, IDMZ i zapór | Alarm krytyczny musi dotrzeć do dyżurnych także przy awarii sieci OT, zapór i brokera | Kanał C-14: brak IP i wpięcia w LAN, alarm tylko stykami (jednokierunkowo), SMS i połączenie do stałej listy numerów, przychodzące ignorowane, konfiguracja lokalna |

## 4. Obserwacje

- **Poziom 2 jest rozproszony po strefach.** Bramy protokołów stoją fizycznie w strefach obiektowych, bo tłumaczą protokoły bez uwierzytelnienia (BACnet, Modbus) na MQTT z mTLS – niezabezpieczony protokół nie opuszcza strefy.
- **Lokalne pętle regulacji kończą się na L1.** Utrata L2 (np. ransomware na serwerach) zabiera nadzór, ale nie zatrzymuje regulacji ciśnień ani alarmów gazowych.
- **Strażnik Edge AI jest na L2, nie w chmurze.** Dzięki temu detekcja i lokalny alarm działają bez Internetu – wymaganie etapu 5.

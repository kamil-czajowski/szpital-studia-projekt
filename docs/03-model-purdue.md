# 03. Mapowanie na uproszczony model Purdue

> Zaplecze sprawozdania [Etapu 1](../sprawozdania/etap-1-architektura.md) – rozmieszczenie aktywów z [inwentaryzacji](01-inwentaryzacja-aktywow.md) na poziomach modelu Purdue. Model Purdue mówi, **na jakim poziomie działa aktywo**; podział na strefy ([04](04-strefy-i-kanaly.md)) mówi, **z kim dzieli wymagania bezpieczeństwa**. To dwie różne osie – np. poziom 2 występuje w kilku strefach.

## 1. Diagram

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 640}}}%%
flowchart TB
    classDef l5 fill:#f1f5f9,stroke:#64748b,color:#0f172a
    classDef l4 fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef l35 fill:#ffedd5,stroke:#c2410c,color:#0f172a
    classDef l3 fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef l2 fill:#ede9fe,stroke:#6d28d9,color:#0f172a
    classDef l1 fill:#fee2e2,stroke:#b91c1c,color:#0f172a
    classDef l0 fill:#fecaca,stroke:#991b1b,color:#0f172a
    classDef fw fill:#0f172a,stroke:#020617,color:#ffffff

    L5["<b>Poziom 5 – Internet i chmura · Z0</b><br/>EXT-01 Edge Impulse · serwisanci zewnętrzni · dostawca tlenu"]:::l5
    L4["<b>Poziom 4 – IT szpitala · Z1</b><br/>IT-01 HIS · IT-02 stacje robocze i sieć biurowa"]:::l4
    FW1{{"FW-1 · NET-01"}}:::fw
    L35["<b>Poziom 3.5 – IDMZ · Z2</b><br/>DMZ-01 broker tylko-do-odczytu · DMZ-02 bastion<br/>DMZ-03 mirror aktualizacji · DMZ-04 dashboard RO"]:::l35
    FW2{{"FW-2 · NET-02"}}:::fw
    L3["<b>Poziom 3 – Operacje obiektu · Z3, Z9, Z10</b><br/>OT-01 broker MQTT · OT-02 Node-RED/BMS · OT-03 historian · OT-04 PKI<br/>OT-05 NTP · OT-06 kopie zapasowe · KD-03 serwer KD · MON-03 SIEM · MON-04 IDS"]:::l3
    L2["<b>Poziom 2 – Nadzór · Z4 oraz bramy i HMI stref</b><br/>NAD-01 stacje operatorskie · NAD-02 stacja inżynierska · HVK-07 panele sal<br/>bramy MQTT: HVK-08 · GAZ-07 · ZAS-04 · HVO-03 · MON-01 Strażnik Edge AI"]:::l2
    L1["<b>Poziom 1 – Sterowanie podstawowe · Z5–Z9</b><br/>HVK-05/06 sterowniki sal i AHU · GAZ-04 panele alarmowe O₂ · GAZ-05/06 węzły IoT ESP32<br/>ZAS-01/02/03 agregaty, SZR, UPS · HVO-01 DDC HVAC ogólny · KD-01 kontrolery KD"]:::l1
    L0["<b>Poziom 0 – Proces fizyczny · Z5–Z10</b><br/>HVK-01…04 czujniki Δp, przepustnice, wentylatory · GAZ-01/02/03 VIE, rampy, przetworniki<br/>HVO-02 czujniki HVAC ogólnego · KD-02 kontaktrony · MON-02 sygnalizator"]:::l0

    L5 --- FW1
    L4 --- FW1
    FW1 --- L35
    L35 --- FW2
    FW2 --- L3
    L3 ---|"FW-2: segmentacja stref, kanały C-02…C-08"| L2
    L2 ---|"wewnątrz stref: BACnet, Modbus, 4–20 mA"| L1
    L1 --- L0
    L0 -. "P-03: kontaktron → Strażnik, przewód" .-> L2
    L1 -. "P-01: IoT ESP32 → broker, kanał C-04" .-> L3
```

Kolory oznaczają poziomy; krytyczność poszczególnych aktywów jest w [inwentaryzacji](01-inwentaryzacja-aktywow.md), a odstępstwa P-01…P-04 opisuje § 3.

## 2. Tabela mapowania

| Poziom | Funkcja | Aktywa | Strefy |
|---|---|---|---|
| 5 | Internet, chmura, podmioty zewnętrzne | EXT-01, serwisanci, dostawca tlenu | Z0 |
| 4 | Systemy biznesowe szpitala | IT-01, IT-02 | Z1 |
| 3.5 | Bufor IT/OT – brak bezpośredniego ruchu L4 ↔ L3 | DMZ-01…DMZ-04 | Z2 |
| 3 | Usługi obiektu: integracja, historia, tożsamość, czas, logi | OT-01…OT-06, KD-03, MON-03, MON-04 | Z3, Z9, Z10 |
| 2 | Nadzór: HMI, bramy protokołów, stacje operatorskie i inżynierska, Edge AI | NAD-01, NAD-02, HVK-07, HVK-08, GAZ-07, ZAS-04, HVO-03, MON-01 | Z4, Z5, Z6, Z7, Z8, Z10 |
| 1 | Sterowanie podstawowe: DDC/PLC, panele alarmowe, sterowniki agregatów, węzły IIoT | HVK-05, HVK-06, HVK-09, GAZ-04, GAZ-05, GAZ-06, GAZ-08, ZAS-01…ZAS-03, HVO-01, KD-01 | Z5, Z6, Z7, Z8, Z9 |
| 0 | Proces fizyczny: czujniki i elementy wykonawcze | HVK-01…HVK-04, GAZ-01…GAZ-03, HVO-02, KD-02, MON-02 | Z5, Z6, Z8, Z9, Z10 |
| – | Infrastruktura sieciowa (granice poziomów) | NET-01…NET-04 | granice, Z11 |

## 3. Zasada komunikacji i odstępstwa

Zasada: **ruch tylko między sąsiednimi poziomami**, a każde przejście przez granicę 4/3.5/3 odbywa się przez zaporę. Odstępstwa są świadome i opisane:

| ID | Odstępstwo | Uzasadnienie | Środek kompensujący |
|---|---|---|---|
| P-01 | Węzły IoT ESP32 (L1) publikują bezpośrednio do brokera (L3), z pominięciem L2 | IIoT spłaszcza model Purdue: czujnik i komunikacja IP są w jednym urządzeniu | Kanał C-04: tylko port 8883 do OT-01, mTLS, ACL tylko publikacji we własnej gałęzi |
| P-02 | Bastion (L3.5) łączy się ze stacją inżynierską (L2) | Serwis zdalny musi dotrzeć do narzędzi inżynierskich | Tylko RDP do NAD-02, sesja zatwierdzana i nagrywana, kanał zamknięty poza oknem serwisowym |
| P-03 | Kontaktron (L0) podłączony przewodem do Strażnika (L2) | Wykrycie otwarcia drzwi serwerowni nie może zależeć od sieci, którą intruz może wyłączyć | Połączenie fizyczne, nadzór linii (rezystor EOL) |
| P-04 | Model AI powstaje w chmurze (L5) i trafia do urządzeń L1/L2 | Edge Impulse jest narzędziem treningowym | Transfer offline przez EWS (USB), podpisany firmware, brak połączenia sieciowego L5 → L0–L3 |

## 4. Obserwacje

- **Poziom 2 jest rozproszony po strefach.** Bramy protokołów stoją fizycznie w strefach obiektowych, bo tłumaczą protokoły bez uwierzytelnienia (BACnet, Modbus) na MQTT z mTLS – niezabezpieczony protokół nie opuszcza strefy.
- **Lokalne pętle regulacji kończą się na L1.** Utrata L2–L3 (np. ransomware na serwerach) zabiera nadzór, ale nie zatrzymuje regulacji ciśnień ani alarmów gazowych.
- **Strażnik Edge AI jest na L2, nie w chmurze.** Dzięki temu detekcja i lokalny alarm działają bez Internetu – wymaganie etapu 5.

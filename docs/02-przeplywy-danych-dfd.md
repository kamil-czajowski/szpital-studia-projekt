# 02. Przepływy danych (Data Flow Diagram)

> Mapa tego, **kto z kim rozmawia, czym i po co**. DFD jest bazą dla podziału na strefy i kanały ([Etap 1](../sprawozdania/etap-1-architektura.md)), reguł ACL (spotkanie 2) i analizy STRIDE (spotkanie 3) – STRIDE robi się per przepływ i per element DFD.

## 1. Notacja

| Kształt | Znaczenie |
|---|---|
| Prostokąt szary | Encja zewnętrzna (człowiek lub system spoza SUC) |
| Koło / zaokrąglony | Proces (urządzenie lub aplikacja przetwarzająca dane) |
| Walec | Magazyn danych |
| Ramka przerywana | **Granica zaufania** – zmiana poziomu zaufania; każdy przepływ ją przecinający musi przejść przez kanał (conduit) |
| Etykieta `F-xx` | Przepływ opisany w tabeli w § 4 |

## 2. Diagram kontekstowy (poziom 0)

```mermaid
flowchart LR
    classDef ext fill:#f1f5f9,stroke:#475569,color:#0f172a
    classDef sys fill:#dbeafe,stroke:#1d4ed8,color:#0f172a,stroke-width:2px

    KLIN["Personel bloku operacyjnego<br/>i oddziałów"]:::ext
    OPER["Dyspozytor techniczny<br/>(operator BMS)"]:::ext
    SERW["Serwisanci zewnętrzni<br/>(BMS, gazy, agregaty)"]:::ext
    DOST["Dostawca tlenu"]:::ext
    IT["Sieć IT szpitala / HIS"]:::ext
    DEV["Zespół AI + Edge Impulse<br/>(środowisko deweloperskie)"]:::ext
    PROC["Proces fizyczny:<br/>powietrze sal, sieć O₂, zasilanie"]:::ext

    SYS(("System Smart-Med<br/>BMS + gazy + zasilanie<br/>+ monitoring AI")):::sys

    PROC -- "pomiary" --> SYS
    SYS -- "sterowanie HVAC" --> PROC
    KLIN -- "tryb sali z panelu" --> SYS
    SYS -- "alarmy lokalne" --> KLIN
    OPER <-- "nadzór, polecenia, alarmy" --> SYS
    SERW -- "zdalny serwis przez bastion" --> SYS
    SYS -- "poziom zbiornika LOX" --> DOST
    SYS -- "telemetria tylko do odczytu" --> IT
    DEV -- "model TinyML (offline)" --> SYS
```

## 3. Diagram przepływów (poziom 1) z granicami zaufania

```mermaid
flowchart LR
    classDef ext fill:#f1f5f9,stroke:#475569,color:#0f172a
    classDef proc fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef store fill:#fef3c7,stroke:#b45309,color:#0f172a
    classDef crit fill:#fee2e2,stroke:#b91c1c,color:#0f172a
    classDef legacy fill:#fde68a,stroke:#92400e,color:#0f172a,stroke-dasharray:4 3

    SERW["Serwisant zewnętrzny"]:::ext
    ITU["Użytkownicy IT"]:::ext
    DOST["Dostawca tlenu"]:::ext
    DEV["Edge Impulse<br/>(trening, poza OT)"]:::ext

    subgraph B2["Granica zaufania: IDMZ – Z2"]
        BAST(("Bastion<br/>DMZ-02")):::proc
        BRD(("Broker RO<br/>DMZ-01")):::proc
    end

    subgraph B3["Granica zaufania: OT – Z3 i Z4"]
        BROKER(("Broker MQTT<br/>OT-01")):::proc
        NR(("Node-RED / BMS<br/>OT-02")):::proc
        HIST[("Historian<br/>OT-03")]:::store
        CA[("PKI / CA<br/>OT-04")]:::store
        OPER["Operator BMS<br/>NAD-01"]:::ext
        EWS(("Stacja inżynierska<br/>NAD-02")):::proc
    end

    subgraph B5["Granica zaufania: HVAC krytyczny – Z5 – SL-T 4"]
        SENS5["Czujniki Δp, przepustnice,<br/>wentylatory HVK-01/03/04"]:::crit
        CTRL(("Sterowniki sal i AHU<br/>HVK-05/06")):::crit
        PANEL["Panel sali<br/>HVK-07"]:::crit
        GWH(("Brama GW-HVK<br/>HVK-08")):::crit
    end

    subgraph B6["Granica zaufania: Gazy medyczne – Z6 – SL-T 4"]
        PT["VIE, rampy, przetworniki<br/>GAZ-01/02/03"]:::crit
        ALARM(("Panele alarmowe<br/>GAZ-04")):::crit
        IOT(("Węzły IoT ESP32<br/>GAZ-05/06")):::crit
        GWG(("Brama GW-GAZ<br/>GAZ-07")):::crit
        MODEM["Modem GSM<br/>GAZ-08 – stan obecny"]:::legacy
    end

    subgraph B7["Granica zaufania: Zasilanie – Z7"]
        PWR["Agregaty, SZR, UPS<br/>ZAS-01/02/03"]:::proc
        GWZ(("Brama GW-ZAS<br/>ZAS-04")):::proc
    end

    subgraph B9["Granica zaufania: Kontrola dostępu – Z9"]
        DOOR["Kontaktrony drzwi<br/>KD-02"]:::proc
        KDS(("Kontrolery i serwer KD<br/>KD-01/03")):::proc
    end

    subgraph B10["Granica zaufania: Monitoring i Edge AI – Z10"]
        GUARD(("Strażnik Edge AI<br/>MON-01")):::proc
        SIREN["Sygnalizator<br/>MON-02"]:::proc
        SIEM[("Logi / SIEM<br/>MON-03")]:::store
    end

    SENS5 <-- "F-01" --> CTRL
    PANEL <-- "F-05" --> CTRL
    CTRL <-- "F-02" --> GWH
    GWH -- "F-03 telemetria" --> BROKER
    BROKER -- "F-04 polecenia" --> GWH

    PT -- "F-06" --> ALARM
    ALARM -- "F-07" --> GWG
    GWG -- "F-08" --> BROKER
    IOT -- "F-08" --> BROKER
    PT -. "F-09" .-> MODEM
    MODEM -. "F-09 GSM" .-> DOST

    PWR -- "F-10" --> GWZ
    GWZ -- "F-10" --> BROKER

    DOOR -- "F-11" --> KDS
    KDS -- "F-11" --> BROKER
    DOOR -- "F-12 przewód" --> GUARD

    BROKER -- "F-13 tylko odczyt" --> GUARD
    GUARD -- "F-14 alarm" --> SIREN
    GUARD -- "F-14 anomaly_score" --> BROKER

    BROKER <-- "F-15" --> NR
    NR -- "F-16" --> HIST
    OPER -- "F-17" --> NR
    EWS -. "F-18 na żądanie" .-> CTRL
    BROKER -- "F-19 most RO" --> BRD
    ITU -- "F-20" --> BRD
    SERW -- "F-21 VPN + MFA" --> BAST
    BAST -- "F-21" --> EWS
    BROKER -- "F-22 logi" --> SIEM
    CA -- "F-23 certyfikaty" --> EWS
    DEV -. "F-24 model offline" .-> EWS
    EWS -. "F-24 firmware USB" .-> IOT

    style B2 fill:#fff7ed,stroke:#ea580c,stroke-width:2px,stroke-dasharray:8 4
    style B3 fill:#eff6ff,stroke:#2563eb,stroke-width:2px,stroke-dasharray:8 4
    style B5 fill:#fef2f2,stroke:#dc2626,stroke-width:3px,stroke-dasharray:8 4
    style B6 fill:#fef2f2,stroke:#dc2626,stroke-width:3px,stroke-dasharray:8 4
    style B7 fill:#fffbeb,stroke:#d97706,stroke-width:2px,stroke-dasharray:8 4
    style B9 fill:#f8fafc,stroke:#64748b,stroke-width:2px,stroke-dasharray:8 4
    style B10 fill:#f0fdf4,stroke:#16a34a,stroke-width:2px,stroke-dasharray:8 4
```

Na diagramie pominięto, dla czytelności, przepływy F-25 (NTP), F-26 (aktualizacje) i F-27 (zapasowe alarmy GSM) – są w tabeli.

## 4. Tabela przepływów

Kolumna „Kanał” wskazuje conduit z [04-strefy-i-kanaly.md](04-strefy-i-kanaly.md). Przepływy oznaczone „wewn.” nie przecinają granicy strefy.

| ID | Źródło → cel | Dane | Protokół / port | Częstość | Kanał | Wymaganie kluczowe |
|---|---|---|---|---|---|---|
| F-01 | Czujniki Δp, siłowniki, falowniki ↔ sterowniki sal i AHU | Δp, przepływ, pozycje, prędkości | 4–20 mA, 0–10 V, BACnet MS/TP, Modbus RTU | ciągły | wewn. Z5 | Dostępność, integralność; ochrona fizyczna |
| F-02 | Sterowniki ↔ GW-HVK | Odczyt wartości; zapis tylko obiektów trybu/nastaw | BACnet/IP UDP 47808 | 5 s | wewn. Z5 | Brama zapisuje wyłącznie białą listę obiektów i zakresów |
| F-03 | GW-HVK → broker | Telemetria Z5 | MQTT/TLS 8883 (mTLS), QoS 1 | 5 s | C-03 | Integralność, uwierzytelnienie urządzenia |
| F-04 | Broker → GW-HVK | Polecenia trybu sali i nastaw (po podwójnym zatwierdzeniu) | MQTT/TLS 8883 w sesji zestawionej przez bramę | zdarzeniowo | C-03 | Autoryzacja, podwójne zatwierdzenie, walidacja zakresu, numer sekwencyjny |
| F-05 | Panel sali ↔ sterownik sali | Odczyt parametrów, zmiana trybu w zakresie | BACnet/IP | zdarzeniowo | wewn. Z5 | Kod PIN / karta personelu na panelu |
| F-06 | VIE, rampy, przetworniki → panele alarmowe | Ciśnienia, poziomy, stany ramp | 4–20 mA, styki | ciągły | wewn. Z6 | Niezależność od sieci (ISO 7396-1) |
| F-07 | Panele alarmowe → GW-GAZ | Alarmy, ciśnienia | Modbus TCP 502, tylko FC 3/4 (odczyt) | 2 s | wewn. Z6 | Zakaz zapisu (FC 5/6/15/16) – filtr DPI |
| F-08 | GW-GAZ, węzły IoT → broker | Telemetria O₂, alarmy, `anomaly_score` | MQTT/TLS 8883 (mTLS), tylko publikacja | 1–2 s | C-04 | Integralność, dostępność, brak ścieżki poleceń |
| F-09 | VIE → modem GSM → dostawca | Poziom LOX | GSM/LTE, protokół dostawcy | co godzinę | C-10 | **Stan obecny niekontrolowany** – docelowo przez IDMZ |
| F-10 | Agregaty, SZR, UPS → GW-ZAS → broker | Stany, obciążenie, paliwo, autonomia UPS | Modbus TCP (FC 3/4), SNMPv3 → MQTT/TLS 8883 | 5 s | C-05 | Tylko odczyt; integralność telemetrii |
| F-11 | Kontaktrony → kontrolery i serwer KD → broker | Zdarzenia drzwi (bez danych osobowych w MQTT) | wejście cyfrowe, TCP producenta, MQTT/TLS 8883 | zdarzeniowo | C-07 | Minimalizacja danych (RODO) |
| F-12 | Kontaktron drzwi serwerowni → Strażnik | Stan drzwi | przewód, wejście cyfrowe | ciągły | fizyczny | Niezależność od sieci; nadzór linii (EOL) |
| F-13 | Broker → Strażnik | Telemetria Δp, ciśnienie O₂, zdarzenia drzwi | MQTT/TLS 8883, subskrypcja tylko-do-odczytu | 1–5 s | C-08 | Strażnik nie może publikować poleceń |
| F-14 | Strażnik → sygnalizator, broker | Alarm lokalny, `anomaly_score` | GPIO / przekaźnik; MQTT/TLS | zdarzeniowo | C-08 | Alarm działa bez sieci i chmury |
| F-15 | Broker ↔ Node-RED | Telemetria, polecenia | MQTT/TLS 8883 (mTLS) | ciągły | wewn. Z3 | Node-RED jedynym wydawcą poleceń |
| F-16 | Node-RED → historian | Szeregi czasowe | HTTPS 8086 | 5 s | wewn. Z3 | Integralność danych treningowych AI |
| F-17 | Operator → Node-RED | Dashboard, zlecenia i zatwierdzenia zmian | HTTPS 443 (konta imienne + MFA) | zdarzeniowo | C-02 | Rozliczalność (kto zlecił, kto zatwierdził) |
| F-18 | EWS → sterowniki i bramy Z5–Z8 | Programy, konfiguracje, firmware | BACnet/IP, Modbus TCP, SSH 22 | na żądanie | C-09 | Kanał domyślnie zamknięty; okno serwisowe |
| F-19 | Broker OT → broker DMZ | Wybrane tematy telemetrii | MQTT/TLS 8883, most inicjowany z OT | ciągły | C-01 | Tylko wyjście z OT; bez poleceń i zdarzeń KD |
| F-20 | Użytkownicy IT → DMZ | Podgląd telemetrii, dashboard | HTTPS 443, MQTT/TLS 8883 (subskrypcja) | zdarzeniowo | C-12 | IT nigdy nie łączy się bezpośrednio z OT |
| F-21 | Serwisant → VPN → bastion → EWS | Sesja serwisowa | VPN z MFA, HTTPS 443, RDP 3389 | na żądanie | C-11, C-01 | Zatwierdzenie, limit czasu, nagrywanie sesji |
| F-22 | Komponenty OT → SIEM | Logi bezpieczeństwa i aplikacyjne | Syslog TLS 6514 | ciągły | C-08 | Integralność logów (baza pod etap 4) |
| F-23 | PKI → urządzenia (przez EWS) | Certyfikaty, CRL | offline / USB; CRL przez HTTP 80 | rzadko | C-02, C-09 | Klucz Root CA nigdy online |
| F-24 | Edge Impulse → EWS → ESP32 | Model TinyML w firmware | HTTPS (tylko stacja deweloperska poza OT), USB | przy wdrożeniu | offline | Brak połączenia OT z chmurą; podpisany firmware |
| F-25 | NTP → wszystkie komponenty OT | Czas | NTP UDP 123 | ciągły | C-02…C-08 | Integralność czasu (ważność certyfikatów) |
| F-26 | Mirror w IDMZ → OT | Poprawki, sygnatury | HTTPS 443 inicjowany z OT | rzadko | C-01 | Weryfikacja podpisów przed instalacją |
| F-27 | Panele i sterowniki Z5, Z6, Z7 → moduły GSM → dyżurni DT | Alarmy krytyczne (ciśnienie O₂, Δp sal, zasilanie) | styki → SMS i połączenie głosowe (GSM, bez transmisji danych) | zdarzeniowo + test dobowy | C-14 | Niezależność od sieci OT; tylko wychodzący – brak drogi do strefy |

## 5. Przestrzeń tematów MQTT

Spójna hierarchia tematów to warunek prostych i szczelnych reguł ACL w etapie 3.

```text
smartmed/<strefa>/<obiekt>/<id-urządzenia>/<klasa>/<metryka>
```

| Poziom | Wartości | Przykład |
|---|---|---|
| `<strefa>` | `hvk`, `gaz`, `zas`, `hvo`, `kd`, `mon` | `gaz` |
| `<obiekt>` | sala, centrala, strefa zaworowa, agregat | `or3`, `iz2`, `ahu-or2`, `zsw-bo`, `stacja-o2`, `gen1` |
| `<id-urządzenia>` | **= CN certyfikatu klienta** (tożsamość z mTLS) | `gw-hvk-01`, `esp-gaz-p-03` |
| `<klasa>` | `tele` (telemetria), `evt` (zdarzenia, alarmy), `cmd` (polecenia), `ack` (potwierdzenia), `state` (online/offline, LWT), `ai` (wynik modelu) | `tele` |
| `<metryka>` | nazwa wielkości z jednostką | `dp_pa`, `p_kpa`, `o2_pct`, `door`, `mode` |

Przykłady:

```text
smartmed/hvk/or3/gw-hvk-01/tele/dp_pa          {"ts":"2026-11-14T10:15:02.120Z","v":14.8,"u":"Pa","q":"good","seq":18234}
smartmed/hvk/or8/gw-hvk-01/cmd/mode            {"ts":"…","mode":"septic_negative","req":"CHG-0142","approved_by":["op.kowalski","kier.nowak"],"seq":311}
smartmed/hvk/or8/gw-hvk-01/ack/mode            {"ts":"…","req":"CHG-0142","result":"accepted"}
smartmed/gaz/zsw-bo/esp-gaz-p-03/tele/p_kpa    {"ts":"…","v":402.5,"u":"kPa","q":"good","seq":99812}
smartmed/gaz/stacja-o2/esp-gaz-c-01/tele/o2_pct
smartmed/kd/serwerownia-ot/kd-srv-01/evt/door  {"ts":"…","state":"open","door":"D-OT-01","seq":12}
smartmed/mon/serwerownia-ot/ai-guard-01/ai/anomaly_score
smartmed/gaz/zsw-bo/esp-gaz-p-03/state         "online" / "offline" (LWT, retained)
```

Każdy komunikat ma znacznik czasu `ts` i licznik `seq` – pozwala to wykrywać powtórzenia (replay) i luki w telemetrii, co wykorzystamy w etapach 4 i 5.

## 6. Macierz uprawnień MQTT (projekt pod etap 3)

Zasada: **domyślnie brak uprawnień**; tożsamość klienta to CN certyfikatu (EMQX: `mqtt.peer_cert_as_username = cn`, [ADR-12](07-decyzje-projektowe.md#adr-12-broker-emqx-dla-całego-projektu)). Notacja `{a,b}` oznacza kilka reguł.

| Tożsamość (CN) | Publikacja | Subskrypcja | Uwagi |
|---|---|---|---|
| `gw-hvk-01` | `smartmed/hvk/+/gw-hvk-01/{tele,evt,ack,state}/#` | `smartmed/hvk/+/gw-hvk-01/cmd/#` | Jedyny klient Z5 z poleceniami |
| `gw-gaz-01` | `smartmed/gaz/+/gw-gaz-01/{tele,evt,state}/#` | – | Z6 bez poleceń |
| `esp-gaz-p-01…10`, `esp-gaz-c-01…04` | `smartmed/gaz/+/<CN>/{tele,ai,state}/#` | – | Każdy węzeł tylko we własnej gałęzi |
| `gw-zas-01` | `smartmed/zas/+/gw-zas-01/{tele,evt,state}/#` | – | Z7 tylko odczyt |
| `gw-hvo-01` | `smartmed/hvo/+/gw-hvo-01/{tele,evt,ack,state}/#` | `smartmed/hvo/+/gw-hvo-01/cmd/#` | Strefa niekrytyczna |
| `kd-srv-01` | `smartmed/kd/+/kd-srv-01/{evt,state}/#` | – | Bez danych osobowych w treści |
| `nodered-01` | `smartmed/{hvk,hvo}/+/+/cmd/#` | `smartmed/#` | Polecenia do Z5 tylko po podwójnym zatwierdzeniu |
| `ai-guard-01` | `smartmed/mon/+/ai-guard-01/#` | `smartmed/{hvk,gaz}/+/+/tele/#`, `smartmed/kd/+/+/evt/#` | Strażnik nie ma żadnego `cmd` |
| `bridge-dmz` | – | `smartmed/{hvk,gaz,zas}/+/+/tele/#` | Most do IDMZ: tylko telemetria |

Test akceptacyjny etapu 3: klient z certyfikatem `gw-hvo-01` (strefa niekrytyczna) **nie może** opublikować `smartmed/hvk/or3/gw-hvk-01/cmd/mode`, a klient bez certyfikatu nie nawiąże połączenia.

Zapis macierzy w pliku `acl.conf` brokera EMQX (reguły od góry, pierwsza pasująca decyduje; `authorization.no_match = deny`). `{a,b}` z tabeli rozpisujemy na osobne tematy, a `${username}` to CN klienta:

```erlang
%% gw-hvk-01: własna gałąź, jedyny klient Z5 z poleceniami
{allow, {username, "gw-hvk-01"}, publish,
    ["smartmed/hvk/+/gw-hvk-01/tele/#", "smartmed/hvk/+/gw-hvk-01/evt/#",
     "smartmed/hvk/+/gw-hvk-01/ack/#",  "smartmed/hvk/+/gw-hvk-01/state/#"]}.
{allow, {username, "gw-hvk-01"}, subscribe, ["smartmed/hvk/+/gw-hvk-01/cmd/#"]}.

%% węzły ESP32 gazów: każdy tylko we własnej gałęzi (wzorzec z CN zamiast reguły na węzeł)
{allow, {username, {re, "^esp-gaz-[pc]-[0-9]{2}$"}}, publish,
    ["smartmed/gaz/+/${username}/tele/#", "smartmed/gaz/+/${username}/ai/#",
     "smartmed/gaz/+/${username}/state/#"]}.

%% Strażnik AI: czyta telemetrię i zdarzenia KD, pisze tylko do mon, bez cmd
{allow, {username, "ai-guard-01"}, publish, ["smartmed/mon/+/ai-guard-01/#"]}.
{allow, {username, "ai-guard-01"}, subscribe,
    ["smartmed/hvk/+/+/tele/#", "smartmed/gaz/+/+/tele/#", "smartmed/kd/+/+/evt/#"]}.

%% ... pozostałe wiersze tabeli analogicznie ...
{deny, all}.
```

Fragmenty dla HVK-01, węzłów tlenu, kontroli dostępu (`kd-srv-01`) i Strażnika AI są wdrożone i przetestowane w [`Broker mqtt i symulator telemetrii/emqx/acl.conf`](../Broker%20mqtt%20i%20symulator%20telemetrii/emqx/acl.conf) (wyniki: [`test-HVK01/post-mtls-acl-emqx/`](../test-HVK01/post-mtls-acl-emqx/README.md)).

# 06. Schemat sieci docelowej, adresacja i reguły zapór

> Zaplecze sprawozdania [Etapu 1](../sprawozdania/etap-1-architektura.md) – szczegółowy schemat sieci. Fizyczno-logiczna realizacja stref i kanałów z [04-strefy-i-kanaly.md](04-strefy-i-kanaly.md): VLAN-y, adresacja, zapory, reguły. Wersje PNG/SVG diagramu są w katalogu [`diagramy/`](../diagramy/).

## 1. Schemat sieci

```mermaid
flowchart TB
    classDef fw fill:#0f172a,stroke:#020617,color:#ffffff
    classDef sw fill:#475569,stroke:#1e293b,color:#ffffff
    classDef ext fill:#f1f5f9,stroke:#64748b,color:#0f172a,stroke-dasharray:5 3
    classDef crit fill:#fee2e2,stroke:#b91c1c,color:#0f172a
    classDef high fill:#ffedd5,stroke:#c2410c,color:#0f172a
    classDef mid fill:#fef9c3,stroke:#a16207,color:#0f172a

    SERW["Serwisanci zewnętrzni"]:::ext
    INET(("Internet")):::ext
    DOST["Dostawca tlenu – API"]:::ext
    FW1{{"FW-1 · NET-01 · klaster HA<br/>zapora brzegowa + VPN z MFA"}}:::fw

    subgraph Z1["Z1 · IT szpitala · VLAN 10 · 10.10.0.0/16 · poza SUC"]
        IT02["IT-02 Stacje robocze"]:::mid
        IT01["IT-01 HIS"]:::high
    end

    subgraph Z2["Z2 · IDMZ · VLAN 20 · 172.20.0.0/24 · SL-T 3"]
        SW2["Przełącznik IDMZ"]:::sw
        DMZ01["DMZ-01 Broker RO .10"]:::mid
        DMZ02["DMZ-02 Bastion .20"]:::crit
        DMZ03["DMZ-03 Mirror aktualizacji .30"]:::high
        DMZ04["DMZ-04 Dashboard RO, API .40"]:::mid
    end

    FW2{{"FW-2 · NET-02 · klaster HA · DPI<br/>granica IDMZ/OT + filtracja między VLAN-ami OT"}}:::fw
    CORE["Przełącznik rdzeniowy OT · NET-03<br/>trunk 802.1Q do FW-2"]:::sw

    subgraph Z3["Z3 · Usługi centralne OT · VLAN 30 · 10.30.0.0/24 · SL-T 3"]
        OT01["OT-01 Broker MQTT ×2<br/>VIP .10 · węzły .11 .12"]:::crit
        OT02["OT-02 Node-RED .20<br/>OT-03 Historian .30"]:::crit
        OT04["OT-04 Issuing CA .40 · Root offline<br/>OT-05 NTP .5 · OT-06 Backup .50"]:::crit
    end

    subgraph Z4["Z4 · Nadzór i inżynieria · VLAN 40 · SL-T 3"]
        NAD01["NAD-01 Operatorzy<br/>10.40.0.11–.12"]:::high
        NAD02["NAD-02 Stacja inżynierska<br/>10.40.0.20"]:::crit
    end

    subgraph Z10["Z10 · Monitoring i Edge AI · VLAN 100 · SL-T 3"]
        MON01["MON-01 Strażnik ESP32-S3<br/>10.100.0.10"]:::high
        MON03["MON-03 SIEM .20<br/>MON-04 IDS – SPAN, bez IP"]:::high
        MON02["MON-02 Sygnalizator"]:::high
    end

    subgraph Z11["Z11 · Zarządzanie OOB · VLAN 110"]
        NET04["NET-04 Stacja zarządzania<br/>10.110.0.10"]:::high
    end

    DIST["Przełączniki dystrybucyjne stref obiektowych · NET-03<br/>Z5 i Z6 na dedykowanych przełącznikach"]:::sw

    subgraph Z5["Z5 · HVAC krytyczny · VLAN 50 · 10.50.0.0/24 · SL-T 4"]
        SW5["Przełącznik Z5 · 802.1X/MAB · bez Wi-Fi"]:::sw
        HVK08["HVK-08 GW-HVK .10"]:::crit
        HVK06["HVK-06 DDC AHU .21–.25<br/>router MS/TP .30 → HVK-05"]:::crit
        HVK07["HVK-07 Panele sal .41–.48"]:::crit
        HVK10["HVK-10 Moduł GSM<br/>bez IP · tylko wychodzące"]:::high
    end

    subgraph Z6["Z6 · Gazy medyczne · VLAN 60 · 10.60.0.0/24 · SL-T 4"]
        SW6["Przełącznik Z6 · PoE · 802.1X · bez Wi-Fi"]:::sw
        GAZ07["GAZ-07 GW-GAZ .10"]:::crit
        GAZ04["GAZ-04 Panele alarmowe .21–.31"]:::crit
        GAZ05["GAZ-05/06 ESP32-S3<br/>.101–.110 · .121–.124"]:::crit
        GAZ09["GAZ-09 Moduł GSM<br/>bez IP · tylko wychodzące"]:::high
    end

    subgraph Z7["Z7 · Zasilanie · SL-T 3"]
        ZAS04["ZAS-04 GW-ZAS<br/>10.70.0.10"]:::crit
        ZAS01["ZAS-01/02/03 Agregaty,<br/>SZR, UPS .21–.34"]:::crit
        ZAS06["ZAS-06 Moduł GSM<br/>bez IP · tylko wychodzące"]:::high
    end

    subgraph Z8["Z8 · HVAC ogólny · SL-T 2"]
        HVO03["HVO-03 GW-HVO<br/>10.80.0.10"]:::mid
        HVO01["HVO-01 DDC ×20<br/>.21–.40"]:::mid
    end

    subgraph Z9["Z9 · KD · SL-T 3"]
        KD03["KD-03 Serwer KD<br/>10.90.0.10"]:::high
        KD01["KD-01 Kontrolery<br/>.21–.32"]:::high
    end

    GSMNET["Z0 · sieć GSM, 2 operatorów<br/>→ telefony dyżurnych DT"]:::ext
    GAZ08["GAZ-08 Modem GSM dostawcy<br/>odłączony od sieci Z6<br/>C-10 zlikwidowany"]:::ext

    SERW -. "VPN + MFA" .-> INET
    INET --- FW1
    DOST -. "HTTPS + certyfikat" .-> FW1
    FW1 --- IT02
    FW1 --- IT01
    FW1 --- SW2
    SW2 --- DMZ01
    SW2 --- DMZ02
    SW2 --- DMZ03
    SW2 --- DMZ04
    SW2 --- FW2
    FW2 ===|"trunk VLAN 30–110"| CORE

    CORE --- OT01
    CORE --- OT02
    CORE --- OT04
    CORE --- NAD01
    CORE --- NAD02
    CORE --- MON01
    CORE --- MON03
    MON01 -- "GPIO" --> MON02
    CORE --- NET04

    CORE ===|"trunk VLAN 50–90"| DIST
    DIST ===|"VLAN 50"| SW5
    SW5 --- HVK08
    SW5 --- HVK06
    SW5 --- HVK07
    DIST ===|"VLAN 60"| SW6
    SW6 --- GAZ07
    SW6 --- GAZ04
    SW6 --- GAZ05
    DIST ---|"VLAN 70"| ZAS04
    ZAS04 --- ZAS01
    DIST ---|"VLAN 80"| HVO03
    HVO03 --- HVO01
    DIST ---|"VLAN 90"| KD03
    KD03 --- KD01

    HVK06 -- "styki" --> HVK10
    GAZ04 -- "styki" --> GAZ09
    ZAS01 -- "styki" --> ZAS06
    HVK10 -. "C-14 · SMS + połączenie" .-> GSMNET
    GAZ09 -. "C-14" .-> GSMNET
    ZAS06 -. "C-14" .-> GSMNET
    GAZ09 ~~~ GAZ08
```

Uwagi do schematu:

- **Dwie zapory (dual-firewall IDMZ).** FW-1 oddziela Internet i IT od IDMZ, FW-2 oddziela IDMZ od OT i jednocześnie filtruje ruch między VLAN-ami OT (router-on-a-stick). Kompromitacja jednej zapory nie otwiera drogi z IT do OT.
- **Strefy SL-T 4 mają dedykowane przełączniki** (SR 5.1 RE3 – fizyczna i logiczna izolacja). Pozostałe strefy mogą współdzielić przełączniki dostępowe z separacją VLAN.
- Na schemacie przełączniki dostępowe stref Z7–Z9 i część serwerów zgrupowano w jednym węźle dla czytelności; pełna lista adresów jest w § 2 i w inwentaryzacji.
- **Zapasowa ścieżka alarmowa GSM (kanał C-14).** Moduły HVK-10, GAZ-09 i ZAS-06 dostają alarmy stykami z paneli i sterowników i wysyłają SMS oraz połączenie głosowe do dyżurnych DT – alarm wychodzi nawet przy awarii LAN, FW-2 lub brokera. Moduły nie są wpięte w sieć strefy i nie mają transmisji danych, więc z sieci GSM nie ma drogi do Z5–Z7. Tym różnią się od modemu dostawcy GAZ-08, który był wpięty w sieć Z6 i dlatego go odłączamy (likwidacja C-10).

## 2. Plan VLAN i adresacji

| VLAN | Strefa | Podsieć | Brama | Uwagi |
|---:|---|---|---|---|
| 10 | Z1 IT szpitala | 10.10.0.0/16 | zapora IT | Poza zakresem projektu |
| 20 | Z2 IDMZ | 172.20.0.0/24 | .1 (FW-1) / .254 (FW-2) | Między zaporami; inna pula adresowa niż OT |
| 30 | Z3 Usługi centralne OT | 10.30.0.0/24 | 10.30.0.1 (FW-2) | Serwery wirtualne w serwerowni OT |
| 40 | Z4 Nadzór i inżynieria | 10.40.0.0/24 | 10.40.0.1 | Dyspozytornia techniczna |
| 50 | Z5 HVAC krytyczny | 10.50.0.0/24 | 10.50.0.1 | Dedykowany przełącznik, 802.1X/MAB, zakaz Wi-Fi |
| 60 | Z6 Gazy medyczne | 10.60.0.0/24 | 10.60.0.1 | Dedykowany przełącznik PoE, 802.1X, zakaz Wi-Fi |
| 70 | Z7 Zasilanie gwarantowane | 10.70.0.0/24 | 10.70.0.1 | |
| 80 | Z8 HVAC ogólny | 10.80.0.0/24 | 10.80.0.1 | Jeśli Wi-Fi – tylko WPA3-Enterprise z PMF |
| 90 | Z9 Kontrola dostępu | 10.90.0.0/24 | 10.90.0.1 | |
| 100 | Z10 Monitoring i Edge AI | 10.100.0.0/24 | 10.100.0.1 | Port SPAN do IDS bez adresu IP |
| 110 | Z11 Zarządzanie OOB | 10.110.0.0/24 | 10.110.0.1 | Interfejsy zarządzania FW-2 i przełączników |
| 999 | – | – | – | „Czarna dziura” dla nieużywanych portów |

Konwencja: **numer VLAN = numer strefy × 10**, trzeci oktet adresu = numer VLAN – łatwo rozpoznać strefę po adresie w logach i w Wiresharku.

Stan obecny to jedna podsieć 192.168.10.0/24. Adresy każdego aktywa przed i po migracji oraz MAC-e: [inwentaryzacja, tabela „Adresacja”](01-inwentaryzacja-aktywow.md#adresacja-ip-i-mac).

## 3. Reguły zapory FW-2 (IDMZ ↔ OT i między strefami OT)

Reguły są przetwarzane od góry; ostatnia reguła blokuje i loguje wszystko inne.

| # | Źródło | Cel | Usługa | Akcja | Kanał |
|---:|---|---|---|---|---|
| 1 | 10.50.0.10 (GW-HVK) | 10.30.0.10 (broker) | TCP 8883 | zezwól | C-03 |
| 2 | 10.60.0.10, 10.60.0.101–110, 10.60.0.121–124 | 10.30.0.10 | TCP 8883 | zezwól | C-04 |
| 3 | 10.70.0.10 (GW-ZAS) | 10.30.0.10 | TCP 8883 | zezwól | C-05 |
| 4 | 10.80.0.10 (GW-HVO) | 10.30.0.10 | TCP 8883 | zezwól | C-06 |
| 5 | 10.90.0.10 (serwer KD) | 10.30.0.10 | TCP 8883 | zezwól | C-07 |
| 6 | 10.100.0.10 (Strażnik) | 10.30.0.10 | TCP 8883 | zezwól | C-08 |
| 7 | bramy i serwery VLAN 30–100 | 10.30.0.5 (NTP) | UDP 123 | zezwól | C-02…C-08 |
| 8 | bramy i serwery VLAN 30–90 | 10.100.0.20 (SIEM) | TCP 6514 | zezwól | C-08 |
| 9 | 10.40.0.11–12 (operatorzy) | 10.30.0.20 (Node-RED) | TCP 443 | zezwól | C-02 |
| 10 | 10.40.0.20 (EWS) | 10.30.0.0/24 | TCP 22 | zezwól | C-02 |
| 11 | VLAN 40, 50–100 | 10.30.0.40 (CRL) | TCP 80 | zezwól | C-02 |
| 12 | 10.30.0.11–12 (broker) | 172.20.0.10 (broker DMZ) | TCP 8883 | zezwól | C-01 |
| 13 | 10.30.0.0/24 | 172.20.0.30 (mirror) | TCP 443 | zezwól | C-01 |
| 14 | 172.20.0.20 (bastion) | 10.40.0.20 (EWS) | TCP 3389 | zezwól – **reguła wyłączona**, włączana na okno serwisowe | C-01 |
| 15 | 10.40.0.20 (EWS) | VLAN 50, 60, 70, 80 | UDP 47808, TCP 502, TCP 22, TCP 443 | zezwól – **reguła wyłączona**, okno serwisowe po podwójnym zatwierdzeniu | C-09 |
| 16 | 10.110.0.10 | interfejsy zarządzania | TCP 22, TCP 443, UDP 161 | zezwól | C-13 |
| 17 | dowolne | dowolne | dowolna | **blokuj i loguj** | – |

Dodatkowo na FW-2: limit nowych połączeń do TCP 8883 na źródło (ochrona brokera przed zalewem połączeń), inspekcja BACnet/Modbus na regule 15 (tylko odczyt poza oknem zmian) oraz tryb **fail-close** klastra.

## 4. Reguły zapory FW-1 (Internet / IT ↔ IDMZ)

| # | Źródło | Cel | Usługa | Akcja | Kanał |
|---:|---|---|---|---|---|
| 1 | Internet – sesja VPN z MFA | 172.20.0.20 (bastion) | TCP 443 | zezwól | C-11 |
| 2 | VLAN 10 | 172.20.0.40 (dashboard) | TCP 443 | zezwól | C-12 |
| 3 | wskazane serwery IT | 172.20.0.10 (broker DMZ) | TCP 8883 | zezwól (tylko subskrypcja – ACL) | C-12 |
| 4 | adresy dostawcy tlenu | 172.20.0.40 (API poziomu LOX) | TCP 443 + certyfikat klienta | zezwól | C-10 (docelowo) |
| 5 | 172.20.0.30 (mirror) | repozytoria producentów | TCP 443 | zezwól | aktualizacje |
| 6 | dowolne | dowolne | dowolna | **blokuj i loguj** | – |

## 5. Utwardzenie warstwy sieciowej

| Środek | Przeciw czemu | Gdzie |
|---|---|---|
| 802.1X (EAP-TLS), a dla starszych urządzeń MAB z listą MAC z [inwentaryzacji](01-inwentaryzacja-aktywow.md#adresacja-ip-i-mac) | Podłączenie obcego urządzenia do gniazda w sali lub korytarzu | Z5, Z6, Z9 |
| Wyłączone nieużywane porty w VLAN 999, port security | Jak wyżej | wszystkie strefy OT |
| DHCP snooping, Dynamic ARP Inspection, IP Source Guard | ARP spoofing i MITM wewnątrz strefy | wszystkie strefy OT |
| Storm control (rozgłoszenia i multicast) | Burza rozgłoszeniowa jako DoS – progi dobrane do ruchu BACnet Who-Is | Z5, Z8 |
| Zakaz Wi-Fi, urządzenia IoT na Ethernet PoE | Zagłuszanie i deauth jako tani DoS | Z5, Z6 |
| NTP z uwierzytelnieniem | Przesunięcie czasu unieważnia certyfikaty mTLS | całe OT |
| Zarządzanie tylko z VLAN 110, SSH v2, bez Telnet/HTTP | Przejęcie konfiguracji sieci | urządzenia sieciowe |
| Logi z zapór i przełączników do SIEM | Brak śladów incydentu | wszystkie |
| Moduły GSM bez LAN i bez transmisji danych (SIM z PIN, tylko SMS/głos), przychodzące SMS i połączenia ignorowane, konfiguracja tylko lokalnie | Zapasowa ścieżka alarmowa staje się „tylnymi drzwiami” do strefy (jak GAZ-08) | Z5, Z6, Z7 |

## 6. Odwzorowanie w laboratorium (propozycja na etap 3)

| Element projektu | Odpowiednik w środowisku wirtualnym |
|---|---|
| VLAN strefy | Osobna sieć Docker (`internal: true` dla stref OT) |
| FW-2 | Kontener z nftables/iptables podłączony do sieci stref, z regułami z § 3 |
| OT-01 broker | `emqx/emqx:5.8.6` (1883 tylko do dowodu „przed”, docelowo 8883 z mTLS i ACL) – gotowe w [`Broker mqtt i symulator telemetrii/`](../Broker%20mqtt%20i%20symulator%20telemetrii/README.md) |
| OT-02 Node-RED | `nodered/node-red` z `adminAuth` |
| OT-03 historian | `influxdb` |
| Bramy i czujniki | Symulatory w Pythonie (`paho-mqtt`) publikujące telemetrię wg przestrzeni tematów z [02](02-przeplywy-danych-dfd.md#5-przestrzeń-tematów-mqtt) |
| ESP32 / Strażnik | Kontener `ai-guard` (etap 5) – gotowe w [`edge-ai/`](../edge-ai/README.md); fizyczny ESP32 opcjonalnie |
| Wireshark | Przechwytywanie na mostku sieci Z3 – porównanie 1883 vs 8883 |

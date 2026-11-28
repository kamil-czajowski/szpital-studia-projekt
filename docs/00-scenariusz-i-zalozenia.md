# 00. Scenariusz, zakres i założenia

> Zaplecze sprawozdania [Etapu 0](../sprawozdania/etap-0-inwentaryzacja-i-ryzyko.md) – poznanie środowiska. Dokument ustala, **co chronimy, w jakich granicach i przy jakich założeniach**. Pozostałe dokumenty (inwentaryzacja, DFD, Purdue, strefy, SL-T) się do niego odwołują.

## 1. Scenariusz 5 – „Smart-Med” (infrastruktura krytyczna szpitala)

| Element | Treść scenariusza |
|---|---|
| Profil | Duży szpital wojewódzki, który zintegrował system zarządzania budynkiem (BMS) z infrastrukturą medyczną |
| Infrastruktura IT/OT | Sterowniki wentylacji (HVAC) kluczowe dla sal operacyjnych; czujniki IoT stężenia i ciśnienia gazów medycznych (tlen); protokoły przemysłowe rzutowane na MQTT |
| Przetwarzane dane | Parametry krytyczne dla życia ludzkiego, harmonogramy pracy agregatów prądotwórczych |
| Kluczowe wyzwanie | IEC 62443 z **najwyższym SL-T dla stref krytycznych** (sale operacyjne, gazy medyczne), **mTLS** i ścisłe **ACL**, AI jako „nadrzędny strażnik” – detekcja anomalii złożonych (np. otwarcie drzwi serwerowni skorelowane ze spadkiem ciśnienia tlenu) |

## 2. System pod rozważaniem (SUC – System Under Consideration)

Zgodnie z IEC 62443-3-2 (ZCR 1) najpierw wyznaczamy granicę systemu, który oceniamy.

**W zakresie (SUC):**

- HVAC krytyczny: blok operacyjny (8 sal) i sale izolacyjne (4 izolatki) – czujniki, siłowniki, sterowniki, panele sal, brama MQTT,
- instalacja tlenu medycznego: zbiornik VIE, rampy rezerwowe, przetworniki ciśnienia, panele alarmowe, węzły IoT ESP32, brama MQTT,
- zasilanie gwarantowane: agregaty, SZR, UPS-y bloku operacyjnego i OIOM, harmonogramy testów,
- HVAC ogólny (oddziały, administracja) – jako strefa o niższym poziomie, współdzieląca dziś sieć z HVAC krytycznym,
- kontrola dostępu do pomieszczeń technicznych (źródło zdarzeń dla AI),
- warstwa OT: broker MQTT, Node-RED (logika BMS), historian, PKI, NTP, kopie zapasowe, stacje operatorskie i inżynierska,
- monitoring bezpieczeństwa i Edge AI („Strażnik”, kolektor logów, IDS),
- IDMZ i kanały do sieci IT szpitala oraz do serwisantów zewnętrznych.

**Poza zakresem** (uwzględnione tylko jako źródła zagrożeń i granice zaufania):

- sieć IT szpitala, system HIS, stacje robocze personelu,
- wyroby medyczne podłączane do sieci (IoMT: monitory pacjenta, pompy infuzyjne, aparaty do znieczulenia),
- sieć elektroenergetyczna operatora i dostawy tlenu (logistyka dostawcy).

## 3. Założenia dotyczące obiektu

Scenariusz jest krótki, więc doprecyzowujemy obiekt. Założenia oznaczamy `A-xx`, żeby można było się do nich odwołać na obronie i zmienić je w jednym miejscu.

| ID | Założenie |
|---|---|
| A-01 | Szpital wojewódzki, ok. 600 łóżek, praca 24/7, dyspozytornia techniczna obsadzona całą dobę |
| A-02 | Blok operacyjny: 8 sal (OR1–OR8), zasilanych z 4 central wentylacyjnych AHU-OR1…OR4 (po 2 sale na centralę) |
| A-03 | Oddział zakaźny: 4 sale izolacyjne podciśnieniowe (IZ1–IZ4) zasilane z centrali AHU-IZ (100% powietrza zewnętrznego, wywiew przez HEPA) |
| A-04 | Tlen medyczny: zbiornik ciekłego tlenu (VIE) z parownikami + 2 rampy butlowe jako rezerwa; ciśnienie nominalne w sieci 400 kPa; 10 stref ze skrzynkami zaworowymi |
| A-05 | Zasilanie gwarantowane: 2 agregaty prądotwórcze, rozdzielnica główna z SZR, 4 UPS-y (blok operacyjny, OIOM) |
| A-06 | Protokoły obiektowe: BACnet/IP i BACnet MS/TP (HVAC), Modbus RTU/TCP (gazy, zasilanie, falowniki), SNMP (UPS); bramy tłumaczą je na MQTT |
| A-07 | Warstwa integracji: EMQX (broker MQTT, klaster 2 węzłów – [ADR-12](07-decyzje-projektowe.md#adr-12-broker-emqx-dla-całego-projektu)) + Node-RED (logika BMS i dashboard) + InfluxDB (historian) na serwerach w serwerowni OT |
| A-08 | Węzły IoT to ESP32 (w strefach krytycznych ESP32-S3 z Ethernetem PoE), docelowo z lokalnym modelem TinyML (etap 5) |
| A-09 | Serwisanci zewnętrzni (BMS, gazy, agregaty) potrzebują okresowego dostępu zdalnego |

### Uwaga inżynierska: nadciśnienie czy podciśnienie?

Scenariusz mówi o „utrzymaniu podciśnienia” na salach operacyjnych. W praktyce **sale operacyjne pracują w nadciśnieniu** względem otoczenia (czyste powietrze wypływa z sali i chroni pole operacyjne), a **podciśnienie utrzymują sale izolacyjne** (powietrze z patogenami nie wydostaje się na korytarz). Przyjmujemy więc kaskadę ciśnień:

| Pomieszczenie | Reżim | Nastawa projektowa (przyjęta) |
|---|---|---|
| OR1–OR7 | nadciśnienie | ok. +15 Pa względem korytarza |
| OR8 – sala septyczna | przełączalna: nadciśnienie / podciśnienie | +15 Pa lub −15 Pa |
| IZ1–IZ4 | podciśnienie | ok. −15 Pa względem śluzy |

Konsekwencja dla bezpieczeństwa: **odwrócenie kierunku ciśnienia** (np. przełączenie OR8 albo zmiana nastaw izolatki) to najgroźniejsza pojedyncza operacja w systemie. Dlatego w projekcie wymaga ona podwójnego zatwierdzenia (IEC 62443-3-3 SR 2.1 RE4). Założenie do potwierdzenia z prowadzącym.

## 4. Stan obecny (as-is) – założenia

Scenariusz opisuje szpital, który *zintegrował* BMS z infrastrukturą medyczną, ale nie opisuje zabezpieczeń. Przyjmujemy typowy stan po takiej integracji – to punkt wyjścia do analizy ryzyka:

| ID | Słabość stanu obecnego |
|---|---|
| S-01 | Sieć płaska: BMS, HVAC krytyczny, gazy i zasilanie w jednym segmencie (192.168.10.0/24), z trasą routingu z sieci biurowej |
| S-02 | MQTT na porcie 1883 bez TLS, `allow_anonymous true`, brak ACL; bramy współdzielą konta |
| S-03 | Protokoły obiektowe bez uwierzytelnienia (BACnet, Modbus, SNMP v2c) – każdy host w sieci może zapisać nastawy |
| S-04 | Node-RED z edytorem bez logowania; stacja inżynierska z dostępem do Internetu i TeamViewerem dla serwisu |
| S-05 | Węzły ESP32 w sieci Wi-Fi WPA2-PSK ze wspólnym hasłem, bez secure boot i szyfrowania flash |
| S-06 | Modem GSM dostawcy tlenu podłączony do sieci instalacji gazowej – niekontrolowany kanał z zewnątrz |
| S-07 | Brak centralnych logów, brak PKI, czas synchronizowany z Internetu, kopie zapasowe ręczne i nieweryfikowane |

## 5. Wymagania normatywne i prawne

| Źródło | Znaczenie dla projektu |
|---|---|
| IEC 62443-3-2 | Proces: SUC → wstępna ocena ryzyka → podział na strefy i kanały → SL-T dla stref |
| IEC 62443-3-3 | Wymagania systemowe (SR/RE) w 7 obszarach FR1–FR7 dla poziomów SL 1–4 |
| PN-EN ISO 7396-1 | Instalacje rurociągowe gazów medycznych; system alarmowy jest wyrobem medycznym i **musi działać niezależnie od sieci IT/OT** |
| Dyrektywa NIS2 / ustawa o KSC | Ochrona zdrowia to sektor wysokiej krytyczności; szpital wojewódzki jest podmiotem kluczowym – obowiązek zarządzania ryzykiem i zgłaszania incydentów |
| RODO | Dane osobowe pracowników w systemie kontroli dostępu (zdarzenia wejść) |

## 6. Zasady projektowe

1. **Życie ponad wszystko (safety first).** Żadne zabezpieczenie nie może zablokować funkcji bezpieczeństwa – np. zerwanie sesji TLS nie może zatrzymać wentylatora sali.
2. **Autonomia lokalna (island mode).** Pętle regulacji ciśnienia i certyfikowane alarmy gazowe działają bez sieci. MQTT, Node-RED i AI to warstwa *nadzorcza*.
3. **Brak połączeń przychodzących do stref krytycznych.** Bramy w Z5/Z6 same nawiązują połączenia wychodzące do brokera; nic z zewnątrz nie otwiera sesji do strefy (wyjątek: kanał inżynierski na żądanie).
4. **Domyślnie zabronione (default deny)** – na zaporach i w ACL brokera.
5. **Najmniejsze uprawnienia.** Każde urządzenie ma własną tożsamość (certyfikat) i może publikować tylko we własnej gałęzi tematów.
6. **Obrona w głąb.** Segmentacja + mTLS + ACL + walidacja nastaw w bramie + monitoring + AI.
7. **AI ostrzega, nie steruje.** Model wykrywa anomalie i włącza lokalny alarm, ale nie wydaje poleceń do procesu.

## 7. Słownik

| Skrót | Znaczenie |
|---|---|
| AHU | Centrala wentylacyjno-klimatyzacyjna (Air Handling Unit) |
| BMS | System zarządzania budynkiem |
| DDC | Sterownik bezpośredniego sterowania cyfrowego (Direct Digital Control) |
| EWS | Stacja inżynierska (Engineering Workstation) |
| IDMZ | Przemysłowa strefa zdemilitaryzowana – bufor między IT i OT (w modelu Purdue 0–3 część poziomu 3) |
| LOX / VIE | Ciekły tlen / zbiornik kriogeniczny z parownikiem |
| MTD | Maksymalny tolerowany czas niedostępności |
| SL-T / SL-C / SL-A | Docelowy / możliwy do osiągnięcia przez komponent / osiągnięty poziom bezpieczeństwa |
| SUC | System pod rozważaniem |
| SZR | Samoczynne załączanie rezerwy (ATS) |
| ZCR | Wymagania procesu stref i kanałów z IEC 62443-3-2 |

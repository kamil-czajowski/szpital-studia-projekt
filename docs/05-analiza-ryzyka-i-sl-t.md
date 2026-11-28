# 05. Uproszczona analiza ryzyka i uzasadnienie SL-T

> Zaplecze sprawozdania [Etapu 1](../sprawozdania/etap-1-architektura.md) – dlaczego strefy mają takie, a nie inne docelowe poziomy bezpieczeństwa (SL-T). Analiza odpowiada krokom ZCR 2 i ZCR 5 z IEC 62443-3-2 w wersji uproszczonej. Pełne modelowanie zagrożeń (STRIDE, MITRE ATT&CK for ICS) to temat spotkania 3 (etap 4).

## 1. Poziomy bezpieczeństwa w IEC 62443

| SL | Chroni przed naruszeniem… | Typowy napastnik |
|---|---|---|
| 1 | przypadkowym lub niezamierzonym | pracownik, który pomylił przycisk |
| 2 | celowym, prostymi środkami, małe zasoby, ogólna wiedza, niska motywacja | amator ze skanerem, przypadkowy malware |
| 3 | celowym, zaawansowanymi środkami, umiarkowane zasoby, wiedza o systemach ICS, umiarkowana motywacja | grupa ransomware, haktywiści z wiedzą o OT |
| 4 | celowym, zaawansowanymi środkami, duże zasoby, wiedza o systemach ICS, wysoka motywacja | grupy APT sponsorowane przez państwa |

## 2. Profil zagrożeń dla szpitala wojewódzkiego

- **Ransomware** – szpitale są atrakcyjnym celem, bo przestój wymusza szybkie decyzje (WannaCry w NHS w 2017 r. spowodował odwołane zabiegi i przekierowane karetki). W płaskiej sieci atak na IT przenosi się do BMS.
- **Haktywiści i grupy powiązane z państwami** – infrastruktura krytyczna w Polsce jest celem ataków od 2022 r.; CERT Polska raportował m.in. ingerencje w wystawione do Internetu panele HMI obiektów wodno-kanalizacyjnych. Szpital wojewódzki to cel o dużym efekcie medialnym.
- **Insider i serwisant** – setki pracowników, dziesiątki firm serwisowych, stały dostęp zdalny dostawców.
- **Dostęp fizyczny** – szpital jest budynkiem publicznym; czujniki w korytarzach i salach są w zasięgu ręki odwiedzających.

Wniosek: dla stref, w których skutkiem jest **zagrożenie życia**, trzeba zakładać napastnika z profilu SL 4.

## 3. Skale oceny ryzyka

Ryzyko = **Skutek × Prawdopodobieństwo**, oceniane dla stanu obecnego (bez zabezpieczeń – „unmitigated risk”).

| Ocena | Skutek (S) | Prawdopodobieństwo (P) w stanie obecnym |
|---|---|---|
| 1 | pomijalny | rzadkie – wymaga splotu wielu warunków |
| 2 | mały – zakłócenie komfortu | mało prawdopodobne – wymaga wiedzy i dostępu |
| 3 | umiarkowany – utrata nadzoru, opóźnienie zabiegów | możliwe – znane techniki, dostęp z sieci wewnętrznej |
| 4 | poważny – odwołane zabiegi, możliwy uszczerbek na zdrowiu | prawdopodobne – brak zabezpieczeń, proste narzędzia |
| 5 | katastrofalny – zagrożenie życia pacjentów | prawie pewne – trwające kampanie wymierzone w sektor |

| Wynik | Poziom ryzyka |
|---|---|
| 1–4 | 🟢 niskie |
| 5–9 | 🟡 średnie |
| 10–14 | 🟠 wysokie |
| 15–25 | 🔴 krytyczne |

## 4. Rejestr ryzyk (stan obecny)

Kategoria STRIDE jest wstępna – rozwinięcie w etapie 4.

| ID | Scenariusz (najgorszy realny przypadek) | Droga ataku | Strefa skutku | STRIDE | S | P | Ryzyko |
|---|---|---|---|---|:-:|:-:|---|
| R-01 | Zapis BACnet z dowolnego hosta zmienia tryb sali lub nastawę Δp; kaskada ciśnień odwraca się w trakcie zabiegu lub w izolatce | Z1 → płaska sieć → HVK-05/06 | Z5 | T, E | 5 | 4 | 🔴 20 |
| R-02 | Fałszywa telemetria ciśnienia O₂ maskuje rzeczywisty spadek albo wywołuje fałszywy alarm i niepotrzebne przełączenie na butle | anonimowy MQTT 1883 | Z6 | S, T | 5 | 3 | 🔴 15 |
| R-13 | Fałszywa telemetria różnicy ciśnień Δp dla HVAC OR3 trafia na temat bramy przez anonimowy MQTT; operator nadzoru widzi nieprawdziwy pomiar i może opóźnić reakcję. Lokalny analogowy tor do HVK-05 nie jest zmieniany. | host w płaskiej sieci OT → broker MQTT → temat HVK-08 | Z3, pośrednio Z5 | S, T | 3 | 4 | 🟠 12 |
| R-03 | Ransomware z sieci IT szyfruje broker, Node-RED i historian; szpital traci nadzór nad całym obiektem | Z1 → Z3 | Z3 (pośrednio Z5–Z7) | D | 4 | 4 | 🔴 16 |
| R-04 | DoS brokera lub sieci (zalew połączeń, burza rozgłoszeniowa) – brak nadzoru i poleceń | dowolny host w sieci OT | Z3, Z5 | D | 4 | 3 | 🟠 12 |
| R-05 | Przejęcie stacji inżynierskiej (phishing, TeamViewer) i ciche zmiany logiki sterowników | Z0/Z1 → NAD-02 → Z5/Z6 | Z5, Z6 | T, E | 5 | 3 | 🔴 15 |
| R-06 | Przełączenie agregatów w tryb OFF przez Modbus, zgrane z zanikiem sieci lub z oknem przeglądu z ujawnionego harmonogramu | płaska sieć → ZAS-01 | Z7 | T, I | 5 | 2 | 🟠 10 |
| R-07 | Wejście przez modem GSM dostawcy (domyślne hasła) do sieci instalacji tlenowej | Z0 → GAZ-08 → Z6 | Z6 | E | 5 | 2 | 🟠 10 |
| R-08 | Fizyczna podmiana lub przeprogramowanie węzła ESP32 w korytarzu; odczyt hasła/klucza z pamięci flash | dostęp fizyczny | Z5, Z6 | S, I | 4 | 3 | 🟠 12 |
| R-09 | Klonowanie karty lub zmostkowanie kontaktronu – niewykryte wejście do serwerowni OT | dostęp fizyczny → Z9 | Z3, Z9 | S | 4 | 3 | 🟠 12 |
| R-10 | Ujawnienie telemetrii i harmonogramów agregatów ułatwia zaplanowanie ataku | Z1 → broker, arkusz DT | Z7, Z2 | I | 3 | 3 | 🟡 9 |
| R-11 | Zmiana nastaw komfortu HVAC ogólnego | płaska sieć → HVO-01 | Z8 | T | 2 | 4 | 🟡 8 |
| R-12 | Zatrucie danych treningowych lub wyłączenie Strażnika AI – atak przechodzi niezauważony | Z3 → OT-03, MON-01 | Z10 | T, D | 3 | 2 | 🟡 6 |

Macierz ryzyka (ID ryzyk w polach):

| Skutek ↓ / Prawdopodobieństwo → | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| **5 katastrofalny** | | R-06, R-07 | R-02, R-05 | **R-01** | |
| **4 poważny** | | | R-04, R-08, R-09 | R-03 | |
| **3 umiarkowany** | | R-12 | R-10 | R-13 | |
| **2 mały** | | | | R-11 | |
| **1 pomijalny** | | | | | |

> R-13 jest cyfrowym wariantem fałszywej telemetrii ciśnienia HVAC opisanym w etapie 4; R-02 dotyczy odrębnego aktywa, czyli ciśnienia tlenu. R-13 ocenia skutek dla nadzoru (S=3), a nie niepotwierdzony bezpośredni wpływ na lokalną regulację.

## 5. Reguła wyznaczania SL-T

| Najwyższe ryzyko, którego skutek wystąpi w strefie | Napastnik, przed którym strefa musi się obronić | SL-T |
|---|---|:-:|
| krytyczne **i** skutek 5 (życie) | APT / zorganizowana grupa z wiedzą ICS i dużymi zasobami | **4** |
| krytyczne lub wysokie przy skutku ≥ 4, albo strefa chroni dostęp do stref SL 4 (egzekwuje ich bezpieczeństwo lub leży na drodze ataku) | grupa ransomware z wiedzą o OT | **3** |
| średnie | napastnik z prostymi narzędziami | **2** |
| niskie | przypadkowe naruszenie | **1** |

Dodatkowe zasady:

- **Kanał** ma SL równy najwyższemu SL-T łączonych stref (C-03, C-04, C-09, C-14 = SL 4).
- Strefa, która nie ma trwałego połączenia ze strefą krytyczną, nie dziedziczy jej SL-T – ryzyko przenosi się przez kanał, więc to kanał dostaje wyższy poziom.

## 6. SL-T stref – uzasadnienie

| Strefa | Ryzyka (skutek w strefie) | SL-T | Uzasadnienie |
|---|---|:-:|---|
| Z5 HVAC krytyczny | R-01 (20), R-05 (15), R-04, R-08 | **4** | Skutek katastrofalny (życie), ryzyko krytyczne, protokoły bez uwierzytelnienia; scenariusz wprost wymaga najwyższego SL-T |
| Z6 Gazy medyczne | R-02 (15), R-05 (15), R-07, R-08 | **4** | Jak wyżej; dodatkowo ukryty kanał zewnętrzny (GSM) i węzły IoT dostępne fizycznie |
| Z3 Usługi centralne OT | R-03 (16), R-04, R-13 (12) | **3** (FR1–FR3: 4) | Skutek 4 – utrata nadzoru, ale pętle regulacji działają lokalnie (tryb wyspowy). Broker i PKI egzekwują tożsamość i ACL dla stref SL 4, dlatego identyfikacja, autoryzacja i integralność mają poziom 4 |
| Z7 Zasilanie gwarantowane | R-06 (10), R-10 | **3** | Skutek 5, ale prawdopodobieństwo niskie po zaprojektowaniu strefy tylko do odczytu: SZR i rozruch agregatów działają sprzętowo, bez sieci. Jeśli zapis Modbus musiałby zostać – SL-T rośnie do 4 |
| Z4 Nadzór i inżynieria | R-05 (droga ataku) | **3** | Brak trwałego połączenia z Z5/Z6 – dostęp tylko kanałem C-09 (SL 4, domyślnie zamknięty). Gdyby C-09 był stale otwarty, Z4 musiałaby mieć SL-T 4 |
| Z2 IDMZ | R-03, R-05 (droga ataku z IT i Internetu) | **3** | Pierwsza linia obrony przed ransomware z IT i przed nadużyciem dostępu serwisowego |
| Z9 Kontrola dostępu | R-09 (12) | **3** | Chroni fizyczny dostęp do Z3, Z6, Z7; przetwarza dane osobowe |
| Z10 Monitoring i Edge AI | R-12 (6) | **3** | Samo ryzyko jest średnie, ale monitoring musi wytrzymać napastnika, który atakuje strefy SL 3–4 i zechce go wyłączyć |
| Z11 Zarządzanie siecią | droga do zmiany reguł FW-2 | **3** | Przejęcie zarządzania otwiera wszystkie kanały |
| Z8 HVAC ogólny | R-11 (8) | **2** | Skutek mały (komfort); wydzielona, żeby nie obniżała poziomu Z5 |

## 7. Wektory SL-T (FR1–FR7)

IEC 62443-3-3 ocenia poziom osobno w siedmiu obszarach (Foundational Requirements). Wektor pokazuje, gdzie strefa naprawdę potrzebuje ochrony.

| Strefa | FR1 identyfikacja i uwierzytelnienie | FR2 kontrola użycia | FR3 integralność | FR4 poufność | FR5 ograniczony przepływ | FR6 reakcja na zdarzenia | FR7 dostępność |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Z5 HVAC krytyczny | 4 | 4 | 4 | 3 | 4 | 4 | 4 |
| Z6 Gazy medyczne | 4 | 4 | 4 | 3 | 4 | 4 | 4 |
| Z3 Usługi centralne OT | 4 | 4 | 4 | 3 | 3 | 3 | 3 |
| Z7 Zasilanie | 3 | 3 | 3 | 3 | 3 | 3 | 3 |
| Z4 Nadzór i inżynieria | 3 | 3 | 3 | 3 | 3 | 3 | 2 |
| Z2 IDMZ | 3 | 3 | 3 | 3 | 3 | 3 | 2 |
| Z9 Kontrola dostępu | 3 | 3 | 3 | 3 | 3 | 3 | 2 |
| Z10 Monitoring i Edge AI | 3 | 3 | 3 | 2 | 3 | 4 | 3 |
| Z11 Zarządzanie siecią | 3 | 3 | 3 | 3 | 3 | 3 | 2 |
| Z8 HVAC ogólny | 2 | 2 | 2 | 1 | 2 | 2 | 2 |

Najważniejsze decyzje w wektorach:

- **FR4 = 3 w Z5/Z6, a nie 4.** Wartość ciśnienia czy temperatury nie jest tajemnicą; liczą się integralność i dostępność. Poufność ma jednak znaczenie dla rekonesansu (stan sal, harmonogram pracy), więc nie schodzimy niżej niż 3.
- **FR7 = 4 w Z5/Z6.** Przestój funkcji to bezpośrednie zagrożenie życia – stąd tryb wyspowy, praca lokalnych pętli, ochrona przed DoS i zapasowa ścieżka alarmowa GSM (C-14), niezależna od sieci OT.
- **FR6 = 4 w Z10.** Zadaniem strefy jest szybka detekcja; to tu działa „nadrzędny strażnik” AI.
- **FR7 = 2 w Z2, Z4, Z9, Z11.** Ich chwilowa niedostępność nie zatrzymuje procesów fizycznych.

## 8. Kluczowe wymagania dla SL 4 i ich realizacja

| FR | Wymaganie IEC 62443-3-3 | Realizacja w projekcie | Etap |
|---|---|---|---|
| FR1 | SR 1.2 RE1 – unikalna identyfikacja i uwierzytelnienie urządzeń | mTLS: certyfikat X.509 dla każdego urządzenia, CN = ID z inwentaryzacji | 3 |
| FR1 | SR 1.1 RE3 – uwierzytelnianie wieloskładnikowe ludzi we wszystkich sieciach | MFA do dashboardu Node-RED, SSH i bastionu; PIN/karta na panelach sal | 3 / rozszerzenie |
| FR1 | SR 1.8, SR 1.9 – certyfikaty PKI i siła uwierzytelnienia kluczem publicznym (RE1: sprzętowa ochrona klucza) | Prywatne PKI z Root CA offline, CRL; klucz prywatny chroniony sprzętowo (peryferium DS i eFuse w ESP32-S3) | 3 |
| FR2 | SR 2.1 RE4 – podwójne zatwierdzenie | Zmiana trybu sali lub kierunku ciśnienia wymaga zatwierdzenia przez drugą osobę (Node-RED); `approved_by` w treści polecenia | 3 |
| FR2 | SR 2.1 – egzekwowanie autoryzacji | ACL brokera: domyślnie brak uprawnień, uprawnienia per CN | 3 |
| FR3 | SR 3.1 RE1 – kryptograficzna ochrona integralności komunikacji | TLS 1.2+ (preferowany 1.3) na wszystkich kanałach przez granice stref | 3 |
| FR3 | SR 3.5 – walidacja wejścia; SR 3.6 – deterministyczne wyjście | Brama odrzuca nastawy spoza zakresu; sterowniki przechodzą w zdefiniowany tryb bezpieczny przy utracie komunikacji | 3 |
| FR3 | SR 3.4 – integralność oprogramowania i informacji | Secure boot v2 i szyfrowanie flash ESP32, podpisany firmware z modelem AI | 5 / rozszerzenie |
| FR5 | SR 5.1 RE3 – logiczna i fizyczna izolacja sieci krytycznych | VLAN-y Z5/Z6 na dedykowanych portach i przełącznikach, FW-2, zakaz Wi-Fi | 2 (projekt), lab |
| FR5 | SR 5.2 – ochrona granic: RE1 deny by default, RE2 tryb wyspowy, RE3 fail close | Reguły FW-2 i ACL; pętle regulacji działają bez sieci; awaria zapory blokuje ruch zamiast go przepuszczać | 2–3 |
| FR6 | SR 6.1, SR 6.2 – dostęp do logów, ciągły monitoring | SIEM (MON-03), IDS (MON-04), Strażnik AI (MON-01) | 4–5 |
| FR7 | SR 7.1 – ochrona przed DoS | Limity połączeń i rozmiaru wiadomości w brokerze, storm control na przełącznikach | 3–4 |
| FR7 | SR 7.3, SR 7.4 – kopie zapasowe i odtwarzanie | Automatyczne, weryfikowane kopie konfiguracji (OT-06) | rozszerzenie |
| FR7 | SR 7.8 – inwentaryzacja komponentów | [01-inwentaryzacja-aktywow.md](01-inwentaryzacja-aktywow.md) | 1 ✔ |

> Przypisanie wymagań rozszerzonych (RE) do poziomów SL warto potwierdzić w załączniku normy IEC 62443-3-3 przed obroną.

## 9. Luka SL-C → SL-T i środki kompensujące

Większość komponentów nie osiąga sama SL 4 (SL-C – capability). Poziom osiągnięty strefy (SL-A) budujemy architekturą: **SL-A strefy = możliwości komponentów + środki kompensujące**.

| Komponent | Szacowany SL-C | Brakuje | Środek kompensujący |
|---|:-:|---|---|
| Sterowniki BACnet/Modbus (HVK-05/06, GAZ-04, ZAS-01) | 1 | Uwierzytelnienia i autoryzacji | Izolacja w strefie, brama z białą listą obiektów i funkcji, DPI na FW-2, kanał C-09 domyślnie zamknięty |
| ESP32 (stan obecny) | 1 | Ochrony klucza i firmware | ESP32-S3: secure boot v2, szyfrowanie flash, klucz w peryferium DS; plomba obudowy; Ethernet zamiast Wi-Fi |
| EMQX (broker) | 2 | MFA dla panelu administracyjnego, odporności na DoS | FW-2 z limitem połączeń, limity per klient w EMQX, klaster 2 węzłów, monitoring IDS i SIEM |
| Node-RED | 1–2 | MFA i podwójnego zatwierdzania | Reverse proxy z MFA, logika zatwierdzeń w flow, wyłączone węzły `exec`, flow w repozytorium |
| Panele sal (HVK-07) | 1 | Uwierzytelnienia operatora | PIN/karta, zakres zmian ograniczony w sterowniku; zmiana kierunku ciśnienia tylko przez OT-02 z podwójnym zatwierdzeniem |
| Moduły alarmowe GSM (HVK-10, GAZ-09, ZAS-06) | 1 | Zabezpieczenia konfiguracji zdalnej (typowo SMS z hasłem) i integralności SMS | Brak połączenia z LAN strefy – alarm tylko stykami; zdalna konfiguracja wyłączona, SIM bez transmisji danych; zagłuszenie odbiera tylko zapas (podstawowa ścieżka i panele lokalne działają), a fałszywy SMS kończy się sprawdzeniem alarmu na miejscu |

## 10. Ograniczenia analizy

- Oceny S i P są eksperckie (zespołu), a skale jakościowe – wynik zależy od założeń z [00](00-scenariusz-i-zalozenia.md).
- Pełne SL 4 wymaga komponentów certyfikowanych wg IEC 62443-4-2 i procesów organizacyjnych (IEC 62443-2-1); w laboratorium demonstrujemy wybrane środki techniczne.
- Centralny broker to pojedynczy punkt awarii **nadzoru** (nie sterowania); w projekcie klaster 2 węzłów, w labie jeden.
- Zagłuszanie radiowe i ataki czysto fizyczne (sabotaż zaworu) są poza zasięgiem zabezpieczeń sieciowych – pokrywa je ochrona fizyczna i lokalne alarmy.
- Wyroby medyczne podłączone do sieci (IoMT) nie zostały ocenione.

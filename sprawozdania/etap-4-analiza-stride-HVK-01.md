# Etap 4 Analiza ryzyka STRIDE

Czujnik różnicy ciśnień powietrza w systemie Smart-Med

Analiza zagrożeń dla czujnika HVK-01 i jego toru pomiarowego w infrastrukturze krytycznej szpitala wojewódzkiego. Opracowanie obejmuje pierwszy podpunkt etapu 4 — identyfikację zagrożeń metodą STRIDE, ocenę ryzyka oraz dobór środków ochrony.

## Zakres i charakterystyka aktywa

Czujnik mierzy różnicę ciśnień między salą a otoczeniem. Wynik trafia do lokalnego sterownika wentylacji i służy utrzymaniu kaskady ciśnień. W projekcie przyjęto nadciśnienie w salach OR1–OR7, przełączalny tryb sali OR8 oraz podciśnienie w izolatkach IZ1–IZ4.

| Parametr | Charakterystyka |
| --- | --- |
| Aktywo | HVK-01 — czujniki różnicy ciśnień Δp, 12 sztuk |
| Lokalizacja | 8 sal operacyjnych OR1–OR8 i 4 izolatki IZ1–IZ4 |
| Klasyfikacja | Purdue L0 · strefa Z5 HVAC krytyczny · klasa K1 |
| Wymagania | Docelowy SL-T strefy 4 · MTD = 0, praca ciągła |
| Pomiar i interfejs | Δp [Pa] · sygnał analogowy 4–20 mA do HVK-05 |
| Właściciel | Dział Techniczny |

## Tor pomiarowy i granice analizy

HVK-01 → sygnał 4–20 mA → HVK-05 → BACnet MS/TP i router BACnet/IP → HVK-08 → MQTT → OT-01 → Node-RED OT-02 i historian OT-03.

Analiza obejmuje przepływy F-01–F-03 oraz wpływ poleceń F-04 i dostępu serwisowego F-18. Ochrony wymagają sygnał analogowy, nastawy, tożsamość bramy, telemetria i historia zmian. Granice zaufania występują przy dostępie fizycznym do czujnika, dostępie człowieka do konfiguracji oraz komunikacji Z5 z usługami OT w Z3.

## Stan początkowy

Przyjęto stan opisany w dokumentacji projektu — fizyczną dostępność czujników, sygnał analogowy bez uwierzytelnienia, płaską sieć, BACnet bez kontroli tożsamości nadawcy, anonimowy MQTT 1883 bez TLS i ACL, edytor Node-RED bez logowania oraz brak centralnych logów. Zabezpieczenia docelowe traktujemy jako środki do wdrożenia i weryfikacji.

## Metoda oceny ryzyka

STRIDE porządkuje zagrożenia w sześciu kategoriach. Ryzyko obliczamy zgodnie z metodyką projektu jako R = P × S. Prawdopodobieństwo P i skutek S oceniamy w skali 1–5. Wartości są oceną ekspercką dla stanu początkowego.

| Ocena | Prawdopodobieństwo P | Skutek S |
| --- | --- | --- |
| 1 | Rzadkie | Pomijalny |
| 2 | Mało prawdopodobne | Mały — zakłócenie komfortu |
| 3 | Możliwe | Umiarkowany — utrata nadzoru |
| 4 | Prawdopodobne | Poważny — odwołane zabiegi, uszczerbek na zdrowiu |
| 5 | Prawie pewne | Katastrofalny — zagrożenie życia |

Poziomy ryzyka: 1–4 niskie · 5–9 średnie · 10–14 wysokie · 15–25 krytyczne.

## Tabela STRIDE

| Kategoria | Zagrożenie i możliwy skutek | P | S | Ryzyko |
| --- | --- | --- | --- | --- |
| S — Spoofing<br>Podszywanie się | Podmiana czujnika lub zastąpienie sygnału 4–20 mA fałszywym pomiarem. Sterownik reguluje wentylację na podstawie błędnej wartości, co może zaburzyć kaskadę ciśnień. | 3 | 5 | 15<br>krytyczne |
| S — Spoofing (MQTT, R-13) | Host z dostępu do płaskiej sieci publikuje fałszywą wartość na temat bramy. Może wprowadzić w błąd nadzór i operatora; próba nie zmienia analogowego wejścia HVK-05 ani nie dowodzi bezpośredniego wpływu na wentylację. | 4 | 3 | 12 / wysokie |
| T — Tampering<br>Modyfikacja | Nieuprawniona zmiana nastawy Δp lub konfiguracji HVK-05 przez BACnet albo narzędzia serwisowe. Możliwa utrata nadciśnienia lub podciśnienia i odwrócenie kierunku przepływu powietrza. | 4 | 5 | 20<br>krytyczne |
| R — Repudiation<br>Zaprzeczalność | Zmiana konfiguracji bez wiarygodnego zapisu autora operacji. Wspólne konta i niepełne logi utrudniają wyjaśnienie incydentu oraz wydłużają diagnostykę i odtworzenie pracy. | 4 | 3 | 12<br>wysokie |
| I — Information Disclosure<br>Ujawnienie informacji | Odczyt telemetrii i tematów przez anonimowy broker lub podsłuch MQTT. Ujawnienie struktury komunikacji i pracy instalacji ułatwia przygotowanie kolejnego ataku. | 4 | 2 | 8<br>średnie |
| D — Denial of Service<br>Odmowa usługi | Odłączenie zasilania lub przerwanie przewodu czujnika. Utrata pomiaru dla lokalnej regulacji może zaburzyć warunki ciśnieniowe; skutek zależy od reakcji sterownika na awarię wejścia. | 3 | 5 | 15<br>krytyczne |
| D — Denial of Service (MQTT, R-04) | Zablokowanie raportowania lub przeciążenie brokera może odebrać nadzorowi aktualne dane; lokalna regulacja pozostaje sprawna. | 3 | 4 | 12 / wysokie |
| E — Elevation of Privilege<br>Podniesienie uprawnień | Uzyskanie funkcji administracyjnych przez niezabezpieczony Node-RED lub przejętą stację NAD-02. Możliwe zmiany logiki, nastaw i alarmów oraz ukrywanie nieprawidłowości. | 3 | 5 | 15<br>krytyczne |

Ocena T odpowiada ryzyku R-01, E rozwija R-05, cyfrowe podszywanie się pod telemetrię Δp odpowiada nowemu R-13, a cyfrowa odmowa usługi rozwija R-04 z rejestru ryzyk. Dla wariantów fizycznych i cyfrowych P×S oceniono oddzielnie. R-13 obejmuje wpływ na nadzór, nie niepotwierdzony wpływ na lokalną regulację.

## Środki ograniczające ryzyko

| Kategoria | Zabezpieczenia |
| --- | --- |
| S | Zabezpieczenie obudowy, zacisków i przewodów; kontrola dostępu serwisowego, plomby i porównanie z niezależnym pomiarem referencyjnym. W telemetrii — indywidualna tożsamość bramy, mTLS i ACL. |
| T | Izolacja Z5, ograniczony kanał serwisowy C-09, lista dozwolonych obiektów i zakresów zapisu w bramie, kontrola wersji konfiguracji oraz podwójne zatwierdzanie zmian krytycznych. |
| R | Imienne konta, ewidencja prac i kalibracji, zapis wartości przed zmianą i po niej, synchronizacja czasu oraz centralne logi chronione przed modyfikacją. |
| I | mTLS między HVK-08 i OT-01, wyłączenie dostępu anonimowego, ACL ograniczające subskrypcję oraz kontrola dostępu do historii pomiarów. |
| D | Ochrona okablowania i zasilania, diagnostyka pętli prądowej, lokalny alarm i przetestowana reakcja sterownika na utratę pomiaru. Dla MQTT — limity brokera, monitorowanie dostępności raportów, kopia konfiguracji i zachowanie lokalnej regulacji. Rozważyć redundancję pomiarową. |
| E | Uwierzytelnianie i role w Node-RED, MFA, ochrona stacji inżynierskiej, dostęp przez bastion, czasowe otwieranie C-09 i zasada najmniejszych uprawnień. |

## Uzasadnienie i priorytety

Najwyższy priorytet ma ograniczenie możliwości zmiany nastaw i konfiguracji HVK-05 — ryzyko 20 punktów. Płaska sieć i niezabezpieczony BACnet tworzą drogę do ingerencji w lokalną regulację. Równolegle należy chronić czujnik i przewody przed fizyczną podmianą sygnału lub odłączeniem. Cyfrowa fałszywa telemetria MQTT ma odrębną ocenę 12 punktów (R-13), ponieważ wykonana próba wpływała na nadzór, a nie na analogowe wejście sterownika.

mTLS i ACL zabezpieczają cyfrową komunikację bramy z brokerem. Odcinek analogowy wymaga ochrony fizycznej i kontroli wiarygodności wskazań. Fałszywy sygnał wejściowy może zostać przesłany poprawnie zabezpieczonym kanałem jako autentyczny pomiar.

Utrata MQTT ogranicza nadzór centralny, podczas gdy lokalna regulacja działa w HVK-05. Awaria samego HVK-01 odbiera sterownikowi sygnał sprzężenia zwrotnego. Projekt przewiduje dodatkowo zapasowe powiadamianie przez HVK-10 i kanał GSM C-14. Redundancja pomiaru i pomiar referencyjny są dodatkowymi propozycjami wynikającymi z analizy.

## Wnioski

Cztery kategorie zagrożeń osiągają poziom krytyczny. Ochrona HVK-01 wymaga zapewnienia integralności i dostępności całego toru pomiarowego. Priorytetowe działania obejmują ochronę fizyczną, segmentację, kontrolę zmian i uprawnień oraz wykrywanie utraty pomiaru. Ryzyko rezydualne należy ocenić po testach reakcji sterownika, blokowania nieuprawnionych operacji i kompletności logów.

## Podstawa opracowania

Dokumentacja Smart-Med — scenariusz i założenia (docs/00), inwentaryzacja (docs/01 i aktywa.csv), przepływy danych (docs/02), strefy i kanały (docs/04), analiza ryzyka i SL-T (docs/05) oraz decyzje projektowe (docs/07).

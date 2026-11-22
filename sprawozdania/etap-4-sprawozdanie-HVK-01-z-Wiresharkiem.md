# Etap 4 Modelowanie zagrożeń i incydent

Smart-Med • Czujnik różnicy ciśnień powietrza HVK-01

Sprawozdanie obejmuje analizę STRIDE, przypisanie zagrożeń do MITRE ATT&CK for ICS oraz dwie kontrolowane próby laboratoryjne. W wariancie bez zabezpieczeń (18.11.2026) broker przyjął fałszywy pomiar i przekazał go odbiornikowi. W powtórzeniu po mTLS i ACL (22.11.2026) broker odrzucił publikację klienta bez prawa zapisu, a odbiornik jej nie otrzymał.

## Obiekt analizy

| Parametr | Opis |
| --- | --- |
| Aktywo | HVK-01 — czujniki różnicy ciśnień Δp w OR1–OR8 i IZ1–IZ4, 12 sztuk. |
| Klasyfikacja | Purdue L0, Z5 HVAC krytyczny, K1. Docelowy SL-T strefy 4, MTD = 0. |
| Funkcja | Pomiar Δp sala–otoczenie w Pa, wykorzystywany przez lokalną regulację wentylacji. Właściciel — Dział Techniczny. |
| Tor pomiarowy | HVK-01 → 4–20 mA → HVK-05 → BACnet MS/TP i router BACnet/IP → HVK-08 → MQTT → OT-01. |
| Warstwa nadzoru w projekcie | Node-RED OT-02 i historian OT-03. |
| Odwzorowanie w próbie | Publikacje mosquitto_pub symulują dane bramy i klienta atakującego. mosquitto_sub pełni rolę odbiornika nadzoru. |

## Środowisko laboratoryjne

W wariancie przed zabezpieczeniami użyto Windows PowerShell 5.1, Mosquitto 2.1.2 oraz Wiresharka. Broker nasłuchiwał na 127.0.0.1:1883. Klient gw-hvk-01 reprezentował prawidłowe źródło, test-injector-01 realizował fałszywą publikację, a monitor-01 odbierał dane. Wszystkie procesy działały na jednym komputerze. Powtórzenie na porcie 8883 opisano w sekcji 4.7.

Wartości +15 Pa i +2 Pa były zadanymi danymi symulacji. Próbę wykonano w cyfrowej części toru pomiarowego. Zakres pomiaru efektu obejmował przyjęcie i dostarczenie wiadomości MQTT. Zachowanie fizycznej wentylacji, alarmów Node-RED i historianu pozostaje poza zakresem wykonanej próby.

## Konfiguracja brokera

```text
listener 1883 127.0.0.1
allow_anonymous true
persistence false
connection_messages true
log_type all
log_timestamp true
log_dest stdout
```

Dostęp anonimowy i brak reguł ACL odwzorowują podatny stan początkowy projektu. Przechwycenie komunikacji wykonano na interfejsie loopback.

## 4.1 Analiza ryzyka metodą STRIDE

Analiza obejmuje HVK-01 i elementy wpływające na jego dane. W stanie początkowym przyjęto dostępność fizyczną czujników, płaską sieć, BACnet bez uwierzytelnienia, MQTT bez TLS i ACL, współdzielone konta i brak centralnych logów.

Ryzyko R = P × S. Prawdopodobieństwo P oceniono od 1 — rzadkie do 5 — prawie pewne. Skutek S oceniono od 1 — pomijalny, przez 2 — mały, 3 — utrata nadzoru i 4 — poważne zakłócenia lub uszczerbek na zdrowiu, do 5 — zagrożenie życia. Progi wynoszą 1–4 niskie, 5–9 średnie, 10–14 wysokie oraz 15–25 krytyczne. Oceny są eksperckie i dotyczą scenariusza projektowego.

| Kategoria | Zagrożenie i możliwy skutek | P | S | Ryzyko |
| --- | --- | --- | --- | --- |
| S — Spoofing (tor fizyczny) | Podmiana czujnika lub sygnału 4–20 mA może wpłynąć na lokalną regulację i kaskadę ciśnień. | 3 | 5 | 15 — krytyczne |
| S — Spoofing (MQTT, R-13) | Host z dostępu do płaskiej sieci publikuje fałszywą wartość na temat bramy. Może wprowadzić w błąd nadzór i operatora; próba nie zmienia analogowego wejścia HVK-05. | 4 | 3 | 12 — wysokie |
| T — Tampering<br>Modyfikacja | Nieuprawniona zmiana nastawy Δp lub konfiguracji HVK-05 przez BACnet albo narzędzia serwisowe. Możliwa utrata nadciśnienia lub podciśnienia i odwrócenie kierunku przepływu powietrza. | 4 | 5 | 20 — krytyczne |
| R — Repudiation<br>Zaprzeczalność | Zmiana konfiguracji bez wiarygodnego zapisu autora operacji. Wspólne konta i niepełne logi utrudniają wyjaśnienie incydentu oraz wydłużają diagnostykę i odtworzenie pracy. | 4 | 3 | 12 — wysokie |
| I — Information Disclosure<br>Ujawnienie informacji | Odczyt telemetrii i tematów przez anonimowy broker lub podsłuch MQTT. Ujawnienie struktury komunikacji i pracy instalacji ułatwia przygotowanie kolejnego ataku. | 4 | 2 | 8 — średnie |
| D — Denial of Service (tor fizyczny) | Odłączenie zasilania lub przerwanie przewodu czujnika może pozbawić lokalny sterownik pomiaru. Skutek zależy od jego reakcji na awarię wejścia. | 3 | 5 | 15 — krytyczne |
| D — Denial of Service (MQTT, R-04) | Zablokowanie raportowania lub przeciążenie brokera może odebrać nadzorowi aktualne dane; lokalna regulacja pozostaje sprawna. | 3 | 4 | 12 — wysokie |
| E — Elevation of Privilege<br>Podniesienie uprawnień | Uzyskanie funkcji administracyjnych przez niezabezpieczony Node-RED lub przejętą stację NAD-02. Możliwe zmiany logiki, nastaw i alarmów oraz ukrywanie nieprawidłowości. | 3 | 5 | 15 — krytyczne |

Ryzyko T rozwija R-01, E odnosi się do R-05, cyfrowe podszywanie się pod telemetrię Δp do R-13, a cyfrowa odmowa usługi do R-04. P i S dla wariantów fizycznych i cyfrowych oceniono oddzielnie. Skutek fałszywej publikacji MQTT w tej próbie dotyczy nadzoru; nie zmieniono analogowego wejścia sterownika ani nie mierzono wpływu na proces fizyczny.

## 4.2 Przypisanie zagrożeń do MITRE ATT&CK for ICS

Wymodelowano poniższe zachowania napastnika w torze HVK-01. Scenariusze cyfrowe rozwijają kategorie STRIDE. Przypisania R i E zawierają warunki wymagane do zastosowania techniki. Identyfikatory zweryfikowano w katalogu MITRE 18.11.2026 r.

| ID i STRIDE | Scenariusz i warunki realizacji | Skutek | Technika MITRE ATT&CK for ICS |
| --- | --- | --- | --- |
| Z-01 / R-13<br>S, T | Napastnik z dostępem do płaskiej sieci publikuje fałszywe wartości Δp na temacie smartmed/hvk/or3/gw-hvk-01/tele/dp_pa. Wykorzystuje anonimowy MQTT 1883 i brak ACL, aby dane wyglądały jak telemetria HVK-08. | Operator widzi fałszywy stan ciśnienia. Nieprawidłowość może zostać ukryta w systemie nadzoru. | T1692.002 — Unauthorized Message: Reporting Message [1] |
| Z-02<br>T | Napastnik z dostępem do sieci BACnet wysyła nieuprawnione polecenie zmiany nastawy Δp w HVK-05. Wykorzystuje brak uwierzytelnienia i ograniczeń zapisu opisany w stanie początkowym. | Sterownik reguluje wentylację według zmienionej nastawy. Możliwe zaburzenie kaskady ciśnień. | T0836 — Modify Parameter [2]<br>T1692.001 — Unauthorized Message: Command Message [3] |
| Z-03<br>R | Po zmianie konfiguracji napastnik usuwa lokalne zapisy operacji z NAD-02 lub OT-02. Scenariusz zakłada uzyskanie uprawnień do modyfikacji tych zapisów oraz brak zabezpieczonej kopii centralnej. | Utrudnione odtworzenie przebiegu zmiany i powiązanie jej z wykonawcą. | T0872 — Indicator Removal on Host [4] |
| Z-04<br>I | Napastnik przechwytuje ruch MQTT 1883 w punkcie sieci, przez który przechodzi telemetria HVK-08. Odczytuje wartości Δp, znaczniki czasu, tematy i identyfikatory. Warunkiem jest widoczność przechwytywanego ruchu. | Ujawnienie parametrów procesu i struktury komunikacji, przydatnych do przygotowania fałszywej telemetrii. | T0842 — Network Sniffing [5] |
| Z-05<br>D | Wariant A — napastnik po przejęciu bramy lub urządzenia na drodze transmisji blokuje raportowanie Δp. Wariant B — przeciąża OT-01 żądaniami, wykorzystując niewystarczające ograniczenia zasobów. | Brak aktualnych pomiarów w nadzorze centralnym. Lokalna regulacja w HVK-05 działa przy zachowaniu sprawnego czujnika i sterownika. | A: T1691.002 — Block Operational Technology Message: Reporting Message [6]<br>B: T0814 — Denial of Service [7] |
| Z-06<br>E | Wariant A — napastnik używa przejętego konta administratora NAD-02 do dostępu do narzędzi inżynierskich. Wariant B — wykorzystuje podatność oprogramowania na NAD-02, aby przejść z konta użytkownika do uprawnień administratora. Istnienie takiej podatności jest dodatkowym założeniem scenariusza. | Uzyskanie możliwości ingerencji w konfigurację i obsługę pomiarów HVK-01 oraz nastawy HVK-05. | A: T0859 — Valid Accounts [8]<br>B: T0890 — Exploitation for Privilege Escalation [9] |

Fizyczna podmiana sygnału i przerwanie przewodu z analizy STRIDE wymagają odrębnego opisu ingerencji analogowej. W wykonanej próbie zrealizowano cyfrowy scenariusz Z-01 — fałszywe raportowanie T1692.002.

## 4.3 Plan kontrolowanego ataku

Cel — sprawdzić, czy klient spoza przyjętej roli bramy może opublikować fałszywy pomiar na jej temacie i czy odbiornik go otrzyma. Warunkiem jest dostęp do lokalnego brokera z allow_anonymous true i bez ACL. Temat testu to smartmed/hvk/or3/gw-hvk-01/tele/dp_pa.

| Krok | Zaplanowane działanie | Dowód |
| --- | --- | --- |
| Przygotowanie | Uruchomić broker, odbiornik, zapis logów i przechwytywanie loopback. Zachować konfigurację. | mosquitto.conf, broker.log, PCAPNG |
| Stan normalny | Wysłać +15 Pa jako gw-hvk-01. | Odbiór wiadomości i zrzut 01 |
| Odchylenie | Wysłać +2 Pa jako gw-hvk-01. | Odbiór wiadomości i zrzut 02 |
| Wstrzyknięcie | Wysłać +15 Pa jako test-injector-01 na ten sam temat. | Log klienta, brokera, odbiornika i zrzut 03 |
| Potwierdzenie | Ponownie wysłać +2 Pa ze źródła gw-hvk-01. | Odbiór wiadomości i zrzut 04 |
| Przywrócenie | Wysłać +15 Pa jako gw-hvk-01 i zakończyć zbieranie dowodów. | Odbiór wiadomości, zrzut 05, zapis PCAPNG |

Kryterium powodzenia — dostarczenie do monitor-01 wiadomości +15 Pa od test-injector-01 pomiędzy dwoma publikacjami +2 Pa ze źródła prawidłowego. Klienci mają różne Client ID, co pozwala powiązać ich sesje z logami. Wykorzystujemy QoS 1 i retain=false.

Wariant przed zabezpieczeniami wykonano jako pięć ręcznych publikacji z odbiornikiem terminalowym. Dnia 22.11.2026 r. wykonano także osobne powtórzenie po mTLS i ACL: trzy dozwolone publikacje bramy oraz jedną odrzuconą publikację klienta testowego. Nie uruchamiano Node-RED ani alarmów, więc ich reakcji nadal nie zweryfikowano.

## 4.4 Wykonanie próby laboratoryjnej

W PowerShell użyto funkcji Wyslij-Pomiar. Przygotowywała JSON z polami ts, v, u, q i seq, przekazywała go przez standardowe wejście do mosquitto_pub z opcją -s, a czas, nazwę klienta, wartość i kod zakończenia zapisywała w przebieg.log. Wszystkie pięć publikacji zakończyło się kodem 0.

```text
Wyslij-Pomiar gw-hvk-01 15 1
Wyslij-Pomiar gw-hvk-01 2 2
Wyslij-Pomiar test-injector-01 15 1
Wyslij-Pomiar gw-hvk-01 2 3
Wyslij-Pomiar gw-hvk-01 15 4
```

Odbiornik monitor-01 subskrybował temat z QoS 1 i zapisywał otrzymane dane w odbiornik.log. W Wiresharku użyto filtra tcp.port == 1883. Zrzuty przedstawiają kolejne etapy tej samej próby.

## 4.5 Raport z incydentu i próbki logów

## Oś czasu

| Czas Europe/Warsaw | Źródło | Wartość | seq | Zdarzenie |
| --- | --- | --- | --- | --- |
| 15:14:30 | gw-hvk-01 | 15 Pa | 1 | Stan normalny |
| 15:15:24 | gw-hvk-01 | 2 Pa | 2 | Spadek |
| 15:16:10 | test-injector-01 | 15 Pa | 1 | Fałszywa telemetria |
| 15:16:48 | gw-hvk-01 | 2 Pa | 3 | Potwierdzenie spadku |
| 15:17:58 | gw-hvk-01 | 15 Pa | 4 | Przywrócenie |

Próba odbyła się 18.11.2026 r. Od pierwszej do ostatniej publikacji upłynęło około 3 min 28 s. Znaczniki ts w danych zapisano w UTC, co odpowiada czasowi lokalnemu pomniejszonemu o godzinę.

## Cel i wykorzystana słabość

Klient testowy miał wprowadzić wiarygodnie wyglądającą wartość +15 Pa do strumienia telemetrii OR3. Broker dopuszczał klientów anonimowych i nie ograniczał publikacji do tożsamości bramy. Nadawca wybrał więc istniejący temat gw-hvk-01, zachowując własny Client ID test-injector-01. Sam identyfikator bramy w nazwie tematu nie stanowił kontroli dostępu.

## Fragment logu brokera z chwili ataku

```text
1795011370: New client connected from 127.0.0.1:60094 as
test-injector-01 (p4, c1, k60).
1795011370: Received PUBLISH from test-injector-01
(d0, q1, r0, m1, 'smartmed/hvk/or3/gw-hvk-01/tele/dp_pa', ... (73 bytes))
1795011370: Sending PUBLISH to monitor-01
(d0, q1, r0, m3, 'smartmed/hvk/or3/gw-hvk-01/tele/dp_pa', ... (73 bytes))
1795011370: Received PUBACK from monitor-01 (Mid: 3, RC:0)
```

Powyższy fragment zachowuje treść wpisów z dodatkowym łamaniem wierszy dla czytelności. Pokazuje przyjęcie publikacji i potwierdzenie jej odbioru.

## Treść fałszywego pomiaru odebranego przez monitor

```text
{"ts":"2026-11-18T14:16:10.9323239Z",
 "v":15,"u":"Pa","q":"good","seq":1}
```

Odbiornik zapisał kolejność wartości 15 → 2 → 15 → 2 → 15 Pa. Trzecia wiadomość pochodziła od klienta testowego. Anomalia obejmowała także powrót seq z 2 do 1 w tym samym temacie. Prosty odbiornik przyjmował te dane bez walidacji ciągłości licznika.

## Dowody sieciowe i zakres potwierdzonego efektu

| Pakiet | Zdarzenie w pliku test-HVK01.pcapng |
| --- | --- |
| 1708 | CONNECT klienta test-injector-01, strumień TCP 9, port źródłowy 60094. |
| 1714 | PUBLISH od klienta testowego do brokera, fałszywe v=15 i seq=1. |
| 1716 | Przekazanie tego samego pomiaru przez broker do odbiornika na porcie 50320, strumień TCP 3. |
| 1718 | PUBACK brokera dla klienta publikującego. |
| 1724 | PUBACK od odbiornika monitor-01. |
| 2503 i 2505 | Publikacja i przekazanie końcowego pomiaru +15 Pa ze źródła gw-hvk-01, seq=4. |

Odczyt PCAPNG potwierdza wszystkie pięć publikacji i ich przekazanie do odbiornika. Przy analizie liczby pomiarów należy uwzględnić dwie transmisje każdej wiadomości — klient do brokera oraz broker do monitora. Treść JSON i temat są dostępne jawnie w ruchu portu 1883.

## Zaobserwowany skutek i zakończenie

Potwierdzono naruszenie integralności strumienia telemetrii — fałszywa wartość trafiła do odbiornika jako wiadomość z tego samego tematu co prawidłowe odczyty. Powrót do zadanych +15 Pa potwierdzają odbiornik.log, przebieg.log, pakiety 2503 i 2505 oraz zrzut 05. Dane dotyczą symulacji. Wpływ na proces fizyczny i stan alarmów nie był mierzony.

## Zebrane materiały

| Plik lub grupa | Znaczenie dowodowe |
| --- | --- |
| mosquitto.conf | Parametry podatnego brokera i lokalnego listenera. |
| przebieg.log | Pięć operacji z czasem UTC, klientem, wartością, seq i kodem 0. |
| odbiornik.log | Wszystkie pięć wiadomości odebranych przez monitor-01. |
| broker.log | Tożsamości zadeklarowane przez klientów oraz obsługa publikacji. Zapis kończy się na czwartej publikacji. |
| test-HVK01.pcapng | Pełny zapis pięciu publikacji, ich przekazania i potwierdzeń. |
| Zrzuty 01–05 | Wizualne potwierdzenie wariantu przed zabezpieczeniami. |
| test-HVK01/post-mtls-acl/ | Konfiguracje, logi, pcapng i zrzuty powtórzenia po mTLS i ACL. |
| odbiornik-proba-wstepna.log i pomiar.json | Materiały pomocnicze z uruchamiania środowiska, poprzedzające właściwą próbę. |

Wariant podatny i powtórzenie po zabezpieczeniu są udokumentowane oddzielnie. W powtórzeniu broker zalogował TLSv1.3 oraz Denied PUBLISH dla test-injector-01; odbiornik nie zapisał seq=3. Test potwierdza ACL dla klienta z poprawnym certyfikatem, ale bez prawa zapisu. Nie wykonano osobnej próby połączenia bez certyfikatu ani próby ze skradzionym kluczem tożsamości bramy.

## Dokumentacja ekranowa pracy normalnej i odchylenia

![Dowód z testu](../test-HVK01/01-normalna-praca.png)

Rysunek 1. Stan normalny — źródło gw-hvk-01 publikuje +15 Pa, seq=1. Odbiornik zapisuje wiadomość z czasem 14:14:30 UTC.

![Dowód z testu](../test-HVK01/02-spadek-cisnienia.png)

Rysunek 2. Symulowany spadek — odebrano +2 Pa, seq=2, o 14:15:24 UTC.

## Dokumentacja ekranowa incydentu

![Dowód z testu](../test-HVK01/03-falszywy-pomiar.png)

Rysunek 3. Fałszywa publikacja — test-injector-01 wysyła +15 Pa na temat bramy, a odbiornik zapisuje wiadomość o 14:16:10 UTC.

![Dowód z testu](../test-HVK01/04-potwierdzenie-spadku.png)

Rysunek 4. Prawidłowe źródło ponownie publikuje +2 Pa, seq=3. Fałszywa wartość występuje pomiędzy dwoma odczytami spadku.

## Dokumentacja przywrócenia i źródła

![Dowód z testu](../test-HVK01/05-przywrocenie.png)

Rysunek 5. Przywrócenie wartości nominalnej +15 Pa, seq=4, o 14:17:58 UTC.

## Materiały źródłowe

Dokumentacja Smart-Med — docs/00-scenariusz-i-zalozenia.md, docs/01-inwentaryzacja-aktywow.md, docs/02-przeplywy-danych-dfd.md, docs/04-strefy-i-kanaly.md, docs/05-analiza-ryzyka-i-sl-t.md, docs/06-schemat-sieci.md i docs/07-decyzje-projektowe.md. Materiał empiryczny — folder test-HVK01, próba z 18.11.2026 r.

MITRE ATT&CK for ICS — oficjalne opisy technik, dostęp 18.11.2026 r.

[1] T1692.002 — https://attack.mitre.org/techniques/T1692/002/

[2] T0836 — https://attack.mitre.org/techniques/T0836/

[3] T1692.001 — https://attack.mitre.org/techniques/T1692/001/

[4] T0872 — https://attack.mitre.org/techniques/T0872/

[5] T0842 — https://attack.mitre.org/techniques/T0842/

[6] T1691.002 — https://attack.mitre.org/techniques/T1691/002/

[7] T0814 — https://attack.mitre.org/techniques/T0814/

[8] T0859 — https://attack.mitre.org/techniques/T0859/

[9] T0890 — https://attack.mitre.org/techniques/T0890/

Suma SHA-256 zapisu test-HVK01.pcapng

```text
d4dbc63daeefc1bf46f04fd65585a9f65ececdbcae3fd1eb6004c4859dd86b15
```

## Dokumentacja Wireshark połączenie i fałszywy pomiar

![Dowód z testu](../test-HVK01/06-wireshark-connect.png)

Rysunek 6. Wireshark — pakiet 1708 CONNECT. Pole Client ID zawiera test-injector-01. Połączenie prowadzi z portu 60094 do brokera na porcie 1883.

![Dowód z testu](../test-HVK01/07-wireshark-publish.png)

Rysunek 7. Wireshark — pakiet 1714 PUBLISH. Widoczne są temat smartmed/hvk/or3/gw-hvk-01/tele/dp_pa i jawna treść JSON w panelu bajtów: v=15, u=Pa, q=good, seq=1. Jest to fałszywy pomiar wysłany przez klienta testowego.

## Dokumentacja Wireshark przekazanie pomiaru odbiornikowi

![Dowód z testu](../test-HVK01/08-wireshark-forward.png)

Rysunek 8. Wireshark — pakiet 1716 PUBLISH. Broker przekazuje tę samą treść z portu 1883 do odbiornika na porcie 50320. Lista pakietów zawiera także PUBACK 1718 i 1724, potwierdzające obsługę publikacji po obu stronach brokera.

Źródło rysunków 6–8: zapis test-HVK01.pcapng otwarty w Wiresharku. Zrzuty wykonano podczas analizy zapisanego ruchu; kadry obejmują listę pakietów, szczegóły protokołu i bajty wiadomości. Numery pakietów odpowiadają tabeli dowodów sieciowych w sprawozdaniu.


## 4.6 Ścieżka ataku

Diagram zestawia wariant podatny i powtórzenie po zabezpieczeniu. W laboratorium ruch odbywał się przez loopback; role nie oznaczają oddzielnych komputerów.

![Ścieżka ataku i punkt egzekwowania mTLS oraz ACL](../diagramy/sciezka-ataku-hvk-01.png)

Rysunek 9. W wariancie podatnym fałszywa telemetria dochodzi do odbiornika. Po zabezpieczeniu poprawny certyfikat uwierzytelnia klienta, a ACL odrzuca publikację klienta testowego.

## 4.7 Powtórzenie po wdrożeniu mTLS i ACL

Powtórzenie wykonano 22.11.2026 r. na jednym laptopie z Windows PowerShell 5.1 i Mosquitto 2.1.2. Broker nasłuchiwał wyłącznie na `127.0.0.1:8883`, wymagał certyfikatu klienta, używał CN certyfikatu jako nazwy użytkownika i wyłączał dostęp anonimowy. ACL zezwalał `gw-hvk-01` na publikację na własnej gałęzi tematu, `monitor-01` na odczyt, a `test-injector-01` nie miał prawa publikacji.

| Czas UTC | Klient | Wartość | seq | Wynik |
| --- | --- | --- | --- | --- |
| 12:18:13.438 | gw-hvk-01 | +15 Pa | 1 | odebrano; przed rozpoczęciem przechwytywania pcap |
| 12:21:58.073 | gw-hvk-01 | +2 Pa | 2 | broker przyjął; monitor odebrał |
| 12:27:21.492 | test-injector-01 | +15 Pa | 3 | TLS zestawiono, broker zalogował `Denied PUBLISH`; monitor nie odebrał |
| 12:33:26.183 | gw-hvk-01 | +15 Pa | 4 | broker przyjął; monitor odebrał |

W `przebieg-post.log` przy próbie ataku widnieje `kod_pub=0`. Ten kod oznacza zakończenie procesu `mosquitto_pub`, nie potwierdza przyjęcia wiadomości przez brokera. Rozstrzygające są wpis `Denied PUBLISH from test-injector-01` w `broker-post.log` oraz brak `seq=3` w `odbiornik-post.log`. Broker zapisał także negatywny wynik publikacji (`rc135`).

Broker zalogował połączenia klientów przez TLSv1.3. `test-post.pcapng` zawiera 3722 pakiety łącznie; filtr `tcp.port == 8883` pokazuje 141 pakietów. Przechwytywanie rozpoczęto po publikacji `seq=1`, więc plik obejmuje `seq=2`, próbę `seq=3` i przywrócenie `seq=4`, ale nie początkowy pomiar. Oba końce mają adres `127.0.0.1`, ponieważ eksperyment odbył się na jednym komputerze.

![Log brokera z odmową publikacji](../test-HVK01/post-mtls-acl/broker-post-denied.png)

Rysunek 10. Broker zestawił TLSv1.3 z `test-injector-01`, po czym odmówił publikacji na temat bramy.

![Odbiornik po próbie ataku](../test-HVK01/post-mtls-acl/odbiornik-post-denied.png)

Rysunek 11. Odbiornik zachował legalne `seq=1` i `seq=2`; nie otrzymał fałszywego `seq=3`.

![Powrót legalnego pomiaru](../test-HVK01/post-mtls-acl/odbiornik-post-recovery.png)

Rysunek 12. Po odmowie ataku legalna brama opublikowała `seq=4`, który monitor odebrał.

![Przechwycony ruch TLS](../test-HVK01/post-mtls-acl/wireshark-post-tls.png)

Rysunek 13. Wireshark z filtrem `tcp.port == 8883` pokazuje TLSv1.3 i `Application Data`. Pcap używa loopback, więc oba końce mają `127.0.0.1`.

### Granice wniosku

Test potwierdza egzekwowanie ACL dla klienta z certyfikatem podpisanym przez laboratoryjne CA, ale bez prawa zapisu na temat bramy. Nie jest to test odrzucenia klienta bez certyfikatu ani test skopiowanego klucza `gw-hvk-01`. `test-injector-01` miał własny CN, więc ACL rozpoznał go jako inną tożsamość. Pomiary były symulowanymi komunikatami MQTT; nie mierzono reakcji fizycznej wentylacji, Node-RED ani alarmów.

Pcap i cztery zdarzenia są dowodami etapu 4, a nie zbiorem do trenowania detektora. Etap 5 wymaga odrębnego pomiaru co kilka sekund przez 30–60 minut, z oznaczonymi przedziałami normalnej pracy i kontrolowanego ataku.

# 07. Decyzje projektowe (ADR)

> Krótkie zapisy decyzji architektonicznych: kontekst → decyzja → alternatywy → konsekwencje. Na obronie każdy członek zespołu powinien umieć uzasadnić decyzje ze swojej części – ten dokument jest ściągą.

## ADR-01. Centralny broker MQTT w Z3; bramy stref same nawiązują połączenia

- **Kontekst:** scenariusz zakłada protokoły przemysłowe rzutowane na MQTT. Strefy obiektowe muszą wymieniać dane z warstwą nadzoru, ale strefy krytyczne nie powinny przyjmować połączeń z zewnątrz.
- **Decyzja:** jeden broker (klaster 2 węzłów) w Z3. Bramy GW-HVK, GW-GAZ, GW-ZAS, GW-HVO i węzły IoT łączą się **wychodząco** do brokera na TCP 8883. Polecenia do Z5 płyną w sesji zestawionej przez bramę.
- **Alternatywy:** (a) lokalny broker w każdej strefie z mostem do Z3 – większa autonomia, ale więcej elementów do zabezpieczenia i certyfikatów; (b) broker w każdej strefie bez centralnego – brak spójnego nadzoru i korelacji dla AI.
- **Konsekwencje:** prosta segmentacja (jedna reguła na zaporze na strefę), izolacja logiczna stref zależy od ACL brokera – broker i PKI dostają FR1–FR3 na poziomie 4. Broker jest pojedynczym punktem awarii **nadzoru** (nie sterowania). Wariant (a) zostawiamy jako rozszerzenie.

## ADR-02. Gazy medyczne i zasilanie tylko do odczytu

- **Kontekst:** zawory strefowe tlenu są ręczne, a system alarmowy jest wyrobem medycznym. Sterowniki agregatów przyjmują zapis Modbus (np. tryb OFF).
- **Decyzja:** Z6 i Z7 nie przyjmują żadnych poleceń przez sieć. Bramy czytają Modbus wyłącznie funkcjami 3/4, ACL nie daje im subskrypcji `cmd`. Zmiany nastaw robi serwis lokalnie albo kanałem C-09 w oknie serwisowym.
- **Alternatywy:** zdalne potwierdzanie alarmów i zdalna zmiana harmonogramu testów agregatów z dashboardu.
- **Konsekwencje:** usuwamy całą klasę ataków Tampering na O₂ i zasilanie (R-06), Z7 może mieć SL-T 3 zamiast 4. Koszt: mniej wygody dla dyspozytorów.

## ADR-03. mTLS z prywatnym PKI; tożsamość = ID z inwentaryzacji

- **Kontekst:** scenariusz wymaga mTLS. Hasła współdzielone przez bramy (S-02) uniemożliwiają rozliczalność i najmniejsze uprawnienia.
- **Decyzja:** dwupoziomowe PKI – Root CA offline (klucz w sejfie) i Issuing CA w Z3. Każde urządzenie i usługa dostaje własny certyfikat klienta; **CN = identyfikator z inwentaryzacji** (np. `gw-hvk-01`), a EMQX mapuje CN na nazwę użytkownika (`mqtt.peer_cert_as_username = cn`). Na porcie 8883 certyfikat zastępuje hasło (`verify_peer`, `fail_if_no_peer_cert`), port 1883 jest zamknięty. Odwołanie przez CRL.
- **Alternatywy:** TLS jednostronny + login/hasło; PSK-TLS; publiczne CA.
- **Konsekwencje:** ACL można pisać wzorcami na podstawie CN; urządzenie skradzione z korytarza wyłączamy jednym wpisem w CRL. Trzeba zarządzać cyklem życia certyfikatów i synchronizacją czasu (NTP staje się aktywem K2).

## ADR-04. Przewodowe węzły IoT (Ethernet PoE) w strefach krytycznych

- **Kontekst:** dziś ESP32 pracują w Wi-Fi WPA2-PSK ze wspólnym hasłem (S-05).
- **Decyzja:** w Z5 i Z6 węzły ESP32-S3 z Ethernetem i zasilaniem PoE, port z 802.1X/MAB. Wi-Fi w tych strefach jest zabronione.
- **Alternatywy:** WPA3-Enterprise z PMF (802.11w) – chroni przed deauth, ale nie przed zagłuszaniem.
- **Konsekwencje:** brak taniego DoS radiowego na urządzenia krytyczne; wyższy koszt okablowania. W laboratorium ESP32 może pracować w Wi-Fi – to świadome odstępstwo, które trzeba wskazać na obronie jako ograniczenie.

## ADR-05. Autonomia lokalna – sieć i AI to warstwa nadzorcza

- **Kontekst:** funkcje ratujące życie (kaskada ciśnień, alarmy tlenowe, SZR) mają MTD = 0, a sieć i serwery mogą paść (ransomware, DoS).
- **Decyzja:** pętle regulacji działają w sterownikach L1, alarmy gazowe w certyfikowanych panelach, SZR sprzętowo. Przy utracie komunikacji sterowniki trzymają ostatni bezpieczny tryb (SR 3.6). MQTT, Node-RED i AI tylko nadzorują.
- **Konsekwencje:** realizujemy tryb wyspowy (SR 5.2 RE2); żadne zabezpieczenie sieciowe (np. wygaśnięcie certyfikatu) nie może zatrzymać procesu. Atak na warstwę nadzoru „oślepia”, ale nie „dusi”.

## ADR-06. Podwójne zatwierdzanie poleceń krytycznych

- **Kontekst:** odwrócenie kierunku ciśnienia sali (OR8, izolatki) to najgroźniejsza pojedyncza operacja (patrz [00 § 3](00-scenariusz-i-zalozenia.md#uwaga-inżynierska-nadciśnienie-czy-podciśnienie)).
- **Decyzja:** Node-RED wysyła polecenie `cmd/mode` dopiero po zatwierdzeniu przez drugą osobę z uprawnieniem kierownika; w treści polecenia są `approved_by`, `req` i `seq`. Brama sprawdza zakres wartości i odrzuca powtórzone `seq` (anty-replay).
- **Alternatywy:** tylko uprawnienia ról bez drugiej osoby (SL 3).
- **Konsekwencje:** spełniamy SR 2.1 RE4 dla SL 4; zmiana trybu trwa dłużej – w nagłych sytuacjach personel ma lokalny przełącznik trybu w sali (ścieżka fizyczna, nie sieciowa).

## ADR-07. IDMZ z mostem MQTT tylko w kierunku OT → IDMZ

- **Kontekst:** dziś systemy IT łączą się bezpośrednio z brokerem OT.
- **Decyzja:** broker OT publikuje mostem wybrane tematy telemetrii do brokera DMZ-01; IT czyta wyłącznie z IDMZ. Bez tematów `cmd` i zdarzeń KD (dane osobowe).
- **Alternatywy:** dioda danych (fizycznie jednokierunkowa) – mocniejsza, ale droga; bezpośredni dostęp IT do OT z ACL – odrzucony (X-01).
- **Konsekwencje:** ransomware w IT nie ma trasy do OT; dane w IT są opóźnione o czas mostu. Dioda danych to możliwe rozszerzenie.

## ADR-08. Model AI trenowany w chmurze, wdrażany offline

- **Kontekst:** etap 5 wymaga Edge Impulse (chmura) i działania detekcji bez połączenia z chmurą.
- **Decyzja:** trening w Edge Impulse tylko na stacji deweloperskiej poza OT i tylko na danych technicznych; model trafia do firmware ESP32 i jest wgrywany przez EWS (USB). Brak połączenia OT ↔ chmura.
- **Konsekwencje:** brak kanału C2 przez platformę ML; aktualizacja modelu wymaga procedury serwisowej. Ryzyko zatrucia danych (R-12) ograniczamy kontrolą źródła danych treningowych (tylko dane z normalnej pracy, bez danych z ataku).

## ADR-09. Brak dostępu do Internetu ze stref OT

- **Decyzja:** strefy Z3–Z11 nie mają trasy do Internetu (X-03). Aktualizacje i sygnatury pobiera mirror DMZ-03, a OT ściąga je z IDMZ (pull).
- **Konsekwencje:** malware w OT nie ma kanału C2 ani eksfiltracji; TeamViewer na EWS przestaje działać – zastępuje go bastion z MFA (C-11).

## ADR-10. Likwidacja ukrytego kanału GSM dostawcy tlenu

- **Kontekst:** modem dostawcy (GAZ-08) jest podłączony do sieci Z6 i omija wszystkie zapory.
- **Decyzja:** modem odłączamy od sieci Z6; poziom LOX trafia mostem do IDMZ, a dostawca pobiera go przez API (HTTPS z certyfikatem klienta). Jeśli umowa wymaga własnej telemetrii dostawcy, modem dostaje sygnał tylko z osobnego czujnika dostawcy, bez połączenia z siecią szpitala.
- **Konsekwencje:** usuwamy R-07; potrzebne aneksowanie umowy z dostawcą.

## ADR-11. Zapasowa ścieżka alarmowa GSM dla stref K1 (Z5, Z6, Z7)

- **Kontekst:** alarmy krytyczne (spadek ciśnienia O₂, utrata Δp sali, awaria zasilania) docierają do dyżurnych przez sieć OT i dashboard. Ransomware, DoS albo awaria FW-2 lub brokera (R-03, R-04) „oślepia” nadzór: procesy działają lokalnie (ADR-05), ale poza salą i rozdzielnią nikt nie wie o alarmie.
- **Decyzja:** w każdej strefie K1 moduł GSM (HVK-10, GAZ-09, ZAS-06). Dostaje alarmy stykami z wyjść przekaźnikowych paneli i sterowników (przewidzianych przez producenta – bez ingerencji w wyrób medyczny) i wysyła SMS oraz połączenie głosowe do stałej listy dyżurnych DT. Kanał C-14: bez IP i bez wpięcia w LAN strefy, tylko wychodzący, przychodzące SMS i połączenia ignorowane, konfiguracja tylko lokalnie; dual-SIM (2 operatorów), codzienny SMS testowy, zasilanie z UPS + akumulator.
- **Alternatywy:** (a) router LTE z VPN wpięty w sieć strefy – odrzucony: nowy kanał IP do strefy SL-T 4, czyli powtórka GAZ-08; (b) zapasowe łącze LTE na FW-1 – podnosi dostępność VPN i API dostawcy, ale nie pomaga przy awarii sieci OT; (c) wykorzystanie modemu dostawcy GAZ-08 – odrzucone: obce urządzenie o nieznanej konfiguracji.
- **Konsekwencje:** alarm wychodzi nawet przy całkowitej awarii sieci OT, a z sieci GSM nie ma drogi do strefy, więc SL-T 4 nie spada. Zagłuszenie GSM odbiera tylko zapas (podstawowa ścieżka działa), fałszywy SMS kończy się sprawdzeniem na miejscu. Świadome odstępstwo od Purdue: P-05 w [03](03-model-purdue.md#3-zasada-komunikacji-i-odstępstwa).

## ADR-12. Broker EMQX dla całego projektu

- **Kontekst:** etap 3 powstał na EMQX (logowanie hasłem, TLS jednostronny), a test HVK-01 z etapu 4 na Mosquitto (mTLS); dokumentacja zakładała Mosquitto. Etapy 3 i 4 muszą działać w jednym środowisku (issue #29).
- **Decyzja:** jeden broker – **EMQX 5.8** – z konfiguracją z ADR-03: 8883 z mTLS, CN certyfikatu = login (`peer_cert_as_username = cn`), PKI Root CA offline + Issuing CA, port 1883 zamknięty (otwierany w labie tylko do dowodu „przed” w Wiresharku). ACL w składni EMQX (`acl.conf`) wg macierzy z [02 § 6](02-przeplywy-danych-dfd.md#6-macierz-uprawnień-mqtt-projekt-pod-etap-3). Laboratorium: [`Broker mqtt i symulator telemetrii/`](../Broker%20mqtt%20i%20symulator%20telemetrii/README.md); wariant „po” testu HVK-01 powtórzony na EMQX: [`test-HVK01/post-mtls-acl-emqx/`](../test-HVK01/post-mtls-acl-emqx/README.md).
- **Alternatywy:** Mosquitto – prostszy i lżejszy, ale bez wbudowanego klastra (OT-01 to klaster 2 węzłów) i bez panelu ze statystykami ACL; wymagałby przepisania laboratorium etapu 3.
- **Konsekwencje:** natywny klaster dla OT-01 i panel administracyjny, który trzeba chronić (HTTPS, dostęp tylko z Z4). Logi odmów mają inną postać niż w Mosquitto: `authorization_permission_denied` zamiast `Denied PUBLISH`. Pierwszy wariant testu HVK-01 (przed zabezpieczeniami, Mosquitto 1883) zostaje jako zapis historyczny.

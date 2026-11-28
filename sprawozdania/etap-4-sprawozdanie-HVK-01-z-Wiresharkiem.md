# Etap 4 Modelowanie zagrożeń i kontrolowany incydent

## HVK-01 Telemetria różnicy ciśnień w systemie Smart-Med

**Zakres:** analiza STRIDE, mapowanie MITRE ATT&CK for ICS, laboratoryjne podszycie pod publikującego MQTT oraz powtórzenie z mTLS i ACL.
**Stanowisko:** Windows 11, Docker Desktop, EMQX 5.8.6, klient Mosquitto i Wireshark.
**Daty prób:** wariant otwarty — 18.11.2026; powtórzenie otwarte i powtórzenie zabezpieczone — 28.11.2026.

## 1. Cel i obiekt analizy

Celem było sprawdzenie, czy klient MQTT bez uprawnień może wstrzyknąć fałszywy pomiar do strumienia HVK-01 oraz czy zabezpieczenia brokera zatrzymają taką publikację, zachowując poprawną telemetrię.

HVK-01 to grupa 12 czujników różnicy ciśnień Δp w salach operacyjnych OR1–OR8 i izolatkach IZ1–IZ4. W założonej architekturze sygnał przechodzi z czujnika przez HVK-05 i bramę HVK-08 do brokera OT-01, a następnie do systemu nadzoru. W laboratorium publikacje `mosquitto_pub` symulowały bramę i klienta testowego; `mosquitto_sub` symulował monitor. Nie podłączano laboratorium do urządzeń ani sieci szpitala.

Temat testowy: `smartmed/hvk/or3/gw-hvk-01/tele/dp_pa`. Wartości `+15 Pa` i `+2 Pa` są danymi demonstracyjnymi. Test mierzył przyjęcie wiadomości przez brokera i jej dostarczenie do monitora. Nie oceniał sterowania wentylacją, alarmów Node-RED ani skutku fizycznego.

## 2. Laboratorium i warianty testu

### Wariant otwarty — punkt odniesienia

18.11.2026 uruchomiono lokalny broker Mosquitto 2.1.2 na `127.0.0.1:1883`. Konfiguracja dopuszczała połączenia anonimowe i nie ograniczała publikacji regułami ACL. `gw-hvk-01` wysyłał prawidłowe dane, `test-injector-01` wykonywał kontrolowaną próbę wstrzyknięcia, a `monitor-01` subskrybował temat. Ruch zapisano w `test-HVK01.pcapng`; w Wiresharku treść MQTT była jawna.

28.11.2026 powtórzono tę próbę w odrębnym, tymczasowym projekcie Compose z niezabezpieczonym Mosquitto 2.1.4. Broker dopuszczał anonimowe połączenia i publikację bez ACL na porcie 1883. Kontenery działały wyłącznie we własnej sieci bridge Docker; portów nie opublikowano na hoście. Po zebraniu logów i PCAP kontenery oraz sieć testowa zostały usunięte. Działający obok zabezpieczony stos EMQX nie był modyfikowany.

### Powtórzenie zabezpieczone — wynik końcowy

28.11.2026 użyto projektu Docker Compose na Windows z brokerem EMQX 5.8.6. Broker przyjmował połączenia TLS na porcie `8883`, wymagał certyfikatu klienta mTLS i stosował ACL. Certyfikaty były wystawione przez laboratoryjne CA. CN certyfikatu określał tożsamość klienta: `gw-hvk-01` mógł publikować we własnej gałęzi tematu, `monitor-01` mógł ją subskrybować, a pozostałe tożsamości nie miały prawa publikacji. Port `1883` był wyłączony.

Ten wariant uruchomiono skryptem `studia-iot-pkt3/scripts/hvk01-post.sh`. Klient i odbiornik działały w kontenerze `mqtt-cli`; przechwytywanie realizował kontener `sniffer` w sieci brokera. Zapis ruchu: `test-HVK01/post-mtls-acl-emqx/test-post.pcap`. Adresy `172.18.0.x` widoczne w przechwyceniu są adresami mostu Docker.

## 3. Analiza ryzyka metodą STRIDE

Oceny dotyczą stanu początkowego scenariusza projektowego. Prawdopodobieństwo (P) i skutek (S) przyjęto w skali 1–5; ryzyko `R = P × S`. Są to oceny eksperckie, a nie pomiary kliniczne.

| STRIDE | Zagrożenie dla HVK-01 | P | S | R / poziom |
|---|---|---:|---:|---|
| **S — Spoofing** (podszywanie) | Tor analogowy: podmiana czujnika lub sygnału 4–20 mA. MQTT: fałszywa publikacja pod temat bramy; jej potwierdzony skutek dotyczy nadzoru, nie lokalnej regulacji. | 3 (analog); 4 (MQTT) | 5 (analog); 3 (MQTT) | 15 — krytyczne (analog); 12 — wysokie (MQTT) |
| **T — Tampering** (modyfikacja) | Nieuprawniona zmiana nastawy lub konfiguracji sterownika HVAC przez BACnet albo narzędzia serwisowe może zaburzyć kaskadę ciśnień. | 4 | 5 | 20 — krytyczne |
| **R — Repudiation** (zaprzeczalność) | Wspólne konta i brak centralnych, chronionych logów utrudniają ustalenie, kto zmienił konfigurację lub wartość. | 4 | 3 | 12 — wysokie |
| **I — Information Disclosure** (ujawnienie) | Podsłuch niezaszyfrowanego MQTT może ujawnić wartości, tematy i rytm pracy instalacji. | 4 | 2 | 8 — średnie |
| **D — Denial of Service** (odmowa usługi) | Odłączenie czujnika może odebrać pomiar lokalnemu sterownikowi; blokada raportowania MQTT może pozbawić nadzór aktualnych danych. | 3 | 5 (tor fizyczny); 4 (MQTT) | 15 — krytyczne (tor fizyczny); 12 — wysokie (MQTT) |
| **E — Elevation of Privilege** (podniesienie uprawnień) | Przejęcie konta administratora lub stacji inżynierskiej może umożliwić zmianę logiki, nastaw albo alarmów. | 3 | 5 | 15 — krytyczne |

Najpilniejsza jest ochrona nastaw i konfiguracji sterownika (T). Dla telemetrii MQTT istotne są indywidualne certyfikaty, mTLS, ACL, separacja sieci oraz centralne logowanie. Zabezpieczenia cyfrowe nie zastępują ochrony czujnika, przewodów i lokalnej regulacji.

## 4. Mapowanie zagrożeń na MITRE ATT&CK for ICS

| ID | Scenariusz | Technika MITRE ATT&CK for ICS | Status w tym laboratorium |
|---|---|---|---|
| Z-01 (S/T) | Wstrzyknięcie fałszywego raportu Δp na temat bramy | **T1692.002 — Unauthorized Message: Reporting Message** | Wykonano na otwartym MQTT; powtórzono po mTLS/ACL. |
| Z-02 (T) | Nieuprawniona zmiana parametru sterownika przez BACnet | **T0836 — Modify Parameter**; **T1692.001 — Unauthorized Message: Command Message** | Model zagrożenia; nie wykonywano. |
| Z-03 (R) | Usunięcie lokalnych śladów zmiany konfiguracji | **T0872 — Indicator Removal on Host** | Model zagrożenia; nie wykonywano. |
| Z-04 (I) | Odczyt jawnej telemetrii MQTT w punkcie obserwacji ruchu | **T0842 — Network Sniffing** | Jawna treść widoczna w wariancie otwartym; w wariancie TLS treść MQTT była zaszyfrowana. |
| Z-05 (D) | Zablokowanie raportów OT lub przeciążenie usługi | **T1691.002 — Block Operational Technology Message: Reporting Message**; **T0814 — Denial of Service** | Model zagrożenia; nie wykonywano. |
| Z-06 (E) | Użycie przejętego konta lub eskalacja na stacji inżynierskiej | **T0859 — Valid Accounts**; **T0890 — Exploitation for Privilege Escalation** | Model zagrożenia; nie wykonywano. |

Mapowanie opisuje możliwe zachowania napastnika, nie oznacza, że wszystkie techniki zostały wykonane. W obu próbach rzeczywistym działaniem było tylko Z-01.

## 5. Plan i kryteria kontrolowanej próby

**Cel:** sprawdzić dostarczenie fałszywego `+15 Pa` wysłanego przez `test-injector-01` na temat `gw-hvk-01`, a następnie sprawdzić tę samą próbę przy mTLS i ACL.

**Przebieg:** uruchomić brokera i odbiornik, zapisać logi oraz ruch, wysłać dwa prawidłowe odczyty, wykonać jedną publikację testową, sprawdzić odbiornik i log brokera, a na końcu potwierdzić dalszy odczyt prawidłowej bramy. W wariancie zabezpieczonym dodatkowo spróbować połączenia bez certyfikatu.

**Kryterium podatności:** monitor odbiera fałszywe `seq=3`.
**Kryterium ochrony:** ACL odrzuca publikację testową, monitor nie odbiera `seq=3`, legalna brama nadal publikuje, a połączenie bez certyfikatu zostaje odrzucone podczas TLS.

## 6. Wyniki wykonania

### 6.1. Wariant otwarty, 18.11.2026

| Czas UTC | Klient | Wartość i `seq` | Wynik |
|---|---|---|---|
| 14:14:30.261 | `gw-hvk-01` | +15 Pa, 1 | Monitor odebrał. |
| 14:15:24.919 | `gw-hvk-01` | +2 Pa, 2 | Monitor odebrał. |
| 14:16:10.932 | `test-injector-01` | +15 Pa, 1 | Broker przyjął i przekazał fałszywy pomiar; monitor odebrał. |
| 14:16:48.762 | `gw-hvk-01` | +2 Pa, 3 | Monitor odebrał. |
| 14:17:58.458 | `gw-hvk-01` | +15 Pa, 4 | Monitor odebrał; stan demonstracyjny przywrócono. |

Odbiornik zapisał kolejność `15 → 2 → 15 → 2 → 15 Pa`. Fałszywa wiadomość miała `seq=1`, mimo że była publikowana na tym samym temacie co prawidłowy strumień. Broker nie walidował zgodności tożsamości z tematem ani ciągłości numeracji. Wireshark pokazał jawne `PUBLISH` oraz treść JSON na porcie 1883.

### 6.2. Powtórzenie zabezpieczone, EMQX 5.8.6, 28.11.2026

| Czas UTC | Klient / działanie | Wynik |
|---|---|---|
| 15:45:59.317 | `gw-hvk-01`, +15 Pa, `seq=1` | Dozwolone; monitor odebrał. |
| 15:46:02.572 | `gw-hvk-01`, +2 Pa, `seq=2` | Dozwolone; monitor odebrał. |
| 15:46:05.939 | `test-injector-01`, fałszywe +15 Pa, `seq=3` | Broker odrzucił publikację: `PUBACK RC:135`; monitor jej nie odebrał. |
| 15:46:09.693 | Próba bez certyfikatu z loginem `gw-hvk-01` | Połączenie odrzucone podczas uścisku TLS; broker zgłosił `certificate_required`. |
| 15:46:13.287 | `gw-hvk-01`, +15 Pa, `seq=4` | Dozwolone po próbie; monitor odebrał. |

Wartość `kod_pub=0` w dzienniku przebiegu oznacza zakończenie procesu klienta, a nie akceptację wiadomości. Wynik publikacji rozstrzygają `PUBACK RC:135`, wpis `authorization_permission_denied` w logu EMQX i brak `seq=3` w logu monitora. Próba bez certyfikatu zakończyła się przed zestawieniem sesji MQTT.

**Wniosek z powtórzenia:** wymagany certyfikat klienta zatrzymał połączenie bez certyfikatu, a ACL zatrzymał poprawnie uwierzytelnionego klienta, który nie miał prawa publikowania na temat bramy. Legalna telemetria działała przed próbą i po niej.

### 6.3. Powtórzenie otwarte, Mosquitto 2.1.4, 28.11.2026

To była osobna, odizolowana próba bez TLS, logowania i ACL. Użyto portu MQTT 1883 wewnątrz prywatnej sieci Compose, bez mapowania portu na Windows. Broker nie był dostępny z sieci lokalnej. `gw-hvk-01` wysłał cztery próbki, a `test-injector-01` opublikował między nimi fałszywy pomiar na ten sam temat. Każdy klient otrzymał `PUBACK RC:0`; log odbiornika potwierdza, że broker przekazał wiadomość testową.

| Czas UTC | Klient | Wartość i `seq` | Wynik |
|---|---|---|---|
| 16:23:43.129 | `gw-hvk-01` | +15 Pa, 1 | Monitor odebrał. |
| 16:23:45.619 | `gw-hvk-01` | +2 Pa, 2 | Monitor odebrał. |
| 16:23:48.067 | `test-injector-01` | +15 Pa, 1 | Anonimowa publikacja przyjęta; monitor odebrał fałszywy pomiar. |
| 16:23:50.461 | `gw-hvk-01` | +2 Pa, 3 | Monitor odebrał; legalny strumień działał dalej. |
| 16:23:53.008 | `gw-hvk-01` | +15 Pa, 4 | Monitor odebrał; stan demonstracyjny przywrócono. |

Odbiornik widział wartości `15 → 2 → 15 → 2 → 15 Pa`. Wstrzyknięcie ponownie użyło `seq=1`, które już wystąpiło w legalnym strumieniu. Klient testowy przedstawił dowolny Client ID, a broker przyjął jego publikację i rozesłał ją do `monitor-01`. Nowy PCAP zawiera 91 pakietów TCP na porcie 1883; filtr `mqtt.msgtype == 3` pokazuje publikacje MQTT wraz z jawnym payloadem. To powtórzenie niezależnie potwierdziło podatność wariantu otwartego.

## 7. Raport z incydentu (post-mortem)

**Co się wydarzyło:** w próbie otwartej z 18.11 oraz w jej odizolowanej powtórce z 28.11 klient testowy połączył się z brokerem na porcie 1883 i wysłał fałszywe `+15 Pa` na temat bramy. Broker za każdym razem przekazał wiadomość do `monitor-01`. W świeżej powtórce klient otrzymał `PUBACK RC:0`, co potwierdza akceptację przez brokera.

**Cel i wykorzystana słabość:** sprawdzenie, czy nazwa tematu i deklarowany Client ID wystarczają do ochrony pochodzenia telemetrii. Nie wystarczyły: broker dopuszczał połączenia anonimowe i publikacje bez ACL.

**Skutek potwierdzony:** integralność widoku telemetrii została naruszona — odbiornik zapisał fałszywy pomiar jako wiadomość z tematu HVK-01. Wynik powtórzył się w dwóch próbach laboratoryjnych wariantu otwartego. Nie zmieniono sygnału 4–20 mA, nastawy sterownika ani procesu fizycznego. Nie uruchomiono alarmów Node-RED.

**Zabezpieczenie i wynik ponownej próby:** mTLS wymagało tożsamości certyfikatem klienta, a ACL ograniczyło publikację do CN `gw-hvk-01` we własnej gałęzi tematu. Próba `test-injector-01` została odrzucona, `seq=3` nie pojawiło się u monitora, a prawidłowa brama wznowiła publikowanie.

**Działania naprawcze:** wymagać mTLS, stosować indywidualny certyfikat dla każdego klienta, wiązać ACL z tożsamością i tematami, wyłączyć anonimowy listener, logować decyzje autoryzacyjne i monitorować brak lub cofnięcie `seq`. Dodatkowo utrzymać segmentację OT i chronić analogowy tor czujnika oraz sterownik. Samo TLS nie chroni przed użyciem skradzionego klucza prawidłowej bramy; jego unieważnianie nie było testowane.

## 8. Próbki logów i dowody

### Odrzucenie publikacji przez ACL

```text
tag: AUTHZ, clientid: test-injector-01,
msg: authorization_permission_denied,
username: test-injector-01,
topic: smartmed/hvk/or3/gw-hvk-01/tele/dp_pa,
action: PUBLISH(Q1,R0)
```

Klient otrzymał `PUBACK (Mid: 1, RC:135)`. W `odbiornik-post.log` po `seq=2` występuje `seq=4`; nie ma `seq=3`.

### Odrzucenie klienta bez certyfikatu

```text
TLS server: In state wait_cert ...
SERVER ALERT: Fatal - Certificate required, certificate_required
```

Klient zobaczył `tlsv13 alert certificate required`. Nie doszło do `CONNACK` ani publikacji MQTT.

### Dowody z Wiresharka

**Wariant otwarty — jawny MQTT na porcie 1883:**

![Wireshark: fałszywa wiadomość MQTT w wariancie otwartym](../test-HVK01/07-wireshark-publish.png)

Rysunek 1. Przechwycenie pokazuje temat oraz treść fałszywej wiadomości `PUBLISH` w postaci jawnej.

**Powtórzenie zabezpieczone — TLS na porcie 8883:**

![Wireshark: TLS 1.3 na porcie 8883 w powtórzeniu EMQX](../test-HVK01/post-mtls-acl-emqx/wireshark-post-tls.png)

Rysunek 2. Widoczne są Client Hello, TLS 1.3 i rekordy `Application Data`; treść MQTT jest zaszyfrowana. Adresy `172.18.0.x` należą do mostu Docker, nie do sieci szpitala.

**Świeża powtórka otwarta — MQTT bez TLS na porcie 1883:**

![Wireshark: jawny MQTT w powtórce otwartej z 28 listopada](../test-HVK01/powtorka-otwarta/evidence/wireshark-open.jpg)

Rysunek 3. Ramka 49 pokazuje publikację `test-injector-01`; filtr `mqtt.msgtype == 3` pozwala odczytać temat i JSON, w tym `seq=1` oraz `v=15`. PCAP powstał w prywatnej sieci kontenerów Compose.

### Pliki źródłowe testu zabezpieczonego

Wyniki z 28.11.2026 znajdują się w `test-HVK01/post-mtls-acl-emqx/`:

- `przebieg-post.log` — czas, klient, kod procesu i payload;
- `broker-post.log` — dozwolone i odrzucone operacje ACL oraz alert TLS;
- `odbiornik-post.log` — odebrane wiadomości (`seq=1`, `seq=2`, `seq=4`);
- `pub-seq1.log`–`pub-seq4.log`, `pub-nocert.log` — odpowiedzi klienta MQTT/TLS;
- `test-post.pcap` — zapis ruchu na porcie 8883;
- `wireshark-post-tls.png` — zrzut analizy w Wiresharku.

Materiały wariantu otwartego z 18.11.2026 znajdują się w `test-HVK01/`: `przebieg.log`, `odbiornik.log`, `broker.log`, `mosquitto.conf`, zapis PCAPNG oraz zrzuty 01–08.

Materiały świeżej powtórki otwartej z 28.11.2026 znajdują się w `test-HVK01/powtorka-otwarta/`: `docker-compose.yml`, `mosquitto.conf`, `run-open-test.ps1`, `README.md` oraz `evidence/` z `przebieg.log`, `broker.log`, `odbiornik.log`, logami klientów, `test-open.pcap` i `wireshark-open.jpg`. Własna sieć Compose nie publikuje portów na hoście; skrypt po teście usuwa tymczasowe kontenery i sieć.

## 9. Ograniczenia i wnioski końcowe

Eksperyment potwierdził dwukrotnie, że otwarty broker MQTT bez ACL przyjął fałszywy raport, a EMQX z mTLS i ACL odrzucił publikację klienta testowego oraz klienta bez certyfikatu. Świeża próba bez zabezpieczeń działała w izolowanej sieci kontenerów bez portu opublikowanego na hoście. Wyniki potwierdzają ochronę tego konkretnego przepływu MQTT w laboratorium. Nie są dowodem bezpieczeństwa całej infrastruktury ani rzeczywistego systemu szpitalnego.

Nie testowano skopiowanego klucza `gw-hvk-01`, unieważniania certyfikatów, Node-RED, alarmowania, sterownika HVAC, czujników ani wpływu na wentylację. Wartości były symulowane, a adresy kontenerów nie odwzorowywały VLAN-ów szpitala. Logi i PCAP opisują incydent laboratoryjny; nie stanowią danych do uczenia modelu Edge AI bez osobnego przygotowania i etykietowania.

## Źródła

- Dokumentacja projektu Smart-Med: `docs/00-scenariusz-i-zalozenia.md`, `docs/01-inwentaryzacja-aktywow.md`, `docs/02-przeplywy-danych-dfd.md`, `docs/04-strefy-i-kanaly.md`, `docs/05-analiza-ryzyka-i-sl-t.md`, `docs/06-schemat-sieci.md`, `docs/07-decyzje-projektowe.md`.
- MITRE ATT&CK for ICS: [T1692.002](https://attack.mitre.org/techniques/T1692/002/), [T0836](https://attack.mitre.org/techniques/T0836/), [T1692.001](https://attack.mitre.org/techniques/T1692/001/), [T0872](https://attack.mitre.org/techniques/T0872/), [T0842](https://attack.mitre.org/techniques/T0842/), [T1691.002](https://attack.mitre.org/techniques/T1691/002/), [T0814](https://attack.mitre.org/techniques/T0814/), [T0859](https://attack.mitre.org/techniques/T0859/), [T0890](https://attack.mitre.org/techniques/T0890/).

# Sprawozdanie — Etap 3: Bezpieczeństwo komunikacji MQTT

| | |
|---|---|
| **Data wykonania** | 28.11.2026 (pierwsza wersja laboratorium: 23.11.2026) |
| **Repozytorium** | <https://github.com/kamil-czajowski/szpital-studia-projekt>, katalog `Broker mqtt i symulator telemetrii/` |
| **Scenariusz** | szpital Smart-Med: wentylacja sali operacyjnej OR1 (strefa Z5) nadzorowana przez Node-RED (strefa Z3) |

## 1. Cel ćwiczenia

Celem było zabezpieczenie komunikacji MQTT między urządzeniem obiektowym a brokerem przez:

- **szyfrowanie transmisji** (TLS na porcie 8883) z użyciem własnej, dwupoziomowej infrastruktury klucza publicznego (Root CA + Issuing CA),
- **uwierzytelnianie** urządzeń – na porcie docelowym certyfikatem klienta (mTLS), którego CN jest nazwą konta,
- **autoryzację** zgodną z zasadą najmniejszych uprawnień (plik `acl.conf`),

oraz sprawdzenie skuteczności tych zabezpieczeń przez analizę ruchu w programie Wireshark i logów brokera.

## 2. Środowisko i architektura

| Element | Wersja / opis |
|---|---|
| System | macOS 27, Docker Desktop (Docker Engine 29.9), Docker Compose |
| Broker MQTT | EMQX 5.8.6 (`emqx/emqx:5.8.6`) – wspólny broker etapów 3 i 4 (ADR-12) |
| Urządzenie | własny symulator bramy **GW-HVK** (`gw-hvk-01`, HVK-08 z inwentaryzacji) sali operacyjnej OR1 – Python 3.12, FastAPI, paho-mqtt 2.1, MQTT 5, panel WWW |
| Nadzór (SCADA) | **Node-RED** `nodered-01` (OT-02); w laboratorium odgrywany przez `mosquitto_sub`/`mosquitto_pub` (`scripts/scada.sh`) albo panel symulatora |
| Analiza ruchu | Wireshark 4.6, `tcpdump` w kontenerze „sniffer” |
| Certyfikaty | OpenSSL 3, klucze EC (P-384 dla Root CA, P-256 pozostałe) |

```mermaid
flowchart LR
  GW["Brama GW-HVK sali OR1<br/>(symulator, CN=gw-hvk-01)<br/>4 parametry"] -- "MQTTS :8883 (mTLS)<br/>[MQTT :1883 tylko dowód „przed”]" --> EMQX[("Broker EMQX 5.8.6<br/>CN=emqx")]
  NR["Node-RED / SCADA<br/>(CN=nodered-01)"] -- "MQTTS :8883 (mTLS)" --> EMQX
  SNIF["sniffer (tcpdump)"] -. "wspólna przestrzeń sieciowa" .- EMQX
  SNIF -- "strumień pcap" --> WS["Wireshark (host)"]
  PKI["Root CA (offline)<br/>→ Issuing CA Z3"] -. "certyfikaty" .-> GW & NR & EMQX
```

Wszystkie komponenty uruchamia jeden plik `docker-compose.yml`. Docker Desktop uruchamia kontenery w maszynie wirtualnej, więc ruchu między kontenerami nie widać na interfejsach hosta. Pakiety przechwytuje kontener `sniffer`, który działa we wspólnej przestrzeni sieciowej z brokerem, a skrypt `scripts/wireshark-live.sh` przekazuje strumień pcap do Wiresharka na hoście w czasie rzeczywistym. W sieci Dockera adres `172.18.0.3` to symulator bramy, a `172.18.0.2` to broker.

### 2.1. Urządzenie i jego dane

Brama zbiera z czujników sali (HVK-01, HVK-02) i regulatora nawiewu (HVK-03) cztery parametry i wysyła każdy jako osobną wiadomość:

| Metryka | Znaczenie | Wartość zadana (tryb operacji) | Alarm |
|---|---|---|---|
| `dp_pa` | różnica ciśnień sala–korytarz [Pa] | +15 Pa (nadciśnienie chroni pole operacyjne) | < 5 / > 25 Pa |
| `t_c` | temperatura [°C] | 20 °C | < 17 / > 23 °C |
| `rh_pct` | wilgotność względna [%] | 50 % | < 40 / > 60 % |
| `flow_m3h` | przepływ powietrza nawiewanego [m³/h] | 2400 m³/h | < 2000 / > 2800 m³/h |

Każda wiadomość ma postać `{"ts":"2026-11-28T15:24:07.698Z","v":2393.0,"u":"m³/h","q":"good","seq":1}`. W jednym cyklu pomiarowym brama wysyła 4 publikacje z tym samym `ts` i `seq`; licznik `seq` pozwala wykryć powtórzenie lub lukę w danych (etapy 4 i 5).

### 2.2. Struktura tematów

Tematy są zgodne z drzewem projektu (docs/02 § 5): `smartmed/<strefa>/<obiekt>/<id-urządzenia>/<klasa>/<metryka>`, gdzie `<id-urządzenia>` = CN certyfikatu. Dzięki temu reguły ACL można pisać wzorcami powiązanymi z tożsamością urządzenia.

| Temat (gałąź `smartmed/hvk/or1/gw-hvk-01/`) | Znaczenie |
|---|---|
| `tele/dp_pa`, `tele/t_c`, `tele/rh_pct`, `tele/flow_m3h` | pomiary |
| `evt/alarm` | wejście parametru w alarm i powrót do normy |
| `state` | `online` / `offline` (retained, także jako Last Will) |
| `cmd/mode`, `cmd/config` | polecenia z Node-RED: tryb sali, konfiguracja pomiarów |
| `ack/mode`, `ack/config` | potwierdzenie albo odrzucenie polecenia przez bramę |

## 3. Realizacja zadań

### 3.1. Wygenerowanie certyfikatów TLS (PKI)

Certyfikaty wygenerowano skryptem `scripts/generate-certs.sh` (OpenSSL). W porównaniu z pierwszą wersją laboratorium (jedno samopodpisane CA, tylko certyfikat serwera) PKI ma dwa poziomy, zgodnie z decyzją projektową ADR-03:

1. **Root CA** (`root-ca.key`, `ca.crt`, klucz EC P-384, `CA:TRUE, pathlen:1`, ważny 20 lat) – kotwica zaufania. Służy wyłącznie do podpisania Issuing CA; jej klucz **nie trafia do żadnego kontenera**, a w środowisku docelowym jest przechowywany offline.
2. **Issuing CA Z3** (`issuing-ca.key`, `issuing-ca.crt`, EC P-256, `CA:TRUE, pathlen:0`, ważny 10 lat) – podpisuje certyfikaty brokera i urządzeń; `pathlen:0` uniemożliwia jej wystawienie kolejnego CA.
3. **Certyfikat serwera** (`server.crt`, CN = `emqx`, ważny 825 dni) z rozszerzeniami `extendedKeyUsage = serverAuth` oraz `subjectAltName = DNS:emqx, DNS:emqx-broker, DNS:localhost, DNS:host.docker.internal, IP:127.0.0.1` – nazwy, pod którymi klienci łączą się z brokerem. Plik zawiera też certyfikat Issuing CA, więc klient ufający tylko Root CA zbuduje pełny łańcuch.
4. **Certyfikaty klientów** (`certs/clients/<CN>.crt`, `extendedKeyUsage = clientAuth`): `gw-hvk-01`, `nodered-01` oraz `monitor-01` i `test-injector-01` (test HVK-01 z etapu 4). **CN = nazwa konta na brokerze.**

Wynik weryfikacji łańcuchów i parametry certyfikatów (OpenSSL):

```text
$ openssl verify -CAfile certs/ca.crt -untrusted certs/issuing-ca.crt \
    certs/server.crt certs/clients/gw-hvk-01.crt certs/clients/nodered-01.crt
certs/server.crt: OK
certs/clients/gw-hvk-01.crt: OK
certs/clients/nodered-01.crt: OK

ca.crt          subject=CN=Smart-Med Lab Root CA        issuer=CN=Smart-Med Lab Root CA     CA:TRUE, pathlen:1   ecdsa-with-SHA384
issuing-ca.crt  subject=CN=Smart-Med Lab Issuing CA Z3  issuer=CN=Smart-Med Lab Root CA     CA:TRUE, pathlen:0   ecdsa-with-SHA384
server.crt      subject=CN=emqx       issuer=CN=Smart-Med Lab Issuing CA Z3  CA:FALSE  TLS Web Server Authentication
                SAN: DNS:emqx, DNS:emqx-broker, DNS:localhost, DNS:host.docker.internal, IP Address:127.0.0.1
gw-hvk-01.crt   subject=CN=gw-hvk-01  issuer=CN=Smart-Med Lab Issuing CA Z3  CA:FALSE  TLS Web Client Authentication
```

**Dystrybucja plików:** klucze Root CA i Issuing CA nie trafiają do żadnego kontenera. Broker dostaje `server.key`, `server.crt` i `ca-chain.crt` (Issuing CA + Root CA – do weryfikacji certyfikatów klientów), montowane tylko do odczytu. Każdy klient dostaje `ca.crt` (do weryfikacji brokera) oraz **własny** certyfikat i klucz. Katalog `certs/` jest wykluczony z repozytorium (`.gitignore`).

### 3.2. Konta użytkowników dla urządzeń

Na porcie docelowym 8883 **kontem urządzenia jest jego certyfikat**. Broker wymaga certyfikatu klienta podpisanego przez nasze PKI i ustawia jego CN jako nazwę użytkownika:

```hocon
mqtt { peer_cert_as_username = cn }     # login = CN certyfikatu; login z pakietu CONNECT jest ignorowany

listeners.ssl.default {
  enable_authn = false                  # uwierzytelnieniem jest certyfikat sprawdzony w uścisku dłoni TLS
  ssl_options {
    cacertfile = "/opt/emqx/etc/certs/iot/ca-chain.crt"
    verify = verify_peer
    fail_if_no_peer_cert = true         # brak certyfikatu z naszego PKI = brak sesji TLS
  }
}
```

| Tożsamość (CN = konto) | Rola | Port 8883 | Port 1883 (tylko dowód „przed”) |
|---|---|---|---|
| `gw-hvk-01` | brama GW-HVK sali operacyjnej (urządzenie) | certyfikat `gw-hvk-01.crt` | hasło `DEVICE_PASSWORD` |
| `nodered-01` | Node-RED – nadzór SCADA/BMS | certyfikat `nodered-01.crt` | hasło `SCADA_PASSWORD` |
| `monitor-01`, `test-injector-01` | klienci testu HVK-01 z etapu 4 | certyfikat | – |

Konta hasłowe istnieją tylko po to, żeby pokazać stan „przed” na porcie 1883. Hasła nie są zapisane w repozytorium: ustawia się je w pliku `.env`, a skrypt `emqx/init-users.sh` importuje je przy pierwszym starcie do wbudowanej bazy EMQX, gdzie są przechowywane jako skrót **SHA-256 z solą**. Żadne konto nie jest superużytkownikiem, bo superużytkownik omija reguły ACL.

![Rys. 1. Konta hasłowe w EMQX Dashboard](<screeny/użytkownicy w brokerze.png>)

*Rys. 1. Konta we wbudowanej bazie EMQX (Dashboard → Access Control → Authentication → Built-in Database): `nodered-01` i `gw-hvk-01`, żadne nie jest superużytkownikiem. Lista obejmuje tylko konta hasłowe; tożsamości z certyfikatów (8883) nie są w niej zapisywane – broker odczytuje je z CN przy każdym połączeniu.*

### 3.3. Plik konfiguracyjny `acl.conf`

Autoryzację skonfigurowano w `emqx/emqx.conf`:

```hocon
authorization {
  no_match = deny          # brak pasującej reguły => odmowa
  deny_action = ignore     # odrzucona wiadomość jest porzucana (MQTT 5: PUBACK 0x87)
  cache { enable = false } # każda operacja sprawdzana na bieżąco
  sources = [ { type = file, enable = true, path = "${EMQX_ETC_DIR}/acl.conf" } ]
}
```

**Listing pliku `emqx/acl.conf`** (bez nagłówka z komentarzem):

```erlang
%% gw-hvk-01 - brama GW-HVK strefy Z5 (wentylacja sal operacyjnych)
%% WYSYŁA tylko we własnej gałęzi: telemetrię (tele), alarmy (evt),
%% potwierdzenia poleceń (ack) i stan online/offline (state, także LWT).
%% CZYTA tylko polecenia adresowane do siebie (cmd).
{allow, {username, "gw-hvk-01"}, publish,
    ["smartmed/hvk/+/gw-hvk-01/tele/#",
     "smartmed/hvk/+/gw-hvk-01/evt/#",
     "smartmed/hvk/+/gw-hvk-01/ack/#",
     "smartmed/hvk/+/gw-hvk-01/state"]}.

{allow, {username, "gw-hvk-01"}, subscribe,
    ["smartmed/hvk/+/gw-hvk-01/cmd/#"]}.

%% nodered-01 - Node-RED (logika BMS, dashboard SCADA) w strefie Z3
%% CZYTA całe drzewo smartmed/ (nadzór), WYSYŁA wyłącznie polecenia (cmd)
%% do stref z poleceniami (hvk, hvo). Nie może publikować telemetrii.
{allow, {username, "nodered-01"}, subscribe,
    ["smartmed/#"]}.

{allow, {username, "nodered-01"}, publish,
    ["smartmed/hvk/+/+/cmd/#",
     "smartmed/hvo/+/+/cmd/#"]}.

%% Test HVK-01 z etapu 4: monitor-01 tylko CZYTA telemetrię sali OR3;
%% test-injector-01 ma ważny certyfikat, ale żadnej reguły -> wszystko odrzucane
{allow, {username, "monitor-01"}, subscribe,
    ["smartmed/hvk/or3/+/tele/#"]}.

%% Wszystko inne jest zabronione (m.in. subskrypcja "#" i tematów $SYS/#)
{deny, all}.
```

![Rys. 2. Plik acl.conf](<screeny/plik acl.png>)

*Rys. 2. Plik `emqx/acl.conf` w edytorze: nagłówek z formatem reguł i reguły dla `gw-hvk-01`, `nodered-01` i `monitor-01`.*

**Macierz uprawnień** (gałąź `smartmed/hvk/or1/gw-hvk-01/`):

| Temat | `gw-hvk-01` | `nodered-01` |
|---|---|---|
| `tele/<metryka>` | zapis (publish) | odczyt (przez `smartmed/#`) |
| `evt/alarm`, `ack/<polecenie>`, `state` | zapis (publish) | odczyt |
| `cmd/mode`, `cmd/config` | odczyt (subscribe) | zapis (publish) |
| gałęzie innych urządzeń, np. `smartmed/gaz/...` | brak | tylko odczyt |
| `#`, `$SYS/#` | brak | brak |

**Uzasadnienie przydzielonych praw:**

- **`gw-hvk-01` – zapis tylko we własnej gałęzi, odczyt tylko własnych poleceń.** Brama jest źródłem danych, więc potrzebuje prawa publikacji pomiarów, alarmów, potwierdzeń i stanu – ale wyłącznie w gałęzi, której poziom `<id-urządzenia>` równa się jej CN. Symbol `+` na poziomie `<obiekt>` obejmuje wszystkie sale obsługiwane przez bramę (`or1`, `or3`…), a nie dowolną ścieżkę. Polecenia może jedynie odbierać. Urządzenia obiektowe są najbardziej narażone na przejęcie (dostęp fizyczny, wyciek klucza z pamięci). Przejęta brama nie wyda więc polecenia innemu urządzeniu, nie podrobi pomiarów innej strefy (np. ciśnienia tlenu w `smartmed/gaz/...`) i nie podsłucha reszty szpitala.
- **`nodered-01` – odczyt całego drzewa, zapis wyłącznie poleceń.** System nadzoru musi widzieć wszystkie pomiary, ale **nie może publikować w `tele/...`**, więc nie podrobi pomiaru żadnego urządzenia (integralność danych). Polecenia może wysyłać tylko do stref, które je przyjmują (wentylacja HVK i HVO); strefy gazów medycznych i zasilania nie przyjmują poleceń przez sieć w ogóle (ADR-02).
- **`{deny, all}` oraz `no_match = deny` – domyślna odmowa.** Wszystko, co nie zostało jawnie dozwolone, jest zabronione – w tym subskrypcja `#` (podsłuch całego brokera) i tematy systemowe `$SYS/#`. Każde nowe urządzenie wymaga świadomego nadania uprawnień. Wyłączenie cache autoryzacji sprawia, że zmiana reguł działa od razu po restarcie brokera.

### 3.4. Uruchomienie brokera na porcie bezpiecznym (8883)

Konfiguracja listenerów w `emqx/emqx.conf`:

```hocon
listeners.tcp.default {        # 1883 bez szyfrowania - w konfiguracji docelowej WYŁĄCZONY
  enable = false               # włączany tylko na czas dowodu „przed”: MQTT_PLAIN_ENABLE=true
  bind = "0.0.0.0:1883"
}
listeners.ssl.default {        # 8883 - MQTT przez TLS z obustronnym uwierzytelnieniem
  enable = true
  bind = "0.0.0.0:8883"
  ssl_options {
    certfile = "/opt/emqx/etc/certs/iot/server.crt"
    keyfile  = "/opt/emqx/etc/certs/iot/server.key"
    versions = ["tlsv1.3", "tlsv1.2"]
    ...                        # verify_peer, fail_if_no_peer_cert - rozdz. 3.2
  }
}
listeners.ws.default.enable = false     # WebSocket nieużywany
listeners.wss.default.enable = false
```

Stan brokera po uruchomieniu (`docker compose ps`, `emqx ctl listeners`):

```text
NAME               IMAGE                 STATUS
emqx-broker        emqx/emqx:5.8.6       Up (healthy)
gw-hvk-simulator   iot-etap3-simulator   Up
mqtt-sniffer       iot-etap3-sniffer     Up

tcp:default   listen_on: 0.0.0.0:1883   running: false
ssl:default   listen_on: 0.0.0.0:8883   running: true
ws:default    listen_on: :8083          running: false
wss:default   listen_on: :8084          running: false
```

W konfiguracji docelowej broker nie przyjmuje więc połączeń nieszyfrowanych. Próba połączenia symulatora w trybie *Bez szyfrowania* na port 1883 kończy się błędem `Connection refused` (rys. 3).

![Rys. 3. Odrzucenie połączenia nieszyfrowanego](<screeny/odrzucenie-nie-szyfrowanego-polaczenia.png>)

*Rys. 3. Panel symulatora: tryb „Bez szyfrowania”, port 1883, konto `gw-hvk-01` – komunikat „Nie można połączyć z emqx:1883: [Errno 111] Connection refused”, bo listener 1883 jest wyłączony. Po prawej cztery parametry sali OR1 z progami alarmowymi i tematami publikacji.*

Na potrzeby dowodu nr 1 listener 1883 włączono tymczasowo (`MQTT_PLAIN_ENABLE=true docker compose up -d`). Brama połączyła się wtedy loginem i hasłem bez szyfrowania (rys. 4); po zrobieniu zrzutów port wyłączono ponownie.

![Rys. 4. Połączenie bez szyfrowania tylko na czas testu](<screeny/połączenie-bez-szyfrowania-tylko-dla-testu.png>)

*Rys. 4. Po tymczasowym włączeniu portu 1883: status „Bez szyfrowania · emqx:1883 · gw-hvk-01” i komunikat „Połączono (bez szyfrowania)”.*

Komunikację przez mTLS przetestowano symulatorem: tryb *Szyfrowane mTLS*, port 8883, TLS 1.2, weryfikacja certyfikatu brokera względem `ca.crt` i nazwy `emqx`, certyfikat klienta `CN=gw-hvk-01`. Klient nawiązał połączenie, a broker potwierdzał publikacje pomiarów (PUBACK). Ruch tej sesji przedstawiają rys. 7 i 8.

### 3.5. Analiza ruchu w programie Wireshark

Ruch przechwycono kontenerem `sniffer` i obejrzano na żywo w Wiresharku: `./scripts/wireshark-live.sh plain` dla portu 1883 i `./scripts/wireshark-live.sh tls` dla portu 8883.

#### Dowód nr 1 — brak zabezpieczeń (port 1883)

![Rys. 5. Jawne logowanie bramy na porcie 1883](<screeny/wireshark-jawne-logowanie.png>)

*Rys. 5. Początek sesji na porcie 1883: pakiet CONNECT (ramka 4) rozwinięty w Wiresharku; w panelu bajtów zaznaczone hasło konta `gw-hvk-01`.*

Analiza rys. 5:

- Ramki 1–3 to uścisk dłoni TCP (SYN, SYN-ACK, ACK) z portu 43789 symulatora na port 1883 brokera.
- **Ramka 4 – Connect Command** (MQTT v5.0): Wireshark pokazuje jawnie *Client ID* `gw-hvk-01-0bbab0`, flagi *User Name* i *Password*, *Keep Alive* 30 s oraz wiadomość Last Will (temat `smartmed/hvk/or1/gw-hvk-01/state`, treść `offline`). W panelu bajtów widać login `gw-hvk-01`, a zaznaczony fragment (bajty 154–177, pole `mqtt.passwd`) to **hasło urządzenia zapisane zwykłym tekstem**.
- Kolejne ramki: *Connect Ack* (6), publikacja stanu `online` na `.../state` (8, `text/plain`), subskrypcja poleceń `.../cmd/#` (10) i pierwszy pomiar `.../tele/dp_pa` (13) – nazwy tematów są widoczne bezpośrednio w kolumnie *Info*.

![Rys. 6. Jawna telemetria na porcie 1883](<screeny/wireshark-jawna-telemetria.png>)

*Rys. 6. Publikacje pomiarów na porcie 1883; rozwinięta ramka 17 – PUBLISH przepływu nawiewu `flow_m3h`.*

Analiza rys. 6:

- Jeden cykl pomiarowy to cztery publikacje QoS 1: `dp_pa` (ramka 13), `t_c` i `rh_pct` (ramka 15 – dwie wiadomości w jednym segmencie TCP) oraz `flow_m3h` (ramka 17), każda potwierdzona pakietem *Publish Ack* (ramki 14, 16, 18, 19).
- W rozwiniętej ramce 17 widać typ *Publish Message*, QoS 1, **temat** `smartmed/hvk/or1/gw-hvk-01/tele/flow_m3h` oraz w panelu bajtów **całą treść pomiaru**: `{"ts": "2026-11-28T15:24:07.698Z", "v": 2393.0, "u": "m³/h", "q": "good", "seq": 1}`.
- Dalej co 30 s widać pakiety keep-alive *Ping Request / Ping Response*.

Bez TLS każdy, kto ma dostęp do sieci (podsłuch, port lustrzany przełącznika, przejęty router), może odczytać parametry sali operacyjnej, przechwycić poświadczenia bramy i użyć ich do podszycia się pod urządzenie. Może też modyfikować wiadomości w locie (*man-in-the-middle*) – np. podać nadzorowi fałszywą wartość Δp sali.

#### Dowód nr 2 — po zabezpieczeniu (port 8883, mTLS)

![Rys. 7. Uścisk dłoni TLS z żądaniem certyfikatu klienta](<screeny/wireshark-logowanie-tls.png>)

*Rys. 7. Ruch na porcie 8883: zakończenie poprzedniej sesji, nowe połączenie TCP i początek uścisku dłoni TLS 1.2; zaznaczona ramka 13 z certyfikatem brokera i żądaniem certyfikatu klienta.*

| Ramki | Zdarzenie |
|---|---|
| 1–7 | koniec poprzedniej sesji: ostatnie rekordy *Application Data*, zaszyfrowane powiadomienie *Encrypted Alert* (`close_notify`) i zamknięcie połączenia TCP (FIN, RST) |
| 8–10 | uścisk dłoni TCP nowego połączenia (SYN, SYN-ACK, ACK) na port 8883 |
| 11 | **Client Hello** (SNI = `emqx`) – klient proponuje wersję protokołu i zestawy szyfrów |
| 13 | **Server Hello, Certificate, Server Key Exchange, Certificate Request, Server Hello Done** (1589 B) |

Kluczowa jest ramka 13. Serwer przedstawia certyfikat – w panelu bajtów widać nazwę wystawcy *Smart-Med Lab Issuing CA Z3* i początek okresu ważności certyfikatu `261128141500Z` (28.11.2026 14:15 UTC) – oraz parametry wymiany klucza ECDHE podpisane swoim kluczem prywatnym. Komunikat **Certificate Request** oznacza, że **broker żąda certyfikatu od klienta**: to właśnie różnica między jednostronnym TLS a mTLS. W następnych ramkach handshake'u (poza kadrem zrzutu) klient wysyła swój certyfikat `CN=gw-hvk-01` (*Certificate*), część wymiany ECDHE (*Client Key Exchange*) i podpis *Certificate Verify*, którym dowodzi, że ma klucz prywatny do certyfikatu. Klient bez certyfikatu z naszego PKI nie przechodzi tego etapu (rozdz. 3.6).

![Rys. 8. Zaszyfrowana telemetria na porcie 8883](<screeny/wireshark-telemetria-tls.png>)

*Rys. 8. Ta sama sesja po zakończeniu uścisku dłoni: wyłącznie rekordy „Application Data”; rozwinięta warstwa Transport Layer Security ramki 31.*

Analiza rys. 8:

- Wszystkie dane MQTT mają typ **Application Data**. Cykl pomiarowy jest widoczny tylko jako wzorzec rozmiarów: ramka 24 (238 B) i ramka 26 (590 B, trzy rekordy *Application Data* w jednym segmencie) to cztery publikacje pomiarów, a ramki 25 i 27–29 (po 101 B) to potwierdzenia PUBACK. Ramki 31–32 i 34–35 (po 97 B, co 30 s) to keep-alive.
- W rozwiniętej ramce 31 Wireshark opisuje rekord jako *TLSv1.2 Record Layer: Application Data Protocol: MQ Telemetry Transport Protocol* – rozpoznaje MQTT tylko po numerze portu, ale **nie potrafi zdekodować treści**, bo nie zna kluczy sesji. W panelu bajtów nagłówek rekordu `17 03 03 00 1a` oznacza: typ 23 (*Application Data*), wersja TLS 1.2, długość 26 B, a dalej są nieczytelne zaszyfrowane bajty.
- Rozmiar 26 B wynika z budowy AES-GCM w TLS 1.2: 8 B jawnej części wektora inicjującego + 2 B zaszyfrowanej wiadomości + 16 B znacznika uwierzytelniającego. 2-bajtowa wiadomość MQTT to PINGREQ.
- Nigdzie nie widać tematu, treści pomiaru, loginu ani hasła. Widoczne pozostają metadane: adresy IP, porty, czas i rozmiary pakietów – TLS chroni poufność i integralność treści, ale nie ukrywa wzorca ruchu.

Wymiana kluczy ECDHE zapewnia **utajnienie przekazywania** (*forward secrecy*): późniejszy wyciek klucza prywatnego brokera nie pozwala odszyfrować wcześniej nagranych sesji.

### 3.6. Dowód ACL — odrzucenie operacji spoza uprawnień

Test przeprowadzono w panelu symulatora, zalogowanym jako `gw-hvk-01`. W sekcji *Test uprawnień (ACL)* wybrano preset **brama → polecenie** i wysłano z QoS 1 polecenie zmiany trybu sali na temat `smartmed/hvk/or1/gw-hvk-01/cmd/mode`. To próba wydania polecenia przez bramę, która zgodnie z `acl.conf` może polecenia wyłącznie odbierać. Logi brokera śledzono poleceniem:

```bash
docker compose logs -f emqx | grep --line-buffered -E 'denied|not_authorized|authentication_failure'
```

![Rys. 9. Logi brokera — odrzucenie publikacji](<screeny/odrzucanie-nieautoryzowanych-operacji.png>)

*Rys. 9. Logi EMQX: odmowa publikacji polecenia przez bramę `gw-hvk-01` (odpowiednik „Denied PUBLISH”).*

| Czas (UTC) | Wpis | Znaczenie |
|---|---|---|
| 15:18:11.2735 | `[info] tag: AUTHZ, clientid: gw-hvk-01-0bbab0, msg: authorization_permission_denied, peername: 172.18.0.3:46845, username: gw-hvk-01, topic: smartmed/hvk/or1/gw-hvk-01/cmd/mode, action: PUBLISH(Q1,R0), source: file` | reguły z pliku ACL (`source: file`) zabroniły publikacji (QoS 1, bez retain) |
| 15:18:11.2739 | `[warning] tag: AUTHZ, ..., msg: cannot_publish_to_topic_due_to_not_authorized, ..., reason: not_authorized` | broker porzucił wiadomość – nie dotarła do żadnego subskrybenta |

Treść zadania odwołuje się do komunikatu **„Denied PUBLISH”** z brokera Mosquitto. W EMQX ta sama sytuacja jest logowana jako `authorization_permission_denied ... action: PUBLISH` wraz z `cannot_publish_to_topic_due_to_not_authorized`. Dzięki MQTT 5 klient również dowiaduje się o odmowie: broker odpowiada pakietem **PUBACK z kodem 0x87 (Not authorized)**, co symulator wyświetla jako błąd w dzienniku zdarzeń.

Pozostałe reguły i mechanizmy sprawdzono analogicznie (panel symulatora i `scripts/scada.sh`):

| Test | Wynik |
|---|---|
| `gw-hvk-01` publikuje „pomiar” ciśnienia tlenu na `smartmed/gaz/zsw-bo/esp-gaz-p-03/tele/p_kpa` | `PUBACK 0x87` – brama nie pisze poza własną gałęzią |
| `gw-hvk-01` subskrybuje `#` | `SUBACK 0x87`, `authorization_permission_denied ... action: SUBSCRIBE` |
| `nodered-01` publikuje fałszywy pomiar Δp (`./scripts/scada.sh deny`) | `PUBACK RC:135` (0x87) – SCADA nie podrobi telemetrii |
| klient bez certyfikatu klienta (`./scripts/scada.sh nocert`, panel: „bez certyfikatu”) | broker przerywa uścisk dłoni: TLS 1.3 – alert `certificate_required`, TLS 1.2 – `handshake_failure`; nie dochodzi nawet do pakietu CONNECT |
| certyfikat `gw-hvk-01`, w CONNECT wpisany login `nodered-01` | broker przypisuje `username: gw-hvk-01` z CN certyfikatu – podszycie się loginem jest niemożliwe |
| dozwolone operacje: telemetria bramy, odczyt `smartmed/#` i polecenia `cmd/...` przez `nodered-01` | wykonane poprawnie (PUBACK 0x00, potwierdzenia na `ack/...`) |

### 3.7. Polecenia nadzoru i walidacja w bramie

ACL decyduje, **kto** może wysłać polecenie; brama dodatkowo sprawdza jego **treść** (ADR-06). Zmiana trybu sali (`cmd/mode`) zostaje wykonana tylko wtedy, gdy polecenie ma dwóch różnych zatwierdzających (`approved_by`) i numer `seq` większy niż ostatnio przyjęty (ochrona przed powtórzeniem). Wynik trafia na `ack/mode`:

| Polecenie `nodered-01` | Wynik |
|---|---|
| `{"mode":"septic_negative","approved_by":["op.kowalski","kier.nowak"],"seq":…}` (`./scripts/scada.sh mode`) | `ack/mode` → `"result":"accepted"`; wartość zadana Δp zmienia się na −15 Pa (podciśnienie sali septycznej) |
| to samo z jednym zatwierdzającym (`./scripts/scada.sh mode1`) | broker przepuszcza wiadomość (ACL zezwala), brama odrzuca: `"result":"rejected","reason":"dual_approval_required"` |
| `{"cmd":"set_interval","value":1}` na `cmd/config` | `ack/config` → `accepted`, pomiary co 1 s |

Zakłócenia procesu wywoływane w panelu (otwarte drzwi sali, awaria wentylatora, awaria nawilżacza) przesuwają parametr poza próg; brama publikuje wtedy `evt/alarm` (np. `{"metric":"dp_pa","state":"ALARM_LOW","v":3.3,...}`), a po powrocie do normy – `"state":"OK"`. Przebiegi te widać na wykresach w panelu (rys. 3).

## 4. Podsumowanie i wnioski

| Aspekt | Port 1883 (bez TLS) | Port 8883 (mTLS) |
|---|---|---|
| Temat i treść wiadomości | widoczne jawnym tekstem (rys. 6) | zaszyfrowane – tylko *Application Data* (rys. 8) |
| Poświadczenia | login i hasło jawnie w CONNECT (rys. 5) | certyfikat klienta + dowód posiadania klucza; brak hasła |
| Uwierzytelnienie brokera | brak – klient nie wie, z kim rozmawia | certyfikat z Issuing CA + weryfikacja nazwy `emqx` |
| Uwierzytelnienie klienta | hasło (do przechwycenia) | certyfikat z naszego PKI – bez niego brak sesji TLS |
| Integralność danych | brak – możliwa modyfikacja w locie | AEAD (AES-GCM) – modyfikacja wykrywana |
| Widoczne metadane | wszystko | IP, porty, czasy, rozmiary pakietów |

1. **Samo uwierzytelnianie hasłem bez TLS nie zabezpiecza systemu.** Hasło bramy jest przesyłane jawnym tekstem w pakiecie CONNECT (rys. 5), więc podsłuch jednej sesji wystarcza do przejęcia tożsamości urządzenia. Dlatego port 1883 jest w konfiguracji docelowej wyłączony (rys. 3).
2. **mTLS zapewnia poufność, integralność i obustronne uwierzytelnienie.** Klient weryfikuje broker (certyfikat i nazwa hosta), a broker klienta (*Certificate Request*, rys. 7). Tożsamością jest CN certyfikatu, więc nie da się podać cudzego loginu, a klucza prywatnego nie można przechwycić z sieci. TLS nie ukrywa natomiast metadanych ruchu.
3. **ACL ogranicza skutki przejęcia urządzenia.** Nawet z ważnym certyfikatem brama może jedynie publikować we własnej gałęzi; próba wydania polecenia lub podrobienia pomiaru innej strefy jest odrzucana i logowana (rys. 9), co umożliwia wykrycie incydentu. Zasada najmniejszych uprawnień i domyślna odmowa (`{deny, all}`, `no_match = deny`) wymuszają świadome nadawanie uprawnień każdemu nowemu urządzeniu.
4. **Ochrona warstwowa:** ACL (kto może wysłać polecenie) uzupełnia walidacja w bramie (czy polecenie ma podwójne zatwierdzenie i nie jest powtórzeniem). Żaden pojedynczy mechanizm nie wystarcza przy poleceniach zmieniających kierunek ciśnienia sali.
5. **Ograniczenia i dalsze kroki:**
   - odwoływanie certyfikatów (CRL) nie jest jeszcze skonfigurowane – skradziony klucz bramy działałby do końca ważności certyfikatu,
   - w laboratorium klucze urządzeń leżą w plikach; w środowisku docelowym ESP32-S3 przechowuje klucz w szyfrowanym flashu (etap 5 / rozszerzenia),
   - panel administracyjny EMQX (18083) działa po HTTP – docelowo HTTPS i dostęp tylko z sieci administracyjnej,
   - przy wielu urządzeniach reguły ACL można zapisać wzorcem z `${username}` zamiast osobnej reguły dla każdej bramy.

## 5. Pliki projektu

| Plik | Zawartość |
|---|---|
| `docker-compose.yml` | definicja środowiska: broker, symulator, sniffer, klient CLI |
| `emqx/emqx.conf` | konfiguracja brokera: listenery, mTLS, tożsamość z CN, autoryzacja |
| `emqx/acl.conf` | reguły uprawnień (ACL) |
| `emqx/init-users.sh` | tworzenie kont hasłowych (port 1883) z haseł w `.env` przy starcie brokera |
| `.env.example` | wzór pliku z hasłami (właściwy `.env` nie jest wersjonowany) |
| `scripts/generate-certs.sh` | PKI: Root CA, Issuing CA, certyfikat serwera i certyfikaty klientów |
| `scripts/wireshark-live.sh`, `scripts/capture-to-file.sh` | przechwytywanie ruchu MQTT (Linux i macOS) |
| `scripts/scada.sh` | klient SCADA `nodered-01` przez mTLS (subskrypcja, tryb sali, konfiguracja, testy odmowy) |
| `scripts/hvk01-post.sh` | powtórzenie testu HVK-01 z etapu 4 (wariant „po”) na tym brokerze |
| `simulator/` | symulator bramy GW-HVK sali operacyjnej OR1 (4 parametry) z panelem WWW |
| `INSTRUKCJA.md` | instrukcja uruchomienia i wykonania ćwiczenia |
| `screeny/` | zrzuty ekranu wykorzystane w sprawozdaniu |

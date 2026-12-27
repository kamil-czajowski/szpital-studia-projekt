# Etap 3 — bezpieczeństwo komunikacji MQTT: instrukcja wykonania

Instrukcja prowadzi przez wszystkie punkty z `zadania.txt` z **Docker Desktop** (Linux lub macOS). Przy każdym kroku podano, jaki zrzut ekranu wykonać do sprawozdania (📸).

> **Uwaga o literówce w zadaniu:** `ac1. conf` to w rzeczywistości `acl.conf` (ACL = *Access Control List*, małe „L”).

---

## 0. Co jest w projekcie

```
docker-compose.yml        broker + symulator + Strażnik AI + historian (InfluxDB, Telegraf, Grafana) + sniffer (+ klient CLI w profilu "tools")
emqx/emqx.conf            konfiguracja brokera: 8883 z mTLS (CN = login), 1883 wyłączony, autoryzacja
emqx/acl.conf             reguły uprawnień (ACL)
emqx/init-users.sh        tworzy konta hasłowe (tylko dla 1883, dowód „przed”) z haseł w .env
.env.example              wzór pliku .env z hasłami (sam .env nie trafia do repozytorium)
scripts/generate-certs.sh PKI: Root CA (offline) -> Issuing CA -> certyfikat brokera i klientów
scripts/wireshark-live.sh podgląd ruchu MQTT na żywo w Wiresharku
scripts/capture-to-file.sh zapis ruchu do pliku .pcap (alternatywa)
scripts/scada.sh          klient SCADA nodered-01 (mosquitto_sub/pub) przez mTLS
scripts/hvk01-post.sh     powtórzenie testu HVK-01 z etapu 4 (wariant „po”) na tym brokerze
simulator/                symulator bramy GW-HVK sali operacyjnej OR1 – 4 parametry, a także czujnika tlenu i drzwi serwerowni (Python, FastAPI, paho-mqtt, MQTT 5) z panelem WWW
sniffer/                  kontener z tcpdump podpięty do sieci brokera
historian/telegraf/       kolektor MQTT -> InfluxDB (tożsamość historian-01, tylko odczyt z brokera)
historian/influxdb/       skrypt tworzący tokeny InfluxDB z minimalnymi uprawnieniami (Telegraf: zapis, Grafana: odczyt)
historian/grafana/        źródło danych i dashboard Grafany (wczytywane automatycznie przy starcie)
```

| Usługa | Adres | Uwagi |
|---|---|---|
| Panel symulatora | <http://localhost:8000> | wybór trybu: bez szyfrowania / mTLS, wybór certyfikatu klienta |
| Panel Strażnika AI (etap 5) | <http://localhost:8001> | tylko do odczytu: wynik modelu, alarmy; kod w [`../edge-ai/`](../edge-ai/README.md) |
| EMQX Dashboard | <http://localhost:18083> | `admin` / hasło `EMQX_DASHBOARD_PASSWORD` z `.env` |
| MQTT bez szyfrowania | `localhost:1883` (w sieci Dockera: `emqx:1883`) | **domyślnie wyłączony**; tylko do dowodu „przed” (sekcja 6) |
| MQTT przez TLS (mTLS) | `localhost:8883` (w sieci Dockera: `emqx:8883`) | wymaga certyfikatu klienta z naszego PKI |
| Grafana | <http://localhost:3000> | `admin` / hasło `GRAFANA_ADMIN_PASSWORD` z `.env`; dashboard sali (sekcja 11) |
| InfluxDB (historian OT-03) | <https://localhost:8086> | `admin` / hasło `INFLUXDB_ADMIN_PASSWORD` z `.env`; HTTPS z certyfikatem z naszego PKI |

**Konfiguracja docelowa (uzgodniona w issue #29, wspólna dla etapów 3 i 4):** broker EMQX, port 8883 z obustronnym TLS. Urządzenie loguje się **certyfikatem klienta**, a jego CN staje się nazwą użytkownika (`peer_cert_as_username = cn`) – login i hasło z pakietu CONNECT są na 8883 ignorowane. Port 1883 i hasła istnieją tylko po to, żeby pokazać w Wiresharku stan „przed”.

**Urządzenie, konta i tematy**

Scenariusz to szpital (docs/00): symulator odgrywa **bramę GW-HVK** (`gw-hvk-01`, HVK-08 z inwentaryzacji), która zbiera z czujników **sali operacyjnej OR1** cztery parametry i wysyła je do brokera. Nadzór pełni **Node-RED** (`nodered-01`, OT-02) – odpowiednik SCADA. Tematy są zgodne z drzewem z [docs/02 § 5](../docs/02-przeplywy-danych-dfd.md#5-przestrzeń-tematów-mqtt): `smartmed/<strefa>/<obiekt>/<id-urządzenia>/<klasa>/<metryka>`, gdzie `<id-urządzenia>` = CN certyfikatu.

| Metryka (temat `smartmed/hvk/or1/gw-hvk-01/tele/…`) | Znaczenie | Wartość zadana | Alarm |
|---|---|---|---|
| `dp_pa` | różnica ciśnień sala–korytarz [Pa] (HVK-01) | +15 Pa (operacja), +5 (dyżur), −15 (septyczny) | ±10 Pa od zadanej |
| `t_c` | temperatura [°C] (HVK-02) | 20 °C | < 17 / > 23 °C |
| `rh_pct` | wilgotność względna [%] (HVK-02) | 50 % | < 40 / > 60 % |
| `flow_m3h` | przepływ powietrza nawiewanego [m³/h] (HVK-03) | 2400 m³/h (dyżur 1400) | ±400 m³/h |

Każda wiadomość ma postać `{"ts":"…","v":15.2,"u":"Pa","q":"good","seq":42}` – w jednym cyklu brama wysyła 4 publikacje z tym samym `ts` i `seq`.

Panel odgrywa też dwa urządzenia spoza sali. Każde łączy się z brokerem osobno, własnym certyfikatem, razem z bramą (przyciski **Połącz** i **Start**, tylko mTLS):

| Temat | Urządzenie | Treść |
|---|---|---|
| `smartmed/gaz/zsw-bo/esp-gaz-p-03/tele/p_kpa` | czujnik ciśnienia tlenu w bloku operacyjnym (GAZ-05) | ciśnienie [kPa], norma 400, zwykły próg alarmu < 320 / > 480 |
| `smartmed/kd/serwerownia-ot/kd-srv-01/evt/door` | serwer kontroli dostępu, drzwi serwerowni (KD-02, KD-03) | `"state":"open"` albo `"closed"`, wysyłane tylko przy zmianie |

Służą do pokazania, że Strażnik AI łączy dwa zdarzenia, które osobno są normalne (sekcja **3** w panelu, opis w [`edge-ai/README.md`](../edge-ai/README.md#drzwi-serwerowni-i-tlen)).

| Tożsamość (CN certyfikatu = login) | Certyfikat (8883) | Hasło (tylko 1883) | Rola |
|---|---|---|---|
| `gw-hvk-01` | `certs/clients/gw-hvk-01.crt` | `DEVICE_PASSWORD` w `.env` | brama GW-HVK sali operacyjnej (urządzenie; symulator) |
| `nodered-01` | `certs/clients/nodered-01.crt` | `SCADA_PASSWORD` w `.env` | Node-RED – nadzór SCADA/BMS, jedyny wydawca poleceń |
| `esp-gaz-p-03` | `certs/clients/esp-gaz-p-03.crt` | – | czujnik ciśnienia tlenu (symulator): tylko publikuje `tele` i `state` we własnej gałęzi |
| `kd-srv-01` | `certs/clients/kd-srv-01.crt` | – | kontrola dostępu (symulator): tylko publikuje `evt` i `state` we własnej gałęzi |
| `ai-guard-01` | `certs/clients/ai-guard-01.crt` | – | Strażnik AI z etapu 5: czyta telemetrię, publikuje tylko w `smartmed/mon/+/ai-guard-01/` |
| `historian-01` | `certs/clients/historian-01.crt` | – | kolektor historiana (Telegraf): tylko subskrybuje `tele`, `evt`, `state` i wynik Strażnika AI (sekcja 11) |
| `monitor-01`, `test-injector-01` | `certs/clients/<CN>.crt` | – | tożsamości testu HVK-01 z etapu 4 (sekcja 8) |

| Temat (gałąź `smartmed/hvk/or1/gw-hvk-01/`) | gw-hvk-01 | nodered-01 |
|---|---|---|
| `tele/<metryka>` – pomiary | publikuje | subskrybuje (`smartmed/#`) |
| `evt/alarm` – wejście/wyjście metryki z alarmu | publikuje | subskrybuje |
| `state` – `online`/`offline` (retain, LWT) | publikuje | subskrybuje |
| `cmd/mode`, `cmd/config` – polecenia | subskrybuje | publikuje (`smartmed/hvk/+/+/cmd/#`) |
| `ack/<polecenie>` – potwierdzenia poleceń | publikuje | subskrybuje |
| każdy inny (`#`, `$SYS/#`, gałąź innego urządzenia, np. `smartmed/gaz/…`) | ✕ | ✕ publikacja (odczyt tylko `smartmed/#`) |

### Dlaczego Wireshark „nie widzi” kontenerów (Docker Desktop)

Docker Desktop uruchamia kontenery w maszynie wirtualnej, więc ruchu symulator → broker **nie widać** na interfejsach hosta (`lo`, `docker0` itp.). Dlatego w projekcie jest kontener **sniffer**. Uruchamia on `tcpdump` we wspólnej przestrzeni sieciowej z brokerem, a skrypt `scripts/wireshark-live.sh` przekazuje pakiety na żywo do Wiresharka na hoście. W Wiresharku **nie musisz wybierać żadnego interfejsu** — skrypt otwiera go od razu z właściwym źródłem.

---

## 1. Przygotowanie (jednorazowo)

1. **Docker Desktop** musi być uruchomiony (`docker ps` działa bez błędu).
2. **Wireshark** jest już zainstalowany (4.7.x), a Twoje konto jest dopisane do grupy `wireshark`. Grupa zacznie w pełni działać po **wylogowaniu i ponownym zalogowaniu**. Do tego czasu skrypt sam użyje `newgrp wireshark`, więc nic nie musisz robić.
   *(Na innym komputerze: `sudo pacman -S wireshark-qt && sudo usermod -aG wireshark $USER`, następnie wyloguj się i zaloguj ponownie.)*
3. Przejdź do katalogu projektu:
   ```bash
   cd "<repozytorium>/Broker mqtt i symulator telemetrii"
   ```
4. **Ustaw hasła.** W repozytorium nie ma żadnych haseł, wszystkie są w pliku `.env`, który jest w `.gitignore`:
   ```bash
   cp .env.example .env
   nano .env        # lub dowolny edytor
   ```
   Zastąp każde `Wpisz haslo` własną wartością (cudzysłowy można zostawić):

   | Zmienna w `.env` | Do czego służy |
   |---|---|
   | `EMQX_DASHBOARD_PASSWORD` | hasło użytkownika `admin` w panelu EMQX (<http://localhost:18083>) |
   | `EMQX_NODE_COOKIE` | wewnętrzny sekret węzła EMQX, np. wynik `openssl rand -hex 24` |
   | `DEVICE_PASSWORD` | hasło konta MQTT `gw-hvk-01` (używane tylko na 1883) |
   | `SCADA_PASSWORD` | hasło konta MQTT `nodered-01` (używane tylko na 1883) |
   | `INFLUXDB_ADMIN_PASSWORD` | hasło użytkownika `admin` w InfluxDB (<https://localhost:8086>), co najmniej 8 znaków |
   | `GRAFANA_ADMIN_PASSWORD` | hasło użytkownika `admin` w Grafanie (<http://localhost:3000>) |
   | `INFLUXDB_RETENTION` | opcjonalnie – jak długo historian trzyma dane (domyślnie `30d`) |
   | `MQTT_PLAIN_ENABLE` | opcjonalnie `true` – włącza port 1883 (dowód „przed”); domyślnie wyłączony |

   Ograniczenia: bez spacji, przecinków i cudzysłowów wewnątrz hasła. W `EMQX_DASHBOARD_PASSWORD` i `EMQX_NODE_COOKIE` nie może być też znaku `#`, bo EMQX traktuje go w zmiennych środowiskowych jako początek komentarza. Jeśli wartość zostanie pusta lub pozostanie `Wpisz haslo`, broker nie wystartuje i wypisze, którą zmienną trzeba poprawić.

   Hasła z `.env` trafiają do kontenera brokera, gdzie zamieniają się w konta hasłowe dla portu 1883 (sekcja 4). Symulator dostaje je tylko po to, by wstępnie wypełnić formularz logowania. Na 8883 hasło nie jest potrzebne – `scripts/scada.sh` loguje się certyfikatem.

   > Zmiana haseł na już działającym brokerze: konta i hasło Dashboardu są importowane tylko do pustej bazy, więc wykonaj `docker compose down -v && docker compose up -d`.

---

## 2. Zadanie: wygenerowanie certyfikatów TLS (PKI: Root CA, Issuing CA, serwer, klienci)

```bash
./scripts/generate-certs.sh
```

Skrypt (`openssl`, klucze EC P-256/P-384) buduje dwupoziomowe PKI zgodne z [ADR-03](../docs/07-decyzje-projektowe.md#adr-03-mtls-z-prywatnym-pki-tożsamość--id-z-inwentaryzacji):

1. **Root CA** – `root-ca.key` i samopodpisany `ca.crt` („Smart-Med Lab Root CA”, `pathlen:1`). Klucz Root CA **nie trafia do żadnego kontenera** – w środowisku docelowym leży offline (sejf). Służy tylko do podpisania Issuing CA.
2. **Issuing CA** – `issuing-ca.key` i `issuing-ca.crt` podpisany przez Root CA (`pathlen:0`, nie może wystawić kolejnego CA). To on podpisuje certyfikaty brokera i urządzeń. `ca-chain.crt` = Issuing CA + Root CA.
3. **Certyfikat serwera** – `server.key` i `server.crt` (CN=emqx, `extendedKeyUsage=serverAuth`, `subjectAltName`: `emqx`, `localhost`, `127.0.0.1`). `server.crt` zawiera też Issuing CA, więc klient, który ufa tylko Root CA, zbuduje pełny łańcuch.
4. **Certyfikaty klientów** – `certs/clients/<CN>.key` i `<CN>.crt` (`extendedKeyUsage=clientAuth`) dla `gw-hvk-01`, `nodered-01`, `esp-gaz-p-03`, `kd-srv-01`, `ai-guard-01`, `historian-01`, `monitor-01`, `test-injector-01`. **CN = login na brokerze.** Kolejne urządzenie: `CLIENTS="nowe-urzadzenie" ./scripts/generate-certs.sh` (istniejące PKI zostaje).
5. **Certyfikaty usług HTTPS** – `certs/services/influxdb.key` i `influxdb.crt` (CN=influxdb, `serverAuth`, SAN: `influxdb`, `localhost`, `127.0.0.1`) dla historiana. Przy istniejącym PKI skrypt dogeneruje go przy zwykłym uruchomieniu.

Sprawdzenie:
```bash
openssl verify -CAfile certs/ca.crt -untrusted certs/issuing-ca.crt certs/server.crt              # -> OK
openssl verify -CAfile certs/ca.crt -untrusted certs/issuing-ca.crt certs/clients/gw-hvk-01.crt
openssl x509 -in certs/clients/gw-hvk-01.crt -noout -subject -issuer -ext extendedKeyUsage
```

📸 Zrzut wyniku skryptu (weryfikacja łańcuchów `OK` + SAN).

> Kto co dostaje: `root-ca.key` i `issuing-ca.key` nie trafiają do żadnego kontenera. Broker dostaje `server.key` + `server.crt` + `ca-chain.crt` (do weryfikacji klientów). Każdy klient dostaje `ca.crt` (żeby zweryfikować broker) oraz **własny** certyfikat i klucz. Katalog `certs/` jest w `.gitignore`, więc klucze prywatne nie trafią do repozytorium.
>
> Masz `certs/` ze starszej wersji (jedno CA)? Skrypt to wykryje – wygeneruj PKI od nowa: `FORCE=1 ./scripts/generate-certs.sh`. Brakujące certyfikaty klientów (np. `nodered-01`) skrypt dogeneruje przy zwykłym uruchomieniu.

---

## 3. Uruchomienie brokera i symulatora

```bash
docker compose up -d --build
docker compose ps                     # emqx-broker powinien mieć status (healthy)
docker compose exec emqx emqx ctl listeners
```

W wyniku `listeners` powinien być `ssl:default` na `0.0.0.0:8883` z `running: true`, a `tcp:default` (1883) z `running: false`.

Test mTLS z poziomu hosta (z certyfikatem klienta i bez niego):
```bash
openssl s_client -connect localhost:8883 -CAfile certs/ca.crt -servername localhost \
  -cert certs/clients/gw-hvk-01.crt -key certs/clients/gw-hvk-01.key </dev/null 2>/dev/null \
  | grep -E 'Protocol|Cipher is|Verify return'
# -> Verify return code: 0 (ok)

./scripts/scada.sh nocert
# -> tlsv13 alert certificate required  => broker przerwał połączenie bez certyfikatu klienta
```

📸 `docker compose ps` + `emqx ctl listeners` (8883 działa, 1883 wyłączony) + wynik `scada.sh nocert`.

---

## 4. Zadanie: konta użytkowników dla urządzeń

Na porcie docelowym 8883 **kontem urządzenia jest jego certyfikat**: każde urządzenie ma własny certyfikat z CN = nazwa konta, a EMQX ustawia CN jako nazwę użytkownika (`mqtt.peer_cert_as_username = cn`). Urządzenie nie może więc podać cudzego loginu – broker go nadpisze CN-em. Brak certyfikatu z naszego PKI = brak sesji TLS (`verify_peer`, `fail_if_no_peer_cert = true`).

Konta hasłowe istnieją tylko dla portu 1883 (dowód „przed”, sekcja 6). Tworzy je skrypt `emqx/init-users.sh` przy starcie kontenera brokera. Na podstawie haseł z `.env` zapisuje on w kontenerze (w `/tmp`, poza wolumenem i dyskiem hosta) plik CSV w formacie:

```csv
user_id,password,is_superuser
gw-hvk-01,<DEVICE_PASSWORD z .env>,false
nodered-01,<SCADA_PASSWORD z .env>,false
```

`emqx.conf` (sekcja `authentication`, `bootstrap_file`) importuje ten plik przy pierwszym starcie do wbudowanej bazy EMQX. Hasła są tam zapisywane jako **SHA-256 z solą**, a nie jawnym tekstem. Dzięki temu żadne hasło nie jest zapisane w repozytorium.

Żadne konto nie ma `is_superuser=true`. Superużytkownik omija ACL, więc nadanie tej flagi złamałoby zasadę najmniejszych uprawnień.

Weryfikacja w Dashboardzie: <http://localhost:18083> → **Access Control → Authentication → Built-in Database → Users**. 📸 Lista kont.

Test uwierzytelniania w panelu symulatora (<http://localhost:8000>), pole **Konto**:
- tryb mTLS, `gw-hvk-01 bez certyfikatu klienta` → przy TLS 1.2 *Błąd TLS: SSLV3_ALERT_HANDSHAKE_FAILURE*, przy TLS 1.3 broker wysyła alert `certificate_required` po uścisku dłoni i klient nie dostaje CONNACK; w logu brokera `certificate_required`,
- tryb mTLS, certyfikat `gw-hvk-01` i w polu **Użytkownik** wpisane `nodered-01` → broker i tak traktuje klienta jako `gw-hvk-01` (w logach `username: gw-hvk-01`), więc polecenia SCADA są odrzucane,
- tryb bez szyfrowania (1883 włączony), `gw-hvk-01 + błędne hasło` → *Broker odrzucił połączenie: Bad user name or password (0x86)*; `anonimowo` → to samo, bo dostęp anonimowy jest wyłączony.

> Konta można też dodać ręcznie w Dashboardzie (**Users → + Add**). Konta z `.env` są importowane tylko wtedy, gdy baza jest pusta. Aby zaimportować je ponownie po zmianie haseł: `docker compose down -v && docker compose up -d`.

---

## 5. Zadanie: plik `acl.conf`

Pełna treść znajduje się w `emqx/acl.conf`. Do sprawozdania skopiuj listing (📄) i dodaj opis, np.:

```erlang
{allow, {username, "gw-hvk-01"}, publish,
    ["smartmed/hvk/+/gw-hvk-01/tele/#",
     "smartmed/hvk/+/gw-hvk-01/evt/#",
     "smartmed/hvk/+/gw-hvk-01/ack/#",
     "smartmed/hvk/+/gw-hvk-01/state"]}.
{allow, {username, "gw-hvk-01"}, subscribe,
    ["smartmed/hvk/+/gw-hvk-01/cmd/#"]}.

{allow, {username, "nodered-01"}, subscribe,
    ["smartmed/#"]}.
{allow, {username, "nodered-01"}, publish,
    ["smartmed/hvk/+/+/cmd/#",
     "smartmed/hvo/+/+/cmd/#"]}.

{allow, {username, "monitor-01"}, subscribe,
    ["smartmed/hvk/or3/+/tele/#"]}.

{deny, all}.
```

**Uzasadnienie uprawnień (propozycja tekstu):**

- **`gw-hvk-01`** (brama sal operacyjnych) ma prawo **zapisu (publish)** wyłącznie we **własnej gałęzi** (`<id-urządzenia>` = jej CN): pomiary `tele/…`, alarmy `evt/…`, potwierdzenia poleceń `ack/…` i stan `state` (online/offline, także LWT). Symbol `+` na poziomie `<obiekt>` obejmuje wszystkie sale obsługiwane przez bramę (`or1`, `or3`…). Ma prawo **odczytu (subscribe)** tylko poleceń adresowanych do siebie (`cmd/#`). Przejęta brama nie wyda więc polecenia innemu urządzeniu, nie podrobi pomiarów innej strefy (np. ciśnienia tlenu `smartmed/gaz/…`) i nie podsłucha reszty szpitala.
- **`nodered-01`** (Node-RED – nadzór SCADA/BMS) ma **odczyt** całego drzewa `smartmed/#` i **zapis** wyłącznie do tematów poleceń `cmd/…` stref, które przyjmują polecenia (HVK, HVO). **Nie może publikować w `tele/…`**, więc nie podrobi pomiaru żadnego urządzenia (integralność danych). Strefy gazów medycznych i zasilania nie przyjmują poleceń w ogóle (ADR-02), więc nie ma dla nich reguły `cmd`.
- **`esp-gaz-p-01…10`, `esp-gaz-c-01…04`** (węzły tlenu) i **`kd-srv-01`** (kontrola dostępu) – tylko **zapis**, każde we własnej gałęzi. Dla węzłów tlenu wystarcza jedna reguła z `${username}`, czyli CN certyfikatu.
- **Walidacja w bramie (warstwa aplikacji):** ACL decyduje, *kto* może wysłać polecenie; brama dodatkowo sprawdza *treść* – zmiana trybu sali wymaga dwóch różnych zatwierdzających (`approved_by`, ADR-06) i rosnącego `seq` (ochrona przed powtórzeniem). Odrzucenie trafia na `ack/mode` z `"result":"rejected"`.
- **`ai-guard-01`** (Strażnik AI) – **odczyt** telemetrii i zdarzeń, **zapis** tylko we własnej gałęzi `smartmed/mon/…`. Nie ma prawa do `cmd`, więc nawet przejęty nie zmieni nastaw wentylacji.
- **`monitor-01`** – odbiornik testu HVK-01 z etapu 4: tylko czyta telemetrię sali OR3. **`test-injector-01`** ma ważny certyfikat, ale żadnej reguły – więc nic nie może.
- **`{deny, all}.`** oraz- **`{deny, all}.`** oraz `authorization.no_match = deny` w `emqx.conf` odrzucają wszystko, czego jawnie nie dozwolono. Obejmuje to subskrypcję `#` („podsłuch całego brokera”) i tematów systemowych `$SYS/#`. Tak działa domyślna odmowa (*default deny*) i zasada najmniejszych uprawnień (*least privilege*).
- `authorization.cache.enable = false`, więc każda operacja jest sprawdzana na bieżąco.

> Po zmianie `acl.conf` uruchom ponownie broker: `docker compose restart emqx`.

---

## 6. 📸 Dowód z Wiresharka nr 1 — brak zabezpieczeń (port 1883)

0. Port 1883 jest w konfiguracji docelowej wyłączony. Włącz go na czas tego dowodu:
   ```bash
   MQTT_PLAIN_ENABLE=true docker compose up -d
   ```
   (całe `up -d`, nie samo `emqx` – sniffer współdzieli sieć z brokerem i musi zostać odtworzony razem z nim). Po zrobieniu zrzutów wyłącz port: `docker compose up -d`.
1. Uruchom przechwytywanie (otworzy się Wireshark):
   ```bash
   ./scripts/wireshark-live.sh plain
   ```
2. W panelu symulatora <http://localhost:8000>: tryb **Bez szyfrowania (1883)**, konto `gw-hvk-01` → **Połącz** → **Wyślij 1 pomiar** (lub **Start**). Jeden pomiar to 4 publikacje – po jednej na parametr.
3. W Wiresharku w filtrze wyświetlania wpisz `mqtt`.
4. Kliknij pakiet **Publish Message [smartmed/hvk/or1/gw-hvk-01/tele/dp_pa]** i rozwiń **MQ Telemetry Transport Protocol**. Widać:
   - **Topic:** `smartmed/hvk/or1/gw-hvk-01/tele/dp_pa` – czyli który szpitalny system, która sala i które urządzenie,
   - **Message:** `{"ts": "...", "v": 15.2, "u": "Pa", "q": "good", "seq": 3}` jawnym tekstem (także w panelu bajtów na dole). Pozostałe 3 pakiety to `t_c`, `rh_pct` i `flow_m3h`.
5. Dodatkowo kliknij **Connect Command**. Pola **User Name** i **Password** są widoczne jawnym tekstem. To mocny argument w sprawozdaniu: bez TLS hasło urządzenia może przechwycić każdy w sieci.
6. Opcjonalnie: PPM na pakiet → **Follow → TCP Stream** pokazuje całą rozmowę jako tekst.

📸 Zrzut z rozwiniętym pakietem PUBLISH (temat + treść). Dobrze, by na zrzucie było też widać port `1883` w kolumnach/szczegółach TCP.

Filtry, które się przydadzą: `mqtt`, `tcp.port == 1883`, `mqtt.msgtype == 3` (tylko PUBLISH), `mqtt.passwd`.

---

## 7. 📸 Dowód z Wiresharka nr 2 — po zabezpieczeniu (port 8883, mTLS)

1. W panelu symulatora kliknij **Rozłącz**.
2. Uruchom przechwytywanie **przed** połączeniem, bo handshake odbywa się tylko raz, przy nawiązaniu połączenia:
   ```bash
   ./scripts/wireshark-live.sh tls
   ```
3. W panelu: tryb **Szyfrowane mTLS (8883)**, wersja **TLS 1.2**, zaznaczona **weryfikacja certyfikatu**, certyfikat klienta `CN=gw-hvk-01` → **Połącz** → **Start**. W panelu pojawi się ramka z protokołem, szyfrem, certyfikatem serwera i certyfikatem klienta (📸 dodatkowy zrzut).
4. W Wiresharku wpisz filtr `tls`. Widać kolejno:
   - **Client Hello** (SNI = `emqx`),
   - **Server Hello, Certificate, Server Key Exchange, Certificate Request, Server Hello Done** — serwer przedstawia certyfikat (łańcuch: emqx → Issuing CA) i **żąda certyfikatu klienta**,
   - **Certificate, Client Key Exchange, Certificate Verify, Change Cipher Spec, Encrypted Handshake Message** — klient wysyła swój certyfikat (CN=gw-hvk-01) i dowodzi, że ma klucz prywatny,
   - **Change Cipher Spec, Encrypted Handshake Message** (od serwera),
   - potem już tylko **Application Data**.
5. Kliknij pakiet **Application Data** i rozwiń **Transport Layer Security → TLSv1.2 Record Layer: Application Data Protocol** → pole **Encrypted Application Data**. Zamiast tematu i treści widać losowe bajty, a login i hasło także są zaszyfrowane.

📸 Zrzut z listą pakietów handshake + rozwiniętym „Encrypted Application Data”.

Dlaczego TLS 1.2: w TLS 1.3 po *Server Hello* cała reszta handshake'u (w tym oba certyfikaty i Certificate Request) jest już zaszyfrowana, więc Wireshark pokaże tylko *Client Hello*, *Server Hello*, *Change Cipher Spec* i *Application Data*. To też poprawny dowód, ale na zrzucie z TLS 1.2 wyraźniej widać „proces uścisku dłoni”. Możesz zrobić oba i opisać różnicę.

Filtry: `tls`, `tcp.port == 8883`, `tls.handshake`, `tls.app_data`.

<details>
<summary>Opcjonalnie: odszyfrowanie ruchu TLS w Wiresharku (dowód, że w środku jest MQTT)</summary>

1. Odkomentuj w `.env` linię `TLS_KEYLOG_FILE=/captures/tls-keys.log`.
2. `docker compose up -d simulator` (kontener zostanie odtworzony).
3. Połącz się przez TLS i nagraj ruch. Następnie w Wiresharku: **Edit → Preferences → Protocols → TLS → (Pre)-Master-Secret log filename** → wskaż `captures/tls-keys.log`.
4. Pakiety „Application Data” zamienią się w pakiety MQTT. To pokazuje, że bez kluczy sesji (które ma tylko klient i serwer) treści nie da się odczytać.
5. Po zakończeniu usuń linię z `.env`, plik `captures/tls-keys.log` i ponownie wykonaj `docker compose up -d simulator`.
</details>

---

## 8. 📸 Dowód ACL — odrzucenie publikacji (Denied PUBLISH)

1. W osobnym terminalu śledź logi brokera, odfiltrowane do wpisów o odmowie:
   ```bash
   docker compose logs -f emqx | grep --line-buffered -E 'denied|not_authorized|authentication_failure'
   ```
2. W panelu symulatora (połączony jako `gw-hvk-01`), sekcja **4. Test uprawnień (ACL)**: kliknij **brama → polecenie ✕** (temat `smartmed/hvk/or1/gw-hvk-01/cmd/mode`, QoS 1) → **Publikuj**.
   Brama próbuje sama wydać polecenie zmiany trybu sali, choć polecenia może wyłącznie odbierać. Drugi przykład: **fałszywe ciśnienie O₂ ✕** – brama wentylacji próbuje podrobić pomiar ciśnienia tlenu w strefie gazów medycznych.
3. W logach EMQX pojawią się wpisy:
   ```
   [info]    tag: AUTHZ, clientid: gw-hvk-01-..., msg: authorization_permission_denied, ..., username: gw-hvk-01,
             topic: smartmed/hvk/or1/gw-hvk-01/cmd/mode, source: file, action: PUBLISH(Q1,R0)
   [warning] tag: AUTHZ, clientid: gw-hvk-01-..., msg: cannot_publish_to_topic_due_to_not_authorized, ...,
             username: gw-hvk-01, topic: smartmed/hvk/or1/gw-hvk-01/cmd/mode, reason: not_authorized
   ```
   EMQX nie wypisuje dosłownie „Denied PUBLISH”, bo to komunikat brokera Mosquitto. Jego odpowiednikiem w EMQX jest `authorization_permission_denied ... action: PUBLISH` i `cannot_publish_to_topic_due_to_not_authorized`.
4. Panel symulatora pokazuje jednocześnie odpowiedź brokera: **ODMOWA publikacji … PUBACK Not authorized (0x87)** (MQTT 5).

📸 Zrzut terminala z logami (najlepiej obok panelu symulatora z czerwonym wpisem).

**Dodatkowe testy (warto mieć w sprawozdaniu):**
- Subskrypcja `#` w panelu → `authorization_permission_denied ... action: SUBSCRIBE` + w panelu `SUBACK Not authorized (0x87)`.
- SCADA (`nodered-01`) próbuje podrobić pomiar Δp sali:
  ```bash
  ./scripts/scada.sh deny      # -> received PUBACK (Mid: 1, RC:135)  (135 = 0x87 Not authorized)
  ```
- Poprawne działanie uprawnień SCADA (w drugim terminalu – brama w panelu musi być połączona i wysyłać pomiary):
  ```bash
  ./scripts/scada.sh sub               # telemetria 4 parametrów, evt/alarm, state i ack sali OR1
  ./scripts/scada.sh mode              # zmiana trybu sali na septyczny (podciśnienie) – 2 zatwierdzających
  ./scripts/scada.sh mode operation    # powrót do trybu operacji
  ./scripts/scada.sh mode1             # tylko 1 zatwierdzający -> broker przepuszcza (ACL OK), ale brama odrzuca:
                                       #    ack/mode {"result":"rejected","reason":"dual_approval_required"}
  ./scripts/scada.sh config            # interwał pomiarów 1 s ({"cmd":"set_interval","value":1})
  ```
  Polecenia: `cmd/mode` – `{"mode":"operation|standby|septic_negative","req":…,"approved_by":[…],"seq":…}`; `cmd/config` – `set_interval`, `start`, `stop`. Te same polecenia są w panelu jako presety „SCADA: …” (zaloguj się wtedy jako `nodered-01`).
- Panel sali ma dwie grupy zdarzeń. Po najechaniu na przycisk widać, co się stanie i po czym to rozpoznać:
  - **ATAK** – celowe zakłócenie jednego urządzenia: atakujący fałszuje odczyt Δp (HVK-01), nawiewu (HVK-03), wilgotności albo temperatury (HVK-02). Zmienia się tylko jeden parametr, a sala fizycznie się nie zmienia. Strażnik AI (<http://localhost:8001> i góra dashboardu w Grafanie) pisze wtedy, który odczyt jest fałszywy, np. „ATAK: fałszywy odczyt Δp (HVK-01)”, i co zrobić. Atak **Temperatura +1,2°C** mieści się w normie, ale nie pasuje do wilgotności – wykrywa go sieć korelacji Strażnika.
  - **AWARIA** – prawdziwe zdarzenie w sali: kilka powiązanych parametrów zmienia się naraz, z bezwładnością sali (model w `simulator/app/sensor.py`: Δp zależy od nawiewu, a wilgotność od temperatury). Każda awaria ma własny wzór korelacji, po którym Strażnik AI ją nazywa. Wentylator i okno rozpoznaje od razu, a filtr, chłodnicę i nagrzewnicę po 20–60 s:

    | Awaria | Δp | Nawiew | Temperatura | Wilgotność wzgl. |
    |---|---|---|---|---|
    | Awaria wentylatora nawiewu | ↓ od razu | ↓ od razu | ↑ w minuty | ↓ (cieplejsze powietrze) |
    | Zatkany filtr HEPA | ↓ powoli | ↓ powoli | lekko ↑ | ≈ |
    | Awaria chłodnicy (lato) | ≈ | ≈ | ↑ | lekko ↑ (brak osuszania) |
    | Awaria nagrzewnicy (zima) | ≈ | ≈ | ↓ | ↑ (chłodniejsze powietrze) |
    | Otwarte okno (zima) | → 0 od razu | ≈ | ↓ | najpierw ↑, po zamknięciu ↓ poniżej normy |

    Wilgotność względna zależy od temperatury: przy tej samej ilości wody chłodniejsze powietrze ma wyższe RH, a cieplejsze niższe (wzór Magnusa). Dlatego otwarte zimą okno najpierw PODNOSI RH, a spadek widać dopiero po zamknięciu i ponownym ogrzaniu sali.
  - **Przywróć normalną pracę** kończy ataki od razu, a awarię zamienia w powrót do normy (z bezwładnością sali).
- Wejście parametru w alarm zmienia kafelek na czerwony, a brama publikuje `evt/alarm` (wejście w alarm i powrót do normy) – widać to w `./scripts/scada.sh sub`.
- Dashboard → **Access Control → Authorization → File** zawiera statystyki `allow`/`deny`.
- Klient bez certyfikatu: `./scripts/scada.sh nocert` → `tlsv13 alert certificate required`, w logu brokera `certificate_required`.

**Powtórzenie testu HVK-01 z etapu 4 (wariant „po”) na tym brokerze:**
```bash
./scripts/hvk01-post.sh
```
Skrypt odtwarza kolejność z `test-HVK01/post-mtls-acl/` (brama `gw-hvk-01` seq 1–2, atak `test-injector-01` seq 3, próba bez certyfikatu, powrót seq 4) i zapisuje logi oraz pcap w `test-HVK01/post-mtls-acl-emqx/`. Oczekiwany wynik: `monitor-01` odbiera seq 1, 2 i 4; seq 3 kończy się `PUBACK RC:135` i `authorization_permission_denied`; klient bez certyfikatu – `certificate_required`.

---

## 9. Rozwiązywanie problemów

| Objaw | Rozwiązanie |
|---|---|
| `required variable ... is missing a value: Ustaw ... w pliku .env` | Brak pliku `.env` lub pustej wartości: `cp .env.example .env` i ustaw hasła (sekcja 1). |
| `emqx-broker` kończy pracę z komunikatem `BŁĄD: ustaw wartość ...` | W `.env` zostało `Wpisz haslo` albo wartość zawiera niedozwolony znak. Popraw ją i uruchom `docker compose up -d`. |
| Hasło z `.env` nie działa (MQTT lub Dashboard) | Hasło zmieniono po pierwszym starcie brokera: `docker compose down -v && docker compose up -d`. |
| `bind source path does not exist: .../certs/ca.crt` | Najpierw `./scripts/generate-certs.sh`. Jeśli pliki istnieją, a błąd nadal występuje, ponów `docker compose up -d` (Docker Desktop czasem odświeża widok katalogu z opóźnieniem). |
| `bind source path does not exist: .../ai-guard-01.crt` albo `Broker odrzucił subskrypcję` w `docker logs ai-guard` | Lab był uruchomiony przed dodaniem Strażnika AI. Dogeneruj certyfikat i wczytaj nowe ACL: `docker compose down && ./scripts/generate-certs.sh && docker compose up -d --build`. |
| Monit Strażnika AI w Grafanie pokazuje „brak danych”, a jego panel <http://localhost:8001> działa | Telegraf działa jeszcze ze starą konfiguracją. Po pobraniu zmian: `docker compose up -d --build && docker compose restart telegraf`. |
| Panel, sekcja 3: „niepołączone (tylko mTLS)”, w dzienniku `Brak certyfikatu esp-gaz-p-03` | Lab był uruchomiony przed dodaniem tlenu i drzwi. Dogeneruj certyfikaty i wczytaj nowe ACL: `docker compose down && ./scripts/generate-certs.sh && docker compose up -d --build`, potem **Połącz**. |
| `emqx-broker` nie jest `healthy` | `docker compose logs emqx` — najczęściej błąd w `emqx.conf` lub `acl.conf` (każda reguła musi kończyć się kropką). |
| Wireshark: „Couldn't run dumpcap” / brak uprawnień | Wyloguj się i zaloguj ponownie (grupa `wireshark`) albo użyj `./scripts/capture-to-file.sh plain`, a potem `wireshark captures/<plik>.pcap` (otwarcie pliku nie wymaga uprawnień). |
| Wireshark pusty | Ruch pojawia się dopiero po akcji w panelu. Przy TLS najpierw uruchom skrypt, potem kliknij **Połącz**. |
| Błąd TLS „Hostname mismatch / IP address mismatch” | Łącz się pod nazwą z certyfikatu (`emqx` w kontenerze, `localhost` z hosta). Aby dodać IP: `EXTRA_SAN="IP:192.168.1.50" FORCE=1 ./scripts/generate-certs.sh && docker compose restart emqx`. |
| Po aktualizacji repozytorium broker nie startuje: `required variable DEVICE_PASSWORD is missing` | Zmienna `SENSOR_PASSWORD` w `.env` zmieniła nazwę na `DEVICE_PASSWORD` – popraw `.env` (wzór w `.env.example`). Konta zmieniły się na `gw-hvk-01`/`nodered-01`, więc wykonaj też `docker compose down -v && ./scripts/generate-certs.sh && docker compose up -d --build`. |
| Panel: `Błąd TLS: SSLV3_ALERT_HANDSHAKE_FAILURE` albo brak CONNACK przez TLS | Nie wybrano certyfikatu klienta (pole **Certyfikat klienta (mTLS)**) – na 8883 jest wymagany. |
| `Błąd konfiguracji TLS: Brak certyfikatu klienta /certs/clients/...` | Brak certyfikatu dla tego CN: `CLIENTS="<CN>" ./scripts/generate-certs.sh`, potem `docker compose up -d simulator`. |
| Połączenie z 1883 odrzucane (`Connection refused` / błąd sieci) | Port 1883 jest domyślnie wyłączony: `MQTT_PLAIN_ENABLE=true docker compose up -d` (sekcja 6). |
| Po zmianie `MQTT_PLAIN_ENABLE` Wireshark/sniffer nic nie łapie (`eth0: No such device`) | Broker został odtworzony, a sniffer został przy starej sieci. Uruchom `docker compose up -d` (bez nazwy usługi). |
| Brak danych w Grafanie, w `docker compose logs emqx` wpisy `authorization_permission_denied` dla `historian-01` | EMQX działa ze starym `acl.conf` (bez `historian-01`). Uruchom `docker compose up -d --force-recreate emqx sniffer`, potem `docker compose restart telegraf`. |
| `bind source path does not exist: .../certs/services/influxdb.crt` albo `.../historian-01.crt` | Certyfikaty historiana jeszcze nie istnieją: `./scripts/generate-certs.sh` (istniejące PKI zostaje). |
| Grafana: `datasource ... token` / `401 unauthorized` z InfluxDB | Wolumen tokenów nie pasuje do bazy (np. usunięto tylko jeden z wolumenów). Utwórz historian od nowa: `docker compose rm -sf influxdb telegraf grafana && docker volume rm iot-etap3_influxdb_data iot-etap3_influxdb_config iot-etap3_influx_tokens && docker compose up -d` (usuwa zebrane dane). |
| Hasło `INFLUXDB_ADMIN_PASSWORD` / `GRAFANA_ADMIN_PASSWORD` z `.env` nie działa | Obie usługi przyjmują hasło tylko przy pierwszym starcie pustej bazy; zmiana wymaga usunięcia ich wolumenów (jak wyżej, dla Grafany `iot-etap3_grafana_data`). |
| Nie pamiętam hasła do Dashboardu | Sprawdź `EMQX_DASHBOARD_PASSWORD` w `.env`. Jeśli zostało zmienione w panelu: `docker compose down -v && docker compose up -d` resetuje bazę brokera. |

## 10. Sprzątanie

```bash
docker compose down        # zatrzymanie (dane brokera i historiana zostają)
docker compose down -v     # + usunięcie wolumenów: baza EMQX (konta, hasło Dashboardu),
                           #   dane i tokeny InfluxDB, ustawienia Grafany
```

---

## 11. Historian OT-03: zapis odczytów w InfluxDB i dashboard w Grafanie

Odczyty z bramy trafiają do bazy szeregów czasowych, tak jak w architekturze projektu (OT-03 historian, [docs/01](../docs/01-inwentaryzacja-aktywow.md), przepływ F-16 w [docs/02](../docs/02-przeplywy-danych-dfd.md)):

```
gw-hvk-01 ──MQTT/mTLS──> EMQX ──MQTT/mTLS──> Telegraf (historian-01) ──HTTPS──> InfluxDB <──HTTPS── Grafana
                                                                                                    ↑
                                                                                            przeglądarka :3000
```

W architekturze docelowej szeregi czasowe zapisuje Node-RED (F-16). W labie nie ma Node-RED, więc jego rolę w tym przepływie pełni Telegraf. Zabezpieczenia:

| Element | Ograniczenie |
|---|---|
| Telegraf → EMQX | certyfikat klienta `historian-01`; w `acl.conf` tylko **subscribe** (`tele`, `evt`, `state`, `smartmed/mon/+/+/ai/#`), żadnego publish – przejęty historian nie podrobi pomiaru ani polecenia |
| Telegraf → InfluxDB | HTTPS z weryfikacją certyfikatu `influxdb`; token **tylko do zapisu** koszyka `telemetria` |
| Grafana → InfluxDB | HTTPS z weryfikacją certyfikatu; token **tylko do odczytu** koszyka `telemetria` |
| Token administratora InfluxDB | powstaje przy pierwszym starcie i zostaje tylko w kontenerze `influxdb` (nie ma go w `.env`, Telegrafie, Grafanie ani repozytorium); por. podatność OT-03 w docs/01 („token administracyjny zapisany w flow Node-RED”) |
| Panele WWW | InfluxDB i Grafana nasłuchują tylko na `127.0.0.1`; Grafana bez rejestracji i dostępu anonimowego |

Tokeny usług tworzy `historian/influxdb/init-tokens.sh` przy pierwszym starcie pustej bazy i zapisuje je w wolumenie `influx_tokens`. Każdy plik może przeczytać tylko jego właściciel: `telegraf_token` – UID Telegrafa, `grafana_token` – UID Grafany.

### Co jest zapisywane

Koszyk `telemetria`, organizacja `smartmed`, domyślna retencja 30 dni. Tagi pochodzą z tematu `smartmed/<zone>/<room>/<device>/…`:

| Measurement | Temat | Pola | Tagi |
|---|---|---|---|
| `telemetry` | `…/tele/<metryka>` | `v` (wartość), `seq` | `zone`, `room`, `device`, `metric`, `unit`, `quality` |
| `event` | `…/evt/<zdarzenie>` | `state`, `metric`, `v`, `u`, `seq` (brama) albo `state`, `cause`, `diagnosis`, `title`, `detail`, `advice`, `status`, `todo`, `src` (Strażnik AI) albo `state`, `door`, `seq` (drzwi serwerowni) | `zone`, `room`, `device`, `event` |
| `device_state` | `…/state` | `value` = `online`/`offline` | `zone`, `room`, `device` |
| `ai_score` | `smartmed/mon/…/ai/<wynik>` | `v` (wynik / próg), `kmeans` (stan sali), `correlation` (zgodność czujników), `anomaly`, `seq`, `status` (co się dzieje w sali), `todo` (co zrobić) | `zone`, `room`, `device`, `metric`, `src` |

Czas punktu to chwila odbioru przez historiana, a nie pole `ts` z wiadomości. Dzięki temu podrobiona wiadomość nie może wpisać się w przeszłość ani w przyszłość.

### Uruchomienie

Przy istniejącym środowisku z etapu 3 wystarczą trzy kroki:

```bash
nano .env                       # dopisz INFLUXDB_ADMIN_PASSWORD i GRAFANA_ADMIN_PASSWORD (wzór w .env.example)
./scripts/generate-certs.sh     # dogeneruje certyfikaty historian-01 i influxdb (istniejące PKI zostaje)
docker compose up -d            # całe "up -d": EMQX musi wczytać nowy acl.conf, sniffer idzie razem z nim
docker compose ps               # influxdb (healthy), telegraf i grafana Up
docker compose logs telegraf    # 4x "Connected [ssl://emqx:8883]", bez błędów
```

Następnie w panelu symulatora (<http://localhost:8000>) połącz bramę przez mTLS i włącz wysyłanie pomiarów. Dashboard otwiera się po zalogowaniu do Grafany (<http://localhost:3000>), folder **Smart-Med**.

Szybkie sprawdzenie zawartości bazy z konsoli (bez Grafany):
```bash
docker compose exec influxdb influx query --skip-verify \
  'from(bucket:"telemetria") |> range(start:-1m) |> filter(fn:(r)=>r._measurement=="telemetry" and r._field=="v") |> last()'
```
(`--skip-verify` tylko dlatego, że klient w kontenerze InfluxDB nie ma Root CA laboratorium; Telegraf i Grafana certyfikat weryfikują.)

### Dashboard „Smart-Med — sala operacyjna (historian OT-03)”

Zmienne **Sala** i **Brama** u góry wybierają urządzenie. Panele:

| Sekcja | Co pokazuje |
|---|---|
| Góra dashboardu | monit Strażnika AI: co się dzieje w sali (zielony – praca normalna, fioletowy – atak, czerwony – awaria, niebieski – zmiana trybu), co zrobić i czy kontener `ai-guard` działa |
| Stan bieżący | stan bramy (ONLINE/OFFLINE z LWT) i ostatnie wartości 4 parametrów; kolor = poza/w paśmie alarmowym |
| Przebiegi parametrów sali | wykresy Δp, temperatury, wilgotności i nawiewu z progami alarmu (linie przerywane); przerwa w danych > 10 s jest widoczna jako dziura w linii; czas ataku jest zaznaczony na fioletowo, a awarii i innych alarmów na czerwono (włączniki **Ataki** i **Awarie i inne alarmy** u góry) |
| Tlen medyczny i drzwi serwerowni OT | osobny monit Strażnika AI dla tlenu, stan drzwi i wykres ciśnienia; pomarańczowe tło = drzwi otwarte, fioletowe = możliwy atak, czerwone = awaria; tabela alarmów |
| Zdarzenia bramy i ciągłość danych | tabela `evt/alarm`; liczba wiadomości na minutę (norma 30 na metrykę, 120 razem); liczniki powtórzonych/cofniętych numerów `seq` (replay, wstrzyknięcie) i luk w numeracji (zgubione wiadomości) |
| Strażnik AI (etap 5) | wyniki obu modeli, które wykrywają anomalie: stan (K-means) i zgodność czujników (sieć korelacji), alarm > 1; tabela alarmów: zdarzenie, opis, co zrobić i wartości próbki, „koniec” = alarm zamknięty. Dane z kontenera `ai-guard` (katalog `edge-ai`, panel <http://localhost:8001>); puste, gdy Strażnik nie działa |

Progi na panelach odpowiadają trybowi sali „operacja”. Po przełączeniu sali w tryb „dyżur” albo „septyczny” brama zmienia wartość zadaną Δp i nawiewu, a progi w dashboardzie zostają takie same.

📸 Do sprawozdania: dashboard po wywołaniu zakłócenia w panelu symulatora (np. **AWARIA → Awaria wentylatora nawiewu**): czerwony monit u góry, spadek nawiewu i Δp, czerwone pasmo na wykresach i alarm w tabeli Strażnika.

Dashboard jest wczytywany z pliku `historian/grafana/dashboards/sala-operacyjna.json`. Zmiany w przeglądarce nie są zapisywane, więc trwałą zmianę trzeba wprowadzić w pliku. Grafana sama wczyta go ponownie w ciągu kilkunastu sekund.

---

## Checklista do sprawozdania

- [ ] Certyfikaty — wynik `generate-certs.sh` / `openssl verify` łańcucha Root CA → Issuing CA → serwer/klient (📸)
- [ ] Konta urządzeń — certyfikaty klientów (CN = login) + test bez certyfikatu (`scada.sh nocert`) (📸); konta hasłowe dla 1883 w Dashboard → Users
- [ ] Listing `acl.conf` + uzasadnienie praw (📄, sekcja 5)
- [ ] Broker na 8883 z mTLS, 1883 wyłączony — `emqx ctl listeners`, `openssl s_client` z certyfikatem klienta (📸)
- [ ] Wireshark nr 1 — port 1883, jawny temat i treść (+ hasło w CONNECT) (📸)
- [ ] Wireshark nr 2 — port 8883, handshake TLS z Certificate Request i certyfikatem klienta + Encrypted Application Data (📸)
- [ ] Dowód ACL — logi EMQX z `authorization_permission_denied` / `not_authorized` dla PUBLISH (📸)
- [ ] Historian — dashboard Grafany z przebiegami i alarmami po zakłóceniu w symulatorze (📸, sekcja 11)

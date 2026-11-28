# Etap 3 — bezpieczeństwo komunikacji MQTT: instrukcja wykonania

Instrukcja prowadzi przez wszystkie punkty z `zadania.txt` na CachyOS z **Docker Desktop**. Przy każdym kroku podano, jaki zrzut ekranu wykonać do sprawozdania (📸).

> **Uwaga o literówce w zadaniu:** `ac1. conf` to w rzeczywistości `acl.conf` (ACL = *Access Control List*, małe „L”).

---

## 0. Co jest w projekcie

```
docker-compose.yml        broker + symulator + sniffer (+ klient CLI w profilu "tools")
emqx/emqx.conf            konfiguracja brokera: 8883 z mTLS (CN = login), 1883 wyłączony, autoryzacja
emqx/acl.conf             reguły uprawnień (ACL)
emqx/init-users.sh        tworzy konta hasłowe (tylko dla 1883, dowód „przed”) z haseł w .env
.env.example              wzór pliku .env z hasłami (sam .env nie trafia do repozytorium)
scripts/generate-certs.sh PKI: Root CA (offline) -> Issuing CA -> certyfikat brokera i klientów
scripts/wireshark-live.sh podgląd ruchu MQTT na żywo w Wiresharku
scripts/capture-to-file.sh zapis ruchu do pliku .pcap (alternatywa)
scripts/scada.sh          klient scada_panel (mosquitto_sub/pub) przez mTLS
scripts/hvk01-post.sh     powtórzenie testu HVK-01 z etapu 4 (wariant „po”) na tym brokerze
simulator/                symulator czujnika ciśnienia (Python, FastAPI, paho-mqtt, MQTT 5) z panelem WWW
sniffer/                  kontener z tcpdump podpięty do sieci brokera
```

| Usługa | Adres | Uwagi |
|---|---|---|
| Panel symulatora | <http://localhost:8000> | wybór trybu: bez szyfrowania / mTLS, wybór certyfikatu klienta |
| EMQX Dashboard | <http://localhost:18083> | `admin` / hasło `EMQX_DASHBOARD_PASSWORD` z `.env` |
| MQTT bez szyfrowania | `localhost:1883` (w sieci Dockera: `emqx:1883`) | **domyślnie wyłączony**; tylko do dowodu „przed” (sekcja 6) |
| MQTT przez TLS (mTLS) | `localhost:8883` (w sieci Dockera: `emqx:8883`) | wymaga certyfikatu klienta z naszego PKI |

**Konfiguracja docelowa (uzgodniona w issue #29, wspólna dla etapów 3 i 4):** broker EMQX, port 8883 z obustronnym TLS. Urządzenie loguje się **certyfikatem klienta**, a jego CN staje się nazwą użytkownika (`peer_cert_as_username = cn`) – login i hasło z pakietu CONNECT są na 8883 ignorowane. Port 1883 i hasła istnieją tylko po to, żeby pokazać w Wiresharku stan „przed”.

**Konta i tematy**

| Tożsamość (CN certyfikatu = login) | Certyfikat (8883) | Hasło (tylko 1883) | Rola |
|---|---|---|---|
| `czujnik_cisnienia` | `certs/clients/czujnik_cisnienia.crt` | `SENSOR_PASSWORD` w `.env` | czujnik ciśnienia PT-101 (urządzenie polowe) |
| `scada_panel` | `certs/clients/scada_panel.crt` | `SCADA_PASSWORD` w `.env` | system nadzoru SCADA/HMI |
| `gw-hvk-01`, `monitor-01`, `test-injector-01` | `certs/clients/<CN>.crt` | – | tożsamości testu HVK-01 z etapu 4 (sekcja 8) |

| Temat | czujnik_cisnienia | scada_panel |
|---|---|---|
| `zaklad/hala1/cisnienie/telemetria` | publikuje | subskrybuje (`zaklad/hala1/+/telemetria`) |
| `zaklad/hala1/cisnienie/status` | publikuje (online/offline, LWT) | subskrybuje (`zaklad/hala1/+/status`) |
| `zaklad/hala1/cisnienie/komendy` | subskrybuje | publikuje (`zaklad/hala1/+/komendy`) |
| każdy inny (`#`, `$SYS/#`, inna hala…) | ✕ | ✕ |

### Dlaczego Wireshark „nie widzi” kontenerów (Docker Desktop)

Docker Desktop uruchamia kontenery w maszynie wirtualnej, więc ruchu symulator → broker **nie widać** na interfejsach hosta (`lo`, `docker0` itp.). Dlatego w projekcie jest kontener **sniffer**. Uruchamia on `tcpdump` we wspólnej przestrzeni sieciowej z brokerem, a skrypt `scripts/wireshark-live.sh` przekazuje pakiety na żywo do Wiresharka na hoście. W Wiresharku **nie musisz wybierać żadnego interfejsu** — skrypt otwiera go od razu z właściwym źródłem.

---

## 1. Przygotowanie (jednorazowo)

1. **Docker Desktop** musi być uruchomiony (`docker ps` działa bez błędu).
2. **Wireshark** jest już zainstalowany (4.7.x), a Twoje konto jest dopisane do grupy `wireshark`. Grupa zacznie w pełni działać po **wylogowaniu i ponownym zalogowaniu**. Do tego czasu skrypt sam użyje `newgrp wireshark`, więc nic nie musisz robić.
   *(Na innym komputerze: `sudo pacman -S wireshark-qt && sudo usermod -aG wireshark $USER`, następnie wyloguj się i zaloguj ponownie.)*
3. Przejdź do katalogu projektu:
   ```bash
   cd ~/Documents/studia-iot-pkt3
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
   | `SENSOR_PASSWORD` | hasło konta MQTT `czujnik_cisnienia` (używane tylko na 1883) |
   | `SCADA_PASSWORD` | hasło konta MQTT `scada_panel` (używane tylko na 1883) |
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
4. **Certyfikaty klientów** – `certs/clients/<CN>.key` i `<CN>.crt` (`extendedKeyUsage=clientAuth`) dla `czujnik_cisnienia`, `scada_panel`, `gw-hvk-01`, `monitor-01`, `test-injector-01`. **CN = login na brokerze.** Kolejne urządzenie: `CLIENTS="nowe-urzadzenie" ./scripts/generate-certs.sh` (istniejące PKI zostaje).

Sprawdzenie:
```bash
openssl verify -CAfile certs/ca.crt -untrusted certs/issuing-ca.crt certs/server.crt              # -> OK
openssl verify -CAfile certs/ca.crt -untrusted certs/issuing-ca.crt certs/clients/czujnik_cisnienia.crt
openssl x509 -in certs/clients/czujnik_cisnienia.crt -noout -subject -issuer -ext extendedKeyUsage
```

📸 Zrzut wyniku skryptu (weryfikacja łańcuchów `OK` + SAN).

> Kto co dostaje: `root-ca.key` i `issuing-ca.key` nie trafiają do żadnego kontenera. Broker dostaje `server.key` + `server.crt` + `ca-chain.crt` (do weryfikacji klientów). Każdy klient dostaje `ca.crt` (żeby zweryfikować broker) oraz **własny** certyfikat i klucz. Katalog `certs/` jest w `.gitignore`, więc klucze prywatne nie trafią do repozytorium.
>
> Masz `certs/` ze starszej wersji (jedno CA)? Skrypt to wykryje – wygeneruj PKI od nowa: `FORCE=1 ./scripts/generate-certs.sh`.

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
  -cert certs/clients/czujnik_cisnienia.crt -key certs/clients/czujnik_cisnienia.key </dev/null 2>/dev/null \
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
czujnik_cisnienia,<SENSOR_PASSWORD z .env>,false
scada_panel,<SCADA_PASSWORD z .env>,false
```

`emqx.conf` (sekcja `authentication`, `bootstrap_file`) importuje ten plik przy pierwszym starcie do wbudowanej bazy EMQX. Hasła są tam zapisywane jako **SHA-256 z solą**, a nie jawnym tekstem. Dzięki temu żadne hasło nie jest zapisane w repozytorium.

Żadne konto nie ma `is_superuser=true`. Superużytkownik omija ACL, więc nadanie tej flagi złamałoby zasadę najmniejszych uprawnień.

Weryfikacja w Dashboardzie: <http://localhost:18083> → **Access Control → Authentication → Built-in Database → Users**. 📸 Lista kont.

Test uwierzytelniania w panelu symulatora (<http://localhost:8000>), pole **Konto**:
- tryb mTLS, `czujnik_cisnienia bez certyfikatu klienta` → przy TLS 1.2 *Błąd TLS: SSLV3_ALERT_HANDSHAKE_FAILURE*, przy TLS 1.3 broker wysyła alert `certificate_required` po uścisku dłoni i klient nie dostaje CONNACK; w logu brokera `certificate_required`,
- tryb mTLS, certyfikat `czujnik_cisnienia` i w polu **Użytkownik** wpisane `scada_panel` → broker i tak traktuje klienta jako `czujnik_cisnienia` (w logach `username: czujnik_cisnienia`), więc komendy SCADA są odrzucane,
- tryb bez szyfrowania (1883 włączony), `czujnik_cisnienia + błędne hasło` → *Broker odrzucił połączenie: Bad user name or password (0x86)*; `anonimowo` → to samo, bo dostęp anonimowy jest wyłączony.

> Konta można też dodać ręcznie w Dashboardzie (**Users → + Add**). Konta z `.env` są importowane tylko wtedy, gdy baza jest pusta. Aby zaimportować je ponownie po zmianie haseł: `docker compose down -v && docker compose up -d`.

---

## 5. Zadanie: plik `acl.conf`

Pełna treść znajduje się w `emqx/acl.conf`. Do sprawozdania skopiuj listing (📄) i dodaj opis, np.:

```erlang
{allow, {username, "czujnik_cisnienia"}, publish,
    ["zaklad/hala1/cisnienie/telemetria",
     "zaklad/hala1/cisnienie/status"]}.
{allow, {username, "czujnik_cisnienia"}, subscribe,
    ["zaklad/hala1/cisnienie/komendy"]}.

{allow, {username, "scada_panel"}, subscribe,
    ["zaklad/hala1/+/telemetria",
     "zaklad/hala1/+/status"]}.
{allow, {username, "scada_panel"}, publish,
    ["zaklad/hala1/+/komendy"]}.

{deny, all}.
```

**Uzasadnienie uprawnień (propozycja tekstu):**

- **`czujnik_cisnienia`** ma prawo **zapisu (publish)** wyłącznie do własnych tematów pomiarowych: `telemetria` (odczyty ciśnienia) i `status` (online/offline, także wiadomość LWT). Ma prawo **odczytu (subscribe)** tylko tematu `komendy`, skąd odbiera polecenia od SCADA (np. zmianę interwału). Czujnik nie może wysyłać komend ani czytać danych innych urządzeń. Przejęty czujnik (np. po wycieku hasła) nie może więc sterować instalacją, np. otworzyć zaworu, ani podsłuchiwać pozostałych pomiarów.
- **`scada_panel`** ma **odczyt** telemetrii i statusu wszystkich czujników w hali (symbol `+` obejmuje jeden poziom — dowolne urządzenie w `hala1`) oraz **zapis** do tematów `komendy`. **Nie może publikować w `telemetria`**, więc nie podrobi pomiaru czujnika (integralność danych). Nie ma też dostępu do innych hal.
- **`gw-hvk-01`, `monitor-01`** – tożsamości testu HVK-01 z etapu 4 na drzewie `smartmed/...` (docs/02 § 5–6): brama publikuje tylko telemetrię własnej gałęzi, monitor tylko ją czyta. **`test-injector-01`** ma ważny certyfikat, ale żadnej reguły – więc nic nie może.
- **`{deny, all}.`** oraz `authorization.no_match = deny` w `emqx.conf` odrzucają wszystko, czego jawnie nie dozwolono. Obejmuje to subskrypcję `#` („podsłuch całego brokera”) i tematów systemowych `$SYS/#`. Tak działa domyślna odmowa (*default deny*) i zasada najmniejszych uprawnień (*least privilege*).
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
2. W panelu symulatora <http://localhost:8000>: tryb **Bez szyfrowania (1883)**, konto `czujnik_cisnienia` → **Połącz** → **Wyślij 1 pomiar** (lub **Start**).
3. W Wiresharku w filtrze wyświetlania wpisz `mqtt`.
4. Kliknij pakiet **Publish Message [zaklad/hala1/cisnienie/telemetria]** i rozwiń **MQ Telemetry Transport Protocol**. Widać:
   - **Topic:** `zaklad/hala1/cisnienie/telemetria`
   - **Message:** `{"sensor_id": "PT-101", ..., "pressure": 6.02, ...}` jawnym tekstem (także w panelu bajtów na dole).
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
3. W panelu: tryb **Szyfrowane mTLS (8883)**, wersja **TLS 1.2**, zaznaczona **weryfikacja certyfikatu**, certyfikat klienta `CN=czujnik_cisnienia` → **Połącz** → **Start**. W panelu pojawi się ramka z protokołem, szyfrem, certyfikatem serwera i certyfikatem klienta (📸 dodatkowy zrzut).
4. W Wiresharku wpisz filtr `tls`. Widać kolejno:
   - **Client Hello** (SNI = `emqx`),
   - **Server Hello, Certificate, Server Key Exchange, Certificate Request, Server Hello Done** — serwer przedstawia certyfikat (łańcuch: emqx → Issuing CA) i **żąda certyfikatu klienta**,
   - **Certificate, Client Key Exchange, Certificate Verify, Change Cipher Spec, Encrypted Handshake Message** — klient wysyła swój certyfikat (CN=czujnik_cisnienia) i dowodzi, że ma klucz prywatny,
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
2. W panelu symulatora (połączony jako `czujnik_cisnienia`), sekcja **3. Test uprawnień (ACL)**: kliknij **czujnik → komendy ✕** (temat `zaklad/hala1/cisnienie/komendy`, QoS 1) → **Publikuj**.
   Czujnik próbuje wydać polecenie „otwórz zawór”, choć może komendy wyłącznie czytać.
3. W logach EMQX pojawią się wpisy:
   ```
   [info]    tag: AUTHZ, clientid: pt101-..., msg: authorization_permission_denied, ..., username: czujnik_cisnienia,
             topic: zaklad/hala1/cisnienie/komendy, source: file, action: PUBLISH(Q1,R0)
   [warning] tag: AUTHZ, clientid: pt101-..., msg: cannot_publish_to_topic_due_to_not_authorized, ...,
             username: czujnik_cisnienia, topic: zaklad/hala1/cisnienie/komendy, reason: not_authorized
   ```
   EMQX nie wypisuje dosłownie „Denied PUBLISH”, bo to komunikat brokera Mosquitto. Jego odpowiednikiem w EMQX jest `authorization_permission_denied ... action: PUBLISH` i `cannot_publish_to_topic_due_to_not_authorized`.
4. Panel symulatora pokazuje jednocześnie odpowiedź brokera: **ODMOWA publikacji … PUBACK Not authorized (0x87)** (MQTT 5).

📸 Zrzut terminala z logami (najlepiej obok panelu symulatora z czerwonym wpisem).

**Dodatkowe testy (warto mieć w sprawozdaniu):**
- Subskrypcja `#` w panelu → `authorization_permission_denied ... action: SUBSCRIBE` + w panelu `SUBACK Not authorized (0x87)`.
- SCADA próbuje podrobić pomiar czujnika:
  ```bash
  ./scripts/scada.sh deny      # -> received PUBACK (Mid: 1, RC:135)  (135 = 0x87 Not authorized)
  ```
- Poprawne działanie uprawnień SCADA (w drugim terminalu):
  ```bash
  ./scripts/scada.sh sub                                   # widać telemetrię i status czujnika
  ./scripts/scada.sh cmd '{"cmd":"set_interval","value":1}'  # czujnik zmienia interwał (widać w dzienniku panelu)
  ```
  Obsługiwane komendy: `set_interval`, `set_setpoint`, `start`, `stop`.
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
| `emqx-broker` nie jest `healthy` | `docker compose logs emqx` — najczęściej błąd w `emqx.conf` lub `acl.conf` (każda reguła musi kończyć się kropką). |
| Wireshark: „Couldn't run dumpcap” / brak uprawnień | Wyloguj się i zaloguj ponownie (grupa `wireshark`) albo użyj `./scripts/capture-to-file.sh plain`, a potem `wireshark captures/<plik>.pcap` (otwarcie pliku nie wymaga uprawnień). |
| Wireshark pusty | Ruch pojawia się dopiero po akcji w panelu. Przy TLS najpierw uruchom skrypt, potem kliknij **Połącz**. |
| Błąd TLS „Hostname mismatch / IP address mismatch” | Łącz się pod nazwą z certyfikatu (`emqx` w kontenerze, `localhost` z hosta). Aby dodać IP: `EXTRA_SAN="IP:192.168.1.50" FORCE=1 ./scripts/generate-certs.sh && docker compose restart emqx`. |
| Panel: `Błąd TLS: SSLV3_ALERT_HANDSHAKE_FAILURE` albo brak CONNACK przez TLS | Nie wybrano certyfikatu klienta (pole **Certyfikat klienta (mTLS)**) – na 8883 jest wymagany. |
| `Błąd konfiguracji TLS: Brak certyfikatu klienta /certs/clients/...` | Brak certyfikatu dla tego CN: `CLIENTS="<CN>" ./scripts/generate-certs.sh`, potem `docker compose up -d simulator`. |
| Połączenie z 1883 odrzucane (`Connection refused` / błąd sieci) | Port 1883 jest domyślnie wyłączony: `MQTT_PLAIN_ENABLE=true docker compose up -d` (sekcja 6). |
| Po zmianie `MQTT_PLAIN_ENABLE` Wireshark/sniffer nic nie łapie (`eth0: No such device`) | Broker został odtworzony, a sniffer został przy starej sieci. Uruchom `docker compose up -d` (bez nazwy usługi). |
| Nie pamiętam hasła do Dashboardu | Sprawdź `EMQX_DASHBOARD_PASSWORD` w `.env`. Jeśli zostało zmienione w panelu: `docker compose down -v && docker compose up -d` resetuje bazę brokera. |

## 10. Sprzątanie

```bash
docker compose down        # zatrzymanie (dane brokera zostają)
docker compose down -v     # + usunięcie wolumenu z bazą EMQX (konta, hasło Dashboardu)
```

---

## Checklista do sprawozdania

- [ ] Certyfikaty — wynik `generate-certs.sh` / `openssl verify` łańcucha Root CA → Issuing CA → serwer/klient (📸)
- [ ] Konta urządzeń — certyfikaty klientów (CN = login) + test bez certyfikatu (`scada.sh nocert`) (📸); konta hasłowe dla 1883 w Dashboard → Users
- [ ] Listing `acl.conf` + uzasadnienie praw (📄, sekcja 5)
- [ ] Broker na 8883 z mTLS, 1883 wyłączony — `emqx ctl listeners`, `openssl s_client` z certyfikatem klienta (📸)
- [ ] Wireshark nr 1 — port 1883, jawny temat i treść (+ hasło w CONNECT) (📸)
- [ ] Wireshark nr 2 — port 8883, handshake TLS z Certificate Request i certyfikatem klienta + Encrypted Application Data (📸)
- [ ] Dowód ACL — logi EMQX z `authorization_permission_denied` / `not_authorized` dla PUBLISH (📸)

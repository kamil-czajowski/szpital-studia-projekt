# Etap 3 — bezpieczeństwo komunikacji MQTT: instrukcja wykonania

Instrukcja prowadzi przez wszystkie punkty z `zadania.txt` na CachyOS z **Docker Desktop**. Przy każdym kroku podano, jaki zrzut ekranu wykonać do sprawozdania (📸).

> **Uwaga o literówce w zadaniu:** `ac1. conf` to w rzeczywistości `acl.conf` (ACL = *Access Control List*, małe „L”).

---

## 0. Co jest w projekcie

```
docker-compose.yml        broker + symulator + sniffer (+ klient CLI w profilu "tools")
emqx/emqx.conf            konfiguracja brokera: listenery 1883/8883, TLS, uwierzytelnianie, autoryzacja
emqx/acl.conf             reguły uprawnień (ACL)
emqx/init-users.sh        tworzy konta urządzeń z haseł w .env przy starcie brokera
.env.example              wzór pliku .env z hasłami (sam .env nie trafia do repozytorium)
scripts/generate-certs.sh generowanie CA, klucza i certyfikatu serwera
scripts/wireshark-live.sh podgląd ruchu MQTT na żywo w Wiresharku
scripts/capture-to-file.sh zapis ruchu do pliku .pcap (alternatywa)
scripts/scada.sh          klient scada_panel (mosquitto_sub/pub) przez TLS
simulator/                symulator czujnika ciśnienia (Python, FastAPI, paho-mqtt, MQTT 5) z panelem WWW
sniffer/                  kontener z tcpdump podpięty do sieci brokera
```

| Usługa | Adres | Uwagi |
|---|---|---|
| Panel symulatora | <http://localhost:8000> | wybór trybu: bez szyfrowania / TLS |
| EMQX Dashboard | <http://localhost:18083> | `admin` / hasło `EMQX_DASHBOARD_PASSWORD` z `.env` |
| MQTT bez szyfrowania | `localhost:1883` (w sieci Dockera: `emqx:1883`) | |
| MQTT przez TLS | `localhost:8883` (w sieci Dockera: `emqx:8883`) | |

**Konta i tematy**

| Konto | Hasło | Rola |
|---|---|---|
| `czujnik_cisnienia` | ustawiane w `.env` — `SENSOR_PASSWORD` w `.env` | czujnik ciśnienia PT-101 (urządzenie polowe) |
| `scada_panel` | ustawiane w `.env` — `SCADA_PASSWORD` w `.env` | system nadzoru SCADA/HMI |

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
   | `SENSOR_PASSWORD` | hasło konta MQTT `czujnik_cisnienia` |
   | `SCADA_PASSWORD` | hasło konta MQTT `scada_panel` |

   Ograniczenia: bez spacji, przecinków i cudzysłowów wewnątrz hasła. W `EMQX_DASHBOARD_PASSWORD` i `EMQX_NODE_COOKIE` nie może być też znaku `#`, bo EMQX traktuje go w zmiennych środowiskowych jako początek komentarza. Jeśli wartość zostanie pusta lub pozostanie `Wpisz haslo`, broker nie wystartuje i wypisze, którą zmienną trzeba poprawić.

   Hasła z `.env` trafiają do kontenera brokera, gdzie zamieniają się w konta (sekcja 4). Symulator dostaje je tylko po to, by wstępnie wypełnić formularz logowania, a `scripts/scada.sh` czyta z `.env` hasło `scada_panel`.

   > Zmiana haseł na już działającym brokerze: konta i hasło Dashboardu są importowane tylko do pustej bazy, więc wykonaj `docker compose down -v && docker compose up -d`.

---

## 2. Zadanie: wygenerowanie certyfikatów TLS (CA, klucz serwera, certyfikat serwera)

```bash
./scripts/generate-certs.sh
```

Skrypt (`openssl`) wykonuje 3 kroki:

1. **CA**: tworzy klucz RSA 4096 `ca.key` i samopodpisany certyfikat `ca.crt` („Studia IoT Lab Root CA”). To własny urząd certyfikacji.
2. **Klucz serwera**: tworzy klucz RSA 2048 `server.key` i żądanie podpisu `server.csr` (CN=emqx).
3. **Certyfikat serwera**: CA podpisuje CSR. Powstaje `server.crt` z rozszerzeniem `subjectAltName`: `emqx`, `localhost`, `127.0.0.1` — czyli nazwami, pod którymi klienci łączą się z brokerem.

Sprawdzenie:
```bash
openssl verify -CAfile certs/ca.crt certs/server.crt          # -> server.crt: OK
openssl x509 -in certs/server.crt -noout -text | less          # szczegóły certyfikatu
```

📸 Zrzut wyniku skryptu (weryfikacja łańcucha `OK` + SAN).

> Kto co dostaje: `ca.key` zostaje u „administratora” i nie trafia do żadnego kontenera. Broker dostaje `server.key` + `server.crt` (+ `ca.crt`), klienci tylko `ca.crt`, żeby móc zweryfikować broker. Katalog `certs/` jest w `.gitignore`, więc klucze prywatne nie trafią do repozytorium.

---

## 3. Uruchomienie brokera i symulatora

```bash
docker compose up -d --build
docker compose ps                     # emqx-broker powinien mieć status (healthy)
docker compose exec emqx emqx ctl listeners
```

W wyniku `listeners` powinny być widoczne `tcp:default` na `0.0.0.0:1883` i `ssl:default` na `0.0.0.0:8883` (`running: true`).

Test TLS z poziomu hosta:
```bash
openssl s_client -connect localhost:8883 -CAfile certs/ca.crt -servername localhost </dev/null 2>/dev/null \
  | grep -E 'Protocol|Cipher is|Verify return'
# -> Verify return code: 0 (ok)
```

📸 `docker compose ps` + `emqx ctl listeners` (dowód uruchomienia brokera na porcie 8883).

---

## 4. Zadanie: konta użytkowników dla urządzeń

Konta tworzy skrypt `emqx/init-users.sh` przy starcie kontenera brokera. Na podstawie haseł z `.env` zapisuje on w kontenerze (w `/tmp`, poza wolumenem i dyskiem hosta) plik CSV w formacie:

```csv
user_id,password,is_superuser
czujnik_cisnienia,<SENSOR_PASSWORD z .env>,false
scada_panel,<SCADA_PASSWORD z .env>,false
```

`emqx.conf` (sekcja `authentication`, `bootstrap_file`) importuje ten plik przy pierwszym starcie do wbudowanej bazy EMQX. Hasła są tam zapisywane jako **SHA-256 z solą**, a nie jawnym tekstem. Dzięki temu żadne hasło nie jest zapisane w repozytorium.

Żadne konto nie ma `is_superuser=true`. Superużytkownik omija ACL, więc nadanie tej flagi złamałoby zasadę najmniejszych uprawnień.

Weryfikacja w Dashboardzie: <http://localhost:18083> → **Access Control → Authentication → Built-in Database → Users**. 📸 Lista kont.

Test uwierzytelniania w panelu symulatora (<http://localhost:8000>), pole **Konto**:
- `czujnik_cisnienia + błędne hasło` → *Broker odrzucił połączenie: Bad user name or password (0x86)*,
- `anonimowo` → to samo, bo dostęp anonimowy jest wyłączony.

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
- **`{deny, all}.`** oraz `authorization.no_match = deny` w `emqx.conf` odrzucają wszystko, czego jawnie nie dozwolono. Obejmuje to subskrypcję `#` („podsłuch całego brokera”) i tematów systemowych `$SYS/#`. Tak działa domyślna odmowa (*default deny*) i zasada najmniejszych uprawnień (*least privilege*).
- `authorization.cache.enable = false`, więc każda operacja jest sprawdzana na bieżąco.

> Po zmianie `acl.conf` uruchom ponownie broker: `docker compose restart emqx`.

---

## 6. 📸 Dowód z Wiresharka nr 1 — brak zabezpieczeń (port 1883)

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

## 7. 📸 Dowód z Wiresharka nr 2 — po zabezpieczeniu (port 8883, TLS)

1. W panelu symulatora kliknij **Rozłącz**.
2. Uruchom przechwytywanie **przed** połączeniem, bo handshake odbywa się tylko raz, przy nawiązaniu połączenia:
   ```bash
   ./scripts/wireshark-live.sh tls
   ```
3. W panelu: tryb **Szyfrowane TLS (8883)**, wersja **TLS 1.2**, zaznaczona **weryfikacja certyfikatu** → **Połącz** → **Start**. W panelu pojawi się ramka z protokołem, szyfrem i certyfikatem serwera (📸 dodatkowy zrzut).
4. W Wiresharku wpisz filtr `tls`. Widać kolejno:
   - **Client Hello** (SNI = `emqx`),
   - **Server Hello, Certificate, Server Key Exchange, Server Hello Done** — serwer przedstawia certyfikat podpisany przez nasze CA,
   - **Client Key Exchange, Change Cipher Spec, Encrypted Handshake Message**,
   - **Change Cipher Spec, Encrypted Handshake Message** (od serwera),
   - potem już tylko **Application Data**.
5. Kliknij pakiet **Application Data** i rozwiń **Transport Layer Security → TLSv1.2 Record Layer: Application Data Protocol** → pole **Encrypted Application Data**. Zamiast tematu i treści widać losowe bajty, a login i hasło także są zaszyfrowane.

📸 Zrzut z listą pakietów handshake + rozwiniętym „Encrypted Application Data”.

Dlaczego TLS 1.2: w TLS 1.3 po *Server Hello* cała reszta handshake'u (w tym certyfikat) jest już zaszyfrowana, więc Wireshark pokaże tylko *Client Hello*, *Server Hello*, *Change Cipher Spec* i *Application Data*. To też poprawny dowód, ale na zrzucie z TLS 1.2 wyraźniej widać „proces uścisku dłoni”. Możesz zrobić oba i opisać różnicę.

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
| Nie pamiętam hasła do Dashboardu | Sprawdź `EMQX_DASHBOARD_PASSWORD` w `.env`. Jeśli zostało zmienione w panelu: `docker compose down -v && docker compose up -d` resetuje bazę brokera. |

## 10. Sprzątanie

```bash
docker compose down        # zatrzymanie (dane brokera zostają)
docker compose down -v     # + usunięcie wolumenu z bazą EMQX (konta, hasło Dashboardu)
```

---

## Checklista do sprawozdania

- [ ] Certyfikaty — wynik `generate-certs.sh` / `openssl verify` (📸)
- [ ] Konta urządzeń — Dashboard → Users (📸) + test złego hasła
- [ ] Listing `acl.conf` + uzasadnienie praw (📄, sekcja 5)
- [ ] Broker na 8883 — `emqx ctl listeners`, `openssl s_client` (📸)
- [ ] Wireshark nr 1 — port 1883, jawny temat i treść (+ hasło w CONNECT) (📸)
- [ ] Wireshark nr 2 — port 8883, handshake TLS + Encrypted Application Data (📸)
- [ ] Dowód ACL — logi EMQX z `authorization_permission_denied` / `not_authorized` dla PUBLISH (📸)

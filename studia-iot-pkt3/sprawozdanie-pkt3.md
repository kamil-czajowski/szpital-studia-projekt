# Sprawozdanie — Etap 3: Bezpieczeństwo komunikacji MQTT

| | |
|---|---|
| **Data wykonania** | 23.11.2026 (rozdziały 1–4); aktualizacja konfiguracji 28.11.2026 (rozdział 4a) |
| **Repozytorium** | <https://gitea.rvbvkrol.uk/matik/studia-iot-pkt3> |

> **Uwaga (28.11.2026):** rozdziały 2–4 opisują pomiar z 23.11.2026 na wcześniejszej wersji laboratorium (czujnik ciśnienia `czujnik_cisnienia`, tematy `zaklad/hala1/...`, logowanie hasłem). Laboratorium przeszło na scenariusz szpitalny i konfigurację docelową – zob. rozdział 4a. Rozdziały 2–4 i rysunki 1–9 są do przepisania po wykonaniu nowych zrzutów według `INSTRUKCJA.md`.

## 1. Cel ćwiczenia

Celem było zabezpieczenie komunikacji MQTT między urządzeniem polowym a brokerem przez:

- **szyfrowanie transmisji** (TLS na porcie 8883) z użyciem własnej infrastruktury certyfikatów (CA),
- **uwierzytelnianie** urządzeń kontami użytkowników,
- **autoryzację** zgodną z zasadą najmniejszych uprawnień (plik `acl.conf`),

oraz sprawdzenie skuteczności tych zabezpieczeń przez analizę ruchu w programie Wireshark i logów brokera.

## 2. Środowisko i architektura

| Element | Wersja / opis |
|---|---|
| System | Linux CachyOS |
| Konteneryzacja | Docker Desktop for Linux, Docker Compose |
| Broker MQTT | EMQX 5.8.6 (`emqx/emqx:5.8.6`) |
| Klient — czujnik | własny symulator czujnika ciśnienia PT-101 (Python 3.12, FastAPI, paho-mqtt 2.1, protokół MQTT 5) z panelem WWW |
| Klient — SCADA | `mosquitto_sub` / `mosquitto_pub` (obraz `eclipse-mosquitto:2`) |
| Analiza ruchu | Wireshark 4.7.4, `tcpdump` w kontenerze „sniffer” |
| Certyfikaty | OpenSSL |

```mermaid
flowchart LR
  SIM["Symulator PT-101<br/>konto: czujnik_cisnienia"] -- "MQTT :1883 (jawnie)<br/>MQTTS :8883 (TLS)" --> EMQX[("Broker EMQX 5.8.6")]
  SCADA["Klient SCADA<br/>konto: scada_panel"] -- "MQTTS :8883" --> EMQX
  SNIF["sniffer (tcpdump)"] -. "wspólna przestrzeń sieciowa" .- EMQX
  SNIF -- "strumień pcap" --> WS["Wireshark (host)"]
```

Wszystkie komponenty uruchamia jeden plik `docker-compose.yml`. Docker Desktop uruchamia kontenery w maszynie wirtualnej, więc ruchu między kontenerami nie widać na interfejsach sieciowych hosta. Do przechwytywania pakietów użyto więc kontenera `sniffer`, który działa we wspólnej przestrzeni sieciowej z brokerem i widzi cały ruch docierający do EMQX. Skrypt `scripts/wireshark-live.sh` przekazuje strumień pcap z `tcpdump` do Wiresharka na hoście w czasie rzeczywistym.

**Przyjęta struktura tematów** (scenariusz: czujnik ciśnienia na rurociągu w hali produkcyjnej):

| Temat | Znaczenie |
|---|---|
| `zaklad/hala1/cisnienie/telemetria` | pomiary ciśnienia (JSON: `sensor_id`, `seq`, `ts`, `pressure` [bar], `status`) |
| `zaklad/hala1/cisnienie/status` | stan urządzenia `online`/`offline` (retained, także jako Last Will) |
| `zaklad/hala1/cisnienie/komendy` | polecenia z systemu SCADA do czujnika (np. zmiana interwału pomiaru) |

## 3. Realizacja zadań

### 3.1. Wygenerowanie certyfikatów TLS (CA, klucz prywatny serwera, certyfikat serwera)

Certyfikaty wygenerowano skryptem `scripts/generate-certs.sh` (OpenSSL) w trzech krokach:

1. **Urząd certyfikacji (CA):** klucz RSA 4096 bit (`ca.key`) i samopodpisany certyfikat `ca.crt` (CN = *Studia IoT Lab Root CA*, `basicConstraints = CA:TRUE`, ważny 10 lat).
2. **Klucz prywatny serwera:** RSA 2048 bit (`server.key`) oraz żądanie podpisania certyfikatu `server.csr` (CN = *emqx*).
3. **Certyfikat serwera:** CSR podpisany przez CA (`server.crt`, SHA-256, ważny 825 dni) z rozszerzeniami:
   - `keyUsage = digitalSignature, keyEncipherment`, `extendedKeyUsage = serverAuth` — certyfikat może służyć wyłącznie do uwierzytelniania serwera TLS,
   - `subjectAltName = DNS:emqx, DNS:emqx-broker, DNS:localhost, DNS:host.docker.internal, IP:127.0.0.1` — nazwy, pod którymi klienci łączą się z brokerem. Klient TLS sprawdza, czy nazwa hosta znajduje się na tej liście, co chroni przed podstawieniem innego serwera.

Poprawność łańcucha zaufania potwierdzono poleceniem `openssl verify -CAfile certs/ca.crt certs/server.crt` (wynik `OK`).

![Rys. 1. Generowanie CA, klucza i certyfikatu serwera oraz weryfikacja łańcucha](screeny/Screenshot_20261123_190437.png)

*Rys. 1. Wynik skryptu `generate-certs.sh` i weryfikacja certyfikatu serwera względem CA.*

![Rys. 2. Szczegóły certyfikatu serwera](screeny/Screenshot_20261123_190120.png)

*Rys. 2. Szczegóły certyfikatu serwera (`openssl x509 -text`): wystawca = CA, podmiot CN = emqx, klucz RSA 2048, rozszerzenia X509v3 (CA:FALSE, TLS Web Server Authentication, Subject Alternative Name).*

**Dystrybucja plików:** klucz `ca.key` nie trafia do żadnego kontenera. Broker otrzymuje tylko `server.key`, `server.crt` i `ca.crt` (montowane w trybie tylko do odczytu), a klienci wyłącznie publiczny `ca.crt`, potrzebny do weryfikacji tożsamości brokera. Katalog `certs/` jest wykluczony z repozytorium (`.gitignore`).

### 3.2. Utworzenie kont użytkowników dla urządzeń

Utworzono dwa konta odpowiadające dwóm rolom w systemie:

| Konto | Rola | Superużytkownik |
|---|---|---|
| `czujnik_cisnienia` | czujnik ciśnienia PT-101 (urządzenie polowe) | nie |
| `scada_panel` | system nadzoru SCADA/HMI | nie |

Uwierzytelnianie skonfigurowano w `emqx/emqx.conf` jako mechanizm hasłowy z wbudowaną bazą danych EMQX:

```hocon
authentication = [
  {
    mechanism = password_based
    backend = built_in_database
    user_id_type = username
    password_hash_algorithm { name = sha256, salt_position = suffix }
    bootstrap_file = "/tmp/emqx-users.csv"
    bootstrap_type = plain
  }
]
```

- Hasła nie są zapisane w repozytorium. Ustawia się je w pliku `.env` (zmienne `SENSOR_PASSWORD`, `SCADA_PASSWORD`). Przy starcie kontenera skrypt `emqx/init-users.sh` tworzy z nich plik importowany przez EMQX do bazy. Broker przechowuje hasła jako skrót **SHA-256 z solą**, nie jawnym tekstem.
- Żadne konto nie ma uprawnień superużytkownika, bo superużytkownik omija reguły ACL.
- Po skonfigurowaniu uwierzytelniania broker odrzuca klientów anonimowych i klientów z błędnym hasłem.

![Rys. 3. Konta w EMQX Dashboard](screeny/Screenshot_20261123_191134.png)

*Rys. 3. Konta urządzeń we wbudowanej bazie EMQX (Dashboard → Access Control → Authentication → Built-in Database); żadne nie jest superużytkownikiem.*

Działanie uwierzytelniania sprawdzono w panelu symulatora. Próba połączenia jako `czujnik_cisnienia` z błędnym hasłem została odrzucona kodem **CONNACK 0x86 — Bad user name or password** (rys. 4). Połączenie z poprawnym hasłem zakończyło się sukcesem: `CONNACK: Success`, publikacja statusu `online` i subskrypcja tematu komend (rys. 5).

![Rys. 4. Odrzucenie połączenia z błędnym hasłem](screeny/Screenshot_20261123_191319.png)

*Rys. 4. Broker odrzuca połączenie z błędnym hasłem (CONNACK 0x86).*

![Rys. 5. Poprawne połączenie czujnika](screeny/Screenshot_20261123_191406.png)

*Rys. 5. Poprawne uwierzytelnienie konta `czujnik_cisnienia` (połączenie bez szyfrowania, port 1883).*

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

**Listing pliku `emqx/acl.conf`:**

```erlang
%% =====================================================================
%%  acl.conf - reguły autoryzacji (ACL) brokera EMQX
%%  Format: {allow|deny, KTO, AKCJA, [TEMATY]}.
%%  Reguły sprawdzane są od góry; pierwsza pasująca decyduje.
%%  Brak pasującej reguły => odmowa (authorization.no_match = deny w emqx.conf).
%% =====================================================================

%% czujnik_cisnienia - urządzenie polowe (czujnik ciśnienia)
%% Tylko WYSYŁA swoje pomiary i status, może jedynie CZYTAĆ komendy.
{allow, {username, "czujnik_cisnienia"}, publish,
    ["zaklad/hala1/cisnienie/telemetria",
     "zaklad/hala1/cisnienie/status"]}.

{allow, {username, "czujnik_cisnienia"}, subscribe,
    ["zaklad/hala1/cisnienie/komendy"]}.

%% scada_panel - system nadzoru (SCADA / HMI)
%% CZYTA telemetrię i status wszystkich czujników w hali,
%% WYSYŁA komendy do czujników. Nie może podszywać się pod czujnik.
{allow, {username, "scada_panel"}, subscribe,
    ["zaklad/hala1/+/telemetria",
     "zaklad/hala1/+/status"]}.

{allow, {username, "scada_panel"}, publish,
    ["zaklad/hala1/+/komendy"]}.

%% Wszystko inne jest zabronione (m.in. subskrypcja "#" i tematów $SYS/#)
{deny, all}.
```

![Rys. 6. Plik acl.conf](screeny/Screenshot_20261123_191602.png)

*Rys. 6. Plik `acl.conf` użyty w ćwiczeniu.*

**Macierz uprawnień:**

| Temat | `czujnik_cisnienia` | `scada_panel` |
|---|---|---|
| `zaklad/hala1/cisnienie/telemetria` | zapis (publish) | odczyt (subscribe) |
| `zaklad/hala1/cisnienie/status` | zapis (publish) | odczyt (subscribe) |
| `zaklad/hala1/cisnienie/komendy` | odczyt (subscribe) | zapis (publish) |
| inne tematy, `#`, `$SYS/#` | brak | brak |

**Uzasadnienie przydzielonych praw:**

- **`czujnik_cisnienia` — tylko zapis pomiarów i statusu, tylko odczyt komend.** Czujnik jest źródłem danych, więc potrzebuje wyłącznie prawa publikowania pod własnymi tematami: `telemetria` dla pomiarów oraz `status` dla komunikatu `online` i wiadomości Last Will `offline`. Polecenia od SCADA może jedynie odbierać. Nie może publikować komend ani czytać danych innych urządzeń. Urządzenia polowe są fizycznie najbardziej narażone na przejęcie (dostęp do obudowy, wyciek hasła z pamięci urządzenia). Przejęty czujnik nie może więc wysłać polecenia sterującego (np. otwarcia zaworu) ani podsłuchiwać innych pomiarów w zakładzie.
- **`scada_panel` — odczyt telemetrii i statusu wszystkich czujników w hali, zapis wyłącznie komend.** SCADA nadzoruje proces, więc czyta pomiary wszystkich urządzeń w `hala1`. Symbol `+` zastępuje dokładnie jeden poziom tematu, czyli dowolne urządzenie, ale nie dowolną ścieżkę. SCADA może wysyłać polecenia (`komendy`), ale **nie może publikować w tematach `telemetria` ani `status`**. Nie może więc podrobić pomiaru czujnika, co chroni integralność danych procesowych. Nie ma też dostępu do innych hal.
- **`{deny, all}` oraz `no_match = deny` — domyślna odmowa.** Wszystko, co nie zostało jawnie dozwolone, jest zabronione. Obejmuje to subskrypcję `#` (podsłuch całego brokera), tematy systemowe `$SYS/#` oraz publikację w nieprzewidzianych tematach. Wyłączenie cache autoryzacji sprawia, że zmiana reguł działa natychmiast po przeładowaniu, bez przechowywanych w pamięci starych decyzji.

### 3.4. Uruchomienie brokera na porcie bezpiecznym (8883) i test komunikacji

Konfiguracja listenera TLS w `emqx/emqx.conf`:

```hocon
listeners.ssl.default {
  enable = true
  bind = "0.0.0.0:8883"
  ssl_options {
    cacertfile = "/opt/emqx/etc/certs/iot/ca.crt"
    certfile   = "/opt/emqx/etc/certs/iot/server.crt"
    keyfile    = "/opt/emqx/etc/certs/iot/server.key"
    versions = ["tlsv1.3", "tlsv1.2"]   # tylko nowoczesne wersje protokołu
    verify = verify_none                # klient uwierzytelnia się loginem i hasłem wewnątrz tunelu TLS
    fail_if_no_peer_cert = false
  }
}
```

Listener jawny na porcie 1883 pozostawiono celowo, aby porównać ruch nieszyfrowany i szyfrowany. Nieużywane listenery WebSocket (8083/8084) wyłączono. Rysunek 7 pokazuje uruchomienie środowiska: broker w stanie `healthy`, listener `tcp:default` na `0.0.0.0:1883` i listener `ssl:default` na `0.0.0.0:8883` (`running: true`), a listenery `ws`/`wss` wyłączone.

![Rys. 7. Uruchomienie brokera i listenery](screeny/Screenshot_20261123_190620.png)

*Rys. 7. `docker compose up`, `docker compose ps` i `emqx ctl listeners` — broker nasłuchuje na portach 1883 i 8883.*

Komunikację przez TLS przetestowano symulatorem: tryb *Szyfrowane TLS*, port 8883, TLS 1.2, weryfikacja certyfikatu brokera względem `ca.crt` i nazwy hosta `emqx`. Klient nawiązał połączenie, a broker potwierdzał publikacje pomiarów (PUBACK). Ruch tej sesji przedstawia rys. 9.

### 3.5. Analiza ruchu w programie Wireshark

Ruch przechwycono kontenerem `sniffer` i obejrzano na żywo w Wiresharku: `./scripts/wireshark-live.sh plain` dla portu 1883 i `./scripts/wireshark-live.sh tls` dla portu 8883. Adres `172.18.0.3` to symulator czujnika, a `172.18.0.2` to broker EMQX (sieć Dockera `iot-net`).

#### Dowód nr 1 — brak zabezpieczeń (port 1883)

![Rys. 8. Ruch MQTT bez szyfrowania na porcie 1883](screeny/Screenshot_20261123_191734.png)

*Rys. 8. Przechwycony ruch MQTT na porcie 1883 — temat i treść wiadomości widoczne jawnym tekstem.*

Analiza:

- Wireshark rozpoznaje protokół jako **MQTT** i w kolumnie *Info* wyświetla typy pakietów: *Publish Message*, *Publish Ack*, *Ping Request/Response*, a także **nazwę tematu**: `[zaklad/hala1/cisnienie/telemetria]`.
- W zaznaczonej ramce nr 7 (172.18.0.3 → 172.18.0.2, port docelowy 1883, 194 bajty danych TCP) panel bajtów pokazuje jawnie temat oraz całą treść pomiaru:
  `{"sensor_id": "PT-101", "seq": 2, "ts": "2026-11-23T18:16:58.291Z", "pressure": 6.273, "unit": "bar", "setpoint": 6.0, "status": "OK"}`.
- W tej samej postaci przesyłany jest pakiet `CONNECT` z **loginem i hasłem** urządzenia. Każdy, kto ma dostęp do sieci (podsłuch, przełącznik z mirrorem portu, przejęty router), może więc odczytać dane procesowe, przechwycić poświadczenia czujnika i wykorzystać je do podszycia się pod urządzenie. Może też modyfikować wiadomości w locie (atak *man-in-the-middle*).

#### Dowód nr 2 — po zabezpieczeniu (port 8883, TLS)

![Rys. 9. Uścisk dłoni TLS i zaszyfrowany ruch na porcie 8883](screeny/Screenshot_20261123_195042.png)

*Rys. 9. Ruch na porcie 8883: zamknięcie poprzedniej sesji, uścisk dłoni TCP i TLS 1.2 nowej sesji, a następnie wyłącznie rekordy „Application Data”; na dole rozwinięty rekord z polem „Encrypted Application Data”.*

Zrzut obejmuje ponowne połączenie symulatora (172.18.0.3) z brokerem (172.18.0.2:8883) w trybie TLS 1.2 z weryfikacją certyfikatu:

| Ramki | Zdarzenie |
|---|---|
| 1–10 | koniec poprzedniej sesji: ostatnie rekordy danych, zaszyfrowane powiadomienie TLS *Encrypted Alert* (`close_notify`) i zamknięcie połączenia TCP (FIN, RST) |
| 11–13 | uścisk dłoni TCP nowego połączenia (SYN, SYN-ACK, ACK) na port 8883 |
| 14–19 | **uścisk dłoni TLS 1.2** (opis poniżej) |
| 20–25 | pierwsze zaszyfrowane rekordy — kolejno CONNECT (z loginem i hasłem), CONNACK, PUBLISH statusu `online`, PUBACK, SUBSCRIBE tematu komend, SUBACK |
| 27–28 | publikacja pomiaru ciśnienia (298 B) i jej potwierdzenie PUBACK (101 B) |
| 30–31 | keep-alive: PINGREQ i PINGRESP (97 B) |

Przebieg uścisku dłoni TLS:

1. **Client Hello** (ramka 14) — klient proponuje wersję protokołu, listę zestawów szyfrów i przesyła nazwę serwera (SNI = `emqx`).
2. **Server Hello, Certificate, Server Key Exchange, Server Hello Done** (ramka 16, 3028 B — większość stanowi certyfikat) — serwer wybiera zestaw szyfrów **TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384** (0xC030) i przedstawia certyfikat wystawiony przez *Studia IoT Lab Root CA*. Przesyła też parametry wymiany klucza ECDHE podpisane swoim kluczem prywatnym. Klient weryfikuje certyfikat względem `ca.crt` oraz zgodność nazwy `emqx` z polem SAN.
3. **Client Key Exchange, Change Cipher Spec, Encrypted Handshake Message** (ramka 18) — klient przesyła swoją część wymiany ECDHE. Obie strony wyliczają wspólny klucz sesji, a pierwsza zaszyfrowana wiadomość (*Finished*) potwierdza poprawność uścisku dłoni.
4. **Change Cipher Spec, Encrypted Handshake Message** (ramka 19) — serwer potwierdza przejście na szyfrowanie.
5. **Application Data** (od ramki 20) — od tego momentu cała komunikacja MQTT jest szyfrowana algorytmem AES-256-GCM.

Analiza zaszyfrowanych danych:

- Wszystkie pakiety z danymi MQTT mają typ **Application Data**. Rozwinięty rekord ramki 31 (broker → symulator) zawiera pola *Content Type: Application Data (23)*, *Version: TLS 1.2 (0x0303)*, *Length: 26* oraz **Encrypted Application Data** z nieczytelnymi bajtami. Nigdzie nie widać tematu, treści pomiaru, loginu ani hasła — także w rekordzie z pakietem CONNECT (ramka 20).
- Wireshark opisuje zawartość jako *[Application Data Protocol: MQ Telemetry Transport Protocol]* jedynie na podstawie numeru portu (8883 to standardowy port MQTT over TLS). Nie potrafi jej jednak zdekodować, bo nie zna kluczy sesji.
- Rozmiar rekordu wynika z budowy szyfrowania AES-GCM w TLS 1.2: 26 B = 8 B jawnej części wektora inicjującego (*explicit nonce*) + 2 B zaszyfrowanej wiadomości + 16 B znacznika uwierzytelniającego (*tag*). 2-bajtowa wiadomość MQTT to właśnie PINGRESP.
- Widoczne pozostają jedynie metadane: adresy IP, porty, czas i rozmiary pakietów. Na ich podstawie (oraz kolejności zdarzeń) można domyślać się typu wiadomości, co pokazuje tabela powyżej. TLS chroni więc poufność i integralność treści, ale nie ukrywa wzorca ruchu (analiza ruchu nadal jest możliwa).

Wymiana kluczy ECDHE zapewnia **utajnienie przekazywania** (*forward secrecy*): nawet późniejszy wyciek klucza prywatnego serwera nie pozwala odszyfrować wcześniej nagranych sesji.

### 3.6. Dowód ACL — odrzucenie wiadomości spoza uprawnień

Test przeprowadzono w panelu symulatora, zalogowanym jako `czujnik_cisnienia`. W sekcji *Test uprawnień (ACL)* wysłano wiadomość `{"cmd":"otworz_zawor","value":100}` z QoS 1 na temat `zaklad/hala1/cisnienie/komendy`. To próba wydania polecenia sterującego przez czujnik, który zgodnie z `acl.conf` może komendy jedynie odczytywać. Logi brokera śledzono poleceniem:

```bash
docker compose logs -f emqx | grep --line-buffered -E 'denied|not_authorized|authentication_failure'
```

![Rys. 10. Logi brokera — odrzucenie publikacji](screeny/Screenshot_20261123_192046.png)

*Rys. 10. Logi EMQX: odrzucone uwierzytelnienie oraz odmowa publikacji (odpowiednik „Denied PUBLISH”).*

Analiza wpisów (czas w logach EMQX podawany jest w UTC):

| Czas (UTC) | Wpis | Znaczenie |
|---|---|---|
| 18:13:15.73 | `[warning] tag: AUTHN, msg: authentication_failure, username: czujnik_cisnienia, reason: bad_username_or_password` | odrzucenie logowania z błędnym hasłem (test z rys. 4) |
| 18:20:43.45 | `[info] tag: AUTHZ, msg: authorization_permission_denied, username: czujnik_cisnienia, topic: zaklad/hala1/cisnienie/komendy, source: file, action: PUBLISH(Q1,R0)` | reguły z pliku ACL (`source: file`) zabroniły publikacji (QoS 1, bez retain) |
| 18:20:43.45 | `[warning] tag: AUTHZ, msg: cannot_publish_to_topic_due_to_not_authorized, ..., reason: not_authorized` | broker porzucił wiadomość — nie dotarła do żadnego subskrybenta |

Treść zadania odwołuje się do komunikatu **„Denied PUBLISH”**, który pochodzi z brokera Mosquitto. W EMQX ta sama sytuacja jest logowana jako `authorization_permission_denied ... action: PUBLISH` wraz z `cannot_publish_to_topic_due_to_not_authorized`. Dzięki protokołowi MQTT 5 klient również dowiaduje się o odmowie: broker odpowiada na publikację QoS 1 pakietem **PUBACK z kodem 0x87 (Not authorized)**, co symulator wyświetla jako błąd w dzienniku zdarzeń.

Analogicznie zweryfikowano pozostałe reguły:

- subskrypcja `#` przez czujnik → odmowa (`SUBACK 0x87`, `authorization_permission_denied ... action: SUBSCRIBE`),
- próba publikacji fałszywego pomiaru przez `scada_panel` na temat `telemetria` (`./scripts/scada.sh deny`) → `PUBACK RC:135` (0x87),
- dozwolone operacje (publikacja telemetrii przez czujnik, odczyt telemetrii i wysłanie komendy `set_interval` przez SCADA) → wykonane poprawnie.

## 4. Podsumowanie i wnioski

| Aspekt | Port 1883 (bez TLS) | Port 8883 (TLS) |
|---|---|---|
| Temat i treść wiadomości | widoczne jawnym tekstem | zaszyfrowane (Application Data) |
| Login i hasło w CONNECT | widoczne jawnym tekstem | zaszyfrowane |
| Uwierzytelnienie serwera | brak — klient nie wie, z kim rozmawia | certyfikat podpisany przez zaufane CA + weryfikacja nazwy hosta |
| Integralność danych | brak — możliwa modyfikacja w locie | AEAD (AES-GCM) — modyfikacja wykrywana |
| Widoczne metadane | wszystko | IP, porty, czasy, rozmiary pakietów |

1. **Samo uwierzytelnianie hasłem bez TLS nie zabezpiecza systemu.** Hasło jest przesyłane jawnym tekstem w pakiecie CONNECT, więc podsłuch jednej sesji wystarcza do przejęcia tożsamości urządzenia. Szyfrowanie TLS jest warunkiem koniecznym, aby uwierzytelnianie miało sens.
2. **TLS zapewnia poufność, integralność i uwierzytelnienie brokera.** Klient weryfikuje certyfikat względem własnego CA i nazwy hosta, co uniemożliwia podstawienie fałszywego brokera. Nie ukrywa natomiast metadanych ruchu.
3. **ACL ogranicza skutki przejęcia urządzenia.** Nawet z poprawnym hasłem czujnik może jedynie publikować własne pomiary. Próba wysłania komendy sterującej jest odrzucana i logowana, co umożliwia wykrycie incydentu. Zasada najmniejszych uprawnień i domyślna odmowa (`{deny, all}`, `no_match = deny`) sprawiają, że każde nowe urządzenie lub temat wymaga świadomego nadania uprawnień.
4. **Zalecenia dla wdrożenia produkcyjnego:**
   - wyłączenie listenera 1883 (lub ograniczenie go do sieci lokalnej hosta),
   - wzajemne uwierzytelnianie TLS (mTLS, certyfikaty klientów, `verify = verify_peer`) zamiast lub obok haseł,
   - przechowywanie sekretów poza repozytorium (tu: plik `.env`) i ich okresowa rotacja,
   - przy wielu urządzeniach — reguły ACL z placeholderami `${username}` / `${clientid}` zamiast osobnych reguł dla każdego urządzenia,
   - zabezpieczenie panelu administracyjnego EMQX (HTTPS, silne hasło, dostęp tylko z sieci administracyjnej).

## 4a. Aktualizacja 28.11.2026 — konfiguracja docelowa wspólna z etapem 4

Rozdziały 1–4 opisują pomiar z 23.11.2026 (TLS jednostronny, logowanie hasłem, otwarty port 1883). Po uzgodnieniu w zespole (issue #29) etapy 3 i 4 korzystają z jednego brokera, a laboratorium wdraża zalecenia z punktu 4 wniosków:

| Element | 23.11.2026 | Konfiguracja docelowa (od 28.11.2026) |
|---|---|---|
| Broker | EMQX 5.8.6 | EMQX 5.8.6 (bez zmian) |
| Port 1883 | otwarty | **wyłączony**; włączany tylko na czas dowodu „przed” (`MQTT_PLAIN_ENABLE=true`) |
| Uwierzytelnienie na 8883 | login i hasło, `verify = verify_none` | **mTLS**: `verify = verify_peer`, `fail_if_no_peer_cert = true`; certyfikat zastępuje hasło (`enable_authn = false`) |
| Tożsamość klienta | login z pakietu CONNECT | **CN certyfikatu** (`mqtt.peer_cert_as_username = cn`); login z CONNECT jest ignorowany |
| PKI | jedno CA, tylko certyfikat serwera | **Root CA (offline) → Issuing CA** → certyfikaty brokera i każdego klienta (`extendedKeyUsage = clientAuth`) |
| Urządzenie | czujnik ciśnienia PT-101 (`czujnik_cisnienia`), 1 parametr [bar] | brama GW-HVK sali operacyjnej OR1 (`gw-hvk-01`), 4 parametry: Δp sala–korytarz [Pa], temperatura [°C], wilgotność [%], przepływ nawiewu [m³/h] |
| SCADA | `scada_panel` | Node-RED `nodered-01` (OT-02) |
| Tematy | `zaklad/hala1/cisnienie/{telemetria,status,komendy}` | drzewo z docs/02 § 5: `smartmed/hvk/or1/gw-hvk-01/{tele/<metryka>, evt/alarm, state, cmd/{mode,config}, ack/<polecenie>}` |
| ACL | `czujnik_cisnienia`, `scada_panel` | wg macierzy docs/02 § 6: brama pisze tylko we własnej gałęzi i czyta swoje `cmd`; `nodered-01` czyta `smartmed/#` i pisze tylko `cmd`; tożsamości testu HVK-01 z etapu 4 (`monitor-01`, `test-injector-01`) |
| Polecenia | `set_interval`, `set_setpoint` bez kontroli treści | `cmd/mode` wymaga dwóch zatwierdzających i rosnącego `seq` (ADR-06), wynik na `ack/mode` |

Wyniki sprawdzenia nowej konfiguracji (28.11.2026, Docker Desktop):

| Test | Wynik |
|---|---|
| `emqx ctl listeners` | `ssl:default` (8883) `running: true`, `tcp:default` (1883) `running: false` |
| Klient bez certyfikatu (`scripts/scada.sh nocert`) | TLS 1.3: alert `certificate_required`, w logu brokera `generated SERVER ALERT: Fatal - Certificate required`; TLS 1.2 (panel): `SSLV3_ALERT_HANDSHAKE_FAILURE` |
| Certyfikat bramy, w CONNECT login SCADA | broker przypisał `username` z CN certyfikatu; publikacja polecenia odrzucona (`PUBACK 0x87`, `authorization_permission_denied`) – nie da się podszyć loginem |
| `nodered-01` publikuje fałszywy pomiar Δp (`scripts/scada.sh deny`) | `PUBACK RC:135` (Not authorized) |
| `gw-hvk-01` publikuje polecenie `cmd/mode` albo „pomiar” ciśnienia O₂ `smartmed/gaz/...` (panel, sekcja 3) | `PUBACK 0x87` – brama nie wydaje poleceń i nie pisze poza własną gałęzią |
| `nodered-01` zmienia tryb sali z 2 zatwierdzeniami / z 1 zatwierdzeniem (`scada.sh mode` / `mode1`) | `ack/mode` `accepted` (Δp przechodzi na −15 Pa) / `rejected`, `dual_approval_required` |
| Zakłócenie „otwarte drzwi” w panelu | Δp spada do ~1 Pa, brama publikuje `evt/alarm` `ALARM_LOW`, po zamknięciu – `OK` |
| 1883 przy `MQTT_PLAIN_ENABLE=true` | poprawne hasło – CONNACK 0; błędne hasło – CONNACK 134 (Bad user name or password) |
| Test HVK-01 z etapu 4 (`scripts/hvk01-post.sh`) | `monitor-01` odebrał seq 1, 2, 4; atak `test-injector-01` (seq 3) odrzucony przez ACL; klient bez certyfikatu odrzucony w uścisku dłoni – szczegóły w [`test-HVK01/post-mtls-acl-emqx/`](../test-HVK01/post-mtls-acl-emqx/README.md) |

Do uzupełnienia: zrzuty ekranu Wiresharka dla mTLS (TLS 1.2: *Certificate Request* od brokera oraz *Certificate* i *Certificate Verify* od klienta) i z logu odmowy połączenia bez certyfikatu – procedura w `INSTRUKCJA.md`, sekcje 3, 7 i 8. Rysunki 1–9 pokazują konfigurację z 23.11.2026.

## 5. Pliki projektu

| Plik | Zawartość |
|---|---|
| `docker-compose.yml` | definicja środowiska: broker, symulator, sniffer, klient CLI |
| `emqx/emqx.conf` | konfiguracja brokera: listenery, TLS, uwierzytelnianie, autoryzacja |
| `emqx/acl.conf` | reguły uprawnień (ACL) |
| `emqx/init-users.sh` | tworzenie kont hasłowych (port 1883) z haseł w `.env` przy starcie brokera |
| `.env.example` | wzór pliku z hasłami (właściwy `.env` nie jest wersjonowany) |
| `scripts/generate-certs.sh` | PKI: Root CA, Issuing CA, certyfikat serwera i certyfikaty klientów |
| `scripts/wireshark-live.sh`, `scripts/capture-to-file.sh` | przechwytywanie ruchu MQTT |
| `scripts/scada.sh` | klient SCADA `nodered-01` przez mTLS (subskrypcja, zmiana trybu sali, konfiguracja, test odmowy ACL i braku certyfikatu) |
| `scripts/hvk01-post.sh` | powtórzenie testu HVK-01 z etapu 4 (wariant „po”) na brokerze EMQX |
| `simulator/` | symulator bramy GW-HVK sali operacyjnej OR1 (4 parametry) z panelem WWW |
| `INSTRUKCJA.md` | instrukcja uruchomienia i wykonania ćwiczenia |
| `screeny/` | zrzuty ekranu wykorzystane w sprawozdaniu |

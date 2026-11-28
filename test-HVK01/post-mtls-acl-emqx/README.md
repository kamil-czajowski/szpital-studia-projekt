# HVK-01, wariant „po” – powtórzenie na EMQX (issue #29)

Powtórzenie testu z [`../post-mtls-acl/`](../post-mtls-acl/) (Mosquitto 2.1.2, 22.11.2026) na wspólnym brokerze projektu: **EMQX 5.8.6** z laboratorium [`Broker mqtt i symulator telemetrii/`](../../Broker%20mqtt%20i%20symulator%20telemetrii/). Te same tożsamości, temat i kolejność publikacji; dodatkowo próba połączenia **bez certyfikatu klienta**, której nie było w wersji na Mosquitto.

Wykonanie: 28.11.2026 r., Docker Desktop (macOS), skrypt [`Broker mqtt i symulator telemetrii/scripts/hvk01-post.sh`](../../Broker%20mqtt%20i%20symulator%20telemetrii/scripts/hvk01-post.sh). Klienci `mosquitto_pub`/`mosquitto_sub` w kontenerze `mqtt-cli`, ruch przechwycony przez kontener `sniffer` w przestrzeni sieciowej brokera.

## Konfiguracja brokera

| Element | Ustawienie |
|---|---|
| Port | tylko `8883` (TLS 1.2/1.3); `1883` wyłączony (`listeners.tcp.default.enable = false`) |
| Uwierzytelnienie | mTLS: `verify = verify_peer`, `fail_if_no_peer_cert = true`, `enable_authn = false` (certyfikat zamiast hasła) |
| Tożsamość | `mqtt.peer_cert_as_username = cn` – login = CN certyfikatu, login z CONNECT jest ignorowany |
| PKI | Root CA (offline, klucz niemontowany) → Issuing CA → certyfikaty brokera i klientów |
| ACL | [`emqx/acl.conf`](../../Broker%20mqtt%20i%20symulator%20telemetrii/emqx/acl.conf): `gw-hvk-01` publikuje we własnej gałęzi `smartmed/hvk/+/gw-hvk-01/{tele,evt,ack}/#` i `state` (docs/02 § 6), `monitor-01` subskrybuje `smartmed/hvk/or3/+/tele/#`, reszta `deny` (`no_match = deny`) |

## Przebieg

| Czas UTC | Klient | Wartość | seq | Wynik |
|---|---|---|---|---|
| 14:17:16.613 | gw-hvk-01 | +15 Pa | 1 | broker przyjął; monitor odebrał |
| 14:17:18.956 | gw-hvk-01 | +2 Pa | 2 | broker przyjął; monitor odebrał |
| 14:17:21.314 | test-injector-01 | +15 Pa | 3 | TLS i CONNACK 0 (ważny certyfikat), `PUBACK RC:135 Not authorized`, w logu `authorization_permission_denied`; monitor **nie** odebrał |
| 14:17:23.659 | bez certyfikatu (login `gw-hvk-01`) | – | – | broker przerwał uścisk dłoni TLS 1.3: alert `certificate_required`; brak CONNECT/CONNACK |
| 14:17:25.945 | gw-hvk-01 | +15 Pa | 4 | broker przyjął; monitor odebrał |

Jak w wersji na Mosquitto, `kod_pub=0` przy `seq=3` oznacza tylko zakończenie procesu `mosquitto_pub`. Rozstrzygają `PUBACK RC:135` w `pub-seq3.log`, wpis `authorization_permission_denied` w `broker-post.log` i brak `seq=3` w `odbiornik-post.log`.

## Pliki

| Plik | Zawartość |
|---|---|
| `przebieg-post.log` | czas, klient, kod wyjścia i treść każdej publikacji |
| `odbiornik-post.log` | wszystko, co odebrał `monitor-01` (seq 1, 2, 4) |
| `broker-post.log` | log EMQX z czasu testu: odmowa ACL i alert TLS `certificate_required` |
| `pub-seq1…4.log`, `pub-nocert.log` | wyjście `mosquitto_pub -d` (CONNACK, PUBACK z kodem przyczyny, błąd TLS) |
| `test-post.pcap` | 110 pakietów na `tcp port 8883`: Client Hello (SNI=emqx), Server Hello, TLSv1.3 `Application Data` – treści MQTT nie widać |

## Granice wniosku

- Zrzutów ekranu z Wiresharka (odpowiedników rys. 10–13 ze sprawozdania etapu 4) jeszcze nie ma – `test-post.pcap` można otworzyć w Wiresharku z filtrem `tcp.port == 8883`.
- Adresy `172.18.0.x` to sieć Dockera, a nie VLAN-y z docs/06.
- Nadal nie testowano skopiowanego klucza `gw-hvk-01` (to wymaga CRL, ADR-03) ani reakcji Node-RED i wentylacji.

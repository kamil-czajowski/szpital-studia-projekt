# IoT — Etap 3: bezpieczeństwo komunikacji MQTT

Broker **EMQX 5.8** (mTLS z certyfikatem klienta, CN = login, ACL) oraz **symulator bramy GW-HVK sali operacyjnej OR1** (4 parametry: Δp, temperatura, wilgotność, przepływ nawiewu; tematy `smartmed/hvk/or1/gw-hvk-01/...`) z panelem WWW, uruchamiane przez Docker Compose. Symulator odgrywa też dwa urządzenia spoza sali, każde z własnym certyfikatem: czujnik ciśnienia tlenu (`esp-gaz-p-03`) i kontrolę dostępu z drzwiami serwerowni (`kd-srv-01`). Odczyty zapisuje **historian OT-03** (Telegraf → **InfluxDB 2**), a prezentuje je **Grafana** z gotowym dashboardem sali.

## Szybki start

```bash
cp .env.example .env && nano .env    # 0. ustaw hasła (w repo nie ma żadnych haseł)
./scripts/generate-certs.sh          # 1. Root CA -> Issuing CA -> certyfikaty brokera i klientów -> ./certs
docker compose up -d --build         # 2. broker + symulator + Strażnik AI + historian (InfluxDB, Telegraf, Grafana) + sniffer
open http://localhost:8000           # 3. panel symulatora (macOS: open, Linux: xdg-open)
./scripts/wireshark-live.sh tls      # 4. podgląd ruchu w Wiresharku (plain | tls | all)
```

- Panel symulatora: <http://localhost:8000>
- Panel Strażnika AI (etap 5, [`edge-ai/`](../edge-ai/README.md)): <http://localhost:8001>
- EMQX Dashboard: <http://localhost:18083> (`admin` / hasło `EMQX_DASHBOARD_PASSWORD` z `.env`)
- Grafana – dashboard „Smart-Med — sala operacyjna”: <http://localhost:3000> (`admin` / `GRAFANA_ADMIN_PASSWORD`)
- InfluxDB (historian): <https://localhost:8086> (`admin` / `INFLUXDB_ADMIN_PASSWORD`; certyfikat z PKI laboratorium)
- MQTT: `8883` (mTLS – wymagany certyfikat klienta). `1883` (jawnie) jest **domyślnie wyłączony**; włącza się go tylko do dowodu „przed”: `MQTT_PLAIN_ENABLE=true docker compose up -d`
- Test HVK-01 z etapu 4 na tym brokerze: `./scripts/hvk01-post.sh` (wyniki w `../test-HVK01/post-mtls-acl-emqx/`)

Konfiguracja jest wspólna dla etapów 3 i 4 (issue #29): EMQX, mTLS z CN certyfikatu jako loginem, 1883 zamknięty, PKI Root CA + Issuing CA.

Pełna instrukcja wykonania zadań i zbierania dowodów do sprawozdania: **[INSTRUKCJA.md](INSTRUKCJA.md)**.

Sprawozdanie z realizacji etapu: **[sprawozdanie-pkt3.md](sprawozdanie-pkt3.md)**.

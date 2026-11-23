# IoT — Etap 3: bezpieczeństwo komunikacji MQTT

Broker **EMQX 5.8** (TLS, uwierzytelnianie, ACL) oraz **symulator czujnika ciśnienia** z panelem WWW, uruchamiane przez Docker Compose.

## Szybki start

```bash
cp .env.example .env && nano .env    # 0. ustaw hasła (w repo nie ma żadnych haseł)
./scripts/generate-certs.sh          # 1. CA + certyfikat serwera -> ./certs
docker compose up -d --build         # 2. broker + symulator + sniffer
# 3. w przeglądarce: http://localhost:8000 - panel symulatora (wybór: bez szyfrowania / TLS)
./scripts/wireshark-live.sh plain    # 4. podgląd ruchu w Wiresharku (plain | tls | all)
```

- Panel symulatora: <http://localhost:8000>
- EMQX Dashboard: <http://localhost:18083> (`admin` / hasło `EMQX_DASHBOARD_PASSWORD` z `.env`)
- MQTT: `1883` (jawnie), `8883` (TLS)

Pełna instrukcja wykonania zadań i zbierania dowodów do sprawozdania: **[INSTRUKCJA.md](INSTRUKCJA.md)**.

Sprawozdanie z realizacji etapu: **[sprawozdania/etap-3-bezpieczenstwo-komunikacji.md](../sprawozdania/etap-3-bezpieczenstwo-komunikacji.md)**.

#!/usr/bin/env bash
# Klient "scada_panel" (mosquitto_sub/pub w kontenerze) - łączy się z brokerem przez mTLS (8883).
# Tożsamością jest certyfikat certs/clients/scada_panel.crt (CN = scada_panel); hasło nie jest potrzebne.
#
#   ./scripts/scada.sh sub                    # podgląd telemetrii i statusu czujników
#   ./scripts/scada.sh cmd '{"cmd":"set_interval","value":1}'   # komenda do czujnika
#   ./scripts/scada.sh deny                   # próba podszycia się pod czujnik -> ODMOWA (ACL)
#   ./scripts/scada.sh nocert                 # połączenie bez certyfikatu klienta -> ODMOWA (mTLS)
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f certs/clients/scada_panel.crt ]] || { echo "Brak certyfikatu - uruchom ./scripts/generate-certs.sh" >&2; exit 1; }
TLS=(-h emqx -p 8883 --cafile /certs/ca.crt -V mqttv5)
COMMON=("${TLS[@]}" --cert /certs/clients/scada_panel.crt --key /certs/clients/scada_panel.key)
RUN=(docker compose run --rm -T mqtt-cli)
DEFAULT_CMD='{"cmd":"set_interval","value":1}'

case "${1:-sub}" in
  sub)
    "${RUN[@]}" mosquitto_sub "${COMMON[@]}" -i scada-sub -v \
      -t 'zaklad/hala1/+/telemetria' -t 'zaklad/hala1/+/status' ;;
  cmd)
    "${RUN[@]}" mosquitto_pub "${COMMON[@]}" -i scada-cmd -q 1 \
      -t zaklad/hala1/cisnienie/komendy -m "${2:-$DEFAULT_CMD}" ;;
  deny)
    echo "scada_panel próbuje opublikować fałszywy pomiar na temat telemetrii czujnika..."
    "${RUN[@]}" mosquitto_pub "${COMMON[@]}" -i scada-fake -q 1 -d \
      -t zaklad/hala1/cisnienie/telemetria -m '{"sensor_id":"PT-101","pressure":0.0,"status":"OK"}' ;;
  nocert)
    echo "Klient z poprawnym CA brokera, ale BEZ certyfikatu klienta (podaje login scada_panel)..."
    "${RUN[@]}" mosquitto_pub "${TLS[@]}" -u scada_panel -i scada-nocert -q 1 -d \
      -t zaklad/hala1/cisnienie/komendy -m "$DEFAULT_CMD" \
      && echo "UWAGA: broker przyjął połączenie bez certyfikatu!" \
      || echo "=> Oczekiwany wynik: broker przerwał uścisk dłoni TLS (brak certyfikatu klienta)." ;;
  *) echo "Użycie: $0 [sub|cmd '<json>'|deny|nocert]"; exit 1 ;;
esac

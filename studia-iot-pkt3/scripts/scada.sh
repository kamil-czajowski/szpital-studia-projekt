#!/usr/bin/env bash
# Klient "scada_panel" (mosquitto_sub/pub w kontenerze) - łączy się z brokerem przez TLS (8883).
#
#   ./scripts/scada.sh sub                    # podgląd telemetrii i statusu czujników
#   ./scripts/scada.sh cmd '{"cmd":"set_interval","value":1}'   # komenda do czujnika
#   ./scripts/scada.sh deny                   # próba podszycia się pod czujnik -> ODMOWA
set -euo pipefail
cd "$(dirname "$0")/.."
# hasło scada_panel z pliku .env (lub ze zmiennej środowiskowej SCADA_PASSWORD)
if [[ -z "${SCADA_PASSWORD:-}" && -f .env ]]; then
  SCADA_PASSWORD="$(grep -E '^SCADA_PASSWORD=' .env | tail -1 | cut -d= -f2-)"
fi
PASS="${SCADA_PASSWORD:?Ustaw SCADA_PASSWORD w pliku .env}"
COMMON=(-h emqx -p 8883 --cafile /certs/ca.crt -u scada_panel -P "$PASS" -V mqttv5)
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
  *) echo "Użycie: $0 [sub|cmd '<json>'|deny]"; exit 1 ;;
esac

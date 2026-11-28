#!/usr/bin/env bash
# Klient SCADA "nodered-01" (mosquitto_sub/pub w kontenerze) - łączy się z brokerem przez mTLS (8883).
# Tożsamością jest certyfikat certs/clients/nodered-01.crt (CN = nodered-01); hasło nie jest potrzebne.
#
#   ./scripts/scada.sh sub                 # podgląd telemetrii, alarmów, stanu i potwierdzeń sali OR1
#   ./scripts/scada.sh mode [tryb]         # zmiana trybu sali z podwójnym zatwierdzeniem (operation|standby|septic_negative)
#   ./scripts/scada.sh mode1 [tryb]        # to samo z jednym zatwierdzeniem -> brama odrzuca (ack: rejected)
#   ./scripts/scada.sh config '<json>'     # polecenie konfiguracji, domyślnie {"cmd":"set_interval","value":1}
#   ./scripts/scada.sh deny                # SCADA próbuje podrobić pomiar Δp bramy -> ODMOWA (ACL)
#   ./scripts/scada.sh nocert              # połączenie bez certyfikatu klienta -> ODMOWA (mTLS)
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f certs/clients/nodered-01.crt ]] || { echo "Brak certyfikatu nodered-01 - uruchom ./scripts/generate-certs.sh" >&2; exit 1; }
BASE=smartmed/hvk/or1/gw-hvk-01
TLS=(-h emqx -p 8883 --cafile /certs/ca.crt -V mqttv5)
COMMON=("${TLS[@]}" --cert /certs/clients/nodered-01.crt --key /certs/clients/nodered-01.key)
RUN=(docker compose run --rm -T mqtt-cli)
TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
SEQ="$(date +%s)"   # rosnący numer polecenia (brama odrzuca powtórzenia)
DEFAULT_CFG="{\"cmd\":\"set_interval\",\"value\":1,\"req\":\"CFG-$SEQ\"}"

mode_cmd() {  # tryb lista_zatwierdzających
  echo "{\"ts\":\"$TS\",\"mode\":\"$1\",\"req\":\"CHG-$SEQ\",\"approved_by\":[$2],\"seq\":$SEQ}"
}

case "${1:-sub}" in
  sub)
    "${RUN[@]}" mosquitto_sub "${COMMON[@]}" -i nodered-01-sub -v \
      -t "smartmed/hvk/or1/+/tele/#" -t "smartmed/hvk/or1/+/evt/#" \
      -t "smartmed/hvk/or1/+/state" -t "smartmed/hvk/or1/+/ack/#" ;;
  mode)
    "${RUN[@]}" mosquitto_pub "${COMMON[@]}" -i nodered-01-cmd -q 1 -d \
      -t "$BASE/cmd/mode" -m "$(mode_cmd "${2:-septic_negative}" '"op.kowalski","kier.nowak"')" ;;
  mode1)
    echo "Polecenie zmiany trybu tylko z jednym zatwierdzeniem (ADR-06 wymaga dwóch osób)..."
    "${RUN[@]}" mosquitto_pub "${COMMON[@]}" -i nodered-01-cmd -q 1 -d \
      -t "$BASE/cmd/mode" -m "$(mode_cmd "${2:-septic_negative}" '"op.kowalski"')" ;;
  config)
    "${RUN[@]}" mosquitto_pub "${COMMON[@]}" -i nodered-01-cmd -q 1 -d \
      -t "$BASE/cmd/config" -m "${2:-$DEFAULT_CFG}" ;;
  deny)
    echo "nodered-01 próbuje opublikować fałszywy pomiar Δp na temat telemetrii bramy gw-hvk-01..."
    "${RUN[@]}" mosquitto_pub "${COMMON[@]}" -i nodered-01-fake -q 1 -d \
      -t "$BASE/tele/dp_pa" -m "{\"ts\":\"$TS\",\"v\":15.0,\"u\":\"Pa\",\"q\":\"good\",\"seq\":$SEQ}" ;;
  nocert)
    echo "Klient z poprawnym CA brokera, ale BEZ certyfikatu klienta (podaje login nodered-01)..."
    "${RUN[@]}" mosquitto_pub "${TLS[@]}" -u nodered-01 -i nodered-01-nocert -q 1 -d \
      -t "$BASE/cmd/config" -m '{"cmd":"stop"}' \
      && echo "UWAGA: broker przyjął połączenie bez certyfikatu!" \
      || echo "=> Oczekiwany wynik: broker przerwał uścisk dłoni TLS (brak certyfikatu klienta)." ;;
  *) echo "Użycie: $0 [sub|mode [tryb]|mode1 [tryb]|config '<json>'|deny|nocert]"; exit 1 ;;
esac

#!/usr/bin/env bash
# Podgląd ruchu MQTT na żywo w Wiresharku.
#
# Docker Desktop uruchamia kontenery w maszynie wirtualnej, więc ruchu między kontenerami
# nie widać na interfejsach hosta. Dlatego pakiety przechwytuje kontener "sniffer"
# (tcpdump we wspólnej przestrzeni sieciowej z brokerem), a strumień pcap trafia
# rurą (pipe) prosto do Wiresharka na hoście.
#
# Użycie:
#   ./scripts/wireshark-live.sh          # porty 1883 i 8883
#   ./scripts/wireshark-live.sh plain    # tylko 1883 (MQTT bez szyfrowania)
#   ./scripts/wireshark-live.sh tls      # tylko 8883 (MQTT przez TLS)
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-all}" in
  plain) FILTER="tcp port 1883" ;;
  tls)   FILTER="tcp port 8883" ;;
  all)   FILTER="tcp port 1883 or tcp port 8883" ;;
  *) echo "Użycie: $0 [plain|tls|all]"; exit 1 ;;
esac

if ! docker compose ps --status running --services 2>/dev/null | grep -qx sniffer; then
  echo "Kontener 'sniffer' nie działa - uruchom najpierw: docker compose up -d" >&2
  exit 1
fi

# Strumień z tcpdump trafia do nazwanego potoku (FIFO), z którego czyta Wireshark.
FIFO="$(mktemp -u "${TMPDIR:-/tmp}/mqtt-live.XXXXXX")"
mkfifo "$FIFO"
cleanup() {
  rm -f "$FIFO"
  [[ -n "${TCPDUMP_PID:-}" ]] && kill "$TCPDUMP_PID" 2>/dev/null
  # "docker exec" nie przekazuje zamknięcia potoku - zatrzymaj tcpdump w kontenerze jawnie
  docker compose exec -T sniffer pkill -f -- "-w - $FILTER" 2>/dev/null || true
}
trap cleanup EXIT

docker compose exec -T sniffer tcpdump -i eth0 -U -s 0 -w - "$FILTER" 2>/dev/null > "$FIFO" &
TCPDUMP_PID=$!

echo "Przechwytywanie: '$FILTER' (zamknij Wiresharka, aby zakończyć)"
# Wireshark: z PATH (Linux) albo z pakietu aplikacji (macOS); można wskazać ręcznie: WIRESHARK=/ścieżka
WS="${WIRESHARK:-$(command -v wireshark || true)}"
[[ -z "$WS" && -x /Applications/Wireshark.app/Contents/MacOS/Wireshark ]] && WS=/Applications/Wireshark.app/Contents/MacOS/Wireshark
[[ -n "$WS" ]] || { echo "Nie znaleziono Wiresharka (ustaw WIRESHARK=/ścieżka/do/wireshark)" >&2; exit 1; }
WS_CMD="'$WS' -k -i '$FIFO' -o 'gui.window_title:MQTT live ($FILTER)'"
# Linux: Wireshark przechwytuje przez dumpcap, który wymaga grupy "wireshark". Jeśli grupa
# nie jest jeszcze aktywna w tej sesji (nie było ponownego logowania) - użyj newgrp.
# macOS: odczyt z potoku nie wymaga uprawnień do interfejsów.
if [[ "$(uname)" == "Darwin" ]] || id -nG | tr ' ' '\n' | grep -qx wireshark; then
  eval "$WS_CMD"
else
  newgrp wireshark <<< "$WS_CMD"
fi

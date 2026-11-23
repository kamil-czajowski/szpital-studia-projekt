#!/usr/bin/env bash
# Zapis ruchu MQTT do pliku .pcap (alternatywa dla podglądu na żywo).
# Plik ląduje w ./captures i można go otworzyć w Wiresharku: wireshark captures/<plik>.pcap
#
# Użycie: ./scripts/capture-to-file.sh [plain|tls|all]   (Ctrl+C kończy zapis)
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-all}" in
  plain) FILTER="tcp port 1883" ;;
  tls)   FILTER="tcp port 8883" ;;
  all)   FILTER="tcp port 1883 or tcp port 8883" ;;
  *) echo "Użycie: $0 [plain|tls|all]"; exit 1 ;;
esac

FILE="mqtt-${1:-all}-$(date +%Y%m%d-%H%M%S).pcap"
echo "Zapis do captures/$FILE (filtr: $FILTER). Ctrl+C kończy."
docker compose exec sniffer tcpdump -i eth0 -U -s 0 -w "/captures/$FILE" "$FILTER" || true
echo "Gotowe: captures/$FILE  ->  wireshark captures/$FILE"

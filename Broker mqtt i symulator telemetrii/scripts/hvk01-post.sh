#!/usr/bin/env bash
# Powtórzenie wariantu „po” testu HVK-01 z etapu 4 na brokerze EMQX z tego laboratorium
# (te same tożsamości, tematy i kolejność co w test-HVK01/post-mtls-acl/, który był na Mosquitto).
#
#   1. monitor-01        subskrybuje smartmed/hvk/or3/+/tele/#           (odbiornik nadzoru)
#   2. gw-hvk-01         publikuje +15 Pa, seq=1, potem +2 Pa, seq=2   (legalna brama)
#   3. test-injector-01  publikuje +15 Pa, seq=3 na temat bramy        (atak: ważny certyfikat, brak prawa w ACL)
#   4. brak certyfikatu  próba połączenia bez certyfikatu klienta     (mTLS: odrzucenie w uścisku dłoni)
#   5. gw-hvk-01         publikuje +15 Pa, seq=4                       (powrót do normalnej pracy)
#
# Wyniki trafiają do OUT (domyślnie ../test-HVK01/post-mtls-acl-emqx/):
#   przebieg-post.log   - co i kiedy wysłano, kod wyjścia mosquitto_pub
#   odbiornik-post.log  - co odebrał monitor-01
#   broker-post.log     - wpisy EMQX z czasu testu (połączenia, odmowy)
#   test-post.pcap      - ruch na 8883 (kontener sniffer)
#
# Wymaga: docker compose up -d   oraz   ./scripts/generate-certs.sh (certyfikaty gw-hvk-01, monitor-01, test-injector-01)
set -euo pipefail

# Git Bash/MSYS rewrites Linux paths such as /certs/... in Docker CLI arguments.
# Preserve container paths so mosquitto_pub/sub can open mounted TLS files.
export MSYS_NO_PATHCONV=1

cd "$(dirname "$0")/.."
OUT="${OUT:-../test-HVK01/post-mtls-acl-emqx}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
TOPIC=smartmed/hvk/or3/gw-hvk-01/tele/dp_pa
TLS=(-h emqx -p 8883 --cafile /certs/ca.crt -V mqttv5)
RUN=(docker compose run --rm -T mqtt-cli)

for cn in gw-hvk-01 monitor-01 test-injector-01; do
  [[ -f "certs/clients/$cn.crt" ]] || { echo "Brak certs/clients/$cn.crt - uruchom ./scripts/generate-certs.sh" >&2; exit 1; }
done
docker compose ps --status running --services | grep -qx emqx || { echo "Broker nie działa: docker compose up -d" >&2; exit 1; }

cert() { echo --cert "/certs/clients/$1.crt" --key "/certs/clients/$1.key"; }
if date --version >/dev/null 2>&1; then   # GNU date (Linux) zna %N; date z macOS - nie
  now() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
else
  now() { python3 -c 'import datetime as d;print(d.datetime.now(d.timezone.utc).isoformat(timespec="milliseconds")[:-6]+"Z")'; }
fi

: > "$OUT/przebieg-post.log"
START="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

echo "==> Zapis ruchu 8883 do test-post.pcap"
docker compose exec -T sniffer sh -c 'rm -f /captures/hvk01-post.pcap; tcpdump -i eth0 -U -s 0 -w /captures/hvk01-post.pcap "tcp port 8883" >/dev/null 2>&1 & echo $! > /tmp/hvk01.pid'
sleep 1

echo "==> monitor-01 subskrybuje"
# shellcheck disable=SC2046
docker compose run --rm -T --name hvk01-monitor mqtt-cli mosquitto_sub "${TLS[@]}" $(cert monitor-01) \
  -i monitor-01 -q 1 -v -t 'smartmed/hvk/or3/+/tele/#' > "$OUT/odbiornik-post.log" 2>&1 &
MON=$!
sleep 4

pub() {  # cn seq wartość [opis]
  local cn=$1 seq=$2 v=$3 ts rc
  ts="$(now)"
  local payload="{\"ts\":\"$ts\",\"v\":$v,\"u\":\"Pa\",\"q\":\"good\",\"seq\":$seq}"
  # shellcheck disable=SC2046
  "${RUN[@]}" mosquitto_pub "${TLS[@]}" $(cert "$cn") -i "$cn" -q 1 -d -t "$TOPIC" -m "$payload" \
    > "$OUT/pub-seq$seq.log" 2>&1 && rc=0 || rc=$?
  echo "czas_UTC=$ts | klient=$cn | kod_pub=$rc | payload=$payload" | tee -a "$OUT/przebieg-post.log"
  sleep 2
}

pub gw-hvk-01 1 15
pub gw-hvk-01 2 2
pub test-injector-01 3 15

echo "==> Próba bez certyfikatu klienta (login gw-hvk-01)"
ts="$(now)"
"${RUN[@]}" mosquitto_pub "${TLS[@]}" -u gw-hvk-01 -i gw-hvk-01-nocert -q 1 -d -t "$TOPIC" \
  -m "{\"ts\":\"$ts\",\"v\":15,\"u\":\"Pa\",\"q\":\"good\",\"seq\":99}" > "$OUT/pub-nocert.log" 2>&1 && rc=0 || rc=$?
echo "czas_UTC=$ts | klient=(bez certyfikatu, login gw-hvk-01) | kod_pub=$rc" | tee -a "$OUT/przebieg-post.log"
sleep 2

pub gw-hvk-01 4 15
sleep 2

docker rm -f hvk01-monitor >/dev/null 2>&1 || true
wait "$MON" 2>/dev/null || true
docker compose exec -T sniffer sh -c 'kill $(cat /tmp/hvk01.pid) 2>/dev/null; sleep 1' || true
cp captures/hvk01-post.pcap "$OUT/test-post.pcap"
docker compose logs --no-color --no-log-prefix --since "$START" emqx > "$OUT/broker-post.log"
# usuń komunikaty docker compose ("Container ... Creating") z logów klientów
for f in "$OUT"/pub-*.log "$OUT/odbiornik-post.log"; do
  grep -v '^ Container ' "$f" > "$f.tmp" || true
  mv "$f.tmp" "$f"
done

echo
echo "==> Odbiornik (monitor-01):"
cat "$OUT/odbiornik-post.log"
echo
echo "==> Odmowy w logu brokera:"
grep -E "authorization_permission_denied|ssl_error|certificate_required|handshake" "$OUT/broker-post.log" || echo "(brak wpisów)"
echo
echo "Wyniki: $OUT"

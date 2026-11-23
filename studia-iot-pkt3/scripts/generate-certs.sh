#!/usr/bin/env bash
# Generuje własne CA oraz certyfikat serwera (brokera EMQX) do połączeń MQTT/TLS.
#
#   ca.key      - klucz prywatny urzędu certyfikacji (CA)  -> NIGDY nie udostępniamy
#   ca.crt      - certyfikat CA (publiczny)                -> dostają go klienci, by ufać brokerowi
#   server.key  - klucz prywatny serwera (brokera)         -> tylko broker
#   server.csr  - żądanie podpisania certyfikatu (CSR)
#   server.crt  - certyfikat serwera podpisany przez CA    -> broker przedstawia go klientom
#
# Użycie:  ./scripts/generate-certs.sh            (nie nadpisze istniejących plików)
#          FORCE=1 ./scripts/generate-certs.sh    (wygeneruje wszystko od nowa)
#          EXTRA_SAN="IP:192.168.1.50" ./scripts/generate-certs.sh   (dodatkowe nazwy brokera)
set -euo pipefail

CERT_DIR="$(cd "$(dirname "$0")/.." && pwd)/certs"
DAYS_CA=3650
DAYS_SERVER=825
mkdir -p "$CERT_DIR"
cd "$CERT_DIR"

if [[ -f ca.crt && -f server.crt && "${FORCE:-0}" != "1" ]]; then
  echo "Certyfikaty już istnieją w $CERT_DIR (użyj FORCE=1, aby wygenerować ponownie)."
  exit 0
fi

# Nazwy, pod którymi klienci łączą się z brokerem. Klient TLS sprawdza, czy nazwa hosta,
# z którym się łączy, znajduje się w polu subjectAltName certyfikatu serwera.
#   emqx                 - nazwa usługi w sieci docker compose (symulator, CLI)
#   localhost/127.0.0.1  - połączenia z hosta przez opublikowany port
SAN="DNS:emqx,DNS:emqx-broker,DNS:localhost,DNS:host.docker.internal,IP:127.0.0.1"
[[ -n "${EXTRA_SAN:-}" ]] && SAN="$SAN,$EXTRA_SAN"

echo "==> 1/3 Urząd certyfikacji (CA): klucz RSA 4096 + certyfikat samopodpisany"
openssl genrsa -out ca.key 4096
openssl req -x509 -new -sha256 -key ca.key -days "$DAYS_CA" -out ca.crt \
  -subj "/C=PL/O=Studia IoT Lab/CN=Studia IoT Lab Root CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign"

echo "==> 2/3 Klucz prywatny serwera (RSA 2048) + żądanie podpisu (CSR)"
openssl genrsa -out server.key 2048
openssl req -new -sha256 -key server.key -out server.csr \
  -subj "/C=PL/O=Studia IoT Lab/CN=emqx"

echo "==> 3/3 Podpisanie certyfikatu serwera przez CA (SAN: $SAN)"
cat > server.ext <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=$SAN
EXT
openssl x509 -req -sha256 -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days "$DAYS_SERVER" -extfile server.ext -out server.crt
rm -f server.ext

# Broker w kontenerze działa jako użytkownik "emqx" (UID 1000) - musi móc odczytać klucz serwera.
chmod 600 ca.key
chmod 644 ca.crt server.crt server.key

echo
echo "==> Weryfikacja łańcucha:"
openssl verify -CAfile ca.crt server.crt
echo
openssl x509 -in server.crt -noout -subject -issuer -dates -ext subjectAltName
echo
echo "Gotowe. Pliki w: $CERT_DIR"
ls -l "$CERT_DIR"

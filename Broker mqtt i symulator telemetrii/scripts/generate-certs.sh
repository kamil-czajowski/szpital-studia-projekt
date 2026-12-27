#!/usr/bin/env bash
# Dwupoziomowe PKI laboratorium (Root CA offline + Issuing CA) oraz certyfikaty
# serwera (brokera EMQX) i klientów MQTT do mTLS. Zgodne z ADR-03 (docs/07).
#
#   certs/root-ca.key      - klucz Root CA          -> OFFLINE: nigdzie nie montowany; po wygenerowaniu
#                                                       można go przenieść na nośnik w sejfie
#   certs/ca.crt           - certyfikat Root CA     -> kotwica zaufania: dostają go klienci i broker
#   certs/issuing-ca.key   - klucz Issuing CA       -> podpisuje certyfikaty serwera i urządzeń (Z3)
#   certs/issuing-ca.crt   - certyfikat Issuing CA  (podpisany przez Root CA)
#   certs/ca-chain.crt     - Issuing CA + Root CA   -> broker weryfikuje nim certyfikaty klientów
#   certs/server.key/.crt  - broker; server.crt zawiera też Issuing CA (pełny łańcuch)
#   certs/clients/<CN>.key/.crt - certyfikat klienta; CN = login MQTT (peer_cert_as_username = cn)
#   certs/services/<nazwa>.key/.crt - certyfikat serwera usługi HTTPS w sieci OT (np. historian InfluxDB)
#
# Użycie:  ./scripts/generate-certs.sh                 (nie nadpisze istniejącego PKI;
#                                                       dogeneruje brakujące certyfikaty klientów)
#          FORCE=1 ./scripts/generate-certs.sh         (całe PKI od nowa)
#          EXTRA_SAN="IP:192.168.1.50" ./scripts/generate-certs.sh   (dodatkowe nazwy brokera)
#          CLIENTS="gw-hvo-01 nowe-urzadzenie" ./scripts/generate-certs.sh
#          SERVICES="influxdb" ./scripts/generate-certs.sh  (certyfikaty serwerów usług HTTPS)
set -euo pipefail

# Git Bash rewrites OpenSSL's -subj value (for example /C=PL/...) as a Windows
# path. Keep the slash-prefixed certificate subject unchanged on MSYS2.
export MSYS_NO_PATHCONV=1

CERT_DIR="$(cd "$(dirname "$0")/.." && pwd)/certs"
DAYS_ROOT=7300
DAYS_ISSUING=3650
DAYS_LEAF=825
# Tożsamości z inwentaryzacji (docs/02 § 6; esp-gaz-p-03 = czujnik ciśnienia tlenu, kd-srv-01 = kontrola
# dostępu), Strażnik AI z etapu 5, kolektor historiana (historian-01)
# oraz klienci testu HVK-01 z etapu 4 (test-HVK01/)
CLIENTS="${CLIENTS:-gw-hvk-01 nodered-01 esp-gaz-p-03 kd-srv-01 ai-guard-01 historian-01 monitor-01 test-injector-01}"
# Usługi HTTPS w sieci OT: historian InfluxDB (OT-03, HTTPS 8086 - przepływ F-16 w docs/02)
SERVICES="${SERVICES:-influxdb}"
SUBJ="/C=PL/O=Smart-Med Lab"
mkdir -p "$CERT_DIR/clients" "$CERT_DIR/services"
cd "$CERT_DIR"

if [[ "${FORCE:-0}" == "1" ]]; then
  rm -f root-ca.* issuing-ca.* ca.crt ca.srl ca-chain.crt server.* clients/* services/*
fi

# ------------------------------------------------------------------ PKI (Root + Issuing)
if [[ -f ca.crt && -f issuing-ca.crt && -f server.crt ]]; then
  echo "PKI już istnieje w $CERT_DIR (FORCE=1 generuje od nowa). Sprawdzam certyfikaty klientów."
else
  if [[ -f ca.crt && ! -f issuing-ca.crt ]]; then
    echo "BŁĄD: certs/ zawiera stare jednopoziomowe CA. Uruchom: FORCE=1 $0" >&2
    exit 1
  fi
  # Nazwy, pod którymi klienci łączą się z brokerem (sprawdzane z subjectAltName).
  #   emqx / emqx-broker   - nazwy w sieci docker compose (symulator, mqtt-cli)
  #   localhost/127.0.0.1  - połączenia z hosta przez opublikowany port
  SAN="DNS:emqx,DNS:emqx-broker,DNS:localhost,DNS:host.docker.internal,IP:127.0.0.1"
  [[ -n "${EXTRA_SAN:-}" ]] && SAN="$SAN,$EXTRA_SAN"

  echo "==> 1/3 Root CA (offline): EC P-384, certyfikat samopodpisany"
  openssl ecparam -name secp384r1 -genkey -noout -out root-ca.key
  openssl req -x509 -new -sha384 -key root-ca.key -days "$DAYS_ROOT" -out ca.crt \
    -subj "$SUBJ/CN=Smart-Med Lab Root CA" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:1" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "subjectKeyIdentifier=hash"

  echo "==> 2/3 Issuing CA: EC P-256, podpisany przez Root CA (pathlen:0 - nie wystawi kolejnego CA)"
  openssl ecparam -name prime256v1 -genkey -noout -out issuing-ca.key
  openssl req -new -sha256 -key issuing-ca.key -out issuing-ca.csr \
    -subj "$SUBJ/CN=Smart-Med Lab Issuing CA Z3"
  cat > issuing-ca.ext <<EXT
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
EXT
  openssl x509 -req -sha384 -in issuing-ca.csr -CA ca.crt -CAkey root-ca.key -CAcreateserial \
    -days "$DAYS_ISSUING" -extfile issuing-ca.ext -out issuing-ca.crt
  rm -f issuing-ca.csr issuing-ca.ext
  cat issuing-ca.crt ca.crt > ca-chain.crt

  echo "==> 3/3 Certyfikat serwera (brokera) z Issuing CA (SAN: $SAN)"
  openssl ecparam -name prime256v1 -genkey -noout -out server.key
  openssl req -new -sha256 -key server.key -out server.csr -subj "$SUBJ/CN=emqx"
  cat > server.ext <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=$SAN
authorityKeyIdentifier=keyid
EXT
  openssl x509 -req -sha256 -in server.csr -CA issuing-ca.crt -CAkey issuing-ca.key -CAcreateserial \
    -days "$DAYS_LEAF" -extfile server.ext -out server.leaf.crt
  cat server.leaf.crt issuing-ca.crt > server.crt   # broker wysyła pełny łańcuch
  rm -f server.csr server.ext server.leaf.crt
fi

# ------------------------------------------------------------------ certyfikaty klientów
for CN in $CLIENTS; do
  [[ "$CN" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "BŁĄD: niedozwolony CN '$CN'" >&2; exit 1; }
  [[ -f "clients/$CN.crt" ]] && continue
  echo "==> Certyfikat klienta CN=$CN"
  openssl ecparam -name prime256v1 -genkey -noout -out "clients/$CN.key"
  openssl req -new -sha256 -key "clients/$CN.key" -out "clients/$CN.csr" -subj "$SUBJ/CN=$CN"
  cat > "clients/$CN.ext" <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=clientAuth
authorityKeyIdentifier=keyid
EXT
  openssl x509 -req -sha256 -in "clients/$CN.csr" -CA issuing-ca.crt -CAkey issuing-ca.key \
    -CAcreateserial -days "$DAYS_LEAF" -extfile "clients/$CN.ext" -out "clients/$CN.leaf.crt"
  cat "clients/$CN.leaf.crt" issuing-ca.crt > "clients/$CN.crt"
  rm -f "clients/$CN.csr" "clients/$CN.ext" "clients/$CN.leaf.crt"
done

# ------------------------------------------------------------------ certyfikaty usług HTTPS
# Nazwa usługi = nazwa hosta w sieci docker compose (tak łączą się Telegraf i Grafana)
for NAME in $SERVICES; do
  [[ "$NAME" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "BŁĄD: niedozwolona nazwa usługi '$NAME'" >&2; exit 1; }
  [[ -f "services/$NAME.crt" ]] && continue
  echo "==> Certyfikat serwera usługi $NAME"
  openssl ecparam -name prime256v1 -genkey -noout -out "services/$NAME.key"
  openssl req -new -sha256 -key "services/$NAME.key" -out "services/$NAME.csr" -subj "$SUBJ/CN=$NAME"
  cat > "services/$NAME.ext" <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:$NAME,DNS:localhost,IP:127.0.0.1
authorityKeyIdentifier=keyid
EXT
  openssl x509 -req -sha256 -in "services/$NAME.csr" -CA issuing-ca.crt -CAkey issuing-ca.key \
    -CAcreateserial -days "$DAYS_LEAF" -extfile "services/$NAME.ext" -out "services/$NAME.leaf.crt"
  cat "services/$NAME.leaf.crt" issuing-ca.crt > "services/$NAME.crt"   # pełny łańcuch, jak u brokera
  rm -f "services/$NAME.csr" "services/$NAME.ext" "services/$NAME.leaf.crt"
done

# Klucze CA tylko dla właściciela. Broker (UID 1000 "emqx"), symulator (UID 1000 "sim"),
# InfluxDB (UID 1000) i Telegraf (UID 999) czytają swoje klucze z montowania,
# dlatego w labie klucze serwerów i klientów są 644.
# W środowisku docelowym każdy klucz leży tylko na swoim urządzeniu (ESP32-S3: szyfrowany flash).
chmod 600 root-ca.key issuing-ca.key
chmod 644 ca.crt issuing-ca.crt ca-chain.crt server.crt server.key clients/*
[[ -n "$(ls services)" ]] && chmod 644 services/*

echo
echo "==> Weryfikacja łańcuchów:"
openssl verify -CAfile ca.crt -untrusted issuing-ca.crt server.crt
for CN in $CLIENTS; do
  openssl verify -CAfile ca.crt -untrusted issuing-ca.crt "clients/$CN.crt"
done
for NAME in $SERVICES; do
  openssl verify -CAfile ca.crt -untrusted issuing-ca.crt "services/$NAME.crt"
done
echo
openssl x509 -in server.crt -noout -subject -issuer -dates -ext subjectAltName
echo
echo "Gotowe. Root CA: certs/root-ca.key nie jest montowany do żadnego kontenera -"
echo "w środowisku docelowym przechowuj go offline (ADR-03)."

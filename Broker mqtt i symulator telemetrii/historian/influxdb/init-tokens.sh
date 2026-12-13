#!/bin/bash
# Tokeny dostępu do historiana z najmniejszymi uprawnieniami.
#
# Obraz InfluxDB uruchamia ten skrypt (z /docker-entrypoint-initdb.d) jeden raz,
# zaraz po pierwszej konfiguracji pustej bazy. Działa wtedy jako root, a klient
# `influx` jest już zalogowany tokenem administratora.
#
# Token administratora zostaje tylko w kontenerze InfluxDB (nie ma go w .env,
# w Telegrafie ani w Grafanie). Każda usługa dostaje własny token:
#   telegraf_token - tylko ZAPIS do koszyka telemetrii (nie odczyta historii)
#   grafana_token  - tylko ODCZYT koszyka telemetrii (nie dopisze ani nie skasuje danych)
# Pliki leżą we wspólnym wolumenie, ale każdy może przeczytać tylko jego właściciel
# (Telegraf UID 999, Grafana UID 472).
set -euo pipefail

TOKENS_DIR=/run/influx-tokens

create_token() {  # plik  UID  opis  uprawnienia...
  local file="$1" owner="$2" description="$3"
  shift 3
  local token
  token="$(influx auth create --org-id "${DOCKER_INFLUXDB_INIT_ORG_ID}" \
             --description "$description" "$@" --json \
           | sed -n 's/^[[:space:]]*"token":[[:space:]]*"\([^"]*\)".*/\1/p')"
  if [ -z "$token" ]; then
    echo "BŁĄD: nie udało się utworzyć tokenu: $description" >&2
    exit 1
  fi
  umask 077
  printf '%s' "$token" > "$TOKENS_DIR/$file"
  chown "$owner:$owner" "$TOKENS_DIR/$file"
  chmod 400 "$TOKENS_DIR/$file"
  echo "Utworzono token: $description -> $TOKENS_DIR/$file"
}

create_token telegraf_token 999 "telegraf (historian-01): tylko zapis telemetrii" \
  --write-bucket "${DOCKER_INFLUXDB_INIT_BUCKET_ID}"
create_token grafana_token 472 "grafana: tylko odczyt telemetrii" \
  --read-bucket "${DOCKER_INFLUXDB_INIT_BUCKET_ID}"

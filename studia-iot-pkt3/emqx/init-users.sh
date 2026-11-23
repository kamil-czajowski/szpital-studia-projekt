#!/bin/sh
# Start brokera EMQX z kontami urządzeń utworzonymi na podstawie haseł z pliku .env.
#
# Hasła NIE są zapisane w repozytorium. docker compose przekazuje je z pliku .env
# jako zmienne środowiskowe, a ten skrypt tworzy z nich plik CSV, który EMQX
# importuje przy pierwszym starcie do wbudowanej bazy (zapisuje je tam jako hash SHA-256 + sól).
# Plik CSV leży w /tmp kontenera (nie trafia do wolumenu ani na dysk hosta).
set -eu

USERS_FILE=/tmp/emqx-users.csv

check() {  # nazwa_zmiennej wartość
  case "$2" in
    ""|"Ustaw haslo"|"Ustaw hasło"|"Wpisz haslo"|"Wpisz hasło")
      echo "BŁĄD: ustaw wartość $1 w pliku .env (cp .env.example .env)" >&2; exit 1 ;;
    *,*|*'"'*|*" "*)
      echo "BŁĄD: $1 nie może zawierać przecinków, cudzysłowów ani spacji" >&2; exit 1 ;;
  esac
}
check SENSOR_PASSWORD "${SENSOR_PASSWORD:-}"
check SCADA_PASSWORD "${SCADA_PASSWORD:-}"
check EMQX_DASHBOARD_PASSWORD "${EMQX_DASHBOARD__DEFAULT_PASSWORD:-}"
check EMQX_NODE_COOKIE "${EMQX_NODE__COOKIE:-}"
# EMQX czyta zmienne EMQX_* jako HOCON - znak "#" rozpoczyna tam komentarz i ucina wartość
case "${EMQX_DASHBOARD__DEFAULT_PASSWORD}${EMQX_NODE__COOKIE}" in
  *"#"*) echo "BŁĄD: EMQX_DASHBOARD_PASSWORD i EMQX_NODE_COOKIE nie mogą zawierać znaku #" >&2; exit 1 ;;
esac

umask 077
{
  echo "user_id,password,is_superuser"
  echo "czujnik_cisnienia,${SENSOR_PASSWORD},false"
  echo "scada_panel,${SCADA_PASSWORD},false"
} > "$USERS_FILE"

# hasła urządzeń nie są już potrzebne w środowisku procesu brokera
unset SENSOR_PASSWORD SCADA_PASSWORD

exec /usr/bin/docker-entrypoint.sh "$@"

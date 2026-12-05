#!/bin/sh
set -eu

: "${NEXO_OWNER_PASSWORD:?Set NEXO_OWNER_PASSWORD}"
: "${NEXO_APP_PASSWORD:?Set NEXO_APP_PASSWORD}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_password="$NEXO_OWNER_PASSWORD" \
  -v app_password="$NEXO_APP_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE nexo_owner LOGIN CREATEDB NOSUPERUSER NOBYPASSRLS PASSWORD %L', :'owner_password') \gexec
SELECT format('CREATE ROLE nexo_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD %L', :'app_password') \gexec
CREATE DATABASE nexo OWNER nexo_owner;
CREATE DATABASE nexo_test OWNER nexo_owner;
GRANT CONNECT ON DATABASE nexo, nexo_test TO nexo_app;
SQL

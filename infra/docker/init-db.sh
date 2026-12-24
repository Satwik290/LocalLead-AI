#!/bin/sh
# Creates the three database roles and two databases. Runs once, on an empty data volume.
set -eu
psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" \
  -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" -v worker_pw="$DB_WORKER_PASSWORD" <<'SQL'
CREATE ROLE ll_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE ll_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE ll_worker LOGIN PASSWORD :'worker_pw' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE locallead OWNER ll_owner;
CREATE DATABASE locallead_test OWNER ll_owner;
SQL

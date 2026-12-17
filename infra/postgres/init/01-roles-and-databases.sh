#!/bin/sh
# Runs once, when the data volume is first created.
#
# Roles (least privilege):
#   sdlc_migrator  - owns all schemas/tables; used ONLY by Alembic migrations
#   sdlc_app_rw    - NOLOGIN group: row-level read/write on application tables
#   sdlc_app       - LOGIN used by the running API; member of sdlc_app_rw; no DDL
#
# Databases: sdlc (development) and sdlc_test (automated tests).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE sdlc_migrator LOGIN PASSWORD '${SDLC_MIGRATOR_PASSWORD}';
CREATE ROLE sdlc_app_rw NOLOGIN;
CREATE ROLE sdlc_app LOGIN PASSWORD '${SDLC_APP_PASSWORD}' IN ROLE sdlc_app_rw;
CREATE DATABASE sdlc OWNER sdlc_migrator;
CREATE DATABASE sdlc_test OWNER sdlc_migrator;
SQL

for db in sdlc sdlc_test; do
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<SQL
REVOKE ALL ON DATABASE $db FROM PUBLIC;
GRANT CONNECT ON DATABASE $db TO sdlc_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
-- Tables the migrator creates later are automatically readable/writable by the app group.
ALTER DEFAULT PRIVILEGES FOR ROLE sdlc_migrator
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sdlc_app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE sdlc_migrator
  GRANT USAGE, SELECT ON SEQUENCES TO sdlc_app_rw;
SQL
done

#!/bin/sh
# First start only (an empty data volume): the site's role and the search role, with the passwords of the two database
# URLs apx delivers. A password changed in apx later needs a new volume (or an ALTER ROLE by hand).
set -eu

# postgresql://role:password@db:5432/app -> password. The seed's passwords hold no character a URL escapes.
password_of() {
  rest=${1#*://*:}
  printf '%s' "${rest%%@*}"
}
PLAYGROUND_APP_PASSWORD=$(password_of "$DATABASE_URL")
PLAYGROUND_SEARCH_PASSWORD=$(password_of "$SEARCH_DATABASE_URL")
export PLAYGROUND_APP_PASSWORD PLAYGROUND_SEARCH_PASSWORD

psql -v ON_ERROR_STOP=1 --no-psqlrc -U postgres -d app <<'SQL'
\getenv app_password PLAYGROUND_APP_PASSWORD
CREATE ROLE app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
ALTER DATABASE app OWNER TO app;
SQL
psql -v ON_ERROR_STOP=1 --no-psqlrc -U postgres -d app -f /playground/search.sql

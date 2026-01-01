-- The playground's search table and the role its search view connects as (tasks/playground.py). Run once by a superuser
-- in the site's database, with the role's password in PLAYGROUND_SEARCH_PASSWORD:
--   psql -v ON_ERROR_STOP=1 -d app -f search.sql
-- The view has an SQL injection on purpose, so the role can read this one table of made-up people and write nothing.
\getenv search_password PLAYGROUND_SEARCH_PASSWORD

CREATE SCHEMA playground;
CREATE TABLE playground.customers (
  id integer PRIMARY KEY,
  name text NOT NULL,
  city text NOT NULL,
  note text NOT NULL -- never in the search view's own answer
);
INSERT INTO playground.customers (id, name, city, note) VALUES
  (1, 'Ada Example', 'Oslo', 'playground-note-1'),
  (2, 'Bo Sample', 'Bergen', 'playground-note-2'),
  (3, 'Cleo Placeholder', 'Lisbon', 'playground-note-3'),
  (4, 'Dan Specimen', 'Porto', 'playground-note-4'),
  (5, 'Eva Fictional', 'Tallinn', 'playground-note-5');

CREATE ROLE playground_search LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT
  CONNECTION LIMIT 20 PASSWORD :'search_password';
ALTER ROLE playground_search SET default_transaction_read_only = on;
ALTER ROLE playground_search SET statement_timeout = '2s';
GRANT USAGE ON SCHEMA playground TO playground_search;
GRANT SELECT ON playground.customers TO playground_search;

-- What PostgreSQL lets every role write by default: temporary tables and large objects.
REVOKE TEMPORARY ON DATABASE :"DBNAME" FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION pg_catalog.lo_creat(integer), pg_catalog.lo_create(oid), pg_catalog.lo_from_bytea(oid, bytea)
  FROM PUBLIC;

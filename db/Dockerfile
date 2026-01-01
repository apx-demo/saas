# syntax=docker/dockerfile:1
# Postgres under apx-launch: its two roles' passwords come from apx at start, so the server stores none. Build from the
# repository's root, after ./stage.sh: docker build -f db/Dockerfile .
# Alpine's postgres user is 70; the launcher refuses an application user whose id is apx-hostd's on the host, which
# Debian's 999 can be.
FROM postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325
COPY --chown=root:root --chmod=0755 vendor/apx-launch-linux-amd64 /usr/local/bin/apx-launch
COPY --chown=root:root --chmod=0755 db/start.sh /usr/local/bin/start-postgres
COPY --chown=root:root --chmod=0755 db/roles.sh /docker-entrypoint-initdb.d/10-roles.sh
COPY playground/search.sql /playground/search.sql
ENV POSTGRES_DB=app
ENTRYPOINT ["/usr/local/bin/apx-launch", "--user", "70:70", "--values", "env", "--"]
CMD ["start-postgres"]

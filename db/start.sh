#!/bin/sh
# The superuser's password is random and kept nowhere: only this container's own socket signs in as it.
set -eu
POSTGRES_PASSWORD=$(head -c 32 /dev/urandom | base64 | tr -d '\n')
export POSTGRES_PASSWORD
exec docker-entrypoint.sh postgres

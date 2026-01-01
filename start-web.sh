#!/bin/sh
# The web process: the schema first (Django's migrations; the worker waits for the site to answer), then gunicorn with
# threads, so a streamed summary holds one thread, not one process. It listens on PORT (8000 by default): under
# `apx-launch --ingress 8000:8001` (the lab's default, cell.json start.ingress) the launcher's firewall takes 8000 and
# gives the site PORT=8001. WEB_BIND=127.0.0.1 closes that port where the container shares the host's network.
set -eu
python manage.py migrate --noinput
exec gunicorn tasksite.wsgi --bind "${WEB_BIND:-0.0.0.0}:${PORT:-8000}" --workers 2 --worker-class gthread --threads 8 \
  --timeout 120 --graceful-timeout 20 --access-logfile - --access-logformat '%(m)s %(U)s %(s)s %(L)s'

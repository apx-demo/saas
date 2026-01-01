"""A rotated DATABASE_URL without a restart: apx pushes the new value over the value channel; the settings entry is
rebuilt in place (every thread's connection shares that dict), and each thread closes its connection made under the
old value when its next request starts, so the next query connects with the new credentials.

Under the launcher's Postgres endpoint (APX_POSTGRES_HOST) there is nothing to follow: the process holds no password
and the launcher handles a rotation itself.
"""

import logging
import os
import threading

from apx_django import client, conf
from django.core.signals import request_started
from django.db import connections

log = logging.getLogger("tasks.db_rotation")

_generation = 0
_lock = threading.Lock()


def _changed(change) -> None:
    global _generation
    entry = connections.settings["default"]
    fresh = conf.database(url_name="DATABASE_URL", conn_max_age=entry.get("CONN_MAX_AGE", 60))
    with _lock:
        for key in ("NAME", "USER", "PASSWORD", "HOST", "PORT"):
            entry[key] = fresh.get(key, "")
        _generation += 1
    log.info("DATABASE_URL changed (revision %s); new connections use it", getattr(change, "revision", None))


def close_stale(**_: object) -> None:
    """Closes this thread's connection when it was made under an older DATABASE_URL (each request; the worker's loop)."""
    connection = connections["default"]
    if getattr(connection, "_apx_generation", 0) != _generation:
        if connection.connection is not None:
            connection.close()
        connection._apx_generation = _generation


def follow() -> None:
    if os.getenv("APX_POSTGRES_HOST"):
        return
    if client().status().source == "env":
        return
    client().on_change(["DATABASE_URL"], _changed)
    request_started.connect(close_stale, dispatch_uid="tasks.db_rotation")

"""Unhandled errors go to ERROR_REPORT_URL, a Sentry-like endpoint taking a JSON POST."""

import json
import logging
import ssl
import traceback
import urllib.request

from django.conf import settings
from django.core.signals import got_request_exception

log = logging.getLogger("tasks.errors")


def report_error(exc: BaseException, **context: str) -> None:
    log.error("unhandled error: %s", exc, exc_info=exc)
    if not settings.ERROR_REPORT_URL:
        return
    event = {
        "level": "error",
        "type": type(exc).__name__,
        "message": str(exc),
        "stacktrace": "".join(traceback.format_exception(exc)),
        "context": context,
    }
    request = urllib.request.Request(
        settings.ERROR_REPORT_URL,
        data=json.dumps(event).encode(),
        headers={"content-type": "application/json"},
        method="POST",
    )
    try:
        # The default context honours SSL_CERT_FILE.
        with urllib.request.urlopen(request, timeout=5, context=ssl.create_default_context()) as answer:
            answer.read()
    except OSError as failure:
        log.warning("error report failed: %s", failure)


def _remember(exc: BaseException) -> None:
    """The lab's self test lists the errors raised while it ran: the type and where, never the message."""
    if not settings.LAB_BUILD:
        return
    try:
        from tasks.models import ProcessCheck

        frames = [f"{f.filename.rsplit('/site-packages/', 1)[-1]}:{f.lineno} {f.name}" for f in traceback.extract_tb(exc.__traceback__)[-4:]]
        ProcessCheck.objects.create(process="error", name=f"{type(exc).__name__} {frames[-1] if frames else ''}"[:200], ok=False, detail={"where": frames})
    except Exception as failure:  # a broken database must not hide the original error
        log.warning("could not record the error: %s", type(failure).__name__)


def _on_request_exception(sender, request=None, **kwargs) -> None:
    import sys

    exc = sys.exc_info()[1]
    if exc is not None:
        _remember(exc)
        report_error(exc, path=getattr(request, "path", ""), method=getattr(request, "method", ""))


def connect() -> None:
    got_request_exception.connect(_on_request_exception, dispatch_uid="tasks.errors")

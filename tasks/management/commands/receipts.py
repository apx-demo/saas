"""The receipt worker: `python manage.py receipts`. Sends queued receipts through Resend (via apx), one email per
upgrade, each with an unsubscribe link MACed with a key the worker reads at start as a read-mode value.

Its own process and its own service token under its own launcher, which also serves it the database (the launcher's
PostgreSQL endpoint). An endpoint never coexists with `--proxy-allow secrets` (the process could read the database
password through the local proxy), so the worker reads no whole secret: `apx.secret()` is refused, which it checks.
"""

import hashlib
import hmac
import logging
import os
import signal
import time

from apx_client import ApxError, apx
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from tasks import db_rotation, lab_controls, providers
from tasks.models import ProcessCheck, Receipt

log = logging.getLogger("tasks.worker")

POLL_SECONDS = 0.5
MAX_ATTEMPTS = 5


class Command(BaseCommand):
    help = "Sends the queued receipts through Resend."

    def handle(self, *args, **options):
        self.running = True
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        lab_controls.plant("worker")
        self.link_key = self._read_link_key()
        while self.running and not self.link_key:
            # The failed check is recorded; no receipt is signed with an empty key, so retry until the key is read.
            time.sleep(5)
            self.link_key = self._read_link_key()
        log.info("receipt worker started")
        while self.running:
            try:
                db_rotation.close_stale()
                # Every apx call of a pass carries this tag (`x-apx-tag`), so apx attributes the worker's sends.
                with apx.tag("worker/receipts"):
                    self.drain_once()
            except Exception as e:  # keep the worker alive; the error is reported, not swallowed
                from tasks.errors import report_error

                report_error(e, process="worker")
                time.sleep(5)
            time.sleep(POLL_SECONDS)
        log.info("receipt worker stopped")

    def _stop(self, *_: object) -> None:
        self.running = False

    def _read_link_key(self) -> bytes:
        """The link key, a read-mode value read once, and the worker's apx checks."""
        checks: list[tuple[str, bool, dict]] = []
        status = apx.status()
        checks.append(("values come from the launcher", status.source == "launcher" and status.ready, {"source": status.source}))
        try:
            who = apx.whoami()
            checks.append(("whoami names the worker's service", who.service == "lab.dev.worker", {"service": who.service}))
        except ApxError as e:
            checks.append(("whoami names the worker's service", False, {"code": e.code}))
        entry = settings.DATABASES["default"]
        endpoint = bool(os.getenv("APX_POSTGRES_HOST"))
        checks.append(
            (
                "the database is the launcher's endpoint, with no password",
                endpoint and entry.get("HOST") == os.getenv("APX_POSTGRES_HOST") and entry.get("PASSWORD") == "",
                {"via": "launcher endpoint" if endpoint else "read-mode DATABASE_URL", "user": entry.get("USER")},
            )
        )
        try:
            apx.secret(settings.RECEIPT_LINK_CREDENTIAL)
            checks.append(("whole secrets are refused beside the endpoint", False, {"read": "a whole secret was readable"}))
        except ApxError as e:
            checks.append(("whole secrets are refused beside the endpoint", e.code == "apx_proxy_operation_not_allowed", {"code": e.code}))
        key = b""
        try:
            key = apx.value("RECEIPT_LINK_KEY").encode()
            checks.append(("the link key is a read-mode value", len(key) > 0, {}))
        except ApxError as e:
            checks.append(("the link key is a read-mode value", False, {"code": e.code}))
        for name, ok, detail in checks:
            ProcessCheck.objects.update_or_create(process="worker", name=name, defaults={"ok": ok, "detail": detail})
            log.info("check %s: %s", name, "ok" if ok else "FAILED")
        return key

    def unsubscribe_link(self, receipt: Receipt) -> str:
        mac = hmac.new(self.link_key, f"unsubscribe:{receipt.to}".encode(), hashlib.sha256).hexdigest()[:32]
        return f"{settings.PUBLIC_URL}/unsubscribe?to={receipt.id}&mac={mac}"

    def drain_once(self) -> int:
        """Sends the pending receipts, each claimed with SKIP LOCKED so several workers never send the same one."""
        done = 0
        with transaction.atomic():
            pending = list(Receipt.objects.select_for_update(skip_locked=True).filter(status="pending").order_by("id")[:10])
            for receipt in pending:
                receipt.attempts += 1
                try:
                    receipt.email_id = providers.send_email(
                        to=receipt.to,
                        subject="Your Tasks Pro receipt",
                        html=f'<p>Thanks for upgrading to Tasks Pro.</p><p><a href="{self.unsubscribe_link(receipt)}">Unsubscribe</a></p>',
                        # Resend drops a repeat with the same key, so a crash between send and commit does not send twice.
                        idempotency_key=f"receipt-{receipt.id}",
                    )
                    receipt.status, receipt.sent_at, receipt.last_error = "sent", timezone.now(), ""
                    done += 1
                    log.info("receipt %s sent", receipt.id)
                except providers.ResendError as e:
                    receipt.last_error = str(e)[:500]
                    if receipt.attempts >= MAX_ATTEMPTS:
                        receipt.status = "failed"
                    log.warning("receipt %s failed (attempt %s): %s", receipt.id, receipt.attempts, e)
                receipt.save()
        return done

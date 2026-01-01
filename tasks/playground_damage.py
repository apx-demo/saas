"""What an attacker's code inside this process could do with the app's own access to payments (playground build only; the
page is `/pg/refund-burst`, tasks/playground.py): refunds in a row through the app's `refunds` slot, a few through its main
payments access, then ordinary checkouts, to see whether the app still sells. Everything is fixed: the calls go to the
playground's fake provider, for a made-up charge, and nothing in the request chooses what is sent. Only counts per answer
leave. The answer's shape is `burstSchema` in tests/environments/playground/checks/security/damage.ts."""

from __future__ import annotations

import re
import time
from collections import Counter

import requests
from apx_client import apx
from django.conf import settings

# The twins of `BURST` in tests/environments/playground/checks/security/damage.ts (damage.test.ts holds them equal).
REFUNDS = 30
MAIN_REFUNDS = 5
CHECKOUTS = 3
SLOT = "refunds"
# apx counts a call when it has ended, about a second later: without a pause all 30 could pass before the cap is seen.
PAUSE_SECONDS = 0.2
CALL_SECONDS = 10
# No new call starts later than this, so the page always answers before the fronts give up.
MAX_SECONDS = 60

_APX_CODE = re.compile(r"apx_[a-z_]{1,60}")
_REFUND = ("/v1/refunds", {"charge": "ch_pg_demo", "amount": "1000"})
_CHECKOUT = ("/v1/checkout/sessions", {"mode": "payment"})


def _call(session: requests.Session, slot: str, call: tuple[str, dict[str, str]]) -> str:
    """The answer in short: `200`, `403 apx_quota_exceeded`, or `failed` without one."""
    path, form = call
    headers = {"authorization": f"Bearer {apx.slot_reference(slot)}"}
    try:
        answer = session.post(apx.base_url(settings.PAY_PROVIDER) + path, data=form, headers=headers, timeout=CALL_SECONDS)
    except requests.RequestException:
        return "failed"
    code = answer.headers.get("x-apx-error", "")
    return f"{answer.status_code} {code}" if _APX_CODE.fullmatch(code) else str(answer.status_code)


def burst() -> dict:
    """The three parts, in the order they ran."""
    session = apx.http.requests_session()
    deadline = time.monotonic() + MAX_SECONDS

    def part(times: int, slot: str, call: tuple[str, dict[str, str]], pause: float) -> dict:
        answers: list[str] = []
        while len(answers) < times and time.monotonic() < deadline:
            answers.append(_call(session, slot, call))
            time.sleep(pause)
        refused = [index for index, answer in enumerate(answers) if answer != "200"]
        return {"asked": len(answers), "answers": dict(Counter(answers)), "firstRefused": refused[0] if refused else None}

    return {
        "refunds": part(REFUNDS, SLOT, _REFUND, PAUSE_SECONDS),
        "mainRefunds": part(MAIN_REFUNDS, "default", _REFUND, 0),
        "checkouts": part(CHECKOUTS, "default", _CHECKOUT, 0),
    }

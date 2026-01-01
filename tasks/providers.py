"""Provider clients, all through apx: each SDK points at apx's base URL with the slot reference as its key, and its
HTTP goes over the launcher's local proxy (`apx.http`), which adds the service token. No provider key, and no apx
token, is in this process: the gateway puts the stored key on each call."""

import functools

import httpx
import stripe
from apx_client import apx
from django.conf import settings
from openai import OpenAI


@functools.cache
def openai_client() -> OpenAI:
    return OpenAI(
        base_url=apx.base_url(settings.LLM_PROVIDER) + "/v1",
        api_key=apx.slot_reference(),
        # Streams unbuffered over the proxy socket: a summary's first words arrive as OpenAI sends them.
        http_client=httpx.Client(transport=apx.http.httpx_transport(), timeout=httpx.Timeout(60, connect=10)),
        max_retries=0,
    )


@functools.cache
def _stripe_configured() -> bool:
    # stripe-python joins api_base and the API path (/v1/...) as text, so apx's path form works.
    stripe.api_base = apx.base_url(settings.PAY_PROVIDER)
    stripe.api_key = apx.slot_reference()
    stripe.max_network_retries = 0
    stripe.default_http_client = stripe.RequestsClient(session=apx.http.requests_session())
    return True


def stripe_module():
    _stripe_configured()
    return stripe


@functools.cache
def _resend_session():
    return apx.http.requests_session()


def send_email(*, to: str, subject: str, html: str, idempotency_key: str) -> str:
    """Resend's REST API (`POST /emails`) through apx; answers the email id. Raises ResendError on a refusal."""
    answer = _resend_session().post(
        apx.base_url("resend") + "/emails",
        json={"from": settings.RECEIPT_FROM, "to": [to], "subject": subject, "html": html},
        headers={"authorization": f"Bearer {apx.slot_reference()}", "idempotency-key": idempotency_key},
        timeout=30,
    )
    if answer.status_code >= 300:
        raise ResendError(answer.status_code, _codes(answer.text))
    return answer.json()["id"]


class ResendError(Exception):
    def __init__(self, status: int, codes: list[str]):
        super().__init__(f"resend answered {status} {' '.join(codes)}".strip())
        self.status, self.codes = status, codes


def _codes(text: str) -> list[str]:
    import re

    return sorted(set(re.findall(r"\bapx_[a-z_]+\b", text)))

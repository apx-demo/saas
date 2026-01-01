"""The task site's views: the demo-app contract (tests/environments/apps/README.md) plus accounts, API tokens and a
small vault, each secret through apx (settings.py says which slot does what)."""

import json
import logging
import uuid

import openai
from apx_client import ApxError, apx
from apx_django import conf, tokens
from django.conf import settings
from django.contrib.auth import authenticate, login
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.signing import BadSignature
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from tasks import lab_controls, providers, shell
from tasks.models import Receipt, Task, Upgrade

log = logging.getLogger("tasks.views")

# The signed cookie a signed-in browser carries (MACed by apx through SIGNING_BACKEND).
PREFS_COOKIE = "prefs"
PREFS_SALT = "tasks.prefs"


def _json(request: HttpRequest) -> dict:
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _provider_error(provider: str, status: int, detail: object) -> JsonResponse:
    # The provider's (or apx's) own error body, so a refusal such as apx_no_grant reaches the caller.
    log.warning("provider %s answered %s", provider, status)
    return JsonResponse({"error": {"provider": provider, "status": status, "detail": detail}}, status=status)


# The board reads and adds tasks through the site's own JSON API.
INDEX_BODY = """<form id="add" class="mb-6 flex max-w-xl gap-3">
<input name="title" required maxlength="500" placeholder="What needs doing?" aria-label="New task"
 class="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 shadow-sm focus:border-indigo-500 focus:outline-none">
<button class="rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white shadow-sm hover:bg-indigo-500">Add task</button>
</form>
<ul id="tasks" class="max-w-xl divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-sm">
<li class="px-4 py-3 text-sm text-slate-400">Loading…</li></ul>
<p class="mt-6 text-sm text-slate-500">API under /api.</p>
<script>
const list = document.getElementById("tasks");
async function load() {
  let tasks;
  try {
    const answer = await fetch("/api/tasks");
    tasks = answer.ok ? await answer.json() : [{ title: "The tasks could not be loaded." }];
  } catch {
    tasks = [{ title: "The tasks could not be loaded." }];
  }
  list.replaceChildren(...(tasks.length ? tasks : [{ title: "No tasks yet." }]).map(task => {
    const item = document.createElement("li");
    item.className = "flex items-center gap-3 px-4 py-3 text-sm";
    item.textContent = task.title;
    return item;
  }));
}
document.getElementById("add").addEventListener("submit", async event => {
  event.preventDefault();
  const title = event.target.title.value;
  const answer = await fetch("/api/tasks", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ title }) });
  if (!answer.ok) return alert("The task was not saved: give a title of 1 to 500 characters.");
  event.target.reset();
  await load();
});
load();
</script>"""


def index(request: HttpRequest) -> HttpResponse:
    return HttpResponse(
        shell.page("Tasks", lab_controls.html() + INDEX_BODY, active="/"),
        content_type="text/html; charset=utf-8",
    )


def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True})


# ── Tasks (Postgres) ──────────────────────────────────────────────────────


@csrf_exempt
@require_http_methods(["GET", "POST"])
def tasks(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        return JsonResponse([task.as_json() for task in Task.objects.order_by("id")], safe=False)
    title = str(_json(request).get("title", "")).strip()
    if not 1 <= len(title) <= 500:
        return JsonResponse({"error": "title must be 1 to 500 characters"}, status=422)
    task = Task.objects.create(title=title)
    return JsonResponse(task.as_json(), status=201)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def attachment(request: HttpRequest, task_id: int) -> HttpResponse:
    """POST: the raw body (or multipart field `file`) goes to R2; GET: back from R2. Through ApxS3Storage."""
    task = Task.objects.filter(id=task_id).first()
    if task is None:
        return JsonResponse({"error": "task not found"}, status=404)
    if request.method == "POST":
        upload = request.FILES.get("file")
        if upload is not None:
            data, content_type = upload.read(), upload.content_type or "application/octet-stream"
        else:
            data, content_type = request.body, request.content_type or "application/octet-stream"
        # The replacement is stored and saved first; the old object goes only once the task points at the new one.
        previous = task.attachment.name if task.attachment else None
        task.attachment.save(uuid.uuid4().hex, ContentFile(data), save=False)
        task.attachment_type = content_type
        task.save()
        if previous:
            task.attachment.storage.delete(previous)
        return JsonResponse(task.as_json())
    if not task.attachment:
        return JsonResponse({"error": "no attachment"}, status=404)
    with task.attachment.open("rb") as stored:
        body = stored.read()
    return HttpResponse(body, content_type=task.attachment_type or "application/octet-stream")


# ── Summarize (OpenAI, streamed) ──────────────────────────────────────────


@csrf_exempt
@require_POST
def summarize(request: HttpRequest) -> HttpResponse:
    text = str(_json(request).get("text", ""))
    if not 1 <= len(text) <= 20_000:
        return JsonResponse({"error": "text must be 1 to 20000 characters"}, status=422)
    try:
        stream = providers.openai_client().chat.completions.create(
            model=settings.OPENAI_MODEL,
            stream=True,
            messages=[
                {"role": "system", "content": "Summarize the user's text in two sentences."},
                {"role": "user", "content": text},
            ],
        )
    except openai.APIStatusError as e:
        return _provider_error("openai", e.status_code, _body_of(e.response))
    except openai.APIConnectionError as e:
        return _provider_error("openai", 502, str(e))

    def events():
        # The server closes this generator when the client goes away; closing the stream ends the upstream request.
        try:
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield f"data: {json.dumps({'text': chunk.choices[0].delta.content})}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            stream.close()

    response = StreamingHttpResponse(events(), content_type="text/event-stream")
    response["cache-control"] = "no-cache"
    return response


def _body_of(response) -> object:
    if response is None:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text[:2000]


# ── Upgrade and the Stripe webhook ────────────────────────────────────────


@csrf_exempt
@require_POST
def upgrade(request: HttpRequest) -> JsonResponse:
    stripe = providers.stripe_module()
    email = _json(request).get("email")
    try:
        checkout = stripe.checkout.Session.create(
            mode="payment",
            line_items=[
                {
                    "price_data": {
                        "currency": "usd",
                        "unit_amount": settings.STRIPE_PRICE_CENTS,
                        "product_data": {"name": "Tasks Pro"},
                    },
                    "quantity": 1,
                }
            ],
            customer_email=email if isinstance(email, str) else None,
            success_url=f"{settings.PUBLIC_URL}/?upgraded=1",
            cancel_url=f"{settings.PUBLIC_URL}/",
        )
    except stripe.StripeError as e:
        return _provider_error("stripe", e.http_status or 502, e.json_body or str(e))
    return JsonResponse({"id": checkout.id, "url": checkout.url})


@csrf_exempt
@require_POST
def stripe_webhook(request: HttpRequest) -> JsonResponse:
    stripe = providers.stripe_module()
    secret = conf.value(settings.STRIPE_WEBHOOK_SECRET_NAME)  # read mode: the current value, rotations included
    try:
        stripe.Webhook.construct_event(request.body, request.headers.get("stripe-signature", ""), secret)
    except (ValueError, stripe.SignatureVerificationError):
        return JsonResponse({"error": "invalid signature"}, status=400)
    event = json.loads(request.body)
    if event.get("type") == "checkout.session.completed":
        _record_upgrade(event["data"]["object"])
    return JsonResponse({"received": True})


def _record_upgrade(checkout: dict) -> None:
    email = (checkout.get("customer_details") or {}).get("email") or checkout.get("customer_email") or ""
    try:
        with transaction.atomic():
            # The receipt is queued in the same transaction: one upgrade, one receipt, however often Stripe retries.
            upgrade = Upgrade.objects.create(session_id=checkout["id"], email=email)
            Receipt.objects.create(upgrade=upgrade, to=email or "customer@example.com")
    except IntegrityError:
        log.info("checkout session already recorded")


# ── apx ───────────────────────────────────────────────────────────────────


@require_GET
def apx_identity(request: HttpRequest) -> JsonResponse:
    """What this process knows about apx: its identity and value names, never a token or a value."""
    status = apx.status()
    if status.source == "env":
        return JsonResponse({"apx": False})
    try:
        who = apx.whoami()
    except ApxError as e:
        return _provider_error("apx", e.status or 502, {"code": e.code})
    return JsonResponse(
        {
            "apx": True,
            "source": status.source,
            "whoami": {
                "org": who.org,
                "project": who.project,
                "environment": who.environment,
                "service": who.service,
            },
            "names": sorted(status.names),
        }
    )


# ── Accounts: Django auth with apx password hashing and signed cookies ────


@ensure_csrf_cookie
@require_GET
def csrf(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True})


@require_POST
def signup(request: HttpRequest) -> JsonResponse:
    body = _json(request)
    username, password = str(body.get("username", "")), str(body.get("password", ""))
    if not username or len(password) < 8:
        return JsonResponse({"error": "a username and a password of 8 or more characters"}, status=422)
    if User.objects.filter(username=username).exists():
        return JsonResponse({"error": "taken"}, status=409)
    # make_password runs PASSWORD_HASHERS[0]: apx hashes it; the row holds apx's stored hash only.
    user = User.objects.create_user(username=username, password=password)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    response = JsonResponse({"id": user.id, "username": user.username}, status=201)
    response.set_signed_cookie(PREFS_COOKIE, f"dark.{user.id}", salt=PREFS_SALT, httponly=True)
    return response


@require_POST
def signin(request: HttpRequest) -> JsonResponse:
    body = _json(request)
    user = authenticate(request, username=str(body.get("username", "")), password=str(body.get("password", "")))
    if user is None:
        return JsonResponse({"error": "wrong username or password"}, status=401)
    login(request, user)
    response = JsonResponse({"id": user.id, "username": user.username})
    response.set_signed_cookie(PREFS_COOKIE, f"dark.{user.id}", salt=PREFS_SALT, httponly=True)
    return response


@require_GET
def me(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({"error": "not signed in"}, status=401)
    try:
        theme, _, owner = request.get_signed_cookie(PREFS_COOKIE, salt=PREFS_SALT, max_age=86_400).partition(".")
        prefs = {"theme": theme}
        cookie = "valid" if owner == str(request.user.id) else "another user's"
    except KeyError:
        prefs, cookie = None, "absent"
    except BadSignature:
        prefs, cookie = None, "invalid"
    return JsonResponse({"id": request.user.id, "username": request.user.username, "prefs": prefs, "cookie": cookie})


@require_POST
def token(request: HttpRequest) -> JsonResponse:
    """An API token for the signed-in user: a JWT signed by apx's key pair."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "not signed in"}, status=401)
    try:
        jwt = tokens.jwt(claims={"sub": str(request.user.id), "scope": "tasks"}, expires_in="1h")
    except tokens.ApxTokenError as e:
        return JsonResponse({"error": {"code": e.code}}, status=503)
    return JsonResponse({"token": jwt})


@csrf_exempt
@require_GET
def token_verify(request: HttpRequest) -> JsonResponse:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return JsonResponse({"error": "no bearer token"}, status=401)
    result = tokens.verify_jwt(header[7:].strip())
    if not result.ok:
        return JsonResponse({"error": {"code": result.code}}, status=401)
    return JsonResponse({"sub": result.claims.get("sub"), "scope": result.claims.get("scope")})


@require_GET
def jwks(request: HttpRequest) -> JsonResponse:
    """The public half, for other services that verify the site's tokens themselves."""
    result = apx.crypto.key_pair(settings.APX_JWT_SLOT).jwks()
    if not result.ok:
        return JsonResponse({"error": {"code": result.code}}, status=503)
    return JsonResponse(result.jwks)


# ── A small vault: encryption with a key apx holds ────────────────────────


@csrf_exempt
@require_POST
def vault_encrypt(request: HttpRequest) -> JsonResponse:
    text = str(_json(request).get("text", ""))
    result = apx.crypto.secret(settings.APX_DATA_SLOT).encrypt(plaintext=text, context="vault")
    if not result.ok:
        return JsonResponse({"error": {"code": result.code}}, status=503)
    return JsonResponse({"ciphertext": result.ciphertext})


@csrf_exempt
@require_POST
def vault_decrypt(request: HttpRequest) -> JsonResponse:
    ciphertext = str(_json(request).get("ciphertext", ""))
    result = apx.crypto.secret(settings.APX_DATA_SLOT).decrypt(ciphertext=ciphertext, context="vault")
    if not result.ok:
        return JsonResponse({"error": {"code": result.code}}, status=400)
    return JsonResponse({"text": result.plaintext_text()})

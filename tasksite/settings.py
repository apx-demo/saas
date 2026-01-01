"""Settings of the task site. Every secret comes through apx's Python SDK; none is in the environment or on disk.

Under `apx-launch --values sdk` the launcher keeps the service token and serves three sockets: the value channel, from
which `apx_django.conf` reads the read-mode values (SECRET_KEY, the Stripe webhook secret), the local proxy, through
which every provider call and every crypto operation goes (the launcher adds the token, and holds the crypto keys when
its token is launcher-only), and the PostgreSQL endpoint, which signs in to the database with a password only the
launcher holds. The environment carries addresses and names only.
"""

import os
from pathlib import Path

from apx_django import conf

BASE_DIR = Path(__file__).resolve().parent.parent

# Read mode: the value arrives over the launcher's value channel; ApxConfig follows a rotation without a restart.
SECRET_KEY = conf.secret_key("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "apx_django",
    "tasks",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every apx call a view makes carries its URL name as `x-apx-tag`.
    "apx_django.middleware.ApxTagMiddleware",
]

ROOT_URLCONF = "tasksite.urls"
WSGI_APPLICATION = "tasksite.wsgi.application"
TEMPLATES = []

# The database: the launcher's PostgreSQL endpoint (APX_POSTGRES_HOST set), its unix socket and no password; without
# one, the read-mode DATABASE_URL (a DSN with its password, in this process). Only conf.database() decides.
DATABASES = {"default": conf.database(url_name="DATABASE_URL", conn_max_age=60)}
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Passwords are hashed and checked by apx (the pepper and the hash's key never reach this process); users made with
# Django's own PBKDF2 move to apx at their next sign-in.
PASSWORD_HASHERS = [
    "apx_django.hashers.ApxPasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
APX_PASSWORD_SLOT = "passwords"

# Signed cookies (`set_signed_cookie`, `get_signed_cookie`) are MACed with a key apx holds.
SIGNING_BACKEND = "apx_django.signing.ApxTimestampSigner"
APX_SIGNING_SLOT = "signing"
# API tokens: JWTs signed with a key pair apx holds.
APX_JWT_SLOT = "jwt"
# Data encryption (a secret key) and a partner's raw AES format.
APX_DATA_SLOT = "data"
APX_CARDS_SLOT = "cards"

# Uploaded files live in R2; apx presigns each request with the stored key, so this process holds no storage key.
STORAGES = {
    "default": {
        "BACKEND": "apx_django.storage.ApxS3Storage",
        "OPTIONS": {
            "provider": "cloudflare-r2",
            "bucket": os.getenv("S3_BUCKET", "attachments"),
            "location": "tasks",
            "expires_in": 600,
        },
    },
    "staticfiles": {"BACKEND": "django.core.files.storage.StaticFilesStorage"},
}

# Read mode, read when a webhook arrives, so a rotated secret applies to the next delivery.
STRIPE_WEBHOOK_SECRET_NAME = "STRIPE_WEBHOOK_SECRET"
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
STRIPE_PRICE_CENTS = int(os.getenv("STRIPE_PRICE_CENTS", "900"))
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000")
RECEIPT_FROM = os.getenv("RECEIPT_FROM", "Tasks <receipts@example.com>")
ERROR_REPORT_URL = os.getenv("ERROR_REPORT_URL")
# A whole secret neither process may read (their launchers do not allow `secrets`): both self tests check the refusal.
RECEIPT_LINK_CREDENTIAL = os.getenv("RECEIPT_LINK_CREDENTIAL", "generic.lab-receipts")

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
USE_TZ = True
TIME_ZONE = "UTC"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django.request": {"level": "ERROR"}},
}

# The lab build adds tasks/lab.py (deliberate holes and the self test); the release image does not contain it.
LAB_BUILD = (BASE_DIR / "tasks" / "lab.py").exists()

# The playground build adds tasks/playground.py (planted weaknesses on fake data); no other image contains it. Its
# providers are the playground's fakes, and its search view has a connection of its own (playground/search.sql).
PLAYGROUND_BUILD = (BASE_DIR / "tasks" / "playground.py").exists()
LLM_PROVIDER = "custom-llm" if PLAYGROUND_BUILD else "openai"
PAY_PROVIDER = "custom-pay" if PLAYGROUND_BUILD else "stripe"
if PLAYGROUND_BUILD:
    DATABASES["search"] = conf.database(url_name="SEARCH_DATABASE_URL", conn_max_age=0)
    # Behind TLS the site itself speaks HTTP, so a browser's https Origin at sign-in must be named.
    CSRF_TRUSTED_ORIGINS = [PUBLIC_URL]
    if os.getenv("PLAYGROUND_DIRECT") == "1":
        # The service with nothing in front serves two pages only.
        ROOT_URLCONF = "tasks.playground_direct"

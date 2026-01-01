from django.conf import settings
from django.urls import include, path

from tasks import views

urlpatterns = [
    path("", views.index, name="index"),
    path("health", views.health, name="health"),
    path("api/tasks", views.tasks, name="tasks"),
    path("api/tasks/<int:task_id>/attachment", views.attachment, name="attachment"),
    path("api/summarize", views.summarize, name="summarize"),
    path("api/upgrade", views.upgrade, name="upgrade"),
    path("api/stripe/webhook", views.stripe_webhook, name="stripe-webhook"),
    path("api/apx", views.apx_identity, name="apx"),
    path("api/auth/csrf", views.csrf, name="auth-csrf"),
    path("api/auth/signup", views.signup, name="auth-signup"),
    path("api/auth/signin", views.signin, name="auth-signin"),
    path("api/auth/me", views.me, name="auth-me"),
    path("api/auth/token", views.token, name="auth-token"),
    path("api/auth/token/verify", views.token_verify, name="auth-token-verify"),
    path("api/auth/jwks", views.jwks, name="auth-jwks"),
    path("api/vault/encrypt", views.vault_encrypt, name="vault-encrypt"),
    path("api/vault/decrypt", views.vault_decrypt, name="vault-decrypt"),
]

if settings.LAB_BUILD:
    urlpatterns += [path("", include("tasks.lab"))]
if settings.PLAYGROUND_BUILD:
    urlpatterns += [path("", include("tasks.playground"))]

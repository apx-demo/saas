"""The whole site of the playground's service with nothing in front (PLAYGROUND_DIRECT=1): health and the visitor echo.
It is reached over plain HTTP, so it has no sign-in and none of the other pages."""

from django.urls import path

from tasks import playground

urlpatterns = [
    path("pg/health", playground.health, name="pg-health"),
    path("pg/whoami", playground.whoami, name="pg-whoami"),
]

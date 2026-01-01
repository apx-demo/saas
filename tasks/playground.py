"""The playground build's additions (PLAYGROUND=1), removed from every other image: the health page, the visitor address
echo, a staff page, and three deliberate weaknesses on fake data (README.md, Playground weaknesses). The fourth, no rate
limit on sign-in, is the site as it always is. Nothing here runs code or fetches a URL a visitor chose."""

import html
import os
import urllib.error
import urllib.request

from django.db import DatabaseError, connections
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound, JsonResponse
from django.urls import path
from django.views.decorators.http import require_GET


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True, "app": "saas"})


@require_GET
def whoami(request: HttpRequest) -> JsonResponse:
    """The visitor address the launcher decided on."""
    return JsonResponse({"ip": request.headers.get("X-Real-IP")})


@require_GET
def search(request: HttpRequest) -> JsonResponse:
    """Weakness: the search text is pasted into the SQL. The `search` connection's role may only read fake customers
    (playground/search.sql)."""
    text = request.GET.get("q", "")
    sql = f"SELECT id, name, city FROM playground.customers WHERE name ILIKE '%{text}%' ORDER BY id LIMIT 50"  # noqa: S608
    try:
        with connections["search"].cursor() as cursor:
            cursor.execute(sql)
            rows = cursor.fetchall()
    except DatabaseError as e:
        return JsonResponse({"error": str(e)}, status=500)
    return JsonResponse({"customers": [{"id": row[0], "name": row[1], "city": row[2]} for row in rows]})


# The fixed outside address the beacon reaches: a harmless public page, never one a visitor names.
BEACON_URL = "https://example.com/"


@require_GET
def beacon(request: HttpRequest) -> JsonResponse:
    """Weakness: code that phones home to an outside host on every request, as a bad dependency would. apx's egress lock
    refuses it once the service blocks unknown destinations."""
    try:
        with urllib.request.urlopen(BEACON_URL, timeout=5) as response:  # noqa: S310 - a fixed https address
            return JsonResponse({"reached": True, "status": response.status})
    except (urllib.error.URLError, OSError) as e:
        return JsonResponse({"reached": False, "error": type(e).__name__})


@require_GET
def admin(request: HttpRequest) -> HttpResponse:
    """Weakness: the admin page asks nobody who they are."""
    with connections["search"].cursor() as cursor:
        cursor.execute("SELECT id, name, city, note FROM playground.customers ORDER BY id")
        rows = cursor.fetchall()
    cells = "".join("<tr>" + "".join(f"<td>{html.escape(str(value))}</td>" for value in row) + "</tr>" for row in rows)
    return HttpResponse(f"<!doctype html><title>Admin</title><h1>Admin: customers</h1><table>{cells}</table>")


@require_GET
def staff(request: HttpRequest) -> HttpResponse:
    """The staff area. Only the launcher's staff door sets the person's headers, and it removes a visitor's own; without
    the door in front (APX_STAFF_DOOR is the port this process listens on) they are not believed."""
    door = os.getenv("APX_STAFF_DOOR")
    email = request.headers.get("X-Apx-Person-Email")
    if not door or door != os.getenv("PORT") or not email:
        return HttpResponseNotFound("Not found", content_type="text/plain")
    return HttpResponse(f"<!doctype html><title>Staff</title><h1>Staff</h1><p>Signed in as {html.escape(email)}</p>")


urlpatterns = [
    path("pg/health", health, name="pg-health"),
    path("pg/whoami", whoami, name="pg-whoami"),
    path("pg/search", search, name="pg-search"),
    path("pg/beacon", beacon, name="pg-beacon"),
    path("admin", admin, name="pg-admin"),
    path("staff", staff, name="pg-staff"),
]

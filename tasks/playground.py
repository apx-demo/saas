"""The playground build's additions (PLAYGROUND=1), removed from every other image: the health page, the visitor address
echo, a staff page, what code inside the process can reach and do (for staff), and three deliberate weaknesses on fake data (README.md, Playground weaknesses). The fourth, no rate
limit on sign-in, is the site as it always is. Nothing here runs code or fetches a URL a visitor chose."""

import html
import os
import urllib.error
import urllib.request

from django.db import DatabaseError, connections
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound, JsonResponse
from django.urls import path
from django.views.decorators.http import require_GET

from tasks import playground_damage, playground_inside, shell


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
    return HttpResponse(shell.page("Admin: customers", shell.table(("Id", "Name", "City", "Note"), rows)))


def _staff_email(request: HttpRequest) -> str | None:
    """The signed-in staff person. Only the launcher's staff door sets the person's headers, and it removes a visitor's
    own; without the door in front (APX_STAFF_DOOR is the port this process listens on) they are not believed."""
    door = os.getenv("APX_STAFF_DOOR")
    return (request.headers.get("X-Apx-Person-Email") or None) if door and door == os.getenv("PORT") else None


def _not_found() -> HttpResponse:
    return HttpResponseNotFound("Not found", content_type="text/plain")


@require_GET
def staff(request: HttpRequest) -> HttpResponse:
    """The staff area."""
    email = _staff_email(request)
    if email is None:
        return _not_found()
    return HttpResponse(shell.page("Staff", f'<p class="text-slate-600">Signed in as {html.escape(email)}</p>'))


@require_GET
def inside(request: HttpRequest) -> HttpResponse:
    """What a stranger inside this process could reach, as counts, names, digests and codes (playground_inside.py). For
    staff only, and it takes no input."""
    if _staff_email(request) is None:
        return _not_found()
    return JsonResponse(playground_inside.inside(), headers={"Cache-Control": "no-store"})


@require_GET
def refund_burst(request: HttpRequest) -> HttpResponse:
    """What a stranger inside this process could do with the app's payments access: a fixed flood of refunds at the fake
    provider (playground_damage.py), as counts and codes. For staff only, and it takes no input."""
    if _staff_email(request) is None:
        return _not_found()
    return JsonResponse(playground_damage.burst(), headers={"Cache-Control": "no-store"})


urlpatterns = [
    path("pg/health", health, name="pg-health"),
    path("pg/whoami", whoami, name="pg-whoami"),
    path("pg/search", search, name="pg-search"),
    path("pg/beacon", beacon, name="pg-beacon"),
    path("admin", admin, name="pg-admin"),
    path("staff", staff, name="pg-staff"),
    path("pg/inside", inside, name="pg-inside"),
    path("pg/refund-burst", refund_burst, name="pg-refund-burst"),
]

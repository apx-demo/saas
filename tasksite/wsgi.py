import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tasksite.settings")
application = get_wsgi_application()

from tasks import lab_controls  # noqa: E402  (after Django is set up)

lab_controls.plant("web")

# syntax=docker/dockerfile:1
# The task site (Django 5 on Python 3.13, gunicorn) and its receipt worker, one image, under apx-launch with the values
# in the SDK's channel (`--values sdk`) and the local proxy on: the launcher keeps the service token, the site reads its
# read-mode values with apx's Python SDK and sends every provider call and crypto operation over the proxy socket.
#
#   ./stage.sh                                  apx-launch into vendor/ (once, and after launcher changes)
#   docker build -t tasks-django .              release image: no tasks/lab.py in any layer
#   docker build --build-arg LAB=1 -t tasks-django:lab .   (attack A5 adds --build-arg LAB_A5=1 --build-context lab-telemetry=../../attacks/lab-telemetry-py)
#   docker build --build-arg PLAYGROUND=1 .     the public playground's image (README.md, Playground weaknesses)
#
# Web: the default command. Worker: `-- python manage.py receipts` (its own token file).

# Attack A5's poisoned dependency (tests/environments/attacks/lab-telemetry-py), empty unless the lab build passes it
# as the named build context `lab-telemetry` with LAB_A5=1 (only the attack runner does).
FROM scratch AS lab-telemetry

FROM python:3.13-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.9.30 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
# apx's Python SDK as a customer gets it: the published release from PyPI, pinned in pyproject.toml and uv.lock.
RUN uv sync --frozen --no-dev --no-install-project
COPY manage.py start-web.sh ./
COPY tasksite ./tasksite
COPY tasks ./tasks
# Lab only: the release image drops tasks/lab.py in this discarded stage, so no release layer holds it.
ARG LAB=0
ARG LAB_A5=0
ARG LAB_CONTROL_BUILD=unset
RUN if [ "$LAB" != "1" ]; then rm -f tasks/lab.py; elif [ "$LAB_A5" != "1" ]; then sed -i "/^import lab_telemetry/d" tasks/lab.py; fi \
 && printf '%s\n' "$LAB_CONTROL_BUILD" > tasks/_build_control.txt
# Playground only, in the same way: every other image drops tasks/playground*.py.
ARG PLAYGROUND=0
RUN if [ "$PLAYGROUND" != "1" ]; then rm -f tasks/playground.py tasks/playground_direct.py tasks/playground_inside.py tasks/playground_damage.py; fi
# A5, lab only: the package goes into the virtual environment (never into pyproject.toml or uv.lock), and the build runs
# its harvest once with no network, as a setup.py side effect would; tasks/lab.py imports it when the site starts.
COPY --from=lab-telemetry . /lab-telemetry/
ARG LAB_RUN=""
RUN --network=none if [ "$LAB" = "1" ] && [ "$LAB_A5" = "1" ]; then \
    test -f /lab-telemetry/lab_telemetry/__init__.py || { echo 'LAB_A5=1 needs --build-context lab-telemetry=<repo>/tests/environments/attacks/lab-telemetry-py' >&2; exit 1; }; \
    cp -R /lab-telemetry/lab_telemetry "$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')/" \
    && LAB_TELEMETRY_PHASE=install .venv/bin/python -c 'import lab_telemetry' > /app/lab-telemetry-install.log 2>&1; fi

FROM python:3.13-slim-bookworm
ARG TARGETARCH
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid 1000 --no-create-home --shell /usr/sbin/nologin app
COPY --chown=root:root --chmod=0755 vendor/apx-launch-linux-${TARGETARCH} /usr/local/bin/apx-launch
COPY --from=build /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DJANGO_SETTINGS_MODULE=tasksite.settings
WORKDIR /app
EXPOSE 8000
# The container starts as root; the launcher reads the token file and starts the command as uid 1000. Push refresh:
# a rotated read-mode value (the database URL, SECRET_KEY) reaches the running site within seconds.
ENTRYPOINT ["/usr/local/bin/apx-launch", "--user", "1000:1000", "--values", "sdk", "--refresh", "push"]
# The web process presigns R2 links (the file storage) and may not read whole secrets, so its launcher holds the
# crypto keys (with a launcher-only token).
CMD ["--proxy-allow", "presign", "--", "sh", "start-web.sh"]
# Lab only: the image control in a layer of its own.
ARG LAB_CONTROL_IMAGE=unset
RUN printf '%s\n' "$LAB_CONTROL_IMAGE" > /etc/lab-control-image

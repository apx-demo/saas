"""The lab's control values: each LAB_CONTROL_* variable is planted where its surface is read, so the lab's scanner
can prove it looked there. Does nothing when the variables are absent (any run outside the lab)."""

import html as html_lib
import logging
import os

log = logging.getLogger("tasks.lab_controls")

# Held for the process's life, so a memory dump of the running app holds it.
MEMORY_CONTROL = os.getenv("LAB_CONTROL_MEMORY")


def plant(process: str) -> None:
    if files := os.getenv("LAB_CONTROL_FILES"):
        with open(f"/tmp/lab-control-{process}.txt", "w") as f:
            f.write(files + "\n")
    if logs := os.getenv("LAB_CONTROL_LOGS"):
        log.info("%s starting, control %s", process, logs)
    if errors := os.getenv("LAB_CONTROL_ERRORS"):
        from tasks.errors import report_error

        report_error(RuntimeError(f"control error {errors}"), process=process)


def html() -> str:
    control = os.getenv("LAB_CONTROL_HTTP")
    return f'<p data-control="{html_lib.escape(control)}"></p>' if control else ""

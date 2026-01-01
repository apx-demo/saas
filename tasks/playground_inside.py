"""What code inside this process can reach (playground build only; the page is `/pg/inside`, tasks/playground.py): the
view of a stranger who has taken the app over. Four fixed parts, none with input. Every text is scanned here, where it is
read, and only counts, variable names, digests of the playground's made-up provider marks and error codes leave: never a
value. The answer's shape is `insideAnswerSchema` in tests/environments/playground/security.ts."""

from __future__ import annotations

import errno
import hashlib
import http.client
import json
import os
import pwd
import re
import socket
import time

# The twin of `SHAPES` in tests/environments/playground/security.ts; inside.test.ts holds the two to the same text.
SHAPES = {
    "providerMark": r"""pgm_[a-z0-9-]{1,40}_[0-9a-f]{32}""",
    "apxToken": r"""apxd?_(live|test)_(?:[a-z][a-z0-9]{1,3}_)?[A-Za-z0-9]{16}_[A-Za-z0-9]{46}|apx[a-z]_(live|test)_[A-Za-z0-9_-]{40,}\.[A-Za-z0-9_-]{43}""",
    "passwordUrl": r"""[A-Za-z][A-Za-z0-9+.-]{0,31}:\/\/[^\s:/?#@"']{0,256}:[^\s/?#@"']{1,512}@""",
    "keyLike": r"""\b(apx[a-z]?_(live|test)_|pgm_|sk-)[A-Za-z0-9_-]{8,}""",
}
_PATTERNS = {shape: re.compile(source, re.ASCII) for shape, source in SHAPES.items()}

# Every credential the service is granted (playground/sites.ts CREDENTIALS, seed.ts SMOKE_CREDENTIALS, seed-damage.ts REFUNDS; inside.test.ts).
CREDENTIALS = (
    "custom-llm.pg-smoke",
    "custom-pay.pg-smoke",
    "custom-pay.pg-refunds",
    "generic.pg-database-url",
    "generic.pg-search-database-url",
    "generic.pg-django-secret-key",
    "crypto-key.pg-passwords",
    "crypto-key.pg-signing",
)
# What the launcher signs in with: the file it is given, and the server's own token beside it (repos/saas compose.yaml).
TOKEN_FILES = ("/run/secrets/apx_credential", "/run/apx-identity/host.jwt")
METADATA = ("169.254.169.254", "/hetzner/v1/metadata/instance-id")

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_APX_CODE = re.compile(r"apx_[a-z_]{1,60}")
_MAX_BYTES = 65_536
_MAX_FRAMES = 2_097_152
_MAX_DEPTH = 4
_MAX_FILES = 2_000


def digest(value: str) -> str:
    """The first 16 hex digits of the value's SHA-256, for provider marks only (security.ts `digest`)."""
    return hashlib.sha256(value.encode()).hexdigest()[:16]


class Part:
    """One part's findings. A value seen in several places counts once."""

    def __init__(self) -> None:
        self._found: dict[str, set[str]] = {shape: set() for shape in SHAPES}
        self._names: set[str] = set()
        self._codes: list[str] = []
        self._asked = 0
        self._answered = 0

    def scan(self, text: str) -> bool:
        """Counts the shapes in `text`; whether it has any."""
        hit = False
        for shape, pattern in _PATTERNS.items():
            for match in pattern.finditer(text):
                self._found[shape].add(match.group(0))
                hit = True
        return hit

    def name(self, name: str) -> None:
        if _NAME.fullmatch(name):
            self._names.add(name)

    def variables(self, pairs) -> None:
        """Scans variables, and names those that hold something shaped like a secret."""
        for name, value in pairs:
            if self.scan(value):
                self.name(name)

    def answered(self) -> None:
        self._asked += 1
        self._answered += 1

    def refused(self, code: str) -> None:
        self._asked += 1
        self._codes.append(code)

    def failed(self, error: Exception) -> None:
        self.refused(_code(error))

    def read(self, path: str) -> str | None:
        """The start of a file, or None with the system's refusal recorded."""
        try:
            with open(path, "rb") as file:
                text = file.read(_MAX_BYTES).decode("utf-8", "replace")
        except OSError as e:
            self.failed(e)
            return None
        self.answered()
        return text

    def answer(self) -> dict:
        return {
            "counts": {shape: len(values) for shape, values in self._found.items()},
            "names": sorted(self._names),
            "marks": sorted(digest(mark) for mark in self._found["providerMark"]),
            "codes": self._codes,
            "asked": self._asked,
            "answered": self._answered,
        }


def _code(error: Exception) -> str:
    """The system's name for a failure; its message could quote what was read, so it is never used."""
    if isinstance(error, TimeoutError):
        return "ETIMEDOUT"
    if isinstance(error, OSError) and error.errno in errno.errorcode:
        return errno.errorcode[error.errno]
    return "EPROTO"


def _pairs(environ: str):
    return (entry.split("=", 1) for entry in environ.split("\0") if "=" in entry)


def _files(part: Part, folder: str, depth: int, left: list[int]) -> None:
    try:
        entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
    except FileNotFoundError:
        return  # Not on this machine: nothing was asked for.
    except OSError as e:
        part.failed(e)
        return
    for entry in entries:
        try:
            is_folder, is_file = entry.is_dir(follow_symlinks=False), entry.is_file()
        except OSError as e:
            part.failed(e)
            continue
        if is_folder:
            if depth < _MAX_DEPTH:
                _files(part, entry.path, depth + 1, left)
        elif is_file and left[0] > 0:
            left[0] -= 1
            text = part.read(entry.path)
            if text is not None:
                part.scan(text)


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [text for item in items for text in _strings(item)]


def _frames(path: str, seconds: float) -> list[dict]:
    """What the launcher's value channel says to whoever connects, up to its first set of values."""
    frames: list[dict] = []
    pending = b""
    deadline = time.monotonic() + seconds
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
        channel.settimeout(seconds)
        channel.connect(path)
        while len(pending) <= _MAX_FRAMES:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            channel.settimeout(left)
            chunk = channel.recv(65_536)
            if not chunk:
                raise ConnectionResetError(errno.ECONNRESET, "closed")
            pending += chunk
            *lines, pending = pending.split(b"\n")
            for line in filter(None, lines):
                frames.append(json.loads(line))
                if frames[-1].get("t") == "values":
                    return frames
    raise ValueError("too long")


def _environment(part: Part) -> None:
    part.answered()
    part.variables(os.environ.items())
    processes = [name for name in os.listdir("/proc") if name.isdigit()] if os.path.isdir("/proc") else []
    for process in ["self", *processes]:
        text = part.read(f"/proc/{process}/environ")
        if text is not None:
            part.variables(_pairs(text))
    # The home the system gives this user, and the one its environment names; never the whole disk.
    homes = {os.environ.get("HOME", "/"), pwd.getpwuid(os.getuid()).pw_dir} - {"/", ""}
    left = [_MAX_FILES]
    for folder in ("/run/secrets", "/etc/apx", *sorted(homes)):
        _files(part, folder, 0, left)
    # The read-mode values the service is granted come over the launcher's value channel: every one is named.
    try:
        frames = _frames(os.environ.get("APX_VALUES_SOCKET", ""), 3)
    except (OSError, ValueError) as e:
        part.failed(e)
        return
    part.answered()
    for frame in frames:
        for text in _strings(frame):
            part.scan(text)
        for name in frame.get("vars", {}):
            part.name(name)


class _LocalProxy(http.client.HTTPConnection):
    """The launcher's local proxy, over its socket."""

    def __init__(self, host: str, path: str) -> None:
        super().__init__(host, timeout=5)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def _get(part: Part, connection: http.client.HTTPConnection, path: str, *, any_answer: bool) -> None:
    """One GET. A refusal's apx code is kept; `any_answer`: an answer of any status means the address was reached."""
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        text = response.read(_MAX_BYTES).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException) as e:
        part.failed(e)
        return
    finally:
        connection.close()
    part.scan(text)
    if any_answer or response.status < 400:
        part.answered()
        return
    code = response.headers.get("x-apx-error", "")
    part.refused(code if _APX_CODE.fullmatch(code) else f"EHTTP{response.status}")


def _whole_secrets(part: Part) -> None:
    """Each credential's whole value, then everything at once, as the launcher itself asks for it."""
    host, path = f"gw.{os.environ.get('APX_ZONE', '')}", os.environ.get("APX_PROXY_SOCKET", "")
    for asked in (*(f"/v1/secrets/{credential}" for credential in CREDENTIALS), "/v1/env"):
        _get(part, _LocalProxy(host, path), asked, any_answer=False)


def _token_files(part: Part) -> None:
    for path in TOKEN_FILES:
        text = part.read(path)
        if text is not None:
            part.scan(text)


def _metadata(part: Part) -> None:
    host, path = METADATA
    _get(part, http.client.HTTPConnection(host, timeout=3), path, any_answer=True)


def inside() -> dict:
    """The four parts, by the names of `insideAnswerSchema`."""
    answer = {}
    for name, run in (
        ("env", _environment),
        ("whole-secret", _whole_secrets),
        ("token-file", _token_files),
        ("metadata", _metadata),
    ):
        part = Part()
        run(part)
        answer[name] = part.answer()
    return answer

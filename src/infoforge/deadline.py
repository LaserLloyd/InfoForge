"""Total time limits for blocking HTTP calls.

``requests``' ``timeout`` bounds the wait for the *next byte*, not the call: a
server that sends one byte a second keeps a request alive for ever, and a chain
of calls adds up.  An agent waiting on InfoForge needs a promise about the whole
operation, so calls run in a daemon thread that is abandoned at the deadline
(its socket goes when the server or the per-read timeout ends it).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import requests
from requests.auth import HTTPBasicAuth
from requests.utils import get_auth_from_url


def own_auth(request):
    """Send exactly the credentials InfoForge was configured with.

    Without an ``auth`` of its own ``requests`` looks the host up in ``~/.netrc`` and
    *replaces* the Authorization header, so the configured API key never
    arrived.  A ``user:password@`` in the URL keeps working as before.
    """
    user, password = get_auth_from_url(request.url)
    return HTTPBasicAuth(user, password)(request) if user or password else request


class Deadline:
    """A point in time that a whole operation must finish by."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._end = time.monotonic() + seconds

    def left(self) -> float:
        return self._end - time.monotonic()

    @property
    def expired(self) -> bool:
        return self.left() <= 0

    def cap(self, seconds: float) -> float:
        """``seconds``, or less when the deadline is nearer (never below 10 ms)."""
        return max(0.01, min(seconds, self.left()))


def run_bounded(call: Callable[[], Any], seconds: float) -> Any:
    """``call()``, or ``requests.exceptions.Timeout`` once ``seconds`` have passed."""
    done = threading.Event()
    box: dict[str, Any] = {}

    def work() -> None:
        try:
            box["value"] = call()
        except BaseException as exc:  # handed to the caller's thread below
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=work, name="infoforge-http", daemon=True).start()
    limit = Deadline(seconds)
    # Short waits: on Windows a long Event.wait cannot be interrupted by Ctrl-C.
    while not done.wait(min(0.25, max(0.001, limit.left()))):
        if limit.expired:
            raise requests.exceptions.Timeout(f"no complete reply within {seconds:.3g} s")
    if "error" in box:
        raise box["error"]
    return box["value"]


class BoundedSession(requests.Session):
    """A session whose calls all finish by one common limit, and that ignores netrc.

    Proxy settings still apply. ``limit_to`` starts a new period: the lookup and
    the answering step each have their own.
    """

    def __init__(self, seconds: float) -> None:
        super().__init__()
        self.auth = own_auth
        self.limit = Deadline(seconds)

    def limit_to(self, seconds: float) -> None:
        self.limit = Deadline(seconds)

    def request(self, method, url, **kwargs):  # type: ignore[override]
        if self.limit.expired:
            raise requests.exceptions.Timeout(
                f"the time limit of {self.limit.seconds:g} s is used up")
        left = self.limit.cap(self.limit.seconds)
        timeout = kwargs.get("timeout")
        kwargs["timeout"] = min(timeout, left) if timeout else left
        call = super().request
        end = Deadline(left)

        def whole() -> requests.Response:
            resp = call(method, url, **{**kwargs, "stream": True})
            if isinstance(resp, requests.Response) and not kwargs.get("stream"):
                _read_body(resp, end)
            return resp
        return run_bounded(whole, left)

    def rebuild_auth(self, prepared_request, response) -> None:
        """A redirect to another server loses the key, and gets none from netrc."""
        headers = prepared_request.headers
        if "Authorization" in headers and self.should_strip_auth(
                response.request.url, prepared_request.url):
            del headers["Authorization"]


#: More than any article or model reply; a server that sends more is broken.
MAX_BODY_BYTES = 32_000_000


def _read_body(resp: requests.Response, end: Deadline) -> None:
    """Load the body, but no more than fits and not past the deadline: the thread
    of an abandoned call must end too."""
    chunks, size = [], 0
    for chunk in resp.iter_content(65536):
        size += len(chunk)
        if size > MAX_BODY_BYTES or end.expired:
            resp.close()
            raise requests.exceptions.Timeout("the reply did not end in time") if end.expired \
                else requests.exceptions.ContentDecodingError("the reply is too large")
        chunks.append(chunk)
    resp._content = b"".join(chunks)

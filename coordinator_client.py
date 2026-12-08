"""Small stateless JSON client shared by the worker and the main agent."""

import http.client
import json
import math
import re
from urllib import error, parse, request


class CoordinatorError(RuntimeError):
    """Coordinator call did not return a usable response."""


class CoordinatorTransportError(CoordinatorError):
    """Network failure; the coordinator may already have processed the call."""


class CoordinatorProtocolError(CoordinatorError):
    """Expected a complete JSON response; the call may have been processed."""


class CoordinatorHTTPError(CoordinatorError):
    def __init__(self, operation, status):
        self.status = status
        super().__init__(f"Coordinator {operation} returned HTTP {status}")

    @property
    def retryable(self):
        return self.status in (408, 425, 429) or 500 <= self.status < 600


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Don't forward a bearer token or silently change POST into GET.
        return None


def _reject_constant(value):
    raise ValueError(f"Non-JSON number: {value}")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON number exceeds the supported float range")
    return number


class CoordinatorClient:
    """POST to /<operation>; callers decide which operations are safe to retry."""

    _MAX_RESPONSE = 16 * 1024 * 1024

    def __init__(self, url, token, timeout=15):
        parsed = parse.urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.query or parsed.fragment
                or any(ch.isspace() for ch in url)):
            raise ValueError("Coordinator URL must be an HTTP(S) base URL without credentials, query, or fragment")
        if parsed.port == 0:
            raise ValueError("Coordinator URL must not use port 0")
        if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]+", token):
            raise ValueError("Coordinator token must be a nonempty printable ASCII string without spaces")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Coordinator timeout must be positive and finite")
        self.url = url.rstrip("/")
        self._token = token
        self.timeout = timeout
        self._opener = request.build_opener(_NoRedirect())

    def call(self, operation, **fields):
        if not isinstance(operation, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", operation):
            raise ValueError("Invalid coordinator operation")
        payload = json.dumps(fields, allow_nan=False).encode("utf-8")
        req = request.Request(f"{self.url}/{operation}", data=payload, method="POST", headers={
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        try:
            with self._opener.open(req, timeout=self.timeout) as response:
                expected_size = response.length
                body = response.read(self._MAX_RESPONSE + 1)
        except error.HTTPError as exc:
            exc.close()
            raise CoordinatorHTTPError(operation, exc.code) from None
        except (OSError, http.client.HTTPException) as exc:
            raise CoordinatorTransportError(f"Coordinator {operation} transport error: {exc}") from exc
        if len(body) > self._MAX_RESPONSE:
            raise CoordinatorProtocolError(f"Coordinator {operation} response exceeded the size limit")
        if expected_size is not None and len(body) != expected_size:
            raise CoordinatorTransportError(f"Coordinator {operation} closed before sending the complete response")
        try:
            return json.loads(body.decode("utf-8"), parse_constant=_reject_constant, parse_float=_finite_float)
        except (ValueError, RecursionError) as exc:
            raise CoordinatorProtocolError(f"Coordinator {operation} returned invalid JSON") from exc

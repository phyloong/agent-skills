#!/usr/bin/env python3
"""Cangjie Issue Hub core library: enums, validation, request building, token resolution, and error parsing.

Uses Python standard library only. Pure functions perform no I/O; network I/O
occurs only in default_transport, and tests stay offline by injecting a
transport callable. Token values enter Authorization headers only inside
HubClient, and all outputs (dry-run, errors, diagnostics) pass through
redact_headers.
"""

from __future__ import annotations

import datetime
import gzip
import http.client
import json
import math
import mimetypes
import os
import posixpath
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

VERSION = "0.3.0"  # Matches OpenAPI info.version
DEFAULT_BASE_URL = "https://cangjie-issue-hub.99se.cn"
BASE_URL_ENV = "CANGJIE_ISSUE_HUB_URL"
DEFAULT_TOKEN_ENVS = ("CANGJIE_ISSUE_HUB_TOKEN", "ISSUE_HUB_TOKEN", "CIH_TOKEN")

# ---------------------------------------------------------------- enums
# Derived from OpenAPI 0.3.0; keep in sync with references/enums-and-schemas.md.

PROJECTS = ("cangjie", "bscangjie")

COMPONENTS = (
    "frontend_codegen", "frontend_sema_chir", "frontend_macro_parse",
    "backend_llvm", "runtime", "stdlib", "toolchain", "ide_plugin", "cjmp",
    "interop", "st_petersburg", "arkts_interop", "arkui", "system_api",
    "unassigned",
)
# Split issue (NewIssue.component) omits arkts_interop / arkui / system_api
SPLIT_COMPONENTS = tuple(
    c for c in COMPONENTS if c not in ("arkts_interop", "arkui", "system_api")
)

NATURES = (
    "unclassified", "not_an_issue", "functional_defect", "security_issue",
    "suspected_security", "deferred_resolution",
)
SEVERITIES = ("critical", "high", "medium", "low", "info")
SEVERITY_FILTERS = SEVERITIES + ("unrated",)  # Only list/export filters accept unrated
STATUSES = ("pending_analysis", "pending_fix", "in_progress", "fixed", "no_fix_required")
HANDLING_SUGGESTIONS = ("change_code", "change_docs", "change_rn")
HANDLING_SUGGESTION_FILTERS = HANDLING_SUGGESTIONS + ("unset",)
RN_APPROVAL_FILTERS = ("pending", "approved", "rejected", "none")
CLOSURE_REVIEWS = ("thorough", "incomplete", "rejected")
CLOSURE_REVIEW_FILTERS = CLOSURE_REVIEWS + ("unset",)
SORTS = ("created_at", "updated_at", "issue_no", "title", "report_count", "has_poc")
ORDERS = ("asc", "desc")
# Live-probed: OpenAPI 0.3.0 has no enum, but server rejects 1/5/10/25/30/200 with 422
PAGE_SIZES = (20, 50, 100)
TIMEZONES = ("UTC", "Asia/Shanghai")
DECISIONS = ("approve", "reject")

REPOSITORIES = (
    "cangjie_compiler", "cangjie_runtime", "cangjie_stdx", "cangjie_tools",
    "llvm-project", "vscode_cangjie", "cangjie_debug_adapter",
    "cangjie_deveco_plugins", "arkcompiler_cangjie_ark_interop",
    "arkui_arkui_cangjie_wrapper", "ability_ability_cangjie_wrapper",
    "accesscontrol_accesscontrol_cangjie_wrapper",
    "applications_applications_cangjie_wrapper",
    "arkweb_arkweb_cangjie_wrapper", "bundlemanager_bundlemanager_cangjie_wrapper",
    "communication_communication_cangjie_wrapper",
    "connectivity_connectivity_cangjie_wrapper",
    "distributeddatamgr_distributeddatamgr_cangjie_wrapper",
    "filemanagement_filemanagement_cangjie_wrapper",
    "global_global_cangjie_wrapper", "graphic_graphic_cangjie_wrapper",
    "hiviewdfx_hiviewdfx_cangjie_wrapper", "location_location_cangjie_wrapper",
    "multimedia_multimedia_cangjie_wrapper", "netmanager_netmanager_cangjie_wrapper",
    "notification_notification_cangjie_wrapper", "powermgr_powermgr_cangjie_wrapper",
    "request_request_cangjie_wrapper", "security_security_cangjie_wrapper",
    "sensors_sensors_cangjie_wrapper", "startup_startup_cangjie_wrapper",
    "telephony_telephony_cangjie_wrapper", "testfwk_testfwk_cangjie_wrapper",
    "time_time_cangjie_wrapper", "window_window_cangjie_wrapper",
)

# ---------------------------------------------------------------- validation


class UsageError(ValueError):
    """Input rejected locally before sending any network request."""


_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def validate_uuid(value: str, name: str = "id") -> str:
    if not isinstance(value, str) or not _UUID_RE.match(value.strip()):
        raise UsageError(f"{name} is not a valid UUID: {value!r}")
    return value.strip().lower()


def validate_sha256(value: str, name: str = "sha256") -> str:
    if not isinstance(value, str) or not _SHA256_RE.match(value.strip()):
        raise UsageError(f"{name} must be a 64-character hex SHA-256 digest")
    return value.strip().lower()


def validate_date(value: str, name: str = "date") -> str:
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        raise UsageError(f"{name} must use YYYY-MM-DD format: {value!r}")
    try:
        datetime.date.fromisoformat(value.strip())
    except ValueError:
        raise UsageError(f"{name} is not a valid calendar date: {value!r}")
    return value.strip()


def validate_choice(value: str, choices: Sequence[str], name: str = "value") -> str:
    if value not in choices:
        raise UsageError(f"{name} must be one of {'|'.join(choices)}, got {value!r}")
    return value


def validate_env_name(value: str) -> str:
    """Accept only an environment variable name; never echo invalid input to avoid leaking tokens."""
    if not isinstance(value, str) or not _ENV_NAME_RE.match(value):
        raise UsageError(
            "--token-env accepts an environment variable name (letters, digits, underscore), not a token value"
        )
    return value


def build_query_params(params: Any) -> List[Tuple[str, str]]:
    """Flatten query parameters: skip None, format bool as true/false, repeat list/tuple keys."""
    items = params.items() if isinstance(params, Mapping) else (params or [])
    out: List[Tuple[str, str]] = []
    for key, value in items:
        if value is None:
            continue
        values = value if isinstance(value, (list, tuple)) else [value]
        for v in values:
            if v is None:
                continue
            if isinstance(v, bool):
                out.append((key, "true" if v else "false"))
            else:
                out.append((key, str(v)))
    return out


def encode_multipart_file(
    field_name: str, filename: str, data: bytes, content_type: Optional[str] = None
) -> Tuple[bytes, str]:
    """Encode a single-file multipart/form-data body and return (body, Content-Type)."""
    if (
        not isinstance(field_name, str)
        or not field_name
        or any(ch in field_name for ch in ('"', "\r", "\n"))
    ):
        raise UsageError("multipart field_name cannot be empty or contain quotes or newlines")
    boundary = "----cihboundary" + uuid.uuid4().hex
    ctype = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    safe_name = filename.replace('"', "%22").replace("\r", "").replace("\n", "")
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    return head + data + tail, f"multipart/form-data; boundary={boundary}"


# ---------------------------------------------------------------- token


def resolve_token(
    token_env: Optional[str] = None, environ: Optional[Mapping[str, str]] = None
) -> Tuple[Optional[str], Optional[str]]:
    """Return (env_name, token_value). If token_env is given but unset, return (env_name, None)."""
    env = os.environ if environ is None else environ
    if token_env:
        validate_env_name(token_env)
        value = (env.get(token_env) or "").strip()
        return token_env, (value or None)
    for name in DEFAULT_TOKEN_ENVS:
        value = (env.get(name) or "").strip()
        if value:
            return name, value
    return None, None


def no_token_message(token_env: Optional[str] = None) -> str:
    if token_env:
        return "Specified --token-env variable is unset or empty; export/set it in the current shell first."
    return (
        "No token found: set one of "
        + " / ".join(DEFAULT_TOKEN_ENVS)
        + ", or pass --token-env <ENV_NAME> (variable name only, not the token value)."
    )


def redact_headers(headers: Mapping[str, str]) -> Dict[str, str]:
    out = {}
    for k, v in headers.items():
        out[k] = "Bearer ***" if k.lower() == "authorization" else v
    return out


# ---------------------------------------------------------------- errors


class HubError(Exception):
    """Server ArchiveErrorResponse or network error. status == 0 means no HTTP response was received."""

    def __init__(
        self, status: int, code: str = "", message: str = "", *,
        location: Optional[Sequence[Any]] = None, errors: Optional[Any] = None,
        merged_into_id: Optional[str] = None, limit_bytes: Optional[int] = None,
        hint: str = "",
    ):
        self.status = status
        self.code = code
        self.message = message
        self.location = list(location or [])
        self.errors = errors
        self.merged_into_id = merged_into_id
        self.limit_bytes = limit_bytes
        self.hint = hint
        super().__init__(self.format())

    @property
    def exit_code(self) -> int:
        return 3 if self.status == 0 else 1

    def format(self) -> str:
        head = f"HTTP {self.status}" if self.status else "Network error"
        if self.code:
            head += f" [{self.code}]"
        lines = [f"{head}: {self.message}".rstrip(": ")]
        if self.location:
            lines.append("  Location: " + ".".join(str(x) for x in self.location))
        if self.errors:
            lines.append("  Details: " + json.dumps(self.errors, ensure_ascii=False)[:800])
        if self.merged_into_id:
            lines.append(f"  merged_into_id: {self.merged_into_id}")
        if self.limit_bytes:
            lines.append(f"  limit_bytes: {self.limit_bytes}")
        if self.hint:
            lines.append("  Hint: " + self.hint)
        return "\n".join(lines)


def error_hint(
    status: int, merged_into_id: Optional[str], limit_bytes: Optional[int], code: str = ""
) -> str:
    if status == 401:
        return "Token missing, expired, or revoked; run probe-token to check variable name and validity."
    if status == 403:
        if code == "browser_required":
            return (
                "This endpoint requires a browser session and does not accept personal tokens "
                "or source credentials; perform this action in the web UI."
            )
        return "Permission denied: insufficient role or credential scope for this endpoint (admin endpoints require admin)."
    if status == 404:
        return "Resource not found, or not visible to the current token."
    if status == 409:
        if merged_into_id:
            return f"This issue was merged into {merged_into_id}; use the target issue instead."
        return "Conflict (usually stale row_version): fetch the latest data before editing; do not retry blindly."
    if status == 413:
        return f"Payload exceeds server limit{(' (%s bytes)' % limit_bytes) if limit_bytes else ''}."
    if status == 422:
        return "Validation failed: check Location/Details and fix the fields before retrying."
    if status in (502, 503):
        return (
            "Upstream or service temporarily unavailable; retry later. "
            "For writes, run issue-get first to verify whether the change took effect."
        )
    return ""


def parse_archive_error(status: int, body: bytes) -> HubError:
    text = body.decode("utf-8", errors="replace") if body else ""
    data: Any = None
    try:
        data = json.loads(text) if text.strip() else None
    except ValueError:
        data = None
    if isinstance(data, dict) and ("code" in data or "message" in data):
        merged = data.get("merged_into_id")
        limit = data.get("limit_bytes")
        code = str(data.get("code") or "")
        return HubError(
            status, code, str(data.get("message") or ""),
            location=data.get("location") or [], errors=data.get("errors"),
            merged_into_id=merged, limit_bytes=limit,
            hint=error_hint(status, merged, limit, code),
        )
    if isinstance(data, dict) and "detail" in data:
        message = json.dumps(data["detail"], ensure_ascii=False)[:500]
    else:
        message = text.strip()[:300] or "(empty response body)"
    return HubError(status, "", message, hint=error_hint(status, None, None))


# ---------------------------------------------------------------- client


class RequestSpec:
    __slots__ = ("method", "url", "headers", "body", "json_body", "multipart_info")

    def __init__(self, method, url, headers, body, json_body, multipart_info):
        self.method = method
        self.url = url
        self.headers = headers
        self.body = body
        self.json_body = json_body
        self.multipart_info = multipart_info


class Response:
    def __init__(self, status: int, headers: Dict[str, str], body: bytes):
        self.status = status
        self.headers = headers
        self.body = body

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    def json(self) -> Any:
        if not self.body.strip():
            return None
        return json.loads(self.body.decode("utf-8"))


Transport = Callable[[RequestSpec, float], Tuple[int, Dict[str, str], bytes]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not follow redirects: return 3xx intact and never forward Authorization to another host."""

    def redirect_request(self, *args, **kwargs):  # noqa: D401
        return None


def _is_transient_tls_error(err: BaseException) -> bool:
    """Detect transient connect/TLS handshake failures; never retry cert verification errors."""
    if isinstance(err, ssl.SSLCertVerificationError):
        return False
    if isinstance(err, (TimeoutError, socket.timeout, ssl.SSLEOFError,
                        ConnectionResetError, ConnectionAbortedError)):
        return True
    if isinstance(err, ssl.SSLError):
        msg = str(err).lower()
        return any(tok in msg for tok in ("timed out", "timeout", "handshake", "eof", "reset"))
    return False


class _RetryingHTTPSConnection(http.client.HTTPSConnection):
    """Retry only during TCP connect and TLS handshake (before any HTTP request bytes are sent).

    Cloudflare edge nodes occasionally stall TLS handshakes; cap each handshake at 8s
    and attempt up to 3 connects (safe for GET/POST/PATCH/DELETE), then restore timeout.
    """

    CONNECT_ATTEMPTS = 3
    HANDSHAKE_TIMEOUT = 8.0
    RETRY_DELAY = 0.2

    def connect(self) -> None:
        orig_timeout = self.timeout
        if isinstance(orig_timeout, (int, float)) and orig_timeout > 0:
            handshake_timeout = min(float(orig_timeout), self.HANDSHAKE_TIMEOUT)
        else:
            handshake_timeout = self.HANDSHAKE_TIMEOUT
        last_err: Optional[BaseException] = None
        for attempt in range(self.CONNECT_ATTEMPTS):
            self.timeout = handshake_timeout
            try:
                super().connect()
            except BaseException as err:
                sock = getattr(self, "sock", None)
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                    self.sock = None
                self.timeout = orig_timeout
                if attempt + 1 >= self.CONNECT_ATTEMPTS or not _is_transient_tls_error(err):
                    raise
                last_err = err
                time.sleep(self.RETRY_DELAY * (attempt + 1))
            else:
                self.timeout = orig_timeout
                sock = getattr(self, "sock", None)
                if sock is not None:
                    sock.settimeout(orig_timeout)
                return
        if last_err is not None:
            raise last_err


class _RetryingHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_RetryingHTTPSConnection, req, context=self._context)


def _is_cert_error(err: BaseException) -> bool:
    if isinstance(err, ssl.SSLCertVerificationError):
        return True
    return isinstance(err, urllib.error.URLError) and isinstance(
        err.reason, ssl.SSLCertVerificationError
    )


def _decode_body(headers: Dict[str, str], body: bytes) -> Tuple[Dict[str, str], bytes]:
    if headers.get("content-encoding", "").strip().lower() == "gzip" and body:
        body = gzip.decompress(body)
        headers = {k: v for k, v in headers.items() if k != "content-encoding"}
    return headers, body


def default_transport(spec: RequestSpec, timeout: float):
    req_headers = dict(spec.headers)
    if not any(k.lower() == "accept-encoding" for k in req_headers):
        req_headers["Accept-Encoding"] = "gzip"
    req = urllib.request.Request(
        spec.url, data=spec.body, method=spec.method, headers=req_headers
    )
    opener = urllib.request.build_opener(_NoRedirect, _RetryingHTTPSHandler)
    max_attempts = 3 if spec.method == "GET" else 1
    for attempt in range(max_attempts):
        try:
            with opener.open(req, timeout=timeout) as resp:
                headers = {k.lower(): v for k, v in resp.headers.items()}
                body = resp.read()
                headers, body = _decode_body(headers, body)
                return resp.status, headers, body
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
                headers = {k.lower(): v for k, v in e.headers.items()}
            finally:
                e.close()
            headers, body = _decode_body(headers, body)
            return e.code, headers, body
        except urllib.error.URLError:
            raise
        except (
            http.client.HTTPException,
            EOFError,
            ConnectionResetError,
            ConnectionAbortedError,
            BrokenPipeError,
            TimeoutError,
            ssl.SSLEOFError,
        ) as e:
            if _is_cert_error(e) or attempt + 1 >= max_attempts:
                raise
            time.sleep(0.3 * (attempt + 1))


def _check_base_url(url: str) -> str:
    url = url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise UsageError("base URL must use https (http://localhost is allowed for local debugging)")
    if not parsed.netloc:
        raise UsageError("base URL is missing a host")
    return url


class HubClient:
    def __init__(
        self, base_url: str = DEFAULT_BASE_URL, token: Optional[str] = None,
        token_env: Optional[str] = None, timeout: float = 30.0,
        transport: Optional[Transport] = None,
    ):
        self.base_url = _check_base_url(base_url)
        if token is not None and re.search(r"[\r\n\x00]", token):
            raise UsageError("token contains newline or control characters; check the environment variable")
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise UsageError("timeout must be a finite positive number")
        self.token = token
        self.token_env = token_env
        self.timeout = float(timeout)
        self._transport = transport or default_transport

    def with_token(
        self, token: Optional[str], token_env: Optional[str] = None
    ) -> "HubClient":
        return HubClient(self.base_url, token, token_env, self.timeout, self._transport)

    def build_request(
        self, method: str, path: str, *, params: Any = None, json_body: Any = None,
        multipart: Optional[Tuple[str, str, bytes, Optional[str]]] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> RequestSpec:
        if (
            not isinstance(path, str)
            or not path
            or "://" in path
            or "?" in path
            or "#" in path
            or re.search(r"[\s\x00-\x1f\x7f]", path)
            or ".." in path.split("/")
            or not path.startswith("/api/")
            or not posixpath.normpath(path).startswith("/api/")
        ):
            raise UsageError(
                "path must start with /api/ and contain no query, fragment, whitespace, control characters, or .. segments"
            )
        if json_body is not None and multipart is not None:
            raise UsageError("json_body and multipart cannot be used together")
        url = self.base_url + path
        pairs = build_query_params(params)
        if pairs:
            url += "?" + urllib.parse.urlencode(pairs)
        hdrs: Dict[str, str] = {
            "Accept": "application/json, */*;q=0.8",
            "User-Agent": f"cangjie-issue-hub-skill/{VERSION}",
        }
        if self.token:
            hdrs["Authorization"] = "Bearer " + self.token
        body: Optional[bytes] = None
        info = None
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        elif multipart is not None:
            field, filename, data, ctype = multipart
            body, hdrs["Content-Type"] = encode_multipart_file(field, filename, data, ctype)
            info = {"field": field, "filename": filename, "bytes": len(data)}
        for k, v in (headers or {}).items():
            if k.lower() == "authorization":
                raise UsageError("cannot override Authorization header; tokens come only from environment variables")
            hdrs[k] = v
        return RequestSpec(method.upper(), url, hdrs, body, json_body, info)

    def send(self, method: str, path: str, **kw) -> Response:
        """Send a request and return Response; HTTP errors are returned, network errors raise HubError(status=0)."""
        if not self.token:
            raise UsageError(no_token_message(self.token_env))
        spec = self.build_request(method, path, **kw)
        try:
            status, headers, body = self._transport(spec, self.timeout)
        except urllib.error.URLError as e:
            raise HubError(
                0, "network_error", str(e.reason),
                hint="Check network connectivity, proxy settings, and base URL.",
            )
        except (http.client.HTTPException, EOFError) as e:
            if spec.method != "GET":
                hint = (
                    "Connection dropped during response transfer; for writes, check issue-get "
                    "or list endpoints to verify whether the change took effect before retrying."
                )
            else:
                hint = "Check network connectivity, proxy settings, and base URL."
            raise HubError(0, "network_error", f"{type(e).__name__}: {e}", hint=hint)
        except (OSError, TimeoutError) as e:
            raise HubError(
                0, "network_error", f"{type(e).__name__}: {e}",
                hint="Check network connectivity, proxy settings, and base URL.",
            )
        return Response(status, headers, body)

    def call(self, method: str, path: str, **kw) -> Response:
        """Like send(), but raise HubError on 4xx/5xx; 3xx responses are returned as-is."""
        resp = self.send(method, path, **kw)
        if resp.status >= 400:
            raise parse_archive_error(resp.status, resp.body)
        return resp


def describe_request(spec: RequestSpec) -> Dict[str, Any]:
    """Build dry-run output with Authorization redacted."""
    out: Dict[str, Any] = {
        "method": spec.method, "url": spec.url,
        "headers": redact_headers(spec.headers),
    }
    if spec.json_body is not None:
        out["json"] = spec.json_body
    if spec.multipart_info:
        out["multipart"] = spec.multipart_info
    return out


# ---------------------------------------------------------------- probe


def _identity(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    src = data.get("user") if isinstance(data.get("user"), dict) else data
    parts = [
        f"{k}={src[k]}" for k in ("username", "display_name", "role", "account_status")
        if isinstance(src.get(k), (str, int))
    ]
    return ", ".join(parts)


def probe_token(cli: HubClient) -> Tuple[int, str]:
    """Return (code, message): 0 valid / 1 rejected / 2 unset / 3 inconclusive. Never includes token value."""
    name = cli.token_env or "(none)"
    if not cli.token:
        return 2, no_token_message(cli.token_env)
    try:
        first = cli.send("GET", "/api/v1/auth/session")
    except HubError as e:
        return 3, f"{name}: probe failed ({e.message}); unable to determine token validity."
    if first.status == 200:
        try:
            who = _identity(first.json())
        except ValueError:
            who = ""
        return 0, f"{name}: valid" + (f" ({who})" if who else "")
    if first.status in (401, 403):
        try:
            second = cli.send("GET", "/api/v1/projects")
        except HubError as e:
            return 3, f"{name}: probe failed ({e.message}); unable to determine token validity."
        if second.status == 200:
            return 0, (
                f"{name}: valid (/projects check passed; /auth/session returned HTTP {first.status}, "
                "which is expected for personal tokens and source credentials; "
                "endpoint permissions still depend on role/scopes)"
            )
        if second.status in (401, 403):
            return 1, f"{name}: invalid (HTTP {second.status})"
        return 3, f"{name}: inconclusive (HTTP {second.status}); retry later."
    return 3, f"{name}: inconclusive (HTTP {first.status}, non-auth error); retry later."

#!/usr/bin/env python3
"""Cangjie Issue Hub CLI. Uses Python standard library only.

Tokens are read only from environment variables (see client.resolve_token) and
never appear in command lines, logs, or outputs. This file is the single
command-to-endpoint map; references/api-reference.md is its human-readable copy.

Exit codes: 0 success / 1 server error or contract mismatch / 2 usage or config error / 3 network error.
For probe-token exit codes (0/1/2/3), see probe-token --help.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Any, Callable, Dict, List, Optional

import client as C

# ---------------------------------------------------------------- arg types


def _wrap(fn: Callable[[str], Any]) -> Callable[[str], Any]:
    def conv(value: str) -> Any:
        try:
            return fn(value)
        except C.UsageError as e:
            raise argparse.ArgumentTypeError(str(e))
    return conv


def read_text_arg(value: str) -> str:
    """Multi-line text arg: @path reads a UTF-8 file; @@ prefix means literal @."""
    if value.startswith("@@"):
        return value[1:]
    if value.startswith("@"):
        path = value[1:]
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except OSError as e:
            raise argparse.ArgumentTypeError(f"cannot read {path}: {e.strerror or e}")
        except UnicodeDecodeError:
            raise argparse.ArgumentTypeError(f"{path} is not valid UTF-8 text")
    return value


def _check_len(text: str, lo: int, hi: Optional[int]) -> str:
    if len(text) < lo or (hi is not None and len(text) > hi):
        bound = f"{lo}..{hi}" if hi is not None else f">= {lo}"
        raise argparse.ArgumentTypeError(f"length must be {bound} chars (got {len(text)})")
    return text


def t_file_text(lo: int = 0, hi: Optional[int] = None) -> Callable[[str], str]:
    def conv(value: str) -> str:
        return _check_len(read_text_arg(value), lo, hi)
    return conv


t_text = t_file_text


def t_plain_text(lo: int = 0, hi: Optional[int] = None) -> Callable[[str], str]:
    def conv(value: str) -> str:
        return _check_len(value, lo, hi)
    return conv


def t_plain_line(lo: int = 0, hi: Optional[int] = None) -> Callable[[str], str]:
    def conv(value: str) -> str:
        _check_len(value, lo, hi)
        if "\r" in value or "\n" in value:
            raise argparse.ArgumentTypeError("newlines are not allowed")
        return value
    return conv


def t_int(lo: int, hi: Optional[int]) -> Callable[[str], int]:
    def conv(value: str) -> int:
        try:
            n = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("expected an integer")
        if n < lo or (hi is not None and n > hi):
            if hi is None:
                raise argparse.ArgumentTypeError(f"must be >= {lo}")
            raise argparse.ArgumentTypeError(f"must be in {lo}..{hi}")
        return n
    return conv


def t_timeout(value: str) -> float:
    try:
        v = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("timeout must be a finite positive number")
    if not math.isfinite(v) or v <= 0:
        raise argparse.ArgumentTypeError("timeout must be a finite positive number")
    return v


def t_bool(value: str) -> bool:
    s = value.strip().lower()
    if s in ("true", "1", "yes", "y"):
        return True
    if s in ("false", "0", "no", "n"):
        return False
    raise argparse.ArgumentTypeError("expected true/false")


t_uuid = _wrap(lambda v: C.validate_uuid(v))
t_date = _wrap(lambda v: C.validate_date(v))
t_sha256 = _wrap(lambda v: C.validate_sha256(v))
t_posint = t_int(1, None)


def t_assignee_filter(value: str) -> str:
    return "unassigned" if value == "unassigned" else _wrap(C.validate_uuid)(value)


def t_versioned(value: str) -> Dict[str, Any]:
    """<uuid>:<row_version>"""
    head, sep, tail = value.rpartition(":")
    if not sep:
        raise argparse.ArgumentTypeError("expected <issue_id>:<row_version>")
    return {"issue_id": t_uuid(head), "row_version": t_posint(tail)}


def make_type(kind: str, extra: Any) -> Callable[[str], Any]:
    if kind == "text":
        return t_file_text(*extra)
    if kind == "plain_text":
        return t_plain_text(*extra)
    if kind == "plain_line":
        return t_plain_line(*extra)
    if kind == "bool":
        return t_bool
    if kind == "date":
        return t_date
    if kind == "uuid":
        return t_uuid
    raise ValueError(kind)


# ---------------------------------------------------------------- plumbing


def A(*names: str, **kw: Any):
    return names, kw


class ResponseContractError(Exception):
    """Server response did not match the expected OpenAPI 0.3.0 contract."""


class Action:
    """Pending HTTP call shared by dry-run and live execution."""

    def __init__(self, method, path, *, params=None, body=None, multipart=None,
                 headers=None, binary=False, post=None):
        self.method = method
        self.path = path
        self.params = params
        self.body = body
        self.multipart = multipart
        self.headers = headers
        self.binary = binary
        self.post = post


class Command:
    def __init__(self, name, help_, fn, args):
        self.name, self.help, self.fn, self.args = name, help_, fn, args


COMMANDS: Dict[str, Command] = {}
DRY = A("--dry-run", action="store_true", help="Print the planned request (Authorization redacted) without sending")
OUT = A("--out", required=True, metavar="PATH", help="Save response body to PATH")
OVERWRITE = A("--overwrite", action="store_true", help="Allow overwriting an existing --out file")


def cmd(name: str, help_: str, args=(), write: bool = False):
    def deco(fn):
        COMMANDS[name] = Command(name, help_, fn, list(args) + ([DRY] if write else []))
        return fn
    return deco


def opt(a: argparse.Namespace, name: str, default: Any = None) -> Any:
    return getattr(a, name, default)


def mask_tokens(obj: Any, reveal: bool) -> Any:
    """Mask one-time issued token fields by default so they do not enter terminal/chat logs."""
    if reveal:
        return obj
    if isinstance(obj, dict):
        return {k: ("***" if k == "token" and isinstance(v, str) else mask_tokens(v, reveal))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask_tokens(x, reveal) for x in obj]
    return obj


def has_token_field(obj: Any) -> bool:
    if isinstance(obj, dict):
        return any(k == "token" and isinstance(v, str) for k, v in obj.items()) or any(
            has_token_field(v) for v in obj.values())
    if isinstance(obj, list):
        return any(has_token_field(x) for x in obj)
    return False


def emit(a, data: Any, table: Optional[Callable[[Any], str]] = None) -> None:
    reveal = bool(opt(a, "reveal_token", False))
    if has_token_field(data) and not reveal:
        print(
            "# Response contains one-time token field(s), masked as ***; "
            "pass --reveal-token (request only) to display.",
            file=sys.stderr,
        )
    data = mask_tokens(data, reveal)
    if table and not opt(a, "json", False):
        print(table(data))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def check_out_overwrite(a) -> None:
    out_path = opt(a, "out")
    if out_path and os.path.exists(out_path) and not opt(a, "overwrite", False):
        raise C.UsageError(f"{out_path} already exists; pass --overwrite to replace it")


def save_binary(a, resp: C.Response) -> int:
    path = a.out
    if os.path.exists(path) and not opt(a, "overwrite", False):
        raise C.UsageError(f"{path} already exists; pass --overwrite to replace it")
    parent = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(parent, exist_ok=True)
        with open(path, "wb") as f:
            f.write(resp.body)
    except OSError as e:
        raise C.UsageError(f"Failed to write {path}: {e.strerror or e}")
    print(json.dumps({"saved": path, "bytes": len(resp.body), "content_type": resp.content_type},
                     ensure_ascii=False))
    return 0


def execute(a, cli: C.HubClient, act: Action) -> int:
    kw = dict(params=act.params, json_body=act.body, multipart=act.multipart, headers=act.headers)
    if opt(a, "dry_run", False):
        spec = cli.build_request(act.method, act.path, **kw)
        print(json.dumps(C.describe_request(spec), ensure_ascii=False, indent=2))
        print("# dry-run: request not sent", file=sys.stderr)
        return 0
    is_binary = act.binary or bool(opt(a, "out"))
    if is_binary:
        check_out_overwrite(a)
    resp = cli.call(act.method, act.path, **kw)
    if 300 <= resp.status < 400:
        emit(a, {"status": resp.status, "location": resp.headers.get("location")})
        return 0
    if is_binary:
        return save_binary(a, resp)
    if not resp.body.strip():
        emit(a, {"status": resp.status})
        return 0
    try:
        data = resp.json()
    except ValueError:
        emit(a, {"status": resp.status, "content_type": resp.content_type,
                 "bytes": len(resp.body), "hint": "Non-JSON response; pass --out to save"})
        return 0
    emit(a, data)
    if act.post:
        act.post(data)
    return 0


def warn_sync_failures(data: Any) -> None:
    fails = data.get("gitcode_sync_failures") if isinstance(data, dict) else None
    if fails:
        print("Warning: local changes were saved, but GitCode assignee sync failed:", file=sys.stderr)
        for f in fails:
            print(f"  #{f.get('issue_no')} {f.get('issue_url')} code={f.get('code')}", file=sys.stderr)
        print("  Run issue-assign-sync <issue_id> to retry sync; do not resubmit the edit.", file=sys.stderr)


def load_json_object(path: str) -> Dict[str, Any]:
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except OSError as e:
        raise C.UsageError(f"cannot read {path}: {e.strerror or e}")
    except ValueError as e:
        raise C.UsageError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise C.UsageError(f"{path} top-level value must be a JSON object")
    return data


def read_file_bytes(path: str) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise C.UsageError(f"cannot read {path}: {e.strerror or e}")


def _zip_part(a):
    return ("file", os.path.basename(a.file), read_file_bytes(a.file), "application/zip")


VERSION_ARGS = [
    A("--row-version", type=t_posint, default=None, help="Current row_version (recommended: read via issue-get first)"),
    A("--fetch-version", action="store_true", help="GET latest row_version at runtime (weakens optimistic locking)"),
]


def resolve_version(a, cli: C.HubClient, issue_id: str) -> Any:
    if a.row_version is not None and a.fetch_version:
        raise C.UsageError("--row-version and --fetch-version are mutually exclusive")
    if a.row_version is not None:
        return a.row_version
    if not a.fetch_version:
        raise C.UsageError("--row-version <n> (or --fetch-version) is required")
    if opt(a, "dry_run", False):
        return "<run-time: GET issue.row_version>"
    resp = cli.call("GET", f"/api/v1/issues/{issue_id}")
    try:
        data = resp.json()
        if not isinstance(data, dict):
            raise TypeError("expected JSON object")
        return int(data["row_version"])
    except (ValueError, KeyError, TypeError) as e:
        raise ResponseContractError(
            f"invalid issue payload for row_version ({type(e).__name__}: {e})"
        ) from e


def issue_path(issue_id: str, suffix: str = "") -> str:
    return f"/api/v1/issues/{issue_id}{suffix}"


# ---------------------------------------------------------------- field tables

# (json_key, kind, extra). kind: text/plain_text/plain_line/bool/date/uuid/choice
EDIT_FIELDS = (
    ("title", "plain_text", (1, 256)),
    ("description_md", "text", (1, 65536)),
    ("component", "choice", C.COMPONENTS),
    ("nature", "choice", C.NATURES),
    ("status", "choice", C.STATUSES),
    ("severity", "choice", C.SEVERITIES),
    ("handling_suggestion", "choice", C.HANDLING_SUGGESTIONS),
    ("submodule", "plain_line", (1, 128)),
    ("planned_resolution_date", "date", None),
    ("assignee_id", "uuid", None),
    ("gitcode_issue_url", "plain_text", (1, 480)),
    ("expected_behavior", "text", (0, 16384)),
    ("actual_behavior", "text", (0, 16384)),
    ("analysis_md", "text", (0, 65536)),
    ("note_body", "text", (1, 4000)),
    ("is_synced", "bool", None),
    ("compatibility_blocked", "bool", None),
    ("has_poc", "bool", None),
)
BULK_KEYS = ("submodule", "planned_resolution_date", "component", "nature", "status",
             "compatibility_blocked", "assignee_id")
BULK_FIELDS = tuple(f for f in EDIT_FIELDS if f[0] in BULK_KEYS)


def field_args(fields) -> List[Any]:
    out = []
    for key, kind, extra in fields:
        kw: Dict[str, Any] = {"dest": key, "default": None, "help": f"Field {key}"}
        if kind == "choice":
            kw["choices"] = extra
        else:
            kw["type"] = make_type(kind, extra)
        out.append(A("--" + key.replace("_", "-"), **kw))
    return out


def null_args(fields) -> List[Any]:
    keys = [f[0] for f in fields]
    return [
        A("--null", action="append", choices=keys, dest="nulls", metavar="FIELD",
          help="Explicitly send null. Only assignee_id / gitcode_issue_url null semantics are API-documented; "
               "verify other fields with issue-get after editing."),
        A("--clear-assignee", action="store_true", help="Alias for --null assignee_id"),
    ]


def collect_changes(a, fields, clears=()) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    for key, _k, _e in fields:
        v = getattr(a, key, None)
        if v is not None:
            body[key] = v
    raw_nulls = list(opt(a, "nulls") or []) + list(clears)
    if opt(a, "clear_assignee", False):
        raw_nulls.append("assignee_id")
    nulls = list(dict.fromkeys(raw_nulls))
    for key in nulls:
        if key in body:
            raise C.UsageError(f"{key} cannot be both set and cleared/nulled")
    for key in nulls:
        body[key] = None
    return body


# ---------------------------------------------------------------- commands: meta


@cmd("probe-token", "Check whether the configured token is valid (prints variable name and identity only)",
     [A("env_name", nargs="?", help="Environment variable name; omit to search default names")])
def probe(a, cli):
    code, msg = C.probe_token(cli)
    print(msg)
    return code


@cmd("projects", "List supported projects", [])
def projects(a, cli):
    return Action("GET", "/api/v1/projects")


@cmd("summary", "Dashboard summary counts by status/nature/component", [A("--project", choices=C.PROJECTS)])
def summary(a, cli):
    return Action("GET", "/api/v1/dashboard/summary", params=[("project", a.project)])


@cmd("submodules", "List existing issue submodules", [A("--project", choices=C.PROJECTS)])
def submodules(a, cli):
    return Action("GET", "/api/v1/issue-submodules", params=[("project", a.project)])


@cmd("assignees", "List assignee candidates (--eligible for assignable users)",
     [A("--project", choices=C.PROJECTS), A("--eligible", action="store_true")])
def assignees(a, cli):
    if a.eligible:
        if a.project is not None:
            raise C.UsageError("--project cannot be combined with --eligible")
        return Action("GET", "/api/v1/assignees/eligible")
    return Action("GET", "/api/v1/assignees", params=[("project", a.project)])


@cmd("issue-batches", "List import batch options for --batch-id filtering", [A("--project", choices=C.PROJECTS)])
def issue_batches(a, cli):
    return Action("GET", "/api/v1/issue-batches", params=[("project", a.project)])


@cmd("batches", "List import batches (paginated)", [A("--project", choices=C.PROJECTS), A("--page", type=t_int(1, 100000))])
def batches(a, cli):
    return Action("GET", "/api/v1/imports", params=[("page", a.page), ("project", a.project)])


@cmd("batch-get", "Get a single import batch and its receipt", [A("batch_id", type=t_uuid)])
def batch_get(a, cli):
    return Action("GET", f"/api/v1/imports/{a.batch_id}")


# ---------------------------------------------------------------- commands: issues read

FILTER_KEYS = (
    "project", "page", "page_size", "sort", "order", "batch_id", "has_poc",
    "handling_suggestion", "rn_approval", "closure_correction", "q", "component",
    "nature", "severity", "status", "compatibility_blocked", "closure_review",
    "assignee_id", "submodule", "planned_from", "planned_to", "created_from",
    "created_to", "created_timezone",
)
FILTER_MAX_ITEMS = (
    ("batch_id", 100),
    ("issue_id", 100),
    ("component", 15),
    ("nature", 6),
    ("status", 5),
)
ISSUE_FILTER_ARGS = [
    A("--project", choices=C.PROJECTS),
    A("--page", type=t_int(1, 1000000)),
    A("--page-size", type=int, choices=C.PAGE_SIZES,
      help="Page size: 20, 50, or 100 (default 20; server only accepts these three values)"),
    A("--sort", choices=C.SORTS), A("--order", choices=C.ORDERS),
    A("--batch-id", action="append", type=t_uuid, help="Repeatable, up to 100"),
    A("--has-poc", type=t_bool),
    A("--handling-suggestion", choices=C.HANDLING_SUGGESTION_FILTERS),
    A("--rn-approval", choices=C.RN_APPROVAL_FILTERS),
    A("--closure-correction", choices=("pending",)),
    A("--q", type=t_plain_text(0, 256), help="Search keyword (<= 256 chars, verbatim)"),
    A("--component", action="append", choices=C.COMPONENTS),
    A("--nature", action="append", choices=C.NATURES),
    A("--severity", choices=C.SEVERITY_FILTERS),
    A("--status", action="append", choices=C.STATUSES),
    A("--compatibility-blocked", type=t_bool),
    A("--closure-review", choices=C.CLOSURE_REVIEW_FILTERS),
    A("--assignee-id", type=t_assignee_filter, help="UUID or unassigned"),
    A("--submodule", type=t_plain_text(0, 128)),
    A("--planned-from", type=t_date), A("--planned-to", type=t_date),
    A("--created-from", type=t_date), A("--created-to", type=t_date),
    A("--created-timezone", choices=C.TIMEZONES, help="Default UTC; pass Asia/Shanghai for Beijing date filters"),
]


def validate_filter_limits(a) -> None:
    for key, limit in FILTER_MAX_ITEMS:
        vals = getattr(a, key, None)
        if vals is not None and len(vals) > limit:
            flag = "--" + key.replace("_", "-")
            raise C.UsageError(f"{flag} accepts at most {limit} values (got {len(vals)})")


def filter_params(a) -> List[Any]:
    validate_filter_limits(a)
    return [(k, getattr(a, k, None)) for k in FILTER_KEYS]


def _cell(v: Any) -> str:
    if v is None:
        return "-"
    return str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def issues_table(data: Any) -> str:
    if not isinstance(data, dict):
        raise ResponseContractError("expected JSON object for issues list")
    items = data.get("items", [])
    if not isinstance(items, list):
        raise ResponseContractError("expected list for issues items")
    cols = ("id", "issue_no", "status", "nature", "severity", "component",
            "assignee_display_name", "title")
    lines = ["\t".join(cols)]
    for row in items:
        if not isinstance(row, dict):
            raise ResponseContractError("expected JSON object for issue row")
        lines.append("\t".join(_cell(row.get(c)) for c in cols))
    lines.append(f"# page {data.get('page')} size {data.get('page_size')} total {data.get('total')}")
    return "\n".join(lines)


@cmd("issues", "List issues (paginated TSV summary by default; --json for full JSON)", ISSUE_FILTER_ARGS)
def issues(a, cli):
    params = filter_params(a)
    resp = cli.call("GET", "/api/v1/issues", params=params)
    try:
        data = resp.json()
    except ValueError as e:
        raise ResponseContractError(f"expected JSON response from /api/v1/issues ({e})") from e
    emit(a, data, issues_table)
    return 0


@cmd("issue-get", "Get issue detail (includes row_version)",
     [A("issue_id", type=t_uuid), A("--with-notes", action="store_true"),
      A("--with-reports", action="store_true"), A("--with-history", action="store_true")])
def issue_get(a, cli):
    try:
        detail = cli.call("GET", issue_path(a.issue_id)).json()
    except ValueError as e:
        raise ResponseContractError(f"expected JSON response from issue detail ({e})") from e
    if not (a.with_notes or a.with_reports or a.with_history):
        emit(a, detail)
        return 0
    combined = {"issue": detail}
    for flag, key, suffix in ((a.with_notes, "notes", "/notes"),
                              (a.with_reports, "reports", "/reports"),
                              (a.with_history, "history", "/history")):
        if flag:
            try:
                combined[key] = cli.call("GET", issue_path(a.issue_id, suffix)).json()
            except ValueError as e:
                raise ResponseContractError(f"expected JSON response for {key} ({e})") from e
    emit(a, combined)
    return 0


@cmd("issue-history", "Get issue change history", [A("issue_id", type=t_uuid)])
def issue_history(a, cli):
    return Action("GET", issue_path(a.issue_id, "/history"))


@cmd("issue-export", "Export filtered issues as ZIP (--admin exports all issues, admin only)",
     ISSUE_FILTER_ARGS + [A("--issue-id", action="append", type=t_uuid, help="Repeatable, up to 100"),
                          A("--format"), A("--admin", action="store_true"), OUT, OVERWRITE])
def issue_export(a, cli):
    if a.admin:
        if any(getattr(a, k, None) is not None for k in FILTER_KEYS) or a.issue_id is not None:
            raise C.UsageError("--admin cannot be combined with issue filters or --issue-id")
        fmt = a.format
        if fmt is not None:
            C.validate_choice(fmt, ("markdown", "json"), "--format (--admin)")
        return Action("GET", "/api/v1/admin/issues/export", params=[("format", fmt)], binary=True)
    if a.format is not None:
        C.validate_choice(a.format, ("markdown", "csv"), "--format")
    params = filter_params(a) + [("issue_id", a.issue_id), ("format", a.format)]
    return Action("GET", "/api/v1/issues/export", params=params, binary=True)


# ---------------------------------------------------------------- commands: issues write


@cmd("issue-edit", "Edit issue fields (optimistic locking; optionally append a note in the same transaction)",
     [A("issue_id", type=t_uuid)] + VERSION_ARGS + field_args(EDIT_FIELDS)
     + null_args(EDIT_FIELDS) + [
         A("--clear-gitcode-url", action="store_true", help="Alias for --null gitcode_issue_url"),
         A("--body-file", metavar="JSON", help="Full request JSON file (- for stdin); supply row_version via flags if omitted")],
     write=True)
def issue_edit(a, cli):
    if a.body_file:
        has_field_flags = any(getattr(a, k, None) is not None for k, _kind, _extra in EDIT_FIELDS)
        if has_field_flags or opt(a, "nulls") or opt(a, "clear_assignee") or opt(a, "clear_gitcode_url"):
            raise C.UsageError(
                "--body-file cannot be combined with field flags, --null, --clear-assignee, or --clear-gitcode-url"
            )
        body = load_json_object(a.body_file)
        if "row_version" in body:
            if a.row_version is not None or a.fetch_version:
                raise C.UsageError(
                    "--row-version/--fetch-version cannot be combined with --body-file when the JSON already specifies row_version"
                )
        else:
            body["row_version"] = resolve_version(a, cli, a.issue_id)
    else:
        body = collect_changes(a, EDIT_FIELDS, ["gitcode_issue_url"] if a.clear_gitcode_url else [])
        if not body:
            raise C.UsageError("no fields to update; pass --title/--status/... or --body-file")
        if "row_version" not in body:
            body["row_version"] = resolve_version(a, cli, a.issue_id)
    body = {"row_version": body.pop("row_version"), **body}
    return Action("PATCH", issue_path(a.issue_id), body=body, post=warn_sync_failures)


@cmd("issue-bulk-edit", "Bulk edit issues (up to 100 items, each with its own row_version)",
     [A("--item", action="append", type=t_versioned, metavar="UUID:ROW_VERSION")]
     + field_args(BULK_FIELDS) + null_args(BULK_FIELDS)
     + [A("--body-file", metavar="JSON", help="Full request JSON file")], write=True)
def issue_bulk_edit(a, cli):
    if a.body_file:
        has_field_flags = any(getattr(a, k, None) is not None for k, _kind, _extra in BULK_FIELDS)
        if a.item or has_field_flags or opt(a, "nulls") or opt(a, "clear_assignee"):
            raise C.UsageError(
                "--body-file cannot be combined with --item, field flags, --null, or --clear-assignee"
            )
        return Action("POST", "/api/v1/issues/bulk-edit", body=load_json_object(a.body_file),
                      post=warn_sync_failures)
    if not a.item:
        raise C.UsageError("at least one --item <uuid>:<row_version> (or --body-file) is required")
    if len(a.item) > 100:
        raise C.UsageError("--item accepts at most 100 items")
    changes = collect_changes(a, BULK_FIELDS)
    if not changes:
        raise C.UsageError("no fields to update")
    return Action("POST", "/api/v1/issues/bulk-edit", body={"items": a.item, "changes": changes},
                  post=warn_sync_failures)


@cmd("issue-assign", "Assign or unassign an issue",
     [A("issue_id", type=t_uuid)] + VERSION_ARGS
     + [A("--assignee-id", type=t_uuid), A("--unassign", action="store_true")], write=True)
def issue_assign(a, cli):
    if bool(a.assignee_id) == bool(a.unassign):
        raise C.UsageError("exactly one of --assignee-id or --unassign must be provided")
    body = {"row_version": resolve_version(a, cli, a.issue_id),
            "assignee_id": None if a.unassign else a.assignee_id}
    return Action("POST", issue_path(a.issue_id, "/assign"), body=body, post=warn_sync_failures)


@cmd("issue-assign-sync", "Retry syncing the assignee to GitCode after local save",
     [A("issue_id", type=t_uuid)], write=True)
def issue_assign_sync(a, cli):
    return Action("POST", issue_path(a.issue_id, "/assign/sync"), post=warn_sync_failures)


@cmd("issue-merge", "Merge duplicate issues: move reports from sources into survivor",
     [A("--survivor", required=True, type=t_versioned, metavar="UUID:ROW_VERSION"),
      A("--source", action="append", required=True, type=t_versioned, metavar="UUID:ROW_VERSION"),
      A("--reason", required=True, type=t_file_text(1, 1000))], write=True)
def issue_merge(a, cli):
    if len(a.source) > 100:
        raise C.UsageError("--source accepts at most 100 items")
    return Action("POST", "/api/v1/issues/merge",
                  body={"survivor": a.survivor, "sources": a.source, "reason": a.reason})


@cmd("issue-split", "Split selected reports into a new issue",
     [A("issue_id", type=t_uuid)] + VERSION_ARGS + [
         A("--report-id", action="append", required=True, type=t_uuid, help="Repeatable, 1..500"),
         A("--title", required=True, type=t_plain_text(1, 256)),
         A("--description-md", required=True, type=t_file_text(1, 65536)),
         A("--component", choices=C.SPLIT_COMPONENTS,
           help="Accepts 12 split components (excludes arkts_interop/arkui/system_api)"),
         A("--nature", choices=C.NATURES), A("--severity", choices=C.SEVERITIES),
         A("--expected-behavior", type=t_file_text(0, 16384)),
         A("--actual-behavior", type=t_file_text(0, 16384)),
         A("--reason", required=True, type=t_file_text(1, 1000))], write=True)
def issue_split(a, cli):
    if len(a.report_id) > 500:
        raise C.UsageError("--report-id accepts at most 500 items")
    new_issue: Dict[str, Any] = {"title": a.title, "description_md": a.description_md}
    for key in ("component", "nature", "severity", "expected_behavior", "actual_behavior"):
        if getattr(a, key) is not None:
            new_issue[key] = getattr(a, key)
    body = {"row_version": resolve_version(a, cli, a.issue_id), "report_ids": a.report_id,
            "issue": new_issue, "reason": a.reason}
    return Action("POST", issue_path(a.issue_id, "/split"), body=body)


# ---------------------------------------------------------------- commands: notes / reports


@cmd("notes", "List issue notes", [A("issue_id", type=t_uuid)])
def notes(a, cli):
    return Action("GET", issue_path(a.issue_id, "/notes"))


@cmd("note-add", "Add a note (1..4000 chars)",
     [A("issue_id", type=t_uuid), A("--body", required=True, type=t_file_text(1, 4000), help="Text or @file")],
     write=True)
def note_add(a, cli):
    return Action("POST", issue_path(a.issue_id, "/notes"), body={"body": a.body})


@cmd("note-delete", "Delete a note", [A("issue_id", type=t_uuid), A("note_id", type=t_uuid)], write=True)
def note_delete(a, cli):
    return Action("DELETE", issue_path(a.issue_id, f"/notes/{a.note_id}"))


@cmd("reports", "List raw reports under an issue", [A("issue_id", type=t_uuid)])
def reports(a, cli):
    return Action("GET", issue_path(a.issue_id, "/reports"))


@cmd("report-get", "Get a single report (including body and attachments)", [A("report_id", type=t_uuid)])
def report_get(a, cli):
    return Action("GET", f"/api/v1/reports/{a.report_id}")


@cmd("attachment-preview", "Preview an attachment (JSON)", [A("attachment_id", type=t_uuid)])
def attachment_preview(a, cli):
    return Action("GET", f"/api/v1/attachments/{a.attachment_id}/preview")


@cmd("attachment-download", "Download an attachment", [A("attachment_id", type=t_uuid), OUT, OVERWRITE])
def attachment_download(a, cli):
    return Action("GET", f"/api/v1/attachments/{a.attachment_id}/download", binary=True)


# ---------------------------------------------------------------- commands: closure review


@cmd("closure-review-set", "Set or clear closure review (admin only; --clear clears result)",
     [A("issue_id", type=t_uuid), A("--result", choices=C.CLOSURE_REVIEWS),
      A("--clear", action="store_true"),
      A("--detail", type=t_file_text(0, 4000), help="Text or @file"),
      A("--clear-detail", action="store_true", help="Send detail: null to clear detail")],
     write=True)
def closure_review_set(a, cli):
    if bool(a.result) == bool(a.clear):
        raise C.UsageError("exactly one of --result or --clear must be provided")
    if a.detail is not None and a.clear_detail:
        raise C.UsageError("--detail cannot be combined with --clear-detail")
    body: Dict[str, Any] = {"result": None if a.clear else a.result}
    if a.clear_detail:
        body["detail"] = None
    elif a.detail is not None:
        body["detail"] = a.detail
    return Action("PUT", issue_path(a.issue_id, "/closure-review"), body=body)


@cmd("closure-poc-download", "Download closure review PoC ZIP", [A("issue_id", type=t_uuid), OUT, OVERWRITE])
def closure_poc_download(a, cli):
    return Action("GET", issue_path(a.issue_id, "/closure-review/poc"), binary=True)


@cmd("closure-poc-upload", "Upload closure review PoC ZIP", [A("issue_id", type=t_uuid), A("--file", required=True)],
     write=True)
def closure_poc_upload(a, cli):
    return Action("PUT", issue_path(a.issue_id, "/closure-review/poc"), multipart=_zip_part(a))


@cmd("closure-poc-delete", "Delete closure review PoC ZIP", [A("issue_id", type=t_uuid)], write=True)
def closure_poc_delete(a, cli):
    return Action("DELETE", issue_path(a.issue_id, "/closure-review/poc"))


@cmd("closure-corrections", "List closure review correction requests", [A("issue_id", type=t_uuid)])
def closure_corrections(a, cli):
    return Action("GET", issue_path(a.issue_id, "/closure-review-corrections"))


@cmd("closure-correction-submit", "Submit a closure review correction request",
     [A("issue_id", type=t_uuid), A("--target-review", choices=C.CLOSURE_REVIEWS),
      A("--reason", required=True, type=read_text_arg, help="Text or @file"),
      A("--force", action="store_true")], write=True)
def closure_correction_submit(a, cli):
    body: Dict[str, Any] = {"reason": a.reason}
    if a.target_review:
        body["target_review"] = a.target_review
    if a.force:
        body["force"] = True
    return Action("POST", issue_path(a.issue_id, "/closure-review-corrections"), body=body)


@cmd("closure-correction-withdraw", "Withdraw a closure correction request", [A("request_id", type=t_uuid)], write=True)
def closure_correction_withdraw(a, cli):
    return Action("POST", f"/api/v1/closure-review-corrections/{a.request_id}/withdraw")


@cmd("closure-correction-review", "Approve or reject a closure correction request (admin)",
     [A("request_id", type=t_uuid), A("--decision", required=True, choices=C.DECISIONS),
      A("--comment", type=read_text_arg, help="Text or @file")], write=True)
def closure_correction_review(a, cli):
    body: Dict[str, Any] = {"decision": a.decision}
    if a.comment is not None:
        body["comment"] = a.comment
    return Action("POST", f"/api/v1/closure-review-corrections/{a.request_id}/review", body=body)


# ---------------------------------------------------------------- commands: RN approvals


@cmd("rn-approvals", "List RN approval requests for an issue", [A("issue_id", type=t_uuid)])
def rn_approvals(a, cli):
    return Action("GET", issue_path(a.issue_id, "/rn-approvals"))


@cmd("rn-approval-submit", "Submit an RN approval request (server runs pre-checks before persisting)",
     [A("issue_id", type=t_uuid),
      A("--problem-summary", required=True, type=read_text_arg, help="Text or @file"),
      A("--impact-analysis", required=True, type=read_text_arg, help="Text or @file"),
      A("--workaround", type=read_text_arg, help="Text or @file"),
      A("--force", action="store_true")], write=True)
def rn_approval_submit(a, cli):
    body: Dict[str, Any] = {"problem_summary": a.problem_summary, "impact_analysis": a.impact_analysis}
    if a.workaround is not None:
        body["workaround"] = a.workaround
    if a.force:
        body["force"] = True
    return Action("POST", issue_path(a.issue_id, "/rn-approvals"), body=body)


@cmd("rn-approval-withdraw", "Withdraw a pending RN approval request", [A("request_id", type=t_uuid)], write=True)
def rn_approval_withdraw(a, cli):
    return Action("POST", f"/api/v1/rn-approvals/{a.request_id}/withdraw")


@cmd("rn-approval-review", "Approve or reject an RN approval request (PM)",
     [A("request_id", type=t_uuid), A("--decision", required=True, choices=C.DECISIONS),
      A("--comment", type=read_text_arg, help="Text or @file")], write=True)
def rn_approval_review(a, cli):
    body: Dict[str, Any] = {"decision": a.decision}
    if a.comment is not None:
        body["comment"] = a.comment
    return Action("POST", f"/api/v1/rn-approvals/{a.request_id}/review", body=body)


# ---------------------------------------------------------------- commands: GitCode

REPO = A("--repository", required=True, choices=C.REPOSITORIES)
REVISION = A("--revision", required=True, type=t_plain_text(0, 64), help="Branch or tag (<= 64 chars)")


@cmd("gitcode-template", "Get GitCode issue template for a repository", [REPO])
def gitcode_template(a, cli):
    return Action("GET", "/api/v1/gitcode/issue-template", params=[("repository", a.repository)])


@cmd("gitcode-suggest", "Suggest GitCode issue template values for an issue", [A("issue_id", type=t_uuid), REPO, REVISION])
def gitcode_suggest(a, cli):
    return Action("POST", issue_path(a.issue_id, "/gitcode/suggest"),
                  body={"repository": a.repository, "revision": a.revision})


def _t_kv(value: str):
    k, sep, v = value.partition("=")
    if not sep or not k:
        raise argparse.ArgumentTypeError("expected key=value (value supports @file)")
    return k, read_text_arg(v)


@cmd("gitcode-create", "Create a GitCode issue and link it back to the Hub issue",
     [A("issue_id", type=t_uuid),
      A("--repository", choices=C.REPOSITORIES),
      A("--revision", type=t_plain_text(0, 64), help="Branch or tag (<= 64 chars)"),
      A("--title", type=t_plain_line(1, 255)),
      A("--value", action="append", type=_t_kv, metavar="KEY=VALUE",
        help="Template field; repeat same key for a list (<= 40 keys; value supports @file)"),
      A("--body-file", metavar="JSON",
        help="Full IssueSubmission JSON; mutually exclusive with --repository/--revision/--title/--value")],
     write=True)
def gitcode_create(a, cli):
    if a.body_file:
        if (
            a.repository is not None
            or a.revision is not None
            or a.title is not None
            or bool(a.value)
        ):
            raise C.UsageError(
                "--body-file cannot be combined with --repository, --revision, --title, or --value"
            )
        body = load_json_object(a.body_file)
    else:
        if a.repository is None or a.revision is None or a.title is None:
            raise C.UsageError(
                "--repository, --revision, and --title are required unless --body-file is provided"
            )
        values: Dict[str, Any] = {}
        for k, v in a.value or []:
            if k in values:
                values[k] = (values[k] if isinstance(values[k], list) else [values[k]]) + [v]
            else:
                values[k] = v
        if len(values) > 40:
            raise C.UsageError("--value supports at most 40 distinct keys")
        body = {"repository": a.repository, "revision": a.revision, "title": a.title, "values": values}
    return Action("POST", issue_path(a.issue_id, "/gitcode/create"), body=body)


@cmd("gitcode-tracking", "Get GitCode tracking details for an issue", [A("issue_id", type=t_uuid)])
def gitcode_tracking(a, cli):
    return Action("GET", issue_path(a.issue_id, "/gitcode"))


@cmd("gitcode-tracking-set", "Update GitCode issue URL and manually linked PRs",
     [A("issue_id", type=t_uuid)] + VERSION_ARGS
     + [A("--issue-url", type=t_plain_text(0, 480)), A("--clear-issue-url", action="store_true"),
        A("--manual-pr", action="append", type=t_plain_text(0, 480), help="Repeatable, up to 50"),
        A("--clear-manual-prs", action="store_true", help="Send manual_prs: null to clear manual PRs")],
     write=True)
def gitcode_tracking_set(a, cli):
    if bool(a.issue_url is not None) == bool(a.clear_issue_url):
        raise C.UsageError("exactly one of --issue-url or --clear-issue-url must be provided")
    if a.manual_pr and a.clear_manual_prs:
        raise C.UsageError("--manual-pr cannot be combined with --clear-manual-prs")
    body: Dict[str, Any] = {"row_version": resolve_version(a, cli, a.issue_id),
                            "issue_url": None if a.clear_issue_url else a.issue_url}
    if a.clear_manual_prs:
        body["manual_prs"] = None
    elif a.manual_pr:
        if len(a.manual_pr) > 50:
            raise C.UsageError("--manual-pr accepts at most 50 values")
        body["manual_prs"] = a.manual_pr
    return Action("PUT", issue_path(a.issue_id, "/gitcode"), body=body)


@cmd("gitcode-refresh", "Refresh GitCode tracking state for a single issue", [A("issue_id", type=t_uuid)], write=True)
def gitcode_refresh(a, cli):
    return Action("POST", issue_path(a.issue_id, "/gitcode/refresh"))


# ---------------------------------------------------------------- commands: imports / reports

PROJECT_ARG = A("--project", choices=C.PROJECTS)
FILE_ARG = A("--file", required=True, metavar="ZIP")


@cmd("import-validate", "Validate an import package without persisting", [FILE_ARG, PROJECT_ARG])
def import_validate(a, cli):
    return Action("POST", "/api/v1/imports/validate", params=[("project", a.project)], multipart=_zip_part(a))


@cmd("import-preview", "Preview an import package (returns package_sha256 for import-commit)",
     [FILE_ARG, PROJECT_ARG])
def import_preview(a, cli):
    return Action("POST", "/api/v1/imports/preview", params=[("project", a.project)], multipart=_zip_part(a))


@cmd("import-commit", "Commit an import package (run import-preview first and pass --preview-sha256)",
     [FILE_ARG, PROJECT_ARG, A("--preview-sha256", type=t_sha256, help="package_sha256 from import-preview")],
     write=True)
def import_commit(a, cli):
    headers = {}
    if a.preview_sha256:
        headers["X-Import-Preview-Sha256"] = a.preview_sha256
    else:
        print(
            "Warning: --preview-sha256 not provided; uploaded package will not be verified "
            "against preview. Run import-preview first.",
            file=sys.stderr,
        )
    return Action("POST", "/api/v1/imports", params=[("project", a.project)],
                  multipart=_zip_part(a), headers=headers or None)


@cmd("import-download", "Download original import package for a batch", [A("batch_id", type=t_uuid), OUT, OVERWRITE])
def import_download(a, cli):
    return Action("GET", f"/api/v1/imports/{a.batch_id}/original", binary=True)


@cmd("import-revoke", "Revoke import batches (1..50)",
     [A("--batch-id", action="append", required=True, type=t_uuid),
      A("--reason", required=True, type=t_file_text(1, 1000))], write=True)
def import_revoke(a, cli):
    ids = list(dict.fromkeys(a.batch_id))
    if len(ids) > 50:
        raise C.UsageError("--batch-id accepts at most 50 values")
    return Action("POST", "/api/v1/imports/revoke", body={"batch_ids": ids, "reason": a.reason})


@cmd("plan-reports", "Resolution plan and daily progress report (JSON)", [PROJECT_ARG])
def plan_reports(a, cli):
    return Action("GET", "/api/v1/plan-reports", params=[("project", a.project)])


@cmd("plan-xlsx", "Download resolution plan Excel workbook", [PROJECT_ARG, OUT, OVERWRITE])
def plan_xlsx(a, cli):
    return Action("GET", "/api/v1/plan-reports/plan.xlsx", params=[("project", a.project)], binary=True)


# ---------------------------------------------------------------- escape hatch


def _t_pair(value: str):
    k, sep, v = value.partition("=")
    if not sep or not k:
        raise argparse.ArgumentTypeError("expected key=value")
    return k, v


@cmd("request", "Call any /api/ endpoint directly (admin, sources, credentials, tokens, settings, etc.)",
     [A("method", type=str.upper, choices=("GET", "POST", "PUT", "PATCH", "DELETE")),
      A("path", help="Must start with /api/, without query string"),
      A("--query", action="append", type=_t_pair, metavar="K=V"),
      A("--header", action="append", type=_t_pair, metavar="K=V"),
      A("--body", help="JSON string"), A("--body-file", metavar="JSON"),
      A("--file", metavar="FIELD=PATH", type=_t_pair, help="Single-file multipart upload"),
      A("--out", metavar="PATH"), OVERWRITE,
      A("--reveal-token", action="store_true", help="Display one-time issued token fields in response (masked by default)"),
      A("--dry-run", action="store_true")])
def request(a, cli):
    if sum(bool(x) for x in (a.body, a.body_file, a.file)) > 1:
        raise C.UsageError("only one of --body, --body-file, or --file may be provided")
    body = multipart = None
    if a.body:
        try:
            body = json.loads(a.body)
        except ValueError as e:
            raise C.UsageError(f"--body is not valid JSON: {e}")
    elif a.body_file:
        body = load_json_object(a.body_file)
    elif a.file:
        field, path = a.file
        multipart = (field, os.path.basename(path), read_file_bytes(path), None)
    return Action(
        a.method,
        a.path,
        params=a.query,
        body=body,
        multipart=multipart,
        headers=dict(a.header) if a.header else None,
    )


@cmd("self-test", "Run offline contract tests (no network, no token required)", [])
def self_test(a, cli):
    import unittest
    here = os.path.dirname(os.path.abspath(__file__))
    suite = unittest.defaultTestLoader.discover(here, pattern="test_hub.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


# ---------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--base-url", default=argparse.SUPPRESS,
                        help=f"Default {C.DEFAULT_BASE_URL}, or env {C.BASE_URL_ENV}")
    common.add_argument("--token-env", default=argparse.SUPPRESS, metavar="ENV_NAME",
                        help="Env var name holding the token (name only); default searches "
                             + " / ".join(C.DEFAULT_TOKEN_ENVS))
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="Output full JSON (list commands output TSV summary by default)")
    common.add_argument("--timeout", type=t_timeout, default=argparse.SUPPRESS, help="Seconds, default 30")
    parser = argparse.ArgumentParser(
        prog="hub", parents=[common],
        description="Cangjie Issue Hub CLI. Global options may appear before or after the subcommand.")
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    sub.required = True
    for c in COMMANDS.values():
        sp = sub.add_parser(c.name, help=c.help, description=c.help, parents=[common])
        for names, kw in c.args:
            sp.add_argument(*names, **kw)
    return parser


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: Optional[List[str]] = None, environ=None, transport=None) -> int:
    args = build_parser().parse_args(argv)
    command = COMMANDS[args.command]
    if args.command == "self-test":
        return command.fn(args, None)
    env = os.environ if environ is None else environ
    try:
        token_env_name = (
            opt(args, "env_name")
            if (args.command == "probe-token" and opt(args, "env_name"))
            else opt(args, "token_env")
        )
        name, token = C.resolve_token(token_env_name, env)
        base = opt(args, "base_url") or env.get(C.BASE_URL_ENV) or C.DEFAULT_BASE_URL
        cli = C.HubClient(base, token, name or token_env_name,
                          opt(args, "timeout", 30.0), transport)
        if opt(args, "dry_run", False) and not token:
            print("# Note: no token found; not needed for --dry-run, required for live requests.",
                  file=sys.stderr)
        res = command.fn(args, cli)
        if isinstance(res, Action):
            return execute(args, cli, res)
        return int(res or 0)
    except C.UsageError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except C.HubError as e:
        print(str(e), file=sys.stderr)
        return e.exit_code
    except ResponseContractError as e:
        print(f"Error: response does not match OpenAPI {C.VERSION} contract ({e})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    configure_stdio()
    sys.exit(main())

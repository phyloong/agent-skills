#!/usr/bin/env python3
"""Offline contract tests: no network and no token required. Run after editing client.py / hub.py.

    run.sh self-test        (or directly: python scripts/test_hub.py)
"""

import contextlib
import gzip
import http.client
import io
import json
import os
import socket
import ssl
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import client as C  # noqa: E402
import hub  # noqa: E402

TOKEN = "cih_SECRET_VALUE_123"
ENV = {"CANGJIE_ISSUE_HUB_TOKEN": TOKEN}
ID = "11111111-1111-1111-1111-111111111111"
ID2 = "22222222-2222-2222-2222-222222222222"
SHA = "a" * 64


class Fake:
    """Return canned responses in order and record requests. Response = (status, body, headers|None)."""

    def __init__(self, responses=()):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, spec, timeout):
        self.calls.append(spec)
        if not self.responses:
            raise AssertionError("Not enough canned responses in test: " + spec.method + " " + spec.url)
        status, body, headers = (list(self.responses.pop(0)) + [None])[:3]
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode("utf-8")
            headers = headers or {"content-type": "application/json"}
        else:
            data = body or b""
            headers = headers or {"content-type": "application/octet-stream"}
        return status, headers, data


def run(argv, responses=(), env=None):
    fake = Fake(responses)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = hub.main(argv, environ=ENV if env is None else env, transport=fake)
    return code, out.getvalue(), err.getvalue(), fake.calls


def parse_fail(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        try:
            hub.main(argv, environ=ENV, transport=Fake())
        except SystemExit as exc:
            return exc.code, err.getvalue()
    raise AssertionError("expected SystemExit")


class EnumTests(unittest.TestCase):
    def test_counts_and_asymmetries(self):
        self.assertEqual(len(C.COMPONENTS), 15)
        self.assertEqual(len(C.SPLIT_COMPONENTS), 12)
        self.assertEqual(len(C.REPOSITORIES), 35)
        self.assertEqual(len(set(C.REPOSITORIES)), 35)
        for name in ("arkts_interop", "arkui", "system_api"):
            self.assertIn(name, C.COMPONENTS)
            self.assertNotIn(name, C.SPLIT_COMPONENTS)
        self.assertIn("unrated", C.SEVERITY_FILTERS)
        self.assertNotIn("unrated", C.SEVERITIES)
        self.assertEqual(C.PAGE_SIZES, (20, 50, 100))

    def test_every_command_registers_with_parser(self):
        parser = hub.build_parser()
        self.assertIsNotNone(parser)
        self.assertIn("issue-edit", hub.COMMANDS)
        self.assertIn("request", hub.COMMANDS)


class TokenTests(unittest.TestCase):
    def test_default_order(self):
        env = {"ISSUE_HUB_TOKEN": "b", "CIH_TOKEN": "c"}
        self.assertEqual(C.resolve_token(None, env), ("ISSUE_HUB_TOKEN", "b"))
        env["CANGJIE_ISSUE_HUB_TOKEN"] = "a"
        self.assertEqual(C.resolve_token(None, env), ("CANGJIE_ISSUE_HUB_TOKEN", "a"))

    def test_explicit_name_and_unset(self):
        self.assertEqual(C.resolve_token("MY_VAR", {"MY_VAR": " v "}), ("MY_VAR", "v"))
        self.assertEqual(C.resolve_token("MY_VAR", {}), ("MY_VAR", None))
        self.assertEqual(C.resolve_token(None, {}), (None, None))

    def test_token_value_passed_as_name_is_never_echoed(self):
        with self.assertRaises(C.UsageError) as cm:
            C.resolve_token("abc.def-ghi", {})
        self.assertNotIn("abc.def", str(cm.exception))

    def test_redact(self):
        out = C.redact_headers({"Authorization": "Bearer " + TOKEN, "Accept": "x"})
        self.assertEqual(out["Authorization"], "Bearer ***")
        self.assertEqual(out["Accept"], "x")

    def test_missing_token_exits_2(self):
        code, _, err, calls = run(["projects"], env={})
        self.assertEqual(code, 2)
        self.assertIn("CANGJIE_ISSUE_HUB_TOKEN", err)
        self.assertEqual(calls, [])

    def test_dry_run_hides_token_and_makes_no_call(self):
        code, out, err, calls = run(["note-add", ID, "--body", "hi", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        self.assertNotIn(TOKEN, out + err)
        self.assertEqual(json.loads(out)["headers"]["Authorization"], "Bearer ***")

    def test_non_https_base_url_rejected(self):
        code, _, _, calls = run(["projects", "--base-url", "http://example.com"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_cannot_override_authorization(self):
        code, _, _, calls = run(["request", "GET", "/api/v1/projects", "--header", "Authorization=x"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_request_rejects_foreign_url(self):
        code, _, _, calls = run(["request", "GET", "https://evil.example/api/v1/x"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_request_rejects_unsafe_api_paths(self):
        bad_paths = (
            "/api/",
            "/api/v1/projects#frag",
            "/api/v1/projects extra",
            "/api/v1/\tprojects",
            "/api/v1/\nprojects",
            "/api/v1/\x00projects",
            "/api/v1/\x1fprojects",
            "/api/v1/\x7fprojects",
            "/api/../admin",
            "/api/v1/../v1/projects",
            "/api/..",
        )
        for bad in bad_paths:
            code, _, _, calls = run(["request", "GET", bad])
            self.assertEqual(code, 2, f"expected exit 2 for path {bad!r}")
            self.assertEqual(calls, [], f"expected no HTTP call for path {bad!r}")

    def test_with_token_preserves_client_config(self):
        fake = Fake()
        cli = C.HubClient(
            base_url="https://example.com",
            token="t1",
            token_env="ENV1",
            timeout=12.5,
            transport=fake,
        )
        cli2 = cli.with_token("t2", "ENV2")
        self.assertIsNot(cli2, cli)
        self.assertEqual(cli.token, "t1")
        self.assertEqual(cli.token_env, "ENV1")
        self.assertEqual(cli2.base_url, "https://example.com")
        self.assertEqual(cli2.token, "t2")
        self.assertEqual(cli2.token_env, "ENV2")
        self.assertEqual(cli2.timeout, 12.5)
        self.assertIs(cli2._transport, fake)

    def test_timeout_validation(self):
        for bad in ("0", "-1", "nan", "inf", "-inf", "abc"):
            code, _ = parse_fail(["projects", "--timeout", bad])
            self.assertEqual(code, 2, f"expected exit 2 for --timeout {bad!r}")
        for bad_val in (0, -1, float("nan"), float("inf"), float("-inf"), True):
            with self.assertRaises(C.UsageError):
                C.HubClient(token=TOKEN, timeout=bad_val)


class ProbeTests(unittest.TestCase):
    def client(self, responses, token=TOKEN):
        fake = Fake(responses)
        return C.HubClient(token=token, token_env="CANGJIE_ISSUE_HUB_TOKEN", transport=fake), fake

    def test_session_ok(self):
        cli, _ = self.client([(200, {"username": "alice", "role": "member"}, None)])
        code, msg = C.probe_token(cli)
        self.assertEqual(code, 0)
        self.assertIn("alice", msg)
        self.assertNotIn(TOKEN, msg)

    def test_scoped_credential(self):
        cli, fake = self.client([(403, {"code": "forbidden", "message": "x"}, None), (200, [], None)])
        code, _ = C.probe_token(cli)
        self.assertEqual(code, 0)
        self.assertEqual(len(fake.calls), 2)

    def test_rejected(self):
        cli, _ = self.client([(401, {"code": "u", "message": "x"}, None), (401, {"code": "u", "message": "x"}, None)])
        self.assertEqual(C.probe_token(cli)[0], 1)

    def test_unset(self):
        cli, fake = self.client([], token=None)
        self.assertEqual(C.probe_token(cli)[0], 2)
        self.assertEqual(fake.calls, [])

    def test_server_error_is_undecidable(self):
        cli, _ = self.client([(500, b"boom", None)])
        self.assertEqual(C.probe_token(cli)[0], 3)

    def test_network_error(self):
        def boom(spec, timeout):
            raise urllib.error.URLError("unreachable")
        cli = C.HubClient(token=TOKEN, token_env="X", transport=boom)
        self.assertEqual(C.probe_token(cli)[0], 3)

    def test_cli_probe_by_name_does_not_print_value(self):
        code, out, err, _ = run(["probe-token", "MY_TOKEN_VAR"], [(200, {}, None)], env={"MY_TOKEN_VAR": TOKEN})
        self.assertEqual(code, 0)
        self.assertIn("MY_TOKEN_VAR", out)
        self.assertNotIn(TOKEN, out + err)

    def test_cli_probe_unset_var_exits_2(self):
        code, out, _, calls = run(["probe-token", "MISSING_VAR"], env={})
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])
        self.assertIn("unset or empty", out)


class QueryTests(unittest.TestCase):
    def test_pairs_flatten(self):
        pairs = C.build_query_params([("a", None), ("b", [1, 2]), ("c", True), ("d", False), ("e", "x")])
        self.assertEqual(pairs, [("b", "1"), ("b", "2"), ("c", "true"), ("d", "false"), ("e", "x")])

    def test_issues_filters_serialise_and_table(self):
        page = {"items": [{"id": ID, "issue_no": 7, "status": "fixed", "nature": "functional_defect",
                           "severity": None, "component": "runtime", "assignee_display_name": "A\tB",
                           "title": "\u6807\u9898"}], "total": 1, "page": 2, "page_size": 20}
        argv = ["issues", "--component", "runtime", "--component", "stdlib", "--status", "fixed",
                "--has-poc", "true", "--created-timezone", "Asia/Shanghai", "--page", "2", "--severity", "unrated"]
        code, out, _, calls = run(argv, [(200, page, None)])
        self.assertEqual(code, 0)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(calls[0].url).query)
        self.assertEqual(q["component"], ["runtime", "stdlib"])
        self.assertEqual(q["has_poc"], ["true"])
        self.assertEqual(q["created_timezone"], ["Asia/Shanghai"])
        self.assertEqual(q["severity"], ["unrated"])
        self.assertIn("# page 2 size 20 total 1", out)
        self.assertIn("A B", out)
        self.assertEqual(calls[0].headers["Authorization"], "Bearer " + TOKEN)

    def test_global_flags_before_and_after_subcommand(self):
        page = {"items": [], "total": 0, "page": 1, "page_size": 20}
        for argv in (["--json", "issues"], ["issues", "--json"]):
            code, out, _, _ = run(argv, [(200, page, None)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["total"], 0)

    def test_enum_rejected_before_network(self):
        code, err = parse_fail(["issues", "--component", "nope"])
        self.assertEqual(code, 2)
        code, err = parse_fail(["issues", "--has-poc", "maybe"])
        self.assertEqual(code, 2)
        code, err = parse_fail(["issues", "--page-size", "1"])
        self.assertEqual(code, 2)
        self.assertIn("20", err)
        self.assertIn("50", err)
        self.assertIn("100", err)

    def test_page_size_valid_value(self):
        page = {"items": [], "total": 0, "page": 1, "page_size": 50}
        code, _, _, calls = run(["issues", "--page-size", "50"], [(200, page, None)])
        self.assertEqual(code, 0)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(calls[0].url).query)
        self.assertEqual(q["page_size"], ["50"])

    def test_assignees_eligible_rejects_project(self):
        code, _, _, calls = run(["assignees", "--eligible", "--project", "cangjie"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_filter_array_max_items_enforced(self):
        with tempfile.TemporaryDirectory() as d:
            out_zip = os.path.join(d, "out.zip")
            cases = (
                ["issues"] + ["--batch-id", ID] * 101,
                ["issues"] + ["--component", "runtime"] * 16,
                ["issues"] + ["--nature", "functional_defect"] * 7,
                ["issues"] + ["--status", "fixed"] * 6,
                ["issue-export", "--out", out_zip] + ["--issue-id", ID] * 101,
            )
            for argv in cases:
                code, _, _, calls = run(argv)
                self.assertEqual(code, 2, f"expected exit 2 for {argv[:4]}")
                self.assertEqual(calls, [])

    def test_issues_contract_mismatch_exits_1(self):
        code, _, _, _ = run(["issues"], [(200, b"not json", {"content-type": "text/plain"})])
        self.assertEqual(code, 1)
        code, _, _, _ = run(["issues"], [(200, [1, 2], None)])
        self.assertEqual(code, 1)
        code, _, _, _ = run(["issue-get", ID], [(200, b"not json", {"content-type": "text/plain"})])
        self.assertEqual(code, 1)


class HandshakeRetryTests(unittest.TestCase):
    def test_retries_transient_timeout_and_restores_timeout(self):
        conn = C._RetryingHTTPSConnection("example.com", timeout=30.0)
        fake_sock = mock.Mock()
        seen_timeouts = []

        def fake_connect(self_conn):
            seen_timeouts.append(self_conn.timeout)
            if len(seen_timeouts) < 3:
                raise TimeoutError("_ssl.c:993: The handshake operation timed out")
            self_conn.sock = fake_sock

        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            conn.connect()

        self.assertEqual(seen_timeouts, [8.0, 8.0, 8.0])
        self.assertEqual(sleep_mock.call_count, 2)
        self.assertEqual(conn.timeout, 30.0)
        fake_sock.settimeout.assert_called_once_with(30.0)

    def test_cert_verification_error_is_not_retried(self):
        conn = C._RetryingHTTPSConnection("example.com", timeout=30.0)
        attempts = []

        def fake_connect(self_conn):
            attempts.append(1)
            raise ssl.SSLCertVerificationError("bad cert")

        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            with self.assertRaises(ssl.SSLCertVerificationError):
                conn.connect()

        self.assertEqual(len(attempts), 1)
        sleep_mock.assert_not_called()
        self.assertEqual(conn.timeout, 30.0)

    def test_exhausts_attempts_and_raises(self):
        conn = C._RetryingHTTPSConnection("example.com", timeout=5.0)
        seen_timeouts = []

        def fake_connect(self_conn):
            seen_timeouts.append(self_conn.timeout)
            raise TimeoutError("handshake timed out")

        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            with self.assertRaises(TimeoutError):
                conn.connect()

        self.assertEqual(seen_timeouts, [5.0, 5.0, 5.0])
        self.assertEqual(sleep_mock.call_count, 2)
        self.assertEqual(conn.timeout, 5.0)

    def test_default_transport_connect_timeout_retries_exactly_3_times(self):
        attempts = []

        def fake_connect(self_conn):
            attempts.append(1)
            raise TimeoutError("handshake timed out")

        spec = C.HubClient(token=TOKEN).build_request("GET", "/api/v1/projects")
        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            with self.assertRaises(urllib.error.URLError):
                C.default_transport(spec, 30.0)

        self.assertEqual(len(attempts), 3)
        self.assertEqual(sleep_mock.call_count, 2)

    def test_default_transport_dns_gaierror_is_not_retried(self):
        attempts = []

        def fake_connect(self_conn):
            attempts.append(1)
            raise socket.gaierror(11001, "getaddrinfo failed")

        spec = C.HubClient(token=TOKEN).build_request("GET", "/api/v1/projects")
        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            with self.assertRaises(urllib.error.URLError):
                C.default_transport(spec, 30.0)

        self.assertEqual(len(attempts), 1)
        sleep_mock.assert_not_called()


class EditTests(unittest.TestCase):
    def dry(self, argv):
        code, out, _, calls = run(argv + ["--dry-run"])
        self.assertEqual(calls, [])
        return code, (json.loads(out) if out.strip() else None)

    def test_omitted_fields_absent_and_nulls_explicit(self):
        code, d = self.dry(["issue-edit", ID, "--row-version", "3", "--status", "fixed"])
        self.assertEqual(code, 0)
        self.assertEqual(d["json"], {"row_version": 3, "status": "fixed"})
        self.assertEqual(d["method"], "PATCH")
        _, d = self.dry(["issue-edit", ID, "--row-version", "3", "--clear-assignee", "--clear-gitcode-url",
                         "--null", "submodule"])
        self.assertEqual(d["json"], {"row_version": 3, "assignee_id": None,
                                     "gitcode_issue_url": None, "submodule": None})

    def test_collect_changes_deduplicates_nulls_and_rejects_conflicts(self):
        _, d = self.dry(["issue-edit", ID, "--row-version", "3", "--null", "assignee_id", "--clear-assignee",
                         "--null", "submodule", "--null", "submodule"])
        self.assertEqual(d["json"], {"row_version": 3, "assignee_id": None, "submodule": None})
        code, _, _, calls = run(["issue-edit", ID, "--row-version", "3", "--assignee-id", ID2, "--clear-assignee"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_bool_false_is_sent(self):
        _, d = self.dry(["issue-edit", ID, "--row-version", "1", "--compatibility-blocked", "false"])
        self.assertEqual(d["json"]["compatibility_blocked"], False)

    def test_requires_version_and_change(self):
        code, _, err, _ = run(["issue-edit", ID, "--status", "fixed", "--dry-run"])
        self.assertEqual(code, 2)
        self.assertIn("row-version", err)
        code, _, _, _ = run(["issue-edit", ID, "--row-version", "1", "--dry-run"])
        self.assertEqual(code, 2)
        code, _, _, _ = run(["issue-edit", ID, "--row-version", "1", "--fetch-version", "--status", "fixed", "--dry-run"])
        self.assertEqual(code, 2)

    def test_fetch_version_then_patch_and_sync_warning(self):
        responses = [
            (200, {"id": ID, "row_version": 7}, None),
            (200, {"id": ID, "row_version": 8,
                   "gitcode_sync_failures": [{"issue_id": ID, "issue_no": 5, "issue_url": "u", "code": "x"}]}, None),
        ]
        code, _, err, calls = run(["issue-edit", ID, "--fetch-version", "--status", "fixed"], responses)
        self.assertEqual(code, 0)
        self.assertEqual([c.method for c in calls], ["GET", "PATCH"])
        self.assertEqual(calls[1].json_body, {"row_version": 7, "status": "fixed"})
        self.assertIn("Warning:", err)
        self.assertIn("issue-assign-sync", err)

    def test_fetch_version_contract_mismatch_exits_1(self):
        for bad_resp in (
            (200, b"not json", {"content-type": "text/plain"}),
            (200, {"id": ID}, None),
            (200, ["list"], None),
        ):
            code, _, _, calls = run(["issue-edit", ID, "--fetch-version", "--status", "fixed"], [bad_resp])
            self.assertEqual(code, 1)
            self.assertEqual(len(calls), 1)

    def test_issue_edit_body_file_mutual_exclusions(self):
        with tempfile.TemporaryDirectory() as d:
            with_ver = os.path.join(d, "with_ver.json")
            no_ver = os.path.join(d, "no_ver.json")
            with open(with_ver, "w", encoding="utf-8") as f:
                json.dump({"row_version": 5, "status": "fixed"}, f)
            with open(no_ver, "w", encoding="utf-8") as f:
                json.dump({"status": "fixed"}, f)

            for extra in (
                ["--status", "fixed"],
                ["--null", "submodule"],
                ["--clear-assignee"],
                ["--clear-gitcode-url"],
                ["--row-version", "5"],
                ["--fetch-version"],
            ):
                code, _, _, calls = run(["issue-edit", ID, "--body-file", with_ver] + extra)
                self.assertEqual(code, 2, f"expected exit 2 for extra={extra}")
                self.assertEqual(calls, [])

            _, dr = self.dry(["issue-edit", ID, "--body-file", with_ver])
            self.assertEqual(dr["json"], {"row_version": 5, "status": "fixed"})
            _, dr = self.dry(["issue-edit", ID, "--body-file", no_ver, "--row-version", "9"])
            self.assertEqual(dr["json"], {"row_version": 9, "status": "fixed"})

    def test_text_from_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "n.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write("\u5907\u6ce8\n\u7b2c\u4e8c\u884c")
            _, dr = self.dry(["note-add", ID, "--body", "@" + p])
            self.assertEqual(dr["json"], {"body": "\u5907\u6ce8\n\u7b2c\u4e8c\u884c"})
            _, dr = self.dry(["note-add", ID, "--body", "@@literal"])
            self.assertEqual(dr["json"], {"body": "@literal"})

    def test_verbatim_at_fields_do_not_read_files(self):
        with tempfile.TemporaryDirectory() as d:
            file_path = os.path.join(d, "f")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("FROM_FILE")
            old_cwd = os.getcwd()
            try:
                os.chdir(d)
                code, _, _, calls = run(["issues", "--q", "@f", "--submodule", "@f"],
                                        [(200, {"items": [], "total": 0, "page": 1, "page_size": 20}, None)])
                self.assertEqual(code, 0)
                q = urllib.parse.parse_qs(urllib.parse.urlparse(calls[0].url).query)
                self.assertEqual(q["q"], ["@f"])
                self.assertEqual(q["submodule"], ["@f"])

                _, dr = self.dry(["issue-edit", ID, "--row-version", "1", "--title", "@f",
                                  "--submodule", "@f", "--gitcode-issue-url", "@f",
                                  "--description-md", "@f", "--note-body", "@f"])
                self.assertEqual(dr["json"]["title"], "@f")
                self.assertEqual(dr["json"]["submodule"], "@f")
                self.assertEqual(dr["json"]["gitcode_issue_url"], "@f")
                self.assertEqual(dr["json"]["description_md"], "FROM_FILE")
                self.assertEqual(dr["json"]["note_body"], "FROM_FILE")

                _, dr = self.dry(["issue-split", ID, "--row-version", "1", "--report-id", ID2,
                                  "--title", "@f", "--description-md", "@f", "--reason", "@f"])
                self.assertEqual(dr["json"]["issue"]["title"], "@f")
                self.assertEqual(dr["json"]["issue"]["description_md"], "FROM_FILE")
                self.assertEqual(dr["json"]["reason"], "FROM_FILE")

                _, dr = self.dry(["gitcode-create", ID, "--repository", "cangjie_compiler",
                                  "--revision", "@f", "--title", "@f", "--value", "k=@f", "--value", "lit=@@f"])
                self.assertEqual(dr["json"]["revision"], "@f")
                self.assertEqual(dr["json"]["title"], "@f")
                self.assertEqual(dr["json"]["values"], {"k": "FROM_FILE", "lit": "@f"})

                _, dr = self.dry(["gitcode-tracking-set", ID, "--row-version", "1",
                                  "--issue-url", "@f", "--manual-pr", "@f"])
                self.assertEqual(dr["json"]["issue_url"], "@f")
                self.assertEqual(dr["json"]["manual_prs"], ["@f"])

                _, dr = self.dry(["closure-review-set", ID, "--result", "thorough", "--detail", "@f"])
                self.assertEqual(dr["json"]["detail"], "FROM_FILE")
                _, dr = self.dry(["closure-correction-submit", ID, "--reason", "@f"])
                self.assertEqual(dr["json"]["reason"], "FROM_FILE")
                _, dr = self.dry(["closure-correction-review", ID, "--decision", "approve", "--comment", "@f"])
                self.assertEqual(dr["json"]["comment"], "FROM_FILE")
                _, dr = self.dry(["rn-approval-submit", ID, "--problem-summary", "@f",
                                  "--impact-analysis", "@f", "--workaround", "@f"])
                self.assertEqual(dr["json"], {"problem_summary": "FROM_FILE",
                                              "impact_analysis": "FROM_FILE", "workaround": "FROM_FILE"})
                _, dr = self.dry(["rn-approval-review", ID, "--decision", "reject", "--comment", "@f"])
                self.assertEqual(dr["json"]["comment"], "FROM_FILE")
            finally:
                os.chdir(old_cwd)

    def test_assign_exclusive(self):
        _, d = self.dry(["issue-assign", ID, "--row-version", "2", "--unassign"])
        self.assertEqual(d["json"], {"row_version": 2, "assignee_id": None})
        code, _, _, _ = run(["issue-assign", ID, "--row-version", "2", "--dry-run"])
        self.assertEqual(code, 2)
        code, _, _, _ = run(["issue-assign", ID, "--row-version", "2", "--unassign", "--assignee-id", ID2, "--dry-run"])
        self.assertEqual(code, 2)

    def test_bulk_edit_and_body_file_exclusions(self):
        _, d = self.dry(["issue-bulk-edit", "--item", ID + ":3", "--item", ID2 + ":4", "--status", "fixed"])
        self.assertEqual(d["json"], {"items": [{"issue_id": ID, "row_version": 3},
                                                {"issue_id": ID2, "row_version": 4}],
                                     "changes": {"status": "fixed"}})
        with tempfile.TemporaryDirectory() as d_tmp:
            p = os.path.join(d_tmp, "bulk.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"items": [{"issue_id": ID, "row_version": 1}], "changes": {"status": "fixed"}}, f)
            for extra in (["--item", ID + ":1"], ["--status", "fixed"], ["--null", "submodule"], ["--clear-assignee"]):
                code, _, _, calls = run(["issue-bulk-edit", "--body-file", p] + extra)
                self.assertEqual(code, 2)
                self.assertEqual(calls, [])
            _, dr = self.dry(["issue-bulk-edit", "--body-file", p])
            self.assertEqual(dr["json"]["changes"], {"status": "fixed"})

    def test_merge_body(self):
        _, d = self.dry(["issue-merge", "--survivor", ID + ":1", "--source", ID2 + ":2", "--reason", "dup"])
        self.assertEqual(d["json"]["survivor"], {"issue_id": ID, "row_version": 1})
        self.assertEqual(d["json"]["sources"], [{"issue_id": ID2, "row_version": 2}])

    def test_split_component_validation(self):
        base = ["issue-split", ID, "--row-version", "1", "--report-id", ID2, "--title", "t",
                "--description-md", "d", "--reason", "r"]
        for bad in ("arkui", "arkts_interop", "system_api"):
            code, _ = parse_fail(base + ["--component", bad, "--dry-run"])
            self.assertEqual(code, 2)
        _, d = self.dry(base + ["--component", "runtime"])
        self.assertEqual(d["json"]["issue"]["component"], "runtime")
        self.assertEqual(d["json"]["report_ids"], [ID2])
        _, d = self.dry(base)
        self.assertNotIn("component", d["json"]["issue"])

    def test_closure_review_set_and_clear_detail(self):
        _, d = self.dry(["closure-review-set", ID, "--clear"])
        self.assertEqual(d["json"], {"result": None})
        _, d = self.dry(["closure-review-set", ID, "--result", "thorough", "--detail", "ok"])
        self.assertEqual(d["json"], {"result": "thorough", "detail": "ok"})
        _, d = self.dry(["closure-review-set", ID, "--result", "thorough", "--clear-detail"])
        self.assertEqual(d["json"], {"result": "thorough", "detail": None})
        code, _, _, calls = run(["closure-review-set", ID, "--result", "thorough", "--detail", "ok", "--clear-detail"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])
        code, _, _, _ = run(["closure-review-set", ID, "--dry-run"])
        self.assertEqual(code, 2)

    def test_tracking_set_requires_url_choice_and_clear_manual_prs(self):
        _, d = self.dry(["gitcode-tracking-set", ID, "--row-version", "1", "--clear-issue-url"])
        self.assertEqual(d["json"], {"row_version": 1, "issue_url": None})
        _, d = self.dry(["gitcode-tracking-set", ID, "--row-version", "1", "--issue-url", "https://x/y",
                         "--manual-pr", "https://x/pr/1"])
        self.assertEqual(d["json"]["manual_prs"], ["https://x/pr/1"])
        _, d = self.dry(["gitcode-tracking-set", ID, "--row-version", "1", "--clear-issue-url", "--clear-manual-prs"])
        self.assertEqual(d["json"], {"row_version": 1, "issue_url": None, "manual_prs": None})
        code, _, _, calls = run(["gitcode-tracking-set", ID, "--row-version", "1", "--clear-issue-url",
                                 "--manual-pr", "https://x/pr/1", "--clear-manual-prs"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_gitcode_create_values_and_body_file(self):
        _, d = self.dry(["gitcode-create", ID, "--repository", "cangjie_compiler", "--revision", "main",
                         "--title", "T", "--value", "a=1", "--value", "b=x", "--value", "b=y"])
        self.assertEqual(d["json"]["values"], {"a": "1", "b": ["x", "y"]})

        with tempfile.TemporaryDirectory() as d_tmp:
            p = os.path.join(d_tmp, "gc.json")
            payload = {"repository": "cangjie_compiler", "revision": "main", "title": "T", "values": {"a": "1"}}
            with open(p, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            _, dr = self.dry(["gitcode-create", ID, "--body-file", p])
            self.assertEqual(dr["json"], payload)
            for extra in (
                ["--repository", "cangjie_compiler"],
                ["--revision", "main"],
                ["--title", "T"],
                ["--value", "a=1"],
            ):
                code, _, _, calls = run(["gitcode-create", ID, "--body-file", p] + extra)
                self.assertEqual(code, 2)
                self.assertEqual(calls, [])

        for missing in (
            ["--revision", "main", "--title", "T"],
            ["--repository", "cangjie_compiler", "--title", "T"],
            ["--repository", "cangjie_compiler", "--revision", "main"],
        ):
            code, _, _, calls = run(["gitcode-create", ID] + missing)
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])

    def test_openapi_length_and_newline_alignment(self):
        long_text = "x" * 20000
        _, dr = self.dry(["closure-correction-submit", ID, "--reason", long_text])
        self.assertEqual(len(dr["json"]["reason"]), 20000)
        _, dr = self.dry(["closure-correction-review", ID, "--decision", "approve", "--comment", long_text])
        self.assertEqual(len(dr["json"]["comment"]), 20000)
        _, dr = self.dry(["rn-approval-review", ID, "--decision", "approve", "--comment", long_text])
        self.assertEqual(len(dr["json"]["comment"]), 20000)
        _, dr = self.dry(["rn-approval-submit", ID, "--problem-summary", long_text,
                          "--impact-analysis", long_text, "--workaround", long_text])
        self.assertEqual(len(dr["json"]["problem_summary"]), 20000)
        self.assertEqual(len(dr["json"]["impact_analysis"]), 20000)
        self.assertEqual(len(dr["json"]["workaround"]), 20000)

        t256_nl = "a\n" + ("b" * 254)
        _, dr = self.dry(["issue-edit", ID, "--row-version", "1", "--title", t256_nl])
        self.assertEqual(dr["json"]["title"], t256_nl)
        _, dr = self.dry(["issue-split", ID, "--row-version", "1", "--report-id", ID2,
                          "--title", t256_nl, "--description-md", "d", "--reason", "r"])
        self.assertEqual(dr["json"]["issue"]["title"], t256_nl)
        self.assertEqual(parse_fail(["issue-edit", ID, "--row-version", "1", "--title", "x" * 257])[0], 2)
        self.assertEqual(parse_fail(["issue-edit", ID, "--row-version", "1", "--title", ""])[0], 2)
        self.assertEqual(parse_fail(["issue-split", ID, "--row-version", "1", "--report-id", ID2,
                                     "--title", "x" * 257, "--description-md", "d", "--reason", "r"])[0], 2)

        _, dr = self.dry(["gitcode-create", ID, "--repository", "cangjie_compiler", "--revision", "r" * 64,
                          "--title", "t" * 255])
        self.assertEqual(len(dr["json"]["title"]), 255)
        self.assertEqual(len(dr["json"]["revision"]), 64)
        self.assertEqual(parse_fail(["gitcode-create", ID, "--repository", "cangjie_compiler", "--revision", "main",
                                     "--title", "t" * 256])[0], 2)
        self.assertEqual(parse_fail(["gitcode-create", ID, "--repository", "cangjie_compiler", "--revision", "main",
                                     "--title", "a\nb"])[0], 2)
        self.assertEqual(parse_fail(["gitcode-create", ID, "--repository", "cangjie_compiler", "--revision", "main",
                                     "--title", "a\rb"])[0], 2)
        self.assertEqual(parse_fail(["gitcode-create", ID, "--repository", "cangjie_compiler", "--revision", "r" * 65,
                                     "--title", "ok"])[0], 2)

        _, dr = self.dry(["issue-edit", ID, "--row-version", "1", "--submodule", "m" * 128])
        self.assertEqual(len(dr["json"]["submodule"]), 128)
        self.assertEqual(parse_fail(["issue-edit", ID, "--row-version", "1", "--submodule", "m" * 129])[0], 2)
        self.assertEqual(parse_fail(["issue-edit", ID, "--row-version", "1", "--submodule", "a\nb"])[0], 2)
        self.assertEqual(parse_fail(["issue-edit", ID, "--row-version", "1", "--submodule", "a\rb"])[0], 2)

        code, _, _, _ = run(["issues", "--q", "q\n" + ("x" * 254), "--submodule", "s" * 128],
                            [(200, {"items": [], "total": 0, "page": 1, "page_size": 20}, None)])
        self.assertEqual(code, 0)
        self.assertEqual(parse_fail(["issues", "--q", "x" * 257])[0], 2)
        self.assertEqual(parse_fail(["issues", "--submodule", "s" * 129])[0], 2)


class ErrorTests(unittest.TestCase):
    def test_conflict_with_merged_target(self):
        body = {"code": "issue_merged", "message": "merged", "merged_into_id": ID2}
        code, _, err, calls = run(["issue-get", ID], [(409, body, None)])
        self.assertEqual(code, 1)
        self.assertIn(ID2, err)
        self.assertEqual(len(calls), 1, "409 must never be retried automatically")

    def test_row_version_conflict_hint(self):
        err = C.parse_archive_error(409, json.dumps({"code": "stale", "message": "m"}).encode())
        self.assertIn("row_version", err.hint)

    def test_browser_required_403_hint(self):
        body = json.dumps({"code": "browser_required",
                           "message": "GitCode publishing requires a browser session."}).encode()
        err = C.parse_archive_error(403, body)
        self.assertEqual(err.code, "browser_required")
        self.assertIn("browser session", err.hint)

    def test_payload_too_large(self):
        err = C.parse_archive_error(413, json.dumps({"code": "big", "message": "m", "limit_bytes": 1024}).encode())
        self.assertEqual(err.limit_bytes, 1024)
        self.assertIn("1024", str(err))

    def test_validation_location_and_errors(self):
        body = {"code": "validation_error", "message": "bad", "location": ["body", "title"],
                "errors": [{"msg": "too long"}]}
        code, _, err, _ = run(["issue-get", ID], [(422, body, None)])
        self.assertEqual(code, 1)
        self.assertIn("body.title", err)
        self.assertIn("too long", err)

    def test_non_json_error_body(self):
        e = C.parse_archive_error(502, b"<html>bad gateway</html>")
        self.assertEqual(e.status, 502)
        self.assertIn("bad gateway", e.message)

    def test_error_never_contains_token(self):
        code, out, err, _ = run(["issue-get", ID], [(401, {"code": "unauthorized", "message": "no"}, None)])
        self.assertEqual(code, 1)
        self.assertNotIn(TOKEN, out + err)
        self.assertIn("probe-token", err)

    def test_network_error_exit_3(self):
        def boom(spec, timeout):
            raise urllib.error.URLError("down")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hub.main(["projects"], environ=ENV, transport=boom)
        self.assertEqual(code, 3)

    def test_incomplete_read_is_hub_error_exit_3(self):
        def cut(spec, timeout):
            raise http.client.IncompleteRead(b"abc", 10)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hub.main(["projects"], environ=ENV, transport=cut)
        self.assertEqual(code, 3)
        self.assertIn("Network error", err.getvalue())
        self.assertIn("IncompleteRead", err.getvalue())

    def test_incomplete_read_on_write_gives_verify_hint(self):
        def cut(spec, timeout):
            raise http.client.IncompleteRead(b"", 10)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hub.main(["issue-edit", ID, "--row-version", "1", "--status", "fixed"],
                            environ=ENV, transport=cut)
        self.assertEqual(code, 3)
        self.assertIn("verify whether the change took effect", err.getvalue())

    def test_internal_cli_bugs_are_not_swallowed(self):
        for exc in (ValueError("bug"), KeyError("bug"), TypeError("bug")):
            with mock.patch.object(hub.COMMANDS["projects"], "fn", side_effect=exc):
                with self.assertRaises(type(exc)):
                    hub.main(["projects"], environ=ENV, transport=Fake())


class TransportRetryAndGzipTests(unittest.TestCase):
    def test_get_retries_on_incomplete_read_and_decodes_gzip(self):
        payload = json.dumps({"ok": True}).encode("utf-8")
        gz = gzip.compress(payload)
        seen_headers = []

        class FakeResp:
            status = 200
            headers = {"Content-Type": "application/json", "Content-Encoding": "gzip"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return gz

        class FakeOpener:
            def __init__(self):
                self.calls = 0

            def open(self, req, timeout=None):
                self.calls += 1
                seen_headers.append(dict(req.header_items()))
                if self.calls == 1:
                    raise http.client.IncompleteRead(b"x", 10)
                return FakeResp()

        opener = FakeOpener()
        spec = C.HubClient(token=TOKEN).build_request("GET", "/api/v1/projects")
        with mock.patch.object(C.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            status, headers, body = C.default_transport(spec, 30.0)

        self.assertEqual(status, 200)
        self.assertEqual(body, payload)
        self.assertNotIn("content-encoding", headers)
        self.assertEqual(opener.calls, 2)
        sleep_mock.assert_called_once()
        self.assertEqual(seen_headers[0].get("Accept-encoding"), "gzip")

    def test_get_retries_3_times_on_connection_reset_then_raises(self):
        class FakeOpener:
            def __init__(self):
                self.calls = 0

            def open(self, req, timeout=None):
                self.calls += 1
                raise ConnectionResetError("reset")

        opener = FakeOpener()
        spec = C.HubClient(token=TOKEN).build_request("GET", "/api/v1/projects")
        with mock.patch.object(C.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(C.time, "sleep") as sleep_mock:
            with self.assertRaises(ConnectionResetError):
                C.default_transport(spec, 30.0)

        self.assertEqual(opener.calls, 3)
        self.assertEqual(sleep_mock.call_count, 2)

    def test_post_does_not_retry_on_midstream_errors(self):
        for err_cls in (http.client.IncompleteRead, ConnectionResetError):
            class FakeOpener:
                def __init__(self, cls):
                    self.calls = 0
                    self.cls = cls

                def open(self, req, timeout=None):
                    self.calls += 1
                    if self.cls is http.client.IncompleteRead:
                        raise http.client.IncompleteRead(b"", 10)
                    raise ConnectionResetError("reset")

            opener = FakeOpener(err_cls)
            spec = C.HubClient(token=TOKEN).build_request("POST", "/api/v1/issues/" + ID + "/notes",
                                                          json_body={"body": "hi"})
            with mock.patch.object(C.urllib.request, "build_opener", return_value=opener), \
                    mock.patch.object(C.time, "sleep") as sleep_mock:
                with self.assertRaises(err_cls):
                    C.default_transport(spec, 30.0)

            self.assertEqual(opener.calls, 1)
            sleep_mock.assert_not_called()

    def test_http_error_gzip_decoded(self):
        payload = json.dumps({"code": "invalid_request", "message": "bad"}).encode("utf-8")
        gz = gzip.compress(payload)
        err = urllib.error.HTTPError(
            "https://cangjie-issue-hub.99se.cn/api/v1/projects", 422, "Unprocessable",
            {"Content-Type": "application/json", "Content-Encoding": "gzip"}, io.BytesIO(gz)
        )

        class FakeOpener:
            def open(self, req, timeout=None):
                raise err

        spec = C.HubClient(token=TOKEN).build_request("GET", "/api/v1/projects")
        with mock.patch.object(C.urllib.request, "build_opener", return_value=FakeOpener()):
            status, headers, body = C.default_transport(spec, 30.0)

        self.assertEqual(status, 422)
        self.assertEqual(body, payload)
        self.assertNotIn("content-encoding", headers)

    def test_204_empty_body(self):
        code, out, _, calls = run(["note-delete", ID, ID2], [(204, b"", None)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"status": 204})
        self.assertEqual(calls[0].method, "DELETE")


class UploadTests(unittest.TestCase):
    def test_multipart_encoding(self):
        body, ctype = C.encode_multipart_file("file", "a.zip", b"PK\x03\x04data", "application/zip")
        self.assertTrue(ctype.startswith("multipart/form-data; boundary="))
        boundary = ctype.split("boundary=", 1)[1]
        self.assertIn(b'name="file"; filename="a.zip"', body)
        self.assertIn(b"PK\x03\x04data", body)
        self.assertTrue(body.endswith(("--" + boundary + "--\r\n").encode()))

    def test_multipart_rejects_invalid_field_name(self):
        for bad in ("", 'a"b', "a\rb", "a\nb"):
            with self.assertRaises(C.UsageError):
                C.encode_multipart_file(bad, "a.zip", b"x")

    def test_import_commit_header_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pkg.zip")
            with open(p, "wb") as f:
                f.write(b"PK\x03\x04")
            code, _ = parse_fail(["import-commit", "--file", p, "--preview-sha256", "XYZ", "--dry-run"])
            self.assertEqual(code, 2)
            code, _, err, calls = run(["import-commit", "--file", p, "--project", "bscangjie",
                                       "--preview-sha256", SHA.upper()],
                                      [(200, {"batch_id": ID, "created": 1, "attached": 0, "items": []}, None)])
            self.assertEqual(code, 0)
            spec = calls[0]
            self.assertEqual(spec.headers["X-Import-Preview-Sha256"], SHA)
            self.assertTrue(spec.headers["Content-Type"].startswith("multipart/form-data"))
            self.assertIn("project=bscangjie", spec.url)
            self.assertNotIn("Warning:", err)
            code, _, err, _ = run(["import-commit", "--file", p, "--dry-run"])
            self.assertEqual(code, 0)
            self.assertIn("--preview-sha256", err)

    def test_poc_upload_dry_run_and_live_uses_zip_part(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "poc.zip")
            with open(p, "wb") as f:
                f.write(b"12345")
            code, out, _, calls = run(["closure-poc-upload", ID, "--file", p, "--dry-run"])
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            self.assertEqual(json.loads(out)["multipart"], {"field": "file", "filename": "poc.zip", "bytes": 5})

            code, _, _, calls = run(["closure-poc-upload", ID, "--file", p], [(200, {"ok": True}, None)])
            self.assertEqual(code, 0)
            self.assertEqual(calls[0].method, "PUT")
            self.assertIn(b'name="file"; filename="poc.zip"', calls[0].body)
            self.assertIn(b"Content-Type: application/zip", calls[0].body)


class OutputTests(unittest.TestCase):
    def test_binary_download_and_overwrite_guard(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "plan.xlsx")
            code, _, _, calls = run(["plan-xlsx", "--out", p], [(200, b"XLSXBYTES", None)])
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 1)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), b"XLSXBYTES")
            code, _, err, calls = run(["plan-xlsx", "--out", p], [(200, b"NEW", None)])
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertIn("--overwrite", err)
            code, _, _, calls = run(["plan-xlsx", "--out", p, "--overwrite"], [(200, b"NEW", None)])
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 1)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), b"NEW")

    def test_binary_download_3xx_returns_location_without_creating_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "redirected.bin")
            code, out, _, calls = run(
                ["attachment-download", ID, "--out", p],
                [(302, b"redirect", {"location": "https://cdn.example/file.bin"})],
            )
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 1)
            data = json.loads(out)
            self.assertEqual(data["status"], 302)
            self.assertEqual(data["location"], "https://cdn.example/file.bin")
            self.assertFalse(os.path.exists(p))

    def test_save_binary_oserror_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err, _ = run(["plan-xlsx", "--out", d, "--overwrite"], [(200, b"XLSXBYTES", None)])
            self.assertEqual(code, 2)
            self.assertIn("Failed to write", err)

    def test_request_unified_execute_handles_out_3xx_non_json_and_empty_body(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "raw.bin")
            code, _, _, calls = run(["request", "GET", "/api/v1/plan-reports/plan.xlsx", "--out", p],
                                    [(200, b"BIN", None)])
            self.assertEqual(code, 0)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), b"BIN")

            code, _, _, calls = run(["request", "GET", "/api/v1/plan-reports/plan.xlsx", "--out", p],
                                    [(200, b"NEW", None)])
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])

            p2 = os.path.join(d, "redir.bin")
            code, out, _, _ = run(["request", "GET", "/api/v1/attachments/" + ID + "/download", "--out", p2],
                                  [(302, b"", {"location": "https://cdn.example/x"})])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["status"], 302)
            self.assertFalse(os.path.exists(p2))

        code, out, _, _ = run(["request", "GET", "/api/v1/projects"],
                              [(200, b"plain text", {"content-type": "text/plain"})])
        self.assertEqual(code, 0)
        self.assertIn("Non-JSON response", json.loads(out)["hint"])

        code, out, _, _ = run(["request", "DELETE", "/api/v1/issues/" + ID + "/notes/" + ID2],
                              [(204, b"", None)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"status": 204})

    def test_issued_token_is_masked_unless_revealed(self):
        issued = {"id": ID, "name": "n", "token": "SUPERSECRETVALUE"}
        argv = ["request", "POST", "/api/v1/personal-tokens", "--body", '{"name":"n"}']
        code, out, err, calls = run(argv, [(201, issued, None)])
        self.assertEqual(code, 0)
        self.assertNotIn("SUPERSECRETVALUE", out + err)
        self.assertIn("***", out)
        self.assertEqual(calls[0].json_body, {"name": "n"})
        code, out, _, _ = run(argv + ["--reveal-token"], [(201, issued, None)])
        self.assertIn("SUPERSECRETVALUE", out)

    def test_redirect_is_not_followed(self):
        code, out, _, _ = run(["request", "GET", "/api/v1/auth/gitcode/login"],
                              [(307, b"", {"location": "https://gitcode.com/oauth"})])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["location"], "https://gitcode.com/oauth")

    def test_issue_get_with_extras_combines(self):
        responses = [(200, {"id": ID, "row_version": 1}, None), (200, [{"body": "n"}], None)]
        code, out, _, calls = run(["issue-get", ID, "--with-notes"], responses)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(set(data), {"issue", "notes"})
        self.assertTrue(calls[1].url.endswith(f"/issues/{ID}/notes"))

    def test_admin_export_format_and_filter_exclusions(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.zip")
            code, _, _, calls = run(["issue-export", "--admin", "--format", "csv", "--out", p])
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            for bad in (["--project", "cangjie"], ["--q", "kw"], ["--issue-id", ID]):
                code, _, _, calls = run(["issue-export", "--admin", "--out", p] + bad)
                self.assertEqual(code, 2)
                self.assertEqual(calls, [])
            code, _, _, calls = run(["issue-export", "--format", "json", "--out", p])
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            code, _, _, calls = run(["issue-export", "--admin", "--format", "json", "--out", p],
                                    [(200, b"PK", None)])
            self.assertEqual(code, 0)
            self.assertIn("/admin/issues/export", calls[0].url)


if __name__ == "__main__":
    unittest.main(verbosity=2)

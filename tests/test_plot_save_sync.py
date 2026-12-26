"""Offline checks of the Actions queue consumer. No requests are sent."""

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import call, patch
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("plot_sync", ROOT / "PlotStudio/backup/sync.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

CF = [43, 0.425, 67.5, 1, 0, 0, 0, 1, 0, 0, 0, 1]
PART = {"kind": "Item", "cf": CF}
QUEUE_TOKEN, GITHUB_TOKEN = "oidc-test", "test-github"


def blueprint(parts):
    data = {"format": "plotcopier-1", "name": "Café", "parts": parts}
    return json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\r\n"


def name(raw):
    return "17-" + hashlib.sha256(raw).hexdigest()[:32] + ".json"


RAW = blueprint([{"kind": kind, "cf": CF} for kind in ("Wall", "Floor", "Item", "Roof", "UnknownOpening")])
FILE = name(RAW)
URL = sync.CONTENTS + FILE
META = call("GET", URL + "?ref=main", GITHUB_TOKEN)
DONE = call("POST", sync.WORKER + "/done/" + FILE, QUEUE_TOKEN, body=b"")


class SaveSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Git itself supplies the reference object ID. hash-object without -w is read-only.
        sha = subprocess.check_output(["git", "hash-object", "--stdin"], input=RAW).decode().strip()
        cls.verified = json.dumps({"type": "file", "sha": sha}).encode()

    def test_exact_bytes_create_then_read_before_ack(self):
        with patch.object(sync, "request", side_effect=[
            RAW, sync.HttpError(404), b"{}", self.verified, b'{"ok":true}'
        ]) as request:
            sync.publish(FILE, QUEUE_TOKEN, GITHUB_TOKEN)
        first, get, put, readback, done = request.call_args_list
        self.assertEqual(first, call("GET", sync.WORKER + "/queue/" + FILE, QUEUE_TOKEN, limit=8388608))
        self.assertEqual((get, readback, done), (META, META, DONE))
        self.assertEqual(put.args, ("PUT", URL, GITHUB_TOKEN))
        body = json.loads(put.kwargs["body"])
        self.assertEqual(body["branch"], "main")
        self.assertNotIn("sha", body)
        self.assertEqual(base64.b64decode(body["content"]), RAW)

    def test_retry_and_concurrent_identical_writes(self):
        for code in (None, 409, 422):
            before = [sync.HttpError(404), sync.HttpError(code)] if code else []
            with self.subTest(code=code), patch.object(sync, "request", side_effect=[
                RAW, *before, self.verified, b'{"ok":true}'
            ]) as request:
                sync.publish(FILE, QUEUE_TOKEN, GITHUB_TOKEN)
                self.assertEqual(request.call_args_list[-2:], [META, DONE])
                self.assertEqual(sum(c.args[0] == "PUT" for c in request.call_args_list), int(bool(code)))

    def test_never_ack_conflict_unverified_or_failed_write(self):
        conflict = b'{"type":"file","sha":"wrong"}'
        for responses in (
            [conflict], [sync.HttpError(403)], [sync.HttpError(404), sync.HttpError(500)],
            [sync.HttpError(404), sync.HttpError(409), conflict],
            [sync.HttpError(404), b"{}", conflict], [sync.HttpError(404), b"{}", sync.HttpError(404)],
            [sync.HttpError(404), b"{}", TimeoutError()],
        ):
            with self.subTest(total=len(responses)), patch.object(sync, "request", side_effect=[RAW, *responses]) as req:
                with self.assertRaises((sync.SyncError, TimeoutError)):
                    sync.publish(FILE, QUEUE_TOKEN, GITHUB_TOKEN)
                self.assertEqual(req.call_count, len(responses) + 1)
                self.assertNotIn(DONE, req.call_args_list)
        with patch.object(sync, "request", side_effect=[RAW, self.verified, b'{"ok":false}']):
            with self.assertRaises(sync.SyncError):
                sync.publish(FILE, QUEUE_TOKEN, GITHUB_TOKEN)

    def test_reject_unsafe_queue_entries_before_network(self):
        with patch.object(sync, "request") as request:
            for filename in (None, {}, "index.json", "../" + FILE, FILE + "\n", FILE.upper(),
                             "x" * 57 + FILE, FILE + "?q=1", "foo%2f" + FILE):
                with self.subTest(filename=filename), self.assertRaises(sync.SyncError):
                    sync.publish(filename, QUEUE_TOKEN, GITHUB_TOKEN)
            request.assert_not_called()

    def test_malformed_save_never_reaches_github(self):
        for data in (
            b"\xff", b"not JSON", b"{}", RAW.replace(b"plotcopier-1", b"bogus"),
            blueprint([]), blueprint([PART] * 12001), blueprint([{"kind": "Script", "cf": CF}]),
            blueprint([None]), blueprint([{"kind": "Item"}]), blueprint([dict(PART, cf=CF[:-1])]),
            blueprint([dict(PART, cf=[False] + CF[1:])]),
            blueprint([dict(PART, cf=[float("nan")] + CF[1:])]),
            RAW.replace(b"0.425", b"1e999"), b" " * (sync.MAX_BYTES + 1),
        ):
            with self.subTest(size=len(data)), patch.object(sync, "request", return_value=data) as request:
                with self.assertRaises((ValueError, sync.SyncError)):
                    sync.publish(name(data), QUEUE_TOKEN, GITHUB_TOKEN)
                self.assertEqual(request.call_count, 1)
        with patch.object(sync, "request", return_value=RAW + b" ") as request:
            with self.assertRaisesRegex(sync.SyncError, "checksum"):
                sync.publish(FILE, QUEUE_TOKEN, GITHUB_TOKEN)
            self.assertEqual(request.call_count, 1)
        data = blueprint([PART] * 12000).ljust(sync.MAX_BYTES, b" ")
        sync.validate(name(data), data)

    def test_oidc_credentials_and_failure_isolation(self):
        env = {
            "GITHUB_REPOSITORY": sync.REPO, "GITHUB_REF": "refs/heads/main", "GITHUB_TOKEN": GITHUB_TOKEN,
            "ACTIONS_ID_TOKEN_REQUEST_URL": "https://actions.example/id?v=1",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "runner-token",
        }
        log = io.StringIO()
        with patch.dict(os.environ, env), contextlib.redirect_stdout(log), patch.object(sync, "request", side_effect=[
            json.dumps({"value": QUEUE_TOKEN}), json.dumps({"files": ["../untrusted", "x-" + FILE, FILE]}),
            RAW, b'{"type":"file","sha":"wrong"}', RAW, self.verified, b'{"ok":true}',
        ]) as request:
            self.assertEqual(sync.main(), 1)
            self.assertEqual(request.call_args_list[:2], [
                call("GET", "https://actions.example/id?v=1&audience=plotstudio-saves", "runner-token"),
                call("GET", sync.WORKER + "/queue", QUEUE_TOKEN),
            ])
            self.assertEqual(request.call_args_list[-1], DONE)
            for value in ("untrusted", "runner-token", QUEUE_TOKEN, GITHUB_TOKEN):
                self.assertNotIn(value, log.getvalue())
            for field in ("GITHUB_REPOSITORY", "GITHUB_REF"):
                with patch.dict(os.environ, {field: "other"}), self.assertRaises(sync.SyncError):
                    sync.main()

    def test_transport_timeout_size_and_redirect_guard(self):
        with patch.object(sync.urllib.request, "build_opener") as build:
            send = build.return_value.open
            send.return_value.__enter__.return_value.read.return_value = b"long"
            with self.assertRaisesRegex(sync.SyncError, "too large"):
                sync.request("GET", URL, GITHUB_TOKEN, limit=3)
            self.assertEqual(send.call_args.kwargs["timeout"], 30)
            self.assertEqual(send.call_args.args[0].get_header("Authorization"), "Bearer " + GITHUB_TOKEN)
            self.assertIsNone(build.call_args.args[0].redirect_request(None))
            send.side_effect = urllib.error.HTTPError(URL, 302, "redirect", {}, None)
            with self.assertRaisesRegex(sync.HttpError, "302"):
                sync.request("GET", URL, GITHUB_TOKEN)


if __name__ == "__main__":
    unittest.main()

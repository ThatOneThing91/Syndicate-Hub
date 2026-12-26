"""Publish the private upload queue to SavedBases using GitHub Actions credentials."""

import base64
import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.request

WORKER = "https://plotstudio-saves.syndicate-hub.workers.dev"
REPO = "ThatOneThing91/Syndicate-Hub"
CONTENTS = f"https://api.github.com/repos/{REPO}/contents/SavedBases/"
NAME = re.compile(r"[A-Za-z0-9_-]{1,58}-([a-f0-9]{32})\.json")
MAX_BYTES = 8 * 1024 * 1024
KINDS = ("Wall", "Floor", "Item", "Roof", "UnknownOpening")


class SyncError(Exception):
    """Only fixed, non-sensitive messages from this class may reach Actions logs."""


class HttpError(SyncError):
    def __init__(self, code):
        self.code = code
        super().__init__(f"HTTP {code}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(method, url, token, *, body=None, limit=2 * 1024 * 1024):
    headers = {"Authorization": "Bearer " + token, "User-Agent": "PlotStudioSaveSync/1"}
    if url.startswith(CONTENTS):
        headers["Accept"] = "application/vnd.github.object+json" if method == "GET" else "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as response:
            data = response.read(limit + 1)
            if len(data) > limit:
                raise SyncError("response too large")
            return data
    except urllib.error.HTTPError as exc:
        exc.close()
        raise HttpError(exc.code) from None


def queue_token():
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    if not url.startswith("https://"):
        raise SyncError("invalid Actions OIDC endpoint")
    url += ("&" if "?" in url else "?") + "audience=plotstudio-saves"
    token = json.loads(request("GET", url, os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]))["value"]
    if not isinstance(token, str) or not token:
        raise SyncError("missing Actions OIDC token")
    return token


def check_name(filename):
    match = isinstance(filename, str) and NAME.fullmatch(filename)
    if not match:
        raise SyncError("invalid filename")
    return match.group(1)


def reject_constant(_):
    raise SyncError("invalid JSON number")


def validate(filename, raw):
    if not 0 < len(raw) <= MAX_BYTES:
        raise SyncError("invalid blueprint size")
    if check_name(filename) != hashlib.sha256(raw).hexdigest()[:32]:
        raise SyncError("blueprint checksum mismatch")
    bp = json.loads(raw.decode("utf-8-sig"), parse_constant=reject_constant)
    if not isinstance(bp, dict) or bp.get("format") != "plotcopier-1":
        raise SyncError("invalid blueprint format")
    parts = bp.get("parts")
    if not isinstance(parts, list) or not 1 <= len(parts) <= 12000:
        raise SyncError("invalid part count")
    for part in parts:
        if not isinstance(part, dict) or part.get("kind") not in KINDS:
            raise SyncError("invalid part type")
        cf = part.get("cf")
        if not isinstance(cf, list) or len(cf) != 12 or not all(
            type(n) in (int, float) and math.isfinite(n) for n in cf
        ):
            raise SyncError("invalid part transform")


def published(url, github_token, sha):
    try:
        info = json.loads(request("GET", url + "?ref=main", github_token))
    except HttpError as exc:
        if exc.code == 404:
            return False
        raise
    if info.get("type") != "file" or info.get("sha") != sha:
        raise SyncError("existing file or read-back mismatch")
    return True


def publish(filename, worker_token, github_token):
    check_name(filename)  # Reject unsafe path components before either service sees them.
    raw = request("GET", WORKER + "/queue/" + filename, worker_token, limit=MAX_BYTES)
    validate(filename, raw)
    url = CONTENTS + filename
    # Hash the exact Git blob, including its header. The contents API may omit
    # large files' inline content, so compare the returned object ID instead.
    sha = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if not published(url, github_token, sha):
        body = json.dumps({
            "branch": "main",
            "message": "Back up Plot Studio save " + filename,
            "content": base64.b64encode(raw).decode("ascii"),
        }).encode("utf-8")  # No sha field. Existing files must never be replaced.
        try:
            request("PUT", url, github_token, body=body)
        except HttpError as exc:
            if exc.code not in (409, 422):
                raise
            # A concurrent or interrupted upload may have written the same blob.
        if not published(url, github_token, sha):
            raise SyncError("cannot verify file on main")
    result = json.loads(request("POST", WORKER + "/done/" + filename, worker_token, body=b""))
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise SyncError("acknowledgement failed")


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SyncError("unexpected repository or ref")
    worker_token = queue_token()
    github_token = os.environ["GITHUB_TOKEN"]
    files = json.loads(request("GET", WORKER + "/queue", worker_token))["files"]
    if not isinstance(files, list):
        raise SyncError("malformed queue")
    failures = 0
    for index, filename in enumerate(files, 1):
        try:
            publish(filename, worker_token, github_token)
        except Exception as exc:
            failures += 1
            # Untrusted queue data, HTTP response bodies and tokens stay private.
            reason = str(exc) if isinstance(exc, SyncError) else type(exc).__name__
            print(f"Queue item {index} remains unconfirmed ({reason})")
    print(f"Verified {len(files) - failures} of {len(files)} queued saves.")
    return int(failures > 0)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        reason = str(exc) if isinstance(exc, SyncError) else type(exc).__name__
        raise SystemExit(f"Could not read upload queue ({reason})") from None

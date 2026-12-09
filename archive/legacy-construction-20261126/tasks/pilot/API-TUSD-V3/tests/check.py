import base64
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from urllib.parse import urlsplit

MEDIA = "application/offset+octet-stream"
LIMIT = 8 << 20


class ContractError(Exception):
    pass


def eq(actual, expected, label):
    numeric_headers = {"OPTIONS size", "creation offset", "PATCH offset", "HEAD offset", "HEAD length",
                       "override offset", "merge offset", "initial work offset", "advance committed offset"}
    if label in numeric_headers and isinstance(actual, str) and isinstance(expected, str):
        if re.fullmatch(r"[0-9]+", actual) and re.fullmatch(r"[0-9]+", expected):
            actual, expected = int(actual), int(expected)
    if actual != expected:
        if isinstance(actual, bytes) and len(actual) > 100:
            actual = (len(actual), actual[:24])
        if isinstance(expected, bytes) and len(expected) > 100:
            expected = (len(expected), expected[:24])
        raise ContractError(f"{label}: expected {expected!r}, got {actual!r}")


class Service:
    def __init__(self, entry, directory):
        self.entry, self.directory = entry, directory
        with closing(socket.socket()) as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.process = None

    def start(self):
        try:
            self.process = subprocess.Popen(
                [self.entry, "--host", "127.0.0.1", "--port", str(self.port), "--data-dir", self.directory],
                cwd="/tmp", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
        except OSError as exc:
            raise ContractError(f"startup: {exc}") from exc
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise ContractError(f"startup: process exited with {self.process.returncode}")
            try:
                self.request("OPTIONS", "/files", 204)
                return
            except OSError:
                time.sleep(.04)
        raise ContractError("startup: service did not answer within eight seconds")

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(timeout=5)

    def restart(self):
        self.stop()
        self.start()

    def request(self, method, path, expected, body=b"", version="1.0.0", **headers):
        if urlsplit(path).netloc:
            eq(path.startswith(self.origin + "/"), True, "same-origin Location")
            path = path[len(self.origin):]
        headers = {key.replace("_", "-"): str(value) for key, value in headers.items()}
        if version is not None:
            headers["Tus-Resumable"] = version
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=3)) as conn:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            result = {key.lower(): value for key, value in response.getheaders()}
            data = response.read()
        eq(response.status, expected, f"{method} status")
        if method != "OPTIONS":
            eq(result.get("tus-resumable"), "1.0.0", "Tus-Resumable")
        if expected == 204 or method == "HEAD":
            eq(data, b"", "empty response")
        return result, data

    def create(self, size=None, body=b"", concat=None, meta=None):
        headers = {"Upload_Defer_Length": 1} if size is None else {"Upload_Length": size}
        if body:
            headers["Content_Type"] = MEDIA
        if concat:
            headers["Upload_Concat"] = concat
        if meta:
            headers["Upload_Metadata"] = meta
        out, _ = self.request("POST", "/files", 201, body, **headers)
        eq(out.get("upload-offset"), str(len(body)), "creation offset")
        if concat:
            eq(out.get("upload-concat"), concat, "creation concat marker")
        return out.get("location", "")

    def patch(self, path, offset, body=b"", expected=204, size=None, **headers):
        headers.setdefault("Content_Type", MEDIA)
        headers["Upload_Offset"] = offset
        if size is not None:
            headers["Upload_Length"] = size
        result, _ = self.request("PATCH", path, expected, body, **headers)
        if expected == 204:
            eq(result.get("upload-offset"), str(offset + len(body)), "PATCH offset")

    def head(self, path, offset, size, meta=None, concat=None):
        result, _ = self.request("HEAD", path, 200)
        eq(result.get("upload-offset"), str(offset), "HEAD offset")
        eq(result.get("upload-length"), None if size is None else str(size), "HEAD length")
        eq(result.get("upload-defer-length"), "1" if size is None else None, "HEAD deferred length")
        eq("no-store" in result.get("cache-control", "").lower(), True, "HEAD cache control")
        def decode(value):
            return dict((key, base64.b64decode(payload)) for key, payload in
                        (entry.strip().split(" ", 1) for entry in value.split(","))) if value else {}
        try:
            eq(decode(result.get("upload-metadata")), decode(meta), "HEAD metadata")
        except ValueError as exc:
            raise ContractError("HEAD metadata is malformed") from exc
        self.check_concat(result.get("upload-concat"), concat)

    def check_concat(self, actual, expected):
        if not expected or expected == "partial":
            eq(actual, expected, "Upload-Concat kind")
        else:
            eq(bool(actual and actual.startswith("final;")), True, "final Upload-Concat kind")
            def paths(value):
                urls = [urlsplit(item) for item in value[6:].split()]
                for url in urls:
                    if url.netloc:
                        eq(f"{url.scheme}://{url.netloc}", self.origin, "same-origin concat URL")
                    eq(bool(url.query or url.fragment), False, "concat URL query or fragment")
                return [url.path for url in urls]
            eq(paths(actual), paths(expected), "concat URL order")

    def get(self, path, body):
        result, data = self.request("GET", path, 200)
        eq(result.get("content-type", "").split(";")[0].strip().lower(),
           "application/octet-stream", "GET media type")
        eq(data, body, "GET bytes")

    def merge(self, items, expected=201, meta=None, body=b"", **headers):
        value = "final;" + " ".join(items)
        if meta:
            headers["Upload_Metadata"] = meta
        response, _ = self.request("POST", "/files", expected, body, Upload_Concat=value, **headers)
        if expected == 201:
            self.check_concat(response.get("upload-concat"), value)
        else:
            eq(response.get("location"), None, "failed merge Location")
        return response


META = "name ZmlsZS5iaW4="
OTHER = "name Yi5iaW4="
FINAL = "name ZmluYWwuYmlu"


def v01(s):
    result, _ = s.request("OPTIONS", "/files", 204, version="unsupported")
    eq(result.get("tus-version"), "1.0.0", "OPTIONS version")
    eq(result.get("tus-max-size"), str(LIMIT), "OPTIONS size")
    actual = {item.strip() for item in result.get("tus-extension", "").split(",")}
    eq({"creation", "creation-with-upload", "creation-defer-length", "concatenation"} <= actual,
       True, "OPTIONS extensions")
    a = s.create(1)
    for version in (None, "9.0.0"):
        result, _ = s.request("PATCH", a, 412, b"z", version=version, Upload_Offset=0, Content_Type=MEDIA)
        eq(result.get("tus-version"), "1.0.0", "412 version")
        s.head(a, 0, 1)
    result, _ = s.request("POST", a, 204, b"x", X_HTTP_Method_Override="PATCH",
                          Upload_Offset=0, Content_Type=MEDIA)
    eq(result.get("upload-offset"), "1", "override offset")
    s.get(a, b"x")


def v02(s):
    a = s.create(3, b"\x00", meta="tag YQ==," + META)
    b = s.create(2)
    eq(a != b, True, "independent locations")
    s.patch(b, 0, b"\xfe")
    s.patch(a, 1, b"\xff!")
    s.head(b, 1, 2)
    s.patch(b, 1, b"z")
    s.head(a, 3, 3, META + ",tag YQ==")
    s.get(a, b"\x00\xff!")
    s.get(b, b"\xfez")
    zero = s.create(0)
    s.head(zero, 0, 0)
    s.get(zero, b"")


def v03(s):
    a = s.create(body=b"abc", meta=META)
    s.head(a, 3, None, META)
    s.request("GET", a, 409)
    b = s.create(1)
    s.patch(a, 2, b"X", 409)
    s.head(a, 3, None, META)
    s.patch(a, 3, b"de", 413, size=4)
    s.head(a, 3, None, META)
    s.patch(b, 0, b"Q")
    s.patch(a, 3, b"de", size=5)
    s.head(a, 5, 5, META)
    s.get(a, b"abcde")
    s.get(b, b"Q")
    a = s.create()
    s.patch(a, 0, b"a")
    s.patch(a, 1, b"bc")
    s.request("GET", a, 409)
    s.patch(a, 3, size=3)
    s.get(a, b"abc")
    s.patch(a, 3, size=3)
    s.patch(a, 3, expected=400, size=4)
    s.get(a, b"abc")


def v04(s):
    a = s.create(4, b"ab")
    for offset in (1, 3):
        s.patch(a, offset, b"x", 409)
        s.head(a, 2, 4)
    s.patch(a, 2, b"cd")
    s.get(a, b"abcd")


def v05(s):
    a = s.create(body=b"a")
    for size, body, status in [(0, b"", 400), (LIMIT + 1, b"", 413), (2, b"de", 413)]:
        s.patch(a, 1, body, status, size=size)
        s.head(a, 1, None)
    s.patch(a, 1, b"bc", size=3)
    s.get(a, b"abc")


def v06(s):
    s.head(s.create(LIMIT), 0, LIMIT)
    s.request("POST", "/files", 413, Upload_Length=LIMIT + 1)
    s.request("POST", "/files", 413, b"xx", Upload_Length=1, Content_Type=MEDIA)
    for headers in ({}, {"Upload_Length": "-1"}, {"Upload_Defer_Length": 2},
                    {"Upload_Length": 0, "Upload_Defer_Length": 1}):
        s.request("POST", "/files", 400, **headers)
    a = s.create(2, b"a")
    s.request("POST", "/files", 415, b"x", Upload_Length=1, Content_Type="text/plain")
    s.request("PATCH", a, 400, b"x", Content_Type=MEDIA)
    s.patch(a, "-1", b"x", 400)
    s.patch(a, 1, b"x", 415, Content_Type="text/plain")
    s.patch(a, 1, b"xx", 413)
    s.head(a, 1, 2)
    s.patch(a, 1, b"b")
    s.get(a, b"ab")
    for method in ("HEAD", "GET", "PATCH"):
        headers = {"Upload_Offset": 0, "Content_Type": MEDIA} if method == "PATCH" else {}
        result, _ = s.request(method, "/files/absent-123", 404, **headers)
        eq(result.get("upload-offset"), None, "missing resource offset")


def recovery(s, merge):
    kind = "partial" if merge else None
    a = s.create(body=b"abc", concat=kind, meta=META)
    b = s.create(2, b"XY", concat=kind, meta=OTHER) if merge else None
    s.patch(a, 3, b"de", 413, size=4)
    s.restart()
    s.head(a, 3, None, META, kind)
    s.request("GET", a, 409)
    s.patch(a, 0, b"abc", 409)
    s.patch(a, 3, b"de", size=6)
    s.restart()
    s.head(a, 5, 6, META, kind)
    s.request("GET", a, 409)
    if merge:
        s.merge([b, a], 400, meta=FINAL)
        s.head(a, 5, 6, META, kind)
        s.head(b, 2, 2, OTHER, kind)
    s.patch(a, 3, b"de", 409, size=6)
    s.head(a, 5, 6, META, kind)
    s.patch(a, 5, b"f")
    s.get(a, b"abcdef")
    if merge:
        result = s.merge([b, a], meta=FINAL)
        eq(result.get("upload-offset"), "8", "merge offset")
        f = result.get("location", "")
        expected = "final;" + b + " " + a
        s.head(f, 8, 8, FINAL, expected)
        s.get(f, b"XYabcdef")
        s.patch(f, 8, expected=403)
        s.get(a, b"abcdef")
        s.get(b, b"XY")
        s.restart()
        s.head(f, 8, 8, FINAL, expected)
        s.get(f, b"XYabcdef")
        s.get(a, b"abcdef")
        s.get(b, b"XY")


def v08(s):
    a = s.create(body=b"\xffa", meta=META)
    b = s.create(3, b"\x00", meta=OTHER)
    s.patch(a, 2, size=4)
    s.restart()
    s.head(a, 2, 4, META)
    s.head(b, 1, 3, OTHER)
    s.patch(a, 2, expected=400, size=5)
    s.patch(b, 1, b"bc")
    s.patch(a, 2, b"zy")
    for _ in range(2):
        s.head(a, 4, 4, META)
        s.head(b, 3, 3, OTHER)
        s.get(a, b"\xffazy")
        s.get(b, b"\x00bc")
        if _ == 0:
            s.restart()


def v10(s):
    a = s.create(body=b"\x00", concat="partial", meta=META)
    b = s.create(1, b"\xff", concat="partial", meta=OTHER)
    s.restart()
    s.merge([a, b], 400)
    s.head(a, 1, None, META, "partial")
    s.patch(a, 1, b"x", size=2)
    absolute = a if a.startswith("http://") else s.origin + a
    relative = urlsplit(b).path
    entries = [relative, absolute, relative]
    f = s.merge(entries).get("location", "")
    s.head(f, 4, 4, concat="final;" + " ".join(entries))
    s.get(f, b"\xff\x00x\xff")
    s.restart()
    another = s.merge([a, b]).get("location", "")
    eq(f != another, True, "independent merge results")
    s.get(another, b"\x00x\xff")
    s.get(f, b"\xff\x00x\xff")
    s.head(a, 2, 2, META, "partial")
    s.head(b, 1, 1, OTHER, "partial")


def v11(s):
    a = s.create(2, b"A", concat="partial")
    b = s.create(1, b"B", concat="partial")
    s.restart()
    s.patch(a, 1, b"a")
    regular = s.create(1, b"x")
    f = s.merge([b]).get("location", "")
    for extra, status in [("/files/absent-456", 404), (regular, 400), (f, 400)]:
        s.merge([a, extra], status)
    s.merge([], 400)
    s.merge(["http://[::1"], 400)
    s.merge([a, b], 400, Upload_Length=3)
    s.merge([a, b], 400, body=b"x", Content_Type=MEDIA)
    s.head(a, 2, 2, concat="partial")
    s.get(a, b"Aa")
    s.get(b, b"B")
    s.get(s.merge([a, b]).get("location", ""), b"AaB")
    block = b"z" * (2 << 20)
    large = s.create(4 << 20, block, concat="partial")
    s.restart()
    s.patch(large, len(block), block)
    s.get(s.merge([large, large]).get("location", ""), block * 4)
    s.merge([large, large, large], 413)


CHECKS = [v01, v02, v03, v04, v05, v06, lambda s: recovery(s, False),
          v08, lambda s: recovery(s, True), v10, v11]



# Independent oracle uses the expected literal bytes, never server-side storage.
def sha(data):
    import hashlib
    return "sha256 " + base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def deferred(s, items, expected=None, meta=FINAL):
    headers = {"Upload_Concat_Mode": "deferred"}
    if expected is not None:
        headers["Upload_Final_Checksum"] = expected
    result = s.merge(items, meta=meta, **headers)
    eq(result.get("upload-offset"), "0", "initial work offset")
    eq(result.get("upload-merge-state"), "waiting", "initial merge state")
    eq(result.get("upload-concat-mode"), "deferred", "deferred mode")
    return result["location"]


def state(s, f, offset, size, phase, items, error=None, meta=FINAL, prefix=None):
    s.head(f, offset, size, meta, "final;" + " ".join(items))
    out, _ = s.request("HEAD", f, 200)
    eq(out.get("upload-concat-mode"), "deferred", "HEAD mode")
    eq(out.get("upload-merge-state"), phase, "durable merge state")
    eq(out.get("upload-merge-error"), error, "merge failure reason")
    if phase != "complete":
        eq(out.get("upload-digest"), None, "unpublished digest")
        out, body = s.request("GET", f, 409)
        eq(b"XYabcdefXY" in body, False, "unpublished full body")
        if prefix is not None:
            eq(prefix in body, False, "unpublished result prefix")
        eq(out.get("upload-digest"), None, "unpublished GET digest")
    s.patch(f, offset, expected=403)


def advance(s, f, offset, budget, new=None, phase=None, expected=204, **headers):
    out, _ = s.request("POST", urlsplit(f).path + "/advance", expected,
                       Upload_Work_Offset=offset, Upload_Work_Budget=budget, **headers)
    if expected == 204:
        eq(out.get("upload-offset"), str(new), "advance committed offset")
        eq(out.get("upload-merge-state"), phase, "advance committed phase")


def deleted(s, path):
    for method in ("HEAD", "GET", "PATCH", "DELETE"):
        headers = {"Upload_Offset": 0, "Content_Type": MEDIA} if method == "PATCH" else {}
        out, _ = s.request(method, path, 404, **headers)
        eq(out.get("upload-offset"), None, "deleted resource offset")
    out, _ = s.request("POST", urlsplit(path).path + "/advance", 404,
                       Upload_Work_Offset=0, Upload_Work_Budget=1)
    eq(out.get("upload-offset"), None, "deleted work offset")


def check_digest(s, path, data):
    s.get(path, data)
    for method in ("HEAD", "GET"):
        out, _ = s.request(method, path, 200)
        eq(out.get("upload-digest"), sha(data), "whole resource digest")


def v12(s):
    # Checksum rejection must roll back the same declaration used by the merge.
    opts, _ = s.request("OPTIONS", "/files", 204)
    eq(opts.get("tus-checksum-algorithm"), "sha256", "checksum discovery")
    eq({"checksum", "termination", "deferred-concatenation"} <=
       {item.strip() for item in opts.get("tus-extension", "").split(",")}, True, "v3 capabilities")
    a = s.create(body=b"abc", concat="partial", meta=META)
    b = s.create(2, b"XY", concat="partial")
    s.restart()
    items = [b, a, b]
    f = deferred(s, items, sha(b"XYabcdefXY"))
    s.merge(items, 400)
    s.request("DELETE", a, 409)
    advance(s, f, 0, 3, expected=409)
    s.patch(a, 3, b"def", 460, size=6, Upload_Checksum=sha(b"bad"))
    s.restart()
    s.head(a, 3, None, META, "partial")
    state(s, f, 0, None, "waiting", items)
    advance(s, f, 0, 3, expected=409)
    s.patch(a, 3, b"def", size=6, Upload_Checksum=sha(b"def"))
    check_digest(s, a, b"abcdef")
    advance(s, f, 0, 3, 3, "copying")
    state(s, f, 3, 10, "copying", items, prefix=b"XYa")
    s.restart()
    advance(s, f, 0, 3, expected=409)
    state(s, f, 3, 10, "copying", items, prefix=b"XYa")
    advance(s, f, 3, 4, 7, "copying")
    s.restart()
    advance(s, f, 7, 3, 10, "complete")
    for source in (a, b):
        s.request("DELETE", source, 204)
    s.restart()
    state(s, f, 10, 10, "complete", items)
    check_digest(s, f, b"XYabcdefXY")
    deleted(s, a)
    deleted(s, b)


def v13(s):
    a = s.create(body=b"\x00", concat="partial")
    for value in ("md5 YQ==", "sha256 !!", "sha256 YQ==", "sha256 " + "A" * 44):
        s.patch(a, 1, b"x", 400, size=2, Upload_Checksum=value)
        s.head(a, 1, None, concat="partial")
    s.patch(a, 1, expected=460, size=1, Upload_Checksum=sha(b"x"))
    s.restart()
    s.head(a, 1, None, concat="partial")
    s.patch(a, 1, size=1, Upload_Checksum=sha(b""))
    check_digest(s, a, b"\x00")
    for value, expected in ((sha(b"bad"), 460), ("sha256 YQ==", 400)):
        out, _ = s.request("POST", "/files", expected, b"abc", Upload_Length=3,
                           Upload_Concat="partial", Content_Type=MEDIA, Upload_Checksum=value)
        eq(out.get("location"), None, "rejected checksum Location")
    out, _ = s.request("POST", "/files", 201, b"abc", Upload_Length=3,
                       Content_Type=MEDIA, Upload_Checksum=sha(b"abc"))
    check_digest(s, out["location"], b"abc")
    # Existing synchronous final also publishes a digest.
    check_digest(s, s.merge([a, a])["location"], b"\x00\x00")


def v14(s):
    # A repeated/empty manifest, crossing several boundaries per step.
    a = s.create(3, b"a", concat="partial", meta=META)
    z = s.create(0, concat="partial")
    b = s.create(2, b"XY", concat="partial")
    s.restart()
    s.patch(a, 1, b"bc", Upload_Checksum=sha(b"bc"))
    relative = urlsplit(a).path
    items = [z, s.origin + urlsplit(b).path, relative, z, relative, b, z]
    f = deferred(s, items)
    advance(s, f, 0, 4, 4, "copying")
    s.restart()
    state(s, f, 4, 10, "copying", items)
    advance(s, f, 4, 5, 9, "copying")
    advance(s, f, 9, 1, 10, "complete")
    advance(s, f, 10, 1, 10, "complete")
    check_digest(s, f, b"XYabcabcXY")
    s.get(a, b"abc")
    s.get(b, b"XY")


def v15(s):
    # One job cannot release another job's source retention.
    a = s.create(body=b"a", concat="partial")
    b = s.create(1, b"B", concat="partial")
    s.restart()
    f = deferred(s, [a, a, b])
    g = deferred(s, [b, a])
    s.request("DELETE", a, 409)
    s.request("DELETE", f, 204)
    s.restart()
    deleted(s, f)
    s.request("DELETE", a, 409)
    s.patch(a, 1, size=1, Upload_Checksum=sha(b""))
    advance(s, g, 0, 1, 1, "copying")
    s.request("DELETE", b, 409)
    s.restart()
    s.request("DELETE", g, 204)
    for source in (a, b):
        s.request("DELETE", source, 204)
    s.restart()
    for source in (a, b, g):
        deleted(s, source)


def v16(s):
    a = s.create(body=b"a", concat="partial")
    s.restart()
    s.patch(a, 1, b"bc", size=3, Upload_Checksum=sha(b"bc"))
    f = deferred(s, [a, a], sha(b"wrong"))
    advance(s, f, 0, 5, 5, "copying")
    s.restart()
    advance(s, f, 5, 1, 6, "failed")
    state(s, f, 6, 6, "failed", [a, a], "checksum")
    s.get(a, b"abc")
    s.request("DELETE", a, 204)
    s.restart()
    state(s, f, 6, 6, "failed", [a, a], "checksum")
    advance(s, f, 6, 1, expected=409)
    s.request("DELETE", f, 204)
    deleted(s, f)


def v17(s):
    block = b"z" * (2 << 20)
    a = s.create(body=block, concat="partial")
    f = deferred(s, [a, a, a])
    s.restart()
    advance(s, f, 0, 3, expected=409)
    s.patch(a, len(block), block, size=4 << 20, Upload_Checksum=sha(block))
    advance(s, f, 0, 3, 0, "failed")
    state(s, f, 0, None, "failed", [a, a, a], "size")
    s.restart()
    s.request("DELETE", a, 204)
    state(s, f, 0, None, "failed", [a, a, a], "size")


def v18(s):
    z = s.create(0, concat="partial")
    s.restart()
    f = deferred(s, [z, z], sha(b""))
    advance(s, f, 0, 1, 0, "complete")
    g = deferred(s, [z], sha(b"x"))
    advance(s, g, 0, 1, 0, "failed")
    s.request("DELETE", z, 204)
    s.restart()
    check_digest(s, f, b"")
    state(s, g, 0, 0, "failed", [z], "checksum")


def v19(s):
    a = s.create(2, b"a", concat="partial", meta=META)
    s.restart()
    f = deferred(s, [a])
    for offset, budget, status in ((0, 0, 400), (0, 65537, 400), ("-1", 1, 400),
                                   (0, "1x", 400), (1, 1, 409)):
        advance(s, f, offset, budget, expected=status)
    state(s, f, 0, None, "waiting", [a])
    s.patch(a, 1, b"b", Upload_Checksum=sha(b"b"))
    for headers in ({"Upload_Work_Offset": 0}, {"Upload_Work_Budget": 1},
                    {"Upload_Work_Offset": 0, "Upload_Work_Budget": "\u0661"}):
        # HTTP headers are ISO-8859-1, so non-ASCII Latin-1 digit probes use superscript two.
        headers = {k: ("²" if v == "\u0661" else v) for k, v in headers.items()}
        s.request("POST", urlsplit(f).path + "/advance", 400, **headers)
    s.request("POST", urlsplit(f).path + "/advance", 400, b"x",
              Upload_Work_Offset=0, Upload_Work_Budget=1)
    s.request("POST", urlsplit(f).path + "/advance", 412, version=None,
              Upload_Work_Offset=0, Upload_Work_Budget=1)
    state(s, f, 0, None, "waiting", [a])
    advance(s, a, 0, 1, expected=400)
    advance(s, f, 0, 1, 1, "copying")
    s.restart()
    advance(s, f, 0, 1, expected=409)
    state(s, f, 1, 2, "copying", [a])
    advance(s, f, 1, 1, 2, "complete")
    check_digest(s, f, b"ab")


def v20(s):
    a = s.create(body=b"a", concat="partial")
    b = s.create(1, b"B", concat="partial")
    s.restart()
    regular = s.create(0)
    final = s.merge([b])["location"]
    for items, status in (([a, "/files/absent-789"], 404), ([a, regular], 400),
                          ([a, final], 400), ([], 400)):
        s.merge(items, status, Upload_Concat_Mode="deferred")
    s.merge([a, b], 400, Upload_Concat_Mode="deferred", Upload_Final_Checksum="sha256 YQ==")
    s.merge([a, b], 400, Upload_Concat_Mode="bad")
    s.request("POST", "/files", 400, Upload_Length=0, Upload_Concat_Mode="deferred")
    s.merge([a, b], 400, Upload_Concat_Mode="deferred", body=b"x")
    s.merge([a, b], 400, Upload_Concat_Mode="deferred", Upload_Length=2)
    # Validation failures must not strand a retention record on A.
    s.request("DELETE", a, 204)
    s.restart()
    deleted(s, a)
    s.merge([a, b], 404, Upload_Concat_Mode="deferred")
    s.request("DELETE", b, 204)
    s.get(final, b"B")


def v21(s):
    # Deterministic independent sequence model exercises many persisted cursors.
    import random
    rng = random.Random(803)
    blobs = [bytes(rng.randrange(256) for _ in range(n)) for n in (0, 1, 17, 31, 64)]
    paths = []
    for blob in blobs:
        cut = len(blob) // 2
        a = s.create(body=blob[:cut], concat="partial")
        s.restart()
        s.patch(a, cut, blob[cut:], size=len(blob), Upload_Checksum=sha(blob[cut:]))
        paths.append(a)
    indexes = [4, 0, 2, 4, 1, 3, 0, 2]
    data = b"".join(blobs[i] for i in indexes)
    items = [paths[i] for i in indexes]
    f = deferred(s, items, sha(data))
    cursor = 0
    while cursor < len(data):
        budget = rng.randrange(1, 29)
        new = min(len(data), cursor + budget)
        advance(s, f, cursor, budget, new, "complete" if new == len(data) else "copying")
        s.restart()
        if new != len(data):
            state(s, f, new, len(data), "copying", items)
        cursor = new
    check_digest(s, f, data)



def v22(s):
    # The largest legal work budget crosses both a source boundary and a restart.
    payload = bytes(range(256)) * 256 + b"!"
    a = s.create(body=payload[:17], concat="partial")
    s.restart()
    s.patch(a, 17, payload[17:], size=len(payload), Upload_Checksum=sha(payload[17:]))
    f = deferred(s, [a, a], sha(payload * 2))
    advance(s, f, 0, 65536, 65536, "copying")
    s.restart()
    state(s, f, 65536, 131074, "copying", [a, a], prefix=payload[:64])
    advance(s, f, 65536, 65537, expected=400)
    advance(s, f, 65536, 65536, 131072, "copying")
    s.restart()
    advance(s, f, 131072, 65536, 131074, "complete")
    s.request("DELETE", a, 204)
    s.restart()
    check_digest(s, f, payload * 2)

CHECKS.extend([v12, v13, v14, v15, v16, v17, v18, v19, v20, v21, v22])

def main():
    entry = sys.argv[1] if len(sys.argv) == 2 else "/app/upload-api"
    if not Path(entry).is_file():
        print("FAIL startup: executable /app/upload-api is missing", flush=True)
        return 1
    failed = False
    for index, check in enumerate(CHECKS, 1):
        with tempfile.TemporaryDirectory(prefix="tusd-") as directory:
            service = Service(entry, directory)
            try:
                service.start()
                check(service)
            except (ContractError, OSError, EOFError) as exc:
                print(f"FAIL V{index:02}: {exc}", flush=True)
                failed = True
            else:
                print(f"PASS V{index:02}", flush=True)
            finally:
                service.stop()
    return int(failed)


if __name__ == "__main__":
    try:
        status = main()
    except Exception:
        traceback.print_exc()
        status = 2
    sys.exit(status)

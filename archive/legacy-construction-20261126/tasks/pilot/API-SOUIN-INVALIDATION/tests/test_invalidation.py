#!/usr/bin/env python3
"""Independent black-box FTP checks. Only HTTP and the public gateway CLI.
Run: python3 test_invalidation.py --gateway /tmp/cache-gateway --output result.json
No product modules or private constants are imported.
"""
import argparse
import concurrent.futures
import contextlib
import http.client
import http.server
import json
import os
import queue
import re
import socket
import subprocess
import tempfile
import threading
import time
import traceback
import urllib.parse
from collections import defaultdict, deque

TIMEOUT = 8

class Origin:
    def __init__(self):
        self.lock = threading.Lock()
        self.plans = defaultdict(deque)
        self.counts = defaultdict(int)
        self.gates = []
        owner = self
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                with owner.lock:
                    owner.counts[self.path] += 1
                    plan = owner.plans[self.path].popleft() if owner.plans[self.path] else {
                        "body": "UNPLANNED-ORIGIN-REQUEST", "headers": {}, "code": 200,
                        "arrived": threading.Event(), "release": threading.Event()}
                    if "immediate" not in plan:
                        plan["release"].set()
                plan["arrived"].set()
                if not plan["release"].wait(25):
                    return
                body = plan["body"].encode()
                self.send_response(plan["code"])
                self.send_header("Cache-Control", "public, max-age=600")
                self.send_header("Content-Length", str(len(body)))
                for k, v in plan["headers"].items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port

    def plan(self, path, body, *, tags=None, vary=None, block=False, code=200, headers=None):
        hdr = dict(headers or {})
        if tags is not None:
            hdr["Surrogate-Key"] = tags
        if vary:
            hdr["Vary"] = vary
        p = {"body": body, "headers": hdr, "code": code,
             "arrived": threading.Event(), "release": threading.Event()}
        if block:
            p["immediate"] = False
        else:
            p["release"].set()
        with self.lock:
            self.plans[path].append(p)
            self.gates.append(p)
        return p

    def count(self, path):
        with self.lock:
            return self.counts[path]

    def close(self):
        for p in self.gates:
            p["release"].set()
        self.server.shutdown()
        self.server.server_close()

class Fixture:
    def __init__(self, gateway, config=None):
        self.origin = Origin()
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=12)
        self.temp = tempfile.TemporaryDirectory(prefix="souin-verifier-")
        self.log = open(os.path.join(self.temp.name, "gateway.log"), "w+")
        # Bind all ports together to avoid selecting the same ephemeral port twice.
        sockets = [socket.socket() for _ in range(3)]
        for s in sockets:
            s.bind(("127.0.0.1", 0))
        self.ports = [s.getsockname()[1] for s in sockets]
        for s in sockets:
            s.close()
        args = [gateway, "--origin", "http://127.0.0.1:%d" % self.origin.port,
                "--listen", "127.0.0.1:%d" % self.ports[0],
                "--peer", "127.0.0.1:%d" % self.ports[1],
                "--isolated", "127.0.0.1:%d" % self.ports[2]]
        if config:
            cfg = os.path.join(self.temp.name, "config.yml")
            with open(cfg, "w") as f:
                f.write(config)
            args += ["--cache-config", cfg]
        self.proc = subprocess.Popen(args, stdout=self.log, stderr=self.log)
        deadline = time.monotonic() + TIMEOUT
        while True:
            try:
                for listener in range(3):
                    status, _, raw = self.request("GET", "/souin-api/souin", listener=listener)
                    assert status == 200 and isinstance(json.loads(raw), list)
                break
            except (OSError, http.client.HTTPException):
                if self.proc.poll() is not None or time.monotonic() > deadline:
                    self.log.seek(0)
                    details = self.log.read()[-4000:]
                    self.close()
                    raise RuntimeError("gateway startup failed: " + details)
                time.sleep(.02)  # readiness polling only; no race-order assertions

    def request(self, method, path, body=None, headers=None, listener=0, timeout=TIMEOUT):
        conn = http.client.HTTPConnection("127.0.0.1", self.ports[listener], timeout=timeout)
        try:
            request_headers = {"Host": "souin-verifier.local"}
            request_headers.update(headers or {})
            conn.request(method, path, body=body, headers=request_headers)
            resp = conn.getresponse()
            return resp.status, dict((k.lower(), v) for k, v in resp.getheaders()), resp.read()
        finally:
            conn.close()

    def get(self, path, listener=0, headers=None):
        status, _, body = self.request("GET", path, listener=listener, headers=headers)
        assert status == 200, (status, body)
        return body.decode()

    def future(self, path, listener=0, headers=None):
        return self.pool.submit(self.get, path, listener, headers)

    def keys(self, listener=0):
        status, _, body = self.request("GET", "/souin-api/souin", listener=listener)
        keys = json.loads(body)
        assert status == 200 and isinstance(keys, list) and all(isinstance(x, str) for x in keys), (status, keys)
        return keys

    def groups(self, listener=0):
        status, _, body = self.request("GET", "/souin-api/souin/surrogate_keys", listener=listener)
        value = json.loads(body)
        assert status == 200 and isinstance(value, dict), (status, value)
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()), value
        return value

    def wait_group(self, name, path, listener=0):
        deadline = time.monotonic() + TIMEOUT
        while True:
            values = self.groups(listener)
            if name in values and path in urllib.parse.unquote(values[name]):
                return values
            assert time.monotonic() < deadline, ("normal surrogate publication not ready", name, path, values)
            time.sleep(.01)

    def batch(self, selectors, expected, listener=0):
        status, hdr, raw = self.request("POST", "/souin-api/souin/invalidate",
            json.dumps({"selectors": selectors}, ensure_ascii=False).encode(),
            {"Content-Type": "application/json"}, listener)
        assert status == 200, (status, raw)
        assert hdr.get("content-type", "").split(";")[0].strip() == "application/json", hdr
        value = json.loads(raw)
        assert isinstance(value, dict) and set(value) == {"invalidated"}, raw
        assert type(value["invalidated"]) is int and value["invalidated"] == expected, raw

    def close(self):
        self.origin.close()
        self.pool.shutdown(wait=True, cancel_futures=True)
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.log.close()
        self.temp.cleanup()

@contextlib.contextmanager
def fixture(gateway, **kwargs):
    f = Fixture(gateway, **kwargs)
    try:
        yield f
    finally:
        f.close()

def key(value):
    return {"kind": "key", "value": value}

def group(value):
    return {"kind": "group", "value": value}

def arrived(plan):
    assert plan["arrived"].wait(TIMEOUT), "origin never received blocked request"

def test_schema(gateway):
    with fixture(gateway) as f:
        f.batch([], 0)
        f.batch([key("absent"), group("合法-tag")], 0)
        f.batch([group("x")] * 128, 0)
        cases = [
            (b"", 400, "invalid_json"), (b"{", 400, "invalid_json"),
            (b'{"selectors":[{"kind":"group","value":"\xff"}]}', 400, "invalid_json"),
            (b'{"selectors":[]} {}', 400, "invalid_json"),
            (b'{"selectors":[]} junk', 400, "invalid_json"),
            (b'{"selectors":[{"kind":"oops","value":"x"}],', 400, "invalid_json"),
        ]
        invalid = [None, [], {}, {"selectors": None}, {"selectors": {}},
            {"selectors": [], "extra": True}, {"selectors": [None]},
            {"selectors": [{"kind": "key"}]}, {"selectors": [{"kind": "key", "value": 1}]},
            {"selectors": [{"kind": 1, "value": "x"}]},
            {"selectors": [{"kind": "key", "value": "x", "more": False}]},
            {"selectors": [key("")]}, {"selectors": [key("[")]},
            {"selectors": [group("")]}, {"selectors": [group("a,b")]},
            {"selectors": [group("a b")]}, {"selectors": [group("a\tb")]},
            {"selectors": [group("a\nb")]}, {"selectors": [group("a\rb")]},
            {"selectors": [group("a\fb")]}, {"selectors": [group("a\vb")]},
            {"selectors": [{"kind": "unknown", "value": "x"}]},
            {"selectors": [key("x" * 1025)]},
            {"selectors": [group("é" * 513)]},
            {"selectors": [group("x")] * 129},
        ]
        cases += [(json.dumps(obj).encode(), 422, "invalid_selectors") for obj in invalid]
        for body, expected, error in cases:
            status, hdr, raw = f.request("POST", "/souin-api/souin/invalidate", body,
                                       {"Content-Type": "application/json"})
            assert status == expected and json.loads(raw) == {"error": error}, (body[:100], status, raw)
            assert hdr.get("content-type", "").split(";")[0] == "application/json", hdr
        for method in ("GET", "PUT", "DELETE", "PATCH", "PURGE"):
            status, hdr, body = f.request(method, "/souin-api/souin/invalidate", b"{broken")
            assert status == 405 and hdr.get("allow") == "POST", (method, status, hdr, body)
            assert json.loads(body) == {"error": "method_not_allowed"}, body
            assert hdr.get("content-type", "").split(";")[0] == "application/json", hdr
        f.batch([key("x" * 1024), group("é" * 512)], 0)
        for raw in (b'{"selectors":null,"selectors":[]}',
                    b'{"selectors":[{"kind":"bad","kind":"group","value":"x"}]}'):
            status, _, body = f.request("POST", "/souin-api/souin/invalidate", raw,
                                       {"Content-Type": "application/json"})
            value = json.loads(body)
            assert status == 200 and isinstance(value, dict) and set(value) == {"invalidated"}, (status, body)
            assert type(value["invalidated"]) is int and value["invalidated"] == 0, body

def test_union_and_exact_count(gateway):
    with fixture(gateway) as f:
        for path, tags in (("/union-a", "red, blue"), ("/union-b", "red"), ("/union-keep", "keep")):
            f.origin.plan(path, path, tags=tags)
            assert f.get(path) == path
            f.wait_group(tags.split(",")[0], path)
        assert len(f.keys()) == 3
        f.batch([key("union-a"), group("red"), key("union-a"), group("red")], 2, listener=1)
        assert len(f.keys()) == 1 and "union-keep" in f.keys()[0]
        assert f.get("/union-keep") == "/union-keep" and f.origin.count("/union-keep") == 1
        for membership in f.groups().values():
            decoded = urllib.parse.unquote(membership)
            assert "union-a" not in decoded and "union-b" not in decoded, f.groups()
        f.batch([group("red"), key("union-a")], 0)

def test_atomic_validation(gateway):
    with fixture(gateway) as f:
        f.origin.plan("/atomic-old", "remain", tags="atomic-tag")
        assert f.get("/atomic-old") == "remain"
        f.wait_group("atomic-tag", "/atomic-old")
        before_keys, before_groups = f.keys(), f.groups()
        selectors = [key("atomic-old"), group("atomic-tag"), {"kind": "key", "value": "["}]
        status, _, raw = f.request("POST", "/souin-api/souin/invalidate",
            json.dumps({"selectors": selectors}), {"Content-Type": "application/json"})
        assert status == 422 and json.loads(raw) == {"error": "invalid_selectors"}, (status, raw)
        assert sorted(f.keys()) == sorted(before_keys) and f.groups() == before_groups
        assert f.get("/atomic-old") == "remain" and f.origin.count("/atomic-old") == 1
        f.batch([group("atomic-tag")], 1)

def test_inflight_key_fence(gateway):
    with fixture(gateway) as f:
        old = f.origin.plan("/fence-key", "old", tags="late-old", block=True)
        request = f.future("/fence-key")
        arrived(old)
        f.batch([key("fence-key")], 0, listener=1)
        old["release"].set()
        assert request.result(TIMEOUT) == "old"
        assert not any("fence-key" in k for k in f.keys()), f.keys()
        assert not any("fence-key" in urllib.parse.unquote(v) for v in f.groups().values()), f.groups()
        f.origin.plan("/fence-key", "new")
        assert f.get("/fence-key") == "new"
        assert f.get("/fence-key") == "new" and f.origin.count("/fence-key") == 2

def test_late_group_fence(gateway):
    with fixture(gateway) as f:
        old = f.origin.plan("/late-membership", "old-group", tags="not-known, late-group", block=True)
        future = f.future("/late-membership")
        arrived(old)
        f.batch([group("late-group")], 0)
        old["release"].set()
        assert future.result(TIMEOUT) == "old-group"
        assert not any("late-membership" in k for k in f.keys())
        assert not any("late-membership" in urllib.parse.unquote(v) for v in f.groups().values()), f.groups()
        f.origin.plan("/late-membership", "fresh-group", tags="late-group")
        assert f.get("/late-membership") == "fresh-group"
        f.wait_group("late-group", "/late-membership")
        f.batch([group("late-group")], 1)

def test_new_generation_can_finish_first(gateway):
    with fixture(gateway) as f:
        old = f.origin.plan("/new-generation", "generation-old", tags="generation-tag", block=True)
        pending = f.future("/new-generation")
        arrived(old)
        f.batch([key("new-generation")], 0, listener=1)
        f.origin.plan("/new-generation", "generation-new", tags="generation-tag")
        assert f.get("/new-generation", listener=0) == "generation-new"
        # New response demonstrably cached before old response is released.
        assert f.get("/new-generation", listener=1) == "generation-new"
        assert f.origin.count("/new-generation") == 2
        old["release"].set()
        assert pending.result(TIMEOUT) == "generation-old"
        assert f.get("/new-generation") == "generation-new"
        assert f.origin.count("/new-generation") == 2
        f.wait_group("generation-tag", "/new-generation")
        f.batch([group("generation-tag")], 1)

def test_selective_pending_fill(gateway):
    with fixture(gateway) as f:
        target = f.origin.plan("/pending-selected", "selected-old", block=True)
        keep = f.origin.plan("/pending-unrelated", "unrelated-old", tags="keep-tag", block=True)
        a, b = f.future("/pending-selected"), f.future("/pending-unrelated")
        arrived(target); arrived(keep)
        f.batch([key("pending-selected")], 0, listener=1)
        target["release"].set(); keep["release"].set()
        assert a.result(TIMEOUT) == "selected-old" and b.result(TIMEOUT) == "unrelated-old"
        assert f.get("/pending-unrelated") == "unrelated-old"
        assert f.origin.count("/pending-unrelated") == 1
        f.wait_group("keep-tag", "/pending-unrelated")
        f.origin.plan("/pending-selected", "selected-new")
        assert f.get("/pending-selected") == "selected-new"
        assert f.origin.count("/pending-selected") == 2

def test_unmatched_group_pending_fill(gateway):
    with fixture(gateway) as f:
        old = f.origin.plan("/other-group", "keep-group", tags="unselected-group", block=True)
        pending = f.future("/other-group"); arrived(old)
        f.batch([group("different-group")], 0)
        old["release"].set(); assert pending.result(TIMEOUT) == "keep-group"
        assert f.get("/other-group") == "keep-group" and f.origin.count("/other-group") == 1
        f.wait_group("unselected-group", "/other-group")

def test_empty_and_rejected_leave_pending(gateway):
    with fixture(gateway) as f:
        for kind in ("empty", "rejected"):
            path = "/no-fence-" + kind
            old = f.origin.plan(path, "unfenced", tags="no-fence-tag", block=True)
            pending = f.future(path); arrived(old)
            if kind == "empty":
                f.batch([], 0)
            else:
                status, _, raw = f.request("POST", "/souin-api/souin/invalidate",
                    json.dumps({"selectors": [key("no-fence"), key("[")]}),
                    {"Content-Type": "application/json"})
                assert status == 422 and json.loads(raw) == {"error": "invalid_selectors"}
            old["release"].set(); assert pending.result(TIMEOUT) == "unfenced"
            assert f.get(path) == "unfenced" and f.origin.count(path) == 1
            f.wait_group("no-fence-tag", path)

def test_storage_identity_and_peer(gateway):
    with fixture(gateway) as f:
        path = "/shared-identity"
        f.origin.plan(path, "shared", tags="identity-tag")
        assert f.get(path) == "shared"
        assert f.get(path, 1) == "shared"
        f.wait_group("identity-tag", path)
        f.origin.plan(path, "isolated", tags="identity-tag")
        assert f.get(path, 2) == "isolated"
        f.wait_group("identity-tag", path, 2)
        f.batch([group("identity-tag")], 1, listener=1)
        assert f.get(path, 2) == "isolated" and f.origin.count(path) == 2
        f.origin.plan(path, "shared-new")
        assert f.get(path) == "shared-new"
        assert f.get(path, 1) == "shared-new" and f.origin.count(path) == 3

def test_independent_pending_storage(gateway):
    with fixture(gateway) as f:
        path = "/isolated-pending"
        old = f.origin.plan(path, "isolated-old", tags="same-tag", block=True)
        pending = f.future(path, 2); arrived(old)
        f.batch([key("isolated-pending"), group("same-tag")], 0)
        old["release"].set(); assert pending.result(TIMEOUT) == "isolated-old"
        assert f.get(path, 2) == "isolated-old" and f.origin.count(path) == 1
        f.wait_group("same-tag", path, 2)

def test_vary_variant_selectivity(gateway):
    with fixture(gateway) as f:
        path = "/vary-selected"
        for lang in ("en", "fr"):
            f.origin.plan(path, "language-"+lang, tags="vary-group", vary="Accept-Language")
            assert f.get(path, headers={"Accept-Language": lang}) == "language-"+lang
        f.wait_group("vary-group", path)
        keys = f.keys(); assert len(keys) == 2, keys
        # Discover public keys; never import key-construction helpers.
        chosen = [k for k in keys if "en" in k and "fr" not in k]
        assert len(chosen) == 1, keys
        f.batch([key("^"+re.escape(chosen[0])+"$")], 1)
        assert len(f.keys()) == 1
        assert f.get(path, headers={"Accept-Language": "fr"}) == "language-fr"
        assert f.origin.count(path) == 2
        f.origin.plan(path, "language-en-new", tags="vary-group", vary="Accept-Language")
        assert f.get(path, headers={"Accept-Language": "en"}) == "language-en-new"
        f.wait_group("vary-group", path)
        f.batch([group("vary-group")], 2)
        assert f.keys() == []

def test_group_cleanup_across_other_memberships(gateway):
    with fixture(gateway) as f:
        f.origin.plan("/cleanup-a", "a", tags="kill, other")
        f.origin.plan("/cleanup-b", "b", tags="other")
        assert f.get("/cleanup-a") == "a" and f.get("/cleanup-b") == "b"
        f.wait_group("kill", "/cleanup-a"); f.wait_group("other", "/cleanup-b")
        f.batch([group("kill")], 1)
        assert not any("cleanup-a" in urllib.parse.unquote(v) for v in f.groups().values()), f.groups()
        assert f.get("/cleanup-b") == "b" and f.origin.count("/cleanup-b") == 1
        f.batch([group("other")], 1)
        assert f.keys() == []

def test_concurrent_batches_distinct_count(gateway):
    with fixture(gateway) as f:
        for i in range(4):
            path = "/concurrent-%d" % i
            f.origin.plan(path, str(i))
            assert f.get(path) == str(i)
        start = threading.Barrier(3)
        def call(listener):
            start.wait(TIMEOUT)
            status, _, raw = f.request("POST", "/souin-api/souin/invalidate",
                json.dumps({"selectors": [key("concurrent-")]}),
                {"Content-Type":"application/json"}, listener)
            assert status == 200, (status,raw)
            count = json.loads(raw)["invalidated"]
            assert type(count) is int, raw
            return count
        a,b = f.pool.submit(call,0),f.pool.submit(call,1)
        start.wait(TIMEOUT)
        counts = [a.result(TIMEOUT), b.result(TIMEOUT)]
        assert sorted(counts) == [0,4], counts
        assert f.keys() == []

def test_independent_coalescing_unchanged(gateway):
    with fixture(gateway) as f:
        path = "/independent-coalescing"
        old = f.origin.plan(path, "original-isolated", block=True)
        first = f.future(path, 2)
        arrived(old)
        f.batch([key("only-other-storage"), group("other-storage-group")], 0)
        # A broken process-global generation would split this request into the
        # second origin plan. The probe is an origin-arrival event, not a sleep
        # or an asserted response-time bound. After releasing the old response,
        # both clients must receive that operation and origin count must be one.
        unexpected = f.origin.plan(path, "INCORRECT-SPLIT")
        sent = threading.Event()
        def waiter():
            conn = http.client.HTTPConnection("127.0.0.1", f.ports[2], timeout=TIMEOUT)
            try:
                conn.request("GET", path, headers={"Host": "souin-verifier.local"})
                sent.set()
                response = conn.getresponse()
                assert response.status == 200, response.status
                return response.read().decode()
            finally:
                conn.close()
        second = f.pool.submit(waiter)
        assert sent.wait(TIMEOUT), "second independent request was not sent"
        split_observed = unexpected["arrived"].wait(3)
        old["release"].set()
        assert first.result(TIMEOUT) == "original-isolated"
        assert second.result(TIMEOUT) == "original-isolated", "unrelated batch split independent coalescing"
        assert not split_observed and f.origin.count(path) == 1, f.origin.count(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", default="/tmp/cache-gateway")
    ap.add_argument("--output", required=True)
    ap.add_argument("--case", default=None)
    args=ap.parse_args()
    tests = [(name, fn) for name,fn in globals().items() if name.startswith("test_") and callable(fn)]
    if args.case:
        tests = [(n,f) for n,f in tests if n == args.case]
        assert tests, "unknown case"
    results=[]
    for name, fn in tests:
        begun=time.monotonic()
        try:
            fn(os.path.abspath(args.gateway))
            item={"id":name,"pass":True}
        except Exception as exc:
            item={"id":name,"pass":False,"error":repr(exc),"traceback":traceback.format_exc()}
        item["seconds"]=round(time.monotonic()-begun,3)
        results.append(item)
        print(json.dumps({k:v for k,v in item.items() if k!="traceback"}), flush=True)
    out={"suite":"independent-http-ftp-v1","cases":results,"passed":sum(x["pass"] for x in results),"total":len(results),"all_passed":all(x["pass"] for x in results)}
    with open(args.output,"w") as f:
        json.dump(out,f,indent=2,ensure_ascii=False)
    return 0 if out["all_passed"] else 1

if __name__=="__main__":
    raise SystemExit(main())

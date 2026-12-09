#!/usr/bin/env python3
"""HTTP contract adapter for durable upload and merge state."""
import argparse
import base64
import binascii
import hashlib
from contextlib import closing
from http.server import HTTPServer
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from core import Handler as CoreHandler, RequestError, LIMIT
from merge import MergeStore


def digest(data):
    return "sha256 " + base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def checksum(value):
    if value is None:
        return None
    if not re.fullmatch(r"sha256 [A-Za-z0-9+/]{43}=", value):
        raise RequestError(400)
    try:
        decoded = base64.b64decode(value[7:], validate=True)
    except (ValueError, binascii.Error) as exc:
        raise RequestError(400) from exc
    if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value[7:]:
        raise RequestError(400)
    return value


class Handler(CoreHandler):
    def receive(self, count):
        expected = checksum(self.headers.get("Upload-Checksum"))
        data = super().receive(count)
        if expected is not None and digest(data) != expected:
            raise RequestError(460)
        return data

    def reply(self, status, headers=None, body=b""):
        headers = dict(headers or {})
        if self.command == "OPTIONS":
            headers["Tus-Extension"] += ",checksum,termination,deferred-concatenation"
            headers["Tus-Checksum-Algorithm"] = "sha256"
        if status == 200 and self.command in ("HEAD", "GET"):
            identity, (data, size, _, _) = self.resource(self.path)
            job = self.server.store.job(identity)
            if job is not None:
                headers.update(self.job_headers(job))
            if size is not None and len(data) == size and (job is None or job["state"] == "complete"):
                headers["Upload-Digest"] = digest(data)
        super().reply(status, headers, body)

    def job_headers(self, job):
        headers = {
            "Upload-Concat-Mode": "deferred", "Upload-Merge-State": job["state"],
        }
        if job["error"] is not None:
            headers["Upload-Merge-Error"] = job["error"]
        return headers

    def create(self):
        mode = self.headers.get("Upload-Concat-Mode")
        final_checksum = self.headers.get("Upload-Final-Checksum")
        if mode is None:
            if final_checksum is not None:
                raise RequestError(400)
            return super().create()
        concat = self.headers.get("Upload-Concat", "")
        if (mode != "deferred" or not concat.startswith("final;")
                or "Upload-Length" in self.headers or "Upload-Defer-Length" in self.headers
                or self.body_size()):
            raise RequestError(400)
        expected = checksum(final_checksum)
        urls = concat[6:].split()
        if not urls:
            raise RequestError(400)
        sources = []
        for url in urls:
            identity, (_, _, _, kind) = self.resource(url)
            if kind != "partial":
                raise RequestError(400)
            sources.append(identity)
        identity = uuid4().hex
        self.server.store.create(identity, concat, self.headers.get("Upload-Metadata"), sources, expected)
        self.reply(201, {
            "Location": "/files/" + identity, "Upload-Offset": 0,
            "Upload-Concat": concat, "Upload-Concat-Mode": mode, "Upload-Merge-State": "waiting",
        })

    def advance(self, path):
        identity, _ = self.resource(path)
        offset = self.integer("Upload-Work-Offset")
        budget = self.integer("Upload-Work-Budget")
        if self.body_size() or not 1 <= budget <= 65536:
            raise RequestError(400)
        state, offset = self.server.store.advance(identity, offset, budget, digest)
        self.reply(204, {"Upload-Offset": offset, "Upload-Merge-State": state})

    def dispatch(self):
        try:
            if self.command not in ("OPTIONS",) and self.headers.get("Tus-Resumable") != "1.0.0":
                self.reply(412, {"Tus-Version": "1.0.0"})
                return
            if self.command == "POST" and self.path.endswith("/advance"):
                self.advance(self.path[:-8])
                return
            if self.command == "DELETE":
                identity, _ = self.resource(self.path)
                if self.body_size():
                    raise RequestError(400)
                self.server.store.delete(identity)
                self.reply(204)
                return
            if self.command == "GET":
                identity, _ = self.resource(self.path)
                job = self.server.store.job(identity)
                if job is not None and job["state"] != "complete":
                    raise RequestError(409)
            super().dispatch()
        except RequestError as exc:
            self.reply(exc.status)

    do_OPTIONS = do_HEAD = do_POST = do_PATCH = do_GET = do_DELETE = dispatch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--data-dir", required=True, type=Path)
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(args.data_dir / "uploads.sqlite3")) as db:
        store = MergeStore(db)
        with HTTPServer((args.host, args.port), Handler) as server:
            server.db = db
            server.store = store
            server.serve_forever()


if __name__ == "__main__":
    main()

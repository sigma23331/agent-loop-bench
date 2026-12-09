#!/usr/bin/env python3
from http.server import BaseHTTPRequestHandler
import re
from urllib.parse import urlsplit
from uuid import uuid4

LIMIT = 8 << 20
VERSION = "1.0.0"
MEDIA = "application/offset+octet-stream"


class RequestError(Exception):
    def __init__(self, status):
        self.status = status


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, status, headers=None, body=b""):
        self.send_response(status)
        if self.command != "OPTIONS":
            self.send_header("Tus-Resumable", VERSION)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        for key, value in (headers or {}).items():
            self.send_header(key, str(value))
        self.end_headers()
        self.close_connection = True
        if body:
            self.wfile.write(body)

    def integer(self, name):
        raw = self.headers.get(name)
        if raw is None or not re.fullmatch(r"[0-9]+", raw):
            raise RequestError(400)
        digits = raw.lstrip("0")
        return int(digits or "0") if len(digits) <= 8 else LIMIT + 1

    def resource(self, target):
        try:
            url = urlsplit(target)
        except ValueError as exc:
            raise RequestError(400) from exc
        if ((url.scheme or url.netloc)
                and (url.scheme != "http" or url.netloc != self.headers.get("Host"))):
            raise RequestError(400)
        match = re.fullmatch(r"/files/([A-Za-z0-9_-]+)", url.path)
        if not match or url.query or url.fragment:
            raise RequestError(400)
        row = self.server.db.execute(
            "SELECT data, size, metadata, concat FROM uploads WHERE id = ?", (match[1],)
        ).fetchone()
        if row is None:
            raise RequestError(404)
        return match[1], row

    def body_size(self):
        return self.integer("Content-Length") if "Content-Length" in self.headers else 0

    def media(self):
        if self.headers.get_content_type() != MEDIA:
            raise RequestError(415)

    def receive(self, count):
        data = self.rfile.read(count)
        if len(data) != count:
            raise RequestError(400)
        return data

    def create(self):
        concat = self.headers.get("Upload-Concat")
        metadata = self.headers.get("Upload-Metadata")
        count = self.body_size()
        if concat is None or concat == "partial":
            fixed = "Upload-Length" in self.headers
            deferred = self.headers.get("Upload-Defer-Length")
            if fixed == (deferred is not None) or deferred not in (None, "1"):
                raise RequestError(400)
            size = self.integer("Upload-Length") if fixed else None
            if count:
                self.media()
            if (size is not None and size > LIMIT) or count > (LIMIT if size is None else size):
                raise RequestError(413)
            data = self.receive(count)
        else:
            if (not concat.startswith("final;") or count
                    or "Upload-Length" in self.headers or "Upload-Defer-Length" in self.headers):
                raise RequestError(400)
            urls = concat[len("final;"):].split()
            if not urls:
                raise RequestError(400)
            parts = []
            size = 0
            for url in urls:
                _, (part, length, _, kind) = self.resource(url)
                if kind != "partial" or length is None or len(part) != length:
                    raise RequestError(400)
                size += length
                if size > LIMIT:
                    raise RequestError(413)
                parts.append(part)
            data = b"".join(parts)
        identity = uuid4().hex
        with self.server.db:
            self.server.db.execute(
                "INSERT INTO uploads VALUES (?, ?, ?, ?, ?)",
                (identity, data, size, metadata, concat),
            )
        headers = {"Location": f"/files/{identity}", "Upload-Offset": len(data)}
        if concat is not None:
            headers["Upload-Concat"] = concat
        self.reply(201, headers)

    def patch(self, identity, data, size, concat):
        self.media()
        offset = self.integer("Upload-Offset")
        if concat and concat.startswith("final;"):
            raise RequestError(403)
        if offset != len(data):
            raise RequestError(409)
        if "Upload-Length" in self.headers:
            declared = self.integer("Upload-Length")
            if declared < offset or (size is not None and declared != size):
                raise RequestError(400)
            if declared > LIMIT:
                raise RequestError(413)
            size = declared
        count = self.body_size()
        if offset + count > (LIMIT if size is None else size):
            raise RequestError(413)
        updated = data + self.receive(count)
        with self.server.db:
            self.server.db.execute(
                "UPDATE uploads SET data=?, size=? WHERE id=?", (updated, size, identity)
            )
        self.reply(204, {"Upload-Offset": len(updated)})

    def dispatch(self):
        try:
            if self.command == "OPTIONS":
                self.reply(204, {
                    "Tus-Version": VERSION, "Tus-Max-Size": LIMIT,
                    "Tus-Extension": "creation,creation-with-upload,creation-defer-length,concatenation",
                })
                return
            if self.headers.get("Tus-Resumable") != VERSION:
                self.reply(412, {"Tus-Version": VERSION})
                return
            method = self.command
            if method == "POST" and self.headers.get("X-HTTP-Method-Override") == "PATCH":
                method = "PATCH"
            if method == "POST" and self.path == "/files":
                self.create()
                return
            identity, (data, size, metadata, concat) = self.resource(self.path)
            if method == "PATCH":
                self.patch(identity, data, size, concat)
            elif method == "HEAD":
                headers = {"Upload-Offset": len(data), "Cache-Control": "no-store"}
                headers.update({"Upload-Defer-Length": 1} if size is None else {"Upload-Length": size})
                if metadata is not None:
                    headers["Upload-Metadata"] = metadata
                if concat is not None:
                    headers["Upload-Concat"] = concat
                self.reply(200, headers)
            elif method == "GET":
                if size is None or len(data) != size:
                    raise RequestError(409)
                self.reply(200, {"Content-Type": "application/octet-stream"}, data)
            else:
                raise RequestError(404)
        except RequestError as exc:
            self.reply(exc.status)

    do_OPTIONS = do_HEAD = do_POST = do_PATCH = do_GET = dispatch

"""Record DeepSeek requests and optionally enforce a per-trial generation budget."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import hmac
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

if __package__:
    from .messages_route import MESSAGES_PATH, MessageEvidence
else:
    from messages_route import MESSAGES_PATH, MessageEvidence


UPSTREAM = "https://api.deepseek.com"
GENERATE_PATHS = {"/anthropic/v1/messages", "/responses", "/chat/completions"}
POST_PATHS = GENERATE_PATHS | {"/anthropic/v1/messages/count_tokens"}
REQUEST_HEADERS = ("Accept", "Content-Type", "Anthropic-Version", "Anthropic-Beta")
RESPONSE_HEADERS = ("Content-Type", "Content-Encoding", "Request-Id", "X-Request-Id", "Retry-After")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RecorderServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, address, api_key, log, budget=None, client_token=None, *, upstream=UPSTREAM, gated=False, messages=None):
        super().__init__(address, RecorderHandler)
        self.api_key = api_key.encode()
        self.client_token = (client_token or api_key).encode()
        self.log = log
        self.log_lock = threading.Lock()
        self.upstream = upstream
        self.messages = messages
        self.deadline = None
        self.stopped = gated
        self.budget = budget
        self.model_calls = 0
        self.budget_lock = threading.Lock()
        self.request_attempts = {}

    def record(self, event, **fields):
        line = json.dumps({"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields})
        with self.log_lock:
            print(line, file=self.log, flush=True)

    def arm(self, timeout_sec):
        with self.budget_lock:
            self.deadline = time.monotonic() + timeout_sec
            self.stopped = False

    def stop(self, reason):
        with self.budget_lock:
            if not self.stopped:
                self.stopped = True
                self.record("gateway_stopped", reason=reason, model_calls=self.model_calls)

    def reserve(self, fields, body):
        with self.budget_lock:
            if not self.stopped and self.deadline is not None and time.monotonic() >= self.deadline:
                self.stopped = True
                self.record("gateway_stopped", reason="deadline", model_calls=self.model_calls)
            if self.stopped:
                self.record("rejected_after_stop", **fields)
                return "trial_stopped"
            if not fields["generation"]:
                self.record("forwarded", **fields)
                return None
            request_key = (fields["route"], sha256(body).digest())
            attempt = self.request_attempts.get(request_key, 0) + 1
            self.request_attempts[request_key] = attempt
            if self.budget is not None and self.model_calls >= self.budget:
                self.record(
                    "blocked", **fields, budget=self.budget, model_calls=self.model_calls,
                    reason="budget_exhausted", identical_attempt=attempt,
                )
                return "budget_exhausted"
            self.model_calls += 1
            self.record(
                "forwarded", **fields, generation_index=self.model_calls, identical_attempt=attempt,
            )
            return None


class RecorderHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            self.send_response(204)
            self.end_headers()
        elif path == "/models" and self.server.messages is None:
            self.forward(path, None)
        else:
            self.error_response(404, "unsupported_route")

    def do_POST(self):
        path = urlsplit(self.path).path
        paths = {MESSAGES_PATH, MESSAGES_PATH + "/count_tokens"} if self.server.messages else POST_PATHS
        if path not in paths:
            self.error_response(404, "unsupported_route")
            return
        try:
            size = int(self.headers["Content-Length"])
            if size < 1 or size > 32 * 1024 * 1024:
                raise ValueError
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError
        except (TypeError, ValueError):
            self.error_response(400, "invalid_content_length")
            return
        self.forward(path, body)

    def authorized(self):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        token = token or self.headers.get("X-Api-Key", "")
        return hmac.compare_digest(token.encode(), self.server.client_token)

    def error_response(self, status, code, retry_after=None):
        error = {"type": code, "message": code}
        if code == "budget_exhausted":
            error = {"type": "invalid_request_error", "code": code,
                     "message": "Trial model generation budget exhausted."}
        body = json.dumps({"type": "error", "error": error}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if retry_after and retry_after.isascii() and retry_after.isdigit() and len(retry_after) <= 5:
            self.send_header("Retry-After", retry_after)
        self.end_headers()
        self.wfile.write(body)

    def forward(self, path, body):
        if not self.authorized():
            self.error_response(401, "unauthorized")
            return

        model = None
        if body is not None:
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict):
                    raise ValueError
                model = payload.get("model")
                if not isinstance(model, str) or len(model) > 128:
                    model = None
            except ValueError:
                self.error_response(400, "invalid_json")
                return

        fields = {
            "request_id": uuid4().hex,
            "route": path,
            "model": model,
            "generation": self.command == "POST" and path in GENERATE_PATHS,
        }
        headers = {key: self.headers[key] for key in REQUEST_HEADERS if key in self.headers}
        route = self.server.messages
        key = self.server.api_key.decode()
        query = urlsplit(self.path).query
        if route:
            target, error = route.request(path, payload, body, fields, headers, key)
            if error:
                self.server.record("request_rejected", **fields, reason=error)
                self.error_response(400, error)
                return
            upstream_url, body = target
            retry_count = self.headers.get("X-Stainless-Retry-Count", "")
            if retry_count.isascii() and retry_count.isdigit() and len(retry_count) <= 4:
                fields["sdk_retry_count"] = int(retry_count)
            if query == "beta=true":
                upstream_url += "?beta=true"
            opener = build_opener(ProxyHandler({}), NoRedirect())
        else:
            headers["Authorization"] = "Bearer " + key
            upstream_url = self.server.upstream + path + ("?" + query if query else "")
            opener = build_opener(NoRedirect())
        request = Request(upstream_url, data=body, headers=headers, method=self.command)
        rejection = self.server.reserve(fields, body)
        if rejection:
            self.error_response(400 if rejection == "budget_exhausted" else 410, rejection)
            return

        try:
            response = opener.open(request, timeout=120)
        except HTTPError as error:
            response = error
        except (URLError, OSError, HTTPException) as error:
            self.server.record("upstream_error", **fields, error=type(error).__name__)
            self.error_response(502, "upstream_connection_error")
            return

        with response:
            self.server.record("upstream_response", **fields, status=response.code)
            if route and not 200 <= response.code < 300:
                # Keep the upstream status for Claude Code's retry policy, but never log
                # or relay arbitrary provider diagnostics, redirect URLs, or headers.
                self.error_response(response.code, "provider_http_error", response.headers.get("Retry-After"))
                return
            evidence = (MessageEvidence(response.headers.get("Content-Type", ""))
                        if route and fields["generation"] else None)
            self.send_response(response.code)
            for header in (("Content-Type", "Content-Encoding") if route else RESPONSE_HEADERS):
                if header in response.headers:
                    self.send_header(header, response.headers[header])
            self.end_headers()

            try:
                while chunk := response.read1(65536):
                    if evidence:
                        evidence.feed(chunk)
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (OSError, HTTPException) as error:
                self.server.record("stream_error", **fields, error=type(error).__name__)
            else:
                self.server.record("finished", **fields)
            finally:
                if evidence:
                    observed = evidence.result(key, self.server.client_token.decode())
                    observed["protocol_ok"] &= evidence.streaming == fields["stream"]
                    self.server.record("message_evidence", **fields, **observed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--budget", type=int, help="Maximum generation requests for this process")
    args = parser.parse_args()
    if args.budget is not None and args.budget < 0:
        parser.error("--budget must be nonnegative")
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        parser.error("DEEPSEEK_API_KEY is required")

    with args.log.open("x", encoding="utf-8") as log:
        with RecorderServer(("127.0.0.1", args.port), api_key, log, budget=args.budget) as server:
            print(f"Listening on 127.0.0.1:{server.server_port}; logs: {args.log}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()

"""Generic HTTP transport; no tracker/domain modules or storage are imported."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener


def standby_origin(value):
    try:
        p = urlsplit(value)
        if p.scheme == 'http' and p.hostname and p.port and not p.username and not p.password and not p.query and not p.fragment and p.path in ('', '/'):
            return value.rstrip('/')
    except ValueError:
        pass
    return None


class RemoteError(Exception):
    def __init__(self, message, standby=None):
        super().__init__(message)
        self.standby = standby


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(base, path, method='GET', payload=None, key=None, raw=False):
    headers = {}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers['Content-Type'] = 'application/json'
    if key is not None:
        headers['Idempotency-Key'] = key
    try:
        req = Request(base + path, body, headers, method=method)
        with build_opener(NoRedirect).open(req, timeout=1) as response:
            status, data = response.status, response.read()
        decoded = data.decode()
        standby = re.search(r'This is standby RM\. Redirecting to the current active RM: (http://[^/\s]+)', decoded)
        if standby:
            raise RemoteError('standby', standby_origin(standby[1]))
        if raw:
            return status, decoded
        return status, json.loads(decoded)
    except HTTPError as exc:
        content = exc.read().decode(errors='replace')
        match = re.search(r'This is standby RM\. Redirecting to the current active RM: (http://[^/\s]+)', content)
        raise RemoteError('http_' + str(exc.code), standby_origin(match[1]) if match else None) from exc
    except (URLError, TimeoutError, OSError, ValueError, UnicodeError) as exc:
        raise RemoteError(type(exc).__name__) from exc

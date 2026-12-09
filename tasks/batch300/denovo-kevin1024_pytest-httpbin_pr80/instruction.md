Implement the Python repository from scratch in `/workspace/pytest-httpbin` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pytest-httpbin` is a pytest plugin for testing HTTP client code against a local copy of the `httpbin` application instead of the public `httpbin.org` service. Its primary interface is a set of pytest fixtures that start loopback HTTP and HTTPS servers in the background for the duration of a test session, giving tests a stable, fast, offline-friendly target for exercising request and response behavior.

The repository is centered on fixture-driven test integration rather than a standalone service or CLI. Installing the package registers the plugin with pytest, after which tests can request server objects such as `httpbin`, `httpbin_secure`, or the parametrized `httpbin_both`. Those objects expose connection metadata (`host`, `port`, `url`) and simple URL-building helpers, so test code can address bundled `httpbin` endpoints directly while the plugin manages server startup, shutdown, and protocol selection.

Major workflows include:
- **Local HTTP/HTTPS test targets**: launch embedded `httpbin` servers on loopback, including TLS-backed testing with the packaged certificate and key.
- **Certificate-aware client testing**: provide the CA bundle path and a fixture that sets `REQUESTS_CA_BUNDLE` so certificate-verifying clients can trust the local HTTPS server.
- **Pytest and class-based integration**: support both ordinary fixture injection and class-oriented test suites through fixtures and exported `usefixtures` decorators.
- **Deterministic or ephemeral binding**: run on random ports by default, with optional fixed ports via environment variables for integration scenarios that need predictable addresses.

In practice, users interact with `pytest-httpbin` by declaring fixtures in their tests; the plugin handles the embedded server lifecycle and exposes a lightweight Python API around the running server instances.

## Pytest httpbin fixtures

`pytest-httpbin` is a pytest plugin that makes a local `httpbin` WSGI application available through named pytest fixtures. The plugin module owns fixture registration, starts the embedded HTTP/HTTPS servers for pytest users, and exposes small convenience fixtures for protocol selection, class-based tests, and HTTPS certificate trust.

### Component: Pytest plugin registration

**Plugin module**: `pytest_httpbin.plugin`

**Pytest discovery contract:** an installed distribution must register a pytest entry point in group `pytest11` with the exact mapping:

```text
httpbin = pytest_httpbin.plugin
```

This entry point is the automatic-loading mechanism that makes the fixtures available by name without requiring projects to add their own `pytest_plugins` declaration or import the fixture functions manually.

### Component: Server fixtures in `pytest_httpbin.plugin`

These fixtures serve the `httpbin.app` WSGI application using the server wrappers from `pytest_httpbin.serve`. The yielded server objects expose at least:

- `host`: bound interface address.
- `port`: bound port number.
- `url`: base URL string in `{protocol}://{host}:{port}` form.
- `join(url, allow_fragments=True)`: URL-building helper based on standard URL joining.
- `server + suffix`: string-style concatenation equivalent to `server.url + suffix`.

#### Fixture: `httpbin`

**Import Path**: `from pytest_httpbin.plugin import httpbin`

**Signature:**
```python
@pytest.fixture(scope="session")
def httpbin(request): ...
```

**Behavior:** Creates a plain HTTP server for `httpbin.app`, starts it through the server context-manager lifecycle, and yields the running `pytest_httpbin.serve.Server` object for the entire pytest session. Its returned object's `url` uses the `http://` scheme.

**Returns:** Generator-style fixture yielding a running server object. Teardown stops the server when the session fixture is finalized.

#### Fixture: `httpbin_secure`

**Import Path**: `from pytest_httpbin.plugin import httpbin_secure`

**Signature:**
```python
@pytest.fixture(scope="session")
def httpbin_secure(request): ...
```

**Behavior:** Creates an HTTPS server for `httpbin.app`, starts it through the same server context-manager lifecycle, and yields the running `pytest_httpbin.serve.SecureServer` object for the entire pytest session. Its returned object's `url` uses the `https://` scheme and relies on the package's bundled certificate support.

**Returns:** Generator-style fixture yielding a running secure server object. Teardown stops the server when the session fixture is finalized.

#### Fixture: `httpbin_both`

**Import Path**: `from pytest_httpbin.plugin import httpbin_both`

**Signature:**
```python
@pytest.fixture(scope="session", params=["http", "https"])
def httpbin_both(request, httpbin, httpbin_secure): ...
```

**Behavior:** Parametrized fixture for running the same test once against the HTTP server and once against the HTTPS server.

**Parameters:**
- `request`: pytest request object; normal fixture parametrization supplies `request.param` as either the exact string `"http"` or `"https"`.
- `httpbin`: the plain HTTP fixture object.
- `httpbin_secure`: the HTTPS fixture object.

**Returns:**
- Returns `httpbin` when `request.param == "http"`.
- Returns `httpbin_secure` when `request.param == "https"`.

Only the two declared parameter values are part of the public fixture contract.

### Component: Class-based test integration fixtures and decorators

These APIs support class-collected tests where pytest provides a `request.cls` target. The fixtures are side-effect-only: they attach the already-created server object to the class and do not return or yield a meaningful value.

#### Fixture: `class_based_httpbin`

**Import Path**: `from pytest_httpbin.plugin import class_based_httpbin`

**Signature:**
```python
@pytest.fixture(scope="class")
def class_based_httpbin(request, httpbin): ...
```

**Behavior:** In a class context, attaches the existing `httpbin` fixture object as `request.cls.httpbin`. Intended for activation through `pytest.mark.usefixtures` or the package-root decorator below.

**Returns:** No explicit return value; the observable effect is the `httpbin` class attribute.

#### Fixture: `class_based_httpbin_secure`

**Import Path**: `from pytest_httpbin.plugin import class_based_httpbin_secure`

**Signature:**
```python
@pytest.fixture(scope="class")
def class_based_httpbin_secure(request, httpbin_secure): ...
```

**Behavior:** In a class context, attaches the existing `httpbin_secure` fixture object as `request.cls.httpbin_secure`.

**Returns:** No explicit return value; the observable effect is the `httpbin_secure` class attribute.

#### Package-root decorator markers

**Import Path**: `import pytest_httpbin`

The package root defines these attributes for direct access on the imported package object:

```python
pytest_httpbin.use_class_based_httpbin
pytest_httpbin.use_class_based_httpbin_secure
```

They are pytest marker decorators equivalent to:

- `pytest.mark.usefixtures("class_based_httpbin")`
- `pytest.mark.usefixtures("class_based_httpbin_secure")`

Applying `pytest_httpbin.use_class_based_httpbin` to a class enables `self.httpbin`; applying `pytest_httpbin.use_class_based_httpbin_secure` enables `self.httpbin_secure`. They may be used together on the same class.

### Component: CA bundle environment fixture

#### Fixture: `httpbin_ca_bundle`

**Import Path**: `from pytest_httpbin.plugin import httpbin_ca_bundle`

**Signature:**
```python
@pytest.fixture(scope="function")
def httpbin_ca_bundle(monkeypatch): ...
```

**Behavior:** Sets the process environment variable `REQUESTS_CA_BUNDLE` to the path returned by `pytest_httpbin.certs.where()` for the duration managed by pytest's `monkeypatch` fixture. This fixture is only an environment wrapper around `pytest_httpbin.certs.where()`; it should not compute an independent certificate path.

**Parameters:**
- `monkeypatch`: pytest's built-in fixture for temporary environment mutation.

**Returns:** No explicit return value. Its effect is the temporary environment setting, which allows certificate-verifying clients that honor `REQUESTS_CA_BUNDLE` to trust the local HTTPS server.

## HTTP and HTTPS endpoint variants

This ability exposes the local `httpbin` application through protocol-specific pytest fixtures: one plain HTTP endpoint, one TLS-backed HTTPS endpoint, and one parametrized fixture that runs the same test logic against both endpoint variants.

### Component: Protocol fixture entry points

These names are consumed primarily as pytest fixture names after the package is installed as a pytest plugin. They are defined in the plugin module, but normal user code requests them by adding `httpbin`, `httpbin_secure`, or `httpbin_both` parameters to pytest test functions.

#### Fixture: `httpbin`

**Import Path**: `pytest_httpbin.plugin` fixture name `httpbin`

**Signature:**
```python
@pytest.fixture(scope="session")
def httpbin(request): ...
```

**Returns:**
A session-scoped running server object for the bundled `httpbin` WSGI app using the `http://` scheme.

**Behavior contract:**
- The fixture starts the plain HTTP endpoint before yielding and shuts it down during session fixture teardown.
- `httpbin.url` is a base URL beginning with `http://` and including the actual bound host and port.
- Requests to normal httpbin endpoints such as `httpbin.url + "/get"` and `httpbin + "/get"` should be served by the local app.

#### Fixture: `httpbin_secure`

**Import Path**: `pytest_httpbin.plugin` fixture name `httpbin_secure`

**Signature:**
```python
@pytest.fixture(scope="session")
def httpbin_secure(request): ...
```

**Returns:**
A session-scoped running server object for the same bundled `httpbin` app using the `https://` scheme and the package’s local TLS certificate support.

**Behavior contract:**
- `httpbin_secure.url` is a base URL beginning with `https://` and including the actual bound host and port.
- The HTTPS endpoint serves the same application semantics as the HTTP endpoint, including streaming/chunked endpoints and redirects.
- For `/redirect-to?url=/html` with redirects disabled, the HTTPS variant returns status code `302` and a `Location` header exactly equal to `/html`.
- Bad TLS or certificate interactions may fail for that client request, but they must not permanently wedge or kill the secure fixture; later valid HTTPS requests to the same fixture remain usable.

#### Fixture: `httpbin_both`

**Import Path**: `pytest_httpbin.plugin` fixture name `httpbin_both`

**Signature:**
```python
@pytest.fixture(scope="session", params=["http", "https"])
def httpbin_both(request, httpbin, httpbin_secure): ...
```

**Parameters:**
- `request`: pytest’s fixture request object. Under normal fixture parametrization, `request.param` is one of the exact strings `"http"` or `"https"`.
- `httpbin`: the plain HTTP fixture object.
- `httpbin_secure`: the HTTPS fixture object.

**Returns:**
- The same object yielded by `httpbin` when `request.param == "http"`.
- The same object yielded by `httpbin_secure` when `request.param == "https"`.

**Behavior contract:**
- The exact parametrization values are `params=["http", "https"]`, so a test function requesting `httpbin_both` is executed once with the HTTP endpoint and once with the HTTPS endpoint.
- The fixture does not create a proxy or wrapper; callers receive the selected underlying server object with the same attributes and helpers described below.
- If called outside its declared pytest parametrization with an unexpected `request.param`, the function has no explicit fallback value and therefore falls through with `None`.

### Component: Shared returned server-object contract

All three protocol fixtures expose the same minimal object interface to test code. The concrete server implementation is supporting infrastructure for other abilities; for this ability, the fixture-facing schema is the public contract.

**Required attributes and helpers:**
- `host`: the actual bound host for the local loopback server.
- `port`: the actual bound port, including the OS-assigned ephemeral port when no fixed port is configured.
- `url`: a string base URL in the form `{scheme}://{host}:{port}`, where the scheme is `http` for `httpbin` and `https` for `httpbin_secure`.
- `join(url, allow_fragments=True)`: returns URL-join behavior using the fixture’s base `url` as the first argument; for example, `join("foo")` produces `server.url + "/foo"` for the common relative-path case.
- `server + suffix`: string-style concatenation equivalent to `server.url + suffix`; it does not perform slash normalization.

### Component: Package-root class decorators for protocol variants

The package root also exports decorator-style pytest marker aliases that mirror the HTTP/HTTPS fixture split for class-based tests.

#### Decorator marker: `pytest_httpbin.use_class_based_httpbin`

**Import Path**: `import pytest_httpbin`; access as `pytest_httpbin.use_class_based_httpbin`

**Definition contract:**
```python
use_class_based_httpbin = pytest.mark.usefixtures("class_based_httpbin")
```

Applying this marker to a test class activates the class-scoped fixture that attaches the HTTP endpoint object as `self.httpbin` on test instances.

#### Decorator marker: `pytest_httpbin.use_class_based_httpbin_secure`

**Import Path**: `import pytest_httpbin`; access as `pytest_httpbin.use_class_based_httpbin_secure`

**Definition contract:**
```python
use_class_based_httpbin_secure = pytest.mark.usefixtures("class_based_httpbin_secure")
```

Applying this marker to a test class activates the class-scoped fixture that attaches the HTTPS endpoint object as `self.httpbin_secure` on test instances.

### Component: Supporting protocol selection internals

The fixture layer distinguishes variants by using a plain HTTP server implementation for `httpbin` and a TLS-capable server implementation for `httpbin_secure`. Those supporting classes own lifecycle, threading, certificate loading, secure WSGI environment setup, and fixed-port behavior; this ability relies only on their observable fixture outputs: the selected scheme, the shared server-object interface, and the HTTPS endpoint’s ability to continue serving after failed TLS setup attempts.

## Embedded server lifecycle

This ability is the runtime core behind the pytest fixtures: it constructs local WSGI servers for the bundled `httpbin` application, binds them on loopback or a configured host/port, starts serving in a background thread, and tears the server down through context-manager semantics.

### Component: Public lifecycle classes

#### Class: `pytest_httpbin.serve.Server`

**Import Path**: `from pytest_httpbin import serve` then access `serve.Server`

**Signature:**
```python
class Server:
    port_envvar = "HTTPBIN_HTTP_PORT"

    def __init__(self, host="127.0.0.1", port=0, application=None, **kwargs): ...
    def start(self): ...
    def stop(self): ...
    def __enter__(self): ...
    def __exit__(self, *args, **kwargs): ...
    def __del__(self): ...
```

**Parameters:**
- `host` (`str`): bind address. Default is `"127.0.0.1"`.
- `port` (`int`): requested port. Default is `0`, allowing the OS to choose an ephemeral port.
- `application`: WSGI application object to serve. The instance stores this as `app` and uses it when creating the underlying WSGI server.
- `**kwargs`: forwarded to the WSGI server factory; lifecycle code supplies its own request-handler class.

**Construction and state:**
- Initialization immediately creates and binds the underlying WSGI server; binding is not deferred until `start()`.
- If `HTTPBIN_HTTP_PORT` is present in the environment, `int(os.environ["HTTPBIN_HTTP_PORT"])` overrides the `port` argument before binding. Conversion or bind failures are not masked.
- After construction, `host` and `port` reflect the actual bound server address, and `protocol` is initialized to `"http"`.
- Initialization also prepares one background serving thread for the underlying server’s serve-forever loop. The thread is one-shot; the supported lifecycle is a single construction → start/context entry → stop/context exit cycle.

**Lifecycle methods:**
- `start()` starts the prepared background thread and returns `None`. It does not bind the socket and does not create a replacement thread.
- `stop()` requests shutdown of the underlying server and returns `None`. It does not join the background thread; joining is part of context-manager exit.
- `__enter__()` calls `start()` and returns `self`, allowing fixture code to yield a ready server from `with serve.Server(...) as server:`.
- `__exit__(*args, **kwargs)` performs cleanup in this order: request server shutdown, run the underlying server context-manager exit with the same arguments, join the background thread, and return the suppression value from the underlying context-manager exit.
- `__del__()` is a best-effort cleanup hook: if the instance has an underlying `_server`, it calls `stop()`.

**Notes:**
- Server objects also expose the connection metadata and URL helper surface documented in the “Server connection metadata” ability (`host`, `port`, `url`, `join(...)`, and `+` URL appending). Those helpers are part of the same object but are not the focus of this lifecycle section.

#### Class: `pytest_httpbin.serve.SecureServer`

**Import Path**: `from pytest_httpbin import serve` then access `serve.SecureServer`

**Signature:**
```python
class SecureServer(Server):
    port_envvar = "HTTPBIN_HTTPS_PORT"

    def __init__(self, host="127.0.0.1", port=0, application=None, **kwargs): ...
```

**Parameters and returns:**
- Accepts the same constructor parameters as `Server` and returns an initialized HTTPS-capable server instance.

**Behavior:**
- Inherits the same `start()`, `stop()`, `__enter__()`, `__exit__()`, and `__del__()` lifecycle contract as `Server`.
- Uses `HTTPBIN_HTTPS_PORT` as its environment-variable port override, with the same integer conversion and immediate-binding semantics.
- Forces the TLS-capable WSGI server class by assigning `kwargs["server_class"]` before delegating to `Server.__init__`; this overwrites any caller-supplied `server_class` value.
- After base initialization, sets `protocol` to `"https"`, so inherited URL metadata reports an HTTPS base URL.

### Component: Fixture lifecycle interaction

The session-scoped fixture layer constructs these classes inside context managers: the HTTP fixture uses `serve.Server(application=httpbin_app)`, and the HTTPS fixture uses `serve.SecureServer(application=httpbin_app)`. Because construction binds immediately, attributes such as `port` are available before the context is entered; because `__enter__()` starts serving and `__exit__()` joins the thread after shutdown, fixture teardown leaves no active serving thread for that server instance.

### Component: Internal HTTPS serving behavior

`SecureServer` relies on an internal `SecureWSGIServer` role to perform TLS setup for accepted connections. That internal server loads the packaged certificate/key pair, marks the WSGI environment as secure for HTTPS requests, and dispatches through the same request-handling path used by the plain HTTP server.

During TLS setup or request dispatch for an accepted secure connection, broad exceptions are caught so one bad client does not terminate the background server loop. The observable diagnostic output is two lines printed to standard output:

```text
pytest-httpbin server hit an exception serving request: <exception text>
attempting to ignore so the rest of the tests can run
```

A failed certificate setup or incomplete TLS handshake therefore affects that connection only; later HTTPS requests to the same running server must still be accepted.

### Component: Shared request-handling dependency

Both HTTP and HTTPS lifecycle paths use internal `Handler` and `ServerHandler` roles for actual WSGI request/response handling. For this lifecycle ability, the important contract is that the same compatibility layer is installed for both protocols; details such as HTTP/1.1 responses, explicit `Connection: Close`, request logging, and removal of an absent `CONTENT_TYPE` are documented under the “HTTP request handling compatibility” ability. `CERT_DIR` is an internal constant identifying the packaged certificate directory used by the HTTPS serving path rather than a separate lifecycle API.

## Server connection metadata

This ability is the test-facing metadata surface of each running local server: callers receive an object that exposes its actual listening address and builds endpoint URLs from that address without hard-coding protocol, host, or port.

### Component: Public server object surface

#### Class: `pytest_httpbin.serve.Server`

**Import Path**: primary tested form is `from pytest_httpbin import serve`, then access `serve.Server`. The direct submodule form `from pytest_httpbin.serve import Server` is also a valid import form.

**Signature:**
```python
class Server:
    port_envvar = "HTTPBIN_HTTP_PORT"

    def __init__(self, host: str = "127.0.0.1", port: int = 0, application=None, **kwargs) -> None: ...
    def __add__(self, other: str) -> str: ...
    @property
    def url(self) -> str: ...
    def join(self, url: str, allow_fragments: bool = True) -> str: ...
```

**Constructor parameters:**
- `host`: requested bind host; defaults to loopback, `"127.0.0.1"`.
- `port`: requested bind port; defaults to `0`, allowing the OS to choose an available port.
- `application`: WSGI application served by the underlying server.
- `**kwargs`: forwarded to the WSGI server factory.

**Construction and attributes:**
- Construction immediately creates and binds the underlying listening server; metadata is available before `start()` or context-manager entry.
- `host` and `port` are plain instance attributes populated from the actual bound listening address, not merely copied from the constructor inputs. With `port=0`, `port` becomes the assigned ephemeral port.
- `protocol` is a plain instance attribute initialized to the exact string `"http"`.
- If `HTTPBIN_HTTP_PORT` is present in the environment, its integer value overrides the `port` argument before binding. Normal conversion or binding errors are not wrapped in custom exception types.

### Component: Computed base URL

#### Property: `pytest_httpbin.serve.Server.url`

`pytest_httpbin.serve.Server.url` is a computed property, not a fixed constructor-time string. Each access returns the exact format:

```python
f"{self.protocol}://{self.host}:{self.port}"
```

For `Server`, the default scheme is therefore `http://`. HTTPS server objects share this same property and differ by setting `protocol` to `"https"`, so the same metadata contract produces an `https://` base URL for secure fixtures.

### Component: URL composition helpers

#### Method: `pytest_httpbin.serve.Server.join`

**Signature:**
```python
def join(self, url: str, allow_fragments: bool = True) -> str: ...
```

Returns `urllib.parse.urljoin(self.url, url, allow_fragments=allow_fragments)`. This helper uses standard `urljoin` normalization; for example, with base URL `<base>`, `join("foo")` returns `<base>/foo`.

#### Operator: `Server.__add__`

**Signature:**
```python
def __add__(self, other: str) -> str: ...
```

Returns `self.url + other` exactly. This is a string-concatenation shortcut for expressions such as `server + "/get"`; it performs no path joining or slash normalization.

### Component: Fixture-facing metadata contract

The `httpbin`, `httpbin_secure`, and `httpbin_both` fixtures yield server objects with the same shape: `host`, `port`, `protocol`, `url`, `join(...)`, and `+` URL appending. `httpbin_secure` uses the secure server variant but inherits the metadata helpers unchanged; only the protocol/scheme differs. `httpbin_both` returns one of those same server objects rather than wrapping or transforming it.

## HTTP request handling compatibility

This ability defines the request/response compatibility behavior shared by the local HTTP and HTTPS `httpbin` servers. The server stack customizes `wsgiref` handling so client tests see HTTP/1.1 responses, explicit connection closing, preserved request logging, and a WSGI environment that does not invent a `Content-Type` value when the client omitted that header.

### Component: Observable response behavior

The embedded server must emit responses that are friendly to ordinary HTTP clients while still serving one request per accepted connection.

**Behavior contract:**
- Raw HTTP responses start with the status-line prefix `HTTP/1.1`.
- Every completed response includes a `Connection` header with the value `Close` using that value casing.
- Each TCP connection handles at most one HTTP request. Clients may make repeated requests, including through a `requests.Session`, because the background server continues accepting new connections, not because keep-alive is supported.
- Completed requests are still reported through the request handler's normal logging hook when the response is finalized. The log call receives the response status code and the number of response bytes sent.
- Response finalization must still complete even if the logging hook itself raises an exception.

**Supporting internals:**
`ServerHandler` is the internal response helper responsible for the HTTP/1.1 status line, explicit `Connection: Close`, and request-log preservation. It is not a separate documented import surface for this ability.

### Component: Request environment normalization

The WSGI environment passed to the bundled `httpbin` application must reflect the incoming request headers accurately.

**Behavior contract:**
- If the incoming request has no `Content-Type` header at all, the WSGI environ presented to the application must not contain the `CONTENT_TYPE` key.
- If the incoming request supplies a `Content-Type` header, its value is preserved in the WSGI environ. Charset-bearing values such as `text/html; charset=utf-8` must remain available to the application so UTF-8 request bodies decode correctly.
- As a user-visible result, a plain GET request to `/headers` must not report a `Content-Type` header unless the client actually sent one.

**Supporting internals:**
`Handler` is the internal request helper that applies this environ normalization and routes each request through the custom response behavior above. It should be treated as part of the server stack rather than as an independent public API.

### Component: Application to HTTP and HTTPS serving

Both protocol variants expose the same compatibility behavior. The plain HTTP server installs the compatibility request/response handling for all fixture traffic, and the HTTPS server applies the same handling after TLS setup.

**Shared protocol outcomes:**
- HTTP and HTTPS responses both use the `HTTP/1.1` response version and include `Connection: Close`.
- HTTP and HTTPS requests both receive the same `CONTENT_TYPE` normalization, so `/headers` behavior is consistent across protocols.
- Streaming endpoints such as `/stream/20` return successful responses over both HTTP and HTTPS.
- Repeated HTTPS requests remain supported because each response closes its connection while the server continues accepting later connections.

`Server` and `SecureServer` are the public server classes documented in the lifecycle and protocol-variant sections; for this ability, their relevant contract is that they route traffic through the same compatibility layer. `SecureWSGIServer` is the supporting HTTPS server component that performs TLS setup before handing the request to that shared layer.

### Component: HTTPS setup-failure resilience

TLS handshake or request-setup failures on one HTTPS connection must not kill the running server or prevent later HTTPS requests from succeeding.

**Behavior contract:**
- A client request with invalid certificate/client TLS parameters may fail on the client side with `requests.exceptions.SSLError`, but the HTTPS server remains usable for subsequent requests.
- A client that connects to the HTTPS port but does not complete the TLS handshake is closed by the server; a raw socket read may return `b""` after the timeout path.
- On TLS handshake/setup failure, the server prints two lines to standard output:
  1. A line beginning exactly `pytest-httpbin server hit an exception serving request: ` followed by the exception string.
  2. A line exactly `attempting to ignore so the rest of the tests can run`.
- For a handshake timeout, the first printed line includes the exception text `The handshake operation timed out` before the newline.

These failure messages are compatibility-visible output. They should be printed to stdout as separate newline-terminated lines, while the server continues accepting future HTTPS connections.

## TLS serving and certificate bundle support

This ability is the HTTPS layer for `pytest-httpbin`: it runs the bundled `httpbin` WSGI app behind TLS using packaged server credentials, exposes the same server-object surface as the HTTP server, and provides a CA-bundle lookup module for clients that verify certificates.

### Component: Direct HTTPS server interface

#### Class: `pytest_httpbin.serve.SecureServer`

**Import Path**: primary tested/public form is `from pytest_httpbin import serve`, then access `serve.SecureServer`. The class is also importable as `from pytest_httpbin.serve import SecureServer`.

**Signature:**
```python
class SecureServer(Server):
    port_envvar = "HTTPBIN_HTTPS_PORT"

    def __init__(self, host="127.0.0.1", port=0, application=None, **kwargs): ...
```

**Parameters:**
- `host` (`str`, default `"127.0.0.1"`): bind address for the local server.
- `port` (`int`, default `0`): requested port; `0` asks the OS for an ephemeral port unless overridden by the environment.
- `application`: WSGI application to serve.
- `**kwargs`: additional server-construction options accepted by the shared base server path.

**Returns / state:** constructing `pytest_httpbin.serve.SecureServer` creates a server object with the inherited public surface `host`, `port`, `url`, `join(...)`, `__add__(...)`, `start()`, `stop()`, and context-manager methods. Its HTTPS-specific invariant is `protocol == "https"`, so the inherited `url` property is exactly `f"{protocol}://{host}:{port}"` and therefore uses an `https://` base URL.

**Notes (Logic & Behavior):**
- `SecureServer.port_envvar` is exactly `"HTTPBIN_HTTPS_PORT"`. If that environment variable exists during initialization, its integer value overrides the `port` argument before binding; invalid integer text propagates the normal `int(...)` conversion error.
- It is the server class used by the `httpbin_secure` fixture, which constructs it with the bundled `httpbin` app.
- Lifecycle and URL-helper behavior are inherited from the shared `Server` contract; this class only changes the protocol and TLS serving behavior.

### Component: Observable TLS serving behavior

The HTTPS server uses an internal TLS-capable WSGI server implementation to present the packaged server certificate and private key to clients. Keep the server certificate/key role distinct from the client trust bundle: the listener uses the packaged server credentials, while clients trust that listener via the CA bundle returned by `pytest_httpbin.certs.where()`.

For requests successfully accepted over TLS, the WSGI environment marks the request as secure by setting `HTTPS` to the exact string `"yes"`. This is the HTTPS signal visible to the served application.

If TLS handshake or request setup fails on the server side, the server catches that failure, writes two lines to standard output, and remains available for later requests. The printed format is:

```text
pytest-httpbin server hit an exception serving request: {exception}
attempting to ignore so the rest of the tests can run
```

For a client that connects but does not complete the TLS handshake, the first line includes the handshake timeout exception text (for example, containing `The handshake operation timed out`). This server-side tolerance does not make the failing client request succeed; clients may still receive their own SSL-related exception.

### Component: CA bundle discovery module

#### Module/function: `pytest_httpbin.certs.where`

**Import Path**: `from pytest_httpbin import certs` then call `certs.where()`; the real module `pytest_httpbin.certs` must also be importable and executable with `python -m pytest_httpbin.certs`.

**Signature:**
```python
def where(): ...
```

**Parameters:** none. The function accepts no configuration inputs.

**Returns:** `str`, the filesystem path to the packaged CA bundle file named `cacert.pem`, specifically the path formed relative to the module as `os.path.join(os.path.dirname(__file__), "certs", "cacert.pem")`.

**Raises:** no custom exceptions and no certificate validation is performed; it simply computes and returns the path.

**Module execution contract:** running

```bash
python -m pytest_httpbin.certs
```

writes exactly the result of `where()` followed by a newline to stdout, with no extra decoration. This shell-friendly output can be used to configure certificate-verifying clients, such as by assigning it to `REQUESTS_CA_BUNDLE`. The fixture that sets `REQUESTS_CA_BUNDLE` is documented separately; this ability owns the bundle lookup API itself.

## Certificate-aware test environment setup

This ability configures client-side certificate trust for the local HTTPS `httpbin` server during pytest runs. It exposes the packaged CA bundle path and a pytest fixture that sets `REQUESTS_CA_BUNDLE`, allowing clients such as `requests` to verify `httpbin_secure` without passing `verify=...` on every call.

### Component: CA bundle lookup for client trust

**Import Path**: `from pytest_httpbin import certs` then `certs.where()`

#### Function: `pytest_httpbin.certs.where`

**Signature:**
```python
def where() -> str: ...
```

**Parameters:**
- None.

**Returns:**
- `str`: filesystem path to the packaged CA bundle file `cacert.pem` under the installed `pytest_httpbin` package's `certs` data directory.

**Notes (Logic & Behavior):**
- The returned path is for **clients** to trust the package's local HTTPS server. It is not the server certificate/key pair used by the HTTPS server itself.
- The function has no side effects and performs only path discovery.
- The module is also executable as a module: running
  ```bash
  python -m pytest_httpbin.certs
  ```
  writes exactly the same string returned by `where()` to standard output using normal `print()` behavior, including the trailing newline, and performs no additional command-line processing.
- The module-level documentation permits downstream packagers to redefine `where()` to point at a separately packaged CA bundle, but the default package behavior is to return the bundled `cacert.pem` path.

### Component: Pytest fixture for per-test environment setup

**Primary consumption mode**: request the pytest fixture named `httpbin_ca_bundle` in a test or configure it as an autouse fixture in user test configuration.

**Import Path**: `from pytest_httpbin.plugin import httpbin_ca_bundle`

#### Fixture: `pytest_httpbin.plugin.httpbin_ca_bundle`

**Signature:**
```python
@pytest.fixture(scope="function")
def httpbin_ca_bundle(monkeypatch): ...
```

**Parameters:**
- `monkeypatch`: pytest's built-in fixture for temporary environment changes.

**Returns:**
- No explicit return value; the fixture's contract is its environment side effect.

**Behavior:**
- Function-scoped fixture: the scope is exactly `"function"`.
- Sets the environment variable named exactly `REQUESTS_CA_BUNDLE` to the value returned by `pytest_httpbin.certs.where()`.
- Uses pytest's `monkeypatch` environment handling, so the previous value of `REQUESTS_CA_BUNDLE` is restored after the current test finishes; if the variable was absent before the test, it is removed afterward.
- The fixture is exposed through the package's pytest plugin registration: the `pytest11` entry point named `httpbin` points to `pytest_httpbin.plugin`. After the package is installed as a pytest plugin, tests can request `httpbin_ca_bundle` by fixture name without importing `pytest_httpbin.plugin` directly.

### Component: Interaction with HTTPS serving

`httpbin_ca_bundle` is the environment-level convenience layer for the HTTPS server exposed by `httpbin_secure`. The HTTPS server presents its packaged self-signed server certificate/key; clients that verify certificates need the corresponding CA bundle. `certs.where()` supplies that CA bundle path, and `httpbin_ca_bundle` publishes it through `REQUESTS_CA_BUNDLE` for libraries that honor that environment variable.

### Component: Typical usage pattern

Use the fixture when tests should trust the local HTTPS server automatically for the duration of each test:

```python
def test_https_client(httpbin_secure, httpbin_ca_bundle):
    response = requests.get(httpbin_secure.url + "/get")
    assert response.status_code == 200
```

For a whole test suite, users may make `httpbin_ca_bundle` autouse in their own pytest configuration so every test gets the same temporary `REQUESTS_CA_BUNDLE` setup. Outside pytest fixture injection, use `pytest_httpbin.certs.where()` or `python -m pytest_httpbin.certs` to obtain the same path for shell environment setup or manual client configuration.

## Class-based test integration

This ability lets class-oriented pytest or `unittest`-style suites opt into the same local `httpbin` and `httpbin_secure` server fixtures without adding fixture parameters to each test method. It is a thin class-attribute bridge over the normal plugin fixtures: pytest discovers the fixture names through the package's pytest plugin entry point, and package-root decorators apply those fixture names declaratively to classes.

### Component: Plugin fixture names for class attribute injection

These fixtures are pytest plugin fixtures, not package-root exports. They must be discoverable by pytest under the exact names `class_based_httpbin` and `class_based_httpbin_secure`; the package's pytest plugin registration exposes `pytest_httpbin.plugin` through the `pytest11` entry point named `httpbin`. The exported decorators depend on these exact fixture-name strings.

#### Fixture: `class_based_httpbin`

**Plugin Fixture Name:** `class_based_httpbin`
**Source Module:** `pytest_httpbin.plugin`

**Signature:**
```python
@pytest.fixture(scope="class")
def class_based_httpbin(request, httpbin) -> None: ...
```

**Parameters:**
- `request`: pytest fixture request object for a class-collected test; the fixture uses `request.cls` as the target class object.
- `httpbin`: the existing session-scoped HTTP server fixture.

**Returns:**
- No explicit return value and no yielded value. This fixture is side-effect-only.

**Behavior:**
- Writes the exact class attribute `request.cls.httpbin = httpbin`.
- The attribute is placed on the collected class object, not on a per-test instance or a proxy object.
- It is intended for class-based tests where `request.cls` is available.
- The assigned value is the same server object that the normal `httpbin` fixture provides; the server object's API is defined by the server metadata and fixture abilities.

#### Fixture: `class_based_httpbin_secure`

**Plugin Fixture Name:** `class_based_httpbin_secure`
**Source Module:** `pytest_httpbin.plugin`

**Signature:**
```python
@pytest.fixture(scope="class")
def class_based_httpbin_secure(request, httpbin_secure) -> None: ...
```

**Parameters:**
- `request`: pytest fixture request object for a class-collected test; the fixture uses `request.cls` as the target class object.
- `httpbin_secure`: the existing session-scoped HTTPS server fixture.

**Returns:**
- No explicit return value and no yielded value. This fixture is side-effect-only.

**Behavior:**
- Writes the exact class attribute `request.cls.httpbin_secure = httpbin_secure`.
- The attribute is placed on the collected class object.
- The assigned value is the same server object that the normal `httpbin_secure` fixture provides.

### Component: Package-root class decorators

The primary public import form for class-based users is the package root.

**Import Path:** `import pytest_httpbin`

#### Decorator marker: `pytest_httpbin.use_class_based_httpbin`

**Contract:**
```python
pytest_httpbin.use_class_based_httpbin
```

Exports a pytest mark/decorator object equivalent to:
```python
pytest.mark.usefixtures("class_based_httpbin")
```

Applying this decorator to a test class causes pytest to activate the `class_based_httpbin` fixture for that class, making `self.httpbin` available to test methods through the class attribute described above.

#### Decorator marker: `pytest_httpbin.use_class_based_httpbin_secure`

**Contract:**
```python
pytest_httpbin.use_class_based_httpbin_secure
```

Exports a pytest mark/decorator object equivalent to:
```python
pytest.mark.usefixtures("class_based_httpbin_secure")
```

Applying this decorator to a test class causes pytest to activate the `class_based_httpbin_secure` fixture for that class, making `self.httpbin_secure` available to test methods.

**Notes (Logic & Behavior):**
- The package root exports these two decorator marker names for this ability; the fixture functions themselves are provided through pytest plugin discovery rather than imported from `pytest_httpbin`.
- The decorator target strings must remain exactly `"class_based_httpbin"` and `"class_based_httpbin_secure"`.
- The two decorators can be stacked on the same class; both `self.httpbin` and `self.httpbin_secure` then become available.
- There is no separate unittest adapter class or custom base class. Integration is entirely the combination of pytest `usefixtures` markers and class-scoped fixture side effects.

### Component: Minimal usage contract

A class-based suite imports `pytest_httpbin`, decorates the class with one or both package-root decorators, and uses the injected attributes from instance methods:

```python
import pytest_httpbin

@pytest_httpbin.use_class_based_httpbin
@pytest_httpbin.use_class_based_httpbin_secure
class TestSomething:
    def test_http(self):
        assert self.httpbin.url

    def test_https(self):
        assert self.httpbin_secure.url
```

The class attributes refer to the existing HTTP and HTTPS fixture server objects. This section only defines how those objects are attached to classes; connection metadata, URL helpers, TLS behavior, and fixed-port behavior belong to the corresponding server and fixture abilities.

## Fixed-port server configuration

`pytest-httpbin` supports deterministic bind ports for its local HTTP and HTTPS servers through environment variables. This configuration is resolved by the server classes at construction time, so both direct server users and the standard pytest fixtures can opt out of random ephemeral ports when predictable addresses are required.

### Component: Fixed-port contract on server classes

**Import Paths:**
- Canonical class imports: `from pytest_httpbin.serve import Server, SecureServer`
- Verified module import form: `from pytest_httpbin import serve`, then access `serve.Server` and `serve.SecureServer`

#### Class: `pytest_httpbin.serve.Server`

**Signature:**
```python
class Server:
    port_envvar = "HTTPBIN_HTTP_PORT"

    def __init__(self, host="127.0.0.1", port=0, application=None, **kwargs): ...
```

**Role:**
Creates the plain-HTTP WSGI server and applies the fixed-port rule for HTTP endpoints.

**Parameters:**
- `host` (`str`, default `"127.0.0.1"`): bind address.
- `port` (`int`, default `0`): requested port when no environment override is present. `0` means the OS chooses an available ephemeral port.
- `application`: WSGI application to serve.
- `**kwargs`: additional options forwarded to the underlying WSGI server factory.

**Fixed-port behavior:**
- The exact environment variable name for this class is `HTTPBIN_HTTP_PORT`, exposed as `Server.port_envvar`.
- Port precedence is: environment variable value > constructor `port` argument > default `0`.
- When `HTTPBIN_HTTP_PORT` is present, its value is converted with normal integer conversion and used as the bind port before the server binds.
- If `HTTPBIN_HTTP_PORT` is present but is not a valid integer string, construction raises `ValueError`; the error is not replaced with a custom exception or silently ignored.
- Binding happens during `__init__`, not during `start()` or context-manager entry. Immediately after construction, `server.host` and `server.port` reflect the actual bound address, and `server.port` equals the configured fixed port when the override succeeds.
- The base `url` property is available after construction and uses the bound values in the form `http://{server.host}:{server.port}`.

#### Class: `pytest_httpbin.serve.SecureServer`

**Signature:**
```python
class SecureServer(Server):
    port_envvar = "HTTPBIN_HTTPS_PORT"

    def __init__(self, host="127.0.0.1", port=0, application=None, **kwargs): ...
```

**Role:**
Creates the HTTPS variant of the local server while using the same fixed-port precedence and construction-time binding contract as `Server`.

**Fixed-port behavior:**
- The exact environment variable name for this class is `HTTPBIN_HTTPS_PORT`, exposed as `SecureServer.port_envvar`.
- Port precedence is the same as for `Server`: environment variable value > constructor `port` argument > default `0`.
- A non-integer `HTTPBIN_HTTPS_PORT` value raises `ValueError` during `SecureServer` construction.
- Binding occurs during construction, so `server.port` and `server.url` are populated before `start()` or `with server:` is used.
- The secure server reports the `https` protocol, so its base URL has the form `https://{server.host}:{server.port}` once constructed.

### Component: Fixture-managed fixed ports

**Import Path:** `from pytest_httpbin.plugin import httpbin, httpbin_secure`

#### Fixture: `pytest_httpbin.plugin.httpbin`

**Signature:**
```python
@pytest.fixture(scope="session")
def httpbin(request): ...
```

Creates a `serve.Server(application=httpbin_app)` instance and yields it from a context manager. Because the fixture does not pass an explicit `port`, its bind port is controlled by `HTTPBIN_HTTP_PORT` when that variable is set; otherwise it uses the server class default of `0` for an ephemeral port.

#### Fixture: `pytest_httpbin.plugin.httpbin_secure`

**Signature:**
```python
@pytest.fixture(scope="session")
def httpbin_secure(request): ...
```

Creates a `serve.SecureServer(application=httpbin_app)` instance and therefore honors `HTTPBIN_HTTPS_PORT` under the same rules.

**Timing rule:**
Both fixtures are session-scoped and create their server instance only once per pytest session. For fixture-managed deterministic ports, set `HTTPBIN_HTTP_PORT` and/or `HTTPBIN_HTTPS_PORT` before the corresponding fixture is first instantiated; changing the environment afterward does not move an already-created server.

### Component: Usage contract

Typical fixed-port usage is:

```bash
HTTPBIN_HTTP_PORT=8080 HTTPBIN_HTTPS_PORT=8443 pytest
```

With this environment, the standard `httpbin` fixture binds the HTTP server to port `8080`, and `httpbin_secure` binds the HTTPS server to port `8443`. The chosen port is observable through the public `server.port` attribute and is reflected in `server.url`.

Implement the Python repository from scratch in `/workspace/mangum` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`Mangum` is a Python library that turns an ASGI application into an AWS Lambda handler. Its primary role is to let frameworks such as FastAPI, Starlette, Quart, or Django run behind AWS HTTP-facing integrations without changing the application itself. In practice, users interact with the repository through a single public entry point, `Mangum`, which wraps an ASGI app and exposes a callable Lambda handler.

At runtime, the adapter inspects each incoming Lambda event, selects the matching integration handler, translates the AWS request into an ASGI HTTP scope, runs the application, and then converts the ASGI response back into the payload shape expected by AWS. The library also optionally manages ASGI lifespan startup and shutdown events, so application initialization and cleanup can participate in the Lambda invocation flow.

Major parts of the system include:
- **Adapter entry point**: the `Mangum` class, which holds configuration such as lifespan mode, API Gateway base-path stripping, text MIME handling, and optional custom event handlers.
- **AWS event handlers**: built-in adapters for API Gateway REST and HTTP APIs, Application Load Balancer, and Lambda@Edge, each responsible for request/response translation.
- **ASGI execution protocols**: an HTTP cycle that feeds request messages to the app and collects response messages, plus a lifespan cycle for startup and shutdown coordination.
- **Typed integration surface**: protocol and type definitions for ASGI callables, Lambda context objects, handler contracts, and response structures.

Mangum is therefore best understood as an adapter layer between the ASGI ecosystem and AWS Lambda’s event-driven invocation model.

## ASGI-to-Lambda adapter

`mangum.adapter.Mangum` is the adapter entry point that turns an ASGI application into a callable AWS Lambda handler. It validates adapter options once at construction, selects a Lambda event handler for each invocation, optionally manages ASGI lifespan, runs one HTTP request cycle, and returns the AWS integration response produced by the selected handler.

### Component: Public adapter entry point

**Import Path**: primary public form is `from mangum import Mangum`; the same class is also available as `from mangum.adapter import Mangum`. The package root must re-export `Mangum`, so `mangum.Mangum` and `mangum.adapter.Mangum` refer to the same class.

#### Class: `mangum.adapter.Mangum`

**Signature:**
```python
class Mangum:
    def __init__(
        self,
        app: ASGI,
        lifespan: LifespanMode = "auto",
        api_gateway_base_path: str = "/",
        custom_handlers: Optional[List[Type[LambdaHandler]]] = None,
        text_mime_types: Optional[List[str]] = None,
    ) -> None: ...

    def infer(self, event: LambdaEvent, context: LambdaContext) -> LambdaHandler: ...

    def __call__(self, event: LambdaEvent, context: LambdaContext) -> dict: ...
```

**Constructor parameters:**
- `app`: an ASGI 3 callable accepting `(scope, receive, send)`.
- `lifespan`: one of exactly `"auto"`, `"on"`, or `"off"`; default is `"auto"`.
- `api_gateway_base_path`: base-path stripping configuration passed to API Gateway-style handlers. Falsy values are normalized to `"/"`.
- `custom_handlers`: optional list of handler classes to try before built-in handlers. Falsy values are normalized to an empty list on the instance.
- `text_mime_types`: optional MIME substrings/prefixes treated as textual for response encoding. A truthy supplied list is stored in adapter config as supplied; if omitted or otherwise falsy, the adapter stores a fresh copy of the default list.

**Raises:**
- `mangum.exceptions.ConfigurationError` when `lifespan` is not one of `"auto"`, `"on"`, or `"off"`, with the exact message:
  ```text
  Invalid argument supplied for `lifespan`. Choices are: auto|on|off
  ```

**Constructed state and config contract:**
- `self.app` is the ASGI app.
- `self.lifespan` is the validated lifespan mode.
- `self.custom_handlers` is either the truthy list supplied by the caller or `[]`.
- `self.config` is a dict-compatible `LambdaConfig` with exactly these adapter-level keys consumed by handlers:
  - `"api_gateway_base_path": str`
  - `"text_mime_types": List[str]`

Default `text_mime_types` values are:
- `"text/"`
- `"application/json"`
- `"application/javascript"`
- `"application/xml"`
- `"application/vnd.api+json"`
- `"application/vnd.oai.openapi"`

### Component: Event-handler inference

`Mangum.infer(event, context)` chooses the concrete handler object for a single Lambda invocation. It checks `self.custom_handlers` first, then the built-in handler order `ALB`, `HTTPGateway`, `APIGateway`, and `LambdaAtEdge`. For each candidate class, the adapter calls `handler_cls.infer(event, context, self.config)`; the first candidate returning `True` is instantiated as `handler_cls(event, context, self.config)` and returned.

A custom handler class used with `custom_handlers` must be compatible with this adapter boundary: it must provide `infer(event, context, config) -> bool`, be constructible with `(event, context, config)`, expose `body: bytes` and `scope: dict` properties, and be callable with one normalized response object to produce the final Lambda response dict.

If no handler can be inferred, `infer` raises `RuntimeError` with the exact message:
```text
The adapter was unable to infer a handler to use for the event. This is likely related to how the Lambda function was invoked. (Are you testing locally? Make sure the request payload is valid for a supported handler.)
```

### Component: Lambda invocation lifecycle

Calling a `Mangum` instance makes it usable directly as an AWS Lambda handler:

```python
def __call__(self, event: LambdaEvent, context: LambdaContext) -> dict: ...
```

For each invocation, the adapter:
1. Resolves the event handler with `self.infer(event, context)`.
2. If `self.lifespan` is `"auto"` or `"on"`, enters an ASGI lifespan context before serving the HTTP request.
3. Runs one HTTP ASGI cycle using the selected handler’s `scope` and `body`.
4. Passes the normalized HTTP response object into the selected handler’s response converter and returns that converter’s dict.

The normalized response object passed from the HTTP cycle to the selected handler has this minimal schema:
```python
{
    "status": int,
    "headers": List[List[bytes]],
    "body": bytes,
}
```

`Mangum.__call__` does not impose an AWS response shape itself; API Gateway, ALB, Lambda@Edge, or a custom handler performs the final conversion. HTTP application errors are handled by the HTTP cycle’s response contract, while handler inference and lifespan protocol errors surface according to the adapter rules above and below.

### Component: Lifespan behavior at the adapter boundary

The `lifespan` constructor option controls whether the adapter wraps the HTTP request in ASGI lifespan startup/shutdown handling:

- `"off"`: no lifespan context is entered; only the HTTP request cycle runs.
- `"auto"`: lifespan startup/shutdown are attempted. Applications that appear not to implement lifespan, or that raise an arbitrary exception while running the lifespan scope, are tolerated at the adapter boundary: the exception is logged by the lifespan layer and the HTTP request still runs.
- `"on"`: lifespan startup/shutdown are also attempted. Explicit lifespan failure messages and invalid lifespan protocol messages surface from `Mangum.__call__` as `mangum.exceptions.LifespanFailure`.

For both `"auto"` and `"on"`, supported applications receive startup before the HTTP request and shutdown after the request. Once the lifespan context has been entered, shutdown is part of context exit and is attempted after request handling leaves that context. If the app sends `lifespan.startup.failed`, sends `lifespan.shutdown.failed`, or sends a non-lifespan message after consuming a lifespan event, the adapter boundary raises `mangum.exceptions.LifespanFailure` rather than returning a normal Lambda response.

## Event handler inference and extensibility

Mangum selects an AWS event handler per Lambda invocation by checking the incoming event shape against custom handler classes first and then against the built-in AWS integrations. The selected handler supplies the ASGI HTTP scope/body for request execution and converts the normalized ASGI response into the final Lambda return payload.

### Component: Public adapter dispatch

**Import Path**: `from mangum import Mangum` (canonical public import) or `from mangum.adapter import Mangum`

#### Class: `mangum.adapter.Mangum`

**Relevant signature:**
```python
class Mangum:
    def __init__(
        self,
        app: ASGI,
        lifespan: LifespanMode = "auto",
        api_gateway_base_path: str = "/",
        custom_handlers: Optional[List[Type[LambdaHandler]]] = None,
        text_mime_types: Optional[List[str]] = None,
    ) -> None: ...

    def infer(self, event: LambdaEvent, context: LambdaContext) -> LambdaHandler: ...
```

**Parameters affecting inference:**
- `custom_handlers`: optional list of handler classes. At construction, omitted or otherwise falsy values are stored as an empty list on `self.custom_handlers`.
- `api_gateway_base_path`: stored in `self.config["api_gateway_base_path"]`, with falsy values normalized to `"/"`.
- `text_mime_types`: stored in `self.config["text_mime_types"]`; omitted values use a copied default text MIME list.

**Dispatch behavior:**
- `infer(event, context)` calls each candidate classmethod as `handler_cls.infer(event, context, self.config)`.
- The first candidate returning `True` is instantiated as `handler_cls(event, context, self.config)` and returned.
- Candidate order is custom-first, followed by the built-in handlers in this order: `ALB`, `HTTPGateway`, `APIGateway`, `LambdaAtEdge`.
- First match wins. In particular, `HTTPGateway` is checked before `APIGateway`, so versioned API Gateway events are handled by `HTTPGateway` even if other fields resemble a REST API event.
- Built-in inference currently depends only on event shape; the `config` argument is still passed so custom handlers can make configuration-aware decisions.

**Raises:**
- `RuntimeError` when no custom or built-in handler recognizes the event. The exact message is:
```text
The adapter was unable to infer a handler to use for the event. This is likely related to how the Lambda function was invoked. (Are you testing locally? Make sure the request payload is valid for a supported handler.)
```

**Invocation connection:**
After inference, `Mangum.__call__` reads `handler.scope` and `handler.body` to run the ASGI HTTP cycle, then passes the resulting normalized response object to the selected handler’s response-conversion method and returns that dictionary.

### Component: Built-in event matching rules

The built-in handler classes participate in the dispatch chain with these shape predicates:

- `ALB`: matches Application Load Balancer events when the event has a top-level `requestContext` and `event["requestContext"]` contains `"elb"`.
- `HTTPGateway`: matches versioned API Gateway / Function URL style events when the event has top-level `"version"` and `"requestContext"` keys.
- `APIGateway`: matches REST API Gateway proxy events when the event has top-level `"resource"` and `"requestContext"` keys.
- `LambdaAtEdge`: matches CloudFront Lambda@Edge events when the event has a non-empty `Records` list and the first record contains `"cf"`.

These rules are evaluated only after all configured custom handlers have declined the event.

### Component: Extension handler contract

**Import Path**: `from mangum.types import LambdaHandler, LambdaConfig`

#### Protocol: `mangum.types.LambdaHandler`

**Typing signature:**
```python
class LambdaHandler(Protocol):
    def __init__(self, *args: Any) -> None: ...

    @classmethod
    def infer(
        cls, event: LambdaEvent, context: LambdaContext, config: LambdaConfig
    ) -> bool: ...

    @property
    def body(self) -> bytes: ...

    @property
    def scope(self) -> Scope: ...

    def __call__(self, response: Response) -> dict: ...
```

**Runtime requirements for a handler selected by `Mangum`:**
- It must be constructible with `(event, context, config)` after its `infer(...)` classmethod returns `True`.
- `body` must return the request payload as `bytes` for the ASGI HTTP cycle.
- `scope` must return an ASGI HTTP scope; handler scopes conventionally include the original Lambda inputs as `"aws.event"` and `"aws.context"`.
- For full adapter invocation through `Mangum.__call__`, the selected handler must be callable with the normalized response object produced by the HTTP cycle, whose shape is `{"status": int, "headers": Headers, "body": bytes}`.

**Signature caveat:**
`LambdaHandler` is the repository’s typed protocol and the built-in handlers follow the single-argument response-conversion call shape. A separately constructed custom handler may define additional convenience call forms, but participation in `Mangum.__call__` requires compatibility with the adapter’s actual call: `handler(http_response)`.

#### Typed config: `mangum.types.LambdaConfig`

`LambdaConfig` is a `TypedDict` exposed to handler inference and construction with these keys:
- `api_gateway_base_path: str`
- `text_mime_types: List[str]`

Custom handlers can inspect this config during `infer(...)`, while building `scope`, or while shaping the final response.

## HTTP ASGI execution cycle

Mangum executes each translated Lambda HTTP request by running the ASGI application once with an HTTP scope, feeding the request body through ASGI `receive`, collecting ASGI response messages through `send`, and returning a normalized `Response` object for the selected AWS handler to serialize.

### Component: HTTP protocol driver

**Import Path**: `from mangum.protocols.http import HTTPCycle`
**Additional public export**: `from mangum.protocols import HTTPCycle`

#### Class: `mangum.protocols.http.HTTPCycle`

**Signature:**
```python
class HTTPCycle:
    def __init__(self, scope: Scope, body: bytes) -> None: ...
    def __call__(self, app: ASGI) -> Response: ...
    async def run(self, app: ASGI) -> None: ...
    async def receive(self) -> Message: ...
    async def send(self, message: Message) -> None: ...
```

**Role:**
`mangum.protocols.http.HTTPCycle` is the ASGI HTTP connection driver used by `Mangum.__call__` after an AWS event handler has produced `handler.scope` and `handler.body`. Calling the cycle executes the ASGI app synchronously against the current event loop until the request cycle finishes, then returns the normalized response consumed by API Gateway, ALB, or Lambda@Edge response serializers.

**Constructor parameters:**
- `scope`: ASGI HTTP scope, including at least `type`, `method`, and `path` for execution/logging.
- `body`: raw request body bytes to expose to the application.

**Return schema from `__call__`:**
```python
{
    "status": int,
    "headers": List[List[bytes]],
    "body": bytes,
}
```
`headers` is the ASGI response header byte-pair list from `http.response.start`, or the fallback plain-text 500 header list. The returned object is assembled from the completed cycle state, so malformed app behavior must still leave a valid response unless the app already produced one.

### Component: inbound ASGI messages

#### Method: `mangum.protocols.http.HTTPCycle.receive`

**Signature:**
```python
async def receive(self) -> Message: ...
```

**Behavior:**
- The first inbound message available to the application is exactly:
  ```python
  {"type": "http.request", "body": body, "more_body": False}
  ```
  where `body` is the constructor argument.
- `receive()` returns the next queued ASGI message without additional protocol transformation.
- A disconnect message, `{"type": "http.disconnect"}`, is queued only after `mangum.protocols.http.HTTPCycle.send` receives the final `http.response.body` message with falsey or omitted `more_body`. If the response body is never finalized through `send()`, `receive()` does not autonomously produce a disconnect.

### Component: outbound ASGI response messages

#### Method: `mangum.protocols.http.HTTPCycle.send`

**Signature:**
```python
async def send(self, message: Message) -> None: ...
```

**Accepted message flow:**
1. Before a response has started, the only accepted outbound message type is `"http.response.start"`.
   - Required field: `status`.
   - Optional field: `headers`; defaults to `[]` when omitted.
   - This starts the response and stores the status/header values for the eventual `Response`.
2. After response start, the only accepted outbound message type is `"http.response.body"`.
   - Optional field: `body`; defaults to `b""` when omitted.
   - Optional field: `more_body`; defaults to `False` when omitted.
   - Body chunks are buffered into one final byte string.
   - When `more_body` is falsey, the response is complete, the final `body` bytes are stored, `{"type": "http.disconnect"}` is queued, and completion is logged.

Any other outbound message for the current state is invalid, including a body before `http.response.start`, a second `http.response.start`, or additional response messages after completion.

**Raises:**
- `mangum.exceptions.UnexpectedMessage` with the exact message:
  ```text
  Unexpected {message_type}
  ```
  where `{message_type}` is `message["type"]`.

### Component: application error fallback and logging

#### Method: `HTTPCycle.run`

**Signature:**
```python
async def run(self, app: ASGI) -> None: ...
```

`run()` awaits the ASGI application as `app(scope, receive, send)`. It catches `BaseException` raised during application execution, logs the failure, converts the cycle to a response when possible, and returns `None` instead of re-raising through the normal adapter path.

**Fallback response contract:**
- If the failure happens before any response has started, the cycle synthesizes a complete response equivalent to:
  - status `500`
  - headers `[[b"content-type", b"text/plain; charset=utf-8"]]`
  - body `b"Internal Server Error"`
- If the failure happens after `http.response.start` but before the response is complete, any pending status, headers, or partial body are replaced with the same plain-text 500 response fields.
- If the response is already complete, the completed response is preserved.
- If the application catches its own exception and emits a valid ASGI response, that application-generated response is preserved.

This fallback applies to both ordinary application exceptions and protocol errors raised by `mangum.protocols.http.HTTPCycle.send`, so the adapter still receives a normal `Response` object and downstream AWS handlers serialize it as a 500 payload.

**Observable logging:**
- The logger name is `mangum.http`.
- On final response-body completion, an info log records:
  ```text
  {method} {path} {status}
  ```
  using `scope["method"]`, `scope["path"]`, and the stored response status; for example, `GET /test/hello 200`.
- Application execution failures are logged as exceptions with the message:
  ```text
  An error occurred running the application.
  ```

`HTTPCycleState` is a supporting state concept for this driver; the public behavior to preserve is the accepted ASGI message ordering, fallback response contract, and logging described above.

## Lifespan startup and shutdown management

Mangum can run an ASGI lifespan connection around each Lambda-backed HTTP request so application startup hooks execute before request handling and shutdown hooks execute afterward. The behavior is controlled by the adapter `lifespan` mode (`"auto"`, `"on"`, or `"off"`) and by the public lifespan protocol driver `mangum.protocols.lifespan.LifespanCycle`.

### Component: Adapter-level lifespan modes

**Import Path**: `from mangum.adapter import Mangum`

Relevant constructor contract:
```python
class Mangum:
    def __init__(
        self,
        app: ASGI,
        lifespan: LifespanMode = "auto",
        api_gateway_base_path: str = "/",
        custom_handlers: Optional[List[Type[LambdaHandler]]] = None,
        text_mime_types: Optional[List[str]] = None,
    ) -> None: ...
```

- `lifespan` defaults to `"auto"` and must be exactly one of `"auto"`, `"on"`, or `"off"`.
- Any other value raises `mangum.exceptions.ConfigurationError` with the exact message: `Invalid argument supplied for `lifespan`. Choices are: auto|on|off`.
- For `"auto"` and `"on"`, each invocation enters a lifespan cycle before the HTTP cycle runs. Shutdown is run when leaving that lifespan context, after the HTTP response has been produced internally; if shutdown fails, the overall invocation raises instead of returning that response.
- For `"off"`, no lifespan scope is created and only the HTTP ASGI cycle is run.
- The invocation order is: infer the AWS event handler, run lifespan startup when enabled, run the HTTP cycle, run lifespan shutdown when enabled, then return the selected handler’s AWS-shaped response unless startup or shutdown raises `LifespanFailure`.

Mode-specific behavior is intentionally narrow: `"auto"` treats early lifespan non-support as non-fatal; `"on"` changes the direct `send()` behavior for a message sent before the app has first called `receive()`, but arbitrary exceptions raised by the lifespan app are still logged and do not by themselves abort the HTTP request. Framework startup/shutdown hooks such as Starlette `startup`/`shutdown` and Quart `before_serving`/`after_serving` run around each invocation when lifespan is enabled and supported.

### Component: Lifespan protocol driver

**Import Path**: `from mangum.protocols.lifespan import LifespanCycle`

#### Class: `mangum.protocols.lifespan.LifespanCycle`

```python
class LifespanCycle:
    def __init__(self, app: ASGI, lifespan: LifespanMode) -> None: ...
    def __enter__(self) -> None: ...
    def __exit__(self, exc_type, exc_value, traceback) -> None: ...
    async def run(self) -> None: ...
    async def startup(self) -> None: ...
    async def shutdown(self) -> None: ...
    async def receive(self) -> Message: ...
    async def send(self, message: Message) -> None: ...
```

`mangum.protocols.lifespan.LifespanCycle` manages one ASGI `lifespan` connection. It calls the application with the exact scope:
```python
{"type": "lifespan", "asgi": {"spec_version": "2.0", "version": "3.0"}}
```

On construction it exposes operational attributes used by the cycle: `state`, `exception`, `app_queue`, `startup_event`, `shutdown_event`, and a logger named `mangum.lifespan`. The state machine uses these values: `CONNECTING`, `STARTUP`, `SHUTDOWN`, `FAILED`, and `UNSUPPORTED`.

**Context manager contract:**
- `__enter__()` schedules `run()`, blocks until `startup()` finishes, and returns `None`.
- `__exit__(exc_type, exc_value, traceback)` always runs `shutdown()`, returns `None`, and does not suppress exceptions.

### Component: Message flow and state transitions

#### Method: `mangum.protocols.lifespan.LifespanCycle.receive`

```python
async def receive(self) -> Message: ...
```

`mangum.protocols.lifespan.LifespanCycle.receive` is the ASGI receive callable for the lifespan connection. It does not enqueue messages itself; `startup()` enqueues `{"type": "lifespan.startup"}` and `shutdown()` enqueues `{"type": "lifespan.shutdown"}`.

Behavior:
- If `state` is `CONNECTING`, it changes to `STARTUP` before returning the next queued message.
- If `state` is `STARTUP`, it changes to `SHUTDOWN` before returning the next queued message.
- In all cases it returns the next item from `app_queue`.

#### Method: `mangum.protocols.lifespan.LifespanCycle.send`

```python
async def send(self, message: Message) -> None: ...
```

`mangum.protocols.lifespan.LifespanCycle.send` is the ASGI send callable for lifespan results. Accepted message types are:
- `"lifespan.startup.complete"`
- `"lifespan.shutdown.complete"`
- `"lifespan.startup.failed"`
- `"lifespan.shutdown.failed"`

Behavior and errors:
- If any message is sent while `state` is still `CONNECTING` (before the app first receives startup):
  - with `lifespan == "on"`, raise `mangum.exceptions.LifespanFailure` with `Lifespan connection failed during startup and lifespan is 'on'.`;
  - otherwise set state to `UNSUPPORTED` and raise `mangum.exceptions.LifespanUnsupported` with `Lifespan protocol appears unsupported.`.
- Any message type outside the accepted lifespan set changes state to `FAILED` and raises `mangum.exceptions.UnexpectedMessage` with `Unexpected '{message_type}' event received.`.
- In `STARTUP`, `"lifespan.startup.complete"` sets `startup_event`; `"lifespan.startup.failed"` sets state to `FAILED`, sets `startup_event`, and raises `LifespanFailure` with `Lifespan startup failure. {message}` where `{message}` is `message.get("message", "")`.
- In `SHUTDOWN`, `"lifespan.shutdown.complete"` sets `shutdown_event`; `"lifespan.shutdown.failed"` sets state to `FAILED`, sets `shutdown_event`, and raises `LifespanFailure` with `Lifespan shutdown failure. {message}` where `{message}` is `message.get("message", "")`. If the field is absent, the formatted string retains the trailing space after the period.

### Component: Startup, shutdown, and failure propagation

`startup()` logs `Waiting for application startup.`, enqueues `{"type": "lifespan.startup"}`, waits for `startup_event`, and raises `mangum.exceptions.LifespanFailure(self.exception)` if state is `FAILED`. If state is not failed, it logs `Application startup complete.` when `exception` is falsy, otherwise `Application startup failed.`.

`shutdown()` logs `Waiting for application shutdown.`, enqueues `{"type": "lifespan.shutdown"}`, waits for `shutdown_event`, and raises `mangum.exceptions.LifespanFailure(self.exception)` if state is `FAILED`.

`run()` is responsible for converting lower-level lifespan outcomes into the state observed by `startup()` and `shutdown()`:
- `LifespanUnsupported` is caught and logged as `ASGI 'lifespan' protocol appears unsupported.`.
- `LifespanFailure` and `UnexpectedMessage` are caught and stored on `self.exception`; they do not escape directly from `run()`.
- Any other `BaseException` from the lifespan app is logged on `mangum.lifespan` with the exact error message `Exception in 'lifespan' protocol.` and is not converted into a failed invocation by itself.
- Both `startup_event` and `shutdown_event` are set when `run()` finishes, so callers waiting in startup or shutdown are released.

Consequently, invalid lifespan messages and explicit `lifespan.*.failed` events surface to `Mangum.__call__` as `mangum.exceptions.LifespanFailure`, while applications that simply do not implement lifespan can still serve the HTTP request in the supported non-fatal paths.

## API Gateway request translation

Mangum translates API Gateway REST API and HTTP API Lambda events into ASGI `http` scopes. The request-side contract for these handlers covers event matching, body decoding, header/query/path normalization, client/server metadata, and preservation of the original AWS event and context under ASGI scope extension keys.

### Component: Shared API Gateway request contracts

Both direct handlers are constructed as `(event, context, config)` and expose `body` and `scope` properties. For request translation, the only required config key is `config["api_gateway_base_path"]`; response serialization for the same classes uses `text_mime_types`, but direct request-scope usage must not require that key.

`mangum.handlers.api_gateway.APIGateway.body` and `mangum.handlers.api_gateway.HTTPGateway.body` return `bytes` by reading `event.get("body", b"")` and `event.get("isBase64Encoded", False)`. Missing or `None` bodies become `b""`; base64-marked bodies are decoded; other string bodies are encoded to bytes.

All returned scopes include these common fields:
- `type: "http"`, `http_version: "1.1"`, `raw_path: None`, `root_path: ""`
- `headers`: a list of `[name_bytes, value_bytes]` pairs, never a dict
- `path`: API Gateway path after base-path stripping and URL decoding; a falsy incoming path becomes `"/"`
- `scheme`: normalized header `x-forwarded-proto`, defaulting to `"https"`
- `server`: derived only from normalized request headers: `host` plus `x-forwarded-port`, or `("mangum", 80)` when unavailable
- `client`: `(source_ip, 0)`
- `asgi: {"version": "3.0", "spec_version": "2.0"}`
- `aws.event` and `aws.context`: the original objects passed to the handler

### Component: REST API event adapter

**Import Path**: `from mangum.handlers.api_gateway import APIGateway`

#### Class: `mangum.handlers.api_gateway.APIGateway`

```python
class APIGateway:
    @classmethod
    def infer(cls, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> bool: ...
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def body(self) -> bytes: ...
    @property
    def scope(self) -> Scope: ...
```

`APIGateway.infer(...)` returns `True` exactly when both `"resource" in event` and `"requestContext" in event`; otherwise it returns `False`.

`mangum.handlers.api_gateway.APIGateway.scope` builds a REST API proxy ASGI scope with:
- `method`: `event["httpMethod"]`
- `path`: from `event["path"]`, normalized with `config["api_gateway_base_path"]`
- `query_string`: `urlencode(..., doseq=True).encode()` from `multiValueQueryStringParameters` when truthy, otherwise from `queryStringParameters` when truthy, otherwise `b""`
- `client`: `(event["requestContext"].get("identity", {}).get("sourceIp"), 0)`

Request headers tolerate missing or `None` `headers` by treating them as `{}`. Header names are lowercased strings before becoming byte pairs. When `multiValueHeaders` is present, its lowercased entries override or augment the base header map; list values are joined with `", "`. The emitted `scope["headers"]` follows the resulting normalized mapping order.

### Component: HTTP API event adapter

**Import Path**: `from mangum.handlers.api_gateway import HTTPGateway`

#### Class: `mangum.handlers.api_gateway.HTTPGateway`

```python
class HTTPGateway:
    @classmethod
    def infer(cls, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> bool: ...
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def body(self) -> bytes: ...
    @property
    def scope(self) -> Scope: ...
```

`HTTPGateway.infer(...)` returns `True` exactly when both `"version" in event` and `"requestContext" in event`; otherwise it returns `False`.

`mangum.handlers.api_gateway.HTTPGateway.scope` supports two payload families:

- For `event["version"] == "2.0"`:
  - headers come from `event.get("headers", {})`, lowercased; if the key is absent, use an empty map.
  - `method`, pre-normalized `path`, and `sourceIp` come from `event["requestContext"]["http"]`. The path source is `requestContext["http"]["path"]`, not `rawPath`.
  - `query_string` is `event.get("rawQueryString", "").encode()`.
  - when `event.get("cookies")` is truthy, a single normalized `cookie` request header is added with values joined by `"; "`, and it is emitted with the other scope header byte pairs according to the normalized mapping order.

- For all other versions handled by this class, including `"1.0"`:
  - headers use the same REST/v1 merge rule as `APIGateway`, including missing/`None` `headers` tolerance and multi-value values joined by `", "`.
  - `method` is `event["httpMethod"]`, path is `event["path"]`, and source IP is `event["requestContext"].get("identity", {}).get("sourceIp")`.
  - query encoding prefers truthy `multiValueQueryStringParameters`, falls back to truthy `queryStringParameters`, and returns `b""` when neither exists.

For both versions, the selected path is then stripped by `config["api_gateway_base_path"]`, URL-decoded, and normalized so an empty path becomes `"/"`. The qualified properties `mangum.handlers.api_gateway.HTTPGateway.body`, `mangum.handlers.api_gateway.HTTPGateway.scope`, `mangum.handlers.api_gateway.APIGateway.body`, and `mangum.handlers.api_gateway.APIGateway.scope` are the request data consumed by Mangum’s HTTP ASGI execution cycle; response-shaping behavior for these classes is documented separately under AWS response serialization.

## ALB request translation

Mangum translates Application Load Balancer Lambda events into ASGI `http` requests with ALB-specific handling for header formats, decoded paths, query-string normalization, and forwarded client/server metadata. The same handler class also exposes the ALB-specific response shape needed after the ASGI app completes.

### Component: ALB event handler

**Import Path**: primary `from mangum.handlers.alb import ALB`; also re-exported as `from mangum.handlers import ALB`.

#### Class: `mangum.handlers.alb.ALB`

**Signature:**
```python
class ALB:
    @classmethod
    def infer(cls, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> bool: ...
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def body(self) -> bytes: ...
    @property
    def scope(self) -> Scope: ...
    def __call__(self, response: Response) -> dict: ...
```

**Constructor and detection:**
- `__init__` stores the provided `event`, `context`, and `config` on the instance as `self.event`, `self.context`, and `self.config`.
- `infer(...)` is key-presence based: it returns `True` when `"requestContext" in event` and `"elb" in event["requestContext"]`; the `elb` value does not need a separate truthiness check.

#### Property: `mangum.handlers.alb.ALB.body`

**Signature:**
```python
@property
def body(self) -> bytes: ...
```

Returns the request body bytes for the ASGI HTTP cycle. It reads `event.get("body", b"")` and `event.get("isBase64Encoded", False)`. Falsy or missing bodies become `b""`; base64-marked bodies are decoded; otherwise `str` bodies are encoded to bytes and existing `bytes` bodies are preserved.

#### Property: `mangum.handlers.alb.ALB.scope`

**Signature:**
```python
@property
def scope(self) -> Scope: ...
```

Returns an ASGI scope with:
- `type: "http"`, `http_version: "1.1"`, `method: event["httpMethod"]`
- `headers`: a list of `[name_bytes, value_bytes]` pairs with lowercased names. If the event contains `multiValueHeaders`, that structure is used and each value becomes its own header pair in incoming mapping/value order. Otherwise `headers` is used and each key contributes one pair. The ASGI header list is not deduplicated.
- `path`: URL-decoded `event["path"]`, or `"/"` when the path is empty.
- `raw_path: None`, `root_path: ""`
- `scheme`: normalized header `x-forwarded-proto`, defaulting to `"https"`.
- `query_string`: bytes built from `multiValueQueryStringParameters` when present; otherwise from `queryStringParameters`; falsey or missing parameters produce `b""`. Keys and values are decoded and re-encoded using normal form/query-string encoding, so repeated values are preserved only when the multi-value parameter shape supplies sequences.
- `server`: derived from normalized `host` and `x-forwarded-port`; default is `("mangum", 80)`, and a port embedded in `host` takes precedence over `x-forwarded-port`.
- `client`: `(raw_x_forwarded_for_header, 0)`, using the full header string as-is; if absent, `("", 0)`.
- `asgi: {"version": "3.0", "spec_version": "2.0"}`
- `aws.event` and `aws.context`: the original objects passed to the handler.

For metadata lookups such as `scheme`, `server`, and `client`, duplicate incoming headers are collapsed only for lookup purposes, with the later normalized header value winning; this does not alter `scope["headers"]`.

#### Method: `ALB.__call__`

**Signature:**
```python
def __call__(self, response: Response) -> dict: ...
```

Converts the normalized ASGI response into an ALB Lambda response. The result always includes:
```python
{
    "statusCode": response["status"],
    "body": str,
    "isBase64Encoded": bool,
    # plus either "headers" or "multiValueHeaders"
}
```

Response header names are decoded and lowercased before grouping. The output header mode is selected solely from the incoming event shape: if the original ALB event contains the key `multiValueHeaders`, the response contains `multiValueHeaders`; otherwise it contains `headers`.

- Multi-value mode: `multiValueHeaders` is a `Dict[str, List[str]]`. Every response header, including single-occurrence headers such as `content-type`, maps to a list of strings. Repeated `set-cookie` values remain separate list entries.
- Non-multi-value mode: `headers` is a `Dict[str, str]`. Repeated logical header names are not comma-joined or discarded; they are emitted under distinct case variants of the same name, for example `"set-cookie"` followed by `"Set-cookie"` for two cookie values.

Response body text/base64 selection follows the configured `self.config["text_mime_types"]` content-type matching used by the shared response encoder: text-like bodies are decoded to strings when possible; binary or undecodable bodies are base64 strings with `isBase64Encoded` set to `True`.

## Lambda@Edge request translation

Mangum maps CloudFront Lambda@Edge request records into ASGI `http` scopes with CloudFront-specific header, body, query-string, host, and client-IP handling. The same handler later converts the normalized ASGI response back into CloudFront’s Lambda@Edge response payload.

### Component: CloudFront event handler

**Import Path**: primary/canonical: `from mangum.handlers.lambda_at_edge import LambdaAtEdge`; also re-exported as `from mangum.handlers import LambdaAtEdge`.

#### Class: `mangum.handlers.lambda_at_edge.LambdaAtEdge`

**Signature:**
```python
class LambdaAtEdge:
    @classmethod
    def infer(cls, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> bool: ...
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def body(self) -> bytes: ...
    @property
    def scope(self) -> Scope: ...
    def __call__(self, response: Response) -> dict: ...
```

**Role and construction:**
`mangum.handlers.lambda_at_edge.LambdaAtEdge` stores the raw Lambda `event`, Lambda `context`, and Mangum `config`. Request-side access through `mangum.handlers.lambda_at_edge.LambdaAtEdge.body` and `mangum.handlers.lambda_at_edge.LambdaAtEdge.scope` depends only on the stored event/context data; response conversion through `__call__` additionally requires `config["text_mime_types"]` to exist.

**Handler detection:**
`infer(...)` implements the exact CloudFront match rule:
```python
"Records" in event and len(event["Records"]) > 0 and "cf" in event["Records"][0]
```
It checks only the first record for a `cf` key and does not validate that `cf.request` is present during inference.

#### Property: `mangum.handlers.lambda_at_edge.LambdaAtEdge.body`

**Signature:**
```python
@property
def body(self) -> bytes: ...
```

**Behavior:**
- Reads the CloudFront request body from `event["Records"][0]["cf"]["request"].get("body", {})`.
- Uses that body object’s `data` field as the source payload.
- Base64-decodes only when `encoding == "base64"` exactly.
- Any other `encoding` value, including a missing value, is treated as plain data: `str` input is encoded to bytes, while `bytes` input is returned unchanged.
- Missing or falsy `data` produces `b""`; it is not an error.

#### Property: `mangum.handlers.lambda_at_edge.LambdaAtEdge.scope`

**Signature:**
```python
@property
def scope(self) -> Scope: ...
```

**Returns:**
An ASGI HTTP scope with the following fields:
- `"type"`: always `"http"`
- `"method"`: `cf.request.method`
- `"http_version"`: always `"1.1"`
- `"headers"`: a list of `[name_bytes, value_bytes]` pairs built from `cf.request.headers`
- `"path"`: copied directly from `cf.request.uri`, including `""`; no URL decoding and no API Gateway base-path stripping are applied
- `"raw_path"`: `None`
- `"root_path"`: `""`
- `"scheme"`: the first `value` from header key `cloudfront-forwarded-proto`, otherwise `"https"`; `x-forwarded-proto` does not control this field
- `"query_string"`: `cf.request.querystring.encode()` with no parsing or re-encoding
- `"server"`: `(server_name, server_port)` as described below
- `"client"`: `(cf.request.clientIp, 0)`
- `"asgi"`: `{"version": "3.0", "spec_version": "2.0"}`
- `"aws.event"`: the original Lambda event object
- `"aws.context"`: the original Lambda context object

**Header and metadata rules:**
- Request headers are iterated in the existing order of the CloudFront header dictionary.
- Each ASGI header name is the outer CloudFront header-map key encoded to bytes; the nested CloudFront `key` field is not used for the ASGI header name.
- Only the first list entry for each CloudFront header name is used, specifically its `value` field.
- `server` is derived from the first `host` header value. If no `host` header is present, the server name defaults to `"mangum"`.
- If the host value contains `:port`, that embedded port is used and `x-forwarded-port` is ignored. Otherwise, the first `x-forwarded-port` header value is used, defaulting to `80` when absent. The port is returned as an `int`.
- CloudFront `origin` data is not used to populate the ASGI scope.

#### Method: `LambdaAtEdge.__call__`

**Signature:**
```python
def __call__(self, response: Response) -> dict: ...
```

**Parameters:**
- `response`: a normalized ASGI response dictionary with `status: int`, `headers: List[List[bytes]]`, and `body: bytes`.

**Returns:**
A Lambda@Edge response dictionary with exactly these top-level payload fields:
```python
{
    "status": response["status"],
    "headers": finalized_headers,
    "body": response_body,
    "isBase64Encoded": is_base64_encoded,
}
```

**Response header contract:**
- `headers` is a dict keyed by lowercased ASGI response header name.
- Each value is a one-item CloudFront-style list: `[{"key": lower_name, "value": decoded_value}]`.
- Header names and values are decoded from the ASGI byte pairs.
- Repeated response header names are not preserved as multiple CloudFront entries; because the final mapping is keyed by lowercased header name, a later duplicate overwrites the earlier value for that name.

**Response body encoding:**
- `status` is copied from `response["status"]` unchanged; this integration uses `status`, not `statusCode`.
- `__call__` requires `config["text_mime_types"]`; omitting that key causes response conversion to fail with the normal dictionary lookup error.
- Empty response bodies become `""` with `isBase64Encoded == False`.
- For non-empty bodies, configured text MIME entries are matched as substrings against the response `content-type`. A match allows byte-to-text decoding and returns `isBase64Encoded == False` when decoding succeeds.
- If there is no configured text MIME match, or text decoding fails, the body is returned as a base64 string with `isBase64Encoded == True`.

## AWS response shaping

Mangum converts the normalized ASGI-side `Response` produced by the HTTP cycle into the Lambda return payload required by the selected AWS integration. This response shaping controls top-level status keys, header serialization, cookie handling, duplicate-header behavior, and the shared text-vs-base64 body policy.

### Component: Shared outbound response invariants

Every built-in response handler consumes a response mapping with this minimal schema:

```python
class Response(TypedDict):
    status: int
    headers: List[List[bytes]]
    body: bytes
```

Outbound ASGI header names and values are decoded from `bytes` to `str` before being placed into AWS payloads. Header names are normalized to lowercase for API Gateway, HTTP API v2, ALB multi-value mode, and Lambda@Edge; ALB single-header mode is the exception because it intentionally emits case-varied keys to preserve duplicate logical headers.

Body serialization follows Mangum’s shared text/binary policy: an empty byte body becomes `""` with `isBase64Encoded == False`; otherwise, if the response `content-type` contains one of `config["text_mime_types"]`, Mangum attempts to decode the body as text. If that decode fails, or if no configured text MIME matches, the body is base64-encoded and `isBase64Encoded` is `True`.

### Component: API Gateway REST and HTTP API v1 responses

**Import Path**: primary `from mangum.handlers.api_gateway import APIGateway, HTTPGateway`; also exported as `from mangum.handlers import APIGateway, HTTPGateway`.

#### Classes: `APIGateway` and `HTTPGateway` for non-`"2.0"` events

```python
class APIGateway:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    def __call__(self, response: Response) -> dict: ...

class HTTPGateway:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    def __call__(self, response: Response) -> dict: ...
```

For classic API Gateway REST events, `APIGateway.__call__` returns exactly these keys:

```python
{
    "statusCode": response["status"],
    "headers": headers,
    "multiValueHeaders": multi_value_headers,
    "body": body,
    "isBase64Encoded": is_base64_encoded,
}
```

`HTTPGateway.__call__` uses the same shape when `event["version"] != "2.0"`.

Header behavior for this shape:
- Header names are lowercased strings.
- Headers that appear once remain in `headers` as `name: value`.
- Headers that appear more than once are removed from `headers` and emitted in `multiValueHeaders` as `name: [first_value, second_value, ...]`.
- Both `headers` and `multiValueHeaders` are always present, even when either mapping is empty.

### Component: API Gateway HTTP API v2 responses

**Import Path**: primary `from mangum.handlers.api_gateway import HTTPGateway`; also exported as `from mangum.handlers import HTTPGateway`.

#### Class: `HTTPGateway` for `event["version"] == "2.0"`

```python
class HTTPGateway:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    def __call__(self, response: Response) -> dict: ...
```

For HTTP API v2 events, the returned payload is based on:

```python
{
    "statusCode": response["status"],
    "body": body,
    "headers": headers_or_omitted,
    "cookies": cookies_or_omitted,
    "isBase64Encoded": is_base64_encoded,
}
```

Exact v2 rules:
- `multiValueHeaders` is never included.
- Non-cookie duplicate response headers are combined into one lowercase header value joined by `","` with no space, for example `"a,b"`.
- Each `set-cookie` response header is excluded from `headers` and appended, in order, to the top-level `cookies` list.
- If no `set-cookie` headers were present, the `cookies` key is omitted entirely rather than returned as `[]`.
- If the final header mapping would be empty, the `headers` key is omitted entirely rather than returned as `{}`.
- Before body encoding, if `"content-type"` is absent and `response["body"] is not None`, Mangum inserts `"content-type": "application/json"`. This condition also applies to `b""`; the inserted content type participates in the text/base64 decision.
- After constructing the output, keys whose value would be `None` are removed.

### Component: ALB responses

**Import Path**: primary `from mangum.handlers.alb import ALB`; also exported as `from mangum.handlers import ALB`.

#### Class: `ALB`

```python
class ALB:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    def __call__(self, response: Response) -> dict: ...
```

`ALB.__call__` always returns `statusCode`, `body`, and `isBase64Encoded`, plus exactly one header container:

```python
{
    "statusCode": response["status"],
    "body": body,
    "isBase64Encoded": is_base64_encoded,
    "headers": headers,                 # single-header mode only
    # or
    "multiValueHeaders": multi_headers,  # multi-value mode only
}
```

The mode switch is based on the incoming ALB event shape: if the original request event contains the key `"multiValueHeaders"`, the response uses `multiValueHeaders`; otherwise it uses `headers`. The truthiness of that mapping is not the deciding condition.

In ALB multi-value mode, every response header name maps to a list of all decoded values, including headers that occurred only once. In single-header mode, duplicate logical headers are preserved by emitting distinct case variants of the same header name rather than joining or dropping values. For example, two `set-cookie` headers are represented as separate keys such as `"set-cookie"` and `"Set-cookie"`.

### Component: Lambda@Edge responses

**Import Path**: primary `from mangum.handlers.lambda_at_edge import LambdaAtEdge`; also exported as `from mangum.handlers import LambdaAtEdge`.

#### Class: `LambdaAtEdge`

```python
class LambdaAtEdge:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    def __call__(self, response: Response) -> dict: ...
```

`LambdaAtEdge.__call__` returns CloudFront’s response shape:

```python
{
    "status": response["status"],
    "headers": headers,
    "body": body,
    "isBase64Encoded": is_base64_encoded,
}
```

Lambda@Edge header serialization uses CloudFront’s nested header format:

```python
{
    "content-type": [{"key": "content-type", "value": "text/plain"}]
}
```

For each ASGI response header, the output key and nested `key` are the lowercased decoded header name, and the nested `value` is the decoded header value. The returned mapping contains one entry per lowercased header name as produced by the final occurrence in the ASGI header list; duplicate names do not accumulate multiple objects under the same key.

Body encoding still uses the shared `content-type`-based policy. For this handler, the header mapping used for that decision is the single-value normalized header view, while the returned CloudFront `headers` structure is built from the ASGI header list as described above.

## Body encoding and content-type handling

Mangum normalizes bodies at the Lambda boundary: request bodies from AWS events become raw `bytes` for ASGI, and ASGI response bytes are returned to AWS either as decoded text or as base64 with `isBase64Encoded` according to the finalized `content-type` header and the adapter text-MIME configuration.

### Component: Text MIME configuration

#### Constant: `mangum.adapter.DEFAULT_TEXT_MIME_TYPES`

**Import Path:** `from mangum.adapter import DEFAULT_TEXT_MIME_TYPES`

Default response MIME fragments treated as text are exactly:
- `"text/"`
- `"application/json"`
- `"application/javascript"`
- `"application/xml"`
- `"application/vnd.api+json"`
- `"application/vnd.oai.openapi"`

#### Class: `mangum.adapter.Mangum`

**Import Path:** primary public form `from mangum import Mangum`; also available as `from mangum.adapter import Mangum`.

**Relevant signature:**
```python
class Mangum:
    def __init__(
        self,
        app: ASGI,
        lifespan: LifespanMode = "auto",
        api_gateway_base_path: str = "/",
        custom_handlers: Optional[List[Type[LambdaHandler]]] = None,
        text_mime_types: Optional[List[str]] = None,
    ) -> None: ...
```

**Behavior:**
- `text_mime_types` controls response body encoding for all built-in HTTP handlers.
- If `text_mime_types` is omitted or any other falsey value is supplied, including `None` or `[]`, `handler.config["text_mime_types"]` is a fresh shallow copy of `DEFAULT_TEXT_MIME_TYPES`.
- If a truthy custom list is supplied, that same list object is stored in `handler.config["text_mime_types"]` rather than being copied.
- Mutating `handler.config["text_mime_types"]` after construction affects later response encoding decisions for that handler instance. For example, adding `"application/x-yaml"` makes a response with `content-type: application/x-yaml` return as plain text instead of base64 when its bytes decode successfully.

### Component: Request-body normalization

All built-in handlers apply the same request-body normalization before the ASGI HTTP cycle receives `scope` and `body`:
- Missing, `None`, empty string, empty bytes, and other falsey body values become `b""`.
- If the AWS event marks the body as base64, the body value is base64-decoded and returned as `bytes`.
- Otherwise, a `bytes` body is passed through unchanged, and a non-`bytes` body is encoded with its normal `.encode()` method.

Handler-specific input flags are:
- API Gateway REST, API Gateway HTTP API v1/v2, and ALB read the event body from `event.get("body", b"")` and the base64 flag from `event.get("isBase64Encoded", False)`.
- Lambda@Edge reads the CloudFront request body block from `event["Records"][0]["cf"]["request"].get("body", {})`; the source data is the block’s `"data"` value, and it is base64-decoded only when `"encoding" == "base64"`.

### Component: Response-body encoding decision

Response encoding is shared across API Gateway REST, HTTP API, ALB, and Lambda@Edge after each handler has normalized response headers into a lowercase-key mapping.

**Contract:**
- An empty response body `b""` returns body `""` and `isBase64Encoded == False`.
- For non-empty bytes, Mangum reads `headers.get("content-type", "")` from the finalized response headers.
- Text detection is a plain, case-sensitive substring check: if any configured text-MIME string appears in that `content-type` header value, Mangum attempts `body.decode()` using Python’s default decoding behavior.
- If decoding succeeds, the returned body is the decoded string and `isBase64Encoded == False`.
- If decoding raises `UnicodeDecodeError`, or if no configured text-MIME string appears in the `content-type` value, Mangum returns `base64.b64encode(body).decode()` and `isBase64Encoded == True`.
- There is no structured MIME parser, charset-specific decoder, content sniffing, or case-insensitive MIME comparison in this decision.

This means binary response bytes, compressed response bytes that cannot be decoded as text, and responses with non-text content types such as `image/gif` are returned as base64 strings. Text-like values such as `text/plain; charset=utf-8` or `application/json` remain plain strings when the bytes decode successfully.

### Component: Handler-specific observable differences

The same text/binary rule feeds each integration’s AWS payload, but missing `content-type` handling differs by handler family:

- API Gateway REST (`APIGateway`), HTTP API v1 (`HTTPGateway` with non-`"2.0"` events), ALB, and Lambda@Edge do not add a default `content-type` before encoding. A non-empty response body with no finalized `content-type` is therefore treated as binary and base64-encoded.
- HTTP API v2 (`HTTPGateway` with `event["version"] == "2.0"`) first combines response headers, then if the normalized headers do not contain `"content-type"` and `response["body"] is not None`, it adds `"content-type": "application/json"` before encoding. This condition includes an empty bytes body `b""`; the output body is still `""` with `isBase64Encoded == False`, and the default `content-type` header is present.
- HTTP API v2 omits top-level response keys whose value would be `None`; when the default `content-type` is added, the `headers` key remains present.

Each handler places the resulting string body and boolean flag into its own AWS response shape: API Gateway and ALB use `statusCode`, `body`, and `isBase64Encoded`; Lambda@Edge uses `status`, `body`, and `isBase64Encoded`. Detailed header and cookie schemas are part of the AWS response-shaping contract; this section only defines the body encoding choice that those payloads use.

## Path and header normalization

Mangum normalizes request path, query string, header, host, and client metadata while building ASGI `scope` dictionaries for each AWS integration. The observable contract is exposed primarily through the `scope` properties of the built-in handlers; response-side duplicate-header handling is only noted here where it affects normalized header semantics shared with response shaping.

### Component: API Gateway request normalization

**Import Path**: `from mangum.handlers.api_gateway import APIGateway, HTTPGateway`

#### Classes: `APIGateway` and `HTTPGateway`

**Relevant signatures:**
```python
class APIGateway:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def scope(self) -> Scope: ...

class HTTPGateway:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def scope(self) -> Scope: ...
```

`APIGateway.scope` handles REST API proxy events. `HTTPGateway.scope` handles HTTP API events, using v2 rules when `event["version"] == "2.0"` and v1-style rules otherwise. Both return an ASGI HTTP scope containing at least `type`, `method`, `http_version`, `headers`, `path`, `raw_path`, `root_path`, `scheme`, `query_string`, `server`, `client`, `asgi`, `aws.event`, and `aws.context`.

**Shared API Gateway path rules:**
- API Gateway handlers apply the configured `config["api_gateway_base_path"]` only to request paths for API Gateway integrations.
- A falsy incoming path becomes `"/"`.
- If the configured base path is truthy and not `"/"`, it is normalized to start with `/` and is removed only when it is a leading prefix of the incoming path; it is not removed from the middle of a path.
- The final `scope["path"]` is URL-decoded with percent-decoding.
- `scope["raw_path"]` is `None` and `scope["root_path"]` is `""`.

**Shared API Gateway host/client rules:**
- Header lookup for derived metadata uses normalized lowercase string header names.
- `scope["scheme"]` is the `x-forwarded-proto` header value, defaulting to `"https"`.
- `scope["server"]` is `(host, port)`: host comes from the `host` header or defaults to `"mangum"`; if the host contains `:port`, split it and convert the port to `int`; otherwise use `x-forwarded-port` or default port `80`.
- `scope["client"]` is `(source_ip, 0)`, where `source_ip` comes from `requestContext.identity.sourceIp` for REST/v1 events and from `requestContext.http.sourceIp` for v2 events.

**REST API and HTTP API v1 header/query rules:**
- Request header keys are lowercased and emitted as two-item byte lists in `scope["headers"]`.
- Normalization starts from `event.get("headers", {}) or {}`. If `multiValueHeaders` is present and truthy, entries from it replace or add same-name lowercase keys from `headers`.
- A multi-value request header list is joined into a single string with exactly `", "`; for example `['value1', 'value2']` becomes `"value1, value2"`.
- Query string generation prefers `multiValueQueryStringParameters`; if it is missing, empty, or falsey, it falls back to `queryStringParameters`; if neither provides values, `scope["query_string"]` is `b""`.
- Query parameters are encoded with repeated values preserved only when the multi-value form supplies sequences; single-value query maps expose one value per key.

**HTTP API v2-specific rules:**
- Headers come directly from `event.get("headers", {})` with lowercase keys.
- Method, path, and source IP come from `event["requestContext"]["http"]`.
- `scope["query_string"]` is `event.get("rawQueryString", "").encode()`; Mangum does not rebuild it from `queryStringParameters` for v2.
- If `event.get("cookies")` is present, Mangum adds or replaces a single request header named `cookie` whose value joins the cookie strings with `"; "`.

### Component: ALB request normalization

**Import Path**: `from mangum.handlers.alb import ALB`

#### Class: `ALB`

**Relevant signature:**
```python
class ALB:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def scope(self) -> Scope: ...
```

`ALB.scope` builds an ASGI HTTP scope for Application Load Balancer events without applying API Gateway base-path stripping.

**Path and query rules:**
- `scope["path"]` is `urllib.parse.unquote(event["path"])` when the ALB path is truthy; an empty path becomes `"/"`.
- If no query parameters are provided, `scope["query_string"]` is `b""`.
- Query parameters are read from `multiValueQueryStringParameters` when that key is present; otherwise from `queryStringParameters`.
- Before encoding the ASGI query string, ALB query keys and values are decoded with `unquote_plus` and then re-encoded with `urlencode(..., doseq=True)`. This avoids double-encoding while preserving repeated parameters only when the event uses the multi-value query format.
- When the event uses plain `queryStringParameters`, only the single value present for each key can appear in the ASGI query string.

**Header and metadata rules:**
- If `multiValueHeaders` is present, every value for every header name is preserved as a separate `[name_bytes, value_bytes]` pair in `scope["headers"]`; otherwise `headers` supplies one value per key.
- Header names are lowercased in the ASGI header list.
- For derived metadata such as `scheme`, `server`, and `client`, duplicate header names resolve to the last normalized value, while `scope["headers"]` still contains all preserved repeated entries.
- `scope["scheme"]` comes from `x-forwarded-proto`, defaulting to `"https"`.
- `scope["server"]` follows the same normalized `host` / `x-forwarded-port` / default `("mangum", 80)` rule used by API Gateway handlers.
- `scope["client"]` is `(x-forwarded-for_value_or_empty_string, 0)`.

### Component: Lambda@Edge request normalization

**Import Path**: `from mangum.handlers.lambda_at_edge import LambdaAtEdge`

#### Class: `LambdaAtEdge`

**Relevant signature:**
```python
class LambdaAtEdge:
    def __init__(self, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> None: ...
    @property
    def scope(self) -> Scope: ...
```

`LambdaAtEdge.scope` reads CloudFront request records from `event["Records"][0]["cf"]["request"]` and returns an ASGI HTTP scope. It does not strip API Gateway base paths and does not URL-decode the CloudFront URI.

**CloudFront-specific rules:**
- `scope["method"]` is `cf.request.method`.
- `scope["path"]` is `cf.request.uri` exactly as supplied, including an empty string if the event provides one.
- `scope["query_string"]` is `cf.request.querystring.encode()`.
- `scope["headers"]` is built from the CloudFront header mapping. For each header key, only the first value object in that key’s list is used; additional value objects for the same key are ignored. Header names in the ASGI list are encoded from the CloudFront mapping keys.
- `scope["scheme"]` comes from the first `cloudfront-forwarded-proto` header value, defaulting to `"https"`; `x-forwarded-proto` is not used for this field.
- `scope["server"]` is derived from the first `host` header value, defaulting host to `"mangum"`. If that host value includes `:port`, split it and convert the port to `int`; otherwise use the first `x-forwarded-port` header value or default port `80`.
- `scope["client"]` is `(cf.request.clientIp, 0)`.

### Component: Outbound duplicate-header normalization boundary

The response-shaping handlers also normalize duplicate ASGI response headers, but those rules belong to AWS response serialization rather than request scope construction. In summary: API Gateway REST/v1 responses expose duplicate response headers through multi-value header output, HTTP API v2 collects `set-cookie` headers into the `cookies` list while comma-joining other repeated headers with no extra space, and ALB uses multi-value response headers only when the incoming ALB event enabled `multiValueHeaders`; otherwise duplicate logical response headers are represented through differently cased header keys in the plain `headers` map.

## Typed integration contracts

Mangum’s typing surface is concentrated in the `mangum.types` module. These names describe the structural contracts shared by the adapter, ASGI protocol drivers, AWS event handlers, and custom extensions; they are primarily static typing contracts, not runtime schema validators. The package also ships a `mangum/py.typed` marker so this type information is intended to be visible to type checkers. The package root re-exports `Mangum` only; import typing symbols from `mangum.types`.

### Component: Core ASGI and Lambda aliases

**Import Path**: `from mangum.types import LambdaEvent, QueryParams, Headers, Message, Scope, Receive, Send, ASGI, LifespanMode`

These aliases define the common data shapes used at runtime boundaries:

- `LambdaEvent = Dict[str, Any]`: generic incoming AWS Lambda event payload.
- `QueryParams = MutableMapping[str, Union[str, Sequence[str]]]`: query maps that may contain either single values or repeated values.
- `Headers = List[List[bytes]]`: normalized ASGI header pairs. This list form preserves ordering and duplicate header names for the HTTP cycle and response-shaping handlers.
- `Message = MutableMapping[str, Any]` and `Scope = MutableMapping[str, Any]`: ASGI message and scope containers.
- `Receive = Callable[[], Awaitable[Message]]` and `Send = Callable[[Message], Awaitable[None]]`: ASGI channel callables.
- `LifespanMode = Literal["auto", "on", "off"]`: the accepted lifespan mode type used by the adapter.

#### Protocol: `ASGI`

```python
class ASGI(Protocol):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None: ...
```

This is the ASGI 3 callable form accepted by `Mangum(app=...)` and used by both HTTP and lifespan protocol execution.

### Component: Lambda context protocols

**Import Path**: `from mangum.types import LambdaContext`

`LambdaContext` is a structural protocol for the AWS Lambda context object. Runtime code passes through the original context object under ASGI scope key `"aws.context"`; Mangum does not require a concrete context class.

```python
class LambdaContext(Protocol):
    function_name: str
    function_version: str
    invoked_function_arn: str
    memory_limit_in_mb: int
    aws_request_id: str
    log_group_name: str
    log_stream_name: str
    identity: Optional[LambdaCognitoIdentity]
    client_context: Optional[LambdaMobileClientContext]

    def get_remaining_time_in_millis(self) -> int: ...
```

Supporting nested protocols are available in `mangum.types` for the optional fields above: `LambdaCognitoIdentity` has `cognito_identity_id` and `cognito_identity_pool_id`; `LambdaMobileClient` has `installation_id`, `app_title`, `app_version_name`, `app_version_code`, and `app_package_name`; `LambdaMobileClientContext` has `client`, `custom`, and `env` attributes.

### Component: Normalized response and adapter configuration

**Import Path**: `from mangum.types import Response, LambdaConfig`

```python
class Response(TypedDict):
    status: int
    headers: Headers
    body: bytes
```

`Response` is the normalized ASGI-side HTTP result produced by the HTTP cycle and consumed by AWS handlers before integration-specific response serialization.

```python
class LambdaConfig(TypedDict):
    api_gateway_base_path: str
    text_mime_types: List[str]
```

`LambdaConfig` is the normal adapter configuration shape passed to handler inference and construction. The adapter-created config contains both keys, but handlers are structurally typed and should not rely on separate runtime validation beyond the keys they actually need.

### Component: Handler extension protocol

**Import Path**: `from mangum.types import LambdaHandler`

```python
class LambdaHandler(Protocol):
    def __init__(self, *args: Any) -> None: ...

    @classmethod
    def infer(cls, event: LambdaEvent, context: LambdaContext, config: LambdaConfig) -> bool: ...

    @property
    def body(self) -> bytes: ...

    @property
    def scope(self) -> Scope: ...

    def __call__(self, response: Response) -> dict: ...
```

A class supplied through `Mangum(..., custom_handlers=[...])` is selected structurally: `infer(...)` decides whether it accepts an event, the constructor receives `(event, context, config)`, `body` supplies request bytes, and `scope` supplies the ASGI HTTP scope. In the adapter invocation path, Mangum passes the normalized `Response` object to the handler as a single positional argument, and the handler returns the final Lambda payload `dict`.

Some custom handler objects may expose convenience call forms that accept unpacked response fields such as keyword-only `status`, `headers`, and `body` when invoked directly. That direct-call shape is separate from the nominal `LambdaHandler` protocol; a handler intended to run through `Mangum` must remain compatible with the adapter’s `Response`-object call pattern.

### Component: Typed connection to `Mangum`

`mangum.adapter.Mangum` consumes these contracts in its public constructor and invocation methods: `app` is typed as `ASGI`, `lifespan` as `LifespanMode`, `custom_handlers` as handler classes satisfying `LambdaHandler`, events as `LambdaEvent`, contexts as `LambdaContext`, and the per-handler configuration as `LambdaConfig`. Detailed adapter validation, default values, event inference, and response serialization behavior are defined by the adapter and handler contracts; this section only defines the shared typed surface those components use.

Implement the Python repository from scratch in `/workspace/python-client` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pynvim` is the Python client and plugin host for Neovim. It serves two closely related roles: a Python library for connecting to a running or embedded Neovim instance over msgpack-rpc, and the runtime that lets Neovim load Python-based remote plugins and legacy `:python3` integrations. In practice, this repository is the bridge between Python code and Neovim’s remote API.

The main user-facing interface is the `pynvim` Python package. Applications and scripts typically start with `pynvim.attach(...)`, which opens a session over TCP, Unix socket, stdio, or an embedded child process and returns an `Nvim` object. That object exposes Neovim as a high-level Python API: issuing commands, evaluating Vimscript or Lua, subscribing to events, attaching a UI, and working with remote buffers, windows, tabpages, variables, and options through Pythonic wrappers.

Major workflows in this repository include:
- **Remote client sessions:** establish msgpack-rpc connections and drive Neovim from Python code.
- **High-level editor access:** manipulate buffers, windows, tabpages, functions, variables, and UI state through the `Nvim` API and remote object wrappers.
- **Python remote plugins:** declare commands, autocommands, functions, and RPC handlers with decorators, then load and dispatch them through the built-in host.
- **Legacy script hosting:** emulate Vim’s `vim` Python module and `:python3`/`pyfile`/`pydo` behavior for older plugin styles.

The repository also includes a compatibility `neovim` package that re-exports `pynvim`, but `pynvim` is the primary public package and the center of the project’s documentation and usage.

## Connection and session setup

This ability covers creating a top-level `pynvim` client session over TCP, a Unix socket, stdio, or a spawned child process, then upgrading that raw msgpack-rpc connection into an initialized `Nvim` API object with the requested decoding and lifecycle behavior.

### Component: Top-level client attachment

#### Function: `pynvim.attach`

**Import Path**: canonical/tested form `import pynvim; pynvim.attach(...)`; documented top-level export `from pynvim import attach`. The legacy compatibility package `neovim` re-exports the same top-level names, but `pynvim` is the primary package surface. `attach` is included in `pynvim.__all__`.

**Signature:**
```python
def attach(
    session_type: TTransportType,
    address: Optional[str] = None,
    port: int = 7450,
    path: Optional[str] = None,
    argv: Optional[List[str]] = None,
    decode: bool = True,
) -> Nvim
```

Supported call shapes:
```python
attach('tcp', address: str, port: int = 7450) -> Nvim
attach('socket', *, path: str) -> Nvim
attach('child', *, argv: List[str]) -> Nvim
attach('stdio') -> Nvim
```

**Parameters:**
- `session_type`: one of `'tcp'`, `'socket'`, `'stdio'`, or `'child'`.
- `address`: TCP host/address for `'tcp'`.
- `port`: TCP port for `'tcp'`; default is `7450`.
- `path`: Unix-domain socket path or platform socket endpoint for `'socket'`.
- `argv`: full child process command vector for `'child'`. It is passed through as supplied; callers are responsible for including the Neovim executable and flags such as `--embed`, `--headless`, `--clean`, or `-n` when desired.
- `decode`: default decode mode for values returned by the resulting `Nvim` wrapper. `True` decodes bytes to strings using the package default behavior; `False` is accepted to preserve byte-like data. The value is forwarded to `Nvim.with_decode(decode)`.

**Returns:**
- An initialized `pynvim.api.nvim.Nvim` instance. Internally, `attach()` creates the transport session, runs `Nvim.from_session(...)` to initialize API metadata, and returns the decode-adjusted wrapper for the same session.

**Raises:**
- `Exception` for an unsupported `session_type`, with exact message `Unknown session type "<value>"`.
- Transport and argument errors from the selected lower layer are not normalized by `attach()`. For example, a missing socket path propagates `FileNotFoundError`, and connecting to an unused TCP port propagates `ConnectionRefusedError`. Do not add separate validation that changes these exception types or messages.

**Mode behavior and lifecycle:**
- `'tcp'` and `'socket'` connect to an already-running Neovim endpoint.
- `'stdio'` attaches to the current process stdio msgpack-rpc channel for Neovim job/RPC embedding and does not spawn a process; stderr is not the RPC channel.
- `'child'` spawns the command described by `argv` and connects to the child’s embedded RPC pipes.
- Cleanup is delegated to the returned `Nvim` object. Call `nvim.close()` to close the session and release resources. The returned object is also a context manager: exiting `with attach(...) as nvim:` calls `nvim.close()`.

### Component: Logging setup for clients and plugin hosts

#### Function: `pynvim.setup_logging`

**Import Path**: canonical/tested form `from pynvim import setup_logging`; also available as `import pynvim; pynvim.setup_logging(...)`. `setup_logging` is a top-level export and is included in `pynvim.__all__`.

**Signature:**
```python
def setup_logging(name: str) -> None
```

**Environment variables:**
- `NVIM_PYTHON_LOG_FILE`: enables file logging when present. Its stripped value is used as the filename prefix.
- `NVIM_PYTHON_LOG_LEVEL`: optional logging level name. The stripped value must name an integer constant on the `logging` module, such as `DEBUG` or `INFO`.

**Behavior:**
- If `NVIM_PYTHON_LOG_FILE` is absent, `setup_logging()` returns without adding a handler, changing the `pynvim` logger level, creating a file, or emitting warnings.
- When enabled, it creates a log file named `"{prefix}_py{sys.version_info[0]}_{name}"`, opened for write with UTF-8 encoding.
- Each enabled call creates a new `logging.FileHandler` and adds it to `logging.root`. Existing root handlers are not removed or replaced, so later log records also flow to file handlers installed by earlier calls.
- The handler formatter includes the message at the end of the line after `" - "`; an invalid-level warning line therefore ends with `- Invalid NVIM_PYTHON_LOG_LEVEL: 'invalid', using INFO.\n` for the value `'invalid'`.
- The default level is `logging.INFO`. If `NVIM_PYTHON_LOG_LEVEL` resolves to an integer logging level, that level is set on the package logger.
- If `NVIM_PYTHON_LOG_LEVEL` is present but invalid, a warning is emitted through the `pynvim` logger (`logging.getLogger('pynvim')`) with the exact format string `Invalid NVIM_PYTHON_LOG_LEVEL: %r, using INFO.` and the raw environment value as the `%r` argument. The logger level is then set to `logging.INFO`.

### Component: Lower-level session creation dependency

The supporting factory `pynvim.msgpack_rpc.session` underlies the transport-specific helpers used by `pynvim.attach` (`tcp_session`, `socket_session`, `stdio_session`, and `child_session`). Its role in this ability is to create a msgpack-rpc `Session` for the requested transport and identify the client to Neovim by sending `nvim_set_client_info` asynchronously with client kind `client` and type `remote` before the higher-level `Nvim` metadata initialization runs. Detailed stream framing and synchronous RPC behavior belong to the msgpack-RPC transport layer, not to the public `attach()` contract here.

## Msgpack-RPC transport pipeline

This layer turns byte transports into msgpack-rpc requests, responses, and notifications, then exposes them through an asynchronous dispatcher and the synchronous session facade used by `Nvim`, the plugin host, and script-host request handlers.

### Component: Async msgpack-rpc dispatch

#### Class: `pynvim.msgpack_rpc.async_session.AsyncSession`

**Import Path**: `from pynvim.msgpack_rpc.async_session import AsyncSession`
**Additional public form**: `from pynvim.msgpack_rpc import AsyncSession`

**Signature:**
```python
class AsyncSession:
    def __init__(self, msgpack_stream: MsgpackStream): ...
    def request(self, method: AnyStr, args: Any, response_cb: Callable[..., None]) -> None: ...
    def notify(self, method: AnyStr, args: Any) -> None: ...
    def run(self, request_cb: Callable[..., Any], notification_cb: Callable[..., Any]) -> None: ...
    def threadsafe_call(self, fn: Callable[..., Any]) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...
```

`pynvim.msgpack_rpc.async_session.AsyncSession` is the msgpack-rpc message dispatcher over an already-created msgpack stream. It exposes `loop`, forwarding the underlying stream/event-loop object; `pynvim.msgpack_rpc.session.Session.loop` depends on this attribute.

**Wire protocol behavior:**
- Outbound requests are msgpack-rpc frames `[0, request_id, method, args]`; request ids start at `1` and increment by one for each request.
- Outbound notifications are `[2, method, args]` and do not register a response callback.
- Inbound request frames call `request_cb(name, args, response)` where `response` is an object with `send(value, error=False)`. A successful send emits `[1, request_id, None, value]`; an error send emits `[1, request_id, value, None]`.
- Inbound response frames call the pending callback for that request id as `response_cb(error, result)` and remove it from the pending map.
- Inbound notification frames call `notification_cb(name, args)`.

**Error and lifecycle behavior:**
- Unknown message types are answered with `[1, 0, error, None]`, where `error == "Received invalid message %s" % msg`.
- Any exception escaping dispatch, including malformed frames, missing callbacks, or unmatched response ids, is logged and answered with `[1, 0, err_str, None]`, where `err_str` is traceback text.
- `run(...)` installs the request and notification callbacks for the duration of the stream loop and resets both callback slots to `None` after the stream loop returns.
- `threadsafe_call`, `stop`, and `close` delegate to the stream layer. The stream layer is responsible for msgpack packing/unpacking and may deliver multiple decoded messages from one byte chunk before waiting for more data.

### Component: Synchronous session facade

#### Class: `pynvim.msgpack_rpc.session.Session`

**Import Path**: `from pynvim.msgpack_rpc.session import Session`
**Additional public forms**: `from pynvim.msgpack_rpc import Session`; `from pynvim import Session` is available as a package attribute.

**Signature:**
```python
class Session:
    def __init__(self, async_session: AsyncSession): ...
    @property
    def loop(self) -> BaseEventLoop: ...
    def request(self, method: AnyStr, *args: Any, **kwargs: Any) -> Any: ...
    def run(
        self,
        request_cb: Callable[[str, List[Any]], Any],
        notification_cb: Callable[[str, List[Any]], Any],
        setup_cb: Optional[Callable[[], None]] = None,
    ) -> None: ...
    def threadsafe_call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...
```

`pynvim.msgpack_rpc.session.Session` wraps `pynvim.msgpack_rpc.async_session.AsyncSession` with blocking request semantics and greenlet-based handling for inbound requests/notifications. Its `loop` property returns the wrapped async session’s `loop`. Its `error_wrapper` attribute defaults to `lambda e: Exception(e[1])`; RPC error payloads therefore must be indexable with the human-readable message at index `1`. `Nvim.from_session(...)` replaces this wrapper with one that raises `NvimError`.

##### Method: `pynvim.msgpack_rpc.session.Session.next_message`

**Signature:**
```python
def next_message(self) -> Optional[Message]: ...
```

**Returns:**
- A tuple-like namedtuple message, preserving exact positional order:
  - request: `Request('request', name, args, response)` with fields `(type, name, args, response)`
  - notification: `Notification('notification', name, args)` with fields `(type, name, args)`
- `None` if the loop stops before any request or notification becomes available.

**Raises:**
- `Exception('Event loop already running')` when called while this `Session` is already in its running loop state.

`pynvim.msgpack_rpc.session.Session.next_message` returns already queued inbound messages before blocking for a new one. The returned object must support tuple indexing such as `event[1]` for the message name and `event[2]` for the argument list.

##### Request and run behavior

- `request(...)` sends a blocking msgpack-rpc request unless `async_=True` is supplied, in which case it sends a notification and returns `None` without waiting for a reply.
- The legacy keyword `async` is also accepted through the shared async-keyword compatibility helper when `async_` is not supplied; using it emits `DeprecationWarning` with the message `"async" attribute is deprecated. Use "async_" instead.`
- Any remaining unsupported keyword arguments raise `ValueError("request got unsupported keyword argument(s): ...")`, with the unsupported names joined by `, ` in insertion order.
- While `run(...)` is active, requests made from request/notification callbacks yield to the parent greenlet until the response arrives. When not running, `request(...)` runs the async dispatcher until the response arrives and queues unrelated inbound requests/notifications for later delivery.
- If the blocking response tuple is empty, `request(...)` raises `OSError('EOF')`. If the response has a non-empty error payload, it raises `self.error_wrapper(err)`; otherwise it returns the result value.
- `run(...)` records `_is_running = True`, stores the current thread in `_loop_thread`, optionally runs `setup_cb`, drains previously queued messages, and then enters the underlying async loop. After the underlying loop returns normally, it clears the callbacks, `_is_running`, and `_loop_thread`. This thread marker is what lets higher-level `Nvim` reject blocking requests from non-loop threads and route work through `async_call`.
- If `setup_cb` raises, the session stores the exception, stops the loop, and re-raises the same exception.

##### Inbound callback error model

Request callbacks are converted to msgpack-rpc responses:
- Returning normally sends the return value as a success response.
- Raising `ErrorResponse(msg)` sends `msg` as the error payload exactly, without appending traceback text.
- Raising any other exception sends an error payload consisting of `repr(err) + "\n" + traceback_text`.

Notification callbacks run in the same greenlet style, but exceptions from notification handlers are logged and swallowed so the loop is not terminated by a failing notification handler.

`threadsafe_call(fn, *args, **kwargs)` schedules a callback through the async session. The callback runs inside a greenlet; exceptions are logged with a warning beginning `error caught while executing async callback` and are contained so they do not crash the event loop. Higher-level `Nvim.async_call` may report the exception to its configured error callback before re-raising into this containing layer.

### Component: Transport error response type

#### Class: `pynvim.msgpack_rpc.session.ErrorResponse`

**Import Path**: `from pynvim.msgpack_rpc.session import ErrorResponse`
**Additional public forms**: `from pynvim.msgpack_rpc import ErrorResponse`; `from pynvim import ErrorResponse`

**Signature:**
```python
class ErrorResponse(BaseException): ...
```

`ErrorResponse` is the transport-level signal for request handlers that need exact control over the RPC error reply. It subclasses `BaseException`, not `Exception`. Raising `ErrorResponse(msg)` from a `Session.run(...)` request handler causes `msg` to be sent verbatim as the msgpack-rpc error value; ordinary exceptions are formatted with traceback context instead. This behavior is shared by the plugin host and legacy script-host layers when they intentionally return remote errors to Neovim.

## Core Neovim remote API

The core remote API centers on `pynvim.api.nvim.Nvim`, the high-level object that turns a msgpack-rpc session into Python methods for Neovim API requests, Ex commands, Vimscript/Lua execution, event delivery, UI attachment, thread-safe callbacks, and lifecycle control.

### Component: Public client object and construction

#### Class: `pynvim.api.nvim.Nvim`

**Import Path**: primary/canonical `from pynvim.api import Nvim`; also re-exported as `from pynvim import Nvim` and available from its implementation module as `from pynvim.api.nvim import Nvim`.

```python
class Nvim:
    @classmethod
    def from_session(cls, session: Session) -> "Nvim": ...
    @classmethod
    def from_nvim(cls, nvim: "Nvim") -> "Nvim": ...
    def __init__(
        self,
        session: Session,
        channel_id: int,
        metadata: Dict[str, Any],
        types: Dict[int, Any],
        decode: Union[bool, str] = True,
        err_cb: Optional[Callable[[str], None]] = None,
    ): ...
```

`Nvim.from_session(session)` is the normal first-construction path. It requests `nvim_get_api_info`, stores `channel_id` and API `metadata`, builds remote-handle mappings for buffers, windows, and tabpages, and configures RPC failures to raise `NvimError` with the remote error message as `args[0]`. `Nvim.from_nvim(nvim)` clones an existing client over the same session; `with_decode(decode=True)` returns another client over the same session with different decode behavior.

Important public attributes and helpers:
- `channel_id: int`: this client's Neovim channel id.
- `metadata: dict`: decoded API metadata returned by Neovim.
- `version`: a `SimpleNamespace` built from `metadata["version"]`, with at least `api_level` and, for normal Neovim versions, fields such as `major` and `minor`.
- `error`: alias for `NvimError`, so `pytest.raises(vim.error)` and `pytest.raises(NvimError)` are equivalent.
- `loop`: property exposing the underlying asyncio event loop.
- `api`, `funcs`, `lua`, `vars`, `vvars`, `options`, `buffers`, `windows`, `tabpages`, `current`, and `session` are convenience wrappers specified by adjacent API/accessor sections.
- `close() -> None` closes the underlying session. `__enter__() -> Nvim` returns `self`; `__exit__(...) -> None` calls `close()`.

### Component: Raw request contract

#### `Nvim.request`

```python
def request(self, name: str, *args: Any, **kwargs: Any) -> Any: ...
```

Sends a raw Neovim API request or notification. Positional arguments are recursively converted before sending: remote `Buffer`, `Window`, and `Tabpage` objects are serialized as msgpack extension handles. Synchronous results are recursively converted back into Python values and remote wrapper objects.

Keyword behavior:
- `decode` is consumed by `Nvim.request`; default is the instance decode mode. Truthy decode recursively decodes bytes using the configured error mode; `decode=False` suppresses that extra conversion.
- `async_=True` is forwarded to the session and sends a notification instead of a blocking request; the method returns immediately and any later remote error is not raised by this call.
- Unsupported remaining keyword arguments are rejected by the session with `ValueError("request got unsupported keyword argument(s): ...")`.

Threading contract: while the session loop is running, blocking requests are only valid on the loop thread. A blocking request from another thread schedules one error report to the configured error callback with a message beginning `Request from non-main thread.` and raises `NvimError("request from non-main thread")`. Use `pynvim.api.nvim.Nvim.async_call` for cross-thread work.

### Component: Editor commands, evaluation, Lua, and input

#### `pynvim.api.nvim.Nvim.command`
```python
def command(self, string: str, **kwargs: Any) -> None: ...
```
Executes one Ex command via `nvim_command`. Synchronous failures raise `NvimError`. Passing `async_=True` sends a notification, returns immediately, and remote failures may later arrive as an `nvim_error_event` notification.

#### `pynvim.api.nvim.Nvim.command_output`
```python
def command_output(self, string: str) -> str: ...
```
Executes one Ex command via `nvim_command_output` and returns exactly the captured output string; the wrapper does not add a trailing newline. Multi-line output uses embedded `\n`, e.g. `"foo\nbar"`. Synchronous command errors raise `NvimError`, with the remote message or stacktrace in `args[0]`.

#### `pynvim.api.nvim.Nvim.eval`
```python
def eval(self, string: str, **kwargs: Any) -> Any: ...
```
Evaluates a Vimscript expression through `nvim_eval`, returning decoded Python containers for Vimscript values. Keyword arguments follow `request()`, including `async_=True` and `decode=...`. Synchronous failures raise `NvimError`.

#### `Nvim.call` and `nvim.funcs`
```python
def call(self, name: str, *args: Any, **kwargs: Any) -> Any: ...
```
Calls a Vimscript function through `nvim_call_function`; all `*args` are sent as the function argument list. `nvim.funcs.NAME(...)` is a proxy for `nvim.call("NAME", ...)`, so `nvim.funcs.join(['a', 'b'], ',')` calls Vim's `join()`.

#### `pynvim.api.nvim.Nvim.exec_lua`
```python
def exec_lua(self, code: str, *args: Any, **kwargs: Any) -> Any: ...
```
Executes Lua through `nvim_execute_lua`. Positional Python arguments are exposed inside the Lua chunk as varargs (`...`) and are sent as a single argument-list value to the RPC method. To return a value, the Lua code must explicitly `return ...`; returned Lua tables are decoded to Python containers. With `async_=True`, no result is returned. Synchronous failures raise `NvimError`. The `nvim.lua` proxy calls this method using `return name(...)` for sync calls and `name(...)` for async calls.

#### `pynvim.api.nvim.Nvim.strwidth`
```python
def strwidth(self, string: str) -> int: ...
```
Returns Neovim's display-cell width for `string` via `nvim_strwidth`; tabs count as one cell and wide characters count according to Neovim display-width rules.

#### `pynvim.api.nvim.Nvim.chdir`
```python
def chdir(self, dir_path: str) -> None: ...
```
Changes the Python process working directory first, then changes Neovim's current directory via `nvim_set_current_dir`.

#### `pynvim.api.nvim.Nvim.input`
```python
def input(self, bytes: AnyStr) -> int: ...
```
Pushes raw input to Neovim's lowest-level input buffer via `nvim_input`. It is not deferred and returns the number of bytes actually written, which may be less than requested.

Related utility wrappers: `feedkeys(keys: str, options: str = '', escape_csi: bool = True)`, `replace_termcodes(string: str, from_part: bool = False, do_lt: bool = True, special: bool = True)`, `out_write(msg: str, **kwargs)`, `err_write(msg: str, **kwargs)`, `list_runtime_paths()`, `foreach_rtp(cb)`, and `quit(quit_command: str = 'qa!')` are thin public wrappers over the corresponding Neovim operations. `err_write` is special-cased from non-loop threads to schedule itself with `async_call` instead of raising another thread error.

### Component: Event loop, messages, and thread-safe callbacks

#### `pynvim.api.nvim.Nvim.next_message`
```python
def next_message(self) -> Optional[Any]: ...
```
Returns the next queued or newly received session message, or `None` if the loop stops before a message arrives. The returned object is tuple-like with the session message layout: notifications have `[0] == 'notification'`, `[1] == name`, `[2] == args`; requests have `[0] == 'request'`, `[1] == name`, `[2] == args`, `[3] == response`. Calling it while the session event loop is already running raises `Exception('Event loop already running')` from the session layer.

#### `pynvim.api.nvim.Nvim.run_loop`
```python
def run_loop(
    self,
    request_cb: Optional[Callable[[str, List[Any]], Any]],
    notification_cb: Optional[Callable[[str, List[Any]], Any]],
    setup_cb: Optional[Callable[[], None]] = None,
    err_cb: Optional[Callable[[str], Any]] = None,
) -> None: ...
```
Runs the event loop for inbound Neovim requests and notifications. `setup_cb`, when provided, runs before the main loop. `err_cb` defaults exactly to `sys.stderr.write` and becomes the instance error callback for later async reports.

Incoming request callbacks are called as `request_cb(name, args)` and their return value is converted back to msgpack-compatible values, including remote object handles. Notification callbacks are called as `notification_cb(name, args)`. Passing `None` for either callback is allowed when that message type is not expected; if such a message arrives, the resulting exception is handled like any other callback failure.

Callback failures are reported to `err_cb` before being re-raised. The exact prefixes are:
- `error caught in request handler '{name} {args}'\n{traceback}\n\n`
- `error caught in notification handler '{name} {args}'\n{traceback}\n\n`

#### `pynvim.api.nvim.Nvim.stop_loop`
```python
def stop_loop(self) -> None: ...
```
Stops the event loop started by `run_loop()` or by a blocking message wait.

#### `pynvim.api.nvim.Nvim.async_call`
```python
def async_call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None: ...
```
Schedules `fn(*args, **kwargs)` through the session's thread-safe callback path so it runs on the event-loop thread. This is the supported way for other threads to interact with `Nvim` objects; callbacks running on the loop thread may make normal blocking API calls.

If the scheduled callback raises, the loop is not terminated by that exception. The configured error callback receives one formatted message beginning `error caught while executing async callback:` and containing the exception representation, traceback, and the phrase `the call was requested at`.

### Component: UI attachment and event subscription

```python
def ui_attach(self, width: int, height: int, rgb: Optional[bool] = None, **kwargs: Any) -> None: ...
def ui_detach(self) -> None: ...
def ui_try_resize(self, width: int, height: int) -> None: ...
def subscribe(self, event: str) -> None: ...
def unsubscribe(self, event: str) -> None: ...
```

`ui_attach` registers the client as a remote UI with `width`, `height`, and an options dictionary built from `**kwargs`; when `rgb` is not `None`, `options['rgb']` is set to that value. After attachment, redraw notifications are delivered through the same message and loop mechanisms as other notifications. `ui_detach` unregisters the UI. `ui_try_resize` notifies Neovim that the UI size changed. `subscribe` and `unsubscribe` manage named Neovim event subscriptions; subscribed events are consumed with `next_message()` or `run_loop()`.

### Component: Highlight source allocation

#### `pynvim.api.nvim.Nvim.new_highlight_source`
```python
def new_highlight_source(self) -> int: ...
```
Returns a fresh integer highlight source id suitable for later buffer highlight operations such as `Buffer.add_highlight` or batched highlight updates. Callers provide no arguments; each successful call returns a source id allocated by Neovim for this client/buffer context.

## Remote state accessors

This layer exposes live Neovim state through Python-friendly wrappers: maps for variables and options, sequence-style collections for buffers/windows/tabpages, compatibility access through `nvim.current`, and callable proxies for Vimscript and Lua functions. All values and remote-object arguments flow through the owning `Nvim.request(...)`, so return decoding and conversion of `Remote` objects to msgpack handles follow the active `Nvim` instance’s decode mode.

### Component: Nvim-exposed state accessor attributes

`Nvim.__init__` creates the public accessor surface used by this ability:

- `nvim.vars`: a writable `pynvim.api.common.RemoteMap` for global variables.
- `nvim.vvars`: a read-only `pynvim.api.common.RemoteMap` for `v:` variables.
- `nvim.options`: a writable `pynvim.api.common.RemoteMap` for global options.
- `nvim.buffers`: a `pynvim.api.nvim.Buffers` collection indexed by buffer number.
- `nvim.windows`: a sequence-like wrapper over the current `nvim_list_wins` result.
- `nvim.tabpages`: a sequence-like wrapper over the current `nvim_list_tabpages` result.
- `nvim.current`: a `pynvim.api.nvim.Current` compatibility object.
- `nvim.funcs`: a Vimscript function proxy; attribute access such as `nvim.funcs.join(...)` returns a callable equivalent to `nvim.call('join', *args, **kwargs)`.
- `nvim.lua`: a `pynvim.api.nvim.LuaFuncs` proxy for Lua functions.

The shared sequence wrapper used for windows, tabpages, and tab-local `tabpage.windows` supports `len(...)`, integer and slice indexing, iteration, and membership checks. Each operation fetches the current remote list before applying the local Python sequence operation.

### Component: Shared remote object base

**Import Path**: `from pynvim.api.common import Remote`

#### Class: `pynvim.api.common.Remote`

Base class for handle-backed remote objects such as buffers, windows, and tabpages.

**Signature:**
```python
class Remote(ABC):
    def __init__(self, session: IRemote, code_data: Tuple[int, Any]) -> None: ...
    def request(self, name: str, *args: Any, **kwargs: Any) -> Any: ...
```

**Public state and behavior:**
- `code_data` is the immutable msgpack extension identity tuple for the remote object.
- `handle` is unpacked from `code_data[1]` and is the numeric Neovim handle exposed by subclasses.
- `api` exposes object-prefixed API calls as Python callables.
- `vars` is a writable `pynvim.api.common.RemoteMap` for object-local variables.
- `options` is a writable `pynvim.api.common.RemoteMap` for object-local options where Neovim supports setting them.
- `request(name, *args, **kwargs)` forwards to the owning `Nvim` session and prepends `self` as the first remote API argument.
- `repr(obj)` is formatted as `<ClassName(handle=...)>`, using the concrete subclass name and `handle` value.
- Equality is based on the other object having a `code_data` attribute equal to this object’s `code_data`; strict class identity is not required. Hashing uses `code_data`, so remote objects can be dictionary keys.

### Component: Remote maps for variables and options

**Import Path**: `from pynvim.api.common import RemoteMap`

#### Class: `pynvim.api.common.RemoteMap`

Dict-like wrapper for Neovim maps, including `nvim.vars`, `nvim.vvars`, `nvim.options`, and per-buffer/window/tabpage `.vars` and `.options`.

**Signature:**
```python
class RemoteMap:
    def __init__(
        self,
        obj: IRemote,
        get_method: str,
        set_method: Optional[str] = None,
        del_method: Optional[str] = None,
    ) -> None: ...
    def get(self, key: str, default: Optional[T] = None) -> Optional[T]: ...
```

**Item behavior:**
- `map[key]` fetches the value using the configured getter.
- `map[key] = value` uses the configured setter. If no setter exists, it raises `TypeError('This dict is read-only')`.
- `del map[key]` uses the configured deleter. If no deleter exists, it raises `TypeError('This dict is read-only')`.
- `key in map` returns `True` if fetching succeeds and `False` if fetching raises any exception.

**Error translation:**
- `__getitem__` and `__delitem__` translate only `NvimError` messages whose first argument starts with `Key not found:` or `Invalid option name:` into `KeyError` carrying the same message string.
- Other `NvimError` instances and other exception types propagate unchanged.
- This preserves exact `KeyError.args`, for example `("Invalid option name: 'doesnotexist'",)`.

##### `pynvim.api.common.RemoteMap.get`

`pynvim.api.common.RemoteMap.get` returns `map[key]` when present and returns `default` only when `__getitem__` raises `KeyError`. It does not suppress other errors. The default value is `None` when omitted.

### Component: Current-state compatibility accessors

**Import Path**: `from pynvim.api.nvim import Current`

#### Class: `pynvim.api.nvim.Current`

Compatibility helper exposed as `nvim.current`, mirroring the legacy `vim.current` surface.

**Signature:**
```python
class Current:
    def __init__(self, session: Nvim) -> None: ...
```

`range` is a mutable attribute initialized to `None`; the script-host compatibility layer updates it when executing range-scoped Python code.

##### `pynvim.api.nvim.Current.line`

**Signature:**
```python
@property
def line(self) -> str: ...
@line.setter
def line(self, line: str) -> None: ...
@line.deleter
def line(self) -> None: ...
```

Gets, replaces, or deletes the current line through the current-line RPC methods. Returned text is decoded according to the owning `Nvim` object’s decode mode. Deleting the last remaining line leaves Neovim’s normal single empty buffer line.

##### `pynvim.api.nvim.Current.buffer`

**Signature:**
```python
@property
def buffer(self) -> Buffer: ...
@buffer.setter
def buffer(self, buffer: Union[Buffer, int]) -> None: ...
```

Gets the current buffer or forwards a new buffer value to the current-buffer setter RPC. A `Buffer` instance is converted to its msgpack remote handle by `Nvim.request`; an integer is forwarded as-is and is accepted or rejected by Neovim’s API.

##### `pynvim.api.nvim.Current.window`

**Signature:**
```python
@property
def window(self) -> Window: ...
@window.setter
def window(self, window: Union[Window, int]) -> None: ...
```

Gets the current window or forwards a window object/handle to the current-window setter RPC. Changing the current window may also change the current tabpage when the target window belongs to another tabpage.

##### `pynvim.api.nvim.Current.tabpage`

**Signature:**
```python
@property
def tabpage(self) -> Tabpage: ...
@tabpage.setter
def tabpage(self, tabpage: Union[Tabpage, int]) -> None: ...
```

Gets the current tabpage or forwards a tabpage object/handle to the current-tabpage setter RPC. Selecting a tabpage also updates Neovim’s current window according to Neovim’s tabpage focus rules.

### Component: Buffer collection

**Import Path**: `from pynvim.api.nvim import Buffers`

#### Class: `pynvim.api.nvim.Buffers`

Collection exposed as `nvim.buffers`.

**Signature:**
```python
class Buffers:
    def __init__(self, nvim: Nvim) -> None: ...
    def __len__(self) -> int: ...
    def __getitem__(self, number: int) -> Buffer: ...
    def __contains__(self, b: Buffer) -> bool: ...
    def __iter__(self) -> Iterator[Buffer]: ...
```

**Behavior:**
- `len(nvim.buffers)` fetches the current buffer list and returns its length.
- `nvim.buffers[number]` looks up by buffer **number**, not positional index. If no fetched buffer has `b.number == number`, it raises `KeyError(number)`.
- `b in nvim.buffers` is exactly a validity check for buffer objects: it returns `isinstance(b, Buffer) and b.valid`; it does not separately scan the fetched list.
- Iteration returns an iterator over the currently fetched buffer list, preserving Neovim’s list order.

### Component: Callable wrappers for Vimscript and Lua

`nvim.funcs` is the Vimscript function wrapper. Accessing an attribute returns a callable bound to that exact function name, and calling it delegates to `nvim.call(name, *args, **kwargs)`, including forwarding keyword arguments such as `async_`.

**Import Path**: `from pynvim.api.nvim import LuaFuncs`

#### Class: `pynvim.api.nvim.LuaFuncs`

Proxy exposed as `nvim.lua` for calling Lua functions through Python attribute access.

**Signature:**
```python
class LuaFuncs:
    def __init__(self, nvim: Nvim, name: str = "") -> None: ...
    def __getattr__(self, name: str) -> "LuaFuncs": ...
    def __call__(self, *args: Any, **kwargs: Any) -> Any: ...
```

**Behavior:**
- Each `__getattr__` returns a new `pynvim.api.nvim.LuaFuncs` with dotted-name accumulation in its public `name` attribute; for example, `nvim.lua.mod.fn.name == 'mod.fn'`.
- Calling the proxy invokes the accumulated Lua function name with the provided positional arguments via `Nvim.exec_lua(...)`.
- Synchronous calls return the Lua function result after normal `Nvim.request` decoding/conversion.
- When `async_=True` is provided, the Lua function is invoked asynchronously and no result is returned; keyword arguments are forwarded unchanged to `Nvim.exec_lua(...)`.
- Passing the keyword `async` instead of `async_` raises `ValueError('"async" argument is not allowed. Use "async_" instead.')`.

## Buffer editing and highlighting

`pynvim.api.buffer.Buffer` represents a live Neovim buffer and provides Python-style line editing, buffer metadata, range views, and highlight management. Buffer objects are normally obtained from an `Nvim` instance (`nvim.current.buffer`, `nvim.buffers`, window buffers), but the class is also part of the public API.

### Component: Buffer object and sequence-style line editing

#### Class: `pynvim.api.buffer.Buffer`

**Import Path**: canonical `from pynvim.api.buffer import Buffer`; supported re-export `from pynvim.api import Buffer`

**Signature:**
```python
class Buffer(Remote):
    def __init__(self, session: Nvim, code_data: Tuple[int, Any]) -> None: ...
```

`pynvim.api.buffer.Buffer` is a handle-backed remote object. It inherits the shared remote-object behavior: `repr(buffer)` is formatted as `"<Buffer(handle=1)>"` for handle `1`; equality and hashing are based on the immutable remote `code_data`; `buffer != other` is the negation of equality. It also exposes `api`, `vars`, and `options` maps inherited from `Remote`; invalid buffer option lookup is translated to `KeyError` with messages such as `"Invalid option name: 'invalid-option'"`.

**Core sequence methods:**
```python
def __len__(self) -> int: ...
def __getitem__(self, idx: Union[int, slice]) -> Union[str, List[str]]: ...
def __setitem__(self, idx: Union[int, slice], item: Union[None, str, List[str]]) -> None: ...
def __delitem__(self, idx: Union[int, slice]) -> None: ...
def __iter__(self) -> Iterator[str]: ...
def __ne__(self, other: Any) -> bool: ...
```

**Line access contract:**
- `len(buffer)` returns the current line count.
- `buffer[i]` returns one decoded Python `str`; `buffer[i:j]` returns a `List[str]`.
- Integer indexes support negative indexing (`-1` addresses the last line). Out-of-range strict single-line access is surfaced from Neovim as an API error.
- Slice reads use omitted `start` as the first line and omitted `stop` as the end of the buffer. Slice stop is exclusive from Python’s perspective: for a three-line buffer, `buffer[1:] == ['b', 'c']`, `buffer[1:2] == ['b']`, `buffer[:-1] == ['a', 'b']`, and `buffer[-2:] == ['b', 'c']`.
- `buffer[i] = 'text'` replaces one line. `buffer[i] = None` deletes that line. Slice assignment replaces the addressed slice; assigning a single string to a slice inserts it as one line, assigning a list inserts all list elements, and assigning `None` deletes the slice.
- `del buffer[...]` is equivalent to assigning `None` for the same index or slice.
- Neovim buffers always contain at least one line: deleting or replacing the whole buffer with `None` leaves a single empty line (`['']`).
- Iteration first obtains a snapshot of all lines, then yields from that snapshot.
- Buffer line values are decoded using the client decode mode. With the default decode behavior, invalid UTF-8 bytes are preserved with surrogate escapes instead of raising; for example byte `0xff` is represented as `"\udcff"`.

### Component: Named buffer members

#### `pynvim.api.buffer.Buffer.append`

**Signature:**
```python
def append(
    self,
    lines: Union[str, bytes, List[Union[str, bytes]]],
    index: int = -1,
) -> None: ...
```

Inserts one line or multiple consecutive lines at `index`. A single `str` or `bytes` value is treated as a one-element list. For nonnegative indexes, insertion occurs before the current line at that index, so `append('b', 0)` inserts at the beginning. The default `index=-1` appends after the final line. `bytes` line input is accepted and is decoded through the normal client decoding path.

#### `pynvim.api.buffer.Buffer.mark`

**Signature:**
```python
def mark(self, name: str) -> Tuple[int, int]: ...
```

Returns the named mark position in this buffer as a Python `(row, col)` tuple of integers. Rows follow Neovim mark conventions; columns are zero-based.

#### `pynvim.api.buffer.Buffer.name`

**Signature:**
```python
@property
def name(self) -> str: ...

@name.setter
def name(self, value: str) -> None: ...
```

Gets or sets the buffer name. A new unnamed buffer reports `''`. Setting the name delegates to Neovim’s buffer-name operation and triggers the usual `BufFilePre`/`BufFilePost` autocommands.

#### `pynvim.api.buffer.Buffer.number`

**Signature:**
```python
@property
def number(self) -> int: ...
```

Returns the buffer number, which is the remote buffer handle stored on the object.

#### `pynvim.api.buffer.Buffer.valid` and related loaded state

**Signature:**
```python
@property
def valid(self) -> bool: ...

@property
def loaded(self) -> bool: ...
```

`pynvim.api.buffer.Buffer.valid` returns whether the remote buffer still exists. `loaded` returns whether the buffer is both valid and loaded.

### Component: Range-scoped buffer views

#### `pynvim.api.buffer.Buffer.range`

**Signature:**
```python
def range(self, start: int, end: int) -> Range: ...
```

Creates a live subrange view over the buffer. The `start` and `end` arguments are 1-based inclusive line numbers at the public API boundary. The returned `Range` is a supporting object, not a copy: reads and writes operate on the underlying `Buffer`.

**Minimal `Range` behavior exposed by `Buffer.range`:**
```python
def __len__(self) -> int: ...
def __getitem__(self, idx: Union[int, slice]) -> Union[str, List[str]]: ...
def __setitem__(self, idx: Union[int, slice], lines: Union[None, str, List[str]]) -> None: ...
def __iter__(self) -> Iterator[str]: ...
def append(self, lines: Union[str, bytes, List[Union[str, bytes]]], i: Optional[int] = None) -> None: ...
```

Range indexes are relative to the range start. Positive indexes beyond the range clamp to the range end; any negative index maps to the range end rather than using full Python negative-index arithmetic. Omitted slice bounds address the full range. Slice assignment treats the normalized stop as inclusive for replacement, so assigning to `buffer.range(1, 3)[1:3]` replaces the second through third lines of that range. `Range.append(lines)` inserts after the range end; `Range.append(lines, i)` inserts at the normalized relative position.

### Component: Highlight management

#### Related highlight members

```python
def add_highlight(
    self,
    hl_group: str,
    line: int,
    col_start: int = 0,
    col_end: int = -1,
    src_id: int = -1,
    async_: Optional[bool] = None,
    **kwargs: Any,
) -> int: ...

def clear_highlight(
    self,
    src_id: int,
    line_start: int = 0,
    line_end: int = -1,
    async_: Optional[bool] = None,
    **kwargs: Any,
) -> None: ...
```

`add_highlight` adds one highlight and returns the source id when the call is synchronous. Passing `src_id=0` is the allocation pattern used by `Nvim.new_highlight_source()` and defaults to synchronous execution so the new id can be returned; other `src_id` values default to asynchronous execution unless `async_` is supplied. `clear_highlight` clears highlights for a source id over a line range and defaults to asynchronous execution. Both methods accept the legacy keyword `async` through the shared compatibility behavior, but new code should use `async_`.

#### `pynvim.api.buffer.Buffer.update_highlights`

**Signature:**
```python
def update_highlights(
    self,
    src_id: int,
    hls: List[Union[Tuple[str, int], Tuple[str, int, int, int]]],
    clear_start: Optional[int] = None,
    clear_end: int = -1,
    clear: bool = False,
    async_: bool = True,
) -> None: ...
```

Batches highlight clearing and adding for a previously allocated `src_id`. The method returns `None` and defaults to asynchronous execution; pass `async_=False` for a blocking update.

**Highlight item contract:** each item is a tuple/list beginning with `(group_name, line)`. Missing trailing column values default to `col_start=0` and `col_end=-1`, so `(group_name, line)` highlights the whole line and `(group_name, line, col_start, col_end)` highlights a column range.

**Clearing contract:** existing highlights are preserved when `clear=False` and `clear_start is None`. If `clear_start` is provided, highlights for `src_id` are cleared from `clear_start` through `clear_end` before new items are added. If `clear=True` and `clear_start is None`, the method clears from line `0` through `clear_end` first; with the default `clear_end=-1`, this is the whole-buffer shorthand.

The core names for this ability are `pynvim.api.buffer.Buffer`, `pynvim.api.buffer.Buffer.append`, `pynvim.api.buffer.Buffer.mark`, `pynvim.api.buffer.Buffer.name`, `pynvim.api.buffer.Buffer.number`, `pynvim.api.buffer.Buffer.range`, `pynvim.api.buffer.Buffer.update_highlights`, and `pynvim.api.buffer.Buffer.valid`.

## Window and tabpage control

This ability represents Neovim windows and tabpages as live remote objects. Callers can inspect the buffer shown in a window, cursor and layout state, window/tabpage relationships, focused windows, numbering, validity, and tab-local window lists without treating these handles as snapshots.

### Component: Window wrappers

#### Class: `pynvim.api.window.Window`

**Import Path**: primary `from pynvim.api.window import Window`; also public re-export `from pynvim.api import Window`

```python
class Window(Remote):
    def __init__(self, session: IRemote, code_data: Tuple[int, Any]) -> None: ...
```

`pynvim.api.window.Window` is the remote wrapper for one Neovim window. Instances are normally returned by `nvim.windows`, `nvim.current.window`, `Tabpage.window`, or tabpage window sequences rather than constructed by user code.

**Inherited public identity contract:** each `Window` exposes a public `handle` attribute containing the Neovim window handle. `repr(window)` is exactly `"<Window(handle=<handle_repr>)>"`, for example `"<Window(handle=1000)>"`. Equality and hashing use the same remote identity, so two wrappers for the same remote window compare equal and can be used as dictionary keys.

**Properties and methods relevant to this ability:**

- **`pynvim.api.window.Window.buffer`**
  ```python
  @property
  def buffer(self) -> Buffer: ...
  ```
  Returns the `Buffer` currently displayed by this window. The returned buffer is live and compares equal to `nvim.current.buffer` when this window is current.

- **`pynvim.api.window.Window.cursor`**
  ```python
  @property
  def cursor(self) -> Tuple[int, int]: ...
  @cursor.setter
  def cursor(self, pos: Tuple[int, int]) -> None: ...
  ```
  Gets or sets the cursor position as `(row, col)`, with 1-based rows and 0-based columns. The getter returns a Python tuple even if the RPC layer returns a list. The setter forwards the position to Neovim without local clamping or normalization; invalid positions propagate the session’s `NvimError`/`vim.error`. Setting `(-1, -1)` raises an error whose args are exactly `('Cursor position outside buffer',)`.

- **`pynvim.api.window.Window.height`**
  ```python
  @property
  def height(self) -> int: ...
  @height.setter
  def height(self, height: int) -> None: ...
  ```
  Gets or sets the window height in rows. Reads reflect the current layout; assigning a valid row count resizes the window so a subsequent read returns the updated height.

- **`pynvim.api.window.Window.width`**
  ```python
  @property
  def width(self) -> int: ...
  @width.setter
  def width(self, width: int) -> None: ...
  ```
  Gets or sets the window width in display cells/columns. Reads reflect splits and vertical splits; assigning a valid width is reflected by later reads.

- **`row` and `col`**
  ```python
  @property
  def row(self) -> int: ...
  @property
  def col(self) -> int: ...
  ```
  Read-only 0-indexed on-screen position of the window in display cells. Both values come from the current Neovim window-position tuple. After ordinary splits, the top-left window reports `(row, col) == (0, 0)`; vertical split positions are approximately half the previous width, and horizontal split positions approximately half the previous height, subject to Neovim layout rounding.

- **`tabpage`**
  ```python
  @property
  def tabpage(self) -> Tabpage: ...
  ```
  Returns the containing `Tabpage` handle for this window. Windows in different tabs compare against the corresponding entries of `nvim.tabpages`.

- **`pynvim.api.window.Window.valid`**
  ```python
  @property
  def valid(self) -> bool: ...
  ```
  Returns whether the remote window still exists. A saved window object remains queryable for validity after the window is closed; the value changes from `True` to `False` after deletion/`:q`.

- **`pynvim.api.window.Window.number`**
  ```python
  @property
  def number(self) -> int: ...
  ```
  Returns Neovim’s current window number for this window. Opening bottom splits increases the current window number relative to the previous current window.

`Window` also inherits `vars` and `options` maps from the shared remote wrapper. Window-local options remain local to that window; invalid option lookups are surfaced as `KeyError`, including the message `"Invalid option name: 'doesnotexist'"` for that invalid key.

### Component: Tabpage wrappers

#### Class: `pynvim.api.tabpage.Tabpage`

**Import Path**: primary `from pynvim.api.tabpage import Tabpage`; also public re-export `from pynvim.api import Tabpage`

```python
class Tabpage(Remote):
    def __init__(self, session: Nvim, code_data: Tuple[int, Any]) -> None: ...
```

`pynvim.api.tabpage.Tabpage` is the remote wrapper for one Neovim tabpage. Instances are normally returned by `nvim.tabpages`, `nvim.current.tabpage`, or `Window.tabpage`.

**Inherited public identity contract:** each `Tabpage` exposes a public `handle` attribute. `repr(tabpage)` is exactly `"<Tabpage(handle=<handle_repr>)>"`, for example `"<Tabpage(handle=1)>"`. Equality and hashing follow the same remote identity rules as `Window`.

**Properties and attributes relevant to this ability:**

- **`window`**
  ```python
  @property
  def window(self) -> Window: ...
  ```
  Returns the window currently focused within this tabpage. If focus changes between windows in the same tab, this property reflects the new focused window. Setting `nvim.current.tabpage` to a tabpage makes Neovim’s current window become that tabpage’s focused window.

- **`windows`**
  ```python
  windows: RemoteSequence[Window]
  ```
  A tab-local sequence of `Window` objects. It behaves like the shared remote sequence abstraction: `len(...)`, integer indexing, slicing, iteration, and membership operate on the current remote list when called rather than on a construction-time snapshot. Iterating a tabpage’s `windows` returns the windows belonging to that tab in Neovim’s order.

- **`pynvim.api.tabpage.Tabpage.valid`**
  ```python
  @property
  def valid(self) -> bool: ...
  ```
  Returns whether the tabpage still exists. A previously saved tabpage object remains queryable and reports `False` after the tabpage is closed.

- **`pynvim.api.tabpage.Tabpage.number`**
  ```python
  @property
  def number(self) -> int: ...
  ```
  Returns Neovim’s tabpage number for this tabpage. Creating successive new tabpages increases the current tabpage number by one each time.

`Tabpage` also inherits `vars` and `options` maps from the shared remote wrapper, so tab-local variables are accessed through `tabpage.vars` with the same mapping behavior as other remote variable maps.

### Component: Relationship and collection behavior

`Window` and `Tabpage` objects are live remote handles. Keeping a reference does not freeze its layout data; properties such as `buffer`, `cursor`, `height`, `width`, `row`, `col`, `tabpage`, `window`, `windows`, `number`, and `valid` query current Neovim state through the owning session.

Top-level collections such as `nvim.windows` and `nvim.tabpages`, and tab-local `Tabpage.windows`, follow the remote-sequence contract: sequence operations fetch the current list, so splits, closes, and tab changes are reflected by later reads. Window-to-tabpage and tabpage-to-focused-window relationships are consistent: a window exposes its containing tabpage, a tabpage exposes its focused window, and changing the current window may also change the current tabpage when the target window belongs to another tab.

## Remote plugin declaration

This ability provides the decorator-based declaration layer for Python remote plugins. Decorators attach `_nvim_*` metadata to functions, methods, and plugin classes; the plugin host later reads that metadata to register RPC handlers and build Neovim remote-plugin specs.

### Component: Public decorator surface

The canonical implementation module is `pynvim.plugin.decorators`. Decorators are also re-exported by `pynvim.plugin` and by the top-level `pynvim` package for plugin author use, e.g. `import pynvim; @pynvim.command(...)`.

Public decorator names exported by these package surfaces are: `plugin`, `rpc_export`, `command`, `autocmd`, `function`, `shutdown_hook`, `decode`, and `encoding`.

The dotted name `pynvim.plugin.decorators.command.dec` is not a supported public import path or attribute. `command` returns an internal decorator callable, but `pynvim.plugin.decorators` is a module, not a `command` package, and the returned callable is not exported as `dec`.

### Component: Command declaration

**Import Path**: `from pynvim.plugin.decorators import command`
**Additional public forms**: `from pynvim.plugin import command`; `import pynvim` then `pynvim.command(...)`

#### Function: `pynvim.plugin.decorators.command`

**Signature:**
```python
def command(
    name: str,
    nargs: Union[str, int] = 0,
    complete: Optional[str] = None,
    range: Optional[Union[str, int]] = None,
    count: Optional[int] = None,
    bang: bool = False,
    register: bool = False,
    sync: bool = False,
    allow_nested: bool = False,
    eval: Optional[str] = None,
) -> Callable[[F], F]: ...
```

`command(...)` returns a decorator. Applying that decorator mutates the original function object and returns the same object; it must not replace the function with a wrapper.

The decorated function receives these metadata attributes:
- `_nvim_rpc_method_name = "command:{name}"`
- `_nvim_rpc_sync = sync`
- `_nvim_bind = True`
- `_nvim_prefix_plugin_path = True`
- `_nvim_rpc_spec = {"type": "command", "name": name, "sync": spec_sync, "opts": opts}`

`spec_sync` is `"urgent"` only when `sync` is `False` and `allow_nested` is `True`; otherwise it is the boolean value of `sync`. Thus `allow_nested` has no effect for synchronous handlers.

Command option emission rules are part of the manifest contract:
- If `range is not None`, emit `opts["range"]`; the value is `""` when `range is True`, otherwise `str(range)`. This includes `range=""`, which remains `""`.
- Emit `opts["count"] = count` only when `range is None` and `count is not None`. `count=0` is included.
- Emit `opts["bang"] = ""` only when `bang` is true.
- Emit `opts["register"] = ""` only when `register` is true.
- Emit `opts["nargs"] = nargs` only when `nargs` is truthy.
- Emit `opts["complete"] = complete` only when `complete` is truthy.
- Emit `opts["eval"] = eval` only when `eval` is truthy.

### Component: Other declaration decorators

These decorators follow the same identity-preserving rule: the returned decorator marks the original function/class and returns that same object.

```python
def plugin(cls: T) -> T: ...
```
Marks a class with `_nvim_plugin = True`. For members of the class that already have `_nvim_bind`, it changes `_nvim_bind` to `False`, because plugin classes are instantiated with an `nvim` object and decorated methods should not receive another injected `nvim` argument.

```python
def rpc_export(rpc_method_name: str, sync: bool = False) -> Callable[[F], F]: ...
```
Declares a raw msgpack-rpc handler. It sets `_nvim_rpc_method_name = rpc_method_name`, `_nvim_rpc_sync = sync`, `_nvim_bind = True`, and `_nvim_prefix_plugin_path = False`. It does not create `_nvim_rpc_spec`, so it does not contribute a remote-plugin manifest entry.

```python
def autocmd(
    name: str,
    pattern: str = "*",
    sync: bool = False,
    allow_nested: bool = False,
    eval: Optional[str] = None,
) -> Callable[[F], F]: ...
```
Declares an autocommand handler with `_nvim_rpc_method_name = "autocmd:{name}:{pattern}"`, `_nvim_rpc_sync = sync`, `_nvim_bind = True`, and `_nvim_prefix_plugin_path = True`. Its spec is `{"type": "autocmd", "name": name, "sync": spec_sync, "opts": opts}` where `opts` always contains `{"pattern": pattern}` and also contains `"eval"` when `eval` is truthy. `spec_sync` follows the same `allow_nested` rule as `command`.

```python
def function(
    name: str,
    range: Union[bool, str, int] = False,
    sync: bool = False,
    allow_nested: bool = False,
    eval: Optional[str] = None,
) -> Callable[[F], F]: ...
```
Declares a Vim function handler with `_nvim_rpc_method_name = "function:{name}"`, `_nvim_rpc_sync = sync`, `_nvim_bind = True`, and `_nvim_prefix_plugin_path = True`. Its spec is `{"type": "function", "name": name, "sync": spec_sync, "opts": opts}`. `opts["range"]` is emitted only when `range` is truthy; `True` becomes `""`, and other truthy values become `str(range)`. `opts["eval"]` is emitted when `eval` is truthy. `spec_sync` follows the same `allow_nested` rule as `command`.

```python
def shutdown_hook(f: F) -> F: ...
```
Marks a callable with `_nvim_shutdown_hook = True` and `_nvim_bind = True`. The hook is invoked by the host during plugin unload/shutdown rather than being registered as a normal RPC method.

```python
def decode(mode: str = unicode_errors_default) -> Callable[[F], F]: ...
def encoding(encoding: Union[bool, str] = True) -> Callable[[F], F]: ...
```
`decode` stores the supplied mode on `_nvim_decode`; the default mode is `"surrogateescape"`. `encoding` is deprecated; it stores `_nvim_decode = encoding`, except that any string argument is coerced to `True` before storage.

### Component: Host interoperability contract

The host treats `_nvim_rpc_sync=True` handlers as request handlers and false-valued handlers as notification handlers. For command, autocommand, and function declarations, `_nvim_prefix_plugin_path=True` means the registered RPC method name is prefixed with the plugin path; `rpc_export` uses its method name directly.

If `_nvim_rpc_spec` is present, the host collects it for the plugin path and returns it from the remote-plugin spec request. Decode configuration is resolved with function-level `_nvim_decode` first, then class-level `_nvim_decode`, then the host default. When `_nvim_bind` is true, the host injects an appropriately configured `Nvim` instance as the first call argument; plugin-class methods have `_nvim_bind=False` after `@plugin` processing and use the instance created with `__init__(nvim)` instead.

## Plugin host loading and dispatch

The plugin host is the runtime side of Python remote plugins: it imports registered plugin modules, turns decorator metadata into request/notification handlers and manifest specs, dispatches incoming msgpack-rpc calls, reports load/runtime failures back to Neovim, and unloads plugin-owned handlers during shutdown.

### Component: Public host surface and built-in methods

**Import Path**: `from pynvim.plugin.host import Host` (canonical). Public re-export forms are also supported as `from pynvim.plugin import Host` and `import pynvim; pynvim.Host`.

#### Class: `pynvim.plugin.host.Host`

**Signature:**
```python
class Host:
    def __init__(self, nvim: Nvim) -> None: ...
```

`pynvim.plugin.host.Host` owns all plugin-host state for one `Nvim` connection.

On construction it initializes:
- `self.nvim` to the provided `Nvim`.
- `self._specs = {}`, `self._loaded = {}`, and `self._load_errors = {}`.
- `self._decode_default = True`.
- `self._request_handlers` with exactly these built-in entries:
  - `'poll'`: callable returning `'ok'`.
  - `'specs'`: `self._on_specs_request`.
  - `'shutdown'`: `self.shutdown`.
- `self._notification_handlers` with exactly one built-in entry:
  - `'nvim_error_event'`: `pynvim.plugin.host.Host._on_error_event` bound to the host instance.

**Import Path**: `from pynvim.plugin.host import host_method_spec`

`host_method_spec` is a module-level constant used to advertise the host’s built-in request methods:
```python
host_method_spec == {"poll": {}, "specs": {"nargs": 1}, "shutdown": {}}
```
`Host.__init__` seeds `_request_handlers` with the same keys as this constant.

#### Lifecycle methods

```python
def start(self, plugins) -> None: ...
def shutdown(self) -> None: ...
```

`start(plugins)` delegates event-loop ownership to `self.nvim.run_loop`, wiring callbacks as request handler `self._on_request`, notification handler `self._on_notification`, setup callback `lambda: self._load(plugins)`, and `err_cb=self._on_async_err`. It has no explicit return value.

`shutdown()` unloads plugin handlers through `_unload()` and then calls `self.nvim.stop_loop()`.

### Component: Loading plugins and registering handlers

#### Method: `pynvim.plugin.host.Host._load`

**Signature:**
```python
def _load(self, plugins: Sequence[str]) -> None: ...
```

`pynvim.plugin.host.Host._load` processes each registered plugin path, records manifest specs, registers dispatch handlers, and updates Neovim client info as a host. It must also work for an empty plugin list: `_load([])` still sets host client info, changes the Neovim channel client type to `'host'`, and assigns `self.name` from the advertised client name.

**Path and import contract:**
- Every plugin path is normalized with OS path normalization and then represented with POSIX separators. This normalized path is the shared key for `_loaded`, `_specs`, and `_load_errors`.
- Duplicate normalized paths already present in `_loaded` are skipped and logged with the warning text `'{path} is already loaded'`.
- The special path exactly equal to `'script_host.py'` uses the built-in legacy script-host module and sets a script-host flag.
- Other paths are imported by stripping a `.py` suffix when present, splitting into import base directory and module/package name, appending the base directory to `sys.path`, and importing by the module/package name. This supports both file plugins such as `name.py` and package-directory plugins such as `pkg/` or `pkg`.

**Successful load state:**
- Decorated module-level functions and decorated plugin classes are discovered from the imported module.
- If no handlers are exported, the host logs `'{path} exports no handlers'` and does not create `_loaded[path]`.
- A successfully loaded plugin stores:
  ```python
  self._loaded[path] == {'handlers': handlers, 'module': imported_module}
  ```
  where `handlers` is the list of registered wrapper callables for that plugin.
- Manifest specs collected from decorated handlers are stored in `self._specs[path]` when any specs exist.

**Failure state:**
- Any exception during import or discovery prevents `_loaded[path]` from being created and stores a formatted string in `_load_errors[path]` beginning exactly:
  ```text
  Encountered {ExceptionType} loading plugin at {path}: {exception}
  ```
  followed by traceback text.

**Client-info update:**
- After all paths are processed, the host advertises itself to Neovim as type `'host'` with `host_method_spec`.
- The host kind is `'script-host'` only when the original plugin list has length `1` and the script-host special path was processed; otherwise it is `'rplugin-host'`.
- `self.name` is assigned to the advertised client name and is later used in async error messages.

**Plugin-class timing:**
- Classes marked by the plugin decorator are not instantiated during `_load` discovery. Their class handlers are first registered as delayed placeholders.
- On the first invocation of one of those class handlers, the placeholders for that class are removed, the plugin class is instantiated with a decode-configured `Nvim`, instance methods are discovered and registered, and the original call is dispatched to the newly registered instance method.
- Because the plugin class decorator disables extra `_nvim_bind` injection for its methods, instance methods receive `self` normally and do not receive an additional `Nvim` argument.

### Component: Dispatch, binding, and errors

```python
def _on_request(self, name: str, args: Sequence[Any]) -> Any: ...
def _on_notification(self, name: str, args: Sequence[Any]) -> None: ...
```

Incoming method names are byte-decoded before lookup. Requests dispatch through `_request_handlers`; notifications dispatch through `_notification_handlers`.

If no request handler exists, `_on_request` raises `pynvim.msgpack_rpc.ErrorResponse` with:
```text
no request handler registered for "{name}"
```
If no notification handler exists, `_on_notification` reports asynchronously through `self.nvim.err_write(..., async_=True)` via the host error sink and returns without raising; the base message is:
```text
no notification handler registered for "{name}"
```
For missing names of the form `{plugin_path}:...:...`, if `_load_errors[plugin_path]` exists, the stored loader error is appended after a newline.

Handler registration rejects collisions instead of overwriting existing handlers:
- Duplicate sync/request handler: raises `Exception('Request handler for "{method}" is already registered')`.
- Duplicate async/notification handler: raises `Exception('Notification handler for "{method}" is already registered')`.

The host consumes decorator metadata as follows:
- `_nvim_rpc_sync` chooses request vs notification registration.
- `_nvim_prefix_plugin_path` prefixes the registered method name with the normalized plugin path; raw RPC exports are not prefixed unless their metadata requests it.
- `_nvim_rpc_spec`, when present, is collected into the manifest specs for that plugin path.
- `_nvim_decode` precedence is function-level value, then object/class-level value, then `self._decode_default`. When enabled, incoming arguments are recursively byte-decoded before calling the handler.
- `_nvim_bind` controls whether a configured `Nvim` instance is prepended to the handler arguments. This applies to bound module-level exports; plugin-class methods normally rely on the instance created with `Nvim` in the class constructor.

Exceptions from sync handlers are converted to `ErrorResponse` messages beginning `error caught in request handler`. Exceptions from async handlers are reported asynchronously with messages beginning `error caught in async handler`.

### Component: Async Neovim error events

#### Method: `pynvim.plugin.host.Host._on_error_event`

**Signature:**
```python
def _on_error_event(self, kind: Any, msg: Union[str, bytes]) -> str: ...
```

`pynvim.plugin.host.Host._on_error_event` handles Neovim’s `nvim_error_event` notification for failures caused by async API calls. `kind` is accepted and ignored. `msg` may be `str` or `bytes`; bytes are decoded using the package’s normal byte-decoding helper.

The method always formats:
```text
{self.name}: Async request caused an error:
{decoded_msg}
```
with a trailing newline, calls `self.nvim.err_write(formatted_message, async_=True)`, and returns the same formatted string. After normal rplugin-host initialization, an error message `boom` is formatted as:
```text
rplugin-host: Async request caused an error:
boom
```

### Component: Specs lookup and unloading

`_on_specs_request(path)` byte-decodes and normalizes `path` with the same key rule used by `_load`. If a load error exists for that path, it writes the stored load-error text plus a newline to `self.nvim.out_write(...)`. It returns `self._specs.get(path, 0)`, so unknown paths or plugins without specs return `0`.

`_unload()` iterates loaded plugin handlers. Handlers marked with `_nvim_shutdown_hook` are invoked; other handlers are removed from the request or notification registry according to `_nvim_rpc_sync`. Afterward `_specs` and `_loaded` are reset to empty dictionaries. `_load_errors` is intentionally retained so later specs lookups can still report previous load failures.

## Legacy script host emulation

`pynvim` provides a legacy script host for Vim-style `:python3`, `:pyfile`, `:pydo`, and `pyeval()` integrations. The direct entry point is `pynvim.plugin.script_host.ScriptHost`, which installs the legacy `vim` object, runs script code in a persistent `__main__` namespace, redirects Python streams through Neovim, tracks directory changes, and enables runtimepath-based Python imports.

### Component: Script host lifecycle and environment

#### Class: `pynvim.plugin.script_host.ScriptHost`

**Import Path**: `from pynvim.plugin.script_host import ScriptHost`

**Signature:**
```python
class ScriptHost:
    def __init__(self, nvim: Nvim) -> None: ...
    def setup(self, nvim: Nvim) -> None: ...
    def teardown(self) -> None: ...
```

**Role and host integration:**
`ScriptHost` is a plugin class used for the built-in legacy script provider. When the plugin host is loaded with only the plugin path string `"script_host.py"`, it loads this built-in plugin module and reports the client kind as `"script-host"` instead of the normal remote-plugin host kind.

**Constructor/setup contract:**
Constructing `ScriptHost(nvim)` immediately calls `setup(nvim)` and mutates process-wide Python state. After construction:

- `self.nvim is nvim`.
- `self.module` is a persistent `ModuleType('__main__')` used as the globals namespace for all executed legacy code.
- `nvim.script_context is self.module`.
- `self.module.__dict__` already contains `sys` and `vim`.
- `self.legacy_vim` is the installed legacy `vim` compatibility object, and `self.module.__dict__['vim'] is self.legacy_vim`.
- `sys.modules['vim']` is set to the same legacy `vim` compatibility object.
- `self.hook` is appended to `sys.path_hooks`.
- `nvim.VIM_SPECIAL_PATH` is set to the sentinel string `'_vim_path_'`, and that sentinel is appended to `sys.path`.
- `self.saved_stdout` and `self.saved_stderr` store the previous global streams.
- `sys.stdout.write(data)` forwards `data` to `nvim.out_write(data)`, and `sys.stderr.write(data)` forwards `data` to `nvim.err_write(data)`.
- A `DirChanged` autocommand is registered to notify `python_chdir`, and an initial async `python_chdir` notification is sent with Neovim’s current working directory.

The constructor does not wrap failures in a custom exception; failures from setup, stream/path mutation, or the Neovim commands propagate normally.

#### Method: `pynvim.plugin.script_host.ScriptHost.teardown`

**Signature:**
```python
def teardown(self) -> None: ...
```

**Behavior:**
`pynvim.plugin.script_host.ScriptHost.teardown` is the cleanup counterpart for manual `ScriptHost(nvim)` construction. It restores only the global state that `setup()` records for cleanup:

- removes `self.nvim.VIM_SPECIAL_PATH` from `sys.path`;
- removes `self.hook` from `sys.path_hooks`;
- restores `sys.stdout` to `self.saved_stdout`;
- restores `sys.stderr` to `self.saved_stderr`.

The removals use normal list removal semantics, so repeated teardown or teardown after external mutation is not guaranteed to be idempotent and may raise `ValueError` if the sentinel path or hook is no longer present. `teardown()` does not remove `sys.modules['vim']`, does not clear `nvim.script_context`, and does not promise to undo every attribute set on `nvim`.

### Component: Legacy RPC commands

`ScriptHost` exposes its legacy operations as RPC handlers. The method names below are part of the class behavior, but callers normally reach them through Neovim’s provider commands.

```python
def python_execute(self, script: str, range_start: int, range_stop: int) -> None: ...
def python_execute_file(self, file_path: str, range_start: int, range_stop: int) -> None: ...
def python_do_range(self, start: int, stop: int, code: str) -> None: ...
def python_eval(self, expr: str) -> Any: ...
def python_chdir(self, cwd: str) -> None: ...
```

**Shared range behavior:**
Before `python_execute`, `python_execute_file`, and `python_do_range` run user code, the installed legacy `vim.current.range` is updated to `vim.current.buffer.range(start, stop)` using the same 1-based endpoints supplied by the RPC call.

**`python_execute(script, range_start, range_stop)`:**
Executes `script` in `self.module.__dict__`, so variables and imports persist across calls. If `script.startswith('=')`, it implements expression form (`:py=`/`:python3 =...`) by evaluating `script[1:]` through `python_eval()` and then calling Python `print(...)` on the result; because stdout is redirected, the printed text is sent through `nvim.out_write(...)`, and `print` adds its normal newline. Execution/evaluation failures are raised as `pynvim.msgpack_rpc.ErrorResponse` with a formatted traceback payload whose wrapper frame is skipped.

**`python_execute_file(file_path, range_start, range_stop)`:**
Reads `file_path` as bytes, compiles it with the filename as the code origin, and executes the compiled code in the same persistent module globals. Exceptions raised while executing the compiled code are wrapped as `pynvim.msgpack_rpc.ErrorResponse` with a formatted traceback payload. File-opening errors and compile-time errors are not explicitly wrapped by this method before they propagate.

**`python_do_range(start, stop, code)`:**
Implements `:pydo` over the inclusive 1-based line range. For each line, the generated transformation is called with `(line, linenr)`, where `linenr` is the 1-based buffer line number. Return handling is strict:

- `None` leaves that line unchanged;
- `str` replaces that line with the returned string;
- any other type raises a raw `TypeError` with message `pydo should return a string or None, found {TypeName} instead`.

This method does not wrap its failures in `ErrorResponse`; syntax errors while preparing the transformation, callback exceptions, buffer API errors, and the invalid-return `TypeError` propagate as ordinary exceptions from the method. Temporary transformation state is cleaned up after normal completion; no cleanup guarantee is made for exceptional exits.

**`python_eval(expr)`:**
Evaluates `expr` in `self.module.__dict__` and returns the Python result directly. Evaluation failures are raised as `pynvim.msgpack_rpc.ErrorResponse` with a formatted traceback payload.

**`python_chdir(cwd)`:**
Updates the Python process working directory with `os.chdir(cwd)`. This is the receiver for the directory-change notifications registered during construction.

### Component: Legacy `vim` compatibility and imports

The installed `vim` object is an `Nvim`-compatible wrapper sharing the same underlying session as the supplied `nvim`. It preserves the standard current-buffer/window/range accessors from the main `Nvim` API and overrides `eval(expr)` to request `vim_eval` and recursively convert numeric `int` and `float` values to strings, matching legacy Vim Python behavior.

The script host also installs runtimepath import support. While the sentinel `nvim.VIM_SPECIAL_PATH` entry is present on `sys.path`, Python import resolution can find modules located in existing `pythonx` and `python3` subdirectories beneath each path returned by `nvim.list_runtime_paths()`, searched in runtimepath order with `pythonx` before `python3` for each runtime directory. This allows legacy scripts to import runtime Python modules without manually editing `sys.path`.

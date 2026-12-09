Implement the Python repository from scratch in `/workspace/blockbuster` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`blockbuster` is a Python library for catching synchronous operations that would block an `asyncio` event loop. Its main use case is test-time enforcement: you activate BlockBuster around an async test run, and common blocking calls such as file I/O, socket operations, `time.sleep`, SQLite access, lock acquisition, or `input()` are turned into `BlockingError` exceptions when they occur inside a running event loop.

The repository is centered on a small Python API rather than a CLI or service. Users primarily interact with the `BlockBuster` manager class, the `blockbuster_ctx()` context manager, and the `BlockBusterFunction` extension point for adding or tuning rules. Internally, the package works by monkey-patching selected standard-library functions and methods, then checking call context before allowing the original operation to proceed. Detection can be scoped to specific packages or files, with exclusions and allowlists for known-safe call sites.

Major workflows include:
- **Activate blocking detection for tests or bounded runs** using `BlockBuster.activate()` / `deactivate()` or `blockbuster_ctx()`.
- **Focus checks on application code** by limiting scanned modules and excluding submodules that should not define the detection boundary.
- **Customize enforcement** by allowing specific filename/function combinations, using argument-based predicates, or disabling individual built-in rules.
- **Extend the rule set** by registering additional `BlockBusterFunction` wrappers for project-specific or third-party blocking APIs.

In practice, `blockbuster` is best understood as a guardrail for asyncio-based codebases: it helps teams surface accidental blocking behavior early, especially in automated tests.

## Event-loop blocking detection

Blockbuster detects selected synchronous calls that would block an `asyncio` event loop. A wrapped operation is allowed outside a running event loop, but inside a running loop it raises `BlockingError` unless the call is explicitly allowed by the rule’s predicate, stack allowlist, or scan scope.

### Component: Public detection primitives

**Import Path**: `from blockbuster import BlockingError`

#### Class: `BlockingError`

```python
class BlockingError(Exception):
    def __init__(self, func: str) -> None: ...
```

`BlockingError(func)` formats its exception message exactly as `Blocking call to {func}`. Built-in rules therefore surface messages such as `Blocking call to time.sleep`, `Blocking call to socket.socket.connect`, `Blocking call to io.TextIOWrapper.write`, and `Blocking call to builtins.input`. The lock-acquire rules are a notable case: although they are registered under `threading.Lock.acquire` / `threading.Lock.acquire_lock`, the raised message for a blocking held-lock acquisition contains `Blocking call to lock.acquire`.

**Import Path**: `from blockbuster import BlockBusterFunction`

#### Class: `BlockBusterFunction`

```python
class BlockBusterFunction:
    def __init__(
        self,
        module: ModuleType | type | None,
        func_name: str,
        *,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        excluded_modules: list[str | ModuleType] | None = None,
        can_block_functions: list[tuple[str, Iterable[str]]] | None = None,
        can_block_predicate: Callable[..., bool] = lambda *_, **__: False,
    ) -> None: ...
```

Represents one patchable blocking-call rule. When `module` is provided, `func_name` is the attribute on that module or type. When `module is None`, `func_name` must be a dotted path such as `"time.sleep"` or `"socket.socket.send"`; the first token is imported and the remaining tokens are resolved as attributes until the owning object and final function name are found.

**Raises**:
- `ValueError("module is required if func_name does not contain '.'")` if `module is None` and `func_name` has no dot.

**Public attributes relevant to detection**:
- `can_block_functions`: mutable `list[tuple[str, Iterable[str]]]`; callers may append allowlist entries directly.
- `can_block_predicate`: callable evaluated with the wrapped call’s `*args, **kwargs`.
- `original_func`: captured target callable, or `None` if the target attribute is absent.
- `full_name`: name used in `BlockingError` messages for the rule.
- `activated`: boolean activation state.

**Methods**:
```python
def activate(self) -> BlockBusterFunction: ...
def deactivate(self) -> BlockBusterFunction: ...
def can_block_in(self, filename: str, functions: str | Iterable[str]) -> BlockBusterFunction: ...
```

`activate()` installs the checker and returns `self`. If `original_func is None` or the rule is already active, it is a no-op and still returns `self`. `deactivate()` restores the original callable and returns `self`; if the rule has no target or is not active, it is also a no-op. `can_block_in(...)` appends a stack allowlist entry and returns `self`; a single function name string is normalized to a one-element set.

### Component: Runtime blocking decision

For each activated `BlockBusterFunction`, the wrapped call follows this observable precedence:

1. If an internal context-local reentrancy guard is set, call the original function.
2. If `asyncio.get_running_loop()` reports that no event loop is running, call the original function.
3. If `can_block_predicate(*args, **kwargs)` returns `True`, call the original function.
4. If any current stack frame matches a configured allowlist entry, call the original function. A stack allowlist entry matches when the frame filename ends with the configured `filename` and the frame’s function name is in the configured function collection.
5. If no scanned module scope was configured, raise `BlockingError(full_name)`. If a scan scope was configured, raise only when at least one non-excluded stack frame belongs to that resolved module path; otherwise call the original function.

`scanned_modules` accepts `None`, a module name, a module object, or a list of names/objects. `excluded_modules` accepts a list of module names/objects and removes those paths from being counted as scanned frames; it is not a general “blocking is allowed here” switch.

### Component: Built-in detection registry

**Import Path**: `from blockbuster import BlockBuster`

#### Class: `BlockBuster`

```python
class BlockBuster:
    def __init__(
        self,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        *,
        excluded_modules: list[str | ModuleType] | None = None,
    ) -> None: ...

    def activate(self) -> None: ...
    def deactivate(self) -> None: ...
```

`BlockBuster` builds the default rule set during `__init__`. Its public `functions` attribute is a directly mutable `dict[str, BlockBusterFunction]`, keyed by fully qualified rule names such as `"time.sleep"`, `"os.stat"`, `"socket.socket.connect"`, and `"builtins.input"`. `activate()` activates every value in `functions`; `deactivate()` deactivates every value.

The shipped observable rule set includes:
- Time: `time.sleep`.
- OS: `os.getcwd`, `os.statvfs`, `os.sendfile`, `os.rename`, `os.remove`, `os.unlink`, `os.mkdir`, `os.rmdir`, `os.link`, `os.symlink`, `os.readlink`, `os.listdir`, `os.scandir`, `os.access`, `os.stat`, `os.replace`, `os.read`, `os.write`.
- OS path: `os.path.ismount`, `os.path.samestat`, `os.path.sameopenfile`, `os.path.islink`, `os.path.abspath`.
- File I/O: `io.BufferedReader.read`, `io.BufferedWriter.write`, `io.BufferedRandom.read`, `io.BufferedRandom.write`, `io.TextIOWrapper.read`, `io.TextIOWrapper.write`.
- Sockets: `socket.socket.connect`, `accept`, `send`, `sendall`, `sendto`, `recv`, `recv_into`, `recvfrom`, `recvfrom_into`, `recvmsg`.
- SSL sockets: `ssl.SSLSocket.write`, `send`, `read`, `recv`.
- SQLite: `sqlite3.Cursor.execute`, `executemany`, `executescript`, `fetchone`, `fetchmany`, `fetchall`; `sqlite3.Connection.execute`, `executemany`, `executescript`, `commit`, `rollback`.
- Thread locks: `threading.Lock.acquire`, `threading.Lock.acquire_lock`.
- Builtins: `builtins.input`.

Higher-level standard-library helpers that route through patched lower-level calls are also detected. For example, `os.renames`, `os.makedirs`, `os.removedirs`, `os.path.exists`, `isfile`, `isdir`, `getsize`, `getmtime`, `getatime`, `getctime`, and `samefile` raise through the relevant `os.stat` or `os.rmdir` rule when called in a monitored async context.

Some built-in rules intentionally allow cases that should not block the event loop: socket and SSL calls are allowed when `sock.getblocking() is False`; `os.read` and `os.write` are allowed for non-blocking file descriptors when `os.get_blocking(fd)` exists and returns `False`; lock acquisition is allowed for `blocking=False`, `timeout == 0`, or an unlocked lock. File writes are allowed for stdout/stderr, current standard streams, TTYs, and streams without a usable `fileno()`; file reads allow non-file-like objects that raise `io.UnsupportedOperation` from `fileno()` and are not TTYs. Normal module import/reload paths, thread startup, debugger-related calls, and selected asyncio internals should not spuriously raise.

### Component: Context-managed activation entry point

**Import Path**: `from blockbuster import blockbuster_ctx`

```python
def blockbuster_ctx(
    scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
    *,
    excluded_modules: list[str | ModuleType] | None = None,
) -> Iterator[BlockBuster]: ...
```

Creates a `BlockBuster`, activates its detection rules for the `with` block, yields the active instance, and deactivates all rules when the block exits. It accepts the same scan-scope arguments as `BlockBuster` and is the public convenience entry point for bounded event-loop blocking detection.

## Activation and lifecycle control

Activation is the lifecycle layer that turns Blockbuster’s configured blocking-call rules into global monkey patches for the current Python interpreter, then restores the original callables when deactivated. The public workflow is either manual control with a `BlockBuster` manager or bounded control with `blockbuster_ctx()`.

### Component: Public lifecycle interfaces

#### Class: `BlockBuster`

**Import Path**: `from blockbuster import BlockBuster`

**Signature:**
```python
class BlockBuster:
    def __init__(
        self,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        *,
        excluded_modules: list[str | ModuleType] | None = None,
    ) -> None: ...
```

**Parameters:**
- `scanned_modules`: forwarded to each built-in rule to control where blocking detection applies. `None` means no scan restriction.
- `excluded_modules`: forwarded to each built-in rule as the keyword-only exclusion list. Detailed path-matching semantics belong to scoped module scanning.

**Attributes:**
- `functions`: the authoritative mutable registry of rule objects, keyed by names such as `"time.sleep"`, `"os.stat"`, or `"socket.socket.connect"`. Callers may inspect, replace, add, remove, configure, activate, or deactivate individual entries directly. Manager lifecycle methods operate on the current `self.functions.values()` each time they are called; there is no separate hidden snapshot of rules.

**Methods:**
```python
def activate(self) -> None: ...
def deactivate(self) -> None: ...
```

- `activate()` calls `activate()` on every rule object currently present in `functions.values()`. This installs wrappers by mutating the target module/type attributes globally in the interpreter process; activation is not task-local or instance-local dispatch.
- `deactivate()` calls `deactivate()` on every rule object currently present in `functions.values()`, restoring each rule’s original callable when that rule is active.
- Both methods return `None`.
- Any exception raised by an individual rule’s activation/deactivation, including patching-related `TypeError`, propagates to the caller; the manager does not provide rollback semantics for rules already processed.

### Component: Per-rule lifecycle used by the manager

`BlockBusterFunction` rule objects are the lifecycle units stored in `BlockBuster.functions`. Each rule stores enough target information to patch and restore one callable: the target owner, target attribute name, the captured `original_func`, a display/full name used by detection, and an `activated` flag.

Relevant rule methods:
```python
def activate(self) -> BlockBusterFunction: ...
def deactivate(self) -> BlockBusterFunction: ...
```

Lifecycle behavior:
- `activate()` is idempotent for rules whose target is missing (`original_func is None`) or already active; in those cases it returns the same rule object without changing anything.
- Otherwise, `activate()` replaces the target attribute with the rule’s checking wrapper and returns the same rule object.
- `deactivate()` is idempotent for missing or inactive rules; in those cases it returns the same rule object without changing anything.
- Otherwise, `deactivate()` restores `original_func` to the target attribute and returns the same rule object.
- Patch installation/restoration first uses normal attribute assignment. If that fails with `TypeError`, the same monkey-patching compatibility constraints apply as elsewhere in the package: CPython can use the forbiddenfruit fallback, while runtimes without that support re-raise the `TypeError`.
- Because the manager delegates directly to these per-rule methods, per-rule deactivation such as `blockbuster.functions["socket.socket.connect"].deactivate()` affects subsequent manager-controlled behavior.

### Component: Scoped activation with `blockbuster_ctx`

#### Function: `blockbuster_ctx`

**Import Path**: `from blockbuster import blockbuster_ctx`

**Signature:**
```python
def blockbuster_ctx(
    scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
    *,
    excluded_modules: list[str | ModuleType] | None = None,
) -> Iterator[BlockBuster]: ...
```

**Behavior:**
- Constructs `BlockBuster(scanned_modules, excluded_modules=excluded_modules)`.
- Calls `activate()` on that manager before yielding.
- Yields the active `BlockBuster` instance, allowing in-scope access to `functions` for per-rule configuration or deactivation.
- After the generator resumes normally from the `yield`, calls `deactivate()` on the yielded manager.

**Lifecycle caveat:**
The context-manager implementation does not wrap the `yield` in `try/finally`. Therefore, cleanup is performed after normal completion of the `with` body, but deactivation is not guaranteed if the body exits by raising an exception. Exceptions from construction, activation, or deactivation propagate normally.

**Notes:**
- `scanned_modules` and `excluded_modules` are only forwarded into the constructed manager; this helper does not add separate scoping behavior.
- `with blockbuster_ctx() as bb:` is the primary convenience pattern when callers want automatic normal-path activation and deactivation plus access to the active manager inside the scope.

## Scoped module scanning

Scoped module scanning narrows Blockbuster’s normal event-loop blocking detection to selected application packages or files. The scope is configured when creating the manager or context manager, then applied uniformly by the activated blocking-call rules as an additional filter before raising `BlockingError`.

### Component: Public scope configuration

**Import Path**: `from blockbuster import BlockBuster, blockbuster_ctx`

#### Class: `BlockBuster`

**Signature:**
```python
class BlockBuster:
    def __init__(
        self,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        *,
        excluded_modules: list[str | ModuleType] | None = None,
    ) -> None: ...
```

**Parameters:**
- `scanned_modules`: Optional scan boundary. Accepted forms are `None`, a module-name string, a module object, a list of module-name strings, or a list of module objects.
  - `None` means no module-scope restriction: an in-event-loop blocking call may raise from any stack.
  - A package name or package module resolves to that package’s directory path, so all files below that path are in scope by path prefix.
  - A regular module name or module object resolves to that module’s `__file__`, so only frames whose filename starts with that file path are in scope.
- `excluded_modules`: Optional list of module-name strings or module objects whose resolved paths should not count as scanned frames.

**Behavior:**
- The same scope configuration is applied to every built-in blocking rule in `BlockBuster.functions`.
- Scope does not activate detection by itself; it only affects activated rules after the base conditions for blocking detection are met, including execution inside a running `asyncio` event loop.
- Custom `BlockBusterFunction` rules can be constructed with the same `scanned_modules` and `excluded_modules` arguments when they need identical scoping behavior.

#### Function: `blockbuster_ctx`

**Signature:**
```python
def blockbuster_ctx(
    scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
    *,
    excluded_modules: list[str | ModuleType] | None = None,
) -> Iterator[BlockBuster]: ...
```

**Parameters and yield:**
- Forwards `scanned_modules` and `excluded_modules` to `BlockBuster(...)`.
- Yields the configured `BlockBuster` instance after activating its rules for the context scope.

**Supported forms and outcomes:**
- `blockbuster_ctx(["pkg.subpkg"])` and `blockbuster_ctx("pkg.subpkg")` both scan a package subtree.
- `blockbuster_ctx(["pkg.subpkg.module"])` scans a single module file.
- `blockbuster_ctx(module_object)` accepts an imported module object directly.
- `blockbuster_ctx("pkg.subpkg", excluded_modules=["pkg.subpkg.module"])` or the same exclusion with a module object prevents frames from that submodule from counting as being inside the scanned package.

### Component: Runtime scope matching contract

When an activated rule runs inside an event loop and is not otherwise allowed by its predicate or stack allowlist, it inspects the current Python call stack. A call is considered in scope if **any frame anywhere in the stack** has a filename that starts with one of the resolved scanned paths. The immediate caller is not special; deeper caller frames can also establish scope.

If `scanned_modules` is `None`, there are no resolved scanned paths and the rule behaves as globally scoped: matching blocking calls raise regardless of module origin. If `scanned_modules` is provided and no non-excluded stack frame matches a scanned path, the original blocking function is called instead of raising.

Exclusions are not allowlists and do not stop stack traversal. A frame under an excluded path is ignored only for deciding whether that frame counts as “inside scanned scope”; other frames in the same stack are still inspected and can still satisfy the scanned-module match or any stack-based allowlist. Therefore a call stack containing both an excluded frame and another included scanned frame remains in scope.

### Component: Module path resolution edge cases

Scope inputs are converted to filesystem path prefixes during rule configuration:
- String module names are imported eagerly. Import failures are not swallowed; normal import exceptions propagate to the caller.
- Package modules use their first package path entry (`__path__[0]`) as the prefix.
- Regular modules use their `__file__` value as the prefix.
- A module object that cannot provide a usable package path or file path is skipped and emits `logging.warning("Cannot get path for %s", module_)`.

These path-prefix rules are observable: package-level scopes include submodules by directory prefix, while single-module scopes match only frames from that module file path.

## Built-in blocking rule set

Blockbuster ships an eager built-in catalog of blocking-call rules on each `BlockBuster` manager. The catalog is exposed as the manager’s mutable `functions` dictionary; lifecycle methods activate/deactivate those entries, and callers may tune or deactivate individual built-in rules by key.

### Component: Public rule catalog on `BlockBuster`

**Import Path**: `from blockbuster import BlockBuster`

#### Class: `blockbuster.blockbuster.BlockBuster`

**Signature:**
```python
class BlockBuster:
    def __init__(
        self,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        *,
        excluded_modules: list[str | ModuleType] | None = None,
    ) -> None: ...
```

**Catalog contract:**
- `__init__` eagerly creates `self.functions` before activation.
- `self.functions` is a directly mutable `dict[str, BlockBusterFunction]`.
- Every entry receives the same `scanned_modules` and `excluded_modules` scope configuration supplied to the manager.
- `activate()` activates the current values in this dictionary; `deactivate()` restores them. Individual entries can be deactivated or configured independently through this mapping.

The built-in mapping contains these exact keys:

| Category | `BlockBuster.functions` keys |
|---|---|
| time | `time.sleep` |
| os | `os.getcwd`, `os.statvfs`, `os.rename`, `os.remove`, `os.rmdir`, `os.link`, `os.symlink`, `os.listdir`, `os.scandir`, `os.access`, `os.stat`, `os.mkdir`, `os.replace`, `os.readlink`, `os.sendfile`, `os.unlink`, `os.read`, `os.write` |
| os.path | `os.path.ismount`, `os.path.samestat`, `os.path.sameopenfile`, `os.path.islink`, `os.path.abspath` |
| file I/O | `io.BufferedReader.read`, `io.BufferedWriter.write`, `io.BufferedRandom.read`, `io.BufferedRandom.write`, `io.TextIOWrapper.read`, `io.TextIOWrapper.write` |
| sockets | `socket.socket.connect`, `socket.socket.accept`, `socket.socket.send`, `socket.socket.sendall`, `socket.socket.sendto`, `socket.socket.recv`, `socket.socket.recv_into`, `socket.socket.recvfrom`, `socket.socket.recvfrom_into`, `socket.socket.recvmsg` |
| SSL sockets | `ssl.SSLSocket.write`, `ssl.SSLSocket.send`, `ssl.SSLSocket.read`, `ssl.SSLSocket.recv` |
| SQLite | `sqlite3.Cursor.execute`, `sqlite3.Cursor.executemany`, `sqlite3.Cursor.executescript`, `sqlite3.Cursor.fetchone`, `sqlite3.Cursor.fetchmany`, `sqlite3.Cursor.fetchall`, `sqlite3.Connection.execute`, `sqlite3.Connection.executemany`, `sqlite3.Connection.executescript`, `sqlite3.Connection.commit`, `sqlite3.Connection.rollback` |
| locks | `threading.Lock.acquire`, `threading.Lock.acquire_lock` |
| builtins | `builtins.input` |

For platform-dependent attributes such as `os.statvfs` and `os.sendfile`, the key is still part of the catalog. If the target attribute is absent on the running platform, the corresponding rule has no original callable to patch and activation/deactivation is a no-op for that entry.

### Component: Category behavior and built-in exceptions

All built-in entries are ordinary `BlockBusterFunction` rules: when activated, the original call is allowed outside an active asyncio event loop and raises `BlockingError` inside a monitored async context unless a scope or allowlist exception applies.

**Time and builtins:**
- `time.sleep(...)` raises `BlockingError` with message `Blocking call to time.sleep`.
- `input(...)` raises `BlockingError` with message `Blocking call to builtins.input`.

**OS and path operations:**
- Direct calls to the listed `os.*` and `os.path.*` keys raise with their configured name, for example `Blocking call to os.stat`, `Blocking call to os.getcwd`, `Blocking call to os.read`, or a message containing `path.abspath` for `os.path.abspath`.
- `os.read(fd, ...)` and `os.write(fd, ...)` are allowed when `os.get_blocking` exists and reports that `fd` is non-blocking. Blocking descriptors raise `BlockingError`.
- Higher-level standard-library helpers that route through wrapped lower-level operations are also observable blocking calls. In an active monitored loop, `os.renames`, `os.makedirs`, `os.removedirs`, `os.path.exists`, `os.path.isfile`, `os.path.isdir`, `os.path.getsize`, `os.path.getmtime`, `os.path.getatime`, `os.path.getctime`, and `os.path.samefile` raise through the underlying wrapped `os.stat` or `os.rmdir` behavior.

**File I/O:**
- File-backed text and binary reads/writes raise for the listed `io.*.read` and `io.*.write` keys, with messages such as `Blocking call to io.TextIOWrapper.write`, `Blocking call to io.BufferedRandom.read`, and `Blocking call to io.BufferedReader.read`.
- Write rules allow writes to `sys.stdout`, `sys.stderr`, the stdout/stderr objects captured when the catalog was built, TTY streams, and streams whose `fileno()` raises `io.UnsupportedOperation`.
- Read rules allow non-file-like streams whose `fileno()` raises `io.UnsupportedOperation` only when the stream is not a TTY. Ordinary file-backed reads remain blocking.

**Sockets and SSL sockets:**
- Every listed `socket.socket.*` rule and every listed `ssl.SSLSocket.*` rule shares the same non-blocking exception: if `sock.getblocking()` is `False`, the call is allowed.
- Blocking sockets raise with the configured key name, for example `Blocking call to socket.socket.connect`, `Blocking call to socket.socket.send`, or `Blocking call to ssl.SSLSocket.send`.

**SQLite:**
- The listed `sqlite3.Cursor.*` and `sqlite3.Connection.*` operations are treated as blocking database operations. Representative messages include `Blocking call to sqlite3.Connection.execute` and `Blocking call to sqlite3.Cursor.execute`.

**Thread locks:**
- The catalog keys are `threading.Lock.acquire` and `threading.Lock.acquire_lock`, but the patched runtime owner is the low-level lock type. A blocking acquisition therefore raises `BlockingError` with message `Blocking call to lock.acquire`, not `Blocking call to threading.Lock.acquire`.
- Lock acquisition is allowed when it would not wait: `blocking=False`, `timeout == 0`, or the lock is currently unlocked. A second blocking acquisition attempt on an already-held lock raises.

### Component: Compatibility allowlists

The built-in rules include internal stack allowlists to avoid false positives during normal interpreter, test-runner, debugger, coverage, import, thread-start, and selected asyncio framework operations. These exceptions do not change the public catalog keys; they only permit known framework call sites that would otherwise trip the same wrappers while Blockbuster is active.

## Context-aware allowlists

Blockbuster supports targeted exceptions for wrapped calls that are normally considered blocking but are acceptable in a known context. Allowlists are configured per `BlockBusterFunction`, either by matching a frame in the current call stack or by using a predicate that decides from the wrapped call’s arguments.

### Component: Per-rule allowlist state

**Import Path**: primary public form `from blockbuster import BlockBusterFunction`; also available as `from blockbuster.blockbuster import BlockBusterFunction`.

#### Class: `blockbuster.blockbuster.BlockBusterFunction`

```python
class BlockBusterFunction:
    def __init__(
        self,
        module: ModuleType | type | None,
        func_name: str,
        *,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        excluded_modules: list[str | ModuleType] | None = None,
        can_block_functions: list[tuple[str, Iterable[str]]] | None = None,
        can_block_predicate: Callable[..., bool] = lambda *_, **__: False,
    ) -> None: ...
```

**Allowlist attributes:**
- `can_block_functions` is a public mutable `list[tuple[str, Iterable[str]]]`. Each entry is `(filename_suffix, function_names)`, where `filename_suffix` is matched against stack-frame filenames and `function_names` is any iterable/container used for membership tests against frame function names.
- If `can_block_functions` is omitted, the instance starts with an empty list. If a list is supplied, that list is used as the rule’s stack allowlist.
- `can_block_predicate` is a callable invoked as `can_block_predicate(*args, **kwargs)` for the wrapped operation. If it returns `True`, the call is allowed. The default predicate always returns `False`.
- Mutating the existing `can_block_functions` list after a rule has been activated affects subsequent calls immediately; reactivation is not required for appended or removed stack entries to be observed.

### Component: Stack allowlist builder

#### Method: `BlockBusterFunction.can_block_in`

```python
def can_block_in(
    self, filename: str, functions: str | Iterable[str]
) -> BlockBusterFunction: ...
```

**Behavior:**
- Appends one entry to `self.can_block_functions` and returns `self`, enabling chained calls.
- If `functions` is a single `str`, it is normalized to `{functions}` before storage. Other iterables are stored as provided.
- A stack allowlist entry matches when any frame in the current Python call stack satisfies both conditions:
  - the frame filename, normalized to a POSIX-style path, ends with `filename`; and
  - the frame’s function name is a member of the configured `functions` collection.
- Example of the stored shape after chaining:
  ```python
  rule.can_block_in("foo.py", {"bar"}).can_block_in("baz.py", "qux")
  # includes ("foo.py", {"bar"}) and ("baz.py", {"qux"}) in rule.can_block_functions
  ```

### Component: Runtime precedence

Allowlists only matter once a wrapped operation is being checked in an active `asyncio` event loop; outside a running event loop the original operation is allowed normally. For calls that are being checked, allowlist decisions take precedence over the final blocking error:

1. The predicate allowlist is evaluated from the wrapped call’s arguments. A truthy result allows the original operation, including calls that would otherwise be in a scanned module.
2. If the predicate does not allow the call, stack allowlist entries are checked against every frame in the current stack. The first matching `(filename_suffix, function_names)` entry allows the original operation.
3. If neither allowlist applies, the normal scoped blocking decision is used: unscoped rules raise `BlockingError`, and scoped rules raise only when the stack contains a matching scanned frame that is not excluded.

A `BlockBuster` exposes its rule objects through `BlockBuster.functions`, so callers commonly configure allowlists through that mapping:

```python
from blockbuster import BlockBuster

blockbuster = BlockBuster()
blockbuster.activate()
blockbuster.functions["os.stat"].can_block_in("specific_file.py", {"allowed_function"})
blockbuster.functions["io.BufferedReader.read"].can_block_functions.append(
    ("specific_file.py", {"allowed_read"})
)
```

### Component: Built-in context-aware exceptions

Several shipped rules are preconfigured with predicate or stack allowlists so framework or non-blocking operations are not reported as event-loop blocking:

- **File read rules** for `io.BufferedReader.read`, `io.BufferedRandom.read`, and `io.TextIOWrapper.read` allow a call when `fileno()` raises `io.UnsupportedOperation` and `isatty()` is false. File-backed reads whose `fileno()` succeeds are still treated as blocking unless another allowlist applies.
- **File write rules** for `io.BufferedWriter.write`, `io.BufferedRandom.write`, and `io.TextIOWrapper.write` allow writes to the stdout/stderr streams captured when the rule set was created, the current `sys.stdout` or `sys.stderr`, TTY streams, and streams whose `fileno()` raises `io.UnsupportedOperation`. Ordinary file-backed writes remain blocking.
- **Socket and SSL rules** allow calls on sockets that are already in non-blocking mode; blocking sockets remain subject to `BlockingError`.
- **OS file-descriptor read/write rules** allow `os.read` and `os.write` when `os.get_blocking(fd)` is available and reports that the file descriptor is non-blocking.
- **Thread lock rules** allow acquisitions that would not wait: `blocking=False`, `timeout == 0`, or a lock that is currently unlocked. For omitted arguments, the predicate uses the standard `threading.Lock.acquire` defaults: `blocking=True` and `timeout=-1`.
- Some built-in rules also include stack allowlist entries for import machinery, assertion rewriting, debugger suspension, thread startup, and selected asyncio cleanup paths. These entries use the same filename-suffix and function-name matching rules as user-added `can_block_functions` entries.

## Custom rule extension

Custom rule extension lets callers add Blockbuster checks for project-specific or third-party synchronous APIs by constructing additional `blockbuster.blockbuster.BlockBusterFunction` objects and, when desired, storing them in a `BlockBuster.functions` manager mapping alongside the built-in rules.

### Component: Custom blocking-rule wrapper

#### Class: `blockbuster.blockbuster.BlockBusterFunction`

**Import Path**: `from blockbuster.blockbuster import BlockBusterFunction`
**Also supported**: `from blockbuster import BlockBusterFunction` via the package root re-export.

**Signature:**
```python
class BlockBusterFunction:
    def __init__(
        self,
        module: ModuleType | type | None,
        func_name: str,
        *,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        excluded_modules: list[str | ModuleType] | None = None,
        can_block_functions: list[tuple[str, Iterable[str]]] | None = None,
        can_block_predicate: Callable[..., bool] = lambda *_, **__: False,
    ) -> None: ...
```

**Parameters:**
- `module`: the module or type object that owns the target attribute. Pass `None` to resolve the owner from a dotted `func_name`.
- `func_name`: the attribute name to patch when `module` is provided, or a dotted path such as `"time.sleep"` / `"package.object.method"` when `module is None`.
- `scanned_modules`: optional scope restriction for the rule; accepts a module name, module object, list of names/objects, or `None` for no scope restriction.
- `excluded_modules`: optional list of module names/objects that should not count as scanned frames when scoped scanning is enabled.
- `can_block_functions`: optional initial stack allowlist entries as `(filename, functions)` tuples.
- `can_block_predicate`: callable invoked with the wrapped function arguments; returning `True` allows the call.

**Raises:**
- `ValueError` with exact message `module is required if func_name does not contain '.'` when `module is None` and `func_name` has no dot.
- Dotted-path import and intermediate attribute lookup use normal Python behavior: import failures and missing intermediate attributes propagate normally. A missing final target attribute is represented by `original_func is None` rather than by a constructor error.

**Observable instance state:**
A constructed rule exposes the following fields used by the manager and customization APIs:
- `module`: the resolved owner object on which `func_name` will be patched.
- `func_name`: the final attribute name on `module`.
- `original_func`: the original target callable, or `None` if the final attribute is absent.
- `full_name`: the dotted name used for error reporting. With `module is None`, this is the supplied dotted `func_name`; with a provided module/type, it is `f"{module.__name__}.{func_name}"`.
- `can_block_functions`: mutable list of stack allowlist entries. Direct mutation is supported.
- `can_block_predicate`: the predicate used to permit calls based on arguments.
- `activated`: boolean activation state, initially `False`.

**Runtime behavior after activation:**
A custom rule behaves like a built-in rule once activated. Outside a running `asyncio` event loop, the original callable runs normally. Inside a running event loop, the rule checks the same scope filters, predicate allowlist, and stack allowlist used by built-in rules. If no allowance applies and the call is in the monitored context, it raises `BlockingError(full_name)`, whose message is `Blocking call to {full_name}`.

### Component: Per-rule lifecycle and allowlist methods

#### `BlockBusterFunction.activate`

**Signature:**
```python
def activate(self) -> BlockBusterFunction: ...
```

Installs the event-loop-aware wrapper on `self.module.self.func_name` and returns `self`. If `original_func is None` or the rule is already active, it is a no-op and still returns `self`. Patch application follows the repository’s normal monkey-patching compatibility rules; unsupported immutable-target patching may propagate `TypeError` on runtimes without the compatibility fallback.

#### `BlockBusterFunction.deactivate`

**Signature:**
```python
def deactivate(self) -> BlockBusterFunction: ...
```

Restores `original_func` to the target attribute and returns `self`. If `original_func is None` or the rule is not active, it is a no-op and still returns `self`.

#### `BlockBusterFunction.can_block_in`

**Signature:**
```python
def can_block_in(
    self, filename: str, functions: str | Iterable[str]
) -> BlockBusterFunction: ...
```

Adds one stack allowlist entry and returns `self` for chaining. `filename` is matched as a suffix against frame filenames. `functions` may be a single function name or an iterable of function names; a single string is stored as a one-element set. A call is allowed when a stack frame matches both the filename suffix and one of the configured function names.

### Component: Registering custom rules with `BlockBuster`

`BlockBuster.functions` is a mutable `dict[str, BlockBusterFunction]`. To manage a custom rule with a `BlockBuster` instance, create a `BlockBusterFunction` and assign it into that dictionary before calling `BlockBuster.activate()`:

```python
from blockbuster import BlockBuster, BlockBusterFunction
import mymodule

blockbuster = BlockBuster()
blockbuster.functions["mymodule.my_function"] = BlockBusterFunction(mymodule, "my_function")
blockbuster.activate()
```

Manager activation and deactivation operate over the dictionary values. The dictionary key is caller-managed metadata for finding the rule later; patching and `BlockingError` messages come from the `BlockBusterFunction` instance’s own `module`, `func_name`, and `full_name`, not from the key.

If a rule is added after the manager is already active, that new rule is not installed merely by assigning it to the dictionary. Activate the new rule explicitly, or invoke manager activation again so the new dictionary value is processed:

```python
from blockbuster import BlockBusterFunction, blockbuster_ctx
import mymodule

with blockbuster_ctx() as blockbuster:
    blockbuster.functions["mymodule.my_function"] = BlockBusterFunction(mymodule, "my_function")
    blockbuster.functions["mymodule.my_function"].activate()
```

Custom rules therefore share the same scoped scanning, context-aware allowlist, lifecycle, and monkey-patching compatibility contracts as the built-in rule set, while remaining independently activatable and deactivatable through their own `BlockBusterFunction` objects.

## Monkey-patching compatibility

Blockbuster’s compatibility layer lets one rule object patch either ordinary module functions or attributes owned by CPython builtin/extension types. The public API for this ability is still `BlockBusterFunction`; compatibility-specific behavior is the way its activation and restoration replace the target attribute when normal `setattr` is not accepted.

### Component: Public rule object used for patching

#### Class: `BlockBusterFunction`

**Import Path**: primary public form: `from blockbuster import BlockBusterFunction`; also importable as `from blockbuster.blockbuster import BlockBusterFunction`.

**Signature:**
```python
class BlockBusterFunction:
    def __init__(
        self,
        module: ModuleType | type | None,
        func_name: str,
        *,
        scanned_modules: str | ModuleType | list[str | ModuleType] | None = None,
        excluded_modules: list[str | ModuleType] | None = None,
        can_block_functions: list[tuple[str, Iterable[str]]] | None = None,
        can_block_predicate: Callable[..., bool] = lambda *_, **__: False,
    ) -> None: ...
```

**Compatibility-relevant constructor behavior:**
- `module` may be a normal module object, a type object such as a builtin/extension class, or `None`.
- When `module` is provided, `func_name` names the attribute directly on that owner. The rule’s display name is built from `module.__name__` and `func_name`, which matters for type-owned targets.
- When `module is None`, `func_name` must be a dotted path such as `"io.TextIOWrapper.write"` or `"socket.socket.connect"`. The first token is imported as a module and intermediate tokens are traversed as attributes until the final owner and attribute name are determined.
- If `module is None` and `func_name` contains no dot, construction raises `ValueError` with the exact message `module is required if func_name does not contain '.'`.
- Import errors and intermediate attribute-resolution errors are not translated into custom exception types. If the final target attribute is absent on an otherwise resolved owner, the rule records no original callable; activation and deactivation then become no-ops.

### Component: Assignment and restoration behavior

#### Method: `BlockBusterFunction.activate`

**Signature:**
```python
def activate(self) -> BlockBusterFunction: ...
```

**Returns:** the same `BlockBusterFunction` instance.

**Behavior:**
- If the target attribute was missing at construction time, or if the rule is already active, `activate()` returns `self` without raising or replacing anything.
- Otherwise it creates the blocking-check wrapper and first attempts normal attribute replacement with `setattr(owner, attribute_name, replacement)`.
- If normal assignment raises `TypeError`, the fallback is runtime-dependent:
  - On CPython, Blockbuster uses `forbiddenfruit` to replace the attribute. This applies to any target owner that rejects ordinary assignment, not only to `builtins`.
  - On non-CPython runtimes, the original `TypeError` propagates; immutable-target patching is not silently ignored.

#### Method: `BlockBusterFunction.deactivate`

**Signature:**
```python
def deactivate(self) -> BlockBusterFunction: ...
```

**Returns:** the same `BlockBusterFunction` instance.

**Behavior:**
- If the target attribute was missing at construction time, or if the rule is not active, `deactivate()` returns `self` without raising or replacing anything.
- Restoration uses the same replacement policy as activation, but supplies the saved original callable as the replacement value: try ordinary `setattr` first, then use the CPython `forbiddenfruit` path if `setattr` raises `TypeError`; on non-CPython, re-raise that `TypeError`.
- Successful deactivation must restore normal behavior for both regular module functions and type-owned methods patched through the fallback path.

### Component: CPython dependency contract

`forbiddenfruit` is a declared runtime dependency of the project. During import of Blockbuster’s implementation module, CPython imports `forbiddenfruit` eagerly and enables the fallback path. Other Python implementations do not import it for fallback use and rely only on targets that can be replaced with ordinary `setattr`. This matches the package-level compatibility note that Blockbuster is tested on CPython and may work elsewhere only when monkey-patching via normal attribute assignment is possible.

### Component: Observable consequences for builtin and extension targets

The fallback patcher must support the same `BlockBusterFunction.activate()` / `deactivate()` lifecycle for low-level targets as for ordinary modules. Built-in rules exercise this for file I/O classes such as `io.TextIOWrapper` and buffered I/O classes, `socket.socket`, `ssl.SSLSocket`, `sqlite3.Connection`, `sqlite3.Cursor`, the builtin `input` function, and the low-level lock type used by `threading.Lock`.

Most dotted-path rules report blocking errors using the configured dotted name, for example `Blocking call to io.TextIOWrapper.write`, `Blocking call to socket.socket.connect`, `Blocking call to ssl.SSLSocket.send`, `Blocking call to sqlite3.Connection.execute`, and `Blocking call to builtins.input`. The lock rules are keyed on the manager as `threading.Lock.acquire` and `threading.Lock.acquire_lock`, but the actual patched owner is the low-level lock type; a blocking `threading.Lock().acquire()` therefore raises with the observable message `Blocking call to lock.acquire`.

Internal compatibility flags, wrapper helpers, and rule-factory helper names are implementation details; external code should depend on the public `BlockBusterFunction` lifecycle and the behavior above rather than on those internal names.

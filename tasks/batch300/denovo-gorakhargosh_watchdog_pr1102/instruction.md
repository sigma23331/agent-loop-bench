Implement the Python repository from scratch in `/workspace/watchdog` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`watchdog` is a Python file system monitoring library with an optional command-line companion, `watchmedo`. It is built for applications that need to react to changes on disk—such as file creation, modification, deletion, moves, opens, and closes—without tying callers to a single operating system API. The main interface is a Python observer/handler model: users schedule one or more paths on an `Observer`, then receive normalized events through handler classes.

Under the hood, the project provides a common event and dispatch layer over several backends. It selects native observers where available (inotify on Linux, FSEvents or kqueue on macOS/BSD, and ReadDirectoryChangesW on Windows) and falls back to polling when necessary. That makes the repository primarily a cross-platform library, while also exposing a CLI for shell-driven automation.

Major workflows include:
- **Python event monitoring**: define `FileSystemEventHandler` subclasses or use pattern/regex-filtering handlers, then schedule watches recursively or non-recursively.
- **Cross-platform observation**: rely on the top-level `Observer` for automatic backend selection, or choose a specific backend such as polling when environment constraints require it.
- **Snapshot-based change detection**: use polling observers and directory snapshot differencing to detect created, deleted, modified, and moved paths when native notifications are unavailable.
- **CLI automation with `watchmedo`**: log file activity, run shell commands on matching events, or auto-restart long-running processes.
- **Plugin-style tricks**: load YAML-configured trick classes that extend event handling for reusable automation behaviors.

In practice, most users interact with `watchdog` either as an embeddable Python API for long-running applications or through `watchmedo` for development and operational workflows driven by file changes.

## Filesystem event model

This ability defines watchdog’s normalized filesystem event objects and the base handler dispatch contract used by observers, filtering handlers, logging handlers, and tricks.

### Component: Public event objects

**Import Path**: `from watchdog.events import FileSystemEvent, FileSystemMovedEvent, FileCreatedEvent, DirCreatedEvent, FileDeletedEvent, DirDeletedEvent, FileModifiedEvent, DirModifiedEvent, FileMovedEvent, DirMovedEvent, FileOpenedEvent, FileClosedEvent, FileClosedNoWriteEvent`

`watchdog.events` exposes hashable dataclass-style event objects. The base constructor shape for all event classes is inherited from `FileSystemEvent`:

```python
class FileSystemEvent:
    def __init__(
        self,
        src_path: bytes | str,
        dest_path: bytes | str = "",
        is_synthetic: bool = False,
    ) -> None: ...
```

All event instances expose these attributes: `src_path`, `dest_path`, `event_type`, `is_directory`, and `is_synthetic`. `dest_path` exists on every event; for non-move events it defaults to the empty string and has no movement meaning. `is_synthetic` defaults to `False` and marks inferred events that were not directly emitted by the operating system. Event instances compare by value, are hashable, and events of different concrete classes are not equal even if their path values match.

Event-type constants are public module constants and must have these exact string values: `EVENT_TYPE_MOVED = "moved"`, `EVENT_TYPE_DELETED = "deleted"`, `EVENT_TYPE_CREATED = "created"`, `EVENT_TYPE_MODIFIED = "modified"`, `EVENT_TYPE_CLOSED = "closed"`, `EVENT_TYPE_CLOSED_NO_WRITE = "closed_no_write"`, and `EVENT_TYPE_OPENED = "opened"`.

Concrete event invariants:

| Event class | Inherits from | `event_type` | `is_directory` | `dest_path` meaning |
|---|---|---:|---:|---|
| `FileSystemEvent` | object | `""` | `False` | default empty string |
| `FileSystemMovedEvent` | `FileSystemEvent` | `"moved"` | `False` | movement destination when supplied |
| `FileMovedEvent` | `FileSystemMovedEvent` | `"moved"` | `False` | movement destination |
| `DirMovedEvent` | `FileSystemMovedEvent` | `"moved"` | `True` | movement destination |
| `FileDeletedEvent` | `FileSystemEvent` | `"deleted"` | `False` | default empty string |
| `DirDeletedEvent` | `FileSystemEvent` | `"deleted"` | `True` | default empty string |
| `FileModifiedEvent` | `FileSystemEvent` | `"modified"` | `False` | default empty string |
| `DirModifiedEvent` | `FileSystemEvent` | `"modified"` | `True` | default empty string |
| `FileCreatedEvent` | `FileSystemEvent` | `"created"` | `False` | default empty string |
| `DirCreatedEvent` | `FileSystemEvent` | `"created"` | `True` | default empty string |
| `FileOpenedEvent` | `FileSystemEvent` | `"opened"` | `False` | default empty string |
| `FileClosedEvent` | `FileSystemEvent` | `"closed"` | `False` | default empty string |
| `FileClosedNoWriteEvent` | `FileSystemEvent` | `"closed_no_write"` | `False` | default empty string |

Moved-event constructors accept the same inherited parameters, but callers should provide both `src_path` and `dest_path` for meaningful move/rename events. `FileSystemMovedEvent` is part of the public event hierarchy even though most observers emit the concrete `FileMovedEvent` or `DirMovedEvent` subclasses.

### Component: Base handler dispatch

**Import Path**: `from watchdog.events import FileSystemEventHandler`

#### Class: `FileSystemEventHandler`

This public class corresponds to `src.watchdog.events.FileSystemEventHandler`. It is the base callback surface for filesystem events; subclasses normally override one or more `on_*` methods.

```python
class FileSystemEventHandler:
    def dispatch(self, event: FileSystemEvent) -> None: ...
    def on_any_event(self, event: FileSystemEvent) -> None: ...
    def on_moved(self, event: DirMovedEvent | FileMovedEvent) -> None: ...
    def on_created(self, event: DirCreatedEvent | FileCreatedEvent) -> None: ...
    def on_deleted(self, event: DirDeletedEvent | FileDeletedEvent) -> None: ...
    def on_modified(self, event: DirModifiedEvent | FileModifiedEvent) -> None: ...
    def on_closed(self, event: FileClosedEvent) -> None: ...
    def on_closed_no_write(self, event: FileClosedNoWriteEvent) -> None: ...
    def on_opened(self, event: FileOpenedEvent) -> None: ...
```

`src.watchdog.events.FileSystemEventHandler.dispatch` is the central routing method. It calls `on_any_event(event)` first, then calls the event-specific method named by `event.event_type`, for example `"modified"` routes to `on_modified(event)` and `"closed_no_write"` routes to `on_closed_no_write(event)`. If both callbacks complete normally, `dispatch()` returns `None`. Exceptions raised by callbacks propagate to the caller; an event type without a corresponding handler method results in the normal attribute lookup failure. The base `on_any_event()` and event-specific methods are no-ops returning `None`.

### Component: Logging handler

**Import Path**: `from watchdog.events import LoggingEventHandler`

#### Class: `LoggingEventHandler`

This public class corresponds to `src.watchdog.events.LoggingEventHandler`. It subclasses `FileSystemEventHandler`, stores the selected logger on `self.logger`, and logs event-specific messages at `info` level while preserving the inherited `dispatch()` ordering.

```python
class LoggingEventHandler(FileSystemEventHandler):
    def __init__(self, *, logger: logging.Logger | None = None) -> None: ...
    def on_moved(self, event: DirMovedEvent | FileMovedEvent) -> None: ...
    def on_created(self, event: DirCreatedEvent | FileCreatedEvent) -> None: ...
    def on_deleted(self, event: DirDeletedEvent | FileDeletedEvent) -> None: ...
    def on_modified(self, event: DirModifiedEvent | FileModifiedEvent) -> None: ...
    def on_closed(self, event: FileClosedEvent) -> None: ...
    def on_closed_no_write(self, event: FileClosedNoWriteEvent) -> None: ...
    def on_opened(self, event: FileOpenedEvent) -> None: ...
```

Constructor parameter:
- `logger`: optional `logging.Logger`; if omitted or falsy, `self.logger` is `logging.root`.

Log message templates:
- `on_moved(event)`: `"Moved %s: from %s to %s"`, with object type (`"directory"` or `"file"`), `event.src_path`, and `event.dest_path`.
- `on_created(event)`: `"Created %s: %s"`, with object type and `event.src_path`.
- `on_deleted(event)`: `"Deleted %s: %s"`, with object type and `event.src_path`.
- `on_modified(event)`: `"Modified %s: %s"`, with object type and `event.src_path`.
- `on_closed(event)`: `"Closed modified file: %s"`, with `event.src_path`.
- `on_closed_no_write(event)`: `"Closed read file: %s"`, with `event.src_path`.
- `on_opened(event)`: `"Opened file: %s"`, with `event.src_path`.

For create/delete/modify/move logging, the object type is determined from `event.is_directory`. Each override is compatible with subclass extension by delegating to the parent no-op callback before writing its log message.

## Event handler filtering

This ability provides reusable `FileSystemEventHandler` subclasses that decide whether an incoming filesystem event should be delivered to callbacks based on glob or regular-expression path filters. Filtering happens before the normal base-handler callback order, so accepted events still run `on_any_event(event)` first and then the event-specific `on_<event_type>(event)` method.

### Component: Glob-based filtering

**Import Path**: `from watchdog.events import PatternMatchingEventHandler`

#### Class: `src.watchdog.events.PatternMatchingEventHandler`

```python
class PatternMatchingEventHandler(FileSystemEventHandler):
    def __init__(
        self,
        *,
        patterns: list[str] | None = None,
        ignore_patterns: list[str] | None = None,
        ignore_directories: bool = False,
        case_sensitive: bool = False,
    ) -> None: ...
```

`PatternMatchingEventHandler` filters event paths with shell-style/pathlib-style glob patterns. A path is accepted only when it matches at least one included pattern and no excluded pattern. When filtering accepts the event, `src.watchdog.events.PatternMatchingEventHandler.dispatch` delegates to the inherited `FileSystemEventHandler.dispatch` behavior without changing callback ordering.

**Read-only properties:**
- `src.watchdog.events.PatternMatchingEventHandler.patterns -> list[str] | None`: returns the constructor `patterns` value unchanged, including `None`; it is not normalized at construction time.
- `src.watchdog.events.PatternMatchingEventHandler.ignore_patterns -> list[str] | None`: returns the constructor `ignore_patterns` value unchanged, including `None`.
- `src.watchdog.events.PatternMatchingEventHandler.ignore_directories -> bool`: returns whether directory events are suppressed before any path matching.
- `PatternMatchingEventHandler.case_sensitive -> bool`: returns whether glob matching is case-sensitive. The default is `False`.

**Method: `src.watchdog.events.PatternMatchingEventHandler.dispatch`**

```python
def dispatch(self, event: FileSystemEvent) -> None: ...
```

Behavior contract:
- If `ignore_directories` is true and `event.is_directory` is true, the method returns without invoking any callbacks.
- Candidate paths are decoded with `os.fsdecode`. The event destination path is considered before the source path when the event exposes `dest_path`; all `FileSystemEvent` instances have `dest_path`, with non-move events normally using the empty-string default. The source path is then considered when it is truthy.
- `patterns=None` means the effective included glob set is `['**']`; `ignore_patterns=None` means there are no exclusions. Therefore an unconfigured glob handler accepts normal source paths unless directory suppression blocks the event.
- Case-insensitive matching lowercases glob patterns for conflict detection and matching semantics. Case-sensitive matching preserves case.
- If the effective included and excluded glob sets overlap, dispatch can raise `ValueError` with message shape ``conflicting patterns `{common_patterns}` included and excluded`` where `{common_patterns}` is the set of overlapping patterns after any case normalization.
- Moved events can pass the filter because of either their decoded destination path or decoded source path.

### Component: Regular-expression filtering

**Import Path**: `from watchdog.events import RegexMatchingEventHandler`

#### Class: `src.watchdog.events.RegexMatchingEventHandler`

```python
class RegexMatchingEventHandler(FileSystemEventHandler):
    def __init__(
        self,
        *,
        regexes: str | list[str] | None = None,
        ignore_regexes: list[str] | None = None,
        ignore_directories: bool = False,
        case_sensitive: bool = False,
    ) -> None: ...
```

`RegexMatchingEventHandler` filters event paths with compiled regular expressions. Ignore regexes take precedence over include regexes. When filtering accepts the event, `src.watchdog.events.RegexMatchingEventHandler.dispatch` delegates to the inherited `FileSystemEventHandler.dispatch` behavior, preserving `on_any_event` before the event-specific callback.

**Constructor and compilation rules:**
- `regexes=None` is treated as `[r".*"]`.
- A bare string passed as `regexes` is accepted and treated as a one-item list before compilation.
- `ignore_regexes=None` is treated as an empty list.
- When `case_sensitive=False` (the default), include and ignore regexes are compiled with `re.IGNORECASE`; when true, they are compiled without that flag.

**Read-only properties:**
- `src.watchdog.events.RegexMatchingEventHandler.regexes -> list[re.Pattern[str]]`: exposes the compiled include regex objects created during initialization.
- `src.watchdog.events.RegexMatchingEventHandler.ignore_regexes -> list[re.Pattern[str]]`: exposes the compiled ignore regex objects created during initialization.
- `src.watchdog.events.RegexMatchingEventHandler.ignore_directories -> bool`: returns whether directory events are suppressed before regex matching.
- `RegexMatchingEventHandler.case_sensitive -> bool`: returns whether regex compilation and matching are case-sensitive. The default is `False`.

**Method: `src.watchdog.events.RegexMatchingEventHandler.dispatch`**

```python
def dispatch(self, event: FileSystemEvent) -> None: ...
```

Behavior contract:
- If `ignore_directories` is true and `event.is_directory` is true, the method returns without invoking callbacks.
- Candidate path construction mirrors the glob handler: decoded destination path first when present, then decoded source path when truthy. This lets moved events match on either endpoint.
- If any compiled ignore regex matches any candidate path, the event is dropped.
- Otherwise, if any compiled include regex matches any candidate path, the event is dispatched to the base handler callbacks.
- Matching uses `re.Pattern.match`, not `search`, so regexes are anchored at the start unless the pattern itself allows a prefix such as `.*`.
- There is no include/exclude conflict exception for regex filtering; ignore matches simply win.

### Component: Choosing a filter style

Use `src.watchdog.events.PatternMatchingEventHandler` for glob patterns such as `"**/*.py"` and `"**/*.txt"`. Use `src.watchdog.events.RegexMatchingEventHandler` when regular-expression syntax or direct access to compiled patterns through `src.watchdog.events.RegexMatchingEventHandler.regexes` and `src.watchdog.events.RegexMatchingEventHandler.ignore_regexes` is required.

## Observer scheduling and dispatch

This ability defines the shared observer API used by all watchdog backends: scheduled paths become `ObservedWatch` objects, emitter threads place `(event, watch)` items on an event queue, and observer dispatchers deliver each event to the handlers registered for that watch.

### Component: Watch identity and event queue

**Import Path**: `from watchdog.observers.api import ObservedWatch`
**Related public import**: `from watchdog.observers.api import EventQueue`

#### Class: `src.watchdog.observers.api.ObservedWatch`

```python
class ObservedWatch:
    def __init__(
        self,
        path: str | pathlib.Path,
        *,
        recursive: bool,
        event_filter: list[type[FileSystemEvent]] | None = None,
        follow_symlink: bool = False,
    ): ...
```

`ObservedWatch` represents one scheduled path. If `path` is a `pathlib.Path`, it is converted to `str` during construction. If `event_filter` is not `None`, it is normalized to a `frozenset[type[FileSystemEvent]]`, so duplicate classes and input ordering do not affect identity.

Public properties:
- `src.watchdog.observers.api.ObservedWatch.path -> str`
- `is_recursive -> bool`
- `follow_symlink -> bool`
- `event_filter -> frozenset[type[FileSystemEvent]] | None`
- `key -> tuple[str, bool, frozenset[type[FileSystemEvent]] | None]`, equal to `(path, is_recursive, event_filter)`

Equality, inequality, and hashing use `key`; `follow_symlink` is stored but is not part of equality or hashing. `src.watchdog.observers.api.ObservedWatch.__eq__` and `src.watchdog.observers.api.ObservedWatch.__ne__` return `NotImplemented` for non-`ObservedWatch` operands.

`src.watchdog.observers.api.ObservedWatch.__repr__` is stable:
- `repr(ObservedWatch("/foobar", recursive=True)) == "<ObservedWatch: path='/foobar', is_recursive=True>"`
- With an event filter, class names are sorted and joined with `|`, e.g. `"<ObservedWatch: path='/foobar', is_recursive=False, event_filter=FileModifiedEvent|FileOpenedEvent>"`.

`EventQueue` is the concrete queue used by dispatchers and emitters. It subclasses watchdog’s duplicate-skipping queue, so consecutive equal queue items such as identical `(FileSystemEvent, ObservedWatch)` pairs are suppressed.

### Component: Emitter and dispatcher base classes

**Import Path**: `from watchdog.observers.api import EventEmitter, EventDispatcher`

#### Class: `src.watchdog.observers.api.EventEmitter`

```python
class EventEmitter(BaseThread):
    def __init__(
        self,
        event_queue: EventQueue,
        watch: ObservedWatch,
        *,
        timeout: float = DEFAULT_EMITTER_TIMEOUT,
        event_filter: list[type[FileSystemEvent]] | None = None,
    ) -> None: ...
    @property
    def watch(self) -> ObservedWatch: ...
    @property
    def timeout(self) -> float: ...
    def queue_event(self, event: FileSystemEvent) -> None: ...
    def queue_events(self, timeout: float) -> None: ...
```

`src.watchdog.observers.api.EventEmitter.watch` exposes the associated watch, and `timeout` is the interval value subclasses receive. `src.watchdog.observers.api.EventEmitter.queue_event` enqueues `(event, self.watch)` on the shared `EventQueue`. If an `event_filter` was supplied, the event is queued only when it is an instance of at least one configured event class; otherwise all events are queued. `queue_events(timeout)` is an intentional no-op hook in the base class. `run()` repeatedly calls `queue_events(self.timeout)` while the thread is allowed to keep running.

#### Class: `src.watchdog.observers.api.EventDispatcher`

```python
class EventDispatcher(BaseThread):
    stop_event: object
    def __init__(self, *, timeout: float = DEFAULT_OBSERVER_TIMEOUT) -> None: ...
    @property
    def event_queue(self) -> EventQueue: ...
    @property
    def timeout(self) -> float: ...
    def stop(self) -> None: ...
    def dispatch_events(self, event_queue: EventQueue) -> None: ...
```

`src.watchdog.observers.api.EventDispatcher.event_queue` returns the dispatcher’s `EventQueue`, and `timeout` is the observer timeout later used by `BaseObserver` when constructing emitters. `stop_event` is a class-level sentinel placed on the queue to wake dispatch loops during shutdown. `src.watchdog.observers.api.EventDispatcher.stop` signals the base thread to stop and then attempts to enqueue `EventDispatcher.stop_event`, suppressing `queue.Full`. Subclasses implement `dispatch_events(event_queue)`; it may block on the queue and may raise `queue.Empty`. `run()` calls that hook repeatedly and suppresses `queue.Empty` so the thread can continue polling.

### Component: Base observer scheduling, shutdown, and dispatch

**Import Path**: `from watchdog.observers.api import BaseObserver`

#### Class: `src.watchdog.observers.api.BaseObserver`

```python
class BaseObserver(EventDispatcher):
    def __init__(
        self,
        emitter_class: type[EventEmitter],
        *,
        timeout: float = DEFAULT_OBSERVER_TIMEOUT,
    ) -> None: ...
```

`BaseObserver` coordinates watches, handler sets, and emitter threads for a supplied emitter class. Handler registration per watch is set-based, so registering the same handler more than once for the same watch collapses to one entry. `src.watchdog.observers.api.BaseObserver.emitters -> set[EventEmitter]` returns the live set of emitters currently owned by the observer.

Key methods:

```python
def schedule(
    self,
    event_handler: FileSystemEventHandler,
    path: str | pathlib.Path,
    *,
    recursive: bool = False,
    event_filter: list[type[FileSystemEvent]] | None = None,
    follow_symlink: bool = False,
) -> ObservedWatch: ...

def start(self) -> None: ...
def add_handler_for_watch(self, event_handler: FileSystemEventHandler, watch: ObservedWatch) -> None: ...
def remove_handler_for_watch(self, event_handler: FileSystemEventHandler, watch: ObservedWatch) -> None: ...
def unschedule(self, watch: ObservedWatch) -> None: ...
def unschedule_all(self) -> None: ...
```

`src.watchdog.observers.api.BaseObserver.schedule` creates an `ObservedWatch`, registers the handler, and returns the watch. Compatible emitter classes must accept `(event_queue, watch, *, timeout, event_filter)`; new emitters receive `self.event_queue`, the watch, `timeout=self.timeout`, and the same event filter. An equal already-scheduled watch reuses its emitter. If the observer is already running, a newly created emitter is started immediately; otherwise it starts when `src.watchdog.observers.api.BaseObserver.start` is called. If emitter startup fails, the exception propagates and no failed emitter remains in `emitters`; existing handler association for that watch is not required to be rolled back before a later successful schedule.

`src.watchdog.observers.api.BaseObserver.start` starts all currently owned emitters before starting the dispatcher thread. If an emitter fails to start, that emitter is removed and the original exception is re-raised.

`src.watchdog.observers.api.BaseObserver.add_handler_for_watch` adds a handler to the watch’s handler set. `src.watchdog.observers.api.BaseObserver.remove_handler_for_watch` removes it; removing a handler that is not present raises `KeyError`.

`src.watchdog.observers.api.BaseObserver.unschedule` removes the watch’s handlers, stops and joins its emitter, and removes the watch. Unknown watches raise `KeyError`. `src.watchdog.observers.api.BaseObserver.unschedule_all` clears all handler registrations, stops and joins all emitters, clears emitter mappings, and leaves the observer reusable for future `schedule()` calls. `BaseObserver.stop()` uses `EventDispatcher.stop`; its thread-stop hook calls `unschedule_all()`, so stopping the observer also shuts down owned emitters and clears scheduled watches.

Dispatch consumes one queue entry at a time. `EventDispatcher.stop_event` is ignored and returns immediately. Normal `(event, watch)` entries are dispatched only to handlers still registered for that watch at dispatch time; handlers may remove themselves or unschedule the watch during a callback without deadlocking, and removed handlers are not called again for that same queued event. Handler order is not guaranteed because handlers are stored in a set. After a normal entry is processed, `BaseObserver.dispatch_events()` marks it done with `event_queue.task_done()`; the stop sentinel is not dispatched to handlers.

Exact symbol coverage: `src.watchdog.observers.api.BaseObserver`, `src.watchdog.observers.api.EventDispatcher`, `src.watchdog.observers.api.EventEmitter`, `src.watchdog.observers.api.ObservedWatch`, `src.watchdog.observers.api.BaseObserver.add_handler_for_watch`, `src.watchdog.observers.api.BaseObserver.emitters`, `src.watchdog.observers.api.BaseObserver.remove_handler_for_watch`, `src.watchdog.observers.api.BaseObserver.schedule`, `src.watchdog.observers.api.BaseObserver.start`, `src.watchdog.observers.api.BaseObserver.unschedule`, `src.watchdog.observers.api.BaseObserver.unschedule_all`, `src.watchdog.observers.api.EventDispatcher.event_queue`, `src.watchdog.observers.api.EventDispatcher.stop`, `src.watchdog.observers.api.EventEmitter.queue_event`, `src.watchdog.observers.api.EventEmitter.watch`, `src.watchdog.observers.api.ObservedWatch.__eq__`, `src.watchdog.observers.api.ObservedWatch.__ne__`, `src.watchdog.observers.api.ObservedWatch.__repr__`, `src.watchdog.observers.api.ObservedWatch.path`.

## Automatic platform observer selection

This ability provides watchdog’s default cross-platform observer entry point: importing `watchdog.observers` selects one concrete observer class for the current runtime, while `watchdog.utils.platform` exposes the OS-family predicates that drive that selection.

### Component: Public observer entry points

#### `Observer`

**Import Path**: `from watchdog.observers import Observer`

`Observer` is a module attribute bound to a concrete observer **class object** when `watchdog.observers` is imported. It is not a wrapper instance and not a per-call factory. Calling `Observer(timeout=...)` constructs the selected backend observer, which must implement the shared `BaseObserver` scheduling, emitter, lifecycle, and dispatch API described in the observer scheduling/dispatch ability.

Selection uses the platform predicates below and chooses a backend as follows:

- Linux: try the native `InotifyObserver`. If importing it raises `watchdog.utils.UnsupportedLibcError`, suppress that exception silently and fall through to polling; this Linux fallback does not issue a warning.
- macOS/Darwin: try `FSEventsObserver`; if that fails, try `KqueueObserver`. If kqueue succeeds, emit exactly `warnings.warn("Failed to import fsevents. Fall back to kqueue", stacklevel=1)` and use kqueue. If both fail, emit exactly `warnings.warn("Failed to import fsevents and kqueue. Fall back to polling.", stacklevel=1)` and fall through to polling.
- Windows: try `WindowsApiObserver`; if importing it fails, emit exactly `warnings.warn("Failed to import `read_directory_changes`. Fall back to polling.", stacklevel=1)` and fall through to polling.
- BSD: import and return `KqueueObserver` directly. This branch does not wrap import failure in warning-and-polling fallback logic.
- Any unrecognized platform, or any branch that explicitly falls through, uses `PollingObserver` from the polling backend. `PollingObserver` is the portable snapshot-based fallback and must still expose the standard observer API.

#### `ObserverType`

**Import Path**: `from watchdog.observers import ObserverType`

`watchdog.observers` also defines `ObserverType` as an importable module attribute for typing observer classes, even though `Observer` is the primary public runtime entry point.

**Signature**:
```python
class ObserverType(Protocol):
    def __call__(self, *, timeout: float = ...) -> BaseObserver: ...
```

The protocol describes a callable observer class whose constructor accepts keyword-only `timeout` and returns a `BaseObserver`-compatible instance. Public modules may use this name for annotations, so it must exist at `watchdog.observers.ObserverType`.

### Component: Platform detection helpers

**Import Path**: `from watchdog.utils import platform`
**Access form**: `platform.is_linux()`, `platform.is_bsd()`, `platform.is_darwin()`, `platform.is_windows()`

The four platform predicates are zero-argument functions returning `bool`. They compare against a normalized platform name computed once at `watchdog.utils.platform` import time from `sys.platform`; changing `sys.platform` after import does not change their answers unless the module is reloaded. They only classify the OS family and do not probe whether native observer libraries are usable.

#### Function: `src.watchdog.utils.platform.is_linux`

**Signature**:
```python
def is_linux() -> bool: ...
```

Returns `True` when the cached platform family is Linux. `sys.platform` values starting with `"linux"` are classified as Linux.

#### Function: `src.watchdog.utils.platform.is_bsd`

**Signature**:
```python
def is_bsd() -> bool: ...
```

Returns `True` when the cached platform family is BSD. `sys.platform` values starting with `"dragonfly"`, `"freebsd"`, `"netbsd"`, `"openbsd"`, or `"bsd"` are classified as BSD.

#### Function: `src.watchdog.utils.platform.is_darwin`

**Signature**:
```python
def is_darwin() -> bool: ...
```

Returns `True` when the cached platform family is Darwin/macOS. `sys.platform` values starting with `"darwin"` are classified as Darwin.

#### Function: `src.watchdog.utils.platform.is_windows`

**Signature**:
```python
def is_windows() -> bool: ...
```

Returns `True` when the cached platform family is Windows. `sys.platform` values starting with `"win"` are classified as Windows.

**Unknown platform behavior**: platform names that match none of the recognized prefixes are classified internally as unknown. In observer selection, that means no native branch is chosen and the default `Observer` resolves to the polling backend rather than raising solely because the platform is unrecognized.

## Native filesystem backends

Watchdog’s native backends translate OS-specific notifications into the shared observer/event model. The public observer classes inherit the standard `BaseObserver` scheduling API; backend emitters feed normalized `watchdog.events` objects into the common event queue.

### Component: Linux `inotify` watch groups and observer

**Import Path**: `from watchdog.observers.inotify import InotifyWatchGroup, InotifyObserver`

The `src.watchdog.observers.inotify.InotifyWatchGroup` qualified name refers to the same public `watchdog.observers.inotify.InotifyWatchGroup` class.

#### Class: `InotifyWatchGroup`

```python
class InotifyWatchGroup(WatchCallback):
    def __init__(
        self,
        _inotify_fd: InotifyFD,
        path: bytes,
        *,
        event_mask: Mask,
        is_recursive: bool = False,
        follow_symlink: bool = False,
    ) -> None: ...
```

`_inotify_fd` and `path` are positional dataclass fields; `event_mask`, `is_recursive`, and `follow_symlink` are keyword-only fields. Construction immediately activates the group. If `follow_symlink=False`, the effective mask includes `IN_DONT_FOLLOW`; if `True`, that bit is removed.

**Methods and properties**

```python
@property
def is_active(self) -> bool: ...

def read_event(self) -> GroupedInotifyEvent | None: ...

def deactivate(self) -> None: ...
```

- `src.watchdog.observers.inotify.InotifyWatchGroup.is_active` is `True` while the group has active callbacks and becomes `False` after `src.watchdog.observers.inotify.InotifyWatchGroup.deactivate`.
- `src.watchdog.observers.inotify.InotifyWatchGroup.read_event` returns either:
  - a `PathedInotifyEvent` single-event object with `.ev: InotifyEvent` and `.path: bytes`,
  - a two-item tuple `(from_event, to_event)` of `PathedInotifyEvent` objects for a paired internal move, or
  - `None` after the underlying move/event queue has been closed.
  The helper return types are importable as `from watchdog.observers.inotify_move_event_grouper import PathedInotifyEvent, GroupedInotifyEvent`; `PathedInotifyEvent` behaves as a named tuple with fields `ev` and `path`.
- `deactivate()` removes the group’s callbacks/watches, closes the move-event buffer, leaves `is_active` false, and clears the group’s watch-to-path and path-to-watch callback maps.

**Behavior notes**

Recursive groups watch existing subdirectories and, when a directory appears or is moved into the tree, later expose create-style sub-events for existing descendants. Move pairing is per watch group: multiple groups may share one `InotifyFD` while remaining independent, so a file-specific group can continue reporting events at its original watched file path while a recursive root group tracks the moved path. When `follow_symlink=True` and the watched root is a symlink, returned `.path` values are expressed under the symlink watch root rather than the real target path.

#### Class: `InotifyObserver`

```python
class InotifyObserver(BaseObserver):
    def __init__(self, *, timeout: float = DEFAULT_OBSERVER_TIMEOUT, generate_full_events: bool = False) -> None: ...
```

`src.watchdog.observers.inotify.InotifyObserver` is the Linux native observer class. It is a `BaseObserver` configured with the normal inotify emitter, or with the full-events emitter when `generate_full_events=True`.

Default unmatched move handling is create/delete-like: a move into the watched tree emits a created event for the destination, and a move out emits a deleted event for the source. In full-events mode, unmatched endpoints are still reported as moved events: move-into-watch emits `FileMovedEvent`/`DirMovedEvent` with `src_path == ""` and `dest_path` set; move-out-of-watch emits the same event type with `src_path` set and `dest_path == ""`.

Linux event translation follows these observable rules: paired moves produce `FileMovedEvent` or `DirMovedEvent` plus parent `DirModifiedEvent`s for source and destination parents; recursive directory moves additionally produce synthetic sub-move events. Creates/deletes emit the matching file or directory event plus a parent `DirModifiedEvent`; file open, close-write, and close-without-write map to `FileOpenedEvent`, `FileClosedEvent`, and `FileClosedNoWriteEvent`. Deletion of the watched root emits a deleted event for the watched path and stops the emitter.

### Component: Low-level Linux `inotify` descriptor and native event objects

**Import Path**: `from watchdog.observers.inotify_c import InotifyFD, InotifyEvent`

#### Class: `InotifyFD`

```python
class InotifyFD(BaseThread):
    def __init__(self) -> None: ...

    @classmethod
    def get_instance(cls) -> InotifyFD: ...

    def close(self) -> None: ...

    @staticmethod
    def _raise_error(*, ignore_invalid_argument: bool = False) -> None: ...
```

`src.watchdog.observers.inotify_c.InotifyFD` owns the process-wide inotify file descriptor and dispatches raw events to registered callbacks. The module creates the singleton during import. `src.watchdog.observers.inotify_c.InotifyFD.get_instance` returns that persistent singleton, creating and starting it on first creation.

`src.watchdog.observers.inotify_c.InotifyFD.close` is idempotent: shutdown work is performed once, all watch records are cleared, removed-watch callbacks are invoked after releasing the internal lock, and a blocked reader is woken before resources are finally closed.

`src.watchdog.observers.inotify_c.InotifyFD._raise_error` maps the current `ctypes.get_errno()` as follows:
- `errno.ENOSPC` raises `OSError(errno.ENOSPC, "inotify watch limit reached")`.
- `errno.EMFILE` raises `OSError(errno.EMFILE, "inotify instance limit reached")`.
- `errno.EINVAL` returns silently only when `ignore_invalid_argument=True`.
- `errno.EACCES` returns silently.
- any other errno raises `OSError(err, os.strerror(err))`.

#### Class: `InotifyEvent`

```python
@dataclass(unsafe_hash=True, frozen=True)
class InotifyEvent:
    wd: WatchDescriptor
    mask: Mask
    cookie: int
    name: bytes

    @property
    def is_move(self) -> bool: ...
```

`src.watchdog.observers.inotify_c.InotifyEvent` is the immutable value object for one parsed native event. Equality and hashing are value-based over `wd`, `mask`, `cookie`, and `name`; `repr(event)` must handle non-ASCII byte names by filesystem-decoding the name.

Important boolean properties are derived from the mask: `is_moved_from`, `is_moved_to`, `src.watchdog.observers.inotify_c.InotifyEvent.is_move`, `is_directory`, `is_create`, `is_delete`, `is_delete_self`, `is_modify`, `is_attrib`, `is_open`, `is_close_write`, `is_close_nowrite`, `is_move_self`, and `is_ignored`. `is_move` is true for either side of an inotify move pair. `is_directory` is true for `IN_ISDIR`, and also for delete-self or move-self events where the kernel does not provide directory metadata.

### Component: Linux move grouping support

`src.watchdog.observers.inotify_move_event_grouper.InotifyMoveEventGrouper` is supporting infrastructure used by `InotifyWatchGroup`; it should not be treated as the primary public API for watching. Its exposed role is that unmatched `IN_MOVED_FROM` events are delayed for about `0.5` seconds, a later `IN_MOVED_TO` with the same cookie is paired with it, and shutdown makes pending reads return `None`. `src.watchdog.observers.inotify_move_event_grouper.InotifyMoveEventGrouper.read_event` supplies the values returned by `InotifyWatchGroup.read_event`, and `src.watchdog.observers.inotify_move_event_grouper.InotifyMoveEventGrouper.close` closes that delayed queue during watch-group deactivation.

### Component: macOS FSEvents backend

**Import Path**: `from watchdog.observers.fsevents import FSEventsEmitter, FSEventsObserver`

```python
class FSEventsEmitter(EventEmitter):
    def __init__(
        self,
        event_queue: EventQueue,
        watch: ObservedWatch,
        *,
        timeout: float = DEFAULT_EMITTER_TIMEOUT,
        event_filter: list[type[FileSystemEvent]] | None = None,
        suppress_history: bool = False,
    ) -> None: ...

class FSEventsObserver(BaseObserver):
    def __init__(self, *, timeout: float = DEFAULT_OBSERVER_TIMEOUT) -> None: ...
```

`FSEventsObserver` is a `BaseObserver` configured with `FSEventsEmitter`. Its `schedule(...)` accepts the normal observer arguments and normalizes string paths to Unicode NFC before delegating.

`FSEventsEmitter` translates native created/removed/modified/renamed/root-changed events into the common event classes. Because FSEvents streams are inherently recursive, non-recursive watches drop events whose source or move destination is below, rather than directly inside, the watched directory. If `suppress_history=True`, the emitter snapshots the watched tree at start and suppresses historic created events for items already present. Root changes emit `DirDeletedEvent(self.watch.path)` and stop the emitter. Stopping the emitter is safe to call repeatedly and must not log callback exceptions while queued native events are being drained.

### Component: Windows ReadDirectoryChangesW backend

**Import Path**: `from watchdog.observers.read_directory_changes import WindowsApiEmitter, WindowsApiObserver`

```python
class WindowsApiEmitter(EventEmitter):
    def __init__(
        self,
        event_queue: EventQueue,
        watch: ObservedWatch,
        *,
        timeout: float = DEFAULT_EMITTER_TIMEOUT,
        event_filter: list[type[FileSystemEvent]] | None = None,
    ) -> None: ...

class WindowsApiObserver(BaseObserver):
    def __init__(self, *, timeout: float = DEFAULT_OBSERVER_TIMEOUT) -> None: ...
```

`WindowsApiObserver` is a `BaseObserver` configured with `WindowsApiEmitter`. The emitter opens a directory handle on thread start and closes it on stop. Native old-name/new-name rename records are paired into `FileMovedEvent` or `DirMovedEvent`; recursive directory moves also generate synthetic sub-move events. Added paths become file or directory created events, with recursive synthetic sub-created events for new directories. Removed paths become `FileDeletedEvent`; removal of the watched root emits `DirDeletedEvent(self.watch.path)` and stops the emitter.

### Component: BSD/macOS kqueue backend

The kqueue backend provides the same observer/emitter role for systems where kqueue is selected. It should preserve the standard `BaseObserver` API and normalized event model, but no additional kqueue-specific constructor or helper contract is required here beyond the platform-selection integration described for observers.

## Polling and snapshot-based watching

This ability provides watchdog’s platform-independent watcher: polling emitters periodically snapshot a watched directory tree, diff successive snapshots, and enqueue the same normalized filesystem events used by native observer backends. It also supports virtual filesystems by accepting caller-supplied `stat` and `listdir` functions.

### Component: Polling observers

**Import Path**: `from watchdog.observers.polling import PollingEmitter, PollingObserver, PollingObserverVFS`

#### Class: `PollingEmitter`

```python
class PollingEmitter(EventEmitter):
    def __init__(
        self,
        event_queue: EventQueue,
        watch: ObservedWatch,
        *,
        timeout: float = DEFAULT_EMITTER_TIMEOUT,
        event_filter: list[type[FileSystemEvent]] | None = None,
        stat: Callable[[str], os.stat_result] = os.stat,
        listdir: Callable[[str | None], Iterator[os.DirEntry]] = os.scandir,
    ) -> None: ...
```

`PollingEmitter` is the event-producing thread used by polling watches. It uses `watch.path` as the snapshot root and `watch.is_recursive` to decide whether descendants are included. The inherited `EventEmitter.queue_event()` path is used for all emitted events, so `event_filter` behavior is the standard observer API filtering by event class.

**Lifecycle and behavior:**
- Before polling begins, `on_thread_start()` immediately captures the baseline `DirectorySnapshot`. Exceptions from this initial snapshot are not converted into filesystem events; they propagate through thread startup.
- Each later `queue_events(timeout)` cycle waits for `timeout` seconds, captures a new snapshot, computes `DirectorySnapshotDiff(previous, current)`, then updates the stored snapshot.
- Within one poll cycle, events are queued in this order: `FileDeletedEvent` for `files_deleted`, `FileModifiedEvent` for `files_modified`, `FileCreatedEvent` for `files_created`, `FileMovedEvent` for `files_moved`, then `DirDeletedEvent`, `DirModifiedEvent`, `DirCreatedEvent`, and `DirMovedEvent` for the corresponding directory buckets.
- If a later snapshot raises `OSError`, the emitter queues `DirDeletedEvent(self.watch.path)`, stops itself, and returns.
- Because the root path is included in snapshots, changes to a watched directory’s contents can produce a `DirModifiedEvent` for the watched root, and removal of the watched root is reported against `self.watch.path`.

#### Class: `PollingObserver`

```python
class PollingObserver(BaseObserver):
    def __init__(self, *, timeout: float = DEFAULT_OBSERVER_TIMEOUT) -> None: ...
```

`PollingObserver` is the canonical fallback observer class for polling-based monitoring. It preserves the normal `BaseObserver` scheduling/dispatch API and constructs `PollingEmitter` instances for scheduled watches. The observer `timeout` is passed through as the polling interval used by emitters.

#### Class: `PollingObserverVFS`

```python
class PollingObserverVFS(BaseObserver):
    def __init__(
        self,
        stat: Callable[[str], os.stat_result],
        listdir: Callable[[str | None], Iterator[os.DirEntry]],
        *,
        polling_interval: int = 1,
    ) -> None: ...
```

`PollingObserverVFS` preserves the same observer API as `PollingObserver` but changes emitter construction so every `PollingEmitter` receives the supplied `stat` and `listdir` callables.

**Callable requirements:**
- `stat(path)` must return an `os.stat_result`-like object with at least `st_dev`, `st_ino`, `st_mode`, `st_mtime`, and `st_size` attributes.
- `listdir(path)` must be `os.scandir`-like: it is iterated for entries exposing a `.name` attribute used to form child paths.
- `polling_interval` defaults to `1` second and is used as the observer/emitter timeout.

### Component: Directory snapshots used by polling

**Import Path**: `from watchdog.utils.dirsnapshot import DirectorySnapshot, DirectorySnapshotDiff, EmptyDirectorySnapshot`

#### Class: `DirectorySnapshot`

```python
class DirectorySnapshot:
    def __init__(
        self,
        path: str,
        *,
        recursive: bool = True,
        stat: Callable[[str], os.stat_result] = os.stat,
        listdir: Callable[[str | None], Iterator[os.DirEntry]] = os.scandir,
    ) -> None: ...
```

A `DirectorySnapshot` records stat metadata for `path` and, when `recursive=True`, its descendants. The root path itself is always included.

**Public accessors:**
```python
@property
def paths(self) -> set[bytes | str]: ...
def path(self, uid: tuple[int, int]) -> bytes | str | None: ...
def inode(self, path: bytes | str) -> tuple[int, int]: ...
def isdir(self, path: bytes | str) -> bool: ...
def mtime(self, path: bytes | str) -> float: ...
def size(self, path: bytes | str) -> int: ...
def stat_info(self, path: bytes | str) -> os.stat_result: ...
def __sub__(self, previous_dirsnap: DirectorySnapshot) -> DirectorySnapshotDiff: ...
```

`inode(path)` returns `(st_ino, st_dev)`, which is the default identity used by diffs. `path(uid)` performs the reverse lookup and returns `None` for an unknown identity. `snapshot - previous_snapshot` is equivalent to `DirectorySnapshotDiff(previous_snapshot, snapshot)`. Snapshot instances are pickleable. During traversal, transient missing/replaced directories are treated as empty, per-entry stat failures are skipped, and unreadable recursive subtrees are skipped rather than aborting snapshot creation.

#### Class: `DirectorySnapshotDiff`

```python
class DirectorySnapshotDiff:
    def __init__(
        self,
        ref: DirectorySnapshot,
        snapshot: DirectorySnapshot,
        *,
        ignore_device: bool = False,
    ) -> None: ...
```

Compares an earlier `ref` snapshot to a later `snapshot` and exposes concrete list-valued buckets:

- `files_created: list[bytes | str]`
- `files_deleted: list[bytes | str]`
- `files_modified: list[bytes | str]`
- `files_moved: list[tuple[bytes | str, bytes | str]]`
- `dirs_created: list[bytes | str]`
- `dirs_deleted: list[bytes | str]`
- `dirs_modified: list[bytes | str]`
- `dirs_moved: list[tuple[bytes | str, bytes | str]]`

Moved buckets contain `(old_path, new_path)` tuples. The buckets are lists, not sets or lazy iterables; simple single-change results are exposed directly as one-item lists such as `[path]` or `[(old_path, new_path)]`.

**Diff semantics:**
- Created and deleted paths are first based on set differences between `snapshot.paths` and `ref.paths`.
- A path present in both snapshots but with a changed identity is also treated as deleted and created before move classification. By default identity is `(st_ino, st_dev)`; with `ignore_device=True`, identity comparison uses only `st_ino`.
- Move detection is identity-based, so moves across filesystem boundaries can degrade into delete/create results.
- Modification detection uses `mtime` or `size` changes. If a moved item is also modified, the modified bucket reports the old path.
- `__len__()` returns the total number of entries across all file and directory buckets.
- `__str__()` delegates to `__repr__()`. `repr(diff)` is a count summary in the form `"<DirectorySnapshotDiff files(created=C, deleted=D, modified=M, moved=V), folders(created=C, deleted=D, modified=M, moved=V)>"`.

#### Nested class: `DirectorySnapshotDiff.ContextManager`

```python
class DirectorySnapshotDiff.ContextManager:
    def __init__(
        self,
        path: str,
        *,
        recursive: bool = True,
        stat: Callable[[str], os.stat_result] = os.stat,
        listdir: Callable[[str | None], Iterator[os.DirEntry]] = os.scandir,
        ignore_device: bool = False,
    ) -> None: ...
```

A convenience wrapper for before/after comparisons around a `with` block. `__enter__()` captures `pre_snapshot` and returns `None`; `__exit__()` captures `post_snapshot` and stores `diff` as a `DirectorySnapshotDiff(pre_snapshot, post_snapshot, ignore_device=ignore_device)`. `get_snapshot() -> DirectorySnapshot` uses the same constructor parameters stored on the manager.

#### Class: `EmptyDirectorySnapshot`

```python
class EmptyDirectorySnapshot(DirectorySnapshot):
    def __init__(self) -> None: ...
```

`EmptyDirectorySnapshot` behaves as an empty `DirectorySnapshot` baseline. Its `paths` property always returns `set()`, `path(...)` always returns `None`, and `repr(EmptyDirectorySnapshot())` is exactly `"{}"`. Diffing it against a real snapshot reports every path in the real snapshot as created, including the snapshot root in `dirs_created` when the root is a directory.

## Directory snapshot differencing

This ability captures a directory tree as path-to-stat state and compares two captures to report created, deleted, modified, and moved files or directories. It is the diff engine consumed by polling-style observers, including both `files_moved` and `dirs_moved` buckets for move-event generation.

### Component: Public snapshot API

**Import Path**: `from watchdog.utils.dirsnapshot import DirectorySnapshot, EmptyDirectorySnapshot`

#### Class: `DirectorySnapshot` (`src.watchdog.utils.dirsnapshot.DirectorySnapshot`)

```python
class DirectorySnapshot:
    def __init__(
        self,
        path: str,
        *,
        recursive: bool = True,
        stat: Callable[[str], os.stat_result] = os.stat,
        listdir: Callable[[str | None], Iterator[os.DirEntry]] = os.scandir,
    ) -> None: ...
```

A `DirectorySnapshot` records the root `path` itself and, when `recursive=True`, records descendants discovered below it. The constructor calls the configured `stat(path)` for the root before walking; root-level `stat` failures propagate. The snapshot identity exposed by `inode()` is always the tuple `(st_ino, st_dev)`.

Important members:

```python
def walk(self, root: str) -> Iterator[tuple[str, os.stat_result]]: ...
def inode(self, path: bytes | str) -> tuple[int, int]: ...
def path(self, uid: tuple[int, int]) -> bytes | str | None: ...
def isdir(self, path: bytes | str) -> bool: ...
def mtime(self, path: bytes | str) -> float: ...
def size(self, path: bytes | str) -> int: ...
def stat_info(self, path: bytes | str) -> os.stat_result: ...
def __sub__(self, previous_dirsnap: DirectorySnapshot) -> DirectorySnapshotDiff: ...
def __repr__(self) -> str: ...
def __str__(self) -> str: ...
```

- `paths -> set[bytes | str]` returns a fresh set containing all recorded paths, not a live view.
- `src.watchdog.utils.dirsnapshot.DirectorySnapshot.inode` returns `(st_ino, st_dev)` for a recorded path and raises the normal mapping error if the path was not captured.
- `src.watchdog.utils.dirsnapshot.DirectorySnapshot.path` performs the reverse lookup for that `(inode, device)` tuple and returns `None` when unknown.
- `stat_info(path)` returns the stored `os.stat_result`; `isdir`, `mtime`, and `size` derive from that stored value.
- `src.watchdog.utils.dirsnapshot.DirectorySnapshot.walk` yields child `(path, stat_result)` pairs. During walking, child `stat()` failures are suppressed. `listdir(root)` errors with `errno.ENOENT`, `errno.ENOTDIR`, or `errno.EINVAL` make that directory behave as empty; other listing errors propagate. Unreadable recursive subtrees are skipped rather than aborting the entire snapshot.
- `snapshot - previous` is equivalent to `DirectorySnapshotDiff(previous, snapshot)`.
- `repr(snapshot)` returns `str` of the snapshot’s stored path/stat mapping, and `str(snapshot)` delegates to `repr(snapshot)`.

#### Class: `EmptyDirectorySnapshot` (`src.watchdog.utils.dirsnapshot.EmptyDirectorySnapshot`)

```python
class EmptyDirectorySnapshot(DirectorySnapshot):
    def __init__(self) -> None: ...

    @staticmethod
    def path(_: Any) -> None: ...
```

`EmptyDirectorySnapshot` is an explicit empty baseline. It intentionally exposes only the minimal empty-snapshot surface: `paths` returns `set()`, `src.watchdog.utils.dirsnapshot.EmptyDirectorySnapshot.path` always returns `None`, and the inherited representation renders exactly as `'{}'` for both `repr(empty)` and `str(empty)`. It is not a normal captured tree with `recursive`, `stat`, `listdir`, or inode reverse-lookups populated. Using it as the reference snapshot makes every path in a real later snapshot appear as created; because `DirectorySnapshot` includes the root, the root directory appears in `dirs_created`.

### Component: Snapshot differencing

**Import Path**: `from watchdog.utils.dirsnapshot import DirectorySnapshotDiff`

#### Class: `DirectorySnapshotDiff` (`src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff`)

```python
class DirectorySnapshotDiff:
    def __init__(
        self,
        ref: DirectorySnapshot,
        snapshot: DirectorySnapshot,
        *,
        ignore_device: bool = False,
    ) -> None: ...
```

Compares `ref` as the earlier snapshot to `snapshot` as the later snapshot. Results are exposed as list properties; bucket ordering is not a general contract because the buckets are derived from set-style comparisons, so callers should not depend on stable ordering except for singleton results.

Public result buckets:

- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.files_created -> list[bytes | str]`
- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.files_deleted -> list[bytes | str]`
- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.files_modified -> list[bytes | str]`
- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.files_moved -> list[tuple[bytes | str, bytes | str]]`
- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.dirs_created -> list[bytes | str]`
- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.dirs_deleted -> list[bytes | str]`
- `src.watchdog.utils.dirsnapshot.DirectorySnapshotDiff.dirs_modified -> list[bytes | str]`
- `DirectorySnapshotDiff.dirs_moved -> list[tuple[bytes | str, bytes | str]]`

Moved buckets contain `(old_path, new_path)` tuples. Move detection is inode-based and works only when identity can be matched across snapshots; crossing filesystem boundaries can be reported as delete/create instead of move. `ignore_device=False` uses full `(st_ino, st_dev)` identity. With `ignore_device=True`, diff classification compares only `st_ino` for unchanged/modified-path identity checks, but `DirectorySnapshot.inode()` and `DirectorySnapshot.path()` still use and accept `(st_ino, st_dev)` tuples.

Modification detection reports paths whose stored `mtime` or `size` changed. For a moved item that also changed, the modified bucket contains the old path. Directory metadata changes are included, so creating or moving children can also mark the containing directory, including the watched root, as modified.

Additional behavior:

```python
def __len__(self) -> int: ...
def __repr__(self) -> str: ...
def __str__(self) -> str: ...
```

- `len(diff)` is the sum of the lengths of all eight buckets: created/deleted/modified/moved for files plus created/deleted/modified/moved for directories. A single filesystem operation may therefore contribute more than one count.
- `repr(diff)` has the exact summary form `"<DirectorySnapshotDiff files(created={fc}, deleted={fd}, modified={fm}, moved={fmo}), folders(created={dc}, deleted={dd}, modified={dm}, moved={dmo})>"`, where each placeholder is the corresponding bucket length.
- `str(diff)` delegates to `repr(diff)`.

#### Context manager: `DirectorySnapshotDiff.ContextManager`

```python
class DirectorySnapshotDiff.ContextManager:
    def __init__(
        self,
        path: str,
        *,
        recursive: bool = True,
        stat: Callable[[str], os.stat_result] = os.stat,
        listdir: Callable[[str | None], Iterator[os.DirEntry]] = os.scandir,
        ignore_device: bool = False,
    ) -> None: ...

    def __enter__(self) -> None: ...
    def __exit__(self, *args: object) -> None: ...
    def get_snapshot(self) -> DirectorySnapshot: ...
```

This helper captures a before/after diff around a `with` block. `__enter__()` returns `None` and stores `self.pre_snapshot`. `__exit__()` stores `self.post_snapshot` and `self.diff`, where `diff` is `DirectorySnapshotDiff(self.pre_snapshot, self.post_snapshot, ignore_device=self.ignore_device)`. `get_snapshot()` constructs a fresh `DirectorySnapshot` using the manager’s stored `path`, `recursive`, `stat`, and `listdir` values.

Compatibility note: the public import path above is the supported path for these classes; the fully qualified source-symbol names `src.watchdog.utils.dirsnapshot.DirectorySnapshot.walk`, `src.watchdog.utils.dirsnapshot.DirectorySnapshot.inode`, `src.watchdog.utils.dirsnapshot.DirectorySnapshot.path`, and `src.watchdog.utils.dirsnapshot.EmptyDirectorySnapshot.path` refer to the public methods documented here.

## Watchmedo command-line workflows

`watchmedo` is watchdog’s command-line layer for logging filesystem events, running shell commands on matching changes, supervising auto-restarted subprocesses, and launching YAML-configured trick workflows with selectable observer backends.

### Component: Public module surface and shared CLI behavior

**Import Path**: `from watchdog import watchmedo`

`watchmedo.cli` is a module-level `argparse.ArgumentParser`. Public callers may use `watchmedo.cli.parse_args(...)`; parsed subcommands set `args.top_command`, `args.func`, and a per-subcommand `args.verbosity` populated by injected mutually exclusive `-q/--quiet` and `-v/--verbose` options. The verbosity options append `-1` or `1`, respectively; repeated same-side flags may reach log-level validation, while mixed quiet/verbose combinations can be rejected by argparse first.

```python
def main() -> int: ...
```

`watchmedo.main()` parses `watchmedo.cli`, prints top-level help and returns `1` when no subcommand is supplied, sets `logging.getLogger("watchdog").setLevel(log_level)` before invoking `args.func(args)`, returns `0` on normal command completion, and returns `130` for `KeyboardInterrupt`. If log-level validation raises `watchmedo.LogLevelError`, `main()` prints `Error: <message>` to stderr, prints help for the selected subcommand, and returns `1`.

#### Function: `_get_log_level_from_args`

**Import Path**: primary tested form is `from watchdog import watchmedo`, then `watchmedo._get_log_level_from_args(args)`. The name `src.watchdog.watchmedo._get_log_level_from_args` refers to this same callable in source-qualified documentation.

```python
def _get_log_level_from_args(args: argparse.Namespace) -> str: ...
```

**Parameters:** `args` must expose `verbosity`, normally `None` or a list of `-1`/`1` values from a subcommand parser.

**Returns:** exactly one of `"ERROR"`, `"WARNING"`, `"INFO"`, or `"DEBUG"`: no verbosity gives `"WARNING"`; one quiet gives `"ERROR"`; one verbose gives `"INFO"`; two verbose increments give `"DEBUG"`.

**Raises:** `watchmedo.LogLevelError`. More than one quiet increment raises `"-q/--quiet may be specified only once."`; more than two verbose increments raises `"-v/--verbose may be specified up to 2 times."`.

### Component: File-event logging and shell command workflows

`watchmedo log` sets `args.func is watchmedo.log`. Its positional `directories` uses `nargs="*"` with the parser default string `"."`. Options include `-p/--pattern/--patterns` into `args.patterns` default `"*"`, `-i/--ignore-pattern/--ignore-patterns` into `args.ignore_patterns` default `""`, `-D/--ignore-directories`, `-R/--recursive`, and `--interval/--timeout` into `args.timeout` as `float` default `1.0`. It supports all debug backend flags: polling, kqueue, winapi, fsevents, and inotify. The command constructs a `LoggerTrick`, splits semicolon-separated pattern strings into include/exclude lists, schedules each unique pathname on one observer, starts it, sleeps until `WatchdogShutdownError`, then stops and joins the observer.

`watchmedo shell-command` sets `args.func is watchmedo.shell_command`. Its `directories` parser shape and pattern/ignore/recursive/timeout options match `log`; `--command`/`-c` stores the raw string in `args.command`, preserving shell quotes such that `--command='cmd'` parses as `"'cmd'"`. Falsy `args.command` is normalized to `None` before constructing `ShellCommandTrick`. `-w/--wait` maps to `args.wait_for_process`; `-W/--drop` maps to `args.drop_during_process`. This subcommand only has `--debug-force-polling`; otherwise it uses the platform `Observer`.

### Component: Auto-restart workflow

`watchmedo auto-restart` sets `args.func is watchmedo.auto_restart`. It requires positional `args.command`, stores remaining positional values in `args.command_args`, and stores repeated `-d/--directory` values in `args.directories`; if no directories are supplied, command logic normalizes to `["."]`. Other parser fields include `args.patterns` default `"*"`, `args.ignore_patterns` default `""`, `args.ignore_directories`, `args.recursive`, `args.timeout` default `1.0`, `args.signal` default `"SIGINT"`, `args.kill_after` default `10.0`, `args.debounce_interval` default `0.0`, `args.restart_on_command_exit` default `True` flipped by `--no-restart-on-command-exit`, and `args.debug_force_polling`.

At runtime it selects `PollingObserver` only for `--debug-force-polling`, otherwise `Observer`; resolves `args.signal` by `getattr(signal, name)` for names beginning with `SIG` or `int(args.signal)` otherwise; creates `AutoRestartTrick(command=[args.command, *args.command_args], ...)`; calls `handler.start()` before observing; and always calls `handler.stop()` in `finally`. It installs termination handlers for `SIGTERM`, `SIGINT`, and `SIGHUP` when available; those handlers first set all handled termination signals to `SIG_IGN`, then raise `WatchdogShutdownError`.

### Component: YAML trick CLI workflows

`watchmedo tricks-from` has alias `tricks`; both set `args.func is watchmedo.tricks_from`. Parser fields include `args.files`, `args.python_path` default `"."`, `args.timeout` default `1.0`, `args.recursive` declared with `action="store_true", default=True`, and the full debug backend flag set used by `log`. The command prepends `args.python_path` entries to `sys.path`, creates one observer per config file, raises `OSError(errno.ENOENT, os.strerror(errno.ENOENT), tricks_file)` for a missing file, loads YAML safely, and requires a top-level `"tricks"` key; if absent it raises `KeyError("No 'tricks' key specified in '<path>'.")`. A config-level `"python-path"` extends `sys.path`. Each observer is started after scheduling tricks, then the command sleeps until `WatchdogShutdownError`; shutdown calls `unschedule_all()`, `stop()`, then `join()` on each observer.

`watchmedo tricks-generate-yaml` has alias `generate-tricks-yaml` and sets `args.func is watchmedo.tricks_generate_yaml`. It accepts positional `trick_paths`, `--python-path`, `--append-to-file`, and `-a/--append-only`. It writes generated YAML to stdout unless `--append-to-file` is given. When producing a complete file, or when appending to a file that does not yet exist, it prepends a YAML header containing `python-path` and `tricks:`; append-only stdout omits that header.

## Trick plugins and YAML configuration

`watchmedo` can run plugin-style filesystem handlers (“tricks”) declared in YAML: it loads dotted trick class names, instantiates them from YAML mappings, schedules them on observers, and can generate starter YAML fragments for trick classes.

### Component: Trick base class and YAML fragment generation

#### Class: `src.watchdog.tricks.Trick`

**Import Path**: canonical public form `from watchdog.tricks import Trick`; source-tree form `from src.watchdog.tricks import Trick` is also importable in this repository layout.

**Signature:**
```python
class Trick(PatternMatchingEventHandler):
    def __repr__(self) -> str: ...
    @classmethod
    def generate_yaml(cls) -> str: ...
```

`Trick` defines no constructor of its own. A direct `Trick` subclass that does not override `__init__` inherits `PatternMatchingEventHandler.__init__(*, patterns: list[str] | None = None, ignore_patterns: list[str] | None = None, ignore_directories: bool = False, case_sensitive: bool = False)` and the usual event-filtering dispatch behavior.

**Behavior:**
- `repr(instance)` returns `"<ClassName>"` using the concrete class name.
- `generate_yaml()` returns one multiline YAML list item for the concrete class, using `cls.__module__ + "." + cls.__name__` as the dotted path. For a class whose dotted path is `pkg.mod.MyTrick`, the exact shape is:
  ```yaml
  - pkg.mod.MyTrick:
    args:
    - argument1
    - argument2
    kwargs:
      patterns:
      - "*.py"
      - "*.js"
      ignore_patterns:
      - "version.py"
      ignore_directories: false
  ```
  The returned string includes a trailing newline.
- The YAML-generation command `tricks_generate_yaml` / `generate-tricks-yaml` concatenates these fragments under a `tricks:` header when producing a complete starter file.
- The generated `args:` and `kwargs:` keys are only a starter template. `src.watchdog.watchmedo.schedule_tricks` does **not** interpret those keys specially; a generated file must be edited, or the trick class must accept `args` and `kwargs` keyword parameters.

### Component: Loading YAML configuration

#### Function: `src.watchdog.watchmedo.load_config`

**Import Path**: `from watchdog import watchmedo`, then call `watchmedo.load_config(...)`.

**Signature:**
```python
def load_config(tricks_file_pathname: str) -> dict: ...
```

**Parameters:**
- `tricks_file_pathname`: path to the YAML file.

**Returns:**
- The object returned by `yaml.safe_load(...)`. The function is annotated as returning `dict`, and normal tricks files are mappings, but arbitrary safe YAML can produce other Python values.

**Raises:**
- `ImportError`/`ModuleNotFoundError` if PyYAML is unavailable when the function is called; `yaml` is imported lazily inside the function.
- YAML parser or constructor exceptions from `yaml.safe_load`, including unsafe-object rejection such as `yaml.constructor.ConstructorError` or scanner errors such as `yaml.scanner.ScannerError`.
- File-opening errors from `open(...)` propagate.

**Behavior:**
The file is opened in binary mode, its full contents are read, and those bytes are passed directly to `yaml.safe_load`. Unsafe YAML constructors such as `!!python/object/apply:...` are rejected rather than executed.

### Component: Scheduling configured tricks

#### Function: `src.watchdog.watchmedo.schedule_tricks`

**Import Path**: canonical use is through `from watchdog import watchmedo`, then `watchmedo.schedule_tricks(...)`; source-tree form `from src.watchdog.watchmedo import schedule_tricks` is also importable in this repository layout.

**Signature:**
```python
def schedule_tricks(observer: BaseObserver, tricks: list[dict], pathname: str, *, recursive: bool) -> None: ...
```

**Parameters:**
- `observer`: observer instance exposing `schedule(handler, path, recursive=...)`.
- `tricks`: YAML-decoded list of mappings. Each mapping is iterated with `.items()`; one mapping may contain multiple dotted class entries, and each entry is scheduled independently.
- `pathname`: fallback watch directory.
- `recursive`: passed unchanged to `observer.schedule`.

**Behavior:**
For each `(name, value)` entry, `name` is resolved as a dotted class path, the class is instantiated as `trick_cls(**value)`, and the resulting handler is scheduled. The watched path is `handler.source_directory` only when that attribute exists and is truthy; otherwise `pathname` is used. The function returns `None`, does not deduplicate entries, and does not start, stop, or join the observer.

**Raises:**
Class-resolution/import failures, `TypeError` from non-mapping or invalid constructor values, constructor exceptions, and `observer.schedule(...)` exceptions propagate unchanged.

### Component: `watchmedo tricks-from` command workflow

#### Function: `src.watchdog.watchmedo.tricks_from`

**Import Path**: `from watchdog import watchmedo`, then call `watchmedo.tricks_from(args)`.

**Signature:**
```python
def tricks_from(args: Namespace) -> None: ...
```

**Expected `args` fields:**
- `files: list[str]`
- `python_path: str` path-list string separated by `os.pathsep` (default `"."`)
- `timeout: float` (default `1.0`)
- `recursive: bool` (the registered CLI option is `--recursive`, `action="store_true"`, `default=True`, so parsed CLI usage is effectively recursive by default)
- backend flags: `debug_force_polling`, `debug_force_kqueue`, `debug_force_winapi`, `debug_force_inotify`, `debug_force_fsevents`

**Observer selection precedence:**
The first true debug flag wins in this fixed order: polling, kqueue, Windows API, inotify, FSEvents; otherwise the platform-default `Observer` is used.

**Behavior:**
- The CLI `args.python_path` string is split on `os.pathsep` and those paths are prepended to `sys.path` before trick loading.
- One observer instance is created per config file and kept for shutdown cleanup.
- For each `tricks_file` in `args.files`, processing order is: create `observer_cls(timeout=args.timeout)`, verify the file exists, load it with `src.watchdog.watchmedo.load_config`, read `config["tricks"]`, optionally prepend config `"python-path"` entries to `sys.path`, compute the default watch directory, call `src.watchdog.watchmedo.schedule_tricks`, start the observer, and remember it.
- Config-file `"python-path"` differs from the CLI option: it is passed directly as an iterable of path strings, not split as an `os.pathsep` string.
- The default watch directory is `os.path.dirname(tricks_file)`; if that is empty, it falls back to `os.path.relpath(os.getcwd())`.
- If `args.files` is empty, no observer is created, but the function still enters its sleep loop and exits only when `WatchdogShutdownError` is raised.
- On `WatchdogShutdownError`, cleanup first calls `unschedule_all()` and `stop()` on each remembered observer, then after the exception handler calls `join()` on each observer.

**Raises:**
- Missing config file: `OSError(errno.ENOENT, os.strerror(errno.ENOENT), tricks_file)`.
- Missing top-level `"tricks"` key: `KeyError("No 'tricks' key specified in '<path>'.")`, with the path rendered using `repr`.
- YAML loading, class loading, trick construction, scheduling, observer start, and non-shutdown loop errors propagate unless described above.

A minimal accepted tricks file uses direct constructor keyword mappings, for example:
```yaml
tricks:
- watchdog.tricks.LoggerTrick:
    patterns: ["**/*.py", "**/*.js"]
```

## Built-in automation tricks

Watchdog’s built-in tricks are ready-made `watchdog.tricks.Trick` handlers for logging events, launching shell commands, and supervising a restartable subprocess. They inherit the trick/plugin filtering surface from `Trick`/`PatternMatchingEventHandler`, including pattern matching before `on_any_event()` is invoked, and they inherit `Trick.__repr__()`, which renders instances as `"<ConcreteClassName>"`.

### Component: Shared contracts for built-in tricks

All three public classes are exported from `watchdog.tricks` and can be used directly or through `watchmedo`/YAML trick configuration. The exact logging text for `LoggerTrick` and `AutoRestartTrick` depends on two shared contracts: `repr(trick)` is `"<LoggerTrick>"` or `"<AutoRestartTrick>"`, and event objects use the dataclass-style `repr()` from `watchdog.events`.

### Component: Event-logging trick

**Import Path**: `from watchdog.tricks import LoggerTrick`

#### Class: `src.watchdog.tricks.LoggerTrick`

```python
class LoggerTrick(Trick):
    def __init__(
        self,
        *,
        patterns: list[str] | None = None,
        ignore_patterns: list[str] | None = None,
        ignore_directories: bool = False,
        case_sensitive: bool = False,
    ) -> None: ...
    def on_any_event(self, event: FileSystemEvent) -> None: ...
```

`LoggerTrick` has no extra constructor state beyond the inherited pattern-filtering options.

**`src.watchdog.tricks.LoggerTrick.on_any_event` behavior:**
- Logs every delivered event at `INFO` level through the `watchdog.tricks` module logger.
- The formatted message is exactly `on_any_event(self=<LoggerTrick>, event=<event repr>)` followed by the logger call’s trailing newline. For example, for `FileOpenedEvent("foo/bar.baz")`, the message text is `on_any_event(self=<LoggerTrick>, event=FileOpenedEvent(src_path='foo/bar.baz', dest_path='', event_type='opened', is_directory=False, is_synthetic=False))`.
- Opened events are not suppressed by this trick; if filtering dispatches them to the handler, they are logged.

### Component: Shell-command automation

**Import Path**: `from watchdog.tricks import ShellCommandTrick`

#### Class: `src.watchdog.tricks.ShellCommandTrick`

```python
class ShellCommandTrick(Trick):
    def __init__(
        self,
        shell_command: str | None,
        *,
        patterns: list[str] | None = None,
        ignore_patterns: list[str] | None = None,
        ignore_directories: bool = False,
        wait_for_process: bool = False,
        drop_during_process: bool = False,
    ) -> None: ...
    def on_any_event(self, event: FileSystemEvent) -> None: ...
    def is_process_running(self) -> bool: ...
```

**State:** `shell_command`, `wait_for_process`, and `drop_during_process` preserve constructor values. `process` is the most recently started `subprocess.Popen` object or `None`. Non-blocking launches are also tracked by background watcher objects until the child terminates, so running-state checks remain true while any launched child is still active.

**`src.watchdog.tricks.ShellCommandTrick.on_any_event` behavior:**
- Returns without spawning a process for events whose type is `opened` or `closed_no_write`.
- If `drop_during_process=True` and `src.watchdog.tricks.ShellCommandTrick.is_process_running()` is true, returns early before command interpolation or process launch.
- Builds command variables `watch_src_path`, `watch_dest_path`, `watch_event_type`, and `watch_object` (`"file"` or `"directory"`). Custom command strings are expanded with `string.Template.safe_substitute`, so unknown placeholders are left unchanged rather than raising.
- Launches the expanded command with `subprocess.Popen(command, shell=True)`.
- If `wait_for_process=True`, waits for the child to finish before returning. Otherwise, returns after starting the child and keeps enough background tracking for `is_process_running()` to become false after termination.
- If `shell_command is None`, a shell `echo` command is generated. For event-like objects with a destination-path attribute, the template is exactly `echo "${watch_event_type} ${watch_object} from ${watch_src_path} to ${watch_dest_path}"`; for objects without that attribute, it is `echo "${watch_event_type} ${watch_object} ${watch_src_path}"`. The fallback context initializes `watch_dest_path` to the empty string.

**`src.watchdog.tricks.ShellCommandTrick.is_process_running` behavior:** returns `True` if at least one non-blocking background run is still being watched, or if `process` exists and `process.poll() is None`; otherwise returns `False`.

### Component: Auto-restarting subprocess supervision

**Import Path**: `from watchdog.tricks import AutoRestartTrick`

#### Class: `src.watchdog.tricks.AutoRestartTrick`

```python
class AutoRestartTrick(Trick):
    def __init__(
        self,
        command: list[str],
        *,
        patterns: list[str] | None = None,
        ignore_patterns: list[str] | None = None,
        ignore_directories: bool = False,
        stop_signal: signal.Signals | int = signal.SIGINT,
        kill_after: float | int = 10,
        debounce_interval_seconds: float | int = 0,
        restart_on_command_exit: bool = True,
    ) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def on_any_event(self, event: FileSystemEvent) -> None: ...
```

`command` is preserved as an argv sequence and is launched without `shell=True`. If `stop_signal` is a `signal.Signals` enum, the stored/used value is its integer `.value`; integer signals are used as given. `kill_after` and `debounce_interval_seconds` are numeric second values and may be floats.

**Raises:**
- `ValueError("kill_after must be non-negative.")` when `kill_after < 0`.
- `ValueError("debounce_interval_seconds must be non-negative.")` when `debounce_interval_seconds < 0`.

**State:** `process` is the current `Popen` or `None`; `process_watcher` is the current command-exit watcher or `None`; `event_debouncer` is the current debouncing helper or `None`; `restart_count` starts at `0`.

**`src.watchdog.tricks.AutoRestartTrick.start` behavior:** starts debouncing support first when `debounce_interval_seconds` is nonzero, then immediately launches the subprocess. The initial launch does not increment `restart_count`. If `restart_on_command_exit=True`, natural child exit triggers the same restart cycle used for file-change restarts.

**`src.watchdog.tricks.AutoRestartTrick.on_any_event` behavior:**
- Logs at `INFO` level through the `watchdog.tricks` logger using the same format as `LoggerTrick`, with the class name changed, e.g. `on_any_event(self=<AutoRestartTrick>, event=FileOpenedEvent(src_path='foo/bar.baz', dest_path='', event_type='opened', is_directory=False, is_synthetic=False))`.
- Events of type `opened` or `closed_no_write` are logged but do not restart the subprocess and are safe even before `start()` has initialized process/debounce state.
- Other delivered events either enter the debounce window or restart immediately. Each completed restart cycle stops the current child, starts a new child, and increments `restart_count` by `1`.

**`src.watchdog.tricks.AutoRestartTrick.stop` behavior:** safe to call more than once. It stops future restart work, stops any debouncing helper, terminates the current subprocess, and waits for already-started helper threads to finish. Subprocess termination sends the numeric `stop_signal` first; if the child is still alive after `kill_after` seconds, signal `9` is sent. On POSIX platforms signaling targets the process group; on Windows it targets the process PID.

## Threading and event-processing utilities

These utilities provide watchdog’s shared thread lifecycle primitives, event queues, debounce/process helpers, path filtering, dynamic loading, and small tracing helpers used by observers, tricks, and CLI workflows.

### Component: Stoppable worker threads

#### Class: `BaseThread`

**Import Path**: `from watchdog.utils import BaseThread`

`BaseThread` is the public stoppable thread base exported by `watchdog.utils` (accounting name: `src.watchdog.utils.BaseThread`). It subclasses `threading.Thread`, creates a private stop event during initialization, and runs as a daemon thread. Subclasses are expected to provide their own `run()` method.

```python
class BaseThread(threading.Thread):
    def __init__(self) -> None: ...
    @property
    def stopped_event(self) -> threading.Event: ...
    def should_keep_running(self) -> bool: ...
    def on_thread_stop(self) -> None: ...
    def stop(self) -> None: ...
    def on_thread_start(self) -> None: ...
    def start(self) -> None: ...
```

**Methods and behavior**:
- `src.watchdog.utils.BaseThread.start`: calls `on_thread_start()` immediately before delegating to `threading.Thread.start(self)`.
- `src.watchdog.utils.BaseThread.stop`: sets `stopped_event` and then calls `on_thread_stop()`.
- `should_keep_running()` returns `True` until `stop()` has been called.
- `stopped_event` exposes the underlying `threading.Event` for wait-based loops and shutdown checks.

### Component: Event queues for duplicate suppression and delayed delivery

#### Class: `SkipRepeatsQueue`

**Import Path**: `from watchdog.utils.bricks import SkipRepeatsQueue`

`src.watchdog.utils.bricks.SkipRepeatsQueue` is a `queue.Queue` subclass that suppresses only consecutive duplicate items, preserving normal `Queue` construction such as `SkipRepeatsQueue()` and `SkipRepeatsQueue(maxsize)`.

```python
class SkipRepeatsQueue(queue.Queue):
    def put(self, item: Any, block: bool = True, timeout: float | None = None) -> None: ...
```

`src.watchdog.utils.bricks.SkipRepeatsQueue.put` keeps the standard `Queue.put` positional signature. A new item is enqueued when there is no tracked last item or when `item != last_item`; otherwise the put is ignored. The tracked last item is cleared by `_get()` only when the dequeued object is the same object (`is`) as the tracked item, so the same value may be enqueued again after the previous queued instance has been removed. Non-consecutive duplicates are allowed.

#### Class: `DelayedQueue`

**Import Path**: `from watchdog.utils.delayed_queue import DelayedQueue`

`src.watchdog.utils.delayed_queue.DelayedQueue` is a thread-safe FIFO queue whose head item can optionally be delayed before delivery.

```python
class DelayedQueue(Generic[T]):
    def __init__(self, delay: float) -> None: ...
    def put(self, element: T, *, delay: bool = False) -> None: ...
    def get(self) -> T | None: ...
    def close(self) -> None: ...
    def find(self, predicate: Callable[[T], bool]) -> T | None: ...
    def remove(self, predicate: Callable[[T], bool]) -> T | None: ...
```

**Methods and behavior**:
- `src.watchdog.utils.delayed_queue.DelayedQueue.put`: appends `element`; if `delay=True`, that item is not returned by `get()` until approximately `insertion_time + delay_sec`.
- `src.watchdog.utils.delayed_queue.DelayedQueue.get`: blocks until an item is available or the queue is closed. If the queue has been closed, it returns `None` immediately rather than draining remaining queued items. After waiting for a delayed head item, it returns that item only if it is still the head by object identity (`is`); otherwise it retries.
- `src.watchdog.utils.delayed_queue.DelayedQueue.close`: marks the queue closed and wakes a blocked consumer.
- `find(predicate)` returns the first queued item for which `predicate(item)` is true, ignoring any delay, or `None` if none matches.
- `remove(predicate)` removes and returns the first queued matching item, ignoring any delay, or returns `None` if none matches.

### Component: Debounce and process-lifecycle helpers

`EventDebouncer` is a `BaseThread` helper constructed with a debounce interval and a callback accepting a list of filesystem events. `handle_event(event)` appends events in arrival order and wakes the worker. The worker waits until no new event arrives for the configured interval, then invokes the callback once with the accumulated list. `stop()` follows `BaseThread.stop()` semantics and wakes the condition so the worker can exit without invoking callbacks after shutdown.

`ProcessWatcher` is a `BaseThread` helper constructed with a `subprocess.Popen` object and an optional no-argument termination callback. Its worker polls until the process exits or the watcher is stopped; if the process exits naturally and the watcher has not been stopped, it calls the callback when provided. Callback exceptions are caught and logged rather than escaping the thread.

### Component: Path filtering helpers

**Import Path**: `from watchdog.utils.patterns import _match_path, filter_paths, match_any_paths`

#### Function: `_match_path`

```python
def _match_path(
    raw_path: str,
    included_patterns: set[str],
    excluded_patterns: set[str],
    *,
    case_sensitive: bool,
) -> bool: ...
```

`src.watchdog.utils.patterns._match_path` applies pathlib-style full-path glob matching, not basename-only matching. Case-sensitive matching uses POSIX-style path semantics; case-insensitive matching lowercases include/exclude pattern sets before conflict detection and uses Windows-style path semantics.

**Raises**: `ValueError` when normalized include and exclude pattern sets overlap. The message is exactly `conflicting patterns `{common_patterns}` included and excluded`, where `{common_patterns}` is the repr of the overlapping set.

#### Function: `filter_paths`

```python
def filter_paths(
    paths: Iterable[str],
    *,
    included_patterns: Iterable[str] | None = None,
    excluded_patterns: Iterable[str] | None = None,
    case_sensitive: bool = True,
) -> Iterator[str]: ...
```

`src.watchdog.utils.patterns.filter_paths` yields each input path that matches at least one included pattern and no excluded pattern. `included_patterns=None` behaves as `["**"]`; `excluded_patterns=None` means no exclusions. Output order follows the input iterable’s iteration order; paths are not sorted or normalized before yielding. Conflict `ValueError`s from `_match_path` propagate.

#### Function: `match_any_paths`

```python
def match_any_paths(
    paths: Iterable[str],
    *,
    included_patterns: Iterable[str] | None = None,
    excluded_patterns: Iterable[str] | None = None,
    case_sensitive: bool = True,
) -> bool: ...
```

`src.watchdog.utils.patterns.match_any_paths` returns `True` as soon as any path would be yielded by `filter_paths(...)`, otherwise `False`. It accepts the same iterable inputs, defaults, case-sensitivity rules, and propagated conflict `ValueError` behavior.

### Component: Dynamic loading helpers

**Import Path**: `from watchdog.utils import load_module, load_class`

```python
def load_module(module_name: str) -> ModuleType: ...
def load_class(dotted_path: str) -> type: ...
```

`load_module(module_name)` imports and returns the named module object from `sys.modules`. If import fails, it raises `ImportError` with message `No module named {module_name}`.

`load_class(dotted_path)` requires a dotted value containing at least one module component and a final class name. If no module component is present, it raises `ValueError` with message `Dotted module path {dotted_path} must contain a module name and a classname`. It loads the module portion with `load_module`; if the final class name is not an attribute of that module, it raises `AttributeError` with message `Module {module_name} does not have class attribute {klass_name}`. On success it returns the attribute object.

### Component: Small tracing helper

**Import Paths**: primary tested/public form `from watchdog.utils import echo` then `echo.format_arg_value(...)`; direct module form `from watchdog.utils.echo import format_arg_value` is also supported.

```python
def format_arg_value(arg_val: tuple[str, Any]) -> str: ...
```

`src.watchdog.utils.echo.format_arg_value` accepts a two-item `(name, value)` pair and returns `"name=repr(value)"`. For example, `("x", (1, 2, 3))` returns the exact string `"x=(1, 2, 3)"`.

Implement the Python repository from scratch in `/workspace/codetiming` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`codetiming` is a small, typed Python library for measuring how long code takes to run. It is built around a single public abstraction, `Timer`, which gives developers one timing tool that works in the three common styles used in application and script code: explicit `start()`/`stop()` calls, `with` blocks, and function decoration. The package is designed for lightweight runtime measurement rather than profiling infrastructure, with customizable reporting and a minimal dependency footprint.

In day-to-day use, `codetiming` helps you instrument code paths, emit human-readable timing messages, and keep the most recent elapsed duration available on the timer instance. It also supports named timers that accumulate results across repeated runs through the shared `Timer.timers` registry, making it useful for comparing repeated operations and collecting simple timing statistics from within Python code. The repository exposes a Python API only; there is no CLI or service layer.

Major workflows include:
- **Inline timing of code execution** through direct timer lifecycle calls, context-manager blocks, or decorator-based wrapping.
- **Custom reporting** by formatting elapsed time with string templates or callables, optionally sending output to any logger-like callable or suppressing output entirely.
- **Aggregated measurement tracking** with named timers that store totals and per-run samples, plus summary statistics such as count, min, max, mean, median, and standard deviation.
- **Safe timer usage** through a dedicated `TimerError` exception and a registry that is updated via explicit `add()` operations rather than direct item assignment.

## Reusable code timing workflows

`codetiming` provides one reusable `Timer` abstraction for measuring elapsed wall-clock time through explicit `start()` / `stop()` calls, context-manager blocks, and function decoration. The same configuration fields control all three workflows, while the package root exposes the public API used by callers.

### Component: Public timer entry point

#### Class: `codetiming._timer.Timer`

**Import Path**: canonical public form: `from codetiming import Timer`. The class is implemented as `codetiming._timer.Timer`, and `from codetiming._timer import Timer` is also importable, but the package-root export is the public/tested entry point and must be present in `codetiming.__all__`.

**Signature:**
```python
@dataclass
class Timer(ContextDecorator):
    def __init__(
        self,
        name: Optional[str] = None,
        text: Union[str, Callable[[float], str]] = "Elapsed time: {:0.4f} seconds",
        initial_text: Union[bool, str] = False,
        logger: Optional[Callable[[str], None]] = print,
    ) -> None: ...
```

**Constructor parameters:**
- `name`: optional timer name. Because `Timer` is a dataclass with `name` as the first init field, `Timer("example", text=..., logger=...)` is valid as well as `Timer(name="example", ...)`.
- `text`: final elapsed-time message formatter, either a format string or a callable receiving elapsed seconds.
- `initial_text`: startup-message control; `False` disables startup output, `True` uses a default message, and a string is formatted with `{name}` support.
- `logger`: callable sink for emitted messages. `None` suppresses startup and stop-time output while timing still works.

**Dataclass field contract:**
- `last` is created automatically, is not accepted by `__init__`, starts as `math.nan`, and is omitted from `repr`.
- The running-state field is internal, is not accepted by `__init__`, starts unset/`None`, and is omitted from `repr`.
- `timers` is a shared class-level registry attribute, not an instance constructor parameter. This workflow only requires knowing that named timers may update that shared registry when stopped; detailed registry behavior belongs to the named-timer/statistics abilities.

### Component: Three supported timing workflows

**Explicit lifecycle:**
```python
t = Timer(name="class")
t.start()
# work
t.stop()
```
Direct use calls `codetiming._timer.Timer.start` to begin a run and `codetiming._timer.Timer.stop` to finish it. The same instance can be reused for later runs after a successful stop.

**Context manager:**
```python
with Timer(name="context manager") as t:
    # work
```
`__enter__() -> "Timer"` calls `start()` and returns the timer instance itself. `__exit__(*exc_info: Any) -> None` calls `stop()` when the block exits and does not suppress exceptions from the block.

**Decorator:**
```python
@Timer(name="decorator")
def work(...):
    ...
```
Timer supports decorator use through `ContextDecorator` behavior. Each invocation of the decorated callable is timed by starting before the wrapped function body and stopping afterward. The wrapper returns the wrapped function’s original return value. Exceptions raised by the wrapped function propagate; timing cleanup still runs during function exit.

### Component: Shared lifecycle methods used by all modes

#### Method: `codetiming._timer.Timer.start`

**Signature:**
```python
def start(self) -> None: ...
```

**Returns:** `None`.

**Raises:**
- `TimerError` with exact message `"Timer is running. Use .stop() to stop it"` if the timer is already running.

**Notes (Logic & Behavior):**
- The already-running guard happens before startup output or timestamp changes.
- On success, the timer records a `time.perf_counter()` start timestamp.
- If `logger` and `initial_text` are both truthy, a startup message is sent to `logger` before the timestamp is recorded:
  - string `initial_text`: `initial_text.format(name=self.name)`
  - `initial_text is True` with a name: `"Timer {name} started"`
  - `initial_text is True` without a name: `"Timer started"`

#### Method: `codetiming._timer.Timer.stop`

**Signature:**
```python
def stop(self) -> float: ...
```

**Returns:** elapsed seconds for the completed run as a `float`.

**Raises:**
- `TimerError` with exact message `"Timer is not running. Use .start() to start it"` if the timer is not currently running.

**Notes (Logic & Behavior):**
- On success, elapsed time is computed from `time.perf_counter()`, assigned to `last`, the timer is marked no longer running, optional output is emitted, any named-timer registry update is performed, and the same `last` value is returned.
- After a successful `stop()`, `timer.last == returned_elapsed`, the same instance may be started again, and an immediate second `stop()` raises the not-running `TimerError` above.
- If `logger` is truthy, stop-time output is produced. For callable `text`, `text(self.last)` is evaluated and its return value is passed unchanged to `logger`; with the default `print`, non-string values are rendered by normal printing. For string `text`, formatting uses the elapsed seconds as the first positional value plus named values such as `name`, `seconds`, `milliseconds`, and `minutes`.
- If `name` is truthy, stopping also records the elapsed value in the shared timer registry as a side effect; unnamed timers do not create registry entries.

### Component: Public export compatibility

The package root must re-export `Timer` so `from codetiming import Timer` works. `codetiming._timer.Timer`, `codetiming._timer.Timer.start`, and `codetiming._timer.Timer.stop` are the underlying class and lifecycle methods that implement the three workflows, but user-facing construction should work from the package-root import form.

## Timer lifecycle and elapsed results

This ability defines the `Timer` lifecycle state machine: a timer starts one measurement, stops it once, returns the elapsed seconds, and retains the most recent completed duration on `last`.

### Component: Public timer lifecycle API

**Import Path**: canonical public form is `from codetiming import Timer, TimerError`. The package re-exports both names in `codetiming.__all__`. The source module also supports `from codetiming._timer import Timer, TimerError`, but package-level import is the public contract.

#### Class: `Timer`

**Signature:**
```python
@dataclass
class Timer(ContextDecorator):
    timers: ClassVar[Timers] = Timers()
    name: Optional[str] = None
    text: Union[str, Callable[[float], str]] = "Elapsed time: {:0.4f} seconds"
    initial_text: Union[bool, str] = False
    logger: Optional[Callable[[str], None]] = print
    last: float = field(default=math.nan, init=False, repr=False)

    def start(self) -> None: ...
    def stop(self) -> float: ...
    def __enter__(self) -> "Timer": ...
    def __exit__(self, *exc_info: Any) -> None: ...
```

**Field and state contract:**
- The constructor accepts `name`, `text`, `initial_text`, and `logger` only; `last`, `timers`, and the running-state timestamp are not constructor parameters.
- `last` is initialized to `math.nan`, is excluded from the dataclass `repr`, and changes only after a successful `stop()`.
- A non-public start timestamp slot tracks lifecycle state: it is `None` while idle and holds a start time while running.
- `timers` is a shared class-level registry used by named timers. This ability only depends on its existence; registry behavior is documented with named timer accumulation.

### Component: Start/stop state transitions

#### `Timer.start()`

**Signature:**
```python
def start(self) -> None: ...
```

**Behavior:**
- Starts a new measurement when the timer is idle.
- Records the current `time.perf_counter()` value in the non-public running-state timestamp.
- Returns `None`.
- Optional startup logging may occur according to `initial_text` and `logger`, but it does not change the lifecycle return contract.

**Raises:**
- `TimerError` with exact message `"Timer is running. Use .stop() to stop it"` if called while the same instance is already running. The error is raised before replacing the current start timestamp or changing `last`.

#### `Timer.stop()`

**Signature:**
```python
def stop(self) -> float: ...
```

**Behavior:**
- Stops the current measurement when the timer is running.
- Computes elapsed seconds from `time.perf_counter()` and the stored start timestamp.
- Assigns the elapsed value to `self.last`, resets the running-state timestamp to `None`, and returns `self.last` itself, so the returned float and `timer.last` are the same result for that run.
- After a successful stop, the same `Timer` instance may be started again for a later measurement.
- If `name` is truthy, successful `stop()` also records the elapsed value in the shared `Timer.timers` registry; this is an additional side effect and does not change the return value.

**Raises:**
- `TimerError` with exact message `"Timer is not running. Use .start() to start it"` if called before `start()` or after the current run has already been stopped. The error is raised before any new elapsed result is stored, so an existing `last` value is left unchanged.

### Component: Last elapsed result retention

#### Attribute: `Timer.last`

`last` stores the most recent completed elapsed duration in seconds for that instance.

**Contract:**
- On a fresh `Timer()`, `math.isnan(timer.last)` is true.
- During a running measurement, `last` continues to represent the previous completed run, or `math.nan` if no run has completed.
- After `stop()` or after a `with Timer() as timer:` block exits normally, `last` contains the elapsed seconds for that completed measurement.
- Failed lifecycle operations do not reset `last` or set it to `math.nan`.

### Component: Context-manager lifecycle adaptation

`Timer` uses the same start/stop state machine for `with` blocks.

**Signatures:**
```python
def __enter__(self) -> "Timer": ...
def __exit__(self, *exc_info: Any) -> None: ...
```

**Behavior:**
- `__enter__()` calls `start()` and returns `self`, allowing `with Timer() as timer:` to expose the active timer object.
- `__exit__()` calls `stop()` when the block exits and returns `None`/falsey, so exceptions raised inside the `with` block are not suppressed by the timer.
- Because `__exit__()` uses `stop()`, the same elapsed result and `last` update rules apply to context-managed timing.

### Component: Lifecycle exception type

#### Class: `TimerError`

**Signature:**
```python
class TimerError(Exception): ...
```

`TimerError` is the dedicated exception for invalid `Timer` lifecycle use. Catch this type when handling double-starts or stops attempted while no measurement is running; valid start/stop pairs should not raise it.

## Custom timing output and logging

`codetiming` lets each public `Timer` instance control the messages emitted around a timing run and the destination for those messages. Output configuration is shared by explicit `start()` / `stop()` use, context-manager use, and decorator use because all three workflows route through the same `start()` and `stop()` methods.

### Component: Public output configuration on `Timer`

**Import Path**: `from codetiming import Timer` (canonical public import; the package re-exports `Timer`)

#### Class: `codetiming.Timer`

**Signature:**
```python
@dataclass
class Timer(ContextDecorator):
    name: Optional[str] = None
    text: Union[str, Callable[[float], str]] = "Elapsed time: {:0.4f} seconds"
    initial_text: Union[bool, str] = False
    logger: Optional[Callable[[str], None]] = print
    last: float  # initialized to math.nan; not accepted by __init__

    def start(self) -> None: ...
    def stop(self) -> float: ...
```

**Parameters relevant to output:**
- `name`: optional timer name. It is available to stop-time string templates and to start-time string templates.
- `text`: final timing-message formatter. It may be a string template or a callable invoked with elapsed seconds. The default final message template is exactly `"Elapsed time: {:0.4f} seconds"`.
- `initial_text`: start-message control. `False` disables start output; `True` uses a built-in start message; a string is used as a custom start-message template.
- `logger`: output sink. The default is `print`. Output is emitted only when `logger` is truthy; `logger=None` is the documented way to suppress output, and any other falsy logger value also suppresses both start and stop messages.

### Component: Stop-time timing message formatting

#### Method: `Timer.stop`

**Signature:**
```python
def stop(self) -> float: ...
```

**Returns:**
- `float`: elapsed seconds for the completed run. Reporting is a side effect; the return value is still the raw elapsed time.

**Raises:**
- `TimerError`: if the timer is not currently running, with the lifecycle message `"Timer is not running. Use .start() to start it"`.

**Notes (Logic & Behavior):**
- `stop()` first completes the timing run and updates `last`; this section covers only its output behavior. Named-timer accumulation is a separate side effect documented with named timers.
- If `logger` is falsy, no final message is formatted or emitted.
- If `text` is callable, it is invoked as `text(elapsed_seconds)` with one positional `float` argument. The callable’s return value is passed directly to `logger` without timer-side string coercion. With the default `print` logger, normal printing semantics convert non-string objects for display.
- If `text` is a string, it is formatted using the elapsed seconds as the first positional field and the following named fields:
  - `{name}`: the timer name, possibly `None`
  - `{seconds}`: elapsed seconds
  - `{milliseconds}`: elapsed seconds multiplied by `1000`
  - `{minutes}`: elapsed seconds divided by `60`
- Therefore templates such as `"{name}: {:.2f}"`, `"{name}: {seconds:.2f}"`, `"{minutes:.1f} minutes"`, and `"{milliseconds:.0f} {seconds:.3f}"` are supported.
- Formatting errors from the `text` template, exceptions raised by callable `text`, and exceptions raised by `logger` are not converted to `TimerError`; they propagate normally.

### Component: Start-time message formatting

#### Method: `Timer.start`

**Signature:**
```python
def start(self) -> None: ...
```

**Returns:**
- `None`

**Raises:**
- `TimerError`: if the timer is already running, with the lifecycle message `"Timer is running. Use .stop() to stop it"`.

**Notes (Logic & Behavior):**
- Startup output is emitted only when both `logger` and `initial_text` are truthy.
- `initial_text=False` produces no startup message.
- `initial_text=True` produces a built-in startup message:
  - with a truthy `name`: `"Timer {name} started"`
  - without a name: `"Timer started"`
- If `initial_text` is a string, that string is formatted only with `name` available, equivalent to supporting templates such as `"Starting {name}"`. Elapsed-time fields such as `seconds`, `milliseconds`, and `minutes` are not available for start-time templates.
- Exceptions raised while formatting or logging the start message propagate normally and are not wrapped as `TimerError`.

### Component: Logger routing and observable output shape

**Contract:**
- `logger` is called once for each emitted message. With no startup message, a successful timed run emits one final message. With startup output enabled, the startup message is emitted first during `start()`, and the final timing message is emitted second during `stop()`.
- The same ordering applies to explicit calls, `with Timer(...):` blocks, and functions decorated with `@Timer(...)`.
- With the default `print` logger, each emitted message appears as its own printed line: one line for final-only output, or two lines when startup output is also enabled.
- A custom logger may be any truthy callable compatible with the values it receives. For string `text`, it receives a string. For callable `text`, it receives the callable’s return value directly.
- Setting `logger=None` suppresses both startup and final output while timing still proceeds and `stop()` still returns the elapsed seconds.

### Component: Related public exception

**Import Path**: `from codetiming import TimerError` (canonical public import; the package re-exports `TimerError`)

#### Class: `codetiming.TimerError`

**Signature:**
```python
class TimerError(Exception): ...
```

`TimerError` is the public exception for invalid timer lifecycle use. It is not specific to formatting or logging: output template, callable, and logger failures propagate as their original exception types, while only invalid `start()` / `stop()` state transitions use `TimerError`.

## Named timer accumulation

Named timers aggregate elapsed time by name through the shared `Timer.timers` registry. Any successfully completed run of a `Timer` with a truthy `name` contributes its single-run elapsed duration to the cumulative total for that name, no matter whether the run used explicit `start()` / `stop()`, a `with` block, or decorator usage.

### Component: Public `Timer.timers` accumulation entry point

**Import Path**: `from codetiming import Timer`

#### Class: `codetiming.Timer`

**Relevant signature:**
```python
class Timer(ContextDecorator):
    timers: ClassVar[Timers]

    def __init__(
        self,
        name: Optional[str] = None,
        text: Union[str, Callable[[float], str]] = "Elapsed time: {:0.4f} seconds",
        initial_text: Union[bool, str] = False,
        logger: Optional[Callable[[str], None]] = print,
    ) -> None: ...

    def start(self) -> None: ...
    def stop(self) -> float: ...
```

**Role:**
`Timer` is re-exported by `codetiming.__init__`, and the shared registry is available as the class attribute `Timer.timers` on that public export. All `Timer` instances use the same registry object.

**Accumulation behavior:**
- `Timer.stop()` returns the elapsed seconds for the run as a `float` and stores the same value on `self.last`.
- If `self.name` is truthy when `stop()` completes successfully, that elapsed value is added to `Timer.timers` under that name.
- If `self.name` is falsy, including the default `None`, no registry entry is created for that run.
- Reusing the same named `Timer` instance, or creating multiple `Timer` instances with the same truthy name, contributes to the same cumulative registry entry.
- Two completed runs under the same name accumulate to the sum of the two elapsed values returned by those `stop()` calls.
- Context-manager and decorator usage accumulate identically because those workflows end by calling the same `stop()` behavior on the timer instance.

### Component: Shared named-timer registry exposed as `Timer.timers`

`Timer.timers` is a mapping-like registry for named elapsed-time totals. The supporting registry class is `Timers`; callers normally access it through `Timer.timers` rather than importing the class directly.

**Observable registry contract:**
- `Timer.timers[name]` returns the cumulative elapsed total for `name`.
- Membership checks such as `name in Timer.timers` work for recorded names.
- Emptiness/truthiness follows normal mapping behavior; after all entries are cleared, `not Timer.timers` is true.
- `Timer.timers.clear() -> None` removes accumulated totals and stored samples, but does not disable later accumulation. Subsequent named timer runs recreate entries normally.
- Direct item assignment is unsupported: `Timer.timers[name] = value` raises `TypeError` with the exact message `"'Timers' does not support item assignment. Use '.add()' to update values."`.

**Minimal update/statistics surface:**
- The registry has an `add(name: str, value: float) -> None` operation used to add one elapsed sample and increase that name’s cumulative total. This is the supported mutation path for named timing data.
- The same registry retains enough per-run information for statistics helpers: `count(name)`, `total(name)`, `min(name)`, `max(name)`, `mean(name)`, `median(name)`, and `stdev(name)`.
- `total(name)` is equivalent to `Timer.timers[name]` for an existing name.
- `count(name)` returns the number of recorded samples as an integer runtime value.
- All statistics helpers raise `KeyError(name)` when `name` has no recorded samples.
- `stdev(name)` returns `math.nan` when the name exists but has fewer than two samples; otherwise it returns the sample standard deviation.

The practical workflow is to create or reuse `Timer(name=...)`, run it one or more times in any supported timing style, then read the cumulative total from `Timer.timers[name]` or reset all named timing data with `Timer.timers.clear()`.

## Timing statistics registry

`codetiming` exposes named-timer statistics through a shared dictionary-like registry. The registry class, `codetiming._timers.Timers`, stores each timer name as a readable mapping entry whose value is the cumulative elapsed total, while retaining the individual elapsed samples needed for per-name statistics.

### Component: `Timers` statistics collection

**Import Path**: `from codetiming._timers import Timers`

#### Class: `codetiming._timers.Timers`

**Signature:**
```python
class Timers(collections.UserDict[str, float]):
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...
    def clear(self) -> None: ...
    def count(self, name: str) -> float: ...
    def total(self, name: str) -> float: ...
    def min(self, name: str) -> float: ...
    def max(self, name: str) -> float: ...
    def mean(self, name: str) -> float: ...
    def median(self, name: str) -> float: ...
    def stdev(self, name: str) -> float: ...
```

**Class contract:**
- `Timers()` creates an empty registry: no mapping totals and no recorded samples.
- `Timer.timers` is initialized as a shared `Timers()` instance, so all named `Timer` runs use the same statistics registry.
- The object behaves like a readable `collections.UserDict`/dict-style mapping for accumulated totals:
  - `stats[name]` returns the cumulative total for `name`.
  - `name in stats` checks whether a timer name has a stored total.
  - `bool(stats)` reflects whether any timer totals are stored; after clearing, the registry is falsy/empty.
  - Display/repr behavior should look like the underlying dictionary of totals, e.g. `{'example': 5.0}`.
- Statistics are computed from the recorded per-run samples for a single timer name. The shared invariant is: `stats.total(name) == stats[name] == sum(recorded_samples_for_name)`.
- All statistics methods below raise `KeyError(name)` when `name` has no recorded samples.
- Direct item assignment is not a valid update path. `stats[name] = value` raises `TypeError` with the exact message `"'Timers' does not support item assignment. Use '.add()' to update values."`. Registry updates must keep totals and sample history synchronized, normally via completed named timers and the registry’s `add()` mutation path.

#### `codetiming._timers.Timers.clear`

**Signature:**
```python
def clear(self) -> None: ...
```

Removes all timer names, cumulative totals, and retained samples. After `codetiming._timers.Timers.clear`, mapping reads reflect an empty registry, membership checks fail for previously stored names, and later named timer runs can populate the registry again.

#### `codetiming._timers.Timers.count`

**Signature:**
```python
def count(self, name: str) -> float: ...
```

**Returns:** the number of recorded elapsed samples for `name`. The observable runtime value is an integer count, even though the method annotation is `float`.

**Raises:** `KeyError(name)` if `name` has no recorded samples.

#### `codetiming._timers.Timers.total`

**Signature:**
```python
def total(self, name: str) -> float: ...
```

**Returns:** the sum of all recorded elapsed samples for `name`. This value must match the readable mapping value returned by `stats[name]`.

**Raises:** `KeyError(name)` if `name` has no recorded samples.

#### `codetiming._timers.Timers.min` and `codetiming._timers.Timers.max`

**Signatures:**
```python
def min(self, name: str) -> float: ...
def max(self, name: str) -> float: ...
```

**Returns:** respectively, the smallest and largest individual elapsed sample recorded for `name`. These methods operate on the per-run sample history, not on the cumulative total alone.

**Raises:** `KeyError(name)` if `name` has no recorded samples.

#### `codetiming._timers.Timers.mean` and `codetiming._timers.Timers.median`

**Signatures:**
```python
def mean(self, name: str) -> float: ...
def median(self, name: str) -> float: ...
```

**Returns:** respectively, the arithmetic mean and median of the individual elapsed samples recorded for `name`, using the standard-library statistics semantics for those operations.

**Raises:** `KeyError(name)` if `name` has no recorded samples.

#### `codetiming._timers.Timers.stdev`

**Signature:**
```python
def stdev(self, name: str) -> float: ...
```

**Returns:** the sample standard deviation of the individual elapsed samples for `name`, matching `statistics.stdev` when at least two samples exist. If `name` exists but has only one recorded sample, returns `math.nan` instead of raising a statistics error.

**Raises:** `KeyError(name)` if `name` has no recorded samples.

### Component: Registry use through `Timer.timers`

For normal users, statistics are accessed through `Timer.timers`, the shared `codetiming._timers.Timers` instance. A completed named timer run records one elapsed sample and increases the mapping total for that name; repeated runs with the same name accumulate into the same entry. After running named timers, callers can read `Timer.timers[name]` for the cumulative total or call `Timer.timers.count(name)`, `Timer.timers.total(name)`, `Timer.timers.min(name)`, `Timer.timers.max(name)`, `Timer.timers.mean(name)`, `Timer.timers.median(name)`, and `Timer.timers.stdev(name)` for sample-based statistics on that same name.

## Protected timer registry updates

`codetiming` keeps the named-timer registry read-oriented: callers can read accumulated totals and clear the registry, while adding elapsed values must go through the registry’s `add()` operation or through successful named `Timer` runs. Direct item assignment is rejected so cumulative totals and per-run timing history stay consistent.

### Component: Public registry access through `Timer.timers`

**Import Path**: `from codetiming import Timer`

#### Class: `codetiming.Timer` registry surface

**Relevant signature:**
```python
@dataclass
class Timer(ContextDecorator):
    timers: ClassVar[Timers] = Timers()
    name: Optional[str] = None

    def stop(self) -> float: ...
```

**Public contract:**
- `Timer.timers` is a shared class-level registry object. All `Timer` instances see and update the same object.
- The registry behaves like a readable mapping of timer name (`str`) to accumulated elapsed total (`float`).
- Supported observable mapping operations include:
  - key lookup: `Timer.timers[name]` returns the cumulative total for `name`;
  - membership: `name in Timer.timers` reflects whether a name is currently stored;
  - truthiness: `bool(Timer.timers)` is false when the registry has no stored names and true when at least one name is present.
- `Timer.stop()` records into this shared registry only after a successful elapsed-time measurement and only when `self.name` is truthy. The elapsed value returned by `stop()` is the single-run duration; the registry update is an additional side effect.

The backing registry type is `Timers`, a mapping-like collection that also keeps the per-run history needed by statistics methods. For this ability, the stable public access pattern is through `Timer.timers` rather than direct construction of the backing type.

### Component: Allowed registry updates

#### `Timer.timers.add`

**Signature:**
```python
def add(name: str, value: float) -> None: ...
```

**Parameters:**
- `name` (`str`): timer name to update.
- `value` (`float`): elapsed duration to add for that name.

**Returns:**
- `None`.

**Behavior:**
- Adds one elapsed sample for `name`.
- If `name` is new, creates the registry entry.
- Increments the readable cumulative total so later `Timer.timers[name]` includes the added value.
- Preserves the individual sample history used by statistics methods such as `count()`, `mean()`, and `stdev()`.

Named `Timer.stop()` calls use this supported update path internally. Callers that intentionally add a measured duration manually should use `Timer.timers.add(name, value)` rather than assignment syntax.

### Component: Clearing the shared registry

#### `Timer.timers.clear`

**Signature:**
```python
def clear() -> None: ...
```

**Returns:**
- `None`.

**Behavior:**
- Empties the shared registry in place; it does not replace `Timer.timers` with a new object.
- Removes all readable accumulated totals.
- Removes the stored per-run timing history used by statistics.
- After clearing, previous names are no longer members, and `bool(Timer.timers)` is false until new values are added.
- Later named timer runs repopulate the same shared registry normally.

Because the per-run history is cleared along with the totals, statistics queried after a reset are based only on values recorded after that reset.

### Component: Forbidden direct assignment

#### Assignment syntax on `Timer.timers`

**Operation:**
```python
Timer.timers[name] = value
```

**Raises:**
- `TypeError` with the exact message:
  ```text
  'Timers' does not support item assignment. Use '.add()' to update values.
  ```

**Behavior:**
- Direct item assignment is always rejected, even though key lookup and membership are supported.
- Rejection applies to attempts to overwrite existing names and to attempts to create new names by assignment.
- This protection ensures registry updates cannot change the cumulative total without also recording the corresponding per-run sample history.

In practical use, read from `Timer.timers` like a mapping, reset it with `Timer.timers.clear()`, and let named `Timer` instances or explicit `Timer.timers.add(name, value)` calls perform updates.

## Usage error reporting

`codetiming` reports invalid timer lifecycle transitions with a dedicated exception type. The usage-error contract is intentionally narrow: starting an already running `Timer` and stopping a timer that is not running raise `TimerError` with stable, user-visible messages, without producing timing side effects.

### Component: Public exception type

**Import Path**: canonical public form: `from codetiming import TimerError`; secondary supported form: `from codetiming._timer import TimerError`

#### Class: `TimerError`

**Signature:**
```python
class TimerError(Exception): ...
```

**Description:**
`TimerError` is the package-specific exception for incorrect `Timer` lifecycle use. It subclasses `Exception` directly and does not require custom constructor behavior beyond normal exception message handling. The package-level `codetiming` module re-exports it alongside `Timer`, so callers can catch it with `except TimerError:` after importing from `codetiming`.

### Component: Error conditions on `Timer`

**Import Path**: canonical public form: `from codetiming import Timer`; secondary supported form: `from codetiming._timer import Timer`

#### Class: `Timer`

**Relevant signature:**
```python
@dataclass
class Timer(ContextDecorator):
    name: Optional[str] = None
    text: Union[str, Callable[[float], str]] = "Elapsed time: {:0.4f} seconds"
    initial_text: Union[bool, str] = False
    logger: Optional[Callable[[str], None]] = print
    last: float  # initialized to math.nan and not set through __init__

    def start(self) -> None: ...
    def stop(self) -> float: ...
    def __enter__(self) -> "Timer": ...
    def __exit__(self, *exc_info: Any) -> None: ...
```

`Timer` maintains a private running/not-running state. This state is observable through lifecycle behavior, not through a public attribute.

#### Method: `Timer.start()`

**Signature:**
```python
def start(self) -> None: ...
```

**Returns:**
- `None` on a valid transition from not running to running.

**Raises:**
- `TimerError`: raised when `start()` is called while the same timer instance is already running.

**Exact error message:**
```text
Timer is running. Use .stop() to stop it
```

**Error-path guarantees:**
- The existing running measurement remains active; the timer is not reset or restarted.
- No elapsed time is computed or returned.
- No startup message is emitted for the failed second start, even if `initial_text` and `logger` are configured.
- No named-timer registry update occurs.

#### Method: `Timer.stop()`

**Signature:**
```python
def stop(self) -> float: ...
```

**Returns:**
- `float`: elapsed seconds for a valid transition from running to not running.

**Raises:**
- `TimerError`: raised when `stop()` is called while the timer is not running, including a fresh timer that has never been started or a timer whose previous run has already been stopped.

**Exact error message:**
```text
Timer is not running. Use .start() to start it
```

**Error-path guarantees:**
- No elapsed result is produced and no float is returned.
- `last` is unchanged.
- No completion message is emitted through `logger`.
- No named-timer accumulation is performed in `Timer.timers`.

### Component: Propagation through context-manager and decorator usage

`Timer.__enter__()` delegates to `start()` and returns the timer instance. `Timer.__exit__(*exc_info)` delegates to `stop()`. Because `Timer` is also a `ContextDecorator`, decorator-based timing uses the same lifecycle calls.

Invalid lifecycle use in these modes surfaces the same `TimerError` raised by `start()` or `stop()`; `codetiming` does not introduce a separate wrapper exception, translate the error type, or swallow these usage errors. Other failures unrelated to lifecycle misuse, such as errors raised by user-supplied formatting or logging callables, are outside this `TimerError` contract.

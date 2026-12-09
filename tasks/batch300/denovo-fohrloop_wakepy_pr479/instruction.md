Implement the Python repository from scratch in `/workspace/wakepy` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`wakepy` is a cross-platform Python keep-awake library with a companion CLI. It is designed for long-running work that should not be interrupted by automatic sleep, suspend, screen blanking, or session lock behavior. The repository exposes two primary user-facing workflows: `keep.running` for preventing idle sleep while allowing the display to behave normally, and `keep.presenting` for keeping both the system and the display awake.

Users interact with `wakepy` in two ways. In Python, the package is used through `Mode` objects exposed as `keep.running` and `keep.presenting`, which work as context managers or decorators and can be configured with method selection, priority rules, failure handling, and activation result inspection. On the command line, the `wakepy` executable activates one of the same modes until interrupted, showing the selected mode and underlying method.

Under the hood, the project is organized around a method-based activation framework that chooses an appropriate platform implementation for the current environment and cleans it up on exit. Major subsystems include:

- **Mode API and lifecycle management** for entering, tracking, and exiting keep-awake sessions.
- **Method registry and prioritization** for selecting among supported implementations and reporting activation outcomes.
- **Platform-specific backends** for Windows (`SetThreadExecutionState`), macOS (`caffeinate`), and Unix desktop environments via D-Bus interfaces such as GNOME and freedesktop inhibitors.
- **D-Bus abstraction and adapter support** so Unix integrations are not tied to a single D-Bus client implementation.

In practice, `wakepy` is a small but extensible system utility package: most users call the high-level Python API or CLI, while the repository’s internal framework handles platform detection, backend selection, and safe release of the wakelock.

## Keep-awake mode API

Wakepy exposes its main Python keep-awake workflows through `keep.running` and `keep.presenting`. Each factory creates a configured `Mode` for context-manager use or returns a decorator wrapper that activates the same mode around a function call.

### Component: Public `keep` namespace and mode factories

Primary public import for both factories:

**Import Path**: `from wakepy import keep`

A secondary supported import form is also available:

**Import Path**: `from wakepy.modes import keep`

The source-symbol names for these public callables are `src.wakepy.modes.keep.running` and `src.wakepy.modes.keep.presenting`; callers should normally access them as `keep.running` and `keep.presenting`.

#### Function: `keep.running` (`src.wakepy.modes.keep.running`)

```python
def running(
    func: Callable[P, R] | None = None,
    *,
    methods: Optional[StrCollection] = None,
    omit: Optional[StrCollection] = None,
    methods_priority: Optional[MethodsPriorityOrder] = None,
    on_fail: OnFail = "warn",
    dbus_adapter: Type[DBusAdapter] | DBusAdapterTypeSeq | None = None,
) -> Mode | Callable[P, R]: ...
```

**Purpose:** returns a `Mode` configured with name `"keep.running"`, intended to prevent automatic sleep/suspend while allowing display-related behavior when the selected platform method supports that distinction.

**Call forms:**
- `with keep.running() as m:` creates and enters a `Mode`; `m` is the same object returned by `keep.running()`.
- `@keep.running` is a bare decorator form.
- `@keep.running(...)` is a configured decorator form.
- Decorated calls return the wrapped function’s original return value, and each invocation uses a fresh `Mode` instance rather than reusing one active object.

#### Function: `keep.presenting` (`src.wakepy.modes.keep.presenting`)

```python
def presenting(
    func: Callable[P, R] | None = None,
    *,
    methods: Optional[StrCollection] = None,
    omit: Optional[StrCollection] = None,
    methods_priority: Optional[MethodsPriorityOrder] = None,
    on_fail: OnFail = "warn",
    dbus_adapter: Type[DBusAdapter] | DBusAdapterTypeSeq | None = None,
) -> Mode | Callable[P, R]: ...
```

**Purpose:** returns a `Mode` configured with name `"keep.presenting"`, intended to keep the system running and also prevent idle/display interruption so visible content can remain on screen. It supports the same context-manager and decorator forms as `keep.running`.

### Component: Shared factory parameters and failure contracts

For both `keep.running` and `keep.presenting`:

- `methods`: whitelist of method names for the selected mode. Unknown names raise `UnrecognizedMethodNames`. The mode-specific message format is:
  ```text
  The following Methods are not part of the "{mode_name}" Mode: {missing_names}. Please check that the Methods are correctly spelled and that the Methods are part of the "{mode_name}" Mode. You may refer to full Methods listing at https://wakepy.readthedocs.io/stable/methods-reference.html.
  ```
  For example, `keep.running(methods=["bad_method"])` raises with `mode_name == "keep.running"` and `missing_names == ['bad_method']`.
- `omit`: blacklist of method names to remove from consideration. Names not present in the mode are ignored.
- `methods` and `omit` are mutually exclusive selection styles. Supplying both with selected names raises `ValueError("Can only define omit (blacklist) or use_only (whitelist), not both!")`.
- If the mode has registered methods but filtering leaves no selected methods, construction still returns a `Mode`, but emits `NoMethodsWarning` with text beginning `No methods selected for mode "{mode_name}"!`. Later activation then fails according to `on_fail`.
- `methods_priority`: optional `list[str | set[str]]` priority order. The special string `"*"` means all remaining selected methods, may appear only once, and is treated as if appended when omitted. The caller-provided priority object must not be mutated by ordering.
- `on_fail`: controls activation failure when the mode is entered, whether by `with` or by a decorated function call. Accepted values are `"pass"`, `"warn"`, `"error"`, or a callable receiving one `ActivationResult`. `"warn"` emits `ActivationWarning`; `"error"` raises `ActivationError`; both use failure text beginning `Could not activate wakepy Mode "{mode_name}"!`. `"pass"` suppresses warnings/errors, and a callable is invoked with the activation result.
- `dbus_adapter`: optional D-Bus adapter class or sequence of adapter classes, not an already-created adapter instance. The factory preserves this choice on the returned mode and adapter instantiation is deferred until activation needs D-Bus support.

### Component: Returned `Mode` observable schema

A factory call without a direct function argument returns a `wakepy.Mode` configured for the requested mode. Before entry, `mode.active` is `False`. Entering with `with keep.running(...) as m:` or `with keep.presenting(...) as m:` returns the same `Mode` object as `m`.

During and after an activation attempt, the returned object exposes the fields needed by callers:

- `m.name` is exactly `"keep.running"` or `"keep.presenting"`.
- `m.active` is `True` only while a method is actively keeping the mode awake; failed activation leaves it `False`.
- `m.result` is an `ActivationResult` for the most recent activation attempt.
- `m.result.mode_name` matches `m.name` after activation has been attempted.
- On successful activation, `m.result.success is True`; when activation fails because no method can be activated, `m.result.success is False` and `on_fail` determines whether warning, exception, callback, or no side effect occurs.

If `WAKEPY_FAKE_SUCCESS` is set to a truthy value, activation may report success without a real platform inhibitor method; this is reflected through the normal `ActivationResult` fields.

## Mode lifecycle management

Wakepy mode lifecycle management covers the object state transitions around creating a `Mode`, entering it as a context manager, recording selected method metadata, and reliably cleaning up while supporting controlled early exit with `ModeExit`.

### Component: Public lifecycle imports

The primary public imports for this ability are:

- **Import Path**: `from wakepy import Mode`
- **Import Path**: `from wakepy import MethodInfo`
- **Import Path**: `from wakepy import ModeExit`
- **Import Path**: `from wakepy.core.method import deactivate_method`

`src.wakepy.core.mode.Mode`, `src.wakepy.core.method.MethodInfo`, and `src.wakepy.core.method.deactivate_method` are the underlying qualified symbols; `Mode` and `MethodInfo` must also be re-exported at package top level.

### Component: Method metadata

#### Class: `src.wakepy.core.method.MethodInfo`

**Import Path**: `from wakepy import MethodInfo`

```python
@dataclass(frozen=True)
class MethodInfo:
    name: str
    mode_name: str
    supported_platforms: tuple[PlatformType, ...]
```

`MethodInfo` is the public read-only metadata object exposed through `Mode.method`, `Mode.active_method`, and activation result objects. It keeps the method name, the string form of the method’s mode name, and the method class’s supported platform tuple. As a frozen dataclass, its default dataclass equality and `repr(...)` behavior remain visible; for example the representation begins with `MethodInfo(name='...', mode_name='...', `.

**Methods:**

```python
@classmethod
def MethodInfo._from_method(cls, method: Method) -> MethodInfo: ...

def MethodInfo.__str__(self) -> str: ...
```

- `src.wakepy.core.method.MethodInfo._from_method` builds a `MethodInfo` from a live `Method` instance by copying `method.name`, `str(method.mode_name)`, and `method.supported_platforms`.
- `src.wakepy.core.method.MethodInfo.__str__` returns exactly `self.name`, so printing a `MethodInfo` shows only the method name.

### Component: Mode object state model

#### Class: `src.wakepy.core.mode.Mode`

**Import Path**: `from wakepy import Mode`

```python
class Mode:
    def __init__(self, params: _ModeParams) -> None: ...
```

`Mode` is the lifecycle owner for one keep-awake session. Direct construction takes a mode-parameter object such as the one produced by wakepy’s mode factories. The parameter object must at least provide `method_classes`, `name`, `methods_priority`, `use_only`, `omit`, `on_fail`, and `dbus_adapter` attributes.

Initial public state after `Mode(params)`:

- `active is False`
- `result` is an empty `ActivationResult([])`, not `None`
- `name == params.name`
- `method is None`
- `active_method is None`
- `heartbeat is None`

`active_method` is the `MethodInfo` for the currently active method only. `method` is the last successfully used `MethodInfo` and remains available after deactivation. Internally wakepy may keep concrete `Method` objects for cleanup, but public `method` and `active_method` are `MethodInfo | None`.

A `Mode` instance may be reused after a full exit. Re-entering the same instance while it is already entered is forbidden and raises `ContextAlreadyEnteredError` with a message beginning `A Mode can only be activated once!`.

### Component: Context-manager lifecycle

#### `src.wakepy.core.mode.Mode.__enter__`

```python
def Mode.__enter__(self) -> Mode: ...
```

`__enter__` activates the mode first, then registers it as the current mode and in the global active-mode registry, and finally returns `self`. If activation failure handling raises, for example with `on_fail="error"`, registration does not occur and `__enter__` does not return normally. If activation returns normally, including failed activation with a non-raising failure policy such as `"pass"` or `"warn"`, the mode is considered entered and is registered even when `active` is `False`.

After successful activation:

- `active is True`
- `result` is an `ActivationResult` whose `mode_name` is the mode name and whose `method` is the selected `MethodInfo`
- `active_method` and `method` are set to the selected `MethodInfo`
- `heartbeat` is either a `Heartbeat` for heartbeat-capable methods or `None`

After failed activation that returns normally, `active is False`, `result` records the failure, and no selected method is exposed.

#### `src.wakepy.core.mode.Mode.__exit__`

```python
def Mode.__exit__(
    self,
    exc_type: type[BaseException] | None,
    exception: BaseException | None,
    traceback: TracebackType | None,
) -> bool: ...
```

`__exit__` deactivates first, unregisters the mode second, then decides whether to suppress the block exception.

Return behavior:

- returns `True` for normal block completion (`exception is None`)
- returns `True` when `exception` is an instance of `ModeExit`
- returns `False` for any other exception, allowing Python to re-raise it

`ModeExit` is the supported early-exit signal for a wakepy `with` block; `raise ModeExit` and `raise ModeExit("...")` are both swallowed after cleanup. Other exception types are not swallowed.

Postconditions after normal cleanup are `active is False`, `active_method is None`, and `heartbeat is None`. The previous `result` and `method` are preserved.

### Component: Activation helper and current-mode unregistration

#### `src.wakepy.core.mode.Mode._activate_one_of_methods`

```python
@staticmethod
def Mode._activate_one_of_methods(
    method_classes: list[type[Method]], **method_kwargs: object
) -> tuple[list[MethodActivationResult], Method | None, Heartbeat | None]: ...
```

Tries candidate method classes in order, instantiating each with the provided keyword arguments. Results preserve the activation order. The helper stops at the first method whose activation succeeds and returns a tuple of:

1. the list of `MethodActivationResult` objects,
2. the active concrete `Method` instance, or `None`,
3. the active `Heartbeat`, or `None`.

If `method_classes` is empty, it returns `([], None, None)`. If one method succeeds, later untried methods are still represented in the results with `success=None` and `method=MethodInfo._from_method(...)`. If all methods fail, every tried method has its failure result and the returned active method and heartbeat are both `None`. A successful heartbeat-capable method returns a `Heartbeat` instance. The provided `method_classes` list is consumed for methods that are actually tried, so callers should not rely on it remaining unchanged.

#### `src.wakepy.core.mode.Mode._unset_current_mode`

```python
def Mode._unset_current_mode(self) -> None: ...
```

Removes this mode from current-mode tracking and the global active-mode registry. If no context token was ever stored, it raises `RuntimeError` with the exact message `Cannot unset current mode, because it was never set! `. If the mode is missing from the global registry during cleanup, wakepy logs a warning containing `was not found in _all_modes` and explaining that the mode may not have been entered in the current thread/context or may already have been removed.

### Component: Deactivation cleanup

#### Function: `src.wakepy.core.method.deactivate_method`

**Import Path**: `from wakepy.core.method import deactivate_method`

```python
def deactivate_method(method: Method, heartbeat: Heartbeat | None = None) -> None: ...
```

Cleans up the concrete method selected during activation.

Cleanup order and behavior:

1. If `heartbeat` is not `None`, call `heartbeat.stop()` first and remember whether it returned exactly `True`.
2. If the method has a custom/inherited override of the base no-op `exit_mode`, call `method.exit_mode()` next. A plain base implementation is skipped.
3. If the heartbeat stop result was not exactly `True`, raise a `RuntimeError` after the exit step.
4. If `method.dbus_adapter` is truthy and no earlier error was raised, call `method.dbus_adapter.close_connections()`.

Raised error contracts:

- If `exit_mode()` raises or returns any value other than `None`, raise `RuntimeError`. The message begins with `The exit_mode of '<ClassName>' (<method.name>) was unsuccessful!` and includes `Original error: ...`. For a non-`None` return value, the original error text is `exit_mode returned a value other than None!`.
- If heartbeat stopping fails, raise `RuntimeError` with the message stem `The heartbeat of <ClassName> (<method.name>) could not be stopped! Suggesting submitting a bug report and rebooting for clearing the mode.`

Together, `src.wakepy.core.mode.Mode.__enter__`, `src.wakepy.core.mode.Mode.__exit__`, `src.wakepy.core.mode.Mode._activate_one_of_methods`, `src.wakepy.core.mode.Mode._unset_current_mode`, `src.wakepy.core.method.MethodInfo.__str__`, `src.wakepy.core.method.MethodInfo._from_method`, and `src.wakepy.core.method.deactivate_method` define the lifecycle contract: enter attempts methods in priority order, exposes selected method metadata as `MethodInfo`, records activation in `ActivationResult`, and always routes active-method cleanup through `deactivate_method` when the context exits normally through the lifecycle path.

## Method selection and fail handling

Wakepy exposes method selection through the `keep.running(...)` and `keep.presenting(...)` factory options, then applies core filtering, priority ordering, and failure-policy handling when the resulting `Mode` is activated. The direct helper APIs live in `wakepy.core.mode`, `wakepy.core.prioritization`, and the string-enum base used by mode/method constants.

### Component: Mode-factory configuration bridge

The public mode factories accept `methods`, `omit`, `methods_priority`, `on_fail`, and `dbus_adapter` and pass those values into the created `Mode` configuration. During `Mode` construction, the available method classes for the selected mode are filtered with `methods` as the whitelist (`use_only`) and `omit` as the blacklist. At activation time, wakepy may add the fake-success method, orders the selected classes with `order_methods_by_priority(...)`, and passes the resolved D-Bus adapter instance into method construction as `dbus_adapter`.

Important bridge contracts:
- `methods` contains method names to use exclusively. Unknown names are errors.
- `omit` contains method names to exclude. Unknown names are ignored.
- `methods_priority` is stored on the `Mode` and controls activation order later; it does not change which methods are selected.
- `on_fail` is stored on the `Mode` and is only applied after an unsuccessful activation result.
- `dbus_adapter` may be `None`, one `DBusAdapter` subclass, or a sequence of adapter classes. The value is stored on the `Mode`; activation resolves it and supplies the resulting adapter, or `None`, to each attempted method.
- If invalid `methods` names are found for a named mode, the raised `UnrecognizedMethodNames` has message exactly: `The following Methods are not part of the "<mode>" Mode: <missing>. Please check that the Methods are correctly spelled and that the Methods are part of the "<mode>" Mode. You may refer to full Methods listing at https://wakepy.readthedocs.io/stable/methods-reference.html.` The `missing_method_names` attribute is preserved from the lower-level selection error.

### Component: Method filtering

#### Class: `src.wakepy.core.mode.UnrecognizedMethodNames`

**Import Path**: `from wakepy.core.mode import UnrecognizedMethodNames`

```python
class UnrecognizedMethodNames(ValueError):
    def __init__(self, message: str, missing_method_names: StrCollection) -> None: ...
```

Raised when a whitelist names methods not available in the current method collection. It calls the `ValueError` constructor with `message` and also stores two public attributes exactly: `message` and `missing_method_names`.

#### Function: `src.wakepy.core.mode.select_methods`

**Import Path**: `from wakepy.core.mode import select_methods`

```python
def select_methods(
    methods: MethodClsCollection,
    omit: Optional[StrCollection] = None,
    use_only: Optional[StrCollection] = None,
) -> List[MethodCls]: ...
```

Filters method classes by their `.name` attribute and always returns a new `list`, preserving the original order of retained method classes.

**Behavior:**
- With `omit is None` and `use_only is None`, returns `list(methods)`.
- With `omit` provided, returns methods whose names are not in `omit`; unknown names in `omit` are ignored. `omit=[]` returns all input methods.
- With `use_only` provided and `omit is None`, returns only methods whose names are in `use_only`. `use_only=[]` returns `[]` without error.
- The mutual-exclusion error is raised only when both `omit` and `use_only` are truthy. If both are supplied but `omit` is an empty collection, the blacklist branch is used and `use_only` is ignored.

**Raises:**
- `ValueError` with exact message `Can only define omit (blacklist) or use_only (whitelist), not both!` when both filters are truthy.
- `src.wakepy.core.mode.UnrecognizedMethodNames` when `use_only` contains names not present among the selected methods. The message is exactly `Methods <missing> in \`use_only\` are not part of \`methods\`!`, where `<missing>` is a sorted Python list of missing names.

### Component: Priority validation and ordering

`methods_priority` is a sequence of method-name strings, sets of method-name strings for equal-priority groups, and optionally the special string `"*"` for all remaining selected methods. The direct priority helpers are private by name but are part of the tested core contract.

#### Function: `src.wakepy.core.prioritization._check_methods_priority`

**Import Path**: `from wakepy.core.prioritization import _check_methods_priority`

```python
def _check_methods_priority(
    methods_priority: Optional[MethodsPriorityOrder],
    methods: List[MethodCls],
) -> None: ...
```

Validates a priority sequence against the selected method classes. `None`, `[]`, and `["*"]` are accepted.

**Raises:**
- `TypeError("methods_priority must be a list[str | set[str]]!")` if an item name is not a string.
- `ValueError(f'Method "{method_name}" in methods_priority not in selected methods!')` for a method name not present in `methods`.
- `ValueError("Asterisk (*) may not be a part of a set in methods_priority!")` if `"*"` appears inside a set.
- `ValueError("The asterisk (*) can only occur once in methods_priority!")` for duplicate `"*"`.
- `ValueError(f'Duplicate method name "{method_name}" in methods_priority')` for a repeated non-asterisk method name.

#### Function: `src.wakepy.core.prioritization._sort_methods_to_priority_groups`

**Import Path**: `from wakepy.core.prioritization import _sort_methods_to_priority_groups`

```python
def _sort_methods_to_priority_groups(
    methods: List[MethodCls],
    methods_priority: Optional[MethodsPriorityOrder],
) -> List[Set[MethodCls]]: ...
```

Converts method classes into ordered priority tiers. The return value is `list[set[MethodCls]]`; each set is one equal-priority group.

**Behavior:**
- `methods_priority is None` returns one set containing all input methods.
- Strings become one-method groups; sets become equal-priority groups.
- `"*"` inserts the set of all methods not named by other groups at that position.
- If `"*"` is omitted and there are remaining methods, the remaining-methods group is appended at the end.
- The input `methods_priority` object is not modified.

For example, with methods named `LinuxA`, `LinuxB`, `LinuxC`, and `multiA`, `methods_priority=["*", {"LinuxC"}]` places all unnamed methods before `LinuxC`, while `methods_priority=[{"LinuxC"}]` places `LinuxC` first and appends the remaining group implicitly.

#### Function: `src.wakepy.core.prioritization._order_set_of_methods_by_priority`

**Import Path**: `from wakepy.core.prioritization import _order_set_of_methods_by_priority`

```python
def _order_set_of_methods_by_priority(methods: Set[MethodCls]) -> List[MethodCls]: ...
```

Orders one equal-priority group automatically. The sort priority is:
1. method name equal to `WAKEPY_FAKE_SUCCESS` first;
2. methods for which `get_platform_supported(CURRENT_PLATFORM, method.supported_platforms)` is truthy next; `False` and `None` are both non-preferred;
3. case-insensitive alphabetical order by `method.name.lower()` for remaining ties.

#### Function: `src.wakepy.core.prioritization.order_methods_by_priority`

**Import Path**: `from wakepy.core.prioritization import order_methods_by_priority`

```python
def order_methods_by_priority(
    methods: List[MethodCls],
    methods_priority: Optional[MethodsPriorityOrder] = None,
) -> List[MethodCls]: ...
```

The main ordering entry point. It builds priority groups with `src.wakepy.core.prioritization._sort_methods_to_priority_groups`, orders each group with `src.wakepy.core.prioritization._order_set_of_methods_by_priority`, flattens the groups, and then performs a final global pass that forces any method named `WAKEPY_FAKE_SUCCESS` to index `0` even if user grouping would otherwise place it later. Other methods keep the group/automatic ordering established before that final fake-success pass.

### Component: Activation failure policy

#### Function: `src.wakepy.core.mode.handle_activation_fail`

**Import Path**: `from wakepy.core.mode import handle_activation_fail`

```python
def handle_activation_fail(on_fail: OnFail, result: ActivationResult) -> None: ...
```

Runs the configured failure action for an unsuccessful activation result. Successful activations do not call this hook.

**Parameters:**
- `on_fail`: exactly one of `"pass"`, `"warn"`, `"error"`, or a callable accepting one positional `ActivationResult`.
- `result`: the `ActivationResult` whose `get_failure_text()` supplies warning and exception text.

**Behavior and raises:**
- `"pass"`: returns `None` without warning or exception.
- `"warn"`: issues `ActivationWarning` with `result.get_failure_text()` and returns `None`.
- `"error"`: raises `ActivationError(result.get_failure_text())`.
- callable: invokes `on_fail(result)` and returns `None`.
- unsupported non-callable values raise `ValueError` with exact message `on_fail must be one of "error", "warn", pass" or a callable which takes single positional argument (ActivationResult)`.

### Component: String-enum support used by configuration constants

#### Class: `src.wakepy.core.strenum.StrEnum`

**Import Path**: `from wakepy.core.strenum import StrEnum`

```python
class StrEnum(str, Enum, metaclass=StrEnumMeta):
    def __str__(self) -> str: ...
    @property
    def name(self) -> str: ...
```

`StrEnum` is a `str` + `Enum` base for string-valued constants such as mode names and priority-related constants.

**Required behavior:**
- Members are instances of `str` and compare equal to their string values.
- `enum.auto()` values become the member name string.
- Class creation with `unique=True` rejects duplicate values with `ValueError("The values must be unique!")`; duplicate values are allowed without `unique=True`.
- Containment checks values, not member names: a member value can satisfy `value in SomeStrEnum`, while the member name only appears in `SomeStrEnum.__members__`.
- Subclasses expose callable `keys()` and `values()` views corresponding to `__members__.keys()` and `__members__.values()`.
- `src.wakepy.core.strenum.StrEnum.__str__` returns the plain string value rather than an Enum-qualified name.
- `src.wakepy.core.strenum.StrEnum.name` returns the enum member name stored on the member, such as `"FOO"`.

## Activation result introspection

Wakepy exposes activation attempts as structured result objects. `src.wakepy.core.activationresult.ActivationResult` summarizes the whole mode activation, while `src.wakepy.core.activationresult.MethodActivationResult` records each candidate method’s success, failure stage, or unused status; fake-success helpers in `src.wakepy.core.mode` explain when success is synthetic rather than produced by a real platform method.

### Component: Overall activation summary

#### Class: `src.wakepy.core.activationresult.ActivationResult`

**Import Path**: primary public form `from wakepy import ActivationResult`; also exported as `from wakepy.core import ActivationResult` and available from `from wakepy.core.activationresult import ActivationResult`.

**Signature:**
```python
@dataclass
class ActivationResult:
    def __init__(
        self,
        results: list[MethodActivationResult],
        mode_name: str | None = None,
    ) -> None: ...

    def list_methods(
        self,
        ignore_platform_fails: bool = True,
        ignore_unused: bool = False,
    ) -> list[MethodActivationResult]: ...

    def query(
        self,
        success: Sequence[bool | None] = (True, False, None),
        fail_stages: Sequence[StageName | StageNameValue] = (
            StageName.PLATFORM_SUPPORT,
            StageName.REQUIREMENTS,
            StageName.ACTIVATION,
        ),
    ) -> list[MethodActivationResult]: ...

    def get_failure_text(self, newlines: bool = True) -> str: ...
```

**Construction and attributes:**
- `results` are stored in their original order and are returned by filtering APIs in that same order.
- `success: bool` is `True` if any contained method result has `success=True`.
- `real_success: bool` is `True` only if a successful result exists whose `method_name` is not `"WAKEPY_FAKE_SUCCESS"`; failed or unused fake-success entries do not make it true.
- `failure: bool` is always `not success`.
- `mode_name: str | None` is the supplied mode name.
- `method: MethodInfo | None` is the single successful method’s `MethodInfo`, or `None` if no method succeeded. The exposed `MethodInfo` must at least provide `.name` and `.mode_name` for this ability.

**Raises:**
- `ValueError` if more than one method result has `success=True`, with message `The ActivationResult cannot have more than one active methods! Active methods: {methodnames}` where `{methodnames}` is the list of successful method names.

**Compatibility behavior:**
- `src.wakepy.core.activationresult.ActivationResult.active_method` is a deprecated property. It returns `self.method.name` when a successful method exists, otherwise `None`, and emits `DeprecationWarning` with the exact message: `'ActivationResult.active_method' is deprecated in wakepy 1.0.0 and will be removed in a future version. Use 'ActivationResult.method', instead.`
- `ActivationResult` uses dataclass-style value equality over its stored/derived fields, including the method result list, and a dataclass-style `repr`. The representation begins in the shape `ActivationResult(success=..., real_success=..., failure=..., mode_name=..., method=MethodInfo(...` and also includes the stored per-method results.

#### Filtering APIs: `src.wakepy.core.activationresult.ActivationResult.list_methods` and `src.wakepy.core.activationresult.ActivationResult.query`

`list_methods(...)` is a convenience filter:
- By default, `ignore_platform_fails=True`, so failures at `StageName.PLATFORM_SUPPORT` are omitted.
- By default, `ignore_unused=False`, so unused entries (`success is None`) are included.
- `ignore_unused=True` excludes unused entries.
- `ignore_platform_fails=False` includes platform-support failures.

`query(...)` is the lower-level filter:
- `success` is matched directly against each result’s `success` value and may contain any subset of `True`, `False`, and `None`.
- `fail_stages` applies only to failed entries (`success is False`). A failed entry is included only when `res.failure_stage in fail_stages`.
- Accepted stage filter values are `StageName` members or their string values such as `"PLATFORM_SUPPORT"`, `"REQUIREMENTS"`, and `"ACTIVATION"`.
- Successful and unused entries are not filtered by `fail_stages` once their `success` value is allowed.

#### Failure text: `src.wakepy.core.activationresult.ActivationResult.get_failure_text`

- Returns `""` when `success` is true.
- Otherwise begins with `Could not activate wakepy Mode "{mode_name}"!`; when `mode_name` is missing, `{mode_name}` is `[unnamed mode]`.
- If method results exist, the body is `Tried Methods (in the order of attempt):` followed by entries formatted as `(#index, method_name, failure_stage, failure_reason)` and ending with `The format of each item in the list is (index, method_name, failure_stage, failure_reason).`
- In this failure text, a missing failure stage is rendered as `N/A`, and an empty failure reason is rendered as `-`.
- If no method results were recorded, the body is exactly `Did not try any methods!`.
- With `newlines=True`, the header and list use line breaks. With `newlines=False`, the same content is returned as one line with spaces in place of paragraph/list line separators.
- This text is also the source used by mode activation warnings/errors, so the header and body shape are part of the observable activation contract.

### Component: Per-method activation records

#### Class: `src.wakepy.core.activationresult.MethodActivationResult`

**Import Path**: primary public form `from wakepy.core import MethodActivationResult`; also exported as `from wakepy import MethodActivationResult` and available from `from wakepy.core.activationresult import MethodActivationResult`.

**Signature:**
```python
@dataclass
class MethodActivationResult:
    method: MethodInfo
    success: bool | None
    failure_stage: StageName | None = None
    failure_reason: str = ""

    @property
    def method_name(self) -> str: ...

    @property
    def mode_name(self) -> str: ...

    def __repr__(self) -> str: ...
```

**Fields and properties:**
- `method` is the `MethodInfo` for the candidate method; it must expose `.name` and `.mode_name`.
- `success=True` means the method activated the mode.
- `success=False` means the method was tried and failed.
- `success=None` means the method was not used, typically because an earlier method succeeded.
- `failure_stage` may be `None` or a stage value. Failure-stage values must render as `PLATFORM_SUPPORT`, `REQUIREMENTS`, or `ACTIVATION` in representations and failure summaries.
- `failure_reason` defaults to `""`.
- `src.wakepy.core.activationresult.MethodActivationResult.method_name` returns `self.method.name`.
- `src.wakepy.core.activationresult.MethodActivationResult.mode_name` returns `self.method.mode_name`.

**Representation and equality:**
- `src.wakepy.core.activationresult.MethodActivationResult.__repr__` returns one of these compact status forms:
  - failure: `(FAIL @STAGE, method-name, "failure reason")`
  - success: `(SUCCESS, method-name)`
  - unused: `(UNUSED, method-name)`
- Failure entries include the quoted `failure_reason` whenever `success is False`, even if the reason is an empty string. Success and unused entries omit the reason.
- `str(instance)` is the same status string as `repr(instance)`.
- Instances compare by dataclass value: method info, success value, failure stage, and failure reason all participate in equality.

### Component: Fake-success introspection helpers

#### Function: `src.wakepy.core.mode.should_fake_success`

**Import Path**: `from wakepy.core.mode import should_fake_success`

**Signature:**
```python
def should_fake_success(wakepy_fake_success: str | None) -> bool: ...
```

**Behavior:**
- `None` returns `False`.
- Case-insensitive falsy strings are exactly `"0"`, `"no"`, `"false"`, `"n"`, `"f"`, and `""`; these return `False`.
- Any other string returns `True`, including values such as `"1"`, `"yes"`, `"True"`, and arbitrary non-falsy text.

#### Function: `src.wakepy.core.mode.add_fake_success_if_required`

**Import Path**: `from wakepy.core.mode import add_fake_success_if_required`

**Signature:**
```python
def add_fake_success_if_required(
    method_classes: list[type[Method]],
    wakepy_fake_success: str | None,
) -> list[type[Method]]: ...
```

**Behavior:**
- If `src.wakepy.core.mode.should_fake_success(wakepy_fake_success)` is false, returns the same list object unchanged.
- If fake success is enabled, returns a new list whose first item is the registered method class named `"WAKEPY_FAKE_SUCCESS"`, followed by the original method classes in their original order.
- This can make `ActivationResult.success` true while `ActivationResult.real_success` remains false when the only successful method result is the fake-success method.

## Current and global mode tracking

Wakepy tracks active modes in two scopes: the innermost active mode for the current context/thread, and a process-wide snapshot of all active modes across threads and nested contexts. This supports `current_mode()` lookup inside decorated/context-managed code while still allowing global activity inspection with `global_modes()` and `modecount()`.

### Component: Public tracking functions

#### Function: `src.wakepy.core.mode.current_mode`

**Import Path**: `from wakepy import current_mode`

**Signature:**
```python
def current_mode() -> Mode: ...
```

**Returns:**
- The exact active `Mode` instance for the calling thread and context; it is not a copy or wrapper.
- If modes are nested in the same context/thread, the innermost entered mode is current.

**Raises:**
- `NoCurrentModeError` when no mode is active in the current context/thread. The exception message is exactly `"No wakepy Modes active!"`.

**Notes (Logic & Behavior):**
- Entering a mode makes that `Mode` the current mode for the current context/thread.
- Entering another mode in the same context/thread temporarily replaces the previous current mode.
- Exiting the inner mode restores the previous outer `Mode` instance as current.
- `current_mode()` is context/thread-local: it must not return modes that are only active in another thread.

#### Function: `src.wakepy.core.mode.global_modes`

**Import Path**: `from wakepy import global_modes`

**Signature:**
```python
def global_modes() -> list[Mode]: ...
```

**Returns:**
- A new list snapshot containing the currently active `Mode` instances for the current Python process, including modes active in other threads and nested contexts.

**Notes (Logic & Behavior):**
- Mutating the returned list must not mutate wakepy’s internal active-mode registry.
- Each active nested mode is represented separately in the returned snapshot.
- The public contract is the snapshot contents/count; ordering is not a documented guarantee for this feature.
- When no modes are active, returns an empty list.

#### Function: `src.wakepy.core.mode.modecount`

**Import Path**: `from wakepy import modecount`

**Signature:**
```python
def modecount() -> int: ...
```

**Returns:**
- The current number of active `Mode` instances across the process.

**Notes (Logic & Behavior):**
- Counts nested modes separately.
- Counts modes active in other threads.
- Equivalent in meaning to `len(global_modes())` at the time of the call, but returns only the integer count.
- Observable count states include `0` when idle, `1` for one active mode, `2` for two nested modes in one thread, and `3` for three concurrently active modes in worker threads.

### Component: Exception and warning types used by tracking

#### Exception: `NoCurrentModeError`

**Import Path**: `from wakepy import NoCurrentModeError`

**Signature:**
```python
class NoCurrentModeError(RuntimeError): ...
```

`NoCurrentModeError` is the public exception raised by `current_mode()` when lookup is attempted outside any active wakepy mode in the current context/thread. Its effective error text for that case is exactly `"No wakepy Modes active!"`.

#### Warning: `ThreadSafetyWarning`

**Import Path**: `from wakepy.core.mode import ThreadSafetyWarning`

**Signature:**
```python
class ThreadSafetyWarning(UserWarning): ...
```

Wakepy supports multiple simultaneously active modes across threads, but a single `Mode` instance is not thread-safe to activate or deactivate from a thread different from the one where it was created. Cross-thread use emits `ThreadSafetyWarning` and also logs the same warning text.

The warning message has this dynamic form:
```text
Using the Mode {mode_name} with id ({object_id}) in thread {current_thread_id} but it was created in thread {creation_thread_id}. Wakepy Modes are not thread-safe!
```

The thread check is performed on both activation and deactivation paths, so using one `Mode` instance from another thread may warn when entering and/or exiting. Sharing a decorated function is safe because each decorated call uses its own `Mode` instance; sharing one already-created `Mode` object between threads is unsafe.

### Component: Lifecycle interaction and registry invariants

`Mode.__enter__()` activates the mode, registers it as the current mode for the current context/thread, and adds it to the process-wide active set. `Mode.__exit__()` deactivates the mode, restores the previous current mode for that context/thread, and removes the exited instance from the process-wide active set.

Required state invariants:
- Before any mode is entered in a context/thread, `current_mode()` raises `NoCurrentModeError` and `modecount()` is `0` if no other threads have active modes.
- Inside one active mode, `current_mode()` returns that same `Mode` instance and the process-wide count includes it.
- Inside nested modes, `current_mode()` returns the innermost active instance, while the process-wide count includes both active instances.
- After the inner mode exits, the outer instance is again current in that context/thread.
- After the outer mode exits, no current mode remains for that context/thread.

An unbalanced internal cleanup attempt before a mode was ever registered raises `RuntimeError` with the exact message `Cannot unset current mode, because it was never set! `. If cleanup cannot find the mode in the global active set, wakepy logs a warning containing `was not found in _all_modes. This can happen if the Mode was not entered in the current thread or context, or if it was already removed.` and does not raise for that condition.

## Method framework and registry

Wakepy’s method framework is the extension layer behind mode activation: `src.wakepy.core.method.Method` defines the contract for a keep-awake implementation, importing a named subclass makes it discoverable in the process-wide method registry, and activation helpers turn platform, requirement, enter, and heartbeat outcomes into `MethodActivationResult` records.

### Component: Method base class and lifecycle hooks

#### Class: `src.wakepy.core.method.Method`

**Import Path**: primary public form `from wakepy import Method`; also exported as `from wakepy.core import Method`; direct module form `from wakepy.core.method import Method` is supported.

```python
class Method(ABC):
    mode_name: ModeName | str
    supported_platforms: tuple[PlatformType, ...] = (PlatformType.ANY,)
    name: str = "__unnamed__"
    heartbeat_period: int | float = 55

    def __init__(self, **kwargs: object) -> None: ...
    @classmethod
    def is_unnamed(cls) -> bool: ...
    def caniuse(self) -> bool | None | str: ...
    def enter_mode(self) -> None: ...
    def exit_mode(self) -> None: ...
    def heartbeat(self) -> None: ...
    def process_dbus_call(self, call: DBusMethodCall) -> Any: ...
    def __str__(self) -> str: ...
    def __repr__(self) -> str: ...
```

**Contract:**
- A subclass represents one concrete method for one `mode_name`; `name` identifies the method inside that mode. `name == "__unnamed__"` means the class is not registry-visible. `src.wakepy.core.method.Method.is_unnamed()` returns whether `cls.name == "__unnamed__"`.
- `__init__(**kwargs)` stores `kwargs.pop("dbus_adapter", None)` on `self.dbus_adapter`, ignores any remaining keyword arguments, and validates `supported_platforms`.
- Base `src.wakepy.core.method.Method.enter_mode`, `src.wakepy.core.method.Method.exit_mode`, and `src.wakepy.core.method.Method.heartbeat` return `None`. Subclass implementations must also return only `None`; any other return value is treated as a failed method call by activation helpers.
- `caniuse()` may return `True`, `None`, `False`, a string reason, or raise an exception; `None` means uncertain/acceptable for activation.
- `src.wakepy.core.method.Method.__str__()` returns `"<wakepy Method: {ClassName}>"`; `src.wakepy.core.method.Method.__repr__()` returns `"<wakepy Method: {ClassName} at {hex(id(self))}>"`.
- `src.wakepy.core.method.Method.process_dbus_call(call)` delegates to `self.dbus_adapter.process(call)`. If no adapter is set, it raises `RuntimeError` with message shape `{ClassName} cannot process dbus method call "{call}" as it does not have a DBusAdapter.` If adapter processing raises, it raises `DBusCallError` with exact message shape `DBus call of method '{call.method.name}' on interface '{call.method.interface}' with args {call.args} failed with message: {exc}`.

### Component: Activation helper functions

**Import Path**: `from wakepy.core.method import _check_supported_platforms, activate_method, caniuse_fails, has_enter, has_exit, has_heartbeat, try_enter_and_heartbeat`

#### Function: `src.wakepy.core.method._check_supported_platforms`

```python
def _check_supported_platforms(
    supported_platforms: tuple[PlatformType, ...], classname: str
) -> None: ...
```

Validates that `supported_platforms` is a tuple and every item is a `PlatformType`. Raises `ValueError` with `The supported_platforms of {classname} must be a tuple of PlatformType!`; for an invalid tuple item the message appends ` One item ({p}) is of type "{type(p)}"`.

#### Function: `src.wakepy.core.method.caniuse_fails`

```python
def caniuse_fails(method: Method) -> tuple[bool, str]: ...
```

Normalizes `method.caniuse()`: `True` or `None` -> `(False, "")`; `False` -> `(True, "")`; any other returned value -> `(True, str(value))`; any raised exception -> `(True, str(exc))`.

#### Functions: `src.wakepy.core.method.has_enter`, `src.wakepy.core.method.has_exit`, `src.wakepy.core.method.has_heartbeat`

```python
def has_enter(method: Method) -> bool: ...
def has_exit(method: Method) -> bool: ...
def has_heartbeat(method: Method) -> bool: ...
```

Return whether the concrete class supplies an implementation different from the base `Method` hook. Overrides inherited from an intermediate subclass count as present.

#### Function: `src.wakepy.core.method.try_enter_and_heartbeat`

```python
def try_enter_and_heartbeat(
    method: Method,
) -> tuple[bool, str, datetime.datetime | None]: ...
```

Attempts activation by calling `enter_mode()` when implemented, then `heartbeat()` when implemented. Returns `(success, err_message, heartbeat_call_time)`, where `heartbeat_call_time` is the UTC timestamp captured immediately before calling `heartbeat()`.

Behavioral cases:
- Failed `enter_mode()` returns `(False, repr(exc_or_value_error), None)` and does not use heartbeat.
- Missing both `enter_mode()` and `heartbeat()` returns `False` with exact message `Method {ClassName} ({method.name}) is not properly defined! Missing implementation for both, enter_mode() and heartbeat()!`.
- Missing `enter_mode()` plus successful heartbeat returns `(True, "", heartbeat_call_time)`.
- Successful `enter_mode()` plus missing heartbeat returns `(True, "", None)`.
- Successful `enter_mode()` plus failed heartbeat returns `False` and the heartbeat error text after calling `exit_mode()` if available.
- If `enter_mode()` or `heartbeat()` returns a non-`None` value, the failure text is `repr(ValueError(...))` and contains `returned an unsupported value {value}. The only accepted return value is None`.
- If rollback through `exit_mode()` fails after a successful enter and failed heartbeat, `RuntimeError` is raised with prefix `Entered {ClassName} ({method.name}) but could not exit! Original error: ...`.

#### Function: `src.wakepy.core.method.activate_method`

```python
def activate_method(method: Method) -> tuple[MethodActivationResult, Heartbeat | None]: ...
```

Activates one method and returns a `MethodActivationResult` plus an optional `src.wakepy.core.heartbeat.Heartbeat`. The result’s `method` field is `MethodInfo._from_method(method)`.

**Raises:** `ValueError("Methods without a name may not be used to activate modes!")` if `method.is_unnamed()` is true.

**Result contract:**
- Platform support check failure sets `success=False`, `failure_stage=StageName.PLATFORM_SUPPORT`, `failure_reason=""`, and returns no heartbeat. `IdentifiedPlatformType.UNKNOWN` is not an automatic failure unless platform support is explicitly `False`.
- Requirement failure sets `failure_stage=StageName.REQUIREMENTS` and uses the message from `caniuse_fails`.
- Enter/heartbeat activation failure sets `failure_stage=StageName.ACTIVATION` and uses the error message from `try_enter_and_heartbeat`.
- Success sets `success=True`, leaves `failure_stage is None`, leaves `failure_reason == ""`, and returns `None` when no heartbeat implementation was used.
- When heartbeat support succeeds, constructs `src.wakepy.core.heartbeat.Heartbeat(method, heartbeat_call_time)`, calls `src.wakepy.core.heartbeat.Heartbeat.start()`, and returns that heartbeat object; the return value of `start()` is not used to decide activation success.

### Component: Heartbeat wrapper

#### Class: `src.wakepy.core.heartbeat.Heartbeat`

**Import Path**: `from wakepy.core.heartbeat import Heartbeat`

```python
class Heartbeat:
    def __init__(
        self, method: Method, heartbeat_call_time: datetime.datetime | None = None
    ) -> None: ...
    def start(self) -> bool: ...
    def stop(self) -> bool: ...
```

`Heartbeat` stores the constructor arguments as public attributes: `method` and `prev_call` (`prev_call` is the supplied `heartbeat_call_time`). `src.wakepy.core.heartbeat.Heartbeat.start()` returns `True`, and `src.wakepy.core.heartbeat.Heartbeat.stop()` returns `True`.

### Component: Registry lookup APIs

The registry is process-global and keyed first by `mode_name`, then by method `name`. Importing a module that defines a named `Method` subclass registers that class; unnamed classes are skipped.

#### Function: `src.wakepy.core.registry.register_method`

**Import Path**: `from wakepy.core.registry import register_method`

```python
def register_method(method_class: type[Method]) -> None: ...
```

Registers `method_class` unless `method_class.is_unnamed()` is true. Registering the same class repeatedly is a no-op. Method-name uniqueness is enforced per mode: the same `name` may exist in different modes, but registering a different class with the same `name` in the same `mode_name` raises `MethodRegistryError` with message containing `Duplicate Method name "{method_class.name}"`.

#### Function: `src.wakepy.core.registry.get_method`

**Import Path**: primary tested/core form `from wakepy.core import get_method`; direct module form `from wakepy.core.registry import get_method` is also supported.

```python
def get_method(
    method_name: str, mode_name: ModeNameValue | str | None = None
) -> type[Method]: ...
```

Looks up one registered method class. With `mode_name` provided, only that mode’s registry is searched. Without `mode_name`, the method name must be unique across all modes.

**Raises:**
- Missing method: `ValueError` with message `No Method with name "{method_name}" found! Check that the name is correctly spelled and that the module containing the class is being imported.`
- Ambiguous name across modes: `ValueError` with message `Multiple ({n}) Methods with name "{method_name}" found! The selection is unambiguous. Found modes: {modes}` where `modes` is the tuple of matching `mode_name` values.

#### Function: `src.wakepy.core.registry.get_methods`

**Import Path**: primary tested/core form `from wakepy.core import get_methods`; direct module form `from wakepy.core.registry import get_methods` is also supported.

```python
def get_methods(
    names: list[str] | tuple[str, ...] | set[str],
    mode_name: ModeName | None = None,
) -> list[type[Method]] | tuple[type[Method], ...] | set[type[Method]]: ...
```

Bulk lookup through `get_method`. A list returns a list in the same order, a tuple returns a tuple in the same order, and a set returns a set. Unsupported `names` types raise `TypeError("`names` must be a list, tuple or set")`.

#### Function: `src.wakepy.core.registry.get_methods_for_mode`

**Import Path**: primary tested/core form `from wakepy.core import get_methods_for_mode`; direct module form `from wakepy.core.registry import get_methods_for_mode` is also supported.

```python
def get_methods_for_mode(mode_name: ModeName | str) -> list[type[Method]]: ...
```

Returns the registered method classes for one mode as a list of that mode’s registry values in per-mode registration/definition order. If no methods are registered for `mode_name`, returns `[]` rather than raising.

### Component: Fake-success method and enum dependency

#### Class: `src.wakepy.methods._testing.WakepyFakeSuccess`

**Import Path**: `from wakepy.methods._testing import WakepyFakeSuccess` (the source-qualified name is `src.wakepy.methods._testing.WakepyFakeSuccess`).

```python
class WakepyFakeSuccess(Method):
    name = WAKEPY_FAKE_SUCCESS
    mode_name = "_fake"
    supported_platforms = (PlatformType.ANY,)
    def enter_mode(self) -> None: ...
```

`WakepyFakeSuccess` is a normal auto-registered `Method` used by the `WAKEPY_FAKE_SUCCESS` simulated-activation mechanism. Its `enter_mode()` returns `None`, so activation succeeds without external I/O; prioritization treats this method specially when the environment variable enables fake success.

`src.wakepy.core.strenum.StrEnumMeta` is the metaclass behind wakepy’s string enums used by constants such as `ModeName`, `PlatformType`, and `StageName`. `src.wakepy.core.strenum.StrEnumMeta.keys` exposes enum member keys, `src.wakepy.core.strenum.StrEnumMeta.values` exposes enum member values, and containment checks are value-based; this supports method registry and activation comparisons without making `StrEnumMeta` itself part of the main method API.

This section depends on the shared contracts for `MethodActivationResult`, `MethodInfo`, `StageName`, `PlatformType`, `ModeName`, and `DBusMethodCall` described in the activation-result, platform, mode-selection, and D-Bus sections.

## Platform and environment detection

Wakepy centralizes OS-family detection and platform suitability checks in `wakepy.core.platform`. This ability feeds method activation and prioritization, and provides stable diagnostic text for unknown or unsupported environments.

### Component: Current platform identification

#### Function: `src.wakepy.core.platform.get_current_platform`

**Import Path**: `from wakepy.core.platform import get_current_platform`

**Signature:**
```python
def get_current_platform() -> IdentifiedPlatformType: ...
```

**Behavior:** Calls `platform.system()` and maps the result as follows:

| `platform.system()` | return value |
| --- | --- |
| `"Windows"` | `IdentifiedPlatformType.WINDOWS` |
| `"Darwin"` | `IdentifiedPlatformType.MACOS` |
| `"Linux"` | `IdentifiedPlatformType.LINUX` |
| `"FreeBSD"` | `IdentifiedPlatformType.FREEBSD` |
| anything else | `IdentifiedPlatformType.UNKNOWN` |

If the system string is not recognized, emits a `UserWarning` whose message starts with `Could not detect current platform! Debug info:\n` and appends `get_platform_debug_info()` output.

**Enum compatibility:** `IdentifiedPlatformType` and `PlatformType` are string-enum-style values. The concrete OS members share the same string values, so comparisons such as `get_current_platform() == PlatformType.WINDOWS` and `IdentifiedPlatformType.LINUX == PlatformType.LINUX` are true.

**Import-time state:** `CURRENT_PLATFORM` is computed once when `wakepy.core.platform` is imported by calling `get_current_platform()`. It is also re-exported by `wakepy.core` and consumed by activation, prioritization, and CLI logic; later calls to `get_current_platform()` do not automatically update that cached constant.

### Component: Platform support matching

#### Function: `src.wakepy.core.platform.get_platform_supported`

**Import Path**: `from wakepy.core.platform import get_platform_supported`

**Signature:**
```python
def get_platform_supported(
    platform: IdentifiedPlatformType,
    supported_platforms: tuple[PlatformType, ...],
) -> bool | None: ...
```

**Behavior:** Evaluates whether a detected `IdentifiedPlatformType` is covered by a method’s declared `supported_platforms` tuple.

- Iterates `supported_platforms` in tuple order and returns `True` immediately on the first matching entry.
- If no entry matches and `platform` is `IdentifiedPlatformType.UNKNOWN`, returns `None` to mean “support unknown”.
- If no entry matches and the platform is known, returns `False`.
- `PlatformType.ANY` matches every input, including `UNKNOWN`.
- `PlatformType.BSD` currently matches `IdentifiedPlatformType.FREEBSD`.
- `PlatformType.UNIX_LIKE_FOSS` matches Linux and FreeBSD.
- Exact platform entries (`WINDOWS`, `LINUX`, `MACOS`, `FREEBSD`, `UNKNOWN`) match their corresponding identified platform values.

Invalid entries in `supported_platforms` are not silently ignored; lookup failures such as `KeyError` may propagate. Method activation treats only an explicit `False` from this function as a platform-support failure, while `None` means the platform is unknown rather than definitely unsupported.

### Component: Platform debug information

#### Function: `src.wakepy.core.platform.get_platform_debug_info_dict`

**Import Path**: `from wakepy.core.platform import get_platform_debug_info_dict`

**Signature:**
```python
def get_platform_debug_info_dict() -> dict[str, str]: ...
```

**Returns:** A dictionary of string keys and string values describing the current runtime environment. Standard keys are inserted in this exact order before release-file metadata is appended:

1. `os.name`
2. `sys.platform`
3. `platform.system()`
4. `platform.release()`
5. `platform.machine()`
6. `sysconfig.get_platform()`
7. `DESKTOP_SESSION`

`DESKTOP_SESSION` is read from the environment and uses the literal value `[not set]` when absent. After these keys, the function merges the dictionary returned by `get_etc_os_release()`, preserving that dictionary’s iteration order.

**Failure behavior:** Collection is protected by one broad exception handler. If any collection step raises, wakepy emits a warning with the exact message `Error in creating platform debug info` and returns the partially populated dictionary. Because `os.name` and `sys.platform` are inserted before the first `platform.*` access, a failure at that point returns a dict containing those two keys.

#### Function: `src.wakepy.core.platform.get_platform_debug_info`

**Import Path**: `from wakepy.core.platform import get_platform_debug_info`

**Signature:**
```python
def get_platform_debug_info() -> str: ...
```

**Behavior:** Formats `get_platform_debug_info_dict()` directly as a newline-joined bullet list in dictionary iteration order. Each item is rendered exactly as:

```text
- {key}: {val}
```

The function does not sort keys, add a trailing newline, or add extra indentation. It is the text embedded in unknown-platform warnings and CLI diagnostics.

### Component: Release-file metadata

#### Function: `src.wakepy.core.platform.get_etc_os_release`

**Import Path**: `from wakepy.core.platform import get_etc_os_release`

**Signature:**
```python
def get_etc_os_release() -> dict[str, str]: ...
```

**Behavior:** Reads lightweight Linux/Unix release metadata for diagnostics.

**File precedence:**
1. Use `/etc/os-release` if it exists.
2. Otherwise use `/etc/lsb-release` if it exists.
3. If neither exists, return `{}` without opening either file.

Only one file is read. The fallback file is considered only when `/etc/os-release` does not exist.

**Parsing contract:**
- Iterates file lines in order.
- Splits each line once on the first `=`.
- Output keys are exactly `({release_file}) {KEY}`, for example `(/etc/os-release) NAME` or `(/etc/lsb-release) BAR`.
- Output values are `value.strip()` strings; surrounding quotes are preserved.
- Keys listed as ignored release-file metadata are omitted; `BUG_REPORT_URL` is one such omitted key.
- Malformed lines without `=` are not normalized or skipped by a tolerant parser; the split/unpack error propagates when this function is called directly.

Together, `src.wakepy.core.platform.get_current_platform`, `src.wakepy.core.platform.get_platform_supported`, `src.wakepy.core.platform.get_platform_debug_info_dict`, `src.wakepy.core.platform.get_platform_debug_info`, and `src.wakepy.core.platform.get_etc_os_release` define the platform/environment detection contract used by wakepy’s method framework and diagnostics.

## D-Bus abstraction layer

Wakepy’s D-Bus abstraction layer separates D-Bus call descriptions from the client library used to send them. `DBusAddress`, `DBusMethod`, and `DBusMethodCall` model call targets and arguments, while `DBusAdapter` and `JeepneyDBusAdapter` provide connection management and request execution.

### Component: D-Bus data models

#### `DBusAddress`

**Import Path**: `from wakepy.core import DBusAddress`; `from wakepy.core.dbus import DBusAddress`

Minimal schema:
```python
class DBusAddress(NamedTuple):
    service: str
    path: str
    interface: str
    bus: str | BusType | None = BusType.SESSION
```
`BusType` is exported from `wakepy.core` and `wakepy.core.dbus`; it has at least `BusType.SESSION` and `BusType.SYSTEM`, with string values/rendering compatible with `"SESSION"` and `"SYSTEM"`.

#### `src.wakepy.core.dbus.DBusMethod`

**Import Path**: primary tested form `from wakepy.core import DBusMethod`; also `from wakepy.core.dbus import DBusMethod`

```python
class DBusMethod(NamedTuple):
    name: str
    signature: str | None
    params: tuple[str, ...] | None = None
    output_signature: str | None = None
    output_params: tuple[str, ...] | None = None
    service: str | None = None
    path: str | None = None
    interface: str | None = None
    bus: str | BusType | None = BusType.SESSION

    def of(self, addr: DBusAddress) -> DBusMethod: ...
    def completely_defined(self) -> bool: ...
    def to_call(self, args: CallArguments = None) -> DBusMethodCall: ...
```

`src.wakepy.core.dbus.DBusMethod.of` returns a new method with `service`, `path`, `interface`, and `bus` copied from `addr`, preserving the method’s name, signatures, and parameter-name tuples. `completely_defined()` is true only when `service`, `path`, `interface`, and `bus` are all non-`None`. `src.wakepy.core.dbus.DBusMethod.to_call` constructs a `DBusMethodCall`; incomplete methods are rejected by the call constructor with `ValueError("DBusMethodCall requires completely defined DBusMethod!")`.

#### `src.wakepy.core.dbus.DBusMethodCall`

**Import Path**: primary tested form `from wakepy.core import DBusMethodCall`; also `from wakepy.core.dbus import DBusMethodCall`

```python
class DBusMethodCall:
    def __init__(self, method: DBusMethod, args: dict[str, Any] | tuple[Any, ...] | list[Any] | None = None): ...
    def get_kwargs(self) -> dict[str, Any] | None: ...
    def __repr__(self) -> str: ...
```

A `DBusMethodCall` stores `.method` and normalized positional `.args`. Supported argument inputs are `None`, tuple, list, or dict. `None`/omitted becomes `()`, tuples are preserved, lists become tuples, and dicts are reordered to match `method.params`.

Validation rules:
- `method` must be completely defined, otherwise raise `ValueError("DBusMethodCall requires completely defined DBusMethod!")`.
- When `method.params` exists, tuple/list/dict argument count must match exactly; otherwise raise `ValueError("Expected args to have N items! (has: M)")` with the actual numbers.
- Dict args require `method.params` to be defined. Without params, raise exactly: `ValueError("args cannot be a dictionary if method does not have the params defined! Either add params to the DBusMethod 'test-method' or give args as a tuple or a list.")`, substituting the actual method name in the quoted position.
- Dict keys must match `method.params` exactly; otherwise raise `ValueError("The keys in `args` do not match the keys in the DBusMethod params! Expected: {method.params}. Got: {tuple(args)}")`.

`src.wakepy.core.dbus.DBusMethodCall.get_kwargs` returns `{param_name: value}` when params exist, otherwise `None`. `src.wakepy.core.dbus.DBusMethodCall.__repr__` returns `"<{service} {args_tuple} | bus: {bus}>"`, for example `"<wakepy.foo (1, '2', 3) | bus: SESSION>"`.

### Component: Adapter base class and selection helpers

#### `src.wakepy.core.dbus.DBusAdapter`

**Import Path**: `from wakepy.core.dbus import DBusAdapter`; re-exported as `from wakepy.core import DBusAdapter` and `from wakepy import DBusAdapter`

```python
class DBusAdapter:
    def __init__(self) -> None: ...
    def process(self, call: DBusMethodCall) -> object: ...
    def _get_connection(self, bus: str | BusType | None = BusType.SESSION) -> object: ...
    def close_connections(self) -> None: ...
```

`DBusAdapter` owns a per-bus connection cache. Subclasses are expected to provide `process(call)`, `_create_new_connection(bus)`, and `close_connection(connection)`. The base `_create_new_connection` and `close_connection` raise `NotImplementedError("Implement in subclass")`.

`src.wakepy.core.dbus.DBusAdapter._get_connection` returns a cached connection for the requested bus when present; otherwise it creates one through `_create_new_connection(bus)`, stores it under that bus key, and returns it. `src.wakepy.core.dbus.DBusAdapter.close_connections` closes every cached connection with `close_connection(connection)` and removes it from the cache, so a later `_get_connection()` for the same bus creates a fresh connection.

#### `src.wakepy.core.dbus.get_dbus_adapter`

**Import Path**: `from wakepy.core.dbus import get_dbus_adapter`

```python
def get_dbus_adapter(
    dbus_adapter: type[DBusAdapter] | list[type[DBusAdapter]] | tuple[type[DBusAdapter], ...] | None = None,
) -> DBusAdapter | None: ...
```

`None` delegates to `src.wakepy.core.dbus.get_default_dbus_adapter`. A single adapter class is instantiated directly and constructor exceptions propagate. A list/tuple of adapter classes is tried in order; constructor exceptions are suppressed for that sequence case only, and the first successfully constructed adapter is returned. If all sequence candidates fail, return `None`.

#### `src.wakepy.core.dbus.get_default_dbus_adapter`

**Import Path**: `from wakepy.core.dbus import get_default_dbus_adapter`

```python
def get_default_dbus_adapter() -> DBusAdapter | None: ...
```

Attempts the lazy top-level import `from wakepy import JeepneyDBusAdapter`. If that import raises `ImportError`, return `None`; otherwise return a new `JeepneyDBusAdapter()` instance. Other construction-time exceptions are not part of the swallowed default-import failure path.

### Component: Jeepney-backed adapter

#### `src.wakepy.dbus_adapters.jeepney.JeepneyDBusAdapter`

**Import Path**: primary public form `from wakepy import JeepneyDBusAdapter`; also `from wakepy.dbus_adapters.jeepney import JeepneyDBusAdapter`

```python
class JeepneyDBusAdapter(DBusAdapter):
    timeout = 2
    def process(self, call: DBusMethodCall) -> object: ...
```

`src.wakepy.dbus_adapters.jeepney.JeepneyDBusAdapter.process` converts the wakepy `DBusMethodCall` into a jeepney method-call message, uses the cached connection for `call.method.bus`, sends the request with `timeout=self.timeout`, and returns the jeepney `unwrap_msg(reply)` result. Successful calls therefore return the unwrapped reply object/tuple, such as `(5,)` or `("cat", 6)`. Call-time service, method, signature, and type errors are not normalized by this adapter; the underlying jeepney or packing exceptions propagate.

`JeepneyDBusAdapter` creates connections with jeepney’s blocking D-Bus connection opener and implements connection closing by calling `connection.close()`, which is what `src.wakepy.core.dbus.DBusAdapter.close_connections` uses for cached jeepney connections.

`wakepy.dbus_adapters.jeepney.DBusNotFoundError` is a `RuntimeError`. It is raised when connection creation catches a `KeyError` whose text mentions `DBUS_SESSION_BUS_ADDRESS`; the message begins `The environment variable DBUS_SESSION_BUS_ADDRESS is not set!` and explains that a session bus must be running and exposed through that environment variable. Other `KeyError` causes propagate unchanged.

Cross-module interaction: Unix desktop methods build `DBusMethod` values, bind them with `DBusAddress` via `src.wakepy.core.dbus.DBusMethod.of`, convert them with `src.wakepy.core.dbus.DBusMethod.to_call`, and pass the resulting `src.wakepy.core.dbus.DBusMethodCall` to a configured adapter. Method-level D-Bus error wrapping, when used, happens outside the adapter layer.

## CLI keep-awake workflow

Wakepy’s CLI is the `wakepy` console script and `python -m wakepy` workflow. It lives in the importable module `wakepy.__main__`, parses mode and verbosity flags, activates the selected keep-awake `Mode` with CLI-specific failure reporting, renders a startup banner, and remains active until interrupted.

### Component: public CLI module and primary workflow

#### Function: `src.wakepy.__main__.run_wakepy`

**Import Path**: `from wakepy.__main__ import run_wakepy`

```python
def run_wakepy(sysargs: list[str]) -> Mode: ...
```

**Behavior:** Parses `sysargs`, configures stdlib logging using the parsed verbosity, selects `keep.running` or `keep.presenting`, creates a `Mode` for that mode with `handle_activation_error` as the activation-failure callback, enters it, prints the CLI banner, waits until `KeyboardInterrupt`, and returns the `Mode` instance.

**Side effects and control flow:**
- Logging is configured with `logging.basicConfig(level=_get_logging_level(args.verbose), format="%(asctime)s - %(levelname)s - %(message)s")`.
- Activation failure is handled by callback; if the mode enters with `mode.active is False`, the workflow exits the context via `ModeExit` and returns the inactive mode rather than raising an activation exception.
- On active startup, it prints `get_wakepy_cli_info(mode, ascii_only, deprecations)`.
- After the wait loop returns, it prints `print("\n", end="")` to place subsequent logs/output on a fresh line.
- After context exit, it prints `"\nExited."` only when `mode.result` exists and `mode.result.success` is true.

### Component: argument parsing, mode resolution, and verbosity

#### Function: `src.wakepy.__main__.parse_args`

**Import Path**: `from wakepy.__main__ import parse_args`

```python
def parse_args(args: list[str] | None = None) -> argparse.Namespace: ...
```

Parses CLI arguments for program name `wakepy`. The returned namespace exposes these attributes: `keep_running: bool`, `k: bool`, `keep_presenting: bool`, `presentation: bool`, and `verbose: int`.

Supported flags:
- `-r`, `--keep-running`: sets `keep_running=True`; default mode when no mode flag is selected.
- `-p`, `--keep-presenting`: sets `keep_presenting=True`.
- `-v`, `--verbose`: `action="count"`, so `-v` gives `1`, `-vv` gives `2`, and default is `0`.
- Deprecated hidden aliases remain accepted: `-k` sets `k=True`, and `--presentation` sets `presentation=True`.

Invalid arguments follow normal `argparse` behavior, including raising `SystemExit`.

#### Function: `src.wakepy.__main__._get_mode_name`

**Import Path**: `from wakepy.__main__ import _get_mode_name`

```python
def _get_mode_name(args: argparse.Namespace) -> ModeName: ...
```

Reads `args.keep_running`, `args.k`, `args.keep_presenting`, and `args.presentation`. Current and deprecated flags are equivalent for mode choice: `keep_running or k` selects `ModeName.KEEP_RUNNING`; `keep_presenting or presentation` selects `ModeName.KEEP_PRESENTING`.

**Returns / raises:**
- No mode flag returns `ModeName.KEEP_RUNNING`.
- Exactly one selected mode returns its `ModeName`.
- Selecting both modes raises `ValueError` with exact message `You may only select one of the modes! See: "wakepy -h"`.

#### Function: `src.wakepy.__main__._get_deprecations`

**Import Path**: `from wakepy.__main__ import _get_deprecations`

```python
def _get_deprecations(args: argparse.Namespace) -> str: ...
```

Reads `args.k` and `args.presentation` and returns `""` when neither deprecated flag was used. Otherwise returns notices joined by `"\n"`, in `-k` then `--presentation` order. The `-k` notice is:

`Using -k is deprecated in wakepy 0.10.0, and will be removed in a future release. Use -r/--keep-running, instead. Note that this is the default value so -r is optional.`

The `--presentation` notice is:

`Using --presentation is deprecated in wakepy 0.10.0, and will be removed in a future release. Use -p/--keep-presenting, instead. `

#### Function: `src.wakepy.__main__._get_logging_level`

**Import Path**: `from wakepy.__main__ import _get_logging_level`

```python
def _get_logging_level(verbosity: int) -> int: ...
```

Maps `0` to `logging.WARNING`, `1` to `logging.INFO`, and any value `>= 2` to `logging.DEBUG`. Negative or otherwise unsupported fallback values raise `AssertionError`.

### Component: banner text and terminal symbols

#### Function: `src.wakepy.__main__.get_wakepy_cli_info`

**Import Path**: `from wakepy.__main__ import get_wakepy_cli_info`

```python
def get_wakepy_cli_info(mode: Mode, ascii_only: bool, deprecations: str) -> str: ...
```

Formats the startup banner string. It uses the package version in the logo with a `v.` prefix, truncating the version text to 24 characters before padding. The displayed mode name is `mode.name` or `"(unknown mode)"`, truncated to 43 characters. The displayed method is `mode.active_method.name` or `"(no method)"`, truncated to 42 characters.

The banner always marks `Programs keep running` as enabled. It marks `Display kept on, screenlock disabled` as enabled only when the displayed mode is `ModeName.KEEP_PRESENTING`. If `deprecations` is non-empty, it appends two newlines followed by wrapped text prefixed `DEPRECATION NOTICE: ` and a final newline; wrapping uses a width of 66. If `mode.result.real_success` is false, it appends a warning block beginning `WARNING: You are using the WAKEPY_FAKE_SUCCESS. Wakepy is not active.` and referencing the WAKEPY_FAKE_SUCCESS documentation.

#### Function: `src.wakepy.__main__._get_success_or_fail_symbol`

**Import Path**: `from wakepy.__main__ import _get_success_or_fail_symbol`

```python
def _get_success_or_fail_symbol(success: bool, ascii_only: bool) -> str: ...
```

Returns `"x"` for successful ASCII output, `"✔"` for successful Unicode output, and `" "` for failure in either character set.

#### Function: `src.wakepy.__main__.get_should_use_ascii_only`

**Import Path**: `from wakepy.__main__ import get_should_use_ascii_only`

```python
def get_should_use_ascii_only() -> bool: ...
```

Returns `True` only for the Windows + PyPy combination: the current platform is identified as Windows and `platform.python_implementation().lower() == "pypy"`. All other environments return `False`.

#### Function: `src.wakepy.__main__.get_spinner_symbols`

**Import Path**: `from wakepy.__main__ import get_spinner_symbols`

```python
def get_spinner_symbols(ascii_only: bool = False) -> list[str]: ...
```

Returns `['|', '/', '-', '\\']` when `ascii_only=True`. Otherwise returns `['⢎⡰', '⢎⡡', '⢎⡑', '⢎⠱', '⠎⡱', '⢊⡱', '⢌⡱', '⢆⡱']`.

### Component: idle loop and activation failure reporting

#### Function: `src.wakepy.__main__.wait_until_keyboardinterrupt`

**Import Path**: `from wakepy.__main__ import wait_until_keyboardinterrupt`

```python
def wait_until_keyboardinterrupt(ascii_only: bool) -> None: ...
```

Cycles forever through `get_spinner_symbols(ascii_only)` until `KeyboardInterrupt`, which is swallowed. Each frame is printed as a carriage-return-updated single line beginning with `"\r  "`, containing the spinner symbol, padded spacing, and ending with `[Press Ctrl+C to exit] `; ASCII mode uses padding width 32 and Unicode mode uses width 31. The loop sleeps `0.8` seconds between frames and returns `None` after interruption.

#### Function: `src.wakepy.__main__.handle_activation_error`

**Import Path**: `from wakepy.__main__ import handle_activation_error`

```python
def handle_activation_error(result: ActivationResult) -> None: ...
```

Prints exactly one custom multi-line support/issue-report message and returns `None`. The text begins with `Wakepy could not activate the "{result.mode_name}" mode.` and includes the wakepy version, mode name, Python version, platform debug information, the issue tracker URL `https://github.com/fohrloop/wakepy/issues/`, an `Additional details` prompt, and `Thank you!`. The message is a CLI guidance template, not the structured `ActivationResult.get_failure_text()` summary.

## Windows inhibition method

Wakepy’s Windows backend provides the `SetThreadExecutionState` method for both keep-running and keep-presenting modes. Because Windows execution-state flags are scoped to the thread that sets them, each activation uses an internal worker thread so multiple active wakepy modes can coexist and be released independently.

### Component: Public Windows method module surface

**Import Paths:**
- `import wakepy.methods.windows as windows`
- `from wakepy.methods.windows import Flags, WindowsKeepPresenting, WindowsKeepRunning`

#### Enum: `Flags`

```python
class Flags(enum.IntFlag): ...
```

`Flags` defines the Windows execution-state bitmasks used by this backend:

| Member | Value contract |
| --- | --- |
| `Flags.KEEP_RUNNING` | `ES_CONTINUOUS | ES_SYSTEM_REQUIRED` = `2147483649` |
| `Flags.KEEP_PRESENTING` | `ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED` = `2147483651` |
| `Flags.RELEASE` | `ES_CONTINUOUS` = `2147483648` |

#### Classes: `WindowsKeepRunning` and `WindowsKeepPresenting`

```python
class WindowsKeepRunning(WindowsSetThreadExecutionState):
    mode_name = ModeName.KEEP_RUNNING
    flags = Flags.KEEP_RUNNING
    name = "SetThreadExecutionState"

class WindowsKeepPresenting(WindowsSetThreadExecutionState):
    mode_name = ModeName.KEEP_PRESENTING
    flags = Flags.KEEP_PRESENTING
    name = "SetThreadExecutionState"
```

Both classes are `Method` subclasses registered through the shared method framework. They declare `supported_platforms = (PlatformType.WINDOWS,)` through their shared base class, use the public method name `"SetThreadExecutionState"`, and differ only by `mode_name` and `flags`.

### Component: Shared Windows method behavior

`WindowsSetThreadExecutionState` is the shared abstract base exposed as `windows.WindowsSetThreadExecutionState`. Subclasses must expose a `flags` attribute whose value is a `Flags` member; the concrete subclasses satisfy this with class attributes.

```python
class WindowsSetThreadExecutionState(Method, ABC):
    _wait_for_worker_timeout: float = 5
    _release_event_timeout: int | float | None = None

    def __init__(self, **kwargs: object) -> None: ...
    def enter_mode(self) -> None: ...
    def exit_mode(self) -> None: ...
```

Initialization must create these compatibility fields:
- `self._inhibiting_thread: Thread | None = None`
- `self._release: Event`
- `self._queue_from_thread: Queue[int | Exception]`

`enter_mode()` starts a normal `threading.Thread` for the inhibition work, then waits for the first queue response before returning. The first Windows API call uses `self.flags.value`.

`exit_mode()` sets the release event, waits for one queue response from the worker, joins the worker if `self._inhibiting_thread` is set, and finally sets `self._inhibiting_thread = None`. Calling `exit_mode()` before `enter_mode()` can still succeed if `self._queue_from_thread` already contains an integer response; it still sets the release event and leaves `_inhibiting_thread` as `None`.

Queue responses are interpreted identically during activation and release:
- `int`: success; the value represents the previous execution-state flags.
- `Exception`: re-raise that exception in the caller.
- anything else: raise `RuntimeError(f"Unknown result type: {type(res)} ({res})")`, e.g. `Unknown result type: <class 'str'> (foo)`.

### Component: Observable Windows API error contracts

Activation and release each surface failures from the underlying `SetThreadExecutionState` call through `enter_mode()` or `exit_mode()`:

- If accessing or calling `ctypes.windll.kernel32.SetThreadExecutionState` fails with `AttributeError`, raise `RuntimeError("Could not use kernel32.dll!")`.
- If `SetThreadExecutionState(...)` returns `0`, raise `RuntimeError("SetThreadExecutionState returned NULL")`.
- Successful calls return the previous thread execution-state flags as an unsigned 32-bit integer. The backend must configure the ctypes return type accordingly so high-bit flag values such as `2147483649` are not treated as negative signed integers.

On normal entry/exit, `SetThreadExecutionState` is called once with the mode-specific flag on entry and once with `Flags.RELEASE.value` on exit. This worker-thread behavior is internal to the Windows method and is separate from wakepy’s public `Mode` thread-safety rules.

## macOS caffeinate method

Wakepy’s macOS backend implements both keep-awake modes by launching the system `caffeinate` command on mode entry and terminating that subprocess on mode exit. The running-mode variant uses plain `caffeinate`; the presenting-mode variant adds `-d` so the display is also kept awake.

### Component: macOS method module and registration

**Verified import/use surface:**
```python
from wakepy.methods import macos
macos.CaffeinateKeepRunning
macos.CaffeinateKeepPresenting
```

The `wakepy.methods` package must import the `macos` module during package initialization (for example as a package-level `macos` module attribute). This is required so the concrete `Method` subclasses are defined and registered with wakepy’s method registry when method modules are loaded.

The internal shared owner class is `src.wakepy.methods.macos._MacCaffeinate`. It is not the primary user-facing method selection surface, but it owns the lifecycle methods `src.wakepy.methods.macos._MacCaffeinate.enter_mode` and `src.wakepy.methods.macos._MacCaffeinate.exit_mode` used by both concrete macOS methods.

### Component: shared caffeinate subprocess lifecycle

#### Internal class: `src.wakepy.methods.macos._MacCaffeinate`

Role: abstract base class for macOS caffeinate-backed methods. It subclasses wakepy’s `Method` base and declares macOS-only platform support.

Required class/instance behavior:
- `supported_platforms = (PlatformType.MACOS,)`.
- `__init__(self, **kwargs: object) -> None` must preserve base `Method` initialization by delegating `**kwargs` to `Method.__init__` before setting macOS-specific state.
- Instances expose `self.logger`, using the module logger, for debug diagnostics.
- Instances initialize `self._process` to `None`; after successful entry it stores the spawned `Popen`-like process object.
- The base declares an abstract `command` attribute/property returning `str`; concrete subclasses satisfy it with class-level string attributes.

Lifecycle method signatures:
```python
def enter_mode(self) -> None: ...
def exit_mode(self) -> None: ...
```

`src.wakepy.methods.macos._MacCaffeinate.enter_mode` starts the configured subprocess and returns `None`:
- The launched command is `self.command.split()`.
- Standard input and output are both piped: the effective call is equivalent to `Popen(self.command.split(), stdin=PIPE, stdout=PIPE)` from the `wakepy.methods.macos` module namespace.
- The returned process object is assigned to `self._process`.
- Startup exceptions from the subprocess layer are not converted by this method; they propagate unchanged.

`src.wakepy.methods.macos._MacCaffeinate.exit_mode` stops the stored subprocess and returns `None`:
- If `self._process is None`, it is a no-op.
- Otherwise it calls `self._process.terminate()` and then `self._process.wait()` in that order.
- The contract does not require clearing `_process` after termination.

### Component: concrete macOS method classes

#### Class: `macos.CaffeinateKeepRunning`

**Import Path:** primary verified form is `from wakepy.methods import macos`, then access `macos.CaffeinateKeepRunning`. The class also lives in the `wakepy.methods.macos` module.

```python
class CaffeinateKeepRunning(_MacCaffeinate): ...
```

Required class attributes:
- `mode_name = ModeName.KEEP_RUNNING`
- `command = "caffeinate"`
- `name = "caffeinate"`
- inherited `supported_platforms = (PlatformType.MACOS,)`

Behavior: `enter_mode()` launches exactly the command list `['caffeinate']` with piped stdin/stdout and stores the process; `exit_mode()` follows the shared terminate/wait lifecycle.

#### Class: `macos.CaffeinateKeepPresenting`

**Import Path:** primary verified form is `from wakepy.methods import macos`, then access `macos.CaffeinateKeepPresenting`. The class also lives in the `wakepy.methods.macos` module.

```python
class CaffeinateKeepPresenting(_MacCaffeinate): ...
```

Required class attributes:
- `mode_name = ModeName.KEEP_PRESENTING`
- `command = "caffeinate -d"`
- `name = "caffeinate"`
- inherited `supported_platforms = (PlatformType.MACOS,)`

Behavior: `enter_mode()` launches exactly the command list `['caffeinate', '-d']` with piped stdin/stdout and stores the process; `exit_mode()` follows the shared terminate/wait lifecycle.

### Component: mode-selection identity

Both concrete macOS classes use the registry-visible method name `"caffeinate"`; they are distinguished by `mode_name`. Registry and prioritization code should therefore select `CaffeinateKeepRunning` for `keep.running` and `CaffeinateKeepPresenting` for `keep.presenting`, while treating both as macOS-only methods through `PlatformType.MACOS`.

## Unix desktop inhibition methods

Wakepy’s Unix desktop methods are `Method` subclasses that inhibit idle/suspend behavior through session D-Bus APIs. The concrete public classes cover GNOME SessionManager for both modes, freedesktop ScreenSaver for presentation mode, and freedesktop PowerManagement for running mode; all keep the D-Bus cookie returned on activation and release that cookie on exit.

### Component: freedesktop.org D-Bus inhibitors

**Import Path**: `from wakepy.methods.freedesktop import FreedesktopPowerManagementInhibit, FreedesktopScreenSaverInhibit, _get_current_desktop_environment, _get_kde_plasma_version`

Both concrete freedesktop classes are Unix-like/FOSS methods (`supported_platforms = (PlatformType.UNIX_LIKE_FOSS,)`) and inherit the same cookie lifecycle from `FreedesktopInhibitorWithCookieMethod`.

#### Class: `src.wakepy.methods.freedesktop.FreedesktopPowerManagementInhibit`

```python
class FreedesktopPowerManagementInhibit(FreedesktopInhibitorWithCookieMethod):
    name = "org.freedesktop.PowerManagement"
    mode_name = ModeName.KEEP_RUNNING
    service_dbus_address = DBusAddress(
        bus=BusType.SESSION,
        service="org.freedesktop.PowerManagement",
        path="/org/freedesktop/PowerManagement/Inhibit",
        interface="org.freedesktop.PowerManagement.Inhibit",
    )
    _min_kde_plasma_version = (5, 12, 90)

    def __init__(self, **kwargs: object) -> None: ...
    def caniuse(self) -> bool | None | str: ...
```

`src.wakepy.methods.freedesktop.FreedesktopPowerManagementInhibit.caniuse` gates this older API by desktop environment:
- It reads only `_get_current_desktop_environment()`.
- If the desktop is KDE, it calls `_get_kde_plasma_version()`. `None` raises `RuntimeError("Running on KDE but could not detect KDE Plasma version.")`; versions below `(5, 12, 90)` raise `RuntimeError("org.freedesktop.PowerManagement only supports KDE >= 5.12.90")`; supported KDE versions return `True`.
- If the desktop is XFCE, it raises `RuntimeError("org.freedesktop.PowerManagement does not support XFCE as it has a bug which prevents automatic screenlock / screensaver. See: https://gitlab.xfce.org/xfce/xfce4-power-manager/-/issues/65")`.
- Any other desktop, including an unset desktop environment, returns `True`; KDE version output is irrelevant unless the detected desktop is KDE.

#### Class: `FreedesktopScreenSaverInhibit`

```python
class FreedesktopScreenSaverInhibit(FreedesktopInhibitorWithCookieMethod):
    name = "org.freedesktop.ScreenSaver"
    mode_name = ModeName.KEEP_PRESENTING
    service_dbus_address = DBusAddress(
        bus=BusType.SESSION,
        service="org.freedesktop.ScreenSaver",
        path="/org/freedesktop/ScreenSaver",
        interface="org.freedesktop.ScreenSaver",
    )

    def __init__(self, **kwargs: object) -> None: ...
```

#### Shared freedesktop cookie lifecycle

Each instance starts with `inhibit_cookie is None`. Activation sends a `DBusMethodCall` whose method is equivalent to:

```python
DBusMethod(
    name="Inhibit",
    signature="ss",
    params=("application_name", "reason_for_inhibit"),
    output_signature="u",
    output_params=("cookie",),
).of(service_dbus_address)
```

and whose keyword arguments are `{"application_name": "wakepy", "reason_for_inhibit": "wakelock active"}`. On success, `enter_mode()` returns `None` and stores the first item of the adapter return value (`retval[0]`) in `inhibit_cookie`; if the adapter returns `None`, it raises `RuntimeError(f"Could not get inhibit cookie from {self.name}")`.

Deactivation is a no-op returning `None` when `inhibit_cookie is None`. Otherwise, `exit_mode()` sends:

```python
DBusMethod(name="UnInhibit", signature="u", params=("cookie",)).of(service_dbus_address)
```

with `{"cookie": inhibit_cookie}`, returns `None`, and clears `inhibit_cookie` to `None`.

The supporting base `src.wakepy.methods.freedesktop.FreedesktopInhibitorWithCookieMethod` owns this common behavior; the required inherited member names are `src.wakepy.methods.freedesktop.FreedesktopInhibitorWithCookieMethod.enter_mode`, `src.wakepy.methods.freedesktop.FreedesktopInhibitorWithCookieMethod.exit_mode`, `src.wakepy.methods.freedesktop.FreedesktopInhibitorWithCookieMethod.method_inhibit`, and `src.wakepy.methods.freedesktop.FreedesktopInhibitorWithCookieMethod.method_uninhibit`.

#### Desktop helper functions

```python
def _get_current_desktop_environment() -> str | None: ...
def _get_kde_plasma_version() -> tuple[int, ...] | None: ...
```

`src.wakepy.methods.freedesktop._get_current_desktop_environment` reads only the `XDG_SESSION_DESKTOP` environment variable. If it is unset, return `None`; otherwise uppercase the value, returning exactly `"KDE"` for KDE, `"XFCE"` for xfce/XFCE, and the uppercased value for any other desktop.

`src.wakepy.methods.freedesktop._get_kde_plasma_version` runs `subprocess.getoutput("plasmashell --version")`, scans all output lines, accepts surrounding text on the same line, and uses the first occurrence matching `plasmashell ` followed by digits and dots. Split the captured version on `.` and convert each part to `int`; return `None` if no such occurrence is found.

### Component: GNOME SessionManager inhibitors

**Import Path**: `from wakepy.methods.gnome import GnomeFlag, GnomeSessionManagerNoSuspend, GnomeSessionManagerNoIdle`

#### Enum: `GnomeFlag`

```python
class GnomeFlag(enum.IntFlag):
    INHIBIT_LOG_OUT = 1
    INHIBIT_SWITCH_USER = 2
    INHIBIT_SUSPEND = 4
    INHIBIT_IDLE = 8
    INHIBIT_AUTO_MOUNT_MEDIA = 16
```

The concrete GNOME classes use `GnomeFlag.INHIBIT_SUSPEND` for keep-running and `GnomeFlag.INHIBIT_IDLE` for keep-presenting.

#### Classes: `GnomeSessionManagerNoSuspend` and `GnomeSessionManagerNoIdle`

```python
class GnomeSessionManagerNoSuspend(_GnomeSessionManager):
    name = "org.gnome.SessionManager"
    mode_name = ModeName.KEEP_RUNNING
    flags = GnomeFlag.INHIBIT_SUSPEND

    def __init__(self, **kwargs: object) -> None: ...

class GnomeSessionManagerNoIdle(_GnomeSessionManager):
    name = "org.gnome.SessionManager"
    mode_name = ModeName.KEEP_PRESENTING
    flags = GnomeFlag.INHIBIT_IDLE

    def __init__(self, **kwargs: object) -> None: ...
```

Both inherit `supported_platforms = (PlatformType.UNIX_LIKE_FOSS,)`, start with `inhibit_cookie is None`, and use this shared address:

```python
DBusAddress(
    bus=BusType.SESSION,
    service="org.gnome.SessionManager",
    path="/org/gnome/SessionManager",
    interface="org.gnome.SessionManager",
)
```

Activation sends a method equivalent to:

```python
DBusMethod(
    name="Inhibit",
    signature="susu",
    params=("app_id", "toplevel_xid", "reason", "flags"),
    output_signature="u",
    output_params=("inhibit_cookie",),
).of(session_manager_address)
```

with keyword arguments `{"app_id": "wakepy", "toplevel_xid": 42, "reason": "wakelock active", "flags": int(self.flags)}`. `enter_mode()` returns `None` and stores `retval[0]` as `inhibit_cookie`; if the adapter returns `None`, it raises `RuntimeError("Could not get inhibit cookie from org.gnome.SessionManager")`.

Deactivation returns `None`. If no cookie is stored, it does nothing. Otherwise it sends `DBusMethod(name="Uninhibit", signature="u", params=("inhibit_cookie",)).of(session_manager_address)` with `{"inhibit_cookie": inhibit_cookie}` and then clears `inhibit_cookie`.

The internal base `src.wakepy.methods.gnome._GnomeSessionManager` is the behavioral owner of the GNOME cookie flow. The required inherited member names are `src.wakepy.methods.gnome._GnomeSessionManager.enter_mode` and `src.wakepy.methods.gnome._GnomeSessionManager.exit_mode`.

### Component: registry and cross-module contracts

Importing `wakepy.methods.freedesktop` and `wakepy.methods.gnome` must define the concrete `Method` subclasses so wakepy’s registry can select them for their `ModeName` values. D-Bus calls use the `DBusAddress`, `DBusMethod`, and `DBusMethodCall` value semantics documented in the D-Bus abstraction layer; the exact names, signatures, parameter names, output parameter names, bus, service, path, and interface values above are observable compatibility contracts.

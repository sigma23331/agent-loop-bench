Implement the Python repository from scratch in `/workspace/aws-embedded-metrics-python` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`aws-embedded-metrics-python` is a Python library for emitting Amazon CloudWatch metrics as Embedded Metric Format (EMF) records inside structured logs. It is designed for application code that wants to publish custom metrics and retain the original event context in the same log entry, so operational dashboards and alarms can use aggregated metrics while investigations can still query the underlying properties in CloudWatch Logs.

The primary interface is a Python API centered on `MetricsLogger` and the `metric_scope` decorator. Applications add metric values, dimensions, namespaces, timestamps, and searchable properties to a logging context, then the library serializes that context into EMF JSON and flushes it automatically or explicitly. The package is environment-aware: it detects Lambda and EC2-style runtimes, enriches records with runtime metadata, and chooses the delivery path that fits the deployment model—stdout for Lambda and local-style execution, or the CloudWatch Agent socket endpoint for agent-based environments.

Major workflows in the library include:
- **Instrumenting application code** with `metric_scope` or direct `MetricsLogger` usage for synchronous and asynchronous functions.
- **Building EMF metric contexts** that combine metrics, dimension sets, default dimensions, namespaces, timestamps, and high-cardinality log properties.
- **Validating and batching output** to stay within CloudWatch and EMF limits before records are serialized.
- **Configuring runtime behavior** through `AWS_EMF_*` environment variables or the shared in-process configuration object for service identity, namespace, agent endpoints, environment overrides, and metric extraction settings.
- **Delivering records to CloudWatch-compatible sinks** through stdout or TCP/UDP communication with the CloudWatch Agent.

## Scoped metrics logging API

This ability provides the developer-facing scoped workflow for metrics logging: use `aws_embedded_metrics.metric_scope.metric_scope` as a decorator to receive an invocation-scoped logger that is flushed automatically, or call `aws_embedded_metrics.logger.metrics_logger_factory.create_metrics_logger` to obtain the same logger object for manual use.

### Component: Decorator-based scoped logging

#### Function: `aws_embedded_metrics.metric_scope.metric_scope`

**Import Path**: primary tested/public form: `from aws_embedded_metrics.metric_scope import metric_scope`; top-level package export: `from aws_embedded_metrics import metric_scope`

**Signature:**
```python
def metric_scope(fn: Callable[..., Any]) -> Callable[..., Any]: ...
```

**Parameters:**
- `fn`: the synchronous function or `async def` coroutine function to wrap. The decorator is used directly as `@metric_scope`, not as a decorator factory with parentheses.

**Returns:**
- A callable wrapper for `fn`. The wrapper preserves the wrapped function’s normal return value for both synchronous and asynchronous functions.
- The wrapper preserves normal function metadata such as the wrapped function name/doc attributes.

**Invocation lifecycle and behavior:**
1. A fresh `MetricsLogger` is created every time the wrapped function is invoked. The logger is not created at decoration time and is not shared between invocations.
2. The logger is created even when the wrapped function does not declare a metrics parameter.
3. If the wrapped function declares a parameter named exactly `metrics`, the wrapper passes the fresh logger as `kwargs["metrics"]` before invoking the function. Injection is name-based; it is not positional injection and does not use other parameter names.
4. The wrapped function is then called with the original positional arguments and the updated keyword arguments.
5. The logger is always flushed before the wrapper finishes: asynchronous wrappers await `logger.flush()`, and synchronous wrappers block until the async flush completes.

**Returns and exceptions:**
- If the wrapped function returns normally, that value is returned after flush completes.
- If the wrapped function raises, the wrapper still attempts to flush the logger, then propagates the exception when flush completes successfully. If flushing itself fails, normal Python `finally` semantics apply.

**Injected logger contract relevant here:**
- The object injected as `metrics` is a `MetricsLogger` instance. The class is also publicly exported from the top-level package as `MetricsLogger` for type checks and user code.
- The injected logger has a `.context` attribute. At logger creation time, `.context.meta["Timestamp"]` is initialized to the current Unix time in milliseconds; because the logger is created per invocation, this timestamp reflects call time rather than decoration/import time.
- The logger has an async `flush()` method used by the decorator for automatic cleanup. The broader metric-composition API on this object is documented in the metric/context sections.

### Component: Direct logger creation

#### Function: `aws_embedded_metrics.logger.metrics_logger_factory.create_metrics_logger`

**Import Path**: `from aws_embedded_metrics.logger.metrics_logger_factory import create_metrics_logger`

**Signature:**
```python
def create_metrics_logger() -> MetricsLogger: ...
```

**Returns:**
- A new `MetricsLogger` instance on every call.

**Behavior contract:**
- No parameters are accepted.
- Each returned logger owns a fresh event context; mutable metric, property, dimension, and metadata state is not shared with previously created loggers.
- The returned logger has:
  - `.context`, a fresh metrics context object;
  - `.context.meta["Timestamp"]`, initialized at factory-call time as current epoch milliseconds;
  - `async def flush(self) -> None`, which emits the current context and prepares the logger for later use according to the normal flush behavior documented in related sections.

### Component: Scoped logger lifecycle boundaries

`metric_scope` is implemented in terms of `aws_embedded_metrics.logger.metrics_logger_factory.create_metrics_logger`, so decorator-injected loggers and directly created loggers have the same minimal shape and fresh-state guarantee. Automatic flushing belongs to the decorator workflow; when a logger is obtained directly from `create_metrics_logger()`, caller code is responsible for awaiting `logger.flush()` when it wants to emit the current context. Details such as adding metrics, dimensions, namespaces, environment enrichment, serialization, and delivery sinks are cross-feature behavior of `MetricsLogger.flush()` and the logger/context APIs rather than additional requirements of the scoped decorator itself.

## Metric and context composition

This ability is the in-memory composition layer for Embedded Metric Format payloads. `aws_embedded_metrics.logger.metrics_context.MetricsContext` stores the event state, and `aws_embedded_metrics.logger.metrics_logger.MetricsLogger` exposes the chainable application API that mutates that state and flushes it to an environment sink.

### Component: Core context container

**Import Path**: canonical `from aws_embedded_metrics.logger.metrics_context import MetricsContext`; package re-export `from aws_embedded_metrics import MetricsContext` is also supported.

#### Class: `aws_embedded_metrics.logger.metrics_context.MetricsContext`

```python
class MetricsContext:
    def __init__(
        self,
        namespace: str = None,
        properties: Dict[str, Any] = None,
        dimensions: List[Dict[str, str]] = None,
        default_dimensions: Dict[str, str] = None,
    ) -> None: ...
```

A `MetricsContext` is a mutable event model with these observable attributes: `namespace`, `properties`, `dimensions`, `default_dimensions`, `metrics`, `meta`, `should_use_default_dimensions`, and `metric_name_and_resolution_map`. Namespace precedence is explicit constructor `namespace`, then `get_config().namespace`, then `aws_embedded_metrics.constants.DEFAULT_NAMESPACE` (`"aws-embedded-metrics"`). Default state uses empty dict/list containers for properties, dimensions, default dimensions, and metrics; `should_use_default_dimensions` starts as `True`; `meta` contains `"Timestamp"` set to `aws_embedded_metrics.utils.now()`; and `metric_name_and_resolution_map` starts empty.

Important methods:

```python
@staticmethod
def empty() -> "MetricsContext": ...
```
`aws_embedded_metrics.logger.metrics_context.MetricsContext.empty` returns a fresh default `MetricsContext`.

```python
def put_metric(
    self,
    key: str,
    value: float,
    unit: str = None,
    storage_resolution: StorageResolution = StorageResolution.STANDARD,
) -> None: ...
```
`aws_embedded_metrics.logger.metrics_context.MetricsContext.put_metric` validates and records one metric sample. `metrics[key]` must expose `values: list`, `unit`, and `storage_resolution`; repeated calls with the same key append to `values`. A missing or `None` unit is stored as `"None"`; missing storage resolution is `StorageResolution.STANDARD`. Accepted resolutions are `StorageResolution.STANDARD` and `StorageResolution.HIGH`. Raises `InvalidMetricError` with validation messages including `"Metric name must include at least one non-whitespace character"`, `"Metric name cannot be longer than 250 characters"`, `"Metric value must be finite"`, `"Metric unit is not valid: {unit}"`, `"Metric storage resolution is not valid: {storage_resolution}"`, and `"Resolution for metrics {name} is already set. A single log event cannot have a metric with two different resolutions."`.

```python
def set_property(self, key: str, value: Any) -> None: ...
```
`aws_embedded_metrics.logger.metrics_context.MetricsContext.set_property` assigns `properties[key] = value` without additional validation.

```python
def put_dimensions(self, dimension_set: Dict[str, str]) -> None: ...
def set_dimensions(self, dimension_sets: List[Dict[str, str]], use_default: bool = False) -> None: ...
def set_default_dimensions(self, default_dimensions: Dict) -> None: ...
def reset_dimensions(self, use_default: bool) -> None: ...
def get_dimensions(self) -> List[Dict]: ...
```
`aws_embedded_metrics.logger.metrics_context.MetricsContext.put_dimensions` ignores `None`, validates one dimension set, removes any existing set with the same key set, then appends the new set so latest values win for a repeated shape. `aws_embedded_metrics.logger.metrics_context.MetricsContext.set_dimensions` replaces all custom dimension sets with the provided list and sets `should_use_default_dimensions` to `use_default` (default `False`). `aws_embedded_metrics.logger.metrics_context.MetricsContext.set_default_dimensions` stores the supplied value as-is; `None` means no defaults when dimensions are read. `aws_embedded_metrics.logger.metrics_context.MetricsContext.reset_dimensions` clears custom dimensions and sets the default-dimension flag. `aws_embedded_metrics.logger.metrics_context.MetricsContext.get_dimensions` returns custom dimensions when defaults are disabled or absent, `[default_dimensions]` when only defaults exist, and otherwise merged dictionaries where custom values override default values. Dimension validation raises `DimensionSetExceededError` with `"Maximum number of dimensions per dimension set allowed are 30"` or `InvalidDimensionError` messages such as `"Dimension name must include at least one non-whitespace character"`, `"Dimension value must include at least one non-whitespace character"`, length errors, ASCII errors, and `"Dimension name cannot start with ':'"`.

```python
def set_timestamp(self, timestamp: datetime) -> None: ...
```
`aws_embedded_metrics.logger.metrics_context.MetricsContext.set_timestamp` validates the datetime and stores `utils.convert_to_milliseconds(timestamp)` in `meta["Timestamp"]`. It raises `InvalidTimestampError` with `"Timestamp must be a valid datetime object"`, or messages stating the timestamp must not be older than `14 days` or newer than `2 hours`.

```python
def create_copy_with_context(self, preserve_dimensions: bool = False) -> "MetricsContext": ...
```
`aws_embedded_metrics.logger.metrics_context.MetricsContext.create_copy_with_context` returns a new context instance for reuse after flush. It preserves namespace, copies `properties` and `default_dimensions` into new dict objects, resets metrics and metric-resolution tracking, and reinitializes `meta` with a fresh timestamp rather than copying the old metadata. Custom dimensions are omitted unless `preserve_dimensions=True`; when preserved, the existing dimensions list/content is reused rather than deep-copied. The copied context’s `should_use_default_dimensions` is initialized as a new context (`True`).

### Component: Fluent logger facade

**Import Path**: canonical `from aws_embedded_metrics.logger.metrics_logger import MetricsLogger`; package re-export `from aws_embedded_metrics import MetricsLogger` is also supported.

#### Class: `aws_embedded_metrics.logger.metrics_logger.MetricsLogger`

```python
class MetricsLogger:
    def __init__(
        self,
        resolve_environment: Callable[..., Awaitable[Any]],
        context: MetricsContext = None,
    ) -> None: ...
```

`MetricsLogger` wraps a `MetricsContext`. If `context` is omitted, it uses `MetricsContext.empty()`. It stores the resolver on `resolve_environment`, the active context on `context`, and initializes the public flag `flush_preserve_dimensions: bool = False`. The resolver must await to an environment object with `get_log_group_name()`, `get_name()`, `get_type()`, `configure_context(context)`, and `get_sink().accept(context)`.

Chainable composition methods all return `self`:

```python
def set_property(self, key: str, value: Any) -> "MetricsLogger": ...
def put_dimensions(self, dimensions: Dict[str, str]) -> "MetricsLogger": ...
def set_dimensions(self, *dimensions: Dict[str, str], use_default: bool = False) -> "MetricsLogger": ...
def reset_dimensions(self, use_default: bool) -> "MetricsLogger": ...
def set_namespace(self, namespace: str) -> "MetricsLogger": ...
def put_metric(self, key: str, value: float, unit: str = "None", storage_resolution: StorageResolution = StorageResolution.STANDARD) -> "MetricsLogger": ...
def set_timestamp(self, timestamp: datetime) -> "MetricsLogger": ...
```

`aws_embedded_metrics.logger.metrics_logger.MetricsLogger.set_property`, `aws_embedded_metrics.logger.metrics_logger.MetricsLogger.put_dimensions`, `aws_embedded_metrics.logger.metrics_logger.MetricsLogger.set_dimensions`, `aws_embedded_metrics.logger.metrics_logger.MetricsLogger.reset_dimensions`, `aws_embedded_metrics.logger.metrics_logger.MetricsLogger.put_metric`, and `aws_embedded_metrics.logger.metrics_logger.MetricsLogger.set_timestamp` delegate to the corresponding context methods. `set_dimensions` is variadic: each positional argument is one dimension-set dict. `aws_embedded_metrics.logger.metrics_logger.MetricsLogger.set_namespace` validates the namespace before assigning `context.namespace`; invalid namespaces raise `InvalidNamespaceError` with messages `"Namespace must include at least one non-whitespace character"`, `"Namespace cannot be longer than 256 characters"`, or `"Namespace contains invalid characters: {namespace}"`.

```python
def add_stack_trace(self, key: str, details: Any = None, exc_info: Tuple = None) -> "MetricsLogger": ...
```
`aws_embedded_metrics.logger.metrics_logger.MetricsLogger.add_stack_trace` stores a property dictionary at `key`. If `exc_info` is falsy it uses the current `sys.exc_info()`. The stored dictionary includes `error_type`, `error_str`, and `traceback`; `details` is included only when truthy. Built-in exception classes use just the class name (for example `"ValueError"`); other exception classes use `"module.ClassName"` (for example `"configparser.Error"`). With no active exception, the three error fields are `None`.

```python
def new(self) -> "MetricsLogger": ...
```
`new()` returns a separate `MetricsLogger` using the same environment resolver and a copied context template from the current context. Metrics are not carried into the new logger, and custom dimensions are not preserved because the copy uses the default `preserve_dimensions=False`.

```python
async def flush(self) -> None: ...
```
`aws_embedded_metrics.logger.metrics_logger.MetricsLogger.flush` awaits environment resolution, applies default dimensions before sink acceptance, lets the environment enrich the context, passes the current context to the sink, and then replaces `self.context` with `self.context.create_copy_with_context(self.flush_preserve_dimensions)`. Default dimensions are exactly `LogGroup: env.get_log_group_name()`, `ServiceName: get_config().service_name or env.get_name()`, and `ServiceType: get_config().service_type or env.get_type()`. Namespace and properties survive the replacement; metrics do not; custom dimensions survive only when `flush_preserve_dimensions` is `True`.

### Component: Timestamp helper

**Import Path**: tested access form `from aws_embedded_metrics import utils` then `utils.now`; direct import `from aws_embedded_metrics.utils import now` is also supported.

#### Function: `aws_embedded_metrics.utils.now`

```python
def now() -> int: ...
```

Returns the current Unix time in milliseconds as `int(round(time.time() * 1000))`. `MetricsContext` uses this helper for the initial `meta["Timestamp"]` and for timestamp-range validation comparisons.

## Dimension lifecycle control

This ability defines how dimension sets are added, replaced, reset, combined with environment-provided defaults, and carried across `flush()` calls. Public callers normally use `MetricsLogger`; `MetricsContext` owns the state model and effective merge rules used when an EMF event is emitted.

### Component: Public dimension controls on `MetricsLogger`

**Import Path**: `from aws_embedded_metrics.logger.metrics_logger import MetricsLogger`
**Additional public export**: `from aws_embedded_metrics import MetricsLogger`

`MetricsLogger` methods are chainable: each dimension mutator returns the same logger instance.

#### `MetricsLogger.put_dimensions`

```python
def put_dimensions(self, dimensions: Dict[str, str]) -> "MetricsLogger": ...
```

Adds one custom dimension set without clearing unrelated sets.

**Raises:** `aws_embedded_metrics.exceptions.InvalidDimensionError` for invalid dimension names/values; `aws_embedded_metrics.exceptions.DimensionSetExceededError` if a set exceeds the supported size.

**Behavior:**
- `None` is ignored by the underlying context and does not raise.
- Multiple distinct key sets are kept in insertion order.
- Duplicate detection is based on the set of keys, not values. If an existing dimension set has exactly the same keys as the new one, the old set is removed and the new set is appended at the end, so the newest values and newest ordering position win for that key shape.

#### `MetricsLogger.set_dimensions`

```python
def set_dimensions(self, *dimensions: Dict[str, str], use_default: bool = False) -> "MetricsLogger": ...
```

Replaces all custom dimension sets with the supplied positional dictionaries and updates whether default dimensions participate in the effective view.

**Parameters:**
- `*dimensions`: zero or more dimension-set dictionaries. Passing no dictionaries clears custom dimensions.
- `use_default`: keyword-only flag, default `False`. When `False`, effective dimensions are only the supplied custom sets. When `True`, default dimensions are merged into each custom set when dimensions are read or serialized.

**Raises:** `InvalidDimensionError` or `DimensionSetExceededError` from validation of each supplied set.

#### `MetricsLogger.reset_dimensions`

```python
def reset_dimensions(self, use_default: bool) -> "MetricsLogger": ...
```

Clears all custom dimension sets and sets the default-dimension participation flag. `reset_dimensions(True)` enables defaults for later effective dimension resolution; `reset_dimensions(False)` disables defaults for the current context. Default dimension values may still be empty until environment configuration occurs during `flush()`.

#### `MetricsLogger.flush_preserve_dimensions`

```python
flush_preserve_dimensions: bool = False
```

Controls whether custom dimensions remain on the logger after `await logger.flush()`.

**Behavior:**
- Default is `False`: after a flush, metrics are cleared and custom dimensions are dropped, but namespace, properties, and default dimensions are preserved for the next context. The replacement context has default-dimension usage enabled, so a later flush with no new custom dimensions emits the default dimension set once environment defaults are populated.
- When set to `True`, custom dimensions are retained across flushes as well as namespace, properties, and default dimensions.
- During each flush, environment/configuration values populate default dimensions named exactly `LogGroup`, `ServiceName`, and `ServiceType` before the context is accepted by the sink.

### Component: Dimension state and effective merge rules in `MetricsContext`

**Import Path**: `from aws_embedded_metrics.logger.metrics_context import MetricsContext`
**Additional public export**: `from aws_embedded_metrics import MetricsContext`

```python
class MetricsContext:
    def __init__(
        self,
        namespace: str = None,
        properties: Dict[str, Any] = None,
        dimensions: List[Dict[str, str]] = None,
        default_dimensions: Dict[str, str] = None,
    ): ...
```

A fresh context starts with `dimensions == []`, `default_dimensions == {}`, and `should_use_default_dimensions == True`. It also starts with an empty metric map and a current timestamp, but dimension lifecycle behavior depends on the three fields above.

#### State mutation methods

```python
@staticmethod
def empty() -> "MetricsContext": ...

def put_dimensions(self, dimension_set: Dict[str, str]) -> None: ...
def set_dimensions(self, dimension_sets: List[Dict[str, str]], use_default: bool = False) -> None: ...
def set_default_dimensions(self, default_dimensions: Dict) -> None: ...
def reset_dimensions(self, use_default: bool) -> None: ...
```

- `empty()` returns a new default `MetricsContext`.
- `put_dimensions(...)` validates one set, ignores `None`, removes any existing set with the same key set, then appends the new set.
- `set_dimensions(...)` accepts an empty list, validates every provided set, replaces the custom-dimension list exactly, and sets `should_use_default_dimensions` to `use_default`.
- `set_default_dimensions(...)` stores default dimensions for later effective resolution; it does not eagerly mutate stored custom sets. `None` or `{}` is treated as no configured defaults by `get_dimensions()`.
- `reset_dimensions(...)` replaces custom dimensions with an empty list and sets the default-dimension flag to the provided boolean.

#### Effective dimension resolution

```python
def get_dimensions(self) -> List[Dict]: ...
```

Returns the dimension sets used by serialization and sinks:
- If `should_use_default_dimensions` is `False`, returns only stored custom dimensions.
- If defaults are `None` or empty, returns only stored custom dimensions.
- If defaults are enabled and there are no custom dimensions, returns a one-element list containing the default-dimension dictionary.
- If defaults are enabled and custom dimensions exist, returns one merged dictionary per custom set, in custom-set order. Merge precedence is default values first, then custom values; a custom key overrides the same default key.

#### Post-flush context copy

```python
def create_copy_with_context(self, preserve_dimensions: bool = False) -> "MetricsContext": ...
```

Creates the next context template after a flush. Namespace, properties, and default dimensions are preserved; metrics are not. Custom dimensions are retained only when `preserve_dimensions=True`. The copied context is a fresh `MetricsContext`, so default-dimension usage is enabled on the new context even if the previous context had disabled it.

### Component: Emission-time merged dimension limit

Dimension validation also applies after default dimensions are merged with custom dimensions. If an effective dimension set contains more than `MAX_DIMENSION_SET_SIZE` (`30`) keys at emission time, serialization raises `aws_embedded_metrics.exceptions.DimensionSetExceededError` with the exact message:

```text
Maximum number of dimensions per dimension set allowed are 30. Account for default dimensions if not using set_dimensions.
```

This means a custom set with 30 keys can still fail when default dimensions are enabled and add additional keys; callers that need to suppress defaults for a specific emission should use `set_dimensions(..., use_default=False)` or `reset_dimensions(False)` for that context.

## Validation and CloudWatch constraints

This ability defines the validation and error-contract layer for CloudWatch-compatible EMF payloads. The public logger/context mutators reject invalid metrics, dimensions, namespaces, and timestamps with dedicated exception classes, and timestamp conversion is exposed as a utility used by the context layer.

### Component: Public validation exception types

Each validation exception is importable from `aws_embedded_metrics.exceptions`, subclasses `Exception`, accepts exactly one `message: str`, and passes that message through as the exception text.

#### Class: `aws_embedded_metrics.exceptions.DimensionSetExceededError`
**Import Path**: `from aws_embedded_metrics.exceptions import DimensionSetExceededError`
```python
class DimensionSetExceededError(Exception):
    def __init__(self, message: str) -> None: ...
```
Raised when a dimension set has more than 30 keys. Raw custom dimension validation uses the exact message `"Maximum number of dimensions per dimension set allowed are 30"`. Serialization may raise the same type after default dimensions are merged, with the message `"Maximum number of dimensions per dimension set allowed are 30. Account for default dimensions if not using set_dimensions."`.

#### Class: `aws_embedded_metrics.exceptions.InvalidDimensionError`
**Import Path**: `from aws_embedded_metrics.exceptions import InvalidDimensionError`
```python
class InvalidDimensionError(Exception):
    def __init__(self, message: str) -> None: ...
```
Raised for invalid dimension names or values.

#### Class: `aws_embedded_metrics.exceptions.InvalidMetricError`
**Import Path**: `from aws_embedded_metrics.exceptions import InvalidMetricError`
```python
class InvalidMetricError(Exception):
    def __init__(self, message: str) -> None: ...
```
Raised for invalid metric names, metric values, units, storage resolutions, or for changing the storage resolution of a metric name within one log event.

#### Class: `aws_embedded_metrics.exceptions.InvalidNamespaceError`
**Import Path**: `from aws_embedded_metrics.exceptions import InvalidNamespaceError`
```python
class InvalidNamespaceError(Exception):
    def __init__(self, message: str) -> None: ...
```
Raised when a namespace cannot be used in CloudWatch EMF metadata.

#### Class: `aws_embedded_metrics.exceptions.InvalidTimestampError`
**Import Path**: `from aws_embedded_metrics.exceptions import InvalidTimestampError`
```python
class InvalidTimestampError(Exception):
    def __init__(self, message: str) -> None: ...
```
Raised when a timestamp is missing or outside the CloudWatch-supported time window.

### Component: Validation contracts surfaced by logger and context mutators

Internal validation helpers may be organized freely, but the following behavior must be observable through `MetricsContext` and `MetricsLogger` APIs. Invalid values are rejected before the invalid metric, dimension set, namespace, or timestamp value is stored; `set_dimensions(...)` validates supplied sets before replacing the dimensions list.

#### Dimensions
Applied by `MetricsContext.put_dimensions(dimension_set)` and `MetricsContext.set_dimensions(dimension_sets, use_default=False)`.

- A dimension set may contain at most 30 keys; otherwise raise `DimensionSetExceededError` with `"Maximum number of dimensions per dimension set allowed are 30"`.
- A dimension name must be present and contain at least one non-whitespace character; otherwise raise `InvalidDimensionError` with `"Dimension name must include at least one non-whitespace character"`.
- A dimension value must be present and contain at least one non-whitespace character; otherwise raise `InvalidDimensionError` with `"Dimension value must include at least one non-whitespace character"`.
- A dimension name longer than 250 characters raises `InvalidDimensionError` with `"Dimension name cannot be longer than 250 characters"`.
- A dimension value longer than 1024 characters raises `InvalidDimensionError` with `"Dimension value cannot be longer than 1024 characters"`.
- Non-ASCII dimension names raise `InvalidDimensionError` with `"Dimension name contains invalid characters: {name}"`.
- Non-ASCII dimension values raise `InvalidDimensionError` with `"Dimension value contains invalid characters: {value}"`.
- Names beginning with `":"` raise `InvalidDimensionError` with `"Dimension name cannot start with ':'"`.

#### Metrics
Applied by `MetricsContext.put_metric(key, value, unit=None, storage_resolution=StorageResolution.STANDARD)` and `MetricsLogger.put_metric(key, value, unit="None", storage_resolution=StorageResolution.STANDARD)`.

- Metric names must be present and contain at least one non-whitespace character; otherwise raise `InvalidMetricError` with `"Metric name must include at least one non-whitespace character"`.
- Metric names longer than 250 characters are rejected with `"Metric name cannot be longer than 250 characters"`. This 250-character limit is the compatibility rule even though another metric-name constant may exist elsewhere.
- Metric values must be finite numbers; `inf`, `-inf`, and `nan` raise `InvalidMetricError` with `"Metric value must be finite"`.
- `unit` may be `None` or a valid `Unit` value, including string values such as `"Seconds"`, `"Count"`, and `"None"`; invalid values raise `InvalidMetricError` with `"Metric unit is not valid: {unit}"`.
- `storage_resolution` must be compatible with the `StorageResolution` enum values for standard (`60`) or high (`1`) resolution. `0`, `2`, and `None` are invalid and raise `InvalidMetricError` with `"Metric storage resolution is not valid: {storage_resolution}"`.
- Within one context/log event, reusing the same metric name with a different storage resolution raises `InvalidMetricError` with `"Resolution for metrics {name} is already set. A single log event cannot have a metric with two different resolutions."`.

#### Namespaces
Applied by `MetricsLogger.set_namespace(namespace)`.

- The namespace must be present and contain at least one non-whitespace character; otherwise raise `InvalidNamespaceError` with `"Namespace must include at least one non-whitespace character"`.
- Namespaces longer than 256 characters raise `InvalidNamespaceError` with `"Namespace cannot be longer than 256 characters"`.
- Valid namespaces must match the regex `^[a-zA-Z0-9._#:/-]+$` exactly. Values containing spaces, non-ASCII characters, or other disallowed characters raise `InvalidNamespaceError` with `"Namespace contains invalid characters: {namespace}"`.

#### Timestamps
Applied by `MetricsContext.set_timestamp(timestamp)` and `MetricsLogger.set_timestamp(timestamp)`.

- A missing or otherwise falsy timestamp raises `InvalidTimestampError` with `"Timestamp must be a valid datetime object"`.
- The timestamp is compared in epoch milliseconds against the current time.
- It must not be older than 14 days; otherwise raise `InvalidTimestampError` with `"Timestamp {timestamp} must not be older than 14 days"`, where `{timestamp}` is `str(timestamp)`.
- It must not be newer than 2 hours; otherwise raise `InvalidTimestampError` with `"Timestamp {timestamp} must not be newer than 2 hours"`, where `{timestamp}` is `str(timestamp)`.
- On success, the context stores `context.meta[aws_embedded_metrics.constants.TIMESTAMP] = aws_embedded_metrics.utils.convert_to_milliseconds(timestamp)`.

### Component: Timestamp conversion utility

#### Function: `aws_embedded_metrics.utils.convert_to_milliseconds`
**Import Path**: primary tested form is `from aws_embedded_metrics import utils`, then call `utils.convert_to_milliseconds(...)`. The direct module form `from aws_embedded_metrics.utils import convert_to_milliseconds` is also supported.

```python
def convert_to_milliseconds(dt: datetime) -> int: ...
```

**Parameters:**
- `dt` (`datetime.datetime`): datetime value to convert.

**Returns:**
- `int`: Unix epoch milliseconds, rounded with normal Python `round` behavior after multiplying seconds by 1000.

**Behavior:**
- If `dt == datetime.min`, return `0`.
- All other datetimes use `dt.timestamp()` and return `int(round(dt.timestamp() * 1000))`; no other extreme datetime values are specially normalized by `convert_to_milliseconds`.

### Component: Cross-feature dimension limit

Pre-commit validation checks the raw custom dimension sets supplied to context mutators. A later serialization step also checks the effective dimension sets returned after default dimensions are merged with custom dimensions, and can raise `DimensionSetExceededError` if that merged set exceeds 30 keys.

## EMF event serialization and batching

This ability turns a populated metrics context into one or more JSON log records in Embedded Metric Format (EMF), including root event fields, optional `_aws` metric-extraction metadata, CloudWatch metric declarations, and batches that respect per-event metric and datapoint limits.

### Component: Public serializer interface

**Import Path**: `from aws_embedded_metrics.serializers.log_serializer import LogSerializer`

#### Class: `aws_embedded_metrics.serializers.log_serializer.LogSerializer`

**Signature:**
```python
class LogSerializer(Serializer):
    def __init__(self) -> None: ...
    @staticmethod
    def serialize(context: MetricsContext) -> List[str]: ...
```

`LogSerializer` must be instantiable with no arguments. `aws_embedded_metrics.serializers.log_serializer.LogSerializer.serialize` is a static method, but it must also work when accessed through an instance, e.g. `LogSerializer().serialize(context)`. It returns one JSON string for each serialized EMF event.

**Parameters:**
- `context`: a metrics context exposing `namespace`, `meta`, `properties`, `metrics`, and `get_dimensions()`.

**Returns:**
- `List[str]`: serialized JSON event strings. A serializable context always produces at least one string.

**Raises:**
- `DimensionSetExceededError` if any effective dimension set returned by `context.get_dimensions()` has more than `MAX_DIMENSION_SET_SIZE` (`30`) keys after default dimensions have been merged. The exact message is: `Maximum number of dimensions per dimension set allowed are 30. Account for default dimensions if not using set_dimensions.`

### Component: Serialized event schema and JSON format

The serializer builds ordinary insertion-ordered Python dict/list objects and returns `json.dumps(body)` for each event, with default `json.dumps` formatting: no key sorting, no pretty printing, and the standard spaces after separators.

For each event body:
1. Effective dimension sets from `context.get_dimensions()` are flattened into one root map in their iteration order. Later dimension sets overwrite earlier values on key collision.
2. `context.properties` is overlaid on that map, so properties win over dimensions with the same key.
3. Metric value fields for the current batch are added at the root.
4. If metric extraction is enabled, the `_aws` metadata block is included.

Dimension declaration order is preserved: each effective dimension set contributes `list(dimension_set.keys())` to `_aws["CloudWatchMetrics"][0]["Dimensions"]`; keys are not sorted or normalized.

With extraction enabled, `_aws` has this shape:
```json
{
  "_aws": {
    "Timestamp": <from context.meta>,
    "CloudWatchMetrics": [
      {
        "Dimensions": [[...]],
        "Metrics": [...],
        "Namespace": "<context.namespace>"
      }
    ]
  }
}
```
All entries from `context.meta` are included in `_aws`, with `CloudWatchMetrics` set by the serializer. An empty context with `Timestamp` set to `0` and the default namespace serializes as exactly the object structure `{"_aws": {"Timestamp": 0, "CloudWatchMetrics": [{"Dimensions": [], "Metrics": [], "Namespace": "aws-embedded-metrics"}]}}` before `json.dumps` conversion.

When process configuration has `disable_metric_extraction` set to `True`, only the `_aws` block is omitted. Root-level dimensions, properties, and metric value fields are still emitted, and the same batching rules still apply.

### Component: Metric declarations and value encoding

Metrics are processed in `context.metrics.items()` insertion order. For each metric included in an event, the root event contains the metric name as a field:
- if the metric has exactly one total value, the field value is that scalar;
- if the metric has multiple total values, the field value is a list slice for the current datapoint batch, including a final one-element list when only one datapoint remains in that slice.

When extraction is enabled, each included metric also appends a declaration to `_aws["CloudWatchMetrics"][0]["Metrics"]` in the same order:
```json
{"Name": "<metric name>", "Unit": "<metric unit>"}
```
If the metric uses high storage resolution, the declaration also includes `"StorageResolution": 1`. Standard-resolution metrics do not include a `StorageResolution` field.

### Component: Batching and ordering rules

Relevant limits are `MAX_METRICS_PER_EVENT = 100` and `MAX_DATAPOINTS_PER_METRIC = 100`.

Each serialized event contains at most 100 metric fields/declarations. More than 100 distinct metrics are split in insertion order; for example, 295 single-value metrics produce 3 events containing 100, 100, and 95 metrics.

Metrics with multiple values are emitted across successive datapoint passes using 100-value slices: pass 0 emits values `[0:100]`, pass 1 emits `[100:200]`, and so on until the metric is exhausted. Multiple metrics in the same pass use the same slice index, and datapoint order for every metric is preserved across the returned event list. A metric with exactly one total value is emitted in exactly one event, even if other metrics require later datapoint batches.

Metric-count and datapoint slicing interact: if an event reaches 100 metrics, it is finalized immediately and remaining metrics continue in following events. When a datapoint pass ends with a partially filled event, the next pass continues filling up to the 100-metric limit before starting additional events. As a concrete contract, 295 metrics each containing 295 datapoints produce 11 JSON events, while all 295 datapoints for each metric remain present exactly once across those events.

Sinks treat the `List[str]` returned by `aws_embedded_metrics.serializers.log_serializer.LogSerializer.serialize` as the batching boundary and emit each string independently.

## Environment-aware metadata enrichment

This ability resolves the runtime environment for metrics emission, caches that decision for reuse, and enriches each flushed metrics context with service identity, log group, and runtime-specific metadata before delivery.

### Component: Environment detection and cached selection

#### Function: `aws_embedded_metrics.environment.environment_detector.resolve_environment`

**Import Path**: primary tested form is `from aws_embedded_metrics.environment import environment_detector`, then access `environment_detector.resolve_environment`. The direct function form `from aws_embedded_metrics.environment.environment_detector import resolve_environment` is also supported by repository code.

**Signature:**
```python
async def resolve_environment() -> Environment: ...
```

**Returns:** an environment object implementing `probe()`, `get_name()`, `get_type()`, `get_log_group_name()`, `configure_context(context)`, and `get_sink()`.

**Notes (Logic & Behavior):**
- The resolved environment is cached at module scope. Once populated, later calls return the same shared environment instance until the detector module/cache is reset.
- The detector reads the shared configuration object's `environment` value, populated from `AWS_EMF_ENVIRONMENT`. Matching is case-insensitive and maps as follows:
  - `"lambda"` -> shared `LambdaEnvironment` instance
  - `"ec2"` -> shared `EC2Environment` instance
  - `"default"` -> shared default environment instance
  - `"local"` -> shared local environment instance
- Unknown override strings do not raise; they are ignored after logging, and normal auto-detection proceeds.
- Without a recognized override, auto-detection probes Lambda first, then EC2. Any exception raised by a candidate `probe()` is suppressed for detection purposes, and the next candidate is tried.
- If no candidate reports success, the shared default environment instance is cached and returned.
- `DefaultEnvironment` and `LocalEnvironment` can be returned by this detector, but their delivery-path details are documented with runtime-specific delivery.

### Component: Lambda environment enrichment

#### Class: `aws_embedded_metrics.environment.lambda_environment.LambdaEnvironment`

**Import Path**: `from aws_embedded_metrics.environment.lambda_environment import LambdaEnvironment`

**Constructor:**
```python
class LambdaEnvironment(Environment): ...
```
No constructor arguments are required.

**Methods:**

- `aws_embedded_metrics.environment.lambda_environment.LambdaEnvironment.probe`
  ```python
  async def probe(self) -> bool: ...
  ```
  Returns `True` when `AWS_LAMBDA_FUNCTION_NAME` is present and non-empty; otherwise returns `False`.

- `aws_embedded_metrics.environment.lambda_environment.LambdaEnvironment.get_name`
  ```python
  def get_name(self) -> str: ...
  ```
  Returns the Lambda function name, equivalent to `get_log_group_name()`.

- `aws_embedded_metrics.environment.lambda_environment.LambdaEnvironment.get_type`
  ```python
  def get_type(self) -> str: ...
  ```
  Returns the literal string `"AWS::Lambda::Function"`.

- `aws_embedded_metrics.environment.lambda_environment.LambdaEnvironment.get_log_group_name`
  ```python
  def get_log_group_name(self) -> str: ...
  ```
  Returns `AWS_LAMBDA_FUNCTION_NAME`, or `""` when that variable is absent.

- `configure_context`
  ```python
  def configure_context(self, context: MetricsContext) -> None: ...
  ```
  Adds Lambda metadata as context properties. The keys `executionEnvironment`, `memorySize`, `functionVersion`, and `logStreamId` are always written, using `""` for any missing environment variable. Their sources are `AWS_EXECUTION_ENV`, `AWS_LAMBDA_FUNCTION_MEMORY_SIZE`, `AWS_LAMBDA_FUNCTION_VERSION`, and `AWS_LAMBDA_LOG_STREAM_NAME`, respectively. The key `traceId` is written only when `_X_AMZN_TRACE_ID` is non-empty and contains `"Sampled=1"`.

- `aws_embedded_metrics.environment.lambda_environment.LambdaEnvironment.get_sink`
  ```python
  def get_sink(self) -> Sink: ...
  ```
  Returns a `StdoutSink`. The sink is a module-level shared object: every `LambdaEnvironment` instance returns the same sink object.

### Component: EC2 environment enrichment

#### Class: `aws_embedded_metrics.environment.ec2_environment.EC2Environment`

**Import Path**: `from aws_embedded_metrics.environment.ec2_environment import EC2Environment`

**Constructor:**
```python
class EC2Environment(Environment):
    def __init__(self) -> None: ...
```
Initializes per-instance sink caching. EC2 instance metadata is populated only after a successful `probe()`; EC2 metadata-dependent enrichment should be considered unavailable before that state exists.

**Methods:**

- `aws_embedded_metrics.environment.ec2_environment.EC2Environment.probe`
  ```python
  async def probe(self) -> bool: ...
  ```
  Performs IMDSv2-style detection. It first sends a `PUT` request to `http://169.254.169.254/latest/api/token` with header `X-aws-ec2-metadata-token-ttl-seconds: 21600` and a 2-second timeout. If token retrieval fails, it returns `False`. It then sends a `GET` request to `Config.ec2_metadata_endpoint` when configured, otherwise `http://169.254.169.254/latest/dynamic/instance-identity/document`, with header `X-aws-ec2-metadata-token: <token>` and a 2-second timeout. The metadata response is parsed as JSON even when the HTTP content type is not `application/json`. On success, the decoded metadata is stored on the instance and the method returns `True`; on metadata retrieval/parsing failure it returns `False`.

- `aws_embedded_metrics.environment.ec2_environment.EC2Environment.get_name`
  ```python
  def get_name(self) -> str: ...
  ```
  Returns configured `service_name` when truthy; otherwise returns `"Unknown"`.

- `aws_embedded_metrics.environment.ec2_environment.EC2Environment.get_type`
  ```python
  def get_type(self) -> str: ...
  ```
  After successful metadata loading, returns `"AWS::EC2::Instance"`. Before successful EC2 metadata loading, the environment should not report EC2 instance metadata as available.

- `aws_embedded_metrics.environment.ec2_environment.EC2Environment.get_log_group_name`
  ```python
  def get_log_group_name(self) -> str: ...
  ```
  Returns configured `log_group_name` when truthy; otherwise returns `f"{self.get_name()}-metrics"`, which becomes `"Unknown-metrics"` when no service name is configured.

- `aws_embedded_metrics.environment.ec2_environment.EC2Environment.configure_context`
  ```python
  def configure_context(self, context: MetricsContext) -> None: ...
  ```
  After successful metadata loading, copies the metadata fields `imageId`, `instanceId`, `instanceType`, `privateIp`, and `availabilityZone` into context properties with the same key names. Before successful metadata loading, no EC2 metadata properties are added.

- `get_sink`
  ```python
  def get_sink(self) -> AgentSink: ...
  ```
  Lazily creates and then reuses an `AgentSink` for this EC2 environment instance, constructed with `self.get_log_group_name()` and configured `log_stream_name`.

### Component: Flush-time enrichment contract

During `MetricsLogger.flush()`, the logger awaits `resolve_environment()`, sets default dimensions, lets the environment add properties, obtains the sink, and then sends the context. The default dimensions are set before `configure_context(...)` and before sink acceptance:
- `LogGroup`: `env.get_log_group_name()`
- `ServiceName`: configured `service_name` when truthy, otherwise `env.get_name()`
- `ServiceType`: configured `service_type` when truthy, otherwise `env.get_type()`

The configuration values used here come from the shared mutable configuration object; missing string-valued environment configuration is represented as `""`, so fallback decisions are truthiness-based.

## Runtime-specific delivery paths

This ability is the environment-to-sink routing layer for EMF delivery. Runtime environment objects expose service/log-group metadata and choose a sink: Lambda and local workflows write serialized EMF records to stdout, while default and EC2-style deployments use the CloudWatch Agent path.

### Component: Agent-backed default delivery

**Import Path**: `from aws_embedded_metrics.environment.default_environment import DefaultEnvironment`

#### Class: `aws_embedded_metrics.environment.default_environment.DefaultEnvironment`

```python
class DefaultEnvironment(Environment):
    def __init__(self) -> None: ...
    async def probe(self) -> bool: ...
    def get_name(self) -> str: ...
    def get_type(self) -> str: ...
    def get_log_group_name(self) -> str: ...
    def configure_context(self, context: MetricsContext) -> None: ...
    def get_sink(self) -> Sink: ...
```

Fallback environment used when no higher-priority runtime is detected, and also selected when the environment override is `"default"`.

**Methods and behavior:**
- `aws_embedded_metrics.environment.default_environment.DefaultEnvironment.probe` always returns `True`.
- `aws_embedded_metrics.environment.default_environment.DefaultEnvironment.get_name` returns the configured service name if truthy; otherwise it returns the literal string `"Unknown"`. Empty strings and `None` both use the fallback.
- `aws_embedded_metrics.environment.default_environment.DefaultEnvironment.get_type` returns the configured service type if truthy; otherwise it returns `"Unknown"`.
- `aws_embedded_metrics.environment.default_environment.DefaultEnvironment.get_log_group_name` returns the configured log group name if truthy; otherwise it returns `f"{self.get_name()}-metrics"`, so the all-default value is `"Unknown-metrics"`.
- `configure_context(context)` returns `None` and performs no context mutation for this environment.
- `aws_embedded_metrics.environment.default_environment.DefaultEnvironment.get_sink` returns an agent-backed sink. On the first call for a `DefaultEnvironment` instance, it creates an `AgentSink` using the current `get_log_group_name()` result and configured log stream name; repeated calls on the same environment instance return the same cached sink object.

### Component: Local/stdout delivery

**Import Path**: `from aws_embedded_metrics.environment.local_environment import LocalEnvironment`

#### Class: `aws_embedded_metrics.environment.local_environment.LocalEnvironment`

```python
class LocalEnvironment(Environment):
    def __init__(self) -> None: ...
    async def probe(self) -> bool: ...
    def get_name(self) -> str: ...
    def get_type(self) -> str: ...
    def get_log_group_name(self) -> str: ...
    def configure_context(self, context: MetricsContext) -> None: ...
    def get_sink(self) -> Sink: ...
```

Local environment implementation for workflows that should emit EMF records directly to standard output instead of the CloudWatch Agent.

**Methods and behavior:**
- `aws_embedded_metrics.environment.local_environment.LocalEnvironment.probe` always returns `False`. Therefore this environment is not selected by automatic probing; it is selected through the environment override value `"local"`.
- `aws_embedded_metrics.environment.local_environment.LocalEnvironment.get_name` returns the configured service name if truthy; otherwise `"Unknown"`.
- `aws_embedded_metrics.environment.local_environment.LocalEnvironment.get_type` returns the configured service type if truthy; otherwise `"Unknown"`.
- `aws_embedded_metrics.environment.local_environment.LocalEnvironment.get_log_group_name` returns the configured log group name if truthy; otherwise `f"{self.get_name()}-metrics"`.
- `configure_context(context)` returns `None` and performs no context mutation for this environment.
- `aws_embedded_metrics.environment.local_environment.LocalEnvironment.get_sink` returns a `StdoutSink`. On the first call for a `LocalEnvironment` instance, it creates the sink; repeated calls on that same environment instance return the same cached sink object.

### Component: Stdout sink

**Import Path**: `from aws_embedded_metrics.sinks.stdout_sink import StdoutSink`

#### Class: `aws_embedded_metrics.sinks.stdout_sink.StdoutSink`

```python
class StdoutSink(Sink):
    def __init__(self, serializer: Serializer = LogSerializer()) -> None: ...
    def accept(self, context: MetricsContext) -> None: ...
    @staticmethod
    def name() -> str: ...
```

`aws_embedded_metrics.sinks.stdout_sink.StdoutSink` serializes a metrics context and writes each serialized EMF record to standard output.

**Constructor:**
- `serializer` is optional. When omitted, the sink uses `LogSerializer()`.
- A supplied serializer must expose `serialize(context)` returning an iterable of serialized message values.

**Methods and behavior:**
- `aws_embedded_metrics.sinks.stdout_sink.StdoutSink.accept(context)` calls `self.serializer.serialize(context)`, iterates the returned values in order, skips falsey entries such as `""` or `None`, and prints each remaining value with Python `print(...)`. Each printed message is emitted as its own line and therefore includes one trailing newline in stdout. The method returns `None`.
- `StdoutSink.name()` returns the exact literal string `"StdoutSink"`.

### Component: Runtime-selection links

The delivery routing is wired through environment resolution. A configured environment override is matched case-insensitively: `"local"` selects the shared `LocalEnvironment` instance, and `"default"` selects the shared `DefaultEnvironment` instance. Without an override, automatic probing checks Lambda and EC2; if neither matches, the resolver falls back to `DefaultEnvironment`.

Lambda and EC2 use the same sink families described here: Lambda delivery returns a shared `StdoutSink`, while EC2 delivery follows the same agent-backed pattern as `DefaultEnvironment`. During flush, environment metadata methods provide the default dimensions `LogGroup`, `ServiceName`, and `ServiceType`; `get_sink().accept(context)` then sends the serialized context through the selected delivery path.

## CloudWatch Agent socket transport

This ability is the CloudWatch Agent delivery path: an agent sink serializes a `MetricsContext`, adds agent routing metadata, resolves the configured TCP or UDP endpoint, and sends one socket payload for each serialized EMF record.

### Component: Agent-facing sink

#### Class: `aws_embedded_metrics.sinks.agent_sink.AgentSink`

**Import Path**: `from aws_embedded_metrics.sinks.agent_sink import AgentSink`

**Signature:**
```python
class AgentSink(Sink):
    def __init__(
        self,
        log_group_name: str,
        log_steam_name: str = None,
        serializer: Serializer = LogSerializer(),
    ) -> None: ...
```

**Role:**
`aws_embedded_metrics.sinks.agent_sink.AgentSink` is the sink used by default/EC2-style environments to forward serialized EMF log records to the CloudWatch Agent.

**Constructor contract:**
- The second constructor parameter is spelled exactly `log_steam_name` in the public API; preserve this spelling for keyword compatibility.
- Stores the supplied values on the instance as `log_group_name`, `log_steam_name`, and `serializer`.
- During construction, reads the shared configuration object's `agent_endpoint`, parses/selects the effective endpoint, stores it as `self.endpoint`, and creates/stores the socket client as `self.client`. Client creation is eager, not deferred until `accept(...)`.
- `self.endpoint` is a parsed endpoint object with observable `.scheme`, `.hostname`, and `.port` attributes. The default endpoint is equivalent to parsing `"tcp://0.0.0.0:25888"`.
- Endpoint fallback rule: if the configured endpoint is falsy, cannot be parsed into both a hostname and port, or raises while resolving the port, use the default parsed TCP endpoint.
- Transport selection rule: when `endpoint.scheme == "udp"`, use the UDP client path; for every other scheme, including `"tcp"`, use `TcpClient(endpoint).connect()` and store the returned client. The module-level selector `get_socket_client(endpoint)` performs this choice for `AgentSink` construction.

**Methods:**

##### `aws_embedded_metrics.sinks.agent_sink.AgentSink.accept`
```python
def accept(self, context: MetricsContext) -> None: ...
```

**Parameters:**
- `context`: the `MetricsContext` to serialize and transmit.

**Returns:**
- `None`.

**Behavior:**
- Mutates `context.meta` in place before serialization and does not restore previous values afterward.
- Always sets `context.meta["LogGroupName"] = self.log_group_name`.
- If `self.log_steam_name is not None`, sets `context.meta["LogStreamName"] = self.log_steam_name`; when it is `None`, the sink does not add or replace that key.
- Calls `self.serializer.serialize(context)` and sends one socket message for each serialized string returned. Serializer batching therefore directly controls the number of socket writes; for example, five serialized records produce five `send_message(...)` calls.
- Each serialized string is suffixed with `"\n"`, encoded as UTF-8 bytes, and passed to `self.client.send_message(...)`.
- Serialization errors are not converted to transport-specific exceptions.

##### `name`
```python
@staticmethod
def name() -> str: ...
```

Returns the literal string `"AgentSink"`.

### Component: TCP socket client

#### Class: `aws_embedded_metrics.sinks.tcp_client.TcpClient`

**Import Path**: `from aws_embedded_metrics.sinks.tcp_client import TcpClient`

**Signature:**
```python
class TcpClient(SocketClient):
    def __init__(self, endpoint: ParseResult) -> None: ...
```

**Role:**
`aws_embedded_metrics.sinks.tcp_client.TcpClient` manages a reusable TCP connection to the CloudWatch Agent endpoint selected by `AgentSink`.

**Constructor/state contract:**
- Stores the parsed endpoint for later connections.
- Starts in a "needs connect" state; construction alone does not establish a TCP connection.
- Maintains separate re-entrant synchronization for connection establishment and writes so concurrent `connect()`/`send_message()` calls on one instance can complete without losing messages or crashing in the supported concurrent-send scenario.
- A socket is created by connection attempts, not by the constructor; compatible implementations should allow `send_message(...)` to reconnect when no usable socket exists, the socket has been closed, or the reconnect flag is set.

**Methods:**

##### `aws_embedded_metrics.sinks.tcp_client.TcpClient.connect`
```python
def connect(self) -> "TcpClient": ...
```

**Returns:**
- The same `TcpClient` instance, enabling `TcpClient(endpoint).connect()`.

**Behavior:**
- Each connect attempt creates a fresh `AF_INET`/`SOCK_STREAM` socket and attempts to connect to `(endpoint.hostname, endpoint.port)`.
- On successful connection, marks the client as connected so later sends do not reconnect unnecessarily.
- An `OSError` whose `errno` is `errno.EISCONN` is treated as an already-connected condition and does not fail the call.
- `socket.timeout`, other `OSError`, and other exceptions during connection are swallowed after logging; the method still returns `self` and leaves the client marked so a later send/connect can retry.

##### `aws_embedded_metrics.sinks.tcp_client.TcpClient.send_message`
```python
def send_message(self, message: bytes, retry: int = 1) -> None: ...
```

**Parameters:**
- `message`: bytes to write to the TCP socket. `AgentSink.accept(...)` passes UTF-8 encoded EMF lines including the trailing newline.
- `retry`: remaining reconnect retries after a send failure. Default is `1`.

**Returns:**
- `None`.

**Behavior:**
- Before writing, reconnects if there is no usable socket, the socket is closed, or the client is marked as needing connection.
- Writes using the connected socket's full-message send operation.
- On `socket.timeout`, `socket.error`, or any other send exception, reconnects and retries with `retry - 1`.
- When `retry < 0`, the message is dropped after logging `"Max retries exhausted, dropping message"`.
- With the default `retry=1`, a failed send is followed by reconnect/retry attempts until the counter becomes negative; common socket failures are handled internally rather than surfaced as custom library exceptions.
- A client that successfully sent before the agent disconnects must be able to reconnect and deliver a later message when the agent becomes available again.

### Component: Supporting transport roles

The agent sink only requires a socket-like client object with `send_message(bytes)`. The UDP path sends one datagram per message and closes the datagram socket after the send. The TCP path is the default for the built-in endpoint and for any non-`udp` scheme, and uses `aws_embedded_metrics.sinks.tcp_client.TcpClient.connect` during `AgentSink` construction before later calls to `aws_embedded_metrics.sinks.tcp_client.TcpClient.send_message`.

## Configuration via process and environment

This ability provides the process-wide configuration object used by metrics contexts, environment detection, serializers, and sinks. Values can be supplied through `AWS_EMF_*` environment variables at configuration-module import time, then read or mutated in process through the same shared object.

### Component: Shared configuration entry point

#### Function: `aws_embedded_metrics.config.get_config`

**Import Path:**
- Canonical: `from aws_embedded_metrics.config import get_config`
- Also supported: `from aws_embedded_metrics import config`, then call `config.get_config()`

**Signature:**
```python
def get_config() -> Configuration: ...
```

**Parameters:** None.

**Returns:**
- The exact module-global `Configuration` instance owned by the imported `aws_embedded_metrics.config` module.

**Raises:**
- No validation or custom exceptions are raised by `get_config()` itself.

**Notes (Logic & Behavior):**
- `aws_embedded_metrics.config.get_config` returns the same object instance for the lifetime of the imported config module; it does not create a new configuration on each call.
- Environment variables are read when the `aws_embedded_metrics.config` module is imported and its module-global object is created. Later changes to `os.environ` are not reflected automatically unless the config module is reloaded or otherwise recreated.
- The returned object is mutable. Assigning attributes such as `get_config().service_name = "MyApp"` changes the shared object seen by later `get_config()` calls and by modules that already kept a reference from `Config = get_config()`.
- Mutating the shared object is the intended in-process override mechanism. Replacing a local variable with a different object does not update existing module-level references held elsewhere.

### Component: Returned configuration object schema

`Configuration` is the mutable payload returned by `get_config()`. Implementations should provide these attributes on the object produced from environment loading and allow direct reassignment of each attribute:

| Attribute | Type/shape | Purpose |
| --- | --- | --- |
| `debug_logging_enabled` | `bool` | Stores `AWS_EMF_ENABLE_DEBUG_LOGGING`. |
| `service_name` | `str` | Overrides service identity used by default/local/EC2-style environments and default dimensions. |
| `service_type` | `str` | Overrides service type used by default/local environments and default dimensions. |
| `log_group_name` | `str` | Overrides the CloudWatch Logs group name for agent-backed delivery. |
| `log_stream_name` | `str` | Optional log stream name passed to agent-backed delivery metadata. |
| `agent_endpoint` | `str` | Overrides the CloudWatch Agent socket endpoint. |
| `ec2_metadata_endpoint` | `str` | Overrides the EC2 instance identity document endpoint. |
| `namespace` | `str` | Default namespace read when a new `MetricsContext` is constructed. |
| `disable_metric_extraction` | `bool` | Controls whether serializer output includes the `_aws` EMF metadata block. |
| `environment` | `str` | Optional environment override mode used by environment detection. |

A compatible constructor for this payload accepts the same fields in this order:
```python
class Configuration:
    def __init__(
        self,
        debug_logging_enabled: bool,
        service_name: str,
        service_type: str,
        log_group_name: str,
        log_stream_name: str,
        agent_endpoint: str,
        ec2_metadata_endpoint: str = None,
        namespace: str = None,
        disable_metric_extraction: bool = False,
        environment: Optional[str] = None,
    ): ...
```
The provider-created instance stores all listed values as same-named attributes. Configuration values are not validated at load time; downstream components apply their own validation where applicable.

### Component: Environment variable loading

`EnvironmentConfigurationProvider` is the supporting loader that builds the shared `Configuration` object from process environment variables. It reads variables using the `AWS_EMF_<SUFFIX>` naming rule and maps them as follows:

| Environment variable | Configuration attribute | Parsing/default rule |
| --- | --- | --- |
| `AWS_EMF_ENABLE_DEBUG_LOGGING` | `debug_logging_enabled` | Boolean: `value.lower() == "true"`; missing -> `False`. |
| `AWS_EMF_SERVICE_NAME` | `service_name` | String; missing -> `""`. |
| `AWS_EMF_SERVICE_TYPE` | `service_type` | String; missing -> `""`. |
| `AWS_EMF_LOG_GROUP_NAME` | `log_group_name` | String; missing -> `""`. |
| `AWS_EMF_LOG_STREAM_NAME` | `log_stream_name` | String; missing -> `""`. |
| `AWS_EMF_AGENT_ENDPOINT` | `agent_endpoint` | String; missing -> `""`. |
| `AWS_EMF_EC2_METADATA_ENDPOINT` | `ec2_metadata_endpoint` | String; missing -> `""`. |
| `AWS_EMF_NAMESPACE` | `namespace` | String; missing -> `""`. |
| `AWS_EMF_DISABLE_METRIC_EXTRACTION` | `disable_metric_extraction` | Boolean: `value.lower() == "true"`; missing -> `False`. |
| `AWS_EMF_ENVIRONMENT` | `environment` | String; missing -> `""`. |

Boolean parsing is intentionally narrow: only a present value whose lowercase form is exactly `"true"` becomes `True`; values such as `"false"`, `"1"`, or any other string become `False`.

### Component: Effects of key settings

- `namespace`: read when constructing a `MetricsContext`; an explicit context namespace wins first, then `get_config().namespace`, then the library default namespace. Existing contexts do not automatically change if `namespace` is mutated later.
- `disable_metric_extraction`: read by `LogSerializer.serialize(...)`; when `True`, serialized events omit `_aws` and therefore omit CloudWatch metric extraction metadata.
- `agent_endpoint`: read by the agent sink endpoint selection; an empty or unparsable value falls back to the default TCP endpoint used by the library.
- `ec2_metadata_endpoint`: used by EC2 environment probing; an empty value falls back to the built-in EC2 instance identity endpoint.
- `log_group_name` and `log_stream_name`: consumed by agent-backed environments when constructing delivery metadata.
- `service_name` and `service_type`: override environment-derived service identity used in default dimensions.
- `environment`: recognized override values are matched case-insensitively for `"lambda"`, `"ec2"`, `"default"`, and `"local"`. Any other non-empty value does not raise; environment detection continues with normal probing and fallback.

**Usage pattern:**
```python
from aws_embedded_metrics.config import get_config

Config = get_config()
Config.service_name = "MyApp"
Config.namespace = "MyApplication"
Config.disable_metric_extraction = True
```

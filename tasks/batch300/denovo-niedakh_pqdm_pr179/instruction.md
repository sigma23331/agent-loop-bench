Implement the Python repository from scratch in `/workspace/pqdm` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pqdm` is a small Python library for running work over an iterable with `concurrent.futures` while keeping the progress-bar experience of `tqdm`. It is designed for the common case where you already have a function and a sequence of inputs, and you want to switch between sequential execution, thread pools, or process pools without rewriting the calling code.

The main interface is a Python API, exposed as `pqdm` from either `pqdm.threads` or `pqdm.processes`. Both entry points share the same calling convention: they submit items from an iterable, track submission, processing, and result collection with `tqdm`, and return results in input order. The library also adapts its progress display for notebook environments and can fall back to a single-worker path that preserves the same progress-oriented workflow.

Major workflows include:
- **Parallel map with progress tracking** across an iterable using either thread-based or process-based executors.
- **Flexible task invocation** by passing each iterable item directly, unpacking it as positional arguments, or expanding it as keyword arguments.
- **Execution and display configuration** through one call, with keyword arguments split between executor options and `tqdm` options automatically.
- **Failure handling and resource control** through selectable exception behavior and optional bounded executors for constrained submission.

In practice, `pqdm` is best understood as a convenience layer over Python executors: it keeps parallel iteration simple, visible, and consistent across terminal and notebook use.

## Parallel iterable execution

`pqdm` applies a user callable to every item of an iterable and returns a completed list of results. The callable API is backend-specific: choose the thread or process module entry point, then call `pqdm(...)` with the iterable, function, and required worker count.

### Component: Public backend entry points

**Import Path**:
- Primary thread backend: `from pqdm.threads import pqdm`
- Primary process backend: `from pqdm.processes import pqdm`

The top-level package can be imported as `import pqdm` for package metadata, but this repository version does **not** expose a top-level `pqdm.pqdm` worker function. The callable entry points for this ability are the backend modules above.

#### Function: `pqdm.threads.pqdm`
#### Function: `pqdm.processes.pqdm`

**Signature**:
```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Parameters**:
- `array`: finite iterable of work items to consume. Results are returned as a full list after work is complete, not streamed incrementally.
- `function`: callable applied once per item from `array`.
- `n_jobs`: required worker count; there is no default. `n_jobs == 1` uses a direct single-worker path rather than requiring a parallel executor.
- `argument_type`: controls how each item is passed to `function`:
  - `None` or any value other than the special strings below: pass the item as one positional argument, equivalent to `function(item)`.
  - `'args'`: unpack the item positionally, equivalent to `function(*item)`.
  - `'kwargs'`: unpack the item as keyword arguments, equivalent to `function(**item)`.
- `bounded`: preserves the same `pqdm(...)` workflow while selecting the backend’s bounded executor variant when true; bounded-executor details are part of the backend/resource-control behavior.
- `exception_behaviour`: recognized mode string for executor-backed failures: `'ignore'`, `'immediate'`, or `'deferred'`. Use these strings; the public API does not provide a separate validation method.
- `**kwargs`: additional options used by the shared execution machinery for executor construction and progress display; detailed routing belongs to the option-routing behavior.

**Returns**:
- `list[Any]`: results corresponding to the input iteration order. Completion order must not affect the order of the returned list.
- With executor-backed execution and `exception_behaviour='ignore'`, failed items contribute their exception objects at the matching result positions.

**Raises**:
- For executor-backed execution with `exception_behaviour='immediate'`, re-raises the first task exception encountered while retrieving results in input order.
- For executor-backed execution with `exception_behaviour='deferred'`, collects task exceptions separately and raises a plain `Exception(*exceptions)` after ordered result retrieval. The aggregate exception’s `.args` tuple contains the underlying exceptions in ordered collection order. Failed items do not add placeholders to a result list in this mode because the call raises instead of returning results.
- With `n_jobs == 1`, `function` is invoked directly using the same argument-passing rules; exceptions raised by `function` propagate from the call rather than being converted into the executor-backed exception modes.

### Component: Core observable execution behavior

Both public backend functions share the same user-visible workflow. For `n_jobs > 1`, work items are submitted for backend execution, all submitted work is allowed to complete, and results are then read back in the original iteration/submission order. For `n_jobs == 1`, the library still returns a list and uses the same direct/`'args'`/`'kwargs'` calling convention, but no parallel worker pool is required.

The internal implementation includes shared helpers for the common execution path, the single-worker path, mode constants, and keyword routing. Those helpers are supporting mechanisms for this ability; callers should rely on the two backend `pqdm(...)` functions and the observable contracts above rather than importing internal helpers directly. Progress-bar staging, detailed keyword splitting, bounded executors, and notebook display selection are covered by their respective repository abilities.

## Thread and process backends

`pqdm` exposes two public backend selectors with the same `pqdm(...)` calling convention: `pqdm.threads.pqdm` for thread pools and `pqdm.processes.pqdm` for process pools. Their defining responsibility is choosing the executor class; argument passing, progress display, result ordering, keyword routing, and exception-mode behavior are inherited from the shared execution layer.

### Component: Thread-backed public entry point

**Import Path**: `from pqdm.threads import pqdm`

#### Function: `pqdm.threads.pqdm`

```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
) -> list[Any]
```

**Parameters:**
- `array`: iterable of work items.
- `function`: callable applied to each item.
- `n_jobs`: requested worker count.
- `argument_type`: `None` for direct single-argument calls, `'args'` for positional unpacking of each item, or `'kwargs'` for keyword unpacking of each item.
- `bounded`: selects the thread executor implementation. `False` selects `concurrent.futures.ThreadPoolExecutor`; `True` selects `bounded_pool_executor.BoundedThreadPoolExecutor`.
- `exception_behaviour`: one of `'ignore'`, `'immediate'`, or `'deferred'`; the wrapper forwards the value unchanged.
- `**kwargs`: forwarded unchanged to the shared execution layer, which separates executor-constructor options from `tqdm` options.

**Returns:** a list of results in the original input order. In `'ignore'` exception mode, failed tasks contribute their exception objects at the corresponding positions.

**Raises:** in `'immediate'` mode, re-raises the first exception encountered during ordered result collection; in `'deferred'` mode, raises `Exception(*exceptions)` after collecting all task outcomes that can be inspected.

**Backend contract:** `pqdm.threads.pqdm` is a pass-through selector. It forwards `array` as the iterable, `function`, `n_jobs`, `argument_type`, `exception_behaviour`, and all remaining `**kwargs` without wrapper-level validation or transformation, except for supplying the selected thread executor class. It does not implement independent argument unpacking, progress handling, result ordering, or exception handling.

### Component: Process-backed public entry point

**Import Path**: `from pqdm.processes import pqdm`

#### Function: `pqdm.processes.pqdm`

```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
) -> list[Any]
```

**Parameters and return/raise behavior:** the public calling convention matches `pqdm.threads.pqdm` exactly.

**Backend contract:** `pqdm.processes.pqdm` differs from the thread variant only by executor selection. `bounded=False` selects `concurrent.futures.ProcessPoolExecutor`; `bounded=True` selects `bounded_pool_executor.BoundedProcessPoolExecutor`. All non-backend semantics are delegated to the same shared execution layer, and all explicit parameters plus remaining `**kwargs` are forwarded unchanged apart from supplying the selected process executor class.

Because this backend uses standard process-pool semantics, the worker callable, arguments, results, and exceptions must be compatible with `ProcessPoolExecutor` requirements such as serialization between processes.

### Component: Shared backend invariants

Both `pqdm.processes.pqdm` and `pqdm.threads.pqdm` support the same observable behavior:

- The only backend-specific behavior is the executor-class mapping described above.
- `bounded=True` changes only the executor class for multi-worker execution; it does not change result ordering, argument-passing modes, progress behavior, keyword routing, or exception-mode semantics.
- When `n_jobs == 1`, the shared execution layer uses its sequential single-worker path instead of constructing the selected thread or process executor. In that case, the backend choice and `bounded` flag have no practical effect on pool construction, while the public call shape and argument-passing behavior remain the same.
- Extra keyword arguments are not split by the wrappers. They are passed through and then routed by the shared layer to either executor construction or `tqdm` display options; for example, a caller-supplied progress `desc` remains visible in progress output.
- Public examples commonly show `from pqdm.processes import pqdm` first and `from pqdm.threads import pqdm` as the drop-in alternative, but both import forms are supported public entry points.

## Progress-tracked execution stages

`pqdm` presents progress for the lifecycle of a run, not only for result collection. With more than one worker it shows separate submission, completion, and collection phases; with one worker it keeps progress visible through a single direct iteration path.

### Component: Public progress behavior of `pqdm(...)`

**Import Paths:**
- `from pqdm.threads import pqdm`
- `from pqdm.processes import pqdm`

#### Functions: `pqdm.threads.pqdm` and `pqdm.processes.pqdm`

**Signature:**
```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Progress contract:**
- For `n_jobs > 1`, the run has three visible `tqdm`-wrapped phases, in this order:
  1. submission of every item to the selected executor,
  2. processing/completion tracking as submitted futures finish,
  3. collection of results in original input order.
- For `n_jobs == 1`, no executor is created and the three-stage lifecycle is bypassed. The function is applied directly while the input iterable is wrapped once in the selected `tqdm` implementation. This single-worker path must preserve the same argument-passing semantics as parallel mode: direct item passing by default, `*item` for `argument_type='args'`, and `**item` for `argument_type='kwargs'`.
- Both thread and process entry points expose the same progress behavior; only the executor backend differs.

**Returns and ordering:**
- Returns a `list` of collected results.
- In parallel mode, completion progress is tracked separately from result ordering. The final returned list is ordered by the original submitted item order, not by completion order.
- Failure behavior during collection is governed by `exception_behaviour` as described in the exception-handling ability; progress staging must not change those semantics.

### Component: Stage labels and progress-bar options

For parallel runs (`n_jobs > 1`), each progress phase uses a stage-specific description formed by unconditionally concatenating one of these exact prefixes with the caller-provided `desc` value, or with an empty string when no `desc` is supplied:

- `SUBMITTING | `
- `PROCESSING | `
- `COLLECTING | `

This means the prefix is present even without a caller description, and a caller description remains visible as the suffix. For example, using `desc='Testing'` and directing `tqdm` output to a file-like stream must render progress text containing `Testing:`.

Extra keyword arguments passed to public `pqdm(...)` are split before progress rendering: names accepted by the selected executor constructor are used for executor construction, while the remaining non-executor keyword arguments are passed to `tqdm`. Options such as `desc`, `unit`, and `file` therefore affect progress bars when they are not executor options.

Progress totals differ by stage:
- The submission phase relies on the input iterable and any caller-supplied `tqdm` options; it does not need to force its own `total`.
- The processing phase uses a total equal to the number of submitted futures.
- The collection phase also uses a total equal to the number of submitted futures.

### Component: Shared progress mechanism

The backend wrappers delegate to a common execution layer that owns progress rendering. That shared layer uses a module-level `tqdm` alias selected once at import time: notebook `tqdm` in detected Jupyter-style environments, otherwise the standard CLI `tqdm`. All progress loops—single-worker iteration and the three parallel stages—use that selected progress implementation.

For parallel runs, the lifecycle is: submit all work with submission progress, track future completion with processing progress, close the executor context after all submitted work has completed, then collect results with collection progress. Collection remains an explicit phase after completion tracking so callers can see result retrieval separately from worker completion.

## Flexible argument passing

`pqdm` supports three ways to translate each item from the input iterable into a call to the worker function: pass the item directly, unpack it as positional arguments, or unpack it as keyword arguments. This is a public option on both backend entry points and has the same semantics for thread and process execution.

### Component: Public `pqdm(...)` entry points

**Import Path**:
- `from pqdm.threads import pqdm`
- `from pqdm.processes import pqdm`

#### Function: `pqdm.threads.pqdm`

```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

#### Function: `pqdm.processes.pqdm`

```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Parameters relevant to this ability**:
- `array`: iterable of task payloads.
- `function`: callable invoked once for each item in `array`.
- `n_jobs`: worker count. Argument-passing behavior is identical when `n_jobs == 1` and when `n_jobs > 1`.
- `argument_type`: selects the per-item call shape:
  - `None` / default: direct mode; call `function(item)`.
  - `'args'`: positional-unpacking mode; call `function(*item)`.
  - `'kwargs'`: keyword-unpacking mode; call `function(**item)`.
  - Any other value is treated like direct mode; it is not rejected or validated as an invalid mode.
- `**kwargs`: configuration for executor construction or progress-bar rendering only. These extra keywords are never merged into each per-item worker call; use `argument_type='kwargs'` with mappings inside `array` for per-task keyword arguments.

**Returns**:
- A `list` of results, preserving the input ordering invariant shared by the main execution engine. For example, using either `argument_type='kwargs'` with items such as `{'a': 1, 'b': 2}` or `argument_type='args'` with items such as `[1, 2]` can produce `[2, 6, 12, 20]` for a two-argument multiplication function.

**Raises / error behavior**:
- The library does not pre-validate item shapes for argument passing. In `'args'` mode the item only needs to be acceptable to Python’s `*item` calling semantics; in `'kwargs'` mode it only needs to be acceptable to Python’s `**item` calling semantics.
- Payload/type/signature errors therefore arise as normal Python call or executor errors. In parallel runs, those errors are handled by the general `exception_behaviour` contract: returned as exception objects for `'ignore'`, raised at collection time for `'immediate'`, or aggregated into `Exception(*exceptions)` for `'deferred'`.

### Component: Argument-passing contract

The tested/public surface for this feature is the pair of backend `pqdm(...)` functions above. Internally, both wrappers use shared execution behavior, but reconstruction only needs to preserve these externally visible call-shape rules:

| `argument_type` value | Per-item call shape | Typical payload |
| --- | --- | --- |
| `None` or any value other than `'args'` / `'kwargs'` | `function(item)` | a scalar, object, or container that the function accepts as one argument |
| `'args'` | `function(*item)` | list/tuple or any unpackable positional argument container |
| `'kwargs'` | `function(**item)` | dict-like mapping of parameter names to values |

The same dispatch table applies in the single-worker path and in executor-backed parallel execution. A caller should be able to change only `n_jobs` without changing how `array` items are passed into `function`.

### Component: Optional mode constants

The package also defines a small constant container named `ArgumentPassing` with the public mode values:

- `ArgumentPassing.AS_ARGS = 'args'`
- `ArgumentPassing.AS_KWARGS = 'kwargs'`

Callers normally pass the raw strings `'args'` and `'kwargs'` to `argument_type`; these constants are only aliases for those exact mode strings and do not add extra accepted modes.

## Executor and tqdm option routing

`pqdm` accepts ordinary execution arguments and progress-display options in the same public call. The thread and process entry points separate extra keyword arguments by whether they belong to the selected executor class or to `tqdm`, so callers can configure pool construction and progress rendering without manually splitting kwargs.

### Component: Public `pqdm` entry points

**Import Paths:**
- `from pqdm.threads import pqdm`
- `from pqdm.processes import pqdm`

Both backend wrappers expose the same public calling convention:

```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Parameters relevant to routing:**
- `n_jobs`: explicit worker-count parameter. It is converted into the executor's `max_workers` value rather than being treated as a routed kwarg.
- `bounded`: explicit backend option. It changes which concrete executor class is selected; it is not forwarded through `**kwargs`.
- `argument_type` and `exception_behaviour`: explicit `pqdm` behavior parameters and not part of executor/`tqdm` option routing.
- `**kwargs`: mixed extra options. Executor-recognized names go to the selected executor constructor; every remaining key is forwarded to `tqdm` unchanged.

**Returns / Raises:**
- Routing does not change the normal `pqdm` return shape: successful calls return a list of results in input order.
- If a non-executor kwarg is not accepted by the selected `tqdm` implementation, `pqdm` does not pre-filter or silently drop it; the incompatibility is allowed to surface from `tqdm`.
- If an executor-routed kwarg is invalid for the concrete selected executor despite matching its argument-name inspection, the executor construction error is allowed to surface.

### Component: Executor-vs-`tqdm` routing rules

The shared execution layer partitions `**kwargs` by inspecting the concrete executor class selected by the wrapper:

- `pqdm.threads.pqdm(..., bounded=False)` routes against `ThreadPoolExecutor`.
- `pqdm.threads.pqdm(..., bounded=True)` routes against `BoundedThreadPoolExecutor`.
- `pqdm.processes.pqdm(..., bounded=False)` routes against `ProcessPoolExecutor`.
- `pqdm.processes.pqdm(..., bounded=True)` routes against `BoundedProcessPoolExecutor`.

Routing is name-based against the selected class's constructor argument names, not a fixed global allowlist. This means bounded and unbounded executors may recognize different executor kwargs. Keys recognized by the selected executor are removed from the `tqdm` option set; all other keys stay in the `tqdm` option set exactly as provided.

`n_jobs` has final precedence for worker count. If the caller also supplies `max_workers` inside `**kwargs`, that key is treated as an executor option rather than a `tqdm` option, but the executor is still constructed with `max_workers=n_jobs`. The caller-provided `max_workers` value is therefore overridden and must not appear in the `tqdm` kwargs.

### Component: Effect on progress display

For `n_jobs == 1`, no executor is created, so executor-routed options have no pool to configure. Non-executor kwargs are still passed unchanged to the single progress loop used for sequential processing. In this single-worker path, the caller's `tqdm` options are not stage-prefixed and no additional `total` value is forced by `pqdm`.

For `n_jobs > 1`, the routed `tqdm` options are applied to the three progress stages described by the shared progress contract:

- submission uses the caller options with `desc` prefixed by `SUBMITTING | `;
- processing uses the caller options with `desc` prefixed by `PROCESSING | ` and `total` set to the number of submitted futures;
- collection uses the caller options with `desc` prefixed by `COLLECTING | ` and `total` set to the number of submitted futures.

If the caller supplies `desc`, the stage prefix is prepended while the caller text remains visible. For example, passing `desc='Testing'` and `file=<text stream>` writes progress output to that stream and includes `Testing:` in the rendered progress text. Other non-executor display options such as `unit` are forwarded through the same `tqdm` path.

### Component: Supporting routing helpers

Internally, the shared execution layer uses a small keyword-splitting helper to produce two dictionaries: executor-constructor options and `tqdm` options. This helper's required behavior is the partitioning contract above: inspect the selected executor class, remove matching keys from the `tqdm` kwargs, leave all other keys unchanged, and perform no validation of leftover `tqdm` options. The public API does not require callers to import this helper directly.

The same routing behavior is used by both public backend modules; only the selected executor class differs between thread/process and bounded/unbounded modes.

## Exception handling modes

`pqdm` lets callers choose how worker failures are surfaced when running with an executor-backed thread or process pool. The public `exception_behaviour` option is shared by both backend entry points and controls whether worker exceptions are returned in result positions, raised during ordered collection, or aggregated after collection.

### Component: Public `pqdm(...)` entry points

**Import Paths:**
- `from pqdm.threads import pqdm`
- `from pqdm.processes import pqdm`

Both public wrappers expose the same exception-mode parameter.

**Signatures:**
```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

This signature applies to both `pqdm.threads.pqdm` and `pqdm.processes.pqdm`; the backend only changes the executor class.

**Parameter relevant to this ability:**
- `exception_behaviour`: supported values are exactly `'ignore'`, `'immediate'`, and `'deferred'`. The default is `'ignore'`.

**Scope of the mode handling:**
- The three exception modes are applied in the executor-backed path, i.e. when `n_jobs > 1` and results are collected from futures.
- When `n_jobs == 1`, `pqdm` uses the single-worker direct-call path. In that path, exceptions raised by `function` propagate normally from the call site regardless of `exception_behaviour`; they are not converted into result-list entries and are not deferred or aggregated.
- Values other than the three supported strings are unsupported. The API does not promise a validation error or stable behavior for unsupported values.

### Component: Mode semantics during parallel result collection

For `n_jobs > 1`, tasks may finish in any order, but final result retrieval is performed in original submission/input order. Exception ordering and the meaning of “first” are based on this ordered collection pass, not on wall-clock completion order.

#### Mode: `'ignore'`

**Returns:**
- A list with one entry per input item, preserving input order.
- Successful tasks contribute their returned values.
- Failed tasks contribute the exception object raised by result retrieval at the corresponding input position. With the process backend this may be a deserialized equivalent of the original exception, so equality/value behavior rather than object identity is the portable expectation.

Example contract: if the worker re-raises exception objects supplied in the input iterable, `'ignore'` returns those exception objects in their original positions alongside successful values.

#### Mode: `'immediate'`

**Raises:**
- Raises the first worker exception encountered during ordered result collection.
- “First” means the lowest-position submitted item whose collected result raises, not necessarily the task that failed earliest in real time.
- The raised exception is the underlying exception from that failed result retrieval, not an aggregate wrapper.

**Returns:**
- No result list is returned if such a failure is encountered.
- If no task fails, the normal ordered result list is returned.

#### Mode: `'deferred'`

**Raises:**
- Collection continues through all submitted futures before failure is reported.
- If one or more tasks failed, the call raises a plain `Exception` constructed with the collected worker exceptions as positional arguments: `Exception(*exceptions)`.
- The aggregate exception’s `.args` tuple contains only failed-task exceptions, ordered by original input/submission position among the failed items.

**Returns:**
- If any task failed, no partial result list is returned to the caller, even though successful results may have been collected internally.
- If no task fails, the normal ordered result list is returned.

### Component: Supporting constants

The accepted mode strings are also represented inside the package by the `ExceptionBehaviour` constant container:
- `ExceptionBehaviour.IGNORE = 'ignore'`
- `ExceptionBehaviour.IMMEDIATE = 'immediate'`
- `ExceptionBehaviour.DEFERRED = 'deferred'`

Public callers can pass the raw strings directly; the type or instantiability of the constant container is not part of the exception-handling contract.

## Bounded worker pools

`pqdm` exposes bounded worker pools as a public boolean switch on the existing thread and process entry points. In bounded mode, `pqdm` keeps the same mapping, progress, argument-passing, and exception behavior; it only selects a bounded executor implementation for runs that actually create a pool.

### Component: Public bounded switch on backend wrappers

#### Function: `pqdm.threads.pqdm`

**Import Path**: `from pqdm.threads import pqdm`

**Signature:**
```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Bounded executor selection:**
- `bounded=False` uses the standard `concurrent.futures.ThreadPoolExecutor`.
- `bounded=True` uses `bounded_pool_executor.BoundedThreadPoolExecutor`.

#### Function: `pqdm.processes.pqdm`

**Import Path**: `from pqdm.processes import pqdm`

**Signature:**
```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Bounded executor selection:**
- `bounded=False` uses the standard `concurrent.futures.ProcessPoolExecutor`.
- `bounded=True` uses `bounded_pool_executor.BoundedProcessPoolExecutor`.

**Parameters relevant to this ability:**
- `bounded`: defaults to `False`. When `True`, selects the bounded executor class for the chosen backend. `pqdm` itself does not define a separate semaphore or queue-limiting algorithm; bounded behavior is provided by the selected `bounded_pool_executor` executor.
- `n_jobs`: worker count. For pool-backed execution, it is used as the executor `max_workers` value.
- `**kwargs`: remains the same mixed options API as unbounded mode. Executor constructor options are forwarded to whichever executor class is selected, and non-executor options continue to be treated as progress-bar options. There is no separate bounded-only keyword API defined by `pqdm`.

**Returns:**
- A `list` of results in the original input order.
- With `exception_behaviour='ignore'`, worker exception objects occupy their corresponding result positions, matching the normal unbounded behavior.

**Raises:**
- With `exception_behaviour='immediate'`, raises the first worker exception encountered during ordered result collection.
- With `exception_behaviour='deferred'`, raises a plain `Exception(*exceptions)` after collecting all worker failures.

### Component: Caller-visible invariants in bounded mode

`bounded=True` is intentionally a pool-selection option, not a new execution mode. For both public imports above, bounded and unbounded calls share these contracts:

- Result ordering is still based on input/submission order, not worker completion order.
- `argument_type=None` passes each item directly as `function(item)`.
- `argument_type='args'` unpacks each item as positional arguments.
- `argument_type='kwargs'` unpacks each item as keyword arguments.
- `exception_behaviour` accepts the same exact mode strings: `'ignore'`, `'immediate'`, and `'deferred'`.
- Progress-related keyword arguments such as `desc`, `unit`, or `file` are handled through the same `tqdm` option path as in unbounded execution.

### Component: Single-worker edge case

When `n_jobs == 1`, `pqdm` uses its single-worker path rather than constructing a thread or process pool. The `bounded` argument is still accepted for API consistency, but it has no operational effect in this case because no bounded or unbounded executor is created.

### Usage

```python
from pqdm.threads import pqdm
# or: from pqdm.processes import pqdm

results = pqdm(items, work, n_jobs=4, bounded=True)
```

Use `bounded=True` when you want the selected backend to rely on the `bounded_pool_executor` implementation while preserving the standard `pqdm(...)` calling convention and result contract.

## Notebook-aware progress display

`pqdm` automatically adapts progress rendering to notebook-style environments while keeping the same thread and process APIs. Notebook awareness changes only which `tqdm` implementation is used for display; task submission, result ordering, exception behavior, argument passing, and keyword routing remain the same as in the other execution modes.

### Component: Public APIs that inherit notebook rendering

**Import Paths:**
- `from pqdm.threads import pqdm`
- `from pqdm.processes import pqdm`

#### Functions: `pqdm.threads.pqdm` and `pqdm.processes.pqdm`

**Shared signature:**
```python
def pqdm(
    array: Iterable[Any],
    function: Callable[[Any], Any],
    n_jobs: int,
    argument_type: Optional[Union[Literal['kwargs'], Literal['args']]] = None,
    bounded: bool = False,
    exception_behaviour: Union[Literal['ignore'], Literal['immediate'], Literal['deferred']] = 'ignore',
    **kwargs
)
```

**Notebook-specific behavior:**
- There is no public notebook flag and no separate notebook entry point. Both backend functions automatically use the progress implementation selected by the shared execution layer.
- Extra `**kwargs` are still split in the normal way: executor-constructor options go to the selected executor, and remaining options such as `desc`, `unit`, or `file` are passed to whichever `tqdm` callable was selected.
- Notebook detection does not change accepted parameter names, return values, exception modes, bounded-executor behavior, or argument-passing semantics.

### Component: Detection rule

The shared progress layer detects a notebook-like IPython environment using the current IPython shell class name:

- If `get_ipython().__class__.__name__` is exactly `'ZMQInteractiveShell'`, the environment is treated as notebook-style and progress bars use `tqdm.notebook.tqdm`.
- If the shell class name is exactly `'TerminalInteractiveShell'`, the environment is treated as non-notebook and progress bars use `tqdm.tqdm`.
- Any other shell class name is treated as non-notebook.
- If `get_ipython` is not available and resolving it raises `NameError`, the environment is treated as non-notebook.

This rule is intentionally shell-name based. In particular, there is no special positive case for `jupyter console` beyond the class-name rule above.

### Component: Selection timing and scope

The progress implementation is selected once when the shared base execution module is imported. That import-time decision chooses between the actual public tqdm callables `tqdm.notebook.tqdm` and `tqdm.tqdm`, then later `pqdm(...)` calls reuse the already-selected callable. The environment is not re-detected for every submitted item, progress bar, or public API call; if the surrounding shell state changes after import, the selected progress implementation remains unchanged until the module is reloaded or imported fresh in a new interpreter state.

Every progress loop in the library uses this same selected callable:

- the single-worker fallback used when `n_jobs == 1`;
- the submission progress loop in parallel execution;
- the worker-completion progress loop;
- the result-collection progress loop.

As a result, notebook-aware rendering applies uniformly to both `pqdm.threads.pqdm` and `pqdm.processes.pqdm`, and to both sequential and parallel execution paths. The only observable difference from terminal mode is the progress-bar backend that receives the already-routed tqdm options.

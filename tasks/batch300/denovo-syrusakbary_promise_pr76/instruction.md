Implement the Python repository from scratch in `/workspace/promise` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`promise` is a Python library that brings Promises/A+-style asynchronous composition to Python code. Its core interface is the `Promise` class, which lets applications represent work that will complete later, chain follow-up steps with `then`/`catch`, propagate failures through the chain, and synchronously wait for settled results when needed. The package is designed as a reusable library rather than a standalone service or CLI.

Beyond basic promise creation and chaining, the repository extends the JavaScript-style promise model to fit Python runtimes. Promise instances can adopt other promise-like values, wrap `asyncio` coroutines and Future-like objects, and expose themselves as awaitable/future-backed objects for integration with Python async code. Callback execution is coordinated through an internal async dispatcher and a pluggable scheduler layer, with built-in immediate, thread, gevent, and asyncio schedulers.

Major workflows in the package include:
- **Promise-based async composition**: create, resolve, reject, chain, and aggregate asynchronous values with `Promise`, `Promise.all`, and dictionary aggregation.
- **Python interop**: convert coroutines, futures, and regular callables into promise-driven workflows via casting, awaiting, and `promisify` helpers.
- **Execution scheduling**: control how promise callbacks are dispatched and waited on through the scheduler abstraction.
- **Batched key loading**: use `DataLoader` to coalesce many per-key loads into batched fetches with optional caching, priming, and invalidation.

In practice, users primarily interact with this repository through its Python API: importing `Promise` for async control flow, selecting a scheduler when integration requires it, and using `DataLoader` when request-scoped batching and cache-aware loading are needed.

## Promise creation and resolution

This ability covers the public `Promise` lifecycle: constructing a pending promise, settling it through executor callbacks or explicit helpers, reading its settled state, and normalizing values, futures, and collections into promises.

### Component: Public entry points and core lifecycle

**Import Path**: primary public form `from promise import Promise`; secondary module form `from promise.promise import Promise` is also supported.

#### Class: `promise.promise.Promise`

```python
class Promise(Generic[T]):
    def __init__(self, executor: Optional[Callable[[Callable[[T], None], Callable[[Exception], None]], None]] = None, scheduler: Any = None) -> None: ...
```

`Promise` starts pending unless an executor settles it immediately. The effective scheduler is exposed by `promise.scheduler` and must be `self._scheduler or default_scheduler`, so changing the global default later affects promises that were created without an explicit scheduler.

#### Construction and direct settlement

```python
def Promise.__init__(self, executor=None, scheduler=None) -> None: ...
def do_resolve(self, value: T) -> None: ...
def do_reject(self, reason: Exception, synchronous: bool = False, traceback: Optional[TracebackType] = None) -> None: ...
def fulfill(self, value: T) -> None: ...
```

- `promise.promise.Promise.__init__` calls `executor(resolve, reject)` synchronously when `executor` is not `None`.
- The executor receives `resolve(value)` and `reject(reason, traceback=None)` callbacks. These correspond to the internal names `promise.promise.Promise._resolve_from_executor.resolve` and `promise.promise.Promise._resolve_from_executor.reject`; they are callback roles, not separately importable public functions.
- `resolve(value)` fulfills with plain values, rejects self-resolution with `TypeError("Promise is self")`, and adopts existing promises/coroutines/future-like objects using the same conversion rules as `Promise.resolve`.
- `reject(reason, traceback=None)` rejects with an `Exception` instance and preserves the optional traceback for later re-raise by `get()`.
- If the executor itself raises, the new promise is rejected with that exception and its traceback.
- `do_resolve` and `fulfill` are instance aliases for direct resolution; `do_reject` is the direct rejection alias and follows the same validation as `promise.promise.Promise._reject_callback`.

```python
def Promise._reject_callback(self, reason: Exception, synchronous: bool = False, traceback: Optional[TracebackType] = None) -> None: ...
```

`promise.promise.Promise._reject_callback` requires `reason` to be an `Exception`; non-exception rejection reasons raise `AssertionError` with the exact message `A promise was rejected with a non-error: {reason}`. Once callbacks have been attached and settlement has occurred, those callbacks must not be invoked again by later settlement attempts.

### Component: State inspection, retrieval, and representation

```python
@property
def is_pending(self) -> bool: ...
@property
def is_fulfilled(self) -> bool: ...
@property
def is_rejected(self) -> bool: ...
@property
def value(self) -> Any: ...
@property
def reason(self) -> Any: ...
```

`promise.promise.Promise.is_pending`, `promise.promise.Promise.is_fulfilled`, and `promise.promise.Promise.is_rejected` inspect the canonical followed target, including promises that adopted another promise. `value` and `reason` are properties over the same target settled value: for fulfilled promises they expose the fulfillment value; for rejected promises they expose the rejection exception. They do not themselves wait for pending promises.

```python
@classmethod
def Promise.wait(cls, promise: "Promise", timeout: Optional[float] = None) -> None: ...
def Promise._wait(self, timeout: Optional[float] = None) -> None: ...
def Promise.get(self, timeout: Optional[float] = None) -> T: ...
```

- `promise.promise.Promise.wait` blocks until the supplied promise settles and returns `None`.
- `promise.promise.Promise._wait` is the instance wrapper for `Promise.wait(self, timeout)`.
- `promise.promise.Promise.get` waits first, then returns the fulfillment value or re-raises the rejection exception with its stored traceback. It does not impose an additional default timeout; with the repository default `DEFAULT_TIMEOUT = None`, `timeout=None` is forwarded as `None`. Scheduler timeout behavior is backend-defined; built-in event-based schedulers raise `Exception("Timeout")` when their timeout expires.
- Waiting may drain queued promise work before delegating to the scheduler, so nested `get()`/`_wait()` calls inside promise callbacks can complete without deadlocking.

`repr(promise)` has exact observable formats:

- pending: `<Promise at {hex(id(self))} pending>`
- fulfilled: `<Promise at {hex(id(self))} fulfilled with {repr(value)}>`
- rejected: `<Promise at {hex(id(self))} rejected with {repr(error)}>`
- following another promise: `<Promise at {hex(id(self))} following {repr(target)}>`

### Component: Factory and conversion helpers

```python
@classmethod
def Promise.resolve(cls, obj: T) -> "Promise[T]": ...
@classmethod
def Promise.reject(cls, reason: Exception) -> "Promise": ...
@classmethod
def Promise.is_thenable(cls, obj: Any) -> bool: ...
```

- `promise.promise.Promise.resolve(obj)` returns `obj` unchanged when `obj` is already a base `Promise`. For subclasses, resolving an existing promise returns an instance of the subclass that follows the original promise and preserves the source scheduler behavior.
- For non-thenable values, `resolve` returns an already-fulfilled promise containing the exact object.
- Thenable conversion covers `Promise` instances, coroutine objects, and future-like objects whose class has a callable `add_done_callback`. A custom object that only defines `.then(...)` is **not** thenable here, so `Promise.resolve(fake_then_object)` fulfills with that object as a plain value.
- Future/coroutine conversion returns a pending promise until the future completes; successful `future.result()` fulfills, while exceptions reject.
- `promise.promise.Promise.reject(reason)` returns a newly rejected promise and uses the same `Exception` validation as direct rejection.
- Class aliases are part of the public contract: `Promise.cast = Promise.resolve`, `Promise.fulfilled = Promise.cast`, and `Promise.rejected = Promise.reject`.

### Component: Future and awaitable access

```python
@property
def Promise.future(self): ...
def Promise.__iter__(self): ...
Promise.__await__ = Promise.__iter__
```

`promise.promise.Promise.future` exposes an await-compatible future object. It is cached per promise; if the promise was created by adopting an existing future/coroutine, the original adopted future is reused. Fulfillment sets the future result and rejection sets the future exception. Promise instances are awaitable through `__await__`/`__iter__`, which follow the target promise and ultimately return the same value as `get()` or raise the same rejection.

### Component: Collection and mapping factories

```python
@classmethod
def Promise.all(cls, promises: Any) -> "Promise[List[Any]]": ...
@classmethod
def Promise.for_dict(cls, m: Mapping[Any, Any]) -> "Promise[Mapping[Any, Any]]": ...
```

- `promise.promise.Promise.all(promises)` aggregates an iterable of values/promises into one promise for a list of resolved values, preserving input order. Plain values are accepted, an empty iterable resolves to `[]`, and the first rejection rejects the aggregate.
- Invalid non-iterable input rejects the returned promise rather than raising synchronously. For `None`, `get()` raises an exception whose string is exactly `PromiseList requires an iterable. Received None.`
- `promise.promise.Promise.for_dict(m)` resolves `m.values()` with `Promise.all` and rebuilds `type(m)(zip(m.keys(), resolved_values))`. Empty mappings resolve immediately to an empty instance of the same mapping type. The package-level alias `promise_for_dict` points to this class method.

### Component: Related helpers exposed on the same class

These helpers live on `promise.promise.Promise` and participate in creation/resolution workflows, though their detailed chaining semantics are covered by later abilities.

```python
def Promise.then(self, did_fulfill=None, did_reject=None) -> "Promise": ...
def Promise.catch(self, on_rejection) -> "Promise": ...
def Promise.done(self, did_fulfill=None, did_reject=None) -> None: ...
def Promise.done_all(self, handlers=None) -> None: ...
def Promise.then_all(self, handlers=None) -> List["Promise"]: ...
@classmethod
def Promise.promisify(cls, f): ...
@classmethod
def Promise.safe(cls, fn): ...
```

- `promise.promise.Promise.then` returns a new promise for the selected handler result; non-callable handlers are ignored/pass-through.
- `promise.promise.Promise.catch(on_rejection)` is `then(None, on_rejection)`.
- `promise.promise.Promise.done` attaches terminal handlers and returns `None`.
- `promise.promise.Promise.done_all(handlers=None)` returns `None`; if `handlers` is falsy it does nothing. Each list entry may be a callable success handler, a `(success, failure)` tuple, or a dict with `"success"` and/or `"failure"` keys.
- `promise.promise.Promise.then_all(handlers=None)` accepts the same entry shapes and returns the list of promises produced by `then`; if `handlers` is falsy it returns `[]`.
- `promise.promise.Promise.promisify(f)` returns a wrapper that creates a promise for `f(*args, **kwargs)`. For non-callables it warns with `Promise.promisify is now a function decorator, please use Promise.resolve instead.` and returns `Promise.resolve(f)`. The package-level `promisify` is this method.
- `promise.promise.Promise.safe(fn)` returns a wrapper that schedules `fn(*args, **kwargs)` from a cached resolved promise and always returns a `Promise`.

For name compatibility, the fully qualified lifecycle symbols are: `promise.promise.Promise`, `promise.promise.Promise.__init__`, `promise.promise.Promise._reject_callback`, `promise.promise.Promise._wait`, `promise.promise.Promise.all`, `promise.promise.Promise.catch`, `promise.promise.Promise.done`, `promise.promise.Promise.done_all`, `promise.promise.Promise.for_dict`, `promise.promise.Promise.future`, `promise.promise.Promise.get`, `promise.promise.Promise.is_fulfilled`, `promise.promise.Promise.is_pending`, `promise.promise.Promise.is_rejected`, `promise.promise.Promise.is_thenable`, `promise.promise.Promise.promisify`, `promise.promise.Promise.reject`, `promise.promise.Promise.resolve`, `promise.promise.Promise.safe`, `promise.promise.Promise.then`, `promise.promise.Promise.then_all`, and `promise.promise.Promise.wait`; the executor callback roles are `promise.promise.Promise._resolve_from_executor.resolve` and `promise.promise.Promise._resolve_from_executor.reject`.

## Promise chaining and error propagation

This ability covers composing `Promise` workflows after creation: attaching fulfillment and rejection handlers, recovering from failures, propagating returned promises or exceptions through chains, and terminating a branch when unhandled errors should be surfaced instead of represented as another rejected promise.

### Component: Public chaining API on `Promise`

**Import Path:** `from promise import Promise`

#### Class: `Promise`

The package-level `Promise` export is the public class used for chaining. The relevant instance methods are `then`, `catch`, `done`, `done_all`, and `then_all`.

##### `Promise.then`

**Signature:**
```python
def then(self, did_fulfill=None, did_reject=None) -> Promise: ...
```

**Parameters:**
- `did_fulfill`: optional callable invoked with the fulfillment value.
- `did_reject`: optional callable invoked with the rejection exception.

**Returns:**
- A new chained promise. The returned promise is an instance of `self.__class__`, so subclasses preserve their type across `.then(...)` chains.

**Notes (Logic & Behavior):**
- Both handler arguments are optional; `p.then()` is valid.
- Only the handler matching the source promise state is considered: fulfilled promises use `did_fulfill`, rejected promises use `did_reject`.
- Non-callable handlers are ignored. For fulfillment, the child promise fulfills with the original value unchanged. For rejection, the child promise rejects with the original exception unchanged. This includes non-callable values such as `None`, `False`, numbers, dicts, and lists.
- A promise settles once for purposes of handler delivery: a registered handler is not called more than once, and later settlement attempts do not trigger that handler again.
- Multiple `.then(...)` calls may be attached to the same promise. Their callbacks run in registration order for the same settlement.
- Handler execution is mediated by the library’s async dispatcher and the active scheduler rather than by direct recursive handler calls. With the default immediate scheduler, already-settled top-level chains may complete during the scheduling turn, but callbacks created from inside an active promise callback are deferred until after the current callback returns.
- If the selected handler returns a plain value, the returned promise fulfills with that value.
- If the selected handler returns a promise, future-like object, or coroutine recognized by this library’s conversion rules, the returned promise adopts that object’s eventual fulfillment or rejection. A plain object that merely defines `.then(...)` is not treated as thenable by this repository’s conversion contract.
- If the selected handler raises an exception, the returned promise rejects with that same exception, preserving traceback information so a later `get()` re-raises from the original failure location.
- If a chain attempts to resolve a promise with itself, it rejects with `TypeError("Promise is self")`.

##### `Promise.catch`

**Signature:**
```python
def catch(self, on_rejection) -> Promise: ...
```

**Parameters:**
- `on_rejection`: rejection handler callable, or any non-callable value to be ignored by normal `.then(...)` pass-through rules.

**Returns:**
- A new chained promise, with the same propagation and subclass-preserving behavior as `.then(...)`.

**Notes:**
- `catch(on_rejection)` is exactly the rejection-only form of `then(None, on_rejection)`.
- Returning a value from `on_rejection` converts the rejection into a fulfilled child promise. Returning a recognized async value makes the child follow that value. Raising from `on_rejection` keeps the child rejected with the raised exception.

##### `Promise.done`

**Signature:**
```python
def done(self, did_fulfill=None, did_reject=None) -> None: ...
```

**Parameters:**
- `did_fulfill`: optional fulfillment handler.
- `did_reject`: optional rejection handler.

**Returns:**
- `None`.

**Notes (Logic & Behavior):**
- `done` attaches a terminal branch with the same handler selection, pass-through, promise adoption, and exception propagation rules as `then`, but it does not return the child promise.
- `done` itself does not synchronously raise a rejection to the caller. If the terminal branch rejects without recovery, the error is scheduled for fatal rethrow through the promise dispatcher/scheduler after settlement.
- Multiple `done` handlers can be attached to the same promise, and all matching handlers are invoked on settlement.

### Component: Multi-handler convenience methods

These helpers attach several independent terminal or non-terminal branches to the same source promise. They accept the same handler semantics as `then` and `done` for each entry.

##### `Promise.done_all`

**Signature:**
```python
def done_all(self, handlers=None) -> None: ...
```

**Parameters:**
- `handlers`: optional iterable of handler entries. Falsy values such as `None` mean “attach nothing”.

**Returns:**
- `None`.

**Accepted handler entry shapes:**
- A callable: used as the success handler, equivalent to `self.done(handler)`.
- A 2-item tuple `(success, failure)`: equivalent to `self.done(success, failure)`; either position may be `None`.
- A dict using the exact keys `"success"` and `"failure"`: equivalent to `self.done(handler.get("success"), handler.get("failure"))`; missing keys behave as `None`.

##### `Promise.then_all`

**Signature:**
```python
def then_all(self, handlers=None) -> list[Promise]: ...
```

**Parameters:**
- `handlers`: optional iterable of handler entries using the same callable, tuple, and dict shapes as `done_all`.

**Returns:**
- If `handlers` is falsy, returns `[]`.
- Otherwise returns a list containing the promise returned by each corresponding `self.then(...)` call, in the same order as the handler entries.

**Notes:**
- Each returned promise is an independent branch from the original source promise, not a chain from the previous handler entry.
- Tuple and dict entries use exactly the same success/failure interpretation as `done_all`, including dict keys `"success"` and `"failure"`.

### Component: Observable propagation invariants

Chaining relies on internal settlement helpers and the async dispatcher, but those internals are not separate public import targets for this ability. A compatible implementation must preserve these externally visible invariants:

- Fulfillment values and rejection exceptions pass through unchanged when the matching handler is absent or non-callable.
- Returning a recognized promise/future/coroutine from a handler makes the child promise follow it, including nested promise chains.
- Handler exceptions reject the child promise with the original exception and traceback.
- Rejection reasons are expected to be `Exception` instances; non-`Exception` rejection attempts fail with the assertion message `A promise was rejected with a non-error: {reason}`.
- Terminal errors from `done` are surfaced by scheduler-driven fatal rethrow, while ordinary `then` and `catch` failures remain represented as rejected promises until observed with normal promise APIs such as `get()`.

## Thenable and future interop

This ability covers how the library normalizes Python async representations into `Promise` objects and exposes promises back to async code. The public workflow is through `Promise.resolve`/`Promise.cast`/`Promise.fulfilled`, `is_thenable`, the `Promise.future` bridge, and the promise await protocol.

### Component: Public interop entry points

**Import Path:** `from promise import Promise, is_thenable`
`promise.__init__` re-exports both names. `is_thenable` is the package-level alias of `Promise.is_thenable`.

#### Class method: `Promise.resolve`

**Signature:**
```python
@classmethod
def resolve(cls, obj): ...
```

**Aliases:**
```python
Promise.cast = Promise.resolve
Promise.fulfilled = Promise.cast
```

**Returns:**
- A `Promise` or subclass instance representing `obj`.
- For the base `Promise` class, resolving an existing `Promise` returns that same object.
- For a `Promise` subclass, resolving an existing base promise returns an instance of the subclass that follows the original promise and preserves the original promise scheduler.

**Notes (Logic & Behavior):**
- Plain non-thenable values become already-fulfilled promises whose `.get()` returns the original value.
- Objects that only define a `.then(...)` method are not adopted by this implementation. `Promise.resolve(obj_with_only_then)` fulfills with that object as a normal value and must not call its `.then` method.
- Existing promises, coroutine objects, and future-like objects are adopted so normal `get()`, `then`, state properties, and rejection behavior match native promises.

#### Class method / function: `Promise.is_thenable` and `is_thenable`

**Signature:**
```python
@classmethod
def is_thenable(cls, obj) -> bool: ...

def is_thenable(obj) -> bool: ...  # package-level alias
```

**Behavior:**
- Returns `False` for `None` and common built-in scalar/container value types, including integers, strings/text/bytes, `bool`, `float`, `complex`, `tuple`, `list`, and `dict`.
- Returns `True` for `Promise` instances/subclasses.
- Returns `True` for coroutine objects recognized by Python coroutine inspection.
- Returns `True` for future-like objects when the object’s class exposes a callable `add_done_callback` attribute.
- A `.then` attribute alone does not make an object thenable.

### Component: Adoption rules for futures and coroutines

Coroutine objects are accepted by `Promise.resolve` and converted through asyncio into a future-backed promise. Awaiting or getting the resulting promise yields the coroutine’s return value, and coroutine exceptions reject the promise.

Future-like objects are recognized by the class-level `add_done_callback` rule above and are expected to support `done()` and `result()` during adoption.

**Future-like settlement contract:**
- If the future-like object is already done, the promise processes it immediately.
- Otherwise, the promise registers a done callback with `add_done_callback`.
- On success, `future.result()` supplies the fulfillment value.
- If `future.result()` raises an exception, the promise is rejected with that exception; later `promise.get()` re-raises it and `await promise` raises it through the awaitable future path.
- For a `concurrent.futures.Future` or `asyncio.Future`, resolving the future with `set_result(value)` fulfills the promise with `value`; resolving it with `set_exception(error)` rejects the promise with `error`.

`promise.promise.Promise._try_convert_to_promise.executor` is the internal nested callback used by the conversion path for future-like inputs. It is not a supported standalone import path or public API; the supported contract is the observable adoption behavior described above.

### Component: Future bridge and await protocol

**Import Path:** `from promise import Promise`

#### Property: `Promise.future`

**Signature:**
```python
@property
def future(self): ...
```

**Returns:**
- An asyncio-style `Future` object associated with the promise.

**Notes (Logic & Behavior):**
- The property is lazy and cached for ordinary promises: the first access creates a future and wires promise fulfillment to `set_result` and rejection to `set_exception`; repeated access returns the same future object.
- For promises created by adopting an existing future-like object, `promise.future` returns that same adopted future object rather than creating a wrapper.
- For promises created from coroutine objects, `promise.future` returns the asyncio future/task produced for that coroutine.

#### Await protocol: `Promise.__iter__` and `Promise.__await__`

**Signature:**
```python
def __iter__(self): ...
__await__ = __iter__
```

**Behavior:**
- Promise instances support both `await promise` and legacy generator-based `yield from promise`.
- Awaiting a fulfilled promise produces its fulfillment value; for example, `await Promise.resolve(True)` and `yield from Promise.resolve(True)` both produce `True`.
- Awaiting a promise created from a coroutine or future-like object produces that object’s final result.
- If the promise is rejected, awaiting follows the same rejection as the future bridge and raises the rejection exception.

## Function-to-promise adapters

This ability turns ordinary Python callables into `Promise`-returning entry points. `Promise.promisify` wraps one callable invocation in a new promise, while `Promise.safe` defers a callable into the normal promise job cycle so its result, returned promise-like values, and exceptions follow standard promise chaining rules.

### Component: Public imports and package exports

**Import Path:** `from promise import Promise, promisify`

`promise.__init__` re-exports both `Promise` and `promisify`. The package-level `promisify` is the same callable as `Promise.promisify` / `promise.promise.Promise.promisify`, not a separate implementation. The module `promise.promise` also defines the same aliases for internal/direct module users.

### Component: `Promise.promisify` wrappers

**Import Path:** `from promise import Promise, promisify`

#### Class method: `Promise.promisify`

**Signature:**
```python
@classmethod
def promisify(cls, f): ...
```

**Parameters:**
- `f`: normally a callable to wrap. A non-callable is still accepted for backward compatibility.

**Returns:**
- If `f` is callable: a `functools.wraps(f)`-decorated wrapper function. Calling that wrapper with `*args` and `**kwargs` returns an instance of `cls`.
- If `f` is not callable: returns `cls.resolve(f)` immediately, after emitting a `DeprecationWarning`.

**Warning contract for non-callables:**
- Category: `DeprecationWarning`.
- Exact message: `Promise.promisify is now a function decorator, please use Promise.resolve instead.`

**Notes (Logic & Behavior):**
- The wrapper calls the original function as `f(*args, **kwargs)` as part of constructing the returned promise. The function result is resolved through the normal promise resolution path, so returned `Promise` instances, futures, and coroutines are adopted rather than stored as opaque plain values.
- If `f(*args, **kwargs)` raises, the exception does not escape synchronously from the wrapper call; the returned promise is rejected with that exception and `get()` re-raises it under the normal rejection rules.
- The wrapper preserves function metadata such as `__name__` and docstring through `functools.wraps`.
- Internal compatibility note: `promise.promise.Promise.promisify.wrapper.executor` is the qualified name associated with the nested executor used by the wrapper, but it is not a standalone public module or importable API. Its required observable behavior is fully covered by the wrapper contract above.

### Component: `Promise.safe` deferred adapters

**Import Path:** `from promise import Promise`

#### Class method: `Promise.safe`

**Signature:**
```python
@classmethod
def safe(cls, fn): ...
```

**Parameters:**
- `fn`: callable to defer. It can be passed directly as `Promise.safe(fn)` or used as a decorator with `@Promise.safe`.

**Returns:**
- A `functools.wraps(fn)`-decorated wrapper function. Calling the wrapper returns a `Promise` immediately.

**Notes (Logic & Behavior):**
- Calling the wrapper does not execute `fn` inline. Execution is scheduled by chaining from a cached already-resolved seed promise, so `fn(*args, **kwargs)` runs as a promise callback in the library’s normal async/job-cycle machinery.
- The cached seed promise is stored on the class-level `_safe_resolved_promise` attribute and reused by later safe wrappers for that class. When first initialized, the seed is created with the base `Promise.resolve(None)` implementation; subclasses still access it through `cls._safe_resolved_promise`.
- Because `safe` delegates execution to `.then(...)`, it inherits the standard chaining semantics: a plain return value fulfills the returned promise, a returned promise-like value is followed/adopted, and a raised exception rejects the returned promise instead of escaping synchronously from the wrapper call.
- This deferred timing is important for workflows such as batched loading: work scheduled with `safe` runs after the current promise turn rather than during the caller’s stack frame.

### Component: Cross-feature interactions

Both adapters rely on the core `Promise` lifecycle and chaining behavior documented elsewhere. `promisify` uses promise construction and resolution so callable returns are normalized exactly like executor `resolve(...)` values. `safe` relies on `then` scheduling, exception-to-rejection conversion, and returned-promise adoption; it should not implement a separate callback or error-propagation model.

## Collection aggregation

Collection aggregation turns a group of promise-aware values into one aggregate `Promise`: sequence-style inputs resolve to ordered lists, and mapping inputs resolve to mappings with the same keys and resolved values.

### Component: Public aggregation entry points

**Import Path:** `from promise import Promise`

#### `Promise.all`

**Signature:**
```python
@classmethod
def all(cls, promises) -> Promise: ...
```

`Promise.all(promises)` returns an aggregate promise with the same effective behavior as constructing `promise.promise_list.PromiseList(promises, promise_class=cls)` and reading its `.promise` attribute. The returned promise is an instance of `cls`, so `Promise` subclasses preserve their type through list aggregation.

**Behavior contract:**
- `promises` is normally a sized iterable collection of plain values and values considered thenable by this repository’s `Promise.is_thenable` rules. A generic object with only a `.then(...)` method is not thenable unless it also satisfies those rules.
- Plain values are copied into the output list as fulfilled values.
- Promise, coroutine, and Future-like inputs are adopted through `cls`’s conversion logic, not hardcoded to the base `Promise` class.
- The fulfilled result is a list in input position order, regardless of the order in which individual child promises settle.
- An empty collection returns a promise already fulfilled with `[]`.
- If any child rejects, the aggregate rejects with the first rejection that is observed; later child fulfillments or rejections do not change the settled aggregate. For already-rejected entries encountered while scanning the input, input order determines which rejection is observed first.
- If the input itself is a pending repository-thenable that later fulfills to a supported collection, aggregation proceeds over that collection; direct concrete collections are the primary supported input form.

#### `Promise.for_dict` and `promise_for_dict`

**Import Path:** `from promise import Promise, promise_for_dict`

**Signature:**
```python
@classmethod
def for_dict(cls, m): ...
```

`Promise.for_dict(m)` converts a mapping’s values through list aggregation and returns a promise for a mapping of resolved values. The package-level `promise_for_dict` export is the same public operation bound for the base `Promise` class; it is not a separate implementation.

**Behavior contract:**
- `m` must provide `keys()` and `values()` and must be compatible with constructor-based rebuilding.
- For an empty mapping, the result is `cls.resolve(type(m)())`.
- For a non-empty mapping, values are aggregated with `cls.all(m.values())`, then rebuilt as `type(m)(zip(m.keys(), resolved_values))`.
- Key/value pairing follows the original iteration order of `m.keys()` and `m.values()`.
- Rejection, thenable adoption, ordering, and subclass behavior are inherited from `cls.all(...)`.

### Component: Directly constructible list aggregator

**Import Path:** `from promise.promise_list import PromiseList`

#### Class: `promise.promise_list.PromiseList`

**Signature:**
```python
class PromiseList(object):
    promise: Promise

    def __init__(self, values, promise_class) -> None: ...
    def __len__(self) -> int: ...
```

`promise.promise_list.PromiseList` is the directly importable aggregator class behind list aggregation. Direct callers obtain the aggregate promise from the public `.promise` attribute; construction itself returns the `PromiseList` wrapper, not the aggregate value.

#### `promise.promise_list.PromiseList.__init__`

**Signature:**
```python
def __init__(self, values, promise_class) -> None: ...
```

**Parameters:**
- `values`: a sized iterable collection of values/promises, or a pending repository-thenable that fulfills to such a collection.
- `promise_class`: the `Promise` class used to create `.promise` and to decide/adopt thenable child values. This parameter is part of the subclass-compatibility contract.

**Observable attributes and methods:**
- `.promise`: the aggregate promise created as `promise_class()`. It fulfills with the ordered list of resolved values or rejects with the first observed child rejection/error.
- `__len__(self) -> int`: returns the tracked input length. It is `0` before a deferred outer collection has been initialized and for empty inputs; after a concrete non-empty collection is accepted, it reflects that collection’s length.

**Settlement and error behavior:**
- Empty `values` fulfill `.promise` with `[]` during construction.
- A non-iterable input that fails the iterable check does not raise synchronously from `promise.promise_list.PromiseList.__init__`; instead `.promise` is rejected. Waiting on or getting the promise raises an `Exception` with the exact message:
  ```text
  PromiseList requires an iterable. Received None.
  ```
  In general the message is `PromiseList requires an iterable. Received {repr(values)}.`
- For valid non-empty collections, the aggregate remains pending until all pending child promises fulfill or one child rejects.
- Once `.promise` settles, the `PromiseList` is complete: later results from remaining children must be ignored and must not alter the aggregate’s fulfilled value or rejection reason.
- The fulfilled list preserves input positions, not completion order.

**Notes:**
- The class is public enough to be imported as `from promise.promise_list import PromiseList`, but callers should treat `.promise`, construction parameters, and `len(...)` as the relevant surface. Internal tracking fields are not part of the public contract.

## Async scheduling and queue draining

This ability covers the dispatcher that runs promise callbacks, drains queued work in promise-job order, and bridges asynchronous promise settlement to blocking callers. The central type is `promise.async_.Async`; normal users usually reach it through `Promise.wait(...)`, `Promise.get(...)`, or the shared `async_instance` export.

### Component: Dispatcher surface and shared instance

#### Class: `promise.async_.Async`

**Import Path**: `from promise.async_ import Async`

**Signature:**
```python
class Async(threading.local):
    def __init__(self, trampoline_enabled: bool = True) -> None: ...
```

`promise.async_.Async` is a thread-local dispatcher. Each thread has its own queue/tick state. Construction initializes these observable attributes:

- `is_tick_used = False`: whether a queue-drain tick is currently scheduled or active.
- `have_drained_queues = False`: becomes true after a full drain path resets the tick and reaches late-work draining.
- `trampoline_enabled = trampoline_enabled`: when true, work is queued and drained by the dispatcher; when false, work is handed directly to the provided scheduler.
- `normal_queue`: a `collections.deque` for immediate promise jobs and callables.
- `late_queue`: a `collections.deque` for deferred jobs that run after normal work.

**Shared runtime instance:**

**Import Path**: `from promise import async_instance`

The package exports a singleton dispatcher instance named `async_instance`. It is the runtime dispatcher used by `Promise.wait`, promise callback scheduling, final error surfacing, and DataLoader post-promise dispatch. Because the instance is an `Async` object, its thread-local fields such as `have_drained_queues` are observable through this export.

### Component: Queue state and draining contract

The dispatcher keeps normal work separate from late work. Normal work is drained first; late work is drained only after the normal-drain path resets the tick state. Items in the normal queue may be plain callables or `Promise` instances; queued promises are settled by invoking their `_settle_promises()` hook, while callables are called with no arguments.

Important state behavior:

- `enable_trampoline()` sets `trampoline_enabled` to `True`; `disable_trampoline()` sets it to `False`.
- `have_items_queued()` returns exactly `is_tick_used or have_drained_queues`. It is flag-based and does not inspect the current lengths of `normal_queue` or `late_queue`.
- Queueing a tick sets `is_tick_used = True` and schedules one drain through the scheduler only when no tick is already active; repeated queueing while `is_tick_used` is true does not schedule another drain.
- `reset()` exists and only sets `is_tick_used = False`.
- A full drain requires an active tick: calling the full drain entry point when `is_tick_used` is false raises `AssertionError`. During a full drain, normal work runs first, then `reset()` is applied, then `have_drained_queues` is set to `True`, then late work is drained.
- The re-entrant drain path used by waiting drains normal work only until the followed target promise settles or the normal queue becomes empty. If the queue becomes empty first, it performs the same reset/`have_drained_queues = True`/late-drain transition before returning to the blocking wait path. If the target settles before the queue is empty, it returns immediately without that reset/late-drain transition.
- Final deferred errors use `throw_later(reason, scheduler)` / `fatal_error`: they bypass the dispatcher queues and schedule a no-argument callable directly with `scheduler.call(...)`; that callable raises `reason` when executed.

When trampoline mode is disabled, invocation and promise-settlement scheduling do not use `normal_queue` or `late_queue`: callables are passed to the provided scheduler, and promise settlement is scheduled on the promise’s own scheduler.

### Component: Blocking until settlement

#### Method: `promise.async_.Async.wait`

**Import Path**: `from promise.async_ import Async`

**Signature:**
```python
def wait(self, promise: "Promise", timeout: Optional[float] = None) -> None: ...
```

**Parameters:**
- `promise`: the `Promise` object to wait for. It may be a promise that follows another target promise.
- `timeout`: passed unchanged to the target promise’s scheduler when scheduler-level blocking is required.

**Returns:** `None`.

**Raises:** `Async.wait` itself defines no timeout exception type; timeout and blocking errors come from `target.scheduler.wait(target, timeout)`. Direct calls to lower-level drain operations may raise `AssertionError` as described above.

**Behavior:**

1. If the passed `promise.is_pending` is already false, return immediately.
2. Compute `target = promise._target()` so scheduler-level waiting is performed against the canonical followed promise.
3. If `trampoline_enabled` is true and `is_tick_used` is true, drain queued normal work until `target` settles or the normal queue empties.
4. After that drain attempt, check the original `promise.is_pending` again. If it is no longer pending, return immediately.
5. If the promise is still pending, delegate to `target.scheduler.wait(target, timeout)`.
6. If `trampoline_enabled` is false, skip in-thread draining entirely and delegate directly to `target.scheduler.wait(target, timeout)` after the initial pending check and target resolution.

`promise.async_.Async.wait` is therefore only the queue-draining and delegation bridge. Retrieving a fulfillment value or re-raising a rejection is handled by the `Promise` APIs after waiting completes: `Promise.wait(promise, timeout=None)` delegates to `async_instance.wait(promise, timeout)`, `Promise._wait(timeout=None)` waits on `self`, and `Promise.get(timeout=None)` waits before returning or raising the settled result.

## Pluggable schedulers

`promise` supports swapping the backend that schedules promise jobs and performs blocking waits. Scheduler choice can be global through the package default, or local to a `Promise` / `DataLoader` instance that was constructed with an explicit scheduler.

### Component: Public scheduler entry points

**Import Path:** `from promise import get_default_scheduler, set_default_scheduler, ImmediateScheduler`
**Also valid:** `from promise.promise import get_default_scheduler, set_default_scheduler, Promise`

The top-level `promise` package re-exports `get_default_scheduler`, `set_default_scheduler`, and `ImmediateScheduler`. It does **not** re-export `ThreadScheduler`, `GeventScheduler`, or `AsyncioScheduler`; those scheduler classes must be imported from their own submodules.

#### `get_default_scheduler`

**Signature:**
```python
def get_default_scheduler() -> object: ...
```

**Returns:** the current module-global scheduler instance. The initial default is an `ImmediateScheduler()` instance.

#### `set_default_scheduler`

**Signature:**
```python
def set_default_scheduler(scheduler: object) -> None: ...
```

**Behavior:** replaces the module-global scheduler without type validation. A compatible scheduler should provide `call(fn)` and `wait(promise, timeout=None)` for normal promise execution. The internal non-trampoline delayed-invocation path also assumes a `call_later(delay, fn)` method; the built-in schedulers do not expose `call_later`, so custom schedulers need it only for that compatibility path.

### Component: Per-promise scheduler selection

**Import Path:** `from promise.promise import Promise`
**Also valid:** `from promise import Promise`

#### Class: `Promise`

**Relevant signature:**
```python
class Promise(Generic[T]):
    def __init__(self, executor=None, scheduler=None): ...

    @property
    def scheduler(self) -> object: ...

    @classmethod
    def wait(cls, promise, timeout=None) -> None: ...

    def _wait(self, timeout=None) -> None: ...
```

**Behavior:**
- `Promise.__init__(executor=None, scheduler=None)` stores the optional scheduler on that promise instance.
- `Promise.scheduler` returns the instance-specific scheduler when one was supplied; otherwise it returns the **current** global default at access time. Therefore changing the default can affect already-created promises whose `_scheduler` is unset, but it does not affect promises constructed with an explicit scheduler.
- `Promise.wait(promise, timeout=None)` delegates to the async dispatcher and returns `None`.
- `Promise._wait(timeout=None)` waits on `self` and returns `None`.
- Blocking retrieval through `Promise.get(timeout=None)` uses the same waiting path: queued work is drained first when possible, then the target promise’s `scheduler.wait(target, timeout)` performs the backend-specific wait.
- When a `Promise` subclass resolves/adopts an existing promise and returns a wrapper promise, the wrapper preserves the source promise’s scheduler.

### Component: Built-in scheduler classes

All built-in scheduler classes implement `call(fn)` and `wait(promise, timeout=None)`. Timeout failures for the immediate, thread, and gevent schedulers raise exactly `Exception("Timeout")`.

#### `ImmediateScheduler`

**Import Path:** `from promise.schedulers.immediate import ImmediateScheduler`
**Also valid:** `from promise import ImmediateScheduler`

**Signature:**
```python
class ImmediateScheduler(object):
    def call(self, fn) -> None: ...
    def wait(self, promise, timeout=None) -> None: ...
```

**Behavior:**
- `call(fn)` invokes `fn()` immediately in the current thread and swallows any exception raised by the callable.
- `wait(promise, timeout=None)` registers the same callback for fulfillment and rejection, waits on a `threading.Event`, returns `None` once the event is set, and raises `Exception("Timeout")` if the event is not set before the timeout expires.

#### `ThreadScheduler`

**Import Path:** `from promise.schedulers.thread import ThreadScheduler`

**Signature:**
```python
class ThreadScheduler(object):
    def call(self, fn) -> None: ...
    def wait(self, promise, timeout=None) -> None: ...
```

**Behavior:**
- `call(fn)` starts a new `threading.Thread` with `fn` as its target and returns immediately.
- `wait(promise, timeout=None)` uses a `threading.Event` with the same settlement callback registered for fulfillment and rejection. It returns `None` on settlement and raises `Exception("Timeout")` on timeout.

#### `GeventScheduler`

**Import Path:** `from promise.schedulers.gevent import GeventScheduler`

**Signature:**
```python
class GeventScheduler(object):
    def call(self, fn) -> None: ...
    def wait(self, promise, timeout=None) -> None: ...
```

**Behavior:**
- `call(fn)` schedules `fn` with `gevent.spawn(fn)`.
- `wait(promise, timeout=None)` waits on a `gevent.event.Event`, returns `None` when the promise settles, and raises `Exception("Timeout")` if the gevent wait reports a timeout.

#### `AsyncioScheduler`

**Import Path:** `from promise.schedulers.asyncio import AsyncioScheduler`

**Signature:**
```python
class AsyncioScheduler(object):
    def __init__(self, loop=None): ...
    def call(self, fn) -> None: ...
    def wait(self, promise, timeout=None) -> None: ...
```

**Parameters:**
- `loop`: optional asyncio event loop. If omitted, the scheduler stores `asyncio.get_event_loop()`.

**Behavior and limitation:**
- `call(fn)` schedules `fn` with `self.loop.call_soon(fn)`.
- `wait(promise, timeout=None)` creates an `asyncio.Event`, registers promise callbacks that set that event, and invokes `Event.wait()` without applying timeout logic. It does not run the loop or await the wait coroutine, so it should not be treated as a reliable synchronous blocking wait in the same sense as `ImmediateScheduler`, `ThreadScheduler`, or `GeventScheduler`.

### Component: DataLoader scheduler participation

**Import Path:** `from promise.dataloader import DataLoader`

#### Class: `DataLoader`

**Relevant signature:**
```python
class DataLoader(local):
    def __init__(
        self,
        batch_load_fn=None,
        batch=None,
        max_batch_size=None,
        cache=None,
        get_cache_key=None,
        cache_map=None,
        scheduler=None,
    ): ...
```

`DataLoader(..., scheduler=None)` stores the optional scheduler for deferred batch dispatch. In batched mode, dispatch is deferred until after the current promise job cycle; that deferred job uses the loader-specific scheduler when provided, otherwise it falls back to `get_default_scheduler()`. The deferral uses a thread-local cached resolved promise so batching timing remains per-thread, matching `DataLoader`’s thread-local queue/cache behavior.

## Batched data loading

`promise.dataloader.DataLoader` coalesces key-based `load()` calls into calls to one batch function, returning a base `Promise` for each key. Loads made in the same promise-job batching window share a batch; later loads, thread-isolated loads, or await-driven loads may dispatch separately.

### Component: Public `DataLoader` class

**Import Path:** `from promise.dataloader import DataLoader`

#### Class: `DataLoader`

**Signature:**
```python
class DataLoader(local):
    def __init__(
        self,
        batch_load_fn=None,
        batch=None,
        max_batch_size=None,
        cache=None,
        get_cache_key=None,
        cache_map=None,
        scheduler=None,
    ): ...
```

**Constructor parameters and defaults:**
- `batch_load_fn`: callable receiving a list of keys. It must return a `Promise` resolving to a sized, iterable collection of per-key results.
- `batch`: optional override for class default `DataLoader.batch = True`. When falsy, each `load()` starts dispatch for its one-item queue during the `load()` call instead of waiting for the deferred batching window.
- `max_batch_size`: optional chunk size; class default is `None`.
- `cache`: optional override for class default `DataLoader.cache = True`.
- `get_cache_key`: optional function used for cache lookup, clearing, and priming; default behavior returns the key unchanged.
- `cache_map`: optional mutable mapping used as the promise cache; if omitted, a new dict is used.
- `scheduler`: optional scheduler used for deferred dispatch; absent values use the package default scheduler.

**Raises:**
- If a non-callable `batch_load_fn` is supplied, raises `TypeError` with:
  ```text
  DataLoader must be have a batch_load_fn which accepts List<key> and returns Promise<List<value>>, but got: {batch_load_fn}.
  ```
- Constructing the base class without a callable `batch_load_fn` is not a valid public use; in this implementation it attempts to validate `self.batch_load_fn` and may surface `AttributeError` if no subclass method exists.

`DataLoader` subclasses `threading.local`: the same loader object has separate queue and cache state per thread. Loads from different threads do not batch together and do not share the same thread-local cache entries.

### Component: Core loading methods

#### `DataLoader.load`

**Signature:**
```python
def load(self, key=None) -> Promise: ...
```

Queues one key and returns a base `promise.Promise` for that key's value. If caching is enabled and `get_cache_key(key)` is already present in the cache, the exact cached `Promise` object is returned and no duplicate key is enqueued.

**Raises:**
- `TypeError` for `key is None`, with the exact message:
  ```text
  The loader.load() function must be called with a value,but got: None.
  ```

**Behavior:**
- In normal batched mode, the first load on an empty queue schedules one deferred dispatch after the current promise-job cycle; additional loads before that dispatch join the same batch.
- Returned values are matched to queued keys positionally, so the batch function must preserve order.
- If a returned value at a position is an `Exception` instance, only that key's promise is rejected with that exception; other positions may still fulfill.

#### `DataLoader.load_many`

**Signature:**
```python
def load_many(self, keys) -> Promise: ...
```

Loads every key in an iterable and returns `Promise.all(...)` for the per-key promises. The fulfilled value is a list in the same order as `keys`; `load_many([])` fulfills with `[]`.

**Raises:**
- `TypeError` if `keys` is not an `Iterable`, with:
  ```text
  The loader.loadMany() function must be called with Array<key> but got: {keys}.
  ```

### Component: Public cache-control methods

These methods are part of the public `DataLoader` surface even though this ability focuses on batching.

#### `DataLoader.clear`

**Signature:**
```python
def clear(self, key) -> DataLoader: ...
```

Removes the cached promise for `get_cache_key(key)` if present and returns `self`. Missing keys are ignored.

#### `DataLoader.clear_all`

**Signature:**
```python
def clear_all(self) -> DataLoader: ...
```

Clears all entries from the existing cache mapping and returns `self`. The cache map object is not replaced.

#### `DataLoader.prime`

**Signature:**
```python
def prime(self, key, value) -> DataLoader: ...
```

Seeds the cache for `get_cache_key(key)` only when that cache key is absent, then returns `self`. Normal values are cached as `Promise.resolve(value)`. `Exception` values are cached as rejected promises, matching per-item exception results from a successful batch. Existing cache entries are never overwritten by `prime()`.

### Component: Observable dispatch and validation rules

The deferred dispatch machinery is internal; its public contract is the ordering and failure behavior observed through `DataLoader` promises:

- Deferred dispatch runs after the current promise-job cycle and uses the loader's scheduler when provided, otherwise the package default scheduler.
- `max_batch_size` splits a queued batch into chunks of at most that size; for example, with `max_batch_size=2`, three queued keys are delivered to `batch_load_fn` as two calls shaped like `[key1, key2]` and `[key3]`.
- `batch_load_fn(keys)` must return a `Promise`. If it returns anything else, every queued load in that dispatch is rejected with a `TypeError` whose message is:
  ```text
  DataLoader must be constructed with a function which accepts Array<key> and returns Promise<Array<value>>, but the function did not return a Promise: {batch_promise}.
  ```
- The promise returned by `batch_load_fn` must fulfill with an `Iterable` that also supports `len(...)`. A plain generator is therefore not a valid batch result shape.
- If the fulfilled batch value is not iterable, the queued loads are rejected with a `TypeError` whose message is:
  ```text
  DataLoader must be constructed with a function which accepts Array<key> and returns Promise<Array<value>>, but the function did not return a Promise of an Array: {values}.
  ```
- If the fulfilled batch value length differs from the key list length, the queued loads are rejected with a `TypeError` whose message is:
  ```text
  DataLoader must be constructed with a function which accepts Array<key> and returns Promise<Array<value>>, but the function did not return a Promise of an Array of the same length as the Array of keys.

  Keys:
  {keys}

  Values:
  {values}
  ```
- If `batch_load_fn` raises, or if the whole batch validation/resolution path fails, every queued request is rejected with the same error and its cache entry is cleared first. Whole-batch failures are not cached.
- Per-item `Exception` results inside an otherwise successful batch are cached when caching is enabled, because the individual rejected promise remains the cached promise for that key.

### Component: Scheduling edge cases

Synchronous promise callbacks can coalesce sibling loads, especially when created inside `Promise.safe` work and then joined with `Promise.all`. Awaitable usage has a narrower batching window in this implementation: even if two `load()` promises are created before awaiting `Promise.all([one, two])`, the observed async/await path dispatches them as separate one-key batches. Sequential `await loader.load(...)` calls likewise dispatch separately.

Nested loader calls are supported: a batch function may return another loader's promise, and normal promise adoption preserves positional results while allowing the downstream loader to batch its own queued keys.

## DataLoader caching and dispatch control

`promise.dataloader.DataLoader` provides cache-aware key loading on top of the batching behavior described earlier: callers can reuse, invalidate, prime, or bypass cached per-key promises while controlling when queued loads are dispatched and how batch-level or item-level failures affect the cache.

### Component: Public `DataLoader` configuration

**Import Path**: `from promise.dataloader import DataLoader`

#### Class: `promise.dataloader.DataLoader`

**Signature:**
```python
class DataLoader(local):
    def __init__(
        self,
        batch_load_fn=None,
        batch=None,
        max_batch_size=None,
        cache=None,
        get_cache_key=None,
        cache_map=None,
        scheduler=None,
    ): ...
```

**Constructor contract:**
- `batch_load_fn` must be a callable accepting the batch `keys` list and returning a `Promise` for an iterable of per-key results. It may be provided as the constructor argument or by a subclass/class attribute; the constructor assigns the argument only when `batch_load_fn is not None`.
- If a non-callable batch function value is present, construction raises `TypeError` with:
  ```text
  DataLoader must be have a batch_load_fn which accepts List<key> and returns Promise<List<value>>, but got: {batch_load_fn}.
  ```
- Class defaults are `batch = True`, `max_batch_size = None`, and `cache = True`. The constructor overrides these per instance only when the corresponding argument is not `None`; falsey but non-`None` values such as `False` or `0` are preserved.
- `get_cache_key` becomes the supplied callable or an identity function. All cache operations use this normalized key: `promise.dataloader.DataLoader.load`, `promise.dataloader.DataLoader.clear`, and `promise.dataloader.DataLoader.prime` therefore alias different raw keys when `get_cache_key` maps them to the same value.
- `_promise_cache` is initialized from `cache_map or {}`. A truthy custom cache map is preserved; a falsey cache map value is replaced by a new dict. The map must support the operations used by the public methods: `.get(...)`, assignment, `.pop(..., None)`, and `.clear()`.
- `_queue` starts as an empty list for pending load entries, and `_scheduler` stores the optional scheduler used only for deferred dispatch scheduling.
- The class inherits from `threading.local`, so `_queue` and `_promise_cache` are thread-local state on the same loader object; loads in different threads behave as if they belong to separate loader state.

### Component: Cache-facing public methods

#### Method: `promise.dataloader.DataLoader.load`

**Signature:**
```python
def load(self, key=None) -> Promise: ...
```

**Behavior:**
- Rejects only `key is None` synchronously. It does not otherwise require raw keys to be hashable unless the active cache key and cache map require hashability.
- The exact `None`-key error is:
  ```text
  The loader.load() function must be called with a value,but got: None.
  ```
- When `self.cache` is truthy, `load()` looks up `self.get_cache_key(key)` in `_promise_cache`; if a truthy cached promise is returned, that same `Promise` object is returned without queuing a duplicate request.
- When `self.cache` is falsey, `load()` performs no cache lookup or storage. Repeated calls for the same key create distinct promises and add distinct queue entries, though those entries may still be included in the same batch.
- A new `Promise` is created for uncached loads. Its executor appends the key and resolver pair to the current queue. Dispatch is scheduled only when the queue transitions from empty to length one; later loads before dispatch runs join that queue.
- `batch=False` dispatches the one-entry queue immediately. With normal batching, dispatch runs after the current promise jobs have completed, using the selected scheduler only for that deferred dispatch step.
- `clear()` affects cached promises only; it does not remove or cancel already queued in-flight load entries.

#### Method: `promise.dataloader.DataLoader.load_many`

**Signature:**
```python
def load_many(self, keys) -> Promise: ...
```

**Behavior:**
- `keys` must satisfy `isinstance(keys, Iterable)`. Strings and other iterables are accepted and loaded element-by-element; inputs are not restricted to lists or tuples.
- If `keys` is not iterable, raises `TypeError` with:
  ```text
  The loader.loadMany() function must be called with Array<key> but got: {keys}.
  ```
- Returns the same result shape as `Promise.all([self.load(key) for key in keys])`: a `Promise` resolving to a list of values in input iteration order. `load_many([])` resolves to `[]`.
- Because individual loads are constructed before aggregation, an invalid key such as `None` raises from `load()` during `load_many()` construction rather than becoming an aggregate rejection.

#### Method: `promise.dataloader.DataLoader.clear`

**Signature:**
```python
def clear(self, key) -> DataLoader: ...
```

**Behavior:**
- Normalizes `key` with `get_cache_key`, removes that entry from `_promise_cache` if present, and returns `self` for chaining.
- Missing keys are ignored.
- It mutates `_promise_cache` even when `cache=False`; however, `load()` ignores cache entries while caching is disabled.

#### Method: `promise.dataloader.DataLoader.clear_all`

**Signature:**
```python
def clear_all(self) -> DataLoader: ...
```

**Behavior:**
- Calls `.clear()` on the existing `_promise_cache` object and returns `self`.
- The cache-map object identity is preserved; the cache is emptied rather than replaced.
- It still clears `_promise_cache` when caching is disabled.

#### Method: `promise.dataloader.DataLoader.prime`

**Signature:**
```python
def prime(self, key, value) -> DataLoader: ...
```

**Behavior:**
- Normalizes `key` with `get_cache_key` and writes directly to `_promise_cache` only if that normalized key is not already present.
- Stores an already-settled promise: `Promise.resolve(value)` for normal values, or `Promise.reject(value)` when `value` is an `Exception` instance.
- Does not call `batch_load_fn`, does not enqueue a load, and never overwrites an existing cached entry.
- It mutates `_promise_cache` even when `cache=False`; later `load()` calls still ignore the primed entry while caching remains disabled.

### Component: Dispatch sizing, validation, and failure caching

- `max_batch_size` is not validated by the constructor. Dispatch chunks only when `max_batch_size` is truthy and smaller than the queued length; falsey values such as `None` or `0` mean no chunking.
- Cache reuse and batching are separate controls. Caching deduplicates repeated keys by returning the same promise; batching merely groups queued entries. With `cache=False`, duplicate keys remain duplicate entries in the batch.
- In asyncio/await-style use, the observable batching window is governed by promise job scheduling; awaiting may allow a prior load’s dispatch to run before sibling loads are added.

`batch_load_fn(keys)` violations are surfaced through the returned per-key promises rather than synchronously from `load()` once the load promise has been created:

- If `batch_load_fn` raises synchronously, every queued promise is rejected with that exception, and each queued key is cleared from cache before rejection.
- If `batch_load_fn` returns a rejected `Promise`, the same whole-batch failure rule applies: all queued promises reject with the returned rejection reason and their keys are cleared from cache.
- If `batch_load_fn` returns a non-`Promise` value, every queued promise is rejected with `TypeError`:
  ```text
  DataLoader must be constructed with a function which accepts Array<key> and returns Promise<Array<value>>, but the function did not return a Promise: {batch_promise}.
  ```
- If the returned promise fulfills with a non-iterable value, queued promises reject with `TypeError`:
  ```text
  DataLoader must be constructed with a function which accepts Array<key> and returns Promise<Array<value>>, but the function did not return a Promise of an Array: {values}.
  ```
- If the returned iterable length differs from the input key list length, queued promises reject with `TypeError` using this exact format:
  ```text
  DataLoader must be constructed with a function which accepts Array<key> and returns Promise<Array<value>>, but the function did not return a Promise of an Array of the same length as the Array of keys.

  Keys:
  {keys}

  Values:
  {values}
  ```
- When the batch fulfills with an iterable of matching length, results are matched positionally to queued keys. An `Exception` object at a result position rejects only that key’s promise; other positions may fulfill. These per-item failures remain cached when caching is enabled, unlike whole-batch failures.

Together, `promise.dataloader.DataLoader`, `promise.dataloader.DataLoader.load`, `promise.dataloader.DataLoader.load_many`, `promise.dataloader.DataLoader.clear`, `promise.dataloader.DataLoader.clear_all`, and `promise.dataloader.DataLoader.prime` define the public cache and dispatch-control surface for DataLoader instances.

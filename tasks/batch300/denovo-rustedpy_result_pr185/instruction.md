Implement the Python repository from scratch in `/workspace/result` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`result` is a small Python library that brings a Rust-style `Result` type to ordinary Python code. Its core abstraction is a typed success-or-failure value: `Ok(value)` for successful outcomes and `Err(error)` for failures. The package is designed for codebases that want explicit, type-checkable error handling without relying on ad hoc `(value, error)` tuples or raising exceptions for routine control flow.

The public interface is a Python API exported from the `result` package. In addition to the `Ok`, `Err`, and `Result` types, the library provides type-guard helpers for narrowing results in static type checkers, unwrap and expectation methods for extracting values, and transformation methods for composing result-producing operations. It also supports Python 3.10 pattern matching through `Ok(...)` and `Err(...)` shapes.

Major workflows in the library include:
- **Modeling outcomes explicitly** with immutable `Ok` and `Err` containers and the `Result[T, E]` union alias.
- **Inspecting and extracting values** through `isinstance`/type guards, nullable accessors, strict `unwrap` operations, and the dedicated `UnwrapError` exception.
- **Composing result-based logic** with mapping, chaining (`and_then`, `or_else`), and generator-based `do` notation that short-circuits on the first error.
- **Capturing exceptions as results** with `as_result` and `as_async_result`, which adapt synchronous and asynchronous callables into `Result`-returning APIs.
- **Supporting async workflows** with async mapping/chaining helpers and `do_async` for result composition in coroutine-based code.

In practice, users interact with this repository by importing the package into application or library code and using `Result` values as a typed boundary between successful computation and recoverable failure.

## Result value model

The value model is the package-level `Result` abstraction: `Ok(value)` carries a successful payload, `Err(error)` carries a failure payload, and `Result[T, E]` is the typing alias used to annotate either branch.

### Component: Public result types and alias

**Import Path:** `from result import Ok, Err, Result` (canonical public import)

`Ok` and `Err` are the concrete runtime classes. Their implementation-qualified names are `src.result.result.Ok` and `src.result.result.Err`, but callers should import them from `result`. `Result` is a `TypeAlias` equivalent to `Union[Ok[T], Err[E]]`; it is for annotations only and is not a runtime base class for `isinstance` checks.

```python
Result: TypeAlias = Union[Ok[T], Err[E]]
```

Both containers store exactly one payload, expose it as the compatibility attribute `_value`, and are slotted with no instance `__dict__`; assigning arbitrary new attributes raises `AttributeError`. Public payload properties are getter-only. The container does not make the contained object itself immutable.

### Component: `Ok` success container

**Import Path:** `from result import Ok`

```python
class Ok(Generic[T]):
    __match_args__ = ("ok_value",)
    def __init__(self, value: T) -> None: ...
```

`Ok` represents a successful result. `repr(Ok(123))` is exactly `"Ok(123)"`, using the contained value’s `repr`. Equality is branch-sensitive: `Ok(a) == Ok(b)` iff `a == b`; `Ok(...)` is never equal to `Err(...)` or unrelated objects. Inequality is the logical negation of equality, so `Ok(1) != "abc"` is `True` and `not (Ok(1) != Ok(1))` is `True`. Hashing must be consistent with equality and distinguish `Ok(x)` from `Err(x)` for the same hashable payload. Iterating an `Ok` yields the contained value exactly once.

**Value properties and compatibility property:**
```python
@property
def ok_value(self) -> T: ...
@property
def value(self) -> T: ...  # deprecated
```
- `src.result.result.Ok.ok_value` returns the success payload and has no setter.
- Deprecated `value` also returns the payload and has no setter. Access emits `DeprecationWarning` with stacklevel `2` and exact message: `Accessing `.value` on Result type is deprecated, please use `.ok_value` or `.err_value` instead`.

**Branch, extraction, and transformation methods required on `Ok`:**
```python
def ok(self) -> T: ...
def err(self) -> None: ...
def is_ok(self) -> Literal[True]: ...
def is_err(self) -> Literal[False]: ...
def expect(self, _message: str) -> T: ...
def expect_err(self, message: str) -> NoReturn: ...
def unwrap(self) -> T: ...
def unwrap_err(self) -> NoReturn: ...
def unwrap_or(self, _default: U) -> T: ...
def unwrap_or_else(self, op: object) -> T: ...
def unwrap_or_raise(self, e: object) -> T: ...
def map(self, op: Callable[[T], U]) -> Ok[U]: ...
async def map_async(self, op: Callable[[T], Awaitable[U]]) -> Ok[U]: ...
def map_or(self, default: object, op: Callable[[T], U]) -> U: ...
def map_or_else(self, default_op: object, op: Callable[[T], U]) -> U: ...
def map_err(self, op: object) -> Ok[T]: ...
```
- `src.result.result.Ok.ok`, `src.result.result.Ok.unwrap`, and `src.result.result.Ok.expect` return the payload; `expect` ignores its message.
- `src.result.result.Ok.err` returns `None`; `src.result.result.Ok.is_ok` returns `True`; `src.result.result.Ok.is_err` returns `False`.
- `src.result.result.Ok.expect_err` raises `UnwrapError(self, message)`. `src.result.result.Ok.unwrap_err` raises `UnwrapError` with exact message ``Called `Result.unwrap_err()` on an `Ok` value``.
- `src.result.result.Ok.unwrap_or`, `src.result.result.Ok.unwrap_or_else`, and `src.result.result.Ok.unwrap_or_raise` return the payload without using or calling the fallback argument.
- `src.result.result.Ok.map` and `src.result.result.Ok.map_async` apply/await the success callback and wrap the result in a new `Ok`. `src.result.result.Ok.map_or` and `src.result.result.Ok.map_or_else` return the callback result as a plain value. `src.result.result.Ok.map_err` returns the original `Ok` unchanged.

### Component: `Err` failure container

**Import Path:** `from result import Err`

```python
class Err(Generic[E]):
    __match_args__ = ("err_value",)
    def __init__(self, value: E) -> None: ...
```

`Err` represents a failed result. `repr(Err(-1))` is exactly `"Err(-1)"`. Equality is branch-sensitive: `Err(a) == Err(b)` iff `a == b`; it is not equal to `Ok(...)` or unrelated objects. Inequality is the logical negation of equality. Hashing must be consistent with equality and branch-sensitive. Iterating an `Err` returns an iterator that raises the library’s internal short-circuit signal on first advancement so `do`/`do_async` can return that `Err` without yielding a value.

**Value properties and compatibility property:**
```python
@property
def err_value(self) -> E: ...
@property
def value(self) -> E: ...  # deprecated
```
- `src.result.result.Err.err_value` returns the error payload and has no setter.
- Deprecated `value` also returns the payload and has no setter. Access emits `DeprecationWarning` with stacklevel `2` and exact message: `Accessing `.value` on Result type is deprecated, please use `.ok_value` or '.err_value' instead`.

**Branch, extraction, and transformation methods required on `Err`:**
```python
def ok(self) -> None: ...
def err(self) -> E: ...
def is_ok(self) -> Literal[False]: ...
def is_err(self) -> Literal[True]: ...
def expect(self, message: str) -> NoReturn: ...
def expect_err(self, _message: str) -> E: ...
def unwrap(self) -> NoReturn: ...
def unwrap_err(self) -> E: ...
def unwrap_or(self, default: U) -> U: ...
def unwrap_or_else(self, op: Callable[[E], T]) -> T: ...
def unwrap_or_raise(self, e: Type[TBE]) -> NoReturn: ...
def map(self, op: object) -> Err[E]: ...
async def map_async(self, op: object) -> Err[E]: ...
def map_or(self, default: U, op: object) -> U: ...
def map_or_else(self, default_op: Callable[[], U], op: object) -> U: ...
def map_err(self, op: Callable[[E], F]) -> Err[F]: ...
```
- `src.result.result.Err.err`, `src.result.result.Err.unwrap_err`, and `src.result.result.Err.expect_err` return the error payload; `expect_err` ignores its message.
- `src.result.result.Err.ok` returns `None`; `src.result.result.Err.is_ok` returns `False`; `src.result.result.Err.is_err` returns `True`.
- `src.result.result.Err.expect` raises `UnwrapError` with exact message `f"{message}: {error!r}"`. `src.result.result.Err.unwrap` raises `UnwrapError` with exact message `f"Called `Result.unwrap()` on an `Err` value: {error!r}"`. If the stored error is a `BaseException`, these `UnwrapError`s are raised from that original exception.
- `src.result.result.Err.unwrap_or` returns the supplied default. `src.result.result.Err.unwrap_or_else` calls `op(error)` and returns its result. `src.result.result.Err.unwrap_or_raise` raises `e(error)`, where `e` is an exception class.
- `src.result.result.Err.map` and `src.result.result.Err.map_async` return the original `Err` unchanged without calling the callback. `src.result.result.Err.map_or` returns the default. `src.result.result.Err.map_or_else` calls the zero-argument default operation. `src.result.result.Err.map_err` returns a new `Err` containing the transformed error.

### Component: Pattern matching contract

`Ok.__match_args__` must be exactly `("ok_value",)` and `Err.__match_args__` exactly `("err_value",)`. Therefore `case Ok(value)` binds the `ok_value` property and `case Err(value)` binds the `err_value` property. These match fields are the public branch-local payload properties, not a separate runtime base type.

## Result inspection and type narrowing

This ability is the branch-inspection layer for `Result`: it exposes `Ok` and `Err` as real runtime classes for `isinstance` checks, provides exact per-instance boolean predicates, and offers package-level `TypeGuard` helpers for static narrowing workflows.

### Component: Public inspection exports

**Import Path:** `from result import Ok, Err, Result, OkErr, is_ok, is_err`

`Ok`, `Err`, `Result`, `OkErr`, `is_ok`, and `is_err` are public package-root exports from `result.__init__`. The supported import style for this ability is the package-level form above; implementations may place the definitions internally, but they must be re-exported from `result`.

The typing contract for these exports is covariant:

```python
T = TypeVar("T", covariant=True)
E = TypeVar("E", covariant=True)

class Ok(Generic[T]): ...
class Err(Generic[E]): ...
Result: TypeAlias = Union[Ok[T], Err[E]]
```

Because both container type parameters are covariant, `Ok[int]` is assignable to `Ok[float]` where normal numeric subtyping permits it, `Err[TypeError]` is assignable to `Err[Exception]`, and `Result[T, E]` preserves that covariance through the union alias.

### Component: Runtime branch predicates on `Ok` and `Err`

**Import Path:** `from result import Ok, Err`

`Ok` and `Err` are concrete classes, not factory functions or protocols. They are intended to be used directly with `isinstance(res, Ok)` and `isinstance(res, Err)` when branch-specific runtime checks and static narrowing are needed.

#### Class: `Ok`

```python
class Ok(Generic[T]):
    def __init__(self, value: T) -> None: ...
    def is_ok(self) -> Literal[True]: ...
    def is_err(self) -> Literal[False]: ...
```

`Ok.is_ok()` always returns the singleton `True`; `Ok.is_err()` always returns the singleton `False`. These methods are exact runtime predicates for an already-constructed success value.

#### Class: `Err`

```python
class Err(Generic[E]):
    def __init__(self, value: E) -> None: ...
    def is_ok(self) -> Literal[False]: ...
    def is_err(self) -> Literal[True]: ...
```

`Err.is_ok()` always returns the singleton `False`; `Err.is_err()` always returns the singleton `True`. These methods mirror the `Ok` predicates for failure values.

### Component: `Result` alias and `OkErr` membership constant

**Import Path:** `from result import Result, OkErr`

```python
Result: TypeAlias = Union[Ok[T], Err[E]]
OkErr: Final = (Ok, Err)
```

`Result[T, E]` is the annotation form for a value that may be either `Ok[T]` or `Err[E]`; it is not a distinct runtime class.

`OkErr` is a plain runtime tuple constant exactly equivalent to `(Ok, Err)`. It exists for broad membership checks only:

- `isinstance(Ok(...), OkErr)` is `True`.
- `isinstance(Err(...), OkErr)` is `True`.
- `isinstance(non_result, OkErr)` is `False` for objects that are neither branch.

`OkErr` does not distinguish which branch is present and should not be implemented as a custom generic type, protocol, or typing alias.

### Component: Package-level type guard functions

**Import Path:** `from result import is_ok, is_err`

#### Function: `is_ok`

```python
def is_ok(result: Result[T, E]) -> TypeGuard[Ok[T]]: ...
```

**Parameters:**
- `result`: a `Result[T, E]` value to inspect.

**Returns:**
- `True` when `result` is an `Ok` branch.
- `False` when `result` is an `Err` branch.

The return annotation must be `TypeGuard[Ok[T]]`, so inside `if is_ok(res):`, type checkers can treat `res` as `Ok[T]`.

#### Function: `is_err`

```python
def is_err(result: Result[T, E]) -> TypeGuard[Err[E]]: ...
```

**Parameters:**
- `result`: a `Result[T, E]` value to inspect.

**Returns:**
- `True` when `result` is an `Err` branch.
- `False` when `result` is an `Ok` branch.

The return annotation must be `TypeGuard[Err[E]]`, so guarded code can treat the checked value as `Err[E]`.

### Component: Narrowing patterns

Use the inspection APIs according to the kind of check required:

- `isinstance(res, Ok)` and `isinstance(res, Err)` are the branch-specific runtime class checks and the strongest general-purpose narrowing pattern.
- `is_ok(res)` and `is_err(res)` are package-level `TypeGuard` helpers for narrowing a `Result[T, E]` variable to `Ok[T]` or `Err[E]`.
- `res.is_ok()` and `res.is_err()` return exact booleans on a result object, but they are primarily runtime predicates rather than the preferred static-narrowing mechanism.
- `isinstance(res, OkErr)` checks only whether an object is either result branch; it does not narrow to a specific branch.

After narrowing to `Ok` or `Err`, callers can use the branch-specific extraction APIs such as `ok_value` and `err_value`, which are documented with value extraction rather than inspection.

## Value extraction and unwrap semantics

This ability is the readout layer for `Result` values: callers can read success/error payloads without raising, access branch-specific payload properties after narrowing, strictly unwrap expected branches, or provide fallback behavior for `Err` values.

### Component: Public extraction surface on `Ok` and `Err`

**Import Path:** `from result import Ok, Err`

The extraction API is exposed as instance methods and read-only properties on the package-root `Ok` and `Err` classes. Each branch stores one payload and returns that exact object/value unchanged from its matching accessors.

#### Class: `Ok`

```python
class Ok(Generic[T]):
    def ok(self) -> T: ...
    def err(self) -> None: ...
    @property
    def ok_value(self) -> T: ...
    @property
    def value(self) -> T: ...
```

- `ok()` returns the contained success payload.
- `err()` returns `None`.
- `ok_value` is a property, not a method, and returns the contained success payload. It is read-only and exists on `Ok`; use `err()` for nullable wrong-branch access rather than expecting an `err_value` property on `Ok`.
- `value` is a deprecated compatibility property. It still returns the contained success payload, emits `DeprecationWarning` with `stacklevel=2`, and uses this exact warning text: `Accessing `.value` on Result type is deprecated, please use `.ok_value` or `.err_value` instead`.

#### Class: `Err`

```python
class Err(Generic[E]):
    def ok(self) -> None: ...
    def err(self) -> E: ...
    @property
    def err_value(self) -> E: ...
    @property
    def value(self) -> E: ...
```

- `ok()` returns `None`.
- `err()` returns the contained error payload.
- `err_value` is a property, not a method, and returns the contained error payload. It is read-only and exists on `Err`; use `ok()` for nullable wrong-branch access rather than expecting an `ok_value` property on `Err`.
- `value` is a deprecated compatibility property. It still returns the contained error payload, emits `DeprecationWarning` with `stacklevel=2`, and uses this exact warning text, including quote placement: `Accessing `.value` on Result type is deprecated, please use `.ok_value` or '.err_value' instead`.

### Component: Strict unwrapping and expectation APIs

**Import Path:** `from result import Ok, Err, UnwrapError`

Strict extraction methods return the payload only when called on the matching branch. Wrong-branch calls raise `UnwrapError`; the exception stores the original `Ok` or `Err` instance on its read-only `.result` property.

#### Strict methods on `Ok`

```python
class Ok(Generic[T]):
    def expect(self, _message: str) -> T: ...
    def expect_err(self, message: str) -> NoReturn: ...
    def unwrap(self) -> T: ...
    def unwrap_err(self) -> NoReturn: ...
```

- `expect(_message)` returns the contained success payload and ignores `_message`.
- `unwrap()` returns the contained success payload.
- `expect_err(message)` raises `UnwrapError` for the original `Ok` object, using `message` as the exception message unchanged.
- `unwrap_err()` raises `UnwrapError` for the original `Ok` object with exact message: ``Called `Result.unwrap_err()` on an `Ok` value``.

#### Strict methods on `Err`

```python
class Err(Generic[E]):
    def expect(self, message: str) -> NoReturn: ...
    def expect_err(self, _message: str) -> E: ...
    def unwrap(self) -> NoReturn: ...
    def unwrap_err(self) -> E: ...
```

- `expect_err(_message)` returns the contained error payload and ignores `_message`.
- `unwrap_err()` returns the contained error payload.
- `expect(message)` raises `UnwrapError` for the original `Err` object. The exception message is exactly `<message>: <repr(error)>`; for example, `Err("nay").expect("failure")` reports `failure: 'nay'`.
- `unwrap()` raises `UnwrapError` for the original `Err` object. The exception message is exactly `Called `Result.unwrap()` on an `Err` value: <repr(error)>`; for example, `Err("nay").unwrap()` reports ``Called `Result.unwrap()` on an `Err` value: 'nay'``.
- If the contained error payload is an instance of `BaseException`, both `expect(...)` and `unwrap()` raise the `UnwrapError` from that payload, so `__cause__` is the original exception object. Non-exception payloads are raised without an explicit cause.

### Component: Fallback extraction helpers

**Import Path:** `from result import Ok, Err`

Fallback helpers avoid `UnwrapError` by returning a default, computing a fallback value from an error, or raising a caller-selected exception type.

#### Fallback methods on `Ok`

```python
class Ok(Generic[T]):
    def unwrap_or(self, _default: U) -> T: ...
    def unwrap_or_else(self, op: object) -> T: ...
    def unwrap_or_raise(self, e: object) -> T: ...
```

- `unwrap_or(_default)` returns the contained success payload and ignores `_default`.
- `unwrap_or_else(op)` returns the contained success payload without calling `op`.
- `unwrap_or_raise(e)` returns the contained success payload without instantiating or otherwise using `e`.

#### Fallback methods on `Err`

```python
class Err(Generic[E]):
    def unwrap_or(self, default: U) -> U: ...
    def unwrap_or_else(self, op: Callable[[E], T]) -> T: ...
    def unwrap_or_raise(self, e: Type[TBE]) -> NoReturn: ...
```

- `unwrap_or(default)` returns `default` unchanged.
- `unwrap_or_else(op)` calls `op(error_payload)` with the contained error as the single argument and returns the callback result.
- `unwrap_or_raise(e)` expects an exception class. It raises a newly constructed exception by calling `e(error_payload)`, using the contained error as the sole positional constructor argument; it does not wrap the failure in `UnwrapError` and does not raise the stored payload directly.

For the full `UnwrapError` object schema, including constructor shape, see the unwrap-error reporting ability; this section’s required contract is that all wrong-branch strict extraction failures raise `UnwrapError` carrying the exact originating result object.

## Result transformation and chaining

This ability is the functional composition layer for `Result`: callers transform success payloads, transform error payloads, collapse a branch into a plain value with defaults, or chain callbacks that already return another `Result`, with async counterparts for awaited success operations.

### Component: Public surface and generic contract

**Import Path:** `from result import Ok, Err, Result`

Transformation and chaining are public instance methods on the package-root `Ok` and `Err` classes. `Result[T, E]` is the public union alias over those two branches, and the success and error type parameters are covariant through `Ok`, `Err`, and the alias.

When a method is a no-op for the current branch, the branch-preserving methods documented below return the same object (`self`) rather than constructing an equivalent wrapper. Because `Ok` and `Err` are immutable/slotted containers, this identity preservation is part of the observable API.

### Component: Synchronous mapping and fallback transformation

#### Class methods on `Ok[T]`

```python
def map(self, op: Callable[[T], U]) -> Ok[U]: ...
def map_or(self, default: object, op: Callable[[T], U]) -> U: ...
def map_or_else(self, default_op: object, op: Callable[[T], U]) -> U: ...
def map_err(self, op: object) -> Ok[T]: ...
```

**Behavior:**
- `map(op)` calls `op` with the contained success value and returns a new `Ok(op(value))`.
- `map_or(default, op)` ignores `default`, calls `op(value)`, and returns the plain callback result, not a `Result`.
- `map_or_else(default_op, op)` ignores `default_op`, calls `op(value)`, and returns the plain callback result. `default_op` is not invoked.
- `map_err(op)` is an error-side no-op on `Ok`: it does not call `op` and returns the original `Ok` object (`self`). Its type remains `Ok[T]`.

#### Class methods on `Err[E]`

```python
def map(self, op: object) -> Err[E]: ...
def map_or(self, default: U, op: object) -> U: ...
def map_or_else(self, default_op: Callable[[], U], op: object) -> U: ...
def map_err(self, op: Callable[[E], F]) -> Err[F]: ...
```

**Behavior:**
- `map(op)` is a success-side no-op on `Err`: it does not call `op` and returns the original `Err` object (`self`). Its type remains `Err[E]`.
- `map_or(default, op)` ignores `op` and returns `default` as a plain value.
- `map_or_else(default_op, op)` ignores `op`, calls `default_op()` with **no arguments**, and returns that plain value.
- `map_err(op)` calls `op` with the contained error value and returns a new `Err(op(error))`.

These methods do not catch exceptions raised by user callbacks; callback exceptions propagate normally.

### Component: Result-returning chaining and recovery

#### Class methods on `Ok[T]`

```python
def and_then(self, op: Callable[[T], Result[U, E]]) -> Result[U, E]: ...
def or_else(self, op: object) -> Ok[T]: ...
```

**Behavior:**
- `and_then(op)` calls `op(value)` and returns the callback’s `Result` directly. The method does not wrap a plain callback value in `Ok`; the callback is responsible for returning `Ok(...)` or `Err(...)`.
- `or_else(op)` is a recovery-side no-op on `Ok`: it does not call `op` and returns the original `Ok` object (`self`). Its branch-specific return type is `Ok[T]`, not a widened union.

#### Class methods on `Err[E]`

```python
def and_then(self, op: object) -> Err[E]: ...
def or_else(self, op: Callable[[E], Result[T, F]]) -> Result[T, F]: ...
```

**Behavior:**
- `and_then(op)` is a success-chain no-op on `Err`: it does not call `op` and returns the original `Err` object (`self`).
- `or_else(op)` calls `op(error)` and returns the callback’s `Result` directly. This recovery callback may change the success type and/or the error type according to the returned branch.

### Component: Async mapping and async chaining

Async composition is exposed through instance methods on `Ok` and `Err`; there are no top-level async mapping functions for this ability.

#### Async methods on `Ok[T]`

```python
async def map_async(self, op: Callable[[T], Awaitable[U]]) -> Ok[U]: ...
async def and_then_async(self, op: Callable[[T], Awaitable[Result[U, E]]]) -> Result[U, E]: ...
```

**Behavior:**
- `map_async(op)` invokes `op(value)`, awaits the awaitable it returns, and wraps the awaited value in a new `Ok(...)`.
- `and_then_async(op)` invokes `op(value)`, awaits it, and returns the awaited `Result` directly without extra wrapping.

#### Async methods on `Err[E]`

```python
async def map_async(self, op: object) -> Err[E]: ...
async def and_then_async(self, op: object) -> Err[E]: ...
```

**Behavior:**
- `map_async(op)` does not call or await `op`; awaiting the method resolves to the original `Err` object (`self`).
- `and_then_async(op)` does not call or await `op`; awaiting the method resolves to the original `Err` object (`self`).

### Component: Typing expectations for composition

The type-level behavior mirrors the branch behavior:
- `Ok("42").map(int)` is `Ok[int]`; `Ok("42").map_err(int)` remains `Ok[str]`.
- `Err("42").map(int)` remains `Err[str]`; `Err("42").map_err(int)` is `Err[int]`.
- Calling `map(...)` on a `Result[str, ValueError]` transforms only the success side and preserves the error type, producing `Result[str, ValueError]` when the mapping result is still `str`.
- `and_then` changes the success type according to the `Result` returned by the callback.
- `Ok.or_else(...)` remains `Ok[T]` because the callback is skipped, while `Err.or_else(...)` uses the callback’s returned `Result` type for recovery.

Use `map`/`map_async` for success-value transformation, `map_err` for error-value transformation, `map_or`/`map_or_else` to produce a plain fallback value, `and_then`/`and_then_async` when the callback already returns a `Result`, and `or_else` for error recovery.

## Unwrap error reporting

This ability defines the exception surface for failed strict extraction: invalid `unwrap` and `expect` calls raise a dedicated `UnwrapError` that carries the original `Result` object and uses predictable user-visible messages.

### Component: Public exception type

#### Class: `UnwrapError`

**Import Path**: `from result import UnwrapError` — this is the canonical public import and must be re-exported by `result.__init__`.

**Repository symbol name**: `src.result.result.UnwrapError`

**Signature:**
```python
class UnwrapError(Exception):
    def __init__(self, result: Result[object, object], message: str) -> None: ...

    @property
    def result(self) -> Result[Any, Any]: ...
```

**Constructor contract:**
- `result` is the exact `Ok(...)` or `Err(...)` instance that caused the failed operation.
- `message` is passed to the base `Exception` initializer. Therefore normal exception behavior applies: `str(exc) == message` and `exc.args == (message,)`.

**Property contract:**
- `src.result.result.UnwrapError.result` / `UnwrapError.result` is a read-only property with no public setter.
- Reading `.result` returns the original `Result` object by identity, not a copy or reconstructed value.
- The property is typed broadly as `Result[Any, Any]` because an `UnwrapError` may originate from either branch and does not preserve both generic parameters precisely.

### Component: Operations that raise `UnwrapError`

`UnwrapError` is raised by the strict extraction methods on `Ok` and `Err` when the caller asks for the wrong branch. These methods are defined on the result container classes; this section documents their error-reporting behavior only.

**Import Path**: `from result import Ok, Err, UnwrapError`

#### `Ok` failure cases

```python
def expect_err(self, message: str) -> NoReturn: ...
def unwrap_err(self) -> NoReturn: ...
```

User-visible behavior:
- `Ok(...).expect_err(message)` raises `UnwrapError(self, message)`. The exception string is exactly the provided `message`.
- `Ok(...).unwrap_err()` raises `UnwrapError` with this exact message:
  ```text
  Called `Result.unwrap_err()` on an `Ok` value
  ```
- These `Ok`-side failures are raised directly; they do not add an explicit `__cause__`.

#### `Err` failure cases

```python
def expect(self, message: str) -> NoReturn: ...
def unwrap(self) -> NoReturn: ...
```

User-visible behavior:
- `Err(error).expect(message)` raises `UnwrapError` with the exact message formed as:
  ```python
  f"{message}: {error!r}"
  ```
- `Err(error).unwrap()` raises `UnwrapError` with the exact message formed as:
  ```python
  f"Called `Result.unwrap()` on an `Err` value: {error!r}"
  ```
- In both cases, `.result` on the raised exception is the same `Err` instance that failed.

### Component: Cause chaining for exception-valued errors

When an `Err` contains an error payload that is itself a `BaseException`, both failing success-oriented operations preserve exception causality:

- `Err(exc).expect(message)` raises the `UnwrapError` from `exc`.
- `Err(exc).unwrap()` raises the `UnwrapError` from `exc`.

As a result, the raised `UnwrapError.__cause__` is the original exception object stored in the `Err`. If the `Err` payload is not a `BaseException`, the `UnwrapError` is raised without an explicit cause.

### Component: Inspection pattern

Catching `UnwrapError` gives access to both the human-readable exception message and the original result value:

```python
try:
    Err("nay").unwrap()
except UnwrapError as exc:
    failed_result = exc.result
```

Use `.result` for debugging, logging, or recovery decisions that need to know which `Result` instance failed; use `str(exc)` or `exc.args[0]` for the generated failure message.

## Exception-to-Result decorators

This ability adapts synchronous, exception-raising callables into explicit `Result`-returning callables. `as_result(...)` validates the exception types to capture, returns a normal decorator, and the decorated function returns `Ok(value)` for normal returns or `Err(exc)` for configured exceptions.

### Component: Public `as_result` decorator factory

**Import Path**: `from result import as_result`
**Qualified implementation symbol**: `src.result.result.as_result`

#### Function: `as_result`

```python
def as_result(
    *exceptions: Type[TBE],
) -> Callable[[Callable[P, R]], Callable[P, Result[R, TBE]]]: ...
```

**Parameters:**
- `*exceptions`: one or more exception classes to convert into `Err` values. Every supplied item must be a class and must be a subclass of `BaseException`.

**Immediate validation and raises:**
- Validation happens when `as_result(*exceptions)` is evaluated, before any decorator is returned and before any wrapped function can be called.
- If no exception classes are supplied, `as_result()` raises:
  ```python
  TypeError("as_result() requires one or more exception types")
  ```
- If any supplied item is not a class subclassing `BaseException`, the same `TypeError` is raised and no decorator is produced. This is an all-or-nothing rule for mixed argument lists.

**Returns:**
- A regular decorator callable accepting a synchronous `Callable[P, R]` and returning a wrapped callable typed as `Callable[P, Result[R, TBE]]`.
- The returned decorator can be used with normal decorator syntax:
  ```python
  @as_result(ValueError)
  def f(value: int) -> int: ...
  ```
  or by direct functional application:
  ```python
  safe_f = as_result(ValueError)(f)
  ```

### Component: Wrapped callable behavior

The callable produced by `as_result(...)(func)` preserves the original callable’s runtime call shape: positional and keyword arguments accepted by the wrapper are forwarded unchanged to `func`.

**Result conversion contract:**
- If `func(*args, **kwargs)` returns normally, the wrapper returns `Ok(return_value)`.
- If `func(*args, **kwargs)` raises an instance of any configured exception class, or an instance of a subclass of any configured exception class, the wrapper returns `Err(exc)` containing the original exception instance.
- Exceptions that do not match the configured exception classes are not converted; they propagate to the caller unchanged.
- Multiple exception classes are supported in a single call, for example `as_result(IndexError, ValueError)`.
- Passing `Exception` or `BaseException` is allowed and creates an explicitly broad capture policy.

**Typing and metadata notes:**
- The public typing contract is signature-preserving through `ParamSpec`: callers invoke the decorated function with the same parameters as the original function, but the return type changes from `R` to `Result[R, TBE]`.
- The wrapper should preserve standard wrapped-function metadata in the usual `functools.wraps` style, including attributes such as `__name__`, `__doc__`, and `__wrapped__`.

### Component: Internal returned decorator name

The name `src.result.result.as_result.decorator` refers only to the nested decorator callable returned by `src.result.result.as_result`. It is not a separate public API, submodule, or supported import path. Its required behavior is fully captured by the public factory contract above: accept the target synchronous function, return a wrapper that forwards arguments unchanged, wrap normal returns in `Ok`, convert only configured matching exceptions into `Err`, and let all other exceptions propagate.

For coroutine functions, use the separate async API `as_async_result`; this section covers only synchronous callables.

## Async exception capture

This ability is the asynchronous counterpart to exception-to-`Result` decoration: it adapts callables that return awaitables so that awaited successes become `Ok(...)` values and selected awaited exceptions become `Err(...)` values.

### Component: `as_async_result` decorator factory

**Import Path:** `from result import as_async_result`

**Repository symbol:** `src.result.result.as_async_result`

#### Function: `as_async_result`

**Signature:**
```python
def as_async_result(
    *exceptions: Type[TBE],
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[Result[R, TBE]]]]: ...
```

**Parameters:**
- `*exceptions`: one or more exception classes to capture. Each supplied argument must be a class and must be a subclass of `BaseException`.

**Raises:**
- `TypeError`: raised immediately when `as_async_result(...)` is configured with no exception types, or when any supplied argument is not an exception class derived from `BaseException`. The exact message is:
  ```text
  as_result() requires one or more exception types
  ```
  The async decorator shares this validation error text with the synchronous `as_result` decorator.

**Returns:**
- A decorator callable. The returned decorator accepts a target `Callable[P, Awaitable[R]]` and returns an async wrapper typed as `Callable[P, Awaitable[Result[R, TBE]]]`.
- The wrapper is called with the same positional and keyword arguments as the original callable; calling it returns an awaitable/coroutine, and awaiting that object produces the `Result`.

**Wrapped-call behavior:**
- If the original awaitable completes normally, awaiting the wrapper returns `Ok(original_return_value)` using the same `Ok` container defined by the core result model.
- If the original awaitable raises one of the configured exception types, awaiting the wrapper returns `Err(exc)`, where `exc` is the original exception instance, unchanged.
- Exception matching follows normal Python `except` semantics, so subclasses of the configured exception classes are captured as well.
- Any exception that does not match the configured exception classes is not converted; awaiting the wrapper re-raises that original exception.
- Multiple exception classes may be supplied, for example `@as_async_result(IndexError, ValueError)`.

**Metadata and typing notes:**
- The wrapper preserves standard function metadata in the usual decorator style, such as the wrapped function’s `__name__` and `__doc__`.
- The generic `ParamSpec`-based type contract preserves call compatibility: callers pass the original arguments and then `await` a `Result[R, TBE]`.
- This feature returns the same `Result`, `Ok`, and `Err` branch types documented in the core model; success values can be inspected with `unwrap()`/`ok()`, and captured exceptions with `unwrap_err()`/`err()`.

### Component: Returned decorator callable

`as_async_result(...)` returns the decorator callable that performs the wrapping. The metadata name `src.result.result.as_async_result.decorator` refers to this returned nested decorator role, not to a separately importable public API or submodule. Its user-visible contract is only that it accepts an awaitable-returning callable and produces the async wrapper described above.

**Usage example:**
```python
@as_async_result(ValueError)
async def parse(value: str) -> int:
    return int(value)

result = await parse("123")  # Ok(123), or Err(ValueError(...)) for matching failures
```

## Generator-based do notation

This ability provides synchronous generator-expression composition for `Result` values: `do(...)` lets `Ok` values bind names left-to-right and turns the first `Err` encountered while binding into the whole result.

### Component: synchronous `do` entry point

**Import Path**: `from result import do`
**Qualified symbol**: `src.result.result.do`

#### Function: `src.result.result.do`

**Signature:**
```python
def do(gen: Generator[Result[T, E], None, None]) -> Result[T, E]: ...
```

**Parameters:**
- `gen`: A regular, synchronous Python generator. The intended usage is a generator expression whose yielded expression is the final `Result`, and whose `for` clauses iterate over `Result` objects:
  ```python
  out: Result[float, int] = do(
      Ok(len(x) + int(y) + 0.5)
      for x in resx(True)
      for y in resy(True)
  )
  ```

**Returns:**
- On the normal success path, `do()` consumes the generator once and returns the first yielded item. For standard do-notation expressions, that item is the final `Ok(...)` or other final `Result` expression.
- If a `for` clause iterates over an `Err`, evaluation short-circuits and `do()` returns that same `Err` value.
- `do()` is not a reducer over an arbitrary stream of `Result` values; it does not iterate through all yielded items or combine multiple yielded results.

**Raises:**
- `StopIteration`: if the generator yields no value. This propagates unchanged; `do()` does not convert an empty generator into a `Result`.
- `TypeError`: if an async generator is passed where a synchronous generator is required, the async-generator iterator error is rewritten to this exact message:
  ```text
  Got async_generator but expected generator.See the section on do notation in the README.
  ```
- Other `TypeError` cases are re-raised unchanged; only the async-generator-as-sync-generator case is normalized to the message above.

**Notes (Logic & Behavior):**
- The behavior is equivalent to left-to-right success chaining: each successful binding exposes its inner value to later clauses, and the earliest error wins.
- Later clauses may use names bound by earlier clauses:
  ```python
  my_result: Result[int, str] = do(
      f(x, y, z)
      for x in get_x()
      for y in calculate_y_from_x(x)
      for z in calculate_z_from_x_y(x, y)
  )
  ```
- If multiple sources would be `Err`, the result is the first one encountered in generator-expression order. For example, if `for x in resx(...)` appears before `for y in resy(...)`, an `Err` from `resx` is returned before evaluating the later source.
- The final result expression appearing before the `for` clauses is a consequence of Python generator-expression syntax; `do()` does not parse or validate the expression shape.
- Type checkers may need an explicit annotation on the receiving variable, such as `out: Result[float, int] = do(...)`.

### Component: dependency on `Result` iteration semantics

`do()` relies on the shared iteration contract of the `Result` containers:

- Iterating an `Ok(value)` contributes exactly `value` to the generator binding, so `for x in Ok(1)` binds `x == 1`.
- Iterating an `Err(error)` triggers the library’s internal short-circuit path, and `do()` converts that short-circuit back into the original `Err(error)` for the caller.
- No internal short-circuit exception is part of the public API for this ability; callers observe only returned `Ok`/`Err` values or the documented exceptions above.

### Component: boundary with async workflows

`do()` itself is synchronous. It can still be used inside an `async` function when awaited `Result` values are resolved before constructing the generator expression:

```python
res1 = await get_result_1(data)
res2 = await get_result_2(data)
return do(Ok(x + y) for x in res1 for y in res2)
```

When inline `await` usage causes Python to create an async generator, `do()` raises the exact `TypeError` described above. Use `do_async()` for generator expressions that need inline awaited sources.

## Asynchronous do notation

This ability extends generator-based `Result` composition to coroutine workflows: `do_async` accepts do-notation generator expressions that may contain inline `await` operations and preserves the same left-to-right success binding and first-`Err` short-circuiting semantics as `do`.

### Component: Async-aware do-notation entry point

**Import Path:** `from result import do_async`
**Implementation symbol:** `src.result.result.do_async`

#### Function: `do_async`

**Signature:**
```python
async def do_async(
    gen: Union[
        Generator[Result[T, E], None, None],
        AsyncGenerator[Result[T, E], None],
    ]
) -> Result[T, E]: ...
```

**Parameters:**
- `gen`: A regular generator or async generator whose produced item is a `Result[T, E]`. In normal use this is a generator expression over `Ok(...)` / `Err(...)` sources.

**Returns:**
- On the all-success path, returns the `Result` produced by the generator expression’s leading expression unchanged. That leading expression must itself be a `Result` value, typically `Ok(...)`; `do_async` does not wrap plain values in `Ok`.
- If any bound source is an `Err`, returns that first `Err` unchanged and does not evaluate later dependent clauses.

**Raises / edge cases:**
- `do_async` expects the supplied generator to produce at least one item. Empty input is not converted into a `Result`: an exhausted regular generator raises Python’s coroutine-level `RuntimeError("coroutine raised StopIteration")` when awaited, while an exhausted async generator raises `StopAsyncIteration`.
- Other invalid iterator/async-iterator inputs propagate their normal Python exceptions; there is no custom validation layer for `gen`.

**Notes (Logic & Behavior):**
- `do_async` is itself async and must be awaited.
- It accepts both regular generators and async generators because Python may classify similar-looking generator expressions differently depending on where `await` appears.
- The generator expression yields exactly one final `Result` on the success path. Short-circuiting before that point is driven by the shared `Result` iteration contract: iterating `Ok(value)` binds `value`, while iterating `Err(error)` aborts the composition and makes that `Err` the returned value.
- Type inference may need help; callers commonly annotate the receiving variable as `Result[SuccessType, ErrorType]`.

### Component: Ordering and supported async composition patterns

Clause order is significant and left-to-right. If multiple sources could fail, the earliest `Err` in the generator’s `for` clauses wins. For example, in a composition with `x`, then `y`, then `z`, an `Err` from `x` is returned before evaluating `y` or `z`; if `x` succeeds and `y` fails, the `y` error is returned before evaluating `z`.

Supported patterns include:

```python
out: Result[float, int] = await do_async(
    Ok(len(x) + int(y) + z)
    for x in await get_result_1()
    for y in await get_result_2()
    for z in get_result_3()
)
```

A single awaited source is also valid even when Python creates a regular generator rather than an async generator:

```python
out: Result[int, int] = await do_async(
    Ok(len(x))
    for x in await get_result_1()
)
```

Previously bound names remain available to later synchronous or awaited result-producing steps:

```python
out: Result[float, int] = await do_async(
    Ok(w)
    for x in await get_result_1()
    for y in await get_result_2()
    for z in get_result_3()
    for w in await process_xyz(x, y, z)
)
```

Sync and async sources may be swapped in order as long as each `for` clause iterates a `Result` value and the leading expression produces a `Result`.

### Component: Boundary with synchronous `do`

Use `do` when awaited work has already been resolved before constructing the generator expression, leaving a regular generator over `Result` objects. Use `do_async` when the expression may be async-generator-based because it contains inline `await`; `do_async` also handles the regular-generator case for convenience.

If an async-generator expression is accidentally passed to synchronous `do`, `do` raises `TypeError` with this exact message:

```text
Got async_generator but expected generator.See the section on do notation in the README.
```

That message indicates the expression should be evaluated through `do_async` instead.

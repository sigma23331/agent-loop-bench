Implement the Python repository from scratch in `/workspace/observable` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`observable` is a small Python library for in-process event dispatch. It provides a single core abstraction, `Observable`, that lets application code publish named events and attach callback functions that run when those events are triggered. The package is designed for lightweight event-driven coordination inside a Python program rather than for networking, background workers, or external message brokers.

The primary interface is the Python API exposed from the top-level package: `from observable import Observable`. An `Observable` instance maintains an event registry, supports both decorator-based and direct callback registration, and dispatches arbitrary positional and keyword arguments to subscribed handlers. The library also includes explicit exception types for invalid unregistration operations, making event management predictable when code needs to remove handlers or whole events.

Major workflows in the library include:
- **Registering handlers** with `on`, either inline as a decorator or imperatively with one or more callback functions.
- **Defining one-shot listeners** with `once`, for callbacks that should automatically unregister after their first execution.
- **Triggering events** with `trigger`, which invokes all handlers currently subscribed to a named event and reports whether any listeners were present.
- **Managing and inspecting subscriptions** with `off`, `get_all_handlers`, `get_handlers`, and `is_registered` to remove listeners, clear events, and inspect the current registry.

In practice, `observable` is best suited for applications that need a minimal event bus to decouple producers and consumers within the same process while keeping the programming model simple and explicit.

## Observable event bus

`observable.core.Observable` is the core in-process event bus: an instance stores named events with ordered callback lists, provides subscription/removal/inspection APIs, and dispatches arbitrary positional and keyword arguments to registered handlers.

### Component: Public event bus class

**Import Path**: primary public/tested form is `from observable import Observable`. The same class is also available as `from observable.core import Observable`.

#### Class: `observable.core.Observable`

**Signature:**
```python
class Observable:
    def __init__(self) -> None: ...
```

**State contract:** construction initializes `_events` as an event-name to handler-list registry. Handler order is preserved in each list. The registry must behave like a mapping that returns an empty list for missing keys when indexed, because callers may observe `_events[event]` after an event has been removed or after no handlers remain. Subclasses that include `Observable` in a cooperative multiple-inheritance hierarchy and call `super().__init__()` must receive a usable `_events` registry.

### Component: Registration APIs

#### Method: `observable.core.Observable.on`

**Signature:**
```python
def on(self, event: str, *handlers: Callable) -> Callable: ...
```

**Parameters:**
- `event`: event name under which handlers are stored.
- `*handlers`: one or more callables to register immediately. If omitted, `on` returns a decorator function.

**Returns and behavior:**
- Direct call, e.g. `obs.on("evt", h1, h2)`: appends all supplied handlers to `event` in the order supplied and returns the first supplied handler (`h1`). Duplicate registrations are allowed.
- Decorator form, e.g. `@obs.on("evt")`: returns a decorator that registers the decorated callable and returns that same original callable. Therefore the decorated name is bound to the original function, and that original function is the object stored in `_events[event]`.

#### Method: `observable.core.Observable.once`

**Signature:**
```python
def once(self, event: str, *handlers: Callable) -> Callable: ...
```

**Parameters:**
- `event`: event name under which the one-shot registration is stored.
- `*handlers`: one or more callables to run on the next matching trigger. If omitted, `once` returns a single-callable decorator.

**Returns and behavior:**
- Direct call, e.g. `obs.once("evt", h1, h2)`: registers one one-shot callable for the event and returns that registered callable. When triggered, it removes itself before invoking the original handler or handlers in the order supplied.
- Decorator form, e.g. `@obs.once("evt")`: the decorated name is bound to the generated one-shot callable, not to the original undecorated function. That bound callable is the object stored in `_events[event]` and is absent from that event’s handler list after its first dispatch.
- A one-shot registration runs at most once. Later `trigger(event, ...)` calls return `False` if no other handlers are registered for that event.

### Component: Dispatch API

#### Method: `observable.core.Observable.trigger`

**Signature:**
```python
def trigger(self, event: str, *args: Any, **kw: Any) -> bool: ...
```

**Parameters:**
- `event`: event name to dispatch.
- `*args`, `**kw`: forwarded unchanged to every callback invoked for the event.

**Returns:**
- `True` when at least one callback was registered for the event and dispatch was attempted.
- `False` when the event has no registered callbacks.

**Behavior:**
- Handlers are invoked in registration order.
- Dispatch uses the current handler set as a snapshot, so handlers that remove themselves during dispatch, including `once` handlers, do not break the active dispatch cycle.
- Missing events do not raise a repository-defined exception during dispatch; they return `False`.
- Exceptions raised by handler callables are not caught by `trigger` and propagate to the caller.

### Component: Removal and inspection APIs

#### Method: `observable.core.Observable.off`

**Signature:**
```python
def off(self, event: str = None, *handlers: Callable) -> None: ...
```

**Call forms and behavior:**
- `obs.off()` clears the entire registry.
- Passing any falsy `event` value, such as `None`, `""`, or `0`, also clears the entire registry and ignores any supplied handlers.
- `obs.off("evt")` removes the whole event entry. If the registry is later indexed as `_events["evt"]`, it yields an empty list.
- `obs.off("evt", h1, h2)` removes the specified handlers from an existing event. For each requested handler, all duplicate registrations of that same callable are removed. Handler-level removal can leave the event present with an empty handler list.

**Raises:**
- `EventNotFound` if a truthy `event` is requested but is not registered.
- `HandlerNotFound` if the event exists but any requested handler is not currently registered for it.

#### Method: `observable.core.Observable.get_all_handlers`

**Signature:**
```python
def get_all_handlers(self) -> Dict[str, List[Callable]]: ...
```

Returns a snapshot dictionary mapping each currently registered event name to a new list of that event’s handlers. The returned dict and its lists are not live internal containers; mutating them must not mutate the registry. A fresh or cleared observable returns `{}`.

#### Method: `observable.core.Observable.get_handlers`

**Signature:**
```python
def get_handlers(self, event: str) -> List[Callable]: ...
```

Returns a new list containing the handlers currently registered for `event`, or `[]` when the event is unknown. The returned list is a snapshot, not the internal handler list.

#### Method: `observable.core.Observable.is_registered`

**Signature:**
```python
def is_registered(self, event: str, handler: Callable) -> bool: ...
```

Returns `True` when the exact callable object is present in the handler list for `event`; returns `False` when the event is unknown or the callable is not registered for that event.

### Component: Related exception contract

`Observable.off` uses the package’s public exception types, available from `from observable import EventNotFound, HandlerNotFound` and from `observable.core`.

```python
class EventNotFound(Exception):
    def __init__(self, event: str) -> None: ...
    def __str__(self) -> str: ...

class HandlerNotFound(Exception):
    def __init__(self, event: str, handler: Callable) -> None: ...
    def __str__(self) -> str: ...
```

- `EventNotFound` stores the missing event on `.event`; `str(exc)` is exactly `"Event {} wasn't found".format(event)`.
- `HandlerNotFound` stores `.event` and `.handler`; `str(exc)` is exactly `"Handler {} wasn't found for event {}".format(handler, event)`.
- These exceptions are for invalid unregistration through `off`; `trigger` reports missing handlers by returning `False`.

## Handler registration workflows

`observable` registers callback functions for string-named events through `Observable.on`. The workflow supports both decorator-style registration while defining a function and imperative registration of existing callables, using the same ordered, non-deduplicating per-event handler sequence that dispatch and inspection APIs observe later.

### Component: `Observable` registration API

**Import Path**: primary public form: `from observable import Observable`; supported defining-module form: `from observable.core import Observable`.

#### Class: `observable.core.Observable`

**Signature:**
```python
class Observable:
    def __init__(self) -> None: ...
```

`Observable` is the event bus class. Its constructor creates an initially empty registry of event names to ordered handler lists. The top-level package re-exports the same class, so both import forms above must refer to the same object.

#### Method: `Observable.on`

**Signature:**
```python
def on(self, event: str, *handlers: typing.Callable) -> typing.Callable: ...
```

**Parameters:**
- `event` (`str`): event name under which handlers are registered.
- `*handlers` (`typing.Callable`): zero or more callback objects. Supplying one or more handlers performs immediate registration; supplying none selects decorator-producing mode.

**Returns:**
- With one or more direct `handlers`, registers all supplied handlers and returns the first supplied handler object.
- With no direct handlers, returns a decorator callable. When that decorator is invoked with handler objects, it registers all of them for the captured `event` and returns the first handler it received. In normal `@obs.on("event")` syntax, this means the original function object remains bound to the function name.

**Raises:**
- `on` raises no repository-defined exceptions and performs no repository-specific validation of event names, callability, duplicate registrations, or handler signatures. If an unsuitable object is later dispatched, any resulting standard Python exception comes from invoking it during `trigger(...)`, not from registration.

**Notes (Logic & Behavior):**
- Successful registration mutates the event’s handler sequence by appending the newly supplied handlers after any existing entries for that event.
- The per-event collection is ordered and non-deduplicating: registering the same callback object more than once leaves multiple entries, and multiple handlers passed in one call are stored in the order supplied.
- A zero-handler call such as `obs.on("ready")` is the decorator-producing form; by itself it does not add a handler to the registry.
- Direct-call usage:
  ```python
  obs.on("ready", handler)
  obs.on("ready", first_handler, second_handler)
  ```
  After the second form, dispatch and inspection observe `first_handler` before `second_handler`.
- Decorator usage:
  ```python
  @obs.on("ready")
  def handler(...):
      ...
  ```
  The registered object is the decorated function itself, not a wrapper created by `on`.

### Component: Registration visibility and cross-method effects

Registration through `Observable.on` is immediately visible through the public inspection and dispatch methods on the same `Observable` instance:

- `get_all_handlers()` includes the event once at least one handler has been registered and returns copied handler lists.
- `get_handlers(event)` returns a copied list containing the currently registered handlers for that event, preserving registration order.
- `is_registered(event, handler)` returns `True` for an exact handler object that has been registered for that event.
- `trigger(event, *args, **kw)` dispatches the stored handlers in their registration order and returns `True` when at least one handler was present.

These methods are not alternate registration APIs; they define the observable consequences of `on`: handlers are retained as ordered callback objects, prior registrations are preserved, and duplicate entries remain separate until removed by the removal workflow.

### Component: Package-level registration surface

**Import Path**: `import observable`

The package root exports `Observable` from `observable.__init__`, so registration code can use:

```python
from observable import Observable
```

There is no separate package-level registration function. All handler registration for this workflow goes through `Observable.on` on an `Observable` instance, whether the class was imported from `observable` or from `observable.core`.

## One-time event handlers

`observable` supports single-use subscriptions through `Observable.once`: a callback can be registered for the next occurrence of an event, automatically remove that one-time registration before running, and then behave as absent on later triggers.

### Component: Single-use registration on `Observable`

**Import Path**: `from observable import Observable`

#### Method: `Observable.once`

**Signature:**
```python
def once(self, event: str, *handlers: typing.Callable) -> typing.Callable: ...
```

**Parameters:**
- `event` (`str`): Event name to subscribe to.
- `*handlers` (`typing.Callable`): Zero or more callbacks. Supplying callbacks performs immediate registration; omitting callbacks produces a decorator for one function.

**Returns:**
- Direct-call form, `obs.once("event", handler)` or `obs.once("event", h1, h2, ...)`: returns the generated one-shot callable that was registered for the event.
- Decorator form, `@obs.once("event")`: the decorator returns the generated one-shot callable, so the decorated function name is rebound to the registered one-shot callable rather than to the original undecorated function object.

**Behavior contract:**
- Each call to `once(...)` creates one registered callback entry for that event, even when several original handlers are supplied in a single direct call.
- From the registry/introspection point of view, the stored callable is the generated one-shot callable, not the original handler. In decorator usage, the object bound to the decorated name is the same callable stored for the event; before the first trigger it is present in `obs._events[event]`, and after that trigger it is removed.
- On the first matching `trigger(event, *args, **kw)`, the one-shot callable unregisters its own registration before invoking the underlying handler or handlers. This prevents the same registration from running again, including in reentrant or later dispatches.
- Self-removal is scoped to that one-time registration. Other callbacks registered for the same event, including normal `on` handlers or separate `once` registrations, are not cleared just because one one-shot callback fires.
- For `obs.once("event", h1, h2, ...)`, all original handlers supplied in that one call are invoked at most once, in the order supplied, and each receives the exact same positional and keyword arguments passed to `trigger`.
- `once` does not catch exceptions raised by the underlying handler(s). Such exceptions propagate out through normal dispatch behavior; because unregistering happens before invocation, the one-time registration has already been removed when a wrapped handler raises.
- A first `trigger` returns `True` when the one-shot callable was present and dispatch begins. A later `trigger` for the same event returns `False` if no other handlers remain registered for that event.

### Component: Interaction with the event bus

`once` shares the same event registry and dispatch semantics as the rest of `Observable`: event names are strings, handlers are called in registration order, and trigger-time arguments are forwarded unchanged. Dispatch must tolerate a one-shot callable removing itself while the event is being processed. The package root re-exports `Observable`, so top-level usage via `from observable import Observable` is the public form for one-time registration.

## Event triggering and dispatch

`observable` dispatches events with `Observable.trigger()`: a named event is looked up in the instance registry, the currently registered callbacks are invoked with the supplied arguments, and the call reports whether any callbacks were available for that event.

### Component: Dispatch entry point on `Observable`

**Import Path**: primary public form `from observable import Observable`; also supported as `from observable.core import Observable`.

#### Class: `observable.core.Observable`

**Role:**
`Observable` owns the in-memory event registry used by dispatch. `Observable.__init__` must initialize `_events` as an empty mapping from event names to lists of callables; subclasses that participate in cooperative initialization should get a usable dispatch registry by calling `super().__init__()`.

**Relevant signatures:**
```python
class Observable:
    def __init__(self) -> None: ...
    def trigger(self, event: str, *args: typing.Any, **kw: typing.Any) -> bool: ...
```

#### Method: `Observable.trigger`

**Parameters:**
- `event` (`str`): Event name to dispatch.
- `*args` (`typing.Any`): Positional arguments forwarded unchanged to each callback.
- `**kw` (`typing.Any`): Keyword arguments forwarded unchanged to each callback. The public parameter name is `kw`.

**Returns:**
- `False` when there are no handlers currently registered for `event`.
- `True` when at least one handler was present and dispatch reaches normal completion.

The boolean is based on callback presence, not on a separate success value from handlers. If a handler raises an exception, that exception propagates to the caller and `trigger()` does not convert it to `False` or to a repository-defined exception.

**Dispatch behavior:**
- Handlers are invoked in their registration order.
- Every registered handler for the event receives the same `*args` and `**kw` supplied to `trigger()`.
- Dispatch of an unknown event or an event whose handler list is empty is non-error behavior and returns `False`.
- Normal handlers registered through `on()` remain registered after dispatch; repeated `trigger()` calls continue to invoke them until they are removed explicitly.
- One-time handlers registered through `once()` participate in dispatch like other handlers for their first event occurrence, then are no longer registered for later dispatches.
- Dispatch iterates over a snapshot of the current handler list. This makes the current dispatch stable when handlers unregister themselves or otherwise mutate registrations while the event is being processed.

### Component: Relationship to registration and removal APIs

`Observable.on` supplies persistent callbacks that `trigger()` calls in stored order. `Observable.once` supplies single-use callbacks whose externally visible lifecycle is: registered before the first matching dispatch, invoked on that dispatch, and absent from subsequent matching dispatches unless re-registered.

`Observable.off` and the public exceptions `EventNotFound` and `HandlerNotFound` belong to unregistration behavior. Dispatch does not use those exceptions for missing events: `trigger("missing_event")` returns `False` rather than raising either unregistration exception.

## Handler and event removal

`observable` removes subscriptions through `Observable.off`, the cleanup API for clearing the whole event bus, deleting one named event, or unregistering specific callbacks from an event. Removal is also where the library signals invalid event or handler unregistration with dedicated exceptions.

### Component: Event unregistration on `Observable`

**Import Path**: primary public form `from observable import Observable`; also supported `from observable.core import Observable`.

#### Method: `Observable.off`

**Signature:**
```python
def off(self, event: str = None, *handlers: typing.Callable) -> None: ...
```

**Parameters:**
- `event` (`str`, default `None`): Event name to remove from. Compatibility edge case: any falsy value for `event` is treated the same as omitting it, so `obs.off(None)` and `obs.off("")` both clear the entire registry instead of targeting a named event.
- `*handlers` (`typing.Callable`): Optional callback objects to remove from the named event.

**Returns:**
- `None`.

**Raises:**
- `EventNotFound`: raised when a truthy `event` is supplied and that event is not currently present in the registry.
- `HandlerNotFound`: raised when the event exists but one of the requested callback objects is not registered for that event.

**Call modes and behavior:**
- `obs.off()` clears every registered event and handler. Because falsy `event` values follow this same branch, an empty-string event name cannot be removed with `off("")`; that call clears all registrations.
- `obs.off("some_event")` removes the event entry itself. The call succeeds only if the event is currently present, even if its handler list is already empty.
- `obs.off("some_event", handler1, handler2)` removes specific handlers from an existing event. Each listed callback is matched against the callable objects stored for that event; lookup is not name-based.
- If a callback was registered more than once for the same event, a single `off(event, callback)` removes every registration of that same callback object for that event.
- Multiple handler arguments are processed in the order supplied. The operation is not atomic: if an earlier handler is removed and a later handler is missing, the earlier removal remains in effect and `HandlerNotFound` is raised for the first missing callback encountered.
- Handler-level removal and event-level removal have different state outcomes. Removing the last specific handler can leave the event present with an empty handler list, so a later `off(event)` still succeeds. Removing the whole event with `off(event)` makes the event absent; a later `off(event)` raises `EventNotFound` unless the event has been registered again.
- Internal compatibility note: the `Observable` instance exposes `_events` in this repository, and direct indexing of a missing event should behave as an empty handler list. Public code should prefer the documented methods, but this behavior is part of the repository’s observable compatibility surface.

### Component: Removal error types

**Import Path**: primary public form `from observable import EventNotFound, HandlerNotFound`; also supported `from observable.core import EventNotFound, HandlerNotFound`.

#### Exception: `EventNotFound`

**Signature:**
```python
class EventNotFound(Exception):
    def __init__(self, event: str) -> None: ...
    def __str__(self) -> str: ...
```

**Behavior:**
- Raised by `Observable.off` when a truthy event name is requested but no event entry exists for it.
- Stores the missing event name on `self.event`.
- `__str__` returns exactly:
  ```python
  "Event {} wasn't found".format(self.event)
  ```

#### Exception: `HandlerNotFound`

**Signature:**
```python
class HandlerNotFound(Exception):
    def __init__(self, event: str, handler: typing.Callable) -> None: ...
    def __str__(self) -> str: ...
```

**Behavior:**
- Raised by `Observable.off(event, *handlers)` when `event` exists but a requested handler is absent from that event’s current handler list.
- Stores the event name on `self.event` and the missing callback object on `self.handler`.
- `__str__` returns exactly:
  ```python
  "Handler {} wasn't found for event {}".format(self.handler, self.event)
  ```

### Component: Interaction with registration and one-time handlers

Duplicate registrations are allowed by `Observable.on`, and removal preserves that contract by deleting all occurrences of a requested callback for the target event. One-time handlers registered through `Observable.once` use this same removal behavior to unregister their stored wrapper before invoking the original callback, so `off` must remain safe to call while an event dispatch is in progress.

## Registration introspection

`observable` exposes lightweight inspection methods on `Observable` so callers can read the current registration state without dispatching events or changing subscriptions. The introspection surface covers the full event-to-handler mapping, one event’s handlers, and membership of a particular callback.

### Component: Observable registration inspection

**Import Path**: `from observable import Observable`
**Also supported**: `from observable.core import Observable`

The methods below are instance methods on the same public `Observable` class used for `on`, `once`, `off`, and `trigger`.

#### Class: `observable.core.Observable`

**Role:** owns the event registration state and exposes read-only query methods over the currently registered event names and callbacks.

##### `get_all_handlers`

**Signature:**
```python
def get_all_handlers(self) -> typing.Dict[str, typing.List[typing.Callable]]: ...
```

**Returns:**
- A fresh dictionary mapping registered event names to handler lists.
- Each value is a fresh list snapshot containing the same callable objects currently associated with that event.
- `{}` when the observable has no current event registrations.

**Behavior:**
- Handler lists preserve the current registration order for each event.
- Mutating the returned dictionary or any returned list must not mutate the observable’s stored registrations.
- The method is non-dispatching and inspection-only.
- It does not raise `EventNotFound` or `HandlerNotFound` for empty or missing registration state.

##### `get_handlers`

**Signature:**
```python
def get_handlers(self, event: str) -> typing.List[typing.Callable]: ...
```

**Parameters:**
- `event` (`str`): event name to inspect.

**Returns:**
- A fresh list snapshot of the handlers currently registered for `event`.
- Handlers are returned in their current registration order.
- `[]` when `event` is unknown or has no handlers.

**Behavior:**
- The returned list contains the registered callable objects themselves, not wrapped descriptions or names.
- Mutating the returned list must not mutate the observable’s registrations.
- Missing events are treated as empty for this query; `get_handlers` does not raise `EventNotFound` or `HandlerNotFound`.

##### `is_registered`

**Signature:**
```python
def is_registered(self, event: str, handler: typing.Callable) -> bool: ...
```

**Parameters:**
- `event` (`str`): event name to check.
- `handler` (`typing.Callable`): callback object to look for.

**Returns:**
- `True` when the given callable is currently present in the handler list for `event`.
- `False` when `event` is unknown, when the event has no handlers, or when that callable is not registered for the event.

**Behavior:**
- The check is against the callable objects stored for that event; it does not call the handler.
- Missing events are non-errors for introspection. This method does not raise `EventNotFound` or `HandlerNotFound`.

### Component: Interaction with registration changes

The introspection methods reflect the observable’s state at the moment they are called. Registrations added by `on` or `once` become visible through `get_all_handlers`, `get_handlers`, and `is_registered`; removals through `off` are reflected by later calls. Returned containers are snapshots rather than live mutable views, so callers should call the introspection method again to observe later registration changes.

## Error signaling and public exports

`observable` exposes two public exception types for invalid unregistration operations and re-exports them from the package root alongside the main `Observable` class. The exceptions are defined as `observable.core.EventNotFound` and `observable.core.HandlerNotFound`, but the package-level imports are the primary public contract.

### Component: Public exception imports and identity

**Import Path:** Primary public form: `from observable import EventNotFound, HandlerNotFound`

**Also supported:** `from observable.core import EventNotFound, HandlerNotFound`

The package-root names must be aliases of the same class objects defined in `observable.core`, not duplicate exception classes or wrapper subclasses. Code that catches `EventNotFound` or `HandlerNotFound` from either import path must catch the exceptions raised by `Observable.off(...)`.

### Component: Exception types for invalid unregistration

#### Class: `observable.core.EventNotFound`

**Import Path:** Primary: `from observable import EventNotFound`; also available as `from observable.core import EventNotFound`

**Signature:**
```python
class EventNotFound(Exception):
    def __init__(self, event: str) -> None: ...
    def __str__(self) -> str: ...
```

**Parameters:**
- `event` (`str`): the event name that could not be found.

**Attributes:**
- `event`: the missing event name passed to the constructor.

**String form:**
- `str(exc)` returns exactly `"Event {} wasn't found".format(exc.event)`.
- For an event named `"missing"`, the rendered message is `"Event missing wasn't found"`.

**Raised by:**
- `Observable.off(event, ...)` when `event` is provided and is not currently registered.

**Notes:**
- `EventNotFound` subclasses Python `Exception` directly.
- This exception is part of the invalid-unregistration surface. A missing event during `Observable.trigger(event, ...)` returns `False` instead of raising `EventNotFound`.

#### Class: `observable.core.HandlerNotFound`

**Import Path:** Primary: `from observable import HandlerNotFound`; also available as `from observable.core import HandlerNotFound`

**Signature:**
```python
class HandlerNotFound(Exception):
    def __init__(self, event: str, handler: typing.Callable) -> None: ...
    def __str__(self) -> str: ...
```

**Parameters:**
- `event` (`str`): the event name being modified.
- `handler` (`typing.Callable`): the callback object requested for removal.

**Attributes:**
- `event`: the event name passed to the constructor.
- `handler`: the callback object passed to the constructor.

**String form:**
- `str(exc)` returns exactly `"Handler {} wasn't found for event {}".format(exc.handler, exc.event)`.
- The handler portion uses Python's normal string conversion for the callable object, followed by the event name.

**Raised by:**
- `Observable.off(event, *handlers)` when the target event exists but a requested callback is not registered for that event.

**Notes:**
- `HandlerNotFound` subclasses Python `Exception` directly.
- When multiple callbacks are supplied to `off`, callbacks are considered in the order provided; the first absent callback causes `HandlerNotFound(event, callback)` to be raised.

### Component: Package-level export surface

**Import Path:** `from observable import Observable, EventNotFound, HandlerNotFound`

The package root exposes three public names relevant to the event-bus API:
- `Observable`: the event bus class.
- `EventNotFound`: the same class object as `observable.core.EventNotFound`.
- `HandlerNotFound`: the same class object as `observable.core.HandlerNotFound`.

For this repository version, these exception types are raised for invalid `off(...)` calls only. Dispatching an unknown or handlerless event with `trigger(...)` reports failure with `False` rather than using either exception.

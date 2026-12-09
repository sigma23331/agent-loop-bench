Implement the Python repository from scratch in `/workspace/ovld` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`ovld` is a Python library for defining and running overloaded functions and methods through type annotations. Instead of writing manual `isinstance` trees, users register multiple implementations under one function name with `@ovld` or `Ovld()`, and the library resolves the best match at call time across multiple arguments, optional keyword parameters, and method receivers.

The repository is centered on a runtime dispatch engine rather than a CLI or service. Its public interface is the Python API exported from `ovld`, with support for plain functions, class methods via `OvldMC` or `OvldBase`, and extension points for advanced matching. Alongside ordinary type-based dispatch, `ovld` supports value-sensitive rules through dependent types, ordered fallback with `call_next`, recursive overloaded algorithms with `recurse`, and variant copies of an overload set that can be specialized without changing the original definition. The implementation also generates specialized dispatch functions and rewrites overload bodies so dispatch remains fast and stack traces stay readable.

Major workflows in this repository include:
- **Defining overloaded functions** with `@ovld`, priorities, and ambiguity-aware resolution.
- **Building recursive or layered behaviors** using `recurse`, `call_next`, and overload variants.
- **Overloading methods on classes** and extending inherited overload sets explicitly.
- **Matching beyond basic classes** with dependent predicates, literals, deferred external types, exact-type and strict-subclass checks, and dataclass-style protocol matching.
- **Inspecting and integrating dispatch** through resolution display helpers and lower-level maps such as `TypeMap`, `MultiTypeMap`, and `OvldCall`.

## Multiple-dispatch function definitions

`ovld` creates callable overload sets from ordinary Python functions. Each registered implementation contributes a signature derived from its annotations, and the resulting dispatcher selects an implementation across positional and keyword arguments at call time.

### Component: Public entry points for creating overload sets

#### Function: `src.ovld.core.ovld`

**Import Path:** `from ovld import ovld`

**Signature:**
```python
def ovld(fn, priority=0, fresh=False, **kwargs)
```

**Behavior:**
- Supports both `@ovld` and keyword form `@ovld(priority=..., allow_replacement=..., mixins=..., name=..., linkback=..., bootstrap=...)`.
- Repeated definitions with the same function name in the active defining scope attach to the existing overload object for that name; the name in the scope becomes that dispatcher.
- `priority` is stored with the registered implementation and participates in resolution ordering.
- Keyword configuration is only valid when creating a new overload set. Reconfiguring an existing same-name overload raises `TypeError("Cannot configure an overload that already exists")`.
- Without `fresh=True`, calling `ovld(fn)` on a function object outside a decorator-definition context raises `ovld.utils.UsageError` with `"@ovld only works as a decorator."`. With `fresh=True`, it creates a new overload set and registers `fn` directly.
- If the discovered same-name object is not an ovld object, raises `TypeError("@ovld requires Ovld instance")`.

#### Function: `src.ovld.core.Ovld`

**Import Path:** `from ovld import Ovld`

**Signature:**
```python
def Ovld(*args, **kwargs)
```

**Behavior:** Returns an instance of a fresh subclass of the internal dispatcher class `src.ovld.core._Ovld`, so each overload set can specialize its callable/descriptor behavior independently.

Accepted constructor keywords are forwarded to the dispatcher:
- `mixins=[]`: existing ovld objects whose methods are included.
- `bootstrap=None`: when `None`, inferred from the first registered function; a first parameter named `self` enables method/descriptor mode. `bootstrap=False` forces function-style behavior.
- `name=None`: explicit display name used by `repr`, generated method names, and inspection output.
- `linkback=False`: whether parent mixin updates propagate to children.
- `allow_replacement=True`: whether later registrations with the same extracted signature replace earlier ones.

#### Function: `src.ovld.core.is_ovld`

**Import Path:** `from ovld import is_ovld`

**Signature:**
```python
def is_ovld(x)
```

**Returns:** `True` iff `x` is an instance of `src.ovld.core._Ovld`; otherwise `False`.

### Component: Dispatcher object contract (`src.ovld.core._Ovld`)

`src.ovld.core._Ovld` is the internal owner class for overload sets returned by `ovld` and `Ovld()`. It stores local registrations, inherited mixins, child copies, `bootstrap`, `name`, `shortname`, `_compiled`, `_locked`, and `allow_replacement` state.

**Observable metadata:**
- Before an explicit or inferred name exists, `repr(obj)` is `<Ovld {hex-id}>`; once named, it is `<Ovld {name}>`.
- On first registration, if no explicit `name=` was supplied, `name` becomes `"{fn.__module__}.{fn.__qualname__}"`, `shortname` and `__name__` become `fn.__name__`, and `__qualname__`, `__module__`, and the main doc text are copied from the first function.
- `__doc__` is maintained as a summary of registered overload signatures and per-overload docstrings. `__signature__` is a generic `(*args, **kwargs)` shape for function-style overloads and `(self, *args, **kwargs)` for method-style overloads.

**Callable, descriptor, and indexing behavior:**
- Calling an ovld object compiles lazily if needed, resolves from runtime argument types, and invokes the selected implementation.
- In method mode, accessing through a class returns the ovld object itself; accessing through an instance returns a bound-call wrapper cached in `obj.__dict__[shortname]`.
- `obj[t]` compiles lazily and returns the compiled implementation registered/resolved for a type key; a non-tuple key is treated as a one-element tuple. Returned implementation names use signature formatting such as `f[int]`, `f[float]`, or `f[*, k: str]` when the overload set is named.

### Component: Registration and annotation normalization

#### Method: `src.ovld.core._Ovld.register`

**Signature:**
```python
def register(self, fn=None, priority=0)
```

Registers `fn` and returns `self`; if `fn is None`, returns a decorator that registers with the given priority.

**Behavior:**
- Extracts a dispatch signature from positional, positional-or-keyword, and keyword-only parameters. A first parameter named `self` marks method mode and is not part of the dispatch key.
- Missing annotations and `typing.Any` normalize to `object`; plain `type` normalizes to `type[object]`; `typing.Annotated[T, ...]` normalizes to `T`; string annotations are evaluated in the function globals; tuple annotations such as `(int, float)` behave as union-like alternatives; `typing.Union`, `Optional`, `Literal`, and `type[T]` are accepted and normalized for the dispatch machinery.
- `*args` and `**kwargs` are not supported and raise `TypeError("ovld does not support *args")` or `TypeError("ovld does not support **kwargs")`.
- Unsupported generic annotations raise `TypeError` with the message prefix `ovld does not accept generic types except type, Union, Optional, Literal, but not:`.
- With `allow_replacement=True`, a later registration with the same extracted signature replaces the earlier function. With `allow_replacement=False`, duplicate signatures raise `TypeError("There is already a method for <signature>")`.
- Default values affect whether arguments are required for the generated call shape; type specificity comes from annotations. Keyword-only parameter names are part of the dispatch signature.

#### Method: `src.ovld.core._Ovld.unregister`

**Signature:**
```python
def unregister(self, fn)
```

Removes registrations whose stored function object is exactly `fn`, keeps all others, returns `None`, and updates/recompiles this overload set and linked children as needed.

### Component: Compilation, lifecycle, copies, and variants

#### Method: `src.ovld.core._Ovld.compile`

**Signature:**
```python
def compile(self)
```

Finalizes the dispatcher for runtime calls. Compilation is triggered lazily by calling the overload, binding it as a descriptor, indexing it, or using `resolve`, `next`, `display_methods`, or `display_resolution`. If registrations change after compilation, the dispatcher is rebuilt before subsequent use.

Compilation also validates argument-shape consistency across overloads. Inconsistent reuse of a parameter name in different positional indexes raises `TypeError` containing `declared in different positions by different methods`; mixing a name between positional and keyword-only use raises `TypeError` containing `declared in a positional and keyword setting by different methods`.

Parent mixin locking is observable: an ordinary child copy can cause parent mixins to become locked against later modification once used/compiled; a `linkback=True` child is registered with its parent so later parent updates propagate to the child instead of using that isolation lock.

#### Method: `src.ovld.core._Ovld.copy`

**Signature:**
```python
def copy(self, mixins=[], linkback=False)
```

Returns a fresh ovld object preserving the original `bootstrap` mode and using mixins `[self, *mixins]`. New registrations on the copy do not mutate the original. With `linkback=True`, later parent updates are propagated to the copy.

#### Method: `src.ovld.core._Ovld.variant`

**Signature:**
```python
def variant(self, fn=None, priority=0, **kwargs)
```

Creates `self.copy(**kwargs)`. If `fn is None`, returns a decorator that registers one new function on the copy with `priority`; otherwise registers `fn` immediately and returns the new ovld object.

### Component: Lookup and inspection helpers

#### Method: `src.ovld.core._Ovld.resolve`

**Signature:**
```python
def resolve(self, *args)
```

Returns the implementation that would be selected for the provided runtime arguments without invoking it. For free-function overloads this is the raw implementation; for bound method overloads the corresponding bound-call wrapper returns a bound callable. Missing or ambiguous resolution raises `TypeError` through the normal dispatch error path.

#### Method: `src.ovld.core._Ovld.next`

**Signature:**
```python
def next(self, *args)
```

Calls the next matching implementation after the current caller in priority/specificity order. This supports fallback flows used by `call_next`-style code; if no lower-ranked match exists, normal dispatch failure raises `TypeError`.

#### Methods: `src.ovld.core._Ovld.display_methods` and `src.ovld.core._Ovld.display_resolution`

**Signatures:**
```python
def display_methods(self)
def display_resolution(self, *args, **kwargs)
```

`display_methods()` prints registered implementations in descending priority order with signature names and source locations. `display_resolution()` prints the ranked resolution trace for a concrete call, including keyword arguments, and ends with a `Resolution:` summary line. Detailed ranking and ambiguity markers are part of the dispatch-resolution behavior.

## Dispatch resolution and ambiguity handling

`ovld` resolves calls by finding all overloads whose annotated argument tuple can accept the supplied positional and keyword arguments, then applying explicit priority and type-specificity ordering. The same resolver reports no-match and ambiguity failures and provides display helpers for registered methods and concrete resolution traces.

### Component: Resolution APIs on overloaded callables

**Import Path:** `from ovld import ovld, Ovld`

Objects created by `@ovld` or `Ovld()` expose these methods. Each method compiles the overload set lazily if it has not already been compiled.

#### Method: `resolve`

```python
def resolve(self, *args): ...
```

**Returns:** the implementation that would be called for the supplied runtime arguments, without invoking it. For a free overloaded function this is the selected function object; for an overloaded bound method, the bound-call wrapper returns a method already bound to the instance.

**Raises:** the same dispatch `TypeError` that a normal call would raise for no match or ambiguity.

**Bound method companion:** `OvldCall` is publicly exported as `from ovld import OvldCall`; its relevant contract here is `resolve(self, *args)`, which performs the same lookup and returns the selected implementation bound to `self.obj`.

#### Method: `display_methods`

```python
def display_methods(self): ...
```

Prints registered implementations in descending priority order. Each entry is two lines: a left-aligned priority label such as `[10]` or `[0]` in a six-character field followed by the bold method name, then an indented source line of the form `@ filename:lineno`. Method names use the adapted overload-name format, such as `f[*]`, `f[int]`, or `f[*, k: str]`. The actual output includes ANSI styling around method names.

#### Method: `display_resolution`

```python
def display_resolution(self, *args, **kwargs): ...
```

Prints the ranked candidate groups for one concrete call. Positional arguments are transformed into dispatch keys, and keyword arguments participate as `(keyword_name, transformed_type)` entries; required keyword names must be present for a candidate to match.

Visible output contract:
- Candidate lines begin with a marker: `#n` for viable ordered matches, `!=` for candidates rejected by dependent checks, `==` for ambiguous matching candidates, and `--` for candidates shown after ambiguity has already blocked the lower chain.
- Candidate level labels are formatted as `[priority:specificity]`; specificity components are dot-joined, for example `[0:0]`, `[0:2]`, or `[0:0.0]` for a positional plus keyword match.
- Candidate groups are printed in handler-name order within a group.
- A source line follows each candidate line, and ANSI colors are present in actual output.
- The final line starts with `Resolution:`. With a selected first method, it says `<method_name> will be called first.` If any displayed group has multiple matching ambiguous methods, append exactly ` There is ambiguity between multiple matching methods, marked '=='.` If nothing matches, the message is `No method will be called.`

### Component: Low-level multi-argument map

**Import Path:** `from ovld import MultiTypeMap`
**Companion Import Path:** `from ovld.core import Signature`

`MultiTypeMap` is the public dict-like resolver used underneath overloaded callables. It may also be used directly with `Signature` objects.

#### Class: `Signature`

```python
Signature(
    types: tuple,
    req_pos: int,
    max_pos: int,
    req_names: frozenset,
    vararg: bool,
    priority: float,
    is_method: bool = False,
    arginfo: list = <empty-list factory>,
)
```

Minimal field meaning for direct `MultiTypeMap.register(...)` usage:
- `types`: dispatch key tuple. Positional arguments are plain type-like keys; keyword-only arguments are represented as `(name, type_key)` pairs.
- `req_pos` / `max_pos`: minimum and maximum accepted positional arity.
- `req_names`: keyword names that must be present.
- `vararg`: whether the signature accepts additional positional arguments.
- `priority`: explicit priority; higher priority dominates lower priority regardless of specificity.

#### Class: `MultiTypeMap`

```python
class MultiTypeMap(dict):
    def __init__(self, name: str = "_ovld", key_error=KeyError): ...
    def register(self, sig: Signature, handler): ...
    def resolve(self, obj_t_tup: tuple) -> bool: ...
```

**Construction:** `name` is used for generated dependent-dispatch names. `key_error` is an exception factory; default direct use raises `KeyError`, while normal overloaded callables install a factory that produces user-facing `TypeError`s.

**Registration:** `register(sig, handler)` records `handler` for `sig.types`, stores `sig.priority`, detects dependent matchers for runtime predicate filtering, and clears cached resolutions. Handlers need not be callable for basic lookup, but display helpers require handler-like objects with names and code locations.

**Lookup:** The primary direct lookup API is ordinary dictionary access: `tm[key_tuple]`.
- On success, it returns the selected handler and memoizes that successful resolution in the dict itself, so the key is present afterward.
- Any later `register(...)` invalidates memoized resolutions by clearing the dict cache.
- Empty tuple lookup `tm[()]` returns the registered zero-argument handler. If there is no zero-argument handler, the configured key error is raised.
- With the default `key_error=KeyError`, no matching candidate raises `KeyError(key_tuple, ())`; ambiguity raises `KeyError(key_tuple, group)`, where `group` contains candidate triples `(handler, priority, specificity_tuple)`.

**`resolve(obj_t_tup)`:** populates the same cache entries used by `tm[obj_t_tup]` and returns `True` when resolution succeeds. Callers normally use dict lookup unless they specifically need to force cache population.

**Transforming runtime values:** the resolver’s transform step maps generic aliases such as `list[int]` to `type[list[int]]`, `typing.Any` to `type[object]`, class objects to `type[Class]`, and ordinary values to `type(value)`. The same transform is used for positional and keyword arguments.

### Component: Ranking, fallback, and error contracts

Resolution uses a partial order, not simply the largest total specificity score. Higher `priority` always wins over lower `priority`. Among equal-priority candidates, one candidate dominates another only when it is at least as specific on every dispatch component and strictly more specific on at least one component. Incomparable candidates remain in the same group and are ambiguous if that group is selected.

Behavioral guarantees:
- `(Mammal, object)` beats `(Animal, object)` for a `(Cat, int)` lookup.
- `(Mammal, object)` and `(object, Animal)` are incomparable for `(Cat, Robin)`, so both are reported as ambiguous candidates.
- Identical signatures with different priorities select the higher-priority handler.
- A less-specific type can win through priority; for example a priority-`1` `Bird` handler beats a priority-`0` `Robin` handler for `Robin`.

Dependent matchers participate in the same group ordering but are checked against runtime values after type/refinement filtering. If no dependent handler in a group passes its predicate, resolution continues to the next lower-ranked group. If exactly one passes, it is selected. If several pass in the same group, that group is ambiguous.

For normal `ovld` callables, dispatch failures are reported as `TypeError`:
- No match: `No method in <Ovld ...> for argument types [<types>]`
- Ambiguity begins with `Ambiguous resolution in <Ovld ...> for argument types [<types>]`, includes `Candidates are:` lines formatted as `* <name>  (priority: <prio>, specificity: <list>)`, and ends with `Note: you can use @ovld(priority=X) to give higher priority to an overload.`

Specificity ordering is based on subclass/refinement relationships across the argument tuple, including dependent-type refinements where applicable; it intentionally preserves cross-argument ambiguities instead of silently following Python class MRO tie-breaking.

## Recursive and layered overload flows

Recursive and layered flows let an overload implementation call back into the active dispatcher, continue to lower-ranked implementations, or clone an overload set and specialize only selected cases. These features are user-visible through `recurse`, `call_next`, and methods on overload objects created by `Ovld()` or `@ovld`.

### Component: Recursive calls with `recurse`

**Import Path**: `from ovld import recurse`

#### Sentinel: `recurse`

**Signature:**
```python
recurse(*args, **kwargs)
```

**Behavior:**
- `recurse(...)` is valid only from inside a function registered on an overload object. It behaves like calling the current active overload set with the supplied positional and keyword arguments.
- Recursive calls are variant-aware: if a copied/variant overload is executing an inherited recursive implementation, the recursive step targets that copy/variant rather than the original parent overload.
- Recursive self-calls made by referring to the current overload object from inside one of its own registered functions are adapted with the same active-overload behavior. This matters for recursive bodies that call `f(x)` instead of spelling `recurse(x)`.
- Supported recursive forms include plain overloaded functions, overloaded instance methods, local aliases of `recurse`, references captured through nested closures, multiple positional arguments, and keyword-only forwarding such as `recurse(x, factor=factor)`.

**Raises:**
- `ovld.utils.UsageError` with exact message `recurse() can only be used from inside an @ovld-registered function.` when called outside an overload body.
- Accessing attributes on the exported sentinel outside an overload body raises the same `UsageError` message.

### Component: Layered fallback with `call_next` and `.next(...)`

**Import Path**: `from ovld import call_next`

#### Sentinel: `call_next`

**Signature:**
```python
call_next(*args, **kwargs)
```

**Behavior:**
- `call_next(...)` is valid only as a direct call inside a registered overload implementation. It invokes the next applicable implementation after the currently running one.
- “Next” uses the same global dispatch ordering as normal resolution: explicit priority dominates type specificity, and unordered matches remain ambiguous.
- The next-step lookup is based on the newly supplied arguments, not necessarily the original call arguments. An implementation may transform values or even change runtime types before delegating, e.g. an `int` handler may continue with a `str` argument.
- Fallback may be chained through multiple implementations. Each step continues below the current implementation in the ordered candidate list for the call shape supplied to that step.
- Keyword arguments supplied to `call_next` are forwarded as part of the dispatch call shape, matching normal keyword-aware overload dispatch.

**Raises:**
- `ovld.utils.UsageError` with exact message `call_next() can only be used from inside an @ovld-registered function.` when called outside an overload body.
- `ovld.utils.UsageError` with exact message `call_next should be called right away` if `call_next` is referenced indirectly, such as assigning it to another variable and calling that alias. This error is produced when the overload body is adapted/compiled; because compilation may be lazy, it is not required to occur at decoration time.
- If no lower-ranked applicable implementation exists, or the lower-ranked continuation is ambiguous, the fallback raises the same normal dispatch `TypeError` that unresolved or ambiguous overload resolution would raise.

#### Method: overload object `.next`

**Available on**: overload objects returned by `Ovld()` or `@ovld`; bound overloaded methods expose the same operation as `self.method.next(...)`.

**Import Path**: `from ovld import Ovld, ovld`

**Signature:**
```python
def next(self, *args)
```

**Behavior:**
- Calls the next applicable implementation after the caller, using the same priority-then-specificity ordering as `call_next`.
- The supplied `*args` determine the continuation’s dispatch key, so `.next(str(x))` can continue into a `str` overload even when the current implementation was selected for `int`.
- On a bound overloaded method, `.next(...)` automatically preserves and reuses the bound instance; user code calls `self.perform.next(x)`, and the selected lower implementation receives the same `self`.
- Bottoming out with no continuation raises the ordinary dispatch `TypeError` for the new argument shape.

### Component: Copying and variants of overload sets

**Import Path**: `from ovld import Ovld, ovld`

These APIs are methods on overload objects created by `Ovld()` or by decorating functions with `@ovld`.

#### Method: overload object `.copy`

**Signature:**
```python
def copy(self, mixins=[], linkback=False)
```

**Parameters:**
- `mixins`: optional additional overload objects whose registered methods should be layered into the copy after the original parent.
- `linkback`: when `False` (default), the copy consumes inherited methods without staying update-linked to the parent; when `True`, later parent updates are propagated to the child copy.

**Returns:**
- A fresh overload object that initially inherits the parent’s registrations plus any extra `mixins`.

**Behavior:**
- Registering new methods on the copy does not mutate the original parent.
- Local registrations on the copy override inherited registrations with the same signature, following the normal duplicate-signature replacement rule for the child’s effective overload set.
- For a non-linkback copy, once the child has compiled/used inherited methods, the parent can become locked against later modification. Attempting to register or unregister on such a locked parent raises `Exception` with a message of the form `ovld <Ovld ...> is locked for modifications`.
- For `copy(linkback=True)`, later parent registrations remain allowed and become visible to the child. Child-local overloads still take precedence over inherited parent overloads, so a child override is not displaced by a later parent method for the same signature.

#### Method: overload object `.variant`

**Signature:**
```python
def variant(self, fn=None, priority=0, **kwargs)
```

**Parameters:**
- `fn`: optional implementation to register on the new variant when used as `@base.variant`.
- `priority`: registration priority for `fn`; default `0`.
- `**kwargs`: forwarded to `.copy(...)`, including `mixins=[...]` and `linkback=True`.

**Returns and behavior:**
- Creates a copied overload set, then optionally registers one new implementation on that copy.
- If `fn is None`, returns a decorator that registers the decorated function on the new variant using `priority`.
- If `fn` is provided, registers it and returns the new variant overload object.
- A variant inherits recursive structure from the parent while allowing selected leaves or wrappers to be replaced. If the variant registers a method with the same signature as an inherited method, the variant’s method wins for calls on the variant only.
- `variant(mixins=[...])` layers additional overload sets into the copied variant before applying the variant-local registration.

### Component: Adaptation support for recursive and fallback bodies

During overload compilation, registered functions that refer to `recurse`, `call_next`, or the active overload object are adapted so those references dispatch through the active overload set and preserve method binding. If source recovery is required for such adaptation but the function’s source cannot be read, compilation raises `OSError` with text beginning `ovld is unable to rewrite ... because it cannot read its source code.` and advising the user to avoid `recurse()/call_next()` if the source issue cannot be fixed.

## Method overloading on classes

`ovld` supports overloaded instance methods through the public class-building entry points `OvldMC` and `OvldBase`, with explicit subclass extension via `extend_super`. The same dispatch, priority, specificity, recursion, and fallback rules used for overloaded functions apply to methods, except that a leading `self` parameter is bound to the instance and is not part of the dispatch key.

### Component: Class construction and bound method dispatch

#### Class: `src.ovld.core.OvldMC`

**Import Path:** `from ovld import OvldMC`

**Signature:**
```python
class OvldMC(type):
    def create_subclass(cls, *bases, name=None): ...
```

**Description:**
`src.ovld.core.OvldMC` is the metaclass for classes whose methods may be overloaded by repeating the same method name in a class body. Repeated definitions of the same method name in one `OvldMC` class are collected into one overload set automatically; individual definitions may be plain `def` methods or may already be decorated with `@ovld(...)`, and both forms participate in the same method overload set.

**Method dispatch contract:**
- A callable is treated as a method overload only when its first parameter is literally named `self`. That `self` parameter is excluded from the dispatch signature and is supplied by descriptor binding.
- Accessing an overloaded method on an instance returns a bound callable wrapper, not a raw function. Calling that wrapper dispatches on the arguments after `self` and invokes the selected implementation with the instance as `self`.
- The bound method wrapper supports at least:
  ```python
  bound_method(*args, **kwargs)
  bound_method.next(*args)
  bound_method.resolve(*args)
  ```
  `.next(...)` continues to the next matching method after the current implementation according to the same priority/specificity order used by `call_next`; `.resolve(...)` returns the selected implementation already bound to the instance.
- Recursive calls such as `self.perform(x)` and fallback calls such as `self.perform.next(x)` must remain inside the bound method dispatch machinery.

**Subclassing behavior:**
- If a subclass does not redefine an overloaded method name, it inherits the parent overload set normally.
- If a subclass defines a same-named method without `@extend_super`, the new subclass attribute is treated as the subclass’s own definition rather than an automatic extension of the inherited overload set.
- To add overloads to an inherited overloaded method, the subclass or mixin contribution must be marked with `@extend_super`. Added overloads are valid for the subclass produced by that class construction path; they do not mutate the base class’s method set.
- Multiple inheritance can combine inherited overloaded methods and marked extension contributions. Plain mixin classes may contribute to an inherited overloaded method when their same-named contribution is marked with `@extend_super`.

#### Convenience base: `OvldBase`

**Import Path:** `from ovld import OvldBase`

`OvldBase` is the public convenience base class for the same workflow as `class C(metaclass=OvldMC)`. Classes inheriting from `OvldBase` may define repeated same-name methods, use `@ovld(...)` on individual overloads, use `@extend_super` in subclasses or mixins, and access `create_subclass` through the inherited metaclass behavior.

### Component: Explicit subclass extension

#### Function: `src.ovld.core.extend_super`

**Import Path:** `from ovld import extend_super`

**Signature:**
```python
def extend_super(fn): ...
```

**Parameters:**
- `fn`: either a plain method function or an existing ovld object produced by `@ovld` / `Ovld` registration.

**Returns:**
An ovld object marked so `OvldMC` class construction treats it as an extension of an inherited same-named overloaded method.

**Behavior:**
- When applied to a plain function, `extend_super` first converts it into a fresh overloaded method definition, then marks it as a superclass extension.
- When applied to an existing ovld object, it marks and returns that ovld object. This supports stacked decorator usage such as placing `@extend_super` outside an `@ovld(priority=...)` method definition.
- During class construction, a marked method of the same name starts from the inherited overloaded method set, copies/combines it for the subclass, and adds the marked overloads. The base class remains unchanged.
- The supported contract is extension of an inherited same-named overloaded method; do not rely on `extend_super` to create unrelated methods when no inherited overloaded method exists.

### Component: Programmatic subclass assembly

#### Method: `src.ovld.core.OvldMC.create_subclass`

**Signature:**
```python
def create_subclass(cls, *bases, name=None): ...
```

**Parameters:**
- `*bases`: additional base classes or mixins to include after `cls`.
- `name`: optional class name for the generated subclass. If omitted or falsey, the generated class name is `"UnnamedOvld"`.

**Returns:**
A newly created class whose base order is `cls` followed by the supplied `*bases`, built with the same overload-aware metaclass preparation rules as a normal `OvldMC`/`OvldBase` class definition.

**Behavior:**
- The returned class is immediately usable for overloaded method dispatch, including inherited parent overloads and marked mixin/subclass contributions.
- Plain mixin classes and `OvldBase`/`OvldMC` classes can be supplied as extra bases.
- For a mixin method to extend an inherited overloaded method of the same name during `create_subclass`, that contribution must be marked with `@extend_super`.
- Because `create_subclass` uses the same class-construction rules as `OvldMC`, method calls on instances of the generated class use the same bound wrapper behavior, including `.next(...)` and `.resolve(...)`.

### Component: Relationship to other overload features

Method overload sets created by `src.ovld.core.OvldMC`, `OvldBase`, or `src.ovld.core.extend_super` use the same registration and resolution semantics as ordinary ovld functions: priorities can override specificity, ambiguity and no-match errors are raised by the same resolver, and method bodies may use bound recursive calls or bound fallback chains through `self.method(...)` and `self.method.next(...)`.

## Dependent and value-based matching

Dependent matching lets an overload annotation refine an ordinary type bound with a runtime predicate, so dispatch can distinguish values such as `0`, strings with a prefix, mappings containing keys, or containers of particular lengths. These matchers enter the same annotation-normalization and resolution pipeline as ordinary `@ovld` annotations; matching dependent candidates are treated as refinements of their bound and are then filtered by their value predicate.

### Component: Public dependent annotation forms

#### Annotation factory: `src.ovld.dependent.Dependent`

**Import Path**: `from ovld.dependent import Dependent`

**Signature:**
```python
class Dependent:
    def __class_getitem__(cls, item): ...
```

`Dependent[bound, matcher]` returns a `DependentType` instance usable directly as an annotation. `bound` is the required type bound. `matcher` may already be a dependent matcher instance, such as `Equals(0)`, `StartsWith("x")`, `Bounded(0, 10)`, `HasKeys("a")`, `Length(3)`, `MinLength(5)`, `Nonempty`, `Truey`, or `Falsey`; if it is an ordinary predicate callable, it is wrapped as a dependent check. The result is not a wrapper class: it is the matcher rebound to `bound`.

Parametrized matcher instances that already have a bound, especially `Equals(value)`, may also be used directly as annotations, e.g. `x: Equals(0)`. `typing.Literal[value]` is normalized to equality matching for the first literal value in the annotation, so `Literal[0]` behaves like an equality-dependent annotation for `0`.

Unbound dependent matchers cannot be used directly as annotations. Registration/annotation normalization raises `ovld.utils.UsageError` with the exact message:
`Dependent type {t} has not been given a type bound. Please use Dependent[<bound>, {t}] instead.`
This applies to exported unbound matcher instances such as `Truey`, `Falsey`, and `Nonempty` unless they are written as `Dependent[bound, Truey]`, etc.

#### Supporting protocol: `src.ovld.dependent.DependentType`

`src.ovld.dependent.DependentType` is the base/protocol for dependent matchers. A matcher has a `bound`, a `with_bound(new_bound)` operation that returns an equivalent matcher for a different bound, and a `check(value)` predicate. Matchers may define an ordering relation with other dependent matchers; that ordering participates in overload specificity. A dependent matcher is considered more specific than its plain bound during dispatch, and if several unordered dependent candidates pass for the same value, dispatch raises the normal ambiguous-resolution `TypeError`.

### Component: Parametrized matcher classes

All parametrized matcher classes below share these object contracts: construction stores positional parameters and an optional keyword-only `bound`; `__class_getitem__` supports bracket construction such as `Equals[0]`; equality compares concrete matcher class, parameter tuple, and bound; hashing is compatible with equality; `str(...)` and `repr(...)` render as `ClassName(repr(param1), repr(param2), ...)` such as `Equals(0)`, `StartsWith('hell')`, or `Bounded(0, 10)`.

#### Class: `src.ovld.dependent.Equals`

**Import Path**: `from ovld.dependent import Equals`

**Signature:**
```python
class Equals:
    exclusive_type = True
    def __init__(self, *parameters: object, bound=None): ...
    def check(self, value: object) -> bool: ...
```

**Method:** `src.ovld.dependent.Equals.check`
```python
def check(self, value: object) -> bool
```
Returns `value == self.parameter`, where `self.parameter` is the first stored parameter.

**Behavior:** `Equals(value)` defaults its bound to `type(value)` and matches exactly that value by equality. `Equals[0]` is equivalent to `Equals(0)`. `Equals(0) == Equals(0)`, `Equals(0) != Equals(1)`, and `str(Equals(0)) == "Equals(0)"`. Equality-based matchers use the matched value as an exclusive dispatch key, so many literal/equality overloads can be resolved without testing unrelated equality predicates.

#### Class: `src.ovld.dependent.StartsWith`

**Import Path**: `from ovld.dependent import StartsWith`

**Signature:**
```python
class StartsWith:
    def __init__(self, *parameters: object, bound=None): ...
    def check(self, value: object) -> bool: ...
```

**Method:** `src.ovld.dependent.StartsWith.check`
```python
def check(self, value: object) -> bool
```
Returns `value.startswith(self.parameter)`.

**Behavior:** `StartsWith(prefix)` defaults its bound to `type(prefix)`, normally `str` for string prefixes. Overlapping prefixes do not establish an automatic specificity order: if `StartsWith("hell")` and `StartsWith("hello")` both match the same value and no priority or other specificity breaks the tie, dispatch raises an ambiguous-resolution `TypeError`.

#### Class: `src.ovld.dependent.Bounded`

**Import Path**: `from ovld.dependent import Bounded`

**Signature:**
```python
class Bounded:
    def __init__(self, *parameters: object, bound=None): ...
    def check(self, value: object) -> bool: ...
    def __lt__(self, other: object) -> bool: ...
```

**Behavior:** `Bounded(min, max)` defaults its bound to `type(min)` and matches inclusively with `min <= value <= max`. `Bounded(0, 10) == Bounded(0, 10)`.

Its ordering is containment-based for specificity: `self < other` is true when `self` covers all of `other` and extends strictly farther on at least one side. Concretely, for `(smin, smax)` and `(omin, omax)`, the wider matcher is less specific when `(smin < omin and smax >= omax) or (smin <= omin and smax > omax)`. This makes `Bounded(0, 10) < Bounded(2, 6)` true, so a narrower matching interval wins over a wider one at the same priority.

#### Class: `src.ovld.dependent.HasKeys`

**Import Path**: `from ovld.dependent import HasKeys`

**Signature:**
```python
class HasKeys:
    def __init__(self, *parameters: object, bound=None): ...
    def check(self, value: object) -> bool: ...
```

**Behavior:** Matches any value for which every stored key satisfies `key in value`. It does not require a `Mapping` subclass; the value only needs to support membership checks. `HasKeys` does not impose ordering between overlapping key sets, so multiple matching key predicates can remain ambiguous.

### Component: Length and truthiness matchers

#### Function: `src.ovld.dependent.Length`

**Import Path**: `from ovld.dependent import Length`

**Signature:**
```python
def Length(n: object) -> object
```

Returns a `src.ovld.dependent.LengthRange` matcher with exact-length semantics: it matches values where `len(value) == n`. It is intended for bound annotations such as `Dependent[list, Length(3)]`.

#### Function: `src.ovld.dependent.MinLength`

**Import Path**: `from ovld.dependent import MinLength`

**Signature:**
```python
def MinLength(n: object) -> object
```

Returns a `src.ovld.dependent.LengthRange` matcher with lower bound `n` and no finite upper bound (`math.inf`), so it matches values where `len(value) >= n`. It is intended for bound annotations such as `Dependent[list, MinLength(5)]`.

#### Supporting return type: `src.ovld.dependent.LengthRange`

`src.ovld.dependent.LengthRange` is the matcher object produced by `Length` and `MinLength`. Its predicate applies `len(value)` and accepts values whose length is between its stored minimum and maximum inclusive. It shares the parametrized matcher string/equality behavior described above.

#### Exported matcher instance: `src.ovld.dependent.Nonempty`

**Import Path**: `from ovld.dependent import Nonempty`

**Signature:**
```python
Nonempty: object
```

`Nonempty` is an exported dependent matcher instance, not a callable factory. Use it as `Dependent[bound, Nonempty]`. It matches values where `len(value) > 0`, and `str(Nonempty)` / `repr(Nonempty)` is `"Nonempty"`.

#### Exported matcher instance: `src.ovld.dependent.Truey`

**Import Path**: `from ovld.dependent import Truey`

**Signature:**
```python
Truey: object
```

`Truey` is an exported dependent matcher instance, not a callable factory. Use it as `Dependent[bound, Truey]`. It matches values where `bool(value)` is true, and `str(Truey)` / `repr(Truey)` is `"Truey"`.

#### Exported matcher instance: `src.ovld.dependent.Falsey`

**Import Path**: `from ovld.dependent import Falsey`

**Signature:**
```python
Falsey: object
```

`Falsey` is an exported dependent matcher instance, not a callable factory. Use it as `Dependent[bound, Falsey]`. It matches values where `not bool(value)` is true, and `str(Falsey)` / `repr(Falsey)` is `"Falsey"`. A tighter bound still participates in ordinary specificity: for example, a falsey matcher bound to `int` wins over a falsey matcher bound to `object` for `0`.

### Component: Dispatch-facing behavior and exports

Canonical imports for value matchers are from `ovld.dependent`; the top-level `ovld` package re-exports `Dependent` and `DependentType` but not `Equals`, `StartsWith`, `Bounded`, `HasKeys`, `Length`, `MinLength`, `Nonempty`, `Truey`, or `Falsey`.

Dependent candidates first require their bound to be compatible with the runtime argument, then apply their predicate. Matching dependent annotations refine plain bound annotations, so a matching dependent overload is preferred over an ordinary overload on the bound unless priority or more-specific dispatch rules dictate otherwise. If no dependent predicate matches, dispatch can fall back to a non-dependent overload on the same bound; if multiple unordered dependent predicates match, the same ambiguous-resolution `TypeError` behavior used by ordinary overload ambiguity applies.

## Advanced type matcher support

Advanced matcher support lets `ovld` annotations describe richer runtime categories than ordinary concrete classes: structural/protocol-like class predicates, dataclasses, deferred external classes, exact-class and strict-subclass constraints, unions inside advanced annotations, and dispatch on class objects or generic aliases passed as values.

### Component: Custom class-based matcher factories

#### `src.ovld.types.class_check`

**Import Path:** primary/tested `from ovld.types import class_check`; also exported by `from ovld import class_check`.

**Signature:**
```python
def class_check(condition: callable) -> type: ...
```

**Parameters:**
- `condition`: callable receiving a candidate class object and returning truthy/falsey for whether that class should be considered a match.

**Returns:**
- A synthetic annotation-usable matcher class. The returned class has `__name__ == condition.__name__`.

**Notes (Logic & Behavior):**
- The factory can be used directly or as a decorator: `@class_check def B_(cls): ...` binds `B_` to the matcher class itself, not to a wrapper function.
- An overload parameter annotated with the returned matcher matches ordinary instances whose concrete class satisfies `condition(type(instance))` through subclass-style checks. Class objects themselves are matched through `type[...]` annotations, not by treating a bare matcher annotation as a class-object matcher.
- Matcher classes participate in the same priority, specificity, and ambiguity rules as normal annotations. A concrete class overload can therefore beat a broader predicate matcher when both apply.

#### `src.ovld.types.parametrized_class_check`

**Import Path:** primary/tested `from ovld.types import parametrized_class_check`; also exported by `from ovld import parametrized_class_check`.

**Signature:**
```python
def parametrized_class_check(fn: callable) -> type: ...
```

**Parameters:**
- `fn`: callable receiving `(candidate_class, *parameters)` and returning whether the candidate class matches those parameters.

**Returns:**
- A factory object whose public use is subscription syntax. The returned object is not itself the final matcher; `Matcher[arg]` or `Matcher[arg1, arg2]` produces an annotation-usable matcher class.

**Notes (Logic & Behavior):**
- A single non-tuple subscription argument is treated as one parameter; multiple parameters use `Matcher[a, b]`.
- The generated matcher class has a user-visible name formatted as `fn.__name__` plus bracketed parameter names/representations, e.g. `Exactly[Fruit]`. Type parameters use their `__name__`; other parameters use `repr(...)`.
- `src.ovld.types.Exactly` and `src.ovld.types.StrictSubclass` are built on this public factory pattern.

### Component: Built-in class constraints

#### `src.ovld.types.Exactly`

**Import Path:** primary/tested `from ovld.types import Exactly`; also exported by `from ovld import Exactly`.

**Signature:**
```python
Exactly[base_cls: type] -> type
```

**Behavior:**
- Produces a matcher class that matches exactly `base_cls` and does not match subclasses.
- The generated matcher name is user-visible; for a class `Fruit`, `Exactly[Fruit].__name__ == "Exactly[Fruit]"`.
- In overload dispatch, `x: Exactly[Fruit]` accepts `Fruit()` but not an `Apple()` instance when `Apple` subclasses `Fruit`.

#### `src.ovld.types.StrictSubclass`

**Import Path:** primary/tested `from ovld.types import StrictSubclass`; also exported by `from ovld import StrictSubclass`.

**Signature:**
```python
StrictSubclass[base_cls: type] -> type
```

**Behavior:**
- Produces a matcher class that accepts strict subclasses of `base_cls` and excludes `base_cls` itself.
- Matching requires the candidate to be a class, to be a subclass of `base_cls`, and not to be identical to `base_cls`.
- In overload dispatch, `x: StrictSubclass[Fruit]` accepts an `Apple()` instance when `Apple` subclasses `Fruit`, but not a direct `Fruit()` instance.

#### `src.ovld.types.Dataclass`

**Import Path:** primary/tested `from ovld import Dataclass`; also supported/tested `from ovld.types import Dataclass`.

**Signature:**
```python
class Dataclass(Protocol):
    @classmethod
    def __subclasshook__(cls, subclass: type) -> bool: ...
```

**Behavior:**
- Runtime-checkable protocol for dataclass-shaped classes. A class satisfies it when it has both `__dataclass_fields__` and `__dataclass_params__`.
- An overload annotated with `Dataclass` matches dataclass instances.
- An overload annotated with `type[Dataclass]` matches dataclass classes themselves.
- Non-dataclass values and non-dataclass class objects fall through to broader overloads such as `object` or `type[object]`.
- Because this is a structural matcher, it can be unrelated to other protocols or class-check matchers. If two unrelated abstract matchers both apply and neither dominates, dispatch raises the normal ambiguous-resolution `TypeError`.

### Component: Deferred external-type references

#### `src.ovld.types.Deferred`

**Import Path:** primary/tested `from ovld.types import Deferred`; also exported by `from ovld import Deferred`.

**Signature:**
```python
class Deferred:
    def __class_getitem__(cls, ref: str) -> type: ...
```

**Parameters:**
- `ref`: dotted import path string such as `"package.module.Class"`.

**Returns / Behavior:**
- `Deferred[ref]` represents a class without importing its top-level module at annotation-registration time when that module is not already loaded.
- If the top-level module named by `ref` is already present in `sys.modules`, the subscription returns the real class object immediately; for example, `Deferred["builtins.object"] is object` and `Deferred["builtins.TypeError"] is TypeError`.
- Otherwise it returns a synthetic matcher class named `Deferred[ref]`.
- The synthetic matcher only attempts to import and resolve `ref` when the candidate class comes from the same top-level module. If the candidate class’s top-level module differs, it returns `False` without importing the deferred module.
- Once the external module is imported, existing deferred overloads can start matching instances of the referenced class.

### Component: `type[T]`, unions, generics, and annotation normalization

`ovld` treats annotations of the form `type[T]` as dispatch rules for class objects and generic aliases passed as runtime values.

**Runtime dispatch contract:**
- A class object argument `C` is dispatched as a type argument and can match `type[C]`, `type[Base]`, or broader `type[object]` rules according to subclass specificity.
- A generic alias argument such as `list[int]` is dispatched as a type argument for that alias. `type[list]` matches both `list` and `list[int]`; `type[list[int]]` and `type[list[str]]` are distinct and more specific than `type[list]` for their respective aliases.
- Unrelated type-argument overloads do not accidentally match each other: `type[str]` does not match a runtime argument such as `list`.
- A bare annotation `type` is normalized to the broad type-argument case `type[object]`.
- `typing.Any` used as an ordinary annotation behaves like `object`; `typing.Any` passed as a runtime argument to a `type[...]` dispatcher behaves like `type[object]`.
- Plain non-class, non-generic-alias values still dispatch by their ordinary runtime class, so an `object` overload can catch values that are not type arguments.

**Accepted advanced annotation forms:**
- `typing.Union[...]` and `A | B` are normalized as union matchers. Inside `type[...]`, `type[Union[int, str]]` matches runtime arguments `int` or `str`.
- `typing.Annotated[T, ...]` behaves as `T` for dispatch purposes.
- Non-parameterized generic/protocol origins such as `typing.Iterable` are accepted as broad structural/class-like matchers.
- `type[typing.Iterable[object]]` is accepted and can match compatible generic aliases such as `list[int]`.

All advanced matchers feed into the same dispatch-resolution system as ordinary types: explicit priority is considered first, then specificity. Unrelated structural matchers, protocols, or class checks that all match the same value can remain ambiguous and raise the standard dispatch `TypeError` rather than being forced into Python MRO order.

## Generated fast-path dispatch code

`ovld` compiles each overload set into a concrete Python dispatcher after registration. The key contract is the argument-layout analysis: it decides which arguments can be named, which must remain positional-only, which are optional across the whole overload set, and which dispatch-key entries require the full `map.transform` path instead of plain `type`.

### Component: Argument layout analysis

#### Class: `src.ovld.core.ArgumentAnalyzer`

**Import Path (core-facing):** `from src.ovld.core import ArgumentAnalyzer`

`ArgumentAnalyzer()` is instantiable with no arguments. It is an internal/core-facing helper rather than a top-level `ovld` export, but compiled dispatch depends on its observable layout contract.

**State schema after construction:**
- `name_to_positions`: maps each named argument to the set of canonical locations where that name appeared. Canonical locations are positional indexes (`int`) for positional parameters and the argument name (`str`) for keyword-only parameters.
- `position_to_names`: maps each positional index to the set of names seen at that position; positional-only parameters contribute `None`.
- `counts`: maps each canonical argument key to `[required_count, present_count]`.
- `complex_transforms`: set of canonical keys whose annotation requires `self.map.transform` rather than plain `type` when building the dispatch key.
- `total`: number of functions added.
- `is_method`: `None` initially, then a boolean indicating whether all added definitions are methods with leading `self`.

**Supporting methods:**
- `add(fn)` extracts the function signature, records positional/name relationships, updates required and present counts for each canonical argument, records complex-transform keys, increments `total`, and enforces that all added functions are either method definitions or non-method definitions.
- `add(fn)` raises `TypeError("Some, but not all registered methods define `self`. It should be all or none.")` if method-ness is mixed.
- `lookup_for(key)` accepts a canonical key (`int` positional index or `str` keyword name) and returns exactly `"self.map.transform"` when that key is in `complex_transforms`, otherwise `"type"`.

#### Method: `src.ovld.core.ArgumentAnalyzer.compile`

**Signature:**
```python
def compile(self) -> tuple[list[str], list[str], list[str], list[str], list[str], list[str]]
```

**Returns:** a 6-tuple in this exact order:
```python
(
    strict_positional_required,
    strict_positional_optional,
    positional_required,
    positional_optional,
    keyword_required,
    keyword_optional,
)
```

**Partition rules:**
- Positional slots are processed in increasing position order.
- The longest suffix of positional slots whose name-set contains exactly one string name becomes the named positional section; all earlier positional slots become strict positional.
- Strict positional names are synthesized as 1-based `ARG1`, `ARG2`, ... according to their slot index.
- Named positional and keyword-only entries use the original parameter names.
- Keyword entries are names whose canonical position marker is not an `int`.
- An argument is required only when its required count equals `total`; it is optional if it is absent from some overload or optional in at least one overload.

**Raises:**
- `TypeError("Argument '{name}' is declared in different positions by different methods. The same argument name should always be in the same position unless it is strictly positional.")` when one argument name appears in multiple positional indexes.
- `TypeError("Argument '{name}' is declared in a positional and keyword setting by different methods. It should be either.")` when a name is used both positionally and keyword-only.

### Component: Observable compiled dispatch behavior

When an overload set is compiled, `_Ovld.compile()` creates a fresh `src.ovld.core.ArgumentAnalyzer`, adds every registered implementation, stores it as `self.argument_analysis`, and installs a generated `__call__` based on the compiled layout.

The installed dispatcher is a real Python callable with concrete parameter kinds: strict positional slots are positional-only synthetic parameters, named positional slots may be called by name when the analyzed layout allows it, optional slots use an internal missing-value sentinel, and keyword-only entries are real keyword-only parameters. Keyword arguments contribute dispatch-key entries shaped as `(name, transformed_type)`, and optional keywords participate in lookup and forwarding only when supplied.

For ordinary overloads, the resolved implementation is called with the supplied user arguments. For overloaded methods, the generated dispatcher is installed on the bound-call wrapper path and invokes the resolved method with the bound object prepended. Dependent-type resolution uses the same analyzed argument names/keys for its second-stage fast path: exclusive keyed dependents may dispatch by key, exclusive ordered dependents fall through in order, and non-exclusive dependent groups return the unique match or raise the configured ambiguity error when several predicates match.

## Function rewriting and trace-friendly execution

`ovld` adapts registered overload implementations so recursive and fallback calls keep using the active dispatcher while stack traces and profiler output show meaningful dispatcher and signature names. This section focuses on the observable rewrite and naming contracts; generated dispatcher argument-shape details are covered by the generated fast-path dispatch component.

### Component: Public rewrite sentinels

**Import Path:** `from ovld import recurse, call_next` (canonical public form; both names are also exported from `ovld.recode` as implementation support)

#### Sentinels: `recurse` and `call_next`

**Signature:**
```python
recurse(*args, **kwargs)
call_next(*args, **kwargs)
```

**Behavior:**
- Inside an overload registered with `@ovld` or `Ovld().register`, `recurse(...)` dispatches through the current overload set using the supplied arguments. It must use the active overload object, so variants and copied overload sets recurse into their own registered methods rather than the original parent.
- Inside a registered overload, `call_next(...)` dispatches to the next matching implementation after the current one in the priority/specificity order, using the supplied replacement arguments.
- Keyword arguments are part of the recursive or next-step lookup and must be preserved, including keyword-only overloads such as `recurse(x, factor=factor)`.
- Method overloads must remain bound to the current instance: recursive or next-step calls from an overloaded method continue dispatching as methods on that same object.
- `recurse` may be assigned to a local alias before being called, and it may appear inside nested closures. Closure-captured values, defaults, keyword defaults, and annotations must retain their ordinary Python semantics after adaptation.
- `call_next` must be called immediately at the recognized call site. Using it as a value, such as assigning it to another local before calling, raises `ovld.utils.UsageError` with exactly `call_next should be called right away` during adaptation/compilation.

**Raises outside an adapted overload:**
- Calling `recurse()` raises `ovld.utils.UsageError` with exactly `recurse() can only be used from inside an @ovld-registered function.`
- Calling `call_next()` raises `ovld.utils.UsageError` with exactly `call_next() can only be used from inside an @ovld-registered function.`
- Attribute access on the unusable sentinel, for example `recurse.next`, raises the same `UsageError` message as calling `recurse()`.

### Component: Function adaptation and source-dependent rewrite

Registered implementations are adapted when they reference `recurse`, `call_next`, or the current overload object itself. The observable result is that recursive/self-dispatching and next-step calls use the same argument transformation and dispatch semantics as normal calls to the compiled overload, including positional arguments, keyword-only arguments, dependent/type-transforming arguments, and method receivers.

Supporting machinery named `adapt_function` and `recode` performs this adaptation internally. They should be treated as implementation support rather than user-facing APIs. A compatible implementation must provide these externally visible guarantees:
- If no rewrite-sensitive reference is present, the function is still renamed for trace friendliness.
- If rewrite-sensitive references are present, the adapted function behaves like the original function except that recognized recursive and next-step calls dispatch through the active overload map.
- Multiple factory-created overloads with different closed-over values remain independent; adapted functions must not collapse or share closure state incorrectly.
- If source text cannot be recovered for a function that requires rewriting, adaptation raises `OSError`. The message begins with `ovld is unable to rewrite`, includes `because it cannot read its source code`, and includes the guidance substring `avoid calling recurse()/call_next()`.

### Component: Trace-friendly naming contract

All compiled dispatch entrypoints and registered implementations receive names that are visible through `__name__`, code object names, tracebacks, and profiling labels.

- The generated dispatcher installed as the overload's call entrypoint is named `<ovld-name>.dispatch`.
- Each registered implementation is adapted to `<ovld-name>[<signature>]`, where the signature text is the same display form used by dispatch inspection; `object` is rendered as `*`, so a broad two-argument method can appear as `add[*, *]`.
- Non-rewritten overload bodies are renamed too; trace-friendly naming is not limited to functions using `recurse` or `call_next`.
- Supporting helpers named `rename_function` and `rename_code` implement this renaming internally while preserving globals, defaults, keyword defaults, annotations, and closures.

### Component: Generated-dispatch helper audit

The symbol name `src.ovld.recode.generate_dispatch.join` may appear in external metadata, but in this repository it denotes only a nested helper name inside the internal `generate_dispatch` function. It is not a public API and is not importable as `from src.ovld.recode.generate_dispatch import join`; `src.ovld.recode` is a module, not a package. A reconstruction should not create a public submodule or exported `join` solely for this name. Its only relevant behavioral role is internal string assembly for generated dispatch source; public compatibility is defined by the generated dispatcher behavior and trace-friendly names above.

## Extensible dispatch internals

This layer exposes the reusable dispatch primitives beneath `@ovld`: single-argument and multi-argument type maps, bound method-call wrappers, and the minimal hot-reload hook attached to registered overload implementations.

### Component: Type-indexed dispatch maps

#### Class: `ovld.typemap.TypeMap` (`src.ovld.typemap.TypeMap`)

**Import Path**: `from ovld import TypeMap`; module form `from ovld.typemap import TypeMap`

`TypeMap` is a `dict` subclass used as a cache from a runtime type to all registered handlers that apply to that type.

**Signature:**
```python
class TypeMap(dict):
    def __init__(self) -> None: ...
    def register(self, obj_t: type, handler) -> None: ...
    def __missing__(self, obj_t: type) -> dict: ...
```

**State/schema:**
- `entries`: `dict` mapping each registered type to a `set` of handlers. Duplicate `src.ovld.typemap.TypeMap.register` calls for the same type/handler pair do not create duplicate entries.
- `types`: `set` of registered types.
- The `dict` contents are lookup-cache entries, keyed by requested runtime type.

**Lookup behavior:** `typemap[obj_t]` returns a dictionary `{handler: level}` for every registered handler whose type is applicable to `obj_t`. The most specific applicable registered type receives level `0`; less specific applicable registered types receive increasing levels. The computed mapping is stored in the dict cache. If no registered type applies, lookup raises `KeyError(obj_t)`. Calling `src.ovld.typemap.TypeMap.register` clears the lookup cache before adding the new registration.

#### Class: `ovld.typemap.MultiTypeMap` (`src.ovld.typemap.MultiTypeMap`)

**Import Path**: primary `from ovld import MultiTypeMap`; module form `from ovld.typemap import MultiTypeMap`

`MultiTypeMap` is the public lower-level dispatch table for tuples of argument types. It is also a `dict` cache: normal users and ovld internals resolve with `tm[key]`, which computes and stores dispatch results through `__missing__` when necessary.

**Signature:**
```python
class MultiTypeMap(dict):
    def __init__(self, name: str = "_ovld", key_error=KeyError) -> None: ...
    def transform(self, obj): ...
    def register(self, sig, handler) -> None: ...
    def resolve(self, obj_t_tup: tuple) -> bool: ...
    def display_methods(self) -> None: ...
    def display_resolution(self, *args, **kwargs) -> None: ...
    def __missing__(self, obj_t_tup: tuple): ...
```

**Constructor/state schema:**
- `name` labels generated/displayed dependent-dispatch callables; default `"_ovld"`.
- `key_error` is an exception factory called as `key_error(real_tuple, possibilities)` for missing or ambiguous dispatch.
- Exposed containers include `maps` (`dict[index, TypeMap]`), `priorities` (`handler -> priority`), `dependent` (`handler -> bool`), `type_tuples` (`handler -> registered tuple`), `empty` (the zero-argument `(handler, sig)` entry or a missing sentinel), `all` (`real_tuple -> set` of candidate code objects), and `errors` (cached exceptions keyed by real tuples or caller-prefixed tuples).

**`src.ovld.typemap.MultiTypeMap.register(sig, handler)` behavior:** registers `handler` for `sig.types`, stores `sig.priority`, records whether any registered type is dependent, stores the handler's registered type tuple, and registers `(handler, sig)` into the per-position `TypeMap` objects in `maps`. An empty signature sets the `empty` entry. Registration clears the dict lookup cache so prior successful tuple resolutions are recomputed.

**`transform(obj)` behavior:** converts runtime objects to dispatch keys: generic aliases such as `list[int]` become `type[list[int]]`; `typing.Any` becomes `type[object]`; class objects become `type[ThatClass]`; ordinary values become `type(obj)`.

**Lookup and resolution behavior:**
- `tm[obj_t_tup]` is the normal API. On first access, `__missing__` calls `src.ovld.typemap.MultiTypeMap.resolve`; successful resolution stores the selected callable in the dict under the real tuple and returns it. Ambiguous resolution stores an exception in `errors` and raises it; later lookups for the same key re-raise the cached exception.
- `src.ovld.typemap.MultiTypeMap.resolve(obj_t_tup)` populates caches and returns `True` when it can build the resolution chain. If no candidate matches, it raises `key_error(obj_t_tup, ())`.
- Ranking uses explicit priority before type specificity. Unordered same-priority candidates in the active group are ambiguous unless dependent predicates reduce the group to exactly one runtime match. Dependent groups behave as runtime predicate filters: no match falls through to the next lower group or no-match error; multiple matches raise ambiguity.
- `tm[()]` returns the registered zero-argument handler when `empty` is set; otherwise it raises `key_error((), ())`.
- Keys of the form `(caller_code, *types)` are the “next method” lookup form used by `call_next` and `OvldCall.next`. If `caller_code` was not part of the candidate set for the real tuple, lookup falls back to the normal resolved handler. If it was part of the chain, the prefixed key returns the next cached handler, raises a cached ambiguity from `errors`, or raises `key_error(real_tuple, ())` when there is no next match.

**Display helpers:**
- `src.ovld.typemap.MultiTypeMap.display_methods()` prints handlers sorted by descending priority; equal priorities preserve registration/insertion order. Each entry uses the shape `[priority] <bold handler.__name__>` followed by `@ filename:lineno` from `handler.__code__`.
- `src.ovld.typemap.MultiTypeMap.display_resolution(*args, **kwargs)` prints candidate groups for concrete runtime values. Positional values are transformed with `transform`; keyword values participate as `(name, transformed_type)` keys, while dependent checks receive the original runtime arguments plus `(name, value)` keyword pairs. Markers are `#n` for ordered matching candidates, `!=` for dependent rejections, `==` for ambiguous matching candidates, and `--` for candidates after ambiguity has blocked the chain. The final line begins with `Resolution:` and says either no method will be called, `<handler_name> will be called first.`, and, when applicable, `There is ambiguity between multiple matching methods, marked '=='.`

### Component: Bound overloaded-call wrapper

#### Class: `ovld.core.OvldCall` (`src.ovld.core.OvldCall`)

**Import Path**: `from ovld import OvldCall`; module form `from ovld.core import OvldCall`

`OvldCall` is the bound-call context for overloaded methods. It stores the dispatch table and the object that should be supplied as `self` when a selected implementation is invoked.

**Signature:**
```python
class OvldCall:
    def __init__(self, map, bind_to) -> None: ...
    def next(self, *args): ...
    def resolve(self, *args): ...
    def __call__(self, *args): ...
```

**Construction/state:** `__init__(map, bind_to)` stores `self.map = map`, `self.obj = bind_to`, and `self._parent = super`. The class is subclassable; subclasses may add ordinary methods and still use the stored dispatch state.

**Methods:**
- `src.ovld.core.OvldCall.next(*args)` gets the caller frame's code object, transforms `args` with `self.map.transform`, looks up `(caller_code, *transformed_types)`, and invokes the selected method as `method(self.obj, *args)`. Missing next methods or ambiguities are raised by the underlying `MultiTypeMap` lookup.
- `src.ovld.core.OvldCall.resolve(*args)` returns the implementation selected for the transformed arguments, bound to `self.obj` using descriptor binding. The returned callable can then be invoked directly with compatible arguments.
- `__call__` is present as the method-call entry point; normal compiled ovld usage may replace it with a generated dispatcher, but fallback behavior is to resolve by transformed argument tuple and call the method with `self.obj` prepended.

### Component: Registered-function conformers for live replacement

Adapted overload implementations expose a `_conformer` attribute for live-code update integrations. Its minimal public contract is `_conformer.__conform__(new)`:

- If `new` is a function, the overload's original function is unregistered and `new` is registered in its place. The new function's annotations determine the new dispatch signature, so replacing an `int` implementation with a `float`-annotated function moves that overload to float dispatch.
- If `new is None`, the original overload is unregistered and no replacement is added; subsequent calls resolve as if that overload had been removed.
- Conforming an overload invalidates and rebuilds the affected ovld dispatch state through the same registration/update path as normal overload changes.

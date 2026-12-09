Implement the Python repository from scratch in `/workspace/adaptix` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`dataclass_factory` is a small Python library for turning untyped Python data structures into typed application objects, with a particular focus on dataclasses. It fills the gap left by `dataclasses.asdict()`: not just exporting dataclass instances, but reconstructing them from dictionaries and other plain values. The primary interface is a Python API, exposed through the top-level `parse` and `dict_factory` functions.

In practice, the library is designed for data-loading and serialization workflows where input arrives as ordinary Python values—such as dictionaries, lists, and scalar values—but the application wants strongly typed models. `parse()` walks type annotations recursively, instantiating dataclasses and other constructor-based classes, converting nested collections, resolving `Optional` and `Union` types, and coercing enum and primitive values where supported. The companion `dict_factory()` function supports the reverse direction for dataclass export, including field-name normalization and options to omit `None` or internal fields.

Major workflows include:
- **Typed object construction** from dictionaries into dataclasses or annotated classes.
- **Recursive conversion of nested containers** such as lists, sets, tuples, deques, and dictionaries.
- **Type-directed value resolution** for unions, optional fields, enums, and built-in scalar types.
- **Dataclass-friendly serialization** with configurable output key handling, including trimming trailing underscores used in Python field names.

This repository is therefore best understood as a lightweight Python serialization/parsing library centered on annotation-driven model conversion rather than a CLI tool or service.

## Typed object parsing

This ability converts plain Python data into typed Python objects through the package-level `parse` API, with object construction driven by dataclass fields or by annotated `__init__` parameters on ordinary classes.

### Component: Public parsing entry point

#### Function: `parse`

**Import Path**: primary public/tested form: `from dataclass_factory import parse`. Additional supported forms: `import dataclass_factory` and call `dataclass_factory.parse(...)`; `from dataclass_factory.dataclass_utils import parse` for the underlying implementation symbol `dataclass_factory.dataclass_utils.parse`.

**Signature:**
```python
def parse(data: Any, cls: ClassVar, trim_trailing_underscore=True)
```

**Parameters:**
- `data` (`Any`): source value to convert. Object targets expect mapping-like input.
- `cls` (`ClassVar`): target class or type annotation.
- `trim_trailing_underscore` (`bool`, default `True`): controls dataclass input-key lookup for fields whose Python names end with `_`.

**Returns:**
- The parsed value, usually an instance of `cls` for object targets.

**Raises:**
- `ValueError("Unknown type `%s` or invalid data: %s" % (cls, repr(data)))` when the final ordinary-class fallback cannot access attributes needed for parsing, such as when the input lacks `.get(...)` or the target cannot be introspected as expected.
- `ValueError("Cannot parse `%s` as any of `%s`" % (data, cls.__args__))` can surface from recursive `Union` parsing when no union member accepts the value.
- `ValueError("Length of data (%s) != length of types (%s)" % (...))` can surface from recursive fixed-length tuple parsing.
- Constructor errors are not broadly normalized: `TypeError`, `ValueError`, or other exceptions raised by `cls(**kwargs)` or target constructors may propagate unchanged unless they occur inside a union candidate that is being tried and skipped.

### Component: Dataclass object targets

When `cls` is a dataclass type, `parse` builds constructor keyword arguments from dataclass fields and then instantiates the dataclass.

**Behavior contract:**
- Input must support `key in data` and `data[key]` for field lookup.
- Only fields with `field.init` true are populated from input. Fields declared with `init=False` are ignored by parsing and keep their dataclass defaults or post-init behavior.
- If an init field's external key is absent, that field is omitted from constructor kwargs. This preserves dataclass defaults and lets normal dataclass constructor errors occur for missing required fields.
- With `trim_trailing_underscore=True`, the incoming key for a dataclass field is `field.name.rstrip("_")`; with `False`, the exact field name is used. The constructor keyword remains the original Python field name, so an external key `"id"` populates a field named `id_` by passing `id_=...`.
- Present field values are parsed recursively according to each field annotation before construction. For faithful compatibility, this dataclass-field recursive call uses the default `trim_trailing_underscore=True` rather than propagating a caller-supplied `False` into nested dataclass fields.
- Nested dataclasses, enum-typed fields, optional/union fields, and annotated containers are therefore handled through the same `parse` entry point.

### Component: Ordinary class targets via `__init__`

For non-dataclass classes that do not match earlier scalar, enum, union, or collection handling, `parse` treats the class constructor as the schema.

**Behavior contract:**
- Input must provide a `.get(name)` method.
- Constructor parameters are taken from `cls.__init__`; only the parameter named exactly `"self"` is skipped.
- Every other parameter is included in the keyword arguments passed to the constructor. The value is computed as `parse(data.get(parameter_name), parameter.annotation)`.
- Missing input keys therefore become `None`, are parsed against the parameter annotation, and are still passed as explicit keyword arguments. They are not omitted to allow constructor defaults to apply.
- Unannotated parameters use the annotation value `inspect._empty`, which is a pass-through parse target; the corresponding incoming value is passed unchanged.
- Recursive parsing of ordinary-class constructor parameters uses the default `trim_trailing_underscore=True` for that nested parse call.
- Instantiation is by keyword arguments, so positional-only handling or attribute assignment after construction is not part of the public behavior.

### Component: Dependent recursive rules used by object parsing

Object parsing delegates field and constructor-parameter values back into `parse`, so the following rules are part of the observable object-construction contract:

- `Any`, typing placeholders `T`, `KT`, `VT`, and `inspect._empty` return the incoming value unchanged.
- `Optional[T]` returns `None` immediately when the input value is `None`.
- `Union[...]` tries member annotations in declaration order, ignoring `ValueError` and `TypeError` from failed candidates, and returns the first successful parse.
- `Enum` subclasses are constructed from the serialized payload using the enum class, allowing enum values and existing enum members accepted by that constructor.
- Primitive and collection annotations may raise their own parse errors during recursive conversion; these errors are part of the same top-level `parse` call rather than separate object-only APIs.

Together, the package-root `parse` re-export and the underlying `dataclass_factory.dataclass_utils.parse` implementation provide the complete typed object parsing surface for dataclasses and constructor-based classes.

## Nested collection conversion

This ability uses the package parsing entry point to recursively convert typed container annotations into ordinary Python collection instances, while applying the same element-level parsing rules used for dataclasses, enums, primitives, optionals, and unions.

### Component: Public recursive collection parser

**Import Path**: primary public form is `from dataclass_factory import parse`; the same function is also importable as `from dataclass_factory.dataclass_utils import parse`, and the package root exposes it as `dataclass_factory.parse`.

#### Function: `parse`

**Signature:**
```python
def parse(data: Any, cls: ClassVar, trim_trailing_underscore=True)
```

**Parameters:**
- `data` (`Any`): Incoming value to convert. For collection targets this must be iterable; fixed-length tuple targets also require a measurable length.
- `cls` (`ClassVar`): Target type annotation or class. For this ability, supported collection annotations are `Dict`, `List`, `Set`, `FrozenSet`, `Deque`, and `Tuple` forms from `typing`, plus equivalent parameterized builtin origins where available.
- `trim_trailing_underscore` (`bool`, default `True`): Forwarded into recursive parsing of collection contents so dataclass elements nested inside dict keys, dict values, tuple elements, or other collection elements use the same field-name normalization setting.

**Returns:**
A parsed value whose outer shape matches the requested supported collection annotation: `dict`, `list`, `set`, `frozenset`, `collections.deque`, or `tuple`.

**Raises:**
- `ValueError`: for fixed-length typed tuple annotations when the number of input items differs from the number of declared element types. The exact message is `Length of data (%s) != length of types (%s)` with the actual lengths substituted.
- `NotImplementedError`: when `parse` recognizes a non-dict, non-tuple collection annotation but its origin is not one of the supported collection shapes. The exact message is `Class %s not supported` with the unsupported annotation substituted.
- Exceptions from nested element parsing may propagate, including union-resolution `ValueError` when no member type accepts an element.

### Component: Supported collection targets and shape rules

#### Dictionaries

For `Dict[K, V]`, `parse` returns a new plain `dict`. Each input key is recursively parsed as `K`, and each input value is recursively parsed as `V`. The same `trim_trailing_underscore` argument is used for both key and value conversions.

For unparameterized `Dict`, key and value types default to `Any`; entries are therefore preserved as-is except for being copied into the returned dictionary. Nested typed structures are only converted when an explicit key or value annotation requests that conversion.

Example contract:
```python
parse({1: 2}, Dict[int, int]) == {1: 2}
parse({frozenset({1, 2}): {"q", "w"}}, Dict[FrozenSet[int], Set[str]])
```
returns a dictionary with `frozenset` keys and `set` values, with nested elements parsed according to their annotations.

#### Homogeneous collections

For `List[T]`, `Set[T]`, `FrozenSet[T]`, and `Deque[T]`, every input item is recursively parsed as `T`, and the result is rebuilt as the requested outer collection type. For unparameterized forms such as `List`, the element type defaults to `Any`, so items are returned unchanged apart from rebuilding the outer collection.

The supported outer results are intentionally narrow: list, set, frozenset, deque, dict, and tuple. Do not treat arbitrary `Collection[T]` annotations or arbitrary collection subclasses as automatically supported.

Collection parsing is not entered for `str` or `bytes` input values. This prevents string-like data from being iterated character by character; after that branch is skipped, normal scalar/union/fallback parsing rules determine the result or error.

#### Tuples

Tuple targets always return a plain `tuple`, and the input may be any iterable/sequence accepted by the needed operations. A list input can therefore produce a tuple output, for example:
```python
parse(["q"], Tuple[str]) == ("q",)
```

Supported tuple forms are:
- Unparameterized `Tuple`: parse every item as `Any` and return a plain tuple.
- `Tuple[T, ...]`: parse every item as `T` and return a plain tuple of any length.
- `Tuple[T1, T2, ...]`: require the input length to exactly equal the number of declared types, then parse each position against its corresponding annotation.

Examples:
```python
parse((True, False, True), Tuple[bool, ...]) == (True, False, True)
parse((True, "True", 1), Tuple[bool, str, int]) == (True, "True", 1)
```

### Component: Recursive element conversion dependencies

Container parsing delegates each element, key, or value back through `parse`, so all other parse abilities compose inside collections. `Any` is pass-through, enum values are resolved by enum constructors, primitive scalar rules still apply, `Optional` accepts `None`, and `Union` candidates are tried in declaration order. This is what allows annotations such as `Optional[List[E]]`, `List[Union[A, B]]`, and `Dict[FrozenSet[int], Set[str]]` to work through the same single public entry point.

The collection-constructor selection used by `parse` is an internal concern; the public contract is the supported shape list, recursive element conversion, and the documented `ValueError`/`NotImplementedError` behavior above.

## Union and optional resolution

This ability is part of the recursive parsing workflow: `parse` accepts `Optional[...]` values when `None` is allowed, and resolves `Union[...]` annotations by attempting the declared member types in order until one conversion succeeds. The same rules apply for top-level calls, dataclass fields, constructor-parameter parsing, and nested collection elements.

### Component: Public union-aware parsing API

**Import Path**: `from dataclass_factory import parse`
**Also supported**: `import dataclass_factory` with access as `dataclass_factory.parse(...)`

#### Function: `parse`

**Signature:**
```python
def parse(data: Any, cls: ClassVar, trim_trailing_underscore=True)
```

**Parameters:**
- `data`: incoming Python value to convert.
- `cls`: target type, class, or `typing` annotation. For this ability, important targets are `typing.Optional[...]` and `typing.Union[...]`.
- `trim_trailing_underscore` (`bool`, default `True`): forwarded through recursive parsing. It affects dataclass field-name lookup but does not change union ordering.

**Returns:**
- `None` when the target annotation allows `None` and `data is None`.
- Otherwise, the value returned by parsing `data` as the first union member that succeeds.

**Raises:**
- `ValueError`: when union resolution exhausts its candidates after candidate failures of the handled types. The message format is exactly:
  ```python
  "Cannot parse `%s` as any of `%s`" % (data, cls.__args__)
  ```
- During union resolution, only `ValueError` and `TypeError` raised by an attempted member parse are ignored so that later members can be tried. Other exception types are not part of the ignored-failure contract.

### Component: Optional value handling

`Optional[T]` is treated as an annotation that permits `None` in addition to its non-`None` member type.

**Behavior contract:**
- If `data is None` and the target annotation includes `type(None)` among its union arguments, `parse` returns `None` immediately.
- If `data` is not `None`, optional parsing does not short-circuit. The annotation is resolved through the same ordered member parsing used for `Union[...]`, so `Optional[T]` parses the value as `T` when possible.
- This applies recursively. For example, a dataclass field annotated as `Optional[List[E]]` accepts `None`; when given `[1, "hello"]`, it parses the list normally and converts each element according to `E`, producing `[E.one, E.hello]` for the enum shape used elsewhere in the package documentation.

### Component: Ordered `Union` resolution

For `Union[A, B, C]`, `parse` attempts the member annotations in declaration order and returns the first successful result.

**Behavior contract:**
- Resolution is order-sensitive: if more than one member could accept a value, the earliest declared compatible member wins.
- Each candidate is parsed using the full recursive parser, so union members may be primitive types, enum types, dataclasses, constructor-based classes, or nested typed collections.
- Candidate failures caused by `ValueError` or `TypeError` are suppressed only while selecting another union member.
- If all attempted members fail in that handled way, the final error is the union-level `ValueError` with the exact message template shown above.

**Examples of required outcomes:**
- For a field `value: Union[str, int, List[E]]`, the payload `"hello"` resolves as `str`.
- The payload `1` resolves as `int`.
- The payload `[1]` resolves as `List[E]`, with the list element recursively parsed to `E.one`.

### Component: Recognition scope

The public contract is expressed through `parse`, not through helper APIs. Optional annotations are recognized by the presence of `type(None)` in their typing arguments, and union-like annotations with member arguments are handled through the ordered candidate behavior above. These rules are available wherever `parse` is invoked, including root-level parsing and recursive parsing inside dataclasses and containers.

## Primitive and enum coercion

This ability is one branch of the recursive `parse` workflow: after dataclass, collection, optional, and union handling have been considered, scalar targets and `Enum` subclasses are validated or converted into concrete runtime values.

### Component: Public parsing API

**Import Path**: `from dataclass_factory import parse`
**Also supported**: `import dataclass_factory` and then `dataclass_factory.parse(...)`.

#### Function: `dataclass_factory.parse`

**Signature:**
```python
def parse(data: Any, cls: ClassVar, trim_trailing_underscore=True)
```

**Parameters:**
- `data`: incoming Python value to parse.
- `cls`: target class or typing annotation.
- `trim_trailing_underscore` (`bool`, default `True`): part of the shared parse API. The scalar and enum branches do not inspect this flag themselves; recursive callers apply forwarding according to the general parser behavior, and not every recursive path guarantees that a caller-supplied value is propagated into every nested parse call.

**Returns:**
A value matching the requested target when a supported branch accepts the input.

**Raises:**
- For non-union enum targets, exceptions raised by `cls(data)` propagate unchanged.
- For unsupported primitive payloads, parsing falls through to the generic fallback. When that fallback cannot use the value, the public error is:
  ```python
  ValueError("Unknown type `%s` or invalid data: %s" % (cls, repr(data)))
  ```
  Some constructor-fallback failures can propagate their original `TypeError` instead of being normalized.
- Inside `Union[...]`, candidate failures of type `ValueError` or `TypeError` are swallowed while later candidates are tried; if no candidate succeeds, the union-level error is:
  ```python
  ValueError("Cannot parse `%s` as any of `%s`" % (data, cls.__args__))
  ```

The implementation is also available as `dataclass_factory.dataclass_utils.parse`, but the package-level import is the public form used by examples and callers.

### Component: Primitive and enum coercion rules

`parse` first treats `Any`, typing placeholders such as `T`, `KT`, `VT`, and an unannotated constructor parameter marker (`inspect._empty`) as pass-through targets: the original `data` object is returned unchanged.

For `Enum` targets, the target check is subclass-based: if `cls` is an `Enum` subclass, parsing delegates directly to normal enum construction, equivalent in observable behavior to `cls(data)`. This accepts serialized enum values and already-created enum members when the enum constructor accepts them. For an enum such as values `1` and `"hello"`, these calls return the corresponding members:
```python
parse("hello", E) == E.hello
parse(1, E) == E.one
parse(E.one, E) == E.one
```
Invalid enum payloads are not wrapped or converted to a library-specific error outside `Union`; for example, a normal enum `ValueError` for an unknown value remains that same exception.

Primitive target recognition is also subclass-safe: targets that are, or subclass, `str`, `bool`, `int`, `float`, or `complex` are handled by these rules. Input validation is based on `isinstance(data, ...)`:

- `str`: accepted only when `data` is already a `str`; the original value is returned.
- `bool`: accepted only when `data` is already a `bool`; the original value is returned.
- `int`: accepted when `data` is an `int`; the original value is returned. Because Python `bool` is a subclass of `int`, `parse(True, int)` and `parse(False, int)` are accepted with no explicit bool exclusion.
- `float`: accepted when `data` is a `float` or `int`; the result is `float(data)`, so `parse(1, float)` has type exactly `float`.
- `complex`: accepted when `data` is a `complex`, `float`, or `int`; the result is `complex(data)`, so `parse(1, complex)` has type exactly `complex`.

There is no string-to-number or string-to-bool coercion. Calls such as `parse("1", int)`, `parse("1.0", float)`, `parse("true", bool)`, or `parse(1, str)` do not use Python constructors like `int(...)` or `str(...)` as a primitive conversion rule; after the scalar checks fail, they follow the generic fallback and normally raise the `Unknown type ... or invalid data ...` `ValueError` shown above.

### Component: Use inside larger typed parses

The same scalar and enum behavior is reused whenever `parse` reaches a primitive or enum annotation inside a larger structure. Dataclass fields, collection elements, dictionary keys and values, tuple positions, union candidates, and annotated constructor parameters all eventually rely on this same branch when their target type is scalar or enum-like.

Important compositions include:
- A dataclass field annotated as an enum accepts raw enum values, so a field value of `"hello"` can become `E.hello`.
- A constructor parameter annotated as `int`, `float`, `complex`, or an `Enum` is parsed before the object is instantiated.
- Container and optional annotations compose with enum parsing, e.g. an optional list of enum values can turn `[1, "hello"]` into `[E.one, E.hello]`.
- In a union such as `Union[str, int, List[E]]`, primitive and enum candidate behavior remains order-sensitive: the first candidate whose parse succeeds determines the result, while only `ValueError` and `TypeError` from failed candidates are suppressed during union resolution.

## Field name normalization

Field name normalization provides a small round-trip naming convention for dataclasses whose Python field names end in underscores to avoid keyword or builtin conflicts. By default, inbound parsing can read external keys with those trailing underscores removed, and outbound dictionary export can emit the same external form.

### Component: Inbound dataclass key normalization

**Import Path**: `from dataclass_factory import parse`

#### Function: `dataclass_factory.parse`

**Signature:**
```python
def parse(data: Any, cls: ClassVar, trim_trailing_underscore=True): ...
```

**Parameters:**
- `data`: source value to parse. For dataclass field-name normalization, it must support membership checks by key and item lookup by key, such as `name in data` and `data[name]`.
- `cls`: target type or annotation. The normalization described here applies when `cls` is a dataclass type.
- `trim_trailing_underscore` (`bool`, default `True`): when enabled for a dataclass target, each dataclass field lookup uses the field name with every trailing underscore character removed. When disabled, the exact field name is used.

**Returns:**
- A parsed value, and for dataclass targets an instance of `cls` constructed from the matched input fields.

**Notes (Logic & Behavior):**
- This naming normalization is scoped to dataclass field lookup. Regular non-dataclass classes parsed through their `__init__` signature use constructor parameter names as-is; `trim_trailing_underscore` does not rename those parameters.
- The default is `True`, so a dataclass field named `id_` is populated from an external key named `id` without requiring an explicit option.
- Normalization removes all trailing underscore characters, not just one. For example, `id__` matches the external key `id` when normalization is enabled.
- The original dataclass field name remains the constructor argument name. For example, an external key `id` populates the dataclass field `id_`.
- Only dataclass fields with `init=True` are considered for input population. If a normalized key is absent, the field is omitted from construction so dataclass defaults and normal constructor behavior still apply.
- Matched field values are parsed recursively according to each field annotation, so normalized names compose with the existing typed object, collection, union, enum, and primitive parsing behavior.

### Component: Outbound normalized dictionary keys

**Import Path**: `from dataclass_factory import dict_factory`

`dict_factory` is re-exported from `dataclass_factory.__init__`; the package-root import is the public form intended for callers.

#### Function: `dataclass_factory.dict_factory`

**Signature:**
```python
def dict_factory(trim_trailing_underscore=True, skip_none=False, skip_internal=False): ...
```

**Parameters:**
- `trim_trailing_underscore` (`bool`, default `True`): when enabled, every retained output key has all trailing underscore characters removed before insertion into the result dictionary.
- `skip_none` (`bool`, default `False`): when enabled, pairs whose value is exactly `None` are omitted.
- `skip_internal` (`bool`, default `False`): when enabled, pairs whose original field name starts with `_` are omitted.

**Returns:**
- A callable suitable for `dataclasses.asdict(..., dict_factory=...)`. The returned callable accepts the iterable of `(field_name, value)` pairs supplied by dataclass export and returns a plain `dict`.

**Notes (Logic & Behavior):**
- `dict_factory()` itself does not accept a dataclass instance and does not perform the traversal done by `dataclasses.asdict`; it only builds the pair-consuming callback.
- Filtering is based on the original pair before insertion: `_`-prefixed names are dropped when `skip_internal=True`, and `None` values are dropped when `skip_none=True`. Retained keys are then emitted either unchanged or with trailing underscores removed according to `trim_trailing_underscore`.
- The outbound rule mirrors inbound parsing: a field named `id_` is emitted as key `id` by default, and a field named `id__` is also emitted as `id`.
- Retained `Enum` values are exported as their raw `.value`; other retained values are left unchanged by this callback.
- The callback always returns a normal `dict`, so generators or other one-pass iterables of pairs are consumed into a dictionary result.

## Dataclass dictionary export

This ability provides the outbound half of the dataclass workflow: `dict_factory` builds a configurable pair-to-dictionary callback for use with standard dataclass export, including key normalization, optional field omission, internal-field omission, and shallow `Enum` value conversion.

### Component: Public dataclass export callback factory

**Import Path**: `from dataclass_factory import dict_factory` (canonical public import). The same function is also exposed by the implementation module as `from dataclass_factory.dataclass_utils import dict_factory`, but package-root import is the intended public surface.

#### Function: `dataclass_factory.dict_factory`

**Signature:**
```python
def dict_factory(
    trim_trailing_underscore: bool = True,
    skip_none: bool = False,
    skip_internal: bool = False,
) -> Callable[[Iterable[tuple[str, Any]]], dict]: ...
```

**Description:**
Returns a callable suitable for the `dict_factory` argument of `dataclasses.asdict`, for example:
```python
dataclasses.asdict(obj, dict_factory=dict_factory(skip_none=True))
```
`dict_factory(...)` does not serialize or walk a dataclass instance by itself. It only creates the callback that receives an iterable of `(key, value)` pairs and returns a plain `dict`. The iterable may be the pair sequence supplied by `dataclasses.asdict` or any other iterable/generator of two-item key/value pairs.

**Parameters:**
- `trim_trailing_underscore` (`bool`, default `True`): When retaining a pair, transform the output key with `key.rstrip("_")`. This removes all trailing underscore characters. When `False`, the original key string is used.
- `skip_none` (`bool`, default `False`): When `True`, omit pairs whose original value is exactly `None`.
- `skip_internal` (`bool`, default `False`): When `True`, omit pairs whose original key starts with `_`.

**Returns:**
- A callback accepting an iterable of `(key, value)` pairs and returning a new `dict`.

**Raises:**
- No library-specific exceptions are defined for this API. Errors from the supplied iterable or from using non-string keys with string operations such as `startswith`/`rstrip` may propagate normally.

**Notes (Logic & Behavior):**
For each input pair, filtering is decided from the original key and value before any key renaming or value normalization:
1. If `skip_internal=True` and the original key starts with `_`, the pair is omitted.
2. If `skip_none=True` and the original value is `None`, the pair is omitted.
3. Otherwise, the output key is either the original key or `key.rstrip("_")`, depending on `trim_trailing_underscore`.
4. The output value is normalized once: if the value object is an `Enum` instance, the stored value is its `.value`; all other values are stored unchanged.

Value normalization in this callback is shallow. It only transforms the value object directly provided for a retained pair; it does not recursively traverse arbitrary nested lists, dictionaries, or objects. Any recursive dataclass/container processing is the responsibility of the serializer that invokes the callback, such as `dataclasses.asdict`.

### Component: Shared naming convention with parsing

The export naming rule intentionally mirrors the parser’s trailing-underscore convention. With the default `trim_trailing_underscore=True`, a dataclass field named `id_` is exported under key `id`, matching the key that `parse(..., trim_trailing_underscore=True)` accepts on input. This shared contract is limited to field-name trimming; `dict_factory` is not a general inverse parser and does not define a complete round-trip schema for every supported parsed type.

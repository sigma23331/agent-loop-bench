Implement the Python repository from scratch in `/workspace/lollipop` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`lollipop` is a Python schema library for turning primitive data structures into application objects and back again, while validating the data at each step. It is designed for code that works with dictionaries, lists, JSON-like payloads, or API inputs and needs a declarative way to define expected shapes, enforce constraints, and produce structured validation errors.

The repository is primarily a library, not a CLI or service. Its main interface is a Python API centered on composable `Type` objects such as scalar types, collection types, and `Object` schemas. These schemas can deserialize incoming data (`load`), serialize Python objects to primitive values (`dump`), validate payloads without constructing objects (`validate`), and apply partial updates to existing objects (`load_into` / `validate_for`).

Major workflows and subsystems include:
- **Schema definition:** build reusable schemas from primitive types, lists, tuples, dicts, object mappings, and polymorphic `OneOf` types.
- **Object mapping:** map dictionaries to custom Python objects via constructors, inherited field sets, and field adapters that read/write through attributes, indexes, methods, or functions.
- **Validation:** attach reusable validators such as length, range, membership, regex, uniqueness, and per-element checks, with nested error aggregation through `ValidationError`.
- **Schema customization:** wrap types with modifiers like optional/defaulted values, load-only or dump-only fields, constants, and pre/post transformation hooks.
- **Recursive and cross-referenced models:** declare mutually referential schemas through the type registry and lazy `TypeRef` proxies.

In practice, `lollipop` is used by defining schemas once and then using those schemas as the boundary layer between external data and internal Python objects.

## Schema type system

The schema type system defines the common `load`/`dump`/`validate` contract in `lollipop.types.Type` and the built-in scalar and temporal schemas that convert primitive input into Python values while reporting failures as `lollipop.errors.ValidationError` payloads.

### Component: Base type contract

**Import Path**: `from lollipop.types import Type`

#### Class: `lollipop.types.Type`

**Signature:**
```python
class Type(ErrorMessagesMixin):
    def __init__(self, name=None, description=None, validate=None, *args, **kwargs): ...
    def load(self, data, context=None): ...
    def dump(self, value, context=None): ...
    def validate(self, data, context=None): ...
    def __repr__(self): ...
```

**Constructor and attributes:**
- `name` and `description` are stored as public attributes.
- `validate` may be `None`, one callable, or a sequence of callables. `None` creates an empty ordered validator collection; one callable is treated as a one-item collection. The public `validators` attribute preserves order and is mutable/sequence-like enough for append, insert, iteration, indexing, assignment, deletion, and `len()`.
- `error_messages=` is accepted through the error-message mixin. Defaults from the class hierarchy are merged with caller overrides.

**Methods and behavior:**
- `lollipop.types.Type.load(data, context=None)` runs all validators against `data`, passing `context` to validators that accept it. It returns `data` unchanged if all validators pass. If multiple validators raise `ValidationError`, their `.messages` payloads are merged and raised as one `ValidationError`.
- `lollipop.types.Type.dump(value, context=None)` returns `value` unchanged and does not run validators.
- `lollipop.types.Type.validate(data, context=None)` calls `load()`, returns `None` on success, and returns the caught `ValidationError.messages` payload on failure.
- `repr(instance)` returns `'<SubclassName>'`, for example `'<Type>'` for `Type()`.

**Shared messages and sentinel:**
- `Type.default_error_messages` includes `invalid: 'Invalid value type'` and `required: 'Value is required'`.
- The library sentinel `lollipop.types.MISSING` represents an absent value. The scalar and temporal types below treat `MISSING` the same as `None` for required-value checks.

### Component: Scalar primitive types

**Import Path**: `from lollipop.types import String, Number, Boolean`

#### Class: `lollipop.types.String`

**Signature:**
```python
class String(Type):
    def __init__(self, name=None, description=None, validate=None, *args, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

`lollipop.types.String.load` rejects `MISSING`/`None` with `'Value is required'`, rejects non-strings with `String.default_error_messages['invalid'] == 'Value should be string'`, then runs validators on and returns the original string. `lollipop.types.String.dump` applies the same required/type checks and returns `str(value)` after serialization; for accepted values this preserves the string content.

#### Class: `lollipop.types.Number`

**Signature:**
```python
class Number(Type):
    num_type = float
    def __init__(self, name=None, description=None, validate=None, *args, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

`lollipop.types.Number` is the general numeric type and normalizes accepted values with `float` by default. `lollipop.types.Number.load` rejects `MISSING`/`None` as required, rejects strings and booleans before conversion, and raises `ValidationError` with `Number.default_error_messages['invalid'] == 'Value should be number'` for invalid input. Successful `load()` returns the normalized `float` value, so `Number().load(123)` returns `123.0`. Validators receive this normalized number. `lollipop.types.Number.dump` rejects `MISSING`/`None`, attempts the same numeric normalization, returns the normalized value on success, and raises the same invalid message when conversion fails.

#### Class: `lollipop.types.Boolean`

**Signature:**
```python
class Boolean(Type):
    def __init__(self, name=None, description=None, validate=None, *args, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

`lollipop.types.Boolean.load` accepts only actual `bool` instances. `MISSING`/`None` raise `'Value is required'`; any non-boolean raises `Boolean.default_error_messages['invalid'] == 'Value should be boolean'`, with `{data}` available to custom invalid messages. Validators receive the boolean value. `lollipop.types.Boolean.dump` uses the same checks and returns `True` or `False` unchanged.

### Component: Temporal string-backed types

**Import Path**: `from lollipop.types import DateTime, Date, Time`

All temporal types inherit the `DateTime` constructor shape and accept `format=None`, plus inherited `name`, `description`, `validate`, and `error_messages` keyword arguments. `format=None` selects `DEFAULT_FORMAT == 'iso'`. A supplied `format` may be a predefined alias or an arbitrary `strptime`/`strftime` format string; unknown strings are treated as literal format strings. On load, validators run only after parsing/conversion, so they receive the Python temporal object rather than the input string. On dump, accepted values are objects with a working `strftime(format_string)` method; missing `strftime` or formatting failure raises the class’s `invalid` message.

For custom `error_messages`, temporal failures expose these interpolation values: `invalid_type` gets `{data}`, `invalid_format` gets `{data}` and `{format}` where `{format}` is the resolved format string, and `invalid` gets `{data}`.

#### Class: `lollipop.types.DateTime`

**Signature:**
```python
class DateTime(Type):
    DEFAULT_FORMAT = 'iso'
    def __init__(self, format=None, *args, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

Supported aliases: `iso`, `iso8601`, `rfc`, and `rfc3339` use `'%Y-%m-%dT%H:%M:%S%Z'`; `rfc822` uses `'%d %b %y %H:%M:%S %Z'`. Default messages are `invalid: 'Invalid datetime value'`, `invalid_type: 'Value should be string'`, and `invalid_format: 'Value should match datetime format'`.

`lollipop.types.DateTime.load` requires a string, parses it into `datetime.datetime`, runs validators on that `datetime.datetime`, and returns it. Example: `DateTime().load('2011-12-13T11:22:33UTC')` returns `datetime.datetime(2011, 12, 13, 11, 22, 33)`. `lollipop.types.DateTime.dump` formats via `strftime`; `DateTime().dump(datetime.datetime(2011, 12, 13, 11, 22, 33))` returns `'2011-12-13T11:22:33'`, and `DateTime(format='rfc822').dump(...)` may end with an empty timezone field for naive datetimes, e.g. `'13 Dec 11 11:22:33 '`.

#### Class: `lollipop.types.Date`

**Signature:**
```python
class Date(DateTime):
    DEFAULT_FORMAT = 'iso'
```

`lollipop.types.Date` uses the same `__init__`, `load`, and `dump` public methods as `DateTime`, but converted load values are `datetime.date`. Supported aliases: `iso`, `iso8601`, `rfc`, and `rfc3339` use `'%Y-%m-%d'`; `rfc822` uses `'%d %b %y'`. Default messages are `invalid: 'Invalid date value'`, `invalid_type: 'Value should be string'`, and `invalid_format: 'Value should match date format'`. `Date().load('2011-12-13')` returns `datetime.date(2011, 12, 13)`, validators receive that date object, and `Date().dump(datetime.date(2011, 12, 13))` returns `'2011-12-13'`. Custom format strings such as `'%m/%d/%Y'` are supported for both loading and dumping.

#### Class: `lollipop.types.Time`

**Signature:**
```python
class Time(DateTime):
    DEFAULT_FORMAT = 'iso'
```

`lollipop.types.Time` uses the same `__init__`, `load`, and `dump` public methods as `DateTime`, but converted load values are `datetime.time`. Supported aliases: `iso` and `iso8601` use `'%H:%M:%S'`. Default messages are `invalid: 'Invalid time value'`, `invalid_type: 'Value should be string'`, and `invalid_format: 'Value should match time format'`. `Time().load('11:22:33')` returns `datetime.time(11, 22, 33)`, validators receive that time object, and `Time().dump(datetime.time(11, 22, 33))` returns `'11:22:33'`. Custom format strings such as `'%H %M %S'` are supported.

The exact method contracts covered in this section include `lollipop.types.Type.load`, `lollipop.types.Type.dump`, `lollipop.types.Type.validate`, `lollipop.types.String.load`, `lollipop.types.String.dump`, `lollipop.types.Number.load`, `lollipop.types.Number.dump`, `lollipop.types.Boolean.load`, `lollipop.types.Boolean.dump`, `lollipop.types.DateTime.load`, and `lollipop.types.DateTime.dump`.

## Collection and mapping schemas

`lollipop.types.List`, `lollipop.types.Tuple`, and `lollipop.types.Dict` define primitive container schemas for homogeneous sequences, fixed-position tuples, and mappings. They forward context and extra call arguments to nested key/value/item types, collect nested `ValidationError.messages` by index or key, omit entries whose nested type returns `MISSING`, and run container-level `load` validators only after nested processing has succeeded.

### Component: Homogeneous sequences with `lollipop.types.List`

**Import Path**: `from lollipop.types import List`

#### Class: `lollipop.types.List`

```python
class List(Type):
    def __init__(self, item_type, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

`item_type` is stored as `self.item_type` and is used for every element.

- `lollipop.types.List.load(data, *args, **kwargs)` rejects `MISSING` and `None` with the inherited required message (`"Value is required"`). It accepts sequence values except strings; non-sequences and strings raise `ValidationError` with `"Value should be list"`. Each element is loaded with `item_type.load(item, *args, **kwargs)`. Element failures are accumulated as `{index: nested_messages}` and raised together. If all elements load successfully, list-level validators run on the processed Python list via the base `Type.load`, and the processed list is returned.
- `lollipop.types.List.dump(value, *args, **kwargs)` has the same required and type checks, including explicit string rejection. It dumps each element with `item_type.dump(...)`, accumulates item errors by numeric index, and returns a plain list. Tuple and other non-string sequences are accepted as input, but output is always list-shaped. `lollipop.types.List.dump` does not run validators itself beyond nested dump behavior and base `Type.dump` identity behavior.

### Component: Fixed-position tuples with `lollipop.types.Tuple`

**Import Path**: `from lollipop.types import Tuple`

#### Class: `lollipop.types.Tuple`

```python
class Tuple(Type):
    def __init__(self, item_types, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

`item_types` is stored as `self.item_types`; each position is processed by the corresponding type.

- `lollipop.types.Tuple.load(data, *args, **kwargs)` rejects `MISSING` and `None` as required. It uses the library's generic sequence check and, unlike `List`, does not special-case strings; strings are therefore treated as sequences and then checked for exact length and per-character item validity. Non-sequences raise `ValidationError` with `"Value should be list"`. Length must equal `len(self.item_types)`; otherwise it raises `ValidationError` using `Tuple.default_error_messages['invalid_length']`, whose default template is exactly `"Value length should be {expected_length}"` (`actual_length` may be supplied for formatting but is not used by the default message). Per-position load failures are accumulated as `{index: nested_messages}`. After successful item loading, tuple-level validators run on the processed list result, then the final return value is converted to a Python `tuple`.
- `lollipop.types.Tuple.dump(value, *args, **kwargs)` applies the same required, generic sequence, and exact-length rules. Each position is dumped with the matching type, errors are accumulated by index, and the successful result is returned through base `Type.dump`; in normal use this is a Python list, not a tuple.

### Component: Mapping schemas with `lollipop.types.Dict`

**Import Path**: `from lollipop.types import Dict`

#### Class: `lollipop.types.Dict`

```python
class Dict(Type):
    def __init__(self, value_types=None, key_type=None, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, value, *args, **kwargs): ...
```

`value_types` may be `None`, a single `Type`, or a mapping from keys to types. With `None`, all keys and values are accepted through `Any()`. With a single `Type`, that type applies to any key. With a mapping, only keys whose lookup returns a non-`None` type are processed; ordinary undeclared keys are ignored. `key_type` defaults to `Any()` and is stored as `self.key_type`; the resolved value mapping is stored as `self.value_types`.

- `lollipop.types.Dict.load(data, *args, **kwargs)` rejects `MISSING`, `None`, and non-mappings with `ValidationError` message `"Value should be dict"`. For each input pair, the key is loaded first with `key_type.load(k, *args, **kwargs)`, so key conversion can change which declared value schema is selected. If key loading fails, the error is recorded under the original input key; processing of that entry may still also produce a value error under the same current key, preserving both messages. If key loading succeeds and value loading later fails, the value error is recorded under the processed key. If the processed key or loaded value is `MISSING`, the entry is omitted. For fixed mappings, after present input entries are processed, declared keys not present in the original input mapping are loaded with `MISSING`, allowing required-key errors or default-producing types to participate. After all entry work succeeds, dict-level validators run on the transformed result, which is returned as a plain dict.
- `lollipop.types.Dict.dump(value, *args, **kwargs)` has the same required and mapping checks. It first chooses the value schema from the input key; unknown keys are skipped for fixed mappings. The key is then dumped with `key_type.dump(k, *args, **kwargs)`, and the value with the selected type. Key dump failures are recorded under the original input key; value dump failures after key conversion are recorded under the dumped key. If the dumped key or dumped value is `MISSING`, that entry is omitted. For fixed mappings, declared keys not yet emitted into the result are dumped with `value.get(k, MISSING)`, which can raise required-key errors or fill defaults. Successful dumping returns the transformed dict through base `Type.dump`.

These contracts cover `lollipop.types.Dict`, `lollipop.types.Dict.load`, `lollipop.types.Dict.dump`, `lollipop.types.List`, `lollipop.types.List.load`, `lollipop.types.List.dump`, `lollipop.types.Tuple`, `lollipop.types.Tuple.load`, and `lollipop.types.Tuple.dump`.

## Object serialization schemas

`lollipop.types.Object` maps primitive mappings to application objects and serializes objects back to mappings. It combines declared fields, inherited object schemas, optional constructors, partial update support, ordered output, and configurable handling of unknown input keys. Without a custom constructor, deserialization returns `lollipop.utils.OpenStruct`, a mutable mapping that also exposes keys as attributes.

### Component: Object schema definition and resolved fields

**Import Path**: `from lollipop.types import Object`

#### Class: `lollipop.types.Object`

**Signature:**
```python
class Object(Type):
    def __init__(
        self,
        bases_or_fields=None,
        fields=None,
        constructor=None,
        default_field_type=None,
        allow_extra_fields=None,
        only=None,
        exclude=None,
        immutable=None,
        ordered=None,
        **kwargs
    ): ...
```

**Constructor contract:**
- At least one of `bases_or_fields` or `fields` must be supplied; if both are omitted, construction raises `ValueError('No base and/or fields are specified')`.
- `bases_or_fields` may be a single schema base, a sequence of schema bases, or the field declaration itself. Bases are expected to expose object-style `fields` when resolved.
- If `bases_or_fields` is a mapping or non-base sequence and `fields` is also supplied, construction raises `ValueError('Unknown base object type: %r' % bases_or_fields)`.
- `fields` may be a mapping or an ordered sequence of `(name, field)` pairs. Field declarations are normalized in `lollipop.types.Object.fields`: existing `Field` instances are kept; bare `Type` instances are wrapped with the effective `default_field_type` or the default attribute-based field adapter; non-`Type` constants are first treated as `Constant(value)` and then wrapped the same way.
- `constructor`, when set, is called as `constructor(**loaded_mapping)` after successful `load()` or non-mutating `load_into()` reconstruction.
- `default_field_type`, `constructor`, `allow_extra_fields`, `immutable`, and `ordered` are inheritable options. For each option independently, an explicit non-`None` value on the schema wins; otherwise the first base, in base-list order, with a non-`None` value supplies it.
- `allow_extra_fields` controls unknown input keys: `False` reports each unknown key as `'Unknown field'`; `True` or `None` ignores unknown keys; a `Type` is wrapped with the effective default field adapter; a `Field` is used directly. Extra fields are processed under their original key names.
- `only` and `exclude` filter inherited fields only. A single string is accepted and treated as a one-item list; own fields are always appended regardless of these filters.

#### Property: `lollipop.types.Object.fields`

**Signature:**
```python
@property
def fields(self) -> OrderedDict: ...
```

Returns the effective field mapping as an `OrderedDict` of normalized field adapters. Base fields are merged first in base order, then `only`/`exclude` are applied to inherited fields, then this schema’s own fields are appended in declaration order. If a later field uses the same name as an earlier one, normal ordered-dict replacement semantics determine the final value for that key.

### Component: Object deserialization, partial updates, and validation

#### Method: `lollipop.types.Object.load`

**Signature:**
```python
def load(self, data, *args, **kwargs): ...
```

**Returns:** an instance from `constructor(**result)` when `constructor` is set; otherwise an `OpenStruct` containing the loaded mapping. The default result compares and behaves like a mutable mapping while also supporting attribute access.

**Raises:** `lollipop.errors.ValidationError` for invalid data. `MISSING` or `None` raises the inherited required message `'Value is required'`; non-mapping input raises `Object.default_error_messages['invalid']`, exactly `'Value should be dict'`.

**Behavior:**
- Each declared field loads from the whole input mapping; context and other call arguments are forwarded to inner types through field adapters.
- Field failures are aggregated by field name. If any field fails, object-level load validators are not run.
- Field results equal to `MISSING` are omitted from the loaded result.
- Unknown keys follow `allow_extra_fields`: rejected with per-key `'Unknown field'`, ignored, or loaded through the configured extra-field adapter.
- After field and extra-field loading succeeds, object-level validators attached through `validate=` run on the loaded mapping before construction.

#### Method: `lollipop.types.Object.load_into`

**Signature:**
```python
def load_into(self, obj, data, inplace=True, *args, **kwargs): ...
```

**Parameters and returns:**
- `obj` is the existing object to update or use as the source of unchanged values. If `obj is None`, raises `ValueError('Load target should not be None')`.
- If `data is MISSING`, returns `None` and does not modify `obj`.
- If `data is None`, raises `ValidationError` with `'Value is required'`; non-mapping data raises `'Value should be dict'`.
- For mutable updates (`not self.immutable` and `inplace=True`), writes loaded values back through each field adapter and returns the original `obj`.
- For immutable schemas or `inplace=False`, does not mutate `obj`; it returns `constructor(**merged_data)` when a constructor is available, otherwise the merged loaded mapping itself.

**Behavior:**
- Incoming fields are loaded through their field adapters. When a field is absent from the patch, the current value is read from `obj`, serialized with that field’s dump path, and re-loaded as a one-field mapping; any error from that reconstruction is attached under the field name. This means missing current object attributes can still produce required-field errors.
- The merged state, not just the patch, is passed to object-level validators.
- Dump-only fields that produce `MISSING` are omitted from the merged validator input when absent from the patch.
- Nested schema fields can perform recursive partial updates when the existing nested value is present; immutable top-level updates and `inplace=False` force nested updates down the non-mutating path.
- Extra fields are ignored for `True`/`None`, rejected for `False`, or loaded and possibly written back when `allow_extra_fields` is a `Type` or `Field`.

#### Method: `validate_for`

**Signature:**
```python
def validate_for(self, obj, data, *args, **kwargs): ...
```

Runs the same merged-state validation path as `load_into(obj, data, inplace=False, *args, **kwargs)` without mutating `obj`. It returns `None` when the update would be valid; if validation fails, it catches `ValidationError` and returns the exception’s `.messages` payload.

### Component: Object serialization

#### Method: `lollipop.types.Object.dump`

**Signature:**
```python
def dump(self, obj, *args, **kwargs): ...
```

Serializes an object by dumping each resolved field from `obj`.

**Raises:** `ValidationError` with `'Value is required'` for `MISSING` or `None`; field dump failures are aggregated by field name.

**Behavior:**
- Returns a plain `dict` by default, or an `OrderedDict` when the effective `ordered` option is truthy.
- Field results equal to `MISSING` are omitted.
- Inherited fields and `only`/`exclude` filtering use the same resolved `fields` mapping as `load()`.
- Constant field shortcuts participate in dump, e.g. a field declared as a literal serializes to that literal.
- Context and additional call arguments are forwarded through field adapters to inner dump operations. The final serialized mapping is passed through the base `Type.dump` hook; load validators are not run by the base dump implementation.

### Component: Default object container

**Import Path**: `from lollipop.utils import OpenStruct`

#### Class: `lollipop.utils.OpenStruct`

**Signature:**
```python
class OpenStruct(DictMixin):
    def __init__(self, data=None): ...
```

`lollipop.utils.OpenStruct` is the default value returned by `Object.load()` when no constructor is configured. It stores a mutable backing mapping initialized from `data` or from an empty dict.

**Mapping behavior:**
- `obj[key]`, assignment, deletion, `key in obj`, `len(obj)`, and iteration over keys operate on the backing mapping.
- Missing item access raises `KeyError`; deleting a missing item raises `KeyError`.
- Standard mapping helpers such as `keys()`, `values()`, and `items()` reflect the current contents, including entries added after construction. Iteration yields current keys, so mapping equality with ordinary dicts works through the mapping protocol.

#### Method: `lollipop.utils.OpenStruct.keys`

**Signature:**
```python
def keys(self): ...
```

Returns the current backing mapping’s keys collection. For `OpenStruct()` it is empty; after item or attribute assignment, it includes the newly added keys.

**Attribute behavior:**
- `obj.foo` reads the same value as `obj['foo']`.
- `obj.foo = value` writes into the backing mapping, so subsequent item and attribute access agree.
- `del obj.foo` removes the backing mapping entry.
- Missing attribute reads and deletions raise `AttributeError(name)`, which also makes `hasattr(obj, name)` reflect whether `name` is present in the backing mapping.

Related exact APIs covered in this section: `lollipop.types.Object`, `lollipop.types.Object.fields`, `lollipop.types.Object.load`, `lollipop.types.Object.load_into`, `lollipop.types.Object.dump`, `lollipop.utils.OpenStruct`, and `lollipop.utils.OpenStruct.keys`.

## Field access strategies

`lollipop.types.Object` uses field adapters to bridge schema field names to object-side storage. These adapters decide how values are read from or written to attributes, indexes, methods, or functions while preserving the common `Type.load()`, `Type.dump()`, `context`, and `lollipop.types.MISSING` sentinel semantics.

### Component: Base field adapter contract

#### Class: `lollipop.types.Field`

**Import Path**: `from lollipop.types import Field`

**Signature:**
```python
class Field(ErrorMessagesMixin):
    def __init__(self, field_type, *args, **kwargs): ...
    def get_value(self, name, obj, context=None): ...
    def set_value(self, name, obj, value, context=None): ...
    def load(self, name, data, context=None): ...
    def load_into(self, obj, name, data, inplace=True, context=None): ...
    def dump(self, name, obj, context=None): ...
```

`Field` stores the wrapped schema as `self.field_type`. The public field-adapter methods expose `context` as their only extra serialization argument; arbitrary `*args` / `**kwargs` forwarding is handled by higher object-level APIs, not by `Field.load`, `Field.dump`, or `Field.load_into`.

- `lollipop.types.Field.load(name, data, context=None)` reads serialized input using `data.get(name, MISSING)` with the schema field name, then returns `self.field_type.load(value, context=context)`. Object-side remapping by subclasses does not change the input payload key used here.
- `lollipop.types.Field.dump(name, obj, context=None)` obtains the object-side value through `get_value(...)`, then returns `self.field_type.dump(value, context=context)`.
- `lollipop.types.Field.load_into(obj, name, data, inplace=True, context=None)` loads one field for a partial update. It raises `ValueError('Load target should not be None')` when `obj is None`. If `name` is absent from `data`, it returns `None`/no value, not `MISSING`, and does not mutate `obj`. If a current object-side value exists and is neither `None` nor `MISSING`, and the wrapped type supports `load_into`, the nested update result is returned; otherwise the method returns `self.field_type.load(incoming_value, context=context)`.
- `get_value(...)` and `set_value(...)` are abstract adapter points in the base class; the base implementations raise `NotImplemented()`.
- `repr(field)` returns the exact form `'<{ConcreteClassName} {repr(field_type)}>'`, for example an attribute field over `Any()` renders like `'<AttributeField <Any>>'`.

`Field.load_into` only computes the new field value. For mutable object updates, `Object.load_into` is responsible for applying that value later through the adapter’s `set_value` method.

### Component: Name-mapped direct access adapters

#### Class: `lollipop.types.AttributeField`

**Import Path**: `from lollipop.types import AttributeField`

**Signature:**
```python
class AttributeField(Field):
    def __init__(self, field_type, attribute=None, *args, **kwargs): ...
    def get_value(self, name, obj, context=None): ...
    def set_value(self, name, obj, value, context=None): ...
```

`AttributeField` is the default adapter used by `Object` when a field is declared with a bare `Type` and no custom `default_field_type` is supplied. The `attribute` option controls object-side attribute naming only: `None` uses the schema field name unchanged, a non-callable value is treated as a fixed attribute name, and a callable receives the schema field name and returns the attribute name.

- `lollipop.types.AttributeField.get_value(name, obj, context=None)` returns `getattr(obj, mapped_attribute, MISSING)`, so absent attributes become the `MISSING` sentinel.
- `lollipop.types.AttributeField.set_value(name, obj, value, context=None)` assigns `setattr(obj, mapped_attribute, value)` and has no meaningful return value.

#### Class: `lollipop.types.IndexField`

**Import Path**: `from lollipop.types import IndexField`

**Signature:**
```python
class IndexField(Field):
    def __init__(self, field_type, key=None, *args, **kwargs): ...
    def get_value(self, name, obj, context=None): ...
    def set_value(self, name, obj, value, context=None): ...
```

`IndexField` adapts fields to mapping-style or index-style objects. The `key` option follows the same mapping rules as `AttributeField.attribute`: `None` is identity mapping, a non-callable is a fixed key, and a callable maps field name to key.

- `lollipop.types.IndexField.get_value(name, obj, context=None)` returns `obj[mapped_key]`; `KeyError` is converted to `MISSING`.
- `lollipop.types.IndexField.set_value(name, obj, value, context=None)` performs `obj[mapped_key] = value` and has no meaningful return value.

### Component: Method and function adapters

#### Class: `lollipop.types.MethodField`

**Import Path**: `from lollipop.types import MethodField`

**Signature:**
```python
class MethodField(Field):
    def __init__(self, field_type, get=None, set=None, *args, **kwargs): ...
    def get_value(self, name, obj, context=None): ...
    def set_value(self, name, obj, value, context=None): ...
```

`MethodField` resolves object method names from `get` and `set`. Each may be `None`, a fixed method-name string, or a callable that maps the schema field name to a method name.

- `lollipop.types.MethodField.get_value(name, obj, context=None)` returns `MISSING` when no getter is configured. Otherwise it resolves the method name, raises `ValueError('Object does not have method %s' % method_name)` if the object lacks it, raises `ValueError('Value of %s is not callable' % method_name)` if it is not callable, and invokes the getter. Getter methods may accept either no arguments or a trailing `context` argument.
- `lollipop.types.MethodField.set_value(name, obj, value, context=None)` returns `MISSING` and leaves the object unchanged when no setter is configured. Otherwise it performs the same existence and callability checks, then calls the setter. Setter methods may accept either `(value)` or `(value, context)`, and the public method returns whatever the invoked setter returns.

#### Class: `lollipop.types.FunctionField`

**Import Path**: `from lollipop.types import FunctionField`

**Signature:**
```python
class FunctionField(Field):
    def __init__(self, field_type, get=None, set=None, *args, **kwargs): ...
    def get_value(self, name, obj, context=None): ...
    def set_value(self, name, obj, value, context=None): ...
```

`FunctionField` uses standalone callables instead of looking up members on the object. Constructor validation is eager: a non-callable `get` raises `ValueError("Get function is not callable")`, and a non-callable `set` raises `ValueError("Set function is not callable")`.

- `lollipop.types.FunctionField.get_value(name, obj, context=None)` returns `MISSING` when no getter is configured. Otherwise it calls the getter with the object, optionally passing a trailing `context` when the callable accepts it, and returns the getter result.
- `lollipop.types.FunctionField.set_value(name, obj, value, context=None)` returns `MISSING` and leaves the object unchanged when no setter is configured. Otherwise it calls the setter with `(obj, value)`, optionally plus trailing `context`; any setter return value is ignored, so the method returns `None` after a configured setter succeeds.

For both callable-based adapters, the schema field name is not used after construction except by `MethodField` name-mapping callables. They still inherit `lollipop.types.Field.dump`, `lollipop.types.Field.load`, `lollipop.types.Field.load_into`, and the shared `repr` contract described above.

## In-place and partial deserialization

`lollipop` supports patch-style deserialization against an existing object. The public workflow is `Object.load_into()` for applying a partial payload and `Object.validate_for()` for checking the same update without mutation; field adapters provide the per-field hook that allows nested object schemas to update existing sub-objects recursively.

### Component: Object-level partial update workflow

**Import Path**: `from lollipop.types import Object`

#### Class: `lollipop.types.Object`

The same `Object` schema used for normal `load()` can merge incoming serialized data with values already present on an existing object. The relevant constructor options are `constructor`, `allow_extra_fields`, and `immutable`:

```python
class Object(Type):
    def __init__(
        self,
        bases_or_fields=None,
        fields=None,
        constructor=None,
        default_field_type=None,
        allow_extra_fields=None,
        only=None,
        exclude=None,
        immutable=None,
        ordered=None,
        **kwargs
    ): ...
    def load_into(self, obj, data, inplace=True, *args, **kwargs): ...
    def validate_for(self, obj, data, *args, **kwargs): ...
```

##### `Object.load_into(obj, data, inplace=True, *args, **kwargs)`

**Parameters:**
- `obj`: existing object used as the update target and as the source for omitted declared fields. If `obj is None`, raise `ValueError('Load target should not be None')`.
- `data`: serialized partial update mapping. If `data is MISSING`, return `None` and make no changes. If `data is None`, raise `ValidationError` with the required message (`'Value is required'`). Non-mapping input raises `ValidationError` with the object invalid message (`'Value should be dict'`).
- `inplace`: when `True`, mutable schemas may update `obj`; when `False`, the operation must validate and build a replacement result without mutating `obj`.
- `*args`, `**kwargs`: forwarded to field loading/dumping and validator calls, including `context=`.

**Merge and validation behavior:**
- For each declared field present in `data`, the field adapter’s `load_into()` path is used. A present key with value `None` is still present and must be validated/loaded; only an absent key is treated as omitted.
- For each declared field omitted from `data`, validation uses the current serialized value read from `obj`, so object-level validators see a complete merged candidate state rather than only the patch.
- Values equal to `MISSING` are omitted from the merged candidate. This is important for one-way fields such as `DumpOnly`: an omitted dump-only field is not injected into the merged validation payload.
- Declared-field and allowed-extra-field errors are collected first. If any such errors exist, raise one `ValidationError` with field-scoped messages and do not run object-level validators or write changes back.
- Only after field/extra-field loading succeeds are validators attached to the `Object` itself run against the merged deserialized mapping. If those validators fail, their `ValidationError.messages` payload is raised and no mutable writeback occurs.

**Extra-field policy during partial updates:**
- `allow_extra_fields is False`: unknown keys in `data` produce per-key `'Unknown field'` validation errors.
- `allow_extra_fields is True` or `None`: unknown keys are ignored for the update and are not written back to the existing object.
- `allow_extra_fields` as a `Type` or `Field`: unknown keys are validated/deserialized through that extra-field adapter. Successfully loaded extra values are included in object-level validator input and in the final writeback or reconstructed result. For mutable in-place updates, they are written using the extra field adapter; when a bare `Type` was supplied, it is wrapped using the schema’s default field strategy.

**Return and mutation contract:**
- Mutable schema with `inplace=True` and `immutable` not truthy: after successful validation, write merged values through each field adapter’s `set_value()` and return the original `obj`.
- If `self.immutable` is truthy, or `inplace=False`, do not mutate `obj`. The method returns a replacement result built from the merged deserialized data.
- In replacement mode with `constructor` set, return `constructor(**merged_data)`.
- In replacement mode without `constructor`, return the merged plain `dict` data. Do not mirror normal `load()` here: `load_into(..., inplace=False)` without a constructor does not return an `OpenStruct` and does not return a copy of the original object.

**Nested updates:**
For a declared or allowed extra field whose wrapped type implements `load_into`, recursive partial updating is used only when the current target field value is neither `None` nor `MISSING`. The nested call receives `inplace=not self.immutable and inplace`, so immutable top-level updates and per-call `inplace=False` force nested `load_into`-capable fields into replacement mode as well. If the current target value is `None`/`MISSING`, or the field type has no `load_into`, the field falls back to normal `load()` and the resulting value is assigned or reconstructed at the parent level.

##### `Object.validate_for(obj, data, *args, **kwargs)`

Validates a partial update against `obj` without mutating it.

**Returns:**
- `None` when `load_into(obj, data, inplace=False, *args, **kwargs)` would succeed.
- The caught `ValidationError.messages` payload when validation fails.

**Raises:**
- Only `ValidationError` is converted into a return value. Other exceptions from `load_into()`, including `ValueError('Load target should not be None')`, propagate unchanged.

### Component: Field-driven recursive loading

**Import Path**: `from lollipop.types import Field, AttributeField, IndexField, MethodField, FunctionField`

#### Class: `lollipop.types.Field`

`Field` is the base adapter used by `Object` to read current values, load incoming values, and write successful updates back through the configured access strategy.

```python
class Field(ErrorMessagesMixin):
    def __init__(self, field_type, *args, **kwargs): ...
    def get_value(self, name, obj, context=None): ...
    def set_value(self, name, obj, value, context=None): ...
    def load_into(self, obj, name, data, inplace=True, context=None): ...
```

##### `Field.load_into(obj, name, data, inplace=True, context=None)`

**Behavior:**
- If `obj is None`, raise `ValueError('Load target should not be None')`.
- The skip condition is key absence only: if `name` is not present in `data`, return `None` immediately and do not read or update the target. If `data[name] is None`, the key is present and `None` is passed through the normal nested `load_into` or `load` path.
- Read the current target value using `get_value(name, obj, context=context)`.
- If that current value is neither `None` nor `MISSING` and `field_type` provides `load_into`, call the nested `field_type.load_into(current_value, incoming_value, inplace=inplace, context=context)` and return its result.
- Otherwise call `field_type.load(incoming_value, context=context)` and return its result.
- `ValidationError` from the wrapped type is propagated to the owning `Object`, where it is annotated under the field name.

`AttributeField`, `IndexField`, `MethodField`, and `FunctionField` provide the concrete `get_value()` and `set_value()` access strategies. Partial deserialization uses the same adapters as normal dumping/loading, so successful mutable updates write via attributes, mapping keys, methods, or functions according to the field declaration. A loaded `None` is a legitimate value; omission/writeback suppression is controlled by the `MISSING` sentinel, not by falsiness.

## Type modifiers and transforms

`lollipop` modifier types wrap or complement normal `Type` schemas to change requiredness, visibility, fixed values, or conversion steps while still composing anywhere a `Type` is accepted, including `Object` fields and `Dict.key_type`.

### Component: Modifier base wrapper

**Import Path**: `from lollipop.types import Modifier`

#### Class: `lollipop.types.Modifier`

**Signature:**
```python
class Modifier(Type):
    def __init__(self, inner_type, **kwargs): ...
```

`lollipop.types.Modifier` is an importable base wrapper. It stores the wrapped schema on `self.inner_type`, initializes itself as a real `Type`, and defaults wrapper `name` and `description` from `inner_type.name` and `inner_type.description` unless those values are overridden through `kwargs`.

Unknown attribute access is proxied to `inner_type`, so metadata or custom attributes can be read through the wrapper. This proxying is attribute-level only: the base `Modifier` itself does not automatically delegate `load()` or `dump()` to `inner_type`. If a subclass calls the base `Type.load()` path, validators attached to that wrapper instance run on the value passed to that base call; subclasses that return directly do not apply wrapper-level validation.

### Component: Constant-valued fields

**Import Path**: `from lollipop.types import Constant`

#### Class: `lollipop.types.Constant`

**Signature:**
```python
class Constant(Type):
    def __init__(self, value, field_type=Any(), *args, **kwargs): ...
```

`lollipop.types.Constant` represents a field whose loaded value must equal a configured constant and whose dumped value is always produced from that constant. It is a direct `Type` subclass, not a `Modifier`, so it has its own `field_type` rather than `inner_type`. It supports normal `Type` constructor metadata such as `name`, `description`, and `error_messages`, but its `load()`/`dump()` implementations do not add an extra base validation pass.

**Error messages:**
- `required`: `'Value is required'`
- `value`: `'Value is incorrect'`; formatting data includes `expected_value` and `actual_value`.

##### `lollipop.types.Constant.load`

**Signature:**
```python
def load(self, data, *args, **kwargs): ...
```

**Returns:** the value returned by `field_type.load(data)` when that loaded value equals `self.value`; this may be an equal normalized value rather than the original input object.

**Raises:** `lollipop.errors.ValidationError` from the inner `field_type`, `required` if the loaded value is `MISSING` or `None`, or `value` if it is not equal to the configured constant.

**Behavior:** `field_type.load` is called with `data` only; extra `*args`/`**kwargs` accepted by `Constant.load` are not forwarded to that call. The equality check occurs after the field type has loaded/normalized the input.

##### `lollipop.types.Constant.dump`

**Signature:**
```python
def dump(self, value, *args, **kwargs): ...
```

Ignores the caller-supplied `value`, including `MISSING` and `None`, and returns `field_type.dump(self.value, *args, **kwargs)`. The result is the serialized constant, not necessarily the raw configured object if `field_type.dump` transforms it.

`Object` field normalization also uses `Constant(...)` implicitly for plain non-`Type` field declarations, so constant behavior must compose with normal object dumping/loading.

### Component: Optional/defaulted values

**Import Path**: `from lollipop.types import Optional`

#### Class: `lollipop.types.Optional`

**Signature:**
```python
class Optional(Modifier):
    def __init__(self, inner_type, load_default=None, dump_default=None, **kwargs): ...
```

`lollipop.types.Optional` accepts missing or null values without invoking the wrapped type. Non-callable defaults are treated as fixed values. Callable `load_default` and `dump_default` may accept either no arguments or one `context` argument.

##### `lollipop.types.Optional.load`

**Signature:**
```python
def load(self, data, context=None, *args, **kwargs): ...
```

If `data is MISSING` or `data is None`, returns the load default, whose default value is `None`; the inner type is not called. Otherwise it calls `inner_type.load(data, context=context, *args, **kwargs)`, then passes the loaded value through the wrapper’s base `Type.load` path. Validators attached to the `Optional` wrapper therefore run on the already-loaded value. The public `context` argument is passed to the default generator and inner type; the additional wrapper validation pass follows the base `Type.load` calling convention.

##### `lollipop.types.Optional.dump`

**Signature:**
```python
def dump(self, data, context=None, *args, **kwargs): ...
```

If `data is MISSING` or `data is None`, returns the dump default, whose default value is `None`; the inner type is not called. Otherwise it calls `inner_type.dump(data, context=context, *args, **kwargs)` and returns that value through the base `Type.dump` path, which does not run validators.

### Component: One-way schema fields

**Import Path**: `from lollipop.types import LoadOnly, DumpOnly`

#### Class: `lollipop.types.LoadOnly`

**Signature:**
```python
class LoadOnly(Modifier): ...
```

##### `lollipop.types.LoadOnly.load`

**Signature:**
```python
def load(self, data, *args, **kwargs): ...
```

Returns `inner_type.load(data, *args, **kwargs)` and forwards context or other arguments exactly as supplied.

##### `lollipop.types.LoadOnly.dump`

**Signature:**
```python
def dump(self, data, *args, **kwargs): ...
```

Always returns `MISSING` and does not call `inner_type.dump`. In object schemas, this causes the field to be omitted from serialized output.

#### Class: `lollipop.types.DumpOnly`

**Signature:**
```python
class DumpOnly(Modifier): ...
```

##### `lollipop.types.DumpOnly.load`

**Signature:**
```python
def load(self, data, *args, **kwargs): ...
```

Always returns `MISSING` and does not call `inner_type.load`. In object loading and partial update workflows, `MISSING` means the incoming field is ignored/omitted from the loaded result.

##### `lollipop.types.DumpOnly.dump`

**Signature:**
```python
def dump(self, data, *args, **kwargs): ...
```

Returns `inner_type.dump(data, *args, **kwargs)` and forwards context or other arguments exactly as supplied.

`LoadOnly` and `DumpOnly` inherit `name`/`description` defaulting from `Modifier`, but their own `load()`/`dump()` methods do not add an extra wrapper validation step.

### Component: Pre/post transformation hooks

**Import Path**: `from lollipop.types import Transform`

#### Class: `lollipop.types.Transform`

**Signature:**
```python
class Transform(Modifier):
    def __init__(
        self,
        inner_type,
        pre_load=identity,
        post_load=identity,
        pre_dump=identity,
        post_dump=identity,
    ): ...
```

`lollipop.types.Transform` wraps an inner type with callback hooks around loading and dumping. Each callback receives the current value and may be either a one-argument callable `(value)` or a two-argument callable `(value, context)`. Defaults are identity callbacks. `Transform` inherits `name` and `description` from the inner type; its constructor does not expose arbitrary `Type` keyword options.

##### `lollipop.types.Transform.load`

**Signature:**
```python
def load(self, data, context=None): ...
```

Order is fixed: call `pre_load` with the incoming data, pass that result to `inner_type.load(transformed, context)` using positional context, call `post_load` with the loaded value, and return the post-processed result. No additional wrapper `Type.load` validation pass is applied.

##### `lollipop.types.Transform.dump`

**Signature:**
```python
def dump(self, value, context=None): ...
```

Order is fixed: call `pre_dump` with the Python value, pass that result to `inner_type.dump(transformed, context)` using positional context, call `post_dump` with the dumped value, and return the post-processed serialized result. No additional wrapper validation pass is applied.

`Transform` can be used anywhere type composition is accepted, for example to convert dictionary keys through `Dict(..., key_type=Transform(...))` or to adapt an object-shaped value before delegating to another schema.

## Polymorphic and derived types

`lollipop` supports polymorphic schemas through `lollipop.types.OneOf`, which selects one schema from several candidates for load/dump, and derived validated schema classes through `lollipop.types.validated_type`, which reuses an existing `Type` subclass while adding validators.

### Component: Union-style schemas with `lollipop.types.OneOf`

**Import Path**: `from lollipop.types import OneOf`

#### Class: `lollipop.types.OneOf`

**Signature:**
```python
class OneOf(Type):
    def __init__(self, types, load_hint=type_name_hint, dump_hint=type_name_hint, *args, **kwargs): ...
    def load(self, data, *args, **kwargs): ...
    def dump(self, data, *args, **kwargs): ...
```

**Parameters:**
- `types`: either a sequence of candidate `Type` instances, or a mapping-like object from type IDs to `Type` instances.
- `load_hint`: callable used for mapping-style `load()` branch selection. Default: `type_name_hint`.
- `dump_hint`: callable used for mapping-style `dump()` branch selection. Default: `type_name_hint`.
- `*args`, `**kwargs`: forwarded to `Type.__init__`, including `validate=` for validators applied at the `OneOf` level.

**Default error messages:**
- `invalid`: `'Invalid data'`
- `unknown_type_id`: `'Unknown type ID: {type_id}'`
- `no_type_matched`: `'No type matched'`

#### Method: `lollipop.types.OneOf.load`

**Signature:**
```python
def load(self, data, *args, **kwargs)
```

**Returns:** the deserialized value from the selected candidate type.

**Raises:** `lollipop.errors.ValidationError`.

**Behavior:**
- `MISSING` and `None` fail with the inherited required message, `'Value is required'`.
- If `types` is a mapping and `load_hint` is truthy, `type_id = load_hint(data)` selects the branch. If `type_id` is absent from the mapping, loading fails with `'Unknown type ID: {type_id}'` after formatting the actual ID.
- In hinted mapping mode, once a branch is selected, errors from that selected branch are surfaced directly. For example, an object branch may raise nested field errors such as `{'bar': 'Value should be integer', 'baz': 'Value is required'}` rather than the generic union error.
- If `types` is a sequence, or if `types` is a mapping but `load_hint` is falsey (for example `None`), `OneOf` falls back to trying candidates in order. For mappings, fallback iteration uses the mapping’s `values()` order, not the keys.
- In fallback mode, each candidate is tried until one succeeds. Candidate `ValidationError` payloads are ignored; if no candidate succeeds, the final error payload is exactly `'No type matched'`.
- Validators attached to the `OneOf` itself via `validate=` run after a candidate successfully loads, and they see the candidate’s deserialized result rather than the original input. In fallback mode, a `OneOf`-level validation failure causes that candidate attempt to be treated as failed and can lead to the generic `'No type matched'` if no later candidate succeeds.

**Examples of observable behavior:**
- `OneOf([Integer(), String()]).load('foo') == 'foo'`
- `OneOf([Integer(), String()]).load(123) == 123`
- Loading `{'foo': 'bar'}` with those candidates raises `ValidationError` whose `.messages` is `'No type matched'`.

#### Method: `lollipop.types.OneOf.dump`

**Signature:**
```python
def dump(self, data, *args, **kwargs)
```

**Returns:** the serialized value from the selected candidate type.

**Raises:** `lollipop.errors.ValidationError`.

**Behavior:**
- `MISSING` and `None` fail with the inherited required message, `'Value is required'`.
- If `types` is a mapping and `dump_hint` is truthy, `type_id = dump_hint(data)` selects the branch. Unknown IDs fail with `'Unknown type ID: {type_id}'`; for example, `type_name_hint` on an instance of class `Baz` produces the ID `'Baz'`, so an unknown branch reports `'Unknown type ID: Baz'`.
- In hinted mapping mode, errors raised by the selected branch’s `dump()` are surfaced directly.
- If `types` is a sequence, or if `types` is a mapping but `dump_hint` is falsey, dumping falls back to trying candidates in order. For mappings, fallback uses `types.values()` order.
- Fallback mode catches `ValidationError` from each candidate and tries the next one; if all candidates fail, `.messages` is exactly `'No type matched'`.
- `dump()` follows the base `Type.dump` contract: branch serialization is performed, but validators supplied to `OneOf(validate=...)` are not run during dump.

**Examples of observable behavior:**
- `OneOf([Integer(), String()]).dump('foo') == 'foo'`
- `OneOf([Integer(), String()]).dump(123) == 123`
- Dumping an unsupported value such as `{'foo': 'bar'}` with those candidates raises `ValidationError` whose `.messages` is `'No type matched'`.

### Component: Hint helper functions

#### Function: `lollipop.types.type_name_hint`

**Import Path**: `from lollipop.types import type_name_hint`

**Signature:**
```python
def type_name_hint(data)
```

Returns `data.__class__.__name__`. This is the default hint callable for both `load_hint` and `dump_hint` in `OneOf`; it is primarily useful when mapping keys correspond to Python class names.

#### Function: `lollipop.types.dict_value_hint`

**Import Path**: `from lollipop.types import dict_value_hint`

**Signature:**
```python
def dict_value_hint(key, mapper=None)
```

Returns a callable `hinter(data)` that reads `data.get(key)` and then applies `mapper` to that value. If `mapper` is omitted, it defaults to the identity function, so the raw dictionary value is used as the type ID. Because lookup uses `.get(key)`, a missing key passes `None` into the mapper.

Typical uses include `dict_value_hint('type')` for serialized tagged objects and `dict_value_hint('type', str.capitalize)` when serialized tags such as `'foo'` and `'bar'` should select mapping keys such as `'Foo'` and `'Bar'`.

### Component: Reusable validated subtypes

#### Function: `lollipop.types.validated_type`

**Import Path**: `from lollipop.types import validated_type`

**Signature:**
```python
def validated_type(base_type, name=None, validate=None)
```

Creates and returns a new subclass of `base_type` that has the same load/dump behavior and constructor compatibility as the base type, with additional validation during `load()`/`validate()`.

**Parameters:**
- `base_type`: a `Type` subclass to extend, such as `String` or `Integer`.
- `name`: optional requested name for the generated subtype; it is accepted by the API, but polymorphic dispatch should not depend on it.
- `validate`: `None`, a single validator, or a sequence of validators. `None` means no generated validators.

**Returns:** a dynamically created subclass of `base_type`; `issubclass(validated_type(base_type), base_type)` is true.

**Behavior:**
- Instances of the generated class accept arbitrary `*args` and `**kwargs` and forward them unchanged to `base_type.__init__`. This preserves base-specific constructor parameters and attributes.
- Validators supplied to `validated_type(..., validate=...)` are combined with validators supplied later when instantiating the generated subtype, for example `MyType(validate=...)`.
- Generated validators run before instance-supplied validators. If multiple generated validators are supplied, their effective execution order matches the order provided by the caller.
- Validators use the normal `Type` validator semantics, including support for context-aware and context-unaware callables and aggregation of multiple `ValidationError` payloads.

For example, a subtype created from `Integer` with validators for divisibility by `3` and `5` still accepts `Integer` constructor options, and `validate(1)` reports both failures in generated-validator order before any additional validators passed to that particular instance.

## Validation rules

`lollipop` validation rules are reusable callables that schemas run from `Type.load()` to reject otherwise well-typed data. They signal failure with `lollipop.errors.ValidationError`, support per-instance error-message overrides, and can be attached directly to any type through its `validate=` option.

### Component: Public validator contract and shared messages

#### Class: `lollipop.validators.Validator`

**Import Path**: `from lollipop.validators import Validator`

**Signature:**
```python
class Validator(ErrorMessagesMixin):
    def __call__(self, value, context=None): ...
```

`Validator` is the public base class exported by `lollipop.validators`. Custom validators subclass it or otherwise provide a callable interface. A validator succeeds by returning normally; its return value is ignored. It fails by raising `lollipop.errors.ValidationError` with a string, list, or nested dict payload.

All built-in validator constructors accept `**kwargs`, including `error_messages=<dict>`, via the shared error-message mixin. `error_messages` overrides the documented message keys for that validator instance only. When a validator fails, string messages are formatted with `str.format(**kwargs)` using the placeholders listed below; non-string message objects are raised unchanged. Several validators also accept `error=...` as a convenience override for selected message keys.

### Component: Built-in validators

#### Class: `lollipop.validators.Predicate`

**Import Path**: `from lollipop.validators import Predicate`

**Signature:**
```python
class Predicate(Validator):
    def __init__(self, predicate, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Wraps a boolean predicate. `predicate` may accept either `(value)` or `(value, context)`. If it returns falsey, `Predicate` raises `ValidationError` using key `invalid`; default message: `Invalid data`. `error=` overrides `invalid`. Formatting data: `{data}`.

#### Class: `lollipop.validators.Range`

**Import Path**: `from lollipop.validators import Range`

**Signature:**
```python
class Range(Validator):
    def __init__(self, min=None, max=None, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Checks inclusive numeric/comparable bounds. With both bounds, values `< min` or `> max` fail with key `range`; with only `min`, values `< min` fail with key `min`; with only `max`, values `> max` fail with key `max`; with no bounds, it performs no check. Default messages are `Value should be at least {min}`, `Value should be at most {max}`, and `Value should be at least {min} and at most {max}`. `error=` overrides all three keys. `error_messages=` can override individual keys. Formatting data: `{data}`, `{min}`, `{max}`.

#### Class: `lollipop.validators.Length`

**Import Path**: `from lollipop.validators import Length`

**Signature:**
```python
class Length(Validator):
    def __init__(self, exact=None, min=None, max=None, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Validates `len(value)`. If `exact` is not `None`, exact length is required and `min`/`max` are ignored. Otherwise it applies the same inclusive lower/upper-bound behavior as `Range` to the computed length. Default messages: `Length should be {exact}`, `Length should be at least {min}`, `Length should be at most {max}`, and `Length should be at least {min} and at most {max}`. `error=` overrides all four keys; `error_messages=` may override individual keys. Formatting data: `{data}`, `{length}`, `{exact}`, `{min}`, `{max}`.

#### Class: `lollipop.validators.NoneOf`

**Import Path**: `from lollipop.validators import NoneOf`

**Signature:**
```python
class NoneOf(Validator):
    def __init__(self, values, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Rejects values that are members of `values`. Failure key: `invalid`; default message: `Invalid data`. `error=` overrides `invalid`. Formatting data: `{data}`, `{values}`.

#### Class: `lollipop.validators.AnyOf`

**Import Path**: `from lollipop.validators import AnyOf`

**Signature:**
```python
class AnyOf(Validator):
    def __init__(self, choices, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Accepts only values present in `choices`. Failure key: `invalid`; default message: `Invalid choice`. `error=` overrides `invalid`. Formatting data: `{data}`, `{choices}`.

#### Class: `lollipop.validators.Regexp`

**Import Path**: `from lollipop.validators import Regexp`

**Signature:**
```python
class Regexp(Validator):
    def __init__(self, regexp, flags=0, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Matches input with `regexp.match(value)`. If `regexp` is a string, it is compiled with the supplied `flags`; if it is already a compiled regular-expression object, `flags` are ignored. Failure key: `invalid`; default message: `String does not match expected pattern`. `error=` overrides `invalid`. Formatting data: `{data}`, `{regexp}`, where `{regexp}` is the compiled pattern string.

#### Class: `lollipop.validators.Unique`

**Import Path**: `from lollipop.validators import Unique`

**Signature:**
```python
class Unique(Validator):
    def __init__(self, key=identity, error=None, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Requires a sequence-like collection with no duplicate uniqueness keys. Non-sequences fail with key `invalid` and message `Value should be collection`. For each item, the uniqueness key is computed as `key(item)` only; the key function is not context-aware and does not receive `context`. The default key is identity, so raw items must be unique. On the first duplicate encountered, validation stops and raises key `unique`; default message: `Values are not unique`. `error=` overrides only `unique`, not `invalid`. Formatting data for duplicate failures: `{data}` for the duplicate item and `{key}` for its computed key.

#### Class: `lollipop.validators.Each`

**Import Path**: `from lollipop.validators import Each`

**Signature:**
```python
class Each(Validator):
    def __init__(self, validators, **kwargs): ...
    def __call__(self, value, context=None): ...
```

Applies one validator or a sequence of validators to every item in a sequence-like value. `Each` accepts `error_messages=...` through `**kwargs`, but has no `error=` convenience parameter. Non-sequences fail with key `invalid` and message `Value should be collection`.

Nested validators are called for their side effect of raising `ValidationError`; boolean return values are ignored. They are invoked as `validator(item)`, so the outer `context` is not forwarded. All items and validators are scanned, and failures are aggregated under numeric indexes, e.g. `{1: 'Value should be odd'}`. If multiple failures occur for the same index, their payloads are merged with the library’s normal validation-error merge semantics, so an index value may become a list or nested structure rather than a single string.

### Component: Attaching validators to types

**Import Path**: `from lollipop.types import Type`

`Type.__init__(..., validate=None, ...)` accepts either a single callable validator or a list of validators. Type-level validators may accept `(value)` or `(value, context)`; when `Type.load(data, context=None)` runs, the context is supplied when supported. Validators attached to a type run during loading on the value that the concrete type passes to the base `Type.load()` step, which may be post-conversion for types that deserialize before delegating.

If every validator returns normally, `Type.load()` returns the loaded value. If one or more validators raise `ValidationError`, their `.messages` payloads are merged and re-raised as one `ValidationError`. `Type.validate(data, context=None)` is the non-raising form: it returns `None` on success or the merged error payload on failure.

## Validation error aggregation

`lollipop` represents validation failures as flexible, nested message payloads and provides public helpers for merging field-level, index-level, and schema-level failures into one `ValidationError`. The central interfaces are `lollipop.errors.ValidationError`, `lollipop.errors.merge_errors`, and `lollipop.errors.ValidationErrorBuilder`; `ValidationError` is also re-exported from `lollipop.types` for schema users.

### Component: Error payloads and schema-level placement

Error payloads are not normalized to strings. A payload may be any leaf object, a list of payloads, or a dict whose keys are field names, indexes, or the reserved schema-level key. The module exports `SCHEMA = '_schema'`; this key is used when whole-object/schema errors must coexist with keyed field or item errors, for example `{'field': 'Field error', '_schema': 'Object error'}`.

#### Class: `lollipop.errors.ValidationError`

**Import Path:** primary `from lollipop.errors import ValidationError`; also supported `from lollipop.types import ValidationError` (the same class object re-exported by `lollipop.types`).

**Signature:**
```python
class ValidationError(Exception):
    def __init__(self, messages): ...
```

**Parameters:**
- `messages`: any validation error payload: a leaf value such as a string or custom object, a list, or a nested dict.

**Attributes and behavior:**
- Stores the original payload unchanged as `self.messages`.
- Initializes the base exception message exactly as `'Invalid data: %r' % messages`.
- Does not coerce custom leaf objects to strings and does not otherwise normalize the structure.

### Component: Error merging

#### Function: `lollipop.errors.merge_errors`

**Import Path:** `from lollipop.errors import merge_errors`

**Signature:**
```python
def merge_errors(errors1, errors2): ...
```

**Returns:** a merged validation error payload. Dict merges return a new top-level dict rather than mutating either input dict.

**Merge contract:**
- `None` is an identity value on either side: `merge_errors(None, x) == x` and `merge_errors(x, None) == x`.
- Any non-`list` and non-`dict` value is treated as a leaf payload and preserved as-is.
- List handling:
  - an empty left list is an identity after the `None` checks, so `merge_errors([], x) == x`;
  - `merge_errors(leaf, []) == leaf`;
  - non-empty list + list concatenates;
  - non-empty list + leaf appends the leaf;
  - non-empty list + dict returns a copy of the dict with the list merged under `'_schema'`.
- Leaf handling:
  - leaf + leaf returns `[left, right]`;
  - leaf + non-empty list returns `[leaf] + list`;
  - leaf + dict returns a copy of the dict with the leaf merged under `'_schema'`.
- Dict handling:
  - dict + dict merges recursively by key; if both dicts contain the same key, their values are merged with `merge_errors`; otherwise the key/value is carried forward;
  - dict + leaf returns a copy of the dict with the leaf merged under `'_schema'`;
  - dict + list returns a copy of the dict with the list merged under `'_schema'`.
- Existing `'_schema'` entries are recursively merged instead of overwritten, so schema-level messages accumulate, e.g. merging `'error1'` with `{'_schema': 'error2', 'field': 'error3'}` produces `{'_schema': ['error1', 'error2'], 'field': 'error3'}`.
- Deep keyed errors are preserved, e.g. merging `{'field1': {'field2': 'error1'}}` with `{'field1': {'field2': 'error2'}}` produces `{'field1': {'field2': ['error1', 'error2']}}`.

### Component: Incremental error collection

#### Class: `lollipop.errors.ValidationErrorBuilder`

**Import Path:** `from lollipop.errors import ValidationErrorBuilder`

**Signature:**
```python
class ValidationErrorBuilder(object):
    def __init__(self): ...
    def add_error(self, path, error): ...
    def add_errors(self, errors): ...
    def raise_errors(self): ...
```

`lollipop.errors.ValidationErrorBuilder` accumulates several error payloads into one nested structure using `merge_errors`. A new builder has public attribute `errors = None`.

##### Method: `lollipop.errors.ValidationErrorBuilder.add_error`

**Signature:**
```python
def add_error(self, path, error): ...
```

**Parameters:**
- `path`: a field path/key. String paths are split on `'.'` into nested dict keys. Non-string paths, including integer indexes, are treated as one key and are not coerced to strings.
- `error`: the payload to place at that path.

**Behavior:**
- Adds one keyed error and merges it into `self.errors`.
- `add_error('foo.bar.baz', 'Some error')` yields `{'foo': {'bar': {'baz': 'Some error'}}}` on an empty builder.
- `add_error(1, 'Bad item')` yields `{1: 'Bad item'}` on an empty builder.
- Repeated calls merge rather than replace, preserving sibling paths and repeated-path messages.

##### Method: `lollipop.errors.ValidationErrorBuilder.add_errors`

**Signature:**
```python
def add_errors(self, errors): ...
```

**Parameters:**
- `errors`: an already structured payload accepted by `merge_errors`.

**Behavior:**
Merges `errors` directly into `self.errors`. For example, adding `{'foo': {'bar': 'error 1'}}` and then `{'foo': {'baz': 'error 2'}}` results in `{'foo': {'bar': 'error 1', 'baz': 'error 2'}}`.

##### Method: `lollipop.errors.ValidationErrorBuilder.raise_errors`

**Signature:**
```python
def raise_errors(self): ...
```

**Raises:**
- `lollipop.errors.ValidationError`: only when `self.errors` is truthy; the raised exception is `ValidationError(self.errors)`.

**Behavior:**
If `self.errors` is falsy, including the initial `None`, this method is a no-op. If it raises, the exception’s `messages` attribute is exactly the builder’s current `errors` object.

### Component: Observable use by schemas and validators

When multiple validators on one type fail, their payloads are merged and surfaced as one `ValidationError`. Collection schemas and per-element validators attach nested failures under item indexes such as `{0: 'Value should be integer'}`; mapping and object schemas attach failures under field keys. When a schema-level or whole-object failure is combined with keyed field/index failures, the whole-schema payload is placed under the reserved `'_schema'` key. This behavior is shared by `Type`, `List`, `Tuple`, `Dict`, `Object`, and validators such as `Each`, but callers only need to depend on the resulting `ValidationError.messages` structure described above.

## Type registry and forward references

`lollipop` provides a small registry for declaring schema graphs whose types refer to each other before every concrete schema has been constructed. A `TypeRegistry` stores concrete schema instances by name and hands out lazy `TypeRef` proxies that resolve only when the referenced type is actually used.

### Component: Registry-backed lazy lookup

**Import Path**: `from lollipop.type_registry import TypeRegistry`

#### Class: `lollipop.type_registry.TypeRegistry`

**Signature:**
```python
class TypeRegistry(object):
    def __init__(self) -> None: ...
    def add(self, name: str, a_type) -> object: ...
    def get(self, name: str): ...
    def __getitem__(self, key: str): ...
```

`lollipop.type_registry.TypeRegistry` is an instance-local mapping from string names to schema type instances. It is not a global registry; applications create and share a registry instance at whatever scope is appropriate for their schemas.

##### `lollipop.type_registry.TypeRegistry.add`

**Signature:**
```python
def add(self, name: str, a_type) -> object: ...
```

**Parameters:**
- `name`: the registry key for the schema.
- `a_type`: the concrete schema/type instance to register.

**Returns:**
- Returns `a_type` unchanged, so callers may assign the registered schema from the `add()` call.

**Raises:**
- `ValueError` when `name` is already registered. The error message is exactly `Type with name "%s" is already registered` with `name` substituted.

**Behavior:**
- Registration is one-shot for each name; there is no public overwrite mode.
- The registered value is the concrete type that future references will resolve to, but callers normally retrieve it through a lazy proxy rather than by direct lookup.

##### `lollipop.type_registry.TypeRegistry.get`

**Signature:**
```python
def get(self, name: str): ...
```

**Returns:**
- Always returns a new `lollipop.type_registry.TypeRef` proxy bound to `name` and to this registry instance.
- It never returns the stored concrete type directly, even if `name` has already been registered.

**Behavior:**
- Creating the proxy does not require the name to exist yet. This permits forward references such as obtaining `registry.get('Book')` before registering `'Book'`.
- Unknown names fail only when the returned proxy is forced to resolve, such as through `load`, `dump`, or delegated attribute access.
- Repeated calls to `get(name)` produce distinct proxy objects; each proxy resolves and caches independently.

##### `__getitem__`

**Signature:**
```python
def __getitem__(self, key: str): ...
```

`registry[key]` is equivalent to `registry.get(key)`: it returns a fresh lazy `TypeRef` for `key` and does not force immediate resolution.

**Export note:** `lollipop.type_registry.__all__` contains `TypeRegistry`. `TypeRef` is a module-level proxy class used by the registry, but the primary documented entry point is `TypeRegistry`.

### Component: Lazy proxy type

#### Class: `lollipop.type_registry.TypeRef`

`lollipop.type_registry.TypeRef` is the proxy object returned by `TypeRegistry.get()` and `TypeRegistry.__getitem__()`. It subclasses the core `lollipop.types.Type`, so it can be embedded in schema positions that expect a type instance, while deferring interaction with the concrete schema until runtime.

**Module-level availability:** `from lollipop.type_registry import TypeRef` can import the class directly, but it is not included in `lollipop.type_registry.__all__`; ordinary users normally receive it from a registry lookup.

**Signature:**
```python
class TypeRef(Type):
    def __init__(self, get_type) -> None: ...
    @property
    def inner_type(self): ...
    def load(self, *args, **kwargs): ...
    def dump(self, *args, **kwargs): ...
```

##### `inner_type`

`inner_type` is a property-like attribute that performs the lazy resolution. The first successful resolution is cached on that proxy instance and reused by later `load`, `dump`, and delegated attribute access. If resolution is attempted before the registry contains the referenced name, it raises `KeyError` with the message argument `Type with name "%s" is not registered` with the referenced name substituted.

##### `lollipop.type_registry.TypeRef.load`

**Signature:**
```python
def load(self, *args, **kwargs): ...
```

**Returns:**
- The result of calling `load(*args, **kwargs)` on the resolved concrete type.

**Raises:**
- `KeyError` with message argument `Type with name "%s" is not registered` if the proxy has not yet resolved and the referenced name is still absent.
- Any exception raised by the concrete type’s `load`, including `lollipop.errors.ValidationError`.

##### `dump`

**Signature:**
```python
def dump(self, *args, **kwargs): ...
```

**Returns:**
- The result of calling `dump(*args, **kwargs)` on the resolved concrete type.

**Raises:**
- The same unresolved-reference `KeyError` as `load()` when resolution cannot be completed.
- Any exception raised by the concrete type’s `dump`.

##### Delegated attributes

Attributes not defined on `TypeRef` itself are looked up on the resolved concrete type. This lets a proxy participate in schema construction that reads type attributes later. Such delegated attribute access also triggers resolution, so accessing a concrete-type attribute before registration can raise the same unresolved-reference `KeyError` as `load()` and `dump()`.

### Component: Forward-reference usage notes

A typical mutual-reference pattern is:

```python
TYPES = TypeRegistry()
PersonType = TYPES.add('Person', PersonSchemaUsing(TYPES['Book']))
BookType = TYPES.add('Book', BookSchemaUsing(TYPES['Person']))
```

The important contract is timing: creating `TYPES['Book']` or `TYPES.get('Book')` is safe before registration, but using the proxy is safe only after the target type has been added. Forward references work in schema positions that do not force immediate inspection of the referenced type; for example, object-schema base references rely on `Object` deferring access to base fields until they are needed.

## Context-aware schema utilities

`lollipop.utils` contains the small utility APIs that schema, field, validator, and object-mapping code share: optional-context callback invocation, simple identifier conversion, constant/identity callbacks, and lightweight mapping-like containers.

### Component: Callback helpers

#### Function: `lollipop.utils.identity`

**Import Path:** `from lollipop.utils import identity`

**Signature:**
```python
def identity(value): ...
```

**Returns:** `value` unchanged.

#### Function: `lollipop.utils.constant`

**Import Path:** `from lollipop.utils import constant`

**Signature:**
```python
def constant(value): ...
```

**Returns:** a closure accepting arbitrary positional and keyword arguments and always returning the captured `value`.

**Notes:** `lollipop.utils.constant.func` refers to the inner function returned by `constant(...)`; it is not a separate top-level import. The returned closure behaves like:
```python
def func(*args, **kwargs): ...
```
It ignores all arguments, including keyword arguments.

#### Function: `lollipop.utils.call_with_context`

**Import Path:** `from lollipop.utils import call_with_context`

**Signature:**
```python
def call_with_context(func, context, *args): ...
```

**Parameters:**
- `func`: function, bound method, callable instance, class, or builtin callable.
- `context`: optional context value to pass as the final positional argument when the callable is context-aware.
- `*args`: explicit non-context arguments.

**Returns:** whatever `func` returns.

**Behavior:**
- Calls `func` with exactly `*args` when its inspected argument count is no greater than `len(args)`.
- Calls `func` with `*args` plus `context` as the final positional argument when inspection shows it accepts more formal arguments than the explicit argument count.
- Bound methods, classes, and callable instances are inspected after discounting their implicit `self` argument.
- If callable introspection is unavailable or fails for a builtin-like object, it falls back to calling with only `*args`.
- Complex Python signatures follow the same rule using positional and keyword-only formal parameters; variadic arguments are only relevant insofar as the callable can accept the extra positional context without raising.

### Component: Naming conversion helpers

#### Function: `lollipop.utils.to_camel_case`

**Import Path:** `from lollipop.utils import to_camel_case`

**Signature:**
```python
def to_camel_case(s): ...
```

**Behavior:** Converts occurrences of an underscore followed by a lowercase ASCII letter into the corresponding uppercase letter. Other characters are preserved.

**Examples:**
- `to_camel_case('foo_bar') == 'fooBar'`
- `to_camel_case('fooBar') == 'fooBar'`
- `to_camel_case('Foo_Bar') == 'Foo_Bar'`

#### Function: `lollipop.utils.to_snake_case`

**Import Path:** `from lollipop.utils import to_snake_case`

**Signature:**
```python
def to_snake_case(s): ...
```

**Behavior:** Inserts an underscore before an uppercase letter when it follows a character that is neither `_` nor uppercase, then lowercases that uppercase letter.

**Examples:**
- `to_snake_case('fooBar') == 'foo_bar'`
- `to_snake_case('foo_bar') == 'foo_bar'`

### Component: Defaulted mapping wrapper

#### Class: `lollipop.utils.DictWithDefault`

**Import Path:** `from lollipop.utils import DictWithDefault`

**Signature:**
```python
class DictWithDefault(DictMixin, object):
    def __init__(self, values={}, default=None): ...
```

`DictWithDefault` wraps a backing mapping and supplies a default value for missing-key lookup without treating missing keys as members.

**Constructor parameters:**
- `values`: backing mapping. It is used as the stored mapping, so assignments and deletions through the wrapper affect that mapping.
- `default`: value returned by missing-key lookup when no explicit fallback is supplied.

**Required mapping behavior:**
```python
def __getitem__(self, key): ...
def __setitem__(self, key, value): ...
def __delitem__(self, key): ...
def __contains__(self, key): ...
def __iter__(self): ...
def __len__(self): ...
def get(self, key, default=_default): ...
def keys(self): ...
```

**Behavior contract:**
- `d[key]` returns the stored value when `key` exists; otherwise it returns `d.default` instead of raising `KeyError`.
- `d.get(key)` returns the stored value when present, otherwise `d.default`.
- `d.get(key, fallback)` returns `fallback` for a missing key, even when `d.default` is set.
- `d[key] = value` stores or replaces a real key in the backing mapping.
- `del d[key]` removes a real key from the backing mapping and uses normal mapping deletion semantics for missing keys.
- `key in d`, `len(d)`, iteration, `keys()`, `values()`, and `items()` reflect only real stored keys. Defaulted lookups do not synthesize membership, length, keys, values, or items.
- With no configured default, missing-key lookup through `d[key]` or `d.get(key)` returns `None`.

#### Method: `lollipop.utils.DictWithDefault.keys`

**Signature:**
```python
def keys(self): ...
```

**Returns:** the backing mapping’s current keys, and only those keys. `lollipop.utils.DictWithDefault.keys` has the same stored-keys-only invariant as iteration, containment, `values()`, and `items()`.

### Component: Attribute-access mapping object

#### Class: `lollipop.utils.OpenStruct`

**Import Path:** `from lollipop.utils import OpenStruct`

**Signature:**
```python
class OpenStruct(DictMixin):
    def __init__(self, data=None): ...
```

`OpenStruct` is a mutable mapping that also exposes its keys as attributes. It is the default object container used by object schemas when no constructor is supplied.

**Required mapping behavior:**
```python
def __getitem__(self, key): ...
def __setitem__(self, key, value): ...
def __delitem__(self, key): ...
def __contains__(self, key): ...
def __iter__(self): ...
def __len__(self): ...
def keys(self): ...
```

**Behavior contract:**
- `OpenStruct()` starts empty; `OpenStruct(data)` starts with the supplied mapping’s contents.
- Mapping access is direct: `obj['name']` reads a value, `obj['name'] = value` stores it, and `del obj['name']` removes it.
- Missing mapping lookup and deletion raise `KeyError`.
- `key in obj`, `len(obj)`, iteration, `keys()`, `values()`, and `items()` operate over the current stored keys and values.
- Attribute access mirrors the same storage: `obj.name` reads `obj['name']`, `obj.name = value` writes `obj['name']`, and `del obj.name` deletes `obj['name']`.
- Missing attributes raise `AttributeError(name)`, so `hasattr(obj, name)` is false for absent keys and true for present keys.

Implement the Python repository from scratch in `/workspace/coqpit` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`coqpit` is a small Python library for defining, validating, and exchanging application configuration through standard dataclasses. It is built for projects that want configuration to live in Python code as a typed schema, while still being easy to serialize to JSON, load back into objects, and override at runtime. The repository is centered on a single public API: dataclasses that inherit from `Coqpit`.

In practice, `coqpit` is a configuration layer for training and application workflows—especially the kind of nested, multi-section settings common in machine learning projects. A config class can declare defaults, required values via the `MISSING` sentinel, nested config objects, and custom validation logic. The library then provides the mechanics to treat that schema as both a Python object and a portable JSON document.

Major workflows supported by the library include:
- **Schema definition with dataclasses**: create structured config models by subclassing `Coqpit` and annotating fields with Python types.
- **Validation and field constraints**: enforce required values, optionality, metadata-based contracts, and custom checks through `check_values()` and `check_argument()`.
- **Serialization and persistence**: convert configs to dictionaries or JSON, save them to disk, and reconstruct typed objects from JSON files.
- **Command-line overrides**: generate `argparse` options from config fields and apply nested overrides such as `--coqpit.section.value`.
- **Config composition and mutation**: update configs from dictionaries, use mapping-style access, and merge multiple config objects when building larger configurations.

Users primarily interact with `coqpit` as an embeddable Python API rather than as a standalone CLI application.

## Dataclass-based config schemas

`coqpit` schemas are ordinary Python dataclasses that inherit from `Coqpit`: annotations define the config fields, dataclass defaults define initial values, nested dataclass instances define sections, and `MISSING` marks values that may be supplied later but must not be read while unset.

### Component: Public schema imports

#### Class: `Coqpit`

**Import Path**: `from coqpit import Coqpit`
**Alternative Import Path**: `from coqpit.coqpit import Coqpit`

```python
@dataclass
class Coqpit(Serializable, MutableMapping):
    _initialized = False
```

`Coqpit` is the base class for user configuration schemas. A typical schema is declared with the standard dataclass decorator:

```python
@dataclass
class MyConfig(Coqpit):
    value: int = 10
```

`Coqpit` itself is decorated as a dataclass, and subclasses rely on normal `dataclasses` behavior: fields without defaults are constructor-required unless a separate construction path supplies them; fields with defaults or `field(default_factory=...)` are initialized by dataclasses; normal Python/dataclass inheritance rules apply.

#### Constant: `MISSING`

**Import Path**: `from coqpit import MISSING`
**Alternative Import Path**: `from coqpit.coqpit import MISSING`

```python
MISSING: Any = "???"
```

`MISSING` is the public required-later sentinel. Its intended use is a field default such as `token: str = MISSING`, allowing the object to be constructed while making reads fail until a real value is assigned.

#### Convenience export: `dataclass`

**Import Path**: `from coqpit import dataclass`

The package-level `dataclass` name is a convenience re-export of the standard `dataclasses.dataclass` decorator. It must not add custom schema behavior; using `from dataclasses import dataclass` and using `from coqpit import dataclass` are equivalent for schema declaration.

### Component: Declaring schema fields

`Coqpit` schemas support the same field shapes used by Python dataclasses, including:

- primitive defaults, e.g. `count: int = 10` or `name: str = "Coqpit"`;
- `None` defaults, including non-`Optional` annotations such as `count: int = None`;
- dictionary and list defaults through `dataclasses.field(default_factory=...)`;
- nested config sections typed as another `Coqpit` subclass, with either a direct default instance or a `default_factory`;
- lists of nested config objects such as `List[Person]`;
- union-typed schema fields such as `Union[List[Section], Section]` as dataclass declarations.

Nested schemas are not special syntax: they are ordinary dataclass fields whose value type is another `Coqpit`/serializable dataclass. Default instances and `default_factory` values are both valid declaration patterns.

### Component: Construction lifecycle

#### Method: `Coqpit.__post_init__`

```python
def __post_init__(self) -> None: ...
```

**Behavior:**
- Sets `self._initialized = True`.
- Calls `self.check_values()`.
- If that call raises `AttributeError`, the exception is swallowed.
- It does **not** call `super().__post_init__()` and does **not** automatically run `Serializable.__post_init__()` during normal `Coqpit` subclass construction.

This distinction is part of the public construction contract. `Serializable` provides validation and serialization support elsewhere, but a plain `Coqpit` dataclass instance is allowed to be constructed with patterns such as `field_name: int = None` even though that annotation is not explicitly optional. Any stricter application-level validation should be implemented in `check_values()` or invoked through the dedicated validation APIs.

#### Method: `Coqpit.check_values`

```python
def check_values(self) -> None: ...
```

The base implementation is a no-op. Schema classes may override it to enforce domain-specific constraints. Because `__post_init__` catches `AttributeError`, validation code that accesses an unset `MISSING` field during initialization does not prevent construction via that specific exception type.

### Component: Required-later fields with `MISSING`

#### Attribute access contract

`Coqpit` overrides normal attribute access for the sentinel value. When any accessed attribute currently stores a string equal to `"???"`, attribute access raises:

```python
AttributeError(f" [!] MISSING field {arg} must be defined.")
```

The check is value-based, not declaration-based: any string attribute whose current value is exactly `"???"` behaves this way, even if it was not originally declared with `= MISSING`. Assigning a non-sentinel value makes the attribute readable again.

Important boundary: this contract applies to normal attribute reads such as `config.name`. Other access paths may expose raw stored values according to their own mapping or serialization behavior.

### Component: Relationship to supporting features

`Coqpit` inherits from a serializable dataclass base so that the same schema can later be serialized, deserialized, validated, loaded from JSON, and overridden from argparse. Those behaviors are separate abilities; for schema declaration, the critical contract is that `Coqpit` subclasses are standard dataclasses with the construction lifecycle described above.

Runtime composition through `merge()` also exists, but it is an in-place config composition helper rather than part of basic schema declaration. At the schema layer, ordinary dataclass inheritance and ordinary nested fields are the primary composition mechanisms.

## Serializable configuration models

`coqpit` uses `coqpit.coqpit.Serializable` as the dataclass mixin behind dictionary/JSON conversion: it emits declared fields as plain Python data and rebuilds declared dataclass fields from dictionaries for higher-level `Coqpit` workflows.

### Component: `Serializable` base model

**Import Path**: `from coqpit.coqpit import Serializable`
`Serializable` is public from `coqpit.coqpit`; it is not re-exported by the top-level `coqpit` package.

#### Class: `coqpit.coqpit.Serializable`

**Signature:**
```python
@dataclass
class Serializable:
    def __post_init__(self) -> None: ...
    def validate(self) -> None: ...
    def to_dict(self) -> dict: ...
    def serialize(self) -> dict: ...
    def deserialize(self, data: dict) -> "Serializable": ...
    @classmethod
    def deserialize_immutable(cls, data: dict) -> "Serializable": ...
```

**Construction-time validation:**
- `__post_init__()` runs field contract validation for dataclass instances.
- If a field value is `None`, the field annotation must be optional, i.e. include `None` in its typing arguments. Otherwise construction raises `TypeError(f"{field.name} is not optional")`. Non-optional plain types such as `int` may surface `AttributeError` from the optionality check on some annotations.
- If a dataclass field has `metadata={"contract": callable}`, the callable is applied to non-`None` values; a false result raises `ValueError(f"break the contract for {field.name}, {self.__class__.__name__}")`.
- Fields left as the internal required-constructor placeholder raise `TypeError(f"__init__ missing 1 required argument: '{key}'")`.

### Component: Serialization API

#### Method: `coqpit.coqpit.Serializable.serialize`

**Signature:**
```python
def serialize(self) -> dict: ...
```

**Returns:** a plain `dict` containing only declared dataclass fields, in dataclass field order.

**Raises:**
- `TypeError("need to be decorated as dataclass")` if called on an object that is not a dataclass instance.

**Notes (Logic & Behavior):**
- Serialization is field-driven: undeclared instance attributes are not emitted.
- `pathlib.Path` values become strings.
- `dict` values keep their keys and recursively serialize each value.
- `list` values recursively serialize each element.
- Nested `Serializable` instances are represented by their own `serialize()` result.
- A stored `Serializable` subclass object is also accepted by the serializer in the same permissive style, although normal config fields are expected to hold instances or plain values.

#### Method: `Serializable.to_dict`

**Signature:**
```python
def to_dict(self) -> dict: ...
```

On `Serializable` itself, `to_dict()` is a shallow field mapping: each declared field name maps to `getattr(self, field.name)` without recursive JSON-safe conversion. `Coqpit` overrides this method so `Coqpit.to_dict()` returns `self.serialize()` instead.

### Component: Dictionary deserialization API

#### Method: `Serializable.deserialize`

**Signature:**
```python
def deserialize(self, data: dict) -> "Serializable": ...
```

**Behavior:** mutates the existing object and returns `self`.

**Raises and edge cases:**
- `data` must be a `dict`; otherwise raises a bare `ValueError()`.
- Only declared dataclass fields are processed. Extra keys in `data` are ignored.
- If a declared field is absent from `data` and the current instance already has that attribute in `vars(self)`, the current value is kept.
- If a declared field is absent and no current instance value exists, raises `ValueError(f' [!] Missing required field "{field.name}"')`.
- `None` input values are assigned as `None` without type conversion.
- The public missing sentinel is the string `"???"`. When this value is deserialized through the mutable path, the implementation attempts to report `deserialized with unknown value for <field> in <self.__name__>`; for ordinary instances that do not define `__name__`, the observable exception is `AttributeError("'<ClassName>' object has no attribute '__name__'")`.

#### Method: `Serializable.deserialize_immutable`

**Signature:**
```python
@classmethod
def deserialize_immutable(cls, data: dict) -> "Serializable": ...
```

**Behavior:** builds and returns `cls(**init_kwargs)` from serialized data.

**Raises and edge cases:**
- `data` must be a `dict`; otherwise raises a bare `ValueError()`.
- Extra keys are ignored.
- If a declared field is absent and exists as a class attribute in `vars(cls)`, that class value is used. Otherwise it raises `ValueError(f' [!] Missing required field "{field.name}"')`.
- `None` is preserved.
- A value equal to `"???"` raises `ValueError("Deserialized with unknown value for {} in {}".format(field.name, cls.__name__))`.

**Shared type conversion rules:**
- Nested fields whose declared type is a `Serializable` subclass are rebuilt with that class’s `deserialize_immutable()`.
- `List[T]` fields deserialize each element as `T`. Multi-argument list annotations raise `ValueError(" [!] Coqpit does not support multi-type hinted 'List'")`; bare lists are left as supplied.
- `dict`/`Dict` fields preserve keys and recursively rebuild values based on each serialized value’s runtime type, not the declared key/value type parameters.
- `Union[...]` fields try branches in declared order and stop at the first branch that completes without `ValueError`. If all branches raise `ValueError`, the original value is returned rather than raising a dedicated union error.
- For primitive target types (`int`, `float`, `str`, `bool`), string and boolean inputs are returned unchanged regardless of the target primitive type. Numeric inputs are cast with the target type, except `float("inf")` and `float("-inf")`, which are preserved unchanged. Other values for primitive targets may deserialize to `None` rather than immediately raising.
- Unsupported non-primitive target/value combinations raise `ValueError(f" [!] '{type(x)}' value type of '{x}' does not match '{field_type}' field type.")`.
- `Path` values are explicitly made JSON-safe during serialization by becoming strings; there is no separate typed `Path` restoration rule in `Serializable` deserialization.

### Component: Round-trip validation and `Coqpit` interaction

#### Method: `Serializable.validate`

**Signature:**
```python
def validate(self) -> None: ...
```

`validate()` first reruns the field contract checks, then serializes the object and JSON-encodes/decodes that serialized form. In the current public behavior, deserialization is invoked as a method on `self.__class__` rather than on a constructed receiver. For ordinary subclasses that inherit `Serializable.deserialize` unchanged, this surfaces `TypeError("Serializable.deserialize() missing 1 required positional argument: 'data'")` after successful serialization. If a subclass supplies compatible behavior and the reconstructed value compares unequal to `self`, `validate()` raises `ValueError("could not be deserialized with same value")`.

`Coqpit` inherits this conversion layer. Its `from_dict()`, `new_from_dict()`, and `load_json()` use `deserialize()` / `deserialize_immutable()` semantics, while its `to_dict()` deliberately returns the recursive `serialize()` form rather than `Serializable.to_dict()`’s shallow mapping.

## Runtime validation and field contracts

`coqpit` separates custom config validation from the lower-level dataclass contract checks inherited from `Serializable`. `Coqpit` construction runs the `check_values()` hook, while optional-type checks, field metadata contracts, and serialization round-trip validation belong to the `Serializable` layer and are not automatically chained by `Coqpit.__post_init__`.

### Component: `Coqpit` validation lifecycle

**Import Path**: `from coqpit import Coqpit, MISSING` (public package form); `from coqpit.coqpit import Coqpit, MISSING` is also used by repository code.

#### Class: `coqpit.coqpit.Coqpit`

```python
@dataclass
class Coqpit(Serializable, MutableMapping):
    _initialized = False

    def __post_init__(self) -> None: ...
    def check_values(self) -> None: ...
    def load_json(self, file_name: str) -> None: ...
    def from_dict(self, data: dict) -> None: ...
    @classmethod
    def new_from_dict(cls, data: dict) -> "Coqpit": ...
```

**Initialization behavior:**
- `Coqpit.__post_init__()` sets `self._initialized = True` and calls `self.check_values()`.
- It catches and suppresses **any** `AttributeError` raised during `check_values()`, including errors caused by accessing an unset `MISSING` field.
- `Coqpit.__post_init__()` overrides the base mixin hook and does **not** call `Serializable.__post_init__()`. Therefore `Serializable` optional/metadata contract checks are not automatic during normal `Coqpit` subclass construction unless a subclass explicitly invokes them or `validate()` is called.

**Custom validation hook:**
- The base `check_values(self)` method is a no-op. Subclasses override it for domain checks, usually by converting the instance to a plain dict and calling `check_argument()`.
- `load_json(file_name)` reads JSON, deserializes it into the current object, and then calls `self.check_values()`.
- `from_dict(data)` only performs in-place deserialization; it does not explicitly call `check_values()` afterward.
- `new_from_dict(data)` constructs a new instance through the immutable deserialization path, so the normal dataclass/`Coqpit` construction hook applies to the new object.

**Required-field access contract:**
- `MISSING` is the string sentinel `"???"`.
- Attribute access on a `Coqpit` field whose stored value is exactly `"???"` raises:
  ```python
  AttributeError(f" [!] MISSING field {arg} must be defined.")
  ```
- This access-time check is separate from constructor required arguments and from deserialization errors.

### Component: explicit field checks with `check_argument`

**Import Path**: `from coqpit import check_argument` (public package form); `from coqpit.coqpit import check_argument` is also supported.

#### Function: `coqpit.coqpit.check_argument`

```python
def check_argument(
    name,
    c,
    is_path: bool = False,
    prerequest: str = None,
    enum_list: list = None,
    max_val: float = None,
    min_val: float = None,
    restricted: bool = False,
    alternative: str = None,
    allow_none: bool = True,
) -> None: ...
```

**Parameters and behavior:**
- `name`: key in the config dictionary `c` to validate.
- `c`: plain config dictionary.
- `allow_none`: checked first. If `allow_none` is `True` and `c[name] is None`, the function returns `None` immediately. If `allow_none` is `False`, it asserts that `c[name] is not None` with message ` [!] None value is not allowed for {name}.`
- Because `c[name]` is read before the `restricted` membership assertion, a missing `name` may raise raw `KeyError` instead of `AssertionError`.
- `restricted=True` asserts `name in c.keys()` with message ` [!] {name} not defined in config.json`.
- `prerequest` is the exact parameter name. For a single prerequisite string, it must either be `None` or exist in `c.keys()`, otherwise the assertion message is ` [!] prequested fields {prerequest} for {name} are not defined.`
- For `prerequest` as a list, compatibility follows the current behavior: the assertion passes when at least one listed field is **not** present in `c.keys()`, and fails when all listed fields are present. The failure message is also ` [!] prequested fields {prerequest} for {name} are not defined.`
- `is_path=True` asserts `os.path.exists(c[name])` with message ` [!] path for {name} ("{c[name]}") does not exist.`
- If `alternative in c.keys()` and `c[alternative] is not None`, the function returns before range and enum checks.
- If `name` is present, `max_val` enforces `c[name] <= max_val` with ` [!] {name} is larger than max value {max_val}`.
- If `name` is present, `min_val` enforces `c[name] >= min_val` with ` [!] {name} is smaller than min value {min_val}`.
- If `enum_list` is provided, the check is exactly value-lowercasing against the provided list: `c[name].lower() in enum_list`. The allowed list is not normalized. Failure message: ` [!] {name} is not a valid value`.

**Returns and raises:**
- Returns `None` on success or early success.
- Validation failures use `AssertionError` with the messages above.
- Lookup/type errors can propagate when caller data is incompatible, such as a missing `name` or a non-string enum value without `.lower()`.

### Component: `Serializable` contract layer used by validation

`Serializable` is the supporting dataclass mixin below `Coqpit`. Its contract checks matter for explicit validation and for non-`Coqpit` dataclasses that inherit it directly, but `Coqpit` does not automatically delegate to its post-init method.

```python
@dataclass
class Serializable:
    def __post_init__(self) -> None: ...
    def validate(self) -> None: ...
```

**Field contract checks:**
- `Serializable.__post_init__()` runs `_validate_contracts()` and then rejects fields whose value is the internal no-default placeholder with:
  ```python
  TypeError(f"__init__ missing 1 required argument: '{key}'")
  ```
- `_validate_contracts()` inspects dataclass fields.
  - If a value is `None`, the field must be annotated as optional by including `NoneType` in the annotation arguments; otherwise the intended failure is `TypeError(f"{field.name} is not optional")`. Plain non-typing annotations can surface the underlying optionality-check error instead.
  - If `field.metadata` contains a callable under key `"contract"`, it is applied only when the value is not `None`.
  - A falsey contract result raises:
    ```python
    ValueError(f"break the contract for {field.name}, {self.__class__.__name__}")
    ```
  - The contract callback is a predicate only; it does not transform the stored value.

**Round-trip validation:**
- `validate()` re-runs the field contract checks, serializes the object to JSON-safe data, passes that data through a JSON encode/decode round trip, and compares the deserialized value with the original object.
- It returns `None` when validation succeeds and is not intended to mutate the original object.
- If the round-tripped object is not equal to the original, it raises:
  ```python
  ValueError("could not be deserialized with same value")
  ```
- Errors from field contracts, serialization, JSON conversion, or deserialization propagate. Deserialization rejects the public `MISSING` sentinel rather than accepting it as a normal value; the classmethod construction path reports `ValueError("Deserialized with unknown value for {field.name} in {cls.__name__}")` for that case.

## Custom config value checks

`coqpit` exposes custom/domain validation through `Coqpit.check_values()` and the helper `coqpit.coqpit.check_argument`. This layer is separate from dataclass type and metadata-contract validation: it is intended for application rules such as required config keys, numeric ranges, allowed string values, prerequisite fields, filesystem paths, fallback alternatives, and explicit `None` handling.

### Component: direct value validation with `coqpit.coqpit.check_argument`

**Import Path**: primary/canonical `from coqpit.coqpit import check_argument`; package re-export also supported as `from coqpit import check_argument`.

#### Function: `coqpit.coqpit.check_argument`

**Signature:**
```python
def check_argument(
    name,
    c,
    is_path: bool = False,
    prerequest: str = None,
    enum_list: list = None,
    max_val: float = None,
    min_val: float = None,
    restricted: bool = False,
    alternative: str = None,
    allow_none: bool = True,
) -> None: ...
```

**Parameters and branch-order behavior:**
- `name`: key in `c` to validate.
- `c`: config dictionary, commonly produced with `dataclasses.asdict(self)` inside a config object.
- `allow_none`: evaluated first by reading `c[name]`. If `allow_none` is `True` and `c[name] is None`, the function returns immediately before `restricted`, `prerequest`, path, alternative, range, or enum checks. If `allow_none` is `False`, `c[name]` must not be `None`.
- `restricted`: if `True`, checks that `name in c.keys()` after the initial `c[name]` access.
- `prerequest`: optional prerequisite field name or list of field names. For a single string, the field must be present in `c`. For a list, the current public behavior is unusual: validation passes when at least one listed prerequisite is missing, and fails when all listed prerequisites are present (including an empty list).
- `is_path`: if `True`, requires `os.path.exists(c[name])`.
- `alternative`: after path/prerequisite checks, if `alternative` is a key in `c` and `c[alternative] is not None`, the function returns and skips range and enum checks for `name`; a missing alternative key is ignored.
- `max_val` / `min_val`: when provided, enforce `c[name] <= max_val` and `c[name] >= min_val`.
- `enum_list`: when provided, checks `c[name].lower() in enum_list`. Only the value is lowercased; `enum_list` entries are not normalized by the helper.

**Returns:**
- `None` on success.

**Raises:**
- `KeyError` can be raised before any assertion if `name` is absent, because `c[name]` is read before the `restricted` membership assertion.
- `AssertionError` for failed validation checks, with these exact messages:
  - ` [!] None value is not allowed for {name}.`
  - ` [!] {name} not defined in config.json`
  - ` [!] prequested fields {prerequest} for {name} are not defined.`
  - ` [!] path for {name} ("{c[name]}") does not exist.`
  - ` [!] {name} is larger than max value {max_val}`
  - ` [!] {name} is smaller than min value {min_val}`
  - ` [!] {name} is not a valid value`
- Other ordinary Python errors may surface for incompatible values, such as calling `.lower()` on a non-string when `enum_list` is used.

### Component: `Coqpit.check_values()` validation hook

`Coqpit.check_values(self)` is the hook where config subclasses compose calls to `check_argument`. The base implementation is a no-op. Config classes are expected to be dataclasses, and a typical pattern is:

```python
from dataclasses import asdict, dataclass
from coqpit import Coqpit, check_argument

@dataclass
class MyConfig(Coqpit):
    field_name: int = 10

    def check_values(self):
        c = asdict(self)
        check_argument("field_name", c, restricted=True, min_val=0)
```

**Lifecycle:**
- During normal dataclass construction, `Coqpit.__post_init__()` sets `_initialized = True`, calls `self.check_values()`, and suppresses `AttributeError` raised by that call.
- `Coqpit.load_json(...)` calls `self.check_values()` after deserializing JSON into the existing instance.
- `Coqpit.parse_args(...)` calls `self.check_values()` after applying CLI overrides.
- `Coqpit.parse_known_args(...)` applies recognized overrides through `parse_args(...)`, so the same post-override validation runs.
- `Coqpit.init_from_argparse(...)` constructs `cls(**args_with_lists_processed)`, so `check_values()` runs indirectly through normal dataclass/`Coqpit.__post_init__()` construction.

Use `check_argument` for domain-specific value rules. Use the separate `Serializable` validation layer for annotation optionality, dataclass field metadata contracts, and serialization round-trip checks.

## Dictionary-style config access

`coqpit` config objects are dataclasses, but `coqpit.coqpit.Coqpit` also implements the mutable-mapping surface needed for key iteration, `[]` access, containment checks, dict expansion, copying, pretty-printing, and shallow key/path-based mutation.

### Component: Public `Coqpit` mapping interface

#### Class: `coqpit.coqpit.Coqpit`

**Import Path**: primary `from coqpit.coqpit import Coqpit`; package-level re-export `from coqpit import Coqpit` is also supported.

**Signature:**
```python
@dataclass
class Coqpit(Serializable, MutableMapping):
    _initialized = False
```

`coqpit.coqpit.Coqpit` is the owning class for the dict-style API. User config classes normally subclass it as dataclasses.

**Mapping methods and behavior:**
```python
def __iter__(self)
def __len__(self)
def __getitem__(self, arg: str)
def __setitem__(self, arg: str, value: Any)
def __delitem__(self, arg: str)
def __contains__(self, arg: str)
def has(self, arg: str) -> bool
def get(self, key: str, default: Any = None)
def items(self)
def to_dict(self) -> dict
```

- Iteration yields dataclass field names from `dataclasses.asdict(self)`, and `__len__` returns the number of dataclass fields. Together with `__getitem__`, this allows expansion such as `dict(**config)` for initialized configs.
- `__getitem__` returns the raw stored instance attribute from `self.__dict__`. A missing key raises `KeyError`.
- `__setitem__` is shallow and delegates to attribute assignment. It does not deserialize nested dictionaries and does not run `check_values()`.
- `__delitem__` delegates to `delattr`; deleting a missing attribute raises `AttributeError`.
- `has()` checks `arg in vars(self)`, not dataclass field metadata.
- `get()` first calls `has(key)`. If true, it returns `dataclasses.asdict(self)[key]`; otherwise it returns `default`. Therefore nested dataclasses returned by `get()` are converted to plain dictionaries, unlike `__getitem__`, which returns the raw nested object.
- `items()` returns `dataclasses.asdict(self).items()`, so nested dataclasses are represented as dictionaries in the item view.
- `to_dict()` on `Coqpit` overrides the lower-level `Serializable.to_dict()` and returns the serialized/JSON-safe representation produced by `self.serialize()`.
- `__contains__` checks membership in `self.to_dict()`.

**`MISSING` interaction:** attribute access to a field whose stored value is the sentinel string `"???"` raises `AttributeError(f" [!] MISSING field {arg} must be defined.")`. In contrast, `config["field"]` reads `self.__dict__` directly and returns the raw sentinel. Methods based on `asdict()` or serialization, including iteration, `get()`, `items()`, `to_dict()`, and containment, may trigger the attribute-access error for unresolved `MISSING` fields.

### Component: Copying, display, and shallow dict mutation

#### Method: `coqpit.coqpit.Coqpit.copy`

**Signature:**
```python
def copy(self)
```

Returns a dataclass replacement clone of the same class. The clone is a separate object for ordinary field reassignment; no deep-copy guarantee is implied for nested mutable values beyond normal `dataclasses.replace` semantics.

#### Method: `coqpit.coqpit.Coqpit.pprint`

**Signature:**
```python
def pprint(self) -> None
```

Prints `dataclasses.asdict(self)` using `pprint.pprint` and returns `None`.

#### Method: `update`

**Signature:**
```python
def update(self, new: dict, allow_new=False) -> None
```

Performs a shallow attribute update from a dictionary. With `allow_new=False`, every key must already exist as an attribute or `KeyError(f" [!] No key - {key}")` is raised. With `allow_new=True`, unknown keys are added with `setattr`. This method does not run validation.

#### Method: `from_dict`

**Signature:**
```python
def from_dict(self, data: dict) -> None
```

Updates the current instance in place by delegating to typed deserialization. It returns `None`; deserialization errors propagate as `ValueError`.

### Component: Dict/JSON-adjacent helpers on `Coqpit`

These helpers are included here because they expose configs as dictionaries or rebuild configs from dictionary-shaped data; fuller persistence behavior belongs to the JSON workflow.

#### Method: `coqpit.coqpit.Coqpit.to_json`

**Signature:**
```python
def to_json(self) -> str
```

Returns `json.dumps(dataclasses.asdict(self), indent=4, default=...)` as a string. The custom JSON default converts `pathlib.Path` values to strings and raises `TypeError(f"Can't encode object of type {type(obj).__name__}")` for unsupported objects.

#### Method: `coqpit.coqpit.Coqpit.save_json`

**Signature:**
```python
def save_json(self, file_name: str) -> None
```

Opens `file_name` for writing with `encoding="utf8"` and writes `json.dump(dataclasses.asdict(self), f, indent=4)`. It returns `None`. Unlike `to_json()`, this method does not pass the custom JSON default hook, so non-JSON-native objects are handled by the standard `json.dump` behavior.

#### Method: `coqpit.coqpit.Coqpit.load_json`

**Signature:**
```python
def load_json(self, file_name: str) -> None
```

Opens `file_name` for reading with `encoding="utf8"`, reads the full text, parses it as JSON, mutates the existing object through typed deserialization, then calls `self.check_values()`. It returns `None`. Extra keys in the JSON are effectively ignored because deserialization is driven by the receiver’s declared dataclass fields; missing required declared fields and type mismatches propagate as `ValueError`.

#### Class method: `coqpit.coqpit.Coqpit.new_from_dict`

**Signature:**
```python
@classmethod
def new_from_dict(cls: Serializable, data: dict) -> "Coqpit"
```

Constructs and returns a new instance of `cls` from a plain dictionary using the same typed deserialization layer as JSON loading. Non-dict input raises a bare `ValueError()`. Missing required fields raise `ValueError` with text containing `Missing required field`; type conversion/deserialization failures also propagate as `ValueError`.

#### Method: `coqpit.coqpit.Coqpit.merge`

**Signature:**
```python
def merge(self, coqpits: Union["Coqpit", List["Coqpit"]])
```

Merges one `Coqpit` instance or a list of instances into the receiver in place. For each source, runtime attributes, annotations, and dataclass field metadata are copied onto `self`; when multiple sources define the same name, later sources overwrite earlier values. The method does not create a new object and does not run validation.

### Component: Argparse-backed dotted path updates

These methods are broader than core mapping access, but they use the same mutable config object model and dotted field paths to update attributes and list elements.

#### Class method: `coqpit.coqpit.Coqpit.init_argparse`

**Signature:**
```python
@classmethod
def init_argparse(
    cls,
    parser: Optional[argparse.ArgumentParser] = None,
    arg_prefix="coqpit",
    help_prefix="",
    relaxed_parser=False,
) -> argparse.ArgumentParser
```

Creates a new `argparse.ArgumentParser()` when `parser` is falsy; otherwise mutates and returns the supplied parser. Added option names use dotted paths such as `--coqpit.val_a`, and their `dest` keys preserve the same dotted names for later prefix stripping. Nested objects and list elements with defaults are exposed through dotted/indexed paths when supported. `relaxed_parser=True` suppresses strict failures for some parser-unfriendly field types during parser construction.

#### Class method: `coqpit.coqpit.Coqpit.init_from_argparse`

**Signature:**
```python
@classmethod
def init_from_argparse(
    cls,
    args: Optional[Union[argparse.Namespace, List[str]]] = None,
    arg_prefix: str = "coqpit",
) -> "Coqpit"
```

Creates a new config instance from argparse values. If `args` is falsy, it parses from `sys.argv` using `cls.init_argparse(arg_prefix=arg_prefix)`. If `args` is a `list`, it first parses that list. Before constructing the dataclass, default object/list fields that can be targeted by dotted overrides are pre-seeded, parsed keys beginning with `arg_prefix + "."` have that prefix stripped, dotted/indexed assignments are applied into the constructor keyword structure, and the method returns `cls(**kwargs)` so normal dataclass construction and validation run afterward.

#### Method: `coqpit.coqpit.Coqpit.parse_args`

**Signature:**
```python
def parse_args(
    self,
    args: Optional[Union[argparse.Namespace, List[str]]] = None,
    arg_prefix: str = "coqpit",
) -> None
```

Updates the existing object in place. If `args` is falsy, it parses from `sys.argv`; if `args` is a `list`, it first parses the list with an initialized parser. For each parsed namespace key, a leading `arg_prefix + "."` is stripped, the dotted/indexed target path must already exist, and assignment is then applied to the target attribute or list element. Missing dotted targets detected through attribute/type lookup raise `Exception(f" [!] '{k}' not exist to override from argparse.")`. `self.check_values()` runs once after all assignments, and the method returns `None`.

#### Method: `coqpit.coqpit.Coqpit.parse_known_args`

**Signature:**
```python
def parse_known_args(
    self,
    args: Optional[Union[argparse.Namespace, List[str]]] = None,
    arg_prefix: str = "coqpit",
    relaxed_parser=False,
) -> List[str]
```

Builds a parser with `relaxed_parser=relaxed_parser`, parses known arguments from `sys.argv` when `args` is falsy or from the supplied list when `args` is a list, then applies the recognized namespace by calling `self.parse_args(args)`. It returns the unknown argument list unchanged and in order. The relaxation flag affects parser construction for `parse_known_args`; application of the recognized namespace follows normal `parse_args` update behavior.

## Config mutation and composition

`coqpit` supports mutating an existing dataclass config from plain Python dictionaries, constructing a new typed config from dictionary data, and composing broader config objects by merging other `Coqpit` instances into a receiver.

### Component: Public owner and import forms

#### Class: `coqpit.coqpit.Coqpit`

**Import Path**: primary public form `from coqpit import Coqpit`; module-level form `from coqpit.coqpit import Coqpit` is also supported.

The mutation and composition APIs are instance/class methods on `Coqpit` subclasses. User config classes should still be declared as dataclasses that inherit from `Coqpit`.

### Component: In-place dictionary mutation

#### `Coqpit.update`

**Signature:**
```python
def update(self, new: dict, allow_new=False) -> None: ...
```

**Behavior:**
- Iterates over `new.items()` and assigns each value with normal attribute assignment.
- With `allow_new=True`, every key is accepted and added/replaced via `setattr(self, key, value)`.
- With `allow_new=False`, a key is accepted when `hasattr(self, key)` is true; this is broader than dataclass-field membership and can include inherited/class attributes. If `hasattr` is false, it raises `KeyError(f" [!] No key - {key}")`.
- The update is shallow: nested dictionaries are not recursively merged or deserialized, values are not type-converted, and `check_values()` is not called.
- Returns `None`.

#### `Coqpit.from_dict`

**Signature:**
```python
def from_dict(self, data: dict) -> None: ...
```

**Behavior:**
- Mutates the existing object in place using the library’s typed deserialization layer, then returns `None`.
- Requires `data` to be a `dict`; non-dict input raises `ValueError()`.
- For each declared dataclass field, an absent key keeps the current instance value when that attribute is already present. If no current value exists, it raises `ValueError(f' [!] Missing required field "{field.name}"')`.
- Present values are converted according to the declared field type: nested `Coqpit`/serializable dataclasses are rebuilt from dictionaries, `List[T]` entries are converted element-by-element, `dict` values are deserialized recursively by value, `Union[...]` alternatives are tried in declared order, and primitive numeric values are cast where supported.
- `None` is preserved as `None`.
- A present value equal to the `MISSING` sentinel (`"???"`) is rejected by the mutable deserialization path. For ordinary `Coqpit` instances this path surfaces as an `AttributeError` for missing instance attribute `__name__` while building the rejection message.
- `from_dict()` does **not** call `check_values()`; this differs from `load_json()` and CLI parse methods, which re-run the validation hook after applying data.

### Component: New-instance construction from dictionaries

#### `Coqpit.new_from_dict`

**Signature:**
```python
@classmethod
def new_from_dict(cls, data: dict) -> "Coqpit": ...
```

**Behavior:**
- Constructs and returns a new instance of `cls` from dictionary data using the same typed conversion rules as `from_dict()`.
- Requires `data` to be a `dict`; non-dict input raises `ValueError()`.
- For absent fields, class-level dataclass defaults that exist as attributes on the class are used. Required fields and fields whose only default is a `default_factory` are not filled when their key is absent; they raise `ValueError(f' [!] Missing required field "{field.name}"')`.
- Present `None` values are preserved.
- Present `MISSING` / `"???"` values raise `ValueError("Deserialized with unknown value for {} in {}".format(field.name, cls.__name__))`.
- Nested list-of-config data such as `List[SomeCoqpitSubclass]` must be reconstructed into instances of the declared element type rather than left as raw dictionaries.

### Component: Shared typed deserialization rules exposed by dict mutation

The dict-based APIs above inherit the repository’s serialization-layer conversion behavior. In mutation/composition workflows, the important public effects are:

- Missing-field handling differs by path: `from_dict()` can retain existing instance values, while `new_from_dict()` can only use class-level defaults that are actually present on the class.
- `List[...]` with more than one type argument is unsupported and raises `ValueError(" [!] Coqpit does not support multi-type hinted 'List'")`.
- Unsupported value/type combinations raise `ValueError(f" [!] '{type(x)}' value type of '{x}' does not match '{field_type}' field type.")` from the conversion layer.
- Numeric infinities `float("inf")` and `float("-inf")` are preserved during primitive conversion.

### Component: Config composition with `merge`

#### `Coqpit.merge`

**Signature:**
```python
def merge(self, coqpits: Union["Coqpit", List["Coqpit"]]) -> None: ...
```

**Behavior:**
- Mutates the receiver in place and returns `None`.
- Accepts either a single config-like object or a Python `list` of config-like objects. Only `list` receives sequence handling; any other object is treated as one source object.
- Performs a shallow merge of runtime values plus field annotations/dataclass metadata, so merged fields behave like native fields on the receiver for later mapping, serialization, and schema-aware operations.
- When a list is supplied, sources are applied in list order. Later-applied sources overwrite earlier values and field metadata for duplicate names.
- When merging one config into another, duplicate field names are replaced by the merged-in source for both the attribute value and the associated annotation/dataclass-field metadata.
- No validation, deep reconciliation, or type checking is performed by `merge()` itself; sources must provide the config attributes and metadata expected by this operation.

Use `update()` for shallow value assignment, `from_dict()` / `new_from_dict()` for typed reconstruction from serialized data, and `merge()` when the receiver must acquire both the values and schema surface of other `Coqpit` instances.

## JSON persistence workflows

`coqpit` persists dataclass-based configuration objects by exporting them as JSON-compatible Python data, writing or reading JSON files, and applying the same typed deserialization rules used by dictionary reconstruction. File loading mutates an existing config and re-runs the config’s validation hook; dictionary-based reconstruction uses the same conversion layer but has different validation side effects.

### Component: Public persistence entry points on `Coqpit`

**Import Path**: primary `from coqpit import Coqpit`; also supported by repository tests/examples as `from coqpit.coqpit import Coqpit`.

#### Class: `coqpit.coqpit.Coqpit`

`Coqpit` is the public base for config dataclasses. The following methods are the JSON/dict persistence surface.

```python
def to_json(self) -> str: ...
def save_json(self, file_name: str) -> None: ...
def load_json(self, file_name: str) -> None: ...
def to_dict(self) -> dict: ...
def from_dict(self, data: dict) -> None: ...
@classmethod
def new_from_dict(cls, data: dict) -> "Coqpit": ...
```

**`to_json(self) -> str`**
- Returns a JSON string for `dataclasses.asdict(self)` formatted with `indent=4`.
- Export supports `pathlib.Path` values in this string path by converting them to strings during JSON encoding.
- Nested dataclasses are represented as nested plain dictionaries/lists because `asdict` is used before encoding.

**`save_json(self, file_name: str) -> None`**
- Writes the current config to `file_name` using UTF-8 text mode and JSON indentation of 4 spaces.
- Returns `None`.
- The file output is based on `dataclasses.asdict(self)`. Values therefore need to be acceptable to the standard JSON writer in this path; do not assume this method has the same `Path` fallback as `to_json()`.

**`load_json(self, file_name: str) -> None`**
- Reads UTF-8 JSON from `file_name`, parses it into a dictionary, deserializes it into the existing object, then calls `self.check_values()`.
- Mutates the receiver in place and returns `None`; it does not create or return a new config.
- Loading is driven by the receiver’s declared dataclass fields. Extra keys in the JSON document are ignored. For each receiver field, a present JSON value is converted according to the receiver’s field annotation.
- JSON saved from one `Coqpit` subclass can populate another compatible `Coqpit` subclass when the receiving class declares matching field names and types for the consumed values, including nested list-of-config fields.

**`to_dict(self) -> dict`**
- Returns the recursive serialized form from `self.serialize()`.
- This is the JSON-safe dictionary representation for `Coqpit`: nested `Serializable`/`Coqpit` values become dictionaries, lists and dictionaries are traversed, and `Path` values become strings.
- This intentionally differs from `Serializable.to_dict()`, whose base behavior is a shallow field-to-current-value mapping.

**`from_dict(self, data: dict) -> None`**
- Mutates the current instance in place by delegating to `self.deserialize(data)`.
- Returns `None`.
- Does **not** call `check_values()` after applying the dictionary. Use `load_json()` when the file-loading validation hook is required.

**`new_from_dict(cls, data: dict) -> "Coqpit"`**
- Constructs and returns a new instance using the classmethod deserialization path.
- Does not call an additional `check_values()` wrapper itself; any hook execution comes from normal dataclass construction of the returned object.

### Component: Deserialization contract inherited from `Serializable`

`Coqpit` inherits the conversion engine from `Serializable`; users normally reach these methods through a `Coqpit` instance or subclass rather than importing helper functions directly.

```python
def serialize(self) -> dict: ...
def deserialize(self, data: dict) -> "Serializable": ...
@classmethod
def deserialize_immutable(cls, data: dict) -> "Serializable": ...
```

**`serialize(self) -> dict`**
- Requires `self` to be a dataclass instance; otherwise raises `TypeError("need to be decorated as dataclass")`.
- Returns a dictionary containing every declared dataclass field converted to a JSON-compatible representation where supported.

**`deserialize(self, data: dict) -> "Serializable"`**
- Requires `data` to be a `dict`; non-dict input raises a bare `ValueError()`.
- Mutates the existing object and returns `self`.
- Missing-key precedence is: input value if present; otherwise the existing instance value if `field.name in vars(self)`; otherwise `ValueError(f' [!] Missing required field "{field.name}"')`.
- `None` input values are preserved as `None` without type conversion.
- A `MISSING` (`"???"`) value in this mutable path has an observable compatibility quirk: for ordinary instances it surfaces `AttributeError` while looking for `self.__name__`; if an implementation provides that name, the intended error text is `deserialized with unknown value for {field.name} in {self.__name__}`.

**`deserialize_immutable(cls, data: dict) -> "Serializable"`**
- Requires `data` to be a `dict`; non-dict input raises a bare `ValueError()`.
- Builds constructor keyword arguments and returns `cls(**init_kwargs)`.
- Missing-key precedence is: input value if present; otherwise a class attribute/default if `field.name in vars(cls)`; otherwise `ValueError(f' [!] Missing required field "{field.name}"')`. Fields supplied only by a dataclass `default_factory` are not class attributes for this fallback rule.
- `None` input values are preserved as `None`.
- A `MISSING` (`"???"`) value raises `ValueError("Deserialized with unknown value for {} in {}".format(field.name, cls.__name__))`.

### Component: Type conversion rules that affect persistence

The following rules are observable through `to_dict()`, `from_dict()`, `new_from_dict()`, and `load_json()`:

- Nested values whose declared type is a `Serializable`/`Coqpit` subclass are rebuilt through that class’s immutable deserialization path.
- `List[T]` fields convert each element as `T`. Multi-type hinted lists are rejected with `ValueError(" [!] Coqpit does not support multi-type hinted 'List'")`.
- `dict` fields are traversed by their runtime values: each non-`None` value is deserialized according to `type(value)`, not according to a declared dictionary value annotation.
- `Union[...]` fields try member types in declared order and use the first conversion that succeeds; if a branch raises `ValueError`, the next branch is tried.
- Primitive target types are `int`, `float`, `str`, and `bool`. String and boolean input values are returned unchanged. Numeric input values are cast to the target primitive type, except `float("inf")` and `float("-inf")`, which are preserved as floats.
- Export converts `pathlib.Path` values to strings, but the load/deserialization path does not reconstruct strings back into `Path` objects as a special case.
- Unsupported type mismatches raise `ValueError(f" [!] '{type(x)}' value type of '{x}' does not match '{field_type}' field type.")`.

### Component: Validation and interoperability notes

- `load_json()` is the persistence entry point that re-runs `check_values()` after applying loaded data.
- `from_dict()` mutates without re-running `check_values()`; `new_from_dict()` relies on normal construction behavior for any validation side effects.
- Because loading ignores JSON keys that are not declared on the receiver and fills absent receiver fields from existing instance values, it supports partial in-place updates and cross-class loading when the receiving schema is compatible with the serialized field data.

## Argparse integration for overrides

`coqpit` can generate `argparse` options from a `Coqpit` dataclass schema and apply dotted command-line overrides back to an existing config or a newly constructed instance. The CLI surface supports primitive fields, nested config defaults, indexed list-element overrides, whole-list replacement for empty list defaults, JSON-string parsing for `dict` fields, and mixed-CLI parsing through `parse_known_args()`.

### Component: Public argparse entry points on `Coqpit`

**Import Path**: `from coqpit.coqpit import Coqpit`
Alternative package import for public config classes: `from coqpit import Coqpit`.

#### `Coqpit.init_argparse`

```python
@classmethod
def init_argparse(
    cls,
    parser: Optional[argparse.ArgumentParser] = None,
    arg_prefix="coqpit",
    help_prefix="",
    relaxed_parser=False,
) -> argparse.ArgumentParser: ...
```

Builds or extends an `argparse.ArgumentParser` with options for dataclass fields. If `parser` is falsey/omitted, a new `argparse.ArgumentParser()` is created. The method is a classmethod, so both `Config.init_argparse(...)` and instance access such as `config.init_argparse(...)` are valid. Returned value is the parser object.

Argument names use dotted destinations with the prefix included, for example `--coqpit.val_a`, `--coqpit.nested_config.val_a`, and `--coqpit.mylist_with_default.0.val_a`. Field metadata key `"help"` contributes to help text for primitive and whole-list arguments as `Coqpit Field: ...`.

#### `Coqpit.init_from_argparse`

```python
@classmethod
def init_from_argparse(
    cls,
    args: Optional[Union[argparse.Namespace, List[str]]] = None,
    arg_prefix: str = "coqpit",
) -> "Coqpit": ...
```

Creates a new config instance from CLI values. If `args` is omitted or otherwise falsey, it parses process arguments using `cls.init_argparse(arg_prefix=arg_prefix)`. If `args` is a `List[str]`, it is first parsed by a generated parser. An already parsed `argparse.Namespace` is accepted directly.

Before construction, aggregate defaults that can be modified through dotted paths are materialized: defaulted nested objects and list defaults are available so overrides such as `--coqpit.nested_config.val_a 333` or `--coqpit.mylist_with_default.1.val_a 111` affect the object/list passed into `cls(**kwargs)`. Namespace keys beginning with `f"{arg_prefix}."` are mapped to the corresponding field path without that prefix. This path supports dataclasses with required constructor fields when the required values are provided through CLI arguments.

#### `Coqpit.parse_args`

```python
def parse_args(
    self,
    args: Optional[Union[argparse.Namespace, List[str]]] = None,
    arg_prefix: str = "coqpit",
) -> None: ...
```

Mutates an existing config in place. If `args` is omitted or falsey, process arguments are parsed with `self.init_argparse(arg_prefix=arg_prefix)`. If `args` is a `List[str]`, it is parsed by a generated parser; an `argparse.Namespace` is applied directly. Parsed keys with the configured prefix are stripped before assignment.

Dotted paths resolve through existing attributes and numeric list indices, so primitive fields, nested default objects, and existing list elements can be overwritten. Invalid paths are normalized to:

```python
Exception(f" [!] '{k}' not exist to override from argparse.")
```

where `k` is the field path after prefix stripping. After all assignments, `self.check_values()` is called, so domain validation errors from user-defined checks may propagate.

#### `Coqpit.parse_known_args`

```python
def parse_known_args(
    self,
    args: Optional[Union[argparse.Namespace, List[str]]] = None,
    arg_prefix: str = "coqpit",
    relaxed_parser=False,
) -> List[str]: ...
```

Parses known config options, applies them to `self`, and returns unknown tokens in the same order as `argparse.ArgumentParser.parse_known_args`. The supported public workflows are omitted `args` (parse process arguments) and `List[str]` input. The parser is built with `relaxed_parser` when requested. After parsing known arguments, the resulting `Namespace` is applied through `parse_args(args)` without reparsing the original list; this means recognized values receive normal `parse_args()` mutation and validation behavior, including `check_values()`.

### Component: Field-to-argument rules and tested helper

**Import Path**: `from coqpit.coqpit import _init_argparse`

Although it is a low-level helper, `coqpit.coqpit._init_argparse` is importable and defines the per-field argparse contract used by the public methods.

```python
def _init_argparse(
    parser,
    field_name,
    field_type,
    field_default,
    field_default_factory,
    field_help,
    arg_prefix="",
    help_prefix="",
    relaxed_parser=False,
): ...
```

**Returns:** the same parser object, including when a field is skipped.

**Default detection:** `field_default` counts as present only when it is truthy. Falsey defaults such as `0`, `False`, `""`, `{}`, and `[]` are not treated as concrete defaults by this helper. `field_default_factory` counts as present when it is not `None` and not the dataclasses missing sentinel; its return value is used as the default. For `default_factory=list`, list fields are still handled in whole-list mode rather than per-index mode.

**Supported field cases:**
- Primitive `int`, `float`, `str`, and `bool` fields get a single `--<path>` option. Non-bool primitives use `type=field_type`; bool uses a custom converter accepting only lowercase `"true"` and `"false"` and producing `True`/`False`.
- The bool converter’s error message is ` [!] Value for boolean field must be either "true" or "false". Got "<value>".`. When invoked through `argparse`, this surfaces through argparse’s normal parse-error path.
- `dict` fields get a single option with `type=json.loads`; their parser default is `json.dumps(field_default) if field_default else None`. These dict arguments are added without a field help string.
- Nested `Serializable`/`Coqpit` fields expose nested options only when a usable default object is available; aggregate non-primitive, non-list fields without a default are skipped.

**List modes:**
1. A list with concrete default elements exposes per-index dotted overrides only, such as `--coqpit.int_list.1 4` or `--coqpit.mylist_with_default.0.val_a 222`.
2. A list field whose default is `None` exposes one whole-list option using `nargs="*"` and `type=<inner type>`, such as `--coqpit.empty_int_list 111 222 333`.
3. A list declared with `default_factory=list` is treated like whole-list replacement mode, for example `--coqpit.list_with_default_factory blah`.

**Strict vs relaxed parser behavior:**
- Multi-type hinted lists raise `ValueError(" [!] Coqpit does not support multi-type hinted 'List'")` in strict mode.
- Empty/no-concrete-default lists with non-primitive inner types raise `NotImplementedError(" [!] Empty list with non primitive inner type is currently not supported.")` in strict mode.
- `Union[...]` fields raise `NotImplementedError(" [!] Parsing `Union` field from argparse is not yet implemented. Please create an issue.")` in strict mode.
- Other unsupported field types raise `NotImplementedError(f" [!] '{field_type}' is not supported by arg_parser. Please file a bug report.")` in strict mode.
- In relaxed mode, unsupported cases are generally skipped while building the parser rather than made parseable; this allows mixed schemas containing unsupported fields to still parse and apply supported overrides.

### Component: Observable override behavior

CLI override paths are resolved against the current object for `parse_args()` and against materialized constructor values for `init_from_argparse()`. Numeric path segments address list indices; non-numeric segments address object attributes or constructor-key paths. Existing nested defaults are therefore required for nested CLI flags to exist and be assignable. After CLI application to an existing object, validation follows the same `check_values()` hook used elsewhere in `Coqpit`.

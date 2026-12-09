Implement the Python repository from scratch in `/workspace/proto-plus-python` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`proto-plus-python` is a Python library for defining and working with Protocol Buffers through a more idiomatic Python API. Instead of treating protobuf messages as generated, low-level container objects, it lets developers declare messages and enums as Python classes and interact with them using normal attribute access, mappings, sequences, and standard Python value types where possible.

At its core, the repository wraps the `protobuf` runtime with a class-based model layer. Message and enum declarations are turned into protobuf descriptors at class creation time, grouped by module-level package metadata, and registered with a marshal system that converts between raw protobuf values and Python-facing representations. The result is a library-oriented interface for building API message types, constructing instances from dicts or protobuf objects, and moving those messages between Python objects, binary protobuf payloads, JSON, and dictionaries.

Major parts of the library include:
- **Pythonic schema declarations** for messages, enums, scalar fields, repeated fields, map fields, oneofs, and optional fields.
- **Descriptor and module assembly** that organizes related declarations under a proto package and produces the underlying protobuf classes automatically.
- **Marshaling and type conversion** for well-known protobuf types, custom conversion rules, and Python views over repeated and map containers.
- **Serialization and interchange** helpers for binary, JSON, and dict-based workflows, including field-name and enum-format controls.
- **Datetime helpers** for RFC3339 parsing/formatting and protobuf timestamp conversion with nanosecond precision.

Users primarily interact with this repository through its Python API, centered on `proto.Message`, `proto.Enum`, field declarations, module configuration, and `proto.Marshal`.

## Pythonic message declarations

Proto Plus schemas are declared with ordinary Python classes: a `proto.Message` subclass receives field declaration objects as class attributes, and class creation turns those declarations into protobuf-compatible descriptors while preserving Python-friendly message, enum, repeated, map, `oneof`, optional, nested, and JSON-name syntax.

### Component: Public field declaration APIs

The primary public declaration forms are top-level package exports:
- `import proto` then `proto.Field(...)`
- `import proto` then `proto.RepeatedField(...)`
- `import proto` then `proto.MapField(...)`

The underlying classes are also available through the fields submodule, including `proto.fields.Field` and `proto.fields.MapField` via `import proto`, and direct imports such as `from proto.fields import Field`, `RepeatedField`, or `MapField`.

### Component: Singular field declarations

#### Class: `proto.fields.Field`

**Import Path**: canonical public form `import proto` then `proto.Field(...)`; submodule access `import proto` then `proto.fields.Field`; direct form `from proto.fields import Field`.

**Signature:**
```python
class Field:
    def __init__(
        self,
        proto_type,
        *,
        number: int,
        message=None,
        enum=None,
        oneof: str = None,
        json_name: str = None,
        optional: bool = False,
    ): ...
```

**Parameters and behavior:**
- `proto_type`: a primitive `proto.ProtoType`/top-level primitive constant such as `proto.STRING`, `proto.INT32`, `proto.MESSAGE`, or `proto.ENUM`; or a shorthand message/enum reference.
- `number`: required keyword-only protobuf field number.
- `message`: explicit message type for `proto.MESSAGE` fields. Accepts proto-plus message classes, generated protobuf message classes, and string references.
- `enum`: explicit enum type for `proto.ENUM` fields. Accepts proto-plus enum classes, protobuf enum wrappers/descriptors used by the protobuf runtime, and string references.
- `oneof`: optional name of the protobuf oneof group.
- `json_name`: optional custom protobuf JSON name recorded in the generated field descriptor.
- `optional`: when `True`, enables proto3 optional presence for the field.

If `proto_type` is not an `int`, it is shorthand rather than a primitive code. Enum classes/wrappers become enum fields and populate `enum`; all other non-`int` values, including strings such as `"Foo"`, become message fields and populate `message`. Thus `proto.Field(Composer, number=1)`, `proto.Field(Color, number=2)`, and `proto.Field("Foo", number=3)` are valid declaration forms.

#### Property: `proto.fields.Field.name`

**Signature:**
```python
@property
def name(self) -> str: ...
```

`proto.fields.Field.name` returns the Python class-body attribute name assigned to the field, for example `"mass_kg"`. It is supplied during message class creation rather than by the `Field` constructor; field objects are not meant to be fully introspected before they are attached to a `proto.Message` subclass.

#### Property: `proto.fields.Field.descriptor`

**Signature:**
```python
@property
def descriptor(self) -> google.protobuf.descriptor_pb2.FieldDescriptorProto: ...
```

`proto.fields.Field.descriptor` returns a cached `FieldDescriptorProto`; repeated accesses return the same object. The descriptor records the field `name`, `number`, protobuf `type`, `json_name`, and `proto3_optional`. Its label is singular for `Field` and repeated for `RepeatedField`. For message or enum fields, `type_name` is resolved from the referenced class descriptor/metadata or from a string reference.

String references support forward, backward, and self references. An unqualified string is resolved relative to the field’s owning proto package; a string that already starts with the current package string is left as-is. This applies to both `message="Foo"` and shorthand `proto.Field("Foo", number=...)`; enum string references use the same package-relative rule when passed through `enum=`.

#### Property: `pb_type`

Field metadata exposes a `pb_type` value used by message construction and marshaling: enum fields return their enum reference, primitive fields return their primitive proto type, proto-plus message fields return the generated protobuf message class once available, and raw protobuf message classes/string references are preserved as the referenced type value.

### Component: Repeated field declarations

#### Class: `RepeatedField`

**Import Path**: canonical public form `import proto` then `proto.RepeatedField(...)`; submodule/direct forms `import proto` then `proto.fields.RepeatedField` and `from proto.fields import RepeatedField`.

**Signature:**
```python
class RepeatedField(Field):
    def __init__(
        self,
        proto_type,
        *,
        number: int,
        message=None,
        enum=None,
        oneof: str = None,
        json_name: str = None,
        optional: bool = False,
    ): ...
```

`RepeatedField` uses the same type/reference shorthand rules as `proto.fields.Field`, but marks the descriptor label as repeated. Repeated primitive, message, enum, and well-known-type fields can be initialized from iterables; message values may be supplied as message instances or compatible dictionaries, and enum values participate in the normal enum coercion rules. Runtime sequence behavior is provided by the message/marshal collection views.

### Component: Map field declarations

#### Class: `proto.fields.MapField`

**Import Path**: canonical public form `import proto` then `proto.MapField(...)`; submodule access `import proto` then `proto.fields.MapField`; direct form `from proto.fields import MapField`.

**Signature:**
```python
class MapField(Field):
    def __init__(self, key_type, value_type, *, number: int, message=None, enum=None): ...
```

**Parameters and behavior:**
- `key_type`: protobuf scalar key type for the map.
- `value_type`: protobuf value type. It may be a primitive, a message/enum class shorthand, `proto.MESSAGE`, `proto.ENUM`, or a string message shorthand.
- `number`: required keyword-only field number.
- `message` / `enum`: explicit value type for message-valued or enum-valued maps.

A `MapField` stores the key type and applies normal `Field` shorthand resolution to the value side. During message class creation, each map declaration is represented in the generated schema as a protobuf map-entry nested message and a repeated field of that entry type; after class creation, the message metadata for the user’s map attribute is a repeated entry field rather than the original `MapField` object. The generated entry message name is the PascalCase field name plus `Entry`, e.g. `tag_labels` becomes `TagLabelsEntry`. Runtime access remains mapping-like: construction accepts dictionaries, item assignment and deletion mutate the map, message-valued entries accept message instances or compatible dictionaries, and missing composite-map keys raise `KeyError` on lookup.

### Component: Declaration rules affecting generated messages

- **Nested messages and enums:** nested `proto.Message` and `proto.Enum` declarations are valid, including multiple sibling nested types and deeper nesting. Qualified names must preserve the Python nesting path so references such as `Foo.Bar` and `Foo.Bar.Baz` resolve correctly.
- **String references:** fields can refer to messages/enums declared later, declared earlier, or to the containing type itself. Fully qualified package strings are preserved when already under the current package; unqualified strings are package-prefixed.
- **Oneofs:** `oneof="name"` marks mutually exclusive fields. Assigning one member clears other members in the same group while leaving other oneof groups alone. Fields belonging to the same user-declared oneof must be contiguous in class definition order; optional-field synthetic oneofs are ordered after user-declared oneofs.
- **Optional fields:** only fields declared with `optional=True` receive class-level presence sentinel attributes. The sentinel value is the field name and supports `MyMessage.optional_field in instance`; deleting the instance attribute clears presence. Unrelated undeclared class attributes still raise `AttributeError`.
- **Trailing underscore mitigation:** if a declared field exists only with a trailing underscore, such as `spam_ = proto.Field(...)`, constructor keys and attribute access also accept the unsuffixed alias `spam`. The declared field name and metadata remain the suffixed attribute name, and unknown names still fail normally.
- **JSON field names:** `json_name` is stored on the field descriptor and is honored by JSON/dict interchange behavior.

Runtime presence checks, collection mutation, value coercion, and serialization are implemented by the message and marshal layers, but they rely on the declaration metadata described here being complete and consistent.

## Dynamic descriptor generation

Proto Plus stages protobuf `FileDescriptorProto`, message, and enum descriptors while Python classes are being declared, then finalizes the file only when nested declarations, string references, and module manifests can be resolved together. This ability is coordinated by `proto.message.MessageMeta`, `proto.message._MessageInfo`, and `proto._file_info._FileInfo`.

### Component: File-level descriptor assembly

#### Class: `proto._file_info._FileInfo`

**Import Path**: primary tested/public forms are `import proto` then `proto._file_info._FileInfo`, `from proto import _file_info` then `_file_info._FileInfo`, and `from proto._file_info import _FileInfo`.

**Signature:**
```python
class _FileInfo:
    registry: dict
    def __new__(cls, descriptor, messages, enums, name, nested, nested_enum): ...
    def ready(self, new_class) -> bool: ...
    @property
    def unresolved_fields(self): ...
    def generate_file_pb(self, new_class, fallback_salt=""): ...
```

`proto._file_info._FileInfo` is a tuple-like file registry with fields `descriptor`, `messages`, `enums`, `name`, `nested`, and `nested_enum`. `descriptor` is a mutable `google.protobuf.descriptor_pb2.FileDescriptorProto`; `messages` and `enums` are ordered mappings keyed by full proto names; `nested` and `nested_enum` hold child descriptors until their parent descriptor is assembled. The class attribute `registry` stores pending file assemblies by proto filename.

**Readiness contract:** `ready(new_class)` returns `False` while any nested message descriptor or nested enum descriptor is still waiting to be attached, while any `unresolved_fields` string reference names a full proto message/enum name not present in the file mappings, or while the defining module’s `__protobuf__.manifest` has remaining class names that are not attributes on the module. It returns `True` only when all of those blockers are clear.

##### `proto._file_info._FileInfo.generate_file_pb`

```python
def generate_file_pb(self, new_class, fallback_salt=""): ...
```

Finalizes the pending file: it computes the descriptor filename, adds the file descriptor to `descriptor_pool.Default()`, creates concrete protobuf message classes, links proto-plus message wrappers by full proto name, links enum wrappers by full proto enum name, registers each generated message class with that wrapper’s marshal through a message rule, resolves string `field.message` / `field.enum` values using the full-name mappings, and removes this file entry from `proto._file_info._FileInfo.registry`.

Filename salting is observable: if the module manifest contains `new_class.__name__`, no salt is appended; otherwise `(fallback_salt or "").lower()` is appended before `.proto`, with trailing underscores removed. If a module has a non-empty manifest but `new_class.__name__` is absent from it, a warning is logged with the text `proto-plus module {module} has a declared manifest but {class_name} is not in it`.

### Component: Metaclass-driven message descriptor creation

#### Class: `proto.message.MessageMeta`

**Import Path**: `from proto.message import MessageMeta`

```python
class MessageMeta(type):
    @classmethod
    def __prepare__(mcls, name, bases, **kwargs): ...
    def __new__(mcls, name, bases, attrs): ...
```

`proto.message.MessageMeta` is the metaclass for `proto.Message` subclasses. It preserves declaration order by preparing an `OrderedDict`, resolves the module’s proto package and marshal, computes the proto full name, stages a `DescriptorProto`, and triggers file finalization only when the owning `proto._file_info._FileInfo` is ready.

Descriptor-generation behavior:
- The proto local path comes from `__qualname__`, but function-local markers are removed so classes declared inside functions are named as normal proto messages rather than under `function.<locals>`.
- Field declaration order is preserved for descriptor field order, oneof index assignment, optional synthetic oneofs, and map-entry key/value order.
- Map fields produce a synthetic nested map-entry message marked with `map_entry`; the public map field descriptor points at that entry message as a repeated message field.
- Top-level message descriptors are placed in the file descriptor; nested message and enum descriptors are attached to the containing message when that parent is assembled.
- References to already-generated external message or enum descriptors add that other proto file name to `FileDescriptorProto.dependency`.
- String message/enum references are represented as package-qualified full proto names before finalization; generation waits until those full names are available.

##### `proto.message.MessageMeta.meta`

```python
@property
def meta(cls) -> "proto.message._MessageInfo": ...
```
Returns `cls._meta`, the metadata object for fields, package, full name, marshal, options, parent class, and generated protobuf class state.

##### `proto.message.MessageMeta.pb`

```python
def pb(cls, obj=None, *, coerce: bool = False): ...
```
With `obj is None`, returns `cls.meta.pb`, which may be `None`/falsey before manifest-delayed generation completes. With a proto-plus instance of `cls`, returns its underlying protobuf object. If `obj` is not an instance of `cls` and `coerce=False`, raises `TypeError("%r is not an instance of %s" % (obj, cls.__name__))`. If `coerce=True`, constructs `cls(obj)` first and returns that instance’s protobuf object.

##### Other metaclass methods exposed on message classes

```python
def serialize(cls, instance) -> bytes: ...
def deserialize(cls, payload: bytes) -> "Message": ...
def to_json(cls, instance, *, use_integers_for_enums=True, including_default_value_fields=None,
            preserving_proto_field_name=False, sort_keys=False, indent=2,
            float_precision=None, always_print_fields_with_no_presence=None) -> str: ...
def from_json(cls, payload, *, ignore_unknown_fields=False) -> "Message": ...
def to_dict(cls, instance, *, use_integers_for_enums=True, preserving_proto_field_name=True,
            including_default_value_fields=None, float_precision=None,
            always_print_fields_with_no_presence=None) -> dict: ...
def copy_from(cls, instance, other) -> None: ...
```

`proto.message.MessageMeta.serialize` serializes `cls.pb(instance, coerce=True).SerializeToString()`. `proto.message.MessageMeta.deserialize` parses with the generated protobuf class and returns a wrapped proto-plus instance; protobuf unknown-field preservation follows the runtime.

`proto.message.MessageMeta.to_json` and `proto.message.MessageMeta.to_dict` delegate to protobuf JSON formatting. If `including_default_value_fields` and `always_print_fields_with_no_presence` are both set and differ, both raise `ValueError("Arguments `always_print_fields_with_no_presence` and `including_default_value_fields` must match")`; if neither is set, fields without presence are printed. On protobuf 3.x/4.x the normalized flag is passed as `including_default_value_fields`; on protobuf 5.x+ it is passed as `always_print_fields_with_no_presence`, and setting `including_default_value_fields` emits a `DeprecationWarning` whose message begins `The argument `including_default_value_fields` has been removed from Protobuf 5.x.` `to_json` defaults to lowerCamelCase field names and `indent=2`; `indent=None` produces compact JSON. `to_dict` defaults to `preserving_proto_field_name=True` and returns Python dictionaries/lists for nested messages, maps, and repeated fields.

`proto.message.MessageMeta.from_json` parses into a new empty instance. Unknown JSON fields raise `google.protobuf.json_format.ParseError` unless `ignore_unknown_fields=True`. Parsing accepts protobuf JSON names, preserved snake_case names, and declared `json_name` aliases.

`proto.message.MessageMeta.copy_from` mutates the target `instance` in place by copying into `cls.pb(instance)`. `other` may be another `cls` instance, an instance of `cls.pb()`, or a mapping coerced with `cls._meta.pb(**other)`. Any other `other` raises `TypeError("invalid argument type to copy to {}: {}".format(cls.__name__, other.__class__.__name__))`; an invalid target `instance` follows the `proto.message.MessageMeta.pb` error contract.

### Component: Per-message metadata

#### Class: `proto.message._MessageInfo`

**Import Path**: `from proto.message import _MessageInfo`

```python
class _MessageInfo:
    def __init__(self, *, fields: list, package: str, full_name: str,
                 marshal, options) -> None: ...
    @property
    def pb(self): ...
```

`proto.message._MessageInfo` stores the metadata attached as `MessageClass._meta` and exposed by `proto.message.MessageMeta.meta`: `package`, `full_name`, protobuf `options`, ordered `fields` keyed by field name, ordered `fields_by_number` keyed by field number, the active `marshal`, and `_pb`. After class creation, `parent` is assigned to the owning message class and each field receives that parent reference.

##### `proto.message._MessageInfo.pb`

```python
@property
def pb(self): ...
```
Returns the generated protobuf message class, or `None` before descriptor generation has completed. This falsey pre-finalization state is expected for manifest-coordinated modules until the final manifest member is declared and `proto._file_info._FileInfo.generate_file_pb` runs.

### Component: Cross-feature dependencies

Descriptor generation assumes field objects have already produced correct field descriptors, including normalized package-qualified string `type_name` values, `json_name`, optional presence flags, and oneof metadata. Module package, marshal name, and manifest behavior come from module-level proto configuration. Once a file is finalized, generated protobuf classes are registered with the appropriate marshal so message construction, attribute access, repeated/map views, and serialization can convert between raw protobuf values and proto-plus wrappers.

## Module-level proto configuration

Proto Plus modules can declare shared protobuf metadata once so every top-level `proto.Message` and `proto.Enum` in that Python module uses the same proto package, marshal namespace, and optional manifest-driven descriptor lifecycle. The normal pattern is to set `__protobuf__ = proto.module(...)` at module scope before declaring message or enum classes.

### Component: Public module metadata declaration

#### Function: `proto.modules.define_module`

**Import Path**: `from proto.modules import define_module`
**Public alias**: `import proto` then call `proto.module(...)` (`proto.module` is the top-level re-export of `proto.modules.define_module`).

**Signature:**
```python
def define_module(
    *, package: str, marshal: str = None, manifest: Set[str] = frozenset()
) -> ProtoModule: ...
```

**Parameters:**
- `package`: Required protobuf package name applied to declarations in the module.
- `marshal`: Optional marshal namespace. Any falsey value, including `None` or `""`, is normalized to the `package` value.
- `manifest`: Iterable/set of expected top-level message and enum declaration names for the module.

**Returns:**
A `collections.namedtuple` instance whose type name is `ProtoModule` and whose fields are exactly `package`, `marshal`, and `manifest`. It supports normal tuple/namedtuple behavior as well as attribute access. The returned values are:
- `package`: the provided package string;
- `marshal`: the provided truthy marshal string, otherwise the package string;
- `manifest`: `frozenset(manifest)`, including for the default empty manifest.

**Notes (Logic & Behavior):**
- A configured module usually contains `__protobuf__ = proto.module(package="some.package.v1")`.
- If `marshal` is not provided, declarations are registered with `proto.Marshal(name=package)`. If `marshal` is provided, the proto package and marshal namespace intentionally diverge: descriptors keep `package`, while conversion rules are registered under `proto.Marshal(name=marshal)`.
- `manifest` names are top-level declaration names, not fully qualified proto names. They apply to both `proto.Message` and `proto.Enum` declarations in the module.

### Component: Package and marshal resolution during class creation

#### Function: `proto._package_info.compile`

**Import Path**: primary tested access is `import proto` then `proto._package_info.compile(...)`. Additional supported access forms include `from proto import _package_info` then `_package_info.compile(...)`, and direct module import `from proto._package_info import compile`.

**Signature:**
```python
def compile(name: str, attrs) -> tuple[str, proto.Marshal]: ...
```

**Parameters:**
- `name`: New class name passed by a message or enum metaclass.
- `attrs`: Class attribute mapping passed to the metaclass. It is expected to provide `.get(...)`; the resolver reads `attrs.get("__module__")`.

**Returns:**
A two-item tuple `(package, marshal)`:
- `package` is the effective protobuf package string.
- `marshal` is the cached `proto.Marshal(name=...)` instance for the resolved marshal namespace; repeated calls with the same marshal name return the same marshal object identity.

**Resolution contract:**
1. Resolve the declaring Python module with `sys.modules.get(attrs.get("__module__"))`. Missing `"__module__"` or an unregistered module name must not raise.
2. If the resolved module has `__protobuf__` with a `package` attribute, use that package.
3. Otherwise, use the literal fallback package `"_default_package"`. Do not infer a proto package from the raw `attrs["__module__"]` string alone.
4. The marshal name is `module.__protobuf__.marshal` when present; otherwise it is the resolved package. When `__protobuf__` was produced by `proto.modules.define_module`, the marshal value has already been normalized so falsey marshal input becomes the package name.

For example, `proto._package_info.compile("Foo", {})` returns package `"_default_package"` and `proto.Marshal(name="_default_package")`.

### Component: Manifest-driven coordinated descriptor assembly

A non-empty manifest coordinates descriptor finalization for all listed top-level declarations in the module. While any listed manifest name is still absent from the defining module object, pending message classes may have no generated protobuf class yet (`MyMessage.pb()` is falsey), and pending enum classes may have no protobuf enum descriptor yet. Once the final listed message or enum is declared, all pending declarations in that module are finalized together and their marshal rules become available.

Observable manifest effects:
- Manifest members share the module-derived proto filename without an added class-name/full-name salt.
- Declarations in a module without a manifest, or declarations whose class name is not included in a non-empty manifest, are still generated; they receive the normal lowercase full-name salt in the generated file name.
- If a module has a non-empty manifest and a generated class is not listed in it, a logging warning is emitted with this exact message form: `proto-plus module {module} has a declared manifest but {class_name} is not in it`, where `{module}` is the defining module name and `{class_name}` is the omitted declaration name.

Use `proto.module`/`proto.modules.define_module` whenever related message and enum declarations need a stable shared package, a shared marshal namespace, or coordinated descriptor generation for cross-references and predictable descriptor filenames.

## Enum definition and coercion

Proto Plus enums are Python `IntEnum` classes that also participate in protobuf descriptor generation and marshal conversion. They can be declared as standalone or nested schema types, referenced from message fields, and converted at message boundaries between enum members, raw integers, and enum-name strings while preserving unknown wire values.

### Component: Public enum declaration surface

#### Class: `proto.enums.Enum`

**Import Path**: primary public form: `import proto` then subclass `proto.Enum`; alternate module form: `from proto.enums import Enum` or `import proto` then access `proto.enums.Enum`.

**Signature:**
```python
class Enum(enum.IntEnum, metaclass=proto.enums.ProtoEnumMeta): ...
```

**Description:**
`proto.enums.Enum` is the base class for protobuf-backed enum declarations. The package root re-exports it as `proto.Enum`, and this is the normal declaration form:
```python
class Color(proto.Enum):
    COLOR_UNSPECIFIED = 0
    RED = 1
```

**Comparison and hashing contract:**
- Enum members compare by numeric value only with plain `int` values and members of the same enum class.
- Members of different `proto.enums.Enum` subclasses must not compare equal merely because their values match; equality returns `NotImplemented` for such objects, producing normal Python inequality.
- Ordering comparisons (`<`, `<=`, `>`, `>=`) against another enum class return `NotImplemented`, which surfaces as `TypeError` in ordinary comparisons.
- `__hash__` is based on the member’s integer value, so members are usable as dictionary keys.

**Notes (Logic & Behavior):**
- Both top-level enums and nested enums declared inside a `proto.Message` are valid. Nested enums can be referenced directly as field types, e.g. `proto.Field(Foo.Color, number=1)`, and use the same coercion rules as top-level enums.
- Field declarations may reference a proto-plus enum by class, by same-package string name, or by fully qualified string name. Cross-module enum references work once the referenced module has declared the enum and descriptor generation can resolve it.
- Enum descriptors contain only actual enum members; helper attributes such as `_pb_options` are not variants.
- Enum descriptor values are ordered by numeric value for descriptor generation.
- `_pb_options` on an enum declaration is passed through to protobuf enum options. In particular, `_pb_options = {"allow_alias": True}` must permit duplicate numeric aliases; without it, duplicate aliases raise `TypeError` under the C++ protobuf runtime, while the pure-Python runtime may tolerate them.

### Component: Metaclass-added protobuf metadata

#### Supporting class: `proto.enums.ProtoEnumMeta`

`proto.enums.ProtoEnumMeta` is the metaclass used by `proto.enums.Enum`. It is available as `from proto.enums import ProtoEnumMeta` for advanced users, but ordinary enum declaration should use `proto.Enum` / `proto.enums.Enum` rather than instantiating the metaclass directly.

Every concrete proto-plus enum class receives a `_meta` object with this minimal public schema:
- `_meta.full_name`: the protobuf fully qualified enum name, including module package and nesting path.
- `_meta.pb`: initially `None`/falsey while the file descriptor is pending; after descriptor generation it becomes the generated protobuf enum descriptor.

`proto.enums.ProtoEnumMeta` also registers `proto.marshal.rules.enums.EnumRule(cls)` on the active module/package marshal keyed by the enum class itself. This registration is what lets message fields whose `pb_type` is the enum class convert values consistently, including across marshal namespaces through the normal marshal lookup rules.

### Component: Enum marshal conversion

#### Class: `proto.marshal.rules.enums.EnumRule`

**Import Path**: canonical: `from proto.marshal.rules.enums import EnumRule`; also reachable after `import proto` as `proto.marshal.rules.enums.EnumRule`.

**Signature:**
```python
class EnumRule:
    def __init__(self, enum_class: Type[enum.IntEnum]): ...
    def to_python(self, value, *, absent: bool = None): ...
    def to_proto(self, value): ...
```

`proto.marshal.rules.enums.EnumRule` converts between protobuf integer storage and Python-facing enum values for one target enum class.

##### `proto.marshal.rules.enums.EnumRule.to_proto`

**Signature:**
```python
def to_proto(self, value): ...
```

**Behavior:**
- If `value` is an instance of the target enum class, returns `value.value` as a plain `int`, not an enum instance.
- If `value` is a `str`, treats it as an enum member name and returns that member’s `.value` as a plain `int`.
- Other values, including raw integers, are returned unchanged.

**Raises:**
- `KeyError` when a string is not a member name of the target enum class.

For example, for an enum `Foo` with `BAR = 1`, `to_proto(Foo.BAR)`, `to_proto(1)`, and `to_proto("BAR")` all produce the plain integer `1`; for small interned integers this is observably the literal integer object rather than `Foo.BAR`.

##### `proto.marshal.rules.enums.EnumRule.to_python`

**Signature:**
```python
def to_python(self, value, *, absent: bool = None): ...
```

**Behavior:**
- If `value` is an `int` and is not already an instance of the target enum class, attempts to construct the target enum and returns the recognized member.
- If `value` is already a target enum member, returns it unchanged.
- Other values are returned unchanged.
- The `absent` keyword is accepted for marshal API compatibility and does not change enum conversion behavior.

**Unknown-value behavior:**
If an integer is not declared by the target enum, `proto.marshal.rules.enums.EnumRule.to_python` does not raise. It calls:
```text
warnings.warn("Unrecognized {EnumClassName} enum value: {value}")
```
and returns the original integer unchanged, e.g. `"Unrecognized Foo enum value: 4"`.

### Component: Field-level enum integration

Enum fields declared with `proto.Field(proto.ENUM, enum=Color)`, `proto.Field(Color, number=...)`, `proto.RepeatedField(..., enum=Color)`, or `proto.MapField(..., proto.ENUM, enum=Color)` use the marshal rule above.

**Accepted write forms:**
- message constructors, keyword arguments, and mapping inputs accept enum members, raw integers, and enum-name strings;
- direct assignment accepts the same forms;
- repeated enum append/insert and map enum assignment also apply the same conversion;
- nested message dictionaries containing enum-name strings are converted when constructing repeated or nested message fields.

**Read and storage behavior:**
- Reading a recognized value returns the declared proto-plus enum member, and the underlying protobuf value is the corresponding integer.
- Reading an unknown enum integer returns the raw integer unchanged and emits the warning described by `proto.marshal.rules.enums.EnumRule.to_python`.
- An unset enum field reads as the zero-valued member of the declared enum type, compares equal to `0`, is falsy, and is not present in the message (`"field_name" not in message`).
- A default/unset enum field does not serialize onto the wire; for an otherwise empty message, serialization is `b""`.
- Deleting an enum field with `del message.field_name` restores the unset/default state: reads return the zero-valued enum member, presence is cleared, and the protobuf integer value is `0`.

**Raw protobuf enum compatibility:**
Message field declarations also accept non-proto-plus protobuf enum wrappers or enum types that expose `DESCRIPTOR`, such as generated `EnumTypeWrapper` objects. They work both as `enum=SomePbEnum` and through shorthand `proto.Field(SomePbEnum, number=...)`. String assignment uses the protobuf enum’s names and stores the corresponding integer; reads for these raw protobuf enum fields return integers rather than proto-plus enum members. Binary serialize/deserialize round trips preserve equality for these fields.

These contracts tie `proto.enums.Enum`, `proto.enums.ProtoEnumMeta`, and `proto.marshal.rules.enums.EnumRule` together: descriptor generation provides enum metadata, marshal registration supplies `proto.marshal.rules.enums.EnumRule.to_proto` and `proto.marshal.rules.enums.EnumRule.to_python`, and message field access applies those conversions uniformly across scalar, repeated, map, nested, and cross-module enum uses.

## Message instance access and mutation

`proto.message.Message` is the runtime base for proto-plus message instances: after a schema is declared, concrete subclasses can be constructed from Python data or protobuf objects and then read, updated, cleared, compared, and pickled through Python object protocols.

### Component: Public message class and construction

#### Class: `proto.message.Message`

**Import Path**: primary public form `import proto; proto.Message`; also supported as `import proto; proto.message.Message` and `from proto.message import Message`.

**Signature:**
```python
class Message(metaclass=MessageMeta):
    def __init__(self, mapping=None, *, ignore_unknown_fields: bool = False, **kwargs): ...
```

**Role:**
Abstract base class for concrete proto-plus messages. User schemas normally subclass `proto.Message`, which is the top-level re-export of `proto.message.Message`.

**Constructor inputs and behavior:**
- `mapping is None` and no `kwargs`: creates an empty underlying protobuf instance.
- `mapping` is another instance of the same concrete message class: creates a distinct wrapper with copied protobuf contents; keyword arguments, when supplied, are applied over the copied contents.
- `mapping` is an instance of the concrete class’s generated protobuf type: deep-copies that protobuf object; keyword arguments are merged into the copy and override existing protobuf values. The original protobuf object is not mutated or aliased.
- `mapping` is a `collections.abc.Mapping`: makes a shallow copy, then applies `kwargs`; keyword arguments win for duplicate keys.
- `mapping` is invalid: raises `TypeError` with exact format `Invalid constructor input for {ClassName}: {mapping!r}`.

For mapping/keyword construction, each key must resolve to a declared field unless `ignore_unknown_fields=True`. Unknown keys raise `ValueError("Unknown field for {ClassName}: {key}")`. Input field names support the trailing-underscore collision rule used by declarations: if `spam_` is the declared field and no `spam` field exists, constructor input, reads, and writes using `spam` resolve to the actual stored field `spam_`. Values are converted through the message’s marshal; if conversion returns `None`, that field is left unset rather than being passed to the protobuf constructor.

### Component: Subclass-level protobuf interop APIs

The following APIs are provided by the message metaclass and are available on every concrete `Message` subclass.

#### `pb`

**Signature:**
```python
def pb(cls, obj=None, *, coerce: bool = False): ...
```

**Returns and raises:**
- `Cls.pb()` returns the generated protobuf message class for `Cls`.
- `Cls.pb(instance)` returns the wrapped protobuf instance when `instance` is an instance of `Cls`.
- If `obj` is not an instance of `Cls` and `coerce=False`, raises `TypeError` with exact format `%r is not an instance of %s` using `obj` and `cls.__name__`.
- If `coerce=True`, constructs `Cls(obj)` first and returns that new instance’s protobuf object.

#### `wrap`

**Signature:**
```python
def wrap(cls, pb): ...
```

Returns a `Cls` instance that shallowly wraps the provided protobuf object without copying it. Subsequent mutations through the returned proto-plus wrapper and through the original protobuf object are shared. This is intentionally different from `Cls(pb)`, which copies protobuf input.

#### `copy_from`

**Signature:**
```python
def copy_from(cls, instance, other): ...
```

Copies `other` into an existing message instance using protobuf `CopyFrom` semantics. `other` may be another `Cls` instance, an instance of `Cls.pb()`, or a mapping accepted by the generated protobuf constructor. Invalid input raises `TypeError("invalid argument type to copy to {ClassName}: {OtherTypeName}")`. The target `instance` is updated in place, including when it is a nested message field view.

### Component: Instance field access, mutation, and presence

#### Attribute access and clearing

**Signatures:**
```python
def __getattr__(self, key: str): ...
def __setattr__(self, key: str, value): ...
def __delattr__(self, key: str): ...
def __contains__(self, key: str) -> bool: ...
def __bool__(self) -> bool: ...
```

**Read behavior (`__getattr__`):**
- Only declared fields, including normalized trailing-underscore aliases, are resolved.
- Unknown fields raise `AttributeError("Unknown field for {ClassName}: {key}")`.
- Returned values are converted with the message marshal, with field absence supplied to marshal conversion. Ordinary absent message fields read as empty wrapped message objects, while marshal rules for nullable/well-known types such as protobuf wrapper messages, timestamps, structs, and list values may return `None` when the field is absent.

**Write behavior (`__setattr__`):**
- Attribute names beginning with `_` are assigned as normal Python attributes.
- Declared fields are converted through marshal, the existing protobuf field is cleared, and then the converted value is merged back when it is not `None`.
- Assigning a value that marshals to `None` clears/leaves the field unset. For example, assigning `None` to nullable wrapper-style fields clears their presence.
- Unknown field writes raise `AttributeError("Unknown field for {ClassName}: {key}")`.
- Assigning an empty nested message is still an observable assignment: the field becomes present even though the nested message may be falsy.

**Delete behavior (`__delattr__`):**
`del message.field` delegates directly to protobuf `ClearField(key)`. Invalid names therefore propagate protobuf clearing errors rather than using the custom unknown-field `AttributeError` path from reads and writes.

**Presence (`__contains__`):**
`"field_name" in message` reports whether a field has non-empty wire presence. Composite fields use protobuf `HasField`; primitive, repeated, and other fields for which `HasField` is not valid fall back to the truthiness of the raw protobuf value. A primitive scalar set to `0` is considered absent, an empty repeated field is absent, a non-empty repeated field is present, and an explicitly set empty submessage is present. The method accesses the raw protobuf attribute by the provided key before presence checking; invalid names are not normalized through the custom field lookup and may surface protobuf attribute errors.

**Truthiness (`__bool__`):**
A message is truthy if any declared field is present and its Python-facing value is truthy. Empty messages are falsy; an explicitly present but empty nested message does not by itself make the outer message truthy.

### Component: Equality, representation, pickling, and introspection

**Signatures:**
```python
def __eq__(self, other): ...
def __ne__(self, other): ...
def __repr__(self) -> str: ...
def __getstate__(self) -> bytes: ...
def __setstate__(self, value: bytes): ...
def __dir__(self): ...
```

**Equality:**
A message compares by underlying protobuf equality with another instance of the same proto-plus class, or with that same class’s generated protobuf type. Other types return `NotImplemented` from `__eq__`; `__ne__` is the logical negation of the equality expression. Protobuf equality semantics apply, so unset primitive fields and fields explicitly set to protobuf default values compare equal.

**Representation and pickling:**
`repr(message)` is `repr(message._pb)`. Pickling state is the serialized protobuf bytes from `SerializeToString()`, and unpickling reconstructs the underlying protobuf using the concrete class’s generated protobuf `FromString`.

**Introspection:**
- `set(dir(instance))` contains exactly the declared field names, nested message names, nested enum names, `set(dir(object))`, and the extra names `__bool__`, `__contains__`, `__dict__`, `__getattr__`, `__getstate__`, `__module__`, `__setstate__`, and `__weakref__`.
- `set(dir(MessageSubclass))` contains `set(dir(type))`, nested message and enum names, and the metaclass APIs `meta`, `pb`, `wrap`, `serialize`, `deserialize`, `to_json`, `from_json`, `to_dict`, and `copy_from`.
- `set(dir(proto.Message)) == set(dir(type))` for the abstract base class itself.

## Serialization and interchange

Proto Plus message subclasses provide class-level interchange APIs for moving between proto-plus objects, raw protobuf messages, binary wire bytes, JSON strings, and protobuf-JSON-shaped dictionaries while preserving protobuf runtime semantics such as enum formatting, field-name aliases, default-field printing, and unknown wire fields.

### Component: Public message interchange surface

**Import Paths:** canonical use is `import proto` and subclassing `proto.Message`; equivalent public imports include `from proto import Message` and `from proto.message import Message`. The methods below are metaclass-provided class methods available on every concrete `proto.Message` subclass.

#### Raw protobuf boundary: `Message.pb` and `Message.wrap`

```python
Message.pb(obj=None, *, coerce: bool = False)
Message.wrap(pb)
```

- `Message.pb()` returns the generated protobuf message class (`cls.meta.pb`). During manifest-delayed descriptor generation this value may be falsey until the coordinated file descriptor is finalized.
- `Message.pb(message_instance)` returns that proto-plus instance’s underlying protobuf object.
- If `obj` is not an instance of the message class and `coerce=False`, raise `TypeError` with message formatted exactly as `"%r is not an instance of %s" % (obj, cls.__name__)`.
- If `coerce=True`, first construct `cls(obj)` using the normal constructor, then return the constructed instance’s protobuf object; constructor validation and unknown-field errors therefore propagate.
- `Message.wrap(pb)` returns a new proto-plus wrapper that shallowly stores the provided protobuf object without copying it. This is the no-copy inbound API for taking ownership of an existing protobuf message; the normal constructor copies protobuf inputs instead.

### Component: Binary protobuf payloads

```python
Message.serialize(instance) -> bytes
Message.deserialize(payload: bytes) -> Message
```

`serialize` returns the underlying protobuf object’s `SerializeToString()` bytes. It calls the `pb(..., coerce=True)` path, so `instance` may be an existing proto-plus instance, an underlying protobuf instance of the same message type, or a mapping accepted by `Message.__init__`.

`deserialize` parses wire bytes using the subclass’s generated protobuf type and returns a proto-plus instance of that subclass. The returned object wraps the parsed protobuf object directly rather than copying it.

Binary interchange must preserve protobuf wire compatibility. A payload written with one schema can be read by another schema that uses compatible field numbers and wire types, and unknown wire fields must survive a `deserialize` → `serialize` round trip even when the local proto-plus class has no declared attribute for those fields.

### Component: JSON conversion

```python
Message.to_json(
    instance,
    *,
    use_integers_for_enums=True,
    including_default_value_fields=None,
    preserving_proto_field_name=False,
    sort_keys=False,
    indent=2,
    float_precision=None,
    always_print_fields_with_no_presence=None,
) -> str

Message.from_json(payload, *, ignore_unknown_fields=False) -> Message
```

`to_json` serializes a message instance using protobuf JSON formatting. Unlike `serialize`, it does not coerce arbitrary mappings; wrong-type inputs fail through `Message.pb(instance)`.

Important output controls:
- `use_integers_for_enums=True` emits enum values as numbers by default; `False` emits enum names such as `"MESOPELAGIC"`.
- `preserving_proto_field_name=False` emits protobuf JSON names by default, usually lowerCamelCase such as `massKg`; `True` preserves proto field names such as `mass_kg`.
- A field declared with `json_name=` uses that custom JSON name on output when proto field names are not being preserved.
- `sort_keys`, `indent`, and `float_precision` are forwarded to protobuf JSON formatting. With `indent=None`, output is compact single-line protobuf JSON while retaining the formatter’s spaces, for example `{"massKg": 100, "name": "no_new_lines_squid"}`.

Default-field printing is controlled by `always_print_fields_with_no_presence`; `including_default_value_fields` is the deprecated spelling. These flags affect fields without presence, including implicit-presence scalars, repeated fields, and map fields. They do not force presence-supporting fields such as singular messages, oneofs, or proto3 optionals to be printed. If neither flag is set, Proto Plus defaults to printing fields without presence. If both flags are explicitly set and differ, raise:

```python
ValueError("Arguments `always_print_fields_with_no_presence` and `including_default_value_fields` must match")
```

On protobuf runtimes where `including_default_value_fields` has been removed, providing that deprecated argument emits a `DeprecationWarning` containing: `The argument `including_default_value_fields` has been removed from Protobuf 5.x. Please use `always_print_fields_with_no_presence` instead.`

`from_json` creates a new message instance and parses the JSON payload into it. With `ignore_unknown_fields=False`, unknown JSON keys raise protobuf’s parser error (`google.protobuf.json_format.ParseError`); with `True`, unknown keys are ignored. Parsing accepts protobuf JSON names, proto field names/snake_case names, and declared `json_name` aliases where the protobuf JSON parser accepts them.

### Component: Python dictionary interchange

```python
Message.to_dict(
    instance,
    *,
    use_integers_for_enums=True,
    preserving_proto_field_name=True,
    including_default_value_fields=None,
    float_precision=None,
    always_print_fields_with_no_presence=None,
) -> dict

Message(mapping=None, *, ignore_unknown_fields=False, **kwargs)
```

`to_dict` returns protobuf JSON dictionary data through protobuf’s `MessageToDict`: nested messages and maps become `dict`, repeated fields become `list`, enums default to integers, and `use_integers_for_enums=False` emits enum names. Its field-name default differs from JSON: `preserving_proto_field_name=True`, so dict keys normally match proto-plus field names and are suitable for constructor-based ingest. Setting `preserving_proto_field_name=False` uses JSON-name conventions instead.

The same default-field printing rules, mismatch `ValueError`, and protobuf-5 `DeprecationWarning` contract used by `to_json` also apply to `to_dict`. For example, with default printing enabled, empty repeated fields without presence are included; disabling the flag omits unset fields without presence.

Dictionary values follow protobuf JSON conventions rather than always being raw Python field values. In particular, bytes fields are emitted as base64 text, such as `{'bar': 'c3BhbQ=='}` for `b"spam"`, and the message constructor must accept that encoded string form to reconstruct the original bytes. Similarly, 64-bit integer dict/JSON representations may be string-compatible and must round-trip through constructor marshaling.

There is no `from_dict` class method. Dict ingest is the normal constructor:
- `mapping` may be `None`, another instance of the same proto-plus class, the generated protobuf instance for the class, or a mapping.
- For mappings, `kwargs` are merged afterward and take precedence over duplicate keys.
- Constructor keys are resolved against declared proto-plus/proto field names, with the library’s trailing-underscore collision normalization; JSON-only names are not a general replacement unless they are also declared field names.
- Unknown mapping keys raise `ValueError("Unknown field for {MessageName}: {key}")` unless `ignore_unknown_fields=True`.
- Protobuf inputs passed to the constructor are deep-copied; use `wrap(pb)` when a no-copy wrapper is required.

Field values encountered during dict construction, JSON parsing, and dict/JSON output are also affected by the marshal rules for enums, well-known types, repeated fields, maps, bytes, and 64-bit numeric types.

## Marshal registry and custom rules

Proto Plus centralizes conversion between protobuf storage values and Python-facing values in marshal registries. A marshal owns conversion rules keyed by protobuf classes or primitive `ProtoType` values, supports custom rule registration, and shares message-specific rules through named marshal instances used by module/package configuration.

### Component: Public entry points and rule protocol

#### Class: `proto.marshal.marshal.Rule`

**Import Path:** `from proto.marshal.marshal import Rule`

**Signature:**
```python
class Rule(abc.ABC): ...
```

`proto.marshal.marshal.Rule` is the structural protocol used for conversion rules. Explicit inheritance is not required: `issubclass(SomeClass, Rule)` and `isinstance(obj, Rule)` must succeed for classes/instances that provide both `to_python` and `to_proto` methods. This is the compatibility check used by `proto.marshal.marshal.BaseMarshal.register`.

### Component: Core marshal registry

#### Class: `proto.marshal.marshal.BaseMarshal`

**Import Path:** Primary: `from proto.marshal.marshal import BaseMarshal`; also accessible after `import proto` as `proto.marshal.marshal.BaseMarshal`.

**Signature:**
```python
class BaseMarshal:
    def __init__(self): ...
    def reset(self): ...
    def register(self, proto_type: type, rule: Rule = None): ...
    def get_rule(self, proto_type): ...
    def to_python(self, proto_type, value, *, absent: bool = None): ...
    def to_proto(self, proto_type, value, *, strict: bool = False): ...
```

`BaseMarshal` is the reusable registry and dispatch layer. Construction creates an empty rule registry, creates a `proto.marshal.marshal.NoopRule` fallback, then calls `reset()`.

**`reset()` behavior:** clears current registrations and reinstalls built-in rules for timestamps, durations, field masks, nullable wrapper messages, `google.protobuf.Struct`/`ListValue`/`Value`, `ProtoType.BYTES`, and 64-bit stringy-number primitive conversions. Calling `reset()` after custom registrations removes those custom rules.

##### `proto.marshal.marshal.BaseMarshal.register`

```python
def register(self, proto_type: type, rule: Rule = None): ...
```

Registers a conversion rule for `proto_type`.

- Direct form: `marshal.register(SomePbType, SomeRuleInstance)` stores the provided rule instance.
- Decorator form: `@marshal.register(SomePbType)` decorates a rule class, instantiates that class with no arguments, stores the instance, and returns the original class.
- A valid rule must provide both `to_proto` and `to_python`.

**Raises:**
- For an invalid provided instance: `TypeError("Marshal rule instances must implement `to_proto` and `to_python` methods.")`
- For an invalid decorated class: `TypeError("Marshal rule subclasses must implement `to_proto` and `to_python` methods.")`

##### `proto.marshal.marshal.BaseMarshal.get_rule`

```python
def get_rule(self, proto_type): ...
```

Returns the registered rule for `proto_type`, or the `NoopRule` fallback if none is registered. On named `Marshal` registries, a missing local rule is also looked up in other named marshal instances so message types registered under one package/marshal namespace can still be converted when referenced by messages in another namespace.

##### `proto.marshal.marshal.BaseMarshal.to_python`

```python
def to_python(self, proto_type, value, *, absent: bool = None): ...
```

Converts protobuf-side values to Python-facing values.

- Protobuf repeated composite containers are returned as `RepeatedComposite` views.
- Protobuf repeated scalar containers are returned as `RepeatedComposite` when `proto_type` is itself a Python class/type, otherwise as `Repeated` views.
- Protobuf message-map containers are returned as `MapComposite` views.
- Other values dispatch through `get_rule(proto_type).to_python(value, absent=absent)`.
- Unsupported types pass through unchanged through `proto.marshal.marshal.NoopRule.to_python`.

##### `proto.marshal.marshal.BaseMarshal.to_proto`

```python
def to_proto(self, proto_type, value, *, strict: bool = False): ...
```

Converts Python-facing values to protobuf-side values.

- For targets other than `Struct`, `ListValue`, and `Value`, marshal collection views such as `Repeated` and `MapComposite` are converted by returning their underlying protobuf container.
- Lists and tuples are converted element-by-element using the same `proto_type`, preserving the input sequence type.
- For dictionaries targeting protobuf map-entry message classes, each value is recursively converted using the protobuf class of the map entry’s `value` field; the result is a plain dict keyed like the input.
- Otherwise conversion dispatches through `get_rule(proto_type).to_proto(value)`.
- Unsupported types pass through unchanged through `proto.marshal.marshal.NoopRule.to_proto`.

When `strict=True`, the type check happens after conversion. If the converted value is not an instance of `proto_type`, `to_proto` raises:
```text
Parameter must be instance of the same class; expected {expected}, got {got}
```
where `{expected}` is `proto_type.__name__` and `{got}` is the converted value’s class name.

#### Class: `proto.marshal.marshal.Marshal`

**Import Path:** Primary public form: `proto.Marshal` after `import proto`. Module forms `from proto.marshal.marshal import Marshal`, `from proto.marshal import Marshal`, and `proto.marshal.marshal.Marshal` are also supported.

**Signature:**
```python
class Marshal(BaseMarshal):
    def __new__(cls, *, name: str): ...
    def __init__(self, *, name: str): ...
```

`Marshal` is the named registry used by message and enum declarations. The `name` argument is keyword-only. Repeated construction with the same `name` returns the same object identity; construction with a different name returns a different registry. Reconstructing an existing named marshal must preserve its current registrations and must not reset built-in or custom rules again.

Module configuration connects to this registry: messages declared under `proto.module(package=...)` register their generated protobuf message class into `proto.Marshal(name=package)` unless an explicit `marshal=...` name is configured.

### Component: Fallback rule

#### Class: `proto.marshal.marshal.NoopRule`

`proto.marshal.marshal.NoopRule` is the supporting fallback rule used when no explicit rule is registered. It is available from the marshal module, but is not re-exported as `proto.NoopRule`.

**Methods:**
```python
def to_python(self, pb_value, *, absent: bool = None): ...
def to_proto(self, value): ...
```

- `proto.marshal.marshal.NoopRule.to_python` returns `pb_value` unchanged.
- `proto.marshal.marshal.NoopRule.to_proto` returns `value` unchanged.

### Component: Message-specific conversion rule

#### Class: `proto.marshal.rules.message.MessageRule`

**Import Path:** `from proto.marshal.rules.message import MessageRule`

**Signature:**
```python
class MessageRule:
    def __init__(self, descriptor: type, wrapper: type): ...
    def to_python(self, value, *, absent: bool = None): ...
    def to_proto(self, value): ...
```

`proto.marshal.rules.message.MessageRule` bridges one generated protobuf message class (`descriptor`) with its proto-plus wrapper class (`wrapper`). Descriptor generation registers these rules with the active named marshal so message fields can accept and return proto-plus objects while protobuf storage remains native protobuf messages.

##### `proto.marshal.rules.message.MessageRule.to_python`

```python
def to_python(self, value, *, absent: bool = None): ...
```

- If `value` is an instance of the generated protobuf `descriptor`, returns `wrapper.wrap(value)`.
- If `value` is already a proto-plus wrapper instance or any other non-descriptor value, returns it unchanged.
- The `absent` keyword is accepted for marshal API compatibility and does not change message wrapping behavior.

##### `proto.marshal.rules.message.MessageRule.to_proto`

```python
def to_proto(self, value): ...
```

- If `value` is an instance of the proto-plus `wrapper`, returns its underlying protobuf object via `wrapper.pb(value)`.
- If `value` is already an instance of the generated protobuf `descriptor`, returns it unchanged.
- For dict input targeting a normal message descriptor, returns a protobuf message equivalent to constructing the wrapper from that dict, including proto-plus constructor coercions.
- For dict input targeting a protobuf map-entry descriptor, the message-rule dict special case is skipped so map-entry conversion can be handled by the marshal map-entry path.
- Other values are returned unchanged.

## Well-known type conversions

Proto Plus installs default marshal rules for protobuf well-known types and related protobuf-JSON compatibility cases, so `proto.Message` fields can use Python-native values at assignment/read time while preserving protobuf storage, wire, and dict/JSON behavior.

### Component: Date/time and field-mask marshal rules

These public rule classes are zero-argument classes with `to_python` and `to_proto` methods and are installed in every default marshal registry for the corresponding protobuf message types.

#### Class: `proto.marshal.rules.dates.TimestampRule`

**Import Path:** `from proto.marshal.rules.dates import TimestampRule`

```python
class TimestampRule:
    def to_python(self, value, *, absent: bool = None) -> proto.datetime_helpers.DatetimeWithNanoseconds: ...
    def to_proto(self, value) -> google.protobuf.timestamp_pb2.Timestamp: ...
```

`proto.marshal.rules.dates.TimestampRule.to_python` converts a `google.protobuf.timestamp_pb2.Timestamp` into `proto.datetime_helpers.DatetimeWithNanoseconds.from_timestamp_pb(value)`. If `absent` is truthy, it returns `None` instead. Non-`Timestamp` inputs are returned unchanged.

`to_proto` accepts `DatetimeWithNanoseconds` via `timestamp_pb()`, plain `datetime.datetime` by using `int(value.timestamp())` for seconds and `value.microsecond * 1000` for nanos, and RFC3339 timestamp strings through protobuf JSON parsing. An existing `timestamp_pb2.Timestamp` is accepted unchanged by pass-through. Message-field reads of unset or deleted timestamp fields return `None` because message access supplies the rule with `absent=True`.

#### Class: `proto.marshal.rules.dates.DurationRule`

**Import Path:** `from proto.marshal.rules.dates import DurationRule`

```python
class DurationRule:
    def to_python(self, value, *, absent: bool = None) -> datetime.timedelta: ...
    def to_proto(self, value) -> google.protobuf.duration_pb2.Duration: ...
```

`proto.marshal.rules.dates.DurationRule.to_python` converts `google.protobuf.duration_pb2.Duration` to `datetime.timedelta`, using whole days/seconds from `value.seconds` and truncating nanos to microseconds with `value.nanos // 1000`. Other inputs are returned unchanged. The `absent` flag is not special for this rule; an unset or deleted duration field reads as a zero `timedelta`.

`to_proto` accepts `datetime.timedelta`, storing `days * 86400 + seconds` in `seconds` and `microseconds * 1000` in `nanos`, accepts protobuf JSON duration strings such as `"120s"`, and passes existing `duration_pb2.Duration` instances or other values through unchanged.

#### Class: `proto.marshal.rules.field_mask.FieldMaskRule`

**Import Path:** `from proto.marshal.rules.field_mask import FieldMaskRule`

```python
class FieldMaskRule:
    def to_python(self, value, *, absent: bool = None): ...
    def to_proto(self, value): ...
```

`proto.marshal.rules.field_mask.FieldMaskRule.to_python` is pass-through for all values. A field-mask field is exposed as the underlying `google.protobuf.field_mask_pb2.FieldMask` object; unset or deleted fields read as an empty `FieldMask` whose `paths` sequence is empty, not as `None`.

`to_proto` accepts a protobuf JSON field-mask string such as `"f.b.d,f.c"` and returns a populated `FieldMask`. Existing `field_mask_pb2.FieldMask` instances and non-string values are returned unchanged.

### Component: Nullable wrapper messages and stringy 64-bit numbers

#### Class: `proto.marshal.rules.wrappers.WrapperRule`

**Import Path:** `from proto.marshal.rules.wrappers import WrapperRule`

```python
class WrapperRule:
    def to_python(self, value, *, absent: bool = None): ...
    def to_proto(self, value): ...
```

`proto.marshal.rules.wrappers.WrapperRule.to_python` is the base behavior for protobuf wrapper messages. For a value that is an instance of the concrete rule’s `_proto_type`, it returns `None` when `absent` is truthy and otherwise returns the wrapper’s `.value`. Inputs that are not the target wrapper protobuf type are returned unchanged.

`to_proto` wraps Python primitives by returning `_proto_type(value=value)` when `value` is an instance of the concrete rule’s `_python_type`; otherwise it returns `value` unchanged. This means existing wrapper protobuf objects pass through unchanged, and `None` passes through so message assignment clears field presence before merging. Wrapper fields therefore read as nullable primitives: unset/deleted wrapper fields return `None`, while present wrappers return their contained value.

Default wrapper pairings are: `BoolValue` ↔ `bool`, `BytesValue` ↔ `bytes`, `DoubleValue`/`FloatValue` ↔ `float`, `Int32Value`/`Int64Value`/`UInt32Value`/`UInt64Value` ↔ `int`, and `StringValue` ↔ `str`.

#### Class: `proto.marshal.rules.stringy_numbers.StringyNumberRule`

**Import Path:** `from proto.marshal.rules.stringy_numbers import StringyNumberRule`

```python
class StringyNumberRule:
    def to_python(self, value, *, absent: bool = None): ...
    def to_proto(self, value): ...
```

`to_python` is pure pass-through. `proto.marshal.rules.stringy_numbers.StringyNumberRule.to_proto` returns `None` for `None`; otherwise it returns `self._python_type(value)`. Built-in stringy-number rules use `int`, so integer-like strings are accepted and invalid inputs raise the normal `int(...)` `ValueError` or `TypeError`.

Default marshal registration covers exactly the 64-bit primitive proto types `INT64`, `UINT64`, `SINT64`, `FIXED64`, and `SFIXED64`. This preserves protobuf JSON/dict round-trips where 64-bit values may be represented as strings.

### Component: Struct, ListValue, Value, and bytes behavior

The Struct-family rules are also built in, but are normally reached through message fields rather than imported directly.

- `ValueRule` converts `google.protobuf.struct_pb2.Value` to JSON-like Python values. Absent values and `null_value` read as `None`; booleans read as `bool`; numeric values read as `float` even when assigned from `int`; strings read as `str`; struct and list variants recurse through the marshal. On write it accepts existing `Value` objects, `None`, `bool`, `int`/`float`, `str`, sequences, and mappings. Unsupported Python inputs raise `ValueError("Unable to coerce value: %r" % value)`.
- `ListValueRule` reads an absent `ListValue` field as `None`; present values are exposed as a mutable repeated-composite view over the protobuf `values` container. It writes existing `ListValue` objects unchanged, accepts an existing repeated-composite view by copying its protobuf values, and accepts iterable Python values by converting each element as a `Value`. Non-iterable invalid inputs surface the normal Python/protobuf `TypeError`.
- `StructRule` reads an absent `Struct` field as `None`; present values are exposed as a mutable map-composite view over the protobuf `fields` container. It writes existing `Struct` objects unchanged, accepts a map-composite view by copying its protobuf fields, and accepts mappings by converting each value as a `Value`.
- `BytesRule` for `proto.BYTES` leaves reads unchanged. Unset or deleted bytes fields read as the protobuf scalar default `b""`. On write, only `str` is special: the string is UTF-8 encoded, padded with `=` bytes to a length divisible by 4, then decoded with `base64.urlsafe_b64decode`; all non-string values pass through unchanged. This allows a bytes field emitted by `Message.to_dict(...)` as a base64 string to be passed back into the message constructor and recover the original bytes.

Absence behavior depends on `Message.__getattr__` passing field-presence information into marshal rules. Timestamp, wrapper, `Value`, `ListValue`, and `Struct` rules use that `absent` flag to produce `None`; duration, field mask, stringy-number, and bytes conversions do not convert absence to `None`. Collection results for `Struct` and `ListValue` are live marshal views, matching the repeated/map field view contracts documented for collection fields.

## Repeated and map field views

Proto Plus exposes repeated fields and composite map fields as live mutable collection views returned from message field access. These views operate on the underlying protobuf containers while applying marshal conversion where the protobuf element or map value is a message, enum, or well-known type; scalar map fields remain protobuf-native map containers rather than `MapComposite` wrappers.

### Component: Repeated field sequence wrappers

**Import Path**: `from proto.marshal.collections.repeated import Repeated, RepeatedComposite` (primary); also exported from `proto.marshal.collections`.

#### Class: `proto.marshal.collections.repeated.Repeated`

Wraps a protobuf repeated scalar container and implements `collections.abc.MutableSequence`.

**Signature:**
```python
class Repeated(collections.abc.MutableSequence):
    def __init__(self, sequence, *, marshal, proto_type=None): ...
```

**Behavior:**
- Supports the normal mutable-sequence surface against the underlying protobuf container: indexing, slice access where the protobuf container supports it, item assignment, item deletion, `insert`, `append`, `extend`, `+=`, iteration, `len(...)`, and truthiness.
- `__getitem__` returns the raw element from the wrapped protobuf container; this scalar wrapper does not run marshal conversion for each element.
- `__setitem__` and `insert` write directly to the protobuf container, so protobuf container type checks determine invalid scalar errors.
- `__eq__` compares element values. If the other object has a `pb` attribute, it compares `tuple(self.pb)` with `tuple(other.pb)`; otherwise any iterable is compared as `tuple(other)`. Non-iterables compare unequal.
- `__repr__` returns the representation of a plain Python list of the current elements, equivalent to `repr([*view])`.
- Copying produces the same wrapper class around a copied sequence of the current protobuf values and keeps the same marshal object.

**Highlighted APIs:**

`proto.marshal.collections.repeated.Repeated.pb`
```python
@property
def pb(self): ...
```
Returns the wrapped protobuf repeated container itself. Marshal conversion back to protobuf may use this property to pass repeated views through without copying.

`proto.marshal.collections.repeated.Repeated.sort`
```python
def sort(self, *, key=None, reverse: bool = False) -> None: ...
```
Sorts the wrapped protobuf container in place, forwarding the keyword-only `key` and `reverse` arguments to the container’s stable sort operation. Calling `sort()` with no arguments sorts ascending according to the container element ordering.

#### Class: `proto.marshal.collections.repeated.RepeatedComposite`

`proto.marshal.collections.repeated.RepeatedComposite` is the sequence view for repeated composite values, including message fields, well-known protobuf message types, and repeated enum fields when the marshal is given an explicit enum `proto_type`. It inherits the mutable-sequence behavior of `Repeated` but converts values through the active marshal on reads and writes.

**Signature:**
```python
class RepeatedComposite(Repeated):
    def __init__(self, sequence, *, marshal, proto_type=None): ...
    def insert(self, index: int, value): ...
```

**Behavior:**
- `__getitem__` returns `marshal.to_python(...)` results for both integer indexes and slices, so iteration and list comparisons expose proto-plus message wrappers or Python-native well-known values rather than raw protobuf submessages.
- `insert`, `append`, `extend`, `+=`, integer assignment, and slice assignment first convert each supplied value with the active marshal for the element protobuf type. Accepted input forms are therefore whatever that marshal rule accepts: message-valued repeated fields accept wrapper message instances and compatible dictionaries; well-known repeated fields accept their registered Python-native forms; enum repeated fields can expose enum members when a matching enum rule is registered.
- `proto.marshal.collections.repeated.RepeatedComposite.insert(index, value)` inserts the converted protobuf value before `index`.
- Integer assignment replaces the element at that index. An out-of-range integer index raises `IndexError("list assignment index out of range")`.
- Slice assignment accepts only iterable right-hand values; a non-iterable raises `TypeError("can only assign an iterable")`.
- Extended slice assignment requires the replacement iterable to have the same length as the slice and raises `ValueError("attempt to assign sequence of size {new_size} to extended slice of size {slice_size}")` when the lengths differ.
- Assignment with a key that is neither `int` nor `slice` raises `TypeError("list indices must be integers or slices, not {type_name}")`.
- Equality first honors raw protobuf-container equality from `Repeated`; if that is not equal, it compares the marshal-converted iteration result to any iterable, allowing comparison to lists of wrapper values.

### Component: Composite map field mapping wrapper

**Import Path**: `from proto.marshal.collections.maps import MapComposite` (primary); also exported from `proto.marshal.collections`.

#### Class: `proto.marshal.collections.maps.MapComposite`

`proto.marshal.collections.maps.MapComposite` wraps protobuf maps whose values are composite/message types and implements `collections.abc.MutableMapping`. It is not used for scalar-valued maps such as `map<string, string>`; those are exposed as the protobuf runtime’s native scalar map container.

**Signature:**
```python
class MapComposite(collections.abc.MutableMapping):
    def __init__(self, sequence, *, marshal): ...
```

**Behavior:**
- Supports mapping operations against the underlying protobuf map: `len(view)`, iteration over keys, membership checks, `view[key]`, `view[key] = value`, and `del view[key]`.
- `__contains__` checks existing keys without causing protobuf’s missing-key auto-creation side effect.
- `__getitem__` raises `KeyError(key)` when the key is absent; otherwise it returns the map value converted through the active marshal, so message-valued maps read as proto-plus message wrappers.
- `__setitem__` first asks the marshal to coerce the supplied value to the exact protobuf value-message class with strict checking. Wrapper messages and compatible dictionaries are accepted when the relevant marshal rule can convert them. If conversion does not produce the expected protobuf class, the strict check raises `TypeError("Parameter must be instance of the same class; expected {expected}, got {got}")`.
- Setting an existing key replaces the stored submessage contents; deleting removes the key from the underlying protobuf map.

**Highlighted API:**

`proto.marshal.collections.maps.MapComposite.pb`
```python
@property
def pb(self): ...
```
Returns the wrapped protobuf map container itself. This is the protobuf escape hatch for APIs that need the original map object.

### Component: When these views appear

Message attribute access obtains these views through marshal conversion. Repeated scalar fields normally return `proto.marshal.collections.repeated.Repeated`; repeated message/well-known fields return `proto.marshal.collections.repeated.RepeatedComposite`; repeated enum fields also use `RepeatedComposite` when an enum type is supplied to marshal conversion. Composite/message-valued map fields return `proto.marshal.collections.maps.MapComposite`, while scalar map fields are left as the protobuf runtime’s own mutable map container. Users usually receive these objects by reading fields from a `proto.Message` instance, though the collection classes remain importable for compatibility and direct use.

## Nanosecond datetime helpers

Proto Plus provides datetime helpers for protobuf `Timestamp` values that need RFC3339 string conversion while preserving nanosecond precision beyond Python's standard `datetime.datetime.microsecond` field. The central type is `proto.datetime_helpers.DatetimeWithNanoseconds`, which behaves like a `datetime.datetime` subclass and adds nanosecond-aware parsing, formatting, and protobuf timestamp conversion.

### Component: Public access and module helpers

#### Function: `proto.datetime_helpers._from_microseconds`

**Import Path**: `from proto import datetime_helpers`, then access `datetime_helpers._from_microseconds`

**Signature:**
```python
def _from_microseconds(value) -> datetime.datetime: ...
```

**Behavior:**
Converts a Unix-epoch offset expressed in microseconds into a timezone-aware UTC `datetime.datetime`. For example, `5 * 60 * 1e6` produces `1970-01-01 00:05:00+00:00`.

#### Function: `proto.datetime_helpers._to_rfc3339`

**Import Path**: `from proto import datetime_helpers`, then access `datetime_helpers._to_rfc3339`

**Signature:**
```python
def _to_rfc3339(value: datetime.datetime, ignore_zone: bool = True) -> str: ...
```

**Behavior:**
Returns an RFC3339 string with exactly six fractional digits and a trailing `Z`, in the form `YYYY-MM-DDTHH:MM:SS.ffffffZ`.

- With `ignore_zone=True` (the default), any attached timezone is ignored and the datetime's wall-clock fields are formatted directly.
- With `ignore_zone=False` and a timezone-aware value, the instant is converted to UTC before formatting. A value at `2016-04-05 13:30:00` with a `-01:00` offset formats as `2016-04-05T14:30:00.000000Z`; with `ignore_zone=True`, the same value formats as `2016-04-05T13:30:00.000000Z`.

### Component: `DatetimeWithNanoseconds`

#### Class: `proto.datetime_helpers.DatetimeWithNanoseconds`

**Import Paths:**
- Canonical direct import: `from proto.datetime_helpers import DatetimeWithNanoseconds`
- Module import: `from proto import datetime_helpers`, then access `datetime_helpers.DatetimeWithNanoseconds`
- Package access: `import proto`, then access `proto.datetime_helpers.DatetimeWithNanoseconds`

**Signature:**
```python
class DatetimeWithNanoseconds(datetime.datetime):
    def __new__(cls, *args, **kw): ...
```

`DatetimeWithNanoseconds` accepts the normal `datetime.datetime` construction arguments and additionally accepts `nanosecond=` as a keyword argument. When `nanosecond` is positive, the base `microsecond` value is the truncated value `nanosecond // 1000`, while the full nanosecond value remains observable through the `nanosecond` property.

**Construction rules and errors:**
- `nanosecond` defaults to `0`.
- Supplying only the normal datetime microsecond argument is valid; `DatetimeWithNanoseconds(2016, 12, 20, 21, 13, 47, 123456).nanosecond == 123456000`.
- Supplying `nanosecond=123456789` produces `microsecond == 123456` and `nanosecond == 123456789`.
- The standard microsecond argument and `nanosecond=` must not be used together. A keyword conflict raises `TypeError("Specify only one of 'microsecond' or 'nanosecond'")`; a positional microsecond combined with `nanosecond=` also raises `TypeError` and must not construct an instance.

#### Property: `proto.datetime_helpers.DatetimeWithNanoseconds.nanosecond`

**Signature:**
```python
@property
def nanosecond(self) -> int: ...
```

Returns the full nanosecond precision value. If no explicit nanosecond precision was supplied, this falls back to `self.microsecond * 1000`; otherwise it returns the explicit nanosecond value, including sub-microsecond precision that Python `datetime` would otherwise lose.

#### Method: `proto.datetime_helpers.DatetimeWithNanoseconds.replace`

**Signature:**
```python
def replace(self, *args, **kw) -> "DatetimeWithNanoseconds": ...
```

Behaves like `datetime.datetime.replace`, with additional support for `nanosecond=`.

- `microsecond=` and `nanosecond=` are mutually exclusive and together raise `TypeError("Specify only one of 'microsecond' or 'nanosecond'")`.
- If neither `microsecond` nor `nanosecond` is supplied, the returned instance preserves the previous nanosecond precision.
- If `nanosecond` is supplied, the returned instance uses `microsecond = nanosecond // 1000` and exposes the exact supplied nanosecond value.
- If `microsecond` is supplied, the returned instance exposes `nanosecond == microsecond * 1000`.

### Component: RFC3339 parsing and formatting

#### Method: `proto.datetime_helpers.DatetimeWithNanoseconds.rfc3339`

**Signature:**
```python
def rfc3339(self) -> str: ...
```

Returns an RFC3339 timestamp string ending in `Z`.

- For values carrying only normal microsecond precision, output uses exactly six fractional digits, matching `_to_rfc3339`; for example `2016-12-20T21:13:47.123456Z` and `2016-12-20T21:13:47.001234Z`.
- For values carrying explicit nanosecond precision, output uses 1 to 9 fractional digits: the nanosecond value is left-padded to nanosecond width and trailing zeroes are removed. Examples: `nanosecond=123456789` formats as `2016-12-20T21:13:47.123456789Z`, `nanosecond=100000000` as `2016-12-20T21:13:47.1Z`, and `nanosecond=1234500` as `2016-12-20T21:13:47.0012345Z`.

#### Classmethod: `proto.datetime_helpers.DatetimeWithNanoseconds.from_rfc3339`

**Signature:**
```python
@classmethod
def from_rfc3339(cls, stamp: str) -> "DatetimeWithNanoseconds": ...
```

Parses an RFC3339 timestamp into a UTC `DatetimeWithNanoseconds`.

**Accepted format:**
- `YYYY-MM-DDTHH:MM:SSZ`
- `YYYY-MM-DDTHH:MM:SS.<fraction>Z`, where `<fraction>` is 1 to 9 decimal digits

Only uppercase trailing `Z` forms are accepted by the grammar; timezone offsets such as `+00:00`, lowercase `z`, missing `Z`, and more than nine fractional digits are invalid. Fractional digits are scaled to nanoseconds: `.1Z` becomes `100000000`, `.12345678Z` becomes `123456780`, and `.123456789Z` remains `123456789`. Returned instances always have `tzinfo=datetime.timezone.utc`.

**Raises:**
- `ValueError` when the input does not match the accepted grammar. The message has the form `Timestamp: {stamp}, does not match pattern: {pattern}`, where `{pattern}` is the verbose regular-expression pattern for the accepted `YYYY-MM-DDTHH:MM:SS[.1-9 digits]Z` grammar.

### Component: Protobuf `Timestamp` conversion

#### Method: `proto.datetime_helpers.DatetimeWithNanoseconds.timestamp_pb`

**Signature:**
```python
def timestamp_pb(self) -> google.protobuf.timestamp_pb2.Timestamp: ...
```

Returns a `google.protobuf.timestamp_pb2.Timestamp` representing the same instant.

- Naive `DatetimeWithNanoseconds` values are treated as UTC before conversion.
- Timezone-aware values use normal timezone-aware datetime arithmetic against the UTC Unix epoch, so non-UTC aware datetimes serialize to the corresponding UTC instant.
- `seconds` is the integer whole-second offset from the Unix epoch.
- `nanos` is the full explicit nanosecond value when present; otherwise it is `microsecond * 1000`.

#### Classmethod: `proto.datetime_helpers.DatetimeWithNanoseconds.from_timestamp_pb`

**Signature:**
```python
@classmethod
def from_timestamp_pb(cls, stamp: google.protobuf.timestamp_pb2.Timestamp) -> "DatetimeWithNanoseconds": ...
```

Builds a UTC `DatetimeWithNanoseconds` from a protobuf `Timestamp`.

- The returned wall-clock date, hour, minute, and second come from `stamp.seconds` interpreted as whole seconds since the UTC Unix epoch.
- All sub-second precision comes solely from `stamp.nanos`; the returned `microsecond` is `stamp.nanos // 1000`, and `nanosecond` is exactly `stamp.nanos` when nonzero.
- If `stamp.nanos == 0`, the result has `microsecond == 0` and `nanosecond == 0`, even if the original datetime used to compute `stamp.seconds` had microseconds that were truncated when the protobuf `seconds` field was produced.
- The returned instance always has `tzinfo=datetime.timezone.utc`.

### Component: Interaction with timestamp marshaling

`proto.datetime_helpers.DatetimeWithNanoseconds.from_timestamp_pb` and `proto.datetime_helpers.DatetimeWithNanoseconds.timestamp_pb` are the precision-preserving conversion points used by the timestamp marshal rule for `google.protobuf.timestamp_pb2.Timestamp` fields. The marshal layer defines field-level behavior such as absent timestamp fields reading as `None` and write-side acceptance of plain `datetime.datetime`, `DatetimeWithNanoseconds`, protobuf `Timestamp`, and RFC3339 strings. Plain `datetime.datetime` values preserve only microsecond precision; `DatetimeWithNanoseconds` is the Python representation that preserves protobuf nanoseconds across read/modify/write workflows.

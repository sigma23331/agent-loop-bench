Implement the Python repository from scratch in `/workspace/formencode` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

FormEncode is a Python library for validating, normalizing, and redisplaying form-oriented data. Its core API is framework-agnostic: applications pass in raw values, dictionaries, or nested structures, and FormEncode converts them into Python objects, applies validation rules, and returns either cleaned data or structured `Invalid` errors that preserve field-level and item-level detail.

The repository is centered on reusable validator classes and declarative schemas. Simple validators handle common scalar types and specialized inputs such as dates, email addresses, URLs, IP addresses, uploads, and country-specific formats. These validators can be composed into larger pipelines, applied across repeated values, or assembled into `Schema` objects for whole-form and cross-field validation. The package also includes localization support for validation messages and tools for decoding flat request parameters into nested dict/list structures before validation.

Beyond validation, FormEncode provides HTML-focused helpers for server-rendered forms:
- **Schema-based validation** through the Python API, using `Validator`, `FancyValidator`, `Schema`, composition helpers, and bundled validator collections.
- **Nested form data handling** with variable decoding and re-encoding for dotted and indexed field names.
- **Form redisplay and error presentation** by rewriting HTML to inject submitted values, field attributes, and inline error markup.
- **Form schema extraction and HTML utilities** for deriving schemas from annotated form markup, generating HTML elements, and renaming or prefixing form fields.

In practice, users primarily interact with FormEncode as an importable Python package rather than a standalone CLI or service.

## Validator framework and error handling

This ability defines FormEncode’s core validator protocol: values flow through `to_python` / `from_python`, empty input is handled consistently, messages are localized through validator message tables, and validation failures are represented by structured `Invalid` exceptions that can carry nested list or dict errors.

### Component: Public imports and validation exceptions

#### Class: `src.formencode.api.Invalid`

**Import Path**: canonical public form `from formencode import Invalid`; also available as `from formencode.api import Invalid` and, in the source-tree namespace, `from src.formencode.api import Invalid`.

```python
class Invalid(Exception):
    def __init__(self, msg: str, value, state, error_list=None, error_dict=None): ...
    def unpack_errors(self, encode_variables: bool = False, dict_char: str = '.', list_char: str = '-'): ...
```

`Invalid` stores validation failure data as public attributes: `msg`, `value`, `state`, `error_list`, and `error_dict`. The historical public documentation also names `substituteArgs`; in this implementation the constructor does not accept or create that attribute, and `Invalid` itself performs no interpolation. `str(exc)` returns the stored `msg` exactly.

At most one of `error_list` or `error_dict` may be truthy; construction asserts if both are present. `src.formencode.api.Invalid.__init__` also initializes the base `Exception` with `(msg, value, state, error_list, error_dict)`.

`src.formencode.api.Invalid.unpack_errors` returns a plain error payload:
- with `error_list`, returns a list of the same shape, recursively unpacking nested `Invalid` values and preserving falsey entries such as `None`;
- with `error_dict`, returns a dict whose values are either strings or recursively unpacked nested errors;
- with neither, returns `self.msg`.
- `encode_variables=True` is valid only for dictionary errors. It flattens the unpacked dict with variable encoding using `add_repetitions=False`, `dict_char`, and `list_char`, then removes falsey encoded values. Using variable encoding for list or scalar errors raises an `AssertionError` with message `You can only encode dictionary errors`.

### Component: Base validator class and message lookup

#### Class: `src.formencode.api.Validator`

**Import Path**: canonical public form `from formencode import Validator`; also available as `from formencode.api import Validator` and `from src.formencode.api import Validator`.

```python
class Validator(Declarative):
    def __init__(self, *args, **kw): ...
    def to_python(self, value, state=None): ...
    def from_python(self, value, state=None): ...
    def message(self, msgName, state, **kw) -> str: ...
    def all_messages(self) -> dict: ...
    def subvalidators(self) -> list: ...
```

Core defaults include `_messages = {}`, `if_missing = NoDefault`, `repeating = False`, `compound = False`, `accept_iterator = False`, `gettextargs = {}`, and `use_builtins_gettext = True`. `to_python()` and `from_python()` are identity conversions. `subvalidators()` returns `[]`. `all_messages()` returns this validator’s message table plus messages from subvalidators, combining duplicate keys with a list when different message strings are encountered.

`src.formencode.api.Validator.__init__` accepts normal declarative constructor arguments. A `messages=` keyword is special: it is popped, merged into a copy of `self._messages`, and applies only to that instance. At class creation, a subclass attribute `messages = {...}` is merged into a copy of `_messages` and then removed as a class attribute. `Validator` participates in the declarative singleton-method convention for `to_python`, `from_python`, `message`, `all_messages`, and `subvalidators`, so these methods may be invoked on validator classes where the declarative layer supports singleton dispatch.

`src.formencode.api.Validator.message(msgName, state, **kw)`:
- selects a translation function in this order: `state._` if present; otherwise `builtins._` when `self.use_builtins_gettext` is true; otherwise the module-level `_stdtrans` installed by `set_stdtranslation()`;
- if the selected translator is not callable, falls back to `_stdtrans`;
- calls the translator as `trans(self._messages[msgName], **self.gettextargs)`;
- interpolates the translated template with `msg % kw` and returns the result.

If interpolation lacks a key, `message()` raises `KeyError` whose message begins `Key not found (` and includes the missing key, message name, original template, interpolation dict, and available message keys.

#### Functions: `src.formencode.api.deprecated` and `src.formencode.api.is_validator`

**Import Path**: `from src.formencode.api import deprecated` (also usable from `formencode.api` in normal package imports).

```python
def deprecated(old=None, new=None): ...
```

Returns a decorator. Each call to the decorated function emits `DeprecationWarning` with text `"<old> is deprecated"`; when `new` is supplied the text is `"<old> is deprecated; use <new> instead"`. The wrapped function’s return value is preserved.

**Import Path**: `from formencode.api import is_validator` (also `from src.formencode.api import is_validator`).

```python
def is_validator(obj) -> bool: ...
```

Returns `True` for a `Validator` instance or for a class object that subclasses `Validator`; otherwise returns `False`.

### Component: `FancyValidator` lifecycle and subclassing hooks

#### Class: `src.formencode.api.FancyValidator`

**Import Path**: `from src.formencode.api import FancyValidator`; normal public imports also support `from formencode.api import FancyValidator` and top-level `from formencode import FancyValidator`.

```python
class FancyValidator(Validator):
    def to_python(self, value, state=None): ...
    def from_python(self, value, state=None): ...
    def is_empty(self, value) -> bool: ...
    def empty_value(self, value): ...
    def assert_string(self, value, state): ...
```

Defaults: `if_invalid = NoDefault`, `if_invalid_python = NoDefault`, `if_empty = NoDefault`, `not_empty = False`, `accept_python = True`, and `strip = False`. Default messages are `empty: "Please enter a value"`, `badType: "The input must be a string (not a %(type)s: %(value)r)"`, and `noneType: "The input must be a string (not None)"`.

Subclass hooks are `_convert_to_python`, `_convert_from_python`, `_validate_other`, and `_validate_python`. By default the conversion hooks are `None`, and validation hooks are no-ops. `is_empty()` delegates to the core empty check, where `None`, `''`, `b''`, and empty `list` / `tuple` / `dict` are empty; numeric `0` and `False` are not. `empty_value()` returns `None`. `assert_string()` raises `Invalid` with the `badType` message for non-`str` values.

`src.formencode.api.FancyValidator.to_python(value, state=None)` behavior:
1. If `strip` is true and `value` is `str`, strip surrounding whitespace. Otherwise, if the value has a `mixed()` method, replace it with `value.mixed()`.
2. If the result is empty: raise `Invalid(message('empty'), value, state)` when `not_empty` is true; else return `if_empty` when set; else return `empty_value(value)`.
3. For non-empty input, run `_validate_other`, then `_convert_to_python`, then `_validate_python`, skipping absent conversion hooks and no-op validation hooks.
4. If any step raises `Invalid` and `if_invalid` is not `NoDefault`, return `if_invalid`; otherwise re-raise.

`src.formencode.api.FancyValidator.from_python(value, state=None)` strips strings when `strip` is true. With the default `accept_python=True`, empty values return `empty_value(value)` and `if_empty` is ignored; non-empty values run only `_convert_from_python`. With `accept_python=False`, it performs full reverse validation: empty handling with `not_empty`, then `_validate_python`, `_convert_from_python`, and `_validate_other`. `Invalid` is converted to `if_invalid_python` only when that fallback is set.

Deprecated hook compatibility is part of the subclassing contract. Old names `_to_python`, `_from_python`, `validate_python`, and `validate_other` map to `_convert_to_python`, `_convert_from_python`, `_validate_python`, and `_validate_other`. Defining an old hook emits `DeprecationWarning` with `"<old> is deprecated; use <new> instead"` and populates the new hook if needed. Defining a new hook also creates an old-name alias that emits the same warning when called.

### Component: Direction adapters and callable wrappers

#### Function: `src.formencode.compound.from_python`

**Import Path**: `from src.formencode.compound import from_python` (normal package form: `from formencode.compound import from_python`).

```python
def from_python(validator, value, state): ...
```

Adapter used by compound validators; it returns `validator.from_python(value, state)` and propagates that call’s return value or exception.

#### Class: `src.formencode.validators.Wrapper`

**Import Path**: public form `from formencode.validators import Wrapper`; source-tree form `from src.formencode.validators import Wrapper`.

```python
class Wrapper(FancyValidator):
    def __init__(self, *args, **kw): ...
    def wrap(self, func): ...
```

`src.formencode.validators.Wrapper` adapts one-argument Python callables into `FancyValidator` hooks. Constructor aliases are accepted: `to_python` becomes `convert_to_python`, `from_python` becomes `convert_from_python`, and the keywords `convert_to_python`, `convert_from_python`, `validate_python`, and `validate_other` are stored as the corresponding `func_*` attributes before normal `FancyValidator` initialization. Deprecated class-level aliases `func_to_python` and `func_from_python` map to `func_convert_to_python` and `func_convert_from_python` through the same deprecation mechanism.

`wrap(func)` returns `None` when `func` is falsey. Otherwise it returns a two-argument callable `(value, state)`; the runtime closure is the symbol referred to as `src.formencode.validators.Wrapper.wrap.result`. That callable invokes the original `func(value)` and ignores `state`. Any `Exception` from `func` is converted to `Invalid(str(exc), value, state)`. Because `Wrapper` inherits `FancyValidator`, empty inputs still follow normal `FancyValidator` empty-value behavior unless `empty_value` is overridden.

## Declarative validator definitions

FormEncode’s declarative layer lets validators and schemas be written as configurable classes or reusable instances. It supplies the common object model for positional declaration arguments, copy-on-write mutable defaults, class-creation hooks, instance cloning, and singleton-backed method access used by validators, schemas, and compound validators.

### Component: Public module and `Declarative` object model

**Import Path:** `from formencode import declarative` (canonical tested form; access as `declarative.Declarative`)

A supported direct-module import such as `from formencode.declarative import Declarative` may also be provided, but the package-level module import above must work.

#### Class: `src.formencode.declarative.Declarative`

Base class for declarative validators and schemas. `formencode.api.Validator` inherits from it, so the behavior here is part of the effective validator construction contract.

**Signature:**
```python
class Declarative(metaclass=DeclarativeMeta):
    __unpackargs__: tuple[str, ...] = ()
    __mutableattributes__: tuple[str, ...] = ()
    __singletonmethods__: tuple[str, ...] = ()

    def __init__(self, *args: object, **kw: object) -> None: ...
```

**Configuration attributes:**
- `__unpackargs__`: maps positional constructor arguments to keyword attribute names.
- `__mutableattributes__`: names of attributes that are shallow-copied for each subclass and each instance.
- `__singletonmethods__`: method names that are converted to singleton-dispatched descriptors during class creation.
- `counter`: a shared counter used to assign `declarative_count` values.

#### Method: `src.formencode.declarative.Declarative.__init__`

**Parameters:**
- `*args`: optional positional declaration values interpreted through `__unpackargs__`.
- `**kw`: arbitrary attributes to set on the instance.

**Behavior:**
- For normal `__unpackargs__`, each positional argument is assigned to the corresponding name, then all resulting keyword values are set as instance attributes.
- If too many positional arguments are provided, raises `TypeError` with message format `"%s() takes at most %i arguments (%i given)"`, using the concrete class name and counts.
- If a name is supplied both positionally and by keyword, raises `TypeError("keyword parameter '%s' was given by position and name" % name)`.
- Star-unpack mode is enabled only by `__unpackargs__ = ('*', varname)`. In that mode all positional arguments are stored as a tuple under `varname`, unless that keyword is already present; providing both positional arguments and the keyword raises the duplicate-parameter `TypeError` above.
- Malformed star-unpack declarations raise `AssertionError` with a message beginning `"When using __unpackargs__ = ('*', varname), you must only provide a single variable name"`.
- For every name in `__mutableattributes__` not explicitly supplied in `kw`, the current attribute value is copied with `copy.copy`, not deep-copied, and stored on the instance.
- Unless `declarative_count` is explicitly supplied, the instance receives the next counter value.
- Calls `self.__initargs__(kw)` after attributes have been assigned; subclasses use this hook for post-processing constructor attributes.

**Related public behavior:**
```python
def __call__(self, *args: object, **kw: object) -> Declarative: ...
@classmethod
def singleton(cls) -> object: ...
def __repr__(self) -> str: ...
```

- Calling a `Declarative` instance returns a new instance of the same class. The new constructor receives the supplied `*args` plus a copy of the current instance `__dict__`, overridden by `kw`; the original instance is not mutated.
- `singleton()` returns and reuses one cached object per subclass. It tries to instantiate the class with the subclass’s existing `declarative_count`; if that construction raises `TypeError`, it caches and returns the class object itself. Consequently, singleton-dispatched methods may receive either a normal instance or, for classes requiring constructor arguments, the class object.
- Instance `repr()` returns strings like `<Declarative object 12 foo='bar'>`. Public, non-underscore attributes are shown in sorted-name order; `declarative_count` is incorporated into the object label and omitted from the attribute list; recursive self-references are rendered as `name=self`. `repr(declarative.Declarative)` itself remains Python’s normal class representation.

### Component: Class creation contract

`src.formencode.declarative.DeclarativeMeta` is the metaclass behind `Declarative`. It is core infrastructure rather than the primary user-facing API, but compatible subclasses depend on these observable rules:

- During subclass creation, every name listed in `cls.__mutableattributes__` is assigned a `copy.copy(...)` of the inherited/current value, preventing subclasses from sharing the same mutable container object by default.
- The class receives a new `declarative_count` from the shared counter.
- If a class defines `__classinit__`, it is called as `cls.__classinit__(cls, new_attrs)`, where `new_attrs` is the raw namespace dictionary supplied for the class being created. If the hook was declared in a binding form such as `classmethod`, the metaclass normalizes it so this explicit two-argument calling convention still applies.
- Any method named in `__singletonmethods__` and defined directly on the class is wrapped for singleton dispatch unless it is already wrapped.

These rules are what allow `Validator`, `Schema`, and `CompoundValidator` subclasses to collect declarative attributes at definition time. For example, schema and compound-validator hooks inspect `new_attrs` to move declared field or validator attributes into mutable containers that have already been separated from the parent class.

### Component: Class/instance dispatch descriptors

`classinstancemethod` is the documented descriptor used when one method implementation must work from either a class or an instance. The wrapped function is written to accept `(self, cls, ...)`; descriptor access supplies `self` as the instance and `cls` as the class for instance access, or `self=None` and `cls=<class>` for class access. Calls that pass `self=` or `cls=` as explicit keyword arguments are rejected with `AssertionError` beginning `"You cannot use 'self' or 'cls' arguments to a classinstancemethod"`.

`src.formencode.declarative._methodwrapper` and `src.formencode.declarative._methodwrapper.__init__` are supporting machinery for `classinstancemethod`: the wrapper carries the underlying function and the binding context, then invokes the function with both object and class context supplied. Its readable representation distinguishes class-bound and instance-bound access, but consumers should rely on the descriptor behavior rather than constructing the wrapper directly.

`src.formencode.declarative.singletonmethod` and `src.formencode.declarative.singletonmethod.__init__` are supporting machinery for `__singletonmethods__`. When one of these descriptors is accessed through an instance, it behaves like a normal bound method. When accessed through a class, it first resolves `cls.singleton()` and binds the method to that result. `formencode.api.Validator` relies on this for `to_python`, `from_python`, `message`, `all_messages`, and `subvalidators`, so validator classes can often be used wherever configured validator instances are accepted.

Together, `src.formencode.declarative.Declarative`, `src.formencode.declarative.DeclarativeMeta`, `src.formencode.declarative._methodwrapper`, and `src.formencode.declarative.singletonmethod` provide the declarative definition protocol used by the rest of FormEncode without requiring each validator or schema to reimplement constructor unpacking, mutable-default isolation, cloning, or class-level method dispatch.

## Primitive value validation and conversion

This ability covers FormEncode’s primitive validators for converting raw scalar, small-container, and enumerated form values into predictable Python objects while preserving the shared `FancyValidator` empty-value, `to_python`, `from_python`, and `Invalid` error contract.

### Component: Pattern, membership, and type validators

#### Class: `Regex` (`src.formencode.validators.Regex`)

**Import Path:** primary: `from formencode.validators import Regex`; also public through `from formencode import validators` then `validators.Regex`.

```python
class Regex(FancyValidator):
    __unpackargs__ = ('regex',)
    regex = None
    regexOps = ()
    strip = False
    def __init__(self, *args, **kw): ...
```

Validates strings with `self.regex.search(value)`. `regex` may be a compiled regular expression or a pattern string; string patterns are compiled at construction with flags from `regexOps`, whose entries may be `re` flag names such as `'I'` or numeric flag values. `regexOps` must not itself be a string. Non-string values fail through `assert_string()` with the inherited bad-type message. A non-matching value raises `Invalid` with message key `invalid`: `"The input is not valid"`. With `strip=True`, surrounding whitespace is stripped before validation and `_convert_to_python()` returns the stripped value. Under inherited `accept_python=True`, `from_python()` does not validate; use `accept_python=False` to validate in the reverse direction.

#### Class: `OneOf` (`src.formencode.validators.OneOf`)

**Import Path:** primary: `from formencode import validators` then `validators.OneOf`; also public as `from formencode.validators import OneOf`.

```python
class OneOf(FancyValidator):
    __unpackargs__ = ('list',)
    list = None
    testValueList = False
    hideList = False
    @property
    def accept_iterator(self) -> bool: ...
    def _validate_python(self, value, state): ...
```

`src.formencode.validators.OneOf._validate_python` accepts a value only when it is contained in `self.list`. When `testValueList=True` and the incoming value is a `list` or `tuple`, every element is checked recursively and the original sequence is returned unchanged on success. `accept_iterator` is a property returning `self.testValueList`, which allows repeated schema input only in that mode. Failures raise `Invalid`: with `hideList=True`, the message is `"Invalid value"`; otherwise it is `"Value must be one of: %(items)s (not %(value)r)"`, where `items` is the allowed values joined with `'; '` using `str()`.

#### Class: `ConfirmType` (`src.formencode.validators.ConfirmType`)

**Import Path:** primary: `from formencode import validators` then `validators.ConfirmType`; also public as `from formencode.validators import ConfirmType`.

```python
class ConfirmType(FancyValidator):
    accept_iterator = True
    subclass = None
    type = None
    def __init__(self, *args, **kw): ...
```

Confirms that a value is already of the configured Python type; it does not convert. `subclass=` accepts instances via `isinstance(value, subclass_tuple)`, while `type=` requires exact `type(value) is t`. Lists supplied to either option are normalized to tuples. If both are supplied, the exact-`type` check takes precedence because it is installed after the subclass check. If neither is supplied, no special validation hook is installed and the validator is effectively permissive. `is_empty()` always returns `False`, so `None` is validated instead of treated as empty. Error messages are:
- `subclass`: `"%(object)r is not a subclass of %(subclass)s"`
- `inSubclass`: `"%(object)r is not a subclass of one of the types %(subclassList)s"`
- `type`: `"%(object)r must be of the type %(type)s"`
- `inType`: `"%(object)r must be one of the types %(typeList)s"`

### Component: Numeric conversion and range validation

`src.formencode.validators.RangeValidator` is the shared range-checking base used by numeric validators. Its `src.formencode.validators.RangeValidator._validate_python` enforces inclusive `min` and `max` bounds when those attributes are not `None`, raising `"Please enter a number that is %(min)s or greater"` or `"Please enter a number that is %(max)s or smaller"`. Although the class is importable from the module, the primitive public contract is exposed primarily through `Int` and `Number`.

#### Class: `Int` (`src.formencode.validators.Int`)

**Import Path:** primary forms: `from formencode import validators` then `validators.Int`; `from formencode.validators import Int`.

```python
class Int(RangeValidator):
    def _convert_to_python(self, value, state): ...
    _convert_from_python = _convert_to_python
```

Converts with `int(value)`, then applies inherited range validation during `to_python()`. `ValueError` or `TypeError` raises `Invalid` with message key `integer`: `"Please enter an integer value"`. Because `_convert_from_python` is the same conversion hook, non-empty `from_python()` values are also converted to `int`; under default `accept_python=True`, `from_python()` does not apply `min`/`max` validation unless configured with `accept_python=False`.

#### Class: `Number` (`src.formencode.validators.Number`)

**Import Path:** primary: `from formencode.validators import Number`; also public through `from formencode import validators` then `validators.Number`.

```python
class Number(RangeValidator):
    def _convert_to_python(self, value, state): ...
```

Converts with `float(value)` and returns an `int` instead when the float equals its integer form. If integer conversion overflows, the float is retained, so supported infinity values can be returned rather than crashing. `ValueError` or `TypeError` raises `Invalid` with message key `number`: `"Please enter a number"`. `Number` does not define `_convert_from_python`; with default `accept_python=True`, non-empty `from_python()` values are returned unchanged.

### Component: String conversion validators

#### Class: `ByteString` (`src.formencode.validators.ByteString`)

**Import Path:** primary: `from formencode import validators` then `validators.ByteString`; also public as `from formencode.validators import ByteString`.

```python
class ByteString(FancyValidator):
    min = None
    max = None
    not_empty = None
    encoding = None
    list_joiner = ', '
```

Converts `None` and other empty values to `''`; if `min` is set and `not_empty` is left as `None`, construction makes the validator required. `_validate_other()` enforces string length before conversion using exact messages `"Enter a value %(min)i characters long or more"` and `"Enter a value not more than %(max)i characters long"`. For `to_python()`, non-`str` values are passed to `bytes(value)`; only `UnicodeEncodeError` falls back to `str(value)`, so other conversion exceptions may propagate. If `encoding` is set and the intermediate value is `str`, it is encoded to bytes. `from_python()` joins lists and tuples recursively with `list_joiner`, so `from_python([])` returns `''`; it then stringifies non-strings, optionally encodes, and applies inherited `strip` behavior.

#### Class: `UnicodeString` (`src.formencode.validators.UnicodeString`)

**Import Path:** primary: `from formencode import validators` then `validators.UnicodeString`; also public as `from formencode.validators import UnicodeString`. Alias: `validators.String is validators.UnicodeString`.

```python
class UnicodeString(ByteString):
    encoding = 'utf-8'
    inputEncoding = NoDefault
    outputEncoding = NoDefault
    def __init__(self, **kw): ...
```

`src.formencode.validators.UnicodeString.__init__` accepts keyword-style declarative options only, delegates to `ByteString`, then replaces `inputEncoding` and `outputEncoding` with `encoding` when they were left as `NoDefault`. `to_python()` returns Python `str`: falsey inputs become `''`; `str` inputs pass through unchanged; `bytes` inputs decode with `self.inputEncoding or self.encoding`; decode failures raise `Invalid` with `"Invalid data or incorrect encoding"`; other values are converted with `str(value)`. Therefore `inputEncoding=None` still decodes bytes using `encoding`, while already-`str` input needs no decoding. `from_python()` stringifies non-strings and, by default, encodes to bytes using `outputEncoding`; for example `UnicodeString().from_python(12)` returns `b'12'`. With `outputEncoding=None`, `from_python()` returns a `str` unchanged.

### Component: Collection, mapping, and boolean primitives

#### Class: `Set` (`src.formencode.validators.Set`)

**Import Path:** primary: `from formencode.validators import Set`; also public through `from formencode import validators` then `validators.Set`.

```python
class Set(FancyValidator):
    use_set = False
    if_missing = ()
    accept_iterator = True
```

Normalizes input in `to_python()`. With `use_set=False`, lists pass through, tuples and sets become lists, `None` becomes `[]`, and scalars become single-item lists. With `use_set=True`, sets pass through, lists/tuples become sets, `None` becomes `set()`, and scalars become one-item sets. `empty_value()` mirrors the chosen container. `Set` does not define `_convert_from_python`; under inherited `FancyValidator.from_python()`, non-empty values are returned unchanged, while empty values use `empty_value()`. `not_empty=True` is handled before this conversion by the inherited lifecycle.

#### Class: `DictConverter` (`src.formencode.validators.DictConverter`)

**Import Path:** primary forms: `from formencode.validators import DictConverter`; also public through `from formencode import validators` then `validators.DictConverter`.

```python
class DictConverter(FancyValidator):
    __unpackargs__ = ('dict',)
    dict = None
    hideDict = False
    def _convert_to_python(self, value, state): ...
    def _convert_from_python(self, value, state): ...
```

Maps submitted keys to configured values on `to_python()` and performs the reverse search on `from_python()`. Reverse lookup scans `self.dict.items()` and returns the first key whose value compares equal. Missing keys with `hideDict=True` raise `"Choose something"`; otherwise they raise `"Enter a value from: %(items)s"`, where keys are sorted and rendered with `repr`, joined by `'; '`. Missing reverse values with `hideDict=True` raise `"That value is not known"`; otherwise they raise `"Nothing in my dictionary goes by the value %(value)s.  Choose one of: %(items)s"`, where `value` is `repr(value)` and `items` is the current dictionary values in iteration order rendered with `repr` and joined by `'; '`.

#### Class: `StringBool` (`src.formencode.validators.StringBool`)

**Import Path:** primary: `from formencode.validators import StringBool`; also public through `from formencode import validators` then `validators.StringBool`. Alias: `StringBoolean = StringBool`.

```python
class StringBool(FancyValidator):
    true_values = ['true', 't', 'yes', 'y', 'on', '1']
    false_values = ['false', 'f', 'no', 'n', 'off', '0']
    def _convert_to_python(self, value, state): ...
    def _convert_from_python(self, value, state): ...
```

For non-empty string input, strips whitespace and lowercases before matching. Tokens in `true_values` return `True`; tokens in `false_values`, and strings that become empty after stripping, return `False`. Other strings raise `Invalid` with message key `string`: `"Value should be %(true)r or %(false)r"`, using the first configured true and false tokens. Non-string non-empty input returns `bool(value)`. Because the inherited empty check runs before conversion, `''`, `None`, and empty containers return the inherited empty value (`None`) unless `not_empty` or related options alter empty handling. `from_python()` returns the preferred true token for truthy values and preferred false token for falsey values.

## Structured schema validation

Structured schema validation is FormEncode’s mapping-level workflow: a `Schema` collects named validators, applies them to dict-like input, coordinates whole-form pre/post validators, controls unknown and missing keys, and reports field-specific failures through compound `Invalid` errors.

### Component: Field-oriented schema objects

**Import Path:** `from formencode.schema import Schema` (canonical); `from formencode import Schema` is also a supported package-root alias.

#### Class: `src.formencode.schema.Schema`

```python
class Schema(FancyValidator):
    pre_validators = []
    chained_validators = []
    allow_extra_fields = False
    filter_extra_fields = False
    if_key_missing = NoDefault
    ignore_key_missing = False
    compound = True
    fields = {}
    order = []
    accept_iterator = True

    def __init__(self, *args, **kw): ...
    def to_python(self, value, state=None): ...
    def from_python(self, value, state=None): ...
    def add_field(self, name, validator): ...
    def add_pre_validator(self, validator): ...
    def add_chained_validator(self, validator): ...
    def subvalidators(self): ...
    def is_empty(self, value): ...
    def empty_value(self, value): ...
```

`src.formencode.schema.Schema` is a `FancyValidator` for dict-like values. Because it inherits the validator singleton-method contract, schema subclasses may be used directly as validators (`MySchema.to_python(...)`, `MySchema.from_python(...)`, `MySchema.subvalidators()`) as well as through instances.

**Declarative field collection**
- Validator-valued class attributes or constructor keyword arguments become entries in `fields` and are removed from normal attribute lookup.
- Assigning a non-validator value to a name that is already an inherited field removes that field for the subclass or cloned instance; assigning `None` is the common removal form.
- `pre_validators` and `chained_validators` are reserved names and are excluded from field collection. If either name is assigned a validator object directly instead of a list-like collection, emit `FERuntimeWarning` with the exact message `Any validator with the name <name> will be ignored.`
- Mutable containers `fields`, `pre_validators`, and `chained_validators` must not be shared accidentally between subclasses or independent instances.

**Input and empty-value behavior**
- `is_empty(value)` always returns `False`, so the usual `FancyValidator` empty shortcut is bypassed for schemas.
- `empty_value(value)` returns `{}`.
- Both conversion directions require the value being field-processed to have an `.items()` method. Invalid mapping type errors use message key `badDictType`: `The input must be dict-like (not a %(type)s: %(value)r)`.
- In `to_python()`, falsey input first returns `if_empty` when that attribute is not `NoDefault`; otherwise it is treated as `{}` before pre-validation.

**`to_python()` behavior**
1. Run `pre_validators` in list order, replacing the whole value with each validator’s `to_python()` result. The dict-like check happens after these pre-validators.
2. Iterate over submitted keys. Unknown keys raise `Invalid` immediately unless `allow_extra_fields=True`; the unknown-key message is `The input field %(name)s was not expected.` with `name=repr(key)`. If extra fields are allowed and `filter_extra_fields=False`, copy them through unchanged; if `filter_extra_fields=True`, omit them from the result.
3. For declared fields that are present, set `state.full_dict` to the current mapping and `state.key` to the field name while calling that field validator. These state attributes are restored afterward. If a submitted value is an iterator other than `str`/`bytes` and the field validator does not have `accept_iterator=True`, record `Please provide only one value`, but still call the field validator; a later `Invalid` from that validator replaces the earlier repeated-value error for that field.
4. For declared fields that are missing: use the field validator’s `if_missing` value as-is when it is not `NoDefault`; otherwise omit the key when `ignore_key_missing=True`; otherwise, if schema-level `if_key_missing` is not `NoDefault`, pass that value through the field validator’s `to_python()` and store the result. If none of those apply, record a missing-field `Invalid`; prefer the field validator’s `missing` message, falling back to schema message `Missing value`.
5. Before raising field errors, run `validate_partial(value_dict, state)` for each chained validator that has `validate_partial_form=True`. If it raises `Invalid` whose unpacked errors are a dict, merge those errors into the field-error dict.
6. If any field or partial-form errors exist, raise one `Invalid` with `error_dict=errors`. Otherwise run `chained_validators` in list order on the converted dict; exceptions from those validators propagate normally.

**`from_python()` behavior**
- Run `chained_validators` in reverse order first, using each validator’s `from_python()` result as the next whole-form value. The dict-like check happens after this reverse chained phase.
- Enforce the same unknown-key policy (`allow_extra_fields` / `filter_extra_fields`) while converting declared fields with each field validator’s `from_python()`.
- For declared fields absent from the Python dict, call that field validator as `from_python(None, state)`; do not apply the `to_python()` missing-key rules (`if_key_missing` and `ignore_key_missing`) in this direction.
- Aggregate field conversion failures into `Invalid(..., error_dict=errors)`. If field conversion succeeds, run `pre_validators` in reverse order with `from_python()`.

**Compound error formatting**
When a schema raises a compound `Invalid` from an error dict, `str(error)` is a formatted summary of the nested structure: dict keys are rendered in sorted order as `key: value`; nested dict and list values are formatted recursively with newline indentation; `None` entries in lists or dicts are skipped; plain strings and exceptions render as their string value. Unsupported nested value types raise `TypeError("I didn't expect something like %r" % value)`.

**Mutation and introspection helpers**
- `add_field(name, validator)`, `add_pre_validator(validator)`, and `add_chained_validator(validator)` work from either a schema class or instance. Class access mutates the class container; instance access first copies the shared class container when necessary, then mutates only that instance.
- `subvalidators()` returns a list containing all `pre_validators`, then all `chained_validators`, then the values from `fields` in field insertion order. This supports `all_messages()` and other validator introspection.

### Component: Merging compound error structures

**Import Path:** `from formencode.schema import merge_dicts`

#### Function: `src.formencode.schema.merge_dicts`

```python
def merge_dicts(d1: dict, d2: dict) -> dict: ...
```

`src.formencode.schema.merge_dicts` merges nested schema error payloads into `d1` and returns the same `d1` object.

**Behavior**
- Keys present only in `d2` are inserted into `d1` with their `d2` value.
- Overlapping string values are combined with a newline: `"left\nright"`.
- Overlapping dict values are merged recursively in place into the existing nested dict.
- Overlapping list/tuple values are merged positionally. For normal list inputs, the shorter side is padded conceptually with `None`; when either side’s item is `None`, the other side is used; when both items are present, the same merge rules are applied recursively. The merged sequence stored in `d1` is a Python `list`.
- For overlapping values of incompatible types, the original `d1` value is kept.

Examples of the public contract: `merge_dicts({'a': 'a'}, {'b': 'b'})` returns `{'a': 'a', 'b': 'b'}`, and merging `{'a': ['a1', 'a2']}` with `{'a': ['aa1']}` produces `{'a': ['a1\naa1', 'a2']}` while preserving the original outer dictionary object.

## Validator composition and repeated inputs

This ability combines validators into larger conversion pipelines and applies validators across repeated inputs. Compound validators keep the normal `FancyValidator` lifecycle while changing how child validators are tried or chained; `ForEach` opts into repeated values and reports per-item failures in one structured `Invalid`.

### Component: Compound validator pipelines

#### Function: `src.formencode.compound.to_python`

**Import Path:** canonical public import `from formencode.compound import to_python`; tracer/test-side compatibility import `from src.formencode.compound import to_python`.

**Signature:**
```python
def to_python(validator: object, value: object, state: object) -> object: ...
```

**Behavior:** Calls `validator.to_python(value, state)` and returns that result. It is an adapter used by the compound conversion machinery; the sibling `from_python` adapter has the same role for reverse conversion but is not part of this ability’s direct public contract.

#### Class: `src.formencode.compound.CompoundValidator`

**Import Path:** canonical public import `from formencode.compound import CompoundValidator`; package-root re-export `from formencode import CompoundValidator`; tracer/test-side compatibility import `from src.formencode.compound import CompoundValidator`.

**Signature:**
```python
class CompoundValidator(FancyValidator):
    if_invalid = NoDefault
    accept_iterator = False
    validators = []
    __unpackargs__ = ('*', 'validatorArgs')
    __mutableattributes__ = ('validators',)

    def __init__(self, *args: object, **kw: object) -> None: ...
    def subvalidators(self) -> list: ...
```

**`src.formencode.compound.CompoundValidator.__init__`:** positional arguments are accepted as child validators through `validatorArgs`; keyword configuration follows the normal declarative validator rules. Construction makes the instance’s `validators` list independent, then appends positional child validators. A `validators=[...]` keyword is also supported and becomes the starting child sequence.

**Behavior and notes:**
- The base class stores child validators and delegates conversion to subclass-specific `_attempt_convert(...)` behavior.
- Calling `to_python()` or `from_python()` on a plain `CompoundValidator()` raises `NotImplementedError` with the message `Subclasses must implement _attempt_convert`.
- `subvalidators()` returns the current `validators` list object.
- Declaratively attached validator attributes on subclasses become part of the child validator sequence; in ordinary class definitions their names are not left as normal class attributes.
- Cloning through the inherited declarative call form, e.g. `validator()`, returns a same-type configured copy.
- `repr()` is observable: it must omit the temporary constructor field name `validatorArgs`; a default instance representation includes `validators=[]`.

#### Class: `src.formencode.compound.Any`

**Import Path:** canonical public import `from formencode.compound import Any`; package-root re-export `from formencode import Any`; tracer/test-side compatibility import `from src.formencode.compound import Any`.

**Signature:**
```python
class Any(CompoundValidator):
    def __init__(self, *args: object, **kw: object) -> None: ...
```

**Behavior:** OR-style composition. `to_python(value, state=None)` tries child validators from right to left and returns the first successful conversion. `from_python(value, state=None)` tries child validators from left to right. If a child raises `Invalid`, the next child is tried. If all children fail and `if_invalid is NoDefault`, the last captured `Invalid` is re-raised; otherwise `if_invalid` is returned.

**Derived properties:**
- `not_empty` is true only when all child validators have truthy `not_empty`.
- `accept_iterator` is true when any child validator has truthy `accept_iterator`.
- `is_empty(value)` always returns `False`, so empty handling is delegated to children.
- `repr()` omits `validatorArgs` and visibly includes child validator representations. Empty child lists are not an identity validator contract; callers should configure at least one child for conversion.

#### Class: `src.formencode.compound.All`

**Import Path:** canonical public import `from formencode.compound import All`; package-root re-export `from formencode import All`; tracer/test-side compatibility import `from src.formencode.compound import All`.

**Signature:**
```python
class All(CompoundValidator):
    def __init__(self, *args: object, **kw: object) -> None: ...
    def with_validator(self, validator: object) -> "All": ...
    @classmethod
    def join(cls, *validators: object) -> object: ...
```

**Behavior:** AND-style composition. Every child validator must succeed, and each successful result is fed into the next evaluated child. `to_python()` evaluates children right to left; `from_python()` evaluates children left to right. On the first `Invalid`, the exception is re-raised unless `if_invalid` is set, in which case that fallback value is returned.

**Additional API:**
- `with_validator(validator)` returns a new same-class instance with the current validators plus `validator`; if `validator` is a list or tuple, its members are appended. The returned instance preserves `if_invalid`.
- `join(*validators)` filters out falsey values and `Identity`. If nothing remains it returns `Identity`; if one validator remains it returns that validator unchanged. If multiple remain and the first remaining validator is an `All` instance, only that first `All` is flattened by appending the remaining validators to it; nested `All` instances in later positions are not recursively flattened. Otherwise it returns `cls(*validators)`.

**Derived properties:**
- `if_missing` returns the first child `if_missing` that is not `NoDefault`, or `NoDefault`.
- `not_empty` is true when any child validator has truthy `not_empty`.
- `accept_iterator` is true only when all child validators have truthy `accept_iterator`.
- `is_empty(value)` always returns `False`.
- `repr()` is `<All ...>`-style, omits `validatorArgs`, and includes child validator representations.

#### Class: `src.formencode.compound.Pipe`

**Import Path:** canonical public import `from formencode.compound import Pipe`; package-root re-export `from formencode import Pipe`; tracer/test-side compatibility import `from src.formencode.compound import Pipe`.

**Signature:**
```python
class Pipe(All):
    def __init__(self, *args: object, **kw: object) -> None: ...
```

**Behavior:** Sequential composition in pipe order. `to_python()` evaluates child validators left to right; `from_python()` evaluates child validators right to left. Each result is passed to the next evaluated child. Error fallback behavior matches `All`: re-raise `Invalid` unless `if_invalid` supplies a fallback.

Because `Pipe` subclasses `All`, it also shares `All`’s derived-property behavior for `if_missing`, `not_empty`, `accept_iterator`, and `is_empty`, and has the same clone expectations. Its representation is `<Pipe ...>`-style, omits `validatorArgs`, and includes child validator representations.

### Component: Repeated-item validation

#### Class: `src.formencode.foreach.ForEach`

**Import Path:** canonical public import `from formencode.foreach import ForEach`; package-root re-export `from formencode import ForEach`.

**Signature:**
```python
class ForEach(CompoundValidator):
    convert_to_list = True
    if_empty = NoDefault
    accept_iterator = True
    repeating = True

    def __init__(self, *args: object, **kw: object) -> None: ...
    def empty_value(self, value: object) -> list: ...
```

**Role:** Applies one or more child validators to every item in a repeated input. It subclasses `CompoundValidator`, so positional validators and `validators=[...]` configuration are stored in `self.validators` by the parent constructor. Multiple child validators run in order for each item, equivalent in effect to applying an `All(...)` chain per item.

**Empty and missing-value behavior:**
- `empty_value(value)` returns `[]`; through `FancyValidator`, raw empty values such as `''` and `None` therefore convert to `[]` unless `not_empty` or `if_empty` changes the outcome.
- `if_missing` behaves as `[]` on the class and on untouched instances. Explicitly setting `if_missing` overrides that default; setting it to `NoDefault` lets an enclosing schema raise its normal missing-field error. Deleting an explicitly set `if_missing` leaves the instance at `NoDefault`.
- During item-level conversion, if `if_empty` is set and the normalized input is empty, that value is returned. If `not_empty` is true and the normalized input is empty, `from_python()` with `accept_python=True` returns `[]`; otherwise an `Invalid` with the validator’s `empty` message is raised.

**Input normalization and return types:**
- With `convert_to_list=True`, strings become one-item lists, `None` becomes `[]`, lists and tuples are iterated as supplied, other iterable values are iterated as supplied, and non-iterables become one-item lists.
- With `convert_to_list=False`, iteration happens over the original value without pre-wrapping strings, scalars, or `None`.
- Successful conversion returns a `set` only when the original value being iterated is a `set`; otherwise it returns a list of converted items. For example, a tuple input yields a list output.

**Per-item failure contract:**
- For each item, validators run in order and stop at the first `Invalid` for that item; processing then continues with later items.
- Successful items are converted even when other items fail, and the item-position bookkeeping preserves alignment with the original input positions.
- If any item fails, one aggregate `Invalid` is raised after the whole input has been processed. Its top-level message is exactly `Errors:\n` plus newline-joined child error strings for the failed items. Its `error_list` has one entry per input item: `None` for success or that item’s `Invalid` for failure. `unpack_errors()` therefore returns a same-length list of `None` and child error messages.

**State handling:** When a `state` object is provided, `ForEach` temporarily exposes `state.full_list` as the full repeated input and `state.index` as the current item index during iteration. Existing values are restored afterward; attributes that did not previously exist are removed.

**Schema interaction:** `accept_iterator = True` is what allows schemas to accept repeated request values for a field using `ForEach`. A common composition is `Pipe(Set(not_empty=True), ForEach(UnicodeString(not_empty=True)))`, where the pipe first accepts repeated values and then validates each element.

## Cross-field and form-level rules

Cross-field validators operate on a whole form dictionary instead of one scalar field. They are most commonly placed in `Schema.chained_validators`, where they can inspect converted field values and, when `validate_partial_form` is enabled, contribute field errors even while other schema fields have already failed.

### Component: Schema-level form hooks

#### Class: `src.formencode.validators.FormValidator`

**Import Path**: `from formencode.validators import FormValidator` (also available as `formencode.validators.FormValidator` after `from formencode import validators`)

```python
class FormValidator(FancyValidator):
    validate_partial_form = False
    validate_partial_python = None
    validate_partial_other = None
    def is_empty(self, value): ...
    def field_is_empty(self, value): ...
```

`FormValidator` is the base for validators that receive a form mapping. `is_empty()` always returns `False`, so a form dictionary is not skipped by the normal `FancyValidator` empty-value path. `field_is_empty(value)` delegates to FormEncode’s shared empty check; `None`, empty strings/bytes, and empty containers are empty, while values such as `0` are present.

When a `Schema` runs chained validators, it calls `validate_partial(value_dict, state)` only for validators that both define that method and set `validate_partial_form = True`. Partial validators that want errors merged with field-level schema errors must raise `Invalid` with dict-shaped unpacked errors; non-dict partial errors are ignored by the schema partial pass. Normal chained validation later calls each validator’s `to_python()` and expects the original or transformed dict back.

#### Class: `src.formencode.schema.SimpleFormValidator`

**Import Path**: `from formencode.schema import SimpleFormValidator`

```python
class SimpleFormValidator(FancyValidator):
    __unpackargs__ = ('func',)
    validate_partial_form = False
    def to_python(self, value_dict: dict, state=None) -> dict: ...
    validate_partial = to_python
    @classmethod
    def decorate(cls, **kw): ...
```

`SimpleFormValidator(func, **kw)` wraps a function called as `func(value_dict, state, validator)`. `to_python()` first calls `value_dict.copy()`, so the wrapped function receives a shallow copy and may mutate that copy in place; non-mapping objects fail through the underlying missing `.copy()` operation rather than through a custom `Invalid`. On success the copied, possibly mutated dict is returned.

The wrapped function’s return convention is:
- falsey value such as `None`: success;
- `str`: raise `Invalid(message, copied_dict, state)` as a form-level error;
- `dict`: raise `Invalid(compound_message, copied_dict, state, error_dict=that_dict)`, where the compound message is built from sorted field entries such as `"field: message"` joined with newlines, recursively for nested structures;
- `Invalid`: re-raise that exception;
- any other truthy object: raise `TypeError("Invalid error value: %r" % errors)`.

`decorate(**kw)` returns a decorator that replaces the decorated function object with `SimpleFormValidator(func, **kw)`. The decorated/wrapped function still receives exactly three arguments: `(value_dict, state, validator)`. The validator instance copies the wrapped function’s docstring to its own `__doc__`.

### Component: Conditional requiredness validators

#### Class: `src.formencode.validators.RequireIfMissing`

**Import Path**: primary public form `from formencode import validators` then `validators.RequireIfMissing`; also `from formencode.validators import RequireIfMissing`. Compatibility import when the repository root is on `sys.path`: `from src.formencode.validators import RequireIfMissing`.

```python
class RequireIfMissing(FormValidator):
    required = None
    missing = None
    present = None
    __unpackargs__ = ('required',)
```

`RequireIfMissing(required, missing=None, present=None, **kw)` returns the original dict unchanged on success. If `required` is empty and `missing` is configured and that other field is empty, validation fails. If `required` is empty and `present` is configured and that other field is not empty, validation fails. Failure raises top-level `Invalid("You must give a value for <required>", value_dict, state, error_dict={required: Invalid(self.message('empty', state), value, state)})`; the default field-level unpacked message is `Please enter a value`.

Public alias contract: `RequireIfPresent = RequireIfMissing`, available as `validators.RequireIfPresent` and from `formencode.validators`. In schemas, a conditionally required field often needs its field validator configured with `if_missing=None` so schema missing-key handling does not fail before this form validator can decide whether the field is required.

#### Class: `src.formencode.validators.RequireIfMatching`

**Import Path**: primary public form `from formencode import validators` then `validators.RequireIfMatching`; also `from formencode.validators import RequireIfMatching`. Compatibility import: `from src.formencode.validators import RequireIfMatching`.

```python
class RequireIfMatching(FormValidator):
    field = None
    expected_value = None
    required_fields = []
    __unpackargs__ = ('field', 'expected_value')
```

`RequireIfMatching(field, expected_value, required_fields=[...], **kw)` returns the original dict unchanged unless `field` is present and exactly equals `expected_value`. In that case each configured `required_field` is checked in order; the first missing or empty one raises `Invalid("You must give a value for <required_field>", value_dict, state, error_dict={required_field: Invalid(self.message('empty', state), value, state)})`. The default unpacked field message is `Please enter a value`.

### Component: Field equality validator

#### Class: `src.formencode.validators.FieldsMatch`

**Import Path**: primary public form `from formencode import validators` then `validators.FieldsMatch`; also `from formencode.validators import FieldsMatch`. Compatibility import: `from src.formencode.validators import FieldsMatch`.

```python
class FieldsMatch(FormValidator):
    show_match = False
    field_names = None
    validate_partial_form = True
    __unpackargs__ = ('*', 'field_names')
    def validate_partial(self, field_dict, state): ...
```

`FieldsMatch(*field_names, show_match=False, **kw)` requires at least two field names; otherwise construction raises `TypeError('FieldsMatch() requires at least two field names')`. `validate_partial()` returns without error until all named fields are present, then performs the normal match check.

The first field is the reference value. Only later fields can receive errors; the reference field itself is never added to `error_dict`. If called directly with the reference field missing, the reference value is treated as `''`; non-dict-like input that cannot be indexed raises `Invalid('Fields should be a dictionary', value, state)`. Default mismatch messages are `Fields do not match` when `show_match=False` and `Fields do not match (should be %(match)s)` when `show_match=True`. On mismatches, the top-level `Invalid.msg` is sorted by field name and formatted as `'<br>\n'.join('%s: %s' % (name, message) ...)`, with `error_dict` mapping each mismatching later field to its message string.

### Component: Credit-card multi-field validators

#### Class: `src.formencode.validators.CreditCardValidator`

**Import Path**: `from formencode.validators import CreditCardValidator`; compatibility import: `from src.formencode.validators import CreditCardValidator`.

```python
class CreditCardValidator(FormValidator):
    validate_partial_form = True
    cc_type_field = 'ccType'
    cc_number_field = 'ccNumber'
    __unpackargs__ = ('cc_type_field', 'cc_number_field')
    def validate_partial(self, field_dict, state): ...
```

`CreditCardValidator(cc_type_field='ccType', cc_number_field='ccNumber', **kw)` validates the selected card type and number, returning the original dict unchanged on success. `validate_partial()` skips validation when either configured value is absent or falsey. Full validation raises `Invalid('The field %(key)s is missing', ...)` using the `missing_key` message if either configured key is absent.

Normalization: card type is lowercased and stripped; number is stripped and then spaces and hyphens are removed. Default messages are: `notANumber = 'Please enter only the number, no other characters'`, `badLength = 'You did not enter a valid number of digits'`, `invalidNumber = 'That number is not valid'`, `missing_key = 'The field %(key)s is missing'`. A number must be all digits, match an allowed prefix/length pair, and pass Luhn/mod-10 validation. Unsupported card types assert with `"I can't validate that type of credit card"`.

Allowed prefix/length pairs: Visa `4` with length 16 or 13; MasterCard `51`-`55` length 16; Discover `6011` length 16; AmEx `34` or `37` length 15; Diners Club `300`-`305`, `36`, or `38` length 14; JCB `3` length 16, or `2131`/`1800` length 15. Validation failures are reported under `cc_number_field`; the top-level message is sorted `field: message` entries joined with `'<br>\n'`.

#### Class: `src.formencode.validators.CreditCardExpires`

**Import Path**: `from formencode.validators import CreditCardExpires`; compatibility import: `from src.formencode.validators import CreditCardExpires`.

```python
class CreditCardExpires(FormValidator):
    validate_partial_form = True
    cc_expires_month_field = 'ccExpiresMonth'
    cc_expires_year_field = 'ccExpiresYear'
    __unpackargs__ = ('cc_expires_month_field', 'cc_expires_year_field')
    datetime_module = None
    def validate_partial(self, field_dict, state): ...
```

`CreditCardExpires(month_field='ccExpiresMonth', year_field='ccExpiresYear', **kw)` returns the original dict unchanged when the expiration is valid. `validate_partial()` skips validation when either configured value is absent or falsey. Values are stripped, converted to integers, and considered valid through the end of the entered month by comparing the first day of the following month to today.

Default messages are `notANumber = 'Please enter numbers only for month and year'` and `invalidNumber = 'Invalid Expiration Date'`. Integer parse failures give both month and year fields the `notANumber` message. Impossible month/year combinations that fail date construction and expired dates give both fields the `invalidNumber` message. On failure, `error_dict` contains both configured fields, and `Invalid.msg` is sorted `field: message` entries joined with `'<br>\n'`.

#### Class: `CreditCardSecurityCode`

**Import Path**: `from formencode.validators import CreditCardSecurityCode`

```python
class CreditCardSecurityCode(FormValidator):
    validate_partial_form = True
    cc_type_field = 'ccType'
    cc_code_field = 'ccCode'
    __unpackargs__ = ('cc_type_field', 'cc_code_field')
    def validate_partial(self, field_dict, state): ...
```

`CreditCardSecurityCode(cc_type_field='ccType', cc_code_field='ccCode', **kw)` checks that a security code is numeric and has the card-type-specific length. `validate_partial()` skips validation when either configured value is absent or falsey, and success returns the original dict unchanged. The card type and code are converted to strings and stripped; supported lengths are Visa, MasterCard, and Discover: 3 digits; AmEx: 4 digits. Unsupported card types propagate the mapping lookup error. Default messages are `Please enter numbers only for credit card security code` and `Invalid credit card security code length`. Failures are reported under `cc_code_field` with a top-level message such as `ccCode: Invalid credit card security code length`.

## Date, time, network, and identity validators

These validators handle structured scalar inputs whose syntax is more specific than ordinary strings: calendar values, times, email and URL identifiers, OpenID/XRI identities, IPv4/CIDR/MAC network values, and uploaded-file field values. They are public through `formencode.validators`; the compatibility source-qualified names include `src.formencode.validators.DateConverter`, `src.formencode.validators.TimeConverter`, `src.formencode.validators.Email`, `src.formencode.validators.URL`, `src.formencode.validators.XRI`, `src.formencode.validators.OpenId`, and `src.formencode.validators.IPAddress`.

### Component: Date and time conversion

#### Class: `DateConverter`

**Import Path**: primary tested form `from formencode import validators` then `validators.DateConverter`; public direct form `from formencode.validators import DateConverter`.

```python
class DateConverter(FancyValidator):
    accept_day: bool = True
    month_style: str = 'mdy'
    separator: str | None = '/'
    datetime_module: str | None = None
    def __init__(self, *args, **kw): ...
```

Parses strings to date objects from the configured datetime backend and formats date-like objects with `strftime` on `from_python()`. Accepted `month_style` aliases normalize to:
- `mdy`: `mdy`, `md`, `mm/dd/yyyy`, `mm/dd`, `us`, `american`;
- `dmy`: `dmy`, `dm`, `dd/mm/yyyy`, `dd/mm`, `euro`, `european`;
- `ymd`: `ymd`, `ym`, `yyyy/mm/dd`, `yyyy/mm`, `iso`, `china`, `chinese`.
Invalid styles raise `TypeError("Bad month_style: %r" % lowercased_style)`. `separator=None`, `''`, or `'auto'` selects `/`, `.`, or `-` for `mdy`, `dmy`, or `ymd`; any other nonstandard separator raises `TypeError("Bad separator: %r" % separator)`.

`to_python()` accepts numeric months or English month names/abbreviations. With `accept_day=False`, only month/year is accepted and day `1` is used; `ymd` becomes year/month order, other styles become month/year order. Two-digit years map `00`-`20` to 2000-2020 and `50`-`99` to 1950-1999; years `21`-`49` and `100`-`1899` fail. User-visible messages include: `Please enter the date in the form %(format)s`, `Please enter a month from 1 to 12`, `Please enter a valid day`, `That month only has %(days)i days`, `Unknown month name: %(month)s`, `Please enter a number for the year`, and `Please enter a four-digit year after 1899`. Human format examples with `/` are `MM/DD/YYYY`, `DD/MM/YYYY`, `YYYY/MM/DD`; without a day they are `MM/YYYY` or `YYYY/MM`.

#### Class: `TimeConverter`

**Import Path**: primary tested form `from formencode import validators` then `validators.TimeConverter`; compatibility form `from src.formencode.validators import TimeConverter`; public direct form `from formencode.validators import TimeConverter`.

```python
class TimeConverter(FancyValidator):
    use_ampm: bool | str = 'optional'
    prefer_ampm: bool = False
    use_seconds: bool | str = 'optional'
    use_datetime: bool = False
    datetime_module: str | None = None
```

`to_python()` parses `HH:MM` or `HH:MM:SS`, with an optional final `am`/`pm` suffix when `use_ampm == 'optional'`; `use_ampm=True` requires the suffix. It returns `(hour, minute)` or `(hour, minute, second)`, or a time object when `use_datetime=True`. One colon is mandatory, more than two colons fail, and seconds are accepted by default because `use_seconds='optional'`. Exact failure messages include `You must indicate AM or PM`, `There are too many :'s`, `You may not enter seconds`, `You must enter seconds`, `You must enter minutes (after a :)`, `The %(part)s value you gave is not a number: %(number)r`, `You must enter an hour in the range %(range)s`, `You must enter a minute in the range 0-59`, and `You must enter a second in the range 0-59`.

`from_python()` returns string inputs unchanged. For tuples or objects with `.hour/.minute/.second`, it formats 24-hour output unless AM/PM output is required or preferred; the default `use_seconds='optional'` is truthy, so `(13, 0)` formats as `'13:00:00'`.

#### Class: `ISODateTimeConverter`

Public validator in `formencode.validators` for ISO datetime strings.

```python
class ISODateTimeConverter(FancyValidator):
    datetime_module: str | None = None
```

Accepts exactly `YYYY-MM-DDTHH:MM:SS`, returns a datetime object, and formats back with `value.isoformat("T")`. Invalid format raises `Invalid` with `The must enter your date & time in the format YYYY-MM-DDTHH:MM:SS`.

### Component: Email and URL validation

#### Class: `Email`

**Import Path**: primary tested form `from formencode.validators import Email`; also `from formencode import validators` then `validators.Email`; compatibility form `from src.formencode.validators import Email`.

```python
class Email(FancyValidator):
    resolve_domain: bool = False
    resolve_timeout: int = 10
    def __init__(self, *args, **kw): ...
```

Validates one email address and returns the stripped original string. Empty input follows `FancyValidator` rules: with default `not_empty=False`, `''` returns `None`; if validation reaches the email logic, the empty-message text is `Please enter an email address`. The address is split at the first `@`; no `@` raises `An email address must contain a single @`, while extra `@` characters are part of the domain and normally fail domain validation. The local part allows word characters and `!#$%&'*+-/=?^`{|}~.`; invalid local parts use `The username portion of the email address is invalid (the portion before the @: %(username)s)`. Domains are IDNA-normalized label by label and must match a dotted domain with a valid TLD; failures use `The domain portion of the email address is invalid (the portion after the @: %(domain)s)`. With `resolve_domain=True`, construction requires dnspython or raises `ImportError("no module named dns.resolver")`; runtime DNS failure messages are `The domain of the email address does not exist (the portion after the @: %(domain)s)` or `An error occured when trying to connect to the server: %(error)s`.

#### Class: `URL`

**Import Path**: primary tested form `from formencode import validators` then `validators.URL`; public direct form `from formencode.validators import URL`.

```python
class URL(FancyValidator):
    add_http: bool = True
    allow_idna: bool = True
    check_exists: bool = False
    require_tld: bool = True
```

Trims surrounding whitespace, optionally prepends `http://` when no scheme is present, lowercases the scheme, optionally IDNA-encodes the netloc, and accepts only `http` and `https` URLs. Without a scheme and `add_http=False`, it raises `You must start your URL with http://, https://, etc`; syntactically invalid URLs raise `That is not a valid URL`. With `require_tld=True`, hosts without a full domain component fail with `You must provide a full domain name (like %(domain)s.com)`; `URL(require_tld=False)` accepts `localhost` and IPv4 hosts. If `check_exists=True`, the existence check runs only for normalized `http://` or `https://` values and accepts 2xx, 3xx, and non-404 4xx statuses; failures use `An error occurred when trying to access the URL: %(error)s`, `An error occured when trying to connect to the server: %(error)s`, `The server responded that the page could not be found`, or `The server responded with a bad status code (%(status)s)`. For compatibility, `Invalid` objects raised by that network check store the URL and state in the historical argument order used by this validator.

### Component: XRI and OpenID identity strings

#### Class: `XRI`

**Import Path**: primary tested form `from formencode import validators` then `validators.XRI`; public direct form `from formencode.validators import XRI`.

```python
class XRI(FancyValidator):
    def __init__(self, add_xri: bool = False, xri_type: str = 'i-name', **kwargs): ...
    def _validate_python(self, value: str, state=None) -> None: ...
```

`src.formencode.validators.XRI._validate_python` validates either `i-name` or `i-number` strings. `xri_type` must be `'i-name'` or `'i-number'`; invalid values raise `AssertionError` with `xri_type must be "i-name" or "i-number"`. Unlike `OpenId`, `XRI.__init__` applies inherited keyword options such as `messages=`. `to_python()` strips whitespace and, with `add_xri=True`, prepends `xri://` if missing.

After removing a leading `xri://`, i-names must start with `=` or `@`; i-numbers may also start with `!`. Missing type marker raises `The type of i-name is not defined; it may be either individual or organizational`. Non-strings raise `The XRI must be a string (not a %(type)s: %(value)r)` using `type=str(type(value))`. i-names reject consecutive `..` or `--` (`Dots and dashes may not be repeated consecutively`), leading digits or punctuation after the marker (`i-names may not start with numbers nor punctuation marks`), underscores, spaces, and unsupported path syntax (`"%(iname)s" is an invalid i-name`). Unicode name characters and `*` community segments are accepted. i-numbers consist of personal/organizational/network markers followed by hexadecimal dot groups and optional `!` subgroups; failures use `"%(inumber)s" is an invalid i-number`.

#### Class: `OpenId`

**Import Path**: primary tested form `from formencode import validators` then `validators.OpenId`; public direct form `from formencode.validators import OpenId`.

```python
class OpenId(FancyValidator):
    def __init__(self, add_schema: bool = False, **kwargs): ...
    def _validate_python(self, value: str, state) -> None: ...
```

Accepts a URL, an XRI i-name, or an XRI i-number, returning the normalized value from the first form that succeeds. Input is stripped before validation. With `add_schema=True`, bare domains gain `http://` and XRIs gain `xri://`; with `False`, those prefixes are not added. Email-like strings such as `wait@busstop.com` are invalid. If all forms fail, `to_python()` and `src.formencode.validators.OpenId._validate_python` raise `Invalid` with `"%(id)s" is not a valid OpenId (it is neither an URL nor an XRI)`. Compatibility note: although `**kwargs` is accepted, this constructor does not apply inherited `FancyValidator` keyword configuration.

### Component: Network address validators

#### Class: `IPAddress`

**Import Path**: compatibility tested form `from src.formencode.validators import IPAddress`; public forms `from formencode import validators` then `validators.IPAddress`, and `from formencode.validators import IPAddress`.

```python
class IPAddress(FancyValidator):
    leading_zeros: bool = False
    def _validate_python(self, value: str, state=None) -> None: ...
```

`src.formencode.validators.IPAddress._validate_python` validates dotted-quad IPv4 addresses and returns the original string through `to_python()` when valid. The class does not enable `strip`, so surrounding whitespace remains part of the first/last octet text; whitespace around an otherwise valid integer can still be accepted by Python integer parsing. Empty, wrongly split, or non-integer values raise `Please enter a valid IP address (a.b.c.d)`. Leading zero octets other than exactly `'0'` raise `The octets must not have leading zeros` unless `leading_zeros=True`; in that mode leading zeros are stripped before range checking, so `1.2.3.037` is valid and `1.2.3.0377` fails with `The octets must be within the range of 0-255 (not '377')`. Other out-of-range octets use `The octets must be within the range of 0-255 (not %(octet)r)`.

#### Classes: `CIDR` and `MACAddress`

`CIDR` extends the IPv4 rules to accept either `a.b.c.d` or `a.b.c.d/e`; absent mask means 32. Mask bits must be integers in `8..32`, otherwise `The network size (bits) must be within the range of 8-32 (not %(bits)r)`. Its format error is `Please enter a valid IP address (a.b.c.d) or IP network (a.b.c.d/e)`.

`MACAddress` strips surrounding whitespace, removes colons, lowercases the value, requires exactly 12 hexadecimal characters, and returns the compact form by default. With `add_colons=True`, it returns `aa:bb:cc:dd:ee:ff` style. Errors are `A MAC address must contain 12 digits and A-F; the value you gave has %(length)s characters` and `MAC addresses may only contain 0-9 and A-F (and optionally :), not %(char)r`.

### Component: Uploaded file field values

`FieldStorageUploadConverter` is the file-input adapter used by schema-building for `<input type="file">`. For `cgi.FieldStorage` values with a truthy `filename`, it returns the object unchanged. A `FieldStorage` without a filename is considered empty by `is_empty()`; with normal optional-field settings this becomes `None`, and with required settings it follows the inherited empty-value error path. Non-`FieldStorage` values pass through unchanged unless they are empty under the shared `FancyValidator` rules.

## Nested variable decoding

This ability turns flat form/request parameter mappings into nested `dict` and `list` structures using dotted dictionary segments and indexed list segments, and can flatten those structures back to field-name strings. The public functions live in `formencode.variabledecode`; the `NestedVariables` validator integrates the same default decoding/encoding behavior with FormEncode’s normal `FancyValidator` lifecycle.

### Component: Public imports and module surface

The canonical public import for the function APIs is:

```python
from formencode.variabledecode import variable_decode, variable_encode, NestedVariables
```

`NestedVariables` is also re-exported by the package root and must support:

```python
from formencode import NestedVariables
```

The source-qualified names for this ability are `src.formencode.variabledecode.variable_decode`, `src.formencode.variabledecode.variable_encode`, and `src.formencode.variabledecode.NestedVariables`.

### Component: Flat-to-nested decoding

#### Function: `formencode.variabledecode.variable_decode` (`src.formencode.variabledecode.variable_decode`)

**Import Path**: `from formencode.variabledecode import variable_decode`

**Signature:**
```python
def variable_decode(d: dict, dict_char: str = '.', list_char: str = '-') -> dict: ...
```

**Parameters:**
- `d`: a mapping whose keys are flat field-name strings and whose values are leaf values.
- `dict_char`: separator for nested dictionary segments; default `'.'`.
- `list_char`: separator for indexed list markers; default `'-'`.

**Returns:** a nested structure made from `dict`, `list`, and original leaf values.

**Raises:** non-integer repetition-count values raise the underlying `ValueError` from integer conversion. Other invalid input shapes are not wrapped in `Invalid`.

**Notes (Logic & Behavior):**
- Each flat key is first split on `dict_char`.
- Within a segment, list parsing uses the first `list_char` only. A segment becomes a list marker only when the suffix after that first separator is all digits. For example, with defaults, `a-0` contributes to list `a`, while `a-a` and `a-1-2` remain ordinary key names.
- List indexes are ordering keys, not preserved sparse positions. `{'a-1': 'b'}` decodes to `{'a': ['b']}`, not a list with an empty first slot.
- If a key ending in literal `--repetitions` is present, its integer value records the minimum resulting list length for that path. Padding is appended with `''` after indexed entries have been compacted and sorted; e.g. `{'a-1': 'b', 'a--repetitions': '3'}` becomes `{'a': ['b', '', '']}`.
- Numeric list entries sort by their integer indexes. If integer-indexed entries and non-integer dictionary entries end up in the same would-be list container, integer entries come first and non-integer keys follow. For example, `{'a-0.good': 'a', 'a.0.bad': 'b', 'a-1.good': 'c'}` decodes to `{'a': [{'good': 'a'}, {'good': 'c'}, {'bad': 'b'}]}`.
- Path-expansion collisions promote scalars to containers rather than discarding data. If one field gives `action='save'` and later fields give `action.option='overwrite'` and `action.confirm='yes'`, the decoded value is `{'action': {None: 'save', 'option': 'overwrite', 'confirm': 'yes'}}`.
- If multiple expanded paths land on an existing final slot, scalars are combined into lists; existing lists receive appended values, and an incoming list is extended into the existing list.
- Custom separators affect both dictionary splitting and list-marker parsing when passed explicitly. For example, with `dict_char='_'` and `list_char=':'`, `{'a:0': 'x', 'a:1': 'y'}` decodes to `{'a': ['x', 'y']}`. The repetition marker remains the literal suffix `--repetitions` regardless of `list_char`.

### Component: Nested-to-flat encoding

#### Function: `formencode.variabledecode.variable_encode` (`src.formencode.variabledecode.variable_encode`)

**Import Path**: `from formencode.variabledecode import variable_encode`

**Signature:**
```python
def variable_encode(
    d,
    prepend: str = '',
    result: dict | None = None,
    add_repetitions: bool = True,
    dict_char: str = '.',
    list_char: str = '-',
) -> dict: ...
```

**Parameters:**
- `d`: nested value to flatten. Only `dict` and `list` are treated as containers by this function.
- `prepend`: current output key prefix; callers normally leave this as `''`.
- `result`: optional dictionary to populate.
- `add_repetitions`: when true, list lengths are emitted using repetition-count fields.
- `dict_char` / `list_char`: separators used when building nested key names and list indexes.

**Returns:** the output dictionary. If `result` is supplied, the same object is mutated in place and returned.

**Notes (Logic & Behavior):**
- Dictionary keys are joined to the current prefix with `dict_char`. A dictionary key of `None` encodes to the current `prepend` unchanged, allowing scalar-plus-subkey collision structures to round-trip.
- List items are encoded using zero-based indexes as `f"{prepend}{list_char}{i}"`.
- With `add_repetitions=True`, every encoded list also emits a length field. For a non-empty prefix the key is `'<prefix>--repetitions'`; for a top-level list the key is `'__repetitions__'`. The value is `str(len(list_value))`.
- Tuples, sets, and other iterables are not list-encoded; they are stored as scalar leaf values.
- A scalar top-level value is encoded under the empty-string key, e.g. `variable_encode('x') == {'': 'x'}`.
- Examples: `{'a': ['a', 'b', 'c']}` encodes to `{'a--repetitions': '3', 'a-0': 'a', 'a-1': 'b', 'a-2': 'c'}`; `{'a': {'a': 'a', 'b': 'b', 'c': 'c'}}` encodes to `{'a.a': 'a', 'a.b': 'b', 'a.c': 'c'}`. Dictionary iteration order is not part of the semantic contract; callers compare the resulting mapping by key/value content.
- `variable_encode` is also used by `Invalid.unpack_errors(encode_variables=True, ...)` with `add_repetitions=False`, so key construction, custom separators, and `None` key handling must remain compatible with flattened error dictionaries.

### Component: Validator integration

#### Class: `formencode.variabledecode.NestedVariables` (`src.formencode.variabledecode.NestedVariables`)

**Import Paths**:
- Canonical: `from formencode.variabledecode import NestedVariables`
- Package re-export: `from formencode import NestedVariables`

**Signature:**
```python
class NestedVariables(FancyValidator):
    def _convert_to_python(self, value, state): ...
    def _convert_from_python(self, value, state): ...
    def empty_value(self, value): ...
```

**Behavior:**
- Subclasses `FancyValidator` and inherits its constructor and public `to_python` / `from_python` methods.
- For non-empty input, `_convert_to_python(value, state)` returns `variable_decode(value)` using default separators only.
- For non-empty Python values, `_convert_from_python(value, state)` returns `variable_encode(value)` using default separators only.
- `empty_value(value)` returns `{}`. Therefore values considered empty by `FancyValidator` (`None`, `''`, `b''`, empty lists/tuples/dicts) return `{}` in either conversion direction without invoking the encode/decode functions.
- The validator does not expose effective separator configuration; passing or setting separator-like attributes does not change the calls above.

`NestedVariables` is most commonly placed in `Schema.pre_validators` so flat request data is decoded before field validators and `ForEach` process nested structures, but it remains a normal validator and may be called directly.

## HTML form filling and inline errors

This ability rewrites existing HTML form fragments so submitted/default values, field-level CSS, and inline validation errors can be merged back into server-rendered markup without using a template-specific form library. The public surface is the `formencode.htmlfill` module, most commonly imported as `from formencode import htmlfill`.

### Component: High-level rendering entry point

#### Function: `src.formencode.htmlfill.render`

**Import Path:** primary tested/public form is `from formencode import htmlfill`, then `htmlfill.render(...)`. The owning module also exposes `formencode.htmlfill.render`.

**Signature:**
```python
def render(
    form: str,
    defaults: dict | None = None,
    errors: dict | str | None = None,
    use_all_keys: bool = False,
    error_formatters: dict | None = None,
    add_attributes: dict | None = None,
    auto_insert_errors: bool = True,
    auto_error_formatter=None,
    text_as_default: bool = False,
    checkbox_checked_if_present: bool = False,
    listener=None,
    encoding: str | None = None,
    error_class: str | None = 'error',
    prefix_error: bool = True,
    force_defaults: bool = True,
    skip_passwords: bool = False,
    data_formencode_form: str | None = None,
    data_formencode_ignore=None,
) -> str: ...
```

**Behavior:**
- `defaults=None` is normalized to `{}`. `errors` may be omitted, a mapping, or a plain string; a plain string is treated as a form-level error under key `None`.
- If `auto_insert_errors=True` and `auto_error_formatter` is not supplied, the built-in default formatter is used for leftover errors. If `auto_insert_errors=False`, no automatic formatter is installed unless one is explicitly passed.
- `render()` constructs a `htmlfill.FillingParser`, calls `feed(form)`, calls `close()`, and returns `p.text()`. It does not use the return value of `close()`.
- The result preserves ordinary source text as much as the parser allows and does not append an extra trailing newline.

**Raises / assertions:**
- Unknown `<input type="...">` values raise `AssertionError` with text such as `I don't know about this kind of <input>: unknown at 1:0`, unless `text_as_default=True`.
- `<form:iferror>` without a `name` raises `AssertionError("Name attribute in <iferror> required at line:offset")`.

### Component: Streaming HTML rewriter

#### Class: `src.formencode.htmlfill.FillingParser`

**Import Path:** primary tested/public form is `from formencode import htmlfill`, then `htmlfill.FillingParser(...)`. The owning module also exposes `formencode.htmlfill.FillingParser`.

**Signature:**
```python
class FillingParser(RewritingParser):
    def __init__(
        self,
        defaults: dict,
        errors: dict | str | None = None,
        use_all_keys: bool = False,
        error_formatters: dict | None = None,
        error_class: str | None = 'error',
        add_attributes: dict | None = None,
        listener=None,
        auto_error_formatter=None,
        text_as_default: bool = False,
        checkbox_checked_if_present: bool = False,
        encoding: str | None = None,
        prefix_error: bool = True,
        force_defaults: bool = True,
        skip_passwords: bool = False,
        data_formencode_form: str | None = None,
        data_formencode_ignore=None,
    ): ...

    def close(self): ...
```

**Direct usage lifecycle:** construct the parser, call `feed(html_text)`, call `src.formencode.htmlfill.FillingParser.close`, then retrieve output with inherited `text()`. Calling `text()` before `close()` follows the `RewritingParser` contract and raises `Exception("You must .close() a parser instance before getting the text from it")`. `close()` finalizes `_text` but returns no HTML string.

**Control rewrite rules:**
- Text-like inputs (`text`, `hidden`, `search`, `tel`, `url`, `email`, `datetime`, `date`, `month`, `week`, `time`, `datetime-local`, `number`, `range`, `color`) get a `value` attribute from `defaults[name]`. If no default exists, `force_defaults=True` writes `value=""`; with `force_defaults=False`, the existing value is preserved. With `text_as_default=True`, otherwise unknown input types follow the same preservation/filling rule.
- Password inputs follow text-input behavior unless `skip_passwords=True`, in which case the tag is left unchanged and no value is filled.
- File and image inputs are rewritten without changing their `value`.
- Submit, reset, and button inputs use `defaults[name] or existing_value`; a falsey default such as `''` does not clear the button label.
- Checkboxes: when the input has a non-empty `value`, it is checked when the default scalar or one item in an iterable default string-compares equal to that value. When the `value` attribute is absent or empty, `checkbox_checked_if_present=True` checks the box if `name in defaults`, even if the stored value is falsey; otherwise the default value’s truthiness controls checking. If not selected, any `checked` attribute is removed. With `force_defaults=False` and no default, an existing checked state is preserved.
- Radios are checked only when the default string-compares equal to the radio `value`. A nonmatching radio has `checked` removed when `force_defaults=True` or when the field name is present in `defaults`; otherwise existing state is preserved.
- Textareas are replaced with escaped default text when the default is truthy or `force_defaults=True`; with `force_defaults=True` and no default, the body becomes empty. With `force_defaults=False` and no/falsey default, the original body is preserved.
- Select options recompute `selected` when `force_defaults=True` or when the select name is present in `defaults`; matching supports scalar defaults and iterable/multi-valued defaults. With `force_defaults=False` and no default for that select, existing selected attributes are preserved. An `<option>` outside a `<select>` raises `AssertionError("<option> outside of <select> at line:offset")`.
- If a control has an error and `error_class` is truthy, that class is appended to any existing `class` attribute. `add_attributes={field: {attr: value}}` sets attributes on matching controls; attribute keys beginning with `+` append to the existing attribute value.
- Mixed-type matching coerces non-strings with `str()`. If string/byte-like types differ, the string side is encoded with `encoding` or the default `'utf8'` before comparison; this affects checkbox, radio, and select matching.

**Custom error tags:**
- `<form:error name="field" format="formatter">` is removed from output and emits formatted error HTML only if `errors.get(field)` is truthy. It marks that field’s error as used even when no text is emitted, so it will not be auto-inserted later.
- If `<form:error>` omits `name`, it uses the surrounding `<form:iferror>` field name. Outside such a block it raises `AssertionError("Name attribute in <form:error> required if not contained in <form:iferror> at line:offset")`.
- `<form:iferror name="field">...</form:iferror>` includes its body only when `errors.get(field)` is truthy. `name="not field"` inverts that truth test. The tag itself is not emitted.

**Automatic errors and final validation:**
- `close()` inserts each leftover error as `<!-- for: <name> -->\n<formatted error>`. The insertion point is a marker written next to processed controls: before the control when `prefix_error=True` and after it when `False`. If no marker exists, insertion falls back to the beginning of the output.
- With `use_all_keys=True`, unused defaults raise `AssertionError("These keys from defaults were not used in the form: ...")`; unused errors raise `AssertionError("These errors were not used in the form: key: message")`.

**Filtering and listener callbacks:**
- `data_formencode_ignore` is a per-start-tag filter: when truthy, any tag carrying `data-formencode-ignore` is left unchanged, regardless of that attribute’s value, and no marker/listener callback is produced for that tag.
- `data_formencode_form` is also evaluated per start tag. A tag carrying `data-formencode-form` with a nonmatching value is left unchanged; matching tags are processed. Current behavior does not reject a tag merely because that attribute is absent.
- If `listener` is supplied, processed `input`, `textarea`, and `select` start tags call `listener.listen_input(parser, tag, attrs)` after the field rewrite logic. This is the callback used by schema extraction.

### Component: Built-in error formatting

When no custom `error_formatters` mapping is supplied, formatter names are resolved from the module’s default formatter dictionary:

- `default`: returns exactly `'<span class="error-message">%s</span><br />\n' % html_quote(error)`.
- `none`: returns the error object/string unchanged.
- `escape`: returns only the HTML-escaped error string.
- `escapenl`: HTML-escapes the error and replaces each `\n` with `<br>\n`.
- `ignore`: returns `''`.

The escaping helper treats objects with `__html__()` as already-safe HTML and inserts that method’s return value without escaping; otherwise strings and `str(error)` are HTML-escaped with quote escaping.

### Component: Raw-HTML error payloads

#### Class: `src.formencode.htmlfill.htmlliteral`

**Import Path:** primary tested/public form is `from formencode import htmlfill`, then `htmlfill.htmlliteral(...)`. The owning module also exposes `formencode.htmlfill.htmlliteral`.

**Signature:**
```python
class htmlliteral:
    def __init__(self, html, text=None): ...
    def __html__(self): ...
    def __str__(self): ...
    def __repr__(self): ...
```

`htmlfill.htmlliteral` wraps an error value whose HTML form should be inserted raw by the built-in formatters while still having a plain-text string form.

- Public attributes: `html` stores the raw HTML payload; `text` stores the plain-text representation.
- If `text` is omitted, a rough plain-text fallback is derived from `html`; it is not a complete HTML-to-text converter.
- `__html__()` returns `html`, which makes the default and escape formatters insert it without escaping.
- `__str__()` returns `text`.
- `__repr__()` includes both the `html` and `text` values in the form `<htmlliteral html=... text=...>`.

For example, an error value `htmlfill.htmlliteral('<test>')` rendered through the default `<form:error>` wrapper produces `<span class="error-message"><test></span><br />\n` rather than escaping `<test>`.

## Schema extraction from HTML forms

This ability derives a `formencode.schema.Schema` from validation hints embedded in HTML form markup. It is implemented as a listener for the HTML filling parser: as relevant controls are parsed, the listener registers field validators on a schema instead of returning rewritten HTML.

### Component: Public schema-builder entry points

**Import Path (primary/canonical):** `from formencode import htmlfill_schemabuilder`

Use the imported module as `htmlfill_schemabuilder.SchemaBuilder` and `htmlfill_schemabuilder.parse_schema`. The submodule path also exists for direct imports, but package-root submodule import is the public form exercised by callers.

#### Class: `src.formencode.htmlfill_schemabuilder.SchemaBuilder`

```python
class SchemaBuilder:
    def __init__(self, validators=default_validators): ...
    def reset(self): ...
    def schema(self): ...
    def listen_input(self, parser, tag, attrs): ...
```

`SchemaBuilder` is the listener object consumed by `htmlfill.FillingParser` and `htmlfill.render(..., listener=...)`.

**Constructor parameters**
- `validators`: mapping from validator-name strings to validator classes. The default registry is built from all names exposed by `formencode.validators`, keyed by each name lowercased, so `form:validate` lookup is case-insensitive after lowercasing the requested name.

**Lifecycle**
- `__init__` stores the validator registry and leaves the current schema unset: `schema()` returns `None` until `reset()` has run.
- `reset()` creates a fresh `formencode.schema.Schema()` and stores it as the current schema.
- The HTML rewriting parser calls `listener.reset()` at the start of each `feed(...)` call, so a reused builder gets a new schema for each parse.
- `src.formencode.htmlfill_schemabuilder.SchemaBuilder.schema(self)` returns the exact current stored `Schema` object, not a copy.

**Field-listening behavior**
`listen_input(parser, tag, attrs)` is called by `FillingParser` for handled `<input>`, `<textarea>`, and `<select>` start tags. It uses the parser’s case-insensitive `get_attr(attrs, name, default=None)` helper to read attributes.

- If the element has no truthy `name`, it is ignored.
- For every named element, the builder starts with `compound.All(validators.Identity())` and finally registers the chain with `self._schema.add_field(name, chain)`. If the same name is registered again, normal schema field assignment applies: the later field validator replaces the previous one.
- Input-type-specific additions are only applied when `tag.lower() == 'input'`:
  - `type="submit"` appends `validators.Bool()`.
  - `type="checkbox"` appends a wrapper that normalizes submitted values to a list: existing lists pass through, tuples become lists, and any other value becomes a one-item list.
  - `type="file"` schedules `validators.FieldStorageUploadConverter()` to be appended after requiredness handling.
  - Unlike `htmlfill` rendering, schema extraction does not default a missing `<input type>` to text; the type attribute is read as a string before lowercasing.
- `form:required` is read as a string, stripped, and lowercased. Accepted true values are `true`, `t`, `yes`, `y`, `on`, `1`; accepted false values are `false`, `f`, `no`, `n`, `off`, `0`. If the attribute is absent, it behaves as false. Any other string raises `ValueError` with the literal message `Not a boolean value: %r (use 'true'/'false')`.
  - When required is true, `validators.NotEmpty(...)` is appended.
  - When required is false, the initial `Identity` validator’s `if_missing` is set to `False`, so a missing field does not become a schema missing-value error.
- `form:message` supplies one replacement message string. When a `NotEmpty` validator is created, the message is applied to every message key of `NotEmpty`. When a `form:validate` validator is created, the message is separately applied to every message key of that selected validator class. It is not applied to the whole `All` chain as a shared message table.
- For file inputs, `validators.FieldStorageUploadConverter()` is appended after the requiredness step.
- `form:validate` appends an additional validator after the built-in/type-specific validators:
  - `form:validate="name"` looks up `name.lower()` in the builder’s validator registry.
  - `form:validate="name:arg"` splits at the first colon only; the substring after that colon is passed as one positional string argument to the validator constructor. There is no multi-argument parsing.
  - Unknown validator names raise `ValueError("Invalid validation type: %r" % lowered_name)`.

The resulting chain order is therefore: `Identity`, optional submit/checkbox conversion, requiredness (`NotEmpty` or `Identity.if_missing = False`), optional file upload conversion, then optional `form:validate` validator. Textarea and select elements may still become schema fields when named, but they receive only the generic requiredness and `form:validate` handling.

### Component: One-shot extraction

#### Function: `src.formencode.htmlfill_schemabuilder.parse_schema`

**Import Path (primary/canonical):** `from formencode import htmlfill_schemabuilder` and call `htmlfill_schemabuilder.parse_schema(...)`

```python
def parse_schema(form): ...
```

**Parameters**
- `form`: HTML text to parse.

**Returns**
- The `formencode.schema.Schema` instance built by a fresh `SchemaBuilder` after the HTML parser has been fed and closed.

**Behavior**
- Constructs a fresh `SchemaBuilder` listener.
- Parses the supplied HTML through `htmlfill.FillingParser(defaults={}, listener=listener)`.
- Calls `feed(form)` and `close()` before returning `listener.schema()`.
- Returns only the extracted schema; it does not return rendered or rewritten HTML.
- Exceptions from HTML filling and schema-building rules propagate, including unknown input-type assertions from `htmlfill`, invalid `form:required` `ValueError`s, and unknown `form:validate` `ValueError`s.

### Component: Recognized markup conventions and limits

Supported extraction hints are intentionally narrow:

- `form:required="..."` controls whether `NotEmpty` is appended or missing input defaults to `False`.
- `form:message="..."` customizes messages on generated `NotEmpty` and selected validators.
- `form:validate="validator"` or `form:validate="validator:single_argument"` appends a validator from the lowercased `formencode.validators` registry.
- Special `<input>` types handled for schema extraction are `submit`, `checkbox`, and `file`; other input types are not given additional validators by the builder itself.

The extractor does not infer a complete form model, does not validate submitted data by itself, and does not insert error markup; it only builds the `Schema` that other FormEncode validation APIs can use.

## HTML generation and form renaming

This ability covers two HTML-oriented utilities: constructing escaped ElementTree-backed markup with a small tag factory, and rewriting existing form markup so control names can be transformed while most source text is preserved.

### Component: Programmatic HTML generation

**Import Path**: `from formencode.htmlgen import html` (canonical); `from formencode import htmlgen` for module access. The module exposes the singleton `formencode.htmlgen.html`; `_HTML` is primarily the singleton’s type, and `Element` is available as `formencode.htmlgen.Element`. Source-owner names: `src.formencode.htmlgen._HTML`, `src.formencode.htmlgen.Element`.

#### Singleton/type: `src.formencode.htmlgen._HTML`

```python
class _HTML:
    def __getattr__(self, attr): ...
    def __call__(self, *args): ...
    def quote(self, arg): ...
    def str(self, arg, encoding=None): ...
```

- Attribute access creates an `Element` builder. Names are lowercased; a trailing `_` is removed; `__` is converted to `:`. Names starting with `_` raise `AttributeError`.
- `html.comment` creates a comment element builder; `str(html.comment('test'))` serializes as an HTML comment such as `<!--test-->`, and chained content appends to the comment text.
- Calling `html(*args)` returns a list-like fragment whose string form concatenates nested content through `html.str`.
- `src.formencode.htmlgen._HTML.quote(arg)` returns `''` for `None` and otherwise HTML-escapes a string with quote escaping enabled; for example `html.quote('<hey>!') == '&lt;hey&gt;!'`.
- `src.formencode.htmlgen._HTML.str(arg, encoding=None)` returns strings unchanged, returns `''` for `None`, recursively concatenates lists/tuples/fragments, and serializes elements with their own `str()`; it does not escape already-built elements.

#### Class: `src.formencode.htmlgen.Element`

```python
class Element(...):
    def __call__(self, *args, **kw): ...
    def __str__(self): ...
```

`Element` is an ElementTree element with a callable builder API. Each call returns a new element based on the current one, preserving existing attributes, text, and children, then applying additional content and attributes. This supports both `html.a(href='test')('hey there')` and `html.a('hey there')(href='test')`.

Behavioral contract:
- Positional arguments become content; nested lists/tuples are flattened. Non-element content becomes text or child tail text and is escaped during ElementTree serialization. Element arguments are inserted as markup.
- The special keyword `c=` supplies content instead of positional arguments. Supplying both raises `ValueError("You may either provide positional arguments or a 'c' keyword argument, but not both")`.
- Keyword attributes with value `None` are omitted. Attribute names ending in `_` lose that suffix; names containing `__` are rewritten with `:`.
- Empty elements use ElementTree’s self-closing output, e.g. `str(html.b(class_=' ')(None)) == '<b class=" " />'`.
- `__str__()` serializes as UTF-8 text, so `str(html.b('<hey>')) == '<b>&lt;hey&gt;</b>'` and nested composition such as `html.b('Hey ', html.i('you'), '!')` yields `<b>Hey <i>you</i>!</b>`.

### Component: Rewriting parser infrastructure

**Import Path**: `from formencode.rewritingparser import RewritingParser` for consumers that subclass the parser. Source-owner name: `src.formencode.rewritingparser.RewritingParser`.

```python
class RewritingParser(HTMLParser):
    def feed(self, data): ...
    def text(self): ...
```

`src.formencode.rewritingparser.RewritingParser` is the shared base for source-preserving HTML rewriters such as form filling and renaming. Construction initializes an output buffer and uses `HTMLParser(..., convert_charrefs=False)` so entity and character references are handled explicitly.

- `src.formencode.rewritingparser.RewritingParser.feed(data)` records the original source, line splits, current source position `(1, 0)`, and whether the input is a `str`; if a listener is attached, its `reset()` is called before parsing.
- `src.formencode.rewritingparser.RewritingParser.text()` returns the finalized `_text`. Calling it before a subclass has finalized parsing raises `Exception("You must .close() a parser instance before getting the text from it")`.
- Attribute helpers used by subclasses compare attribute names case-insensitively. Getting a missing attribute returns the supplied default; setting updates the first matching attribute or appends a new one; deleting removes the first match.
- Rewritten tags render attributes as `name="escaped value"`, omit attributes whose names start with `form:`, and use XHTML-style ` />` syntax when a subclass writes a start/end tag. Mixed string/byte output during finalization may surface a `UnicodeDecodeError`; callers should pass form text and replacement values consistently as strings.

### Component: Form field renaming

**Import Path**: `from formencode.htmlrename import rename, add_prefix` (canonical). `RenamingParser` is also importable from `formencode.htmlrename` for subclass-style use. Source-owner names: `src.formencode.htmlrename.rename`, `src.formencode.htmlrename.add_prefix`, `src.formencode.htmlrename.RenamingParser`.

#### Function: `src.formencode.htmlrename.rename`

```python
def rename(form, rename_func): ...
```

Parses the HTML string `form`, rewrites targeted form-control names, and returns the rewritten HTML string. `rename_func` is called as `rename_func(current_name)` for each targeted `<input>`, `<textarea>`, and `<select>` start tag; when a targeted tag has no `name` attribute, the current name is `''` and the returned value is written as a `name` attribute. Other tags and ordinary text are preserved by the underlying rewriting parser. Attribute output is normalized and quoted, so source such as `rows=2` may become `rows="2"`.

#### Function: `src.formencode.htmlrename.add_prefix`

```python
def add_prefix(form, prefix, dotted=False): ...
```

Convenience wrapper around `rename()` that prefixes every targeted control name and returns the rewritten HTML string.

- With `dotted=False`, the new name is `prefix + field_name`.
- With `dotted=True`, a non-empty field name becomes `prefix + '.' + field_name`; an empty field name becomes exactly `prefix`.
- For example, prefixing an empty-name textarea with `prefix='street', dotted=True` produces `name="street"`, while prefixing `a_name` with `prefix='test', dotted=True` produces `name="test.a_name"`.

#### Class: `src.formencode.htmlrename.RenamingParser`

`RenamingParser` is the parser behind `rename()`. It specializes `RewritingParser` by intercepting start tags and self-closing tags for `input`, `textarea`, and `select`, applying the configured renaming function, and finalizing output so `text()` becomes available after `close()`.

### Component: XML-aware output comparison

**Import Paths**: `import formencode.doctest_xml_compare as dxml`; `from formencode.doctest_xml_compare import xml_compare`; `from formencode import doctest_xml_compare`. Source-owner name: `src.formencode.doctest_xml_compare.xml_compare`.

The module exposes `ET` as `xml.etree.ElementTree` and `XMLParseError = ET.ParseError`, so callers can use `dxml.ET.XML(...)` and related ElementTree helpers.

#### Function: `src.formencode.doctest_xml_compare.xml_compare`

```python
def xml_compare(x1, x2, reporter=None): ...
```

Recursively compares two ElementTree elements and returns `True` only when tag name, attributes, text, tail text, child count, and child order match under the module’s text-comparison rules. It short-circuits on the first mismatch and returns `False`.

If `reporter` is supplied, it is called with a human-readable description of the first mismatch, including tag differences, attribute differences, text or tail differences, child-count differences, and the parent child position for nested mismatches. Text comparison treats `None` and empty text as equivalent, strips surrounding whitespace before comparing, and treats either side equal to `'*'` as a wildcard.

## Localization and runtime context support

This ability provides two runtime services used around validation: a gettext-backed fallback translator for validation messages, and a thread-local dynamic context object for scoped application state. Translation is configured at the API module level and consumed by `Validator.message()`, while context values are layered and restored through explicit restore handles.

### Component: Gettext-backed validation message localization

**Import Path:** `from formencode.api import set_stdtranslation`
**Also supported:** after `import formencode`, call `formencode.api.set_stdtranslation(...)`.

#### Function: `src.formencode.api.set_stdtranslation`

**Signature:**
```python
def set_stdtranslation(domain="FormEncode", languages=None, localedir=get_localedir()) -> None: ...
```

**Parameters:**
- `domain`: gettext catalog domain. Default is exactly `"FormEncode"`.
- `languages`: optional language preference sequence passed to gettext, such as `['de']` or `['pt_BR']`.
- `localedir`: directory containing catalogs. The default value is the result of `get_localedir()` evaluated when the function is defined/imported.

**Behavior:**
- Installs the fallback translator used by subsequent `Validator.message()` calls when neither `state._` nor an enabled `builtins._` provides translation.
- Missing catalogs do not raise; untranslated strings fall back to their original English text.
- Calling `set_stdtranslation()` with no arguments restores the default FormEncode translation configuration.
- This function affects later validation errors, for example the `NotEmpty` / empty-value message whose source text is `"Please enter a value"`.

**Translator precedence used by validation messages:**
1. If the supplied validation `state` has a callable `_`, it is used first.
2. Otherwise, when the validator’s `use_builtins_gettext` is true, callable `builtins._` is used.
3. Otherwise, or if the selected translator is not callable, the fallback installed by `src.formencode.api.set_stdtranslation` is used.

For the bundled catalogs, translating `"Please enter a value"` with these language codes yields: `de` → `"Bitte einen Wert eingeben"`, `es` → `"Por favor introduzca un valor"`, `pt_BR` → `"Por favor digite um valor"`, `zh_TW` → `"請輸入值"`, `sk` → `"Zadajte hodnotu, prosím"`, `ru` → `"Необходимо ввести значение"`, `sl` → `"Prosim, izpolnite polje"`, `pt_PT` → `"Por favor insira um valor"`, `fr` → `"Saisissez une valeur"`, `nl` → `"Voer een waarde in"`, `pl` → `"Proszę podać wartość"`, `el` → `"Παρακαλούμε εισάγετε μια τιμή"`, `zh_CN` → `"请输入一个值"`, `cs` → `"Prosím zadejte hodnotu"`, `fi` → `"Anna arvo"`, `nb_NO` → `"Venligst fyll inn en verdi"`, `it` → `"Inserire un dato"`, `et` → `"Palun sisestada väärtus"`, `lt` → `"Prašome įvesti reikšmę"`, `ja` → `"入力してください"`, and `tr` → `"Lütfen bir değer giriniz"`.

### Component: Thread-local dynamic runtime context

**Import Path:** `from formencode.context import Context, ContextRestoreError`

#### Class: `src.formencode.context.Context`

**Signature:**
```python
class Context:
    def __init__(self, default=NoDefault): ...
```

`Context` is a per-instance, per-thread namespace with stack-like scoped overrides. Each `Context` instance owns independent thread-local storage; values set on one context never appear on another, and values in one thread are not a communication mechanism for another thread.

**Attribute lookup and assignment:**
- Attribute lookup searches the most recently pushed scope first, then older scopes/defaults.
- If a non-underscore name is absent and the constructor was given `default`, that default value is returned for any missing name.
- If no constructor default exists, missing non-underscore attributes raise:
  `AttributeError("The attribute %s has not been set on %r" % (attr, self))`.
- Attribute names beginning with `_` are never resolved through context values; lookup through `__getattr__` raises plain `AttributeError`.
- Direct assignment is forbidden. `context.foo = value` raises exactly:
  `AttributeError("You can only set attributes on context objects with the .set() method")`.

**Representation:**
- With no initialized state stack, `repr(context)` has the form `"<Context <id> (empty)>"`.
- With visible values, it has the form `"<Context <id> key=value ...>"`; keys are shown sorted, values use `repr()`, and long value representations are abbreviated.

#### Method: `src.formencode.context.Context.set`

**Signature:**
```python
def set(self, **kw) -> RestoreState: ...
```

Pushes a new scoped mapping of the supplied keyword values and returns a restore handle. Nested calls are allowed; the most recent active scope shadows older values until restored. The returned handle is an instance of `src.formencode.context.RestoreState`, but `RestoreState` is part of this API as the return type of `Context.set()` rather than a required standalone import surface.

#### Method: `src.formencode.context.Context.set_default`

**Signature:**
```python
def set_default(self, **kw) -> None: ...
```

Adds or updates named defaults in the base scope without pushing a new scope. Defaults are used only for their specific names; this is distinct from the constructor-wide `default` value. Updating a default does not change the currently visible value for a key shadowed by an active `set()` scope; the new default becomes visible after that scope is restored.

#### Exception: `ContextRestoreError`

`ContextRestoreError` is exported from `formencode.context` and is raised when a restore operation cannot match the current active scope for that same context.

### Component: Restore handle contract

#### Class: `src.formencode.context.RestoreState`

`RestoreState` represents one reversible `Context.set()` operation. It supports explicit restoration and context-manager usage.

**Methods:**
```python
def restore(self) -> None: ...
def __enter__(self) -> Context: ...
def __exit__(self, exc_type, exc_value, exc_tb) -> None: ...
```

**`src.formencode.context.RestoreState.restore` behavior:**
- Restores only the most recent active `set()` for its owning `Context`; restoration must be LIFO.
- After a successful restore, calling `restore()` again on the same handle is a no-op.
- If no context stack has ever been initialized for the handle’s context, raises `ContextRestoreError` with:
  `"Tried to restore context %r (to state ID %s) but no variables have been set in context"`.
- If only the base/default scope remains, raises `ContextRestoreError` with:
  `"Out of order restoration of context %r (to state ID %s); the stack state is empty"`.
- If another newer state is still active, raises `ContextRestoreError` with:
  `"Out of order restoration of context %r (to state ID %s) when last state is %s"`.

**Context-manager behavior:**
- `with context.set(name=value) as active_context:` binds `active_context` to the underlying `Context`, not to the restore handle.
- Exiting the `with` block calls `restore()` automatically.

Cross-feature note: message translation itself is performed by `Validator.message()` in the validator framework; this section documents the runtime fallback configured by `src.formencode.api.set_stdtranslation` and the scoped-state utility supplied by `src.formencode.context.Context` / `src.formencode.context.Context.set` / `src.formencode.context.Context.set_default`.

## Country-specific validation helpers

`formencode.national` provides country- and locale-aware validators for postal codes, ISO country/language names, US state codes, and phone numbers. These validators use the same `FancyValidator` lifecycle and singleton-style class dispatch as the rest of FormEncode, so documented classes may be used either as instances or, where no constructor arguments are needed, directly as validator classes.

### Component: Module import surface and compatibility aliases

**Primary import forms:**
- `from formencode import national` exposes the module as `formencode.national`; the top-level package includes `national` in `formencode.__all__`.
- Public symbols may also be imported by name, e.g. `from formencode.national import CountryValidator, USPostalCode, PostalCodeInCountryFormat`.

`formencode.national.validators()` returns the names of every class object currently in the module globals that is a subclass of `FancyValidator`. This includes imported validator classes such as `FancyValidator`, `Any`, and `Regex`, not only classes defined in the module. `formencode.national.__all__` is `['Invalid'] + validators()`, so wildcard imports follow that class-scan result; factory functions such as `USPostalCode` are public named imports but are not included by this `__all__` rule.

Deprecated compatibility constructors remain in `formencode.validators` under their historical names:

```python
def StateProvince(*kw, **kwargs): ...
def PhoneNumber(*kw, **kwargs): ...
def IPhoneNumberValidator(*kw, **kwargs): ...
def PostalCode(*kw, **kwargs): ...
```

**Import Path:** `from formencode.validators import StateProvince, PhoneNumber, IPhoneNumberValidator, PostalCode`

Each emits a `DeprecationWarning` whose text is `please use formencode.national.<Target> is deprecated`, then returns the corresponding `formencode.national` validator: `USStateProvince`, `USPhoneNumber`, `InternationalPhoneNumber`, or `USPostalCode` respectively.

### Component: Postal-code validators

**Import Path:** `from formencode.national import DelimitedDigitsPostalCode, USPostalCode, GermanPostalCode, FourDigitsPostalCode, PolishPostalCode`

```python
class DelimitedDigitsPostalCode(Regex):
    def __init__(self, partition_lengths, delimiter=None, strict=False, *args, **kw): ...

def USPostalCode(*args, **kw): ...
def GermanPostalCode(*args, **kw): ...
def FourDigitsPostalCode(*args, **kw): ...
def PolishPostalCode(*args, **kw): ...
```

`DelimitedDigitsPostalCode` validates a fixed number of digits and returns them regrouped with the configured delimiter. `partition_lengths` may be an integer or a sequence of group lengths; a falsey `delimiter` becomes `''`. It strips surrounding whitespace before validation. In non-strict mode it may extract the first required number of digits from a larger string, ignoring non-digits around and between them. In strict mode the pattern is anchored so the input may contain only the exact required number of digits plus non-digit separators/padding. Failures raise `Invalid` with `Please enter a zip code (%(format)s)`, where formats include `5 digits`, `nn-nnn`, and `nnn-nnn-n`.

Factory helpers forward `*args` and `**kw` (including `strict=True`) into the underlying digit validator(s):
- `USPostalCode()` accepts either 5-digit ZIP or ZIP+4 and returns `55555` or `55555-5555`.
- `GermanPostalCode()` returns a 5-digit validator.
- `FourDigitsPostalCode()` returns a 4-digit validator.
- `PolishPostalCode()` returns a `2-3` digit grouping such as `34-343`.

**Import Path:** `from formencode.national import ArgentinianPostalCode, CanadianPostalCode, DutchPostalCode, UKPostalCode`

These `Regex`-based postal validators normalize successful input and raise `Invalid` with their class-specific postal-code message on mismatch:
- `ArgentinianPostalCode` accepts `LnnnnLLL`, allows spaces between parts, and returns compact uppercase such as `C1070AAM`; error format is `LnnnnLLL`.
- `CanadianPostalCode` accepts `LnL nLn` with an optional middle space and returns uppercase with one space, e.g. `V3H 1Z7`; error format is `LnL nLn`.
- `DutchPostalCode` accepts `nnnnLL` with an optional middle space and returns compact uppercase such as `1011PN`; error format is `nnnnLL`.
- `UKPostalCode` accepts BS 7666-style postcodes, uppercases them, and inserts one space before the final three characters; `BFPO...` values preserve BFPO spacing. Its error is `Please enter a valid postal code (for format see BS 7666)`.

### Component: Country-aware postal validation for mappings

**Import Path:** `from formencode.national import PostalCodeInCountryFormat`

```python
class PostalCodeInCountryFormat(FancyValidator):
    country_field = 'country'
    zip_field = 'zip'
    __unpackargs__ = ('country_field', 'zip_field')
```

`PostalCodeInCountryFormat` validates a mapping containing a country code and postal-code field. Positional constructor arguments override the field names. Supported country codes include `AR`, `AT`, `BE`, `BG`, `CA`, `CH`, `CL`, `CN`, `CR`, `CY`, `DE`, `DK`, `DO`, `ES`, `FI`, `FO`, `FR`, `GB`, `GF`, `GR`, `HN`, `HT`, `HU`, `IS`, `IT`, `JP`, `KR`, `LI`, `LU`, `MC`, `NI`, `NL`, `NO`, `PL`, `PT`, `PY`, `RO`, `SE`, `SG`, `SM`, `US`, `UA`, `UY`, and `VA`.

When the country code is supported, the corresponding postal validator is applied and the original mapping is mutated in place: the postal field is replaced with its normalized value and all other keys are left unchanged. Unsupported country codes do not raise and leave the mapping untouched. If postal validation fails, it raises `Invalid` with top-level message `Given postal code does not match the country's format.` and `error_dict` containing the underlying postal-field message under the postal field plus the same top-level message under the country field.

### Component: Country and language ISO lookup validators

**Import Path:** `from formencode.national import CountryValidator, LanguageValidator`

```python
class CountryValidator(FancyValidator): ...
class LanguageValidator(FancyValidator): ...
```

`CountryValidator` converts country names to ISO 3166 alpha-2 codes and converts codes back to display names. `key_ok = True`: if input already resolves as a country code, `to_python()` returns the uppercased code. Name matching is case-insensitive and includes additional accepted names such as `USA`, `U.S.A`, `Britain`, `Great Britain`, and `Cote de Ivoire`. Invalid names raise `Invalid` with `That country is not listed in ISO 3166`. `from_python()` uppercases the supplied code before lookup; it returns the display name when found and returns the original value only when the lookup backend signals a missing code with `KeyError`.

`LanguageValidator` converts language names to ISO 639 alpha-2 codes and converts codes back to language names. `key_ok = True`, but the accepted-code path returns the original input string exactly as supplied, not a lowercased normalization. Name matching is case-insensitive. Invalid names raise `Invalid` with `That language is not listed in ISO 639`. `from_python()` lowercases the supplied code before lookup; as with countries, it returns the original value only for a `KeyError` missing-code signal.

Country and language data come from optional metadata providers such as `pycountry` or TurboGears i18n, or an equivalent data source that matches the same observable lookups. If no provider is available, constructing either validator emits a `Warning` with `Please easy_install pycountry or validators handling country names and/or languages will not work.`, and successful conversion is not available without replacement metadata.

### Component: US state and phone helpers

**Import Path:** `from formencode.national import USStateProvince, USPhoneNumber, InternationalPhoneNumber`

```python
class USStateProvince(FancyValidator):
    __unpackargs__ = ('extra_states',)

class USPhoneNumber(FancyValidator): ...

class InternationalPhoneNumber(FancyValidator):
    default_cc = None
```

`USStateProvince` normalizes state-like codes with `str(value).strip().upper()` and validates membership in the built-in two-letter US state list plus `DC`; callers may pass a sequence of `extra_states` positionally to allow additional codes. With default empty handling, `None` and `''` are treated as empty by `FancyValidator` before state validation. Non-empty failures use exact messages: whitespace-only input after stripping -> `Please enter a state code`; wrong length -> `Please enter a state code with TWO letters`; unknown two-letter code -> `That is not a valid state code`.

`USPhoneNumber` validates US numbers with an area code, optional leading `1-`, separators `-`, space, or `.`, and optional `ext.####` style extension. `to_python()` validates and returns the original accepted string unchanged, preserving punctuation and surrounding spacing. `from_python()` validates the same input forms but returns canonical `###-###-####`, appending ` ext.NNNN` when an extension is present. Invalid input raises `Invalid` with `Please enter a number, with area code, in the form ###-###-####, optionally with "ext.####"`.

`InternationalPhoneNumber` normalizes accepted international forms to an ASCII string with no spaces matching `+(countrycode)-(rest)`, where the country code starts with a nonzero digit and the rest contains only digits and hyphens. `default_cc` may be a country-code value or a parameterless callable; when set, local-style numbers beginning with a trunk `0` can be converted by prepending that country code. Accepted transformations include `00` international prefixes becoming `+`, removal of `(0)` trunk markers after an explicit country code, slash/dot/quote-like separator normalization to hyphens, and examples such as `0555/8114100` with `default_cc=49` becoming `+49-555-8114100`. Non-ASCII or unparseable input raises `Invalid` with `Please enter a number, with area code, in the form +##-###-#######.`.

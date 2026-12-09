Implement the Python repository from scratch in `/workspace/python-logfmter` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`logfmter` is a small Python library that brings logfmt-style structured logging to the standard `logging` module. Its main interface is a single `Logfmter` class, implemented as a `logging.Formatter`, so applications can switch their log output to machine-friendly key/value records without rewriting existing log calls or adopting a separate logging framework.

The formatter is designed for drop-in use with normal logging configuration flows such as `basicConfig` and `dictConfig`. It turns ordinary log messages, `extra` fields, and dictionary-based message payloads into logfmt output, while preserving compatibility with first-party and third-party loggers that already emit through the stdlib logging system. The package also supports formatter-level customization for choosing built-in record fields, remapping attribute names, adding templated default fields, filtering unwanted keys, and subclassing the formatter to change value serialization.

Major workflows include:
- **Stdlib logging integration** through `logging.StreamHandler`, `basicConfig`, and `logging.config.dictConfig`.
- **Structured record generation** from plain messages, `extra` data, and nested dictionaries that are flattened into dotted logfmt keys.
- **Output shaping** via configurable keys, record-attribute mappings, timestamp formatting, defaults, and ignored fields.
- **Diagnostic enrichment** by appending exception text and stack information as structured log fields.
- **Extension by subclassing** when applications need custom formatting rules for specific value types.

In practice, users primarily interact with this repository by installing the package and attaching `Logfmter` to their existing Python logging handlers.

## Stdlib logging integration

`logfmter` integrates with Python’s standard `logging` package by providing one formatter class that can be attached to ordinary handlers or created by `logging.config.dictConfig`, so existing `logging` calls can emit logfmt key/value lines without changing call sites.

### Component: Public formatter entry point

#### Class: `logfmter.formatter.Logfmter`

**Import Path**: canonical/tested form: `from logfmter.formatter import Logfmter`; supported package re-export: `from logfmter import Logfmter`; `dictConfig` callable path: `"logfmter.Logfmter"`.

**Signature:**
```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ): ...
```

`Logfmter` is a `logging.Formatter` subclass. Its base formatter is initialized with format string `"%(message)s"` and the provided `datefmt`, preserving standard `LogRecord.getMessage()` behavior, including stdlib `%` interpolation for non-dictionary messages.

**Parameters:**
- `keys`: ordered output field names to try to emit before the message/extras payload. Defaults to `['at']`.
- `mapping`: maps output field names to `LogRecord` attribute names. Defaults to `{'at': 'levelname'}`.
- `datefmt`: passed to the base formatter and used when a selected field resolves to `asctime`.
- `defaults`: optional `{}`-style default templates keyed by attribute/default name.
- `ignored_keys`: optional list of payload fields to suppress; `None` behaves as an empty list.

**Stdlib configuration contract:**
- Handler/basicConfig integration uses normal stdlib objects: instantiate `Logfmter()`, call `handler.setFormatter(...)`, and pass the handler to `logging.basicConfig(handlers=[...])` or other handler-based configuration.
- `logging.config.dictConfig` can instantiate the formatter with a formatter entry containing `"()": "logfmter.Logfmter"`; constructor keyword arguments such as `keys`, `mapping`, `datefmt`, `defaults`, and `ignored_keys` are supplied as sibling keys in that formatter config.
- `logging.config.fileConfig` is not a supported integration mode for this formatter because it cannot pass the required custom formatter initialization arguments.

The public class above corresponds to the repository-internal qualified name `src.logfmter.formatter.Logfmter`; use the `logfmter...` import paths for runtime imports.

### Component: Record-to-line formatting

#### Method: `Logfmter.format`

**Signature:**
```python
def format(self, record: logging.LogRecord) -> str: ...
```

Formats one `logging.LogRecord` into one logfmt string. No repository-specific exception type is raised intentionally; errors from invalid user templates or unusual record values may propagate from normal Python/string formatting.

**Message and merge behavior:**
- If `record.msg` is a `dict`, the message dictionary is treated as structured fields and flattened/normalized before serialization. An empty dict produces no `msg` token and no trailing spaces.
- Otherwise, formatting starts with `{"msg": record.getMessage()}`, so standard logging argument interpolation is resolved before serialization.
- Non-reserved extras from the record are collected with `Logfmter.get_extra(record)` and merged after message-derived params; extras therefore override same-named message fields.
- Requested `keys` are processed before params. For each configured key, the output token name is the configured key, while the value is read from `mapping[key]` when a mapping exists, otherwise from the same-name record attribute/default.
- If the resolved attribute name is already present in the merged params, the configured key token is skipped to avoid duplication. Dict-valued configured attributes are also skipped.
- If `asctime` is requested directly in `keys` or through `mapping` and the record does not already have `asctime`, it is generated using `self.formatTime(record, self.datefmt)`.

**Output ordering:** configured key tokens are emitted first in `self.keys` order, followed by serialized merged params in dictionary iteration order after `ignored_keys` filtering, then `exc_info`, then `stack_info`.

**Filtering and diagnostic fields:**
- `ignored_keys` filtering is applied to the merged params mapping by exact flattened key and by top-level dotted root, so ignoring `foo` removes `foo` and `foo.bar`, while ignoring `foo.bar` removes only that leaf. Configured key tokens are not generally filtered by their output name, except when the same field came through params and was skipped as a duplicate.
- If `record.exc_info` exists, `record.exc_text` is empty, and `"exc_info"` is not ignored, exception text is computed with `formatException`. If `record.exc_text` already exists and `"exc_info"` is not ignored, it is reused and appended as `exc_info=<quoted text>`.
- If `record.stack_info` exists and `"stack_info"` is not ignored, stack text is formatted, stripped of one trailing newline, and appended as `stack_info=<quoted text>`.

This method corresponds to `src.logfmter.formatter.Logfmter.format`.

### Component: Public class-level helper surface

These helpers are class methods on `Logfmter` and are part of the tested formatter surface used by `format(...)` and by callers that need direct serialization utilities.

#### `Logfmter.format_string`

**Signature:**
```python
@classmethod
def format_string(cls, value: str) -> str: ...
```

Returns a logfmt-safe string value. Plain strings are returned unchanged unless quoting is required. Double quotes are added when the value contains a space, `=`, `"`, or ASCII control characters. Embedded `"` is escaped, backslashes are escaped only when the value is quoted, `\n`, `\r`, and `\t` use those short escapes, and other control characters use lowercase `\uXXXX` escapes. The empty string returns `""` as an empty value. This method corresponds to `src.logfmter.formatter.Logfmter.format_string`.

#### `Logfmter.format_value`

**Signature:**
```python
@classmethod
def format_value(cls, value) -> str: ...
```

Serializes Python values for logfmt: `None` becomes an empty value, booleans become lowercase `true` or `false`, `numbers.Number` instances become `str(value)`, and all other objects are converted with `str(...)` and passed through `format_string`. This method corresponds to `src.logfmter.formatter.Logfmter.format_value`.

#### `Logfmter.format_params`

**Signature:**
```python
@classmethod
def format_params(cls, params: dict) -> str: ...
```

Formats a flat mapping as `key=value` tokens joined by single spaces, preserving the mapping’s iteration order and applying `cls.format_value(...)` to each value. An empty mapping returns an empty string. This method corresponds to `src.logfmter.formatter.Logfmter.format_params`.

#### `Logfmter.normalize_key`

**Signature:**
```python
@classmethod
def normalize_key(cls, key: str) -> str: ...
```

Normalizes field names so logging does not fail on malformed logfmt keys: spaces become underscores, literal newlines become the two-character sequence `\\n`, and an empty key becomes `_`. Constructor `keys` and `mapping` output keys are normalized with this rule. This method corresponds to `src.logfmter.formatter.Logfmter.normalize_key`.

#### `Logfmter.get_extra`

**Signature:**
```python
@classmethod
def get_extra(cls, record: logging.LogRecord) -> dict: ...
```

Extracts user extras from `record.__dict__` while excluding the fixed set of stdlib-reserved `LogRecord` attributes such as message, level, source-location, process/thread, exception, and stack fields. Candidate keys are normalized before filtering. Non-dict extras are copied through unchanged; dict-valued extras are flattened under the normalized extra key as their root, for example `foo={"bar": "baz"}` becomes `{"foo.bar": "baz"}`. The returned plain dictionary is the extras mapping merged into `format(...)` params. This method corresponds to `src.logfmter.formatter.Logfmter.get_extra`.

## Logfmt serialization

This ability converts Python values from logging records into logfmt-compatible `key=value` text. The serialization surface is owned by `Logfmter` and is shared by direct helper calls, full `Logfmter.format(...)` output, and subclass overrides.

### Component: Public serialization hooks on `Logfmter`

**Import Path**: `from logfmter import Logfmter` (top-level public export) or `from logfmter.formatter import Logfmter` (module-level path)

#### Class: `logfmter.formatter.Logfmter`

`Logfmter` is a `logging.Formatter` subclass. For logfmt serialization, the relevant public hooks are class methods that format string values, arbitrary scalar values, and whole parameter mappings.

**Signature:**
```python
class Logfmter(logging.Formatter):
    @classmethod
    def format_string(cls, value: str) -> str: ...

    @classmethod
    def format_value(cls, value) -> str: ...

    @classmethod
    def format_params(cls, params: dict) -> str: ...
```

##### `Logfmter.format_string(value: str) -> str`

Serializes a Python string into a logfmt value string.

**Behavior contract:**
- Plain strings are returned unchanged when they contain no characters requiring quoting or escaping.
- Double quotes are added only when required by the original content: a space, `=`, a double quote, any ASCII control character `0x00` through `0x1f`, or `0x7f`.
- A lone backslash does **not** trigger quoting and remains a single backslash in the returned string.
- If quoting is required for another reason, backslashes in the value are doubled before the value is wrapped in double quotes.
- Embedded double quotes are escaped as `\"` and also cause the value to be quoted.
- Control characters are replaced with logfmt-safe escapes: newline as `\n`, carriage return as `\r`, tab as `\t`, and other ASCII control characters plus `0x7f` as lowercase `\uXXXX` escapes such as `\u0000`.
- The empty string returns `""` as the Python return value: it is emitted as an empty value after `=` rather than as quoted text.

**Representative outputs:**
- `Logfmter.format_string("alpha") == "alpha"`
- `Logfmter.format_string(" ") == '" "'`
- `Logfmter.format_string("=") == '"="'`
- `Logfmter.format_string("\n") == '"\\n"'`
- `Logfmter.format_string("\\") == "\\"`
- `Logfmter.format_string("\\ ") == '"\\\\ "'`
- `Logfmter.format_string('\\"') == '"\\\\\\""'`

##### `Logfmter.format_value(value) -> str`

Converts non-key Python values to their logfmt value representation.

**Behavior contract:**
- `None` serializes to the empty string.
- `bool` values are handled before numeric values: `True` becomes `"true"`, and `False` becomes `"false"`.
- Any `numbers.Number` value serializes with `str(value)` and is not quoted by this method.
- All other objects are converted with `str(value)` first, then passed to `cls.format_string(...)`. This includes ordinary strings and arbitrary objects such as exception instances.
- Because dispatch uses `cls.format_string(...)`, subclass overrides of `format_string` participate in fallback value formatting.

##### `Logfmter.format_params(params: dict) -> str`

Formats a flat mapping into a space-separated logfmt fragment.

**Behavior contract:**
- The method is a `@classmethod` and must serialize values with `cls.format_value(value)`, so subclass overrides of `format_value` apply when calling `CustomLogfmter.format_params(...)`.
- Iteration follows `params.items()` order; with normal dictionaries this preserves insertion order.
- Each entry is emitted as `key=value`, and entries are joined with a single space.
- Keys are emitted verbatim. This method does not normalize, quote, or escape keys; callers are responsible for supplying logfmt-safe keys.
- An empty mapping returns the empty string.

**Representative outputs:**
- `Logfmter.format_params({"a": 1}) == "a=1"`
- `Logfmter.format_params({"a": 1, "b": 2}) == "a=1 b=2"`
- `Logfmter.format_params({"a": " "}) == 'a=" "'`

### Component: Serialization as part of full formatter output

The same hooks are used by `Logfmter.format(record)` when it assembles a complete log line.

**Notes (Logic & Behavior):**
- For a non-dictionary `record.msg`, the formatted line includes a `msg` field whose value comes from `record.getMessage()` and then passes through the normal value serialization pipeline. For example, a message value of `"="` with default settings renders as `at=INFO msg="="`.
- For a dictionary `record.msg`, dictionary entries are structured fields rather than a wrapped message; if the dictionary contains `{"msg": "="}`, that `msg` field is serialized with the same value rules and renders as `msg="="` in its normal position.
- Values from structured message payloads, extra fields, configured default fields, exception text, and stack text all use the same string/value escaping rules described above.
- When present and not ignored, `exc_info` and `stack_info` fields are appended after the normal serialized tokens. Their text values are quoted and escaped with `format_string`, so embedded newlines appear as `\n` inside the final token.
- Field selection, key normalization, nested dictionary flattening, duplicate handling, and `ignored_keys` filtering are specified by the surrounding formatter abilities; this section only fixes the value-to-logfmt serialization contract.

Compatibility requires the emitted value syntax to be accepted by standard logfmt parsers and stable under parse/reformat round-tripping for the scalar cases above.

## Record field selection and mapping

`Logfmter` lets callers choose which built-in or record-attached `logging.LogRecord` attributes are emitted as stable leading logfmt fields. This is controlled by an ordered `keys` list, an output-key-to-record-attribute `mapping`, and optional timestamp formatting when a selected field resolves to `asctime`.

### Component: Public formatter interface for field selection

**Import Path**: `from logfmter.formatter import Logfmter`
**Also supported**: `from logfmter import Logfmter`; for `logging.config.dictConfig`, the dotted formatter path is `logfmter.Logfmter`.

#### Class: `logfmter.formatter.Logfmter`

**Signature:**
```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ) -> None: ...

    def format(self, record: logging.LogRecord) -> str: ...
```

**Constructor contract:**
- `keys` is the ordered list of output field names to try to emit before the message/extra payload. The effective default is `['at']`.
- `mapping` maps an output key to the `LogRecord` attribute name that should supply its value. The effective default is `{'at': 'levelname'}`, so the default leading token is `at=<record.levelname>`.
- `datefmt` is passed through to the base logging formatter and is used only when a selected field resolves to `asctime`.
- Omitted or `None` `defaults` behaves like an empty default-template mapping for this ability; omitted or `None` `ignored_keys` behaves like an empty list.
- During initialization, every entry in `keys` is normalized with `Logfmter.normalize_key(...)`. Mapping keys are normalized the same way, but mapping values are used verbatim as record attribute names and must not be normalized.

### Component: Selected-field resolution in `format()`

`format(record)` returns one logfmt line. For field selection, it first builds the structured params payload from the message and non-reserved extras, as described by the structured message/extra extraction behavior, then emits configured `keys` tokens before that payload.

For each configured key, in `self.keys` order:
1. The output token name is the normalized key from `keys`.
2. The source attribute name is `self.mapping[key]` when that mapping exists; otherwise it is the key itself.
3. Duplicate suppression checks the **source attribute name** against the params payload. If that attribute name is already present in params, the configured token is skipped and the params value is emitted later. For mapped keys, this means `mapping={'when': 'asctime'}` checks for `asctime` in params, not `when`.
4. If the record has the source attribute, that record value is used.
5. Otherwise, if the source attribute has a formatter default template, that default may supply the value.
6. If neither a record attribute nor a default is available, the configured key is omitted without raising.
7. If the resolved selected value is a `dict`, the configured token is skipped rather than serializing the dictionary as a fixed field.

Selected key tokens are serialized with the same value formatting rules as other logfmt fields. They are emitted first, in configured `keys` order, followed by the merged message/extra params in their dictionary order. For example, `Logfmter(keys=['at', 'no'], mapping={'at': 'levelname', 'no': 'levelno'})` formats a record with `levelname='INFO'`, `levelno=1`, and message payload `{'a': 1}` as `at=INFO no=1 a=1`.

Direct attributes attached to a `LogRecord` are also collected as extras when they are not reserved logging attributes. Therefore, a record attribute such as `record.attr = 'value'` with `keys=['at', 'attr']` is emitted exactly once: the selected `attr` token is skipped because `attr` is already present in params, and the later params payload emits `attr=value`.

### Component: Timestamp selection through `asctime`

`asctime` is generated only on demand. `format(record)` mutates the supplied `LogRecord` by storing a generated timestamp on `record.asctime` only when all of the following are true:
- the record does not already have an `asctime` attribute; and
- `asctime` is requested either directly in `keys` or indirectly as one of the values in `mapping`.

The timestamp is produced with `logging.Formatter.formatTime(record, datefmt)`, using the formatter’s `datefmt`. If the record already has `asctime`, that existing value is used. If no `datefmt` is supplied, the standard logging timestamp representation is used; because it contains a space, normal logfmt serialization quotes it. If a custom `datefmt` is supplied, that format controls the generated timestamp, and quoting depends only on the resulting value.

A mapped timestamp uses the configured output key while reading from `asctime`; for example, `keys=['when']` with `mapping={'when': 'asctime'}` emits a `when=...` token.

### Component: Key normalization relevant to selection

#### Class method: `Logfmter.normalize_key`

**Signature:**
```python
@classmethod
def normalize_key(cls, key: str) -> str: ...
```

`normalize_key` is part of the selection contract because it is applied to `keys` and to mapping keys during initialization. It replaces spaces with underscores, replaces literal newline characters with the two-character sequence `\\n`, and returns `_` for an empty key. This affects only emitted field names and mapping lookup keys; it does not alter the record attribute names stored as mapping values.

### Component: Boundary with defaults and filtering

Formatter defaults can provide a selected value only after the params payload and real record attributes have been considered. The source attribute name, not necessarily the output key, is the name used to look up a default template. Full default-template behavior is documented separately.

`ignored_keys` filtering is primarily applied to the message/extra params payload and to exception/stack fields. Selected leading tokens are controlled by the `keys`/`mapping` resolution rules above; when a selected non-reserved record attribute also appears in params, duplicate suppression lets the filtered params path determine whether that field remains in the final output.

## Structured message and extra extraction

`logfmter` assembles structured logfmt fields from both the `LogRecord.msg` payload and non-reserved attributes on the same `logging.LogRecord`. Ordinary messages become a `msg` field, while dictionary messages and record extras become named logfmt parameters that share the normal key-normalization, flattening, filtering, and value-formatting pipeline.

### Component: Public formatter entry point

**Import Path**: `from logfmter import Logfmter` or `from logfmter.formatter import Logfmter`

#### Class: `logfmter.formatter.Logfmter`

```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ): ...

    def format(self, record: logging.LogRecord) -> str: ...

    @classmethod
    def get_extra(cls, record: logging.LogRecord) -> dict: ...
```

For this ability, `format(record)` is responsible for choosing the message source, extracting extras from the record, merging those sources, and emitting the resulting fields after any configured leading `keys` such as the default `at=INFO`.

### Component: Message source selection

`Logfmter.format(record)` has two message modes:

- If `record.msg` is a `dict`, the dictionary is consumed as structured data and flattened directly. It must not be converted through `record.getMessage()`, and no synthetic `msg=` field is added unless the dictionary itself contains a `"msg"` key.
- If `record.msg` is not a `dict`, the formatter creates `{"msg": record.getMessage()}`. This preserves standard logging behavior such as `%`-style argument interpolation before the value is serialized.

An empty dictionary message contributes no message parameters. With the default formatter configuration and no other payload fields, it renders as exactly `at=INFO`, with no `msg=` token and no trailing spaces.

Dictionary-valued message entries contribute only flattened leaf fields. For example, a payload equivalent to `{"msg": "alpha", "foo": {"bar": "baz"}}` contributes `msg=alpha foo.bar=baz`; the parent container `foo` is not emitted as a scalar token.

### Component: Extra extraction from `LogRecord` attributes

`Logfmter.get_extra(record)` returns a plain dictionary containing the non-reserved attributes found on `record.__dict__`. Attributes created by `logging(..., extra={...})` and attributes assigned directly to the `LogRecord` are treated the same, because both are just record attributes by the time extraction runs.

Extraction rules:

- Iterate over the record attributes in their existing order.
- Normalize each attribute name first, then compare that normalized name with the formatter’s reserved-name boundary.
- Skip reserved stdlib logging attributes owned by `LogRecord`. The excluded names are: `args`, `asctime`, `created`, `exc_info`, `exc_text`, `filename`, `funcName`, `levelname`, `levelno`, `lineno`, `message`, `module`, `msecs`, `msg`, `name`, `pathname`, `process`, `processName`, `relativeCreated`, `stack_info`, `taskName`, `thread`, and `threadName`.
- Copy non-dict values directly into the returned extras mapping.
- Flatten dict-valued extras under the normalized attribute name and return only leaf fields, not the parent container.

Examples of the returned mapping include `{"value": 1}` for a flat extra and `{"foo.bar": "baz"}` for an extra value shaped like `foo={"bar": "baz"}`. A record containing only normal logging fields returns `{}`.

### Component: Flattening, precedence, and output ordering

A supporting `flatten_dict` routine is used for both dictionary messages and dict-valued extras. It recursively joins nested path segments with `.` and normalizes each segment before it is joined. When a single source contains both a nested path and an explicit dotted key for the same final field, ordinary dictionary iteration/update behavior applies: later entries replace earlier values. Thus a source shaped like `{"foo": {"bar": "baz", "blub": "blah"}, "foo.bar": "XXX"}` yields `foo.bar=XXX foo.blub=blah`.

The observable merge and ordering contract is:

1. Message-derived parameters are built first.
2. `get_extra(record)` is merged afterward.
3. For duplicate flattened keys, extras override values derived from `record.msg`.
4. The merged parameter block preserves dictionary insertion order. Replacing an existing key changes its value but does not move that key’s position; new extra keys are appended after the message-derived keys already present.
5. Configured leading `keys` tokens are emitted before the merged message/extra parameter block. If a configured key resolves to a name already present in the merged parameters, it is skipped there and appears only in the parameter block.
6. Exception and stack fields, when present and not ignored, are appended later by the formatter’s exception/stack handling.

All values from dictionary messages and extras are serialized through the same value-formatting pipeline as ordinary message values, including quoting/escaping strings and rendering booleans as lowercase `true` or `false`.

### Component: Edge-case behavior

- A string message with an extra attribute, such as a record equivalent to `msg="test", a=1`, renders the payload portion as `msg=test a=1` after any leading configured keys.
- A dictionary message like `{"a": 1}` renders `a=1` rather than `msg={...}`.
- Directly assigning `record.attr = "value"` is equivalent to receiving `attr` via the logging `extra` mechanism; with `keys=["at", "attr"]`, it is emitted once as `attr=value`, not duplicated as both a leading key and an extra.
- Dict containers requested through `keys`, such as `keys=["at", "foo"]` when `foo` is a nested dictionary extra or message field, do not force a `foo=...` scalar token; only flattened leaves such as `foo.bar=...` are emitted.
- `ignored_keys` filtering is applied after message/extras assembly to the merged parameter names, so later filtering and conflict handling operate on the flattened keys described above.

## Nested field flattening and key normalization

`Logfmter` makes structured payload keys safe for logfmt by normalizing field names and flattening nested dictionaries from dictionary messages or extra record attributes into dotted keys before serialization.

### Component: Public formatter surface for normalized nested fields

**Import Path**: `from logfmter import Logfmter` (public package export) or `from logfmter.formatter import Logfmter` (module form)

#### Class: `logfmter.formatter.Logfmter`

Relevant constructor and method signatures:
```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ): ...

    @classmethod
    def normalize_key(cls, key: str) -> str: ...

    @classmethod
    def flatten_dict(cls, v: dict, root: str = "") -> dict[str, Any]: ...

    @classmethod
    def get_extra(cls, record: logging.LogRecord) -> dict: ...

    def format(self, record: logging.LogRecord) -> str: ...
```

### Component: Key normalization

#### `Logfmter.normalize_key(key: str) -> str`

Normalizes a single logfmt field name. It returns a string and does not reject malformed field names merely because they contain spaces, newlines, or are empty.

**Behavior contract:**
- Replaces every literal space (`" "`) with an underscore (`"_"`).
- Replaces every literal newline (`"\n"`) with the two-character sequence `"\\n"`.
- Returns `"_"` for an empty string.
- Leaves other characters unchanged, including dots (`.`).

Examples:
- `"first_name"` -> `"first_name"`
- `"first name"` -> `"first_name"`
- `""` -> `"_"`
- `"first\nname"` -> `"first\\nname"`
- `"foo bar.baz"` -> `"foo_bar.baz"`

The constructor applies this normalization to configured `keys` and to the output-key side of `mapping`; mapping values remain record attribute names and are not normalized.

### Component: Nested dictionary flattening

#### `Logfmter.flatten_dict(v: dict, root: str = "") -> dict[str, Any]`

Converts a nested dictionary into a flat dictionary whose path components are joined with dots. Leaf values are preserved without conversion; value serialization happens later when formatting logfmt tokens.

**Parameters:**
- `v`: dictionary to flatten.
- `root`: optional prefix for every emitted key. When non-empty, emitted keys are formed as `root + "." + normalize_key(child_key)`. The `root` value is used as supplied; callers that need it normalized should pass an already-normalized root.

**Returns:**
- A plain dictionary mapping flattened string keys to original leaf values.

**Behavior contract:**
- Each dictionary key encountered while flattening is passed through `normalize_key`; dots inside a key are not separators for normalization and remain in the final key.
- Nested dictionaries are recursively represented by dotted paths such as `foo.bar`.
- Non-dictionary values are emitted as leaves.
- If multiple entries in the same source dictionary produce the same final flattened key, normal insertion/update order applies: the value produced later replaces the earlier value. For example, when a nested `{"foo": {"bar": "baz"}}` entry is followed by an explicit `"foo.bar": "XXX"` entry, the flattened result contains `foo.bar=XXX`.

Examples:
- `{"foo": {"bar": "baz"}}` -> `{"foo.bar": "baz"}`
- `{"first name": {"x": 1}}` -> `{"first_name.x": 1}`
- `flatten_dict({"bar": "baz"}, root="foo")` -> `{"foo.bar": "baz"}`

### Component: Extra extraction as an application of normalization

#### `Logfmter.get_extra(record: logging.LogRecord) -> dict`

Collects non-standard attributes from a `logging.LogRecord` and applies the same key normalization and nested-dictionary flattening rules.

**Behavior contract:**
- Iterates over attributes already present on the record.
- Normalizes the top-level attribute name before deciding whether it is an extra field. This applies to plain extras as well as dictionary-valued extras, so an extra attribute named `"first name"` is exposed as `first_name`.
- Excludes standard `LogRecord` attributes such as message, level, pathname, exception, stack, process, and thread metadata from the returned extras.
- For a dictionary-valued extra, flattens the dictionary under the normalized extra name as the root. For example, a record extra `foo={"bar": "baz", "joe": "smith"}` becomes `{"foo.bar": "baz", "foo.joe": "smith"}`.
- For a non-dictionary extra, returns the normalized key with the original value.

### Component: Formatting with flattened names

#### `Logfmter.format(record: logging.LogRecord) -> str`

`format()` is where flattened message fields and flattened extras become the final logfmt output.

**Flattening and merge contract:**
- If `record.msg` is a dictionary, `format()` starts with `flatten_dict(record.msg)`. A dictionary message does not automatically create a `msg=` token unless the dictionary contains a `"msg"` key.
- If `record.msg` is not a dictionary, `format()` starts with `{"msg": record.getMessage()}`.
- After message parameters are built, `get_extra(record)` is merged into them; extras overwrite same-named message-derived fields.
- Configured fixed/default `keys` are emitted before the parameter block when their resolved record/default value is scalar. If such a resolved value is a dictionary, the container token is skipped rather than emitted as a dict representation; flattened leaves from the message or extras are still emitted.
- `ignored_keys`, when provided, is applied after flattening and after message/extra merging to the flattened parameter names. Ignoring `foo` removes `foo` and `foo.*` parameter fields; ignoring `foo.key1` removes only that flattened field.

Representative outputs with the default `at` mapping include:
- `{"levelname": "INFO", "msg": {"first name": "josh"}}` -> `at=INFO first_name=josh`
- `{"levelname": "INFO", "msg": {"msg": "alpha", "foo": {"bar": "baz"}}}` -> `at=INFO msg=alpha foo.bar=baz`
- A record with string message `"alpha"`, extra `foo={"bar": "baz", "blub": "blah"}`, and extra `"foo.bar"="XXX"` formats with `foo.bar=XXX foo.blub=blah`, because the later explicit extra overwrites the earlier flattened nested value.
- If both a dictionary message and extras provide the same flattened key, the extra value is the one emitted.

## Default and templated fields

`logfmter` can add formatter-level fields to every log line. These fields are controlled by `keys`, optional `mapping`, and optional `defaults`, where defaults are `{}`-style templates rendered against the current `logging.LogRecord` and then serialized like any other logfmt value.

### Component: Public formatter surface for default fields

**Import Path**: `from logfmter import Logfmter` or `from logfmter.formatter import Logfmter`

#### Class: `Logfmter`

**Signature:**
```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ): ...

    def format(self, record: logging.LogRecord) -> str: ...
```

**Parameters relevant to this ability:**
- `keys`: ordered output field names to attempt before the message/extras payload. Defaults to `["at"]`.
- `mapping`: maps a normalized output key to the `LogRecord` attribute/default name used as the value source. Defaults to `{ "at": "levelname" }`.
- `defaults`: optional mapping from resolved attribute/default names to `{}`-style logging format strings. Each template uses placeholders such as `{module}`, `{funcName}`, and `{lineno}` that reference attributes on the current `LogRecord`.
- `ignored_keys`: filters payload parameters after message and extras are merged; configured key/default emission is still governed by the precedence rules below.

**Raises:**
- Template validation follows `logging.Formatter(..., style="{")` semantics. Invalid default template strings may raise `ValueError` during `Logfmter` construction, and templates that reference missing record fields may raise `ValueError` when `format(record)` renders that default.

### Component: Default-field resolution and precedence

`Logfmter.format(record)` emits configured key/default tokens before serialized message/extras params. For each configured output `key` in `self.keys`, it uses this contract:

1. `keys` are normalized during construction with `Logfmter.normalize_key`. `mapping` keys are normalized the same way; mapping values are not normalized.
2. Resolve the source name as `attribute = mapping[key]` when a mapping exists, otherwise `attribute = key`.
3. If `attribute` already exists in the merged params dictionary built from `record.msg` and non-reserved extras, skip this configured/default token. This duplicate-suppression check is against the resolved `attribute` name, not necessarily the emitted output `key`.
4. If the record has `attribute`, use `getattr(record, attribute)`. Existence wins over defaults even when the value is falsey, such as `None`, `""`, `0`, or `False`.
5. Otherwise, if `attribute` exists in `defaults`, render that template against the current record.
6. Otherwise omit the configured key.
7. If the resolved value is a `dict`, omit the configured token rather than serializing the container value.
8. Emit the token as `<output key>=<serialized value>`, where the output key is the normalized key from `keys` and the value goes through normal `Logfmter.format_value(...)` serialization/quoting.

Because defaults are looked up by the resolved `attribute` name, `defaults` keys are not a separately normalized map. For example, with `keys=["func"]`, `defaults` must contain `"func"`; with `keys=["where"]` and `mapping={"where": "func"}`, the same `defaults={"func": "..."}` provides the value while the emitted token is `where=...`.

### Component: Template-default behavior

Default templates use stdlib `{}`-style formatter placeholders against `LogRecord` attributes. A common alias pattern is:

```python
Logfmter(
    keys=["at", "func"],
    defaults={"func": "{module}.{funcName}:{lineno}"},
)
```

With record attributes `levelname="INFO"`, `module="test_formatter"`, `funcName="test_defaults"`, `lineno="324"`, and message `"alpha"`, the formatted output includes:

```text
at=INFO func=test_formatter.test_defaults:324 msg=alpha
```

The same default rendering applies when the message is a structured dictionary, for example `{"msg": "alpha"}`. If the record already has `func="funky"`, the real record attribute is emitted instead of rendering the default template, producing `func=funky`. If a dictionary message or extra field supplies the resolved source name, such as `func`, that payload value suppresses the configured/default token and is emitted through the normal params path.

### Component: Interaction with exception and stack formatting

Rendering a default template must not consume, append, or contaminate the record’s exception or stack state. During template rendering, exception-related state is isolated so a default like `{module}.{funcName}:{lineno}` remains a clean field value even when the record also carries `exc_info` or `stack_info`.

After default rendering, the original record state is restored. The outer formatter can still append the normal `exc_info=...` or `stack_info=...` logfmt fields later, unless those names are suppressed through `ignored_keys`.

## Output filtering and conflict handling

This ability defines how `logfmter` resolves overlapping fields and removes unwanted output when formatter-level keys, message payloads, `LogRecord` extras, defaults, exceptions, and stack data all compete for the same logfmt line.

### Component: Public formatter surface for filtering and conflicts

**Import Path**: `from logfmter import Logfmter` (public package import); `from logfmter.formatter import Logfmter` is also supported by the package layout.

#### Class: `logfmter.formatter.Logfmter`

**Signature:**
```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ): ...

    def format(self, record: logging.LogRecord) -> str: ...

    @classmethod
    def get_extra(cls, record: logging.LogRecord) -> dict: ...
```

**Relevant parameters:**
- `keys`: ordered configured fields attempted before the payload fields. Default is `["at"]`.
- `mapping`: maps configured output keys to source `LogRecord` attribute names. Default maps `at` to `levelname`.
- `defaults`: optional `{name: template}` mapping used only when the resolved source attribute is absent from the record and not already supplied by the payload.
- `ignored_keys`: optional list of payload field names to suppress. `None` means no filtering and is stored equivalently to an empty list, not as a shared mutable default.

### Component: Conflict resolution and duplicate suppression

`Logfmter.format(record)` builds the ordinary payload first, then prepends configured fixed/default tokens when they do not conflict with caller-supplied data.

**Precedence contract:**
1. If `record.msg` is a `dict`, its flattened key/value pairs form the initial payload. Otherwise the payload starts as `{"msg": record.getMessage()}`.
2. Non-reserved extras from `Logfmter.get_extra(record)` are merged into that payload after message processing. Extras replace same-named message fields after flattening; this includes dotted keys. For example, an extra `foo.bar="XXX"` replaces a previously flattened message field `foo.bar=baz`.
3. Each configured key in `keys` is considered in order. The source attribute name is `mapping[key]` when present, otherwise the key itself.
4. Duplicate suppression checks the **resolved source attribute name**, not just the output key. If that source name is already present in the payload, no fixed/default token is emitted for that configured key; the payload value is emitted once in the later payload segment.
5. If no payload conflict exists and the record has the resolved source attribute, the configured token is emitted using the configured output key name.
6. If the record lacks the source attribute but `defaults` contains that source name, the template value is rendered and emitted using the configured output key name.
7. If neither a record attribute nor a default exists, the configured key is omitted.

This makes caller-supplied message and extra fields win over formatter defaults. For example, with `keys=["at", "func"]` and `defaults={"func": "{module}.{funcName}:{lineno}"}`, a record that already has `func="funky"` produces `at=INFO msg=alpha func=funky`, while a record without `func` can produce `at=INFO func=module.function:123 msg=alpha`.

Dictionary values have source-dependent handling: dictionaries in message payloads and extras are flattened into dotted leaf fields, but a dictionary encountered as the resolved value for a configured fixed/default key is not serialized as its own token.

### Component: `ignored_keys` filtering rules

`ignored_keys` filters the merged payload fields and the special exception/stack fields; it is not a global post-processing pass over configured fixed/default tokens that have already been emitted. A configured token such as `at=INFO` can still appear even if `"at"` is listed in `ignored_keys`, unless it was instead supplied through the payload and therefore filtered there.

For payload fields, a field is removed when either its complete flattened name is ignored or its top-level dotted root is ignored:

- `ignored_keys=["foo"]` removes `foo=...` and descendants such as `foo.key1=...` and `foo.key2=...`.
- `ignored_keys=["foo.key1"]` removes only that leaf and keeps siblings such as `foo.key2=...`.
- `ignored_keys=["msg"]` removes the ordinary `msg=...` field while keeping configured fixed tokens and other payload fields.
- `ignored_keys=["attr"]` removes an extra-derived `attr=value` field. If `attr` also appears in `keys`, duplicate suppression prevents a second fixed `attr` token from being emitted, so the field disappears entirely.

Observable examples with default `at` behavior include:
- `keys=["at", "attr"]`, payload `msg=alpha foo=bar attr=value`, and `ignored_keys=["foo"]` -> `at=INFO msg=alpha attr=value`.
- The same inputs with `ignored_keys=["attr"]` -> `at=INFO msg=alpha foo=bar`.
- The same inputs with `ignored_keys=["msg"]` -> `at=INFO foo=bar attr=value`.
- Nested payload `msg=alpha foo.key1=val1 foo.key2=val2` with `ignored_keys=["foo"]` -> `at=INFO msg=alpha`.
- The same nested payload with `ignored_keys=["foo.key1"]` -> `at=INFO msg=alpha foo.key2=val2`.

`ignored_keys` also controls diagnostic appendices: `"exc_info"` suppresses the formatted exception field, and `"stack_info"` suppresses the formatted stack field.

### Component: Extracting extras while protecting reserved record attributes

#### Class method: `Logfmter.get_extra`

**Signature:**
```python
@classmethod
def get_extra(cls, record: logging.LogRecord) -> dict: ...
```

**Returns:** a plain dictionary of non-reserved extra fields ready to merge into the payload.

**Behavior:**
- Iterates over attributes already present on the `logging.LogRecord`.
- Normalizes candidate field names with the formatter’s key-normalization rules before returning them.
- Excludes standard logging-owned record attributes such as `msg`, `message`, `levelname`, `levelno`, `filename`, `funcName`, `exc_info`, and `stack_info` from extracted extras.
- Flattens non-reserved dictionary-valued extras under their parent field, e.g. an extra `foo={"bar": "baz"}` returns `{"foo.bar": "baz"}`.
- A record with no non-reserved extras returns `{}`.

Reserved-name filtering applies only to extras extracted from the `LogRecord`. Dictionary-based `record.msg` payloads are separate structured input and may intentionally contain fields with names that would be reserved as `extra` attributes, such as `filename` or `msg`.

### Component: Final output ordering

`Logfmter.format(record)` returns one string with tokens joined by single spaces in this order:

1. configured fixed/default tokens from `keys`, in `keys` order;
2. filtered payload fields, preserving the payload dictionary’s insertion order after flattening and extra merging;
3. `exc_info=...`, when present and not ignored;
4. `stack_info=...`, when present and not ignored.

Empty segments are skipped, so an empty dictionary message with only the default level field formats as `at=INFO` without trailing spaces.

Default-template rendering must be isolated from exception and stack state: rendering a default field must not consume, duplicate, or append traceback/stack text into that default value. Exception and stack data remain available for their dedicated `exc_info` and `stack_info` fields unless explicitly ignored.

## Exception and stack trace formatting

`logfmter` appends diagnostic traceback and stack text as structured logfmt fields after the normal record fields, message payload, extras, and defaults have been assembled. The public behavior is exposed through `Logfmter.format(record)`, with a small internal formatter helper used only to keep templated defaults isolated from exception/stack side effects.

### Component: Exception and stack fields in `Logfmter.format`

**Import Path**: `from logfmter.formatter import Logfmter`
Alternative public package import: `from logfmter import Logfmter`

#### Method: `Logfmter.format`

**Signature:**
```python
def format(self, record: logging.LogRecord) -> str: ...
```

**Returns:**
- A single logfmt string, with tokens joined by one space and no leading/trailing separator.

**Notes (Logic & Behavior):**
- `exc_info` and `stack_info` are appended after the ordinary formatting pipeline:
  1. configured/default key tokens in `self.keys` order,
  2. the formatted message/extras parameter payload, when non-empty,
  3. `exc_info`, when present and not ignored,
  4. `stack_info`, when present and not ignored.
- Because these fields are added after the normal payload pipeline, an empty dictionary message contributes no `msg=` token. For example, with default keys and only stack data, the shape is `at=INFO stack_info="..."`, not `at=INFO msg=... stack_info="..."` and not a string with extra spaces.

##### `exc_info` emission contract

- The output field name for exception text is exactly `exc_info`.
- If `"exc_info"` is in `ignored_keys`, `Logfmter.format(...)` must neither generate new traceback text from `record.exc_info` nor append an `exc_info=` token.
- Otherwise, if `record.exc_info` is truthy and `record.exc_text` is falsey, `format()` computes traceback text with `self.formatException(record.exc_info)` and stores the resulting string back on `record.exc_text`.
- If `record.exc_text` is already truthy, that existing text is reused and emitted as-is; `formatException(...)` is not called again for that record.
- A truthy `record.exc_text` is enough to append the field when `exc_info` is not ignored, even if the traceback text was populated before this formatter call.
- The emitted token is built from the text with `self.format_string(record.exc_text)`, not through generic `format_value(...)` type dispatch. This means traceback text is treated as a string field: embedded newlines are escaped as `\n`, quotes are escaped, and the value is quoted when required.
- Standard traceback output should therefore contain escaped text such as `Traceback (most recent call last):` and the final exception line, e.g. `Exception: alpha`, inside one quoted logfmt value.

##### `stack_info` emission contract

- The output field name for stack text is exactly `stack_info`.
- If `"stack_info"` is in `ignored_keys`, no `stack_info=` token is appended.
- If `record.stack_info` is truthy and not ignored, `format()` obtains display text with `self.formatStack(record.stack_info)`, strips trailing newline characters from that result with newline-only right stripping, and appends it after any `exc_info` token.
- Like exception text, stack text is serialized with `self.format_string(...)` directly rather than with `format_value(...)`, so it is emitted as one quoted/escaped string field when it contains newlines or other characters requiring quoting.

### Component: Default-template isolation while exceptions/stacks are present

`Logfmter(defaults=...)` renders each default template against the active `logging.LogRecord`. Those templates use `{}`-style record-field interpolation, but their rendering must not absorb traceback or stack output into the default field value.

**Supporting internal symbol:** `src.logfmter.formatter._DefaultFormatter` denotes the private helper role used for default-template rendering; `src.logfmter.formatter._DefaultFormatter.format` denotes its formatting operation in source-qualified references. These names are internal/supporting, not a public import contract for this ability.

**Behavioral contract:**
- Default-template rendering must suppress inherited exception and stack state for the duration of rendering the template value, so defaults such as `{module}.{funcName}:{lineno}` produce only the intended default text.
- After a default value is rendered, the original `record.exc_info`, `record.exc_text`, and `record.stack_info` state must still be available to the outer `Logfmter.format(...)` call.
- This isolation applies before the final exception/stack append phase. For example, a formatter configured with `keys=["at", "func"]` and `defaults={"func": "{module}.{funcName}:{lineno}"}` should produce a clean `func=...` token, then still append the normal `exc_info="..."` or `stack_info="..."` token afterward when those fields are present and not ignored.
- This helper invariant is separate from the main formatter’s visible mutation rule: the outer `Logfmter.format(...)` may populate `record.exc_text` when generating exception output, but default-template rendering itself must not permanently consume or contaminate the record’s exception/stack fields.

## Formatter subclass customization

`logfmter` supports customization by subclassing the public `Logfmter` formatter and overriding its class-level serialization hooks. Subclasses inherit the normal logging integration, field selection, flattening, defaults, and filtering behavior while changing how values are converted into logfmt text.

### Component: Public formatter class and import forms

**Import Path**: `from logfmter.formatter import Logfmter`
**Also supported**: `from logfmter import Logfmter`

#### Class: `logfmter.formatter.Logfmter`

**Signature:**
```python
class Logfmter(logging.Formatter):
    def __init__(
        self,
        keys: List[str] = ["at"],
        mapping: Dict[str, str] = {"at": "levelname"},
        datefmt: Optional[str] = None,
        defaults: Optional[Dict[str, str]] = None,
        ignored_keys: Optional[List[str]] = None,
    ): ...
```

`Logfmter` is the subclass target. The constructor has the same behavior for subclasses as for the base class: configured `keys`, `mapping`, `datefmt`, `defaults`, and `ignored_keys` determine which fields are assembled before serialization.

### Component: Overridable serialization hooks

#### Class method: `Logfmter.format_value`

**Signature:**
```python
@classmethod
def format_value(cls, value) -> str: ...
```

Primary hook for value type conversion. The inherited behavior is:
- `None` serializes as `""`.
- `True` serializes as `"true"`; `False` serializes as `"false"`.
- `numbers.Number` instances serialize with `str(value)`.
- All other values serialize as `cls.format_string(str(value))`.

Overriding this method changes ordinary field-value serialization wherever the formatter routes through `format_value`. A subclass that only wants to customize selected types should handle those cases and delegate the rest to `super().format_value(value)` to preserve the base logfmt escaping rules.

#### Class method: `Logfmter.format_string`

**Signature:**
```python
@classmethod
def format_string(cls, value: str) -> str: ...
```

Hook for string escaping and quoting. The inherited behavior quotes strings containing spaces, `=`, double quotes, or control characters; escapes embedded double quotes; escapes backslashes only when the value is quoted; renders `\n`, `\r`, `\t`, and other control characters safely; and leaves the empty string as `""`.

Overriding `format_string` changes string handling used by the inherited `format_value` fallback and also changes exception and stack payload serialization, which call `format_string` directly.

#### Class method: `Logfmter.format_params`

**Signature:**
```python
@classmethod
def format_params(cls, params: dict) -> str: ...
```

Formats a flat mapping into space-separated `key=value` tokens in the mapping’s iteration order. Each value is serialized with `cls.format_value(value)`, so calling `SomeSubclass.format_params(...)` uses `SomeSubclass.format_value(...)`.

### Component: Subclass dispatch during `format(record)`

#### Instance method: `Logfmter.format`

**Signature:**
```python
def format(self, record: logging.LogRecord) -> str: ...
```

`format()` assembles the same output sources for the base class and subclasses, but serialization is dynamically dispatched through overridable methods:

- Configured key tokens, including values read from `LogRecord` attributes and rendered `defaults` templates, are serialized with `self.format_value(value)`.
- The parameter dictionary built from ordinary messages, dictionary message payloads, flattened nested fields, and non-reserved extras is serialized with `self.format_params(...)`; that in turn uses the subclass’s `format_value`.
- `exc_info` and `stack_info` fields do **not** go through `format_value`. Their text payloads are appended with `self.format_string(...)` directly.

This split matters for custom formatters: overriding only `format_value` affects normal record fields, message fields, dict payload values, extras, and templated defaults, but it does not change exception or stack text formatting. Override `format_string` as well when custom string escaping should apply to exception and stack fields.

### Component: Illustrative subclass pattern

A typical customization overrides just the needed type cases and delegates all other values to the base implementation:

```python
class BooleanWordLogfmter(Logfmter):
    @classmethod
    def format_value(cls, value):
        if isinstance(value, bool):
            return "yes" if value else "no"
        return super().format_value(value)
```

This pattern is illustrative, not an additional repository API. The compatibility contract is that subclasses of `Logfmter` can rely on the routing above when they override `format_value`, `format_string`, or `format_params`.

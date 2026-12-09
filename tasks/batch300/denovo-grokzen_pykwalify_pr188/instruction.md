Implement the Python repository from scratch in `/workspace/pykwalify` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pykwalify` is a Python schema validation library for YAML and JSON data. It lets you describe the expected shape and constraints of configuration files or other structured documents in a Kwalify-style schema, then validate input either from Python code or from the `pykwalify` command-line tool.

At its core, the repository is built around a validation engine that loads source data and one or more schema files, turns schema definitions into normalized rule objects, and walks nested mappings, sequences, and scalar values to report validation errors. The library supports both file-based and in-memory use, which makes it suitable for command-line checks in build or deployment workflows as well as embedding inside Python applications.

Major workflows in `pykwalify` include:
- **Schema-driven validation** of YAML or JSON documents against rules for maps, sequences, and scalar types.
- **Constraint enforcement** for required fields, enums, patterns, ranges, lengths, uniqueness, and specialized scalar formats such as dates, timestamps, URLs, email addresses, and IP addresses.
- **Schema composition** through named partial schemas and `include` references, so larger schemas can be assembled from reusable fragments.
- **Validation extension points** through external Python files and schema `func` callbacks, with optional assertion-based checks for custom logic.
- **CLI execution** via the `pykwalify` console script, including support for multiple schema files, extension loading, strict rule validation, encoding selection, and verbose error reporting.

For most users, the primary interfaces are the `pykwalify` CLI for validating files and the `pykwalify.core.Core` class for programmatic validation inside Python.

## Data and schema loading

Data and schema loading is handled primarily by `pykwalify.core.Core`, with the CLI acting as a thin adapter that collects file paths and options before constructing `Core`. Inputs may come from YAML/JSON files, YAML-parsed file-like objects, or already-materialized Python objects; multiple schema files are combined into one top-level schema before validation.

### Component: Programmatic loading with `Core`

**Import Path**: `from pykwalify.core import Core`

#### Class: `Core`

**Signature:**
```python
class Core:
    def __init__(
        self,
        source_file=None,
        schema_files=None,
        source_data=None,
        schema_data=None,
        extensions=None,
        strict_rule_validation=False,
        fix_ruby_style_regex=False,
        allow_assertions=False,
        file_encoding=None,
        schema_file_obj=None,
        data_file_obj=None,
    ): ...
```

**Accepted input channels and precedence:**
- `data_file_obj` and `schema_file_obj` are read first, if supplied. Their contents are always parsed as YAML text, regardless of any filename or extension associated with the object.
- `source_file` and `schema_files` are then loaded from disk and override values loaded from file-like objects when present.
- `source_data` and `schema_data` are fallback values only when `self.source is None` or `self.schema is None`. Fallback is based on identity with `None`, not general falseyness; values such as `0`, `False`, or `[]` are retained when successfully loaded.
- `schema_files` defaults to `[]` when omitted and must be a `list`; otherwise construction raises `pykwalify.errors.CoreError` with message `schema_files must be of list type`.
- `file_encoding` is passed to `open(..., encoding=file_encoding)` for `source_file` and each schema file.

**Post-construction state:**
On entry to construction, `Core` initializes `self.source = None`, `self.schema = None`, `self.validation_errors = None`, `self.validation_errors_exceptions = None`, `self.root_rule = None`, `self.errors = []`, and stores `self.extensions`, `self.strict_rule_validation`, `self.fix_ruby_style_regex`, and `self.allow_assertions`. If construction succeeds, `self.source` and `self.schema` are non-`None`; `self.root_rule` remains `None` until validation begins. Extension modules are also prepared during construction, and `self.loaded_extensions` exists after extension loading.

**File parsing behavior:**
- `source_file` suffix dispatch:
  - `.json` uses JSON parsing.
  - `.yaml` and `.yml` use YAML parsing.
  - any other suffix raises `CoreError("Unable to load source_file. Unknown file format of specified file path: {path}")`.
- `schema_files` suffix dispatch:
  - `.json` uses JSON parsing.
  - `.yaml` and `.yml` use YAML parsing.
  - any other suffix raises `CoreError("Unable to load file : {0} : Unknown file format. Supported file endings is [.json, .yaml, .yml]")`; the `{0}` placeholder is part of the observable message.
- YAML loading is configured during `Core.__init__` to accept Python-tagged YAML scalar/container values such as `!!python/str`, which allows such values to reach later schema parsing as normal Python objects.

**File-object errors:**
- Exceptions while reading/parsing `data_file_obj` are converted to `CoreError("Unable to load data_file_obj input")`.
- Exceptions while reading/parsing `schema_file_obj` are converted to `CoreError("Unable to load schema_file_obj")`.

**Missing and empty input errors:**
- Missing `source_file` raises `CoreError("Provided source_file do not exists on disk: {path}")`.
- Missing schema-file paths raise `CoreError("Provided source_file do not exists on disk : {path}")`; this message intentionally uses `source_file` wording and includes a space before the colon.
- Empty or malformed JSON is not wrapped by `Core`; the underlying `json.load(...)` `ValueError` propagates.
- A YAML source file that parses to `None` does not get a source-specific parse error; if no fallback source data is provided, construction later raises `CoreError("No source file/data was loaded")`.
- A YAML schema file whose parsed value is falsey raises `CoreError("No data loaded from file : {path}")` during schema-file loading.
- If loading and fallbacks still leave no source or schema, construction raises `CoreError("No source file/data was loaded")` or `CoreError("No schema file/data was loaded")` respectively.

**Loading-time extension hook:**
After schema loading, top-level schema entries from `self.schema.get("extensions", [])` are appended to `self.extensions`. `extensions` defaults to `[]` when omitted and is intended to be a list of file paths; invalid non-list extension containers are rejected with `CoreError("Specified extensions must be a list of file paths")`. Extension files are loaded before `__init__` returns; detailed callback behavior belongs to the custom-extension ability.

**Related method:**
```python
def validate(self, raise_exception=True): ...
```
`validate()` performs rule parsing and validation after loading is complete. It returns `self.source`; after it runs, `self.validation_errors` is a list of rendered validation-error strings and `self.validation_errors_exceptions` contains the corresponding error-entry objects.

### Component: Multi-file schema composition

**Import Path**: `from pykwalify.core import Core`

Passing multiple paths in `schema_files` composes a single schema document from several files.

**Behavior contract:**
- `schema_files` must be a list and is checked before iterating over schema paths.
- Each schema path must exist and must end in `.json`, `.yaml`, or `.yml`.
- Parsed schema documents are merged only at the top level. Duplicate top-level keys across schema files are rejected before merge with `CoreError("Parsed key : {key} : two times in schema files...")`.
- The merged dictionary becomes `Core.schema`; later files may add new top-level keys but may not overwrite earlier ones.

### Component: CLI wiring for file loading

**Import Path**: `from pykwalify import cli`

#### Function: `cli.parse_cli`

**Signature:**
```python
def parse_cli(): ...
```

Parses command-line arguments with `docopt`, initializes logging, and returns the argument mapping. The CLI shape is:
```text
pykwalify -d FILE -s FILE ... [-e FILE ...]
          [--strict-rule-validation] [--fix-ruby-style-regex]
          [--allow-assertions] [--encoding ENCODING] [-v ...] [-q]
```

Important returned keys include `"--data-file"` as a single path string, `"--schema-file"` as a list of paths, `"--extension"` as a list of extension paths, `"--encoding"`, `"--strict-rule-validation"`, `"--fix-ruby-style-regex"`, `"--allow-assertions"`, `"--quiet"`, and `"--verbose"`. Logging is initialized with `pykwalify.init_logging(1 if args["--quiet"] else args["--verbose"])`, so quiet mode takes precedence over the verbose count.

#### Function: `cli.run`

**Signature:**
```python
def run(cli_args): ...
```

Builds a `Core` instance from the parsed CLI mapping using this argument contract:
- `source_file=cli_args["--data-file"]`
- `schema_files=cli_args["--schema-file"]`
- `extensions=cli_args["--extension"]`
- `strict_rule_validation=cli_args["--strict-rule-validation"]`
- `fix_ruby_style_regex=cli_args["--fix-ruby-style-regex"]`
- `allow_assertions=cli_args["--allow-assertions"]`
- `file_encoding=cli_args["--encoding"]`

`run()` calls `c.validate()` before returning and returns the `Core` instance, so `c.validation_errors` is immediately populated on successful return.

#### Function: `cli.cli_entrypoint`

**Signature:**
```python
def cli_entrypoint(): ...
```

This is the installed console-script target `pykwalify = pykwalify.cli:cli_entrypoint`. It performs a minimum Python-version warning for very old interpreters, then executes `run(parse_cli())`.

## Schema rule parsing

Schema rule parsing converts a raw schema mapping into a tree of `pykwalify.rule.Rule` objects. Each `Rule` normalizes shorthand map/sequence declarations, records parsed validation keywords, creates child rules for nested collections, and exposes the state later consumed by validation, includes, regex maps, uniqueness, assertions, and extensions.

### Component: Rule construction and parsed state

**Import Path**: `from pykwalify.rule import Rule`

#### Class: `pykwalify.rule.Rule`

**Signature:**
```python
class Rule(object):
    def __init__(self, schema=None, parent=None, strict_rule_validation=False): ...
```

**Role and lifecycle:**
- If `schema` is a `dict`, construction immediately parses it. Non-dict or `None` schemas create an unparsed rule object with defaults.
- `parent` is stored on `Rule.parent` and is passed to nested child rules.
- `strict_rule_validation` defaults to `False`. When true, parsing also rejects keywords not allowed for the resolved type.
- `Rule.schema` and `Rule.schema_str` preserve the original schema fragment assigned to that rule. `str(rule)` returns exactly `"Rule: {schema_str}"` using `str(self.schema_str)`.

**Default parsed attributes:**
Important defaults include `nullable=True`, `required=False`, `matching="any"`, `matching_rule="any"`, and most optional keyword attributes as `None`, including `mapping`, `sequence`, `enum`, `format`, `range`, `length`, `pattern`, `default`, `include_name`, `regex_mappings`, `map_regex_rule`, `assertion`, `func`, `extensions`, `ident`, `unique`, and `version`.

The highlighted member names are observable attributes on this class: `pykwalify.rule.Rule.allowempty_map`, `pykwalify.rule.Rule.enum`, `pykwalify.rule.Rule.format`, `pykwalify.rule.Rule.length`, `pykwalify.rule.Rule.mapping`, `pykwalify.rule.Rule.matching`, `pykwalify.rule.Rule.range`, `pykwalify.rule.Rule.schema_str`, `pykwalify.rule.Rule.sequence`, and `pykwalify.rule.Rule.type`.

### Component: Type resolution and schema keyword aliases

`Rule.type` is the resolved schema type string. If `type` is omitted and the schema contains `sequence` or `seq`, the rule becomes `type == "seq"`; if it contains `mapping` or `map`, it becomes `type == "map"`; otherwise it defaults to `"str"`. For the plain default path, `type_class` remains unset until an explicit type-resolution path is used. Explicit `type` values must be string-like; otherwise parsing raises:

```text
<RuleError: error code 4: Key 'type' in schema rule is not a string type (found int): Path: '/'>
```
with `error_key == "type.not_string"` for the root path. Unknown explicit type names currently surface from type-class lookup as a raw `KeyError` before a `RuleError("type.unknown")` can be produced.

Supported keyword aliases include:
- `seq` and `sequence` for sequence item rules.
- `map` and `mapping` for mapping entries.
- `req` and `required` for `Rule.required`.
- `nul` and `nullable` for `Rule.nullable`.
- `matching` for sequence matching, distinct from map `matching-rule`.

If a schema contains a truthy `include`, parsing stores it in `Rule.include_name` and stops parsing that node; sibling rule keywords are not interpreted on that include rule. A nested `schema;...` declaration is invalid and raises `RuleError` with `error_key == "schema.not.toplevel"` and message `Schema is only allowed on top level of schema file`.

### Component: Scalar and metadata keyword capture

`Rule` accepts and validates these scalar or metadata keywords during construction:

- `name`, `desc`, and `example` must be string-like. Non-string values raise `RuleError` with messages `Value: {value} for keyword name must be a string`, `Value: {value} for keyword desc must be a string`, or `Value: {value} for keyword example must be a string` and corresponding `*.not_string` error keys. `example` has no validation effect.
- `nullable`/`nul` must be a real boolean; non-booleans raise `RuleError(error_key="nullable.not_bool")` with message `Value: '{value}' for nullable keyword must be a boolean`.
- `required`/`req` must be boolean; non-booleans raise `RuleError(error_key="required.not_bool")` with message `Value: '{value}' for required keyword must be a boolean`.
- `pattern` must be a string and is compiled during parsing. Non-strings raise `pattern.not_string` with message `Value of pattern keyword: '{value}' is not a string`; invalid regex syntax raises `pattern.syntax_error` with message `Syntax error when compiling regex pattern: None`; `pattern` on a map rule raises `pattern.not_allowed_in_map` with message `Keyword pattern is not allowed inside map`.
- `enum` must be a list. Non-lists raise `enum.not_seq` with message `Enum is not a sequence`; collection types raise `enum.not_scalar`; each enum item must be an instance of the resolved `type_class`, otherwise `enum.type.unmatch`; duplicate items raise `enum.duplicate_items`.
- `format` is only valid for `type: date`. A single string is normalized to a one-element list; a list must contain only strings. Invalid container/value types raise `format.not_string`; using it with another type raises `format.not_used_with_correct_type` with message `Keyword format is only allowed when used with the following types: ('date',)`.
- `default` is stored for scalar rules only. Collection types raise `default.not_scalar`; values whose Python class does not match the resolved `type_class` raise `default.type.unmatch`.
- `assert` must be a string and is stored as `assertion`; non-strings raise `assert.not_str` with message `Value: '{value}' for keyword 'assert' is not a string`. Assertion strings containing `;`, `import`, or `__import__` raise `assert.unsupported_content`.
- `func` must be a string and is stored as `func`; otherwise `func.notstring`. `extensions` must be a list and is stored as `extensions`; otherwise `extension.not_list`. `version` is stored as `str(value)`.
- `unique` must be boolean, scalar-only, and not at the root path. Violations raise `unique.not_bool`, `unique.not_scalar`, or `unique.not_on_root_level` with messages such as `Keyword 'unique' can't be on root level of schema`.
- `ident` must be boolean, scalar-only, not at the root path, and inside a mapping child. It also sets `required=True`. Violations use `ident.not_bool`, `ident.not_scalar`, `ident.not_on_root_level`, or `ident.not_in_map`.

### Component: Range, length, sequence, and mapping parsing

`range` and `length` are stored separately on `pykwalify.rule.Rule.range` and `pykwalify.rule.Rule.length` but share the same accepted bound keys: `max`, `min`, `max-ex`, and `min-ex`. Each must be a dict, otherwise `Range value is not a dict type: '{value}'` / `Length value is not a dict type: '{value}'` with `range.not_map` / `length.not_map`. They are supported only on `str`, `int`, `float`, `number`, `map`, and `seq`; unknown bound keys use `*.unknown_key`; mixing `max` with `max-ex` or `min` with `min-ex` uses `*.max_duplicate_keywords` or `*.min_duplicate_keywords`. Bounds must be numeric and not boolean; contradictory bounds raise keys such as `range.max_lt_min`, `range.max-ex_le_min-ex`, `length.max_lt_min`, and `length.max-ex_le_min-ex`. For non-numeric types, negative bounds raise keys such as `range.min_negative` or `length.min_negative` with message `Value for 'min' can't be negative in case of type {type}.`.

`sequence`/`seq` must be a list. A non-list raises `RuleError(error_key="sequence.not_seq")` with message `Sequence keyword is not a list`. `None` and empty lists are rejected as `sequence.no_elements` with message `Sequence contains 0 elements`. Each element is converted to a child `Rule` stored in `Rule.sequence`; child paths are `/sequence/{index}` appended to the parent path. `Rule.matching` controls sequence item matching and accepts exactly `"any"`, `"all"`, and `"*"`; invalid values raise `matching_rule.invalid`.

`mapping`/`map` must be a dict. A non-dict raises `mapping.not_dict` with message `Value for keyword 'map/mapping' is not a dict`; `None` or `{}` raises `mapping.no_elements` with message `Mapping do not contain any elements`; using both aliases at one level raises `mapping.duplicate_keywords` with message `Keywords 'map' and 'mapping' can't be used on the same level`. Literal mapping children are stored in `Rule.mapping` under their original key, with child paths `/mapping/{key}`.

Regex mapping keys start with `regex;` or `re;` and must use parenthesized regex text, e.g. `regex;([a-z]+)`. Missing parentheses raise `mapping.regex.missing_parentheses` with message `Regex '{regex}' should start and end with parentheses`; compile failures raise `mapping.regex.compile_error` with message `Unable to compile regex '{regex}'`. A regex mapping child is stored both in `Rule.mapping` under the original key and in `Rule.regex_mappings`; the child carries `Rule.map_regex_rule` as the inner regex text without parentheses and uses path `/mapping;regex/{inner_regex}`. Map `matching-rule` is separate from sequence `matching`, defaults to `"any"`, and accepts only `"any"` or `"all"`; invalid values raise `matching_rule.not_allowed` with message `Specified rule in key: {value} is not part of allowed rule set : ['any', 'all']`.

`allowempty` is assigned directly to `pykwalify.rule.Rule.allowempty_map` without parse-time boolean validation. For `type: map`, it suppresses the conflict that would otherwise require a `map`/`mapping` block.

### Component: Schema conflicts and strict keyword checking

After keyword parsing, incompatible combinations raise `pykwalify.errors.SchemaConflict` with these user-visible message/error-key pairs:
- `type: seq` without `sequence`/`seq`: `Type is sequence but no sequence alias found on same level`, `seq.no_sequence`.
- sequence with `pattern` or `mapping`: `Sequence and pattern can't be on the same level in the schema`, `seq.conflict.pattern`; `Sequence and mapping can't be on the same level in the schema`, `seq.conflict.mapping`.
- `type: map` without `mapping`/`map` and without truthy `allowempty`: `Type is mapping but no mapping alias found on same level`, `map.no_mapping`.
- map with `sequence`: `Mapping and sequence can't be on the same level in the schema`, `map.conflict.sequence`.
- scalar with `sequence` or `mapping`: `Scalar and sequence can't be on the same level in the schema`, `scalar.conflict.sequence`; `Scalar and mapping can't be on the same level in the schema`, `scalar.conflict.mapping`.
- scalar `enum` together with `range`: `Enum and range can't be on the same level in the schema`, `enum.conflict.range`.

Unknown schema keys raise `RuleError(error_key="key.unknown")` with message `Unknown key: {key} found`. In strict mode, allowed keywords are checked per resolved type; shortcut schemas are treated as `sequence` or `mapping` for that check, and unsupported keywords raise `RuleError` messages of the form `Keyword "{key}" is not supported for type: "{type}" `.

### Component: Built-in type lookup

**Import Path (primary tested form)**: `from pykwalify import types`, then call `types.is_builtin_type(...)`
**Additional supported form**: `from pykwalify.types import is_builtin_type`

#### Function: `pykwalify.types.is_builtin_type`

**Signature:**
```python
def is_builtin_type(type): ...
```

**Parameters:**
- `type`: candidate schema type name.

**Returns:**
`True` when `type` is a key in pyKwalify's built-in type table; otherwise `False`. Built-in names include `str`, `int`, `float`, `number`, `bool`, `map`, `seq`, `timestamp`, `date`, `symbol`, `scalar`, `text`, `any`, `enum`, `none`, `email`, `url`, `ipv4`, `ipv6`, and `ip`. `Rule` relies on the same table when resolving explicit and inferred schema types.

## Recursive structure validation

Recursive structure validation is the runtime walk performed by `pykwalify.core.Core`: after data and schema are loaded, `Core.validate()` builds the root rule tree, traverses input values against that tree, recurses into includes, sequences, and mappings, and accumulates validation errors instead of failing on the first mismatch.

### Component: Validation entry point and runtime state

**Import Path**: `from pykwalify.core import Core`

#### Class: `pykwalify.core.Core`

**Signature:**
```python
class Core(object):
    def __init__(
        self,
        source_file=None,
        schema_files=None,
        source_data=None,
        schema_data=None,
        extensions=None,
        strict_rule_validation=False,
        fix_ruby_style_regex=False,
        allow_assertions=False,
        file_encoding=None,
        schema_file_obj=None,
        data_file_obj=None,
    ): ...
```

`pykwalify.core.Core` owns the validation run. For this ability, construction loads `self.source` and `self.schema`, while `pykwalify.core.Core.validate` performs the actual root-rule construction and recursive traversal.

#### Method: `pykwalify.core.Core.validate`

**Signature:**
```python
def validate(self, raise_exception=True): ...
```

**Returns:** `self.source` after traversal, unless a validation exception is raised.

**Raises:** `pykwalify.errors.SchemaError` after traversal when collected errors are non-empty and `raise_exception` is `True`.

**State and lifecycle contract:**
- Each call starts validation from `self.source` and resets `self.errors` to a new empty list before walking.
- Validation-time setup scans top-level schema keys beginning with `schema;`, registers those partial schemas, removes them from the root schema, then creates `self.root_rule` from the remaining schema. This means `self.root_rule` is available after `validate()` and reflects the non-partial root schema.
- Recursive traversal starts at path `""` with an empty bookkeeping list. Child paths are slash-separated, for example `"/0"`, `"/name"`, and `"/foo/0/bar"`.
- After traversal, `self.validation_errors` is a list of stringified errors in append order. `self.validation_errors_exceptions` is the same list object as `self.errors`, containing the original `SchemaError.SchemaErrorEntry` objects.
- If `raise_exception=False`, traversal still completes and all state above is populated; no exception is raised.
- If errors are raised, the combined `SchemaError` message has this format:
  ```text
  Schema validation failed:
   - {error1}.
   - {error2}.
  ```
  The actual implementation constructs this by joining error strings with `".\n - "` and appending a final period.

### Component: Recursive dispatch contract

Before dispatching a node to include, sequence, mapping, or scalar validation, `Core` applies these null checks:
- If `rule.required` is true, the current value is `None`, and `rule.type != "none"`, it appends `required.novalue : '{path}'` and returns without descending further.
- If `rule.nullable` is false, the current value is `None`, and `rule.type != "none"`, it appends `nullable.novalue : '{path}'` and returns without descending further.

After those checks, dispatch is behavioral:
- include rules validate the same value against the named partial schema;
- sequence rules validate list items recursively against their item rules;
- mapping rules, including empty-map rules, validate keys and values recursively;
- all other rules use scalar validation.

Collection type mismatches during recursion are collected as validation errors, not raised immediately:
- Sequence rule receiving a non-list appends `Value '{value}' is not a list. Value path: '{path}'` and returns.
- Mapping rule receiving a non-dict appends `Value '{value}' is not a dict. Value path: '{path}'` and returns.
- A mapping rule with no mapping body returns without validating keys; this is the runtime path for an allowed empty map.

Detailed required-key, default-key, regex-key, sequence-matching, uniqueness, include-resolution, and scalar-format behavior is handled by the corresponding rule-specific components, but all of those errors flow through the same ordered `self.errors` collection used by `validate()`.

### Component: Scalar helper methods used during descent

The following methods are members of `pykwalify.core.Core`; they are part of the observable `Core` contract even though they are mostly used by recursive scalar validation.

#### Method: `pykwalify.core.Core._validate_scalar_type`

**Signature:**
```python
def _validate_scalar_type(self, value, t, path): ...
```

**Returns:** `True` when the value satisfies the type predicate for `t`; `False` after appending an error when it does not.

**Raises:** `pykwalify.errors.CoreError` for an unknown type key, with message `Unknown type check: {path} : {value} : {t}`.

**Error contract:** A type mismatch appends `Value '{value}' is not of type '{scalar_type}'. Path: '{path}'` to `self.errors`.

#### Method: `pykwalify.core.Core._validate_scalar_timestamp`

**Signature:**
```python
def _validate_scalar_timestamp(self, timestamp_value, path): ...
```

This is a side-effecting validator: it appends `SchemaErrorEntry` objects to `self.errors` and returns `None`.

**Behavior and messages:**
- `int` and `float` values are accepted only in the inclusive practical range `1..2147483647`. Values `< 1` append `Integer value of timestamp can't be below 0`; values `> 2147483647` append `Integer value of timestamp can't be above 2147483647`.
- `datetime.datetime` values are accepted without adding errors.
- String values are stripped. An empty string appends `Timestamp value is empty. Path: '{path}'`.
- Non-empty strings are first interpreted as integer timestamps; otherwise they are parsed as datetimes. If parsing fails, the exact message is `Timestamp: '{timestamp}'' is invalid. Path: '{path}'`.
- Any other object type appends `Not a valid timestamp`.

#### Method: `pykwalify.core.Core._validate_scalar_date`

**Signature:**
```python
def _validate_scalar_date(self, date_value, date_formats, path): ...
```

This is also side-effecting and returns `None`.

**Parameters:**
- `date_value`: string, `datetime.date`, or `datetime.datetime` values can pass date validation.
- `date_formats`: falsey to use general date parsing, or a list of `time.strptime` format strings.
- `path`: validation path used in error messages.

**Behavior and messages:**
- `datetime.date` and `datetime.datetime` values pass without adding errors.
- With explicit formats, at least one format must match. If none match, append `Not a valid date: {value} format: {format}. Path: '{path}'`, where `{format}` is the last attempted format.
- Without explicit formats, general date parsing is used. If parsing fails, append `Not a valid date: {value} Path: '{path}'`.
- Other value types append `Not a valid date: {value} date must be a string or a datetime.date not a '{type}'`.

During full scalar validation, non-scalar values with a `range` rule raise `pykwalify.errors.CoreError("value is not a valid scalar")`; the same precondition is applied before date-specific validation for `type: date`.

#### Method: `pykwalify.core.Core._validate_range`

**Signature:**
```python
def _validate_range(self, max_, min_, max_ex, min_ex, value, path, prefix): ...
```

Shared range checker for scalar values and for collection sizes. It appends errors to `self.errors` and returns `None`.

**Raises:** `pykwalify.errors.CoreError("Value must be a integer type")` when `value` is neither an `int` nor a `float`. This method itself does not exclude booleans beyond Python’s normal `isinstance` behavior.

**Error contract:**
- `max_` violation: `Type '{prefix}' has size of '{value}', greater than max limit '{max_}'. Path: '{path}'`
- `min_` violation: `Type '{prefix}' has size of '{value}', less than min limit '{min_}'. Path: '{path}'`
- `max_ex` violation: `Type '{prefix}' has size of '{value}', greater than or equals to max limit(exclusive) '{max_ex}'. Path: '{path}'`
- `min_ex` violation: `Type '{prefix}' has size of '{value}', less than or equals to min limit(exclusive) '{min_ex}'. Path: '{path}'`

Collection callers pass `len(sequence)` or `len(mapping)` with prefixes such as `"seq"` and `"map"`. Scalar callers use the scalar value itself, or its length when a length is available, with prefix `"scalar"`.

### Component: Collection detection helper

**Import Path**: primary tested form `from pykwalify import types` and call `types.is_collection(...)`; direct module form `from pykwalify.types import is_collection` is also supported.

#### Function: `pykwalify.types.is_collection`

**Signature:**
```python
def is_collection(obj): ...
```

**Returns:** `bool`.

`pykwalify.types.is_collection` returns `True` only for Python `dict` and `list` instances. Empty collections are still collections: `[]` and `{}` return `True`; scalar values such as strings return `False`. This helper underlies the scalar/collection distinction used during recursive validation.

## Scalar type and format checks

Scalar type and format checks are the scalar-level part of validation: `pykwalify.types` provides the built-in predicates and schema type-to-class mapping, while `Core` uses those predicates as the first type gate and then performs semantic validation for `timestamp` and `date` values.

### Component: Built-in scalar predicates in `pykwalify.types`

**Import Path**: primary tested/public form is `from pykwalify import types`, then access functions as `types.<name>`.

All functions below are plain module functions with no default parameters. Unless noted otherwise, predicates return strict `True` or `False`; `pykwalify.types.is_email` and `pykwalify.types.is_url` return either `False` or the raw `re.match(...)` match object.

#### Type classification helpers

```python
def type_class(type: str): ...
def is_scalar_type(type: str) -> bool: ...
def is_scalar(obj: object) -> bool: ...
def is_correct_type(obj: object, type: type) -> bool: ...
```

- `pykwalify.types.type_class(type)` returns the class/value stored for a built-in schema type name and raises `KeyError` for an unknown key. Required mappings include: `"str" -> str`, `"int" -> int`, `"float" -> float`, `"bool" -> bool`, `"map" -> dict`, `"seq" -> list`, `"timestamp" -> datetime.datetime`, `"date" -> datetime.date`, `"symbol" -> str`, `"text" -> pykwalify.types.text`, `"any" -> object`, `"enum" -> str`, `"email"/"url"/"ipv4"/"ipv6"/"ip" -> str`, and `"number"`, `"scalar"`, and `"none"` map to `None`.
- `pykwalify.types.is_scalar_type(type)` is true for every type name except collection types; only normalized `"map"` and `"seq"` are non-scalar.
- `pykwalify.types.is_scalar(obj)` is true for any non-collection value except `None`; `dict`, `list`, and `None` are false, while strings, numbers, booleans, and datetime objects are scalar.
- `pykwalify.types.is_correct_type(obj, type)` is exactly an `isinstance(obj, type)` check.

#### Primitive scalar predicates

```python
def is_string(obj: object) -> bool: ...
def is_int(obj: object) -> bool: ...
def is_bool(obj: object) -> bool: ...
def is_float(obj: object) -> bool: ...
def is_number(obj: object) -> bool: ...
def is_text(obj: object) -> bool: ...
def is_any(obj: object) -> bool: ...
def is_none(obj: object) -> bool: ...
```

- `pykwalify.types.is_string(obj)` accepts both normal text strings and `bytes`; other objects such as lists are false.
- `pykwalify.types.is_int(obj)` accepts integers but explicitly rejects booleans even though `bool` subclasses `int` in Python.
- `pykwalify.types.is_bool(obj)` accepts only actual booleans; numeric `1` and string values such as `"true"` are false.
- `pykwalify.types.is_float(obj)` accepts `float` instances and any non-boolean value that can be converted with `float(obj)`, including numeric strings such as `"1e-06"`; unparseable strings and booleans are false.
- `pykwalify.types.is_number(obj)` returns `is_int(obj) or is_float(obj)`. Consequently `1`, `1.0`, and numeric strings accepted by `float(...)` are numbers; `"foo"`, `True`, and `False` are not.
- `pykwalify.types.is_text(obj)` accepts strings/bytes and numbers, including numeric strings through `is_number`, but rejects booleans and collections.
- `pykwalify.types.is_any(obj)` always returns `True`, including for collections and booleans.
- `pykwalify.types.is_none(obj)` returns true only for `obj is None`.

#### String-format and network predicates

```python
def is_email(obj: object): ...
def is_url(obj: object): ...
def is_ipv4(obj: object) -> bool: ...
def is_ipv6(obj: object) -> bool: ...
def is_ip(obj: object) -> bool: ...
```

- `pykwalify.types.is_email(obj)` rejects non-string-like input with `False`; for text strings it applies a simple regex for one local part, one `@`, and a dotted domain such as `foo@bar.com`. It is not an RFC-complete email validator. On success it returns the match object, not boolean `True`.
- `pykwalify.types.is_url(obj)` rejects non-string-like input with `False`; for text strings it accepts only `http://` and `https://` style URLs according to a regex. On success it returns the match object, not boolean `True`.
- `pykwalify.types.is_ipv4(obj)` and `pykwalify.types.is_ipv6(obj)` require string-like input before address parsing, so integers are rejected rather than coerced. Valid IPv4/IPv6 text returns `True`; parse failures return `False`.
- `pykwalify.types.is_ip(obj)` is true when either `pykwalify.types.is_ipv4(obj)` or `pykwalify.types.is_ipv6(obj)` is true.

### Component: Scalar type gate in `Core`

**Import Path**: `from pykwalify.core import Core`

```python
def Core._validate_scalar_type(self, value: object, t: str, path: str) -> bool: ...
```

`Core._validate_scalar_type` looks up `t` in the built-in type predicate registry and applies the predicate to `value`.

**Returns:** `True` when the predicate passes; `False` when it fails. On failure it appends a schema error whose rendered message is exactly:

```text
Value '{value}' is not of type '{scalar_type}'. Path: '{path}'
```

**Raises:** `pykwalify.errors.CoreError` for an unknown type key, with message:

```text
Unknown type check: {path} : {value} : {t}
```

The first-pass `timestamp` predicate is intentionally permissive: datetime objects, strings, ints, and floats pass the type gate. The first-pass `date` predicate accepts strings and `datetime.date` instances, which includes `datetime.datetime`. Semantic validity is handled by the methods below.

### Component: Timestamp semantic validation

```python
def Core._validate_scalar_timestamp(self, timestamp_value: object, path: str) -> None: ...
```

This is a side-effect validator for schema `type: timestamp`: it appends `SchemaErrorEntry` objects to `self.errors` and otherwise returns `None`.

Behavior contract:
- `int` and `float` values are accepted only in the inclusive range `1..2147483647`. Values `0` and `-1` are rejected with the exact message `Integer value of timestamp can't be below 0`; values above `2147483647` are rejected with `Integer value of timestamp can't be above 2147483647`.
- `datetime.datetime` values are accepted directly.
- Strings are stripped before semantic parsing. An empty stripped string appends `Timestamp value is empty. Path: '{path}'`.
- Non-empty strings are first interpreted as integer timestamps and checked against the same bounds; if not an integer string, they are parsed as dates/times. Unparseable strings append `Timestamp: '{timestamp}'' is invalid. Path: '{path}'`.
- Any other object type appends `Not a valid timestamp`.

### Component: Date semantic validation and `format`

```python
def Core._validate_scalar_date(self, date_value: object, date_formats, path: str) -> None: ...
```

This is a side-effect validator for schema `type: date`: it appends `SchemaErrorEntry` objects to `self.errors` and otherwise returns `None`. `date_formats` is the normalized `Rule.format` value: either a falsey value or a list of `strptime` format strings. Schema parsing permits `format` only on `type: date` and normalizes a single format string into a one-item list.

Behavior contract:
- `datetime.date` instances are accepted directly; this includes `datetime.datetime` instances.
- If `date_value` is a string and `date_formats` is non-empty, each format is tried with `time.strptime`. The value is valid if any format succeeds. If all formats fail, append exactly `Not a valid date: {value} format: {format}. Path: '{path}'`, where `{format}` is the last attempted format. No dateutil fallback is used in explicit-format mode.
- If `date_value` is a string and `date_formats` is falsey, parse it with the default date parser. Parse failure appends exactly `Not a valid date: {value} Path: '{path}'`.
- For any other type, append exactly `Not a valid date: {value} date must be a string or a datetime.date not a '{type}'`, where `{type}` is the Python type name such as `int`, `float`, `list`, or `dict`.

## Collection constraints

Collection constraints are the map- and sequence-specific rules applied after schema rules have been parsed: required or defaulted map keys, acceptance of otherwise unknown keys, empty-map handling, sequence item matching modes, and collection-size `range` checks.

### Component: Collection type classification

#### Function: `pykwalify.types.is_collection_type`

**Import Path**: primary tested form is `from pykwalify import types` then `types.is_collection_type(...)`. Direct import `from pykwalify.types import is_collection_type` is also supported by the module layout.

**Signature:**
```python
def is_collection_type(type) -> bool: ...
```

**Parameters:**
- `type`: a string-like schema type name.

**Returns:**
- `True` when `type.lower().strip()` is exactly `"map"` or `"seq"`.
- `False` for other string type names such as `"str"`.

**Raises / caveats:**
- The helper does not coerce non-strings and assumes the argument has `.lower().strip()` behavior; `None` or other incompatible objects fail with the normal Python attribute/type error.
- Aliases such as `"mapping"` and `"sequence"` are parsed by rule construction, not by `pykwalify.types.is_collection_type`.

### Component: Schema-side collection keywords

`pykwalify.rule.Rule` parses collection-relevant schema keywords and stores them for `Core` to apply during validation.

- **`required` / `req`**: both keyword names set the same `required` property. The value must be boolean. Non-boolean values raise `pykwalify.errors.RuleError` with message `Value: '{0}' for required keyword must be a boolean` and `error_key='required.not_bool'`.
- **`default`**: stores a default value for a scalar-typed rule. It is not allowed on collection types; `map` or `seq` defaults raise `RuleError(error_key='default.not_scalar')` with message `Value: {value} for keyword 'default' is not a scalar type`. For scalar rules, the default must be an instance of the resolved `type_class`; mismatches raise `RuleError(error_key='default.type.unmatch')` with message `Types do not match: '{value}' --> '{type_class}'`.
- **`allowempty`**: sets `allowempty_map` and is used for `type: map` rules that omit a `mapping`/`map` block and for tolerating otherwise undefined keys. The value is stored as provided; current parsing does not enforce a boolean type for this keyword.
- **Map `matching-rule`**: accepts exactly `"any"` and `"all"`; invalid values raise `RuleError(error_key='matching_rule.not_allowed')` with message `Specified rule in key: {value} is not part of allowed rule set : ['any', 'all']`.
- **Sequence `matching`**: defaults to `"any"` and accepts exactly `"any"`, `"all"`, and `"*"`; invalid values raise `RuleError(error_key='matching_rule.invalid')` with message `matching value: {value} is not one of ['any', 'all', '*']`.
- **Collection `range`**: valid for `map` and `seq` as well as selected scalar types. It must be a mapping with only `max`, `min`, `max-ex`, and `min-ex` keys, and non-numeric, duplicate inclusive/exclusive, negative collection bounds, or contradictory bounds raise the corresponding `range.*` `RuleError` keys.

### Component: Mapping validation behavior in `Core`

For `type: map` rules, collection validation has these observable behaviors:

- A non-dictionary value adds `Value '{value}' is not a dict. Value path: '{path}'` and stops mapping validation for that node.
- If a map rule has no parsed mapping, validation returns without applying key checks. This is the runtime behavior used by `allowempty` map rules without an explicit `mapping` block.
- Collection-size `range` is applied to `len(value)` with prefix `"map"`.
- Child rules that are `include` references are resolved to the referenced partial rule before required-key and default handling for that map entry.
- Before recursively validating actual key/value pairs, declared mapping entries are scanned for presence and defaults:
  - missing `required: True` entries, except the special `=` entry, add `Cannot find required key '{key}'. Path: '{path}'`;
  - missing entries with `default` not `None` are inserted into the input mapping, so the inserted default is validated later like an ordinary present key.
- Literal keys take precedence when selecting a rule for a data key. If no literal rule exists, the special mapping key `=` is the fallback rule for that key. Regex mapping rules and the map `matching-rule` participate in unknown-key handling when no literal or `=` fallback was selected; full regex syntax and regex error behavior belong to the regex-mapping rules.
- If no literal key, `=` fallback, or regex handling applies, an undefined key is accepted only when `allowempty_map` is truthy. Otherwise validation adds `Key '{key}' was not defined. Path: '{path}'`.

Required and nullable checks for the current node are performed by the shared recursive validator before collection-specific descent, so mapping validation should not duplicate those prechecks.

### Component: Sequence validation behavior in `Core`

For `type: seq` rules, collection validation has these observable behaviors:

- A schema sequence with no item rules is a runtime error: `pykwalify.errors.CoreError("Sequence must contains atleast one item : {path}")`.
- A `None` sequence value is a no-op in sequence validation itself. Required/nullability decisions are made earlier by the shared recursive validator.
- A non-list value adds `Value '{value}' is not a list. Value path: '{path}'` and stops sequence validation for that node.
- Collection-size `range` is applied to `len(value)` with prefix `"seq"`.
- For every sequence item, every configured item subrule is attempted and its errors are buffered per item/subrule. Buffered subrule errors are emitted only for items that fail the overall sequence `matching` rule:
  - `"any"`: an item is accepted when at least one subrule produced no errors.
  - `"all"`: an item is accepted only when every subrule produced no errors.
  - `"*"`: subrules are still attempted, but each item is considered accepted regardless of whether any subrule matched; item-match failure errors are therefore suppressed.
- Sequence-level uniqueness/identifier checks are handled separately from this ability and still use the same traversal context.

### Component: Shared range enforcement for collection sizes

`Core` exposes the range checker used by collection validation and by scalar range validation.

**Import Path**: `from pykwalify.core import Core`

**Method signature:**
```python
def Core._validate_range(self, max_, min_, max_ex, min_ex, value, path, prefix): ...
```

**Behavior:**
- `value` must be an `int` or `float`; otherwise raises `pykwalify.errors.CoreError("Value must be a integer type")`.
- Inclusive bounds append validation errors when `value > max_` or `value < min_`.
- Exclusive bounds append validation errors when `value >= max_ex` or `value <= min_ex`.

**Exact appended messages:**
- `Type '{prefix}' has size of '{value}', greater than max limit '{max_}'. Path: '{path}'`
- `Type '{prefix}' has size of '{value}', less than min limit '{min_}'. Path: '{path}'`
- `Type '{prefix}' has size of '{value}', greater than or equals to max limit(exclusive) '{max_ex}'. Path: '{path}'`
- `Type '{prefix}' has size of '{value}', less than or equals to min limit(exclusive) '{min_ex}'. Path: '{path}'`

Collection callers use `prefix="map"` for mappings and `prefix="seq"` for sequences.

## Pattern, enum, and uniqueness rules

This ability refines accepted scalar and sequence values after the structural rule tree has been parsed: `type: enum` is a built-in string-like scalar type, `enum: [...]` restricts a scalar to listed values, `pattern` applies scalar regular expressions, and `unique`/`ident` detect duplicate values while validating sequences.

### Component: Built-in enum scalar type

#### Function: `pykwalify.types.is_enum`

**Import Path**: canonical tested form is `from pykwalify import types`, then access `types.is_enum(...)`. The direct form `from pykwalify.types import is_enum` is also supported by the module layout.

**Signature:**
```python
def is_enum(obj): ...
```

**Parameters:**
- `obj`: any Python object to classify.

**Returns:**
- `True` when `obj` is a string-like value recognized by `pykwalify.compat.basestring`.
- `False` for non-string-like values such as integers.

**Notes (Logic & Behavior):**
- `pykwalify.types.is_enum` is registered in the scalar type dispatch table for schema nodes declared as `type: enum`.
- This is distinct from the `enum:` keyword. `type: enum` means the value must be string-like; `enum: [...]` means the value must be one of the explicit listed values.

### Component: Schema parsing contracts for enum, pattern, unique, and ident

The `Rule` parser stores these constraints as rule attributes and raises rule-building exceptions before data validation when the schema is malformed.

#### `enum` keyword
- `enum` must be a `list`; otherwise raise `RuleError` with `error_key='enum.not_seq'` and message `Enum is not a sequence`.
- It is valid only on scalar rule types. Collection rule types raise `RuleError(error_key='enum.not_scalar')` with message `Enum is not a scalar`.
- Each enum item must be an instance of the declared rule type's `type_class`, so enum lists can be used for scalar types such as `str`, `int`, and `bool` when the list members match that type. Type mismatches raise `RuleError(error_key='enum.type.unmatch')` with message starting `Item: '{item}' in enum is not of correct class type:`.
- Duplicate enum members are rejected with `RuleError(error_key='enum.duplicate_items')` and message `Duplicate items: '{item}' found in enum`.

#### `pattern` keyword
- `pattern` must be a string-like value; otherwise raise `RuleError(error_key='pattern.not_string')` with message `Value of pattern keyword: '{value}' is not a string`.
- `pattern` is not allowed directly on a `type: map` rule; raise `RuleError(error_key='pattern.not_allowed_in_map')` with message `Keyword pattern is not allowed inside map`.
- Valid patterns are retained on the rule as the pattern string and also compiled during parsing as `pattern_regexp`. Regex compile failure raises `RuleError(error_key='pattern.syntax_error')` with message `Syntax error when compiling regex pattern: None`.

#### `unique` keyword
- `unique` must be boolean; otherwise raise `RuleError(error_key='unique.not_bool')` with message `Value: '{value}' for 'unique' keyword is not boolean`.
- It may be parsed only on non-root scalar rules. Collection types raise `RuleError(error_key='unique.not_scalar')` with message `Type of the value: '{type}' for 'unique' keyword is not a scalar type`; root-level use raises `RuleError(error_key='unique.not_on_root_level')` with message `Keyword 'unique' can't be on root level of schema`.
- Parser acceptance only marks the rule; the observable duplicate-detection behavior is performed during sequence validation.

#### `ident` keyword
- `ident` must be boolean; otherwise raise `RuleError(error_key='ident.not_bool')` with message `Value: '{value}' of 'ident' is not a boolean value`.
- When accepted, `ident` sets both `ident = True` and `required = True` on that rule. The normal required-key behavior therefore applies in addition to uniqueness semantics.
- `ident` is restricted to non-root scalar rules whose parent rule exists and has `type == 'map'`. Collection types raise `RuleError(error_key='ident.not_scalar')` with message `Value: '{value}' of 'ident' is not a scalar value`; root-level use raises `RuleError(error_key='ident.not_on_root_level')` with message `Keyword 'ident' can't be on root level of schema`; a missing or non-map parent raises `RuleError(error_key='ident.not_in_map')` with the message spelling `Keword 'ident' can't be inside 'map'`.

#### Relevant conflicts
- A sequence rule cannot combine `sequence` with `enum` or `pattern` on the same level; these raise `SchemaConflict` with `error_key='seq.conflict.enum'` or `error_key='seq.conflict.pattern'`.
- A mapping rule cannot combine `mapping` with `enum` on the same level; this raises `SchemaConflict(error_key='map.conflict.enum')` when enum parsing has not already failed earlier.
- A scalar rule cannot combine `enum` and `range`; this raises `SchemaConflict(error_key='enum.conflict.range')` with message `Enum and range can't be on the same level in the schema`.

### Component: Runtime scalar enforcement

For non-`None` scalar values, runtime validation applies enum membership before the scalar type gate, then applies `pattern` only after the value has passed its declared scalar type check. Assertions and extension functions, when configured, run before these scalar constraints.

- **`enum` keyword membership:** if `rule.enum is not None` and the value is not present in that list, append the validation error `Enum '{value}' does not exist. Path: '{path}' Enum: {enum_values}`.
- **`pattern` matching:** scalar patterns use `re.match(..., re.UNICODE)`, not `re.search`, so matching is anchored at the start unless the schema regex says otherwise. A mismatch appends `Value '{value}' does not match pattern '{pattern}'. Path: '{path}'`. If matching raises `TypeError`, it is treated as a mismatch.
- **Ruby-style regex compatibility:** constructing `Core(..., fix_ruby_style_regex=True)` enables compatibility for patterns written like `/.../`. When a scalar pattern begins and ends with `/`, the surrounding slashes are trimmed before matching. The stored rule pattern is updated to the trimmed form, so subsequent matching and mismatch messages use the trimmed pattern text.

### Component: Runtime sequence uniqueness enforcement

Uniqueness checks do not replace normal sequence item validation or `matching` mode (`any`, `all`, or `*`); both ordinary item validation and duplicate detection can contribute errors in the same validation run. Duplicate errors are accumulated separately and emitted once per rendered duplicate path pair.

- For a sequence item scalar rule marked `unique: True`, all non-`None` values in the sequence are compared. Repeated `None` values are ignored.
- For a sequence item mapping rule, each child key marked `unique: True` or `ident: True` becomes a uniqueness key across the entire sequence of mappings. For each marked key, all sequence items are compared by that key.
- Missing mapping keys and mapping values equal to `None` are ignored for uniqueness/ident duplicate detection.
- Duplicate reports use the exact message shape `Value '{duplicate}' is not unique. Previous path: '{prev_path}'. Path: '{path}'`.
- Scalar sequence paths point to item positions, for example `'/4'`; sequence-of-maps paths point to the offending key, for example `'/2/name'`.

## Partial and reusable schemas

pyKwalify supports schema composition with top-level `schema;NAME` partial declarations and `include: NAME` references. Partials are parsed into reusable rule objects during validation startup, while include nodes delegate validation to the referenced partial without changing the current data path.

### Component: Public validation lifecycle for partials

**Import Path**: `from pykwalify.core import Core`

#### Class: `pykwalify.core.Core`

**Signature:**
```python
class Core(object):
    def __init__(
        self,
        source_file=None,
        schema_files=None,
        source_data=None,
        schema_data=None,
        extensions=None,
        strict_rule_validation=False,
        fix_ruby_style_regex=False,
        allow_assertions=False,
        file_encoding=None,
        schema_file_obj=None,
        data_file_obj=None,
    ): ...

    def validate(self, raise_exception=True): ...
```

**Behavior for partial schemas:**
- Partial-schema collection is triggered by `Core.validate(...)`, not by `Core.__init__` alone.
- At the start of validation, every top-level schema key beginning with `schema;` is treated as a partial declaration. The partial name is the text after the first semicolon, so `schema;foo` registers the name `foo`.
- Each collected partial is parsed as a `pykwalify.rule.Rule` object and stored in `pykwalify.partial_schemas` under that name. For compatibility, this collection parses partials with the ordinary `Rule(schema=...)` constructor defaults; `Core.strict_rule_validation` is not forwarded into this partial-registration step.
- All top-level partial declarations are removed from the schema used for the root rule. After `validate()` starts, `self.schema` is the non-partial top-level schema mapping, and `self.root_rule.schema_str` reflects that stripped main schema rather than the original schema containing `schema;...` entries.
- If schema input comes from multiple `schema_files`, file loading and duplicate top-level-key detection happen before partial extraction. This allows a main schema file to reference partials declared in a different schema file, while duplicate top-level keys such as duplicate `schema;foo` declarations are rejected during loading.

**Returns / errors:**
- `validate()` returns `self.source` when validation succeeds.
- Include-related validation failures are accumulated through the normal schema-validation path. With the default `raise_exception=True`, they surface as `pykwalify.errors.SchemaError`; with `raise_exception=False`, they are available in `Core.validation_errors`.

### Component: Declaring and parsing include references

**Import Path**: `from pykwalify.rule import Rule`

#### Class: `pykwalify.rule.Rule`

**Signature:**
```python
class Rule(object):
    def __init__(self, schema=None, parent=None, strict_rule_validation=False): ...
```

**Partial/include parsing contract:**
- A reusable partial must be declared only at schema-file top level using a key of the form `schema;NAME`.
- A rule node can reference a partial with `include: NAME` anywhere a normal rule node can appear, including the root schema, sequence item rules, mapping member rules, and inside other partial schemas.
- A truthy `include` value turns that rule node into an include reference. Other sibling validation keywords on the same node are not merged into the included rule.
- If a `schema;...` key is encountered while parsing a normal/nested `Rule`, construction raises `pykwalify.errors.RuleError` with `error_key == "schema.not.toplevel"`. Its string form is:
  `"<RuleError: error code 4: Schema is only allowed on top level of schema file: Path: '/'>"`.

### Component: Include resolution during validation

Include resolution is runtime delegation, not a preprocessing macro. The referenced partial rule is looked up in `pykwalify.partial_schemas` when the include node is validated, and the current value is validated against that partial using the same recursive validation machinery as ordinary rules.

**Supported placements and path behavior:**
- **Root include**: a root schema such as `include: foo` validates the entire source value against partial `foo`; downstream errors use the root path `''`.
- **Sequence item include**: a sequence item rule such as `- include: foo` validates each item against partial `foo`; downstream errors preserve the item path such as `'/0'` and deeper paths such as `'/0/foo/0/bar'`.
- **Mapping member include**: a mapping entry such as `bar: {include: bar}` validates the value stored under `bar` against the referenced partial. Successful resolution then recurses normally, so child validation errors are reported under paths such as `'/bar'` and deeper nested paths.
- Includes inside partial schemas are supported when the referenced partial exists; include chains must preserve the current validation path unchanged as they delegate.

**Missing partial behavior:**
- An unresolved include is a validation error, not a schema parse error.
- The exact validation error message is:
  `Cannot find partial schema with name '{include_name}'. Existing partial schemas: '{existing_schemas}'. Path: '{path}'`
- `{existing_schemas}` is built from the currently registered partial names, sorted lexicographically and joined with `", "`. If none are registered, it is the empty string.
- For a missing include used as a mapping member, the error is attached to the containing mapping path at the point where the member rule is being processed.

### Component: Shared partial registry

**Import Path**: `import pykwalify` then access `pykwalify.partial_schemas`

#### Variable: `pykwalify.partial_schemas`

`pykwalify.partial_schemas` is a process-global mutable dictionary used as the partial-schema registry. Keys are partial names such as `fooone`; values are parsed `pykwalify.rule.Rule` objects, not raw schema dictionaries.

**State and compatibility notes:**
- `Core` does not clear, namespace, or isolate this registry per validator instance. Existing entries remain visible to later validations unless caller code explicitly resets `pykwalify.partial_schemas`.
- Registering a partial name writes into this global dictionary; a later validation can overwrite an existing name when it registers the same partial name.
- Missing-include messages list whatever names are present in the global registry at the time of lookup, including names left from previous validations.

## Regex-based mapping rules

Regex-based mapping rules let a map schema describe acceptable data keys with regular expressions as well as literal key names. They are part of normal map validation: literal mapping entries, the special `=` fallback entry, `allowempty`, and nested child validation all still apply, while map-level `matching-rule` controls how regex entries are interpreted.

### Component: Schema contract for regex-addressed map entries

**Public owner:** `pykwalify.rule.Rule` (commonly imported as `from pykwalify.rule import Rule`)

```python
class Rule(object):
    def __init__(self, schema=None, parent=None, strict_rule_validation=False): ...
```

`Rule` construction parses regex mapping entries when a schema contains a `mapping:` or `map:` block. The enclosing map type may be explicit (`type: map`) or inferred from the presence of `mapping`/`map`.

**Accepted regex key syntax:**
- `regex;(PATTERN)`
- `re;(PATTERN)`

The pattern portion must be wrapped in one outer pair of parentheses. Those wrapper parentheses are syntax markers for pyKwalify; runtime matching and regex-mismatch messages use the inner pattern text. For example, `regex;(^foobar)` matches and reports with `^foobar`.

**Map-level `matching-rule`:**
- This is distinct from sequence `matching`.
- The default is `"any"`.
- Allowed values are exactly `"any"` and `"all"`; `"*"` is not valid for maps.
- Invalid values raise `pykwalify.errors.RuleError` during `Rule(schema=...)` construction with:
  - `error_key='matching_rule.not_allowed'`
  - message `Specified rule in key: {value} is not part of allowed rule set : ['any', 'all']`

**Regex parse errors:**
Malformed regex-addressed map keys fail during rule construction, before data validation.
- Missing wrapper parentheses raises `RuleError` with:
  - `error_key='mapping.regex.missing_parentheses'`
  - message `Regex '{regex}' should start and end with parentheses`
  - Here `{regex}` is the text after `regex;` or `re;`, such as `[a-z]`.
- An un-compilable regex raises `RuleError` with:
  - `error_key='mapping.regex.compile_error'`
  - message `Unable to compile regex '{regex}'`
  - Here `{regex}` is the parenthesized regex text as supplied after the semicolon, such as `(+)`.

Regex map entries become normal child rules for the matched values, so they may contain ordinary rule keywords such as `type`, `required`, nested `mapping`, `sequence`, `range`, `func`, and related constraints.

### Component: Runtime key dispatch during `Core.validate()`

**Public owner:** `pykwalify.core.Core` (commonly imported as `from pykwalify.core import Core`)

```python
class Core(object):
    def __init__(
        self,
        source_file=None,
        schema_files=None,
        source_data=None,
        schema_data=None,
        extensions=None,
        strict_rule_validation=False,
        fix_ruby_style_regex=False,
        allow_assertions=False,
        file_encoding=None,
        schema_file_obj=None,
        data_file_obj=None,
    ): ...
```

During validation of a map value, each existing data key is handled with this observable precedence:
1. If a literal mapping entry for the data key exists, validate the value with that literal rule.
2. Otherwise, if a `=` fallback entry exists, validate the value with the fallback rule.
3. Otherwise, if regex entries exist, evaluate the data key against those regex rules.
4. Otherwise, report the key as undefined unless the enclosing map rule allows empty/unknown keys through `allowempty`.

This precedence means a literal key or `=` fallback prevents regex mismatch errors for that same data key. It also keeps this feature consistent with the normal map constraints for `=`, defaults, required keys, and `allowempty`.

Nested validation for a matched literal, fallback, or regex rule uses slash-separated child paths formed by appending the data key, such as `'/AU-1'` from the root or `'/test/1'` for an integer key under `/test`.

### Component: Regex matching, required regex keys, and error messages

Regex matching is performed against the data key converted with `str(key)`, so integer keys can satisfy regex entries such as `regex;([0-9]+)`. Literal integer mapping entries are still matched literally through normal map-key lookup.

A required regex entry is satisfied when at least one existing data key, after `str(key)` conversion, matches the regex via regex search semantics. If no data key satisfies a required regex entry, validation adds:

```text
Cannot find required key '{key}'. Path: '{path}'
```

For required regex entries, `{key}` is the schema key including its wrapper syntax, for example `regex;(person[1-9])`.

For ordinary per-key regex dispatch, matching uses search semantics rather than anchored matching. Schema authors must include anchors such as `^` and `$` when full-key matching is desired.

**`matching-rule: "any"` behavior:**
- A data key is acceptable when it matches at least one regex entry.
- The value is validated against each regex subrule that matches the key.
- If no regex matches, validation adds:

```text
Key '{key}' does not match any regex '{regex}'. Path: '{path}'
```

For multiple regex entries, `{regex}` is the sorted inner pattern texts joined with `"' or '"`, for example `[1-2]$' or '^foobar`. A single regex uses the same template with just that one inner pattern, for example `Key 'foobar3' does not match any regex '^foobar[1-2]$'. Path: ''`.

**`matching-rule: "all"` behavior:**
- A data key is acceptable only when it matches all regex entries defined on that map.
- The value is validated against each regex subrule that matches the key; a separate all-regex mismatch is still reported when not all regexes matched.
- If not all regexes match, validation adds:

```text
Key '{key}' does not match all regex '{regex}'. Path: '{path}'
```

For multiple regex entries, `{regex}` is the sorted inner pattern texts joined with `"' and '"`, for example `^.*[1-2]$' and '^foobar.*$`.

If a data key has no literal rule, no `=` fallback, and no applicable regex handling, the normal undefined-key error is:

```text
Key '{key}' was not defined. Path: '{path}'
```

That final undefined-key error is suppressed only when the enclosing map rule has `allowempty` enabled; `allowempty` does not change regex parsing rules or the exact `matching-rule` value set.

## Custom validation extensions

pyKwalify supports project-specific validation by importing Python extension files and invoking schema-declared `func` callbacks during normal scalar, mapping, and sequence validation. Extension loading is owned by `Core` construction and CLI wiring; `Rule` only records the schema keywords that make a validation node call a named function.

### Component: Public entry points for extension loading

**Import Path**: `from pykwalify.core import Core`

#### Class: `pykwalify.core.Core`

**Signature:**
```python
class Core(object):
    def __init__(
        self,
        source_file=None,
        schema_files=None,
        source_data=None,
        schema_data=None,
        extensions=None,
        strict_rule_validation=False,
        fix_ruby_style_regex=False,
        allow_assertions=False,
        file_encoding=None,
        schema_file_obj=None,
        data_file_obj=None,
    ): ...
```

**Extension-related parameter:**
- `extensions`: optional list of Python file paths to import. `None` is normalized to an empty list.

**Lifecycle and state contract:**
- `Core.__init__` loads extensions during construction, after source/schema loading has succeeded and before any call to `validate()`. Bad extension paths therefore fail at construction time.
- Constructor-provided extension paths are used first. If the raw top-level schema mapping contains an `extensions` key, those entries are appended to the constructor list in schema order before loading begins.
- Runtime loading reads `self.schema.get("extensions", [])` from the raw top-level schema mapping. It is not driven by parsed `Rule.extensions` attributes, and nested `extensions` keywords do not add files to the loaded extension list.
- After extension loading, `Core.loaded_extensions` exists and is a list of imported module objects in load order. Re-loading resets that list before importing the configured files.
- Non-absolute extension paths are resolved with `os.path.abspath`, so they are relative to the current working directory, not to the directory containing the schema file.
- A missing extension file raises `pykwalify.errors.CoreError` with the message `Extension file: {path} not found on disk`, where `{path}` is the resolved path actually checked.
- The current constructor has limited validation for the `extensions` container. It raises `CoreError("Specified extensions must be a list of file paths")` for non-list iterable values whose elements are all strings; other malformed values may fail later through normal Python errors or path handling. List elements themselves are not prevalidated as strings before path resolution.

**Import Path**: `from pykwalify import cli` then access `cli.parse_cli()` / `cli.run(cli_args)`

#### Function: `pykwalify.cli.run`

**Signature:**
```python
def run(cli_args): ...
```

**Extension behavior:**
- `parse_cli()` accepts repeatable `-e FILE` / `--extension FILE`; docopt returns the value under `"--extension"` as a list, empty when omitted.
- `run(cli_args)` forwards `cli_args["--extension"]` unchanged as `Core(..., extensions=...)`, then calls `validate()` and returns the `Core` instance.

### Component: Schema keywords for extension behavior

**Import Path**: `from pykwalify.rule import Rule`

#### Class: `pykwalify.rule.Rule`

`Rule(schema=...)` accepts two extension-related keywords:

- `func`: names the callback function to run for that rule node. The value must be a string; otherwise rule parsing raises `pykwalify.errors.RuleError` with message `Value: {value} for func keyword must be a string` and `error_key="func.notstring"`. On success, the parsed rule exposes the name through `rule.func`.
- `extensions`: records a list value on the parsed rule. The value must be a list; otherwise rule parsing raises `pykwalify.errors.RuleError` with message `Extension definition should be a list` and `error_key="extension.not_list"`.

Only the raw top-level schema `extensions` key participates in file loading during `Core.__init__`. The parser accepts the keyword as a normal schema keyword, but parsed nested `Rule.extensions` values are not a runtime loading mechanism.

### Component: Callback invocation during validation

A schema node with `func: NAME` causes `Core` to look for an attribute named exactly `NAME` on each loaded extension module, in load order. The first module that defines a truthy attribute by that name is used; later modules are not consulted for that callback. Dotted names, class-method lookup, or scanning for arbitrary callables are not part of the contract.

**Extension function signature:**
```python
def method_name(value, rule_obj, path): ...
```

**Arguments:**
- `value`: the current value being validated. For a `seq` rule it is the whole list; for a `map` rule it is the whole dict; for scalar rules it is the scalar value.
- `rule_obj`: the current `pykwalify.rule.Rule` instance.
- `path`: the current validation path string, such as `""`, `"/foo"`, or `"/0/name"`.

**Ordering:**
- For scalar rules, the callback runs before assertion, enum, pattern, type, range, and length checks.
- For mapping rules, the callback runs after the value has been confirmed to be a dict and after a missing mapping definition has been handled, but before range checks and child-key recursion.
- For sequence rules, the callback runs after the value has been confirmed to be a list, but before item validation, uniqueness checks, and sequence range checks.
- Nested validation keeps access to the same `loaded_extensions` list, so callbacks remain available inside nested sequence/map/scalar rules.

**Return and error semantics:**
- Returning `True` means the custom check passed and normal validation continues.
- Returning a truthy value other than `True` appends a normal validation error whose rendered message is `"{return_value}. Path: {path}"`, then validation continues. The return value is converted with pyKwalify’s unicode/string compatibility helper.
- Returning `False`, `None`, or any other falsy value raises `pykwalify.errors.CoreError("Error when running extension function : {func}")`. `None` does not first append a validation error entry.
- If no loaded extension module defines the named callback, validation raises `pykwalify.errors.CoreError("Did not find method '{func}' in any loaded extension file")`.
- Exceptions raised by the extension function are not wrapped by pyKwalify; they propagate to the caller.

Validation errors produced from truthy non-`True` return values are collected with the same `SchemaError` flow as built-in validation failures, so `Core.validate()` raises or suppresses them according to its normal `raise_exception` behavior.

## Assertion-based validation

pyKwalify supports a schema keyword named `assert` for inline Python assertion expressions over scalar values. The feature is security-sensitive and is disabled by default: schemas may be parsed with assertion text present, but validation executes assertion expressions only when the caller explicitly opts in through `Core(..., allow_assertions=True)` or the CLI `--allow-assertions` flag.

### Component: Public opt-in surface

**Import Path**: `from pykwalify.core import Core`

#### Class: `pykwalify.core.Core`

**Signature:**
```python
class Core(object):
    def __init__(
        self,
        source_file=None,
        schema_files=None,
        source_data=None,
        schema_data=None,
        extensions=None,
        strict_rule_validation=False,
        fix_ruby_style_regex=False,
        allow_assertions=False,
        file_encoding=None,
        schema_file_obj=None,
        data_file_obj=None,
    ): ...
```

**Assertion-related parameter:**
- `allow_assertions` (`bool`, default `False`): controls whether schema `assert` expressions may run during scalar validation.

**Behavior:**
- `allow_assertions=False` does not by itself reject a schema containing `assert`; the failure occurs only if validation reaches a scalar rule whose parsed assertion is present.
- When assertions are disabled and such a scalar rule is reached, validation raises `pykwalify.errors.CoreError` with the exact message:
  `To allow usage of keyword "assert" you must use cli flag "--allow-assertions" or set the keyword "allow_assert" in Core class`
- When assertions are enabled, assertion failures are accumulated as normal validation errors. `Core.validate()` later raises `pykwalify.errors.SchemaError` if validation errors exist and `raise_exception=True`.

### Component: CLI opt-in

**Primary Import Path**: `from pykwalify import cli`
**Supported direct imports**: `from pykwalify.cli import parse_cli, run`

#### Function: `pykwalify.cli.parse_cli`

**Signature:**
```python
def parse_cli(): ...
```

**Assertion behavior:**
`parse_cli()` recognizes the `--allow-assertions` flag and returns the docopt argument mapping with a boolean key named exactly `"--allow-assertions"`.

#### Function: `pykwalify.cli.run`

**Signature:**
```python
def run(cli_args): ...
```

**Assertion behavior:**
`run(cli_args)` forwards `cli_args['--allow-assertions']` unchanged into `Core(..., allow_assertions=...)`, then calls `validate()` and returns the `Core` instance. Command-line validation therefore enables assertion execution only when the parsed CLI mapping has `"--allow-assertions": True`.

### Component: Schema-side assertion contract

**Import Path**: `from pykwalify.rule import Rule`

#### Class: `pykwalify.rule.Rule`

**Signature:**
```python
class Rule(object):
    def __init__(self, schema=None, parent=None, strict_rule_validation=False): ...
```

**Schema syntax and stored attribute:**
- Schema authors use the raw schema key `assert`.
- `Rule` stores the parsed expression on the `Rule.assertion` property.
- `Rule.keywords()` reports defined rule attributes, not raw schema keys. For this feature, a rule with a truthy stored assertion reports the keyword label `assertion`.

**Schema-time validation:**
- The value of `assert` must be string-like. Invalid values raise `pykwalify.errors.RuleError` with `error_key == 'assert.not_str'` and message payload:
  `Value: '{value}' for keyword 'assert' is not a string`
  For example, at path `/sequence/0`, the full string form is:
  `<RuleError: error code 4: Value: '1' for keyword 'assert' is not a string: Path: '/sequence/0'>`
- Assertion text is rejected if it contains any of the substrings `;`, `import`, or `__import__`. This is a simple substring filter. Rejection raises `RuleError` with `error_key == 'assert.unsupported_content'` and message payload:
  `Value: '{assertion}' contain invalid content that is not allowed to be present in assertion keyword`
  For example, at path `/sequence/0`, the full string form is:
  `<RuleError: error code 4: Value: '__import__' contain invalid content that is not allowed to be present in assertion keyword: Path: '/sequence/0'>`
- Schema parsing only validates and stores the assertion expression; it does not execute it.

### Component: Validation-time assertion behavior

Assertion execution is part of scalar validation. After the outer required/nullable checks and scalar `func` callback handling, a scalar rule with `Rule.assertion is not None` evaluates its assertion before the scalar `None` short-circuit and before enum, pattern, type, range, length, timestamp, and date checks.

**Expression environment and value binding:**
- The current data value is exposed to the assertion expression as `val`.
- Plain Python `str` values are inserted as double-quoted string values for assertion execution.
- All other values, including numbers, booleans, bytes, and `None`, are inserted using their normal string formatting.
- Assertion expressions should be written against `val`, for example `val < 8`, `3 < val`, `3 < val and val < 8`, or `val < 3 or 8 < val`.

**Failure and exception behavior:**
- If the Python assertion fails, validation does not immediately abort. A validation error is appended with the exact rendered message:
  `Value: '{value}' assertion expression failed ({assertion})`
  Examples include:
  - `Value: '8' assertion expression failed (val < 8)`
  - `Value: '3' assertion expression failed (3 < val)`
  - `Value: '2.9' assertion expression failed (3 < val and val < 8)`
- After an assertion failure is recorded, remaining scalar checks for that node may still run according to the normal scalar-validation flow.
- If evaluating the assertion raises something other than `AssertionError`, the error is not converted into a pyKwalify exception. A plain `Exception` is raised, and `str(exc)` begins with the prefix `Unknown error during assertion\n`.
- Because assertions run before the scalar `None` return path, an assertion on a `None` value is still evaluated when `Rule.assertion` is present and assertions are enabled.

**Supporting internals:**
`Rule.init_assert_value` is the internal parser hook for the schema key `assert`, and `Core._validate_assert` is the internal scalar-validation hook that enforces the opt-in and records assertion failures. They are implementation-supporting methods for the public `Rule`, `Core`, and CLI behavior described above rather than separate public entry points.

## Schema validation strictness and conflicts

This ability covers schema rejection before or around validation: malformed rule keywords raise `pykwalify.errors.RuleError`, structurally incompatible rule combinations raise `pykwalify.errors.SchemaConflict`, and accepted schemas that fail against data are reported later through `pykwalify.errors.SchemaError`.

### Component: Public exception interfaces

The three exception classes are available both from the `pykwalify.errors` module and through the package-level module import.

#### Class: `pykwalify.errors.RuleError`

**Import Path**: primary tested form: `from pykwalify import errors` then `errors.RuleError`; direct form: `from pykwalify.errors import RuleError`

**Signature:**
```python
class RuleError(PyKwalifyException):
    def __init__(self, *args, **kwargs): ...
```

**Contract:**
- Constructible with no arguments; `RuleError().retcode == 4` and `RuleError().retname == "ruleerror"`.
- Rejects an explicit `retcode` keyword argument.
- Inherits the observable fields `.msg`, `.error_key`, `.retcode`, `.retname`, and `.path`; default `path` is `"/"` and default `error_key` is `None`.
- `str(exc)` formats as `<RuleError: error code 4: {msg}: Path: '{path}'>` when `msg` is non-empty, and still includes `Path: '/'` when no message is supplied.

`pykwalify.errors.RuleError` is used for malformed schema syntax or invalid keyword values. Important exact message and `error_key` contracts include:

| Condition | Message | `error_key` |
|---|---|---|
| unknown schema key `foobar` | `Unknown key: foobar found` | `key.unknown` |
| nested `schema;...` declaration | `Schema is only allowed on top level of schema file` | `schema.not.toplevel` |
| non-string `type` value `1` | `Key 'type' in schema rule is not a string type (found int)` | `type.not_string` |
| invalid map `matching-rule` value `foobar` | `Specified rule in key: foobar is not part of allowed rule set : ['any', 'all']` | `matching_rule.not_allowed` |
| non-boolean `nullable` / `required` | `Value: 'foobar' for nullable keyword must be a boolean` / `Value: 'foobar' for required keyword must be a boolean` | `nullable.not_bool` / `required.not_bool` |
| invalid `pattern` regex | `Syntax error when compiling regex pattern: None` | `pattern.syntax_error` |
| non-string `pattern` value `1` | `Value of pattern keyword: '1' is not a string` | `pattern.not_string` |
| `pattern` on a map rule | `Keyword pattern is not allowed inside map` | `pattern.not_allowed_in_map` |
| non-string/non-list `format` value `1` | `Value of format keyword: '1' must be a string or list or string values` | `format.not_string` |
| `format` with a non-date type | `Keyword format is only allowed when used with the following types: ('date',)` | `format.not_used_with_correct_type` |
| duplicate `map` and `mapping` keywords | `Keywords 'map' and 'mapping' can't be used on the same level` | `mapping.duplicate_keywords` |
| empty mapping | `Mapping do not contain any elements` | `mapping.no_elements` |
| invalid regex mapping `regex;(+)` | `Unable to compile regex '(+)'` | `mapping.regex.compile_error` |
| regex mapping without surrounding parentheses | `Regex '[a-z]' should start and end with parentheses` | `mapping.regex.missing_parentheses` |
| non-dict `range` / `length` | `Range value is not a dict type: '[]'` / `Length value is not a dict type: '[]'` | `range.not_map` / `length.not_map` |
| root-level `unique` | `Keyword 'unique' can't be on root level of schema` | `unique.not_on_root_level` |
| collection type with `unique` | `Type of the value: 'seq' for 'unique' keyword is not a scalar type` | `unique.not_scalar` |

Malformed keyword values are rejected before later conflict reporting. For example, `enum` on `type: seq` or `type: map` surfaces as `RuleError` with `error_key == "enum.not_scalar"`, rather than as a schema-conflict exception.

#### Class: `pykwalify.errors.SchemaConflict`

**Import Path**: primary tested form: `from pykwalify import errors` then `errors.SchemaConflict`; direct form: `from pykwalify.errors import SchemaConflict`

**Signature:**
```python
class SchemaConflict(PyKwalifyException):
    def __init__(self, *args, **kwargs): ...
```

**Contract:**
- Constructible with no arguments; `SchemaConflict().retcode == 5` and `.retname == "schemaconflict"`.
- Rejects an explicit `retcode` keyword argument.
- Carries `.msg`, `.error_key`, `.retcode`, `.retname`, and `.path`; default `path` is `"/"`.
- `str(exc)` formats as `<SchemaConflict: error code 5: {msg}: Path: '{path}'>`.

Observable conflict cases include:

| Schema combination | Message | `error_key` |
|---|---|---|
| `type: seq` without `sequence`/`seq` | `Type is sequence but no sequence alias found on same level` | `seq.no_sequence` |
| `type: map` without `mapping`/`map` and without empty-map allowance | `Type is mapping but no mapping alias found on same level` | `map.no_mapping` |
| sequence plus `pattern` | `Sequence and pattern can't be on the same level in the schema` | `seq.conflict.pattern` |
| sequence plus `mapping` | `Sequence and mapping can't be on the same level in the schema` | `seq.conflict.mapping` |
| mapping plus `sequence` | `Mapping and sequence can't be on the same level in the schema` | `map.conflict.sequence` |
| scalar plus `sequence` | `Scalar and sequence can't be on the same level in the schema` | `scalar.conflict.sequence` |
| scalar plus `mapping` | `Scalar and mapping can't be on the same level in the schema` | `scalar.conflict.mapping` |
| scalar `enum` plus `range` | `Enum and range can't be on the same level in the schema` | `enum.conflict.range` |

Conflict checks apply only after individual keywords have parsed successfully, so implementations must preserve the precedence of `RuleError` over `SchemaConflict` for invalid keyword values and keyword/type restrictions.

#### Class: `pykwalify.errors.SchemaError`

**Import Path**: primary tested form: `from pykwalify import errors` then `errors.SchemaError`; direct form: `from pykwalify.errors import SchemaError`

**Signature:**
```python
class SchemaError(PyKwalifyException):
    class SchemaErrorEntry(object):
        def __init__(self, msg, path, value, **kwargs): ...

    def __init__(self, *args, **kwargs): ...
```

**Contract:**
- Constructible with no arguments; `SchemaError().retcode == 2` and `.retname == "schemaerror"`.
- Rejects an explicit `retcode` keyword argument.
- Represents post-schema data-validation failure, not schema-construction failure.
- `SchemaError.SchemaErrorEntry` stores `msg`, `path`, `value`, and any extra keyword fields as attributes. Its `__repr__()` returns `msg.format(**entry.__dict__)`; `str(entry)` therefore has the same rendered text.
- After validation, `Core.validate(raise_exception=True)` raises `SchemaError` when collected validation errors are non-empty, with message `Schema validation failed:\n - {error1}.\n - {error2}.` using the rendered error entries. With `raise_exception=False`, validation errors remain available without raising.

### Component: Strict rule keyword validation

`pykwalify.rule.Rule` accepts `strict_rule_validation=False` in its constructor. When this flag is true, schema keywords are checked against an allowed-keyword set for the resolved rule type during rule construction; unsupported keywords raise `pykwalify.errors.RuleError` before data validation.

**Relevant signature:**
```python
class Rule(object):
    def __init__(self, schema=None, parent=None, strict_rule_validation=False): ...
```

Strict-mode type resolution uses the explicit `type` value when present. If no explicit type exists, schemas containing `sequence` or `seq` are checked as rule type `"sequence"`, and schemas containing `mapping` or `map` are checked as rule type `"mapping"`.

Strict-mode failure messages are exact:
- If no allowed keyword set exists for the resolved type and the schema is not a sequence or mapping shortcut: `No allowed keywords found for type: {rule_type}`.
- If a key is not allowed for the resolved type: `Keyword "{k}" is not supported for type: "{rule_type}" `, including the trailing space before the exception formatter adds `: Path: '/'`.

The strict allowed-keyword matrix includes these notable distinctions: global keys are `type`, `desc`, `example`, `extensions`, `name`, `nullable`, `version`, `func`, and `include`; `str` additionally allows `default`, `pattern`, `range`, `enum`, `required`, `unique`, and `req`; `int` allows `default`, `range`, `enum`, `required`, and `unique`; `float` allows `default`, `enum`, `range`, and `required`; `number`, `bool`, `timestamp`, `date`, `symbol`, `scalar`, `any`, `enum`, and `none` allow only their listed scalar additions in the implementation, with `none` also allowing `required`; `map` allows mapping-related keys such as `mapping`, `map`, `allowempty`, `required`, `matching-rule`, `range`, and `class`; `seq` allows `sequence`, `seq`, `required`, `range`, and `matching`.

`pykwalify.core.Core` also accepts and stores a `strict_rule_validation=False` constructor option:
```python
def __init__(..., strict_rule_validation=False, fix_ruby_style_regex=False, allow_assertions=False, ...): ...
```
This flag is preserved on the `Core` instance and copied into temporary validation contexts, but schema rejection by the strict keyword matrix is the behavior of `Rule` construction with `strict_rule_validation=True`. Accepted schemas that later fail against data are reported through `pykwalify.errors.SchemaError`, not through `RuleError` or `SchemaConflict`.

## CLI execution and error reporting

This ability provides the public command-line path for validating files and the exception formatting used when CLI-visible failures propagate. The package exposes the CLI module as `from pykwalify import cli` and the errors module as `from pykwalify import errors`; these module import forms must work in addition to direct submodule imports.

### Component: CLI parsing

#### Function: `pykwalify.cli.parse_cli`

**Import Path**: primary tested form `from pykwalify import cli` then `cli.parse_cli`; also available as `from pykwalify.cli import parse_cli`.

**Signature:**
```python
def parse_cli() -> dict: ...
```

**Behavior:**
- Reads process arguments through `docopt` using the embedded `pykwalify` usage text and passes `version=pykwalify.__version__`.
- Returns the full raw `docopt` option dictionary, not a filtered or normalized object.
- Performs CLI argument parsing and logging setup only; it does not load files, check file existence, construct `Core`, or run validation.
- Calls `pykwalify.init_logging(1 if args["--quiet"] else args["--verbose"])` before returning, then emits debug logging for verbosity and parsed arguments.

**Usage/options contract:**
```text
usage: pykwalify -d FILE -s FILE ... [-e FILE ...]
       [--strict-rule-validation] [--fix-ruby-style-regex] [--allow-assertions] [--encoding ENCODING]
       [-v ...] [-q]
```
Important returned keys include:
- `"--data-file"`: source file path string from `-d/--data-file`.
- `"--schema-file"`: list of schema file paths from repeatable `-s/--schema-file`; a single schema produces a one-element list.
- `"--extension"`: list from repeatable `-e/--extension`; absent extensions produce an empty list.
- `"--strict-rule-validation"`, `"--fix-ruby-style-regex"`, `"--allow-assertions"`, `"--quiet"`: booleans.
- `"--encoding"`: encoding string or `None`.
- `"--verbose"`: integer count of `-v`; one `-v` yields `1`.

### Component: CLI execution and console entry point

#### Function: `pykwalify.cli.run`

**Import Path**: primary tested form `from pykwalify import cli` then `cli.run`; also available as `from pykwalify.cli import run`.

**Signature:**
```python
def run(cli_args: dict): ...
```

**Behavior:**
Constructs `pykwalify.core.Core` with the parsed CLI dictionary, calls `validate()`, and returns the created `Core` instance.

**CLI-to-Core mapping:**
- `source_file=cli_args["--data-file"]`
- `schema_files=cli_args["--schema-file"]`
- `extensions=cli_args["--extension"]`
- `strict_rule_validation=cli_args["--strict-rule-validation"]`
- `fix_ruby_style_regex=cli_args["--fix-ruby-style-regex"]`
- `allow_assertions=cli_args["--allow-assertions"]`
- `file_encoding=cli_args["--encoding"]`

**Returns:** the `Core` object after validation has completed successfully; on success its `validation_errors` list is empty.

**Raises/propagation:** `run` does not catch or wrap exceptions from `Core(...)` or `validate()`. CLI-visible failures therefore include `CoreError`, `SchemaError`, `RuleError`, `SchemaConflict`, and any raw exceptions propagated by extension or assertion execution as documented in the corresponding validation components.

#### Function: `pykwalify.cli.cli_entrypoint`

Packaged console-script target: `pykwalify = pykwalify.cli:cli_entrypoint`.

**Signature:**
```python
def cli_entrypoint() -> None: ...
```

**Behavior:**
If running on Python older than 2.7, writes this warning to `stderr`:
`WARNING: pykwalify: It is recommended to run pykwalify on python version 2.7.x or later...\n\n`.
It then calls `run(parse_cli())`. It returns `None` on normal completion and lets exceptions propagate.

### Component: Exception base class for CLI-visible errors

#### Class: `pykwalify.errors.PyKwalifyException`

**Import Path**: primary tested form `from pykwalify import errors` then `errors.PyKwalifyException`; also available as `from pykwalify.errors import PyKwalifyException`.

**Signature:**
```python
class PyKwalifyException(RuntimeError):
    def __init__(self, msg=None, error_key=None, retcode=None, path=None): ...
```

**State and invariants:**
- Stores `msg`, `error_key`, `retcode`, `retname`, and `path`.
- `msg` defaults to `""` and must be a `basestring`/string value; non-strings raise `AssertionError("argument is not string")`.
- `retcode` must be an `int`; non-integers raise `AssertionError("argument is not integer")`.
- `retname` must be a `str` and is derived during initialization from the module-level `retcodes` table using the supplied `retcode` value. Valid base-class construction therefore supplies a retcode present in that mapping; an unknown or omitted base-class `retcode` fails during retname lookup.
- `path` defaults to `"/"`.

**Return-code mapping:** `0 -> "noerror"`, `1 -> "unknownerror"`, `2 -> "schemaerror"`, `3 -> "coreerror"`, `4 -> "ruleerror"`, `5 -> "schemaconflict"`, `6 -> "notmaperror"`, `7 -> "notsequenceerror"`.

**Methods and absorbed members:**
- `pykwalify.errors.PyKwalifyException.__repr__(self) -> str`: returns `ClassName()` when `msg` is empty, otherwise `ClassName(msg='MESSAGE')`. Example: `errors.PyKwalifyException(msg="foobar", retcode=2).__repr__()` returns `"PyKwalifyException(msg='foobar')"`.
- `__str__(self) -> str`: returns an angle-bracketed, colon-separated form. For normal nonzero retcodes the format is `<ClassName: error code N[: MESSAGE]: Path: 'PATH'>`; the message segment is omitted when `msg` is empty. Examples include `<PyKwalifyException: error code 2: foobar: Path: '/'>`, `<CoreError: error code 3: Path: '/'>`, and `<CoreError: error code 3: x: Path: '/a'>`.
- `pykwalify.errors.PyKwalifyException.retcode`: property enforcing integer values.
- `pykwalify.errors.PyKwalifyException.retname`: property enforcing string values; initialized from the numeric return-code mapping.

### Component: CLI-relevant subclasses

#### Class: `pykwalify.errors.UnknownError`

**Import Path**: primary tested form `from pykwalify import errors` then `errors.UnknownError`; also available as `from pykwalify.errors import UnknownError`.

**Signature:**
```python
class UnknownError(PyKwalifyException):
    def __init__(self, *args, **kwargs): ...
```

Forces `retcode` to `1` (`"unknownerror"`). `UnknownError()` with no arguments is valid and yields `retcode == 1`. Passing `retcode` explicitly is rejected with `AssertionError("keyword retcode implicitly defined")`.

#### Class: `pykwalify.errors.CoreError`

**Import Path**: primary tested form `from pykwalify import errors` then `errors.CoreError`; also available as `from pykwalify.errors import CoreError`.

**Signature:**
```python
class CoreError(PyKwalifyException):
    def __init__(self, *args, **kwargs): ...
```

Forces `retcode` to `3` (`"coreerror"`). `CoreError()` with no arguments is valid and yields `retcode == 3`. Passing `retcode` explicitly is rejected with `AssertionError("keyword retcode implicitly defined")`. Because `pykwalify.cli.run` does not wrap exceptions, `CoreError` surfaces directly for CLI-triggered runtime problems such as missing input/schema data, unsupported file formats, missing extension files, or use of schema assertions without `--allow-assertions`.

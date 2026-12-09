Implement the Python repository from scratch in `/workspace/envyaml` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`envyaml` is a small Python configuration library for applications that want to keep structured settings in YAML while still sourcing values from the process environment or a `.env` file. Its main interface is the `EnvYAML` class, which loads configuration data, resolves environment-style placeholders inside YAML content, and exposes the result as a dictionary-like object for runtime use.

The repository is centered on configuration assembly rather than a standalone service or CLI. A typical workflow is to instantiate `EnvYAML`, let it discover or accept explicit paths for `env.yaml` and `.env`, merge those inputs with `os.environ` and keyword overrides, and then read resolved values through item access, `get()`, `keys()`, or `export()`. The library supports both nested section retrieval and flattened dot-delimited lookups such as `database.host` or indexed list access like `list_test.1`.

Major behaviors provided by the library include:
- Environment interpolation in YAML values using `$VAR` and `${VAR}` syntax, with support for inline defaults and escaped dollar signs.
- Strict validation of missing substitutions and duplicate `.env` definitions, enabled by default and optionally disabled through constructor settings or an environment flag.
- Automatic input discovery from explicit file paths, dedicated environment variables, or default filenames in the working directory.
- Lightweight post-load formatting for stored string templates, plus direct access to the raw process environment when needed.

In practice, `envyaml` is best understood as a convenience layer over YAML configuration loading for Python programs that need environment-aware, deployment-friendly settings.

## Configuration assembly

`EnvYAML` assembles a runtime configuration mapping from the process environment, an optional dotenv file, keyword-supplied values, and a YAML document, then exposes the resolved result through a small dictionary-like API.

### Component: Public entry point and loader

#### Class: `envyaml.envyaml.EnvYAML`

**Import Path**: canonical public form: `from envyaml import EnvYAML`. The package root re-exports the class from `envyaml.envyaml`, so `from envyaml.envyaml import EnvYAML` is also a valid secondary module import.

**Signature:**
```python
class EnvYAML:
    ENVYAML_STRICT_DISABLE = "ENVYAML_STRICT_DISABLE"
    DEFAULT_ENV_YAML_FILE = "env.yaml"
    DEFAULT_ENV_FILE = ".env"

    def __init__(
        self,
        yaml_file=None,
        env_file=None,
        include_environment=True,
        strict=True,
        flatten=True,
        **kwargs
    ): ...
```

**Parameters:**
- `yaml_file`: YAML configuration path. If omitted, discovery checks `ENV_YAML_FILE`, then `EnvYAML.DEFAULT_ENV_YAML_FILE` (`"env.yaml"`) when that file exists in the current working directory.
- `env_file`: dotenv path. If omitted, discovery checks `ENV_FILE`, then `EnvYAML.DEFAULT_ENV_FILE` (`".env"`) when present.
- `include_environment` (`bool`, default `True`): when true, the initial configuration snapshot starts with `dict(os.environ)`; when false, OS variables are not copied into the assembled mapping.
- `strict` (`bool`, default `True`): enables validation for duplicate dotenv variables and missing YAML substitutions. With the default environment inclusion, presence of `EnvYAML.ENVYAML_STRICT_DISABLE` in the copied environment disables strict mode regardless of its value.
- `flatten` (`bool`, default `True`): when true, nested containers are also exposed through dot-delimited keys.
- `**kwargs`: explicit values added after OS variables and dotenv values, before YAML interpolation.

**Assembly and precedence contract:**
1. Start from OS environment variables when `include_environment=True`; otherwise start from an empty mapping.
2. If a dotenv path resolves, parse it and let its values override same-named OS environment entries. If no dotenv path resolves, dotenv loading contributes `{}`. An empty dotenv file also contributes `{}`.
3. Apply `**kwargs`, overriding same-named OS or dotenv values for the interpolation lookup set.
4. Read and interpolate the YAML document using that lookup set.
5. Merge parsed YAML into the final stored configuration. YAML top-level keys overwrite same-named entries that came from OS environment, dotenv, or `**kwargs`.
6. If the YAML root is a list, its items are accepted as top-level numeric positions before optional flattening. With the default flattened mode, descendants are addressed with string path segments such as `"0.testing_1.env.username"`.
7. When `flatten=True`, container objects are preserved at their parent/intermediate keys while additional dotted descendants are added. When `flatten=False`, dotted descendants are not created.

**Absent-file and error behavior:**
- Dotenv input is optional when discovery returns no path.
- YAML input is expected to resolve to an openable path in normal use. Empty YAML files, or YAML content that parses to a non-`dict`/non-`list`, contribute `{}`. If no YAML path is resolved, the current implementation does not define a successful empty-YAML load; callers should pass a YAML path or run where the default/discovery path exists.
- If a resolved/provided file path is opened and opening fails, the underlying `IOError`/`OSError` propagates.
- If `pyyaml` is unavailable, construction raises `ModuleNotFoundError` with the message `EnvYAML require "pyyaml >= 5" module to work. Consider install this module into environment!`.
- In strict mode, duplicate dotenv definitions raise `ValueError` with message form `Strict mode enabled, variables $VAR defined several times!`; unresolved YAML placeholders raise `ValueError` with message form `Strict mode enabled, variables $VAR are not defined!`.

### Component: Accessing the assembled dataset

These methods operate on the final assembled mapping produced by `envyaml.envyaml.EnvYAML`, including environment-derived entries, dotenv entries, keyword values, YAML values, and flattened keys according to constructor options.

#### Method: `envyaml.envyaml.EnvYAML.get`

**Signature:**
```python
def get(self, key, default=None): ...
```

Returns the stored value for `key` if present, otherwise `default` (`None` by default). It follows normal `dict.get` semantics: present falsey values such as `None` or `""` are returned verbatim and do not trigger the fallback.

#### Method: `envyaml.envyaml.EnvYAML.export`

**Signature:**
```python
def export(self): ...
```

Returns a shallow `dict` copy of the assembled configuration. Mutating the returned dictionary does not replace the configuration container held by the instance.

#### Method: `envyaml.envyaml.EnvYAML.keys`

**Signature:**
```python
def keys(self): ...
```

Returns the dictionary key view for the current assembled mapping, including flattened dotted keys when flattening is enabled.

#### Static method: `envyaml.envyaml.EnvYAML.environ`

**Signature:**
```python
@staticmethod
def environ(): ...
```

Returns the live `os.environ` mapping object directly. This is not the assembled configuration snapshot and does not depend on instance state.

#### Method: `envyaml.envyaml.EnvYAML.format`

**Signature:**
```python
def format(self, key, **kwargs): ...
```

Looks up the stored value at `key` and returns the result of calling that value’s `.format(**kwargs)`. A missing `key` raises `KeyError`; formatting errors from the stored value are not wrapped.

#### Item and membership access

**Signatures:**
```python
def __getitem__(self, key): ...
def __contains__(self, item): ...
```

`env[key]` returns the stored value verbatim, including `None`, empty strings, dictionaries, and lists; it raises `KeyError` only when the exact key is absent. `item in env` returns `True` when `item` is an exact key in the final assembled mapping and `False` otherwise. Membership reflects the chosen flattening mode, so dotted nested keys exist only when `flatten=True`.

## YAML environment interpolation

`envyaml` interpolates environment-style placeholders in YAML configuration as part of `EnvYAML` construction. Substitution is performed on the raw YAML text before YAML parsing, so placeholders can appear in scalar values, larger strings, mapping keys, lists, and inline objects, and the inserted text is then interpreted by `yaml.safe_load`.

### Component: Public interpolation entry point

**Import Path**: `from envyaml import EnvYAML`

#### Class: `envyaml.envyaml.EnvYAML`

**Signature:**
```python
class EnvYAML:
    ENVYAML_STRICT_DISABLE = "ENVYAML_STRICT_DISABLE"

    def __init__(
        self,
        yaml_file=None,
        env_file=None,
        include_environment=True,
        strict=True,
        flatten=True,
        **kwargs
    ): ...
```

**Interpolation role:**
- The package root re-exports `EnvYAML`; `from envyaml import EnvYAML` is the public import form for this feature.
- Interpolation runs after the constructor has resolved a YAML file path through the normal config-file discovery rules. Path selection itself is part of the config-discovery behavior; this feature describes how the selected YAML content is transformed.
- The lookup mapping used for substitutions is the already-assembled configuration source: process environment values when `include_environment=True`, then `.env` values, then explicit `**kwargs` overrides. Precedence is therefore inherited from configuration assembly.
- `EnvYAML.ENVYAML_STRICT_DISABLE` is a public class attribute reachable through the same import path. If that environment variable name is present in the initial environment-derived config, strict interpolation is disabled even when `strict=True` is passed.

### Component: Placeholder syntax and YAML parsing consequences

Supported placeholder forms are:
- `$NAME`
- `${NAME}`
- `$NAME|default`
- `${NAME|default}`

Variable names may contain word characters, hyphen (`-`), and dot (`.`), including Unicode word characters. Names such as `DEFAULT.Y`, `DEFAULT-Z`, `ÜBERMORGEN`, and `ПІСЛЯЗАВТРА` are valid. A dollar sign followed only by digits, such as `$1`, `$2`, or `$3`, is not treated as a missing environment variable and remains literal in the loaded value.

Replacement occurs before YAML parsing, so substituted values and defaults are textual YAML fragments. This has observable typing effects:
- `$ENV_CONFIG_VERSION|1` loads as integer `1` when no value is present.
- `$VAR|` inserts empty YAML content and loads as `None` when used as a scalar value.
- `$VAR|''` and `$VAR|""` load as empty strings.
- Quoted defaults such as `$VAR|'x'`, `${VAR|"-aptest"}`, or an interpolated quoted string are parsed according to normal YAML rules.

Interpolation is not limited to whole scalars. It also applies inside larger strings (`"xxx${BAR|X}yyy"` becomes `"xxxXyyy"` when `BAR` is absent), YAML keys (`extra_${USERNAME}:`), arrays (`[ $USERNAME ]`), and inline objects (`{ user: $USERNAME, password: $PASSWORD }`).

### Component: Literal dollar signs and comments

Use `$$` to express a literal dollar sign in YAML content. The following forms are part of the public behavior:
- `$$.foo` loads as `$.foo`
- `$$meet` loads as `$meet`
- `$${bracket}` loads as `${bracket}`

SQL-style positional placeholders are preserved, so a string such as `SELECT ... $1 ... $2 ... $3` remains unchanged with those `$N` tokens intact.

Before interpolation, only full-line comments whose line begins with `#` are removed. Inline YAML comments, such as `value: $VAR|3 # comment`, are left for normal YAML parsing rather than being stripped by the interpolation layer.

### Component: Strict and non-strict unresolved variables

With strict mode enabled, every `$NAME` or `${NAME}` reference without a matching lookup value and without an inline default is collected as missing. Construction then raises `ValueError` with this message shape:

```text
Strict mode enabled, variables $VAR1, $VAR2 are not defined!
```

Each missing variable is prefixed with `$` and names are joined with `, `; callers should not rely on a deterministic ordering when multiple names are reported.

With strict mode disabled, either by passing `strict=False` or by defining `EnvYAML.ENVYAML_STRICT_DISABLE` in the environment before construction, unresolved placeholders remain as literal placeholder strings after loading. For example, unresolved values like `$ENV_CONFIG_VERSION` or `$DEFAULT_X` are preserved as those exact strings rather than being converted to `None` or an empty string. Inline defaults still apply in non-strict mode when present.

## Strict validation of variables

`envyaml` performs strict validation during `EnvYAML` construction so configuration mistakes fail early: duplicate variable assignments in a selected `.env` file are rejected, and YAML placeholders without a configured value or inline default are rejected. Strict mode is enabled by default and can be disabled per instance or, when environment variables are included, by a dedicated environment flag.

### Component: Public strict-mode interface

**Import Path**: `from envyaml import EnvYAML` (canonical public package import; the package root re-exports the class)

#### Class: `envyaml.envyaml.EnvYAML`

**Signature:**
```python
class EnvYAML:
    ENVYAML_STRICT_DISABLE = "ENVYAML_STRICT_DISABLE"

    def __init__(
        self,
        yaml_file=None,
        env_file=None,
        include_environment=True,
        strict=True,
        flatten=True,
        **kwargs
    ): ...
```

**Strict-validation parameters:**
- `strict` (`bool`, default `True`): when true, duplicate parsed `.env` names and unresolved YAML placeholders raise `ValueError`.
- `include_environment` (`bool`, default `True`): when true, `os.environ` is copied into the pre-YAML lookup mapping. When false, OS variables are not available to satisfy YAML placeholders, and the global strict-disable flag in `os.environ` is not seen by the constructor.
- `env_file`: selected dotenv file whose parsed assignments are merged before YAML interpolation.
- `**kwargs`: explicit overrides merged after the dotenv file and before YAML interpolation; these values can satisfy placeholders that would otherwise be missing.

**How strict mode is chosen:**
- The default is strict validation (`strict=True`).
- Passing `strict=False` disables both duplicate-dotenv validation and missing-placeholder validation for that instance.
- `EnvYAML.ENVYAML_STRICT_DISABLE` is the exact global flag name. If this name is present in the initial config mapping seeded from `os.environ`, strict mode is forced off regardless of the `strict` argument. Presence is sufficient; the flag value may be an empty string.
- Because the flag is checked after optional environment inclusion but before dotenv and `kwargs` are merged, setting the flag only in a dotenv file or in `kwargs` does not disable strict mode; with `include_environment=False`, the flag in `os.environ` is also not considered.

### Component: Validation during construction

Strict checks use the lookup mapping assembled immediately before YAML loading: included OS environment variables, then parsed dotenv values, then constructor keyword overrides. YAML content itself is not merged until after placeholder validation and parsing complete.

#### Duplicate parsed names in dotenv input

When a dotenv file path is selected, the file is parsed into key/value assignments. Only successfully parsed assignments participate in duplicate detection or config population. Malformed or unmatched lines are ignored; they do not raise validation errors and do not count as duplicates.

Observable dotenv duplicate behavior:
- If the same parsed name appears more than once and strict mode is enabled, construction raises `ValueError`.
- If strict mode is disabled, repeated names are allowed and the later parsed value overwrites the earlier value.
- Parsed dotenv values are merged into the lookup mapping before `kwargs`; `kwargs` may still override them afterward.

**Duplicate-name error contract:**
```text
Strict mode enabled, variables $NAME defined several times!
```
For multiple duplicated names, each name is rendered as a `$NAME` fragment and fragments are joined with `, ` inside the same template. The implementation uses the plural wording `variables ... defined several times!` even for one name. Do not rely on a stable ordering when more than one variable name appears in the message.

#### Missing YAML substitution variables

During YAML loading, `$NAME` and `${NAME}` placeholders are checked against the pre-YAML lookup mapping. A placeholder is valid when either:
- `NAME` exists in that mapping, or
- the placeholder supplies an inline default such as `$NAME|fallback` or `${NAME|fallback}`.

If neither condition is true, the variable is collected as missing. With strict mode enabled, any missing variables abort construction with `ValueError`. This means disabling `include_environment` can turn a previously resolvable OS-backed placeholder into a strict-mode failure unless the value is supplied by the dotenv file, by `kwargs`, or by an inline default.

**Missing-variable error contract:**
```text
Strict mode enabled, variables $NAME are not defined!
```
For multiple missing names, each name is rendered as a `$NAME` fragment and fragments are joined with `, ` inside the same template. The implementation always uses the plural wording `variables ... are not defined!`, including for a single missing variable. Do not rely on a stable ordering when more than one variable name appears in the message.

Escaped dollar forms and numeric positional tokens are not missing-variable references. Inline defaults prevent strict failures and are substituted before YAML parsing.

### Component: Non-strict behavior and constructor exceptions

With strict mode disabled, unresolved YAML placeholders are not rejected; they remain as literal placeholder text in the loaded YAML value. Duplicate parsed dotenv names are also tolerated with last parsed value winning.

Validation failures from this ability are reported as `ValueError` with one of the exact message templates above. Other constructor-time failures remain possible but are not strict-validation failures: a selected file that cannot be opened propagates an `IOError`/file-open exception, and constructing without an available `pyyaml` dependency raises `ModuleNotFoundError` with the package’s PyYAML requirement message.

## Config file discovery

`envyaml` selects configuration input files during `EnvYAML` construction. The public workflow is constructor-driven: callers may pass paths explicitly, rely on environment-variable path overrides, or let the loader use default filenames in the current working directory.

### Component: Public constructor entry point

**Import Path**: `from envyaml import EnvYAML`

#### Class: `envyaml.envyaml.EnvYAML`

**Signature:**
```python
class EnvYAML:
    DEFAULT_ENV_YAML_FILE = "env.yaml"
    DEFAULT_ENV_FILE = ".env"

    def __init__(
        self,
        yaml_file=None,
        env_file=None,
        include_environment=True,
        strict=True,
        flatten=True,
        **kwargs
    ): ...
```

**Discovery-related parameters:**
- `yaml_file`: candidate path for the YAML configuration file.
- `env_file`: candidate path for the dotenv file.
- `include_environment`: controls whether process environment values are copied into the configuration mapping; it does not change path-selection precedence.
- `strict`, `flatten`, and `**kwargs`: do not select files directly, but affect later parsing, validation, interpolation, and storage.

### Component: Path selection rules

For each file type, path selection follows the same precedence, with simple truthiness checks at each step:

1. Use the explicit constructor argument if it is truthy.
2. Otherwise, use the corresponding process environment variable only if its value is truthy/non-empty:
   - `ENV_YAML_FILE` for the YAML file.
   - `ENV_FILE` for the dotenv file.
3. Otherwise, use the built-in default filename only when that filename exists according to the current working directory:
   - `EnvYAML.DEFAULT_ENV_YAML_FILE`, exactly `"env.yaml"`.
   - `EnvYAML.DEFAULT_ENV_FILE`, exactly `".env"`.
4. Otherwise, no candidate path is selected for that file type.

Empty strings are treated as absent for both explicit constructor arguments and environment-variable overrides. For example, `yaml_file=""`, `env_file=""`, `ENV_YAML_FILE=""`, and `ENV_FILE=""` all fall through to the next discovery source instead of being opened as literal empty paths.

Default discovery is relative to the process current working directory. The default step only checks whether the default path exists; it does not normalize paths, check whether the path is a regular file, validate readability, or inspect contents.

### Component: Constructor lifecycle interaction

Discovery is wired into the normal configuration assembly order:

1. The initial configuration mapping is seeded from `os.environ` when `include_environment=True`, otherwise from an empty mapping.
2. The dotenv path is selected and, if a truthy path is selected, that file is opened and parsed before keyword overrides are applied.
3. `**kwargs` are merged into the configuration mapping.
4. The YAML path is selected and then opened for YAML interpolation/parsing using the configuration mapping assembled so far.
5. Parsed YAML data is merged and optionally flattened.

This ordering matters because values from the selected `.env` file and from `**kwargs` are available when placeholders in the selected YAML file are resolved.

### Component: Success and failure behavior

- If no dotenv path is selected, dotenv loading contributes an empty mapping and construction continues.
- If a dotenv path is selected from any source and the file cannot be opened, the file-opening exception propagates as an `IOError`-compatible failure.
- If a YAML path is selected from any source and the file cannot be opened, construction fails with the same kind of open-time `IOError`-compatible failure; for example, `EnvYAML("tests/env.notfound.yaml")` raises when the loader tries to open that path.
- If the default `env.yaml` exists in the current working directory and no higher-priority YAML path is supplied, `EnvYAML()` loads that file.
- File discovery only chooses candidate paths. Strict-mode validation, duplicate dotenv detection, YAML placeholder resolution, and flattening are separate constructor behaviors applied after path selection.

`EnvYAML.ENVYAML_STRICT_DISABLE` is unrelated to file discovery: it controls strict validation mode only, not which YAML or dotenv path is selected.

## Flattened key access

`envyaml` exposes nested configuration values through a dot-delimited key space, so callers can read leaves such as `one.two.three.value` or list elements such as `list_test.1` without manually walking the returned dictionaries and lists. Flattening is applied after the configuration mapping has been assembled from environment data, `.env`, keyword overrides, and YAML; in practice, the nested structures being flattened usually come from the YAML document.

### Component: Public flattened configuration container

**Import Path**: `from envyaml import EnvYAML` (canonical public import; the package root re-exports `EnvYAML` from `envyaml.__init__`). The implementation module also supports `from envyaml.envyaml import EnvYAML`.

#### Class: `envyaml.envyaml.EnvYAML`

**Signature:**
```python
class EnvYAML:
    def __init__(
        self,
        yaml_file=None,
        env_file=None,
        include_environment=True,
        strict=True,
        flatten=True,
        **kwargs
    ): ...
```

**Flattening contract:**
- `flatten` defaults to `True`. In this mode, the resolved config mapping includes both actual container values and dotted descendant keys.
- Actual parent containers remain accessible at the keys where they occur. For example, `env["list_test"]` returns the list object, `env["keys"]` returns a dict, and `env["keys_and_lists.one"]` returns the nested list stored at that real path.
- Descendant keys are joined with `.`. Mapping keys become path segments, and list indexes become numeric string segments: `env["list_test.0"] == "one"`, `env["list_test.1"] == "two"`, and `env["keys_and_lists.two.1.super.one"] == "one"`.
- Flattened lookup keys are strings. This matters for YAML documents whose root is a list: with `flatten=True`, root items and descendants are exposed with stringified numeric path segments such as `"0"`, `"0.testing_1.env.username"`, `"1.testing_2.env.username"`, and `"2.testing_3.env.username"`.
- If `flatten=False`, dotted descendant entries are not added. Nested access must go through the returned container objects, e.g. `env["config"]["with_default"] == "DEFAULT"`, while `"config.with_default" not in env`.

Flattening recursively expands nested mappings and lists into the dotted key space while retaining the corresponding container objects at their real parent paths. There is no separate public API for the internal flattening helpers.

### Component: Mapping methods used with flattened keys

These methods operate on the current resolved mapping, so their visible key set depends on the `flatten` constructor option.

#### Method: `EnvYAML.__getitem__`

**Signature:**
```python
def __getitem__(self, key): ...
```

**Parameters:**
- `key`: exact configuration key to retrieve. For flattened access this is normally a string path such as `"one.two.three.value"` or `"list_test.0"`.

**Returns:** the stored value for `key`, which may be a scalar, `dict`, `list`, or `None`.

**Raises:**
- `KeyError` when the exact key is absent.

#### Method: `EnvYAML.get`

**Signature:**
```python
def get(self, key, default=None): ...
```

**Parameters:**
- `key`: exact configuration key to retrieve.
- `default`: fallback returned only when `key` is absent; defaults to `None`.

**Returns:** the stored value if present, otherwise `default`. Present falsey values are not replaced by the fallback: an existing YAML null value returns `None`, and an existing empty string returns `""`.

#### Method: `EnvYAML.__contains__`

**Signature:**
```python
def __contains__(self, item): ...
```

**Returns:** `True` when `item` is an exact key in the current configuration mapping, otherwise `False`. For example, flattened mode allows membership checks like `"redis.port" in env`; non-flattened mode does not synthesize such dotted keys.

#### Method: `EnvYAML.keys`

**Signature:**
```python
def keys(self): ...
```

**Returns:** the dictionary key-view for the current resolved mapping. With `flatten=True`, this view includes top-level keys, retained parent-container keys, and dotted descendant keys.

## Dictionary-style config API

`envyaml` exposes the resolved configuration through a lightweight dictionary-style API on `EnvYAML`: bracket lookup, membership checks, key enumeration, defaulted reads, and export to a plain dictionary. These operations read from the final assembled configuration snapshot, not from the YAML document alone.

### Component: Public package import and mapping container

**Import Path**: `from envyaml import EnvYAML` (canonical public import)

The package root must re-export `EnvYAML` from the implementation module so callers can import it directly from `envyaml`. The package root also re-exports `__version__` separately; do not treat `EnvYAML` as the only package-level export.

#### Class: `envyaml.envyaml.EnvYAML`

**Relevant constructor signature:**
```python
class EnvYAML:
    def __init__(
        self,
        yaml_file: str | None = None,
        env_file: str | None = None,
        include_environment: bool = True,
        strict: bool = True,
        flatten: bool = True,
        **kwargs
    ) -> None: ...
```

**Mapping invariant:** all dictionary-style methods operate on the same loaded configuration mapping produced during construction. That mapping may include copied process environment variables when `include_environment=True`, values from a selected `.env` file, explicit `**kwargs`, and YAML-derived values after interpolation. With the default `flatten=True`, nested YAML `dict` and `list` values remain available as ordinary section/list objects and are also exposed through dot-delimited descendant keys. With `flatten=False`, dotted descendants are not created, but nested access through the returned top-level containers still works.

Returned section values are plain Python containers, not wrapper objects. For example, a stored YAML section can be used as a normal `dict`, a stored sequence can be used as a normal `list`, and `dict(env["test"])` must work when the stored value is a mapping.

### Component: Item lookup and membership

#### Method: `EnvYAML.__getitem__`

**Signature:**
```python
def __getitem__(self, key: object) -> object: ...
```

**Description:** Implements bracket access, `env[key]`, against the current resolved configuration mapping.

**Returns:** The stored value for the exact key. Values may be scalars, `None`, ordinary `dict` objects, ordinary `list` objects, or other objects supplied through environment/keyword inputs.

**Raises:**
- `KeyError` when the exact key is absent.

**Notes (Logic & Behavior):**
- Missing keys raise `KeyError`; the lookup does not synthesize defaults.
- Existing keys with `None` or `""` values are returned normally and do not raise.
- Flattened keys are exact string keys such as `"one.two.three.value"`, `"list_test.0"`, or, for a YAML document whose root is a list, strings such as `"0.testing_1.env.username"`.
- When `flatten=False`, a nested value such as `env["config"]["with_default"]` can be read through the returned plain dictionary, while `"config.with_default"` is not a key.

#### Method: `EnvYAML.__contains__`

**Signature:**
```python
def __contains__(self, item: object) -> bool: ...
```

**Description:** Supports `item in env` and `item not in env`.

**Returns:** `True` if `item` is an exact key in the current resolved configuration mapping; otherwise `False`.

**Notes (Logic & Behavior):** Membership reflects the active storage shape. In flattened mode, dotted descendants participate in membership checks; in non-flattened mode, only the available top-level and non-flattened keys are considered.

### Component: Defaulted lookup and key enumeration

#### Method: `EnvYAML.get`

**Signature:**
```python
def get(self, key: object, default: object = None) -> object: ...
```

**Description:** Dictionary-style lookup with a fallback value.

**Parameters:**
- `key`: exact configuration key to retrieve.
- `default`: value returned only when `key` is absent. Defaults to `None`.

**Returns:** The stored value for `key` if present; otherwise `default`.

**Notes (Logic & Behavior):**
- The method follows normal `dict.get` semantics.
- Present falsey values are not replaced by the fallback. A present `None` value returns `None`, and a present empty string returns `""`, even when a non-`None` default was supplied.

#### Method: `EnvYAML.keys`

**Signature:**
```python
def keys(self): ...
```

**Description:** Returns a normal dictionary key-view object over the current resolved configuration mapping.

**Returns:** A `dict_keys`-style view, not a list. It includes every key currently available through exact lookup, including environment-backed keys when included and flattened YAML descendant keys when `flatten=True`.

### Component: Exporting the current configuration

#### Method: `EnvYAML.export`

**Signature:**
```python
def export(self) -> dict: ...
```

**Description:** Exports the current resolved configuration mapping as a plain Python `dict`.

**Returns:** A shallow top-level copy of the current configuration dictionary.

**Notes (Logic & Behavior):**
- The returned object is a standalone top-level dictionary, so adding or removing top-level keys on the exported object does not replace the container held by the `EnvYAML` instance.
- The copy is shallow: nested dictionaries and lists inside the exported dictionary are the same ordinary container objects stored as configuration values; they are not recursively deep-copied.
- The exported key/value shape matches the instance’s construction mode: flattened by default, or non-flattened when `flatten=False` was used.
- Because the mapping API exposes the full assembled snapshot, `export()` can include process environment entries, `.env` entries, keyword overrides, and YAML-derived entries according to the constructor options and loaded files.

## Template string formatting

`envyaml` can render Python-style `{name}` placeholders in values that have already been loaded into an `EnvYAML` configuration object. This is a runtime convenience layer separate from YAML environment interpolation: `$VAR` and `${VAR}` are resolved while loading YAML, while `{...}` placeholders are only processed when `format()` is called.

### Component: Public formatting entry point

**Import Path**: `from envyaml import EnvYAML`

The package root re-exports `EnvYAML`; this package-root import is the public usage form for constructing the configuration object and calling its formatting method.

#### Method: `EnvYAML.format`

**Signature:**
```python
def format(self, key, **kwargs): ...
```

**Parameters:**
- `key` (`str` in normal use): the exact configuration key to retrieve from the already assembled config mapping.
- `**kwargs`: named formatting arguments passed to the stored value’s `.format(**kwargs)` method. The API exposes no positional formatting arguments, fallback value, default mapping, mutation flag, or repository-specific formatting options.

**Returns:**
- The result of looking up the stored value for `key` and calling `value.format(**kwargs)` on it. It is intended for string values and normally returns a formatted string, but the method does not require or coerce the value to `str`; any object with a compatible `.format` method can be used, and incompatible values fail naturally.

**Raises:**
- `KeyError` if `key` is not present in the resolved configuration mapping.
- Exceptions raised by the underlying `.format(**kwargs)` call propagate unchanged. For example, missing placeholder names in a string follow normal Python `str.format` behavior; the method does not catch, wrap, or normalize those errors.

**Notes (Logic & Behavior):**
- Lookup semantics are identical to `env[key]`: `format()` reads from the same already-loaded config storage and uses the same key space.
- Key availability therefore depends on the active storage mode. With the default `flatten=True`, nested YAML values can be formatted through dotted keys such as `"format.test_a"` or `"database.insert"`. With `flatten=False`, dotted descendant keys are not created, so callers must address whatever top-level values exist in the stored mapping.
- The method is a thin passthrough: it performs no type checking, no string coercion, no missing-key fallback, no placeholder defaulting, and no mutation of the stored configuration value.
- Formatting happens after file loading, dotenv/environment merging, YAML parsing, and `$...` / `${...}` interpolation. Curly-brace placeholders are preserved during loading and are only interpreted by this method.

**Example:**
```yaml
format:
  test_a: "{key_1}.{key_2}"
```

```python
from envyaml import EnvYAML

env = EnvYAML("tests/env.test.yaml", env_file="tests/test.env")
rendered = env.format("format.test_a", key_1=1, key_2=2)
# rendered == "1.2"
```

A multi-line or SQL-like value can be handled the same way: if the stored value contains `INSERT INTO "{table}" ...`, then `env.format("database.insert", table="users")` returns the formatted string while leaving the original config entry unchanged.

## Environment passthrough utilities

`envyaml` provides two distinct ways to work with process environment state: it can copy environment variables into an `EnvYAML` configuration snapshot during construction, and it can return the live `os.environ` mapping directly for callers that need raw environment access.

### Component: public import surface

**Import Path**: `from envyaml import EnvYAML` *(canonical public form)*

The package root must re-export `EnvYAML` from the implementation module so package-root imports work. After `import envyaml`, the class should also be available as `envyaml.EnvYAML`, but the primary documented and exercised import form is `from envyaml import EnvYAML`.

#### Class: `EnvYAML`

**Signature:**
```python
class EnvYAML:
    def __init__(
        self,
        yaml_file=None,
        env_file=None,
        include_environment=True,
        strict=True,
        flatten=True,
        **kwargs
    ): ...
```

### Component: environment-backed configuration snapshot

`include_environment` controls whether process environment variables participate in the assembled configuration mapping.

**Parameter:**
- `include_environment` (`bool`, default `True`): when true, construction seeds the internal configuration from a plain snapshot of the current process environment. When false, process environment variables are not copied into the configuration mapping.

**Behavior contract:**
- With `include_environment=True`, an environment variable present at construction time becomes a normal configuration entry and can be read through the regular mapping API, for example `env["ENV_VAR"]`.
- The copied environment is only the first assembly layer. Values from a selected `.env` file, explicit constructor `**kwargs`, and loaded YAML content are merged later and may override keys that originally came from `os.environ`.
- The snapshot used for configuration lookup is separate from the live environment. Later mutations to `os.environ` are not reflected in already-copied config entries; use `EnvYAML.environ()` for live state.
- With `include_environment=False`, environment variables are absent from the config snapshot unless supplied by another layer such as `.env`, `**kwargs`, or YAML. This flag does not disable `.env` loading, keyword overrides, YAML loading, or the raw-environment accessor.
- Environment-derived entries share the same internal mapping as every other resolved setting, so membership checks, `get()`, `keys()`, and `export()` observe them only when they are present in the assembled configuration.

**Raises:**
- The constructor has no environment-passthrough-specific exception. Normal construction errors still apply, including file I/O failures, strict-mode `ValueError`s, and `ModuleNotFoundError` if YAML support is unavailable.

### Component: live process environment accessor

#### Static method: `EnvYAML.environ`

**Signature:**
```python
@staticmethod
def environ(): ...
```

**Returns:**
- The live `os.environ` mapping object representing the current process environment, not a copied dictionary and not the assembled `EnvYAML` configuration.

**Behavior contract:**
- `environ` is a static method and must be callable both as `EnvYAML.environ()` and through an instance such as `env.environ()`.
- The returned mapping is independent of `include_environment`. Even an instance constructed with `include_environment=False` can still access the current process environment through `environ()`.
- Because this accessor returns live process state, it is the correct API when callers need to coordinate with other code that reads or mutates `os.environ`; use normal config lookup when callers need the resolved configuration snapshot.

### Component: mapping access to included environment entries

#### Method: `EnvYAML.__getitem__`

**Signature:**
```python
def __getitem__(self, key): ...
```

**Parameters:**
- `key`: configuration key or environment variable name to retrieve from the assembled configuration snapshot.

**Returns:**
- The stored value for `key` from the assembled mapping.

**Raises:**
- `KeyError` if `key` is not present in the assembled mapping. In particular, an OS environment variable that was not copied because `include_environment=False` must not be resolved by falling back to live `os.environ` during item lookup.

**Notes:**
- `__contains__`, `get()`, `keys()`, and `export()` operate on the same assembled mapping. `export()` returns a dictionary copy of that mapping, so environment-derived entries appear in the export only when they were included or later supplied by another configuration layer.

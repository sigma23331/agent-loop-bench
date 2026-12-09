Implement the Python repository from scratch in `/workspace/sphinx-pyproject` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`sphinx-pyproject` is a small Python library for Sphinx projects that want to keep documentation settings in `pyproject.toml` instead of duplicating them in `conf.py`. Its main interface is the `SphinxConfig` class, which reads project metadata and Sphinx options from a `pyproject.toml` file and makes them available in a form that Sphinx can consume directly.

In practice, the library sits between Python packaging metadata and Sphinx configuration. It pulls documentation-facing fields such as project name, version, description, and author from standardized project metadata, then combines them with freeform values from `[tool.sphinx-pyproject]`. A `conf.py` file can either inject those values into its module namespace with `globalns=globals()` or access them explicitly through the object's mapping interface. The package also supports an alternate compatibility mode for projects that still store metadata under `[tool.poetry]`.

Major workflows include:
- **Loading Sphinx settings from `pyproject.toml`** so `conf.py` can stay minimal.
- **Deriving core documentation metadata** from `[project]` (PEP 621) or, in compatibility mode, `[tool.poetry]`.
- **Exposing arbitrary Sphinx options as a mapping** for direct lookup and selective override in `conf.py`.
- **Validating configuration early** by rejecting missing tables, unsupported dynamic metadata, and malformed author declarations with explicit errors.

This repository is therefore primarily a configuration bridge library for Python documentation builds, with `conf.py` integration as its central user workflow.

## Pyproject-based Sphinx loading

`sphinx_pyproject.SphinxConfig` is the public entry point for loading Sphinx-facing configuration from a `pyproject.toml` file. Construction resolves the input path, decodes TOML, derives the core project metadata needed by Sphinx, and exposes the `[tool.sphinx-pyproject]` table for normal mapping access and optional `conf.py` namespace injection.

### Component: `sphinx_pyproject.SphinxConfig` entry point

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**Parameters:**
- `pyproject_file`: path to the `pyproject.toml` file. The path is converted to an absolute `PathPlus` before parsing; missing-table error messages include this resolved path.
- `globalns`: optional mutable namespace, normally `globals()` from `conf.py`. If provided, it is updated during construction.
- `style`: metadata style selector. Supported values are exactly `"pep621"` and `"poetry"`; the default is `"pep621"`.

**Construction behavior:**
- Parses TOML via `dom_toml` using the pure TOML decoder.
- For `style="pep621"`, reads required metadata from `[project]`; for `style="poetry"`, reads it from `[tool.poetry]`.
- Populates exactly four metadata attributes on the instance: `name: str`, `version: str`, `description: str`, and `author: str`.
- Captures `[tool.sphinx-pyproject]` as the backing store for the mapping interface. If that table is absent, the mapping is empty.
- Freeform keys are not mirrored as instance attributes. For example, a TOML key such as `project` or `copyright` under `[tool.sphinx-pyproject]` is accessed with `config["project"]` or through `globalns`, not as `config.project`.

### Component: mapping surface for loaded Sphinx settings

`SphinxConfig` implements `collections.abc.Mapping[str, Any]` over exactly the parsed `[tool.sphinx-pyproject]` table. The mapping contains whatever keys that table declares, including metadata-like Sphinx names such as `project`, `author`, or `copyright` when they are present there. These mapping entries are separate from the parser-derived attributes; therefore `config.author` is the normalized project author, while `config["author"]` is the raw freeform value from `[tool.sphinx-pyproject]` if that key exists.

**Methods:**
```python
def __getitem__(self, item) -> Any: ...
def __len__(self) -> int: ...
def __iter__(self) -> Iterator[str]: ...
```

- `__getitem__` returns the raw TOML-decoded value for `item` from `[tool.sphinx-pyproject]` with no extra normalization or coercion. Strings, booleans, lists, and other decoded TOML values should round-trip as parsed. Missing keys raise `KeyError` with normal dictionary lookup semantics.
- `__len__` returns the number of keys in `[tool.sphinx-pyproject]`.
- `__iter__` yields the keys of `[tool.sphinx-pyproject]`; inherited mapping operations such as membership tests and `format_map(config)` follow from that key/value surface.

### Component: optional `conf.py` namespace injection

When `globalns` is not `None`, construction updates the supplied namespace with both parsed metadata and freeform Sphinx settings:

1. the parsed metadata dictionary, including `name`, `version`, `description`, and `author`;
2. every key/value pair from `[tool.sphinx-pyproject]`.

If the same key appears in both sources, the `[tool.sphinx-pyproject]` value wins in the injected namespace because it is applied second. This allows a `conf.py` to receive standard Sphinx names such as `project`, `author`, `copyright`, `extensions`, or `language` directly from the freeform table while still retaining normalized metadata attributes on the `SphinxConfig` instance.

### Component: entry-point errors

**Raises:**
- `ValueError` if `style` is unknown. The message is exactly:
  ```text
  'style' argument must be one of: pep621, poetry
  ```
- `dom_toml.parser.BadConfigError` if the selected metadata table is missing:
  - default PEP 621 mode: message starts with `No 'project' table found in ` followed by the resolved path;
  - Poetry mode: message starts with `No 'tool.poetry' table found in ` followed by the resolved path.
- `dom_toml.parser.BadConfigError` if required metadata is absent after parsing. For missing `name`, `version`, or `description`, the message is:
  ```text
  Either '<key>' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
  ```
  For missing author information, the message is:
  ```text
  Either 'authors/maintainers' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
  ```
  These post-parse validation messages use the literal wording `'project' table` even when the selected style is Poetry.

Parser-specific normalization and author-format validation are supporting behavior for this loading entry point and are documented with the metadata parsing abilities; this section’s public contract is the `sphinx_pyproject.SphinxConfig` constructor, its four metadata attributes, its `[tool.sphinx-pyproject]` mapping, and its optional namespace injection behavior.

## Project metadata extraction

This ability derives the core Sphinx-facing project metadata from `pyproject.toml` and exposes it on `SphinxConfig` as normalized instance attributes: `name`, `version`, `description`, and `author`.

### Component: Public metadata contract on `SphinxConfig`

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**Metadata attributes populated by construction:**
- `name: str` — the project name, with underscores replaced by dashes.
- `version: str` — the project version, always exposed as a string.
- `description: str` — the project description, exposed unchanged after validation.
- `author: str` — a human-readable joined string of contributor names only; email addresses are not included.

`style` selects where project metadata is read from. The supported values are exactly:
- `"pep621"` (default): read metadata from the top-level `[project]` table.
- `"poetry"`: read compatible metadata from `[tool.poetry]`.

Construction resolves `pyproject_file` to an absolute path before loading; missing-table errors include that resolved path string.

**Raises:**
- `ValueError` if `style` is unsupported, with the exact message:
  ```text
  'style' argument must be one of: pep621, poetry
  ```
- `dom_toml.parser.BadConfigError` if the selected metadata table is absent or required metadata cannot be derived. Missing table messages are:
  ```text
  No 'project' table found in <resolved-path>
  ```
  for default PEP 621 mode, and
  ```text
  No 'tool.poetry' table found in <resolved-path>
  ```
  for Poetry mode.
- `dom_toml.parser.BadConfigError` if any required metadata field is missing after parsing. For `name`, `version`, or `description`, the exact message pattern is:
  ```text
  Either '<key>' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
  ```
  For missing author information, the exact message is:
  ```text
  Either 'authors/maintainers' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
  ```
  These required-field messages intentionally mention the `'project' table` even when the selected style is `"poetry"`.

### Component: Metadata source and normalization rules

#### PEP 621 mode (`style="pep621"`)

The default metadata source is `[project]`. `SphinxConfig` consumes only these documentation-facing fields:
- `name`: must be a string; the exposed value replaces every `_` with `-` and does not perform broader package-name normalization.
- `version`: may be a string or integer TOML value; the exposed value is `str(version)`.
- `description`: must be a string and is exposed unchanged.
- `authors` or `maintainers`: used to derive the `author` attribute.

Author selection is observable and order-sensitive:
- If `authors` is present, it is used.
- `maintainers` is used only when `authors` is absent.
- The two lists are not merged, and `maintainers` does not override `authors`.

For PEP 621 author entries, only each table's `name` value contributes to `SphinxConfig.author`; email-only entries are ignored. Contributor names are joined into a natural-language string, e.g. `"Alice and Bob"` or `"Alice, Bob and Carol"`. If a contributing name contains a comma, construction raises `BadConfigError` with the exact message form:
```text
The 'project.authors[<idx>].name' key cannot contain commas.
```
where `<idx>` is the zero-based position in the selected author list. If no usable names remain, construction raises:
```text
The 'project.authors' key cannot be empty.
```

#### Poetry compatibility mode (`style="poetry"`)

In Poetry mode, `SphinxConfig` reads the same logical metadata fields from `[tool.poetry]` and still exposes the same four attributes: `name`, `version`, `description`, and `author`.

Poetry `authors` and `maintainers` follow the same precedence rule as PEP 621: `authors` wins when present, and `maintainers` is only a fallback when `authors` is absent. Author strings contribute only when they match the `Name <email>` shape. The extracted and stripped `Name` part is used; the email part is discarded. Strings that do not match that shape are ignored, and if no usable names are extracted the same empty-author error is raised:
```text
The 'project.authors' key cannot be empty.
```

### Component: Interaction with mapping access and namespace injection

The metadata fields are instance attributes on `SphinxConfig`; they are not mapping entries by default. Mapping access such as `config["language"]` is reserved for keys from `[tool.sphinx-pyproject]`, unless a metadata-like key is explicitly duplicated in that freeform table.

Freeform `[tool.sphinx-pyproject]` settings do not change `config.name`, `config.version`, `config.description`, or `config.author`. If `globalns` is supplied, the constructor injects parsed metadata and then freeform settings into that namespace, so a freeform key with the same name can overwrite the injected global value while leaving the instance attributes unchanged.

### Component: Supporting parser roles

`ProjectParser` and `PoetryProjectParser` are the parser helpers behind the two supported styles. For this ability, their required role is to produce the normalized metadata dictionary consumed by `SphinxConfig`; the public reconstruction contract is the `SphinxConfig` constructor behavior, attributes, normalization rules, and exceptions described above.

## Conf.py namespace injection

This ability lets a Sphinx `conf.py` populate module-level configuration variables by constructing `SphinxConfig` with `globalns=globals()`. The object still exposes parsed metadata and mapping access normally, but the optional `globalns` argument adds a constructor-time side effect: a caller-supplied namespace mapping is updated with parsed project metadata and freeform Sphinx settings.

### Component: `sphinx_pyproject.SphinxConfig` namespace population

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**Parameters:**
- `pyproject_file`: path to the `pyproject.toml` file. Default: `"../pyproject.toml"`.
- `globalns`: optional mutable mapping to mutate in place, typically the result of `globals()` in `conf.py`. Any object supporting mapping-style `.update(...)` is sufficient; it does not need to be an actual module globals dictionary. If `None`, no namespace injection is performed.
- `style`: metadata parser style. Supported values are exactly `"pep621"` and `"poetry"`; default is `"pep621"`.

**Injected namespace contract:**
When `globalns` is provided, construction updates the supplied mapping in place after the file has been loaded and required metadata has been validated. The update order is:

1. normalized metadata returned by the selected project parser
2. every key/value from `[tool.sphinx-pyproject]`

Collisions are resolved by this order: a key from `[tool.sphinx-pyproject]` overwrites the same key from metadata in the injected namespace. The constructor does not return a new namespace mapping.

For the supported parser styles, the normalized metadata keys injected by the first update are `name`, `version`, `description`, and `author`. These are also exposed as instance attributes: `config.name`, `config.version`, `config.description`, and `config.author`.

Do not confuse the project metadata key `name` with Sphinx’s conventional `project` variable. `SphinxConfig` does not automatically rename metadata `name` to an injected `project` global. If a `project` global is desired through namespace injection, it must be present as a freeform key in `[tool.sphinx-pyproject]`, or assigned explicitly in `conf.py`, for example `project = config.name`. The repository’s shipped `pyproject.toml` includes `project = "sphinx-pyproject"` in `[tool.sphinx-pyproject]`, so its injected namespace contains both `name` from metadata and `project` from the freeform Sphinx table.

**Failure behavior and raised errors:**
- Parsing and validation occur before namespace mutation. If loading the TOML file, selecting the parser style, finding the required metadata table, or validating required fields fails, the supplied `globalns` is not partially populated by `SphinxConfig`.
- Raises `ValueError` for an unsupported `style`, with the exact message:
  ```python
  "'style' argument must be one of: pep621, poetry"
  ```
- Raises `dom_toml.parser.BadConfigError` for missing project metadata tables or required fields, using the same validation rules as normal `SphinxConfig` construction.

### Component: Relationship to object access and mapping access

Namespace injection is separate from the object’s public access patterns:

- Attribute access (`config.name`, `config.version`, `config.description`, `config.author`) reads normalized project metadata.
- Mapping access (`config[key]`, iteration, membership, and `len(config)`) is backed only by `[tool.sphinx-pyproject]`.
- Injected globals are the union of normalized metadata and freeform Sphinx settings, with freeform settings taking precedence on duplicate keys.

This distinction matters for examples such as:

```python
from sphinx_pyproject import SphinxConfig

config = SphinxConfig("../pyproject.toml", globalns=globals())

# Available as injected metadata after successful construction:
author
version

# Sphinx's project variable can be assigned explicitly from metadata:
project = config.name
```

If a project stores Sphinx-specific names directly in `[tool.sphinx-pyproject]`, they can also be accessed through the mapping and injected as globals:

```python
project = config["project"]
extensions = config["extensions"]
extensions.append("sphinx.ext.autodoc")
```

The `config["project"]` form is valid only when `project` is actually declared in `[tool.sphinx-pyproject]`; metadata fields are not automatically available through the mapping interface.

### Component: `conf.py` usage pattern

The supported `conf.py` pattern is to construct the configuration object near the top of the file:

```python
from sphinx_pyproject import SphinxConfig

config = SphinxConfig("../pyproject.toml", globalns=globals())
```

After construction succeeds, Sphinx can see injected names as ordinary module globals. Callers may still explicitly rebind or derive values from `config` when that is clearer, when a Sphinx variable has a different conventional name than the metadata key, or when a mutable freeform setting will be modified after loading. Namespace injection happens only during construction; there is no separate post-load injection method.

## Mapping access to freeform settings

`sphinx-pyproject` exposes arbitrary Sphinx options from `[tool.sphinx-pyproject]` through the `SphinxConfig` object as a standard read-only mapping. This mapping surface is for freeform Sphinx settings only; normalized project metadata remains available as attributes unless the same names are explicitly duplicated in the freeform table.

### Component: `sphinx_pyproject.SphinxConfig` mapping interface

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**Mapping scope:**
The mapping content is exactly the parsed entries from `[tool.sphinx-pyproject]`:

- `__iter__`, `__len__`, `keys()`, `items()`, `values()`, membership checks, `dict(config)`, and mapping-based formatting all operate on that freeform table and nothing else.
- Metadata attributes such as `config.name`, `config.version`, `config.description`, and `config.author` are excluded from the mapping unless the user also declares those keys under `[tool.sphinx-pyproject]`.
- If `[tool.sphinx-pyproject]` is missing, or if it is present but contains no keys, the mapping is empty and `len(config) == 0`.
- Freeform values are exposed as parsed TOML values without additional normalization. String, boolean, and list values should remain observable as, for example, `"en"`, `False`, and `["_templates"]`.

Construction still requires valid project metadata for the selected `style`; a file containing only freeform Sphinx settings is not enough to create a usable `SphinxConfig` instance. Metadata validation errors are raised during construction before mapping access is possible.

### Component: Key lookup

#### `SphinxConfig.__getitem__`

**Signature:**
```python
def __getitem__(self, item: str) -> Any: ...
```

**Behavior:**
Returns the parsed TOML value associated with `item` in `[tool.sphinx-pyproject]`.

Examples of valid freeform lookups include:

- `config["language"] == "en"`
- `config["package_root"] == "sphinx_pyproject"`
- `config["github_repository"] == "sphinx-pyproject"`
- `config["templates_path"] == ["_templates"]`
- `config["add_module_names"] is False`

**Raises:**
- `KeyError` when `item` is not a key in the freeform table.

**Notes:**
Because the object implements the standard mapping protocol, consumers may also pass it to APIs such as `str.format_map`; substitutions are resolved from freeform keys only.

### Component: Size, iteration, membership, and conversion

#### `SphinxConfig.__len__`

**Signature:**
```python
def __len__(self) -> int: ...
```

**Behavior:**
Returns the number of keys declared in `[tool.sphinx-pyproject]`. A missing or explicitly empty freeform table has length `0`; a table with one freeform key has length `1`; a table with four freeform keys has length `4`.

#### `SphinxConfig.__iter__`

**Signature:**
```python
def __iter__(self) -> Iterator[str]: ...
```

**Behavior:**
Iterates over the freeform table’s keys in the order provided by the parsed TOML mapping. This order is therefore also reflected by inherited mapping operations such as `keys()`, `items()`, and `dict(config)`.

**Membership and conversion contracts:**
- `key in config` checks whether `key` is a freeform setting name; it does not search values or metadata attributes.
- `dict(config)` produces a plain dictionary containing exactly the freeform table entries, preserving their parsed values and key order.
- A setting such as `html_theme_options` is absent from the mapping unless it appears under `[tool.sphinx-pyproject]`, even if similarly named variables are later assigned in `conf.py`.

### Component: Interaction with namespace injection

Passing `globalns=globals()` to the constructor is a separate side effect from the mapping interface. The namespace receives parsed metadata followed by freeform settings, but this injection does not change what the `SphinxConfig` mapping contains. The mapping remains freeform-only whether or not `globalns` is supplied.

The mapping layer is read-only: `SphinxConfig` implements the `Mapping` interface, not a mutable mapping API. Item assignment, deletion, and update-style mutation are not part of the public contract. If caller code intends to modify a list-like configuration value after loading, it should first retrieve and bind that value explicitly, for example `extensions = config["extensions"]`, then mutate or replace the local variable as needed for Sphinx configuration code.

## PEP 621 parsing and normalization

This ability is the default metadata path used by `SphinxConfig`: it reads the PEP 621 `[project]` table, validates the fields needed by Sphinx, normalizes them into strings, and exposes the result as `name`, `version`, `description`, and `author` attributes.

### Component: Entry-point behavior via `SphinxConfig(style="pep621")`

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**PEP 621 behavior:**
- `style="pep621"` is the default and selects metadata from the top-level `[project]` table.
- The input path is resolved before parsing; missing-table errors report the resolved path using POSIX separators.
- A valid PEP 621 configuration must provide parseable values for `name`, `version`, `description`, and either `authors` or `maintainers`.
- On success, the normalized metadata is assigned to:
  - `config.name: str`
  - `config.version: str`
  - `config.description: str`
  - `config.author: str`

**Raises:**
- `ValueError` if `style` is not registered. The message is exactly:
  ```text
  'style' argument must be one of: pep621, poetry
  ```
- `dom_toml.parser.BadConfigError` if `[project]` is absent, with message:
  ```text
  No 'project' table found in {resolved_path.as_posix()}
  ```
- `dom_toml.parser.BadConfigError` if `name`, `version`, or `description` is absent after parsing, including when supplied only through unsupported dynamic metadata. The message for each missing key is:
  ```text
  Either '<key>' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
  ```
- `dom_toml.parser.BadConfigError` if no normalized author value is available:
  ```text
  Either 'authors/maintainers' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
  ```
- `TypeError` for invalid scalar metadata types. `name` and `description` must be strings; `version` must be a string or integer. Type mismatches are not silently coerced.

### Component: PEP 621 normalization rules

The exported `ProjectParser` is the supporting parser used for this default style. Its effective metadata field set is exactly `name`, `version`, `description`, and `author`; user-facing construction normally goes through `SphinxConfig` rather than direct parser calls.

#### `name`

`project.name` must be a string. The exposed value replaces underscores with dashes only:

- `"foo_bar"` becomes `"foo-bar"`
- no full PEP 508 normalization is applied

#### `version`

`project.version` may be a string or an integer. The exposed value is always `str(version)`, so an integer TOML value such as `1` becomes `"1"`. Other types, such as floats or booleans, raise `TypeError` during parsing.

#### `description`

`project.description` must be a string and is exposed unchanged as `config.description`.

#### `author`

The author string is derived from PEP 621 author/maintainer arrays:

- If the `authors` key exists, it is used and `maintainers` is not consulted, even if the `authors` entries later prove unusable.
- If `authors` is absent and `maintainers` exists, `maintainers` is used as the fallback source.
- Entries are expected to be mapping-like author tables. Only the optional `name` field contributes to the final string; email-only entries are ignored.
- Missing, empty, or otherwise falsey names are filtered out before joining.
- If no usable names remain, parsing raises `dom_toml.parser.BadConfigError` with exactly:
  ```text
  The 'project.authors' key cannot be empty.
  ```
- If a usable entry’s name contains a comma, parsing raises `dom_toml.parser.BadConfigError` with the position-specific message:
  ```text
  The 'project.authors[{idx}].name' key cannot contain commas.
  ```
- Multiple names are joined into a human-readable string using the same formatting as `domdf_python_tools.words.word_join`, for example `"Alice and Bob"` or `"Alice, Bob and Carol"`.

### Component: Observable result

For a minimal valid PEP 621 file such as:

```toml
[project]
name = "foo_bar"
version = 1
description = "Description"

[[project.authors]]
name = "Alice"
```

`SphinxConfig(path)` exposes `name == "foo-bar"`, `version == "1"`, `description == "Description"`, and `author == "Alice"`. The same author normalization applies when the file supplies `[[project.maintainers]]` instead of `[[project.authors]]`, provided `authors` is absent.

## Poetry metadata compatibility

Poetry compatibility lets callers load documentation metadata from a legacy `[tool.poetry]` table instead of a PEP 621 `[project]` table. The public workflow is still construction of `SphinxConfig`; `style="poetry"` changes only the metadata source and Poetry author-string normalization, while the exposed attributes and freeform `[tool.sphinx-pyproject]` mapping behavior remain the same.

### Component: Public entry point for Poetry mode

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**Poetry-specific parameter contract:**
- `style="poetry"` selects metadata from `[tool.poetry]`.
- `style="pep621"` remains the default and selects `[project]`.
- Any other style raises `ValueError` with the exact message:
  ```python
  "'style' argument must be one of: pep621, poetry"
  ```

**Resulting public attributes:**
A successful Poetry-mode load populates the same metadata attributes as the default mode:
- `name: str`
- `version: str`
- `description: str`
- `author: str`

For example, with:
```toml
[tool.poetry]
name = "foo"
version = "1.2.3"
description = "desc"
authors = ["Person <example@email.com>"]
```
`SphinxConfig(path, style="poetry")` exposes `name == "foo"`, `version == "1.2.3"`, `description == "desc"`, and `author == "Person"`.

**Raises:**
- `dom_toml.parser.BadConfigError` if the TOML document has no `[tool.poetry]` table. The message begins with:
  ```python
  "No 'tool.poetry' table found in"
  ```
- `dom_toml.parser.BadConfigError` if required metadata cannot be produced after parsing. Poetry mode uses the same final required-field checks as the standard path. Missing `name`, `version`, or `description` raises the exact message form:
  ```python
  "Either '<key>' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'."
  ```
  Missing usable author information raises:
  ```python
  "Either 'authors/maintainers' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'."
  ```

### Component: Accepted `[tool.poetry]` metadata inputs

Poetry mode requires metadata under `[tool.poetry]`; it does not auto-detect or fall back to `[project]` when `style="poetry"` is supplied.

Required fields are the Poetry-table equivalents of the standard metadata fields:
- `name`
- `version`
- `description`
- either `authors` or `maintainers`

When both `authors` and `maintainers` are present, `authors` takes precedence. `maintainers` is used only when `authors` is absent.

The standard field normalization still applies in Poetry mode:
- `name` must be a string and underscores are replaced with dashes.
- `version` may be a string or integer and is exposed as `str(version)`.
- `description` must be a string and is exposed unchanged.

Freeform Sphinx settings remain independent of the metadata style: `[tool.sphinx-pyproject]` is still the source for mapping keys and optional namespace injection.

### Component: Poetry author-string normalization

Poetry `authors` and `maintainers` entries are expected as strings shaped like:
```toml
authors = ["Name <email@example.com>"]
```

Only entries containing a matchable `<...>` email part contribute to the final `author` value. The parser extracts the text before the angle-bracketed email as the name, strips surrounding whitespace from the extracted name and email, and does not include the email address in `SphinxConfig.author`. A space before `<` is not required, and no email-address validation is performed beyond the presence of the angle-bracketed portion.

Multiple usable names are joined with the same human-readable joining rule as the standard metadata path, e.g. two names become `"Alice and Bob"` and three names become `"Alice, Bob and Carol"`.

Malformed or unmatched author strings are ignored rather than accepted as bare names. If every entry is ignored, or if the remaining extracted names are empty, construction raises `BadConfigError` with:
```python
"The 'project.authors' key cannot be empty."
```

After conversion to names, the standard author validation still applies. In particular, a name containing a comma raises `BadConfigError` with the exact message form:
```python
"The 'project.authors[<idx>].name' key cannot contain commas."
```

### Component: Supporting parser roles

Internally, Poetry compatibility is handled by a Poetry-specific parser that shares the standard metadata parser’s normalization and validation rules while changing table lookup and author-string conversion. These parser classes are support infrastructure for `SphinxConfig(style="poetry")`; the required public contract for this ability is the constructor behavior, exposed attributes, and errors described above.

## Configuration validation and error reporting

This ability is the defensive layer for `pyproject.toml` loading: `SphinxConfig` rejects unsupported parser styles, missing metadata namespaces, unavailable required metadata, and malformed author data before exposing a usable configuration object.

### Component: Constructor-level validation in `SphinxConfig`

**Import Path**: `from sphinx_pyproject import SphinxConfig`

#### Class: `sphinx_pyproject.SphinxConfig`

**Signature:**
```python
class SphinxConfig(Mapping[str, Any]):
    def __init__(
        self,
        pyproject_file: PathLike = "../pyproject.toml",
        *,
        globalns: Optional[MutableMapping] = None,
        style: str = "pep621",
    ) -> None: ...
```

**Validation timing and scope:**
Validation happens during construction. If validation fails, construction raises and callers should not receive a partially usable `SphinxConfig` instance. These errors concern project metadata; absence of `[tool.sphinx-pyproject]` is not an error and simply leaves the mapping of freeform Sphinx settings empty when metadata validation succeeds.

**Supported styles:**
- `style="pep621"` selects metadata from `[project]`.
- `style="poetry"` selects metadata from `[tool.poetry]`.
- Any other style raises `ValueError` with exactly:
  ```text
  'style' argument must be one of: pep621, poetry
  ```

After the TOML file is decoded and a supported style is selected, construction follows this observable sequence: select the metadata namespace, normalize/derive the four required fields, then verify the parsed keys `name`, `version`, `description`, and `author` are present.

**Raises:**
- `ValueError` for an unknown `style`, with the exact message above.
- `dom_toml.parser.BadConfigError` for missing metadata tables, missing required parsed fields, empty author results, and comma-containing author names.
- `TypeError` for metadata values with unsupported types, as described below.

### Component: Missing metadata namespace errors

The selected metadata style determines which table must exist:

- In default PEP 621 mode, a file with no `[project]` table raises `BadConfigError` with message form:
  ```text
  No 'project' table found in <path>
  ```
- In Poetry mode, a file with no `[tool.poetry]` table raises `BadConfigError` with message form:
  ```text
  No 'tool.poetry' table found in <path>
  ```

The `<path>` portion is the resolved pyproject path rendered in POSIX form.

### Component: Required parsed-field enforcement

After namespace-specific parsing, `SphinxConfig` requires these parsed metadata fields:

- `name`
- `version`
- `description`
- `author`

If any of `name`, `version`, or `description` is unavailable after normalization, construction raises `BadConfigError` with exactly this message pattern, substituting the missing key with its Python `repr`:
```text
Either '<key>' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
```

If no parsed `author` field is available, construction raises exactly:
```text
Either 'authors/maintainers' was not declared in the 'project' table or it was marked as 'dynamic', which is unsupported by 'sphinx-pyproject'.
```

The wording refers to the `'project' table` even when `style="poetry"`; do not change it to mention `tool.poetry` for these required-field errors. The package does not resolve PEP 621 `dynamic` metadata; a required field that is not statically available follows the same missing-field error path.

### Component: Author validation rules

`ProjectParser` and `PoetryProjectParser` are the supporting parsers used behind `SphinxConfig`; for this validation contract, their observable role is to derive the single parsed `author` field before the constructor performs required-field checks.

For PEP 621 metadata:
- Author derivation uses `authors` when present.
- `maintainers` is used only as a fallback when `authors` is absent.
- Only each entry's `name` contributes to the final author string; entries with only `email` are ignored for author-name output.
- A name containing a comma raises `BadConfigError` with exact message form:
  ```text
  The 'project.authors[<idx>].name' key cannot contain commas.
  ```
  where `<idx>` is the zero-based position in the selected author/maintainer list.
- If no usable names remain, construction raises `BadConfigError` with exactly:
  ```text
  The 'project.authors' key cannot be empty.
  ```

For Poetry metadata:
- The same `authors`-then-`maintainers` precedence applies within `[tool.poetry]`.
- Author entries contribute only when they match the Poetry-style `Name <email>` form; the exposed author value uses the extracted and stripped name.
- Malformed or unmatched Poetry author strings do not get a custom format error. If no valid names are extracted, the shared empty-author error is raised:
  ```text
  The 'project.authors' key cannot be empty.
  ```

### Component: Type-related validation constraints

The normalized metadata exposed by a successful `SphinxConfig` must satisfy these type rules:

- `name` must be a string; underscores are normalized elsewhere, but non-string names raise `TypeError`.
- `description` must be a string; non-string descriptions raise `TypeError`.
- `version` may be a string or an integer and is always exposed as a string on success.

For unsupported metadata types, the raised `TypeError` uses the parser's path-oriented message form, for example:
```text
Invalid type for 'project.name': expected <class 'str'>, got <class 'int'>
```
The missing-field `BadConfigError` messages above are for unavailable parsed keys, not for values that are present with an invalid type.

Implement the Python repository from scratch in `/workspace/plette` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`plette` is a Python library for working with `Pipfile` and `Pipfile.lock` as structured data instead of raw TOML and JSON. It targets the Pipfile ecosystem used by tools such as Pipenv, providing typed models for package sources, dependency sections, scripts, Python version requirements, and lockfile metadata so applications can read, inspect, modify, validate, and write these files programmatically.

The repository is centered on a small public Python API: `plette.Pipfile` and `plette.Lockfile`. These models load from file-like objects, normalize common Pipfile conventions such as the required source section, convert nested content into dataclass-backed objects, and serialize back to TOML or normalized JSON. The library also supports lockfile-oriented workflows such as generating lockfile metadata from a Pipfile, computing the Pipfile hash used for freshness checks, and testing whether an existing lockfile is up to date. A minimal `python -m plette` entry point is included for quick parse-and-validate checks on a file, but the primary interface is the Python API.

Major workflows include:
- Loading Pipfiles and lockfiles into typed models for inspection and editing.
- Accessing standard sections such as sources, packages, dev packages, scripts, requires, and lockfile metadata through structured objects.
- Validating and normalizing nested dependency, source, hash, and script definitions during model construction.
- Emitting updated Pipfiles and lockfiles back to disk, including lockfile generation and hash-based freshness checks.

## Pipfile model I/O

This ability provides the public `Pipfile` model for reading Pipfile TOML from file-like objects, normalizing the required source list, preserving TOMLKit-backed package formatting where possible, and writing the model back as TOML.

### Component: Public `Pipfile` model and file I/O

#### Class: `Pipfile`

**Import Path**: primary public form `from plette import Pipfile`; also available as `from plette.pipfiles import Pipfile`. The implementation symbol is `src.plette.pipfiles.Pipfile`.

**Signature:**
```python
@dataclass
class Pipfile(BaseModel):
    sources: SourceCollection
    packages: Optional[PackageCollection] = None
    dev_packages: Optional[PackageCollection] = None
    requires: Optional[Requires] = None
    scripts: Optional[ScriptCollection] = None
    pipfile: Optional[PipfileSection] = None
    pipenv: Optional[Pipenv] = None
```

**Object shape and normalization:**
- `Pipfile` uses the normal dataclass constructor; `sources` is required unless constructing through `Pipfile.load(...)`, which supplies it from TOML or from the default source.
- The TOML `[[source]]` section is exposed as `sources`, normalized to a source-list wrapper. The `source` property is a compatibility alias returning the same object.
- The `[packages]` section is validation-checked but remains in its original mapping/TOMLKit shape on the `Pipfile` instance. For example, loading `flask = { version = "*" }` and `jinja2 = '*'` leaves `p.packages` comparable to `{"flask": {"version": "*"}, "jinja2": "*"}`.
- `pipenv`, when present, is normalized to a `Pipenv` object. Missing optional sections remain absent/`None` and are removed from the normalized dictionary form when empty.
- Unknown top-level sections become additional attributes on the returned `Pipfile`; they are treated as package-category collections. In this repository version, a loaded `[dev-packages]` section follows that unknown-section path and is attached under the dashed attribute name used by the TOML section.

#### Classmethod: `src.plette.pipfiles.Pipfile.load`

**Signature:**
```python
@classmethod
def load(cls, f, encoding=None): ...
```

**Parameters:**
- `f`: file-like object with `read()`.
- `encoding`: optional text encoding. With `None`, `read()` must produce text. When set, `read()` is expected to produce bytes and the content is decoded with that encoding before TOML parsing.

**Returns:** a `Pipfile` instance.

**Raises:** TOML parse exceptions from `tomlkit.loads` are not wrapped. Model validation exceptions, including `plette.models.ValidationError`, also propagate unchanged.

**Behavior contract:**
- The loader parses TOML with TOMLKit and maps the TOML key `source` to the model field `sources`.
- If the input has no `source` section, the returned model always contains a default PyPI source inserted before the existing document content:
  - `name = "pypi"`
  - `url = "https://pypi.org/simple"`
  - `verify_ssl = true`
- Default-source insertion preserves existing TOMLKit values for the original document, so package scalar style and comments can survive a later dump.
- Additional top-level TOML sections not accepted by the dataclass constructor are attached to the resulting object as package-category attributes rather than discarded.

#### Property: `src.plette.pipfiles.Pipfile.source`

**Signature:**
```python
@property
def source(self): ...
```

**Returns:** the exact same object as `self.sources`.

**Behavior contract:** This is the singular Pipfile-section alias for callers that use `pipfile.source` instead of `pipfile.sources`.

#### Method: `src.plette.pipfiles.Pipfile.dump`

**Signature:**
```python
def dump(self, f, encoding=None): ...
```

**Parameters:**
- `f`: writable file-like object with `write()`.
- `encoding`: optional output encoding. With `None`, `write()` receives a text string. When set, the TOML text is encoded first and `write()` receives bytes.

**Returns:** no explicit value; serialized TOML is written to `f`.

**Raises:** serialization errors from TOMLKit propagate. The dump path expects the normalized data to contain a `default` package section; if it is absent, the underlying mapping operation raises `KeyError`.

**TOML output contract:**
- Dumping starts from the model’s normalized dictionary form, then emits TOML with TOMLKit.
- Only these top-level name translations are applied for Pipfile output:
  - `_meta["sources"]` becomes top-level `source` / `[[source]]`.
  - `default` becomes top-level `packages`.
- Other normalized top-level keys are copied through unchanged. In particular, a `develop` key is not renamed back to `dev-packages`, and metadata other than `sources` is not emitted as a `[requires]` section by this method.
- Successful dumps produce TOML text with a trailing newline. For the generated/default source block, the observable key order is `name`, `verify_ssl`, then `url`.
- Style preservation is limited to TOMLKit values retained from the loaded document; for example, an existing package value written with single quotes and an inline comment remains in that style when the corresponding TOMLKit value is reused.

#### Method: `src.plette.pipfiles.Pipfile.get_hash`

**Signature:**
```python
def get_hash(self): ...
```

**Returns:** a hash object with at least `name == "sha256"` and `value` containing the hex digest.

**Behavior contract:** `src.plette.pipfiles.Pipfile.get_hash` hashes the normalized `to_dict()` representation, not the original TOML bytes. The canonical payload is JSON serialized with sorted keys and compact separators `(",", ":")`, UTF-8 encoded, and digested with SHA-256. The result is returned through the repository’s hash model, so it can be compared with lockfile metadata hashes.

## Lockfile model I/O

This ability reads `Pipfile.lock` JSON into the structured `Lockfile` model and writes a lockfile model back to JSON with lockfile-specific key normalization. The public workflow is `Lockfile.load(...)` for file-handle input and `Lockfile.dump(...)` for JSON output; `DCJSONEncoder` is the supporting encoder used by dumping.

### Component: Lockfile model, loading, and lifecycle

#### Class: `src.plette.lockfiles.Lockfile`

**Import Path**: canonical public import `from plette import Lockfile`; module import `from plette.lockfiles import Lockfile` is also supported.

**Signature:**
```python
@dataclass
class Lockfile(BaseModel):
    _meta: Optional[Meta]
    default: Optional[dict] = field(default_factory=dict)
    develop: Optional[dict] = field(default_factory=dict)
```

`Lockfile` represents the top-level `Pipfile.lock` object. Construction runs dataclass field validation, then `__post_init__()` assigns `self.meta = self._meta`, so normally constructed or loaded instances expose validated metadata through `lockfile.meta`.

**Construction and coercion behavior:**
- `_meta` must be mapping-shaped for normal construction; despite the optional annotation, `None` is not a usable shape for validated lockfile I/O.
- `validate_meta(value)` accepts either a raw metadata mapping or a wrapper mapping containing `"_meta"`; in the wrapper case it unwraps `value["_meta"]`.
- Metadata key `"pipfile-spec"` is renamed to `pipfile_spec` before constructing a `Meta` object.
- `default` is normalized by converting each package value with positional `Package(spec)`. A plain string such as `"*"` becomes a `Package` whose version is `"*"`; a mapping such as `{ "version": "*" }` is stored as the `Package.version` value. `develop` has no corresponding validation hook in this class and is not normalized symmetrically during construction.

##### `src.plette.lockfiles.Lockfile.load`

**Signature:**
```python
@classmethod
def load(cls, fh, encoding=None): ...
```

**Parameters:**
- `fh`: readable file-like object.
- `encoding`: optional text encoding. When `None`, JSON is read with `json.load(fh)`. When provided, the method reads bytes, decodes with `fh.read().decode(encoding)`, and parses with `json.loads(...)`.

**Returns:** a new `Lockfile` built from the parsed JSON mapping.

**Raises:** JSON parsing errors and model validation errors are not wrapped. Invalid metadata spec versions propagate from `Meta` validation, including `ValueError('Only pipefile-spec version 6 is supported')`.

##### `src.plette.lockfiles.Lockfile.meta`

**Signature:**
```python
@property
def meta(self): ...

@meta.setter
def meta(self, value): ...
```

The getter returns `self._meta`. The setter simply assigns `self._meta = value`; it performs no validation or coercion. After normal `Lockfile(...)` construction or `Lockfile.load(...)`, this property is a typed `Meta` object because validation has already run. The exposed metadata schema used by callers includes `meta.hash`, `meta.requires`, and `meta.sources`.

##### `src.plette.lockfiles.Lockfile.is_up_to_date`

**Signature:**
```python
def is_up_to_date(self, pipfile): ...
```

Returns `self.meta.hash == pipfile.get_hash()`. The comparison therefore follows `Hash.__eq__` semantics: hash digest values determine equality.

### Component: Dumping and JSON output shape

##### `src.plette.lockfiles.Lockfile.dump`

**Signature:**
```python
def dump(self, fh): ...
```

**Parameters:**
- `fh`: writable text file-like object.

**Returns:** no meaningful return value; JSON is written to `fh`.

`dump()` serializes with `json.dump(self, fh, cls=DCJSONEncoder)`. It does not accept an `encoding` parameter, and it does not request indentation, sorting, custom separators, or a trailing newline. “Normalized” here means structural normalization of keys and nested values, not pretty-printed formatting. After writing, it assigns `self.meta = self._meta` again, preserving the alias property.

Successful dumping assumes the instance has validated lockfile metadata shaped like a `Meta` object: `_meta` must provide `pipfile_spec`, `hash`, and `sources`. During encoding, a missing `develop` section is supplied as `{}`, and missing `_meta.requires` is supplied as `{}` only after `_meta` itself exists. Incomplete metadata shapes can therefore raise ordinary runtime errors such as `TypeError` or `KeyError` rather than producing partial JSON.

**Dumped JSON schema:**
- Top-level keys include `"_meta"`, `"default"`, and `"develop"` for normal lockfiles.
- `_meta.pipfile_spec` is emitted as `_meta["pipfile-spec"]`.
- `_meta.hash` is emitted as a one-entry mapping, e.g. `{ "sha256": "<digest>" }`.
- `_meta.sources` is emitted as the raw source list, not as `{ "sources": [...] }`.
- Empty nested dictionaries, `None`, and empty strings are dropped before final section defaults are added.
- `default` and `develop` package sections are flattened by replacing each package object/mapping with its `version` value. Thus a package loaded from a plain string emits as that string; a package whose internal `version` value is itself a dict emits that dict.

### Component: Metadata snapshot creation from a Pipfile

##### `src.plette.lockfiles.Lockfile.with_meta_from`

**Signature:**
```python
@classmethod
def with_meta_from(cls, pipfile, categories=None): ...
```

**Parameters:**
- `pipfile`: a Pipfile-like object exposing `get_hash()` and `sources`; `requires` is read with `getattr(pipfile, "requires", {})`.
- `categories`: optional iterable of category names.

**Returns:** a `Lockfile` instance whose metadata is a snapshot of the Pipfile at call time.

The generated metadata contains:
- `hash`: copied from `pipfile.get_hash().__dict__` and later validated into a `Hash`.
- `pipfile-spec`: the current lockfile spec value `6`.
- `requires`: a JSON-safe copy of `getattr(pipfile, "requires", {})`.
- `sources`: copied from `asdict(pipfile.sources)`, yielding a plain list payload that later validates into a `SourceCollection`.

The snapshot is detached from later Pipfile mutations: changing the original Pipfile requirements or sources does not mutate `lockfile.meta`.

Category selection follows the repository’s literal attribute-lookup behavior. If `categories is None`, the method attempts to read `getattr(pipfile, "packages", {})` for `default` and `getattr(pipfile, "dev-packages", {})` for `develop`; note the hyphenated `"dev-packages"` attribute name is used literally, not `dev_packages`. With an explicit `categories` iterable, `"default"` and `"packages"` select `packages`, `"develop"` and `"dev-packages"` select the same literal hyphenated `"dev-packages"` attribute, and any other category is looked up with `getattr(pipfile, category, {})`.

In this repository version, `with_meta_from()` constructs the returned `Lockfile` through the accepted wrapper-metadata shape, so the metadata snapshot is the reliable observable result. The `default` and `develop` dataclass fields on the returned object are initialized by their default factories unless assigned separately.

### Component: Dataclass-aware lockfile JSON encoder

#### Class: `src.plette.lockfiles.DCJSONEncoder`

**Import Path**: canonical module import `from plette.lockfiles import DCJSONEncoder`; source-tree compatibility import `from src.plette.lockfiles import DCJSONEncoder` may also resolve when the repository root is importable. It is not re-exported by `from plette import ...`.

`DCJSONEncoder` is a `json.JSONEncoder` subclass used by `Lockfile.dump()` to convert dataclass-backed models into the lockfile JSON schema.

##### `src.plette.lockfiles.DCJSONEncoder.default`

**Signature:**
```python
def default(self, o): ...
```

For dataclass objects, `default()` converts the object to a temporary dictionary representation, rewrites lockfile-specific keys and nested metadata shapes, drops empty values, flattens `default`/`develop` package sections to their `version` payloads, adds required empty-section defaults as described above, and returns the JSON-ready mapping. These transformations apply to the temporary serialized dictionary, not to the original dataclass object. Non-dataclass objects are delegated to the base `json.JSONEncoder.default()` implementation.

## Structured Pipfile sections

This ability describes how a `Pipfile` exposes top-level sections: required sources are converted to typed source collections, selected settings such as `[pipenv]` are modeled, package sections are validated without always changing their stored runtime shape, and non-standard dependency categories can be attached as package collections.

### Component: Public section imports and `Pipfile` fields

**Import Path**: `from plette import Pipfile` or `from plette.pipfiles import Pipfile`

#### Class: `Pipfile`

**Signature:**
```python
@dataclass
class Pipfile(BaseModel):
    sources: SourceCollection
    packages: Optional[PackageCollection] = None
    dev_packages: Optional[PackageCollection] = None
    requires: Optional[Requires] = None
    scripts: Optional[ScriptCollection] = None
    pipfile: Optional[PipfileSection] = None
    pipenv: Optional[Pipenv] = None
```

`Pipfile` is the top-level structured container. Construction and loading run dataclass validation hooks, but validation and storage are not identical for every field:

- `sources` is always normalized to a `SourceCollection`. `Pipfile.load(...)` reads the TOML `source` section, renames it to the `sources` field, and the `source` property returns the same object as `sources`.
- `pipenv`, when present, is normalized to a `Pipenv` instance.
- `packages` is validated by attempting to build a `PackageCollection(value)`, but the stored `Pipfile.packages` value remains the original mapping. For example, loading `[packages] flask = { version = "*" }; jinja2 = '*'` leaves `p.packages == {"flask": {"version": "*"}, "jinja2": "*"}`.
- `requires`, `scripts`, and `pipfile` are declared standard fields, but this version does not coerce them into their model classes when they are loaded through `Pipfile.load(...)`; TOML table-like mappings may be stored directly.
- Top-level TOML sections whose names are not dataclass fields are attached to the loaded instance under their original section name and wrapped as `PackageCollection`. This includes dashed names such as `dev-packages`, which are attached as an attribute with that exact name, while the Pythonic field `dev_packages` remains separate unless explicitly constructed.

**Naming boundary:** TOML uses canonical section names such as `source`, `packages`, and `dev-packages`. The model field for sources is plural `sources`, with `source` as a read-only alias property. Extra or dashed package categories are preserved under their original names for attribute lookup via `getattr(pipfile, "dev-packages")` or similar. The runtime `Pipfile` class in this version is attribute-based; it does not provide a verified `pipfile[...]` or `pipfile.get(...)` mapping API.

#### Constant: `PIPFILE_SECTIONS`

**Import Path**: `from plette.pipfiles import PIPFILE_SECTIONS`

`PIPFILE_SECTIONS` is a public mapping of recognized canonical section names to model classes:

- `"sources"`: `SourceCollection`
- `"packages"`: `PackageCollection`
- `"dev-packages"`: `PackageCollection`
- `"requires"`: `Requires`
- `"scripts"`: `ScriptCollection`
- `"pipfile"`: `PipfileSection`
- `"pipenv"`: `Pipenv`

Use this as the repository’s advertised list of standard Pipfile sections, not as a promise that every section is stored as that class after loading.

### Component: Source and package section wrappers

**Import Path**: `from plette.models import SourceCollection, PackageCollection`

#### Class: `SourceCollection`

**Signature:**
```python
@dataclass
class SourceCollection(BaseModel):
    sources: List[Source]
```

`SourceCollection` wraps the `[[source]]` list. During validation, each dictionary element is converted into `Source(**value)`, existing `Source` objects are preserved, and unsupported element types are skipped rather than rejected.

**Collection behavior:**
- Iteration yields the stored `Source` objects.
- `len(collection)` returns the number of stored sources.
- `collection[index]` with an integer returns a `Source`; `collection[slice]` returns a new `SourceCollection`.
- `del collection[index_or_slice]` deletes from the underlying source list.
- Slice assignment replaces the corresponding slice directly.
- Non-slice assignment does **not** replace by index. If the assigned value is a `Source`, it is appended; if it is a `list`, the list is extended into the collection; otherwise a `TypeError` is raised.
- Unsupported item access also raises an exception rather than returning a default. The implementation’s invalid mutation `TypeError` message uses the misspelled text form `Unextepcted type ...`.

Mutating a `Source` obtained by indexing mutates the stored object, so `pipfile.source[0].verify_ssl = False` affects later serialization.

#### Class: `PackageCollection`

**Signature:**
```python
@dataclass
class PackageCollection(BaseModel):
    packages: List[Package]
```

Despite the annotation, the Pipfile-facing behavior is mapping-shaped when initialized with a mapping. `PackageCollection({"jinja2": "*"})` stores a `packages` mapping where `packages["jinja2"]` is a `Package` with `version == "*"`. Values that are dictionaries are converted with `Package(**value)`; non-dictionary values are converted with `Package(version=value)`.

This wrapper is used directly for arbitrary extra package categories loaded from a Pipfile. Standard `[packages]` is only validated through this wrapper and remains the raw mapping on `Pipfile.packages`.

### Component: Other standard section models

**Import Path**: `from plette.models import Requires, Pipenv, PipfileSection, ScriptCollection`

#### Class: `Requires`

**Signature:**
```python
@dataclass
class Requires(BaseModel):
    python_version: Optional[str] = None
    python_full_version: Optional[str] = None
```

Represents Python version constraints. Either field may be provided independently, both may be provided together, and omitted fields remain `None`.

#### Class: `Pipenv`

**Signature:**
```python
@dataclass
class Pipenv(BaseModel):
    allow_prereleases: Optional[bool] = False
    install_search_all_sources: Optional[bool] = True
```

Represents `[pipenv]` settings. Both fields must be actual booleans when supplied. Invalid values raise `plette.models.ValidationError` with exact messages:

- `allow_prereleases must be a boolean`
- `install_search_all_sources must be a boolean`

#### Classes: `ScriptCollection` and `PipfileSection`

`ScriptCollection` is the named holder for `[scripts]` data in the section schema. `PipfileSection` is the placeholder model for `[pipfile]`. For this ability, their observable role is that they are recognized standard section types; no additional collection protocol is required here.

### Component: Serialization-facing section shape

`Pipfile.to_dict()` produces the normalized dictionary form consumed by hashing and lockfile generation:

- `_meta.requires` comes from `pipfile.requires` when present.
- `_meta.sources` comes from the `SourceCollection` data.
- `default` comes from `pipfile.packages`.
- `develop` comes from the attribute named exactly `dev-packages` when present.
- Extra attached categories are emitted under their existing names.
- `pipenv` is excluded from this normalized output.
- Empty dictionaries, `None`, and empty strings are removed recursively, so absent or empty sections may disappear from the returned dictionary.

When dumping back to TOML, the normalized source data is emitted as top-level `source`, and `default` is emitted as `packages`; extra categories retain their category names.

## Lockfile metadata and package sections

This ability models the lockfile `_meta` block and the standard lockfile dependency sections, converting lockfile JSON names such as `pipfile-spec` into Python attributes while preserving the JSON shape needed for `Pipfile.lock` output.

### Component: Public metadata model: `Meta`

**Import Path**: `from plette.models import Meta`

#### Class: `src.plette.models.Meta`

**Signature:**
```python
@dataclass
class Meta(BaseModel):
    hash: Hash
    pipfile_spec: str
    requires: Requires
    sources: SourceCollection
```

`Meta` represents the lockfile `_meta` object. Direct construction with `Meta(...)` runs the standard model validators, so raw lockfile-shaped nested values are coerced into the exposed nested models.

**Field behavior:**
- `hash` becomes a `Hash` object. Accepted shapes include a direct `Hash` constructor mapping such as `{"name": "sha256", "value": "..."}`, a one-entry lockfile mapping such as `{"sha256": "..."}`, or a line string such as `"sha256:..."`.
- `pipfile_spec` is annotated as `str` but is validated by `int(value) == 6`. Values equivalent to `6` are preserved as provided; unsupported numeric versions raise `ValueError('Only pipefile-spec version 6 is supported')`. Non-integer-like values propagate the normal `int(...)` conversion `ValueError`.
- `requires` is constructed as `Requires(value)`, not by recursively unpacking the mapping. This means a raw `{}` becomes `Requires(python_version={}, python_full_version=None)`.
- `sources` becomes a `SourceCollection` containing typed source entries.

`Meta.hash` must be a `Hash` object compatible with lockfile freshness checks, since `Lockfile.is_up_to_date(pipfile)` compares `self.meta.hash` to `pipfile.get_hash()`.

#### Classmethod: `src.plette.models.Meta.from_dict`

**Signature:**
```python
@classmethod
def from_dict(cls, d: dict) -> "Meta": ...
```

**Parameters:**
- `d`: a lockfile-style metadata mapping.

**Returns:**
- A new `Meta` instance.

**Behavior:**
- Rewrites only the top-level metadata keys by replacing `-` with `_`, then delegates to normal `Meta(...)` construction.
- The primary lockfile key mapping is `pipfile-spec` -> `pipfile_spec`.
- Nested objects such as `hash`, `requires`, and `sources` are not recursively rewritten by `from_dict`; they are handled by the normal `Meta` validators described above.
- The same `pipfile_spec` validation applies through this constructor, including `ValueError('Only pipefile-spec version 6 is supported')` for unsupported spec versions.

A metadata payload with `hash={"sha256": digest}`, `pipfile-spec=6`, `requires={}`, and a list of source dictionaries must produce a `Meta` whose `hash.name == "sha256"` and whose `sources` is a `SourceCollection`.

### Component: Lockfile metadata exposure and loading

`Lockfile` stores metadata in the `_meta` dataclass field and exposes a `meta` property alias. The property getter returns `self._meta`; the setter assigns `self._meta = value`. After lockfile construction, loading, or dumping, callers should be able to access metadata as `lockfile.meta.hash`, `lockfile.meta.requires`, and `lockfile.meta.sources`.

Lockfile JSON loading parses the file content and constructs the dataclass from the parsed mapping. That construction is where section coercion happens:
- `_meta` is validated by `validate__meta(self, value)`, which delegates to the instance method `validate_meta(self, value)`.
- `validate_meta` accepts either the raw metadata mapping or a wrapper mapping containing an `_meta` key. If the metadata uses `pipfile-spec`, it is renamed to `pipfile_spec` before `Meta(**value)` is constructed.
- Invalid metadata spec versions therefore fail through both direct `Meta.from_dict(...)` use and lockfile construction/loading.

### Component: Package section normalization

The lockfile model has standard `default` and `develop` sections, but their in-memory construction is intentionally asymmetric in this repository version.

**Class shape:**
```python
@dataclass
class Lockfile(BaseModel):
    _meta: Optional[Meta]
    default: Optional[dict] = field(default_factory=dict)
    develop: Optional[dict] = field(default_factory=dict)
```

`default` is normalized by `validate_default(self, value)`. It accepts a mapping of package name to either a lockfile package mapping or a plain version string, and returns a mapping of package name to `Package` objects. For example, both `{"flask": {"version": "*"}}` and `{"jinja2": "*"}` are accepted, and the latter becomes equivalent to `Package("*")`.

There is no dedicated `validate_develop()` method in this repository version. `develop` is still part of the dataclass and is handled during JSON encoding, but it is not normalized on construction by a parallel validator.

### Component: Serialization back to lockfile JSON

Lockfile dumping uses a dataclass-aware JSON encoder to restore lockfile JSON field names and compact package values:
- `_meta.pipfile_spec` is emitted as `_meta["pipfile-spec"]`.
- `_meta.hash` is emitted as a one-entry mapping, e.g. `{"sha256": "..."}`.
- `_meta.sources` is emitted as the raw source list rather than as a nested `SourceCollection` object.
- Empty nested dictionaries, `None`, and empty strings are removed before output.
- `default` and `develop` sections are flattened by reading each package entry’s `version` value, so normalized entries such as `{"version": "*"}` serialize as plain `"*"`.
- If `develop` is absent from the encoded structure, it is added as `{}`.
- If `_meta.requires` is absent after empty-value removal, it is added as `{}`.

### Component: Generation-time metadata and extra sections

`Lockfile.with_meta_from(pipfile, categories=None)` builds a lockfile-shaped snapshot from a Pipfile. The generated metadata includes the Pipfile hash, spec version `6`, the Pipfile requirements, and detached source entries. Later mutation of the source Pipfile’s requirements or sources must not mutate the generated lockfile metadata.

When `categories is None`, generation includes the standard package groups as `default` and `develop`. When categories are supplied, names are interpreted as follows:
- `"default"` or `"packages"` populate the lockfile `default` section.
- `"develop"` or `"dev-packages"` populate the lockfile `develop` section.
- Any other category name is copied as an additional top-level JSON-safe section in the generated lockfile data.

Generated lockfile data must always contain both `default` and `develop`, defaulting omitted sections to `{}`. Metadata validation must continue to accept both raw metadata mappings and wrapper mappings containing `_meta`, since generated lockfile construction relies on that compatibility. Extra generated categories are plain JSON-safe top-level sections; only `default` is explicitly normalized into `Package` objects by the lockfile validator described above.

## Dependency and source entry models

This ability defines the reusable leaf models for Pipfile and lockfile entries: hashes, package indexes, individual package specs, Python version requirements, and `[pipenv]` options. These models are dataclass-backed and run constructor-time validation through the shared model validation mechanism; repository-defined validation failures use `ValidationError`, which subclasses `ValueError`.

### Component: Hash entries

#### Class: `Hash`

**Import Path**: `from plette.models import Hash`

Repository symbol: `src.plette.models.Hash`, with members `src.plette.models.Hash.from_hash`, `src.plette.models.Hash.from_dict`, `src.plette.models.Hash.from_line`, and `src.plette.models.Hash.as_line`.

**Signature:**
```python
@dataclass
class Hash(BaseModel):
    name: str
    value: str
```

**Behavior:**
- Represents one named digest, such as a lockfile `_meta.hash` entry.
- `name` must be a `str`; otherwise construction raises `ValueError("Hash.name must be a string")`.
- `value` must be a `str`; otherwise construction raises `ValueError("Hash.value must be a string")`.
- Equality is only defined against another `Hash`. Comparing to any other type raises `TypeError(f"cannot compare Hash with {type(other).__name__!r}")`.
- Equality compares digest `value` only, not the algorithm `name`.

**Methods:**
```python
@classmethod
def Hash.from_hash(cls, ins) -> "Hash": ...
```
Builds a `Hash` from a hashlib-style object by using `ins.name` and `ins.hexdigest()`. For example, an MD5 object for `b"foo"` produces `name == "md5"` and `value == "acbd18db4cc2f85cedef654fccc4a4d8"`.

```python
@classmethod
def Hash.from_dict(cls, value) -> "Hash": ...
```
Accepts either a mapping such as `{"md5": "..."}` or a string in `"name:value"` form. A mapping contributes its first key/value pair; a string is split on the first colon. No additional digest-format validation is performed beyond constructing `Hash`.

```python
@classmethod
def Hash.from_line(cls, value) -> "Hash": ...
```
Accepts the same public shapes as `from_dict`: a `"name:value"` string or a one-entry-style mapping.

```python
def Hash.as_line(self) -> str: ...
```
Returns the exact string `"{self.name}:{self.value}"`.

### Component: Source/index entries

#### Class: `Source`

**Import Path**: primary `from plette.models import Source`; also supported through `from plette import models` then `models.Source`.

Repository symbol: `src.plette.models.Source`, with property `src.plette.models.Source.url_expanded`.

**Signature:**
```python
@dataclass
class Source(BaseModel):
    name: str
    verify_ssl: bool
    url: str
```

**Behavior:**
- Models one `[[source]]` package index entry.
- `verify_ssl` must be a real `bool`; values such as `1` are invalid. Invalid values raise `ValidationError("verify_ssl: must be of boolean type")`.
- Required dataclass fields are still required by normal construction; omitting `url` raises the normal missing-argument `TypeError` before field validation can validate `verify_ssl`.

**Property:**
```python
@property
def Source.url_expanded(self) -> str: ...
```
Returns `os.path.expandvars(self.url)`. Environment variables embedded in the URL are expanded according to `os.path.expandvars`; unset variables remain unchanged, e.g. `$PASS` remains `$PASS` when it is not present in the environment.

### Component: Individual package dependency specs

#### Class: `Package`

**Import Path**: `from plette.models import Package`

Repository symbol: `src.plette.models.Package`.

**Signature:**
```python
@dataclass
class Package(BaseModel):
    version: str | dict | None = "*"
    specifiers: object | None = None
    editable: bool | None = None
    extras: list[str] | None = None
    path: str | None = None
```

**Behavior:**
- Represents one dependency entry from a Pipfile or lockfile package section.
- Positional construction follows dataclass field order: `Package("*")` sets `version` to `"*"`; `Package({"version": "*"})` stores that dict unchanged as the `version` field.
- Keyword-unpacked dictionaries populate named fields instead. For example, `Package(path=".", editable=True)` leaves `version` to be normalized and preserves `editable is True`.
- `version` accepts `str` and `dict` unchanged. `None` is normalized to `"*"`. Any other type raises `ValidationError(f"Unknown type {type(value)} for version")`.
- `extras` must be either `None` or a list whose every item is a string. A plain string, or a list containing non-strings such as `{}` or `1`, raises `ValidationError("Extras must be a list or None")`; because `ValidationError` is a `ValueError`, callers may catch either type.
- `specifiers` exists as a stored field but has no additional observable validation contract in this ability.

### Component: Python requirement and pipenv option models

#### Class: `Requires`

**Import Path**: `from plette import models` then `models.Requires`; `from plette.models import Requires` is also available from the package submodule.

**Signature:**
```python
@dataclass
class Requires(BaseModel):
    python_version: str | None = None
    python_full_version: str | None = None
```

**Behavior:**
Models Python version constraints from Pipfile and lockfile metadata. Either `python_version`, `python_full_version`, or both may be supplied independently; omitted fields remain `None`. No extra type validation is applied by this model.

#### Class: `Pipenv`

**Import Path**: `from plette.models import Pipenv`; also used through Pipfile normalization of the `[pipenv]` section.

**Signature:**
```python
@dataclass
class Pipenv(BaseModel):
    allow_prereleases: bool | None = False
    install_search_all_sources: bool | None = True
```

**Behavior:**
- Models supported `[pipenv]` options.
- `allow_prereleases` defaults to `False` and must be a `bool`; otherwise it raises `ValidationError("allow_prereleases must be a boolean")`.
- `install_search_all_sources` defaults to `True` and must be a `bool`; otherwise it raises `ValidationError("install_search_all_sources must be a boolean")`.

### Component: Cross-model integration notes

These leaf models are consumed by higher-level Pipfile, lockfile, and collection wrappers. `Source` entries are wrapped by source collections and lockfile metadata, `Package` entries are created from package-section values either as `Package(version=value)` for simple values or `Package(**value)` for mapping specs, `Requires` appears in Pipfile and `_meta.requires`, and `Hash` is used for lockfile metadata and freshness comparisons. Public code should import these classes from `plette.models` or access the submodule as `plette.models`; internal `src.plette.models.*` names identify the repository symbols but are not the tested import paths.

## Collection wrappers for nested data

This ability covers the collection wrappers that normalize nested Pipfile data for dependency groups, source lists, and script sections. The concrete classes named by the repository metadata as `src.plette.models.PackageCollection` and `src.plette.models.SourceCollection` are public through `plette.models`; construction runs the shared `BaseModel` validation lifecycle, so their `validate_packages` and `validate_sources` hooks apply automatically during initialization.

### Component: Package group normalization

#### Class: `PackageCollection`

**Import Path**: `from plette.models import PackageCollection`

**Signature:**
```python
@dataclass
class PackageCollection(BaseModel):
    packages: List[Package]

# effective constructor
def PackageCollection(packages): ...
```

**Parameters:**
- `packages`: normally a mapping of package name to package specification. Accepted package specification shapes are the same shapes consumed by `Package`: a raw version value such as `"*"`, or a mapping such as `{ "version": "*" }` with fields for `Package`.

**Returns / normalized state:**
- A `PackageCollection` instance whose `.packages` attribute is a mapping from package name to `Package` objects when constructed from a dict.
- Despite the dataclass annotation spelling `List[Package]`, the observable Pipfile-facing contract is mapping-oriented: use `collection.packages[package_name]` to access a normalized package entry. No list-style iteration or indexing API is part of the `PackageCollection` contract in this repository version.

**Raises:**
- No collection-specific validation exception is added for mapping input.
- Exceptions from nested `Package` construction propagate, including `ValidationError` for invalid package field values and normal dataclass `TypeError` for malformed keyword mappings.

**Notes (Logic & Behavior):**
- For each item in a package mapping, a dict value is interpreted as keyword fields for `Package`; any non-dict value is interpreted as the package `version`.
- If `packages` is not a dict, the value is left unchanged by the collection validator. The tested/public dependency-section path is the dict-shaped path.
- `PackageCollection` is used for Pipfile `[packages]`, `[dev-packages]`, and extra package-category sections attached during Pipfile loading.

### Component: Source list wrapper with list-style access

#### Class: `SourceCollection`

**Import Paths**:
- Primary: `from plette.models import SourceCollection`
- Also supported through module access: `from plette import models` then `models.SourceCollection(...)`

**Signature:**
```python
@dataclass
class SourceCollection(BaseModel):
    sources: List[Source]

# effective constructor
def SourceCollection(sources): ...
```

**Parameters:**
- `sources`: an iterable containing source entries. Each supported entry is either a raw mapping with `Source` fields (`name`, `url`, `verify_ssl`) or an existing `Source` object.

**Returns / normalized state:**
- A `SourceCollection` instance whose `.sources` attribute is a list of `Source` objects.
- Raw source dictionaries are converted to `Source` instances. Existing `Source` instances are preserved. Unsupported element types are silently dropped during normalization instead of raising.

**Raises:**
- Nested `Source` validation errors propagate; for example, a non-boolean `verify_ssl` raises `ValidationError("verify_ssl: must be of boolean type")`.
- Normal list errors such as `IndexError` can occur for out-of-range integer indexing. Unsupported access or assignment shapes may raise `TypeError`, but exact error text is not part of the public contract.

**Methods:**
```python
def __iter__(self): ...
def __getitem__(self, key): ...
def __len__(self): ...
def __setitem__(self, key, value): ...
def __delitem__(self, key): ...
```

**Method behavior:**
- `__iter__()` iterates over the normalized `Source` objects in `.sources`.
- `__len__()` returns the number of stored sources.
- `__getitem__(key)` supports:
  - integer keys, returning the `Source` at that position;
  - slice keys, returning a new `SourceCollection` containing the sliced sources, not a raw list.
- `__setitem__(key, value)` has intentionally nonstandard assignment behavior:
  - slice assignment replaces that slice of `.sources` with `value`;
  - non-slice assignment does **not** replace the item at the supplied index. If `value` is a `Source`, it is appended. If `value` is a list, its elements are extended onto the collection. Other values raise `TypeError`.
- `__delitem__(key)` deletes from the underlying source list and supports the same key shapes accepted by Python list deletion, including slices.

**Notes (Logic & Behavior):**
- Mutating a `Source` returned by integer indexing mutates the object stored in the collection, so changes are visible through later equality checks and serialization paths.
- `SourceCollection` is the wrapper used by `Pipfile.sources` / `Pipfile.source` and by lockfile metadata `Meta.sources`, so the same list-like behavior applies in both Pipfile and lockfile metadata workflows.

### Component: Script section wrapper

`ScriptCollection` is the script-section counterpart to the package and source wrappers. It is a dataclass-backed `BaseModel` container with a `scripts` field holding a list of `Script` objects and is referenced by the Pipfile section mapping for `[scripts]`. In this repository version it does not define a custom validator, so it does not add the dict-to-`Script` coercion behavior that `PackageCollection` and `SourceCollection` provide; callers that construct it directly should provide already appropriate script entries.

## Script command handling

This ability covers the `Script` model used for Pipfile script entries: it parses a script definition into command/argument parts, exposes those parts through simple accessors, and renders the command as a Windows-shell-compatible command line when needed.

### Component: Script parsing, stored state, and accessors

**Import Path**: `from plette.models import Script`

#### Class: `src.plette.models.Script`

**Signature:**
```python
class Script(BaseModel):
    def __init__(self, script: Union[str, List[str]]) -> None: ...
```

**Role:**
`src.plette.models.Script` is the element model intended for Pipfile `[scripts]` entries and for `ScriptCollection` values. It is a special case among the model classes: it has a custom constructor and does not participate in the normal dataclass `BaseModel.__post_init__` validation flow during construction.

**Parameters and construction behavior:**
- If `script` is a `str`, it is tokenized with `shlex.split(script)` before storage. Quoted command paths and quoted arguments therefore become single parts.
- Otherwise, `script` is treated as an already-split, indexable/sliceable sequence of parts. The normal compatible input is a list of strings, but construction itself does not enforce a clean list-only type check.
- The constructor stores the parsed parts, preserving order, in `self._parts`. The first part is the command and the remaining parts are arguments.
- The constructor does not populate a stable public `.script` attribute; public behavior is exposed through `command`, `args`, `repr`, and `cmdify()`.

**Raises:**
- `IndexError` for empty parsed input, including `Script("")`, because there is no first command part.
- Other invalid non-string/non-sequence inputs are not converted into a `ValidationError` or documented `ValueError`; they fail according to ordinary Python indexing/slicing behavior.

**Representation:**
```python
repr(script) -> str
```
Returns the exact shape `Script([...])`, using the Python `repr` of the stored parts list.

#### Property: `src.plette.models.Script.command`

**Signature:**
```python
@property
def command(self) -> str: ...
```

**Returns:**
The first stored part, i.e. the executable name or command path. For `Script(['python', '-c', "print('hello')"])`, `command` is `'python'`.

#### Property: `src.plette.models.Script.args`

**Signature:**
```python
@property
def args(self) -> List[str]: ...
```

**Returns:**
A list containing all stored parts after the command. For `Script(['python', '-c', "print('hello')"])`, `args` is `['-c', "print('hello')"]`.

### Component: Windows command-line rendering

#### Method: `src.plette.models.Script.cmdify`

**Signature:**
```python
def cmdify(self, extra_args=None) -> str: ...
```

**Parameters:**
- `extra_args`: optional additional arguments. If truthy, its items are appended to the stored parts before rendering; falsy values such as `None` or `[]` leave the command unchanged. The method expects the final rendered parts to be strings.

**Returns:**
A single command-line string suitable for Windows `cmd.exe` / `subprocess.Popen(..., shell=True)` style execution.

**Quoting and escaping contract:**
- Each argument is emitted unchanged when it contains no whitespace. Whitespace means any character matched by `\s`, not only a literal space.
- An argument containing whitespace is wrapped in double quotes.
- Within a quoted argument, literal double quote characters are escaped with a backslash.
- Any run of backslashes immediately before a literal double quote is doubled before the quote escape is added, so Windows command-line parsing preserves the intended quote.
- Backslashes not immediately before a quote are left as ordinary characters.

**Examples:**
```python
Script(['python', '-c', "print('hello world')"]).cmdify()
# 'python -c "print(\'hello world\')"'

Script(['python', '-c', "print('hello world')"]).cmdify(['--verbose'])
# 'python -c "print(\'hello world\')" --verbose'
```

A string-script containing a quoted executable path such as `"C:\\Program Files\\Python36\\python.exe"` is split into a single command part, and `cmdify()` re-quotes that path because it contains whitespace. Arguments containing escaped embedded double quotes are rendered with the escaping rules above.

## Hashing and lockfile freshness

This ability defines the compatibility contract for deriving the canonical Pipfile hash stored in lockfile metadata and for deciding whether an existing lockfile still matches a Pipfile.

### Component: Public entry points

**Import Path**: `from plette import Pipfile, Lockfile` (primary package-level form)

`Pipfile` and `Lockfile` are re-exported by the package root and must be available from `plette`. Submodule imports such as `from plette.pipfiles import Pipfile` and `from plette.lockfiles import Lockfile` may also exist, but the package-level form is part of the public contract.

**Import Path**: `from plette.models import Hash, Meta, Requires`

`Hash` is the digest value object used by `Pipfile.get_hash()` and `_meta.hash`; `Meta` normalizes lockfile metadata; `Requires` is the typed value used for `_meta.requires` after metadata validation.

### Component: Canonical Pipfile hashing

#### `Pipfile.get_hash`

```python
def get_hash(self) -> Hash: ...
```

**Returns:** a `plette.models.Hash` whose `name` is `"sha256"` and whose `value` is the SHA-256 hex digest.

**Behavior:**
- The hash is computed from `self.to_dict()`, not from the original TOML text.
- The dictionary is serialized with JSON key sorting enabled and compact separators equivalent to `(",", ":")`; formatting and TOML comments therefore do not affect the digest.
- The serialized JSON text is UTF-8 bytes before hashing.
- The effective schema is the normalized Pipfile dictionary: sources are nested under `_meta["sources"]`, requirements under `_meta["requires"]`, package dependencies under `default`, development dependencies under `develop`, plus any extra package categories included by `Pipfile.to_dict()`.
- The `[pipenv]` section is excluded from `Pipfile.to_dict()` and therefore excluded from this hash.

### Component: Hash value model

#### `Hash`

```python
@dataclass
class Hash(BaseModel):
    name: str
    value: str
```

`Hash` represents one named digest and is used both for generated Pipfile hashes and for parsed lockfile `_meta.hash` values.

**Constructors and methods:**

```python
@classmethod
def Hash.from_hash(cls, ins) -> Hash: ...

@classmethod
def Hash.from_dict(cls, value) -> Hash: ...

@classmethod
def Hash.from_line(cls, value) -> Hash: ...

def as_line(self) -> str: ...

def __eq__(self, other) -> bool: ...
```

- `Hash.from_hash(ins)` accepts a hashlib-style object and reads `ins.name` and `ins.hexdigest()`.
- `Hash.from_dict(value)` accepts either a mapping such as `{algorithm: digest}` or a string in `"algorithm:digest"` form.
- `Hash.from_line(value)` accepts the same two shapes, preferring the string form first.
- `as_line()` returns exactly `"{self.name}:{self.value}"`.
- Equality is only defined against another `Hash` and compares the digest `value` only; the algorithm `name` is ignored for equality.

**Raises and edge behavior:**
- Constructing `Hash` with a non-string `name` raises `ValueError("Hash.name must be a string")`.
- Constructing `Hash` with a non-string `value` raises `ValueError("Hash.value must be a string")`.
- Comparing a `Hash` to a non-`Hash` raises `TypeError(f"cannot compare Hash with {type(other).__name__!r}")`.
- `from_dict()` and `from_line()` do not wrap parsing failures. Empty mappings, strings without `:`, or values that provide neither the expected mapping nor string operations propagate the native `IndexError`, `ValueError`, or `AttributeError` raised while extracting the pair.

### Component: Lockfile freshness check

#### `Lockfile.is_up_to_date`

```python
def is_up_to_date(self, pipfile) -> bool: ...
```

**Parameters:**
- `pipfile`: a `Pipfile`-compatible object providing `get_hash()`.

**Returns:** `True` if the already-normalized metadata hash equals `pipfile.get_hash()`, otherwise `False`.

**Behavior:**
- The method performs no coercion of `self.meta.hash`; it directly uses `Hash.__eq__` between `self.meta.hash` and the newly computed Pipfile hash.
- A valid lockfile model should therefore have metadata parsed through `Meta`/`Lockfile` validation so `self.meta.hash` is a `Hash` instance. If it is a raw string or mapping, the `Hash` comparison semantics are allowed to raise instead of being normalized here.

### Component: Metadata generation relevant to freshness

#### `Lockfile.with_meta_from`

```python
@classmethod
def with_meta_from(cls, pipfile, categories=None) -> "Lockfile": ...
```

**Parameters:**
- `pipfile`: a `Pipfile` model or compatible object with `get_hash()`, `sources`, and optional dependency/category attributes.
- `categories`: optional iterable of category names to copy. If `None`, the standard dependency categories are copied.

**Returns:** a valid `Lockfile` instance whose metadata is a detached snapshot of the Pipfile state at call time.

**Metadata contract:**
- `_meta["hash"]` is populated from `pipfile.get_hash()` and validates to a `Hash` equal to that digest.
- `_meta["pipfile-spec"]` is set from `PIPFILE_SPEC_CURRENT`, whose value is `6`.
- Metadata validation only accepts lockfile spec version `6`; other versions raise `ValueError('Only pipefile-spec version 6 is supported')`.
- `_meta["sources"]` is copied into a `SourceCollection`-compatible value detached from later mutations to `pipfile.sources`.
- `_meta["requires"]` is copied as JSON-serializable data and then validated into `Requires` using the repository’s metadata coercion behavior. For a Pipfile requirements mapping `{"python_version": "3.7"}`, the resulting metadata object is compatible with `Requires(python_version={"python_version": "3.7"}, python_full_version=None)` rather than an expanded `Requires(python_version="3.7")`.

**Category behavior:**
- With `categories is None`, `packages` becomes the lockfile `default` section and `dev-packages` becomes `develop` when present.
- With explicit categories, `"default"` and `"packages"` populate `default`; `"develop"` and `"dev-packages"` populate `develop`; any other category name creates a same-named top-level lockfile section.
- Missing selected categories do not raise; they are copied as `{}`.
- The returned lockfile always has both `default` and `develop` sections, using `{}` for any section not populated.
- Copied metadata and dependency/category values must not remain live references to mutable Pipfile attributes.

**Compatibility note:** `with_meta_from()` must produce a working `Lockfile` through the same observable path as constructing `Lockfile` with one positional mapping containing an `_meta` key. Consequently, `Lockfile` metadata validation must accept both a raw metadata mapping and a wrapper mapping containing `_meta`.

### Component: Metadata normalization for `_meta.hash`

#### `Meta.from_dict`

```python
@classmethod
def from_dict(cls, d: dict) -> "Meta": ...
```

`Meta.from_dict()` is a metadata-normalization entry point for lockfile-shaped dictionaries. It converts dashed keys such as `pipfile-spec` to underscored dataclass fields before constructing `Meta`.

`Lockfile.load()` and `Lockfile.with_meta_from()` also normalize metadata through `Lockfile` validation; they must support the same key forms for the fields used by freshness checks. In particular, `_meta.hash` may arrive either as lockfile JSON shape `{algorithm: digest}` or as dataclass-like shape `{"name": algorithm, "value": digest}`, and both normalize to `Hash`.

## Lockfile generation from Pipfile

This workflow creates a new `Pipfile.lock` model from a `Pipfile` model by taking a detached snapshot of lockfile metadata and selected dependency categories, then constructing a validated `Lockfile` object that can be inspected, freshness-checked, or dumped as JSON.

### Component: Public generation entry point

**Import Path**: primary public form `from plette import Lockfile, Pipfile`; module-level forms `from plette.lockfiles import Lockfile` and `from plette.pipfiles import Pipfile` are also available.

#### Class: `Lockfile`

Generation is exposed as a classmethod on the public `Lockfile` class.

**Relevant signatures:**
```python
@classmethod
def Lockfile.with_meta_from(cls, pipfile: "Pipfile", categories=None) -> "Lockfile": ...

def Lockfile.dump(self, fh) -> None: ...

def Lockfile.is_up_to_date(self, pipfile: "Pipfile") -> bool: ...
```

##### `Lockfile.with_meta_from(cls, pipfile, categories=None)`

**Parameters:**
- `pipfile`: a `Pipfile`-compatible object exposing `get_hash()`, `sources`, and optionally `requires`, dependency-category attributes, and custom category attributes.
- `categories`: optional iterable of category names to include. `None` means the standard Pipfile dependency categories are selected.

**Returns:**
- A fully constructed `Lockfile` instance, not a raw dictionary. Normal `Lockfile` validation has run before the object is returned.

**Returned object contract:**
- `lockfile.meta` is available immediately and is the same typed metadata object as `lockfile._meta`.
- `lockfile.meta.hash` is a `Hash` object equal to the snapshot returned by `pipfile.get_hash()` at generation time.
- `lockfile.meta.sources` is a `SourceCollection` snapshot of the Pipfile sources. Later mutations to the source Pipfile’s source list do not change the generated lockfile metadata.
- `lockfile.meta.requires` is a `Requires` object. If the source Pipfile has no effective requirements, dumping the lockfile must still emit `_meta.requires` as `{}`. If the source Pipfile stores requirements as the raw mapping `{"python_version": "3.7"}`, the generated typed metadata follows the repository’s existing `Requires` construction behavior: `Requires(python_version={"python_version": "3.7"}, python_full_version=None)`.
- `lockfile.default` and `lockfile.develop` attributes are present as dictionaries on the returned object. Entries in validated standard lockfile dependency sections are represented as `Package` objects keyed by package name.
- The generated metadata uses lockfile spec version `6`, serialized under the JSON key `"pipfile-spec"`.

**Category selection rules:**
- With `categories is None`, the standard Pipfile package groups are selected: `packages` for lockfile `default`, and `dev-packages` for lockfile `develop`.
- With an explicit `categories` iterable, only the built-in aliases are remapped:
  - `"default"` and `"packages"` target the lockfile `default` section.
  - `"develop"` and `"dev-packages"` target the lockfile `develop` section.
  - Any other category name is used verbatim as both the Pipfile attribute name to read and the lockfile section name to create.
- Missing requested categories do not raise `AttributeError`; they are treated as empty mappings.
- Duplicate aliases such as both `"default"` and `"packages"` are accepted and simply assign the same target section; no duplicate-category error is raised.
- The returned lockfile always has `default` and `develop` attributes, even when an explicit category selection does not include one or both standard sections.

**Snapshot and validation behavior:**
- The hash, sources, requirements, and selected category data are copied into detached, JSON-serializable data before model validation. Mutating the original Pipfile after generation must not retroactively change `lockfile.meta.hash`, `lockfile.meta.requires`, or `lockfile.meta.sources`.
- Validation errors from the nested models are not specially wrapped by `with_meta_from`; callers see the underlying model exception.

##### `Lockfile.dump(self, fh)` for generated lockfiles

`dump()` serializes the generated lockfile to JSON through the repository’s dataclass-aware encoder. The observable lockfile JSON shape is:
- top-level metadata key is `"_meta"`;
- metadata hash is emitted as `{<algorithm>: <digest>}`, e.g. `{ "sha256": "..." }`;
- metadata spec version is emitted as `"pipfile-spec": 6`;
- metadata sources are emitted as a raw list of source dictionaries;
- metadata requirements are emitted as `{}` when absent or empty;
- standard `default` and `develop` package entries are flattened from `Package` objects by using each package object’s `version` value, which may itself be a string or a dictionary;
- an absent or empty `develop` section is emitted as `{}`.

##### `Lockfile.is_up_to_date(self, pipfile)`

**Returns:** `bool`.

This method returns the result of comparing `self.meta.hash` with `pipfile.get_hash()`. The comparison uses the `Hash` model’s equality semantics, so freshness is determined by digest value equality rather than object identity or JSON serialization text.

## Built-in validation framework

Plette validates model data at construction time by using dataclass post-initialization hooks. Each dataclass-backed model may define field-specific `validate_<field_name>` methods that either coerce raw TOML/JSON-shaped input into nested model objects or reject unsupported values before the object is used by Pipfile and lockfile workflows.

### Component: Core post-init validation

#### Supporting class: `src.plette.models.BaseModel`

`BaseModel` is the shared superclass for dataclass-backed Plette models. It is a supporting framework class rather than the primary user API; concrete models are normally imported from `plette.models`, `plette.pipfiles`, or `plette.lockfiles`. Repository metadata may refer to it as `src.plette.models.BaseModel`, but the behavior contract is the post-init validation lifecycle, not a separate public constructor workflow.

**Post-init hook contract:**
```python
validate_<field_name>(self, value) -> stored_value
```

**Behavior:**
- After normal dataclass initialization, `BaseModel.__post_init__()` examines the model’s declared dataclass fields.
- For each declared field named `name`, if the instance has a method named exactly `validate_<name>`, that method is called with the current field value.
- The validator’s return value replaces the stored field value, even when the returned shape differs from the type annotation.
- Exceptions raised by validators propagate unchanged; the base class does not wrap them.
- Python/dataclass constructor argument validation happens first. Missing required fields therefore raise the normal `TypeError` before any `validate_<field>` hook can run; for example constructing a `Source` without `url` fails with a message containing `missing 1 required positional argument: 'url'`.

Subclasses may extend the lifecycle. `Lockfile.__post_init__()` runs the base validation first and then assigns the public `meta` alias to the normalized `_meta` value.

### Component: Validation error types

**Import Path:** `import plette.models` then access `plette.models.ValidationError`; `from plette import models` then access `models.ValidationError` is also supported by package usage.

#### Class: `ValidationError`

`ValidationError` is a direct subclass of `ValueError` with no custom fields or methods. It is used for many model-level validation failures, but not all validators use it. Some validators intentionally raise plain `ValueError`, and `BaseModel` preserves the original exception type.

Important error contracts include:
- `Source.verify_ssl` must be a real `bool`; otherwise `ValidationError("verify_ssl: must be of boolean type")` is raised.
- `Pipenv.allow_prereleases` must be a `bool`; otherwise `ValidationError("allow_prereleases must be a boolean")` is raised.
- `Pipenv.install_search_all_sources` must be a `bool`; otherwise `ValidationError("install_search_all_sources must be a boolean")` is raised.
- `Package.extras` accepts only `None` or a list whose members are all strings; otherwise `ValidationError("Extras must be a list or None")` is raised.
- `Package.version` accepts `dict`, `str`, or `None`; unsupported types raise `ValidationError(f"Unknown type {type(value)} for version")`.
- `Hash.name` and `Hash.value` use plain `ValueError` with messages `"Hash.name must be a string"` and `"Hash.value must be a string"`.
- `Meta.pipfile_spec` uses plain `ValueError('Only pipefile-spec version 6 is supported')` unless `int(value) == 6`.

### Component: Model-specific validator patterns

Validators are not uniform; each model decides whether its hook is a coercion point or a validation-only check.

**Coercing validators:**
- `SourceCollection.validate_sources(value)` stores a list of `Source` objects, converting dictionary entries with `Source(**entry)` and preserving existing `Source` instances.
- `PackageCollection.validate_packages(value)` stores a mapping of package name to `Package` when `value` is a dict. Dict package specs are passed as keyword arguments to `Package`; non-dict specs are passed as `Package(version=spec)`.
- `Package.validate_version(value)` normalizes `None` to the default string `"*"`.
- `Meta.validate_hash(value)` first attempts to build `Hash(**value)`; if that is not applicable because the input is not keyword-mapping-shaped, it falls back to `Hash.from_line(value)`.
- `Meta.validate_requires(value)` stores `Requires(value)` using positional dataclass construction.
- `Meta.validate_sources(value)` stores `SourceCollection(value)`.
- `Lockfile.validate__meta(value)` delegates to `validate_meta(value)`. `validate_meta` accepts either the raw metadata mapping or a wrapper containing `_meta`, rewrites the lockfile key `pipfile-spec` to `pipfile_spec`, and stores a `Meta` instance.
- `Lockfile.validate_default(value)` returns a dict mapping each package name to `Package(spec)`, passing the lockfile spec as the positional `version` argument.

**Validation-only or boundary validators:**
- `Pipfile.validate_packages(value)` constructs `PackageCollection(value)` to check that the package section is valid, but returns the original input so TOMLKit-backed formatting can be preserved for later dumping.
- `Pipfile.validate_sources(value)` accepts either a plain list or a TOMLKit-like object with a `.value` attribute and stores a `SourceCollection`.
- `Pipfile.validate_pipenv(value)` stores `None` unchanged, otherwise stores `Pipenv(**value)`.

### Component: Framework boundaries

The validation framework applies to models that rely on the dataclass-generated initialization and post-init flow. Model-like classes with custom initialization can bypass it. `Script` is declared with a custom initializer and does not call `BaseModel.__post_init__()` during normal construction, so its `validate_script` method is not part of the ordinary `Script(...)` behavior.

Parsing and loader preprocessing happen before this validation layer. `Pipfile.load(...)` and `Lockfile.load(...)` parse TOML or JSON, perform their own key normalization, and then construct dataclass models. At that construction point, the `BaseModel` hooks normalize nested structures and surface invalid booleans, malformed package extras, unsupported lockfile spec versions, and other model-level validation errors.

## Module entry-point parsing

Plette provides a minimal module entry point for quick validation of a file as either Pipfile TOML or Pipfile.lock JSON. The workflow is intentionally silent on success: invoking the module parses the requested file and lets loader or file errors surface normally.

### Component: Public module runner

**Import Path / Invocation**: `python -m plette` executes module `plette.__main__`

**Public dependency import used by the runner**: `from plette import Pipfile, Lockfile`

`plette.__main__` performs its work at module top level. Parser construction, argument parsing, file opening, and model loading happen immediately when the module is executed or imported; this entry point does not expose a separate `main()` function contract and is not guarded behind a callable API.

#### CLI surface

The module creates a plain `argparse.ArgumentParser()` and adds exactly one file-selection option:

- `-f` / `--file`
- help text: `"Input file"`
- destination attribute: `args.file`

There is no positional file argument, no default path, and no parser-level `required=True` enforcement for `-f/--file`. If the option is omitted, the parsed destination is `None`, and the subsequent file-opening operation raises the normal Python exception for opening `None` instead of a path. Standard `argparse` behavior still applies for help, invalid options, and parse failures.

#### Parse sequence

After parsing arguments, the runner opens the supplied path once in default text mode using the parsed `args.file` value. It then follows this sequence:

1. Try to parse the already-open text file handle as a Pipfile by calling the package-level `Pipfile.load(...)` loader.
2. If and only if that attempt raises `tomlkit.exceptions.EmptyKeyError`, treat the file as a possible lockfile.
3. For the lockfile fallback, reuse the same open file object, rewind it to byte/character position `0` with `seek(0)`, and call the package-level `Lockfile.load(...)` loader.
4. Bind the successful result to a local name (`pipfile` for the first path or `lockfile` for the fallback path), but do not inspect it further.

The fallback is deliberately narrow: `tomlkit.exceptions.EmptyKeyError` from the Pipfile parse is the only caught exception. Other TOML parse errors, validation errors, file-opening errors, and any JSON or lockfile construction errors from the fallback propagate unchanged to the process/importer.

#### Output and return behavior

Successful execution produces no stdout/stderr success message, no formatted representation of the parsed object, and no structured return value. Completion of the top-level module body is the only success signal.

### Component: Package exports required by the runner

For the module runner to work, the package root must support `from plette import Pipfile, Lockfile`. The package export list includes `"__version__"`, `"Lockfile"`, and `"Pipfile"`; the entry point relies on the two model exports and delegates all actual Pipfile and lockfile validation to their existing loaders.

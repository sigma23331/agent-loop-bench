Implement the Python repository from scratch in `/workspace/h5grove` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`h5grove` is a Python library for building services that expose the contents of HDF5 files over HTTP. Rather than being a standalone server or end-user CLI, it provides a reusable backend layer on top of `h5py`: it opens files, resolves HDF5 entities by path, reads dataset slices, extracts metadata and attributes, computes basic statistics, and encodes results into transport-friendly response formats.

The repository is organized around a shared core plus optional web-framework integrations. The core content layer normalizes HDF5 groups, datasets, datatypes, and links into a consistent interface, including configurable handling of soft and external links. On top of that, the package offers response encoding for JSON and binary-oriented formats, then adapts the same operations to FastAPI, Flask, and Tornado so applications can mount ready-made endpoints instead of reimplementing HDF5 access logic.

Major workflows include:
- **Entity inspection:** resolve a file path to a dataset, group, datatype, or link and return structured metadata, including attributes and datatype details.
- **Dataset access:** read full datasets or NumPy-style selections, optionally flatten results, and convert numeric types for safer browser or JavaScript transport.
- **Summary queries:** compute dataset statistics and enumerate reachable paths within a group.
- **HTTP integration:** serve the same core operations through framework-specific endpoints such as `/meta/`, `/attr/`, `/data/`, `/stats/`, and `/paths/`.

In practice, users primarily interact with `h5grove` either as a Python API (`create_content`, `encode`, and related helpers) or by mounting its FastAPI router, Flask blueprint, or Tornado handlers inside a larger HDF5-serving application.

## HDF5 entity resolution

This ability is the core lookup workflow: given an HDF5 file and an entity path, h5grove normalizes the path, applies the configured soft/external-link policy, and returns a content object representing either a resolved dataset/group/datatype or an unresolved link.

### Component: Public content factory

#### Function: `create_content`

**Import Path**: primary `from h5grove.content import create_content`; also publicly re-exported as `from h5grove import create_content`.

Compatibility symbol name: `src.h5grove.content.create_content`.

**Signature:**
```python
def create_content(
    h5file: h5py.File,
    path: str | None,
    resolve_links: LinkResolution = LinkResolution.ONLY_VALID,
): ...
```

**Parameters:**
- `h5file`: an already-open readable `h5py.File`.
- `path`: HDF5 path to resolve. `None` is normalized to `"/"` before lookup.
- `resolve_links`: link policy from `h5grove.models.LinkResolution`; default is `LinkResolution.ONLY_VALID`.

**Returns:**
A content object, never a plain dictionary. All returned objects share the `EntityContent` contract:
- `path: str` is the requested HDF5 path after `None` normalization.
- `name: str` is the last slash-separated segment of `path`; for the root path `"/"`, `name == ""`.
- `metadata(...)` returns serializable entity metadata whose keys are deterministic.

Concrete return categories:
- `ExternalLinkContent` for an unresolved `h5py.ExternalLink`; exposes `target_file: str`, `target_path: str`, `kind == "external_link"`, and metadata with `name`, `kind`, `target_file`, `target_path`.
- `SoftLinkContent` for an unresolved `h5py.SoftLink`; exposes `target_path: str`, `kind == "soft_link"`, and metadata with `name`, `kind`, `target_path`.
- `DatasetContent`, `GroupContent`, or `DatatypeContent` for resolved `h5py.Dataset`, `h5py.Group`, or `h5py.Datatype`; these are resolved-entity content objects with `attributes(...)` and metadata that includes an `attributes` list. A `GroupContent` must retain enough file context to resolve child entities when group metadata is requested later.

**Raises:**
- `h5grove.utils.PathError`, a not-found error, when `path` is not present. The message is exactly `"{path} is not a valid path in {basename}"`, where `{basename}` is the basename of `h5file.filename`.
- `h5grove.utils.LinkError`, a not-found error, when a soft or external link is broken and the policy requires full resolution. The message is exactly `"Cannot resolve {link} at {path} of {basename}"`.
- `TypeError` for unsupported h5py entity types, with message `"h5py entity {type(entity)} not supported"`.

### Component: File-opening context manager

#### Function: `get_content_from_file`

**Import Path**: `from h5grove.content import get_content_from_file`.

Compatibility symbol name: `src.h5grove.content.get_content_from_file`.

**Signature:**
```python
@contextlib.contextmanager
def get_content_from_file(
    filepath: str | pathlib.Path,
    path: str | None,
    create_error: Callable[[int, str], Exception],
    resolve_links_arg: str | None = LinkResolution.ONLY_VALID,
    h5py_options: dict[str, Any] = {},
): ...
```

**Behavior:**
Opens `filepath` read-only, parses the query-style link-resolution argument, yields `create_content(open_file, path, parsed_resolution)`, and closes the file both when setup fails and after the context body exits.

**Parameters:**
- `filepath`: file path passed to `h5py.File(..., "r", **h5py_options)`.
- `path`: entity path forwarded to `create_content`; `None` ultimately resolves to root.
- `create_error`: factory called as `create_error(status_code, message)`; the returned exception is raised.
- `resolve_links_arg`: case-insensitive raw value. `None` falls back to `LinkResolution.ONLY_VALID`. Accepted values are `"all"`, `"none"`, `"only_valid"`, plus backward-compatible aliases `"true"` for `ALL` and `"false"` for `NONE`. `LinkResolution` enum values also work because they behave as strings.
- `h5py_options`: extra options forwarded to file opening.

**Yields:**
- The content object returned by `create_content`.

**Error mapping through `create_error`:**
- Missing file: status `404`, message `"File not found!"`.
- Permission-denied file open: status `403`, message `"Cannot read file: Permission denied!"`.
- Invalid `resolve_links_arg`: status `422`, with message `"{raw} is not a valid value for link resolution. Accepted values are: LinkResolution.ALL, LinkResolution.NONE or LinkResolution.ONLY_VALID"`.
- Missing HDF5 path or broken required link resolution: status `404`, preserving the `PathError`/`LinkError` message described above.
- Other query-argument errors raised during content creation: status `422`, preserving the original message.

### Component: Link-resolution policy

**Import Path**: `from h5grove.models import LinkResolution`.

`LinkResolution` is a string enum with these values:
- `LinkResolution.NONE == "none"`
- `LinkResolution.ONLY_VALID == "only_valid"`
- `LinkResolution.ALL == "all"`

Both `h5py.SoftLink` and `h5py.ExternalLink` follow the same policy:
- `NONE`: return the link itself as `SoftLinkContent` or `ExternalLinkContent`, even if it could be resolved.
- `ONLY_VALID`: resolve valid links to their target entity; return broken links as unresolved link content.
- `ALL`: attempt to resolve every link; broken links raise `LinkError` and become a 404-style error through `get_content_from_file`.

When a valid link resolves to a target dataset/group/datatype, the returned content object still keeps the requested link `path` and derived `name`, not the target entity’s path/name. For example, resolving a valid link requested at `/ext_link` produces resolved entity metadata with `name == "ext_link"`.

### Component: Minimal content-object hierarchy used by resolution

`EntityContent` is the common base for all content returned by the factory. `ExternalLinkContent` and `SoftLinkContent` represent unresolved links and expose their target fields directly. `ResolvedEntityContent` is the base for resolved `DatasetContent`, `GroupContent`, and `DatatypeContent`; these resolved wrappers expose attributes and carry the underlying h5py entity needed by metadata, data, statistics, and path-listing workflows. The resolution layer should preserve this resolved-vs-unresolved split so downstream code can use `isinstance` checks for dataset-only operations and resolved-entity-only attribute access.

## Entity metadata extraction

This ability turns resolved HDF5 objects into deterministic, JSON-serializable metadata for `/meta/`-style inspection. Resolved datasets, groups, and committed datatypes expose common `name`, `kind`, and attribute-descriptor metadata; datasets add shape/chunk/filter/type details; groups can include recursive child metadata; unresolved soft and external links report their targets.

### Component: Resolved entity content metadata

**Import Path**: `from h5grove.content import ResolvedEntityContent` (canonical public package path). The repository-layout alias `from src.h5grove.content import ResolvedEntityContent` may also resolve in an in-tree checkout; the exact repository symbol name is `src.h5grove.content.ResolvedEntityContent`.

#### Class: `ResolvedEntityContent`

```python
class ResolvedEntityContent(EntityContent, Generic[T]):
    def __init__(self, path: str, h5py_entity: T): ...
    @property
    def path(self) -> str: ...
    @property
    def name(self) -> str: ...
    def attributes(self, attr_keys: Sequence[str] | None = None) -> dict[str, Any]: ...
    def metadata(self, depth=None) -> ResolvedEntityMetadata: ...
```

`ResolvedEntityContent` is the common base for metadata-bearing `h5py.Dataset`, `h5py.Group`, and `h5py.Datatype` content wrappers. It inherits the public content-object identity contract: `path` is the requested HDF5 path stored on the content object, and `name` is `path.split("/")[-1]`, so the root path `"/"` has name `""`. When a valid link is resolved to a dataset, group, or datatype, metadata still uses the requested link path/name rather than the target object’s internal name.

`attributes(attr_keys=None)` returns a plain dictionary of raw stored HDF5 attribute values, not metadata descriptors. With `attr_keys is None`, all attributes are returned from the entity’s attribute manager. With a sequence of keys, the returned dict contains only those keys in caller-provided order, using direct attribute lookup; missing keys propagate the underlying `h5py` attribute access error.

`metadata(depth=None)` returns the resolved-entity base mapping with keys `attributes`, `kind`, and `name`. The mapping’s keys are emitted in deterministic alphabetical order. `attributes` is a list of attribute descriptor objects sorted by attribute name. Each descriptor has:

- `name`: attribute name;
- `shape`: the HDF5 attribute shape as a tuple in Python, encoded as a JSON array by the response layer (`()` becomes `[]`);
- `type`: structured HDF5 datatype metadata as described below.

The `depth` parameter is accepted for compatibility with group metadata but is not used by this base implementation.

### Component: Concrete metadata payloads

#### Dataset metadata

Dataset content extends resolved-entity metadata with dataset storage and datatype information:

```python
def DatasetContent.metadata(self, depth=None) -> DatasetMetadata: ...
```

Returned keys are deterministic/alphabetical and include `attributes`, `chunks`, `filters`, `kind`, `name`, `shape`, and `type`.

- `kind` is always `"dataset"`.
- `shape` is the dataset shape tuple in Python, encoded as a JSON array.
- `chunks` is the chunk shape tuple for chunked datasets, or `None` for contiguous datasets.
- `filters` is either `None` when the creation property list has no filters, or a list of `{"id": int, "name": str}` dictionaries in HDF5 filter-pipeline order. For example, shuffle followed by gzip/deflate is represented as `[{"id": 2, "name": "shuffle"}, {"id": 1, "name": "deflate"}]`.
- `type` is structured metadata for the dataset datatype.

#### Datatype metadata

```python
def DatatypeContent.metadata(self, depth=None) -> DatatypeMetadata: ...
```

Committed datatypes return `attributes`, `kind`, `name`, and `type`, with `kind == "datatype"`. A committed little-endian float64 type is represented in `type` as `{"class": 1, "dtype": "<f8", "size": 8, "order": 0}`.

#### Group metadata

```python
def GroupContent.metadata(self, depth: int = 1) -> GroupMetadata: ...
```

Groups return the resolved-entity base fields with `kind == "group"`. If `depth <= 0`, `children` is omitted. If `depth == 1`, `children` contains metadata for direct children only. Larger values recurse by decrementing depth for each child. Child entries are produced by resolving each direct child path through the normal content factory, so a child may appear as dataset, group, datatype, soft-link, or external-link metadata according to normal link-resolution behavior. Child order follows the HDF5 group’s direct key iteration order; it is not re-sorted by metadata generation.

#### Link metadata

Unresolved links are content objects but not `ResolvedEntityContent` instances and do not expose attributes. Their metadata mappings also use deterministic key ordering:

```python
def ExternalLinkContent.metadata(self, depth=None) -> ExternalLinkMetadata: ...
def SoftLinkContent.metadata(self, depth=None) -> SoftLinkMetadata: ...
```

External links return `kind: "external_link"`, `name`, `target_file`, and `target_path`. Soft links return `kind: "soft_link"`, `name`, and `target_path`. Valid soft/external links normally resolve to target-entity metadata unless link resolution is disabled; broken links can remain as link metadata or become errors depending on the shared link-resolution mode.

### Component: Shared datatype metadata schema

Datatype metadata is a mapping with base fields `class`, `dtype`, and `size`. `dtype` is a NumPy-style dtype string for scalar/simple types; for compound types it is a mapping from member name to dtype string. Additional fields depend on HDF5 type family:

- integers: `order`, `sign`;
- floats and bitfields: `order`;
- strings: `cset`, `strpad`, `vlen`;
- opaque types: `tag`;
- compound types: `members`, a mapping from member name to nested datatype metadata;
- enum types: `members`, a mapping from enum member name to integer value, plus `base` datatype metadata;
- variable-length types: `base` datatype metadata;
- array types: `dims` and `base` datatype metadata;
- unhandled classes, including references, expose only the base fields, e.g. references can appear as `{"class": 7, "dtype": "|O", "size": 8}`.

These schemas are the payload contract consumed by all framework metadata endpoints after JSON encoding.

## Dataset access and slicing

This ability reads values from resolved HDF5 datasets, applying NumPy-style selections, optional dtype normalization for transport, and optional flattening before the value is handed to the encoding layer.

### Component: Dataset content read API

**Import Path**: primary public form `from h5grove.content import DatasetContent`. The same class is present in this checkout as `src.h5grove.content.DatasetContent`; use the package import as the canonical application-facing form.

#### Class: `DatasetContent`

`DatasetContent` wraps an `h5py.Dataset`. It inherits the resolved-entity constructor and exposes dataset metadata, data reads, and statistics reads.

**Signature:**
```python
class DatasetContent(ResolvedEntityContent[h5py.Dataset]):
    kind = "dataset"

    def __init__(self, path: str, h5py_entity: h5py.Dataset): ...
    def metadata(self, depth=None) -> DatasetMetadata: ...
    def data(
        self,
        selection: Selection | None = None,
        flatten: bool = False,
        dtype: str | None = "origin",
    ): ...
    def data_stats(self, selection: Selection | None = None) -> Stats: ...
```

`metadata(...)` returns the dataset metadata shape described in the metadata ability, including `kind: "dataset"`, `name`, `attributes`, `shape`, `chunks`, `filters`, and `type`. `data_stats(...)` is available on the same class, but its statistics semantics belong to the dataset-statistics ability.

#### Method: `data(...)`

**Parameters:**
- `selection`: `None`, a string, an `int`, a `slice`, or a tuple of `int`/`slice` members.
  - `None` reads the full dataset using scalar-safe whole-dataset indexing.
  - A string is parsed as a comma-separated NumPy-like selection before indexing.
  - Non-string selections (`int`, `slice`, or tuple) are passed through directly to `h5py.Dataset` indexing; h5grove does not perform its own dimensionality check for those forms.
- `flatten`: if true, flatten the converted result only when the result is a `numpy.ndarray`.
- `dtype`: conversion mode. Supported values are `"origin"`, `None`, and `"safe"`.

**Operation order:** selection is applied first, then dtype conversion is applied, then `flatten=True` is applied only to `numpy.ndarray` results. Scalars and `h5py.Empty` values are not flattened.

**Returns:** the selected dataset value after conversion/flattening. Depending on the selection and dataset, this may be a NumPy array, NumPy scalar, `h5py.Empty`, bytes/string-like data, or another value produced by `h5py` dataset indexing.

**Raises:**
- `ValueError` for a string selection with too many members for the dataset rank, with exact message `"{selection} has too many members to slice a {dataset.ndim}D dataset"`.
- `TypeError` from string selection parsing when a selection member contains more than two `:` characters, with exact message `"{slice_member} is not a valid slice"`.
- Raw `ValueError` from integer conversion for invalid integer text in a selection string.
- `h5grove.utils.QueryArgumentError` for unsupported dtype conversion modes or invalid safe conversion:
  - unsupported dtype name: `"Unsupported dtype {dtype}"`
  - `dtype="safe"` on non-numeric/non-boolean data: `"Unsupported dtype {dtype} for non-numeric data"`

### Component: String selection contract

String selections are parsed into Python indexing members:
- `"5"` becomes `(5,)`.
- `"1, 2:5"` becomes `(1, slice(2, 5))`.
- `"0:10:5, 2, 3:"` becomes `(slice(0, 10, 5), 2, slice(3, None))`.

A member without `:` is parsed with `int(...)`. A two-part slice `start:stop` treats an omitted start as `0` and an omitted stop as `None`, so `":5"` is `slice(0, 5)` and `"3:"` is `slice(3, None)`. A three-part slice `start:stop:step` treats each omitted field as `None`, so omitted start in this form is not coerced to `0`.

### Component: Dtype conversion modes

`dtype="origin"` and `dtype=None` leave the selected data unchanged.

`dtype="safe"` is accepted for NumPy numeric data and NumPy boolean data, including arrays and scalar NumPy values. It preserves values while normalizing dtypes as follows:
- floating dtypes smaller than 4 bytes are converted to little-endian `float32` (`<f4`);
- floating dtypes larger than 8 bytes are converted to little-endian `float64` (`<f8`);
- native-endian (`=`) and big-endian (`>`) dtypes are converted to little-endian;
- other already-supported little-endian or byte-order-independent numeric/boolean dtypes are preserved.

This conversion is observable in binary-oriented responses: for example, a big-endian `float16` array read with `dtype="safe"` is returned as little-endian `float32` while retaining the same numeric values.

## Dataset statistics

This ability computes compact numeric summaries for a resolved HDF5 dataset, either over the full dataset or over the same NumPy-style selections supported by dataset reads. The result is a fixed six-field statistics payload used by the framework `/stats/` endpoints and encoded as JSON for HTTP delivery.

### Component: Dataset statistics on `DatasetContent`

**Import Path**: `from h5grove.content import DatasetContent`

#### Class: `h5grove.content.DatasetContent`

`DatasetContent` is the dataset wrapper returned by the content-resolution layer. For this ability, its relevant public method is `data_stats(...)`.

**Signature:**
```python
def data_stats(self, selection: Selection | None = None) -> Stats: ...
```

**Parameters:**
- `selection` (`h5grove.models.Selection | None`, default `None`): Optional dataset selection. It accepts the same forms as `DatasetContent.data(...)`: `None`, an integer, a `slice`, a tuple of integers/slices, or a string selection such as `"5"`, `"1, 2:5"`, or `"0:10:5, 2, 3:"`.

**Returns:**
A plain `dict` conforming to `h5grove.models.Stats`. All six keys are always present, even when the value is `None`:
```python
{
    "strict_positive_min": int | float | None,
    "positive_min": int | float | None,
    "min": int | float | None,
    "max": int | float | None,
    "mean": int | float | None,
    "std": int | float | None,
}
```

**Statistics contract:**
- `strict_positive_min` is the minimum selected value strictly greater than `0`, or `None` if no such value exists.
- `positive_min` is the minimum selected value greater than or equal to `0`, or `None` if no such value exists.
- `min`, `max`, `mean`, and `std` are computed over the selected values using NumPy-style reductions.
- Empty selected data produces the full six-key dictionary with every value set to `None`.
- Floating-point selected data ignores non-finite values before computing the statistics. `NaN`, positive infinity, and negative infinity are excluded. If filtering removes every value, the result is the all-`None` payload described above.
- Finite filtering is based on the selected data array’s dtype after reading the selection. Non-floating dtypes are not finite-filtered.
- Output values are plain Python scalars, not NumPy scalar objects. For floating-point selected data, non-`None` values are Python `float`. For non-floating selected data, non-`None` values are cast with Python `int`; this includes boolean-like data and also means integer scalar statistics such as `mean` and `std` are integer-valued.

**Selection and error behavior:**
- String selections use the same parsing and indexing rules as dataset reads.
- If a parsed string selection has more members than the dataset dimensionality, `data_stats(...)` propagates:
  ```python
  ValueError(f"{selection} has too many members to slice a {dataset.ndim}D dataset")
  ```
- Other parsing or HDF5 indexing errors from the shared selection path are not converted by `data_stats(...)` itself.

**Observable edge cases:**
- A negative integer scalar such as `-10` returns `strict_positive_min=None`, `positive_min=None`, `min=-10`, `max=-10`, `mean=-10`, and `std=0`.
- An empty array returns all six keys with `None` values.
- For floating data equivalent to `[-10, -5, -1, 0, 1, 5, 10, NaN, +Inf]`, non-finite values are ignored and the payload is `strict_positive_min=1.0`, `positive_min=0.0`, `min=-10.0`, `max=10.0`, `mean=0.0`, and `std=6.0` after JSON-compatible scalar conversion.

### Component: Statistics result model

**Import Path**: `from h5grove.models import Stats`

#### Typed mapping: `h5grove.models.Stats`

**Definition:**
```python
class Stats(TypedDict):
    strict_positive_min: int | float | None
    positive_min: int | float | None
    min: int | float | None
    max: int | float | None
    mean: int | float | None
    std: int | float | None
```

`Stats` is the stable payload schema returned by `DatasetContent.data_stats(...)` and by every framework `/stats/` endpoint. It should be represented as an ordinary mapping/dictionary at runtime, with no optional or omitted fields.

### Component: HTTP `/stats/` endpoints

All framework integrations expose the same dataset-only workflow: resolve the requested `file` and `path`, require the resolved entity to be a `DatasetContent`, read the optional `selection`, compute `content.data_stats(selection)`, and return the result through the shared JSON encoder. The successful response therefore inherits the encoder’s JSON response contract, including `Content-Type: application/json` and a computed `Content-Length` header.

The `/stats/` path is a strict dataset endpoint. Callers should target an HDF5 dataset; behavior for paths that resolve to groups, datatypes, or unresolved links is not a graceful statistics response.

#### FastAPI endpoint

**Import Path**: `from h5grove.fastapi_utils import get_stats`

**Signature:**
```python
async def get_stats(
    file: str = Depends(add_base_path),
    path: str = "/",
    selection=None,
): ...
```

- Registered on the package router as `GET /stats/`.
- `file` is processed through the FastAPI base-path dependency.
- `path` defaults to `"/"`, but must resolve to a dataset for a successful statistics response.
- The returned FastAPI `Response` contains the JSON-encoded `Stats` payload.

#### Flask endpoint

**Import Path**: `from h5grove.flask_utils import stats_route`

**Signature:**
```python
def stats_route(): ...
```

- Registered in `URL_RULES` / `BLUEPRINT` at `/stats/`.
- Reads required `file`, optional `path`, and optional `selection` from `request.args`.
- At the route layer, `path` may be absent; lower-level content resolution treats an absent path as the root, but a successful stats response still requires the resolved content to be a dataset.
- Returns a Flask response produced by the shared JSON encoder through the Flask response adapter.

#### Tornado endpoint

**Import Path**: `from h5grove.tornado_utils import StatisticsHandler`

**Signature:**
```python
class StatisticsHandler(ContentHandler):
    def get_content_response(self, content: EntityContent) -> Response: ...
```

- Mounted by `get_handlers(...)` at the pattern `r"/stats/.*"`.
- Reads optional `selection` with Tornado query-argument handling.
- Requires `content` to be a dataset and returns the shared encoded `Response` for `content.data_stats(selection)`.

**Shared endpoint error mapping:**
- Missing files and invalid HDF5 paths are translated by the shared file/content opening layer into HTTP `404` responses.
- File permission failures are translated into HTTP `403` responses.
- Statistics-specific selection/indexing errors are propagated from the dataset selection path unless a framework-level caller explicitly handles them.

## Attribute and path listing

This ability provides two read-only inspection flows: returning raw HDF5 attribute values for a resolved entity, and listing the reachable paths under a group. Attribute reads are limited to resolved groups, datasets, and committed datatypes; path listing is group-oriented and applies the same link-resolution modes used by normal entity lookup.

### Component: Recursive path enumeration

#### Function: `src.h5grove.content.get_list_of_paths`

**Import Path**: primary/source-tree form `from src.h5grove.content import get_list_of_paths`; package-runtime form used by framework modules: `from h5grove.content import get_list_of_paths`.

**Signature:**
```python
@contextlib.contextmanager
def get_list_of_paths(
    filepath: str | pathlib.Path,
    base_path: str | None,
    create_error: Callable[[int, str], Exception],
    resolve_links_arg: str | None = LinkResolution.ONLY_VALID,
    h5py_options: dict[str, Any] = {},
): ...
```

**Parameters:**
- `filepath`: HDF5 file to open for reading.
- `base_path`: group path to list. `None` is normalized by the shared entity-resolution flow as the root path `"/"`.
- `create_error`: callable invoked as `create_error(status_code, message)` to build framework-specific exceptions.
- `resolve_links_arg`: raw link-resolution query value. `None` falls back to `LinkResolution.ONLY_VALID`; accepted values are the shared link modes `"all"`, `"none"`, and `"only_valid"`, with legacy `"true"`/`"false"` mapping to all/none.
- `h5py_options`: options forwarded to file opening.

**Returns / lifecycle:**
- This is a context manager, used as `with get_list_of_paths(...) as paths:`. It yields a `list[str]`, not a plain direct function return.
- The yielded list contains the base group path first, followed by descendants in the underlying HDF5 link-visitation order.
- The opened file is closed when the context exits and when lookup/traversal errors are translated after link-mode parsing.

**Yielded path contract:**
- The base path must resolve to a group. Non-group inputs are a precondition violation and are not converted into a friendly 404/422 response by this core function; the current behavior is assertion-based.
- Each descendant path is included as a full HDF5 path. For example, a tree containing `/tree/branch/fruit`, `/tree/branch/fruit_2`, `/tree/other_branch`, `/tree_2/branch`, `/tree_2/trunk`, and `/tree_3` is listed from `/` as:
  `['/', '/tree', '/tree/branch', '/tree/branch/fruit', '/tree/branch/fruit_2', '/tree/other_branch', '/tree_2', '/tree_2/branch', '/tree_2/trunk', '/tree_3']`.
- Listing a nested group includes that group first, e.g. `/tree/branch` yields `['/tree/branch', '/tree/branch/fruit', '/tree/branch/fruit_2']` for the same tree.
- Discovered child paths are resolved or validated under the selected link policy before inclusion. Broken soft/external links can remain listable in `none` or `only_valid` mode, but can abort listing with a not-found-style error in `all` mode.

**Raises / error mapping:**
- File-not-found and path/link lookup failures that surface as repository not-found errors are raised as `create_error(404, message)`.
- Permission failures while opening the file are raised as `create_error(403, "Cannot read file: Permission denied!")`.
- Invalid `resolve_links_arg` values and other query-argument errors are raised as `create_error(422, message)`.

### Component: Attribute access on resolved entities

#### Method: `ResolvedEntityContent.attributes`

`ResolvedEntityContent` is the common base for resolved dataset, group, and datatype content. Link content objects do not expose this raw attribute-value API.

**Signature:**
```python
def attributes(self, attr_keys: Sequence[str] | None = None) -> dict[str, Any]: ...
```

**Behavior:**
- With `attr_keys is None`, returns a plain `dict` containing all attributes from the underlying HDF5 entity, mapping attribute names to their stored raw values.
- With a sequence of `attr_keys`, performs direct lookup for each requested name and builds a normal Python dict from those pairs. Unique requested names keep insertion order in the resulting mapping; duplicate requested names collapse to a single dict entry. Missing names are not ignored and propagate the underlying HDF5 attribute lookup error.
- This method returns attribute **values**, not the attribute metadata descriptors used in `/meta/` responses.

### Component: Endpoint-facing contracts

- `/attr/` returns JSON-encoded raw attribute mappings. It accepts `file`, optional `path`, and repeated `attr_keys` query parameters. FastAPI defaults `path` to `"/"`; Flask and Tornado pass a missing path as `None`, which resolves to `"/"` in the shared content layer. FastAPI and Flask do not expose a route-level `resolve_links` parameter for `/attr/`; Tornado’s common content handler can forward `resolve_links` when present.
- `/paths/` returns the JSON-encoded list yielded by `src.h5grove.content.get_list_of_paths`. It accepts `file`, optional `path` (root by default/effect), and optional `resolve_links`.
- Both endpoint families use the shared file-opening and content-resolution error mapping: missing files or HDF5 paths produce HTTP 404, unreadable files produce HTTP 403, and invalid link-resolution query values on routes that accept them produce HTTP 422. Error bodies are supplied by the framework adapters, while successful attribute and path payloads are encoded through the shared JSON encoder.

## Type and query parsing utilities

This utility layer normalizes HTTP/query-style inputs into the Python objects used by the HDF5 core: dataset selections, boolean flags, link-resolution modes, HDF5 paths, file-open errors, and serializable datatype/attribute descriptions.

### Component: Slice string parsing

**Import Path**: `from h5grove.utils import parse_slice`

Repository symbol name for traceability: `src.h5grove.utils.parse_slice`.

#### Function: `parse_slice`

**Signature:**
```python
def parse_slice(slice_str: str) -> tuple[slice | int, ...]: ...
```

**Parameters:**
- `slice_str`: a NumPy-like selection string made of comma-separated integer or slice members.

**Returns:**
- A tuple of `int` and `slice` objects suitable for indexing an `h5py.Dataset`. A single member is still returned as a one-element tuple.

**Behavior:**
- Members are separated only by literal commas; slice fields are separated only by literal colons. There is no separate trimming pass, but `int(...)` accepts ordinary whitespace around numeric text.
- A member without `:` is parsed as `int(member)`.
- A member with exactly one colon, `start:stop`, becomes `slice(start, stop)` with these defaults:
  - omitted `start` becomes `0`;
  - omitted `stop` becomes `None`.
  - Therefore `":5"` is `slice(0, 5)`, and `"3:"` is `slice(3, None)`.
- A member with exactly two colons, `start:stop:step`, becomes `slice(start, stop, step)` with omitted components set to `None`. This differs from the two-part form: `"::5"` is `slice(None, None, 5)`.
- A member with more than two colons raises `TypeError` with the exact message `"{slice_member} is not a valid slice"`.
- Invalid integer text propagates the underlying `ValueError` from `int(...)`; it is not wrapped in `QueryArgumentError`.

**Examples:**
```python
parse_slice("5") == (5,)
parse_slice("1, 2:5") == (1, slice(2, 5))
parse_slice("0:10:5, 2, 3:") == (slice(0, 10, 5), 2, slice(3, None))
```

### Component: Dataset selection consumption

Dataset reads use a selection helper with the following contract:
- `selection is None` reads the whole dataset with scalar-preserving HDF5 semantics (`dataset[()]`).
- String selections are parsed with `parse_slice(selection)` and then applied directly to the dataset.
- If a parsed string selection contains more members than `dataset.ndim`, raise `ValueError` with the exact message `"{selection} has too many members to slice a {dataset.ndim}D dataset"`.
- Non-string selections supported by the shared `Selection` type (`int`, `slice`, or tuples of `int`/`slice`) are passed directly to `dataset[selection]`.

### Component: Query argument parsers

These helpers live in the same utility layer and are consumed by the content and framework adapters.

#### Boolean query values

`parse_bool_arg` converts an optional string query value plus a boolean fallback into a `bool`:
- `None` returns the provided fallback unchanged.
- Any provided value whose lowercase form is exactly `"false"` returns `False`.
- Every other provided value returns `True`, including `"true"`, `"1"`, `"0"`, an empty string, and arbitrary text.

This convention is used for endpoint flags such as dataset `flatten`.

#### Link-resolution query values

`parse_link_resolution_arg` converts an optional query value into `h5grove.models.LinkResolution`:
- `None` returns the provided fallback unchanged.
- Matching is case-insensitive.
- Accepted values are:
  - `"all"` and backward-compatible `"true"` -> `LinkResolution.ALL`;
  - `"none"` and backward-compatible `"false"` -> `LinkResolution.NONE`;
  - `"only_valid"` -> `LinkResolution.ONLY_VALID`.
- Invalid values raise `QueryArgumentError` with the exact message:
  ```text
  {raw_query_arg} is not a valid value for link resolution. Accepted values are: LinkResolution.ALL, LinkResolution.NONE or LinkResolution.ONLY_VALID
  ```
  The original raw text is preserved in the first placeholder.

### Component: HDF5 path and file-opening utilities

#### HDF5 path joining

`hdf_path_join` joins a group-like prefix and a relative suffix using HDF5-style `/` separators:
- if `prefix is None` or `prefix == "/"`, return `"/{suffix}"`;
- otherwise remove trailing `/` characters from `prefix` and append `/{suffix}`.

Examples:
```python
hdf_path_join("/", "child") == "/child"
hdf_path_join("/group1/group2", "data") == "/group1/group2/data"
hdf_path_join("/group1/group2/", "data") == "/group1/group2/data"
```

#### File-open error mapping

The shared file opener attempts to open the requested HDF5 file read-only, forwarding any supplied h5py options. It maps common `OSError` failures through the caller-provided `create_error(status_code, message)` factory:
- missing file, including errors whose text contains `"No such file or directory"`, becomes `create_error(404, "File not found!")`;
- permission failure, including errors whose text contains `"Permission denied"`, becomes `create_error(403, "Cannot read file: Permission denied!")`;
- other `OSError` instances are re-raised unchanged.

### Component: Type and attribute schema helpers

The metadata layer uses utility helpers to describe HDF5 datatypes and attributes in JSON-compatible dictionaries:
- `stringify_dtype` returns `dtype.str` for simple NumPy dtypes and a nested field-name mapping for compound dtypes.
- `get_type_metadata` always includes `class`, `dtype`, and `size`; depending on the HDF5 type class it may add `order`, `sign`, `cset`, `strpad`, `vlen`, `tag`, `members`, `base`, and `dims`.
- `attr_metadata` returns an attribute descriptor with `name`, `shape`, and `type`, where `type` is the `get_type_metadata(...)` result for the attribute’s HDF5 type.

These schema helpers provide the datatype and attribute fields exposed by dataset, datatype, group, and resolved-entity metadata; dataset payload reading and endpoint query handling consume the parsers above rather than defining separate query semantics.

## Content encoding for responses

This ability is the transport-encoding layer for h5grove responses: it turns metadata, statistics, attributes, and dataset values into bytes plus HTTP headers for JSON, raw binary, CSV, NPY, and TIFF delivery. Framework integrations consume the same response container and copy its body and headers into FastAPI, Flask, or Tornado responses.

### Component: Encoded response container

#### Class: `src.h5grove.encoders.Response`

**Import Path**: primary source-tree/test form: `from src.h5grove.encoders import Response`; installed public form: `from h5grove.encoders import Response`.

**Signature:**
```python
class Response:
    content: bytes
    headers: dict[str, str]

    def __init__(self, content: bytes, headers: dict[str, str]): ...
```

**Description:**
Lightweight container returned by the encoder layer. It has no public methods beyond construction. Framework adapters read `response.content` and `response.headers` and pass them through to the HTTP framework.

**Constructor behavior:**
- Stores `content` unchanged on `self.content`.
- Builds `self.headers` by copying/merging the provided `headers` mapping, then adding or overriding `"Content-Length"` with `str(len(content))`.
- Does not otherwise validate or transform header keys or values. Only `Content-Length` is guaranteed to be stored as a string; caller-provided header values are preserved as supplied.

### Component: Format dispatch and public encoder

#### Function: `src.h5grove.encoders.encode`

**Import Path**: source-tree/test form: `from src.h5grove.encoders import encode`; installed public form: `from h5grove.encoders import encode`; top-level re-export: `from h5grove import encode`.

**Signature:**
```python
def encode(content: Any, encoding: str | None = "json") -> Response: ...
```

**Parameters:**
- `content`: object to serialize. This may be metadata dictionaries/lists, scalar values, NumPy values, HDF5 empty values, references, bytes, or dataset arrays.
- `encoding`: output format. Accepted successful format names are `"json"`/`None`, `"bin"`, `"npy"`, `"csv"`, and `"tiff"`.

**Returns:**
A `Response` containing encoded bytes and format-specific headers. `Content-Length` is always added by `Response`.

**Raises:**
- `h5grove.utils.QueryArgumentError` for unsupported or incompatible non-JSON format requests, with the exact messages described below.
- `TypeError` may propagate from JSON serialization when an object is not supported by the JSON default conversion rules.
- Backend serialization errors from NumPy/TIFF encoders may propagate after h5grove’s explicit numeric and dimensionality checks have passed.

**Format behavior:**
- `"json"` or `None`:
  - Produces bytes with header `Content-Type: application/json`.
  - Supports ordinary JSON-compatible objects plus NumPy arrays/scalars, `h5py.Empty`, `bytes`, HDF5 object/region references, and complex numbers according to the JSON compatibility rules below.
  - Does not perform numeric-only validation.
- `"bin"`:
  - First materializes `content_array = np.asarray(content)` and writes that array’s raw bytes without reshaping, flattening, dtype sanitization, or shape/dtype metadata.
  - Produces header `Content-Type: application/octet-stream`.
  - Does not require numeric content, so boolean arrays and opaque byte-like scalar payloads are allowed.
- `"npy"`:
  - First materializes `np.asarray(content)` and writes an NPY payload preserving that array’s shape and dtype.
  - Requires numeric or boolean NumPy-compatible data.
  - Produces headers `Content-Type: application/octet-stream` and `Content-Disposition: attachment; filename="data.npy"`.
  - Scalars are allowed for NPY.
- `"csv"`:
  - First materializes `np.asarray(content)` and attempts CSV serialization of that array without reshaping.
  - Requires numeric or boolean NumPy-compatible data and rejects zero-dimensional arrays.
  - Produces headers `Content-Type: text/csv` and `Content-Disposition: attachment; filename="data.csv"`.
- `"tiff"`:
  - First materializes `np.asarray(content)` and attempts TIFF serialization for numeric or boolean non-zero-dimensional arrays, using grayscale/minisblack photometric interpretation.
  - `encode` itself does not add shape validation beyond the numeric/boolean and `ndim != 0` checks; unsupported shapes or dtypes may fail in the TIFF writer.
  - Produces headers `Content-Type: image/tiff` and `Content-Disposition: attachment; filename="data.tiff"`.

**Validation order and exact `QueryArgumentError` messages:**
For non-JSON/non-`bin` encodings, validation is applied to `np.asarray(content)` before final unknown-format rejection:
- If the array is not numeric or boolean, raise `QueryArgumentError(f"Unsupported encoding {encoding} for non-numeric content")`. This also applies to unknown encoding names when the supplied content is non-numeric.
- If `encoding == "npy"` and the data is numeric/boolean, NPY encoding succeeds, including for scalars.
- For all other non-JSON/non-`bin` requests, if `content_array.ndim == 0`, raise `QueryArgumentError(f"Unsupported encoding {encoding} for empty and scalar datasets")`. This includes scalar numeric requests for `"csv"`, `"tiff"`, or an otherwise unknown encoding name.
- If the data is numeric/boolean and non-zero-dimensional but `encoding` is not `"csv"` or `"tiff"`, raise `QueryArgumentError(f"Unsupported encoding {encoding}")`.

### Component: JSON compatibility rules used by `encode(..., "json")`

JSON encoding uses a default conversion hook for h5grove-specific and NumPy/HDF5 values. Observable conversions are:
- NumPy floating scalars with kind `"f"` and item size greater than 8 are converted to native Python `float`.
- Complex numbers are encoded as a two-item list `[real, imag]`.
- NumPy scalars and arrays are converted to JSON-compatible Python values/lists.
- `h5py.Empty` is encoded as JSON `null`.
- `bytes` values are decoded to text using `bytes.decode()`.
- `h5py.RegionReference` and `h5py.Reference` values are encoded with `str(reference)`.
- Unsupported objects are not stringified or wrapped by h5grove; a `TypeError` is allowed to propagate.

### Component: Cross-module interaction notes

`src.h5grove.encoders.encode` consumes content exactly as it is handed over by the content layer. Dataset selection, flattening, and `dtype="safe"` conversion happen before encoding, in dataset access code; the encoder does not repeat those transformations. Framework adapters should treat `Response.content` as the response body and copy `Response.headers` unchanged so that `Content-Type`, `Content-Disposition`, and `Content-Length` remain consistent across integrations.

## FastAPI integration

This integration layer provides a ready-to-mount FastAPI `APIRouter` for serving h5grove’s read-only HDF5 operations. It adapts FastAPI query parameters to the shared content and encoding layers, optionally prefixes requested filenames with a configured base directory, and translates h5grove-generated route errors into JSON HTTP responses.

### Component: Public module surface and configuration

**Import Path**: `from h5grove.fastapi_utils import router, settings`

The primary integration API is the module-level `router`, included in a FastAPI application with `app.include_router(router)`. The module also exposes the six route handler functions as importable attributes:

**Import Path**: `from h5grove.fastapi_utils import get_root, get_attr, get_data, get_meta, get_stats, get_paths`

`get_paths` is part of the route-handler surface even though applications normally consume it indirectly through `router`.

#### Object: `router`

```python
router: fastapi.APIRouter
```

The router is registered with routes for `/`, `/attr/`, `/data/`, `/meta/`, `/stats/`, and `/paths/`. Its route class converts only h5grove’s own route exceptions into encoded HTTP responses; unrelated FastAPI routing errors keep FastAPI/Starlette defaults, for example an unknown URL returns `{"detail":"Not Found"}`.

#### Class and object: `Settings`, `settings`

```python
class Settings(BaseSettings):
    base_dir: str | None = None

settings = Settings()
```

`settings.base_dir` controls file lookup. When it is set to a truthy string, the `file` query parameter is prefixed by simple string concatenation as `f"{settings.base_dir}/{file}"`; it is not normalized and does not use `os.path.join`. When `settings.base_dir` is falsey, the incoming `file` value is used unchanged.

The dependency responsible for this behavior is named `add_base_path`:

```python
async def add_base_path(file)
```

### Component: Route-level error translation

FastAPI h5grove routes use an internal exception carrying `status_code` and `message` fields. The router catches that exception type only and returns a `fastapi.Response` whose body is JSON-encoded as:

```json
{"message": "<message>"}
```

The response status code is the exception’s `status_code`, and headers come from `h5grove.encoders.encode(..., "json")`, including `Content-Type: application/json` and `Content-Length`.

Common message/status contracts preserved verbatim from shared helpers include:
- missing file: `404` with `"File not found!"`;
- unreadable file: `403` with `"Cannot read file: Permission denied!"`;
- invalid link-resolution value such as `maybe`: `422` with `"maybe is not a valid value for link resolution. Accepted values are: LinkResolution.ALL, LinkResolution.NONE or LinkResolution.ONLY_VALID"`;
- invalid encodings, incompatible encodings, and invalid dtype conversions: `422` with the shared encoder/conversion message.

Missing HDF5 paths and broken links that must be resolved are also mapped to `404` using the exact message produced by the content-resolution layer.

### Component: Endpoint handlers

All non-root handlers manually construct a `fastapi.Response` from `h5grove.encoders.encode(...)`; they do not rely on FastAPI’s automatic serialization. Encoder-provided headers such as `Content-Type`, `Content-Length`, and optional `Content-Disposition` are copied to the FastAPI response.

#### `get_root`

```python
@router.api_route("/", methods=["GET", "HEAD"])
async def get_root()
```

Health-check endpoint. `GET /` returns status `200` with body `b"ok"` and `Content-Length: 2`. `HEAD /` is served by the same route and follows FastAPI/Starlette HEAD semantics: status `200`, empty body, and the same content length for the underlying GET body.

#### `get_attr`

```python
@router.get("/attr/")
async def get_attr(
    file: str = Depends(add_base_path),
    path: str = "/",
    attr_keys: list[str] | None = Query(default=None),
)
```

Resolves `file` and `path` with the default link-resolution policy, requires the resolved content to be a resolved HDF5 entity, and returns `encode(content.attributes(attr_keys), "json")` as a FastAPI response. Repeated `attr_keys` query parameters are passed as a list and restrict the returned attribute mapping; when omitted, all attributes are returned. The route is intended for groups, datasets, and committed datatypes, not unresolved link objects.

#### `get_data`

```python
@router.get("/data/")
async def get_data(
    file: str = Depends(add_base_path),
    path: str = "/",
    dtype: str = "origin",
    format: str = "json",
    flatten: bool = False,
    selection=None,
)
```

Resolves a dataset and returns `DatasetContent.data(selection, flatten, dtype)` encoded with `encode(data, format)`. Supported `format` values and their headers/errors are those of the shared encoder (`json`, `bin`, `csv`, `npy`, `tiff`). `selection` uses the shared NumPy-style selection parser. `dtype="origin"` preserves data; `dtype="safe"` applies the shared numeric-safe conversion. This endpoint is dataset-only; wrong entity kinds are not promised a polished 4xx conversion.

#### `get_meta`

```python
@router.get("/meta/")
async def get_meta(
    file: str = Depends(add_base_path),
    path: str = "/",
    resolve_links: str = "only_valid",
)
```

Returns JSON metadata for the resolved content via `encode(content.metadata(), "json")`. This endpoint accepts `resolve_links` and forwards it to the shared content-opening flow. Valid values are `none`, `only_valid`, and `all` (with legacy `true`/`false` accepted by the shared parser). Valid links are resolved except under `none`; broken links return link metadata under `none` and `only_valid`, but produce a `404` under `all`.

#### `get_stats`

```python
@router.get("/stats/")
async def get_stats(
    file: str = Depends(add_base_path),
    path: str = "/",
    selection=None,
)
```

Resolves a dataset and returns JSON-encoded statistics from `DatasetContent.data_stats(selection)`. The `selection` parameter follows the same selection syntax as `/data/`. This endpoint is dataset-only; wrong entity kinds are outside the graceful h5grove error contract.

#### `get_paths`

```python
@router.get("/paths/")
async def get_paths(
    file: str = Depends(add_base_path),
    path: str = "/",
    resolve_links: str = "only_valid",
)
```

Returns a JSON list of reachable HDF5 paths under the group at `path`, including the base path itself. It accepts `resolve_links` with the same parsing and error behavior as `/meta/`, and delegates path enumeration to the shared path-listing content flow. The endpoint is intended for group roots.

### Component: Query-parameter scope summary

- `/attr/`: `file`, `path`, repeated `attr_keys`.
- `/data/`: `file`, `path`, `selection`, `flatten`, `dtype`, `format`; it does not use `resolve_links`.
- `/meta/`: `file`, `path`, `resolve_links`.
- `/stats/`: `file`, `path`, `selection`; it does not use `resolve_links`.
- `/paths/`: `file`, `path`, `resolve_links`.

For h5grove-generated route errors, missing files/paths map to `404`, permission failures to `403`, and invalid query arguments or unsupported dtype/encoding combinations to `422`, with the lower-layer message placed unchanged in the JSON `message` field.

## Flask integration

The Flask integration provides a ready-to-register `Blueprint` plus Flask view functions for h5grove’s read-only HDF5 endpoints. It is a thin adapter over the shared content, path-listing, query-parsing, and response-encoding contracts; Flask-specific behavior is mainly route registration, base-directory lookup, and conversion of shared h5grove errors into Flask HTTP responses.

### Component: Public blueprint and route registration

**Import Path**: `from h5grove.flask_utils import BLUEPRINT`

`BLUEPRINT` is the primary Flask entry point used by applications. It is a `flask.Blueprint` named `"h5grove"`, and all h5grove URL rules are attached to it at module import time, so `app.register_blueprint(BLUEPRINT)` is sufficient after configuring the app.

The hosting Flask application must define:

```python
app.config["H5_BASE_DIR"] = "/absolute/base/directory"
```

Each file-serving route reads the required query argument `file` and resolves it with `os.path.join(current_app.config["H5_BASE_DIR"], file_value)`. If `file` is absent, the route raises `KeyError("File argument is required")`. If `H5_BASE_DIR` is absent, the direct config lookup raises Flask’s normal config `KeyError`; the integration does not substitute a default base directory.

`URL_RULES` maps these endpoint paths to handlers and is used to initialize `BLUEPRINT`:

- `/` → `root_route`
- `/attr/` → `attr_route`
- `/data/` → `data_route`
- `/meta/` → `meta_route`
- `/paths/` → `paths_route`
- `/stats/` → `stats_route`

`root_route()` returns the plain string body `"ok"`; it is not JSON-encoded and does not use the h5grove encoder bridge.

### Component: Flask response and error bridge

#### Function: `src.h5grove.flask_utils.make_encoded_response`

**Import Path**: `from h5grove.flask_utils import make_encoded_response`

```python
def make_encoded_response(
    content,
    format_arg: str | None = "json",
    status: int | None = None,
) -> flask.Response: ...
```

Converts arbitrary h5grove content into a Flask `Response` using the shared encoder.

**Parameters:**
- `content`: object, scalar, mapping, or array-like value accepted by `h5grove.encoders.encode`.
- `format_arg`: encoding name forwarded to `encode`; `"json"` is the function default, while `None` is also valid because the encoder treats it as JSON.
- `status`: optional Flask response status. `None` leaves Flask’s default success status in place.

**Returns:** a `flask.Response` whose body is the encoded byte payload. The response headers are updated from the encoder response after construction, so encoder-provided `Content-Type`, `Content-Length`, and optional `Content-Disposition` values control the final response headers.

**Raises:** exceptions from `h5grove.encoders.encode` propagate to the caller unless the call occurs inside one of the shared content/path context managers that translates `QueryArgumentError` into a 422 response.

The Flask error factory used by the routes creates a `werkzeug.exceptions.HTTPException` with a prebuilt JSON response body shaped as `{"message": <message>}` and the requested status code. Shared file/content helpers use this for standard 403, 404, and 422 cases, including `"File not found!"` and `"Cannot read file: Permission denied!"`. Other arbitrary exceptions are not globally wrapped by `flask_utils`.

### Component: Dataset endpoint

#### Function: `src.h5grove.flask_utils.data_route`

**Import Path**: `from h5grove.flask_utils import data_route`

```python
def data_route() -> flask.Response: ...
```

Flask handler for `/data/`. It resolves the requested file and HDF5 path, requires the resolved content to be a dataset, reads the dataset value, and returns it in the requested encoding.

**Query parameters:**
- `file` (**required**): relative file path joined under `current_app.config["H5_BASE_DIR"]`.
- `path`: read with `request.args.get("path")`; omitted means `None` at the Flask layer. Shared content resolution normalizes `None` to `/`, but this endpoint then requires a `DatasetContent`.
- `selection`: read with `request.args.get("selection")`; passed through as a raw string or `None` to dataset slicing.
- `format`: read with `request.args.get("format")`; omitted means `None` at the route layer, and JSON behavior comes from the encoder accepting `None`.
- `dtype`: read with `request.args.get("dtype", None)` and forwarded unchanged to dataset dtype conversion.
- `flatten`: parsed with `parse_bool_arg(request.args.get("flatten"), fallback=False)`. Missing means `False`; any present value except case-insensitive `"false"` is `True`.

**Returns:** a `flask.Response` from `make_encoded_response(data, format_arg)`, with encoder headers preserved unchanged.

**Errors and boundaries:** missing files and unreadable files are mapped by shared helpers to 404 and 403; missing HDF5 paths and required link-resolution failures are mapped to 404; shared `QueryArgumentError` cases such as unsupported `format`, unsupported `dtype`, invalid `resolve_links`, or incompatible encoding/content combinations are mapped to 422 when raised within the route’s content context. Plain `ValueError` cases from invalid slice dimensionality are not specially converted by the Flask adapter.

### Component: Companion Flask route handlers

The remaining handlers use the same filename resolution and response bridge:

- `attr_route()` serves `/attr/`. It reads `path` with `request.args.get("path")`. It reads repeated `attr_keys` with `request.args.getlist("attr_keys")` only when the key is present; otherwise it passes `None`, meaning all attributes. It requires resolved entity content and returns JSON-encoded attribute values.
- `meta_route()` serves `/meta/`. It reads `path` with `request.args.get("path")` and `resolve_links` with `request.args.get("resolve_links", None)`. Downstream parsing applies the shared fallback of `only_valid`; valid link-resolution modes and broken-link behavior match the core content contract.
- `paths_route()` serves `/paths/`. It reads `path` and `resolve_links` the same way as `meta_route()` and delegates to shared path listing. The returned JSON list includes the base path first and follows the shared traversal/link-resolution contract.
- `stats_route()` serves `/stats/`. It reads `path` and optional raw-string `selection`, requires dataset content, and returns JSON-encoded statistics from the shared dataset statistics contract.

Although `src.h5grove.flask_utils.data_route` and `src.h5grove.flask_utils.make_encoded_response` are importable module globals, applications normally interact with the integration by importing and registering `BLUEPRINT`; direct route-function imports are primarily useful for custom Flask wiring.

## Tornado integration

The Tornado integration exposes h5grove’s read-only HDF5 operations as `tornado.web.RequestHandler` classes plus a route-registration helper for `/`, `/attr/`, `/data/`, `/meta/`, `/paths/`, and `/stats/`. It adapts Tornado query handling to the shared content, path-listing, encoding, and error-mapping layers, with optional CORS headers.

### Component: public module surface and route registration

**Canonical module:** `h5grove.tornado_utils`

The module exports `RootHandler`, `BaseHandler`, `AttributeHandler`, `DataHandler`, `MetadataHandler`, `StatisticsHandler`, and `get_handlers` in `__all__`. `ContentHandler`, `PathsHandler`, and `create_error` are also module attributes and are importable from `h5grove.tornado_utils`, but they are not listed in `__all__`. The repository-internal qualified names `src.h5grove.tornado_utils.ContentHandler` and `src.h5grove.tornado_utils.DataHandler` correspond to the public module attributes `h5grove.tornado_utils.ContentHandler` and `h5grove.tornado_utils.DataHandler`.

**Import Path:** `from h5grove.tornado_utils import get_handlers`

```python
def get_handlers(base_dir: str | None, allow_origin: str | None = None): ...
```

Returns a Tornado application handler table as `(pattern, handler_class, init_args)` tuples, in this exact order:

1. `(r"/", RootHandler, {"base_dir": base_dir, "allow_origin": allow_origin})`
2. `(r"/attr/.*", AttributeHandler, init_args)`
3. `(r"/data/.*", DataHandler, init_args)`
4. `(r"/meta/.*", MetadataHandler, init_args)`
5. `(r"/paths/.*", PathsHandler, init_args)`
6. `(r"/stats/.*", StatisticsHandler, init_args)`

`base_dir` is stored and later joined with the request’s `file` query argument. Although annotated as nullable, the normal runtime contract is to pass a directory path usable by `os.path.join`; the handler does not add special handling for `None`. `allow_origin`, when not `None`, is copied verbatim into `Access-Control-Allow-Origin`.

### Component: base request lifecycle and error bridge

**Import Path:** `from h5grove.tornado_utils import BaseHandler, RootHandler`

```python
class BaseHandler(tornado.web.RequestHandler):
    def initialize(self, base_dir: str, allow_origin: str | None = None) -> None: ...
    def get(self): ...
    def get_response(self, full_file_path: str, path: str | None, resolve_links: str | None) -> Response: ...
    def prepare(self): ...
    def write_error(self, status_code: int, **kwargs: Any) -> None: ...
```

`BaseHandler.initialize` stores `base_dir` and `allow_origin`. `prepare` sets `Access-Control-Allow-Origin` whenever `allow_origin` is configured; `write_error` reapplies the same CORS behavior, so both successful and error responses carry the header.

For non-root endpoints, `BaseHandler.get()` requires the query argument `file`; if it is absent, Tornado’s missing-argument error path is used. It also reads `path` with default `None` and `strip=False`, reads optional `resolve_links` with default `None`, joins `base_dir` and `file`, calls `self.get_response(full_file_path, path, resolve_links)`, copies every header from the returned `h5grove.encoders.Response`, writes `response.content`, and finishes the request. `BaseHandler.get_response(...)` is an override point and raises `NotImplementedError` in the base class.

Tornado-specific error translation is performed through `create_error(status_code: int, message: str)`, which returns `tornado.web.HTTPError(status_code=status_code, reason=message)`. Error responses are finished with a dictionary body of the form `{"message": <reason>}`, using Tornado’s normal dict serialization.

```python
class RootHandler(BaseHandler):
    def get(self): ...
    def head(self): ...
```

`RootHandler` serves `/`: `GET` returns the plain body `ok`, and `HEAD` returns an empty body.

### Component: content-backed endpoint abstraction

**Import Path:** `from h5grove.tornado_utils import ContentHandler`

```python
class ContentHandler(BaseHandler):
    def get_response(self, full_file_path: str, path: str | None, resolve_links: str | None) -> Response: ...
    def get_content_response(self, content: EntityContent) -> Response: ...
```

`ContentHandler` is the shared base for endpoints that resolve one HDF5 entity before producing a response. Its `get_response(...)` uses the shared file/content context manager with the Tornado `create_error` bridge, obtains an `EntityContent`, delegates response creation to `get_content_response(...)`, and returns the resulting `Response` after the content context has exited. `get_content_response(...)` is the subclass hook and raises `NotImplementedError` on `ContentHandler` itself.

`AttributeHandler`, `DataHandler`, `MetadataHandler`, and `StatisticsHandler` subclass `ContentHandler`; each returns an `h5grove.encoders.Response` produced by the shared encoder.

### Component: endpoint-specific handlers

**Import Path:** `from h5grove.tornado_utils import DataHandler`

```python
class DataHandler(ContentHandler):
    def get_content_response(self, content: EntityContent) -> Response: ...
```

`DataHandler` implements `/data/`. It requires the resolved content to be a dataset, then reads these query arguments:

- `dtype`: default `None`; forwarded to `DatasetContent.data(...)`. `None` is interpreted by the shared conversion layer like origin/no conversion.
- `format`: default `None`; forwarded to `encode(...)`. `None` is interpreted by the shared encoder like JSON.
- `selection`: default `None`; forwarded as the dataset selection.
- `flatten`: read with default `None` and parsed with `parse_bool_arg(..., fallback=False)`, so missing means `False`, case-insensitive `"false"` means `False`, and any other provided value means `True`.

The handler calls the dataset read with `(selection, flatten, dtype)` and encodes the result using `format`. Supported data formats and dtype restrictions are exactly those of the shared `encode` and `DatasetContent.data` contracts.

Other content-backed handlers:

```python
class AttributeHandler(ContentHandler):
    def get_content_response(self, content: EntityContent) -> Response: ...

class MetadataHandler(ContentHandler):
    def get_content_response(self, content: EntityContent) -> Response: ...

class StatisticsHandler(ContentHandler):
    def get_content_response(self, content: EntityContent) -> Response: ...
```

- `AttributeHandler` serves `/attr/`. It requires a resolved entity, reads repeated `attr_keys` with `strip=False`, and converts an absent parameter from Tornado’s empty list to `None`, so the default response contains all attributes. When one or more `attr_keys` are supplied, only those attributes are returned.
- `MetadataHandler` serves `/meta/` by JSON-encoding `content.metadata()`. The optional `resolve_links` query argument is handled before this method by the shared content-resolution flow.
- `StatisticsHandler` serves `/stats/`. It requires dataset content, reads optional `selection` with default `None`, and returns encoded `content.data_stats(selection)`.

`PathsHandler` is intentionally separate from `ContentHandler`:

```python
class PathsHandler(BaseHandler):
    def get_response(self, full_file_path: str, path: str | None, resolve_links: str | None) -> Response: ...
```

It subclasses `BaseHandler` directly and overrides `get_response(...)` because `/paths/` lists paths under a group rather than serializing a single resolved entity. It delegates to the shared path-listing context manager with the same Tornado `create_error` bridge, then JSON-encodes the resulting list.

### Component: Tornado endpoint error and response contracts

All non-root endpoint success responses copy headers from `h5grove.encoders.Response`, including `Content-Type`, `Content-Length`, and any format-specific `Content-Disposition`. The shared lower layers determine payload schemas for metadata, attributes, data, statistics, and paths.

At the Tornado boundary, the framework-visible status mapping is:

- `404` for missing files, missing HDF5 paths, and broken links when `resolve_links=all` requires resolution;
- `403` for unreadable files;
- `422` for invalid query arguments such as an invalid `resolve_links` value, unsupported `dtype`, unsupported `format`, or format/content incompatibility;
- Tornado’s missing-argument error behavior for requests without the required `file` query argument.

Error bodies have the stable shape `{"message": <reason>}` and receive the configured CORS header just like successful responses.

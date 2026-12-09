Implement the Python repository from scratch in `/workspace/singer-python` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`singer-python` is the reference Python utility library for building software that speaks the [Singer](https://www.singer.io/) data integration protocol. It is primarily a **Python library** for tap and target authors: code uses it to emit and parse Singer messages on standard streams, model catalogs and schemas, and manage the state needed for incremental syncs.

At its core, the package wraps the mechanics of a Singer pipeline in reusable Python interfaces. It provides message classes and `write_*` helpers for `SCHEMA`, `RECORD`, `STATE`, and experimental `ACTIVATE_VERSION` messages; object models for Singer catalogs, metadata, and JSON Schema; and runtime helpers that match common tap workflows such as loading config/state/catalog files, selecting streams and fields, transforming records to match declared schemas, and updating bookmarks as a sync progresses.

Major workflows in this repository include:
- **Singer message I/O** for writing protocol messages to stdout and parsing them back into Python objects.
- **Catalog, schema, and metadata handling** for discovery output, stream selection, and field-level inclusion rules.
- **Record transformation and schema generation** to coerce extracted data into Singer-compatible shapes or infer schemas from sample records.
- **State and bookmark management** for incremental replication, resume behavior, and state diff inspection.
- **Tap runtime support** through standard argument parsing, logging, retry helpers, and structured metrics emission.

Most users interact with this repository by importing `singer` in a tap or target implementation rather than through a standalone CLI application.

## Singer message I/O

This ability covers the Singer wire-format message layer: constructing message objects, serializing them to compact JSON, parsing JSON back into typed messages, and emitting stdout-oriented `SCHEMA`, `RECORD`, `STATE`, and experimental `ACTIVATE_VERSION` messages.

### Component: Public import surface

The canonical implementation module is `singer.messages`, and the package root re-exports the message API. For each documented message class/function below, support both the canonical module import form and package-root access, including `import singer; singer.<name>` and `import singer; singer.messages.<name>` where applicable. In particular, callers use `singer.RecordMessage`, `singer.SchemaMessage`, `singer.StateMessage`, `singer.format_message`, `singer.parse_message`, `singer.write_message`, `singer.write_record`, `singer.write_schema`, and `singer.write_state`.

### Component: Message object model

#### Class: `singer.messages.Message`

**Import Path**: `from singer.messages import Message`; also re-exported as `import singer; singer.Message`.

```python
class Message:
    def asdict(self) -> dict: ...
```

Base class for message objects. `asdict()` on the base class raises `Exception("Not implemented")`. Equality is value-based: two objects compare equal only when the other object is also a `Message` instance and both `asdict()` results are equal. `repr(message)` returns `ClassName(k=v, ...)` from the items of `asdict()` in that dict's iteration order, formatting values with normal `str(...)` conversion. `str(message)` returns `str(message.asdict())`. These inherited behaviors apply to `singer.messages.RecordMessage`, `singer.messages.SchemaMessage`, and `singer.messages.StateMessage`.

#### Class: `singer.messages.RecordMessage`

**Import Path**: primary `from singer.messages import RecordMessage`; also `import singer; singer.RecordMessage` and `import singer; singer.messages.RecordMessage`.

```python
class RecordMessage(Message):
    def __init__(self, stream: str, record: dict, version: object = None,
                 time_extracted: "datetime | None" = None) -> None: ...
```

Represents a `RECORD` message. `stream`, `record`, `version`, and `time_extracted` are stored as attributes.

**Raises**: `ValueError` when `time_extracted` is truthy and has no `tzinfo`, with exact message `"'time_extracted' must be either None or an aware datetime (with a time zone)"`.

**Method: `singer.messages.RecordMessage.asdict`**
```python
def asdict(self) -> dict: ...
```
Returns a dict in this order: `type: "RECORD"`, `stream`, `record`, then optional `version` when `version is not None`, then optional `time_extracted` when truthy. `time_extracted` may be any aware datetime; it is converted to UTC before formatting as Singer timestamp text such as `1970-01-02T00:00:00.000000Z`.

#### Class: `singer.messages.SchemaMessage`

**Import Path**: primary `from singer.messages import SchemaMessage`; also `import singer; singer.SchemaMessage` and `import singer; singer.messages.SchemaMessage`.

```python
class SchemaMessage(Message):
    def __init__(self, stream: str, schema: dict, key_properties: object,
                 bookmark_properties: object = None) -> None: ...
```

Represents a `SCHEMA` message. The constructor stores `key_properties` exactly as supplied; direct construction does not normalize or validate it. `bookmark_properties` is normalized only when it is a `str` or `bytes`, in which case it becomes a one-item list. If `bookmark_properties` is truthy and not a list after that normalization, raise `Exception("bookmark_properties must be a string or list of strings")`.

**Method: `singer.messages.SchemaMessage.asdict`**
```python
def asdict(self) -> dict: ...
```
Returns a dict in this order: `type: "SCHEMA"`, `stream`, `schema`, `key_properties`. It includes `bookmark_properties` only when the stored value is truthy; falsey values such as `None` or `[]` are omitted.

#### Class: `singer.messages.StateMessage`

**Import Path**: primary `from singer.messages import StateMessage`; also `import singer; singer.StateMessage` and `import singer; singer.messages.StateMessage`.

```python
class StateMessage(Message):
    def __init__(self, value: dict) -> None: ...
```

Represents a `STATE` message.

**Method: `singer.messages.StateMessage.asdict`**
```python
def asdict(self) -> dict: ...
```
Returns exactly `{"type": "STATE", "value": self.value}` in that order.

#### Experimental class: `ActivateVersionMessage`

Publicly available as `from singer.messages import ActivateVersionMessage` and `import singer; singer.ActivateVersionMessage`.

```python
class ActivateVersionMessage(Message):
    def __init__(self, stream: str, version: object) -> None: ...
```

Represents an experimental `ACTIVATE_VERSION` message for versioned streams. `asdict()` returns `{"type": "ACTIVATE_VERSION", "stream": stream, "version": version}` in that order.

### Component: Parsing and formatting

#### Function: `singer.messages.parse_message`

**Import Path**: primary `from singer.messages import parse_message`; also `import singer; singer.parse_message` and `import singer; singer.messages.parse_message`.

```python
def parse_message(msg: str) -> "Message | None": ...
```

Parses a JSON string into a typed message object:
- `type == "RECORD"` -> `singer.messages.RecordMessage`
- `type == "SCHEMA"` -> `singer.messages.SchemaMessage`
- `type == "STATE"` -> `singer.messages.StateMessage`
- `type == "ACTIVATE_VERSION"` -> `ActivateVersionMessage`
- any other `type` -> `None`

JSON integer values are parsed as `int`; JSON decimal numbers in records are preserved as `decimal.Decimal`, including very large decimal values. Required keys are enforced after decoding. Missing required keys raise plain `Exception` with exact message template `Message is missing required key '<key>': <decoded_message_dict>`. Required keys are: `type` for all messages; `stream` and `record` for `RECORD`; `stream`, `schema`, and `key_properties` for `SCHEMA`; `value` for `STATE`; and `stream` and `version` for `ACTIVATE_VERSION`.

For `RECORD.time_extracted`: if the field is absent or falsey, the parsed `RecordMessage.time_extracted` is `None`; if timestamp parsing raises, a warning message `unable to parse time_extracted with ciso8601 library` is logged and `None` is used; if parsing succeeds but returns a naive datetime, `RecordMessage` raises the `ValueError` described above.

#### Function: `singer.messages.format_message`

**Import Path**: primary `from singer.messages import format_message`; also `import singer; singer.format_message` and `import singer; singer.messages.format_message`.

```python
def format_message(message: Message, ensure_ascii: bool = True) -> str: ...
```

Returns a JSON `str` for `message.asdict()` with no trailing newline. Decimal values are serialized in a decimal-compatible way. `ensure_ascii` defaults to `True`, so non-ASCII characters are escaped by default; with `ensure_ascii=False`, characters such as `é` are preserved. Field order in the output follows the insertion order of each message's `asdict()` result; keys are not sorted.

### Component: Writing messages to stdout

#### Function: `singer.messages.write_message`

**Import Path**: primary `from singer.messages import write_message`; also `import singer; singer.write_message` and `import singer; singer.messages.write_message`.

```python
def write_message(message: Message, ensure_ascii: bool = True) -> None: ...
```

Writes `format_message(message, ensure_ascii=ensure_ascii) + "\n"` to `sys.stdout`, flushes stdout, and returns `None`.

#### Function: `singer.messages.write_record`

**Import Path**: primary `from singer.messages import write_record`; also `import singer; singer.write_record` and `import singer; singer.messages.write_record`.

```python
def write_record(stream_name: str, record: dict, stream_alias: str = None,
                 time_extracted: "datetime | None" = None) -> None: ...
```

Builds a `RecordMessage` with stream name `stream_alias or stream_name`, forwards `record` and `time_extracted`, writes it with `write_message`, and returns `None`. The same aware-datetime validation and UTC serialization rules as `RecordMessage` apply.

#### Function: `singer.messages.write_schema`

**Import Path**: primary `from singer.messages import write_schema`; also `import singer; singer.write_schema` and `import singer; singer.messages.write_schema`.

```python
def write_schema(stream_name: str, schema: dict, key_properties: object,
                 bookmark_properties: object = None,
                 stream_alias: str = None) -> None: ...
```

Normalizes `key_properties` only in this writer: `str` or `bytes` becomes a one-item list; any non-list value after normalization raises `Exception("key_properties must be a string or list of strings")`. It builds a `SchemaMessage` with stream name `stream_alias or stream_name`, forwards `bookmark_properties` to that constructor for its own validation, writes the message, and returns `None`.

#### Function: `singer.messages.write_state`

**Import Path**: primary `from singer.messages import write_state`; also `import singer; singer.write_state` and `import singer; singer.messages.write_state`.

```python
def write_state(value: dict) -> None: ...
```

Builds a `singer.messages.StateMessage` containing `value`, writes it with `write_message`, and returns `None`.

#### Experimental writer: `write_version`

Publicly available as `from singer.messages import write_version` and `import singer; singer.write_version`.

```python
def write_version(stream_name: str, version: object) -> None: ...
```

Builds an `ActivateVersionMessage(stream_name, version)`, writes it with `write_message`, and returns `None`. The package also exposes `write_records(stream_name, records)`, which iterates records and emits each one with `write_record`.

## Catalog modeling and stream selection

This ability models Singer discovery catalogs as Python objects, converts them to and from catalog JSON, writes discovery output, and iterates selected streams in an order compatible with resuming from `state['currently_syncing']`.

### Component: Catalog entry model

#### Class: `singer.catalog.CatalogEntry`

**Import Path:** primary `from singer.catalog import CatalogEntry`; also re-exported as `from singer import CatalogEntry`.

**Signature:**
```python
class CatalogEntry:
    def __init__(
        self,
        tap_stream_id=None,
        stream=None,
        key_properties=None,
        schema=None,
        replication_key=None,
        is_view=None,
        database=None,
        table=None,
        row_count=None,
        stream_alias=None,
        metadata=None,
        replication_method=None,
    ): ...
```

A `CatalogEntry` represents one stream entry in a Singer catalog. The constructor stores the supplied values directly as instance attributes; it does not normalize or validate them. In normal catalog-loading flows, `schema` is a `singer.schema.Schema` instance and `metadata` is Singer raw list-form metadata shaped like `[{'breadcrumb': ..., 'metadata': ...}, ...]`.

**Behavior notes:**
- `__str__` returns the string form of the entry's stored attribute dictionary.
- Equality is structural over stored attributes: two entries compare equal when their instance attribute dictionaries match.

##### `singer.catalog.CatalogEntry.is_selected`

**Signature:**
```python
def is_selected(self): ...
```

Returns the raw truthy/falsy selection value for the stream. The schema-level marker is checked first via `self.schema.selected`; if that is falsey, the method consults top-level metadata key `'selected'` at breadcrumb `()` after converting raw metadata list form to the compiled metadata map. A metadata entry with `breadcrumb: []` is therefore the top-level stream metadata entry. With a `Schema()` whose `selected` is `None` and metadata without a top-level selected value, the result is falsey (`None`), not necessarily the boolean `False`. Callers should provide a schema object with a `selected` attribute and iterable raw metadata when using selection.

##### `singer.catalog.CatalogEntry.to_dict`

**Signature:**
```python
def to_dict(self) -> dict: ...
```

Serializes one entry to Singer catalog JSON. Field names and inclusion rules are part of the compatibility contract:

- Included only when truthy: `tap_stream_id`, `database_name` from `database`, and `table_name` from `table`.
- Included whenever the attribute is not `None`, preserving falsey values such as `[]`, `{}`, `False`, `0`, or empty strings where applicable: `replication_key`, `replication_method`, `key_properties`, `schema`, `is_view`, `stream`, `row_count`, `stream_alias`, and `metadata`.
- `schema` is serialized by calling `self.schema.to_dict()`.
- `database` and `table` are emitted under Singer wire keys `database_name` and `table_name`.

### Component: Catalog container, loading, lookup, and selection

#### Class: `singer.catalog.Catalog`

**Import Path:** primary `from singer.catalog import Catalog`; also re-exported as `from singer import Catalog`.

**Signature:**
```python
class Catalog:
    def __init__(self, streams): ...
```

`Catalog` stores `streams` as the ordered list supplied by the caller, normally a list of `CatalogEntry` objects. `__str__` returns the string form of the catalog's stored attribute dictionary. Equality is structural over stored attributes, so catalogs with equal `streams` lists compare equal.

##### `singer.catalog.Catalog.from_dict`

**Signature:**
```python
@classmethod
def from_dict(cls, data) -> "Catalog": ...
```

Builds a `Catalog` from a mapping whose required `streams` key contains a list of stream dictionaries. For each stream dictionary, it constructs a `CatalogEntry` and maps Singer JSON keys as follows: `tap_stream_id`, `stream`, `replication_key`, `key_properties`, `is_view`, `stream_alias`, `metadata`, and `replication_method` are copied by their same names; `database_name` maps to `database`; `table_name` maps to `table`; `schema` is converted with `singer.schema.Schema.from_dict(stream.get('schema'))`. The top-level `streams` key is accessed directly, so missing it raises the normal Python `KeyError`. A missing or `None` schema is passed through to `Schema.from_dict` and is not specially handled by `Catalog.from_dict`.

##### `singer.catalog.Catalog.to_dict`

**Signature:**
```python
def to_dict(self) -> dict: ...
```

Returns `{'streams': [...]}` where the list preserves catalog stream order and each item is produced by `singer.catalog.CatalogEntry.to_dict`.

##### `singer.catalog.Catalog.get_stream`

**Signature:**
```python
def get_stream(self, tap_stream_id): ...
```

Returns the first `CatalogEntry` in `self.streams` whose `tap_stream_id` equals the argument. Returns `None` when no stream matches.

##### `singer.catalog.Catalog.get_selected_streams`

**Signature:**
```python
def get_selected_streams(self, state): ...
```

Returns a lazy generator/iterator of selected `CatalogEntry` objects; it does not return a list. Selection is delegated to `CatalogEntry.is_selected()`. Unselected streams are skipped and logged with message template `Skipping stream: %s` and the skipped entry's `tap_stream_id`.

The iteration order starts from the catalog's stored stream order, then applies resume ordering using `singer.bookmarks.get_currently_syncing(state)`: if the state has a non-`None` `currently_syncing` value matching a stream's `tap_stream_id`, that stream is moved to the front, followed by later streams and then earlier streams. If `currently_syncing` is absent, `None`, or names no stream in the catalog, the order remains unchanged. Filtering by selection happens after this ordering step.

##### `Catalog.load` and `Catalog.dump`

**Signatures:**
```python
@classmethod
def load(cls, filename): ...

def dump(self): ...
```

`Catalog.load(filename)` opens `filename` using UTF-8 text encoding, parses JSON, and returns `Catalog.from_dict(parsed_json)`. `Catalog.dump()` writes `json.dump(self.to_dict(), sys.stdout, indent=2)` to standard output; it does not add an explicit newline or flush.

### Component: Writing discovery catalogs

#### Function: `singer.catalog.write_catalog`

**Import Path:** `from singer.catalog import write_catalog`

**Signature:**
```python
def write_catalog(catalog): ...
```

Writes a catalog-like object's `to_dict()` representation to `sys.stdout` using `json.dump(..., indent=2)`. The function expects `catalog.streams` to exist so it can detect an empty catalog. If `catalog.streams` is falsey, it logs the exact warning message `Catalog being written with no streams.` through the module logger configured by `singer.logger.get_logger()`. The function performs no explicit newline append and no explicit stdout flush.

### Cross-module compatibility notes

Catalog serialization depends on `singer.schema.Schema.to_dict` for entry schemas and `singer.schema.Schema.from_dict` when loading raw catalog JSON. Stream selection depends on Singer metadata raw list entries with `breadcrumb` and `metadata` keys, and on the bookmark/state convention that the currently-resuming stream id is stored at top-level key `currently_syncing`.

## Schema object modeling

This ability provides the Python object model used for JSON Schema nodes in Singer catalogs and discovery output. `singer.schema.Schema` can represent nested object properties, array item schemas, Singer selection metadata, and selected JSON Schema keywords while round-tripping to and from raw dictionaries.

### Component: JSON Schema object model

**Import Path:** canonical `from singer.schema import Schema`; also supported via package re-export as `from singer import Schema`.

#### Class: `singer.schema.Schema`

**Signature:**
```python
class Schema:
    def __init__(
        self,
        type=None,
        format=None,
        properties=None,
        items=None,
        selected=None,
        inclusion=None,
        description=None,
        minimum=None,
        maximum=None,
        exclusiveMinimum=None,
        exclusiveMaximum=None,
        multipleOf=None,
        maxLength=None,
        minLength=None,
        additionalProperties=None,
        anyOf=None,
        patternProperties=None,
    ): ...
```

`Schema` is a lightweight attribute container for one schema node. The constructor performs no validation, normalization, or automatic conversion: each accepted value is stored directly as an instance attribute. In normal recursive schemas, `properties` is a mapping from property name to `Schema`, and `items` is a `Schema`; callers that pass other shapes may see normal Python errors later when serialization expects `.items()` or `.to_dict()`.

The instance attributes are established in this observable order, which also affects `repr(schema)` and `str(schema)` output ordering through dictionary insertion order: `type`, `properties`, `items`, `selected`, `inclusion`, `description`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`, `maxLength`, `minLength`, `anyOf`, `format`, `additionalProperties`, `patternProperties`.

**Core object behavior:**
- `str(schema)` returns `json.dumps(schema.to_dict())` using the default JSON formatting options: no indentation, no sorting, and the key order produced by `to_dict()`.
- `repr(schema)` returns an evaluable constructor-style string of the form `Schema(name=repr(value), ...)` containing every key/value from `schema.__dict__` in insertion order. In a context where `Schema` is bound, evaluating this representation reconstructs an equivalent object for atomic and nested schemas.
- Equality compares `self.__dict__ == other.__dict__` directly. There is no `isinstance` guard: unrelated objects with a compatible `__dict__` compare by those attributes, and comparing to an object without `__dict__` may raise `AttributeError`.

### Component: Dictionary serialization

#### `singer.schema.Schema.to_dict`

**Signature:**
```python
def to_dict(self) -> dict: ...
```

`singer.schema.Schema.to_dict` serializes a `Schema` object into a raw JSON-Schema-like dictionary.

**Returns:**
- A new `dict`.
- If `self.properties is not None`, a first key `properties` whose value is a mapping preserving the original property iteration order and whose values are each child schema’s `to_dict()` result.
- If `self.items is not None`, a following key `items` whose value is `self.items.to_dict()`.
- Then each standard stored keyword is emitted in this fixed order whenever the corresponding attribute is not `None`: `selected`, `inclusion`, `description`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`, `maxLength`, `minLength`, `format`, `type`, `additionalProperties`, `anyOf`, `patternProperties`.

The inclusion rule is strictly `is not None`, not truthiness. Falsey values such as `False`, `0`, `[]`, and `{}` must be preserved. `anyOf` and `patternProperties` are emitted exactly as stored; they are not recursively converted by `to_dict()`.

### Component: Dictionary loading

#### `singer.schema.Schema.from_dict`

**Signature:**
```python
@classmethod
def from_dict(cls, data, **schema_defaults) -> "Schema": ...
```

`singer.schema.Schema.from_dict` builds a recursive `Schema` object graph from a raw schema mapping.

**Parameters:**
- `data`: mapping-like raw schema object. It must support `.get(...)` and membership checks; `None` is not special-cased and will raise the normal Python `AttributeError` when `.get` is accessed.
- `**schema_defaults`: default constructor keyword arguments applied to this schema node and recursively to child schemas unless overridden as described below.

**Returns:** a new `Schema` instance.

**Behavior:**
- The method starts from a shallow copy of `schema_defaults` for the current node.
- If `data.get('properties') is not None`, each property value is converted with `Schema.from_dict(child_value, **schema_defaults)` and assigned to `properties` on the current node. Child schemas receive the original defaults, not values discovered from the parent schema.
- If `data.get('items') is not None`, it is converted with `Schema.from_dict(items_value, **schema_defaults)` and assigned to `items` on the current node.
- For the standard keywords `selected`, `inclusion`, `description`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`, `maxLength`, `minLength`, `format`, `type`, `additionalProperties`, `anyOf`, and `patternProperties`, key presence in `data` overwrites the default for that key, even when the explicit value is falsey or `None`.
- Only `properties` and `items` are recursively wrapped as `Schema` objects. `anyOf` and `patternProperties` remain raw list/dict structures as supplied by `data` or by defaults.

**Raises:** no custom validation exceptions. Non-mapping inputs, malformed nested property mappings, or child values that cannot be converted propagate normal Python exceptions such as `AttributeError`.

### Component: Round-tripping with catalogs

Catalog loading uses this same boundary: a stream schema payload is converted into `singer.schema.Schema` through `singer.schema.Schema.from_dict`, and catalog serialization later calls `singer.schema.Schema.to_dict`. Consequently, catalog stream schema payloads must be present and mapping-shaped before schema loading; a missing schema passed as `None` is not converted into an empty schema automatically.

## Metadata compilation and field selection

This ability covers Singer metadata as a Python-side catalog structure and as the compiled lookup form used for stream and field selection. The direct public helpers are `singer.metadata.get_standard_metadata`, which generates standard metadata entries for a stream schema, and `singer.metadata.to_map`, which compiles list-form metadata into breadcrumb-keyed lookup data.

### Component: Metadata list/map conversion

#### Function: `singer.metadata.to_map`

**Import Path**: `from singer.metadata import to_map`

**Signature:**
```python
def to_map(raw_metadata): ...
```

**Parameters:**
- `raw_metadata`: an iterable of metadata entries. Each entry is expected to be subscriptable with keys `'breadcrumb'` and `'metadata'`.

**Returns:**
- A new outer `dict` mapping breadcrumb tuples to metadata dictionaries:
  ```python
  {tuple(entry['breadcrumb']): entry['metadata'] for entry in raw_metadata}
  ```

**Notes (Logic & Behavior):**
- Breadcrumbs are normalized with `tuple(...)`; for example, both `[]` and `()` compile to the top-level key `()`.
- Metadata values are the original inner metadata dict objects from `raw_metadata`, not deep copies.
- If multiple entries normalize to the same breadcrumb, the later entry wins in the returned map.
- The function performs no custom validation and does not mutate `raw_metadata`. Missing keys, non-subscriptable entries, or non-iterable breadcrumbs surface as ordinary Python exceptions such as `KeyError` or `TypeError`.
- The compiled map returned by `to_map` is the form consumed by catalog selection and transform-time field filtering.

### Component: Standard stream metadata generation

#### Function: `singer.metadata.get_standard_metadata`

**Import Path**: `from singer.metadata import get_standard_metadata`

**Signature:**
```python
def get_standard_metadata(
    schema=None,
    schema_name=None,
    key_properties=None,
    valid_replication_keys=None,
    replication_method=None,
): ...
```

**Parameters:**
- `schema`: optional raw JSON-Schema-like mapping. When truthy, it must provide a `'properties'` mapping; those property names drive field-level metadata entries.
- `schema_name`: optional name written as top-level `'schema-name'` only when both `schema` and `schema_name` are truthy.
- `key_properties`: optional list-like value. When it is not `None`, it is emitted at the top-level breadcrumb under `'table-key-properties'`, including the empty list `[]`.
- `valid_replication_keys`: optional list-like value. When it is not `None`, it is emitted at the top-level breadcrumb under `'valid-replication-keys'`, including the empty list `[]`.
- `replication_method`: optional value. When truthy, it is emitted at the top-level breadcrumb under `'forced-replication-method'`.

**Returns:**
- A fresh Python `list` of metadata entries shaped exactly as:
  ```python
  {'breadcrumb': <tuple>, 'metadata': <dict>}
  ```
- The top-level stream breadcrumb in returned Python objects is the tuple `()`. Field breadcrumbs are tuples of the form `('properties', field_name)`.

**Notes (Logic & Behavior):**
- With no arguments, it returns `[]`.
- Top-level metadata is accumulated at breadcrumb `()` using these keys when their conditions are met: `'table-key-properties'`, `'forced-replication-method'`, `'valid-replication-keys'`, `'inclusion'`, and `'schema-name'`.
- When `schema` is truthy, top-level `'inclusion': 'available'` is emitted, then one field entry is emitted for each key in `schema['properties']`.
- For each top-level schema property:
  - if `key_properties` is truthy and contains the field name, the field metadata is `{'inclusion': 'automatic'}`;
  - otherwise the field metadata is `{'inclusion': 'available'}`.
- `key_properties=[]` still emits top-level `{'table-key-properties': []}` but marks no field as automatic, because the per-field automatic rule requires `key_properties` to be truthy and to contain the field name.
- `valid_replication_keys=[]` still emits top-level `{'valid-replication-keys': []}`.
- `schema_name` is skipped when `schema` is falsey, and is also skipped when `schema_name` itself is falsey.
- The function creates new list/dict structures for its output and does not mutate the supplied arguments.
- There is no custom validation layer. If `schema` is truthy but lacks the expected `'properties'` structure, ordinary Python errors such as `KeyError` or attribute errors from the provided object can surface.
- Output order is deterministic for normal dictionaries: the top-level breadcrumb entry is inserted when the first top-level metadata key is written; field entries then follow `schema['properties']` iteration order. Within the top-level metadata dict, keys are written in parameter-processing order: `'table-key-properties'`, `'forced-replication-method'`, `'valid-replication-keys'`, `'inclusion'`, then `'schema-name'` when applicable.

### Component: Supporting lookup and selection semantics

`singer.metadata.get` is the supporting lookup used with compiled metadata maps. Its compatibility contract is: `singer.metadata.get(compiled_metadata, breadcrumb, k)` returns the value for key `k` in the metadata dict at `breadcrumb`, or `None` when the breadcrumb or key is absent. It does not create missing breadcrumbs.

The module also has an inverse list conversion role used by `get_standard_metadata`: compiled breadcrumb maps are represented externally as a Python list containing one `{'breadcrumb': tuple_breadcrumb, 'metadata': metadata_dict}` entry per compiled breadcrumb.

Downstream selection-aware code relies on the same metadata conventions:
- A stream can be considered selected by top-level compiled metadata containing `{'selected': True}` at breadcrumb `()`.
- Field filtering reads compiled metadata at field breadcrumbs such as `('properties', 'name')`, nested object breadcrumbs such as `('properties', 'addr', 'properties', 'amount')`, and array-item breadcrumbs such as `('properties', 'items', 'items', 'properties', 'amount')`.
- Field inclusion modes have these effective meanings: `'automatic'` is always kept, `'unsupported'` is always dropped, and `'available'` follows the explicit `selected` value when present or a caller-supplied default otherwise.

Together, `singer.metadata.get_standard_metadata` and `singer.metadata.to_map` provide the standard path from discovered schema fields to compiled metadata lookups used by catalog selection and record transformation.

## Record transformation and schema enforcement

This ability turns raw Python records into schema-shaped Singer data by filtering fields with compiled Singer metadata, coercing values to JSON-Schema-compatible types, normalizing datetimes and Singer decimals, resolving schema references, and raising path-aware schema mismatch errors when coercion cannot succeed.

### Component: Public import forms and datetime modes

The canonical module for this ability is `singer.transform`. Direct imports and wildcard imports from that module expose the transformation classes, functions, and constants.

**Import Path:** `from singer.transform import Transformer, SchemaMismatch, transform, resolve_schema_references, unix_seconds_to_datetime, unix_milliseconds_to_datetime`

**Also supported:** `from singer.transform import *` exposes `Transformer`, `SchemaMismatch`, `transform`, `resolve_schema_references`, `unix_seconds_to_datetime`, `unix_milliseconds_to_datetime`, and the datetime parsing constants below.

**Package-root note:** `from singer import transform` imports the top-level convenience function `singer.transform.transform`, not the `singer.transform` module object in this repository version.

Datetime parsing mode constants used by `singer.transform.Transformer` and `singer.transform.transform`:
- `NO_INTEGER_DATETIME_PARSING = "no-integer-datetime-parsing"`
- `UNIX_SECONDS_INTEGER_DATETIME_PARSING = "unix-seconds-integer-datetime-parsing"`
- `UNIX_MILLISECONDS_INTEGER_DATETIME_PARSING = "unix-milliseconds-integer-datetime-parsing"`

### Component: Primary transformation API

#### Class: `singer.transform.Transformer`

**Import Path:** `from singer.transform import Transformer`

```python
class Transformer:
    def __init__(self, integer_datetime_fmt=NO_INTEGER_DATETIME_PARSING, pre_hook=None): ...
```

`singer.transform.Transformer` is the stateful transformer used by the functional API. Construction initializes `removed` and `filtered` as `set()` instances and `errors` as a list. It is also a context manager: `__enter__()` returns `self`; `__exit__(*args)` logs accumulated removed/filtered paths and does not suppress exceptions.

**Parameters:**
- `integer_datetime_fmt`: one of the three constants above. Any other value causes datetime transformation to raise `Exception("Invalid integer datetime parsing option")`.
- `pre_hook`: optional callable invoked as `pre_hook(data, typ, schema)` before each type-specific coercion attempt. Its return value is the value that is coerced for that attempt.

##### `singer.transform.Transformer.transform`

```python
def transform(self, data, schema, metadata=None): ...
```

Applies metadata filtering first, then calls `singer.transform.Transformer.transform_recur(data, schema, [])`. If recursive transformation returns failure, it raises `singer.transform.SchemaMismatch(self.errors)`; otherwise it returns the transformed value.

Metadata must be the compiled tuple-keyed form produced by `singer.metadata.to_map`, not raw Singer metadata list form. Filtering only runs for dict/list values when `metadata` is truthy. Dict input is mutated in place when fields are popped; list contents are recursively filtered. Missing metadata keeps a field. A field is removed only when `selected is False` or `inclusion == "unsupported"`; `inclusion == "automatic"` always keeps it. Object child breadcrumbs append `('properties', field_name)` and list child breadcrumbs append `('items',)`. Filtered path strings are recorded in `filtered` after converting breadcrumbs to dotted object notation by omitting `properties` segments and rendering `.items` as `[]`.

##### `singer.transform.Transformer.transform_recur`

```python
def transform_recur(self, data, schema, path): ...
```

Returns `(True, transformed_value)` on success and `(False, None)` when no candidate type/schema succeeds. If `schema` has no `type`, it succeeds with the original `data`. If `schema['type']` is a list, types are tried in order except that `"null"` is moved to the end; this means `""` remains `""` for `{'type': ['null', 'string']}` because string succeeds first, while `""` becomes `None` for `{'type': ['null']}`.

For `anyOf`, subschemas are tried in order and the first successful transformed value is returned. Errors produced by a failed branch are discarded before the next branch is attempted; if every branch fails, only a final aggregate error for the current `path` is kept.

Object branches require dict input. Unknown object properties are omitted from the result and their dotted paths are added to `removed`; they are not schema mismatches. Known properties are transformed recursively. `patternProperties` uses `re.match` semantics; when a key has an explicit schema in `properties`, that explicit schema wins, otherwise all matching pattern schemas are used as an `anyOf` fallback. Array branches require list input and recursively transform each element with `path + [index]`. Object and array failures record paths at each failing parent as well as the leaf, so nested failures include paths such as `[]`, `['key1']`, and `['key1', 'key2']`, and array indexes such as `['integers', 2]`.

Primitive coercion rules are:
- `string`: succeeds for non-`None` values by returning `str(data)`.
- `integer`: if input is a string, commas are removed before `int(...)`.
- `number`: if input is a string, commas are removed before `float(...)`.
- `boolean`: the string `"false"` in any case becomes `False`; all other values use Python `bool(data)`, so strings such as `"0"` and `"no"` become `True`.
- `null`: accepts `None` and `""`, returning `None`.
- `{'type': 'string', 'format': 'singer.decimal'}`: accepts strings, floats, ints, and `decimal.Decimal` values and returns the canonical `Decimal` string form; decimal NaN and signaling NaN return `'NaN'`.
- `{'type': 'string', 'format': 'date-time'}`: delegates to `singer.transform.Transformer._transform_datetime` and fails if it returns `None`.

##### `singer.transform.Transformer._transform_datetime`

```python
def _transform_datetime(self, value): ...
```

Normalizes one datetime value to the UTC Singer timestamp format used by `singer.utils.strftime`, for example `"1970-01-01T00:00:00.000000Z"`. `None` and `""` return `None`. With `NO_INTEGER_DATETIME_PARSING`, values are parsed as datetime strings via the repository UTC parser/formatter; integer input such as `0` fails and returns `None`. With Unix seconds or milliseconds modes, integer conversion is attempted first through the corresponding helper below, then string parsing is used as a fallback. Invalid mode values raise exactly `Exception("Invalid integer datetime parsing option")`.

### Component: Error reporting

#### Class: `singer.transform.SchemaMismatch`

**Import Path:** `from singer.transform import SchemaMismatch`

```python
class SchemaMismatch(Exception):
    def __init__(self, errors): ...
```

Raised when transformation cannot coerce one or more values. The constructor behaves like a normal `Exception` constructor and does not add public attributes.

If `errors` is empty, `str(exc)` is exactly:
```text
An error occured during transform that was not a schema mismatch
```
The misspelling `occured` is part of the contract.

For non-empty errors, each mismatch is rendered as `<dot.path>: data does not match <schema>` at normal logging levels, where the root path renders as an empty string before the colon. The complete message has both a multiline section and a bracketed summary:
```text
Errors during transform
	<error 1>
	<error 2>


Errors during transform: [<error 1>, <error 2>]
```

### Component: Functional helpers and datetime conversion

#### Function: `singer.transform.transform`

**Import Path:** `from singer.transform import transform`; package-root convenience import `from singer import transform`

```python
def transform(data, schema, integer_datetime_fmt=NO_INTEGER_DATETIME_PARSING, pre_hook=None, metadata=None): ...
```

Constructs `Transformer(integer_datetime_fmt, pre_hook)` and returns `transformer.transform(data, schema, metadata=metadata)`. It raises `singer.transform.SchemaMismatch` on transformation failure. Multi-type schemas may return an unchanged scalar when an earlier object/array branch fails but a later scalar branch succeeds.

#### Function: `singer.transform.unix_seconds_to_datetime`

**Import Path:** `from singer.transform import unix_seconds_to_datetime`

```python
def unix_seconds_to_datetime(value): ...
```

Converts `int(value)` as Unix seconds to a UTC Singer datetime string. For example, `unix_seconds_to_datetime(0)` returns `"1970-01-01T00:00:00.000000Z"`, and `unix_seconds_to_datetime(1502722441)` returns `"2017-08-14T14:54:01.000000Z"`.

#### Function: `singer.transform.unix_milliseconds_to_datetime`

**Import Path:** `from singer.transform import unix_milliseconds_to_datetime`

```python
def unix_milliseconds_to_datetime(value): ...
```

Converts `float(value) / 1000.0` as Unix milliseconds to a UTC Singer datetime string. For example, `unix_milliseconds_to_datetime(0)` returns `"1970-01-01T00:00:00.000000Z"`, and `unix_milliseconds_to_datetime(1502722441000)` returns `"2017-08-14T14:54:01.000000Z"`.

The package root also re-exports `_transform_datetime(value, integer_datetime_fmt=NO_INTEGER_DATETIME_PARSING)`, which delegates to `singer.transform.Transformer._transform_datetime`.

### Component: Schema reference resolution

#### Function: `singer.transform.resolve_schema_references`

**Import Path:** `from singer.transform import resolve_schema_references`

```python
def resolve_schema_references(schema, refs=None): ...
```

Resolves JSON Schema `$ref` entries in place and returns the same schema dict. `refs` defaults to an empty mapping and is used as the external reference store. Internal references such as `#/definitions/...`, external references such as `references.json#/definitions/...`, and indirect references are supported.

Resolution walks `properties`, `patternProperties`, `items`, and `anyOf` recursively. When a node contains `$ref` plus additional keys, the `$ref` key is removed, the resolved schema is merged into that node, and unrelated existing keys remain present; if the resolved schema has the same key as an existing key, the resolved value is the resulting value.

## Schema inference from records

This ability infers raw Singer-compatible JSON Schema dictionaries from observed Python values. It accepts sample records or other values, records the shapes and primitive categories encountered, and returns plain schema `dict` objects suitable for APIs that consume schema dictionaries, such as `singer.transform.transform(...)`, `singer.schema.Schema.from_dict(...)`, and catalog schema fields.

### Component: Public schema-generation APIs

#### Function: `singer.schema_generation.generate_schema`

**Import Path**: `from singer.schema_generation import generate_schema`

**Signature:**
```python
def generate_schema(records): ...
```

**Parameters:**
- `records`: any iterable of Python values. Items are usually record dictionaries, but the function does not validate that top-level items are mappings; scalars, lists, dictionaries, and mixed values all contribute to the root schema.

**Returns:**
- A plain `dict` containing the inferred JSON Schema-like structure.

**Raises:**
- No custom exceptions are defined. Passing a non-iterable may raise Python's normal iteration errors.

**Behavior contract:**
- `generate_schema([])` returns `{'type': ['null', 'string']}`.
- Non-empty dictionaries with observed leaf fields infer object branches using `{'type': ['null', 'object'], 'properties': ...}`. Empty dictionaries do not add an object branch by themselves, so a stream of only empty dictionaries falls back to `{'type': ['null', 'string']}`.
- Lists infer array branches with `items` inferred from all observed elements. An empty list contributes a null item observation, so `generate_schema([[]])` returns `{'type': ['null', 'array'], 'items': {'type': ['null']}}`.
- Object property names are not explicitly sorted; property order follows the insertion/encounter order of the underlying dictionaries.
- Primitive classification is based on runtime type:
  - `str`: first attempt `int(value)`; if that succeeds, infer `integer`. Otherwise attempt `float(value)`; if that succeeds, infer decimal-like `number`. Otherwise infer `string`.
  - `bool`: infer `boolean` rather than `integer`.
  - `int`: infer `integer`.
  - `float`: infer decimal-like `number`.
  - `None`: infer `null`.
  - Any value not matched by `dict`, `list`, `str`, `bool`, `int`, `float`, or `None` is observed as `string`.
- Decimal-like `number` observations are rendered as Singer decimals, not JSON Schema numeric fields: `{'type': ['null', 'string'], 'format': 'singer.decimal'}`.
- Datetime-looking strings are not special-cased; for example, `'2000-01-01T00:11:22Z'` remains a plain string observation.

#### Function: `singer.schema_generation.to_json_schema`

**Import Path**: `from singer.schema_generation import to_json_schema`

**Signature:**
```python
def to_json_schema(obs): ...
```

**Parameters:**
- `obs`: a nested observation dictionary. Recognized top-level keys are `array`, `object`, `number`, `integer`, `boolean`, `string`, and `null`.
  - `obs['object']` is a mapping from property name to child observation dictionaries.
  - `obs['array']` is the child observation dictionary for array items.
  - Primitive keys use marker values; only key presence matters for normal rendering.

**Returns:**
- A schema `dict` rendered from the observation tree.

**Behavior contract:**
- `to_json_schema({})` returns `{'type': ['null', 'string']}`.
- `to_json_schema({'null': True})` returns `{'type': ['null']}`.
- Branches are emitted in the fixed order `array`, `object`, `number`, `integer`, `boolean`, `string`, `null`. This order controls `anyOf` ordering.
- Each recognized branch starts from `{'type': ['null']}`. Concrete branches append their type; the `null` branch remains `{'type': ['null']}`.
- Object branches add a recursive `properties` mapping. Array branches add a recursive `items` schema.
- If exactly one recognized branch is present, that branch schema is returned directly. If multiple recognized branches are present, the return value is `{'anyOf': [branch_schema, ...]}` in the fixed branch order.
- Extra unrecognized keys in `obs` are ignored by ordinary rendering. Malformed values under recognized `object` or `array` keys may raise normal Python errors during recursive processing; there is no separate validation layer.

### Component: Inferred schema examples

A field observed as `1`, then `'two'`, then `True` is rendered with `anyOf` in branch order:
```python
{'anyOf': [
    {'type': ['null', 'integer']},
    {'type': ['null', 'boolean']},
    {'type': ['null', 'string']}
]}
```

A field observed as `7` and `7.7` renders decimal-like floats before integers:
```python
{'anyOf': [
    {'type': ['null', 'string'], 'format': 'singer.decimal'},
    {'type': ['null', 'integer']}
]}
```

If an explicit `None` is observed alongside another concrete value, `singer.schema_generation.to_json_schema` may include a separate `{'type': ['null']}` branch in addition to the nullable concrete branch, because `null` is one of the recognized branch keys.

## State and bookmark management

This ability manages the mutable Singer `state` dictionary used for incremental syncs. Bookmark helpers store per-stream values under `state['bookmarks']`, offset helpers manage a per-stream `offset` payload, and the `currently_syncing` marker identifies the `tap_stream_id` that catalog resume ordering should prioritize.

### Component: Bookmark and offset accessors

The verified module import form for the accessor APIs is **Import Path**: `from singer import bookmarks`, then access `bookmarks.get_bookmark`, `bookmarks.get_offset`, and `bookmarks.get_currently_syncing`. These three accessors are also re-exported from the package root as `from singer import get_bookmark, get_offset, get_currently_syncing`.

#### Function: `singer.bookmarks.get_bookmark`

**Signature:**
```python
def get_bookmark(state: dict, tap_stream_id, key, default=None): ...
```

**Parameters:**
- `state`: Singer state dictionary.
- `tap_stream_id`: stream identifier under `state['bookmarks']`.
- `key`: bookmark key within the stream entry.
- `default`: fallback value, defaulting to `None`.

**Returns:** The value at `state['bookmarks'][tap_stream_id][key]` when present; otherwise `default`. Missing top-level `bookmarks`, missing stream entries, and missing bookmark keys are all treated as absent and do not raise.

#### Function: `singer.bookmarks.get_offset`

**Signature:**
```python
def get_offset(state: dict, tap_stream_id, default=None): ...
```

**Parameters:**
- `state`: Singer state dictionary.
- `tap_stream_id`: stream identifier under `state['bookmarks']`.
- `default`: fallback value, defaulting to `None`.

**Returns:** The entire value stored at `state['bookmarks'][tap_stream_id]['offset']` when present; otherwise `default`. The accessor does not normalize or inspect the offset payload, so it may return a mapping, scalar, or any other stored value.

#### Function: `singer.bookmarks.get_currently_syncing`

**Signature:**
```python
def get_currently_syncing(state: dict, default=None): ...
```

**Parameters:**
- `state`: Singer state dictionary.
- `default`: fallback value, defaulting to `None`.

**Returns:** `state['currently_syncing']` when the key exists; otherwise `default`. Catalog stream-selection/resume logic reads this marker as a `tap_stream_id` and starts selected-stream iteration from the matching stream when possible.

### Component: Bookmark state mutation helpers

**Import Path:** `from singer.bookmarks import write_bookmark, clear_bookmark, reset_stream, set_offset, clear_offset, set_currently_syncing`

The same names are public package-root re-exports: `from singer import write_bookmark, clear_bookmark, reset_stream, set_offset, clear_offset, set_currently_syncing`. All of these helpers mutate the passed `state` dictionary in place and return that same dictionary object.

#### Function: `write_bookmark`

**Signature:**
```python
def write_bookmark(state: dict, tap_stream_id, key, val) -> dict: ...
```

Ensures `state['bookmarks'][tap_stream_id]` exists as a mapping, then sets `state['bookmarks'][tap_stream_id][key] = val`. Existing unrelated streams and keys are preserved. Returns `state`.

#### Function: `clear_bookmark`

**Signature:**
```python
def clear_bookmark(state: dict, tap_stream_id, key) -> dict: ...
```

Ensures `state['bookmarks'][tap_stream_id]` exists as a mapping, then removes `key` from that stream entry if present. Absence of the key is not an error. Returns `state`.

#### Function: `reset_stream`

**Signature:**
```python
def reset_stream(state: dict, tap_stream_id) -> dict: ...
```

Ensures the top-level bookmark structure exists, then replaces the entire per-stream bookmark map with an empty dict. Postcondition: `state['bookmarks'][tap_stream_id] == {}`. This clears any bookmark keys and any existing `offset` payload for that stream. Returns `state`.

#### Function: `set_offset`

**Signature:**
```python
def set_offset(state: dict, tap_stream_id, offset_key, offset_value) -> dict: ...
```

Ensures `state['bookmarks'][tap_stream_id]['offset']` exists as a mapping, then sets `state['bookmarks'][tap_stream_id]['offset'][offset_key] = offset_value`. Postcondition: the stream's `offset` value is a dict containing at least `{offset_key: offset_value}`. Returns `state`.

#### Function: `clear_offset`

**Signature:**
```python
def clear_offset(state: dict, tap_stream_id) -> dict: ...
```

Ensures the stream bookmark entry exists, then leaves the offset key present with an empty mapping. Postcondition: `state['bookmarks'][tap_stream_id]['offset'] == {}`. Returns `state`.

#### Function: `set_currently_syncing`

**Signature:**
```python
def set_currently_syncing(state: dict, tap_stream_id) -> dict: ...
```

Unconditionally assigns `state['currently_syncing'] = tap_stream_id` and returns `state`. Passing `None` stores `None`; it does not delete the key.

### Component: Monotonic timestamp-style state updates

**Import Path:** `from singer.utils import update_state` or `from singer import update_state`

#### Function: `update_state`

**Signature:**
```python
def update_state(state: dict, entity, dtime) -> None: ...
```

`update_state` mutates a top-level state value only when the incoming value is not older than the stored value. It has no meaningful return value; in normal Python use it returns `None`.

**Behavior:**
- If `dtime is None`, `state` is unchanged and the function returns `None`.
- If `dtime` is a `datetime.datetime`, it is first formatted with `singer.utils.strftime(dtime)` and the resulting string is used for comparison and storage.
- Non-`datetime` values are compared and stored as provided; callers must supply values that are mutually comparable with any existing `state[entity]` value.
- If `entity` is absent and `dtime` is not `None`, the key is initialized to the incoming comparable value.
- If `entity` is present, the stored value is overwritten only when `dtime >= state[entity]` after any datetime formatting. Older values are ignored.

Because datetime inputs delegate to `singer.utils.strftime`, they must satisfy the shared UTC invariant for that formatter: the datetime must have UTC offset zero, or the formatter raises `Exception("datetime must be pegged at UTC tzoneinfo")` before any successful state update.

## State diff inspection

This ability provides a deterministic inspection layer for Singer state snapshots: `singer.statediff.paths` flattens nested state into leaf path/value pairs, and `singer.statediff.diff` compares two snapshots to report added, changed, and removed leaf values.

### Component: `singer.statediff` module surface

**Import Path:** `from singer import statediff` then access `statediff.paths(...)` and `statediff.diff(...)`.

Also supported as a direct module import: `import singer.statediff as statediff`.

The module publicly exposes the operation record types used by diff results:

**Import Path:** `from singer.statediff import Add, Remove, Change`

These are `collections.namedtuple` types with exact names and fields:
- `Add(path, newval)` with fields `('path', 'newval')`
- `Change(path, oldval, newval)` with fields `('path', 'oldval', 'newval')`
- `Remove(path, oldval)` with fields `('path', 'oldval')`

`diff(...)` must return instances of these module-level public types, not plain dictionaries or unrelated record classes, so callers can compare and inspect results using normal namedtuple behavior.

### Component: Flattening nested state into leaf paths

#### Function: `singer.statediff.paths`

**Import Path:** `from singer import statediff` then `statediff.paths(...)`; also `import singer.statediff as statediff` then `statediff.paths(...)`.

**Signature:**
```python
def paths(data: object, base: tuple | None = None) -> list[tuple[tuple, object]]: ...
```

**Parameters:**
- `data`: nested state-like data to inspect. Dictionaries and lists are traversed recursively; only non-`dict`, non-`list` values are emitted as leaves.
- `base`: optional tuple path prefix. `None` is treated the same as `()`. Path extension is tuple-based, so callers that provide `base` should provide a tuple path.

**Returns:**
- A list of `(path, value)` pairs.
- Each `path` is a tuple. Dictionary keys are appended as their original key values; list positions are appended as integer indexes.

**Notes (Logic & Behavior):**
- Dictionary entries are traversed in Python `sorted(data.items())` order. This makes ordinary string-keyed state output deterministic and also means Python’s normal sortability rules apply.
- Lists are traversed in `enumerate(...)` order.
- Empty dictionaries and empty lists contribute no entries, whether they appear at the root or nested below another path.
- A root non-container value with the default `base` produces no output because the root path is empty. With a non-empty `base`, the same value is emitted at that base path.
- `None` is treated like any other non-container leaf when it appears below a non-empty path: `paths({'a': None})` returns `[(('a',), None)]`. At the root, `paths(None)` returns `[]`.

### Component: Comparing two state snapshots

#### Function: `singer.statediff.diff`

**Import Path:** `from singer import statediff` then `statediff.diff(...)`; also `import singer.statediff as statediff` then `statediff.diff(...)`.

**Signature:**
```python
def diff(oldstate: object, newstate: object) -> list[Add | Change | Remove]: ...
```

**Parameters:**
- `oldstate`: previous state snapshot.
- `newstate`: new state snapshot.

**Returns:**
A list of module-level `Add`, `Change`, and `Remove` namedtuple instances, one per leaf path whose value was added, changed, or removed:
- `Add(path, newval)`: `path` exists only in `newstate`.
- `Change(path, oldval, newval)`: `path` exists in both states but the leaf values are not equal by `!=`.
- `Remove(path, oldval)`: `path` exists only in `oldstate`.

**Notes (Logic & Behavior):**
- Both inputs are compared at leaf-path granularity using the same flattening semantics as `singer.statediff.paths`.
- Equal leaf values produce no operation.
- Result order is deterministic for sortable paths: operations are emitted in Python’s normal `sorted(...)` order over the union of path tuples, with no custom comparator.
- A top-level `None` input behaves like an empty state because `paths(None)` has no root leaf. Examples:
  - `singer.statediff.diff(None, {'a': 1}) == [Add(('a',), 1)]`
  - `singer.statediff.diff({'a': 1}, None) == [Remove(('a',), 1)]`
  - `singer.statediff.diff(None, None) == []`
- `None` below a path is a normal leaf value, not absence: changing `{'a': 1, 'b': None}` to `{'a': None, 'b': 2}` yields `[Change(('a',), 1, None), Change(('b',), None, 2)]`.

**Raises:**
- No custom exception types are defined for this module. Python comparison/sorting errors, such as unsortable mixed path elements in positions that must be ordered, may propagate normally.

**Practical contract:** use `singer.statediff.paths` for a stable leaf-level view of nested state, and `singer.statediff.diff` when callers need named add/change/remove records describing how one Singer state snapshot differs from another.

## Metrics emission and parsing

This ability emits structured counter and timer metrics through Singer logging, provides convenience wrappers for record counts, HTTP request durations, and job durations, and parses metric log lines back into tuple-like metric points.

### Component: Public metric shapes, tags, and log payloads

The public module can be accessed as `import singer.metrics as metrics` or `from singer import metrics`. Package-root re-exports also make `Counter`, `Timer`, `record_counter`, `http_request_timer`, and `job_timer` available from `singer`.

`metrics.Point` is a `namedtuple('Point', ['metric_type', 'metric', 'value', 'tags'])`. Emission uses points with these fields and writes an INFO log message whose message text is `METRIC: <json>`. With the repository logging format `%(levelname)s %(message)s`, emitted metric lines therefore begin with `INFO METRIC: `. The JSON payload has keys:
- `type`: point metric type, such as `'counter'` or `'timer'`
- `metric`: metric name
- `value`: numeric metric value
- `tags`: tag dictionary, or whatever tag value is carried by the point

Common public tag/status constants used by timer callers include `metrics.Tag.endpoint == 'endpoint'`, `metrics.Tag.job_type == 'job_type'`, `metrics.Tag.http_status_code == 'http_status_code'`, `metrics.Tag.status == 'status'`, and status values `'succeeded'` and `'failed'`.

### Component: Counter metrics

#### Class: `singer.metrics.Counter`

**Import Path**: primary `from singer.metrics import Counter`; also supported: `from singer import Counter` and module access via `import singer.metrics as metrics; metrics.Counter`.

**Signature:**
```python
class Counter:
    def __init__(self, metric: str, tags: dict | None = None, log_interval: int = DEFAULT_LOG_INTERVAL): ...
    def __enter__(self) -> "Counter": ...
    def increment(self, amount=1) -> None: ...
    def __exit__(self, exc_type, exc_value, traceback) -> None: ...
```

A `Counter` accumulates deltas for a metric of type `'counter'`. It starts with value `0`. If `tags` is truthy, the same mutable dict object is stored and later emitted; falsey `tags` becomes a new empty dict. `DEFAULT_LOG_INTERVAL` is `60` seconds.

`singer.metrics.Counter.increment(amount=1)` adds `amount` to the current accumulation window. When more than `log_interval` seconds have elapsed since the last emission, it emits a `Point('counter', metric, accumulated_value, tags)` and starts a new accumulation window at `0`. `__enter__` returns `self`. `__exit__` always emits one final counter point for the current accumulated value, including `0` if nothing was incremented since the last emission, and returns `None` so exceptions are not suppressed.

#### Function: `singer.metrics.record_counter`

**Import Path**: primary module access `import singer.metrics as metrics; metrics.record_counter(...)`; also supported: `from singer.metrics import record_counter` and `from singer import record_counter`.

**Signature:**
```python
def record_counter(endpoint=None, log_interval=DEFAULT_LOG_INTERVAL) -> Counter: ...
```

Returns a `Counter` for metric name `'record_count'`. When `endpoint` is truthy, the counter tags are `{'endpoint': endpoint}`; falsey `endpoint` values produce no endpoint tag. `log_interval` is passed to `Counter` unchanged.

### Component: Timer metrics

Timer-producing helpers return a context-manager object with a mutable `.tags` dict. `__enter__` starts timing and returns the timer itself. `__exit__` emits exactly one `Point('timer', metric_name, elapsed_seconds, tags)` and returns `None`, so exceptions propagate. On exit, if `tags` does not already contain `metrics.Tag.status`, it adds `'status': 'succeeded'` for normal exit or `'status': 'failed'` for exceptional exit; a preexisting status tag is preserved unchanged. Callers may mutate `.tags` inside the context, for example by setting `timer.tags[metrics.Tag.http_status_code] = 200`, and those mutations appear in the emitted point.

#### Function: `singer.metrics.http_request_timer`

**Import Path**: primary module access `import singer.metrics as metrics; metrics.http_request_timer(...)`; also supported: `from singer.metrics import http_request_timer` and `from singer import http_request_timer`.

**Signature:**
```python
def http_request_timer(endpoint) -> Timer: ...
```

Returns a timer for metric name `'http_request_duration'`. When `endpoint` is truthy, the initial tags contain `{'endpoint': endpoint}`; falsey endpoint values produce no endpoint tag.

#### Function: `singer.metrics.job_timer`

**Import Path**: `from singer.metrics import job_timer`; also supported: `from singer import job_timer` and module access through `metrics.job_timer(...)`.

**Signature:**
```python
def job_timer(job_type=None) -> Timer: ...
```

Returns a timer for metric name `'job_duration'`. When `job_type` is truthy, the initial tags contain `{'job_type': job_type}`; falsey values produce no job-type tag.

### Component: Parsing metric log lines

#### Function: `singer.metrics.parse`

**Import Path**: primary module access `import singer.metrics as metrics; metrics.parse(...)`; also supported: `from singer.metrics import parse` and `from singer import metrics; metrics.parse(...)`.

**Signature:**
```python
def parse(line: str): ...
```

Parses one log line. If `line` matches `^INFO METRIC: (.*)$` and the captured suffix is valid JSON, it returns `metrics.Point(metric_type=raw.get('type'), metric=raw.get('metric'), value=raw.get('value'), tags=raw.get('tags'))`. Missing JSON keys are not validation errors; the corresponding `Point` fields are `None`, including `tags` when absent.

Returns `None` when the line does not match the metric prefix. Returns `None` for invalid or otherwise unparseable JSON payloads after logging a warning through `get_logger().warning('Error parsing metric: %s', exc)`. The parser is intentionally aligned with the repository logger format and does not parse metric payloads from other log levels or prefixes.

## Tap runtime utilities

Tap runtime utilities provide the shared runtime surface used by Singer taps for standard command-line inputs, JSON loading, UTC timestamp handling, chunking/rate limiting, metadata-driven field sync decisions, and top-level fatal exception logging.

### Component: Public imports for runtime helpers

The runtime helpers are implemented on `singer.utils` and several are re-exported by the package root. Supported public import forms include:
- `from singer import utils`, then access `utils.parse_args`, `utils.load_json`, `utils.strftime`, `utils.strptime_to_utc`, `utils.chunk`, `utils.ratelimit`, `utils.should_sync_field`, or `utils.handle_top_exception`.
- `import singer.utils as u`, then access the same names as module attributes.
- Root re-exports: `from singer import parse_args, load_json, strftime, chunk, ratelimit, should_sync_field`.

### Component: Standard tap CLI and JSON loading

#### Function: `parse_args`

**Import Path:** `from singer import parse_args` or `from singer import utils` and access `utils.parse_args`

**Signature:**
```python
def parse_args(required_config_keys): ...
```

**Behavior:**
- Parses the current process command line with `argparse.ArgumentParser().parse_args()`; it does not accept an argv parameter.
- Defines these arguments:
  - `-c, --config`: required config file path.
  - `-s, --state`: optional state file path.
  - `-p, --properties`: optional deprecated properties file path.
  - `--catalog`: optional catalog file path.
  - `-d, --discover`: boolean flag, default `False`.
  - `--dev`: boolean flag, default `False`.
- `--properties` and `--catalog` are not mutually exclusive; if both are supplied, both are loaded.
- Returns the `argparse.Namespace` after replacing file-path attributes with loaded objects.

**Returned namespace shape:**
- Always has `config`, `state`, `properties`, `catalog`, `discover`, and `dev` attributes.
- `config` is the JSON object loaded from the required config path.
- `state` is the JSON object loaded from `--state`, or `{}` when `--state` is omitted.
- `properties` is the JSON object loaded from `--properties`, or `None` when omitted.
- `catalog` is a `singer.catalog.Catalog` instance loaded from `--catalog`, or `None` when omitted; it is not a raw dict.
- When a file argument is supplied, the original path is also retained as `config_path`, `state_path`, `properties_path`, or `catalog_path` respectively. These `*_path` attributes are only added for supplied options.

**Validation and errors:**
- After loading config, required config keys are validated by key presence only: a present key with a falsy value such as `None`, `False`, `0`, or `""` is accepted.
- If any required keys are absent, raises `Exception` with exact message `Config is missing required keys: [...]`, where the bracketed value is the Python list of missing key names.
- Normal `argparse` errors, file I/O errors, JSON decoding errors, and catalog-loading errors propagate normally.

#### Function: `load_json`

**Import Path:** `from singer import load_json` or `from singer import utils` and access `utils.load_json`

**Signature:**
```python
def load_json(path): ...
```

Opens `path` with UTF-8 text encoding and returns `json.load(...)`. It does not wrap or replace file and JSON parsing exceptions.

### Component: UTC-safe datetime parsing and formatting

#### Function: `singer.utils.strptime_to_utc`

**Import Path:** `from singer import utils`; access `utils.strptime_to_utc`. Also available as `from singer.utils import strptime_to_utc`.

**Signature:**
```python
def strptime_to_utc(dtimestr): ...
```

Parses `dtimestr` with `dateutil.parser.parse` and returns a timezone-aware `datetime.datetime` normalized to UTC.

**Behavior:**
- If parsing returns a naive datetime, the function attaches `pytz.UTC` without shifting the clock time.
- If parsing returns an aware datetime, the function converts it with `.astimezone(tz=pytz.UTC)`.
- Parse failures from `dateutil.parser.parse` propagate; invalid input is not converted to `None`.

#### Function: `singer.utils.strftime`

**Import Path:** `from singer import utils`; access `utils.strftime`. Also available as `from singer import strftime` and `from singer.utils import strftime`.

**Signature:**
```python
def strftime(dtime, format_str=DATETIME_FMT): ...
```

Formats a zero-UTC-offset `datetime.datetime` into Singer timestamp text. The default `DATETIME_FMT` is `"%04Y-%m-%dT%H:%M:%S.%fZ"`; the fallback safe format is `"%Y-%m-%dT%H:%M:%S.%fZ"`.

**Parameters:**
- `dtime`: a datetime whose `utcoffset()` equals `datetime.timedelta(0)`. Any zero-offset timezone is accepted; identity with `pytz.UTC` is not required.
- `format_str`: optional `strftime` format string, defaulting to `DATETIME_FMT`.

**Returns:**
- A timestamp string with six fractional-second digits for the default format, such as `"1970-01-02T00:00:00.000000Z"`.

**Raises:**
- `Exception("datetime must be pegged at UTC tzoneinfo")` if `dtime.utcoffset() != datetime.timedelta(0)`.

**Notes (Logic & Behavior):**
- The function formats the datetime as provided; it does not convert non-UTC datetimes.
- If the initial formatting result starts with `"4Y"`, or if the initial `strftime` call raises `ValueError`, it retries with `DATETIME_FMT_SAFE`.
- Year `90` must format as `"0090-01-01T00:00:00.000000Z"`.
- A value formatted by `singer.utils.strftime`, parsed with `singer.utils.strptime_to_utc`, and formatted again should remain stable.

### Component: Chunking, rate limiting, and field sync decisions

#### Function: `chunk`

**Import Path:** `from singer import chunk` or `from singer import utils` and access `utils.chunk`

**Signature:**
```python
def chunk(array, num): ...
```

Yields consecutive slices of `array` of size `num` using the input object's slicing behavior. The final yielded slice may be shorter. The input must support `len(array)` and slice access.

#### Function: `ratelimit`

**Import Path:** `from singer import ratelimit` or `from singer import utils` and access `utils.ratelimit`

**Signature:**
```python
def ratelimit(limit, every): ...
```

Returns a decorator that limits calls to the decorated function to roughly `limit` invocations per `every` seconds. Calls beyond the limit sleep before invoking the wrapped function. The wrapper preserves the wrapped function metadata and returns the wrapped function's return value.

#### Function: `should_sync_field`

**Import Path:** `from singer import should_sync_field` or `from singer import utils` and access `utils.should_sync_field`

**Signature:**
```python
def should_sync_field(inclusion, selected, default=False): ...
```

Returns the boolean field-selection decision used by metadata-aware sync and transformation behavior.

**Rules:**
- `inclusion == "automatic"`: always returns `True`.
- `inclusion == "unsupported"`: always returns `False`.
- For `"available"` and any other inclusion value, returns `selected` when `selected is not None`; otherwise returns `default`.
- The function does not validate mode names or coerce the result beyond returning the selected/default value according to these rules.

### Component: Top-level exception logging

#### Function: `singer.utils.handle_top_exception`

**Import Path:** `from singer import utils`; access `utils.handle_top_exception`. Also available as `from singer.utils import handle_top_exception`.

**Signature:**
```python
def handle_top_exception(logger): ...
```

Returns a decorator for a tap or target entrypoint. The wrapper preserves the wrapped function's metadata with `functools.wraps`.

**Parameters:**
- `logger`: object providing `critical(message)`.

**Behavior:**
- On success, returns the wrapped function's return value unchanged.
- Catches subclasses of `Exception` only, not broader `BaseException` throwables.
- On caught exception, converts the exception to text with `str(exc)`, splits it with `.splitlines()`, and calls `logger.critical(line)` once for each line.
- Re-raises the original exception after logging; the decorator does not swallow or replace it.

## Logging and retry helpers

This ability provides Singer’s shared logging surface and small retry helpers for request-oriented code: a root logger configured for tap/target output, thin logging convenience functions, HTTP give-up predicates, and a standard exponential-backoff decorator.

### Component: Preconfigured Singer logging

**Import Paths:**
- Primary module form: `from singer.logger import get_logger, log_debug, log_info, log_warning, log_error, log_critical, log_fatal, log_exception`
- Top-level re-export form: `from singer import get_logger, log_debug, log_info, log_warning, log_error, log_critical, log_fatal, log_exception`

#### Function: `get_logger`

**Signature:**
```python
def get_logger() -> logging.Logger: ...
```

**Returns:** the process root `logging.Logger` object, equivalent to `logging.getLogger()` after Singer logging has been configured.

**Notes (Logic & Behavior):**
- Each call reapplies Singer’s bundled logging configuration and returns the root logger.
- Existing non-Singer loggers must not be disabled by this configuration.
- The effective Singer configuration uses root level `INFO`, a `StreamHandler` writing to `sys.stderr`, and formatter text `%(levelname)s %(message)s`, producing lines such as `INFO message`.
- The `INFO` plus `LEVEL message` formatting is a shared invariant used by the metrics feature, whose parser recognizes metric log lines beginning with `INFO METRIC: `.

#### Logging wrapper functions

**Signature pattern:**
```python
def log_debug(msg, *args, **kwargs) -> None: ...
def log_info(msg, *args, **kwargs) -> None: ...
def log_warning(msg, *args, **kwargs) -> None: ...
def log_error(msg, *args, **kwargs) -> None: ...
def log_critical(msg, *args, **kwargs) -> None: ...
def log_fatal(msg, *args, **kwargs) -> None: ...
def log_exception(msg, *args, **kwargs) -> None: ...
```

Each wrapper obtains `get_logger()`, forwards `msg`, `*args`, and `**kwargs` to the corresponding root logger method, and adds no other behavior. The wrappers do not return a useful value; they complete with `None`.

| Wrapper | Logger method called |
| --- | --- |
| `log_debug` | `debug` |
| `log_info` | `info` |
| `log_warning` | `warning` |
| `log_error` | `error` |
| `log_critical` | `critical` |
| `log_fatal` | `fatal` |
| `log_exception` | `exception` |

### Component: HTTP retry predicates

#### Function: `giveup_on_http_4xx_except_429`

**Import Path:** `from singer.requests import giveup_on_http_4xx_except_429`

**Signature:**
```python
def giveup_on_http_4xx_except_429(error) -> bool: ...
```

**Description:** Predicate for retry libraries where `True` means stop retrying and `False` means the failure remains retryable.

**Parameters:**
- `error`: an exception-like object expected to expose `.response`; the function directly reads `error.response` and does not specially handle a missing attribute.

**Returns:**
- `False` when `error.response is None`.
- `False` when `error.response.status_code == 429`.
- `False` when `error.response.status_code >= 500`.
- `True` for any other response status code. In normal HTTP-error usage this means non-429 client errors give up immediately, while rate-limit and server errors remain retryable.

**Raises:** normal `AttributeError` can propagate if `error` has no `.response`, or if a non-`None` response has no `.status_code`.

#### Function: `exception_is_4xx`

**Import Path:** `from singer.utils import exception_is_4xx`

**Signature:**
```python
def exception_is_4xx(exception) -> bool: ...
```

**Description:** Defensive predicate for checking whether an exception carries an HTTP 4xx response.

**Returns:**
- `False` if `exception` has no `response` attribute.
- `False` if `exception.response is None`.
- `False` if the response has no `status_code` attribute.
- Otherwise `True` exactly when `400 <= exception.response.status_code < 500`.

### Component: Backoff decorator factory

#### Function: `backoff`

**Import Path:** `from singer.utils import backoff`

**Signature:**
```python
def backoff(exceptions, giveup): ...
```

**Parameters:**
- `exceptions`: tuple of exception classes to retry.
- `giveup`: callback passed as the `giveup` predicate to the external `backoff.on_exception` API; a truthy result means stop retrying, not retry again.

**Returns:** a decorator suitable for wrapping a function call with exponential retry behavior.

**Notes (Logic & Behavior):**
- Uses exponential backoff.
- Retries at most `5` tries total.
- Uses `factor=2`.
- Passes the supplied `giveup` callback unchanged as the give-up predicate.

### Component: Top-level exception logging decorator

#### Function: `handle_top_exception`

**Import Path:** `from singer.utils import handle_top_exception`

**Signature:**
```python
def handle_top_exception(logger): ...
```

**Description:** Decorator factory for tap or target entrypoints that should log fatal errors clearly while still failing normally.

**Parameters:**
- `logger`: object providing a `.critical(message)` method.

**Returns:** a decorator. The wrapped function preserves the original function’s metadata such as name and docstring, matching `functools.wraps` behavior.

**Notes (Logic & Behavior):**
- If the wrapped function succeeds, its return value is returned unchanged.
- If the wrapped function raises an `Exception`, `str(exc).splitlines()` is iterated and each line is logged separately with `logger.critical(line)`.
- The original exception is re-raised after logging; it is not swallowed or replaced.
- This is the same shared top-level exception behavior documented with the broader tap runtime utilities, included here because it depends on Singer’s logging conventions.

## Singer-specific exception types

This ability exposes Singer-specific exception classes used to classify tap/library failures while giving each error a standardized multiline text representation: the concrete class name on the first line, followed by the caller-provided message body.

### Component: Public exception imports

The canonical module for the exception hierarchy is `singer.exceptions`.

**Supported imports:**
```python
from singer.exceptions import (
    SingerError,
    SingerConfigurationError,
    SingerDiscoveryError,
    SingerSyncError,
    SingerRetryableRequestError,
)
```

All five classes are also re-exported from the package root and must be importable as:
```python
from singer import (
    SingerError,
    SingerConfigurationError,
    SingerDiscoveryError,
    SingerSyncError,
    SingerRetryableRequestError,
)
```

### Component: Base Singer exception formatting

#### Class: `singer.exceptions.SingerError`

**Import Path:** `from singer.exceptions import SingerError`
**Additional public import:** `from singer import SingerError`

**Signature:**
```python
class SingerError(Exception):
    def __init__(self, message): ...
```

**Behavior:**
- `SingerError` is the base class for the repository's Singer-specific exceptions and must inherit from Python's `Exception`.
- Construction creates a normal exception initialized with one formatted message string.
- The formatted message is exactly:
  ```text
  <ConcreteClassName>\n<message>
  ```
  where `<ConcreteClassName>` is `self.__class__.__name__` and `<message>` is the f-string/string interpolation rendering of the `message` argument.
- As a result, `str(exc)` and `exc.args[0]` use the same single formatted string.
- Embedded newlines in `message` are preserved unchanged after the class-name line.

**Examples / exact string contract:**
```python
str(SingerError("An error occured"))
# "SingerError\nAn error occured"

str(SingerError("Line 1\nLine 2\nLine 3"))
# "SingerError\nLine 1\nLine 2\nLine 3"
```

This multiline format is intended to work cleanly with top-level error handling that logs `str(exc).splitlines()` one line at a time.

### Component: Phase-specific Singer exception subclasses

The phase-specific classes are empty subclasses of `SingerError`: they add no constructor parameters, no extra fields, no additional methods, and no overridden `__str__` behavior. Their only behavioral difference is the concrete class name used in the inherited formatted message and in normal `isinstance` checks.

#### Class: `singer.exceptions.SingerConfigurationError`

**Import Path:** `from singer.exceptions import SingerConfigurationError`
**Additional public import:** `from singer import SingerConfigurationError`

**Signature:**
```python
class SingerConfigurationError(SingerError):
    def __init__(self, message): ...
```

Used to categorize failures before discovery or sync work begins. It inherits formatting unchanged:
```python
str(SingerConfigurationError(message)) == "SingerConfigurationError\n" + f"{message}"
```

#### Class: `singer.exceptions.SingerDiscoveryError`

**Import Path:** `from singer.exceptions import SingerDiscoveryError`
**Additional public import:** `from singer import SingerDiscoveryError`

**Signature:**
```python
class SingerDiscoveryError(SingerError):
    def __init__(self, message): ...
```

Used to categorize discovery-mode failures. It inherits formatting unchanged:
```python
str(SingerDiscoveryError(message)) == "SingerDiscoveryError\n" + f"{message}"
```

#### Class: `singer.exceptions.SingerSyncError`

**Import Path:** `from singer.exceptions import SingerSyncError`
**Additional public import:** `from singer import SingerSyncError`

**Signature:**
```python
class SingerSyncError(SingerError):
    def __init__(self, message): ...
```

Used to categorize sync-mode failures. It inherits formatting unchanged:
```python
str(SingerSyncError(message)) == "SingerSyncError\n" + f"{message}"
```

#### Class: `singer.exceptions.SingerRetryableRequestError`

**Import Path:** `from singer.exceptions import SingerRetryableRequestError`
**Additional public import:** `from singer import SingerRetryableRequestError`

**Signature:**
```python
class SingerRetryableRequestError(SingerError):
    def __init__(self, message): ...
```

Used to categorize retryable request failures raised by taps or library code. It inherits formatting unchanged:
```python
str(SingerRetryableRequestError(message)) == "SingerRetryableRequestError\n" + f"{message}"
```

### Component: Practical usage contract

Use `SingerError` when only Singer-style reporting is needed. Use one of the subclasses when callers need to distinguish configuration, discovery, sync, or retryable-request categories. Do not add phase-specific validation or mode logic to these classes; their public contract is inheritance plus the shared formatted exception text.

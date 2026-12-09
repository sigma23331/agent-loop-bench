Implement the Python repository from scratch in `/workspace/genson` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

GenSON is a Python JSON Schema generator centered on one main job: building a single schema that describes the structure of JSON data gathered from examples, existing schemas, or both. In practice, this repository is primarily a library, with a small command-line interface layered on top, for teams that want to infer a baseline schema instead of hand-authoring every property, item shape, and type combination from scratch.

The core interface is the `SchemaBuilder` API. A builder accepts JSON-compatible objects, schema dictionaries, other builders, and schema nodes, then merges them into the strictest schema it can infer while keeping all observed inputs valid. The generated output can be returned as a Python `dict` or serialized directly to JSON. GenSON focuses on a defined subset of JSON Schema keywords—especially `type`, `items`, `properties`, `patternProperties`, `required`, and `anyOf`—so it is best understood as a schema construction tool rather than a full schema validator.

Major workflows in the repository include:
- **Incremental schema generation** from sample JSON values, including scalars, arrays, and nested objects.
- **Schema merging** across multiple source schemas and observed documents to produce one unified result.
- **Seeded schema shaping** for ambiguous cases such as tuple-vs-list arrays and regex-driven `patternProperties`.
- **Extensibility through strategy classes**, allowing custom `SchemaBuilder` subclasses to change how types are matched, merged, and serialized.
- **CLI-based batch generation** via the `genson` executable, which reads JSON objects or schemas from files or stdin and emits the merged schema.

## Schema builder workflow

The schema builder workflow is the main GenSON entry point: create a `SchemaBuilder`, incrementally merge JSON-compatible objects and/or existing schema fragments, then emit the accumulated result as a Python dictionary or serialized JSON string.

### Component: Public builder entry point

#### Class: `genson.schema.builder.SchemaBuilder`

**Import Path**: primary public form: `from genson import SchemaBuilder`; secondary source-module form: `from genson.schema.builder import SchemaBuilder`.

**Signature:**
```python
class SchemaBuilder(object):
    DEFAULT_URI = 'http://json-schema.org/schema#'
    NULL_URI = 'NULL'
    NODE_CLASS = SchemaNode

    def __init__(self, schema_uri='DEFAULT') -> None: ...
    def add_schema(self, schema: dict | SchemaBuilder | SchemaNode) -> None: ...
    def add_object(self, obj) -> None: ...
    def to_schema(self) -> dict: ...
    def to_json(self, *args, **kwargs) -> str: ...
```

`SchemaBuilder.DEFAULT_URI` is exactly `'http://json-schema.org/schema#'`; `SchemaBuilder.NULL_URI` is exactly `'NULL'` and acts as the suppression sentinel for the top-level `"$schema"` keyword.

**Constructor behavior:**
- `schema_uri='DEFAULT'` means deferred URI selection: the builder adopts the first `"$schema"` value found in an added schema; if none is found, serialization uses `SchemaBuilder.DEFAULT_URI`.
- `schema_uri is None`, `schema_uri is False`, or `schema_uri == SchemaBuilder.NULL_URI` suppresses `"$schema"` in output.
- Any other value is treated as an explicit URI and wins over conflicting `"$schema"` values in later added schemas.
- During initialization, `NODE_CLASS` must be a subclass of `SchemaNode`. If not, construction raises exactly `TypeError("NODE_CLASS %r is not a subclass of SchemaNode" % self.NODE_CLASS)`.

### Component: Core workflow methods

#### `genson.schema.builder.SchemaBuilder.add_schema`

**Signature:**
```python
def add_schema(self, schema: dict | SchemaBuilder | SchemaNode) -> None: ...
```

Merges an existing schema-like input into the builder and mutates the builder in place. This method is not chainable; it returns `None`.

Accepted inputs are:
- a JSON Schema dictionary;
- another `SchemaBuilder`, serialized through its `to_schema()` before merging;
- a `SchemaNode`, serialized through its `to_schema()` before merging.

Top-level `"$schema"` handling belongs to the builder, not the root node: if an incoming schema dictionary contains `"$schema"`, the current builder adopts it only when no URI has already been selected, then removes that key before merging the remaining schema. When merging another builder whose URI is still deferred, the temporary default `"$schema"` value produced by that builder is not allowed to overwrite the receiving builder’s deferred URI state. GenSON does not perform full JSON Schema validation on seed schemas; malformed or unsupported fragments may be carried through or may fail later during strategy matching.

#### `genson.schema.builder.SchemaBuilder.add_object`

**Signature:**
```python
def add_object(self, obj) -> None: ...
```

Updates the builder so the generated schema accommodates `obj`. `obj` may be any JSON-compatible Python scalar or container shape handled by the configured strategies, such as `None`, booleans, strings, integers, floats, lists, and dictionaries. The method mutates in place and returns `None`.

#### `SchemaBuilder.to_schema`

**Signature:**
```python
def to_schema(self) -> dict: ...
```

Returns the generated JSON Schema as a Python `dict`. The returned dictionary is the effective top-level base schema, including `"$schema"` when enabled, merged with the root node’s generated schema.

Important empty-builder outputs:
- `SchemaBuilder().to_schema()` returns `{"$schema": SchemaBuilder.DEFAULT_URI}`.
- `SchemaBuilder(schema_uri=None).to_schema()` returns `{}`.
- `SchemaBuilder(schema_uri=False).to_schema()` returns `{}`.
- `SchemaBuilder(schema_uri=SchemaBuilder.NULL_URI).to_schema()` returns `{}`.
- `SchemaBuilder(schema_uri='TEST_URI').to_schema()` returns `{"$schema": "TEST_URI"}` before any content is added.

The returned dictionary is compared by exact key/value structure by callers; generated schemas should also be valid under JSON Schema Draft 7 and should continue to validate all objects previously supplied through `add_object`.

#### `genson.schema.builder.SchemaBuilder.to_json`

**Signature:**
```python
def to_json(self, *args, **kwargs) -> str: ...
```

Returns `json.dumps(self.to_schema(), *args, **kwargs)`. All positional and keyword arguments are passed to Python’s `json.dumps`, so formatting options such as `indent=2` follow the standard library behavior exactly. A brand-new default builder serializes to exactly `{"$schema": "http://json-schema.org/schema#"}`.

### Component: Builder state, truthiness, and equality

`SchemaBuilder` truthiness is derived from `__len__`, which delegates to the number of active top-level strategies in the root node. An empty builder has length `0` and is falsy; after adding a schema or object that activates a top-level strategy, it is truthy.

Builder equality first returns `True` for identity. Otherwise, `other` must be an instance of the left-hand builder’s class; unrelated objects compare `False`. Compatible builders compare equal only when both their effective base-schema state, including `"$schema"` behavior, and their root-node state are equal. Equality is therefore not merely a raw `to_schema()` string comparison.

### Component: Supporting test-only workflow note

`test.base.BaseTestCase` is repository test infrastructure rather than a GenSON product API; it should not be treated as part of the public package surface. The relevant behavioral invariant it encodes is that incremental additions produce an exact expected schema dictionary, that generated schemas are Draft 7-valid, and that every object previously added remains valid against the final schema.

For metadata compatibility, the test-only helper names are: `test.base.BaseTestCase.setUp`, `test.base.BaseTestCase.add_object`, `test.base.BaseTestCase.add_schema`, `test.base.BaseTestCase.assertObjectValidates`, `test.base.BaseTestCase.assertObjectDoesNotValidate`, and `test.base.BaseTestCase.assertResult`. These names describe the repository’s internal verification harness, not additional library entry points.

## Schema merging semantics

GenSON merges observed JSON values and existing schema fragments by accumulating compatible branches in `genson.schema.node.SchemaNode`, then serializing those branches into the smallest structural shape it can represent: an empty schema, a single branch, a sorted multi-type schema, or an `anyOf`.

### Component: Node-level merge surface

#### Class: `genson.schema.node.SchemaNode`

**Import Path**: primary `from genson.schema.node import SchemaNode`; package re-export `from genson import SchemaNode`

**Related exception import paths**: `from genson.schema.node import SchemaGenerationError`; package re-export `from genson import SchemaGenerationError`. `SchemaGenerationError` subclasses `RuntimeError`.

**Signature:**
```python
class SchemaNode(object):
    def __init__(self) -> None: ...
    def add_schema(self, schema: dict | SchemaNode) -> SchemaNode: ...
    def add_object(self, obj) -> SchemaNode: ...
    def to_schema(self) -> dict: ...
    def __len__(self) -> int: ...
    def __eq__(self, other) -> bool: ...
```

**Construction and empty state:**
- `SchemaNode()` takes no arguments and starts empty.
- Before any successful additions, `to_schema()` returns `{}` and `len(node) == 0`, so `bool(node)` is false.
- Once at least one strategy/branch is active, length is nonzero and the node is truthy.

##### Method: `genson.schema.node.SchemaNode.add_schema`

```python
def add_schema(self, schema: dict | SchemaNode) -> SchemaNode: ...
```

**Parameters:**
- `schema`: a JSON Schema dictionary, or any instance of `SchemaNode` including builder-created subclasses. Node inputs are serialized with `to_schema()` before merging.

**Returns:** `self`; the method mutates the node in place and supports chaining.

**Raises:**
- `SchemaGenerationError` when no registered strategy can handle a typed subschema. The exact message format is:
  `Could not find matching schema type for schema: {schema!r}`

**Merge rules:**
- Nested `anyOf` schemas are flattened before branch dispatch.
- A schema whose `type` is a list is expanded into one branch per type. All other keywords on the original schema are copied onto each expanded branch.
- Type-only branches may later collapse back into a single `type` value or sorted list. Branches with additional keywords remain separate.
- Typeless schemas (`'type'` absent) are accepted. If no typed branch exists, repeated typeless schemas merge into the same typeless state. When the first typed branch is later created, the accumulated typeless keywords are absorbed into that branch. If typed branches already exist, a later typeless schema merges into the first active branch rather than creating a separate typeless `anyOf` branch.
- No schema validation is performed; unsupported keywords are preserved as schema keywords rather than interpreted.

##### Method: `genson.schema.node.SchemaNode.add_object`

```python
def add_object(self, obj) -> SchemaNode: ...
```

**Parameters:**
- `obj`: a JSON-compatible Python value such as `None`, `bool`, `str`, `int`, `float`, `list`, or `dict`.

**Returns:** `self`; the method mutates the node in place and activates a matching branch when needed.

**Raises:**
- `SchemaGenerationError` when no registered strategy can handle the object. The exact message format is:
  `Could not find matching schema type for object: {obj!r}`

### Component: Serialization, branch collapse, and equality

`SchemaNode.to_schema()` has observable ordering rules that matter for exact dictionary/list comparisons:

- If no branches are active, the result is `{}`.
- Branches whose serialized schema is exactly one `type` keyword are collected into one type-only branch.
  - A single collected type is emitted as `{'type': 'string'}` rather than a one-element list.
  - Multiple collected types are emitted as `{'type': sorted_types}`, where `sorted_types` is Python lexicographic `sorted(...)` order over the JSON Schema type strings, e.g. `['boolean', 'null', 'number', 'string']`.
- Branches with any additional keyword are not collapsed into the type-only set.
- If there are both collected type-only branches and richer branches, the collapsed type-only branch appears first inside `anyOf`, followed by richer branches in their activation order.
- If exactly one branch remains after collapse, that branch is returned directly. If more than one remains, the result is `{'anyOf': branches}`.

Examples of these rules include:
- `{'type': ['boolean', 'null', 'string']}` round-trips as a sorted multi-type schema when no extra keywords are present.
- `{'type': ['boolean', 'null'], 'title': 'x'}` becomes an `anyOf` with one titled branch per type.
- A flattened mix such as type-only `integer`, `null`, and `string` plus a titled boolean branch serializes as `{'anyOf': [{'type': ['integer', 'null', 'string']}, {'type': 'boolean', 'title': ...}]}`.
- Merging integer and number schemas or objects coalesces to `{'type': 'number'}`; number is not emitted as a separate `anyOf` branch.

`SchemaNode.__eq__(other)` is structural state equality, not general JSON Schema semantic equivalence. The comparison requires a compatible node class relationship and the same accumulated branch state.

### Component: Builder-level merge semantics

`SchemaBuilder` wraps a root node and adds top-level `$schema` handling while delegating branch merging to `SchemaNode`.

**Import Path**: `from genson.schema.builder import SchemaBuilder`; package re-export `from genson import SchemaBuilder`

```python
class SchemaBuilder(object):
    DEFAULT_URI = 'http://json-schema.org/schema#'
    NULL_URI = 'NULL'

    def __init__(self, schema_uri='DEFAULT') -> None: ...
    def add_schema(self, schema) -> None: ...
    def add_object(self, obj) -> None: ...
    def to_schema(self) -> dict: ...
    def __eq__(self, other) -> bool: ...
```

**Merge-related behavior:**
- `add_schema(schema)` accepts a schema `dict`, another `SchemaBuilder`, or a `SchemaNode`/subclass. Builder and node inputs are serialized before being merged into the receiving builder’s root node.
- If an incoming schema dictionary contains `'$schema'`, that key is handled at the builder layer and removed before node merging.
- `schema_uri='DEFAULT'` means “defer URI choice”: the builder adopts the first incoming `'$schema'` it sees, otherwise `to_schema()` emits `SchemaBuilder.DEFAULT_URI`.
- `schema_uri=None` or `schema_uri=False` suppresses `'$schema'` output by using `SchemaBuilder.NULL_URI`; suppression is not overridden by later input schemas.
- Any explicit URI string passed to the constructor is kept and wins over conflicting incoming schema URIs.
- When merging another default builder that has not explicitly selected a URI, its temporary default `'$schema'` emission is not allowed to force the receiving builder’s URI choice.
- Builder equality compares the effective emitted base schema, including `$schema` behavior, and the accumulated root-node state. It is structural equality for GenSON builder state, not arbitrary schema-semantic equivalence.

## Type-driven schema inference

GenSON’s type-driven inference maps observed JSON-compatible Python values and existing schema fragments onto JSON Schema type keywords, then merges compatible type branches into the generated schema. The direct public strategy surface for this ability is the numeric strategy, which handles both integer and number inference and is also intended for custom strategy subclassing.

### Component: Numeric scalar strategy

#### Class: `genson.schema.strategies.scalar.Number`

**Import Path**: canonical `from genson.schema.strategies.scalar import Number`; also supported/public `from genson.schema.strategies import Number`.

**Signature:**
```python
class Number(SchemaStrategy):
    KEYWORDS = ('type',)          # inherited unless a subclass extends it
    JS_TYPES = ('integer', 'number')
    PYTHON_TYPES = (int, float)

    def __init__(self, node_class): ...
    @classmethod
    def match_schema(cls, schema): ...
    @classmethod
    def match_object(cls, obj): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self): ...
```

**Role and construction:**
- `Number` is the built-in strategy for JSON Schema numeric types. It matches schema fragments whose `type` is either `'integer'` or `'number'`.
- Construction requires the inherited strategy argument `node_class`. The instance starts in integer mode, so a newly created numeric strategy serializes as `{'type': 'integer'}` unless promoted.
- `Number` is part of the strategy extension surface: custom strategies may subclass it, extend `Number.KEYWORDS`, call `super()` from `add_schema`, `add_object`, or `to_schema`, and then register the subclass through a custom builder.
- On Python 2, `long` values are treated as JSON Schema integers. There is no separate observable schema type for `long`.

**Matching behavior:**
- `match_schema(schema)` returns true for numeric JSON Schema types `'integer'` and `'number'`.
- `match_object(obj)` accepts only exact numeric runtime types in `PYTHON_TYPES`; it does not use `isinstance` for the integer check. This is required so `True` and `False` infer `{'type': 'boolean'}` rather than numeric schemas, even though `bool` subclasses `int` in Python.

##### Method: `genson.schema.strategies.scalar.Number.add_schema`

**Signature:**
```python
def add_schema(self, schema): ...
```

**Parameters:**
- `schema`: a numeric schema dictionary already selected for this strategy, normally with `schema.get('type')` equal to `'integer'` or `'number'`.

**Returns:**
- `None`. The method mutates the strategy in place and is not chainable.

**Behavior:**
- Preserves unsupported/non-managed keywords using the inherited base-strategy passthrough behavior. For example, adding `{'type': 'number', 'const': 5, 'myKeyword': True}` keeps those extra keywords in the serialized schema.
- If `schema.get('type') == 'number'`, the strategy promotes permanently to number mode.
- If the schema type is `'integer'`, the current mode is unchanged; in particular, an already-promoted strategy is not narrowed back to integer.
- Conflicting preserved extra-keyword values follow the base strategy warning contract rather than numeric-specific validation.

##### Method: `genson.schema.strategies.scalar.Number.add_object`

**Signature:**
```python
def add_object(self, obj): ...
```

**Parameters:**
- `obj`: a Python numeric value that has already been routed to this strategy, typically an `int` or `float` on Python 3.

**Returns:**
- `None`. The method mutates the strategy in place and is not chainable.

**Behavior:**
- Float objects promote the strategy to JSON Schema `'number'`.
- Integer objects leave the strategy in its current mode.
- Promotion is one-way: after any float object or `'number'` schema has been added, later integer objects or integer schemas do not restore `'integer'` output.
- The method itself does not perform full dispatch validation; boolean exclusion is handled by `Number.match_object` before normal strategy dispatch.

##### Method: `Number.to_schema`

**Signature:**
```python
def to_schema(self): ...
```

**Returns:**
- A `dict` containing inherited preserved extra keywords plus the current numeric `type` value.

**Observable examples:**
- One integer object infers `{'type': 'integer'}`.
- One float object infers `{'type': 'number'}`.
- Merging `{'type': 'integer'}` with `{'type': 'number'}` infers `{'type': 'number'}`.

### Component: Core scalar type inference behavior

The other built-in scalar strategies map Python `None`, booleans, and strings to JSON Schema `'null'`, `'boolean'`, and `'string'` respectively. Numeric inference composes with those scalar strategies through the node dispatcher, producing these observable schema shapes:

- With no contributed object or schema at a node, serialization is `{}`.
- A single bare scalar type serializes as `{'type': '<type>'}`.
- Multiple bare scalar types merge into one sorted `type` list, for example `{'type': ['boolean', 'integer', 'null', 'string']}` or `{'type': ['boolean', 'null', 'number', 'string']}`.
- Bare numeric integer and number branches are redundant with each other; the combined result is `{'type': 'number'}`.
- Scalar branches that carry extra keywords are not collapsed into the bare type list. When multiple non-collapsible branches exist, output uses `{'anyOf': [...]}`.
- When a bare scalar branch coexists with a non-collapsible array/object/keyworded branch, output uses `anyOf`; the scalar type branch remains a normal `{'type': ...}` schema branch.

### Component: Recursive inference inside arrays and objects

Array and object strategies use child schema nodes for item schemas and property schemas, so the same scalar and numeric rules apply at every nesting level.

Behavioral contracts relevant to type inference:
- An observed empty list infers `{'type': 'array'}`; it does not emit an empty `items` schema in list-style inference.
- A list of integers infers `{'type': 'array', 'items': {'type': 'integer'}}`; a list containing a float promotes the item schema to `{'type': 'number'}`.
- Heterogeneous scalar array items merge into a sorted item `type` list, such as `{'type': ['boolean', 'integer', 'null', 'string']}`.
- An observed empty object infers `{'type': 'object'}`; it does not emit empty `properties` or `required` fields.
- Nested arrays and objects preserve the same numeric promotion behavior in their child nodes.

Together, `genson.schema.strategies.scalar.Number`, `genson.schema.strategies.scalar.Number.add_object`, and `genson.schema.strategies.scalar.Number.add_schema` define the integer-vs-number part of GenSON’s type inference while the surrounding node and container strategies determine how those inferred types are combined in final schemas.

## Object property modeling

GenSON models JSON object values with an object strategy that maintains one recursive schema accumulator per named property or seeded regex pattern, computes required fields from repeated observations, and serializes the result as an object-shaped JSON Schema fragment.

### Component: Object schema strategy

**Import Path**: `from genson.schema.strategies.object import Object`

#### Class: `genson.schema.strategies.object.Object`

**Signature:**
```python
class Object(SchemaStrategy):
    KEYWORDS = ('type', 'properties', 'patternProperties', 'required')

    def __init__(self, node_class): ...
    @staticmethod
    def match_schema(schema): ...
    @staticmethod
    def match_object(obj): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self): ...
```

`genson.schema.strategies.object.Object` handles JSON Schema object nodes. `match_schema(schema)` returns true when `schema.get('type') == 'object'`; `match_object(obj)` returns true for Python `dict` instances. The constructor receives the `node_class` used for child accumulators, so named properties and pattern properties recurse through the same schema-node inference and merge behavior as top-level values.

The strategy actively manages `type`, `properties`, `patternProperties`, and `required`. Other schema keywords are handled by the base `SchemaStrategy` extra-keyword passthrough/warning contract rather than by object-specific logic.

**Constructor contract:** `Object(node_class)` initializes empty accumulators for named properties and pattern-property schemas, an unset required-field state, and a flag used to preserve an explicitly empty `required` list. The `node_class` argument is required and is passed to child schema accumulators.

#### Method: `genson.schema.strategies.object.Object.add_schema`

**Signature:**
```python
def add_schema(self, schema: dict) -> None: ...
```

**Behavior:**
- Mutates the object strategy in place and returns `None`; it is not a chaining API.
- Applies the base strategy’s extra-keyword preservation before handling object-specific keywords.
- For each entry in `schema['properties']`, creates or updates the child accumulator for that exact property name.
- For each entry in `schema['patternProperties']`, creates or updates the child accumulator for that exact regex string.
- A child subschema value of `None` is accepted as an empty seed. It still creates the child entry, and `to_schema()` serializes that child as `{}` until more information is merged. For example, adding `{'type': 'object', 'properties': {'x': None}}` produces an object schema containing `{'properties': {'x': {}}}`; the same rule applies under `patternProperties`.
- Empty `properties` or `patternProperties` mappings do not force those keywords into the output.
- If `required` is present, its names are converted to a set and intersected with any previously established required set. If no required set exists yet, it becomes the initial required set.
- If `required` is explicitly `[]`, the empty list must be preserved in serialized output even though it contains no names.
- If a schema omits `required`, it does not change required-field state.

Schema contributions affect required fields only through an explicit `required` keyword; declared `properties` by themselves are not treated as required.

#### Method: `genson.schema.strategies.object.Object.add_object`

**Signature:**
```python
def add_object(self, obj: dict) -> None: ...
```

**Behavior:**
- Mutates the object strategy in place and returns `None`.
- Each observed key/value pair updates either a named-property child accumulator or one seeded pattern-property accumulator.
- Existing named properties take precedence over regex patterns. If a property name is already present in the normal `properties` map, that property is updated even when its name also matches a pattern.
- Pattern matching uses Python regular-expression search semantics against the seeded `patternProperties` keys. A key is routed to at most one pattern; when more than one registered pattern could match, the first matching pattern encountered in the accumulated pattern mapping is used, not all matching patterns and not the longest pattern.
- Pattern-routed keys do not contribute to `required`.
- Keys that do not route to a pattern are accumulated as normal named properties and do contribute to required-field tracking.
- Required fields from observed objects are the intersection of non-pattern property names across all observed objects handled by this strategy. The first observed object initializes the set; each later object narrows it. Observing an empty object therefore leaves no required names unless an explicit empty-required seed is being preserved.

#### Serialization contract: `to_schema()`

`to_schema()` returns a `dict` with `{'type': 'object'}` plus any accumulated extra keywords. It includes:

- `properties` when there is at least one named property entry, with each value serialized from that property’s child accumulator;
- `patternProperties` when there is at least one seeded pattern entry, with each value serialized from that pattern’s child accumulator;
- `required` when the required-name intersection is non-empty, or when an explicit empty `required` list was previously seeded.

`required` is always emitted as a sorted list. `properties` and `patternProperties` are not sorted by the object strategy; they are emitted from the accumulated mappings without additional normalization.

Representative object-schema effects:
- adding `{'type': 'object', 'properties': {'x': None}}` serializes as `{'type': 'object', 'properties': {'x': {}}}`;
- adding `{'type': 'object', 'patternProperties': {r'^\d$': None}}` serializes the pattern child as `{}` until matching values or schemas are merged;
- seeding digit `patternProperties` and then observing `{'0': 0, 'a': True}` yields a digit pattern schema for integer values, a normal property schema for `a`, and `required: ['a']`.

Nested object, array, and scalar properties are not special-cased by `genson.schema.strategies.object.Object.add_object` or `genson.schema.strategies.object.Object.add_schema`; child entries use the same recursive schema-node behavior as the rest of GenSON, so nested inference follows the top-level merge rules.

## Array shape generation

GenSON represents JSON arrays either as list-style arrays, where every element contributes to one shared `items` schema, or as tuple-style arrays, where each array position has its own schema. Unseeded Python lists use list-style generation by default; tuple-style generation is selected by seeding an array schema whose `items` value is a list.

### Component: Array strategy import surface and dispatch

**Import Path**: `from genson.schema.strategies.array import List, Tuple`

The strategy classes are also re-exported from `genson.schema.strategies` as `List` and `Tuple`. The fully qualified classes are `genson.schema.strategies.array.List` and `genson.schema.strategies.array.Tuple`.

Both classes are selected by `SchemaNode` strategy dispatch and share these behavioral contracts:

```python
class List:
    def __init__(self, node_class): ...
    @staticmethod
    def match_schema(schema: dict) -> bool: ...
    @staticmethod
    def match_object(obj) -> bool: ...
    def add_schema(self, schema: dict) -> None: ...
    def add_object(self, obj: list) -> None: ...
    def to_schema(self) -> dict: ...

class Tuple:
    def __init__(self, node_class): ...
    @staticmethod
    def match_schema(schema: dict) -> bool: ...
    @staticmethod
    def match_object(obj) -> bool: ...
    def add_schema(self, schema: dict) -> None: ...
    def add_object(self, obj: list) -> None: ...
    def to_schema(self) -> dict: ...
```

- `node_class` is the schema-node class used to create child item accumulators.
- `match_object(obj)` returns `True` for Python `list` instances for both strategies. Because `List` appears before `Tuple` in the default strategy order, an unseeded observed list activates `List`; an already-active tuple strategy continues receiving later list objects through active-strategy reuse.
- `to_schema()` includes preserved extra schema keywords, sets `'type': 'array'`, and serializes `items` according to the active strategy. Unsupported keywords such as `const` or custom keywords are passed through by the shared strategy base; conflicting later values warn and keep the first value.
- The strategy-level mutators `genson.schema.strategies.array.List.add_schema`, `genson.schema.strategies.array.List.add_object`, `genson.schema.strategies.array.Tuple.add_schema`, and `genson.schema.strategies.array.Tuple.add_object` mutate the instance in place and return `None`. They may propagate `SchemaGenerationError` from nested schema-node processing if an item schema or item value cannot be matched.

When a list-style and a tuple-style array schema are both present in the same `SchemaNode`, they remain separate active array branches. Since each branch serializes with more than only `{'type': 'array'}`, `SchemaNode.to_schema()` emits them under `anyOf` rather than collapsing them into one bare array type.

### Component: List-style array generation

#### Class: `genson.schema.strategies.array.List`

`List` is the default array strategy. It maintains one child schema node for all array elements, so element order and position do not affect the generated item schema.

**Constructor contract:** `List.__init__(self, node_class)` creates one shared child node immediately. A newly active `List` still serializes without `items` until that child node has schema content.

**Schema matching:** `List.match_schema(schema)` returns `True` only when `schema.get('type') == 'array'` and `schema.get('items', {})` is a `dict`. Therefore `{'type': 'array'}` and `{'type': 'array', 'items': {...}}` are list-style schemas.

**`genson.schema.strategies.array.List.add_schema`**

```python
def add_schema(self, schema: dict) -> None: ...
```

Merges non-`type`/`items` keywords into the strategy’s preserved keyword state. If `schema` contains an `items` key, that value is merged into the single shared child schema node. If `items` is omitted, the output remains only an array schema plus any preserved extra keywords; for example `{'type': 'array'}` serializes as `{'type': 'array'}`.

**`genson.schema.strategies.array.List.add_object`**

```python
def add_object(self, obj: list) -> None: ...
```

Merges every element of `obj` into the same child item schema. An empty list contributes no item information and serializes as `{'type': 'array'}`. A heterogeneous list such as `[1, "2", None, False]` produces one merged `items` schema with `{'type': ['boolean', 'integer', 'null', 'string']}`. Nested arrays remain list-style unless the nested array schema has itself been seeded for tuple behavior.

### Component: Tuple-style positional array generation

#### Class: `genson.schema.strategies.array.Tuple`

`Tuple` models arrays positionally. Each index has an independent child schema node, and new positions are added as longer schemas or observed arrays are merged.

**Constructor contract:** `Tuple.__init__(self, node_class)` starts with one blank positional child node already present. Consequently, once a `Tuple` strategy exists, serialization includes an `items` list even before any positional data has been observed.

**Schema matching:** `Tuple.match_schema(schema)` returns `True` only when `schema.get('type') == 'array'` and `schema.get('items')` is a `list`. The minimal tuple seed is `{'type': 'array', 'items': []}`.

**`genson.schema.strategies.array.Tuple.add_schema`**

```python
def add_schema(self, schema: dict) -> None: ...
```

Preserves extra non-`type`/`items` keywords and, when `items` is present, merges each entry of the `items` list into the child node at the same index. The positional list expands to cover the longest `items` list seen. Seeding with `{'type': 'array', 'items': []}` serializes as `{'type': 'array', 'items': [{}]}` because the tuple strategy preserves its initial blank first position.

**`genson.schema.strategies.array.Tuple.add_object`**

```python
def add_object(self, obj: list) -> None: ...
```

Merges each observed array element only into the child schema for that element’s index. Longer arrays add new positional schemas; shorter arrays leave later positions unchanged. For example, after tuple seeding and observing `[1, "2", "3", None, False]`, the generated schema has one `items` entry per position: integer, string, string, null, and boolean. The positional constraints are significant: `[1, 2, "3", None, False]` does not validate against that schema because index 1 is string-only.

Nested tuple behavior is controlled by the nested schema shape. A schema such as `{'type': 'array', 'items': {'type': 'array', 'items': []}}` keeps the outer array list-style while causing each nested array item schema to expand positionally.

## Typeless and passthrough schema handling

GenSON accepts partial seed schemas that omit `type` and seed schemas containing unsupported JSON Schema keywords. Typeless schemas are held as schema-only keyword state until they can be attached to a real type, while unsupported keywords are preserved as passthrough data instead of being validated, interpreted, or discarded.

### Component: Typeless routing in `SchemaNode`

**Import Path**: `from genson.schema.node import SchemaNode, SchemaGenerationError`
**Also supported**: `from genson import SchemaNode, SchemaGenerationError`

#### Class: `SchemaNode`

```python
class SchemaNode(object):
    def __init__(self): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self) -> dict: ...
```

`SchemaNode` is the merge node used by builders and nested schemas. For this ability, its important contract is how `add_schema(...)` handles schemas that do not name a JSON Schema type.

##### `add_schema(self, schema)`

**Parameters:**
- `schema`: a schema `dict`, or another `SchemaNode`. A `SchemaNode` input is serialized with `to_schema()` before it is merged.

**Returns:** `self`.

**Raises:** `SchemaGenerationError` if a schema has a `type` value that no registered strategy can handle.

**Typeless behavior:**
- A typeless schema is any schema dictionary where `'type' not in schema`.
- Typeless handling is schema-only. Raw objects added through `add_object(...)` must match a real object/type strategy; typeless handling is not used for objects.
- If the node has no active typed strategy, typeless schema keywords are accumulated in a standalone typeless state.
- If a typed strategy is later created, the accumulated typeless schema is merged into that new typed strategy and the standalone typeless state is removed.
- If a typed strategy already exists, later typeless schemas merge into the first active strategy immediately.
- Typeless-only schemas serialize as the accumulated passthrough schema. For example, adding `{}` yields `{}`, and adding `{'const': 5, 'myKeyword': True}` yields `{'const': 5, 'myKeyword': True}` when no typed schema is ever added.
- Typeless and typed schemas merge consistently across order. Adding `{'title': 'Gruyere'}` and `{'type': 'boolean'}` in either order yields `{'type': 'boolean', 'title': 'Gruyere'}`.

##### `add_object(self, obj)`

**Parameters:**
- `obj`: any JSON-compatible Python value.

**Returns:** `self`.

**Raises:** `SchemaGenerationError` if no registered strategy matches the object.

##### `to_schema(self) -> dict`

Serializes the active strategies into one schema dictionary. Bare type-only branches are collapsed into a single `type` value or sorted `type` list; branches with passthrough keywords are kept as full schema branches. If multiple non-collapsible branches remain, the result is `{'anyOf': [...]}`; if nothing has been added, the result is `{}`.

Incoming schemas are normalized before matching: nested `anyOf` entries are flattened recursively, and `type` lists are expanded into one schema per type with the other keywords duplicated onto every expanded branch. As a result, `{'type': ['boolean', 'null', 'number', 'string']}` can serialize back as one `type` list, while the same schema with an extra keyword such as `title` serializes as `anyOf` branches that each include that keyword.

#### Exception: `SchemaGenerationError`

```python
class SchemaGenerationError(RuntimeError): ...
```

Raised when no strategy can handle an added schema or object. The message format is exactly:

```text
Could not find matching schema type for {kind}: {value!r}
```

where `{kind}` is `schema` or `object`.

### Component: Passthrough keyword preservation in strategies

**Import Path**: `from genson.schema.strategies import SchemaStrategy, Number`
**Also supported for the base class**: `from genson import SchemaStrategy`

#### Class: `SchemaStrategy`

```python
class SchemaStrategy(object):
    KEYWORDS = ('type',)

    @classmethod
    def match_schema(cls, schema): ...
    @classmethod
    def match_object(cls, obj): ...
    def __init__(self, node_class): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self): ...
```

`SchemaStrategy` supplies the shared passthrough behavior used by typeless, scalar, array, object, and custom strategies.

**Passthrough contract:**
- Each strategy class declares the schema keywords it actively manages in `KEYWORDS`.
- During `add_schema(schema)`, every keyword not listed in `self.KEYWORDS` is treated as an extra keyword and preserved.
- `to_schema()` returns those preserved extra keywords unchanged; concrete typed strategies add their managed keywords such as `type`, `items`, `properties`, or `required` on top of that base result.
- `add_object(obj)` in the base class is a no-op; object-derived inference is implemented by concrete strategies.
- The abstract base `match_schema(...)` and `match_object(...)` raise `NotImplementedError` with the exact messages `"'match_schema' not implemented"` and `"'match_object' not implemented"` if not overridden.

**Conflict behavior:**
- If the same extra keyword is added more than once with the same value, the value remains unchanged and no warning is required.
- If the same extra keyword is later added with a different value, the first value wins and a `UserWarning` is emitted through `warnings.warn(...)` with this exact message format:

```text
Schema incompatible. Keyword {keyword!r} has conflicting values ({old!r} vs. {new!r}). Using {old!r}
```

For example, after preserving `length: 5` on a string schema, adding another string schema with `length: 7` keeps `length: 5` and emits that warning.

#### Strategy roles relevant to this ability

`Typeless` is the supporting strategy used for schemas with no `type`; it matches schemas only and never matches objects. It relies on the same passthrough keyword preservation as other strategies.

`Number` is publicly importable from `genson.schema.strategies` and participates in the same passthrough system for numeric schemas. Its numeric-specific behavior belongs to type-driven inference, but for passthrough purposes unsupported numeric keywords such as `const` and custom keywords are preserved unless the strategy class lists them in `KEYWORDS`.

Array and object strategies also use this shared passthrough rule: keywords they manage directly, such as `items`, `properties`, `patternProperties`, and `required`, are interpreted by those strategies; other keywords are carried through unchanged and included in serialized output.

## Extensible strategy architecture

GenSON’s extension model is strategy-based: each schema node chooses a `SchemaStrategy` instance to match incoming schemas or Python objects, merge state, and serialize that state back to JSON Schema. Custom generators extend these strategy classes and activate them through `SchemaBuilder` subclasses while preserving the normal `add_schema`, `add_object`, and `to_schema` workflow.

### Component: Public strategy extension interfaces

#### Class: `genson.schema.strategies.base.SchemaStrategy`

**Import Path**: canonical `from genson.schema.strategies.base import SchemaStrategy`; supported re-exports `from genson.schema.strategies import SchemaStrategy` and `from genson import SchemaStrategy`.

**Signature:**
```python
class SchemaStrategy(object):
    KEYWORDS = ('type',)

    @classmethod
    def match_schema(cls, schema): ...
    @classmethod
    def match_object(cls, obj): ...

    def __init__(self, node_class): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self): ...
    def __eq__(self, other): ...
```

`genson.schema.strategies.base.SchemaStrategy` is the base class and public contract for custom strategies. Strategy instances are normally constructed by GenSON with one positional `node_class` argument; custom subclasses that override `__init__` must accept and forward that argument, but ordinary callers do not need to instantiate strategies directly.

**Class and instance behavior:**
- `KEYWORDS` lists JSON Schema keywords handled directly by the strategy. Keywords not in `KEYWORDS` are treated as passthrough extras by the base `add_schema` implementation.
- `match_schema(cls, schema)` and `match_object(cls, obj)` are abstract base methods. If not overridden, they raise `NotImplementedError` with exact messages `"'match_schema' not implemented"` and `"'match_object' not implemented"` respectively.
- `__init__(self, node_class)` stores the node class and initializes empty extra-keyword state.
- `to_schema(self) -> dict` returns a shallow copy of the stored extra-keyword mapping.
- `__eq__(self, other) -> bool` returns true only when `other` is an instance of the same class and the two instance dictionaries are equal.

##### Method: `genson.schema.strategies.base.SchemaStrategy.add_schema`

**Signature:**
```python
def add_schema(self, schema): ...
```

**Parameters:**
- `schema` (`dict`): schema fragment being merged into this strategy.

**Returns:** `None`.

**Behavior:**
- Mutates only the strategy’s stored extra-keyword state.
- Copies only keywords not present in `self.KEYWORDS`.
- The first value seen for an extra keyword is retained.
- If a later schema supplies the same extra keyword with a different value, the original value is not overwritten and standard `warnings.warn(...)` is called with the default warning category and this exact message format: `Schema incompatible. Keyword {keyword!r} has conflicting values ({old!r} vs. {new!r}). Using {old!r}`.

##### Method: `genson.schema.strategies.base.SchemaStrategy.add_object`

**Signature:**
```python
def add_object(self, obj): ...
```

**Parameters:**
- `obj`: JSON-serializable Python value observed for this node.

**Returns:** `None`.

**Behavior:** The base implementation is a no-op. Custom strategies override it when observed objects should update strategy state.

#### Class: `TypedSchemaStrategy`

**Import Path**: canonical `from genson.schema.strategies.base import TypedSchemaStrategy`; supported re-exports `from genson.schema.strategies import TypedSchemaStrategy` and `from genson import TypedSchemaStrategy`.

**Signature:**
```python
class TypedSchemaStrategy(SchemaStrategy):
    @classmethod
    def match_schema(cls, schema): ...
    @classmethod
    def match_object(cls, obj): ...
    def to_schema(self): ...
```

`TypedSchemaStrategy` is a convenience base for simple strategies centered on one JSON Schema `type` value. Subclasses define `JS_TYPE` and `PYTHON_TYPE`; the inherited methods simply read those attributes and perform no separate validation that they exist.

**Behavior:**
- `match_schema(cls, schema)` returns `schema.get('type') == cls.JS_TYPE`.
- `match_object(cls, obj)` returns `isinstance(obj, cls.PYTHON_TYPE)`.
- `to_schema(self)` starts with `SchemaStrategy.to_schema()` and then sets `schema['type'] = self.JS_TYPE`.

### Component: Activating custom strategies with builders

**Import Path**: `from genson import SchemaBuilder` or `from genson.schema.builder import SchemaBuilder`.

Custom strategies become active by subclassing `SchemaBuilder` and defining one of these class attributes:

- `EXTRA_STRATEGIES = (...)`: prepends custom strategy classes ahead of the inherited/default strategy list. Repeated strategy classes are collapsed by first occurrence, and earlier entries have priority.
- `STRATEGIES = (...)`: replaces the inherited strategy list entirely. If no configured or already-active strategy can match an added schema or object, the builder’s node raises `genson.schema.node.SchemaGenerationError` with message format `Could not find matching schema type for {kind}: {value!r}`.

For both configuration styles, nodes created under the custom builder, including nested nodes used for object properties and array items, use the builder’s effective strategy set. Matching checks already-active strategies first, then scans the configured strategy classes in order, so a broad custom strategy can continue to capture compatible later inputs at the same node.

### Component: Observable customization patterns

A numeric customization can subclass the built-in `Number` strategy, extend its `KEYWORDS` with `maximum`, override serialization to add `maximum: 10`, and register it through `EXTRA_STRATEGIES`. With that builder, adding object `5` or schema `{'type': 'integer'}` produces a schema containing `{'type': 'integer', 'maximum': 10}` while retaining the rest of the default strategy behavior.

A full replacement builder can define `STRATEGIES = (FalseStrategy,)` where `FalseStrategy` subclasses `SchemaStrategy`, matches every schema and object, and serializes as `{'type': 'boolean', 'const': False}`. Such a builder routes both raw objects and seed schemas through that single strategy and does not fall back to GenSON’s default strategies.

Custom strategies that actively manage a keyword should include that keyword in `KEYWORDS`; otherwise the base passthrough behavior preserves it opaquely and warns only on conflicting values.

## Custom builder composition

GenSON custom builders are created by subclassing `SchemaBuilder` and declaring a class-level strategy configuration. The subclass then uses the normal builder workflow (`add_object`, `add_schema`, `to_schema`, `to_json`) unchanged, while strategy ordering determines how schemas and objects are matched at the root and at every nested node.

### Component: Public customization surface

**Import Path**: `from genson import SchemaBuilder`

#### Class: `SchemaBuilder`

**Signature:**
```python
class SchemaBuilder(object):
    DEFAULT_URI = 'http://json-schema.org/schema#'
    NULL_URI = 'NULL'
    STRATEGIES = BASIC_SCHEMA_STRATEGIES

    def __init__(self, schema_uri='DEFAULT'): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self) -> dict: ...
    def to_json(self, *args, **kwargs) -> str: ...
```

**Customization hooks:**
```python
class MyBuilder(SchemaBuilder):
    EXTRA_STRATEGIES = (...,)

class ExclusiveBuilder(SchemaBuilder):
    STRATEGIES = (...,)
```

**Behavior contract:**
- Customization is resolved when the subclass is defined; callers instantiate the subclass and use the inherited builder methods normally.
- `EXTRA_STRATEGIES` prepends the listed strategy classes ahead of the inherited effective `STRATEGIES` from base classes, then removes duplicate strategy entries by first occurrence. This means a custom strategy can override a built-in or inherited strategy by matching the same input earlier.
- `STRATEGIES` is a full replacement. Only the listed strategy classes are available, and subclasses inherit that replacement as-is unless they define their own `STRATEGIES` or `EXTRA_STRATEGIES`.
- Matching is order-sensitive and first-match-wins. Existing active strategies are considered before a new strategy is created from the configured strategy tuple.
- Child schema nodes created while processing object properties, array items, tuple positions, or nested schemas use the same effective strategy tuple as the custom builder subclass. Custom behavior is therefore transitive, not limited to the top-level schema.

### Component: Strategy classes used by custom builders

**Import Path**: `from genson.schema.strategies import SchemaStrategy, Number`

`genson.schema.strategies` is the public re-export surface for strategy classes commonly used in builder subclasses.

```python
class SchemaStrategy(object):
    KEYWORDS = ('type',)
    @classmethod
    def match_schema(cls, schema): ...
    @classmethod
    def match_object(cls, obj): ...
    def __init__(self, node_class): ...
    def add_schema(self, schema): ...
    def add_object(self, obj): ...
    def to_schema(self) -> dict: ...
```

`SchemaStrategy` is the base class for replacement strategies. A permissive replacement strategy may implement both `match_schema(...)` and `match_object(...)` to return `True`, extend `KEYWORDS` for any keywords it owns, and serialize a fixed schema from `to_schema()`.

```python
class Number(SchemaStrategy):
    JS_TYPES = ('integer', 'number')
    PYTHON_TYPES = (int, float)
```

`Number` is the built-in numeric strategy and is useful for additive overrides. A subclass that preserves numeric matching but adds an output keyword can set `EXTRA_STRATEGIES = (CustomNumber,)` on a builder; because extras are prepended, the subclass handles numeric schemas and numeric objects before the default `Number` strategy.

**Import Path**: `from genson.schema.strategies import BASIC_SCHEMA_STRATEGIES`

`BASIC_SCHEMA_STRATEGIES` is the stock strategy tuple used by the default builder. Its effective order is: `Null`, `Boolean`, `Number`, `String`, `List`, `Tuple`, `Object`.

### Component: Failure behavior for narrow strategy sets

**Import Path**: `from genson import SchemaGenerationError`

```python
class SchemaGenerationError(RuntimeError): ...
```

If neither an active strategy nor any configured strategy can handle an input, adding either a schema or an object raises `SchemaGenerationError` with one of these exact message formats:

- `Could not find matching schema type for schema: {schema!r}`
- `Could not find matching schema type for object: {obj!r}`

This is the observable consequence of replacing `STRATEGIES` with a tuple that does not cover all input shapes the builder receives.

### Component: Composition examples

An additive numeric override can subclass `Number`, add an owned keyword such as `'maximum'`, and return numeric schemas with that keyword. With `EXTRA_STRATEGIES = (MaxTenStrategy,)`, adding object `5` or schema `{'type': 'integer'}` produces:

```python
{'$schema': 'http://json-schema.org/schema#', 'type': 'integer', 'maximum': 10}
```

A full replacement builder can set `STRATEGIES = (FalseStrategy,)`, where the strategy accepts every schema and object and serializes a fixed boolean schema. Adding any object or schema then produces:

```python
{'$schema': 'http://json-schema.org/schema#', 'type': 'boolean', 'const': False}
```

Internally, GenSON arranges the effective strategy tuple and matching nested-node behavior during builder subclass creation. That mechanism is supporting infrastructure; the public contract is the subclass declaration and the resulting matching, nesting, and error behavior described above.

## Command-line schema generation

GenSON’s command-line interface wraps `SchemaBuilder` so users can merge JSON object examples and JSON Schema files from stdin or files, then emit one unified JSON Schema as serialized JSON.

### Component: Public CLI surfaces

#### Function: `genson.cli.main`

**Import Path**: `from genson.cli import main`

**Signature:**
```python
def main(): ...
```

**Behavior:** Constructs `CLI()` and calls its `run()` method. It is the target used by both the repository script and the packaged console command.

#### Class: `genson.cli.CLI`

**Import Path**: `from genson.cli import CLI`

**Signature:**
```python
class CLI:
    def __init__(self): ...
    def run(self): ...
    def add_schemas(self): ...
    def add_objects(self): ...
    def print_output(self): ...
    def fail(self, message): ...
```

**Construction behavior:** `CLI.__init__()` creates the argument parser, parses command-line arguments, normalizes argument-derived state such as delimiter/stdin handling, and then creates `self.builder = SchemaBuilder(schema_uri=self.args.schema_uri)`.

**Execution behavior:**
- `run()` requires at least one schema input or object input after stdin defaulting. If none are available, it calls `fail('noting to do - no schemas or objects given')`.
- `fail(message)` delegates to `argparse.ArgumentParser.error(message)`, so failures use argparse’s usage/error output and terminate via `SystemExit` rather than returning an error object or raising a custom GenSON exception.
- `add_schemas()` reads every `-s/--schema` file and feeds decoded JSON documents to `SchemaBuilder.add_schema(...)`.
- `add_objects()` reads positional object files, or stdin when selected by the stdin defaulting rule, and feeds decoded JSON documents to `SchemaBuilder.add_object(...)`.
- Input file handles opened by the parser are closed after they are consumed.
- `print_output()` writes `self.builder.to_json(indent=self.args.indent)` to stdout using normal `print` behavior, so successful output is JSON text followed by a newline. Successful runs do not intentionally emit diagnostics to stderr.

#### Executable entry points

- Repository script: `bin/genson.py` must be directly runnable from a source checkout, include a Python shebang, and when executed as a script successfully import and call `genson.cli.main`.
- Packaged console command: setup metadata exposes a console script named `genson` mapped to `genson.cli:main`.

### Component: User-facing options and process behavior

The CLI parser is an `argparse.ArgumentParser` whose public usage includes:

- `-h`, `--help`: argparse help action; prints help and exits before normal schema generation.
- `--version`: argparse version action; prints `%(prog)s {__version__}` using `genson.__version__`, then exits before normal schema generation. The program name is whatever invocation supplies, e.g. `genson` for the console script or `genson.py` for the repository script.
- `-d DELIM`, `--delimiter DELIM`: enables multi-document splitting. The aliases `newline`, `tab`, and `space` are normalized to `\n`, `\t`, and a single space. If omitted, or supplied as the empty string, the CLI uses its auto-detection mode for adjacent top-level JSON object texts. Detailed splitting rules belong to the multi-document CLI parsing behavior.
- `-e ENCODING`, `--encoding ENCODING`: available on Python 3 only. It selects the text codec used when argparse opens input files; invalid codecs or file-opening failures follow argparse’s standard error/exit path.
- `-i SPACES`, `--indent SPACES`: parsed as an integer and passed directly as `indent` to `SchemaBuilder.to_json(...)`.
- `-s SCHEMA`, `--schema SCHEMA`: appendable option for schema files; it may be specified multiple times, and each file may contain one or more JSON schema documents.
- `-$ SCHEMA_URI`, `--schema-uri SCHEMA_URI`: passed as `schema_uri` to `SchemaBuilder`. The parser default is the concrete string `SchemaBuilder.DEFAULT_URI` (`'http://json-schema.org/schema#'`), not the builder constructor’s deferred `'DEFAULT'` mode. Therefore a normal CLI invocation emits the default URI and does not adopt a different `$schema` from a `-s` file unless the CLI option itself selects that value. Passing the literal `SchemaBuilder.NULL_URI` value `'NULL'` suppresses the output `"$schema"` keyword.
- Positional `object` arguments: opened as readable text files and treated as JSON object/example inputs. They are declared as the remaining arguments, so they are consumed after options parsing reaches the positional list.

### Component: Input and output contracts

Input files are opened by argparse as readable text streams before normal processing, so missing files, unreadable files, and codec-related open errors are argparse failures. Each selected stream is read completely, stripped of surrounding whitespace, split into zero or more JSON document strings, decoded with `json.loads(...)`, and then merged into the builder as either schemas or objects depending on how the stream was supplied.

If no schema or object file arguments are provided and `sys.stdin.isatty()` is false, stdin is treated as the object input stream. Empty stdin is valid and produces the base schema JSON. If stdin is a TTY and no inputs are provided, the no-input argparse error path with the exact message `noting to do - no schemas or objects given` is used.

All successful schema generation output is the serialized JSON result from `SchemaBuilder.to_json(...)`; callers should not receive Python `dict` reprs, progress messages, or additional success diagnostics.

## Multi-document CLI parsing

GenSON’s CLI accepts input files or stdin streams that may contain multiple JSON documents, splits each stream into separate JSON texts, decodes each text, and feeds the resulting Python values into the same schema/object merge workflow used for single-document CLI input.

### Component: Public CLI surfaces

**Import Path**: `from genson.cli import main, CLI`

#### Function: `genson.cli.main`

**Signature:**
```python
def main(): ...
```

**Behavior:** Constructs `CLI()` and calls `CLI.run()`. The package console entry point is `genson = genson.cli:main`.

#### Executable script: `bin/genson.py`

The repository must provide `bin/genson.py` as a runnable shim. When executed as a script, it must make the repository package importable, import `main` from `genson.cli`, and call `main()` under the `if __name__ == '__main__'` guard.

#### Class: `genson.cli.CLI`

**Signature:**
```python
class CLI:
    def __init__(self): ...
    def run(self): ...
    def add_schemas(self): ...
    def add_objects(self): ...
    def print_output(self): ...
    def fail(self, message): ...
```

**Behavior relevant to multi-document input:**
- `__init__()` builds the argument parser, parses arguments, normalizes delimiter settings, applies stdin defaulting, then creates `self.builder = SchemaBuilder(schema_uri=self.args.schema_uri)`.
- `run()` fails only when there are no schema sources and no object sources after argument preparation. The exact failure message passed to `argparse` is `noting to do - no schemas or objects given`.
- `fail(message)` delegates to `self.parser.error(message)`, so CLI usage failures use `argparse.ArgumentParser.error(...)` semantics.
- `print_output()` writes `self.builder.to_json(indent=self.args.indent)` to stdout.

### Component: Input source preparation

Schema inputs come from repeatable `-s` / `--schema` file arguments and are decoded into calls to `SchemaBuilder.add_schema(...)`. Positional object arguments are treated as file paths opened for reading and are decoded into calls to `SchemaBuilder.add_object(...)`; positional object parsing uses the remaining command-line arguments as object file names.

If no positional object files are supplied and `sys.stdin.isatty()` is false, stdin is appended to the object input list before `run()` checks whether there is anything to do. Therefore an empty non-interactive stdin stream is still a valid input source: no documents are added, and the CLI prints the builder’s base schema rather than raising the no-input error.

Each parsed file object from schema or object arguments is processed once and then closed. The same multi-document splitting rules apply to both schema files and object files/stdin.

### Component: Delimiter and auto-detection contract

The `-d` / `--delimiter DELIM` option controls how a stream is split before JSON decoding:

- The aliases `newline`, `tab`, and `space` are normalized to `"\n"`, `"\t"`, and `" "` respectively.
- Any other non-empty delimiter string is used literally with string-split behavior.
- If the delimiter option is omitted (`None`) or explicitly supplied as the empty string (`''`), the CLI uses auto-detection mode instead of treating the empty string as a character delimiter.

After splitting, whitespace-only pieces are discarded and retained fragments are stripped before decoding. An empty payload after stripping therefore produces zero fragments and no `json.loads(...)` calls.

Auto-detection is intentionally narrow: it recognizes boundaries between adjacent top-level JSON objects only where a closing `}` is followed by optional whitespace and then an opening `{`. The boundary split must preserve the braces so each returned fragment remains valid JSON. This supports streams such as `{"hi":"there"}{"hi":5}` and `{"hi":"there"} \n\t{"hi":5}`. It is not a general parser for adjacent arrays, scalars, or mixed top-level JSON values unless an explicit delimiter is used.

### Component: Decoding and failure behavior

For every non-empty fragment, the CLI calls `json.loads(fragment)` and passes the decoded value to either `builder.add_schema` or `builder.add_object`, depending on the input source. Invalid JSON fragments are not recovered from or wrapped in a custom CLI exception; the exception raised by `json.loads` propagates according to the active Python runtime.

Observable output examples for multi-document object input include:
- newline-delimited stdin with `-d newline`, e.g. `{"hi":"there"}\n{"hi":5}`, merges both objects into one schema;
- auto-detected stdin with `-d ''`, e.g. `{"hi":"there"}{"hi":5}`, behaves the same as two separate object inputs;
- empty stdin produces the base schema containing only the configured `"$schema"` value under the default CLI settings.

## Legacy compatibility surface

GenSON retains the deprecated `Schema`/`to_dict()` surface for older integrations while routing all schema generation through the current `SchemaBuilder` behavior. The compatibility contract is mainly about public imports, warning categories/messages, and the legacy default of omitting `"$schema"` from serialized output.

### Component: Public legacy entry point

#### Class: `genson.schema.builder.Schema`

**Import Path**: primary public form: `from genson import Schema`

**Additional supported import**: `from genson.schema.builder import Schema`

**Signature:**
```python
class Schema(SchemaBuilder):
    def __init__(self): ...
    def to_dict(self, recurse: object = 'DEPRECATED') -> dict: ...
```

`Schema` is a real subclass of `SchemaBuilder`, not a separate wrapper object. After construction it is a normal usable builder: inherited `add_object(...)`, `add_schema(...)`, `to_schema()`, `to_json(...)`, length/truthiness, and equality behavior remain the same as `SchemaBuilder` unless affected by the legacy constructor defaults below.

**Constructor behavior:**
- `Schema()` takes no arguments.
- Construction emits `PendingDeprecationWarning` with exactly this message:
  `genson.Schema is deprecated in v1.0, and it may be removed in future versions. Use genson.SchemaBuilderinstead.`
- The instance is initialized with `schema_uri=SchemaBuilder.NULL_URI`. Observable effect: normal serialization through `to_schema()`, `to_json(...)`, and `to_dict(...)` omits the top-level `"$schema"` keyword by default.

### Component: Deprecated dictionary-style export

#### Method: `genson.schema.builder.Schema.to_dict`

**Signature:**
```python
def to_dict(self, recurse='DEPRECATED') -> dict: ...
```

**Parameters:**
- `recurse`: accepted only for legacy compatibility. It is compared by value to the literal string `'DEPRECATED'`; any other value triggers the extra warning described below. It has no effect on the returned schema.

**Returns:**
- The same Python `dict` that `self.to_schema()` would return at that moment.

**Warnings:**
- Every call emits `PendingDeprecationWarning` with exactly this message:
  `#to_dict is deprecated in v1.0, and it may be removed in future versions. Use #to_schema instead.`
- If `recurse != 'DEPRECATED'`, the call still emits the normal `PendingDeprecationWarning` above and additionally emits `DeprecationWarning` with exactly this message:
  `the `recurse` option for #to_dict does nothing in v1.0`

**Behavior notes:**
- `genson.schema.builder.Schema.to_dict` is only an alias for the current schema serialization path; it must not apply separate recursive conversion or post-processing.
- Because `Schema` inherits the builder implementation, objects and seed schemas added before `to_dict()` are handled exactly as they are for `to_schema()`.

### Component: Migration guidance

Prefer `SchemaBuilder` for new code and call `to_schema()` instead of `to_dict()`. When replacing `Schema()` with `SchemaBuilder()`, account for the default `$schema` difference: `Schema()` omits `"$schema"` by default, while a default `SchemaBuilder()` emits the builder default URI unless configured otherwise.

Implement the Python repository from scratch in `/workspace/copybook` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`copybook` is a small Python library for turning COBOL/VSAM copybook definitions into a navigable record-layout model. Its main job is to parse copybook text, rebuild the hierarchical field structure, and calculate fixed-width offsets so the same definition can be used to interpret raw record lines in Python.

The primary interface is a Python API: `parse_file()` and `parse_string()` return a root `FieldGroup` object representing the copybook tree. From there, callers can traverse nested groups, flatten the layout into a record-order list, inspect field metadata such as names, levels, lengths, repeats, and redefine targets, and parse sliced field values into Python strings, integers, or floats based on the declared PIC clauses.

Major workflows in the library include:
- **Copybook parsing**: tokenizing copybook statements into `Field` and `FieldGroup` objects, including groups, elementary PIC fields, `OCCURS`, `REDEFINES`, `VALUE`, and 88-level named values.
- **Layout normalization**: expanding repeated items from `OCCURS`, assigning unique suffixed names where needed, and computing start positions and total lengths across the tree.
- **Fixed-width record decoding**: using each field's calculated offset and width to slice a raw line and convert it according to character, integer, or decimal PIC definitions.
- **Structure inspection**: flattening or pretty-printing the parsed tree for exploratory use, debugging, or downstream integration.

In practice, `copybook` is best understood as a parsing and layout-description library for legacy fixed-width data pipelines: it bridges copybook source files and Python code that needs to read records according to those definitions.

## Copybook parsing entry points

This ability is the public workflow for parsing COBOL/VSAM copybook definitions from either an in-memory string or a file path, then returning a `FieldGroup` tree suitable for traversal, layout inspection, and fixed-width record decoding.

### Component: Public parse APIs

#### Function: `copybook.copybook.parse_string`

**Import Path**: canonical public form is `import copybook` then `copybook.parse_string(...)`; the implementation-module form `from copybook.copybook import parse_string` is also supported. After `import copybook`, `copybook.copybook.parse_string` is the same entry-point implementation.

**Signature:**
```python
def parse_string(
    contents: str,
    normalize_occurs=True,
    normalize_duplicate_field_names=True,
    calculate_positions=True,
) -> FieldGroup: ...
```

**Parameters:**
- `contents` (`str`): copybook source text.
- `normalize_occurs` (`bool`, default `True`): controls whether repeated `OCCURS` items are normalized when position calculation is disabled.
- `normalize_duplicate_field_names` (`bool`, default `True`): accepted for API compatibility; it does not change observable parsing behavior in this version.
- `calculate_positions` (`bool`, default `True`): when true, layout positions are calculated before returning.

**Returns:** a root `FieldGroup` object, not a raw pyparsing result. The root exposes at least `.children`, `.start_pos`, `.flatten()`, and `.get_total_length()`. Descendants are `FieldGroup` or `Field` instances. With default arguments, `OCCURS` entries are expanded into separate suffixed nodes and all returned nodes have usable `start_pos` offsets.

**Raises:** parsing failures primarily propagate `pyparsing.ParseException`. Post-processing can also raise ordinary Python exceptions for unsupported flag combinations or malformed parse results; for example, in this version `calculate_positions=False` with the default `normalize_occurs=True` can raise `AttributeError`, so callers that want an unpositioned, unnormalized tree should pass both `calculate_positions=False` and `normalize_occurs=False`.

#### Function: `parse_file`

**Import Path**: canonical public form is `import copybook` then `copybook.parse_file(...)`; the implementation-module form `from copybook.copybook import parse_file` is also supported.

**Signature:**
```python
def parse_file(
    filename: str,
    normalize_occurs=True,
    normalize_duplicate_field_names=True,
    calculate_positions=True,
) -> FieldGroup: ...
```

**Behavior:** `parse_file` reads and parses the copybook from `filename` using the same grammar, defaults, post-parse tree construction, return type, and failure behavior as `parse_string`. It differs only in taking a file path instead of source text.

### Component: Shared parsing behavior and returned tree

Both entry points perform strict full-input parsing (`parseAll=True`). The grammar tolerates introductory non-copybook text before the first level-`01` item and recognizes the repository’s supported copybook constructs, including group rows, elementary `PIC` fields, `OCCURS`, `REDEFINES`, ordinary `VALUE` clauses, and trailing 88-level condition names.

After parsing, the flat sequence of parsed items is converted into a nested tree by level number. The first parsed item becomes the returned root; children are attached while their level numbers are greater than the current parent level. If multiple same-level top-level records are present, only the first one forms the returned root tree.

Default precedence is important: `calculate_positions=True` dominates normal post-processing and returns a ready-to-use layout with repeat expansion and offsets already computed. If position calculation is disabled, offsets remain at their initial values unless the caller later invokes layout calculation on the returned root.

## Copybook grammar support

This ability defines the copybook source syntax accepted by the public parsing workflow. Grammar support is observable through `copybook.parse_string(...)` and `copybook.parse_file(...)`: supported rows become `FieldGroup` and `Field` objects that are later assembled into the hierarchical tree.

### Component: Publicly observable grammar entry points

**Import Path:** `import copybook` (canonical package-root usage); also available as `from copybook.copybook import parse_string, parse_file`.

**Signatures:**
```python
def parse_string(contents: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
def parse_file(filename: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
```

**Grammar contract:**
- Both entry points parse the complete input and propagate `pyparsing.ParseException` for malformed or unsupported syntax.
- Keywords are matched in uppercase as implemented: `PIC`, `REDEFINES`, `OCCURS`, `TIMES`, `VALUE`, `SIGN`, `LEADING`, `TRAILING`, `SEPARATE`, and `COMP-3`. Mixed- or lowercase keyword variants are not part of the supported grammar.
- The parser ignores leading material only until it finds a column-sensitive first record line: line start, six spaces, then either a space or `*`, optional whitespace, then level `01`. This permits COBOL-like header text before the first accepted `01` declaration, including a column-7 `*` before `01`.
- After the copybook body, additional ignored rows must be period-terminated and begin with alphabetic text; trailing legacy EOF characters `"\x1a"` are also tolerated.
- The grammar initially produces a flat sequence of `FieldGroup`/`Field` objects; parent-child hierarchy is reconstructed during post-processing from level numbers.

### Component: Accepted item declarations

Group declarations are level-numbered items without a `PIC` clause:

```text
<level> <name> [REDEFINES <target>] [OCCURS <n> [TIMES]].
```

Elementary declarations are level-numbered items with a `PIC` clause:

```text
<level> <name> [REDEFINES <target>] [OCCURS <n> [TIMES]] PIC <picture> [VALUE <text>].
```

Rules and effects:
- Item names for groups and fields may contain letters, digits, hyphen, and underscore.
- `REDEFINES` targets may contain letters, digits, and hyphen.
- `OCCURS` stores the repeat count as an integer; `TIMES` is optional.
- Ordinary field-level `VALUE ...` clauses are accepted syntactically and consumed through the terminating period, but they do not populate a dedicated field attribute and do not affect datatype, length, precision, offsets, or layout.
- Only the documented declaration shapes are supported. Other copybook constructs should fail rather than being silently accepted.

### Component: Accepted `PIC` forms

Character pictures support:
- counted notation such as `PIC X(2).` and `PIC X(005).`; leading zeroes in the count are accepted and converted to the corresponding integer length;
- repeated `X` notation such as `PIC XX.`.

Numeric pictures support:
- integer digit counts such as `9(3)` and repeated digits such as `9999`;
- implied decimals with `V`, including `9(13)V9(3)`, `9(2)V99`, and precision-only forms such as `V9(3)` where the integer length is `0` and precision is positive;
- explicit decimal-point notation such as `9(13).9(3)`, `9(4).99`, and signed variants;
- leading sign markers `S`, `+`, or `-` before the first `9`;
- separate sign clauses `SIGN TRAILING SEPARATE` and `SIGN LEADING SEPARATE`; normal whitespace handling allows this clause to appear on the following indented physical line after the `PIC` clause;
- optional `COMP-3`, which marks the resulting numeric field as compressed metadata.

Successful numeric parsing must provide enough information for the resulting `Field` to expose `datatype` as `"int"` when precision is zero or `"decimal"` when precision is positive, plus the appropriate `length`, `precision`, `signed`, `signed_trailing`, `explicit_decimal`, and `compressed` attributes used by later layout and value parsing.

### Component: 88-level condition names

An 88-level declaration is accepted only immediately after an elementary field’s terminating period; it is attached to that preceding field and is not emitted as a standalone tree node.

Supported shape:
```text
88 <condition-name> VALUE <text>.
```

Condition names may contain letters, digits, and hyphen. The value text is preserved as the raw text up to the period. For character fields, attached condition names are exposed on the resulting `Field.list_of_values` dictionary as `{condition_name: raw_value_text}`. Fields without attached 88-level declarations expose an empty dictionary.

### Component: Resulting object-level effects

A recognized group row becomes a `FieldGroup` carrying at least `level`, `name`, `redefine_target`, `repeat`, and an initially empty `children` list. A recognized elementary row becomes a `Field` carrying `level`, `name`, `redefine_target`, `repeat`, PIC-derived datatype metadata, and optional `list_of_values`. The public parse functions return the post-processed root `FieldGroup`; unsupported syntax or invalid PIC descriptors surface as `pyparsing.ParseException` rather than partial results.

## Numeric and character PIC modeling

This ability converts supported COBOL `PIC` clauses into elementary `Field` metadata: character width, numeric digit counts, decimal precision, sign flags, compression metadata, and the fixed-width length used by layout and record parsing.

### Component: Public `Field` model

**Import Paths:** `from copybook import Field` / `import copybook` then `copybook.Field`; module form `from copybook.field import Field` is also supported.

#### Class: `Field`

**Signature:**
```python
class Field(AbstractField):
    def __init__(self, s, lok, toks): ...
    def get_total_length(self) -> int: ...
    def parse(self, input: str): ...
```

`Field.__init__` is compatible with pyparsing parse-action calls and with direct construction using a dict-like `toks` object. `toks` must contain `"level"` and `"name"`, may contain `"occurs"`, `"redefine_target"`, and `"values"`, and must contain either `"type_numeric"` or `"type_string"`.

Common initialization state:
- inherits `level=int(toks["level"])`, `name=toks["name"]`, `start_pos=0`, and initial `length=0` from the base field model;
- stores the original token object as `self.toks`;
- initializes `list_of_values={}`, `redefine_target=toks.get("redefine_target")`, `repeat=int(toks.get("occurs", "1"))`, `precision=0`, `signed=False`, `compressed=False`, `signed_trailing=False`, and `explicit_decimal=False` before type-specific handling.

### Component: Accepted PIC forms and derived metadata

Character PICs support `X(n)` and repeated `X` notation such as `XX`. Leading zeroes in the width are accepted, so `PIC X(005)` produces a string field with `length == 5`. Character fields set `datatype == "str"`; attached 88-level values, when present in `toks["values"]`, are copied into `list_of_values` as `{name: value}`.

Numeric PICs support integer digits (`9(3)`, `9999`), implied decimals (`9(13)V9(3)`, `V9(3)`, `9(2)V99`), explicit decimals (`9(13).9(3)`, `9(4).99`), leading sign markers (`S`, `+`, `-`), `SIGN LEADING SEPARATE`, `SIGN TRAILING SEPARATE`, and accepted `COMP-3` syntax. The numeric descriptor uses `length` for integer digits and `precision` for fractional digits; missing values default to zero. `PIC V9(3)` is valid and yields `length == 0`, `precision == 3`, and `datatype == "decimal"`.

Numeric fields set:
- `datatype == "int"` when `precision == 0`, otherwise `"decimal"`;
- `signed=True` when the numeric descriptor has `signed`;
- `explicit_decimal=True` only when precision is present and the descriptor has `explicit_decimal`;
- `compressed=True` when the numeric descriptor has `comp3`.

`COMP-3`/`compressed` is metadata only in this version: it does not change storage length and `parse()` does not decode packed decimal bytes. `signed_trailing` becomes true only when the numeric field is signed and the outer field token object has a top-level `trailing` entry; there is no separate public `leading` boolean.

**Raises:** `pyparsing.ParseException` with message `can't parse PIC for {toks}` when a numeric descriptor resolves to both `length == 0` and `precision == 0`; `pyparsing.ParseException` with message `unknown data type: {toks}` when neither numeric nor string descriptor is present.

### Component: Storage width and value parsing

#### `Field.get_total_length()`

Returns the fixed-width character count:
```python
(1 if self.signed else 0) + (1 if self.explicit_decimal else 0) + self.length + self.precision
```

The sign increment applies to every recognized signed form, including `S`, `+`, `-`, and separate-sign clauses. Explicit decimal notation adds one character for the literal dot; implied decimal `V` does not. Examples: signed `length=2`, `precision=2` is `5`; the same with `explicit_decimal=True` is `6`; unsigned implied `length=2`, `precision=2` is `4`; `PIC 9(4).99` is `7`; `PIC +9(4).99` and `PIC -9(4).99` are `8`; `PIC X(2)` is `2`.

#### `Field.parse(input: str)`

Returns values according to `datatype`:
- `"str"`: returns `input` unchanged.
- `"int"`: returns `int(input)`.
- `"decimal"`: returns `float(f"{input[0:self.length]}.{input[-self.precision:]}")`.

Parsing is deliberately metadata-driven and minimal: it does not trim whitespace, normalize leading or trailing signs, strip an explicit decimal point already present in the slice, or apply `COMP-3` decoding. The public parse workflow (`copybook.parse_string` / `copybook.parse_file`) creates these `Field` objects so the same metadata is available for layout calculation and fixed-width extraction.

## Hierarchical field tree construction

This ability rebuilds the parser’s ordered, flat copybook statements into the nested `FieldGroup` tree returned by the public parse workflow. The hierarchy is determined by COBOL level numbers, while traversal keeps the original declaration order and exposes both group and elementary field nodes.

### Component: Public tree surface

#### Class: `FieldGroup`

**Import Path**: primary public forms are `from copybook import FieldGroup` and `import copybook` with access as `copybook.FieldGroup`. The implementation class is also available as `from copybook.field_group import FieldGroup`.

**Signature:**
```python
class FieldGroup(AbstractField):
    def __init__(self, s, lok, toks): ...
    def flatten(self): ...
    def get_child_by_name(self, name: str): ...
    def get_total_length(self) -> int: ...
    def calculate_positions(self, start_pos=0): ...
```

**Constructor token schema:**
`FieldGroup` is constructed with pyparsing parse-action style arguments, but `s` and `lok` are not part of the public data contract. `toks` must be dict-like and provide:
- `"level"`: string or integer convertible to `int`; stored as `self.level`.
- `"name"`: group name; stored as `self.name`.
- optional `"redefine_target"`: stored as `self.redefine_target`, defaulting to `None` when absent.
- optional `"occurs"`: string or integer convertible to `int`; stored as `self.repeat`, defaulting to `1` when absent.

Every new group starts with `children == []`, `start_pos == 0`, and base `length == 0`.

**Children contract:**
`children` is an ordered mutable list. It may contain nested `FieldGroup` objects and elementary `Field` objects, and tree reconstruction must preserve source sibling order. The package-level `Field` type is available as `from copybook import Field` and `copybook.Field`; flattened trees use this exact public type for leaf nodes.

### Component: Level-number hierarchy rules

Public parsing via `copybook.parse_string(...)` and `copybook.parse_file(...)` returns a root `FieldGroup`. During post-processing, the flat parser output is nested according to these observable rules:
- The first parsed `01` item becomes the root group returned to the caller.
- A following item whose level is greater than the current group’s level becomes a descendant of that group.
- When an item’s level is less than or equal to the current group’s level, it is treated as a sibling of that group or of an ancestor, not as a child.
- For each item, the effective parent is the nearest preceding item with a lower level number.
- Group rows become `FieldGroup` nodes; PIC rows remain `Field` leaves. Leaves are not wrapped in groups or omitted.

This tree construction happens before downstream position calculation and `OCCURS` expansion. With the default parse settings, `calculate_positions()` is also run before the root is returned, but the hierarchy itself is independent of offset assignment.

### Component: Traversal and lookup behavior

#### `FieldGroup.flatten()`

**Signature:**
```python
def flatten(self): ...
```

Returns a new list in preorder: the group itself first, then each child in `children` order. Nested groups are expanded inline before later siblings, and elementary `Field` children are appended at their encountered position. The returned list includes both groups and fields. `flatten()` is a traversal helper only; it does not calculate positions, normalize repeats, or otherwise mutate the tree.

#### `FieldGroup.get_child_by_name(name: str)`

**Signature:**
```python
def get_child_by_name(self, name: str): ...
```

Returns the first direct child whose `.name` equals `name`, or `None` if no direct child matches. The lookup is non-recursive.

#### `FieldGroup.get_total_length()`

**Signature:**
```python
def get_total_length(self) -> int: ...
```

Returns the sum of `get_total_length()` for direct children whose `redefine_target is None`. Redefining children overlay existing storage and do not add to the group total. An empty group returns `0`.

### Component: Shared node state used by the hierarchy

`FieldGroup` and `Field` share the exposed node attributes `level`, `name`, and `start_pos`. `level` drives hierarchy reconstruction; `name` is used for traversal and direct-child lookup; `start_pos` is initialized to `0` and later populated by layout calculation. Supporting base-class machinery only needs to preserve these shared attributes and allow repeated nodes to be renamed consistently when later normalization duplicates subtrees.

## Occurs normalization

Occurs normalization converts `OCCURS` declarations from a single repeated copybook item into separate addressable field or group objects. The normal user-visible result is a parsed tree whose flattened layout contains one object per occurrence, with distinct names and sequential fixed-width offsets.

### Component: Public parse surface

**Import Path**: `import copybook` (canonical package API: `copybook.parse_string`, `copybook.parse_file`, `copybook.Field`, `copybook.FieldGroup`)

Secondary module imports are also available for the parse functions: `from copybook.copybook import parse_string, parse_file`.

```python
def parse_string(
    contents: str,
    normalize_occurs=True,
    normalize_duplicate_field_names=True,
    calculate_positions=True
) -> FieldGroup: ...

def parse_file(
    filename: str,
    normalize_occurs=True,
    normalize_duplicate_field_names=True,
    calculate_positions=True
) -> FieldGroup: ...
```

With default arguments, both entry points parse the copybook, build a root `copybook.FieldGroup`, and calculate positions. Position calculation is the usual activation point for OCCURS expansion, so `copybook.parse_string(...).flatten()` normally returns expanded repeated items immediately.

Parameter behavior relevant to OCCURS:
- `calculate_positions=True` takes precedence: the returned tree has repeated items expanded and `start_pos` assigned.
- `calculate_positions=False` and `normalize_occurs=False` returns the immediate parsed tree without standalone expansion; repeated items still carry their `repeat` count, and a later call to `calculate_positions()` will expand them.
- In the current codebase, the standalone branch `calculate_positions=False, normalize_occurs=True` attempts to call a differently named normalization method than the one implemented on `FieldGroup`, so that branch raises `AttributeError` instead of returning a normalized tree. Treat default position calculation as the supported OCCURS workflow.
- `normalize_duplicate_field_names` is accepted but does not affect OCCURS behavior.

### Component: Repeated node metadata and expansion

**Import Path**: `import copybook` with `copybook.FieldGroup` and `copybook.Field`

`Field` and `FieldGroup` instances both expose `repeat`, derived from an `OCCURS` clause and defaulting to `1` when no clause is present. Repeated elementary fields and repeated groups participate in the same normalization rule.

Relevant `FieldGroup` methods:

```python
def calculate_positions(self, start_pos=0): ...
def flatten(self): ...
```

`FieldGroup.calculate_positions(start_pos=0)` mutates the existing tree before assigning offsets. It expands repeated direct children of each group during layout calculation; because position calculation recurses into nested groups, repeated items anywhere in the tree are expanded by the time calculation finishes.

Observable expansion contract:
- Expansion mutates the owning `FieldGroup.children` list in place by inserting duplicated siblings immediately after the original repeated child.
- The first occurrence keeps the original object name with no suffix.
- Later occurrences are named by appending numeric suffixes: `<original>_2`, `<original>_3`, and so on through the declared repeat count.
- For a repeated `FieldGroup`, the same suffix is applied recursively to every descendant in that cloned occurrence. For example, cloning group `test_inner` as `test_inner_2` also yields child names such as `inner_field1_2` and `inner_field2_2`.
- Flattened order preserves declaration position: original occurrence first, then suffixed occurrences in increasing numeric order, before moving on to following siblings.
- Normalization is not a pure or idempotent operation; it changes `children` in place, and repeated explicit normalization/position-calculation calls are not guaranteed to leave the tree unchanged.

### Component: Layout and flattened access after OCCURS

After normalization, each occurrence consumes its own fixed-width span. `FieldGroup.flatten()` returns a preorder list containing the root/group objects and field objects, so expanded occurrences are visible as separate `copybook.Field` or `copybook.FieldGroup` instances.

For repeated elementary fields, each occurrence has its own `start_pos`. A layout with a 10-byte field followed by `ROW-EFFECTIVE-DT OCCURS 3 TIMES PIC 9(8)` produces flattened offsets `[0, 0, 10, 18, 26]` for root, preceding field, and the three occurrences; the root total length is `10 + 8 * 3`.

For repeated groups, the group clone and its descendants are positioned as a full repeated span. A group occurring twice with two 2-byte children occupies two 4-byte spans: group starts `[0, 4]`, original child starts `[0, 2]`, and cloned child starts `[4, 6]`.

OCCURS expansion is independent of field type: fixed-width size still comes from each `Field.get_total_length()` or child group total, while the normalization layer only creates the additional addressable occurrences and their suffixed names.

## Redefines-aware layout calculation

This ability assigns fixed-width `start_pos` offsets and occupied lengths for a parsed copybook tree while honoring COBOL `REDEFINES`: redefining items overlay an existing sibling's offset and do not add to the enclosing record width.

### Component: Public layout surface

**Import Paths:**
- Primary package API: `import copybook` with `copybook.parse_string`, `copybook.parse_file`, `copybook.FieldGroup`, and `copybook.Field`
- Direct package exports: `from copybook import FieldGroup, Field`
- Implementation modules also expose `from copybook.field_group import FieldGroup` and `from copybook.field import Field`

#### Class: `FieldGroup`

```python
class FieldGroup(AbstractField):
    def __init__(self, s, lok, toks): ...
    def calculate_positions(self, start_pos=0) -> None: ...
    def get_total_length(self) -> int: ...
    def get_child_by_name(self, name: str): ...
```

`FieldGroup` can be constructed directly with pyparsing-style arguments `(s, lok, toks)`. For this layout ability, `toks` must provide string-like `"level"` and `"name"`; optional `"redefine_target"` is copied to `redefine_target`, optional `"occurs"` is converted to integer `repeat`, and `children` starts as an empty mutable list. Group and field nodes expose `start_pos`, initialized to `0` before calculation.

##### `calculate_positions(start_pos=0) -> None`

Mutates the existing group and descendants in place and returns `None`. It normalizes repeated direct children before assigning positions, then sets the current group's own `start_pos` to the supplied offset.

Positioning proceeds over direct children in their stored order:
- A normal leaf field receives the current offset, then the current offset advances by `child.get_total_length()`.
- A normal child `FieldGroup` has positions calculated recursively from the current offset; the group node itself also ends with that same `start_pos`. The current offset then advances by the child group's `get_total_length()`.
- A redefining child is any child with `redefine_target is not None`. Its target is matched by exact `.name` among direct siblings under the same parent. The redefining child receives the target sibling's `start_pos`; if it is a group, its descendants are positioned recursively from that target offset. The current offset is not advanced for a redefining child.

Only same-parent sibling redefinition is supported by this model; unresolved or not-yet-available `redefine_target` names are unsupported input and will fail during position calculation when the missing target is dereferenced.

Observable layout examples:
- A 5-byte field followed by a 10-byte field and a 10-byte field redefining the second field flattens with offsets `[0, 0, 5, 5]` for root, first field, original field, redefining field; the root occupied length is `15`.
- Empty groups occupy zero bytes. A group redefining an empty sibling shares that sibling's offset and does not affect the following non-redefined sibling's position.

##### `get_total_length() -> int`

Returns the occupied width of the group as the sum of `get_total_length()` for direct children whose `redefine_target is None`. Redefining children are excluded entirely, so overlays do not enlarge the record layout. An empty group returns `0`.

##### `get_child_by_name(name: str)`

Returns the first direct child whose `.name` exactly equals `name`; returns `None` if no direct child matches. The lookup is not recursive and is the same sibling-scope rule used for `REDEFINES` resolution.

### Component: Elementary widths consumed by layout

#### Class: `Field`

```python
class Field(AbstractField):
    def __init__(self, s, lok, toks): ...
    def get_total_length(self): ...
```

`Field` also accepts direct pyparsing-style construction as `Field(s, lok, toks)`. For layout, `toks` must include `"level"`, `"name"`, and either numeric or string type metadata; optional `"redefine_target"` and `"occurs"` are stored the same way as on `FieldGroup`.

`Field.get_total_length()` returns the fixed-width storage size used for offsets:

```python
(1 if self.signed else 0) + (1 if self.explicit_decimal else 0) + self.length + self.precision
```

Important width cases are: signed numeric length `2` precision `2` is `5`; the same with an explicit decimal point is `6`; unsigned implied decimal length `2` precision `2` is `4`; a string length `2` field is `2`; `PIC 9(4).99` occupies `7`; `PIC +9(4).99` and `PIC -9(4).99` occupy `8`.

### Component: Default activation through parsing

```python
def parse_string(contents: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
def parse_file(filename: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
```

The package-root functions `copybook.parse_string(...)` and `copybook.parse_file(...)` return a `FieldGroup` tree. With the default `calculate_positions=True`, the returned tree is already positioned: `start_pos` is populated for groups and fields, `OCCURS` items have been expanded before offset assignment, and `REDEFINES` overlays share their target sibling's offset without increasing total length. If position calculation is disabled, callers should not rely on final layout offsets being populated by the parse call.

## Field and group introspection

This ability defines the parsed object model used to inspect a copybook tree: `copybook.field.Field` is an elementary leaf with PIC-derived metadata, and `copybook.field_group.FieldGroup` is a container with ordered children, lookup, flattening, repeat expansion, offset assignment, and aggregate length calculation.

### Component: Public access paths and shared node state

Both direct classes are public through module imports and package re-exports:
- **Import Path**: `from copybook.field import Field`; `from copybook import Field`; `import copybook` then `copybook.Field` or `copybook.field.Field`
- **Import Path**: `from copybook.field_group import FieldGroup`; `from copybook import FieldGroup`; `import copybook` then `copybook.FieldGroup` or `copybook.field_group.FieldGroup`

Both constructors use the pyparsing parse-action shape `(s, lok, toks)` and must also work when called directly with a dict-like `toks`. Shared observable state inherited by both node types includes `level: int`, `name: str`, `start_pos: int = 0`, and `length: int = 0`.

### Component: `copybook.field.Field`

```python
class Field(AbstractField):
    def __init__(self, s, lok, toks): ...
    def get_total_length(self) -> int: ...
```

A `copybook.field.Field` requires `toks["level"]`, `toks["name"]`, and either `toks["type_numeric"]` or `toks["type_string"]`. It stores the original token object as `self.toks`. It also exposes `redefine_target = toks.get("redefine_target")`, `repeat = int(toks.get("occurs", "1"))`, and `list_of_values = {}`.

Before type-specific parsing, field defaults are `length = 0`, `precision = 0`, `signed = False`, `compressed = False`, `signed_trailing = False`, and `explicit_decimal = False`. Numeric descriptors set `datatype` to `"int"` when precision is zero and `"decimal"` when precision is positive; they populate `length`, `precision`, `signed`, `compressed`, and `explicit_decimal` from the descriptor. String descriptors set `datatype = "str"`, set `length`, and may populate `list_of_values` from parsed 88-level values as `{name: value}`.

**Raises**: `pyparsing.ParseException` with message prefix `unknown data type:` when neither supported descriptor is present; `pyparsing.ParseException` with message prefix `can't parse PIC for` when a numeric descriptor resolves to both zero length and zero precision.

#### Method: `copybook.field.Field.get_total_length`

Returns the fixed-width storage length as:
`length + precision + (1 if signed else 0) + (1 if explicit_decimal else 0)`. For example, a signed numeric field with `length=2` and `precision=2` has length `5`; the same field with `explicit_decimal=True` has length `6`; an unsigned implied decimal with those digit counts has length `4`; a string field of length `2` has length `2`. Value conversion via `Field.parse(...)` is part of the fixed-width extraction ability, not the focus of this section.

### Component: `copybook.field_group.FieldGroup`

```python
class FieldGroup(AbstractField):
    def __init__(self, s, lok, toks): ...
    def calculate_positions(self, start_pos=0) -> None: ...
    def _normalize_reoccurs(self) -> None: ...
    def flatten(self) -> list: ...
    def get_child_by_name(self, name: str): ...
    def get_total_length(self) -> int: ...
```

A `copybook.field_group.FieldGroup` requires `toks["level"]` and `toks["name"]`; it accepts optional `redefine_target` and `occurs`. Construction sets `redefine_target = toks.get("redefine_target")`, `repeat = int(toks.get("occurs", "1"))`, and initializes `children` to a fresh empty list. Callers may append `Field` or nested `FieldGroup` instances to `children` for traversal and layout operations.

#### Method: `copybook.field_group.FieldGroup.get_child_by_name`

Uses exact Python string equality against direct children only and returns the first matching child in list order. It returns `None` when no direct child matches; it does not search recursively.

#### Method: `copybook.field_group.FieldGroup.flatten`

Returns a pre-order list beginning with the group itself, followed by descendants in child order. Nested groups are expanded recursively, and the result includes both `FieldGroup` and `Field` objects.

#### Method: `copybook.field_group.FieldGroup.get_total_length`

Returns the sum of `child.get_total_length()` for direct children whose `redefine_target is None`. Redefining children overlay existing storage and do not increase the total. Empty groups return `0`; a group containing a 2-byte string child and a 4-byte numeric child returns `6`.

#### Method: `copybook.field_group.FieldGroup._normalize_reoccurs`

Scans direct children for `repeat > 1` and expands each repeated child into additional sibling occurrences immediately after the original. The original keeps its name; clones are suffixed as `_<occurrence_number>` such as `_2`. Repeated groups bring renamed descendants as well, so a clone of `test_inner` may contain `inner_field1_2` and `inner_field2_2`. This operation is not documented as idempotent; repeated calls may add further copies because occurrence metadata is not reset.

#### Method: `copybook.field_group.FieldGroup.calculate_positions`

Normalizes repeats, sets the group’s own `start_pos` to the supplied `start_pos` defaulting to `0`, then assigns offsets through `children` in order. Ordinary field and group children receive the current offset as their own `start_pos`; group children also calculate positions for their descendants from that offset. The running offset advances by each non-redefining child’s total length. A redefining child resolves `redefine_target` with `copybook.field_group.FieldGroup.get_child_by_name`, reuses that target sibling’s `start_pos`, and does not advance the running offset. Redefine targets are expected to refer to an existing direct sibling; unresolved targets are not handled as a graceful lookup result.

After calculation, repeated groups occupy sequential spans, e.g. two 4-byte occurrences start at `0` and `4`, with their children positioned relative to those group starts.

## Fixed-width value extraction

Fixed-width value extraction is the supported record-reading workflow after a copybook has been parsed into a positioned `FieldGroup` tree: traverse the flattened layout, slice each elementary `Field` from a raw line using its offset and width, and convert the slice with the field's PIC-derived parser.

### Component: Public extraction access

**Import Paths:**
- `import copybook` then use `copybook.parse_string`, `copybook.parse_file`, `copybook.FieldGroup`, and `copybook.Field`
- `from copybook import FieldGroup, Field`

#### Parse entry points used for extraction

```python
def parse_string(contents: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
def parse_file(filename: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
```

The default `calculate_positions=True` is the key extraction-ready invariant: returned trees already have `start_pos` values assigned and `OCCURS` items expanded. If position calculation is disabled, callers must calculate positions before relying on offsets. Position calculation mutates the tree and performs repeat expansion; avoid treating repeated calls on a tree with `OCCURS` as a no-op.

### Component: Layout traversal with `FieldGroup`

**Import Path:** `from copybook import FieldGroup` or `copybook.FieldGroup`

```python
class FieldGroup(AbstractField):
    def flatten(self): ...
    def calculate_positions(self, start_pos=0): ...
    def get_total_length(self) -> int: ...
    def get_child_by_name(self, name: str): ...
```

`FieldGroup.flatten()` returns a preorder list containing the root group itself, any nested `FieldGroup` objects, and elementary `Field` objects. It is not a leaf-only list, so extraction loops must skip non-`Field` entries, for example by checking `type(item) == copybook.Field` or an equivalent exact class check.

`FieldGroup.get_total_length()` reports the occupied record width for non-`REDEFINES` children. `FieldGroup.get_child_by_name(name)` returns the first direct child with the requested `.name`, or `None`.

### Component: Elementary field slicing and conversion

**Import Path:** `from copybook import Field` or `copybook.Field`

```python
class Field(AbstractField):
    def get_total_length(self): ...
    def parse(self, input: str): ...
```

Extraction-relevant `Field` attributes are available directly: `name`, `start_pos`, `datatype`, `length`, `precision`, `signed`, and `explicit_decimal`.

#### `Field.get_total_length()`

Returns the number of characters to slice for the field:

```text
(1 if signed else 0) + (1 if explicit_decimal else 0) + length + precision
```

For example, an unsigned implied decimal with `length=2` and `precision=2` occupies `4`; the same decimal with a sign occupies `5`; adding an explicit decimal point occupies one more character; a string field occupies its character `length`.

#### `Field.parse(input: str)`

`input` is the caller-provided raw substring, commonly:

```python
line[field.start_pos:field.start_pos + field.get_total_length()]
```

Conversion is deliberately simple:
- `datatype == "str"`: return `input` unchanged.
- `datatype == "int"`: return `int(input)`.
- `datatype == "decimal"`: return `float(input[0:self.length] + "." + input[-self.precision:])`.

`parse()` does not trim whitespace, pad short slices, validate exact width, relocate leading/trailing separate signs, or otherwise apply COBOL-aware sign handling. `explicit_decimal` affects slice width through `get_total_length()` but is ignored by decimal conversion; the decimal parser always uses the fixed `length`/`precision` slicing rule above. Invalid numeric substrings propagate the normal Python conversion exceptions, such as `ValueError` from `int()` or `float()`.

### Component: Supported extraction pattern

1. Parse with `copybook.parse_string(...)` or `copybook.parse_file(...)` using the default position calculation.
2. Iterate over `root.flatten()`.
3. For entries whose type is `copybook.Field`, slice the line with `field.start_pos` and `field.get_total_length()`.
4. Convert that substring with `field.parse(...)` and associate the result with `field.name` if a name-to-value mapping is needed.

The caller is responsible for supplying a raw line long enough for the calculated layout and for slicing the exact substring intended for each field.

## Named value enumeration

Named value enumeration preserves COBOL 88-level condition names by attaching them to the immediately preceding elementary `Field`, giving callers a symbolic name-to-declared-value mapping without changing the parsed record layout.

### Component: Public access through parsing

**Import Path**: `import copybook`

The package root re-exports the parse workflow and field class used for this ability:

```python
def copybook.parse_string(contents: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
def copybook.parse_file(filename: str, normalize_occurs=True, normalize_duplicate_field_names=True, calculate_positions=True) -> FieldGroup: ...
class copybook.Field(AbstractField): ...
```

`copybook.parse_string(...)` and `copybook.parse_file(...)` return the normal root `FieldGroup`. Any supported 88-level rows encountered while parsing are already absorbed into the owning `copybook.Field` instances in that tree. Consumers normally call `root.flatten()` or traverse `children`, then inspect each `Field.list_of_values` mapping.

A trailing condition-name declaration has the supported source shape `88 <condition-name> VALUE <declared-value>.` and belongs to the immediately preceding elementary field with a `PIC` clause. These declarations do **not** become standalone `Field` or `FieldGroup` objects, do not appear as separate entries from `flatten()`, and do not affect `start_pos`, `get_total_length()`, or layout calculation.

### Component: `Field.list_of_values`

**Import Path**: `from copybook import Field`

#### Class: `copybook.field.Field`

```python
class Field(AbstractField):
    def __init__(self, s, lok, toks): ...
    def __repr__(self): ...
```

Every `Field` instance initializes a public attribute:

- `list_of_values`: a `dict` mapping 88-level condition-name strings to the raw declared value text captured after the 88-level `VALUE` keyword and before the terminating period.

For string fields, trailing 88-level declarations populate this dictionary. Values are not converted to Python scalars and are not normalized as part of this feature; for example, a quoted copybook literal is stored as its captured text, including the quote characters. If no 88-level declarations are attached, `list_of_values` remains `{}`.

In this repository version, numeric `Field` construction still creates `list_of_values = {}`, but does not populate it from parsed 88-level rows. Treat enumeration storage as effectively supported on character/string PIC fields.

Because the carrier is a normal dictionary, duplicate condition names resolve according to normal dictionary assignment semantics: a later assignment for the same key replaces the earlier value.

### Component: Interaction with other value clauses and display

Ordinary field-level `VALUE` clauses on the elementary item itself are accepted by parsing but are ignored for named enumeration; they do not populate `list_of_values`. Only 88-level condition-name `VALUE` rows following the field populate the mapping.

`Field.__repr__()` includes the field’s usual type metadata and, when `list_of_values` is non-empty, includes additional lines showing each stored name/value pair in the form `  - {name}:{value}`. No stronger ordering guarantee is required beyond the field’s dictionary contents.

## Tree display utilities

Tree display utilities are the repository’s lightweight textual inspection layer for parsed copybook nodes: package-exported `Field` and `FieldGroup` objects define `repr(...)` output, and `_pprint_tree` is exported as a debug printer, with important limitations in this version.

### Component: Public display-related imports

**Import Path (primary public forms):**
```python
from copybook import Field, FieldGroup, _pprint_tree
import copybook  # access copybook.Field, copybook.FieldGroup, copybook._pprint_tree
```

`_pprint_tree` is also available from its defining module:
```python
from copybook.copybook import _pprint_tree
```

### Component: `Field` string representation

**Import Path:** `from copybook import Field`

**Relevant signature:**
```python
class Field(AbstractField):
    def __repr__(self) -> str: ...
```

`Field.__repr__()` returns a compact multi-line description of elementary-field PIC metadata. With no named 88-level values, the exact string format is:

```text
name: {self.name}
- type: {self.datatype}
- length: {self.length}
- precision {self.precision}
```

Important formatting details:
- There is no leading newline and no trailing newline in the base representation.
- The `precision` line intentionally has no colon: `- precision {value}`.
- The representation includes only `name`, `datatype`, `length`, and `precision`; it does not include `level`, `start_pos`, `repeat`, `redefine_target`, sign/compression flags, or child information.
- If `self.list_of_values` is non-empty, one line is appended for each mapping entry in normal dictionary iteration order:
  ```text
    - {key}:{value}
  ```
  These appended lines are preceded by `\n`; there is still no extra newline after the final appended value line.

### Component: `FieldGroup` string representation

**Import Path:** `from copybook import FieldGroup`

**Relevant signature:**
```python
class FieldGroup(AbstractField):
    def __repr__(self) -> str: ...
```

`FieldGroup.__repr__()` returns a group summary with an exact leading newline and trailing newline:

```text

name: {self.name}
- type: group
- redefines: {self.redefine_target}
```

Equivalently, the returned value is:

```python
"\nname: {name}\n- type: group\n- redefines: {redefine_target}\n"
```

The output includes only the group name, the literal type label `group`, and the current `redefine_target` value such as `None`. It does not list children and does not include `level`, `start_pos`, `repeat`, total length, or calculated layout data.

### Component: Exported `_pprint_tree` helper

**Import Path:** `from copybook import _pprint_tree`
**Additional Import Path:** `from copybook.copybook import _pprint_tree`

**Signature:**
```python
def _pprint_tree(root: FieldGroup, level=0): ...
```

**Behavior and side effects:**
- Builds indentation as two spaces multiplied by `level`.
- Prints the current node with `print(f"{indent}{root.title}")` and returns `None` if traversal completes.
- Recurses into children only when `type(root) == FieldGroup`; this is exact type equality, not a generic `isinstance` or “has children” check.
- Recursive calls increment `level` by `1`.

**Compatibility caveat:** normal parsed `Field` and `FieldGroup` nodes expose `name`, not `title`. Therefore calling `_pprint_tree(root)` on the ordinary tree returned by `parse_string(...)` or `parse_file(...)` raises `AttributeError` such as `'FieldGroup' object has no attribute 'title'` before printing that node. Preserve this observable behavior for repository compatibility rather than silently converting the helper to use `.name`.

### Component: Supporting fallback representation and practical inspection

The shared base field class provides a fallback representation equivalent to `name: {name}` for subclasses that do not override `__repr__`; the normal parsed `Field` and `FieldGroup` classes override it with the formats above.

For reliable tree inspection, use `root.flatten()` to obtain nodes in traversal order and then call `repr(...)` or print individual `Field` / `FieldGroup` objects. `flatten()` is the stable programmatic inspection path; `_pprint_tree` is only an exported debug helper with the `title`-attribute limitation described above.

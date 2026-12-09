Implement the Python repository from scratch in `/workspace/compact-json` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`compact-json` is a Python JSON formatter for producing output that stays compact without giving up readability. Instead of always expanding every object and array, it evaluates each container and chooses an inline, multiline-compact, or fully expanded layout based on nesting, line length, and formatting rules. The repository is primarily a library centered on the `Formatter` API, with a small command-line front end for formatting JSON files or stdin streams.

The main user workflow is to load JSON-compatible Python data, configure a `Formatter`, and call `serialize()` to generate styled JSON text. The formatter exposes controls for indentation, line endings, bracket and separator spacing, forced expansion depth, ASCII escaping, and optional East Asian width-aware string measurement. It also supports more presentation-oriented layouts such as table-like alignment for similar sibling lists or dictionaries, aligned property names in expanded objects, and numeric justification for columnar output. When input dictionaries contain non-string keys or duplicate keys after string coercion, the formatter emits runtime warnings so the resulting JSON remains explicit and well-formed.

Major interfaces and workflows include:
- **Python API**: `compact_json.Formatter` and `EolStyle` for embedding compact JSON rendering in applications and scripts.
- **Adaptive formatting engine**: recursive formatting that selects inline, compact multiline, expanded, and tabular layouts per container.
- **CLI formatter**: the `compact-json` command and `python -m compact_json`, which read one or more JSON inputs, apply formatter options from flags, and print formatted output.

## Formatter API

The formatter API is the library entry point for turning JSON-like Python values into compact, human-readable JSON text. Users create a `Formatter`, adjust its dataclass-style configuration fields as needed, and call the instance method `serialize()`; `EolStyle` is the companion enum for newline selection.

### Component: Public imports and package exports

**Import Path**: canonical/tested form is `from compact_json import Formatter, EolStyle`

Secondary supported form: `from compact_json.formatter import Formatter, EolStyle`

The package root `compact_json.__init__` must re-export both `Formatter` and `EolStyle` so the canonical import works. The implementation owner is `src.compact_json.formatter.Formatter`; this is not the preferred user import path, but the qualified name must remain recognizable for compatibility with documentation and introspection.

#### Enum: `EolStyle`

**Members:**
- `EolStyle.CRLF` with value `1`
- `EolStyle.LF` with value `2`

`Formatter.json_eol_style` defaults to `EolStyle.LF`. Multiline output uses `"\r\n"` for `CRLF` and `"\n"` for `LF`; inline-only output contains no newline except those encoded inside JSON strings by `json.dumps`.

### Component: `Formatter` public class

**Import Path**: `from compact_json import Formatter`

`Formatter` is a dataclass-style configuration object. Constructor arguments are the public formatting fields, all with defaults, and the same attributes may also be assigned on the instance before formatting.

**Signature:**
```python
@dataclass
class Formatter:
    json_eol_style: EolStyle = EolStyle.LF
    max_inline_length: int = 80
    max_inline_complexity: int = 2
    max_compact_list_complexity: int = 1
    nested_bracket_padding: bool = True
    simple_bracket_padding: bool = False
    colon_padding: bool = True
    comma_padding: bool = True
    always_expand_depth: int = -1
    indent_spaces: int = 4
    use_tab_to_indent: bool = False
    table_dict_minimum_similarity: int = 75
    table_list_minimum_similarity: int = 75
    align_expanded_property_names: bool = False
    dont_justify_numbers: bool = False
    prefix_string: str = ""
    ensure_ascii: bool = True
    east_asian_string_widths: bool = False
    multiline_compact_dict: bool = False
```

**Field notes:**
- `prefix_string` is string content, not a boolean flag. It is prepended before indentation on every physical output line.
- `ensure_ascii` is passed to JSON string/property-name encoding and defaults to `True`.
- Layout, whitespace, table alignment, and Unicode-width fields are part of the public `Formatter` configuration surface; their detailed layout effects are covered by the corresponding formatter behavior sections.
- Construction initializes derived formatting state used by serialization, including line-ending, indentation, comma/colon separator strings, and an indentation cache. `serialize()` refreshes the derived line-ending, indentation unit, and separator strings from the current public attributes at the start of each call.

### Component: `Formatter.serialize`

`src.compact_json.formatter.Formatter.serialize` is the required method on `Formatter`; there is no separate package-level `serialize` function in the public API.

**Signature:**
```python
def serialize(self, value) -> str: ...
```

**Parameters:**
- `value`: a JSON-compatible Python root value. Supported categories include `dict` and dict subclasses such as `OrderedDict`, `list`, `str`, `int`, `float`, `bool`, and `None`, recursively nested in containers.

**Returns:**
- `str`: the formatted JSON document text. The return value does **not** include a trailing newline.

**Raises:**
- Exceptions raised by `json.dumps` for unsupported scalar values are not caught or wrapped. In normal cases this means unsupported objects propagate `TypeError` from the standard library encoder.

**Notes (Logic & Behavior):**
- Each call formats the value using the formatter’s current attributes, after refreshing derived newline/indent/separator tokens.
- The returned string starts with `prefix_string` even for one-line output. In multiline output, every subsequent physical line also begins with `prefix_string` followed by that line’s indentation.
- Scalars are encoded with `json.dumps(value, ensure_ascii=self.ensure_ascii)`: booleans become `true`/`false`, `None` becomes `null`, strings use JSON quoting/escaping, and non-ASCII escaping follows `ensure_ascii`.
- Lists and dictionaries are formatted recursively and may be rendered inline or multiline according to the formatter configuration. Empty lists render as `[]`; empty dictionaries render as `{}`.

### Component: Dictionary key normalization at the API boundary

Dictionary keys are normalized during `Formatter.serialize()` before object properties are emitted:

- If a key is an `Enum`, its `.value` is used as the candidate JSON property name.
- If the candidate key is not a `str`, it is converted with `str(key)` and emits `RuntimeWarning` with the exact message `converting key value {key} to string` using the pre-conversion value after enum unwrapping.
- Property names are encoded with `json.dumps(normalized_key, ensure_ascii=self.ensure_ascii)`.
- If two keys normalize to the same final string, the later value replaces the earlier value and emits `RuntimeWarning` with the exact message `duplicate key value {key}`. The replacement keeps the earlier property position in output order rather than appending a new property at the end.
- Mapping iteration order is otherwise preserved.
- String-valued enum keys serialize without conversion warnings; enum values that are not strings follow the same warning and string-coercion rule as other non-string keys.

### Component: Minimal usage

```python
from compact_json import Formatter, EolStyle

formatter = Formatter(indent_spaces=2, max_inline_length=100)
formatter.json_eol_style = EolStyle.LF
text = formatter.serialize({"a": [1, 2, 3], "b": True})
```

This workflow—instantiate `Formatter`, configure public fields, then call `src.compact_json.formatter.Formatter.serialize`—is the core library API for compact JSON formatting.

## Adaptive container layout

`compact_json.Formatter` chooses a layout independently for each JSON list or dictionary during `serialize()`: a single-line inline form when possible, an optional compact multiline form that packs multiple children per line, and a fully expanded fallback when compact forms are disallowed by depth, complexity, or width.

### Component: Public surface for container layout

**Import Path**: `from compact_json import Formatter`

#### Class: `Formatter`

**Relevant signature:**
```python
@dataclass
class Formatter:
    max_inline_length: int = 80
    max_inline_complexity: int = 2
    max_compact_list_complexity: int = 1
    always_expand_depth: int = -1
    multiline_compact_dict: bool = False

    def serialize(self, value) -> str: ...
```

**Behavior:**
`serialize(value)` is the public entry point that applies these layout controls. It returns formatted JSON text with no trailing newline. Whitespace tokens used by the layouts—indentation, line ending, bracket padding, comma spacing, and colon spacing—come from the formatter’s whitespace settings.

### Component: Complexity, depth, and width rules

Container decisions use two separate measures:

- **Depth** is the container’s absolute nesting depth, with the root at depth `0` and child containers at `parent + 1`.
- **Complexity** is a bottom-up subtree metric, not absolute depth. Scalars and empty containers have complexity `0`; a non-empty list or dict has complexity `1 + max(child complexities)`.

`always_expand_depth` is checked per container using that container’s own depth. A container with `depth <= always_expand_depth` cannot use inline or compact multiline layout, but this does not automatically force all deeper descendants to expand unless their own depth also satisfies the rule. Therefore `-1` disables forced expansion, `0` affects only the root container, and `1` affects the root plus immediate child containers. Empty lists and dicts are an exception in practice: they always render as `[]` and `{}` and keep complexity `0`.

Width checks for inline and compact fitting are based on rendered container or segment content plus configured separators. They exclude leading indentation, per-line prefixes, and any parent dictionary property name before the child value.

### Component: Layout selection contract

For every non-empty list or dict, `Formatter.serialize()` applies this observable precedence:

1. **Try inline layout.** The container may be inline only when its own depth is not forced expanded, its complexity is at most `max_inline_complexity`, every child value has already been rendered inline, and the rendered one-line width is at most `max_inline_length`.
2. **Allow numeric/table row rewriting for eligible siblings.** After an inline attempt fails, eligible sibling rows may be rewritten into aligned inline/table-like rows before the parent chooses compact multiline or expanded layout. The table and numeric-alignment rules are defined by the tabular-alignment feature; for this ability, the important contract is that those rewritten rows still participate in the parent’s compact-vs-expanded decision.
3. **Try compact multiline layout.** Lists may use this when their depth is not forced expanded and their complexity is at most `max_compact_list_complexity`. Dictionaries use the same depth and complexity limit but only when `multiline_compact_dict` is `True`; otherwise, after inline/table handling, dictionaries fall back to expanded layout.
4. **Use expanded layout as the final fallback.** Expanded layout is always available for non-empty containers.

### Component: Serialized shape of each layout

#### Inline containers

Inline layout produces exactly one physical line for the whole container.

- Lists use `[` + items joined by the configured comma separator + `]`.
- Dicts use `{` + properties joined by the configured comma separator + `}`; each property is the JSON-encoded name, the configured colon separator, then the rendered value.
- Bracket padding is chosen by complexity: containers with complexity at least `2` use `nested_bracket_padding`; less complex inline containers use `simple_bracket_padding`.
- Empty containers always serialize as `[]` or `{}` with no bracket padding.

#### Compact multiline containers

Compact multiline layout uses multiple physical lines but can pack several inline or table-style child segments onto the same content line.

- The opening `[` or `{` is written, followed immediately by a configured line ending.
- Each content line starts at one indentation level deeper than the container.
- Child items/properties are emitted in order. A configured comma separator is emitted after every child except the last; if a line break follows that child, the separator remains before the line ending.
- The closing `]` or `}` appears after a line ending at the container’s own indentation level.

A compact multiline line break is required in two cases: when adding another inline/table-style segment would exceed `max_inline_length` for the current content line, or when the next child changes category between inline/table-style and non-inline. This transition rule applies in both directions, so a multiline child begins a new line group after inline children, and a later inline child begins a new line after a multiline child.

For dict compact multiline layout, each segment is `name + colon separator + value`; when table-style dict rows force aligned parent property names, the visible padding belongs to the table/alignment behavior but the same compact line-breaking rules still apply.

#### Expanded containers

Expanded layout writes the container opener and closer on their own container-level lines and starts each immediate child or property at one indentation level deeper.

- Expanded list shape is:
  - `[` followed by a line ending;
  - each child value in order, starting at child indentation;
  - the configured comma separator plus line ending between children;
  - `]` on its own line at the parent indentation.
- Expanded dict shape is the same, except each child line starts with the JSON property name, optional property-name alignment padding if enabled elsewhere, the configured colon separator, then the rendered value.

When an expanded dict property value is itself a multiline list or dict, the property name and colon remain on the same physical line as the child value’s opening `[` or `{`; the child’s internal line endings follow from that opening bracket or brace. This means nested expanded values are not moved to a separate line after the colon.

### Component: Practical precedence notes

Lowering `max_inline_length` can force a container out of inline layout even when its complexity is allowed. Lowering `max_inline_complexity` prevents more complex subtrees from staying on one line, while raising `max_compact_list_complexity` allows nested list/dict rows to be packed in compact multiline form instead of one row per line. `multiline_compact_dict=False` only disables the dictionary compact multiline mode; it does not disable inline dicts, table-style row rewriting, or the expanded fallback.

## Whitespace and line-ending control

`compact_json` exposes whitespace style through `Formatter` configuration and through matching CLI flags. These controls affect line endings, indentation, inline separator spacing, bracket padding, and optional per-line prefixes without changing the JSON data being serialized.

### Component: Public library whitespace surface

**Import Path**: `from compact_json import Formatter, EolStyle` (canonical public form; the package root re-exports both names)

#### Enum: `EolStyle`

**Signature:**
```python
class EolStyle(Enum):
    CRLF = 1
    LF = 2
```

`Formatter.json_eol_style` expects an `EolStyle` enum member, not a string. `EolStyle.CRLF` selects `"\r\n"`; `EolStyle.LF` is the default and selects `"\n"`.

#### Class: `Formatter`

**Relevant dataclass fields:**
```python
@dataclass
class Formatter:
    json_eol_style: EolStyle = EolStyle.LF
    nested_bracket_padding: bool = True
    simple_bracket_padding: bool = False
    colon_padding: bool = True
    comma_padding: bool = True
    indent_spaces: int = 4
    use_tab_to_indent: bool = False
    prefix_string: bool = ""
```

`prefix_string` is used as a string despite the field annotation; its default is the empty string.

**Method signature:**
```python
def serialize(self, value) -> str: ...
```

**Returns:** formatted JSON text with no trailing newline.

**Whitespace behavior:**
- Before each serialization, the formatter derives effective newline, indentation, comma, and colon tokens from the current public fields. Construction initializes those internal tokens and a per-depth indentation cache; serialization recomputes the tokens but does not otherwise mutate the public configuration.
- `json_eol_style` and indentation are visible only when the chosen layout is multiline. Inline output remains single-line except for `prefix_string`, bracket padding, comma padding, and colon padding.
- `indent_spaces` controls spaces per nesting level when `use_tab_to_indent` is `False`. When `use_tab_to_indent` is `True`, indentation uses one tab per nesting level and the numeric `indent_spaces` value is not used to build indentation.
- `prefix_string` is prepended to every physical output line, including the first. For a single-line serialization, the prefix appears exactly once at the start.
- `colon_padding=True` emits `": "`; `False` emits `":"`.
- `comma_padding=True` emits `", "`; `False` emits `","`.

### Component: Inline bracket and separator spacing

Inline list and dictionary bracket padding follows the same container `complexity` invariant used by the adaptive layout engine: scalar values and empty containers have complexity `0`, and a non-empty container has complexity one greater than its most complex child.

- For inline containers with `complexity >= 2`, `nested_bracket_padding` decides whether a space is inserted just inside the opening and closing bracket/brace.
- For inline containers with `complexity < 2`, `simple_bracket_padding` decides that spacing.
- Empty lists and dicts render as `[]` and `{}` and do not gain bracket padding.

Observable examples include:
- `simple_bracket_padding=False`: `{"X": 55}` and `[-2, -1, 0, 1]`
- `simple_bracket_padding=True`: `{ "X": 55 }` and `[ -2, -1, 0, 1 ]`
- `colon_padding=False`: `"TeamId":2`
- `comma_padding=False`: `[41,7]` and adjacent properties such as `"Archer","Position"` in inline/tabular rows
- `nested_bracket_padding=True` can pad an outer inline nested object, e.g. `{ "type": "turret", "loc": {"x": 47, "y": -4}, "flags": ["stationary"] }`, while inner simple containers remain unpadded unless `simple_bracket_padding` is also enabled.

Layout settings such as maximum inline length and forced expansion determine whether these inline whitespace choices are visible; multiline layouts instead show the configured newline, prefix, and indentation behavior.

### Component: CLI whitespace controls

**Entry Points / Import Path**:
- Console script: `compact-json`
- Module execution: `python -m compact_json`
- Implementation functions: `from compact_json._compact_json import main, command_line_parser`

**Signatures:**
```python
def command_line_parser(): ...
def main(): ...
```

`command_line_parser()` returns the `argparse.ArgumentParser` used by the command. Its description string is `Format JSON into compact, human readble form`. `main()` takes no parameters, reads command-line arguments from `sys.argv`, configures a `Formatter`, reads JSON inputs, and prints one formatted document per input.

Whitespace-related CLI mappings:
- `--crlf`: sets `formatter.json_eol_style = EolStyle.CRLF` and also changes the final `print(..., end=...)` terminator after each top-level document from `"\n"` to `"\r\n"`.
- `--indent N` / `-i` (CLI default `4`): assigns `formatter.indent_spaces = N`.
- `--tab-indent`: sets `formatter.use_tab_to_indent = True`; it does not reinterpret or otherwise change the `indent_spaces` value.
- `--prefix-string STRING`: assigns `formatter.prefix_string = STRING` only when the option is provided.
- `--bracket-padding {simple,nested}` defaults to `nested`. `simple` sets `nested_bracket_padding=False` and `simple_bracket_padding=True`; `nested` sets `nested_bracket_padding=True` and `simple_bracket_padding=False`.

CLI output always includes the print terminator after each formatted document, unlike `Formatter.serialize()` itself. With multiple input files, that terminator separates repeated top-level formatted outputs.

## Tabular alignment and numeric justification

`compact_json.Formatter` can reformat similar sibling arrays or objects as aligned, table-like rows, and can right-justify numeric columns so decimals line up. This behavior is part of the normal `serialize()` workflow and is controlled through formatter fields plus a small set of CLI flags.

### Component: Public formatter controls

**Import Path**: `from compact_json import Formatter`

#### Class: `Formatter`

Relevant fields and defaults:

```python
@dataclass
class Formatter:
    table_dict_minimum_similarity: int = 75
    table_list_minimum_similarity: int = 75
    align_expanded_property_names: bool = False
    dont_justify_numbers: bool = False
    max_inline_length: int = 80
    max_compact_list_complexity: int = 1
    multiline_compact_dict: bool = False

    def serialize(self, value) -> str: ...
```

`serialize()` first applies the ordinary adaptive layout rules. Table formatting is considered only after the parent container cannot be emitted as a single inline value. The supported table shapes are:

- a list whose immediate children are inline dictionaries;
- a list whose immediate children are inline lists;
- a dictionary whose immediate values are inline dictionaries;
- a dictionary whose immediate values are inline lists.

Table formatting requires at least two candidate rows, and every immediate row must already have been formatted inline. Nested, expanded, or multiline child rows are not table candidates. A row group must also meet the relevant similarity threshold and fit within `max_inline_length` using the formatter’s rendered display widths. Widths are based on the already-rendered JSON text, including quotes and escaping; if East Asian width handling is enabled, those display widths affect table alignment too.

Similarity controls:

- `table_dict_minimum_similarity` applies to object rows. A score of `100` means all rows have the same property set; lower values allow missing properties. Values above `100` disable table formatting for dictionary rows.
- `table_list_minimum_similarity` applies to array rows. A score of `100` means all rows have the same length; lower values allow ragged rows. Values above `100` disable table formatting for list rows.
- Dictionary table columns are ordered from observed sibling property order, not alphabetically.

### Component: Observable table row formatting

Table-formatted rows use a fixed row style independent of normal inline bracket-padding settings:

- table list rows always begin with `"[ "` and end with `" ]"`;
- table dict rows always begin with `"{ "` and end with `" }"`;
- commas and colons still use the formatter’s configured comma/colon padding;
- values and property/value segments are padded with spaces so matching columns line up across sibling rows.

For list rows, each existing element is formatted in its column width. If a row is shorter than its siblings, it keeps trailing blank column space before the closing `" ]"` rather than shrinking to a compact row.

For dict rows, each property column reserves space for the encoded property name, colon separator, and value. Missing properties are represented by blank spaces of the same width. Actual commas are emitted only through the last non-blank column in that row; gaps before that point are preserved with spaces so later columns remain aligned.

After rows are rewritten into table-row form, the parent layout follows the usual multiline rules:

- For list parents, table rows are placed in multiline-compact list layout when allowed by depth/complexity settings; otherwise the list is expanded with one table row per line.
- For dict parents, table rows are placed in multiline-compact dict layout only when `multiline_compact_dict` and the compact-layout gates allow it; otherwise the dict is expanded. In both dict-parent cases, the parent’s outer property names are forced to align.

### Component: Numeric justification

By default (`dont_justify_numbers=False`), numeric columns are right-aligned. Floating-point columns normalize displayed decimal precision to the maximum fractional width seen in that column, so values such as `10.5`, `1.2`, and `2.5` may be emitted as `10.50`, `1.20`, and `2.50` when aligned with two-decimal siblings. Mixed integer/float columns are treated as float columns. Columns containing non-numeric kinds fall back to ordinary space padding.

Lowercase scientific-notation values such as `1e-05` are preserved verbatim rather than converted to fixed decimal notation, but they still participate in column-width calculation and alignment.

Setting `dont_justify_numbers=True` disables numeric-specific right-justification and decimal normalization. It does **not** disable table alignment: table columns still receive ordinary space padding to preserve shared column widths.

Numeric justification also applies to a list’s immediate scalar children when that list cannot stay inline and all of those children are numeric. This means a plain multiline numeric array can gain aligned widths/precision even when it is not part of a full table of rows.

### Component: Expanded property-name alignment

`align_expanded_property_names=True` affects expanded dictionaries only. Within each expanded dict, the formatter computes the widest encoded property name in that dict and inserts spaces after shorter property names, before the colon, so the colons align. Inline dictionaries are not changed by this setting.

Table formatting under a dictionary parent forces the same outer property-name alignment for that parent, even when `align_expanded_property_names` is `False`. This forced alignment applies whether the dict parent uses multiline-compact dict layout or expanded fallback.

### Component: CLI controls

The command-line interfaces `compact-json` and `python -m compact_json` expose this ability through parser flags:

- `--align-properties` sets `Formatter.align_expanded_property_names = True`.
- `--justify-numbers` is accepted and its help text says `Right-align numbers with matching precision`. In the current CLI workflow, numeric justification is already the formatter default, and the flag does not provide a separate way to disable it; library code should use `Formatter.dont_justify_numbers` for explicit control.

The CLI also applies table thresholds that differ from the library defaults:

```python
formatter.table_dict_minimum_similarity = 30
formatter.table_list_minimum_similarity = 50
```

These lower thresholds are CLI-specific and make table formatting more aggressive than a newly constructed `Formatter()` used directly from Python.

## Unicode-aware width handling

`compact_json` handles Unicode in two separate phases: JSON emission (`ensure_ascii`) and width measurement for layout decisions (`east_asian_string_widths`). Both controls are configured on the same package-root `Formatter` used for all formatting; there is no separate Unicode-specific API.

### Component: Public Unicode controls on `Formatter`

**Import Path**: `from compact_json import Formatter`

#### Class: `compact_json.formatter.Formatter`

**Relevant signature excerpt:**
```python
@dataclass
class Formatter:
    ensure_ascii: bool = True
    east_asian_string_widths: bool = False

    def serialize(self, value) -> str: ...
```

**Field behavior:**
- `ensure_ascii` controls how JSON string fragments are emitted for both string values and dictionary property names.
  - When `ensure_ascii=True` (the default), non-ASCII characters are escaped in emitted JSON, e.g. a key/value pair like `{"é": "漢"}` is serialized as `{"\u00e9": "\u6f22"}` under otherwise default formatting.
  - When `ensure_ascii=False`, non-ASCII characters remain unescaped in emitted JSON for both object keys and string values, e.g. `{"é": "漢"}` remains raw Unicode in the output.
- `east_asian_string_widths` changes only the width metric used by the formatter when deciding whether text fits inline and when padding aligned output. It does **not** change, normalize, escape, or otherwise transform the serialized characters by itself.

**Method behavior:**
- `serialize(value) -> str` returns formatted JSON text using the formatter’s current `ensure_ascii` and `east_asian_string_widths` settings. The method does not append a trailing newline.
- Scalar strings and dictionary property names are JSON-encoded with the same `ensure_ascii` setting, so values and keys must behave consistently.

### Component: Width-measurement contract

The formatter measures the width of the serialized JSON text fragments that will participate in layout, including surrounding quotes and any escape sequences. This width feeds the same line-fitting and alignment decisions used elsewhere by inline containers, compact multiline layout, expanded-property alignment, and table-style row/column padding.

**Behavioral rules:**
- With `east_asian_string_widths=False`, or when the serialized fragment is ASCII-only, width is the ordinary Python string length of the serialized fragment.
- With `east_asian_string_widths=True` and a non-ASCII serialized fragment, width uses East Asian display-width semantics equivalent to `wcwidth.wcswidth(...)` rather than raw `len(...)`.
- Because width is measured after JSON encoding, `ensure_ascii=True` usually turns non-ASCII input into ASCII escape sequences first; in that case East Asian width mode has little or no visible effect for those escaped characters.
- The visible impact of `east_asian_string_widths=True` is mainly when `ensure_ascii=False` leaves raw Unicode in the emitted JSON. For example, full-width characters may cause a list or object to expand where a raw character-count implementation would have kept it inline, and aligned/table output must pad according to display width rather than byte count or code-point count.

Internal alignment code may use helper objects to collect column widths, but the public contract is only that all padding and line-length comparisons use the same width metric selected by `east_asian_string_widths`.

### Component: Command-line Unicode options

The command-line formatter exposes the same settings through flags on the `compact-json` command and the shared `compact_json._compact_json` CLI implementation.

**Import Path**: `from compact_json._compact_json import command_line_parser, main`

**Relevant signatures:**
```python
def command_line_parser(): ...
def main(): ...
```

**Unicode-related options:**
- `--east-asian-chars`: enables East Asian display-width measurement by setting `Formatter.east_asian_string_widths` from the parsed flag.
- `--no-ensure-ascii`: disables ASCII escaping by setting `Formatter.ensure_ascii = False`.

These options are orthogonal to whitespace and line-ending options. In particular, using:

```text
compact-json --east-asian-chars --no-ensure-ascii --crlf <json-file>
```

must produce formatted JSON containing raw Unicode characters, use East Asian-aware width calculations for layout/alignment, and terminate output lines with CRLF line endings because of `--crlf`.

**Notes:**
- The implemented CLI flag for width-aware Unicode handling is `--east-asian-chars`.
- `--no-ensure-ascii` affects emitted characters; `--east-asian-chars` affects only layout measurements.
- The CLI still prints one trailing line ending after each formatted document, as in the general command-line workflow.

## JSON key normalization warnings

`compact-json` normalizes dictionary keys while formatting so every JSON object property name is emitted as a JSON string. The behavior is part of the normal `Formatter.serialize()` workflow: enum keys are unwrapped, non-string keys are stringified with `RuntimeWarning`s, and duplicate normalized keys are resolved deterministically.

### Component: Public formatting entry point

**Import Path**: `from compact_json import Formatter`

#### Class: `compact_json.formatter.Formatter`

**Signature:**
```python
class Formatter:
    def serialize(self, value) -> str: ...
```

**Parameters:**
- `value`: a JSON-like Python value. For this ability, the relevant accepted containers are `dict` instances and subclasses such as `collections.OrderedDict`, including dictionaries nested inside lists or other dictionaries.

**Returns:**
- `str`: formatted JSON text. Key-normalization warnings are emitted through Python's standard `warnings` machinery; they are not returned in the string.

**Notes (Logic & Behavior):**
- The same normalization and warning rules apply recursively to every dictionary encountered anywhere in the serialized value tree, not only to the root object.
- Dictionary subclasses that enter the formatter's dictionary path are iterated with `.items()`, so their item order is used as the output order, subject to the duplicate-overwrite rule below.
- Layout, indentation, bracket padding, and line length are controlled by the normal formatter settings. Key normalization decides property names and warnings; it does not define the surrounding whitespace style.

### Component: Key normalization rules

During dictionary serialization, each property key is normalized before it is used as a JSON object name:

1. If the key is an `enum.Enum` member, replace the key with the member's `.value`.
2. If the resulting key is not a `str`, emit a `RuntimeWarning` and convert it with `str(...)`.
3. Encode the final string key as a JSON property name using the formatter's normal string encoding rules, including `ensure_ascii`.

**Warning for non-string keys:**
- Category: `RuntimeWarning`
- Exact message: `converting key value {k} to string`
- `{k}` is the value after enum unwrapping but before `str(...)` conversion. For example, an enum member whose `.value` is `1` warns as `converting key value 1 to string`, not with the enum member name.

String-valued enum keys therefore do not warn, because their `.value` is already a string. Non-string enum values are unwrapped first, then stringified and warned about using the unwrapped value.

### Component: Duplicate normalized keys

Duplicate detection happens after enum unwrapping and string conversion. Two original keys collide when their final normalized string keys are equal, such as `100` and `"100"`, or enum values that normalize to the same text.

**Warning for duplicate normalized keys:**
- Category: `RuntimeWarning`
- Exact message: `duplicate key value {k}`
- `{k}` is the final normalized string key.

**Overwrite and ordering contract:**
- Items are considered in the input mapping's iteration order.
- The first occurrence of a normalized key establishes that key's output position.
- If the same normalized key appears later, the later value replaces the earlier value while preserving the first occurrence's output position. The surviving property is not moved to the end.
- Warnings are emitted as the recursive serialization walk encounters them. Within a single dictionary, conversion and duplicate warnings follow item order; duplicate warnings are emitted only after the current key has been normalized and found to match a previously seen normalized key.

For example, with `Formatter(indent_spaces=2, max_inline_length=100)` and otherwise default spacing, serializing:
```python
{100: "replace", 200: "had", 300: ["a", "little", "lamb"], "100": "mary"}
```
produces four warnings in this root dictionary: conversion warnings for `100`, `200`, and `300`, then `duplicate key value 100` for the later string key. The output keeps the first `"100"` slot but uses the later value:
```python
'{ "100": "mary", "200": "had", "300": ["a", "little", "lamb"] }'
```

### Component: Representative edge cases

- Integer keys are accepted and become decimal string property names, one conversion warning per non-string key.
- String-valued enum keys serialize as their string values without conversion warnings, for example `{MyEnum.abc: "abc"}` with `MyEnum.abc.value == "Abc"` produces a property named `"Abc"`.
- Non-string enum values warn after unwrapping; enum values `1` and `2` serialize as property names `"1"` and `"2"` and emit `converting key value 1 to string` and `converting key value 2 to string`.
- Empty dictionaries serialize as `{}` and emit no key-normalization warnings because there are no keys to normalize.
- There is no formatter-specific API for suppressing these warnings; callers use Python's standard warning filters or capture mechanisms when needed.

## Command-line formatting tool

`compact-json` provides a command-line front end for the same `Formatter` workflow exposed by the Python API. The installed `compact-json` script and `python -m compact_json` both parse command-line options, read JSON from files or stdin, configure a formatter, and write formatted JSON to stdout.

### Component: Public entry points and version reporting

#### Function: `_get_version`

**Import Path**: `from compact_json import _get_version` (canonical tested/public form)

The repository metadata may refer to `src.compact_json._get_version`, but callers should import it from the package root.

**Signature:**
```python
def _get_version() -> str: ...
```

**Returns:**
- The package `__version__` string for the installed `compact-json` distribution.

**Behavior:**
- `_get_version()` takes no arguments.
- The CLI `-V` / `--version` path prints exactly this string followed by one newline and produces no stderr output for normal version reporting.

#### CLI entry point: `main`

**Import Path / Entry Point**: `compact_json._compact_json.main`; console script target `compact-json = "compact_json._compact_json:main"`

The symbol bundle name `src.compact_json._compact_json.main` refers to the same source-level function, but the runtime/public contract is the `compact_json._compact_json` module path and the console-script entry point above.

**Signature:**
```python
def main() -> None: ...
```

**Behavior:**
- `main()` is a zero-argument CLI entry point. It parses process arguments through `argparse`/`sys.argv`, writes directly to stdout and stderr, and does not return formatted JSON.
- `python -m compact_json` delegates to this same CLI behavior.
- Normal help, version, and valid-formatting invocations complete successfully. JSON parse errors and file-opening errors are not converted to custom repository exceptions.

### Component: Argument parser contract

`command_line_parser()` is the parser factory used by `main()`. It returns an `argparse.ArgumentParser` whose help output is part of the user-visible CLI contract.

**Parser description:** `Format JSON into compact, human readble form`

**Positional input:**
- Positional argument name: `json`
- Arity: zero or more inputs (`nargs="*"`)
- Each input is opened for text reading as a JSON file.
- Passing `-` uses stdin.
- Help text for the positional argument: `JSON file(s) to parse (or stdin with "-")`

**No-input behavior:**
- Running `compact-json` with no positional JSON inputs prints parser help to stdout, produces no stderr output, and succeeds. It must not treat missing input as an argparse error.

**Help-visible options, in parser order:**
- `-V`, `--version`
- `--crlf`
- `--max-inline-length N`, `-l N`
- `--max-inline-complexity N`
- `--max-compact-list-complexity N`
- `--bracket-padding {simple,nested}`
- `--indent N`, `-i N`
- `--tab-indent`
- `--justify-numbers`
- `--prefix-string STRING`
- `--align-properties`
- `--east-asian-chars`
- `--no-ensure-ascii`
- `--debug`

The help output should include visible fragments such as `[-h] [-V] [--crlf]`, `[--prefix-string STRING] [--align-properties]`, and `Indent N`.

### Component: Formatting execution and option mapping

For formatting runs, `main()` creates a new `Formatter`, applies parser options, then processes each positional input independently in the same order it was supplied. Each input is parsed with JSON loading, immediately serialized with the configured formatter, and printed as one formatted JSON document followed by exactly one final line ending.

**Line-ending behavior:**
- Default final line ending between top-level CLI outputs: `"\n"`
- With `--crlf`: set formatter line endings to `EolStyle.CRLF` and use `"\r\n"` as the final `print` ending after each document.

**Parser defaults and formatter mappings:**
- `--max-inline-length`, `-l`: integer, default `50`; maps to `Formatter.max_inline_length`.
- `--max-inline-complexity`: integer, default `2`; maps to `Formatter.max_inline_complexity`.
- `--max-compact-list-complexity`: integer, default `1`; maps to `Formatter.max_compact_list_complexity`.
- `--indent`, `-i`: integer, default `4`; maps to `Formatter.indent_spaces`.
- `--tab-indent`: when present, sets `Formatter.use_tab_to_indent = True`.
- `--bracket-padding=simple`: sets `nested_bracket_padding = False` and `simple_bracket_padding = True`.
- `--bracket-padding=nested` or omitted: sets `nested_bracket_padding = True` and `simple_bracket_padding = False`.
- `--prefix-string STRING`: when provided, sets `Formatter.prefix_string` to `STRING`; formatter behavior then prefixes every physical output line.
- `--align-properties`: when present, sets `Formatter.align_expanded_property_names = True`.
- `--east-asian-chars`: maps to `Formatter.east_asian_string_widths`.
- `--no-ensure-ascii`: sets `Formatter.ensure_ascii = False`; otherwise the CLI leaves ASCII escaping enabled.
- `--justify-numbers`: accepted and shown in help. CLI output uses numeric justification behavior because the formatter already enables it by default; passing this flag does not need to change output relative to the default formatter setting.

**CLI-specific formatter overrides:**
- `Formatter.table_dict_minimum_similarity = 30`
- `Formatter.table_list_minimum_similarity = 50`

Other formatting behavior is inherited from `Formatter` as documented for the formatter, whitespace, table-alignment, Unicode, and key-normalization abilities.

### Component: Special modes and logging

**Version mode:**
- `compact-json --version` and `compact-json -V` print `_get_version()` plus a trailing newline, do not format inputs, and emit no stderr output for the normal version path.

**Debug mode:**
- For formatting runs, the CLI attaches a stream logger for the `compact_json` logger hierarchy.
- Log records use the visible stderr format `%(levelname)s:%(name)s:%(message)s`.
- Without `--debug`, the logger level is `ERROR`.
- With `--debug`, the logger level is `DEBUG`, so formatter-module debug records appear on stderr with prefixes such as `DEBUG:compact_json.formatter:` while formatted JSON remains on stdout.

**Multiple inputs and stdin:**
- `compact-json file1.json file2.json` emits formatted output for `file1.json` first, then `file2.json`, each with its own trailing line ending.
- `compact-json -` reads a single JSON document from stdin and formats it the same way as a file input.

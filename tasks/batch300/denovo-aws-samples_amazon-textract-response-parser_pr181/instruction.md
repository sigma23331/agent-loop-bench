Implement the Python repository from scratch in `/workspace/amazon-textract-response-parser` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`amazon-textract-response-parser` is a multi-language client library for turning raw Amazon Textract JSON responses into navigable document objects. Instead of working directly with low-level block arrays and relationship IDs, applications can use Python, JavaScript/TypeScript, or C# models to traverse pages, lines, words, forms, tables, and geometry in a document-oriented way.

The repository is primarily a parsing and post-processing toolkit rather than a service. Its main interface is a language-specific API: Python exposes both a classic object model and marshmallow-backed schema classes for loading, dumping, and transforming Textract responses, while the JavaScript/TypeScript package provides typed document classes for browser and Node.js use. The Python package also includes a small CLI, `amazon-textract-pipeline`, for piping Textract JSON through reusable enrichment steps on stdin/stdout.

Major workflows in this repository include:
- Parsing general Textract document-analysis results into higher-level page, form, and table objects with key lookup, row/cell navigation, and block access by relationship.
- Working with geometry and document structure, including serialization, scaling, rotation, unions, and response mutation in the Python and JS/TS implementations.
- Post-processing Textract output in Python with pipeline components such as block reordering, page orientation detection, OCR confidence aggregation for form fields, and multi-page table merge/link operations.
- Using the JS/TS parser for layout-aware analysis, reading-order text reconstruction, semantic HTML rendering, and support for queries and signatures.
- Parsing specialized Textract response families such as AnalyzeExpense, AnalyzeID, and lending outputs, plus adjacent adapters for A2I human-review and mapping-style extraction in Python.

## Core document object model

The core object model parses standard Amazon Textract `Blocks` responses into document, page, text, geometry, form, and table wrappers while preserving raw block access by `Id`. The same model exists in Python, JavaScript/TypeScript, and C#: construct a document from one response or a paginated response set, then navigate pages and page-scoped content instead of manually following relationship IDs.

### Component: Python `trp` document wrappers

**Import Path:** `from trp import Document`
**Additional exported model classes:** `from trp import Page, Line, Word, Geometry, BoundingBox, Polygon, Cell`

#### Class: `trp.Document`

```python
class Document:
    def __init__(self, responsePages)
    @property
    def blocks(self)
    @property
    def pageBlocks(self)
    @property
    def pages(self)
    def getBlockById(self, blockId)
```

`responsePages` may be a single Textract response dict or a list of response dicts. Non-list input is wrapped in a one-element list. The parser assumes Textract-style input and iterates each `page['Blocks']`; it does not add a validation layer for missing top-level keys.

Document parsing builds:
- `blocks`: the original normalized response-page list.
- `pageBlocks`: grouped page payloads shaped as `{"Blocks": [...]}`. A new page group starts at each raw block whose `BlockType` is `"PAGE"`.
- `pages`: parsed `Page` objects in grouped order.
- `getBlockById(blockId)`: returns the raw block dict for a known `Id`, otherwise `None`.

If non-`PAGE` blocks are encountered before the first `PAGE`, the parser logs an error and continues rather than raising.

#### Class: `trp.Page`

`Page` objects are normally created by `Document`.

```python
class Page:
    @property
    def blocks(self)
    @property
    def text(self)
    @property
    def lines(self)
    @property
    def form(self)
    @property
    def tables(self)
    @property
    def content(self)
    @property
    def geometry(self)
    @property
    def id(self)
    @property
    def custom(self)
    def getLinesInReadingOrder(self)
    def getTextInReadingOrder(self)
```

A page exposes its raw `blocks`, page `id`, page `geometry`, parsed `lines`, parsed `tables`, page `form`, and mixed `content` list. `text` concatenates each parsed line’s text followed by `"\n"`, so a non-empty page text ends with a trailing newline. If the raw `PAGE` block contains `Custom`, `page.custom` is that payload; otherwise it is `{}`.

`Line` objects are created from `LINE` blocks and contain only child `WORD` relationships in `line.words`. `Word` exposes inherited `confidence`, `geometry`, `id`, `text`, `textType`, and `block`. `Geometry.boundingBox` is a `BoundingBox` with `width`, `height`, `left`, and `top`; `Geometry.polygon` is a list of `Polygon` points with `x` and `y`.

`BaseBlock`-derived wrappers preserve the raw block as `.block`. When a raw block has a truthy `Custom` value, `.custom` exposes it; if no such payload was present on that block, the classic Python wrapper does not synthesize an empty custom field for non-page objects.

`getLinesInReadingOrder()` returns a list of `[column_index, line_text]` pairs after assigning lines to approximate columns and sorting by column index. `getTextInReadingOrder()` appends each returned line text followed by `"\n"`, including a trailing newline after the last line. Detailed reading-order heuristics are covered by the reading-order ability.

When parsing form content, only `KEY_VALUE_SET` blocks whose `EntityTypes` include `"KEY"` are considered for the page form. If such a block does not produce a parsed key, it is skipped and logged rather than raising.

### Component: JavaScript/TypeScript document model

**Import Path:** `import { TextractDocument, Page, Line, Word, Geometry, BoundingBox, Point } from "amazon-textract-response-parser"`

All JS/TS wrappers that extend the base wrapper expose `.dict`, the original mutable Textract API object. Block wrappers also expose `.id`, `.blockType`, `.childBlockIds`, and relationship helpers through the shared block wrapper contract.

#### Class: `TextractDocument`

```ts
constructor(textractResults: ApiResponsePage | ApiResponsePages)
get nPages(): number
get text(): string
get form(): FormsComposite
getBlockById(blockId: string): ApiBlock | undefined
getItemByBlockId(blockId: string, allowBlockTypes?: ApiBlockType | ApiBlockType[] | null): IApiBlockWrapper<ApiBlock>
iterPages(): Iterable<Page>
listBlocks(): ApiBlock[]
listPages(): Page[]
pageNumber(pageNum: number): Page
```

A single response must contain a non-empty `Blocks` array, otherwise construction throws exactly `Error("Provided Textract JSON has no content! (.Blocks array)")`. An empty response array throws exactly `Error("Input Textract Results list empty!")`.

For array input, the constructor consolidates responses by concatenating available `Blocks` and reconciling top-level status/model fields:
- A response object without content logs `console.warn("Found Textract response with no content")` and contributes no blocks.
- Mixing AnalyzeDocument and DetectText model-version families throws either `Error("Inconsistent textractResults contain both AnalyzeDocument and DetectText results")` or `Error("Inconsistent textractResults contain both AnalyzeDocument and DetectText results")` depending on which family appears second; the message text is the same.
- Later model-version mismatches warn with `Inconsistent Textract model versions ${first} and ${later}: Ignoring latter` and keep the first version.
- A `JobStatus` of `"FAILED"` or any status containing `"FAIL"` case-insensitively throws `Error("Textract results contain failed job of status ${status}")`.
- Conflicting non-failed `JobStatus` values throw `Error("Textract results inconsistent JobStatus values ${first}, ${later}")`.
- Conflicting `StatusMessage` values warn `Multiple StatusMessages in Textract results - keeping longest` and keep the longest message.
- `Warnings` arrays are concatenated into the consolidated raw document under the key `ArfBarf`.
- `DocumentMetadata` fields are assigned from responses as encountered rather than summed.
- If the final document object has a truthy `NextToken`, construction logs `console.warn("Provided Textract JSON contains a NextToken: Content may be truncated!")`.

`nPages` is the parsed page count. `text` joins page texts with exactly four newline characters (`"\n\n\n\n"`). `listBlocks()` and `listPages()` return shallow snapshot arrays; `iterPages()` returns a reusable iterable over the page collection. `pageNumber(pageNum)` is 1-based and throws `Error("pageNum ${pageNum} must be between 1 and ${this._pages.length}")` when out of range.

`getBlockById(blockId)` returns the raw API block or `undefined`. `getItemByBlockId(...)` searches parsed pages and returns the parsed wrapper for the block. If no page returns an item, it throws exactly `Error("No parser item found on any page, for block ID ${blockId}")`.

#### Class: `Page`

```ts
class Page {
  get parentDocument(): TextractDocument
  get geometry(): Geometry<ApiPageBlock, Page>
  get nLines(): number
  get nTables(): number
  get text(): string
  get form(): Form
  get hasLayout(): boolean
  get layout(): Layout
  get queries(): QueryInstanceCollection
  get nSignatures(): number
  getBlockById(blockId: string): ApiBlock | undefined
  getItemByBlockId(blockId: string, allowBlockTypes?: ApiBlockType | ApiBlockType[] | null): Page | IApiBlockWrapper<ApiBlock>
  lineAtIndex(ix: number): Line
  tableAtIndex(ix: number): Table
  iterLines(): Iterable<Line>
  listLines(): Line[]
  iterTables(): Iterable<Table>
  listTables(): Table[]
  iterSignatures(): Iterable<Signature>
  listSignatures(): Signature[]
}
```

`Page.parentDocument` links back to the owning document. `geometry.parentObject` is the page. `text` joins the page’s `LINE` block text with `"\n"` and does not add an extra trailing newline. `form`, `layout`, and `queries` containers are always present even when the corresponding Textract feature was not enabled; `hasLayout` is true only when layout items are present. `nLines`, `nTables`, and `nSignatures` count parsed line, table, and signature objects.

`lineAtIndex(ix)` and `tableAtIndex(ix)` use 0-based indexes. Invalid line indexes throw `Error("Line index ${ix} must be >=0 and <${this._lines.length}")`; invalid table indexes throw `Error("Table index ${ix} must be >=0 and <${this._tables.length}")`. `listLines()`, `listTables()`, and `listSignatures()` return shallow snapshots; iterators expose the corresponding collections in page order.

`Page.getBlockById(blockId)` delegates raw-block lookup to the parent document. `Page.getItemByBlockId(blockId, allowBlockTypes?)` returns `this` when `blockId === page.id`; otherwise it returns a registered parsed item. Page parsing registers wrappers for page-contained lines, words, selection elements, signatures, tables/cells, form field objects, layout items, and query items as applicable. A missing parsed item throws exactly `Error("Missing parser item for block ID ${blockId}")`. If `allowBlockTypes` is supplied and the found item’s `blockType` does not match, it throws exactly `Error("Parser item for block ID ${blockId} had BlockType ${actual} (expected ${allowBlockTypes})")`.

#### Low-level content and geometry wrappers

```ts
class Word {
  constructor(block: ApiWordBlock)
  get confidence(): number
  set confidence(newVal: number)
  get geometry(): Geometry<ApiWordBlock, Word>
  get text(): string
  get textType(): ApiTextType
  set textType(newVal: ApiTextType)
  html(): string
  str(): string
}
```

`Word.confidence` and `Word.textType` write through to the underlying `.dict`. `Word.text` reads the raw block `Text`. `str()` returns the word text. `html()` returns the word text escaped for HTML text-node use: `&`, `<`, and `>` are escaped, while quotes are left unchanged.

```ts
class Geometry<TParentBlock, TParent> {
  get boundingBox(): BoundingBox<TParentBlock, TParent>
  get parentObject(): TParent | null
  get polygon(): Point<TParentBlock, TParent>[]
  orientationRadians(): number | null
  orientationDegrees(): number | null
}
```

`Geometry.boundingBox.parentGeometry` points back to the geometry, and `Point.parentGeometry` does the same for polygon points. `polygon` returns a shallow copy of the point list. `BoundingBox` exposes read-only coordinate getters `top`, `left`, `height`, `width`, plus computed `bottom`, `right`, `hCenter`, and `vCenter`; these values reflect the underlying raw geometry object. `union(...)` returns a new bounding box covering both boxes, and `intersection(...)` returns a new overlap box or `null`.

### Component: C# document wrappers

**Public namespace:** `Amazon.Textract.Model`

#### Class: `TextractDocument`

```csharp
public TextractDocument(GetDocumentAnalysisResponse response)
public Block GetBlockById(string blockId)
public List<Page> Pages { get; set; }
public List<GetDocumentAnalysisResponse> ResponsePages { get; set; }
public List<List<Block>> PageBlocks { get; }
```

The C# constructor accepts one `GetDocumentAnalysisResponse`; it stores that response in `ResponsePages`, groups blocks into `PageBlocks` whenever it encounters a `PAGE` block, and builds `Pages` from those groups. `GetBlockById(string blockId)` performs a linear search over the stored raw block list and returns the first `Block` whose `Id` matches, or `null` when absent.

#### Class: `Page`

```csharp
public List<Block> Blocks { get; set; }
public string Text { get; set; }
public List<Line> Lines { get; set; }
public Form Form { get; set; }
public List<Table> Tables { get; set; }
public List<dynamic> Content { get; set; }
public Geometry Geometry { get; set; }
public string Id { get; set; }
public List<IndexedText> GetLinesInReadingOrder()
public string GetTextInReadingOrder()
```

`Page.Text` appends each line text followed by `Environment.NewLine`. `Lines` contain `Line` objects with child `Word` objects. `Tables` and `Form` are populated from `TABLE` and key `KEY_VALUE_SET` blocks respectively, and all parsed page items are also placed in `Content`.

`GetLinesInReadingOrder()` assigns a `ColumnIndex` to each line using approximate horizontal overlap, but returns the list in encounter order; it does not sort the returned list by column. `GetTextInReadingOrder()` concatenates the returned `IndexedText.Text` values with `"\n"`, including a trailing newline after the last line when any lines are present.

Across all language implementations, the stable invariant is that parsed wrappers keep access to the underlying Textract block/dict and expose page-scoped navigation while retaining raw block lookup by ID. Detailed form lookup, table merged-cell behavior, reading-order heuristics, layout, queries, and signatures are documented in their dedicated ability sections.

## Forms and key-value extraction

This ability wraps Amazon Textract form detections as key/value field objects with navigable key text, value text, underlying content items, and exact or substring-based key lookup. Whole-document composite form lookup is a JavaScript/TypeScript feature; the Python and C# models expose forms at page scope.

### Component: Python page-level forms

**Import Path:** `from trp import Document`

Constructing `Document(response)` parses each page into `page.form`, a `Form` populated from `KEY_VALUE_SET` blocks whose `EntityTypes` include `"KEY"`. Python does not create a document-level form composite.

#### Class: `trp.Form`

**Signature:**
```python
class Form:
    @property
    def fields(self): ...
    def addField(self, field): ...
    def getFieldByKey(self, key): ...
    def searchFieldsByKey(self, key): ...
    def __str__(self): ...
```

**Behavior:**
- `fields` returns all added `Field` objects in parse/page order.
- `addField(field)` appends to `fields` and indexes the field by exact `field.key.text`. If the same exact key text is added more than once, exact lookup resolves to the last-added field, while `fields` still retains every field.
- `getFieldByKey(key)` is case-sensitive exact lookup and returns a `Field` or `None`.
- `searchFieldsByKey(key)` lowercases both arguments and returns all fields whose key text contains `key`; an empty string matches every keyed field.
- `str(form)` concatenates each field string with a trailing newline after every field.

#### Classes: `trp.Field`, `trp.FieldKey`, `trp.FieldValue`, `trp.SelectionElement`

A `Field` is created from a key block. Its `key` is a `FieldKey` built from the key block’s `CHILD` relationship, and its `value` is a `FieldValue` from the linked `VALUE` relationship when present; otherwise `value` is `None`.

**Important visible contract:**
- `FieldKey.content` contains `Word` objects only, and `FieldKey.text` is the space-joined child word text.
- `FieldValue.content` may contain `Word` and `SelectionElement` objects. If word children are present, `FieldValue.text` is the space-joined word text even if selection elements are also present. If no words are present but a selection element is present, `FieldValue.text` is that element’s `selectionStatus`.
- `SelectionElement.selectionStatus` exposes Textract selection states such as `SELECTED` / `NOT_SELECTED`.
- `str(field)` renders exactly:
  ```text

  Field
  ==========
  Key: <key text>
  Value: <value text>
  ```
- `BaseBlock.custom` exposes any raw Textract `Custom` payload on key/value blocks unchanged, which is how pipeline-added `OCRConfidence` metadata becomes visible through parsed form key and value wrappers.

### Component: JavaScript/TypeScript public form API

**Import Path:** `import { TextractDocument, Field, FieldKey, FieldValue, Form, FormsComposite, AggregationMethod } from "amazon-textract-response-parser"`

`new TextractDocument(textractResult)` creates a page-level `Form` at `page.form` for every page and a document-level `FormsComposite` at `doc.form`. Package-root exports include the concrete classes `Field`, `FieldKey`, `FieldValue`, `Form`, and `FormsComposite`; the same concrete classes are also exported by the document module used inside the package.

JS form parsing accepts both classic `KEY_VALUE_SET` key blocks (`EntityTypes` contains `KEY`) and separate `KEY` blocks. Linked values may be classic `KEY_VALUE_SET` value blocks or separate `VALUE` blocks. If a key references multiple value blocks, only the first is used and a warning is emitted. If the referenced value block is absent, the `Field` is still created with `value === null`.

#### Classes: `Field`, `FieldKey`, and `FieldValue`

**Signature:**
```ts
class Field {
  get blockType(): ApiBlockType
  get childBlockIds(): string[]
  get dict(): ApiKeyBlock | ApiKeyValueSetBlock
  get id(): string
  get key(): FieldKey
  get value(): FieldValue | null
  get confidence(): number
  get text(): string
  get parentForm(): Form
  get parentPage(): Page
  relatedBlockIdsByRelType(relType: ApiRelationshipType | ApiRelationshipType[]): string[]
  getOcrConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
  html(): string
  str(): string
}

class FieldKey {
  get confidence(): number
  get geometry(): Geometry
  get parentField(): Field
  getOcrConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
  html(): string
  str(): string
}

class FieldValue {
  get confidence(): number
  get geometry(): Geometry
  get parentField(): Field
  getOcrConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
  html(): string
  str(): string
}
```

**Behavior:**
- `Field` behaves as an API block wrapper for its key by forwarding `blockType`, `childBlockIds`, `dict`, `id`, and `relatedBlockIdsByRelType(...)` to the key wrapper.
- `Field.parentForm` is the owning page form; `Field.parentPage` is that form’s page. `Field.key.parentField` and `Field.value.parentField` point back to the same `Field` object.
- `Field.confidence` is the mean structural confidence of the key and, when present, the value. `FieldKey.confidence` and `FieldValue.confidence` are structural key/value detection confidences, not OCR confidences.
- `getOcrConfidence()` aggregates OCR/content confidences and defaults to `AggregationMethod.Mean`; `AggregationMethod.Min` and `AggregationMethod.Max` are supported.
- `FieldValue.listContent()` uses the shared content model and, for forms, commonly yields `Word` and `SelectionElement` objects. Its `text` is child content text joined with spaces.
- `Field.text` is exactly `` `${key.text}: ${value?.text || ""}` ``.
- `FieldKey.html()` and `FieldValue.html()` return HTML-escaped plain text for text-node contexts: `&`, `<`, and `>` are escaped, but quotes are not. Their `str()` methods return the same plain text.
- `Field.html()` renders one disabled text input and escapes key/value text for attribute context, including quotes:
  ```html
  <input label="<escaped key>" type="text" disabled value="<escaped value>" />
  ```
- `Field.str()` renders exactly:
  ```text

  Field
  ==========
  Key: <key text>
  Value: <value text>
  ```

#### Classes: `Form` and `FormsComposite`

**Signature:**
```ts
class Form {
  get nFields(): number
  get parentPage(): Page
  get text(): string
  getFieldByKey(key: string): Field | null
  iterFields(skipFieldsWithoutKey = false): Iterable<Field>
  listFields(skipFieldsWithoutKey = false): Field[]
  searchFieldsByKey(key: string): Field[]
  html(): string
  str(): string
}

class FormsComposite {
  get nFields(): number
  get parentDocument(): TextractDocument
  get text(): string
  getFieldByKey(key: string): Field | null
  iterFields(skipFieldsWithoutKey = false): Iterable<Field>
  listFields(skipFieldsWithoutKey = false): Field[]
  searchFieldsByKey(key: string): Field[]
  html(): string
  str(): string
}
```

**Behavior:**
- `Form.nFields` is the number of parsed page fields. `FormsComposite.nFields` is the sum across page forms.
- `iterFields()` and `listFields()` expose the same ordering. At document scope, fields are concatenated page by page, and the returned objects are the identical `Field` instances exposed by each page form.
- `skipFieldsWithoutKey` filters out keyless fields when true; normal parsing only adds keyed fields.
- `Form.getFieldByKey(key)` is exact and case-sensitive. It returns `null` when no match exists. For duplicate exact keys on the same page, lookup keeps the field with the higher structural `confidence`; `listFields()` still returns all fields. `FormsComposite.getFieldByKey(key)` searches page forms in page order and returns the first non-null page result; it does not choose the highest confidence across pages.
- `searchFieldsByKey(key)` is case-insensitive substring search. `searchFieldsByKey("")` returns all keyed fields because every key contains the empty substring.
- `Form.text` is each field’s `text` joined with `"\n"`. `FormsComposite.text` is each page form’s text joined with `"\n\n"`.
- `Form.str()` is the newline-join of each field’s `str()`. `FormsComposite.str()` is the page-form `str()` values joined with `"\n"`.
- `Form.html()` wraps indented field inputs in a single form:
  ```html
  <form>
  	<input label="..." type="text" disabled value="..." />
  </form>
  ```
- `FormsComposite.html()` returns an outer `<form>` containing one page wrapper per page, in page order, with zero-based IDs:
  ```html
  <form>
  	<div class="form-page" id="form-page-0">
  		<input label="..." type="text" disabled value="..." />
  	</div>
  </form>
  ```

### Component: C# page-level forms

**Public namespace:** `Amazon.Textract.Model`

The C# extension model mirrors the page-level workflow: `Page.Form` is populated from `KEY_VALUE_SET` blocks whose `EntityTypes` contain `"KEY"`. It does not expose a document-level form composite.

**Signature:**
```csharp
public class Form {
    public List<Field> Fields { get; set; }
    public void AddField(Field field)
    public Field GetFieldByKey(string key)
    public List<Field> SearchFieldsByKey(string key)
}
```

**Behavior:**
- `Fields` preserves added field order.
- `GetFieldByKey(string key)` performs exact lookup and returns `null` if absent.
- `SearchFieldsByKey(string key)` performs case-insensitive substring matching over `Field.Key.ToString()`.
- `AddField` indexes through `Dictionary<string, Field>.Add`; duplicate exact keys are not normalized to Python or JS behavior and will follow dictionary duplicate-key semantics.
- `FieldKey.Text` is the space-joined child `WORD` text.
- `FieldValue.Content` is mixed content, and `FieldValue.Text` is the space-joined token list containing both child word text and selection-element `SelectionStatus` values.
- `SelectionElement.SelectionStatus` exposes the raw Textract selection state.

Across languages, the stable caller workflow is to parse a document, iterate `page.form` / `Page.Form`, use exact lookup for known labels, and use case-insensitive substring search when field labels vary.

## Table structure navigation

Table parsing wraps Textract `TABLE`, `CELL`, `MERGED_CELL`, `TABLE_TITLE`, and `TABLE_FOOTER` blocks as row-, cell-, and caption-oriented objects. The intended workflow is to parse a document, navigate from page to table, and inspect table text, geometry, confidence, headers, merged spans, and underlying OCR content without manually resolving relationship IDs.

### Component: Python table objects

**Import Path:** `from trp import Document`

The Python table API is normally reached through `Document(...).pages[i].tables`. `Table`, `Row`, `Cell`, and `MergedCell` are returned object types from parsing rather than standalone construction entry points.

#### Returned type: `trp.Table`

**Key API:**
```python
class Table:
    @property
    def rows(self) -> list[Row]: ...
    @property
    def header(self) -> list[list[Cell]]: ...
    @property
    def rows_without_header(self) -> list[Row]: ...
    @property
    def merged_cells(self) -> list[MergedCell]: ...
    def get_header_field_names(self): ...
```

**Behavior:**
- Child `CELL` blocks are normalized into increasing `(rowIndex, columnIndex)` order before being grouped into `Row` objects.
- `rows` contains all table rows in row-index order; each `Row.cells` contains the cells for that row.
- `header` returns one inner list per row that has at least one `COLUMN_HEADER` cell. Each inner list contains only the header-tagged cells from that row, not necessarily every cell in the row.
- `rows_without_header` excludes the entire row when any cell in that row has the `COLUMN_HEADER` entity type.
- `get_header_field_names()` returns a nested list of header strings. For header cells covered by a merged cell, it uses `cell.mergedText.strip()`; otherwise it uses `cell.text.strip()`.

#### Returned types: `trp.Cell`, `trp.MergedCell`, `trp.Row`

```python
class Cell:
    rowIndex: int
    columnIndex: int
    rowSpan: int
    columnSpan: int
    content: list
    entityTypes: list[str]
    @property
    def mergedText(self) -> str: ...
```

- `Cell.text` remains the split cell’s own text. If the cell is part of a merged region, `Cell.mergedText` returns the merged region text; otherwise it returns the cell’s own text.
- `Cell.content` contains parsed `Word` and `SelectionElement` children. Word text is accumulated with spaces; selection-element status text is appended with comma-space formatting.
- `MergedCell.text` is built by directly concatenating its child split-cell text fragments, so whitespace contributed by child cell text is preserved on the merged object unless callers strip it.
- Creating a `MergedCell` links its covered split `Cell` objects back to the merged parent so `mergedText` can expose the merged value.
- `Row.cells` is the row’s ordered cell list. `Row.merged_cells` is an alias-like accessor returning the same cell list in this implementation.

### Component: JavaScript/TypeScript table navigation

**Import Path:** `import { TextractDocument, Table, Row, Cell, MergedCell, TableTitle, TableFooter } from "amazon-textract-response-parser"`

Package-root imports above are the public consumer contract. The generic bases (`CellGeneric`, `MergedCellGeneric`, `TableTitleGeneric`, `TableFooterGeneric`, and related table generics) support the concrete exported classes and should preserve the same behavior for internal typed use.

Tables are reached from a parsed document page via `page.nTables`, `page.iterTables()`, `page.listTables()`, and `page.tableAtIndex(ix)`. `tableAtIndex(ix)` is 0-based and throws an `Error` whose message contains `Table index` when `ix < 0` or `ix >= page.nTables`.

#### Class: `Table`

**Signatures:**
```ts
cellAt(rowIndex: number, columnIndex: number, opts: IGetCellOptions = {}): Cell | MergedCell | undefined
cellsAt(rowIndex: number | null, columnIndex: number | null, opts: IGetCellOptions = {}): Array<Cell | MergedCell>
rowAt(rowIndex: number, opts: IGetRowOptions = {}): Row
iterRows(opts: IGetRowOptions = {}): Iterable<Row>
listRows(opts: IGetRowOptions = {}): Row[]
iterTitles(): Iterable<TableTitle>
listTitles(): TableTitle[]
iterFooters(): Iterable<TableFooter>
listFooters(): TableFooter[]
getOcrConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
html(): string
str(): string
```

**Properties and behavior:**
- `confidence` is the table-structure confidence and is mutable; setting it writes through to the underlying raw `TABLE` block’s `Confidence`.
- `geometry` is the table geometry wrapper.
- `nRows` and `nColumns` are derived from the maximum covered row/column positions, respecting spans.
- `nCells` counts logical cells after merged-cell replacement: split-cell count plus merged-cell count minus the number of split cells covered by merged cells.
- `tableType` returns `ApiTableEntityType.StructuredTable`, `ApiTableEntityType.SemiStructuredTable`, or `null`. If both structured and semi-structured entity types are present, it throws an `Error` whose message includes `multiple conflicting table types`.
- `firstTitle` / `firstFooter` return the first linked `TableTitle` / `TableFooter`, or `undefined` when none exists.
- `text` joins row text with `"\n"`; each row joins cell text with `"\t"`.

`cellAt()` and `cellsAt()` use **1-based** row and column indexes. With `ignoreMerged` omitted or `false`, any coordinate covered by a merged span returns/lists the `MergedCell` and suppresses its covered split cells. With `ignoreMerged: true`, lookup returns/lists the underlying split `Cell` objects instead. `cellsAt(null, col, ...)` filters by column, `cellsAt(row, null, ...)` filters by row, and returned cells are ordered by `(rowIndex, columnIndex)`.

`rowAt(rowIndex, opts)` returns a `Row` for the supplied 1-based row index, with no special bounds exception; a row with no matching cells is empty. `ignoreMerged` chooses merged wrappers vs split cells before row assembly. When `repeatMultiRowCells` is `false` (default), cells whose own `rowIndex !== rowIndex` are omitted even if they span into that row. When `true`, cells with `rowSpan > 1` appear in every row they intersect.

Malformed table relationships are non-fatal where possible. Missing related blocks referenced by a `TABLE` relationship warn with `Document missing related block ${id} referenced by TABLE ${tableId}` and are skipped. Unknown relationship types warn with `TABLE ${tableId} contained a relationship of unexpected type '${type}' which will be ignored`. Missing child content blocks referenced by a cell warn during parse with `Document missing child block ${id} referenced by table cell ${cellId}`; later content/text access may throw because the referenced content cannot be resolved. If a merged cell references a split cell absent from its table, subcell/content access throws exactly `Error("Referenced cell ID ${id} missing from TABLE ${tableId}")`.

**HTML/string rendering:**
- `Table.html()` renders rows as `<tr>` elements with each cell’s HTML joined in row order.
- With no title/footer, the result is a plain `<table>...</table>`.
- With only titles, a `<caption style="caption-side: top">...</caption>` is inserted inside `<table>` before rows; with only footers, caption side is `bottom`.
- When both title and footer are present, the table is wrapped in `<div class="table-wrapper">` containing `<div class="table-title">`, `<table>`, and `<div class="table-footer">` sections.
- If multiple titles or footers are present in a caption-like section, each item is wrapped in `<p>...</p>`.
- Text content is HTML-escaped for text-node contexts (`&`, `<`, `>` escaped; quotes remain unchanged).
- `Table.str()` begins with `Table\n==========\n` and includes each row as `Row\n==========\n${row.str()}` in order.

#### Classes: `Row`, `Cell`, `MergedCell`, `TableTitle`, `TableFooter`

```ts
class Row {
  get nCells(): number
  get parentTable(): Table
  get text(): string
  iterCells(): Iterable<Cell | MergedCell>
  listCells(): Array<Cell | MergedCell>
  getConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
  getOcrConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
  str(): string
}
```

`Row.text` joins cell text with tabs. `Row.str()` concatenates each cell string wrapped in square brackets, e.g. `[cell text][next cell]`. `parentTable` links back to the owning table.

```ts
class Cell {
  get rowIndex(): number
  get columnIndex(): number
  get rowSpan(): number
  get columnSpan(): number
  get confidence(): number
  set confidence(newVal: number)
  get parentTable(): Table
  getOcrConfidence(aggMethod: AggregationMethod = AggregationMethod.Mean): number | null
  hasEntityTypes(entityType: ApiTableCellEntityType | ApiTableCellEntityType[]): boolean | null
  html(): string
  str(): string
}
```

`Cell.confidence` writes through to the raw `CELL` block. `hasEntityTypes(...)` returns `null` when the block has no `EntityTypes`, `true` if any requested type is present, and `false` otherwise. Cell content can include `Word`, `SelectionElement`, and `Signature` wrappers. `Cell.html()` uses `<th>` for `ColumnHeader`, `SectionTitle`, or `Title` entity types, otherwise `<td>`, adding `colspan` and/or `rowspan` attributes when spans exceed 1. `Cell.str()` returns the cell text.

```ts
class MergedCell extends Cell {  // behaviorally: same cell API plus subcell access
  get nSubCells(): number
  listSubCells(): Cell[]
  iterSubCells(): Iterable<Cell>
}
```

`MergedCell.listContent()` and `iterContent()` concatenate content from the covered split cells in subcell order. Its HTML follows the same `<td>`/`<th>` rule and includes span attributes, for example `<td colspan="4">Previous Balance</td>` or `<td rowspan="2">2022-01-01</td>`.

`TableTitle` and `TableFooter` expose `confidence`, `text`, `html()`, and `str()`. Their `html()` returns escaped inner text only; table-level rendering decides whether that text becomes a caption or wrapper section. `TableTitle.str()` begins with `==== [Table header] ====`, and `TableFooter.str()` begins with `==== [Table footer] ====`.

### Component: C# table traversal

**Namespace:** `Amazon.Textract.Model`

The C# extension model exposes tables through parsed pages: `Page.Tables -> Table.Rows -> Row.Cells`.

```csharp
public class Table {
    public List<Row> Rows { get; set; }
    public Block Block { get; set; }
    public float Confidence { get; set; }
    public Geometry Geometry { get; set; }
    public string Id { get; set; }
}
public class Row { public List<Cell> Cells { get; set; } }
public class Cell {
    public int RowIndex { get; set; }
    public int RowSpan { get; set; }
    public int ColumnIndex { get; set; }
    public int ColumnSpan { get; set; }
    public List<dynamic> Content { get; set; }
    public Block Block { get; set; }
    public float Confidence { get; set; }
    public Geometry Geometry { get; set; }
    public string Id { get; set; }
    public string Text { get; set; }
}
```

`Cell.Text` is assembled from child `WORD` text with trailing spaces and `SELECTION_ELEMENT.SelectionStatus` values with comma-space formatting. `Row.ToString()` renders cells as `[cell]` segments, and `Table.ToString()` emits a table header plus each row’s string representation. The C# grouping follows Textract child relationship order and starts a new row when row indexes advance; callers should not rely on additional sorting beyond the order provided in the response relationships.

## Reading-order text reconstruction

This ability provides page-level utilities for rebuilding OCR text in a more natural reading sequence than raw Textract `LINE` block order, with a Layout-aware JavaScript/TypeScript path and simpler column-assignment helpers in Python and C#.

### Component: JS/TS page reading-order APIs

**Import Path:** canonical public package-root import:
```ts
import { TextractDocument, Page, ReadingOrderLayoutMode, HeuristicReadingOrderModelParams } from "amazon-textract-response-parser";
```
`Page` instances are normally obtained from `TextractDocument`; the reading-order symbols above are re-exported from the package root and should be available there.

#### Enum: `ReadingOrderLayoutMode`

```ts
const enum ReadingOrderLayoutMode {
  Auto = "AUTO",
  IgnoreLayout = "IGNORE_LAYOUT",
  RequireLayout = "REQUIRE_LAYOUT",
}
```

- `Auto`: use Textract Layout results when present, otherwise use local heuristics.
- `IgnoreLayout`: always use local heuristics, even when Layout blocks are present.
- `RequireLayout`: require Layout results and raise an `Error` if the page has none.

#### Interface: `HeuristicReadingOrderModelParams`

```ts
interface HeuristicReadingOrderModelParams {
  colHOverlapThresh?: number;
  colHMultilineUnionThresh?: number;
  paraVDistTol?: number;
  paraLineHeightTol?: number;
  paraIndentThresh?: number;
  useLayout?: ReadingOrderLayoutMode;
}
```

Defaults used by both reading-order methods:
- `colHOverlapThresh = 0.8`
- `colHMultilineUnionThresh = 0.7`
- `paraVDistTol = 0.7`
- `paraLineHeightTol = 0.3`
- `paraIndentThresh = 0`
- `useLayout = ReadingOrderLayoutMode.Auto`

#### Methods on `Page`

```ts
getLineClustersInReadingOrder({
  colHOverlapThresh = 0.8,
  colHMultilineUnionThresh = 0.7,
  paraVDistTol = 0.7,
  paraLineHeightTol = 0.3,
  paraIndentThresh = 0,
  useLayout = ReadingOrderLayoutMode.Auto,
}: HeuristicReadingOrderModelParams = {}): LineGeneric<Page>[][];

getTextInReadingOrder({
  colHOverlapThresh = 0.8,
  colHMultilineUnionThresh = 0.7,
  paraVDistTol = 0.7,
  paraLineHeightTol = 0.3,
  paraIndentThresh = 0,
  useLayout = ReadingOrderLayoutMode.Auto,
}: HeuristicReadingOrderModelParams = {}): string;
```

**Returns:**
- `getLineClustersInReadingOrder(...)` returns an array of clusters, where each cluster is an array of page line objects. Clusters represent paragraph-like groups or Layout items.
- `getTextInReadingOrder(...)` returns the same clusters as text, using exactly:
  - `"\n"` between lines inside one cluster;
  - `"\n\n"` between clusters;
  - no automatic trailing newline after the final cluster.

**Layout behavior:**
- When `page.hasLayout` is true and `useLayout` is not `ReadingOrderLayoutMode.IgnoreLayout`, `getLineClustersInReadingOrder()` follows the page layout model: one output cluster is produced for each item from `page.layout.listItems()`, in that order, and the cluster contents are that item’s `listTextLines()` result.
- Layout items are not filtered out just because they have no text lines. A Layout item with no text lines contributes an empty cluster, and that empty cluster still participates in `getTextInReadingOrder()` joining, which can create blank paragraph separators.
- This means reading-order reconstruction depends on the Layout component exposing `page.hasLayout`, `page.layout.listItems()`, and each layout item’s `listTextLines()` consistently.

**Heuristic behavior:**
- When Layout is absent, or when `useLayout` is `IgnoreLayout`, the method groups page lines into paragraph-like clusters and orders those clusters by inferred columns.
- The heuristic parameters tune column overlap, multi-line column matching, vertical line distance, line-height similarity, and optional indentation sensitivity.
- Observable ordering is column-wise approximate reading order: clusters are emitted by discovered column order, paragraphs within a column keep their encounter order, and lines inside each cluster keep the page line order used to build that cluster.

**Raises:**
- If `useLayout` is `ReadingOrderLayoutMode.RequireLayout` and the page has no Layout results, both methods raise an `Error` with message:
```text
Configured with useLayout=REQUIRE_LAYOUT, but Amazon Textract Layout analysis results not found on page <page id>
```
where `<page id>` is the page block id.

### Component: Python page helpers

**Import Path:**
```python
from trp import Page
```
`Page` objects are created by `trp.Document(...).pages[...]`.

#### Methods on `Page`

```python
def getLinesInReadingOrder(self): ...
def getTextInReadingOrder(self): ...
```

**`getLinesInReadingOrder()` contract:**
- Returns a Python `list` whose items are two-element lists shaped exactly as `[column_index, text]`.
- `column_index` is an integer assigned as columns are discovered while scanning `self._lines` in existing page order.
- `text` is the corresponding line’s text string.
- A line is assigned to the first existing column whose horizontal span/center overlap rule matches; otherwise a new column index is created.
- Before returning, the list is sorted only by `column_index`. Python’s stable sort preserves original encounter order among lines with the same column index.

**`getTextInReadingOrder()` contract:**
- Calls `getLinesInReadingOrder()` and concatenates the second element of each pair.
- Appends `"\n"` after every line, including the last returned line.
- Returns `""` when there are no lines.

### Component: C# page helpers

**Namespace:** `Amazon.Textract.Model` page model methods.

#### Methods on `Page`

```csharp
public List<IndexedText> GetLinesInReadingOrder()
public string GetTextInReadingOrder()
```

**Return schema:**
- `GetLinesInReadingOrder()` returns `List<IndexedText>`.
- `IndexedText` exposes `int ColumnIndex { get; set; }` and `string Text { get; set; }`.

**Behavior:**
- Column assignment uses the same kind of horizontal center/span overlap test as the Python helper: each line is assigned to the first matching existing column, or to a newly created column.
- Unlike the Python helper, the C# method does **not** sort the accumulated `IndexedText` entries before returning. The returned list remains in original line encounter order, with `ColumnIndex` recording the assigned column.
- `GetTextInReadingOrder()` concatenates `IndexedText.Text` in the returned list order and appends `"\n"` after every line, including the last one.

### Notes for callers

- For JS/TS documents with Textract Layout enabled, `ReadingOrderLayoutMode.Auto` delegates ordering to Layout item order and is the preferred high-level path.
- Use `ReadingOrderLayoutMode.IgnoreLayout` to benchmark or force heuristic behavior, and `RequireLayout` when missing Layout should be treated as an error.
- Use `getLineClustersInReadingOrder()` when downstream code needs paragraph/layout-element boundaries; use `getTextInReadingOrder()` when a formatted string with blank lines between clusters is sufficient.

## Schema serialization and geometry transforms

This Python ability is the `trp.trp2` schema-backed Textract model: it loads Textract JSON into mutable dataclasses, dumps them back to Textract-shaped dictionaries/JSON, and provides geometry, relationship traversal, and mutation helpers used by the post-processing pipeline.

### Component: Public imports and schema model

**Import Path:** canonical tested/public form is `import trp.trp2 as t2`. Symbol imports such as `from trp.trp2 import TDocument, TDocumentSchema` are also used by repository examples.

#### Schemas and dataclasses

```python
class BaseSchema(marshmallow.Schema): ...
class TPointSchema(BaseSchema): ...
class TBoundingBoxSchema(BaseSchema): ...
class TGeometrySchema(BaseSchema): ...
class TRelationshipSchema(BaseSchema): ...
class TBlockSchema(BaseSchema): ...
class TDocumentSchema(BaseSchema): ...
```

`BaseSchema` removes dumped fields whose value is `None`. It filters the key/value pairs at that schema level; dicts, lists, sets, tuples, ranges, and frozensets are preserved as values.

Schema field mapping follows Textract casing on dump/load:
- `TPointSchema`: `X` ↔ `x`, `Y` ↔ `y`.
- `TBoundingBoxSchema`: `Width` ↔ `width`, `Height` ↔ `height`, `Left` ↔ `left`, `Top` ↔ `top`.
- `TGeometrySchema`: `BoundingBox` ↔ `bounding_box`, `Polygon` ↔ `polygon`.
- `TRelationshipSchema`: `Type` ↔ `type`, `Ids` ↔ `ids`.
- `TBlockSchema`: `BlockType`, `Geometry`, `Id`, `Relationships`, `Confidence`, `Text`, `ColumnIndex`, `ColumnSpan`, `EntityTypes`, `Page`, `RowIndex`, `RowSpan`, `SelectionStatus`, `TextType`, `Custom`, and `Query` map to `TBlock` attributes `block_type`, `geometry`, `id`, `relationships`, `confidence`, `text`, `column_index`, `column_span`, `entity_types`, `page`, `row_index`, `row_span`, `selection_status`, `text_type`, `custom`, and `query`. `Query` contains `Text` ↔ `text` and `Alias` ↔ `alias`.
- `TDocumentSchema`: top-level `DocumentMetadata`, `Blocks`, `AnalyzeDocumentModelVersion`, `DetectDocumentTextModelVersion`, `StatusMessage`, `Warnings`, `JobStatus`, `NextToken`, `ResponseMetadata`, and `Custom` map to the corresponding `TDocument` attributes. Unknown top-level fields are excluded on load.

`Custom` payloads are preserved through `TDocumentSchema().dump(...)`/`dumps(...)`, which allows downstream `trp.Document(...)` parsing to see custom page or block metadata.

### Component: Geometry primitives and transforms

**Import Path:** `import trp.trp2 as t2` (use as `t2.TPoint`, `t2.TBoundingBox`, `t2.TGeometry`)

```python
class TPoint:
    def __init__(self, x: float, y: float) -> None: ...
    def scale(self, doc_width, doc_height) -> None: ...
    def ratio(self, doc_width, doc_height) -> None: ...
    def to_list(self) -> list[float]: ...
    def rotate(self, origin_x: float = 0.5, origin_y: float = 0.5, degrees: float = 180, force_limits: bool = True) -> "TPoint": ...
```

`scale()` and `ratio()` mutate `x`/`y` in place and return `None`. `to_list()` returns `[x, y]`. `rotate()` mutates and returns `self`; by default it clamps both coordinates into `[0, 1]`, while `force_limits=False` leaves unrestricted rotated values.

```python
class TBoundingBox:
    def __init__(self, height: float, width: float, left: float, top: float) -> None: ...
    @property
    def points(self) -> list[TPoint]: ...
    @property
    def bottom(self) -> float: ...
    @property
    def right(self) -> float: ...
    @property
    def centre(self) -> TPoint: ...
    def scale(self, doc_width, doc_height) -> None: ...
    def ratio(self, doc_width, doc_height) -> None: ...
    def to_list(self) -> list[float]: ...
    def union(self, bbox: "TBoundingBox") -> "TBoundingBox": ...
    def rotate(self, origin: TPoint = TPoint(0, 0), degrees: float = 180) -> "TBoundingBox": ...
```

`points` returns the four corners as top-left, top-right, bottom-left, bottom-right. `to_list()` returns `[width, height, left, top]`. `scale()`/`ratio()` mutate in place and return `None`. `union()` returns a new smallest enclosing box. `rotate()` mutates the box to the axis-aligned bounds of its rotated corners and returns `self`.

```python
class TGeometry:
    bounding_box: TBoundingBox
    polygon: list[TPoint]
    def scale(self, doc_width=None, doc_height=None) -> None: ...
    def ratio(self, doc_width=None, doc_height=None) -> None: ...
    def rotate(self, origin: TPoint = TPoint(0, 0), degrees: float = 180.0) -> None: ...
```

`TGeometry.scale()` and `ratio()` mutate the bounding box and every polygon point. `TGeometry.rotate()` mutates in place and returns `None`; its bounding box uses the supplied `degrees`, while polygon points are rotated around the supplied origin using the point-rotation default angle.

### Component: Blocks, relationships, and lookup

**Import Path:** `import trp.trp2 as t2` (use as `t2.TBlock`, `t2.TRelationship`, `t2.TDocument`, `t2.TextractBlockTypes`, `t2.TextractEntityTypes`)

```python
class TRelationship:
    type: str = None
    ids: list[str] = None
```

```python
class TBlock:
    geometry: TGeometry = None
    id: str = None
    block_type: str = ""
    relationships: list[TRelationship] = None
    confidence: float = None
    text: str = None
    column_index: int = None
    column_span: int = None
    entity_types: list[str] = None
    page: int = None
    row_index: int = None
    row_span: int = None
    selection_status: str = None
    text_type: str = None
    custom: dict = None
    query: TQuery = None

    def get_relationships_for_type(self, relationship_type="CHILD") -> TRelationship | None: ...
    def add_ids_to_relationships(self, ids: list[str], relationships_type: str = "CHILD") -> None: ...
    def rotate(self, origin=TPoint(0.5, 0.5), degrees: float = 180) -> None: ...
```

`TBlock` equality and hashing are based on `id`. `get_relationships_for_type()` returns the first matching relationship or `None`. `add_ids_to_relationships()` creates the relationship list/type when needed and appends only IDs not already present in that relationship.

```python
class TDocument:
    def block_id_map(self, block_type: TextractBlockTypes | None = None) -> dict[str, int]: ...
    def block_map(self, block_type: TextractBlockTypes | None = None) -> dict[str, TBlock]: ...
    @property
    def pages(self) -> list[TBlock]: ...
    def find_block_by_id(self, id: str) -> TBlock | None: ...
    def get_block_by_id(self, id: str) -> TBlock: ...
    def relationships_recursive(self, block: TBlock) -> set[TBlock]: ...
```

After loading or after replacing `blocks`, the document must maintain ID indexes for these lookup helpers. `block_id_map()` and `block_map()` return all blocks when `block_type` is omitted; with an enum, they index by the enum `.name` and raise `KeyError` if no map exists for that type. `pages` returns `PAGE` `TBlock`s sorted by their `page` value. `find_block_by_id()` returns the block for a resolved nonzero index and `None` when absent; an ID stored at index `0` is also treated as not found. `get_block_by_id()` raises `ValueError(f"no block for id: {id}")` when `find_block_by_id()` does not return a block. `relationships_recursive()` returns all recursively related descendant blocks as a set; mutators must refresh any cached traversal state.

### Component: Selection and text helpers

```python
@staticmethod
def TDocument.filter_blocks_by_type(block_list: list[TBlock], textract_block_type: list[TextractBlockTypes] = None) -> list[TBlock]: ...
def get_blocks_by_type(self, block_type_enum: TextractBlockTypes = None, page: TBlock = None) -> list[TBlock]: ...
def get_child_relations(self, page: TBlock): ...
def tables(self, page: TBlock) -> list[TBlock]: ...
def forms(self, page: TBlock = None) -> list[TBlock]: ...
def keys(self, page: TBlock = None) -> list[TBlock]: ...
def signatures(self, page: TBlock) -> list[TBlock]: ...
def queries(self, page: TBlock) -> list[TBlock]: ...
def get_answers_for_query(self, block: TBlock) -> list[TBlock]: ...
def get_query_answers(self, page: TBlock) -> list[list[str]]: ...
def get_key_by_name(self, key_name: str) -> list[TBlock]: ...
def get_blocks_for_relationships(self, relationship: TRelationship = None) -> list[TBlock]: ...
def value_for_key(self, key: TBlock) -> list[TBlock]: ...
@staticmethod
def get_text_for_tblocks(tblocks: list[TBlock]) -> str: ...
def lines(self, page: TBlock) -> list[TBlock]: ...
```

`filter_blocks_by_type()` matches block `block_type` strings against the supplied enum names and returns `[]` when no type list is supplied. `get_blocks_by_type()` returns all document blocks in document order when `page` is omitted, optionally filtered by block type; with a page, it uses recursive relationships, optionally filtered. `forms()` returns `KEY_VALUE_SET` blocks; `keys()` narrows those to entity type `KEY`. `get_answers_for_query()` follows `ANSWER` relationships and returns the referenced answer blocks. `get_query_answers()` returns rows `[query_text, query_alias, answer_text]`, using `""` for unanswered queries. `value_for_key()` returns the child/content blocks of linked VALUE blocks, not the VALUE `KEY_VALUE_SET` blocks themselves. `get_text_for_tblocks()` joins all `text` values with spaces, then appends joined `selection_status` values. `lines()` follows a page’s direct `CHILD` relationship and returns direct child blocks whose `block_type == "LINE"`.

### Component: Document mutation helpers

```python
def add_block(self, block: TBlock, page: TBlock = None) -> None: ...
def delete_blocks(self, block_id: list[str]) -> None: ...
def rotate(self, page: TBlock, degrees: float, origin: TPoint = TPoint(x=0.5, y=0.5)) -> None: ...
@staticmethod
def create_geometry_from_blocks(values: list[TBlock]) -> TGeometry | None: ...
def add_virtual_block(self, text: str, page_block: TBlock, text_type="VIRTUAL") -> TBlock: ...
def add_key_values(self, key_name: str, values: list[TBlock], page_block: TBlock) -> TBlock: ...
def add_virtual_key_for_existing_key(self, key_name: str, existing_key: TBlock, page_block: TBlock) -> TBlock | None: ...
def merge_tables(self, table_array_ids: list[list[str]]) -> None: ...
def link_tables(self, table_array_ids: list[list[str]]) -> None: ...
```

`add_block()` mutates the document. It auto-generates `block.id` when missing, initializes `blocks` when needed, appends a block only when its ID is not already found by lookup, updates indexes, and appends the block ID to the selected page’s `CHILD` relationship. If `page` is omitted, the first `pages` entry is used. `delete_blocks()` removes blocks by ID, rebuilds indexes, and refreshes traversal state.

`rotate()` rotates every recursively related block under `page`, mutates in place, and returns `None`. It raises `ValueError("need a page to rotate")` when `page` is missing and `ValueError("need degrees to rotate")` when `degrees` is falsy.

`create_geometry_from_blocks()` builds a synthetic geometry from input blocks that have bounding boxes, or returns `None` if none do. Its polygon order is `[xmin,ymin]`, `[xmax,ymin]`, `[xmax,ymax]`, `[xmin,ymax]`; the synthetic bounding box uses `left=xmin`, `top=ymin`, `width=ymax-ymin`, and `height=xmax-xmin`.

`add_virtual_block()` creates a `WORD` block with confidence `99`, text type defaulting to `"VIRTUAL"`, zero geometry, adds it to the page, and returns it. `add_key_values()` raises `ValueError("need values and key_name")` when `key_name` is falsy. If `values` is empty, it creates an empty virtual word first. Every supplied value block must already exist in the document or it raises `ValueError("value blocks to add have to already exist. Use add_word_block for new ones.")`. The method creates a VALUE block related to the value content, a virtual WORD for the key text, a KEY block related to both, adds them to the appropriate page, and returns the new KEY block; if the first value block has a `page` number, that page overrides the supplied `page_block`.

`add_virtual_key_for_existing_key()` only operates on an existing `KEY_VALUE_SET` block whose entity types include `"KEY"`; it copies that key’s value content into `add_key_values(...)`. Otherwise it logs a warning and returns `None`.

`merge_tables()` requires each merge group to contain at least two table IDs, otherwise it raises `ValueError("no parent and child tables given")`. Missing table IDs surface through `get_block_by_id()` as `ValueError("no block for id: ...")`; a non-`TBlock` parent raises `ValueError("parent table is invalid")`. Merge mode appends child table cell IDs to the parent table’s `CHILD` relationship, shifts child cell row indexes by the parent’s last row, deletes merged child table blocks, rebuilds indexes, and refreshes traversal state. `link_tables()` preserves table blocks and writes `custom['next_table']` and/or `custom['previous_table']` on linked `TABLE` blocks; it also raises `ValueError("no parent and child tables given")` for undersized groups and refreshes traversal state.

## Document post-processing pipeline

This Python ability provides reusable post-processing stages for schema-backed `trp.trp2.TDocument` objects after Textract JSON has been deserialized. The stages mutate the supplied document in place and return that same object, so callers can reorder blocks, add `Custom` metadata, enrich form OCR confidence, or merge/link multi-page tables before serializing with `TDocumentSchema` or converting to the classic `trp.Document` model.

### Component: Block ordering stages

**Import Path:** `from trp.t_pipeline import order_blocks_by_geo, order_blocks_by_geo_x_y`

#### Function: `order_blocks_by_geo`

**Signature:**
```python
def order_blocks_by_geo(t_document: t2.TDocument) -> t2.TDocument
```

**Behavior:**
- Rebuilds `t_document.blocks` page by page, using the current `t_document.pages` sequence; it does not independently reorder pages.
- For each page, the `PAGE` block is emitted first, followed by that page’s recursively related blocks sorted top-to-bottom by `geometry.bounding_box.top`.
- Blocks without usable geometry sort after normal page content using a fallback top position.
- Calls `t_document.__post_init__()` after replacing `blocks`, so ID/type lookup maps reflect the new order.
- Returns the same `TDocument` instance that was passed in.

#### Function: `order_blocks_by_geo_x_y`

**Signature:**
```python
def order_blocks_by_geo_x_y(t_document: t2.TDocument) -> t2.TDocument
```

**Behavior:**
- Rebuilds `t_document.blocks` in the same page sequence as `t_document.pages`, keeping each `PAGE` block before its related content.
- Orders content top-to-bottom, and for blocks judged to be on the same virtual row, left-to-right by `geometry.bounding_box.left`.
- Row grouping is constrained so incompatible block types, and incompatible entity-type sets when present, are not combined into the same row.
- Calls `t_document.__post_init__()` and returns the same `TDocument` instance.

### Component: Orientation metadata enrichment

**Import Path:** `from trp.t_pipeline import add_orientation_to_blocks, add_page_orientation`

#### Function: `add_orientation_to_blocks`

**Signature:**
```python
def add_orientation_to_blocks(t_document: t2.TDocument) -> t2.TDocument
```

**Behavior:**
- Adds per-block orientation metadata to every block that has `geometry.polygon`, including `PAGE` blocks when they have polygons.
- The exact Python attribute written is `block.custom['Orientation']`; after schema dump this appears under `Custom -> Orientation`.
- Orientation is derived from the first edge of the polygon and is expressed in degrees using an atan2-style convention in the range `-180 < value < 180`; values may therefore be negative.
- Blocks without a polygon are left unchanged.
- If `block.custom` already exists, the `Orientation` key is added or overwritten without discarding other custom entries; otherwise a new custom dict is created.
- Returns the same `TDocument` instance.

#### Function: `add_page_orientation`

**Signature:**
```python
def add_page_orientation(t_document: t2.TDocument) -> t2.TDocument
```

**Behavior:**
- For each page block, gathers child `WORD` and `LINE` blocks with usable polygons and computes the rounded modal orientation in degrees.
- Stores the result under the exact key `page.custom['PageOrientationBasedOnWords']`; after schema dump this appears under `Custom -> PageOrientationBasedOnWords` on the `PAGE` block.
- Uses the same signed atan2-style degree convention as block orientation. For example, content rotated like 270 degrees is represented around `-90`, not normalized to `270`.
- Existing page custom data is preserved; this key is added or overwritten in the existing dict, or a new dict is created if needed.
- Returns the same `TDocument` instance.
- Requires at least one qualifying child `WORD` or `LINE` polygon per page; if no modal value can be computed, the underlying statistics error is allowed to propagate.

### Component: Form OCR-confidence enrichment

**Import Path:** `from trp.t_pipeline import add_kv_ocr_confidence`

#### Function: `add_kv_ocr_confidence`

**Signature:**
```python
def add_kv_ocr_confidence(t_document: t2.TDocument) -> t2.TDocument
```

**Behavior:**
- Iterates each page’s form-related `KEY_VALUE_SET` blocks as returned by `t_document.forms(page=page_block)`. Both KEY and VALUE blocks can receive OCR-confidence metadata when they are present in that traversal and have qualifying children.
- For each key/value block, reads its child OCR blocks and includes only child blocks whose `confidence` value is truthy.
- When at least one confidence contributes, writes the exact nested custom schema:
  ```python
  block.custom['OCRConfidence'] = {'mean': <float>, 'min': <float>}
  ```
  which serializes as `Custom -> OCRConfidence -> mean/min`.
- If there are no child relations or no child blocks with truthy confidence, no `OCRConfidence` key is added.
- Existing custom entries on the key/value block are preserved; only the `OCRConfidence` key is added or overwritten.
- Returns the same `TDocument` instance.

### Component: Multi-page table merge/link pipeline

**Import Paths:**
- `from trp.t_pipeline import pipeline_merge_tables`
- `from trp.t_tables import MergeOptions, HeaderFooterType`

#### Enums: `MergeOptions`, `HeaderFooterType`

`MergeOptions` controls what happens to discovered table chains:
- `MergeOptions.MERGE`: physically merge continuation tables into the first table in each chain.
- `MergeOptions.LINK`: keep tables separate and add navigation metadata.

`HeaderFooterType` controls how much of the top/bottom page area is ignored by the default continuation-table validation:
- `HeaderFooterType.NONE = 0`
- `HeaderFooterType.NARROW = 0.5`
- `HeaderFooterType.NORMAL = 1`

#### Function: `pipeline_merge_tables`

**Signature:**
```python
def pipeline_merge_tables(
    t_document: t2.TDocument,
    merge_options: MergeOptions = MergeOptions.MERGE,
    customer_function: Callable = None,
    header_footer_type: HeaderFooterType = HeaderFooterType.NONE,
    accuracy_percentage: float = 98,
) -> t2.TDocument
```

**Parameters:**
- `t_document`: schema-backed document to mutate.
- `merge_options`: selects merge or link behavior; defaults to `MergeOptions.MERGE`.
- `customer_function`: optional callback invoked exactly as `customer_function(t_document)`. It must return `List[List[str]]`, where each inner list is an ordered chain of table block IDs and the first ID is the parent/primary table.
- `header_footer_type`: default validation setting used only when `customer_function` is not supplied; defaults to `HeaderFooterType.NONE`.
- `accuracy_percentage`: default validation threshold; defaults to `98`.

**Behavior:**
- If a callback is provided, its returned table-ID chains are used directly. Otherwise the built-in grouping routine scans adjacent pages, compares the last table of the current page with the first table of the next page, and returns zero or more ordered table-ID chains based on intervening content, compatible column/header content, and similar table dimensions.
- With `MergeOptions.MERGE`, delegates to `t_document.merge_tables(table_id_chains)`. The observable effect is that the parent table gains the child table’s cell relationship IDs, child cell row indexes are offset so they continue after the parent’s last row, and merged child table blocks are removed from the document.
- With `MergeOptions.LINK`, delegates to `t_document.link_tables(table_id_chains)`. Linked `TABLE` blocks keep their geometry and receive `custom['next_table']` and/or `custom['previous_table']` entries pointing to neighboring table IDs; this is the underlying `TDocument` link-table schema, not a separate pipeline-only schema.
- If `merge_options` is neither `MergeOptions.MERGE` nor `MergeOptions.LINK`, no merge/link operation is applied after group discovery and the same document is returned.
- If any merge/link group has fewer than two table IDs, the delegated `TDocument` method raises `ValueError("no parent and child tables given")`.
- Returns the same `TDocument` instance after any mutation.

The table pipeline relies on the same schema-backed block relationships and classic page/table interpretation used elsewhere in the parser, so documents transformed here remain compatible with later `TDocumentSchema().dump(...)` and `trp.Document(...)` workflows.

## Pipeline command-line tool

The Python package includes a thin stdin/stdout executable for applying the schema-backed post-processing pipeline to Textract JSON from a shell. The CLI is glue over `trp.trp2.TDocumentSchema` and the pipeline stages documented in the post-processing section: it selects stages by command-line name, reads JSON from standard input, mutates a `TDocument`, and writes serialized JSON to standard output.

### Component: Executable and package entry

**Executable path:** `src-python/bin/amazon-textract-pipeline`
**Installed script name:** `amazon-textract-pipeline` via `scripts=['bin/amazon-textract-pipeline']` in the Python package setup.

The script is a top-level executable script, not an exported library function. Running it evaluates its imports, argument parser, stdin read, pipeline calls, and final print at module level. For the script to start, `from trp import __version__` must succeed; the CLI also imports `TDocumentSchema` from `trp.trp2` and the selected transformation functions from `trp.t_pipeline`.

### Component: Command-line arguments

#### `--components`

Effective invocation form:

```bash
amazon-textract-pipeline --components <component-name> [<component-name> ...]
```

`--components` is required and accepts one or more values. The accepted component strings are exactly:

- `add_page_orientation`
- `order_blocks_by_geo`
- `merge_tables`
- `kv_ocr_confidence`

Argument validation is performed by normal `argparse` `choices` and `required=True` handling. Missing `--components` or an invalid component name exits with the standard argparse usage error before stdin is read or any pipeline work begins. The internal `TPipelineComponents` enum is only a script-local way to normalize these strings; it is not a public import contract.

#### `--version`

The version flag uses argparse’s `version` action with the template:

```text
%(prog)s {trp.__version__}
```

For the installed executable, stdout is therefore shaped like:

```text
amazon-textract-pipeline 1.0.2
```

where the numeric value is whatever `trp.__version__` exposes at runtime. `--version` exits through argparse and does not read stdin.

### Component: Execution lifecycle and stage ordering

The CLI lifecycle is fixed:

1. Parse command-line arguments.
2. Convert the selected component names to the script’s internal component identifiers.
3. Read stdin with `json.load(sys.stdin)`.
4. Deserialize with `TDocumentSchema().load(...)`.
5. Apply selected stages by membership in a fixed canonical order.
6. Serialize with `TDocumentSchema().dumps(t_doc)`.
7. Emit the serialized string with `print(...)`.

User-supplied component order does not control execution order. If multiple names are supplied, the script checks membership and runs selected stages in this canonical sequence:

1. `order_blocks_by_geo` → calls the block-ordering pipeline stage.
2. `add_page_orientation` → calls the page-orientation enrichment stage.
3. `merge_tables` → calls `pipeline_merge_tables(t_doc)` with no explicit optional arguments.
4. `kv_ocr_confidence` → calls the key/value OCR-confidence enrichment stage.

Because `merge_tables` is invoked with no optional arguments, it uses the pipeline function’s defaults: merge mode rather than link mode, no customer function, no ignored header/footer band, and `accuracy_percentage=98`.

### Component: Input, output, and failures

The script layer accepts whatever JSON value `json.load(sys.stdin)` returns and passes it directly to `TDocumentSchema().load(...)`; schema compatibility is enforced by the schema layer, not by a separate CLI-side type check. The output payload is exactly the JSON string returned by `TDocumentSchema().dumps(t_doc)`, written to stdout using `print`, so normal trailing-newline behavior applies.

The executable does not install custom exception handling around JSON decoding, schema loading, or pipeline execution. JSON parse errors, schema validation/loading errors, and downstream pipeline exceptions propagate normally and terminate the process according to Python’s default behavior.

### Component: CLI-visible stage effects

The detailed behavior of `order_blocks_by_geo`, `add_page_orientation`, `pipeline_merge_tables`, and `add_kv_ocr_confidence` belongs to the document post-processing pipeline API. At the CLI level, the important observable mapping is:

- `order_blocks_by_geo` rewrites block order in the serialized Textract response.
- `add_page_orientation` adds page orientation metadata under the page block’s `Custom` payload using the key `PageOrientationBasedOnWords`.
- `merge_tables` applies the default multi-page table merge workflow, so continuation tables are physically merged when the default validations identify merge groups.
- `kv_ocr_confidence` adds OCR confidence summaries to eligible `KEY_VALUE_SET` blocks under `Custom.OCRConfidence` with nested `mean` and `min` values.

Example invocations:

```bash
amazon-textract-pipeline --components add_page_orientation
amazon-textract-pipeline --components merge_tables
amazon-textract-pipeline --components kv_ocr_confidence
amazon-textract-pipeline --components order_blocks_by_geo add_page_orientation kv_ocr_confidence
```

## Layout-aware document analysis

The JS/TS parser turns Amazon Textract `LAYOUT_*` blocks into a semantic page layout model for titles, section headers, headers, footers, paragraphs, lists, figures, page numbers, key-value regions, and table regions. Layout items preserve access to their underlying text lines and can reconcile layout regions to the same parsed form fields and table objects exposed elsewhere in the document model.

### Component: Public JS/TS layout exports

**Import Path:** `import { TextractDocument, Page, ReadingOrderLayoutMode, HeuristicReadingOrderModelParams, HeaderFooterSegmentModelParams, Layout, LayoutFigure, LayoutFooter, LayoutHeader, LayoutKeyValue, LayoutList, LayoutPageNumber, LayoutSectionHeader, LayoutTable, LayoutText, LayoutTitle, ILayoutItem } from "amazon-textract-response-parser"`

The package root exports the concrete `Page`-bound layout classes above. The source modules also expose generic layout base classes for repository-internal typing, but user-facing code should normally use the concrete package-root names.

### Component: Page and document layout access

#### Class: `Page`

```ts
class Page {
  get layout(): Layout
  get hasLayout(): boolean
  getLineClustersInReadingOrder(opts?: HeuristicReadingOrderModelParams): Line[][]
  getTextInReadingOrder(opts?: HeuristicReadingOrderModelParams): string
  html(): string
}
```

- `page.layout` is always a `Layout` collection object, even when no Textract Layout results are present.
- `page.hasLayout` is exactly `page.layout.nItemsTotal > 0`.
- `ReadingOrderLayoutMode` values are `Auto = "AUTO"`, `IgnoreLayout = "IGNORE_LAYOUT"`, and `RequireLayout = "REQUIRE_LAYOUT"`.
- Reading-order methods default to `useLayout = ReadingOrderLayoutMode.Auto`. When layout is available and not ignored, `getLineClustersInReadingOrder()` returns `page.layout.listItems().map((item) => item.listTextLines())`; note that `listItems()` defaults to deep traversal. `getTextInReadingOrder()` joins lines within each cluster with `"\n"` and clusters with `"\n\n"`.
- If layout is absent and `useLayout === ReadingOrderLayoutMode.RequireLayout`, reading-order methods throw `Error("Configured with useLayout=${useLayout}, but Amazon Textract Layout analysis results not found on page ${page.id}")`.
- `page.html()` returns `page.layout.html()` when layout is present. Without layout it throws exactly `Error("Page.html() is not yet implemented for results where Textract LAYOUT was not enabled")`.

`HeuristicReadingOrderModelParams` also includes `colHOverlapThresh`, `colHMultilineUnionThresh`, `paraVDistTol`, `paraLineHeightTol`, and `paraIndentThresh`; the heuristic behavior is part of the reading-order API. `HeaderFooterSegmentModelParams` is exported with the broader page diagnostics surface and has optional `maxMargin` and `minGap` fields.

#### Class: `TextractDocument`

```ts
class TextractDocument {
  html(): string
}
```

`TextractDocument.html()` renders every page through `page.html()` and wraps the result in the exact outer structure:

```html
<!DOCTYPE html>
<html>
<body>
	<div class="page">
		...
	</div>
</body>
</html>
```

Multiple page `<div class="page">...</div>` blocks are newline-joined inside `<body>` and indented with tabs. Because it delegates to `Page.html()`, any page without layout causes the same `Page.html()` error.

### Component: Layout collection and shared item contract

#### Class: `Layout`

```ts
class Layout {
  get nItems(): number
  get nItemsDirect(): number
  get nItemsTotal(): number
  get parentPage(): Page
  get text(): string
  iterItems(opts?: { deep?: boolean }): Iterable<ILayoutItem>
  listItems(opts?: { deep?: boolean }): ILayoutItem[]
  html(): string
  str(): string
}
```

- `nItems` is a deprecated alias of `nItemsTotal`.
- `nItemsTotal` counts every parsed layout block on the page, including nested layout children.
- `nItemsDirect` counts only top-level layout items.
- `listItems()` and `iterItems()` default to `{ deep: true }`; with `{ deep: false }`, nested child layout items are filtered out.
- Aggregate renderers use only top-level items: `text` joins `listItems({ deep: false }).map(item => item.text)` with `"\n\n"`; `html()` joins top-level `item.html()` with `"\n"`; `str()` joins top-level `item.str()` with `"\n\n"` between the wrappers:
  ```text

  #### BEGIN PAGE LAYOUT #################
  ...
  #### END PAGE LAYOUT   #################

  ```
  This top-level-only rule prevents nested `LAYOUT_TEXT` children of a `LAYOUT_LIST` from being duplicated in aggregate output.

#### Interface: `ILayoutItem`

All concrete layout items expose `id`, `blockType`, `confidence` on a 0–100 layout-model scale, `geometry`, `parentLayout`, `parentPage`, `nLayoutChildrenDirect`, `nLayoutChildrenTotal`, `iterLayoutChildren(opts?)`, `listLayoutChildren(opts?)`, `nTextLines`, `iterTextLines()`, `listTextLines()`, `text`, `html()`, and `str()`. Content-bearing items also expose `nContentItems`, `iterContent()`, and `listContent()` consistently with their content model.

### Component: Concrete semantic layout items

For line-container items (`LayoutText`, `LayoutTitle`, `LayoutSectionHeader`, `LayoutHeader`, `LayoutFooter`, `LayoutFigure`, `LayoutPageNumber`, `LayoutKeyValue`, and `LayoutTable`), content is child `Line` objects; `text` is their line text joined with `"\n"`; `listTextLines()` is equivalent to `listContent()`.

Exact rendering contracts for the concrete item types:

- `LayoutText.html()` returns `<p>\n${tabIndentedEscapedText}\n</p>` and `LayoutText.str()` equals `text`.
- `LayoutTitle.html()` returns `<h1>\n${tabIndentedEscapedText}\n</h1>` and `str()` returns `"\n\n${text}\n${"=" repeated text.length}\n"`.
- `LayoutSectionHeader.html()` returns `<h2>\n${tabIndentedEscapedText}\n</h2>` and `str()` returns `"\n${text}\n${"-" repeated text.length}\n"`.
- `LayoutHeader.html()` returns `<div class="header-el">\n${tabIndentedEscapedText}\n</div>` and `str()` returns `---- Header text ----\n${text}\n---------------------`.
- `LayoutFooter.html()` returns `<div class="footer-el">\n${tabIndentedEscapedText}\n</div>` and `str()` returns `---- Footer text ----\n${text}\n---------------------`.
- `LayoutPageNumber.html()` returns `<div class="page-num">\n${tabIndentedEscapedText}\n</div>` and `str()` returns `---- Page number: ${text}`.
- `LayoutFigure.html()` returns `<div class="figure"></div>` when `text` is empty; otherwise `<div class="figure">\n${tabIndentedEscapedText}\n</div>`. `str()` returns `#### Figure ####\n${text}${text ? "\n" : ""}################`.

`tabIndentedEscapedText` means HTML-escaped item text with each non-empty line prefixed by one tab.

#### Class: `LayoutList`

```ts
class LayoutList {
  get nContentItems(): number
  iterContent(): Iterable<LayoutText>
  listContent(): LayoutText[]
  iterTextLines(): Iterable<Line>
  listTextLines(): Line[]
  get text(): string
  html(): string
  str(): string
}
```

`LayoutList` content consists of child `LayoutText` items, not raw lines. `listTextLines()` recursively flattens each child `LayoutText` content into `Line` objects. `text` is one bullet per child, joined with `"\n"`, where each child renders as `"  - "` plus the child text and any subsequent lines indented by four spaces. `str()` returns exactly the same value as `text`. `html()` returns `<ul>\n${tabIndentedListItems}\n</ul>`, with one `<li>${child.html()}</li>` per content item.

### Component: Layout reconciliation with forms and tables

#### Class: `LayoutKeyValue`

```ts
class LayoutKeyValue {
  iterFields(): Iterable<Field>
  listFields(): Field[]
  html(): string
  str(): string
}
```

`listFields()` returns the page-owned parsed `Field` objects whose key/value content overlaps this layout region, in first-overlap order. The same field is returned at most once; if Textract FORMS analysis was not enabled, it returns `[]`. `iterFields()` yields the same objects in the same order. `html()` wraps content as `<div class="key-value">\n${tabIndentedInnerContent}\n</div>`: unmatched words remain as escaped word HTML, matched `field.html()` is inserted once at the first overlapping word, and later words already consumed by that field are suppressed. `str()` returns `---- Key-value ----\n${text}\n-------------------`.

#### Class: `LayoutTable`

```ts
class LayoutTable {
  iterTables(): Iterable<Table>
  listTables(): Table[]
  html(): string
  str(): string
}
```

`listTables()` returns the page-owned parsed `Table` objects whose title/cell/footer content overlaps this layout region, in first-overlap order and without duplicates. If Textract TABLES analysis was not enabled, it returns `[]`. `iterTables()` yields the same objects in order. `html()` wraps content as `<div class="table">\n${tabIndentedInnerContent}\n</div>`: unmatched words remain as escaped word HTML, matched `table.html()` is inserted once at the first overlapping word, and later words already consumed by that table are suppressed. `str()` returns exactly:

```text
|==== Table (structure unknown) ====|
${text}
|==================================|
```

The returned `Field` and `Table` objects are the same page-level parser objects documented in the forms and table sections, not copies.

## Semantic rendering and page diagnostics

The JS/TS parser can render parsed Textract content as semantic HTML and expose page diagnostics for header/footer segmentation, reading-order-aware sections, and dominant word orientation. These APIs are package-level exports and build on the same layout and reading-order contracts documented for the JS/TS document model.

### Component: Public rendering imports and escaping

**Import Path:** `import { escapeHtml, Page, TextractDocument, HeaderFooterSegmentModelParams, HeuristicReadingOrderModelParams, Layout, LayoutHeader, LayoutFooter, LayoutFigure, LayoutPageNumber, LayoutSectionHeader, LayoutText, LayoutTitle, Line, Word, SelectionElement, Signature } from "amazon-textract-response-parser"`

#### Function: `escapeHtml`

**Signature:**
```ts
function escapeHtml(str: string, { forAttr = false }: IEscapeHtmlOpts = {}): string
```

Escapes text for generated HTML while preserving all characters not explicitly targeted.

- Default text-node mode escapes only `&`, `<`, and `>` to `&amp;`, `&lt;`, and `&gt;`; quotes are left unchanged.
- Attribute mode (`{ forAttr: true }`) also escapes `'` and `"` to `&#39;` and `&quot;`.

For example, default escaping of `A "fun" example & a 'great' function >_< !?` yields `A "fun" example &amp; a 'great' function &gt;_&lt; !?`, while attribute escaping yields `A &quot;fun&quot; example &amp; a &#39;great&#39; function &gt;_&lt; !?`.

### Component: Semantic HTML rendering

#### Low-level renderable content

**Signatures:**
```ts
class Word { html(): string }
class Line { html(): string }
class SelectionElement { html(): string }
class Signature { html(): string }
```

- `Word.html()` and `Line.html()` return the object text after `escapeHtml(...)` in default text-node mode.
- `SelectionElement.html()` returns exactly `<input type="checkbox" disabled checked />` when `selectionStatus` is selected, and exactly `<input type="checkbox" disabled />` otherwise.
- `Signature.html()` returns exactly `<input class="signature" type="text" disabled value="[SIGNATURE]"/>`.

#### Class: `Page`

**Signature:**
```ts
class Page {
  html(): string
}
```

`Page.html()` renders one page by delegating to the page’s layout collection when `page.hasLayout` is true. It returns `page.layout.html()`, preserving the layout model’s ordering and semantic tags. If the page has no Textract Layout results, it throws:
```ts
Error("Page.html() is not yet implemented for results where Textract LAYOUT was not enabled")
```

The broader layout renderer supplies the concrete semantic elements used by `Page.html()`: for example `LayoutText` renders `<p>`, `LayoutTitle` renders `<h1>`, `LayoutSectionHeader` renders `<h2>`, `LayoutHeader` renders `<div class="header-el">`, `LayoutFooter` renders `<div class="footer-el">`, `LayoutFigure` renders `<div class="figure">`, and `LayoutPageNumber` renders `<div class="page-num">`. `Layout.html()` concatenates top-level layout item HTML with `"\n"` and does not add an extra wrapper.

#### Class: `TextractDocument`

**Signature:**
```ts
class TextractDocument {
  html(): string
}
```

`TextractDocument.html()` builds a complete HTML document string by calling `page.html()` for each page. Its wrapper structure is:

```html
<!DOCTYPE html>
<html>
<body>
	<div class="page">
		...page.html()...
	</div>
</body>
</html>
```

For multiple pages, the body contains one `<div class="page">...</div>` block per page, joined with newlines. Because rendering delegates to `Page.html()`, document rendering throws the same layout-required error if any page lacks Layout results.

### Component: Header/footer segmentation and page sections

**Import Path:** `import { Page, HeaderFooterSegmentModelParams, HeuristicReadingOrderModelParams } from "amazon-textract-response-parser"`

#### Interface: `HeaderFooterSegmentModelParams`

**Signature:**
```ts
interface HeaderFooterSegmentModelParams {
  maxMargin?: number;
  minGap?: number;
}
```

Defaults:
- `maxMargin = 0.16`: header/footer search region as a proportion of page height from the relevant edge.
- `minGap = 0.8`: minimum separating vertical gap measured as a multiple of local average line height.

#### Page segmentation methods

**Signatures:**
```ts
getHeaderLines(config: HeaderFooterSegmentModelParams = {}, fromLines?: Line[]): Line[]
getFooterLines(config: HeaderFooterSegmentModelParams = {}, fromLines?: Line[]): Line[]
getLinesByLayoutArea(
  inReadingOrder: boolean | HeuristicReadingOrderModelParams = false,
  headerConfig: HeaderFooterSegmentModelParams = {},
  footerConfig: HeaderFooterSegmentModelParams = {},
): { header: Line[]; content: Line[]; footer: Line[] }
```

`getHeaderLines(...)` and `getFooterLines(...)` heuristically select likely page-edge lines. When `fromLines` is supplied, segmentation operates only on that provided subset; otherwise it analyzes the page’s full line list. Their direct return order is not guaranteed to be raw order or reading order.

`getLinesByLayoutArea(...)` returns an object with exactly the keys `header`, `content`, and `footer`. If `inReadingOrder` is `false`, source order is raw Textract line order. If it is `true`, source order is the flattened result of `Page.getLineClustersInReadingOrder()`. If it is a `HeuristicReadingOrderModelParams` object, that object is passed to `getLineClustersInReadingOrder(...)`, so the same `ReadingOrderLayoutMode` and heuristic defaults apply.

The section buckets are non-overlapping: header lines are selected first, footer lines are selected from the remaining source lines, and content is every remaining line. Each returned array is sorted back into the chosen source order. With the repository’s default header/footer fixture, default extraction yields 5 header lines and 4 footer lines; `getHeaderLines({ minGap: 4 })` can return no header lines, and `getFooterLines({ maxMargin: 0.02 })` can return no footer lines.

### Component: Modal word orientation / skew diagnostic

**Import Path:** `import { Page } from "amazon-textract-response-parser"`

#### Method: `Page.getModalWordOrientationDegrees`

**Signature:**
```ts
getModalWordOrientationDegrees(): number | null
```

Computes the dominant word orientation for a page in whole degrees. The method collects `word.geometry.orientationDegrees()` from every word in every line, drops `null` values, rounds each remaining value with `Math.round(...)`, and returns the modal value. If no usable word orientation values remain, it returns `null` rather than throwing or defaulting to zero. Straight, unrotated sample pages return `0`.

## Queries and signatures support

The JS/TS parser surfaces Amazon Textract `QUERY` / `QUERY_RESULT` blocks as page-scoped query collections, and `SIGNATURE` blocks as parsed signature content objects with geometry and confidence. Applications typically create a `TextractDocument`, retrieve a `Page`, then use `page.queries` and the page signature accessors.

### Component: Public imports and page-level access

**Import Path:** `import { TextractDocument, Page, QueryInstanceCollection, QueryInstance, QueryResult, Signature, IFilterQueryOpts } from "amazon-textract-response-parser"`

CommonJS consumers can destructure the same package-root exports with `const { TextractDocument, Page, QueryInstanceCollection, QueryInstance, QueryResult, Signature } = require("amazon-textract-response-parser")`.

`Page` is the public owner of this feature surface:

```ts
class Page {
  get queries(): QueryInstanceCollection
  get nSignatures(): number
  iterSignatures(): Iterable<Signature>
  listSignatures(): Signature[]
}
```

`page.queries` is always present. Pages without Textract Queries analysis expose an empty collection. `nSignatures` is `0` when signature detection was not enabled; `iterSignatures()` and `listSignatures()` are empty in that case. `iterSignatures()` yields the same objects and order as `listSignatures()`, and `listSignatures()` returns a shallow snapshot.

### Component: Query collection

`QueryInstanceCollection` is the package-root export for the query collection interface; shared generic base classes may provide the implementation, but consumers should rely on this exported behavior.

```ts
interface IFilterQueryOpts {
  skipUnanswered?: boolean
}

class QueryInstanceCollection {
  get nQueries(): number
  get parentPage(): Page
  get text(): string
  getQueryByAlias(alias: string): QueryInstance | undefined
  getQueryByQuestion(question: string): QueryInstance | undefined
  iterQueries(opts: IFilterQueryOpts = {}): Iterable<QueryInstance>
  listQueries(opts: IFilterQueryOpts = {}): QueryInstance[]
  searchQueriesByAlias(alias: string, opts: IFilterQueryOpts = {}): QueryInstance[]
  searchQueriesByQuestion(question: string, opts: IFilterQueryOpts = {}): QueryInstance[]
  html(): string
  str(): string
}
```

Behavior:
- `nQueries` counts all parsed `QUERY` blocks, including unanswered queries.
- `parentPage` references the owning `Page`.
- `getQueryByAlias()` and `getQueryByQuestion()` perform exact matches and return `undefined` for falsy search input or no match.
- `searchQueriesByAlias()` and `searchQueriesByQuestion()` perform case-insensitive substring matches and return `[]` for falsy search input.
- `skipUnanswered: true` applies to `listQueries()`, `iterQueries()`, and both search methods, excluding queries where `nResults === 0` without changing `nQueries`.
- `text` is assembled per query as `query.text + "\n" + query.listResultsByConfidence().map(r => r.text).join("\n")`; query sections are separated by `"\n\n"`.
- `str()` is each query’s `str()` joined with `"\n"`.
- `html()` returns an outer `<div class="queries">`, then the newline-joined query `html()` blocks indented by one tab, then `</div>`. Unanswered queries are still included and render an empty `<ul></ul>`.

### Component: Query instances and results

`QueryInstance` wraps a Textract `QUERY` block. It is a standard page-hosted block wrapper and exposes `dict` (the raw block), `id`, `blockType`, and `parentPage` in addition to query-specific members.

```ts
class QueryInstance {
  get alias(): string | undefined
  get text(): string
  get nResults(): number
  get topResult(): QueryResult | undefined
  listResultsByConfidence(): QueryResult[]
  html(): string
  str(): string
}
```

Behavior:
- `alias` is the source block’s `Query.Alias`; it is `undefined` when no alias was supplied.
- `text` is the original query/question text from `Query.Text`.
- `nResults` counts valid linked `QUERY_RESULT` answer blocks only.
- `topResult` returns the highest-confidence result, or `undefined` for unanswered queries.
- `listResultsByConfidence()` returns a fresh array sorted by descending `confidence`; it does not mutate the underlying linked-answer order.
- `html()` returns:
  - `<div class="query">`
  - an indented `<p>` containing the HTML-escaped question text
  - an indented `<ul>` with one `<li>` per answer in descending confidence order, or exactly `<ul></ul>` if unanswered
  - `</div>`
- `str()` always includes the `Answers:` section and formats as `Query\n==========\nQuestion: ${text}\nAnswers:\n - ${answersJoined}` where answers are confidence-sorted and joined with `"\n - "`; for no answers the final rendered suffix is `Answers:\n - `.

Invalid answer references are skipped during query construction. Each invalid referenced answer ID produces one `console.warn(...)` at parse time, not during later iteration:
- Missing block: `Answer block ${id} referenced by QUERY block ${block.Id} is missing and will be skipped`
- Wrong block type: `Expected block ${id} to be of type QUERY_RESULT as referenced by QUERY block ${block.Id}, but got type: ${ansBlock.BlockType}`

`QueryResult` wraps a Textract `QUERY_RESULT` block. It exposes inherited `dict`, `id`, `blockType`, and `parentPage`, plus `parentQuery`.

```ts
class QueryResult {
  get confidence(): number
  get geometry(): Geometry | undefined
  get parentQuery(): QueryInstance
  get text(): string
  html(): string
  str(): string
}
```

`geometry` is `undefined` for interpreted answers with no source geometry. When present, the geometry wrapper’s parent object is the `QueryResult`. `html()` returns the answer text escaped for HTML text-node use (`&`, `<`, and `>` are escaped; quotes are preserved). `str()` returns the same value as `text`.

### Component: Signature objects

**Import Path:** `import { Signature } from "amazon-textract-response-parser"`

`Signature` is the package-root export for Textract `SIGNATURE` blocks. It is also reused as a mixed content item where signatures can appear in form or table content; the page-level APIs are the main way to list detections on a page.

```ts
class Signature {
  constructor(block: ApiSignatureBlock)
  get dict(): ApiSignatureBlock
  get id(): string
  get blockType(): ApiBlockType
  get confidence(): number
  set confidence(newVal: number)
  get geometry(): Geometry
  get text(): ""
  html(): string
  str(): string
}
```

Behavior:
- `dict` is the exact raw `SIGNATURE` block object; `id` and `blockType` reflect `dict.Id` and `dict.BlockType`.
- `confidence` reads and writes `dict.Confidence`.
- `geometry` is constructed from the source block’s required `Geometry` and exposes the usual bounding-box and polygon accessors.
- `text` is always the empty string `""` because signatures represent detected presence/location rather than OCR text.
- `html()` returns exactly `<input class="signature" type="text" disabled value="[SIGNATURE]"/>`.
- `str()` returns exactly `/-------------\\\n| [SIGNATURE] |\n\\-------------/`.

A typical location lookup is `doc.pageNumber(1).listSignatures()[0].geometry.boundingBox`.

## Specialized Textract API parsers

Specialized parsers handle Textract response families whose top-level shape is not the standard `Blocks` document-analysis response: Python schema modules deserialize AnalyzeExpense, AnalyzeID, and Analyze Lending results, while the JS/TS package exposes wrapper classes for AnalyzeExpense and AnalyzeID navigation.

### Component: Python specialized response schemas

**Import Paths:** `import trp.trp2_expense as texp`, `import trp.trp2_analyzeid as texa`, `import trp.trp2_lending as tl`

These modules use `BaseSchema`-derived marshmallow schemas and share the same post-dump behavior as `trp.trp2`: serialized output omits `None` values. The direct load entry points are:

```python
texp.TAnalyzeExpenseDocumentSchema().load(json_dict) -> texp.TAnalyzeExpenseDocument
texa.TAnalyzeIdDocumentSchema().load(json_dict) -> texa.TAnalyzeIdDocument
tl.TFullLendingDocumentSchema().load(json_dict) -> tl.TFullLendingDocument
```

#### AnalyzeExpense: `TAnalyzeExpenseDocumentSchema` / `TAnalyzeExpenseDocument`

```python
class TAnalyzeExpenseDocument:
    def __init__(
        self,
        document_metadata=None,
        expenses_documents=None,
        analyze_expense_model_version: str = None,
        status_message: str = None,
        warnings=None,
        job_status: str = None,
        response_metadata=None,
        custom: dict = None,
        next_token: str = None,
    ): ...
    def get_expensedocument_by_id(self, docid: int): ...
    def get_all_summaryfields_by_expense_id(self, docid: int): ...
    def get_normalized_summaryfields_by_expense_id(self, docid: int): ...
```

`TAnalyzeExpenseDocumentSchema` maps top-level `ExpenseDocuments` to `expenses_documents`. Each loaded `TExpense` exposes `expense_idx`, `summaryfields`, `lineitemgroups`, and optional OCR `blocks`. Summary and line-item fields expose the Python attribute names `ftype`, `labeldetection`, `valuedetection`, `pagenumber`, and for line items `lineitem_expensefields`.

- `get_expensedocument_by_id(docid)` returns the first expense document whose `expense_idx == docid`, or `None` when no match exists.
- `get_all_summaryfields_by_expense_id(docid)` returns that document’s summary fields, or `None` if the document/fields are absent.
- `get_normalized_summaryfields_by_expense_id(docid)` returns only summary fields whose `ftype` exists and `ftype.text != "OTHER"`.

#### AnalyzeID: `TAnalyzeIdDocumentSchema` / `TAnalyzeIdDocument`

```python
@dataclass
class TAnalyzeIdDocument:
    document_metadata: TDocumentMetadata = None
    identity_documents: list[TIdentityDocument] = None
    analyze_id_model_version: str = None
    status_message: str = None
    warnings = None
    job_status: str = None
    response_metadata = None
    custom: dict = None
    next_token: str = None

    def get_values_as_list(self) -> list[list[str]]: ...
```

`TAnalyzeIdDocumentSchema` maps `IdentityDocuments` to `identity_documents`; each `TIdentityDocument` exposes `document_index`, `identity_document_fields`, and optional `blocks`. `document_metadata.pages` and `analyze_id_model_version` deserialize from `DocumentMetadata.Pages` and `AnalyzeIDModelVersion`.

`get_values_as_list()` iterates in identity-document order, then field order, and returns rows with exactly six string elements:
`[doc_number, type, value, confidence, normalized_value, normalized_value_type]`. All values are produced with `str(...)`; missing normalized values become `""` and `""` before stringification.

#### Analyze Lending: `TFullLendingDocumentSchema` / `TFullLendingDocument`

```python
@dataclass(eq=True, init=True, repr=True)
class TFullLendingDocument:
    analyze_lending_model_version: str
    lending_results: list[TLendingResult] = None
    document_metadata: TDocumentMetadata = None
    job_status: str = None
    status_message: str = None
    warnings = None
    response_metadata = None
    next_token: str = None
    id: UUID = field(default_factory=uuid4)
```

`TFullLendingDocumentSchema` maps top-level `Results` to `lending_results`. Each `TLendingResult` exposes `page`, `page_classification`, and `extractions`; `page_classification` exposes `page_type` and `page_number` prediction lists. Each `TExtraction` may contain any of `expense_document`, `identity_document`, or `lending_document`, reusing the AnalyzeExpense and AnalyzeID nested schemas where applicable. `TLendingDocument.signature_detections` is optional and may be absent/`None`. The schema declares a `Custom` field mapping, but the current returned `TFullLendingDocument` object does not expose a `custom` dataclass field.

### Component: JS/TS expense parser

**Import Path:** `import { TextractExpense, ExpenseDocument, ExpenseLineItemGroup, ExpenseLineItem, ExpenseField, ExpenseFieldType, ExpenseComponentDetection } from "amazon-textract-response-parser"`

The same concrete classes are exported from the JS source module `src/expense` and re-exported from the package root.

```ts
class TextractExpense {
  constructor(textractResult: ApiAnalyzeExpenseResponse)
  get metadata(): DocumentMetadata
  get nDocs(): number
  iterDocs(): Iterable<ExpenseDocument>
  listDocs(): ExpenseDocument[]
}
```

`TextractExpense` requires a response with `ExpenseDocuments`; otherwise it throws `Error("Input doesn't seem like a Textract expense analysis result: missing property 'ExpenseDocuments'")`. `metadata` is a `DocumentMetadata` wrapper and exists even when `DocumentMetadata` is missing or partial. `listDocs()` returns a snapshot array; `iterDocs()` yields the same document objects in order.

```ts
class ExpenseDocument {
  constructor(dict: ApiExpenseDocument, parentExpense: TextractExpense | null = null)
  get index(): number
  get nLineItemGroups(): number
  get nSummaryFields(): number
  get parentExpense(): TextractExpense | null
  getSummaryFieldByType(fieldType: string): ExpenseField | null
  searchSummaryFieldsByType(fieldType: string): ExpenseField[]
  iterLineItemGroups(): Iterable<ExpenseLineItemGroup>
  listLineItemGroups(): ExpenseLineItemGroup[]
  iterSummaryFields(): Iterable<ExpenseField>
  listSummaryFields(): ExpenseField[]
}
```

`index` is the one-based `ExpenseIndex`. Summary-field lookup uses exact, case-sensitive equality against `field.fieldType.text`; `get...ByType()` returns the first match or `null`, and `search...ByType()` returns all matches, possibly `[]`.

```ts
class ExpenseLineItemGroup {
  get index(): number
  get nLineItems(): number
  get parentDoc(): ExpenseDocument
  iterLineItems(): Iterable<ExpenseLineItem>
  listLineItems(): ExpenseLineItem[]
}
class ExpenseLineItem {
  get nFields(): number
  get parentGroup(): ExpenseLineItemGroup
  iterFields(): Iterable<ExpenseField>
  listFields(): ExpenseField[]
  getFieldByType(fieldType: string): ExpenseField | null
  searchFieldsByType(fieldType: string): ExpenseField[]
}
```

Group `index` is one-based. Line-item field lookup has the same exact, case-sensitive matching rule as summary-field lookup. Parent links must be preserved: documents point to their `TextractExpense`, groups to their document, line items to their group, and fields to either their document or line item.

```ts
class ExpenseField {
  get fieldType(): ExpenseFieldType
  get label(): ExpenseComponentDetection | null
  get pageNumber(): number
  get parent(): ExpenseDocument | ExpenseLineItem
  get value(): ExpenseComponentDetection
}
class ExpenseFieldType {
  get text(): string; set text(newVal: string)
  get confidence(): number; set confidence(newVal: number)
  get parentField(): ExpenseField
}
class ExpenseComponentDetection {
  get text(): string; set text(newVal: string)
  get confidence(): number; set confidence(newVal: number)
  get geometry(): Geometry | undefined
  get parentField(): ExpenseField
}
```

`ExpenseFieldType` and `ExpenseComponentDetection` read from and write through to the wrapped Textract object. A component detection with no detected text geometry has `text === ""` when the source text is empty and `geometry === undefined`; otherwise `geometry` is the shared `Geometry` wrapper whose `parentObject` is the component detection.

### Component: JS/TS identity parser

**Import Path:** `import { TextractIdentity, IdDocument, IdDocumentField, IdFieldType, IdFieldValueType, IdDocumentType } from "amazon-textract-response-parser"`

The same identity classes and enums are exported from the JS source module `src/id` and re-exported from the package root.

```ts
class TextractIdentity {
  constructor(dict: ApiAnalyzeIdResponse)
  get modelVersion(): string
  get nDocuments(): number
  get nPages(): number
  getDocAtIndex(index: number): IdDocument
  iterDocuments(): Iterable<IdDocument>
  listDocuments(): IdDocument[]
  str(): string
}
```

Empty `{}` input is allowed and yields `nDocuments === 0` and `nPages === 0`. `nPages` is `DocumentMetadata?.Pages || 0`; `modelVersion` is `AnalyzeIDModelVersion`. `getDocAtIndex(index)` is zero-based and throws `Error("Document index ${index} must be between 0 and ${this._documents.length}")` when out of range. `str()` joins each document’s `str()` output with `"\n\n"`.

```ts
class IdDocument {
  constructor(dict: ApiIdentityDocument, parentResult: TextractIdentity | undefined = undefined)
  get index(): number
  get idType(): IdDocumentType
  get nFields(): number
  get parentCollection(): TextractIdentity | undefined
  getFieldByType(fieldType: IdFieldType): IdDocumentField | undefined
  iterFields(): Iterable<IdDocumentField>
  listFields(): IdDocumentField[]
  str(): string
}
```

Direct construction with an empty object is valid and yields `nFields === 0` and `parentCollection === undefined`. `idType` is taken from the normalized `IdFieldType.IdType` field value if it matches a known `IdDocumentType`, otherwise `IdDocumentType.Other`. If multiple fields normalize to the same `IdFieldType`, lookup returns the last one registered for that type. `str()` returns `==========\nIdentity Document ${index} (${idType})\n----------\n${fieldStringsJoinedByNewline}\n==========`.

```ts
class IdDocumentField {
  constructor(dict: ApiIdentityDocumentField, parentDocument: IdDocument | undefined = undefined)
  get isValueNormalized(): boolean
  get fieldTypeRaw(): string | undefined
  get fieldType(): IdFieldType
  get parentDocument(): IdDocument | undefined
  get value(): string
  get valueConfidence(): number
  get valueRaw(): string | undefined
  get valueType(): IdFieldValueType
  str(): string
}
```

`fieldType` uses `Type.NormalizedValue.Value` first, then `Type.Text`, uppercases the result, and returns `IdFieldType.Other` for unknown values. `value` uses `ValueDetection.NormalizedValue.Value` first, then `ValueDetection.Text`, then `""`; `valueConfidence` defaults to `0`; `valueRaw` is the unnormalized `ValueDetection.Text`. `valueType` maps only normalized `ValueType` equal to `"DATE"` to `IdFieldValueType.Date`; all other cases return `IdFieldValueType.Other`. `str()` returns exactly `${fieldType}: ${value} (${valueConfidence.toFixed(1)}% Confidence)`.

Enums:
- `IdFieldType`: `FirstName="FIRST_NAME"`, `LastName="LAST_NAME"`, `MiddleName="MIDDLE_NAME"`, `Suffix="SUFFIX"`, `AddressCity="CITY_IN_ADDRESS"`, `AddressZipCode="ZIP_CODE_IN_ADDRESS"`, `AddressState="STATE_IN_ADDRESS"`, `StateName="STATE_NAME"`, `DocumentNumber="DOCUMENT_NUMBER"`, `ExpirationDate="EXPIRATION_DATE"`, `DateOfBirth="DATE_OF_BIRTH"`, `DateOfIssue="DATE_OF_ISSUE"`, `IdType="ID_TYPE"`, `Endorsements="ENDORSEMENTS"`, `Veteran="VETERAN"`, `Restrictions="RESTRICTIONS"`, `Class="CLASS"`, `Address="ADDRESS"`, `County="COUNTY"`, `PlaceOfBirth="PLACE_OF_BIRTH"`, `Other="OTHER"`.
- `IdFieldValueType`: `Date="DATE"`, `Other="OTHER"`.
- `IdDocumentType`: `DrivingLicense="DRIVER LICENSE FRONT"`, `Passport="PASSPORT"`, `Other="OTHER"`.

## Auxiliary response adapters

These Python-only adapters cover adjacent Textract-derived formats that are intentionally smaller than the main `trp.Document` model: an Amazon Augmented AI (A2I) human-review form parser and a simple word-list extractor for mapping raw Textract words to external annotations.

### Component: A2I human-review form parser

**Import Path:** `from a2irp import Document` when using the A2I example module directly. When the Python package is installed as a package, the same implementation is also available as `from a2i.a2irp import Document`; `a2i.__init__` does not re-export `Document`.

The A2I parser is called on the extracted Forms-v1 answer payload, not on the full A2I envelope. In typical A2I output this is:
`humanAnswers[0]["answerContent"]["AWS/Textract/AnalyzeDocument/Forms/V1"]`, usually a dict with a top-level lowercase `blocks` array. Block keys use the A2I casing: `blocks`, `blockType`, `id`, `text`, `relationships`, `entityTypes`, `type`, and `ids`.

#### Class: `Document`

**Signature:**
```python
class Document:
    def __init__(self, responsePages): ...
    def getBlockById(self, blockId): ...
```

**Behavior and properties:**
- `responsePages` may be a single page-like dict or a list of page-like dicts. A non-list is wrapped into a one-element list and then each item is expected to contain `blocks`.
- `blocks` returns the normalized list of original page-like payloads.
- `pageBlocks` returns regrouped logical page payloads shaped as `{"blocks": [...]}`. Logical pages split when a block has `blockType == "PAGE"`; if no page block is present, all encountered blocks become one logical page.
- `pages` is the list of parsed `Page` objects.
- `getBlockById(blockId)` returns the original raw block dict for a known lowercase `id`, or `None` if the id was not indexed.
- The parser builds one document-wide id map. Only blocks containing both `blockType` and `id` are added to this map, but later relationship resolution assumes referenced ids are present.
- The constructor emits a simple `page id ...` diagnostic while scanning input pages.

**Stringification:** `str(document)` starts with `"\nDocument\n==========\n"`, appends each page string, and separates pages with blank lines.

**Error model:** This adapter is non-defensive. It indexes expected keys directly and propagates ordinary Python errors such as `KeyError` or `AttributeError` for malformed payloads, missing `blocks`, missing `relationships`, missing relationship targets, or absent `entityTypes`. It does not validate, normalize, or silently skip bad structure except where noted below.

#### Class: `Page`

A parsed A2I page exposes:
- `blocks`: raw blocks for the logical page.
- `text`: always `""`.
- `lines`: always `[]`.
- `form`: a `Form` containing parsed key-value fields.
- `content`: the parsed `Field` objects in encounter order.
- `id`: fixed to the string `'xxx'`.

Page parsing only materializes `KEY_VALUE_SET` blocks whose `entityTypes` contain `KEY`; a field is added only if a key object can be built. The adapter does not implement geometry wrappers, line parsing, table parsing, selection elements, or custom payload handling. Although the object surface contains a `tables` property in the implementation, this adapter does not initialize a table collection; table access is not a supported API and may raise `AttributeError`.

**Stringification:** `str(page)` starts with `"Page\n==========\n"` and appends each content item string followed by a newline.

#### Class: `Form`

**Key API:**
```python
class Form:
    @property
    def fields(self): ...
    def addField(self, field): ...
    def getFieldByKey(self, key): ...
    def searchFieldsByKey(self, key): ...
```

- `fields` preserves all parsed `Field` objects in insertion order.
- `addField(field)` appends to `fields` and stores `field` in an exact-key map under `field.key.text`.
- If duplicate exact key text is added, `fields` keeps every field but `getFieldByKey()` returns the last field added for that key.
- `getFieldByKey(key)` is exact and case-sensitive; it returns the mapped `Field` or `None`.
- `searchFieldsByKey(key)` lowercases the search term and each field key text, performs substring matching, and returns a list in field order.
- `str(form)` concatenates `str(field) + "\n"` for each field.

#### Classes: `Field`, `FieldKey`, `FieldValue`, and `Word`

`Field` follows the key block’s lowercase `relationships`:
- A `CHILD` relationship builds the `FieldKey` from child ids.
- A `VALUE` relationship resolves linked key-value-set blocks whose `entityTypes` contain `VALUE`; only child relationships on those value blocks create a `FieldValue`.
- If multiple qualifying value blocks or value child relationships are encountered, the later `FieldValue` overwrites the earlier one. There is no warning and no list of values.

`Field.key` and `Field.value` return `FieldKey` / `FieldValue` objects or `None`. `Field.__str__()` returns exactly the multi-line shape:
```text

Field
==========
Key: <key text>
Value: <value text>
```
with empty key/value text when the corresponding object is missing.

`FieldKey` and `FieldValue` expose `id`, `block`, `content`, and `text`. Their `content` lists contain `Word` wrappers in relationship id order, including only child blocks whose `blockType` is `"WORD"`; other child block types are ignored. Their `text` is the space-joined child word text, or `""` if no word text is present. `str(field_key)` and `str(field_value)` return their `text`.

`Word` exposes `id`, `text`, and `block`. It reads lowercase `id` and `text` from the raw block, stores the original block by reference, and `str(word)` returns the word text.

### Component: Simple Textract word mapping adapter

**Import Path:** `from mapping import Document` when using the mapping example module directly.

**Signature:**
```python
def Document(response_pages): ...
```

This `Document` is a function, not a class. It extracts raw Textract `WORD` blocks from standard Textract response objects using the usual uppercase keys.

**Parameters:**
- `response_pages`: either a single Textract response dict or a list of response dicts. A non-list is wrapped into a one-element list.

**Returns:**
A dict with exactly two keys:
- `wordsObjects`: the original raw `WORD` block dictionaries, by reference, in encounter order across the supplied pages.
- `words`: each included block’s `Text` string, in the same order.

**Behavior:**
- The function scans each page’s `Blocks` array and includes only blocks where `block['BlockType'] == 'WORD'`.
- Because `wordsObjects` contains the original block dicts, callers can annotate those dicts in place and observe the mutation through the returned structure.
- The function performs no validation or copying. Missing page `Blocks`, missing included-word `Text`, or other malformed structures raise normal Python lookup errors rather than being sanitized.

### Deliberate differences from the main parser

These adapters should not be expanded into the full `trp.Document` surface. The A2I adapter is form-only and uses lowercase A2I block keys; the mapping adapter returns a plain dict of word lists. Neither adapter provides the main parser’s page geometry, table model, selection-element handling, schema serialization, or post-processing pipeline behavior.

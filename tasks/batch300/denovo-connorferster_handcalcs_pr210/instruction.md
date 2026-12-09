Implement the Python repository from scratch in `/workspace/handcalcs` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`handcalcs` is a Python library for turning calculation-oriented Python code into LaTeX that reads like hand-written working: symbolic expressions first, then numeric substitution, then the final result. The project is aimed primarily at notebook-based technical computing, where users want calculations that are easier to inspect, verify, and share than plain code or print statements.

The repository is centered on a rendering engine that parses a restricted, line-oriented subset of Python expressions and formats them into math blocks. Around that core, `handcalcs` exposes two main user interfaces: Jupyter cell magics (`%%render` to display rendered math and `%%tex` to emit raw LaTeX) and a `@handcalc` decorator that captures a function’s runtime scope and returns both rendered LaTeX and the function result. Session-wide formatting is configurable through a global config API, and the package also registers nbconvert exporters that hide notebook input cells for cleaner HTML, LaTeX, or PDF output.

Major workflows include:
- **Notebook rendering:** execute a Jupyter cell, read values from the active namespace, and render the calculation as displayed LaTeX.
- **Programmatic rendering from functions:** decorate a Python function to generate a calculation block alongside its computed return value.
- **Formatting control:** adjust precision, scientific notation, delimiters, parameter layouts, symbol substitutions, and other defaults through configuration and per-cell overrides.
- **Specialized math support:** handle symbolic-only or parameter-only views, simple conditional calculations, SymPy-backed expressions, and basic numeric integration rendering.

In practice, users interact with `handcalcs` as a documentation and reporting layer for calculations rather than as a general-purpose Python-to-LaTeX translator.

## Core calculation-to-LaTeX rendering

This ability is the central rendering pipeline: it accepts Python calculation source plus the evaluated namespace, attaches final values to parsed lines, converts symbolic and numeric tokens to LaTeX-oriented line objects, and assembles a complete math block string with configured delimiters and environment newlines.

### Component: Public renderer entrypoints

#### Class: `handcalcs.handcalcs.LatexRenderer`

**Import Path**: primary `from handcalcs.handcalcs import LatexRenderer`; also supported via `import handcalcs.handcalcs` then `handcalcs.handcalcs.LatexRenderer`.

**Signature:**
```python
class LatexRenderer:
    def __init__(self, python_code_str: str, results: dict, line_args: dict)
    def render(self, config_options: dict = global_config._config) -> str
```

`handcalcs.handcalcs.LatexRenderer` stores the exact inputs needed by the renderer:
- `source = python_code_str`
- `results = results`
- `override_precision = line_args["precision"]`
- `override_scientific_notation = line_args["sci_not"]`
- `override_commands = line_args["override"]`

The constructor indexes those three `line_args` keys directly; omitting any of them raises `KeyError` during construction. `handcalcs.handcalcs.LatexRenderer.render` calls the module rendering pipeline with those stored fields. It always returns the final LaTeX block string, including outer delimiters, environment lines, embedded line breaks, and trailing newlines produced by line formatting. Invalid source can propagate `ValueError` from categorization; rendering-stage dispatch errors are `TypeError` as described below.

#### Supporting function: `handcalcs.handcalcs.latex`

```python
def latex(
    raw_python_source: str,
    calculated_results: dict,
    override_commands: str,
    config_options: dict,
    cell_precision: Optional[int] = None,
    cell_notation: Optional[bool] = None,
) -> str
```

`handcalcs.handcalcs.latex` is the pure orchestration function used by `LatexRenderer.render`. Unlike `render`, `config_options` is required. It categorizes the source into a cell, categorizes cell lines, converts the cell, formats it, and returns the resulting `cell.latex_code` string from the same mutated cell object.

### Component: Shared object contract for rendering stages

The direct stage functions below are `singledispatch` APIs. For supported cell and line classes they mutate the object passed in and return that same object. The minimal cell fields used here are `source`, `calculated_results`, `lines`, `precision`, `scientific_notation`, and `latex_code`. The minimal line fields are `line`, `comment`, and `latex`; conditional lines additionally require `condition`, `condition_type`, `expressions`, `raw_condition`, `raw_expression`, `true_condition`, `true_expressions`, `latex_condition`, and `latex_expressions`.

Supported calculation line categories include `CalcLine`, `NumericCalcLine`, `LongCalcLine`, `ParameterLine`, `SymbolicLine`, `ConditionalLine`, `IntertextLine`, and `BlankLine`. Supported cell categories include ordinary, short, long, parameter, and symbolic calculation cells.

### Component: Result attachment and conversion

#### Function: `handcalcs.handcalcs.add_result_values_to_line`

**Import Path**: primary `from handcalcs.handcalcs import add_result_values_to_line`; also supported via `import handcalcs.handcalcs` then `handcalcs.handcalcs.add_result_values_to_line`.

```python
def add_result_values_to_line(line_object, calculated_results: dict)
```

For calculation lines (`CalcLine`, `NumericCalcLine`, `LongCalcLine`), appends `deque(["=", resulting_value])` to `line_object.line` and returns the same object. The result value is resolved from `calculated_results` by the declared variable token, using a lookup that falls back to the original token when the key is absent or unhashable. For `ConditionalLine`, it mutates each nested object in `expressions` with the same rule and returns the original conditional. `ParameterLine`, `SymbolicLine`, `BlankLine`, and `IntertextLine` are returned unchanged.

**Raises:** unsupported input raises `TypeError` with message template `Line object, {type(line_object)} is not recognized yet in add_result_values_to_line()`.

#### Function: `handcalcs.handcalcs.convert_cell`

**Import Path**: primary `from handcalcs.handcalcs import convert_cell`; also supported via `import handcalcs.handcalcs` then `handcalcs.handcalcs.convert_cell`.

```python
def convert_cell(cell_object, **config_options)
```

Reads `cell_object.lines` and `cell_object.calculated_results`, converts each line through `handcalcs.handcalcs.convert_line`, replaces `cell_object.lines` with a new `deque` of the converted line objects, and returns the same cell object.

**Raises:** unsupported input raises `TypeError` with message template `Cell object {type(cell_object)} is not yet recognized in convert_cell()`.

#### Function: `handcalcs.handcalcs.convert_line`

**Import Path**: primary `from handcalcs.handcalcs import convert_line`; also supported via `import handcalcs.handcalcs` then `handcalcs.handcalcs.convert_line`.

```python
def convert_line(line_object, calculated_results: dict, **config_options)
```

Mutates and returns the same line object. `CalcLine` and `LongCalcLine` expect their final item to be the result deque appended by `add_result_values_to_line`; they replace `.line` with symbolic expression tokens, numeric-substitution tokens, and the result tokens. `NumericCalcLine` keeps only the symbolic/numeric expression plus result. `ParameterLine` and `SymbolicLine` replace `.line` with the converted symbolic deque. `IntertextLine` and `BlankLine` are unchanged.

For `ConditionalLine`, the condition is evaluated and converted. Only a truthy converted condition populates `true_condition`; active branch expressions are converted and appended to `true_expressions`. Inactive branches retain empty branch-output fields and are omitted later.

**Raises:** unsupported input raises `TypeError` with message template `Cell object {type(line_object)} is not yet recognized in convert_line()`.

### Component: Final formatting and block assembly

#### Function: `handcalcs.handcalcs.format_cell`

**Import Path**: primary `from handcalcs.handcalcs import format_cell`; also supported via `import handcalcs.handcalcs` then `handcalcs.handcalcs.format_cell`.

```python
def format_cell(cell_object, **config_options)
```

Mutates line objects through value rendering/rounding, calls `handcalcs.handcalcs.format_lines`, sets `cell.latex_code`, and returns the same cell. `cell.precision` overrides `config_options["display_precision"]` when not `None`. Scientific notation is controlled by the global `use_scientific_notation` value unless `cell.scientific_notation` is truthy, in which case the boolean is flipped.

For ordinary, short, long, and symbolic cells, non-empty line `.latex` values are joined with `config_options["line_break"] + "\n"`. The full block is assembled as:
`latex_block_start`, `\begin{<math_environment_start>}`, joined body, `\end{<math_environment_end>}`, `latex_block_end`, joined by `"\n"`; the sequence `"\n" + end` is removed once so an empty body does not leave an extra blank line before the closing environment. Ordinary and long cells may promote applicable lines to long layout before `format_lines`; short and symbolic cells do not.

For parameter cells, rendered parameter lines are arranged into rows of `config_options["param_columns"]`. Non-first columns are prefixed with `&`; every column whose position is divisible by `param_columns` is also followed by the configured line break plus newline. Parameter-cell bodies are space-joined and right-stripped before wrapping.

**Raises:** unsupported input raises `TypeError` with message template `Cell type {type(cell_object)} has not yet been implemented in format_cell().`

#### Function: `handcalcs.handcalcs.format_lines`

**Import Path**: primary `from handcalcs.handcalcs import format_lines`; also supported via `import handcalcs.handcalcs` then `handcalcs.handcalcs.format_lines`.

```python
def format_lines(line_object, **config_options)
```

Mutates `line_object.latex` and returns the same line object.

Observable formatting rules:
- `CalcLine`: produces a three-stage equation layout where the first and final visible equalities are aligned as `&=`, while the middle substitution equality remains plain `=`; comments, when present, are appended as `\; \;\textrm{(<comment>)}` before a trailing `\n`.
- `NumericCalcLine`: replaces every `=` in `.latex` with `&=`, appends optional comment text in the same style, and ends with `\n`.
- `LongCalcLine`: first equality becomes `&=`, later equalities become `\\&=`, then optional comment text is appended, followed by `config_options["line_break"] + "\n"`.
- `ParameterLine`: always uses `comment_space = "\\;"`; even with an empty comment, outputs such as `c &= 2\;\n` are valid. If the rendered line has no `=`, spaces in the line are replaced with `\;` before appending the same comment-space suffix.
- `SymbolicLine`: replaces every `=` with `&=`, appends `\;` plus formatted comment text if any, and ends with `\n`.
- `ConditionalLine`: if `true_condition` is non-empty and the branch is not `else`, prefixes the rendered expressions with `&\text{Since, } <condition> : <comment_space> <comment> <line_break>\n`. For `else`, this header is suppressed. Nested true expressions are formatted recursively and joined with `config_options["line_break"] + "\n"`.
- `IntertextLine`: removes the literal `##` marker without trimming the remaining text and sets `.latex` to `& \textrm{<remaining text>}`.
- `BlankLine`: sets `.latex` to the empty string.

**Raises:** unsupported input raises `TypeError` with message template `Line type {type(line_object)} is not yet implemented in format_lines().`

## Cell and line rendering modes

This ability controls presentation modes for an already evaluated calculation cell: ordinary calculation output, parameter-only output, forced long or short equation layout, symbolic-only output, numeric-only lines, intertext/blank lines, and conditionals. Mode selection happens during cell and line categorization; automatic long-line promotion is applied later during formatting for normal and long calculation cells.

### Component: Direct long-line and numeric-line predicates

#### Function: `handcalcs.handcalcs.convert_applicable_long_lines`

**Import Path**: primary `from handcalcs.handcalcs import convert_applicable_long_lines`; module access `handcalcs.handcalcs.convert_applicable_long_lines(...)` is also supported after importing `handcalcs`.

**Signature:**
```python
def convert_applicable_long_lines(line: Union[ConditionalLine, CalcLine])
```

**Returns / mutation behavior:**
- This is a `functools.singledispatch` function over line-object types.
- For `CalcLine`, returns a `LongCalcLine` with the same line contents/comment/LaTeX when `handcalcs.handcalcs.test_for_long_lines(line)` is `True`; otherwise returns the original `CalcLine` object.
- For `NumericCalcLine`, the same dispatch path is present, but current long-line testing for `NumericCalcLine` is always `False`, so numeric calculation lines remain unchanged.
- For `LongCalcLine`, `ParameterLine`, `IntertextLine`, and `BlankLine`, returns the original line object unchanged.
- For `ConditionalLine`, mutates and returns the same conditional object: each item in `true_expressions` that satisfies the long-line predicate is replaced by a `LongCalcLine`; other expressions are preserved.

**Raises:**
- `TypeError` for unsupported objects, with exact message:
  ```text
  Line type {type(line)} not yet implemented in convert_applicable_long_lines().
  ```

#### Function: `handcalcs.handcalcs.test_for_long_lines`

**Import Path**: primary `from handcalcs.handcalcs import test_for_long_lines`; module access `handcalcs.handcalcs.test_for_long_lines(...)` is also supported after importing `handcalcs`.

**Signature:**
```python
def test_for_long_lines(line: Union[CalcLine, ConditionalLine]) -> bool
```

**Behavior:**
- `ParameterLine`, `BlankLine`, and `IntertextLine` return `False`.
- `LongCalcLine` returns `True`.
- `NumericCalcLine` returns `False`.
- `CalcLine` returns `True` when its estimated rendered-length statistic is at least the hard-coded threshold `130`; otherwise it returns `False`.

**Raises:**
- `TypeError` for unsupported objects, with exact message:
  ```text
  Line type of {type(line)} not yet implemented in test_for_long_lines().
  ```

#### Function: `handcalcs.handcalcs.test_for_numeric_line`

**Import Path**: primary `from handcalcs.handcalcs import test_for_numeric_line`; module access `handcalcs.handcalcs.test_for_numeric_line(...)` is also supported after importing `handcalcs`.

**Signature:**
```python
def test_for_numeric_line(d: deque) -> bool
```

**Behavior:**
Returns `True` for a well-formed expression deque containing only numeric literals, accepted operators, commas, division tokens, and numeric function-call arguments; returns `False` when a symbolic variable or other unsupported token remains. Accepted operator tokens include those accepted by the Python-operator predicate, plus `/`, `//`, and `,`.

Nested `deque` values are checked recursively. When the current deque is recognized as a function call, the function-name token is accepted once and the remaining items are still checked recursively; this is why `deque(["sin", "4"])` and nested forms such as `deque(["=", "2", "*", deque(["sin", "4"])])` are numeric. Examples: `deque(["=", "2", "*", "4"])` returns `True`, while `deque(["=", "2", "*", "b"])` returns `False`. This function is not a `singledispatch` validator and does not define a custom `TypeError` contract for arbitrary non-expression inputs.

### Component: Cell-level mode selection

The renderer consumes override strings such as `"params"`, `"long"`, `"short"`, and `"symbolic"` from notebook/decorator argument parsing. If an override string is present and equals one of those exact values, it chooses the corresponding cell type directly. Without an explicit override, the first source line is inspected for a `#` comment containing, case-insensitively, `parameter`, `long`, `short`, or `symbolic` in that precedence order. These are substring checks on the first line, not exact tag equality.

For non-default parameter, long, short, and symbolic cells, a single leading mode-comment line is removed from the retained source when that first line starts with `#` but not `##`. A leading `##` line is reserved for intertext and is retained. Default calculation cells keep the raw source unchanged.

### Component: Line categorization by mode

Before mode-specific classification, blank/whitespace-only lines become `BlankLine`, lines starting with `##` become `IntertextLine`, and whole-line comments starting with `#` become `BlankLine`. Inline comments after `#` are split off and stored on the line object.

Line classification then follows these effective rules:
- **Parameter cells:** conditional lines remain conditional; every other nonblank/non-intertext line becomes `ParameterLine`.
- **Long cells:** `ParameterLine` detection runs first, then conditional detection, then numeric-only detection, and all remaining lines become `LongCalcLine`.
- **Symbolic cells:** conditional lines remain conditional; all other nonblank/non-intertext lines become `SymbolicLine`.
- **Short cells in the normal cell workflow:** no dedicated short line override is passed during line categorization, so lines use the standard-mode rules below. The short behavior is enforced later by omitting automatic long-line promotion during formatting.
- **Standard calculation cells:** parameter detection runs before conditional, numeric, and ordinary calculation detection. Then conditionals are recognized, then numeric-only assignments, then any line containing `=` becomes `CalcLine`, then a parse result with exactly one item becomes `ParameterLine`.

A line is parameter-like when it is a single whitespace-separated token, or when it is an assignment whose right-hand side is a single parsed expression, a unary expression, or an expression wrapped by one outer pair of parentheses. This means simple declarations such as `a = 2`, unary declarations, parenthesized single expressions, and bare variable-display lines are parameter lines rather than calculation lines.

Conditional branch expressions are recursively categorized with the current cell override, so conditionals inside parameter, long, or symbolic cells preserve that mode for their inner expressions.

For an unrecognized nonblank line, line categorization raises `ValueError` with this exact message form:
```text
Line: {line} is not recognized for rendering.
Lines must either:
	 * Be the name of a previously assigned single variable
	 * Be an arithmetic variable assignment (i.e. calculation that uses '=' in the line)
	 * Be a conditional arithmetic assignment (i.e. uses 'if', 'elif', or 'else', each on a single line)
```

A legacy direct line-categorization path exists for the literal short override; it uses a distinct raw-line-tail numeric check rather than the parsed-expression check used by standard and long modes. The normal renderer does not select that path for `ShortCalcCell`.

### Component: Automatic long-line promotion

Automatic long-line promotion is applied after values have been rendered to LaTeX-like tokens and before final line formatting for ordinary calculation cells and explicitly long cells. It is not applied for short or symbolic cells. Therefore `short` mode forces single-line calculation formatting by suppressing this promotion step, while `long` mode initially classifies calculation lines as long and still runs the same promotion pass over nested active conditional expressions.

## Expression parsing and math notation conversion

This ability converts expression text into the nested `collections.deque` token structure used by the renderer, then rewrites that structure into LaTeX-oriented math notation: function calls, parentheses, unary groups, powers, fractions, Python operators, and comparisons.

### Component: Expression parsing

#### `handcalcs.handcalcs.expr_parser`

**Import Path**: `from handcalcs.handcalcs import expr_parser`

**Signature:**
```python
def expr_parser(line: str) -> deque
```

**Returns:** A `collections.deque`. Nested subexpressions and function argument groups are also represented as `deque` instances. The parser flattens the top parse level so a whole expression line is returned as one deque rather than a one-element list/deque wrapper.

**Behavior contract:**
- Recognizes variable-like tokens made from alphanumerics, `_`, and `.`, so method-style text such as `kN.to('ksf')` is reduced to the single token `"kN.to"` rather than parsing the quoted argument.
- Recognizes decimal/scientific numeric strings, imaginary suffix `j`, and compact complex scientific literals.
- Operator precedence is: `**` right-associative; unary `+`, `-`, `~`; then binary `=`, `+`, `-`, `*`, `/`, `//`, `%`, `,`, `<`, `>`, `>=`, `<=`, `==`, `!=` left-associative.
- Grouping parentheses are not preserved as literal tokens at parse time; they are represented by nested deques and may be reinserted by later passes.

Representative exact shapes:
```python
expr_parser("z = sqrt(5)")
# deque(["z", "=", deque(["sqrt", "5"])])
expr_parser("z = (sqrt(5))")
# deque(["z", "=", deque(["sqrt", "5"])])
expr_parser("z = x**2/sqrt(2)")
# deque(["z", "=", deque(["x", "**", "2"]), "/", deque(["sqrt", "2"])])
expr_parser("e1_nu = -1.25e5 +- 1")
# deque(["e1_nu", "=", deque(["-", "1.25e5"]), "+", deque(["-", "1"])])
expr_parser("e1_nu = kN.to('ksf')")
# deque(["e1_nu", "=", "kN.to"])
expr_parser("e1_nu = 1.25e5+1.25e-5j **(a/b**2)/sum(3,4,5)")
# deque(["e1_nu", "=", deque(["1.25e5+1.25e-5j", "**", deque(["a", "/", deque(["b", "**", "2"])])]), "/", deque(["sum", deque(["3", ",", "4", ",", "5"])])])
```

### Component: Function detection and function-name conversion

The following direct APIs are imported from `handcalcs.handcalcs`:
```python
from handcalcs.handcalcs import (
    get_func_latex,
    get_function_name,
    insert_func_braces,
    insert_function_parentheses,
    swap_func_name,
    swap_math_funcs,
    test_for_function_name,
)
```

#### `handcalcs.handcalcs.test_for_function_name`

**Signature:**
```python
def test_for_function_name(d: deque) -> bool
```

A shape-based predicate for function-call-like deques. It returns `True` for forms such as `deque(["sin", "45"])`, `deque(["sin", deque(["a", "/", "b"])])`, and nested calls such as `deque(["sin", deque(["tan", deque(["a", "/", "b"])])])`. It returns `False` for arithmetic and unary groups such as `deque(["1", "+", "b"])` and `deque(["-", "a"])`.

The accepted function name token must be a string matching alphanumerics/underscore. Length-2/3/4 deques are accepted when the second item is a variable-like string, a numeric string, `"\\left("`, or the last item is `"\\right)"`; deques whose second item is another `deque` are also accepted.

#### `handcalcs.handcalcs.get_function_name`

**Signature:**
```python
def get_function_name(d: deque) -> str
```

Returns the leading function name when `test_for_function_name(d)` is true, otherwise `""`. It also supports an already wrapped outer deque by retrying detection after ignoring the first element; for example a deque beginning with `"\\left("` can still yield the wrapped function name. Examples: `deque(["double", deque(["tan", deque(["a", "/", "b"])])]) -> "double"`, `deque(["quad", deque(["int_func", ",", "a", ",", "b"])]) -> "quad"`, and arithmetic deques return `""`.

#### `handcalcs.handcalcs.get_func_latex`

**Signature:**
```python
def get_func_latex(func: str, **config_options) -> str
```

Maps known math function names to LaTeX command strings and returns unknown names unchanged. Built-ins are: `sin -> "\\sin"`, `cos -> "\\cos"`, `tan -> "\\tan"`, `sqrt -> "\\sqrt"`, `exp -> "\\exp"`, `sinh -> "\\sinh"`, `tanh -> "\\tanh"`, `cosh -> "\\cosh"`, `asin -> "\\arcsin"`, `acos -> "\\arccos"`, `atan -> "\\arctan"`, `atan2 -> "\\arctan"`, `asinh -> "\\arcsinh"`, `acosh -> "\\arccosh"`, `atanh -> "\\arctanh"`, and `sum -> "\\Sigma"`. Unknown examples such as `"double2"` return `"double2"`.

#### `handcalcs.handcalcs.swap_func_name`

**Signature:**
```python
def swap_func_name(d: deque, old: str, new: str = "", **config_options) -> deque
```

Returns a new deque with elements equal to `old` replaced. If `new` is non-empty, it is inserted verbatim; otherwise the replacement is `get_func_latex(old)`. Non-matching elements are preserved unchanged; this helper does not recurse into nested deques.

#### `handcalcs.handcalcs.insert_function_parentheses`

**Signature:**
```python
def insert_function_parentheses(d: deque) -> deque
```

Adds LaTeX `"\\left("` / `"\\right)"` around function arguments while preserving deque shape:
- `deque(["sin", "45"]) -> deque(["sin", "\\left(", "45", "\\right)"])`
- `deque(["sin", deque(["a", "/", "b"])]) -> deque(["sin", deque(["\\left(", "a", "/", "b", "\\right)"])])`
- `deque(["double", deque(["tan", deque(["4", "/", "a"])])]) -> deque(["double", deque(["\\left(", "tan", deque(["4", "/", "a"]), "\\right)"])])`
- If an outer deque already starts with `"\\left("` and the nested argument is at index `2`, that nested argument is wrapped in the same way.

#### `handcalcs.handcalcs.insert_func_braces`

**Signature:**
```python
def insert_func_braces(d: deque, **config_options) -> deque
```

Adds LaTeX brace arguments for a function-like deque. It is generic, though the conversion stack mainly uses it for `sqrt` after renaming to `"\\sqrt"`.
- Two-item form: `deque(["sqrt", deque(["b", "+", "b"])]) -> deque(["sqrt", "{", deque(["b", "+", "b"]), "}"])`.
- Normal already-parenthesized function form: `deque(["sin", "\\left(", "45", "\\right)"]) -> deque(["sin", "{", "\\left(", "45", "\\right)", "}"])`.
- If the whole input is itself a four-token wrapper beginning with `"\\left("` and ending with `"\\right)"`, the entire deque is enclosed between leading `"{"` and trailing `"}"`.

#### `handcalcs.handcalcs.swap_math_funcs`

**Signature:**
```python
def swap_math_funcs(pycode_as_deque: deque, calc_results: dict, **config_options) -> deque
```

Recursively converts function-call-looking nested deques. Arithmetic-looking deques, as determined by `test_for_typ_arithmetic`, are not treated as callable names and are only processed recursively. Known function names are renamed with `get_func_latex`; `sqrt` is additionally braced. Unknown callable-looking names are converted to custom operators, e.g. `deque(["double", deque(["\\left(", "a", "/", "b", "\\right)"])])` becomes `deque(["\\operatorname{double}", deque(["\\left(", "a", "/", "b", "\\right)"])])`. `quad` uses `calc_results` for integral rendering; other ordinary function conversions do not require values from `calc_results`. Log-like names render as logarithms, and `floor`/`ceil` render with floor/ceiling delimiters.

### Component: Parentheses, unary handling, fractions, and operators

The following direct APIs are imported from `handcalcs.handcalcs`:
```python
from handcalcs.handcalcs import (
    insert_parentheses,
    insert_unary_parentheses,
    swap_chained_fracs,
    swap_comparison_ops,
    test_for_fraction_exception,
    test_for_py_operator,
    test_for_typ_arithmetic,
    test_for_unary,
)
```

#### `handcalcs.handcalcs.test_for_unary`

**Signature:**
```python
def test_for_unary(d: deque) -> bool
```

Returns `True` only for two-item deques whose first item is `"+"` or `"-"`, including `deque(["-", "1"])`, `deque(["+", "5"])`, and `deque(["-", deque(["sin", "45"])])`. Other arithmetic expressions return `False`.

#### `handcalcs.handcalcs.insert_unary_parentheses`

**Signature:**
```python
def insert_unary_parentheses(d: deque) -> deque
```

Mechanically wraps the whole deque with `"\\left("` and `"\\right)"`; it does not first validate that the input is unary. For example `deque(["1", "+", "sin", "45"])` becomes `deque(["\\left(", "1", "+", "sin", "45", "\\right)"])`.

#### `handcalcs.handcalcs.test_for_typ_arithmetic`

**Signature:**
```python
def test_for_typ_arithmetic(d: deque) -> bool
```

Returns `True` when `d` contains any of `+`, `-`, `*`, `**`, `/`, `//`, `%`, `,`, `<`, `>`, `>=`, `<=`, `==`, `!=` and is not a unary deque. Thus `deque(["1", "+", "b"])`, `deque([deque(["-", "a"]), "+", "b"])`, `deque(["\\left(", "able", "+", "b", "\\right)"])`, and `deque(["c", "**", "2"])` are arithmetic, while wrapped function form `deque(["double", "\\left(", deque(["a", "/", "b"]), "\\right)"])` is not.

#### `handcalcs.handcalcs.test_for_fraction_exception`

**Signature:**
```python
def test_for_fraction_exception(item: Any, next_item: Any) -> bool
```

Returns `True` for the two fraction-boundary shapes: a `deque` immediately followed by `"/"`, or `"/"` immediately followed by a `deque`. All other combinations return `False`.

#### `handcalcs.handcalcs.insert_parentheses`

**Signature:**
```python
def insert_parentheses(pycode_as_deque: deque, **config_options) -> deque
```

Recursively reinserts LaTeX parentheses into parsed deques. Function-like groups receive `insert_function_parentheses` except when the function name is exactly one of `sqrt`, `quad`, or `integrate`. Arithmetic groups are wrapped with `"\\left("` / `"\\right)"` unless fraction-boundary handling is active or the next token is `"**"`, leaving exponent formatting to the superscript pass. A stateful fraction-boundary skip prevents extra parentheses directly around deques adjacent to `/` and is cleared after the denominator token has been consumed.

#### `handcalcs.handcalcs.swap_chained_fracs`

**Signature:**
```python
def swap_chained_fracs(d: deque, **config_options) -> deque
```

Recursively rewrites divisions after the first slash in a contiguous division chain into multiplication by a reciprocal. The first `/` in a chain is preserved; each later `/` inserts the literal sequence `"\\cdot"`, `"\\frac{1}"`, `"{"`, then the following operand, then `"}"`. Encountering a Python operator after the first fraction resets chained-fraction mode, so `deque(["d", "=", "a", "/", "b", "/", "3", "+", "c", "/", "e"])` becomes `deque(["d", "=", "a", "/", "b", "\\cdot", "\\frac{1}", "{", "3", "}", "+", "c", "/", "e"])`. Nested deques are processed independently, including when a nested chained division is itself the reciprocal operand.

#### `handcalcs.handcalcs.swap_comparison_ops`

**Signature:**
```python
def swap_comparison_ops(pycode_as_deque: deque, **config_options) -> deque
```

Recursively maps comparison tokens exactly as follows: `< -> "\\lt"`, `> -> "\\gt"`, `<= -> "\\leq"`, `>= -> "\\geq"`, `== -> "="`, and `!= -> "\\neq"`. Other tokens are preserved.

#### `handcalcs.handcalcs.test_for_py_operator`

**Signature:**
```python
def test_for_py_operator(item: str) -> bool
```

Returns `True` for `+`, `-`, `*`, `%`, `//`, `**`, and any string containing `<`, `>`, or `=`. It returns `False` for `/`, `sin`, numeric non-strings such as `12`, and booleans. The `/` exclusion is intentional because slash handling is delegated to fraction-specific passes.

### Component: Conversion stack interactions

These helpers are used inside the symbolic and numeric deque conversion stages that feed line rendering. The observable math-notation ordering is important: parentheses are inserted before function-name conversion; function conversion happens before superscripts/fractions/operators; chained divisions are normalized before slash-to-`\frac` conversion; Python operators such as `*`, `%`, and comma are then rewritten; comparison operators are rewritten after generic operator conversion. In the symbolic path, power formatting is applied both before and after variable-name/subscript handling so exponent tokens become LaTeX superscript forms. The supporting passes `swap_py_operators` and `swap_superscripts` provide the visible conversions `* -> "\\cdot"`, `% -> "\\bmod"`, `, -> ",\\ "`, and `**` groups into `^{...}` superscripts with parentheses around exponent bases where needed.

Most helpers in this ability return transformed deques and leave non-matching well-typed tokens unchanged rather than raising custom exceptions. They expect the parser’s deque schema; malformed or empty structures are not a separate public input format.

## Variable and value substitution formatting

This ability is the value-rendering stage of `handcalcs`: it replaces parsed variable tokens with runtime values, renders those values as LaTeX-safe strings, applies precision/scientific-notation and decimal-separator rules, and prepares line objects for the later alignment formatter.

### Component: line-level value rendering

#### Function: `handcalcs.handcalcs.round_and_render_line_objects_to_latex`

**Import Path**: canonical `from handcalcs.handcalcs import round_and_render_line_objects_to_latex`; also available as `import handcalcs.handcalcs` then `handcalcs.handcalcs.round_and_render_line_objects_to_latex(...)`.

**Signature:**
```python
def round_and_render_line_objects_to_latex(
    line,
    cell_precision: int,
    cell_notation: bool,
    **config_options,
)
```

**Parameters:**
- `line`: a renderer line object such as `CalcLine`, `NumericCalcLine`, `LongCalcLine`, `ParameterLine`, `SymbolicLine`, `ConditionalLine`, `BlankLine`, or `IntertextLine`.
- `cell_precision`: decimal precision used for per-value rendering.
- `cell_notation`: per-call scientific-notation toggle. The effective notation flag is computed from `config_options["use_scientific_notation"]`: falsy `cell_notation` keeps the config value; truthy `cell_notation` flips it.
- `config_options`: must include `use_scientific_notation`, `preferred_string_formatter`, `decimal_separator`, and, for conditionals, `line_break`.

**Returns:** the same line object instance after mutation, except `BlankLine` and `IntertextLine` are returned unchanged.

**Mutation and output contract:**
- For `CalcLine`, `NumericCalcLine`, `LongCalcLine`, `ParameterLine`, and `SymbolicLine`, every item in `line.line` is rendered with `handcalcs.handcalcs.latex_repr`, decimal separators are post-processed with `handcalcs.handcalcs.swap_dec_sep`, `line.line` becomes a `deque` of rendered strings, and `line.latex` becomes `' '.join(line.line)`.
- For `ConditionalLine`, `true_condition` is rendered and stored both in `line.true_condition` and `line.line`. Each item in `true_expressions` is recursively rendered and replaced with its rendered line object. The final `line.latex` is only the joined child-expression LaTeX strings, separated by `config_options["line_break"] + "\n"`; condition header text is added later by the line formatter.
- Example rendered values include `"1.852 \\times 10 ^ {-2}"` when scientific notation is active and `"-2"` for an integer rendered through the default formatter.

**Raises:**
- `TypeError` for an unsupported line type, with the exact message:
  ```text
  Line type <class-or-type> not recognized yet in round_and_render_line_objects_to_latex()
  ```
  where `<class-or-type>` is `type(line)` formatted by Python.

### Component: per-object LaTeX conversion

#### Function: `handcalcs.handcalcs.latex_repr`

**Import Path**: `from handcalcs.handcalcs import latex_repr`

**Signature:**
```python
def latex_repr(
    item: Any,
    use_scientific_notation: bool,
    precision: int,
    preferred_formatter: str,
) -> str
```

**Behavior contract:**
- Iterable values with `__len__`, except `str` and `dict`, render as bracketed lists. Elements are rendered recursively and joined with the exact separator `",\\ "`, producing forms like `[a,\\ b]`.
- SymPy-compatible values, identified by `__sympy__`, are rounded according to `precision` and `use_scientific_notation`, then rendered through SymPy LaTeX.
- Lowercase string scientific-notation literals such as `"1.2e3"`, `"1.2e+3"`, and `"1.2e-3"` are converted to `\\times 10` form regardless of the `use_scientific_notation` flag; e.g. `"1.2e3"` becomes `"1.2 \\times 10 ^ {3}"`.
- Atomic objects first get a Python-formatting attempt using the requested precision, scientific/fixed mode, and `preferred_formatter`. This allows unit or custom objects to honor formatter codes such as the default `"L"`.
- If that formatting attempt fails, the fallback distinguishes common numeric cases: scientific complex numbers render as `\left( <real> + <imag> j \right)` with each part in `\\times 10` notation; non-integer numerics render with scientific or fixed-point formatting; integer values render as plain `str(item)`. Thus `latex_repr(123, True, 3, "L") == "123"`.
- If numeric formatting is not available, `_repr_latex_()` is used when present; otherwise `str(item)` is used.
- Dollar signs are stripped from the final string in all fallback paths, so an object returning `$\\text{23 23}$` from `_repr_latex_()` is exposed as `\\text{23 23}`.
- A unit-formatted value may render in forms such as `"2.000 \\times 10^ {1}\\ \\mathrm{Pa}"` when `preferred_formatter="L"` and scientific notation is requested.

#### Function: `handcalcs.handcalcs.test_for_scientific_float`

**Import Path**: `from handcalcs.handcalcs import test_for_scientific_float`

**Signature:**
```python
def test_for_scientific_float(elem: str) -> bool
```

Returns `True` only for strings containing `e` or `E` where splitting on the first exponent marker leaves non-empty mantissa and exponent substrings that are numeric after removing `+`, `-`, and `.`. Examples: `"1.233e-3"`, `"0.090e10"`, and `"-1.23e4"` are true; `"e10"` is false.

### Component: string-safe substitution and decimal formatting

#### Function: `handcalcs.handcalcs.format_strings`

**Import Path**: `from handcalcs.handcalcs import format_strings`

**Signature:**
```python
def format_strings(string: str, comment: bool, **config_options) -> str
```

Formats plain text for use inside a LaTeX math environment. Falsy input returns the empty string `""`. Leading and trailing whitespace is stripped before wrapping. With `comment=False`, the exact return form is `"\\textrm{<text>}"`; for example, `format_strings(" test string ", False) == "\\textrm{test string}"`. With `comment=True`, the exact return form is `"\\;\\textrm{(<text>)}"`; for example, `format_strings(" another test string", True) == "\\;\\textrm{(another test string)}"`.

#### Function: `handcalcs.handcalcs.swap_values`

**Import Path**: `from handcalcs.handcalcs import swap_values`

**Signature:**
```python
def swap_values(pycode_as_deque: deque, tex_results: dict, **config_options) -> deque
```

Returns a new `deque`; it does not mutate the input deque in place. It recursively walks nested `deque` items. Each non-deque token is looked up in `tex_results`; if no replacement is available, or if the token cannot be used as a key, the original token is preserved. If the replacement is a `str` different from the original token, it is wrapped with `handcalcs.handcalcs.format_strings(..., comment=False, **config_options)` before insertion. Observable substitutions include `deque(["=", "A", "+", 23])` with `{"A": 43}` becoming `deque(["=", 43, "+", 23])`.

#### Function: `handcalcs.handcalcs.swap_dec_sep`

**Import Path**: `from handcalcs.handcalcs import swap_dec_sep`

**Signature:**
```python
def swap_dec_sep(d: deque, dec_sep: str) -> deque
```

Rewrites decimal points in an already-rendered deque of string-like tokens. If `dec_sep == "."`, it returns the original deque object unchanged. Otherwise, numeric-looking strings have `.` replaced by `{<dec_sep>}`; for example, `deque(["1.234", "\\times 10^{", "2", "}"])` with `dec_sep=","` becomes `deque(["1{,}234", "\\times 10^{", "2", "}"])`. Strings that become numeric after removing backslashes are treated the same. Space-separated composite strings are split, processed component-by-component, and rejoined with spaces, which preserves rendered scientific-notation fragments. Non-numeric LaTeX/control tokens such as `"sin"`, `"\\left("`, and `"\\right)"` remain unchanged.

### Configuration dependencies

This ability reads `decimal_separator`, `preferred_string_formatter`, `display_precision`/cell precision, and `use_scientific_notation`. `handcalcs.handcalcs.round_and_render_line_objects_to_latex` is the bridge between those configuration values and the final line object state: `handcalcs.handcalcs.swap_values` injects runtime values, `handcalcs.handcalcs.latex_repr` renders each value, `handcalcs.handcalcs.swap_dec_sep` localizes decimal punctuation, and the mutated line objects are then ready for the higher-level formatter.

## Variable name symbolization

This ability is the identifier-formatting layer that makes Python variable names read like mathematical notation. It rewrites parsed `collections.deque` expression tokens for custom symbols, Greek names, prime notation, long upright variable names, and underscore/subscript display while preserving the token structure used by later rendering stages.

### Component: Identifier rewrite pipeline in `handcalcs.handcalcs`

The symbolization helpers are recursive transforms over parsed expression deques. Unless otherwise stated, they build and return new `deque` objects, recurse into nested deques, preserve non-string items, and do not require callers to pre-flatten expressions.

Important ordering contracts:
- In the symbolic path, custom replacements are applied before built-in Greek, prime, long-name, and underscore/subscript processing. A custom replacement can therefore prevent later built-in symbolization of that token.
- Long-name wrapping happens before underscore-to-subscript expansion.
- When `underscore_subscripts` is disabled, the normal underscore/subscript expansion stage is skipped at the point where subscripts would be extended, and `replace_underscores` is used instead.
- The numeric-substitution path applies Greek conversion and prime notation, then underscore handling; it does not apply long-name wrapping or custom-symbol replacement to the numeric portion after values have been substituted.

#### Function: `handcalcs.handcalcs.replace_underscores`

**Import Path**: primary `from handcalcs.handcalcs import replace_underscores`; also available as `handcalcs.handcalcs.replace_underscores` when the submodule is imported.

**Signature:**
```python
def replace_underscores(pycode_as_deque: deque, **config_options: Any) -> deque
```

**Parameters:**
- `pycode_as_deque`: parsed expression deque.
- `**config_options`: accepted for pipeline compatibility; this function does not require a specific option key.

**Returns:**
A new deque in which every underscore in every string token is replaced with the LaTeX spacing sequence `"\\ "`; nested deques are processed recursively.

**Examples:**
- `deque(["cat_a", "+", deque(["\\Delta_T", "\\cdot", 234.4])])` becomes `deque(["cat\\ a", "+", deque(["\\Delta\\ T", "\\cdot", 234.4])])`.

#### Function: `handcalcs.handcalcs.swap_for_greek`

**Import Path**: primary `from handcalcs.handcalcs import swap_for_greek`; also available as `handcalcs.handcalcs.swap_for_greek` when the submodule is imported.

**Signature:**
```python
def swap_for_greek(pycode_as_deque: deque, **config_options: Any) -> deque
```

**Parameters:**
- `pycode_as_deque`: parsed expression deque.
- `**config_options`: must include `greek_exclusions`, a list of exact names/components not to convert.

**Returns:**
A new deque with recognized Greek-name tokens replaced by their LaTeX command strings from `handcalcs.constants.GREEK_LOWER` and `handcalcs.constants.GREEK_UPPER`.

**Raises:**
- `KeyError` if `greek_exclusions` is missing.

**Notes (Logic & Behavior):**
- Matching is exact against a full token, or exact against each underscore-separated component of a token. It is not arbitrary substring matching.
- For underscore-containing tokens, split on `_`, convert each component independently unless that exact component is in `greek_exclusions`, then rejoin with `_`.
- Built-in lower-case names include `alpha`, `beta`, `gamma`, `delta`, `epsilon`, `varepsilon`, `zeta`, `theta`, `vartheta`, `iota`, `kappa`, `mu`, `nu`, `xi`, `omicron`, `pi`, `varpi`, `rho`, `varrho`, `sigma`, `varsigma`, `tau`, `upsilon`, `phi`, `varphi`, `chi`, `omega`, `eta`, `psi`, and `lamb` (`"\\lambda"`). Capitalized variants are provided by the upper-case mapping, including `Lamb -> "\\Lambda"`.
- Examples: `eta`, `beta`, `theta` become `\eta`, `\beta`, `\theta`; nested `phi` and `psi` tokens are converted recursively; `M_r` remains `M_r` because `M` and `r` are not Greek names.

#### Function: `handcalcs.handcalcs.test_for_long_var_strs`

**Import Path**: primary `from handcalcs.handcalcs import test_for_long_var_strs`; also available as `handcalcs.handcalcs.test_for_long_var_strs` when the submodule is imported.

**Signature:**
```python
def test_for_long_var_strs(elem: Any, **config_options: Any) -> bool
```

**Parameters:**
- `elem`: token to classify.
- `**config_options`: must include `underscore_subscripts` when `elem` is an underscore-containing string.

**Returns:**
`True` when `elem` should be rendered as a long upright variable name; otherwise `False`.

**Raises:**
- `KeyError` if an underscore-containing string is evaluated and `underscore_subscripts` is missing.

**Notes (Logic & Behavior):**
- Non-strings return `False`.
- Strings containing `"\\"`, `"{"`, or `"}"` return `False`, so existing LaTeX/control tokens are not reclassified.
- Apostrophes are ignored for classification by removing `'` before splitting on `_`.
- With `underscore_subscripts=True`, only the top-level segment before the first `_` controls the decision: length greater than 1 is long.
- With `underscore_subscripts=False`, an underscore-containing name is considered not long only when `len(top_level) + number_of_remaining_components == 1`; otherwise it is long.
- Examples with `underscore_subscripts=True`: `x_y_a -> False`, `Rate_annual -> True`, `x_rake_red -> False`, `AB_x_y -> True`, `category_x -> True`, `x -> False`, `xy -> True`, `234.21 -> False`, `\frac{ -> False`, and `\sin -> False`.

#### Function: `handcalcs.handcalcs.swap_long_var_strs`

**Import Path**: primary `from handcalcs.handcalcs import swap_long_var_strs`; also available as `handcalcs.handcalcs.swap_long_var_strs` when the submodule is imported.

**Signature:**
```python
def swap_long_var_strs(pycode_as_deque: deque, **config_options: Any) -> deque
```

**Parameters:**
- `pycode_as_deque`: parsed expression deque.
- `**config_options`: must provide `underscore_subscripts` for underscore-containing candidate names.

**Returns:**
A new deque where tokens classified by `test_for_long_var_strs` are wrapped in `\mathrm{...}`. Numeric strings are not wrapped.

**Raises:**
- `KeyError` may propagate from long-name classification when `underscore_subscripts` is required but missing.

**Notes (Logic & Behavior):**
- With `underscore_subscripts=True`, only the top-level segment is wrapped and the remainder stays available for later subscript expansion: `cat_xy_u -> \mathrm{cat}_xy_u`.
- With `underscore_subscripts=False`, an underscore-containing long name is wrapped as one upright text segment, preserving underscores inside the braces until the later underscore replacement stage.
- Names without underscores are wrapped as a whole, e.g. `RATE -> \mathrm{RATE}`.
- Nested expressions are processed recursively, e.g. `annual_x` inside a child deque becomes `\mathrm{annual}_x` when underscore subscripts are enabled.

#### Function: `handcalcs.handcalcs.swap_prime_notation`

**Import Path**: primary `from handcalcs.handcalcs import swap_prime_notation`; also available as `handcalcs.handcalcs.swap_prime_notation` when the submodule is imported.

**Signature:**
```python
def swap_prime_notation(d: deque, **config_options: Any) -> deque
```

**Parameters:**
- `d`: parsed expression deque.
- `**config_options`: accepted for pipeline compatibility; this function does not require a specific option key.

**Returns:**
A new deque where all occurrences of the exact substring `"_prime"` within each string token are replaced globally by the apostrophe character (`"'"`). Nested deques are processed recursively.

**Examples:**
- `f_prime_c -> f'_c`
- `eta_prime_prime_c -> eta''_c`
- `phi_prime_prime_prime_c -> phi'''_c`
- `zeta_pr` is unchanged.

### Component: Supporting symbolization behavior

`swap_custom_symbols` supplies the user-defined replacement behavior behind the `custom_symbols` configuration option. It recursively processes nested deques; only string tokens are candidates. For each string token, it iterates `config_options.get("custom_symbols", {})` in dictionary insertion order, replaces the first configured key that appears as a substring of the token with its mapped LaTeX string, stops after that first match, and leaves non-matching tokens unchanged. For example, a configuration such as `{ "V_dot": "\\dot{V}" }` causes `V_dot` to render as `\dot{V}` in the symbolic portion of a rendered calculation.

Later underscore/subscript processing is handled by supporting stages that first treat double underscores as literal spacing and then expand underscore subscripts, including nested subscripts, by adding braces around subscript portions. These stages are deliberately after long-name wrapping so outputs such as `\mathrm{cat}_xy_u` can become valid subscripted LaTeX rather than italic text.

### Component: Configuration contracts

Relevant configuration keys for this ability are:
- `custom_symbols` (`dict`, default `{}`): symbolic-path replacements applied before built-in Greek, prime, long-name, and underscore handling. Insertion order matters because only the first matching key is used for each string token.
- `greek_exclusions` (`list`, default `[]`): exact full tokens or exact underscore-separated components that `handcalcs.handcalcs.swap_for_greek` must leave unchanged.
- `underscore_subscripts` (`bool`, default `True`): controls whether underscores are expanded into subscript notation or flattened to LaTeX spacing by `handcalcs.handcalcs.replace_underscores`.

Together, `handcalcs.handcalcs.replace_underscores`, `handcalcs.handcalcs.swap_for_greek`, `handcalcs.handcalcs.swap_long_var_strs`, `handcalcs.handcalcs.swap_prime_notation`, and `handcalcs.handcalcs.test_for_long_var_strs` define the directly exposed identifier-symbolization contract used by the renderer.

## Conditional and annotated calculations

This ability preserves explanatory text and simple single-line `if`/`elif`/`else` calculation flows while rendering only the selected branch. Conditional lines are parsed into a line object that keeps the original branch body separate from the branch that actually renders; inline comments and `##` intertext are carried through to the LaTeX output with their own formatting rules.

### Component: Conditional line data contract

#### Class: `ConditionalLine`

**Import Path**: `from handcalcs.handcalcs import ConditionalLine`

**Signature:**
```python
@dataclass
class ConditionalLine:
    condition: deque
    condition_type: str
    expressions: deque
    raw_condition: str
    raw_expression: str
    true_condition: deque
    true_expressions: deque
    comment: str
    latex_condition: str
    latex_expressions: str
    latex: str
```

**Role and field semantics:**
- `condition` stores the parsed condition expression. For `else`, it is `deque([""])`, with `raw_condition == ""`.
- `condition_type` is the literal branch type: `"if"`, `"elif"`, or `"else"`.
- `expressions` always stores the parsed/categorized branch body, even when the branch is not selected.
- `raw_expression` stores the text after the colon with surrounding whitespace stripped during `create_conditional_line` construction.
- `true_condition` and `true_expressions` are initialized to `deque([])` and are populated only for the selected branch.
- `latex_condition`, `latex_expressions`, and `latex` are initialized to empty strings and are filled during formatting.
- `comment` is the text after the first inline `#` split performed by line categorization; that split preserves the text after `#` as-is except for the removed marker.

Supporting pipeline helpers named `categorize_line`, `create_conditional_line`, `split_conditional`, `test_for_conditional_line`, `ConditionalEvaluator`, and the module-level `swap_conditional` implement this contract. They are part of the renderer’s internal line pipeline: categorization builds `ConditionalLine`, conversion decides whether the branch is active, and formatting emits the chosen condition/body.

### Component: Classification of conditionals, comments, and intertext

A line beginning with `##` is treated as intertext before ordinary comment handling. A line beginning with a single `#` is treated as blank/comment-only output. For other lines, categorization removes the first inline `#...` comment using a one-time split before conditional parsing, so conditional parsing normally receives comment-free source and the removed text becomes the line object’s `comment`.

`test_for_conditional_line` uses a permissive substring predicate: a source string is conditional when it contains `":"` and also contains either `"if"` or `"else"` anywhere in the string. It is not a token-boundary parser.

`split_conditional` handles only single physical lines. It splits the line at `:` into a conditional header and branch body, then splits the branch body on `;` so multiple branch expressions can be rendered when written on the same line. Each branch expression is categorized recursively under the same cell override, so a conditional body can contain calculation, parameter, symbolic, or long-line-style objects according to the surrounding cell mode.

### Component: Branch selection semantics

Conditional evaluation is stateful across an `if`/`elif`/`else` chain. A new `if` resets the chain state. For non-`else` branches, the raw condition string is evaluated with the calculated-results namespace available as local names. `else` is treated as true, but it renders only when no earlier branch in the current chain has rendered.

Only the first true legal branch in a chain populates `true_condition` and `true_expressions`; later `elif` or `else` branches are suppressed. Unsupported ordering is also suppressed rather than raised: after an `else`, no following conditional in that chain is allowed to render, and an `if` directly following an `elif` without a reset is treated as an invalid continuation.

For an active non-`else` branch, `true_condition` is a deque containing the symbolic condition, then `"\\rightarrow"`, then the numeric condition wrapped by `"\\left("` and `"\\right)"`. For an active `else`, `true_condition` remains the effectively empty condition deque, and the visible condition header is omitted.

### Component: Rendering active conditional branches

When a non-`else` branch is active, the formatted conditional header begins exactly with:

```text
&\text{Since, }
```

The rendered condition follows, then a colon. If the conditional line has an inline comment, formatting inserts `\;` and the comment string produced by `format_strings(..., comment=True)`. In a fully formatted cell, the header is followed by the configured `line_break` and then the formatted nested expressions. In direct line-level formatting, the separator between the header block and nested expressions is the block-break sequence:

```text
\n\end{aligned}\n\]\n\[\n\begin{aligned}\n
```

Nested branch expressions are passed through the same line formatter as ordinary lines, so calculation alignment and comments inside the chosen branch behave like normal calculation lines. Active `else` branches render only their nested expressions: no `Since` header is emitted, and a comment attached to the `else:` line itself is not emitted as a separate comment line.

Inactive conditional lines leave `true_condition` and `true_expressions` empty and produce no final LaTeX.

### Component: Text formatting helpers

#### Function: `format_strings`

**Import Path**: `import handcalcs.handcalcs` then call `handcalcs.handcalcs.format_strings(...)`

**Signature:**
```python
def format_strings(string: str, comment: bool, **config_options) -> str
```

**Returns:** A plain `str`, or `""` for falsy input.

**Behavior:**
- Leading and trailing whitespace are stripped from the supplied text.
- With `comment=False`, text is wrapped as `"\\textrm{<text>}"`; for example, `" test string "` becomes `"\\textrm{test string}"`.
- With `comment=True`, text is wrapped as `"\\;\\textrm{(<text>)}"`; for example, `" another test string"` becomes `"\\;\\textrm{(another test string)}"`.

#### Intertext lines

Supporting helpers `test_for_intertext_line` and `format_intertext_line` recognize prose lines that start with `##`. Intertext formatting removes the literal `##` marker with a direct replacement and wraps the remaining text as:

```text
& \textrm{...}
```

The remaining text is not trimmed, so a line such as `## note` preserves the leading space after the marker inside `\textrm{ note}`.

## Jupyter cell magics

This ability exposes the notebook-facing magic workflow in `handcalcs.render`: Jupyter cells are executed in the active IPython namespace, optional SymPy rewriting is applied before execution, and the executed source plus post-run values are rendered either as displayed LaTeX (`%%render`) or printed raw LaTeX (`%%tex`).

### Component: Public module and registration lifecycle

`handcalcs.render` is a Jupyter/IPython-oriented module, not a plain utility module. Importing it requires an active IPython shell because import-time decorators register the `%decimal_separator`, `%%render`, and `%%tex` magics against the current shell. Importing it in an unsupported non-IPython process may fail during import; the module’s intended user-facing message for this situation is:

```text
handcalcs.render is intended for a Jupyter environment. Use 'from handcalcs import handcalc' for the decorator interface.
```

Supported public access forms for the three main functions include direct imports from the module and module-attribute access after `import handcalcs.render`.

The extension hook has this public behavior:

```python
def load_ipython_extension(ipython): ...
```

When `%load_ext handcalcs.render` is used, the hook registers only `render` as a cell magic through the supplied `ipython` shell. `tex` and `%decimal_separator` are available through the module’s import-time magic decorators rather than through an explicit registration in `load_ipython_extension`.

The supporting `%decimal_separator` line magic accepts the raw line string. If the supplied line has length exactly `1`, it sets `LatexRenderer.dec_sep` to that character; other lengths leave that renderer attribute unchanged.

### Component: Magic argument parsing

#### Function: `handcalcs.render.parse_line_args`

**Import Path**: primary `from handcalcs.render import parse_line_args`; also supported after `import handcalcs.render` as `handcalcs.render.parse_line_args(...)`.

**Signature:**
```python
def parse_line_args(line: str) -> dict: ...
```

**Returns:**
A dictionary with exactly these keys:

- `"override"`: `str`, default `""`
- `"precision"`: `int | None`, default `None`
- `"sympy"`: `bool`, default `False`
- `"sci_not"`: `bool | None`, default `None`

The schema is the line-argument schema passed to `LatexRenderer` plus the extra `"sympy"` flag, which is consumed by the magic layer before renderer construction.

**Token rules:**
- The input is split with `line.split()`.
- An exact case-insensitive `sympy` token sets `"sympy"` to `True` and is not treated as an override.
- An exact case-insensitive `sci_not` token sets `"sci_not"` to `True`; there is no magic-line token that explicitly sets it to `False`.
- Any token accepted by `int(token)` updates `"precision"`; `0` is a valid precision value.
- Unknown non-integer tokens are ignored.
- Override matching checks whether the lower-cased input token is contained inside one of the valid strings `params`, `long`, `short`, `sympy`, `symbolic`, or `_testing`. This means short prefixes/substrings can match a valid override, while longer strings containing a valid name do not necessarily match. If more than one override-like token is supplied, the last matching token wins.

Examples of normalized results include:

```python
parse_line_args("params 5")
# {"override": "params", "precision": 5, "sympy": False, "sci_not": None}

parse_line_args("short long 3")
# {"override": "long", "precision": 3, "sympy": False, "sci_not": None}

parse_line_args("symbolical, 1 sci_not")
# {"override": "", "precision": 1, "sympy": False, "sci_not": True}
```

### Component: `%%render` cell magic

#### Function: `handcalcs.render.render`

**Import Path**: primary `from handcalcs.render import render`; also supported after `import handcalcs.render` as `handcalcs.render.render(...)`.

**Signature:**
```python
def render(line: str, cell: str) -> str | None: ...
```

**Behavior:**
1. Reads the current IPython user namespace before running the cell.
2. Parses `line` with `handcalcs.render.parse_line_args`.
3. If `"sympy"` is true, rewrites `cell` using the pre-run namespace before execution.
4. Executes the resulting cell in the active IPython shell while suppressing/capturing the cell’s ordinary execution output.
5. If execution is unsuccessful, returns `None` before constructing a renderer and before displaying rendered LaTeX.
6. Uses the post-run user namespace to render the cell through `LatexRenderer(cell, user_ns_postrun, line_args).render()`.
7. Displays the rendered string as an IPython `Latex` object.

**Returns and errors:**
- On a normal successful render, returns `None` after displaying the LaTeX.
- If `parse_line_args(line)["override"] == "_testing"`, it still performs the normal display side effect and additionally returns the generated LaTeX string.
- SymPy preprocessing errors and renderer errors are not swallowed; they propagate to the caller. Only an unsuccessful `ip.run_cell(...)` result is converted into `None`.

For a successful `_testing` call with `cell="x = 99"`, the returned string is exactly:

```python
"\\[\n\\begin{aligned}\nx &= 99 \\; \n\\end{aligned}\n\\]"
```

### Component: `%%tex` cell magic

#### Function: `handcalcs.render.tex`

**Import Path**: primary `from handcalcs.render import tex`; also supported after `import handcalcs.render` as `handcalcs.render.tex(...)`.

**Signature:**
```python
def tex(line: str, cell: str) -> str | None: ...
```

`handcalcs.render.tex` follows the same parsing, optional SymPy preprocessing, execution, failure handling, and post-run namespace rendering lifecycle as `handcalcs.render.render`. The user-visible difference is output: after successful rendering it prints the raw LaTeX string instead of displaying an IPython `Latex` object.

**Returns and errors:**
- On a normal successful call, returns `None` after printing the LaTeX string.
- If `override == "_testing"`, it still prints the LaTeX string and additionally returns it.
- If cell execution itself is unsuccessful, returns `None` before printing or rendering.
- SymPy preprocessing and rendering exceptions propagate.

### Component: SymPy interaction in magics

When the magic line includes the exact `sympy` flag, preprocessing occurs before the cell is executed and uses the pre-run namespace. Rendering then uses the namespace after the rewritten cell has run. This allows visible cell content to refer to already-defined SymPy symbols, expressions, or equalities while still feeding ordinary renderable source to `LatexRenderer`.

The propagated SymPy-rewrite failure that callers must preserve is a `ValueError` for a bare SymPy expression that is not assigned to a new variable, with the message:

```text
The result of a sympy expr must be assigned to a new variable, e.g. x = {line}
```

The exact name `handcalcs.render.tex` refers to the raw-LaTeX cell magic function described above; it is public as a magic and as an importable module attribute even though it shares most of its behavior with `handcalcs.render.render`.

## Function decorator workflow

This ability provides the function-level rendering workflow: `@handcalc(...)` wraps a normal Python function, captures the function body plus runtime namespace when the function is called, renders the body through the main LaTeX renderer, and returns the rendered calculation together with the function’s original result unless direct notebook display is requested.

### Component: Public decorator factory

#### Function: `handcalcs.decorator.handcalc`

**Import Path**: canonical tested form: `from handcalcs.decorator import handcalc`. The same object is also re-exported publicly as `from handcalcs import handcalc` / `import handcalcs; handcalcs.handcalc`.

**Signature:**
```python
def handcalc(
    override: str = "",
    precision: int = 3,
    left: str = "",
    right: str = "",
    scientific_notation: Optional[bool] = None,
    decimal_separator: str = ".",
    jupyter_display: bool = False,
): ...
```

**Decorator usage contract:** `handcalc` is a decorator factory. Supported usage is `@handcalc()` or `@handcalc(...)`. Bare `@handcalc` is not part of the compatible contract because the function object would be treated as the `override` argument.

**Parameters:**
- `override`: forwarded as the renderer override command, using the same mode strings as cell rendering such as `"params"`, `"symbolic"`, `"short"`, and `"long"`.
- `precision`: forwarded as the per-call display precision override.
- `left`, `right`: concatenated around the returned LaTeX string in non-display mode after outer delimiter cleanup.
- `scientific_notation`: forwarded as the per-call scientific-notation toggle (`None` means no decorator-level toggle; the renderer/global configuration still participates in the final behavior).
- `decimal_separator`: accepted by the decorator and exposed to the renderer compatibility path for this workflow; the core renderer’s decimal-separator behavior is otherwise governed by its configuration.
- `jupyter_display`: when true, display the full rendered LaTeX through `IPython.display` and return only the original function result.

**Returns:** Calling `handcalc(...)` returns a decorator. The decorated function accepts arbitrary `*args` and `**kwargs`, forwards them unchanged to the original function, and preserves wrapped-function metadata via `functools.wraps`.

### Component: Wrapped-call behavior and return shape

When a decorated function is called, the wrapper obtains a runtime scope that must be usable as the calculation namespace for `LatexRenderer` and must expose a `.return_value` attribute containing the original function’s return value. Locals, closure values, globals needed by the calculation, and passed arguments must be available through that namespace-like object.

The wrapper builds renderer line arguments equivalent to:
```python
{"override": override, "precision": precision, "sci_not": scientific_notation}
```
and renders the filtered function body with the main `LatexRenderer` workflow.

Return behavior is:
- With `jupyter_display=False` (default), return a 2-tuple:
  ```python
  (latex_code: str, return_value: Any)
  ```
  The second element is exactly the original function return value. If the function returns `locals()`, that locals dictionary is returned unchanged as the second tuple element.
- With `jupyter_display=True`, call `display(Latex(latex_code))` before returning, and return only `scope.return_value`. If the function returns `locals()`, that dictionary is the sole return value.

Source extraction failures, function-execution failures, and rendering failures are not wrapped or converted by the decorator; they propagate to the caller. Display mode requires `IPython.display.Latex` and `IPython.display.display`; behavior without IPython display support is not handled as a stable fallback.

### Component: LaTeX post-processing in non-display mode

`LatexRenderer.render()` normally returns a complete display block with configured outer delimiters, commonly starting with `\[` and ending with `\]`. In non-display mode, the decorator performs a narrow cleanup before returning the string:

1. remove only the first occurrence of the literal `\[`;
2. remove only the last occurrence of the literal `\]`;
3. preserve all remaining newlines and whitespace;
4. return `left + cleaned_latex + right`.

No trimming or normalization is applied after this operation. Consequently, with default renderer delimiters, returned LaTeX commonly begins with a leading newline before `\begin{aligned}` and ends with a trailing newline after `\end{aligned}`.

### Component: Function-source filtering

The rendered cell source is derived from the decorated function’s source by line-based filtering, not by full Python AST reconstruction. Observable filtering rules are intentionally simple:

- The source is split into physical lines and rejoined with `"\n"` after filtering.
- Lines inside docstring-like blocks are skipped only for triple-double-quoted (`"""`) strings recognized at the start of a line after indentation. Single-line triple-double-quoted strings and multi-line triple-double-quoted blocks are handled; this is not a general parser for every valid Python string/docstring form.
- Any line containing the substring `"def"`, `"return"`, or `"@"` anywhere is excluded. This includes decorator syntax, the function definition line, return statements, and any otherwise renderable calculation line containing those substrings.
- Lines not excluded by those checks retain their remaining text/indentation and are passed to the normal renderer as the function-body cell.

### Component: Internal nested closure

`handcalcs.decorator.handcalc.handcalc_decorator` is the name of the nested closure returned by `handcalcs.decorator.handcalc`; it is not a standalone public module path and is not importable as `handcalcs.decorator.handcalc`. Its role is to install the metadata-preserving wrapper that implements the call-time workflow described above.

## Global rendering configuration

This ability provides the shared session defaults that control rendered LaTeX structure, numeric formatting, symbol handling, and persistence. The global configuration is loaded once from the package config file, mutated in memory by a small public API, and read by later rendering calls unless callers pass an explicit config dictionary.

### Component: Public access forms and shared module state

**Import Path:** `import handcalcs`

Package-level attribute access is supported for the mutation API:

```python
handcalcs.set_option(option: str, value: Any) -> None
handcalcs.save_config() -> None
```

**Import Path:** `import handcalcs.global_config`

The module-level API and state are also public:

```python
handcalcs.global_config.set_option(option: str, value: Any) -> None
handcalcs.global_config.save_config() -> None
handcalcs.global_config._config  # dict
```

`handcalcs.__init__` imports `set_option` and `save_config`, so `import handcalcs; handcalcs.set_option(...)` works. Do not rely on wildcard import for these names: package `__all__` contains only `"handcalc"`.

`handcalcs.global_config._config` is initialized eagerly when `handcalcs.global_config` is imported. It is a shared mutable dictionary loaded from the package-local `config.json` located beside the global configuration module, and `set_option(...)` mutates that dictionary in place rather than returning a copy. Later renders using the default global config observe earlier mutations made in the same Python session.

### Component: Persisted configuration schema

Only keys present in the shipped package `config.json` are valid for `set_option(...)`. The default persisted schema is:

- `decimal_separator = "."`
- `latex_block_start = "\\["`
- `latex_block_end = "\\]"`
- `math_environment_start = "aligned"`
- `math_environment_end = "aligned"`
- `line_break = "\\\\[10pt]"`
- `use_scientific_notation = False`
- `display_precision = 3`
- `underscore_subscripts = True`
- `greek_exclusions = []`
- `param_columns = 3`
- `preferred_string_formatter = "L"`
- `custom_symbols = {}`

Renderer helpers may accept ad hoc dictionaries containing additional keys for specialized workflows, but those extra keys are not part of the persisted global configuration API unless they appear in `config.json`.

### Component: Config mutation API

#### Function: `handcalcs.global_config.set_option`

**Signature:**
```python
def set_option(option: str, value: Any) -> None
```

**Behavior:**
Updates `handcalcs.global_config._config[option]` in place.

**Validation:**
- `option` must already exist in `_config`.
- `value` must satisfy `isinstance(value, type(_config[option]))`; there is no string coercion or parsing step.

**Returns:**
- `None`

**Raises:**
- `ValueError` for an unknown option, with the exact message:
  ```text
  {option} is not a valid option that can be set.
  ```
- `ValueError` for a known option with an invalid value type, with the exact message:
  ```text
  Option, {option}, must be set with a value of type {type(_config[option])}, not {type(value)}.
  ```

The function docstring lists the currently available options and their defaults, matching the loaded config schema.

#### Function: `handcalcs.global_config.save_config`

**Signature:**
```python
def save_config() -> None
```

**Behavior:**
Writes the current in-memory `_config` dictionary back to the same package-local `config.json` path used during import. It does not write to the current working directory or to a user-specific config location.

**Returns:**
- `None`

Use `set_option(...)` for session-only changes. Call `save_config()` only when the current `_config` should become the future import-time baseline.

### Component: Renderer interaction and option effects

`handcalcs.handcalcs.LatexRenderer.render` accepts an optional `config_options` dictionary. When omitted, it uses the shared `handcalcs.global_config._config` object as its default configuration, so later calls reflect prior `set_option(...)` mutations.

The global scientific-notation setting and a per-cell scientific-notation flag combine as a toggle rule: if the cell flag is falsy or `None`, the renderer uses `use_scientific_notation`; if the cell flag is truthy, the renderer uses the opposite of `use_scientific_notation`.

User-visible meanings of the persisted keys:

- `decimal_separator`: replaces decimal points in rendered numeric strings, e.g. `.` versus `,`.
- `latex_block_start` / `latex_block_end`: outer display math delimiters.
- `math_environment_start` / `math_environment_end`: LaTeX environment names inside the block.
- `line_break`: separator inserted between rendered lines and active conditional branches.
- `use_scientific_notation`: default for numeric scientific-notation rendering.
- `display_precision`: default precision when no cell/decorator precision override is supplied.
- `underscore_subscripts`: controls whether underscores become subscript notation; when false, underscores are rendered as LaTeX spacing instead.
- `greek_exclusions`: names/components that should remain literal instead of being converted to Greek symbols.
- `param_columns`: number of columns used in parameter-style rendering.
- `preferred_string_formatter`: formatter suffix used when formatting objects that support Python formatting.
- `custom_symbols`: mapping of text replacements applied during symbol conversion. For each string token, mappings are scanned in insertion order; the first key contained as a substring is replaced with its mapped LaTeX text, then scanning for that token stops.

Example public workflow:

```python
import handcalcs

handcalcs.set_option("display_precision", 4)
handcalcs.set_option("param_columns", 5)
handcalcs.set_option("custom_symbols", {"V_dot": "\\dot{V}"})
# Optional persistence:
handcalcs.save_config()
```

## SymPy expression support

This ability lets notebook-facing SymPy content be rewritten into the Python-like calculation text that the normal renderer already understands. The SymPy rewrite step is a pre-execution text conversion driven by names already present in the caller’s namespace; separately, the value formatter renders actual SymPy objects by rounding SymPy floats and delegating LaTeX output to SymPy.

### Component: Public SymPy rewrite module

The verified public surface is the module `handcalcs.sympy_kit`, accessed by module attributes rather than package-root function re-exports.

**Import Path**: `from handcalcs import sympy_kit`; access as `sympy_kit.<function>(...)`
**Also supported module import form**: `import handcalcs.sympy_kit as sk`; access as `sk.<function>(...)`

#### Function: `handcalcs.sympy_kit.sympy_cell_line_lists`

**Import Path**: `from handcalcs import sympy_kit`; access `sympy_kit.sympy_cell_line_lists(...)`

**Signature:**
```python
def sympy_cell_line_lists(cell: str) -> List[List[str]]
```

**Behavior:**
- Splits `cell` on newline characters.
- Splits each line on every `"="` character, not only the first one.
- Strips leading and trailing whitespace from every split component.
- Returns the resulting list of per-line component lists.

Examples:
- `"x = 9\ny = 10"` returns `[["x", "9"], ["y", "10"]]`.
- A line with multiple equality characters is represented with more than two components after stripping.

#### Function: `handcalcs.sympy_kit.test_sympy_parents`

**Import Path**: `from handcalcs import sympy_kit`; access `sympy_kit.test_sympy_parents(...)`

**Signature:**
```python
def test_sympy_parents(sympy_cls: str, parents: tuple) -> bool
```

**Behavior:**
Returns `True` if `sympy_cls` appears as a substring of `str(parent)` for any item in `parents`; otherwise returns `False`. For example, searching for `"Base"` in parents containing `"Base"` is true, while searching for `"Expression"` in `("Equation", "Base")` is false.

#### Function: `handcalcs.sympy_kit.test_for_sympy_expr`

**Import Path**: `from handcalcs import sympy_kit`; access `sympy_kit.test_for_sympy_expr(...)`

**Signature:**
```python
def test_for_sympy_expr(obj_str: str, var_dict: dict) -> bool
```

**Behavior:**
- If `obj_str` exists in `var_dict`, inspects the object’s type ancestry with `test_sympy_parents(...)` and returns `True` when it matches `"sympy.core.basic.Basic"`.
- Existing non-SymPy values return `False`.
- If `obj_str` is absent from `var_dict`, the function has no explicit false return and therefore returns `None`. Callers should treat the result by truthiness rather than requiring a strict boolean.
- SymPy equality objects also satisfy this broad SymPy-expression predicate; callers that need equality-specific behavior should check `handcalcs.sympy_kit.test_for_sympy_eqn` first.

#### Function: `handcalcs.sympy_kit.test_for_sympy_eqn`

**Import Path**: `from handcalcs import sympy_kit`; access `sympy_kit.test_for_sympy_eqn(...)`

**Signature:**
```python
def test_for_sympy_eqn(obj_str: str, var_dict: dict) -> bool
```

**Behavior:**
- If `obj_str` exists in `var_dict`, inspects the object’s type ancestry with `test_sympy_parents(...)` and returns `True` when it matches `"sympy.core.relational.Equality"`.
- Existing non-equality values return `False`.
- If `obj_str` is absent from `var_dict`, the function has no explicit false return and therefore returns `None`.

#### Function: `handcalcs.sympy_kit.get_sympy_obj`

**Import Path**: `from handcalcs import sympy_kit`; access `sympy_kit.get_sympy_obj(...)`

**Signature:**
```python
def get_sympy_obj(obj_str: str, var_dict: dict) -> Any
```

**Behavior:**
- Retrieves `var_dict[obj_str]` using direct dictionary lookup.
- Missing names propagate the normal dictionary `KeyError`; they are not converted to `None` or `False`.
- If the retrieved value is a `list` of length exactly `1`, returns the sole element of that list. Other values, including longer lists, are returned unchanged.

### Component: SymPy cell-to-Python text conversion

#### Function: `handcalcs.sympy_kit.convert_sympy_cell_to_py_cell`

**Import Path**: `from handcalcs import sympy_kit`; access `sympy_kit.convert_sympy_cell_to_py_cell(...)`

**Signature:**
```python
def convert_sympy_cell_to_py_cell(cell: str, var_dict: dict) -> str
```

**Parameters:**
- `cell`: multiline source text to rewrite.
- `var_dict`: namespace used only for lookups of names already present before the cell is executed.

**Returns:**
A rewritten multiline string joined with `"\n"`.

**Raises:**
- `ValueError` for a bare line naming a generic SymPy expression that is neither a SymPy equality nor a SymPy symbol. The exact message is:
  ```text
  The result of a sympy expr must be assigned to a new variable, e.g. x = {line}
  ```
  where `{line}` is replaced by the original line text.

**Notes (Logic & Behavior):**
- The conversion is a pure text rewrite plus namespace lookup. It does not execute `cell` and does not mutate `var_dict`.
- Lines are processed independently after splitting `cell` on `"\n"`.
- Assignment-like lines are detected by the presence of `"="` and split only once on the first equality character (`line.split("=", 1)`). This differs from `sympy_cell_line_lists`, which splits every equality character.
- For assignment-like lines:
  - The right-hand side is stripped to obtain the object name to look up.
  - If that name resolves to a SymPy equality, the output ignores the written left-hand side and becomes `"{eq.lhs}={eq.rhs}"` with no spaces inserted around `=`.
  - If that name resolves to a non-equality SymPy expression, the original left-hand substring is preserved exactly and concatenated with `"="` plus `str(sym_obj)`. Thus `"k = c"` with `c = a + b` becomes exactly `"k =a + b"`.
  - If the right-hand name is not a recognized SymPy object, the original line is preserved unchanged, including spacing and content.
- For lines without an equality character, branch precedence is: SymPy equality name → SymPy symbol name → generic SymPy expression error → unchanged non-SymPy line.
  - A bare equality name such as `d` for `Eq(2*a + b, 14)` becomes `"2*a + b=14"`.
  - A bare SymPy symbol name becomes `str(symbol)`.
  - A bare generic expression such as a name bound to `a + b` raises the `ValueError` above.
  - Non-SymPy bare lines are preserved unchanged.

In the notebook magic workflow, `%%render sympy` and `%%tex sympy` call `handcalcs.sympy_kit.convert_sympy_cell_to_py_cell` before running the cell, using the pre-run IPython namespace. The rewritten source is then executed and rendered through the standard `LatexRenderer` pipeline.

### Component: SymPy values in the main formatter

When the normal value-rendering path receives an object with SymPy behavior, it rounds embedded `sympy.Float` atoms according to the active precision and scientific-notation setting, then renders the result with SymPy’s LaTeX generation. This is part of the existing `latex_repr`/line-rendering workflow rather than a separate public SymPy rewrite API.

Observable formatting examples for the expression `12.3456789 * a + 1.23456789e-55 * b` are:
- with precision `3` and scientific notation enabled: `"12.35 a + 1.235 \\cdot 10^{-55} b"`
- with precision `4` and scientific notation disabled: `"12.3457 a"`

This feature rewrites references to SymPy objects already available in the namespace; it is not a general SymPy parser, solver, or evaluator for arbitrary new SymPy code inside the cell.

## Integration and notebook export helpers

This ability adds two notebook/reporting integrations around the core renderer: integral-aware token rewriting for simple numeric integration calls, and nbconvert exporters that hide code inputs while preserving rendered outputs.

### Component: Integral-aware expression rewriting

#### Function: `handcalcs.handcalcs.swap_integrals`

**Import Path**: primary `from handcalcs.handcalcs import swap_integrals`; also available as `handcalcs.handcalcs.swap_integrals` after `import handcalcs` in the package’s normal import flow.

**Signature:**
```python
def swap_integrals(d: deque, calc_results: dict, **config_options) -> deque: ...
```

**Parameters:**
- `d`: a parsed expression `collections.deque`. For integration rendering it must represent a function-style call whose first token is exactly `"quad"` or `"integrate"`, with positional argument tokens arranged like `deque(["quad", deque([func_name, ",", lower_bound, ",", upper_bound])])`.
- `calc_results`: runtime namespace mapping used to resolve `func_name` to the Python function that defines the integrand.
- `**config_options`: accepted for compatibility with the renderer’s conversion pipeline; no specific option is part of this helper’s public behavior.

**Returns:**
- If `d[0]` is neither `"quad"` nor `"integrate"`, returns `d` unchanged.
- For a recognized integration call, returns a new `deque` with this schema:
  ```python
  deque([
      "\\int_{", lower_bound, "}", "^", "{", upper_bound, "}",
      parsed_integrand_deque,
      "\\; d<variable_name>",
  ])
  ```
  The lower and upper bounds are preserved as the original parsed bound tokens; they are not replaced by values from `calc_results`. The integrand is reparsed into the same nested expression-deque format used by the rest of `handcalcs`, not inserted as pre-rendered LaTeX text.

**Behavior notes:**
- The integrand function is resolved by name from `calc_results`; the function’s simple returned expression supplies the integrand body.
- The differential variable is the function parameter name used by the integrand function. Type annotations and surrounding signature punctuation are not part of the rendered variable token; a function parameter `x` produces a final differential token like `"\\; dx"`.
- The returned deque must remain compatible with downstream expression-conversion passes. In the normal renderer, `quad` calls are routed through this helper during math-function conversion; direct calls to `swap_integrals` also recognize `integrate`.
- Unsupported or malformed integration shapes are not specially validated. Missing namespace entries, non-callable or non-introspectable integrands, unexpected argument positions, or unparsable integrand bodies may therefore surface the underlying lookup, indexing, introspection, or parsing exception rather than a custom `handcalcs` error.

**Example:**
```python
swap_integrals(
    deque(["quad", deque(["int_func", ",", "a", ",", "b"])]),
    {"int_func": int_func, "a": 3, "b": 2},
)
```
where `int_func(x)` returns `x**2 + 3 * x`, produces:
```python
deque([
    "\\int_{", "a", "}", "^", "{", "b", "}",
    deque([deque(["x", "**", "2"]), "+", "3", "*", "x"]),
    "\\; dx",
])
```

### Component: nbconvert exporters with hidden inputs

**Import Path**: `from handcalcs.exporters import HTMLHideInputExporter, PDFHideInputExporter, LatexHideInputExporter`

These exporter classes are public nbconvert integrations. Each must subclass the corresponding nbconvert exporter class and make new instances default to `exclude_input == True`, without changing the parent exporter’s normal default.

| Class | Signature | Parent class | `export_from_notebook` | Instance default |
| --- | --- | --- | --- | --- |
| `HTMLHideInputExporter` | `class HTMLHideInputExporter(nbconvert.HTMLExporter): ...` | `nbconvert.HTMLExporter` | `"HTML Hide Input"` | `exclude_input is True` |
| `PDFHideInputExporter` | `class PDFHideInputExporter(nbconvert.PDFExporter): ...` | `nbconvert.PDFExporter` | `"PDF Hide Input"` | `exclude_input is True` |
| `LatexHideInputExporter` | `class LatexHideInputExporter(nbconvert.LatexExporter): ...` | `nbconvert.LatexExporter` | `"LaTeX Hide Input"` | `exclude_input is True` |

For each subclass, instantiating the direct parent class separately should still report the parent’s default `exclude_input == False`; the hide-input behavior is local to the `handcalcs` subclasses.

### Component: nbconvert discovery hooks

The package metadata exposes the hide-input exporters through nbconvert entry points under the `nbconvert.exporters` group:

- `HTML_NoInput = "handcalcs.exporters:HTMLHideInputExporter"`
- `PDF_NoInput = "handcalcs.exporters:PDFHideInputExporter"`
- `LaTeX_NoInput = "handcalcs.exporters:LatexHideInputExporter"`

These names are the notebook export integration surface used by Jupyter/nbconvert to offer HTML, PDF, and LaTeX exports with input cells suppressed.

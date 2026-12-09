Implement the Python repository from scratch in `/workspace/formulae` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`formulae` is a Python library for turning Wilkinson-style statistical formulas into model descriptions and design matrices, with explicit support for mixed-effects syntax. It is aimed at workflows where users specify models as formulas over a `pandas.DataFrame` and need both common effects and group-specific effects encoded in a form that downstream modeling code can consume.

The package is primarily a library API rather than a CLI or service. Its main public entry points are `model_description()`, which parses a formula into an internal model representation, and `design_matrices()`, which evaluates that representation against data to produce response, common-effects, and group-effects matrices. This makes `formulae` suitable as a backend for higher-level modeling libraries such as Bambi, while still being usable on its own wherever formula parsing and matrix construction are needed.

At a high level, the repository covers these workflows:
- **Formula parsing and model expansion**: scan, parse, and resolve formulas with operators such as `~`, `+`, `:`, `*`, `/`, `**`, grouping, and random-effects `|` terms.
- **Design matrix generation**: build matrix objects for responses, fixed effects, and random effects, with term-level slicing and dataframe/array views.
- **Categorical encoding and contrasts**: encode categorical predictors and interactions using built-in contrast schemes such as treatment and sum coding.
- **Formula-aware transforms**: evaluate special terms such as categorical coercions, binary and proportion responses, offsets, splines, and polynomial/stateful transforms.
- **Prediction-time re-evaluation**: reuse learned transform state and stored encodings on new data, with configurable handling of unseen categorical levels.

A package-level configuration object exposes runtime policies for evaluation behavior, including how unseen categories are handled when formulas are applied to new datasets.

## Formula parsing pipeline

The parsing pipeline converts a Wilkinson-style formula string into a resolved `formulae.terms.terms.Model`: `formulae.scanner.Scanner` produces `formulae.token.Token` objects, `formulae.parser.Parser` builds expression nodes from `formulae.expr`, and `formulae.model_description.model_description` resolves those nodes into model terms.

### Component: Tokenization

#### Class: `formulae.scanner.Scanner`

**Import Path**: `from formulae.scanner import Scanner`

**Signature**:
```python
class Scanner:
    def __init__(self, code: str) -> None: ...
    def scan(self, add_intercept: bool = True) -> list[Token]: ...
```

**Behavior**:
- `Scanner(code)` requires a non-empty string-like `code`; an empty string raises `ScanError("'code' is a string of length 0.")`.
- `scan(add_intercept=True)` returns a token list and always appends `Token("EOF", "")`.
- With `add_intercept=True`, it inserts `Token("NUMBER", "1", 1)` and `Token("PLUS", "+")` at the formula start when there is no `~`, or immediately after the single `~` when a response is present. With `add_intercept=False`, no implicit intercept tokens are inserted anywhere.
- More than one `~` raises `ScanError("There is more than one '~' in model formula")`.
- Unsupported characters such as `#`, `;`, `^`, and `&` raise `ScanError("Unexpected character: X")`, where `X` is the offending character.
- Unterminated single- or double-quoted strings raise `ScanError("Unterminated string.")`. Backquoted names are scanned through the next backquote and become `BQNAME` tokens; malformed unclosed backquotes are not normalized into `ScanError`.

Recognized token kinds include: `IDENTIFIER`, `BQNAME`, `NUMBER`, `STRING`, `PYTHON_LITERAL`, `LEFT_PAREN`, `RIGHT_PAREN`, `LEFT_BRACKET`, `RIGHT_BRACKET`, `LEFT_BRACE`, `RIGHT_BRACE`, `COMMA`, `PERIOD`, `PLUS`, `MINUS`, `STAR`, `STAR_STAR`, `SLASH`, `SLASH_SLASH`, `COLON`, `PIPE`, `TILDE`, `EQUAL`, `EQUAL_EQUAL`, `BANG`, `BANG_EQUAL`, `LESS`, `LESS_EQUAL`, `GREATER`, `GREATER_EQUAL`, `MODULO`, and `EOF`. Identifiers start with an alphabetic character and may then contain letters, digits, `.`, and `_`; dotted names such as `np.log` are a single `IDENTIFIER`. `True`, `False`, and `None` are `PYTHON_LITERAL` tokens carrying the corresponding Python value.

#### Class: `formulae.token.Token`

**Import Path**: `from formulae.token import Token`

**Signature**:
```python
class Token:
    def __init__(self, kind: str, lexeme: str, literal=None) -> None: ...
```

A `formulae.token.Token` stores public attributes `kind`, `lexeme`, and `literal`. Equality is structural over all three attributes.

### Component: AST construction

#### Class: `formulae.parser.Parser`

**Import Path**: `from formulae.parser import Parser`

**Signature**:
```python
class Parser:
    def __init__(self, tokens: list[Token]) -> None: ...
    def parse(self): ...
    def call(self): ...
```

`formulae.parser.Parser.parse` returns the root expression node. Operator precedence, from lower to higher, is assignment `=`, formula `~`, random-effects `|`, comparisons, `+`/`-`, `*`/`/`, `:`, `**`, unary `+`/`-`, then calls and primaries. The scanner can emit tokens such as `SLASH_SLASH`, `BANG`, `PERIOD`, and `MODULO` that are not supported as resolved formula operators.

**Parse contracts and errors**:
- Assignment is only valid with a `Variable` on the left. Invalid targets raise `ParseError("Invalid assignment target.")`.
- The right-hand side of `=` is parsed at addition precedence, not as a full formula expression.
- `formulae.parser.Parser.call` parses a primary followed by zero or more `(...)` call suffixes, so chained call syntax is representable. Call arguments are expressions; keyword-style arguments are represented as `Assign` nodes. Missing call close raises `ParseError("Expect ')' after arguments.")`.
- Parentheses missing a close raise `ParseError("Expect ')' after expression.")`; subset brackets missing a close raise `ParseError("Expect ']' after level name.")`; braced identity expressions missing a close raise `ParseError("Expect '}' after expression.")`.
- Unknown primary tokens raise `ParseError("Don't know how to parse 'LEXEME'")`.
- `x['b']` parses as a `Variable` whose `name` is the original identifier token and whose `level` is `Literal('b')`. `x[y]` is accepted only when `y` is a plain identifier and is converted to `Literal('y')`. Nested subset notation raises `ParseError("Are you using nested brackets? Why?")`; non-string/non-identifier levels raise `ParseError("Subset notation only allows a string or an identifer.")`.
- `{expr}` is parsed anywhere a primary is allowed and becomes a call equivalent to `I(expr)`.
- Unary `+` and `-` produce a unary expression node with `operator` and `right`; this is the parse form used for formulas such as `-1`.

### Component: Expression node schemas in `formulae.expr`

Each expression class below supports structural equality over its stored fields and `accept(visitor)`, dispatching to the corresponding `visit...Expr` method used by the resolver.

- `formulae.expr.Assign`
  **Import Path**: `from formulae.expr import Assign`
  **Signature**: `Assign(name, value)` stores `name` and `value`.
- `formulae.expr.Binary`
  **Import Path**: `from formulae.expr import Binary`
  **Signature**: `Binary(left, operator, right)` stores `left`, `operator`, and `right`; `operator` is a `Token`.
- `formulae.expr.Call`
  **Import Path**: `from formulae.expr import Call`
  **Signature**: `Call(callee, args)` stores `callee` and a list `args`.
- `formulae.expr.Grouping`
  **Import Path**: `from formulae.expr import Grouping`
  **Signature**: `Grouping(expression)` stores `expression`.
- `formulae.expr.Literal`
  **Import Path**: `from formulae.expr import Literal`
  **Signature**: `Literal(value, lexeme=None)` stores `value` and `lexeme`; string literals preserve the quoted source text in `lexeme`.
- `formulae.expr.QuotedName`
  **Import Path**: `from formulae.expr import QuotedName`
  **Signature**: `QuotedName(expression)` stores the original `BQNAME` token as `expression`.
- `formulae.expr.Variable`
  **Import Path**: `from formulae.expr import Variable`
  **Signature**: `Variable(name, level=None)` stores the original identifier `Token` as `name` and an optional `level` expression.

### Component: End-to-end model description

#### Function: `formulae.model_description.model_description`

**Import Path**: `from formulae.model_description import model_description`
**Also exported**: `from formulae import model_description`

**Signature**:
```python
def model_description(formula: str) -> Model: ...
```

`formulae.model_description.model_description` returns a `formulae.terms.terms.Model`. Single term-like resolutions are wrapped into a `Model`; resolved `Model` objects are returned as the public result.

**Observable resolution contract**:
- Plain variables include an implicit intercept: `"x"` resolves like `Model(Intercept(), Term(Variable("x")))`. Identifiers may contain underscores and trailing digits; backquoted names resolve with surrounding backquotes stripped, e.g. `` `$%!N4m3##!! NNN` `` becomes `Variable("$%!N4m3##!! NNN")`.
- `+` adds terms and avoids duplicates; `-` removes matching common or group-specific terms. For example, `"x + y"` contains intercept, `x`, and `y`, while `"x - y"` contains intercept and `x`.
- `:` creates interaction terms: `"x:y"` contains `Term(Variable("x"), Variable("y"))`; `"x:(z + y)"` distributes to `x:z` and `x:y`.
- `*` expands to main effects plus interactions: `"x*y"` gives `x`, `y`, and `x:y`; `"x*(z + y)"` gives `x`, `z`, `y`, `x:z`, and `x:y`.
- `/` keeps the left side and nests the right side into interactions: `"x / y"` gives `x` and `x:y`; `"x / (z + y)"` gives `x`, `x:z`, and `x:y`.
- `**` over a grouped additive expression expands interactions up to the positive integer order, while `x ** 2` as an individual variable leaves `x` as the formula term; mathematical powers should be written inside `I(...)` or `{...}`.
- `|` creates group-specific terms. `"x + (1|g)"` contains common intercept and `x` plus `GroupSpecificTerm(Intercept(), Term(Variable("g")))`. `"0 + (a*b|h+g)"` expands the expression side `1 + a + b + a:b` across grouping factors `h` and `g`, producing group-specific intercepts and slopes for each factor. `"0 + (0 + a*b|h+g)"` omits the group-specific intercepts.
- `~` attaches the left side as a `Response` and resolves the right side as predictors. `"threecats['b'] ~ continuous + dummy"` resolves to a response equivalent to `Response(Term(Variable("threecats", level="b")))` plus intercept, `continuous`, and `dummy` common terms.
- `"-1"` resolves to an empty `Model()`, reflecting intercept removal. Unary negation during model resolution is only meaningful for `0` or `1`; other unary negations raise a resolver error.
- Invalid resolved operator/type combinations such as `"x:5"`, `"x:(1|g)"`, `"x*(1|g)"`, `"x / 5"`, and `"x / (1|g)"` raise `TypeError` during model-description resolution.

The full behavior of the returned `Model`, `Term`, `Response`, and `GroupSpecificTerm` objects is defined by the model term algebra layer; this section fixes how formula syntax reaches those objects.

## Model term algebra

The term-algebra layer represents resolved formula pieces as composable response, intercept, common-effect, interaction, and group-specific term objects. These objects are the values produced by the resolver for formula operators such as `+`, `-`, `:`, `*`, `/`, `**`, `|`, and `~`, and their names, labels, levels, and variable sets become stable identifiers for later design-matrix construction.

### Component: Public term objects and state

#### Class: `formulae.terms.terms.Intercept`

**Import Path**: `from formulae.terms import Intercept`

```python
class Intercept:
    def __init__(self) -> None: ...
    def set_type(self, data, env) -> None: ...
    def set_data(self, encoding) -> None: ...
    def eval_new_data(self, data) -> np.ndarray: ...
    @property
    def labels(self) -> list[str]: ...
```

`Intercept()` represents the model intercept (`1`). It has `name == "Intercept"`, `kind == "intercept"`, `data is None` until evaluated, `len is None` until typed, and `var_names == set()`. Equality is by class, so all intercept objects compare equal.

- `formulae.terms.terms.Intercept.set_type(data, env)` stores the row count from `data.shape[0]` and ignores `env`.
- `formulae.terms.terms.Intercept.set_data(encoding)` ignores `encoding` and stores a one-dimensional integer NumPy array of ones of length `self.len`.
- `formulae.terms.terms.Intercept.eval_new_data(data)` returns a one-dimensional integer array of ones of length `data.shape[0]`.
- `formulae.terms.terms.Intercept.labels` is always `['Intercept']`.

A `NegatedIntercept` is the compatibility object used for `0` and `-1`. It suppresses or cancels an intercept in algebraic combinations and is accepted by `Model`, but should not remain as a meaningful evaluated design-matrix term. `NegatedIntercept | ...` raises `ValueError("At least include an intercept in '|' operation")`.

#### Class: `formulae.terms.terms.Term`

**Import Path**: `from formulae.terms import Term`

```python
class Term:
    def __init__(self, *components) -> None: ...
    def set_type(self, data, env) -> None: ...
    def set_data(self, spans_intercept) -> None: ...
    def eval_new_data(self, data) -> np.ndarray: ...
    @property
    def labels(self): ...
    @property
    def levels(self): ...
    @property
    def spans_intercept(self) -> bool: ...
```

`Term(*components)` represents a common-effect main effect or interaction. Components are normally `Variable` or `Call` instances. Duplicate components are removed at construction while preserving first occurrence order. Public state includes `components`, `data`, `kind`, `name`, and `var_names`; `name` is the `:`-joined component names in stored order. Equality compares ordered component lists.

- `formulae.terms.terms.Term.set_type(data, env)` calls `set_type(data)` on `Variable` components and `set_type(data, env)` on `Call` components. Any other component raises `ValueError("Can't set type on Term because at least one of the components is of the unexpected type {type(component)}.")`. A one-component term takes that component’s kind; a multi-component term gets `kind == "interaction"`.
- `formulae.terms.terms.Term.set_data(spans_intercept)` accepts either a `bool` applied to all components or a `dict` mapping component names to booleans. Other inputs raise `ValueError` with message prefix `Encoding is of unexpected type`. For interactions, component values are expanded into the interaction design block; otherwise `data` is the single component value.
- `formulae.terms.terms.Term.eval_new_data(data)` re-evaluates components on new data and returns either the single component result or the interaction matrix.
- `formulae.terms.terms.Term.labels` returns `None` before typing, the component labels for main effects, or Cartesian-product labels joined with `:` for interactions.
- `formulae.terms.terms.Term.levels` returns `None` for untyped, numeric, or proportion terms. For categorical main effects it returns contrast labels unless the component has a non-`None` `reference`. For interactions, levels are Cartesian-product combinations joined with `", "`; categorical contrast labels are used, and multi-column numeric components contribute positional strings such as `'0'`, `'1'`.
- `formulae.terms.terms.Term.spans_intercept` is `True` only when every component spans the intercept.

#### Class: `formulae.terms.terms.GroupSpecificTerm`

**Import Path**: `from formulae.terms import GroupSpecificTerm`

```python
class GroupSpecificTerm:
    def __init__(self, expr, factor) -> None: ...
    def set_type(self, data, env) -> None: ...
    def set_data(self, spans_intercept) -> None: ...
    def eval_new_data(self, data) -> np.ndarray: ...
    @property
    def name(self) -> str: ...
    @property
    def labels(self) -> list[str]: ...
```

`GroupSpecificTerm(expr, factor)` represents `(expr | factor)`. `expr` must behave as an `Intercept` or `Term`; `factor` must be a `Term`. Public state includes `expr`, `factor`, `data`, `groups`, `kind`, and `var_names`. Equality and hashing use both `expr` and `factor`.

- `formulae.terms.terms.GroupSpecificTerm.name` is `"1|{factor.name}"` for intercept expressions and `"{expr.name}|{factor.name}"` otherwise. Invalid sides raise `ValueError("Invalid LHS expression for group specific term")` or `ValueError("Invalid RHS expression for group specific term")`.
- `formulae.terms.terms.GroupSpecificTerm.set_type(data, env)` types each grouping-factor component, then treats the factor as categorical; unsupported factor components raise `ValueError("Can't set type on GroupSpecificTerm because at least one of the components is of the unexpected type {type(component)}.")`. It then types the expression side.
- `formulae.terms.terms.GroupSpecificTerm.set_data(spans_intercept)` evaluates `expr` with the supplied encoding flag and always evaluates `factor` as intercept-spanning. It stores factor level combinations in `groups`, sets `kind` from `expr.kind`, and stores the crossed group-specific design block in `data`.
- `formulae.terms.terms.GroupSpecificTerm.eval_new_data(data)` re-evaluates both sides. Rows whose grouping-factor encoding is all zeros are treated as unseen groups by adding one new indicator column for those rows before crossing with the expression matrix.
- `formulae.terms.terms.GroupSpecificTerm.labels` is intended after typing/data setup. For random intercepts, expression levels are `['1']`; otherwise `expr.labels` are crossed with `factor.labels` as `"{level}|{group}"`, e.g. `['1|g[A]', '1|g[B]']`.

#### Class: `formulae.terms.terms.Response`

**Import Path**: `from formulae.terms import Response`

```python
class Response:
    def __init__(self, term) -> None: ...
    def set_type(self, data, env) -> None: ...
    def set_data(self) -> None: ...
```

`Response(term)` wraps the left-hand side of `~`. The wrapped `term` must be a `Term` with exactly one component; construction sets that component’s `is_response = True`.

**Raises**:
- `ValueError(f"The response term must contain only one component, not {n}.")` when the term has more than one component.
- `ValueError(f"The response term must be of class Term, not {type(term)}.")` for non-`Term` inputs.

`formulae.terms.terms.Response.set_type(data, env)` delegates to the wrapped term. `formulae.terms.terms.Response.set_data()` calls the wrapped term with `spans_intercept=True`. `Response + predictors` is the internal representation of `~`: adding a `Term`, `GroupSpecificTerm`, or `Intercept` returns `Model(predictor, response=self)`, and adding a `Model` attaches the response to that model.

#### Class: `formulae.terms.terms.Model`

**Import Path**: `from formulae.terms import Model`

```python
class Model:
    def __init__(self, *terms, response=None) -> None: ...
    def add_response(self, term): ...
    @property
    def terms(self) -> list: ...
```

`Model(*terms, response=None)` is the resolved model container. It partitions positional terms into `common_terms` and `group_terms` using `GroupSpecificTerm` membership, stores optional `response`, and exposes `var_names` as the union of all term and response variable names. `formulae.terms.terms.Model.terms` returns `common_terms + group_terms` in that order. Model equality compares the set of all terms plus response equality, so equality is not list-order-sensitive.

**Raises**:
- `ValueError("Response must be of class Response.")` for an invalid `response`.
- `ValueError("There is a least one term of an unexpected class.")` for invalid positional terms.
- `formulae.terms.terms.Model.add_response(term)` accepts only `Response`, stores it on `self.response`, returns `self`, and otherwise raises `ValueError("not Response")`.

### Component: Operator algebra contracts

The resolver maps formula syntax onto these Python operators. Unsupported combinations naturally raise `TypeError` via Python operator dispatch; this is the expected outcome for expressions such as common-effect interactions with group-specific terms.

- `+` is set-union-like. Duplicate `Term`, `Intercept`, and `GroupSpecificTerm` objects are not added twice when routed through a `Model`. `Intercept + NegatedIntercept` and `NegatedIntercept + Intercept` produce an empty `Model()`.
- `-` is set-difference-like. Removing a present common or group-specific term deletes it; removing an absent term leaves the left side unchanged. `Intercept - Intercept` produces `Model()`.
- `:` is implemented by `__matmul__`. `Term @ Term` returns a single interaction `Term`; `Term @ Model` and `Model @ Term/Model` distribute over common terms only. A numeric literal term on the right side raises `TypeError("Interaction with numeric does not make sense.")`.
- `*` expands to main effects plus interactions. For example, `x * y` gives `x + y + x:y`, and distribution over grouped common terms preserves the left-to-right product ordering. Numeric literal terms on the right side raise `TypeError("Interaction with numeric does not make sense.")`.
- `/` keeps the left side and adds nested interactions with the right side: `x / y` gives `x + x:y`, and `x / (z + y)` gives `x + x:z + x:y`. Numeric literal terms on the right side raise `TypeError("Interaction with numbers does not make sense.")`.
- `**` on a `Model` with a positive integer literal term includes interactions among common terms up to that order; invalid powers raise `ValueError("Power must be a positive integer.")`. `Term ** positive_integer_literal` returns the original term and is used only for formula exponent notation, not mathematical powers.
- `|` creates group-specific terms. `Intercept | factor` creates `1|factor`; `Term | factor` creates both an implicit random intercept and the random slope (`(1|factor) + (term|factor)`). `Model | factor_or_model` distributes expression-side common terms over right-side common terms. When the expression-side model has no explicit intercept or negated intercept, an intercept is inserted; when it contains `NegatedIntercept`, that object suppresses the implicit intercept.
- `~` is represented as `Response(lhs) + rhs`, producing a `Model` with `response` set and predictor terms on the right.

These contracts determine model-description equality for resolved formulas such as `x*y*z`, `x:(z + y)`, `x / (z + y)`, `(1|g)`, and `0 + (0 + a*b | h + g)`.

### Component: Evaluation lifecycle handoff

`Model.eval(data, env)` owns the transition from algebraic model description to evaluated terms: it sets term types, plans categorical encodings for common terms, evaluates common terms, then evaluates group-specific terms. For group-specific slopes, if a matching random intercept for the same factor is present, the slope expression is encoded as not spanning the intercept. Detailed contrast planning and matrix assembly are handled by adjacent components, but the stable handoff here is that term `.name`, `.labels`, `.levels`, `.spans_intercept`, `Model.common_terms`, `Model.group_terms`, and `Model.terms` remain the identifiers used downstream.

### Component: Utility used by term resolution

#### Function: `formulae.utils.flatten_list`

**Import Path**: `from formulae.utils import flatten_list`

```python
def flatten_list(nested_list): ...
```

`formulae.utils.flatten_list(nested_list)` is a generator that recursively flattens nested Python `list` objects in left-to-right order while leaving non-list values atomic. It does not mutate the caller’s nested list while yielding flattened values. Examples of the required behavior are:

- `list(flatten_list([[1, 2, 3], [1, 2, 3]])) == [1, 2, 3, 1, 2, 3]`
- `list(flatten_list([["a", "b", ["c", ["d"]]]])) == ["a", "b", "c", "d"]`
- `list(flatten_list([[], []])) == []`

This helper supports variable-name collection from nested call expressions and other term/matrix utilities that consume nested list structures.

## Design matrix construction

This ability evaluates a resolved Wilkinson-style formula against a `pandas.DataFrame` and produces response, common-effects, and group-specific matrix objects with stable term ordering, term-level slicing, dataframe/array views, and prediction-time re-evaluation hooks.

### Component: Public entry point and matrix container

#### Function: `formulae.matrices.design_matrices`

**Import Path**: primary public form `from formulae import design_matrices`; also supported as `from formulae.matrices import design_matrices`.

**Signature:**
```python
def design_matrices(formula: str, data: pandas.DataFrame, na_action="drop", env=0, extra_namespace=None) -> formulae.matrices.DesignMatrices: ...
```

**Parameters and behavior:**
- `formula` must be a non-empty `str`.
- `data` must be a `pandas.DataFrame` with at least one row.
- `na_action` is exactly one of `"drop"`, `"error"`, or `"pass"`; default is `"drop"`.
- `env` is captured with caller-relative stack semantics equivalent to `Environment.capture(env, reference=1)`.
- `extra_namespace` defaults to `{}` and is appended as an outer namespace after environment capture, so formula calls may resolve user-supplied functions in addition to captured caller names.
- Before missing-value handling and object construction, the dataframe stored on returned matrix objects is reduced to columns referenced by the model description that are present in `data`.
- Missingness is computed on that reduced dataframe. `"drop"` removes incomplete rows; `"pass"` keeps them; `"error"` raises if any incomplete rows are present.

**Raises:**
- `ValueError("'formula' must be a string.")`
- `ValueError("'formula' cannot be an empty string.")`
- `ValueError("'data' must be a pandas.DataFrame.")`
- `ValueError("'data' does not contain any observation.")`
- `ValueError("'na_action' must be either 'drop', 'error' or 'pass'")`
- `ValueError("'data' contains N incomplete rows.")` for `na_action="error"`, with `N` replaced by the count.

#### Class: `formulae.matrices.DesignMatrices`

**Import Path**: `from formulae.matrices import DesignMatrices`

**Signature:**
```python
class DesignMatrices:
    def __init__(self, model, data: pandas.DataFrame, env): ...
    def __getitem__(self, index: int): ...
```

`formulae.matrices.DesignMatrices` stores `.data`, `.env`, `.model`, `.response`, `.common`, and `.group`. The three matrix members are initialized to `None` and replaced only when the model contains that component. Construction evaluates the model on the provided data/environment before wrapping evaluated model parts. `__getitem__` indexes the fixed tuple `(self.response, self.common, self.group)`, so unpacking always yields three positions, possibly including `None`.

`__str__` and `__repr__` are identical. They begin with:
```text
DesignMatrices

                  (rows, cols)
```
Then they include only present members, using labels `Response: `, `Common: `, and `Group-specific: ` aligned to width 30, followed by a blank line and exactly:
```text
Use .response, .common, or .group to access the different members.
```
For example, a response, two-column common matrix, and eight-column group matrix formats as:
```text
DesignMatrices

                  (rows, cols)
Response:                (20,)
Common:                (20, 2)
Group-specific:        (20, 8)

Use .response, .common, or .group to access the different members.
```

### Component: Response matrix

#### Class: `formulae.matrices.ResponseMatrix`

**Import Path**: `from formulae.matrices import ResponseMatrix`

**Signature:**
```python
class ResponseMatrix:
    def __init__(self, term): ...
    def as_dataframe(self) -> pandas.DataFrame: ...
    def evaluate_new_data(self, data: pandas.DataFrame): ...
    def __array__(self): ...
```

`formulae.matrices.ResponseMatrix` wraps the model response. After evaluation it exposes `.term`, `.name`, `.data`, `.design_matrix`, `.env`, `.kind`, and `.levels`. `formulae.matrices.ResponseMatrix.as_dataframe` returns a `DataFrame` over `.design_matrix` with columns from the response term labels. `formulae.matrices.ResponseMatrix.__array__` returns the underlying `.design_matrix` object directly. Numeric and subset/binary-style responses may be 1-D; categorical and proportion responses may be 2-D. For a categorical response with no selected level, `.levels` is the response level list; for a selected level it is `None`.

`formulae.matrices.ResponseMatrix.evaluate_new_data(data)` is supported only when `.kind == "proportion"`; it returns the underlying proportion response term’s new-data result. Otherwise it raises `ValueError("Can't evaluate response term with kind different to 'proportion'")`.

`__str__` and `__repr__` are identical and have this structure:
```text
ResponseMatrix
  name: <name>
  kind: <kind>
  shape: <design_matrix.shape>
  levels: <levels>        # included only when levels is not None

To access the actual design matrix do 'np.array(this_obj)'
```
The `levels:` line is omitted when `.levels is None`.

### Component: Common-effects matrix

#### Class: `formulae.matrices.CommonEffectsMatrix`

**Import Path**: `from formulae.matrices import CommonEffectsMatrix`

**Signature:**
```python
class CommonEffectsMatrix:
    def __init__(self, terms): ...
    def __getitem__(self, term: str): ...
    def __array__(self): ...
    def as_dataframe(self) -> pandas.DataFrame: ...
    def evaluate_new_data(self, data: pandas.DataFrame) -> "CommonEffectsMatrix": ...
```

`formulae.matrices.CommonEffectsMatrix` represents fixed/common effects. Its constructor receives model terms in model order and stores `.terms` as an insertion-ordered dict keyed by `term.name`; `.data` and `.env` start as `None`, `.design_matrix` starts as `None`, `.evaluated` starts as `False`, and `.slices` starts as `{}`. After evaluation, `.design_matrix` is the left-to-right column stack of each term’s data, and `.slices[term.name]` is the corresponding column slice. This term order controls the dict order, column order, dataframe column order, and slice order.

`formulae.matrices.CommonEffectsMatrix.__getitem__(term)` returns `self.design_matrix[:, self.slices[term]]`. Unknown term names raise `ValueError(f"'{term}' is not a valid term name")`. `formulae.matrices.CommonEffectsMatrix.__array__` returns `.design_matrix` directly. `formulae.matrices.CommonEffectsMatrix.as_dataframe` returns a `DataFrame` with columns equal to the flattened labels of all terms in order.

`formulae.matrices.CommonEffectsMatrix.evaluate_new_data(data)` requires `.evaluated == True`, otherwise it raises `ValueError("Can't evaluate new data on unevaluated matrix.")`. It returns a new `CommonEffectsMatrix` over the same stored terms, with `.data` replaced by the new dataframe, `.env` preserved, `.design_matrix` built from each term’s new-data evaluation in the original term order, `.slices` preserved from the original matrix, and `.evaluated = True`.

`__str__` and `__repr__` are identical. They begin with `CommonEffectsMatrix with shape <shape>`, then list `Terms:` in term order. Each term block is headed by the term name and includes `kind: <term.kind>`, an optional `levels: <term.levels>` line when levels are not `None`, and either `column: i` or `columns: start:stop`. The final line is exactly `To access the actual design matrix do 'np.array(this_obj)'`. A representative format is:
```text
CommonEffectsMatrix with shape (20, 3)
Terms:
  Intercept
    kind: intercept
    column: 0
  x1
    kind: numeric
    column: 1
  f
    kind: categoric
    levels: ['B']
    column: 2

To access the actual design matrix do 'np.array(this_obj)'
```

### Component: Group-specific effects matrix

#### Class: `formulae.matrices.GroupEffectsMatrix`

**Import Path**: `from formulae.matrices import GroupEffectsMatrix`

**Signature:**
```python
class GroupEffectsMatrix:
    def __init__(self, terms): ...
    def __getitem__(self, term: str): ...
    def __array__(self): ...
    def evaluate_new_data(self, data: pandas.DataFrame) -> "GroupEffectsMatrix": ...
```

`formulae.matrices.GroupEffectsMatrix` represents group-specific/random effects. Its constructor receives group-specific terms in model order and stores `.terms` as an insertion-ordered dict keyed by term name. It initializes `.data = None`, `.env = None`, `.design_matrix` as an empty `(0, 0)` NumPy array, `.slices = {}`, `.evaluated = False`, and `.factors_with_new_levels = tuple()`. After evaluation, `.design_matrix` is the left-to-right stack of term matrices and `.slices` maps each term name to its column span.

`__getitem__(term)` returns `self.design_matrix[:, self.slices[term]]`; invalid names raise `ValueError(f"'{term}' is not a valid term name")`. `__array__` returns the underlying `.design_matrix` directly.

`formulae.matrices.GroupEffectsMatrix.evaluate_new_data(data)` requires `.evaluated == True`, otherwise it raises `ValueError("Can't evaluate new data on unevaluated matrix.")`. It returns a new `GroupEffectsMatrix` with `.data` replaced, `.env` preserved, term matrices evaluated in original order, and slices recomputed for the new column widths. If a term’s new slice width differs from its original slice width, that term’s grouping factor name is appended to `.factors_with_new_levels` once, in first-seen term order; the final value is a tuple such as `("g1",)` or `("g1", "g2")`. New grouping levels may widen the returned matrix; all returned slices reflect the widened layout.

`__str__` and `__repr__` are identical. They begin with `GroupEffectsMatrix with shape <shape>`, then list `Terms:` in term order. Each term block includes `kind: <term.kind>`, `groups: <groups>`, optional `levels: <expr.levels>` when expression levels are present, and either `column: i` or `columns: start:stop`. If a new-data matrix has an extra grouping column, the display groups include `"__NEW_FACTOR_GROUP__"`. The final line is exactly `To access the actual design matrix do 'np.array(this_obj)'`. A representative format is:
```text
GroupEffectsMatrix with shape (20, 6)
Terms:
  1|g
    kind: intercept
    groups: ['A', 'B']
    columns: 0:2
  x1|g
    kind: numeric
    groups: ['A', 'B']
    columns: 2:4
  h|g
    kind: categoric
    groups: ['A', 'B']
    levels: ['B']
    columns: 4:6

To access the actual design matrix do 'np.array(this_obj)'
```

New-data category handling for common and group matrices is delegated to term evaluation and the package configuration. In particular, zero-filled rows for unseen grouping levels are what allow group-specific new-data evaluation to add the extra group columns described above.

## Common and random effects encoding

This ability turns evaluated term values into numeric fixed-effect and group-specific design columns. It defines the reusable interaction helper used for common effects, plus the observable naming, ordering, and new-level behavior of random-effect blocks created from `|` terms.

### Component: Common-effect interaction expansion

#### Function: `formulae.utils.get_interaction_matrix`

**Import Path**: `from formulae.utils import get_interaction_matrix`

**Signature:**
```python
def get_interaction_matrix(x: np.ndarray, y: np.ndarray) -> np.ndarray: ...
```

**Parameters:**
- `x`: NumPy-style array with `.ndim`, `.shape`, and column slicing support. A 1-D input is treated as one column.
- `y`: NumPy-style array with `.ndim`, `.shape`, and column slicing support. A 1-D input is treated as one column.

**Returns:**
- A 2-D `numpy.ndarray` with shape `(n_rows, x_cols * y_cols)` containing all pairwise elementwise column products.

**Notes (Logic & Behavior):**
- If either input is 1-D, it is promoted to a single-column matrix before products are formed.
- Output column order is part of the contract: columns of `x` vary outermost and columns of `y` vary innermost. Equivalently, the first `y_cols` output columns are `x[:, 0]` multiplied by each column of `y`, the next `y_cols` columns are `x[:, 1]` multiplied by each column of `y`, and so on.
- The function does not add its own row-count validation; incompatible inputs fail through the underlying NumPy indexing/multiplication/stacking operations.
- Common-effect interactions with more than two components are built by repeated left-to-right pairwise expansion, so their column ordering follows this same helper recursively.

### Component: Common-effect encoding contract

Common terms encode each component first, then interaction terms combine component matrices by columnwise products. For non-interaction terms, the encoded term data is just the encoded value of the single component. The `spans_intercept` encoding flag accepted by term encoding is either a single `bool` applied to all components or a `dict` keyed by component name; any other type raises `ValueError` with a message beginning `Encoding is of unexpected type`.

### Component: Group-specific/random-effect encoding contract

Group-specific terms represent formulas of the form `(expr | factor)`. The `factor` side is always encoded as categorical and always spans the intercept, even if the source column is numeric; this is what turns grouping values into indicator columns. The `expr` side is encoded like an ordinary common-effect expression. If either side is one-dimensional, it is treated as one column before crossing the two sides.

The group-specific design block is the crossed product of grouping-factor indicator columns and expression columns. Observable column order matches the labels: grouping-factor columns vary outermost and expression columns vary innermost. For example, expression levels `a, b` crossed with grouping labels `G1, G2` are ordered as `a|G1`, `b|G1`, `a|G2`, `b|G2`.

Random-effect term names and labels use exact string formatting:
- `name` is `1|g` for a random intercept, `x|g` for a single random slope, and joins interaction sides with `:`, e.g. `x:y|g:h`.
- `labels` are formatted as `"{level}|{group}"`.
- Intercept expressions use the expression level string `"1"`.
- Non-intercept expression levels come from the expression-side labels.
- Group labels come from the grouping factor’s labels; for interaction groupers they are Cartesian products joined with `:`, such as `Side[L]:Dog[1]`.

The `|` term algebra adds random intercepts as part of `|` expansion: `x|g` represents both `1|g` and `x|g` unless the expression side explicitly removes the intercept, as in `0 + x | g`. This is separate from the formula scanner’s ordinary common-effect intercept handling.

Invalid group-specific structures fail during typing: if any grouping-factor component is neither a variable-like component nor a call-like component, encoding raises `ValueError` with a message beginning `Can't set type on GroupSpecificTerm because at least one of the components is of the unexpected type`. Accessing a malformed group-specific term name also raises `ValueError` for invalid left- or right-hand side expressions.

### Component: New-data behavior for group-specific encodings

When group-specific terms are evaluated on new data, expression and factor components reuse the encodings learned from the original data. Under the default unseen-category policy, an unseen grouping level may fail earlier during categorical evaluation. Under policies that zero-fill unseen categories (`warning` or `silent`), an unseen grouping level appears as an all-zero row in the grouping-factor matrix; group-specific new-data evaluation converts those rows into one additional grouping indicator column before rebuilding the crossed design block.

Training-time grouping metadata is not extended in place for those new levels. Instead, the matrix layer surfaces the change through the new `GroupEffectsMatrix` returned by `evaluate_new_data(...)`: if a group-specific term becomes wider, the exact grouping factor term name is recorded once in `factors_with_new_levels`, for example `("g1",)`, `("g1", "g2")`, or `("g1:g2",)`. New slices are computed for the widened matrix so term lookup remains aligned with the returned design matrix.

## Categorical variable coding

Categorical coding converts string, pandas-categorical, and explicitly wrapped variables into numeric contrast matrices while preserving level order, column labels, and prediction-time handling of unseen levels. Ordinary data columns are handled by `formulae.terms.variable.Variable`; explicit formula wrappers carry categorical data, optional level order, and optional encoding objects such as treatment or sum coding.

### Component: Variable-backed categorical encoding

**Import Path**: `from formulae.terms import Variable` (canonical tested re-export). The same class is `formulae.terms.variable.Variable` internally.

#### Class: `formulae.terms.variable.Variable`

```python
class Variable:
    def __init__(self, name, level=None, is_response=False): ...
    def set_type(self, data_mask): ...
    def set_data(self, spans_intercept=None): ...
    def eval_numeric(self, x): ...
    def eval_new_data(self, data_mask): ...
    @property
    def labels(self): ...
    @property
    def var_names(self): ...
```

- Constructor state: `is_response`, `name`, `reference` (from `level`), `contrast_matrix=None`, `kind=None`, `levels=None`, `spans_intercept=None`, `value=None`.
- `str(Variable("a"))` and `repr(Variable("a"))` are exactly `"Variable(a)"`; with a reference, `str(Variable("a", "hi"))` is exactly `"Variable(a, reference='hi')"`.
- `var_names` returns `{self.name}`.

`formulae.terms.variable.Variable.set_type(data_mask)` looks up `data_mask[self.name]`. Pandas numeric columns set `kind == "numeric"`; string or categorical columns set `kind == "categoric"`; unsupported looked-up values such as scalars, lists, or dicts raise `ValueError(f"Variable is of an unrecognized type ({type(x)}).")`. The looked-up value is retained for `set_data`.

`formulae.terms.variable.Variable.set_data(spans_intercept=None)` must follow `set_type`. If `kind` is still `None`, it raises `ValueError("Variable type is not set.")`; if `kind` is neither `"numeric"` nor `"categoric"`, it raises `ValueError(f"Variable is of an unrecognized type ({self.kind}).")`. Numeric variables ignore `spans_intercept` and call `formulae.terms.variable.Variable.eval_numeric`. Categorical variables use treatment coding by default: truthy `spans_intercept` selects full-rank coding, while omitted/falsey values select reduced-rank coding. During categorical encoding, unordered inputs are sorted by unique value; ordered pandas categoricals preserve their declared category order. The method sets `levels`, `contrast_matrix` when a contrast is built, `value`, and `spans_intercept`.

`formulae.terms.variable.Variable.eval_numeric(x)` accepts `np.ndarray` and `pd.Series`, storing the array itself or `Series.values` in `value`; any other input raises `ValueError(f"Variable is of an unrecognized type ({type(x)}).")`.

Response subset syntax is special: when a categorical `Variable` has `is_response=True` and `reference is not None`, categorical evaluation produces a binary `np.where(x == reference, 1, 0)` response and does not build a contrast matrix.

`formulae.terms.variable.Variable.eval_new_data(data_mask)` returns `np.asarray(data_mask[self.name])` for numeric variables. For categorical variables, it reuses the original `levels` and `contrast_matrix`; known levels map to the same columns learned during the original evaluation. If new levels are present, `config["EVAL_UNSEEN_CATEGORIES"]` controls behavior:
- `"error"`: raise `ValueError("The levels (...) in 'name' are not present in the original data set.")`, with the comma-separated unseen levels substituted for `...` and `name` equal to the variable name.
- `"warning"`: emit a warning whose text includes `"It's impossible to select appropriate contrasts"`, and encode rows with unseen levels as all zeros.
- `"silent"`: encode rows with unseen levels as all zeros without warning.

`formulae.terms.variable.Variable.labels` returns `[name]` for scalar/1D numeric values, `[f"{name}[{i}]", ...]` for multi-column numeric values, and `[f"{name}[{label}]" for label in contrast_matrix.labels]` for contrast-coded categorical values. Thus categorical labels depend on `formulae.categorical.ContrastMatrix.labels`.

### Component: Categorical wrapper and encoding protocol

`formulae.categorical.CategoricalBox` is the container produced by categorical formula transforms such as `C(...)`, `S(...)`, and `T(...)`. It stores `data`, `contrast`, and `levels`; term evaluation must honor these values instead of always using default treatment coding.

- `formulae.categorical.CategoricalBox.data` stores the underlying one-dimensional categorical data. A `pd.Series` is converted with `np.asarray`; after conversion the value must be a 1D `np.ndarray`, otherwise `ValueError("The data argument must be one dimensional array-like")` is raised.
- `contrast` may be `None` or an `Encoding` instance. Callable encoding classes are instantiated so class and instance forms behave the same. Invalid values raise `ValueError("The contrast argument in must be an instance of Encoding")`.
- `formulae.categorical.CategoricalBox.levels` stores an optional explicit ordering. If the incoming data is an ordered pandas categorical and explicit `levels` is `None`, the declared category order is used. If `levels` is provided, validation uses set equality against the observed data values, so it may reorder the same levels; mismatches raise `ValueError("The levels beign assigned and the levels in the data differ")`.

Encoding objects follow a two-method protocol: `code_with_intercept(levels)` and `code_without_intercept(levels)`, both returning a contrast-matrix object. The built-in `Sum` encoding follows this same protocol and is available to formula evaluation alongside treatment coding.

### Component: Contrast matrices

`formulae.categorical.ContrastMatrix` represents the numeric columns for one categorical factor and exposes `.matrix` plus `formulae.categorical.ContrastMatrix.labels`.

```python
class ContrastMatrix:
    def __init__(self, matrix, labels): ...
```

Constructor and property validation:
- `matrix` must be a 2D numeric `np.ndarray` with dtype kind integer or float; otherwise raise `ValueError("The matrix argument must be a 2d numerical numpy array")`.
- `labels` must be a `list` or `tuple`; otherwise raise `ValueError("The labels argument must be a list or a tuple")`.
- Every label item must be `str`; otherwise raise `ValueError("The items in the labels argument must be of type 'str'")`.
- `matrix.shape[1]` must equal `len(labels)`; otherwise raise `ValueError("The number of columns in the contrast matrix is not equal to the number of labels")`.

### Component: Built-in treatment coding

`formulae.categorical.Treatment` is the default encoding for ordinary categorical `Variable` objects and for categorical wrappers with no explicit contrast.

```python
class Treatment:
    def __init__(self, reference=None): ...
    def code_with_intercept(self, levels): ...
    def code_without_intercept(self, levels): ...
```

- `reference` may be any level value, including strings or numbers. If omitted, reduced-rank coding uses the first level as the reference.
- `code_with_intercept(levels)` returns a full-rank `ContrastMatrix` with `np.eye(len(levels), dtype=int)` and labels `[str(level) for level in levels]`.
- `code_without_intercept(levels)` returns an integer matrix with shape `(len(levels), len(levels) - 1)`. The reference row is all zeros; non-reference levels keep their original relative order around the omitted reference. Labels are the stringified non-reference levels in that order.
- If an explicit reference is not present in `levels`, reduced-rank coding raises `ValueError("reference not in levels")`.

These contracts are shared by direct variable coding and by explicit categorical wrappers: learned level order determines the row-to-contrast mapping, `ContrastMatrix.labels` determine downstream term labels, and new-data evaluation reuses the original contrast rather than recalculating it.

## Contrast selection for interactions

This ability selects full-rank versus reduced-rank categorical coding after formulas have been resolved into terms, so additive effects and interactions avoid duplicate design-matrix columns while preserving the user-visible term structure exposed by `design_matrices(...)`.

### Component: Public observable surface

The contrast-selection behavior is observed through the existing matrix-construction API, especially `DesignMatrices.common.terms`, each term’s `.labels`, `.levels`, `.spans_intercept`, and categorical component `.spans_intercept` flags. The public entry point remains `from formulae.matrices import design_matrices`; this section only describes the additional interaction-specific contracts layered onto that workflow.

For categorical coding booleans, use this meaning consistently:
- `True`: the categorical component spans the intercept and is encoded full-rank.
- `False`: the categorical component does not span the intercept and is encoded reduced-rank.

For interaction terms, component-level booleans may differ within the same term. The interaction term’s own `Term.spans_intercept` is `True` only when every component spans the intercept; otherwise it is `False`.

### Component: Model-evaluation contract for categorical interactions

During model evaluation, term types must be known before contrast choices are made. The model then plans categorical encodings, inserts any required lower-order common terms, recomputes the encoding plan with those inserted terms present, and finally evaluates each common term with a single per-component encoding dictionary or boolean.

The internal encoding plan for a term with categorical content can contain one or more sub-encodings, conceptually `list[dict[str, bool]]`. Each dict maps component names to the booleans above. When a term receives multiple sub-encodings, all but the final sub-encoding correspond to extra lower-order terms that must be inserted immediately before the original interaction term. After insertion and replanning, each actual common term is evaluated from a one-element list: its only dict is passed to `Term.set_data(...)` for component-level coding.

Extra term ordering is part of the observable contract. For example:
- `y ~ 1 + f:g` produces common terms `['Intercept', 'g', 'f:g']`; the inserted `g` appears immediately before `f:g`.
- `y ~ x1 + x2 + f:g + h:j:x2` produces `['Intercept', 'x1', 'x2', 'g', 'f:g', 'j:x2', 'h:j:x2']`; `g` is inserted before `f:g`, and `j:x2` is inserted before `h:j:x2`.

### Component: Common-effect contrast rules

Categorical main effects follow the intercept structure of the model:
- `y ~ 0 + f` gives common terms `['f']`; `f.spans_intercept is True`, and all levels are represented.
- `y ~ 1 + f` gives `['Intercept', 'f']`; `f.spans_intercept is False`, and treatment-style reduced-rank labels/levels omit the reference level.
- `y ~ 0 + f + g` gives `['f', 'g']`; `f` is full-rank (`True`) and `g` is reduced-rank (`False`).
- `y ~ 1 + f + g` gives `['Intercept', 'f', 'g']`; both `f` and `g` are reduced-rank.

Pure categorical interactions must avoid reusing lower-order categorical subspaces:
- `y ~ 0 + f:g` gives `['f:g']`; both components of `f:g` span the intercept, so labels cover all level pairs such as `f[A]:g[A]`, `f[A]:g[B]`, `f[B]:g[A]`, `f[B]:g[B]` for two-level factors.
- `y ~ 1 + f:g` gives `['Intercept', 'g', 'f:g']`; inserted `g` is reduced-rank, while in `f:g` the first component `f` is reduced-rank and the second component `g` is full-rank. With two-level `f`/`g`, interaction labels are `['f[B]:g[A]', 'f[B]:g[B]']`.
- `y ~ 1 + g + f:g` has the same common-term structure and component encodings as `y ~ 1 + f:g`.
- `y ~ 0 + f + g + f:g` keeps terms `['f', 'g', 'f:g']`; both components inside `f:g` are reduced-rank, even though `f` as a main effect is full-rank.

Formula `*` expansion must be contrast-equivalent to explicit additive-plus-interaction expansion: `y ~ f * g` behaves like `y ~ f + g + f:g`, and `y ~ 0 + f * g` behaves like `y ~ 0 + f + g + f:g`.

Mixed numeric/categorical interactions are grouped by the ordered colon-joined numeric part. A categorical component in such an interaction is full-rank only when that exact numeric part is not already present as its own common term:
- `y ~ x1 + g + x1:g` gives `['Intercept', 'x1', 'g', 'x1:g']`; `g` as a main effect is reduced-rank, and `g` inside `x1:g` is also reduced-rank.
- `y ~ g + x1:g` gives `['Intercept', 'g', 'x1:g']`; `g` as a main effect is reduced-rank, but `g` inside `x1:g` is full-rank because `x1` is absent as its own term.
- `y ~ x1 + g + x1:g + x1:x2:g` leaves `g` inside `x1:x2:g` full-rank when `x1:x2` is absent.
- `y ~ x1 + g + x1:x2 + x1:g + x1:x2:g` makes `g` inside `x1:x2:g` reduced-rank because the exact numeric term `x1:x2` is present.
- `y ~ 0 + g + x1:g + x1:x2:g` gives `['g', 'x1:g', 'x1:x2:g']`; all `g` encodings in these terms are full-rank.

### Component: Categorical coding endpoints and group-specific terms

Once booleans are selected, ordinary variable and categorical-call components use full-rank contrast coding when their boolean is `True` and reduced-rank coding when it is `False`; the selected value is stored on the component’s `.spans_intercept` and determines the labels propagated to the enclosing term.

For group-specific terms, the grouping factor side is always encoded as an intercept-spanning categorical factor. The expression side is usually evaluated with intercept-spanning encoding, except that when an intercept random effect and a non-intercept random effect share the same grouping factor, the non-intercept expression is evaluated reduced-rank relative to that random intercept. Thus `(x|g)` behaves as `(1|g) + (x|g)`, with the slope expression encoded reduced-rank when it is categorical; a categorical expression without a matching random intercept can remain full-rank according to its own expression-side encoding rule.

## Formula transforms and special terms

This ability covers the built-in names made available during formula-call evaluation: identity expressions, categorical coercion shorthands, binary recoding, proportion responses, and offsets. These built-ins are injected ahead of the captured user namespace, together with categorical encodings, so same-named objects in the caller’s environment do not override formulae’s built-in transform names. Stateful transforms such as `center`, `scale`/`standardize`, `bs`, and `poly` are part of the same registry but their state-reuse contracts are documented in the next ability.

### Component: Utility normalization

**Import Path**: `from formulae.utils import listify`

#### Function: `formulae.utils.listify`

```python
def listify(obj): ...
```

Normalizes a flexible argument into a list-like value.

**Parameters**
- `obj`: any Python object.

**Returns**
- `[]` when `obj is None`.
- `obj` unchanged when it is already a `list` or `tuple`.
- Otherwise, a new one-element `list` containing `obj`.

Tuples are preserved rather than converted: `listify(()) == ()` and `listify((1, 2, 3)) == (1, 2, 3)`. Non-list/non-tuple containers, including dictionaries and sets, are wrapped in a list.

### Component: Formula transform registry and identity expressions

The transform registry exposes formula-level names `I`, `C`, `S`, `T`, `binary`, `B`, `proportion`, `prop`, `p`, and `offset` for use inside formula strings. `I(x)` is the identity transform: it returns `x` unchanged and allows Python-like expressions to be treated as a single term. Brace syntax `{expr}` is equivalent to `I(expr)` and the resulting term name is formatted with `I(...)`, for example `{x1 + x2}` produces the term name `I(x1 + x2)`.

### Component: Categorical coercion transforms

**Import Path**: `from formulae.transforms import C`

#### Function: `formulae.transforms.C`

```python
def C(data, contrast=None, levels=None): ...
```

Returns a categorical wrapper object rather than a numeric matrix. The wrapper carries the original one-dimensional data, an optional contrast encoding, and an optional explicit level order; the actual numeric coding is finalized later by term evaluation using the categorical-coding machinery.

**Parameters**
- `data`: one-dimensional array-like data, a `pandas.Series`, or an existing categorical wrapper.
- `contrast`: optional encoding class or encoding instance. Callable encoding classes such as `Treatment` and `Sum` are accepted, as are instances such as `Treatment(5)` or `Sum('c')`.
- `levels`: optional sequence containing exactly the observed levels, in the desired order.

**Returns**
- A categorical wrapper with `.data`, `.contrast`, and `.levels` attributes.

**Raises**
- `ValueError("The data argument must be one dimensional array-like")` if wrapped data is not one-dimensional array-like after `pandas.Series` conversion.
- `ValueError("The contrast argument in must be an instance of Encoding")` if `contrast` is not `None`, an encoding instance, or a callable that returns one.
- `ValueError("The levels beign assigned and the levels in the data differ")` if `levels` is provided but its set differs from the observed data values.

**Behavior**
- If `data` is already a categorical wrapper, omitted `contrast` and `levels` are inherited from that wrapper before wrapping the underlying data again.
- With no explicit contrast, downstream evaluation uses treatment coding.
- Default category order for unordered data is sorted unique values; explicit `levels` controls this order. In reduced-rank treatment coding the first ordered level is the reference; with no intercept, treatment coding includes all levels.
- `S(data, omit=None, levels=None)` is a formula-level shorthand for sum coding (`C(data, Sum(omit), levels)`). Reduced-rank sum coding omits the last level by default; `omit` selects a different omitted level. Full-rank sum coding includes a `mean` column label.
- `T(data, ref=None, levels=None)` is a formula-level shorthand for treatment coding (`C(data, Treatment(ref), levels)`). Reduced-rank treatment coding drops the first level by default; `ref` selects a different reference level.

### Component: Binary recoding

**Import Path**: `from formulae.transforms import binary`

#### Function: `formulae.transforms.binary`

```python
def binary(x, success=None): ...
```

Recodes values into numeric 0/1 output. Because it returns ordinary numeric data, it can be used on either side of `~`; on the response side it is treated as a numeric response, not as a categorical response.

**Parameters**
- `x`: a value collection with `.unique()` and elementwise equality, typically a `pandas.Series` resolved from the formula data.
- `success`: optional success value. It may be a literal string/number or a name resolved from the evaluation environment.

**Returns**
- A one-dimensional NumPy array whose entries are `1` where `x == success` and `0` otherwise.

**Raises**
- `ValueError("No value in 'x' is equal to \"{success}\"")` when no observation equals the selected success value.

**Behavior**
- If `success is None`, the success value is the first element of `sorted(x.unique().tolist())`.
- `B(...)` is a formula-level alias of `binary(...)` and has the same behavior and term-shape consequences.

### Component: Proportion response transform

**Import Path**: `from formulae.transforms import proportion`

#### Function: `formulae.transforms.proportion`

```python
def proportion(successes, trials): ...
```

Builds a special helper representing binomial-style successes out of trials. It is valid only as the response term.

**Parameters**
- `successes`: must be a `pandas.Series` resolved from a variable name.
- `trials`: either a `pandas.Series` resolved from a variable name, or a Python `int` constant.

**Returns**
- A helper object with attributes `.successes`, `.trials`, and `.trials_type`, where `.trials_type` is exactly `"variable"` for a trials series or `"constant"` for an integer trials count. Its `.eval()` method returns a two-column NumPy array with successes in column 0 and trials in column 1.

**Raises**
- `ValueError("'successes' must be a variable name.")` if `successes` is not a `pandas.Series`.
- `ValueError("'trials' must be a variable name or an integer.")` if `trials` is neither a `pandas.Series` nor an `int`.
- `ValueError("'successes' must be a collection of integer numbers")` if successes contain non-integer values.
- `ValueError("'trials' must be a collection of integer numbers")` if trials contain non-integer values.
- `ValueError("'successes' cannot be greater than 'trials'")` if any successes count exceeds its trial count.
- `ValueError("'proportion()' can only be used as a response term.")` if used on the predictor side.

**Behavior**
- Formula-level aliases `prop(...)` and `p(...)` are identical to `proportion(...)`.
- A response built from this helper has kind `"proportion"` and a two-column design matrix.
- New-data response evaluation returns a one-dimensional array of trial counts: for variable trials it reads the original trials variable name from the new data, and for constant trials it repeats the original integer for the new row count.

### Component: Offset predictor transform

Formula-level `offset(x)` creates a special predictor-side offset term. It is not part of the required direct symbol bundle, but it is part of the public formula transform surface for this ability.

```python
offset(x)
```

**Parameters**
- `x`: a numeric `pandas.Series` produced by a variable or call expression, or an `int`/`float` constant.

**Returns / helper schema**
- An offset helper with `.kind` equal to `"variable"` for series-like offsets or `"constant"` for numeric constants, plus `.set_size(size)` and `.eval()` methods.
- Variable offsets evaluate to the underlying one-dimensional numeric values. Constant offsets evaluate to the constant repeated for the current number of rows and are represented as a column when assembled into a common-effects matrix.

**Raises**
- `ValueError("offset() can only be used with numeric variables.")` for non-numeric inputs such as string/categorical variables.
- `ValueError("'x' must be a variable name or a number.")` for unsupported numeric-like objects that are not a `pandas.Series`, `int`, or `float`.
- `ValueError("offset() cannot be used as a response term.")` if used on the left-hand side of `~`.

**Behavior**
- `offset(x)` creates a common-effect term of kind `"offset"` with label equal to the call text, e.g. `offset(x)`.
- Call expressions are allowed inside offsets; for example `offset(np.log(x))` evaluates the call and uses the resulting numeric values.
- During new-data evaluation, variable or call offsets are re-evaluated against the new data, while constant offsets repeat the original constant for the new number of rows.

Names required by this ability: `formulae.utils.listify`, `formulae.transforms.C`, `formulae.transforms.binary`, and `formulae.transforms.proportion`.

## Stateful transform evaluation

Stateful transform evaluation lets formula calls learn parameters from the original data and reuse those learned parameters when the same parsed formula call is evaluated again, including prediction/new-data workflows. The state is isolated per formula call site: two occurrences of the same transform name must not share one fitted object unless they are the same parsed call being re-evaluated.

### Component: Stateful transform registration

#### Function: `formulae.transforms.register_stateful_transform`

**Import Path**: `from formulae.transforms import register_stateful_transform`

**Signature:**
```python
def register_stateful_transform(cls: type) -> type: ...
```

**Behavior:** Decorator for class-based formula transforms. It validates the decorated object, marks the class as stateful, and registers the class object in the formula transform registry so normal formula evaluation can resolve calls such as `transform(x)`.

**Returns:** The same class object passed in.

**Raises:**
- `AssertionError("Can only decorate classes")` if `cls` is not a class.
- `AssertionError("The class must implement a __call__ method")` if the class has no `__call__` method.

**Registry contract:** The formula name is `cls.__transform_name__` when present, otherwise `cls.__name__`. Registration sets `cls.__stateful_transform__ = True` and stores the class, not a singleton instance. During formula evaluation, one instance is created lazily for each parsed call site on first evaluation and then reused for that same call site on later evaluations.

### Component: Built-in centering and scaling

#### Class: `formulae.transforms.Scale`

**Import Path**: `from formulae.transforms import Scale`

**Signature:**
```python
class Scale:
    __transform_name__ = "scale"
    def __init__(self) -> None: ...
    def __call__(self, x): ...
```

**Initial public state:** `params_set == False`, `mean is None`, and `std is None`.

**Behavior:** On first call, computes `mean = np.mean(x)` and `std = np.std(x)`, sets `params_set = True`, and returns `(x - mean) / std`. Later calls return `(x - mean) / std` using the stored values, without recomputing them from the new input. The transform returns the arithmetic result directly; matrix shaping is handled by term/matrix evaluation.

**Formula names:** `scale` is registered through `__transform_name__`, and `standardize` is an alias mapped to the same `Scale` class in the transform registry.

**Related built-in:** The built-in formula transform `center` is also stateful. It stores `mean = np.mean(x)` on first call, sets `params_set = True`, and returns `x - mean` on first and later calls. This behavior is used for terms such as `center(x)` and nested calls such as `I(center(x) ** 2)`.

### Component: Stateful B-spline bases

#### Class: `formulae.transforms.BSpline`

**Import Path**: `from formulae.transforms import BSpline`

**Signature:**
```python
class BSpline:
    __transform_name__ = "bs"
    def __init__(self) -> None: ...
    def __call__(
        self,
        x,
        df=None,
        knots=None,
        degree=3,
        intercept=False,
        lower_bound=None,
        upper_bound=None,
    ): ...
    def eval(self, x): ...
```

**Initial public/state attributes:** `params_set == False`; stored spline settings begin as unset. On first call, the object fixes the spline degree, intercept flag, and full knot vector, then sets `params_set = True`. Later calls evaluate new `x` values against the stored spline specification; later `df`, `knots`, `degree`, `intercept`, or bound arguments do not refit the basis.

**Parameters:**
- `x`: 1-D NumPy-like input with row count available as `x.shape[0]`.
- `df`: optional integer degrees of freedom; may be passed positionally, e.g. `bs(sequence, 3)`.
- `knots`: optional 1-D interior knot sequence.
- `degree`: integer polynomial degree, default `3`.
- `intercept`: include the intercept basis column when `True`; default `False`.
- `lower_bound`, `upper_bound`: exterior knot bounds; default to the minimum and maximum of the first `x`.

**Returns:** `__call__` and `eval(x)` return a 2-D `float` array with one row per observation. When `intercept=False`, the first basis column is omitted from the returned matrix. With `df=3`, default cubic degree, and `intercept=False`, the returned matrix has three columns and formula labels such as `bs(seq, 3)[0]`, `bs(seq, 3)[1]`, and `bs(seq, 3)[2]`.

**Validation and exact errors:**
- Non-integer `degree` raises `ValueError("'degree' must be an integer, not <type>")`, where `<type>` is the offending Python type.
- `degree < 0` raises `ValueError("'degree' must be greater than 0, not {degree}")`.
- Omitting both `df` and `knots` raises `ValueError("Must specify either 'df' or 'knots'")`.
- Invalid non-integer `df` raises `ValueError("'df' must be either None or integer")`.
- If `df` is too small, raise `ValueError("df={df} is too small for degree={degree} and intercept={intercept}; it must be >= {minimum}")`; for example, `df=2, degree=3, intercept=False` requires `>= 3`, and `df=2, degree=2, intercept=True` requires `>= 3`.
- If both `df` and `knots` are supplied and the knot count disagrees with the implied number of interior knots, raise `ValueError("df={df} with degree={degree} implies {n_inner_knots} knots; but {len_knots} were provided")`.
- Multi-dimensional `knots` raises `ValueError("'knots' must be 1 dimensional")`.
- `lower_bound > upper_bound` raises `ValueError("'lower_bound' > 'upper_bound' ({lower_bound} > {upper_bound})")`.
- Interior knots below the lower bound raise `ValueError("Some knot values {values} fall below lower bound {lower_bound}")`.
- Interior knots above the upper bound raise `ValueError("Some knot values {values} fall above upper bound {upper_bound}")`.

### Component: Stateful polynomial bases

#### Class: `formulae.transforms.Polynomial`

**Import Path**: `from formulae.transforms import Polynomial`

**Signature:**
```python
class Polynomial:
    __transform_name__ = "poly"
    def __init__(self) -> None: ...
    def __call__(self, x, degree=1, raw=False): ...
    def eval(self, x): ...
```

**Initial public state:** `params_set == False`, `degree == 1`, `raw == False`, `alpha == {}`, and `norms2 == {}`. `alpha` and `norms2` are public dictionaries keyed by integer polynomial order and store the learned coefficients/norms used by orthonormal polynomial evaluation.

**Behavior:** `poly(x, degree=1, raw=False)` returns a 2-D numeric matrix with `degree` columns. If `raw=True`, the result is exactly `np.column_stack([x**1, x**2, ..., x**degree])`. If `raw=False`, the result is the non-constant columns of an orthonormal polynomial basis compatible with R-style `poly` output; the constant column is not returned.

**State contract:** `__call__` records `degree` and `raw` whenever `params_set` is false, but it does not flip `params_set` to true by itself. Reuse for orthonormal mode comes from the `alpha` and `norms2` caches: once a coefficient for an integer order has been learned, later evaluations of the same `Polynomial` instance reuse that cached value. For a first fit with degree 1 on evenly spaced values from 0 to 1, the learned state includes `alpha[0]` approximately `0.5` and norm entries for the constant and first polynomial orders; for degree 3, `alpha` contains integer keys `0`, `1`, and `2` with values approximately `0.5`.

### Component: Formula-evaluation lifecycle

Registered stateful classes are available by formula name through the transform registry used during call evaluation. Each parsed stateful call keeps its own transform instance, so `center(x)` and `scale(x)` in the same model learn independent state, and repeated new-data evaluation reuses the parameters learned from the original data. This lifecycle is consumed by common-effect and group-effect matrix re-evaluation: transformed new data must be computed with the original call-site state rather than refitting the transform on the new dataframe.

## Lazy call resolution and evaluation environments

This ability evaluates formula calls without using Python `eval()`: parsed call expressions become lazy objects, names are resolved against data columns plus captured namespaces, and evaluated `formulae.terms.call.Call` terms preserve the same environment and stateful-transform objects for new-data evaluation.

### Component: Captured evaluation namespaces

#### Class: `formulae.environment.VarLookupDict`

**Import Path**: `from formulae.environment import VarLookupDict`

**Signature:**
```python
class VarLookupDict:
    def __init__(self, dicts): ...
    def __getitem__(self, key): ...
    def __setitem__(self, key, value): ...
    def __contains__(self, key): ...
    def get(self, key, default=None): ...
```

A chained mapping used by `formulae.environment.Environment.namespace`. Construction stores a private lookup chain with an empty writable dictionary before `list(dicts)`.

- Lookup is left-to-right. `lookup[key]` returns the first matching value and raises `KeyError(key)` if no mapping contains `key`.
- Assignment writes only to the front writable dictionary, so new assignments and overrides shadow outer namespaces without mutating them.
- `key in lookup` is true exactly when `lookup[key]` would succeed.
- `formulae.environment.VarLookupDict.get(key, default=None)` returns the resolved value or `default` when the key is absent.

#### Class: `formulae.environment.Environment`

**Import Path**: `from formulae.environment import Environment`

**Signature:**
```python
class Environment:
    def __init__(self, namespaces): ...
    @property
    def namespace(self): ...
    @classmethod
    def capture(cls, env=0, reference=0): ...
    def with_outer_namespace(self, outer_namespace): ...
```

`Environment` stores `list(namespaces)` and exposes them as a chained lookup environment.

- `formulae.environment.Environment.namespace` returns a **new** `formulae.environment.VarLookupDict` each time, over the stored namespaces.
- `formulae.environment.Environment.with_outer_namespace(outer_namespace)` returns a new `Environment` whose lookup chain appends `outer_namespace`; because lookup is left-to-right, the appended namespace has lower precedence than existing namespaces.
- `formulae.environment.Environment.capture(env=0, reference=0)` accepts either an existing `Environment`, which is returned unchanged, or an integer stack depth. For integer input it captures the selected frame’s locals and globals.
  - Raises `TypeError("'env' must be either an integer or an instance of Environment.")` for other inputs.
  - Raises `ValueError("call-stack is not that deep!")` when the requested frame cannot be reached.
- Equality compares the identities of the stored namespace objects. Two captures of the same frame compare equal; captures of different frames or different namespace chains compare unequal.

### Component: Lazy expression objects and resolver

#### Class: `formulae.terms.call_resolver.LazyVariable`

**Import Path**: `from formulae.terms.call_resolver import LazyVariable`

**Signature:**
```python
class LazyVariable:
    def __init__(self, name): ...
    def eval(self, data_mask, env): ...
```

`LazyVariable(name)` represents a name to be resolved later. `str(lazy_variable)` is exactly `name`; equality and hashing are structural by name. `eval(data_mask, env)` first attempts `data_mask[name]`, then `env.namespace[name]`; missing names propagate as `KeyError`. This data-first rule lets dataframe columns shadow same-named Python objects.

#### Class: `formulae.terms.call_resolver.LazyCall`

**Import Path**: `from formulae.terms.call_resolver import LazyCall`

**Signature:**
```python
class LazyCall:
    def __init__(self, callee, args, kwargs): ...
    def eval(self, data_mask, env): ...
```

`LazyCall(callee, args, kwargs)` stores the callable name, lazy positional arguments, lazy keyword arguments, and `stateful_transform = None`.

- `str(lazy_call)` formats as `callee(arg1, arg2, key=value)`, rendering keyword arguments after positional arguments in mapping iteration order. This string becomes the corresponding `Call.name`.
- Equality compares `callee`, `args`, and `kwargs`; instances are hashable for use in term/model equality paths.
- `eval(data_mask, env)` resolves `callee` with `formulae.terms.call_resolver.get_function_from_module`, recursively evaluates all lazy arguments, and calls the resulting callable.
- If the resolved callable has `__stateful_transform__ == True`, the first evaluation creates and stores one callable instance on `stateful_transform`; later evaluations reuse that same instance. Nested stateful calls work because arguments are lazy objects evaluated recursively.

#### Class: `formulae.terms.call_resolver.CallResolver`

**Import Path**: `from formulae.terms.call_resolver import CallResolver`

**Signature:**
```python
class CallResolver:
    def __init__(self, expr): ...
    def resolve(self): ...
```

Visitor that converts parsed expression nodes into lazy objects consumed by `formulae.terms.call.Call`. `resolve()` can return `LazyCall`, `LazyVariable`, or lazy value/operator objects used internally for literals and Python-like expressions.

- Grouping expressions are unwrapped.
- Literal expressions remain lazy values and preserve their display lexeme when present.
- Quoted names become `LazyVariable` with surrounding backticks stripped.
- Function call arguments are split into positional arguments and keyword arguments; keyword arguments come from `Assign` nodes and use the exact assigned name.
- Supported binary operators are `+`, `-`, `**`, `*`, `/`, `==`, `!=`, `<=`, `<`, `>=`, and `>`.
- Supported unary operators are unary `+` and unary `-`.
- Unsupported operator token kinds raise `CallResolverError` with messages `Can't resolve call with binary expression of type 'KIND'` or `Can't resolve call with unary expression of type 'KIND'`.

#### Function: `formulae.terms.call_resolver.get_function_from_module`

**Import Path**: `from formulae.terms.call_resolver import get_function_from_module`

**Signature:**
```python
def get_function_from_module(name, env): ...
```

Resolves callable names from an `Environment`.

- Bare names use `env.namespace[name]` directly.
- Dotted names split on `.`, look up the first segment in `env.namespace`, then traverse each remaining segment with `getattr`, supporting arbitrarily deep chains such as `np.random.normal`.
- Missing names and missing attributes are not wrapped; `KeyError` or `AttributeError` propagate.

### Component: Evaluated call terms

#### Class: `formulae.terms.call.Call`

**Import Path**: `from formulae.terms import Call` (public re-export). The implementation class is `formulae.terms.call.Call`.

**Signature:**
```python
class Call:
    def __init__(self, call, is_response=False): ...
    def set_type(self, data_mask, env): ...
    def set_data(self, spans_intercept=False): ...
    def eval_numeric(self, x): ...
    def eval_new_data(self, data_mask): ...
    @property
    def labels(self): ...
```

`Call` wraps a lazy expression so it can be a term component. Construction sets these public state fields: `call`, `is_response`, `name = str(call)`, `contrast_matrix = None`, `env = None`, `kind = None`, `levels = None`, `spans_intercept = None`, `value = None`, and `_intermediate_data = None`. Equality and hashing are based on `call`. `str(obj)` and `repr(obj)` both return `"Call(<name>)"`, e.g. `"Call(f(x))"` or `"Call(module.function(x, y))"`.

`formulae.terms.call.Call.set_type(data_mask, env)` evaluates the lazy call once to classify its result. It builds an evaluation environment from `Environment([{**TRANSFORMS, **ENCODINGS}])` and then appends `env.namespace` as an outer namespace, so formula built-ins and encodings take precedence over user namespaces. The result is stored in `_intermediate_data`, and `self.env` is stored for later reuse.

Classification rules:
- numeric pandas/numpy-compatible dtype -> `kind = "numeric"`;
- string dtype, categorical dtype, or `CategoricalBox` -> `kind = "categoric"`;
- `Offset` -> `kind = "offset"` and its size is set to `len(data_mask.index)`;
- `Proportion` -> `kind = "proportion"`;
- anything else raises `ValueError(f"Call result is of an unrecognized type ({type(x)}).")`.

`formulae.terms.call.Call.set_data(spans_intercept=False)` completes evaluation according to `kind`:
- before `set_type`, raises `ValueError("Call result type is not set.")`;
- `"numeric"` calls `formulae.terms.call.Call.eval_numeric`;
- `"categoric"` encodes either a `CategoricalBox` using its contrast/levels or ordinary categorical data using treatment coding, and stores `levels`, `contrast_matrix`, `value`, and `spans_intercept`;
- `"offset"` is valid only outside the response; response-side offsets raise `ValueError("offset() cannot be used as a response term.")`;
- `"proportion"` is valid only as a response; predictor-side proportions raise `ValueError("'proportion()' can only be used as a response term.")`;
- any other manually assigned kind raises `ValueError(f"Call result is of an unrecognized type ({self.kind}).")`.

`formulae.terms.call.Call.eval_numeric(x)` accepts only `numpy.ndarray` and `pandas.Series`; arrays are stored unchanged in `value`, and series are stored as `.values`. Other inputs raise `ValueError(f"Call result is of an unrecognized type ({type(x)}).")`.

`formulae.terms.call.Call.eval_new_data(data_mask)` reuses the stored `self.call` and `self.env`, which also preserves any `LazyCall.stateful_transform` instance learned during the original evaluation.
- For `kind == "numeric"`, it re-evaluates the call and returns `np.asarray(result)`.
- For `kind == "categoric"`, it re-evaluates the call and encodes with the original `levels` and `contrast_matrix`; unseen-level error/warning/silent behavior follows the shared `config["EVAL_UNSEEN_CATEGORIES"]` policy.
- For `kind == "offset"`, constant offsets return the original constant repeated for the new row count; variable or nested-call offsets are re-evaluated on the new data and returned as numeric values.
- For `kind == "proportion"`, constant trials return the original trial count repeated for the new row count; variable trials return the new data column for the original trials argument.

`formulae.terms.call.Call.labels` returns column labels for encoded call terms: numeric and offset calls return `[name]` for scalar/1D or single-column results and `[f"{name}[{i}]", ...]` for multi-column 2D results; categorical calls return `[f"{name}[{label}]" for label in contrast_matrix.labels]`; proportion calls leave labels as `None`.

Together, `formulae.environment.Environment`, `formulae.environment.VarLookupDict`, `formulae.terms.call_resolver.CallResolver`, `formulae.terms.call_resolver.LazyCall`, `formulae.terms.call_resolver.LazyVariable`, `formulae.terms.call_resolver.get_function_from_module`, and `formulae.terms.call.Call` provide the name-resolution lifecycle used by formula calls, built-in transforms/encodings, stateful transform reuse, offsets, proportions, and prediction-time re-evaluation.

## New-data evaluation and category policies

This ability covers prediction-time re-evaluation of fitted formula structures on a new `pandas.DataFrame`: design-matrix containers are replaced, but the fitted term objects, learned categorical encodings, and stateful transform instances from the original evaluation are reused.

### Component: Public prediction entry points

**Import Path**: `from formulae.matrices import design_matrices`

The usual public workflow is to build matrices with `design_matrices(...)` and then call `.common.evaluate_new_data(...)`, `.group.evaluate_new_data(...)`, or `.response.evaluate_new_data(...)` on the returned `DesignMatrices` members.

**Import Path**: `from formulae.matrices import CommonEffectsMatrix, GroupEffectsMatrix, ResponseMatrix`

#### `CommonEffectsMatrix.evaluate_new_data`

```python
def evaluate_new_data(self, data): ...
```

**Parameters**
- `data`: new `pandas.DataFrame` used to re-evaluate every stored common-effect term.

**Returns**
- A new `CommonEffectsMatrix` container, not a mutation of the original container.
- The returned container reuses the same original term instances; it must not clone or refit them. This preserves learned categorical `levels`, stored `contrast_matrix` objects, and stateful transform instances.
- `.data` is the new frame, `.env` is the original environment, `.evaluated` is `True`, and `.design_matrix` is formed by concatenating each stored term’s new-data contribution in stored term order.
- `.slices` is preserved unchanged from the original common matrix; common-effect slices are not recomputed for the returned object.

**Raises**
- `ValueError("Can't evaluate new data on unevaluated matrix.")` if `self.evaluated` is `False`.

#### `GroupEffectsMatrix.evaluate_new_data`

```python
def evaluate_new_data(self, data): ...
```

**Parameters**
- `data`: new `pandas.DataFrame` used to re-evaluate every stored group-specific term.

**Returns**
- A new `GroupEffectsMatrix` container that reuses the same original `GroupSpecificTerm` instances.
- The returned `.design_matrix` is assembled in stored term order, and `.slices` is always recomputed and stored for the returned layout because new grouping levels can widen individual blocks.
- A freshly evaluated/training-time `GroupEffectsMatrix` has `factors_with_new_levels == ()`. New-data evaluation sets this to a tuple of grouping-factor names whose term block width increased. Names are appended once in stored term iteration order; duplicates are omitted. Composite grouping factors use the factor term name, such as `"g1:g2"`.

**Raises**
- `ValueError("Can't evaluate new data on unevaluated matrix.")` if `self.evaluated` is `False`.

**Notes (Logic & Behavior)**
- New grouping levels expand the returned matrix instead of using columns from an existing group, but this expansion depends on the grouping factor being allowed to encode unseen levels as all-zero rows first. Under the default unseen-category policy (`"error"`), an unseen grouping level raises before a widened group matrix can be returned; under `"warning"` or `"silent"`, the zero-filled factor rows allow the new-level block to be created.

#### `ResponseMatrix.evaluate_new_data`

```python
def evaluate_new_data(self, data): ...
```

**Parameters**
- `data`: new `pandas.DataFrame` used only to obtain the trials component for proportion responses.

**Returns**
- Only proportion responses are supported. When `self.kind == "proportion"`, the method returns a plain 1-D NumPy array of trial counts for the new rows, not a `ResponseMatrix` and not the original two-column response block.
- For `prop(y, n)` / `proportion(y, n)` / `p(y, n)`, where trials are a variable, the returned array is the new `n` column converted to ndarray.
- For constant trials such as `prop(y, 70)`, the returned array has length `len(data.index)` and contains the constant trial value repeated as floating-point multiplication by `np.ones(...)` would produce.

**Raises**
- `ValueError("Can't evaluate response term with kind different to 'proportion'")` for any non-proportion response.

### Component: Term and component re-evaluation

**Import Path**: `from formulae.terms import Variable, Call`

These component classes are publicly re-exported by `formulae.terms` and are also the units reused by matrix-level new-data evaluation.

#### `Variable.eval_new_data`

```python
def eval_new_data(self, data_mask): ...
```

A previously typed `Variable` reads `data_mask[self.name]`. Numeric variables return `np.asarray(...)`. Categorical variables reuse the original `self.levels` and `self.contrast_matrix`; they do not infer levels or contrast columns from the new data.

#### `Call.eval_new_data`

```python
def eval_new_data(self, data_mask): ...
```

A previously typed formula call re-evaluates its lazy call in the stored environment from the original fit. For stateful transforms such as `center(...)`, `scale(...)`, splines, or polynomial bases, the same already-created stateful transform instance is reused and its parameters are not recomputed from the new data. The method dispatches using the existing `self.kind`: numeric calls return `np.asarray(...)`; categorical calls reuse stored levels and contrasts; offset calls return either the new evaluated offset values or a repeated constant; proportion calls return the new trials array described above.

#### Supporting term behavior

`Term.eval_new_data` combines each component’s new-data contribution; interaction terms preserve the same column-combination ordering as training-time interaction construction. `GroupSpecificTerm.eval_new_data` re-evaluates both expression and grouping-factor sides, treats 1-D expression or factor results as single-column matrices for shape compatibility, and returns the group-specific numeric block for the new rows. If allowed unseen grouping levels produce all-zero factor rows, one new group level/block is represented in the returned block.

### Component: Unseen category policy

**Import Paths**:
- `from formulae import config` (package-level singleton used by evaluation code)
- `from formulae.config import config` (same singleton)
- `from formulae.config import Config`

```python
class Config:
    FIELDS = {"EVAL_UNSEEN_CATEGORIES": ("error", "warning", "silent")}
```

`config.EVAL_UNSEEN_CATEGORIES` / `config["EVAL_UNSEEN_CATEGORIES"]` controls prediction-time handling of categorical levels that were not present in the original data. The allowed values are exactly `"error"`, `"warning"`, and `"silent"`; the default is `"error"`. Invalid values raise `ValueError(f"{value} is not a valid value for '{key}'")`, and unknown option names raise `KeyError(f"'{key}' is not a valid configuration option")`.

For categorical `Variable` and categorical `Call` terms:
- If all new levels are known, rows are encoded with the original contrast matrix.
- Under `"error"`, evaluation raises `ValueError` and no matrix is returned. The message shape is exactly `The levels (D) in 'x' are not present in the original data set.` for a variable named `x`; multiple levels are comma-joined inside the parentheses. For call-based categoricals the quoted name is the call expression (`self.name`), e.g. `The levels (4) in 'C(x)' are not present in the original data set.`
- Under `"warning"`, evaluation emits a `UserWarning` whose message includes the unseen levels, the term/call name, `It's impossible to select appropriate contrasts for them.`, and `Setting all the indicator variables to zero.` The corresponding unseen rows are encoded as all-zero indicator rows.
- Under `"silent"`, the same all-zero encoding is used for unseen rows without emitting a warning.

These policies apply equally to ordinary categorical predictors, categorical formula calls such as `C(x)`, and grouping factors used during group-specific new-data evaluation.

## Configuration surface

The configuration surface provides a small, validated global settings object for runtime formula evaluation. Its current public policy controls how already-fitted categorical encodings behave when new data contains levels that were not present during the original design-matrix construction.

### Component: Runtime configuration object

#### Class: `formulae.config.Config`

**Import Path**: `from formulae.config import Config`

**Signature:**
```python
class Config:
    FIELDS = {"EVAL_UNSEEN_CATEGORIES": ("error", "warning", "silent")}

    def __init__(self, config_dict: dict = None): ...
    def __setitem__(self, key, value): ...
    def __setattr__(self, key, value): ...
    def __getitem__(self, key): ...
```

**Role:**
`formulae.config.Config` is a fixed-schema configuration container. It is intentionally not a general dictionary: only names declared in `Config.FIELDS` are valid configuration options, and each option can only take one of its declared values.

**Known option:**
- `EVAL_UNSEEN_CATEGORIES`: allowed values are exactly `"error"`, `"warning"`, and `"silent"`. The default is `"error"` because the first value in the field tuple is used when no override is supplied.

**Constructor behavior:**
- `Config()` initializes every field in `Config.FIELDS` to its default.
- `Config(config_dict)` still initializes every known field. For each known field, it uses `config_dict[field]` when present and otherwise uses the default first choice.
- Values supplied for known fields are validated through the same assignment rules as later updates. Extra keys in `config_dict` are not configuration fields and are not used to create new attributes.

**Access and mutation:**
- Attribute lookup is supported for known fields, e.g. `cfg.EVAL_UNSEEN_CATEGORIES`.
- Item lookup is narrowly implemented as `cfg[key] -> getattr(cfg, key)`. It is not a full mapping API; unknown keys therefore follow normal missing-attribute behavior rather than the assignment-time `KeyError` validation path.
- Item assignment delegates to attribute assignment, so `cfg["EVAL_UNSEEN_CATEGORIES"] = "warning"` and `cfg.EVAL_UNSEEN_CATEGORIES = "warning"` have the same validation and effect.

**Raises:**
- Assigning an invalid value to a known key raises `ValueError` with the exact message shape:
  ```text
  {value} is not a valid value for '{key}'
  ```
  For example: `anything is not a valid value for 'EVAL_UNSEEN_CATEGORIES'`.
- Assigning an unknown option name raises `KeyError` with the exact message shape:
  ```text
  '{key}' is not a valid configuration option
  ```
  For example: `'DOESNT_EXIST' is not a valid configuration option`.

**Display note:**
`str(cfg)` and `repr(cfg)` provide a human-readable summary headed by `Formulae configuration`, with one line per field showing the current value and available choices. This display is informational; the compatibility-critical behavior is the validated field storage above.

### Component: Global singleton configuration

#### Object: `config`

**Import Paths:**
- Primary module-level form: `from formulae.config import config`
- Package-root re-export: `from formulae import config`

`formulae.config` defines a module-level singleton `config = Config()`. The package root re-exports that same object, so both import forms must refer to the identical mutable instance, not separate `Config` objects.

Changing this singleton changes the runtime policy consulted by later new-data evaluations. In particular, categorical new-data evaluation for both variable-backed terms and call-backed categorical terms reads `config["EVAL_UNSEEN_CATEGORIES"]` at evaluation time, so updates made after fitting a design matrix affect subsequent `evaluate_new_data(...)` calls.

### Component: `EVAL_UNSEEN_CATEGORIES` runtime policy

When a categorical term is evaluated on new data, the stored original levels and contrast matrix are reused. If all new levels were present originally, encoding proceeds normally. If one or more levels are unseen, both variable-backed and call-backed categorical evaluation use the same policy:

- `"error"` (default): raise `ValueError` with a message of the form:
  ```text
  The levels (...) in 'name' are not present in the original data set.
  ```
- `"warning"`: emit a `UserWarning` whose message includes `It's impossible to select appropriate contrasts`, then encode rows containing unseen levels with all indicator columns set to zero.
- `"silent"`: encode rows containing unseen levels with all indicator columns set to zero and do not emit a warning.

This singleton policy is also what allows group-specific new-data evaluation to treat unseen grouping levels consistently with categorical evaluation: warning and silent modes permit zero-filled categorical rows to flow into the later group-level handling, while error mode stops evaluation immediately.

Implement the Python repository from scratch in `/workspace/oqpy` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`oqpy` is a Python library for building OpenQASM 3 and OpenPulse programs from ordinary Python code. Instead of writing QASM text by hand, users construct a `Program` object, add classical, quantum, control-flow, timing, and pulse-level statements through the Python API, and then emit either an OpenQASM/OpenPulse AST or formatted QASM source.

The repository is centered on a builder-style programming interface rather than a CLI or service. Its main role is to let quantum software and hardware developers describe algorithms, calibrations, and pulse sequences in a structured way while OQpy manages declaration placement, reusable definitions, and conversion to valid OpenQASM 3 output.

Major workflows in OQpy include:
- **Program construction and emission** through the `Program` API, including conversion to AST with `to_ast()` and source generation with `to_qasm()`.
- **Classical and quantum modeling** for typed variables, qubits, registers, expressions, assignments, measurements, resets, and gate application.
- **Structured control flow** using Python context managers for `if`/`else`, `for` loops, `while` loops, and boxed timing regions.
- **Gate, subroutine, and extern definition** for reusable OpenQASM components, including decorator-based subroutines and declared external functions.
- **Pulse and calibration authoring** for OpenPulse resources such as ports, frames, and waveforms, along with `cal`/`defcal` blocks, waveform generators, delays, captures, and frame updates.

In practice, users primarily interact with OQpy as a composable Python DSL for generating complete quantum programs that mix high-level circuit structure with low-level timing and calibration details.

## Program construction and emission

`oqpy.program.Program` is the central builder for OpenQASM 3/OpenPulse output: users add declarations, assignments, quantum operations, pulse calls, annotations, and nested subprograms, then emit either an `openpulse.ast.Program` or formatted QASM text while declaration tracking and calibration wrapping are applied consistently.

### Component: Public `Program` class and builder lifecycle

**Import Path**: primary implementation path `from oqpy.program import Program`; re-exported public forms `from oqpy import Program` and `import oqpy; oqpy.Program`; after `import oqpy`, `oqpy.program.Program` is also accessible.

#### Class: `oqpy.program.Program`

```python
class Program:
    DURATION_MAX_DIGITS = 12
    def __init__(self, version: Optional[str] = "3.0", simplify_constants: bool = True) -> None: ...
```

- `version="3.0"` emits an `OPENQASM 3.0;` header. `version=None` suppresses the header. Other strings must be numeric `X` or `X.y`; invalid strings raise `RuntimeError("Version number does not match the X[.y] format.")`.
- `simplify_constants` controls constant simplification during expression emission and is honored by emitted AST/QASM.
- Duration literal formatting uses `Program.DURATION_MAX_DIGITS == 12` when rounding displayed duration values.
- Most mutating builder methods return `self` for chaining. The notable exception is `oqpy.program.Program.function_call`, which returns `None`.

`Program` supports concatenation:
- `prog1 + prog2` returns a new combined `Program` without mutating `prog1`.
- `prog1 += prog2` appends `prog2` into `prog1` and returns `prog1`.
- The added program must not have open context managers; otherwise `RuntimeError("Cannot add subprogram with unclosed contextmanagers.")` is raised.
- Concatenation appends body statements and merges tracked declarations, externs, subroutines, gates, and defcal registrations so a definitions-only program can be combined with a use-site program.

#### Active state and resource properties

- `oqpy.program.Program._state`: property exposing the current active statement context. The returned object provides the current context `body` list and pending annotations used by nested builders; callers should treat its concrete class as internal.
- `oqpy.program.Program.frame_vars`: property yielding referenced or declared `FrameVar` objects. Ordering is stable: declared variables in first-registration order, followed by undeclared variables in first-registration order for names not already declared.
- `oqpy.program.Program.waveform_vars`: property yielding referenced or declared `WaveformVar` objects with the same ordering rule. Inline waveform literals or direct extern-call expressions used in `play`/`capture` are not yielded unless wrapped in a named `WaveformVar`.

### Component: Generic statement construction

#### Method: `oqpy.program.Program.declare`

```python
def declare(
    self,
    variables: list[Var] | Var,
    to_beginning: bool = False,
    encal: bool = False,
) -> Program: ...
```

Declares a single variable or a list of variables; single classical variables and `Qubit` instances are normalized to a one-item list. Declarations may be emitted at the current context, including inside nested blocks. With `to_beginning=True`, ordinary declarations are inserted at the beginning while preserving the input order in final emitted QASM. With `encal=True`, `PortVar`, `FrameVar`, and `WaveformVar` items from the call are grouped together in one `cal { ... }` block; non-pulse declarations remain ordinary statements. A callable carrying `subroutine_declaration` is inserted as a subroutine definition at the declaration point and marked already declared.

#### Method: `oqpy.program.Program.do_expression`

```python
def do_expression(self, expression: AstConvertible) -> Program: ...
```

Adds an expression statement, forcing normal AST conversion and declaration tracking for the expression.

#### Method: `oqpy.program.Program.function_call`

```python
def function_call(
    self,
    name: str,
    args: Iterable[AstConvertible],
    assigns_to: AstConvertible = None,
) -> None: ...
```

Adds a call to `name`. With `assigns_to=None`, emits `name(args...);`; otherwise emits `assigns_to = name(args...);`. Arguments and assignment targets are converted through the normal AST conversion path, so variables used here participate in auto-declaration. This method returns `None`, not `Program`.

#### Method: `oqpy.program.Program.returns`

```python
def returns(self, expression: AstConvertible) -> Program: ...
```

Adds a `return` statement for subroutine or calibration-definition bodies.

#### Method: `oqpy.program.Program.annotate`

```python
def annotate(self, keyword: str, command: Optional[str] = None) -> Program: ...
```

Queues an annotation for the next statement in the current context. Multiple queued annotations keep order and are prepended before any annotations already attached to the target statement or declaration. Queued annotations can apply to ordinary statements, compound statements such as `if`/`for`, and declarations inside blocks. If a context closes or emission completes with unapplied annotations, a `UserWarning` is emitted with message shape `Annotation(s) [...] not applied to any statement`.

#### Methods: global directives

```python
def pragma(self, command: str) -> Program: ...
def include(self, path: str) -> Program: ...
```

- `oqpy.program.Program.pragma` emits `pragma <command>` and is valid only at global scope; nested use raises `RuntimeError("Pragmas must be global")`.
- `oqpy.program.Program.include` emits `include "<path>";` and is valid only at global scope; nested use raises `RuntimeError("Include statements must be global")`.

### Component: Assignments and classical updates

```python
def set(self, var: classical_types._ClassicalVar | classical_types.OQIndexExpression, value: AstConvertible) -> Program: ...
def increment(self, var: classical_types._ClassicalVar, value: AstConvertible) -> Program: ...
def decrement(self, var: classical_types._ClassicalVar, value: AstConvertible) -> Program: ...
def mod_equals(self, var: classical_types.IntVar, value: AstConvertible) -> Program: ...
```

- `oqpy.program.Program.set`, `oqpy.program.Program.increment`, `oqpy.program.Program.decrement`, and `oqpy.program.Program.mod_equals` emit `=`, `+=`, `-=`, and `%=` assignments.
- Indexed assignment targets are lowered to indexed identifiers, producing forms like `arr[index] = value;`.
- Assigning to `DurationVar` coerces numeric values to duration expressions.
- `oqpy.program.Program.mod_equals` uses a Python assertion that `var` is an `IntVar`; invalid targets raise `AssertionError`.

### Component: Quantum and pulse instruction builders

#### Method: `oqpy.program.Program.gate`

```python
def gate(
    self,
    qubits: AstConvertible | Iterable[AstConvertible],
    name: str,
    *args: Any,
    control: quantum_types.Qubit | Iterable[quantum_types.Qubit] | None = None,
    neg_control: quantum_types.Qubit | Iterable[quantum_types.Qubit] | None = None,
    inv: bool = False,
    exp: AstConvertible = 1,
) -> Program: ...
```

Applies a gate to one target qubit-like object or an iterable of targets, including indexed qubits/ranges produced by the quantum type layer. Positional `*args` become gate parameters. Modifier order is always `ctrl`, then `negctrl`, then `inv`, then `pow`. Control and negative-control operands are deduplicated by qubit identity and emitted sorted by qubit name; more than one distinct control emits `ctrl(n)` or `negctrl(n)`. `exp` emits `pow(...)` only when it is an `OQPyExpression` or a non-`1.0` float. Duplicate-use errors are:
- control also present as negative control: `ValueError(f"Qubit {qubit} has already been defined as a control qubit.")`
- target also present as a control or negative control: `ValueError(f"Qubit {qubit} has already been defined as a control qubit or a negative control qubit.")`

#### Methods: reset, measure, delay, barrier

```python
def reset(self, qubit: quantum_types.Qubit) -> Program: ...
def measure(self, qubit: quantum_types.Qubit, output_location: classical_types.BitVar | None = None) -> Program: ...
def delay(self, time: AstConvertible, qubits_or_frames: AstConvertible | Iterable[AstConvertible] = ()) -> Program: ...
def barrier(self, qubits_or_frames: Iterable[AstConvertible]) -> Program: ...
```

- `oqpy.program.Program.reset` emits `reset <qubit>;`.
- `oqpy.program.Program.measure` emits `measure <qubit>;` or `<output_location> = measure <qubit>;`; the output target follows normal AST conversion/declaration tracking.
- `oqpy.program.Program.delay` converts `time` with nonnegative-duration enforcement. A single non-iterable target is normalized to one target; the default empty target list emits a bare form such as `delay[1.0us];`. Negative numeric durations raise `ValueError("Expected a non-negative duration, but got -4e-09")` with the provided value substituted.
- `barrier` emits `barrier target1, target2;` over the supplied iterable.

#### Methods: pulse calls and frame updates

```python
def play(self, frame: AstConvertible, waveform: AstConvertible) -> Program: ...
def capture(self, frame: AstConvertible, kernel: AstConvertible) -> Program: ...
def set_phase(self, frame: AstConvertible, phase: AstConvertible) -> Program: ...
def shift_phase(self, frame: AstConvertible, phase: AstConvertible) -> Program: ...
def set_frequency(self, frame: AstConvertible, freq: AstConvertible) -> Program: ...
def shift_frequency(self, frame: AstConvertible, freq: AstConvertible) -> Program: ...
def set_scale(self, frame: AstConvertible, scale: AstConvertible) -> Program: ...
def shift_scale(self, frame: AstConvertible, scale: AstConvertible) -> Program: ...
```

`oqpy.program.Program.play`, `oqpy.program.Program.capture`, `oqpy.program.Program.set_phase`, `oqpy.program.Program.shift_phase`, `oqpy.program.Program.set_frequency`, `oqpy.program.Program.shift_frequency`, `oqpy.program.Program.set_scale`, and `shift_scale` emit the corresponding OpenPulse-style function-call statements. Phase, frequency, and scale update values are coerced from duration-typed expressions to unitless/float-like expressions before emission.

### Component: Emission

#### Method: `oqpy.program.Program.to_ast`

```python
def to_ast(
    self,
    encal: bool = False,
    include_externs: bool = True,
    ignore_needs_declaration: bool = False,
    encal_declarations: bool = False,
) -> ast.Program: ...
```

Builds an `openpulse.ast.Program` without mutating the original builder’s current body, `declared_vars`, or `undeclared_vars`. Unless `ignore_needs_declaration=True`, undeclared variables marked as needing declaration are auto-declared at the beginning of the emitted body. Emitted section order is: optional extern declarations, undeclared subroutine definitions, undeclared gate definitions, then the current body (including auto-declarations inserted into that body). `include_externs=False` omits the extern section only.

`encal=True` wraps the final statement list in a top-level `cal { ... }` block. `encal_declarations=True` always prepends `defcalgrammar "openpulse";`, wraps OpenPulse declarations/externs in calibration blocks while leaving ordinary OpenQASM declarations top-level, and merges adjacent calibration blocks before returning the AST.

#### Method: `oqpy.program.Program.to_qasm`

```python
def to_qasm(
    self,
    encal: bool = False,
    include_externs: bool = True,
    ignore_needs_declaration: bool = False,
    encal_declarations: bool = False,
) -> str: ...
```

Formats `to_ast(...)` with four-space indentation and strips outer whitespace. It preserves the statement ordering produced by `to_ast` and has the same non-mutation contract.

The names `oqpy.program.Program._state`, `oqpy.program.Program.annotate`, `oqpy.program.Program.capture`, `oqpy.program.Program.declare`, `oqpy.program.Program.decrement`, `oqpy.program.Program.delay`, `oqpy.program.Program.do_expression`, `oqpy.program.Program.frame_vars`, `oqpy.program.Program.function_call`, `oqpy.program.Program.gate`, `oqpy.program.Program.include`, `oqpy.program.Program.increment`, `oqpy.program.Program.measure`, `oqpy.program.Program.mod_equals`, `oqpy.program.Program.play`, `oqpy.program.Program.pragma`, `oqpy.program.Program.reset`, `oqpy.program.Program.returns`, `oqpy.program.Program.set`, `oqpy.program.Program.set_frequency`, `oqpy.program.Program.set_phase`, `oqpy.program.Program.set_scale`, `oqpy.program.Program.shift_frequency`, `oqpy.program.Program.shift_phase`, `oqpy.program.Program.to_ast`, `oqpy.program.Program.to_qasm`, and `oqpy.program.Program.waveform_vars` are all part of this `Program` construction and emission surface.

## Expression modeling and AST conversion

OQpy represents OpenQASM/OpenPulse expressions as composable Python objects with overloaded operators, structural comparison support, and a central lowering function that turns OQpy objects, Python literals, iterables, and expression-convertible objects into `openpulse.ast` expression nodes.

### Component: Core expression API

#### Class: `oqpy.base.OQPyExpression`

**Import Path:** primary `from oqpy.base import OQPyExpression`; also supported after `import oqpy` as `oqpy.base.OQPyExpression`.

```python
class OQPyExpression:
    type: ast.ClassicalType | None
    def to_ast(self, program: Program) -> ast.Expression: ...
    def _expr_matches(self, other: Any) -> bool: ...
```

Base class for expression values. Subclasses provide a `type` attribute and implement `to_ast(program)`.

**Operator contract:** unary `+expr` returns `expr` itself. Unary `-expr` and `~expr` return `oqpy.base.OQPyUnaryExpression`. Binary arithmetic `+`, `-`, `%`, `*`, `/`, `**`, shifts `<<`/`>>`, bitwise `&`/`|`/`^`, comparisons `<`, `>`, `<=`, `>=`, and equality/inequality `==`/`!=` all return `oqpy.base.OQPyBinaryExpression`; reflected forms such as `1 + expr` and `1 << expr` are also supported. `==` and `!=` therefore build QASM comparison expressions rather than Python booleans.

`bool(expr)` always raises:
```text
RuntimeError: OQPy expressions cannot be converted to bool. This can occur if you try to check the equality of expressions using == instead of expr_matches.
```

`oqpy.base.OQPyExpression._expr_matches(other)` is the default structural-matching hook. It requires `other` to be an instance of the exact same class, then recursively compares the two objects' attribute dictionaries with `oqpy.base.expr_matches`. Subclasses may override this hook to ignore or customize selected attributes.

**Multiplication and division type rules:** product and quotient expressions derive an OpenQASM classical result type at expression construction time. Supported scalar categories are `IntType`, `UintType`, `FloatType`, `DurationType`, `AngleType`, and `ComplexType`.
- Product: scalar numeric combinations of int/uint/float are allowed, with float preserved when present and signed int used for int/uint mixtures; numeric times duration/angle/complex returns the duration/angle/complex type; complex times complex returns complex. Disallowed products include duration×duration (`"Cannot multiply two durations. You may need to re-group computations to eliminate this."`), duration/angle/complex cross-products such as `"Cannot multiply complex and duration"`, and angle×angle (`"Cannot multiply two angles"`). Unsupported operand categories raise `ValueError("Cannot multiply/divide oqpy expression with {type(val)}")` before construction, or `TypeError("Could not identify types for product {left} and {right}")` when the OpenQASM type pair is not recognized.
- Quotient: int/uint divided by int/uint produces float; any float scalar division preserves float; duration divided by scalar produces duration; duration/duration and angle/angle produce float; angle divided by scalar produces angle; complex divided by scalar or complex produces complex; scalar divided by complex produces complex. Disallowed forms include scalar/duration or scalar/angle (`"Cannot divide int by duration"`, `"Cannot divide float by angle"`, etc.), duration by angle/complex, angle by duration/complex, and complex by duration/angle, using the corresponding `TypeError` messages from those phrases. Unknown type pairs raise `TypeError("Could not identify types for quotient {left} and {right}")`.

#### Class: `oqpy.base.OQPyUnaryExpression`

**Import Path:** `from oqpy.base import OQPyUnaryExpression`.

```python
class OQPyUnaryExpression(OQPyExpression):
    def __init__(self, op: ast.UnaryOperator, exp: AstConvertible) -> None: ...
    def to_ast(self, program: Program) -> ast.UnaryExpression: ...
```

Represents a unary operator applied to one OQpy expression. `exp` must be an `OQPyExpression`, otherwise construction raises `TypeError("exp is not an expression")`. The result `type` is copied from `exp`. `oqpy.base.OQPyUnaryExpression.to_ast` returns an `ast.UnaryExpression` containing the stored operator and the recursively converted operand.

#### Class: `oqpy.base.OQPyBinaryExpression`

**Import Path:** primary `from oqpy.base import OQPyBinaryExpression`; also supported after `import oqpy` as `oqpy.base.OQPyBinaryExpression`.

```python
class OQPyBinaryExpression(OQPyExpression):
    def __init__(
        self,
        op: ast.BinaryOperator | str,
        lhs: AstConvertible,
        rhs: AstConvertible,
        ast_type: ast.ClassicalType | None = None,
    ) -> None: ...
    def to_ast(self, program: Program) -> ast.BinaryExpression: ...
```

`op` may be an `ast.BinaryOperator` or a string key accepted by `ast.BinaryOperator[...]`, including symbolic operators such as `"+"`, `"&&"`, and `"||"`. An invalid string raises `ValueError("Invalid binary operator {op}")`. If `ast_type` is omitted, the constructor takes `lhs.type` when `lhs` is an `OQPyExpression`, otherwise `rhs.type` when `rhs` is an `OQPyExpression`; if neither side is an OQpy expression, it raises `TypeError("Cannot infer ast_type from lhs or rhs. Please provide it if possible.")`.

When the resulting type is `ast.DurationType` and the operator is `+` or `-`, both operands are immediately coerced through the duration-conversion rules shared with the timing layer, so numeric duration arithmetic emits duration literals. `oqpy.base.OQPyBinaryExpression.to_ast` returns an `ast.BinaryExpression` with recursively converted left and right operands.

#### Functions: `oqpy.base.logical_and` and `oqpy.base.logical_or`

**Import Path:** `from oqpy.base import logical_and`; `from oqpy.base import logical_or`.

```python
def logical_and(first: AstConvertible, second: AstConvertible) -> OQPyBinaryExpression: ...
def logical_or(first: AstConvertible, second: AstConvertible) -> OQPyBinaryExpression: ...
```

Build logical `&&` and `||` binary expressions respectively. They return `oqpy.base.OQPyBinaryExpression` instances. Because no explicit result type is supplied, at least one operand must already be an `OQPyExpression`; two plain Python booleans fail with the binary-expression type-inference `TypeError`.

### Component: Structural expression comparison

#### Function: `oqpy.base.expr_matches`

**Import Path:** primary `from oqpy.base import expr_matches`; also supported after `import oqpy` as `oqpy.base.expr_matches`.

```python
def expr_matches(a: Any, b: Any) -> bool: ...
```

Structural equality helper that avoids invoking overloaded expression `==`.
- Returns `True` for object identity (`a is b`).
- Otherwise requires exact runtime type equality before any container recursion; subclass and base-class instances do not match unless identity already matched.
- For `list` and `numpy.ndarray`, lengths must match and every pair of elements must match recursively.
- For `dict`, key sets must be identical and values are matched recursively by key.
- For `OQPyExpression` instances, delegates to `a._expr_matches(b)`.
- For all other objects, returns `a == b`.

### Component: AST conversion

#### Function: `oqpy.base.to_ast`

**Import Path:** primary `from oqpy.base import to_ast`; also supported after `import oqpy` as `oqpy.base.to_ast`.

```python
def to_ast(program: Program, item: AstConvertible) -> ast.Expression: ...
```

Converts one value to an `openpulse.ast` expression node. Conversion precedence is part of the contract:
1. Objects exposing `_to_oqpy_expression()` are first replaced by that result and converted recursively.
2. Objects exposing `_to_cached_oqpy_expression()` use `program.expr_cache`, which stores already-created AST nodes keyed by `_oqpy_cache_key`. If `_oqpy_cache_key is None`, a generated UUID is assigned back to the object. The cache is per `Program`; higher-level APIs may still invoke the cached-expression hook through non-AST conversion paths.
3. `complex` and NumPy complex values lower as: zero imaginary part converts the real part; zero real part emits an `ast.ImaginaryLiteral` or unary-negated imaginary literal; nonzero real and positive imaginary parts emit real `+` imaginary; nonzero real and negative imaginary parts emit real `-` positive-imaginary.
4. `bool`/`numpy.bool_` become `ast.BooleanLiteral`; `int`/`numpy.integer` become `ast.IntegerLiteral`, with negative values represented by unary `-` over the positive literal.
5. `float`/`numpy.floating` become `ast.FloatLiteral` unless `program.simplify_constants` is true and the value can be represented as a supported multiple of `pi`. Negative floats are represented as unary `-` around either the simplified positive term or the positive float literal.
6. `slice` becomes `ast.RangeDefinition`; omitted `start`, `stop`, and `step` remain `None`, while a non-`None` `stop` is converted as `stop - 1`.
7. Any remaining `Iterable` is converted to `ast.ArrayLiteral` by recursively converting each element.
8. Existing `ast.Expression` objects are returned unchanged.
9. Objects with `to_ast(program)` delegate to that method.
10. Unsupported values raise `TypeError(f"Cannot convert {item} of type {type(item)} to ast")`.

With `Program(simplify_constants=True)`, positive floats in the inclusive range `[0.5, 100]` that are integer multiples of `pi / 4` within a relative tolerance of `1e-12` emit symbolic `pi` expressions: examples include `pi`, `pi / 4`, `pi / 2`, `3 * pi / 4`, `5 * pi / 2`, and `7 * pi`. With `simplify_constants=False`, the same values remain numeric float literals.

### Component: Named and indexed expression values

#### Class: `oqpy.classical_types.Identifier`

**Import Path:** primary `from oqpy.classical_types import Identifier`; also supported after `import oqpy` as `oqpy.classical_types.Identifier`.

```python
class Identifier(OQPyExpression):
    def __init__(self, name: str, ast_type: ast.ClassicalType) -> None: ...
    def to_ast(self, program: Program) -> ast.Expression: ...
```

Represents a named symbolic expression with a known classical type. `oqpy.classical_types.Identifier.to_ast` returns `ast.Identifier(name=self.name)` and does not register a variable declaration. `oqpy.classical_types.pi` is `Identifier(name="pi", ast_type=ast.FloatType())`; it is re-exported at package top level as `oqpy.pi`, and float constant simplification may emit this symbol.

#### Class: `oqpy.classical_types.OQIndexExpression`

**Import Path:** primary `from oqpy.classical_types import OQIndexExpression`; also supported after `import oqpy` as `oqpy.classical_types.OQIndexExpression`. It is also package-exported as `oqpy.OQIndexExpression`.

```python
class OQIndexExpression(OQPyExpression):
    def __init__(self, collection: AstConvertible, index: AstConvertible, type_: ast.ClassicalType) -> None: ...
    def to_ast(self, program: Program) -> ast.IndexExpression: ...
```

Wraps indexed access into a collection expression. It stores the collection, index, and element type without performing index validation. `oqpy.classical_types.OQIndexExpression.to_ast` returns an `ast.IndexExpression` whose collection is `to_ast(program, self.collection)` and whose `index` field is a one-element list containing `to_ast(program, self.index)`. Producing types such as `BitVar` and `ArrayVar` are responsible for any subscriptability or index-type checks before constructing this expression.

## Classical type declarations and assignments

OQpy’s classical layer defines typed variables for OpenQASM bool, int, uint, float, angle, bit, complex, duration, stretch, and array values. These variables are expression objects, declaration objects, and valid assignment targets when used with `oqpy.program.Program`.

### Component: Shared variable contracts

#### Class: `oqpy.base.Var`

**Import Path**: `from oqpy.base import Var`

```python
class Var:
    def __init__(self, name: str, needs_declaration: bool = True) -> None: ...
    def _var_matches(self, other: Any) -> bool: ...
```

`oqpy.base.Var` is the named-variable base used by classical and quantum variables. Construction stores the public `name` and the declaration flag `_needs_declaration`. `oqpy.base.Var._var_matches` compares whether another object denotes the same variable without relying on expression `==`: if the instance is also an `OQPyExpression`, it delegates to structural `expr_matches`; otherwise it falls back to normal equality.

#### Class: `oqpy.classical_types._ClassicalVar`

**Import Path**: `from oqpy.classical_types import _ClassicalVar`

```python
class _ClassicalVar(Var, OQPyExpression):
    def __init__(
        self,
        init_expression: AstConvertible | Literal["input", "output"] | None = None,
        name: str | None = None,
        needs_declaration: bool = True,
        annotations: Sequence[str | tuple[str, str]] = (),
        **type_kwargs: Any,
    ) -> None: ...
    def to_ast(self, program: Program) -> ast.Identifier: ...
    def make_declaration_statement(self, program: Program) -> ast.Statement: ...
```

`oqpy.classical_types._ClassicalVar` is the base for concrete classical variables. It stores `name`, `_needs_declaration`, `type`, `init_expression`, and `annotations`. If `name` is omitted, it generates a 10-character name from ASCII letters. `oqpy.classical_types._ClassicalVar.to_ast` registers the variable with the program and returns an identifier for its name.

Declaration behavior is common to all subclasses: ordinary initializers emit a classical declaration with an optional initializer; `init_expression="input"` and `init_expression="output"` emit I/O declarations such as `input float[64] x;` or `output float[64] y;`. `annotations` are attached to the generated declaration statement.

All concrete classical variables are also `OQPyExpression` instances with a `.type` field used by expression typing and AST conversion. Using a variable in an expression or as an index registers it for auto-declaration, so emitted declaration order can be affected by first use; undeclared variables are hoisted by `Program.to_ast()` / `Program.to_qasm()` unless declaration insertion is disabled.

### Component: Scalar classical variable families

Most scalar classes are available both from `oqpy.classical_types` and as top-level package exports such as `oqpy.IntVar`, `oqpy.FloatVar`, and `oqpy.DurationVar`.

```python
BoolVar(init_expression=None, name=None, needs_declaration=True, annotations=())
IntVar(init_expression=None, name=None, needs_declaration=True, annotations=(), *, size=...)
UintVar(init_expression=None, name=None, needs_declaration=True, annotations=(), *, size=...)
FloatVar(init_expression=None, name=None, needs_declaration=True, annotations=(), *, size=...)
AngleVar(init_expression=None, name=None, needs_declaration=True, annotations=(), *, size=...)
BitVar(init_expression=None, name=None, needs_declaration=True, annotations=(), *, size=...)
ComplexVar(init_expression=None, *args, base_type=float64, **kwargs)
DurationVar(init_expression=None, name=None, *args, **type_kwargs)
StretchVar(init_expression=None, name=None, needs_declaration=True, annotations=())
```

**Sized variables.** `IntVar`, `UintVar`, `FloatVar`, `AngleVar`, and `BitVar` share `Class[size](...)` and `Class[None](...)` construction. Defaults are: `IntVar` → `int[32]`, `UintVar` → `uint[32]`, `FloatVar` → `float[64]`, `AngleVar` → `angle[32]`, and plain `BitVar` → unsized `bit`. `Class[None]` emits an unsized type, for example `IntVar[None](4, "j")` emits `int j = 4;`. Invalid non-`None` sizes raise `ValueError("The size of '<type_cls>' objects must be an positive integer.")`, where `<type_cls>` is the concrete OpenPulse AST type class.

**Unsized variables.** `BoolVar` emits `bool`, `DurationVar` emits `duration`, and `StretchVar` emits `stretch`. `DurationVar` additionally converts non-string initializers through duration coercion, so numeric values such as `0` or `100e-9` emit duration literals such as `0.0ns` and `100.0ns`. Public assignment APIs (`Program.set`, `Program.increment`, `Program.decrement`, and `Program.mod_equals` where applicable) accept classical variables and convert numeric values assigned to `DurationVar` targets into duration expressions.

#### Class: `oqpy.classical_types.BitVar`

**Import Path**: primary `from oqpy.classical_types import BitVar`; also available as `oqpy.BitVar`.

`oqpy.classical_types.BitVar` is the only sized scalar with element indexing.

```python
def __getitem__(self, index: AstConvertible) -> OQIndexExpression: ...
```

Indexing an unsized bit raises `TypeError(f"'{self.name}' is not subscriptable")`. Integer indices must satisfy `0 <= index < size`, otherwise `IndexError("list index out of range.")` is raised. Expression indices must have integer or unsigned-integer type; other indices raise `IndexError("The list index must be an integer.")`. A valid index returns an `OQIndexExpression` with bit element type and can be used as a `Program.set` target, emitting assignments such as `arr[index] = 1;`.

#### Class: `oqpy.classical_types.ComplexVar`

**Import Path**: primary `import oqpy`; access `oqpy.classical_types.ComplexVar`. Also available as `oqpy.ComplexVar` and `from oqpy.classical_types import ComplexVar`.

`oqpy.classical_types.ComplexVar` declares `complex[<float-type>]` variables. The default `base_type` is `float64`, producing `complex[float[64]]`; `ComplexVar[float32](...)`, `ComplexVar[float_(16)](...)`, and `ComplexVar(..., base_type=float_(16))` override the component float type. `base_type` must be an `ast.FloatType`; invalid values raise `AssertionError`.

Non-expression, non-string initializers are coerced to Python complex values before AST conversion. Observable literal output includes: real-only `1` → `1.0`, `-1` → `-1.0`; imaginary-only `2j` → `2.0im`, `-2j` → `-2.0im`; mixed values use infix `+` or `-`, for example `1+2j` → `1.0 + 2.0im` and `-1-2j` → `-1.0 - 2.0im`. OQpy expressions used as complex initializers are emitted as expressions without this literal coercion.

#### Class: `oqpy.classical_types.DurationVar`

**Import Path**: primary `import oqpy`; access `oqpy.classical_types.DurationVar`. Also available as `oqpy.DurationVar` and `from oqpy.classical_types import DurationVar`.

`oqpy.classical_types.DurationVar` supports normal declarations plus both `"input"` and `"output"` I/O declaration sentinels inherited from `_ClassicalVar`. Numeric initialization and public assignment to duration variables use duration literal coercion; string sentinels are not coerced.

### Component: Array types and type constructors

#### Function: `oqpy.classical_types.float_`

**Import Path**: primary `import oqpy`; access `oqpy.classical_types.float_`. Also available as `oqpy.float_` and `from oqpy.classical_types import float_`.

```python
def float_(size: int | None = None) -> ast.FloatType: ...
```

Creates an OpenQASM float type node. `size=None` returns an unsized float type; otherwise the size is represented as an integer literal. This function is used in signatures and as a `ComplexVar` component type, e.g. `ComplexVar[float_(16)](...)`.

#### Function: `oqpy.classical_types.arrayreference_`

**Import Path**: primary `import oqpy`; access `oqpy.classical_types.arrayreference_`. Also available as `oqpy.arrayreference_` and `from oqpy.classical_types import arrayreference_`.

```python
def arrayreference_(
    dtype: ast.IntType | ast.UintType | ast.FloatType | ast.AngleType | ast.DurationType | ast.BitType | ast.BoolType | ast.ComplexType,
    dims: int | list[int],
) -> ast.ArrayReferenceType: ...
```

Builds an array-reference type for extern and subroutine signatures. A single integer dimension becomes one integer-literal dimension; a list is converted element-by-element and preserves order.

#### Class: `oqpy.classical_types.ArrayVar`

**Import Path**: primary `import oqpy`; access `oqpy.classical_types.ArrayVar`. Also available as `oqpy.ArrayVar` and `from oqpy.classical_types import ArrayVar`.

```python
class ArrayVar(_ClassicalVar):
    def __init__(
        self,
        *args: Any,
        dimensions: list[int],
        base_type: type[AllowedArrayTypes] = IntVar,
        **kwargs: Any,
    ) -> None: ...
    def __getitem__(self, index: AstConvertible) -> OQIndexExpression: ...
```

`oqpy.classical_types.ArrayVar` represents `array[...]` declarations. The first positional argument, when supplied, is the inherited `init_expression`, so `ArrayVar([1, 2, 3], name="arg_array", dimensions=[3])` is valid. `dimensions` is required unless supplied through subscription. `base_type` is an OQpy variable class or partial variable constructor, not an AST type object; supported families are sized scalar variables, `DurationVar`, `BoolVar`, and `ComplexVar`.

Subscription forms are partial constructors: `ArrayVar[BaseType](...)` pre-fills `base_type`, while `ArrayVar[BaseType, dim1, dim2, ...](...)` pre-fills both `base_type` and `dimensions`. The emitted element type mirrors the OpenQASM type of the base variable class, preserving sized forms such as `IntVar[55]` / `FloatVar[32]` and complex component types such as `ComplexVar[float_(55)]`. Duration arrays with non-I/O initializer values convert initializer elements to duration expressions; `init_expression="input"` emits an input array declaration.

`ArrayVar.__getitem__` returns an `OQIndexExpression` suitable for expressions and assignment targets. Unlike `BitVar`, array indexing does not perform bounds or index-type validation at construction; symbolic and compound index expressions are allowed and lower to indexed OpenQASM forms.

### Component: Assignments and indexed targets

`Program.set(var, value)` accepts `_ClassicalVar` instances, `OQIndexExpression` values returned by `BitVar`/`ArrayVar` indexing, and already-converted AST identifiers. Indexed expressions lower to indexed identifiers before assignment emission. `Program.increment`, `Program.decrement`, and `Program.mod_equals` emit `+=`, `-=`, and `%=`; `Program.mod_equals` requires an `IntVar` target. Assigning `None` as a value is not convertible and raises `TypeError` through the normal AST conversion path.

## Control-flow blocks

OQpy builds structured OpenQASM control flow with context managers that capture statements emitted inside a `with` body and add one compound statement to the surrounding `Program`. The public control-flow symbols are available both from `oqpy.control_flow` and as package-level re-exports: `oqpy.If`, `oqpy.Else`, `oqpy.ForIn`, `oqpy.While`, and `oqpy.Range`.

### Component: Conditional blocks

#### Function: `oqpy.control_flow.If`

**Import Path**: primary tested access `import oqpy; oqpy.control_flow.If(...)`; also supported: `oqpy.If(...)`, `from oqpy.control_flow import If`, and package-star imports.

**Signature:**
```python
@contextlib.contextmanager
def If(program: Program, condition: OQPyExpression) -> Iterator[None]: ...
```

**Behavior:**
- Captures statements emitted in the context body and emits an OpenQASM branching statement: `if (<condition>) { ... }`.
- `condition` is converted through the same AST-conversion path used elsewhere in OQpy; plain booleans such as `True` are accepted, as are OQpy comparison/logical expressions.
- Python `and` / `or` should not be used to combine OQpy expressions, because those operators force Python truth-value conversion of an OQpy expression and raise `RuntimeError` from the expression layer.
- Pending annotations on the surrounding program before entering the block attach to the generated `if` statement. Annotations added inside the block attach to statements inside that branch. If a nested block exits with unapplied annotations, a `UserWarning` is emitted at context exit.

#### Function: `oqpy.control_flow.Else`

**Import Path**: primary tested access `import oqpy; oqpy.control_flow.Else(...)`; also supported: `oqpy.Else(...)`, `from oqpy.control_flow import Else`, and package-star imports.

**Signature:**
```python
@contextlib.contextmanager
def Else(program: Program) -> Iterator[None]: ...
```

**Behavior:**
- Captures statements emitted in the context body and attaches them as the `else` branch for the most recent pending `If` in the same surrounding program state.
- A following emitted statement finalizes a pending `If`; after that point there is no pending branch for `Else` to attach to. Queuing annotations alone does not itself create an executable statement.
- Nested `If`/`Else` pairs attach within their own current scope.

**Raises:**
- `RuntimeError("Else without If.")` when no pending `If` exists in the current scope.

### Component: `for ... in ...` loops

#### Function: `oqpy.control_flow.ForIn`

**Import Path**: primary tested access `import oqpy; oqpy.control_flow.ForIn(...)`; also supported: `oqpy.ForIn(...)`, `from oqpy.control_flow import ForIn`, and package-star imports.

**Signature:**
```python
@contextlib.contextmanager
def ForIn(
    program: Program,
    iterator: Iterable[AstConvertible] | range | AstConvertible,
    identifier_name: Optional[str] = None,
    identifier_type: type[ClassicalVarT] | type[IntVar] = IntVar,
) -> Iterator[ClassicalVarT | IntVar]: ...
```

**Behavior:**
- Creates a loop variable as `identifier_type(name=identifier_name, needs_declaration=False)`, yields it to the `with` body, then emits one `for` loop containing the captured body.
- The OpenQASM loop-variable type is derived from `identifier_type.type_cls()`. Common emitted forms include `for int`, `for float`, `for duration`, and `for angle`.
- Iterator handling is observable and ordered:
  1. Python `range` values emit OpenQASM range syntax with an inclusive printed upper bound, e.g. `range(5)` emits `[0:4]` and `range(1, 1001)` emits `[1:1000]`.
  2. Python and NumPy iterables emit an OpenQASM discrete set. Element order and duplicates are preserved, e.g. `[-1, 1, -1, 1]` emits `{-1, 1, -1, 1}`.
  3. A non-iterable AST-convertible object is converted directly and used as the loop set expression, so a waveform variable `wf` emits `for int m in wf { ... }` rather than being wrapped in braces.
- When `identifier_type is DurationVar`, iterable elements are first coerced to duration expressions, so numeric seconds such as `1e-9` emit as duration literals such as `1.0ns`.
- Pending annotations before the context attach to the generated `for` statement; annotations inside the body remain inside the loop body.

**Raises:**
- `AssertionError` with message `A range can only be looped over an integer.` if `iterator` is a Python `range` and `identifier_type` is not exactly `IntVar`.

### Component: Symbolic range expression

#### Class: `oqpy.control_flow.Range`

**Import Path**: primary tested access `import oqpy; oqpy.control_flow.Range(...)`; also supported: `oqpy.Range(...)`, `from oqpy.control_flow import Range`, and package-star imports.

**Signature:**
```python
class Range:
    def __init__(self, start: AstConvertible, stop: AstConvertible, step: AstConvertible = 1) -> None: ...
    def to_ast(self, program: Program) -> ast.RangeDefinition: ...
```

**Behavior:**
- Represents an AST-convertible OpenQASM range whose `start`, `stop`, and `step` may be symbolic OQpy/OpenQASM-convertible values, not only Python integers.
- It is a general range expression, usable wherever downstream APIs accept a range-like AST node, including `ForIn` iterators and indexed/range-selection contexts such as qubit-register indexing.
- `oqpy.control_flow.Range.to_ast` returns an `openpulse.ast.RangeDefinition`.
- `start` is converted directly.
- `stop` uses Python-`range`-style exclusive semantics: the AST end expression is `stop - 1`. For example, `oqpy.Range(1, i)` emits `[1:i - 1]`, and `q[oqpy.Range(0, i)]` emits an indexed range ending in `i - 1`.
- `step` is omitted only when `step == 1` by normal Python equality; otherwise the converted step is included in the range definition.

### Component: `while` loops

#### Function: `oqpy.control_flow.While`

**Import Path**: primary tested form `from oqpy.control_flow import While`; also supported: `import oqpy; oqpy.While(...)`, `oqpy.control_flow.While(...)`, and package-star imports.

**Signature:**
```python
@contextlib.contextmanager
def While(program: Program, condition: OQPyExpression) -> Iterator[None]: ...
```

**Behavior:**
- Captures statements emitted in the context body and emits one OpenQASM `while (<condition>) { ... }` loop on context exit.
- `condition` is passed through AST conversion, so OQpy comparison expressions and plain boolean literals are accepted in the same way as for `If`.
- Python `and` / `or` on OQpy expressions fail before `While` can build the loop because they require Python boolean conversion of expression objects.
- Pending annotations before the context attach to the generated `while` statement; annotations inside the body remain inside the loop body, and unapplied nested annotations warn when the context exits.

## Quantum registers and gate operations

OQpy’s quantum layer models logical qubits, qubit registers, physical-qubit references, register indexing, and the `Program` operations that emit OpenQASM gate, reset, and measurement statements with standard gate modifiers.

### Component: Quantum variable objects

#### Class: `oqpy.quantum_types.Qubit`

**Import Path:** canonical public forms include `import oqpy` then `oqpy.Qubit(...)` or `oqpy.quantum_types.Qubit(...)`; module-local form `from oqpy.quantum_types import Qubit` is also supported.

**Signature:**
```python
class Qubit(Var):
    def __init__(
        self,
        name: str,
        size: Optional[int] = None,
        needs_declaration: bool = True,
        annotations: Sequence[str | tuple[str, str]] = (),
    ) -> None: ...
```

`oqpy.quantum_types.Qubit` represents either a scalar qubit (`size=None`) or a register (`size` is a positive integer). When auto-declared, it emits `qubit name;` or `qubit[size] name;`; annotations are attached to the declaration. `needs_declaration=False` suppresses declaration tracking for pre-existing operands. A qubit named like `"$0"` is not automatically physical unless `needs_declaration=False`; `Qubit("$0")` is still a normal declaration-tracked variable.

**Identity and ordering:** qubits compare equal by `name`, hash by `name`, and order by `name`. This name-based behavior is part of deterministic gate-control deduplication and output ordering.

**Method: `oqpy.quantum_types.Qubit.to_ast`**
```python
def to_ast(self, prog: Program) -> ast.Expression: ...
```
Registers the qubit with the program’s declaration tracking and returns an identifier expression using `self.name`.

**Indexing:**
```python
def __getitem__(self, index: AstConvertible) -> oqpy.quantum_types.IndexedQubitArray: ...
```
- Only register-valued qubits are subscriptable. If `size is None`, raises `TypeError(f"'{self.name}' is not subscriptable")`.
- The `index` may be a scalar, Python `slice`, or symbolic range-like expression such as `Range(0, i)`. The returned wrapper is accepted by `Program.gate` as a target.
- Register size `0` is rejected when declarations are emitted, raising `ValueError("The size of the qubit register cannot be zero.")`.

#### Supporting wrapper: `oqpy.quantum_types.IndexedQubitArray`

`oqpy.quantum_types.IndexedQubitArray` is normally obtained from `Qubit.__getitem__`; it is not a top-level `oqpy` re-export. It stores the parent register and the scalar/slice/range index. `oqpy.quantum_types.IndexedQubitArray.to_ast` lowers the access to an indexed identifier whose base is the parent qubit identifier and whose single index selection is the converted index expression. User-visible emitted forms include `q[0]`, `q[0:1:1]`, `q[0:1]`, `q[0:]`, `q[:1]`, `q[:]`, `q[0:i - 1]`, and `q[i:j:i - 1]`; slice stops follow OpenQASM’s inclusive-end syntax by converting Python’s exclusive stop to `stop - 1`.

#### Class: `oqpy.quantum_types.PhysicalQubits`

**Import Path:** `from oqpy.quantum_types import PhysicalQubits`; also `import oqpy` then `oqpy.PhysicalQubits[...]` or `oqpy.quantum_types.PhysicalQubits[...]`.

**Signature:**
```python
class PhysicalQubits:
    def __class_getitem__(cls, item: int) -> Qubit: ...
```

`oqpy.quantum_types.PhysicalQubits[n]` returns `Qubit(f"${n}", needs_declaration=False)`, producing OpenQASM physical-qubit operands such as `$0` without declarations. The index must be an `int`; non-integer access, including slices such as `PhysicalQubits[0:1]`, raises `AssertionError`.

### Component: Program quantum operations

**Import Path:** `from oqpy import Program` or `from oqpy.program import Program`.

#### Method: `oqpy.program.Program.gate`
```python
def gate(
    self,
    qubits: AstConvertible | Iterable[AstConvertible],
    name: str,
    *args: Any,
    control: oqpy.quantum_types.Qubit | Iterable[oqpy.quantum_types.Qubit] | None = None,
    neg_control: oqpy.quantum_types.Qubit | Iterable[oqpy.quantum_types.Qubit] | None = None,
    inv: bool = False,
    exp: AstConvertible = 1,
) -> Program: ...
```
Adds a quantum gate application and returns `self`. A single `Qubit` or `IndexedQubitArray` target is normalized to a one-element target list; any other iterable is treated as the complete target list. Positional `*args` become gate parameters.

Modifier behavior is deterministic:
- `control` and `neg_control` accept one `Qubit` or an iterable of `Qubit`s; each set is deduplicated and sorted by qubit name before emission.
- Modifier order is always `ctrl`, then `negctrl`, then `inv`, then `pow`.
- Multiple controls emit `ctrl(n)` or `negctrl(n)`; a single control emits `ctrl` or `negctrl` without an argument.
- `inv=True` emits `inv`.
- `pow(...)` is emitted only when `exp` is an `OQPyExpression` or a `float` not equal to `1.0`; the default integer `1` emits no `pow` modifier.
- Reusing the same qubit both as a positive and negative control, or as a control/negative-control and a target, raises `ValueError`.

Representative output forms are `ctrl @ t $1, $2;`, `negctrl @ x $1, $2;`, `inv @ rz $3;`, `pow(0.5) @ t $2;`, `inv @ pow(i / 2) @ x $0;`, and combined modifiers such as `ctrl(2) @ negctrl(3) @ inv @ pow(0.5) @ x ...;`.

#### Method: `oqpy.program.Program.reset`
```python
def reset(self, qubit: oqpy.quantum_types.Qubit) -> Program: ...
```
Emits `reset <qubit>;`, registers the qubit through its AST conversion, and returns `self`.

#### Method: `oqpy.program.Program.measure`
```python
def measure(
    self,
    qubit: oqpy.quantum_types.Qubit,
    output_location: oqpy.classical_types.BitVar | None = None,
) -> Program: ...
```
Emits a measurement of a `Qubit` by name and returns `self`. With `output_location`, output is assigned, e.g. `c = measure $0;`; without it, output is `measure $0;`. This method is a `Qubit` API, not a general indexed-register measurement API.

### Component: Reusable gate definitions

**Import Path:** primary top-level form `import oqpy` then `oqpy.gate(...)`; module-local form `from oqpy.quantum_types import gate` is also supported.

**Signature:**
```python
@contextlib.contextmanager
def gate(
    program: Program,
    qubits: Qubit | list[Qubit],
    name: str,
    arguments: Optional[list[AstConvertible]] = None,
    declare_here: bool = False,
) -> Iterator[None] | Iterator[AngleVar] | Iterator[list[AngleVar]]: ...
```

Defines a reusable OpenQASM `gate` body over formal `Qubit` operands. A single `Qubit` is treated as a one-element qubit list; unsupported `qubits` values such as `None` fail with `TypeError`. `arguments`, when provided, must contain `AngleVar` instances; any other argument type raises `ValueError(arg, "Gates only support args of type AngleVar.")`. Yielded angle variables are formal gate parameters and are not separately auto-declared in the body. The context yields `None`, one `AngleVar`, or a list of `AngleVar`s depending on parameter count. With `declare_here=False`, the definition is registered for later emission when used; with `declare_here=True`, the definition is inserted immediately and marked already declared.

## Gate and calibration definitions

OQpy provides context managers for defining reusable OpenQASM `gate` bodies, hardware-specific `defcal` bodies, and explicit `cal { ... }` blocks inside an `oqpy.Program`. These APIs capture statements emitted inside a Python `with` block and register or append the corresponding OpenQASM/OpenPulse definition in the correct program location.

### Component: Public import forms

The three direct interfaces are exported from `oqpy.quantum_types` and re-exported at package top level through `oqpy.__init__`.

- **Import Path**: `from oqpy.quantum_types import gate, defcal, Cal`
- **Supported top-level access**: `import oqpy; oqpy.gate(...)`, `oqpy.defcal(...)`, `oqpy.Cal(...)`
- **Supported module attribute access**: `import oqpy; oqpy.quantum_types.gate(...)`, `oqpy.quantum_types.defcal(...)`, `oqpy.quantum_types.Cal(...)`

### Component: Gate definition context manager

#### Function: `oqpy.quantum_types.gate`

**Import Path**: `from oqpy.quantum_types import gate`; also `import oqpy; oqpy.gate(...)`

**Signature:**
```python
@contextlib.contextmanager
def gate(
    program: Program,
    qubits: Qubit | list[Qubit],
    name: str,
    arguments: list[AstConvertible] | None = None,
    declare_here: bool = False,
) -> Iterator[None] | Iterator[AngleVar] | Iterator[list[AngleVar]]: ...
```

**Parameters and behavior:**
- `program` is the target `oqpy.Program`.
- `qubits` names the formal qubit parameters of the gate. A single `Qubit` is normalized to a one-element list; otherwise pass a list of `Qubit` objects. Invalid values such as `None` raise `TypeError` during definition construction.
- `name` is the gate definition name.
- `arguments` is optional, but every supplied item must be an `oqpy.classical_types.AngleVar`. Non-`AngleVar` arguments raise `ValueError(arg, "Gates only support args of type AngleVar.")`.
- `declare_here=False` registers the gate definition for the program’s deferred gate-definition section. During `to_ast()` / `to_qasm()`, deferred gate definitions are emitted before the main body, in registry insertion order, excluding definitions that have already been declared inline.
- `declare_here=True` appends the `gate ... { ... }` definition as a statement at the current body position when the context exits and marks it declared so it is not duplicated later in the deferred definition section.

**Yielded value:**
- No angle parameters: yields `None`.
- One angle parameter: yields that same `AngleVar` instance.
- Multiple angle parameters: yields a `list[AngleVar]` containing the same instances in the original order.

**Output contract:**
Angle parameters appear only in the gate signature and uses inside the gate body; they are not separately emitted as classical declarations. The generated signature uses parameter names and formal qubit names, for example `gate u(alpha, beta, gamma) q { ... }` or `gate cnot q, r { ... }`. Statements emitted inside the context become the body of the `QuantumGateDefinition`.

### Component: Calibration definition context manager

#### Function: `oqpy.quantum_types.defcal`

**Import Path**: `from oqpy.quantum_types import defcal`; also `import oqpy; oqpy.defcal(...)`

**Signature:**
```python
@contextlib.contextmanager
def defcal(
    program: Program,
    qubits: Qubit | list[Qubit],
    name: str,
    arguments: list[AstConvertible] | None = None,
    return_type: ast.ClassicalType | None = None,
) -> Iterator[None] | Iterator[_ClassicalVar] | Iterator[list[_ClassicalVar]]: ...
```

**Parameters and behavior:**
- `program` is the target `oqpy.Program`.
- `qubits` is a single `Qubit` or a list of `Qubit` objects; a single `Qubit` is normalized to a one-element list. Physical qubits such as `PhysicalQubits[2]` therefore print as `$2` in the signature.
- `name` is the calibration name.
- `arguments` may mix classical variable parameters and literal/symbolic specialization arguments:
  - `_ClassicalVar` instances such as `AngleVar` or `FloatVar` become typed calibration parameters, e.g. `angle[32] theta` or `float[64] phi`.
  - Non-variable arguments are converted to AST expressions and included in the `defcal` signature as emitted QASM text, e.g. `pi / 3`, `pi / 2`, or `10`.
- `return_type` must be `None` or an `openpulse.ast.ClassicalType` instance. Invalid values raise `AssertionError`. A valid value such as `oqpy.bit` emits a return annotation like `-> bit`.

**Yielded value:**
Only `_ClassicalVar` arguments are yielded, preserving their original order and excluding literal/symbolic specialization arguments:
- no variable arguments: yields `None`;
- one variable argument: yields that variable object;
- multiple variable arguments: yields `list[_ClassicalVar]`.

**Placement and registry contract:**
On context exit, `oqpy.quantum_types.defcal` appends one `defcal ... { ... }` statement immediately at the current program body position and also stores the resulting calibration definition in `Program.defcals`. The observable mapping key schema is:

```python
(tuple(qubit_names), name, tuple(rendered_signature_parts))
```

where `qubit_names` are strings such as `"$2"`, and `rendered_signature_parts` are the emitted QASM forms of each signature argument, such as `"angle[32] theta"`, `"float[64] phi"`, `"pi / 2"`, or `"10"`. Examples of valid keys include `(("$2",), "rx", ("angle[32] theta",))`, `(("$2",), "rx", ("pi / 3",))`, and `(("$1", "$2"), "xy", ("angle[32] theta", "float[64] phi", "10"))`.

Variable parameters appear only as calibration parameters, not as separate declarations. `Program.__add__` and `+=` preserve and merge `Program.defcals`, enabling calibration-only programs to be combined with experiment programs.

### Component: Explicit calibration blocks

#### Function: `oqpy.quantum_types.Cal`

**Import Path**: `from oqpy.quantum_types import Cal`; also `import oqpy; oqpy.Cal(...)`

**Signature:**
```python
@contextlib.contextmanager
def Cal(program: Program) -> Iterator[None]: ...
```

**Behavior:**
`Cal` captures every statement emitted inside the `with` body and appends exactly one `cal { ... }` statement at the current program position when the context exits. The body may contain declarations, pulse calls, loops, delays, or other valid statements; they remain nested inside that single calibration block.

`Cal` itself does not merge calibration blocks. Later emission with `Program.to_ast(..., encal_declarations=True)` or `Program.to_qasm(..., encal_declarations=True)` adds `defcalgrammar "openpulse";` and runs the program-level calibration-block merge pass, so adjacent calibration statements may print as one combined `cal` region only during that emission step.

## Pulse resources and pulse instructions

OQpy’s pulse layer exposes OpenPulse resource variables for ports, frames, and waveforms, and `Program` methods that emit pulse playback, acquisition, synchronization, delay, and frame-parameter update instructions while reusing the normal declaration and expression-conversion machinery.

### Component: Public pulse resource types

#### Class: `oqpy.pulse.PortVar`

**Import Path**: primary tested access is `import oqpy` then `oqpy.pulse.PortVar`; also supported are `from oqpy.pulse import PortVar` and the top-level re-export `oqpy.PortVar`.

**Signature:**
```python
class PortVar(_ClassicalVar):
    def __init__(self, name: str | None = None, **kwargs: Any) -> None: ...
```

`oqpy.pulse.PortVar` represents an OpenPulse `port` variable. `PortVar("p1")` or `PortVar(name="p1")` declares as `port p1;`. Omitting `name` is valid and uses the inherited generated-name behavior. Inherited declaration options such as `needs_declaration`, `annotations`, and `init_expression` must be accepted; for example `PortVar(name="my_port", init_expression="input")` emits `input port my_port;`. Port variables are ordinary OQpy variables for declaration tracking and conflict checks.

#### Class: `oqpy.pulse.WaveformVar`

**Import Path**: primary tested access is `import oqpy` then `oqpy.pulse.WaveformVar`; also supported are `from oqpy.pulse import WaveformVar` and the top-level re-export `oqpy.WaveformVar`.

**Signature:**
```python
class WaveformVar(_ClassicalVar):
    def __init__(
        self,
        init_expression: AstConvertible | Literal["input", "output"] | None = None,
        name: str | None = None,
        **kwargs: Any,
    ) -> None: ...
```

`oqpy.pulse.WaveformVar` represents an OpenPulse `waveform` variable. It may be uninitialized, initialized from a waveform-producing expression, initialized from iterable sample data, or declared as I/O using the inherited string sentinels. `WaveformVar("input", name="wf")` emits `input waveform wf;`, while `WaveformVar(generator_call, "kernel")` emits `waveform kernel = generator_call(...);`.

Iterable initializers are converted using the general expression-to-AST rules, so lists, tuples, and NumPy arrays of integer, float, complex, or mixed numeric values emit discrete waveform literals. Representative forms include `waveform wfm_int = {1, 0, 4, -1};`, `waveform wfm_complex = {1.0 + 2.0im, 3.2 - 1.2im, -2.1im, 1.0};`, and inline playback such as `play(frame, {1, 1, 0, 0});`. Only named `WaveformVar` instances are tracked by `Program.waveform_vars`; inline waveform literals are not.

#### Class: `oqpy.pulse.FrameVar`

**Import Path**: primary tested access is `import oqpy` then `oqpy.pulse.FrameVar`; also supported are `from oqpy.pulse import FrameVar` and the top-level re-export `oqpy.FrameVar`.

**Signature:**
```python
class FrameVar(_ClassicalVar):
    def __init__(
        self,
        port: PortVar | None = None,
        frequency: AstConvertible | None = None,
        phase: AstConvertible = 0,
        name: str | None = None,
        needs_declaration: bool = True,
        annotations: Sequence[str | tuple[str, str]] = (),
    ) -> None: ...
```

`oqpy.pulse.FrameVar` represents an OpenPulse `frame` variable. `FrameVar(name="f1")` is valid and emits an uninitialized declaration `frame f1;`. `FrameVar(port, frequency, phase=0, name="f1")` emits an initialized declaration using `newframe`, for example `frame f1 = newframe(p1, 5000000000.0, 0);`. The constructor requires `port` and `frequency` to be provided together or omitted together; providing exactly one raises `ValueError("Must declare both port and frequency or neither.")`.

Frames participate in expression matching and variable declaration tracking like other OQpy variables. Deep-copied equivalent frames match; frames with different ports or frequencies do not.

### Component: Pulse instruction methods on `Program`

**Import Path**: `from oqpy.program import Program` or top-level `oqpy.Program`.

All methods below mutate the program and return the same `Program` instance for chaining unless otherwise noted.

#### Playback and acquisition

```python
Program.play(self, frame: AstConvertible, waveform: AstConvertible) -> Program
Program.capture(self, frame: AstConvertible, kernel: AstConvertible) -> Program
```

`play` emits `play(frame, waveform);`; `capture` emits `capture(frame, kernel);`. The waveform/kernel operand may be a `WaveformVar`, a waveform-generator call expression, or an inline iterable literal that general AST conversion can lower.

#### Delay and synchronization

```python
Program.delay(
    self,
    time: AstConvertible,
    qubits_or_frames: AstConvertible | Iterable[AstConvertible] = (),
) -> Program
Program.barrier(self, qubits_or_frames: Iterable[AstConvertible]) -> Program
```

`delay` emits `delay[duration] targets;`. A non-iterable target is normalized to a one-element target list; the default empty tuple emits a delay with no explicit target. Numeric `time` values are converted to duration literals with nonnegative validation, duration expressions are accepted, and numeric expressions are promoted through the shared timing conversion rules. A negative numeric literal raises `ValueError("Expected a non-negative duration, but got {time}")`. Examples include `delay[200.0us] f1, f2;` and `delay[d] my_frame;`.

`barrier` requires an iterable of qubit/frame-like AST-convertible operands and emits `barrier a, b, c;`. It does not perform single-target normalization; pass a one-element iterable for a single target. Frames and qubits are both valid targets when they can be converted to AST operands.

#### Frame parameter updates

```python
Program.set_phase(self, frame: AstConvertible, phase: AstConvertible) -> Program
Program.shift_phase(self, frame: AstConvertible, phase: AstConvertible) -> Program
Program.set_frequency(self, frame: AstConvertible, freq: AstConvertible) -> Program
Program.shift_frequency(self, frame: AstConvertible, freq: AstConvertible) -> Program
Program.set_scale(self, frame: AstConvertible, scale: AstConvertible) -> Program
Program.shift_scale(self, frame: AstConvertible, scale: AstConvertible) -> Program
```

These methods emit the corresponding OpenPulse calls: `set_phase`, `shift_phase`, `set_frequency`, `shift_frequency`, `set_scale`, and `shift_scale`. The documented calling convention is `(frame, value)`, producing output such as `set_frequency(framename, 1100000000.0);`, `shift_frequency(framename, 200000000.0);`, `set_scale(q0_transmon_xy_frame, -0.2);`, and `shift_scale(q0_transmon_xy_frame, 0.004);`.

The methods are positional wrappers: the first argument is emitted as the first call operand, and the second argument is passed through duration-to-float coercion before being emitted as the second operand. This means OQpy does not validate that the first operand is actually a frame; calls such as `set_phase(phi, my_frame);` and `shift_phase(phases[idx], my_frame);` can be produced by supplying those operands in that order. When the value operand is duration-typed, it is divided by `1s` before emission, for example `shift_phase(f1, d * 10000.0 / 1s);`.

### Component: Declaration, calibration, and resource tracking

`oqpy.pulse.PortVar`, `oqpy.pulse.FrameVar`, and `oqpy.pulse.WaveformVar` are the OpenPulse resource variable types recognized by declaration handling. `Program.declare(..., encal=True)` wraps declarations of these resource types in `cal { ... }` blocks, while other declarations remain ordinary OpenQASM declarations. `Program.to_ast(..., encal_declarations=True)` / `to_qasm(..., encal_declarations=True)` also group OpenPulse resource declarations and OpenPulse-typed externs into calibration blocks and prepend `defcalgrammar "openpulse";`.

`Program.frame_vars` and `Program.waveform_vars` are ordered iterators over referenced or declared `FrameVar` and `WaveformVar` objects. Tracking happens when a variable is declared or when it is converted while building a statement, before final emission. The iteration order is declared variables first in declaration order, followed by undeclared referenced variables in first-reference order; inline waveform literals and waveform-generator calls that are not stored in a `WaveformVar` are not yielded. These iterators use the same variable identity and conflict rules as the rest of `Program`, so pulse resources should not be managed in a separate registry.

## Timing and duration handling

OQpy’s timing layer turns Python numeric time values into OpenQASM/OpenPulse duration expressions, preserves duration typing during arithmetic and assignment, and provides boxed scheduling regions with optional fixed durations.

### Component: Duration literals and coercion

#### Class: `oqpy.timing.OQDurationLiteral`

**Import Path:** primary `from oqpy.timing import OQDurationLiteral`; also accessible after `import oqpy` as `oqpy.timing.OQDurationLiteral`. It is not a top-level `oqpy.OQDurationLiteral` export.

**Signature:**
```python
class OQDurationLiteral(OQPyExpression):
    def __init__(self, duration_seconds: float) -> None: ...
    def to_ast(self, program: Program) -> ast.DurationLiteral: ...
```

`oqpy.timing.OQDurationLiteral` represents a duration literal stored in seconds on `duration_seconds`. Its expression `type` is `openpulse.ast.DurationType()`, so it participates in duration-typed expression rules.

**Method: `oqpy.timing.OQDurationLiteral.to_ast`**
- Returns an `openpulse.ast.DurationLiteral` / `openqasm3.ast.DurationLiteral`.
- Unit selection is deterministic from the stored `duration_seconds` value:
  - `s` when `duration_seconds >= 1`
  - `ms` when `duration_seconds >= 1e-3`
  - `us` when `duration_seconds >= 1e-6`
  - `ns` otherwise
- The numeric literal is scaled to the chosen unit and rounded using the program duration precision, `Program.DURATION_MAX_DIGITS == 12`.
- `OQDurationLiteral` itself does not reject negative values. Negative values follow the same threshold rules; for example, a small negative duration falls through to the `ns` unit branch.
- Observable formatted examples include `1s`, `1.0ms`, `50.0ns`, and `0.0ns` for corresponding second-valued inputs.

Duration literals can be combined with expression operators. Multiplication by a scalar keeps a duration-typed expression; division of one duration by another produces a unitless expression suitable for frame-update APIs.

#### Function: `oqpy.timing.convert_float_to_duration`

**Import Path:** primary tested/public forms are `from oqpy.timing import convert_float_to_duration`, `import oqpy; oqpy.convert_float_to_duration(...)`, and `import oqpy; oqpy.timing.convert_float_to_duration(...)`.

**Signature:**
```python
def convert_float_to_duration(
    time: AstConvertible,
    require_nonnegative: bool = False,
) -> HasToAst: ...
```

Converts values intended to be OpenQASM durations into duration-capable objects.

**Conversion contract:**
1. If `time` has `_to_oqpy_expression()`, call it and continue with the result.
2. If the resulting value has `_to_cached_oqpy_expression()`, call it directly and continue with the result. This function has no `Program` parameter and does not perform program expression-cache management.
3. If the value is a Python `float` or `int`, optionally enforce nonnegativity, then return `oqpy.timing.OQDurationLiteral(time)`.
4. If the value is an `OQPyExpression` whose `type` is `ast.UintType`, `ast.IntType`, or `ast.FloatType`, return a duration-valued expression equivalent to multiplying that expression by a one-second `OQDurationLiteral(1)`.
5. If the value is an `OQPyExpression` whose `type` is already `ast.DurationType`, return that same expression unchanged.
6. Any remaining object with a `to_ast` attribute is returned unchanged by identity. This pass-through applies even to arbitrary `HasToAst`-style objects.
7. Otherwise raise `TypeError`.

**Raises:**
- `ValueError` when `require_nonnegative=True` and a known numeric literal is negative, with exact message `Expected a non-negative duration, but got {time}`.
- `TypeError` for an `OQPyExpression` whose type is neither duration nor numeric, with exact message `Cannot convert expression with type {time.type} to duration`.
- `TypeError` for unsupported inputs, with message `Expected either float, int, HasToAst or ExpressionConverible: Got {type(time)}`.

This function is used by duration-sensitive APIs such as `Program.delay(...)`, `DurationVar` initialization/assignment, duration arrays, duration loop values, extern arguments declared as `duration`, and `oqpy.timing.Box` durations.

#### Function: `oqpy.timing.make_duration`

**Import Path:** primary tested/public forms are `from oqpy.timing import make_duration`, `import oqpy; oqpy.make_duration(...)`, and `import oqpy; oqpy.timing.make_duration(...)`.

**Signature:**
```python
def make_duration(time: AstConvertible) -> HasToAst: ...
```

Deprecated alias for `oqpy.timing.convert_float_to_duration(time)`. It first emits
`warnings.warn("make_duration name is deprecated in favor of convert_float_to_duration", DeprecationWarning, stacklevel=2)`, then returns the delegated conversion result.

### Component: Boxed timing regions

#### Function: `oqpy.timing.Box`

**Import Path:** primary `from oqpy.timing import Box`; also supported as `import oqpy; oqpy.Box(...)` and `import oqpy; oqpy.timing.Box(...)`.

**Signature:**
```python
@contextlib.contextmanager
def Box(program: Program, duration: AstConvertible | None = None) -> Iterator[None]: ...
```

`oqpy.timing.Box` is a context manager for emitting one OpenQASM `box` statement containing all statements added inside the `with` block. The context manager yields `None`, mutates the supplied `Program`, and appends the boxed statement to the outer program when the context exits.

**Parameters:**
- `program`: the `oqpy.program.Program` that receives the boxed timing region.
- `duration`: optional fixed box duration. When not `None`, it is normalized with `oqpy.timing.convert_float_to_duration(duration, require_nonnegative=True)` before being attached to the box.

**Behavior and emitted forms:**
- `with Box(prog, 500e-9): ...` emits a fixed-duration region like `box[500.0ns] { ... }`.
- `with Box(prog): ...` emits an unconstrained region like `box { ... }`.
- The outer program receives exactly one boxed statement for the enclosed body after the context exits; statements inside the body remain ordered inside that box.
- Pending annotations on the outer program before entering `Box` apply to the generated `box` statement. Annotations created inside the context apply to statements inside the box body according to normal annotation rules.

**Raises:**
- `ValueError` if `duration` is a negative numeric literal, with the same message as `convert_float_to_duration`, for example `Expected a non-negative duration, but got -4e-09`.

### Component: Duration-aware expression interoperability

Duration-aware arithmetic is shared across modules: duration-typed `+` and `-` expressions coerce numeric operands through `oqpy.timing.convert_float_to_duration`, while numeric expressions passed where a duration is required are promoted by multiplying by a one-second duration literal. Conversely, pulse frame-update methods such as `set_phase`, `shift_phase`, `set_frequency`, `shift_frequency`, `set_scale`, and `shift_scale` consume duration-typed expressions by converting them to unitless expressions equivalent to division by a one-second duration. This preserves outputs such as `delay[v * 1e-07 * 1s] f1;` and `shift_phase(f1, d * 10000.0 / 1s);` for mixed float/duration expressions.

## Subroutines and extern interfaces

OQpy’s subroutine and extern layer defines reusable OpenQASM `def` bodies from typed Python callables, declares external functions with OpenQASM/OpenPulse signatures, and provides waveform-generator callables that register their required `extern` declarations when their calls are lowered into a `Program`.

### Component: Public import forms and extern arguments

#### Class: `oqpy.subroutines.OQPyArgument`

**Import Path:** primary tested/public forms: `import oqpy` then `oqpy.subroutines.OQPyArgument`; also available as `oqpy.OQPyArgument` and `from oqpy.subroutines import OQPyArgument`.

**Signature:**
```python
@dataclass
class OQPyArgument:
    name: str
    dtype: ast.ClassicalType
    access: Literal["readonly", "mutable"] | None = None
    def unzip(self) -> tuple[str, ast.ClassicalType, ast.AccessControl | None]: ...
```

`OQPyArgument` describes one extern parameter when a type must be paired with an optional access modifier. `unzip()` returns `(name, dtype, access_enum_or_none)`. Non-`None` access strings are resolved with `ast.AccessControl[self.access]`; there is no separate custom validation layer. `access=None` emits no access modifier, while values such as `"readonly"` support signatures like `readonly array[int[32], #dim=1]`.

### Component: Decorated OpenQASM subroutines

#### Function: `oqpy.subroutines.subroutine`

**Import Path:** primary tested/public forms: `import oqpy` then `oqpy.subroutine`; also available as `oqpy.subroutines.subroutine` and `from oqpy.subroutines import subroutine`.

**Signature:**
```python
def subroutine(
    func: Callable[[oqpy.Program, VarArg(AstConvertible)], AstConvertible | None],
    annotations: Sequence[str | tuple[str, str]] = (),
) -> Callable[[oqpy.Program, VarArg(AstConvertible)], OQFunctionCall]: ...
```

May be used as `@subroutine` or `@subroutine(annotations=...)`. The Python function must take a `Program` as its first parameter. Every later parameter must be annotated with an OQpy variable type: an `_ClassicalVar` subclass, `Qubit`, or a supported `ArrayVar[...]` annotation produced by partial application. The returned wrapper is called with the caller program first, e.g. `call = multiply(prog, y, 3)`, and returns an `oqpy.classical_types.OQFunctionCall`; it does not itself add a statement unless that call is passed to `Program.set`, `Program.do_expression`, `Program.returns`, a waveform initializer, or another AST-converting context.

**Return type rules:** if the Python body returns an `OQPyExpression`, OQpy appends a `return` statement and uses that expression’s `.type`. If the body returns `None`, the subroutine is void unless the function has a classical OQpy return annotation, in which case that annotation sets the declared return type. Explicit `prog.returns(...)` statements inside a body are allowed with a `None` Python return; the decorator still chooses the declared return type only from the Python return value and optional return annotation.

**Wrapper and declaration behavior:** the wrapper stores call arguments in an `.args` dict keyed by declared parameter names. It does not perform runtime arity or type validation; parameter names are zipped with the provided `*args`. Calling a wrapper propagates any subroutines, externs, and defcals captured while building its body into the caller program, so nested subroutine dependencies can be emitted before dependents. The wrapper has a `subroutine_declaration` attribute `(name, statement)`; `Program.declare([decorated_fn])` inserts that definition at the declaration point and marks it as already declared, while otherwise used subroutines are auto-prepended during emission.

**Raises:**
- `ValueError(f"No type hint provided for {argname} on subroutine {name}.")` for an unannotated non-program parameter.
- `ValueError(f"Type hint for {argname} on subroutine {name} is not an oqpy variable type.")` for an unsupported parameter annotation.
- `ValueError(f"Type hint for return variable on subroutine {name} is not an oqpy classical type.")` for an unsupported return annotation when the Python return is `None`.
- `ValueError("Output type of subroutine {name} was neither oqpy expression nor None.")` when the Python body returns a non-`OQPyExpression`, non-`None` object; the `{name}` text is literal.

### Component: Extern declarations and waveform generators

#### Function: `oqpy.subroutines.declare_extern`

**Import Path:** primary tested/public forms: `import oqpy` then `oqpy.declare_extern`; also available as `oqpy.subroutines.declare_extern` and `from oqpy.subroutines import declare_extern`.

**Signature:**
```python
def declare_extern(
    name: str,
    args: list[tuple[str, ast.ClassicalType] | OQPyArgument],
    return_type: Optional[ast.ClassicalType] = None,
    annotations: Sequence[str | tuple[str, str]] = (),
) -> Callable[..., OQFunctionCall]: ...
```

Creates an extern prototype and returns a Python callable that constructs `OQFunctionCall` expressions. Each arg specification is either `(arg_name, arg_type)` or an `OQPyArgument`; any other entry raises generic `Exception(f"Argument {arg} should have a proper type")`. The emitted `extern` declaration uses only types and access modifiers, not parameter names, e.g. `extern arctan(float[32], float[32]) -> float[32];`; names are retained for Python keyword binding and for the returned call object’s `.args` dict.

**Returned callable behavior:** positional and keyword arguments are merged into declaration order. The total number of supplied positional plus keyword arguments must equal the declared count, otherwise `TypeError(f"{name}() takes {len(args)} positional arguments but {len(new_args)} were given.")` is raised. Unknown keywords raise `TypeError(f"{name}() got an unexpected keyword argument '{k}'.")`. A keyword that also fills a positional slot raises `TypeError(f"{name}() got multiple values for argument '{k}'.")`. For parameters whose declared type is exactly `ast.DurationType`, numeric positional and keyword values are converted with duration coercion before being stored.

The returned `OQFunctionCall` carries the extern declaration. The declaration is registered only when the call is converted to AST/QASM. `Program.to_qasm(include_externs=True)` emits used externs; with `encal_declarations=True`, externs involving OpenPulse `port`, `frame`, or `waveform` types are placed in calibration blocks while ordinary classical externs remain top-level.

#### Function: `oqpy.subroutines.declare_waveform_generator`

**Import Path:** primary tested/public forms: `import oqpy` then `oqpy.declare_waveform_generator`; also available as `from oqpy import declare_waveform_generator`, `oqpy.subroutines.declare_waveform_generator`, and `from oqpy.subroutines import declare_waveform_generator`.

**Signature:**
```python
def declare_waveform_generator(
    name: str,
    argtypes: list[tuple[str, ast.ClassicalType] | OQPyArgument],
    annotations: Sequence[str | tuple[str, str]] = (),
) -> Callable[..., OQFunctionCall]: ...
```

Declares a waveform-producing extern with fixed return type `ast.WaveformType()`. The returned callable follows the same argument binding, `.args` preservation, duration coercion, annotation, and auto-registration behavior as `declare_extern`. Its calls can be used in `WaveformVar(...)`, `Program.play(...)`, `Program.capture(...)`, assignments, and return statements.

### Component: Function-call expression objects

#### Class: `oqpy.classical_types.OQFunctionCall`

**Import Path:** public forms include `from oqpy.classical_types import OQFunctionCall` and, through package re-export, `oqpy.OQFunctionCall`.

**Signature:**
```python
class OQFunctionCall(OQPyExpression):
    def __init__(
        self,
        identifier: str | ast.Identifier,
        args: Iterable[AstConvertible] | dict[Any, AstConvertible],
        return_type: Optional[ast.ClassicalType],
        extern_decl: ast.ExternDeclaration | None = None,
        subroutine_decl: ast.SubroutineDefinition | None = None,
    ) -> None: ...
    def to_ast(self, program: Program) -> ast.Expression: ...
```

`oqpy.classical_types.OQFunctionCall` represents an extern or subroutine call as an expression. A string `identifier` is normalized to `ast.Identifier`; `.identifier`, `.args`, `.type`, `.extern_decl`, and `.subroutine_decl` are stored as observable attributes. `.type` is exactly the supplied `return_type` and may be `None` for void calls. Helpers returned by `declare_extern`, `declare_waveform_generator`, and `subroutine` store `.args` as a dict keyed by declaration parameter names.

`oqpy.classical_types.OQFunctionCall.to_ast` registers attached declarations as a side effect: extern declarations are recorded under the function name in `program.externs`, and subroutine declarations are registered with the program’s subroutine registry. It then returns an `ast.FunctionCall`. If `.args` is a dict, only its values are emitted as call operands, preserving the declaration-order mapping established by the helper that created the call. Constructing an `OQFunctionCall` alone is therefore insufficient for declaration emission; it must be lowered through `oqpy.classical_types.OQFunctionCall.to_ast` by insertion into a program statement or expression context.

## Declaration management and annotations

OQpy’s declaration layer turns a partially built `Program` into valid OpenQASM/OpenPulse by tracking referenced-but-undeclared objects, inserting declarations and reusable definitions at emission time, preserving statement annotations, and grouping calibration-only declarations when requested.

### Component: Program declaration tracking and emission

**Import Path**: `from oqpy.program import Program`; also re-exported as `from oqpy import Program` / `oqpy.Program`.

#### Class: `oqpy.program.Program`

```python
class Program:
    def declare(
        self,
        variables: list[Var] | Var,
        to_beginning: bool = False,
        encal: bool = False,
    ) -> Program: ...

    def autodeclare(self, encal: bool = False) -> None: ...

    def to_ast(
        self,
        encal: bool = False,
        include_externs: bool = True,
        ignore_needs_declaration: bool = False,
        encal_declarations: bool = False,
    ) -> ast.Program: ...

    def to_qasm(
        self,
        encal: bool = False,
        include_externs: bool = True,
        ignore_needs_declaration: bool = False,
        encal_declarations: bool = False,
    ) -> str: ...
```

`Program` exposes two declaration-tracking dictionaries that may be inspected by callers: `declared_vars` and `undeclared_vars`, keyed by variable name. Other registries are used internally for subroutines, gates, externs, and defcals so that referenced definitions can be emitted once in the correct location. Registering a different, non-matching variable with an existing name raises `RuntimeError(f"Program has conflicting variables with name {name}")`.

**`declare(...)` behavior**
- Accepts a single classical variable or `Qubit`, which is normalized to a one-element list. Otherwise, `variables` must already be a `list`; arbitrary non-list iterables are not normalized.
- A list may contain normal declaration objects and callable subroutine wrappers carrying `subroutine_declaration`. Such callables are marked as already declared and their definition is inserted at the declaration point.
- `to_beginning=False` appends declarations at the current program position. `to_beginning=True` inserts them at the beginning of the current statement body.
- With `encal=True`, `PortVar`, `FrameVar`, and `WaveformVar` declarations are collected into one `cal { ... }` block. Non-OpenPulse declarations stay outside that block.
- Ordering is observable: non-OpenPulse declarations preserve caller list order. When hoisted with `to_beginning=True`, OQpy reverses only the non-OpenPulse declaration list before repeated front insertion so the final beginning-of-body order is still the caller order. If `encal=True` and OpenPulse variables are present, their single `cal` block preserves their relative order; for normal insertion it follows the non-OpenPulse declarations, while for hoisting it is placed before the hoisted non-OpenPulse declarations.

**`autodeclare(...)` behavior**
- Mutates the `Program` object it is called on.
- Repeatedly declares every currently undeclared variable whose internal `_needs_declaration` flag is true until none remain, using `declare(..., to_beginning=True, encal=encal)`.
- `Program.to_ast()` and `Program.to_qasm()` perform this mutation only on a copied program, leaving the original program body, `declared_vars`, and `undeclared_vars` unchanged.

**Emission ordering and options**
- Unless `ignore_needs_declaration=True`, undeclared variables needing declarations are hoisted into the copied body before the final AST is assembled.
- The final top-level statement order is: extern declarations if `include_externs=True`, then undeclared subroutine definitions, then undeclared gate definitions, then the program body.
- `encal=True` wraps that final statement list in one top-level `cal { ... }` block.
- `encal_declarations=True` additionally prepends `defcalgrammar "openpulse";`, asks autodeclaration to wrap OpenPulse variable declarations in calibration blocks, and merges adjacent `cal` blocks recursively in emitted top-level and nested statement bodies.
- Under `encal_declarations=True`, externs whose argument type or return type is `port`, `frame`, or `waveform` are grouped into a calibration block; other externs remain at top level. Top-level externs appear before the calibration extern block, preserving relative order within each group.

`Program.frame_vars` and `Program.waveform_vars` iterate over tracked declared variables first and then undeclared-only variables, preserving dictionary insertion order within those groups.

### Component: annotations and annotation conversion

**Import Path**: `from oqpy.program import Program`; `from oqpy.base import make_annotations`.

#### Method: `Program.annotate`

```python
def annotate(self, keyword: str, command: Optional[str] = None) -> Program: ...
```

Queues an annotation on the current program state for the next emitted AST statement in that same state. Multiple annotations stack in FIFO order and are all consumed by the next statement, including declarations and compound statements such as `if` and `for`. After attachment, the pending annotation list is cleared. `keyword` and `command` are separate arguments; tuple-style annotation specifications are handled by `make_annotations`, not by `annotate`.

If a nested context is closed with pending annotations, or if `to_ast()` / `to_qasm()` is called while the top-level state still has pending annotations, OQpy emits a `UserWarning` with message format:

```text
Annotation(s) {state.annotations} not applied to any statement
```

where `{state.annotations}` is the Python list representation of the unapplied `ast.Annotation` objects.

#### Function: `oqpy.base.make_annotations`

```python
def make_annotations(vals: Sequence[str | tuple[str, str]]) -> list[ast.Annotation]: ...
```

Converts declaration annotation specifications into AST annotations. A string becomes `@keyword`; a two-item `(keyword, command)` tuple becomes `@keyword command`. Non-string values are unpacked as two items, so normal Python unpacking errors propagate for malformed values. Declaration-producing APIs use this helper for variable, qubit, pulse-resource, subroutine, and extern annotations; statement-level annotations use `Program.annotate`.

### Component: global directives

#### Method: `Program.pragma`

```python
def pragma(self, command: str) -> Program: ...
```

Appends `pragma <command>` immediately at the current top-level position and returns the same program. Pragmas are only valid when no nested context is open; otherwise this method raises `RuntimeError("Pragmas must be global")` immediately.

#### Method: `Program.include`

```python
def include(self, path: str) -> Program: ...
```

Appends `include "<path>";` immediately at the current top-level position and returns the same program. Includes are only valid when no nested context is open; otherwise this method raises `RuntimeError("Include statements must be global")` immediately.

### Component: cross-feature declaration hooks

Subroutine wrappers created by `oqpy.subroutines.subroutine` expose a `subroutine_declaration` attribute that `Program.declare([...])` recognizes for explicit in-place declaration. Extern declarations from `declare_extern` and waveform generators are registered lazily when their `OQFunctionCall` is converted while building program statements; merely constructing the Python call object is not enough to make the extern appear in output.

Calibration block postprocessing is an emission behavior rather than a public construction API: when `encal_declarations=True`, adjacent `cal` blocks are coalesced recursively so OpenPulse externs, declarations, and neighboring calibration statements print as a single contiguous calibration region whenever they are adjacent.

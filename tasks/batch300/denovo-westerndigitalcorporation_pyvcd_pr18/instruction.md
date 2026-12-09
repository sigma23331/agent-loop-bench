Implement the Python repository from scratch in `/workspace/pyvcd` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pyvcd` is a Python library for producing digital waveform artifacts in the Value Change Dump (VCD) format used by hardware design and simulation tools. Its main interface is the `vcd` package, centered on `VCDWriter`, which lets Python code declare hierarchical scopes and signals, then emit time-ordered value changes as a standards-oriented VCD stream.

Beyond raw dump generation, the repository also includes support for GTKWave, a common VCD viewer. The `vcd.gtkw` module can generate `.gtkw` save files that describe how traces should be presented, including viewer settings, signal ordering, grouping, aliases, colors, and display formats. It also provides helpers for translation filters and an optional interactive GTKWave launch path for following a VCD file while it is still being written.

Major workflows in this repository include:
- **VCD stream writing**: define scopes, register variables and aliases, choose timescale and header metadata, and record monotonic timestamped changes.
- **Typed waveform encoding**: write scalar, vector, compound vector, integer-like, real, event, and GTKWave string values with validation and appropriate dump-state behavior.
- **Viewer session generation**: create GTKWave save files that capture window layout, trace lists, grouping, formatting, and filter configuration alongside a dump file.
- **Live inspection support**: connect an actively growing VCD file to GTKWave for interactive viewing on supported systems.

In practice, users primarily interact with `pyvcd` as an embeddable Python API inside simulation, tracing, or hardware-tooling scripts rather than as a standalone CLI application.

## VCD stream generation

`vcd.writer.VCDWriter` is the primary streaming API for writing IEEE 1364-2005 VCD text: configure header metadata and timescale, declare scopes/signals while registration is open, emit nondecreasing timestamped changes and dump-control sections, then flush or close the stream. The same class also supports context-manager finalization.

### Component: Public writer entry point and lifecycle

#### Class: `vcd.writer.VCDWriter`

**Import Path**: canonical `from vcd.writer import VCDWriter`; package-level re-export `from vcd import VCDWriter` is also supported.

**Signature:**
```python
class VCDWriter:
    def __init__(
        self,
        file: IO[str],
        timescale: Timescale = '1 us',
        date: Optional[str] = None,
        comment: str = '',
        version: str = '',
        default_scope_type: Union[ScopeType, str] = ScopeType.module,
        scope_sep: str = '.',
        check_values: bool = True,
        init_timestamp: TimeValue = 0,
    ) -> None: ...
```

**Parameters and construction contract:**
- `file` is a text file-like destination. `vcd.writer.VCDWriter.close` flushes/finalizes the writer but does not close this object.
- `timescale` accepts strings such as `'1 us'`, `'us'`, and `'100ps'`, or a two-item tuple such as `(1, 'ns')`. Valid magnitudes are `1`, `10`, and `100`; valid units are `s`, `ms`, `us`, `ns`, `ps`, and `fs`. The emitted value is normalized as `'<magnitude> <unit>'`.
- `date=None` emits a generated date string; `date=''` suppresses `$date`. Empty `comment` and `version` values are also suppressed.
- `default_scope_type` must be a valid VCD scope type string/enum value. `scope_sep` splits string scopes such as `'top.sub'`.
- `check_values` controls runtime value validation by variable formatters.
- `init_timestamp` is converted with `int(...)` and becomes both the initial timestamp printed for `$dumpvars` and the initial monotonic-order baseline.

**Raises:** `ValueError` for invalid timescale values or invalid `default_scope_type`; `TypeError` for an unsupported timescale object type.

**Header/finalization output:** Header keyword blocks are emitted when registration is finalized, in sorted keyword-name order: `$comment`, `$date`, `$timescale`, `$version` when present. A one-line value is emitted as `$keyword value $end`; a multiline value is emitted as the bare keyword, each content line prefixed by a tab, then `$end`. Finalization always writes `$enddefinitions $end`. If no variables were registered, finalization writes only the header and `$enddefinitions $end` and no `#<init_timestamp>`/`$dumpvars` block. If variables exist, it writes `#<init_timestamp>`, `$dumpvars`, current dumpable values, and `$end`.

**Context manager behavior:** `__enter__()` returns the writer. `__exit__()` calls `vcd.writer.VCDWriter.close`.

### Component: Registration-phase APIs

Registration remains open while the writer is at time 0. It ends when a nonzero time is reached or when `flush()`, `close()`, `dump_off()`, or `dump_on()` finalizes the header. Variable identifiers are assigned automatically in a deterministic printable sequence; the first identifiers are `!`, `"`, `#`, and so on.

#### Method: `vcd.writer.VCDWriter.set_scope_type`

**Signature:**
```python
def set_scope_type(self, scope: ScopeInput, scope_type: Union[ScopeType, str]) -> None: ...
```

Sets the emitted VCD scope type for `scope`. A string scope is split by `scope_sep`; a sequence of strings is used as the path components. Invalid `scope_type` raises `ValueError`. A scope object that is neither `str` nor an accepted sequence raises `TypeError(f'Invalid scope {scope}')`. Scope-type overrides must be made before header finalization to affect output; after the header has been emitted, later calls do not change the already-written stream.

#### Method: `vcd.writer.VCDWriter.register_var`

**Signature:**
```python
def register_var(
    self,
    scope: ScopeInput,
    name: str,
    var_type: Union[VarType, str],
    size: Optional[VariableSize] = None,
    init: VarValue = None,
) -> Variable: ...
```

Registers a VCD `$var` declaration and returns the variable handle later passed to `vcd.writer.VCDWriter.change`.

**Returns:** a `Variable`-like object with at least `ident`, `type`, `size`, and current `value` attributes.

**Raises and validation:**
- After `close()`: `VCDPhaseError('Cannot register after close().')`.
- After registration has ended because time passed 0 or the header was finalized: `VCDPhaseError('Cannot register after time 0.')`.
- Duplicate `name` in the same normalized scope: `KeyError` with message pattern `Duplicate var {name} in scope {joined_scope}`.
- Missing `size` for types without defaults: `ValueError('Must supply size for {var_type} var_type')`.
- Invalid init types use these exact `ValueError` messages: `string init value must be str`, `event init value must be int, bool, or None`, `real init value must be float, int, or None`, `scalar init value must be int, bool, str, or None`, `vector init value must be int, bool, str, or None`, `compount init value must be a sequence`, `compound init value must be same length as size`, and `compound init values must be int, bool, or str`.

**Defaults and declaration details:** `integer`, `real`, and `realtime` default to size `64`; `event` and `string` default to size `1`; other variable types require an explicit size. Default initial values are type-specific: unknown (`'x'`) for scalar/vector values, a tuple of unknowns for compound vectors, `0.0` for real values, `True` for events, and `''` for strings. If `size` is a sequence, the emitted `$var` bit width is the sum of its components.

#### Method: `vcd.writer.VCDWriter.register_alias`

**Signature:**
```python
def register_alias(self, scope: ScopeInput, name: str, var: Variable) -> None: ...
```

Adds another `$var` declaration for an existing variable handle, reusing that variable’s identifier, VCD type, size, and stored value. For compound-vector variables, aliases use the variable’s stored emitted bit width. It has the same phase errors as `vcd.writer.VCDWriter.register_var`: `Cannot register after close().` and `Cannot register after time 0.` Duplicate alias/variable names in the target scope raise the same `KeyError` message pattern, `Duplicate var {name} in scope {joined_scope}`.

### Component: Timestamped emission and dump control

All timestamped methods enforce monotonic time. Equal timestamps are allowed; past timestamps raise `VCDPhaseError(f'Out of order timestamp: {timestamp}')`. A timestamp marker `#<timestamp>` is emitted only when needed for a new dumped timestamp; repeated operations at the same timestamp do not repeat the marker.

#### Method: `vcd.writer.VCDWriter.change`

**Signature:**
```python
def change(self, var: Variable, timestamp: TimeValue, value: VarValue) -> None: ...
```

Records a value change for a variable-like object. No writer-ownership check is performed beyond using the supplied object’s variable interface.

**Raises:** `VCDPhaseError('Cannot change value after close()')` after close; `VCDPhaseError(f'Out of order timestamp: {timestamp}')` for a past timestamp; `ValueError` for values invalid for the variable type.

**Behavior:** At timestamp 0 while registration is still open, changes update the stored initial state and are coalesced into the eventual `$dumpvars`; only the last value per variable appears there. If a later timestamp is supplied while still registering, header finalization and the initial `#<init_timestamp>`/`$dumpvars` occur before the later change. After finalization, unchanged non-event values are suppressed. Event variables emit every successful change, including repeated writes at the same timestamp. If dumping is off, `change()` still updates the variable’s stored value but writes no value-change line; `vcd.writer.VCDWriter.dump_on` later replays the current stored values.

#### Method: `vcd.writer.VCDWriter.dump_off`

**Signature:**
```python
def dump_off(self, timestamp: TimeValue) -> None: ...
```

Finalizes registration if needed, validates/advances time, and if dumping is currently enabled writes a `$dumpoff` block. Scalar, vector, and compound-vector variables contribute unknown-state values such as `x<ident>` or `bx <ident>`; real, event, and string variables emit no per-variable dump-off line. If dumping is already off, the call writes nothing but still performs timestamp validation and timestamp-state advancement.

#### Method: `vcd.writer.VCDWriter.dump_on`

**Signature:**
```python
def dump_on(self, timestamp: TimeValue) -> None: ...
```

Finalizes registration if needed, validates/advances time, and if dumping is currently disabled writes a `$dumpon` block containing each variable’s current dumpable value. Event variables are excluded from `$dumpvars`/`$dumpon`; string and real variables are included in `$dumpon` with their stored values. If dumping is already on, this is otherwise a no-op. A `dump_off()` followed by `dump_on()` at the same timestamp writes only one timestamp marker.

### Component: Flushing and closing

#### Method: `vcd.writer.VCDWriter.flush`

**Signature:**
```python
def flush(self, timestamp: Optional[TimeValue] = None) -> None: ...
```

Forces buffered output to the underlying file. If registration is still open, it emits the header and ends registration even when no variables exist. With `timestamp` supplied, it uses the same monotonic validation and emits a standalone `#<timestamp>` marker if appropriate; for example, flushing a no-variable stream at `17` emits the header, `$enddefinitions $end`, then `#17`. After close it raises `VCDPhaseError('Cannot flush() after close()')`.

#### Method: `vcd.writer.VCDWriter.close`

**Signature:**
```python
def close(self, timestamp: Optional[TimeValue] = None) -> None: ...
```

Finalizes by calling `flush(timestamp)` once and marking the writer closed. The first close emits any required header, `$dumpvars`, or final timestamp; a second close is a true no-op that emits nothing and raises nothing. After close, `vcd.writer.VCDWriter.register_var`, `vcd.writer.VCDWriter.register_alias`, `vcd.writer.VCDWriter.change`, and `vcd.writer.VCDWriter.flush` reject use with their documented `VCDPhaseError` messages. The destination file object remains open.

## Hierarchical scopes and signal registration

`VCDWriter` has a registration phase in which hierarchical scopes, variable declarations, scope kinds, and aliases are collected before waveform data is emitted. Registration is finalized by the first change at a timestamp greater than 0, `flush()`, `close()`, `dump_off()`, or `dump_on()`; after that, new variables and aliases are rejected.

### Component: Public imports and registration types

**Import Path:** `from vcd.writer import VCDWriter`
**Public re-export:** `from vcd import VCDWriter`

`VCDWriter` is the owner of the registration APIs. `VCDPhaseError` is also re-exported from `vcd`, while registration support types such as `ScopeType`, `VarType`, and `Variable` are available from `vcd.writer`.

**Import Path:** `from vcd.writer import ScopeType, VarType, Variable, VCDPhaseError`

#### Enum: `ScopeType`

Valid values are exactly `begin`, `fork`, `function`, `module`, and `task`, exposed as `ScopeType.begin`, `ScopeType.fork`, `ScopeType.function`, `ScopeType.module`, and `ScopeType.task`. `VCDWriter.__init__(..., default_scope_type=...)` and `set_scope_type(..., scope_type=...)` accept either a `ScopeType` member or an exact enum value string. Matching is case-sensitive; invalid strings raise `ValueError` from enum conversion, for example `"'InVaLiD' is not a valid ScopeType"`.

#### Enum: `VarType`

`register_var()` accepts any `VarType` member or exact value string from this enum: `event`, `integer`, `parameter`, `real`, `realtime`, `reg`, `supply0`, `supply1`, `time`, `tri`, `triand`, `trior`, `trireg`, `tri0`, `tri1`, `wand`, `wire`, `wor`, and `string`. Matching is case-sensitive; invalid strings raise `ValueError` from enum conversion, for example `"'InVaLiD' is not a valid VarType"`.

### Component: Scope hierarchy configuration

#### Method: `VCDWriter.set_scope_type`

**Signature:**
```python
def set_scope_type(
    self,
    scope: Union[str, Sequence[str]],
    scope_type: Union[ScopeType, str],
) -> None: ...
```

Overrides the VCD scope kind for one hierarchical scope. Scopes without an explicit override use the writer's `default_scope_type`, whose default is `ScopeType.module`.

**Scope input contract:**
- A string scope is split with the writer's `scope_sep` constructor argument; the default `'.'` makes `'aaa.bbb'` equivalent to `('aaa', 'bbb')`.
- Any `collections.abc.Sequence` scope is converted with `tuple(scope)`. Tuple/list-like inputs are therefore accepted, and elements are not separately validated by the scope parser.
- Unsupported scope objects raise `TypeError(f'Invalid scope {scope}')`; for example, a `set` is rejected because it is not a sequence.

**Raises:**
- `ValueError` for invalid `scope_type`.
- `TypeError` for unsupported `scope` objects.

`set_scope_type()` affects declarations that have not yet been emitted. It does not register a signal and does not itself finalize registration.

### Component: Variable declaration

#### Method: `VCDWriter.register_var`

**Signature:**
```python
def register_var(
    self,
    scope: Union[str, Sequence[str]],
    name: str,
    var_type: Union[VarType, str],
    size: Optional[Union[int, Sequence[int]]] = None,
    init=None,
) -> Variable: ...
```

Registers one `$var` declaration under `scope` and returns the `Variable` handle passed to `change()` and `register_alias()`.

**Parameters and defaults:**
- `scope`: string or sequence scope path using the parsing rules above.
- `name`: reference name within that exact scope; names must be unique per scope.
- `var_type`: any `VarType` member or exact value string.
- `size`: integer bit width, or a sequence of integer component widths for compound vectors. For compound sizes, the emitted original `$var` width is the sum of the component widths.
- `init`: initial value validated according to the variable type.

If `size is None`, defaults are assigned only for these types: `integer`, `real`, and `realtime` default to `64`; `event` and `string` default to `1`. Other types raise `ValueError(f'Must supply size for {var_type} var_type')`.

**Returns:**
- A `Variable` or subclass instance with public attributes `ident`, `type`, `size`, and `value`. These fields are part of alias and change semantics: `ident` is the VCD identifier, `type` is the `VarType`, `size` is the stored size value, and `value` is the current/initial value.

**Raises:**
- `VCDPhaseError('Cannot register after close().')` after `close()`.
- `VCDPhaseError('Cannot register after time 0.')` after registration has been finalized by time advancement or flushing/dump control.
- `ValueError` for invalid `var_type`, missing required `size`, or invalid initial values.
- `TypeError` for unsupported scope objects.
- `KeyError(f'Duplicate var {name} in scope {joined_scope}')` when the same `name` is already registered or aliased in the target scope, where `joined_scope` is the scope tuple joined with the writer's `scope_sep`.

**Notes (Logic & Behavior):**
- Timestamp-0 changes do not end registration; another `register_var()` or `register_alias()` remains valid until time advances beyond 0 or registration is otherwise finalized.
- Identifiers are assigned deterministically to registered variables, starting with `!`, then `"`, `#`, `$`, `%`, `&`, and continuing through printable ASCII using base-94-style encoding. Only real variable registrations allocate new identifiers; aliases reuse an existing identifier.

### Component: Alias registration

#### Method: `VCDWriter.register_alias`

**Signature:**
```python
def register_alias(
    self,
    scope: Union[str, Sequence[str]],
    name: str,
    var: Variable,
) -> None: ...
```

Adds another `$var` declaration for an existing variable handle. The alias may be in the same scope under a different name or in a different scope.

**Contract:**
- The alias declaration reuses the aliased variable's stored `type`, `ident`, and `size` fields exactly. This includes compound variables: unlike the original compound declaration, which emits the summed width, an alias uses `var.size` as stored on the `Variable` object.
- The alias shares the underlying VCD identifier and current value. A later `change(var, ...)` writes changes for the shared identifier, so all declared names represent the same signal.
- Aliases do not allocate a new identifier and do not create a separate `Variable` return value.

**Raises:**
- `VCDPhaseError('Cannot register after close().')` after `close()`.
- `VCDPhaseError('Cannot register after time 0.')` after registration is finalized.
- `TypeError(f'Invalid scope {scope}')` for unsupported scope objects.
- `KeyError(f'Duplicate var {name} in scope {joined_scope}')` for aliasing over an existing variable or alias name in the same scope.

### Component: Observable registration output

When registration is finalized, the writer emits header declarations followed by initial dump state.

**Ordering and structure:**
- Header keywords are emitted before scopes in lexicographic keyword-name order, skipping empty values: `$comment`, `$date`, `$timescale`, `$version`.
- Registered scope paths are emitted in lexicographic tuple order, with nested `$scope <type> <name> $end` and matching `$upscope $end` lines. Within one scope, `$var` declarations preserve registration/alias insertion order.
- Scope type overrides apply to the exact scope path where they were set; other scopes use `default_scope_type`.
- After all scopes, `$enddefinitions $end` is always emitted.
- If at least one real variable was registered, the writer emits `#<init_timestamp>`, `$dumpvars`, the dumpable initial values for registered variables in registration order, and `$end`. Event variables contribute declarations but no initial dump value.

Typed initial-value validation and value formatting are defined by the variable encoders; post-registration timestamp ordering and dump on/off behavior are handled by the emission APIs.

## Typed signal value encoding

`vcd.writer` represents each registered VCD signal with a typed `Variable` object. These objects hold the current value, validate user-supplied changes, and format the exact value-change text used by `VCDWriter.change()`, `$dumpvars`, `$dumpon`, and `$dumpoff`.

### Component: Shared variable object contract

**Import Path**: `from vcd.writer import Variable`

#### Class: `vcd.writer.Variable`

**Signature:**
```python
class Variable(Generic[ValueType]):
    def __init__(self, ident: str, type: VarType, size: VariableSize, init: ValueType) -> None: ...
    def format_value(self, value: ValueType, check: bool = True) -> str: ...
    def dump(self, check: bool = True) -> Optional[str]: ...
    def dump_off(self) -> Optional[str]: ...
```

`Variable` is directly instantiable and exposes public attributes `ident`, `type`, `size`, and `value`. Its constructor performs no validation or coercion; it stores the passed values as-is. The concrete subclasses used for this ability inherit this same constructor and do not add public fields.

- `vcd.writer.Variable.format_value` is the abstract formatting hook and raises `NotImplementedError` on the base class.
- `dump(check=True)` forwards the check flag by returning `format_value(self.value, check)`.
- `vcd.writer.Variable.dump_off` returns `None`, meaning the variable contributes no line to `$dumpoff` unless a subclass overrides it.

### Component: Scalar, vector, and compound-vector encoders

**Import Path**: `from vcd.writer import VectorVariable`
**Import Path**: `from vcd.writer import CompoundVectorVariable`

`vcd.writer.ScalarVariable`, `vcd.writer.VectorVariable`, and `vcd.writer.CompoundVectorVariable` encode 4-state scalar/vector values. All use the inherited constructor `__init__(ident, type, size, init)`.

#### Class: `vcd.writer.ScalarVariable`

**Relevant methods:**
```python
def format_value(self, value: Union[int, bool, str, None], check: bool = True) -> str: ...
def dump_off(self) -> str: ...
```

`vcd.writer.ScalarVariable.format_value` formats one-bit values as `<value><ident>` with no separating space. Checked string values must be exactly one character from `01xzXZ`; otherwise it raises `ValueError(f'Invalid scalar value ({value})')`. `None` formats as high-impedance `z`. Non-string, non-`None` values are reduced by truthiness: falsey values format as `0`, truthy values as `1`. With `check=False`, only string validation is bypassed; truthiness handling is unchanged. `vcd.writer.ScalarVariable.dump_off` returns `x<ident>`.

#### Class: `vcd.writer.VectorVariable`

**Signature:**
```python
class VectorVariable(Variable[ScalarValue]):
    def __init__(self, ident: str, type: VarType, size: int, init: ScalarValue) -> None: ...
    def format_value(self, value: Union[int, bool, str, None], check: bool = True) -> str: ...
    def dump_off(self) -> str: ...
```

`vcd.writer.VectorVariable.format_value` returns `b<value_str> <ident>`. Integers, including `bool`, are formatted in binary without left-padding; negative integers are represented by adding `2 ** size` after range validation. With `check=True`, valid integers are `-2 ** (size - 1)` through `2 ** size - 1`; out-of-range values raise `ValueError(f'Value ({value}) not representable in {size} bits')`. `None` formats as `z`. Checked strings must have length `<= size` and contain only `01xzXZ-`, otherwise `ValueError(f'Invalid vector value ({value})')` is raised. With `check=False`, integer range checks and string/type/length/character checks are skipped. `vcd.writer.VectorVariable.dump_off` returns the unknown vector form, e.g. `bx <ident>`.

#### Class: `vcd.writer.CompoundVectorVariable`

**Signature:**
```python
class CompoundVectorVariable(Variable[CompoundValue]):
    def __init__(self, ident: str, type: VarType, size: Sequence[int], init: CompoundValue) -> None: ...
    def format_value(self, value: Sequence[Union[int, bool, str, None]], check: bool = True) -> str: ...
    def dump_off(self) -> str: ...
```

A `vcd.writer.CompoundVectorVariable` stores `size` as the tuple/sequence of component widths passed to the constructor. When registered through `VCDWriter.register_var()`, the `$var` declaration width is the sum of those component widths. `vcd.writer.CompoundVectorVariable.format_value` accepts any sequence with the same length as `self.size`, including strings such as `'xxx'` or `'1-1'`; each component follows vector/scalar component formatting rules. A length mismatch raises `ValueError(f'Compound value ({value}) must be length {len(self.size)}')`.

The encoded result is compact rather than fully left-padded, and is returned as `b<packed_value> <ident>`. Observable examples include `(0, 0, 0)` with size `(8, 4, 1)` -> `b0 v`, `(1, 1, 1)` -> `b100011 v`, `('z', 'x', '-')` -> `bzxxxx- v`, and `(None, 'x', None)` -> `bzxxxxz v`. With `check=False`, component validation is relaxed but sequence length is still required. `vcd.writer.CompoundVectorVariable.dump_off` emits the compact all-unknown form, normally `bx <ident>`.

### Component: Event, real, and GTKWave string encoders

`vcd.writer.EventVariable`, `vcd.writer.RealVariable`, and `vcd.writer.StringVariable` are the concrete classes selected for event, real, and GTKWave string registrations; they also use the inherited `Variable` constructor.

#### Class: `vcd.writer.EventVariable`

```python
def format_value(self, value: Union[bool, int], check: bool = True) -> str: ...
def dump(self, check: bool = True) -> Optional[str]: ...
```

`vcd.writer.EventVariable.format_value` formats any truthy value as `1<ident>`. Falsey values always raise `ValueError('invalid event value')`; the `check` argument does not relax this rule. Event variables override `dump()` to return `None`, so they are omitted from `$dumpvars` and `$dumpon`, and they inherit `vcd.writer.Variable.dump_off` with no `$dumpoff` line.

#### Class: `vcd.writer.RealVariable`

```python
def format_value(self, value: Union[float, int], check: bool = True) -> str: ...
```

`vcd.writer.RealVariable.format_value` accepts `numbers.Number` values when checked and returns `r{value:.16g} <ident>`, so integers format without a trailing `.0` when the format specifier produces an integer-looking string. Non-numeric checked values raise `ValueError(f'Invalid real value ({value})')`. With `check=False`, numeric type validation is skipped, but the value is still formatted with `:.16g`. `RealVariable` does not override `dump_off`.

#### Class: `vcd.writer.StringVariable`

```python
def format_value(self, value: Union[str, None], check: bool = True) -> str: ...
```

`vcd.writer.StringVariable.format_value` normalizes `None` to `''` and returns `s{value} <ident>`. With `check=True`, the value must be a `str` and must not contain the literal ASCII space character `' '`; other characters are not filtered by this method. Violations raise `ValueError(f'Invalid string value ({value})')`. With `check=False`, type and space validation are skipped after `None` normalization. `StringVariable` uses `vcd.writer.Variable.dump_off`, so strings emit no `$dumpoff` value line.

### Component: `VCDWriter.register_var()` selection and initial-value validation

`VCDWriter.register_var()` selects these classes and validates initial values before committing registration:

- `var_type == 'string'`: default `size=1`, default `init=''`; non-string init raises `ValueError('string init value must be str')`; class `vcd.writer.StringVariable`.
- `var_type == 'event'`: default `size=1`, default `init=True`; init must be `bool` or `int`, otherwise `ValueError('event init value must be int, bool, or None')`; class `vcd.writer.EventVariable`.
- `var_type == 'real'`: default `size=64`, default `init=0.0`; init must be `float` or `int`, otherwise `ValueError('real init value must be float, int, or None')`; class `vcd.writer.RealVariable`.
- Other variable types with `size == 1`: default `init='x'`; init must be `int`, `bool`, `str`, or `None`, otherwise `ValueError('scalar init value must be int, bool, str, or None')`; class `vcd.writer.ScalarVariable`.
- Other variable types with tuple/sequence `size`: the instance keeps the tuple size, while the declaration width is `sum(size)`; default `init=tuple('x' * len(size))`. Non-sequence init raises `ValueError('compount init value must be a sequence')`; wrong length raises `ValueError('compound init value must be same length as size')`; bad element types raise `ValueError('compound init values must be int, bool, or str')`; class `vcd.writer.CompoundVectorVariable`.
- Remaining fixed-width variables: default `init='x'`; init must be `int`, `bool`, `str`, or `None`, otherwise `ValueError('vector init value must be int, bool, str, or None')`; class `vcd.writer.VectorVariable`.

If `size is None`, `integer`, `real`, and `realtime` first receive default size `64`, while `event` and `string` receive default size `1`; other types raise `ValueError(f'Must supply size for {var_type} var_type')`. In this repository version, only `real` uses `vcd.writer.RealVariable`; `realtime` receives the default width but otherwise follows the non-real fixed-width selection rules. After class selection, the initial value is formatted with `check=True`, so formatter errors are raised before the variable is registered.

These method names are part of the encoding contract: `vcd.writer.Variable.format_value`, `vcd.writer.Variable.dump_off`, `vcd.writer.ScalarVariable.format_value`, `vcd.writer.ScalarVariable.dump_off`, `vcd.writer.VectorVariable.format_value`, `vcd.writer.VectorVariable.dump_off`, `vcd.writer.CompoundVectorVariable.format_value`, `vcd.writer.CompoundVectorVariable.dump_off`, `vcd.writer.EventVariable.format_value`, `vcd.writer.RealVariable.format_value`, and `vcd.writer.StringVariable.format_value`.

## Ordered change and dump-state control

`VCDWriter` controls the transition from declaration to waveform emission: it finalizes registrations, coalesces initial values into `$dumpvars`, enforces monotonic simulation time, suppresses redundant non-event changes, and writes `$dumpoff` / `$dumpon` state sections when dumping is disabled or re-enabled.

### Component: Public surface and phase controls

**Import Path**: `from vcd.writer import VCDWriter, VCDPhaseError`
**Also exported as**: `from vcd import VCDWriter, VCDPhaseError`

#### Class: `vcd.writer.VCDWriter`

**Relevant signatures:**
```python
class VCDWriter:
    def change(self, var: Variable, timestamp: TimeValue, value: VarValue) -> None: ...
    def dump_off(self, timestamp: TimeValue) -> None: ...
    def dump_on(self, timestamp: TimeValue) -> None: ...
    def flush(self, timestamp: Optional[TimeValue] = None) -> None: ...
    def close(self, timestamp: Optional[TimeValue] = None) -> None: ...
```

Registration remains open while the current timestamp is exactly `0`. A `change(..., 0, ...)` call updates the stored initial value but does not prevent later `register_var()` or `register_alias()` calls. Registration is finalized by the first timestamp advance past `0`, or by `dump_off()`, `dump_on()`, `flush()`, or `close()` while registration is still active.

`VCDPhaseError` is the lifecycle/timestamp exception used by this API. `change()` after close raises `VCDPhaseError('Cannot change value after close()')`; `flush()` after close raises `VCDPhaseError('Cannot flush() after close()')`; any method that accepts a timestamp and detects a past timestamp raises `VCDPhaseError(f'Out of order timestamp: {timestamp}')`.

### Component: Timestamp emission and initial dump state

Timestamps accepted by `change()`, `dump_off()`, `dump_on()`, and `flush(timestamp=...)` must be nondecreasing. Equal timestamps are allowed. A timestamp line `#<timestamp>` is emitted only when needed to mark a timestamp that has not already been emitted for the current output position. This suppresses duplicate timestamp lines for same-time operations such as a `$dumpoff` immediately followed by `$dumpon` at the same timestamp.

Finalizing registration writes the header and `$enddefinitions $end`. If at least one variable has been registered, finalization then emits `#<init_timestamp>`, `$dumpvars`, each variable’s current dumpable value, and `$end`. If no variables exist, finalization emits only the header/enddefinitions block; no initial timestamp and no `$dumpvars` block are written unless a later explicit timestamp operation requests one.

The initial `$dumpvars` block contains the last stored time-0 value for each dumpable variable. Event variables are omitted from `$dumpvars`; string, real, scalar, vector, and compound-vector variables participate according to their typed value formatting.

### Component: `VCDWriter.change(...)`

**Signature:**
```python
def change(self, var: Variable, timestamp: TimeValue, value: VarValue) -> None: ...
```

**Parameters:**
- `var`: a variable handle returned by `register_var()`.
- `timestamp`: simulation time for the change; it must not be earlier than the writer’s current time.
- `value`: new value, validated and formatted according to the variable’s type.

**Returns:** `None`.

**Raises:**
- `VCDPhaseError('Cannot change value after close()')` if the writer has been closed.
- `VCDPhaseError(f'Out of order timestamp: {timestamp}')` for a decreasing timestamp.
- `ValueError` from the variable formatter for invalid typed values.

**Behavior:**
- At timestamp `0`, changes update the stored value and are later coalesced into the single initial `$dumpvars` block; no immediate value-change line is written.
- For timestamps greater than `0`, the first advancing change finalizes registration before emitting waveform data.
- For non-event variables, unchanged values are suppressed: if the new value compares equal to the stored value, no value-change line is written.
- Event variables are not suppressed by equality; each successful truthy event change emits an event pulse when dumping is enabled, including repeated changes at the same timestamp.
- While dumping is disabled, `change()` still validates the value, updates the variable’s stored value when a real change/event occurs, and advances the writer’s current timestamp, but emits no value-change line. Those stored current values are used by the next `$dumpon` block.

### Component: Dump disable/enable blocks

#### `VCDWriter.dump_off(...)`

**Signature:**
```python
def dump_off(self, timestamp: TimeValue) -> None: ...
```

Disables waveform dumping at `timestamp`.

**Behavior:**
- Finalizes registration first if needed, so any initial `$dumpvars` appears before the first `$dumpoff`.
- Validates and advances the current timestamp even when dumping is already off.
- If dumping is already off, returns without writing another `$dumpoff` block.
- Otherwise writes, in order: an appropriate `#<timestamp>` line if not already emitted for that timestamp, `$dumpoff`, each variable’s dump-off representation when it has one, and `$end`.
- Scalar variables dump `x<ident>`; vector and compound-vector variables dump an unknown vector form such as `bx <ident>`. Real, string, and event variables emit no per-variable line in `$dumpoff`.

#### `VCDWriter.dump_on(...)`

**Signature:**
```python
def dump_on(self, timestamp: TimeValue) -> None: ...
```

Re-enables waveform dumping at `timestamp`.

**Behavior:**
- Finalizes registration first if needed.
- Validates and advances the current timestamp even when dumping is already on.
- If dumping is already on, returns without writing a `$dumpon` block or a timestamp line for that no-op call.
- When transitioning from off to on, writes an appropriate `#<timestamp>` line if not already emitted for that timestamp, then `$dumpon`, each dumpable variable’s current stored value, and `$end`.
- `$dumpon` includes current scalar/vector/compound, real, and string values. Event variables are omitted from state-dump sections; only explicit `change()` calls emit event pulses.
- If `dump_off()` and `dump_on()` occur at the same timestamp, the second block is emitted without repeating the `#<timestamp>` line.

`dump_off()` and `dump_on()` do not perform the same closed-state check as `change()` and `flush()`: after `close()`, they still apply timestamp ordering and may write or no-op according to the current dumping state.

### Component: Flushing and closing

#### `VCDWriter.flush(...)`

**Signature:**
```python
def flush(self, timestamp: Optional[TimeValue] = None) -> None: ...
```

Forces buffered output to the underlying text stream.

**Behavior:**
- If registration is still active, `flush()` finalizes registration.
- With registered variables, finalization emits the initial `#<init_timestamp>` and `$dumpvars` block. With no variables, finalization emits only the header and `$enddefinitions $end`.
- If `timestamp` is provided, it is checked against the current time, may advance the writer time, and writes `#<timestamp>` only if that timestamp has not already been emitted under the timestamp-emission rules above.
- Raises `VCDPhaseError('Cannot flush() after close()')` after the writer is closed.

#### `VCDWriter.close(...)`

**Signature:**
```python
def close(self, timestamp: Optional[TimeValue] = None) -> None: ...
```

Finalizes and flushes the stream once, then marks the writer closed. The underlying file object is not closed.

**Behavior:**
- On the first call, behaves like `flush(timestamp)` and then closes the writer lifecycle.
- It is idempotent. Later `close()` calls do nothing and ignore any later `timestamp` argument.
- After close, registration methods, `change()`, and `flush()` reject further use with `VCDPhaseError`; `dump_off()` and `dump_on()` retain the behavior described above.

### Component: Variable dump participation dependency

State-dump sections use each variable’s typed formatting contract. `$dumpvars` and `$dumpon` write the variable’s current formatted value when that variable kind provides one; `$dumpoff` writes only variable kinds with an explicit unknown/off representation. Events are transient and are omitted from `$dumpvars`, `$dumpoff`, and `$dumpon`. Strings participate in `$dumpvars` and `$dumpon` but not `$dumpoff`; real variables also participate in `$dumpvars` and `$dumpon` but not `$dumpoff`.

## GTKWave save-file generation

`vcd.gtkw.GTKWSave` writes GTKWave `.gtkw` save files as line-oriented text: general session directives can reference dump/save files and viewer state, while ordered trace-list directives define what appears in the GTKWave Signals/Waves panes.

### Component: `GTKWSave` writer state and general session directives

**Import Path**: `from vcd.gtkw import GTKWSave`

#### Class: `vcd.gtkw.GTKWSave`

```python
class GTKWSave:
    def __init__(self, savefile: IO[str]) -> None: ...
```

`GTKWSave` writes directly to the provided text stream and exposes that stream as `self.file`. On construction it remembers `getattr(savefile, 'name', None)` as the default save-file path, starts with no active GTKWave trace flags, starts color cycling at `GTKWColor.normal`, and maintains stable per-instance registries for translation filter file and process IDs. General directives are optional, may be emitted in any order, and may be duplicated; GTKWave uses the later directive.

General directive methods return `None` and emit one newline-terminated line unless noted:

```python
def vcd.gtkw.GTKWSave.comment(self, *comments: Sequence[str]) -> None: ...
def vcd.gtkw.GTKWSave.dumpfile(self, dump_path: str, abspath: bool = True) -> None: ...
def vcd.gtkw.GTKWSave.dumpfile_mtime(self, mtime: Optional[Union[float, time.struct_time, datetime.datetime]] = None, dump_path: Optional[str] = None) -> None: ...
def vcd.gtkw.GTKWSave.dumpfile_size(self, size: Optional[int] = None, dump_path: Optional[str] = None) -> None: ...
def vcd.gtkw.GTKWSave.savefile(self, save_path: Optional[str] = None, abspath: bool = True) -> None: ...
def vcd.gtkw.GTKWSave.timestart(self, timestamp: int = 0) -> None: ...
def vcd.gtkw.GTKWSave.zoom_markers(self, zoom: float = 0.0, marker: int = -1, **kwargs: Dict[str, int]) -> None: ...
def vcd.gtkw.GTKWSave.size(self, width: int, height: int) -> None: ...
def vcd.gtkw.GTKWSave.pos(self, x: int = -1, y: int = -1) -> None: ...
def vcd.gtkw.GTKWSave.treeopen(self, tree: str) -> None: ...
def vcd.gtkw.GTKWSave.signals_width(self, width: int) -> None: ...
def vcd.gtkw.GTKWSave.sst_expanded(self, is_expanded: bool) -> None: ...
def vcd.gtkw.GTKWSave.pattern_trace(self, is_enabled: bool) -> None: ...
```

- `vcd.gtkw.GTKWSave.comment` writes one `[*] <comment>` line for each positional argument.
- `vcd.gtkw.GTKWSave.dumpfile` writes `[dumpfile] (null)` when `dump_path is None`; otherwise it writes `[dumpfile] "<path>"`, converting with `os.path.abspath()` when `abspath=True`.
- `vcd.gtkw.GTKWSave.dumpfile_mtime` writes `[dumpfile_mtime] "<ctime-like UTC string>"` using format `'%a %b %d %H:%M:%S %Y'`. `float` inputs are converted with `time.gmtime()`, `time.struct_time` uses `time.strftime`, and `datetime.datetime` uses `strftime`. If `mtime is None`, `dump_path` is passed to `os.stat()` and filesystem exceptions propagate. Unsupported `mtime` values raise `TypeError(f'Invalid mtime type ({type(mtime)})')`; a positional string is treated as `mtime`, not as `dump_path`.
- `vcd.gtkw.GTKWSave.dumpfile_size` writes `[dumpfile_size] <size>`; if `size is None`, it obtains `os.stat(dump_path).st_size`.
- `vcd.gtkw.GTKWSave.savefile` writes `[savefile] (null)` if neither an explicit path nor the stream name is available. Otherwise it writes `[savefile] "<path>"`, using the explicit path or remembered stream name and applying `os.path.abspath()` when requested.
- `vcd.gtkw.GTKWSave.timestart`, `vcd.gtkw.GTKWSave.size`, `vcd.gtkw.GTKWSave.pos`, `vcd.gtkw.GTKWSave.signals_width`, `vcd.gtkw.GTKWSave.sst_expanded`, and `vcd.gtkw.GTKWSave.pattern_trace` write `[timestart] <timestamp>`, `[size] <width> <height>`, `[pos] <x> <y>`, `[signals_width] <width>`, `[sst_expanded] <0-or-1>`, and `[pattern_trace] <0-or-1>` respectively.
- `vcd.gtkw.GTKWSave.zoom_markers` writes `*<zoom:.6f> <marker>` followed by 26 marker fields for letters `a` through `z`; unspecified letters are `-1`, so `z=999` affects only the final field.
- `vcd.gtkw.GTKWSave.treeopen` writes `[treeopen] <tree>` and appends a trailing `.` when the supplied nonempty tree path does not already end with one.

### Component: Shared trace-list mechanics

Trace-list directives are order-sensitive. Methods that add blanks, groups, traces, or bit traces compute an effective `GTKWFlag` mask and emit an `@<hex>` flag line only when that mask differs from the current mask; the hexadecimal is lowercase and uses the flag value (`@{flags.value:x}`). Repeating directives with the same effective flags does not repeat the `@...` line, e.g. three plain blanks produce `@200` once followed by three `-` lines.

`GTKWColor` and `GTKWFlag` are public enum/flag types in `vcd.gtkw` used by these APIs. Deprecated string/int colors are still accepted: a string is looked up by `GTKWColor` member name and an integer by enum value, after emitting `DeprecationWarning` with exactly `Using str and int for colors is deprecated. Use vcd.gtkw.GTKWColor instead.`. `GTKWColor.cycle` advances from the current color and emits the next color value; from a fresh scope the first cycle emits red (`[color] 1`). Groups push a fresh color-cycle scope and restore the outer scope when closed.

Deprecated `extraflags` values of `None` or a sequence of `GTKWFlag` member names are accepted after emitting `DeprecationWarning` with exactly `Using Optional[Sequence[str]] for extraflags is deprecated. Use vcd.gtkw.GTKWFlag instead.`. `None` means no extra flags.

Translation filter file IDs and process IDs are allocated independently starting at `1`; repeated identical paths reuse their original ID. File filter registrations are emitted as `^<id> <path>`, and process filter registrations as `^><id> <path>`.

### Component: Trace-list directives

```python
def vcd.gtkw.GTKWSave.blank(self, label: str = '', analog_extend: bool = False, highlight: bool = False) -> None: ...
```

`vcd.gtkw.GTKWSave.blank` emits flags `blank`, plus `analog_blank_stretch` when `analog_extend=True` and `highlight` when requested, then writes `-<label>`. With the default empty label the line is exactly `-`; with `highlight=True` the flag line is `@201`, and with `analog_extend=True` alone it is `@20200`.

```python
@contextmanager
def vcd.gtkw.GTKWSave.group(self, name: str, closed: bool = False, highlight: bool = False) -> Generator[None, None, None]: ...
```

`vcd.gtkw.GTKWSave.group` is a context manager that emits a begin marker before yielding and a matching end marker in `finally`. The begin marker uses flags `grp_begin | blank`, plus `closed` and/or `highlight`, then writes `-<name>`; a plain group begins with `@800200`. The end marker uses `grp_end | blank`, plus `highlight`; for `closed=True`, the end also includes `closed | collapsed`, producing values such as `@1401200` for a closed non-highlighted group end. Group body calls determine the lines between begin and end.

```python
def vcd.gtkw.GTKWSave.trace(
    self,
    name: str,
    alias: Optional[str] = None,
    color: Optional[Union[GTKWColor, str, int]] = None,
    datafmt: str = 'hex',
    highlight: bool = False,
    rjustify: bool = True,
    extraflags: Union[GTKWFlag, Optional[Sequence[str]]] = GTKWFlag(0),
    translate_filter_file: Optional[str] = None,
    translate_filter_proc: Optional[str] = None,
) -> None: ...
```

`vcd.gtkw.GTKWSave.trace` accepts `datafmt` values exactly `'hex'`, `'dec'`, `'bin'`, `'oct'`, `'ascii'`, `'real'`, and `'signed'`; any other value raises `ValueError(f'Invalid datafmt ({datafmt})')`. Effective flags start with the data-format flag, then OR in `extraflags`, `highlight`, `rjustify`, `ftranslated` for a file filter, and `ptranslated` for a process filter. Output order is: optional changed `@...` flag line, optional `[color] <value>` line, optional filter file registration, optional filter process registration, then the trace line. The trace line is `name` when no alias is supplied, or `+{alias} name` when alias is truthy.

```python
@contextmanager
def vcd.gtkw.GTKWSave.trace_bits(
    self,
    name: str,
    alias: Optional[str] = None,
    color: Optional[Union[str, int]] = None,
    datafmt: str = 'hex',
    highlight: bool = False,
    rjustify: bool = True,
    extraflags: Union[GTKWFlag, Optional[Sequence[str]]] = GTKWFlag(0),
    translate_filter_file: Optional[str] = None,
    translate_filter_proc: Optional[str] = None,
) -> Generator[None, None, None]: ...
```

`vcd.gtkw.GTKWSave.trace_bits` first emits the parent vector by applying `vcd.gtkw.GTKWSave.trace` with the supplied parameters. It then switches current flags for the body to `bin | extraflags`, plus `highlight` and `rjustify` as requested; translation flags are not added to the body mode unless included through `extraflags`. On exit it emits flags `blank | grp_end | collapsed`, plus `highlight` when requested, followed by the closing line `-group_end`. Although the declared color annotation is string/int, `GTKWColor` values also work because the parent trace handling accepts them.

```python
def vcd.gtkw.GTKWSave.trace_bit(
    self,
    index: int,
    name: str,
    alias: Optional[str] = None,
    color: Optional[Union[GTKWColor, str, int]] = None,
) -> None: ...
```

`vcd.gtkw.GTKWSave.trace_bit` emits only an optional color line and the bit entry; it does not recompute or emit data-format flags and therefore relies on the surrounding flag state, normally established by `vcd.gtkw.GTKWSave.trace_bits`. The bit line is `(<index>)<name>` without an alias, or `+{alias} (<index>)<name>` with an alias.

## Signal trace layout and presentation

`vcd.gtkw` trace-layout APIs write the ordered Signals/Waves entries in a GTKWave save file: individual traces, aliases, colors, display formats, blank separators, groups, and vector-bit expansion. These methods participate in the same line-oriented `GTKWSave` stream as the general save-file directives, so call order is display order and flag/color state is shared across trace-layout calls.

### Component: Colors and shared trace-layout state

#### Class: `vcd.gtkw.GTKWColor`

**Import Path**: `from vcd.gtkw import GTKWColor`

**Signature:**
```python
class GTKWColor(Enum):
    cycle = -1
    normal = 0
    red = 1
    orange = 2
    yellow = 3
    green = 4
    blue = 5
    indigo = 6
    violet = 7
```

`vcd.gtkw.GTKWColor` is the public color enum accepted by `GTKWSave.trace()`, `GTKWSave.trace_bit()`, and, through forwarding to `trace()`, `GTKWSave.trace_bits()`.

**Behavior contract:**
- A non-`None` color selection emits one `[color] <value>` line before the affected trace line and updates the current color cursor.
- `GTKWColor.cycle` never emits `-1`; it advances from the current cursor to the next real palette value modulo `normal` through `violet`, then emits that resulting numeric value. Starting from `normal`, successive cycles emit `1`, `2`, `3`, etc.
- Explicit colors such as `GTKWColor.yellow` set the cursor to that color. The next `cycle` advances from the explicit color.
- Color cycling inside a group starts from `normal` and does not affect the outer color sequence after the group ends.
- Deprecated `str` and `int` color inputs are accepted by `trace()`, `trace_bit()`, and `trace_bits()` with a `DeprecationWarning`: strings are resolved by `GTKWColor` member name (for example `'blue'`), and integers by enum numeric value (for example `7`).

`GTKWSave` also tracks the current GTKWave trace flag word. Any layout method that changes flags emits `@<hex>` before its directive; if the effective flag word is unchanged, no new `@...` line is written. `GTKWFlag` is a bitwise flag enum whose auto-assigned bit values are powers of two in declaration order: `highlight`, `hex`, `dec`, `bin`, `oct`, `rjustify`, `invert`, `reverse`, `exclude`, `blank`, `signed`, `ascii`, `collapsed`, `ftranslated`, `ptranslated`, `analog_step`, `analog_interpolated`, `analog_blank_stretch`, `real`, `analog_fullscale`, `zerofill`, `onefill`, `closed`, `grp_begin`, `grp_end`, `bingray`, `graybin`, `real2bits`, `ttranslated`, `popcnt`, `fpdecshift`.

### Component: Individual trace entries

#### Method: `GTKWSave.trace(...)`

**Signature:**
```python
def trace(
    self,
    name: str,
    alias: Optional[str] = None,
    color: Optional[Union[GTKWColor, str, int]] = None,
    datafmt: str = 'hex',
    highlight: bool = False,
    rjustify: bool = True,
    extraflags: Union[GTKWFlag, Optional[Sequence[str]]] = GTKWFlag(0),
    translate_filter_file: Optional[str] = None,
    translate_filter_proc: Optional[str] = None,
) -> None: ...
```

Adds one signal trace entry. `datafmt` must be exactly one of `'hex'`, `'dec'`, `'bin'`, `'oct'`, `'ascii'`, `'real'`, or `'signed'`; otherwise it raises `ValueError('Invalid datafmt (<value>)')` with the invalid value interpolated.

The effective flags are the selected data-format flag, ORed with `extraflags`, `highlight` when true, `rjustify` when true, `ftranslated` when `translate_filter_file` is truthy, and `ptranslated` when `translate_filter_proc` is truthy. Preferred `extraflags` input is a `GTKWFlag` value. Passing `None` or a sequence of flag-name strings is still accepted but emits `DeprecationWarning`; string sequence entries are matched against `GTKWFlag` member names and ORed into the flag word.

**Output ordering:** for each call, `trace()` writes, in order: a new `@<hex>` line only if flags changed; an optional `[color] <value>` line when `color` is not `None`; an optional filter-file line `^<id> <path>`; an optional filter-process line `^><id> <path>`; then the trace line. Filter IDs start at `1` separately for files and processes, and the same path reuses its earlier ID. With an alias, the trace line is a single line `+{alias} <name>`; without an alias it is just `<name>`.

### Component: Groups and blank separators

#### Methods: `GTKWSave.group(...)`, `GTKWSave.begin_group(...)`, `GTKWSave.end_group(...)`

**Signatures:**
```python
@contextmanager
def group(self, name: str, closed: bool = False, highlight: bool = False) -> Generator[None, None, None]: ...

def begin_group(self, name: str, closed: bool = False, highlight: bool = False) -> None: ...

def end_group(self, name: str, closed: bool = False, highlight: bool = False) -> None: ...
```

`group()` emits `begin_group()` before the `with` body and a matching `end_group()` in `finally`, so the closing marker is written even if the body exits with an exception.

`begin_group()` sets flags to `blank | grp_begin`, plus `closed` when `closed=True` and `highlight` when `highlight=True`, then writes `-<name>`. `end_group()` sets flags to `blank | grp_end`, plus `highlight` when requested; when `closed=True`, the end flags also include both `closed` and `collapsed`. It then writes `-<name>`. Group-local color cycling begins at `normal` and the previous color cursor is restored after the group ends.

#### Method: `GTKWSave.blank(...)`

**Signature:**
```python
def blank(self, label: str = '', analog_extend: bool = False, highlight: bool = False) -> None: ...
```

Adds a blank separator or labeled divider. It sets flags to `blank`, plus `analog_blank_stretch` when `analog_extend=True` and `highlight` when `highlight=True`, subject to the shared “emit flags only on change” rule. The output line is `-<label>`; with the default empty label this is exactly `-`. Consecutive blanks with identical flags therefore produce one `@200` flag line followed by multiple `-` lines.

### Component: Vector bit expansion

#### Methods: `GTKWSave.trace_bits(...)` and `GTKWSave.trace_bit(...)`

**Signatures:**
```python
@contextmanager
def trace_bits(
    self,
    name: str,
    alias: Optional[str] = None,
    color: Optional[Union[GTKWColor, str, int]] = None,
    datafmt: str = 'hex',
    highlight: bool = False,
    rjustify: bool = True,
    extraflags: Union[GTKWFlag, Optional[Sequence[str]]] = GTKWFlag(0),
    translate_filter_file: Optional[str] = None,
    translate_filter_proc: Optional[str] = None,
) -> Generator[None, None, None]: ...

def trace_bit(
    self,
    index: int,
    name: str,
    alias: Optional[str] = None,
    color: Optional[Union[GTKWColor, str, int]] = None,
) -> None: ...
```

`trace_bits()` is a context manager for showing a parent vector plus individually listed bits. It first emits the parent vector exactly as `trace(name, alias, color, datafmt, highlight, rjustify, extraflags, translate_filter_file, translate_filter_proc)` would, so the parent uses the caller-supplied `datafmt`. It then switches the current flags for the body to binary format (`bin`) plus any `extraflags`, `highlight`, and `rjustify` flags; translation-filter flags apply only to the parent trace, not to the per-bit body mode. Deprecated `extraflags` forms (`None` or a sequence of names) are accepted here with `DeprecationWarning`, using the same name-matching behavior as `trace()`.

Inside the context, `trace_bit()` writes one bit entry and does not change flags. Its output ordering is: optional `[color] <value>` if `color` is provided, then the bit line. Without an alias the bit line is `(<index>)<name>`; with an alias it is a single line `+{alias} (<index>)<name>`.

On exit from `trace_bits()`, a closing marker is always emitted in `finally`: flags are set to `blank | grp_end | collapsed`, plus `highlight` when the parent was highlighted, then the line `-group_end` is written. This closing marker is emitted even when the context body raises.

## GTKWave translation filters and flag utilities

`vcd.gtkw` provides small utilities for GTKWave viewer integration: `vcd.gtkw.make_translation_filter` builds the text placed in translation-filter files referenced by `GTKWSave.trace(..., translate_filter_file=...)`, and `vcd.gtkw.decode_flags` turns GTKWave `@...` trace flag masks back into readable flag names.

### Component: Translation filter generation

**Import Path**: `from vcd.gtkw import make_translation_filter`

#### Function: `vcd.gtkw.make_translation_filter`

**Signature:**
```python
def make_translation_filter(
    translations: Sequence[Tuple[Any, ...]],
    datafmt: str = 'hex',
    size: Optional[int] = None,
) -> str: ...
```

**Description:**
Builds the complete contents of a GTKWave translation-filter file and returns it as a single string. The result contains one line per translation and does not add an extra trailing newline. Use the same `datafmt` value here as on the corresponding `GTKWSave.trace(...)`; otherwise GTKWave will not match the translated values.

**Parameters:**
- `translations`: sequence of supported tuple shapes:
  - `(value, label)` emits `<formatted-value> <label>`
  - `(value, label, color)` emits `<formatted-value> ?<color>?<label>`
  Tuple lengths other than 2 or 3 are not specially normalized and may raise ordinary Python unpacking errors.
- `datafmt`: one of exactly `'hex'`, `'oct'`, `'dec'`, `'signed'`, `'bin'`, `'real'`, or `'ascii'`.
- `size`: required as an `int` for `'hex'`, `'oct'`, and `'bin'`. Omission or a non-`int` value for these formats raises `AssertionError`.

**Returns:**
- `str`: newline-joined translation lines. If `translations` is empty, the returned string is empty.

**Formatting rules:**
- `'hex'`: zero-padded lowercase hexadecimal with width `ceil(size / 4)` digits.
- `'oct'`: zero-padded octal with width `ceil(size / 3)` digits.
- `'bin'`: zero-padded binary with width exactly `size` digits.
- For `'hex'`, `'oct'`, and `'bin'`, accepted numeric values must satisfy `-(1 << (size - 1)) <= value < (1 << size)`. Negative values are represented in two's-complement form within `size` bits; for example, `(-128, 'Negative')` with `size=8` and default `'hex'` produces `80 Negative`.
- `'dec'` and `'signed'`: use plain decimal integer formatting.
- `'real'`: uses `.16g` formatting, so values such as `44.0` format as `44`.
- `'ascii'`: each value must be either a one-character `str` or an `int` interpreted as a single-byte ASCII code. Integer conversion follows `bytes((value,)).decode('ascii')`, so invalid byte values or non-ASCII bytes propagate Python's built-in conversion errors rather than being coerced.

**Raises:**
- `ValueError(f'invalid datafmt ({datafmt})')` for unsupported `datafmt` strings.
- `AssertionError` if `datafmt` is `'hex'`, `'oct'`, or `'bin'` and `size` is not an `int`.
- `ValueError(f'Value ({value}) not representable in {size} bits')` for out-of-range numeric values in `'hex'`, `'oct'`, or `'bin'`.
- For `'ascii'` values:
  - non-`int`, non-`str` values raise `TypeError(f'Invalid type ({type(value)}) for ascii translation')`;
  - strings whose length is not exactly 1 raise `ValueError(f'Invalid ascii string "{value}"')`;
  - invalid integer byte/ASCII conversions propagate the underlying Python exception.
- Other incompatible value types may raise the ordinary exception produced by Python numeric formatting or tuple unpacking.

**Examples:**
```python
make_translation_filter(size=2, datafmt='bin', translations=[(0, 'Zero'), (1, 'One')])
# returns: '00 Zero\n01 One'

make_translation_filter(datafmt='ascii', translations=[('+', 'Plus', 'Red'), (35, 'Pound', 'Blue')])
# returns: '+ ?Red?Plus\n# ?Blue?Pound'
```

### Component: GTKWave flag decoding

**Import Path**: `from vcd.gtkw import decode_flags`

#### Function: `vcd.gtkw.decode_flags`

**Signature:**
```python
def decode_flags(flags: Union[str, int]) -> List[str]: ...
```

**Description:**
Decodes the hexadecimal flag field used in GTKWave save files into the names of the matching `GTKWFlag` members used by the trace-writing APIs.

**Parameters:**
- `flags`: either an integer bitmask or a hexadecimal string. String inputs may include a leading GTKWave `@` prefix or omit it.

**Returns:**
- `List[str]`: member names for every set flag, in `GTKWFlag` enum iteration order. The result is not alphabetically sorted.

**Behavior and errors:**
- String inputs are parsed as hexadecimal after removing leading `@` characters.
- Invalid hexadecimal strings, unsupported input types, or bit patterns not accepted by the `GTKWFlag` enum propagate the underlying Python `ValueError` or `TypeError`; the function does not return `[]` for invalid input.
- Examples:
  - `decode_flags('@200') == ['blank']`
  - `decode_flags('200') == ['blank']`
  - `decode_flags(0x200) == ['blank']`
  - `decode_flags('@802023') == ['highlight', 'hex', 'rjustify', 'ftranslated', 'grp_begin']`

### Component: Relationship to GTKWave save-file APIs

`make_translation_filter(..., datafmt=...)` and `GTKWSave.trace(..., datafmt=..., translate_filter_file=...)` must agree on the same format string for GTKWave to apply labels correctly. `decode_flags` returns the same flag names used by `GTKWFlag` in `vcd.gtkw`, including display-format names such as `hex`, `dec`, `bin`, `oct`, `signed`, `ascii`, and `real`, plus translation-related names such as `ftranslated` and `ptranslated`.

## Interactive GTKWave streaming

`vcd.gtkw` provides a public helper for launching GTKWave against a VCD file that will continue to grow after the viewer starts. It composes with a separately written GTKWave save file and an external POSIX process pipeline; it does not write VCD data or generate `.gtkw` contents itself.

### Component: Interactive process launcher

**Import Path:** `from vcd.gtkw import spawn_gtkwave_interactive`

#### Function: `spawn_gtkwave_interactive`

**Signature:**
```python
def spawn_gtkwave_interactive(
    dump_path: str,
    save_path: str,
    quiet: bool = False,
) -> None: ...
```

**Description:**
Starts GTKWave in interactive VCD mode for a dump file that is expected to be appended to by another producer. The original Python caller returns `None` after the launcher has spawned a separate Python supervisor process; that supervisor remains alive until the GTKWave process exits and is responsible for cleaning up the helper processes.

**Operational preconditions:**
- `dump_path` is the path to the VCD dump file. The file must already exist and be empty when the pipeline starts; the function does not create, truncate, or validate it.
- `save_path` is the path to a GTKWave save file. GTKWave reads this file immediately, so it must already be completely written.
- The external executables `tail`, `shmidcat`, and `gtkwave` must be available via normal executable lookup on `$PATH`.
- This API is POSIX-oriented and depends on process/file-descriptor behavior not available on Windows.

**Process and data-flow contract:**
The live stream is arranged as a three-stage pipeline with the following externally relevant command arguments and connections:

```text
tail -n +0 -f dump_path | shmidcat | gtkwave --vcd --interactive save_path
```

More precisely:
- `tail` is invoked with arguments `-n`, `+0`, `-f`, and `dump_path`, so it emits the existing file contents from the beginning and then follows appended data.
- `shmidcat` is invoked with no extra arguments. It receives `tail` output on stdin and writes the transformed stream on stdout.
- `gtkwave` is invoked with `--vcd --interactive save_path`. It receives the streamed VCD data on stdin; the dump path is not passed as a GTKWave command-line argument.

The original caller must not block waiting for GTKWave. Instead, the supervisor process waits for GTKWave to exit. After GTKWave exits, the supervisor terminates the `tail` and `shmidcat` helper processes with `SIGTERM`, reaps the GTKWave child, and exits without returning into the caller's Python control flow.

**Parameters:**
- `dump_path` (`str`): path to the already-existing, initially empty VCD file to follow.
- `save_path` (`str`): path to the already-written GTKWave save file to load.
- `quiet` (`bool`, default `False`): when true, only the GTKWave child has its stdout and stderr redirected to `os.devnull`. It does not silence `tail` or `shmidcat`, and it does not change stdin wiring.

**Returns:**
- `None` in the original caller after spawning the supervisor/pipeline.

**Raises / failures:**
- The function defines no custom exception type and performs no explicit path validation.
- OS/process failures during initial spawning can propagate as the normal Python/OS exceptions.
- Failures that occur later in the supervisor or exec'd child processes are not wrapped and are not reported as a return value to the original caller.

### Component: Relationship to save-file and VCD generation

`spawn_gtkwave_interactive()` is intended to be called after static viewer configuration has already been written, commonly with `vcd.gtkw.GTKWSave`. It neither creates nor inspects the `.gtkw` file; it simply passes `save_path` to GTKWave.

A typical workflow is:
1. Write and close the `.gtkw` save file.
2. Create an empty VCD file at `dump_path`.
3. Call `spawn_gtkwave_interactive(dump_path, save_path, quiet=...)`.
4. Append VCD content to `dump_path`, for example using `vcd.writer.VCDWriter` on an open file handle.

There is no direct API coupling between this launcher and `VCDWriter`; the launcher only follows the filesystem path supplied as `dump_path`.

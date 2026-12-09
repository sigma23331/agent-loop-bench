Implement the Python repository from scratch in `/workspace/msgspec-click` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`msgspec-click` is a small Python library that bridges two common building blocks for command-line applications: [`msgspec.Struct`](https://jcristharif.com/msgspec/) models for typed configuration and [Click](https://click.palletsprojects.com/) for CLI parsing. Its purpose is to let a single struct definition drive both your application’s input schema and the Click options exposed to users, reducing the need to hand-write matching option declarations.

The repository is centered on one public Python API, `generate_options`, which inspects a `msgspec.Struct` type and returns a list of `click.Option` objects. Those options can be attached directly to a Click command, and the parsed values can then be passed back into the same struct to construct a validated configuration object. In practice, the main interaction model is: define a struct, optionally attach `msgspec.Meta(..., extra=...)` metadata to customize Click behavior, generate options, and use the resulting keyword arguments to instantiate the struct inside the command.

Major behaviors covered by the library include:
- Mapping struct fields to Click option names, defaults, required flags, and metadata-driven settings such as aliases or help text.
- Translating supported field types into Click-compatible parameter handling, including scalars, string `Literal` choices, lists, fixed-length tuples, and variadic tuples.
- Normalizing optional `TYPE | None` fields for CLI use and raising clear errors when a field annotation cannot be represented as a Click option.
- Preserving collection semantics by converting repeated or multi-value inputs into concrete Python lists and tuples suitable for struct construction.

## Struct-driven option generation

This ability exposes the package-level API that turns a `msgspec.Struct` schema into Click options. A caller defines a struct, optionally annotates fields with `msgspec.Meta(extra=...)`, and receives ready-to-attach `click.Option` objects whose option names, defaults, required status, and high-level type handling follow the struct definition.

### Component: Public option generator

**Import Path**: `from msgspec_click import generate_options`

The package root re-exports `generate_options` as the public API; `__all__` contains only `['generate_options']`. The implementation is backed by the repository symbol `src.msgspec_click._core.generate_options`, but callers should rely on the package-root import above rather than a `src.` import path.

#### Function: `generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]:
    ...
```

**Parameters:**
- `struct`: a `msgspec.Struct` subclass whose fields should be converted into Click options.

**Returns:**
- `list[click.Option]`: one instantiated Click option per struct field, in the same order as the struct field declaration order. This ordering is part of the contract so the result can be appended directly to `click.Command.params`.

**Raises:**
- `TypeError` with message ``Unsupported type for field `{name}`: {ftype}`` when a field resolves to an unsupported inspected msgspec type. The suffix is the inspected type class representation, not necessarily the original annotation string.
- `TypeError` with message ``Only `TYPE_DEF | None` union types are supported for field `{name}`: {field_type}`` when a union field is not an accepted optional-union shape.
- `TypeError` with message ``Error generating option for field `{name}`, {error}`` when a recognized high-level field category fails its type-specific option setup.

### Component: Baseline field-to-option mapping

For each struct field, `generate_options` derives the Click parameter name from msgspec’s encoded field name. By default, a field named `some_field` produces the long option flag `--some-field`, while the Click destination remains the encoded field name.

Required/default precedence is:
1. Start with Click settings supplied by `msgspec.Meta(extra=...)` if present.
2. Consume `params` specially as Click option declarations; it is not forwarded as a Click keyword argument.
3. If the struct field is required, force `required=True`, overriding any metadata-supplied `required=False`.
4. Otherwise, if metadata did not provide `default` and the struct field default is not `msgspec.NODEFAULT`, use the struct default as the Click default.

For a required field with no default, no struct default is forwarded; the resulting Click option reports `required=True` and `default=None` in its option information. For a non-required field, a metadata-provided `default` wins over the struct field default.

### Component: Metadata interaction

Only `msgspec.Meta(extra=...)` affects Click option generation. Other `Meta` attributes, such as `description`, are ignored by this API and do not become Click help text or other settings.

`extra` may contain normal `click.Option` keyword arguments such as `help`, `prompt`, `hide_input`, `confirmation_prompt`, `count`, `nargs`, `default`, or `cls`. The `cls` setting selects the option class used to instantiate the generated option; when omitted, `click.Option` is used.

The `params` key controls the Click option declarations:
- If no custom `params` are supplied, the only declaration is the generated long flag, such as `--field` or `--some-field`.
- If custom `params` are supplied and the generated long flag is absent, append the bare field name as the destination declaration unless the last supplied parameter already equals the field name. For example, `params=['-f']` yields a short-only visible option while preserving the Click parameter name `field`; `params=['-f', '--field']` does not append anything because the canonical long flag is already present.

### Component: Supported high-level field categories

`generate_options` supports the following inspected field categories at the top level: `str`, `bool`, `int`, `float`, list fields, fixed-length tuple fields, variadic tuple fields, string `Literal` fields, and optional unions of the accepted form below. Exact scalar, collection, literal, and tuple conversion details belong to the type-specific abilities, but the generator is responsible for dispatching to those conversions and returning concrete `click.Option` objects.

Optional unions are accepted only when the inspected union has exactly two members and the second member is `None`: `TYPE_DEF | None` / `Union[TYPE_DEF, None]` in that positional shape. Accepted optional unions are generated as the non-`None` member type with Click default forced to `None`. Other union shapes, including unions with more than two members or two-member unions that do not end in `None`, raise the union `TypeError` described above.

A notable Click-visible scalar setting handled during generation is integer count mode: for an `int` field whose metadata sets `count=True`, the option remains in Click count mode; if the current default is not already a `list`, the generated Click default is replaced with `[]`, while an explicit list default is preserved.

### Component: Error surface

Unsupported field annotations fail before an option is appended for that field. Recognized categories may still fail during setup; those failures are reported as field-scoped `TypeError`s using the wrapper message ``Error generating option for field `{name}`, ...``. This preserves the field name in all generation-time errors while keeping unsupported top-level types and unsupported union shapes distinguishable by their exact message prefixes.

## Field metadata to Click mapping

This ability describes how `msgspec-click` turns a `msgspec.Struct` field’s exported name, default/required state, and `msgspec.Meta(extra=...)` customizations into the public shape of the generated `click.Option` objects.

### Component: Public metadata-aware option generation

**Import Path**: `from msgspec_click import generate_options`

#### Function: `generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]: ...
```

**Parameters:**
- `struct`: a `msgspec.Struct` subclass whose fields should become Click options.

**Returns:**
- `list[click.Option]`: one option per struct field, preserving struct field order.

**Raises:**
- `TypeError`: for unsupported field types, unsupported union shapes, or failures while applying type-specific option settings. Type-specific failures are exposed with the prefix ``Error generating option for field `{name}`, ...``.

### Component: Field names and option declarations

- The Click parameter name is based on each field’s msgspec encoded name (`field.encode_name`), not necessarily the raw Python attribute spelling.
- Without custom metadata parameters, the generated option has one canonical long flag: `--{name}` with underscores replaced by hyphens. For example, `some_field` becomes `--some-field` and the Click option name remains `some_field`.
- `Annotated[..., Meta(extra={"params": ...})]` may replace or add option declarations. The `params` value is used as Click’s option declaration list, with these observable rules:

| Metadata `params` situation | Resulting declaration behavior |
| --- | --- |
| No custom `params` | Use only the canonical long flag, e.g. `['--field-name']`. |
| Custom `params` includes the canonical long flag | Use the custom declarations as supplied. |
| Custom `params` omits the canonical long flag and its last declaration is already the bare field name | Use the custom declarations as supplied; Click uses the bare field name as the destination. |
| Custom `params` omits the canonical long flag and its last declaration is not the bare field name | Append the bare field name as the destination declaration, so aliases such as `['-f']` still produce a Click parameter named `field`. |

Consequently, `Meta(extra={'params': ['-f', '--field']})` exposes `opts == ['-f', '--field']`, while `Meta(extra={'params': ['-f']})` exposes `opts == ['-f']` and still has Click name `field`.

### Component: Metadata consumption boundary

Only `msgspec.Meta(extra=...)` participates in Click option construction. Other `Meta(...)` attributes, such as `description`, are ignored by this library; for example, a field annotated only with `Meta(description='foo')` does not get Click help text from that description.

When `extra` is present:
- The special key `params` is consumed for option declarations and must not be forwarded to `click.Option` as a keyword argument.
- The remaining keys are forwarded as Click option keyword settings, subject to the precedence rules below.
- Option construction treats `params` as removed from the metadata settings before forwarding the rest. If an implementation reuses the same internal metadata mapping object while doing this, that mapping will no longer contain `params`; the important public contract is that `params` controls declarations and is not passed as a Click kwarg.

Common pass-through keys include `help`, `prompt`, `hide_input`, `confirmation_prompt`, `count`, `nargs`, `default`, and `required`. The special key `cls` selects the option class to instantiate and is not passed onward as a normal Click keyword; if absent, `click.Option` is used.

### Component: Required and default precedence

Required/default handling is applied after metadata settings are read:

- A struct-required field always produces `required=True`, even if `extra` contains `required=False`.
- Metadata can influence `required` only for fields that are not required by the struct definition.
- If the field is not struct-required and `extra` contains `default`, that metadata default wins over the struct field default.
- If the field is not struct-required, metadata did not supply `default`, and the struct field default is not `msgspec.NODEFAULT`, the struct field default is used as the Click default.
- If no default is supplied by metadata or the struct, Click receives no explicit default from this layer.

Type-specific handling may further adjust settings after these rules. For example, integer fields with `count=True` preserve Click count mode and use a list default (`[]`) unless metadata already supplied a list default.

### Component: Optional-union effect on defaults

Optional unions are primarily a type-normalization feature, but they affect field/default mapping:

- Accepted shape: `TYPE | None` / `Union[TYPE, None]` with exactly one concrete type plus `None`.
- Unsupported union shapes raise `TypeError` with message prefix:
  ```text
  Only `TYPE_DEF | None` union types are supported for field `{name}`: {field_type}
  ```
- For an accepted optional union, type generation proceeds using the non-`None` member, and the effective struct fallback default becomes `None`.
- A metadata-provided `default` still takes precedence over that `None` fallback.
- Requiredness is still determined by the struct field itself: an optional-union annotation without a struct default remains a required Click option, while `field: Union[str, None] = None` is not required and has default `None`.

## Supported scalar and choice types

`msgspec-click` maps scalar `msgspec.Struct` field annotations to ordinary Click option behavior, and maps string `Literal` annotations to constrained choices. This ability is exposed through the same public option-generation entry point used by the rest of the package.

### Component: Public scalar and choice option generation

**Import Path**: `from msgspec_click import generate_options`

#### Function: `msgspec_click.generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]: ...
```

**Parameters:**
- `struct`: a `msgspec.Struct` subclass whose fields should become Click options.

**Returns:**
- `list[click.Option]`: one generated option per struct field, in struct field order.

**Raises:**
- `TypeError` for unsupported top-level annotations, with exact message format:
  ```text
  Unsupported type for field `{name}`: {ftype}
  ```
- `TypeError` for unsupported union shapes, with exact message prefix:
  ```text
  Only `TYPE_DEF | None` union types are supported for field `{name}`: {field_type}
  ```
  The trailing `{field_type}` is the inspected union type representation.
- `TypeError` for invalid literal choices, surfaced as:
  ```text
  Error generating option for field `{name}`, only `str` literals are supported
  ```

**Notes (Logic & Behavior):**
- The public package export for this ability is `generate_options`; scalar handling internals are not part of the public API.
- Field naming, metadata merging, and default precedence follow the field-metadata mapping rules: metadata `extra` is applied before scalar-specific handling, and a metadata-provided `default` overrides the struct field default.
- By default, a field named `some_field` uses the option flag `--some-field`.
- Required struct fields become Click options with `required=True` and `default=None` unless a supported normalization rule changes the effective default.
- Non-required struct fields forward their struct default unless metadata already supplied `default`.

### Component: Scalar annotation contracts

`generate_options` supports the scalar annotations below. The listed properties are observable on the generated `click.Option`, including through `to_info_dict()`.

| Annotation | Generated Click behavior |
| --- | --- |
| `str` | A normal non-flag option using Click text conversion. The option has `is_flag=False`, `flag_value=True`, `nargs=1`, `multiple=False`, and type info `{'name': 'text', 'param_type': 'String'}`. |
| `bool` | A single flag option, not a paired `--foo/--no-foo` declaration. The option has `is_flag=True`, `flag_value=True`, `secondary_opts=[]`, `nargs=1`, and type info `{'name': 'boolean', 'param_type': 'Bool'}`. The struct default is preserved; for `field: bool = False`, `default` is `False` and `required` is `False`. |
| `int` | A normal non-flag option using integer conversion. For `field: int = 0`, the option has `default=0`, `is_flag=False`, `count=False`, and type info `{'name': 'integer', 'param_type': 'Int'}`. |
| `float` | A normal non-flag option using float conversion. For `field: float = 0.0`, the option has `default=0.0`, `is_flag=False`, and type info `{'name': 'float', 'param_type': 'Float'}`. |

#### Integer `count=True` metadata

For an integer field whose `msgspec.Meta(extra=...)` supplies `count=True`, `generate_options` preserves Click count-mode behavior instead of forcing the normal integer type. The generated option has `count=True`, `is_flag=False`, `flag_value=True`, `nargs=1`, and Click reports an integer-range type:

```python
{
    'name': 'integer range',
    'param_type': 'IntRange',
    'min': 0,
    'max': None,
    'min_open': False,
    'max_open': False,
    'clamp': False,
}
```

The effective default is adjusted only when needed for Click count mode: if the current effective default is not already a `list`, it becomes `[]`; if metadata already supplied a list default such as `default=[]`, that list default is preserved.

### Component: Optional scalar unions

Scalar optional unions are accepted only in the narrow form `TYPE | None` / `typing.Union[TYPE, None]`, with exactly one supported underlying type and `None` as the second union member. After validation, the underlying scalar type determines Click conversion.

For the common declaration:
```python
field: Union[str, None] = None
```

the generated option is an ordinary non-required string option with `default=None`, `required=False`, `is_flag=False`, `flag_value=True`, `nargs=1`, and type info `{'name': 'text', 'param_type': 'String'}`. The normalization forces the effective default to `None`; the required flag still follows the struct field’s required/default semantics.

Rejected examples include `Union[str, int, None]` and `Union[str, int]`; both raise `TypeError` with the union error prefix documented above.

### Component: String `Literal` choices

`typing.Literal[...]` fields are supported only when every literal value is a `str`. Such a field becomes a normal non-flag Click choice option over those strings.

For:
```python
field: Literal['foo', 'bar'] = 'foo'
```

the generated option has `default='foo'`, `is_flag=False`, `flag_value=False`, `multiple=False`, `nargs=1`, and type info equivalent to:

```python
{
    'name': 'choice',
    'param_type': 'Choice',
    'case_sensitive': True,
    'choices': ('bar', 'foo'),
}
```

The choice is case-sensitive. Non-string literals such as `Literal[1, 2]` are rejected and surface through `generate_options` as exactly:

```text
Error generating option for field `field`, only `str` literals are supported
```

## Collection and tuple argument handling

`msgspec-click` supports collection annotations by having `generate_options` convert `msgspec.Struct` list and tuple fields into Click options with collection-aware type conversion, arity, repetition, defaults, and validation rules.

### Component: Public collection handling in `generate_options`

**Import Path**: `from msgspec_click import generate_options`

#### Function: `generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]: ...
```

For this ability, `generate_options` recognizes `list`, `list[T]`, fixed-length `tuple[T1, T2, ...]`, variadic `tuple[T, ...]`, and untyped `tuple` fields after the shared metadata/default/optional-union normalization rules have been applied.

**Collection item support:** collection item annotations are limited to `str`, `typing.Any`, `int`, `float`, and `bool`. Untyped items and `Any` are treated as string-like Click text values. Nested collections or other complex item annotations are unsupported and fail during option generation.

**Raises:** collection-specific failures are surfaced as `TypeError` from `generate_options` with the field name prefix:
```text
Error generating option for field `{name}`, {reason}
```

### Component: List field contract

List annotations generate an option that accepts one or more values and returns a concrete Python `list` after Click parsing, not Click's usual tuple aggregate for repeated values.

**Supported annotations:** `list`, `list[Any]`, `list[str]`, `list[int]`, `list[float]`, and `list[bool]`.

**Observable option shape, when no metadata `nargs` is supplied:**
- `param_type_name == 'option'`
- `is_flag == False`
- `multiple == True`
- `nargs == 1`
- `type == {'name': 'List', 'param_type': 'List'}` in `click.Option.to_info_dict()`
- if the struct field default is `[]` and metadata does not explicitly provide a Click `default`, the generated Click option has `default is None`; the list default from the struct is intentionally not preserved as Click's default.

**When metadata supplies `nargs`:**
- the effective `nargs` is the metadata value;
- `multiple` remains `False` unless explicitly configured elsewhere;
- the option still exposes the custom `List` parameter type and returns a concrete Python `list` after conversion.

**Item conversion:**
- `str` and `Any` items use Click string/text conversion;
- `int` items use Click integer conversion;
- `float` items use Click float conversion;
- `bool` items use Click boolean conversion.

**Unsupported list items:**
An unsupported item annotation, such as `list[set]`, raises `TypeError` through `generate_options` with a message beginning:
```text
Error generating option for field `field`, type of item is unsupported:
```

### Component: Fixed-length tuple field contract

Fixed-length tuples such as `tuple[str, int]` generate a non-repeated Click option backed by `click.Tuple`, with per-position conversion.

**Supported annotations:** each tuple position may be `Any`, `str`, `int`, `float`, or `bool`. Mixed tuples are supported, for example `tuple[Any, str, int, float, bool]`.

**Observable option shape:**
- `param_type_name == 'option'`
- `is_flag == False`
- `multiple == False`
- `type['param_type'] == 'Tuple'`
- `type['types']` contains one Click type-info entry per tuple position, in tuple annotation order;
- for normal tuple defaults, `flag_value == False` and the tuple default is preserved in `to_info_dict()`.

**Arity and metadata precedence:**
For `tuple[T1, ..., Tn]`, the effective `nargs` is always `n`, the number of tuple positions. Any `nargs` value supplied through metadata is overwritten by the tuple arity; it is not validated as an independent user setting.

**Defaults:**
If the struct field has a tuple default such as `('foo', 'bar')`, that tuple is preserved as the generated Click option default. For a supported optional fixed tuple union, such as `Union[tuple[Any, Any], None]` with metadata `nargs=2` and struct default `None`, the generated option uses `default is None`, `multiple == False`, and `nargs == 2`; Click may report `flag_value == True` for this `None` default case.

**Unsupported fixed-tuple items:**
An unsupported item annotation raises a wrapped `TypeError`. The inner reason identifies the failing position with a 1-based index, for example:
```text
Error generating option for field `field`, type of item #1 is unsupported:
```

### Component: Variadic and untyped tuple field contract

Variadic tuples such as `tuple[str, ...]` and untyped `tuple` are supported only when the Click arity is supplied through metadata, for example with `msgspec.Meta(extra={'nargs': 2})`.

**Supported annotations:** `tuple`, `tuple[Any, ...]`, `tuple[str, ...]`, `tuple[int, ...]`, `tuple[float, ...]`, and `tuple[bool, ...]`. Untyped `tuple` behaves like a variadic tuple of string-like values.

**Observable option shape when valid:**
- `param_type_name == 'option'`
- `is_flag == False`
- `multiple == False`
- `nargs` is the metadata-provided value and is preserved;
- `type['param_type'] == 'Tuple'`;
- the tuple type contains the same item converter repeated `nargs` times;
- valid tuple defaults are preserved, e.g. a default of `('foo', 'bar')` with `nargs=2` remains the Click default and yields `flag_value == False`.

**Required `nargs`:**
If `nargs` is missing for `tuple` or `tuple[T, ...]`, `generate_options` raises exactly:
```text
Error generating option for field `field`, `nargs` is required
```

**Default length validation:**
For variadic tuples, the current default must have length equal to `nargs`. If not, `generate_options` raises exactly this message form:
```text
Error generating option for field `field`, default value must be of length `nargs`: {nargs}
```
For example, `nargs=2` with default `()` raises:
```text
Error generating option for field `field`, default value must be of length `nargs`: 2
```

**Unsupported variadic item type:**
Unsupported item annotations, such as `tuple[set, ...]`, raise a wrapped `TypeError` with a message beginning:
```text
Error generating option for field `field`, type of item is unsupported:
```

**Optional-union caveat:**
Optional-union normalization sets the effective default to `None` before collection-specific handling. This is supported for fixed-length tuple unions as described above. For variadic tuple unions, the required default-length check still applies, so a `None` default is not a valid variadic tuple default for this generation path.

## Optional union normalization

`msgspec-click` treats a narrowly defined optional-union annotation as a nullable form of an otherwise supported field type. The public API does not create a special Click union type; it unwraps the accepted `TYPE | None` shape, applies the normal scalar/list/tuple/literal option rules to `TYPE`, and uses Click defaults to represent omitted values.

### Component: Public option generation for optional unions

**Import Path**: `from msgspec_click import generate_options`

#### Function: `msgspec_click.generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]: ...
```

**Parameters:**
- `struct`: a `msgspec.Struct` subclass whose fields should be converted into Click options.

**Returns:**
- `list[click.Option]`: one generated option per struct field, in struct field order.

**Raises:**
- `TypeError`: for unsupported union shapes, with this message format:
  ```text
  Only `TYPE_DEF | None` union types are supported for field `{name}`: {field_type}
  ```
- `TypeError`: after a union is accepted, if the unwrapped non-`None` type is unsupported or its normal type-specific option generation fails. Top-level unsupported types use the usual `Unsupported type for field `{name}`: ...` form; deeper type-specific failures use the usual `Error generating option for field `{name}`, ...` form.

### Component: Accepted optional-union shape

A union is accepted only when the inspected msgspec field type reports exactly two members and the second inspected member is `None`. In practical terms, annotations such as `str | None` and `typing.Union[str, None]` are supported when `msgspec.inspect` reports them as `(StrType, NoneType)`.

The rule is order-sensitive at the inspected-type level: it is not enough for a two-member union merely to contain `None` somewhere. A union reported as `(NoneType, StrType)` is rejected by the same unsupported-union `TypeError` as any other invalid union. Multi-type unions such as `Union[str, int, None]` and two-member non-optional unions such as `Union[str, int]` are also rejected with the exact message format shown above.

### Component: Normalization effects

For an accepted optional union, option generation proceeds as if the field were annotated with the non-`None` member type. Therefore:
- `str | None` behaves like a string option, with Click's text parameter type.
- `int | None`, `float | None`, and `bool | None` follow the same scalar handling as their non-union forms.
- Optional list, fixed tuple, variadic tuple, and string `Literal` unions follow the same collection and choice rules as the underlying type, including any required metadata such as `nargs` for variadic tuples and the same wrapped error messages when the underlying type configuration is invalid.

The effective default for an accepted optional union is forced to `None` before the normal non-required default propagation runs. This means a field declared with a non-`None` struct default, such as `field: str | None = "value"`, still generates a Click option whose default is `None` unless metadata supplies a Click `default`.

Metadata-provided defaults retain their normal precedence. If `msgspec.Meta(extra={"default": ...})` supplies a `default`, that metadata value is forwarded to Click instead of the union-normalized `None` default.

Union normalization does not independently decide whether the option is required. Requiredness still follows the general field rules used by `generate_options`: fields that msgspec reports as required produce `required=True`; non-required fields use the default behavior described above unless overridden by metadata.

### Component: Observable option outcomes

For a struct field equivalent to:
```python
field: Union[str, None] = None
```
the generated option is a normal string option with these relevant Click info fields:
- `opts == ['--field']`
- `name == 'field'`
- `required is False`
- `default is None`
- `multiple is False`
- `nargs == 1`
- `type == {'name': 'text', 'param_type': 'String'}`

For an optional fixed tuple such as an annotated `Union[tuple[Any, Any], None]` with metadata `extra={'nargs': 2}`, the union is first accepted as nullable and then tuple handling applies. The resulting option keeps `default is None`, has `nargs == 2`, and uses Click's tuple parameter type for the two underlying items.

For invalid declarations such as `Union[str, int, None]`, `Union[str, int]`, or an inspected union whose second member is not `None`, `generate_options` raises `TypeError` before constructing the Click option, using:
```text
Only `TYPE_DEF | None` union types are supported for field `field`: UnionType...
```

## List value coercion helpers

This ability describes the observable list-field behavior exposed through `generate_options`: list annotations become Click options that coerce individual CLI tokens with the appropriate item type and return concrete Python `list` values instead of Click's usual tuple aggregates.

### Component: Public list behavior through `generate_options`

**Import Path**: `from msgspec_click import generate_options`

#### Function: `generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]: ...
```

**List-field contract:**
When a `msgspec.Struct` field is annotated as `list` or `list[T]`, `generate_options` returns a `click.Option` configured with a custom list parameter type. The generated option exposes the following list-specific shape through `to_info_dict()`:

- `type == {'name': 'List', 'param_type': 'List'}`
- default mode, with no metadata-provided `nargs`:
  - `multiple == True`
  - `nargs == 1`
- grouped-value mode, when `nargs` is already supplied through `msgspec.Meta(extra={...})` before list handling:
  - `multiple == False`
  - `nargs` remains the supplied value, such as `2`
- for ordinary struct defaults such as `field: list = []` or `field: list[int] = []`, the generated Click option has `default == None`; the struct's `[]` default is not forwarded into Click for these standard list options.

If metadata explicitly supplies a Click `default` in `Meta(extra={'default': ...})`, that metadata default follows the repository's general metadata precedence rules.

**Supported item types:**
- untyped `list` and `list[Any]`: string-like Click conversion
- `list[str]`: string conversion
- `list[int]`: integer conversion
- `list[float]`: float conversion
- `list[bool]`: boolean conversion

Unsupported list item annotations raise `TypeError` from `generate_options` with the message prefix:
```text
Error generating option for field `{name}`, type of item is unsupported:
```

### Component: Parsed-value normalization

List options must yield a concrete Python `list` after Click parsing in both supported list input modes:

- **Repeatable mode**: when no `nargs` is supplied, the option is repeatable (`multiple=True`) and repeated occurrences are normalized into a list.
- **Grouped-value mode**: when `nargs` is supplied through metadata, the option is a normal non-multiple Click option that consumes that many values for one occurrence, and the final parsed aggregate is still normalized into a list rather than left as a tuple.

Per-item conversion should use Click's own conversion semantics for the selected item type, including Click's normal error behavior, rather than a separate custom parser.

### Component: Internal list helpers

The implementation uses supporting helpers named `_set_list`, `ListOption`, and `ListParamType` to realize the public behavior above. They are not re-exported by the package-level API; document them as internal mechanisms only:

- `_set_list` is the list-field configurator used during option generation. It selects the supported item converter, installs the list-specific option/type helpers, enables `multiple=True` only when no `nargs` setting is present, and raises the unsupported-item `TypeError` that `generate_options` wraps with the field name.
- `ListOption` is a custom Click option subclass whose behavioral role is to normalize Click's converted aggregate to `list`.
- `ListParamType` is a custom Click parameter type whose public-facing metadata name is `List`; it delegates each incoming element to the underlying Click item type so generated options report `{'name': 'List', 'param_type': 'List'}` while retaining normal Click item conversion behavior.

## Type validation and error reporting

`msgspec-click` performs validation while converting inspected `msgspec.Struct` fields into Click options. This ability describes the public error surface of option generation: which type shapes are accepted, which misconfigurations are rejected, and how field-specific errors are reported.

### Component: Public validation surface of `generate_options`

**Import Path**: `from msgspec_click import generate_options`

#### Function: `msgspec_click.generate_options`

**Signature:**
```python
def generate_options(struct: type[msgspec.Struct]) -> list[click.Option]: ...
```

**Parameters:**
- `struct`: a `msgspec.Struct` subclass to inspect.

**Returns:**
- `list[click.Option]`: one generated Click option per struct field, in struct field order, if all fields pass validation.

**Raises:**
- `TypeError` for every option-generation failure observed by callers of this function.
- Unsupported top-level field annotations raise:
  ```text
  Unsupported type for field `{name}`: {ftype}
  ```
- Unsupported union shapes raise:
  ```text
  Only `TYPE_DEF | None` union types are supported for field `{name}`: {field_type}
  ```
- Type-specific validation failures are converted to a fresh field-scoped `TypeError` with no displayed original exception chaining:
  ```text
  Error generating option for field `{name}`, {error_message}
  ```
  This wrapper is also used when the lower-level validation problem originated as a `ValueError`.

**Supported top-level type categories:**
- `str`, `bool`, `int`, and `float`
- `list` / `list[T]`
- fixed-length `tuple[...]`
- variadic or untyped tuple forms such as `tuple[T, ...]` and `tuple`
- `typing.Literal[...]`, limited to string literal members
- a narrow optional-union form, described below

Any other inspected field type, such as `set`, `dict`, nested unsupported containers, bytes-like types, or other msgspec-inspected categories not listed above, must be rejected with the unsupported-type `TypeError` rather than partially converted.

### Component: Union and metadata validation interactions

Union acceptance is structural, not semantic. A union is accepted only when the inspected union has exactly two members and the second member is `None`. Accepted examples are shapes equivalent to `Union[T, None]` where `T` is first and `None` is second. Reordered forms such as `Union[None, T]`, unions with more than two members, and two-member unions without `None` in the second position are rejected with the exact unsupported-union message shown above.

When an optional union is accepted, generation continues using the first union member as the effective field type and sets the effective default to `None` before type-specific validation. This means supported optional scalar and fixed-tuple fields behave like their underlying type with a `None` default. Type-specific validation still runs after this normalization; for tuple-like fields, required metadata such as `nargs` is still required where that tuple form needs it.

`msgspec.Meta(extra=...)` is mostly passed through as Click option configuration and is not broadly validated by this layer. The important side effect is that the `params` key is consumed destructively: option generation pops `params` from the actual `extra` mapping supplied to `Meta`, then forwards the remaining keys as Click settings. Invalid arbitrary Click keyword arguments are not prevalidated here; they are left to Click option construction.

### Component: Collection and literal validation rules

The collection validators are internal implementation details, but their public behavior is visible through `generate_options` errors.

**List fields:**
- Accepted item types are `str`, `Any`, `int`, `float`, and `bool`; untyped `list` is treated like string-like items.
- Unsupported item annotations raise through `generate_options` as:
  ```text
  Error generating option for field `{name}`, type of item is unsupported: {itype}
  ```
- If `nargs` is omitted, list options use repeated-value behavior; if `nargs` is supplied in metadata, that value is respected for grouped input. These are configuration effects, not separate validation failures.

**Fixed-length tuple fields:**
- Each tuple position is validated independently.
- Accepted item types are `str`, `Any`, `int`, `float`, and `bool`.
- Unsupported item annotations raise through `generate_options` as:
  ```text
  Error generating option for field `{name}`, type of item #{i} is unsupported: {itype}
  ```
  where `{i}` is 1-based.
- On success, the effective Click `nargs` is the tuple length, even if metadata supplied a different value.

**Variadic and untyped tuple fields:**
- Metadata must provide `nargs`; otherwise callers receive:
  ```text
  Error generating option for field `{name}`, `nargs` is required
  ```
- If a default value is present, its length must match `nargs`; otherwise callers receive:
  ```text
  Error generating option for field `{name}`, default value must be of length `nargs`: {nargs}
  ```
- Accepted repeated item types are `str`, `Any`, `int`, `float`, and `bool`; unsupported item annotations raise:
  ```text
  Error generating option for field `{name}`, type of item is unsupported: {itype}
  ```

**Literal fields:**
- Every literal value must be a `str`.
- Non-string literal members raise through `generate_options` as:
  ```text
  Error generating option for field `{name}`, only `str` literals are supported
  ```

### Component: Internal boundary

Only `generate_options` is the public interface for this ability. The internal validation helpers and dispatch structures may be organized however the implementation chooses, as long as the supported type categories, metadata side effect, and exact public `TypeError` messages above are preserved.

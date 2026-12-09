Implement the Python repository from scratch in `/workspace/patito` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

Patito is a Python library for schema-driven dataframe work. It combines Pydantic models with Polars dataframes so that one model definition can serve both as a typed row object and as the schema for tabular data. In practice, this gives applications a single place to declare column names, types, defaults, uniqueness rules, derived fields, and validation constraints, then apply those rules consistently across dataframe ingestion, transformation, and row-level access.

The primary interface is the Python API. Users define subclasses of `patito.Model`, then work with ordinary Polars data through Patito’s model-aware `DataFrame` and `LazyFrame` wrappers or by calling model class methods directly. The library is centered on validating incoming data, normalizing columns to model names, casting and deriving schema-defined columns, filling defaults, and converting validated rows back into Pydantic model instances. Patito also supports pandas as an optional input path, but the codebase is clearly Polars-first.

Major workflows include:
- **Schema definition with `Model` and `Field`** for dataframe-compatible types, aliases, defaults, uniqueness, and derived columns.
- **Dataframe validation and normalization** against model schemas, with aggregated, human-readable validation errors.
- **Model-aware dataframe operations** through Patito `DataFrame` and `LazyFrame` classes, including casting, dropping non-model columns, deriving fields, and unaliasing input columns.
- **Row-oriented access and test data generation** by turning single rows into model objects and synthesizing example dataframes that satisfy the declared schema.

Patito is therefore best understood as a dataframe modeling layer for Python projects that want stronger contracts around tabular data without leaving the Polars ecosystem.

## Schema-first model definitions

Patito’s schema-first workflow lets users define dataframe schemas by subclassing `Model`: the same class is a Pydantic row model and the source of column metadata, defaults, nullability, uniqueness, derived-column metadata, and Polars dtype information.

### Component: Public model imports and class creation

#### Class: `src.patito.pydantic.Model`

**Import Path**: primary test-side form `from src.patito.pydantic import Model`; public forms `from patito.pydantic import Model`, `from patito import Model`, and `import patito as pt` then `pt.Model`.

```python
class Model(pydantic.BaseModel, metaclass=ModelMetaclass): ...
```

Every concrete `Model` subclass receives model-bound `DataFrame` and `LazyFrame` classes as `MyModel.DataFrame` and `MyModel.LazyFrame`; each is a subclass of Patito’s dataframe wrapper and has `.model is MyModel`.

#### Class: `src.patito.pydantic.ModelMetaclass`

**Import Path**: `from src.patito.pydantic import ModelMetaclass`; public module form `from patito.pydantic import ModelMetaclass`.

`src.patito.pydantic.ModelMetaclass` owns the observable class-level schema properties on `Model` subclasses:

- `src.patito.pydantic.ModelMetaclass.columns -> list[str]`: model field names in declaration order.
- `src.patito.pydantic.ModelMetaclass.column_infos -> Mapping[str, ColumnInfo]`: one `ColumnInfo` per field, including fields without Patito metadata and fields with aliases; metadata comes from Patito `Field(...)` options.
- `src.patito.pydantic.ModelMetaclass.model_schema -> Mapping[str, Any]`: Pydantic JSON-schema-like mapping with top-level `properties`, `required`, `type`, and `title`. Each property includes a boolean `required` key. Nested model definitions are available under `$defs` keyed by nested model class name, and the resolved nested schema is also copied into the field property entry. Mixed-type enum annotations raise `TypeError` with mixed-enum wording.
- `src.patito.pydantic.ModelMetaclass.dtypes -> dict[str, pl.DataType]`: default Polars dtype per field. Important defaults include `str -> pl.String()`, `int -> pl.Int64()`, `float -> pl.Float64()`, `bool -> pl.Boolean()`, `date -> pl.Date()`, `datetime -> pl.Datetime()` or timezone-aware `pl.Datetime(time_zone=...)` when specified, `timedelta -> pl.Duration()`, `time -> pl.Time()`, `None -> pl.Null()`, `Literal["a", ...] -> pl.Enum([...])`, nested models -> `pl.Struct(...)`, and lists -> `pl.List(inner)`.
- `src.patito.pydantic.ModelMetaclass.valid_dtypes -> Mapping[str, frozenset | DataTypeGroup]`: accepted Polars dtypes per field. `int` accepts integer and float dtype groups; `float` accepts float dtypes; string literals accept both `pl.Enum([...])` and `pl.String`; explicit `Field(dtype=...)` restricts the set to that dtype; nested structs intentionally accept only their default struct dtype.
- `defaults -> dict[str, Any]`: fields with schema defaults mapped to their default values.
- `non_nullable_columns -> set[str]`: fields whose annotation is not optional and not null-only.
- `src.patito.pydantic.ModelMetaclass.nullable_columns -> set[str]`: `columns - non_nullable_columns`; based on optional/`None` annotations rather than default values alone.
- `unique_columns -> set[str]`: fields declared with `Field(unique=True)`.
- `src.patito.pydantic.ModelMetaclass.derived_columns -> set[str]`: fields whose `ColumnInfo.derived_from` is not `None`.

### Component: Schema validation, dataframe validation, and row construction

#### `src.patito.pydantic.Model.validate_schema`

```python
@classmethod
def validate_schema(cls: type[ModelType]) -> None: ...
```

For each field, if `Field(dtype=...)` is present, the explicit dtype must be compatible with the annotation; otherwise the annotation must have a resolvable default Polars dtype. Raises `ValueError` with messages beginning like `Invalid dtype String` / `Invalid dtype Float32` / `Invalid dtype UInt32` for incompatible explicit dtypes, or `Unable to determine default dtype for annotation ... Please provide a valid default polars dtype via the `dtype` argument to `Field`.` for ambiguous annotations. Unsupported mixed enum values raise `TypeError` containing `Mixed type enums not supported` or equivalent mixed-enum wording.

#### `src.patito.pydantic.Model._schema_properties`

```python
@classmethod
def _schema_properties(cls: type[ModelType]) -> Mapping[str, Any]: ...
```

Returns exactly `cls.model_schema["properties"]`.

#### `src.patito.pydantic.Model.from_row` and `src.patito.pydantic.Model._from_polars`

```python
@classmethod
def from_row(cls: type[ModelType], row: pd.DataFrame | pd.Series | pl.DataFrame, validate: bool = True) -> ModelType: ...

@classmethod
def _from_polars(cls: type[ModelType], dataframe: pl.DataFrame, validate: bool = True) -> ModelType: ...
```

`from_row` accepts a one-row Polars dataframe, pandas dataframe, or pandas series. Pandas dataframes are converted to Polars; pandas series are instantiated from `dict(row.items())` with normal model validation. Unsupported inputs raise `TypeError(f"{ModelName}.from_row not implemented for {type(row)}.")`, for example `Model.from_row not implemented for <class 'NoneType'>.`

`_from_polars` requires a `polars.DataFrame` with exactly one row. Wrong type raises `TypeError("<ModelName>._from_polars() must be invoked with polars.DataFrame, not <type>!")`; wrong row count raises `ValueError("<ModelName>._from_polars() can only be invoked with exactly 1 row, while N rows were provided.")`. With `validate=True`, normal Pydantic construction is used; with `False`, raw row values are preserved through `model_construct`.

#### `src.patito.pydantic.Model.validate` and `src.patito.pydantic.Model.iter_models`

```python
@classmethod
def validate(
    cls: type[ModelType],
    dataframe: pd.DataFrame | pl.DataFrame,
    columns: Sequence[str] | None = None,
    allow_missing_columns: bool = False,
    allow_superfluous_columns: bool = False,
    drop_superfluous_columns: bool = False,
) -> DataFrame[ModelType]: ...

@classmethod
def iter_models(cls: type[ModelType], dataframe: pd.DataFrame | pl.DataFrame) -> ModelGenerator[ModelType]: ...
```

`validate` delegates checking to `patito.validators.validate(...)`, including propagation of `DataFrameValidationError` and the `ValueError("Cannot specify both 'columns' and 'drop_superfluous_columns'.")` case. On success it wraps the original input object as `cls.DataFrame(dataframe)`; it does not return the validator’s normalized or dropped working dataframe.

`iter_models` constructs `cls.DataFrame(dataframe)` and delegates to dataframe-level iteration, so it inherits dataframe-level validation and row-construction defaults. The returned generator yields instances of `cls` and supports `.to_list()`.

### Component: Example generation APIs

#### `src.patito.pydantic.Model.example_value`

```python
@classmethod
def example_value(
    cls,
    field: str | None = None,
    properties: dict[str, Any] | None = None,
) -> date | datetime | time | timedelta | float | int | str | None | Mapping | list: ...
```

Exactly one of `field` or `properties` is required. Neither raises `ValueError("Either 'field' or 'properties' must be provided as argument.")`; both raises `ValueError("Only one of 'field' or 'properties' can be provided as argument.")`.

Value precedence is: `const`, explicit schema `default`, non-required/nullable -> `None`, first enum value, then type-based dummy data. Exact primitive defaults are: unbounded `int -> -1`, unbounded `float -> -0.5`, `str -> "dummy_string"`, `bool -> False`, `date -> date(1970, 1, 1)`, `datetime -> datetime(1970, 1, 1)` with timezone attached when the field dtype has `time_zone`, `time -> time(12, 30)`, and duration -> `timedelta(1)`. Numeric bounds are satisfied by midpoint for two-sided bounds, one past a lower bound, or one before an upper bound; unsigned integer dtypes clamp generated values to nonnegative. `minLength` returns repeated `"a"`; `maxLength` returns at most one `"a"`. Regex/pattern strings raise `NotImplementedError("Example data generation has not been implemented for regex patterns. You must valid data for such columns explicitly!")`. Nested object schemas generate dictionaries recursively; arrays generate a one-item list.

#### `src.patito.pydantic.Model.example`, `src.patito.pydantic.Model.examples`, and `src.patito.pydantic.Model.pandas_examples`

```python
@classmethod
def example(cls: type[ModelType], **kwargs: Any) -> ModelType: ...

@classmethod
def examples(
    cls: type[ModelType],
    data: dict | Iterable | None = None,
    columns: Iterable[str] | None = None,
) -> patito.polars.DataFrame: ...

@classmethod
def pandas_examples(
    cls: type[ModelType], data: dict | Iterable, columns: Iterable[str] | None = None
) -> pd.DataFrame: ...
```

`example` fills unspecified fields with `example_value` and then uses normal model construction, so nested dicts become nested model instances. Unknown keyword fields raise `TypeError("<ModelName> does not contain fields {...}!")`.

`examples` accepts broad `polars.DataFrame`-style input. `data=None` creates a one-row model-bound dataframe; non-dict iterable data requires `columns` or raises `TypeError("<ModelName>.examples() must be provided with column names!")`. Unknown columns use the same `does not contain fields` error. Scalar non-string values are broadcast; iterable values become columns. Missing `unique=True` fields are generated with unique values of the model dtype across produced rows. Returns `cls.DataFrame`.

`pandas_examples` requires pandas, otherwise raises `ImportError("No module named 'pandas'")`. Iterable non-dict data without `columns` raises `TypeError("<ModelName>.pandas_examples() must be provided with column names!")`. It builds rows through repeated `example(**row_values)` calls and returns a pandas dataframe from each model’s `model_dump()` output.

### Component: Dynamic schema derivation

These classmethods return new `Model` subclasses preserving copied field definitions, validators, Patito metadata, and nullability unless stated otherwise.

```python
@classmethod
def join(cls, other: type[Model], how: Literal["inner", "left", "outer", "asof", "cross", "semi", "anti"]) -> type[Model]: ...
@classmethod
def select(cls, fields: str | Iterable[str]) -> type[Model]: ...
@classmethod
def drop(cls, name: str | Iterable[str]) -> type[Model]: ...
@classmethod
def prefix(cls, prefix: str) -> type[Model]: ...
@classmethod
def suffix(cls, suffix: str) -> type[Model]: ...
@classmethod
def rename(cls, mapping: dict[str, str]) -> type[Model]: ...
@classmethod
def with_fields(cls, **field_definitions: Any) -> type[Model]: ...
```

- `src.patito.pydantic.Model.join`: `"semi"` and `"anti"` return `cls` unchanged. `"inner"` and `"cross"` keep original nullability; `"left"` and `"asof"` make right-model fields nullable; `"outer"` makes both sides nullable. New class name is `{LeftModelName}{HowCapitalized}Join{RightModelName}`.
- `src.patito.pydantic.Model.select`: accepts a single string or iterable; unknown fields raise `ValueError("The following selected fields do not exist: {...}")`; class name `Selected{OriginalName}`.
- `src.patito.pydantic.Model.drop`: removes matching field names and does not error for unknown names; class name `Dropped{OriginalName}`.
- `src.patito.pydantic.Model.prefix` / `suffix`: rename every field by prepending/appending text and preserve nullability. Observable class names are the literal strings `Prefixed{cls.__name__}` and `Suffixed{cls.__name__}`.
- `src.patito.pydantic.Model.rename`: unmentioned fields remain unchanged; missing source fields raise `ValueError("The following fields do not exist for renaming: {...}")`; class name `Renamed{OriginalName}`.
- `src.patito.pydantic.Model.with_fields`: adds `field_name=(field_type, field_default)` definitions; `...` means required. If `field_default is None` and the type is not already optional, Patito wraps it as `Optional[field_type]`, making the field nullable. Pydantic/Patito field metadata objects such as `Field(gt=10)` are valid defaults. Class name `Expanded{OriginalName}`.

## Field metadata and dtype resolution

Patito’s field-metadata layer records dataframe-specific rules on Pydantic fields, and its dtype resolver maps Python/Pydantic annotations to the Polars dtypes used by `Model.column_infos`, `Model.dtypes`, `Model.valid_dtypes`, dataframe validation, and derived-column logic.

### Component: Field metadata declarations

#### Function: `src.patito.pydantic.Field`

**Import Path:** primary/public forms are `import patito as pt; pt.Field(...)`, `from patito import Field`, and `from patito.pydantic import Field`; the compatibility import `from src.patito.pydantic import Field` is also available.

**Signature:**
```python
def Field(*args: Any, **kwargs: Any) -> Any: ...
```

**Parameters and metadata:**
`Field` accepts normal Pydantic field arguments and these Patito-specific keyword arguments: `allow_missing: bool`, `constraints: pl.Expr | list[pl.Expr]`, `derived_from: str | pl.Expr`, `dtype: polars.DataType | polars.DataTypeClass`, and `unique: bool`.

**Returns:** a Pydantic `FieldInfo` suitable for use as a model field default.

**Raises:**
- `ValueError` with message shape `unexpected kwarg <name>=<value>.  Add modern_kwargs_only=False to ignore` when an unknown keyword is supplied and `modern_kwargs_only` is not explicitly set to `False`.
- Pydantic validation errors can surface when Patito metadata has an invalid runtime type, such as an unsupported `derived_from` value.

**Notes (Logic & Behavior):**
- Patito-specific kwargs are consumed into a `ColumnInfo` payload and are not forwarded as normal Pydantic kwargs.
- The serialized payload is stored under `json_schema_extra["column_info"]`. If the caller supplies `json_schema_extra`, its entries are preserved and merged with the generated `column_info` key.
- Calling `Field()` with no Patito-specific arguments still injects a serialized empty `column_info`, so downstream model schema readers can parse field metadata uniformly.
- `constraints` and `derived_from` preserve Polars expressions for later dataframe validation and `DataFrame.derive()`; `derived_from` may also be a source column name string.

#### Class: `src.patito._pydantic.column_info.ColumnInfo`

**Import Path:** `from patito._pydantic.column_info import ColumnInfo`

**Signature:**
```python
class ColumnInfo(BaseModel):
    allow_missing: Optional[bool] = None
    dtype: Optional[DataTypeClass | DataType] = None
    constraints: Optional[pl.Expr | list[pl.Expr]] = None
    derived_from: Optional[str | pl.Expr] = None
    unique: Optional[bool] = None
```

`ColumnInfo` is the metadata model serialized into field JSON schema and read back by model-level schema properties.

**Behavior:**
- Accepts both already-deserialized runtime objects and serialized JSON forms for `dtype`, `constraints`, and `derived_from`.
- `model_dump_json()` and `model_validate_json(...)` must round-trip dtype classes and dtype instances, including composite values such as `pl.Struct(...)`, `pl.List(...)`, `pl.Enum(...)`, and timezone-aware `pl.Datetime(...)`.
- Polars expression metadata round-trips for both a single `pl.Expr` and `list[pl.Expr]`. `derived_from="foo"` remains the literal column name string, while serialized expression values reconstruct as `pl.Expr` objects.
- `repr(column_info)` uses the format `ColumnInfo(name=value, ...)`, includes only fields whose value differs from the default, and omits `None`/default fields; for example, a dtype-only instance renders like `ColumnInfo(dtype=UInt8)`.

### Component: Annotation-to-Polars dtype resolution

#### Class: `src.patito._pydantic.dtypes.dtypes.DtypeResolver`

**Import Path:** `from patito._pydantic.dtypes.dtypes import DtypeResolver`

**Signature:**
```python
class DtypeResolver:
    def __init__(self, annotation: Any | None): ...
    def valid_polars_dtypes(self) -> DataTypeGroup: ...
    def default_polars_dtype(self) -> DataTypeClass | DataType | None: ...
```

`valid_polars_dtypes()` returns a `polars.datatypes.group.DataTypeGroup` describing all accepted Polars dtypes. `default_polars_dtype()` returns the preferred dtype, or `None` when a valid set exists but no unambiguous default can be chosen.

**Resolution rules:**
- Scalars: `str -> pl.String`, `int -> INTEGER_DTYPES | FLOAT_DTYPES` with default `pl.Int64`, `float -> FLOAT_DTYPES` with default `pl.Float64`, `bool -> pl.Boolean`, `datetime -> pl.Datetime`, `date -> pl.Date`, `time -> pl.Time`, and `timedelta -> pl.Duration`.
- Simple scalar defaults compare equal to Polars dtype classes such as `pl.String`, `pl.Int64`, `pl.Float64`, and `pl.Boolean`; composite defaults are dtype instances such as `pl.List(pl.String)`, `pl.Enum([...])`, or `pl.Struct(...)`.
- `Any` is accepted as the base Patito-supported dtype group and defaults to `pl.String()`.
- `Optional[T]` / `T | None` resolves as `T`; only the outer optional wrapper affects nullability, not the dtype set.
- `Union[int, float]` has valid dtype group `FLOAT_DTYPES` but no default dtype. `Union[str, int]` has no compatible dtype group and no default.
- `Literal["a", "b"]` has valid dtypes `DataTypeGroup([pl.Enum(["a", "b"]), pl.String], match_base_type=False)` and defaults to `pl.Enum(["a", "b"])`. Mixed literal value types raise `TypeError("Mixed type enums not supported by patito.")`; non-string literal enums such as `Literal[1, 2, 3]` raise a `TypeError` stating enum values must be strings.
- `list[T]` resolves recursively to `pl.List(inner_dtype)` for each valid inner dtype; nested lists work recursively. `list[Union[int, float]]` has valid list-of-float dtypes but no default. `list[Union[str, int]]` has no compatible dtype group.
- Bare `list`, bare `tuple`, and bare `collections.abc.Sequence` currently have no valid/default dtype without an inner annotation.
- Nested Patito/Pydantic object models resolve to a single default `pl.Struct(...)`; their valid dtype group intentionally contains only that default struct dtype. Plain `dict` has no valid dtype and `default_polars_dtype()` raises `NotImplementedError("dictionaries not currently supported by patito")`.
- `object` has no valid dtype and no default.

#### Function: `src.patito._pydantic.dtypes.dtypes.validate_polars_dtype`

**Import Path:** `from patito._pydantic.dtypes.dtypes import validate_polars_dtype`

**Signature:**
```python
def validate_polars_dtype(
    annotation: type[Any] | None,
    dtype: DataType | DataTypeClass | None,
    column: str | None = None,
) -> None: ...
```

Returns `None` when `annotation is None`, `dtype is None`, or `dtype` is a member of `DtypeResolver(annotation).valid_polars_dtypes()`. Compatibility is membership-based: for example, an `int` annotation accepts both integer and float Polars dtypes, and timezone-aware datetime annotations accept matching `pl.Datetime(time_zone=...)` dtypes.

**Raises:** `ValueError` on mismatch. The message begins with `Invalid dtype {dtype}`; when `column` is provided it includes ` for column `{column}``; it ends by listing `Allowable polars dtypes for <annotation> are: ...`.

#### Function: `src.patito._pydantic.dtypes.dtypes.validate_annotation`

**Import Path:** `from patito._pydantic.dtypes.dtypes import validate_annotation`

**Signature:**
```python
def validate_annotation(annotation: type[Any] | Any | None, column: str | None = None) -> None: ...
```

Validates that an annotation can be used without an explicit `Field(dtype=...)` default.

**Raises:**
- `ValueError("Annotation <annotation>... is not compatible with any polars dtypes.")` when the valid dtype group is empty, including cases such as `Union[str, int]` and `list[Union[str, int]]`.
- `ValueError` beginning `Unable to determine default dtype for annotation <annotation>` when valid dtypes exist but no default can be chosen, including `Union[int, float]` and `list[Union[int, float]]`. This message instructs callers to provide `Field(dtype=...)` and includes `Valid dtypes are: ...`.
- If `column` is provided, both error branches include ` for column `{column}`` after the annotation display.

### Component: Optional-type helpers

#### Function: `src.patito._pydantic.dtypes.utils.is_optional`

**Import Path:** `from patito._pydantic.dtypes import is_optional`

**Signature:**
```python
def is_optional(type_annotation: type[Any] | Any | None) -> bool: ...
```

Returns `True` when the outermost annotation is a union containing `None`, including `Optional[T]`, `Union[T, None]`, and `T | None` on supported Python versions. Returns `False` for non-optional annotations such as `int`. This helper is re-exported from `patito._pydantic.dtypes`; `unwrap_optional` is not re-exported there.

#### Function: `src.patito._pydantic.dtypes.utils.unwrap_optional`

**Import Path:** `from patito._pydantic.dtypes.utils import unwrap_optional`

**Signature:**
```python
def unwrap_optional(type_annotation: type[Any] | Any) -> type: ...
```

Removes only the outermost optional wrapper and returns the non-`None` member; non-optional annotations are returned unchanged. For example, `unwrap_optional(Optional[int]) is int`, `unwrap_optional(Union[int, None]) is int`, and `unwrap_optional(int) is int`.

## Dataframe validation

Patito validates Polars or pandas tabular data against a `patito.Model` schema, collecting column, dtype, nullability, value, nested-structure, uniqueness, and custom Polars-expression failures into one aggregated `DataFrameValidationError`.

### Component: Public validation entry point

**Import Path**: `from patito.validators import validate` (primary tested/public form)

#### Function: `src.patito.validators.validate`

```python
def validate(
    dataframe: pd.DataFrame | pl.DataFrame,
    schema: type[Model],
    columns: Sequence[str] | None = None,
    allow_missing_columns: bool = False,
    allow_superfluous_columns: bool = False,
    drop_superfluous_columns: bool = False,
) -> pl.DataFrame: ...
```

**Parameters**
- `dataframe`: a `polars.DataFrame`, or a `pandas.DataFrame` when pandas is importable. Pandas input is converted to Polars for validation. Polars input is validated without mutating the caller’s original object.
- `schema`: the `patito.Model` subclass that supplies `columns`, `column_infos`, `nullable_columns`, `valid_dtypes`, JSON-schema constraints, nested model annotations, and field metadata such as `allow_missing`, `unique`, `dtype`, and `constraints`.
- `columns`: optional validation scope. If provided, this sequence is used as the requested schema subset for missing-column checks and as the requested dataframe-column subset for superfluous-column checks.
- `allow_missing_columns`: suppresses missing-column errors globally.
- `allow_superfluous_columns`: suppresses superfluous-column errors globally.
- `drop_superfluous_columns`: drops columns not in `schema.columns` before validation and before returning the Polars dataframe.

**Returns**
- A `polars.DataFrame` after pandas conversion, alias-generator normalization, and optional superfluous-column dropping. This is the transformed validation frame; for example, direct calls with alias-generator input return canonicalized column names.

**Raises**
- `patito.exceptions.DataFrameValidationError` when any validation errors are collected.
- `ValueError("Cannot specify both 'columns' and 'drop_superfluous_columns'.")` when both `columns` and `drop_superfluous_columns=True` are supplied.
- No separate custom unsupported-input exception is part of this API; pandas conversion occurs only when pandas is available and the input is a pandas dataframe.

### Component: Validation scope and normalization

Alias-generator normalization happens before column checks and does not mutate the original pandas or Polars object. Validation-time aliasing is based on `schema.model_config["alias_generator"]`: a plain callable is used directly, while a `pydantic.aliases.AliasGenerator` uses `validation_alias` if present, otherwise `alias`. The observable rule is that validation succeeds when applying that generator to each incoming dataframe column name yields the model’s canonical field names. Field-level `validation_alias` forms are handled by the separate unaliasing workflow, not by this core generator-only normalization.

When `columns` is provided:
- missing-column checks use `set(columns) - set(dataframe.columns)` after alias normalization;
- superfluous-column checks use `set(columns) - set(schema.columns)`, not all physical dataframe columns;
- dtype, nullability, enum, uniqueness, bounds, and custom-constraint checks are scoped to selected model columns that participate in validation. Thus `columns=["a"]` can skip invalid values in unselected column `b`, while `columns=["c"]` for a model without `c` reports `c` as superfluous and, if absent, missing.

### Component: Validation rules

- **Missing columns**: each missing required field produces `{"loc": (column,), "msg": "Missing column", "type": "type_error.missingcolumns"}`. `allow_missing_columns=True` suppresses these globally; `pt.Field(allow_missing=True)` suppresses the error for that specific field, including inside nested structs and lists of structs.
- **Superfluous columns**: each extra requested/physical column produces message `"Superfluous column"` and type `"type_error.superfluouscolumns"`, unless allowed or dropped.
- **Top-level nullability**: non-optional fields reject null column values with type `"value_error.missingvalues"` and messages such as `"1 missing value"` or `"2 missing values"`.
- **List-item nullability**: for `pl.List(...)` fields, null elements inside lists are rejected only when the item annotation is non-optional. Messages are `"1 missing value in lists"` or `"N missing values in lists"`. Empty lists are valid. Optional list columns may be null as a whole.
- **Dtype compatibility**: dataframe dtypes must be members of `schema.valid_dtypes[column]`; explicit `Field(dtype=...)` restricts accepted dtypes. String, date, and datetime columns are distinguished by resolved Polars dtype. Failures use `"Polars dtype {dtype} does not match model field type."` with type `"type_error.columndtype"`.
- **Enum and `Literal` membership**: scalar and list values must be in the declared enum/literal set; optional enum/literal fields also permit `None`. Failures use `"Rows with invalid values: {values}."` and type `"value_error.rowvalue"`.
- **Uniqueness**: `Field(unique=True)` counts duplicated rows and reports `"N rows with duplicated values."` with type `"value_error.rowvalue"`.
- **Bounds, `const`, multiples, and string constraints**: JSON-schema constraints from Pydantic/Patito fields are enforced for `gt`/`ge`/`lt`/`le`, `multiple_of`, `const`, `pattern`, `min_length`, and `max_length`. Failures are counted per configured check for the column, so multiple failed checks can contribute multiple invalid counts. Messages are `"1 row with out of bound values."` or `"N rows with out of bound values."`.
- **Custom constraints**: `Field(constraints=...)` accepts one `pl.Expr` or a list of expressions. A row is valid only if every constraint expression is true; any false expression marks the row invalid. Messages are `"1 row does not match custom constraints."` or `"N rows does not match custom constraints."`. The special column name `_` (also exposed as `pt.field`) refers to the current field column.
- **Nested structs and list-of-structs**: nested `patito.Model` fields are validated recursively for both `InnerModel` struct columns and `list[InnerModel]` list-of-struct columns. `Optional[InnerModel]` may be null as a whole; `Optional[list[InnerModel]]` may be null as a whole; `list[Optional[InnerModel]]` permits null list elements; and `Optional[list[Optional[InnerModel]]]` permits both whole-list nulls and null elements. Non-optional list item models do not permit null elements. Nested missing-field, dtype, bound, and custom-constraint failures keep the same message/type contracts as top-level failures.

### Component: Aggregated error reporting

`validate(...)` raises one `patito.exceptions.DataFrameValidationError` containing all collected validation issues. Its `.errors()` method returns dictionaries with at least:

```python
{"loc": ("column",), "msg": "...", "type": "..."}
```

Nested locations are flattened into a dotted path string inside a one-element tuple, for example `("outer.inner",)`, not `("outer", "inner")`. The string form starts with `"1 validation error for ModelName"` or `"N validation errors for ModelName"` and then renders each location with its message and `(type=...)` suffix.

### Component: Related calling surfaces

- `patito.Model.validate(...)` delegates to `patito.validators.validate(...)` for checking, but returns `cls.DataFrame(original_input)` rather than the transformed Polars dataframe returned by the validator. Alias normalization and dropped superfluous columns are therefore not returned through this model-level API.
- `patito.polars.DataFrame.validate(...)` requires an attached model, delegates through the model-level API, and returns `self` on success.
- All three surfaces propagate `patito.exceptions.DataFrameValidationError` for schema/content failures.

## Model-aware dataframe operations

Patito’s model-aware dataframe layer extends Polars eager and lazy frames with an optional attached `patito.Model`, enabling schema-driven casting, derivation, validation, default filling, CSV loading, and row conversion while preserving normal Polars-style transformation workflows.

### Component: Public frame classes and model attachment

#### Class: `src.patito.polars.DataFrame`

**Import Path**: canonical public forms are `import patito as pt; pt.DataFrame`, `from patito import DataFrame`, and `from patito.polars import DataFrame`. Every `patito.Model` subclass also exposes a model-bound `MyModel.DataFrame` subclass.

```python
class DataFrame(polars.DataFrame, Generic[ModelType]): ...
```

A Patito dataframe is a `polars.DataFrame` subclass. Model-bound instances have a `model: type[patito.Model]` attribute. Model binding may be created either by calling `pt.DataFrame(...).set_model(MyModel)` or by constructing `MyModel.DataFrame(...)`; both forms are equivalent in observable content and attached model. Model attachment is per model-bound subclass/instance and must not leak between different models.

#### Class: `src.patito.polars.LazyFrame`

**Import Path**: canonical public forms are `import patito as pt; pt.LazyFrame`, `from patito import LazyFrame`, and `from patito.polars import LazyFrame`. Every `patito.Model` subclass also exposes a model-bound `MyModel.LazyFrame` subclass.

```python
class LazyFrame(polars.LazyFrame, Generic[ModelType]): ...
```

`LazyFrame` is the lazy counterpart to `DataFrame`. Model-bound lazy frames carry the same `model` attribute and preserve it through lazy operations and collection.

#### `src.patito.polars.DataFrame.set_model`

```python
def set_model(self, model: type[OtherModelType]) -> DataFrame[OtherModelType]: ...
```

Returns a Patito dataframe containing the same data and bound to `model`. Callers should use the returned dataframe. `pt.DataFrame(...).set_model(MyModel)` is equivalent to `MyModel.DataFrame(...)` for subsequent model-aware operations.

`LazyFrame` also supports the same model-lifecycle operation:

```python
def set_model(self, model: type[OtherModelType]) -> LazyFrame[OtherModelType]: ...
```

### Component: Wrapper preservation and Polars interop

The following eager methods behave like their Polars counterparts while preserving the Patito wrapper type and, when present, the attached model:

```python
def src.patito.polars.DataFrame.filter(
    self,
    predicate: pl.Expr | str | pl.Series | list[bool] | np.ndarray[Any, Any] | bool,
) -> DataFrame[ModelType]: ...

def src.patito.polars.DataFrame.select(
    self,
    *exprs: IntoExpr | Iterable[IntoExpr],
    **named_exprs: IntoExpr,
) -> DataFrame[ModelType]: ...

def src.patito.polars.DataFrame.with_columns(
    self,
    *exprs: IntoExpr | Iterable[IntoExpr],
    **named_exprs: IntoExpr,
) -> DataFrame[ModelType]: ...
```

`src.patito.polars.DataFrame.lazy` converts to a Patito lazy frame and preserves the model if one is attached:

```python
def lazy(self) -> LazyFrame[ModelType]: ...
```

`src.patito.polars.DataFrame.as_polars` is the escape hatch for code that requires a raw Polars dataframe:

```python
def as_polars(self) -> polars.DataFrame: ...
```

It returns a plain `polars.DataFrame`, not a `patito.DataFrame` subclass.

### Component: Schema-driven eager operations

#### `src.patito.polars.DataFrame.validate`

```python
def validate(self, columns: Sequence[str] | None = None, **kwargs: Any) -> DataFrame[ModelType]: ...
```

Requires an attached model. On success, delegates to the model validation workflow and returns `self`; it does not drop superfluous columns unless validator kwargs such as `drop_superfluous_columns=True` are supplied. Validation failures propagate as `patito.exceptions.DataFrameValidationError`.

**Raises**: without a model, raises `TypeError` using the runtime class name. For the base class the exact message is:

```text
You must invoke DataFrame.set_model() before invoking DataFrame.validate().
```

#### `src.patito.polars.DataFrame.cast`

```python
def cast(
    self,
    strict: bool = False,
    columns: Sequence[str] | None = None,
) -> DataFrame[ModelType]: ...
```

Casts currently present model columns according to the attached model metadata (`dtypes`, `valid_dtypes`, and explicit field dtype declarations) and returns an eager Patito dataframe. It does not require the dataframe to have already passed validation. `columns=None` means consider the dataframe’s current columns; absent model fields are ignored and non-model columns are preserved unchanged. If `columns` is provided, only those present model columns are considered.

With `strict=False`, columns already using any valid dtype for the model field are left unchanged unless the field has an explicit dtype, which is forced when that column exists. With `strict=True`, present model columns are cast to the model default dtype. Polars-supported casts such as integer-to-date or integer-to-datetime are allowed.

#### `src.patito.polars.DataFrame.derive`

```python
def derive(self, columns: list[str] | None = None) -> DataFrame[ModelType]: ...
```

Populates fields declared with `pt.Field(derived_from=...)`. A derivation source may be a source column name (`str`) or a `polars.Expr`, including constant expressions such as `pl.lit(3)`. Expression dependencies on other derived fields are resolved so dependent columns can be computed in the correct order.

If `columns is None`, all derived columns are included. If `columns=[...]` is provided, only those requested derived columns appear in the final output, although dependencies may be computed transiently. Final column order is model columns in model declaration order for columns present or requested, followed by existing non-model columns. Unsupported runtime derivation source types raise `TypeError` with message `Can not derive dataframe column from type <type>.` using the offending Python type representation.

#### `src.patito.polars.DataFrame.drop`

```python
def drop(self, columns: str | Collection[str] | None = None) -> DataFrame[ModelType]: ...
```

If `columns` is supplied, drops exactly that column or collection of columns. If `columns is None`, drops all columns not listed in `self.model.columns`, leaving only model columns.

#### `DataFrame.fill_null` with model defaults

```python
def fill_null(
    self,
    value: Any | None = None,
    strategy: Literal["forward", "backward", "min", "max", "mean", "zero", "one", "defaults"] | None = None,
    limit: int | None = None,
    matches_supertype: bool = True,
) -> DataFrame[ModelType]: ...
```

For ordinary strategies, behavior follows `polars.DataFrame.fill_null` while returning a Patito dataframe. The Patito-specific strategy is `strategy="defaults"`, which requires a model and uses `model.defaults`: existing defaulted columns have nulls filled from their declared default values, and defaulted columns that are absent are created using `model.dtypes[column]`. Optional fields with default `None` are also created with the correct Polars dtype.

### Component: Row-oriented helpers on dataframes

#### `src.patito.polars.DataFrame.get`

```python
def get(self, predicate: pl.Expr | None = None) -> ModelType: ...
```

If `predicate` is provided, filters first; otherwise the current dataframe is used as-is. The result must contain exactly one row. With an attached model, returns `self.model.from_row(row)`. Without an attached model, returns an instance of a dynamically created Patito/Pydantic model class named `UntypedRow` with `Any` fields for the current columns.

**Raises**: `patito.exceptions.RowDoesNotExist` when zero rows remain and `patito.exceptions.MultipleRowsReturned` when more than one row remains. Messages use the runtime class name; for the base class examples are exactly `DataFrame.get() yielded 0 rows.` and `DataFrame.get() yielded 2 rows.`.

#### `src.patito.polars.DataFrame.iter_models`

```python
def iter_models(
    self,
    validate_df: bool = True,
    validate_model: bool = False,
) -> ModelGenerator[ModelType]: ...
```

Requires an attached model and returns an iterator whose `.to_list()` method exhausts it into a list. With `validate_df=True`, the dataframe is validated with `drop_superfluous_columns=True` before rows are produced, so extra columns are removed. With `validate_df=False`, row dictionaries are taken from the current dataframe and must already match the model fields for unchecked construction to be useful. With `validate_model=False`, rows are built without Pydantic validation; with `validate_model=True`, each row is instantiated normally through the model.

**Raises**: without a model, raises `TypeError` using the runtime class name. For the base class the exact message is:

```text
You must invoke DataFrame.set_model() before invoking DataFrame.iter_models().
```

These helpers interoperate with the row-conversion contracts of `Model.from_row`, `model_construct`, and Patito’s row-retrieval exceptions.

### Component: Lazy schema operations and collection

#### `src.patito.polars.LazyFrame.cast`

```python
def cast(
    self,
    strict: bool = False,
    columns: Sequence[str] | None = None,
) -> LazyFrame[ModelType]: ...
```

Lazy equivalent of eager `DataFrame.cast`: considers only current lazy-frame columns unless `columns` narrows the set, leaves non-model columns unchanged, forces explicit field dtypes when present, preserves already-valid dtypes with `strict=False`, and casts to default model dtypes with `strict=True`.

#### `src.patito.polars.LazyFrame.derive`

```python
def derive(self, columns: list[str] | None = None) -> LazyFrame[ModelType]: ...
```

Lazy equivalent of eager `DataFrame.derive`, including recursive dependency handling, subset projection, model-column ordering, and preservation of existing non-model columns at the end.

#### `src.patito.polars.LazyFrame.collect`

```python
def collect(self, *args: Any, **kwargs: Any) -> DataFrame[ModelType]: ...
```

Forwards Polars collection arguments and returns a Patito `DataFrame` in all cases. If the lazy frame has an attached model, the collected dataframe is bound to the same model; if no model is attached, the result is still the base `pt.DataFrame` type. The `background` keyword is accepted and defaults to `False`.

### Component: CSV ingestion on model-bound dataframes

#### `src.patito.polars.DataFrame.read_csv`

```python
@classmethod
def read_csv(cls, *args: Any, **kwargs: Any) -> DataFrame[ModelType]: ...
```

Model-aware wrapper around `polars.read_csv`; intended for model-bound classes such as `MyModel.DataFrame.read_csv(...)`. Positional and keyword arguments are forwarded to Polars.

Behavior contracts:
- If `schema_overrides` is absent, it defaults to `cls.model.dtypes`; caller-provided `schema_overrides` are respected and not replaced.
- For `has_header=False`, if `columns` is not supplied, `new_columns` defaults to `cls.model.columns`. If the file has more columns than the model, the model-defined prefix receives model names/dtypes and extra columns remain with Polars-generated names such as `column_3` and inferred dtypes.
- For headered CSVs, model dtype overrides make output schema follow model fields; reordered CSV headers still produce values under the correct model columns.
- After reading, the result is wrapped as the model dataframe type and `derive()` is applied, so derivable columns are populated during import.
- CSV alias support is narrower than validation-time alias normalization: this method supports Pydantic `AliasGenerator`-style alias generator objects exposing `validation_alias` or `alias`. It does not cover arbitrary callable alias generators or field-level alias forms; use explicit unaliasing/validation workflows for those cases.

These operations depend on the shared model metadata surface: `model.columns`, `model.dtypes`, `model.valid_dtypes`, `model.column_infos`, `model.derived_columns`, and `model.defaults`.

## Alias-aware ingestion and normalization

Patito supports three related but distinct alias workflows: validation-time acceptance of alias-generated column names, explicit normalization of already-loaded model-aware frames to canonical model field names, and CSV loading that injects model dtypes, header mapping, and derived columns.

### Component: Validation-time alias acceptance

#### Class method: `patito.Model.validate` / `patito.pydantic.Model.validate`

**Import Path:** primary public form `import patito as pt; pt.Model`; also available as `from patito.pydantic import Model` and on every concrete model subclass.

```python
@classmethod
def validate(
    cls: type[ModelType],
    dataframe: pd.DataFrame | pl.DataFrame,
    columns: Sequence[str] | None = None,
    allow_missing_columns: bool = False,
    allow_superfluous_columns: bool = False,
    drop_superfluous_columns: bool = False,
) -> patito.polars.DataFrame[ModelType]: ...
```

**Behavior:** Validates a pandas or Polars dataframe against `cls`. Alias handling here is validation-only: the method delegates validation to `patito.validators.validate(...)`, discards that function’s returned transformed frame, and returns `cls.DataFrame(dataframe)` built from the original input object. Therefore alias-generator support can make validation succeed without changing the returned dataframe’s column names. Use `.unalias()` or model-aware `read_csv()` when the resulting frame must have canonical model columns.

**Raises:**
- `patito.exceptions.DataFrameValidationError` for normal schema/content failures.
- `ValueError("Cannot specify both 'columns' and 'drop_superfluous_columns'.")` when both options are supplied.

#### Function: `patito.validators.validate`

**Import Path:** `from patito.validators import validate` (the `patito.validators` module is also importable for module-qualified use).

```python
def validate(
    dataframe: pd.DataFrame | pl.DataFrame,
    schema: type[Model],
    columns: Sequence[str] | None = None,
    allow_missing_columns: bool = False,
    allow_superfluous_columns: bool = False,
    drop_superfluous_columns: bool = False,
) -> pl.DataFrame: ...
```

**Behavior:** Converts pandas input with `polars.from_pandas(...)` or clones Polars input, applies model-config alias-generator column renaming to that working frame, optionally drops superfluous columns, then performs the usual Patito dataframe validation checks. On success it returns the transformed Polars dataframe used for validation, including alias-renamed columns and any dropped columns.

**Alias-generator contract:**
- Only `schema.model_config["alias_generator"]` participates in this validation-time aliasing. Field-level `validation_alias` metadata is handled by `.unalias()`, not by `Model.validate()` alone.
- A plain callable alias generator is supported.
- `pydantic.aliases.AliasGenerator` is supported; Patito uses its `validation_alias` callable first and falls back to `alias`.
- The observable rename rule is: each current input column name is passed through the chosen callable; validation succeeds when the resulting names match model field names. For example, an input column `"my_val_a"` can validate against model field `My_Val_A` with `str.title`.
- The caller’s original pandas or Polars dataframe is not mutated.

### Component: Explicit unaliasing on model-aware frames

#### Methods: `patito.polars.LazyFrame.unalias` and `patito.polars.DataFrame.unalias`

**Import Path:** primary public forms are model-bound subclasses such as `AliasModel.LazyFrame(...).unalias()` and `AliasModel.DataFrame(...).unalias()`; top-level frame classes are also exported as `import patito as pt; pt.LazyFrame` / `pt.DataFrame` and `from patito.polars import LazyFrame, DataFrame`.

```python
def LazyFrame.unalias(self: LDF) -> LDF: ...
def DataFrame.unalias(self: DF) -> DF: ...
```

**Behavior:** Normalizes already-loaded columns to canonical model field names using each Pydantic field’s `validation_alias`. This is a model-aware operation and requires the frame to have an attached `model`, typically by constructing `MyModel.LazyFrame(...)`, `MyModel.DataFrame(...)`, or using `.set_model(MyModel)`.

Supported `validation_alias` forms are:
- `str`: use that source column if present.
- `pydantic.aliases.AliasChoices`: try choices left-to-right; choices whose source column/path is absent are skipped, and later available choices fill nulls left by earlier choices.
- `pydantic.aliases.AliasPath`: only a two-part path where the first element is a column name and the second element is an integer list index is supported. Unsupported path shapes raise `NotImplementedError`. List index access uses null-on-out-of-bounds semantics.

**Output shape and precedence:**
- If no model field declares `validation_alias`, `LazyFrame.unalias()` returns the frame unchanged.
- Otherwise the result is a projection built from model fields, not a preservation of unrelated input columns. Non-model columns are omitted.
- Canonical model field names have priority over aliases. If the canonical column exists and an alias also resolves, non-null canonical values are kept and canonical nulls are filled from the alias expression.
- For fields without `validation_alias`, the canonical model column is selected by name.
- `DataFrame.unalias()` is the eager wrapper around `self.lazy().unalias().collect()`, returning a model-bound Patito dataframe.

### Component: CSV ingestion with model dtypes, aliases, and derived columns

#### Class method: `patito.polars.DataFrame.read_csv`

**Import Path:** primary public form is `MyModel.DataFrame.read_csv(...)`; also available through `from patito.polars import DataFrame` / `import patito as pt; pt.DataFrame` for model-bound subclasses.

```python
@classmethod
def read_csv(cls: type[DF], *args: Any, **kwargs: Any) -> DF: ...
```

**Behavior:** Forwards positional and keyword arguments to `polars.read_csv`, while adding model-aware defaults before wrapping the result as `cls.model.DataFrame` and applying `.derive()`.

**CSV-specific contracts:**
- `schema_overrides` defaults to `cls.model.dtypes`, but caller-provided `schema_overrides` is preserved and takes precedence.
- `has_header` defaults to `True` following Polars. When `has_header=False` and no `columns` argument is supplied, Patito sets `new_columns=cls.model.columns`. If the CSV has more columns than the model, only the leading model-width columns are renamed; extra columns retain Polars-generated names such as `"column_3"`.
- Headered reads apply model/schema ordering and dtypes through `schema_overrides`, so a CSV with headers in reverse order can still produce columns in model order with the correct values under each model field.
- For headered reads with a model `AliasGenerator`-style `alias_generator`, Patito remaps `schema_overrides` keys from canonical model field names to external header names by applying `validation_alias` first, or `alias` if no validation alias callable exists. This CSV path is narrower than validation-time aliasing: it expects an object exposing `.validation_alias` / `.alias` and should not be treated as supporting plain callable alias generators.
- Field-level `validation_alias` metadata (`AliasChoices`, `AliasPath`, or string aliases on individual fields) is not applied by `read_csv()`; use `.unalias()` for already-loaded data needing those aliases.
- The returned dataframe is model-bound and `.derive()` has already been applied, so columns declared with `pt.Field(derived_from=...)` are populated during import.

**Recommended use:** use `Model.validate()` when aliases only need to be accepted for checking, `.unalias()` when loaded records should be normalized to `Model.columns`, and `Model.DataFrame.read_csv()` when CSV parsing should use model dtypes/header assistance and derive computed columns immediately.

## Row object conversion

Patito’s row-conversion workflow bridges dataframe-oriented processing and row-level business logic: models can be instantiated from one-row tabular objects, model-aware dataframes can retrieve exactly one row with cardinality-specific exceptions, and rows can be iterated as typed `Model` instances.

### Component: Public row-conversion entry points

For this ability, the supported public import forms include:
- `import patito as pt`, then `pt.Model`, `pt.DataFrame`, and `pt.exceptions.RowDoesNotExist` / `pt.exceptions.MultipleRowsReturned`
- `from patito import Model, DataFrame`
- `from patito.pydantic import Model`
- `from patito.polars import DataFrame, ModelGenerator`

`patito.Model.DataFrame(...)` creates a model-attached dataframe subclass. `patito.DataFrame(...).set_model(Model)` is the equivalent attachment workflow. Typed row iteration requires an attached model; exact-one-row retrieval can also operate without a model by returning an untyped dynamic row model.

### Component: Constructing model instances from single rows

#### Class method: `Model.from_row`

**Import Path:** primary public forms are `import patito as pt` / `pt.Model`, `from patito import Model`; module form `from patito.pydantic import Model` is also supported.

**Signature:**
```python
@classmethod
def from_row(
    cls: type[ModelType],
    row: pd.DataFrame | pl.DataFrame,
    validate: bool = True,
) -> ModelType: ...
```

**Parameters:**
- `row`: a single-row `polars.DataFrame` or `pandas.DataFrame`. When pandas is installed, a `pandas.Series` is also accepted at runtime even though the source type annotation is dataframe-oriented.
- `validate`: defaults to `True`. For Polars dataframes and pandas dataframes converted to Polars, `True` constructs with normal Pydantic validation/coercion and `False` constructs without Pydantic validation/coercion.

**Returns:** an instance of the concrete `Model` subclass.

**Raises:**
- `TypeError` for unsupported `row` types, with message `"<ModelName>.from_row not implemented for <class '...'>."` For example, a class named `Model` receiving `None` raises `"Model.from_row not implemented for <class 'NoneType'>."`.
- For dataframe inputs, row cardinality is delegated to the Polars single-row path: anything other than exactly one row raises `ValueError` with message `"<ModelName>._from_polars() can only be invoked with exactly 1 row, while N rows were provided."`.

**Notes (Logic & Behavior):**
- `pandas.DataFrame` input is converted to a Polars dataframe before single-row construction, so its `validate` behavior matches the Polars path.
- `pandas.Series` input is constructed from the series items as keyword values with normal model validation; the unchecked `validate=False` path is not used for this branch.
- The internal Polars-only constructor enforces that its argument is a `polars.DataFrame`; if called with another type, it raises `TypeError` with message `"<ModelName>._from_polars() must be invoked with polars.DataFrame, not <class '...'>!"`.

#### Class method: `Model.iter_models`

**Import Path:** primary public forms are `import patito as pt` / `pt.Model`, `from patito import Model`; module form `from patito.pydantic import Model` is also supported.

**Signature:**
```python
@classmethod
def iter_models(
    cls: type[ModelType],
    dataframe: pd.DataFrame | pl.DataFrame,
) -> ModelGenerator[ModelType]: ...
```

Wraps `dataframe` as `cls.DataFrame(dataframe)` and delegates to dataframe-level `iter_models()` with its defaults: dataframe validation enabled and per-row model validation disabled. Consequently, extra columns are dropped during validation, and the yielded objects are instances of `cls`. Pandas input follows the same model-attached dataframe construction path as other `Model.DataFrame(...)` uses.

### Component: Exact-one-row retrieval from dataframes

#### Method: `DataFrame.get`

**Import Path:** primary public forms are `import patito as pt` / `pt.DataFrame`, `from patito import DataFrame`; module form `from patito.polars import DataFrame` is also supported.

**Signature:**
```python
def get(self, predicate: pl.Expr | None = None) -> ModelType: ...
```

**Parameters:**
- `predicate`: optional Polars expression. When omitted, the current dataframe itself must contain exactly one row. When provided, Patito filters the dataframe with the expression first.

**Returns:**
- With an attached model, returns that model type and performs normal model validation/coercion by calling the model’s row constructor with its default validation behavior.
- Without an attached model, returns a dynamically created Patito/Pydantic model object named like an untyped row; its fields are the dataframe’s column names and their annotations accept any value.

**Raises:**
- `patito.exceptions.RowDoesNotExist` if no rows remain, with message `"<DataFrameClass>.get() yielded 0 rows."`; for a plain `pt.DataFrame`, this is `"DataFrame.get() yielded 0 rows."`.
- `patito.exceptions.MultipleRowsReturned` if more than one row remains, with message `"<DataFrameClass>.get() yielded N rows."`; for a two-row plain `pt.DataFrame`, this is `"DataFrame.get() yielded 2 rows."`.

Both row-retrieval exceptions inherit from `RuntimeError`.

### Component: Iterating dataframes as typed row objects

#### Method: `DataFrame.iter_models`

**Import Path:** primary public forms are `import patito as pt` / `pt.DataFrame`, `from patito import DataFrame`; module form `from patito.polars import DataFrame` is also supported.

**Signature:**
```python
def iter_models(
    self,
    validate_df: bool = True,
    validate_model: bool = False,
) -> ModelGenerator[ModelType]: ...
```

**Parameters:**
- `validate_df`: defaults to `True`. When enabled, the dataframe is validated before iteration with `drop_superfluous_columns=True`, so columns outside the model schema are removed before row objects are built.
- `validate_model`: defaults to `False`. When `True`, each row is instantiated with normal Pydantic model validation. When `False`, row objects are constructed without per-row Pydantic validation after the dataframe-level validation step.

**Returns:** `ModelGenerator[ModelType]`, yielding one model instance per dataframe row.

**Raises:**
- `TypeError` if no model is attached, with message `"You must invoke <DataFrameClass>.set_model() before invoking <DataFrameClass>.iter_models()."` For a plain `pt.DataFrame`, the message is `"You must invoke DataFrame.set_model() before invoking DataFrame.iter_models()."`.

**Notes (Logic & Behavior):**
- Rows are converted from named row mappings, so when `validate_df=False`, Patito does not drop superfluous columns or otherwise normalize the row dictionaries; their keys must be compatible with the attached model fields for the chosen construction mode.
- `Model.DataFrame(...)` and `DataFrame(...).set_model(Model)` are the normal ways to satisfy the attached-model requirement.

#### Class: `ModelGenerator`

**Import Path:** `from patito.polars import ModelGenerator`

**Signature:**
```python
class ModelGenerator(Iterator[ModelType], Generic[ModelType]):
    def __init__(self, iterator: Iterator[ModelType]) -> None: ...
    def __iter__(self) -> Iterator[ModelType]: ...
    def __next__(self) -> ModelType: ...
    def to_list(self) -> list[ModelType]: ...
```

`ModelGenerator` is itself an iterator: `iter(generator)` returns the same object, `next(generator)` yields the next model, and normal iterator exhaustion raises `StopIteration`. `to_list()` exhausts the same iterator and returns the remaining model instances as a list.

### Component: Row retrieval exceptions

**Import Path:** `import patito as pt` / `pt.exceptions`; `from patito import exceptions` is also supported.

- `patito.exceptions.RowDoesNotExist(RuntimeError)`: raised by `DataFrame.get()` when a single-row retrieval yields zero rows.
- `patito.exceptions.MultipleRowsReturned(RuntimeError)`: raised by `DataFrame.get()` when a single-row retrieval yields more than one row.

These exceptions are distinct from dataframe validation errors: schema/content failures use `DataFrameValidationError`, while row-selection cardinality failures use the runtime exceptions above.

## Example data synthesis

Patito synthesizes schema-compliant example data from a `Model`: individual field values, one row model instance, Polars example dataframes, and pandas example dataframes. These APIs use canonical model field names, resolved schema metadata, model dtypes, defaults, literal values, nullability, nested-model schemas, list item schemas, and `unique=True` column metadata.

### Component: Public entry point

**Import Path**: `from patito import Model` (canonical) or `import patito as pt` then `pt.Model`

The methods below are classmethods on every `patito.Model` subclass.

### Component: Field-level value synthesis

#### `Model.example_value`

```python
@classmethod
def example_value(
    cls,
    field: str | None = None,
    properties: dict[str, Any] | None = None,
) -> date | datetime | time | timedelta | float | int | str | None | Mapping | list: ...
```

Returns one deterministic value compatible with either a named model field or a supplied resolved schema-property dictionary. Exactly one selector is required.

**Raises**
- `ValueError("Either 'field' or 'properties' must be provided as argument.")` when neither argument is provided.
- `ValueError("Only one of 'field' or 'properties' can be provided as argument.")` when both are provided.
- `NotImplementedError(f"Field type for {properties['title']} not found.")` when the properties do not contain a resolvable `type` or `anyOf` type.
- For regex/pattern-constrained strings: `NotImplementedError("Example data generation has not been implemented for regex patterns. You must valid data for such columns explicitly!")`.

**Value precedence and generated values**
- Precedence is: `const` value, then `default` value, then non-required/nullable fields as `None`, then first `enum` value, then type-based synthesis.
- Unconstrained primitives: integer `-1`, number/float `-0.5`, string `"dummy_string"`, boolean `False`.
- Numeric bounds are deterministic: with both lower and upper bounds, choose the midpoint (`(lower + upper) / 2` for numbers, floor midpoint with `// 2` for integers); with only a lower bound, choose `lower + 1`; with only an upper bound, choose `upper - 1`. Exclusive bounds are treated as the effective lower/upper value for this calculation. Explicit unsigned integer dtypes clamp the lower side to at least `0`.
- String formats: `date` -> `date(1970, 1, 1)`, `date-time` -> `datetime(1970, 1, 1)` with the field dtype timezone attached when present, `time` -> `time(12, 30)`, and `duration` -> `timedelta(1)`.
- String length constraints: `minLength` yields that many `'a'` characters; otherwise `maxLength` yields `'a'` truncated to at most one character.
- Object fields are synthesized as nested dictionaries when the object corresponds to a nested Patito model schema; arbitrary object/dict schemas are not a supported example-generation target. The documented unsupported nested-object error is `NotImplementedError("Nested example generation only supported for nested pt.Model classes.")`.
- Array/list fields produce a one-element list containing the recursively generated item example. Optional/non-required array fields still produce `None` because nullability is handled before array synthesis.

### Component: Single model instance synthesis

#### `Model.example`

```python
@classmethod
def example(cls: type[ModelType], **kwargs: Any) -> ModelType: ...
```

Builds one instance of the concrete model class. Explicit keyword arguments override generated values; all unspecified fields are filled in schema/model field order using `example_value(field=...)`. Nested model dictionaries generated by `example_value` are parsed into nested model instances by normal model construction.

**Raises**
- `TypeError(f"{cls.__name__} does not contain fields {wrong_columns}!")` if any keyword is not a canonical model field name. Validation aliases are not accepted as replacement keys for example generation.

### Component: Polars dataframe synthesis

#### `Model.examples`

```python
@classmethod
def examples(
    cls: type[ModelType],
    data: dict | Iterable | None = None,
    columns: Iterable[str] | None = None,
) -> patito.polars.DataFrame: ...
```

Creates a model-bound `cls.DataFrame`, which is a Patito/Polars dataframe subclass retaining the model binding for operations such as `.validate()`, `.cast()`, and `.derive()`. Output columns follow model declaration order according to `cls.dtypes`.

**Input and shape rules**
- `data=None` creates a one-row example dataframe for supported schemas.
- Dict input uses canonical model field names. Non-string iterable values become full columns. Scalars and strings become literals broadcast to the dataframe height established by iterable columns.
- Non-dict iterable input is interpreted as row-oriented data and must be paired with `columns`; rows are transposed into column values.
- Columns not provided by `data` are generated from the model schema and materialized with the corresponding `cls.dtypes` entry. Optional fields become null values; list fields become one-element list values; nested models become struct-compatible nested dictionaries.

**Unique columns**
- For unspecified fields marked `unique=True`, generated values are deterministic, 1-based, and cast to the target model dtype. Observable examples include string values `"1"`, `"2"`, date values `1970-01-02`, `1970-01-03`, and datetimes offset from the Unix epoch by 1 and 2 microseconds.

**Raises**
- `TypeError(f"{cls.__name__}.examples() must be provided with column names!")` for non-dict iterable `data` without `columns`.
- `TypeError(f"{cls.__name__} does not contain fields {wrong_columns}!")` for unknown canonical field names.

### Component: pandas dataframe synthesis

#### `Model.pandas_examples`

```python
@classmethod
def pandas_examples(
    cls: type[ModelType],
    data: dict | Iterable,
    columns: Iterable[str] | None = None,
) -> pd.DataFrame: ...
```

Pandas equivalent of `examples()`, but `data` is required; there is no `None` default path. It normalizes dict or row-oriented iterable input to keyword columns, converts scalar/non-iterable values except strings into repeated cycles, zips the normalized iterables row by row, calls `example(**row_values)` for each row, and returns a `pandas.DataFrame` from each model’s `model_dump()` output. The number of rows follows Python `zip` semantics over the normalized iterables, so at least one finite iterable should determine the length.

**Raises**
- `ImportError("No module named 'pandas'")` when pandas support is unavailable.
- `TypeError(f"{cls.__name__}.pandas_examples() must be provided with column names!")` for non-dict iterable `data` without `columns`.
- Unknown field names propagate through `example()` as `TypeError(f"{cls.__name__} does not contain fields {wrong_columns}!")`.

Generated outputs are intended to validate successfully for supported field types; regex/pattern-constrained fields and unsupported arbitrary object schemas must be supplied explicitly rather than synthesized.

## Dynamic model derivation

Patito can derive new schema classes from an existing `Model` for joins, projections, renames, and schema expansion while keeping the result usable anywhere a normal Patito model is expected.

### Component: Public owner and shared derived-model contract

**Import Paths:** primary `from patito import Model`; also public `from patito.pydantic import Model`

All APIs in this section are classmethods on `Model` subclasses and return a `type[Model]` unless otherwise stated. A derived class must still behave as a Patito model subclass: it exposes metaclass/model helpers such as `.columns`, `.nullable_columns`, `.dtypes`, `.valid_dtypes`, `.DataFrame`, `.LazyFrame`, validation, row conversion, and example-data helpers.

For fields copied from an existing model, derivation preserves the field annotation, defaults, required-vs-optional status, Pydantic validation constraints, and Patito `Field(...)` metadata. In particular, copied required non-nullable fields remain required; copied optional or defaulted fields keep their nullability/default behavior. Join operations may additionally make affected copied fields nullable, and that nullable conversion is applied only to fields that are not already optional.

### Component: Join-compatible model derivation

#### Classmethod: `Model.join`

```python
@classmethod
def join(
    cls,
    other: type[Model],
    how: Literal["inner", "left", "outer", "asof", "cross", "semi", "anti"],
) -> type[Model]: ...
```

Builds a model compatible with joining `cls` with `other`.

**Behavior**
- `how="semi"` and `how="anti"` return `cls` itself.
- `how="inner"` and `how="cross"` include fields from both models and preserve original nullability.
- `how="left"` and `how="asof"` include fields from both models and make non-optional fields from `other` nullable.
- `how="outer"` includes fields from both models and makes non-optional fields from both sides nullable.
- Already optional fields remain optional; they are not treated as newly required or given a different default.
- Copied field validators/constraints still apply on the joined model.
- The generated class name is `{LeftModelName}{HowCapitalized}Join{RightModelName}`, for example `LeftInnerJoinRight` and `LeftLeftJoinRight`.
- If both models provide the same field name, the result can contain only one field under that name; the right-side field definition is the observed winner.
- The public contract is for the listed `how` literals; do not add incompatible extra validation requirements beyond that contract.

### Component: Selecting and dropping fields

#### Classmethod: `Model.select`

```python
@classmethod
def select(cls, fields: str | Iterable[str]) -> type[Model]: ...
```

Creates a model containing only the requested fields.

**Parameters**
- `fields`: one field name as a string, or an iterable of field names.

**Returns**
- A Patito model named `Selected{OriginalName}`.

**Raises**
- `ValueError` with message `The following selected fields do not exist: {...}` if any requested field is absent.

**Notes**
- `select("field")` yields a one-field model whose `.columns` is exactly `['field']`.
- For iterable input, callers should not rely on preserving the iterable’s order; compatibility only requires the selected field set and copied field behavior.

#### Classmethod: `Model.drop`

```python
@classmethod
def drop(cls, name: str | Iterable[str]) -> type[Model]: ...
```

Creates a model by removing matching fields from `cls`.

**Parameters**
- `name`: one field name as a string, or an iterable of field names.

**Returns and behavior**
- Returns a Patito model named `Dropped{OriginalName}`.
- Retained original fields keep their original relative order.
- Names that are not model fields are ignored rather than raising.

### Component: Renaming fields

#### Classmethod: `Model.prefix`

```python
@classmethod
def prefix(cls, prefix: str) -> type[Model]: ...
```

Returns a model with every field renamed by prepending `prefix`. Field definitions and nullability are preserved under the new names, and the renamed columns follow the original field order. The generated class name is the literal string `Prefixed{cls.__name__}`.

#### Classmethod: `Model.suffix`

```python
@classmethod
def suffix(cls, suffix: str) -> type[Model]: ...
```

Returns a model with every field renamed by appending `suffix`. Field definitions and nullability are preserved under the new names, and the renamed columns follow the original field order. The generated class name is the literal string `Suffixed{cls.__name__}`.

#### Classmethod: `Model.rename`

```python
@classmethod
def rename(cls, mapping: dict[str, str]) -> type[Model]: ...
```

Renames selected fields, where each key is an existing field name and each value is the replacement name.

**Returns and behavior**
- Returns a Patito model named `Renamed{OriginalName}`.
- Unmentioned fields are copied unchanged, in their original relative order.
- Renamed fields preserve their original definitions under the new names. Observable column order places unchanged fields first, followed by renamed fields in mapping insertion order.

**Raises**
- `ValueError` with message `The following fields do not exist for renaming: {...}` if any mapping key is not a field on the model.

### Component: Adding fields

#### Classmethod: `Model.with_fields`

```python
@classmethod
def with_fields(cls, **field_definitions: Any) -> type[Model]: ...
```

Extends a model with additional fields while preserving all original fields.

**Parameters**
- `**field_definitions`: keyword definitions of the form `field_name=(field_type, field_default)`, matching Pydantic model field-definition tuples.
- Use `...` as `field_default` for a required field with no default.
- A Patito/Pydantic field object may be used as the default, for example `new_col=(int, pt.Field(gt=10))`, so validation constraints and Patito field metadata apply to the added field.

**Returns and behavior**
- Returns a Patito model named `Expanded{OriginalName}`.
- Original fields are retained first in their original order; new fields are appended in keyword insertion order.
- If `field_default is None` and `field_type` is not already optional, the added field is treated as nullable/optional. For example, `c=(int, None)` is nullable, while `b=(int, ...)` is required and non-nullable.
- Malformed field-definition tuples are not a separate Patito validation surface; they follow the normal downstream model-creation errors.

### Component: Internal mechanics boundary

The public derivation methods may share private helpers that copy existing field definitions or add explicit `(type, default)` field definitions. Those helpers are not part of the documented public API; the externally important contract is that the public classmethods above return real Patito model classes with copied field metadata, correct nullability/requiredness, observable class names, and the documented error behavior.

## Validation errors and exception reporting

Patito reports dataframe schema/content failures as an aggregated validation exception with both structured error dictionaries and a deterministic human-readable string form. This lets validation callers inspect machine-readable `loc`/`msg`/`type` entries while still printing concise diagnostics for users.

### Component: Public exception exports

#### Class: `DataFrameValidationError`

**Import Path:** primary public form: `from patito import DataFrameValidationError`; additional supported forms: `from patito.exceptions import DataFrameValidationError`, or `import patito as pt` then `pt.exceptions.DataFrameValidationError`.

Internal qualified name: `src.patito.exceptions.DataFrameValidationError`.

**Signature:**
```python
class DataFrameValidationError(ValueError):
    def __init__(self, errors: Sequence[Any], model: type[pydantic.BaseModel]) -> None: ...
```

**Description:**
Raised when dataframe validation collects one or more failures. `patito.validators.validate(...)`, `Model.validate(...)`, and model-aware dataframe validation must raise/propagate this exact exception type for validation failures rather than wrapping it in another exception.

**Parameters and stored state:**
- `errors`: Patito’s collected wrapped validation failures. It may contain nested lists and wrapped nested `DataFrameValidationError` instances; unsupported raw objects cause error materialization to raise `RuntimeError` with the message form `Unknown error object: {error}`.
- `model`: the model class being validated. `model.__name__` is used in the string header.
- Instances expose/store `raw_errors`, `model`, and a lazy `_error_cache` initialized to `None`.

**Base class:** subclasses `ValueError`.

### Component: Structured error payloads

#### Method: `src.patito.exceptions.DataFrameValidationError.errors`

**Signature:**
```python
def errors(self) -> list[dict[str, Any]]: ...
```

**Returns:**
A cached list of error dictionaries. The first call flattens nested wrapped validation failures into `_error_cache`; later calls return the cached list object/content without recomputing.

Each dictionary has these required keys:
- `loc`: `tuple[str | int, ...]`, the error location path. Locations are accumulated as tuple components; this method does not convert nested paths to dotted strings. Some validator-produced locations may already be a single dotted string component, such as `("outer.inner",)`, while genuinely nested wrappers may produce multiple tuple components.
- `msg`: the human-readable message. If the originating exception has a message template, it is formatted with that exception’s attributes; otherwise `str(exception)` is used.
- `type`: a Pydantic-style category string derived from the originating exception category.

The optional key `ctx` is present only when the originating exception has a non-empty `__dict__`; its value is copied from that attribute dictionary.

Required payload examples include:
```python
{"loc": ("column_1",), "msg": "Missing column", "type": "type_error.missingcolumns"}
{"loc": ("column_2",), "msg": "Superfluous column", "type": "type_error.superfluouscolumns"}
{"loc": ("column_1",), "msg": "1 missing value", "type": "value_error.missingvalues"}
{"loc": ("int_column",), "msg": "Polars dtype String does not match model field type.", "type": "type_error.columndtype"}
{"loc": ("product_id",), "msg": "2 rows with duplicated values.", "type": "value_error.rowvalue"}
```

Other validation failures using `value_error.rowvalue` include enum/literal membership messages like `"Rows with invalid values: {'d'}."`, bounds messages like `"1 row with out of bound values."` / `"N rows with out of bound values."`, and custom constraint messages like `"1 row does not match custom constraints."` / `"N rows does not match custom constraints."`.

### Component: Human-readable formatting

`str(exc)` is deterministic and based on `exc.errors()`.

**Format contract:**
- Header line: `"1 validation error for <ModelName>"` for one error, otherwise `"N validation errors for <ModelName>"`.
- The header is followed by a newline and one block per error.
- In each block, the first line is the location rendered by joining `loc` tuple components with `" -> "`.
- The second line is two spaces, then the message, then a parenthesized type/context suffix:
  `"  <msg> (type=<type>)"`.
- If `ctx` is present and non-empty, each item is appended inside the same parentheses as `"; key=value"` in dictionary iteration order.
- Error blocks are newline-separated.

Example shape:
```text
3 validation errors for Product
is_for_sale
  Missing column (type=type_error.missingcolumns)
product_id
  2 rows with duplicated values. (type=value_error.rowvalue)
temperature_zone
  Rows with invalid values: {'oven'}. (type=value_error.rowvalue)
```

### Component: Adjacent row-retrieval exceptions

Patito also exposes cardinality exceptions through the `patito.exceptions` module. They are separate from dataframe validation: schema/content problems use `DataFrameValidationError`, while exact-one-row lookup failures use runtime exceptions.

- `patito.exceptions.RowDoesNotExist(RuntimeError)`: raised by `DataFrame.get(...)` when no rows match. The public message from that API is `"DataFrame.get() yielded 0 rows."`.
- `patito.exceptions.MultipleRowsReturned(RuntimeError)`: raised by `DataFrame.get(...)` when more than one row matches. For two rows, the public message is `"DataFrame.get() yielded 2 rows."`.

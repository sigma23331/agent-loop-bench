Implement the Python repository from scratch in `/workspace/datacompy` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

DataComPy is a Python library for comparing tabular datasets across multiple dataframe engines. It is designed for data validation and reconciliation workflows where two tables should match on shared keys, but exact equality is often too strict. Instead of only returning a boolean, DataComPy aligns rows, applies configurable comparison rules, and produces readable summaries of where two datasets agree or differ.

The repository is centered on a common comparison model with backend-specific implementations for pandas, Polars, Spark SQL, and Snowflake Snowpark, plus Fugue-based helpers for backend-agnostic and distributed comparisons. Users primarily interact with it through the Python API by creating compare objects such as `Compare`, `PolarsCompare`, `SparkSQLCompare`, or `SnowflakeCompare`, or by calling Fugue convenience functions for cross-backend matching.

Major workflows include:
- **Keyed dataframe comparison** using join columns or, for pandas, index-based alignment, including handling duplicate keys during matching.
- **Type-aware equality checks** with absolute and relative tolerances, null handling, and optional normalization such as ignoring case or whitespace.
- **Difference inspection** through unique-row extracts, intersecting-row checks, mismatch samples, per-column statistics, and subset or overlap tests.
- **Report generation** with built-in Jinja templates and optional custom templates, including text reports and saved HTML output.
- **Multi-backend execution** for in-memory pandas and Polars data, distributed Spark comparisons, Snowflake warehouse-backed tables, and Fugue-driven comparisons across supported dataframe systems.

In practice, DataComPy serves as a dataframe comparison toolkit for testing, migration validation, ETL verification, and other situations where teams need explainable evidence that two tabular representations contain the same business data.

## Core dataframe comparison workflow

This workflow defines DataComPy’s shared comparison lifecycle: validate two tabular inputs, align rows by join keys or pandas index, disambiguate duplicate keys, and expose boolean decisions for full matches, row overlap, and subset relationships.

### Component: shared comparison contract

#### Class: `datacompy.base.BaseCompare`

**Import Path**: `from datacompy.base import BaseCompare`

**Signature:**
```python
class BaseCompare(ABC): ...
```

`datacompy.base.BaseCompare` is the abstract base class for backend comparison classes. It supplies the concrete helper `datacompy.base.BaseCompare.only_join_columns` and declares the method/property names concrete backends must provide. A minimal subclass must define the `df1` and `df2` properties/setters and implement the abstract comparison hooks and query methods.

**Abstract API shape:**
- properties: `df1`, `df2`
- validation/lifecycle hooks: `_validate_dataframe(index: str, cast_column_names_lower: bool = True)`, `_compare(ignore_spaces: bool, ignore_case: bool)`, `_dataframe_merge(ignore_spaces: bool)`, `_intersect_compare(ignore_spaces: bool, ignore_case: bool)`
- column-set helpers: `df1_unq_columns()`, `df2_unq_columns()`, `intersect_columns()`; concrete implementations return ordered or set-like collections of column names
- match predicates and counts: `all_columns_match()`, `all_rows_overlap()`, `count_matching_rows()`, `intersect_rows_match()`, `matches(ignore_extra_columns: bool = False)`, `subset()`
- mismatch/report entry points: `sample_mismatch(column: str, sample_count: int = 10, for_display: bool = False)`, `all_mismatch(ignore_matching_cols: bool = False)`, and `report(...) -> str`. Public backend report methods support `sample_count`, `column_count`, `html_file`, and optionally `template_path`, but the base abstraction is primarily a name/behavior contract for subclassing.

**Method: `datacompy.base.BaseCompare.only_join_columns`**
```python
def only_join_columns(self) -> bool: ...
```
Returns `True` exactly when the join-column set is the complete column set on both inputs: `set(self.join_columns) == set(self.df1.columns) == set(self.df2.columns)`. It returns `False` if either dataframe has any non-join column.

### Component: temporary column naming

#### Function: `datacompy.base.temp_column_name`

**Import Path**: `from datacompy.base import temp_column_name`; also available as `import datacompy; datacompy.temp_column_name(...)` and, after importing the package, `datacompy.base.temp_column_name(...)`.

**Signature:**
```python
def temp_column_name(*dataframes) -> str: ...
```

**Parameters:**
- `*dataframes`: zero or more dataframe-like objects with a `.columns` attribute. `None` arguments are ignored.

**Returns:**
- The first non-colliding temporary column name in the sequence `"_temp_0"`, `"_temp_1"`, `"_temp_2"`, ... across all supplied column collections.

**Behavior:**
- With no inputs, returns `"_temp_0"`.
- If any input already contains `"_temp_0"`, returns the first later `_temp_N` not present in any input; for example, existing `"_temp_0"` and `"_temp_1"` produce `"_temp_2"`.
- The helper is backend-agnostic and is used to avoid overwriting user columns when temporary bookkeeping columns are needed.

### Component: pandas core realization of the workflow

#### Class: `datacompy.core.Compare`

**Import Path**: `import datacompy; datacompy.Compare(...)` or `from datacompy.core import Compare`.

**Signature:**
```python
class Compare(BaseCompare):
    def __init__(
        self,
        df1: pd.DataFrame,
        df2: pd.DataFrame,
        join_columns: List[str] | str | None = None,
        on_index: bool = False,
        abs_tol: float | Dict[str, float] = 0,
        rel_tol: float | Dict[str, float] = 0,
        df1_name: str = "df1",
        df2_name: str = "df2",
        ignore_spaces: bool = False,
        ignore_case: bool = False,
        cast_column_names_lower: bool = True,
    ) -> None: ...
```

`Compare` eagerly performs the pandas comparison during construction. It validates tolerances and join mode, validates both dataframes, detects duplicate join groups, aligns rows, compares intersecting values, and populates match state before methods such as `matches()` or `subset()` are called.

**Join-mode contract:**
- Use either explicit `join_columns` or `on_index=True`, not both. Supplying both raises `Exception("Only provide on_index or join_columns")`.
- `join_columns` safely supports a single `str`, `int`, or `float`, or an iterable/list-like collection of column names; names are stringified. With `cast_column_names_lower=True`, join names are also lowercased.
- `join_columns=None` is supported only with `on_index=True`. In index mode, `self.on_index` is `True` and `self.join_columns` is set to `[]`. Non-index construction without join columns is not a supported public mode.

**Validation and side effects:**
- `df1` and `df2` must be pandas `DataFrame` instances; otherwise the setter raises `TypeError("df1 must be a pandas DataFrame")` or `TypeError("df2 must be a pandas DataFrame")`.
- Column labels on the stored dataframes are stringified during validation. When `cast_column_names_lower=True` (default), the actual `DataFrame.columns` on the provided objects are lowercased in place.
- Missing join columns raise `ValueError` with messages beginning `"df1 must have all columns from join_columns: "` or `"df2 must have all columns from join_columns: "`.
- Duplicate column names after stringification/lowercasing raise `ValueError("df1 must have unique column names")` or `ValueError("df2 must have unique column names")`.
- Duplicate detection sets `_any_dupes=True` when either dataframe has duplicated index values in index mode, or duplicated rows over `join_columns` in explicit-key mode. Duplicate groups are paired deterministically without retaining generated temporary columns on `df1`, `df2`, or public result frames.
- `ignore_spaces=True` normalizes whitespace in string join columns for keyed alignment. `ignore_case` affects value comparison, not join-key case in pandas keyed joins.

**Initialized state:**
- `df1`, `df2`: validated pandas dataframes.
- `df1_name`, `df2_name`, `abs_tol`, `rel_tol`, `ignore_spaces`, `ignore_case`: stored from constructor arguments.
- `_any_dupes: bool`: whether duplicate-key or duplicate-index handling was required.
- `df1_unq_rows`, `df2_unq_rows`: rows unique to each side under the selected alignment.
- `intersect_rows`: aligned rows present on both sides, including suffixed value columns and comparison columns for shared non-key fields.
- `column_stats`: list of per-column metric dictionaries used by match decisions and reporting.

**Core decision methods:**
- `all_columns_match() -> bool`: `True` only when neither side has unique columns.
- `all_rows_overlap() -> bool`: `True` only when both `df1_unq_rows` and `df2_unq_rows` are empty.
- `count_matching_rows() -> int`: counts intersecting rows whose shared non-key comparison columns all match. If the inputs contain only join columns, every intersecting row is counted as matching.
- `intersect_rows_match() -> bool`: `False` when there are no intersecting rows; otherwise `True` when `count_matching_rows()` equals `len(intersect_rows)`.
- `matches(ignore_extra_columns: bool = False) -> bool`: `True` only when rows overlap completely, intersecting rows match, and either all columns match or `ignore_extra_columns=True`.
- `subset() -> bool`: `True` when dataframe 2 is contained in dataframe 1 on shared columns: `df2_unq_columns()` is empty, `df2_unq_rows` is empty, and intersecting rows match. Extra rows or columns in dataframe 1 do not by themselves make `subset()` false.

### Component: duplicate-group occurrence IDs

#### Function: `datacompy.core.generate_id_within_group`

**Import Path**: `import datacompy; datacompy.core.generate_id_within_group(...)`; also available as `from datacompy.core import generate_id_within_group` and `datacompy.generate_id_within_group(...)`.

**Signature:**
```python
def generate_id_within_group(
    dataframe: pd.DataFrame,
    join_columns: List[str],
) -> pd.Series[int]: ...
```

**Parameters:**
- `dataframe`: pandas dataframe whose join-key groups should be numbered.
- `join_columns`: list of column names defining the groups.

**Returns:**
- A pandas integer `Series` aligned to the input row order/index. Values are zero-based occurrence numbers within each join-key group, e.g. repeated identical keys receive `0`, `1`, ... in their original order.

**Raises:**
- `ValueError("DATACOMPY_NULL was found in your join columns")` if null-aware grouping is required and the reserved sentinel string `"DATACOMPY_NULL"` already appears in the join-key data.

**Behavior:**
Null-containing join keys are grouped so rows with the same pattern of key values, including null positions, receive increasing within-group IDs. This helper underpins deterministic duplicate-key pairing for pandas comparisons while preserving the caller-visible row order of the generated IDs.

## Column-level equality rules

This ability defines the reusable value-comparison rules used after rows have been aligned: tolerance lookup, null-aware equality, optional string normalization, numeric tolerance checks, list/array handling, and string-versus-date comparison for pandas and Polars backends.

### Component: Tolerance normalization and lookup

#### Function: `datacompy.base._validate_tolerance_parameter`

**Import Path:** `from datacompy.base import _validate_tolerance_parameter`

**Signature:**
```python
def _validate_tolerance_parameter(
    param_value: float | dict[str, float],
    param_name: str,
    case_mode: str = "lower",
) -> dict[str, float]: ...
```

**Behavior:**
- Accepts a scalar `int`/`float` or a dictionary of per-column tolerances for `abs_tol` and `rel_tol` style parameters.
- A non-negative scalar returns `{"default": float(param_value)}`.
- A negative scalar raises `ValueError(f"{param_name} cannot be negative")`.
- A dictionary returns a new dictionary whose values are converted to `float`; each key is stringified and normalized according to `case_mode`:
  - `"lower"`: lowercase keys.
  - `"upper"`: uppercase keys.
  - `"preserve"`: keep stringified keys unchanged.
- After key normalization, if the literal key `"default"` is absent, the returned mapping includes `"default": 0.0`.
- Invalid `case_mode` raises `ValueError("case_mode must be 'lower', 'upper', or 'preserve'")`.
- Non-scalar, non-dict input raises `TypeError(f"{param_name} must be a float or dictionary")`.
- Invalid dictionary entries raise exact `ValueError` messages:
  - non-numeric value: `Value for column '{col}' in {param_name} must be numeric`
  - negative value: `Value for column '{col}' in {param_name} cannot be negative`

**Notes:**
The helper is backend-agnostic. Pandas, Polars, and Spark comparison classes use lowercase-normalized tolerance keys when column names are lowercased and preserve case otherwise; Snowflake uses uppercase-normalized tolerance keys.

#### Function: `datacompy.base.get_column_tolerance`

**Import Path:** `from datacompy.base import get_column_tolerance`

**Signature:**
```python
def get_column_tolerance(column: str, tol_dict: dict[str, float]) -> float: ...
```

**Returns:**
- `tol_dict[column]` for an exact column-key match, including when `column == "default"`.
- Otherwise `tol_dict["default"]` when present.
- Otherwise `0.0`.

### Component: Pandas column equality

#### Function: `datacompy.core.normalize_string_column`

**Import Path:** `import datacompy; datacompy.core.normalize_string_column(...)`

**Signature:**
```python
def normalize_string_column(
    column: pd.Series,
    ignore_spaces: bool,
    ignore_case: bool,
) -> pd.Series: ...
```

**Behavior:**
- Normalizes only pandas string-like series: object dtype series whose inferred dtype is exactly `"string"`, and pandas string extension dtypes, including `string[python]` and `string[pyarrow]`.
- Does not normalize categorical, numeric, list-valued, or mixed object series.
- `ignore_spaces=True` strips leading/trailing whitespace with pandas string operations.
- `ignore_case=True` uppercases strings.
- Non-normalized inputs are returned unchanged.

#### Function: `datacompy.core.columns_equal`

**Import Path:** primary package-root export `import datacompy; datacompy.columns_equal(...)`; also available as `import datacompy; datacompy.core.columns_equal(...)`.

**Signature:**
```python
def columns_equal(
    col_1: pd.Series,
    col_2: pd.Series,
    rel_tol: float = 0,
    abs_tol: float = 0,
    ignore_spaces: bool = False,
    ignore_case: bool = False,
) -> pd.Series: ...
```

**Returns:** a boolean pandas `Series` with the same length as the inputs and its index assigned to `col_1.index`.

**Behavior:**
- Applies `datacompy.core.normalize_string_column` to both columns before comparing.
- Standard null semantics are null-aware in the main comparison paths: null/null compares `True`; null/non-null compares `False`.
- If either inferred dtype starts with `"mixed"`, the function returns all `False` unless **every** value in both columns is a `list` or `numpy.ndarray`. Fully list-like columns are compared row-by-row, shape-sensitively, using array equality with `equal_nan=True`, so empty lists/arrays match and `np.nan` elements at the same position match.
- String/string columns compare exactly after optional normalization.
- Datetime-like versus object columns are compared by attempting to parse the object side with `pd.to_datetime(obj_column)`, then with `pd.to_datetime(obj_column, format="mixed")`; if both conversions fail, the whole returned series for that path is all `False`.
- Other values are compared numerically with `numpy.isclose(col_1, col_2, rtol=rel_tol, atol=abs_tol, equal_nan=True)`. If that raises `TypeError`, both columns are retried after float conversion, which supports `Decimal`-like numeric values.
- If numeric comparison cannot be used, the final fallback is exact equality after casting both sides to strings. That last-resort string-cast comparison is not a separate null-aware rule; it compares the cast text values.
- Categorical columns are compared without whitespace or case normalization.

### Component: Polars column equality

#### Function: `datacompy.polars.normalize_string_column`

**Import Path:** `from datacompy.polars import normalize_string_column`

**Signature:**
```python
def normalize_string_column(
    column: pl.Series,
    ignore_spaces: bool,
    ignore_case: bool,
) -> pl.Series: ...
```

**Behavior:**
- Applies only to Polars string/UTF-8 series. It is not imported from or attached to the external `polars` package.
- `ignore_spaces=True` strips leading/trailing characters using Polars string operations.
- `ignore_case=True` uppercases strings.
- Categorical, numeric, list, array, and other non-string dtypes are returned unchanged.

#### Function: `datacompy.polars.columns_equal`

**Import Path:** `from datacompy.polars import columns_equal`

**Signature:**
```python
def columns_equal(
    col_1: pl.Series,
    col_2: pl.Series,
    rel_tol: float = 0,
    abs_tol: float = 0,
    ignore_spaces: bool = False,
    ignore_case: bool = False,
) -> pl.Series: ...
```

**Returns:** a boolean Polars `Series` aligned to the input length; fallback failure paths should still return an all-`False` boolean series rather than a scalar.

**Behavior:**
- Applies `datacompy.polars.normalize_string_column` to both columns first.
- String/string, temporal/temporal, list/list, and array/array pairs use null-safe equality semantics. List and fixed-size array comparisons are row-wise and shape-sensitive; empty values match, and `NaN` elements in the same position are treated as matching by the Polars equality path used here.
- String versus `Date`/`Datetime` combinations are special-cased in either argument order. The string side is parsed with non-strict datetime parsing, producing per-row comparison results: unparseable non-null strings compare `False` against real dates, while null/null still compares `True`.
- Other pairs attempt numeric comparison through `numpy.isclose(..., rtol=rel_tol, atol=abs_tol, equal_nan=True)`. If the direct numeric path raises `TypeError`, both sides are retried after strict casting to `pl.Float64`, supporting decimal-like numeric values when castable.
- If numeric comparison cannot be used, the final fallback compares string-cast values exactly; if even that cannot be produced, the result is all `False` for the column length.
- Categorical columns are compared without whitespace or case normalization.

Together, `datacompy.base._validate_tolerance_parameter`, `datacompy.base.get_column_tolerance`, `datacompy.core.columns_equal`, `datacompy.core.normalize_string_column`, `datacompy.polars.columns_equal`, and `datacompy.polars.normalize_string_column` define the column-level equality contract consumed by higher-level dataframe comparison classes after alignment.

## Mismatch inspection and statistics

This ability turns an aligned dataframe comparison into inspectable diagnostics: unique rows on each side, intersecting-row mismatch extracts, per-column counts and deltas, and the structured summary payload consumed by comparison reports.

### Component: Shared mismatch state on compare objects

**Import Path:** `from datacompy.core import Compare` or `import datacompy; datacompy.Compare(...)` for pandas; `from datacompy.polars import PolarsCompare` or `from datacompy import PolarsCompare` for Polars.

After construction, `Compare` and `PolarsCompare` expose these mismatch-facing attributes:
- `df1_unq_rows`: rows found only in dataframe 1, using the join columns or index alignment rules already established by the comparison backend.
- `df2_unq_rows`: rows found only in dataframe 2.
- `intersect_rows`: rows found on both sides. Join columns remain unsuffixed; shared non-key value columns are stored as `<column>_<df1_name>` and `<column>_<df2_name>`, with boolean `<column>_match` columns added for compared non-key columns.
- `column_stats`: one dict per shared column containing `column`, `match_column`, `match_cnt`, `unequal_cnt`, `dtype1`, `dtype2`, `all_match`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`.

`column_stats` semantics:
- For non-key columns, `match_cnt` is the count of `True` values in `<column>_match`; `unequal_cnt` is `row_cnt - match_cnt`, where `row_cnt` is the number of intersecting rows.
- `null_diff` is the number of intersecting rows where exactly one side is null.
- `max_diff` is computed by the backend’s `calculate_max_diff` helper.
- `all_match` is `True` only when the two source dtypes are equal and `unequal_cnt == 0`; matching values with different dtypes are therefore not an all-match column.
- Pandas dtype labels are stringified from the pandas dtype, with pandas `string` dtype represented from the dtype `repr`; Polars dtype labels use `str(dtype)`.
- For join columns, `match_cnt` is the number of intersecting rows, `max_diff` is `0.0`, and `null_diff` is `0`. If the comparison has only join columns, the join-column `row_cnt` also includes rows unique to either side, so unique keys contribute to `unequal_cnt`.

### Component: Pandas mismatch inspection methods

**Import Path:** `from datacompy.core import Compare` or `import datacompy; datacompy.Compare(...)`

```python
def sample_mismatch(self, column: str, sample_count: int = 10, for_display: bool = False) -> pd.DataFrame | None: ...
def all_mismatch(self, ignore_matching_cols: bool = False) -> pd.DataFrame: ...
def count_matching_rows(self) -> int: ...
def intersect_rows_match(self) -> bool: ...
```

`sample_mismatch()` returns an arbitrary sample of up to `sample_count` mismatching rows for `column`; it is not a stable first-N slice. For a non-key compared column, the returned dataframe contains `self.join_columns` plus `<column>_<df1_name>` and `<column>_<df2_name>`. With `for_display=True`, the value columns are renamed to `"<column> (<df1_name>)"` and `"<column> (<df2_name>)"`. If a requested non-key column is not an intersecting comparison column, pandas logs an error and returns `None`. In join-column-only comparisons, or when sampling a join column, the sample is drawn from concatenated unique-row values for that column.

`all_mismatch()` returns every intersecting row where at least one selected comparison column mismatches. By default, it includes join columns plus both suffixed value columns for every compared non-key column. With `ignore_matching_cols=True`, columns whose full comparison is equal are omitted from the output, but row filtering is still based on the remaining selected match columns. If the comparison contains only join columns, it returns `pd.concat([self.df1_unq_rows, self.df2_unq_rows])`; if no match columns remain, it falls back to concatenated unique-row join keys.

`count_matching_rows()` counts intersecting rows for which all non-key `*_match` columns are true. When there are no non-key comparison columns, pandas counts every intersecting row as matching. `intersect_rows_match()` returns `False` when there are no intersecting rows; otherwise it compares `count_matching_rows()` to the intersecting row count.

### Component: Polars mismatch inspection methods

**Import Path:** `from datacompy.polars import PolarsCompare` or `from datacompy import PolarsCompare`

```python
def sample_mismatch(self, column: str, sample_count: int = 10, for_display: bool = False) -> pl.DataFrame | None: ...
def all_mismatch(self, ignore_matching_cols: bool = False) -> pl.DataFrame: ...
def count_matching_rows(self) -> int: ...
def intersect_rows_match(self) -> bool: ...
```

Polars follows the same output schema for valid mismatch extraction: sampled non-key mismatches contain join columns plus `<column>_<df1_name>` and `<column>_<df2_name>`, and `for_display=True` renames those value columns to `"<column> (<df1_name>)"` / `"<column> (<df2_name>)"`. The sample is arbitrary and capped by the available mismatch count. Unlike pandas, invalid non-key column requests are not explicitly converted to `None`; missing-column access should propagate the backend error. Join-column-only sampling uses concatenated unique-row values.

`all_mismatch(ignore_matching_cols=False)` returns a Polars dataframe with join columns and paired suffixed value columns for rows with any mismatch. `ignore_matching_cols=True` omits fully matching value columns. If there are only join columns, it returns `pl.concat([df1_unq_rows, df2_unq_rows])`; if no match columns remain after selection, it returns concatenated unique join-key rows. `count_matching_rows()` returns the number of intersecting rows where all non-key match columns are true; with no non-key match columns it returns `len(intersect_rows)` when there is overlap and `0` otherwise. `intersect_rows_match()` is `False` for an empty intersection.

### Component: Maximum-difference helpers

#### Function: `datacompy.core.calculate_max_diff`

**Import Path:** primary tested/public form `import datacompy; datacompy.calculate_max_diff(...)`; module form `from datacompy.core import calculate_max_diff` is also supported. The qualified implementation name is `datacompy.core.calculate_max_diff`.

```python
def calculate_max_diff(col_1: pd.Series[Any], col_2: pd.Series[Any]) -> float: ...
```

Computes the maximum absolute numeric difference used in pandas `column_stats`. Both inputs are cast to float, the absolute difference is computed row-wise, and the maximum is returned. If casting or subtraction fails for any reason, the function returns `0.0` rather than raising. Observable outcomes include `0` for identical numeric data, `0.2` for a maximum float delta of two tenths, `0.1` for `Decimal` values or numeric strings that cast to float, `0.1` when null-containing numeric columns still have a finite maximum among comparable values, `0.0` for non-castable mixed strings, and `np.inf` when the maximum numeric difference is infinite.

#### Function: `datacompy.polars.calculate_max_diff`

**Import Path:** `from datacompy.polars import calculate_max_diff`. The helper belongs to DataComPy’s Polars backend; the external `polars` package is not an import path for this DataComPy function. The qualified implementation name is `datacompy.polars.calculate_max_diff`.

```python
def calculate_max_diff(col_1: pl.Series, col_2: pl.Series) -> float: ...
```

Polars equivalent of the pandas helper. It casts both series to `pl.Float64`, computes the absolute row-wise difference, and returns the maximum. Any casting/subtraction failure returns `0.0`. It has the same representative results as the pandas helper for identical values, float deltas such as `0.2`, decimals and numeric strings such as `0.1`, non-castable mixed strings as `0.0`, and infinite differences as `np.inf`.

### Component: Report-consumed mismatch summary payloads

Report rendering receives nested dictionaries assembled from the comparison state. These are effective output contracts because custom templates may reference them:
- `column_summary`: `common_columns`, `df1_unique`, `df2_unique`, `df1_name`, `df2_name`. In pandas, `df1_unique` and `df2_unique` are integer counts; in Polars, they are formatted strings containing the count and the ordered unique-column items.
- `row_summary`: `match_columns`, `abs_tol`, `rel_tol`, `common_rows`, `df1_unique`, `df2_unique`, `unequal_rows`, `equal_rows`, `df1_name`, `df2_name`, and `has_duplicates` (`"Yes"` or `"No"`). For pandas index comparisons, `match_columns` is the string `"index"`; otherwise it is the comma-separated join-column list.
- `column_comparison`: `unequal_columns`, `equal_columns`, and `unequal_values`, where unequal/equal columns are counted from `column_stats` using `unequal_cnt`.
- `mismatch_stats`: always present as a top-level context key. When mismatches exist, it contains `has_mismatches=True`, `stats`, `df1_name`, `df2_name`, `samples`, and `has_samples`. Each `stats` entry contains `column`, `dtype1`, `dtype2`, `unequal_cnt`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`. Pandas sorts these entries by `column`; Polars preserves construction order. When no mismatches exist, `mismatch_stats` contains only `has_mismatches=False` and `has_samples=False`.
- `df1_unique_rows` and `df2_unique_rows`: each contains `has_rows`, `rows`, and `columns` for report display samples.

These summaries, together with `df1_name`, `df2_name`, `df1_shape`, `df2_shape`, and `column_count`, are the report-facing representation of mismatch inspection results.

## Templated comparison reporting

DataComPy’s reporting layer converts comparison summary data into text reports through Jinja templates, normalizes dataframe samples into printable strings, and can persist rendered reports as minimal HTML. The shared direct helper APIs are in `datacompy.base`; `df_to_str`, `render`, and `save_html_report` are also package-root exports.

### Component: Template resolution and rendering helpers

#### Function: `datacompy.base._resolve_template_path`

**Import Path:** `from datacompy.base import _resolve_template_path`

**Signature:**
```python
def _resolve_template_path(template_name: str) -> tuple[str, str]: ...
```

**Returns:** `(template_dir, template_file)` as strings suitable for loading `template_file` from `template_dir`.

**Behavior and errors:**
- If `template_name` is an absolute path, that exact file must exist. Missing absolute files raise `FileNotFoundError` with message shape `Template file not found: <absolute_path>`. Existing absolute files return `(str(path.parent), path.name)`.
- Relative names are resolved beneath DataComPy’s bundled templates directory.
- Relative lookup tries these candidates in order: the name exactly as supplied; the same path with `.j2` as its suffix; and, only when the supplied name ends in `.j2`, the same path with that suffix removed.
- Existing relative subpaths are supported when the exact supplied relative path exists, for example `subdir/test_template.j2`.
- Relative lookup failures raise `FileNotFoundError`; the message includes the requested `template_name` and a `(tried: ...)` list of candidate paths.

#### Function: `datacompy.base.render`

**Import Path:** primary `from datacompy.base import render`; also exported as `from datacompy import render` / `datacompy.render`.

**Signature:**
```python
def render(template_name: str, **context: Any) -> str: ...
```

**Parameters:**
- `template_name`: bundled template name, relative template path under the bundled templates directory, or absolute template file path. Names may include or omit `.j2` when `_resolve_template_path` can find a matching file.
- `**context`: variables exposed to Jinja.

**Returns:** rendered template text with `.strip()` applied to the final rendered string. This stripping applies to bundled and custom templates alike.

**Raises:** `FileNotFoundError` from template resolution for missing templates; normal Jinja rendering exceptions may propagate for invalid templates or invalid template operations.

**Rendering contract:** templates are loaded from the resolved directory and rendered with Jinja2. Jinja block whitespace is trimmed/lstripped, so block-only lines are not preserved exactly as raw file text.

### Component: Dataframe sample stringification

#### Function: `datacompy.base.df_to_str`

**Import Path:** primary `from datacompy.base import df_to_str`; also exported as `from datacompy import df_to_str` / `datacompy.df_to_str`.

**Signature:**
```python
def df_to_str(df: Any, sample_count: int | None = None, on_index: bool = False) -> str: ...
```

**Behavior:** attribute-based dispatch is part of the contract and occurs in this order:
1. Objects with `to_string` are treated as pandas-like. If `on_index` is `False` and the object also has `reset_index`, render `df.reset_index(drop=True).to_string()`; if `on_index` is `True`, render `df.to_string()` preserving the current index. `sample_count` is ignored in this branch.
2. Objects with `toPandas` are treated as Spark/Snowflake-like. If `sample_count is not None`, first apply `df.limit(sample_count)`, then render `df.toPandas().to_string()`.
3. Objects with `to_pandas` are treated as Polars-like and rendered as `df.to_pandas().to_string()`. Both `sample_count` and `on_index` are ignored in this branch.
4. All other values return `str(df)`.

**Returns:** a plain `str` table/sample representation for report templates.

### Component: HTML report saving

#### Function: `datacompy.base.save_html_report`

**Import Path:** primary `from datacompy.base import save_html_report`; also exported as `from datacompy import save_html_report` / `datacompy.save_html_report`.

**Signature:**
```python
def save_html_report(report: str, html_file: str | Path) -> None: ...
```

**Parameters:**
- `report`: already-rendered report text.
- `html_file`: destination path as a string or `pathlib.Path`.

**Returns:** `None`.

**Behavior:** converts `html_file` to a `Path`, creates parent directories with `parents=True, exist_ok=True`, and writes UTF-8 text using this fixed minimal wrapper with the report inserted verbatim and unescaped inside `<pre>`:
```html
<html><head><title>DataComPy Report</title></head><body><pre>{report}</pre></body></html>
```

### Component: Backend report integration and template context

Pandas `Compare.report`, `PolarsCompare.report`, `SparkSQLCompare.report`, `SnowflakeCompare.report`, and Fugue `report(...)` all render through the shared template layer. Class-based backends accept `template_path`; if it is falsy they use the bundled default name `report_template.j2`. Fugue distributed report generation uses the same default template name. A truthy `html_file` value triggers `save_html_report(rendered_report, html_file)`; falsy values such as `None` or `""` do not save a file.

The common top-level context provided to report templates includes these keys: `column_summary`, `row_summary`, `column_comparison`, `mismatch_stats`, `df1_unique_rows`, `df2_unique_rows`, `df1_name`, `df2_name`, `df1_shape`, `df2_shape`, and `column_count`.

Minimal nested context schemas:
- `column_summary`: `common_columns`, `df1_unique`, `df2_unique`, `df1_name`, `df2_name`.
- `row_summary`: `match_columns`, `abs_tol`, `rel_tol`, `common_rows`, `df1_unique`, `df2_unique`, `unequal_rows`, `equal_rows`, `df1_name`, `df2_name`, `has_duplicates` where duplicate status is rendered as `"Yes"` or `"No"`.
- `column_comparison`: `unequal_columns`, `equal_columns`, `unequal_values`.
- `mismatch_stats`: always has `has_mismatches` and `has_samples`. When mismatches are present, it also has `stats`, `samples`, `df1_name`, and `df2_name`; each entry in `stats` contains `column`, `dtype1`, `dtype2`, `unequal_cnt`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`.
- `df1_unique_rows` and `df2_unique_rows`: each has `has_rows`, `rows`, and `columns`, where `rows` is the `df_to_str` output for the sampled unique-row data and `columns` identifies the displayed columns.

`datacompy.base.render` and `datacompy.base.df_to_str` are therefore coupled to the report payload shape: custom templates may reference these context names directly, and rendered samples are already plain strings suitable for text or `<pre>` HTML output.

## Pandas comparison backend

The pandas backend provides the in-memory `DataFrame` comparator used for keyed or index-based comparisons. `datacompy.core.Compare` validates pandas inputs, normalizes column labels, aligns rows, calculates per-column equality statistics, and exposes match predicates, mismatch extracts, and text reports.

### Component: Public pandas comparator

#### Class: `datacompy.core.Compare`

**Import Path**: primary tested access is `import datacompy; datacompy.core.Compare(...)`. Also supported: `import datacompy; datacompy.Compare(...)` and `from datacompy.core import Compare`.

**Signature:**
```python
class Compare(BaseCompare):
    def __init__(
        self,
        df1: pd.DataFrame,
        df2: pd.DataFrame,
        join_columns: List[str] | str | None = None,
        on_index: bool = False,
        abs_tol: float | Dict[str, float] = 0,
        rel_tol: float | Dict[str, float] = 0,
        df1_name: str = "df1",
        df2_name: str = "df2",
        ignore_spaces: bool = False,
        ignore_case: bool = False,
        cast_column_names_lower: bool = True,
    ) -> None: ...
```

**Constructor contract:**
- `df1` and `df2` must be `pandas.DataFrame`; otherwise the `datacompy.core.Compare.df1` / `datacompy.core.Compare.df2` setters raise `TypeError("df1 must be a pandas DataFrame")` or `TypeError("df2 must be a pandas DataFrame")`.
- Provide either `join_columns` or `on_index=True`. Passing both raises `Exception("Only provide on_index or join_columns")`. With `on_index=True`, `join_columns` is set to `[]` and row alignment uses index values.
- `join_columns` accepts a string, integer, float, or list. Scalar values become a one-element list; all join-column names and all dataframe column labels are coerced to strings. When `cast_column_names_lower=True` (default), those strings are lowercased; tolerance dict keys are normalized the same way. When `False`, case is preserved.
- Missing join columns raise `ValueError` with `"df1 must have all columns from join_columns: ..."` or `"df2 must have all columns from join_columns: ..."`. Duplicate column labels after stringification/lowercasing raise `ValueError("df1 must have unique column names")` or the `df2` equivalent.
- Duplicate join-key groups, or duplicate index values in index mode, set duplicate-handling state so later alignment pairs duplicates deterministically.

**Post-initialization public state:**
- `join_columns`, `on_index`, `df1_name`, `df2_name`, `abs_tol`, `rel_tol`, `ignore_spaces`, and `ignore_case` retain the effective comparison configuration.
- `df1_unq_rows`, `df2_unq_rows`, and `intersect_rows` are pandas dataframes containing rows unique to each side and rows present on both sides. `intersect_rows` includes suffixed value columns and generated `<column>_match` columns for compared non-key columns.
- `column_stats` is a list of dictionaries with keys such as `column`, `match_column`, `match_cnt`, `unequal_cnt`, `dtype1`, `dtype2`, `all_match`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`.

### Component: Column sets and row alignment

**Methods:**
```python
def df1_unq_columns(self) -> OrderedSet[str]: ...
def df2_unq_columns(self) -> OrderedSet[str]: ...
def intersect_columns(self) -> OrderedSet[str]: ...
def _dataframe_merge(self, ignore_spaces: bool) -> None: ...
```

`datacompy.core.Compare.df1_unq_columns()` returns columns only in `df1`, `datacompy.core.Compare.df2_unq_columns()` returns columns only in `df2`, and `datacompy.core.Compare.intersect_columns()` returns shared columns. All preserve left-to-right dataframe order through `OrderedSet` semantics.

`datacompy.core.Compare._dataframe_merge()` is the alignment step behind construction. It populates `df1_unq_rows`, `df2_unq_rows`, and `intersect_rows`; supports join-column and index modes; trims string join keys when `ignore_spaces=True`; and handles duplicate keys/indexes so row counts and paired outputs remain stable.

### Component: Match predicates

**Signatures:**
```python
def all_columns_match(self) -> bool: ...
def all_rows_overlap(self) -> bool: ...
def count_matching_rows(self) -> int: ...
def intersect_rows_match(self) -> bool: ...
def matches(self, ignore_extra_columns: bool = False) -> bool: ...
def subset(self) -> bool: ...
```

- `datacompy.core.Compare.all_columns_match()` is `True` only when both unique-column sets are empty.
- `datacompy.core.Compare.all_rows_overlap()` is `True` only when both unique-row dataframes are empty.
- `datacompy.core.Compare.count_matching_rows()` counts intersecting rows where all non-key `<column>_match` values are true. In join-only comparisons, the empty match-column set effectively counts intersecting rows.
- `datacompy.core.Compare.intersect_rows_match()` returns `False` for an empty intersection; otherwise it compares `count_matching_rows()` with `len(intersect_rows)`.
- `datacompy.core.Compare.matches(ignore_extra_columns=False)` requires row overlap and intersect-row equality. Extra columns are ignored only when `ignore_extra_columns=True`; extra rows are never ignored.
- `datacompy.core.Compare.subset()` means dataframe 2 is contained in dataframe 1: no columns unique to df2, no rows unique to df2, and intersecting rows match. It can be `True` while `matches()` is `False` if df1 has extra rows or columns.

### Component: Mismatch extraction

**Signatures:**
```python
def sample_mismatch(self, column: str, sample_count: int = 10, for_display: bool = False) -> pd.DataFrame | None: ...
def all_mismatch(self, ignore_matching_cols: bool = False) -> pd.DataFrame: ...
```

`datacompy.core.Compare.sample_mismatch()` returns up to `sample_count` random mismatching rows for one column, capped by the number available. For non-key compared columns, columns are `join_columns` followed by `<column>_<df1_name>` and `<column>_<df2_name>`; `for_display=True` renames value columns to `"<column> (<df1_name>)"` and `"<column> (<df2_name>)"`. If the column is not an intersecting comparison column, it logs `Column: {column} is not an intersecting column. No mismatches can be generated.` and returns `None`. In join-only comparisons, it samples the concatenated unique-row values for the requested join column and returns a one-column dataframe.

`datacompy.core.Compare.all_mismatch()` returns every intersecting row with at least one selected mismatch. Output ordering is join columns first, then paired suffixed value columns in intersect-column order. With `ignore_matching_cols=True`, columns whose entire comparison is equal are omitted. If only join columns exist, it returns `pd.concat([df1_unq_rows, df2_unq_rows])`; if no `_match` columns are selected, it falls back to concatenated unique join-key rows.

### Component: Reporting entry point

**Signature:**
```python
def report(
    self,
    sample_count: int = 10,
    column_count: int = 10,
    html_file: str | None = None,
    template_path: str | None = None,
) -> str: ...
```

`datacompy.core.Compare.report()` renders and returns the text report. `template_path=None` uses bundled `report_template.j2`; custom absolute paths and extensionless template files are resolved by the shared render layer, and missing templates raise `FileNotFoundError`. The template context contains `column_summary`, `row_summary`, `column_comparison`, `mismatch_stats`, `df1_unique_rows`, `df2_unique_rows`, `df1_name`, `df2_name`, `df1_shape`, `df2_shape`, and `column_count`; these summary sections are derived from `column_stats` and row state. `sample_count` limits samples, while `column_count` truncates unique-row sample columns and affects labels such as `(First 1 Columns)` / `(First 2 Columns)`. If `html_file` is supplied, the rendered report is also saved as HTML, but the method still returns the rendered text string.

## Polars comparison backend

The Polars backend provides the DataComPy comparison workflow for `polars.DataFrame` inputs: validate keyed inputs, align rows with Polars joins, compute column statistics using the shared tolerance and string-normalization rules, expose mismatch extracts, and render comparison reports.

### Component: Public Polars comparator

**Import Path**: primary public form `from datacompy import PolarsCompare`; module form `from datacompy.polars import PolarsCompare` is also supported.

#### Class: `datacompy.polars.PolarsCompare`

**Signature:**
```python
class PolarsCompare(BaseCompare):
    def __init__(
        self,
        df1: pl.DataFrame,
        df2: pl.DataFrame,
        join_columns: list[str] | str,
        abs_tol: float | dict[str, float] = 0,
        rel_tol: float | dict[str, float] = 0,
        df1_name: str = "df1",
        df2_name: str = "df2",
        ignore_spaces: bool = False,
        ignore_case: bool = False,
        cast_column_names_lower: bool = True,
    ) -> None: ...
```

Construction immediately validates both dataframes, detects duplicate join-key groups, performs row alignment, and populates `df1_unq_rows`, `df2_unq_rows`, `intersect_rows`, and `column_stats`.

**Parameters and validation:**
- `df1` and `df2` must be `pl.DataFrame`; otherwise raise `TypeError("df1 must be a Polars DataFrame")` or `TypeError("df2 must be a Polars DataFrame")`.
- `join_columns` may be a single string or a list. List members are converted to strings. With `cast_column_names_lower=True`, dataframe column names, join-column names, and tolerance dict keys are normalized to lowercase; with `False`, names are preserved.
- Any non-string, non-list `join_columns` value raises `TypeError(f"{join_columns} must be a string or list of string(s)")`.
- Missing join columns raise `ValueError("df1 must have all columns from join_columns: {...}")` or the corresponding `df2` message.
- Duplicate column names are invalid. When lowercasing creates duplicate Polars column names, Polars may surface `polars.exceptions.DuplicateError` with text such as `"column with name 'a' has more than one occurrence"`.
- `abs_tol` and `rel_tol` accept a scalar or per-column dictionary with optional `"default"`; negative or nonnumeric tolerance values follow the shared tolerance validator’s `ValueError`/`TypeError` behavior.

**Alignment and stored state:**
- Rows are aligned by a full outer join on `join_columns`; null join-key values match other null join-key values.
- If either dataframe has duplicate join-key groups, a temporary 1-based within-group ID is added to both sides and included in the join key set, then omitted from final public outputs.
- `df1_unq_rows` and `df2_unq_rows` are `pl.DataFrame` objects containing rows present only on that side, with that side’s column names.
- `intersect_rows` includes join columns, paired non-join columns named `<column>_<df1_name>` and `<column>_<df2_name>`, and boolean `<column>_match` columns for shared non-join columns.
- `column_stats` is a list of dictionaries with keys: `column`, `match_column`, `match_cnt`, `unequal_cnt`, `dtype1`, `dtype2`, `all_match`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`.

**Column-set and match predicate methods:**
```python
def df1_unq_columns(self) -> OrderedSet[str]: ...
def df2_unq_columns(self) -> OrderedSet[str]: ...
def intersect_columns(self) -> OrderedSet[str]: ...
def all_columns_match(self) -> bool: ...
def all_rows_overlap(self) -> bool: ...
def count_matching_rows(self) -> int: ...
def intersect_rows_match(self) -> bool: ...
def matches(self, ignore_extra_columns: bool = False) -> bool: ...
def subset(self) -> bool: ...
```

- `datacompy.polars.PolarsCompare.df1` and `datacompy.polars.PolarsCompare.df2` expose the validated Polars frames after configured name normalization.
- `datacompy.polars.PolarsCompare.df1_unq_columns()` and `datacompy.polars.PolarsCompare.df2_unq_columns()` return ordered sets of columns unique to each side, preserving each side’s original column order.
- `datacompy.polars.PolarsCompare.intersect_columns()` returns shared columns in `df1` column order.
- `datacompy.polars.PolarsCompare.all_columns_match()` returns `True` exactly when both unique-column sets are empty; it does not imply values match.
- `datacompy.polars.PolarsCompare.all_rows_overlap()` returns `True` when both unique-row dataframes are empty.
- `datacompy.polars.PolarsCompare.count_matching_rows()` counts intersecting rows where all non-join `*_match` columns are true. If there are only join columns, it returns `len(intersect_rows)` when there is overlap, otherwise `0`.
- `datacompy.polars.PolarsCompare.intersect_rows_match()` returns `False` for an empty intersection; otherwise it requires `count_matching_rows()` to equal the intersect-row count.
- `datacompy.polars.PolarsCompare.matches(ignore_extra_columns=False)` requires `all_rows_overlap()` and `intersect_rows_match()`, and also requires `all_columns_match()` unless `ignore_extra_columns=True`.
- `datacompy.polars.PolarsCompare.subset()` is asymmetric: it returns `True` when dataframe 2 is a subset of dataframe 1, meaning no columns unique to df2, no rows unique to df2, and matching intersecting rows.

### Component: Mismatch extraction and reporting

#### Methods: `datacompy.polars.PolarsCompare.sample_mismatch` and `datacompy.polars.PolarsCompare.all_mismatch`

**Signatures:**
```python
def sample_mismatch(
    self, column: str, sample_count: int = 10, for_display: bool = False
) -> pl.DataFrame | None: ...

def all_mismatch(self, ignore_matching_cols: bool = False) -> pl.DataFrame: ...
```

`sample_mismatch()` accepts a raw logical column name. For a shared non-join column, it returns up to `sample_count` mismatching intersect rows with columns `join_columns + [f"{column}_{df1_name}", f"{column}_{df2_name}"]`; `for_display=True` renames the value columns to `"<column> (<df1_name>)"` and `"<column> (<df2_name>)"`. For join-column-only comparisons, or when sampling a join column, it returns a one-column frame sampled from the concatenated unique-row values for that join column. Invalid column names are not guaranteed to be handled gracefully and may surface Polars errors.

`all_mismatch()` returns a Polars frame of mismatching data. If the comparison has only join columns, it returns `pl.concat([df1_unq_rows, df2_unq_rows])`. Otherwise, it filters `intersect_rows` to rows where at least one selected `*_match` column is false and returns join columns plus paired suffixed value columns. With `ignore_matching_cols=True`, fully matching compared columns are omitted. If no match columns are selected, it falls back to concatenated unique-row join-key values.

#### Method: `datacompy.polars.PolarsCompare.report`

**Signature:**
```python
def report(
    self,
    sample_count: int = 10,
    column_count: int = 10,
    html_file: str | None = None,
    template_path: str | None = None,
) -> str: ...
```

Renders and returns the comparison report using `template_path` or the bundled `report_template.j2`. A missing template raises `FileNotFoundError`. If `html_file` is provided, the rendered report is also saved through the shared HTML-report helper. The template context includes `column_summary`, `row_summary`, `column_comparison`, `mismatch_stats`, `df1_unique_rows`, `df2_unique_rows`, `df1_name`, `df2_name`, `df1_shape`, `df2_shape`, `column_count`, and should expose the comparison `column_stats` list for custom templates. `column_count` limits the displayed columns in unique-row samples.

### Component: Duplicate-row disambiguation helper

**Import Path**: `from datacompy.polars import generate_id_within_group`

#### Function: `datacompy.polars.generate_id_within_group`

**Signature:**
```python
def generate_id_within_group(
    dataframe: pl.DataFrame,
    join_columns: list[str],
) -> pl.Series: ...
```

Returns a `pl.Series` containing a 1-based occurrence number within each `join_columns` group in dataframe row order, e.g. repeated keys produce counts such as `[1, 2, 1]`.

If any join column contains nulls, all join columns are cast to strings, nulls are filled with the sentinel string `"DATACOMPY_NULL"`, and grouping is performed on those transformed join columns. If that sentinel string already appears in the join-column data when null handling is needed, raise `ValueError("DATACOMPY_NULL was found in your join columns")`. The helper is used by `datacompy.polars.PolarsCompare` when duplicate-key groups require one-to-one row pairing.

## Spark SQL comparison backend

The Spark SQL backend compares PySpark DataFrames without collecting the full datasets locally: it validates Spark inputs, aligns rows with null-safe keyed joins, computes Spark `Column` expressions for equality, exposes Spark DataFrames for unique and mismatched rows, and renders the shared DataComPy report structure.

### Component: Main Spark comparator

**Import Path:** `from datacompy import SparkSQLCompare` (package-root public form) or `from datacompy.spark.sql import SparkSQLCompare` (backend module form)

#### Class: `datacompy.spark.sql.SparkSQLCompare`

**Signature:**
```python
class SparkSQLCompare(BaseCompare):
    def __init__(
        self,
        spark_session: pyspark.sql.SparkSession,
        df1: pyspark.sql.DataFrame,
        df2: pyspark.sql.DataFrame,
        join_columns: list[str] | str,
        abs_tol: float | dict[str, float] = 0,
        rel_tol: float | dict[str, float] = 0,
        df1_name: str = "df1",
        df2_name: str = "df2",
        ignore_spaces: bool = False,
        ignore_case: bool = False,
        cast_column_names_lower: bool = True,
    ) -> None: ...
```

**Constructor and validation contract:**
- `df1` and `df2` must be `pyspark.sql.DataFrame` objects, or Spark Connect DataFrames on Spark versions that provide `pyspark.sql.connect.dataframe.DataFrame`. Invalid inputs raise `TypeError` with the exact message pattern: `"df1 must be a pyspark.sql.DataFrame or pyspark.sql.connect.dataframe.DataFrame (Spark 3.4.0 and above)"`; the same text is used with `df2` for the second input.
- `join_columns` accepts a scalar `str`, `int`, or `float`, which becomes a one-item list of strings. Iterable join-column values are stringified element-by-element. With `cast_column_names_lower=True`, both the stored `join_columns` and all stored Spark DataFrame column names are lowercased; with `False`, their case is preserved.
- Missing join columns raise `ValueError(f"{index} must have all columns from join_columns: {missing_cols}")`, where `index` is `df1` or `df2` and `missing_cols` is the missing-column set.
- Duplicate column names raise `ValueError("df1 must have unique column names")` or `ValueError("df2 must have unique column names")`.
- `abs_tol` and `rel_tol` accept either a scalar or a per-column dictionary with an optional `"default"` key. Tolerance dictionary keys are normalized through the shared tolerance helper using lowercase mode when `cast_column_names_lower=True` and preserve mode when `False`.

**Comparison state and column helpers:**
- `df1_unq_rows`, `df2_unq_rows`, and `intersect_rows` are Spark DataFrames populated during construction. Intersect rows contain the joined values plus generated `<column>_match` boolean columns for shared non-key comparison columns.
- `df1_unq_columns() -> OrderedSet[str]`, `df2_unq_columns() -> OrderedSet[str]`, and `intersect_columns() -> OrderedSet[str]` return ordered set-like values. The order is based on `df1` column order for unique/intersection results from `df1`, and on `df2` order for `df2_unq_columns()`.
- Duplicate join-key groups are matched one-to-one within each key group so overlap counts, subset results, and mismatch extracts remain stable. Null join-key values are matched null-safely.

**`column_stats` schema:**
`column_stats` is a list with one dictionary for each shared logical column, including join columns. Each entry contains exactly these report-used keys: `column`, `match_column`, `match_cnt`, `unequal_cnt`, `dtype1`, `dtype2`, `all_match`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`. For join columns, `max_diff` is `0`, `null_diff` is `0`, and `match_cnt` is the intersecting row count. If the comparison contains only join columns, the join-column `unequal_cnt` is based on unique rows from both sides as well as intersecting rows.

**Match predicates:**
- `all_columns_match() -> bool`: true only when neither side has unique columns.
- `all_rows_overlap() -> bool`: true only when `df1_unq_rows.count() == df2_unq_rows.count() == 0`.
- `count_matching_rows() -> int`: counts intersecting rows whose non-key `*_match` columns are all true. If there are no non-key comparison columns, it returns `intersect_rows.count()`.
- `intersect_rows_match() -> bool`: false when there are no intersecting rows; otherwise true when every intersecting row is counted as matching.
- `matches(ignore_extra_columns: bool = False) -> bool`: requires full row overlap, intersect-row equality, and matching column sets unless `ignore_extra_columns=True`.
- `subset() -> bool`: true when dataframe 2 is contained in dataframe 1: no columns unique to `df2`, no rows unique to `df2`, and all intersecting rows match.

**Mismatch extraction:**
```python
def sample_mismatch(
    self, column: str, sample_count: int = 10, for_display: bool = False
) -> pyspark.sql.DataFrame: ...
```
For a non-key comparison column, returns up to `sample_count` mismatching intersect rows with columns `join_columns + [f"{column}_{df1_name}", f"{column}_{df2_name}"]`. `sample_count` is capped by the number of mismatches. With `for_display=True`, the two value columns are renamed to `"<column> (<df1_name>)"` and `"<column> (<df2_name>)"`. In join-column-only comparisons, it samples the union of unique key values and returns a single-column Spark DataFrame named with the raw `column`.

```python
def all_mismatch(self, ignore_matching_cols: bool = False) -> pyspark.sql.DataFrame: ...
```
For normal comparisons, returns intersecting rows with at least one false `*_match` value, using raw join-column names plus paired suffixed value columns. With `ignore_matching_cols=True`, paired value columns are omitted only when that entire compared column has zero mismatches across the intersection. In join-column-only comparisons, or when no match columns remain, it returns the union of unique-row key values with raw join-column names.

**Reporting:**
```python
def report(
    self,
    sample_count: int = 10,
    column_count: int = 10,
    html_file: str | None = None,
    template_path: str | None = None,
) -> str: ...
```
Renders a Jinja report using `template_path` or `"report_template.j2"`. Missing templates raise `FileNotFoundError` from the shared render layer. If `html_file` is supplied, `save_html_report(rendered_report, html_file)` is called and the rendered string is still returned. The template context includes `column_summary`, `row_summary`, `column_comparison`, `mismatch_stats`, `df1_unique_rows`, `df2_unique_rows`, top-level `df1_name`, `df2_name`, `df1_shape`, `df2_shape`, and `column_count`. `row_summary` includes `match_columns`, `abs_tol`, `rel_tol`, `common_rows`, `df1_unique`, `df2_unique`, `unequal_rows`, `equal_rows`, `df1_name`, `df2_name`, and `has_duplicates` as `"Yes"` or `"No"`. Unique-row blocks contain `has_rows`, `rows`, and `columns`. When mismatches exist, `mismatch_stats` contains `has_mismatches`, `stats`, `df1_name`, `df2_name`, `samples`, and `has_samples`; each `stats` entry includes `column`, `dtype1`, `dtype2`, `unequal_cnt`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`.

### Component: Spark column comparison primitive

**Import Path:** `from datacompy.spark.sql import columns_equal`

#### Function: `datacompy.spark.sql.columns_equal`

**Signature:**
```python
def columns_equal(
    dataframe: pyspark.sql.DataFrame,
    col_1: str,
    col_2: str,
    rel_tol: float = 0,
    abs_tol: float = 0,
    ignore_spaces: bool = False,
    ignore_case: bool = False,
) -> pyspark.sql.Column: ...
```

Builds a boolean Spark `Column` expression; it does not return a DataFrame. Comparable pairs are same-type columns, numeric-vs-numeric columns, and string/date or string/timestamp pairs in either argument order. Non-comparable dtype pairs return a literal false expression for every row.

Behavior contracts:
- Numeric and decimal-compatible columns use `abs(col_1 - col_2) <= abs_tol + rel_tol * abs(col_2)`, with Spark null-safe equality also accepted.
- Two nulls/NaNs compare true. Null/non-null and non-null/NaN compare false even when the tolerance expression might otherwise pass. Spark numeric semantics govern infinities.
- Non-numeric comparable columns use Spark null-safe equality. `ignore_spaces=True` trims both sides; `ignore_case=True` uppercases both sides; both options may be combined.
- String/date and string/timestamp comparisons can match in either direction when Spark can coerce the string value to the temporal value. Invalid or nonmatching date strings produce false for the affected rows rather than forcing the whole expression to false.
- Array columns of the same Spark array type are compared through the same null-safe Spark equality semantics, including null arrays, element order, and shape differences.

The package root `datacompy.columns_equal` is the pandas helper, not this Spark SQL function; use the backend module import above for Spark expressions.

### Component: Related Spark row-order helpers

The row-order helpers in `datacompy.spark.helper` prepare Spark DataFrames for cases with no natural key and then delegate to `SparkSQLCompare`. They are public utility imports but are supporting workflows for this backend.

**Import Path:** `from datacompy.spark.helper import compare_by_row, handle_numeric_strings, sort_rows, sort_columns, format_numeric_fields`

```python
def compare_by_row(
    spark_session: pyspark.sql.SparkSession,
    base_dataframe: pyspark.sql.DataFrame,
    compare_dataframe: pyspark.sql.DataFrame,
    string2double_cols: list[str] | None,
    abs_tol: float = 0,
    rel_tol: float = 0,
    df1_name: str = "df1",
    df2_name: str = "df2",
    ignore_spaces: bool = False,
    ignore_case: bool = False,
    cast_column_names_lower: bool = True,
) -> SparkSQLCompare: ...
```
`compare_by_row` optionally casts `string2double_cols`, sorts both inputs by row content, adds a synthetic `row` column, and returns a `SparkSQLCompare` using `join_columns=["row"]`. Despite the annotation allowing `None`, callers should pass a list-like value such as `[]`; the implementation expects `len(string2double_cols)` to be valid.

`handle_numeric_strings(df, field_list) -> pyspark.sql.DataFrame` casts each named field to Spark `DoubleType` and returns a new DataFrame. `sort_rows(base_df, compare_df) -> tuple[pyspark.sql.DataFrame, pyspark.sql.DataFrame]` requires every base column to be present in the compare DataFrame, raises `Exception("<column> is present in base_df but does not exist in compare_df")` when one is missing, warns with the exact message `"WARNING: There are columns present in Compare df that do not exist in Base df. The Base df columns will be used for row-wise sorting and may produce unanticipated report output if the extra fields are not null."` when compare has extras, orders both frames by `base_df.columns`, and adds one-based integer `row` values. `sort_columns(base_df, compare_df) -> tuple[pyspark.sql.DataFrame, pyspark.sql.DataFrame]` raises the same missing-column exception and orders both frames by the base column set; no stable left-to-right ordering beyond that set should be assumed. `format_numeric_fields(df) -> pyspark.sql.DataFrame` converts Spark numeric dtypes `tinyint`, `smallint`, `int`, `bigint`, `float`, `double`, and `decimal` to strings formatted with five decimal places, leaving other columns unchanged.

## Snowflake Snowpark comparison backend

`datacompy.snowflake` provides the Snowflake Snowpark backend for comparing warehouse-backed datasets. It accepts Snowpark `DataFrame` objects or fully qualified Snowflake table names, normalizes identifiers to Snowflake-style uppercase names, aligns rows with null-safe join semantics, computes warehouse-side comparison statistics, and renders the same report structure used by other DataComPy backends.

### Component: Main Snowflake comparator

**Import Path:** `from datacompy.snowflake import SnowflakeCompare`; also re-exported as `from datacompy import SnowflakeCompare`. Public examples may also use `import datacompy.snowflake as sp` followed by `sp.SnowflakeCompare(...)`.

#### Class: `datacompy.snowflake.SnowflakeCompare`

**Signature:**
```python
class SnowflakeCompare(BaseCompare):
    def __init__(
        self,
        session: snowflake.snowpark.Session,
        df1: str | snowflake.snowpark.DataFrame,
        df2: str | snowflake.snowpark.DataFrame,
        join_columns: list[str] | str | None,
        abs_tol: float | dict[str, float] = 0,
        rel_tol: float | dict[str, float] = 0,
        df1_name: str | None = None,
        df2_name: str | None = None,
        ignore_spaces: bool = False,
    ) -> None: ...
```

**Construction and validation:**
- `join_columns` is required. `None` raises `ValueError("join_columns cannot be None")`; an empty value raises `ValueError("join_columns is empty")`. A single string/int/float is converted to a one-item list. All join-column names are converted to `str`, stripped of literal double quotes, and uppercased.
- Snowpark dataframe column names are similarly normalized by removing literal double quotes and uppercasing. This makes ordinary lowercase, uppercase, and quoted-lowercase Snowflake identifiers compare through uppercase names.
- `df1` and `df2` may be Snowpark `DataFrame` objects or table-name strings. Table-name strings must contain exactly three dot-separated parts (`db.schema.table`); otherwise construction raises `ValueError(f"{name} is not a valid table name. Be sure to include the target db and schema.")`. A syntactically valid but nonexistent table should surface Snowpark's own SQL exception when accessed.
- Non-Snowpark, non-string inputs raise `TypeError(f"{df_name} must be a valid sp.Dataframe")`, where default dataframe names are `DF1` and `DF2`.
- Missing join columns raise `ValueError(f"{df_name} must have all columns from join_columns")`; duplicate normalized column names raise `ValueError(f"{df_name} must have unique column names")`.
- Default names are `DF1` and `DF2` for dataframe inputs. Table-name inputs default to the uppercased fully qualified name joined with double underscores, e.g. `DB__SCHEMA__TABLE`. Explicit `df1_name` and `df2_name` are uppercased.
- `abs_tol` and `rel_tol` use the shared tolerance normalization with uppercase key handling: scalar values apply to all columns; dict keys are uppercased and may include `"default"` for unspecified columns.

**Important attributes after construction:**
- `df1`, `df2`: validated Snowpark dataframes with normalized column names.
- `join_columns`: uppercased list of join columns.
- `df1_name`, `df2_name`: uppercased report/suffix labels.
- `df1_unq_rows`, `df2_unq_rows`: Snowpark dataframes for rows present only on one side.
- `intersect_rows`: Snowpark dataframe for joined rows present on both sides, including suffixed value columns and `*_MATCH` boolean columns for compared non-key fields.
- `column_stats`: list of dictionaries with keys `column`, `match_column`, `match_cnt`, `unequal_cnt`, `dtype1`, `dtype2`, `all_match`, `max_diff`, `null_diff`, `rel_tol`, and `abs_tol`.

**Column-set methods:**
```python
def df1_unq_columns(self) -> OrderedSet[str]: ...
def df2_unq_columns(self) -> OrderedSet[str]: ...
def intersect_columns(self) -> OrderedSet[str]: ...
```
These return ordered set-like collections. Ordering follows the left dataframe for `df1_unq_columns()` and `intersect_columns()`, and the right dataframe for `df2_unq_columns()`.

**Match decision methods:**
```python
def all_columns_match(self) -> bool: ...
def all_rows_overlap(self) -> bool: ...
def count_matching_rows(self) -> int: ...
def intersect_rows_match(self) -> bool: ...
def matches(self, ignore_extra_columns: bool = False) -> bool: ...
def subset(self) -> bool: ...
```
- `all_columns_match()` is true only when neither dataframe has unique columns.
- `all_rows_overlap()` is true only when both unique-row dataframes are empty.
- `count_matching_rows()` counts intersecting rows where every non-join `*_MATCH` column is true; when there are only join columns, it returns the intersecting row count.
- `intersect_rows_match()` returns `False` for an empty intersection; otherwise it requires all intersecting rows to match.
- `matches(ignore_extra_columns=False)` requires row overlap and intersect-row equality, and also requires column equality unless `ignore_extra_columns=True`.
- `subset()` means dataframe 2 is contained in dataframe 1: no columns unique to df2, no rows unique to df2, and matching intersecting rows.

**Mismatch and report methods:**
```python
def sample_mismatch(
    self, column: str, sample_count: int = 10, for_display: bool = False
) -> snowflake.snowpark.DataFrame | None: ...

def all_mismatch(
    self, ignore_matching_cols: bool = False
) -> snowflake.snowpark.DataFrame: ...

def report(
    self,
    sample_count: int = 10,
    column_count: int = 10,
    html_file: str | None = None,
    template_path: str | None = None,
) -> str: ...
```
- `sample_mismatch()` uppercases the requested `column`. For a compared non-key column, it returns up to `sample_count` rows with join columns plus `<COLUMN>_<DF1_NAME>` and `<COLUMN>_<DF2_NAME>`. With `for_display=True`, value columns are renamed to `"<COLUMN> (<DF1_NAME>)"` and `"<COLUMN> (<DF2_NAME>)"`. If the non-key match column does not exist, it returns `None`. In join-column-only comparisons, it samples from unique-row join-key values and returns a single column named for the requested key.
- `all_mismatch()` returns all intersecting rows with any unequal compared column. By default it includes both suffixed versions of every compared column; with `ignore_matching_cols=True`, columns whose comparison is entirely equal are omitted. In join-only cases, or when no match columns are selected, it returns unique-row join-key values from both sides.
- `report()` renders through the shared Jinja report layer, using `report_template.j2` unless `template_path` is supplied. Missing templates propagate `FileNotFoundError`/template resolution errors. If `html_file` is provided, `save_html_report(rendered_report, html_file)` is called and the rendered report string is still returned. The template context includes `column_summary`, `row_summary`, `column_comparison`, `mismatch_stats`, `df1_unique_rows`, `df2_unique_rows`, `df1_name`, `df2_name`, `df1_shape`, `df2_shape`, and `column_count`.

### Component: Snowflake column-comparison helpers

**Import Path:** `from datacompy.snowflake import columns_equal, calculate_max_diff`

#### Function: `datacompy.snowflake.columns_equal`

**Signature:**
```python
def columns_equal(
    dataframe: snowflake.snowpark.DataFrame,
    col_1: str,
    col_2: str,
    col_match: str,
    rel_tol: float = 0,
    abs_tol: float = 0,
    ignore_spaces: bool = False,
) -> snowflake.snowpark.DataFrame: ...
```

Adds/overwrites `col_match` on `dataframe` and returns the resulting Snowpark dataframe. The added column contains booleans: two nulls compare true; null vs non-null compares false. Numeric Snowpark types compare using null-safe equality or `abs(col_1 - col_2) <= abs_tol + rel_tol * abs(col_2)`. Non-numeric comparable columns use null-safe equality, with string trimming when `ignore_spaces=True`. Comparable type pairs include identical types, numeric/numeric pairs, and string/date or string/timestamp pairs in either order. Non-comparable type pairs produce `False` in the match column.

#### Function: `datacompy.snowflake.calculate_max_diff`

**Signature:**
```python
def calculate_max_diff(
    dataframe: snowflake.snowpark.DataFrame, col_1: str, col_2: str
) -> Any: ...
```

Computes the maximum absolute difference after casting both columns to floats and excluding null differences. The direct return is the asynchronous Snowpark collection result used by callers as `.result()[0][0]`; representative results include `0` for identical numeric data, numeric maxima such as `0.2` or `0.1`, and `np.inf` when the maximum difference is infinite.

### Component: Snowflake duplicate-row and temporary-column helpers

**Import Path:** `from datacompy.snowflake import _generate_id_within_group, temp_column_name`

#### Function: `datacompy.snowflake._generate_id_within_group`

**Signature:**
```python
def _generate_id_within_group(
    dataframe: snowflake.snowpark.DataFrame,
    join_columns: list[str],
    order_column_name: str,
) -> snowflake.snowpark.DataFrame: ...
```

Although underscored, this helper is part of the tested Snowflake module surface. It requires the input dataframe to contain an internal `__INDEX`/`__index` column and returns a Snowpark dataframe with only that index column and `order_column_name`. The generated order values are zero-based row numbers within each join-key group, ordered by the index column. Null join values group together; if null handling is needed and the literal sentinel `DATACOMPY_NULL` appears in a string join column, it raises `ValueError("DATACOMPY_NULL was found in your join columns")`.

#### Function: `datacompy.snowflake.temp_column_name`

**Signature:**
```python
def temp_column_name(*dataframes) -> str: ...
```

Returns the first uppercase temporary Snowflake column name not present in any provided dataframe's `.columns`: `_TEMP_0`, `_TEMP_1`, `_TEMP_2`, and so on. This is intentionally distinct from the lowercase shared/base helper naming used by in-memory backends.

## Fugue distributed comparison

`datacompy.fugue` exposes backend-agnostic comparison helpers for Fugue `AnyDataFrame` inputs such as pandas, Spark, Polars, DuckDB, and mixed-backend pairs. These helpers answer the same comparison questions as the pandas `Compare` backend, using pandas `Compare` directly for eligible local pandas inputs and otherwise comparing Fugue partitions with pandas comparison semantics before aggregating the results.

### Component: Public API and import forms

All public Fugue helpers are available both from the package root and from the owner module. The package-root form is the required public convenience form used by examples and tests; the module form is also supported.

#### Function: `unq_columns`

**Import Path:** `from datacompy import unq_columns` (primary); `from datacompy.fugue import unq_columns`

**Signature:**
```python
def unq_columns(df1: AnyDataFrame, df2: AnyDataFrame) -> OrderedSet[str]: ...
```

Returns the ordered set of column names present in `df1` but not in `df2`. Column names are obtained through Fugue, so this works across supported dataframe backends. The return value is an `ordered_set.OrderedSet` and preserves the order from `df1`.

#### Function: `intersect_columns`

**Import Path:** `from datacompy import intersect_columns` (primary); `from datacompy.fugue import intersect_columns`

**Signature:**
```python
def intersect_columns(df1: AnyDataFrame, df2: AnyDataFrame) -> OrderedSet[str]: ...
```

Returns an `OrderedSet[str]` containing column names shared by both inputs, preserving the left-side/Fugue column order.

#### Function: `all_columns_match`

**Import Path:** `from datacompy import all_columns_match` (primary); `from datacompy.fugue import all_columns_match`

**Signature:**
```python
def all_columns_match(df1: AnyDataFrame, df2: AnyDataFrame) -> bool: ...
```

Returns `True` only when there are no columns unique to either side; otherwise returns `False`.

### Component: Match and overlap wrappers

The comparison wrappers accept `join_columns` as either a string or a list of strings. `abs_tol` and `rel_tol` are scalar tolerances and follow the pandas comparison rule `abs_tol + rel_tol * abs(df2_value)`. `ignore_spaces` strips whitespace from string columns, `ignore_case` compares strings case-insensitively, and `cast_column_names_lower=True` lowercases column names before distributed schema/join validation.

For `is_match`, `all_rows_overlap`, `count_matching_rows`, and `report`, the local pandas shortcut is used only when all of the following are true: both inputs are `pandas.DataFrame`, `parallelism is None`, and `fugue.api.get_current_parallelism() == 1`. In that case, the helper delegates to `datacompy.core.Compare` and returns the corresponding pandas-backend result. Otherwise the inputs are handled through Fugue and partition-level pandas `Compare` objects; any requested column-name lowercasing is applied before partition comparison, and the per-partition `Compare` runs with case-preserving column names.

In distributed mode, missing join columns are not converted to pandas-style `ValueError`s. If the requested join columns are absent after optional lowercasing, the public wrapper propagates an `AssertionError` whose message contains the normalized join-column list and the Fugue schema, e.g. `['a'] not found in ...`.

#### Function: `is_match`

**Import Path:** `from datacompy import is_match` (primary); `from datacompy.fugue import is_match`

**Signature:**
```python
def is_match(
    df1: AnyDataFrame,
    df2: AnyDataFrame,
    join_columns: str | List[str],
    abs_tol: float = 0,
    rel_tol: float = 0,
    df1_name: str = "df1",
    df2_name: str = "df2",
    ignore_spaces: bool = False,
    ignore_case: bool = False,
    cast_column_names_lower: bool = True,
    parallelism: int | None = None,
    strict_schema: bool = False,
) -> bool: ...
```

Returns whether the datasets fully match on the joined rows and compared columns. On the distributed path, each partition result is reduced with Python `all(...)`, so an empty result list would follow normal `all([]) == True` semantics. If `strict_schema=True` on the distributed path, Fugue schemas must be exactly equal as Fugue defines schema equality, including names, order, and types; a strict schema mismatch returns `False`.

#### Function: `all_rows_overlap`

**Import Path:** `from datacompy import all_rows_overlap` (primary); `from datacompy.fugue import all_rows_overlap`

**Signature:**
```python
def all_rows_overlap(
    df1: AnyDataFrame,
    df2: AnyDataFrame,
    join_columns: str | List[str],
    abs_tol: float = 0,
    rel_tol: float = 0,
    df1_name: str = "df1",
    df2_name: str = "df2",
    ignore_spaces: bool = False,
    ignore_case: bool = False,
    cast_column_names_lower: bool = True,
    parallelism: int | None = None,
    strict_schema: bool = False,
) -> bool: ...
```

Returns whether all joined rows overlap on both sides, using the same local-shortcut, distributed join-column assertion, and strict-schema behavior as `is_match`. Distributed partition booleans are reduced with `all(...)`; a strict Fugue schema mismatch returns `False`.

#### Function: `count_matching_rows`

**Import Path:** `from datacompy import count_matching_rows` (primary); `from datacompy.fugue import count_matching_rows`

**Signature:**
```python
def count_matching_rows(
    df1: AnyDataFrame,
    df2: AnyDataFrame,
    join_columns: str | List[str],
    abs_tol: float = 0,
    rel_tol: float = 0,
    df1_name: str = "df1",
    df2_name: str = "df2",
    ignore_spaces: bool = False,
    ignore_case: bool = False,
    cast_column_names_lower: bool = True,
    parallelism: int | None = None,
    strict_schema: bool = False,
) -> int: ...
```

Returns the total number of matching rows across overlapping fields. Distributed partition counts are combined with Python `sum(...)`. For compatibility, if `strict_schema=True` on the distributed path and Fugue schemas differ exactly, this function returns `False` rather than `0`, despite its nominal integer return type.

### Component: Distributed report generation

#### Function: `report`

**Import Path:** `from datacompy import report` (primary); `from datacompy.fugue import report`

**Signature:**
```python
def report(
    df1: AnyDataFrame,
    df2: AnyDataFrame,
    join_columns: str | List[str],
    abs_tol: float = 0,
    rel_tol: float = 0,
    df1_name: str = "df1",
    df2_name: str = "df2",
    ignore_spaces: bool = False,
    ignore_case: bool = False,
    cast_column_names_lower: bool = True,
    sample_count: int = 10,
    column_count: int = 10,
    html_file: str | None = None,
    parallelism: int | None = None,
) -> str: ...
```

Builds a human-readable comparison report. A string `join_columns` value is normalized to a one-element list before report assembly. This public function has no `strict_schema` parameter; distributed reports always use non-strict schema comparison.

For local pandas under the shortcut conditions, `report()` delegates to `Compare.report(sample_count=sample_count, column_count=column_count, html_file=html_file)`. In distributed mode, partition-level comparison summaries are aggregated into the same shared report-template context used by other backends, including column summary, row summary, column comparison, mismatch statistics, and unique-row samples. For equivalent data, the rendered output is intended to be compatible with `Compare.report()` output, subject to the same sample-count and column-count controls. If `html_file` is provided, the text report is rendered first and then saved through the shared HTML-report helper.

### Component: Distributed execution behavior

The non-local Fugue path converts inputs to Fugue dataframes, optionally lowercases column names, validates join-column presence, partitions data by join-key hash, compares corresponding pandas partitions with the pandas `Compare` semantics documented for the core backend, and aggregates booleans, counts, column statistics, mismatch samples, and report rows. This means Fugue comparisons inherit pandas `Compare` behavior for tolerance handling, string normalization after partitioning, duplicate-key handling, row/value match decisions, and report field shapes while allowing the original inputs to come from different Fugue-supported dataframe systems.

## Spark row-order helper workflows

`datacompy.spark.helper` contains Spark-only helpers for comparisons where row position, rather than a natural business key, is the intended alignment. The helpers prepare PySpark DataFrames by optionally casting selected numeric-string columns, assigning a synthetic `row` key, and then delegating all comparison semantics to `datacompy.spark.sql.SparkSQLCompare`.

### Component: Spark helper module dependency behavior

`datacompy.spark.helper` is part of DataComPy’s optional Spark support. Its public helper functions are imported from `datacompy.spark.helper`; they are not re-exported from the package root or from `datacompy.spark`. If PySpark cannot be imported, the module logs this warning rather than making the import itself the documented public failure point:

`Please note that you are missing the optional dependency: spark. If you need to use this functionality it must be installed.`

### Component: Row-order comparison entry point

**Import Path:** `from datacompy.spark.helper import compare_by_row`

#### Function: `compare_by_row`

**Signature:**
```python
def compare_by_row(
    spark_session: pyspark.sql.SparkSession,
    base_dataframe: pyspark.sql.DataFrame,
    compare_dataframe: pyspark.sql.DataFrame,
    string2double_cols: list[str] | None,
    abs_tol: float = 0,
    rel_tol: float = 0,
    df1_name: str = "df1",
    df2_name: str = "df2",
    ignore_spaces: bool = False,
    ignore_case: bool = False,
    cast_column_names_lower: bool = True,
) -> SparkSQLCompare: ...
```

**Behavior:**
- Returns a `datacompy.spark.sql.SparkSQLCompare` instance configured with `join_columns=["row"]`; the synthetic join column is literally named `row` before downstream Spark comparator normalization.
- `string2double_cols` must be a sized/list-like value in the current public behavior. Pass `[]` to skip numeric-string casting. Although the annotation includes `None`, passing `None` is incompatible because the function evaluates its length before any null guard and therefore raises Python’s normal `TypeError` for `len(None)`.
- When `string2double_cols` is non-empty, both input DataFrames are first passed through `handle_numeric_strings` for those fields.
- Both DataFrames are then passed to `sort_rows`; the returned row-numbered DataFrames are provided to `SparkSQLCompare`.
- `abs_tol`, `rel_tol`, `df1_name`, `df2_name`, `ignore_spaces`, `ignore_case`, and `cast_column_names_lower` are forwarded to `SparkSQLCompare`. Tolerance handling, string normalization, reporting, mismatch extraction, and match decisions are therefore those of the normal Spark comparator, not separate helper-specific comparison rules.

### Component: Numeric-string casting

**Import Path:** `from datacompy.spark.helper import handle_numeric_strings`

#### Function: `handle_numeric_strings`

**Signature:**
```python
def handle_numeric_strings(
    df: pyspark.sql.DataFrame,
    field_list: list[str],
) -> pyspark.sql.DataFrame: ...
```

**Behavior:**
- Returns a new Spark DataFrame in which each column named in `field_list` is cast to Spark `DoubleType`.
- Columns not named in `field_list` are left unchanged.
- The input DataFrame is not mutated in place; callers must use the returned DataFrame.
- For example, a string value such as `"22"` in a selected column is represented as numeric `22.0` in the returned frame.

### Component: Row and column sorting helpers

**Import Path:** `from datacompy.spark.helper import sort_rows`

#### Function: `sort_rows`

**Signature:**
```python
def sort_rows(
    base_df: pyspark.sql.DataFrame,
    compare_df: pyspark.sql.DataFrame,
) -> tuple[pyspark.sql.DataFrame, pyspark.sql.DataFrame]: ...
```

**Behavior:**
- Validates that every column in `base_df.columns` also exists in `compare_df.columns`.
- If a base column is missing from `compare_df`, raises `Exception` with the exact message `"{x} is present in base_df but does not exist in compare_df"`, where `{x}` is the missing base column name.
- If `compare_df` has columns not present in `base_df`, the function still succeeds and logs exactly:
  `WARNING: There are columns present in Compare df that do not exist in Base df. The Base df columns will be used for row-wise sorting and may produce unanticipated report output if the extra fields are not null.`
- Returns `(sorted_base_df, sorted_compare_df)`. Each output contains its original columns plus a 1-based integer `row` column.
- The row numbers for both outputs are assigned by ordering on the base dataframe’s column names. Compare-only extra columns are ignored for row-ordering, and `compare_df` is not independently ordered by its own schema order.
- Ordering for ties where all base sort-key values are equal is not specified.

**Import Path:** `from datacompy.spark.helper import sort_columns`

#### Function: `sort_columns`

**Signature:**
```python
def sort_columns(
    base_df: pyspark.sql.DataFrame,
    compare_df: pyspark.sql.DataFrame,
) -> tuple[pyspark.sql.DataFrame, pyspark.sql.DataFrame]: ...
```

**Behavior:**
- Uses all columns from `base_df` as the validation and ordering basis; this is not a silent intersection of the two schemas.
- If any base column is absent from `compare_df`, raises `Exception` with the exact message `"{x} is present in base_df but does not exist in compare_df"`.
- Returns `(base_df_sorted, compare_df_sorted)` after ordering both frames by the set of base columns. The sort-key order should not be documented or relied on as left-to-right schema order.
- Compare-only extra columns are not part of the missing-column validation failure condition.

### Component: Stable numeric display formatting

**Import Path:** `from datacompy.spark.helper import format_numeric_fields`

#### Function: `format_numeric_fields`

**Signature:**
```python
def format_numeric_fields(df: pyspark.sql.DataFrame) -> pyspark.sql.DataFrame: ...
```

**Behavior:**
- Returns a new Spark DataFrame in which numeric columns are formatted as strings with exactly 5 decimal places.
- Numeric columns are identified from `df.dtypes` by this fixed set of dtype-name strings: `"tinyint"`, `"smallint"`, `"int"`, `"bigint"`, `"float"`, `"double"`, and `"decimal"`.
- Non-numeric columns are returned unchanged and in the same output selection.
- The input DataFrame is not mutated in place; callers must use the returned DataFrame.
- Example observable formatting: integer `22` becomes the string `"22.00000"`.

### Component: Relationship to `SparkSQLCompare`

The row-order helpers only prepare inputs for the special case where a generated row number is the join key. Once `compare_by_row` has created the `row` column and instantiated `SparkSQLCompare`, all subsequent behavior—column equality, tolerance evaluation, `matches()`, `subset()`, mismatch samples, and reports—comes from the main Spark SQL comparison backend. For normal keyed Spark comparisons, use `SparkSQLCompare` directly with explicit `join_columns`.

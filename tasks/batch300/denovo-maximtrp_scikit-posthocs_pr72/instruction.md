Implement the Python repository from scratch in `/workspace/scikit-posthocs` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`scikit-posthocs` is a Python library for post hoc statistical analysis: it helps users move from a significant omnibus result to the pairwise comparisons and follow-up summaries needed to identify which groups differ. The package is aimed at ANOVA-style, rank-based, and blocked-design workflows, and is designed to fit naturally into the scientific Python stack through NumPy arrays and pandas DataFrames rather than through a standalone application or service.

The main interface is a Python API exposed from the top-level `scikit_posthocs` package. Users typically supply one-factor or block-design data, run a post hoc procedure appropriate to the study design, and receive a pandas DataFrame of pairwise p-values or related test results. The library also includes supporting tools for omnibus rank-based tests, global p-value combination, outlier detection, and visualization of comparison results.

Major workflows in the repository include:
- **Post hoc multiple comparisons** for parametric and nonparametric designs, including one-factor and repeated-measures or block-design analyses.
- **Data normalization for statistical workflows**, accepting lists, NumPy arrays, wide tables, and melted DataFrames and converting them into internal pandas-based representations.
- **Result summarization and plotting**, including significance tables, significance heatmaps, and critical difference diagrams for rank-based model or group comparisons.
- **Related statistical utilities**, such as omnibus tests that precede post hoc analysis, combined p-value tests, and univariate outlier detection methods.

In practice, `scikit-posthocs` serves as a focused extension to SciPy, statsmodels, and pandas for researchers and analysts who need a broad catalog of pairwise multiple-comparison procedures in Python.

## Flexible data ingestion

`scikit-posthocs` accepts grouped one-factor data and block-design data in several Python, NumPy, and pandas layouts, then converts them to pandas structures used by the statistical APIs. The two normalization helpers have hidden-style names but are compatibility-visible: they are re-exported from the package root and are also available as attributes of `scikit_posthocs._posthocs`.

### Component: One-factor input normalization

#### Helper: `__convert_to_df`

**Import Path**: primary public access is `import scikit_posthocs as sp` then `sp.__convert_to_df(...)`; module access is `import scikit_posthocs._posthocs as sp` then `sp.__convert_to_df(...)`.

**Signature:**
```python
def __convert_to_df(
    a: Union[list, np.ndarray, pandas.DataFrame],
    val_col: str = 'vals',
    group_col: str = 'groups',
    val_id: int = None,
    group_id: int = None,
) -> Tuple[pandas.DataFrame, str, str]
```

**Parameters and return:**
- `a` may be a `pandas.DataFrame`, a Python list of group samples, or a two-dimensional `numpy.ndarray`.
- `val_col` and `group_col` name the value and group columns. If either is falsy, it is replaced with the default `'vals'` or `'groups'`.
- `val_id` and `group_id` are integer column identifiers for long-form ndarray input.
- Returns `(df, value_column_name, group_column_name)`. The returned DataFrame is a new object; caller input is not mutated.

**Behavior contract:**
- For `DataFrame` input, the helper returns a copy with the caller’s original column names preserved. The effective `val_col` and `group_col` must exist in `a.columns`; otherwise it raises exactly `ValueError('Specify correct column names using `group_col` and `val_col` args')`.
- For Python lists, and for ndarrays whose shape contains no dimension of length `2`, input is treated as grouped samples. The outer sequence defines groups in order, values are flattened, and synthetic group labels are 1-based integers `1, 2, 3, ...`. The usual column order in this branch is `[val_col, group_col]`.
- For ndarray input whose shape contains a dimension of length `2`, input is treated as an already-melted two-column layout. A two-row layout such as shape `(2, n)` is transposed during inference so the effective table has two columns.
- In this repository version, explicit ndarray selectors bypass inference only when both `val_id` and `group_id` are provided and truthy. Selectors containing `0`, or only one selector, still trigger inference.
- Inference compares the number of unique values in the two effective columns: the column with more unique values is the value column and the other is the group column. If the counts are equal, it raises exactly `ValueError('Cannot infer input format.\nPlease specify `val_id` and `group_id` args')`.
- For long-form ndarray input, physical DataFrame column order follows the selected or inferred source-column order after sorting those source indices; therefore a result may be ordered `[group_col, val_col]` when the group column is physically before the value column. Consumers should use the returned column-name strings rather than assuming a fixed column order.

One-factor post hoc and omnibus APIs pass their `val_col`/`group_col` arguments through this helper. For DataFrame input, those public APIs therefore require the named value and group columns unless the DataFrame already uses the defaults `'vals'` and `'groups'`.

### Component: Block-design and repeated-measures normalization

#### Helper: `__convert_to_block_df`

**Import Path**: primary public access is `import scikit_posthocs as sp` then `sp.__convert_to_block_df(...)`; module access is `import scikit_posthocs._posthocs as sp` then `sp.__convert_to_block_df(...)`.

**Signature:**
```python
def __convert_to_block_df(
    a,
    y_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    melted: bool = False,
) -> Tuple[pandas.DataFrame, str, str, str]
```

**Parameters and return:**
- `a` may be a wide block-by-group matrix-like object, a wide `DataFrame`, or an already melted table.
- When `melted=False`, rows are blocks and columns are groups/treatments; no selectors are needed.
- When `melted=True`, `y_col`, `group_col`, and `block_col` are required. For melted DataFrames they are normally column names; for melted arrays they are integer column selectors after the array is wrapped in a DataFrame with integer columns.
- Returns `(df, 'y', 'groups', 'blocks')`. These canonical column-name strings are returned regardless of the source names. The returned DataFrame is new and does not mutate the input.

**Behavior contract:**
- If `melted=True` and any of `block_col`, `group_col`, or `y_col` is `None`, the helper raises exactly `ValueError('`block_col`, `group_col`, `y_col` should be explicitly specified if using melted data')`.
- With `melted=False`, wide DataFrame input is copied, its index becomes canonical block labels, its columns become canonical group labels, and it is reshaped to long form. Non-DataFrame matrix input is first wrapped in a new DataFrame with integer row and column labels, then reshaped in the same way. The resulting physical column order for these wide branches is `['blocks', 'groups', 'y']`.
- With `melted=True` and DataFrame input, the helper constructs a three-column canonical table from the selected source columns. The physical column order in this branch is `['groups', 'blocks', 'y']`.
- With `melted=True` and non-DataFrame input, the helper wraps the data in a DataFrame and renames the selected integer columns to `'groups'`, `'blocks'`, and `'y'`. Physical order follows the original array column order after renaming; with the common selectors `block_col=0`, `group_col=1`, `y_col=2`, the order is `['blocks', 'groups', 'y']`.
- Because physical order differs by branch, callers and public procedures should use the returned canonical names rather than relying on DataFrame column position.

Block-design post hoc functions and Durbin-style omnibus workflows rely on this helper returning the canonical names `'y'`, `'groups'`, and `'blocks'`. The public `test_durbin` entry point performs its own melted-data validation before calling the helper and uses a distinct observable error message without backticks: `ValueError('block_col, group_col, y_col should be explicitly specified if using melted data')`.

## Parametric pairwise comparisons

`scikit-posthocs` provides parametric post hoc procedures for independent one-factor designs: all-pairs t-test, Tukey, Scheffé, and Tamhane T2 workflows, plus Dunnett comparisons of treatments against a control. These APIs return labeled pandas objects so the result can be used directly in reporting and plotting workflows.

### Component: Public import forms and shared one-factor contract

All six functions must be available as attributes of `scikit_posthocs._posthocs` and as top-level package re-exports.

**Import Path (module access, canonical for tests):**
```python
import scikit_posthocs._posthocs as sp
# sp.posthoc_ttest(...), sp.posthoc_tukey_hsd(...), sp.posthoc_scheffe(...),
# sp.posthoc_tamhane(...), sp.posthoc_tukey(...), sp.posthoc_dunnett(...)
```

**Import Path (package module attribute):** `from scikit_posthocs import _posthocs`, then `_posthocs.<name>(...)`
**Import Path (top-level re-export):** `import scikit_posthocs as sp`, then `sp.<name>(...)`
Direct imports such as `from scikit_posthocs._posthocs import posthoc_ttest` are also compatible with the module layout.

For `scikit_posthocs._posthocs.posthoc_ttest`, `scikit_posthocs._posthocs.posthoc_scheffe`, `scikit_posthocs._posthocs.posthoc_tamhane`, `scikit_posthocs._posthocs.posthoc_tukey`, and `scikit_posthocs._posthocs.posthoc_dunnett`, input is normalized by the package’s one-factor conversion layer. Supported inputs are grouped list-like data, NumPy arrays, or long-form `pandas.DataFrame` objects. If `val_col` or `group_col` is omitted or falsy, the converter falls back to `'vals'` and `'groups'`, so a DataFrame with those default columns can work without explicit names. Wrong DataFrame column names raise exactly `ValueError('Specify correct column names using `group_col` and `val_col` args')`; ambiguous two-column NumPy inference raises exactly `ValueError('Cannot infer input format.\nPlease specify `val_id` and `group_id` args')`.

For square matrix returns, row and column labels are the discovered group labels from the normalized data. With `sort=False`, labels follow first encounter order; with `sort=True`, the data are sorted by the group column only before labels and group summaries are computed. All all-pairs matrices are symmetric and use `1` on the diagonal.

### Component: All-pairs parametric functions

#### Function: `scikit_posthocs._posthocs.posthoc_ttest`

**Import Path:** `import scikit_posthocs._posthocs as sp; sp.posthoc_ttest(...)` or `import scikit_posthocs as sp; sp.posthoc_ttest(...)`

```python
def posthoc_ttest(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    pool_sd: bool = False,
    equal_var: bool = True,
    p_adjust: str = None,
    sort: bool = False,
) -> DataFrame
```

Runs pairwise independent-samples t-tests for every pair of groups. When `pool_sd=False`, `equal_var` selects the standard equal-variance t-test (`True`) or Welch t-test (`False`). When `pool_sd=True`, one common standard deviation is used for all comparisons and `equal_var` has no effect. If `p_adjust` is provided, upper-triangle p-values are corrected with `statsmodels.sandbox.stats.multicomp.multipletests` and then mirrored to the lower triangle. Returns a symmetric `pandas.DataFrame` of p-values with diagonal `1`.

#### Function: `scikit_posthocs._posthocs.posthoc_tukey_hsd`

**Import Path:** `import scikit_posthocs._posthocs as sp; sp.posthoc_tukey_hsd(...)` or `import scikit_posthocs as sp; sp.posthoc_tukey_hsd(...)`

```python
def posthoc_tukey_hsd(
    x: Union[list, np.ndarray, Series],
    g: Union[list, np.ndarray, Series],
    alpha: float = 0.05,
) -> DataFrame
```

Wraps statsmodels Tukey HSD decisions and returns them as a square decision matrix. `x` and `g` are parallel 1D response and group-label sequences; `g` is not a column-name string, and this function does not accept `val_col`/`group_col` or use the shared one-factor converter. NaN handling is left to the underlying statsmodels routine.

The returned `DataFrame` contains integers: `1` for rejected/significant comparisons, `0` for non-significant comparisons, and `1` on the diagonal. Index and column labels are the Tukey result’s group labels converted to strings.

#### Function: `scikit_posthocs._posthocs.posthoc_scheffe`

**Import Path:** `import scikit_posthocs._posthocs as sp; sp.posthoc_scheffe(...)` or `import scikit_posthocs as sp; sp.posthoc_scheffe(...)`

```python
def posthoc_scheffe(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    sort: bool = False,
) -> DataFrame
```

Implements Scheffé’s all-pairs procedure for normally distributed groups with equal variances. It exposes no separate `p_adjust` argument because the Scheffé adjustment is part of the procedure. Returns a symmetric p-value `DataFrame` with group labels on both axes and diagonal `1`.

#### Function: `scikit_posthocs._posthocs.posthoc_tamhane`

**Import Path:** `import scikit_posthocs._posthocs as sp; sp.posthoc_tamhane(...)` or `import scikit_posthocs as sp; sp.posthoc_tamhane(...)`

```python
def posthoc_tamhane(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    welch: bool = True,
    sort: bool = False,
) -> DataFrame
```

Implements Tamhane’s T2 all-pairs test for unequal variances. With `welch=True`, degrees of freedom use Welch’s approximation. With `welch=False`, the non-Welch approximation is used; for each comparison whose sample-size or standard-error balance checks fail, the function prints exactly:

```text
Sample sizes or standard errors are not balanced. T2 test is recommended.
```

Pairwise p-values are adjusted internally with a Dunn–Šidák transformation using the number of groups as the exponent, clipped at `1`, then mirrored. Returns a symmetric p-value `DataFrame` with diagonal `1`.

#### Function: `scikit_posthocs._posthocs.posthoc_tukey`

**Import Path:** `import scikit_posthocs._posthocs as sp; sp.posthoc_tukey(...)` or `import scikit_posthocs as sp; sp.posthoc_tukey(...)`

```python
def posthoc_tukey(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    sort: bool = False,
) -> DataFrame
```

Performs Tukey’s all-pairs p-value procedure for one-factor layouts with normal residuals and equal variances. This function returns p-values, not binary decisions; use `posthoc_tukey_hsd` for a decision matrix. Returns a symmetric `DataFrame` with group labels on both axes and diagonal `1`.

### Component: Control-vs-treatment comparisons

#### Function: `scikit_posthocs._posthocs.posthoc_dunnett`

**Import Path:** `import scikit_posthocs._posthocs as sp; sp.posthoc_dunnett(...)` or `import scikit_posthocs as sp; sp.posthoc_dunnett(...)`

```python
def posthoc_dunnett(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    control: str = None,
    alternative: Literal['two-sided', 'less', 'greater'] = 'two-sided',
    sort: bool = False,
    to_matrix: bool = True,
) -> Union[Series, DataFrame]
```

Runs Dunnett’s test comparing every non-control group against `control`. `alternative` accepts `'two-sided'`, `'less'`, or `'greater'`. The function does not add custom validation for `control`; missing or unknown control labels propagate normal pandas lookup errors from grouping/index operations, and invalid alternatives propagate from SciPy. Values are grouped and NaNs are dropped within each group before the Dunnett calculation.

If `to_matrix=False`, returns a `pandas.Series` of p-values indexed by a two-level `MultiIndex` constructed as `[control] × treatment_labels`; level 0 therefore repeats the control label for every comparison. Treatment labels come from the grouped non-control data.

If `to_matrix=True`, returns a square `pandas.DataFrame` whose rows and columns are the group labels discovered in the normalized input after optional group-only sorting. Only control-vs-treatment cells are filled, symmetrically; treatment-vs-treatment cells remain `NaN`. The `[control, control]` cell is set to `1.0`. Because SciPy’s Dunnett calculation uses numerical integration, p-values may vary slightly across runs.

## Nonparametric factorial post hocs

`scikit-posthocs` provides one-factor, rank-based and distribution-free pairwise procedures for follow-up analysis after nonparametric omnibus tests. The functions in this section accept the package’s standard one-factor inputs and return square pandas p-value matrices for all observed group pairs.

### Component: Shared input, output, and public access contract

All functions below are defined on `scikit_posthocs._posthocs` and are also re-exported from the package root. Supported public access forms include:
- `import scikit_posthocs._posthocs as sp; sp.posthoc_conover(...)` and analogous `_posthocs` attribute calls;
- `from scikit_posthocs import _posthocs; _posthocs.posthoc_conover(...)` and analogous calls;
- `import scikit_posthocs as sp; sp.posthoc_conover(...)` or `from scikit_posthocs import posthoc_conover` for every listed function.

Shared behavior:
- `a` may be a list/array of grouped samples, a matrix-like rectangular array whose rows are groups, a 2-column NumPy long-form array when column roles can be inferred or selected, or a melted `pandas.DataFrame` with `val_col` and `group_col` naming the value and group columns.
- Returned values are `pandas.DataFrame` objects indexed and columned by the unique group labels after normalization and optional sorting. Labels follow first appearance in that normalized table; if `sort=True`, the table is sorted before labels are collected.
- Pairwise p-values are computed in the upper triangle, mirrored into the lower triangle, and the diagonal is forced to `1`.
- For APIs with `p_adjust`, correction is applied only to upper-triangular pairwise p-values through `statsmodels.sandbox.stats.multicomp.multipletests`, then mirrored. Supported method strings are the statsmodels method names used elsewhere in the package, including `bonferroni`, `sidak`, `holm-sidak`, `holm`, `simes-hochberg`, `hommel`, `fdr_bh`, `fdr_by`, `fdr_tsbh`, and `fdr_tsbky`.

Shared converter-raised errors:
- `ValueError('Specify correct column names using `group_col` and `val_col` args')` when a `DataFrame` lacks the requested columns.
- `ValueError('Cannot infer input format.\nPlease specify `val_id` and `group_id` args')` when a 2-column NumPy input cannot be inferred.

### Component: Rank-based all-pairs procedures for independent groups

#### Function: `scikit_posthocs._posthocs.posthoc_conover`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_conover` (also `scikit_posthocs.posthoc_conover`)

```python
def posthoc_conover(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    p_adjust: str = None,
    sort: bool = True,
) -> DataFrame
```
Conover’s post hoc test for mean rank sums with tie correction. With the default `sort=True`, rows are sorted by group and value before grouping, so output labels are sorted according to those columns. Optional `p_adjust` follows the shared upper-triangle correction rule.

#### Function: `scikit_posthocs._posthocs.posthoc_dunn`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_dunn` (also `scikit_posthocs.posthoc_dunn`)

```python
def posthoc_dunn(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    p_adjust: str = None,
    sort: bool = True,
) -> DataFrame
```
Dunn’s rank-sum multiple-comparison procedure using a normal approximation and tie correction. The default `sort=True` sorts by group and value before collecting labels and grouped values. Optional `p_adjust` follows the shared correction rule.

#### Function: `scikit_posthocs._posthocs.posthoc_nemenyi`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_nemenyi` (also `scikit_posthocs.posthoc_nemenyi`)

```python
def posthoc_nemenyi(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    dist: str = 'chi',
    sort: bool = True,
) -> DataFrame
```
Nemenyi’s all-pairs test for mean rank sums with tie correction. `dist='chi'` uses chi-squared tail probabilities; `dist='tukey'` uses the studentized range distribution. Other `dist` values are not validated in this repository version: off-diagonal entries remain at the matrix default `0` and the diagonal is still `1`. With the default `sort=True`, rows are sorted by group and value before analysis.

#### Function: `scikit_posthocs._posthocs.posthoc_dscf`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_dscf` (also `scikit_posthocs.posthoc_dscf`)

```python
def posthoc_dscf(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    sort: bool = False,
) -> DataFrame
```
Dwass-Steel-Critchlow-Fligner all-pairs comparison. It re-ranks observations within each pairwise subset and returns studentized-range p-values. There is no `p_adjust` parameter. Because `sort=False` by default, output label order follows the input’s discovered group order unless the caller requests sorting by group.

#### Function: `scikit_posthocs._posthocs.posthoc_vanwaerden`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_vanwaerden` (also `scikit_posthocs.posthoc_vanwaerden`)

```python
def posthoc_vanwaerden(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    sort: bool = False,
    p_adjust: str = None,
) -> DataFrame
```
Van der Waerden pairwise comparisons based on normal scores. No tie correction is applied. `sort=False` preserves discovered input group order; `sort=True` sorts by group before analysis. Optional `p_adjust` follows the shared upper-triangle correction rule.

#### Function: `scikit_posthocs._posthocs.posthoc_npm_test`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_npm_test` (also `scikit_posthocs.posthoc_npm_test`)

```python
def posthoc_npm_test(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    sort: bool = False,
) -> DataFrame
```
Nashimoto-Wright NPM test for simply ordered mean rank sums. The function accepts matrix-like equal-length group input as well as the standard long-form inputs and returns a full symmetric p-value matrix. There is no actual `p_adjust` argument despite older docstring wording. `sort=False` preserves discovered group order unless sorting by group is requested.

### Component: Pairwise distribution and rank-test wrappers

#### Function: `scikit_posthocs._posthocs.posthoc_anderson`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_anderson` (also `scikit_posthocs.posthoc_anderson`)

```python
def posthoc_anderson(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    midrank: bool = True,
    p_adjust: str = None,
    sort: bool = False,
) -> DataFrame
```
Runs pairwise Anderson-Darling k-sample comparisons and uses the p-value component returned by `scipy.stats.anderson_ksamp`. `midrank=True` selects the midrank variant; `False` uses the right-side empirical distribution variant. `sort=False` preserves discovered group order. Optional `p_adjust` follows the shared correction rule.

#### Function: `scikit_posthocs._posthocs.posthoc_mannwhitney`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_mannwhitney` (also `scikit_posthocs.posthoc_mannwhitney`)

```python
def posthoc_mannwhitney(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    use_continuity: bool = True,
    alternative: str = 'two-sided',
    p_adjust: str = None,
    sort: bool = True,
) -> DataFrame
```
Runs all pairwise Mann-Whitney U comparisons. `use_continuity` and `alternative` are forwarded to SciPy’s `mannwhitneyu`. A 2-column NumPy long-form input is supported by using integer column selectors through `val_col`/`group_col` where inference permits, and should produce the same layout as an equivalent melted `DataFrame`. With the default `sort=True`, rows are sorted by group and value before comparing groups. Optional `p_adjust` follows the shared correction rule.

#### Function: `scikit_posthocs._posthocs.posthoc_wilcoxon`

**Import Path**: `from scikit_posthocs import _posthocs; _posthocs.posthoc_wilcoxon` (also `scikit_posthocs.posthoc_wilcoxon`)

```python
def posthoc_wilcoxon(
    a: Union[list, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    method: str = 'auto',
    zero_method: str = 'wilcox',
    correction: bool = False,
    p_adjust: str = None,
    sort: bool = False,
) -> DataFrame
```
Runs pairwise Wilcoxon signed-rank comparisons. `method`, `zero_method`, and `correction` are forwarded to SciPy’s `wilcoxon`. The function does not align paired observations by index, key, or identifier; it groups values and passes each pair of grouped sequences in their current row order. Callers must pre-order paired observations consistently, especially for `DataFrame` input. Optional `p_adjust` follows the shared correction rule; `sort=True` would sort by group and value before grouping and can therefore change pairing order.

## Blocked-design post hocs

`scikit-posthocs` provides pairwise follow-up procedures for repeated-measures and blocked designs, including Friedman-family complete-block methods and a Durbin-Conover method for balanced incomplete block layouts. These APIs normalize wide or melted block data, silently remove missing rows, and return square pandas p-value matrices over treatment/group labels.

### Component: Public access and shared block-input contract

**Import Path**: primary tested module form: `from scikit_posthocs import _posthocs`, then access `_posthocs.posthoc_nemenyi_friedman`, `_posthocs.posthoc_conover_friedman`, `_posthocs.posthoc_siegel_friedman`, `_posthocs.posthoc_miller_friedman`, `_posthocs.posthoc_quade`, and `_posthocs.posthoc_durbin`.

**Additional public forms**: these six functions are defined as `scikit_posthocs._posthocs.posthoc_nemenyi_friedman`, `scikit_posthocs._posthocs.posthoc_conover_friedman`, `scikit_posthocs._posthocs.posthoc_siegel_friedman`, `scikit_posthocs._posthocs.posthoc_miller_friedman`, `scikit_posthocs._posthocs.posthoc_quade`, and `scikit_posthocs._posthocs.posthoc_durbin`; they are also re-exported from `scikit_posthocs`, so `import scikit_posthocs as sp; sp.posthoc_quade(...)` and similar top-level calls are supported.

Shared behavior for all six functions:
- `melted=False` treats `a` as a wide block-design matrix: rows are blocks and columns are groups/treatments. Wide `DataFrame` column labels become group labels; non-DataFrame matrix input uses integer column labels.
- `melted=True` treats `a` as one row per observation. `y_col`, `block_col`, and `group_col` are all required. For melted arrays they are integer column indices; for melted `DataFrame`s they are column names.
- If `melted=True` and any of the three selectors is omitted, raise exactly `ValueError('`block_col`, `group_col`, `y_col` should be explicitly specified if using melted data')`.
- After conversion, all functions use canonical value/group/block columns internally, drop rows containing missing values with no warning, then compute comparisons on the remaining rows.
- The returned object is a `pandas.DataFrame` with the same group labels on both index and columns and diagonal entries set to `1`. Off-diagonal results are mirrored to form a symmetric matrix.
- Label order is the order of `group_col` values first seen in the normalized data after optional sorting and missing-row removal. With `sort=False` this preserves conversion/input order. With `sort=True`, Nemenyi-Friedman, Conover-Friedman, Siegel-Friedman, and Miller-Friedman sort by group then block before labels are taken; Durbin and Quade sort by block then group.

### Component: Friedman-style complete-block post hocs

#### Function: `scikit_posthocs._posthocs.posthoc_nemenyi_friedman`

**Import Path**: `from scikit_posthocs import _posthocs`; access `_posthocs.posthoc_nemenyi_friedman`.

```python
def posthoc_nemenyi_friedman(
    a: Union[list, np.ndarray, pandas.DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    melted: bool = False,
    sort: bool = False,
) -> pandas.DataFrame
```

Runs Nemenyi all-pairs comparisons after Friedman-style within-block ranking for unreplicated complete block data. Pairwise p-values are based on the studentized range distribution. This function does not test for ties and exposes no `p_adjust` parameter.

#### Function: `scikit_posthocs._posthocs.posthoc_conover_friedman`

**Import Path**: `from scikit_posthocs import _posthocs`; access `_posthocs.posthoc_conover_friedman`.

```python
def posthoc_conover_friedman(
    a: Union[list, np.ndarray, pandas.DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    melted: bool = False,
    sort: bool = False,
    p_adjust: str = None,
) -> pandas.DataFrame
```

Runs Conover pairwise comparisons for unreplicated blocked data after Friedman ranking. By default, pairwise p-values use a Student `t` reference distribution. `p_adjust` may be any method accepted by `statsmodels.sandbox.stats.multicomp.multipletests`; adjustment is applied to upper-triangle off-diagonal p-values and then mirrored. The special value `p_adjust='single-step'` instead uses Tukey/studentized-range p-values and is not passed through `multipletests`.

#### Function: `scikit_posthocs._posthocs.posthoc_siegel_friedman`

**Import Path**: `from scikit_posthocs import _posthocs`; access `_posthocs.posthoc_siegel_friedman`.

```python
def posthoc_siegel_friedman(
    a: Union[list, np.ndarray, pandas.DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    p_adjust: str = None,
    melted: bool = False,
    sort: bool = False,
) -> pandas.DataFrame
```

Implements Siegel and Castellan all-pairs comparisons on Friedman-type ranked complete block data. Pairwise statistics are converted to two-sided normal-tail p-values, values above `1` are clipped to `1`, and a truthy `p_adjust` value is applied to upper-triangle off-diagonal entries before mirroring.

#### Function: `scikit_posthocs._posthocs.posthoc_miller_friedman`

**Import Path**: `from scikit_posthocs import _posthocs`; access `_posthocs.posthoc_miller_friedman`.

```python
def posthoc_miller_friedman(
    a: Union[list, np.ndarray, pandas.DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    melted: bool = False,
    sort: bool = False,
) -> pandas.DataFrame
```

Implements Miller’s all-pairs comparison test for unreplicated complete block designs using Friedman-style within-block ranks. P-values are computed from a chi-square reference distribution with `k - 1` degrees of freedom, where `k` is the number of groups. No `p_adjust` parameter is available.

#### Function: `scikit_posthocs._posthocs.posthoc_quade`

**Import Path**: `from scikit_posthocs import _posthocs`; access `_posthocs.posthoc_quade`.

```python
def posthoc_quade(
    a: Union[list, np.ndarray, pandas.DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    dist: str = 't',
    p_adjust: str = None,
    melted: bool = False,
    sort: bool = False,
) -> pandas.DataFrame
```

Runs Quade’s post hoc procedure for unreplicated blocked data, combining within-block ranks with block weights based on block ranges. `dist='t'` selects the Student `t`-based branch; every other `dist` value selects the normal-based branch rather than raising a validation error. A truthy `p_adjust` value is applied to upper-triangle off-diagonal p-values and then mirrored.

### Component: Durbin-Conover post hoc for incomplete block layouts

#### Function: `scikit_posthocs._posthocs.posthoc_durbin`

**Import Path**: `from scikit_posthocs import _posthocs`; access `_posthocs.posthoc_durbin`.

```python
def posthoc_durbin(
    a: Union[list, np.ndarray, pandas.DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    p_adjust: str = None,
    melted: bool = False,
    sort: bool = False,
) -> pandas.DataFrame
```

Performs pairwise Durbin-Conover comparisons of rank sums for a two-way balanced incomplete block design. Observations are ranked within each block and treatment rank sums are compared using a Student `t` reference distribution. A truthy `p_adjust` value is applied to upper-triangle off-diagonal p-values and then mirrored.

Unlike the omnibus `test_durbin` function, `posthoc_durbin` does not perform the explicit unbalanced-design validation and does not raise `ValueError('Data appear to be unbalanced. Please correct your input data')` as part of its own public contract; it computes from the normalized, non-missing rows supplied to it.

## Omnibus rank-based tests

`scikit-posthocs` provides three omnibus rank-based or order-restricted tests that can be used before post hoc comparisons: Mack-Wolfe umbrella alternatives, Hayter’s ordered studentized range test, and Durbin’s test for balanced incomplete block designs.

### Component: Shared public entry points, inputs, and ordering

The omnibus functions are implemented as `scikit_posthocs._omnibus.test_mackwolfe`, `scikit_posthocs._omnibus.test_osrt`, and `scikit_posthocs._omnibus.test_durbin`. Public access must support both the `_omnibus` module form and the top-level package re-exports:

- `import scikit_posthocs._omnibus as som; som.test_mackwolfe(...)`, `som.test_osrt(...)`, `som.test_durbin(...)`
- `from scikit_posthocs import _omnibus; _omnibus.test_mackwolfe(...)`, `_omnibus.test_osrt(...)`, `_omnibus.test_durbin(...)`
- `import scikit_posthocs as sp; sp.test_mackwolfe(...)`, `sp.test_osrt(...)`, `sp.test_durbin(...)`

`test_mackwolfe` and `test_osrt` accept the package’s standard one-factor input forms and inherit the one-factor DataFrame validation behavior: if a DataFrame input does not contain the requested `val_col` and `group_col`, raise `ValueError('Specify correct column names using `group_col` and `val_col` args')`. `test_durbin` accepts block-design input and uses the block-design conversion contract described for blocked workflows.

Ordering matters. For `test_mackwolfe` and `test_osrt`, `sort` defaults to `False`; in that mode, the first-seen group order is frozen as an ordered categorical and the data are then sorted by that preserved order. With `sort=True`, ordinary sort order is used. `test_durbin` defaults to `sort=True`; when `sort=False`, first-seen group and block orders are preserved with ordered categoricals before sorting by block and group.

### Component: Mack-Wolfe umbrella test

#### Function: `scikit_posthocs._omnibus.test_mackwolfe`

**Import Path**: `import scikit_posthocs._omnibus as som; som.test_mackwolfe(...)` (module form); also `from scikit_posthocs import _omnibus; _omnibus.test_mackwolfe(...)` and `import scikit_posthocs as sp; sp.test_mackwolfe(...)`.

**Signature:**
```python
def test_mackwolfe(
    data: Union[List, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    p: int = None,
    n_perm: int = 100,
    sort: bool = False,
) -> Tuple[float, float]:
```

**Parameters:**
- `data`: one-factor grouped data as a list-like object, NumPy array, or long-form `pandas.DataFrame`.
- `val_col`, `group_col`: DataFrame column names for responses and groups.
- `p`: optional known umbrella peak. Effective successful use is one-based and below the number of groups (`1 <= p < k`). Despite stale zero-based wording in the function docstring, `p=0` is invalid in the actual API.
- `n_perm`: number of random permutations used only when `p is None`; default `100`.
- `sort`: ordering flag as described above.

**Returns:**
- With a known valid `p`, returns `(p_value, stat)`, where both entries are numeric scalar-like values and `p_value` is computed from a normal upper tail.
- With `p is None`, returns `(p_value, stat)` where `stat` is the maximum standardized umbrella statistic and `p_value` is a NumPy array-like object formed from permutation statistics exceeding `stat`, divided by `n_perm`; it is not guaranteed to be a scalar proportion.
- If `p > k`, returns the bare boolean `False` and prints `Selected 'p' > number of groups: {p}  >  {k}` to stdout.
- If `p is not None and p < 1`, returns the bare boolean `False` and prints `Selected 'p' < 1:  {p}` to stdout.

**Notes:**
The known-peak branch implements the Mack-Wolfe umbrella alternative for a specified peak. The unknown-peak branch evaluates candidate peak positions and uses random permutations, so the first return value can vary between calls unless NumPy’s random state is controlled.

### Component: Hayter ordered studentized range test

#### Function: `scikit_posthocs._omnibus.test_osrt`

**Import Path**: `import scikit_posthocs._omnibus as som; som.test_osrt(...)` (module form); also `from scikit_posthocs import _omnibus; _omnibus.test_osrt(...)` and `import scikit_posthocs as sp; sp.test_osrt(...)`.

**Signature:**
```python
def test_osrt(
    data: Union[List, np.ndarray, DataFrame],
    val_col: str = None,
    group_col: str = None,
    sort: bool = False,
) -> Tuple[float, float, int]:
```

**Parameters:**
- `data`: one-factor grouped data or long-form DataFrame.
- `val_col`, `group_col`: required column names for DataFrame input.
- `sort`: ordering flag; default `False` preserves first-seen group order before sorting.

**Returns:**
Returns `(pval, stat, df)`:
- `pval`: the Tukey/studentized-range tail probability returned by `statsmodels.stats.libqsturng.psturng`; depending on dependency behavior this may be a NumPy array/scalar-like value rather than a plain Python `float`.
- `stat`: maximum ordered studentized-range statistic.
- `df`: residual degrees of freedom, `n - k`.

**Raises:**
- Propagates `ValueError('Specify correct column names using `group_col` and `val_col` args')` for DataFrame inputs with incorrect one-factor column names.

### Component: Durbin omnibus test for block designs

#### Function: `scikit_posthocs._omnibus.test_durbin`

**Import Path**: `import scikit_posthocs._omnibus as som; som.test_durbin(...)` (module form); also `from scikit_posthocs import _omnibus; _omnibus.test_durbin(...)` and `import scikit_posthocs as sp; sp.test_durbin(...)`.

**Signature:**
```python
def test_durbin(
    data: Union[List, np.ndarray, DataFrame],
    y_col: Union[str, int] = None,
    block_col: Union[str, int] = None,
    group_col: Union[str, int] = None,
    melted: bool = False,
    sort: bool = True,
) -> Tuple[float, float, int]:
```

**Parameters:**
- `data`: wide block-by-group matrix/DataFrame when `melted=False`, or long-form block-design data when `melted=True`.
- `y_col`, `block_col`, `group_col`: required when `melted=True`; for arrays they are integer column indices, and for DataFrames they are column names.
- `melted`: selects long-form input handling; default `False`.
- `sort`: default `True`; `False` preserves first-seen block/group order before sorting.

**Returns:**
Returns `(pval, stat, df)` where `stat` is Durbin’s omnibus statistic, `df` is `t - 1` for `t` treatment groups, and `pval` is the chi-square upper-tail probability.

**Raises:**
- `ValueError('block_col, group_col, y_col should be explicitly specified if using melted data')` when `melted=True` and any selector is omitted.
- `ValueError('Data appear to be unbalanced. Please correct your input data')` only under the implemented balance check: after sorting and dropping rows with missing values, counts per group and counts per block are computed, and this exact error is raised when both count vectors have more than one unique count.

**Notes:**
Missing observations are dropped before the balance check and rank calculation. The function works on a normalized internal DataFrame, so internal ranking columns do not mutate the caller’s original list, array, or DataFrame input.

## Global p-value combination

`scikit-posthocs` provides two small global p-value combiners for workflows that already have multiple p-values and need one assessment of an intersection/global null hypothesis: `scikit_posthocs._global.global_simes_test` for Simes combination and `scikit_posthocs._global.global_f_test` for Fisher combination.

### Component: Global null-hypothesis combination functions

Both functions must be available through the `_global` submodule and through the package root.

**Public import/call forms:**
- `from scikit_posthocs import _global`; call `_global.global_simes_test(...)` or `_global.global_f_test(...)`
- `import scikit_posthocs._global as spg`; call `spg.global_simes_test(...)` or `spg.global_f_test(...)`
- `import scikit_posthocs as sp`; call `sp.global_simes_test(...)` or `sp.global_f_test(...)`

#### Function: `scikit_posthocs._global.global_simes_test`

**Signature:**
```python
def global_simes_test(p_vals: Union[List, ndarray]) -> float
```

**Parameters:**
- `p_vals`: list-like or NumPy-array-like sequence of p-values. The function performs no explicit bounds checking on whether values are in `[0, 1]`.

**Returns:**
- A single combined p-value as a scalar numeric value.

**Behavior contract:**
- Computes the Simes global p-value as `min(n * p_i / rank_i)`, where `n` is the number of supplied values and `rank_i` is the rank assigned to each p-value using SciPy-style average ranking for ties. Input does not need to be pre-sorted.
- Example compatibility anchor: for `np.array([0.9, 0.1, 0.01, 0.99, 1., 0.02, 0.04])`, the result is approximately `0.07`.
- Empty input raises `ValueError` with message `min() arg is an empty sequence`.
- Scalar input is accepted by the current behavior and is treated as a single p-value.

#### Function: `scikit_posthocs._global.global_f_test`

**Signature:**
```python
def global_f_test(
    p_vals: Union[List, ndarray],
    stat: bool = False,
) -> Union[float, Tuple[float, float]]
```

**Parameters:**
- `p_vals`: list-like or NumPy-array-like sequence of p-values. The function performs no explicit bounds checking on whether values are in `[0, 1]`.
- `stat`: boolean flag controlling the second item in the returned tuple. Default is `False`.

**Returns:**
- Observable return shape is always a 2-tuple in this repository version, despite the broader annotation style:
  - with `stat=False`: `(p_value, p_value)`
  - with `stat=True`: `(p_value, fisher_statistic)`

**Behavior contract:**
- Implements Fisher’s combination test with statistic `-2 * sum(log(p_vals))`.
- The combined p-value is the upper-tail chi-squared probability using degrees of freedom `2 * len(p_vals)`.
- The default `(p_value, p_value)` return shape is a required compatibility behavior and should not be simplified to a bare float.
- Example compatibility anchor: for `np.array([0.9, 0.1, 0.01, 0.99, 1., 0.02, 0.04])`, `global_f_test(...)` returns a tuple whose first item is approximately `0.01294562`; with `stat=True`, the second item is approximately `28.30812992157962`.
- Empty input returns a two-item tuple containing `nan` values under the current NumPy/SciPy behavior.
- Scalar input raises `TypeError` with message `'numpy.float64' object is not iterable`.
- Values such as `0`, negative numbers, or values greater than `1` are not rejected by repository-level validation; resulting infinities, `nan`, or boundary p-values follow the underlying numeric operations.

## Outlier detection workflows

`scikit-posthocs` provides four univariate outlier helpers for filtering observations or obtaining hypothesis-style decisions: IQR rule filtering, Grubbs, Tietjen-Moore, and generalized ESD. All four are implemented in `scikit_posthocs._outliers` and are also re-exported from the package root.

### Component: Public import surface and shared conventions

For every function below, the module-level access form is supported and used as the canonical implementation surface:

```python
import scikit_posthocs._outliers as so
# e.g. so.outliers_iqr(...)
```

The package also supports attribute-style module access such as `from scikit_posthocs import _outliers; _outliers.outliers_iqr(...)`, and top-level exports such as `from scikit_posthocs import outliers_iqr`.

Shared behavior:
- Inputs are one-dimensional array-like data; NumPy arrays are the safest supported form.
- The functions work on copied data or derived masks and do not intentionally mutate the caller’s input array.
- There is no repository-specific validation/error layer for invalid parameter ranges. Apart from the documented `outliers_iqr` mode fallback, invalid or degenerate inputs follow normal NumPy/SciPy behavior.

### Component: Rule-based IQR filtering

#### Function: `scikit_posthocs._outliers.outliers_iqr`

**Import Path**: primary `import scikit_posthocs._outliers as so; so.outliers_iqr(...)`; also `from scikit_posthocs import _outliers; _outliers.outliers_iqr(...)` and `from scikit_posthocs import outliers_iqr`.

```python
def outliers_iqr(
    x: Union[List, np.ndarray],
    ret: str = 'filtered',
    coef: float = 1.5,
) -> np.ndarray
```

Computes `Q1`, `Q3`, `IQR = Q3 - Q1`, then lower and upper limits `Q1 - coef * IQR` and `Q3 + coef * IQR`.

Return modes are exact:
- `ret == 'filtered'` or any unrecognized `ret`: return values satisfying `(x > lower) & (x < upper)`.
- `ret == 'indices'`: return integer positions satisfying `(x > lower) & (x < upper)`.
- `ret == 'outliers'`: return values satisfying `(x < lower) | (x > upper)`.
- `ret == 'outliers_indices'`: return integer positions satisfying `(x < lower) | (x > upper)`.

Boundary values equal to either limit are excluded from both the non-outlier and outlier predicates. Returned values/indices preserve the original order. For `np.array([4, 5, 6, 10, 12, 4, 3, 1, 2, 3, 23, 5, 3])`, `ret='outliers'` returns `[12, 23]`, `ret='outliers_indices'` returns `[4, 10]`, and filtered output removes those two values.

### Component: Hypothesis-style outlier tests

#### Function: `scikit_posthocs._outliers.outliers_grubbs`

**Import Path**: primary `import scikit_posthocs._outliers as so; so.outliers_grubbs(...)`; also `from scikit_posthocs import _outliers; _outliers.outliers_grubbs(...)` and `from scikit_posthocs import outliers_grubbs`.

```python
def outliers_grubbs(
    x: Union[List, np.ndarray],
    hypo: bool = False,
    alpha: float = 0.05,
) -> Union[np.ndarray, bool]
```

Runs the two-sided Grubbs test for one outlier using Student-`t` critical values. The candidate observation is the single value with maximal absolute deviation from the sample mean.

- If `hypo=True`, returns a bool-like rejection result; `True` means reject the null hypothesis of no outliers.
- If `hypo=False`, returns a NumPy array. On rejection, the candidate observation is deleted; otherwise a copied array with the original data is returned.
- Filtered output preserves the original order of all retained observations.

#### Function: `scikit_posthocs._outliers.outliers_tietjen`

**Import Path**: primary `import scikit_posthocs._outliers as so; so.outliers_tietjen(...)`; also `from scikit_posthocs import _outliers; _outliers.outliers_tietjen(...)` and `from scikit_posthocs import outliers_tietjen`.

```python
def outliers_tietjen(
    x: Union[List, np.ndarray],
    k: int,
    hypo: bool = False,
    alpha: float = 0.05,
) -> Union[np.ndarray, bool]
```

Runs the two-tailed Tietjen-Moore test for exactly `k` potential outliers. Its critical value is estimated from 10,000 NumPy global-RNG standard-normal simulations of matching sample size; the API does not expose a seed or random-state parameter.

- If `hypo=True`, returns a bool-like rejection result.
- If `hypo=False` and the null is rejected, deletes the `k` observations with largest absolute deviations from the mean from a copied original-order array.
- If the null is not rejected, returns the copied input array unchanged.
- Returned filtered values preserve the original relative order of retained observations.

For the documented sample `[-1.40, -0.44, ..., 0.63, 1.01]` with `k=2`, the retained array excludes `-1.40` and `1.01`.

#### Function: `scikit_posthocs._outliers.outliers_gesd`

**Import Path**: primary `import scikit_posthocs._outliers as so; so.outliers_gesd(...)`; also `from scikit_posthocs import _outliers; _outliers.outliers_gesd(...)` and `from scikit_posthocs import outliers_gesd`.

```python
def outliers_gesd(
    x: Union[List, np.ndarray],
    outliers: int = 5,
    hypo: bool = False,
    report: bool = False,
    alpha: float = 0.05,
) -> np.ndarray
```

Runs the generalized ESD procedure for up to `outliers` possible two-tailed outliers using Student-`t` based critical values.

Return contract:
- With `hypo=False`, returns a numeric NumPy array of retained values. The function sorts the working data before deletion, so this numeric filtered result follows sorted working-data order rather than necessarily preserving original order.
- With `hypo=True` and at least one accepted outlier count, returns a boolean NumPy mask aligned to the original input order; `True` marks detected outliers. For the standard 54-value example ending in `5.34, 5.42, 6.01`, `outliers_gesd(x, 5, hypo=True)` marks the last three positions `True`.
- If no candidate count is accepted, no boolean mask conversion is performed; the returned array is the sorted numeric working data.

When `report=True`, the function prints a human-readable multi-line summary table to stdout and still returns the same array/mask result dictated by `hypo`. The report is a two-tailed summary and includes lines such as `H0: no outliers in the data`, `Ha: up to {outliers} outliers in the data`, `Reject H0 if Ri > Critical Value (λi)`, and `Summary Table for Two-Tailed Test`; no separate report object is returned.

## Significance tabulation and heatmaps

`scikit-posthocs` provides utilities for converting pairwise p-value matrices into compact significance summaries and heatmaps. The direct interfaces for this workflow are `scikit_posthocs._plotting.sign_array`, `scikit_posthocs._plotting.sign_table`, and `scikit_posthocs._plotting.sign_plot`; all three are also re-exported from the package root.

### Component: Public entry points and significance tables

#### Function: `scikit_posthocs._plotting.sign_array`

**Import Path**: primary tested module access is `from scikit_posthocs import _plotting` then `_plotting.sign_array(...)`. Equivalent public forms include `import scikit_posthocs._plotting as splt; splt.sign_array(...)` and top-level `import scikit_posthocs as sp; sp.sign_array(...)`.

**Signature:**
```python
def sign_array(
    p_values: Union[List, np.ndarray],
    alpha: float = 0.05,
) -> np.ndarray: ...
```

**Parameters:**
- `p_values`: any array-like object containing a square p-value matrix; it is coerced with `numpy.array(...)`.
- `alpha`: significance threshold, default `0.05`.

**Returns:**
- A `numpy.ndarray` with the same shape as the coerced input. The returned array is the coerced array after in-place recoding.

**Notes (Logic & Behavior):**
- Exact recoding is boundary-sensitive: entries `> alpha` become `0`; entries with `0 < p < alpha` become `1`; entries equal to `0` remain `0` unless they are on the diagonal; entries equal to `alpha` are not changed by either mask.
- The diagonal is always overwritten with `1` after thresholding.
- At the default threshold, `[[0., 0.00119517, 0.00278329], [0.00119517, 0., 0.18672227], [0.00278329, 0.18672227, 0.]]` produces `[[1, 1, 1], [1, 1, 0], [1, 0, 1]]`.

#### Function: `scikit_posthocs._plotting.sign_table`

**Import Path**: primary tested module access is `from scikit_posthocs import _plotting` then `_plotting.sign_table(...)`. Equivalent public forms include `import scikit_posthocs._plotting as splt; splt.sign_table(...)` and top-level `import scikit_posthocs as sp; sp.sign_table(...)`.

**Signature:**
```python
def sign_table(
    p_values: Union[List, np.ndarray, pandas.DataFrame],
    lower: bool = True,
    upper: bool = True,
) -> pandas.DataFrame: ...
```

**Parameters:**
- `p_values`: array-like or `pandas.DataFrame` p-value matrix. DataFrame input is copied; non-DataFrame input is wrapped in a new `DataFrame`.
- `lower`: whether to retain lower-triangular off-diagonal entries. Default `True`.
- `upper`: whether to retain upper-triangular off-diagonal entries. Default `True`.

**Returns:**
- Always a `pandas.DataFrame` containing string values.

**Raises:**
- `ValueError("Either lower or upper triangle must be returned")` when both `lower` and `upper` are `False`.

**Notes (Logic & Behavior):**
- Marker mapping is exact and not exhaustive:
  - `p > 0.05` -> `'NS'`
  - `0 <= p < 0.001` -> `'***'`
  - `0.001 <= p < 0.01` -> `'**'`
  - `0.01 <= p < 0.05` -> `'*'`
- Values not covered by those masks, such as off-diagonal `p == 0.05` or negative values, remain as their stringified numeric values unless replaced by diagonal or triangle masking.
- The diagonal is always set to `'-'`.
- If `lower=False`, lower-triangular off-diagonal cells are set to the empty string `''`. If `upper=False`, upper-triangular off-diagonal cells are set to `''`. When both are `True`, both triangles are retained.

### Component: Significance heatmaps

#### Function: `scikit_posthocs._plotting.sign_plot`

**Import Path**: primary tested module access is `from scikit_posthocs import _plotting` then `_plotting.sign_plot(...)`. Equivalent public forms include `import scikit_posthocs._plotting as splt; splt.sign_plot(...)` and top-level `import scikit_posthocs as sp; sp.sign_plot(...)`.

**Signature:**
```python
def sign_plot(
    x: Union[List, np.ndarray, pandas.DataFrame],
    g: Union[List, np.ndarray] = None,
    flat: bool = False,
    labels: bool = True,
    cmap: List = None,
    cbar_ax_bbox: List = None,
    ax: matplotlib.axes.SubplotBase = None,
    **kwargs,
) -> Union[matplotlib.axes.SubplotBase, Tuple[matplotlib.axes.SubplotBase, matplotlib.colorbar.ColorbarBase]]: ...
```

**Parameters:**
- `x`: in `flat=False` mode, a floating p-value matrix; in `flat=True` mode, an integer significance matrix such as the output of `sign_array`.
- `g`: labels for non-DataFrame input. For `DataFrame` input, `g` is ignored and the DataFrame’s existing index and columns are preserved. For non-DataFrame input, `g` is used only if it is truthy; otherwise both axes use `numpy.arange(x.shape[0])`.
- `flat`: if `True`, plot a precomputed integer significance array without a colorbar. If `False` (default), bucket raw p-values into significance levels and add a manual colorbar.
- `labels`: if `False`, clear the x- and y-axis label text after plotting.
- `cmap`: optional list passed to `matplotlib.colors.ListedColormap`. Defaults are mode-specific.
- `cbar_ax_bbox`: optional colorbar axes rectangle `[left, bottom, width, height]`; default is `[0.95, 0.35, 0.04, 0.3]`.
- `ax`: target Matplotlib axes; if omitted, seaborn/matplotlib choose the active axes.
- `**kwargs`: forwarded to `seaborn.heatmap` after silently deleting any of `cbar`, `vmin`, `vmax`, and `center` supplied by the caller.

**Returns:**
- If `flat=True`, returns the heatmap `Axes`.
- If `flat=False`, returns `(Axes, matplotlib.colorbar.ColorbarBase)`.

**Raises:**
- `ValueError("X should be a sign_array or DataFrame of integers")` if `flat=True` and the prepared data are not integer-typed.
- `ValueError("X should be an array or DataFrame of float p values")` if `flat=False` and the prepared data are not floating-typed.
- `ValueError("Cmap list must contain 5 items")` if `flat=False` and the chosen custom/default colormap list does not contain exactly five items. Flat mode does not perform this length validation.

**Notes (Logic & Behavior):**
- Default `flat=True` colormap: `['1', '#fbd7d4', '#1a9641']`, representing diagonal, non-significant, and significant cells. Before plotting, the diagonal of the plotted copy is set to `-1`, and no colorbar is drawn.
- Default `flat=False` colormap: `['1', '#fbd7d4', '#005a32', '#238b45', '#a1d99b']`, representing diagonal, non-significant, `p < 0.001`, `p < 0.01`, and `p < 0.05` levels.
- Non-flat p-value recoding is exact: `0 <= p < 0.001` is coded as `1`, `0.001 <= p < 0.01` as `2`, `0.01 <= p < 0.05` as `3`, and `p >= 0.05` as `0`; the diagonal is then set to `-1` for plotting.
- The non-flat colorbar is manually created and its tick labels are exactly `['p < 0.001', 'p < 0.01', 'p < 0.05', 'NS']`.

### Component: Export summary

`scikit_posthocs._plotting.sign_array`, `scikit_posthocs._plotting.sign_table`, and `scikit_posthocs._plotting.sign_plot` are the implementation-path names for this ability. The package root re-exports them as `scikit_posthocs.sign_array`, `scikit_posthocs.sign_table`, and `scikit_posthocs.sign_plot` for public use.

## Critical difference diagrams

`scikit-posthocs` can visualize average-rank comparisons as Demšar-style critical difference diagrams: ranked labels are drawn along a top axis, and groups that are not significantly different are connected by crossbars. The workflow is centered on `scikit_posthocs._plotting.critical_difference_diagram`, with `scikit_posthocs._plotting._find_maximal_cliques` providing the validated clique grouping used for crossbars.

### Component: Clique detection for non-significant groups

#### Function: `scikit_posthocs._plotting._find_maximal_cliques`

**Import Path**: primary tested module access is `from scikit_posthocs import _plotting` then `_plotting._find_maximal_cliques(...)`; direct module import such as `import scikit_posthocs._plotting as splt` is also supported. This helper is not re-exported as `scikit_posthocs._find_maximal_cliques`.

**Signature:**
```python
def _find_maximal_cliques(adj_matrix: pandas.DataFrame) -> List[Set]: ...
```

**Parameters:**
- `adj_matrix`: square `pandas.DataFrame` adjacency matrix. Index and columns must contain the same labels in the same order. Values must be binary (`0`/`1`); `1` means the row and column labels are connected, and diagonal values are not meaningful for clique membership.

**Returns:**
- `list[set]`: maximal fully connected label sets. Isolated vertices are returned as singleton sets. For simple one- and two-node inputs the natural single-clique list is returned; for larger graphs, callers should treat the collection of sets as the contract rather than relying on a particular list order.

**Raises:**
- `ValueError("adj_matrix must be symmetric, indices do not match")` when index and column labels differ in value or order.
- `ValueError("Input matrix must be binary")` when any matrix entry is not binary.
- `ValueError("Input matrix must be non-empty and symmetric")` when the matrix is empty or its numeric entries are not symmetric.

### Component: Critical difference diagram plotting

#### Function: `scikit_posthocs._plotting.critical_difference_diagram`

**Import Path**: primary tested module access is `from scikit_posthocs import _plotting` then `_plotting.critical_difference_diagram(...)`; direct module import such as `import scikit_posthocs._plotting as splt` is also supported. The function is re-exported at package root as `from scikit_posthocs import critical_difference_diagram` / `scikit_posthocs.critical_difference_diagram`.

**Signature:**
```python
def critical_difference_diagram(
    ranks: Union[dict, pandas.Series],
    sig_matrix: pandas.DataFrame,
    *,
    ax: matplotlib.axes.SubplotBase = None,
    label_fmt_left: str = '{label} ({rank:.2g})',
    label_fmt_right: str = '({rank:.2g}) {label}',
    label_props: dict = None,
    marker_props: dict = None,
    elbow_props: dict = None,
    crossbar_props: dict = None,
    color_palette: Union[Dict[str, str], List] = {},
    text_h_margin: float = 0.01,
) -> Dict[str, list]: ...
```

**Parameters:**
- `ranks`: `dict` or `pandas.Series` mapping each label to its average rank. Labels are ordered by ascending rank for layout.
- `sig_matrix`: `pandas.DataFrame` p-value matrix whose row/column labels correspond to `ranks` labels.
- `ax`: target Matplotlib axes; if `None`, the current axes from `matplotlib.pyplot.gca()` is used.
- `label_fmt_left`, `label_fmt_right`: format strings for left- and right-side labels. They may reference `{label}` and `{rank}`.
- `label_props`: keyword arguments for text labels. Defaults include `va='center'`; caller-supplied keys override defaults.
- `marker_props`: keyword arguments for rank markers drawn with `Axes.scatter`. Defaults include `zorder=3`; caller-supplied keys override defaults.
- `elbow_props`: keyword arguments for elbow connector lines drawn with `Axes.plot`.
- `crossbar_props`: keyword arguments for non-significance crossbars drawn with `Axes.plot`. Defaults are `color='k'`, `zorder=3`, and `linewidth=2`; caller-supplied keys override defaults.
- `color_palette`: empty dict/list means use Matplotlib/default artist colors. A dict palette must include all rank labels as keys; extra keys are tolerated. A list palette must have length at least `len(ranks)`.
- `text_h_margin`: horizontal spacing between label text and the nearest vertical elbow segment.

**Returns:**
- A dictionary with exactly these keys: `"markers"`, `"elbows"`, `"labels"`, and `"crossbars"`.
  - `"markers"` contains one scatter artist per ranked label.
  - `"elbows"` contains one line artist per ranked label.
  - `"labels"` contains one text artist per ranked label.
  - `"crossbars"` contains one entry for each drawn non-singleton clique; each entry is the list returned by `Axes.plot(...)` for that crossbar, not a bare line artist.

**Raises:**
- `ValueError("color_palette keys are not consistent, or list size too small")` when `color_palette` is non-empty and is neither a dict containing all rank labels nor a list with at least one color per rank.
- Invalid or asymmetric significance structures can also surface validation errors from the clique-detection step after p-values are converted into non-significance links.

**Notes (Logic & Behavior):**
- Rank labels are sorted ascending, then divided into left and right halves for labeling. The left side receives the lower-rank half; the right side receives the higher-rank half and is drawn in reverse order from the outside inward.
- Crossbar links use the same default `0.05` thresholding convention as `sign_array`: positive off-diagonal p-values below `0.05` are treated as significant and do not connect; p-values at or above `0.05` are eligible non-significant links. The diagonal is forced out of the adjacency through the shared `sign_array` diagonal behavior, so labels are not self-linked.
- Singleton cliques are not drawn as crossbars. Non-singleton cliques are ordered by their lowest rank and assigned vertical levels; bars may share a level only when their label sets are disjoint.
- With a dict `color_palette`, elbow, marker, and label colors are selected by label. With a list palette, colors are assigned by enumeration within each side separately, so the right-side half restarts at list index `0` rather than continuing the left-side sequence.
- The function mutates the target axes by adding artists and applying diagram styling: the y-axis is hidden, right/left/bottom spines are hidden, x ticks are placed on top, and the top spine is positioned at `zero`. The caller’s `ranks` and `sig_matrix` objects are not part of the returned state.

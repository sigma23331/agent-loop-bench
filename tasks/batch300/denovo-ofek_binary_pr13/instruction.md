Implement the Python repository from scratch in `/workspace/binary` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`binary` is a small Python library for working with byte-based size units in a consistent way. It focuses on one job: converting values between IEC binary units such as KiB, MiB, and GiB and SI decimal units such as KB, MB, and GB, while also producing human-readable size labels. The package is designed as a lightweight importable API rather than a CLI or service.

The public interface is intentionally compact. Most usage centers on `convert_units`, which accepts a numeric value, an optional source unit, and an optional target unit, then returns the converted quantity together with its canonical unit label. When no target unit is given, the library automatically scales the value to the largest appropriate binary or decimal prefix for display-oriented output. For precision-sensitive cases, the same workflow can run in an exact `decimal.Decimal` mode.

Major pieces of the library include:
- **Top-level unit constants** for bytes and the full binary and decimal prefix ranges, exported directly from `binary`.
- **`BinaryUnits` and `DecimalUnits` catalogs** that provide both short names (`MB`, `GB`) and long names (`MEBIBYTE`, `GIGABYTE`) for use in application code.
- **A single conversion workflow** that supports explicit cross-system conversion, automatic scaling, and validation of supported units.

In practice, `binary` is best suited for applications that need to normalize storage sizes, compare advertised versus actual capacity, or format byte counts for logs, metrics, and user-facing output.

## Unit constants and type exports

This ability defines the public unit vocabulary of `binary`: byte-based IEC and SI integer constants, ready-to-use unit catalogs, the package-root export surface, and the canonical label mapping used for those exported constants.

### Component: Package-root public exports

**Import Path**: `import binary` or `from binary import ...`

The package root must expose these names directly:

- Raw constants: `BYTE`, `KIBIBYTE`, `MEBIBYTE`, `GIBIBYTE`, `TEBIBYTE`, `PEBIBYTE`, `EXBIBYTE`, `ZEBIBYTE`, `YOBIBYTE`, `KILOBYTE`, `MEGABYTE`, `GIGABYTE`, `TERABYTE`, `PETABYTE`, `EXABYTE`, `ZETTABYTE`, `YOTTABYTE`
- Catalog objects: `BinaryUnits`, `DecimalUnits`
- Conversion entry point: `convert_units`

`binary.__version__` is the string `'1.0.1'`.

For this ability, `convert_units` only needs to be available from the package root; its conversion behavior is specified by the conversion-focused sections. Its public call shape is:

```python
def convert_units(n: float, unit: int = BYTE, to: Optional[int] = None, si: bool = False, exact: bool = False) -> Tuple[Union[float, Decimal], str]: ...
```

### Component: Raw unit constants

**Import Path**: `from binary import BYTE, KIBIBYTE, MEBIBYTE, GIBIBYTE, TEBIBYTE, PEBIBYTE, EXBIBYTE, ZEBIBYTE, YOBIBYTE, KILOBYTE, MEGABYTE, GIGABYTE, TERABYTE, PETABYTE, EXABYTE, ZETTABYTE, YOTTABYTE`

**Additional supported import path**: `from binary.core import BYTE, KIBIBYTE, MEBIBYTE, GIBIBYTE, TEBIBYTE, PEBIBYTE, EXBIBYTE, ZEBIBYTE, YOBIBYTE, KILOBYTE, MEGABYTE, GIGABYTE, TERABYTE, PETABYTE, EXABYTE, ZETTABYTE, YOTTABYTE`

All unit constants are plain integer byte multipliers. `BYTE` is shared by both unit families and is exactly `1`.

#### IEC / binary constants

- `BYTE = 1`
- `KIBIBYTE = 1024 ** 1`
- `MEBIBYTE = 1024 ** 2`
- `GIBIBYTE = 1024 ** 3`
- `TEBIBYTE = 1024 ** 4`
- `PEBIBYTE = 1024 ** 5`
- `EXBIBYTE = 1024 ** 6`
- `ZEBIBYTE = 1024 ** 7`
- `YOBIBYTE = 1024 ** 8`

#### SI / decimal constants

- `KILOBYTE = 1000 ** 1`
- `MEGABYTE = 1000 ** 2`
- `GIGABYTE = 1000 ** 3`
- `TERABYTE = 1000 ** 4`
- `PETABYTE = 1000 ** 5`
- `EXABYTE = 1000 ** 6`
- `ZETTABYTE = 1000 ** 7`
- `YOTTABYTE = 1000 ** 8`

### Component: Unit catalog exports

**Import Path**: `from binary import BinaryUnits, DecimalUnits`

`BinaryUnits` and `DecimalUnits` are preconstructed, ready-to-use immutable attribute containers. Callers access attributes such as `BinaryUnits.KB` or `DecimalUnits.MB` directly; they are not public constructors that callers instantiate for normal use. Their attributes resolve to the same integer constants exported at module level.

Required binary catalog aliases:

- `BinaryUnits.BYTE == BinaryUnits.B == BYTE`
- `BinaryUnits.KIBIBYTE == BinaryUnits.KB == KIBIBYTE`
- `BinaryUnits.MEBIBYTE == BinaryUnits.MB == MEBIBYTE`
- `BinaryUnits.GIBIBYTE == BinaryUnits.GB == GIBIBYTE`
- `BinaryUnits.TEBIBYTE == BinaryUnits.TB == TEBIBYTE`
- `BinaryUnits.PEBIBYTE == BinaryUnits.PB == PEBIBYTE`
- `BinaryUnits.EXBIBYTE == BinaryUnits.EB == EXBIBYTE`
- `BinaryUnits.ZEBIBYTE == BinaryUnits.ZB == ZEBIBYTE`
- `BinaryUnits.YOBIBYTE == BinaryUnits.YB == YOBIBYTE`

Required decimal catalog aliases:

- `DecimalUnits.BYTE == DecimalUnits.B == BYTE`
- `DecimalUnits.KILOBYTE == DecimalUnits.KB == KILOBYTE`
- `DecimalUnits.MEGABYTE == DecimalUnits.MB == MEGABYTE`
- `DecimalUnits.GIGABYTE == DecimalUnits.GB == GIGABYTE`
- `DecimalUnits.TERABYTE == DecimalUnits.TB == TERABYTE`
- `DecimalUnits.PETABYTE == DecimalUnits.PB == PETABYTE`
- `DecimalUnits.EXABYTE == DecimalUnits.EB == EXABYTE`
- `DecimalUnits.ZETTABYTE == DecimalUnits.ZB == ZETTABYTE`
- `DecimalUnits.YOTTABYTE == DecimalUnits.YB == YOTTABYTE`

The short binary names intentionally omit the `i` used in display labels: for example, `BinaryUnits.KB` is the kibibyte multiplier, while `DecimalUnits.KB` is the kilobyte multiplier.

### Component: Canonical prefix label mapping

**Import Path**: `from binary.core import PREFIXES`

`PREFIXES` is a public mapping keyed by the exported integer unit constants. It maps each supported unit value to the canonical display abbreviation for that value. The shared byte value `BYTE == 1` maps to `'B'`.

Required binary label entries:

- `PREFIXES[BYTE] == 'B'`
- `PREFIXES[KIBIBYTE] == 'KiB'`
- `PREFIXES[MEBIBYTE] == 'MiB'`
- `PREFIXES[GIBIBYTE] == 'GiB'`
- `PREFIXES[TEBIBYTE] == 'TiB'`
- `PREFIXES[PEBIBYTE] == 'PiB'`
- `PREFIXES[EXBIBYTE] == 'EiB'`
- `PREFIXES[ZEBIBYTE] == 'ZiB'`
- `PREFIXES[YOBIBYTE] == 'YiB'`

Required decimal label entries:

- `PREFIXES[KILOBYTE] == 'KB'`
- `PREFIXES[MEGABYTE] == 'MB'`
- `PREFIXES[GIGABYTE] == 'GB'`
- `PREFIXES[TERABYTE] == 'TB'`
- `PREFIXES[PETABYTE] == 'PB'`
- `PREFIXES[EXABYTE] == 'EB'`
- `PREFIXES[ZETTABYTE] == 'ZB'`
- `PREFIXES[YOTTABYTE] == 'YB'`

The mapping values are exact, case-sensitive strings. The catalog objects provide numeric multipliers; `PREFIXES` provides the corresponding human-readable labels.

## Binary and decimal unit catalogs

This ability provides the two grouped unit catalogs used by the public API: `BinaryUnits` for IEC byte multipliers based on powers of 1024, and `DecimalUnits` for SI byte multipliers based on powers of 1000. They let callers refer to units by stable attributes instead of repeating numeric constants.

### Component: Public catalog objects

**Import Path**: `from binary import BinaryUnits, DecimalUnits`

`BinaryUnits` and `DecimalUnits` are exported, already-created catalog objects. They are not functions or factories that callers instantiate; normal use is attribute access such as `BinaryUnits.MB`, `BinaryUnits.MEBIBYTE`, `DecimalUnits.GB`, or `DecimalUnits.GIGABYTE`.

**Object contract:**
- Every exposed attribute value is a plain integer byte multiplier.
- Each catalog exposes both a long-form name and a short-form alias for every supported unit.
- Each short-form alias is numerically identical to its matching long-form name.
- Both catalogs share the byte base: `BYTE == B == 1`.
- The package-level constants exported by `binary` use the same integer values as the matching catalog attributes, so `binary.KIBIBYTE`, `BinaryUnits.KIBIBYTE`, and `BinaryUnits.KB` all compare equal, and the same pattern holds for the decimal constants.

### Component: `BinaryUnits` catalog

`BinaryUnits` represents IEC/binary units. Its short aliases intentionally omit the `i` used in rendered IEC labels: for example, `BinaryUnits.KB` is the kibibyte multiplier, not a decimal kilobyte.

| Long-form attribute | Short alias | Integer value |
| --- | --- | --- |
| `BinaryUnits.BYTE` | `BinaryUnits.B` | `1` |
| `BinaryUnits.KIBIBYTE` | `BinaryUnits.KB` | `1024 ** 1` |
| `BinaryUnits.MEBIBYTE` | `BinaryUnits.MB` | `1024 ** 2` |
| `BinaryUnits.GIBIBYTE` | `BinaryUnits.GB` | `1024 ** 3` |
| `BinaryUnits.TEBIBYTE` | `BinaryUnits.TB` | `1024 ** 4` |
| `BinaryUnits.PEBIBYTE` | `BinaryUnits.PB` | `1024 ** 5` |
| `BinaryUnits.EXBIBYTE` | `BinaryUnits.EB` | `1024 ** 6` |
| `BinaryUnits.ZEBIBYTE` | `BinaryUnits.ZB` | `1024 ** 7` |
| `BinaryUnits.YOBIBYTE` | `BinaryUnits.YB` | `1024 ** 8` |

Compatibility invariant: for every row, the long-form attribute, short alias, and corresponding top-level binary constant are the same integer. For example, `BinaryUnits.GIBIBYTE == BinaryUnits.GB == binary.GIBIBYTE == 1024 ** 3`.

### Component: `DecimalUnits` catalog

`DecimalUnits` represents SI/decimal units. The short aliases use the same spellings as the corresponding SI display labels, but the catalog values themselves are still plain byte multipliers.

| Long-form attribute | Short alias | Integer value |
| --- | --- | --- |
| `DecimalUnits.BYTE` | `DecimalUnits.B` | `1` |
| `DecimalUnits.KILOBYTE` | `DecimalUnits.KB` | `1000 ** 1` |
| `DecimalUnits.MEGABYTE` | `DecimalUnits.MB` | `1000 ** 2` |
| `DecimalUnits.GIGABYTE` | `DecimalUnits.GB` | `1000 ** 3` |
| `DecimalUnits.TERABYTE` | `DecimalUnits.TB` | `1000 ** 4` |
| `DecimalUnits.PETABYTE` | `DecimalUnits.PB` | `1000 ** 5` |
| `DecimalUnits.EXABYTE` | `DecimalUnits.EB` | `1000 ** 6` |
| `DecimalUnits.ZETTABYTE` | `DecimalUnits.ZB` | `1000 ** 7` |
| `DecimalUnits.YOTTABYTE` | `DecimalUnits.YB` | `1000 ** 8` |

Compatibility invariant: for every row, the long-form attribute, short alias, and corresponding top-level decimal constant are the same integer. For example, `DecimalUnits.GIGABYTE == DecimalUnits.GB == binary.GIGABYTE == 1000 ** 3`.

### Component: Interaction with conversion and labels

The integer values exposed by these catalogs are the unit constants accepted anywhere the conversion API expects a source or target unit. The catalog attribute name is not necessarily the formatted label returned by conversion: binary aliases such as `BinaryUnits.KB`, `BinaryUnits.MB`, and `BinaryUnits.YB` correspond to IEC labels such as `KiB`, `MiB`, and `YiB`, while decimal aliases such as `DecimalUnits.KB`, `DecimalUnits.MB`, and `DecimalUnits.YB` correspond to SI labels such as `KB`, `MB`, and `YB`. Label mapping and validation are part of the conversion/labeling layer; the catalog responsibility is to provide the shared integer unit vocabulary.

## Cross-unit size conversion

This ability provides the explicit conversion path of `binary.core.convert_units`: callers pass a numeric quantity, a source byte-multiplier unit, and a target byte-multiplier unit, and receive the quantity expressed in the target unit with its canonical display label.

### Component: Public conversion entry point

#### Function: `binary.core.convert_units`

**Import Path**: `from binary import convert_units` (primary public package import); also available as `from binary.core import convert_units`.

The package root re-exports the same conversion function unchanged, so `binary.convert_units` and `binary.core.convert_units` must have the same signature, return shape, errors, and behavior.

**Signature:**
```python
def convert_units(
    n: float,
    unit: int = BYTE,
    to: Optional[int] = None,
    si: bool = False,
    exact: bool = False,
) -> Tuple[Union[float, Decimal], str]:
```

**Parameters:**
- `n`: number of source units to convert. The public documentation describes this as `int` or `float`; the annotation is `float`.
- `unit`: source unit constant, defaulting to `BYTE`. It must be one of the supported byte multipliers exposed by the package, including values from `BinaryUnits` and `DecimalUnits`.
- `to`: optional target unit constant. For explicit cross-unit conversion, pass one of the supported positive unit constants such as `BinaryUnits.B`, `BinaryUnits.MB`, `DecimalUnits.KB`, or `DecimalUnits.YB`.
- `si`: controls only automatic scaling when `to` is omitted. Explicit conversion to a supplied target unit ignores `si`.
- `exact`: when `False`, normal Python numeric arithmetic is used. When `True`, the returned quantity is a `decimal.Decimal` and decimal text such as `3.14` is preserved through conversion.

**Returns:**
A two-item tuple `(amount, unit_label)`.

- `amount` is the converted quantity. In explicit non-exact conversions this is the result of normal division into the target unit; with `exact=True`, it is a `Decimal`.
- `unit_label` is the canonical abbreviation for the target unit, not for the source unit.

For explicit targets, labels must match the target unit family exactly:
- Byte target: `'B'`.
- Binary/IEC targets: `'KiB'`, `'MiB'`, `'GiB'`, `'TiB'`, `'PiB'`, `'EiB'`, `'ZiB'`, `'YiB'`.
- Decimal/SI targets: `'KB'`, `'MB'`, `'GB'`, `'TB'`, `'PB'`, `'EB'`, `'ZB'`, `'YB'`.

**Explicit conversion behavior:**
- Any supported source unit can be converted to any supported target unit because all units represent byte multipliers. This includes binary-to-binary, decimal-to-decimal, binary-to-decimal, decimal-to-binary, and conversions to bytes.
- The returned label always follows `to`. For example, targeting `BinaryUnits.KB` returns `'KiB'`, while targeting `DecimalUnits.KB` returns `'KB'`.
- Same-unit conversion is valid. `convert_units(x, unit=u, to=u)` returns `x` expressed in that same target unit with the canonical target label; in exact mode the numeric value is a `Decimal` derived from the decimal string form of `x`.
- Byte-target conversion returns the total number of bytes with label `'B'`.
- If `to` is omitted, the function switches to automatic human-readable scaling; that behavior is part of the same function but is separate from this explicit conversion contract.

**Raises:**
- `ValueError` if `unit` is not a supported unit constant, with message `"{unit} is not a valid binary unit."`.
- `ValueError` if a supplied target unit is unsupported, with message `"{to} is not a valid binary unit."`.

**Examples:**
```python
from decimal import Decimal
from binary import BinaryUnits, DecimalUnits, convert_units

convert_units(1536, BinaryUnits.KB, BinaryUnits.MB)
# (1.5, 'MiB')

convert_units(1, BinaryUnits.KB, DecimalUnits.KB)
# (1.024, 'KB')

convert_units(4, DecimalUnits.TB, BinaryUnits.TB)
# (3.637978807091713, 'TiB')

convert_units(3.14, DecimalUnits.YB, DecimalUnits.GB, exact=True)
# (Decimal('3140000000000000.00'), 'GB')
```

## Automatic human-readable scaling

This ability is the presentation-oriented branch of the conversion workflow: when `convert_units` is called without a target unit, it normalizes the input to bytes, selects an appropriate display prefix, and returns the scaled amount with its human-readable label.

### Component: Public auto-scaling entry point

**Import Path**: `from binary import convert_units`
**Alternative Import Path**: `from binary.core import convert_units`

#### Function: `convert_units`

**Signature:**
```python
def convert_units(
    n: float,
    unit: int = BYTE,
    to: Optional[int] = None,
    si: bool = False,
    exact: bool = False
) -> Tuple[Union[float, Decimal], str]: ...
```

**Auto-scaling scope:**
This section describes the behavior when `to` is left as `None`. When `to` is supplied, `convert_units` performs explicit conversion to that target unit, and the `si` flag does not choose the output family.

**Parameters relevant to auto-scaling:**
- `n`: numeric quantity expressed in the source `unit`.
- `unit`: source unit multiplier; defaults to `BYTE`, so `convert_units(1536)` treats `1536` as bytes.
- `to`: leave as `None` to enable automatic scaling.
- `si`: selects SI/decimal display thresholds when appropriate; default `False` favors binary display for byte input.
- `exact`: when `True`, arithmetic uses `decimal.Decimal` and the returned amount is a `Decimal`.

**Returns:**
A two-item tuple `(amount, label)` where `amount` is the byte-normalized value divided by the selected display unit, and `label` is the exact display abbreviation.

**Raises:**
- `ValueError`: if `unit` is not a supported unit constant. The error message is `"{unit} is not a valid binary unit."`.

### Component: Byte normalization and branch selection

Before choosing a label, auto-scaling works from the byte total, not from the raw `n` value. Conceptually, the source amount is first expressed as `n * unit`; in exact mode this byte total is a `Decimal` built from the decimal string form of `n`.

With `to=None`, the display family is selected by this observable rule:

- use binary/IEC thresholds iff `si` is `False` and the provided `unit` value is one of the binary-supported constants;
- otherwise use decimal/SI thresholds.

Because `BYTE` has the same value in both unit families and is included in the binary-supported constants, the default call form `convert_units(n)` uses binary labels. Passing `si=True` forces decimal thresholds for byte input, so `convert_units(1000, si=True)` returns `(1.0, 'KB')`.

This value-based rule also means a decimal source unit such as `DecimalUnits.KB` uses decimal thresholds even when `si=False`, while `DecimalUnits.B` is indistinguishable from `BYTE` and therefore follows the binary default unless `si=True`.

### Component: Threshold and label contract

Threshold comparisons are made against the byte-normalized total. Each display range is inclusive at its lower bound and exclusive at the next larger unit’s threshold. The largest unit in each family is a cap: byte totals at or above that threshold continue to use the largest label.

**Binary / IEC auto-scaling** is used by default for byte input and for binary source units when `si=False`:

- bytes below `1024` return the byte total itself with `'B'`;
- `[KiB, MiB)` returns amount divided by `1024 ** 1` with `'KiB'`;
- `[MiB, GiB)` returns amount divided by `1024 ** 2` with `'MiB'`;
- `[GiB, TiB)` returns amount divided by `1024 ** 3` with `'GiB'`;
- `[TiB, PiB)` returns amount divided by `1024 ** 4` with `'TiB'`;
- `[PiB, EiB)` returns amount divided by `1024 ** 5` with `'PiB'`;
- `[EiB, ZiB)` returns amount divided by `1024 ** 6` with `'EiB'`;
- `[ZiB, YiB)` returns amount divided by `1024 ** 7` with `'ZiB'`;
- byte totals at or above `1024 ** 8` return amount divided by `1024 ** 8` with `'YiB'`.

Representative behavior:
```python
convert_units(1536)              # (1.5, 'KiB')
convert_units(BinaryUnits.GB)    # (1.0, 'GiB')
convert_units(BinaryUnits.MB - 1)  # ((BinaryUnits.MB - 1) / BinaryUnits.KB, 'KiB')
convert_units(BinaryUnits.YB)    # (1.0, 'YiB')
```

**Decimal / SI auto-scaling** is used when `si=True` or when the source unit value is not in the binary-supported set:

- bytes below `1000` return the byte total itself with `'B'`;
- `[KB, MB)` returns amount divided by `1000 ** 1` with `'KB'`;
- `[MB, GB)` returns amount divided by `1000 ** 2` with `'MB'`;
- `[GB, TB)` returns amount divided by `1000 ** 3` with `'GB'`;
- `[TB, PB)` returns amount divided by `1000 ** 4` with `'TB'`;
- `[PB, EB)` returns amount divided by `1000 ** 5` with `'PB'`;
- `[EB, ZB)` returns amount divided by `1000 ** 6` with `'EB'`;
- `[ZB, YB)` returns amount divided by `1000 ** 7` with `'ZB'`;
- byte totals at or above `1000 ** 8` return amount divided by `1000 ** 8` with `'YB'`.

Representative behavior:
```python
convert_units(1000, si=True)       # (1.0, 'KB')
convert_units(DecimalUnits.MB)     # (1.0, 'MB')
convert_units(DecimalUnits.MB - 1) # ((DecimalUnits.MB - 1) / DecimalUnits.KB, 'KB')
convert_units(DecimalUnits.YB)     # (1.0, 'YB')
```

### Component: Exact-mode auto-scaled results

When `exact=True`, the auto-scaling branch preserves `Decimal` arithmetic for every returned amount. If the selected label is `'B'`, the returned amount is the byte total itself as a `Decimal`, with no division step; for larger labels, the divided result is also a `Decimal`.

Examples:
```python
convert_units(1, exact=True)          # (Decimal('1'), 'B')
convert_units(1024, exact=True)       # (Decimal('1'), 'KiB')
convert_units(1000, si=True, exact=True)  # (Decimal('1'), 'KB')
```

The labels returned here are the same canonical abbreviations used by the package’s validation and prefix-labeling layer; this section only depends on their observable output strings for auto-scaled results.

## Exact decimal arithmetic mode

Exact decimal arithmetic mode is the precision-preserving variant of the normal `convert_units` workflow. Callers use the same unit constants, source/target arguments, validation rules, and `(quantity, label)` return shape, but pass `exact=True` to receive the numeric quantity as a `decimal.Decimal` instead of a float-derived result.

### Component: Public exact-mode conversion API

**Import Path**: `from binary import convert_units`
**Alternative Import Path**: `from binary.core import convert_units`

`binary.__init__` re-exports `convert_units` unchanged, so the package-root import is part of the supported public API and must behave identically to `binary.core.convert_units`.

#### Function: `convert_units`

**Signature:**
```python
def convert_units(
    n: float,
    unit: int = BYTE,
    to: Optional[int] = None,
    si: bool = False,
    exact: bool = False
) -> Tuple[Union[float, Decimal], str]:
```

**Parameters:**
- `n`: input amount, normally an `int` or `float`, representing a count of `unit`.
- `unit`: source unit constant. Defaults to `BYTE`.
- `to`: optional target unit constant. When supplied, conversion is explicitly to this unit.
- `si`: controls binary-vs-decimal automatic scaling only when `to` is omitted; it does not affect explicit `to` conversions.
- `exact`: when `True`, arithmetic is performed with `decimal.Decimal` values derived from the decimal string form of `n`.

**Returns:**
A 2-tuple `(quantity, unit_label)`.
- With `exact=True`, `quantity` is a `decimal.Decimal` for the conversion result, including mathematically integral results.
- `unit_label` is unchanged from normal mode. For explicit `to=...` conversions, it is determined solely by the target unit: binary targets return IEC labels such as `'B'`, `'KiB'`, `'MiB'`, `'GiB'`, `'TiB'`, `'PiB'`, `'EiB'`, `'ZiB'`, or `'YiB'`; decimal targets return SI labels such as `'B'`, `'KB'`, `'MB'`, `'GB'`, `'TB'`, `'PB'`, `'EB'`, `'ZB'`, or `'YB'`.

**Raises:**
- `ValueError` if `unit` is not a supported unit constant, with message `"{value} is not a valid binary unit."` using the invalid `unit` value.
- `ValueError` if `to` is supplied but is not a supported unit constant, with message `"{value} is not a valid binary unit."` using the invalid `to` value.

### Component: Exact arithmetic behavior

When `exact=True`, the conversion uses the decimal value represented by `str(n)` as the starting quantity before applying unit multiplication and division. This preserves decimal input significance such as `3.14` instead of introducing the binary floating-point approximation of that value.

For explicit conversions, the effective numeric contract is:

```text
Decimal(str(n)) * unit / to
```

with the label chosen from the target unit. No formatting or normalization step is applied to remove trailing zeros from the resulting `Decimal`; the result keeps the exponent naturally produced by Decimal arithmetic.

Important observable examples:

```python
from decimal import Decimal
from binary import BinaryUnits, DecimalUnits, convert_units

convert_units(3.14, BinaryUnits.YB, BinaryUnits.YB, exact=True)
# (Decimal('3.14'), 'YiB')

convert_units(3.14, DecimalUnits.YB, DecimalUnits.YB, exact=True)
# (Decimal('3.14'), 'YB')

convert_units(3.14, DecimalUnits.YB, DecimalUnits.ZB, exact=True)
# (Decimal('3140.00'), 'ZB')

convert_units(3.14, DecimalUnits.YB, DecimalUnits.GB, exact=True)
# (Decimal('3140000000000000.00'), 'GB')
```

Thus same-unit exact conversions can return `Decimal('3.14')`, while decimal downscaling from `3.14` yottabytes to smaller SI units preserves `.00` where that is the natural Decimal result.

### Component: Relationship to the normal conversion workflow

Exact mode does not introduce separate unit-selection or label semantics. It shares the same validation, source-unit handling, cross-system conversion support, and automatic scaling behavior as `convert_units` in normal mode; only the numeric arithmetic and return type of the first tuple element change.

For explicit target conversions:
- `si` is ignored because `to` fully determines the target unit.
- Cross-system conversions remain valid, such as decimal source units to binary target units or binary source units to decimal target units.
- The returned label always describes the target unit, not the source unit and not the `si` flag.

When `to` is omitted, exact mode follows the usual automatic scaling rules documented for `convert_units`; the selected label is chosen by the normal binary/SI scaling logic, and the returned quantity remains a `Decimal` when `exact=True`.

## Unit validation and prefix labeling

This ability defines the validation and display-label contract around supported byte units: valid numeric unit constants map to canonical abbreviations, and `convert_units` rejects unsupported units while returning labels such as `KiB`, `MiB`, `GB`, and `YB` exactly.

### Component: Public prefix label mapping

#### Mapping: `PREFIXES`

**Import Path**: `from binary.core import PREFIXES`

**Shape:**
```python
PREFIXES: dict[int, str]
```

`PREFIXES` is the public mapping from supported integer unit constants to their canonical display strings. The keys are the same plain integer values exposed by `BinaryUnits`, `DecimalUnits`, and the package-level constants.

Required mappings:

| Unit value source | Label |
| --- | --- |
| `BinaryUnits.BYTE`, `BinaryUnits.B`, `DecimalUnits.BYTE`, `DecimalUnits.B` | `'B'` |
| `BinaryUnits.KIBIBYTE`, `BinaryUnits.KB` | `'KiB'` |
| `BinaryUnits.MEBIBYTE`, `BinaryUnits.MB` | `'MiB'` |
| `BinaryUnits.GIBIBYTE`, `BinaryUnits.GB` | `'GiB'` |
| `BinaryUnits.TEBIBYTE`, `BinaryUnits.TB` | `'TiB'` |
| `BinaryUnits.PEBIBYTE`, `BinaryUnits.PB` | `'PiB'` |
| `BinaryUnits.EXBIBYTE`, `BinaryUnits.EB` | `'EiB'` |
| `BinaryUnits.ZEBIBYTE`, `BinaryUnits.ZB` | `'ZiB'` |
| `BinaryUnits.YOBIBYTE`, `BinaryUnits.YB` | `'YiB'` |
| `DecimalUnits.KILOBYTE`, `DecimalUnits.KB` | `'KB'` |
| `DecimalUnits.MEGABYTE`, `DecimalUnits.MB` | `'MB'` |
| `DecimalUnits.GIGABYTE`, `DecimalUnits.GB` | `'GB'` |
| `DecimalUnits.TERABYTE`, `DecimalUnits.TB` | `'TB'` |
| `DecimalUnits.PETABYTE`, `DecimalUnits.PB` | `'PB'` |
| `DecimalUnits.EXABYTE`, `DecimalUnits.EB` | `'EB'` |
| `DecimalUnits.ZETTABYTE`, `DecimalUnits.ZB` | `'ZB'` |
| `DecimalUnits.YOTTABYTE`, `DecimalUnits.YB` | `'YB'` |

Binary short attribute names intentionally do not include the `i`, but their labels do: for example, `BinaryUnits.MB` is a valid binary unit value whose display label is `'MiB'`, not `'MB'`.

`BINARY_PREFIXES` and `DECIMAL_PREFIXES` are supporting label sets used to separate IEC and SI behavior internally. Their observable contract is the binary label family (`'B'`, `'KiB'`, …, `'YiB'`) and decimal label family (`'B'`, `'KB'`, …, `'YB'`); callers should rely on `PREFIXES` and `convert_units` for the public validation/labeling surface.

### Component: Catalog values as valid label keys

**Import Path**: `from binary import BinaryUnits, DecimalUnits`

`BinaryUnits` and `DecimalUnits` are package-root catalog objects whose attributes are plain integer byte multipliers. Those integer values are valid keys in `PREFIXES` and valid `unit`/`to` arguments for `convert_units`.

- Binary catalog attributes represent powers of `1024` and map to IEC labels ending in `iB` for all prefixed units.
- Decimal catalog attributes represent powers of `1000` and map to SI labels without `i`.
- The shared byte value is `1` in both catalogs and maps to `'B'`.

### Component: Validation and returned labels in `convert_units`

#### Function: `convert_units`

**Import Paths**:
- Canonical public import: `from binary import convert_units`
- Core import also supported: `from binary.core import convert_units`

**Signature:**
```python
def convert_units(
    n: float,
    unit: int = BYTE,
    to: Optional[int] = None,
    si: bool = False,
    exact: bool = False
) -> Tuple[Union[float, Decimal], str]: ...
```

**Validation contract:**
- `unit` must be one of the supported integer unit constants present in the label mapping. If not, raise `ValueError` with the exact message `"{value} is not a valid binary unit."`, where `{value}` is the invalid `unit` value.
- Explicit target conversion is selected only when `to` is truthy. For a truthy `to`, the target must also be a supported unit constant; otherwise raise `ValueError` with the exact message `"{value} is not a valid binary unit."`, where `{value}` is the invalid target value.
- Because explicit target validation occurs only in that truthy-target path, falsy `to` values such as `0` behave like an omitted target and use automatic scaling instead of raising the invalid-target error. All valid unit constants are positive integers, so valid targets are unaffected by this rule.

**Return-label contract:**
- The return value is always a two-item tuple `(quantity, label)`.
- For explicit target conversion, `label` is exactly `PREFIXES[to]`. Converting to `BinaryUnits.KB` returns `'KiB'`; converting to `DecimalUnits.KB` returns `'KB'`; converting to either byte value returns `'B'`.
- When no truthy target is supplied, automatic scaling returns labels from the binary family by default for binary input units, unless `si=True`; decimal/SI scaling returns labels from the decimal family. Threshold behavior for choosing among those labels is the same as the automatic human-readable scaling workflow.
- `exact=True` changes the numeric quantity type to `decimal.Decimal` but does not change validation or label strings.

Examples of the label contract:
```python
convert_units(1, BinaryUnits.YB, BinaryUnits.MB)  # (..., 'MiB')
convert_units(1, DecimalUnits.YB, DecimalUnits.GB)  # (..., 'GB')
convert_units(BinaryUnits.YB)  # (..., 'YiB')
convert_units(DecimalUnits.YB, si=True)  # (..., 'YB')
```

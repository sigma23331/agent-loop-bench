Implement the Python repository from scratch in `/workspace/vininfo` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`vininfo` is a Python VIN decoding library with an optional command-line interface for inspecting Vehicle Identification Numbers. It is built around a `Vin` object that validates and normalizes 17-character VINs, exposes the standard VIN sections (WMI, VDS, VIS), and turns a raw identifier into structured vehicle metadata such as manufacturer, region, country, model-year candidates, and checksum status.

Beyond basic decoding, the package includes a brand-aware detail layer for manufacturers whose VIN schemes are modeled in the repository. Built-in reference dictionaries map WMIs to brands or assemblers, and supported brand extractors add higher-level attributes such as model, body style, engine, plant, transmission, and serial number. The same annotation interface is used for both base VIN data and brand-specific details, which makes the library suitable for programmatic use as well as human-readable CLI output.

Major workflows in this repository include:
- **Core VIN parsing and validation** through the Python API, including checksum verification and privacy-friendly squish VIN generation.
- **Manufacturer and geography resolution** using bundled WMI, country, and region reference data.
- **Brand-specific detail extraction** for supported makes including Lada/AvtoVAZ, Nissan, Opel, Renault, Dafra, and Bajaj.
- **Console inspection commands** via the `vininfo` CLI to show decoded information or validate a VIN checksum.
- **Registry extension and maintenance** through base `Brand`/`Assembler`/`VinDetails` types and a utility for merging additional WMI mappings.

## VIN parsing and validation

The core parsing workflow is provided by `src.vininfo.toolbox.Vin`, exposed publicly as `vininfo.Vin`. A `Vin` instance normalizes and validates a 17-character VIN, exposes the standard WMI/VDS/VIS sections, derives simple year and anonymized-pattern values, and carries the minimal state used by manufacturer/detail decoding.

### Component: Public VIN object

#### Class: `src.vininfo.toolbox.Vin`

**Import Path**: `from vininfo import Vin` (canonical public import)

**Signature:**
```python
class Vin(Annotatable):
    annotate_titles: ClassVar[dict[str, str]]

    def __init__(self, num: str): ...
    @classmethod
    def validate(cls, num: str) -> str: ...
    def __str__(self) -> str: ...
    def verify_checksum(self, *, check_year: bool = True) -> bool: ...

    @property
    def wmi(self) -> str: ...
    @property
    def vds(self) -> str: ...
    @property
    def vis(self) -> str: ...
    @property
    def years_code(self) -> str: ...
    @property
    def years(self) -> list[int]: ...
    @property
    def squish_vin(self) -> str: ...

    @property
    def assembler(self): ...
    @property
    def brand(self): ...
    @property
    def manufacturer(self) -> str: ...
    @property
    def manufacturer_is_small(self) -> bool: ...
    @property
    def region_code(self) -> str: ...
    @property
    def region(self) -> str | None: ...
    @property
    def country_code(self) -> str: ...
    @property
    def country(self) -> str | None: ...
```

**Construction and stored state:**
- `Vin(num)` calls `validate(num)` first and stores the returned normalized VIN string as `self.num`.
- `str(vin)` returns `vin.num` exactly.
- After construction, `vin.details` exists. It is either a brand-specific details extractor instance or `None`; when candidate extractors are tried but none selects a brand, it may hold the last attempted extractor.
- During construction the object resolves `assembler`, iterates over `assembler.brands`, wraps any plain string candidate as a brand-like object, instantiates a candidate extractor when present, and selects the first candidate whose decoded `model` is supported and has a non-empty `.name`.
- The selected brand is stored only when such a candidate is found. Therefore `src.vininfo.toolbox.Vin.brand` is safe for VINs with a selected brand; for a VIN where no selected-brand state was created, accessing `brand` can raise `AttributeError` rather than returning a fallback. `manufacturer`, `assembler`, `country`, and `region` do not depend on that selected-brand state.
- `Vin` inherits annotation behavior and defines core annotation fields for `manufacturer`, `region`, `country`, and `years`; annotation formatting is covered by the structured annotation contract.

**Validation contract:**
- `validate(num: str) -> str` normalizes with `strip().upper()` before validation, so lowercase VIN input is accepted if its uppercase form is otherwise valid.
- The normalized value must be exactly 17 characters. Wrong length raises `ValidationError` with the exact message `VIN number requires 17 chars ({num_len} given)`, where `{num_len}` is the normalized string length.
- The normalized value must match the VIN character set `A-H`, `J-N`, `P`, `R-Z`, and digits `0-9`; `I`, `O`, `Q`, punctuation, whitespace within the 17 characters, and other invalid symbols are rejected.
- Invalid characters raise `ValidationError` with the exact message `VIN number must only contain alphanumeric symbols except 'I', 'O', and 'Q' `, including the trailing space.
- The public exception is available as `vininfo.ValidationError`.

### Component: VIN section accessors and simple derived values

These properties are direct slices or simple derivations from the normalized `self.num` string.

- `src.vininfo.toolbox.Vin.wmi -> str`: first 3 characters, `self.num[:3]`.
- `src.vininfo.toolbox.Vin.vds -> str`: characters 4 through 9, `self.num[3:9]`.
- `src.vininfo.toolbox.Vin.vis -> str`: characters 10 through 17, `self.num[9:17]`.
- `src.vininfo.toolbox.Vin.years_code -> str`: first character of `vis`, i.e. VIN position 10.
- `src.vininfo.toolbox.Vin.squish_vin -> str`: privacy-friendly pattern VIN formed as positions 1-8 plus positions 10-11, equivalent to `self.num[:8] + self.num[9:11]`; for example, `KF1SF08WJ8B257338` produces `KF1SF08W8B`.

#### `src.vininfo.toolbox.Vin.years`

**Returns:** `list[int]`

Decodes the VIN model-year code using the fixed 30-symbol table `ABCDEFGHJKLMNPRSTVWXY123456789`, with table index `0` corresponding to year `1980`. The initial candidate is `1980 + table.index(years_code)`. Additional candidates are appended by adding 30 years while the next candidate is `<= current UTC year + 1`; the final list is sorted descending. Representative outputs include `J -> [2018, 1988]`, `C -> [2012, 1982]`, `S -> [2025, 1995]`, `T -> [2026, 1996]`, and `5 -> [2005]`. The property relies on prior VIN validation; it does not add a separate guard around the table lookup.

### Component: Checksum verification

#### Method: `src.vininfo.toolbox.Vin.verify_checksum`

**Signature:**
```python
def verify_checksum(self, *, check_year: bool = True) -> bool: ...
```

**Parameters:**
- `check_year` (`bool`, keyword-only, default `True`): when true, immediately returns `False` if the model-year code (`self.vis[0]`) is one of `U`, `Z`, or `0`.

**Returns:** `bool`; checksum failures return `False` and do not raise.

**Behavior:**
- Operates on the already-normalized `self.num`.
- Uses the transliteration values `A=1, B=2, C=3, D=4, E=5, F=6, G=7, H=8, J=1, K=2, L=3, M=4, N=5, P=7, R=9, S=2, T=3, U=4, V=5, W=6, X=7, Y=8, Z=9`; numeric characters use their integer value.
- Uses positional weights `(8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)`.
- Computes the weighted sum modulo `11`; remainder `10` is represented as check digit `X`, otherwise the decimal remainder is stringified.
- Compares the computed check digit against VIN position 9, exposed as `self.vds[5]`.
- With `check_year=False`, a VIN that would fail only the `U`/`Z`/`0` year-code precheck can still return `True`; `WBA71DC010CH14720` is such a case.

### Component: Minimal manufacturer and geography fields exposed by `Vin`

These properties support the parsing object’s basic identity and location metadata. The returned assembler/brand-like objects expose at least `.manufacturer`, `.brands` for assembler iteration, and string formatting as `Title (manufacturer)`; examples include `Dafra (Dafra)`, `Bajaj (Bajaj)`, `Opel (Opel/Vauxhall)`, `Renault (Renault)`, and `Lada (AvtoVAZ)`.

- `src.vininfo.toolbox.Vin.assembler`: resolves the WMI registry by exact 3-character WMI first, then a 2-character fallback. Plain string registry values are wrapped as brand-like objects. Missing registry entries return an unsupported-brand object whose manufacturer string is `UnsupportedBrand` and whose `.brands` can still be iterated.
- `src.vininfo.toolbox.Vin.brand`: returns the selected brand object when construction selected one; if selected-brand state exists but is `None`, the fallback object is unsupported-brand. If the state was never created because no extractor selected a brand, accessing this property can raise `AttributeError`.
- `src.vininfo.toolbox.Vin.manufacturer -> str`: returns `self.assembler.manufacturer`; unsupported WMIs therefore report `UnsupportedBrand`.
- `src.vininfo.toolbox.Vin.manufacturer_is_small -> bool`: `True` exactly when the third WMI character is `9`.
- `src.vininfo.toolbox.Vin.region_code -> str`: first WMI character.
- `src.vininfo.toolbox.Vin.region -> str | None`: maps `region_code` through grouped region-prefix data and returns `None` when no group matches.
- `src.vininfo.toolbox.Vin.country_code -> str`: first two WMI characters.
- `src.vininfo.toolbox.Vin.country -> str | None`: direct lookup of `country_code` in the country map; unknown prefixes return `None`.

## Manufacturer, region, and country identification

This ability uses a successfully constructed `Vin` object to resolve the VIN's WMI into manufacturer identity and prefix-based geography. These properties assume the constructor has already normalized and validated a 17-character VIN; they do not repeat validation themselves.

### Component: Public VIN identity access

**Import Path**: `from vininfo import Vin`

#### Class: `Vin`

**Relevant signature:**
```python
class Vin:
    def __init__(self, num: str): ...

    @property
    def wmi(self) -> str: ...
    @property
    def assembler(self): ...
    @property
    def brand(self): ...
    @property
    def manufacturer(self) -> str: ...
    @property
    def manufacturer_is_small(self) -> bool: ...
    @property
    def region_code(self) -> str: ...
    @property
    def region(self) -> str | None: ...
    @property
    def country_code(self) -> str: ...
    @property
    def country(self) -> str | None: ...
```

**Manufacturer resolution contract:**
- `wmi` returns the first 3 characters of the normalized VIN.
- `assembler` resolves the WMI through the bundled WMI registry using exact 3-character lookup first, then a 2-character fallback using `wmi[:2]`.
- If the registry value is a plain manufacturer string, `assembler` is returned as a brand-like object whose `.manufacturer` is that string. For example, a Suzuki WMI yields `manufacturer == 'Suzuki'` and `str(vin.assembler) == 'Brand (Suzuki)'`.
- If no WMI entry is found, `assembler` is an unsupported-brand object with `.manufacturer == 'UnsupportedBrand'`; `manufacturer` therefore returns `'UnsupportedBrand'` rather than raising.
- `manufacturer` is exactly `vin.assembler.manufacturer`.
- `manufacturer_is_small` returns `True` when the third WMI character is `'9'`, and `False` otherwise.

The objects returned by `assembler` and, when available, `brand` only need the following public schema for this ability: a `.manufacturer` string, a `.brands` iterable of candidate brand entries for brand detection, an optional `.extractor`, and `str(obj)` formatted as `"{title} ({manufacturer})"` where `title` is the object's class-style title.

### Component: Brand selection and detail state

`Vin` also tries to identify the marketed brand by probing the candidate entries exposed by `vin.assembler.brands`. Candidate entries may already be brand-like objects or may be plain strings; plain strings are treated as simple brand-like entries with no detail extractor unless otherwise configured.

After construction, every valid `Vin` instance has a public `details` attribute. Its value is either a brand-specific details object selected during brand probing, or `None` when no extractor was tried or no extractor produced an identified model.

The `brand` property is only safe after brand probing has selected a brand. A brand is selected when a candidate with an extractor produces a details object whose `model` detail is truthy and has a non-empty `.name`; the selected details object is exposed as `vin.details`. For VINs that resolve only to a plain manufacturer string or to an unsupported WMI, no selected brand is established; accessing `vin.brand` in that state raises the normal missing-attribute error `AttributeError: 'Vin' object has no attribute '_brand'`. Do not substitute a fallback `UnsupportedBrand` value for `brand` in this missing-selection case.

Representative selected-brand string forms include:
- `Lada (AvtoVAZ)` for an AvtoVAZ/Lada VIN such as prefix `XTA`.
- `Renault (Renault)` for prefix `VF1`.
- `Opel (Opel/Vauxhall)` for prefix `W0L`.
- `Nissan (Nissan)` for prefix `5N1`.
- `Bajaj (Bajaj)` or `Dafra (Dafra)` for supported motorcycle WMIs, depending on the WMI and decoded model.

### Component: Region and country resolution

Geographic properties are derived from the WMI prefix only:
- `region_code` returns `vin.wmi[0]`.
- `country_code` returns `vin.wmi[0:2]`.
- `region` scans the grouped region map and returns the first region whose group contains `region_code`; it returns `None` if no group contains the code.
- `country` performs a flat 2-character country-code lookup and returns `None` for unknown prefixes.

The grouped region map has these user-visible results:
- `A`, `B`, `C` -> `Africa`
- `J`, `K`, `L`, `M`, `N`, `P`, `R` -> `Asia`
- `S`, `T`, `U`, `V`, `W`, `X`, `Y`, `Z` -> `Europe`
- `1`, `2`, `3`, `4`, `5`, `7` -> `North America`
- `6` -> `Oceania`
- `8`, `9` -> `South America`

Representative country/manufacturer outcomes include:
- `XTA...`: `region == 'Europe'`, `country == 'Russia'`, `manufacturer == 'AvtoVAZ'`.
- `VF1...`: `region == 'Europe'`, `country == 'France'`, `manufacturer == 'Renault'`.
- `W0L...`: `region == 'Europe'`, `country == 'Germany'`, `manufacturer == 'Opel/Vauxhall'`.
- `5N1...`: `region == 'North America'`, `country == 'United States'`, `manufacturer == 'Nissan'`.
- `92T...` and `95V...`: `country == 'Brazil'`; `MD2...`: `country == 'India'`.
- Unknown geography, such as country code `20`, yields `country is None` while region may still be resolved from the first character.

## Model year and checksum decoding

This ability is provided by the core `Vin` object: it decodes the VIN position-10 model-year code into candidate years and verifies the VIN position-9 check digit. Both operations use the already validated, stripped, uppercased 17-character VIN stored on the instance, so lowercase input is normalized before either year or checksum logic runs.

### Component: Public VIN year and checksum surface

**Import Path**: `from vininfo import Vin` (canonical public import). The owning class is also available as `vininfo.toolbox.Vin` inside the package.

#### Class: `vininfo.toolbox.Vin`

**Relevant signatures:**
```python
class Vin:
    def __init__(self, num: str): ...

    @property
    def years_code(self) -> str: ...

    @property
    def years(self) -> list[int]: ...

    def verify_checksum(self, *, check_year: bool = True) -> bool: ...
```

**State invariant:** construction validates and normalizes `num`; these members operate on `self.num`, not on the raw constructor argument.

### Component: Model-year code decoding

`years_code` returns the first character of `vis`, which is VIN position 10.

`years` returns possible model years for that code as `list[int]`, newest first. The year-code table is exactly:

```text
ABCDEFGHJKLMNPRSTVWXY123456789
```

The first table entry maps to 1980, and codes repeat every 30 years. Starting from the first year for the code, additional candidates are included only while the next 30-year candidate is `<= current UTC year + 1`; the final result is sorted in descending order.

Representative behavior:
- `Vin('XTAGFK330JY144213').years_code == 'J'` and `years == [2018, 1988]`
- `Vin('5N1NJ01CXST000001').years_code == 'S'` and `years == [2025, 1995]`
- `Vin('W0LPC6DB3CC123456').years_code == 'C'` and `years == [2012, 1982]`
- `Vin('VF14SRAP451234567').years_code == '5'` and `years == [2005]`

The property expects `years_code` to be present in the table. VIN characters such as `U`, `Z`, and `0` may pass general VIN character validation but are not valid model-year table entries; accessing `years` for such a code raises the normal table-lookup `ValueError`.

### Component: Check digit verification

#### Method: `Vin.verify_checksum`

**Signature:**
```python
def verify_checksum(self, *, check_year: bool = True) -> bool: ...
```

**Parameters:**
- `check_year` (`bool`, keyword-only, default `True`): when enabled, enforce the model-year-code precheck before comparing the checksum.

**Returns:**
- `bool`: `True` when the VIN passes the implemented check-digit rules; `False` for checksum mismatch or default year-code rejection. The method does not raise for a failed checksum.

**Behavior contract:**
- With `check_year=True`, a year code of `U`, `Z`, or `0` causes an immediate `False` result before checksum comparison.
- With `check_year=False`, that year-code precheck is skipped. For `Vin('WBA71DC010CH14720')`, `verify_checksum(check_year=False)` returns `True`, while `verify_checksum()` returns `False`.
- Transliteration uses the standard VIN values:
  - `A=1, B=2, C=3, D=4, E=5, F=6, G=7, H=8`
  - `J=1, K=2, L=3, M=4, N=5, P=7, R=9`
  - `S=2, T=3, U=4, V=5, W=6, X=7, Y=8, Z=9`
  - numeric characters use their integer value.
- Positional weights are exactly:
  ```python
  (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
  ```
- The weighted sum is reduced modulo 11. Remainder `10` represents check digit `'X'`; any other remainder is compared as its decimal string.
- The computed check digit is compared to VIN position 9, exposed by this class as `self.vds[5]`.

Representative behavior:
- `Vin('1M8GDM9AXKP042788').verify_checksum()` returns `True`.
- `Vin('1M8GDM9AyKP042788').verify_checksum()` returns `False`; the lowercase `y` is normalized to uppercase during construction before verification.
- Some valid manufacturer VINs may still return `False`, because not every manufacturer follows the VIN checksum convention.

### Component: Downstream year-sensitive decoding dependency

Some brand-specific detail decoders reuse `Vin.years` when a model code has different meanings in different model-year ranges, notably Brazilian Bajaj decoding. The supporting helper `candidate_by_year_model_mapping` merges candidate dictionaries for all matching year ranges: range keys are expected in `'start-end'` form with either side optionally empty, `'-'` is unconditional, open-ended ranges extend through at least the current UTC year plus one, and later matching ranges override earlier keys on conflict. Malformed range keys are not given special recovery behavior.

Correct `Vin.years` ordering/content and this later-wins merge behavior are necessary for year-sensitive model names such as Bajaj `A92`/`A36` variants to resolve consistently.

## Structured VIN annotation output

Structured annotation is the shared display contract for decoded VIN data. The public workflow usually reaches it through `vininfo.Vin.annotate()` for basic VIN metadata and through `vin.details.annotate()` for brand-specific details; both rely on the same supporting base behavior implemented by `src.vininfo.common.Annotatable` and `src.vininfo.common.Annotatable.annotate`.

### Component: Shared annotation behavior

#### Supporting class: `src.vininfo.common.Annotatable`

`Annotatable` is the common base for annotation-capable objects. It is not exported from the top-level `vininfo` package, but compatible implementations should preserve this base class and its inherited behavior because `Vin` and detail decoders depend on it.

**Signature:**
```python
class Annotatable:
    annotate_titles: ClassVar = {}
    def annotate(self) -> dict[str, Any]: ...
```

**Method contract: `src.vininfo.common.Annotatable.annotate`**
- Reads `self.annotate_titles`, a mapping of internal attribute names to human-readable output labels.
- For each `(attribute_name, label)` pair, obtains the attribute from the instance using normal attribute lookup.
- Skips an entry only when the attribute is absent. Existing falsey values are still included: `None` becomes `'None'`, `''` remains `''`, `0` becomes `'0'`, and falsey wrapper objects are still stringified.
- If the obtained value is a `list`, each element is individually stringified and the elements are joined with `', '`.
- All non-list values use normal string conversion; there is no special-case logic for detail wrappers, mappings, or other custom objects.
- Returns a plain `dict`, not an `OrderedDict`. Its insertion order is deterministic because entries are sorted alphabetically by output label, i.e. by the returned dictionary keys rather than by the internal attribute names.
- The method does not perform VIN validation and does not raise custom annotation errors for missing fields.

### Component: Base VIN annotations

**Import Path:** `from vininfo import Vin`

#### Class: `vininfo.Vin`

`Vin` inherits `Annotatable`; the user-facing annotation entry point is the inherited `annotate()` method.

**Signature:**
```python
class Vin(Annotatable):
    def annotate(self) -> dict[str, str]: ...
```

**Annotation schema:**
`Vin.annotate_titles` must map these exact attributes to labels:

| Attribute | Output label |
| --- | --- |
| `manufacturer` | `Manufacturer` |
| `region` | `Region` |
| `country` | `Country` |
| `years` | `Years` |

`Years` is taken from `Vin.years`, so it preserves that property’s descending year order before list formatting. For example:

```python
Vin('XTAGFK330JY144213').annotate() == {
    'Country': 'Russia',
    'Manufacturer': 'AvtoVAZ',
    'Region': 'Europe',
    'Years': '2018, 1988',
}
```

The returned object is a normal dictionary whose key order is `Country`, `Manufacturer`, `Region`, `Years` because those labels are alphabetically sorted.

### Component: Brand-specific detail annotations

Brand-specific detail objects also inherit the same `Annotatable` behavior through the base detail decoder type. Callers usually obtain them as `vin.details` after constructing a supported `Vin`.

**Annotation schema for detail decoders:**
Detail annotation-capable decoders use these exact field labels:

| Attribute | Output label |
| --- | --- |
| `body` | `Body` |
| `engine` | `Engine` |
| `model` | `Model` |
| `plant` | `Plant` |
| `transmission` | `Transmission` |
| `serial` | `Serial` |

These attributes are descriptor-backed detail values in the built-in decoders. Annotation does not inspect whether such a value is truthy or supported; it includes the field whenever attribute access succeeds and then applies normal string conversion. Therefore unsupported-but-present base detail fields can still appear as empty-string annotations, while decoded detail wrappers display whatever their own string form provides. In the built-in wrapper behavior, display prefers the decoded name and falls back to the raw code.

For example, the Lada details attached to `Vin('XTAGFK330JY144213')` annotate as:

```python
{
    'Body': 'Station Wagon, 5-Door',
    'Engine': '21179',
    'Model': 'Vesta',
    'Plant': 'Izhevsk',
    'Serial': '144213',
    'Transmission': 'Manual, 5-Gear (Renault JH3 514)',
}
```

### Component: Consumers of annotation output

Reporting and CLI-style consumers should iterate over `.annotate().items()` from the base `Vin` object and, when available, from `vin.details`. Because sorting is part of the shared annotation contract, consumers should not need to re-sort labels to get stable display order.

## Brand-specific detail extraction

Brand-specific detail extraction is reached through a validated `Vin` object. When the VIN's WMI resolves to a supported brand or shared assembler, `vininfo` attaches a decoder object to `vin.details`; that decoder exposes higher-level vehicle fields such as model, body, engine, plant, transmission, and serial number.

### Component: Public entry point on `Vin`

**Import Path**: `from vininfo import Vin`

#### Class: `vininfo.toolbox.Vin`

**Signature:**
```python
class Vin:
    def __init__(self, num: str): ...
```

**Detail attachment behavior:**
- `details` is an attribute populated during `Vin.__init__`, not a method.
- The constructor iterates over candidate brands from `self.assembler.brands`. Candidates may be brand objects or plain strings; string candidates are treated as brands with no extractor unless an extractor is otherwise provided.
- For each candidate with an extractor, the extractor is instantiated with the current `Vin` object and becomes the latest attempted `details` object.
- The active `vin.brand` is updated only when the attempted details object has a supported `model` and `model.name` is truthy; iteration then stops.
- If no extractor is attempted, `vin.details` is `None`. If one or more extractors are attempted but none satisfies the model-name rule, `vin.details` is still the last attempted decoder instance even though brand selection did not succeed.

### Component: Runtime contract of `vin.details`

A details object represents a manufacturer-specific decoder. It stores the source VIN and exposes the standard instance attributes `model`, `body`, `engine`, `plant`, `transmission`, and `serial`. These attributes are descriptor-backed fields; the documented contract is for instance access through `vin.details.<field>`. Class-level descriptor access is not a supported public API and need not behave like a conventional descriptor return of itself.

Each field access returns a fresh wrapper-like object with:
- `code`: the raw code extracted from the VIN, or `''` when the field has no VIN code source.
- `name`: the decoded value, usually `str`, sometimes `list[str]`, or `None` when no mapping applies.
- `bool(field)`: truthy when the field is considered supported. A field with a configured VIN source is truthy even if its code has no decoded name; a constant decoded field is truthy when it has a decoded name.
- `str(field)`: returns the decoded `name` when truthy, otherwise the raw `code`. Because some built-in mappings use list-valued names, list-valued fields should be read through `.name`; they are not comma-joined by this wrapper contract.

Unsupported base fields have the exact observable shape `code == ''`, `name is None`, `bool(field) is False`, and string form `''`. This is the behavior used for unsupported engines/transmissions on motorcycle decoders and for Renault engine data.

Detail annotations use the shared annotation layer described elsewhere. For detail fields whose wrapper string form is a string, labels are `Body`, `Engine`, `Model`, `Plant`, `Serial`, and `Transmission`, sorted alphabetically. Do not assume list-valued detail names are converted to comma-separated annotation text.

### Component: Built-in decoder behaviors

The package includes built-in decoder classes named `AvtoVazDetails`, `NissanDetails`, `OpelDetails`, `RenaultDetails`, `DafraDetails`, and `BajajDetails`. They are selected through the brand objects associated with WMI registry entries; normal callers access them through `Vin(...).details`.

- **Lada / AvtoVAZ**: uses fixed VDS/VIS positions. For `XTAGFK330JY144213`, the selected brand is `Lada (AvtoVAZ)` and details are: model code `F` / name `Vesta`, body `K` / `Station Wagon, 5-Door`, engine `3` / `21179`, transmission `3` / `Manual, 5-Gear (Renault JH3 514)`, plant `Y` / `Izhevsk`, serial `144213`.
- **Nissan**: uses fixed positions and preserves ambiguous decoded values as lists. For `5N1NJ01CXST000001`, details include model `J` / `Maxima`, body `1` / `['Sedan, 4-Door', 'Standard Body Truck']`, engine `N` / `VH45DE`, plant `T` / `['Tochigi', 'Oppama']`, serial `000001`.
- **Opel**: decodes the engine with a model-dependent engine table. For `W0LPC6DB3CC123456`, details include model `P` / `['Astra J', 'Zafira C']`, body `6` / `Hatchback, 5-Door`, engine `B` / `A14XER100HP`, plant `C` / `Yelabuga`, serial `123456`.
- **Renault**: decodes model, body, plant, transmission, and serial, but has no engine data in the built-in decoder. For `VF14SRAP451234567`, details include model `S` / `['Logan', 'Sandero', 'Duster', 'Dokker', 'Lodgy']`, body `4` / `Sedan, 4-Door`, plant `P` / `Mexico`, transmission `4` / `Manual, 5-Gears`, serial `1234567`; `details.engine` is falsy with empty code.
- **Dafra**: motorcycle decoder with model codes `CA -> Speed 150` and `CB -> Kansas 150`; body is a constant motorcycle field with `code == ''` and `name == 'Motorcycle'`; plant code `M` decodes to `Manaus`; serial comes from the VIS after the plant character.
- **Bajaj**: motorcycle decoder with constant body `Motorcycle`, unsupported engine/transmission fields, WMI-sensitive model mappings, and WMI-sensitive plant mappings. `MD2` plant codes include `C -> Chakan`; Brazilian/Dafra-assembled Bajaj cases use `M -> Manaus`.

### Component: Shared WMI and year-sensitive cases

For shared WMI `95V`, the assembler is `Dafra (Dafra)` but the selected brand depends on the model pattern. VDS prefixes `CA` and `CB` resolve to Dafra details (`Speed 150`, `Kansas 150`). VDS prefixes `2A1`, `2B1`, and `3B1` resolve to Bajaj details (`Dominar 160`, `Dominar 200`, `Dominar 400`) while preserving the Dafra assembler/manufacturer metadata.

For Brazilian Bajaj WMI `92T`, model decoding starts from the common Bajaj mappings `A92 -> Dominar 160`, `A36 -> Dominar 200`, `A67 -> Dominar 400`, and `B65 -> Dominar 250`. Year-range overrides are merged in when any candidate year from `vin.years` falls in the override range; the override replaces the common value for the same model code. In the current mappings, candidate years including 2026 make `A92 -> Dominar NS160` and `A36 -> Dominar NS200`, while `C41 -> Pulsar N150` is available unconditionally for `92T`.

For Indian Bajaj WMI `MD2`, common Bajaj mappings are used together with `B54 -> Pulsar N160` and `B97 -> Pulsar N250`, and tested Indian cases use plant code `C -> Chakan`.

## Supported manufacturer decoders

`vininfo` ships a built-in catalog of manufacturer-specific detail decoders. Public users normally reach these decoders through `Vin.details` after constructing a validated `Vin`, while the decoder classes themselves are also exported from the `vininfo.details` package.

### Component: Public entry points and decoder attachment

**Import Path**: `from vininfo import Vin` (primary public entry point)

```python
class Vin:
    def __init__(self, num: str): ...
```

A `Vin` instance resolves its WMI to an assembler/brand and then tries the candidate brands exposed by that assembler. For each candidate brand that has a detail extractor, the extractor is instantiated with the current `Vin` object. Brand selection requires both conditions to be true: the instantiated details object has a truthy `model` detail, and `details.model.name` is truthy.

`vin.details` is assigned to the most recently instantiated extractor. Therefore it is `None` only when no candidate extractor was instantiated at all; a partially decoded VIN may still expose a details object even if no candidate produced a recognized model name. Shared assemblers such as Dafra provide multiple candidate brands, and selection is based on whichever candidate decoder can identify a model, not on treating the first candidate as automatically successful.

**Public decoder exports**: `from vininfo.details import AvtoVazDetails, BajajDetails, DafraDetails, NissanDetails, OpelDetails, RenaultDetails`

```python
class AvtoVazDetails(VinDetails): ...
class NissanDetails(VinDetails): ...
class OpelDetails(VinDetails): ...
class RenaultDetails(VinDetails): ...
class DafraDetails(VinDetails): ...
class BajajDetails(VinDetails): ...
```

Each exported decoder is constructible with the owning `Vin` object through the shared `VinDetails` constructor shape:

```python
def __init__(self, vin: Vin): ...
```

### Component: Shared exposed detail values

Decoder attributes such as `model`, `body`, `engine`, `plant`, `transmission`, and `serial` return wrapper-like detail values with this user-visible schema:

- `code: str` — the raw code extracted from the VIN section, or `''` when the field has no VIN code source.
- `name: str | list[str] | None` — the decoded value. Several mappings intentionally preserve ambiguity as a list, for example Nissan body/plant, Opel model, and Renault model.
- Truthiness indicates whether the field is supported: a field is truthy when it has a VIN code source or a decoded/constant name. If a code source exists but the mapping misses, the detail remains truthy with `name is None`. If no source exists and no constant name is supplied, it is falsy with `code == ''`.
- The scalar string form prefers the decoded name and falls back to the code. Decoder implementations must not collapse list-valued `.name` values into comma-separated strings; list handling belongs to the shared annotation layer.

Unsupported fields still exist. Renault, Dafra, and Bajaj leave some base fields such as `engine` and/or `transmission` unsupported, so callers can access them and receive falsy detail values rather than missing attributes. Constant motorcycle body decoding is the opposite case: `body.code == ''`, `body.name == 'Motorcycle'`, and the field is truthy.

### Component: Passenger-car decoders

#### `AvtoVazDetails` / Lada

Used by the Lada brand for AvtoVAZ VINs. It decodes fixed VDS/VIS positions:

- `model` from VDS index 1; includes `A -> 'XRAY'`, `F -> 'Vesta'`.
- `body` from VDS index 2; includes `B -> 'Hatchback, 5-Door'`, `K -> 'Station Wagon, 5-Door'`, `L -> 'Sedan, 4-Door'`.
- `engine` from VDS index 3; includes `1 -> '21129'`, `2 -> '11189'`, `3 -> '21179'`, `4 -> 'H4M'`, `A -> '21129 CNG'`.
- `transmission` from VDS index 4; includes `1 -> 'Manual, 5-Gear (VAZ 21807)'`, `2 -> 'Semi-automatic, 5-Gear (VAZ 21827)'`, `3 -> 'Manual, 5-Gear (Renault JH3 514)'`.
- `plant` from VIS index 1; `0 -> 'Tolyatti'`, `Y -> 'Izhevsk'`.
- `serial` from VIS index 2 through the end.

Representative contract: `XTAGFK330JY144213` resolves to brand `Lada (AvtoVAZ)` with model `F/Vesta`, body `K/Station Wagon, 5-Door`, engine `3/21179`, transmission `3/Manual, 5-Gear (Renault JH3 514)`, plant `Y/Izhevsk`, and serial `144213`.

#### `NissanDetails`

Decodes Nissan vehicles from fixed positions: model from VDS index 1, body from VDS index 3, engine from VDS index 0, plant from VIS index 1, and serial from VIS index 2 onward. Mapping values may be strings or lists and must be preserved as such. For `5N1NJ01CXST000001`, the observable details are model `J/Maxima`, body `1/['Sedan, 4-Door', 'Standard Body Truck']`, engine `N/VH45DE`, plant `T/['Tochigi', 'Oppama']`, and serial `000001`.

#### `OpelDetails`

Decodes Opel/Vauxhall vehicles with model from VDS index 0, body from VDS index 2, plant from VIS index 1, and serial from VIS index 2 onward. Engine decoding depends on the decoded model code: the engine code is read from VDS index 4 and looked up in the engine table associated with `details.model.code`. Unknown model/engine combinations do not raise; they produce a detail value with the extracted engine code and no decoded name. For `W0LPC6DB3CC123456`, details include model `P/['Astra J', 'Zafira C']`, body `6/Hatchback, 5-Door`, engine `B/A14XER100HP`, plant `C/Yelabuga`, and serial `123456`.

#### `RenaultDetails`

Decodes Renault model from VDS index 1, body from VDS index 0, plant from VDS index 4, transmission from VDS index 5, and serial from VIS index 1 onward. It does not define an engine mapping, so `details.engine` remains the inherited unsupported field with `code == ''` and falsy truthiness. For `VF14SRAP451234567`, details include model `S/['Logan', 'Sandero', 'Duster', 'Dokker', 'Lodgy']`, body `4/Sedan, 4-Door`, plant `P/Mexico`, transmission `4/Manual, 5-Gears`, and serial `1234567`.

### Component: Motorcycle decoders

#### `DafraDetails`

Decodes Dafra motorcycles for WMI `95V` when the Dafra model table matches. Model is read from the first two VDS characters, with `CA -> 'Speed 150'` and `CB -> 'Kansas 150'`. Body is always the constant motorcycle body (`code == ''`, `name == 'Motorcycle'`). Plant uses VIS index 1 with `M -> 'Manaus'`, and serial is VIS index 2 onward. Engine and transmission remain inherited unsupported fields. Example `95VCB1K589M017683` resolves to brand `Dafra (Dafra)`, model `CB/Kansas 150`, plant `M/Manaus`, and serial `017683`.

#### `BajajDetails`

Decodes Bajaj motorcycles for WMI `95V`, `92T`, and `MD2`. Model is read from the first three VDS characters; body is the constant motorcycle body; plant is read from VIS index 1; serial is VIS index 2 onward. Engine and transmission remain inherited unsupported fields.

WMI-specific model and plant rules:

- `95V` represents Bajaj models assembled by Dafra: `2A1 -> 'Dominar 160'`, `2B1 -> 'Dominar 200'`, `3B1 -> 'Dominar 400'`; plant `M -> 'Manaus'`.
- `92T` represents Brazil. Start with the common Bajaj mapping `A92 -> 'Dominar 160'`, `A36 -> 'Dominar 200'`, `A67 -> 'Dominar 400'`, `B65 -> 'Dominar 250'`; then overlay unconditional additions such as `C41 -> 'Pulsar N150'` and year-sensitive updates based on `Vin.years`. When any candidate year falls in the open-ended `2026-` range, `A92` becomes `Dominar NS160` and `A36` becomes `Dominar NS200`. Plant defaults to `M -> 'Manaus'`.
- `MD2` represents India. It uses the common Bajaj mapping plus `B54 -> 'Pulsar N160'` and `B97 -> 'Pulsar N250'`; plant codes are `C -> 'Chakan'`, `W -> 'Waluj'`, and `P -> 'Pant Nagar'`.

Bajaj Brazil decoding depends on the core `Vin.years` contract: the year-code decoder returns all candidate model years in descending order up to the current UTC year plus one, and any overlapping candidate year can activate a year-sensitive mapping overlay.

## Brand and assembler extension model

The extension model connects WMI registry entries to manufacturer identity objects and, when available, to manufacturer-specific `VinDetails` extractors. A WMI may resolve to a simple manufacturer name, a single `Brand`, or an `Assembler` that offers multiple candidate brands; detail extractors then expose standard decoded fields through descriptor-backed attributes.

### Component: Manufacturer identity objects

#### Class: `src.vininfo.common.Brand`

**Import Path**: `from src.vininfo.common import Brand`
**Also supported in an installed package**: `from vininfo.common import Brand`

**Signature:**
```python
class Brand(Assembler):
    extractor: type[VinDetails] | None = None

    def __init__(self, manufacturer: str | None = None): ...  # inherited

    @property
    def brands(self) -> set[Brand]: ...
```

`src.vininfo.common.Brand` represents a single marketed brand and inherits all construction and string behavior from `Assembler`; it does not define a custom `__init__`. The only constructor argument is `manufacturer`, which defaults to the instance `title` when omitted.

Key behavior:
- `extractor` is a class attribute, defaulting to `None`. Brand subclasses set it to a `VinDetails` subclass to enable detailed decoding.
- `brands` returns a one-item set containing `self`, so a single brand can be handled like a multi-brand assembler.
- The inherited `title` property returns `self.__class__.__name__`.
- The inherited string form is exactly `"{title} ({manufacturer})"`.
- A plain `Brand('BMW')` therefore stringifies as `Brand (BMW)`, while a subclass instance such as `Nissan()` stringifies as `Nissan (Nissan)`, and `Lada('AvtoVAZ')` stringifies as `Lada (AvtoVAZ)`.

Minimal supporting schema for `Assembler`, which is exposed through `Brand` and `Vin.assembler`:
```python
class Assembler:
    brands: ClassVar[set[Brand | str] | None] = None
    def __init__(self, manufacturer: str | None = None): ...
    @property
    def title(self) -> str: ...
    def __str__(self) -> str: ...
```
`Assembler.__init__` stores `manufacturer or title` as the instance manufacturer. Concrete assemblers may define `brands` as a mixed set of `Brand` instances and plain strings; plain strings are later treated as ad-hoc `Brand(<name>)` candidates. `UnsupportedBrand` is the fallback identity used by assembler lookup when no WMI entry exists; its manufacturer defaults to `UnsupportedBrand` through the same inherited constructor.

### Component: Declarative VIN detail extractors

#### Class: `src.vininfo.details._base.VinDetails`

**Import Path**: `from src.vininfo.details._base import VinDetails`
**Also supported in an installed package**: `from vininfo.details._base import VinDetails`

**Signature:**
```python
class VinDetails(Annotatable):
    annotate_titles: ClassVar[dict[str, str]] = {
        'body': 'Body',
        'engine': 'Engine',
        'model': 'Model',
        'plant': 'Plant',
        'transmission': 'Transmission',
        'serial': 'Serial',
    }

    def __init__(self, vin: Vin): ...

    body: Detail
    engine: Detail
    model: Detail
    plant: Detail
    transmission: Detail
    serial: Detail
```

`src.vininfo.details._base.VinDetails` is the base class for brand-specific decoders. Construction stores the owning validated VIN object as `self._vin`. The base class adds no public methods beyond inherited `annotate()` and the six standard detail attributes: `body`, `engine`, `model`, `plant`, `transmission`, and `serial`.

A `VinDetails` subclass customizes decoding by replacing one or more of those class attributes with `Detail` descriptors. Instance access to a detail field returns a wrapper object, not a raw string. The wrapper exposes this minimal runtime schema:
- `code`: the extracted VIN code, or `''` when no code source is configured.
- `name`: the decoded value from the definitions mapping; values may be a string, a list, or `None`.
- truthiness is `bool(code_source) or bool(name)`.
- string conversion uses the decoded name when present and otherwise falls back to the raw code for scalar decoded values.

`Detail` descriptors accept an optional code source and optional definitions. A code source identifies a VIN attribute such as `vds` or `vis` plus an index or slice. Omitted definitions behave like an empty mapping. Callable definitions are called with the current `VinDetails` instance and must return a mapping-like object whose `.get(code)` supplies the wrapper `name`. This allows both ordinary code-to-name maps and constant fields such as a motorcycle body label with an empty code.

Because `VinDetails` inherits `Annotatable`, `details.annotate()` emits the labels in `annotate_titles` after reading the corresponding wrapper attributes and stringifying their values; missing attributes are skipped by the shared annotation layer.

### Component: Interaction with `Vin` selection

During `Vin` construction, the resolved assembler supplies candidate brands through `assembler.brands`. Each plain-string candidate is wrapped as `Brand(<name>)`; each candidate with a non-`None` `extractor` is instantiated as `extractor(vin)`.

Brand selection requires both conditions to be true for the instantiated details object:
- `details.model` is truthy under the wrapper truthiness rule.
- `details.model.name` is truthy.

The first candidate satisfying those conditions becomes the selected brand. `vin.details` is assigned to the most recently instantiated details extractor, or `None` if no extractor was instantiated. This means an extractor can exist even when no brand was selected by `model.name`; extension authors should ensure their extractor can identify supported VINs through a decoded model name.

### Component: Extension workflow

To add support for a new manufacturer, provide a WMI mapping to either a manufacturer string, a `Brand` instance, or an `Assembler` instance. For detailed decoding, create a `Brand` subclass with `extractor` set to a `src.vininfo.details._base.VinDetails` subclass, and define detail fields with descriptors that read from the VIN’s `vds`/`vis` sections. For a shared WMI, provide an `Assembler` whose `brands` set lists the candidate brands or manufacturer-name strings; `Vin` will evaluate those candidates uniformly through the rules above.

## Reference data dictionaries

`vininfo` backs VIN geography, manufacturer resolution, and shared detail labels with importable Python reference modules. These datasets are module-level dictionaries or string constants available at import time; they are not JSON/data-file resources.

### Component: Public dictionary exports

**Import Path:** `from vininfo.dicts import COUNTRIES, REGIONS, WMI`

The `vininfo.dicts` package exports exactly these three names through `__all__`: `COUNTRIES`, `REGIONS`, and `WMI`. They are plain module-level `dict` objects consumed by `vininfo.toolbox.Vin`.

```python
COUNTRIES: dict[str, str]
REGIONS: dict[str, str]
WMI: dict[str, str | Brand | Assembler]
```

### Component: Region reference map

`REGIONS` is a grouped-key mapping, not a one-entry-per-character lookup table. `Vin.region` iterates over `REGIONS.items()` and returns the first region whose key string contains `Vin.region_code`.

Required mapping:

| Key string | Region |
|---|---|
| `ABC` | `Africa` |
| `JKLMNPR` | `Asia` |
| `STUVWXYZ` | `Europe` |
| `123457` | `North America` |
| `6` | `Oceania` |
| `89` | `South America` |

Current groups are disjoint, so ordinary insertion order does not change the documented results. Compatibility examples include `X`, `V`, and `W` resolving to `Europe`, `5` to `North America`, `9` to `South America`, and `M` to `Asia`.

### Component: Country reference map

`COUNTRIES` is a flat, pre-expanded mapping from the first two VIN/WMI characters to a country name. Callers rely on concrete two-character keys being present; private range-expansion helpers are not part of the public contract.

Minimum required entries used by the built-in VIN workflows:

| Country code | Country |
|---|---|
| `XT` | `Russia` |
| `VF` | `France` |
| `W0` | `Germany` |
| `5N` | `United States` |
| `92` | `Brazil` |
| `95` | `Brazil` |
| `MD` | `India` |

`Vin.country` performs `COUNTRIES.get(Vin.country_code)`, so unknown codes return `None` rather than raising.

### Component: WMI manufacturer registry

`WMI` is the bundled World Manufacturer Identifier registry. It must support both 3-character keys and broader 2-character fallback keys because `Vin.assembler` first checks `WMI[vin.wmi]` and then `WMI[vin.wmi[:2]]` when no exact match exists.

The value type is behaviorally important and heterogeneous:

- Plain strings represent simple manufacturers; `Vin.assembler` wraps them as `Brand(manufacturer_name)`.
- `Brand` instances attach a single brand identity and, when configured, a detail extractor.
- `Assembler` instances can expose multiple candidate brands for a shared WMI.

Minimum required WMI entries and value shapes:

| WMI key | Required value shape / observable result |
|---|---|
| `XTA` | `Lada('AvtoVAZ')`-style brand instance; manufacturer `AvtoVAZ`, brand string `Lada (AvtoVAZ)` |
| `VF1` | `Renault()`-style brand instance; manufacturer `Renault` |
| `W0L` | `Opel('Opel/Vauxhall')`-style brand instance; manufacturer `Opel/Vauxhall` |
| `5N1` | `Nissan()`-style brand instance; manufacturer `Nissan` |
| `92T` | `Bajaj()`-style brand instance; manufacturer `Bajaj` |
| `MD2` | `Bajaj()`-style brand instance; manufacturer `Bajaj` |
| `95V` | `Dafra()` assembler instance whose candidate brands include Dafra and Bajaj; assembler string `Dafra (Dafra)` |
| `JS` | plain string `Suzuki`; VINs beginning with `JSA` resolve through the 2-character fallback |
| `TM9` | plain string `Škoda trolleybuses` |

The richer brand/assembler entries are what allow `Vin.details` to attach supported decoders. Replacing the registry with only strings would preserve some manufacturer names but would break brand-specific detail selection.

### Component: Shared body-style constants

Body labels live in `vininfo.dicts.bodies` as named module-level string constants because built-in detail decoders import these names directly, including via wildcard imports. The constants should be importable as `from vininfo.dicts.bodies import BODY_MOTORCYCLE` and similarly for the other names below.

Required constants:

| Constant | Value |
|---|---|
| `BODY_CABRI_2` | `Cabriolet, 2-Door` |
| `BODY_COUPE_2` | `Coupe, 2-Door` |
| `BODY_CROSS_3` | `Crossover, 3-Door` |
| `BODY_PICKUP_2` | `Pickup, 2-Door` |
| `BODY_HATCH_3` | `Hatchback, 3-Door` |
| `BODY_HATCH_5` | `Hatchback, 5-Door` |
| `BODY_MINIVAN_3` | `Minivan, 3-Door` |
| `BODY_MINIVAN_5` | `Minivan, 5-Door` |
| `BODY_SEDAN_4` | `Sedan, 4-Door` |
| `BODY_SEDAN_2` | `Sedan, 2-Door` |
| `BODY_SW_3` | `Station Wagon, 3-Door` |
| `BODY_SW_5` | `Station Wagon, 5-Door` |
| `BODY_SW_8` | `Station Wagon, 8-Door` |
| `BODY_MINIBUS` | `Minibus` |
| `BODY_VAN` | `Van` |
| `BODY_MOTORCYCLE` | `Motorcycle` |

These constants are reused by AvtoVAZ/Lada, Nissan, Opel, Renault, Dafra, and Bajaj detail decoders so annotation output uses consistent labels such as `Station Wagon, 5-Door`, `Hatchback, 5-Door`, `Sedan, 4-Door`, and `Motorcycle`.

## WMI registry maintenance utilities

This ability provides a narrow maintenance utility for extending the bundled World Manufacturer Identifier registry: it compares candidate WMI mappings with the current packaged registry and generates replacement source text for the `WMI = {...}` block without mutating the in-memory registry at runtime.

### Component: WMI merge helper

**Import Path**: `from vininfo.utils import merge_wmi` (public/tested form). The same callable is referred to by the source-qualified symbol name `src.vininfo.utils.merge_wmi`.

#### Function: `src.vininfo.utils.merge_wmi`

**Signature:**
```python
def merge_wmi(new_wmis: dict) -> tuple[set, str]: ...
```

**Parameters:**
- `new_wmis` (`dict`): mapping from WMI code strings, normally two or three characters, to plain manufacturer-title strings.

**Returns:**
A two-item tuple:
1. `set`: the keys from `new_wmis` that were not already present in the bundled WMI registry. This is a set, not an ordered list, so callers must not rely on insertion order.
2. `str`: newline-joined Python source text for a full replacement `WMI` dictionary block.

**Generated text format:**
- The first line is exactly `WMI = {`.
- The last line is exactly `}`.
- Each dictionary entry is rendered on its own line as `    'KEY': VALUE,` with four leading spaces and a trailing comma.
- Entries are sorted lexicographically by the WMI key string.
- Existing registry values are emitted as their existing source expressions, not reconstructed from imported live objects. This preserves mixed registry values such as quoted strings and constructor expressions used by richer brand/assembler mappings.
- New values from `new_wmis` are emitted as single-quoted string literals, for example `    '1DTEST': 'Some',`.

**Behavior contract:**
- The helper operates on the WMI module source text so it can preserve the right-hand side text of existing entries.
- Existing keys are never overwritten. If a candidate key is already present, its original value remains in the generated output and the key is not included in the returned missing-key set.
- Only keys absent from the current registry are added from `new_wmis`.
- A representative call `merge_wmi({'1DTEST': 'Some', '1GTEST': 'Other'})` returns the missing-key set `{'1DTEST', '1GTEST'}` and generates sorted output in which the new entries appear in key order alongside existing keys, e.g. the text contains `    '1D': 'Dodge',\n    '1DTEST': 'Some',` and `    '1GT': 'GMC Truck',\n    '1GTEST': 'Other',`.

**Raises:**
- `AssertionError`: raised when the current WMI source cannot be parsed for a `WMI = { ... }` dictionary block. The assertion message is exactly `Unable to parse WMI dict body`.

**Scope note:**
Use this helper for registry source maintenance: inspect the returned set, then replace the packaged `WMI` dictionary source with the returned string if the additions are desired. It is not a runtime extension mechanism for already-imported `vininfo.dicts.WMI` data.

## Command-line VIN inspection

The command-line interface is a Click-based wrapper around `vininfo.Vin`: it exposes commands for displaying annotated VIN metadata and for validating the VIN checksum, while delegating parsing, decoding, and validation rules to the core Python API.

### Component: Public CLI surface

The public CLI module is `vininfo.cli`. Installing the project registers the console script:

```toml
vininfo = "vininfo.cli:main"
```

The Click dependency is optional and is provided by the `cli` extra (`vininfo[cli]`). Importing `vininfo.cli` requires `click` to be available.

### Component: Top-level Click command group

#### Object: `vininfo.cli.entry_point`

**Import Path**: `import vininfo.cli` then access `vininfo.cli.entry_point`; also available as `from vininfo.cli import entry_point`.

**Signature / object contract:**
```python
@click.group()
@click.version_option(version=VERSION)
def entry_point() -> None: ...
```

After decoration, `entry_point` is the actual `click.Group` object, not a factory returning one. The original callback takes no parameters and returns `None`.

**User-visible Click metadata:**
- Direct Click object name: `entry-point`.
- Installed shell command name: `vininfo`, supplied by the console-script wrapper.
- Group help text: `vininfo command line utilities.`
- Version option: `--version`, using `vininfo.VERSION`.
- Registered subcommands are exactly `show` and `check`.

### Component: VIN display command

#### Object: `vininfo.cli.show`

**Import Path**: `import vininfo.cli` then access `vininfo.cli.show`; also available as `from vininfo.cli import show`.

**Signature / object contract:**
```python
@entry_point.command()
@click.argument('vin')
def show(vin: str) -> None: ...
```

After decoration, `show` is a `click.Command` registered under the command name `show`; its callback accepts one required positional argument named `vin`. Its help text is exactly `Show information for VIN`.

**Behavior:**
- Constructs `Vin(vin)` using `from vininfo import Vin` semantics.
- It does not catch or translate `ValidationError` or other constructor exceptions; invalid VIN input propagates from the core `Vin` workflow unchanged.
- Output begins with a `Basic:` line.
- The basic fields are rendered from `Vin(vin).annotate().items()` in that mapping’s iteration order. Each field is displayed as one line in the visible format `Label: Value`; when terminal coloring is enabled, the `Label: ` prefix is green.
- If `num.details` is truthy, output then includes one empty line, a `Details:` line, and one line per `num.details.annotate().items()` entry, again preserving the annotation mapping order and using the same `Label: Value` visible format.
- If no brand-specific details object is available/truthy, the `Details:` section is omitted entirely.

For a supported Lada VIN, the shape is:

```text
Basic:
Country: Russia
Manufacturer: AvtoVAZ
Region: Europe
Years: 2018, 1988

Details:
Body: Station Wagon, 5-Door
Engine: 21179
Model: Vesta
Plant: Izhevsk
Serial: 144213
Transmission: Manual, 5-Gear (Renault JH3 514)
```

### Component: Checksum validation command

#### Object: `vininfo.cli.check`

**Import Path**: `import vininfo.cli` then access `vininfo.cli.check`; also available as `from vininfo.cli import check`.

**Signature / object contract:**
```python
@entry_point.command()
@click.argument('vin')
def check(vin: str) -> None: ...
```

After decoration, `check` is a `click.Command` registered under the command name `check`; its callback accepts one required positional argument named `vin`. Its help text is exactly `Perform VIN checksum validation`.

**Behavior:**
- Constructs `Vin(vin)` and calls `verify_checksum()` with the method default options; the CLI does not expose `check_year`.
- It does not catch or translate invalid-VIN exceptions from `Vin(vin)`.
- If checksum verification returns `True`, it writes `Checksum is valid\n` to standard output, colored green when color output is enabled, and exits with status `0`.
- If checksum verification returns `False`, it writes `Checksum is not valid\n` to standard error, colored red when color output is enabled, and exits with status `1` by raising `SystemExit(1)`.

### Component: Console-script launcher

#### Function: `vininfo.cli.main`

**Import Path**: `import vininfo.cli` then access `vininfo.cli.main`; also available as `from vininfo.cli import main`.

**Signature:**
```python
def main() -> None: ...
```

`main()` is the target used by the installed `vininfo` console script. It invokes the decorated Click group as `entry_point(obj={})` and adds no custom exception handling or output formatting of its own. Direct module execution should use the same launcher behavior.

### Component: Core API dependency

**Import Path**: `from vininfo import Vin`

The CLI relies on the already documented `Vin` contracts rather than duplicating VIN logic. `show` uses `Vin.annotate()` and optional `Vin.details.annotate()` for display fields and ordering; `check` uses `Vin.verify_checksum(*, check_year=True)` through its default call path.

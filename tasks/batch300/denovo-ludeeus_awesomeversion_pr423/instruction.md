Implement the Python repository from scratch in `/workspace/awesomeversion` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`awesomeversion` is a Python library for turning many kinds of version-like values into a single comparable object. Its core type, `AwesomeVersion`, accepts strings as well as numeric inputs, detects the versioning scheme in use, normalizes common prefixes such as `v`, and lets callers compare releases across formats without writing custom parsing logic for each source.

The package is centered on a Python API rather than a standalone CLI or service. Internally, it classifies inputs into strategies such as SemVer, CalVer, PEP 440, BuildVer, HexVer, SimpleVer, and a small set of container-oriented tags like `latest`, `dev`, `beta`, and `stable`. Once parsed, versions can be ordered with normal comparison operators, inspected through properties like `major`, `minor`, `patch`, `modifier`, and `strategy`, or constrained to expected schemes with explicit strategy exceptions.

Major workflows in the repository include:
- **Version normalization and detection**: create `AwesomeVersion` objects from raw values and identify the matching version strategy.
- **Cross-format comparison**: compare releases, prereleases, and special container tags using a handler-based ordering pipeline.
- **Version inspection**: access structured sections and modifier state instead of manually splitting strings.
- **Higher-level helpers**: check whether a version falls within a range and compute an `AwesomeVersionDiff` summary between two versions.

In practice, this repository is for applications and tooling that need one consistent way to parse, validate, inspect, and compare version identifiers coming from different ecosystems.

## Version object creation

This ability covers creating `AwesomeVersion` objects from raw values and exposing their normalized string identity. Construction is permissive: values are stringified, whitespace is trimmed, unknown version formats remain usable objects, and validation is only enforced when a caller explicitly requests a strategy.

### Component: Public entry point and constructor

#### Class: `awesomeversion.awesomeversion.AwesomeVersion`

**Import Path**: `from awesomeversion import AwesomeVersion` (canonical public import; the package root re-exports `awesomeversion.awesomeversion.AwesomeVersion`)

**Signature:**
```python
class AwesomeVersion(str):
    def __init__(
        self,
        version: VersionType,
        *,
        ensure_strategy: EnsureStrategyType = None,
        find_first_match: bool = False,
        **kwargs: Any,
    ) -> None: ...
```

**Parameters and construction behavior:**
- `version`: any object accepted by `str(...)`, including `str`, `int`, `float`, `bool`, `None`, classes, enum classes, and another `AwesomeVersion`. Non-`AwesomeVersion` inputs are converted with `str(version)` and then stripped with `.strip()`. Unknown-looking values such as `None`, `True`, `False`, `str`, and enum classes do not raise during construction; they produce objects whose `strategy` is `UNKNOWN` and `valid` is `False`.
- Passing an existing `AwesomeVersion` preserves the existing stored string behavior, so repeated wrapping does not change equality, `str(...)`, or `.string`.
- `ensure_strategy`: optional single strategy or `list`/`tuple` of strategies. If present, parsing must resolve to one of those strategies or `AwesomeVersionStrategyException` is raised. `AwesomeVersionStrategy.UNKNOWN` is rejected with `Can't use unknown as ensure_strategy`.
- `find_first_match`: default `False`. With `ensure_strategy`, the input text may be scanned for the first substring matching an allowed strategy before final validation. Without `ensure_strategy`, it does not scan and emits this warning: `Can not use find_first_match without ensure_strategy, this is ignored and will start raising an exception in 2025.`
- `**kwargs`: accepted and ignored.

Trailing-dot normalization happens after strategy enforcement. The stored string removes one final `.` after validation, so `str(AwesomeVersion("2020.1.1.")) == "2020.1.1"`; if strategy validation fails, exception text still reports the original supplied value, for example `... for 2020.1.1.`.

Because `AwesomeVersion` subclasses `str`, instances serialize through JSON as strings using the original `str` value created by `__new__`; for ordinary string inputs this is the supplied string before constructor-only trimming/trailing-dot normalization. `__str__` returns the stored version string exactly after constructor normalization.

### Component: String identity, prefix, representation, and hashing

#### `awesomeversion.awesomeversion.AwesomeVersion.string`
```python
@property
def string(self) -> str: ...
```
Returns the exposed normalized string. If the stored version is empty, it returns `""`. Otherwise, it removes the detected `prefix` from the start; if no prefix is detected, it returns the stored version unchanged.

#### `awesomeversion.awesomeversion.AwesomeVersion.prefix`
```python
@cached_property
def prefix(self) -> str | None: ...
```
Detects prefixes in this order: `"v"`, `"V"`, `"v."`, `"V."`. The order is observable: `AwesomeVersion("v1.0.1").prefix == "v"` and `.string == "1.0.1"`; `AwesomeVersion("V1.0.1").prefix == "V"` and `.string == "1.0.1"`; `AwesomeVersion("v.1.2.3").prefix == "v"` and `.string == ".1.2.3"`; `AwesomeVersion("V.1.2.3").prefix == "V"` and `.string == ".1.2.3"`.

#### Representation and context manager
```python
def __repr__(self) -> str: ...
def __enter__(self) -> AwesomeVersion: ...
def __exit__(self, *args: Any, **kwargs: Any) -> None: ...
```
`repr(version)` is formatted as `<AwesomeVersion {strategy.value} '{string}'>`, for example `repr(AwesomeVersion("v2020.12.1rc0")) == "<AwesomeVersion CalVer '2020.12.1rc0'>"`. `with AwesomeVersion(...) as value:` returns the same object from `__enter__`; `__exit__` is a no-op returning `None`.

#### `awesomeversion.awesomeversion.AwesomeVersion.__hash__`
```python
def __hash__(self) -> int: ...
```
Hashes `self.string`, not the raw prefixed `str(self)`. Thus `hash(AwesomeVersion("2020.12.1")) == hash("2020.12.1")`.

### Component: Creation-time inspection properties

These properties are available immediately after construction, including for unknown versions.

- `awesomeversion.awesomeversion.AwesomeVersion.strategy -> AwesomeVersionStrategy`: detected strategy for `.string`; returns `AwesomeVersionStrategy.UNKNOWN` when no supported strategy matches. Unknown inputs are not rejected by construction.
- `awesomeversion.awesomeversion.AwesomeVersion.strategy_description -> AwesomeVersionStrategyDescription | None`: metadata for the detected strategy, or `None` when `strategy` is `UNKNOWN`.
- `awesomeversion.awesomeversion.AwesomeVersion.valid -> bool`: `True` exactly when `strategy != AwesomeVersionStrategy.UNKNOWN`.
- `modifier -> str | None`: parsed modifier text when one can be derived; `None` for HexVer and special container tags.
- `awesomeversion.awesomeversion.AwesomeVersion.modifier_type -> str | None`: regex-derived modifier kind from `modifier`; `None` for HexVer and values without a recognized modifier. This is not limited to a fixed enum of common prerelease names: unknown strings such as `"1.0.invalid4"` can expose `modifier_type == "invalid"`.
- `awesomeversion.awesomeversion.AwesomeVersion.alpha -> bool`: `True` when `self.modifier` exists and contains `"a"`; otherwise `False`.
- `awesomeversion.awesomeversion.AwesomeVersion.beta -> bool`: `True` when `self.modifier` exists and contains `"b"`; if no modifier exists, falls back to substring search for `"beta"` in `.string`, so the special tag `"beta"` reports `True`.
- `awesomeversion.awesomeversion.AwesomeVersion.dev -> bool`: `True` when `self.modifier` exists and contains `"d"`; if no modifier exists, falls back to substring search for `"dev"` in `.string`, so the special tag `"dev"` reports `True`.
- `awesomeversion.awesomeversion.AwesomeVersion.release_candidate -> bool`: `True` when `self.modifier` exists and contains `"rc"`; otherwise falls back to substring search for `"rc"` in `.string`.

### Component: Section-derived values

#### `awesomeversion.awesomeversion.AwesomeVersion.section`
```python
def section(self, idx: int) -> int: ...
```
Returns the numeric value for a zero-based section, or `0` when the section is missing or cannot be parsed.

Behavior includes:
- HexVer: `section(0)` returns `int(self.string, 16)`; any other index returns `0`.
- BuildVer: only `section(0)` is meaningful and returns `int(self.string)`, with invalid integer conversion producing `0`.
- Other strategies: if `.sections` indicates the requested index exists, split `.string` on `.`, inspect that part, and return the matched numeric value when the part begins with optional lowercase letters followed by digits; otherwise return `0`. Odd unknown strings may expose nonzero section counts while individual nonnumeric sections still return `0`.

#### Named section properties
```python
@cached_property
def major(self) -> AwesomeVersion | None: ...
@cached_property
def minor(self) -> AwesomeVersion | None: ...
@cached_property
def patch(self) -> AwesomeVersion | None: ...
@property
def micro(self) -> AwesomeVersion | None: ...
@property
def year(self) -> AwesomeVersion | None: ...
```
- `awesomeversion.awesomeversion.AwesomeVersion.major` returns `AwesomeVersion(section(0))` for strategies that support a major value, including BuildVer, SemVer, CalVer, SimpleVer, and PEP 440; otherwise `None`.
- `awesomeversion.awesomeversion.AwesomeVersion.minor` returns `AwesomeVersion(section(1))` for SemVer, CalVer, SimpleVer, and PEP 440 only when at least two sections exist; otherwise `None`.
- `awesomeversion.awesomeversion.AwesomeVersion.patch` returns `AwesomeVersion(section(2))` for SemVer, CalVer, SimpleVer, and PEP 440 only when at least three sections exist; otherwise `None`.
- `awesomeversion.awesomeversion.AwesomeVersion.micro` is an alias of `patch`.
- `awesomeversion.awesomeversion.AwesomeVersion.year` is an alias of `major`.

The named section values are `AwesomeVersion` instances, not plain integers. They compare naturally to ints or strings through normal `AwesomeVersion` comparison/equality behavior and serialize as strings when included in JSON-compatible output. Special container, HexVer, and unknown versions return `None` for `major`, `minor`, and `patch` unless explicitly stated above.

### Component: Diff helper available from created objects

#### `awesomeversion.awesomeversion.AwesomeVersion.diff`
```python
def diff(self, compareto: VersionType) -> AwesomeVersionDiff: ...
```
Converts `compareto` using the comparison-time accepted inputs (`AwesomeVersion`, `str`, `int`, or `float`) and returns an `AwesomeVersionDiff`. Unsupported comparison inputs such as `None` raise `AwesomeVersionCompareException` with the default invalid-object path.

The returned diff exposes boolean properties `major`, `minor`, `patch`, `modifier`, and `strategy`, and `repr(diff)` is formatted beginning with `AwesomeVersionDiff(`. The flags are computed as follows: `major`, `minor`, and `patch` compare `str(self.major/minor/patch)` to `str(other.major/minor/patch)`; `modifier` compares parsed modifiers; `strategy` compares detected strategies.

## Strategy-based version parsing

This ability classifies normalized `AwesomeVersion` inputs into the repository’s supported version schemes and exposes that classification through strategy, validity, and matcher-description properties used by comparison and inspection logic.

### Component: Public classification surface on `AwesomeVersion`

**Import Path**: `from awesomeversion import AwesomeVersion`

#### Class: `awesomeversion.awesomeversion.AwesomeVersion`

**Relevant constructor signature:**
```python
class AwesomeVersion(str):
    def __init__(
        self,
        version: VersionType,
        *,
        ensure_strategy: EnsureStrategyType = None,
        find_first_match: bool = False,
        **kwargs: Any,
    ) -> None: ...
```

For parsing, construction first stringifies non-`AwesomeVersion` inputs, strips surrounding whitespace, and later removes one trailing dot. It does not reject values such as `None`, booleans, `str`, or the `AwesomeVersionStrategy` enum class during construction; those values become strings such as `"None"`, `"False"`, `"<class 'str'>"`, or `"<enum 'AwesomeVersionStrategy'>"` and then classify as `UNKNOWN`.

#### Property: `AwesomeVersion.strategy`

**Signature:**
```python
@cached_property
def strategy(self) -> AwesomeVersionStrategy: ...
```

Returns the detected `AwesomeVersionStrategy` for `self.string`, or `AwesomeVersionStrategy.UNKNOWN` when no supported scheme matches. The property is cached after first access, so later reads return the same computed strategy for the instance.

Classification uses the prefix-free `.string` value, not raw `str(instance)`. A bare `v` or `V` prefix is effectively stripped for detection (`AwesomeVersion("v1.0").strategy == SIMPLEVER`; `AwesomeVersion("V1.0.0").strategy == SEMVER`). Inputs beginning with `v.` or `V.` are not normalized to a clean version for parsing because the exposed string keeps a leading dot; for example `AwesomeVersion("v.1.0").string == ".1.0"`, `.simple is False`, and `.strategy == UNKNOWN`.

Effective detection precedence is:
1. Fast-path classification for exact special container tags (`latest`, `dev`, `stable`, `beta`), lowercase `0x...` hexadecimal strings, and all-digit build numbers, but only when no `ensure_strategy` was supplied or the fast-path strategy is included in the allowed strategy list.
2. Caller-supplied `ensure_strategy` values, in caller-provided order, when present.
3. Built-in full-string matching order: `BUILDVER`, `CALVER`, `HEXVER`, `SEMVER`, `SPECIALCONTAINER`, `SIMPLEVER`, `PEP440`.

The fast-path gating is observable: if `ensure_strategy` excludes the fast-path result, detection continues through the allowed strategy order and may resolve differently or raise a strategy exception during construction. Ambiguous dotted inputs also depend on `ensure_strategy` order; for example `"10.3.0"` can resolve as `CALVER` when CalVer is prioritized before SemVer, or as `SEMVER` when SemVer is prioritized first.

#### Property: `AwesomeVersion.strategy_description`

**Signature:**
```python
@property
def strategy_description(self) -> AwesomeVersionStrategyDescription | None: ...
```

Returns `None` when `strategy` is `UNKNOWN`. Otherwise returns an object describing the matched strategy. The exposed metadata object must provide at least `.strategy`, `.regex_string`, `.pattern`, and `.validate` attributes because downstream parsing/modifier logic uses the matched strategy and compiled full-string matcher metadata.

#### Property: `AwesomeVersion.valid`

**Signature:**
```python
@property
def valid(self) -> bool: ...
```

Returns `True` exactly when `strategy != AwesomeVersionStrategy.UNKNOWN`; otherwise `False`.

#### Property: `AwesomeVersion.simple`

**Signature:**
```python
@cached_property
def simple(self) -> bool: ...
```

Returns whether `self.string` has the simple dotted numeric shape accepted by the SimpleVer matcher. It is a shape check, not a synonym for `strategy == SIMPLEVER`: `AwesomeVersion("1.0.0").strategy == SEMVER` while `.simple is True`, and `AwesomeVersion("2020.12.1").strategy == CALVER` while `.simple is True`. Modifier/build/container forms such as `"1.0b1"`, `"1"`, `"0x0"`, and `"latest"` are not simple.

### Component: Supported strategy enum and representative classifications

**Import Path**: `from awesomeversion.strategy import AwesomeVersionStrategy`

#### Enum: `awesomeversion.strategy.AwesomeVersionStrategy`

**Signature:**
```python
class AwesomeVersionStrategy(str, Enum): ...
```

Members and user-visible values:
- `AwesomeVersionStrategy.BUILDVER == "BuildVer"`
- `AwesomeVersionStrategy.CALVER == "CalVer"`
- `AwesomeVersionStrategy.HEXVER == "HexVer"`
- `AwesomeVersionStrategy.SEMVER == "SemVer"`
- `AwesomeVersionStrategy.SIMPLEVER == "SimpleVer"`
- `AwesomeVersionStrategy.PEP440 == "PEP 440"`
- `AwesomeVersionStrategy.UNKNOWN == "unknown"`
- `AwesomeVersionStrategy.SPECIALCONTAINER == "SpecialContainer"`

Representative accepted inputs include:
- BuildVer: `"0"`, `"1"`, `"123"`, `"01234567"`, and integer inputs after stringification.
- CalVer: `"20.1"`, `"20.1.0"`, `"2021.1.0.0"`, `"2021.2.0.dev20210118"`.
- HexVer: lowercase-prefix values such as `"0x0"`, `"0x01002100"`, `"0x00AABB00"`, `"0x2df35"`; invalid or uppercase-prefix forms such as `"0x0g"`, `"0X01002604"`, and `"00AABB00"` are `UNKNOWN` unless they match another strategy.
- SemVer: `"1.0.0"`, `"1.0.0-alpha"`, `"1.0.0-alpha+1.2"`, `"2.4.6-8"`, `"1.8.2-beta.1.10+somebuild"`.
- SimpleVer: `"0.1"`, `"1.0"`, `"1.2.3.4.5"`, and cleanly prefixed values such as `"v1.0"`.
- PEP 440: `"1.0a1"`, `"1.dev0"`, `"1.0.dev1"`, `"1.1-dev1"`, `"1.1dev1"`, `"1.1_dev1"`, `"1.0b2.post345.dev456"`, `"1.0+local.1.2.3"`.
- SpecialContainer: exact lowercase `"beta"`, `"dev"`, `"latest"`, and `"stable"`.
- Unknown: `""`, `"unknown"`, `None`, `False`, `True`, `str`, and the `AwesomeVersionStrategy` class object.

### Component: Comparable strategy list

**Import Path**: `from awesomeversion.strategy import COMPARABLE_STRATEGIES`
**Also exported from package root**: `from awesomeversion import COMPARABLE_STRATEGIES`

**Signature:**
```python
COMPARABLE_STRATEGIES: list[AwesomeVersionStrategy]
```

`COMPARABLE_STRATEGIES` is a list in enum iteration order containing all ordinary version strategies and excluding only `UNKNOWN` and `SPECIALCONTAINER`:
`[BUILDVER, CALVER, HEXVER, SEMVER, SIMPLEVER, PEP440]`.

The list is intentionally usable directly as `ensure_strategy=COMPARABLE_STRATEGIES`; its ordering can influence ambiguous classification before the built-in fallback order is considered.

### Component: Supporting matcher metadata

The implementation maintains ordered matcher metadata for each strategy and uses full-string matching for normal detection. HexVer classification additionally requires successful base-16 validation after the lowercase `0x` shape matches. These registry and regex helpers are supporting internals for this ability; the public contract is the observable `AwesomeVersion.strategy`, `strategy_description`, `valid`, `simple`, and `AwesomeVersionStrategy`/`COMPARABLE_STRATEGIES` behavior described above.

## Strategy enforcement and extraction

This ability constrains `AwesomeVersion` construction to caller-approved version strategies and can extract the first allowed version-looking substring from a larger input before the final strategy check runs.

### Component: Public entry points for enforcement

#### Class: `AwesomeVersion`

**Import Path**: primary public form `from awesomeversion import AwesomeVersion`; module form `from awesomeversion.awesomeversion import AwesomeVersion` is also supported.

**Signature:**
```python
class AwesomeVersion(str):
    def __init__(
        self,
        version: VersionType,
        *,
        ensure_strategy: EnsureStrategyType = None,
        find_first_match: bool = False,
        **kwargs: Any,
    ) -> None: ...
```

**Parameters:**
- `version`: version-like input handled by the normal constructor path, including `str`, `int`, `float`, and existing `AwesomeVersion` instances. Values are stringified and stripped first, except an existing `AwesomeVersion` reuses its stored version text.
- `ensure_strategy`: optional constraint. Accepted public shapes are one `AwesomeVersionStrategy` enum member, a `list` of enum members, or a `tuple` of enum members. Only `list` and `tuple` are treated as multiple strategies; any other non-`None` value is treated as one requested strategy.
- `find_first_match`: defaults to `False`. When `True`, it only has extraction behavior if `ensure_strategy` is also provided.
- `**kwargs`: accepted for constructor compatibility and ignored by this feature.

**Constructor order relevant to this ability:**
1. Establish stored version text from `version` and trim surrounding whitespace.
2. If `find_first_match=True` but no `ensure_strategy` was supplied, emit the warning described below and otherwise continue as if extraction were disabled.
3. Normalize `ensure_strategy` into an ordered allowed-strategy collection when provided.
4. Reject invalid strategy configuration, then optionally perform first-match extraction.
5. Resolve `self.strategy` using the same strategy-detection machinery as normal parsing, with allowed strategies tried before the global default strategy order.
6. Enforce that the resolved strategy is one of the allowed strategies.
7. Remove a final trailing `.` from the stored version text after enforcement.

Because trailing-dot removal is after enforcement, values such as `"1."` do not become `"1"` before the strategy check.

### Component: Strategy enum and comparable strategy list

#### Enum: `AwesomeVersionStrategy`

**Import Path**: primary public form `from awesomeversion import AwesomeVersionStrategy`; module form `from awesomeversion.strategy import AwesomeVersionStrategy` is also supported.

`ensure_strategy` is intended to receive enum members, not raw strings. The members and user-visible `.value` strings are:
- `AwesomeVersionStrategy.BUILDVER` = `"BuildVer"`
- `AwesomeVersionStrategy.CALVER` = `"CalVer"`
- `AwesomeVersionStrategy.HEXVER` = `"HexVer"`
- `AwesomeVersionStrategy.SEMVER` = `"SemVer"`
- `AwesomeVersionStrategy.SIMPLEVER` = `"SimpleVer"`
- `AwesomeVersionStrategy.PEP440` = `"PEP 440"`
- `AwesomeVersionStrategy.UNKNOWN` = `"unknown"`
- `AwesomeVersionStrategy.SPECIALCONTAINER` = `"SpecialContainer"`

#### Constant: `COMPARABLE_STRATEGIES`

**Import Path**: primary public form `from awesomeversion import COMPARABLE_STRATEGIES`; module form `from awesomeversion.strategy import COMPARABLE_STRATEGIES` is also supported.

`COMPARABLE_STRATEGIES` is a `list` of strategy enum members containing every `AwesomeVersionStrategy` except `UNKNOWN` and `SPECIALCONTAINER`. It is valid to pass directly as `ensure_strategy`, for example `AwesomeVersion("1.0.0", ensure_strategy=COMPARABLE_STRATEGIES)` resolves as SemVer.

### Component: `ensure_strategy` enforcement contract

When `ensure_strategy` is supplied, construction succeeds only if the final resolved strategy is included in the allowed strategies.

**Ordering behavior:**
- A single enum member is treated as a one-item allowed list.
- A `list` or `tuple` preserves caller order.
- Allowed strategies are prioritized during final strategy detection, then the package’s normal global detection order is used for remaining strategies. This matters for ambiguous values: `AwesomeVersion("10.3.0", ensure_strategy=[AwesomeVersionStrategy.CALVER, AwesomeVersionStrategy.SEMVER]).strategy` resolves to `CALVER`, while the reverse order resolves to `SEMVER`.
- Fast-path detections such as exact special-container tags, hexadecimal strings, and all-digit BuildVer values only apply when no strategy constraint exists or the fast-path strategy is included in the allowed set.

**Raises:**
- `AwesomeVersionStrategyException` if `AwesomeVersionStrategy.UNKNOWN` appears in the allowed strategies, with exact message:
  `Can't use unknown as ensure_strategy`
- `AwesomeVersionStrategyException` if the resolved strategy is not allowed. The exact message format is:
  `Strategy {detected_strategy.value} does not match {allowed_values} for {original_version}`

`allowed_values` is formatted as a Python list literal of the allowed strategies’ `.value` strings, and `{original_version}` is the original constructor argument representation used in the call, not the normalized `.string` and not an extracted substring. Representative messages include:
- `Strategy unknown does not match ['SemVer', 'CalVer'] for whatever`
- `Strategy CalVer does not match ['SemVer'] for 2021.12`

### Component: First-match extraction with `find_first_match`

`find_first_match=True` turns the allowed strategy list into an extraction preference list. The constructor searches the current stored version text for the first substring matching each allowed strategy’s regex metadata, in caller order. Extraction is a substring search, not a full-string strategy validation step; after a substring is selected, ordinary strategy resolution and `ensure_strategy` enforcement still run.

**Behavior:**
- Extraction only considers the strategies supplied through `ensure_strategy`.
- The first successful match replaces the stored version text before final detection.
- If no substring is found, there is no special “not found” exception. The original stored text proceeds to normal detection and may then fail the usual `ensure_strategy` check with `AwesomeVersionStrategyException`.
- When `version` is an existing `AwesomeVersion`, extraction operates on the stored version text established from that object.

**Examples:**
- `AwesomeVersion("14.0 (Debian 14.0-1.pgdg110+1)", ensure_strategy=AwesomeVersionStrategy.SIMPLEVER, find_first_match=True).string == "14.0"`
- `AwesomeVersion("PostgreSQL 11.13 (Debian 11.13-0+deb10u1) on x86_64-pc-linux-gnu", ensure_strategy=AwesomeVersionStrategy.SIMPLEVER, find_first_match=True).string == "11.13"`
- `AwesomeVersion("5.7.26-0ubuntu0.18.04.1", ensure_strategy=AwesomeVersionStrategy.SIMPLEVER, find_first_match=True).string == "5.7.26"`
- `AwesomeVersion("5.7.26-0ubuntu0.18.04.1", ensure_strategy=AwesomeVersionStrategy.CALVER, find_first_match=True).string == "18.04.1"`
- `AwesomeVersion("Linux 2b4de6616b33 5.11.0-38-generic #42~20.04.1-Ubuntu", ensure_strategy=AwesomeVersionStrategy.SEMVER, find_first_match=True).string == "5.11.0-38"`

### Component: Warning-only behavior without `ensure_strategy`

If `find_first_match=True` is passed without `ensure_strategy`, construction currently succeeds and extraction is ignored. A warning is emitted with this exact message:

`Can not use find_first_match without ensure_strategy, this is ignored and will start raising an exception in 2025.`

No `AwesomeVersionStrategyException` is raised for this configuration in current behavior.

### Component: Strategy mismatch exception

#### Class: `AwesomeVersionStrategyException`

**Import Path**: primary public form `from awesomeversion import AwesomeVersionStrategyException`; module form `from awesomeversion.exceptions import AwesomeVersionStrategyException` is also supported.

`AwesomeVersionStrategyException` is the dedicated exception type for this ability. It is raised for invalid `ensure_strategy` configuration and for runtime mismatch between the final resolved strategy and the caller’s allowed strategies.

### Component: Supporting strategy metadata

Each supported strategy has regex-based metadata used by normal full-string classification and by first-match substring extraction. The registry has a deterministic default order, but caller-supplied `ensure_strategy` order takes priority for both extraction preference and final strategy resolution. This metadata is part of the strategy-detection layer; callers normally interact with it through `AwesomeVersionStrategy`, `COMPARABLE_STRATEGIES`, `AwesomeVersion.strategy`, and constructor enforcement rather than manipulating registry internals directly.

## Cross-format version comparison

This ability defines how `AwesomeVersion` values are ordered across supported version schemes. Comparisons normalize raw operands into `AwesomeVersion` objects, use the normalized `.string` plus strategy/section/modifier metadata, allow mixed known strategies, and reserve `AwesomeVersionCompareException` for invalid operands or ordering against unknown formats.

### Component: Public comparison surface on `AwesomeVersion`

**Import Path**: `from awesomeversion import AwesomeVersion`

#### Class: `awesomeversion.awesomeversion.AwesomeVersion`

**Relevant operator signatures:**
```python
def __eq__(self, compareto: VersionType) -> bool: ...
def __ne__(self, compareto: object) -> bool: ...
def __lt__(self, compareto: VersionType) -> bool: ...
def __gt__(self, compareto: VersionType) -> bool: ...
def __le__(self, compareto: object) -> bool: ...
def __ge__(self, compareto: object) -> bool: ...
def __sub__(self, compareto: object) -> AwesomeVersionDiff: ...
```

**Accepted operands:** comparison methods accept another `AwesomeVersion` or a raw `str`, `int`, or `float`, which is coerced through normal `AwesomeVersion` construction. Other raw operands, such as `None`, raise `awesomeversion.exceptions.AwesomeVersionCompareException` with the exact message `Not a valid AwesomeVersion object`.

**Equality and inequality:**
- `==` coerces the other operand and compares normalized `.string` values only. It does **not** reject `AwesomeVersionStrategy.UNKNOWN`; for example, two unknown objects with the same normalized string compare equal.
- `!=` returns the logical negation of `==` and therefore has the same coercion and exception behavior.
- Prefix-normalized versions compare equal, e.g. `AwesomeVersion("1.0.0") == AwesomeVersion("v1.0.0")`.

**Ordering:**
- `<` and `>` coerce the other operand, return `False` immediately when normalized strings are equal, then reject ordering if either side has strategy `UNKNOWN`.
- Ordering an unknown format raises `AwesomeVersionCompareException` with messages formatted exactly like `Can't compare <CalVer 2020.12.1> and <unknown string>`, `Can't compare <CalVer 2020.12.1> and <unknown >`, or `Can't compare <CalVer 2020.12.1> and <unknown None>` depending on the normalized unknown operand.
- `<=` is equivalent to equality or less-than; `>=` is equivalent to equality or greater-than. They use the same accepted operand types and propagate the same exceptions as the delegated operations.
- Because `AwesomeVersion` subclasses `str` and its rich comparison methods accept raw version-like values, mixed comparisons are expected to work in both directions for supported raw strings, integers, and floats, such as `AwesomeVersion("2") > 1`, `2 > AwesomeVersion("1")`, and `"2" >= AwesomeVersion("1")`.
- Construction removes a trailing dot before comparison, so `"2020.1.1."` compares as `"2020.1.1"`.

### Component: Ordering rules and comparison stages

Ordering depends on the normalized `.string`, detected `.strategy`, `.simple`, `.sections`, `section(idx)`, `.modifier`, and `.modifier_type` contracts defined by the creation, strategy, section, and modifier abilities. Mixed known strategies are comparable; only `UNKNOWN` is blocked for ordering.

Comparison is resolved in this observable order:

1. **Special container tags first.** The tags use the precedence map `{"stable": 1, "beta": 2, "latest": 3, "dev": 4}`. A special container tag is newer than any non-container version. Between two tags, the higher mapped value is newer, so `dev > latest > beta > stable`.
2. **Simple numeric versions.** If both sides are simple numeric/dotted versions, compare numeric sections from left to right.
3. **General section and modifier comparison.** Numeric sections are compared from index `0` through the larger section count. Missing or unparsable sections behave as `0`, allowing different section counts to compare naturally, e.g. `"2020.1" > "2020"` and `"1.2.3.4" > "1.2.3"`.
4. **SemVer-specific prerelease refinement.** If the general section/modifier stages do not decide a SemVer prerelease comparison, SemVer modifier precedence and numeric suffix comparison are applied.

Modifier ordering follows the shared rule that a plain release is newer than the same base version with a modifier. For recognized modifier labels, precedence is `rc` > `beta`/`b` > `alpha`/`a` > `dev`/`d`, represented by `{"rc": 3, "beta": 2, "b": 2, "alpha": 1, "a": 1, "dev": 0, "d": 0}`. Equal modifier labels compare by numeric suffix where applicable, so `"1.0b1" > "1.0b0"`.

### Component: Direct comparison helper functions

These helpers are public enough to be imported directly and should return `True` when the left operand is newer, `False` when it is older or equal under that helper, and `None` when the helper cannot decide.

#### Function: `compare_modifier_section`

**Import Path**: `from awesomeversion.comparehandlers.sections import compare_modifier_section`

**Signature:**
```python
def compare_modifier_section(
    version_a: AwesomeVersion,
    version_b: AwesomeVersion,
) -> bool | None: ...
```

**Behavior:**
- Returns `True` when `version_a` has no modifier and `version_b` has one.
- When both modifiers match the recognized modifier form, compares same-type numeric suffixes numerically; otherwise compares recognized modifier precedence using `rc`, `beta`/`b`, `alpha`/`a`, and `dev`/`d` values above.
- If both exposed modifiers are single digits, compares them as integers.
- Returns `None` when there is no modifier-based decision, such as comparing base versions `"2"` and `"1"`.

#### Function: `compare_handler_semver_modifier`

**Import Path**: `from awesomeversion.comparehandlers.modifier import compare_handler_semver_modifier`

**Signature:**
```python
def compare_handler_semver_modifier(
    version_a: AwesomeVersion,
    version_b: AwesomeVersion,
) -> bool | None: ...
```

**Behavior:**
- Applies only when at least one operand uses `AwesomeVersionStrategy.SEMVER` and both operands expose a non-`None` `modifier_type`; otherwise returns `None`.
- Uses `SEMVER_MODIFIER_MAP = {"dev": 0, "alpha": 1, "beta": 2, "rc": 3}` for differing modifier types.
- For the same modifier type, compares extracted numeric prerelease suffixes as integers.
- If the SemVer prerelease comparison reaches suffix extraction and either side lacks a numeric suffix, the helper returns `True` for the left operand. This directional behavior supports results such as `AwesomeVersion("1.0.0-beta") > AwesomeVersion("1.0.0-beta.1")`.

### Component: Comparison-based helpers and diff results

**Import Paths**:
- `from awesomeversion import AwesomeVersionDiff`
- `from awesomeversion.exceptions import AwesomeVersionCompareException`

#### Method: `AwesomeVersion.in_range`

**Signature:**
```python
def in_range(self, lowest: VersionType, highest: VersionType) -> bool: ...
```

Returns whether `self` is inclusively between `lowest` and `highest` using the same comparison semantics as `lowest <= self <= highest`. Invalid bounds raise `AwesomeVersionCompareException` with exact messages `Lowest version is not valid` or `Highest version is not valid`.

#### Method: `AwesomeVersion.diff` and subtraction

**Signatures:**
```python
def diff(self, compareto: VersionType) -> AwesomeVersionDiff: ...
def __sub__(self, compareto: object) -> AwesomeVersionDiff: ...
```

`diff()` coerces `compareto` to `AwesomeVersion` and returns an `AwesomeVersionDiff`. The subtraction operator is an alias for this helper and returns the same result with the same coercion and errors. Invalid `compareto` values raise `AwesomeVersionCompareException("Not a valid AwesomeVersion object")`, which also satisfies the base `AwesomeVersionException` hierarchy.

#### Class: `AwesomeVersionDiff`

`AwesomeVersionDiff` is exported from the package root. It stores a mapping with exactly the keys `major`, `minor`, `patch`, `modifier`, and `strategy`, and exposes read-only boolean properties with the same names. Its representation is formatted as:

```text
AwesomeVersionDiff(major=..., minor=..., patch=..., modifier=..., strategy=...)
```

The `major`, `minor`, and `patch` diff flags compare the string forms of the corresponding named sections; `modifier` compares parsed modifiers; and `strategy` compares detected strategies.

## Section and component access

`awesomeversion` exposes parsed version parts through `AwesomeVersion` so callers can inspect section counts, individual numeric sections, and common named components without manually splitting the original version string.

### Component: Public surface on `AwesomeVersion`

**Import Path**: `from awesomeversion import AwesomeVersion`

#### Class: `awesomeversion.awesomeversion.AwesomeVersion`

**Relevant constructor signature:**
```python
class AwesomeVersion(str):
    def __init__(
        self,
        version: VersionType,
        *,
        ensure_strategy: EnsureStrategyType = None,
        find_first_match: bool = False,
        **kwargs: Any,
    ) -> None: ...
```

The section/component APIs are instance members of `AwesomeVersion`. They operate on the normalized `.string` value, so prefixes such as `v`/`V` are not part of the inspected sections.

### Component: Indexed numeric section access

#### Method: `AwesomeVersion.section`

**Signature:**
```python
def section(self, idx: int) -> int: ...
```

**Parameters:**
- `idx` (`int`): section index. Normal public use is zero-based and non-negative.

**Returns:**
- `int`: the numeric value parsed from that section, or `0` when the requested non-negative section is missing or cannot be parsed.

**Behavior:**
- For `AwesomeVersionStrategy.HEXVER`, only `section(0)` is meaningful and returns `int(self.string, 16)`; all other indexes return `0`.
- For `AwesomeVersionStrategy.BUILDVER`, only `section(0)` is meaningful and returns `int(self.string)`. If conversion fails, it returns `0`; other indexes return `0`.
- For other strategies, the method uses dot-separated parts from `self.string`, but only if `idx + 1` is within the reported `sections` count. The selected part is parsed from the start of that part: optional lowercase letters may precede the digit run, and the first digit run is returned as an integer. If no such match exists, the result is `0`.
- Missing positive indexes return `0`; for example, `AwesomeVersion("1.0").section(2) == 0`.
- Negative indexes are not a supported addressing mode. Current behavior is not normalized to zero: fixed-count HexVer/BuildVer return `0` for negative indexes, while other formats may follow Python-style negative indexing when the index is within the split part list and may raise `IndexError` when it is too negative. Compatible callers should use non-negative indexes.

### Component: Section count semantics

#### Property: `AwesomeVersion.sections`

**Signature:**
```python
@property
def sections(self) -> int: ...
```

**Returns:**
- `int`: a deterministic section count for the instance, derived from normalized `.string`, `.modifier`, and `.modifier_type`.

**Behavior:**
- `AwesomeVersionStrategy.SEMVER` always reports `3` sections, including prerelease/build forms such as `1.0.0-beta.1`.
- `AwesomeVersionStrategy.HEXVER`, `AwesomeVersionStrategy.SPECIALCONTAINER`, and `AwesomeVersionStrategy.BUILDVER` always report `1`.
- All other strategies, including `UNKNOWN`, are modifier-aware: split the normalized string on `.`, ignore empty parts, and ignore a part that is exactly equal to the full parsed modifier. This means unknown values can still expose positive section counts, but a plain unknown word whose entire string is parsed as its modifier can expose zero sections.

Representative results:
- `AwesomeVersion("").sections == 0`
- `AwesomeVersion("unknown").sections == 0`
- `AwesomeVersion(None).sections == 1` and `AwesomeVersion(False).sections == 1`
- `AwesomeVersion("a.b.c").sections == 2`
- `AwesomeVersion("1.0.invalid4").sections == 2`
- `AwesomeVersion("1.0.0-beta.1").sections == 3`
- `AwesomeVersion("1.0rc1+local.1.2.3").sections == 5`
- `AwesomeVersion("1.0b2.post345.dev456").sections == 3`
- `AwesomeVersion("latest").sections == 1`

`sections` and `section(idx)` are related but not identical contracts: an unknown version may have a positive `sections` count while named components still remain unavailable.

### Component: Named version components

These properties return `AwesomeVersion` objects constructed from the corresponding numeric `section(...)` value, not raw integers or plain strings. Because `AwesomeVersion` subclasses `str` and normal comparisons coerce integer operands, values such as `AwesomeVersion("1.0").major` compare equal to both `"1"` and `1`.

#### Property: `AwesomeVersion.major`

**Signature:**
```python
@cached_property
def major(self) -> AwesomeVersion | None: ...
```

Returns `section(0)` wrapped as `AwesomeVersion` for `SEMVER`, `CALVER`, `SIMPLEVER`, `PEP440`, and `BUILDVER`. Returns `None` for `HEXVER`, `SPECIALCONTAINER`, and `UNKNOWN`.

#### Property: `AwesomeVersion.minor`

**Signature:**
```python
@cached_property
def minor(self) -> AwesomeVersion | None: ...
```

Returns `section(1)` wrapped as `AwesomeVersion` for `SEMVER`, `CALVER`, `SIMPLEVER`, and `PEP440` when at least two sections are available. Returns `None` for `BUILDVER`, `HEXVER`, `SPECIALCONTAINER`, `UNKNOWN`, and one-section versions.

#### Property: `AwesomeVersion.patch`

**Signature:**
```python
@cached_property
def patch(self) -> AwesomeVersion | None: ...
```

Returns `section(2)` wrapped as `AwesomeVersion` for `SEMVER`, `CALVER`, `SIMPLEVER`, and `PEP440` when at least three sections are available. Returns `None` when the strategy is unsupported for named patch access or the version has fewer than three counted sections.

Examples of named access:
- `AwesomeVersion("2020.1.1").major == "2020"`, `.minor == "1"`, and `.patch == "1"`
- `AwesomeVersion("1").major == "1"`, while `.minor is None` and `.patch is None`
- `AwesomeVersion("latest").major is None`, `.minor is None`, and `.patch is None`

### Component: Aliases

#### Property: `AwesomeVersion.micro`

**Signature:**
```python
@property
def micro(self) -> AwesomeVersion | None: ...
```

Direct alias for `patch`; it must return the same value semantics as `self.patch`.

#### Property: `AwesomeVersion.year`

**Signature:**
```python
@property
def year(self) -> AwesomeVersion | None: ...
```

Direct alias for `major`; it must return the same value semantics as `self.major`, giving CalVer-style callers a clearer name for the first section.

## Modifier and prerelease semantics

This ability defines how `awesomeversion` exposes prerelease/modifier text on `AwesomeVersion` objects and how modifier-aware comparison handlers decide ordering when numeric/base version sections are otherwise equal.

### Component: public `AwesomeVersion` modifier inspection

**Import Path**: `from awesomeversion import AwesomeVersion`

`AwesomeVersion` exposes modifier state through properties. These properties are permissive string-pattern checks rather than a closed enum of prerelease states, so unknown or nonstandard strings can still produce modifier values.

**Relevant property signatures:**
```python
@property
def modifier(self) -> str | None: ...

@property
def modifier_type(self) -> str | None: ...

@property
def alpha(self) -> bool: ...

@property
def beta(self) -> bool: ...

@property
def dev(self) -> bool: ...

@property
def release_candidate(self) -> bool: ...
```

**Property contracts:**
- `modifier`: returns parsed modifier text, or `None` when no modifier-like text is found. `AwesomeVersionStrategy.SPECIALCONTAINER` and `AwesomeVersionStrategy.HEXVER` always return `None`; all other strategies, including `UNKNOWN`, may parse the last dot-separated section or the SemVer prerelease part. Examples: `AwesomeVersion("1.0.0-beta.2").modifier == "beta.2"`, `AwesomeVersion("a.b.c").modifier == "c"`, and `AwesomeVersion("1.0.invalid4").modifier == "invalid4"`.
- `modifier_type`: returns the alphabetic token parsed from `modifier`, not a validated enum. It may be canonical prerelease text such as `"alpha"`, `"beta"`, `"dev"`, `"rc"`, short forms such as `"a"`, `"b"`, `"d"`, PEP 440-style values such as `"post"`, or arbitrary tokens such as `"invalid"`/`"c"`. It returns `None` for `HEXVER` and when the current modifier text does not match the modifier pattern, e.g. numeric-only SemVer prereleases.
- `alpha`: returns `True` exactly when `modifier` is truthy and contains the substring `"a"`; there is no fallback check against `.string`.
- `beta`: when `modifier` is truthy, returns whether `"b"` appears in it; otherwise returns whether `"beta"` appears in `.string`.
- `dev`: when `modifier` is truthy, returns whether `"d"` appears in it; otherwise returns whether `"dev"` appears in `.string`.
- `release_candidate`: when `modifier` is truthy, returns whether `"rc"` appears in it; otherwise returns whether `"rc"` appears in `.string`.

Because the boolean properties use substring checks, they can be true by coincidence: `"beta"` also makes `alpha` true because it contains `"a"`, and an unknown modifier such as `"invalid4"` makes both `alpha` and `dev` true. SemVer modifier parsing depends on the prerelease portion and the package modifier pattern; complex prerelease forms such as multi-dot prerelease identifiers may expose `modifier` while leaving `modifier_type` as `None`.

### Component: generic modifier comparison for section-based versions

**Import Path**: `from awesomeversion.comparehandlers.sections import compare_modifier_section`

#### Function: `awesomeversion.comparehandlers.sections.compare_modifier_section`

**Signature:**
```python
def compare_modifier_section(
    version_a: AwesomeVersion,
    version_b: AwesomeVersion,
) -> bool | None: ...
```

**Returns:**
- `True` if this partial handler decides `version_a` is newer than `version_b` by modifier semantics.
- `False` if it decides `version_a` is older or not greater.
- `None` when it cannot decide and the broader comparison pipeline should continue or default.

**Behavior:**
- If `version_a.modifier is None` and `version_b.modifier is not None`, returns `True`; a release without a modifier sorts above a prerelease/modifier of the same base when this handler is reached.
- If both sides have modifiers, it parses each operand’s last dot-separated section as modifier text. When both parsed modifier types are identical, their numeric suffixes are compared as integers; a missing suffix is treated as `0`. For example, `"1.0.b1"` is greater than `"1.0.b0"`.
- When modifier types differ and both are recognized, precedence is `rc` (3) > `beta`/`b` (2) > `alpha`/`a` (1) > `dev`/`d` (0). Examples: `"1.0.rc2"` is greater than `"1.0.dev1"`, and `"1.0.dev0"` is not greater than `"1.0.alpha1"`.
- If one or both parsed types are unrecognized, the handler returns `False` from its fallback path rather than assigning a precedence. For example, `compare_modifier_section(AwesomeVersion("1.0.b2"), AwesomeVersion("1.0.invalid4"))` returns `False`.
- If `version_a` has a modifier and `version_b` does not, there is no explicit inverse branch in this function; that case may return `None` unless another parsing branch decides. This asymmetry is intentional for a partial decision function used by the full comparison pipeline.
- If both `modifier` values are single decimal digits and normal modifier parsing does not apply, it compares those digits numerically.
- For valid `AwesomeVersion` operands, this handler does not raise package-specific exceptions.

### Component: SemVer-specific prerelease ordering

**Import Path**: `from awesomeversion.comparehandlers.modifier import compare_handler_semver_modifier`

#### Function: `awesomeversion.comparehandlers.modifier.compare_handler_semver_modifier`

**Signature:**
```python
def compare_handler_semver_modifier(
    version_a: AwesomeVersion,
    version_b: AwesomeVersion,
) -> bool | None: ...
```

**Returns:**
- `True` if this partial handler decides `version_a` is newer.
- `False` if it decides `version_a` is older.
- `None` when SemVer-specific modifier comparison does not apply.

**Behavior:**
- Applies only when at least one operand has strategy `AwesomeVersionStrategy.SEMVER` and both operands have non-`None` `modifier_type`. Equal SemVer-looking inputs without parsed modifier types return `None`.
- For different recognized modifier types, precedence is controlled by `SEMVER_MODIFIER_MAP = {"dev": 0, "alpha": 1, "beta": 2, "rc": 3}`; the higher value is newer.
- For equal modifier types, it compares the numeric suffix extracted from each SemVer prerelease modifier as an integer, so `"1.0.0-beta.10"` is greater than `"1.0.0-beta.9"`.
- If same-type numeric suffix extraction fails or yields an empty value on either side, the handler returns `True`. This produces ordering such as `"1.0.0-beta" > "1.0.0-beta.1"` and `"1.0.0-beta1" > "1.0.0-beta"`.
- For valid `AwesomeVersion` operands, this handler does not raise package-specific exceptions.

### Component: modifier ordering in full comparisons

Full `AwesomeVersion` ordering uses these modifier handlers as partial decision functions after more general container, simple, and numeric-section comparisons. The first non-`None` handler result decides the comparison; if no handler decides, the comparison result is `False`. As a result, release-vs-prerelease ordering, recognized modifier precedence (`rc > beta > alpha > dev`), and SemVer numeric prerelease suffix ordering all participate in normal expressions such as `AwesomeVersion("1.0.0") > AwesomeVersion("1.0.0-beta1")`, `AwesomeVersion("2021.1.0b1") > AwesomeVersion("2021.1.0dev0")`, and `AwesomeVersion("6.0") > AwesomeVersion("6.0.rc1")`.

## Special container tag ordering

`awesomeversion` treats a small, exact set of container-oriented tags as a dedicated strategy so they can be compared with ordinary versions and with each other using the normal `AwesomeVersion` comparison operators.

### Component: Public surface for container tags

**Import Path**: `from awesomeversion import AwesomeVersion`
**Related enum imports**: `from awesomeversion import AwesomeVersionStrategy` (package-root re-export) and `from awesomeversion.strategy import AwesomeVersionStrategy`

#### Class: `AwesomeVersion`

```python
class AwesomeVersion(str):
    def __init__(
        self,
        version: VersionType,
        *,
        ensure_strategy: EnsureStrategyType = None,
        find_first_match: bool = False,
        **kwargs: Any,
    ) -> None: ...
```

For this feature, the relevant public members are:

```python
@property
def strategy(self) -> AwesomeVersionStrategy: ...

@property
def beta(self) -> bool: ...

@property
def dev(self) -> bool: ...

@property
def modifier(self) -> str | None: ...

@property
def modifier_type(self) -> str | None: ...

@property
def sections(self) -> int: ...

def __lt__(self, compareto: VersionType) -> bool: ...
def __gt__(self, compareto: VersionType) -> bool: ...
def __le__(self, compareto: object) -> bool: ...
def __ge__(self, compareto: object) -> bool: ...
```

#### Enum: `AwesomeVersionStrategy`

`AwesomeVersionStrategy.SPECIALCONTAINER` is the strategy returned for supported container tags. Its user-visible value is the string `"SpecialContainer"`.

### Component: Classification contract

Special-container matching happens after normal `AwesomeVersion` construction normalization. The input is converted to a string, surrounding whitespace is stripped, a trailing dot is removed, and `.string` removes supported leading version prefixes such as `v`, `V`, `v.`, and `V.`. Classification then checks the normalized `.string` value.

Only these exact normalized strings classify as `AwesomeVersionStrategy.SPECIALCONTAINER`:

- `"dev"`
- `"latest"`
- `"beta"`
- `"stable"`

Matching is full-string and case-sensitive. Other spellings or lookalikes, such as `"Latest"`, `"DEV"`, `"beta1"`, `"stable-1"`, or text containing one of the tags as only a substring, are not special-container tags; they fall through to the other strategy rules or become `AwesomeVersionStrategy.UNKNOWN`.

Because matching uses `.string`, normalized prefixed forms classify by their prefix-free value: for example, a value whose normalized `.string` is `"latest"` is a special container tag.

### Component: Observable properties on special-container versions

For an `AwesomeVersion` whose `strategy` is `AwesomeVersionStrategy.SPECIALCONTAINER`:

- `valid` is `True` because the strategy is known.
- `sections == 1`.
- `modifier is None`.
- `modifier_type is None`.
- `major is None`, `minor is None`, and `patch is None`; these accessors return `None`, not an error.
- `year` follows `major` and is therefore `None`.
- `micro` follows `patch` and is therefore `None`.
- `alpha` and `release_candidate` are `False` for the supported container tags.
- `beta` is `True` for the literal normalized tag `"beta"`; it is `False` for `"dev"`, `"latest"`, and `"stable"`.
- `dev` is `True` for the literal normalized tag `"dev"`; it is `False` for `"beta"`, `"latest"`, and `"stable"`.

### Component: Ordering contract

Container tags participate in the same public operators as ordinary versions: `>`, `>=`, `<`, `<=`, `==`, and `!=`. The observable precedence among container tags, from newest to oldest, is:

1. `dev`
2. `latest`
3. `beta`
4. `stable`

When both operands are special-container tags, the higher item in that list compares greater. Examples of required outcomes are:

- `AwesomeVersion("dev") > AwesomeVersion("latest")`
- `AwesomeVersion("latest") > AwesomeVersion("beta")`
- `AwesomeVersion("beta") > AwesomeVersion("stable")`
- `AwesomeVersion("stable") > AwesomeVersion("latest")` is `False`

When exactly one operand is a special-container tag, the special-container version sorts newer than any non-special known version:

- `AwesomeVersion("latest") > AwesomeVersion("1.0.0b6")` is `True`.
- `AwesomeVersion("latest") > AwesomeVersion("2020.21.1")` is `True`.
- `AwesomeVersion("1.0.0") > AwesomeVersion("latest")` is `False`.
- Equivalently, `AwesomeVersion("1.0.0") < AwesomeVersion("latest")` is `True`.

Identical normalized strings compare equal and are not greater or less than each other. Consequently, `AwesomeVersion("latest") == "latest"` is `True`, while `AwesomeVersion("latest") > AwesomeVersion("latest")` and `AwesomeVersion("latest") < AwesomeVersion("latest")` are both `False`; `>=` and `<=` include equality as usual.

Internally, container-aware comparison is applied before ordinary numeric-section and modifier comparison so these special tags keep the precedence rules above even when compared against otherwise valid BuildVer, CalVer, SemVer, SimpleVer, PEP 440, or HexVer values.

## Version range and diff helpers

This ability provides two convenience workflows layered on top of normal `AwesomeVersion` comparison: inclusive range checks and structured change summaries. Range checks return a boolean using the same ordering rules as ordinary comparisons; diffs return an `AwesomeVersionDiff` result with explicit flags for major, minor, patch, modifier, and strategy changes.

### Component: Inclusive range checks on `AwesomeVersion`

**Import Path**: `from awesomeversion import AwesomeVersion`
Supported source-module form: `from awesomeversion.awesomeversion import AwesomeVersion`

#### Method: `AwesomeVersion.in_range`

**Signature:**
```python
def in_range(self, lowest: VersionType, highest: VersionType) -> bool: ...
```

**Parameters:**
- `lowest`: lower bound; accepts the same comparable inputs as version comparisons: `AwesomeVersion`, `str`, `int`, or `float`.
- `highest`: upper bound; accepts the same input types.

**Returns:**
- `True` when `lowest <= self <= highest`; otherwise `False`. Both bounds are inclusive, so a version equal to either endpoint is in range.

**Raises:**
- `awesomeversion.exceptions.AwesomeVersionCompareException` with message `Lowest version is not valid` when `lowest` is not an accepted version-like type.
- `awesomeversion.exceptions.AwesomeVersionCompareException` with message `Highest version is not valid` when `highest` is not an accepted version-like type.
- After successful bound coercion, any strategy/ordering failure is the normal comparison failure. For example, an unknown-version bound can still raise the usual comparison error such as `Can't compare <unknown bad> and <BuildVer 1>` rather than one of the custom low/high messages.

**Notes:**
- The method coerces only the two bounds up front; `self` is the existing `AwesomeVersion` instance.
- Ordering semantics, including special container tags, modifiers, and unknown-strategy rejection, are exactly the same as for `<=` and `>=` comparisons.

### Component: Structured version diffs and subtraction alias

**Import Path**: `from awesomeversion import AwesomeVersion, AwesomeVersionDiff`
Supported source-module form: `from awesomeversion.awesomeversion import AwesomeVersion, AwesomeVersionDiff`

#### Method: `AwesomeVersion.diff`

**Signature:**
```python
def diff(self, compareto: VersionType) -> AwesomeVersionDiff: ...
```

**Parameters:**
- `compareto`: version-like value to compare against; accepts `AwesomeVersion`, `str`, `int`, or `float`.

**Returns:**
- An `AwesomeVersionDiff` with five boolean flags: `major`, `minor`, `patch`, `modifier`, and `strategy`.

**Raises:**
- `awesomeversion.exceptions.AwesomeVersionCompareException` with message `Not a valid AwesomeVersion object` when `compareto` is not a supported type, such as `None`. This exception is also an `AwesomeVersionException` through inheritance.

**Diff flag behavior:**
- `major`, `minor`, and `patch` compare the string form of the corresponding component properties on both versions. Missing components are therefore compared as the string form of the property result, not normalized numerically to `0`; for example, a missing patch component can differ from a patch component of `0`.
- `modifier` is `True` when the parsed modifier values differ.
- `strategy` is `True` when the detected `AwesomeVersionStrategy` values differ.
- For `AwesomeVersion("2020.12.1")`, representative results are: `.diff("2021.12.1").major is True`, `.diff("2021.11.1").minor is True`, `.diff("2021.12.2").patch is True`, `.diff("2021.12.1dev2").modifier is True`, and `.diff("2.11.1").strategy is True`.

#### Operator: `AwesomeVersion.__sub__`

**Signature:**
```python
def __sub__(self, compareto: object) -> AwesomeVersionDiff: ...
```

The subtraction operator is a public alias for `diff`: `version - other` returns `version.diff(other)` and shares the same accepted inputs, return type, and `AwesomeVersionCompareException("Not a valid AwesomeVersion object")` behavior for unsupported operands.

### Component: `AwesomeVersionDiff` result object

**Import Path**: `from awesomeversion import AwesomeVersionDiff`
Supported source-module form: `from awesomeversion.awesomeversion import AwesomeVersionDiff`

#### Class: `awesomeversion.awesomeversion.AwesomeVersionDiff`

**Signature:**
```python
class AwesomeVersionDiff:
    def __init__(self, changes: Dict[str, bool]) -> None: ...
```

**Constructor schema:**
- `changes` must provide boolean values for the five public fields: `major`, `minor`, `patch`, `modifier`, and `strategy`.
- Those keys drive all public properties and the representation. Missing required keys are not silently defaulted.
- No general mapping protocol, item access API, or custom equality behavior is part of this result contract.

**Public properties:**
- `awesomeversion.awesomeversion.AwesomeVersionDiff.major -> bool`: `True` when the major component changed.
- `minor -> bool`: `True` when the minor component changed.
- `patch -> bool`: `True` when the patch component changed.
- `modifier -> bool`: `True` when the parsed modifier changed.
- `awesomeversion.awesomeversion.AwesomeVersionDiff.strategy -> bool`: `True` when the detected strategy changed.

**Representation:**
```text
AwesomeVersionDiff(major={major}, minor={minor}, patch={patch}, modifier={modifier}, strategy={strategy})
```
The placeholders are the actual boolean property values rendered with Python boolean spelling (`True`/`False`), for example the representation always starts with `AwesomeVersionDiff(` and includes fields in the order `major`, `minor`, `patch`, `modifier`, `strategy`.

## Public API constants and exceptions

This ability defines the package-level API surface for consumers: root re-exports for the main version types, strategy constants, and the package-specific exception hierarchy used by comparison and strategy-enforcement operations.

### Component: Package-root public exports

**Import Path**: `import awesomeversion`

The package root must expose these public attributes:

- `awesomeversion.AwesomeVersion`
- `awesomeversion.AwesomeVersionCompareException`
- `awesomeversion.AwesomeVersionDiff`
- `awesomeversion.AwesomeVersionException`
- `awesomeversion.AwesomeVersionStrategy`
- `awesomeversion.AwesomeVersionStrategyException`
- `awesomeversion.COMPARABLE_STRATEGIES`

The same names are directly importable from the root package:

```python
from awesomeversion import (
    AwesomeVersion,
    AwesomeVersionCompareException,
    AwesomeVersionDiff,
    AwesomeVersionException,
    AwesomeVersionStrategy,
    AwesomeVersionStrategyException,
    COMPARABLE_STRATEGIES,
)
```

`awesomeversion.__all__` is part of the public export contract. It contains exactly this ordered list of strings:

```python
[
    "AwesomeVersion",
    "AwesomeVersionCompareException",
    "AwesomeVersionDiff",
    "AwesomeVersionException",
    "AwesomeVersionStrategy",
    "AwesomeVersionStrategyException",
    "COMPARABLE_STRATEGIES",
]
```

`from awesomeversion import *` should therefore export exactly those seven public names.

### Component: Public exception hierarchy

**Import Paths**:
- Primary root imports: `from awesomeversion import AwesomeVersionException, AwesomeVersionCompareException, AwesomeVersionStrategyException`
- Module imports: `from awesomeversion.exceptions import AwesomeVersionException, AwesomeVersionCompareException, AwesomeVersionStrategyException`

#### Classes

```python
class AwesomeVersionException(Exception): ...
class AwesomeVersionCompareException(AwesomeVersionException): ...
class AwesomeVersionStrategyException(AwesomeVersionException): ...
```

`AwesomeVersionException` is the base package-specific exception. `AwesomeVersionCompareException` and `AwesomeVersionStrategyException` are marker subclasses of `AwesomeVersionException`. These exception classes do not define custom initialization, custom fields, or message formatting; messages are passed through normal `Exception` construction by the public operations that raise them.

**Comparison-related error contract:** comparison and coercion operations raise `AwesomeVersionCompareException("Not a valid AwesomeVersion object")` when an operand cannot be treated as an `AwesomeVersion`, `str`, `int`, or `float`. Comparisons involving a version whose detected strategy is `AwesomeVersionStrategy.UNKNOWN` raise `AwesomeVersionCompareException` with messages shaped by the two operands, including:

- `Can't compare <CalVer 2020.12.1> and <unknown string>`
- `Can't compare <CalVer 2020.12.1> and <unknown >`
- `Can't compare <CalVer 2020.12.1> and <unknown None>`

`AwesomeVersion.in_range(...)` reports invalid bounds with `AwesomeVersionCompareException` and these exact messages:

- `Lowest version is not valid`
- `Highest version is not valid`

**Strategy-related error contract:** `AwesomeVersion(..., ensure_strategy=...)` raises `AwesomeVersionStrategyException` for invalid or unsatisfied strategy constraints. Supplying `AwesomeVersionStrategy.UNKNOWN` as an allowed strategy is rejected with:

- `Can't use unknown as ensure_strategy`

When the parsed strategy is not among the allowed strategies, the message is:

- `Strategy {detected_strategy_value} does not match {allowed_strategy_values_list} for {original_version}`

Representative exact messages include:

- `Strategy unknown does not match ['SemVer', 'CalVer'] for whatever`
- `Strategy CalVer does not match ['SemVer'] for 2021.12`

### Component: Strategy enum

**Import Paths**:
- Root import: `from awesomeversion import AwesomeVersionStrategy`
- Module import: `from awesomeversion.strategy import AwesomeVersionStrategy`

```python
class AwesomeVersionStrategy(str, Enum): ...
```

`AwesomeVersionStrategy` subclasses both `str` and `Enum`. Its members compare as their string values when compared to raw strings, while normal enum string/repr behavior remains available; for example, `AwesomeVersionStrategy.SEMVER.value == "SemVer"` and `str(AwesomeVersionStrategy.SEMVER) == "AwesomeVersionStrategy.SEMVER"`. Iterating over the enum yields members in declaration order.

Members and values, in declaration order:

- `AwesomeVersionStrategy.BUILDVER` = `"BuildVer"`
- `AwesomeVersionStrategy.CALVER` = `"CalVer"`
- `AwesomeVersionStrategy.HEXVER` = `"HexVer"`
- `AwesomeVersionStrategy.SEMVER` = `"SemVer"`
- `AwesomeVersionStrategy.SIMPLEVER` = `"SimpleVer"`
- `AwesomeVersionStrategy.PEP440` = `"PEP 440"`
- `AwesomeVersionStrategy.UNKNOWN` = `"unknown"`
- `AwesomeVersionStrategy.SPECIALCONTAINER` = `"SpecialContainer"`

These enum members are returned by `AwesomeVersion.strategy`, accepted by `AwesomeVersion(..., ensure_strategy=...)`, and used in public exception messages through their `.value` strings.

### Component: Comparable strategy constant

**Import Paths**:
- Root import: `from awesomeversion import COMPARABLE_STRATEGIES`
- Module import: `from awesomeversion.strategy import COMPARABLE_STRATEGIES`

```python
COMPARABLE_STRATEGIES: list[AwesomeVersionStrategy]
```

`COMPARABLE_STRATEGIES` is a concrete `list`, not a tuple, set, or frozenset. It contains `AwesomeVersionStrategy` members in enum declaration order, excluding only `AwesomeVersionStrategy.UNKNOWN` and `AwesomeVersionStrategy.SPECIALCONTAINER`:

```python
[
    AwesomeVersionStrategy.BUILDVER,
    AwesomeVersionStrategy.CALVER,
    AwesomeVersionStrategy.HEXVER,
    AwesomeVersionStrategy.SEMVER,
    AwesomeVersionStrategy.SIMPLEVER,
    AwesomeVersionStrategy.PEP440,
]
```

The list order is behaviorally relevant when the value is passed as `ensure_strategy`, because strategy enforcement checks allowed strategies in iterable order before falling back to the package-wide detection order.

### Component: Re-exported core classes

**Import Path**: `from awesomeversion import AwesomeVersion, AwesomeVersionDiff`

The package root re-exports the two main data types as part of the same public surface:

```python
class AwesomeVersion(str): ...
class AwesomeVersionDiff: ...
```

`AwesomeVersion` is the primary version object, and `AwesomeVersionDiff` is the structured result returned by `AwesomeVersion.diff(...)` and the `AwesomeVersion - other` operator. Their construction, comparison, and diff-field behavior are defined by the corresponding version-object and diff helper contracts; this public API ability requires that both names are available from the package root alongside `AwesomeVersionStrategy`, `COMPARABLE_STRATEGIES`, `AwesomeVersionException`, `AwesomeVersionCompareException`, and `AwesomeVersionStrategyException`.

## Regex and validation utilities

This utility layer supplies the reusable regex and validation primitives used by version strategy detection, substring extraction, section/modifier parsing, and HexVer validation. The supported import forms are from the concrete submodules `awesomeversion.utils.regex` and `awesomeversion.utils.validate`; `awesomeversion.utils` itself does not re-export these names.

### Component: Fixed precompiled regex lookup

**Import Path**: `from awesomeversion.utils.regex import get_compiled_pattern`

#### Function: `awesomeversion.utils.regex.get_compiled_pattern`

**Signature:**
```python
def get_compiled_pattern(pattern_name: str) -> Pattern[str] | None: ...
```

**Parameters:**
- `pattern_name` (`str`): the fixed registry name of a precompiled pattern.

**Returns:**
- `Pattern[str]`: the stored precompiled `re.Pattern` object for a supported name.
- `None`: when `pattern_name` is not registered.

**Registered names:** this repository registers exactly these lookup keys:
- `"BUILDVER_FULL"` — full-string digit pattern, equivalent to `^\d+$`.
- `"HEXVER_FULL"` — full-string prefixed hexadecimal pattern, equivalent to `^0x[A-Fa-f0-9]+$`.
- `"SPECIAL_CONTAINER_FULL"` — full-string special container tag pattern for `latest`, `dev`, `stable`, or `beta`.
- `"IS_SINGLE_DIGIT"` — helper pattern matching exactly one digit.
- `"DIGIT"` — helper pattern used to extract a digit run from a section-like string.
- `"MODIFIER"` — helper pattern used to parse modifier text and its numeric suffix.

**Notes (Logic & Behavior):**
- `get_compiled_pattern` is a fixed-name lookup helper only. It must not compile arbitrary input and must have no side effects.
- For supported names, repeated calls return the same stored compiled pattern object for that name.
- Unknown names are non-errors; for example, `get_compiled_pattern("NON_EXISTENT_PATTERN") is None`.

### Component: Regex module exports used by strategy and modifier parsing

The `awesomeversion.utils.regex` submodule also exposes regex constants and cached compiler helpers that the rest of the package imports directly.

#### Cached compiler helpers

```python
def compile_regex(pattern: str) -> Pattern[str]: ...
def generate_full_string_regex(string: str) -> Pattern[str]: ...
```

- `compile_regex` returns `re.compile(pattern)` and is `lru_cache`-backed with `maxsize=128`; repeated calls with the same `pattern` reuse the same compiled pattern object while it remains cached.
- `generate_full_string_regex` returns a compiled pattern for `^` + `string` + `$` without escaping or otherwise transforming `string`. It is `lru_cache`-backed with `maxsize=32` and uses the same compiled-pattern semantics as `compile_regex`.
- Strategy descriptions use these full-string compiled patterns, while first-match extraction may use `compile_regex` with an unanchored strategy regex string.

#### Module-level regex constants

`awesomeversion.utils.regex` must define these names for direct imports by the strategy, version, and comparison components:

- Strategy regex strings: `RE_BUILDVER`, `RE_CALVER`, `RE_HEXVER`, `RE_PEP440`, `RE_SEMVER`, `RE_SPECIAL_CONTAINER`, and `RE_SIMPLE`.
  - `RE_BUILDVER` matches one or more digits (`\d+`).
  - `RE_HEXVER` matches lowercase-prefixed hexadecimal text shaped like `0x[A-Fa-f0-9]+`.
  - `RE_SPECIAL_CONTAINER` matches exactly one of `latest`, `dev`, `stable`, or `beta` when used through full-string generation.
  - `RE_SIMPLE` recognizes dotted numeric simple versions with an optional leading `v`/`V` prefix.
  - `RE_CALVER`, `RE_SEMVER`, and `RE_PEP440` provide the repository’s CalVer, SemVer, and PEP 440 matching shapes described in the strategy-detection behavior.
- Helper compiled patterns: `RE_MODIFIER`, `RE_DIGIT`, and `RE_IS_SINGLE_DIGIT`.
  - `RE_MODIFIER` exposes capture groups sufficient to identify modifier type text and an optional numeric suffix.
  - `RE_DIGIT` exposes the first numeric run from strings that may include surrounding lowercase letters.
  - `RE_IS_SINGLE_DIGIT` matches exactly one decimal digit.

### Component: Hexadecimal validation for HexVer matching

**Import Path**: `from awesomeversion.utils.validate import value_is_base16`

#### Function: `awesomeversion.utils.validate.value_is_base16`

**Signature:**
```python
def value_is_base16(value: str) -> bool: ...
```

**Parameters:**
- `value` (`str`): value to validate as base-16 input.

**Returns:**
- `True` when `int(value, 16)` succeeds.
- `False` when `int(value, 16)` raises `ValueError` for an invalid hexadecimal string.

**Raises:**
- Invalid hexadecimal strings do not propagate `ValueError`; they return `False`.
- Exceptions other than `ValueError` are not part of the normalized invalid-string path and may propagate for unsupported input types.

**Notes (Logic & Behavior):**
- Observable examples: `value_is_base16("0x0") is True`, `value_is_base16("0xah") is False`, and `value_is_base16("0") is True`.
- HexVer strategy detection combines the `RE_HEXVER` shape with this validator, so the validator accepts any string Python can parse in base 16, while the strategy regex controls whether a version string is classified as HexVer.

These utilities are intentionally small, but their names and behavior are shared across the package: strategy construction depends on the strategy regex strings and full-string compiler, modifier and section comparison depend on the helper patterns, and HexVer classification depends on `awesomeversion.utils.validate.value_is_base16`.

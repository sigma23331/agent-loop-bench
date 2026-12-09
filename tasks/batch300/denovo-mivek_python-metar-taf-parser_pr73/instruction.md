Implement the Python repository from scratch in `/workspace/python-metar-taf-parser` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`python-metar-taf-parser` is a Python library for decoding aviation weather bulletins in the METAR and TAF formats into structured Python objects. It is aimed at applications that need to consume raw operational weather strings and work with their contents programmatically, rather than treating them as opaque text.

The main interface is a small Python API centered on `MetarParser`, `TAFParser`, and a dedicated remark parser. These parsers tokenize encoded reports, recognize standard weather groups, and populate a domain model that captures station metadata, issue times, validity windows, winds, visibility, clouds, weather phenomena, runway information, trends, and TAF-specific hazard layers such as icing and turbulence. The library also includes a translation-backed remark pipeline so `RMK` sections can be expanded into normalized human-readable strings using bundled locale catalogs.

Major workflows in the repository include:
- **METAR parsing** into `Metar` objects with temperatures, altimeter settings, runway visual range or deposit data, NOSIG markers, and embedded trend groups.
- **TAF parsing** into `TAF` objects with forecast validity, FM/BECMG/TEMPO/PROB trend sections, dated temperature forecasts, wind shear, icing, and turbulence layers.
- **Shared token decoding** for common report elements such as wind, wind variation, visibility in meters or statute miles, vertical visibility, cloud layers, CAVOK, and weather condition codes.
- **Remark interpretation and localization** that converts encoded `RMK` text into translated descriptive strings based on the host locale, with English fallback.

In practice, users primarily interact with this repository as an importable parsing toolkit: pass a raw METAR or TAF message to the parser, then inspect the returned object graph for downstream validation, display, or analysis.

## METAR and TAF parsing entry points

The parser entry points convert raw aviation weather strings into mutable domain objects: `MetarParser` handles METAR-style reports whose first token is the station, while `TAFParser` handles forecast messages that begin with `TAF`. Both preserve the original message on the returned object, populate report metadata and weather fields, and leave unrecognized tokens ignored unless a recognized sub-parser raises an error.

### Component: METAR parser entry point

#### Class: `metar_taf_parser.parser.parser.MetarParser`

**Import Path**: `from metar_taf_parser.parser.parser import MetarParser`

**Signature:**
```python
class MetarParser(AbstractParser):
    def __init__(self): ...
    def parse(self, input: str): ...
```

**`parse(input: str)` contract:**
- Returns a `Metar` object. The parser always creates this object for normal execution and assigns `metar.message = input`.
- The input is assumed to start directly with the station code, not with a literal `METAR` prefix. Token 0 becomes `metar.station`; token 1 is parsed as `ddhhmmZ`-style delivery time, setting `metar.day` and `metar.time` to a `datetime.time` with hour and minute.
- No top-level shape validation is performed before indexing those first tokens. Empty, too-short, or malformed delivery-time input may propagate built-in exceptions such as `IndexError` or `ValueError`; it does not return `None` and does not wrap these cases in `ParseError`.
- Tokenization treats whitespace and a trailing `=` as separators while preserving fractional statute-mile visibility such as `1 1/2SM` as one token.
- Parsed report-level fields include shared weather content (`wind`, `visibility`, `vertical_visibility`, `wind_shear`, `cavok`, `clouds`, `weather_conditions`), METAR-specific fields (`temperature`, `dew_point`, `altimeter`, `runways_info`, `nosig`), `flags`, flag-derived boolean properties (`auto`, `nil`, `amendment`, `corrected`, `canceled`), ordered `trends`, and optional `remarks` / `remark`.
- Flag tokens such as `AUTO` and `NIL` are added to the returned object’s `flags` set, making the corresponding boolean properties true.
- `CAVOK` sets `cavok` true and stores the visibility distance string `'> 10km'`. `NOSIG` sets `nosig` true.
- Unknown tokens that are neither shared weather, flags, `NOSIG`, trend starters, remarks, nor recognized METAR-specific fields are silently ignored.
- `RMK` stops normal parsing for the METAR. The remaining tokens are decoded as remarks; `remarks` receives the list of decoded strings and `remark` receives those strings joined by single spaces.

**METAR trend behavior:**
- Each `TEMPO` or `BECMG` token starts a new `MetarTrend` appended to `metar.trends` in encounter order.
- A trend consumes following tokens until the next `TEMPO`/`BECMG` or the end of the report. Tokens inside a METAR trend are parsed as shared weather content only; METAR-only fields such as altimeter or runway groups are not applied to trends.
- Inside a trend, `FMhhmm`, `TLhhmm`, and `AThhmm` append time markers in encounter order with `TimeIndicator.FM`, `TimeIndicator.TL`, or `TimeIndicator.AT` and the parsed hour/minute.

### Component: TAF parser entry point

#### Class: `TAFParser`

**Import Path**: `from metar_taf_parser.parser.parser import TAFParser`

**Signature:**
```python
class TAFParser(AbstractParser):
    def __init__(self): ...
    def parse(self, input: str): ...
```

**`parse(input: str)` contract:**
- Returns a populated `TAF` object when the first parsed token is `TAF`.
- For non-empty input whose first parsed token is not `TAF`, returns `None`.
- Malformed or degenerate input can still fail before or after that prefix check. For example, empty input or a message with `TAF` but not enough following header tokens may propagate built-in indexing or value-conversion errors rather than returning `None`.
- A duplicated leading prefix is accepted: `TAF TAF ...` is parsed as a normal TAF after skipping the second `TAF`.
- After the required prefix, at most one leading flag token is consumed before the station token. Additional flag tokens encountered later in the main body, such as `CNL`, are also recognized during body parsing.
- The returned `TAF` preserves `taf.message = input` and populates `station`, `day`, `time`, `validity`, shared weather fields, hazard-layer lists, `flags`, flag-derived booleans (`amendment`, `corrected`, `canceled`, `nil`, `auto`), optional `max_temperature` / `min_temperature`, ordered `trends`, and optional `remarks` / `remark`.
- `TX...` and `TN...` forecast temperature tokens populate root-level `taf.max_temperature` and `taf.min_temperature` as dated temperature objects with `temperature`, `day`, and `hour`.
- Physical newlines are not significant for trend recognition: the parser treats single-line and multi-line forecasts equivalently by splitting forecast-change groups before parsing them in order. Forecast temperature tokens found on the final logical trend line are attached back to the root TAF rather than left on that trend.
- `RMK` in the main body stops main-body weather parsing and stores decoded remarks on the root `TAF`. `RMK` inside a trend stops parsing for that trend and stores remarks on that trend.

**TAF trend behavior:**
- Each logical forecast-change group after the main line appends exactly one trend to `taf.trends` in encounter order.
- `FMddhhmm` creates a trend of type `WeatherChangeType.FM` with validity fields `start_day`, `start_hour`, and `start_minutes` from the token.
- `BECMG`, `TEMPO`, and `INTER` create trends of the corresponding type; a `ddhh/ddhh` token inside the group sets `validity.start_day`, `start_hour`, `end_day`, and `end_hour`.
- `PROBnn` alone creates a `WeatherChangeType.PROB` trend with `probability == nn`. `PROBnn TEMPO ...` creates a `WeatherChangeType.TEMPO` trend with the same `probability` value.
- Trend content is parsed with the same shared weather and TAF hazard handling as the main body, so wind, visibility, clouds, weather conditions, wind shear, icing, and turbulence can appear on either the root forecast or individual trends.

### Component: parse errors surfaced by entry-point parsing

#### Class: `metar_taf_parser.commons.exception.ParseError`

**Import Path**: `from metar_taf_parser.commons.exception import ParseError`

**Signature:**
```python
class ParseError(Exception):
    def __init__(self, message: str): ...
    def message(self): ...
```

`metar_taf_parser.commons.exception.ParseError` is the parser-specific exception type used when a recognized parser path cannot decode a malformed token cleanly.

**Constructor and accessor:**
- `ParseError(message: str)` stores the supplied string.
- `metar_taf_parser.commons.exception.ParseError.message(self)` is a zero-argument instance method returning exactly that stored string.
- Do not rely on `str(error)`, `error.args`, or a public `message` attribute for the parser-supplied text; `message()` is the supported accessor.

**Raised behavior relevant to entry points:**
- `MetarParser.parse()` does not catch `ParseError`. A recognized but incomplete runway token can therefore propagate `ParseError` to the caller, with `error.message()` equal to the localized text for `ErrorCode.IncompleteRunwayInformation`.
- Built-in errors caused by malformed report headers are separate from `ParseError` and may propagate unchanged as described above.

## Structured weather domain models

Parsed METAR and TAF messages are represented as mutable model objects with property-based fields. The same shared weather container surface is used for full reports and trend groups, while report models add metadata, runway information, TAF validity windows, forecast temperatures, and TAF hazard lists.

### Component: Shared primitive weather fields

#### Class: `metar_taf_parser.model.model.Wind`

**Import Path**: `from metar_taf_parser.model.model import Wind`

**Signature:**
```python
class Wind:
    def __init__(self) -> None: ...
```

`Wind` is a mutable property container. On construction, all public properties are `None`: `speed`, `direction`, `degrees`, `gust`, `min_variation`, `max_variation`, and `unit`. All seven properties are readable and settable.

#### Class: `metar_taf_parser.model.model.Visibility`

**Import Path**: `from metar_taf_parser.model.model import Visibility`

**Signature:**
```python
class Visibility:
    def __init__(self) -> None: ...
```

`Visibility` is a mutable property container. `distance`, `min_distance`, and `min_direction` all default to `None` and are readable/settable. Parser-populated `distance` values are display strings: metric visibility is stored as strings such as `'350m'` or `'6000m'`, `9999` and `CAVOK` visibility are stored as the exact string `'> 10km'`, and statute-mile forms are preserved as source-style strings such as `'5SM'`, `'P6SM'`, `'11/2SM'`, or `'3/4SM'`.

### Component: Shared weather containers

#### Class: `metar_taf_parser.model.model.AbstractWeatherContainer`

**Import Path**: `from metar_taf_parser.model.model import AbstractWeatherContainer`

**Signature:**
```python
class AbstractWeatherContainer(abc.ABC):
    def __init__(self) -> None: ...
    def add_cloud(self, cloud) -> None: ...
    def add_weather_condition(self, wc): ...
```

This base class supplies the weather fields exposed by reports and trends. It may be subclassed and its initializer must create this state:

- scalar settable properties defaulting to `None`: `wind`, `visibility`, `vertical_visibility`, `wind_shear`, `cavok`, `remark`;
- `remarks`: a settable list property, initialized to `[]`;
- `clouds`: getter-only property exposing a mutable list, initialized to `[]`;
- `weather_conditions`: getter-only property exposing a mutable list, initialized to `[]`.

`add_cloud(cloud)` appends only truthy cloud objects to `clouds` and always returns `None`. `add_weather_condition(wc)` appends only truthy weather-condition objects, returns `True` when an object is appended, and returns `None` otherwise. `remark` is the flattened human-readable remark text; `remarks` is the list of individual decoded remark strings.

### Component: TAF hazard-list container

#### Class: `metar_taf_parser.model.model.ITafGroups`

**Import Path**: `from metar_taf_parser.model.model import ITafGroups`

**Signature:**
```python
class ITafGroups:
    def __init__(self) -> None: ...
    def add_turbulence(self, turbulence) -> None: ...
    def add_icing(self, icing) -> None: ...
```

`ITafGroups` is directly instantiable and holds TAF icing/turbulence layers. `turbulence` and `icings` are getter-only properties exposing mutable lists initialized to `[]`. `add_turbulence(...)` appends the supplied object without falsey filtering and returns `None`; `add_icing(...)` does the same for `icings`.

### Component: Report metadata inherited by METAR and TAF

Concrete report models expose a common metadata surface equivalent to `AbstractWeatherCode` in addition to the weather-container fields above:

- settable scalar properties `day`, `time`, `message`, and `station`, all defaulting to `None`;
- `trends`: getter-only mutable list initialized to `[]`, appended through `add_trend(value) -> None`;
- `flags`: getter-only `set` initialized to `set()` and containing `Flag` enum values;
- derived read-only booleans `auto`, `amendment`, `canceled`, `corrected`, and `nil`, computed from membership of `Flag.AUTO`, `Flag.AMD`, `Flag.CNL`, `Flag.COR`, and `Flag.NIL` in `flags`.

The collection properties `clouds`, `weather_conditions`, `trends`, `flags`, `runways_info`, `turbulence`, and `icings` expose their underlying mutable collections through getters; they are not replaced through public setters.

### Component: METAR report model

#### Class: `metar_taf_parser.model.model.Metar`

**Import Path**: `from metar_taf_parser.model.model import Metar`

**Signature:**
```python
class Metar(AbstractWeatherCode):
    def __init__(self) -> None: ...
    def add_runway_info(self, runway_info) -> None: ...
```

`Metar` combines report metadata, shared weather fields, and METAR-specific fields. On construction, `temperature`, `dew_point`, and `altimeter` are `None`; `nosig` is `False`; `runways_info` is a getter-only mutable list initialized to `[]`. `add_runway_info(runway_info)` appends the supplied runway object and returns `None`. The public runway collection name is `runways_info`.

Runway objects exposed through `metar.runways_info` use this minimal schema: `name`, `min_range`, `max_range`, `trend`, `indicator`, `deposit_type`, `coverage`, `thickness`, and `braking_capacity`. These fields default to unset/`None` on a fresh runway object and are populated by runway parsing as appropriate.

### Component: TAF forecast model and trend filters

#### Class: `metar_taf_parser.model.model.TAF`

**Import Path**: `from metar_taf_parser.model.model import TAF`

**Signature:**
```python
class TAF(ITafGroups, AbstractWeatherCode):
    def __init__(self) -> None: ...
    def becmgs(self) -> list: ...
    def probs(self) -> list: ...
    def tempos(self) -> list: ...
    def inters(self) -> list: ...
    def fms(self) -> list: ...
```

`TAF` combines report metadata, shared weather fields, TAF hazard lists, and forecast-specific fields. On construction, `validity`, `max_temperature`, and `min_temperature` are `None`; inherited lists (`trends`, `clouds`, `weather_conditions`, `remarks`, `turbulence`, `icings`) are empty; inherited `flags` is an empty `set`.

Trend convenience methods filter `self.trends` by `WeatherChangeType` and return a new Python `list` containing the original trend objects, without mutating the forecast:

- `metar_taf_parser.model.model.TAF.becmgs()` returns trends with `type == WeatherChangeType.BECMG`.
- `metar_taf_parser.model.model.TAF.probs()` returns trends with `type == WeatherChangeType.PROB`.
- `metar_taf_parser.model.model.TAF.tempos()` returns trends with `type == WeatherChangeType.TEMPO`.
- `metar_taf_parser.model.model.TAF.fms()` returns trends with `type == WeatherChangeType.FM`.
- `inters()` similarly returns trends with `type == WeatherChangeType.INTER`.

Trend objects returned from these helpers expose `type`, `validity`, and `probability`, plus the same shared weather fields as `AbstractWeatherContainer` and the same `turbulence`/`icings` lists as `ITafGroups`. `probability` defaults to `None` until a probability group is applied.

### Component: Minimal nested schemas exposed through the models

The following supporting objects are observable through `Metar` and `TAF` attributes and filter returns, but are documented here only by their public field schema:

- `TemperatureDated`: `temperature`, `day`, and `hour`, all settable scalar properties used by `TAF.max_temperature` and `TAF.min_temperature`.
- `Validity`: `start_day`, `start_hour`, `end_day`, and `end_hour`, used for normal TAF validity windows.
- `FMValidity`: `start_day`, `start_hour`, and `start_minutes`, used for `FM` trend start times.
- `TAFTrend`: `type` is read-only after construction; `validity` and `probability` are settable; it also carries `wind`, `visibility`, `vertical_visibility`, `wind_shear`, `cavok`, `remark`, `remarks`, `clouds`, `weather_conditions`, `turbulence`, and `icings` with the same collection semantics described above.
- `Cloud` objects in `clouds` expose `height`, `quantity`, and `type`; weather-condition objects in `weather_conditions` expose `intensity`, `descriptive`, and a getter-only `phenomenons` list.

These model classes are designed for direct attribute/property access by consumers of parser output rather than for dictionary-style serialization.

## Core token decoding

Common token decoding turns individual METAR, TAF, and trend tokens into shared weather model fields: wind, wind shear and variation, visibility, cloud layers, `CAVOK`, vertical visibility, and weather-condition codes. The public command classes below live in `metar_taf_parser.command.common` and are used by the parser’s shared dispatch path.

### Component: Shared dispatch and parser fallback

The common command supplier tries handlers in this order: wind shear, wind, wind variation, metric main visibility, statute-mile main visibility, minimal directional visibility, vertical visibility, then cloud layer. Its `get(input: str)` returns the first matching command object, or `None` when no common token handler accepts the token.

`AbstractParser.general_parse(container, input)` has this observable contract:
- If `input == 'CAVOK'`, set `container.cavok = True`, create `container.visibility` when needed, set `container.visibility.distance = '> 10km'`, and return `True`.
- Otherwise, if the common supplier returns a command, return that command’s `execute(...)` result.
- Otherwise, parse `input` as a weather condition and call `container.add_weather_condition(...)`. A valid condition is appended and returns `True`; invalid or unrecognized weather text returns `None`.

Weather-condition tokens support an optional intensity prefix (`-`, `+`, `VC`, `RE`), at most one descriptive code such as `SH`, `TS`, `DR`, `BL`, `FZ`, and one or more phenomenon codes such as `RA`, `SN`, `FG`, `BR`, `GS`, or `GR`. Phenomena are stored in source order in `WeatherCondition.phenomenons`; `+SHGSRA` is valid with heavy intensity, showers descriptive, and small hail then rain. The token must be fully consumed to be valid. A descriptive-only thunderstorm token (`TS`) is also valid even without phenomena; malformed tokens such as `+VFDR` are rejected.

### Component: Wind decoding

#### Class: `metar_taf_parser.command.common.WindCommand`

**Import Path**: `from metar_taf_parser.command.common import WindCommand`

**Signature:**
```python
class WindCommand:
    regex = r'^(VRB|000|[0-3]\\d{2})(\\d{2})G?(\\d{2,3})?(KT|MPS|KM\\/H)?'
    def __init__(self) -> None: ...
    def can_parse(self, wind_string: str): ...
    def parse_wind(self, wind_string: str): ...
    def execute(self, container: AbstractWeatherContainer, wind_string: str): ...
```

`metar_taf_parser.command.common.WindCommand.can_parse` returns the compiled regex search result (truthy match object or `None`), not a normalized boolean. The wind regex is prefix-based rather than end-anchored; a token with a valid wind prefix can match. Units are optional for this command.

`metar_taf_parser.command.common.WindCommand.parse_wind(wind_string: str)` returns a new `Wind` object with the minimal schema `direction`, `degrees`, `speed`, `gust`, and `unit` populated. Numeric directions are converted to a 16-point cardinal label for `direction` and also stored as integer `degrees`; `VRB` stores `direction == 'VRB'` and leaves `degrees is None`. `speed` and `gust` are integers, 2- or 3-digit gusts are accepted (`12017G015KT` gives `gust == 15`), and a missing unit defaults to `'KT'`. Calm wind such as `00000KT` gives `speed == 0`, `degrees == 0`, and cardinal direction `'N'`. `parse_wind` assumes a matching token; invalid direct calls are not converted into a custom parser exception.

`metar_taf_parser.command.common.WindCommand.execute(container, wind_string)` assigns the parsed `Wind` to `container.wind` and returns `True`.

Supporting wind tokens handled by shared dispatch:
- Wind variation tokens of the form `dddVddd` require an existing `container.wind` and set integer `wind.min_variation` and `wind.max_variation` (for example, `180V300`).
- Wind shear tokens of the form `WSddd/dddffKT` with optional gust and supported wind units create `container.wind_shear`. `height` is `100 * ddd`; direction, degrees, speed, gust, and unit follow the same field mapping as normal wind.

### Component: Visibility decoding

#### Class: `metar_taf_parser.command.common.MainVisibilityNauticalMilesCommand`

**Import Path**: `from metar_taf_parser.command.common import MainVisibilityNauticalMilesCommand`

**Signature:**
```python
class MainVisibilityNauticalMilesCommand:
    regex = r'^(P|M)?(\\d)*(\\s)?((\\d\\/\\d)?SM)$'
    def __init__(self) -> None: ...
    def can_parse(self, wind_string: str): ...
    def execute(self, container: AbstractWeatherContainer, visibility_string: str): ...
```

`metar_taf_parser.command.common.MainVisibilityNauticalMilesCommand.can_parse` returns a regex search match object or `None`; it is intended for truthiness checks. It accepts statute-mile visibility such as `5SM`, `P6SM`, `P3SM`, `M1SM`, compact fractions such as `11/2SM` and `3/4SM`, and mixed values with an embedded space such as `6 1/2SM`.

`execute(container, visibility_string)` creates a `Visibility` object if `container.visibility is None`, sets `container.visibility.distance` to the original token unchanged, and returns `True`. This command does not normalize statute miles to meters and must preserve prefixes and embedded spaces exactly.

Other visibility tokens handled by shared dispatch:
- Four-digit metric visibility, with optional `NDV`, creates visibility if needed and stores `'> 10km'` for `9999`; all other values are stored as `'<int>m'` such as `'350m'`, `'5000m'`, or `'6000m'`.
- Minimal directional visibility tokens such as `1100w` require an existing visibility object, set `visibility.min_distance` to the integer first four digits, and set `visibility.min_direction` to the fifth character unchanged, preserving case.
- Vertical visibility tokens `VVddd` set `container.vertical_visibility = 100 * ddd`.

### Component: Cloud layer decoding

#### Class: `metar_taf_parser.command.common.CloudCommand`

**Import Path**: `from metar_taf_parser.command.common import CloudCommand`

**Signature:**
```python
class CloudCommand:
    cloud_regex = r'^([A-Z]{3})((\\d{3}|/{3})([A-Z]{2,3}|/{3})?)?$'
    undefined = '///'
    def __init__(self) -> None: ...
    def can_parse(self, cloud_string: str): ...
    def parse(self, cloud_string: str): ...
    def execute(self, container: AbstractWeatherContainer, cloud_string: str): ...
```

`metar_taf_parser.command.common.CloudCommand.can_parse` returns the regex search result or `None`. The class constant `undefined` is the literal placeholder `'///'`.

`metar_taf_parser.command.common.CloudCommand.parse(cloud_string: str)` assumes the token matches `cloud_regex` and returns a `Cloud` object with fields `quantity`, `height`, and `type`, or returns `None` for unknown cloud quantity/type enum names. Non-matching direct calls are not normalized into a safe `None` or custom exception. Quantity is looked up from `CloudQuantity` by its three-letter name. A numeric height group is stored as `100 * int(group)`; the height placeholder `'///'` leaves `height is None`. A non-placeholder type group is looked up from `CloudType`; the type placeholder `'///'` leaves `type is None`.

Required examples: `SKC` produces quantity only; `NSC` produces `CloudQuantity.NSC`; `SCT016` produces `height == 1600`; `SCT026CB` produces `height == 2600` and `type == CloudType.CB`; `SCT026///` keeps the known quantity and height but no type; `SCT//////` keeps the known quantity with no height and no type.

`metar_taf_parser.command.common.CloudCommand.execute(container, cloud_string)` parses the token, appends it through `container.add_cloud(...)` only when a cloud with a recognized quantity exists, and returns `True` only in that successful add case. Unknown or invalid cloud enum content results in no cloud being added and a `None` return.

These contracts cover `metar_taf_parser.command.common.CloudCommand.parse`, `metar_taf_parser.command.common.MainVisibilityNauticalMilesCommand.can_parse`, `metar_taf_parser.command.common.WindCommand.execute`, and `metar_taf_parser.command.common.WindCommand.parse_wind` as the direct command APIs for this ability.

## METAR-specific report details

METAR-specific parsing handles report fields that are not part of the shared METAR/TAF weather-token set: temperature/dew-point pairs, QNH or inches-of-mercury altimeters, runway visual range and runway deposit state, `NOSIG`, and embedded METAR `TEMPO`/`BECMG` trend groups.

### Component: METAR token precedence in `MetarParser`

After station and delivery time are read, `MetarParser.parse(input: str)` processes tokens left to right. For each token it first tries the shared weather parser, then report flags, then METAR-only branches: `NOSIG`, trend markers (`TEMPO`/`BECMG`), top-level `RMK`, and finally METAR-specific command handlers. A top-level `RMK` consumes the rest of the token stream as remarks and terminates normal METAR parsing; METAR trend bodies do not have their own remark parsing path.

`NOSIG` sets `metar.nosig = True`. Temperature, altimeter, and runway tokens mutate the same `Metar` object that is returned by `parse`, so decoded runway entries are appended to `metar.runways_info` in source order and trends are appended to `metar.trends` in source order.

### Component: Direct runway command API

#### Class: `metar_taf_parser.command.metar.RunwayCommand`

**Import Path**: `from metar_taf_parser.command.metar import RunwayCommand`

**Signature:**
```python
class RunwayCommand:
    def __init__(self) -> None: ...
    def can_parse(self, input: str): ...
    def execute(self, metar: Metar, input: str) -> None: ...
```

`RunwayCommand` is the METAR-only command for runway visual range and runway deposit groups. Construction takes no arguments and prepares the command for regex-style token matching.

**`can_parse(input: str)`**
- Returns a truthy match object for tokens with the generic runway prefix `R` + two runway digits + optional designator + `/`, such as `R26/`, `R27L/`, or `R14R/`.
- Returns a falsey value when the token does not have that generic runway prefix. Detailed validation happens in `execute`.

#### `metar_taf_parser.command.metar.RunwayCommand.execute`

**Signature:**
```python
def execute(self, metar: Metar, input: str) -> None: ...
```

**Parameters:**
- `metar`: a mutable `Metar`-like object exposing `add_runway_info(...)` and `runways_info`.
- `input`: one runway token.

**Returns:**
- Always returns `None`; success is observable only through mutation of `metar.runways_info`.

**Accepted token families and populated `RunwayInfo` fields:**
- **Runway deposit state**, e.g. `R14R/590335` or `R05/629294`, has highest precedence. It appends a `RunwayInfo` with:
  - `name`
  - `deposit_type` as a `DepositType` enum value
  - `coverage` as a `DepositCoverage` enum value
  - `thickness` as localized deposit-thickness text
  - `braking_capacity` as localized braking-capacity text
  - range fields and `indicator` remain at their default unset values.
- **Simple runway visual range**, e.g. `R26/0600U`, `R27L/0375N`, `R01L/M0600FT`, or `R01L/P0600FT`, appends a `RunwayInfo` with:
  - `name`
  - `indicator`: `"M"` or `"P"` when present; `""` when absent
  - `min_range` as an integer
  - `trend`: `"U"`, `"D"`, or `"N"` when present; `""` when absent
  - `max_range` remains unset.
- **Variable runway visual range**, e.g. `R26L/0550V700U` or `R01L/0600V1000FT`, appends a `RunwayInfo` with:
  - `name`
  - `min_range` as an integer
  - `max_range` as an integer
  - `trend`: `"U"`, `"D"`, or `"N"` when present; `""` when absent
  - `indicator` is not populated by this path and remains unset.

The optional trailing `FT` unit is accepted for visual-range tokens but is not stored as a separate field.

**Minimal `RunwayInfo` schema exposed by this command:**
`name`, `indicator`, `min_range`, `max_range`, `trend`, `deposit_type`, `coverage`, `thickness`, and `braking_capacity`. Fields not populated by the matched token family retain the model default `None`, except for absent optional regex groups in visual-range tokens, which are stored as `""` for `indicator`/`trend` as described above.

**Error and no-op behavior:**
- If `input` has the generic runway prefix but matches none of the detailed deposit, simple-range, or variable-range shapes, `execute` appends nothing and raises no exception. Examples include malformed runway-like tokens such as `R26R/AZEAZEDS` and `R05/6292/4`.
- If a detailed runway shape matches but enum or numeric conversion fails while populating the `RunwayInfo`, `execute` raises `metar_taf_parser.commons.exception.ParseError`. The exception text returned by `ParseError.message()` is exactly the localized value of `_("ErrorCode.IncompleteRunwayInformation")`. For example, `R16///////` follows this error path.

**Observable decoding examples:**
- `R26/0600U` appends one entry with `name == "26"`, `min_range == 600`, and `trend == "U"`.
- `R26L/0550V700U` appends one entry with `name == "26L"`, `min_range == 550`, `max_range == 700`, and `trend == "U"`.
- `R14R/590335` appends one deposit entry with `deposit_type == DepositType.WET_SNOW`, `coverage == DepositCoverage.FROM_51_TO_100`, `thickness == "03 mm"`, and braking capacity formatted with `0.35` through the default braking-capacity translation.
- Deposit reserved codes such as thickness `92` and braking capacity `94` use their dedicated localized text; ordinary numeric thickness codes format with the raw two-character code, and ordinary numeric braking codes format with the numeric value divided by `100`.

### Component: Supporting METAR-only temperature and altimeter commands

The METAR command supplier also contains supporting decoders for temperature/dew point and altimeter settings. These are selected only after the shared parser, flags, `NOSIG`, trend markers, and `RMK` handling have not consumed the token.

- `TemperatureCommand` accepts a `TT/DD` pair where either value may be prefixed with `M` for below-zero Celsius. It writes integer Celsius values to `metar.temperature` and `metar.dew_point`; for example, `09/06` becomes `9` and `6`, while `M02/M02` becomes `-2` and `-2`.
- `AltimeterCommand` accepts QNH tokens such as `Q1031` and stores the four-digit integer directly in `metar.altimeter`.
- `AltimeterMercuryCommand` accepts inches-of-mercury tokens such as `A3006`; the encoded value represents `30.06` inches of mercury and is converted to the repository’s pressure unit before integer truncation, so `A3006` stores `metar.altimeter == 1017`.

### Component: METAR trend groups

When `MetarParser.parse` encounters `TEMPO` or `BECMG`, it creates one `MetarTrend` whose `type` is the corresponding `WeatherChangeType` enum value. It then consumes following tokens until the next `TEMPO`/`BECMG` marker or the end of the token stream, appends that trend to `metar.trends`, and continues from the next marker when present. Multiple trends are therefore preserved as distinct objects in source order.

A METAR trend exposes the shared weather-container fields used elsewhere in the model: `wind`, `visibility`, `weather_conditions`, and `clouds`, plus `type` and `times`. Trend body tokens are parsed with the shared weather parser only, together with METAR trend-time markers; runway, temperature, and altimeter commands are not run inside METAR trends.

Trend time markers have the forms `FMhhmm`, `TLhhmm`, and `AThhmm`. Each marker appends a `MetarTrendTime` entry to `trend.times` in source order. A time entry has:
- `type`: `TimeIndicator.FM`, `TimeIndicator.TL`, or `TimeIndicator.AT`
- `time`: a `datetime.time` value with the parsed hour and minute

Examples of valid trend payloads include a weather-only trend such as `TEMPO SHRA`, a bounded trend such as `TEMPO FM1700 TL1830 SHRA`, and a full weather trend such as `TEMPO 26015G25KT 3000 TSRA SCT025CB BKN050`.

## TAF validity and trend parsing

This ability parses a TAF forecast into a root forecast period plus ordered change groups, preserving overall validity, forecast issue time, `FM`/`BECMG`/`TEMPO`/`INTER`/`PROB` trend semantics, probability values, remarks, and dated maximum/minimum temperature forecasts.

### Component: TAF forecast parser

**Import Path**: `from metar_taf_parser.parser.parser import TAFParser`

#### Class: `metar_taf_parser.parser.parser.TAFParser`

**Signature:**
```python
class TAFParser(AbstractParser):
    TAF = 'TAF'
    PROB = 'PROB'
    TX = 'TX'
    TN = 'TN'

    def __init__(self): ...
    def parse(self, input: str) -> TAF | None: ...
```

**Returns:**
- A populated `metar_taf_parser.model.model.TAF` object when the normalized first token is `TAF`.
- `None` via a bare return when the message does not start with `TAF`.

**Root forecast contract:**
- A duplicated leading `TAF` token is accepted, so both `TAF LFPG ...` and `TAF TAF LFPG ...` are valid.
- Optional header flags such as `AMD` and `COR` may appear before the station and set the corresponding `TAF.amendment` / `TAF.corrected` flag properties. Flag tokens encountered while scanning the root body, such as `CNL`, are also recognized and update `TAF.flags` / `TAF.canceled`.
- The station token is stored in `taf.station`; delivery time is parsed from the next token into `taf.day` and a `datetime.time` object in `taf.time`. The delivery token may include a trailing `Z`; only the day/hour/minute fields are significant.
- The next validity token populates `taf.validity` with `start_day`, `start_hour`, `end_day`, and `end_hour`.
- Root-body `TX...` and `TN...` tokens populate `taf.max_temperature` and `taf.min_temperature` as dated temperature objects. If these temperature tokens appear after the final trend text in a single-line or irregularly split TAF, they still belong to the root `TAF`, not to the last trend.
- The root `TAF` also exposes and may populate the inherited weather fields `wind`, `visibility`, `clouds`, `weather_conditions`, `vertical_visibility`, `wind_shear`, `cavok`, plus TAF hazard lists `turbulence` and `icings`.
- For non-remark, non-temperature root tokens, TAF-specific hazard commands are tried, flags are recognized, and shared weather parsing handles wind, visibility, clouds, weather conditions, wind shear, and `CAVOK`.

**Trend segmentation and ordering:**
- Physical line breaks are not authoritative. A single-line TAF and a multi-line TAF are normalized into logical sections using forecast-change markers.
- Logical trend starts are recognized at `TEMPO`, `INTER`, `BECMG`, `PROBnn`, `PROBnn TEMPO`, and `FMddhhmm` groups. Station identifiers beginning with `FM`, for example `FMMI`, must remain station tokens and must not be split as `FM` trends.
- Each parsed logical trend is appended to `taf.trends` in encounter order. The model helpers `taf.tempos()`, `taf.becmgs()`, `taf.probs()`, `taf.inters()`, and `taf.fms()` are filters over that list; they do not sort or regroup trends.

**Trend object contract:**
Each trend is a `TAFTrend` with `type`, `validity`, `probability`, `remark`, `remarks`, inherited weather fields, and TAF hazard lists.

- `FMddhhmm` creates one trend with `type == WeatherChangeType.FM`. Its validity is an `FMValidity`-style object with `start_day`, `start_hour`, and `start_minutes`; it does not have the normal end-day/end-hour validity window. Example: `FM010200` means `start_day == 1`, `start_hour == 2`, `start_minutes == 0`.
- `BECMG`, `TEMPO`, and `INTER` create trends with `type` matching the marker. A `ddhh/ddhh` token inside the trend populates a normal validity object with `start_day`, `start_hour`, `end_day`, and `end_hour`.
- `PROBnn ddhh/ddhh ...` creates one trend with `type == WeatherChangeType.PROB` and `probability == nn`.
- `PROBnn TEMPO ddhh/ddhh ...` creates one trend with `type == WeatherChangeType.TEMPO` and `probability == nn`; it is not represented as two trends or as a nested trend.
- A bare `PROBnn` with no following validity or weather still creates and appends a trend with `type == WeatherChangeType.PROB` and `probability == nn`.
- Trend content can include the same shared weather fields as the root forecast, including nautical-mile visibility such as `P6SM`, wind shear, vertical visibility, clouds, and weather-condition groups. TAF hazard tokens can also appear in trends and append to that trend’s `turbulence` or `icings` lists.

**Remark behavior:**
- In both the root body and a trend, `RMK` stops normal token parsing for that container only.
- The remaining tokens in that container are parsed through the remark pipeline, stored as a list in `container.remarks`, and joined with spaces into `container.remark`.
- If a root forecast contains `RMK`, later logical trend sections are still parsed. If a trend contains `RMK`, only that trend stops consuming further weather tokens.

### Component: Validity token decoding

**Import Path**: `from metar_taf_parser.parser.parser import _parse_validity`

#### Function: `metar_taf_parser.parser.parser._parse_validity`

**Signature:**
```python
def _parse_validity(input: str) -> Validity: ...
```

**Parameters:**
- `input` (`str`): A standard TAF validity token in `ddhh/ddhh` form.

**Returns:**
A `metar_taf_parser.model.model.Validity` object with:
- `start_day`
- `start_hour`
- `end_day`
- `end_hour`

**Behavior:**
- `_parse_validity('3118/0124')` yields `start_day == 31`, `start_hour == 18`, `end_day == 1`, and `end_hour == 24`.
- This helper is a simple decoder and does not define custom parser exceptions for malformed input; ordinary Python split/index/integer-conversion failures may propagate.

### Component: Dated TAF temperature decoding

**Import Path**: `from metar_taf_parser.parser.parser import _parse_temperature`

#### Function: `metar_taf_parser.parser.parser._parse_temperature`

**Signature:**
```python
def _parse_temperature(input: str) -> TemperatureDated: ...
```

**Parameters:**
- `input` (`str`): A `TX` or `TN` dated temperature token, for example `TX15/0612Z` or `TNM02/0612Z`.

**Returns:**
A `metar_taf_parser.model.model.TemperatureDated` object with:
- `temperature`: signed integer Celsius value; `M` indicates a negative value.
- `day`: forecast day from the date/time suffix.
- `hour`: forecast hour from the date/time suffix.

**Behavior:**
- `_parse_temperature('TX15/0612Z')` yields `temperature == 15`, `day == 6`, and `hour == 12`.
- `_parse_temperature('TNM02/0612Z')` yields `temperature == -2`, `day == 6`, and `hour == 12`.
- The trailing `Z` is not stored. Like `metar_taf_parser.parser.parser._parse_validity`, this helper has no custom malformed-token error contract beyond normal Python conversion/index failures.

## TAF hazard layer decoding

TAF hazard layer decoding recognizes compact forecast icing and turbulence groups and preserves them as typed layer objects on any TAF hazard container, including the root `TAF` forecast and individual forecast trends.

### Component: Direct hazard command interfaces

#### Class: `metar_taf_parser.command.taf.IcingCommand`

**Import Path**: `from metar_taf_parser.command.taf import IcingCommand`

**Signature:**
```python
class IcingCommand:
    regex: str = r'^6(\d)(\d{3})(\d)$'
    def __init__(self) -> None: ...
    def can_parse(self, input: str): ...
    def execute(self, itaf: ITafGroups, input: str) -> None: ...
```

**Behavior:**
- `metar_taf_parser.command.taf.IcingCommand.can_parse(input: str)` returns a regex match object when `input` is an icing token matching `6iBBBd`, otherwise `None`; it is not normalized to `True`/`False`.
- `metar_taf_parser.command.taf.IcingCommand.execute(itaf: ITafGroups, input: str)` mutates `itaf` by appending one `Icing` object through `itaf.add_icing(...)` and returns `None`.
- Field mapping for a matching token is:
  - intensity digit `i` → `IcingIntensity(i)`
  - base group `BBB` → `base_height = int(BBB) * 100`
  - depth digit `d` → `depth = int(d) * 1000`
- Example: `620304` appends an icing layer with `IcingIntensity.LIGHT_RIME_ICING_CLOUD`, `base_height == 3000`, and `depth == 4000`.
- Example: `630009` appends an icing layer with `IcingIntensity.LIGHT_CLEAR_ICING_PRECIPITATION`, `base_height == 0`, and `depth == 9000`.
- Direct calls to `execute` with a non-matching or non-convertible token are unsupported; callers should guard with `can_parse`.

#### Class: `metar_taf_parser.command.taf.TurbulenceCommand`

**Import Path**: `from metar_taf_parser.command.taf import TurbulenceCommand`

**Signature:**
```python
class TurbulenceCommand:
    regex: str = r"^5(\d|'X')(\d{3})(\d)$"
    def __init__(self) -> None: ...
    def can_parse(self, input: str): ...
    def execute(self, itaf: ITafGroups, input: str) -> None: ...
```

**Behavior:**
- `metar_taf_parser.command.taf.TurbulenceCommand.can_parse(input: str)` returns a regex match object for tokens matching the class `regex`, otherwise `None`.
- `metar_taf_parser.command.taf.TurbulenceCommand.execute(itaf: ITafGroups, input: str)` mutates `itaf` by appending one `Turbulence` object through `itaf.add_turbulence(...)` and returns `None`.
- Field mapping for an executable matching token is:
  - intensity field → `TurbulenceIntensity(value)`
  - base group `BBB` → `base_height = int(BBB) * 100`
  - depth digit `d` → `depth = int(d) * 1000`
- Example: `520014` appends a turbulence layer with `TurbulenceIntensity.MODERATE_CLEAR_AIR_OCCASIONAL`, `base_height == 100`, and `depth == 4000`.
- Example: `530009` appends a turbulence layer with `TurbulenceIntensity.MODERATE_CLEAR_AIR_FREQUENT`, `base_height == 0`, and `depth == 9000`.
- The turbulence enum includes an extreme value `TurbulenceIntensity.EXTREME` with value `'X'`, but the command’s observable token matcher is the exact class regex above; bare `5XBBBd` is not a required accepted token form. Direct invalid `execute` calls are non-defensive and should be avoided.

### Component: Minimal exposed hazard data schema

Hazard commands operate on an `ITafGroups`-style container. The container is directly instantiable, starts with empty `icings` and `turbulence` lists, and exposes `add_icing(icing)` / `add_turbulence(turbulence)` mutators that append to those lists without filtering, merging, or deduplication. The list properties are readable as `itaf.icings` and `itaf.turbulence`.

Appended hazard objects expose these readable/writable properties:
- `Icing`: `intensity` defaults to `None`; `base_height` defaults to `0`; `depth` defaults to `0`.
- `Turbulence`: `intensity` defaults to `None`; `base_height` defaults to `0`; `depth` defaults to `0`.

The intensity properties hold enum members from `IcingIntensity` and `TurbulenceIntensity`, not raw strings. Multiple hazard tokens on the same container append multiple objects in encounter order.

### Component: TAF hazard command supplier and parser integration

#### Class: `metar_taf_parser.command.taf.TAFCommandSupplier`

**Import Path**: `from metar_taf_parser.command.taf import TAFCommandSupplier`

**Signature:**
```python
class TAFCommandSupplier:
    def __init__(self) -> None: ...
    def get(self, input: str): ...
```

**Behavior:**
- Construction registers exactly two commands in this order: `IcingCommand()` followed by `TurbulenceCommand()`.
- The instance exposes `_commands`, and its observable length is `2`.
- `get(input: str)` returns the first registered command whose `can_parse(input)` is truthy.
- `get(input: str)` returns `None` for non-hazard tokens.

`TAFParser` uses this supplier for both the top-level TAF body and each trend body. For ordinary TAF weather tokens, hazard supplier lookup is attempted before the generic weather-condition fallback; if a hazard command matches, that token is consumed by the hazard command and is not also parsed as a generic weather condition. Root forecast hazards are appended to the root `TAF` container, while hazards inside `BECMG`, `TEMPO`, `FM`, `INTER`, or `PROB` trend content are appended to that trend’s own `ITafGroups` lists.

## Remark translation pipeline

The remark translation pipeline converts the text following an `RMK` marker into an ordered `list[str]` of localized, human-readable remark entries. It is a prefix-command parser: specialized remark commands consume recognized leading fragments, while unknown or standalone tokens fall back to one-token translation/passthrough behavior.

### Component: Remark parser entry point

**Import Path**: `from metar_taf_parser.parser.parser import RemarkParser`

#### Class: `metar_taf_parser.parser.parser.RemarkParser`

**Signature:**
```python
class RemarkParser:
    def __init__(self): ...
    def parse(self, code: str) -> list: ...
```

**Constructor behavior:**
- Takes no arguments.
- Creates `self._supplier = RemarkCommandSupplier()`.

**`parse(code: str) -> list[str]` behavior:**
- Returns `[]` when `code == ''`.
- Otherwise repeatedly passes the current remaining string to `self._supplier.get(remaining).execute(remaining, remarks)` until the remaining string is exactly `''`.
- Each command returns `(remaining_code, remark_list)`. The parser continues with the returned remaining string and returned list.
- If a selected command raises `metar_taf_parser.commons.exception.TranslationError`, the same unmodified remaining string is retried with `self._supplier.default_command.execute(...)`.
- Commands are prefix-based and do not globally normalize whitespace. If a specialized command consumes a prefix and leaves a leading space, the next iteration sees that leading space exactly.
- Output order is parse order. The same mutable list is accumulated throughout the parse.

**Supported observable remark families:**
`RemarkParser.parse` must support, through its command set, these remark categories:
- Standalone translated tokens such as `AO1`, `AO2`, `FCST`, `BASED`, `NXT`; unknown tokens are preserved literally one token at a time. For example, `Token AO1 End of remark` yields five entries, with the second entry equal to the localized `Remark.AO1`.
- Peak wind: `PK WND dddff/mm` or `PK WND dddff/hhmm` formats `Remark.PeakWind` with direction, speed, optional hour, and minute.
- Wind shift: `WSHFT mm`, `WSHFT hhmm`, and the same forms followed by `FROPA`; the `FROPA` form must be matched before the non-`FROPA` form.
- Visibility remarks: tower (`TWR VIS ...`), surface (`SFC VIS ...`), variable prevailing (`VIS lowVhigh`), second-location (`VIS value location`), and sector (`VIS direction value`) visibility. Direction abbreviations are localized through `Converter.*` keys.
- Tornadic activity for `TORNADO`, `FUNNEL CLOUD`, and `WATERSPOUT`, with begin-only (`B...`), end-only (`E...`), or begin/end (`B...E...`) timing and optional distance/direction.
- Precipitation begin/end groups such as `RAB45`, `RAE45`, `RAB05E30`, `SNB1520E1655`, and descriptive-prefixed forms such as `SHRAB45`; descriptive and phenomenon pieces are translated through `Descriptive.*` and `Phenomenon.*`. More specific begin/end groups must be matched before begin-only or end-only groups.
- Thunderstorm location and movement (`TS SE`, `TS SE MOV NE`), hail size (`GR 1 3/4`) and less-than hail (`GR LESS THAN 1/4`), snow pellets (`GS LGT|MOD|HVY`), and virga with optional direction (`VIRGA`, `VIRGA SW`).
- Ceiling and sky-condition remarks: variable ceiling height (`CIG dddVddd`), second-location ceiling (`CIG ddd location`), obscuration (`FU BKN020`-style phenomenon/cloud/height), variable sky (`BKN V OVC`), and variable sky with height (`BKN014 V OVC`). Heights encoded as three digits are hundreds of feet and are multiplied by `100`.
- Pressure, snow, precipitation amount, ice, sunshine, and water-equivalent groups: `SLPddd`, `SNINCR n/t`, `4/ddd`, `Pdddd`, `3dddd`, `6dddd`, `7dddd`, `lnddd`, `98ddd`, and `933ddd`.

Important numeric formatting rules:
- `SLPddd` becomes a pressure string prefixed with `10` unless the first two captured pressure digits start with `9`, in which case it is prefixed with `9`; examples include `SLP134 -> '1013.4'` and `SLP982 -> '998.2'` before formatting `Remark.Sea.Level.Pressure`.
- Temperature remark sign flags use `0` for positive and `1` for negative, with values in tenths of °C. Examples: `10142 -> '6-hourly maximum temperature of 14.2°C'`, `11021 -> '6-hourly maximum temperature of -2.1°C'`, `T00261015 -> 'hourly temperature of 2.6°C and dew point of -1.5°C'`.
- Hourly pressure `5tppp` combines a localized barometer tendency phrase with `pp.p` hectopascals; `52032` yields `steady or unsteady increase of 3.2 hectopascals in the past 3 hours` in the English catalog.
- `Pdddd` formats the integer `dddd` as hundredths of an inch for the last hour (`P0009 -> '9/100 of an inch of precipitation fell in the last hour'`). `3dddd`, `6dddd`, and `7dddd` divide by `100` inches (`30217` and `60217` -> `2.17 inches`, `70125` -> `1.25 inches`).
- `lnddd` formats `ddd` as hundredths of an inch of ice accretion over `n` hours; because parsing does not trim after specialized matches, `l1004 AO1` produces an empty-string remark between the ice entry and the translated `AO1` entry.

### Component: Remark command supplier and fallback command

**Import Path**: `from metar_taf_parser.command.remark import RemarkCommandSupplier`

#### Class: `metar_taf_parser.command.remark.RemarkCommandSupplier`

**Signature:**
```python
class RemarkCommandSupplier:
    def __init__(self): ...
    def get(self, code: str): ...
```

**Constructor behavior:**
- Takes no arguments.
- Exposes `default_command`, an instance of `metar_taf_parser.command.remark.DefaultCommand`.
- Exposes `_command_list`, a list containing exactly `39` specialized command instances.

**`get(code: str)` behavior:**
- Returns the first command in `_command_list` whose `can_parse(code)` result is truthy.
- Returns `default_command` when no specialized command matches.
- Ordering is part of compatibility: more-specific prefix patterns must precede broader ones where they overlap, such as frontal wind-shift before ordinary wind-shift, precipitation begin/end before begin-only or end-only, and thunderstorm moving before thunderstorm location-only.

**Import Path**: `from metar_taf_parser.command.remark import DefaultCommand`

#### Class: `metar_taf_parser.command.remark.DefaultCommand`

**Signature:**
```python
class DefaultCommand(Command):
    def can_parse(self, code: str) -> any: ...
    def execute(self, code: str, remark: list) -> tuple: ...
```

**Behavior:**
- Constructor takes no arguments.
- `can_parse(code)` always returns `True`, including for `''`.
- `execute(code, remark)` splits `code` once on the first space. It translates only the first token as `Remark.<token>` using the repository i18n helper `_`.
- If translation succeeds, the translated string is appended. If `_` raises `TranslationError`, the raw first token is appended unchanged.
- Returns `('', same_list)` for a one-token input; otherwise returns `(untouched_suffix_after_first_space, same_list)`. The suffix is not stripped or retokenized.

### Component: Ceiling-height command

**Import Path**: `from metar_taf_parser.command.remark import CeilingHeightCommand`

#### Class: `metar_taf_parser.command.remark.CeilingHeightCommand`

**Signature:**
```python
class CeilingHeightCommand(Command):
    regex = r'^CIG (\d{3})V(\d{3})\b'
    def __init__(self): ...
    def can_parse(self, code: str) -> any: ...
    def execute(self, code: str, remark: list) -> tuple: ...
```

**Behavior:**
- Constructor takes no arguments and prepares matching for leading `CIG dddVddd` fragments.
- `can_parse(code)` returns the regex match object for a leading variable-ceiling fragment, or a falsey value when it does not match; it is not normalized to a strict boolean.
- `metar_taf_parser.command.remark.CeilingHeightCommand.execute(code, remark)` extracts the two three-digit groups, multiplies each by `100`, appends `_("Remark.Ceiling.Height").format(min_ceiling, max_ceiling)`, and returns `(remaining_code, same_list)`.
- For `CIG 005V010`, the method appends the localized ceiling string formatted with `500` and `1000` and returns `('', same_list)`.

### Component: Report-parser integration

When `RMK` appears in a METAR, TAF, or TAF trend token list, normal token parsing stops for that container. The parser joins all tokens after `RMK` with single spaces, calls `RemarkParser().parse(...)`, then assigns:
- `container.remarks` to the exact list returned by `RemarkParser.parse(...)`;
- `container.remark` to `' '.join(remarks)`.

No punctuation, filtering, or additional translation is applied at this storage step. The remark pipeline depends on `metar_taf_parser.commons.i18n._` raising `TranslationError` for missing keys so parser-level and default-command fallback can preserve unrecognized remark text instead of aborting.

The direct tested/public symbols for this ability are `metar_taf_parser.parser.parser.RemarkParser`, `metar_taf_parser.command.remark.RemarkCommandSupplier`, `metar_taf_parser.command.remark.DefaultCommand`, `metar_taf_parser.command.remark.CeilingHeightCommand`, and `metar_taf_parser.command.remark.CeilingHeightCommand.execute`.

## Localization-backed terminology

Localization-backed terminology centralizes human-readable labels for decoded weather data, remarks, runway details, converter directions, and parser errors through bundled gettext catalogs. The direct lookup API is `metar_taf_parser.commons.i18n._`; higher-level parsers and model display methods depend on its strict missing-translation behavior.

### Component: Direct translation lookup API

**Import Path**: `from metar_taf_parser.commons.i18n import _`

#### Function: `metar_taf_parser.commons.i18n._`

**Signature:**
```python
def _(message: str) -> str: ...
```

**Parameters:**
- `message` (`str`): an exact gettext key, for example `"Remark.AO2"`, `"Phenomenon.RA"`, `"CloudQuantity.BKN"`, `"Converter.NE"`, or `"ErrorCode.IncompleteRunwayInformation"`.

**Returns:**
- The localized `str` for `message` from the active gettext catalog.

**Raises:**
- `metar_taf_parser.commons.exception.TranslationError` when gettext resolves the key to the same string that was requested. Returning the untranslated key is not a valid success case for this function.

**Missing-translation exception contract:**
- `TranslationError` is constructed with `translation=message` and `message='Missing translation'`.
- Instances expose two public attributes: `.translation` containing the missing key, and `.message` containing the explanatory text.
- The class does not need additional behavior beyond being an `Exception` subtype with those attributes for this ability.

### Component: Language selection and gettext catalog behavior

Language detection and gettext initialization happen once when `metar_taf_parser.commons.i18n` is imported. The `_` function reuses that cached translation object; changing the process locale after import does not change lookup results unless the module is reloaded.

The selected language is derived from `locale.getlocale()[0]` using only its first two characters. If no locale code is available, or if that short code is not one of the bundled locale directory names, English (`'en'`) is used. Translations are loaded through gettext using the `messages` domain from the package’s bundled locale catalogs, with gettext fallback enabled.

Bundled locale directories include `de`, `en`, `es`, `fr`, `it`, `pl`, `tr`, `ru-RU`, and `zh-CN`. Because selection uses only a two-letter code, normally selectable short-code locales are the plain two-letter directories such as `de`, `en`, `es`, `fr`, `it`, `pl`, and `tr`. Host locales such as `ru_RU` and `zh_CN` shorten to `ru` and `zh`, which do not match the bundled `ru-RU` and `zh-CN` directory names, so they fall back to English under this rule.

### Component: Observable terminology users

The same `_` lookup is the shared source for user-visible strings in several parts of the package:
- remark parser templates and standalone remark codes such as `Remark.AO1`, `Remark.AO2`, `Remark.PeakWind`, and `Remark.Sea.Level.Pressure`;
- weather, cloud, and direction labels such as `Phenomenon.*`, `Descriptive.*`, `CloudQuantity.*`, and `Converter.*`;
- runway deposit wording such as `DepositThickness.*`, `DepositBrakingCapacity.*`, and `DepositBrakingCapacity.default`;
- parser error text such as `ErrorCode.IncompleteRunwayInformation`;
- enum display strings: many enums in the model layer implement `__repr__` by calling `_` with their terminology key, so localization affects string representations of cloud quantities/types, deposit labels, flags, weather-change labels, intensities, and related enum values.

This strict lookup contract is also a parser invariant: specialized remark commands may fail on a missing localization key, and the remark pipeline can then fall back to default token handling or raw-token preservation. Other parser outputs that call `_` directly should treat the returned localized strings as canonical output under the import-time selected language.

## Unit and code conversion helpers

Conversion helpers in `metar_taf_parser.commons.converter` normalize compact METAR, TAF, and remark codes into the primitive strings and numbers stored on parsed model objects. The public access pattern for this ability is module-based: `metar_taf_parser.commons` must allow `from metar_taf_parser.commons import converter`, and callers access the functions as attributes of that `converter` module.

### Component: Direction, visibility, temperature, and altimeter converters

These helpers are intentionally thin converters. They do not define custom exception types or wrap built-in failures; invalid inputs that reach `int(...)`, `float(...)`, arithmetic, or string methods should propagate the corresponding built-in exception.

#### `metar_taf_parser.commons.converter.degrees_to_cardinal`

**Import Path**: `from metar_taf_parser.commons import converter` then `converter.degrees_to_cardinal(...)`

**Signature:**
```python
def degrees_to_cardinal(input: str) -> str: ...
```

**Behavior:** Converts a string wind-direction token into a 16-point compass label. The function first uses `input.isnumeric()` as its acceptance check. If that check is false for any string, including arbitrary text such as `'anything'`, it returns the literal string `'VRB'`.

For numeric strings, convert to `int` degrees and map into 22.5-degree sectors with wraparound over this label set: `N`, `NNE`, `NE`, `ENE`, `E`, `ESE`, `SE`, `SSE`, `S`, `SSW`, `SW`, `WSW`, `W`, `WNW`, `NW`, `NNW`. Examples: `'80' -> 'E'`, `'30' -> 'NNE'`, `'200' -> 'SSW'`, `'280' -> 'W'`, `'300' -> 'WNW'`, `'130' -> 'SE'`, `'230' -> 'SW'`, `'2' -> 'N'`, `'345' -> 'NNW'`, and `'VRB' -> 'VRB'`. Shared wind parsing uses this output as the model `Wind.direction` label.

#### `metar_taf_parser.commons.converter.convert_visibility`

**Import Path**: `from metar_taf_parser.commons import converter` then `converter.convert_visibility(...)`

**Signature:**
```python
def convert_visibility(input: str) -> str: ...
```

**Behavior:** Formats a 4-digit metric visibility code as the display string stored on parsed visibility objects. If `input == '9999'`, return exactly `'> 10km'`. For all other values, convert with `int(input)` and append `'m'`; for example, `'4512' -> '4512m'`. This helper returns a string, not a numeric distance.

#### `metar_taf_parser.commons.converter.convert_temperature`

**Import Path**: `from metar_taf_parser.commons import converter` then `converter.convert_temperature(...)`

**Signature:**
```python
def convert_temperature(input: str) -> int: ...
```

**Behavior:** Converts METAR/TAF signed Celsius temperature tokens to integers. A token beginning with `'M'` is negative and uses the substring after `M`, so `'M12' -> -12`. Other values are converted directly with `int(input)`, so `'05' -> 5`. This converter is shared by METAR temperature/dew-point parsing and TAF dated `TX`/`TN` temperature parsing.

#### `metar_taf_parser.commons.converter.convert_inches_mercury_to_pascal`

**Import Path**: `from metar_taf_parser.commons import converter` then `converter.convert_inches_mercury_to_pascal(...)`

**Signature:**
```python
def convert_inches_mercury_to_pascal(input: int | float) -> float: ...
```

**Behavior:** Converts an inches-of-mercury altimeter value by returning the raw multiplication result `33.8639 * input`. The result is not rounded, formatted, or truncated by this helper. For example, `29.92` returns approximately `1013.20` within normal floating-point tolerance. METAR altimeter parsing performs any later `int(...)` truncation after calling this converter.

### Component: Remark-code numeric normalization

These helpers support remark decoding by turning compact encoded quantities into decimal numbers before localized remark templates are formatted.

#### `metar_taf_parser.commons.converter.convert_temperature_remarks`

**Import Path**: `from metar_taf_parser.commons import converter` then `converter.convert_temperature_remarks(...)`

**Signature:**
```python
def convert_temperature_remarks(sign: str, temperature: str) -> float: ...
```

**Behavior:** Converts a remark temperature sign flag and a three-digit tenths value into a decimal Celsius value. Compute `float(temperature) / 10`. If `sign == '0'`, return that positive value; for any other sign string, return its negative. There is no validation that the sign is limited to known remark sign codes. Examples: `('0', '142') -> 14.2` and `('1', '021') -> -2.1`.

#### `metar_taf_parser.commons.converter.convert_precipitation_amount`

**Import Path**: `from metar_taf_parser.commons import converter` then `converter.convert_precipitation_amount(...)`

**Signature:**
```python
def convert_precipitation_amount(amount: str) -> float: ...
```

**Behavior:** Converts a compact precipitation amount string into hundredths by returning `float(amount) / 100`. Example: `'0217' -> 2.17`. Remark decoders for 24-hour and 3/6-hour precipitation totals use this decimal value when formatting human-readable remark output.

## Command-based parser extensibility

Parsing is organized as a command-dispatch workflow: supplier classes keep ordered handler lists, select the first handler whose `can_parse(...)` result is truthy, and parser loops call that handler’s `execute(...)` method to mutate the target report, trend, or remark list. The same pattern covers common weather tokens, METAR-only tokens, TAF-only hazard tokens, and remarks.

### Component: Shared command supplier for common weather tokens

**Import Path**: `from metar_taf_parser.command.common import CommandSupplier`

#### Class: `metar_taf_parser.command.common.CommandSupplier`

**Signature:**
```python
class CommandSupplier:
    def __init__(self): ...
    def get(self, input: str): ...
```

**Observable state:** each instance exposes `_commands`, a list of 8 command objects in this exact order:
1. `WindShearCommand()`
2. `WindCommand()`
3. `WindVariationCommand()`
4. `MainVisibilityCommand()`
5. `MainVisibilityNauticalMilesCommand()`
6. `MinimalVisibilityCommand()`
7. `VerticalVisibilityCommand()`
8. `CloudCommand()`

**Method contract:**
- `get(input: str)` iterates `_commands` in order and returns the first command object for which `command.can_parse(input)` is truthy.
- If no command matches, it returns `None`.
- Supplier matching must use truthiness rather than requiring a strict `bool`; built-in commands commonly return regular-expression match objects from `can_parse(...)`.

### Component: METAR-only command supplier

**Import Path**: `from metar_taf_parser.command.metar import CommandSupplier`

#### Class: `metar_taf_parser.command.metar.CommandSupplier`

**Signature:**
```python
class CommandSupplier:
    def __init__(self): ...
    def get(self, input: str): ...
```

**Observable state:** each instance exposes `_commands`, a list of 4 command objects in this exact order:
1. `RunwayCommand()`
2. `TemperatureCommand()`
3. `AltimeterCommand()`
4. `AltimeterMercuryCommand()`

**Method contract:**
- `get(input: str)` returns the first METAR command whose `can_parse(input)` result is truthy, or `None` when the token is not handled by this supplier.
- Matching follows the same truthy-result convention as the common supplier.
- The METAR parser consults this supplier only after shared parsing and report-flag parsing have not consumed the token.
- Malformed or incomplete runway tokens that pass the generic runway-prefix check can raise `metar_taf_parser.commons.exception.ParseError`; the error text is the localized value for `_("ErrorCode.IncompleteRunwayInformation")`.

### Component: TAF-only command supplier

**Import Path**: `from metar_taf_parser.command.taf import TAFCommandSupplier`

#### Class: `metar_taf_parser.command.taf.TAFCommandSupplier`

**Signature:**
```python
class TAFCommandSupplier:
    def __init__(self): ...
    def get(self, input: str): ...
```

**Observable state:** each instance exposes `_commands`, a list of 2 command objects in this exact order:
1. `IcingCommand()`
2. `TurbulenceCommand()`

**Method contract:**
- `get(input: str)` returns the first hazard-layer command whose `can_parse(input)` result is truthy, or `None` when the token is not a TAF hazard token.
- `TAFParser` applies this supplier both to the main forecast body and to each parsed TAF trend, so icing and turbulence handlers must work with any TAF hazard container.

### Component: Parser base class integration

**Import Path**: `from metar_taf_parser.parser.parser import AbstractParser`

#### Class: `metar_taf_parser.parser.parser.AbstractParser`

**Signature:**
```python
class AbstractParser(abc.ABC):
    FM = 'FM'
    TEMPO = 'TEMPO'
    BECMG = 'BECMG'
    RMK = 'RMK'
    TOKENIZE_REGEX = r'\s((?=\d\/\dSM)(?<!\s\d\s)|(?!\d\/\dSM))|='
    INTENSITY_REGEX = r'^(-|\+|VC|RE)'
    CAVOK = 'CAVOK'

    def __init__(self): ...
    @abc.abstractmethod
    def parse(self, input: str): ...
    def tokenize(self, input: str): ...
    def _parse_weather_condition(self, input: str): ...
    def general_parse(self, abstract_weather_container: AbstractWeatherContainer, input: str): ...
```

**Constructor contract:** initializes `_common_supplier` as a `metar_taf_parser.command.common.CommandSupplier` instance for shared token dispatch.

**`tokenize(input: str) -> list[str]`:**
- Splits a raw report or forecast string into non-empty tokens.
- Preserves any leading report-type token such as `METAR` or `TAF` as a normal token.
- Removes a trailing `=` because `=` is a token delimiter.
- Preserves internal spacing in fractional statute-mile visibility groups, so `1 1/2SM` remains one token rather than becoming two tokens.

**`_parse_weather_condition(input: str) -> WeatherCondition | None`:**
- Parses generic weather-condition tokens that were not consumed by command suppliers.
- Recognizes an optional leading intensity code (`-`, `+`, `VC`, or `RE`), then a descriptive code when present, then one or more phenomenon codes in left-to-right order.
- Returns a `WeatherCondition` populated with `intensity`, `descriptive`, and `phenomenons` when the whole token is consumed and the condition is valid.
- Returns `None` if any unconsumed text remains or if the token does not form a valid weather condition. A descriptive-only condition is valid for thunderstorm (`TS`); otherwise validity requires at least one phenomenon.

**`general_parse(abstract_weather_container, input: str)`:**
- If `input == AbstractParser.CAVOK`, sets `abstract_weather_container.cavok = True`, ensures a `Visibility` object exists, sets `visibility.distance = '> 10km'`, and returns `True`.
- Otherwise asks `_common_supplier.get(input)` for a common command. If one is found, returns that command’s `execute(...)` result; built-in common commands return `True` when they consume a token.
- If no common command matches, falls back to `_parse_weather_condition(input)` and passes the result to `abstract_weather_container.add_weather_condition(...)`. This yields `True` for a valid weather-condition token and `None` for invalid or unrecognized tokens.

### Component: Remark-side command supplier

**Import Path**: `from metar_taf_parser.command.remark import RemarkCommandSupplier`

#### Class: `RemarkCommandSupplier`

**Signature:**
```python
class RemarkCommandSupplier:
    def __init__(self): ...
    def get(self, code: str): ...
```

**Observable state and behavior:**
- Each instance exposes `default_command`, an instance of `DefaultCommand`.
- Each instance exposes `_command_list`, an ordered list of 39 specialized remark commands.
- `get(code: str)` returns the first command in `_command_list` whose `can_parse(code)` result is truthy.
- If no specialized command matches, `get(...)` returns `default_command` rather than `None`.
- Remark commands consume leading text and return `(remaining_code, remark_list)`, while the default command handles unmatched tokens and missing translation fallback.

### Component: command protocol invariants

A command object used by any supplier must provide `can_parse(input_or_code)` and `execute(target, input_or_code)` methods. `can_parse(...)` may return any truthy value on match, including a regex match object, and a falsey value on no match. `execute(...)` mutates the supplied target container/list and returns the command-specific result expected by the parser loop, commonly `True` for weather-token commands and `(remaining_text, remarks)` for remark commands.

Implement the Python repository from scratch in `/workspace/click-loglevel` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`click-loglevel` is a small Python library for Click-based command-line applications that need a reliable `--log-level` option. Instead of treating log levels as free-form strings, it provides a single typed interface, `click_loglevel.LogLevel`, that plugs into Click or asyncclick parameter parsing and returns the numeric values expected by Python’s standard `logging` module.

The repository is centered on that one public parameter type rather than on a standalone CLI or service. Its job is to make logging configuration in application CLIs consistent and user-friendly: standard level names such as `DEBUG` or `ERROR` are accepted case-insensitively, integer levels are passed through directly, and applications can register additional custom levels when they extend Python logging beyond the built-in names.

In practice, the main workflows are:
- **CLI option parsing**: use `LogLevel()` as the `type=` for a Click or asyncclick option or argument.
- **Level normalization**: convert symbolic or numeric user input into the integer log level consumed by `logging.basicConfig()` and related APIs.
- **Custom level support**: extend accepted values with application-defined levels, either by supplying names for pre-registered logging levels or an explicit name-to-value mapping.
- **CLI ergonomics**: expose the accepted level names in help text and shell completion so users can discover valid values directly from the command line.

For users, the primary interface is the Python API: import `LogLevel`, attach it to a Click parameter, and let the library handle validation, normalization, and completion behavior for logging level input.

## Click log-level parameter type

`click-loglevel` exposes one public Click-compatible parameter type, `click_loglevel.LogLevel`, for accepting logging levels as option or argument values in Click and asyncclick commands. It normalizes recognized symbolic names and integer-like input into the numeric levels used by Python’s `logging` module, while also supplying Click-facing help and completion hooks.

### Component: public `LogLevel` parameter type

**Import Path**: `from click_loglevel import LogLevel`
**Public API name**: `click_loglevel.LogLevel`
**Repository-symbol reference**: `src.click_loglevel.LogLevel`

#### Class: `LogLevel`

```python
class LogLevel(click.ParamType):
    name = "log-level"
    __name__ = "log-level"
    LEVELS = ["NOTSET", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    def __init__(self, extra: Iterable[str] | Mapping[str, int] | None = None) -> None: ...
    def convert(self, value: str | int, param: click.Parameter | None, ctx: click.Context | None) -> int: ...
    def get_metavar(self, param: click.Parameter, ctx: click.Context | None = None) -> str: ...
    def shell_complete(self, _ctx: click.Context, _param: click.Parameter, incomplete: str) -> list[CompletionItem]: ...
    def get_completions(self, incomplete: str) -> Iterator[str]: ...
```

`LogLevel` is a subclass of `click.ParamType`. Its Click type name is `"log-level"`; the type definition includes both `name = "log-level"` and `__name__ = "log-level"` for compatibility with Click/asyncclick type naming behavior.

**Constructor parameters:**
- `extra`: Optional custom levels. Supported values are:
  - `None`, meaning only the built-in symbolic levels are accepted.
  - `Mapping[str, int]`, where each key is a custom level name and each value is the numeric level returned for that name.
  - `Iterable[str]`, where each item is a custom level name resolved through `logging.getLevelName(name)`. The constructor does not itself reject an unregistered iterable name; callers should register such names with `logging.addLevelName()` when they expect numeric results.

**Instance state and ordering contract:**
- Built-in levels are registered in this exact order: `NOTSET`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
- Extras are appended after the built-ins in the iteration order supplied by `extra`.
- Symbolic parsing and completion use uppercase normalized level names, so matching is case-insensitive.
- Display/metavar text preserves the names used for display: built-ins as listed in `LEVELS`, and extra names with their original supplied spelling.
- Instances expose a `metavar` string in the exact bracketed pipe-separated form, for example `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL]`.

#### Conversion behavior: `LogLevel.convert(...)`

```python
def convert(
    self,
    value: str | int,
    param: click.Parameter | None,
    ctx: click.Context | None,
) -> int: ...
```

**Returns:** the numeric log level value for valid CLI input.

**Behavior:**
- Conversion tries `int(value)` first. This accepts actual integers and strings accepted by Python `int()`, including values such as `"42"` and `" 42 "`. Numeric values are not restricted to the predefined logging constants.
- Only `ValueError` from the integer conversion triggers symbolic lookup. In normal CLI use, symbolic input is a string.
- Symbolic lookup is case-insensitive. The built-in names map to the corresponding `logging` constants: `NOTSET` → `0`, `DEBUG` → `10`, `INFO` → `20`, `WARNING` → `30`, `ERROR` → `40`, and `CRITICAL` → `50`.
- Custom names supplied through `extra` participate in the same case-insensitive lookup.
- If a Click option using this type is omitted and the option has no default, Click/asyncclick can pass `None` through to the command callback without this type forcing a value. If the option default is already an integer, the callback receives that integer.

**Raises:**
- On an unrecognized non-numeric string, raises Click’s parameter-conversion failure through `click.ParamType.fail()`. The failure message is exactly `"{value!r}: invalid log level"`, e.g. `"'VERBOSE': invalid log level"` when `VERBOSE` is not registered.

#### Click integration hooks

```python
def get_metavar(
    self,
    param: click.Parameter,
    ctx: click.Context | None = None,
) -> str: ...
```

Returns the instance’s precomputed `metavar` string. In Click help output, an option such as `--log-level` using the default type is displayed with `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL]`. asyncclick uses the same conversion contract, but its help rendering should not be assumed to honor this hook in the same way.

```python
def shell_complete(
    self,
    _ctx: click.Context,
    _param: click.Parameter,
    incomplete: str,
) -> list[CompletionItem]: ...
```

Returns a list of `click.shell_completion.CompletionItem` objects, one for each raw completion string produced by `get_completions(incomplete)`. The context and parameter arguments are accepted for Click’s shell-completion protocol and are not part of the matching decision.

### Component: symbolic completion support

**Owning public class**: `click_loglevel.LogLevel`
**Repository-symbol reference**: `src.click_loglevel.LogLevel.get_completions`

#### Method: `LogLevel.get_completions(...)`

```python
def get_completions(self, incomplete: str) -> Iterator[str]: ...
```

**Parameters:**
- `incomplete`: The current partial token to complete.

**Returns:** an iterator of matching level-name strings.

**Behavior:**
- Matching is case-insensitive: the prefix is compared against uppercase normalized registered names.
- Matching uses prefix semantics: a registered level is suggested when its normalized name starts with the normalized `incomplete` string.
- Returned completion strings are the normalized uppercase registry keys, not the original display spelling from `extra`. For example, `LogLevel(extra={"Verbose": 5, "Notice": 25})` completes custom names as `VERBOSE` and `NOTICE`.
- Results are yielded in registration order: built-ins first in `LEVELS` order, followed by extras in the order supplied to the constructor.
- An empty `incomplete` string matches all registered names in that order.
- Examples: `"in"` yields `INFO`; `"Q"` yields no completions; with `extra={"Verbose": 5, "Notice": 25}`, `"n"` yields `NOTSET` followed by `NOTICE`.

## Log level parsing and normalization

`click_loglevel.LogLevel` normalizes successful CLI log-level values into the integer levels used by Python’s `logging` module. It accepts the standard logging level names case-insensitively, accepts integer-convertible values directly, and leaves omitted Click/asyncclick options to the surrounding command framework.

### Component: public `LogLevel` conversion interface

**Import Path**: `from click_loglevel import LogLevel`

#### Class: `click_loglevel.LogLevel`

**Signature:**
```python
class LogLevel(click.ParamType):
    name = "log-level"
    __name__ = "log-level"
    LEVELS = ["NOTSET", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    def __init__(self, extra: Iterable[str] | Mapping[str, int] | None = None) -> None: ...
    def convert(
        self,
        value: str | int,
        param: click.Parameter | None,
        ctx: click.Context | None,
    ) -> int: ...
```

**Role:**
`LogLevel` is a `click.ParamType` subclass for log-level options and arguments. Its public type identity is `name = "log-level"`, and the class also exposes `__name__ = "log-level"` for compatibility with Click-style parameter type handling.

**Built-in levels:**
`LogLevel.LEVELS` contains the built-in symbolic names in this exact order: `NOTSET`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. Each built-in name maps to the corresponding standard-library `logging` constant of the same name, e.g. `DEBUG` returns `logging.DEBUG`, `INFO` returns `logging.INFO`, and so on.

### Component: `convert()` parsing contract

#### Method: `LogLevel.convert(...)`

**Signature:**
```python
def convert(
    self,
    value: str | int,
    param: click.Parameter | None,
    ctx: click.Context | None,
) -> int: ...
```

**Parameters:**
- `value`: A raw parameter value supplied by Click/asyncclick or by a direct caller. The supported normalization cases are strings and integer-convertible values.
- `param`, `ctx`: Click context objects passed to Click’s failure machinery when a supported string value is invalid.

**Returns:**
- `int`: the normalized logging level for every successful conversion.

**Successful conversion behavior:**
- Conversion first attempts `int(value)` and returns that integer result when it succeeds. This accepts actual integers and strings accepted by Python’s `int()`, including whitespace-padded numeric strings such as `" 42 "`.
- Numeric values are not range-checked and do not need to match a predefined logging level; for example, `42` normalizes to `42`.
- Symbolic lookup is used only after `int(value)` raises `ValueError`. The symbolic value is matched case-insensitively by uppercasing the input.
- The six built-in symbolic names normalize to the corresponding `logging` constants: `NOTSET`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`. Any casing of those names is accepted, such as `"debug"`, `"dEbUg"`, or `"DEBUG"`.

**Failure behavior:**
- If a non-numeric symbolic string is not a recognized built-in or configured custom level, `convert()` fails through `click.ParamType.fail()` with the exact message passed to Click:
  ```text
  {value!r}: invalid log level
  ```
  For example, the value `"logging.INFO"` uses the message `"'logging.INFO': invalid log level"`.
- Only `ValueError` from the initial `int(value)` attempt triggers symbolic-name lookup. Other exceptions from `int(value)` are not converted into the `invalid log level` Click failure. The documented Click failure contract therefore applies to invalid string-like symbolic inputs, not to arbitrary unsupported objects passed directly to `convert()`.

### Component: command-facing normalization outcomes

When used as `type=LogLevel()` in Click or asyncclick, successful provided values reach the command callback as integers, not as the original strings. A default that is already an integer, such as `logging.INFO`, is delivered as that integer value. If an option using `LogLevel()` is omitted and the option itself has no default, the command receives `None`; no normalization result is produced for the missing value.

Custom levels supplied through the constructor’s `extra` argument extend the same case-insensitive symbolic lookup used for built-ins. Their registration modes and display behavior are part of the custom-level feature; for parsing here, the important shared rule is that integer conversion is attempted first, then symbolic lookup uses the configured level names case-insensitively.

## Custom log level registration

`click_loglevel.LogLevel` extends the accepted symbolic log-level set with application-defined names supplied at construction time. Custom registration affects the same public behaviors as built-in levels: parsing, Click help/metavar text, and shell-completion candidates.

### Component: Public custom-level interface

**Import Path**: `from click_loglevel import LogLevel`

#### Class: `click_loglevel.LogLevel`

**Signature:**
```python
class LogLevel(click.ParamType):
    name = "log-level"
    LEVELS = ["NOTSET", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    def __init__(self, extra: Iterable[str] | Mapping[str, int] | None = None) -> None: ...
```

**Parameters:**
- `extra`: Optional custom level definitions.
  - `None`: only the built-in names in `LogLevel.LEVELS` are accepted.
  - `Mapping[str, int]`: keys are custom symbolic names; values are the levels returned for those names.
  - `Iterable[str]`: entries are symbolic names resolved against the standard-library `logging` level-name registry at construction time.

**Registration behavior:**
- Built-in symbolic names are always available first, in this fixed order: `NOTSET`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
- Custom names are appended after the built-ins in the iteration order of the provided mapping or iterable. This ordering is visible in generated metavar/help text and in completion results.
- All symbolic lookup is case-insensitive: custom names such as `Verbose`, `VERBOSE`, and `verbose` match the same input name after normalization.
- Duplicate names after case normalization are not rejected. Later custom definitions replace earlier lookup values for the same normalized name, including built-in names; this is not a recommended use case, and display text may still include the supplied duplicate spellings.

### Component: Mapping-based custom levels

Mapping mode is the direct registration form for applications that know the numeric value for each custom level.

**Example:**
```python
ll = LogLevel(extra={"VERBOSE": 15, "NOTICE": 25})
```

**Behavior contract:**
- No prior `logging.addLevelName()` call is required for parsing mapping-provided names.
- The mapping value is returned for a matching symbolic input. For example, with `extra={"VERBOSE": 15, "NOTICE": 25}`, inputs `"VERBOSE"`, `"verbose"`, and `"VeRbOsE"` return `15`, while `"NOTICE"`, `"notice"`, and `"nOtIcE"` return `25`.
- Display casing for help/metavar text preserves the mapping keys exactly as supplied. For example, `extra={"Verbose": 15, "Notice": 25}` produces the metavar text `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL|Verbose|Notice]`.
- Completion candidates use normalized uppercase names, not display casing; the same mixed-case mapping completes with names such as `VERBOSE` and `NOTICE`.

### Component: Iterable-based custom levels

Iterable mode is intended for names that have already been registered with Python logging, typically before constructing `LogLevel`.

**Example:**
```python
logging.addLevelName(15, "VERBOSE")
logging.addLevelName(25, "NOTICE")
ll = LogLevel(extra=["VERBOSE", "NOTICE"])
```

**Behavior contract:**
- Each iterable entry is resolved through `logging.getLevelName(name)` when the `LogLevel` instance is created; the resolved value is what later conversion returns for that name.
- `LogLevel` does not independently validate that iterable-provided names were registered and does not raise a constructor-time error merely because a name is unknown to `logging`. Correct integer conversion in iterable mode depends on prior `logging.addLevelName()` registration.
- In the normal registered case above, `"VERBOSE"` and its case variants return `15`, and `"NOTICE"` and its case variants return `25`.
- If an iterable name was not registered, successful conversion for that configured name may return the non-integer value produced by `logging.getLevelName(name)` rather than an `int`; mapping mode and built-in names return integer values.
- Help/metavar text preserves iterable entries exactly as supplied. For example, `extra=["Verbose", "Notice"]` produces `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL|Verbose|Notice]`, while parsing remains case-insensitive.

### Component: Conversion, errors, help, and completion effects

#### Method: `LogLevel.convert`

**Signature:**
```python
def convert(
    self,
    value: str | int,
    param: click.Parameter | None,
    ctx: click.Context | None,
) -> int: ...
```

**Behavior:**
- Integer-like input is handled before symbolic lookup, so values accepted by `int(value)` are returned as integers regardless of custom names.
- Non-integer input is matched against built-in and custom symbolic names case-insensitively.
- Unknown symbolic values fail through Click’s parameter-conversion error path with the exact message text `'<value>': invalid log level`; for example, `"VERBATIM"` fails with `'VERBATIM': invalid log level` when that name was not registered on the instance.

#### Related public methods affected by custom registration

**Signatures:**
```python
def get_metavar(
    self,
    param: click.Parameter,
    ctx: click.Context | None = None,
) -> str: ...

def get_completions(self, incomplete: str) -> Iterator[str]: ...
```

**Behavior:**
- `get_metavar()` returns the bracketed pipe-separated display list consisting of the six built-ins followed by extras in provided order.
- `get_completions(incomplete)` matches prefixes case-insensitively and yields normalized uppercase symbolic names in lookup order. With `LogLevel(extra={"Verbose": 5, "Notice": 25})`, prefix `"v"` yields `"VERBOSE"`, and prefix `"n"` yields `"NOTSET"` followed by `"NOTICE"`.
- The same `LogLevel(extra=...)` parsing behavior applies when the type is used in Click or asyncclick commands; Click help output uses the custom metavar, while asyncclick may not render that metavar depending on its own help implementation.

## CLI help and metavar generation

`click_loglevel.LogLevel` supplies Click-friendly help text for log-level parameters by exposing a dynamic metavar: the help placeholder lists the symbolic log-level names accepted by the current `LogLevel` instance, including custom names supplied with `extra`.

### Component: Public `LogLevel` help interface

**Import Path**: `from click_loglevel import LogLevel`

#### Class: `click_loglevel.LogLevel`

**Signature:**
```python
class LogLevel(click.ParamType):
    name = "log-level"
    LEVELS = ["NOTSET", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    def __init__(self, extra: Iterable[str] | Mapping[str, int] | None = None) -> None: ...
    def get_metavar(
        self,
        param: click.Parameter,
        ctx: click.Context | None = None,
    ) -> str: ...
```

**Role:**
`LogLevel` is a `click.ParamType` subclass. For help/usage rendering, its public type name is exactly `"log-level"`, and its default symbolic display order is defined by `LEVELS`: `NOTSET`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.

**Constructor parameter relevant to help output:**
- `extra`: Optional custom log levels. It may be `None`, an `Iterable[str]` of custom level names, or a `Mapping[str, int]` from custom level names to numeric values. Custom names affect the generated metavar in addition to parsing and completion behavior documented elsewhere.

### Component: Metavar output contract

#### Method: `LogLevel.get_metavar(...)`

**Signature:**
```python
def get_metavar(
    self,
    param: click.Parameter,
    ctx: click.Context | None = None,
) -> str: ...
```

**Returns:**
- `str`: A bracketed, pipe-separated list of accepted symbolic log-level names for this `LogLevel` instance.

**Raises:**
- No special repository-defined exception is raised by this method.

**Notes (Logic & Behavior):**
- `get_metavar()` returns the same value for a given `LogLevel` instance regardless of the supplied `param` and `ctx`; the return value is determined by the instance’s constructor configuration.
- The exact format is square brackets around names joined by `|`:
  - default: `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL]`
- Built-in names always appear first and in `LogLevel.LEVELS` order.
- If `extra` is a mapping, custom display names are appended using the mapping’s key iteration order.
- If `extra` is an iterable of names, custom display names are appended in the iterable’s iteration order.
- Custom display names preserve the spelling and casing supplied to `extra`, even though conversion and completion treat names case-insensitively elsewhere. For example:
  - `LogLevel(extra=["VERBOSE", "NOTICE"])` and `LogLevel(extra={"VERBOSE": 15, "NOTICE": 25})` display `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL|VERBOSE|NOTICE]`.
  - `LogLevel(extra=["Verbose", "Notice"])` and `LogLevel(extra={"Verbose": 15, "Notice": 25})` display `[NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL|Verbose|Notice]`.

### Component: Click help rendering boundary

When a standard Click command uses an option such as `@click.option("-l", "--log-level", type=LogLevel(...))`, the option help/usage text includes the metavar returned by `get_metavar()`. The relevant observable substring for the default type is:

```text
--log-level [NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL]
```

With custom levels, the same option text includes the corresponding extended metavar, such as:

```text
--log-level [NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL|VERBOSE|NOTICE]
--log-level [NOTSET|DEBUG|INFO|WARNING|ERROR|CRITICAL|Verbose|Notice]
```

`LogLevel` exposes the same `get_metavar()` method when used in asyncclick-based commands, but this ability’s required observable help-rendering contract is limited to standard Click help output.

## Shell completion for level names

`click_loglevel` exposes shell-completion support for `LogLevel` parameters so CLI users can discover valid symbolic logging levels while typing. Completion uses the same configured symbolic level names as parsing, including custom levels, but it suggests names only; numeric values are accepted by conversion elsewhere but are never generated as completions.

### Component: `LogLevel` completion API

**Import Path**: `from click_loglevel import LogLevel`

#### Class: `click_loglevel.LogLevel`

`LogLevel` is the public parameter type that owns the completion behavior. Its default symbolic level names are, in order, `NOTSET`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`; custom names supplied through `extra` participate in completion after those built-ins.

**Relevant constructor context:**
```python
class LogLevel(click.ParamType):
    LEVELS = ["NOTSET", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

    def __init__(self, extra: Iterable[str] | Mapping[str, int] | None = None) -> None: ...
```

For completion, custom levels supplied either as a mapping or as an iterable are matched case-insensitively and returned as uppercase normalized names. This differs from help/metavar display, where mixed-case custom names may be shown with their original casing.

#### Method: `LogLevel.get_completions`

**Signature:**
```python
def get_completions(self, incomplete: str) -> Iterator[str]: ...
```

**Parameters:**
- `incomplete` (`str`): The partial token currently being completed.

**Returns:**
- `Iterator[str]`: Matching symbolic level names.

**Behavior:**
- Matching is case-insensitive: the partial input is compared as an uppercase prefix.
- A level name is included only when the normalized level name starts with the normalized `incomplete` string.
- Returned completion strings are uppercase normalized names, such as `"INFO"`, `"WARNING"`, `"NOTICE"`, or `"VERBOSE"`.
- Completion order is observable: built-in names are yielded first in `LogLevel.LEVELS` order, followed by custom names in the order supplied by the constructor/`extra` iteration.
- Completion is symbolic-only. Integers and numeric strings are not suggested, even though `LogLevel.convert()` accepts integer input.
- Non-matching prefixes produce an empty iterator.

**Examples:**
- With `LogLevel()`:
  - `"IN"`, `"in"`, `"In"`, `"info"`, and `"i"` each yield `"INFO"`.
  - `"w"` yields `"WARNING"`; `"n"` yields `"NOTSET"`; `"D"` yields `"DEBUG"`; `"E"` yields `"ERROR"`; `"c"` yields `"CRITICAL"`.
  - `"Q"`, `"v"`, and `"INFOS"` yield no completions.
- With `LogLevel(extra={"Verbose": 5, "Notice": 25})`:
  - `"n"` and `"NOT"` yield `"NOTSET"` followed by `"NOTICE"`.
  - `"NOTS"` yields only `"NOTSET"`; `"NOTI"` yields only `"NOTICE"`.
  - `"v"` yields `"VERBOSE"`.

#### Method: `LogLevel.shell_complete`

**Signature:**
```python
def shell_complete(
    self,
    _ctx: click.Context,
    _param: click.Parameter,
    incomplete: str,
) -> list[click.shell_completion.CompletionItem]: ...
```

**Parameters:**
- `_ctx` (`click.Context`): The active Click context; it does not affect the completion result.
- `_param` (`click.Parameter`): The Click parameter being completed; it does not affect the completion result.
- `incomplete` (`str`): The partial token currently being completed.

**Returns:**
- `list[click.shell_completion.CompletionItem]`: One Click completion item for each string that `get_completions(incomplete)` would produce, in the same order.

**Completion item schema:**
- Each item is a `click.shell_completion.CompletionItem`.
- The item’s completion text/value is exactly the suggested level name, e.g. `item.value == "INFO"`.
- No help text, description, or other metadata is required for these completion items.

### Component: Shared completion invariants

Completion is aligned with the symbolic names accepted by `LogLevel` parsing: built-in and custom names are available, matching ignores case, and custom levels added through `extra` are included. Completion output is always the uppercase normalized form of the symbolic name, even when the same custom name is displayed with mixed case in the help/metavar placeholder. Numeric logging levels remain valid parse inputs but are intentionally outside the completion suggestion set.

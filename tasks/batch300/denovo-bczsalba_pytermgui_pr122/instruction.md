Implement the Python repository from scratch in `/workspace/pytermgui` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

PyTermGUI is a Python **terminal user interface framework** for building interactive text-mode applications. It combines low-level terminal control with a higher-level widget and windowing model, so applications can be written as Python code or loaded from structured UI definitions instead of manually managing ANSI sequences and input handling. The primary interface is the Python API, with an accompanying `ptg` command-line tool for launching demos, inspecting objects, rendering file-defined interfaces, and exporting terminal output.

At its core, the repository provides a full TUI stack: terminal and color abstractions, the TIM markup language for styled text, a composable widget system, and a desktop-style `WindowManager` for full-screen applications with keyboard and mouse interaction. It also includes loaders and serializers for JSON/YAML-defined widget trees, plus exporters that turn recorded terminal output into HTML or SVG.

Major workflows include:
- **Build TUIs in Python** using widgets such as labels, buttons, inputs, containers, splitters, windows, and layout managers.
- **Run full-screen applications** with the window manager, including focus, resizing, mouse events, animations, alerts, toasts, and screenshots.
- **Style terminal output** through TIM markup, palette-aware colors, aliases, and macros that adapt to terminal capabilities and `NO_COLOR` environments.
- **Load interfaces from files** with the JSON/YAML loader pipeline, then render them interactively or print them non-interactively.
- **Use developer-facing tools** through the `ptg` CLI for key inspection, TIM experimentation, color picking, object inspection, syntax highlighting, and terminal export.

## Terminal abstraction and ANSI control

PyTermGUI’s terminal layer provides a replaceable `pytermgui.term.Terminal` object, package-wide global terminal access, ANSI output helpers, mouse event translation, and ANSI-aware string measurement/wrapping utilities used by rendering code.

### Component: Terminal object and global terminal access

#### Class: `pytermgui.term.Terminal`

**Import Path**: primary `from pytermgui.term import Terminal`; also re-exported as `from pytermgui import Terminal`.

**Signature:**
```python
class Terminal:
    def __init__(
        self,
        stream: TextIO | None = None,
        *,
        size: tuple[int, int] | None = None,
    ) -> None: ...
```

`pytermgui.term.Terminal` wraps an output stream and terminal state. If `stream` is omitted it uses `sys.stdout`. If `size` is supplied, it becomes the terminal size; otherwise size is read from the active terminal. Construction initializes `size`, `forced_colorsystem`, `origin`, `displayhook_installed`, a recorder slot, and resize listener state. The default coordinate origin is `(1, 1)`, and `displayhook_installed` defaults to `False`. If `PTG_COLOR_SYSTEM` names a valid `ColorSystem` member, `forced_colorsystem` starts with that value; otherwise normal capability detection is used.

**Important members:**

- `pytermgui.term.Terminal.width -> int`: returns `self.size[0]`.
- `pytermgui.term.Terminal.height -> int`: returns `self.size[1]`.
- `pytermgui.term.Terminal.colorsystem -> ColorSystem`: precedence is `forced_colorsystem`, then `NO_COLOR` -> `ColorSystem.NO_COLOR`, then `COLORTERM`/`TERM` values `"24bit"` or `"truecolor"` -> `ColorSystem.TRUE`, `"256color"` -> `ColorSystem.EIGHT_BIT`, otherwise `ColorSystem.STANDARD`.
- `Terminal.is_interactive() -> bool`: returns whether `sys.ps1` exists.
- `Terminal.isatty() -> bool`: returns `sys.stdin.isatty()`.

**Methods:**
```python
def record(self) -> Generator[Recorder, None, None]: ...
def write(
    self,
    data: str,
    pos: tuple[int, int] | None = None,
    flush: bool = False,
    slice_too_long: bool = True,
) -> None: ...
def print(
    self,
    *items: object,
    pos: tuple[int, int] | None = None,
    sep: str = " ",
    end: str = "\n",
    flush: bool = True,
) -> None: ...
def clear_stream(self) -> None: ...
```

- `pytermgui.term.Terminal.record` is a context manager. It yields a recorder object with at least `recording: list[tuple[str, float]]` and `write(data: str) -> None`. Nested recording raises `RuntimeError(f"{self!r} is already recording.")`; the active recorder is cleared when the context exits.
- `pytermgui.term.Terminal.write` writes the final emitted string to the terminal stream, forwards that same final string to the active recorder when recording, and flushes the stream only when `flush=True`.
- If `data` contains `"\x1b[2J"`, `clear_stream()` runs before the normal write continues. `clear_stream()` attempts to truncate the stream to zero length, suppresses `OSError` with `errno.EINVAL` and Windows truncation failures, then writes `"\x1b[2J"` to the stream.
- For positional writes, the supplied `(x, y)` is offset by `origin`: emitted cursor coordinates are based on `x + origin[0]` and `y + origin[1]`.
- With `pos is not None` and `slice_too_long=True`, output is skipped unless `0 <= ypos < self.height + self.origin[1] + 1` after applying the origin offset. `maximum` is computed as `self.width - xpos` before any left-edge clamp. If `xpos < origin[0]`, the emitted cursor column is clamped to `origin[0]`. Long data is sliced only when `len(data) > maximum`; slicing preserves incomplete ANSI/control sequences by not stopping while `pytermgui.regex.has_open_sequence` reports an open sequence. The emitted positional form is `"\x1b[{ypos};{xpos}H{sliced}\x1b[0m"`.
- With `pos is not None` and `slice_too_long=False`, no clipping/reset suffix is added; the emitted form is `"\x1b[{ypos};{xpos}H{data}"`.
- `pytermgui.term.Terminal.print` joins `items` with `sep`, appends `end`, and delegates to `write`; unlike built-in `print`, `flush` defaults to `True`.

#### Functions: global terminal access

**Import Path**: primary `from pytermgui.term import set_global_terminal, get_terminal`; also re-exported as `pytermgui.set_global_terminal(...)` and `pytermgui.get_terminal()`.

```python
def set_global_terminal(new: Terminal) -> None: ...
def get_terminal() -> Terminal: ...
```

`pytermgui.term.set_global_terminal` replaces the module-level terminal singleton used by `pytermgui.term.get_terminal`. Higher-level terminal, markup, and rendering helpers consult `get_terminal()` at use time, so replacing the global terminal affects subsequent operations immediately. The module creates a default singleton `terminal = Terminal()`.

### Component: ANSI interface helpers

The public ANSI helper layer is available from `pytermgui.ansi_interface` and is re-exported at package root by `pytermgui`. These helpers emit standard terminal control sequences and, except for a few simple screen-buffer wrappers that use normal `print`, route output through the current global terminal.

Key behavior to preserve:
- Screen/cursor helpers: `save_screen()`/`restore_screen()` emit `\x1b[?47h` and `\x1b[?47l`; `set_alt_buffer()`/`unset_alt_buffer()` emit `\x1b[?1049h` and `\x1b[?1049l`; `hide_cursor()`/`show_cursor()` emit `\x1b[?25l` and `\x1b[?25h`; `save_cursor()`/`restore_cursor()` emit `\x1b[s` and `\x1b[u`.
- `clear(what: str = "screen")` supports `"eos"`, `"bos"`, `"screen"`, `"eol"`, `"bol"`, and `"line"` mapped to CSI clear codes; invalid keys surface as `KeyError`.
- Cursor movement helpers emit CSI movement codes: `move_cursor((x, y))` -> `\x1b[{y};{x}H`, `cursor_up/down/right/left(num=1)` -> `A/B/C/D`, next/previous line -> `E/F`, `cursor_column(num=0)` -> `G`, and `cursor_home()` -> `\x1b[H`.
- `set_mode(mode: str | int, write: bool = True) -> str` maps style names `reset`, `bold`, `dim`, `italic`, `underline`, `blink`, `inverse`, `invisible`, `strikethrough`, and `overline` to SGR codes `0`, `1`, `2`, `3`, `4`, `5`, `7`, `8`, `9`, and `53`. The shorthand style functions (`bold`, `dim`, `italic`, `underline`, `blink`, `inverse`, `invisible`, `strikethrough`, `overline`) return the opening SGR sequence, the text, and by default a reset sequence.
- `set_echo()` and `unset_echo()` are POSIX-only wrappers around `stty echo` and `stty -echo`; they are no-ops on non-POSIX systems.
- `report_mouse(event, method="decimal_xterm", stop=False)` supports events `press`, `highlight`, `press_hold`, and `hover`, and methods `None`, `decimal_utf8`, `decimal_xterm`, and `decimal_urxvt`. Unsupported events raise `NotImplementedError(f"Mouse report event {event} is not supported!")`; unsupported methods raise `NotImplementedError(f"Mouse report method {method} is not supported!")`.
- `translate_mouse(code: str, method: str) -> list[MouseEvent | None] | None` returns `None` for a lone escape or malformed input with no recognizable mouse codes. Otherwise it returns a list of `MouseEvent(action: MouseAction, position: tuple[int, int])` or `None` entries for unmapped identifiers. `MouseEvent` is iterable as `(action, position)` and provides `is_scroll()`, `is_primary()`, and `is_secondary()` convenience checks.

### Component: ANSI-aware text measurement and wrapping

#### Function: `pytermgui.helpers.break_line`

**Import Path**: primary `from pytermgui import break_line`; also available as `from pytermgui.helpers import break_line`.

```python
def break_line(
    line: str,
    limit: int,
    non_first_limit: int | None = None,
    fill: str | None = None,
) -> Iterator[str]: ...
```

`pytermgui.helpers.break_line` splits a string into display-width-limited chunks while preserving active ANSI styling and OSC-8 hyperlinks across line boundaries. `non_first_limit` defaults to `limit`; after the first yielded line, the active limit becomes `non_first_limit`. Splitting is character-based rather than word-based, and newline characters force a break without being included in the yielded text. `""` and `"\x1b[0m"` each yield a single empty string. When active styles are present, yielded styled chunks end in `"\x1b[0m"` and following chunks resume the active sequences. If `fill` is provided, each yielded line is padded with that fill string according to the currently active limit.

#### Regex utilities

**Import Paths:**
- `from pytermgui.regex import real_length`; also `from pytermgui import real_length`
- `from pytermgui.regex import strip_ansi`; also reachable as `pytermgui.regex.strip_ansi` and `from pytermgui import strip_ansi`
- `from pytermgui.regex import has_open_sequence`

```python
def strip_ansi(text: str) -> str: ...
def real_length(text: str) -> int: ...
def has_open_sequence(text: str) -> bool: ...
```

- `pytermgui.regex.strip_ansi` removes ANSI/OSC/APC sequences from text. If the object passed as `text` has a `.plain` attribute, that attribute is returned instead.
- `pytermgui.regex.real_length` returns `len(strip_ansi(text))`; it is the display-width helper used by layout, wrapping, and terminal clipping.
- `pytermgui.regex.has_open_sequence` detects unterminated control sequences. CSI sequences opened by `"\x1b["` close only on `m` or `H`; OSC sequences opened by `"\x1b]"` and Kitty APC sequences opened by `"\x1b_G"` close only on `"\x1b\\"`. Representative contract examples: `"\x1b[1"`, `"\x1b]"`, `"\x1b_G"`, and malformed mixed closers such as `"\x1b[Something\x1b\\"` are open; `"\x1b[1m"`, `"\x1b]1\x1b\\"`, and `"\x1b_Gdata\x1b\\"` are closed.

## Color parsing and palette adaptation

PyTermGUI’s color layer parses user-facing color strings into typed color objects, exposes TIM markup and ANSI sequences, and localizes colors against the current global terminal color capability.

### Component: Public imports and parser entry point

**Import Path:** `from pytermgui import Color, IndexedColor, RGBColor, StandardColor, HEXColor, ColorSystem, str_to_color` (required package-root form). The same color classes and parser are also available from `pytermgui.colors`; `ColorSystem` is also available from `pytermgui.term`.

#### Function: `pytermgui.colors.str_to_color`

**Signature:**
```python
def str_to_color(
    text: str,
    is_background: bool = False,
    localize: bool = True,
    use_cache: bool = True,
) -> Color: ...
```

**Behavior:** Parses `text` into a `pytermgui.colors.Color` subclass. Accepted source forms include xterm indexes (`"0"` through `"255"`), RGB triplets (`"45;123;36"`), six-digit hex colors with or without `#`, named colors such as CSS names and xterm aliases, background-prefixed forms like `"@96"`, and ANSI color payload strings such as `"38;5;121m"`, `"48;5;96m"`, `"38;2;45;123;36m"`, and `"48;2;45;123;36m"`.

Observable parsing order:
1. If the input contains only digits, semicolons, and `m`, ANSI color prefixes are normalized: `38;5;` / `48;5;` and `38;2;` / `48;2;` are removed, a trailing `m` is removed, and `48;...` implies background color.
2. If `use_cache=False`, parser caches are cleared before continuing.
3. A leading `@` sets background mode and is removed. `is_background=True` also forces background mode.
4. Named colors map to another parseable color string and are reparsed with the current background intent.
5. Numeric, hex, then RGB matching is attempted.
6. If parsing fails, raise `pytermgui.exceptions.ColorSyntaxError` with exactly `Could not convert {text!r} into a `Color`.` where `text` is the normalized text at failure time.

With `localize=True`, the returned object is passed through `Color.get_localized()` before return. Localization reads the package’s current global terminal object and its `.colorsystem`.

### Component: Base color contract

#### Class: `pytermgui.colors.Color`

**Signature:**
```python
@dataclass
class Color:
    value: str
    background: bool = False
    default_foreground: Color | None = None
    default_background: Color | None = None
```

`pytermgui.colors.Color` is the base for all concrete color objects. `value` stores the color payload, and `background` controls whether generated markup/ANSI targets the background channel.

**Important members:**
- `pytermgui.colors.Color.parse(text: str, background: bool = False, localize: bool = True, use_cache: bool = False) -> Color`: classmethod wrapper around `pytermgui.colors.str_to_color`, forwarding `background` as `is_background`.
- `pytermgui.colors.Color.markup -> str`: TIM tag form, equal to `value` for foreground colors and `"@" + value` for background colors.
- `pytermgui.colors.Color.name -> str`: reverse-parseable name; the base implementation matches `markup`.
- `sequence -> str`: property implemented by concrete subclasses; the base property raises `NotImplementedError`.
- `__format__`: `f"{color:tim}"` returns `color.markup`, `f"{color:seq}"` returns `color.sequence`, and other format specs return `repr(color)`.
- `__call__(text: str, reset: bool = True) -> str`: prefixes `text` with `sequence` and appends a reset sequence when `reset` is true.
- `default_foreground` and `default_background` are mutable class-level overrides used by `get_default_foreground()` and `get_default_background()`. When unset (`None`), those methods query terminal palette slots 10 and 11 and fall back to RGB `(222, 222, 222)` and `(20, 20, 20)` respectively for non-TTY or invalid replies.

`get_localized()` returns `self` when the color’s system is supported by the terminal. Otherwise it converts from the color’s RGB value to the best color type for the current `pytermgui.term.ColorSystem`, preserving `background`. Under `ColorSystem.NO_COLOR`, this produces an indexed greyscale-ramp color object whose RGB-derived properties remain meaningful and whose ANSI sequence has the same `38;5;...` / `48;5;...` shape as an indexed color.

### Component: Concrete color classes and ANSI generation

#### Class: `pytermgui.colors.IndexedColor`

**Signature:**
```python
@dataclass(repr=False)
class IndexedColor(Color): ...
```

Represents an xterm-256 palette index. Construction requires `value` to be decimal text in range `0 <= int(value) < 256`.

**Raises:**
- `ValueError("IndexedColor value has to be numerical, got {value!r}.")` for non-digits.
- `ValueError("IndexedColor value has to fit in range 0-255, got {value!r}.")` for out-of-range indexes.

`pytermgui.colors.IndexedColor.sequence` returns `"\x1b[38;5;{index}m"` for foreground and `"\x1b[48;5;{index}m"` for background. `from_rgb(rgb)` returns the nearest indexed color, delegating to standard-color matching when the active terminal color system is standard.

#### Class: `pytermgui.colors.StandardColor`

**Signature:**
```python
class StandardColor(IndexedColor): ...
```

Represents the ANSI 16-color palette and subclasses `IndexedColor`. Its stored `.value` is an ANSI foreground code string such as `"32"` or `"94"`; background is represented by `background=True`, not by storing the background code.

**Important members:**
- `pytermgui.colors.StandardColor.name -> str`: converts stored ANSI foreground codes back to parseable palette-index form, prefixing `@` for background colors; e.g. `StandardColor("32").name == "2"` and a bright-blue background created from ANSI `104` reports `"@12"`.
- `pytermgui.colors.StandardColor.sequence -> str`: emits `"\x1b[{code}m"`, adding 10 to the stored foreground code when `background=True`.
- `from_ansi(code: str) -> StandardColor`: accepts numeric ANSI color codes in `30..47` or `90..107`; background codes (`40..47`, `100..107`) are normalized to foreground storage plus `background=True`.

**Raises from `from_ansi`:**
- `pytermgui.exceptions.ColorSyntaxError("Standard color codes must be digits, not {code!r}.")`
- `pytermgui.exceptions.ColorSyntaxError("Standard color codes must be in the range ]30;47[ or ]90;107[, got {code_int!r}.")`

#### Class: `pytermgui.colors.RGBColor`

**Signature:**
```python
@dataclass(repr=False)
class RGBColor(Color): ...
```

Represents truecolor RGB as `"r;g;b"`. Construction validates only that the value contains exactly two semicolons before converting the three parts to integers; it does not impose a separate 0-255 range check.

**Raises:** `ValueError("Invalid value passed to RGBColor. Format has to be rrr;ggg;bbb, got {value!r}.")` when the semicolon count is wrong.

`pytermgui.colors.RGBColor.sequence` returns `"\x1b[38;2;r;g;bm"` or `"\x1b[48;2;r;g;bm"`. `from_rgb(rgb)` is public and constructs an `RGBColor` by joining the triplet with semicolons.

#### Class: `pytermgui.colors.HEXColor`

**Signature:**
```python
@dataclass
class HEXColor(RGBColor): ...
```

Represents six-digit hex colors. Values may include a leading `#`; the original hex-style `value` is preserved, so `.name` / `pytermgui.colors.Color.markup` remain parseable as hex. RGB components are derived from the hex text, and `HEXColor` inherits `pytermgui.colors.RGBColor.sequence`; for example `str_to_color("#123456", localize=False).sequence == "\x1b[38;2;18;52;86m"`. Background can be requested either with `@` syntax or `is_background=True`.

### Component: Terminal color capability

#### Enum: `pytermgui.term.ColorSystem`

**Signature:**
```python
class ColorSystem(Enum): ...
```

`pytermgui.term.ColorSystem` values are:
- `ColorSystem.NO_COLOR = -1`
- `ColorSystem.STANDARD = 0`
- `ColorSystem.EIGHT_BIT = 1`
- `ColorSystem.TRUE = 2`

The enum implements `<`, `<=`, `>`, and `>=` by comparing enum values when both operands are `ColorSystem`; comparisons with other types return `NotImplemented`. Terminal color detection uses `terminal.forced_colorsystem` first, then `NO_COLOR`, then `COLORTERM` / `TERM` values (`truecolor` or `24bit` -> TRUE, `256color` -> EIGHT_BIT), falling back to STANDARD. These levels drive `pytermgui.colors.Color.parse` and `pytermgui.colors.str_to_color` localization without changing caller code.

## TIM markup language

PyTermGUI’s TIM markup language converts bracketed style tags into ANSI terminal text, converts ANSI back into markup tokens, and provides a reusable `tim` engine for aliases, macros, hyperlinks, cursor movement, and styled-text segmentation.

### Component: Public entry points and stateful engine

The shared engine is `tim = MarkupLanguage()`, re-exported from both `pytermgui` and `pytermgui.markup`. Public imports include `from pytermgui import tim, StyledText, tokenize_ansi, tokenize_markup, tokens_to_markup` and `from pytermgui.markup import StyledText, tokens`.

#### Class: `pytermgui.markup.language.MarkupLanguage`

**Import Path:** `from pytermgui.markup.language import MarkupLanguage`

```python
class MarkupLanguage:
    def __init__(self, *, strict: bool = False, default_aliases: bool = True, default_macros: bool = True) -> None: ...
```

`strict` is also enabled when `PTG_STRICT_MARKUP` is set. `default_aliases` and `default_macros` populate the instance context. `aliases` and `macros` properties return shallow copies of the current context dictionaries.

Important methods:
- `pytermgui.markup.language.MarkupLanguage.alias(name: str, value: str, *, generate_unsetter: bool = True) -> None`: registers an alias. By default it also registers `/{name}` with clearers for the expanded value.
- `pytermgui.markup.language.MarkupLanguage.define(name: str, method: MacroType) -> None`: registers a macro. `name` must start with `!`; otherwise raises `ValueError("TIM macro names must be prefixed by `!`.")`.
- `clear_cache() -> None`: clears cached parse results; use after changing aliases.
- `pytermgui.markup.language.MarkupLanguage.parse(text: str, optimize: bool = False, append_reset: bool = True) -> str`: parses with this instance’s aliases/macros. Macro-containing inputs are not frozen to stale output when reparsed from cache.
- `pytermgui.markup.language.MarkupLanguage.get_markup(text: str) -> str`: returns `tokens_to_markup(list(tokenize_ansi(text)))`.
- `pytermgui.markup.language.MarkupLanguage.print(*args, **kwargs) -> None`: parses each positional argument as `str(arg)` and forwards all parsed positional arguments plus unchanged keyword arguments to `get_terminal().print`.

### Component: Token model

#### Base and directly used token classes

**Import Paths:** `from pytermgui.markup import tokens` then `tokens.Token` / `tokens.ColorToken`; `from pytermgui.markup.tokens import HLinkToken, ClearToken`

`pytermgui.markup.tokens.Token` is the base token protocol with a `value: str` field supplied by concrete subclasses. `pytermgui.markup.tokens.Token.markup` returns `value`; `pytermgui.markup.tokens.Token.is_plain()` is true only for `PlainToken`; `pytermgui.markup.tokens.Token.is_hyperlink()` is true only for `HLinkToken`. Equality is same concrete type and equal stored fields for dataclass subclasses; `ClearToken` has the special case that `/dim` and `/bold` compare equal. `repr(token)` is `<ClassName markup: 'markup'>` except plain and cursor tokens have their specialized representations.

```python
@dataclass(frozen=True, repr=False)
class ColorToken(Token):
    value: str
    color: Color
```
`pytermgui.markup.tokens.ColorToken.markup` returns `color.markup`, so markup round-trips normalize through the `Color` object rather than the raw `value`.

```python
@dataclass(frozen=True, repr=False)
class HLinkToken(Token):
    value: str
```
`pytermgui.markup.tokens.HLinkToken.markup` returns `"~" + value`; hyperlinks are cleared by `/~`.

```python
@dataclass(frozen=True, repr=False)
class ClearToken(Token):
    value: str
```
`pytermgui.markup.tokens.ClearToken` represents `/`, `/fg`, `/bg`, `/!`, `/~`, and named clearers. `targets(token)` returns false for clear/cursor tokens; `/` targets normal active tags; `/{token.value}` targets matching values; `/~` targets hyperlinks; `/!` targets macros; `/fg` and `/bg` target foreground and background `ColorToken`s respectively.

Supporting tokens include `PlainToken(value)`, `StyleToken(value)`, `AliasToken(value)`, `MacroToken(value, arguments)`, `CursorToken(value, y, x)`, and `PseudoToken(value)`. They provide the token stream shapes consumed by the public parser APIs.

### Component: Tokenization, parsing, and round-tripping

**Import Paths:**
- `import pytermgui; pytermgui.markup.parsing.parse(...)`
- `from pytermgui.markup.parsing import parse_tokens`
- `from pytermgui import tokenize_ansi, tokenize_markup, tokens_to_markup`

```python
def tokenize_markup(text: str) -> Iterator[Token]: ...
def tokenize_ansi(text: str) -> Iterator[Token]: ...
def tokens_to_markup(tokens: list[Token]) -> str: ...
def parse_tokens(tokens: list[Token], *, optimize: bool = False, context: ContextDict | None = None, append_reset: bool = True, ignore_unknown_tags: bool = True) -> str: ...
def parse(text: str, optimize: bool = False, context: ContextDict | None = None, append_reset: bool = True, ignore_unknown_tags: bool = True) -> str: ...
```

`pytermgui.markup.parsing.tokenize_markup` emits plain tokens for non-tag text and recognizes styles, colors, aliases, `!macro` or `!macro(arg:arg)` tokens, `~uri` hyperlinks, clearers, cursor tags `(y;x)`, and pseudos. Cursor tags must contain exactly two `;`-separated values or `MarkupSyntaxError` is raised. Markup groups escaped with preceding backslashes are emitted as plain text according to backslash parity.

`pytermgui.markup.parsing.tokenize_ansi` converts SGR ANSI, cursor-position CSI, and OSC-8 hyperlinks back into tokens. A cursor CSI with no supplied position raises `ValueError(f"Cannot parse cursor when no position is supplied. Match: {posmatch!r}")`; an unparseable simple color part raises `ValueError(f"Could not parse color tag {part!r}.")`.

`pytermgui.markup.parsing.tokens_to_markup` groups consecutive non-plain tokens into `[tag tag]` before the following plain segment, and emits a final trailing tag group if tokens end with non-plain tokens.

`pytermgui.markup.parsing.parse_tokens` renders tokens to ANSI. Macros accumulate until a plain token and are applied in encounter order, calling `method(*args, text)` when arguments exist and `method(text)` otherwise. Hyperlinks wrap plain segments in OSC-8 sequences. `#auto` becomes a contrasting foreground against the current background. `#stash`, `#stash/`, `#pop`, and `#/pop` save/restore active non-plain state; cut/replace variants reset or replace current state. Unknown alias/macro/clear tags are preserved as literal bracketed TIM text when `ignore_unknown_tags=True`; with `False` they raise `MarkupSyntaxError`. An unmatched clearer beginning `/!` raises `MarkupSyntaxError` with cause `"has nothing to target"`.

`pytermgui.markup.parsing.parse` tokenizes markup and delegates to `parse_tokens`. With `append_reset=True`, it appends `[/]` to source text unless the source already ends with `/]`, and `parse_tokens` also appends a final `/` clearer; therefore normal parsed output ends in resets, and preserved unknown tags may be followed by reset sequences.

Color output is localized through the color system when rendering to ANSI, while tokenization stores parseable color forms with non-localized `Color` objects. ANSI-to-TIM round-trips are therefore normalized, not guaranteed source-identical.

### Component: Segmented styled text

#### Class: `pytermgui.markup.language.StyledText`

**Import Paths:** `from pytermgui.markup import StyledText`; also `from pytermgui import StyledText`

```python
@dataclass(frozen=True)
class StyledText:
    sequences: str
    plain: str
    tokens: list[Token]
    link: str | None
```

`StyledText` represents one plain-text segment plus the ANSI sequences active for it. `len(styled)` is `len(styled.plain)`, `str(styled)` is `styled.sequences + styled.plain`, and `styled[index_or_slice]` returns the active sequences plus the selected plain text without appending a reset. `foreground`, `background`, `bold`, `dim`, `italic`, `underline`, `blink`, `blink2`, `strikethrough`, `inverse`, and `overline` are derived from `tokens`; `link` is the current hyperlink target URI or `None`.

`StyledText.group_styles(text: str, tokenizer: Tokenizer = tokenize_ansi, context: ContextDict | None = None) -> Generator[StyledText, None, None]` yields one segment for each plain token while carrying the active non-plain tokens. `pytermgui.markup.language.StyledText.first_of(text: str) -> StyledText | None` returns the first yielded segment or `None`.

### Component: Markup stripping

**Import Path:** `from pytermgui.regex import strip_markup`

```python
def strip_markup(text: str) -> str: ...
```

`pytermgui.regex.strip_markup` is a regex-based plain-text helper: it removes TIM bracket groups matched by the markup regex without semantically parsing them. For example, `strip_markup("[141 @61 !upper]This is a test") == "This is a test"`.

## Widget foundation and styling

PyTermGUI’s widget foundation defines the shared `Widget` state model and the style/character managers used by all renderable widgets. This layer supplies geometry, selection, binding, serialization, ID lookup, dynamic terminal access, and markup-aware style callables that higher-level widgets consume during rendering.

### Component: Core widget contract

#### Class: `pytermgui.widgets.base.Widget`

**Import Path**: primary tested form is `import pytermgui` with access as `pytermgui.widgets.base.Widget`; also supported public forms are `import pytermgui as ptg; ptg.Widget` and `from pytermgui.widgets.base import Widget`.

**Signature:**
```python
class Widget:
    def __init__(self, **attrs: Any) -> None: ...
```

`pytermgui.widgets.base.Widget` is the base class for all widgets. Construction sets `width = 1`, `height = 1`, `depth = 0`, `pos = self.terminal.origin`, `parent = None`, `selected_index = None`, `_selectables_length = 0`, `_relative_width = None`, an empty binding store, no previous render snapshot, and `positioned_line_buffer = []`. `positioned_line_buffer` stores deferred absolute-position output as `list[tuple[tuple[int, int], str]]`. Class-level styles are branched into an instance manager bound to the widget, class-level `chars` are shallow-copied, then every `**attrs` item is assigned as an attribute.

Important class attributes are `styles = pytermgui.widgets.styles.StyleManager()`, `chars: dict[str, str | list[str]] = {}`, `keys = {}`, `serialized = ["id", "pos", "depth", "width", "height", "selected_index", "selectables_length"]`, `size_policy = SizePolicy.FILL`, `parent_align = HorizontalAlignment.CENTER`, and `from_data`, which is installed at package initialization as `staticmethod(pytermgui.auto)`.

**Properties and methods:**

- `terminal -> Terminal`: `pytermgui.widgets.base.Widget.terminal` dynamically returns the current global terminal via `get_terminal()` every time; it is not cached on the widget.
- `id -> str | None`: assigning the same id is a no-op. Assigning a new id deregisters any previous id for this widget from the shared manager, stores the new value, then registers the widget. Registering `None` through the manager is invalid.
- `bindings -> dict`: returns a shallow copy of the internal binding map.
- `selectables_length -> int`: returns `_selectables_length`.
- `selectables -> list[tuple[Widget, int]]`: the base implementation always returns `[(self, 0)]`. Non-selectability is expressed by `is_selectable`, not by an empty `selectables` list.
- `is_selectable -> bool`: true when `selectables_length != 0`.
- `static_width`: setter stores `width = value` and sets `size_policy = SizePolicy.STATIC`.
- `relative_width`: getter returns `_relative_width`; setter sets `size_policy = SizePolicy.RELATIVE` and stores `min(1.0, value)` without immediately resizing `width`.

```python
def pytermgui.widgets.base.Widget._get_style(self, key: str) -> Callable[[str], str]: ...
```
`pytermgui.widgets.base.Widget._get_style` returns `self.styles[key]`, equivalent to mapping access and to defined dot-style access such as `self.styles.border`. The returned object is a one-argument style callable; current style managers return `StyleCall` objects whose equality is based on the wrapped style method. Missing keys propagate the style manager’s lookup error.

```python
def set_style(self_or_cls, key: str, value: StyleValue) -> Widget | type[Widget]: ...
def set_char(self_or_cls, key: str, value: str | list[str]) -> Widget | type[Widget]: ...
```
`set_style` is available on both widget classes and instances and delegates to the object’s `StyleManager`, returning the modified class or instance. `set_char` is also class/instance compatible; it only accepts keys already present in `chars` and raises `KeyError(f"Char {key} is not valid for {obj_or_cls}!")` for unknown keys. Character values may be strings or lists of strings. Character lookup returns a copy for list-valued chars; strings beginning with `"u:"` are interpreted as Unicode character names.

```python
def bind(self, key: str, action: Callable[..., Any], description: str | None = None) -> None: ...
def unbind(self, key: str) -> None: ...
def execute_binding(self, key: Any, ignore_any: bool = False) -> bool: ...
```
`bind` stores `(action, description)`, using `f"Binding of {key} to {action}"` when no description is supplied. Bound callbacks are invoked as `action(self, key)`. `execute_binding` first runs the `keys.ANY_KEY` callback when present and `ignore_any` is false, then runs the specific key binding when present. Its return value is `True` only when the specific key binding exists; running only the `ANY_KEY` callback still returns `False`. `unbind` deletes the binding and lets `KeyError` propagate for absent keys.

```python
def select(self, index: int | None = None) -> None: ...
```
Selects a selectable index. If `is_selectable` is false it raises `TypeError(f"Object of type {type(self)} has no selectables.")`. Non-`None` indices are clamped into `0..selectables_length - 1`; `None` clears selection by storing `selected_index = None`.

```python
def serialize(self) -> dict[str, Any]: ...
def get_change(self) -> WidgetChange | None: ...
def contains(self, pos: tuple[int, int]) -> bool: ...
def handle_mouse(self, event: MouseEvent) -> bool: ...
def handle_key(self, key: str) -> bool: ...
def get_lines(self) -> list[str]: ...
def move(self, diff_x: int, diff_y: int) -> None: ...
def copy(self) -> Widget: ...
def print(self) -> None: ...
def debug(self) -> str: ...
```
`serialize` returns a dictionary with `"type": type(self).__name__`. Entries in `_serialized_fields`/`serialized` prefixed with `"*"` are treated as styled fields: the prefix is removed, the matching style callable is applied to the value (or each list item), and the result is converted back to TIM markup with `get_markup`. `chars` are serialized separately using styles with matching names. `get_change` compares the current size and `get_lines()` output with the previous call, returning `WidgetChange.LINES` on the first call, then `SIZE`, `WIDTH`, `HEIGHT`, `LINES`, or `None` according to what changed. `contains` checks whether a position lies inside `[pos, pos + (width, height))`. `handle_mouse` dispatches to semantic methods such as `on_left_click`, `on_click`, `on_scroll`, `on_hover`, or `on_release` when present and returns `False` otherwise. Base `handle_key` returns `False`. Base `get_lines` must be overridden and raises `NotImplementedError(f"get_lines() is not defined for type {type(self)}.")`. `move` adjusts both `pos` and all stored `positioned_line_buffer` coordinates. `copy` deep-copies the widget. `print` prints each rendered line. `debug` builds a constructor-like string and `__repr__` delegates to it.

### Component: Style callables

#### Class: `pytermgui.widgets.styles.StyleCall`

**Import Path**: primary tested form is `import pytermgui` with access as `pytermgui.widgets.styles.StyleCall`; also supported public forms are `import pytermgui as ptg; ptg.StyleCall` and `from pytermgui.widgets.styles import StyleCall`.

**Signature:**
```python
@dataclass
class StyleCall:
    obj: Widget | type[Widget] | None
    method: Callable[[int, str], str]

    def __call__(self, item: str) -> str: ...
```

`pytermgui.widgets.styles.StyleCall` adapts a two-argument style function `(depth, item)` into the one-argument callable shape used by widgets. Calling it uses `self.obj.depth` and returns `self.method(depth, item)`. If `obj is None`, it raises `ValueError(f"Can not call {self.method!r}, as no object is assigned to this StyleCall.")`. Any exception raised by the wrapped method is re-raised as `RuntimeError(f"Could not apply style {self.method} to {item!r}: {error}")` with the original exception chained. Equality returns true only for another `StyleCall` wrapping an equal `method`; the bound object is not part of equality.

### Component: Style registry and shorthand expansion

#### Class: `pytermgui.widgets.styles.StyleManager`

**Import Path**: primary tested form is `import pytermgui` with access as `pytermgui.widgets.styles.StyleManager`; also supported public forms are `import pytermgui as ptg; ptg.StyleManager` and `from pytermgui.widgets.styles import StyleManager`.

**Signature:**
```python
class StyleManager(UserDict):
    def __init__(self, parent: Widget | type[Widget] | None = None, **base: StyleValue) -> None: ...
    @staticmethod
    def expand_shorthand(shorthand: str) -> MarkupFormatter: ...
    @classmethod
    def merge(cls, other: StyleManager, **styles: str) -> StyleManager: ...
    def branch(self, parent: Widget | type[Widget]) -> StyleManager: ...
    def __call__(self, **styles: StyleValue) -> Any: ...
```

`pytermgui.widgets.styles.StyleManager` stores named widget styles as `StyleCall` entries. Values may be shorthand strings, markup formatters, highlighter styles, existing `StyleCall` instances, or any callable `(depth: int, item: str) -> str`. String values are converted through `pytermgui.widgets.styles.StyleManager.expand_shorthand`; existing `StyleCall` values are rebound by reusing their `.method` with the new manager parent; other callables are wrapped directly.

Styles can be read with mapping syntax (`manager["border"]`) or dot syntax (`manager.border`). Unknown dot reads raise `AttributeError(key, self.data)`. Mapping assignment (`manager[key] = value`) may add new style names. Attribute assignment after setup may only update existing style names or real manager attributes; assigning an unknown style attribute raises `KeyError(f"Style {key!r} was not defined during construction.")`. A compound attribute such as `border__corner` applies the value to each matching existing style key. Calling the manager as `manager(label="60")` mutates styles and returns `manager.parent`, which may be `None` for an unbound manager.

`branch(parent)` returns a detached manager with the same style definitions rebound to `parent`, allowing instance-level style changes without mutating class defaults. `merge(other, **styles)` returns a new unbound manager equivalent to `StyleManager(**{**other, **styles})`; it does not preserve `other.parent`.

```python
@staticmethod
def pytermgui.widgets.styles.StyleManager.expand_shorthand(shorthand: str) -> MarkupFormatter: ...
```
`pytermgui.widgets.styles.StyleManager.expand_shorthand` returns a `MarkupFormatter`; its `.markup` attribute is the expanded TIM template. Observable expansions include `"60" -> "[60]{item}"`, `"141 bold" -> "[141 bold]{item}"`, `"" -> "{item}"`, and a string beginning with a TIM markup group such as `"[!rainbow]Test {item}{depth}"` is preserved unchanged. For non-markup shorthands, TIM aliases are expanded before color analysis; if the resulting style contains background colors but no foreground color, `#auto` is added before the formatter is built. If the shorthand does not contain `"{item}"`, `"{item}"` is appended automatically.

Together, `pytermgui.widgets.base.Widget._get_style`, `pytermgui.widgets.styles.StyleManager`, and `pytermgui.widgets.styles.StyleCall` provide the common styling contract used by rendering, character styling, and serialization across the widget system.

## Layout and interactive widgets

PyTermGUI’s layout layer provides the built-in widgets used to compose terminal interfaces: text labels, buttons and toggles, editable/value controls, vertical and horizontal containers, collapsible sections, frames, and the `pytermgui.auto` conversion shorthand used by containers.

### Component: Public widget import surface

The core widgets are exported both from their implementation modules and from the top-level package. Directly exercised access forms include `import pytermgui; pytermgui.widgets.base.Label`, `pytermgui.widgets.button.Button`, `pytermgui.widgets.checkbox.Checkbox`, `pytermgui.widgets.containers.Container`, `pytermgui.widgets.containers.Splitter`, and `pytermgui.widgets.toggle.Toggle`. Top-level re-exports are also public: `pytermgui.Label`, `pytermgui.Button`, `pytermgui.Checkbox`, `pytermgui.Container`, `pytermgui.Splitter`, `pytermgui.Toggle`, and `from pytermgui import auto`.

### Component: Text and button-like controls

#### Class: `pytermgui.widgets.base.Label`

**Import Path**: `import pytermgui` then access `pytermgui.widgets.base.Label`; also `from pytermgui.widgets.base import Label` and top-level `pytermgui.Label` / `from pytermgui import Label`.

```python
class Label(Widget):
    def __init__(
        self,
        value: str = "",
        style: str | StyleValue = "",
        padding: int = 0,
        non_first_padding: int = 0,
        **attrs: Any,
    ) -> None: ...
```

`Label` stores display text in `value`, has serialized fields including `"*value"`, `"align"`, and `"padding"`, and renders through `styles.value`. Construction applies `style` only when `style != ""`; after base attributes are applied it sets `width = real_length(value) + padding`, so a constructor `width=` attribute is not preserved by default. `get_lines() -> list[str]` styles `value`, wraps it with `break_line`, uses a first-line limit of `width - padding`, and uses `width - padding - non_first_padding` for later wrapped lines. Each returned line is prefixed by `padding` spaces, plus `non_first_padding` spaces on non-first lines; empty content returns `[""]`.

#### Class: `pytermgui.widgets.button.Button`

**Import Path**: `import pytermgui` then access `pytermgui.widgets.button.Button`; also `from pytermgui.widgets.button import Button` and top-level `pytermgui.Button` / `from pytermgui import Button`.

```python
class Button(Widget):
    def __init__(
        self,
        label: str = "Button",
        onclick: Callable[[Button], Any] | None = None,
        padding: int = 0,
        centered: bool = False,
        **attrs: Any,
    ) -> None: ...
```

`Button` is a one-selectable widget (`selectables_length == 1`). If no `width` attribute is supplied, `width` becomes `len(label)`. `handle_mouse(event) -> bool` first allows base `on_<mouse action>` hooks to handle the event. A left click selects index `0`, calls `onclick(self)` when set, and returns `True`; release clears `selected_index` and returns `True`; other unhandled mouse events return `False`. `on_hover(event)` switches to the highlight style and returns `False`; `on_release(event)` restores the label style and returns `False`. `handle_key(key) -> bool` calls `onclick(self)` and returns `True` only for `keys.RETURN` when a callback exists. `get_lines()` returns one styled line with the `delimiter` chars; when `len(label) > width`, it truncates to `max(width - real_length(delimiters) - 3 - padding, 0)` characters and appends `"..."`; with `centered=True` it centers the label within `width` before delimiters and trailing padding.

#### Class: `pytermgui.widgets.checkbox.Checkbox`

**Import Path**: `import pytermgui` then access `pytermgui.widgets.checkbox.Checkbox`; also `from pytermgui.widgets.checkbox import Checkbox` and top-level `pytermgui.Checkbox` / `from pytermgui import Checkbox`.

```python
class Checkbox(Button):
    def __init__(
        self,
        callback: Callable[[Any], Any] | None = None,
        checked: bool = False,
        **attrs: Any,
    ) -> None: ...
```

`Checkbox` is a `Button` whose default chars are delimiter `[" ", " "]`, checked `"▣"`, and unchecked `"□"`. It initializes as unchecked, temporarily suppresses callbacks, toggles once without callback if `checked=True`, then stores the supplied `callback`. `toggle(self, *_: Any, run_callback: bool = True) -> None` flips `checked`, updates `label` to the checked/unchecked char, refreshes rendering, and calls `callback(self.checked)` only when `run_callback` is true.

#### Class: `pytermgui.widgets.toggle.Toggle`

**Import Path**: `import pytermgui` then access `pytermgui.widgets.toggle.Toggle`; also `from pytermgui.widgets.toggle import Toggle` and top-level `pytermgui.Toggle` / `from pytermgui import Toggle`.

```python
class Toggle(Checkbox):
    def __init__(
        self,
        states: tuple[str, str],
        callback: Callable[[str], Any] | None = None,
        **attrs: Any,
    ) -> None: ...
```

`Toggle` stores `self.states`, maps `states[0]` to the checked label and `states[1]` to the unchecked label before base initialization, then toggles without callback so a new toggle displays `states[0]`. Its callback receives the current `label` string, not the boolean flag.

`KeyboardButton` is also a public button variant. It is exported as `pytermgui.KeyboardButton` and accepts `label`, `onclick`, `index=0`, and `bound=None`; it inserts bracket chars around `label[index]`, defaults the binding to `keys.CTRL_<that character>`, and binds that key to invoke the button callback.

### Component: Editable and value widgets

`Slider` is exported as `pytermgui.Slider`. Its constructor accepts `onchange: Callable[[float], Any] | None = None`, `locked: bool = False`, and widget attrs. It is selectable, exposes a clamped `value` property in `[0.0, 1.0]`, ignores value changes while locked, calls `onchange(value)` after accepted changes, changes by `0.1` for left/right-style key groups, and supports click/drag positioning along its rail.

`InputField` is exported as `pytermgui.InputField`. Its constructor accepts `value: str = ""`, keyword-only `prompt: str = ""`, `tablength: int = 4`, `multiline: bool = False`, `cursor: Cursor | None = None`, and widget attrs. It stores text as lines, exposes `value` as newline-joined text and `selection` as the selected span on the cursor row, is selectable, supports cursor movement, insertion, backspace, word removal, optional multiline enter/tab behavior, and mouse click/drag cursor selection. `Cursor` is an iterable dataclass with `row` and `col`.

### Component: Containers, splitters, collapsibles, and frames

#### Class: `pytermgui.widgets.containers.Container`

**Import Path**: `import pytermgui` then access `pytermgui.widgets.containers.Container`; also `from pytermgui.widgets.containers import Container` and top-level `pytermgui.Container` / `from pytermgui import Container`.

```python
class Container(ScrollableWidget):
    def __init__(self, *widgets: Any, **attrs: Any) -> None: ...
```

`Container` stacks child widgets vertically. With no supplied width it uses `40`; with no `box` attr it applies the `"SINGLE"` box after adding initial children. `box` accepts a `Box` instance or a known box-name string; unknown names raise `ValueError("Unknown box type {new}.")`. Non-widget children are converted through `Widget.from_data`; conversion failure raises `ValueError(f"Could not convert {other} of type {type(other)} to a Widget!")`.

Important public collection methods: `__iter__`, `__len__`, `__getitem__`, `__setitem__`, recursive `__contains__`, `__iadd__`/`__add__` returning `self`, `lazy_add`, `set_widgets`, `pop(index=-1)`, and `remove(widget)`. `serialize()` extends base serialization with an `_widgets` list of child serializations. `move()` moves children too; `center(where=None, store=True)` centers against terminal dimensions and returns `self`; `print()` and `wipe()` render/clear at `pos`.

`content_dimensions` is `(content_width, content_height)` after subtracting the styled left/right borders and any non-empty top/bottom borders. `get_lines()` updates child widths by size policy, assigns child positions, aligns child lines by `parent_align`, handles overflow (`HIDE`, `AUTO`→`SCROLL`, `SCROLL`, `RESIZE`), applies vertical alignment, propagates child `positioned_line_buffer`, and sets `height` to the rendered line count. A relative-width child with `relative_width is None` raises `ValueError(f'Widget "{widget}"\'s relative width cannot be None.')`; when both child and parent are static and the child exceeds available width, raise `WidthExceededError(f"Widget {widget}'s static width of {widget.width} exceeds its parent's available width {available}.")`.

Selection is flattened through `selectables`; `selected` returns the currently selected child or `None`. `select(index)` clears child selections first, clamps non-`None` indices into range, selects the target child/inner index, and does not raise `IndexError` for out-of-range indices. `handle_key(key)` gives the selected child first chance, then handles scroll keys, then navigation. Navigation initially selects the first selectable; previous at the first selectable and next past the last return `False` without wrapping. `keys.ENTER` selects the first selectable if needed, forwards enter to the selected child, and returns `True`. Binding execution is checked last. `handle_mouse(event)` first delegates to base hooks, forwards release/drag/scroll to a sticky `_mouse_target` when appropriate, hit-tests children with scroll offset applied, updates selection on handled left clicks, sends a release to the previous sticky target when changing targets, and only wheel-scrolls itself when `overflow == Overflow.SCROLL`.

#### Class: `pytermgui.widgets.containers.Splitter`

**Import Path**: `import pytermgui` then access `pytermgui.widgets.containers.Splitter`; also `from pytermgui.widgets.containers import Splitter` and top-level `pytermgui.Splitter` / `from pytermgui import Splitter`.

```python
class Splitter(Container):
    def __init__(self, *widgets: Any, **attrs: Any) -> None: ...
```

`Splitter` lays children out horizontally and has class default `parent_align = HorizontalAlignment.RIGHT`, separator char `" | "`, and horizontal navigation keys (`LEFT`/`h`/`CTRL_B`, `RIGHT`/`l`/`CTRL_F`). Its `content_dimensions` intentionally returns `(self.height, self.width)`. `get_lines()` subtracts separator widths, divides the remaining width by child count, gives the integer remainder to the first non-static child, preserves static child widths by adjusting later allocation, aligns each child line by the child’s `parent_align`, joins columns with `reset() + styled_separator`, adjusts child positions and positioned output buffers, and sets `height = max(child.height for child in self)`.

`Collapsible` is a public `Container` subclass exported as `pytermgui.Collapsible`. It is constructed from `label`, `*items`, `keyboard=False`, and attrs; it prepends a `Toggle` trigger, uses `box="EMPTY"`, starts collapsed with `height == 1` and hidden overflow, and exposes `toggle()`, `collapse()`, and `expand()` returning `self`. With `keyboard=True`, the first label character is shown in the trigger and bound as a `CTRL_` shortcut.

`Frame` and the public frame presets `ASCII`, `ASCII_X`, `ASCII_O`, `Light`, `Heavy`, `Double`, `Rounded`, `Frameless`, and `Padded` are exported from `pytermgui.widgets.frames` and top-level `pytermgui`. A `Frame(parent)` wraps rendered lines with styled borders/corners, clips vertically using the parent scroll state, and `Frame.from_name(name)` returns a named preset class or raises `ValueError(f"No frame defined with name {name!r}.")`.

### Component: Automatic widget conversion

#### Function: `pytermgui.auto`

**Import Path**: `from pytermgui import auto`; also top-level `pytermgui.auto`. The same callable is installed as `Widget.from_data = staticmethod(auto)`.

```python
def auto(data: Any, **widget_args: Any) -> Widget | list[Splitter] | None: ...
```

Conversion rules:
- Existing `Widget`: apply each `widget_args` entry with `setattr` and return the same object.
- `str`: return `Label(data, **widget_args)`.
- `tuple`: return `Splitter(*data, **widget_args)`.
- `list`: use `data[0]` as the label/state and `data[1]` as the optional callback when present. A boolean label creates `Checkbox(callback, checked=label, **widget_args)`; a tuple label must have length exactly `2` or an `AssertionError` is raised, and creates `Toggle(label, callback, **widget_args)`; otherwise create `Button(label, callback, **widget_args)`.
- `dict`: recursively convert each key with `parent_align=HorizontalAlignment.LEFT` and each value with `parent_align=HorizontalAlignment.RIGHT`, then create `Splitter(left, right, **widget_args)` rows. One row is returned as a single `Splitter`; multiple rows are returned as `list[Splitter]`.
- Unsupported input returns `None`.

This contract enables shorthand composition such as strings, tuples, button lists, checkbox/toggle lists, and prompt dictionaries inside `Container`, `Splitter`, `Collapsible`, and related container subclasses.

## Pixel and color visualization widgets

PyTermGUI’s pixel visualization widgets render color-addressable matrices as terminal text and provide an xterm-256 color picker built from normal widget, color, and animation primitives.

### Component: Pixel matrix renderers

#### Class: `pytermgui.widgets.pixel_matrix.PixelMatrix`

**Import Paths:**
- Canonical: `from pytermgui.widgets.pixel_matrix import PixelMatrix`
- Public re-export: `from pytermgui import PixelMatrix`

**Signature:**
```python
class PixelMatrix(Widget):
    def __init__(self, width: int, height: int, default: str = "background", **attrs: Any) -> None: ...
    @classmethod
    def from_matrix(cls, matrix: list[list[str]]) -> PixelMatrix: ...
    def get_lines(self) -> list[str]: ...
    def build(self) -> list[str]: ...
    def __getitem__(self, indices: tuple[int, int]) -> str: ...
    def __setitem__(self, indices: tuple[int, int], value: str) -> None: ...
```

`pytermgui.widgets.pixel_matrix.PixelMatrix` is a `Widget` representing a grid of PyTermGUI-parsable color strings. Construction sets `rows = height`, `columns = width`, initializes the backing matrix with `default`, sets `selected_pixel = None`, and immediately calls `build()`, so `pytermgui.widgets.pixel_matrix.PixelMatrix.get_lines` is safe immediately after construction.

**Public state:**
- `rows: int`: matrix row count.
- `columns: int`: matrix column count.
- `selected_pixel: tuple[tuple[int, int], str] | None`: the currently hovered pixel as `((x, y), color)`, or `None` before hover.

**Behavior:**
- Matrix item access uses `(y, x)` order: `matrix[y, x]` reads or writes the cell at row `y`, column `x`.
- `__setitem__` only mutates the backing matrix. It does not rebuild `_lines`, update `width`, or update `height`; call `build()` before expecting rendered output to reflect changes.
- `from_matrix(matrix)` requires a non-empty nested list, constructs an instance with `width = max(len(row) for row in matrix)` and `height = len(matrix)`, then uses the provided nested list as the backing matrix and builds it. Rows are not normalized or padded by this method.
- `build()` renders each row into TIM-parsed terminal strings, stores the result on `_lines`, sets `static_width` to the maximum ANSI-stripped display length of the rendered lines, sets `height` to `len(lines)`, and returns that same `list[str]`.
- Non-empty cells other than `"background"` render as a background-color block occupying two terminal columns. Empty strings and `"background"` render as reset/default-background blank cells, also two terminal columns wide.
- Hover handling is provided through the normal widget mouse-dispatch hook. A hover event computes widget-relative coordinates, maps the horizontal cell with `xoffset // 2`, stores `selected_pixel` as `((x, y), color)`, and returns `True`. Normal containment checks are expected to happen before this hook is called.

#### Class: `pytermgui.widgets.pixel_matrix.DensePixelMatrix`

**Import Paths:**
- Canonical: `from pytermgui.widgets.pixel_matrix import DensePixelMatrix`
- Public re-export: `from pytermgui import DensePixelMatrix`

**Signature:**
```python
class DensePixelMatrix(PixelMatrix):
    def __init__(self, width: int, height: int, default: str = "", **attrs: Any) -> None: ...
    def handle_mouse(self, event: MouseEvent) -> bool: ...
    def build(self) -> list[str]: ...
```

`pytermgui.widgets.pixel_matrix.DensePixelMatrix` is a dense `PixelMatrix` variant that packs two matrix rows into one terminal row using Unicode half-block characters. It inherits the same constructor lifecycle: initialization creates the backing matrix, sets `selected_pixel = None`, and calls `build()` before returning.

**Method: `pytermgui.widgets.pixel_matrix.DensePixelMatrix.build`**
```python
def build(self) -> list[str]: ...
```

**Behavior:**
- Rows are consumed strictly in pairs: a top source row and the following bottom source row. An unpaired final row in an odd-height matrix produces no rendered output line.
- For each column, the top and bottom cells at that same column are combined into one terminal character:
  - both empty strings -> plain space;
  - non-empty top with empty bottom -> upper half block `▀` styled with the top color;
  - otherwise -> lower half block `▄`, using the top color as background when present and the bottom color as foreground.
- The method stores the rendered list on `_lines`, recomputes dimensions with the same `static_width`/`height` rule as `PixelMatrix.build()`, and returns the rendered list.
- Mouse interaction is disabled for this widget: `handle_mouse(...)` always returns `False`, and `selected_pixel` selection is not supported beyond the inherited initial `None` value.
- The constructor assigns an initial `width = width // 2` after the inherited initialization, but subsequent `build()` calls recompute display width from the rendered lines.

### Component: Interactive color picker

#### Class: `ColorPicker`

**Import Paths:**
- Canonical: `from pytermgui.widgets.color_picker import ColorPicker`
- Public re-export: `from pytermgui import ColorPicker`

**Signature:**
```python
class ColorPicker(Container):
    def __init__(self, show_output: bool = True, **attrs: Any) -> None: ...
    @property
    def selectables_length(self) -> int: ...
    def handle_mouse(self, event: MouseEvent) -> bool: ...
    def get_lines(self) -> list[str]: ...
```

`ColorPicker` is a `Container` widget for browsing the xterm-256 palette. It has a no-argument-compatible constructor (`show_output` defaults to `True`), is re-exported through the package widget namespace, and can be constructed by the serializer/file-loader as widget type `"ColorPicker"`.

**Behavior and state:**
- The class uses `SizePolicy.STATIC`, fixes `width` to `72`, and uses the empty box style.
- It always contains a color matrix child. When `show_output=True`, it also includes an output area below the matrix; when `False`, only the matrix is displayed.
- `show_output` is stored on the instance. The picker also maintains a `chosen` row/container of selected color buttons; external code can inspect that container like other widget containers.
- `selectables_length` returns `max(super().selectables_length, 1)`, keeping the picker selectable even before any chosen-color buttons exist.
- `get_lines()` updates the output preview only when output is enabled, a matrix pixel is selected, and the selected color string is non-empty. The preview includes the selected xterm value, styled sample text, and RGB/HEX values obtained through the shared color parser (`str_to_color`). Empty-color hovers leave the existing output unchanged and delegate to normal container rendering.
- `handle_mouse(event)` first delegates to normal container mouse handling. If that handles the event, it returns `True`. Otherwise, when output is disabled or the event is outside the matrix, it returns `False`. On a left click inside the matrix with no selected pixel yet, it returns `True`; with an empty selected color it returns `False`; with a non-empty selected color it adds a removable, styled button for that color to `chosen` and returns `True`.
- Chosen-color buttons appear and disappear using the shared animator-driven attribute animation mechanism; their exact helper class and palette-layout construction are internal details, not public APIs.

## Window manager and desktop-style UI

PyTermGUI’s desktop-style UI combines slot-based `Layout` placement, `Window` containers, and `WindowManager` lifecycle/event routing to run full-screen applications with focus, mouse movement/resizing, modal popups, toasts, and screenshot capture.

### Component: Slot-based layout assignment

#### Class: `pytermgui.window_manager.layouts.Layout`

**Import Path:** primary public form `import pytermgui as ptg; ptg.Layout`; also supported as `from pytermgui.window_manager.layouts import Layout` and `import pytermgui; pytermgui.window_manager.layouts.Layout`.

**Signature:**
```python
class Layout:
    def __init__(self, name: str = "Layout") -> None: ...
```

`pytermgui.window_manager.layouts.Layout` stores a public ordered `slots: list[Slot]`, including row-break markers, and `len(layout)` returns `len(layout.slots)`. Slot attribute lookup is by snake-cased slot name; e.g. a slot named `"Body right"` is available as `layout.body_right`. Missing slot attributes raise `AttributeError("Slot with name {attr!r} could not be found.")`.

**Property:**
```python
@property
def terminal(self) -> Terminal: ...
```
`pytermgui.window_manager.layouts.Layout.terminal` returns the current global terminal, so layout dimensions are recalculated against current terminal size.

**Methods:**
```python
def add_slot(
    self,
    name: str = "Slot",
    *,
    slot: Slot | None = None,
    width: Dimension | int | float | None = None,
    height: Dimension | int | float | None = None,
    index: int = -1,
) -> Slot: ...
```
`pytermgui.window_manager.layouts.Layout.add_slot` appends at `index=-1` and inserts otherwise. If `slot` is supplied, it is inserted directly and `width`/`height` are ignored. Otherwise `None` creates `Auto`, `int` creates a fixed/static dimension, `float` creates `Relative` bound to terminal width or height, and an existing `Dimension` is used as-is.

```python
def add_break(self, *, index: int = -1) -> None: ...
```
`pytermgui.window_manager.layouts.Layout.add_break` inserts the shared row-break marker. It is not a content slot, but it forces the next real slot onto a new row.

```python
def assign(self, widget: Widget, *, index: int = -1, apply: bool = True) -> None: ...
```
`pytermgui.window_manager.layouts.Layout.assign` filters out row breaks, then assigns `widget` to the indexed real slot. The default `index=-1` targets the last non-break slot. Positive out-of-range indexes are a no-op. With `apply=True`, the layout is immediately reapplied.

```python
def apply(self) -> None: ...
```
`pytermgui.window_manager.layouts.Layout.apply` builds rows from `slots`, splitting both at row breaks and when the remaining row width is exhausted. It distributes remaining row width among `Auto` widths and remaining terminal height among auto-height rows; any division remainder is added to the first auto dimension/row in that context. Application starts from `terminal.origin` for Y, resets each row’s X position to literal `1`, calls `pytermgui.window_manager.layouts.Slot.apply`, then advances by slot widths and row heights.

#### Dimension and slot types

The dimension helpers are available from `pytermgui.window_manager.layouts`; `Auto` is also accessible as `pytermgui.window_manager.layouts.Auto` after `import pytermgui`.

- `pytermgui.window_manager.layouts.Dimension` is the base dimension type. `pytermgui.window_manager.layouts.Dimension.value` is a readable/writable integer property, and `str(dimension)` / `repr(dimension)` use `{TypeName}(value={value})`.
- `pytermgui.window_manager.layouts.Relative` is constructed with `scale: float` and `bound: Callable[[], int]`. `pytermgui.window_manager.layouts.Relative.value` returns `int(bound() * scale)` on every read; assigning to `.value` raises `TypeError`. Its string form includes `Relative(value=..., scale=..., bound=...)`.
- `pytermgui.window_manager.layouts.Auto` has no required constructor arguments, starts as `Auto(value=0)`, and is overwritten by `Layout.apply`.
- Fixed integer dimensions use the same visible representation, e.g. an integer width of `10` appears as `Static(value=10)`.

`pytermgui.window_manager.layouts.Slot` is a named cell with `name: str`, `width: Dimension`, `height: Dimension`, and optional `content: Widget | None = None`.

```python
def apply(self, position: tuple[int, int]) -> None: ...
def detach_content(self) -> None: ...
```
`pytermgui.window_manager.layouts.Slot.apply` is a no-op when there is no content; otherwise it stores the content’s original `(width, height, pos)` once, then sets content width, height, and position from the slot. `pytermgui.window_manager.layouts.Slot.detach_content` restores that original state, clears `content` and restore data, and raises `AttributeError(f"No content to detach in {self!r}.")` if no content is attached.

### Component: Managed windows

#### Class: `pytermgui.window_manager.window.Window`

**Import Path:** primary public form `import pytermgui as ptg; ptg.Window`; also supported as `from pytermgui.window_manager.window import Window` and `import pytermgui; pytermgui.window_manager.window.Window`.

**Signature:**
```python
class Window(Container):
    def __init__(self, *widgets: Any, **attrs: Any) -> None: ...
```

`pytermgui.window_manager.window.Window` is a `Container` specialized for manager-controlled desktop windows. It defaults to `overflow = Overflow.HIDE` and `box="DOUBLE"` unless overridden.

**State and flags:** `title=""`, `has_focus=False`, `is_dirty=False`, `manager: WindowManager | None`, `is_static=False` (cannot be mouse-moved from the top border), `is_modal=False` (blocks windows behind it), `is_noblur=False` (keeps focused visual style when blurred), `is_noresize=False`, and `is_persistent=False` (forces `is_noblur=True` during initialization).

**Key APIs:**
```python
@property
def min_width(self) -> int | None: ...

@property
def rect(self) -> tuple[int, int, int, int]: ...
@rect.setter
def rect(self, new: tuple[int, int, int, int]) -> None: ...
```
`rect` is `(left, top, right, bottom)` with width `right - left` and height `bottom - top`. Setting it updates position and size as one operation, but ignores the whole update if the new width is below `min_width`.

```python
def contains(self, pos: tuple[int, int]) -> bool: ...
def clear_cache(self) -> None: ...
def close(self, animate: bool = True) -> None: ...
```
`contains` is true for `left <= x < right` and `top <= y < bottom`. `clear_cache` asks the manager to clear compositor cache when managed. `close` asserts `self.manager is not None`, then calls `self.manager.remove(self, animate=animate)`.

```python
def focus(self) -> None: ...
def blur(self) -> None: ...
@classmethod
def set_focus_styles(
    cls,
    *,
    focused: tuple[StyleValue, StyleValue],
    blurred: tuple[StyleValue, StyleValue],
) -> None: ...
```
`focus` sets `has_focus=True` and applies focused border/corner styles unless `is_noblur`. `blur` sets `has_focus=False`, clears selection, sends a synthetic release mouse event, and applies blurred styles unless `is_noblur`. `set_focus_styles` stores `(border_style, corner_style)` pairs for focused and blurred states.

```python
def set_title(self, title: str, position: int = 0, pad: bool = True) -> Window: ...
def center(self, where: CenteringPolicy | None = None, store: bool = True) -> Window: ...
```
`set_title` removes the old title from the selected corner segment, optionally pads the new title with spaces, appends it for even `position` values and prepends it for odd values, then returns `self`. `center` delegates to normal widget centering and returns `self`.

### Component: Window manager lifecycle and event routing

#### Class: `WindowManager`

**Import Path:** primary public form `import pytermgui as ptg; ptg.WindowManager`; also supported as `from pytermgui.window_manager import WindowManager` and `from pytermgui.window_manager.manager import WindowManager`.

**Signature:**
```python
class WindowManager(Widget):
    def __init__(
        self,
        *,
        layout_type: Type[Layout] = Layout,
        framerate: int = 60,
        autorun: bool | None = None,
    ) -> None: ...
```

A manager owns `_windows: list[Window]` in z-order, `focused: Window | None`, `layout`, `compositor`, `mouse_translator`, `restrict_within_bounds=True`, and `focusing_actions = (MouseAction.LEFT_CLICK, MouseAction.RIGHT_CLICK)`. Construction subscribes `on_resize` to terminal resize events and creates `layout_type()` plus a compositor at the requested framerate.

**Context manager and loop:** `__enter__` returns `self`. On normal `__exit__`, if `autorun` is true and the manager has not already installed a mouse translator, `run()` is called; on exception, `stop()` is called and the exception is re-raised. `run(mouse_events: list[str] | None = None) -> None` enters the alternate buffer, enables decimal-xterm mouse reporting for `mouse_events` or `['press_hold', 'hover']`, starts the compositor, and reads input until stopped or Ctrl-C. `stop() -> None` stops the compositor and marks the manager not running.

**Window collection:**
```python
def add(self, window: Window, assign: str | bool = True, animate: bool = True) -> WindowManager: ...
def remove(self, window: Window, autostop: bool = True, animate: bool = True) -> WindowManager: ...
def focus(self, window: Window | None) -> None: ...
def focus_next(self, step: int = 1) -> Window | None: ...
```
`add` inserts the window at the front of `_windows`, sets `window.manager`, optionally assigns it to a named layout slot (`assign` as `str`), the next slot (`True`), or no slot (`False`), reapplies layout, focuses it, and optionally schedules a height animation. `remove` optionally animates height to zero; completion removes the window, stops the manager when `autostop` and no windows remain, otherwise focuses the first remaining window. `focus` blurs the previous focused window, stores the new one, and calls `window.focus()`. `focus_next` cycles through managed windows by `step` and returns the newly focused window.

**Input and resize:**
```python
def handle_key(self, key: str) -> bool: ...
def process_mouse(self, key: str) -> None: ...
def on_resize(self, size: tuple[int, int]) -> None: ...
```
`handle_key` first runs manager bindings, then the focused window’s bindings, then the focused window’s own key handler, returning whether anything handled the key. `process_mouse` translates raw input, routes events to windows in z-order using `Window.contains`, focuses on configured click actions, supports top-border moving and border resizing unless disabled by window flags, releases sticky mouse targets when leaving windows, and stops routing behind a modal window. `on_resize` clamps managed windows inside the new terminal size, reapplies layout, and forces a compositor redraw.

**High-level workflows:**
```python
def alert(self, *items: Any, center: bool = True, **attributes: Any) -> Window: ...
def toast(
    self,
    *items: Any,
    offset: int = 0,
    duration: int = 300,
    delay: int = 1000,
    **attributes: Any,
) -> Window: ...
def screenshot(self, title: str, filename: str = "screenshot.svg") -> None: ...
```
`alert` creates a modal `Window` from the supplied items/attributes, centers it by default, adds it without layout assignment, and returns it. `toast` creates a no-blur temporary window, bottom-aligns it using `offset`, animates show/delay/hide over `duration`/`delay`, removes it afterward, and returns it. `screenshot` delegates to the compositor capture path and writes an SVG file using the provided `title` and `filename`.

## Animations and animated UI state

PyTermGUI’s animation layer schedules time-based progress values, interpolates object attributes, and exposes a shared animator used by UI code for transitions such as window movement, toast timing, and widget effects.

### Component: Public imports and shared exports

The animations module is publicly available as `pytermgui.animations` after `import pytermgui as ptg`. Supported animation imports include:

- `from pytermgui.animations import Animation, Direction, FloatAnimation, AttrAnimation, Animator, animator, is_animated`
- `from pytermgui.animations import _remove_flag` for the public-but-internal-looking flag remover
- `import pytermgui as ptg; ptg.animator`, `ptg.is_animated(...)`, `ptg.Animator`, `ptg.FloatAnimation`, and `ptg.AttrAnimation`
- `import pytermgui as ptg; ptg.animations.Animation`, `ptg.animations._remove_flag`, and `ptg.animations.is_animated`

`pytermgui.animations.Direction` is an enum used by animation constructors. Its required values are `Direction.FORWARD = 1` and `Direction.BACKWARD = -1`; helper methods may also accept the integer values `1` and `-1` and coerce them to `Direction`.

### Component: Core animation types

#### Class: `pytermgui.animations.Animation`

**Import Path:** `from pytermgui.animations import Animation`; also accessible as `import pytermgui as ptg; ptg.animations.Animation`

Base dataclass for normalized time progress.

**Signature:**
```python
class Animation:
    def __init__(
        self,
        duration: int,
        direction: Direction,
        loop: bool,
        on_step: Callable[[Animation], bool] | None,
        on_finish: Callable[[Animation], None] | None,
        state: float,
        _remaining: float,
    ) -> None: ...
```

**Notes (Logic & Behavior):**
- `duration` is measured in milliseconds. `elapsed` values passed to `step` are measured in seconds.
- Although direct construction accepts `state` and `_remaining`, initialization sets `state` to `0.0` for `Direction.FORWARD` and `1.0` for `Direction.BACKWARD`, and sets `_remaining` to `duration`.
- `pause(setting: bool = True) -> None` toggles paused state progression. `resume() -> None` is equivalent to `pause(False)`.
- `pytermgui.animations.Animation.step(elapsed: float) -> bool` updates normalized `state` unless paused, then calls `on_step(self)` when provided. It returns `True` if the time state has completed or the callback returns `True`.
- Completion is determined by the updated normalized state leaving the active interval `0.0 <= state < 1.0`. For non-looping animations this finishes the animation; for looping animations `_remaining` is reset to the full `duration`, `direction` flips between `FORWARD` and `BACKWARD`, and the animation remains active.
- `pytermgui.animations.Animation.finish() -> None` calls `on_finish(self)` if an `on_finish` callback is present.

#### Class: `pytermgui.animations.FloatAnimation`

**Import Path:** `from pytermgui.animations import FloatAnimation`; also exported as `import pytermgui as ptg; ptg.FloatAnimation`

A thin `Animation` subclass for a floating progress value from one end of the normalized range to the other. It adds no extra stepping behavior.

**Signature:**
```python
class FloatAnimation(Animation):
    def __init__(
        self,
        duration: int,
        direction: Direction = Direction.FORWARD,
        loop: bool = False,
        on_step: Callable[[Animation], bool] | None = None,
        on_finish: Callable[[Animation], None] | None = None,
    ) -> None: ...
```

`state` and `_remaining` are initialized internally as in `Animation` and are not constructor parameters for `FloatAnimation`.

#### Class: `pytermgui.animations.AttrAnimation`

**Import Path:** `from pytermgui.animations import AttrAnimation`; also exported as `import pytermgui as ptg; ptg.AttrAnimation`

Interpolates a numeric attribute on an object and marks that attribute as animated while the animation is active.

**Signature:**
```python
class AttrAnimation(Animation):
    def __init__(
        self,
        duration: int,
        direction: Direction = Direction.FORWARD,
        loop: bool = False,
        on_step: Callable[[Animation], bool] | None = None,
        on_finish: Callable[[Animation], None] | None = None,
        target: object = None,
        attr: str = "",
        value_type: type = int,
        end: int | float = 0,
        start: int | float | None = None,
    ) -> None: ...
```

**Notes (Logic & Behavior):**
- If `start is None`, construction reads the initial value from `getattr(target, attr)`.
- If `end < start`, the endpoints are normalized by swapping them and forcing `direction = Direction.BACKWARD`; otherwise the supplied `direction` is preserved.
- Construction records the animated attribute in the target’s `__ptg_animated__` list. The observable check for this is `pytermgui.animations.is_animated`.
- `value_type` defaults to `int`, so interpolated values are cast before assignment.
- `pytermgui.animations.AttrAnimation.step(elapsed: float) -> bool` updates normalized state, assigns `target.attr` to `start + delta * state` cast through `value_type`, then invokes `on_step(self)` if present. It returns `True` when either the time state completed or the callback requested completion.
- `pytermgui.animations.AttrAnimation.finish() -> None` removes the animated flag via `pytermgui.animations._remove_flag` and then performs the base `Animation.finish()` callback behavior. Any `ValueError` raised by flag removal propagates.

### Component: Animation scheduling

#### Class: `pytermgui.animations.Animator`

**Import Path:** `from pytermgui.animations import Animator`; the shared singleton is `from pytermgui.animations import animator` or `import pytermgui as ptg; ptg.animator`

Tracks active `Animation` instances in a list and steps them as a group.

**Signature:**
```python
class Animator:
    def __init__(self) -> None: ...
```

On construction, `self._animations` is an empty `list[Animation]`. Membership testing with `animation in animator` checks this list.

**Methods:**

- `pytermgui.animations.Animator.is_active -> bool`: property returning `True` when at least one animation is tracked.
- `pytermgui.animations.Animator.schedule(animation: Animation) -> None`: appends an existing animation without stepping it immediately.
- `pytermgui.animations.Animator.step(elapsed: float) -> None`: iterates over a copy of the active list. For each animation whose `step(elapsed)` returns `True`, the animator removes it from `_animations` and then calls `animation.finish()`.
- `pytermgui.animations.Animator.animate_attr(**animation_args: Any) -> AttrAnimation`: coerces `animation_args["direction"]` through `Direction(...)` when supplied, constructs an `AttrAnimation`, schedules it, and returns it.
- `pytermgui.animations.Animator.animate_float(**animation_args: Any) -> FloatAnimation`: applies the same optional direction coercion, constructs a `FloatAnimation`, schedules it, and returns it.

The module-level `pytermgui.animations.animator` / `ptg.animator` is the shared `pytermgui.animations.Animator` instance. Window-manager frame rendering advances this shared animator once per frame by calling `animator.step(elapsed)`.

### Component: Animated-attribute markers

#### Function: `pytermgui.animations.is_animated`

**Import Path:** `from pytermgui.animations import is_animated`; also `import pytermgui as ptg; ptg.is_animated(...)` and `ptg.animations.is_animated(...)`

**Signature:**
```python
def is_animated(target: object, attribute: str) -> bool: ...
```

Returns `False` if `target` has no `__ptg_animated__` marker list. Otherwise returns whether `attribute` is present in that list.

#### Function: `pytermgui.animations._remove_flag`

**Import Path:** `from pytermgui.animations import _remove_flag`; also accessible as `import pytermgui as ptg; ptg.animations._remove_flag(...)`

**Signature:**
```python
def _remove_flag(target: object, attribute: str) -> None: ...
```

Removes one occurrence of `attribute` from `target.__ptg_animated__`. If the list becomes empty, the `__ptg_animated__` attribute is deleted from the target’s instance dictionary.

**Raises:**
- `ValueError(f"Object {target!r} seems to not be animated.")` when the target has no `__ptg_animated__` list.
- If the marker list exists but does not contain `attribute`, the normal `list.remove` `ValueError` propagates unchanged.

### Component: Cross-module usage

Higher-level UI code should not implement a separate timing loop for these primitives. Window manager transitions, toast lifecycles, and color-picker/widget effects use `pytermgui.animations.Animator.animate_attr`, `pytermgui.animations.Animator.animate_float`, `pytermgui.animations.Animator.schedule`, `pytermgui.animations.AttrAnimation.step`, and `pytermgui.animations.Animation.step` through the shared animator so animated UI state is advanced consistently across the library.

## Inline prompts and terminal context managers

PyTermGUI supports lightweight inline widget interaction in the current terminal buffer, plus convenience context managers that temporarily adjust terminal state for positioned output, alternate-screen sessions, mouse reporting, and bounded input waits. These APIs operate on the same ANSI/helper and global-terminal layers documented elsewhere, but avoid the full `WindowManager` lifecycle.

### Component: Inline widget prompts

**Import Path:** `from pytermgui.widgets.inline import inline`; also available as `pytermgui.inline(...)` through the package widget exports.

#### Function: `pytermgui.widgets.inline.inline`

**Signature:**
```python
def inline(
    widget: T,
    *,
    exit_on: list[str] | None = None,
    width: int | None = None,
) -> T: ...
```

**Parameters:**
- `widget`: a `Widget` instance to run inline. The exact same object is returned.
- `exit_on`: key strings that terminate the prompt. If `None`, defaults to `[keys.CTRL_C, keys.ENTER]`.
- `width`: optional width override assigned to `widget.width` before the first render.

**Behavior:**
- Uses the current global terminal from `get_terminal()` for clearing/flushing, disables echo, and hides the cursor before rendering.
- If `report_cursor()` returns a position, assigns it to `widget.pos`.
- Performs one initial draw before reading input. Normal widget lines are emitted with built-in `print(line)` for each line from `widget.get_lines()`; deferred positioned output is handled by iterating `widget.positioned_line_buffer` as `(pos, line)` pairs, printing each with `print_to(pos, line)`, then replacing `widget.positioned_line_buffer` with a new empty list.
- Runs mouse reporting with `mouse_handler(["press_hold", "hover"], "decimal_xterm")` and reads input with `getch(interrupts=False)`.
- For each non-exit key, calls `widget.handle_key(key)` first. If the key is not handled, passes it to the mouse translator; a translator result of `None` is ignored, and otherwise each non-`None` mouse event in the returned list is passed to `widget.handle_mouse(event)`.
- After each processed non-exit interaction, clears then redraws the widget. Clearing uses `widget.height` to decide how many occupied lines to clear, writes newlines through the current terminal, restores the cursor, and calls `terminal.flush()`. A stale or incorrect `widget.height` therefore affects cleanup.
- On normal loop exit, clears once more, restores echo and cursor visibility, and returns `widget`.

**Cleanup note:** Unlike the context managers below, inline prompt restoration is only a normal-completion guarantee; exceptions raised during prompt execution can leave echo/cursor state unrestored.

### Component: Terminal state context managers

**Import Path:** `from pytermgui.context_managers import cursor_at, alt_buffer, mouse_handler, timeout`

Package-root re-exports are available for `pytermgui.cursor_at`, `pytermgui.alt_buffer`, and `pytermgui.mouse_handler`. `timeout` is re-exported by `pytermgui.context_managers`, but is not a package-root export in the inspected public surface.

#### Function: `pytermgui.context_managers.cursor_at`

**Signature:**
```python
def cursor_at(pos: tuple[int, int]) -> Generator[Callable[..., None], None, None]: ...
```

Yields a printer callable starting at `(columns, rows)`. Entering saves the cursor, and exiting restores it even if the body raises. Each call to the yielded printer forwards arguments to `print_to(...)` at the current row and then increments the row offset by one, so repeated calls print on successive lines.

#### Function: `pytermgui.context_managers.alt_buffer`

**Signature:**
```python
def alt_buffer(echo: bool = False, cursor: bool = True) -> Generator[None, None, None]: ...
```

Switches to the terminal alternate screen buffer for the context and always attempts to unset it on exit. It uses the current global terminal for the `is_interactive()` capability check.

- Entry always enables the alternate buffer.
- When `echo` is false, echo suppression/restoration is attempted only on POSIX and only when `get_terminal().is_interactive()` is false.
- When `cursor` is false, the cursor is hidden on entry and shown on exit.
- Cleanup is exception-safe. On exit, echo/cursor restoration paths also issue `cursor_up()` after restoring that state.

#### Function: `pytermgui.context_managers.mouse_handler`

**Signature:**
```python
def mouse_handler(
    events: list[str],
    method: str = "decimal_xterm",
) -> Generator[MouseTranslator, None, None]: ...
```

Enables mouse reporting modes for the supplied event names and yields a translator callable. Supported event names are those accepted by `report_mouse`, including `"press"`, `"highlight"`, `"press_hold"`, and `"hover"`; common methods include `"decimal_xterm"` and `"decimal_urxvt"`.

The yielded translator has the schema `translator(code: str) -> list[MouseEvent | None] | None`: malformed/non-mouse input may return `None`, while recognized mouse input returns a list that may contain `MouseEvent` objects and `None` placeholders for unmapped actions. Unsupported event or method names propagate `NotImplementedError` from the underlying mouse-reporting helpers. Context cleanup is exception-safe; the observable current behavior is that the stop-reporting call is made for the last event name that was enabled.

### Component: Input timeout helpers

**Import Path:** `from pytermgui.input import timeout, getch_timeout`

`timeout` is also importable as `from pytermgui.context_managers import timeout` because that module re-exports it for convenience.

#### Function: `pytermgui.input.timeout`

**Signature:**
```python
def timeout(duration: float) -> Generator[None, None, None]: ...
```

Signal-based context manager for bounding an operation on non-Windows platforms. It installs a `SIGALRM` handler that raises `TimeoutException("The action has timed out.")`, starts `ITIMER_REAL` for `duration`, and always cancels the alarm on exit. If the timeout fires, the body is interrupted, but the `TimeoutException` is suppressed by the context manager, so execution resumes after the `with` block rather than propagating the exception.

#### Function: `pytermgui.input.getch_timeout`

**Signature:**
```python
def getch_timeout(
    duration: float,
    default: str = "",
    printable: bool = False,
    interrupts: bool = True,
) -> Any: ...
```

Calls `getch` with a timeout on non-Windows systems. If input arrives before `duration`, returns `getch(printable=printable, interrupts=interrupts)`. If the timeout expires, `timeout(...)` suppresses the timeout exception and control falls through to `return default`. On Windows, no signal timeout is attempted; the function ignores `duration`, `default`, `printable`, and `interrupts` for timeout purposes and simply returns `getch()`.

## Serialization and file-based UI loading

PyTermGUI can persist widget objects as JSON-friendly dictionaries and can build widget namespaces from JSON or YAML UI definitions. The object-level API is `Serializer`; the file-level API is `FileLoader` with `JsonLoader` and `YamlLoader`, which understand top-level `config`, `markup`, `boxes`, and `widgets` sections.

### Component: Widget serialization and reconstruction

**Import Paths:**
- Canonical module form: `from pytermgui.serialization import Serializer, serializer`
- Package re-export: `from pytermgui import Serializer, serializer`

#### Class: `Serializer`

```python
class Serializer:
    def __init__(self) -> None: ...
    @staticmethod
    def dump_to_dict(obj: Widget) -> dict[str, Any]: ...
    def register_box(self, name: str, box: widgets.boxes.Box) -> None: ...
    def register(self, cls: Type[Widget]) -> None: ...
    def bind(self, name: str, method: Callable[..., Any]) -> None: ...
    def from_dict(self, data: dict[str, Any], widget_type: str | None = None) -> Widget: ...
    def from_file(self, file: IO[str]) -> Widget: ...
    def to_file(self, obj: Widget, file: IO[str], **json_args: dict[str, Any]) -> None: ...
```

A new serializer builds `known_widgets` by scanning the public `pytermgui.widgets` module for values that are classes and subclasses of `Widget`, then also registers `Window`. It initializes `known_boxes` from the built-in boxes module and starts with an empty `bound_methods` mapping. The module-level `serializer` is a ready-to-use shared instance.

**Method behavior:**
- `dump_to_dict(obj)` returns `obj.serialize()`. Widget serialization includes a `type` field and stores styled values/chars as TIM markup strings compatible with the markup layer.
- `register_box(name, box)` adds a box object to `known_boxes`.
- `register(cls)` registers a custom widget class under `cls.__name__`; if `cls` is not a type, it raises `TypeError("Registered object must be a type.")`.
- `bind(name, method)` registers callback names for serialized string values of the exact form `"method:<name>"`.
- `from_file(file)` reads JSON from a text file object with `json.load` and delegates to `from_dict`.
- `to_file(obj, file, **json_args)` writes `dump_to_dict(obj)` through `json.dump`; unless provided, `separators` defaults to `(\",\", \":\")`.

**`from_dict` loading contract:**
- The input mapping is mutated while loading: if `widget_type` is supplied, `data["type"]` is set to it, and after resolving the class the `type` key is deleted.
- If no type is available, it raises `ValueError("Object with type None could not be loaded.")`.
- If the type name is unknown, it raises `ValueError(f'Object of type "{obj_class_name}" is not known!' + f" Register it with `serializer.register({obj_class_name})`.")`.
- The target widget is constructed with no arguments, then fields are assigned.
- Any string field beginning with `method:` is replaced by the previously bound callable. An unbound name raises `KeyError(f'Reference to unbound method: "{name}".')`.
- A `chars` field must be a mapping. Each scalar string char is parsed through TIM; each list of strings is parsed item-by-item and remains a list. The resulting mapping replaces `obj.chars`.
- A `styles` field is a mapping of style names to style values/markup strings. Values are assigned directly as `obj.styles[name] = markup_str`; they are not TIM-parsed eagerly by the serializer.
- Any key whose name starts with `widgets` is treated as a child-widget section. Its value is a list of one-entry dictionaries such as `[ {"Label": {"value": "Hi"}}, {"Button": {}} ]`; each dictionary key is used as the child widget type override, the child is loaded recursively, and the result is appended with `obj += child`.
- Other keys are assigned with `setattr(obj, key, value)`.

### Component: File loaders and returned namespaces

**Import Paths:**
- Canonical module form: `from pytermgui.file_loaders import WidgetNamespace, FileLoader, JsonLoader, YamlLoader`
- Package re-export: `from pytermgui import FileLoader, JsonLoader, YamlLoader`

#### Dataclass: `WidgetNamespace`

```python
@dataclass
class WidgetNamespace:
    config: dict[Type[widgets_m.Widget], dict[str, Any]]
    widgets: dict[str, widgets_m.Widget]
    boxes: dict[str, widgets_m.boxes.Box] = field(default_factory=dict)
```

`FileLoader.load*` returns a `WidgetNamespace`. `widgets` contains top-level named widget definitions, and attribute access resolves widget names first, so `namespace.MainWindow` returns `namespace.widgets["MainWindow"]`. If an attribute is neither a widget name nor a dataclass attribute, the current behavior raises `KeyError` from the internal attribute dictionary rather than normal `AttributeError`.

Config entries are applied at namespace creation time. Each `config` key must name a known widget class or `KeyError(f"Unknown widget type {name}.")` is raised. For each class, the namespace starts from that class’s existing `styles` manager and a copy of its `chars`, merges provided `styles`/`chars` entries into those definitions, sets any other config category directly on the widget class, and then applies style/char entries through the class-level `set_style` / `set_char` behavior. Applying namespace config to an individual widget also uses class-level style/char setters for `type(widget)`; if that exact type has no config, it returns without inspecting children. If the widget has `_widgets`, only its direct children are considered.

#### Class: `FileLoader`

```python
class FileLoader(ABC):
    def __init__(self, serializer: Serializer | None = None) -> None: ...
    def __enter__(self) -> FileLoader: ...
    def __exit__(self, _: Any, exception: Exception, __: Any) -> bool: ...
    def parse(self, data: str) -> dict[Any, Any]: ...
    def register(self, cls: Type[widgets_m.Widget]) -> None: ...
    def bind(self, name: str, method: Callable[..., Any]) -> None: ...
    def load_str(self, data: str) -> WidgetNamespace: ...
    def load(self, data: str | IO) -> WidgetNamespace: ...
```

`FileLoader` owns a `Serializer`; if no serializer is passed, it creates a fresh one. It is a context manager: `__enter__` returns `self`; `__exit__` re-raises the provided exception object when one is present and otherwise returns falsey/`None`, so exceptions are not suppressed. `register` and `bind` forward to the owned serializer.

`load(data)` treats every `str` as already-loaded file contents, not as a filesystem path. Non-string inputs are read with `.read()` and passed to `load_str`.

`load_str(data)` parses text with `parse` and processes sections in this observable order:
1. `config`: builds a `WidgetNamespace` and immediately applies class-level config.
2. `markup`: registers aliases with `tim.alias(key, value)`.
3. `boxes`: constructs `Box(inner)` values and registers them on the serializer. The returned namespace’s `boxes` mapping is not populated by this step, so the loader’s later namespace-based top-level box replacement does not apply file-defined boxes through `namespace.boxes`.
4. `widgets`: each top-level key becomes the namespace name. The widget type is `inner.get("type") or name`, and construction delegates to `serializer.from_dict(inner, widget_type=widget_type)`.

Only `AttributeError` raised during top-level widget construction is wrapped as `ValueError(f'Could not load "{name}" from data:\n{json.dumps(inner, indent=2)}')`; other exceptions propagate normally.

#### Format-specific loaders

```python
class JsonLoader(FileLoader):
    def parse(self, data: str) -> dict[Any, Any]: ...
```

`JsonLoader.parse` returns `json.loads(data)` and otherwise inherits `FileLoader` behavior.

```python
class YamlLoader(FileLoader):
    def __init__(self, serializer: Serializer | None = None) -> None: ...
    def parse(self, data: str) -> dict[Any, Any]: ...
```

`YamlLoader` requires PyYAML. If YAML support is unavailable, construction raises `RuntimeError("YAML implementation module not found. Please install `PyYAML` to use `YamlLoader`.")`. Its current constructor accepts `serializer` for signature compatibility but does not forward it to `FileLoader`; it always initializes with a fresh serializer after the YAML availability check. `parse` returns `yaml.safe_load(data)`.

### Component: File definition schema

Supported top-level sections are optional `config`, `markup`, `boxes`, and `widgets`. Widget entries are mappings of attributes accepted by `Serializer.from_dict`; nested child sections may be named `widgets`, `widgets__detail`, `widgets__condition`, or any other key starting with `widgets`, as long as their value is the one-entry-dict list schema described above. Callback fields can refer to bound methods with `method:name`. Style values are stored and loaded as markup strings, while char values are TIM-parsed during object reconstruction.

## Inspection and pretty-print tooling

PyTermGUI’s inspection tooling formats developer-facing Python values for terminal display: custom `__fancy_repr__` objects, highlighted object previews, and REPL/IPython display hooks all share the same prettification path.

### Component: Fancy repr protocol

#### Function: `pytermgui.fancy_repr.build_fancy_repr`

**Import Path:** `from pytermgui.fancy_repr import build_fancy_repr`

**Signature:**
```python
def build_fancy_repr(obj: SupportsFancyRepr) -> str: ...
```

**Behavior:**
`pytermgui.fancy_repr.build_fancy_repr` consumes `obj.__fancy_repr__()` and concatenates the yielded segments into one markup string. A yielded `str` is treated as Python-highlighted text. A yielded mapping is expected to contain both `"text"` and `"highlight"`; `"text"` must be a `str`, otherwise an `AssertionError` is raised. Missing mapping keys are not ignored and surface as normal key lookup errors. If `"highlight"` is truthy, the text is passed through Python syntax highlighting; otherwise it is appended unchanged.

The same module also exposes the supporting protocol names `FancyYield`, `SupportsFancyRepr`, and `supports_fancy_repr`; `prettify` uses this protocol when rendering non-type objects with `__fancy_repr__`.

### Component: General object prettification

#### Function: `pytermgui.prettifiers.prettify`

**Import Path:** `from pytermgui.prettifiers import prettify` (also re-exported by `pytermgui`)

**Signature:**
```python
def prettify(
    target: Any,
    indent: int = 2,
    force_markup: bool = False,
    expand_all: bool = False,
    parse: bool = True,
) -> str: ...
```

**Behavior:**
`pytermgui.prettifiers.prettify` returns a styled string for arbitrary Python objects.

- String handling happens first. If `RE_MARKUP.match(target)` succeeds, it attempts TIM highlighting; when successful, `parse=True` returns the parsed highlighted string wrapped in literal double quotes, while `parse=False` returns raw highlighted markup plus `[/]`. If TIM highlighting/parsing raises `MarkupSyntaxError`, handling falls back to plain string behavior. If `RE_ANSI.match(target)` succeeds, the original string is returned with a trailing `"\x1b[0m"`. Other strings are converted with `repr(target)` before Python highlighting.
- Container types are `list`, `dict`, `set`, `tuple`, `collections.UserDict`, and `collections.UserList`. If `len(target) < 2` and `expand_all` is false, `indent` is forced to `0`. Opening and closing delimiters are taken from `str(target)[0]` and `str(target)[-1]`. The indentation prefix is `"\n" + " " * indent` when `indent > 0`, otherwise `""`. Items after the first are preceded by `", "`.
- Dict-like containers iterate `items()`, render keys as `highlight_python(f"{key!r}: ")`, and render each value recursively with `parse=False`. Non-dict containers render each member recursively with `parse=False`. Multi-line recursive output is indented line by line.
- After a container body, a final newline is added before the closing delimiter only when `indent > 0`. For containers, `force_markup=True` returns the raw markup buffer; otherwise the buffer is always returned as `tim.parse(buff)`, independent of the top-level `parse` argument.
- For non-container, non-string objects, objects satisfying the fancy repr protocol are rendered with `pytermgui.fancy_repr.build_fancy_repr`; all others use Python highlighting of `str(target)`. In this branch only, `parse=False` returns raw markup and `parse=True` returns `tim.parse(buff)`.

### Component: REPL and IPython pretty-print integration

The `pretty` submodule is importable both as `from pytermgui import pretty` and via direct function imports from `pytermgui.pretty`. The tested/public access pattern is module access, e.g. `pretty.pprint(...)` and `pretty.install(...)`.

#### Function: `pytermgui.pretty.pprint`

**Import Paths:** primary `from pytermgui import pretty` then `pretty.pprint`; also `from pytermgui.pretty import pprint`

**Signature:**
```python
def pprint(
    *items: Any,
    indent: int = 2,
    expand_all: bool = False,
    force_markup: bool = False,
    parse: bool = True,
    **print_args: Any,
) -> None: ...
```

**Behavior:**
Prettifies each item with `pytermgui.prettifiers.prettify`, preserving the `indent`, `expand_all`, `force_markup`, and `parse` options, collects the resulting strings, and forwards them together in one `get_terminal().print(*pretty_items, **print_args)` call. If `sep` is absent from `print_args`, it is set to the exact string `", \n"`; other print keyword arguments pass through unchanged. Returns `None`. The module-level convenience alias `pytermgui.pretty.print` is the same callable as `pprint`.

#### Function: `pytermgui.pretty.install`

**Import Paths:** primary `from pytermgui import pretty` then `pretty.install`; also `from pytermgui.pretty import install`

**Signature:**
```python
def install(indent: int = 2, force_markup: bool = False, expand_all: bool = False) -> None: ...
```

**Behavior:**
Installs PyTermGUI pretty-printing as the interactive display hook and sets `get_terminal().displayhook_installed = True`. Importing `pytermgui.pretty` calls `install()` once as a module side effect.

Outside IPython, `install` assigns `sys.displayhook` to a hook that ignores `None`, calls `pprint(value, force_markup=force_markup, indent=indent, expand_all=expand_all)`, and stores the value in `builtins._`. Inside IPython, it installs a `PTGFormatter` for the `"text/plain"` formatter; that formatter prints a leading blank line, pretty-prints the value with the stored options, and updates `builtins._`.

Welcome output is controlled by the module-level `NO_WELCOME`, computed at import time from `PTG_SILENCE_PRETTY` or a non-interactive terminal. When not suppressed, installation emits, with terminal recording disabled, a blank line, `Successfully set up prettification!`, `> All function returns will now be pretty-printed,`, another blank line, a pretty-printed markup example for `[245 italic]Including [/italic 210]Markup!`, and a final blank line.

### Component: Inspector integration

The inspector preview workflow uses `pytermgui.prettifiers.prettify` for displayed object values. Raw markup previews request `parse=False`, and the inspector relies on the terminal’s `displayhook_installed` flag set by `pytermgui.pretty.install` to distinguish environments where pretty display hooks are active.

## Terminal export and CLI utilities

PyTermGUI’s export path records terminal writes as ANSI-bearing text, then renders that captured content as plain text, HTML, or SVG. The command-line entrypoint uses the same recorder for non-interactive utilities, while interactive CLI apps run through the window-manager UI and return before export-file handling.

### Component: Recorded terminal export

**Import Path:** `from pytermgui.term import Recorder`

#### Class: `pytermgui.term.Recorder`

```python
class Recorder:
    def __init__(self) -> None: ...
```

`pytermgui.term.Recorder` stores captured writes in `recording: list[tuple[str, float]]`. Each tuple is `(data, timestamp)`, where `data` is the exact string written and `timestamp` is seconds elapsed since recorder creation. The exported content is the raw concatenation of all recorded `data` values, with no separators, timestamp data, or newline normalization.

`Terminal.record()` is the normal creator: it yields a fresh `Recorder`, rejects nested recording with `RuntimeError(f"{self!r} is already recording.")`, and clears the active recorder in a `finally` block when the context exits.

**Methods:**

```python
def write(self, data: str) -> None: ...
def export_text(self) -> str: ...
def export_html(self, prefix: str | None = None, inline_styles: bool = False) -> str: ...
def export_svg(
    self,
    prefix: str | None = None,
    inline_styles: bool = False,
    title: str = "PyTermGUI",
    chrome: bool = True,
) -> str: ...
def save_plain(self, filename: str) -> None: ...
def save_html(
    self,
    filename: str | None = None,
    prefix: str | None = None,
    inline_styles: bool = False,
) -> None: ...
def save_svg(
    self,
    filename: str | None = None,
    prefix: str | None = None,
    chrome: bool = True,
    inline_styles: bool = False,
    title: str = "PyTermGUI",
) -> None: ...
```

- `pytermgui.term.Recorder.write` appends one `(data, elapsed_seconds)` entry and returns `None`.
- `export_text()` returns the concatenated content with ANSI sequences stripped.
- `pytermgui.term.Recorder.export_html` returns the same result as exporting the concatenated content through `pytermgui.exporters.to_html(..., prefix=prefix, inline_styles=inline_styles)`.
- `pytermgui.term.Recorder.export_svg` returns the same result as exporting the concatenated content through `pytermgui.exporters.to_svg(..., prefix=prefix, inline_styles=inline_styles, title=title, chrome=chrome)`.
- `save_plain(filename)` writes `export_text()` as UTF-8 text to exactly `filename`.
- `save_html(filename, ...)` appends `.html` when a supplied filename does not already end with `.html`, then writes UTF-8 HTML. With `filename=None`, the current implementation attempts to generate a timestamped `PTG_...html` name but raises `ValueError` before writing because the timestamp format is applied to a float.
- `save_svg(filename, ...)` appends `.svg` when needed, writes UTF-8 SVG, and with `filename=None` generates a name like `PTG_YYYY-MM-DD_HH:MM:SS.svg`.

### Component: HTML and SVG exporters

**Import Path:** `from pytermgui.exporters import to_html, to_svg`

#### Function: `pytermgui.exporters.to_html`

```python
def to_html(
    obj: Widget | StyledText | str,
    prefix: str | None = None,
    inline_styles: bool = False,
    include_background: bool = True,
    vertical_offset: float = 0.0,
    horizontal_offset: float = 0.0,
    formatter: str = HTML_FORMAT,
    joiner: str = "\n",
) -> str: ...
```

`pytermgui.exporters.to_html` converts terminal-styled content into an HTML document string. Coercion rules are: `Widget` input uses `obj.get_lines()`; `str` input uses `obj.splitlines()`; other supported text objects, including `StyledText`, are converted with `str(obj).splitlines()`. ANSI/TIM-derived style groups become HTML spans; hyperlinks are emitted as anchors; cursor-position tokens create absolutely positioned blocks adjusted by `vertical_offset` and `horizontal_offset`.

When `inline_styles=False`, repeated style sets are collected into CSS classes; when `True`, styles are placed directly on span attributes. For HTML, `prefix=None` behaves as an empty class-name prefix, not as `"ptg"`. `include_background=False` formats the document with an empty background value. The final string is produced from `formatter.format(...)`; custom formatters must accept `foreground`, `background`, `content`, `styles`, and `font_size`. Rendered line fragments are joined with `joiner` before formatting. `to_html` is included in package-level star exports; use the module import above as the canonical form for this ability.

#### Function: `pytermgui.exporters.to_svg`

```python
def to_svg(
    obj: Widget | StyledText | str,
    prefix: str | None = None,
    chrome: bool = True,
    inline_styles: bool = False,
    title: str = "PyTermGUI",
    formatter: str = SVG_FORMAT,
) -> str: ...
```

`pytermgui.exporters.to_svg` creates a deterministic SVG screenshot. `Widget` input is converted to `"\n".join(obj.get_lines())`; `StyledText` input is converted with `str(obj)`; string-like ANSI content is grouped through the markup engine. `prefix=None` is normalized to the literal prefix `"ptg"`. `chrome=True` includes a terminal-like frame and title bar using `title`; `chrome=False` emits the content on a plain background. `inline_styles` chooses between per-text-node CSS and generated stylesheet classes.

SVG rendering honors cursor-position tokens by moving the drawing cursor to explicit terminal-cell coordinates. Newline rendering is clipped once the rendered line count exceeds `get_terminal().height`; output dimensions also depend on the active terminal width and height. The final SVG is `formatter.format(...)` output, then XML-prettified; custom formatters should provide placeholders for dimensions, background, stylesheet, generated code, prefix, and chrome content. `to_svg` is available from `pytermgui.exporters`; it is not part of the package-level `__all__` re-export set.

### Component: CLI entrypoint and export hooks

**Import/launch forms:** installed console script `ptg = "pytermgui.cmd:main"`; module launch `python -m pytermgui.cmd`.

```python
def main(argv: list[str] | None = None) -> None: ...
```

`pytermgui.cmd.main` creates CLI TIM aliases, parses arguments, then derives `args.app` from `--app` or shorthand flags `--getch`, `--tim`, and `--color`. If an app is selected, or the process was invoked with no command-line arguments, it runs the interactive window-manager environment and returns before recorder/export handling. Interactive app names are `getch`, `inspect`, `color`, and `tim`, though only `getch`, `tim`, and `color` have shorthand boolean flags.

The non-interactive branch is wrapped in `ptg.terminal.record()` and dispatches by a single priority chain: `--size` prints `WIDTHxHEIGHT`; `--version` prints version/system information; `--palette` prints the palette; `--inspect PATH_OR_CODE` renders an inspector, using `--eval` to evaluate the inspect value as Python instead of resolving an import path, with `--methods`, `--dunder`, and `--private` controlling method visibility; `--exec [CODE|-]` executes Python with PyTermGUI names available and `print` bound to terminal printing; `--highlight [TEXT|-]` prints highlighted Python-like syntax; `--file PATH` loads a YAML UI definition, and `--print-only` prints loaded widgets instead of running windows interactively. For `--highlight` and `--exec`, an omitted value or `-` reads from `sys.stdin`.

After the non-interactive action, `--export-svg FILE` calls `recording.save_svg(FILE)`. If no SVG export is requested, `--export-html FILE` calls `recording.save_html(FILE)`. These export flags apply only to the non-interactive branch and capture exactly what was printed through the terminal recorder. Supporting CLI helpers such as app-window classes, file interpretation, and alias setup exist to implement this dispatch but are not separate export APIs.

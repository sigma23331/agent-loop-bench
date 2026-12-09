Implement the Python repository from scratch in `/workspace/cleo` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

Cleo is a Python library for building command-line applications. It provides the application container, command model, argument and option definitions, and console I/O layer needed to turn Python classes into structured, testable CLI programs. Rather than being a standalone end-user tool, the repository is a framework that other projects embed to define commands, run them from `argv`, and present polished terminal output.

At the center of the library is the `Application`/`Command` workflow: developers create command classes, register them with an application, and let Cleo handle command discovery, parsing, help and list output, built-in shell completion generation, and exit/error handling. The same command objects can also drive interactive terminal flows through prompts, choices, hidden input, styled output, tables, and progress displays, while test helpers such as `CommandTester` and `ApplicationTester` support automated verification without a real console.

Major subsystems include:
- **Application and command orchestration** for registering commands, running single- or multi-command apps, and invoking commands from other commands.
- **Input and output infrastructure** for validated arguments/options, verbosity-aware output, ANSI styling, buffered streams, and overwriteable terminal sections.
- **Interactive UI components** for questions, confirmations, choice prompts, tables, progress bars, and progress indicators.
- **Extension surfaces** for lazy command loading and console event dispatching around command execution, errors, and termination.
- **Developer-facing tooling** for help text generation, shell completion scripts, and command/application testing.

## Application orchestration

Cleo applications coordinate command registration, argv-to-command resolution, IO setup, built-in `help`/`list`/`completions` behavior, and conversion of command execution into an integer status or process exit. The application-level tester provides the same workflow against buffered IO.

### Component: Application container

**Import Path**: `from cleo.application import Application`

#### Class: `src.cleo.application.Application`

```python
class Application:
    def __init__(self, name: str = "console", version: str = "") -> None: ...
```

Construction sets the application name/version, default command name to `"list"`, exception catching and auto-exit to enabled, and makes the built-in `help`, `list`, and `completions` commands available without explicit registration.

**Metadata and flags**

- `src.cleo.application.Application.name -> str`: current internal name.
- `src.cleo.application.Application.display_name -> str`: explicit display name if set, otherwise `name` with whitespace, hyphens, and underscores normalized to spaces and title-cased.
- `src.cleo.application.Application.version -> str`: current version string.
- `src.cleo.application.Application.long_version -> str`: `"<b>{display_name}</b> (version <c1>{version}</c1>)"` when both name and version are non-empty; `"<b>{display_name}</b>"` when name is non-empty and version is empty; `"<b>Console</b> application"` when `name == ""`.
- `src.cleo.application.Application.help -> str`: application help header text; for the default application it is exactly `"<b>Console</b>"`.
- `src.cleo.application.Application.set_name(name: str) -> None`, `src.cleo.application.Application.set_display_name(display_name: str) -> None`, and `src.cleo.application.Application.set_version(version: str) -> None` update the corresponding metadata.
- `src.cleo.application.Application.auto_exits(auto_exits: bool = True) -> None` and `src.cleo.application.Application.is_auto_exit_enabled() -> bool` control whether `run()` calls `sys.exit(status)`.
- `src.cleo.application.Application.catch_exceptions(catch_exceptions: bool = True) -> None` and `src.cleo.application.Application.are_exceptions_caught() -> bool` control whether ordinary exceptions are rendered and converted to status `1`.

**Command registry and discovery**

```python
def add(self, command: Command) -> Command | None: ...
def has(self, name: str) -> bool: ...
def get(self, name: str) -> Command: ...
def find(self, name: str) -> Command: ...
def all(self, namespace: str | None = None) -> dict[str, Command]: ...
def get_namespaces(self) -> list[str]: ...
def find_namespace(self, namespace: str) -> str: ...
```

- `src.cleo.application.Application.add` attaches the application to the command, registers it by `command.name` and every alias, and returns the command. Disabled commands are detached and return `None`. A command without a name raises `CleoLogicError` with `The command "{ClassName}" cannot have an empty name`.
- `src.cleo.application.Application.has`, `src.cleo.application.Application.get`, and `src.cleo.application.Application.find` resolve both canonical names and aliases. `get()` raises `CleoCommandNotFoundError(name)` when absent. `find()` also supplies visible command names to the error so similar-name suggestions can be produced.
- `src.cleo.application.Application.all` returns the name-to-command mapping, including built-ins and any commands provided by a configured command loader. With a namespace, it returns commands whose full namespace matches that namespace, including multi-word namespaces.
- `src.cleo.application.Application.get_namespaces` returns unique visible namespaces in insertion order; hidden/nameless commands are skipped, and aliases contribute namespaces as well as canonical command names. `src.cleo.application.Application.find_namespace` returns an existing namespace or raises `CleoNamespaceNotFoundError(namespace, all_namespaces)`.
- A command loader set on the application is honored by lookup/all operations; an event dispatcher set on the application wraps command execution with command, error, and terminate events. Their detailed contracts belong to the lazy-loading/event ability.

**Application definition and command selection**

`Application.definition` is the global input schema. In normal multi-command mode it contains a required `command` argument described as `The command to execute.` plus these global flag options: `--help`/`-h` (`Display help for the given command. When no command is given display help for the <info>list</info> command.`), `--quiet`/`-q` (`Do not output any message.`), `--verbose`/`-v|vv|vvv` (`Increase the verbosity of messages: 1 for normal output, 2 for more verbose output and 3 for debug.`), `--version`/`-V` (`Display this application version.`), `--ansi` (`Force ANSI output.`), `--no-ansi` (`Disable ANSI output.`), and `--no-interaction`/`-n` (`Do not ask any interactive question.`). In single-command mode, `src.cleo.application.Application.is_single_command() -> bool` is true, the global `command` argument is omitted, and command resolution always selects the default command.

Command resolution uses the longest registered leading command name from the parsed `command` tokens, so namespaced commands such as `"foo bar"` are treated as one command before command-specific parsing. With no command, `list` is run. Bare `--help`/`-h` behaves as help for `list`; with a command it returns the built-in help command configured for that target. `--version`/`-V` writes `long_version` and exits with `0`.

**Runtime execution**

```python
def run(
    self,
    input: Input | None = None,
    output: Output | None = None,
    error_output: Output | None = None,
) -> int: ...
```

`src.cleo.application.Application.run` creates default `ArgvInput`/stdout/stderr stream IO when arguments are omitted, configures IO, executes the resolved command, then either returns the status code or exits the process when auto-exit is enabled. `--ansi` and `--no-ansi` force decoration on/off. `--no-interaction`/`-n` disables interactivity; non-TTY input also disables it only when interactivity has not already been explicitly set. `SHELL_VERBOSITY` is read before CLI verbosity flags: `-1`, `1`, `2`, and `3` map to quiet, verbose, very verbose, and debug; other values behave as normal verbosity. CLI flags override the environment; quiet also disables interactivity.

`BrokenPipeError` becomes status `0`. Other `Exception` instances are re-raised when exception catching is disabled; otherwise `render_error()` writes an exception report to error output and returns status `1`. `KeyboardInterrupt` is caught separately and becomes status `1` without normal error rendering. `render_error()` delegates to Cleo’s exception-trace renderer, using simple output for non-verbose IO or `CleoUserError` instances.

### Component: Application-level testing helper

**Import Path**: `from cleo.testers.application_tester import ApplicationTester`

#### Class: `src.cleo.testers.application_tester.ApplicationTester`

```python
class ApplicationTester:
    def __init__(self, application: Application) -> None: ...
    def execute(
        self,
        args: str = "",
        inputs: str | None = None,
        interactive: bool | None = True,
        verbosity: Verbosity | None = None,
        decorated: bool = False,
        supports_utf8: bool = True,
    ) -> int: ...
```

Construction stores the application, disables application auto-exit, creates buffered IO, and initializes status to `0`.

- `src.cleo.testers.application_tester.ApplicationTester.application -> Application`: wrapped application.
- `src.cleo.testers.application_tester.ApplicationTester.io -> BufferedIO`: buffered input/output/error IO used for the latest run.
- `src.cleo.testers.application_tester.ApplicationTester.status_code -> int`: latest returned status.
- `src.cleo.testers.application_tester.ApplicationTester.execute` clears buffered output and error state, replaces input with `StringInput(args)`, applies decoration and UTF-8 support to both buffered streams, optionally provides `inputs` as stdin, optionally applies verbosity, and runs the wrapped application. `interactive=True` or `False` forces that mode; `interactive=None` leaves the current IO interactivity unchanged. The return value is stored in `status_code`, and captured stdout/stderr are available from `io.fetch_output()` and `io.fetch_error()`.

## Command authoring workflow

Cleo commands are authored as reusable `Command` subclasses with class-level metadata, a parsed input definition, execution hooks, output helpers, and optional command-to-command invocation. `CommandTester` exercises one command against buffered IO without running a full console process.

### Component: Command base class and authoring metadata

**Import Path**: `from cleo.commands.command import Command`

#### Class: `src.cleo.commands.command.Command`

```python
class Command:
    def __init__(self) -> None: ...
```

`Command` is the base class for concrete CLI commands. Subclasses usually set ordinary inherited class attributes such as `name: str | None`, `description: str`, `help: str`, `aliases: list[str]`, `usages: list[str]`, `arguments: list[Argument]`, `options: list[Option]`, `enabled: bool`, and `hidden: bool`, then implement `handle()`. Because these are normal class attributes, a subclass that does not override them inherits the parent command’s metadata unchanged. The base class also has a `commands` class attribute, but nested command-tree behavior is not part of the core command authoring contract here.

Construction creates a fresh command definition, starts with no owning application and no merged application definition, starts with validation errors enabled, initializes an empty synopsis cache, calls `configure()`, and then normalizes each usage string by prefixing `self.name` when the usage does not already start with the command name.

Key construction/configuration methods:

```python
def configure(self) -> None: ...
def handle(self) -> int: ...
```

- `configure()` adds every declared `arguments` entry and every declared `options` entry to the command’s own definition.
- `handle()` is the work method for subclasses. The base implementation raises `NotImplementedError`.

Properties and metadata helpers:

```python
@property
def src.cleo.commands.command.Command.io(self) -> IO: ...
@property
def src.cleo.commands.command.Command.application(self) -> Application | None: ...
@property
def src.cleo.commands.command.Command.definition(self) -> Definition: ...
@property
def processed_help(self) -> str: ...
def synopsis(self, short: bool = False) -> str: ...
def src.cleo.commands.command.Command.set_application(
    self, application: Application | None = None
) -> None: ...
```

- `src.cleo.commands.command.Command.io` returns the IO object stored for the current/most recent execution; before execution it has not been populated.
- `src.cleo.commands.command.Command.application` returns the current owning application or `None`.
- `src.cleo.commands.command.Command.set_application` attaches or clears the application and clears any previously merged application definition so future `definition`/`run()` behavior is recomputed for the new application.
- `src.cleo.commands.command.Command.definition` returns the merged application+command definition when one has been prepared; otherwise it returns the command’s own definition.
- `processed_help` returns `help` when non-empty, otherwise `description`, then formats `{command_name}`, `{script_name}`, and `{command_full_name}`. With an application, `script_name` is the application name; without one it falls back to the calling script path. In single-command application mode, `{command_full_name}` is just the script name; otherwise it is `"{script_name} {command.name}"`.
- `synopsis(short=False)` returns `"{command.name} {definition.synopsis(short)}"` and caches the result separately for short and long forms.

### Component: Command execution lifecycle

```python
def src.cleo.commands.command.Command.run(self, io: IO) -> int: ...
def src.cleo.commands.command.Command.execute(self, io: IO) -> int: ...
def initialize(self, io: IO) -> None: ...
def interact(self, io: IO) -> None: ...
def ignore_validation_errors(self) -> None: ...
```

`src.cleo.commands.command.Command.run` is the command-level entry point. Its ordered lifecycle is:

1. Merge application-level options and, normally, application-level arguments into the command definition when an application is attached.
2. Bind `io.input` to `src.cleo.commands.command.Command.definition`. A `CleoError` from binding is re-raised unless `ignore_validation_errors()` has been called; when ignored, execution continues.
3. Call `initialize(io)`.
4. If `io.is_interactive()` is true, call `interact(io)`.
5. If the input definition has a `command` argument whose current value is `None`, set it to `self.name`.
6. Call `io.input.validate()`.
7. Return `src.cleo.commands.command.Command.execute(io) or 0`, so `None` or another falsey result becomes exit code `0`.

`src.cleo.commands.command.Command.execute` stores the active IO and calls `handle()`. If `handle()` raises `KeyboardInterrupt`, `execute()` returns exit code `1` instead of propagating it. `initialize()` and `interact()` are no-ops by default.

`ignore_validation_errors()` takes no arguments and sets the command so the bind step in `run()` tolerates `CleoError`; later lifecycle steps and validation still occur.

### Component: Parsed input access and output helpers

```python
def src.cleo.commands.command.Command.argument(self, name: str) -> Any: ...
def src.cleo.commands.command.Command.option(self, name: str) -> Any: ...
def src.cleo.commands.command.Command.write(
    self, text: str, style: str | None = None
) -> None: ...
def src.cleo.commands.command.Command.line(
    self,
    text: str,
    style: str | None = None,
    verbosity: Verbosity = Verbosity.NORMAL,
) -> None: ...
def src.cleo.commands.command.Command.overwrite(self, text: str) -> None: ...
```

- `src.cleo.commands.command.Command.argument` returns `self.io.input.argument(name)`; list-valued arguments return lists.
- `src.cleo.commands.command.Command.option` returns `self.io.input.option(name)`.
- `src.cleo.commands.command.Command.write` writes to stdout without adding a newline. If `style` is provided, it emits the text wrapped as `<{style}>{text}</>`.
- `src.cleo.commands.command.Command.line` writes one stdout line with the same optional style wrapping and a default verbosity of `Verbosity.NORMAL`.
- `src.cleo.commands.command.Command.overwrite` replaces the current stdout line through the IO layer and does not append a newline. With decorated output, `write("Processing...")` followed by `overwrite("Done!")` produces `Processing...\x1b[1G\x1b[2KDone!`.

Argument, option, definition, IO, and verbosity types are supporting contracts defined by the parsing and IO components; command methods only require their public `argument()`, `option()`, binding, validation, write, and overwrite behavior.

### Component: Calling another command from a command

```python
def call(self, name: str, args: str | None = None) -> int: ...
def call_silent(self, name: str, args: str | None = None) -> int: ...
```

Both helpers require the command to have an owning application. They resolve the target command through `self.application.get(name)` and delegate execution back through the application’s command-running path, preserving application-level command execution behavior such as event dispatch when configured.

- `call()` runs the target with the current output/error streams and a replacement string input built from `args or ""`.
- `call_silent()` runs the target with a null IO using string input built from `args or ""`, suppressing target output.
- Both return the integer exit code from the application-mediated command run.

### Component: Single-command test harness

**Import Path**: `from cleo.testers.command_tester import CommandTester`

#### Class: `src.cleo.testers.command_tester.CommandTester`

```python
class CommandTester:
    def __init__(self, command: Command) -> None: ...
```

`CommandTester` wraps one `Command` with a persistent buffered IO object. Construction stores the command, creates one `BufferedIO`, and initializes the stored status code to `None`.

Properties:

```python
@property
def command(self) -> Command: ...
@property
def src.cleo.testers.command_tester.CommandTester.io(self) -> BufferedIO: ...
@property
def src.cleo.testers.command_tester.CommandTester.status_code(self) -> int | None: ...
```

- `command` returns the wrapped command.
- `src.cleo.testers.command_tester.CommandTester.io` returns the persistent `BufferedIO`; captured stdout/stderr are read with its `fetch_output()` and `fetch_error()` methods.
- `src.cleo.testers.command_tester.CommandTester.status_code` is `None` before execution and then the latest command exit code.

Execution:

```python
def src.cleo.testers.command_tester.CommandTester.execute(
    self,
    args: str = "",
    inputs: str | None = None,
    interactive: bool | None = None,
    verbosity: Verbosity | None = None,
    decorated: bool | None = None,
    supports_utf8: bool = True,
) -> int: ...
```

`execute()` mutates and reuses the existing buffered IO rather than replacing it. It parses `args` as a command-line string, installs that input on the tester IO, sets UTF-8 support on both buffered outputs, optionally supplies `inputs` as the input stream, and applies `interactive`, `verbosity`, and `decorated` only when those arguments are not `None`. It then runs the wrapped command with the tester IO, stores the returned exit code in `src.cleo.testers.command_tester.CommandTester.status_code`, and returns it.

If the command belongs to an application whose input definition includes the `command` argument, `execute()` includes the command name automatically before the provided args. For command names containing spaces, the full command name is preserved as a single command argument rather than being split into separate namespace tokens.

## Argument and option parsing

Cleo models a command signature as a `Definition` containing positional `Argument` objects and named `Option` objects, then binds raw CLI tokens through `ArgvInput`/`Input` so commands can read defaulted values and receive consistent user-facing errors for invalid usage.

### Component: Signature objects and helper constructors

**Import Path**: `from cleo.io.inputs.argument import Argument`

#### Class: `src.cleo.io.inputs.argument.Argument`

```python
Argument(
    name: str,
    required: bool = True,
    is_list: bool = False,
    description: str | None = None,
    default: Any | None = None,
) -> None
```

A positional argument definition. Properties/methods: `src.cleo.io.inputs.argument.Argument.name -> str`, `src.cleo.io.inputs.argument.Argument.description -> str`, `src.cleo.io.inputs.argument.Argument.default -> Any | None`, `src.cleo.io.inputs.argument.Argument.is_required() -> bool`, and `src.cleo.io.inputs.argument.Argument.is_list() -> bool`.

Behavior:
- `description` is normalized to `""` when omitted.
- Required non-list arguments default to `None`; list arguments default to `[]` when no explicit default is supplied.
- A required argument cannot have a non-`None` default: raises `CleoLogicError("Cannot set a default value for required arguments")`.
- A list argument default must be a `list`: otherwise raises `CleoLogicError("A default value for a list argument must be a list")`.

**Import Path**: `from cleo.io.inputs.option import Option`

#### Class: `src.cleo.io.inputs.option.Option`

```python
Option(
    name: str,
    shortcut: str | None = None,
    flag: bool = True,
    requires_value: bool = True,
    is_list: bool = False,
    description: str | None = None,
    default: Any | None = None,
) -> None
```

A named option definition. Properties/methods: `src.cleo.io.inputs.option.Option.name`, `src.cleo.io.inputs.option.Option.shortcut`, `src.cleo.io.inputs.option.Option.description`, `src.cleo.io.inputs.option.Option.default`, `src.cleo.io.inputs.option.Option.is_flag()`, `src.cleo.io.inputs.option.Option.accepts_value()`, `src.cleo.io.inputs.option.Option.requires_value()`, and `src.cleo.io.inputs.option.Option.is_list()`.

Behavior:
- A leading `--` is stripped from `name`; an empty final name raises `CleoValueError("An option name cannot be empty")`.
- `shortcut` is normalized by stripping leading `-` and pipe separators, so `"-o|oo|-ooo"` becomes `"o|oo|ooo"`; an empty normalized shortcut raises `CleoValueError("An option shortcut cannot be empty")`.
- Flag options (`flag=True`) do not accept or require values and always default to `False`.
- Invalid combinations raise exact `CleoLogicError` messages: `"A flag option cannot be a list as well"`, `"A flag option cannot have a default value"`, or `"A default value for a list option must be a list"`.
- Non-flag list options default to `[]`; non-flag scalar options default to the supplied default or `None`.

**Import Path**: `from cleo.helpers import argument`, `from cleo.helpers import option`

#### Functions: `src.cleo.helpers.argument` and `src.cleo.helpers.option`

```python
def argument(
    name: str,
    description: str | None = None,
    optional: bool = False,
    multiple: bool = False,
    default: Any | None = None,
) -> Argument: ...

def option(
    long_name: str,
    short_name: str | None = None,
    description: str | None = None,
    flag: bool = True,
    value_required: bool = True,
    multiple: bool = False,
    default: Any | None = None,
) -> Option: ...
```

`argument()` returns an `Argument` with `required=not optional` and `is_list=multiple`. `option()` returns an `Option` with `shortcut=short_name`, `requires_value=value_required`, and `is_list=multiple`.

### Component: Definition object and signature invariants

**Import Path**: `from cleo.io.inputs.definition import Definition`

#### Class: `src.cleo.io.inputs.definition.Definition`

```python
Definition(definition: Sequence[Argument | Option] | None = None) -> None
```

Owns the argument and option definitions for a command. Constructor input may mix `Argument` and `Option` instances; arguments and options are separated internally while preserving their respective order.

Core API:
- `src.cleo.io.inputs.definition.Definition.arguments -> list[Argument]`
- `src.cleo.io.inputs.definition.Definition.options -> list[Option]`
- `src.cleo.io.inputs.definition.Definition.argument(name: str | int) -> Argument`; missing names or indexes raise `ValueError(f'The "{name}" argument does not exist')`. Integer indexes use normal list indexing, including valid negative indexes.
- `src.cleo.io.inputs.definition.Definition.option(name: str) -> Option`; missing names raise `ValueError(f'The option "--{name}" option does not exist')`.
- `has_argument(name: str | int) -> bool`, `has_option(name: str) -> bool`, `has_shortcut(shortcut: str) -> bool`.
- `option_for_shortcut(shortcut: str) -> Option` and `shortcut_to_name(shortcut: str) -> str`; unknown shortcuts raise `ValueError(f'The "-{shortcut}" option does not exist')`.
- `argument_defaults -> dict[str, Any]`, `option_defaults -> dict[str, Any]`, `argument_count -> int`, and `required_argument_count -> int`. If the definition has a list argument, `argument_count` behaves as unbounded (`sys.maxsize`).
- `add_argument(argument: Argument) -> None`, `add_option(option: Option) -> None`, plus bulk setters/adders for replacing or extending arguments/options.
- `synopsis(short: bool = False) -> str`: returns a CLI synopsis. In short mode, any options collapse to `[options]`; full mode emits each option, includes `[--]` before arguments when both options and arguments exist, wraps optional arguments in brackets, and appends `...` to list arguments.

Invariants and exact configuration errors:
- Duplicate arguments: `CleoLogicError('An argument with name "{name}" already exists')`.
- Adding anything after a list argument: `CleoLogicError("Cannot add an argument after a list argument")`.
- Adding a required argument after an optional argument: `CleoLogicError("Cannot add a required argument after an optional one")`.
- Duplicate option names for distinct options: `CleoLogicError('An option named "{name}" already exists')`.
- Reusing a shortcut for a different option: `CleoLogicError('An option with shortcut "{shortcut}" already exists')`.

### Component: Base input contract

`src.cleo.io.inputs.input.Input` is the abstract base contract used by concrete inputs. The repository does not require a `from src.cleo...` import form for this symbol; concrete public parsing is exposed through `ArgvInput`, while `Input` defines the shared behavior inherited by it.

Lifecycle and parsed-value API:
- `Input(definition: Definition | None = None)`: with `definition=None`, creates an empty `Definition` and does not parse; with a definition, immediately `bind()`s and `validate()`s.
- `src.cleo.io.inputs.input.Input.bind(definition: Definition) -> None` clears parsed arguments/options, stores the definition, and invokes the concrete parser.
- `validate() -> None` raises `CleoMissingArgumentsError('Not enough arguments (missing: "name, other")')` when required arguments remain unset.
- `src.cleo.io.inputs.input.Input.arguments` and `src.cleo.io.inputs.input.Input.options` merge definition defaults with parsed values.
- `src.cleo.io.inputs.input.Input.argument(name: str) -> Any`, `src.cleo.io.inputs.input.Input.option(name: str) -> Any`, `src.cleo.io.inputs.input.Input.set_argument(name: str, value: Any) -> None`, and `src.cleo.io.inputs.input.Input.set_option(name: str, value: Any) -> None` validate names through the bound definition. Unknown names raise `CleoValueError('The argument "{name}" does not exist')` or `CleoValueError('The option "--{name}" does not exist')`.
- `src.cleo.io.inputs.input.Input.has_argument(name: str) -> bool` and `src.cleo.io.inputs.input.Input.has_option(name: str) -> bool` proxy the definition.

Stream/interactivity API:
- `src.cleo.io.inputs.input.Input.stream` exposes the current text stream; `set_stream(stream)`, `close()`, and `is_closed()` manage it.
- `src.cleo.io.inputs.input.Input.interactive(interactive: bool = True) -> None` sets interactive mode; `is_interactive()` defaults to `True` until explicitly changed.
- `read(length: int, default: str = "") -> str` and `read_line(length: int = -1, default: str = "") -> str` return `default` when non-interactive, otherwise read from the stream.
- `escape_token(token: str) -> str` leaves simple word/hyphen tokens unchanged and shell-quotes other tokens.
- Concrete inputs provide `src.cleo.io.inputs.input.Input.first_argument`, `src.cleo.io.inputs.input.Input.script_name`, `src.cleo.io.inputs.input.Input.has_parameter_option(values, only_params=False)`, and `src.cleo.io.inputs.input.Input.parameter_option(values, default=False, only_params=False)`.

### Component: Raw argv parsing

**Import Path**: `from cleo.io.inputs.argv_input import ArgvInput`

#### Class: `src.cleo.io.inputs.argv_input.ArgvInput`

```python
ArgvInput(argv: list[str] | None = None, definition: Definition | None = None) -> None
```

Parses command-line tokens. If `argv` is omitted, it copies `sys.argv`; the first element is removed into `script_name`, and the remaining items are parsed as tokens. If `argv` is empty, `script_name` is `None`.

Raw-token API:
- `script_name -> str | None`: the removed program name.
- `first_argument -> str | None`: the first raw non-option argument, skipping recognized option values according to the currently bound definition/parsed options.
- `has_parameter_option(values: str | list[str], only_params: bool = False) -> bool`: scans raw tokens for any option name. It matches an exact token and inline value forms (`--name=value`; short values by prefix such as `-ovalue`). With `only_params=True`, scanning stops and returns `False` at `--`.
- `parameter_option(values: str | list[str], default: Any = False, only_params: bool = False) -> Any`: returns the following token for an exact option token, `None` if the option is present without a following token, or the inline suffix for `--name=value`/short-prefix forms. If `only_params=True` reaches `--`, it returns the provided `default`; if no match is found otherwise, it returns `False`.

Parsing behavior and errors:
- Long options support `--name=value` and `--name value`; short options support `-f`, `-fvalue`, `-f value`, and sets such as `-fb`.
- A bare optional-value option parses as `None`; an explicit empty value such as `--foo=` or `-f ""` parses as `""`. A following token that starts with `-` is not consumed as an optional value unless it is the empty string.
- List options accumulate repeated values in order.
- `--` stops option parsing; later tokens are positional arguments even when they start with `-`.
- Unknown long options and standalone unknown shortcuts raise `CleoNoSuchOptionError` with `The option "--name" does not exist` or `The option "-x" does not exist`. An unknown shortcut inside a short-option set raises `CleoRuntimeError('The option "x" does not exist')`.
- Passing a value to a flag raises `CleoRuntimeError('The "--name" option does not accept a value')`; omitting a required option value raises `CleoRuntimeError('The "--name" option requires a value')`.
- Extra positional arguments raise `CleoRuntimeError` using these message families: `No arguments expected, got "token"`; `No arguments expected for "command" command, got "token"`; `Too many arguments, expected arguments "arg" "other"`; or `Too many arguments to "command" command, expected arguments "arg" "other"`.

These contracts are what command execution, application-level option preflight, interactive prompting, and completion rendering rely on when they access `Input` and `Definition` through higher-level IO objects.

## Console output and styling

Cleo’s console output layer provides styled text formatting, stdout/stderr routing, verbosity filtering, buffered capture, terminal sizing, and table layout for commands and UI widgets.

### Component: Formatting primitives

**Import Path**: `from cleo.color import Color`

#### Class: `src.cleo.color.Color`
```python
Color(foreground: str = "", background: str = "", options: list[str] | None = None)
def apply(self, text: str) -> str: ...  # src.cleo.color.Color.apply
```
`Color.apply()` returns `text` unchanged when no color/options are set. Named foreground/background colors produce ANSI set codes and matching resets: `Color("red", "yellow").apply(" ") == "\033[31;43m \033[39;49m"`; adding `"underline"` yields `"\033[31;43;4m \033[39;49;24m"`. Colors may be named values from `Color.COLORS` or hex strings `#rgb`/`#rrggbb`; 3-digit hex expands before conversion. With `COLORTERM=truecolor`, `#fff`/`#000` become `38;2;255;255;255` and `48;2;0;0;0`; otherwise hex colors degrade to basic ANSI, e.g. `#f00` foreground and `#ff0` background become red/yellow. Invalid named colors raise `CleoValueError` with `"{color}" is an invalid color. It must be one of ...`; invalid hex length raises `CleoValueError('"{hex}" is an invalid color')`. Invalid options raise `ValueError` with `"{option}" is not a valid color option. It must be one of bold, dark, italic, underline, blink, reverse, conceal`.

**Import Path**: `from cleo.formatters.formatter import Formatter`

#### Class: `src.cleo.formatters.formatter.Formatter`
```python
Formatter(decorated: bool = False, styles: dict[str, Style] | None = None)
@classmethod
def escape(cls, text: str) -> str: ...  # src.cleo.formatters.formatter.Formatter.escape
def decorated(self, decorated: bool = True) -> None: ...
def is_decorated(self) -> bool: ...  # src.cleo.formatters.formatter.Formatter.is_decorated
def set_style(self, name: str, style: Style) -> None: ...
def has_style(self, name: str) -> bool: ...
def style(self, name: str) -> Style: ...
def format(self, message: str) -> str: ...  # src.cleo.formatters.formatter.Formatter.format
def format_and_wrap(self, message: str, width: int) -> str: ...  # src.cleo.formatters.formatter.Formatter.format_and_wrap
def remove_format(self, text: str) -> str: ...
```
Built-in style names are `error`, `info`, `comment`, `question`, `c1`, `c2`, and `b`. `format()` is `format_and_wrap(message, 0)`. Normal tags such as `<error>...</error>` and inline tags like `<fg=blue;bg=white;options=bold,underline>...</>` are removed in undecorated mode and converted to ANSI in decorated mode; unknown or invalid tags remain literal text. `format_and_wrap()` wraps visible characters to `width` without counting markup or ANSI escapes and restores escaped `\<` to `<` and placeholder trailing backslashes to `\`. `Formatter.escape()` escapes unescaped `<` characters and protects trailing backslashes. `style(name)` raises `CleoValueError('Undefined style: "{name}"')` for unknown named styles. `remove_format()` returns text with Cleo markup and ANSI escape codes removed while preserving the formatter’s decoration state. `src.cleo.formatters.style.Style` is the style object accepted by `Formatter(styles=...)` and `set_style()`; it applies a `Color` with optional foreground, background, and options.

**Import Path**: `from cleo._utils import strip_tags`

#### Function: `src.cleo._utils.strip_tags`
```python
def strip_tags(value: str) -> str: ...
```
Removes HTML/Cleo-like tags iteratively while preserving malformed text that cannot form a complete tag. Required examples: `strip_tags("<ab> cde</>") == " cde"`, `strip_tags("<ab") == "<ab"`, and `strip_tags("cd>") == "cd>"`.

### Component: Output backends and `IO`

`Verbosity` values are ordered `QUIET=16`, `NORMAL=32`, `VERBOSE=64`, `VERY_VERBOSE=128`, `DEBUG=256`; output is skipped when requested verbosity is greater than current verbosity. Output `Type` values are `NORMAL` (format tags), `RAW` (unchanged), and `PLAIN` (format, then strip tags).

The supporting base `src.cleo.io.outputs.output.Output` exposes `formatter`, `verbosity`, `decorated()`, `supports_utf8()` defaulting to `True`, `remove_format()`, `src.cleo.io.outputs.output.Output.set_verbosity`, `src.cleo.io.outputs.output.Output.is_decorated`, `src.cleo.io.outputs.output.Output.is_verbose`, `src.cleo.io.outputs.output.Output.is_very_verbose`, `src.cleo.io.outputs.output.Output.is_debug`, `src.cleo.io.outputs.output.Output.write`, and `src.cleo.io.outputs.output.Output.write_line`. `write()` accepts a string or iterable; a string is treated as one message. The supporting `src.cleo.io.outputs.buffered_output.BufferedOutput` stores formatted output in memory; `fetch()` drains it, `src.cleo.io.outputs.buffered_output.BufferedOutput.clear` empties it, and `src.cleo.io.outputs.buffered_output.BufferedOutput.section` returns a section-capable output for dynamic updates.

**Import Path**: `from cleo.io.outputs.stream_output import StreamOutput`

#### Class: `src.cleo.io.outputs.stream_output.StreamOutput`
```python
StreamOutput(stream: TextIO, verbosity: Verbosity = Verbosity.NORMAL, decorated: bool | None = None, formatter: Formatter | None = None)
@property
def stream(self) -> TextIO: ...  # src.cleo.io.outputs.stream_output.StreamOutput.stream
```
Writes to and flushes the supplied text stream. Decoration is enabled when the explicit `decorated` value is truthy or color support is auto-detected; therefore `decorated=False` still allows auto-detection. `NO_COLOR` disables auto decoration and `FORCE_COLOR` enables it. UTF-8 support is derived from the stream encoding, defaulting to `True` if detection fails.

**Import Path**: `from cleo.io.io import IO`

#### Class: `src.cleo.io.io.IO`
```python
IO(input: Input, output: Output, error_output: Output)
@property
def input(self) -> Input: ...
@property
def output(self) -> Output: ...  # src.cleo.io.io.IO.output
@property
def error_output(self) -> Output: ...  # src.cleo.io.io.IO.error_output
def write(self, messages: str | Iterable[str], new_line: bool = False, verbosity: Verbosity = Verbosity.NORMAL, type: OutputType = OutputType.NORMAL) -> None: ...  # src.cleo.io.io.IO.write
def write_line(self, messages, verbosity: Verbosity = Verbosity.NORMAL, type: OutputType = OutputType.NORMAL) -> None: ...
def write_error(self, messages, new_line: bool = False, verbosity: Verbosity = Verbosity.NORMAL, type: OutputType = OutputType.NORMAL) -> None: ...
def write_error_line(self, messages, verbosity: Verbosity = Verbosity.NORMAL, type: OutputType = OutputType.NORMAL) -> None: ...
def overwrite(self, messages: str | Iterable[str]) -> None: ...  # src.cleo.io.io.IO.overwrite
def interactive(self, interactive: bool = True) -> None: ...  # src.cleo.io.io.IO.interactive
def set_verbosity(self, verbosity: Verbosity) -> None: ...  # src.cleo.io.io.IO.set_verbosity
def with_input(self, input: Input) -> IO: ...
def section(self) -> SectionOutput: ...  # src.cleo.io.io.IO.section
```
`IO` delegates normal output to `output` and error output to `error_output`. `overwrite()` affects stdout only, emits cursor-based current-line replacement, and does not append a newline. `set_verbosity()` and `decorated()` update both streams. `is_interactive()` proxies input; `src.cleo.io.io.IO.is_verbose`, `src.cleo.io.io.IO.is_very_verbose`, `src.cleo.io.io.IO.is_debug`, `is_decorated()`, `supports_utf8()`, and `remove_format()` proxy the main output. `with_input()` returns a same-class IO with the new input and existing outputs.

**Import Path**: `from cleo.io.buffered_io import BufferedIO`

#### Class: `src.cleo.io.buffered_io.BufferedIO`
```python
BufferedIO(input: Input | None = None, decorated: bool = False, supports_utf8: bool = True)
def fetch_output(self) -> str: ...  # src.cleo.io.buffered_io.BufferedIO.fetch_output
def fetch_error(self) -> str: ...  # src.cleo.io.buffered_io.BufferedIO.fetch_error
def clear_error(self) -> None: ...  # src.cleo.io.buffered_io.BufferedIO.clear_error
def set_user_input(self, user_input: str) -> None: ...  # src.cleo.io.buffered_io.BufferedIO.set_user_input
```
Uses `StringInput("")` by default and buffered stdout/stderr. `fetch_output()` and `fetch_error()` drain their buffers. `clear()`, `clear_output()`, and `clear_error()` discard buffered content. `supports_utf8()` reflects stdout. `set_user_input()` truncates existing input, writes the new content, and rewinds to position 0; `clear_user_input()` truncates and rewinds.

### Component: Terminal sizing

**Import Path**: `from cleo.terminal import Terminal`

#### Class: `src.cleo.terminal.Terminal`
```python
Terminal(width: int | None = None, height: int | None = None, fallback: tuple[int, int] | None = None)
@property
def size(self) -> TerminalSize: ...  # src.cleo.terminal.Terminal.size
@property
def width(self) -> int: ...  # src.cleo.terminal.Terminal.width
@property
def height(self) -> int: ...  # src.cleo.terminal.Terminal.height
```
Returns explicit width/height when both are supplied; otherwise uses numeric `COLUMNS`/`LINES`, then `os.get_terminal_size(sys.__stdout__.fileno())`, then fallback `(80, 25)` unless overridden.

### Component: Table rendering

**Import Path**: `from cleo.ui.table import Table`

#### Class: `src.cleo.ui.table.Table`
```python
Table(io: IO | Output, style: str | None = None)
@property
def style(self) -> TableStyle: ...  # src.cleo.ui.table.Table.style
def set_style(self, name: str) -> Table: ...
def set_headers(self, headers: list[str | TableCell] | list[list[str | TableCell]]) -> Table: ...  # src.cleo.ui.table.Table.set_headers
def set_rows(self, rows: list[list[str | TableCell] | TableSeparator]) -> Table: ...  # src.cleo.ui.table.Table.set_rows
def set_column_style(self, column_index: int, style: str | TableStyle) -> Table: ...  # src.cleo.ui.table.Table.set_column_style
def render(self) -> None: ...  # src.cleo.ui.table.Table.render
```
Built-in styles are `default`, `compact`, `borderless`, `box`, and `box-double`; unknown style names raise `ValueError('Table style "{name}" is not defined.')`. Each table receives an isolated style instance, so mutating one table’s `style` does not affect later tables. A flat header list becomes one header row; nested header lists render multiple header rows. With no headers and no rows, `render()` writes nothing. With headers only, only the header frame is rendered. Missing row cells are padded as empty cells. Markup in cells is measured and rendered as visible text according to the output formatter. Multiline cells produce additional physical rows with blanks in shorter cells. `TableSeparator` rows force horizontal separators; a separator inside a row can split only the remaining columns. `horizontal(True)`, header/footer titles, column widths, column max widths, and per-column styles are public mutators returning `Table`.

**Import Path**: `from cleo.ui.table_cell import TableCell`

#### Class: `src.cleo.ui.table_cell.TableCell`
```python
TableCell(value: str = "", rowspan: int = 1, colspan: int = 1, style: TableCellStyle | None = None)
@property
def rowspan(self) -> int: ...
@property
def colspan(self) -> int: ...
@property
def style(self) -> TableCellStyle | None: ...  # src.cleo.ui.table_cell.TableCell.style
```
A `str` subclass carrying rowspan/colspan metadata. Colspan spans adjacent columns and suppresses internal separators for that cell; rowspan reserves the same column area across following logical rows.

**Import Path**: `from cleo.ui.table_separator import TableSeparator`

#### Class: `src.cleo.ui.table_separator.TableSeparator`
```python
TableSeparator()
```
A zero-argument sentinel subclass of `TableCell` used in table rows to request a horizontal separator.

**Import Path**: `from cleo.ui.table_style import TableStyle`

#### Class: `src.cleo.ui.table_style.TableStyle`
```python
TableStyle()
def set_pad_type(self, pad_type: str) -> TableStyle: ...  # src.cleo.ui.table_style.TableStyle.set_pad_type
def set_vertical_border_chars(self, outside: str, inside: str | None = None) -> TableStyle: ...  # src.cleo.ui.table_style.TableStyle.set_vertical_border_chars
```
Default padding is one space with pad type `"right"`, `|` vertical borders, `-` horizontal borders, `+` crossings, `<c1>{}</c1>` header cells, and `{}` row cells. Mutators return `self`. `set_pad_type()` accepts only `"left"`, `"right"`, or `"center"`; otherwise it raises `ValueError('Invalid padding type. Expected one of "left", "right", "center").')`. `set_vertical_border_chars(outside, inside=None)` uses `outside` for both borders when `inside` is omitted.

## Dynamic terminal updates

Cleo’s dynamic-update layer renders terminal regions that can be refreshed in place: overwriteable output sections, progress bars, spinner indicators, and shared time formatting. Command-level entry points are `Command.progress_bar(max=0)`, `Command.progress_indicator(fmt=None, interval=100, values=None)`, and `Command.spin(...)`; `IO.section()` / buffered output sections provide stdout-backed regions for multiple live displays.

### Component: Overwriteable output sections

**Import Path**: `from cleo.io.outputs.section_output import SectionOutput`

#### Class: `src.cleo.io.outputs.section_output.SectionOutput`

```python
SectionOutput(
    stream: TextIO,
    sections: list[SectionOutput],
    verbosity: Verbosity = Verbosity.NORMAL,
    decorated: bool | None = None,
    formatter: Formatter | None = None,
) -> None
```

`SectionOutput` is a `StreamOutput` that tracks its rendered text so later writes can erase and redraw the section while preserving other sections sharing the same stream. Newly created sections take precedence when computing redraw order for the shared `sections` list.

Public properties:
- `content -> str`: concatenated stored section content.
- `lines -> int`: tracked logical terminal line count. Decorated writes count wrapped terminal rows using visible text width, with formatting removed and tabs expanded to 8 spaces; empty lines count as one logical line.

Methods:
- **`src.cleo.io.outputs.section_output.SectionOutput.clear(lines: int | None = None) -> None`**: on undecorated output or empty content, does nothing. On decorated output, `None` or `0` clears the whole section; any truthy `lines` value removes that many logical lines from the end. Clearing emits cursor-up `\x1b[{n}A` followed by erase-to-end-of-screen `\x1b[0J`, where `n` includes any newer sections that must be temporarily removed and redrawn.
- **`src.cleo.io.outputs.section_output.SectionOutput.overwrite(message: str) -> None`**: clears the current section and writes `message` as a line, so the replacement includes the normal trailing newline.

### Component: Progress bars

**Import Path**: `from cleo.ui.progress_bar import ProgressBar`

#### Class: `src.cleo.ui.progress_bar.ProgressBar`

```python
ProgressBar(
    io: IO | Output,
    max: int = 0,
    min_seconds_between_redraws: float = 0.1,
) -> None
```

When constructed with an `IO`, the bar writes to `io.error_output`; when constructed with an `Output` or `SectionOutput`, it writes directly to that output. `max=0` means open-ended progress. Decorated outputs overwrite in place; undecorated outputs emit throttled snapshots separated by newlines. Quiet verbosity suppresses display.

Observable class defaults include `formats`, `bar_width = 28`, `empty_bar_char = "-"`, `progress_char = ">"`, and `redraw_freq = 1`. `bar_char` defaults to `None`; `get_bar_character()` returns `"="` for bounded bars and the empty-bar character for open-ended bars unless overridden.

Built-in `formats` are exactly:
```python
{
    "normal": " %current%/%max% [%bar%] %percent:3s%%",
    "normal_nomax": " %current% [%bar%]",
    "verbose": " %current%/%max% [%bar%] %percent:3s%% %elapsed:-6s%",
    "verbose_nomax": " %current% [%bar%] %elapsed:6s%",
    "very_verbose": " %current%/%max% [%bar%] %percent:3s%% %elapsed:6s%/%estimated:-6s%",
    "very_verbose_nomax": " %current% [%bar%] %elapsed:6s%",
    "debug": " %current%/%max% [%bar%] %percent:3s%% %elapsed:6s%/%estimated:-6s%",
    "debug_nomax": " %current% [%bar%] %elapsed:6s%",
}
```
If a named format is selected and the bar has no maximum, an available `*_nomax` variant is used. Literal formats, including multiline formats, are supported.

Public methods and properties:
- **`src.cleo.ui.progress_bar.ProgressBar.start(max: int | None = None) -> None`**: resets start time, step, and percent to zero, optionally replaces max, and renders immediately. It may be called repeatedly.
- **`src.cleo.ui.progress_bar.ProgressBar.advance(step: int = 1) -> None`**: adds `step` to current progress; negative values regress progress.
- **`src.cleo.ui.progress_bar.ProgressBar.set_progress(step: int) -> None`**: sets absolute progress. Negative values clamp to `0`; values above a bounded max expand the max to the new step. Percent is `step / max` for bounded bars and `0.0` for open-ended bars. Reaching max forces a redraw.
- **`src.cleo.ui.progress_bar.ProgressBar.display() -> None`**: renders the current state and may be called before `start()`.
- **`src.cleo.ui.progress_bar.ProgressBar.clear() -> None`**: in overwrite mode, clears the displayed bar, including the correct number of lines for multiline formats; otherwise it is a no-op.
- **`src.cleo.ui.progress_bar.ProgressBar.finish() -> None`**: completes the bar. If no max exists, max becomes the current step. Calling before `start()` renders a completed bounded bar when max was configured.
- **`src.cleo.ui.progress_bar.ProgressBar.set_format(fmt: str) -> None`**: sets a named or literal format; resolution occurs on the next render.
- **`src.cleo.ui.progress_bar.ProgressBar.set_bar_character(character: str) -> ProgressBar`**, **`src.cleo.ui.progress_bar.ProgressBar.set_bar_width(width: int) -> ProgressBar`**, **`src.cleo.ui.progress_bar.ProgressBar.set_empty_bar_character(character: str) -> ProgressBar`**, and **`src.cleo.ui.progress_bar.ProgressBar.set_progress_character(character: str) -> ProgressBar`** customize rendering and return `self`.
- `set_message(message: str, name: str = "message") -> None` and `get_message(name: str = "message") -> str` store/retrieve named placeholders; missing names raise `KeyError`.
- `get_start_time() -> float`, `get_max_steps() -> int`, `get_progress() -> int`, `get_progress_percent() -> float`, `get_bar_character() -> str`, `get_empty_bar_character() -> str`, `get_progress_character() -> str` expose current state.
- `set_redraw_frequency(freq: int) -> None` sets step-based redraw frequency to at least `1` only while step-based redraw is active.
- **`src.cleo.ui.progress_bar.ProgressBar.min_seconds_between_redraws(freq: float) -> None`**: for `freq > 0`, switches to time-based throttling by setting `redraw_freq` to `None` and applying the minimum interval.
- **`src.cleo.ui.progress_bar.ProgressBar.max_seconds_between_redraws(freq: float) -> None`**: sets the maximum time delay before a redraw is forced.
- `bar_offset -> int`: returns the current filled/animated position in the bar.

Format placeholders use `%name%` or `%name:widths%`; positive widths right-justify and negative widths left-justify. Supported built-ins include `%current%`, `%max%`, `%bar%`, `%percent%`, `%elapsed%`, `%remaining%`, and `%estimated%`, plus named messages from `set_message`. Unknown placeholders remain unchanged. `%remaining%` without max raises `RuntimeError("Unable to display the remaining time if the maximum number of steps is not set.")`; `%estimated%` without max raises `RuntimeError("Unable to display the estimated time if the maximum number of steps is not set.")`.

### Component: Spinner-style progress indicators

**Import Path**: `from cleo.ui.progress_indicator import ProgressIndicator`

#### Class: `src.cleo.ui.progress_indicator.ProgressIndicator`

```python
ProgressIndicator(
    io: IO | Output,
    fmt: str | None = None,
    interval: int = 100,
    values: list[str] | None = None,
) -> None
```

With an `IO`, indicators write to `io.error_output`; with an output object, they write there directly. Default values are `["-", "\\", "|", "/"]`; fewer than two values raise `ValueError("The progress indicator must have at least 2 indicator value characters.")`.

Public format constants are:
- `NORMAL = " {indicator} {message}"`
- `NORMAL_NO_ANSI = " {message}"`
- `VERBOSE = " {indicator} {message} ({elapsed:6s})"`
- `VERBOSE_NO_ANSI = " {message} ({elapsed:6s})"`
- `VERY_VERBOSE = " {indicator} {message} ({elapsed:6s})"`
- `VERY_VERBOSE_NO_ANSI = " {message} ({elapsed:6s})"`

If `fmt` is omitted, decorated normal output uses `NORMAL`, undecorated normal output uses `NORMAL_NO_ANSI`; very-verbose uses the `VERY_VERBOSE` variant; verbose decorated output also uses `VERY_VERBOSE`, while verbose undecorated output uses `VERBOSE_NO_ANSI`.

Public API:
- `message -> str | None`: current message.
- `current_value -> str`: current spinner frame.
- **`src.cleo.ui.progress_indicator.ProgressIndicator.start(message: str) -> None`**: starts the indicator, resets the frame to the first value, records the start time, schedules the next update, and renders immediately. Calling while already started raises `RuntimeError("Progress indicator already started.")`.
- **`src.cleo.ui.progress_indicator.ProgressIndicator.advance() -> None`**: requires the indicator to be started or raises `RuntimeError("Progress indicator has not yet been started.")`. On decorated output, advances one frame only after `interval` milliseconds have elapsed; on undecorated output it does not animate.
- **`src.cleo.ui.progress_indicator.ProgressIndicator.set_message(message: str | None) -> None`**: updates `message` and redraws immediately, even before `start()`.
- **`src.cleo.ui.progress_indicator.ProgressIndicator.finish(message: str, reset_indicator: bool = False) -> None`**: requires the indicator to be started, stops any active automatic spinning, sets the final message, optionally resets the frame to the first value, redraws once, always writes a trailing newline, and marks the indicator stopped.
- `auto(start_message: str, end_message: str) -> AbstractContextManager[ProgressIndicator]`: starts the indicator on entry, advances it in the background, yields the indicator, and on normal exit finishes with `end_message` and `reset_indicator=True`. If the block exits with an exception or `KeyboardInterrupt`, it writes a newline, stops automatic spinning, and re-raises.

Decorated redraws write carriage-return plus clear-line (`\x0d\x1b[2K`) before the frame. Undecorated redraws write each rendered frame as a full line.

### Component: Time formatting helper

**Import Path**: `from cleo._utils import format_time`

#### Function: `src.cleo._utils.format_time`

```python
def format_time(secs: float) -> str: ...
```

Returns coarse, ceiling-rounded duration strings. Exact boundary behavior includes: `0.1 -> "< 1 sec"`, `1.0 -> "1 sec"`, `2.0 -> "2 secs"`, `59.0 -> "59 secs"`, `60.0 -> "1 min"`, `120.0 -> "2 mins"`, `3600.0 -> "1 hr"`, `7200.0 -> "2 hrs"`, `129600.0 -> "1 day"`, `129601.0 -> "2 days"`, and `700000.0 -> "9 days"`.

## Interactive prompts

Cleo’s interactive prompt layer models questions as objects that read through the active `IO`, write prompts and validation errors to the IO error stream, and return normalized answers for command workflows. Free-form, hidden, confirmation, and choice prompts share the same non-interactive default handling and retry/validation lifecycle.

### Component: Base free-form questions

**Import Path**: `from cleo.ui.question import Question`

#### Class: `src.cleo.ui.question.Question`

```python
class Question:
    def __init__(self, question: str, default: Any = None) -> None: ...
```

`Question` stores prompt text, an optional default, a validator, optional hidden-input mode, optional autocomplete candidates, and a maximum failed-validation count.

**Public properties and methods:**

```python
@property
def question(self) -> str: ...

@property
def default(self) -> Any: ...

@property
def autocomplete_values(self) -> list[str]: ...

@property
def max_attempts(self) -> int | None: ...

def is_hidden(self) -> bool: ...
def hide(self, hidden: bool = True) -> None: ...
def set_autocomplete_values(self, autocomplete_values: list[str]) -> None: ...
def set_max_attempts(self, attempts: int | None) -> None: ...
def set_validator(self, validator: Callable[[str], Any]) -> None: ...
def ask(self, io: IO) -> Any: ...
```

- `src.cleo.ui.question.Question.default` returns the configured default unchanged.
- `src.cleo.ui.question.Question.set_validator` installs a callable whose return value becomes the answer returned by `ask()`. Exceptions raised by the validator are treated as validation failures.
- `src.cleo.ui.question.Question.set_max_attempts` accepts `None` for unlimited retries or a positive integer limiting the number of failed validation cycles. When the limit is exhausted, `ask()` re-raises the last validation exception; it does not fall back to the default.
- `hide(True)` enables hidden input; `hide(False)` disables it. Hidden questions and autocomplete are mutually exclusive: enabling hidden mode after autocomplete values exist, or calling `set_autocomplete_values()` while hidden, raises `RuntimeError("A hidden question cannot use the autocompleter.")`.

**`src.cleo.ui.question.Question.ask` behavior:**

1. If `io.is_interactive()` is false, return `self.default` immediately and do not write a prompt.
2. Otherwise write the prompt to the error stream without a trailing newline as `<question>{question}</question> `; with undecorated output the visible text is `{question} `.
3. Read hidden, autocomplete, or normal line input depending on configuration and terminal capability. Normal line input is stripped. If no line can be read, raise `RuntimeError("Aborted")`.
4. If the read answer is empty, substitute `self.default` before normalization and validation.
5. Validate the normalized answer. On a validation exception, write `<error>{message}</error>` plus a newline to the error stream before the next retry. If no retry remains, re-raise that exception.

Hidden input uses a hidden reader when possible and falls back to normal line input if hidden reading is unavailable. Autocomplete values are used only when terminal capabilities permit interactive character input; otherwise the question behaves like normal line input.

### Component: Yes/no confirmation prompts

**Import Path**: `from cleo.ui.confirmation_question import ConfirmationQuestion`

#### Class: `src.cleo.ui.confirmation_question.ConfirmationQuestion`

```python
class ConfirmationQuestion(Question):
    def __init__(
        self,
        question: str,
        default: bool = True,
        true_answer_regex: str = r"(?i)^y",
    ) -> None: ...
```

`ConfirmationQuestion` is a boolean `Question`. It inherits the same `ask()` lifecycle, including the non-interactive shortcut that returns the boolean default without prompting.

**Prompt and normalization contract:**

- The prompt is written to the error stream without a trailing newline.
- With `default=True`, the prompt text is `<question>{question} (yes/no)</> [<comment>yes</>] `.
- With `default=False`, the prompt text is `<question>{question} (yes/no)</> [<comment>no</>] `.
- If the answer is already a `bool`, it is returned unchanged by the confirmation normalizer.
- For string input, `true_answer_regex` is matched with `re.match`. With the default regex, answers beginning with `y` or `Y` are true.
- When `default` is `False`, only a non-empty regex match returns `True`; empty input and all non-matching answers return `False`.
- When `default` is `True`, empty input returns `True`, and non-empty input returns whether it matches the true-answer regex.

### Component: Single- and multi-select choice prompts

**Import Path**: `from cleo.ui.choice_question import ChoiceQuestion`

#### Class: `src.cleo.ui.choice_question.ChoiceQuestion`

```python
class ChoiceQuestion(Question):
    def __init__(
        self,
        question: str,
        choices: list[str],
        default: Any | None = None,
    ) -> None: ...
```

`ChoiceQuestion` presents a numbered list of `choices`, seeds autocomplete candidates from those choices by default, and validates answers as either a single selection or a comma-separated multi-selection.

**Public choice APIs:**

```python
@property
def choices(self) -> list[str]: ...

@property
def error_message(self) -> str: ...

def supports_multiple_choices(self) -> bool: ...
def set_multi_select(self, multi_select: bool) -> None: ...
def set_error_message(self, message: str) -> None: ...
```

- `src.cleo.ui.choice_question.ChoiceQuestion.set_multi_select` only toggles multi-select mode; it does not rewrite the choices or default.
- `src.cleo.ui.choice_question.ChoiceQuestion.set_error_message` replaces the invalid-selection template. The default is `Value "{}" is invalid`, formatted with the invalid value.

**Prompt rendering:**

- With no default, the first line is `<question>{question}</question>: `.
- With a single-select default, the default is interpreted as a zero-based index and displayed as the corresponding choice label: `<question>{question}</question> [<comment>{choice_label}</comment>]:`.
- With multi-select enabled, a comma-separated default such as `"0,1"` or `" 0 , 1 "` is displayed as comma-separated choice labels: `<question>{question}</question> [<comment>{label1, label2}</comment>]:`.
- The prompt then writes one numbered line per choice using zero-based indexes padded to the width of the largest index, followed by the input marker ` > ` on the error stream.

**Selection behavior and errors:**

- In single-select mode, an answer may be an exact choice string or a digit-only zero-based index. A valid answer returns one `str`. Empty input with no default returns `None`.
- In multi-select mode, a non-empty answer must be comma-separated alphanumeric/underscore/hyphen tokens with optional spaces around commas. Valid selections return `list[str]`; empty input with no default returns `None`.
- Numeric indexes are accepted only for digit strings within range. Values such as `-2` are invalid and use the configured invalid-value message.
- If the same choice label appears at multiple indexes and the user enters that label, validation raises `CleoValueError` with `The provided answer is ambiguous. Value should be one of {i1} or {i2}.` using all matching indexes joined by ` or `.
- Invalid selections raise `cleo.exceptions.CleoValueError`; retry and error-output behavior is inherited from `Question.ask()`.

### Component: Command-level prompt helpers

`src.cleo.commands.command.Command` exposes prompt helpers that delegate to these question classes through the command’s current IO:

```python
def ask(self, question: str | Question, default: Any | None = None) -> Any: ...
def secret(self, question: str | Question, default: Any | None = None) -> Any: ...
def confirm(
    self,
    question: str,
    default: bool = False,
    true_answer_regex: str = r"(?i)^y",
) -> bool: ...
def choice(
    self,
    question: str,
    choices: list[str],
    default: Any | None = None,
    attempts: int | None = None,
    multiple: bool = False,
) -> Any: ...
def create_question(
    self,
    question: str,
    type: Literal["choice", "confirmation"] | None = None,
    **kwargs: Any,
) -> Question: ...
```

- `ask()` accepts either prompt text or a prebuilt `src.cleo.ui.question.Question`; raw text is wrapped in `Question(question, default=default)`.
- `secret()` accepts the same forms, calls `hide()` on the resulting question, then asks it.
- `confirm()` constructs `src.cleo.ui.confirmation_question.ConfirmationQuestion` and returns its boolean answer.
- `choice()` constructs `src.cleo.ui.choice_question.ChoiceQuestion`, applies `set_max_attempts(attempts)`, applies `src.cleo.ui.choice_question.ChoiceQuestion.set_multi_select(multiple)`, and returns `ask()`.
- `create_question()` is a convenience factory for callers that want to configure a `Question`, `ConfirmationQuestion`, or `ChoiceQuestion` object before passing it to `ask()`.

All prompt text and validation errors use the IO error output, consistent with Cleo’s output subsystem; normal command output is not used for prompts.

## Tab completion generation

Cleo generates shell completion scripts through a hidden built-in command that inspects the active `Application`, its global options, and all visible commands, then emits deterministic script text for `bash`, `zsh`, or `fish`. The runtime class is `CompletionsCommand` (repository symbol `src.cleo.commands.completions_command.CompletionsCommand`).

### Component: Built-in completion command

**Import Path**: `from cleo.commands.completions_command import CompletionsCommand`

#### Class: `CompletionsCommand`

```python
class CompletionsCommand(Command):
    name = "completions"
    description = "Generate completion scripts for your shell."
    hidden = True
    SUPPORTED_SHELLS = ("bash", "zsh", "fish")

    def handle(self) -> int: ...
    def render(self, shell: str) -> str: ...
    def render_bash(self) -> str: ...
    def render_zsh(self) -> str: ...
    def render_fish(self) -> str: ...
    def get_shell_type(self) -> str: ...
```

**Command metadata and schema:**
- Registered by `Application.default_commands` under the name `completions`.
- Hidden from normal command listings (`hidden = True`) but directly runnable.
- Positional argument: optional `shell`, described as `The shell to generate the scripts for.`
- Option: repeatable value-taking `--alias`, described as `Alias for the current command.`; `self.option("alias")` returns a list.
- `help` is a non-empty formatted help text explaining that completion scripts are written to stdout and giving install examples for BASH, FISH, ZSH, and custom locations. It uses the standard command help placeholders such as `{script_name}` and `{command_name}`.

#### Execution contract

`handle()` resolves the shell from the optional `shell` argument first; if absent, it calls `get_shell_type()`, which reads `SHELL` and returns the basename (for example `/bin/zsh` -> `zsh`). If `SHELL` is unset, `get_shell_type()` raises exactly:

```text
RuntimeError: Could not read SHELL environment variable. Please specify your shell type by passing it as the first argument.
```

`handle()` validates the resolved shell against `bash`, `zsh`, and `fish`. Invalid values raise `ValueError` with exactly:

```text
[shell] argument must be one of bash, zsh, fish
```

On success, `handle()` writes `self.render(shell)` through `line(...)`, so captured command output is the rendered script text followed by one trailing newline, and returns `0`.

`render(shell)` dispatches exact strings only: `bash` -> `render_bash()`, `zsh` -> `render_zsh()`, `fish` -> `render_fish()`. Direct calls with any other value raise `RuntimeError(f"Unrecognized shell: {shell}")`; this is distinct from `handle()`'s `ValueError` validation path.

### Component: Shared rendering rules

The three renderers require the command to be attached to an `Application`. They use the current input’s `script_name` when available; otherwise they fall back to detecting a caller package name. If no fallback program name can be determined, generation raises `CleoRuntimeError("Can not determine package name")`. The selected program path is normalized with POSIX realpath semantics: the executable basename becomes the script name used in shell commands, while the resolved full path remains available for registration.

Generated scripts use a stable completion-function name based on the normalized executable basename and resolved script path: hyphens in the basename become underscores, non-ASCII-letter/digit/underscore characters are removed, and the name includes the first 16 hexadecimal characters of `md5(resolved_script_path.encode())`, in the form `_{sanitized_name}_{hash}_complete`.

Command enumeration comes from `application.all()`, sorted by `cmd.name or ""`. Include enabled, non-hidden commands with a non-empty name, including visible built-ins such as `help` and `list`; exclude hidden commands such as `completions` itself, disabled commands, and nameless commands. Global options come from `application.definition.options`; command-specific options come from each command’s `definition.options`. Only long option names are emitted, prefixed with `--` where appropriate, and both global and per-command options are sorted by option name.

Descriptions embedded in zsh and fish output are formatter-stripped so visible plain text is used rather than raw Cleo markup. Empty descriptions still produce entries where the shell format requires them; do not drop options or commands solely because their description is empty.

### Component: Shell-specific output contracts

#### Bash

`render_bash()` emits a Bash completion function and `complete -o default -F ...` registration lines for, in this order, the executable basename, the resolved script path, then every `--alias` value. The command word list uses sorted visible command names; names containing spaces are shell-quoted. In the per-command option `case` block, the same quoted command label is used, and `:` characters in emitted option names are escaped as `\:`. Global options are emitted as a single space-separated string such as `--ansi --help --no-ansi --no-interaction --quiet --verbose --version` for the default application definition.

#### Zsh

`render_zsh()` emits a `#compdef {script_name}` header, invokes the completion function once with `"$@"`, and registers `compdef` lines for the resolved script path followed by every `--alias` value. It does **not** add a separate basename registration line beyond the `#compdef` header. Command and option candidates are zsh describe-style quoted entries. Candidate values escape `:` as `\:`, and descriptions escape zsh/shell-special characters after formatter markup is removed. Entries with no description are emitted as bare quoted values without a `:description` suffix.

#### Fish

`render_fish()` emits a helper predicate named from the generated function name, then fish `complete` directives for global options, commands, and command-specific options. `--alias` values are not used for fish registration. The helper’s namespace/command stop-list is the sorted set of first tokens of all emitted commands, including top-level commands and the first token of namespaced commands.

Top-level commands emit direct command completions guarded by the “no subcommand yet” helper condition. A command name containing spaces is split: the first token is emitted as a namespace completion once, and the final token is completed only after that namespace has been seen and none of that namespace’s subcommands has been selected. Options for top-level commands are guarded by “seen this command”; options for namespaced commands are guarded by “seen namespace and seen final subcommand”. Fish descriptions are formatter-stripped and single quotes are escaped as `\'`; empty descriptions are emitted as `-d ''` where option directives require a description field.

## Command discovery and help text

Cleo discovers commands from an `Application`, organizes canonical names and aliases by namespace, and renders stable text help for applications and commands. The user-facing behavior is driven by the built-in `help` and `list` commands, with suggestion-rich errors for unknown commands or namespaces.

### Component: Application command inventory

#### Class: `src.cleo.descriptors.application_description.ApplicationDescription`

This is a supporting descriptor model used by text help/list rendering. It is importable in the source-tree layout as `src.cleo.descriptors.application_description.ApplicationDescription`, but repository tests do not treat it as a top-level public API; document its data contract because renderers consume it.

```python
class ApplicationDescription:
    GLOBAL_NAMESPACE = "_global"
    def __init__(
        self,
        application: Application,
        namespace: str | None = None,
        show_hidden: bool = False,
    ) -> None: ...
```

- If `namespace` is provided, construction resolves it through `application.find_namespace(namespace)` before collecting commands; invalid namespaces therefore surface `CleoNamespaceNotFoundError`.
- `show_hidden` is accepted and stored but does not make hidden commands visible in current behavior: commands with `command.hidden` true, and commands without `command.name`, are skipped.
- Commands are collected from `application.all(resolved_namespace)` and grouped by top-level namespace, using `ApplicationDescription.GLOBAL_NAMESPACE` (`"_global"`) for non-namespaced commands. Namespace groups and command names are sorted alphabetically.

Public data consumed by descriptors:

```python
@property
def commands(self) -> dict[str, Command]: ...

@property
def namespaces(self) -> dict[str, dict[str, str | list[str]]]: ...

def command(self, name: str) -> Command: ...
```

- `src.cleo.descriptors.application_description.ApplicationDescription.commands` contains only canonical command names (`command.name == name`) mapped to their `Command` objects. Aliases are not included as separate canonical entries.
- `namespaces` is a mapping of namespace id to `{"id": <namespace>, "commands": [<name>, ...]}`. The `commands` list contains every displayed name in that namespace, including alias names, after sorting and hidden filtering.
- `command(name)` returns the matching canonical command or alias target. If neither exists, it raises `CleoCommandNotFoundError(name)`.

### Component: Built-in help/list commands and text rendering

`HelpCommand` and `ListCommand` are built-in commands registered by `Application.default_commands`; they delegate to the text descriptor renderer.

- `HelpCommand`: command name `help`; description `Displays help for a command.`; optional argument `command_name` with description `The command name` and default `"help"`. Its help text is:
  `The <info>{command_name}</info> command displays help for a given command:` followed by an example `{command_full_name} list`, then `To display the list of available commands, please use the <info>list</info> command.` It ignores initial validation errors so it can resolve the requested target itself. `handle()` writes one empty line before rendering command help and returns `0`.
- `ListCommand`: command name `list`; description `Lists commands.`; optional argument `namespace` with description `The namespace name`. Its help text explains listing all commands with `{command_full_name}` and listing a namespace with `{command_full_name} test`. `handle()` renders the application description for the optional namespace and returns `0`.

Command help rendering has this observable structure in plain output:

1. Optional leading blank line when invoked through `HelpCommand`.
2. `Description:` section when `command.description` is non-empty, with the description indented by two spaces.
3. `Usage:` section. Usage lines are printed in order: `command.synopsis(True)`, then each alias as its own bare usage line, then each explicit `command.usages` entry. Aliases are not bracketed in command help usage.
4. `Arguments:` and `Options:` sections when the effective definition has entries. Command help merges application-level options before describing the command, so built-in options appear alongside command-local options.
5. `Help:` section only when `command.processed_help` is non-empty and differs from the command description.

`command.processed_help` uses `command.help` or falls back to `description`, and formats `{command_name}`, `{command_full_name}`, and `{script_name}` from the owning application name. In normal application mode, `{command_full_name}` is `<script_name> <command.name>`; in single-command mode it is just `<script_name>`.

Application list rendering begins with `application.help` when non-empty (default plain text: `Console`), then a blank line, then:

```text
Usage:
  command [options] [arguments]

Options:
  -h, --help            Display help for the given command. When no command is given display help for the list command.
  -q, --quiet           Do not output any message.
  -V, --version         Display this application version.
      --ansi            Force ANSI output.
      --no-ansi         Disable ANSI output.
  -n, --no-interaction  Do not ask any interactive question.
  -v|vv|vvv, --verbose  Increase the verbosity of messages: 1 for normal output, 2 for more verbose output and 3 for debug.

Available commands:
```

When a namespace filter is supplied, the final header is `Available commands for the "<namespace>" namespace:`. In unfiltered output, global commands are listed directly under `Available commands:`; non-global namespaces receive a header line ` <namespace>` before their commands. Application listings use canonical command entries, but canonical lines append aliases as `[alias1|alias2] ` before the description. Aliases are not listed as separate commands in the final available-command table unless namespace filtering needs them to resolve back to their canonical command.

Default values are displayed as JSON-like text in `[default: ...]` when non-`None`; empty list defaults are omitted. Option synopses use `--name=NAME` for required values, `--name[=NAME]` for optional values, and append ` (multiple values allowed)` for list-valued options. Options with no shortcut or single-character shortcuts render before options whose shortcut string contains multiple alternatives, which places `-v|vv|vvv, --verbose` after the other built-in application options.

### Component: User-facing not-found errors and suggestions

**Import Path**: `from cleo.exceptions import CleoCommandNotFoundError, CleoNamespaceNotFoundError`

#### Class: `CleoCommandNotFoundError` (`src.cleo.exceptions.CleoCommandNotFoundError`)

```python
class CleoCommandNotFoundError(CleoUserError):
    def __init__(self, name: str, commands: list[str] | None = None) -> None: ...
```

Raised when a command name cannot be resolved. The base message is exactly `The command "{name}" does not exist.`. If `commands` is provided and similar names exist, append two newlines and then either:

```text
Did you mean this?
    <name>
```

or:

```text
Did you mean one of these?
    <name1>
    <name2>
```

`Application.find()` builds command suggestions from command-loader names plus registered non-hidden command and alias names, so hidden commands do not appear in its suggestion list.

#### Class: `CleoNamespaceNotFoundError` (`src.cleo.exceptions.CleoNamespaceNotFoundError`)

```python
class CleoNamespaceNotFoundError(CleoUserError):
    def __init__(self, name: str, namespaces: list[str] | None = None) -> None: ...
```

Raised when no namespace matches. The base message is exactly `There are no commands in the "{name}" namespace.`. If similar namespace names are available, it appends the same two-newline suggestion block format used by command-not-found errors.

### Component: Similar-name suggestion helper

**Import Path**: `from cleo._utils import find_similar_names`

#### Function: `find_similar_names` (`src.cleo._utils.find_similar_names`)

```python
def find_similar_names(name: str, names: list[str]) -> list[str]: ...
```

Returns ordered candidate names for command/namespace suggestions. If `name` contains a space, only candidates that also contain a space are considered. Matching uses a permissive similarity pass plus substring matching, then keeps only candidates whose `SequenceMatcher(None, candidate, name).ratio()` is greater than `0.4`. Returned names are ordered by ascending similarity ratio, with substring position used as a secondary key.

Pinned examples for `names = ["env info", "env use", "env activate", "env remove", "env list"]`:

- `find_similar_names("env add", names)` returns `["env remove", "env activate", "env info", "env list", "env use"]`.
- `find_similar_names("evn add", names)` returns `["env activate", "env use"]`.
- `find_similar_names("env", names)` returns `["env remove", "env info", "env list", "env use"]`.

These suggestion results are consumed by `CleoCommandNotFoundError` and `CleoNamespaceNotFoundError` without adding markup.

## Lazy loading and event hooks

Cleo exposes two extension mechanisms around application execution: commands can be registered through lazy factories, and an application can dispatch command lifecycle events so listeners can inspect IO, skip execution, react to failures, or adjust exit codes.

### Component: Base event object and propagation control

**Import Path**: `from cleo.events.event import Event`

#### Class: `src.cleo.events.event.Event`

**Signature:**
```python
class Event:
    def __init__(self) -> None: ...
    def is_propagation_stopped(self) -> bool: ...
    def stop_propagation(self) -> None: ...
```

`src.cleo.events.event.Event` is the base event object used by the dispatcher. A new event starts with propagation enabled.

- `src.cleo.events.event.Event.is_propagation_stopped(self) -> bool`: returns `False` until propagation has been stopped, then `True`.
- `src.cleo.events.event.Event.stop_propagation(self) -> None`: marks the event as stopped. Dispatchers must not call later listeners for the same event once this flag is set.

### Component: Listener registration and dispatch

**Import Path**: `from cleo.events.event_dispatcher import EventDispatcher`

#### Class: `src.cleo.events.event_dispatcher.EventDispatcher`

**Signature:**
```python
class EventDispatcher:
    def __init__(self) -> None: ...
    def add_listener(self, event_name: str, listener, priority: int = 0) -> None: ...
    def dispatch(self, event: Event, event_name: str | None = None) -> Event: ...
    def get_listener_priority(self, event_name: str, listener) -> int | None: ...
    def get_listeners(self, event_name: str | None = None) -> list | dict[str, list]: ...
    def has_listeners(self, event_name: str | None = None) -> bool: ...
```

`src.cleo.events.event_dispatcher.EventDispatcher` stores listener callables by event name and integer priority. Each listener is called as `listener(event, event_name, dispatcher)`.

- `src.cleo.events.event_dispatcher.EventDispatcher.add_listener(event_name, listener, priority=0) -> None`: registers a listener. Higher priority values run before lower priority values; listeners with the same priority keep registration order. Adding a listener affects subsequent `get_listeners()` and `dispatch()` ordering.
- `src.cleo.events.event_dispatcher.EventDispatcher.dispatch(event, event_name=None) -> Event`: if `event_name` is `None`, uses `type(event).__name__` exactly. Dispatch with no registered listeners is a no-op and returns the same `event` object. Before each listener call, propagation state is checked; once `event.is_propagation_stopped()` is true, remaining listeners are skipped.
- `src.cleo.events.event_dispatcher.EventDispatcher.get_listeners(event_name=None) -> list | dict[str, list]`: with a name, returns that event’s listeners sorted by priority, or `[]` when the event name is unknown. With `None`, returns a mapping of every known event name to its sorted listener list; an empty dispatcher returns `{}`.
- `src.cleo.events.event_dispatcher.EventDispatcher.get_listener_priority(event_name, listener) -> int | None`: returns the registered priority for the matching listener, or `None` if the event name or listener is not registered.
- `src.cleo.events.event_dispatcher.EventDispatcher.has_listeners(event_name=None) -> bool`: with a name, reports whether that event has any listeners; with `None`, reports whether any listeners are registered at all.

### Component: Lazy command factories

**Import Path**: `from cleo.loaders.factory_command_loader import FactoryCommandLoader`

#### Class: `src.cleo.loaders.factory_command_loader.FactoryCommandLoader`

**Signature:**
```python
class FactoryCommandLoader(CommandLoader):
    def __init__(self, factories: dict[str, Callable[[], Command]]) -> None: ...

    @property
    def names(self) -> list[str]: ...

    def has(self, name: str) -> bool: ...
    def get(self, name: str) -> Command: ...
```

`src.cleo.loaders.factory_command_loader.FactoryCommandLoader` maps command names to zero-argument factories returning `Command` instances.

- `src.cleo.loaders.factory_command_loader.FactoryCommandLoader.names -> list[str]`: returns the factory mapping keys as a list, preserving mapping iteration order.
- `src.cleo.loaders.factory_command_loader.FactoryCommandLoader.has(name: str) -> bool`: returns whether `name` is present in the factory mapping.
- `src.cleo.loaders.factory_command_loader.FactoryCommandLoader.get(name: str) -> Command`: invokes and returns the factory for `name`. The loader does not cache created commands; each successful `get()` calls the factory. Missing names raise `CleoCommandNotFoundError(name)`, whose base message is `The command "{name}" does not exist.`

### Component: Application attachment and lazy materialization

`Application` provides the public attachment points for this ability:

```python
@property
def event_dispatcher(self) -> EventDispatcher | None: ...
def set_event_dispatcher(self, event_dispatcher: EventDispatcher) -> None: ...
def set_command_loader(self, command_loader: CommandLoader) -> None: ...
```

- `event_dispatcher` returns the currently configured dispatcher, or `None` before one is set.
- `set_event_dispatcher(...)` stores the dispatcher used for later command execution events.
- `set_command_loader(...)` stores a loader used by command lookup and discovery.

When a command loader is configured, application command lookup materializes lazy commands through the normal `add(command)` path, so the loaded command receives the application and its canonical name and aliases are registered. `Application.has(name)` first checks already registered commands, then asks the loader; if the loader has the name and the loaded command is accepted by `add()`, `has()` returns `True`. `Application.all(namespace=None)` includes already registered commands plus loader-provided commands materialized by loader name; with a namespace, only loader names whose namespace matches are materialized. `Application.find(name)` includes loader-provided names in not-found suggestion candidates. `Application.get(name)` still raises `CleoCommandNotFoundError(name)` if loading succeeded but the command was registered only under a different name than the requested loader key.

### Component: Console event objects and lifecycle

During application command execution, no event objects are created when `event_dispatcher` is `None`; the resolved command is run directly. With a dispatcher configured, command execution uses these exact event-name strings:

- `"console.command"` before the command is run;
- `"console.error"` when an exception is raised by the command event listener phase or by command execution;
- `"console.terminate"` after normal command execution or after error-event processing completes.

Before dispatching `"console.command"`, the application gives listeners best-effort access to parsed input by merging the application definition into the command definition and binding the current input. `CleoError` raised by this pre-bind step is suppressed so listeners can still inspect or alter execution before the command performs final validation.

The pre-command event exposes `command` and `io`, plus `disable_command()`, `enable_command()`, and `command_should_run()`. It starts enabled. If listeners disable it, `command.run(io)` is skipped and the provisional exit code is exactly `113`.

The error event exposes `command`, `io`, `error`, `set_error(error)`, `exit_code`, and `set_exit_code(exit_code)`. Its default `exit_code` is an explicit value set by `set_exit_code()` when present; otherwise it is `error.exit_code` when the current error is a `CleoError` with a non-`None` exit code; otherwise it is `1`. After the error event, an exit code of `0` suppresses re-raising the error. A nonzero exit code leaves the current error to be re-raised after terminate listeners have run.

The terminate event exposes `command`, `io`, `exit_code`, and `set_exit_code(exit_code)`. It receives the current provisional exit code, can replace it, and its final `exit_code` is the value returned by command execution when no error remains to be re-raised. All console event objects also inherit propagation control from `Event`, so listeners can call `stop_propagation()` to prevent later listeners for the same event from running.

## Exception trace rendering

Cleo renders Python exceptions as either short user-facing messages or detailed trace reports with exception metadata, stack-frame previews, relative file paths, syntax-highlighted source snippets, chained-exception context, and recursion compaction.

### Component: Exception trace rendering

**Import Path:** `from cleo.ui.exception_trace.component import ExceptionTrace`

#### Class: `src.cleo.ui.exception_trace.component.ExceptionTrace`

```python
class ExceptionTrace:
    def __init__(self, exception: Exception) -> None: ...
    def ignore_files_in(self, ignore: str) -> ExceptionTrace: ...
    def render(self, io: IO | Output, simple: bool = False) -> None: ...
    @staticmethod
    def _get_relative_file_path(filepath: str) -> Path: ...
```

`src.cleo.ui.exception_trace.component.ExceptionTrace` owns the user-visible formatting for one exception. `render()` accepts either the shared `IO` facade or an output object with `write_line()`, verbosity predicates, and `supports_utf8()`; `Application.render_error()` passes `io.error_output` and chooses `simple = not io.is_verbose() or isinstance(error, CleoUserError)`.

- `src.cleo.ui.exception_trace.component.ExceptionTrace.ignore_files_in(ignore: str) -> ExceptionTrace` stores a regular-expression pattern matched with `re.match()` against each `Frame.filename` while building the verbose stack-trace section. It returns `self`. The filter is bypassed in debug verbosity and never suppresses the final exception summary/snippet, which always uses the last traceback frame.
- `src.cleo.ui.exception_trace.component.ExceptionTrace.render(io, simple=False) -> None` writes to the provided output. With `simple=True` and a non-empty `str(exception)`, output is exactly a leading blank line followed by the message as an `<error>` line; after formatting in a plain buffered output this is `"\n{message}\n"`. If the exception message is empty, simple mode falls back to the detailed report.
- Detailed normal verbosity does **not** include a `Stack trace:` section. Its layout is a blank line, two-space-indented exception class name, blank line, two-space-indented formatted exception message, blank line, `  at {relative_path}:{lineno} in {function}`, then a source window around the failing line. The final snippet uses 4 lines before and 4 lines after the failing line, clipped to file bounds, with snippet lines indented by four spaces.
- Very verbose and debug output prepend a stack section when there is at least one frame before the final traceback frame. The heading is exactly `  Stack trace:` followed by a blank line. Frames are filtered first, then numbered in descending order starting at `len(filtered_frames) - 1`; the final traceback frame is excluded from this stack listing and is still rendered later as the exception summary. Very verbose frame previews show one highlighted source line. Debug frame previews show a 5-line snippet window, 2 lines before and 2 lines after the frame line.
- Repeated recursive frame groups are compacted in the stack section as `...  Previous frame repeated N times` or `...  Previous {count} frames repeated N times` with the same two-space indentation and styled numeric fields in decorated output.
- Chained context exceptions are rendered before the current exception unless context was suppressed. Between previous and current reports the renderer writes a blank line, the exact line `The following error occurred when trying to handle this error:`, and another blank line.
- Exception messages are passed through `Formatter().format(...)`; embedded newlines are preserved and continuation lines are indented with two spaces.
- `src.cleo.ui.exception_trace.component.ExceptionTrace._get_relative_file_path(filepath: str) -> Path` performs string-prefix shortening and then returns `Path(filepath)`: it replaces a current-working-directory prefix plus separator with `""`, and replaces a home-directory prefix plus separator with `~{os.sep}`. It does not require the path to exist and does not use strict path normalization.

### Component: Source highlighting

**Import Path:** `from cleo.ui.exception_trace.component import Highlighter`

#### Class: `src.cleo.ui.exception_trace.component.Highlighter`

```python
class Highlighter:
    def __init__(self, supports_utf8: bool = True) -> None: ...
    def highlighted_lines(self, source: str) -> list[str]: ...
```

`src.cleo.ui.exception_trace.component.Highlighter` returns Cleo formatter-tagged Python source lines for trace snippets.

- `src.cleo.ui.exception_trace.component.Highlighter.highlighted_lines(source: str) -> list[str]` normalizes `\r\n` and `\r` to `\n` and returns a list of formatted lines. Empty source is accepted. When the returned lines are passed through `Formatter().format(...)`, docstring content and line structure round-trip to `source.splitlines()` plus a trailing empty line for a trailing newline.
- Snippet formatting uses right-aligned line numbers with minimum width 3. A marked line uses the arrow `→` when UTF-8 is supported and `>` otherwise, followed by a bold line number; unmarked lines use two leading spaces before the line number. The line-number delimiter is `│` with UTF-8 support and `|` without it.

### Component: Traceback inspection model

**Import Path:** `from cleo.ui.exception_trace.inspector import Inspector`

#### Class: `src.cleo.ui.exception_trace.inspector.Inspector`

```python
class Inspector:
    def __init__(self, exception: BaseException) -> None: ...

    @property
    def exception(self) -> BaseException: ...
    @property
    def exception_name(self) -> str: ...
    @property
    def exception_message(self) -> str: ...
    @property
    def frames(self) -> FrameCollection: ...
    @property
    def previous_exception(self) -> BaseException | None: ...
    def has_previous_exception(self) -> bool: ...
```

`src.cleo.ui.exception_trace.inspector.Inspector` adapts an exception object into renderable metadata.

- `src.cleo.ui.exception_trace.inspector.Inspector.exception` returns the original exception object.
- `src.cleo.ui.exception_trace.inspector.Inspector.exception_name` is always `type(exception).__name__`; for example, a `RecursionError` caught by a broader `except RuntimeError` still reports `"RecursionError"`.
- `src.cleo.ui.exception_trace.inspector.Inspector.exception_message` returns `str(exception)`.
- `src.cleo.ui.exception_trace.inspector.Inspector.frames` lazily builds and caches a list-like `src.cleo.ui.exception_trace.frame_collection.FrameCollection` of `Frame` objects from `exception.__traceback__`, in traceback order from outer call site to inner failing frame.
- `src.cleo.ui.exception_trace.inspector.Inspector.previous_exception` returns `exception.__context__` unless `exception.__suppress_context__` is true, in which case it returns `None`.
- `src.cleo.ui.exception_trace.inspector.Inspector.has_previous_exception()` returns whether `previous_exception` is not `None`.

### Component: Frame model and compaction

**Import Path:** `from cleo.ui.exception_trace.frame import Frame`

#### Class: `src.cleo.ui.exception_trace.frame.Frame`

```python
class Frame:
    def __init__(self, frame_info: inspect.FrameInfo) -> None: ...

    @property
    def frame(self) -> FrameType: ...
    @property
    def lineno(self) -> int: ...
    @property
    def filename(self) -> str: ...
    @property
    def function(self) -> str: ...
    @property
    def line(self) -> str: ...
    @property
    def file_content(self) -> str: ...
```

`src.cleo.ui.exception_trace.frame.Frame` wraps one `inspect.FrameInfo`.

- `src.cleo.ui.exception_trace.frame.Frame.frame`, `src.cleo.ui.exception_trace.frame.Frame.lineno`, `src.cleo.ui.exception_trace.frame.Frame.filename`, and `src.cleo.ui.exception_trace.frame.Frame.function` expose the corresponding frame object, line number, filename, and function name.
- `src.cleo.ui.exception_trace.frame.Frame.line` returns the first `code_context` entry, including its original newline if present, or `""` when no context is available.
- `src.cleo.ui.exception_trace.frame.Frame.file_content` reads the full file as UTF-8 and caches content by filename; it returns `""` for an empty/missing filename or an `OSError` while reading.
- `repr(frame)` is exactly `f"<Frame {filename}, {function}, {lineno}>"`.
- Equality is supported only against another `Frame` and compares `(filename, function, lineno)`. `hash(frame)` is consistent with that same identity tuple.

`src.cleo.ui.exception_trace.frame_collection.FrameCollection` is the list-like return type used by `Inspector.frames`. Its minimal public schema is: it contains `Frame` objects, exposes `compact() -> list[FrameCollection]`, and each returned collection exposes `is_repeated` plus `repetitions`. `src.cleo.ui.exception_trace.frame_collection.FrameCollection.compact` preserves non-repeated frame groups while collapsing repeated recursive sequences; `repetitions` means the stored repeat count minus one, so rendered messages use `repetitions + 1` as the displayed `N` in `Previous ... repeated N times`.

Implement the Python repository from scratch in `/workspace/honcho` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

Honcho is a command-line tool and Python library for running Procfile-based applications locally and exporting those process definitions to service-manager configurations. It is a Python implementation of the Foreman workflow: you describe an application as named process types in a `Procfile`, optionally supply environment variables from one or more `.env` files, and Honcho turns that description into a supervised multi-process runtime.

In day-to-day use, the primary interface is the `honcho` CLI. It can validate a Procfile, start all or selected process types with concurrency and port assignment, and run one-off commands inside the same application environment. Under the hood, Honcho parses Procfiles and env files, expands process groups into concrete instances such as `web.1` or `worker.2`, injects runtime variables like `HONCHO_PROCESS_NAME`, launches subprocesses in parallel, and multiplexes their output into a single timestamped console stream. Its process manager also coordinates shutdown so that when one process exits or a signal is received, the rest of the group is terminated cleanly and then force-killed if needed.

Major repository subsystems include:
- **Procfile and environment handling** for parsing process definitions, `.env` files, concurrency settings, and port allocation.
- **Process supervision and output formatting** for starting subprocesses, tracking lifecycle events, and presenting combined logs.
- **Exporters** for rendering Procfile applications into deployable configurations such as Upstart, runit, and supervisord, with a Jinja2-based template system and entry-point-based extension support.

## Procfile and env parsing

Honcho’s parsing layer converts Procfile text and `.env`-style text into the in-memory inputs used by the CLI and runtime. The public surface for this ability is the `honcho.environ` module: it exposes an ordered `honcho.environ.Procfile`, `honcho.environ.parse_procfile` for process declarations, and `honcho.environ.parse` for environment assignments.

### Component: Public import surface

The direct tested/public import form for all APIs in this section is:

**Import Path**: `from honcho import environ`

Access the symbols as `environ.Procfile`, `environ.parse_procfile`, and `environ.parse`. Direct module imports such as `from honcho.environ import Procfile, parse_procfile, parse` are also valid for the same objects.

### Component: Procfile representation and parsing

#### Class: `honcho.environ.Procfile`

**Import Path**: `from honcho import environ`; access as `environ.Procfile`

```python
class Procfile(object):
    def __init__(self) -> None: ...
    def add_process(self, name: str, command: str) -> None: ...
```

`honcho.environ.Procfile` is a small container for Procfile process types.

**Constructor and attributes:**
- `Procfile()` immediately creates a `processes` attribute.
- `processes` starts empty and behaves as an ordered mapping from process type name to command string.
- Iteration over `processes` preserves the order in which processes were added or parsed.
- The mapping can be compared directly with a plain `dict` for key/value equality.

#### Method: `honcho.environ.Procfile.add_process`

```python
def add_process(self, name: str, command: str) -> None: ...
```

**Parameters:**
- `name`: process type name.
- `command`: command string for that process type.

**Behavior:**
- Adds `name` to `self.processes` with value `command`.
- Does not return a meaningful value.
- Process names must be unique within a single `Procfile`.

**Raises:**
- `AssertionError` if `name` already exists in `self.processes`. The assertion message is exactly `process names must be unique within a Procfile`.

#### Function: `honcho.environ.parse_procfile`

**Import Path**: `from honcho import environ`; access as `environ.parse_procfile`

```python
def parse_procfile(contents: str) -> honcho.environ.Procfile: ...
```

**Parameters:**
- `contents`: complete Procfile text as a single string.

**Returns:**
- A new `honcho.environ.Procfile` containing the valid process declarations found in `contents`.

**Behavior:**
- Parsing is line-based using `contents.splitlines()` semantics, so a final line without a trailing newline is still parsed.
- Accepted Procfile lines have this observable form: `^([A-Za-z0-9_]+):\s*(.+)$`.
  - The line must begin with the process name; leading whitespace prevents a match.
  - Process names may contain ASCII letters, digits, and underscores. They may start with a digit.
  - The colon is required.
  - Whitespace immediately after the colon is skipped.
  - The command must be non-empty and is the remaining text after that optional post-colon whitespace. Shell metacharacters and quotes are preserved as ordinary command text.
- Lines that do not match the accepted form are ignored silently, including comments such as `#commented: command` and names containing invalid leading characters such as `-foo: command`.
- Declaration order is preserved in the returned `Procfile.processes` mapping.
- Duplicate valid process names are delegated to `honcho.environ.Procfile.add_process`, so duplicates raise `AssertionError` with the message `process names must be unique within a Procfile` rather than overwriting an earlier command.

### Component: `.env` assignment parsing

#### Function: `honcho.environ.parse`

**Import Path**: `from honcho import environ`; access as `environ.parse`

```python
def parse(content: str) -> dict: ...
```

**Parameters:**
- `content`: complete `.env`-style text as a single string.

**Returns:**
- A plain `dict` mapping accepted variable names to string values.

**Behavior:**
- Parsing is line-based using `content.splitlines()` semantics, including a final line without a trailing newline.
- Each line is tokenized with POSIX shell-like rules. Quotes are removed according to shell tokenization, and comments/malformed lines may tokenize to too few tokens.
- A line is considered an assignment only when tokenization yields at least three tokens and the second token is exactly `=`.
  - `FOO=bar`, `FOO = bar`, and `FOO =bar` all tokenize as an assignment.
  - Lines with fewer tokens, comments, or a second token other than `=` are ignored silently.
- The variable name is the first token. It is accepted when it has an ASCII identifier prefix matching `[A-Za-z_][A-Za-z_0-9]*` at the start of the token. This is a prefix match, not a required full-token match; names with no such prefix, including names beginning with `-`, digits, or non-ASCII letters, are ignored.
- The value is built by concatenating all tokens after the `=` token with no separator: `''.join(tokens[2:])` as an observable rule. This means unquoted whitespace between value tokens is not reinserted, while quoted whitespace remains part of the tokenized value.
- After token concatenation, two escape spellings are normalized in the final value:
  - the two-character sequence `\n` becomes a newline character;
  - the two-character sequence `\t` becomes a tab character.
- Other escape sequences are not broadly normalized by this parser. For example, a value written as `foo\$bar` remains a string containing the backslash before `$` after parsing.
- Later assignments for the same accepted key overwrite earlier values through normal dictionary assignment.

**Representative results:**
- `FOO=bar` parses as `{'FOO': 'bar'}`.
- `MYVAR='sp ace'` parses as `{'MYVAR': 'sp ace'}`.
- `MYVAR=\"escaped\"` parses as `{'MYVAR': '"escaped"'}`.
- Punctuation and Unicode characters are allowed in values, but variable names without an accepted ASCII identifier prefix are skipped.

### Component: Parsed override keys for downstream consumers

`honcho.environ.parse` treats names such as `PROCFILE` and `PORT` as ordinary environment keys and returns their values as strings. It does not choose a Procfile, coerce `PORT`, apply override precedence, or read multiple env files itself. CLI/runtime helpers consume the parsed dictionary later: they may use `PROCFILE` to select which Procfile to read and `PORT` as an input to port allocation. Env-file reading and missing-file handling are outside these direct parsing APIs; this component’s contract is limited to producing the parsed dictionary and ordered Procfile object described above.

## Process expansion and runtime environment setup

This ability expands parsed Procfile process types into concrete runtime instances. It applies concurrency, creates stable per-instance names, marks selected process groups as quiet, prepares per-process environment mappings, and allocates `PORT` values for the runtime or export layers.

### Component: Expanding Procfile process groups

**Import Path**: `from honcho.environ import expand_processes`

#### Function: `honcho.environ.expand_processes`

**Signature:**
```python
def expand_processes(
    processes: Mapping[str, str],
    concurrency: Optional[Mapping[str, int]] = None,
    env: Optional[Mapping[str, Any]] = None,
    quiet: Optional[Iterable[str]] = None,
    port: Optional[int] = None,
) -> list:
    ...
```

**Return schema:**
Returns a new list of `honcho.environ.ProcessParams` values. `ProcessParams` is a namedtuple-like exported type with fields, in exact order:
```text
name, cmd, quiet, env
```
Callers rely on both positional tuple behavior and attribute access such as `p.name`, `p.cmd`, `p.quiet`, and `p.env`.

**Parameters:**
- `processes`: an ordered mapping of Procfile process type name to command string. The mapping’s iteration order controls both output order and port block assignment.
- `concurrency`: optional mapping of process type name to instance count. If omitted, every process type has count `1`; if provided, it is overlaid on that default so unspecified process types still expand once.
- `env`: optional mapping of environment variables to copy into each expanded process environment. The input mapping is not mutated by `expand_processes`.
- `quiet`: optional collection used for membership checks against original process type names. If omitted, no process type is quiet.
- `port`: optional base port number for allocation.

**Expansion behavior:**
- The flattened output order is deterministic: iterate process types in `processes` order; for each process type, emit instances numbered `1` through its concurrency count before moving to the next process type.
- Each expanded instance name is `"<process_type>.<index>"`, with indexes starting at `1` (for example, `web.1`, `web.2`, `worker.1`).
- The `cmd` field is the original command string from the process mapping; expansion does not rewrite it.
- The `quiet` field is `True` when the original process type name is present in `quiet`, and `False` otherwise. Membership is not checked against expanded names like `web.1`.
- Each returned `ProcessParams` receives its own fresh `env` dictionary. Shared values from the caller’s `env` mapping are copied into each dictionary, so per-instance values such as `HONCHO_PROCESS_NAME` and `PORT` do not alias between returned items.
- A per-instance environment is initialized with `HONCHO_PROCESS_NAME` set to the expanded instance name, then caller-supplied `env` values are copied over it. Therefore, if the caller’s `env` contains `HONCHO_PROCESS_NAME`, that supplied value takes precedence over the generated name.
- If no base port is active, `expand_processes` does not create a `PORT` value on its own. Ordinary `env` values are still copied as provided.
- If `env` contains a non-`None` `PORT`, that value is coerced with `int(...)` and becomes the base port, overriding the explicit `port` argument for direct calls. Normal conversion exceptions from `int(...)` propagate without custom wrapping.
- When a base port is active, each instance receives `PORT` as a string. Within one process type, ports increase by one per instance; after finishing a process type, the base advances by `100` for the next process type. For example, with `port=4000` and concurrency `{"foo": 3, "bar": 2}`, the assigned ports are `foo.1=4000`, `foo.2=4001`, `foo.3=4002`, `bar.1=4100`, and `bar.2=4101`.

### Component: Runtime integration

The startup and export workflows consume the returned `ProcessParams` objects as the bridge between parsed Procfile declarations and runnable process definitions. Startup code merges each `p.env` into a copy of the current OS environment before registering `p.name`, `p.cmd`, and `p.quiet` with the process manager, so `expand_processes` provides the per-instance overlay rather than the entire final child environment.

Direct callers may use `env={"PORT": ...}` to choose the base port inside `honcho.environ.expand_processes`. In the CLI workflows, port selection is normally performed just before expansion: the selected `PORT` value may be removed from the parsed env mapping and passed separately as the `port` argument, which is why CLI-expanded environments still receive allocated string `PORT` values without necessarily retaining the original env-file `PORT` entry.

## Multi-process application startup

The startup workflow is the `honcho start` command: it reads the selected Procfile, loads the application environment, optionally narrows the Procfile to named process types, expands those process types into concrete instances, and runs the resulting stack through one supervisor/manager.

### Component: CLI startup entry point

**Import Path**: `import honcho.command` (access as `honcho.command.command_start`)

#### Function: `honcho.command.command_start`

**Signature:**
```python
def command_start(args): ...
```

**Expected `args` fields:** `app_root`, `env`, `concurrency`, `quiet`, `processes`, and optionally `procfile` and `port` depending on where common options were supplied.

**Ordered behavior contract:**
1. Resolve the Procfile name using this precedence: explicit `args.procfile` when present and not `None`; `PROCFILE` from the selected env file(s); otherwise the literal default `"Procfile"`.
2. Resolve the Procfile path relative to `args.app_root`, then read and parse it through the shared Procfile loader.
   - If the file cannot be opened, raise `honcho.command.CommandError` with exactly `Procfile does not exist or is not a file`.
   - Duplicate valid process names are surfaced as `CommandError` carrying the parser/assertion message, such as `process names must be unique within a Procfile`.
3. Parse concurrency, load env file variables, parse quiet process types, and choose the base port.
4. If `args.processes` is non-empty, build a new ordered process mapping in the same order as the user-supplied names. Every requested name must exist in the Procfile; otherwise raise `CommandError("Process type '{0}' does not exist in Procfile".format(name))`.
5. Expand the selected mapping using the already-loaded env, parsed concurrency, parsed quiet list, and chosen base port.
6. Create one `honcho.manager.Manager`. For each expanded process, copy `os.environ`, then update that copy with the expanded process env so per-process values such as `HONCHO_PROCESS_NAME`, `PORT`, and env-file variables override parent-environment keys. Register the process as `manager.add_process(p.name, p.cmd, quiet=p.quiet, env=e)`; no `cwd` argument is supplied by startup.
7. Call `manager.loop()` and terminate Honcho with `sys.exit(manager.returncode)`. There is no special empty-process case: an empty manager returns immediately, and `sys.exit(None)` has normal Python success-exit semantics.

**Port and env precedence:** startup chooses the base port in this order: CLI `--port`, then `PORT` from parsed env files, then `PORT` from `os.environ`, then `5000`. While making that choice, the `PORT` key is removed from the parsed env mapping and also popped from `os.environ`; the chosen numeric port is passed separately into process expansion rather than being left as a shared env value. Expanded processes then receive string `PORT` values from the expansion rules.

**Output and exit behavior:** `command_start` does not capture child output itself. Output is produced by the managed `Process` objects and formatted through the manager/printer pipeline. The command’s process exit status is the manager return code: in normal operation this is the first stopped child’s return code, unless a signal handler has already set a signal-derived code.

### Component: CLI surface for `start`

**Import Path**: `import honcho.command` (access as `honcho.command.parser_start`)

`parser_start` is the argparse subparser for the `start` task. It is registered under the subcommand name `start` with help text `start the application (or a specific PROCESS)`. Common Honcho options are added to this subparser, so options such as `-e/--env`, `-d/--app-root`, and `-f/--procfile` are accepted either before the subcommand or after `start`.

Startup-specific arguments are:
- `-p` / `--port`: integer starting port, metavar `N`, default suppressed when absent so fallback logic can inspect env variables.
- `-c` / `--concurrency`: string in `process=num,process=num` form.
- `-q` / `--quiet`: comma-separated process type names, metavar `process1,process2,process3`, whose output should be suppressed after expansion.
- `processes`: positional process type names with `nargs='*'`; omitting it starts all Procfile entries, while `honcho start web worker` starts only those process types in that order.

### Component: Manager interaction during startup

**Import Path**: `from honcho.manager import Manager`

#### Class: `honcho.manager.Manager`

**Signature:**
```python
class Manager(object):
    returncode = None
    def __init__(self, printer=None): ...
    def add_process(self, name, cmd, quiet=False, env=None, cwd=None): ...
    def loop(self): ...
```

`Manager` owns the supervised application run. Startup creates exactly one manager, adds every expanded process before the loop begins, then lets `Manager.loop()` coordinate process execution, output, shutdown, and final return code.

#### Method: `Manager.add_process`

**Signature:**
```python
def add_process(self, name, cmd, quiet=False, env=None, cwd=None): ...
```

**Behavior relevant to startup:**
- Registers a `Process`-compatible object without starting it immediately.
- The command string becomes the process `cmd`; the supplied `name`, `quiet`, `env`, and `cwd` values are preserved on the created process object.
- Assigns a non-`None` colour, with different colours for successive processes.
- Updates the attached printer width to at least `len(name)`.
- Returns the created process object.
- Raises `AssertionError` if `name` is reused; the assertion message is `process names must be unique`.

#### Method: `Manager.loop`

**Signature:**
```python
def loop(self): ...
```

**Startup lifecycle contract:**
- Installs `SIGTERM` and `SIGINT` handlers before starting registered children.
- Starts all registered processes in separate multiprocessing wrappers and passes each process an event queue plus `ignore_signals=True`.
- Handles manager events with these user-visible system-channel messages:
  - start: `"{name} started (pid={pid})\n"`
  - stop: `"{name} stopped (rc={returncode})\n"`
  - signal: `"SIGINT received\n"` or `"SIGTERM received\n"`
  - termination: `"sending SIGTERM to {name} (pid {pid})\n"`
  - forced kill: `"sending SIGKILL to {name} (pid {pid})\n"`
- Sets `returncode` from the first observed stop event if it was not already set by a signal handler. Signal return codes are fixed as `SIGINT -> 130` and `SIGTERM -> 143`.
- Once all children have emitted `start` and any one child has emitted `stop`, begins coordinated shutdown of the remaining children with `terminate()`.
- If shutdown has lasted longer than `KILL_WAIT`, where `KILL_WAIT == 5` seconds, escalates to `kill()` for remaining processes.
- Continues forwarding line output that arrives after one process has stopped, until all registered processes have stopped. With no registered processes, it returns immediately.

## Supervised process lifecycle management

`honcho.manager` supervises the set of Procfile processes once they have been expanded: it starts each registered wrapper, consumes lifecycle/output events from a shared queue, emits system lifecycle lines through the configured printer, and coordinates group shutdown when a child exits or Honcho receives a termination signal.

### Component: Process supervisor

#### Class: `honcho.manager.Manager`

**Import Path**: `from honcho.manager import Manager`

**Signature:**
```python
class Manager(object):
    returncode = None
    def __init__(self, printer=None): ...
    def add_process(self, name, cmd, quiet=False, env=None, cwd=None): ...
    def loop(self): ...
    def terminate(self): ...
    def kill(self): ...
```

**Role and initialization:**
- `honcho.manager.Manager` owns all supervised process wrappers for a single run.
- `Manager(printer=None)` creates an `events` attribute as a `multiprocessing.Queue`; child process wrappers publish `Message` objects to this queue and `loop()` consumes it.
- `returncode` is also a class attribute, but each instance resets `self.returncode` to `None` during initialization.
- If `printer` is omitted, the manager creates a `honcho.printer.Printer(sys.stdout)`. If a printer is supplied, that same object is used.
- Regardless of how the printer is supplied, initialization sets `printer.width` to `len('system')` because manager-generated lifecycle lines use the pseudo-process name `system`.
- System lifecycle lines are sent through the same printer path as process output, as `Message(type='line', data=..., name='system', colour=None, time=<current time>)`.
- Shutdown escalation waits `KILL_WAIT = 5` seconds before force-killing remaining children. Signal return-code mapping is `SIGINT -> 130` and `SIGTERM -> 143`.

#### Method: `honcho.manager.Manager.add_process`

**Signature:**
```python
def add_process(self, name, cmd, quiet=False, env=None, cwd=None): ...
```

**Parameters:**
- `name`: unique manager identity for the process and the name used in lifecycle messages.
- `cmd`: shell command string for the underlying `honcho.process.Process`.
- `quiet` (`bool`, default `False`): forwarded to the process wrapper so line output can be suppressed while lifecycle events still occur.
- `env` (default `None`): environment mapping forwarded to the process wrapper.
- `cwd` (default `None`): working directory forwarded to the process wrapper.

**Returns:**
- The created `honcho.process.Process` object, configured with the supplied `cmd`, `name`, `quiet`, `env`, and `cwd`, plus an assigned non-null colour value.

**Raises:**
- `AssertionError` with exact message `process names must be unique` if the same `name` is added more than once.

**Behavior:**
- Registration does not start the child; processes start only when `honcho.manager.Manager.loop` is called.
- Names are the manager’s unique tracking keys for later start, stop, terminate, and kill decisions.
- Each added process receives the next colour from Honcho’s colour generator; successive additions receive distinct colours while the generator has distinct values.
- The bound printer width is updated to `max(current_width, len(name))` so later output aligns with the longest known process name.

#### Method: `honcho.manager.Manager.loop`

**Signature:**
```python
def loop(self): ...
```

**Returns:**
- No explicit return value. After it finishes, inspect `manager.returncode` for the run’s exit status.

**Lifecycle behavior:**
- Installs handlers for `signal.SIGTERM` and `signal.SIGINT`, then starts every registered process wrapper in a separate Python `multiprocessing.Process` named after the managed process.
- Each wrapper is invoked with the shared `manager.events` queue and signal ignoring enabled, so the manager coordinates shutdown for the group.
- With no registered processes, startup leaves the manager in an already-started/already-stopped state and `loop()` returns without requiring any events.
- While running, the manager polls `manager.events` with a short timeout; an empty poll is not an error and the loop continues unless shutdown completion has already been detected.
- Recognized event types are handled as follows:
  - `type == 'line'`: the message is forwarded unchanged to the configured printer.
  - `type == 'start'`: `msg.data['pid']` is recorded for `msg.name`, and the manager emits the system line `"{name} started (pid={pid})\n"`.
  - `type == 'stop'`: `msg.data['returncode']` is recorded for `msg.name`, and the manager emits the system line `"{name} stopped (rc={returncode})\n"`.
- Unknown event types are ignored.
- In normal operation, the first observed stop event sets `manager.returncode`. Later stop events do not overwrite it.
- If a signal handler has already set `manager.returncode` to `130` or `143`, later child stop events do not overwrite that signal-derived status.
- Once all registered processes have reported `start` and at least one has reported `stop`, the manager begins graceful shutdown of the remaining running processes, but it continues consuming the queue and forwarding later line output until every process has a recorded return code.
- If any process is still running more than `KILL_WAIT` seconds after graceful shutdown begins, the manager escalates to forced shutdown.
- `loop()` exits after all managed processes have recorded stop return codes and the event queue polling cycle observes completion.

**Signal handling:**
- On `SIGINT`, the manager emits `"SIGINT received\n"`, sets `returncode` to `130`, and begins graceful shutdown.
- On `SIGTERM`, the manager emits `"SIGTERM received\n"`, sets `returncode` to `143`, and begins graceful shutdown.

### Component: Group shutdown methods

#### Method: `honcho.manager.Manager.terminate`

**Signature:**
```python
def terminate(self): ...
```

**Behavior:**
- Begins graceful shutdown only once per manager instance; repeated calls after the first are no-ops.
- Targets only processes that do not yet have a recorded `returncode`.
- For each targeted process, emits the system line `"sending SIGTERM to {name} (pid {pid})\n"` and sends a platform-appropriate graceful termination signal to that process group or process.

#### Method: `honcho.manager.Manager.kill`

**Signature:**
```python
def kill(self): ...
```

**Behavior:**
- Forcefully stops processes that still do not have a recorded `returncode`.
- For each targeted process, emits the system line `"sending SIGKILL to {name} (pid {pid})\n"` and uses the platform abstraction to force-kill the process group or process.
- Already-stopped processes are skipped by both graceful and forced shutdown, so they are not signaled again.

### Component: Cross-module interaction

`honcho.command.command_start` creates a `Manager`, registers each expanded Procfile instance with `honcho.manager.Manager.add_process`, calls `honcho.manager.Manager.loop`, and exits using `manager.returncode`. The manager expects child wrappers compatible with `honcho.process.Process.run(events, ignore_signals)` and printer objects compatible with `honcho.printer.Printer.write(Message(...))`; lifecycle and child output both flow through that shared `Message`/printer contract.

## Subprocess execution wrapper

This layer is Honcho’s per-process launcher: it wraps one shell command, starts it with merged stdout/stderr, emits lifecycle and output messages for the supervisor, and applies the child-process isolation defaults shared by managed Procfile processes.

### Component: Direct process wrapper

#### Class: `honcho.process.Process`

**Import Path**: `from honcho.process import Process`

**Signature:**
```python
class Process(object):
    def __init__(self, cmd, name=None, colour=None, quiet=False, env=None, cwd=None): ...
```

**Constructor parameters:**
- `cmd`: shell command to execute.
- `name`: optional process name copied onto emitted messages.
- `colour`: optional colour code/label copied onto emitted messages.
- `quiet` (`bool`, default `False`): suppresses output-line messages when true, without suppressing start/stop messages.
- `env`: environment mapping for the child. If omitted, `Process` immediately stores a copy of the current `os.environ`; it is not resolved lazily during `run()`.
- `cwd`: optional working directory passed to the child launcher unchanged.

**Instance state after construction:**
- Public compatibility attributes `cmd`, `name`, `colour`, `quiet`, `env`, and `cwd` reflect the constructor arguments, except that `env=None` becomes an immediate copy of `os.environ`.
- The process also maintains compatibility hooks used by the runtime wrapper: `_child` is initially `None` and later holds the launched child object; `_child_ctor` defaults to Honcho’s subprocess launcher and may be replaced with any constructor accepting `(cmd, env=..., cwd=...)`; `_env` is a replaceable environment/time provider whose `now()` method supplies message timestamps.

#### Method: `honcho.process.Process.run`

**Signature:**
```python
def run(self, events=None, ignore_signals=False): ...
```

**Parameters:**
- `events`: optional queue-like object with a `put(message)` method. If `events is None`, the command still runs to completion, but no messages are emitted, nothing is printed by `Process`, and the method returns `None`.
- `ignore_signals` (`bool`, default `False`): after the child has been created, installs `signal.SIG_IGN` for `SIGINT` and `SIGTERM` in the current wrapper process. This is separate from child session/process-group creation.

**Returns:**
- No explicit return value (`None`). Child status is reported through the final stop message and remains available on the stored child object.

**Lifecycle and child creation contract:**
- `run()` creates the child as `self._child_ctor(self.cmd, env=self.env, cwd=self.cwd)`, stores it on `self._child`, then emits the start message.
- It reads the child’s merged stdout stream line by line until EOF (`b''` from `readline()`), preserving each raw line value exactly as read, including non-UTF-8 bytes.
- After output is exhausted, it closes the child stdout stream, waits for the child to finish, and then emits the stop message.
- Message order is fixed: one `start` message, then zero or more `line` messages in read order, then one `stop` message.

**Message schema:**
When `events` is provided, every emitted item is a `Message`-compatible named tuple with fields:
```text
type, data, time, name, colour
```
The `name` and `colour` fields come from the `Process` instance. The `time` field is obtained from the instance’s replaceable environment/time provider via `now()`.

**Emitted payloads:**
- Start: `type == 'start'`, `data == {'pid': child.pid}`.
- Output line: `type == 'line'`, `data` is the raw line object read from child stdout. These messages are omitted when `quiet=True`.
- Stop: `type == 'stop'`, `data == {'returncode': child.returncode}` after `wait()` has completed.

### Component: Supporting child-launch behavior

`Process` uses a Honcho subprocess launcher by default. It is also reused by one-off command execution, so its observable behavior must allow callers to override foreground I/O and session settings.

**Default launch options:**
- `stdout` defaults to `subprocess.PIPE`.
- `stderr` defaults to `subprocess.STDOUT`, so stderr is merged into stdout for managed process streaming.
- `shell` defaults to `True`.
- `bufsize` defaults to `1`.
- `close_fds` defaults to `not ON_WINDOWS`.

Caller-supplied keyword arguments replace these defaults before platform/session adjustments are applied. A special `start_new_session` keyword is consumed by the launcher and defaults to `True`.

**Platform/session behavior:**
- On Windows, the launcher sets process creation flags for both detached process and new process group (`0x00000008 | 0x00000200`). This Windows isolation branch applies regardless of `start_new_session=False`.
- On non-Windows platforms with `start_new_session=True`, the child is started in a new session/process group: via `start_new_session=True` on Python versions that support it, or the equivalent `os.setsid` pre-exec behavior on older Python.
- On non-Windows platforms with `start_new_session=False`, no additional session/process-group setup is added by the launcher.

### Component: Cross-feature interaction

`honcho.manager.Manager` runs each `honcho.process.Process` wrapper in a separate multiprocessing worker and calls `honcho.process.Process.run(events, True)`, then consumes the resulting `start`, `line`, and `stop` messages. The one-off `honcho run` workflow uses the same launcher with `stdout` and `stderr` overridden to the current terminal streams and `start_new_session=False`, so it bypasses the multiplexed message path while preserving Honcho’s command-launching defaults.

## Formatted multiplexed output

Honcho’s formatted output layer turns per-process line events into a single readable stream: every logical output line receives a timestamp, an aligned process-name prefix, and optional ANSI colour on terminals that report colour-capable TTY behavior.

### Component: Printer messages and line formatting

**Import Path**: `from honcho.printer import Printer, Message`

#### Data structure: `honcho.printer.Message`

`Message` is a namedtuple used by the process and manager layers to communicate printable events.

**Signature:**
```python
Message = namedtuple("Message", "type data time name colour")
```

**Fields required by `Printer.write`:**
- `type`: only `'line'` is accepted by the printer.
- `data`: text or bytes payload to print.
- `time`: object supporting `strftime(format)`.
- `name`: process name string, or `None` for unnamed output.
- `colour`: ANSI colour-code string, or a falsey value for uncoloured output.

#### Class: `honcho.printer.Printer`

**Signature:**
```python
class Printer(object):
    def __init__(self, output=sys.stdout, time_format="%H:%M:%S", width=0): ...
    def write(self, message): ...
```

**Constructor parameters and public attributes:**
- `output`: file-like object with a `write(str)` method. If it has `isatty()` and that method returns `True`, coloured prefixes may be emitted; if `isatty` is missing or false, output is plain text.
- `time_format`: format string passed to `message.time.strftime(...)`; default is `"%H:%M:%S"`.
- `width`: public mutable integer attribute controlling process-name alignment; callers such as the manager update `printer.width` after construction, and subsequent writes use the new value.

The constructor stores `output`, `time_format`, and `width` as public attributes of the same names.

#### Method: `honcho.printer.Printer.write`

**Signature:**
```python
def write(self, message): ...
```

**Returns:**
- `None`; the method writes to `self.output` for side effect.

**Raises:**
- `RuntimeError` when `message.type != 'line'`. The exception message is exactly `Printer can only process messages of type "line"`.

**Formatting contract:**
- The process name is `message.name`, or `""` when `message.name is None`.
- The name is right-padded to `self.width` characters. If the padded name is non-empty, one additional space is appended before the separator.
- The uncoloured prefix is exactly `"{time} {name}| "`, where `time` is `message.time.strftime(self.time_format)` and `name` is the padded/possibly suffixed name described above.
- Bytes payloads are decoded as UTF-8 with replacement for invalid bytes, so invalid byte sequences become `\ufffd` characters rather than raising.
- The payload is split into logical lines using Python `splitlines()` semantics. Each resulting line is emitted separately with its own prefix and a terminating newline. A missing final newline is normalized by adding one; a trailing newline after content does not create an extra blank prefixed line.
- Colour, when enabled, wraps the entire prefix including the trailing `"| "`, not the message body: `"\033[0m\033[{colour}m{prefix}\033[0m" + line + "\n"`.
- Colour is emitted only when the output object reports `isatty() == True` and `message.colour` is truthy. On non-TTY output, the same message is printed without ANSI escape sequences.

**Exact examples with `time == datetime(2012, 8, 11, 12, 42)`:**
- `Printer(output=out).write(Message('line', 'monkeys\n', time, None, None))` writes `12:42:00 | monkeys\n`.
- `Printer(output=out, width=6).write(Message('line', 'giraffe\n', time, None, None))` writes `12:42:00        | giraffe\n`.
- `Printer(output=out).write(Message('line', 'quiescent\n', time, 'Robert Louis Stevenson', None))` writes `12:42:00 Robert Louis Stevenson | quiescent\n`.
- `Printer(output=out, width=6).write(Message('line', 'narcissist\n', time, 'oop', None))` writes `12:42:00 oop    | narcissist\n`.
- For TTY output with `name='foo'` and `colour='31'`, `conflate\n` writes `\033[0m\033[31m12:42:00 foo | \033[0mconflate\n`; the same message on non-TTY output writes `12:42:00 foo | conflate\n`.
- Multiline data such as `one\ntwo\nthree\n` writes `12:42:00 | one\n12:42:00 | two\n12:42:00 | three\n`.

### Component: Colour constants and cyclic process colour assignment

**Import Path**: primary tested/public form is `from honcho import colour`, then access `colour.get_colours()` and `colour.<constant>`. The direct submodule form `from honcho.colour import get_colours` is also valid for the function.

#### Module contract: `honcho.colour`

The `honcho.colour` submodule exposes ANSI colour-code constants as strings. The constants needed for the formatted-output contract include:
- `colour.red == '31'`
- `colour.intense_red == '31;1'`
- `colour.cyan == '36'`
- `colour.intense_cyan == '36;1'`

Other standard and intense colour constants are exposed consistently as string ANSI SGR codes.

#### Function: `honcho.colour.get_colours`

**Signature:**
```python
def get_colours(): ...
```

**Returns:**
- An infinite generator yielding ANSI colour-code strings.

**Behavior:**
- The generator cycles forever through the codes for this sequence of colour names:
  `cyan`, `yellow`, `green`, `magenta`, `red`, `blue`, `intense_cyan`, `intense_yellow`, `intense_green`, `intense_magenta`, `intense_red`, `intense_blue`.
- The yielded values are the module constant values, not the symbolic names. Therefore the first six yielded values are `colour.cyan`, `colour.yellow`, `colour.green`, `colour.magenta`, `colour.red`, and `colour.blue`.
- The sequence does not exhaust; callers can continue assigning colours to arbitrary numbers of processes.

### Component: Manager integration

`honcho.manager.Manager` uses this output layer by creating a colour generator from `honcho.colour.get_colours()` and a `honcho.printer.Printer` when no printer is supplied. It sets the printer width to the length of the system channel name `'system'`, widens that public `width` attribute to fit added process names, assigns each process the next colour code, and forwards `Message(type='line', ...)` instances to `honcho.printer.Printer.write` for final output formatting.

## CLI task surface

Honcho’s CLI surface is the `honcho` console command: it builds the root `argparse` parser, accepts shared application options, dispatches named tasks, reports help/version information, and converts user-facing command errors into process exit status `1`.

### Component: CLI entry point and root parser

**Import Path**: `from honcho.command import main, CommandError` and `import honcho.command` for module-global parser objects.

#### Function: `honcho.command.main`

**Signature:**
```python
def main(argv=None): ...
```

**Parameters:**
- `argv`: optional argument list. When `None`, parsing uses `sys.argv` through `argparse`.

**Parser/dispatch contract:**
- The module-global `honcho.command.parser` is an `argparse.ArgumentParser` with program name `honcho` and description `Manage Procfile-based applications`.
- Subparsers are created with `dest='command'`, and a command is required.
- Valid command names are exactly `check`, `export`, `help`, `run`, `start`, and `version`. `export` is registered on this parser/dispatch surface, with export behavior documented separately.
- After parsing, `main()` validates output encoding and dispatches by the parsed command name, equivalent to calling the handler associated with `args.command`.

**Raises / exits:**
- `argparse` errors and `--help`/`--version` exits are allowed to behave normally via `SystemExit`.
- Only `CommandError` is caught by `main()`. Its string is logged as an error and the process exits with status `1`.
- Handler functions may also call `sys.exit(...)` with their own return codes.

#### Class: `honcho.command.CommandError`

**Signature:**
```python
class CommandError(Exception): ...
```

A plain `Exception` subclass with no extra fields or formatting behavior. It represents CLI-level user errors such as an unreadable Procfile or an unknown process type.

#### Output encoding check

Before running a handler, the CLI checks `sys.stdout`. If stdout is not a TTY, no warning is emitted. If stdout is a TTY and its encoding is missing or not UTF-8, a warning is emitted through logging with this text:

```text
Your terminal is not configured to receive UTF-8 encoded text. Please adjust your locale settings or force UTF-8 output by setting PYTHONIOENCODING="utf-8".
```

### Component: common parser options and defaults

The root parser receives real defaults; task subparsers that use common options suppress their defaults so the same option may be supplied either before or after the subcommand without losing the root default.

Common options are added to the root parser and to `parser_check`, `parser_export`, `parser_run`, and `parser_start`:
- `-e/--env`: comma-separated environment file list; parser-level default is `.env`; help text is `environment file[,file] (default: .env)`.
- `-d/--app-root DIR`: Procfile/application root; parser-level default is `.`; help text is `procfile directory (default: .)`.
- `-f/--procfile FILE`: explicit Procfile path; when absent, Procfile selection falls back to env/default rules; help text is `procfile path (default: Procfile)`.
- `-v/--version`: argparse version action with output formatted as `%(prog)s <honcho.__version__>`.

The `parser_help` and `parser_version` subparsers do not receive these common options. The module also exposes `parser_run`, `parser_start`, `parser_check`, `parser_help`, and `parser_version` as task parser objects.

### Component: Procfile, environment, and option resolution behavior

These support behaviors shape the observable CLI result:

- Procfile path resolution reads the selected env file(s) independently, consumes `PROCFILE` from that parsed mapping, then chooses in this order: explicit `args.procfile` when the attribute exists and is not `None`; env-file `PROCFILE`; otherwise the literal `Procfile`.
- Procfile loading reads the resolved file and parses it. If the file cannot be opened, it raises `CommandError('Procfile does not exist or is not a file')`. Duplicate process-name assertions from Procfile parsing are wrapped as `CommandError` with the original assertion message.
- Environment loading expects `env` to already be a comma-separated string from the parser. It splits on commas, strips whitespace from each filename, reads files relative to `app_root`, ignores missing/unreadable files, concatenates readable contents with newlines, and parses the result as Honcho env syntax.
- Port resolution is destructive: it removes `PORT` from both the parsed env mapping passed to it and from `os.environ` before applying precedence. The chosen base port is `args.port` if the `port` attribute exists, otherwise env-file `PORT` converted with `int(...)`, otherwise OS `PORT` converted with `int(...)`, otherwise `5000`.
- Concurrency parsing returns a mapping whose missing keys default to `1`. A non-empty description is split on commas and then on the first `=`, with the value converted by `int(...)`; malformed items propagate the raw split/int conversion errors rather than becoming `CommandError`.
- Quiet parsing returns `[]` when unset, otherwise the comma-split list of process type names.

### Component: user-facing task handlers

#### Function: `honcho.command.command_check`

**Signature:**
```python
def command_check(args): ...
```

Loads the selected Procfile and, on success, logs an INFO message to the configured logger:

```text
Valid procfile detected ({names})
```

`{names}` is the comma-and-space joined process type names in Procfile order, for example `foo, bar, baz`. The function returns normally on success; it does not call `sys.exit(0)` or write the message to stdout.

#### Function: `honcho.command.command_start`

**Signature:**
```python
def command_start(args): ...
```

Implements `honcho start`. The `parser_start` help string is `start the application (or a specific PROCESS)` and it accepts:
- `-p/--port N` with help `starting port number (default: 5000)`;
- `-c/--concurrency process=num,process=num` with help `the number of each process type to run.`;
- `-q/--quiet process1,process2,process3` with help `process names for which to suppress output`;
- positional `processes` with `nargs='*'` and help `process(es) to start (default: all processes)`.

It reads the Procfile, environment, concurrency, quiet list, and port, then starts all Procfile processes or only the named subset. If a requested process type is absent, it raises `CommandError("Process type '{0}' does not exist in Procfile".format(name))`. Each expanded process environment is merged over a copy of `os.environ`, registered with the process manager, and the CLI exits with `sys.exit(manager.returncode)` after the manager loop completes.

#### Function: `honcho.command.command_run`

**Signature:**
```python
def command_run(args): ...
```

Implements `honcho run`. The `parser_run` help string is `run a command using your application's environment`, and its command arguments are captured as `argv` with `nargs=argparse.REMAINDER` and help `command to run`.

It updates `os.environ` with the loaded env files, strips one leading literal `--` from the remainder when present, and does not otherwise require the remainder to be non-empty. On Windows the command is passed as the argument list; elsewhere it is converted to a shell command string by shell-quoting each argument and joining with spaces. The child is launched with direct stdout/stderr passthrough and `start_new_session=False`; the parent ignores `SIGINT`, waits, and exits with the child return code.

#### Function: `honcho.command.command_help`

**Signature:**
```python
def command_help(args): ...
```

Implements `honcho help [task]`. With no task it behaves like `honcho --help`; with a task it behaves like `honcho TASK --help`. Help text and exit status are therefore standard `argparse` behavior, normally printing help and raising `SystemExit(0)`.

#### Function: `honcho.command.command_version`

**Signature:**
```python
def command_version(args): ...
```

Implements the `version` subcommand, whose parser help string is `display honcho version`. It prints to stdout using `print`, including the trailing newline, in this exact format:

```text
{parser.prog} {honcho.__version__}
```

For the default CLI this is `honcho <version>`. The function returns normally after printing.

## One-off command execution

`honcho run` executes exactly one arbitrary command inside Honcho’s loaded application environment. It does not start Procfile processes, does not create a manager/printer session, and does not read or validate a Procfile; the command line after `run` is treated as the command to execute, not as a Procfile process name.

### Component: public CLI contract for `run`

**Import Path**: `from honcho.command import command_run, parser_run`

#### Function: `honcho.command.command_run`

**Signature:**
```python
def command_run(args): ...
```

**Parameters:**
- `args`: parsed argparse namespace. For the normal CLI path it must provide `app_root`, `env`, and `argv`.

**Behavior:**
- Loads environment variables from the selected env file list and merges them into the current process environment with `os.environ.update(...)` before spawning the child.
  - This is a global parent-process mutation, not an explicit `env=` mapping passed only to the child.
  - The same `.env` parsing rules used elsewhere in Honcho apply: valid assignments are parsed by the shared environment parser, malformed lines are ignored, and parsed values override existing keys when `os.environ.update(...)` is applied.
- Env files are resolved relative to `args.app_root`. `args.env` is a comma-separated list; file names are stripped of surrounding whitespace, readable file contents are concatenated in list order with newlines, missing files are ignored, and the concatenated text is parsed once.
- Takes `args.argv` as the argparse remainder for the command. If the first token is exactly `"--"`, that single separator token is removed before execution.
- Performs no Honcho-level validation for a missing command. If the final remainder is empty, `command_run` still proceeds to subprocess launch with the platform-specific empty command representation, leaving any resulting behavior or error to the subprocess/OS layer.
- Builds the command object by platform:
  - On non-Windows platforms, each remaining argument is shell-quoted and the results are joined with a single space, equivalent to `' '.join(shellquote(arg) for arg in argv)`.
  - On Windows, the remaining argument list is passed through unchanged as the command object.
- Launches the command as a foreground one-off subprocess with direct stdout and stderr passthrough to `sys.stdout` and `sys.stderr`. It opts out of the subprocess wrapper’s default Unix new-session behavior by passing `start_new_session=False`.
- Does not pass an explicit `env` keyword to the subprocess constructor; the child inherits the already-mutated process environment.
- After the subprocess object has been created, installs `SIGINT` ignore handling in the Honcho parent process, then waits for the child to finish.
- Terminates Honcho with `sys.exit(p.returncode)`, so the CLI exit status is the child process return code.

**Raises / exits:**
- Does not raise `CommandError` for absent Procfiles or absent command arguments.
- Exits via `SystemExit` with the child return code after the child has completed.

#### Parser object: `honcho.command.parser_run`

`parser_run` is the argparse subparser registered for the `run` task.

**CLI surface:**
- Subcommand name: `run`
- Help text: `run a command using your application's environment`
- Positional remainder:
```python
parser_run.add_argument('argv', nargs=argparse.REMAINDER, help='command to run')
```

**Common-option behavior:**
- The root `honcho` parser defines common options with real defaults: `--env` defaults to `.env`, `--app-root` defaults to `.`, and `--procfile` is optional.
- Subparsers, including `parser_run`, also accept the same common options but use suppressed defaults for those options. This preserves the effective values already supplied on the root parser while still allowing options such as `-e`, `-d`, `-f`, and `-v` to appear either before or after `run`.
- `--procfile`/`-f` is accepted for consistency with shared CLI options, but `command_run` ignores it and never opens a Procfile.

### Component: execution dependencies used by `run`

The one-off command path depends on shared Honcho components but exposes only a narrow behavior contract:

- **Environment loading:** `run` uses the same env-file loader and parser as the rest of the CLI. Multiple comma-separated env files are merged by concatenating their contents before parsing; later assignments in the concatenated content naturally override earlier ones when parsed into the final mapping.
- **Subprocess launching:** `run` reuses Honcho’s subprocess wrapper for shell execution, but in foreground mode: stdout and stderr are connected directly to the current streams, the command is not routed through Honcho’s multiplexed `Printer`, and `start_new_session=False` prevents the usual Unix session detachment used for supervised Procfile processes.
- **No manager lifecycle:** `run` does not call process expansion, does not add processes to `Manager`, does not allocate `PORT` values, and does not emit Honcho-formatted lifecycle lines. Its observable output is the child command’s own stdout/stderr, plus normal argparse or interpreter errors when argument parsing or subprocess creation fails.

## Service configuration export

`honcho export` turns a parsed Procfile plus loaded environment into expanded process descriptors, then renders those descriptors through a selected service-manager exporter and writes the resulting files to a target directory.

### Component: CLI export command

**Import Path**: `import honcho.command` (access `honcho.command.command_export` and `honcho.command.parser_export`)

#### Function: `honcho.command.command_export`

**Signature:**
```python
def command_export(args): ...
```

**Parameters:**
- `args`: an `argparse.Namespace` produced by `parser_export`. The command expects `app`, `app_root`, `env`, `procfile` when supplied, `log`, `port` when supplied, `concurrency`, `format`, `location`, `shell`, `user`, and `template_dir`.

**Returns:**
- No explicit return value. On success it completes normally; unlike `start` and `run`, it does not call `sys.exit(0)` itself.

**Behavior:**
- If `args.log` is exactly `"/var/log/APP"`, it is replaced in place with `"/var/log/{args.app}"` before rendering.
- Procfile selection follows the normal CLI rules: explicit `--procfile`, then `PROCFILE` from env files, then `"Procfile"`.
- Environment files are read relative to `args.app_root`; concurrency is parsed from `process=num,process=num`; and the base port is resolved as CLI `--port`, then env-file `PORT`, then OS `PORT`, then `5000`.
- Port resolution removes `PORT` from the parsed env mapping before process expansion. Therefore exported per-process environments contain the computed per-instance `PORT` assigned by `expand_processes`, not the original env-file `PORT` value as an additional unmodified variable.
- Processes are expanded with `honcho.environ.expand_processes(procfile.processes, concurrency=..., env=..., port=...)`, so export uses the same process names, `HONCHO_PROCESS_NAME`, concurrency, and port allocation rules as runtime startup.
- The exporter class is loaded from `honcho.command.export_choices[args.format].load()` and instantiated as `export_ctor(template_dir=args.template_dir)`.
- The render context contains exactly these core keys: `app`, `app_root` as an absolute path, `log`, `shell`, and `user` where `user` defaults to `args.app` when `args.user` is falsey.
- The destination directory is created if absent. Each returned `File` is written under `args.location` using its relative `name`; the command logs `Writing '%s'` with the full output path before writing. Files with `executable=True` are chmodded to `0o755` after writing.
- Directory creation failures log `Could not create export directory` and raise `CommandError(original_os_error)`. File write failures log `Could not write to export file` and raise `CommandError(original_io_error)`.

#### CLI parser: `honcho.command.parser_export`

**Signature:**
```python
parser_export = argparse.ArgumentParser(...)
```

`parser_export` implements:
```text
honcho export [common options] [export options] FORMAT LOCATION
```
It includes the common Honcho flags `-e/--env`, `-d/--app-root`, `-f/--procfile`, and `-v/--version`, so those options are accepted on the `export` subcommand as well as at the top level.

Export-specific options are:
- `-a, --app APP`: app name, default `BASENAME` where `BASENAME` is the basename of the current working directory at import time.
- `-l, --log DIR`: log directory, default `"/var/log/APP"`.
- `-p, --port N`: integer starting port number.
- `-c, --concurrency process=num,process=num`: per-process scaling descriptor.
- `-u, --user`: service user; rendering receives the app name when this is omitted.
- `-s, --shell`: shell used by templates, default `"/bin/sh"`.
- `-t, --template-dir DIR`: custom template directory, default `None`.
- `FORMAT`: one of `sorted(export_choices.keys())`.
- `LOCATION`: output directory.

`export_choices` is built from the `honcho_exporters` setuptools entry-point group. The built-in registrations are `runit=honcho.export.runit:Export`, `supervisord=honcho.export.supervisord:Export`, and `upstart=honcho.export.upstart:Export`.

### Component: export base contracts

**Import Path**: `from honcho.export.base import BaseExport, File, dashrepl, percentescape`

If `jinja2` cannot be imported when `honcho.export.base` is imported, the module prints guidance about installing `honcho[export]` to stderr and exits the process with status `1`.

#### Class: `honcho.export.base.BaseExport`

**Signature:**
```python
class BaseExport(object):
    def __init__(self, template_dir=None, template_env=None): ...
    def get_template(self, path): ...
    def get_template_loader(self): ...
    def render(self, processes, context): ...
```

**Constructor behavior:**
- If `template_env` is provided, it is stored as the template environment and no loader is created.
- Else if `template_dir` is provided, the exporter builds a filesystem template loader from a one-element list containing that directory, then creates the default Jinja2 environment from that loader.
- Else it calls `self.get_template_loader()` and creates the default Jinja2 environment from that loader.
- The default environment registers filters named `shellquote`, `dashrepl`, and `percentescape`.

**Methods:**
- `get_template(path)` delegates to the configured template environment’s `get_template(path)` and returns that template object.
- `get_template_loader()` is an abstract extension point and raises `NotImplementedError("You must implement a get_template_loader method.")` on `BaseExport` itself.
- `render(processes, context)` is an abstract extension point and raises `NotImplementedError("You must implement a render method.")` on `BaseExport` itself.

#### Class: `honcho.export.base.File`

**Signature:**
```python
class File(object):
    def __init__(self, name, content, executable=False): ...
```

A `File` is the value object returned by exporters. The constructor stores the three same-named instance attributes:
- `name`: relative output path.
- `content`: text content to write.
- `executable`: boolean controlling whether the CLI applies mode `0o755`; default `False`.

#### Functions: `dashrepl` and `percentescape`

**Signatures:**
```python
def dashrepl(value): ...
def percentescape(value): ...
```

- `dashrepl(value)` replaces every non-word character (`\W` with Unicode-aware matching) with `-`. Examples: `dashrepl('foo.1') == 'foo-1'`, `dashrepl('foo_bar_baz') == 'foo_bar_baz'`, `dashrepl('foo!bar:baz') == 'foo-bar-baz'`; Unicode word characters are preserved while punctuation is replaced.
- `percentescape(value)` doubles every percent sign with `value.replace('%', '%%')`. Examples: `percentescape('foo name.%h') == 'foo name.%%h'` and `percentescape('foo%%bar') == 'foo%%%%bar'`.

### Component: built-in exporter classes

Each built-in exporter subclasses `BaseExport`, accepts the inherited constructor `Export(template_dir=None, template_env=None)`, and returns or yields `File` objects from `render(processes, context)`.

#### Class: `honcho.export.supervisord.Export`

**Import Path**: `from honcho.export.supervisord import Export`

**Signature:**
```python
class Export(BaseExport):
    def render(self, processes, context): ...
```

Renders a single supervisord configuration file. `render` mutates the passed `context` by inserting `context['processes'] = processes`, renders the built-in `supervisord.conf` template, and returns a one-element list containing `File("{app}.conf", rendered_content)`. The supervisord template uses `dashrepl` for program/log names and `percentescape` where supervisord treats `%` specially.

#### Class: `honcho.export.upstart.Export`

**Import Path**: `from honcho.export.upstart import Export`

**Signature:**
```python
class Export(BaseExport):
    def render(self, processes, context): ...
```

Renders Upstart files as a generator. It yields:
- a master file named `"{app}.conf"` rendered with the original context;
- one process-group file named `"{app}-{group}.conf"` rendered with a copied context plus `group_name`;
- one per-process file named `"{app}-{dashrepl(process.name)}.conf"` rendered with a copied context plus `group_name` and `process`.

The group key is the part of `p.name` before the first dot. Grouping uses adjacent grouping semantics, so callers should provide expanded processes in group-contiguous order when same-type instances are intended to share one group file. Upstart process files include one `env KEY=value` line per process environment item, with values shell-quoted by the template.

#### Class: `honcho.export.runit.Export`

**Import Path**: `from honcho.export.runit import Export`

**Signature:**
```python
class Export(BaseExport):
    def render(self, processes, context): ...
```

Renders runit service directories as a generator. For each process `p`, it builds a service directory name `"{app}-{dashrepl(p.name)}"`, copies the base context, and adds `process: p` for template rendering. It yields one envdir file for every `p.env.items()` entry at `<service>/env/<KEY>` with the raw value as `content`, plus executable `<service>/run` and `<service>/log/run` files rendered from the runit templates.

For example, app `elephant` and process `web.1` produce paths such as `elephant-web-1/env/FOO`, `elephant-web-1/run`, and `elephant-web-1/log/run`.

## Exporter templates and extension points

Honcho’s exporter layer is a Jinja2-backed extension framework: it turns expanded Procfile process descriptors into iterable `File` outputs, allows built-in templates to be replaced with a custom template directory, and exposes exporter classes through the `honcho_exporters` entry-point group.

### Component: Base exporter API and shared filters

#### Class: `honcho.export.base.BaseExport`

**Import Path**: `from honcho.export.base import BaseExport`

**Signature:**
```python
class BaseExport(object):
    def __init__(self, template_dir=None, template_env=None): ...
    def get_template(self, path): ...
    def get_template_loader(self): ...
    def render(self, processes, context): ...
```

`honcho.export.base.BaseExport` is the superclass for built-in and third-party exporters.

**Constructor behavior:**
- If `template_env` is not `None`, it is stored directly as `self._template_env`; no loader is created and no default filters are registered by the constructor.
- Else if `template_dir` is not `None`, the loader is `jinja2.FileSystemLoader([template_dir])`. The directory is passed as a one-element list.
- Else the loader comes from `self.get_template_loader()`.
- In loader-based paths, the template environment is created as `jinja2.Environment(loader=loader)` and registers exactly these filters: `shellquote`, `dashrepl`, and `percentescape`.

**Methods:**
- `honcho.export.base.BaseExport.get_template(path)` delegates to `self._template_env.get_template(path)` and returns that template object.
- `get_template_loader()` is an extension point and, on `BaseExport` itself, raises `NotImplementedError("You must implement a get_template_loader method.")`.
- `render(processes, context)` is an extension point and, on `BaseExport` itself, raises `NotImplementedError("You must implement a render method.")`.

If Jinja2 cannot be imported while loading `honcho.export.base`, importing the module prints installation guidance for `honcho[export]` to stderr and terminates with exit status `1`.

#### Returned file object contract: `honcho.export.base.File`

Exporter `render()` implementations must return or yield `File` objects consumable as an iterable. A `File` has public attributes `name`, `content`, and `executable`, corresponding to `File(name, content, executable=False)`. `name` is a relative output path, `content` is the text to write, and `executable` controls whether the export command applies executable mode.

#### Function: `honcho.export.base.dashrepl`

**Import Path**: `from honcho.export.base import dashrepl`

**Signature:**
```python
def dashrepl(value): ...
```

`honcho.export.base.dashrepl` replaces every non-word character matched by Unicode-aware `\W` with `-`. Examples: `dashrepl('foo.1') == 'foo-1'`, `dashrepl('foo_bar_baz') == 'foo_bar_baz'`, and `dashrepl('foo!bar:baz') == 'foo-bar-baz'`.

#### Function: `honcho.export.base.percentescape`

**Import Path**: `from honcho.export.base import percentescape`

**Signature:**
```python
def percentescape(value): ...
```

`honcho.export.base.percentescape` doubles percent signs with string replacement. Examples: `percentescape('foo') == 'foo'`, `percentescape('foo name.%h') == 'foo name.%%h'`, and `percentescape('foo%%bar') == 'foo%%%%bar'`.

### Component: Built-in exporters

All built-in exporter classes inherit `honcho.export.base.BaseExport`, so `template_dir` overrides their package template loader through the base constructor. They consume the expanded process objects produced by the export workflow; those objects expose fields such as `name`, `cmd`, and `env`.

#### Class: `honcho.export.runit.Export`

**Import Path**: `from honcho.export.runit import Export`

**Signature:**
```python
class Export(BaseExport):
    def __init__(self, template_dir=None, template_env=None): ...
    def render(self, processes, context): ...
```

The default loader is `jinja2.PackageLoader(__name__, 'templates/runit')`.

**Method: `honcho.export.runit.Export.render`**
- Requires each process to expose at least `name`, `env`, and, for the default templates, `cmd`.
- Requires `context['app']`; default templates also use `app_root`, `log`, `shell`, and `user`.
- Returns a generator/iterable of `File` objects.
- For each process in incoming order, it creates a shallow copy of `context`, adds `process`, and does not mutate the caller’s original context for per-process rendering.
- The service directory is `"{app}-{dashrepl(process.name)}"`.
- Per process, yielded files are ordered as: one env file for each `p.env.items()` entry in mapping iteration order at `<service>/env/<KEY>` with raw value content; then `<service>/run` with `executable=True`; then `<service>/log/run` with `executable=True`.

#### Class: `honcho.export.supervisord.Export`

**Import Path**: `from honcho.export.supervisord import Export`

**Signature:**
```python
class Export(BaseExport):
    def __init__(self, template_dir=None, template_env=None): ...
    def render(self, processes, context): ...
```

The default loader is `jinja2.PackageLoader(__name__, 'templates/supervisord')`.

**Method: `honcho.export.supervisord.Export.render`**
- Requires `context['app']`; default templates also use `app_root`, `log`, `shell`, and `user`.
- Default templates expect each process to expose `name`, `cmd`, and `env`.
- Mutates the caller-provided `context` dict in place by inserting `context['processes'] = processes` before rendering.
- Loads `supervisord.conf` and returns a concrete one-element `list` containing `File("{app}.conf", rendered_content)`.

#### Class: `honcho.export.upstart.Export`

**Import Path**: `from honcho.export.upstart import Export`

**Signature:**
```python
class Export(BaseExport):
    def __init__(self, template_dir=None, template_env=None): ...
    def render(self, processes, context): ...
```

The default loader is `jinja2.PackageLoader(__name__, 'templates/upstart')`.

**Method: `honcho.export.upstart.Export.render`**
- Requires `context['app']`; default templates also use `app_root`, `log`, `shell`, and `user`.
- Requires each process to expose `name`; default process templates also use `cmd` and `env`.
- Returns a generator/iterable of `File` objects.
- Yields the master file first: `File("{app}.conf", ...)`, rendered with the original context.
- Groups are formed from contiguous runs in the incoming process order using the prefix before the first dot in `p.name.split('.')[0]`. The exporter does not sort or globally merge separated runs with the same prefix.
- For each contiguous group, it yields the group master file `"{app}-{group}.conf"`, rendered with a shallow context copy plus `group_name`; then yields each process file in that group as `"{app}-{dashrepl(process.name)}.conf"`, rendered with a shallow context copy plus `group_name` and `process`.

### Component: Plugin discovery and custom templates

The package registers built-in exporters under the `honcho_exporters` entry-point group as `runit=honcho.export.runit:Export`, `supervisord=honcho.export.supervisord:Export`, and `upstart=honcho.export.upstart:Export`. At runtime, the export command discovers that group, loads the selected entry point, and instantiates the exporter as `export_ctor(template_dir=args.template_dir)`. Third-party exporters should therefore provide a compatible constructor, implement `get_template_loader()` and `render(processes, context)`, and produce iterable `honcho.export.base.File` outputs with the schema described above.

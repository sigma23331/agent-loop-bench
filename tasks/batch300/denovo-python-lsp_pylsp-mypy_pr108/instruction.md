Implement the Python repository from scratch in `/workspace/pylsp-mypy` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pylsp-mypy` is a `python-lsp-server` plugin that brings `mypy` type checking into the Language Server Protocol workflow used by editors and IDEs. Installed into the same Python environment as `pylsp`, it registers LSP hooks for linting, settings discovery, and code actions so that mypy results appear as editor diagnostics rather than as a separate command-line step.

The repository is primarily a plugin package, not a standalone application. Its main job is to translate workspace and document state into mypy runs, resolve the right configuration files, and convert mypy output into LSP diagnostics and quick fixes. Users interact with it through their editor’s `pylsp` integration and through plugin configuration in `pyproject.toml`, legacy `pylsp-mypy.cfg`, or LSP-provided settings.

Major workflows include:
- **Workspace configuration discovery**: locating plugin settings and applicable mypy configuration files by searching the workspace, parent directories, optional subpaths, and mypy’s default user config locations.
- **On-demand type checking**: running `mypy` or `dmypy` for the current document, with support for strict mode, follow-imports behavior, command-line overrides, and optional custom executables.
- **Editor-friendly diagnostics**: supporting live checks for unsaved buffers via shadow files, caching the last diagnostics when live mode is off, filtering results to the active file, and surfacing mypy stderr as LSP diagnostics.
- **Quick fixes for ignores**: offering LSP code actions that append targeted `# type: ignore[...]` comments based on current mypy error codes.

## PYLSP mypy integration

`pylsp-mypy` integrates with `python-lsp-server` as a plugin module: PYLSP loads the module, discovers its hook implementations, initializes workspace settings, then uses the same module for mypy lint diagnostics and ignore-code quick fixes.

### Component: PYLSP plugin module registration

The package must expose a `pylsp` entry point named `pylsp_mypy` that targets the module `pylsp_mypy.plugin`:

```ini
[pylsp]
pylsp_mypy = pylsp_mypy.plugin
```

That module is the public hook surface for the plugin. It contains hook implementations for:
- `pylsp_settings`: workspace settings/bootstrap hook, documented below.
- `pylsp_lint`: lint hook that later reads `config.plugin_settings("pylsp_mypy")` and returns mypy diagnostics.
- `pylsp_code_actions`: code-action hook that later returns mypy-related quick fixes.

All three hook functions should be decorated with PYLSP’s hook registration decorator (`pylsp.hookimpl`) so plugin discovery treats them as LSP hook implementations. The detailed linting and code-action behavior belongs to their respective ability sections; this integration section establishes that they live on the registered `pylsp_mypy.plugin` module.

### Component: Settings/bootstrap hook

#### Function: `pylsp_mypy.plugin.pylsp_settings`

**Import Path**: primary tested form: `from pylsp_mypy import plugin`, then call `plugin.pylsp_settings(...)`. Also supported: `from pylsp_mypy.plugin import pylsp_settings`.

**Signature:**
```python
@hookimpl
def pylsp_settings(config: Config) -> dict[str, dict[str, dict[str, str]]]: ...
```

**Parameters:**
- `config` (`pylsp.config.config.Config`-compatible object): must provide a `_root_path` attribute containing the workspace root path. This hook uses that root for workspace-local bootstrap/discovery; it does not obtain its initial configuration through `config.plugin_settings(...)`.

**Returns:**
A nested PYLSP settings payload under the plugin namespace:

```python
{"plugins": {"pylsp_mypy": plugin_settings}}
```

`plugin_settings` is the settings mapping discovered for that workspace. Although the source annotation is narrow, runtime values in this mapping may be booleans, strings, lists, or other configuration values accepted by the plugin. When no workspace plugin configuration is found, the exact returned payload is:

```python
{"plugins": {"pylsp_mypy": {}}}
```

**Raises:**
- No plugin-specific exception is raised by the settings hook for normal empty-workspace discovery. Errors from malformed or obsolete configuration files may propagate from the workspace-discovery layer.

**Notes (Logic & Behavior):**
- The namespace key is exactly `pylsp_mypy` with an underscore. Later hook execution relies on PYLSP storing this payload so that `config.plugin_settings("pylsp_mypy")` returns the effective plugin settings.
- The hook performs workspace bootstrap/discovery from `config._root_path` and seeds per-workspace state used by later lint runs, including mypy configuration resolution. The detailed file-search rules and caches are part of the workspace-configuration discovery behavior, not additional public API for this integration hook.
- The hook returns only the discovered workspace configuration payload. Live editor/client settings are read later by the lint hook through the `pylsp_mypy` plugin namespace.
- Legacy names such as `mypy-ls` and `mypy_ls` are not the runtime namespace for this plugin; compatibility checks for those names occur in the lint workflow, while the settings hook always publishes `pylsp_mypy`.

## Workspace configuration discovery

`pylsp-mypy` discovers two separate workspace-scoped configuration layers: plugin settings under the `pylsp_mypy` namespace, and the mypy configuration file later injected into type-check runs. Discovery is initialized through the PYLSP settings hook, walks from the workspace toward parent directories, and keeps per-workspace cached state for later linting.

### Component: Public settings hook

**Import Path**: primary tested form is `from pylsp_mypy import plugin`, then call `plugin.pylsp_settings(config)`. PYLSP also loads the same hook from the plugin entry point `pylsp_mypy.plugin`.

#### Function: `plugin.pylsp_settings`

**Signature:**
```python
def pylsp_settings(config: Config) -> dict[str, dict[str, dict[str, Any]]]: ...
```

**Parameters:**
- `config` (`pylsp.config.config.Config`): the active PYLSP config. The hook reads `config._root_path` as the workspace root for discovery.

**Returns:**
A nested PYLSP settings payload:
```python
{"plugins": {"pylsp_mypy": configuration}}
```
`configuration` is a heterogeneous plugin-settings mapping; values may be booleans, strings, lists, or other TOML/Python-literal-compatible values. If no plugin config source is found, the returned payload is exactly:
```python
{"plugins": {"pylsp_mypy": {}}}
```
Initialization still resolves and caches the workspace’s mypy config file even when the plugin settings mapping is empty.

### Component: Plugin configuration discovery

The plugin settings source is searched from the workspace directory upward through parents. At each directory, candidate filenames are considered in this order:
1. `pylsp-mypy.cfg`
2. `mypy-ls.cfg`
3. `mypy_ls.cfg`
4. `pyproject.toml`

`config_sub_paths` is **not** used when searching for plugin settings; it only affects mypy config discovery.

Accepted plugin settings formats:
- `pyproject.toml` is accepted only when it contains the exact hyphenated table `[tool.pylsp-mypy]`. A `pyproject.toml` without that table is skipped as if absent, so the search continues to other candidates and parent directories.
- `pylsp-mypy.cfg` is a legacy format. Its entire file content must be a Python literal dictionary parsed with `ast.literal_eval`; it is not INI/ConfigParser syntax. The resulting dictionary is used directly as the plugin settings mapping.

Deprecated plugin config filenames are rejected only when such a file is actually found during the search. Finding `mypy-ls.cfg` or `mypy_ls.cfg` raises `NameError` with this message shape:
```text
<path>: <filename> is no longer supported, you should rename your config file to pylsp-mypy.cfg or preferably use a pyproject.toml instead.
```

### Component: Mypy configuration discovery

After plugin settings are loaded, the workspace’s mypy config file is resolved independently. Candidate filenames are considered in this order:
1. `mypy.ini`
2. `.mypy.ini`
3. `pyproject.toml`
4. `setup.cfg`

The search order is observable and should be preserved: walk nearest directory first, then each parent; within each directory, try candidate filenames in the order above; for each filename, check the directory itself first and then each entry from `config_sub_paths` in list order. For example, with `config_sub_paths = [".config"]`, a `mypy.ini` in `.config/` can be discovered for every searched parent directory.

Acceptance rules for mypy config candidates:
- `mypy.ini` and `.mypy.ini` are accepted when present.
- `pyproject.toml` is accepted only when it contains `[tool.mypy]`; otherwise it is skipped.
- `setup.cfg` is accepted only when it contains a `[mypy]` section according to `ConfigParser`; otherwise it is skipped.

If no in-tree mypy config is found, mypy discovery falls back to default user config locations. The first existing expanded path is returned, in this order:
1. `${XDG_CONFIG_HOME}/mypy/config`, only when `XDG_CONFIG_HOME` is set
2. `~/.config/mypy/config`
3. `~/.mypy.ini`

If none of these paths exists, the resolved mypy config is `None` and later lint runs do not add a `--config-file` argument.

### Component: Per-workspace cached state and refresh

Internal helpers named `init`, `findConfigFile`, and `didSettingsChange` perform the discovery and cache maintenance, but the public workflow is the settings hook followed by normal linting. Initialization stores, per workspace root:
- the plugin settings mapping last discovered from `pyproject.toml` or `pylsp-mypy.cfg`; and
- the resolved mypy config path, or `None`.

Later linting uses the cached mypy config path for that workspace. When LSP-provided plugin settings change, only `config_sub_paths` participates in mypy-config cache invalidation: if the new `settings.get("config_sub_paths", [])` differs from the cached value, the mypy config search is repeated using the new subpaths and the per-workspace cached settings are replaced with a shallow copy of the current settings.

This refresh path assumes the workspace was already initialized by `pylsp_settings`, so the per-workspace cache entry exists before linting tries to compare settings. It is not a replacement for initial workspace discovery.

## Type-check execution workflows

This workflow turns one PYLSP document lint request into a concrete `mypy` or `dmypy` execution, including settings lookup, generated argument ordering, backend selection, config-file injection, and conversion of process output into LSP diagnostics.

### Component: Public lint hook

**Import Path**: `from pylsp_mypy import plugin` then access `plugin.pylsp_lint`

#### Function: `plugin.pylsp_lint`

```python
@hookimpl
def pylsp_lint(
    config: Config,
    workspace: Workspace,
    document: Document,
    is_saved: bool,
) -> list[dict[str, Any]]: ...
```

**Behavior:** `pylsp_lint` is the PYLSP lint hook. It reads `config.plugin_settings("pylsp_mypy")`, also checks the legacy namespaces `"mypy-ls"` and `"mypy_ls"`, refreshes workspace-scoped mypy config state, applies the plugin-level `exclude` gate, and delegates actual checking to the execution routine.

**Legacy namespace contract:**
- If `config.plugin_settings("mypy-ls") != {}` or `config.plugin_settings("mypy_ls") != {}`, raise `NameError` with exactly:
  `Your configuration uses an old namespace (mypy-ls or mypy_ls).This should be changed to pylsp_mypy`
- If `pylsp_mypy` settings are `{}` and both legacy settings dictionaries are also empty, the hook proceeds with an empty settings dict. The code still performs the old-settings fallback assignments, but non-empty legacy settings are rejected before they can be used.

**Other hook behavior:**
- Before execution, the hook refreshes the cached mypy config resolution for the workspace when relevant settings, especially `config_sub_paths`, changed.
- If `settings.get("exclude", [])` matches `document.path`, return `[]` without running mypy.
- If `settings.get("report_progress", False)` is true, run the diagnostics call inside `workspace.report_progress("lint: mypy")`; otherwise run it directly.

### Component: Generated mypy arguments and execution routine

The internal execution routine used by `pylsp_lint` has the effective call shape:

```python
def get_diagnostics(
    workspace: Workspace,
    document: Document,
    settings: dict[str, Any],
    is_saved: bool,
) -> list[dict[str, Any]]: ...
```

It builds a generated mypy argument list in this order before applying user overrides:

1. Base flags: `--show-error-end`, `--no-error-summary`, `--no-pretty`.
2. If live unsaved checking is active, the shadow-file arguments `--shadow-file`, `document.path`, `<temporary-file-path>` are added here.
3. If workspace config discovery has a truthy mypy config path for `workspace.root_path`, add `--config-file`, `<resolved-config-path>`.
4. Add `document.path` as the checked target.
5. If `settings.get("strict", False)` is true, add `--strict`.
6. In non-`dmypy` mode only, add `--incremental`, `--follow-imports`, and `settings.get("follow-imports", "silent")`.

The lint path reads `overrides = settings.get("overrides", [True])`. The default `[True]` means “use the generated arguments unchanged” because `True` is the splice marker understood by `apply_overrides`.

If `settings.get("dmypy", False)` is false, the final normal-mypy argument list is `apply_overrides(generated_args, overrides)`. The backend is chosen with `get_cmd(settings, "mypy")`: a non-empty command list runs a subprocess as `[*mypy_command, *args]`; an empty command list falls back to `mypy.api.run(args)`.

All subprocess executions in this workflow use `capture_output=True` and `encoding="utf-8"`, plus the module’s platform-dependent `windows_flag` kwargs mapping. `windows_flag` is `{}` on non-Windows platforms and suppresses console windows on Windows by supplying the appropriate `creationflags` value.

### Component: Argument override helper

**Import Path**: `from pylsp_mypy import plugin` then access `plugin.apply_overrides`

#### Function: `plugin.apply_overrides`

```python
def apply_overrides(args: list[str], overrides: list[Any]) -> list[str]: ...
```

**Parameters:**
- `args`: the generated default mypy-side arguments.
- `overrides`: the configured replacement/splice list.

**Returns and behavior:**
- If the boolean value `True` is not present in `overrides`, return `overrides` unchanged.
- If `True` is present, replace that marker with the full `args` list while preserving items before and after it.
- Examples: `apply_overrides(["1", "2"], []) == []`, `apply_overrides(["1", "2"], ["a", True]) == ["a", "1", "2"]`, and `apply_overrides(["1"], ["a", True, "b"]) == ["a", "1", "b"]`.

### Component: Executable command resolution

**Import Path**: `from pylsp_mypy import plugin` then access `plugin.get_cmd`

#### Function: `plugin.get_cmd`

```python
def get_cmd(settings: dict[str, Any], cmd: str) -> list[str]: ...
```

**Behavior:** Resolves the executable prefix for `cmd`, normally `"mypy"` or `"dmypy"`.

**Returns:**
- If `settings[f"{cmd}_command"]` is a non-empty list and environment variable `PYLSP_MYPY_ALLOW_DANGEROUS_CODE_EXECUTION` is set, return that configured list exactly.
- Otherwise, ignore the configured command and fall back to `shutil.which(cmd)`.
- If the command is found on `PATH`, return `[cmd]`, not the absolute path returned by `which`.
- If no allowed configured command and no PATH executable is available, return `[]`; callers use this as the signal to use the bundled `mypy` Python API.

### Component: `dmypy` execution sequence

When `settings.get("dmypy", False)` is true, live unsaved checking is disabled for that run if it was enabled. The status file is `settings.get("dmypy_status_file", ".dmypy.json")`. The generated mypy-side args stop after the optional `--strict`; the non-daemon-only `--incremental --follow-imports <value>` flags are not added.

With an external dmypy command from `get_cmd(settings, "dmypy")`, execution proceeds as:
1. Probe status with `[*dmypy_command, "--status-file", dmypy_status_file, "status"]`.
2. If the status subprocess exits non-zero, restart with the plain command `['dmypy', '--status-file', dmypy_status_file, 'restart']`; this restart does not reuse a configured multi-token `dmypy_command` prefix.
3. Build run arguments as `["--status-file", dmypy_status_file, "run", "--"] + apply_overrides(generated_args, overrides)`.
4. Run the check with `[*dmypy_command, *run_args]`.

With no external dmypy command, the same sequence is performed through the mypy API: `mypy.api.run_dmypy(["--status-file", dmypy_status_file, "status"])`, optional `mypy.api.run_dmypy(["--status-file", dmypy_status_file, "restart"])` on non-zero status, then `mypy.api.run_dmypy(run_args)`.

### Component: Result production

The execution routine returns `list[dict[str, Any]]` diagnostics. If stderr is non-empty, it prepends a generic diagnostic:

```python
{
    "source": "mypy",
    "range": {
        "start": {"line": 0, "character": 0},
        "end": {"line": 0, "character": 1000},
    },
    "message": errors,
    "severity": 1 if exit_status != 0 else 2,
}
```

Each stdout line is parsed by the plugin’s mypy-output parser; unparsable lines and diagnostics for other files may be discarded. After a real execution, the final diagnostics list is cached for `document.path`, which supports the separate non-live cached-diagnostics and ignore-quick-fix workflows.

## Live and cached diagnostics

`pylsp-mypy` keeps diagnostics useful while an editor buffer may differ from disk: `pylsp_mypy.plugin.get_diagnostics` can check unsaved text through mypy’s shadow-file option, fall back to the last cached result when live checking is disabled, and automatically disables live shadowing for `dmypy` runs.

### Component: Public diagnostics entrypoint and mode selection

**Import Path**: `from pylsp_mypy.plugin import get_diagnostics`

#### Function: `pylsp_mypy.plugin.get_diagnostics`

**Signature:**
```python
def get_diagnostics(
    workspace: Workspace,
    document: Document,
    settings: dict[str, Any],
    is_saved: bool,
) -> list[dict[str, Any]]: ...
```

**Parameters:**
- `workspace`: must provide `root_path`; `get_diagnostics` only consumes the already-populated workspace config cache and does not perform config discovery itself.
- `document`: must provide `path`, `source`, and the normal PYLSP document fields used by downstream diagnostic parsing.
- `settings`: reads `live_mode`, `dmypy`, `dmypy_status_file`, `overrides`, and the usual mypy execution settings.
- `is_saved`: tells whether `document.source` is already represented by the file at `document.path`.

**Returns:** `list[dict[str, Any]]` diagnostics in the plugin’s normal LSP-style shape. After a real mypy/dmypy run, the exact final list returned by this function is stored in `last_diagnostics[document.path]`.

**Mode defaults and shared argv invariants:**
- `live_mode` defaults to `True`.
- `dmypy` defaults to `False`.
- `overrides` defaults to `[True]`, so generated arguments are preserved unless the user explicitly replaces or splices them.
- Every real run starts with `--show-error-end`, `--no-error-summary`, and `--no-pretty` in the mypy-side argument list.
- If `mypyConfigFileMap.get(workspace.root_path)` is truthy, `--config-file <path>` is added before the target path. This map is maintained by the settings/config-discovery workflow, not recomputed here.
- `document.path` is always appended as the mypy target for a real run, including live-mode runs that also use `--shadow-file`.
- If stderr is non-empty, the returned diagnostics list begins with a generic mypy diagnostic at range start `{"line": 0, "character": 0}` and end `{"line": 0, "character": 1000}`; its `message` is exactly the stderr string and its `severity` is `1` when the exit status is nonzero, otherwise `2`. Parsed stdout diagnostics follow this entry.

### Component: Live unsaved-buffer checking

When `live_mode` is enabled and `is_saved` is `False`, the current in-memory buffer is checked through mypy’s shadow-file mechanism rather than by relying on stale on-disk contents.

**Behavior contract:**
- The module keeps one process-global temporary file state, `tmpFile`, initially `None`.
- On each live unsaved run, the shadow file contents are overwritten with `document.source` encoded as UTF-8. If a temp file already exists, the same path may be reopened and reused; otherwise a new non-deleting temporary file is created.
- The mypy-side arguments include `--shadow-file`, then `document.path`, then the temporary file path.
- The real `document.path` is still appended later as the target file after any `--config-file` injection.
- The temporary file is a shared module-level resource, not per document, and its file path is removed by the module’s process-exit cleanup when it exists.
- Diagnostics from unsaved buffers must still parse correctly across common line-ending styles because mypy receives the exact UTF-8 encoded `document.source` written to the shadow file.

### Component: Cached diagnostics when live mode is unavailable or disabled

When live checking is off, unsaved documents are not automatically rechecked against their in-memory text. Instead, the function can return the last result for that file so the editor does not clear diagnostics merely because the buffer is unsaved.

**State contract:**
- `last_diagnostics` is a module-global `collections.defaultdict(list)` keyed exactly by `document.path`.
- Cached values are diagnostic lists, and callers receiving a cached result get the stored list object directly rather than a copy.
- The cache is also consumed by the code-action feature, so it is part of the plugin’s observable cross-feature behavior, not optional bookkeeping.

**Early-return rule:**
- If `live_mode` is false, `is_saved` is false, and `document.path` is already present as a key in `last_diagnostics`, `get_diagnostics` immediately returns `last_diagnostics[document.path]`.
- Presence of the key matters. If the path has no cache entry yet, the function performs a real run even when `live_mode` is false and `is_saved` is false; this supports the initial-open case where the editor has not marked the document saved yet.
- The early cached-return path does not rewrite or refresh the cache.
- After any non-cached real run finishes execution and converts stderr/stdout into the final diagnostics list, that exact list is assigned to `last_diagnostics[document.path]`.

### Component: `dmypy` interaction with live mode

`dmypy` mode is incompatible with live shadow-file checking. If both `settings.get("dmypy", False)` and `settings.get("live_mode", True)` are truthy, `get_diagnostics` logs the exact warning:

```text
live_mode is not supported with dmypy, disabling
```

It then treats `live_mode` as false for the rest of that call. For an unsaved document, the same non-live cache rule applies: a cached entry for `document.path` is returned immediately; otherwise a real `dmypy` run proceeds against the on-disk target path without adding `--shadow-file`. `dmypy_status_file` defaults to `".dmypy.json"` and any configured value is forwarded unchanged to the daemon commands.

## Dmypy daemon operation

`pylsp-mypy` can run checks through the `dmypy` daemon as a mode of the normal lint workflow. When enabled, the plugin builds the same mypy-side arguments used for a document check, probes the daemon before each run, restarts it only when the probe fails, and forwards diagnostics through the same parsing and caching path as non-daemon linting.

### Component: Scope and activation

Daemon mode is activated by the plugin setting `pylsp.plugins.pylsp_mypy.dmypy` as read by the PYLSP lint hook in the `pylsp_mypy.plugin` module. There is no separate user-facing daemon API: the lint path delegates to the shared diagnostic runner, which selects dmypy behavior when `settings.get("dmypy", False)` is true.

Relevant settings for this ability are:
- `dmypy`: boolean, default `False`; switches execution from `mypy` to `dmypy run`.
- `dmypy_status_file`: string, default `".dmypy.json"`; passed as `--status-file <value>` to every dmypy `status`, `restart`, and `run` invocation.
- `live_mode`: boolean, default `True`; incompatible with dmypy. If both `dmypy` and `live_mode` are enabled, the plugin emits the warning message exactly `live_mode is not supported with dmypy, disabling` and proceeds with live mode disabled for that run.
- `dmypy_command`: optional command-token list, honored only under the shared dangerous-command safety gate.
- `overrides`: optional list applied to the mypy-side arguments before they are wrapped by `dmypy run --`.

### Component: Shared mypy arguments before daemon wrapping

Before daemon-specific wrapping, the dmypy path constructs the same core mypy argument list used by document linting:

1. Start with `--show-error-end`, `--no-error-summary`, and `--no-pretty`.
2. If a workspace mypy config file has been resolved, append `--config-file` followed by that path.
3. Append the current `document.path` as the target file.
4. If `strict` is enabled, append `--strict`.

In dmypy mode, the non-daemon-only arguments `--incremental` and `--follow-imports <value>` are not added. Live unsaved-buffer shadow-file arguments are also not added because dmypy disables `live_mode` first.

### Component: Daemon lifecycle contract

Every dmypy lint run follows this ordered lifecycle:

1. Resolve whether to use an external dmypy command or the bundled mypy API fallback.
2. Run a daemon `status` probe using the configured status file.
3. If and only if the status probe exits non-zero, run `restart` using the same status file.
4. Run the actual check as `run --` with the mypy-side arguments.

For an external command, the observable subprocess sequence is:

```text
<dmypy_command> --status-file <status_file> status
[optional] dmypy --status-file <status_file> restart
<dmypy_command> --status-file <status_file> run -- <mypy-side args>
```

The status probe is always a separate subprocess call before the final run. The optional restart command intentionally uses the literal executable `dmypy`, not the configured `dmypy_command` prefix. External subprocess calls capture output as UTF-8 (`capture_output=True`, `encoding="utf-8"`) and include the repository’s platform-specific Windows subprocess flag when applicable.

When no external dmypy command is available, the same lifecycle is performed through `mypy.api.run_dmypy`:

```text
run_dmypy(["--status-file", <status_file>, "status"])
[optional] run_dmypy(["--status-file", <status_file>, "restart"])
run_dmypy(["--status-file", <status_file>, "run", "--", *mypy_side_args])
```

The `status` command’s stdout/report is not converted into diagnostics. Its stderr and exit status are used only to decide whether a restart is needed and to support informational restart logging; the final `run` call supplies the report, errors, and exit status used for diagnostics.

### Component: dmypy customization points

Daemon command selection follows the shared command-resolution rules: `dmypy_command` wins only when `PYLSP_MYPY_ALLOW_DANGEROUS_CODE_EXECUTION` is set; otherwise the plugin falls back to `dmypy` on `PATH`, and finally to `mypy.api.run_dmypy` when no external executable is selected.

Overrides are applied to the pre-wrapped mypy-side argument list, not to the daemon wrapper. With the default status file and overrides such as:

```python
overrides = ["--python-executable", "/tmp/fake", True]
```

the final external run argv has this shape:

```python
[
    "dmypy",
    "--status-file",
    ".dmypy.json",
    "run",
    "--",
    "--python-executable",
    "/tmp/fake",
    "--show-error-end",
    "--no-error-summary",
    "--no-pretty",
    document.path,
]
```

If a custom `dmypy_status_file` is configured, that value replaces `".dmypy.json"` in the `status`, optional `restart`, and final `run` commands. The plugin forwards the path; creating or updating the file is a dmypy side effect.

### Component: Result handling

After the final `dmypy run`, stdout is parsed exactly like normal mypy output into LSP diagnostics. Non-empty stderr becomes a generic top-of-file diagnostic with `source: "mypy"`, range start `{"line": 0, "character": 0}`, range end `{"line": 0, "character": 1000}`, `message` equal to stderr, and severity `1` when the final exit status is non-zero or `2` otherwise. The final diagnostics list is stored in the per-document cache used by the rest of the lint workflow.

## Command and argument customization

This ability defines the public helpers that customize the generated `mypy`/`dmypy` invocation: `overrides` can replace or splice around default arguments, and `mypy_command` / `dmypy_command` can provide an explicit executable prefix when the safety gate permits it.

### Component: Argument splicing with `overrides`

#### Function: `pylsp_mypy.plugin.apply_overrides`

**Import Path**: primary tested/public form is `from pylsp_mypy import plugin`, then `plugin.apply_overrides(...)`. Direct import `from pylsp_mypy.plugin import apply_overrides` is also supported by the module layout.

**Signature:**
```python
def apply_overrides(args: list[str], overrides: list[Any]) -> list[str]: ...
```

**Parameters:**
- `args`: generated default mypy-side arguments.
- `overrides`: user-supplied argv fragment; it may contain the boolean sentinel `True` as a placeholder for `args`.

**Returns:**
A final argv fragment. The helper does not validate or coerce elements; callers should supply string tokens except for the sentinel.

**Behavior contract:**
- If no `True` sentinel is present, return `overrides` unchanged.
- If one or more `True` sentinels are present, only the first sentinel is used as the splice point. The result is:
  `items_before_first_True + args + items_after_first_True`.
- Examples:
  - `apply_overrides(["1", "2"], []) == []`
  - `apply_overrides(["1", "2"], ["a"]) == ["a"]`
  - `apply_overrides(["1", "2"], ["a", True]) == ["a", "1", "2"]`
  - `apply_overrides(["1", "2"], [True, "a"]) == ["1", "2", "a"]`
  - `apply_overrides(["1"], ["a", True, "b"]) == ["a", "1", "b"]`

In the lint path, the default setting is `overrides = [True]`, which preserves the generated arguments. In non-daemon mode, overrides are applied after defaults such as `--incremental` and `--follow-imports` have been added. In daemon mode, overrides are applied only to the mypy-side arguments passed after `dmypy run --`; daemon wrapper arguments stay outside the splice.

### Component: Executable command selection

#### Function: `pylsp_mypy.plugin.get_cmd`

**Import Path**: primary tested/public form is `from pylsp_mypy import plugin`, then `plugin.get_cmd(...)`. Direct import `from pylsp_mypy.plugin import get_cmd` is also supported by the module layout.

**Signature:**
```python
def get_cmd(settings: dict[str, Any], cmd: str) -> list[str]: ...
```

**Parameters:**
- `settings`: plugin settings dictionary.
- `cmd`: command base name, normally exactly `"mypy"` or `"dmypy"`.

**Returns:**
A command-prefix list suitable to prepend to the generated arguments:
- If `settings[f"{cmd}_command"]` is a non-empty list and `PYLSP_MYPY_ALLOW_DANGEROUS_CODE_EXECUTION` has a non-empty value, return that configured list unchanged. The setting is expected to already be split into argv tokens, e.g. `["poetry", "run", "dmypy"]`; it is not shell-split or normalized.
- Otherwise, ignore any configured command and check `shutil.which(cmd)` only as an availability test. If truthy, return exactly `[cmd]`, not the absolute path returned by `which`.
- If neither an allowed configured command nor a PATH executable is available, return `[]`.

`get_cmd` does not raise for missing executables. A `[]` result is the caller’s signal to use the bundled mypy Python API fallback rather than a subprocess.

### Component: Interaction with lint execution

`pylsp_mypy.plugin.apply_overrides` and `pylsp_mypy.plugin.get_cmd` are used by `get_diagnostics` to build the observable command line.

- Normal mypy mode: build generated mypy args, apply `apply_overrides`, then call `get_cmd(settings, "mypy")`. A non-empty prefix is used as `prefix + overridden_mypy_args`; `[]` falls back to `mypy.api.run(overridden_mypy_args)`.
- `dmypy` mode: call `get_cmd(settings, "dmypy")`; use the resolved prefix for dmypy subprocess calls including the pre-run `status` probe and the final `run` command. The final dmypy argv tail is `['--status-file', dmypy_status_file, 'run', '--'] + overridden_mypy_args`. A `[]` prefix falls back to `mypy.api.run_dmypy(...)`.

Configuration keys relevant to this ability are `overrides`, `mypy_command`, `dmypy_command`, and the safety gate environment variable `PYLSP_MYPY_ALLOW_DANGEROUS_CODE_EXECUTION`.

## Diagnostic parsing and filtering

This ability converts mypy or dmypy text output into LSP diagnostic dictionaries, keeps only diagnostics relevant to the active document, and represents unstructured stderr as a document-level diagnostic when a run reports execution errors.

### Component: Direct parser interface

#### Function: `pylsp_mypy.plugin.parse_line`

**Import Path**: primary tested/public usage is `from pylsp_mypy import plugin`, then `plugin.parse_line(...)`. The function is owned by the `pylsp_mypy.plugin` module, so `pylsp_mypy.plugin.parse_line` is the canonical qualified name.

**Signature:**
```python
def parse_line(line: str, document: Optional[Document] = None) -> Optional[dict[str, Any]]: ...
```

**Parameters:**
- `line`: one line of mypy stdout.
- `document`: optional current PYLSP `Document`; when supplied, its `path` is used for cross-file filtering.

**Accepted input shapes:**
- Full range form: `file:start_line:start_col:end_line:end_col: severity: message [code]`
- Whole-line form: `file:start_line: severity: message [code]`

The trailing ` [code]` section is optional. If no pattern matches, `parse_line` returns `None` and does not mutate module state. For matched full-range lines, numeric fields are converted to integers; blank numeric fields are not a successful fallback case and may raise `ValueError` during conversion.

**Returns:**
On success, returns an LSP-style diagnostic dictionary with:
- `source == "mypy"`
- `range.start.line`, `range.start.character`, `range.end.line`, `range.end.character`
- `message`
- `severity`
- `code` only when the parsed line contains an error code.

**Field conversion and severity rules:**
- `start_line` and `end_line` are converted from mypy’s 1-based lines to LSP’s 0-based lines.
- `start_col` is converted from 1-based to 0-based by subtracting 1.
- `end_col` is used unchanged because the LSP end character is exclusive.
- In the whole-line form, the missing start column defaults to `1`, the end line defaults to the start line, and the end column defaults to `1`; this yields start character `0` and end character `1` for `file:1: error: msg`.
- Only the literal severity string `"error"` maps to LSP severity `1`. `"note"` and any other parsed severity map to `3`; unknown severities also cause a warning to be logged.

**Filtering behavior:**
- If `document` is supplied and the parsed file is not `"<string>"`, the diagnostic is kept only when `document.path.endswith(parsed_file)` is true.
- This is an `endswith` match, not basename-only matching and not strict path equality.
- Filtered cross-file lines return `None` and may log a warning. The parser has no stateful side effects beyond logging.

**Example:**
A line such as
`test_plugin.py:279:8:279:16: error: "Request" has no attribute "id"  [attr-defined]`
produces a diagnostic whose message is `"Request" has no attribute "id"`, start is `{"line": 278, "character": 7}`, end is `{"line": 278, "character": 16}`, severity is `1`, and code is `"attr-defined"`.

### Component: Report-level parsing and stderr diagnostics

During lint execution, stdout is split into lines; each line is parsed with `pylsp_mypy.plugin.parse_line`; only non-`None` diagnostics are retained, preserving the original stdout order after any stderr diagnostic.

If stderr text is non-empty, lint execution creates a generic diagnostic before parsed stdout diagnostics with exactly:
- `source: "mypy"`
- `range.start == {"line": 0, "character": 0}`
- `range.end == {"line": 0, "character": 1000}`
- `message` equal to the stderr string
- `severity == 1` when the mypy/dmypy exit status is non-zero, otherwise `2`

Unparsable stdout lines and lines filtered out as belonging to other files are omitted from the final diagnostic list.

## Path exclusion and settings change handling

This workflow prevents mypy from running for documents explicitly excluded by plugin settings, and keeps the workspace-scoped resolved mypy configuration current when `config_sub_paths` changes after initialization.

### Component: Exclude-pattern matching

#### Function: `pylsp_mypy.plugin.match_exclude_patterns`

**Import Path**: primary tested/public form is `from pylsp_mypy import plugin`, then access `plugin.match_exclude_patterns`. The canonical qualified symbol is `pylsp_mypy.plugin.match_exclude_patterns`.

**Signature:**
```python
def match_exclude_patterns(document_path: str, exclude_patterns: list[str]) -> bool: ...
```

**Parameters:**
- `document_path`: filesystem path for the document being considered for linting.
- `exclude_patterns`: regex strings from the plugin `exclude` setting.

**Returns:**
- `True` if any valid pattern matches the normalized document path.
- `False` if no pattern matches, the list is empty, or all matching attempts fail due to invalid regex syntax.

**Notes (Logic & Behavior):**
- Only `document_path` is normalized before matching: occurrences of the current platform separator `os.sep` are replaced with `/`. Patterns are used exactly as provided, so cross-platform path patterns should use forward slashes.
- Matching uses regex search semantics (`re.search`-style substring matching), not equality and not full-string matching. For example, a pattern such as `"/workspace"` matches `"/workspace/my-file.py"`, while `"^/workspace$"` does not.
- Patterns are evaluated in order and the first match returns `True` immediately.
- If a pattern is not a valid regular expression, the error is logged, that pattern is skipped, and later patterns are still evaluated. An invalid pattern must not abort linting by raising `re.error` from this function.

### Component: Lint-hook gating and settings-change refresh

#### Function: `pylsp_mypy.plugin.pylsp_lint`

**Import Path**: primary tested/public form is `from pylsp_mypy import plugin`, then access `plugin.pylsp_lint`. The canonical qualified symbol is `pylsp_mypy.plugin.pylsp_lint`.

**Signature:**
```python
@hookimpl
def pylsp_lint(
    config: Config,
    workspace: Workspace,
    document: Document,
    is_saved: bool,
) -> list[dict[str, Any]]: ...
```

**Parameters:**
- `config`: PYLSP configuration object. The hook reads plugin settings from `config.plugin_settings(...)`.
- `workspace`: PYLSP workspace. Its `root_path` scopes cached mypy-config resolution.
- `document`: PYLSP document. Its `path` is checked against `exclude` patterns and later passed to diagnostics generation when linting proceeds.
- `is_saved`: forwarded unchanged to the diagnostics workflow when the document is not excluded.

**Returns:**
- A list of LSP diagnostic dictionaries from the diagnostics workflow.
- Exactly `[]` when the document path matches the configured exclusion patterns; in that case no progress context is entered and diagnostics generation is not called.

**Raises:**
- `NameError` if either obsolete namespace `mypy-ls` or `mypy_ls` has non-empty settings. The exact message is:
  ```text
  Your configuration uses an old namespace (mypy-ls or mypy_ls).This should be changed to pylsp_mypy
  ```
  Empty legacy namespace settings do not raise.

**Ordered behavior contract:**
1. Read current settings from `config.plugin_settings("pylsp_mypy")`.
2. Read legacy settings from `config.plugin_settings("mypy-ls")` and `config.plugin_settings("mypy_ls")`.
3. If either legacy settings object is not `{}`, raise the `NameError` above before doing exclusion checks or diagnostics work.
4. If the current `pylsp_mypy` settings are `{}`, the hook falls back through the two legacy settings objects; because non-empty legacy settings already raise, this fallback leaves the effective settings empty when only empty legacy namespaces are present. The hook must not merge non-empty legacy settings into `pylsp_mypy`.
5. Refresh the workspace’s cached mypy-config resolution if, and only if, `config_sub_paths` differs from the value cached for that workspace. Unchanged `config_sub_paths` is a no-op for this cache state.
6. Read `exclude_patterns = settings.get("exclude", [])`. A missing `exclude` setting therefore means no exclusions and linting continues normally.
7. Call `pylsp_mypy.plugin.match_exclude_patterns(document_path=document.path, exclude_patterns=exclude_patterns)`. If it returns `True`, return `[]` immediately.
8. If not excluded, run diagnostics normally. When `settings.get("report_progress", False)` is true, wrap only the diagnostics call in `workspace.report_progress("lint: mypy")`; otherwise call diagnostics directly.

### Component: Workspace-scoped cache refresh behavior

Normal linting assumes the workspace has already been initialized by the settings/discovery workflow, which seeds per-workspace plugin settings and resolved mypy-config state. `pylsp_mypy.plugin.pylsp_lint` is responsible for keeping that state in sync on later lint calls, not for performing the initial workspace discovery from scratch.

Only `config_sub_paths` participates in this refresh decision. A changed value causes the workspace’s resolved mypy config file to be recomputed using the same discovery rules documented in the workspace configuration discovery section, and the cached settings snapshot for that workspace is replaced. If the value is unchanged, the existing resolved-config entry and cached settings snapshot remain untouched.

The refresh is scoped by `workspace.root_path`, so separate workspaces retain independent resolved mypy configuration. A new `config_sub_paths` value supplied through live LSP settings affects the next `pylsp_mypy.plugin.pylsp_lint` call for that workspace; no server restart is required.

## Ignore quick fixes

`pylsp-mypy` provides LSP quick-fix code actions that add targeted `# type: ignore[code]` comments for mypy diagnostics. The hook can build actions from diagnostics supplied in the LSP code-action request, or, when none are supplied, from the plugin’s most recent diagnostics cached for the current document.

### Component: Public code-action hook

**Import Path**: `from pylsp_mypy.plugin import pylsp_code_actions`

`pylsp_code_actions` is a `@hookimpl` hook in `pylsp_mypy.plugin`, the module exposed by the package’s `pylsp` entry point as `pylsp_mypy = pylsp_mypy.plugin`. The package `pylsp_mypy.__init__` does not re-export this hook, so the verified direct module import is the supported form.

**Signature:**
```python
def pylsp_code_actions(
    config: Config,
    workspace: Workspace,
    document: Document,
    range: dict[str, Any],
    context: dict[str, Any],
) -> list[dict[str, Any]]: ...
```

**Parameters:**
- `config` and `workspace` are required by the PYLSP hook signature; the quick-fix logic does not read them.
- `document` supplies `document.uri` for the edit target and `document.lines` for the insertion character.
- `range` is the selected LSP range used only by the cached-diagnostics fallback branch.
- `context` is the LSP code-action context. The hook reads `context.get("diagnostics", [])`.

**Returns:** a list of LSP code-action dictionaries. Actions are appended in the order diagnostics are iterated; the hook does not sort, merge, or deduplicate actions.

### Component: Diagnostics-driven actions

When `context.get("diagnostics", [])` is not the empty list, the hook processes only that diagnostics collection and then returns the resulting actions. It does not fall back to cached/range-based diagnostics in this branch, even if every supplied diagnostic is skipped and the final result is `[]`.

For this branch, each diagnostic is considered in iteration order:
- `diagnostic["source"]` must be exactly `"mypy"`; diagnostics from other sources are skipped.
- The diagnostic must contain a `"code"` key; mypy notes or generic diagnostics without an error code are skipped.
- Accepted diagnostics must provide `diagnostic["range"]["end"]["line"]`, which selects the target line for the edit.

Each accepted diagnostic produces one action with this observable shape:
```python
{
    "title": f"# type: ignore[{code}]",
    "kind": "quickfix",
    "diagnostics": [diagnostic],
    "edit": {
        "changes": {
            document.uri: [
                {
                    "range": {
                        "start": {"line": target_line, "character": insert_character},
                        "end": {"line": target_line, "character": insert_character},
                    },
                    "newText": f"  # type: ignore[{code}]",
                }
            ]
        }
    },
}
```

`code` is the diagnostic’s error-code string, such as `attr-defined`; bare `# type: ignore` actions are not generated.

### Component: Range-based fallback from cached diagnostics

If `context.get("diagnostics", [])` is exactly `[]` or absent, the hook uses the plugin’s per-document diagnostic cache populated by linting. The cache is keyed by `document.path`; until a lint run has stored diagnostics for that path, this fallback yields no actions.

The fallback scans cached diagnostics in cache order and compares only line numbers:
- `rStart = range["start"]["line"]`
- `rEnd = range["end"]["line"]`
- `lineNumberStart = diagnostic["range"]["start"]["line"]`
- `lineNumberEnd = diagnostic["range"]["end"]["line"]`

A cached diagnostic matches when either its start line or its end line lies inside the selected line interval, inclusive. This is not a general interval-overlap test: a diagnostic whose start and end lines are both outside the selection does not match, even if it spans across it.

Fallback diagnostics are assumed to be mypy diagnostics with a `code`. The hook directly reads `range.start.line`, `range.end.line`, and `code`; it does not filter by `source` and does not guard missing fields before access. Fallback-generated actions contain `"title"`, `"kind"`, and `"edit"`, but they do not include a `"diagnostics"` field.

### Component: Edit-position contract

For both action paths, the target line is always the diagnostic end line: `diagnostic["range"]["end"]["line"]`. The insertion character is computed from the raw line string exposed by the document as:

```python
insert_character = len(document.lines[target_line]) - 1
```

The edit range is zero-width at that `{line, character}` position, and the inserted text is exactly two leading spaces followed by the typed ignore comment:

```text
  # type: ignore[<code>]
```

Because the insertion index is based on the raw `document.lines[target_line]` value, implementations should not replace it with a normalized “end of visible content” calculation; lines without a trailing line terminator follow the same `len(...) - 1` rule.

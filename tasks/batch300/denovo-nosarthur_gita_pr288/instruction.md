Implement the Python repository from scratch in `/workspace/gita` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`gita` is a Python-based command-line application for working with many Git repositories as a single managed workspace. Instead of requiring you to `cd` into each checkout, it keeps a registry of repositories and lets you inspect their state, organize them into groups, and run Git or shell commands across selected repos from any directory.

The project is centered on the `gita` CLI entry point rather than a general-purpose library API. Its main workflow starts with registering repositories in persistent config files, then using commands such as `gita ll` for a multi-repo status dashboard and delegated commands for batch operations like fetch, pull, checkout, or custom Git aliases. The tool also supports context scoping, so a current group can become the default target for later commands, including automatic context resolution from the current working directory.

Major workflows include:
- **Repository registry and grouping**: add repositories by path, discover them recursively, include bare repos, rename or remove entries, and organize repos into named or automatically derived hierarchical groups.
- **Workspace status reporting**: render side-by-side summaries of branch state, working tree changes, commit message, commit time, and optional path information, with configurable colors, symbols, and column layout.
- **Delegated execution**: run built-in or user-defined Git subcommands, arbitrary Git commands (`super` mode), or arbitrary shell commands (`shell` mode) across one repo, a group, or the full registry.
- **Workspace export and recreation**: freeze repository and group metadata to a file and later clone from that saved configuration, optionally preserving original paths.

Configuration is persisted under the user’s gita config directory, which makes the CLI behave like a lightweight multi-repository workspace manager layered on top of standard Git.

## CLI command orchestration

The CLI orchestration layer is the single entrypoint for the `gita` command: it builds the top-level `argparse` parser, registers built-in and JSON-defined subcommands, enables shell completion, performs small post-parse setup, and dispatches the parsed namespace to the selected command handler.

### Component: Direct public entrypoint

#### Function: `gita.__main__.main`

**Import Path**: primary tested form is `from gita import __main__` followed by `__main__.main(...)`. The direct symbol import `from gita.__main__ import main` is also supported by the module layout. The installed console script entry point is `gita = gita.__main__:main`.

**Signature:**
```python
def main(argv: list[str] | None = None) -> None: ...
```

**Parameters:**
- `argv`: optional argument vector passed to `ArgumentParser.parse_args`. When `None`, argparse reads the process command line in the usual way.

**Returns:**
- Always returns `None` after side effects. It does not return the parsed namespace or the selected handler’s result.

**Raises / exits:**
- Argparse validation, `--help`, and `-v/--version` use normal argparse `SystemExit` behavior.
- If no subcommand is selected, `main()` prints the top-level help and returns without raising.
- Parser-attached validators may terminate with `SystemExit(1)` for invalid names. The `super` and `shell` parsers accept an empty remainder at parse time; their handlers print `Missing commands` and exit with status `2` when no command remains.

**Parser lifecycle and dispatch:**
- Constructs the root parser with `prog="gita"`, `formatter_class=argparse.RawTextHelpFormatter`, and `description=__doc__`.
- Adds subparsers with title `sub-commands` and help text `additional help with sub-command -h`.
- Adds `-v/--version` using the string `%(prog)s {get_version()}`.
- Calls `argcomplete.autocomplete(parser)` before parsing arguments.
- After parsing, sets `args.async_blacklist` to the set of dynamically loaded command names whose definition has truthy `disable_async`.
- Dispatches exactly when the parsed namespace has `func`, by calling that handler with the namespace.

### Component: Built-in subcommand registration owned by `main()`

`main()` must register the built-in subcommands below and set each parser’s `func` default to the corresponding handler name. Detailed handler semantics are documented in the feature sections for registry management, grouping/context, dashboards, delegation, async execution, and clone/freeze workflows; this section defines the parser shapes owned by orchestration.

| Command | Minimal parser contract |
| --- | --- |
| `add` | positional `paths` with `nargs="+"` and path normalization; `-n/--dry-run`; `-g/--group` with choices from current groups; `-s/--skip-submodule`; mutually exclusive `-r/--recursive`, `-a/--auto-group`, `-b/--bare`; dispatches to `f_add`. |
| `rm` | positional `repo` with `nargs="+"` and choices from current repo names; dispatches to `f_rm`. |
| `freeze` | optional `-g/--group` with choices from current groups; dispatches to `f_freeze`. |
| `clone` | positional `clonee`; optional `-C/--directory`, `-p/--preserve-path` stored as `preserve_path=True`, `-n/--dry-run`; mutually exclusive `-g/--group` and `-f/--from-file`; dispatches to `f_clone`. The `--group` option is accepted by the parser even though clone behavior is defined elsewhere. |
| `rename` | positional `repo` with `nargs=1` and choices from current repo names, plus positional `new_name`; dispatches to `f_rename`. |
| `flags` | top-level parser itself sets `func=f_flags`. It has optional nested subparsers with `dest="flags_cmd"`; omitting a nested command is valid and means list mode. Nested commands are `ll` and `set`; `set` takes `repo` from current repo choices and trailing `flags` with `nargs=argparse.REMAINDER`. |
| `color` | optional nested subparsers with `dest="color_cmd"`: `ll`, `reset`, and `set <situation> <color>`; top-level dispatches to `f_color`. |
| `info` | optional nested subparsers with `dest="info_cmd"`: `ll`, `add <info_item>`, `rm <info_item>`, and `set-length`; top-level dispatches to `f_info`. |
| `ll` | optional positional `group` with `nargs="?"` and choices from current groups; `-C/--no-colors`; `-g`; uses `RawTextHelpFormatter`; dispatches to `f_ll`. |
| `context` | optional positional `choice` with choices equal to the set union of current group names and `{"none", "auto"}`; dispatches to `f_context`. |
| `ls` | optional positional `repo` with `nargs="?"` and choices from current repo names; dispatches to `f_ls`. |
| `group` | top-level parser sets `func=f_group` and optional nested subparsers with `dest="group_cmd"`: `ll [to_show]`, `ls`, `add <repo...> -n/--name <group-name> [-p/--path <group-path>]`, `rmrepo <repo...> -n/--name <group-name>`, `rename <group-name> <new-name>`, and `rm <group...>`. |
| `super` | positional `man` with `nargs=argparse.REMAINDER`; `-q/--quote-mode` as `store_true`; dispatches to `f_super`. Empty `man` is syntactically accepted and fails later with `Missing commands` / exit `2`. |
| `shell` | same parser shape as `super`: `man` uses `argparse.REMAINDER`, plus `-q/--quote-mode`; dispatches to `f_shell`. Empty `man` is accepted by parsing and fails later with `Missing commands` / exit `2`. |
| `clear` | no arguments; dispatches to `f_clear`. |

### Component: Dynamic delegated subcommand registration

After built-ins are added, `main()` loads delegated command definitions and creates one additional subparser per command name. Each definition is a mapping consumed for these parser-visible fields:

- `cmd`: required command payload passed to the delegated executor.
- `help`: used as the generated parser’s help and description text.
- `allow_all`: when truthy, the generated positional `repo` argument uses `nargs="*"` and choices from the combined repo/group selection helper, so omitting targets is accepted. Otherwise `repo` uses `nargs="+"` and choices from the union of current repo and group names.
- `shell`: when truthy, the generated parser’s `-s/--shell` option defaults to `True`; otherwise it defaults to `False`.
- `disable_async`: contributes the command name to `args.async_blacklist` after parsing.

Every dynamic parser adds positional `repo` as described above, adds `-s/--shell` with `default=<bool from shell metadata>` and `type=bool`, and dispatches to the delegated git-command handler with the prepared command payload. This is what makes JSON-defined commands such as `fetch` available through the same `gita.__main__.main([...])` entrypoint as built-in commands.

### Component: Scope boundaries

The orchestration contract is limited to parser construction, completion setup, post-parse metadata, and dispatch. Handler names such as `f_add`, `f_ll`, `f_super`, `f_shell`, `f_git_cmd`, and the command-definition loader are supporting components here; their detailed execution behavior belongs to the repository-management, dashboard, delegation, async, clone/freeze, and custom-command sections. The required direct public symbol for this ability is `gita.__main__.main`.

## Repository registry management

This ability maintains gita’s persistent repository registry for `add`, `ls`, `rename`, `rm`, and `clear`: it discovers Git repositories, records them in `repos.csv`, loads only still-valid entries, and keeps group membership consistent when repository names are added, renamed, or removed.

### Component: Registry persistence and loading

Repo state is stored as CSV rows with four columns in this order: `path,name,type,flags`. New writes use an empty third column, and flags are serialized as a single space-delimited string. Loading reconstructs flags with `.split()`. Loaded repo records therefore have this shape:

```python
{"path": str, "type": str, "flags": List[str]}
```

Fresh entries returned by `gita.utils.add_repos` are intentionally looser: they contain `{"path": path, "flags": ""}` and no `type` key until they are written and later reloaded. Registry writes create the config directory if needed. Functions in this ability also rely on group records shaped as `{"repos": [...], "path": ...}` when updating related groups.

#### Function: `gita.utils.get_repos`

**Import Path**: `from gita import utils`; access as `utils.get_repos()`

**Signature:**
```python
@lru_cache()
def get_repos() -> Dict[str, Dict[str, Union[str, List[str]]]]: ...
```

**Returns:**
- `{}` when `repos.csv` is missing or empty.
- Otherwise, a dict keyed by repo name. Each value contains `path`, `type`, and list-valued `flags`.

**Notes (Logic & Behavior):**
- Reads rows as `path`, `name`, `type`, `flags`; missing trailing columns behave as empty strings.
- Filters rows through `gita.utils.is_git(path, include_bare=True)`, so invalid or removed filesystem entries are omitted.
- If multiple rows use the same repo name, the later row’s value replaces the earlier one.
- The returned dict preserves normal Python mapping insertion behavior; `gita ls` prints names in that mapping order.
- The function is cached. Callers that mutate registry files and need fresh data must call `utils.get_repos.cache_clear()`.

#### Function: `gita.utils.is_git`

**Import Path**: `from gita import utils`; access as `utils.is_git(...)`

**Signature:**
```python
def is_git(path: str, include_bare: bool = False, exclude_submodule: bool = False) -> bool: ...
```

**Parameters:**
- `path`: candidate filesystem path.
- `include_bare`: when false, only paths with a `.git` entry are accepted; when true, bare repositories may also be accepted.
- `exclude_submodule`: when true, rejects a `.git` file whose contents contain the substring `.git/modules`.

**Returns:** `True` if the path is accepted as a Git repository, otherwise `False`.

**Notes (Logic & Behavior):**
- Nonexistent paths return `False`.
- A path with an existing `.git` directory or file is accepted unless submodule exclusion rejects it.
- Bare detection is attempted only when `include_bare=True`; it accepts the path only when running `git rev-parse --is-bare-repository` in that directory succeeds and produces exactly `b"true\n"` on stdout, with stderr suppressed.

### Component: Adding and renaming repositories

#### Function: `gita.utils.add_repos`

**Import Path**: `from gita import utils`; access as `utils.add_repos(...)`

**Signature:**
```python
def add_repos(
    repos: Dict[str, Dict],
    new_paths: Iterable[str],
    include_bare: bool = False,
    exclude_submodule: bool = False,
    dry_run: bool = False,
) -> Dict[str, Dict[str, str]]: ...
```

**Parameters:**
- `repos`: existing registry mapping, keyed by repo name.
- `new_paths`: iterable of candidate paths; recursive CLI mode may pass a generator.
- `include_bare`, `exclude_submodule`: forwarded to `gita.utils.is_git`.
- `dry_run`: when true, report discoveries without writing.

**Returns:**
- A separate mapping of repos added by this call.
- Non-dry-run values are exactly `{"path": path, "flags": ""}` with no `type` key.
- Returns `{}` for dry runs and when no new repos are found.

**Notes (Logic & Behavior):**
- Does not mutate the input `repos` mapping.
- Candidate paths are first filtered to valid Git repos, deduplicated, and then any path already present in `repos.values()` is removed.
- If at least one new path remains, prints `Found N new repo(s).`; otherwise prints `No new repos found!`.
- In dry-run mode, it prints each discovered path after the `Found ...` line and returns without writing.
- The default repo name is the normalized path basename. If that basename is already an existing repo name, or appears more than once among the new paths, the generated name is `parent_basename/basename` using `os.path.join` semantics.
- Non-dry-run additions append only the new repos to `repos.csv`. Because paths are deduplicated through a set, output/write order for multiple new repos is not guaranteed.

#### Function: `gita.__main__.f_add`

**Signature:**
```python
def f_add(args: argparse.Namespace): ...
```

**Role and behavior:**
`gita.__main__.f_add` is the CLI handler for `gita add`. When invoked through the parser, `args.paths` have already been converted to absolute paths. It loads existing repos and groups, optionally expands input directories recursively, and delegates registration to `gita.utils.add_repos(repos, paths, include_bare=args.bare, exclude_submodule=args.skip_submodule, dry_run=args.dry_run)`.

- If `args.dry_run` is true, it returns `None` immediately after `add_repos`; no group or auto-group writes occur.
- Recursive and auto-group modes enumerate descendant directories under each input path and remove trailing path separators before repo validation.
- If `args.auto_group` and new repos exist, hierarchical groups are created and appended; when any are created, it prints `Created {len(new_groups)} new group(s).`.
- If `args.group` and new repos exist, `args.group` must name an already-loaded group. The handler merges the new repo names into that group, sorts the membership, prints `Added {len(new_repos)} repos to the {gname} group`, and rewrites group storage.
- Returns `None`.

#### Function: `gita.utils.rename_repo`

**Import Path**: `from gita import utils`; access as `utils.rename_repo(...)`

**Signature:**
```python
def rename_repo(repos: Dict[str, Dict], repo: str, new_name: str): ...
```

**Behavior:**
- If `new_name` already exists in `repos`, prints `{new_name} is already in use!` and returns `None` without writing.
- Otherwise, mutates the passed `repos` dict in place: removes `repo`, reinserts the same properties under `new_name`, and rewrites `repos.csv` with mode `"w"`.
- Loads groups, replaces `repo` with `new_name` in any group membership where it appears, sorts changed memberships, and rewrites `groups.csv` with mode `"w"` even if no group contained the old name.

**Raises:**
- `KeyError` if `repo` is not present in `repos`.

#### Rename CLI handler

`gita.__main__.f_rename(args)` loads repos with `utils.get_repos()` and calls `utils.rename_repo(repos, args.repo[0], args.new_name)`. The CLI parser defines `repo` as a one-element positional list constrained to existing repo names and `new_name` as the replacement name. The handler returns `None`.

### Component: Listing, removing, and clearing registry entries

#### Listing CLI handler

`gita.__main__.f_ls(args)` implements `gita ls`:

```python
def f_ls(args: argparse.Namespace): ...
```

- With no positional repo, it prints all repo names joined by single spaces, followed by a newline. Names are emitted in `utils.get_repos()` mapping order.
- With one repo argument, it prints that repo’s stored `path`, followed by a newline.
- The parser defines the optional `repo` argument with `choices=utils.get_repos()`.

#### Function: `gita.__main__.f_rm`

**Import Path**: `from gita import __main__`; access as `__main__.f_rm(args)`

**Signature:**
```python
def f_rm(args: argparse.Namespace): ...
```

**Parameters:**
- `args.repo`: one or more existing repo names as provided by the `rm` parser (`nargs="+"`, choices from `utils.get_repos()`).

**Behavior:**
- Unregisters repos from gita only; it does not delete repository directories.
- If `repos.csv` does not exist, it is a silent no-op and returns `None`.
- Otherwise, loads repos and groups, deletes each requested repo from the repo mapping, and removes that repo name from all group membership lists.
- Rewrites `groups.csv` only if at least one group membership changed.
- Rewrites `repos.csv` with the remaining repos using mode `"w"`.
- Returns `None`.

**Raises:**
- `KeyError` propagates if a requested repo name is not present in the loaded repo mapping.

#### Clear-all CLI handler

`gita.__main__.f_clear(_)` implements `gita clear`:

```python
def f_clear(_: argparse.Namespace): ...
```

It removes all saved registry and group state by writing an empty group mapping and an empty repo mapping with mode `"w"`. It prints nothing and returns `None`.

## Group organization and context scoping

This ability manages named repository groups and the current group context used by later commands. It loads and writes group membership, validates group names, displays or mutates group state through `gita group`, and resolves `gita context`, including `auto` context selection from the current working directory.

### Component: Group storage and context resolution helpers

#### Function: `gita.utils.get_relative_path`

**Import Path**: `from gita import utils`; access as `utils.get_relative_path`

**Signature:**
```python
def get_relative_path(kid: os.PathLike, parent: str) -> Union[List[str], None]: ...
```

**Behavior:** Returns the path components from `parent` to `kid` when `kid` is under `parent`. Returns `[]` when both paths are the same, and `None` when `parent == ""` or `kid` is not relative to `parent`. Examples: `("/a/b/repo", "/a/b") -> ["repo"]`, `("/a/b/repo", "/a") -> ["b", "repo"]`, `("/a/b/repo", "/a/b/repo") -> []`.

#### Function: `gita.utils.get_groups`

**Import Path**: `from gita import utils`; access as `utils.get_groups`

**Signature:**
```python
@lru_cache()
def get_groups() -> Dict[str, Dict[str, Union[str, List]]]: ...
```

**Returns:** A dictionary in file/insertion order:
```python
{
    "group-name": {"repos": ["repo1", "repo2"], "path": ""},
}
```
`repos` is always a list of repo-name strings; `path` is always a string.

**Behavior:** Loads `groups.csv` from the gita config directory using `:` as the delimiter and row fields `name:repos:path`. A missing or empty file returns `{}`. Repo membership is split on whitespace and filtered to names currently present in `gita.utils.get_repos()`, but the group row itself remains loaded even if all members are filtered out. The result is cached; callers that change the config files during a process must call `get_groups.cache_clear()` before expecting fresh data.

#### Function: `gita.utils.get_context`

**Import Path**: `from gita import utils`; access as `utils.get_context`

**Signature:**
```python
@lru_cache()
def get_context() -> Union[pathlib.Path, None]: ...
```

**Returns:** A `pathlib.Path` carrying the active context name in its `.stem`, or `None` when no context is set/resolved.

**Behavior:** The config directory must contain at most one `*.context` file. If more than one exists, prints exactly `Cannot have multiple .context file` and exits with `sys.exit(1)`. With no context file, returns `None`. For a normal file such as `team.context`, returns that `Path`. For `auto.context`, it chooses the group whose stored `path` contains `Path.cwd()` at the smallest relative depth according to `get_relative_path`; ties keep the first group encountered from `get_groups().items()`. If no group path matches, returns `None`. In auto mode the returned `Path` is a name carrier made from the resolved group stem; it need not be an existing file. The function is cached and should be cache-cleared after context-file mutations.

### Component: CLI validation and group command handling

#### Function: `gita.__main__._group_name`

**Import Path**: `from gita import __main__`; access as `__main__._group_name`

**Signature:**
```python
def _group_name(name: str, exclude_old_names: bool = True) -> str: ...
```

**Behavior:** Argparse type/validator for group names. Returns `name` unchanged when valid. Invalid names print one exact message and exit with `sys.exit(1)`:
- Existing repo name: `Cannot use group name {name} since it's a repo name.`
- Existing group name when `exclude_old_names` is true: `Cannot use group name {name} since it's already in use.`
- Reserved keyword `none` or `auto`: `Cannot use group name {name} since it's a reserved keyword.`

`group add -n/--name` uses this validator with `exclude_old_names=False`, so adding repos to an existing group is allowed. `group rename` validates the new name with the default, so it must be unused and non-reserved.

#### Function: `gita.__main__.f_group`

**Import Path**: `from gita import __main__`; access as `__main__.f_group`

**Signature:**
```python
def f_group(args: argparse.Namespace): ...
```

**Expected `Namespace` fields by mode:**
- Default/`ll`: `group_cmd` (`None` or `"ll"`), optional `to_show`.
- `ls`: `group_cmd="ls"`.
- `rename`: `group_cmd="rename"`, `gname`, `new_name`.
- `rm`: `group_cmd="rm"`, `to_ungroup`.
- `add`: `group_cmd="add"`, `to_group`, `gname`, optional `gpath` attribute.
- `rmrepo`: `group_cmd="rmrepo"`, `to_rm`, `gname`.

**Behavior and output:** Loads groups with `utils.get_groups()` and preserves that mapping’s iteration order for display.
- `ll` with `to_show`: prints only the selected group’s repo names as `' '.join(groups[to_show]["repos"])` plus a newline.
- `ll` without `to_show`: for each group, prints a heading line exactly as `f"{info.Color.underline}{group}{info.Color.end}: {path}"`, then each member as `  - <repo>` on its own line.
- `ls`: prints `' '.join(groups)` plus a newline.
- `rename`: moves `groups[gname]` to `groups[new_name]`, rewrites all groups with mode `"w"`, and if the resolved context stem equals `gname`, updates the context to `new_name`.
- `rm`: deletes each name in `to_ungroup`, rewrites all groups with mode `"w"`, and if the current context stem equals a removed group, changes the context file using the empty-name behavior described below.
- `add`: existing groups are updated by unioning `to_group` with current members, sorting the resulting repo list, and rewriting with mode `"w"`; if the `gpath` attribute exists on `args`, the group path is set to `args.gpath` even if that value is falsey. New groups are appended with mode `"a+"` using sorted `to_group` and `gpath` if present, otherwise `""`.
- `rmrepo`: if `gname` exists, removes each repo in `to_rm` from that group only, preserves its path, and rewrites all groups with mode `"w"`.

Direct calls do not add defensive checks for missing group keys in modes such as `rename` or `rm`; the CLI normally prevents invalid names with parser choices.

**CLI contract for `group`:** `group ll [group]`, `group ls`, `group add <repo...> -n/--name <group-name> [-p/--path <group-path>]`, `group rmrepo <repo...> -n/--name <group-name>`, `group rename <group-name> <new-name>`, and `group rm <group...>`. Repo arguments are constrained by current `utils.get_repos()`, existing group arguments by current `utils.get_groups()`, and `-p/--path` is normalized like other path arguments.

### Component: Context display and mutation

#### Function: `gita.__main__.f_context`

**Import Paths**: primary direct import `from gita.__main__ import f_context`; module access also works via `from gita import __main__` then `__main__.f_context`

**Signature:**
```python
def f_context(args: argparse.Namespace): ...
```

**Parameters:** `args.choice` is either `None`, an existing group name, or the special value `"none"` or `"auto"` as admitted by the CLI parser.

**Display behavior:** When `args.choice is None`, obtains `ctx = gita.utils.get_context()`.
- If `ctx` is truthy, uses `group = ctx.stem` and prints exactly `<group>: <repo1> <repo2> ...` using `utils.get_groups()[group]["repos"]`. A stale context whose stem is not in `get_groups()` is not guarded and propagates the normal lookup error.
- If no context resolves but `auto.context` exists in the config directory, prints exactly `auto: none detected!`.
- Otherwise prints exactly `Context is not set`.

**Mutation behavior:** When `args.choice` is provided, `f_context` performs no display output and delegates to context-file replacement. The CLI form is `context [choice]`, where allowed choices are current group names plus `none` and `auto`.

The context-file replacement behavior used by both `gita.__main__.f_context` and `gita.__main__.f_group` is:
- If `auto.context` exists, it is treated as the old context file to mutate regardless of the `old` context argument.
- `new == "none"` deletes the old context file when one exists.
- Any other `new` renames the old context file to `<new>.context` when an old file exists, or creates an empty `<new>.context` when no old file exists.
- Consequently, the `new == ""` case used when deleting the active group renames the old file to `.context`; it is not the same as `none` deletion.

Later commands that accept omitted repo/group targets consume `gita.utils.get_context()` and use the returned stem as the active group, so the effective invariant is a single `*.context` marker file in the config directory, with `auto.context` resolved dynamically at read time.

<!-- Required symbol coverage: gita.__main__._group_name, gita.__main__.f_group, gita.utils.get_context, gita.utils.get_groups, gita.utils.get_relative_path, gita.__main__.f_context. -->

## Automatic hierarchical grouping

Automatic hierarchical grouping is the `gita add -a/--auto-group` workflow: after recursively finding repositories below one or more supplied roots, gita derives group names from the directory hierarchy above each repository leaf and stores those groups alongside manually maintained groups.

### Component: CLI integration for `add --auto-group`

The `add` command’s `-a` / `--auto-group` option recursively scans the provided path roots, registers only newly discovered repositories, and then derives groups from those newly added repositories. Paths accepted by the CLI are absolute by the time they reach the add handler; recursively discovered directory names receive only a lightweight trailing path-separator trim, not full path normalization.

Important behavior for this workflow:
- Dry-run mode short-circuits group creation. The add handler still discovers candidate repositories and delegates to repository-addition logic with `dry_run=True`, but then returns before calling `gita.utils.auto_group` or writing any group data.
- Only repositories added in the current `add -a` invocation are included in generated groups; pre-existing registry entries are not regrouped.
- The original root arguments are the grouping roots used for hierarchy derivation.
- When generated groups are non-empty, the CLI prints `Created {len(new_groups)} new group(s).` and appends them through the normal group-storage writer.
- Generated groups share the same `groups.csv` persistence rules as manual groups: rows use the standard group name / space-separated repos / path schema, and groups with an empty `repos` list are pruned by the shared writer before serialization.

### Component: Directory hierarchy key generation

#### Function: `gita.utils._generate_dir_hash`

**Import Path**: `from gita import utils`; access as `utils._generate_dir_hash`

**Signature:**
```python
def _generate_dir_hash(repo_path: str, paths: List[str]) -> Tuple[Tuple[str, ...], str]: ...
```

**Parameters:**
- `repo_path`: repository path to classify.
- `paths`: ordered candidate grouping roots.

**Returns:**
A tuple `(hash_parts, head)`:
- `hash_parts` is a tuple beginning with the matched root directory’s basename, followed by intermediate directory names between that root and the repository leaf.
- The repository’s own basename is excluded.
- `head` is the parent directory of the matched root.

Matching is order-sensitive: overlapping grouping roots are not resolved by longest prefix; the first usable root in the supplied `paths` sequence determines the result. Callers should provide roots that contain the repository path. With an empty `paths` sequence, the function returns `((), "")`; a non-containing root before any match is not treated as a valid classification input and may raise `TypeError`.

**Examples:**
- `utils._generate_dir_hash("/a/b/c/repo", ["/a/b"])` returns `(("b", "c"), "/a")`.
- For a repository directly under the root, such as `"/a/b/repo"` with root `"/a/b"`, the hash parts contain only `("b",)`.

### Component: Group definition derivation

#### Function: `gita.utils.auto_group`

**Import Path**: `from gita import utils`; access as `utils.auto_group`

**Signature:**
```python
def auto_group(repos: Dict[str, Dict[str, str]], paths: List[str]) -> Dict[str, Dict]: ...
```

**Parameters:**
- `repos`: mapping of repository name to a property mapping. `gita.utils.auto_group` only requires each property mapping to contain the key `"path"`; other repo fields such as `type` or `flags` are ignored by this function.
- `paths`: ordered parent roots used to derive group hierarchies.

**Returns:**
A mapping keyed by generated group name. Each value has this schema:
```python
{
    "repos": List[str],
    "path": str,
}
```

**Notes (Logic & Behavior):**
- For each repository, `gita.utils.auto_group` classifies `prop["path"]` with `gita.utils._generate_dir_hash`.
- Empty hierarchy keys are skipped.
- A repository contributes to every prefix level of its hierarchy key. Group names are formed by joining the directory-prefix components with `"-"`; group paths are the filesystem paths represented by the same prefix.
- Repo names are appended to each group’s `repos` list in the iteration order of the input `repos` mapping. The function does not sort membership lists.
- Generated group names are not validated against existing group names or repository names before being returned or appended, so callers should avoid root layouts that would create collisions.

**Examples:**
```python
utils.auto_group(
    {"r1": {"path": "/a/b//repo1"}, "r2": {"path": "/a/b/repo2"}},
    ["/a/b"],
)
```
returns:
```python
{"b": {"repos": ["r1", "r2"], "path": "/a/b"}}
```

```python
utils.auto_group(
    {"r1": {"path": "/a/b//repo1"}, "r2": {"path": "/a/b/c/repo2"}},
    ["/a/b"],
)
```
returns:
```python
{
    "b": {"repos": ["r1", "r2"], "path": "/a/b"},
    "b-c": {"repos": ["r2"], "path": "/a/b/c"},
}
```

Together, `gita.utils._generate_dir_hash` and `gita.utils.auto_group` define the directory-to-group transformation used by automatic hierarchical grouping.

## Multi-repo status dashboards

This ability powers `gita ll`: it selects the managed repositories, optionally narrows them by the resolved context or an explicit group, collects Git status fields for each repository, and renders deterministic one-line dashboard rows.

### Component: quiet Git diff probe

#### Function: `gita.info.run_quiet_diff`

**Import Path**: primary tested access is `from gita import info` then `info.run_quiet_diff`; direct import `from gita.info import run_quiet_diff` is also supported by the module.

**Signature:**
```python
def run_quiet_diff(flags: List[str], args: List[str], path) -> int: ...
```

**Parameters:**
- `flags`: extra Git flags inserted immediately after `git`.
- `args`: extra arguments appended after `git diff --quiet`.
- `path`: repository directory passed as `cwd`.

**Returns:** the subprocess `returncode` unchanged.

**Behavior contract:** runs exactly the argv form `['git'] + flags + ['diff', '--quiet'] + args` with `cwd=path` and `stderr=subprocess.DEVNULL`. It does not pass a `stdout` argument and does not inspect command output. Dashboard status collection uses this return code to distinguish clean vs changed comparisons and upstream relationship states.

### Component: dashboard row generation

#### Function: `gita.utils.describe`

**Import Path**: `from gita.utils import describe`

**Signature:**
```python
def describe(repos: Dict[str, Dict[str, str]], no_colors: bool = False) -> Iterator[str]: ...
```

**Parameters:**
- `repos`: mapping of repo name to repo properties. Dashboard rows require at least `prop['path']` and `prop['flags']` for each repo; registry entries may also include fields such as `type`.
- `no_colors`: disables coloring only for the branch/status field generated by the `branch` info item. Other enabled info items keep their own formatting behavior.

**Returns:** a generator/iterator yielding one formatted string per repository. If `repos` is empty, it yields nothing.

**Row layout contract:**
- Repositories are rendered in sorted repo-name order.
- The repo-name column width is `len(longest_repo_name) + 1`; each row begins with `f'{name:<{name_width}}'`.
- Enabled info renderers come from the active status-rendering configuration via `gita.info.get_info_funcs(no_colors=no_colors)` and are joined with exactly one space: `' '.join(...)`.
- If no info fields are enabled, each yielded line is just the padded repo name followed by the empty joined string.
- The default enabled items are `branch`, `commit_msg`, and `commit_time`, so a typical plain row has the shape `<padded-name><branch/status> <message> <time>`.

The branch/status info item formats its visible field as `f'{branch:<10} {symbols}'`, then left-justifies the whole field to width `18`. The bracketed `symbols` string uses the slot order **dirty, staged, stashed, untracked, relationship**, with empty slots omitted inside the brackets. With default symbols this can produce values such as `[*+?⇕]`, `[$∅]`, or `[?]`. When `no_colors=False`, the entire 18-character branch/status field is wrapped in the color for the computed relationship situation and terminated with `Color.end`; when `no_colors=True`, no ANSI codes are emitted by that branch/status field.

Concrete output contracts include:
```text
abc repo       [*+?⇕]  msg xx
repo \x1b[32mrepo       [?]    \x1b[0m msg xx
```
where the first example is color-suppressed and the second uses the default in-sync color.

### Component: `ll` CLI orchestration

#### Function: `gita.__main__.f_ll`

**Import Path**: `from gita.__main__ import f_ll`

**Signature:**
```python
def f_ll(args: argparse.Namespace): ...
```

**Expected namespace fields:**
- `args.group`: optional group name, normally constrained by the parser to existing groups.
- `args.no_colors`: boolean forwarded to `gita.utils.describe`.
- `args.g`: boolean selecting grouped output.

**Behavior contract:**
- Loads all repos from `utils.get_repos()`.
- If `args.group is None` and `utils.get_context()` returns a path, mutates `args.group` to `ctx.stem`. This uses the same resolved context semantics as the context feature, including auto-context resolution.
- If `args.group` is set, looks up `utils.get_groups()[args.group]['repos']` and filters the repo mapping to those names that still exist in the registry. A direct call with an unknown group propagates `KeyError`; this handler does not perform its own validation.
- Without grouped mode (`args.g` false), prints each yielded dashboard row verbatim via `print(line)`, adding only the normal trailing newline.
- With grouped mode (`args.g` true):
  - if the selected group has a non-empty member list, prints exactly `<group>:` on its own line and then prints each row with `print('  ', line)`, which creates a visible three-space prefix before the repo name;
  - otherwise iterates every group from `utils.get_groups().items()`, prints each `<group>:` heading even when no surviving repos will be shown under it, and renders only repos belonging to that group;
  - if there are no groups in this fallback grouped mode, nothing is printed.

The parser-facing `ll` command accepts an optional positional `group`, `-C/--no-colors`, and `-g`; parser choices usually prevent invalid group names before `f_ll` is called.

### Component: status semantics behind the branch/status field

The dashboard relationship situation is one of `no_remote`, `in_sync`, `local_ahead`, `remote_ahead`, or `diverged`. Dirty, staged, untracked, and stashed indicators are independent booleans rendered in the symbol slots described above. The upstream relationship is reduced as follows: compare upstream `@{u}` to local `@{0}`; return code `128` means `no_remote`, return code `0` means `in_sync`, and other differences are classified by comparing each side with the common merge-base so that local-only commits become `local_ahead`, remote-only commits become `remote_ahead`, and both sides having unique commits becomes `diverged`.

Default symbols are `dirty='*'`, `staged='+'`, `untracked='?'`, `stashed='$'`, `local_ahead='↑'`, `remote_ahead='↓'`, `diverged='⇕'`, `in_sync=''`, and `no_remote='∅'`. Default relationship colors are white for `no_remote`, green for `in_sync`, red for `diverged`, purple for `local_ahead`, and yellow for `remote_ahead`. The branch label shown in the branch/status field is the current symbolic branch name, falling back to an exact tag name when detached at a tag.

`gita.utils.describe` depends on the active info-item, layout, color, and symbol configuration documented under status rendering customization; this ability defines how those configured renderers are assembled into multi-repo dashboard rows. The CLI handler `gita.__main__.f_ll` is the entry point that prints those rows for `gita ll`.

## Status rendering customization

This ability customizes the rendering inputs used by `gita ll`: branch relationship colors, enabled information columns, persisted width defaults for truncation, and status symbols loaded from CSV configuration files.

### Component: Color scheme configuration

#### Class: `gita.info.Color`

**Import Path**: `from gita import info`; access as `info.Color` (canonical name `gita.info.Color`).

**Signature:**
```python
class Color(Enum): ...
```

`gita.info.Color` is the terminal color enum used by status rendering, group headings, and the `gita color` parser choices. `str(color)` must return `color.value`.

**Members and exact values:**

| member | value |
|---|---|
| `black` | `"\x1b[30m"` |
| `red` | `"\x1b[31m"` |
| `green` | `"\x1b[32m"` |
| `yellow` | `"\x1b[33m"` |
| `blue` | `"\x1b[34m"` |
| `purple` | `"\x1b[35m"` |
| `cyan` | `"\x1b[36m"` |
| `white` | `"\x1b[37m"` |
| `end` | `"\x1b[0m"` |
| `b_black` | `"\x1b[30;1m"` |
| `b_red` | `"\x1b[31;1m"` |
| `b_green` | `"\x1b[32;1m"` |
| `b_yellow` | `"\x1b[33;1m"` |
| `b_blue` | `"\x1b[34;1m"` |
| `b_purple` | `"\x1b[35;1m"` |
| `b_cyan` | `"\x1b[36;1m"` |
| `b_white` | `"\x1b[37;1m"` |
| `underline` | `"\x1B[4m"` |

Default branch relationship colors are stored as color **names**, not escape sequences: `no_remote -> white`, `in_sync -> green`, `diverged -> red`, `local_ahead -> purple`, and `remote_ahead -> yellow`. Rendering converts these names with `Color[name].value`.

#### Function: `gita.info.get_color_encoding`

**Import Path**: `from gita import info`; access as `info.get_color_encoding` (canonical name `gita.info.get_color_encoding`).

**Signature:**
```python
def get_color_encoding() -> Dict[str, str]: ...
```

**Returns:** the active color-name mapping for branch relationship situations.

**Behavior:**
- The function is `@lru_cache()` cached.
- It asks `common.get_config_fname("color.csv")` for the config path and uses that returned path verbatim.
- If that path is a file, it reads the first row with `csv.DictReader` and returns that row dictionary without filtering or validating keys.
- If no file exists, it returns the module-level default mapping object, not a copy.
- Because the returned dictionary is cached and mutable, in-process callers that change `color.csv` must call `get_color_encoding.cache_clear()` themselves before expecting a fresh read.

#### Function: `gita.__main__.f_color`

**Import Path**: `from gita import __main__`; access as `__main__.f_color` (canonical name `gita.__main__.f_color`).

**Signature:**
```python
def f_color(args: argparse.Namespace): ...
```

**Expected `args` fields:**
- `args.color_cmd`: `None`, `"ll"`, `"set"`, or `"reset"`.
- For `"set"`: `args.situation` and `args.color`.

**Behavior:**
- `None` and `"ll"` display available colors and the current mapping via the color display helper.
- `"set"` obtains `colors = info.get_color_encoding()`, mutates `colors[args.situation] = args.color`, and writes a one-row CSV to the path returned by `common.get_config_fname("color.csv")`. The CSV header order follows the current dictionary order.
- `"reset"` deletes the path returned by `common.get_config_fname("color.csv")` using missing-file-tolerant deletion.
- `f_color` does not clear `info.get_color_encoding`’s cache after `set` or `reset`.

### Component: Info columns and layout defaults

#### Function: `gita.info.get_info_items`

**Import Path**: `from gita import info`; access as `info.get_info_items` (canonical name `gita.info.get_info_items`).

**Signature:**
```python
def get_info_items() -> List[str]: ...
```

**Returns:** the ordered information item names used to build the `gita ll` render pipeline.

**Behavior:**
- This function is not cached.
- It asks `common.get_config_fname("info.csv")` for the path.
- If the file exists, it reads only the first CSV row with `csv.reader`, preserves row order, filters out names not in `ALL_INFO_ITEMS`, and does not deduplicate valid duplicates.
- If no file exists, it returns exactly `['branch', 'commit_msg', 'commit_time']`.
- Recognized items are `branch`, `branch_name`, `commit_msg`, `commit_time`, and `path`.

#### Function: `gita.__main__.f_info`

**Import Path**: `from gita import __main__`; access as `__main__.f_info` (canonical name `gita.__main__.f_info`).

**Signature:**
```python
def f_info(args: argparse.Namespace): ...
```

**Expected `args` fields:**
- `args.info_cmd`: `None`, `"ll"`, `"add"`, `"rm"`, or `"set-length"`.
- For `"add"` and `"rm"`: `args.info_item`.

**Behavior and output:**
- `None` and `"ll"` print the current configuration using Python `print` argument spacing:
  - `In use: <comma-joined enabled items>`
  - If there are disabled items, `Unused: <comma-joined disabled items>` where disabled items are sorted alphabetically from `ALL_INFO_ITEMS - enabled_items`.
  - With defaults, the exact output is `In use: branch,commit_msg,commit_time\nUnused: branch_name,path\n`.
- `"add"` appends `args.info_item` to the current list only if it is not already enabled, then writes the full list as one CSV row to `common.get_config_fname("info.csv")`.
- `"rm"` removes `args.info_item` only if it is currently enabled, then writes the full list as one CSV row to `common.get_config_fname("info.csv")`.
- No-op `add`/`rm` requests do not rewrite the file.
- `"set-length"` prints exactly `Settings are in <path>` where `<path>` is the result of `common.get_config_fname("layout.csv")`, then writes a one-row CSV with these defaults:
  ```python
  {
      "branch": 19,
      "symbols": 5,
      "branch_name": 27,
      "commit_msg": 0,
      "commit_time": 0,
      "path": 30,
  }
  ```
- `f_info` does not invalidate any cached rendering readers after writing files.

### Component: Supporting rendering contracts

`gita ll` consumes the above settings when constructing info functions and branch/status text.

- The width consumer `Truncate` loads `layout.csv` from `common.get_config_fname("layout.csv")` when present, reads the first row with `csv.DictReader`, and casts all widths to `int`. Its truncation behavior is: if a field has no configured width or the width is `0`, return the message unchanged; otherwise use an effective minimum width of `3`, return `message[:width-3] + "..."` when the message is too long, and left-justify shorter messages to the configured width.
- `get_symbols()` controls status symbol customization. It starts from the built-in mapping `dirty='*'`, `staged='+'`, `untracked='?'`, `stashed='$'`, `local_ahead='↑'`, `remote_ahead='↓'`, `diverged='⇕'`, `in_sync=''`, `no_remote='∅'`, and `''=''`. It is cached, reads the first row of `symbols.csv` via `csv.DictReader` when present, overlays provided keys onto the module default mapping, and returns that shared mapping. Only overridden symbol columns need to appear in the CSV.
- Branch/status rendering uses `get_symbols()` for the bracketed status symbols and `gita.info.get_color_encoding` for the branch relationship color unless `no_colors` is enabled. The enabled column order comes from `gita.info.get_info_items`.

## Per-repo git flag configuration

This ability lets `gita` store extra Git command-line flags on individual repo records and apply them whenever that repo is used by gita-managed Git commands, most commonly for bare or dotfiles-style setups requiring options such as `--git-dir` and `--work-tree`.

### Component: Repository flag schema and persistence

Per-repo flags are part of the shared repository registry schema. At runtime, each repo property mapping is heterogeneous:

```python
{
    "path": str,
    "type": str,
    "flags": List[str],
}
```

The registry CSV uses four fields in this order: `path`, `name`, `type`, `flags`. The `flags` field is stored on disk as a single space-delimited string. Empty flags are persisted as an empty fourth CSV field and reload as `[]`; a stored value such as `--haha --pp` reloads as `['--haha', '--pp']`. Repo loading filters entries through normal repository validation and `get_repos()` is cached, so callers that modify registry files and need fresh flag state in the same process must clear `get_repos.cache_clear()`.

When the full repo registry is rewritten after a flag update, all repo rows are written back, with the type column currently written as an empty field and the flags column reconstructed from the in-memory list.

Clone-config parsing uses a related five-field reader: `url`, `name`, `path`, `type`, `flags`. Repo rows with a non-empty `url` load `flags` with the same whitespace splitting rule. Group rows have an empty `url`; for those rows, membership comes from the `type` field split on `|`, and the `flags` field is ignored. The parser can read flags from such config files, but the current freeze output prints repo lines in the form `{url},{name},{path},` and therefore does not currently export stored per-repo flags.

### Component: `gita flags` CLI

The `flags` subcommand is the user-facing configuration surface, handled by `f_flags(args: argparse.Namespace)` through the main CLI parser.

**Signature:**
```python
def f_flags(args: argparse.Namespace): ...
```

**Parser forms:**
- `gita flags` defaults to list mode because `args.flags_cmd` is optional and the handler treats a missing value as `"ll"`.
- `gita flags ll` explicitly lists configured flags.
- `gita flags set <repo> <flags...>` updates one repo. In this mode:
  - `args.repo` is a single repo-name string selected from the current repo registry, not a list.
  - `args.flags` is `argparse.REMAINDER`, so it is a `List[str]` containing all remaining tokens and may be empty.

**List behavior:**
- Only repos whose `flags` list is non-empty are printed.
- Output follows the repo mapping iteration order, which reflects registry file order when loaded from CSV.
- Each line has exactly this format, using Python list representation for the flags:
  ```text
  <repo-name>: <python-list-repr>
  ```
  Example:
  ```text
  repo2: ['--haha', '--pp']
  ```
- If no repo has flags, the command prints nothing.

**Set behavior:**
- Updates `repos[args.repo]["flags"]` to `args.flags` exactly as parsed.
- Rewrites the full repo registry using write mode `"w"`.
- Prints no success message or confirmation on success.

### Component: Applying flags to Git execution

Stored flags are applied by the delegated-Git execution path; target resolution, context/group handling, and sync-vs-async selection remain part of the delegated command workflow rather than the flag feature itself.

Behavior contract:
- Flags are injected only for command vectors whose first token is exactly `"git"`.
- The flags are placed immediately after that initial `git` token, so a configured repo running a status command behaves like:
  ```text
  git <repo-flags...> status
  ```
- Non-Git command vectors and shell-mode commands are not modified by this rule.
- In normal synchronous execution and initial async execution, per-repo flags are included in the command vector for that repo.
- Current compatibility behavior for the async failure fallback is different: failed async delegated Git commands are rerun synchronously from the original command vector and do not reapply per-repo flags.

### Component: Status probes honoring repo flags

**Import Path:** `from gita import info` then access `info.run_quiet_diff(...)`.

#### Function: `info.run_quiet_diff`

**Signature:**
```python
def run_quiet_diff(flags: List[str], args: List[str], path) -> int: ...
```

**Parameters:**
- `flags`: per-repo Git flags to place immediately after `git`.
- `args`: additional arguments appended after `git diff --quiet`.
- `path`: working directory used as the subprocess `cwd`.

**Returns:**
- The subprocess return code as an `int`.

**Subprocess contract:**
Runs exactly this argv shape:

```python
['git'] + flags + ['diff', '--quiet'] + args
```

with `cwd=path` and `stderr=subprocess.DEVNULL`, then returns `result.returncode` unchanged.

Other Git-based status and metadata collection used by `gita ll` follows the same per-repo flag convention for its Git subprocesses, so dirty/staged/upstream checks and commit metadata collection respect the stored `flags` list without applying those flags to unrelated shell commands.

## Delegated git command execution

This ability runs predefined delegated Git commands, such as `fetch`, `pull`, `st`, `remote`, and JSON-defined custom commands, against selected managed repositories without requiring the caller to change directories. The central dispatcher is `gita.__main__.f_git_cmd`, which receives an argparse namespace prepared by the CLI, resolves repository targets, applies per-repo Git flags, and chooses synchronous or asynchronous execution.

### Component: Delegated command dispatcher

#### Function: `gita.__main__.f_git_cmd`

**Import Path**: `from gita.__main__ import f_git_cmd`

**Signature:**
```python
def f_git_cmd(args: argparse.Namespace): ...
```

**Parameters / expected namespace fields:**
- `args.cmd`: a mutable command list. Normal delegated Git commands are token lists such as `["git", "fetch"]`; shell-backed command definitions are represented as a one-element list containing the whole shell command string.
- `args.repo`: the parsed repo/group positional values used when `_parsed_repos` is not present.
- `args.shell`: boolean passed to synchronous `subprocess.run(..., shell=args.shell)`.
- `args.async_blacklist`: a set of command names that should suppress async execution when matched by the rule below.
- `args._parsed_repos` optional: a pre-resolved mapping of repo name to repo properties. Each selected repo property must provide at least `"path"` and `"flags"`.

**Returns:** No explicit return value.

**Raises / exits:** `f_git_cmd` does not define custom exceptions or convert Git failures into a structured result. It lets subprocess behavior and supporting helpers determine process-level failure handling. The normal CLI-fed Git command shape has at least two tokens because the dispatcher consults `args.cmd[1]` for async suppression.

**Target selection contract:**
- If the argparse namespace contains the `_parsed_repos` key, `args._parsed_repos` is used directly, including when that mapping is empty.
- Otherwise, the dispatcher resolves `args.repo` with the repository/group parser used elsewhere in the CLI and uses only the returned repo mapping; any returned “rest” tokens are ignored and are not appended to `args.cmd` or validated here.
- Repository and group expansion is delegated to that parser: explicit repo names select those repos, group names expand to their member repos, and commands that allow omitted targets can fall back to current context or all repos.
- For normal two-or-more-token Git commands, an empty resolved repo mapping is a silent no-op: no path is printed and no subprocess or async task is launched.
- `f_git_cmd` does not sort targets. Execution follows the iteration order of the resolved repo mapping.

**Per-repo command construction:**
- For every selected repository, the dispatcher starts from a shallow copy of `args.cmd`.
- If the command copy begins exactly with the string `"git"` and the repo property has a truthy `"flags"` list, those flags are inserted immediately after `"git"`. For example, `["git", "status"]` becomes `["git", *flags, "status"]` for that repo.
- The original `args.cmd` object is still used by the async retry path described below, so retry behavior does not include this per-repo transformation.

**Execution mode selection:**
- Synchronous execution is used when `len(repos) == 1` **or** `args.cmd[1] in args.async_blacklist`.
- Otherwise, asynchronous execution is used.
- The blacklist check is intentionally based on the second token of `args.cmd` (for example, `"fetch"` in `["git", "fetch"]`), not on the parser subcommand name or the full command string. This means `disable_async` works as intended for command definitions whose CLI command name matches the Git subcommand token being checked, and may not suppress async for custom aliases whose name differs from `args.cmd[1]`.

**Observable side effects:**
- In synchronous mode, for each repo in mapping order, the dispatcher prints the repo filesystem path as a raw line, then calls:
  ```python
  subprocess.run(cmds, cwd=path, shell=args.shell)
  ```
  where `cmds` is the repo-specific command list after any flag insertion.
- In asynchronous mode, the dispatcher does not print each path before launching work. It submits one async task per repo, in mapping order, using the repo name, repo path, and that repo’s command list. The async helper is exec-style: `f_git_cmd` passes the list unchanged and does not add special shell handling for shell-backed command definitions on this path.
- After async execution, each truthy result is treated as a failed repo path. For each failed path, the dispatcher prints that path as a raw line and retries with exactly:
  ```python
  subprocess.run(args.cmd, cwd=path)
  ```
  This retry has Python’s default `shell=False`, does not pass `shell=args.shell`, and reruns the original `args.cmd` without re-inserting repo-specific Git flags.

### Component: CLI-fed command definitions

Dynamic delegated subcommands are created from the merged command-definition mapping loaded by the CLI. The fields relevant to `gita.__main__.f_git_cmd` are:

- `cmd` (required): command text. For ordinary delegated commands the CLI converts it with `.split()` before storing it as `args.cmd`; for definitions with `shell` truthy, the CLI stores `[cmd]` instead.
- `allow_all`: when truthy, the generated `repo` positional accepts zero or more repo/group values, so omitted targets are valid and are resolved by the target parser.
- `shell`: when truthy, `args.shell` defaults to `True`; otherwise it defaults to `False`.
- `disable_async`: after parsing, the CLI builds `args.async_blacklist` as the set of command-definition names whose data has this field truthy. `f_git_cmd` then applies the second-token matching rule above.

Examples of effective behavior: a single selected repo for `fetch` runs synchronously as `["git", "fetch"]` in that repo path with `shell=False`; multiple selected repos for the same command are dispatched asynchronously unless the second command token is present in `args.async_blacklist`.

## Arbitrary git and shell delegation

This ability provides the two catch-all delegation modes: `super` runs arbitrary Git subcommands or aliases, while `shell` runs arbitrary shell command strings. Both modes first parse an optional leading repo/group prefix, then execute the remaining command in each selected repository.

### Component: Shared free-form target parsing

#### Function: `gita.utils.parse_repos_and_rest`

**Import Path**: primary tested form is `from gita import utils`, accessed as `utils.parse_repos_and_rest`.

**Signature:**
```python
def parse_repos_and_rest(
    input: List[str],
    quote_mode: bool = False,
) -> Tuple[Dict[str, Dict[str, str]], List[str]]: ...
```

**Parameters:**
- `input`: tokenized tail arguments after a delegated command name, such as the `man` list used by `super` and `shell`.
- `quote_mode`: when true, validates the quoted-command form. Default is `False`.

**Returns:**
A pair `(repos, rest)`:
- `repos` is a mapping keyed by repo name. Each value is the normal repo property dict used by `get_repos()`, including at least `path`, `type`, and `flags`.
- `rest` is `input[i:]`, where `i` is the first token not consumed as a repo/group name. If every token is a repo/group name, `i` is advanced to the end and `rest == []`. For an empty `input`, `rest == []`.

**Behavior:**
- Loads the current repo and group mappings, then consumes tokens from the beginning of `input` only while each token is an existing repo name or group name. Parsing stops permanently at the first non-target token; later tokens are never scanned for more repo/group names.
- If no explicit target names were consumed and a current context exists, the context stem is used as the sole target name.
- If there are still no target names, the returned repo mapping is the `get_repos()` mapping itself, preserving its keys and iteration order.
- If target names are present, a new mapping is built in consumed-name order. Repo names insert that repo. Group names expand their stored `repos` list and insert each member by repo key. Duplicate repo keys collapse into one mapping entry; later insertions update the value for that key.
- Group expansion assumes group members are valid repo keys in the repo registry.
- In `quote_mode`, the accepted shape is exactly one remaining command token after the optional repo/group prefix. If a first non-target token exists but more than one token remains, it prints:
  ```text
  <token> is not a repo or group
  ```
  and exits with `SystemExit(2)`.

### Component: Shell-mode delegation

#### Function: `gita.__main__.f_shell`

**Import Path**: `from gita.__main__ import f_shell`

**Signature:**
```python
def f_shell(args: argparse.Namespace): ...
```

**Required `args` fields:**
- `args.man`: list of remaining CLI tokens.
- `args.quote_mode`: boolean forwarded to `gita.utils.parse_repos_and_rest`.

**Behavior:**
- Calls `gita.utils.parse_repos_and_rest(args.man, args.quote_mode)` to obtain selected repos and shell command tokens.
- If no command tokens remain, prints exactly `Missing commands` and exits with `SystemExit(2)`.
- Joins the remaining tokens with single spaces to form the shell command string.
- Iterates `repos.items()` in mapping order. For each repo, runs:
  ```python
  subprocess.run(
      command_string,
      cwd=repo_props["path"],
      shell=True,
      stdout=subprocess.PIPE,
      stderr=subprocess.STDOUT,
  )
  ```
- The subprocess return code is not converted into an exception or structured result. Captured stdout and stderr are merged, decoded, and printed for each repo with every captured line prefixed as `<repo-name>: `. Empty captured output still results in a print call for that repo.
- The function returns no explicit value.

### Component: Arbitrary Git delegation (`super` mode)

#### Function: `gita.__main__.f_super`

**Import Path**: `from gita.__main__ import f_super`

**Signature:**
```python
def f_super(args: argparse.Namespace): ...
```

**Required `args` fields:**
- `args.man`: list of remaining CLI tokens.
- `args.quote_mode`: boolean forwarded to `gita.utils.parse_repos_and_rest`.
- `args.async_blacklist`: required by the downstream delegated Git executor for multi-repo execution.

**Behavior:**
- Calls `gita.utils.parse_repos_and_rest(args.man, args.quote_mode)` to obtain selected repos and Git command tokens.
- If no command tokens remain, prints exactly `Missing commands` and exits with `SystemExit(2)`.
- Mutates the provided namespace in place before delegating:
  - `args.cmd = ["git"] + command_tokens`
  - `args._parsed_repos = repos`
  - `args.shell = False`
- Delegates to the normal Git command executor, so after this rewrite `gita.__main__.f_super` has the same execution semantics as predefined delegated Git commands: repo-specific Git flags are inserted after `git`, single-repo or blacklisted commands run synchronously, and eligible multi-repo commands use the asynchronous batch path with its normal fallback behavior.
- The function returns no explicit value.

### Component: CLI contract for `super` and `shell`

The top-level CLI registers both `super` and `shell` with a positional `man` argument using `nargs=argparse.REMAINDER`, not `nargs="+"`. This allows command-like tokens and option-like tokens to be captured without further argparse interpretation, and it also means the handler, not argparse, reports a missing delegated command. Both subcommands also accept `-q` / `--quote-mode` as a boolean flag.

Effective forms are:
- `gita super [repo-or-group ...] <git-subcommand-or-alias ...>` → runs `git <git-subcommand-or-alias ...>` in each selected repo.
- `gita shell [repo-or-group ...] <shell command ...>` → runs the joined shell command string in each selected repo.
- With no repo/group prefix, the target set is the resolved current context group when present; otherwise it is all registered repos.

## Asynchronous batch execution

This ability provides the async subprocess layer used when `gita` runs the same operation across multiple repositories. It launches non-interactive per-repo processes concurrently, labels their output with the repo name, and reports failed repo paths so selected callers can decide whether to retry synchronously.

### Component: Direct async utility interfaces

#### Function: `gita.utils.run_async`

**Import Path**: `from gita import utils` then access `utils.run_async`.

**Signature:**
```python
async def run_async(repo_name: str, path: str, cmds: List[str]) -> Union[None, str]: ...
```

**Parameters:**
- `repo_name`: repository label used only for output prefixes.
- `path`: working directory for the subprocess, passed as `cwd`.
- `cmds`: argv-style command list. The command is executed directly with `asyncio.create_subprocess_exec(*cmds)`; this interface does not provide shell parsing.

**Returns:**
- `None` when the subprocess return code is `0`.
- The original `path` value when the subprocess return code is nonzero.

**Raises:**
- Does not convert subprocess creation errors; exceptions from `asyncio.create_subprocess_exec` may propagate.

**Behavior contract:**
- Creates the subprocess with `stdin=asyncio.subprocess.DEVNULL`, `stdout=asyncio.subprocess.PIPE`, `stderr=asyncio.subprocess.PIPE`, `start_new_session=True`, and `cwd=path`.
- Waits for completion with `communicate()` before printing any captured output.
- If captured stdout is non-empty, prints it first. If captured stderr is non-empty, prints it second.
- Every emitted line in each captured stream is prefixed exactly as `<repo_name>: ` while preserving the stream’s original line endings. Each formatted stream is then printed as one block, so a stream ending in `\n` produces one additional trailing newline in terminal output. For example, stdout text `"a\nb\n"` from repo `r` is emitted as `"r: a\nr: b\n\n"`.
- Stderr output alone is not considered a failure; only the subprocess return code controls the returned value.

#### Function: `gita.utils.exec_async_tasks`

**Import Path**: `from gita import utils` then access `utils.exec_async_tasks`.

**Signature:**
```python
def exec_async_tasks(tasks: Iterable[Coroutine]) -> List[Union[None, str]]: ...
```

**Parameters:**
- `tasks`: an iterable of coroutine objects, commonly produced by calls to `gita.utils.run_async(...)`. Callers may pass a list or a generator expression.

**Returns:**
- The list returned by `asyncio.gather(*tasks)`, preserving gather order. With `gita.utils.run_async`, each element is either `None` for success or a failed repository path.

**Behavior contract:**
- On Windows, creates a new `asyncio.ProactorEventLoop()` and installs it with `asyncio.set_event_loop(loop)`.
- On other platforms, uses `asyncio.get_event_loop()`.
- Runs all provided coroutines concurrently with `loop.run_until_complete(asyncio.gather(*tasks))`.
- Always closes the loop it used before returning or propagating an exception.

### Component: Delegated Git command integration

The delegated command dispatcher, `gita.__main__.f_git_cmd`, is the main integration point for async batch execution. It resolves target repos, builds a per-repo command vector, and chooses synchronous or asynchronous execution.

**Behavior contract:**
- Async execution is selected only when more than one repository is targeted and the command is not disabled by the async blacklist check. Single-repo commands and blacklisted commands run synchronously with `subprocess.run(cmds, cwd=path, shell=args.shell)` after printing the repo path.
- Before async launch, repo-specific Git flags are inserted only when the per-repo command vector starts with the literal token `"git"`; flags are inserted immediately after that token.
- In async mode, one `gita.utils.run_async(repo_name, prop["path"], cmds)` coroutine is created per selected repo and passed to `gita.utils.exec_async_tasks`.
- Any truthy value returned from the async batch is interpreted as a failed repo path. For delegated Git commands only, each such path is printed and rerun synchronously with `subprocess.run(args.cmd, cwd=path)` so commands that need interactive input can be retried.
- That retry path uses `args.cmd` directly, so it does not preserve per-repo Git flags and does not pass `shell=args.shell`.
- The blacklist is built from delegated command definitions but the dispatcher compares it to the second token of `args.cmd`; definitions whose public command name differs from the underlying Git subcommand should not rely on this mechanism unless they account for that comparison.

### Component: Scope exclusions and clone batching

`gita shell` does not use this async layer: it runs each selected repo synchronously with `subprocess.run(..., shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)` and then applies the same visible repo-prefixing style to captured output. `gita.utils.run_async` should be treated as an argv-based, non-interactive subprocess helper rather than a shell-command executor.

Batch clone from a freeze/config file uses the same async utilities but not the delegated-command retry semantics. In `gita.__main__.f_clone`, file-based clone mode dispatches tasks through `gita.utils.exec_async_tasks` and ignores the returned error list; failed clone tasks are not synchronously retried by that workflow. The command vectors are:
- without preserve-path: `["git", "clone", url]`
- with preserve-path: `["git", "clone", url, original_path]`

For these clone tasks, `repo_name` is the configured repo key and the subprocess working directory is the requested clone directory or `Path.cwd()` when no directory is supplied.

## Freeze and clone workflows

This workflow pairs `gita freeze` with `gita clone`: freeze emits repository and group metadata in a clone-oriented CSV stream, while clone can either clone one URL and register it with gita or dispatch a batch of clone commands from a saved freeze/config file.

### Component: Freeze export

#### Function: `gita.__main__.f_freeze`

**Import Path**: `from gita.__main__ import f_freeze`
**CLI entry path**: `gita.__main__.main(["freeze", ...])`

**Signature:**
```python
def f_freeze(args): ...
```

**Parameters:**
- `args.group`: optional group name. If `None` and `utils.get_context()` returns a context path, `gita.__main__.f_freeze` mutates `args.group` to `ctx.stem` and freezes that group.

**Returns:**
- No explicit return value; output is written to stdout.

**Freeze output contract:**
- Repository rows use the CSV field order `(url, name, path, type, flags)`, but freeze-generated repo rows only populate the first three fields and leave `type`/`flags` empty:
  ```text
  {url},{repo_name},{repo_path},
  ```
  Therefore freeze output does not round-trip stored repo `type` or per-repo `flags`, even though the clone-file parser can accept those fields.
- For each repo, the remote URL is discovered with:
  ```python
  subprocess.run(["git", "remote", "-v"], cwd=path, universal_newlines=True, capture_output=True)
  ```
  If the command returns `0`, the URL is the second whitespace-separated token from the first stdout line. Repos whose lookup yields no URL are omitted, because empty URL is treated as already seen.
- Duplicate remote URLs are suppressed; only the first repo encountered for a distinct non-empty URL is printed.
- Group rows use empty `url`, `name=<group_name>`, `path=<group_path>`, and put the pipe-separated repo list in the fourth field (`type` position); the fifth field is unused:
  ```text
  ,{group_name},{group_path},{repo1|repo2|...}
  ```
- If a group is active, repo rows are limited to that group’s members that are still present in `utils.get_repos()`, and exactly one group row is printed for the active group. Without an active group, all groups are printed after the repo rows.
- Ordering follows the mappings/lists already returned by the registry helpers: unscoped repo rows follow `utils.get_repos().items()`, scoped repo rows follow the selected group’s repo list, and unscoped group rows follow `utils.get_groups().items()`.

**Raises / failure behavior:**
- A bad `args.group` propagates the underlying `KeyError` from `utils.get_groups()[group_name]`.
- Non-zero `git remote -v` results do not raise by themselves; they simply produce no repo row unless `subprocess.run` itself raises an exception.

### Component: Clone execution

#### Function: `gita.__main__.f_clone`

**Import Path**: primary tested form `from gita import __main__; __main__.f_clone(...)`
Also importable as `from gita.__main__ import f_clone`.

**Signature:**
```python
def f_clone(args: argparse.Namespace): ...
```

**Expected `args` fields:**
- `args.clonee`: URL to clone, or a clone/freeze configuration filename when `args.from_file` is true.
- `args.directory`: base working directory. When truthy, it is used directly as `cwd`; when falsey, `Path.cwd()` is used.
- `args.from_file`: selects batch clone from a config file when true.
- `args.preserve_path`: in batch mode, adds each saved repo path as the destination argument to `git clone`.
- `args.dry_run`: when true, prints clone commands instead of executing.
- `args.group`: meaningful for single-URL clone; it is preserved and passed through to `f_add`, so the cloned repo can be added to an existing group. Batch mode ignores this field.

**Returns:**
- No explicit return value.

**Single-URL mode (`args.from_file == False`):**
- Runs exactly:
  ```python
  subprocess.run(["git", "clone", args.clonee], cwd=path)
  ```
  where `path` is `args.directory` if supplied, otherwise `Path.cwd()`.
- It then auto-registers the cloned repository by mutating the same namespace and calling `f_add(args)`.
- The inferred cloned path is:
  ```text
  os.path.join(path, args.clonee.split("/")[-1].split(".")[0])
  ```
  This derives the directory from the last URL segment and keeps only the text before the first dot.
- Before calling `f_add`, it sets:
  - `args.paths = [cloned_path]`
  - `args.recursive = False`
  - `args.auto_group = False`
  - `args.bare = False`
  - `args.skip_submodule = False`
- `args.group` is not overwritten, so normal add/group behavior applies. Subprocess return codes are not checked before registration is attempted.

**Batch mode from file (`args.from_file == True`, non-dry-run):**
- Loads `(repos, groups)` from `gita.io.parse_clone_config(args.clonee)`.
- The parsed `groups` value is ignored: batch cloning only dispatches clone commands and does not register cloned repos or restore group definitions.
- For each parsed repo entry, the async task label is the repo name and the task working directory is the base directory (`args.directory` or `Path.cwd()`), not the saved repo path.
- Without preserved paths, each async command is:
  ```python
  ["git", "clone", repo["url"]]
  ```
- With `args.preserve_path` true, each async command is:
  ```python
  ["git", "clone", repo["url"], repo["path"]]
  ```
- Commands are dispatched through the same async execution helpers used by other batch workflows.

**Dry-run behavior:**
- For a single URL, dry run prints exactly:
  ```text
  git clone {args.clonee}
  ```
  and returns without using `args.directory`.
- For `args.from_file == True`, the current behavior is a compatibility quirk: it calls `gita.io.parse_clone_config(args.clonee)` and attempts to iterate the top-level returned object as if each element unpacked into `(url, repo_name, abs_path)`, printing `git clone {url} {abs_path}` for each successful unpack. With the normal parser return shape `(repos, groups)`, this is not a reliable per-repo dry-run loop and may raise a normal Python unpacking error depending on the dictionaries being iterated.

**Raises / failure behavior:**
- `gita.__main__.f_clone` does not define custom exceptions and does not handle non-zero clone return codes.
- Exceptions from `subprocess.run`, `gita.io.parse_clone_config`, async dispatch, or the delegated `f_add` call propagate.

### Component: Clone/freeze file schema

The supporting parser `gita.io.parse_clone_config` reads the file format used by batch clone. It returns `(repos, groups)`, where `repos` is keyed by repo name and each repo value supplies at least `url`, `path`, `type`, and `flags` (with `flags` split into a list). `groups` is keyed by group name and each value supplies `path` and a repo-name list filtered to repos already parsed earlier in the file.

Rows with a non-empty first field are repo rows using `(url, name, path, type, flags)`. Rows with an empty first field are group rows; their membership is read from the fourth field as `repo1|repo2|...`. Missing or empty config files produce empty mappings; malformed CSV is not converted into a custom error.

## Custom command extension

This ability is the JSON-backed extension point for delegated subcommands: a shipped command-definition file provides the default delegated Git commands, and `gita.utils.get_cmds_from_files` overlays optional user definitions so custom commands can be added or default commands replaced.

### Component: Command definition loading

#### Function: `gita.utils.get_cmds_from_files`

**Import Path**: `from gita import utils` then access `utils.get_cmds_from_files`.

**Signature:**
```python
def get_cmds_from_files() -> Dict[str, Dict[str, str]]: ...
```

**Description:**
Loads delegated command definitions from JSON and returns one merged mapping keyed by gita subcommand name.

**File sources and precedence:**
1. The packaged default command file is always opened and parsed first from `os.path.join(os.path.dirname(gita.utils.__file__), "cmds.json")`. This file is required repository/package data; it is not optional.
2. The user command file is `os.path.join(gita.common.get_config_dir(), "cmds.json")`. It is opened and parsed only when it exists as a file and has nonzero size.
3. User commands are merged over defaults with top-level replacement semantics. A same-name custom command replaces the entire default command object for that name; nested fields are not deep-merged.

**Returns:**
A raw merged dictionary such as:
```python
{
    "command_name": {
        "cmd": "git ..." or "shell command ...",
        "help": "help text",
        "allow_all": True,
        "disable_async": True,
        "shell": True,
    },
}
```
The return annotation is `Dict[str, Dict[str, str]]`, but callers rely on boolean values remaining booleans for `allow_all`, `disable_async`, and `shell`. The function does not validate, normalize, coerce, or copy inner command objects beyond JSON loading and the top-level merge.

**Raises:**
- `json.JSONDecodeError` propagates if the packaged JSON or loaded user JSON is malformed.
- Missing or unreadable packaged defaults propagate the underlying file-open exception, because the packaged file is opened unconditionally.
- The user file produces file/JSON errors only when it both exists and is non-empty; an absent or empty user `cmds.json` is ignored.

### Component: Shipped default command file contract

The packaged `cmds.json` is part of the public CLI behavior because `gita.__main__.main` dynamically exposes these entries as delegated subcommands. A compatible package must ship defaults for these command names:

- Plain `cmd`/`help` entries: `br`, `clean`, `diff`, `last`, `merge`, `patch`, `rebase`, `reflog`, `remote`, `reset`, `stash`, `tag`.
- Entries with `allow_all: true`: `fetch`, `lo`, `pull`, `push`, `stat`, `st`.
- Entries with `disable_async: true`: `difftool`, `log`, `mergetool`, `show`.

The default command payloads are the delegated Git command strings used by the CLI, including: `br -> "git branch -vv"`, `fetch -> "git fetch"`, `pull -> "git pull"`, `push -> "git push"`, `st -> "git status"`, `stat -> "git diff --stat"`, `remote -> "git remote -v"`, `log -> "git log"`, and `show -> "git show"`. Each entry also carries human-readable `help` text used as argparse help/description.

### Component: Merged command schema consumed by the CLI

`gita.__main__` consumes the mapping returned by `gita.utils.get_cmds_from_files` to create one argparse subparser per command. The recognized keys are:

- `cmd` (required): command payload string. Non-shell entries are split on whitespace before execution. Shell entries are passed downstream as a one-element list containing the full string.
- `help`: text used for parser help and description.
- `allow_all`: when truthy, the generated `repo` positional accepts zero or more repo/group names and may run against all repos when no explicit target or context narrows selection. Without it, at least one repo or group is required.
- `disable_async`: when truthy, the command name is included in `args.async_blacklist`, causing delegated execution to use the synchronous path for that command.
- `shell`: when truthy, the generated parser defaults `args.shell` to `True` and wraps `cmd` as a single string element. The parser still defines `-s/--shell` with `default=is_shell` and `type=bool`; this option is not implemented as a `store_true` flag.

### Component: Customization contract

To extend gita, place a JSON object at `<config-dir>/cmds.json`, where `<config-dir>` is supplied by `gita.common.get_config_dir()`. Define each top-level key as the desired subcommand name and each value as a complete command object using the schema above. Reusing a shipped command name overrides that default wholesale; adding a new name creates a new delegated subcommand during parser construction. Empty custom files have no effect.

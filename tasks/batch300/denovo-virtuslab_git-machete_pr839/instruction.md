Implement the Python repository from scratch in `/workspace/git-machete` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`git-machete` is a production-ready command-line tool for managing stacked branches in a Git repository. It helps developers keep a branch dependency tree explicit, understand how each branch relates to its parent and remote, and perform routine synchronization work—especially rebases, merges, pushes, and pull-request maintenance—without losing track of a multi-branch workflow.

The repository is centered on the `git machete` CLI, implemented in Python and distributed as a Git subcommand. Its core model is a branch layout stored in the repository’s `.git/machete` file: an indentation-based definition of parent/child branch relationships, optionally enriched with per-branch annotations and qualifiers. From that layout, git-machete can render a bird’s-eye status view, navigate the managed branch tree, infer or edit branch structure, and automate history-updating operations while delegating low-level repository changes to Git itself.

Major workflows include:
- **Branch layout management**: discover, edit, validate, and persist the managed branch tree in `.git/machete`.
- **Repository inspection and navigation**: show status, list commits, query parent/child relationships, and move through the managed stack.
- **Synchronization and cleanup**: update or traverse branches against parents and remotes, fast-forward with `advance`, slide out obsolete branches, and remove unmanaged or untracked branches.
- **History-aware branch operations**: compute fork points and use them to drive diff, log, reapply, and squash workflows.
- **GitHub integration and customization**: check out or create pull requests, retarget PRs, sync PR metadata into annotations, and customize behavior through hooks and annotation qualifiers such as `rebase=no` or `push=no`.

## CLI command orchestration

This layer provides the public `git machete ...` entry point: it builds the command parser, normalizes command-line and git-config inputs into one option object, sets output-mode globals, performs dispatch-time validation, creates the definition-file precondition, and maps user-facing failures to consistent exit statuses.

### Component: Public CLI module surface

#### Function: `git_machete.cli.launch`

**Import Path:** `from git_machete.cli import launch` (also available as `git_machete.cli.launch` after importing the module)

**Signature:**
```python
def launch(orig_args: List[str]) -> None: ...
```

**Behavior:**
- Parses `orig_args` as arguments after `git machete`.
- Applies git-config defaults before overlaying explicit CLI options; currently `machete.traverse.push` sets both tracked and untracked traverse-push defaults when present.
- Normalizes parsed arguments into `git_machete.options.CommandLineOptions`, validates option combinations, then sets global formatting/logging flags before command execution.
- With no arguments, prints the short general help and exits with `ExitCode.ARGUMENT_ERROR`.
- The `help` subcommand prints formatted help and exits with `ExitCode.SUCCESS`; `version` prints `git-machete version {__version__}` and exits success.
- The global `--version` argparse path prints `git machete version {__version__}`.
- Common options are `--debug`, `-h/--help`, `--version`, and `-v/--verbose`. `-h/--help` uses a custom help action that prints git-machete formatted help and exits success for real commands; `config`, `format`, and `hooks` are help topics rather than executable subcommands, so `<topic> --help` is an argument error.
- After help/version short-circuits, a `MacheteClient` is instantiated. If its selected definition-file path is missing, an empty file is created before dispatch. If that path is a directory, `launch` raises `MacheteException` with: `<path> is a directory rather than a regular file, aborting`.
- At the end of command handling, if the initial current directory no longer exists, a warning is emitted: `current directory <initial> no longer exists, the nearest existing parent directory is <parent>`.

**Dispatch-time validation messages:**
- `github --draft` outside `create-pr`: `'--draft' option is only valid with 'create-pr' subcommand.`
- `github --all`, `--by`, or `--mine` outside `checkout-prs`: `'--<name>' argument is only valid with 'checkout-prs' subcommand.`
- GitHub positional `pr_no` outside `checkout-prs`: `'pr_no' option is only valid with 'checkout-prs' subcommand.`
- `github checkout-prs` must receive exactly one selector among `--all`, `--by`, `--mine`, and `pr-no`; otherwise: `'checkout-prs' subcommand must take only one of the following options: --all, --by, --mine, pr-no`.
- `show current <branch>` raises `` `show current` with a <branch> argument does not make sense ``.
- `traverse --start-from` accepts only `here`, `root`, `first-root`; invalid values raise `Invalid argument for `--start-from`. Valid arguments: `here|root|first-root`.`
- `traverse --return-to` accepts only `here`, `nearest-remaining`, `stay`; invalid values raise `Invalid argument for `--return-to`. Valid arguments: `here|nearest-remaining|stay`.`

**Exit behavior:** `EOFError` exits with `ExitCode.END_OF_FILE_SIGNAL`; `KeyboardInterrupt` with `ExitCode.KEYBOARD_INTERRUPT`; `argparse.ArgumentError` and `argparse.ArgumentTypeError` print the short usage before exiting with `ExitCode.ARGUMENT_ERROR`; `MacheteException` exits with `ExitCode.MACHETE_EXCEPTION`; `StopInteraction` is swallowed.

#### Module-level public data in `git_machete.cli`

**Import Paths:**
- `from git_machete.cli import alias_by_command`
- `from git_machete.cli import commands_and_aliases`

```python
alias_by_command: Dict[str, str]
commands_and_aliases: List[str]
```

`alias_by_command` is exactly `{'diff': 'd', 'edit': 'e', 'go': 'g', 'log': 'l', 'status': 's', 'traverse': 't'}`; alias values are unique. `commands_and_aliases` is the help-choice list in this order: `add`, `advance`, `anno`, `clean`, `config`, `delete-unmanaged`, `diff`, `discover`, `edit`, `file`, `fork-point`, `format`, `github`, `go`, `help`, `hooks`, `is-managed`, `list`, `log`, `reapply`, `show`, `slide-out`, `squash`, `status`, `traverse`, `update`, `version`, followed by `diff`, `edit`, `go`, `log`, `status`, `traverse` again.

#### Exit codes

**Import Path:** `from git_machete.exceptions import ExitCode`

`ExitCode` is an `IntEnum` with `SUCCESS = 0`, `MACHETE_EXCEPTION = 1`, `ARGUMENT_ERROR = 2`, `KEYBOARD_INTERRUPT = 3`, and `END_OF_FILE_SIGNAL = 4`.

### Component: Normalized option state

#### Class: `git_machete.options.CommandLineOptions`

**Import Path:** `from git_machete.options import CommandLineOptions`

**Signature:**
```python
class CommandLineOptions:
    def __init__(self) -> None: ...
    def validate(self) -> None: ...
```

A mutable state object populated by CLI parsing and config defaults. Constructor-created attributes and defaults are:

```python
opt_as_root: bool = False
opt_branch: Optional[AnyBranchName] = None
opt_checked_out_since: Optional[str] = None
opt_color: str = "auto"
opt_debug: bool = False
opt_delete: bool = False
opt_down_fork_point: Optional[AnyRevision] = None
opt_draft: bool = False
opt_fetch: bool = False
opt_fork_point: Optional[AnyRevision] = None
opt_inferred: bool = False
opt_list_commits: bool = False
opt_list_commits_with_hashes: bool = False
opt_merge: bool = False
opt_n: bool = False
opt_no_detect_squash_merges: bool = False
opt_no_edit_merge: bool = False
opt_no_interactive_rebase: bool = False
opt_onto: Optional[LocalBranchShortName] = None
opt_override_to: Optional[str] = None
opt_override_to_inferred: bool = False
opt_override_to_parent: bool = False
opt_push_tracked: Optional[bool] = True
opt_push_untracked: Optional[bool] = True
opt_return_to: str = "stay"
opt_roots: List[LocalBranchShortName] = []
opt_start_from: str = "here"
opt_stat: bool = False
opt_sync_github_prs: bool = False
opt_unset_override: bool = False
opt_verbose: bool = False
opt_yes: bool = False
```

**Normalization contract:** `--no-push` sets both push flags false; `--push` sets both true; `--push-untracked` and `--no-push-untracked` affect only `opt_push_untracked`; `-L/--list-commits-with-hashes` also enables `opt_list_commits`; `-W` implies fetch plus whole-traversal defaults; `-w/--whole` implies `opt_start_from = "first-root"`, `opt_n = True`, and `opt_return_to = "nearest-remaining"`. If `opt_n` and merge mode are both set, `opt_no_edit_merge` becomes true. If merge mode is off and either `opt_yes` or `opt_n` is set, `opt_no_interactive_rebase` becomes true.

**`validate()` raises `git_machete.exceptions.MacheteException` for:**
- `Option `-R/--as-root` cannot be specified together with `-o/--onto`.`
- `Option `--no-edit-merge` only makes sense when using merge and must be specified together with `-M/--merge`.`
- `Option `--no-interactive-rebase` only makes sense when using rebase and cannot be specified together with `-M/--merge`.`
- `Option `-d/--down-fork-point` only makes sense when using rebase and cannot be specified together with `-M/--merge`.`
- `Option `-f/--fork-point` only makes sense when using rebase and cannot be specified together with `-M/--merge`.`

### Component: Output-mode global side effects

Before dispatch, CLI setup copies option state into formatting/logging globals: `utils.debug_mode = opt_debug` and `utils.verbose_mode = opt_verbose`. Color mode controls `utils.ascii_only`: `--color=never` forces `True`; `--color=always` leaves it `False`; `--color=auto` sets it to `not sys.stdout.isatty()`.

### Component: User-facing errors and formatting

#### Class: `git_machete.exceptions.MacheteException`

**Import Path:** `from git_machete.exceptions import MacheteException`

**Signature:**
```python
class MacheteException(Exception):
    def __init__(self, msg: str, apply_fmt: bool = True) -> None: ...
    def __str__(self) -> str: ...
```

The repository-wide user-facing exception. The constructor stores its display text on `self.parameter`: by default `parameter` is `git_machete.utils.fmt(msg)`, while `apply_fmt=False` stores `msg` unchanged. `str(exception)` returns `str(exception.parameter)`.

#### Function: `git_machete.utils.fmt`

**Import Paths:** primary tested access is `from git_machete import utils` then `utils.fmt(...)`; direct import `from git_machete.utils import fmt` is also supported.

**Signature:**
```python
def fmt(*parts: str) -> str: ...
```

`git_machete.utils.fmt` concatenates all `parts` without separators and applies inline markup substitutions in a fixed order: backticks to underline, then `<b>`, `<u>`, `<dim>`, `<red>`, `<yellow>`, `<green>`, and `<orange>`. Tag forms use multiline matching, so their contents may span newlines; backtick markup is single-line. Styling is delegated to the module’s `bold`, `underline`, `dim`, and color helpers, so when `utils.ascii_only` is true the formatted output contains plain text rather than ANSI escape sequences. Nested and mixed markup is supported according to the fixed substitution order.

The supporting function `git_machete.cli.launch` relies on `git_machete.options.CommandLineOptions`, `git_machete.exceptions.MacheteException`, and `git_machete.utils.fmt` to keep command parsing, option state, and formatted user-visible errors consistent across the CLI.

## Branch layout definition management

This ability manages the `.git/machete` branch-layout file: it locates the active definition file, reads its indentation-based parent/child tree, stores per-branch annotations, validates malformed layouts, and rewrites the whole layout when commands persist tree changes.

### Component: Public definition-file state on `git_machete.client.MacheteClient`

**Import Path:** `from git_machete.client import MacheteClient`

#### Class: `git_machete.client.MacheteClient`

**Signature:**
```python
class MacheteClient:
    def __init__(self, git: GitContext) -> None: ...
```

A `MacheteClient` is constructed with a `GitContext` and immediately records the active machete definition-file path from `git.get_git_machete_definition_file_path()`.

**Exposed state populated by layout reads:**
- `managed_branches: List[LocalBranchShortName]` — managed branch names in definition-file preorder, exactly as parsed from nonblank lines.
- `up_branch: Dict[LocalBranchShortName, Optional[LocalBranchShortName]]` — parent mapping for non-root managed branches; roots are absent from this mapping in normal parsed state.
- `git_machete.client.MacheteClient.annotations` — annotation metadata for annotated managed branches only.

#### Property: `git_machete.client.MacheteClient.definition_file_path`

**Signature:**
```python
@property
def definition_file_path(self) -> str: ...
```

Returns the path supplied by `GitContext`; in normal repositories this is `.git/machete`. In worktrees, `machete.worktree.useTopLevelMacheteFile=true` uses the main `.git/machete`, while `false` uses the worktree-specific `.git/worktrees/<worktree-name>/machete`. The `git machete file` command prints `os.path.abspath(machete_client.definition_file_path)`, but the property itself need not be absolute.

CLI orchestration creates the file if it is missing and rejects the path if it is a directory with `MacheteException("<path> is a directory rather than a regular file, aborting")`.

#### Property: `git_machete.client.MacheteClient.annotations`

**Signature:**
```python
@property
def annotations(self) -> Dict[LocalBranchShortName, Annotation]: ...
```

Returns a dictionary keyed by `LocalBranchShortName` for branches whose definition-file line has annotation text after the branch token. Branches without annotation text are absent. Values are `Annotation` objects; this ability only relies on their `text`, `text_without_qualifiers`, `qualifiers_text`, `qualifiers.rebase`, `qualifiers.push`, `qualifiers.slide_out`, and `get_unformatted_text()` behavior. Recognized qualifiers such as `rebase=no` and `push=no` are parsed only as separated tokens; malformed concatenations like `rebase=nopush=no` or `annotation1rebase=no` remain plain annotation text. If an invalid branch is slid out during reading, its annotation entry is removed.

### Component: Reading and validating `.git/machete`

#### Method: `git_machete.client.MacheteClient.read_definition_file`

**Signature:**
```python
def read_definition_file(
    self,
    perform_interactive_slide_out: bool,
    verify_branches: bool = True,
) -> None: ...
```

Reads `definition_file_path`, parses the branch tree, and updates `managed_branches`, `up_branch`, roots/downstream state, indentation state, and `annotations`.

**Parsing contract:**
- Each input line is right-stripped before parsing; empty/whitespace-only lines are ignored.
- Leading whitespace is indentation. The first non-root indented line defines the indent unit; all later indents must be exact multiples of that same sequence.
- The branch token is parsed from the stripped line before the first literal space. It must be a short local branch name accepted by `LocalBranchShortName.of(...)`; full refs such as `refs/heads/...` are rejected by that type constructor rather than normalized.
- Text after the first literal space becomes the annotation text for that branch.
- Parent links are derived solely from indentation depth. A line may increase depth by at most one level compared with the previous nonblank line.
- `verify_branches=True` checks parsed branches against `git.get_local_branches()`; missing branches are treated as invalid and handled after parsing.
- The method does **not** clear prior in-memory tree state before reading. Reusing the same client for another read preserves existing branches, roots, annotations, and learned indent; this can make duplicate detection compare against state from an earlier read.

**Raises:** `git_machete.exceptions.MacheteException` for structural errors with these message shapes, subject to normal `MacheteException` formatting of inline markup:
- `"<path>, line <n>: branch <branch> re-appears in the tree definition. Edit the definition file manually with `git machete edit`"`
- `"<path>, line <n>: invalid indent <expanded-prefix>, expected a multiply of <expanded-indent>. Edit the definition file manually with `git machete edit`"`
- `"<path>, line <n>: too much indent (level <depth>, expected at most <prev_depth_plus_1>) for the branch <branch>. Edit the definition file manually with `git machete edit`"`

For indent errors, spaces and tabs in the displayed indent strings are expanded as `<SPACE>` and `<TAB>`.

If the file contains no nonblank branch lines, reading succeeds with no roots. Later commands that require a nonempty tree call the no-branches guard and raise:
`"No branches listed in <path>; use `git machete discover` or `git machete edit`, or edit <path> manually."`

### Component: Invalid local-branch slide-out during reads

When `verify_branches=True` finds branches that are listed in the definition file but absent from local branches, they are rewired out of the in-memory tree: their children are attached to the removed branch’s parent, or promoted to roots when the removed branch was a root; removed branches are deleted from `managed_branches`, `up_branch`, downstream state, and `annotations`.

If `perform_interactive_slide_out=False`, the method auto-accepts this rewrite, writes the updated file, and prints to stderr:
`"Warning: sliding invalid branches: <branch-list> out of the definition file"`.

If `perform_interactive_slide_out=True`, it prompts instead. Plain-text prompt shapes are:
- `"Skipping <branch> which is not a local branch (perhaps it has been deleted?).\nSlide it out from the definition file? (y, e[dit], N) "`
- `"Skipping <branch1>, <branch2> which are not local branches (perhaps they have been deleted?).\nSlide them out from the definition file? (y, e[dit], N) "`

Answers `y`/`yes` save the rewired layout. Answers `e`/`edit` run `edit()` and then reread using a single positional boolean equal to the previous `verify_branches` value; consequently the reread uses the default `verify_branches=True`, while its interactivity flag is that previous boolean. Any other answer leaves the in-memory rewrite in place but does not save or edit.

### Component: Rendering, saving, backup, and editing

`render_tree() -> List[str]` serializes the current roots/downstreams in tree order, appending each branch’s `Annotation.get_unformatted_text()` when present. It preserves the indent unit learned from the first parsed indented line; if no indent unit has been learned, child indentation defaults to a tab character.

`save_definition_file() -> None` rewrites the entire definition file as `"\n".join(render_tree()) + "\n"`, so persisted files always end with a trailing newline. `back_up_definition_file() -> None` copies the current file to `<definition_file_path>~`.

`edit() -> int` asks `GitContext.get_default_editor_with_args()` for an editor command, appends `definition_file_path` as the file argument, and returns the editor command’s exit code. If no editor command is available, it raises `MacheteException` with:
`"Cannot determine editor. Set `GIT_MACHETE_EDITOR` environment variable or edit <path> directly."`

## Tree discovery and upstream inference

This ability powers `git machete discover`: it derives a branch-dependency tree from local branches, checkout recency, reflog-derived upstream candidates, and merge status, then renders the proposed tree and optionally writes it as the active `.git/machete` layout.

### Component: `discover` command surface and CLI normalization

The user-facing command is:

```text
git machete discover [-C|--checked-out-since=<date>] [-l|--list-commits] [-r|--roots=<branch1>,<branch2>,...] [-y|--yes]
```

Important option contracts:
- `-C` / `--checked-out-since=<date>` limits non-root branch discovery to branches checked out at least once since the parsed Git-style date. The threshold is inclusive: checkout timestamps strictly older than the parsed threshold are stale.
- `-l` / `--list-commits` makes the discovered-tree rendering include introduced commit subjects using the same rendering rules as `git machete status -l`.
- `-r` / `--roots=<branch1>,<branch2>,...` is a single comma-separated argument, not a repeated option. CLI normalization splits it on commas and passes a `List[LocalBranchShortName]` as `opt_roots`.
- `-y` / `--yes` skips the save confirmation and behaves as if the answer were `y`.

Before discovery starts, CLI dispatch reads the current definition file via the normal branch-layout loader. For `discover`, missing branches in the existing definition are slid out non-interactively before the new tree is inferred. This preload is required for qualifier preservation: existing `Annotation` objects are available when the tree is rebuilt.

### Component: primary client workflow

**Import Path:** `from git_machete.client import MacheteClient`

#### Method: `MacheteClient.discover_tree`

**Signature:**
```python
def discover_tree(
    self,
    *,
    opt_checked_out_since: Optional[str],
    opt_list_commits: bool,
    opt_roots: List[LocalBranchShortName],
    opt_yes: bool,
) -> None: ...
```

**Raises:**
- `MacheteException("No local branches found")` if the repository has no local branches.
- `MacheteException(f"{bold(root)} is not a local branch")` for any explicit root that is not a local branch.

**State and root selection:**
- The method rebuilds the dependency tree state: roots, downstream links, upstream links, indentation, and `managed_branches` are reset for the discovered layout.
- Existing annotations are not discarded wholesale. Their `text_without_qualifiers` is cleared before rendering/saving, so recognized qualifier text such as `rebase=no push=no` survives for branches that remain in the discovered tree, while free-form annotation text is removed. Branches omitted from the discovered tree are not rendered or saved.
- If `opt_roots` is non-empty, those branches become the initial roots in the provided order.
- If `opt_roots` is empty, initial roots are selected from local branches as: `master` if present, otherwise `main` if present; additionally `develop` if present.
- Initial roots are exempt from stale-branch filtering. Other branches whose upstream cannot be inferred are promoted to additional roots; explicit roots do not force every branch under them.

**Freshness filtering and ordering:**
- Freshness is based on latest HEAD checkout timestamps, including both “moving from” and “moving to” branch names. Branches with no checkout entry are treated as timestamp `0`.
- Non-root candidates are sorted by `(latest_checkout_timestamp, branch_name)` and processed from oldest to newest checkout timestamp.
- With `opt_checked_out_since`, non-root candidates with timestamp `< threshold` are stale and excluded; candidates at exactly the threshold are included.
- Without `opt_checked_out_since`, the default target is `DISCOVER_DEFAULT_FRESH_BRANCH_COUNT = 10`: only roughly the 10 freshest non-root candidates are retained, plus initial roots.
- `managed_branches` preserves the local-branch ordering after stale branches are removed; parent/child links are then inferred for the retained non-root candidates in timestamp order.

**Upstream inference behavior:**
- For each retained non-root branch, inference scans that branch’s history from tip backward. The first commit found in another branch’s filtered reflog supplies upstream candidates.
- Inference considers local branches and available fetch counterparts; a match found only on a remote/fetch counterpart is normalized back to the corresponding local branch.
- Candidate selection is deterministic. During discovery, a candidate is accepted only if it is not stale and would not create a cycle in the inferred graph.
- If no acceptable upstream is found, the branch is added as another root.

**Filtered reflog concept:**
Filtered reflogs omit routine events that would make parent/fork-point inference unstable, including branch creation (`branch: Created from...`), branch reset entries (`branch: Reset to ...`, `branch: Reset to HEAD`, `reset: moving to ...`), local fetch entries (`fetch . ...`), no-op rebase-finish entries of the form `rebase finished: ... onto ...` or `rebase -i (finish): ... onto ...`, and remote `update by push` entries. If the earliest reflog entry is branch creation, all reflog entries with that same hash are excluded.

**Merged-leaf pruning:**
After parent links are inferred, childless non-root branches already merged to their inferred upstream are removed from the discovered tree. This is a single pass, not a fixed-point recursion: a branch that becomes childless only because another merged leaf was removed can remain.

### Component: observable output, warnings, and persistence

`discover_tree` first renders the proposed layout, then handles persistence:

1. It prints the heading text `Discovered tree of branch dependencies:` followed by a blank line.
2. It calls the same status renderer used by `git machete status`, with `warn_when_branch_in_sync_but_fork_point_off=False`, `opt_list_commits` controlled by `-l`, `opt_list_commits_with_hashes=False`, and squash-merge detection enabled. Status hooks such as `machete-status-branch` therefore apply to discovered-tree output in the same way as status output.
3. It prints a blank line after the rendered tree.
4. It asks whether to save unless `opt_yes=True`.

Warning contracts:
- In default freshness mode, if any non-root branches are excluded as stale, stderr receives a warning with body:
  ```text
  to keep the size of the discovered tree reasonable (ca. 10 branches), only branches checked out at or after ca. <YYYY-MM-DD> are included.
   Use `git machete discover --checked-out-since=<date>` (where <date> can be e.g. `'2 weeks ago'` or `2020-06-01`) to change this threshold so that less or more branches are included.
  ```
- With `--checked-out-since`, if no branches remain in the discovered `managed_branches`, stderr receives:
  ```text
  no branches satisfying the criteria. Try moving the value of `--checked-out-since` further to the past.
  ```
  and the method returns without rendering or saving.
- If merged leaf branches are skipped, stderr receives one aggregated warning:
  ```text
  skipping <branch-list> since <it's|they're> merged to another branch and would not have any downstream branches.
  ```

Save behavior:
- The prompt text starts with `Save the above tree to <definition_file_path>?` and includes choices `y`, `e[dit]`, and `N`.
- A backup notice is included only when the definition file already exists as a regular file: `The existing definition file will be backed up as <definition_file_path>~`.
- Answer `y` or `yes` backs up the existing regular file if applicable, then saves the discovered tree.
- Answer `e` or `edit` performs the same backup/save and then opens the editor.
- Any other answer leaves the definition file unchanged.
- With `opt_yes=True`, the method prints `Saving the above tree to <definition_file_path>...` plus the same backup notice when applicable, then saves without prompting.

## Branch tree navigation and queries

This ability exposes the read-only side of the managed `.git/machete` tree: command-line queries for branch positions, checkout navigation through the tree, membership checks, and category listings derived from the parsed branch layout.

### Component: CLI query surface

**Import Paths:** primary `from git_machete.cli import launch`; supported module form `from git_machete import cli` with access as `cli.launch`.

```python
def launch(orig_args: List[str]) -> None: ...
```

`launch` is the public dispatcher for these commands. It applies argparse choices before invoking client logic.

**Commands and accepted values:**
- `git machete show <direction> [<branch>]`: directions are exactly `c|current|d|down|f|first|l|last|n|next|p|prev|r|root|u|up`. `show` has no command alias.
- `git machete go <direction>` and alias `git machete g <direction>`: directions are exactly `d|down|f|first|l|last|n|next|p|prev|r|root|u|up`; `current` is not accepted for checkout navigation.
- `git machete is-managed [<branch>]`.
- `git machete list <category> [<branch>]`: categories are exactly `addable|childless|managed|slidable|slidable-after|unmanaged|with-overridden-fork-point`.

Explicit branch arguments for `show`, `is-managed`, and other shared branch-taking CLI paths are normalized before lookup: a local full ref such as `refs/heads/develop` is accepted by removing `refs/heads/` and then treating the result as a local short branch name. If the argument is omitted, the current branch is used. `list slidable-after` uses its extra branch argument as the queried managed branch name.

### Component: Client state used by navigation

**Import Path:** `from git_machete.client import MacheteClient`

```python
class MacheteClient:
    def __init__(self, git: GitContext) -> None: ...
```

Navigation and listing operate on the state populated by `read_definition_file(...)`: `managed_branches` in definition-file order, `up_branch` parent links, roots, and downstream links. Except for the long-form `show current` shortcut described below, commands read the definition file before querying; `show` non-current directions read with branch verification disabled.

Relevant public members:
```python
@property
def managed_branches(self) -> List[LocalBranchShortName]: ...

def expect_in_managed_branches(self, branch: LocalBranchShortName) -> None: ...
```

`expect_in_managed_branches` raises `MacheteException` with this message body when the branch is absent:
```text
Branch <branch> not found in the tree of branch dependencies.
Use `git machete add <branch>` or `git machete edit`
```

### Component: Navigation behavior

The observable directions resolve as follows:
- `up`: parent branch. A managed root raises `MacheteException("Branch <branch> has no upstream branch")`. For an unmanaged branch, git-machete attempts upstream inference; if inferred without prompting, stderr receives a warning with body `branch <branch> not found in the tree of branch dependencies; the upstream has been inferred to <upstream>`. If inference fails, it raises `MacheteException("Branch <branch> not found in the tree of branch dependencies and its upstream could not be inferred")`.
- `down`: direct downstream branches. The queried branch must be managed. With no downstream it raises `MacheteException("Branch <branch> has no downstream branch")`. `show down` never prompts and may print multiple branches, one per line. `go down` always needs one destination and prompts to pick when multiple downstreams exist.
- `first`: first downstream of the root containing the branch, or the root itself when that root has no children.
- `last`: follows the last-child chain under the same root, or returns the root itself when it has no children.
- `next` / `prev`: successor or predecessor in `managed_branches` order, not limited to the same root tree. At the ends they raise `MacheteException("Branch <branch> has no successor")` or `MacheteException("Branch <branch> has no predecessor")`.
- `root`: topmost ancestor of the branch. For an unmanaged branch with roots present, it assumes the first root for `root`/`first` and the last root for `last`, warning respectively: `<branch> is not a managed branch, assuming <root> (the first root) instead as root` or `<branch> is not a managed branch, assuming <root> (the last root) instead as root`. If no roots are loaded, `first`, `last`, and `root` surface the shared empty-tree error: `No branches listed in <definition-file>; use `git machete discover` or `git machete edit`, or edit <definition-file> manually.`

Invalid direction errors from the client use `Invalid direction: `<param>`; expected: ...`, where the grammar is `c[urrent]|d[own]|f[irst]|l[ast]|n[ext]|p[rev]|r[oot]|u[p]` when current is allowed and without the `c[urrent]|` prefix otherwise. Normal CLI calls reject invalid choices earlier through argparse.

### Component: Command-specific output and exit behavior

`show current` is special-cased: with no `<branch>` it prints the current branch and does not read the definition file. `show current <branch>` raises `MacheteException('`show current` with a <branch> argument does not make sense')`. The short alias `show c` is also accepted as the current-direction query, but it follows the normal non-long-form path and therefore reads the definition file before printing the current branch.

For all other `show` directions, the command prints the resolved branch names joined by newlines. `go` reads the tree with normal verification, calls the operation-in-progress guard before checkout, resolves relative to the current branch, and runs checkout only when the destination differs from the current branch.

`is-managed` is membership-based: after reading the tree, it succeeds silently when the normalized target branch is in `managed_branches`; otherwise it exits with `ExitCode.MACHETE_EXCEPTION` (`1`) without needing to print a user-facing error message.

### Component: Branch-category listings

`list` prints one branch name per line when the computed result is non-empty. Argument validation is strict: `slidable-after` without an extra branch raises ``MacheteException("`git machete list slidable-after` requires an extra <branch> argument")``; any other category with an extra argument raises ``MacheteException("`git machete list <category>` does not expect extra arguments")``.

Category semantics and ordering:
- `managed`: `managed_branches` in definition-file order.
- `childless`: managed branches that are not parents of any managed branch, preserving `managed_branches` order.
- `slidable`: managed non-root branches, i.e. branches present in `up_branch`, preserving `managed_branches` order.
- `slidable-after <branch>`: first requires `<branch>` to be managed via `expect_in_managed_branches`. It returns the sole downstream branch only when the queried branch is itself slidable/non-root and has exactly one downstream; otherwise it returns an empty list.
- `unmanaged`: local branches returned by the Git layer that are not managed, preserving local-branch order.
- `addable`: unmanaged local branches in local-branch order, followed by qualifying remote-derived names in remote-branch order. A qualifying remote branch is a remote branch that is not already the combined fetch counterpart of any local branch; its printed name strips the remote prefix before the first `/`. The list is not otherwise deduplicated.
- `with-overridden-fork-point`: local branches, not just managed branches, for which `has_any_fork_point_override_config(...)` is true, preserving local-branch order.

## Status visualization

This ability powers `git machete status`: it renders the managed branch dependency tree, marks each parent/child edge with synchronization state, decorates branches with current-operation, remote, annotation, and hook information, and can expand branches into their introduced commits.

### Component: `git machete status` command surface

The command is available as both `git machete status` and the alias `git machete s` (`s[tatus]` in help text).

**CLI options:**
```text
git machete s[tatus] [--color=always|auto|never] [-l|--list-commits] [-L|--list-commits-with-hashes] [--no-detect-squash-merges]
```

**Dispatch contract:** the CLI reads the definition file, requires at least one managed branch, then calls `MacheteClient.status(...)` with `warn_when_branch_in_sync_but_fork_point_off=True`. `--color=auto` is the default. The global ASCII-only mode is enabled when `--color=never`, or when `--color=auto` and stdout is not a terminal. `-l/--list-commits` enables commit listing. `-L/--list-commits-with-hashes` also enables commit listing; it is not an independent flag.

### Component: status renderer in `MacheteClient`

**Import Path:** `from git_machete.client import MacheteClient`

#### Method: `MacheteClient.status`

**Signature:**
```python
def status(
    self,
    *,
    warn_when_branch_in_sync_but_fork_point_off: bool,
    opt_list_commits: bool,
    opt_list_commits_with_hashes: bool,
    opt_no_detect_squash_merges: bool,
) -> None: ...
```

**Returns:** `None`; writes the tree to stdout and yellow-edge warnings, when enabled, to stderr.

**Rendered order and branch-line layout:**
- Roots are rendered in definition-file order. Descendants are rendered in preorder under each root. Separate root trees are divided by one blank line.
- For each non-root branch, optional commit lines are printed before that branch’s line.
- On a branch line, the observable order is: rendered branch name/current marker, formatted annotation, remote-sync suffix, then status-hook output.
- If the branch is the current checkout, or the branch currently being rebased, ASCII-only output appends ` *` to the branch name, before annotation/remote suffix text. In styled output the branch name is underlined/bolded instead. Only that current/rebased branch receives the marker.
- If an operation is in progress on the marked branch, the branch name is prefixed by exactly one of `REBASING `, `GIT AM IN PROGRESS `, `CHERRY-PICKING `, `MERGING `, or `REVERTING `.
- Branch annotations are appended using the annotation display contract: two leading spaces before annotation text, with qualifiers displayed as part of that formatted annotation.

### Component: parent-edge status model

Each managed non-root branch is classified against its machete parent with this precedence:
1. merged to parent -> merged/dim edge;
2. otherwise, parent is not an ancestor of branch -> out-of-sync/red edge;
3. otherwise, a fork-point override exists for the branch, or the inferred fork point equals the parent tip -> in-sync/green edge;
4. otherwise -> in-sync-but-fork-point-off/yellow edge.

`--no-detect-squash-merges` affects the first step by disabling squash/rebase-equivalence merge detection; a branch that is normally shown as merged can therefore become out-of-sync.

In ASCII-only output, edge junctions are exact text markers:
- `o-` for in-sync/green;
- `m-` for merged/dim;
- `?-` for in-sync-but-fork-point-off/yellow;
- `x-` for out-of-sync/red.

In styled Unicode output, the same four states are represented by colored tree edges using Unicode vertical bars and junctions such as `│`, `├─`, and `└─`. ASCII-only output is the stable form for exact text comparison.

### Component: commit-list mode

When commit listing is enabled, each listed commit is printed on the branch’s vertical edge before the branch line, oldest to newest.

Formatting in ASCII-only mode is:
- with `-l`: `| <subject>`;
- with `-L`: `| <short_hash>  <subject>` (two spaces between hash and subject).

Merged branches render no commit lines. For yellow-edge branches, commits are listed from the parent tip to the branch tip. For other non-merged states, commits are listed from the inferred fork point to the branch tip. If no fork point can be inferred, no commit lines are printed for that branch.

For a yellow-edge branch, if a listed commit is the inferred fork point, that commit line receives a warning suffix. In ASCII-only form it contains `-> fork point ???`; with `-L` the suffix says `this commit seems to be a part of the unique history of ...`, while without `-L` it says `commit <short_hash> seems to be a part of the unique history of ...`. The branch names in the final list are deterministic and joined with ` and `.

### Component: remote-sync suffixes, warnings, config, and hooks

Status uses the combined remote counterpart for branch display. The remote suffix, when any, is placed after annotation text and before hook output. Exact suffixes are:
- no suffix for no remotes or in-sync remote state;
- ` (untracked)`;
- ` (behind <remote>)`;
- ` (ahead of <remote>)`;
- ` (diverged from & older than <remote>)`;
- ` (diverged from <remote>)`.

If any branch has a yellow edge and `warn_when_branch_in_sync_but_fork_point_off=True`, stdout is emitted first, then stderr gets a leading blank line and a `Warn: ` message. For one affected branch the warning starts: `yellow edge indicates that fork point for <branch> is probably incorrectly inferred,` and says that an extra branch may be needed between its parent and the branch. For multiple affected branches it starts: `yellow edges indicate that fork points for <branches> are probably incorrectly inferred,` and says an extra branch should be added between each affected branch and its parent. If commit listing is not enabled, the warning ends with exactly: `Run \`git machete status --list-commits\` or \`git machete status --list-commits-with-hashes\` to see more details.`

The config key `machete.status.extraSpaceBeforeBranchName` defaults to false. When true, status inserts one extra space before branch names and in tree-prefix segments, producing layouts such as `o- branch` instead of `o-branch`.

The `machete-status-branch` hook is invoked once per displayed branch when present and executable; missing hooks are skipped, and non-executable hooks are ignored with the usual ignored-hook advice. The branch name is the sole argument, execution cwd is the repository/worktree top level, and the environment contains `ASCII_ONLY` set to `true` or `false`. Exit code `0` appends stdout after two spaces unless stdout is whitespace-only; embedded newlines are replaced with spaces and trailing whitespace is stripped. Non-zero exit code ignores both stdout and stderr and status rendering continues.

## Branch synchronization workflows

This ability implements `git machete update` and `git machete traverse`: history-mutating workflows that synchronize managed branches with their machete parent and remote counterpart while respecting traversal options, operation guards, fork-point logic, status rendering, and annotation qualifiers.

### Component: CLI surface and option normalization

The synchronization commands are exposed as:
- `git machete update [-f|--fork-point=...] [-M|--merge] [-n|--no-edit-merge|--no-interactive-rebase]`
- `git machete traverse` and alias `git machete t`, with flags `-F/--fetch`, `-l/--list-commits`, `-M/--merge`, `-n`, `--no-edit-merge`, `--no-interactive-rebase`, `--no-detect-squash-merges`, `--push`, `--no-push`, `--push-untracked`, `--no-push-untracked`, `--return-to`, `--start-from`, `-w/--whole`, `-W`, and `-y/--yes`.

Before either workflow mutates history, CLI dispatch reads the definition file and calls the Git operation-in-progress guard; an existing merge, rebase, cherry-pick, etc. aborts before the client method runs. For `update -f/--fork-point`, dispatch also validates that the supplied fork point is an ancestor of, or equal to, the current branch tip.

Option normalization is shared with the wider CLI layer:
- `machete.traverse.push` is applied before parsed command-line flags; CLI flags then override the config default.
- `--push` enables both tracked and untracked pushes; `--no-push` disables both; `--push-untracked` and `--no-push-untracked` affect only untracked branches. When mutually overriding push flags are present in one invocation, the rightmost effective CLI flag wins.
- `-w/--whole` expands to `-n --start-from=first-root --return-to=nearest-remaining`.
- `-W` expands to `--fetch --whole`.
- `-n` means `--no-edit-merge` in merge mode and `--no-interactive-rebase` in rebase mode; `-y/--yes` also implies non-interactive rebase when not merging.
- `--start-from` must be exactly `here`, `root`, or `first-root`; invalid values raise `MacheteException("Invalid argument for `--start-from`. Valid arguments: `here|root|first-root`.")`.
- `--return-to` must be exactly `here`, `nearest-remaining`, or `stay`; invalid values raise `MacheteException("Invalid argument for `--return-to`. Valid arguments: `here|nearest-remaining|stay`.")`.

### Component: Single-branch sync with `MacheteClient.update`

**Import Path:** `from git_machete.client import MacheteClient`

```python
def update(
    self,
    *,
    opt_merge: bool,
    opt_no_edit_merge: bool,
    opt_no_interactive_rebase: bool,
    opt_fork_point: AnyRevision,
) -> None: ...
```

`update` synchronizes the current branch with its machete upstream. In merge mode it resolves the upstream and merges that short branch name into the current branch, honoring `opt_no_edit_merge`. In rebase mode it resolves the upstream and rebases the current branch onto the upstream’s full local ref name (`refs/heads/<upstream>`), using `opt_fork_point` when provided or otherwise the inferred/overridden fork point with squash-merge detection enabled.

If the current branch is unmanaged, upstream inference is attempted. When an inferred upstream exists, merge mode prompts with `Branch <branch> not found in the tree of branch dependencies. Merge with the inferred upstream <upstream>?`; rebase mode prompts with `Branch <branch> not found in the tree of branch dependencies. Rebase onto the inferred upstream <upstream>?`. Accepting prints the corresponding `Merging with the inferred upstream ...` or `Rebasing onto the inferred upstream ...` message. Rejecting aborts with `MacheteException("Aborting.")`. If no upstream can be resolved, the standard unmanaged/upstream inference failure from tree navigation is raised.

`update --no-interactive-rebase -f <commit>` rebases only commits after the supplied fork point; commits up to and including that fork point are excluded from the rewritten range.

### Component: Multi-branch sync with `MacheteClient.traverse`

**Import Path:** `from git_machete.client import MacheteClient`

```python
def traverse(
    self,
    *,
    opt_fetch: bool,
    opt_list_commits: bool,
    opt_merge: bool,
    opt_no_detect_squash_merges: bool,
    opt_no_edit_merge: bool,
    opt_no_interactive_rebase: bool,
    opt_push_tracked: bool,
    opt_push_untracked: bool,
    opt_return_to: str,
    opt_start_from: str,
    opt_yes: bool,
) -> None: ...
```

`traverse` walks managed branches in definition-file order. It requires at least one managed branch. With `opt_fetch=True`, it fetches every remote first, flushes cached Git state if any remote was fetched, and then continues using fresh refs. Start selection is:
- `here`: start at the current branch, which must already be managed;
- `root`: check out and start at the root of the current branch;
- `first-root`: check out and start at the first listed managed branch.

For each branch, decisions are made in this order:
1. If the branch is merged into its upstream, suggest sliding it out. `slide-out=no` suppresses this automatic slide-out; the branch remains in the tree and remains displayed as a merged (`m-`) edge, with no parent rebase/merge attempted for that branch.
2. Otherwise, if the branch is out of sync with its upstream, suggest parent sync. Merge mode checks ancestry and merges the upstream into the branch. Rebase mode additionally requires the fork point to match the upstream tip; `rebase=no` suppresses only this rebase-mode parent sync and does not suppress merge-mode sync.
3. Then evaluate strict remote sync status. `BEHIND_REMOTE` pulls fast-forward only; `AHEAD_OF_REMOTE` pushes; `DIVERGED_FROM_AND_OLDER_THAN_REMOTE` resets the local branch with keep semantics to the remote counterpart; `DIVERGED_FROM_AND_NEWER_THAN_REMOTE` pushes with force-with-lease; `UNTRACKED` chooses or infers a remote and normally performs the first push or handles an existing candidate counterpart according to the same relation. `push=no` and push-disabling flags suppress only push-like remote actions (`AHEAD_OF_REMOTE`, `DIVERGED_FROM_AND_NEWER_THAN_REMOTE`, and first-push `UNTRACKED` cases), not pull or reset actions.

Interactive traversal prompts accept yes/no plus stop controls. For branch actions, `q`/`quit` stops immediately without performing the current action; `yq` performs the current action and then stops traversal. `opt_yes=True` chooses the yes path for prompts without interactive input. If a merge action leaves a merge in progress, traversal prints `Merge in progress; stopping the traversal` and returns. If a rebase action leaves a rebase in progress, traversal prints `Rebase of <branch> in progress; stopping the traversal` and returns.

When traversal checks out a branch because an action is needed, it prints `Checking out <branch>` and renders `status(...)` for the tree using `opt_list_commits` and `opt_no_detect_squash_merges`. It renders status again at successful completion, so the status formatter, annotations, remote suffixes, and `machete-status-branch` hook behavior all apply during traversal.

### Component: End-of-traversal state and messages

After a normal full traversal, return behavior is:
- `--return-to=here`: check out the initial branch and print `Returned to the initial branch <branch>`.
- `--return-to=nearest-remaining`: if the initial branch survived, return to it and print the same `Returned to the initial branch <branch>` message; if it was slid out, return to its nearest remaining managed replacement and print `The initial branch <initial> has been slid out. Returned to nearest remaining managed branch <branch>`.
- `--return-to=stay`: leave the checkout where traversal ended and print no return message.

When traversal is stopped by `q`, `yq`, or an in-progress Git operation, return-to handling is skipped and the command stays where it stopped.

The final summary is one of:
- `Reached branch <branch> which has no successor; nothing left to update`
- `No successor of <branch> needs to be slid out or synced with upstream branch or remote; nothing left to update`

If no action was suggested and traversal started from a non-root branch, an additional tip is printed:
`Tip: `traverse` by default starts from the current branch, use flags (`--start-from=`, `--whole` or `-w`, `-W`) to change this behavior.` followed by `Further info under `git machete traverse --help`.`

### Component: Annotation qualifier dependency

Traversal reads parsed qualifiers from branch annotations. Qualifiers are recognized only as whitespace-separated annotation tokens and can be maintained through the annotation/editing workflows. The relevant effective flags are `rebase=no`, `push=no`, and `slide-out=no`; their parsing and display are owned by the annotation/status components, while this workflow consumes them to decide which rebase, push, and slide-out actions to skip.

## Branch restructuring and cleanup

This ability covers history- and layout-mutating commands that reshape the managed branch stack: `add`, `slide-out`, `advance`, `delete-unmanaged`, and `clean`. The client methods mutate the in-memory `.git/machete` tree and persist it through the standard definition-file writer; the CLI layer resolves current branches, validates operation state where needed, and maps command flags to these methods.

### Component: Tree mutation in `git_machete.client.MacheteClient`

**Import Path:** `from git_machete.client import MacheteClient`

`MacheteClient` owns the loaded branch-tree state (`managed_branches`, parent/downstream relationships, roots, and annotations) and is the public owner of the restructuring methods below.

#### Method: `MacheteClient.add`

**Signature:**
```python
def add(
    self,
    *,
    branch: LocalBranchShortName,
    opt_onto: Optional[LocalBranchShortName],
    opt_as_root: bool,
    opt_yes: bool,
    verbose: bool,
    switch_head_if_new_branch: bool,
) -> None: ...
```

**Behavior:**
- Raises `MacheteException` with `Branch <branch> already exists in the tree of branch dependencies` when `branch` is already managed.
- If `opt_onto` is provided, it must already be managed; otherwise the standard managed-branch error is raised.
- If `branch` is not local and exactly one matching remote branch exists, the method asks: `A local branch <branch> does not exist, but a remote branch <remote> exists.\nCheck out <branch> locally?` with choices `y`/`N`. With `opt_yes=True`, it prints `A local branch <branch> does not exist, but a remote branch <remote> exists.\nChecking out <branch> locally...`. Accepting creates the local branch from the remote full name and may switch HEAD according to `switch_head_if_new_branch`; declining returns without modifying or saving the tree.
- If `branch` is not local and no sole remote counterpart exists, the method asks to create it from `opt_onto` when provided, otherwise from `HEAD`: `A local branch <branch> does not exist. Create (out of <onto-or-current-HEAD>)?`. With `opt_yes=True`, it prints `A local branch <branch> does not exist. Creating out of <onto-or-current-HEAD>`. Declining returns early. When no `opt_onto` was supplied and the current branch is managed, that current branch becomes the implicit parent for insertion; the branch is still created from the current `HEAD` revision.
- Placement rules after the branch exists:
  - if `opt_as_root` is true or the tree has no roots, the branch is appended as a new root and, when `verbose`, prints exactly `Added branch <branch> as a new root`;
  - otherwise, if `opt_onto` is absent, an upstream is inferred among managed branches. If none can be inferred, a `MacheteException` explains that the user can specify `--onto`, pass `--as-root`, or edit with `git machete edit`;
  - if inferred upstream is accepted, `opt_yes=True` prints `Adding <branch> onto the inferred upstream (parent) branch <upstream>`; declining the inference prompt returns without saving;
  - successful non-root insertion prints exactly `Added branch <branch> onto <upstream>` when `verbose`.
- On success the method appends `branch` to `managed_branches`, updates parent/downstream links, and saves the definition file.

#### Method: `MacheteClient.slide_out`

**Signature:**
```python
def slide_out(
    self,
    *,
    branches_to_slide_out: List[LocalBranchShortName],
    opt_delete: bool,
    opt_down_fork_point: Optional[AnyRevision],
    opt_merge: bool,
    opt_no_interactive_rebase: bool,
    opt_no_edit_merge: bool,
) -> None: ...
```

**Behavior:**
- Every branch to slide out must be managed and non-root. A root-like branch without an upstream fails with `No upstream branch defined for <branch>, cannot slide out`.
- Multiple arguments must form a single parent-to-child chain. For each interior pair, the earlier branch must have exactly one downstream and it must be the next specified branch; otherwise the method raises `MacheteException` messages such as `No downstream branch defined for <branch>, cannot slide out`, `Multiple downstream branches defined for <branch>: ...; cannot slide out`, `<child> is not downstream of <parent>, cannot slide out`, or `<parent> is not upstream of <child>, cannot slide out`.
- `opt_down_fork_point` applies to the update of the downstream branch after rewiring. It is invalid when the last slid-out branch has more than one child, with message `Last branch to slide out can't have more than one child branch if option `--down-fork-point` is passed.`; when used for a sole child, the revision must be an ancestor of, or equal to, that child tip, using the shared fork-point validation message `Fork point <revision> is not ancestor of or the tip of the <branch> branch.`.
- Operation order is observable and must be preserved: validate, remove the slid-out branches from the managed tree, reattach the former children of the last slid-out branch under the upstream of the first slid-out branch in their existing order, save the definition file, run the `machete-post-slide-out` hook, check out the new upstream, then process each new downstream in order.
- Each new downstream is checked out before it is updated. With `opt_merge=True`, the method prints `Merging <new-upstream> into <new-downstream>...` and merges. Otherwise it prints `Rebasing <new-downstream> onto <new-upstream>...` and rebases onto the upstream full ref, using `opt_down_fork_point` when provided or the inferred fork point otherwise.
- Final checkout state follows the update loop: if downstreams exist, HEAD remains on the last downstream processed; if none exist, HEAD remains on the new upstream.
- The saved definition file contains only remaining managed branches. The slide-out operation does not need a separate annotation-deletion step for removed branch names.
- If `opt_delete=True`, after rewiring and downstream updates the slid-out branch names are passed to the deletion routine with `opt_yes=False`.

#### Method: `MacheteClient.advance`

**Signature:**
```python
def advance(self, *, branch: LocalBranchShortName, opt_yes: bool) -> None: ...
```

**Behavior:**
- The CLI invokes this only for the current branch, after reading the definition file, requiring no Git operation in progress, and verifying the current branch is already managed.
- If `branch` has no downstreams, raises `MacheteException` with `<branch> does not have any downstream (child) branches to advance towards`.
- Eligible downstreams are direct children connected by a green parent edge: the child is not already merged to its upstream, `branch` is an ancestor of the child, and either the child has an overridden fork point or the child’s inferred fork point equals the current tip of `branch`.
- If no direct child qualifies, raises `No downstream (child) branch of <branch> is connected to <branch> with a green edge`.
- If more than one qualifies and `opt_yes=True`, raises `More than one downstream (child) branch of <branch> is connected to <branch> with a green edge and `-y/--yes` option is specified`. Without `opt_yes`, the user is prompted to pick one; an empty answer exits without advancing.
- With exactly one candidate, the method asks `Fast-forward <branch> to match <downstream>?` (`y`/`N`); `opt_yes=True` prints `Fast-forwarding <branch> to match <downstream>...`. Declining returns early. Accepting performs a fast-forward-only merge of the downstream into the current branch.
- After fast-forward, push is a separate confirmation step using the strict fetch remote of `branch`: `Branch <branch> is now fast-forwarded to match <downstream>. Push <branch> to <remote>?`. If accepted, it pushes `branch` to that remote.
- Finally it asks whether to slide the chosen downstream out of the tree. If accepted, the downstream’s children are reattached directly under `branch`, the definition file is saved, and the `machete-post-slide-out` hook runs. `advance` does not rebase or merge those reattached children.

### Component: Cleanup methods

#### Method: `MacheteClient.delete_unmanaged`

**Signature:**
```python
def delete_unmanaged(self, *, opt_yes: bool) -> None: ...
```

Prints `Checking for unmanaged branches...`, computes local branches that are not in `managed_branches`, and delegates to the deletion routine.

#### Method: `MacheteClient.delete_untracked`

**Signature:**
```python
def delete_untracked(self, opt_yes: bool) -> None: ...
```

Prints `Checking for untracked managed branches with no downstream...`. It selects managed branches whose strict remote-sync status is `SyncToRemoteStatuses.UNTRACKED` and that have no downstream branch. Selected branches are removed from the in-memory managed tree before deletion is attempted; after the deletion routine returns, the definition file is saved unconditionally.

#### Internal deletion routine

The shared deletion routine never deletes the current branch: if it appears in the input, it is removed from the deletion list and `Skipping current branch <branch>` is printed. If no branches remain, it prints `No branches to delete`.

Branches merged to `HEAD` are prompted first. The prompt core is `<branch> (merged to HEAD)` when no remote counterpart exists or the branch is merged to its remote, otherwise `<branch> (merged to HEAD, but not merged to <remote>)`. Accepted deletion calls the Git layer with `force=True` when the branch is merged to its remote counterpart (or no counterpart exists), and `force=False` when it is not merged to that counterpart. Branches not merged to `HEAD` are prompted as `<branch> (unmerged to HEAD)` and accepted deletion always uses `force=True`. In all deletion prompts, `q`/`quit` returns immediately and skips the rest of the deletion list.

### Component: CLI command contracts

`git_machete.cli` maps these commands onto the client methods after reading the definition file:
- `git machete add [<branch>] [-o|--onto=<branch>] [-R|--as-root] [-y|--yes]`: omitted `<branch>` resolves to the current branch; `refs/heads/<name>` arguments are normalized to short local names; CLI passes `verbose=True` and `switch_head_if_new_branch=True`.
- `git machete advance [-y|--yes]`: requires no operation in progress and a managed current branch before calling `advance`.
- `git machete slide-out [-d|--down-fork-point=<revision>] [--delete] [-M|--merge] [-n|--no-edit-merge|--no-interactive-rebase] [<branch> ...]`: requires no operation in progress; with no branch arguments, slides out the current branch. CLI option validation rejects `--down-fork-point` with merge mode.
- `git machete delete-unmanaged [-y|--yes]`: reads the definition file and calls `delete_unmanaged`.
- `git machete clean [-H|--checkout-my-github-prs] [-y|--yes]`: reads the definition file; when `-H/--checkout-my-github-prs` is present, first checks out the current user’s open GitHub PRs using the GitHub integration flow, then calls `delete_unmanaged`, then `delete_untracked`.

The `machete-post-slide-out` hook is shared by `advance`, `slide-out`, and traversal workflows. For this ability, the important invariant is that the definition file has already been updated to the new layout before the hook runs; a non-zero hook exit aborts subsequent work but does not roll back the already-applied tree rewrite.

## Fork-point analysis and history rewriting

This ability computes the commit range that belongs uniquely to a branch and uses it for `fork-point`, `diff`, `log`, `reapply`, and `squash`. It combines reflog-based fork-point inference, optional persistent overrides stored in git config, squash/rebase-equivalent merge detection, and validation before history-rewriting commands.

### Component: CLI commands powered by fork-point analysis

**Import Path:** `git_machete.cli`

The command dispatcher reads the machete definition file before these commands so that managed parents from `up_branch` can be used when available. Branch arguments accepted by `fork-point`, `diff`, and `log` may be short names such as `develop` or full local refs such as `refs/heads/develop`; omitted branch arguments resolve to the current branch.

#### `git machete fork-point`

Command forms:
```text
git machete fork-point [--inferred] [<branch>]
git machete fork-point --override-to=<revision>|--override-to-inferred|--override-to-parent [<branch>]
git machete fork-point --unset-override [<branch>]
```

The option group is mutually exclusive. With no option, the command prints the full hash of the applicable fork point, using an override if one applies. `--inferred` prints the inferred fork point while bypassing overrides. `--override-to=<revision>` stores an override to that resolved revision. `--override-to-inferred` stores the currently inferred fork point. `--override-to-parent` stores the branch’s current machete parent as the override target; if the branch has no parent, it raises `MacheteException` with `Branch <branch> does not have upstream (parent) branch`. `--unset-override` removes both override config keys.

#### `git machete diff`, `log`, `reapply`, and `squash`

```text
git machete d[iff] [-s|--stat] [<branch>]
git machete l[og] [<branch>]
git machete reapply [-f|--fork-point=<fork-point-commit>]
git machete squash [-f|--fork-point=<fork-point-commit>]
```

`diff` without `<branch>` compares the current working tree/index against the current branch’s fork point. With `<branch>`, it compares that branch tip against its fork point. `-s/--stat` passes `--stat` through to `git diff`. `log` runs `git log` for commits reachable from the branch tip but not from its fork point.

`reapply` and `squash` operate on the current branch only and first require that no Git operation is in progress. When `-f/--fork-point` is supplied, it is validated before rewriting. `reapply` rebases the current branch onto the supplied or computed fork point as an ancestor commit, honoring the normal git-machete non-interactive rebase option and pre-rebase hook behavior. `squash` rewrites the unique commits after the supplied or computed fork point into one commit without running `git rebase`.

### Component: Fork-point computation contract

**Import Path:** `from git_machete.client import MacheteClient`

```python
def fork_point(
    self,
    branch: LocalBranchShortName,
    use_overrides: bool,
    *,
    opt_no_detect_squash_merges: bool,
) -> Optional[FullCommitHash]: ...
```

`MacheteClient.fork_point` normally returns a `FullCommitHash`. If no fork point can be determined, it raises `MacheteException` with `Cannot find fork point for branch <branch>` rather than treating `None` as the ordinary failure result. When `use_overrides=True`, an applicable override is considered before inference; however, if the branch descends from its managed parent and the overridden commit does not descend from that parent, the parent tip is used instead. Without an applicable override, inference chooses a recent commit from the branch history that appears in filtered reflogs of another local branch or that branch’s remote counterpart. If that fails and the branch has a managed parent, the parent tip is used when it is an ancestor of the branch; otherwise the merge-base with the parent is used when available.

`filtered_reflog` is the shared reflog input for fork-point and upstream inference:
```python
def filtered_reflog(self, branch: AnyBranchName) -> List[FullCommitHash]: ...
```
It returns hashes from latest to earliest after excluding entries whose subject is a branch creation prefix (`branch: Created from`), exactly `branch: Reset to {branch}`, exactly `branch: Reset to HEAD`, a `reset: moving to ` prefix, a `fetch . ` prefix, exactly the no-op rebase finish subjects `rebase finished: {branch.full_name()} onto {hash}` or `rebase -i (finish): {branch.full_name()} onto {hash}`, and exactly `update by push`. If the earliest reflog entry is a branch-creation event, all entries with that earliest hash are also excluded. An empty reflog yields `[]`.

### Component: Fork-point override lifecycle

Overrides are stored under:
- `machete.overrideForkPoint.<branch>.to`
- `machete.overrideForkPoint.<branch>.whileDescendantOf`

```python
def has_any_fork_point_override_config(self, branch: LocalBranchShortName) -> bool: ...
def set_fork_point_override(self, branch: LocalBranchShortName, to_revision: AnyRevision) -> None: ...
def unset_fork_point_override(self, branch: LocalBranchShortName) -> None: ...
```

`has_any_fork_point_override_config` reports presence if either config key exists, even when the pair is incomplete or unusable. For an override to apply, both keys must name full 40-character hex commits present in the repository; `to` must be an ancestor-or-equal of `whileDescendantOf`; and `whileDescendantOf` must still be an ancestor-or-equal of the current branch tip. Incomplete, invalid, non-present, inconsistent, or expired overrides are ignored for fork-point selection and normal inference/fallback is used. When only one side of the config pair is valid, or when an otherwise valid pair is inconsistent or expired, a warning explains why the override is ignored and may suggest `git machete fork-point --unset-override <branch>`.

`set_fork_point_override` validates inputs and raises `MacheteException` with these message contracts: `<branch> is not a local branch`, `Cannot find revision <rev>`, or `Cannot override fork point: <rev-repr> is not an ancestor of <branch>`. On success it stores the resolved target hash and the branch head hash at setup time, then prints a confirmation that names the overridden branch and revision, says the override applies while the branch remains at or descendant of its current head, lists both config keys, and ends with an `--unset-override` command hint. `unset_fork_point_override` removes both keys.

### Component: Merge and squash-equivalence decisions

```python
def is_merged_to(
    self,
    branch: LocalBranchShortName,
    upstream: AnyBranchName,
    *,
    opt_no_detect_squash_merges: bool,
) -> bool: ...
```

A branch is treated as merged to an upstream if either it is an ancestor/equal of the upstream and its filtered reflog is non-empty, or, in default mode, an equivalent tree state is reachable from the upstream. The non-empty filtered-reflog rule means a newly created branch from upstream can still be considered not merged despite the ancestor relation. With `opt_no_detect_squash_merges=True`, non-ancestor cases are not considered merged. The tree-equivalence check treats exact commit equality as equivalent and otherwise detects whether the upstream-side history contains a commit with the same tree as the branch tip.

### Component: History rewriting and validation

```python
def check_that_fork_point_is_ancestor_or_equal_to_tip_of_branch(
    self,
    fork_point_hash: AnyRevision,
    branch: AnyBranchName,
) -> None: ...

def diff(self, *, branch: Optional[LocalBranchShortName], opt_stat: bool) -> None: ...
def log(self, branch: LocalBranchShortName) -> None: ...
def squash(self, *, current_branch: LocalBranchShortName, opt_fork_point: AnyRevision) -> None: ...
```

`check_that_fork_point_is_ancestor_or_equal_to_tip_of_branch` raises `MacheteException` with `Fork point <fork-point> is not ancestor of or the tip of the <branch> branch.` when an explicit fork point is outside the branch history. CLI `reapply`, `squash`, `update`, and slide-out down-fork-point flows use this invariant before rewriting history.

`squash` collects commits strictly after `opt_fork_point` through the current branch tip. If there are none, it raises `No commits to squash. Use `-f` or `--fork-point` to specify the start of range of commits to squash.` If there is exactly one, it performs no rewrite and prints:
```text
Exactly one commit (<short-hash>) to squash, ignoring.

Tip: use `-f` or `--fork-point` to specify where the range of commits to squash starts.
```
For multiple commits, the new commit uses the author metadata and full message body of the earliest squashed commit, records a reflog subject `squash: <earliest subject>`, and prints `Squashed <N> commits:`, a blank line, each commit as `\t<short_hash> <subject>`, then a recovery hint:
```text
To restore the original pre-squash commit, run:

	git reset <old-tip-hash>
```
where `<old-tip-hash>` is the pre-squash tip, i.e. the last commit in the squashed range.

## Git repository and remote operations

This layer is the repository-facing Git adapter: it provides typed branch/revision names, safe command execution, cache-backed Git state queries, remote/counterpart inference, worktree-aware operation guards, and the low-level mutations used by status, traversal, history rewriting, hooks, and GitHub workflows.

### Component: Typed revision and branch identifiers

Verified public imports for directly exercised wrappers: **Import Path**: `from git_machete.git_operations import FullCommitHash, LocalBranchShortName`.

#### Class: `git_machete.git_operations.FullCommitHash`

```python
class FullCommitHash(AnyRevision):
    @staticmethod
    def of(value: str) -> Optional["FullCommitHash"]: ...
    @staticmethod
    def is_valid(value: str, git_context: "GitContext") -> bool: ...
```

`git_machete.git_operations.FullCommitHash.of` strips surrounding whitespace, returns `None` for an empty stripped value, returns a `FullCommitHash` for any stripped string of length exactly 40, and raises `TypeError` otherwise with message prefix `FullCommitHash requires length of 40. Given value: ...`. It does **not** validate hexadecimal content or repository existence; `is_valid` performs the 40-character, hex-digit, and `git_machete.git_operations.GitContext.is_commit_present_in_repository` checks.

#### Class: `git_machete.git_operations.LocalBranchShortName`

```python
class LocalBranchShortName(AnyBranchName):
    @staticmethod
    def of(value: str) -> Optional["LocalBranchShortName"]: ...
    def full_name(self) -> Optional["LocalBranchFullName"]: ...
```

`git_machete.git_operations.LocalBranchShortName.of` returns `None` for an empty value, accepts only short local names such as `feature`, and raises `TypeError` for values starting with `refs/heads/` or `refs/remotes/` with message prefix `LocalBranchShortName cannot accept refs/heads or refs/remotes. Given value: ...`. `full_name()` converts to a `refs/heads/<name>` wrapper.

Supporting typed wrappers are public within `git_machete.git_operations` and are used in `GitContext` parameters and return values, but are not the main direct interface here: `git_machete.git_operations.AnyBranchName`/`git_machete.git_operations.AnyBranchName.of` wrap any non-empty branch-like name; `git_machete.git_operations.LocalBranchFullName`/`git_machete.git_operations.LocalBranchFullName.of` require `refs/heads/`, provide `from_short_name(...)`, and strip back via `to_short_name()`; `git_machete.git_operations.RemoteBranchShortName`/`git_machete.git_operations.RemoteBranchShortName.of` accept short remote refs such as `origin/feature` and reject full refs; `git_machete.git_operations.RemoteBranchFullName`/`git_machete.git_operations.RemoteBranchFullName.of` require `refs/remotes/`, expose `is_valid(value: str) -> bool`, `from_short_name(...)`, and `to_short_name()`; `git_machete.git_operations.FullTreeHash`/`git_machete.git_operations.FullTreeHash.of` are a `str` wrapper with no validation beyond returning `None` for an empty value.

### Component: `git_machete.git_operations.GitContext` command execution and repository paths

**Import Path:** `from git_machete.git_operations import GitContext` is the public/tested import for `git_machete.git_operations.GitContext`; test helper modules may re-export it, but they are not the canonical API.

```python
class GitContext:
    def __init__(self) -> None: ...
    @staticmethod
    def _run_git(git_cmd: str, *args: str, **kwargs: Any) -> int: ...
    @staticmethod
    def _popen_git(git_cmd: str, *args: str, **kwargs: Any) -> CommandResult: ...
```

`git_machete.git_operations.GitContext._run_git` runs `git <git_cmd> <args...>` and returns the integer exit code. Keyword `allow_non_zero` defaults to `False`; when false and the command exits non-zero, it raises `MacheteException` with exactly `` `<shell-rendered git command>` returned <exit_code> ``. The rendered command includes explicit environment variables passed through `env`.

`_popen_git` returns `CommandResult(stdout: str, stderr: str, exit_code: int)`. It supports the same `allow_non_zero` keyword. On a disallowed non-zero exit, it raises `MacheteException(apply_fmt=False)` whose message starts with the formatted command/exit-code line and, when present, appends separate `stdout:` and `stderr:` blocks preserving raw command output.

Repository path methods are worktree-aware:
- `get_root_dir() -> str` returns the repository top-level and raises `MacheteException("Not a git repository")` when Git cannot resolve it.
- `get_worktree_git_subpath(*fragments: str) -> str` joins fragments under the current worktree git directory.
- `get_main_git_subpath(*fragments: str) -> str` joins fragments under the main repository git directory, even from a linked worktree.
- `get_git_machete_definition_file_path() -> str` returns `<main-git-dir>/machete` by default. If boolean config `machete.worktree.useTopLevelMacheteFile` is `false`, it returns `<worktree-git-dir>/machete` instead.
- `get_git_timespec_parsed_to_unix_timestamp(date: str) -> int` parses Git timespecs and raises `MacheteException(f"Cannot parse timespec: `{date}`")` on failure.

### Component: Branch/ref state, reflogs, and cache invalidation

`GitContext` caches repository metadata for repeated queries and flushes those caches after repository mutations. Mutating methods that invalidate cached state include `git_machete.git_operations.GitContext.add_remote`, `git_machete.git_operations.GitContext.create_branch`, `fetch_remote`, `fetch_ref`, `set_upstream_to`, `push`, `pull_ff_only`, `checkout`, `merge`, `rebase`, `delete_branch`, and `update_head_ref_to_new_hash_with_reflog_subject`. `fetch_remote(remote)` fetches a given remote at most once until caches are flushed.

Important query contracts:
```python
def get_local_branches(self) -> List[LocalBranchShortName]: ...
def get_remote_branches(self) -> List[RemoteBranchShortName]: ...
def get_commit_hash_by_revision(self, revision: AnyRevision) -> Optional[FullCommitHash]: ...
def get_tree_hash_by_commit_hash(self, commit_hash: FullCommitHash) -> Optional[FullTreeHash]: ...
def is_commit_present_in_repository(self, revision: AnyRevision) -> bool: ...
def get_reflog(self, branch: AnyBranchName) -> List[GitReflogEntry]: ...
def get_latest_checkout_timestamps(self) -> Dict[str, int]: ...
```

`git_machete.git_operations.GitContext.is_commit_present_in_repository` returns `True` only when `<revision>^{commit}` can be verified. `get_reflog` returns `GitReflogEntry(hash: FullCommitHash, reflog_subject: str)` entries; Git versions at least `2.14.2` may bulk-load local and fetch-counterpart reflogs into one cache, while older versions load per branch. `get_latest_checkout_timestamps` scans HEAD checkout reflog entries newest-to-oldest and records the first timestamp seen for each source and destination branch name.

### Component: Current branch and operation-in-progress guards

```python
def get_currently_checked_out_branch_or_none(self) -> Optional[LocalBranchShortName]: ...
def get_currently_rebased_branch_or_none(self) -> Optional[LocalBranchShortName]: ...
def get_current_branch_or_none(self) -> Optional[LocalBranchShortName]: ...
def get_current_branch(self) -> LocalBranchShortName: ...
def is_am_in_progress(self) -> bool: ...
def is_merge_in_progress(self) -> bool: ...
def expect_no_operation_in_progress(self) -> None: ...
```

`get_current_branch()` returns the checked-out branch, or the branch currently being rebased when HEAD is detached for a rebase; it raises `MacheteException("Not currently on any branch")` if neither is available. Operation checks use per-worktree Git state. `expect_no_operation_in_progress()` raises the first applicable `MacheteException`:
- `Rebase of <branch> in progress. Conclude the rebase first with `git rebase --continue` or `git rebase --abort`.`
- `` `git am` session in progress. Conclude `git am` first with `git am --continue` or `git am --abort`. ``
- `Cherry pick in progress. Conclude the cherry pick first with `git cherry-pick --continue` or `git cherry-pick --abort`.`
- `Merge in progress. Conclude the merge first with `git merge --continue` or `git merge --abort`.`
- `Revert in progress. Conclude the revert first with `git revert --continue` or `git revert --abort`.`

### Component: Remote/counterpart inference and sync status

Strict remote lookup uses branch tracking configuration only; combined lookup falls back to inference. Inference succeeds only when exactly one configured remote has a branch named `<remote>/<local-branch>`; zero or multiple matches return `None`.

```python
def get_strict_remote_for_fetching_of_branch(self, branch: LocalBranchShortName) -> Optional[str]: ...
def get_combined_remote_for_fetching_of_branch(self, branch: LocalBranchShortName, remotes: Optional[List[str]] = None) -> Optional[str]: ...
def get_strict_counterpart_for_fetching_of_branch(self, branch: LocalBranchShortName) -> Optional[RemoteBranchShortName]: ...
def get_combined_counterpart_for_fetching_of_branch(self, branch: LocalBranchShortName) -> Optional[RemoteBranchShortName]: ...
def get_strict_remote_sync_status(self, branch: LocalBranchShortName) -> Tuple[int, Optional[str]]: ...
def get_combined_remote_sync_status(self, branch: LocalBranchShortName) -> Tuple[int, Optional[str]]: ...
```

Remote sync status returns `(status_code, remote_name_or_none)` using `git_machete.constants.SyncToRemoteStatuses`: `NO_REMOTES = 0`, `UNTRACKED = 1`, `IN_SYNC_WITH_REMOTE = 2`, `BEHIND_REMOTE = 3`, `AHEAD_OF_REMOTE = 4`, `DIVERGED_FROM_AND_OLDER_THAN_REMOTE = 5`, `DIVERGED_FROM_AND_NEWER_THAN_REMOTE = 6`. If both local and remote counterpart are ancestors of each other, status is in-sync; if only local is ancestor of remote, it is behind; if only remote is ancestor of local, it is ahead; otherwise committer timestamps decide older-vs-newer divergence.

### Component: Mutating Git operations and hooks

```python
def add_remote(self, name: str, url: str) -> None: ...
def create_branch(self, branch: LocalBranchShortName, out_of_revision: AnyRevision, switch_head: bool) -> None: ...
def checkout(self, branch: LocalBranchShortName) -> None: ...
def fetch_remote(self, remote: str) -> None: ...
def fetch_ref(self, remote: str, ref: str) -> None: ...
def push(self, remote: str, branch: LocalBranchShortName, force_with_lease: bool = False) -> None: ...
def pull_ff_only(self, remote: str, remote_branch: RemoteBranchShortName) -> None: ...
def merge(self, branch: LocalBranchShortName, into: LocalBranchShortName, opt_no_edit_merge: bool) -> None: ...
def rebase(self, onto: AnyRevision, fork_revision: AnyRevision, branch: LocalBranchShortName, opt_no_interactive_rebase: bool) -> None: ...
```

`git_machete.git_operations.GitContext.add_remote` adds a Git remote and flushes caches. `git_machete.git_operations.GitContext.create_branch` creates `branch` from `out_of_revision`, optionally checks it out when `switch_head=True`, then flushes caches. `push` uses `--set-upstream` and uses `--force-with-lease` when requested and supported, otherwise `--force` on very old Git. `pull_ff_only` fetches, fast-forwards from the remote branch, sets upstream to that remote branch, and flushes caches. `merge` creates merge commits with message `Merge branch '<branch>' into <into>` and maps `opt_no_edit_merge=True` to `--no-edit`, otherwise `--edit`. `rebase` appends options from `GIT_MACHETE_REBASE_OPTS`, adds `--interactive` unless `opt_no_interactive_rebase` is true, and flushes caches afterward.

Hook support is centralized here. `get_hook_path(hook_name: str) -> str` prefers `core.hooksPath` and otherwise uses the main git directory’s `hooks` directory. `check_hook_executable(hook_path: str) -> bool` returns `False` for missing hooks; for non-executable hook files it returns `False` and, unless `advice.ignoredHook=false`, prints Git-style yellow hints: `hint: The '<hook_path>' hook was ignored because it's not set as executable.` and `hint: You can disable this warning with `git config advice.ignoredHook false`.` The `machete-pre-rebase` hook receives `(onto, fork_revision, branch)` and runs from the repository root; a non-zero hook exit raises `MacheteException` with `The machete-pre-rebase hook refused to rebase. Error code: {exit_code}\n`.

### Component: History, diff, and ancestry helpers

```python
def is_ancestor_or_equal(self, earlier_revision: AnyRevision, later_revision: AnyRevision) -> bool: ...
def is_equivalent_tree_reachable(self, equivalent_to: AnyRevision, reachable_from: AnyRevision) -> bool: ...
def display_diff(self, fork_point: AnyRevision, format_with_stat: bool, branch: LocalBranchShortName = None) -> int: ...
def display_branch_history_from_fork_point(self, branch: LocalBranchFullName, fork_point: FullCommitHash) -> int: ...
def commit_tree_with_given_parent_and_message_and_env(self, parent_revision: AnyRevision, msg: str, env: Dict[str, str]) -> FullCommitHash: ...
def update_head_ref_to_new_hash_with_reflog_subject(self, hash: FullCommitHash, reflog_subject: str) -> int: ...
```

`git_machete.git_operations.GitContext.is_ancestor_or_equal` compares resolved commit hashes through merge-base equality; callers are expected to pass revisions that resolve to commits. `is_equivalent_tree_reachable` returns true when `reachable_from` is the same commit as `equivalent_to` or reaches a commit whose tree equals `equivalent_to`’s tree. `display_diff` runs a fork-point diff, optionally with `--stat`, and compares either working tree vs fork point or `fork_point..branch`. `display_branch_history_from_fork_point` displays commits reachable from the branch but not from the fork point. `commit_tree_with_given_parent_and_message_and_env` creates a commit from `HEAD^{tree}` with the supplied parent/message/environment and returns its `FullCommitHash`. `update_head_ref_to_new_hash_with_reflog_subject` flushes caches, updates `HEAD` to the supplied hash, and records the supplied reflog subject.

## GitHub pull request integration

This ability connects the managed branch tree to GitHub pull requests: it resolves GitHub repository coordinates and authentication, reads and mutates PR metadata through the GitHub API, checks out PR branches and PR stacks, creates/retargets PRs, and rewrites branch annotations to reflect PR state.

### Component: Public GitHub resolution and API classes

**Import Path:** `from git_machete.github import GitHubClient, GitHubToken, RemoteAndOrganizationAndRepository`

#### Class: `git_machete.github.RemoteAndOrganizationAndRepository`

**Signature:**
```python
class RemoteAndOrganizationAndRepository:
    def __init__(
        self,
        remote: Optional[str],
        organization: Optional[str],
        repository: Optional[str],
    ) -> None: ...
```

Represents the selected Git remote and GitHub `organization/repository` pair. Instances expose public attributes `remote`, `organization`, and `repository`. `bool(instance)` is `True` only when all three are non-`None`; incomplete objects are falsey. The current source does not define a custom value-equality method, so equality is ordinary object equality rather than a documented public comparison API.

**Method: `git_machete.github.RemoteAndOrganizationAndRepository.from_url`**
```python
@classmethod
def from_url(
    cls,
    domain: str,
    url: str,
    remote: str,
) -> Optional["RemoteAndOrganizationAndRepository"]: ...
```
Parses GitHub remote URLs for the given domain. Supported forms are `https://<user>@<domain>/<org>/<repo>`, `https://<domain>/<org>/<repo>`, `git@<domain>:<org>/<repo>`, and `ssh://git@<domain>/<org>/<repo>`, with an optional trailing `.git` stripped from the repository name. Non-matching URLs return a falsey object with all fields set to `None`, not an exception.

`from_config(git)` is also used by GitHub workflows: it reads `machete.github.remote`, `machete.github.organization`, and `machete.github.repository` from the supplied Git context and returns the same field container; normal truthiness rules determine whether the config override is complete.

#### Class: `git_machete.github.GitHubToken`

**Signature:**
```python
class GitHubToken:
    GITHUB_TOKEN_ENV_VAR = "GITHUB_TOKEN"

    def __init__(self, value: str, provider: str) -> None: ...
```

`git_machete.github.GitHubToken.value` and `git_machete.github.GitHubToken.provider` are read-only properties returning the raw token string and the exact provider description supplied at construction.

**Method: `git_machete.github.GitHubToken.for_domain`**
```python
@classmethod
def for_domain(cls, domain: str) -> Optional["GitHubToken"]: ...
```
Resolves the first available token in this order:
1. `GITHUB_TOKEN` environment variable, with provider string `` `GITHUB_TOKEN` environment variable ``.
2. `~/.github-token`, with provider string `auth token for <domain> from `~/.github-token``. For `github.com`, a line without a hostname suffix is accepted; for custom domains, the token line must end with ` <domain>`.
3. `gh auth status --hostname <domain> --show-token`, extracting `Token: <token>` from stderr, with provider string `auth token for <domain> from `gh` GitHub CLI`.
4. `~/.config/hub`, under a matching host section and `oauth_token:` entry, with provider string `auth token for <domain> from `hub` GitHub CLI`.

If no source yields a token, it returns `None`. In debug mode the probing messages are numbered in the same order, beginning with `1. Trying to authenticate via `GITHUB_TOKEN` environment variable...` and ending with `4. Trying to authenticate via `hub` GitHub CLI...`. `get_possible_providers()` returns the user-facing provider list exactly as four tab-indented numbered lines: `GITHUB_TOKEN` environment variable, content of `~/.github-token`, current auth token from `gh`, and current auth token from `hub`.

#### Class: `git_machete.github.GitHubClient`

**Signature:**
```python
class GitHubClient:
    DEFAULT_GITHUB_DOMAIN = "github.com"

    def __init__(self, domain: str, organization: str, repository: str) -> None: ...
```

Construction stores the domain and repository coordinates and immediately resolves a token with `GitHubToken.for_domain(domain)`. The read-only properties `git_machete.github.GitHubClient.organization` and `git_machete.github.GitHubClient.repository` expose the constructor values.

PR-returning methods return objects with at least these attributes: `number: int`, `user: str`, `base: str`, `head: str`, `html_url: str`, `state: str`, `full_repository_name: Optional[str]`, and `repository_url: Optional[str]`. Their string representation is `PR #<number> by <user>: <head> -> <base>`.

Important workflow-facing methods and contracts:
- `create_pull_request(head, base, title, description, draft)` sends payload keys `head`, `base`, `title`, `body`, and `draft`, then returns the created PR object.
- `set_base_of_pull_request(number, base)` patches the PR with payload key `base`.
- `derive_pull_request_by_head(head)` queries open PRs by `<organization>:<head>` and returns the first result or `None`.
- `derive_pull_requests()` returns all open PRs, following GitHub pagination through `Link: ... rel="next"`.
- `derive_current_user_login()` returns `None` if no token was resolved; otherwise it queries `/user` and returns the `login` string.
- `get_pull_request_by_number_or_none(number)` returns the PR object on success and returns `None` when GitHub lookup raises a `MacheteException`.
- `checkout_pr_refs(git, remote, pr_number, branch)` fetches `pull/<pr_number>/head:<branch>` from the selected remote and checks out the local branch.

Requests use `https://api.github.com` for `DEFAULT_GITHUB_DOMAIN` and `https://<domain>/api/v3` otherwise. They send `Content-type: application/json`, `Accept: application/vnd.github.v3+json`, `User-Agent: git-machete`, and `Authorization: Bearer <token>` only when a token exists. HTTP `422` is converted to `UnprocessableEntityHTTPError` containing either the validation messages joined by newlines or the response message. HTTP `401`/`403` raise `MacheteException`; without a token the message includes `Provide a GitHub API token with `repo` access.` and `Visit `https://<domain>/settings/tokens` to generate a new one.`. HTTP `404` raises a token-guidance `MacheteException` listing `GitHubToken.get_possible_providers()`. HTTP `307` attempts to infer the renamed repository and retry; if it cannot infer, it raises guidance to update the remote URL manually. Other HTTP failures raise `MacheteException` ending with `Please open an issue regarding this topic under link: https://github.com/VirtusLab/git-machete/issues/new`. Connection failures raise `Could not connect to <api-prefix>: <error>`.

### Component: Repository selection for GitHub workflows

The GitHub domain is `machete.github.domain` when set, otherwise `github.com`. Repository selection then follows this precedence:
1. A complete config override from `machete.github.remote`, `machete.github.organization`, and `machete.github.repository`.
2. The only GitHub-looking remote URL, if exactly one exists.
3. The `origin` remote, if several GitHub remotes exist and `origin` is among them.
4. Branch tracking data for workflows that pass a branch (`create-pr` and `retarget-pr`), limited to the GitHub remotes under consideration.
5. Otherwise, abort with `Multiple non-origin remotes correspond to GitHub in this repository: <remotes> -> aborting. \nYou can also select the repository by providing some or all of git config keys: `machete.github.{domain,remote,organization,repository}`.\n`.

If no remotes exist, the failure is `No remotes defined for this repository (see `git remote`)`. If remotes exist but none matches the GitHub URL patterns for the domain, the failure says no remote seems to correspond to GitHub, suggests `git remote -v`, and points to `machete.github.{domain,remote,organization,repository}.`.

### Component: PR annotation synchronization

`sync_annotations_to_github_prs()` powers `git machete github anno-prs` and `git machete anno -H/--sync-github-prs`. It prints `Checking for open GitHub PRs... OK`, reads open PRs, and rewrites annotations for managed branches whose name equals a PR head.

Annotation text is replaced with `PR #<number>` for PRs authored by the current GitHub user, or `PR #<number> (<user>)` for PRs authored by someone else. Existing qualifier text such as `rebase=no` or `push=no` is preserved while free-form annotation text is overwritten. For foreign-author PRs with no existing qualifiers, `rebase=no push=no` is added automatically. If the PR base differs from the branch’s machete parent, the annotation text appends `WRONG PR BASE or MACHETE PARENT? PR has <base>` and a warning is emitted.

### Component: PR checkout workflows

`checkout_github_prs(pr_nos, *, all_opened_prs=False, my_opened_prs=False, opened_by=None, verbose=False, fail_on_missing_current_user_for_my_opened_prs=True)` backs `git machete github checkout-prs`. The CLI requires exactly one selector: explicit PR numbers, `--all`, `--mine`, or `--by=<login>`; `--all`, `--by`, `--mine`, and positional PR numbers are invalid for other GitHub subcommands.

For explicit numbers, missing PRs fail with `PR #<n> is not found in repository <organization>/<repository>`. `--all` with no open PRs warns `Currently there are no pull requests opened in repository ...`; `--mine` with no matches warns `Current user <user> has no open pull request in repository ...`; `--by` with no matches warns `User <login> has no open pull request in repository ...`. If `--mine` cannot determine the current user, the workflow either warns/returns or raises `Could not determine current user name, please check that the GitHub API token provided by one of the: <providers>is valid.` depending on its `fail_on_missing_current_user_for_my_opened_prs` flag.

For each selected PR, the workflow fetches the main remote, handles fork remotes when `full_repository_name`/`repository_url` are present, and raises `Could not check out PR #<n> because its head branch <head> is already deleted from <remote>.` when the remote head is gone. Deleted fork repositories warn `Pull request #<n> comes from fork and its repository is already deleted. No remote tracking data will be set up for <head> branch.` and are checked out through `checkout_pr_refs`. Closed PRs warn `Pull request #<n> is already closed.`.

The PR stack is expanded upward by following `base` names that match another open PR’s `head`. Branches are added to the machete file from root/topmost base down to the selected PR head: the topmost missing branch is added as a root, and lower branches are added onto the previous chain element. After checkout, annotations are synchronized with the same overwrite/preserve qualifier rules as `anno-prs`. When exactly one applicable PR was requested, the local checkout is switched to that PR’s `head` branch.

### Component: PR creation, retargeting, and sync

`create_github_pr(*, head, opt_draft, opt_onto)` backs `git machete github create-pr [--draft]`. Before creating the PR, it ensures there is at least one managed branch, offers/attempts to add the current branch when unmanaged, rejects a root branch with `Branch <branch> does not have a parent branch (it is a root), base branch for the PR cannot be established.`, rejects branches already included in the parent with `All commits in <head> branch are already included in <base> branch.\nCannot create pull request.`, and synchronizes/pushes the current branch when its remote status requires it. If there are no remotes, it raises `Could not create pull request - there are no remote repositories!`; if the user declines a remote-status prompt, it raises `Pull request creation interrupted.`.

The PR base is the machete parent. The command fetches the selected remote; if the base branch is missing there, it warns `Base branch for this PR (<base>) is not found on remote, pushing...` and pushes the base. It requires a fork point (`Could not find a fork-point for branch <head>.`), derives the PR title from the first unique commit subject, reads the body from `.git/info/description` (empty if absent), and prints `Creating a PR from <head> to <base>... OK, see <html_url>` or `Creating a draft PR ...` for draft mode. A `422` validation error such as `A pull request already exists for test_repo:<head>.` is propagated through `UnprocessableEntityHTTPError`/`MacheteException` handling. After creation it optionally sets a stripped milestone from `.git/info/milestone`, assigns the current user when known, and requests reviewers from non-empty lines of `.git/info/reviewers`; reviewer errors containing `Reviews may only be requested from collaborators.` are downgraded to a warning and do not abort. The branch annotation becomes `PR #<number>`.

`retarget_github_pr(head)` backs `git machete github retarget-pr`. The branch must be managed. If no PR exists for the head, it raises `No PR is opened in <organization>/<organization> for branch <head>` (the repeated organization name is the current user-visible text). If the branch is a root despite having a PR, it raises a message explaining that there is no parent branch and suggesting `git machete edit`. Otherwise it patches the PR base to the machete parent when needed, printing either `The base branch of PR #<n> has been switched to <parent>` or `The base branch of PR #<n> is already <parent>`, and rewrites the annotation to `PR #<n>` while preserving existing qualifier text.

`git machete github sync` first checks out open PRs for the current token’s user (`checkout_github_prs(..., my_opened_prs=True)`), then deletes unmanaged branches, then deletes untracked managed branches with no downstream branch. It is equivalent to the GitHub-aware cleanup mode of `git machete clean -H/--checkout-my-github-prs`.

## Hooks and annotation-driven customization

This ability customizes git-machete behavior through two extension points: branch annotations stored beside branch names in `.git/machete`, and executable hooks that decorate status output or gate history-changing workflows.

### Component: Branch annotation parsing and qualifier extraction

**Import Path:** `from git_machete.annotation import Annotation`

#### Class: `git_machete.annotation.Annotation`

**Signature:**
```python
class Annotation:
    def __init__(self, text: str) -> None: ...
    def get_unformatted_text(self) -> str: ...
    def get_formatted_text(self) -> str: ...
```

`Annotation` represents the text after a branch name in `.git/machete`. It keeps the stripped original annotation, extracts recognized workflow qualifiers, and provides normalized plain/styled renderings.

**Public attributes:**
- `text: str` — exactly `text.strip()` from the constructor argument.
- `text_without_qualifiers: str` — annotation text after removing recognized qualifiers and then stripping leading/trailing whitespace.
- `qualifiers_text: str` — normalized qualifier text rebuilt from parsed flags, never from original token order.
- `qualifiers` — an attribute-bearing object (the repository class is `Qualifiers`) with public fields:
  - `rebase: bool`, default `True`, set to `False` by `rebase=no`;
  - `push: bool`, default `True`, set to `False` by `push=no`;
  - `slide_out`, default `None`, set to `False` by `slide-out=no`.

**Qualifier recognition and normalization:**
- Recognized qualifiers are exactly `rebase=no`, `push=no`, and `slide-out=no`.
- A qualifier is recognized when the string contains a word-boundary match equivalent to `\b<qualifier-name>=no\b`. Malformed near-matches such as `rebase=nopush=no`, `annotation1rebase=no`, or `push=noannotation2` remain ordinary annotation text and do not affect `qualifiers` or `qualifiers_text`.
- Recognized qualifiers may appear before, after, or between free-form words. Duplicates collapse to a single output token.
- `qualifiers_text` is always emitted in fixed order for whichever flags are present: `rebase=no push=no slide-out=no`. For example:
  - `push=no text rebase=no` gives `text_without_qualifiers == "text"` and `qualifiers_text == "rebase=no push=no"`;
  - `slide-out=no rebase=no` gives `qualifiers_text == "rebase=no slide-out=no"`;
  - `text rebase=no push=no slide-out=no push=no` gives `qualifiers_text == "rebase=no push=no slide-out=no"`.

**Rendering methods:**
- `get_unformatted_text()` returns `""` when both `text_without_qualifiers` and `qualifiers_text` are empty. Otherwise it returns one leading space, then `text_without_qualifiers` if present, then a single separator space if both parts are present, then `qualifiers_text`. There is no trailing whitespace. If only qualifiers exist, the result is e.g. `" rebase=no push=no"`.
- `get_formatted_text()` follows the same content ordering, but uses two leading spaces and applies git-machete display styling to the two parts when coloring/styling is enabled: free-form text is dimmed, and qualifier text is underlined then dimmed. In ASCII-only/no-style output the same text and spacing are preserved without escape sequences. There is no trailing whitespace.

### Component: Qualifier effects and annotation rewrites

The parsed qualifiers are semantic controls, not only display text:
- `rebase=no` suppresses parent rebasing for that branch during `traverse` in rebase mode.
- `push=no` suppresses remote push/first-push decisions for that branch during `traverse`.
- `slide-out=no` prevents `traverse` from automatically sliding the branch out even when it is merged to its upstream.

Commands that rewrite annotations must preserve or replace qualifiers according to the workflow:
- `git machete anno` replaces the entire annotation for the selected branch with the provided text and reparses qualifiers from that new text; giving an empty annotation removes an existing annotation.
- `discover` rebuilds the tree while retaining existing qualifier text and clearing free-form annotation text.
- GitHub PR annotation flows that synchronize PR metadata replace the free-form PR annotation text while preserving existing `qualifiers_text`; when annotating a PR owned by another user and no qualifiers are already present, they add `rebase=no push=no`.
- Creating a new PR writes `PR #<number>` as the branch annotation. Retargeting an existing PR writes `PR #<number>` and preserves existing qualifier text when present.

### Component: Hook behavior contracts

Git-machete hook lookup honors `git config core.hooksPath` first; otherwise hooks are looked up in the main repository Git directory’s `hooks` directory. Hooks are executed with the repository/worktree root as their current working directory. Missing hooks are silently skipped.

If a hook file exists but is not executable, it is ignored. Unless `git config advice.ignoredHook` is exactly `false`, stderr receives these two warning message texts, possibly colorized:
```text
hint: The '<hook-path>' hook was ignored because it's not set as executable.
hint: You can disable this warning with `git config advice.ignoredHook false`.
```

Supported hooks:

- **`machete-pre-rebase <new-base> <fork-point-hash> <branch-being-rebased>`**
  Runs before rebases started by `reapply`, `slide-out`, `traverse`, and `update`; it is not used by `squash`. The three arguments match the revisions passed to `git rebase --onto`. Exit code `0` allows the normal Git rebase to start, before Git’s own `pre-rebase` hook. A non-zero exit code aborts the rebase by raising `MacheteException` with message text `The machete-pre-rebase hook refused to rebase. Error code: <exit-code>`; the stored message includes a trailing newline.

- **`machete-post-slide-out <new-upstream> <lowest-slid-out-branch> [<new-downstreams>...]`**
  Runs after `advance`, `slide-out`, or `traverse` has completed a slide-out and saved the updated `.git/machete` layout. The first argument is the new upstream of the slid-out segment, the second is the lowest slid-out branch, and any remaining arguments are downstream branches reattached under the new upstream. A non-zero exit code raises `MacheteException` with message text `The machete-post-slide-out hook exited with <exit-code>, aborting.`; the stored message includes a trailing newline. The already-applied tree rewrite is not rolled back.

- **`machete-status-branch <branch-name>`**
  Runs once for each branch displayed by `discover`, `status`, and `traverse`. The environment includes `ASCII_ONLY=true` in ASCII-only output mode and `ASCII_ONLY=false` otherwise. On exit code `0`, non-whitespace stdout is appended at the end of the branch line after annotation and remote-sync text, prefixed by two spaces; embedded newlines are replaced by spaces and trailing whitespace is stripped. Whitespace-only stdout is ignored. On non-zero exit code, stdout and stderr are ignored and rendering continues.

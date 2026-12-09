Implement the Python repository from scratch in `/workspace/salt-lint` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`salt-lint` is a Python-based command-line linter for SaltStack state files. It is built to scan `.sls` and related Jinja templates for style issues, risky patterns, and deprecated Salt usage, so teams can enforce consistent state definitions before those files are committed or deployed.

The repository is centered on the `salt-lint` CLI rather than a service or framework. Users primarily invoke it against one or more files, directories, or standard input; the tool then loads configuration from `.salt-lint` or an explicit config file, assembles the active rule set, runs those rules across the targeted files, and reports findings in human-readable or JSON form. The codebase also exposes a rule authoring surface through its Python rule classes, which is how built-in checks and custom plugin rules are integrated.

Major workflows in the repository include:
- **Lint execution and reporting**: parse CLI options, collect targets, run checks, and emit sorted default, severity-aware, or JSON output.
- **Configuration and rule selection**: merge command-line options with YAML configuration for excludes, tags, skip lists, verbosity, severity display, and rule-specific ignore patterns.
- **Rule loading and extensibility**: load built-in rules from `saltlint/rules` and dynamically import additional rules from user-supplied rule directories.
- **Salt-specific validation**: enforce formatting and naming conventions in SLS and Jinja files, and detect deprecated Salt states or arguments through dedicated deprecation rules.

In practice, `salt-lint` is best understood as a specialized quality gate for Salt state repositories: a CLI tool with a configurable rule engine and plugin model tailored to Salt configuration code.

## CLI lint execution

This ability is the top-level `salt-lint` workflow: public invocation parses command-line arguments, optionally adds STDIN content as an SLS target, loads configuration and rules, delegates scanning, emits selected output only when needed, and returns lint-oriented process codes.

### Component: public entrypoints

#### Console command: `salt-lint`

The installed command is exposed by packaging as the console-script entry point:

```text
salt-lint = saltlint.cli:run
```

Invoking `salt-lint ...` therefore calls `saltlint.cli.run()` and uses that function’s return value as the process exit code under normal console-script execution.

#### Function: `run`

**Import Path:** `from saltlint.cli import run`

**Signature:**
```python
def run(args=None):
    ...
```

**Parameters:**
- `args`: optional sequence of CLI argument strings. When `None`, arguments are read from `sys.argv[1:]`.

**Returns / exits:**
- Returns `0` when linting/listing completes successfully with no lint findings.
- Returns `2` when lint findings are found, after formatting those findings.
- Returns `2` when configuration loading raises `saltlint.config.SaltLintConfigError`; the exception text is printed to **stdout** before returning.
- Returns `1` when no targets are available and neither rule listing nor tag listing was requested; in that case parser help is printed to **stderr**.
- `--help`, `--version`, invalid options, and other `argparse`-handled exits raise `SystemExit` rather than returning an integer. Version output uses the form `salt-lint <VERSION>` because the parser program name is `saltlint.NAME`.

**Notes (Logic & Behavior):**
- On Python 2, `run()` wraps `sys.stdout` with a UTF-8 writer before parsing and output.
- The parser is built with `argparse.ArgumentParser(prog=saltlint.NAME, description=saltlint.DESCRIPTION)`.
- Execution order is: parse arguments; initialize a target `set` from positional files; if `sys.stdin.isatty()` is false, read all STDIN into one temporary file with suffix `.sls` and add that file path to the same target set; build `Configuration(vars(options))`; handle the no-target help case; load rules into an initially empty rule collection from `config.rulesdirs`; handle `-L` / `-T` listing; scan targets; unlink the STDIN temporary file on this normal post-scan path; sort and format findings if any.
- STDIN is additive: explicit files and the generated `.sls` temporary file are linted in the same run. The top-level target container is a `set`, so duplicate paths are collapsed and user-supplied processing order is not guaranteed before final problem sorting.
- The STDIN temporary file is only removed on the normal path after runner execution. Early returns for configuration errors, rule listing, or tag listing do not go through that cleanup path.
- Lint output is emitted only when the collected problem list is non-empty. A successful lint run with no findings returns `0` without formatter output.

#### Module execution: `python -m saltlint`

Running the package as a module executes `saltlint.__main__` at module top level. Its behavior is to call `sys.exit(run())`, suppress broken-pipe `IOError` values whose `errno` is `errno.EPIPE`, and translate a `RuntimeError` into `SystemExit(str(exc))` while preserving exception chaining via `future.utils.raise_from`.

### Component: CLI argument surface

The CLI parser accepts zero or more positional targets so STDIN-only runs are valid:

```text
FILE ...
```

Important options and their effective parser destinations/defaults are:

- `--version`: `argparse` version action using `'%(prog)s {}'.format(saltlint.VERSION)`.
- `-L`: `dest='listrules'`, `store_true`, default `False`; after rule loading, prints the active rule collection to stdout and returns `0`.
- `-T`: `dest='listtags'`, `store_true`; after rule loading, prints `collection.listtags()` to stdout and returns `0`.
- `-r RULESDIR`: `dest='rulesdir'`, appendable list, default `[]`.
- `-R`: `dest='use_default_rules'`, `store_true`, default `False`.
- `-t TAGS`: `dest='tags'`, appendable list, default `[]`.
- `-x SKIP_LIST`: `dest='skip_list'`, appendable list, default `[]`.
- `-v`: `dest='verbosity'`, count action, default `0`.
- `--exclude EXCLUDE_PATHS`: `dest='exclude_paths'`, repeatable append list, default `[]`.
- `--nocolor` / `--nocolour`: `dest='colored'`, `store_false`; default is whether `sys.stdout.isatty()` is available and true.
- `--force-color` / `--force-colour`: `dest='colored'`, `store_true`.
- `--json`: `dest='json'`, `store_true`, default `False`.
- `--severity`: `dest='severity'`, `store_true`, default `False`.
- `-c C`: stores the selected configuration-file path under option key `c`; the configuration layer defaults to `.salt-lint` when this is absent.

The no-target help check happens after configuration construction. Therefore an invalid configuration causes the configuration-error return path even if no positional files were supplied.

### Component: lint orchestration, output selection, and ordering

After configuration is available, the CLI creates a rule collection, extends it once for each directory in `config.rulesdirs`, and then delegates each remaining target to the runner with a shared checked-file set so repeated paths are not linted again across top-level inputs. Directory and file normalization, exclusion handling, and per-file rule execution belong to the runner layer.

Output mode selection follows this precedence:

1. JSON mode when `config.json` is true.
2. Severity-annotated human output when `config.severity` is true and JSON is not active.
3. Default human output otherwise, using `config.colored` for color support.

Before formatter output, findings are sorted deterministically by:

1. `problem.filename`
2. `problem.linenumber`
3. `problem.rule.id`

If the sorted problem list is non-empty, the selected formatter processes the entire list and `run()` returns `2`; otherwise `run()` returns `0` and prints no lint-result output.

## Configuration and rule selection

This ability is centered on `saltlint.config.Configuration`: it eagerly reads the selected YAML configuration file, merges it with CLI-style option values, and exposes the normalized attributes that drive rule directory loading, tag filtering, skip lists, output modes, and per-rule file ignores.

### Component: Public configuration interface

**Import Path:** `from saltlint.config import Configuration`

#### Class: `saltlint.config.Configuration`

**Signature:**
```python
class Configuration(object):
    def __init__(self, options={}): ...
```

**Parameters:**
- `options` (`dict`, optional): parsed CLI options. Important keys include `c`, `verbosity`, `exclude_paths`, `skip_list`, `tags`, `use_default_rules`, `rulesdir`, `colored`, `json`, and `severity`.

**Raises:**
- `saltlint.config.SaltLintConfigError` for the two explicit validation failures handled by this component:
  - YAML parser failures are wrapped with message form `invalid config: <original yaml exception>`.
  - A non-string `rules.*.ignore` value raises exactly `invalid config: ignore should contain file patterns`.

**Notes (Logic & Behavior):**
- Initialization is eager: constructing `Configuration(...)` immediately selects, reads, parses, and applies the configuration file, then populates public attributes.
- The config file path is `options.get('c')` when that value is not `None`; otherwise it is `.salt-lint` in the current working directory.
- A missing config file is treated as no file content and therefore an empty configuration.
- YAML is parsed with safe YAML loading. Only YAML parser errors are converted into `saltlint.config.SaltLintConfigError`; unsupported YAML shapes outside the documented mapping/list/string forms are not broadly normalized.

### Component: Effective attributes and merge rules

`Configuration` exposes these public attributes after initialization:

- `verbosity`: starts as `options.get('verbosity', 0)`. If config key `verbosity` exists, its value is added with `+=`.
- `exclude_paths`: starts as `options.get('exclude_paths', [])`. If config key `exclude_paths` exists, that value is appended via list concatenation. The supported config shape is list-like.
- `skip_list`: starts from `options.get('skip_list', [])`; config key `skip_list`, when present, is concatenated into that same list-like value. Each item is converted with `str(item)`, split on literal commas, and added to a `frozenset`. No whitespace trimming is performed, so `"204, 206"` becomes entries `"204"` and `" 206"`.
- `tags`: starts as `options.get('tags', [])`; config key `tags`, when present, is combined with `+=`. The normal supported config shape is a list. Only if the final `self.tags` object is itself a string is it split on commas; string elements inside a list are not split.
- `rulesdirs`: built from `rulesdir` and `use_default_rules`.
  - `rulesdir` starts as `options.get('rulesdir', [])`; config key `rulesdir`, when present, is appended to it, so config values are expected to be list-like.
  - `use_default_rules` starts as `options.get('use_default_rules', False)` and is OR-ed with config key `use_default_rules` when that key exists.
  - If `use_default_rules` is truthy, `rulesdirs` is the merged `rulesdir` list followed by the built-in `default_rulesdir`.
  - Otherwise, `rulesdirs` is the merged `rulesdir` list when non-empty, or `[default_rulesdir]` when no custom rule directory was supplied.
- `colored`: taken only from `options.get('colored', hasattr(sys.stdout, 'isatty') and sys.stdout.isatty())`; config files do not override it.
- `json`: starts as `options.get('json', False)`. If config key `json` exists, it replaces the CLI value even when the replacement is `False`.
- `severity`: starts as `options.get('severity', False)`. If config key `severity` exists, it replaces the CLI value even when the replacement is `False`.
- `rules`: a dictionary keyed by stringified rule ids or tags. It contains per-rule configuration consumed by rule filtering.

For list-valued option inputs, the merge behavior reuses the option-provided list objects rather than defensively copying them. When corresponding config keys are present, `exclude_paths`, `tags`, `rulesdir`, and the local list used to build `skip_list` may therefore mutate caller-supplied lists.

### Component: Rule-specific ignore configuration

A YAML `rules:` mapping may be keyed by rule id or tag, for example `210` or `formatting`. Only `ignore` is consumed; other per-rule keys are ignored by this component. The top-level `rules` value is processed only when it is a dictionary.

For each processed entry:
- the key is stored as `str(name)`, so numeric YAML keys become string rule ids;
- if `ignore` is absent, the rule/tag entry exists with no ignore matcher;
- if `ignore` is present, it must be a string of newline-separated path patterns;
- ignore matching uses `gitwildmatch` semantics and produces a matcher object exposing `match_file(filepath)`.

This schema is the cross-module contract used by rule evaluation: rule ids and tags are compared as strings against configured ignore matchers.

### Component: Per-rule file ignore checks

#### Method: `saltlint.config.Configuration.is_file_ignored`

**Signature:**
```python
def is_file_ignored(self, filepath, rule): ...
```

**Parameters:**
- `filepath`: file path to test against configured ignore patterns.
- `rule`: rule id or tag; it is converted with `str(rule)` before lookup.

**Returns:**
- `bool`: `True` when `filepath` matches the configured ignore patterns for the stringified rule/tag; otherwise `False`.

**Behavior:**
- If the stringified rule/tag is not present in `self.rules`, returns `False`.
- If the entry exists but has no `ignore` matcher, returns `False`.
- Otherwise returns the result of the configured `gitwildmatch` matcher’s `match_file(filepath)`.

Example behavior: with an ignore block for `formatting` containing `tests/test-extension-failure` and `tests/**/*.jinja`, `is_file_ignored('tests/test-extension-failure', 'formatting')` is true, `is_file_ignored('tests/test-extension-failure', '210')` is false, nested `tests/.../*.jinja` paths match, and a top-level `test.jinja` does not match that nested pattern.

### Component: How configuration drives rule selection

`saltlint.config.Configuration` is consumed as the configuration boundary for later components:
- the CLI constructs `Configuration(options_dict)` and catches `saltlint.config.SaltLintConfigError`, reporting the exception text and returning configuration-failure exit status;
- `config.rulesdirs` determines which built-in or custom rule directories are loaded;
- `config.json`, `config.severity`, and `config.colored` select the formatter;
- `config.tags` and `config.skip_list` are passed into rule execution; and
- rule evaluation calls `saltlint.config.Configuration.is_file_ignored` for both a rule id and each rule tag before running that rule on a file.

Together, these attributes make `saltlint.config.Configuration` the effective source of truth for global rule selection and fine-grained per-file suppression.

## Rule discovery and plugin loading

This ability assembles the active lint rule set from already-resolved rule directories, including the bundled built-in rules and optional user plugin directories, and exposes the loaded rules through rule and tag listing views.

### Component: Resolved rule directories

Rule discovery consumes `Configuration.rulesdirs`; directory precedence and merging belong to `saltlint.config.Configuration`, not to the collection itself.

**Directory selection contract:**
- With no custom rules directory, the bundled built-in rules directory is used.
- CLI/config `rulesdir` values provide custom rule directories.
- Custom rule directories replace bundled rules by default.
- `use_default_rules` / `-R` appends the bundled rules directory after the custom directories, so both custom and default rules are loaded in that order.
- The CLI uses `config.rulesdirs` as an ordered list and attempts to load every directory in it.

### Component: Rule collection container

**Import Path**: `from saltlint.linter.collection import RulesCollection`

#### Class: `saltlint.linter.collection.RulesCollection`

**Signature:**
```python
class RulesCollection(object):
    def __init__(self, config=Configuration()): ...
    def register(self, obj): ...
    def __iter__(self): ...
    def __len__(self): ...
    def extend(self, more): ...
    def __repr__(self): ...
    def listtags(self): ...
    @classmethod
    def create_from_directory(cls, rulesdir, config): ...
```

**Constructor state:**
- Initializes `self.rules` to an empty list.
- Stores the provided `config` object as `self.config`.
- Callers may omit `config`; the public signature uses `Configuration()` as the default value.

**Container behavior:**
- `__iter__()` returns an iterator over `self.rules`.
- `__len__()` returns `len(self.rules)`.
- This iterable behavior is part of the loading path: `extend(...)` can receive another `RulesCollection` directly.

**Methods:**
- `register(obj)`: appends `obj` only when no existing rule in `self.rules` has the same `rule.id`. Duplicate IDs are ignored silently by this method.
- `extend(more)`: extends `self.rules` with every item from any iterable of rule objects. It is a raw append/extend operation and does **not** de-duplicate rule IDs; duplicates can exist when rules are added through `extend` or through multiple loaded directories.
- `create_from_directory(rulesdir, config)`: class factory that expands `~` in `rulesdir`, loads plugin rule instances from that directory, assigns the resulting list to the returned collection’s `rules`, and stores the same `config` on the collection.

**Failure behavior:**
- A missing or non-matching directory simply yields no plugin files and therefore an empty loaded collection.
- Import errors, syntax errors, missing same-named attributes/classes, and constructor exceptions from matching plugin files are not wrapped or converted by the collection layer; they propagate to the caller.

### Component: Plugin discovery contract

The supporting plugin loader scans each configured rule directory for Python files whose basename begins with an ASCII letter and matches the pattern `[A-Za-z]*.py`. Discovery follows the filesystem glob result order; no stronger sorted ordering guarantee is provided for the in-memory `rules` list.

For each matching file:
- the plugin name is the filename without `.py`;
- the module must expose an attribute, normally a rule class, with exactly the same name as that plugin name;
- that attribute is called with the active `config` object;
- the returned instance is appended to the loaded rule list.

For example, a plugin file `MyRule.py` must provide a callable or class named `MyRule` that accepts `config`. The instance must be rule-like: listing requires `id`, `shortdesc`, `description`, and `tags`; execution behavior is defined by the shared custom-rule authoring surface.

### Component: Rule and tag inspection output

`RulesCollection.__repr__()` is the rule-listing representation used by `salt-lint -L`.

**Rule listing contract:**
- Rules are sorted by `rule.id` only for the rendered listing.
- Each rule contributes `rule.verbose()`.
- Entries are joined with `"\n"`.
- `Rule.verbose()` returns exactly `"<id>: <shortdesc>\n <description>"`.

`RulesCollection.listtags()` is the tag-listing representation used by `salt-lint -T`.

**Tag listing contract:**
- Returns one newline-joined string.
- Tag names are sorted alphabetically.
- For each tag, the output line is produced from the tag name, one space, and the Python list representation of bracketed rule IDs.
- Each bracketed ID has the form `"[<rule.id>]"`.
- The list of IDs for a tag preserves current collection iteration order; IDs within a tag are not separately sorted.

Example output shape:
```text
formatting ['[201]', '[204]']
jinja ['[202]']
```

### Component: CLI loading workflow

The public CLI entrypoint `saltlint.cli.run(args=None)` uses this discovery layer as follows:
1. Build the merged `Configuration`.
2. Create `RulesCollection(config)`.
3. For each directory in `config.rulesdirs`, load a collection with `RulesCollection.create_from_directory(rulesdir, config)` and pass that collection directly to `collection.extend(...)`.
4. If `-L` / `listrules` is set, print `collection` and return `0`.
5. If `-T` / `listtags` is set, print `collection.listtags()` and return `0`.

The related parser flags are `-r` for appendable custom rule directories, `-R` to keep default rules in addition to custom directories, `-L` to list rules, and `-T` to list tags.

## File targeting and scan orchestration

This ability is centered on `saltlint.linter.runner.Runner`, which normalizes one supplied path into a lint target, applies runner-level exclusion and duplicate checks, and delegates rule execution to the active rule collection.

### Component: Direct public interface: `Runner`

**Import Path:** `from saltlint.linter.runner import Runner`

#### Class: `saltlint.linter.runner.Runner`

**Signature:**
```python
class Runner(object):
    def __init__(self, collection, file_name: str, config, checked_files: set = None): ...
    def is_excluded(self, file_path: str) -> bool: ...
    def is_already_checked(self, file_path: str) -> bool: ...
    def run(self) -> list: ...
```

**Constructor parameters:**
- `collection`: object used for rule execution. For normal linting this is a rules collection exposing `run(statefile, tags=..., skip_list=...)`.
- `file_name`: the single user-supplied file or directory path for this runner instance.
- `config`: configuration object supplying at least `tags`, `skip_list`, `verbosity`, and `exclude_paths` attributes.
- `checked_files`: optional mutable set of path strings already scanned by previous runner instances. If provided, it is reused by reference; if omitted, the runner creates a new empty set.

**Externally relevant attributes:**
- `collection`: the collection object passed to the constructor.
- `files`: a `set` of candidate `(path, type)` tuples created during construction.
- `config`, `tags`, `skip_list`, `verbosity`: copied from the supplied configuration for later dispatch.
- `exclude_paths`: a list derived from `config.exclude_paths`. Each configured entry is stripped of surrounding whitespace, and the list contains both the stripped value and its absolute-path form. If no excludes are configured, this is `[]`.
- `checked_files`: the shared or newly created set used for exact path-string duplicate suppression.

### Component: Target normalization

One `Runner` instance creates exactly one candidate target tuple unless callers mutate `files` themselves.

- If `file_name` is an existing directory according to the filesystem, the runner creates one synthetic Salt state target: `path = os.path.join(file_name, 'init.sls')` and `type = 'state'`. This hard-coded `'state'` value bypasses extension-based type inference; it is not the same as the normal `.sls` type value.
- If `file_name` is not a directory, the runner uses the path unchanged and infers the type from the file extension: `.sls` maps to `'sls'`, `.jinja`, `.jinja2`, and `.j2` map to `'jinja'`, and other extensions map to `None`.
- The runner does not recursively walk directories and does not verify that the final target file exists or is readable before dispatching. Missing or unreadable files are handled by the collection layer.

### Component: Filtering helpers

#### `Runner.is_excluded`

**Signature:**
```python
def is_excluded(self, file_path: str) -> bool: ...
```

Returns `True` when `file_path.startswith(path)` is true for any entry in `runner.exclude_paths`; otherwise returns `False`. Matching is simple prefix matching against the normalized exclude list.

#### `Runner.is_already_checked`

**Signature:**
```python
def is_already_checked(self, file_path: str) -> bool: ...
```

Returns `True` when the exact `file_path` string is already present in `runner.checked_files`; otherwise returns `False`.

### Component: Execution contract for `saltlint.linter.runner.Runner.run`

#### Method: `saltlint.linter.runner.Runner.run`

**Signature:**
```python
def run(self) -> list: ...
```

**Returns:**
A list containing the problem/match objects returned by the collection for all dispatched targets. The runner does not reshape or sort those objects.

**Behavior:**
- Each dispatched target is a dictionary with exactly the path/type schema used by the rule engine: `{'path': file_path, 'type': file_type}`.
- A candidate is skipped if its path is excluded, if its exact path string is already in `checked_files`, or if an equivalent target dictionary has already been accepted during the same `run()` call.
- Candidate storage uses a set, so callers should not rely on deterministic iteration order if multiple candidates are ever present.
- When `verbosity > 0`, the runner prints the exact line `Examining <path> of type <type>` before invoking the collection for that target.
- For each accepted target, rule execution is delegated to the collection with `tags` converted to `set(self.tags)` and `skip_list` passed through unchanged from configuration.
- `run()` does not catch exceptions raised by `collection.run(...)`; such exceptions propagate to the caller.
- After collection execution for the accepted targets, `checked_files` is updated with the dispatched file path strings only. Excluded targets and targets skipped because they were already checked are not added.

### Component: Cross-module orchestration notes

The CLI creates a shared `checked_files` set and passes it to each `Runner` it constructs for top-level file arguments, so duplicate suppression across CLI arguments is based solely on exact path strings that were actually dispatched. The collection receives the runner’s `{'path': ..., 'type': ...}` target dictionary, including `type='state'` for directory-derived `init.sls` targets; rule language checks elsewhere may still derive language from the path itself rather than relying only on this `type` value.

## Rule evaluation engine

The rule evaluation engine is centered on `saltlint.linter.collection.RulesCollection`: it stores the active rule objects, reads one normalized target file, applies tag/skip/ignore filtering, and returns lint `Match` objects in deterministic collection order for later sorting and formatting.

### Component: Rule collection direct interface

#### Class: `saltlint.linter.collection.RulesCollection`

**Import Path**: `from saltlint.linter.collection import RulesCollection`

**Signature:**
```python
class RulesCollection(object):
    def __init__(self, config=Configuration()): ...
    def register(self, obj): ...
    def run(self, statefile, tags=set(), skip_list=frozenset()): ...
```

**State and role:**
- `self.rules` is an ordered list initialized empty by the constructor.
- `self.config` stores the constructor argument unchanged. The default in the public signature is a constructed `Configuration()` object, not `None`.
- The collection is iterable over `self.rules` and its length is the length of that list; rule evaluation uses the same stored order.
- Rule objects consumed by this class must expose at least `id`, `tags`, `matchlines(statefile, text)`, and `matchfulltext(statefile, text)`. The collection does not perform schema validation beyond normal attribute access.

#### Method: `saltlint.linter.collection.RulesCollection.register`

**Signature:**
```python
def register(self, obj): ...
```

**Parameters:**
- `obj`: a rule-like object with an `id` attribute.

**Returns:**
- `None`.

**Behavior:**
- Appends `obj` to `self.rules` only when no existing registered rule has the same `id`.
- If a rule with the same `id` is already present, registration is a silent no-op and the first registered object remains in position.
- There is no custom validation or conversion of `obj`; missing attributes fail through ordinary Python attribute errors.

### Component: Per-file evaluation with `RulesCollection.run`

#### Method: `saltlint.linter.collection.RulesCollection.run`

**Signature:**
```python
def run(self, statefile, tags=set(), skip_list=frozenset()): ...
```

**Parameters:**
- `statefile` (`dict`): target metadata. `statefile['path']` is required and is the only key read directly by `RulesCollection.run`; callers commonly also provide `type`, but this method does not consume it.
- `tags` (`set`, optional): selected rule ids and/or tag names. The default empty set means no tag restriction.
- `skip_list` (`frozenset`, optional): rule ids and/or tag names to suppress for this run.

**Returns:**
- `list`: lint matches produced by the surviving rules. The method does not sort or deduplicate matches.

**Unreadable-file behavior:**
- The method reads `statefile['path']` as UTF-8 text before evaluating any rule.
- If an `IOError` occurs while opening/reading that path, it prints exactly this warning shape to `sys.stderr` and returns an empty list:
  ```text
  WARNING: Couldn't open <path> - <strerror>
  ```
  where `<path>` is `statefile['path']` and `<strerror>` is the exception’s `strerror` value. The printed warning includes the normal trailing newline from `print`.

**Rule-selection lifecycle and ordering:**
For each rule in `self.rules` insertion order:
1. Build the rule selector set from `rule.tags` plus `rule.id`.
2. Apply the tag filter. The rule is eligible only when `tags` is empty or when `tags` intersects the selector set. Because `rule.id` is part of the selector set, `tags` may select by rule id as well as by tag name.
3. Apply config-driven file ignores. For each selector value (`rule.id` and each tag), call the stored configuration’s `is_file_ignored(statefile['path'], selector)`. If any call is true, the whole rule is skipped for this file; neither line nor full-text matching runs for that rule.
4. Apply `skip_list`. If `skip_list` intersects the selector set, the whole rule is skipped for this file.
5. Aggregate matches from the rule by extending the result list with line-based results first, then full-text results: `matchlines(...)` contributions always precede `matchfulltext(...)` contributions for the same rule.

This layer preserves rule order and per-rule result order. Any final ordering by filename, line number, or rule id is performed outside the evaluation engine.

### Component: Match objects returned by the engine

`RulesCollection.run` returns `Match` instances produced by rule methods. A match is a simple attribute container with:
- `linenumber`
- `line`
- `filename`
- `rule`
- `message`

When no explicit message is supplied, `message` defaults to `rule.shortdesc`. Its representation is observable and has the format:
```text
[<rule.id>] (<message>) matched <filename>:<linenumber> <line>
```

### Component: Suppression semantics during matching

Inline `# noqa` suppression for line-oriented rules is handled by the rule matching layer used by `RulesCollection.run`, not by the collection filter itself. For line-based matching:
- A rule whose language restrictions do not accept the file path produces no matches.
- Lines whose left-stripped content starts with `#` are ignored before matching.
- If a line contains the literal substring `# noqa`, the substring after the first occurrence is split on whitespace with no punctuation cleanup. For example, `# noqa: 204 206` yields tokens including `':'`, `'204'`, and `'206'`; suppression works because rule ids are checked by exact string membership. A compact form such as `# noqa:204` is therefore not equivalent to `# noqa: 204`.
- If the current rule id is present in those tokens, that line is skipped for that rule.
- A truthy string returned by a line rule becomes the match message; other truthy values produce a match whose message falls back to `rule.shortdesc`.

Full-text rules are different: `RulesCollection.run` only calls `matchfulltext(...)` after the whole-rule filters above. Section-level or text-level `# noqa` handling is not automatic in the collection; a full-text rule must implement its own suppression behavior if it wants such comments to affect its results.

These contracts apply specifically to `saltlint.linter.collection.RulesCollection`, `saltlint.linter.collection.RulesCollection.register`, and `saltlint.linter.collection.RulesCollection.run` within the rule evaluation engine.

## Lint result formatting

This ability is the final reporting stage: collected lint findings are sorted by the CLI, then emitted unchanged through the selected formatter as plain text, severity-annotated text, or one JSON array.

### Component: Public formatting entry points and ordering

**Import Path:** `from saltlint.cli import initialize_formatter, sort_problems`

#### Functions

```python
def initialize_formatter(config): ...
def sort_problems(problems): ...
```

`initialize_formatter(config)` chooses a formatter from `saltlint.formatters` using package-level exports. The package must support:

```python
import saltlint.formatters
saltlint.formatters.Formatter
saltlint.formatters.SeverityFormatter
saltlint.formatters.JsonFormatter
```

Selection rules are ordered:
1. if `config.json` is truthy, return `saltlint.formatters.JsonFormatter()`;
2. else if `config.severity` is truthy, return `saltlint.formatters.SeverityFormatter(config.colored)`;
3. otherwise return `saltlint.formatters.Formatter(config.colored)`.

JSON mode therefore takes precedence over severity mode. `JsonFormatter` inherits the base constructor shape but is instantiated without a color argument by this helper.

`sort_problems(problems)` mutates the supplied mutable list in place and returns that same list object. It must not return a separately sorted copy. The sort key is exactly `(problem.filename, problem.linenumber, problem.rule.id)`. Formatter classes preserve input order and do not sort internally.

### Component: Formatter input/result object contract

Formatters accept problem-like objects with at least these attributes:
- `filename`
- `linenumber`
- `line`
- `message`
- `rule`, where `rule.id` is required by all formatters and `rule.severity` is additionally required by severity and JSON output.

**Import Path:** `from saltlint.linter.match import Match`

```python
class Match(object):
    def __init__(self, linenumber, line, filename, rule, message=None): ...
    def __repr__(self): ...
```

`Match` stores `linenumber`, `line`, `filename`, `rule`, and `message`. If `message` is omitted or falsey, it is replaced with `rule.shortdesc`. Its repr is exactly:

```text
[{id}] ({message}) matched {filename}:{linenumber} {line}
```

where fields are read from the match and nested rule object.

### Component: Shared formatter base and color palette

**Import Path:** `from saltlint.formatters.base import BaseFormatter`

```python
class BaseFormatter(object):
    def __init__(self, colored=False): ...
    def process(self, problems): ...
    def format(self, problem): ...
    def get_colors(self, use=True): ...
```

`BaseFormatter.__init__(colored=False)` stores the color flag as `self.colored`. `BaseFormatter.format(problem)` is abstract and raises `NotImplementedError()`.

`BaseFormatter.process(problems)` prints `self.format(problem)` once for each problem, preserving order. Human-readable formatter strings already end with `\n`, and this print call adds its normal newline, so each rendered human-readable record is followed by a blank line when emitted through `process()`.

`get_colors(use=True)` returns a dictionary with this complete key set and ANSI values:

| Key | Value |
| --- | --- |
| `BLACK` | `\033[0;30m` |
| `DARK_GRAY` | `\033[1;30m` |
| `RED` | `\033[0;31m` |
| `LIGHT_RED` | `\033[1;31m` |
| `GREEN` | `\033[0;32m` |
| `LIGHT_GREEN` | `\033[1;32m` |
| `BLUE` | `\033[0;34m` |
| `LIGHT_BLUE` | `\033[1;34m` |
| `MAGENTA` | `\033[0;35m` |
| `LIGHT_MAGENTA` | `\033[1;35m` |
| `CYAN` | `\033[0;36m` |
| `LIGHT_CYAN` | `\033[1;36m` |
| `LIGHT_GRAY` | `\033[0;37m` |
| `WHITE` | `\033[1;37m` |
| `DEFAULT_COLOR` | `\033[00m` |
| `ENDC` | `\033[0m` |

When `use=False`, the same keys are returned but every value is `''`.

### Component: Human-readable formatters

**Import Paths:**
- `from saltlint.formatters.default import Formatter`
- `from saltlint.formatters.severity import SeverityFormatter`
- also re-exported as `saltlint.formatters.Formatter` and `saltlint.formatters.SeverityFormatter`

```python
class Formatter(BaseFormatter):
    def format(self, problem): ...

class SeverityFormatter(BaseFormatter):
    def format(self, problem): ...
```

`Formatter.format(problem)` returns one string ending in a newline. With colors disabled, the exact visible shape is:

```text
[rule_id] message
filename:linenumber
source line
```

With colors enabled, the rule id token `[rule_id]` is wrapped in `RED`/`ENDC`, the message in `LIGHT_RED`/`ENDC`, filename in `BLUE`/`ENDC`, line number in `CYAN`/`ENDC`, and source line in `MAGENTA`/`ENDC`.

`SeverityFormatter.format(problem)` uses the same three-line layout but inserts severity on the first line. With colors disabled, the exact visible shape is:

```text
[rule_id] [severity] message
filename:linenumber
source line
```

With colors enabled, both `[rule_id]` and `[severity]` are wrapped in `RED`/`ENDC`; message, filename, line number, and source line use the same colors as `Formatter`.

### Component: JSON formatter

**Import Path:** `from saltlint.formatters.json import JsonFormatter`; also re-exported as `saltlint.formatters.JsonFormatter`.

```python
class JsonFormatter(BaseFormatter):
    def process(self, problems, *args, **kwargs): ...
    def format(self, problem): ...
```

`JsonFormatter.format(problem)` returns a dictionary for one finding with these exact fields:
- `id`: `problem.rule.id`
- `message`: `problem.message`
- `filename`: `problem.filename`
- `linenumber`: `problem.linenumber`
- `line`: `problem.line`
- `severity`: `problem.rule.severity`

`JsonFormatter.process(problems, *args, **kwargs)` formats every problem in order, then prints `json.dumps(items)` once for the whole list. Empty input emits `[]` followed by the normal `print` newline. JSON output ignores color settings and does not add per-record separators.

## Formatting and naming checks

This ability is the built-in rule set for Salt formatting, filename, whitespace, and YAML numeric-style checks. Each rule is a `saltlint.linter.rule.Rule` subclass loaded through the normal rule collection pipeline; rule metadata is part of the public contract because it drives listings, filtering, default `Match.message` values, and formatter output.

### Component: Shared rule-class contract

All nine classes below use the inherited `Rule(config=None)` constructor; none require custom constructor arguments. Line rules implement `match(file: dict, line: str)`, while path/full-text rules implement `matchtext(file: dict, text: str)`. Line rules return a truthy value for a violation and are wrapped into `Match` objects by the base rule engine. Full-text rules return tuples shaped `(line_number, line_or_section, message)`.

When a rule declares `languages = [LANGUAGE_SLS]`, it is evaluated only for paths whose file type resolves to SLS (`.sls`). Rules with no `languages` value apply to any target path. Inline `# noqa` suppression and comment-line skipping are inherited from `Rule.matchlines(...)` for line-based rules.

### Component: Filename and extension rules

#### Class: `saltlint.rules.FileExtensionRule.FileExtensionRule`

**Import Path**: `from saltlint.rules.FileExtensionRule import FileExtensionRule`

```python
class FileExtensionRule(Rule):
    def __init__(self, config=None): ...
    def matchtext(self, file: dict, text: str) -> list: ...
```

**Metadata**: `id = '205'`; `shortdesc = 'Use ".sls" as a Salt State file extension'`; `description = 'Salt State files should have the ".sls" extension'`; `severity = 'MEDIUM'`; `tags = ['formatting']`; `version_added = 'v0.0.1'`; `languages = []`.

**Behavior**: This rule is purely path-extension based and is not language-gated. Any `file['path']` whose extension is not exactly `.sls`, including an extensionless path, yields one full-text result at line `1`. The reported source line is the first line of `text`, or `''` when the file is empty. A `.sls` path yields `[]`.

#### Class: `saltlint.rules.SLSFileNameRule.SLSFileNameRule`

**Import Path**: `from saltlint.rules.SLSFileNameRule import SLSFileNameRule`

```python
class SLSFileNameRule(Rule):
    def __init__(self, config=None): ...
    def matchtext(self, file: dict, text: str) -> list: ...
```

**Metadata**: `id = '214'`; `shortdesc = 'SLS file with a period in the name (besides the suffix period) can not be referenced'`; `description` is the same string; `severity = 'HIGH'`; `languages = [LANGUAGE_SLS]`; `tags = ['formatting']`; `version_added = 'v0.5.0'`.

**Behavior**: For SLS targets only, the basename of `file['path']` must not contain an extra period before the `.sls` suffix. A basename split on `.` into more than two parts yields one result at line `1`, with the first text line or `''` and `self.shortdesc` as the message. Extensionless files and Jinja files are ignored by language filtering; `name.extra.sls` is rejected, while `name.sls`, `name`, and `name.extra.jinja` are accepted by this rule.

### Component: Line-oriented whitespace and length rules

#### Class: `saltlint.rules.TrailingWhitespaceRule.TrailingWhitespaceRule`

**Import Path**: `from saltlint.rules.TrailingWhitespaceRule import TrailingWhitespaceRule`

```python
class TrailingWhitespaceRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str) -> bool: ...
```

**Metadata**: `id = '201'`; `shortdesc = 'Trailing whitespace'`; `description = 'There should not be any trailing whitespace'`; `severity = 'INFO'`; `tags = ['formatting']`; `version_added = 'v0.0.1'`; `languages = []`.

**Behavior**: Flags a line when, after removing carriage-return characters (`\r`), `rstrip()` would change the line. Windows line endings alone are therefore not a violation, but trailing spaces or other trailing whitespace are.

#### Class: `saltlint.rules.NoTabsRule.NoTabsRule`

**Import Path**: `from saltlint.rules.NoTabsRule import NoTabsRule`

```python
class NoTabsRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str) -> bool: ...
```

**Metadata**: `id = '203'`; `shortdesc = 'Most files should not contain tabs'`; `description = 'Tabs can cause unexpected display issues, use spaces'`; `severity = 'LOW'`; `languages = [LANGUAGE_SLS]`; `tags = ['formatting']`; `version_added = 'v0.0.1'`.

**Behavior**: For SLS targets, returns true for every line containing the tab character `\t`; each offending line produces its own match.

#### Class: `saltlint.rules.NoIrregularSpacesRule.NoIrregularSpacesRule`

**Import Path**: `from saltlint.rules.NoIrregularSpacesRule import NoIrregularSpacesRule`

```python
class NoIrregularSpacesRule(Rule):
    irregular_spaces: list
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str) -> bool: ...
```

**Metadata**: `id = '212'`; `shortdesc = 'Most files should not contain irregular spaces'`; `description = 'Irregular spaces can cause unexpected display issues, use spaces'`; `severity = 'LOW'`; `tags = ['formatting']`; `version_added = 'v0.1.0'`; `languages = []`.

**Public class attribute**: `irregular_spaces` is part of the direct interface and must be iterable with this exact character set, in order: `\u000B`, `\u000C`, `\u00A0`, `\u0085`, `\u1680`, `\u180E`, `\uFEFF`, `\u2000`, `\u2001`, `\u2002`, `\u2003`, `\u2004`, `\u2005`, `\u2006`, `\u2007`, `\u2008`, `\u2009`, `\u200A`, `\u200B`, `\u2028`, `\u2029`, `\u202F`, `\u205F`, `\u3000`.

**Behavior**: Flags a line if any character in `irregular_spaces` appears in it. A normal ASCII space is not a violation.

#### Class: `saltlint.rules.LineTooLongRule.LineTooLongRule`

**Import Path**: `from saltlint.rules.LineTooLongRule import LineTooLongRule`

```python
class LineTooLongRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str) -> bool: ...
```

**Metadata**: `id = '204'`; `shortdesc = 'Lines should be no longer that 160 chars'`; `description = 'Long lines make code harder to read and code review more difficult'`; `severity = 'VERY_LOW'`; `tags = ['formatting']`; `version_added = 'v0.0.1'`; `languages = []`.

**Behavior**: Flags lines with `len(line) > 160`. Length `160` is accepted; length `161` or greater is rejected.

### Component: SLS-only YAML numeric and file-mode style rules

#### Class: `saltlint.rules.FileModeQuotationRule.FileModeQuotationRule`

**Import Path**: `from saltlint.rules.FileModeQuotationRule import FileModeQuotationRule`

```python
class FileModeQuotationRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str): ...
```

**Metadata**: `id = '207'`; `shortdesc = 'File modes should always be encapsulated in quotation marks'`; `description` is the same string; `severity = 'HIGH'`; `languages = [LANGUAGE_SLS]`; `tags = ['formatting']`; `version_added = 'v0.0.3'`.

**Behavior**: For SLS targets, flags list-item YAML arguments named `mode`, `file_mode`, or `dir_mode` when the value immediately after `: ` is an unquoted numeric mode beginning with a 3- or 4-digit sequence, such as `- mode: 0700`, `- file_mode: 0660`, or `- dir_mode: 0775`. Quoted values such as `- mode: '0700'` are accepted by this rule.

#### Class: `saltlint.rules.FileModeLeadingZeroRule.FileModeLeadingZeroRule`

**Import Path**: `from saltlint.rules.FileModeLeadingZeroRule import FileModeLeadingZeroRule`

```python
class FileModeLeadingZeroRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str): ...
```

**Metadata**: `id = '208'`; `shortdesc = 'File modes should always contain a leading zero'`; `description` is the same string; `severity = 'LOW'`; `languages = [LANGUAGE_SLS]`; `tags = ['formatting']`; `version_added = 'v0.0.3'`.

**Behavior**: For SLS targets, flags `mode`, `file_mode`, and `dir_mode` list-item values that are exactly three digits at the start of the mode value, whether quoted or unquoted, when followed by a non-digit or end of line. Thus `- mode: 700`, `- file_mode: '660'`, and `- dir_mode: '775'` are violations; `- mode: '0700'` is accepted.

#### Class: `saltlint.rules.YamlHasOctalValueRule.YamlHasOctalValueRule`

**Import Path**: `from saltlint.rules.YamlHasOctalValueRule import YamlHasOctalValueRule`

```python
class YamlHasOctalValueRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str): ...
```

**Metadata**: `id = '210'`; `shortdesc = "Numbers that start with '0' should always be encapsulated in quotation marks"`; `description` is the same string; `severity = 'HIGH'`; `languages = [LANGUAGE_SLS]`; `tags = ['formatting']`; `version_added = 'v0.0.6'`.

**Behavior**: For SLS targets, flags an unquoted numeric YAML value that starts with `0` and has at least one additional digit, on a simple `key: value` line. The leading-zero number may be followed by end of line, a YAML `#` comment, or a Jinja `{# ... #}` comment. It flags values such as `file_mode: 00`, `dir_mode: 0700`, `file_mode: 00 # COMMENT`, and `dir_mode:0700{# JINJA COMMENT #}`. It does not flag `0`, quoted values like `"0775"`, non-numeric strings such as `000-default`, values with another colon such as MAC addresses, or non-leading-zero values such as `700`.

These direct rule classes are intentionally imported from their individual modules; `saltlint.rules.FileExtensionRule.FileExtensionRule`, `saltlint.rules.FileModeLeadingZeroRule.FileModeLeadingZeroRule`, `saltlint.rules.FileModeQuotationRule.FileModeQuotationRule`, `saltlint.rules.LineTooLongRule.LineTooLongRule`, `saltlint.rules.NoIrregularSpacesRule.NoIrregularSpacesRule`, `saltlint.rules.NoTabsRule.NoTabsRule`, `saltlint.rules.SLSFileNameRule.SLSFileNameRule`, `saltlint.rules.TrailingWhitespaceRule.TrailingWhitespaceRule`, and `saltlint.rules.YamlHasOctalValueRule.YamlHasOctalValueRule` all feed their `shortdesc` into default match messages unless a matching hook supplies a different message.

## Jinja style validation

This ability is the built-in Jinja style rule set: four line-based `Rule` subclasses validate Jinja delimiter spacing and a narrow malformed `pillar.get` / `grains.get` access pattern while interoperating with the standard Salt lint rule engine.

### Component: Shared Jinja rule contract

The canonical imports for these direct rule classes are module-specific; do not rely on package-level `saltlint.rules` re-exports.

- **Import Path**: `from saltlint.rules.JinjaStatementHasSpacesRule import JinjaStatementHasSpacesRule`
- **Import Path**: `from saltlint.rules.JinjaVariableHasSpacesRule import JinjaVariableHasSpacesRule`
- **Import Path**: `from saltlint.rules.JinjaCommentHasSpacesRule import JinjaCommentHasSpacesRule`
- **Import Path**: `from saltlint.rules.JinjaPillarGrainsGetFormatRule import JinjaPillarGrainsGetFormatRule`

All four classes inherit `saltlint.linter.rule.Rule` and do not define their own constructor. They must therefore support both direct zero-argument construction and plugin-style construction with an optional configuration object:

```python
class <JinjaRule>(Rule):
    def __init__(self, config=None): ...  # inherited
    def match(self, file, line): ...      # returns re.Match or None
```

Shared behavior:
- `config` is stored by the inherited constructor as `self.config`.
- `languages = [LANGUAGE_SLS, LANGUAGE_JINJA]`, where the effective file-type strings are `'sls'` for `.sls` files and `'jinja'` for `.jinja`, `.jinja2`, and `.j2` files.
- `match(self, file, line)` is a direct line matcher: it applies the class’s compiled pattern to the raw `line` and returns a truthy regular-expression match object on violation, otherwise `None`/falsey. It does not create `Match` objects itself.
- When run through the shared engine, matching is line-local: each violating line produces one lint match with the original line text, the file path, a 1-based line number, and the default message from the rule’s `shortdesc`.
- Inline suppression is exact rule-id based for the current line, e.g. `# noqa: 206` suppresses `JinjaVariableHasSpacesRule`; multiple ids separated by whitespace are supported.

### Component: Jinja delimiter spacing rules

#### `saltlint.rules.JinjaStatementHasSpacesRule.JinjaStatementHasSpacesRule`

**Signature:**
```python
class JinjaStatementHasSpacesRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file, line): ...
```

Rule `202` requires spaces around Jinja statement bodies such as `{% statement %}`.

**Class metadata:**
- `id = '202'`
- `shortdesc = "Jinja statement should have spaces before and after: '{% statement %}'"`
- `description` is the same string as `shortdesc`
- `severity = 'LOW'`
- `tags = ['formatting', 'jinja']`
- `version_added = 'v0.0.2'`

**Behavior:** Whitespace-control markers `-` and `+` are allowed next to delimiters, but the statement body must still be separated from those markers by spaces. For example, `{%- set example='good' +%}` is accepted, while `{%-set example='bad'+%}` is a violation.

#### `saltlint.rules.JinjaVariableHasSpacesRule.JinjaVariableHasSpacesRule`

**Signature:**
```python
class JinjaVariableHasSpacesRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file, line): ...
```

Rule `206` requires spaces around Jinja variable expressions such as `{{ var_name }}`.

**Class metadata:**
- `id = '206'`
- `shortdesc = "Jinja variables should have spaces before and after: '{{ var_name }}'"`
- `description` is the same string as `shortdesc`
- `severity = 'LOW'`
- `tags = ['formatting', 'jinja']`
- `version_added = 'v0.0.1'`

**Behavior:** `{{- variable +}}` is accepted, while `{{-variable+}}` is a violation. Delimiter-edge digits are treated as missing spacing for this rule: `{{-variable0+}}` and `{{ variable0}}` are violations. A nested literal such as `{{ "{{0}}" }}` is accepted, but missing outer spacing as in `{{ "{{0}}"}}` or `{{"{{0}}" }}` is a violation.

#### `saltlint.rules.JinjaCommentHasSpacesRule.JinjaCommentHasSpacesRule`

**Signature:**
```python
class JinjaCommentHasSpacesRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file, line): ...
```

Rule `209` requires spaces around Jinja comments such as `{# comment #}`.

**Class metadata:**
- `id = '209'`
- `shortdesc = "Jinja comment should have spaces before and after: '{# comment #}'"`
- `description` is the same string as `shortdesc`
- `severity = 'LOW'`
- `tags = ['formatting', 'jinja']`
- `version_added = 'v0.0.5'`

**Behavior:** Whitespace-control markers are supported for comments, but spacing around the comment body remains required. For example, `{#- set example='good' +#}` is accepted, while `{#-set example='bad'+#}` is a violation.

### Component: `pillar.get` / `grains.get` format rule

#### `saltlint.rules.JinjaPillarGrainsGetFormatRule.JinjaPillarGrainsGetFormatRule`

**Signature:**
```python
class JinjaPillarGrainsGetFormatRule(Rule):
    def __init__(self, config=None): ...
    def match(self, file, line): ...
```

Rule `211` flags a narrow malformed Jinja access form: using bracket indexing directly after `.get` inside a `{{ ... }}` expression.

**Class metadata:**
- `id = '211'`
- `shortdesc = 'pillar.get or grains.get should be formatted differently'`
- `description = "pillar.get and grains.get should always be formatted like salt['pillar.get']('item'), grains['item1'] or  pillar.get('item')"`
- `severity = 'HIGH'`
- `tags = ['formatting', 'jinja']`
- `version_added = 'v0.0.10'`

**Behavior:** Only malformed `.get[...]` access is a violation. These forms are accepted: `{{ salt['pillar.get']('item') }}`, `{{ pillar.get('item') }}`, `{{ pillar['item'] }}`, `{{ salt['grains.get']('saltversion') }}`, `{{ grains.get('saltversion') }}`, and `{{ grains['saltversion'] }}`. These forms are violations: `{{ pillar.get['item'] }}` and `{{ grains.get['saltversion'] }}`. A file containing both malformed lines yields two line-based matches.

## Salt deprecation detection

This ability is the built-in Salt deprecation rule set: it includes two special-case checks for deprecated/recommended `cmd` state usage and a family of concrete deprecated-state rules for older Elasticsearch, virt, and docker state names. All of these rules participate in the normal rule-loading and `RulesCollection` execution pipeline and produce standard lint matches.

### Component: special-case `cmd` deprecation/recommendation rules

#### Class: `saltlint.rules.CmdRunQuietRule.CmdRunQuietRule`

**Import Path:** `from saltlint.rules.CmdRunQuietRule import CmdRunQuietRule`

**Signature:**
```python
class CmdRunQuietRule(Rule):
    def __init__(self, config=None): ...
    def matchtext(self, file: dict, text: str) -> list: ...
```

**Constructor:**
Uses the inherited `Rule(config=None)` constructor. It must be instantiable with no arguments and also with an optional configuration object supplied by plugin loading.

**Class metadata:**
- `id = '901'`
- `shortdesc = 'Using the quiet argument with cmd.run is deprecated. Use output_loglevel: quiet'`
- `description = 'Using the quiet argument with cmd.run is deprecated. Use output_loglevel: quiet'`
- `severity = 'HIGH'`
- `languages = [LANGUAGE_SLS]`
- `tags = ['deprecation']`
- `version_added = 'v0.5.0'`

**Behavior:**
- Full-text rule for SLS files only; it detects a `cmd.run:` state block containing a deprecated `- quiet` argument.
- `output_loglevel: quiet` is the accepted replacement form and must not be reported by this rule.
- A reported `- quiet` argument is returned as a tuple `(line_number, matched_line_text, self.shortdesc)` from `matchtext(...)`; if no findings exist, `matchtext(...)` returns `[]`.
- Findings are returned in text order. The line number and line text refer to the matched `- quiet` line, not the `cmd.run:` declaration.
- The matching contract is indentation-sensitive: the `cmd.run:` declaration is a two-space-indented Salt state line, and the deprecated argument is a four-space-indented `- quiet` list item. A `- quiet` item wrapped by surrounding Jinja control lines inside the same state block is still reportable.
- Section-level suppression is honored for this full-text rule: if the matched section contains `# noqa` text that yields rule id `901`, that occurrence is omitted.
- Through inherited `Rule.matchfulltext(...)`, each returned tuple is wrapped into a `Match` with the tuple’s line number, matched line text, file path, this rule object, and explicit message.

#### Class: `saltlint.rules.CmdWaitRecommendRule.CmdWaitRecommendRule`

**Import Path:** `from saltlint.rules.CmdWaitRecommendRule import CmdWaitRecommendRule`

**Signature:**
```python
class CmdWaitRecommendRule(DeprecationRule):
    def __init__(self, config=None): ...
    def match(self, file: dict, line: str): ...
```

**Constructor:**
Uses the inherited optional `config=None` construction and must support both direct no-argument instantiation and plugin-loader instantiation with a config object.

**Class metadata:**
- `id = '213'`
- `shortdesc = 'SaltStack recommends using cmd.run together with onchanges, rather than cmd.wait'`
- `description = 'SaltStack recommends using cmd.run together with onchanges, rather than cmd.wait'`
- `severity = 'LOW'`
- `languages = [LANGUAGE_SLS]`
- `tags = ['formatting']`
- `version_added = 'v0.5.0'`

**Behavior:**
- Line-based rule for SLS files only; it reports a Salt state declaration line that is exactly a two-space-indented `cmd.wait:` entry, allowing trailing whitespace.
- A `cmd.run` state using `onchanges` is the accepted pattern and is not reported by this rule.
- `match(file, line)` returns the regex/search result for a matching line and a falsey value otherwise; it does not return `Match` objects directly.
- Through inherited `Rule.matchlines(...)`, a truthy result is converted to one `Match` using the current source line and the default message `shortdesc`; falsey results produce no finding.
- It is intentionally an exception to the usual deprecation-rule defaults: although it subclasses `DeprecationRule`, its effective severity is `LOW` and its effective tag is `['formatting']`, not `HIGH` / `['deprecation']`.
- Standard line-rule behavior applies, including skipping comment-only lines and honoring per-line `# noqa` suppression before matching.

### Component: shared deprecated-state rule behavior

Simple deprecated-state checks are implemented as concrete subclasses of the shared `DeprecationRule` pattern and are loaded from the default built-in rules directory like other bundled rules. These subclasses define a rule id, a deprecated Salt state token, and the Salt version where it became deprecated; the base behavior supplies the rest.

For these state-name deprecation rules:
- default `severity` is `HIGH`;
- default `languages` is SLS-only;
- default `tags` is `['deprecation']`;
- `shortdesc` and `description` are both exactly `State '<state>' is deprecated since SaltStack version '<deprecated_since>'`;
- the line matcher reports only exact deprecated state declaration tokens that begin with two spaces and are followed immediately by `:` or end-of-line.

That final boundary is important: a deprecated token used as only a prefix of a longer state name is not a match. For example, the `docker.absent` rule reports `  docker.absent:` and `  docker.absent`, but not `  docker_container.absent:`.

### Component: concrete built-in deprecated-state inventory

The default built-in rule set includes the following concrete deprecated-state classes. Each one follows the shared deprecated-state behavior above and sets `version_added = 'v0.5.0'`.

| Class | Rule id | Deprecated state | Deprecated since |
| --- | --- | --- | --- |
| `StateDeprecationElasticsearchIndexRule` | `902` | `elasticsearch_index.absent` | `2017.7.0` |
| `StateDeprecationVirtRevertedRule` | `903` | `virt.reverted` | `2016.3.0` |
| `StateDeprecationVirtSavedRule` | `904` | `virt.saved` | `2016.3.0` |
| `StateDeprecationVirtUnpoweredRule` | `905` | `virt.unpowered` | `2016.3.0` |
| `StateDeprecationDockerAbsent` | `906` | `docker.absent` | `2017.7.0` |
| `StateDeprecationDockerImageAbsent` | `907` | `docker.image_absent` | `2017.7.0` |
| `StateDeprecationDockerImagePresent` | `908` | `docker.image_present` | `2017.7.0` |
| `StateDeprecationDockerModWatch` | `909` | `docker.mod_watch` | `2017.7.0` |
| `StateDeprecationDockerNetworkAbsent` | `910` | `docker.network_absent` | `2017.7.0` |
| `StateDeprecationDockerNetworkPresent` | `911` | `docker.network_present` | `2017.7.0` |
| `StateDeprecationDockerRunning` | `912` | `docker.running` | `2017.7.0` |
| `StateDeprecationDockerStopped` | `913` | `docker.stopped` | `2017.7.0` |
| `StateDeprecationDockerVolumeAbsent` | `914` | `docker.volume_absent` | `2017.7.0` |
| `StateDeprecationDockerVolumePresent` | `915` | `docker.volume_present` | `2017.7.0` |

Together, `saltlint.rules.CmdRunQuietRule.CmdRunQuietRule`, `saltlint.rules.CmdWaitRecommendRule.CmdWaitRecommendRule`, and the concrete deprecated-state classes above define the repository’s Salt deprecation detection behavior. The special-case `cmd.run` rule handles its own full-text section suppression, while the line-based `cmd.wait` and deprecated-state rules rely on the standard inherited line-rule matching, language filtering, and inline suppression semantics.

## Custom rule authoring surface

Custom rules are ordinary Python rule objects that subclass the shared base, declare metadata, and implement either a line hook or a full-text hook. The same objects are loaded from rule directories, filtered by the collection layer, converted into standard matches, and formatted by the normal output pipeline.

### Component: Base rule contract

**Import Path:** `from saltlint.linter.rule import Rule`

#### Class: `saltlint.linter.rule.Rule`

**Signature:**
```python
class Rule(object):
    id = None
    shortdesc = None
    description = None
    languages = []
    match = None
    matchtext = None

    def __init__(self, config=None): ...
    def __repr__(self): ...
    def verbose(self): ...
    @staticmethod
    def unjinja(text): ...
    def is_valid_language(self, file): ...
    def matchlines(self, file, text): ...
    def matchfulltext(self, file, text): ...
```

`Rule` is intentionally minimal. `__init__(config=None)` stores only `self.config = config`; it does not fill in missing metadata or validate hooks.

**Effective metadata requirements for compatible custom rules:**
- `id`: string rule id used for skip lists, tag filtering, listings, and display.
- `shortdesc`: short message used by `__repr__`, default `Match` messages, and listings.
- `description`: longer listing text used by `verbose()`.
- `tags`: list of strings used by `RulesCollection.run(...)`, tag listing, tag selection, and skip filtering. The base class does not define a default `tags` attribute, so custom rules should provide it.
- `severity`: string consumed by severity and JSON formatters. The base class does not define a default.
- `languages`: optional list of accepted file-type constants; an empty list means the rule applies to all file types.

`__repr__()` returns exactly `self.id + ': ' + self.shortdesc`. `verbose()` returns exactly `self.id + ': ' + self.shortdesc + '\n ' + self.description`. These methods concatenate metadata directly; missing or non-string values are not normalized by the base class.

`unjinja(text)` is a narrow helper: it substitutes simple `{{...}}` variable spans with the literal string `JINJA_VAR`. It does not process Jinja statements, comments, or nested brace syntax.

`is_valid_language(file)` determines the language from `file['path']` via the repository file-type helper. It ignores any precomputed `file['type']` value. It returns `True` when `self.languages` is empty or when the path-derived file type is contained in `self.languages`; otherwise it returns `False`.

### Component: Line-based rule hooks

A line-based custom rule implements `match(self, file, line)`. The base class executes it through:

```python
def matchlines(self, file, text) -> list: ...
```

**Behavior:**
- Returns `[]` if `self.match` is falsy or `is_valid_language(file)` is false.
- Iterates over `text.split('\n')` and reports 1-based line numbers.
- Skips lines whose `line.lstrip().startswith('#')` is true.
- Parses inline `# noqa` tokens for each line; if the current `self.id` appears in that token list, that line is skipped.
- Calls `self.match(file, line)` with the original line text preserved, including indentation and any trailing inline comments.
- A falsey hook result emits no finding.
- A string hook result is used as the match message.
- Any other truthy hook result emits a finding whose message defaults later to `rule.shortdesc` through the standard `Match` object.
- Each finding is returned as a `Match` carrying `(linenumber, line, file['path'], self, message)` semantics.

### Component: Full-text rule hooks

A full-text custom rule implements `matchtext(self, file, text)`. The base class executes it through:

```python
def matchfulltext(self, file, text) -> list: ...
```

**Behavior:**
- Returns `[]` if `self.matchtext` is falsy or `is_valid_language(file)` is false.
- Calls `self.matchtext(file, text)` once for the whole file.
- Expects the hook to return an iterable of 3-tuples: `(line_number, section_text, message)`.
- Wraps each tuple as a standard `Match` using `file['path']` and the current rule object.
- Passes the tuple’s `message` value through unchanged; if that value is `None`, the `Match` object supplies `rule.shortdesc`.
- Performs no built-in comment skipping and no generic `# noqa` suppression for full-text matches. A full-text rule that wants section-level suppression must implement that behavior inside its own `matchtext` hook.

`RulesCollection.run(...)` calls both `rule.matchlines(...)` and then `rule.matchfulltext(...)` for every active rule, so a rule may define either hook or both.

### Component: Deprecation-style rule specialization

`DeprecationRule` is the repository’s convenience subclass for simple deprecated Salt state-name checks. It inherits from `saltlint.linter.rule.Rule` and provides these defaults:
- `severity = 'HIGH'`
- `languages = [LANGUAGE_SLS]`
- `tags = ['deprecation']`

A subclass supplies at least `id`, `state`, and `deprecated_since`. `shortdesc` and `description` are generated as:

`State '<state>' is deprecated since SaltStack version '<deprecated_since>'`

Its generated matcher recognizes a Salt state declaration line with exactly two leading whitespace characters, the exact deprecated state name, and then either `:` or end-of-line. Dots in `state` are treated literally, so a deprecated state name does not match longer names that merely share the same prefix. The `match(self, file, line)` hook returns the regex search result and therefore participates as a normal line-based rule.

### Component: Plugin compatibility boundary

Custom rule directories are loaded by the standard plugin-loading pipeline. Each candidate Python file whose name starts with a letter must expose a top-level class or callable whose name exactly matches the module filename without `.py`, and that object must accept the active `config` as its single constructor argument. For example, `MyRule.py` must expose `MyRule(config)`.

The loader does not convert import, same-named attribute lookup, or constructor failures into a custom rule-authoring error type in this layer; such failures propagate to the caller. Successfully constructed rule instances are used directly by the collection layer, which filters on `set(rule.tags) | {rule.id}` and later relies on `rule.severity` for severity-aware and JSON output.

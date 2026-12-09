Implement the Python repository from scratch in `/workspace/python-license-check` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`python-license-check` is a command-line compliance tool for auditing the licenses of Python dependencies in a project. Its primary interface is the `liccheck` CLI, which reads a dependency input, inspects the distributions installed in the current Python environment, and reports whether each package is allowed under a project-defined license policy.

The repository is built around a straightforward audit workflow: load policy rules, resolve the packages to examine, extract license metadata from installed distributions, classify each package as compliant, unauthorized, or unknown, and return a failing exit code when the policy is violated. Policies can be defined either in a traditional `liccheck.ini` file or in `pyproject.toml`, including allowlisted packages with version constraints, exact or regex-based license matching, and the three supported compliance modes: Standard, Cautious, and Paranoid.

Major workflows include:
- **Policy-driven license checks** against `requirements.txt` inputs or dependencies declared in `pyproject.toml`.
- **Dependency resolution** for either the full installed dependency graph or only the directly requested packages via `--no-deps`.
- **Installed metadata inspection** to derive license information from package metadata fields and license classifiers.
- **Result reporting** that groups compliant, unauthorized, and unknown packages, can write a flat report file, and traces dependency paths for problematic packages.

In practice, users interact with this repository mainly by running `liccheck` in the same virtual environment as the packages being audited, making it suitable for local validation, CI checks, and pre-commit enforcement.

## CLI-driven license audits

This ability is the top-level `liccheck` command workflow: it parses command-line options, combines them with supported `[tool.liccheck]` configuration, loads the effective policy, chooses the dependency input, runs the audit, and returns or exits with the audit result.

### Component: public CLI entrypoints

The installed console script entry point is `liccheck=liccheck.command_line:main`. Running `python -m liccheck` invokes the same command behavior: it parses `sys.argv[1:]`, runs the audit workflow, and exits the process with the returned audit status.

### Component: CLI argument parsing

**Import Path**: `from liccheck.command_line import parse_args`

#### Function: `liccheck.command_line.parse_args`

**Signature:**
```python
def parse_args(args: Sequence[str]) -> argparse.Namespace: ...
```

**Parameters:**
- `args`: a sequence of command-line tokens, normally excluding the executable name.

**Returns:**
An `argparse.Namespace` containing exactly the current CLI-facing fields below:

| Field | Options | Default | Behavior |
|---|---|---:|---|
| `strategy_ini_file` | `-s`, `--sfile` | `"./liccheck.ini"` | Path to the INI strategy file. Help text: `strategy ini file`. |
| `level` | `-l`, `--level` | `Level.STANDARD` | Converted with `Level.starting`; valid choices are the `Level` enum values `STANDARD`, `CAUTIOUS`, and `PARANOID`. |
| `requirement_txt_file` | `-r`, `--rfile` | `"./requirements.txt"` | Path to the requirements file. Declared with `nargs="?"`; if the option is present without a value, the field is `None`. Help text: `path/to/requirement.txt file`. |
| `reporting_txt_file` | `-R`, `--reporting` | `None` | Optional reporting output path. Declared with `nargs="?"`; because no `const` is configured, using the option without a value also produces `None`. Help text: `path/to/reporting.txt file`. |
| `no_deps` | `--no-deps` | `False` | Boolean flag; when present it is `True`. Help text: `don't check dependencies`. |

The parser description is exactly `Check license of packages and their dependencies.` and it uses raw-text formatting so the multi-line `--level` help is preserved. The level help text describes:
- `Standard - At least one authorized license (default);`
- `Cautious - Per standard but no unauthorized licenses;`
- `Paranoid - All licenses must by authorized.`

`Level.starting` performs case-insensitive prefix matching against enum member names and returns the first member whose name starts with the supplied value after uppercasing; for example, `cautious` maps to `Level.CAUTIOUS`. If no level matches, it raises `ValueError("No level starting with {!r}".format(value))`, which `argparse` converts into its normal parse failure path (`SystemExit` with status code `2`).

No command-line flags are exposed for `dependencies`, `optional_dependencies`, or `as_regex`. Those are pyproject/runtime configuration keys only and must not appear as additional fields returned by `parse_args`.

### Component: top-level audit lifecycle

After parsing, the runtime workflow builds an internal configuration mapping from the five parsed fields and seeds these additional defaults:
- `dependencies = False`
- `optional_dependencies = []`
- `as_regex = False`

If a valid `[tool.liccheck]` table exists in `pyproject.toml`, its values replace the parsed/default values for these keys: `strategy_ini_file`, `requirement_txt_file`, `level`, `reporting_txt_file`, `no_deps`, `dependencies`, `optional_dependencies`, and `as_regex`. This means pyproject configuration has precedence over CLI/default values for the audit run. The configured `level` value is converted through the same `Level.starting` behavior used by `--level`.

Policy loading is pyproject-first. The workflow tries to load the strategy from `[tool.liccheck]`; fallback to the INI strategy file happens only when `NoValidConfigurationInPyprojectToml` is raised. That exception is the sentinel for “no usable pyproject license configuration”. If no usable pyproject configuration exists and the selected strategy file is not an existing file, the command prints exactly:

```text
Need to either configure pyproject.toml or provide an existing strategy file
```

and exits with status code `1`.

If the merged configuration has `dependencies is True` or a non-empty `optional_dependencies`, the workflow generates a temporary requirements file from `pyproject.toml` and replaces `requirement_txt_file` with that generated path for the audit. The temporary directory containing the generated requirements file is removed in a `finally` cleanup block whenever generation was used, regardless of whether processing succeeds, fails, or raises.

The audit processing stage receives the merged values in this order and meaning:
1. `requirement_txt_file`
2. loaded `strategy`
3. `level`
4. `reporting_txt_file`
5. `no_deps`
6. `as_regex`

The command returns the processing stage’s integer result; the executable entrypoints pass that value to `sys.exit`.

### Component: user-visible success output

For a fully authorized run with three resolved packages and dependency expansion enabled, stdout is exactly shaped as:

```text
gathering licenses...
3 packages and dependencies.
check authorized packages...
3 packages.
```

With `--no-deps`/`no_deps=True`, the package-count line omits ` and dependencies`:

```text
gathering licenses...
3 packages.
check authorized packages...
3 packages.
```

When there are no unauthorized or unknown packages, the `check unauthorized packages...` and `check unknown packages...` sections are not printed. Reporting details, failure grouping, dependency-path output, and report-file contents are handled by the audit reporting components used after this CLI orchestration step.

## Policy configuration loading

This ability loads the license policy used by the audit pipeline. Policy may be read from the current directory's `pyproject.toml` `[tool.liccheck]` table or from a legacy INI strategy file, then represented as a `liccheck.command_line.Strategy` containing license allow/deny lists and package-specific allow rules.

### Component: Public policy model and configuration exception

#### Class: `liccheck.command_line.Strategy`

**Import Path**: `from liccheck.command_line import Strategy`

**Signature:**
```python
class Strategy:
    def __init__(self, authorized_licenses, unauthorized_licenses, authorized_packages): ...
    @classmethod
    def from_config(cls, strategy_file): ...
    @classmethod
    def from_pyproject_toml(cls): ...
```

`Strategy` is the in-memory policy container consumed by package classification. Construction creates these public attributes:

- `AUTHORIZED_LICENSES`: the exact `authorized_licenses` object supplied to the constructor.
- `UNAUTHORIZED_LICENSES`: the exact `unauthorized_licenses` object supplied to the constructor.
- `AUTHORIZED_PACKAGES`: the exact `authorized_packages` object supplied to the constructor.
- `AUTHORIZED_REGEX` and `UNAUTHORIZED_REGEX`: compiled regular-expression matchers derived from the supplied license lists for regex-based compliance checks. Empty license lists produce matchers that never match; non-empty lists are treated as regex fragments, not escaped literal strings.

The constructor itself does **not** lowercase, validate, or coerce the three inputs. Lowercasing of license entries is performed by the file-backed loaders described below. Invalid regular-expression fragments may therefore fail during construction with the normal regex compilation error.

#### Exception: `liccheck.command_line.NoValidConfigurationInPyprojectToml`

**Import Path**: `from liccheck.command_line import NoValidConfigurationInPyprojectToml`

This exception signals that `./pyproject.toml` cannot provide a usable `[tool.liccheck]` configuration. It subclasses `BaseException`, not `Exception`, which is part of the compatibility contract for callers that catch it explicitly.

### Component: INI strategy loading

#### Classmethod: `liccheck.command_line.Strategy.from_config`

**Signature:**
```python
def from_config(cls, strategy_file): ...
```

**Parameters:**
- `strategy_file`: path passed to the INI parser.

**Returns:**
- A `liccheck.command_line.Strategy` instance.

**Behavior:**
- Reads policy from an INI file with a `[Licenses]` section.
- Reads license options named exactly `authorized_licenses` and `unauthorized_licenses`.
- If the `[Licenses]` section exists but either license option is absent, the corresponding list is `[]`.
- Present license option values are lowercased, split on newline boundaries, and empty split items are discarded before constructing the `Strategy`.
- Reads package allowlisting from `[Authorized Packages]` when that section exists, producing a mapping of package name to version specifier string.
- Package option names from `[Authorized Packages]` preserve their original case instead of being normalized to lowercase.
- If `[Authorized Packages]` is absent, `AUTHORIZED_PACKAGES` is `{}`.
- A missing `[Licenses]` section is not part of the tolerant path for absent license options; normal configuration-parser errors may propagate.

### Component: Raw `pyproject.toml` access

#### Function: `liccheck.command_line.from_pyproject_toml`

**Import Path**: `from liccheck.command_line import from_pyproject_toml`

**Signature:**
```python
def from_pyproject_toml(): ...
```

**Returns:**
- The raw mapping stored at `[tool.liccheck]` in the literal file `pyproject.toml` in the process current working directory.

**Raises:**
- `liccheck.command_line.NoValidConfigurationInPyprojectToml` when `pyproject.toml` is missing from the current working directory.
- `liccheck.command_line.NoValidConfigurationInPyprojectToml` when the TOML data lacks either the `tool` table or the nested `liccheck` table.

**Notes (Logic & Behavior):**
- The function accepts no path argument and does not search parent directories.
- It returns the `[tool.liccheck]` table unchanged: keys and values are not normalized, filtered, validated, or copied into a `Strategy` by this function.
- Only missing-file and missing-key situations are converted to `NoValidConfigurationInPyprojectToml`; TOML syntax/load failures and other unexpected errors are allowed to propagate normally.
- The returned raw table is shared by multiple consumers, including policy loading and CLI/config merging, so it may contain non-policy keys such as dependency-generation or reporting options.

### Component: `pyproject.toml` strategy loading

#### Classmethod: `liccheck.command_line.Strategy.from_pyproject_toml`

**Signature:**
```python
def from_pyproject_toml(cls): ...
```

**Returns:**
- A `liccheck.command_line.Strategy` instance built from the current working directory's `[tool.liccheck]` table.

**Raises:**
- `liccheck.command_line.NoValidConfigurationInPyprojectToml` under the same missing-file or missing-table conditions as `liccheck.command_line.from_pyproject_toml`.

**Behavior:**
- Accepts no path argument; it always reads `./pyproject.toml` through `liccheck.command_line.from_pyproject_toml`.
- Reads `authorized_licenses` and `unauthorized_licenses` from the raw table, defaulting each to `[]` when absent.
- Converts every element from those two license lists with `str(value).lower()` before storing it in the resulting `Strategy`.
- Reads `authorized_packages` with a default of `{}` when absent, but otherwise passes the raw value through unchanged. A nested TOML table such as `[tool.liccheck.authorized_packages]` is supported, but the loader does not require or coerce that shape.
- Unrelated TOML sections, including Poetry metadata, do not affect policy construction except insofar as `[tool.liccheck]` itself is present.

### Component: Effective policy source selection

#### Function: `liccheck.command_line.read_strategy`

**Import Path**: `from liccheck.command_line import read_strategy`

**Signature:**
```python
def read_strategy(strategy_file=None): ...
```

**Parameters:**
- `strategy_file`: optional path to a legacy INI strategy file used only when no usable `pyproject.toml` policy exists.

**Returns:**
- A `liccheck.command_line.Strategy` loaded from `pyproject.toml` when available; otherwise a `Strategy` loaded from the provided INI file.

**Raises / exits:**
- Falls back to the INI file only when `liccheck.command_line.Strategy.from_pyproject_toml()` raises `NoValidConfigurationInPyprojectToml`.
- If that fallback is needed and `strategy_file` is not an existing file, prints exactly:
  ```text
  Need to either configure pyproject.toml or provide an existing strategy file
  ```
  then exits via `sys.exit(1)`.
- Exceptions from `Strategy.from_pyproject_toml()` other than `NoValidConfigurationInPyprojectToml` are not converted into INI fallback behavior.

**Source precedence:**
1. Try `liccheck.command_line.Strategy.from_pyproject_toml()`.
2. If and only if it reports no valid pyproject configuration, require an existing `strategy_file` and call `liccheck.command_line.Strategy.from_config(strategy_file=strategy_file)`.

This precedence means a valid `[tool.liccheck]` policy in the current working directory overrides the supplied INI path for policy loading.

## Compliance level evaluation

This ability is the policy decision layer of `liccheck`: it classifies a single package record against a loaded strategy as compliant, unauthorized, or unknown under Standard, Cautious, or Paranoid evaluation.

### Component: Compliance modes and result values

**Import Path:** `from liccheck.command_line import Level`

#### Enum: `liccheck.command_line.Level`

**Signature:**
```python
class Level(enum.Enum):
    STANDARD = "STANDARD"
    CAUTIOUS = "CAUTIOUS"
    PARANOID = "PARANOID"

    @classmethod
    def starting(cls, value): ...
    def __str__(self): ...
```

`liccheck.command_line.Level` defines the three compliance modes accepted by package classification and by the CLI level parser.

**Members:**
- `Level.STANDARD`
- `Level.CAUTIOUS`
- `Level.PARANOID`

**Methods:**
- `Level.starting(value)`: performs case-insensitive prefix matching against member names by comparing each `member.name` with `value.upper()`. It returns the first matching member and raises `ValueError("No level starting with {!r}".format(value))` when there is no match.
- `str(level)`: returns `level.name`, producing `"STANDARD"`, `"CAUTIOUS"`, or `"PARANOID"`.

#### Minimal return enum: `Reason`

`check_package(...)` returns members of `liccheck.command_line.Reason`. This enum must be available from `from liccheck.command_line import Reason` and has exactly these members with string values matching their names:
- `Reason.OK = "OK"`
- `Reason.UNAUTHORIZED = "UNAUTHORIZED"`
- `Reason.UNKNOWN = "UNKNOWN"`

Callers compare these enum members by identity and reporting uses their `.value` strings.

### Component: Package policy classification

**Import Path:** `from liccheck.command_line import check_package`

#### Function: `liccheck.command_line.check_package`

**Signature:**
```python
def check_package(strategy, pkg, level=Level.STANDARD, as_regex=False): ...
```

**Parameters:**
- `strategy`: any object with the attributes used for policy checks:
  - `AUTHORIZED_LICENSES`
  - `UNAUTHORIZED_LICENSES`
  - `AUTHORIZED_PACKAGES`
  - `AUTHORIZED_REGEX`
  - `UNAUTHORIZED_REGEX`
- `pkg`: a dict-like package record. The function directly indexes `pkg["name"]`, `pkg["version"]`, and `pkg["licenses"]`; missing keys are not specially handled.
- `level`: a `liccheck.command_line.Level`; default is `Level.STANDARD`.
- `as_regex`: when `False`, license matching is exact membership in the strategy license lists. When `True`, a license matches when `search()` succeeds on the corresponding compiled strategy regex. Default is `False`.

**Returns:**
- `Reason.OK` for a compliant package.
- `Reason.UNAUTHORIZED` for a non-compliant package where at least one normalized license alternative matches the unauthorized policy.
- `Reason.UNKNOWN` for a non-compliant package with no unauthorized match.

**Classification contract:**
1. Package allowlisting has precedence over license evaluation. The package name check is an exact, case-sensitive key lookup: `pkg["name"]` must be present in `strategy.AUTHORIZED_PACKAGES`; `check_package` does not normalize the package name.
2. If the package is allowlisted, the configured allowlist value is interpreted as a `semantic_version` spec and matched against a coerced package version. Exceptions raised while parsing the spec or coercing/matching `pkg["version"]` are not caught and abort classification before license checks. Do not treat an empty allowlist string as a parsing bypass; any behavior for an empty string depends on the underlying `semantic_version` parsing result before the Standard-level empty-string fallback can matter.
3. Before license policy checks, each entry in `pkg["licenses"]` is split on the exact delimiter `' OR '` and every resulting alternative is lowercased. Lowercase words such as `' or '` inside a license name are not split. Alternatives are preserved for evaluation rather than deduplicated.
4. Exact mode compares each normalized alternative directly against `strategy.AUTHORIZED_LICENSES` and `strategy.UNAUTHORIZED_LICENSES`. Regex mode uses `strategy.AUTHORIZED_REGEX.search(alternative)` and `strategy.UNAUTHORIZED_REGEX.search(alternative)`.
5. Level rules apply to the normalized alternatives:
   - `Level.STANDARD`: at least one authorized alternative makes the package `Reason.OK`, even if another alternative is unauthorized.
   - `Level.CAUTIOUS`: at least one authorized alternative is required, and any unauthorized alternative prevents `Reason.OK`.
   - `Level.PARANOID`: at least one authorized alternative is required, and every normalized alternative must be authorized for `Reason.OK`.
6. If the normalized license list is empty, the result is `Reason.UNKNOWN` unless the package was accepted by allowlisting first.
7. If the package is not `Reason.OK`, any unauthorized match yields `Reason.UNAUTHORIZED`; otherwise the fallback result is `Reason.UNKNOWN`.

**Error behavior:**
`check_package` defines no custom exceptions. It lets normal mapping errors, missing strategy attributes, and `semantic_version` errors propagate.

## Requirements parsing and dependency resolution

This ability converts requirement-file input into installed `pkg_resources` distributions for the audit pipeline. Requirement entries are parsed with pip-compatible semantics, inactive or unsupported entries are filtered before resolution, and the audit can resolve either the full dependency closure or only the directly requested packages.

### Component: dependency-aware resolver

#### Function: `liccheck.requirements.resolve`

**Import Path**: `from liccheck.requirements import resolve`

**Signature:**
```python
def resolve(requirements: "Iterable[pkg_resources.Requirement]") -> "Iterator[pkg_resources.Distribution]": ...
```

**Parameters:**
- `requirements`: an iterable of `pkg_resources.Requirement` objects, normally produced from accepted requirement-file entries.

**Yields:**
- Installed `pkg_resources.Distribution` objects from the current Python environment, including transitive dependencies.

**Raises:**
- No repository-specific exception is introduced. Resolution errors from `pkg_resources.working_set.resolve(...)`, such as missing or conflicting installed distributions, may propagate.

**Notes (Logic & Behavior):**
- `liccheck.requirements.resolve` resolves against `pkg_resources.working_set`; it does not install packages, download metadata, or inspect a separate environment.
- The yielded order is the order provided by `pkg_resources.working_set.resolve(requirements)`.
- This is the default resolver used by package inspection when dependency expansion is enabled.

### Component: direct-requirement-only resolution

`liccheck.requirements.resolve_without_deps` is the companion resolver used for no-dependencies mode. It is part of the requirements module, but within this ability it is primarily a supporting pipeline function rather than a separately tested import contract.

**Behavior contract:**
- It performs one installed-distribution lookup for each input `pkg_resources.Requirement`, in the same iteration order as the input requirements.
- It does not expand transitive dependencies.
- For each requirement, it yields the raw best-match result from the current working set environment. If no installed distribution matches a requirement, that yielded value is `None`; it is not skipped and no custom error is raised by this resolver itself.
- Downstream callers that consume this mode should therefore expect either a `pkg_resources.Distribution`-like object or `None` for each direct requirement. The existing audit pipeline assumes successful matches when transforming resolver output into package metadata.

### Component: requirement-entry parsing and filtering

Requirement-file parsing is a supporting step that feeds both resolvers. Accepted entries are converted to `pkg_resources.Requirement` objects before being passed to `liccheck.requirements.resolve` or `liccheck.requirements.resolve_without_deps`.

Observable parsing rules:
- Environment markers are evaluated immediately against the current interpreter environment. A requirement whose marker evaluates false is omitted before resolution; its marker is not preserved for later resolver handling.
- Editable requirements are skipped rather than resolved.
- Accepted non-editable entries are converted from the parsed requirement specifier into `pkg_resources.Requirement` instances.
- Marker-gated files can legitimately produce an empty requirements list for the current interpreter.

### Component: interaction with package inspection

The installed-package extraction step calls the parser first, then selects the resolver according to the dependency mode: full closure uses `liccheck.requirements.resolve`, while no-dependencies mode uses `liccheck.requirements.resolve_without_deps`. Resolver outputs are consumed as installed distribution objects exposing at least `project_name`, `version`, `location`, and `requires()`; later extraction is responsible for license metadata, duplicate removal, sorting, and reporting.

The practical boundary for this ability is therefore current-environment resolution: the requirements file identifies packages, but the resolvers only return distributions already available to `pkg_resources` in the Python environment where `liccheck` is running.

## Installed package license extraction

This ability converts requirements-file input into package metadata records for already-installed distributions in the current Python environment, including dependency names and license strings extracted from installed package metadata.

### Component: Public package metadata extractor

**Import Path**: `from liccheck.command_line import get_packages_info`

#### Function: `liccheck.command_line.get_packages_info`

**Signature:**
```python
def get_packages_info(requirement_file, no_deps=False): ...
```

**Parameters:**
- `requirement_file`: path to the requirements file to parse.
- `no_deps` (`bool`, default `False`): when false, resolved package records include transitive dependencies; when true, only direct requirement matches are returned.

**Returns:**
- `list[dict]`: package dictionaries sorted by `item["name"].lower()`. The sort key is only the lowercase package name; no secondary sort key is applied.
- Each dictionary has exactly these keys:
  - `name`: package project name from the installed distribution, normally a `str`.
  - `version`: installed distribution version, normally a `str`.
  - `location`: installed distribution location, normally a `str`.
  - `dependencies`: `list[str]` of dependency project names from the distribution’s declared requirements. This list may be empty.
  - `licenses`: `list[str]` of detected license values after the normalization described below. This list may be empty.

**Raises / error behavior:**
- `get_packages_info` does not define custom exceptions and does not suppress errors. Exceptions from requirements parsing, installed-distribution resolution, distribution metadata access, or dependency inspection propagate to the caller.

**Notes (Logic & Behavior):**
- Requirements are parsed first, using the repository’s requirement parser semantics: inactive environment-marker entries and editable requirements are excluded before distribution resolution.
- Resolver selection is controlled only by `no_deps`: false selects dependency-aware resolution, true selects direct-resolution without transitive dependencies.
- Each resolved installed distribution is transformed into the dictionary schema above before de-duplication.
- Duplicate removal happens before final sorting. The function keeps the first occurrence of each full package dictionary and drops later dictionaries that compare equal by normal Python dictionary equality. It does not deduplicate only by package name or by `(name, version)`.
- The returned package list is the schema consumed by policy classification, reporting, and dependency-path tracing; in particular, downstream code expects `dependencies` to contain package-name strings and `licenses` to contain zero or more strings exactly as returned here.

### Component: License extraction and normalization contract

`liccheck.command_line.get_packages_info` derives `licenses` from the installed distribution’s package metadata. The extraction is an exclusive fallback chain, not a merge of all possible metadata sources:

1. If package metadata is available and contains a direct `License: <value>` or `License-Expression: <value>` field, the first matching direct field is used as a one-element license list, as long as `<value>` is not exactly the string `"UNKNOWN"`.
2. If no usable direct value exists, including the special case `License: UNKNOWN`, classifier-based extraction is attempted.
3. If neither source yields a usable value, `licenses` is `[]`.

**Direct metadata behavior:**
- A direct `License-Expression: MIT` value yields `licenses == ["MIT"]` after normalization.
- A direct metadata value is not combined with classifier licenses; a non-`"UNKNOWN"` direct value takes precedence.
- The `"UNKNOWN"` fallback check is exact and case-sensitive.

**Classifier fallback behavior:**
- Classifier lines beginning with `Classifier: License` may provide licenses when they include a final classifier tail, for example `Classifier: License :: OSI Approved :: MIT License`.
- The captured classifier tail is used as the license value; classifier entries with no final tail are ignored.
- Multiple classifier-derived values may be collected before normalization and de-duplication.

**Normalization:**
- A trailing Windows carriage return (`"\r"`) is stripped from each detected license value.
- A trailing case-insensitive suffix of exactly `" license"` is stripped; for example, `"MIT License"` becomes `"MIT"`.
- Other content and casing are preserved. License values are not lowercased by `get_packages_info`.
- License values are de-duplicated with set-like semantics during normalization. Therefore, when more than one distinct license remains, the order of `licenses` is not guaranteed and should not be treated as metadata order or sorted order.

### Component: Installed-environment boundary

This ability operates only on distributions already installed in the Python environment where `liccheck` runs. It does not download packages or inspect remote package indexes. Requirement parsing and resolution determine which installed distributions are inspected, while `liccheck.command_line.get_packages_info` provides the normalized package-record bridge used by the rest of the audit pipeline.

## Pyproject dependency input generation

This ability lets an audit run use dependency declarations from the current directory's `pyproject.toml` as its requirements input, instead of relying on a separately maintained `requirements.txt` file.

### Component: audit-run activation and configuration precedence

Pyproject-derived input is activated through the `run(...)` workflow after command-line/default options have been merged with `[tool.liccheck]` configuration. The supporting `merge_args` helper merges the full liccheck configuration set, not only dependency-input fields; for this ability the relevant `[tool.liccheck]` keys are:

- `dependencies`: enables base dependency collection only when the merged value is exactly the boolean `True` at the `run(...)` trigger point.
- `optional_dependencies`: a list of optional dependency group names to include. A non-empty value triggers pyproject input generation even when `dependencies` is not `True`.
- `requirement_txt_file`: used only when pyproject input generation is not triggered. If generation is triggered, this configured requirements path is ignored for that run and replaced with the generated temporary file.

The configuration loading rules for `[tool.liccheck]` itself are owned by the policy-configuration layer via `from_pyproject_toml`; this ability only depends on the merged values described above.

When generation is used, `run(...)` creates a temporary requirements file, passes that file to the normal audit processor, and removes the file's parent temporary directory in a cleanup block. Cleanup occurs once generation has happened, regardless of whether downstream processing succeeds or raises an exception.

### Component: dependency sources read from `pyproject.toml`

The supporting `generate_requirements_file_from_pyproject` routine reads `pyproject.toml` from the current working directory and serializes selected dependency declarations into a requirements-format file. The file is created even when no dependency declarations are selected; in that case its contents are empty. Missing `project` or `tool.poetry` metadata sections are tolerated and simply contribute no dependencies.

Base dependencies are included only when the include-dependencies setting is enabled for collection:

- PEP 621 dependencies come from the `dependencies = [...]` array under `[project]`.
- Poetry base dependencies come from `[tool.poetry.dependencies]`, but only dependency names are emitted. Version constraints or dependency objects are not serialized for these Poetry base entries.
- The Poetry dependency key `python` is excluded.
- Poetry dependency entries represented as tables/objects with `optional = true` are excluded from the base set; non-optional Poetry entries contribute their name.

Optional dependencies are included when `optional_dependencies` is non-empty:

- PEP 621 optional groups come from the `[project.optional-dependencies]` table.
- Poetry optional groups come from `[tool.poetry.extras]`.
- Optional group source precedence is fixed: groups from `[project.optional-dependencies]` are collected first, then `tool.poetry.extras` overlays them. If both sources define the same group name, the Poetry extras list replaces the PEP 621 list for that group.
- A requested group name that is absent after this overlay contributes nothing.
- A requested group name of `"*"` means all available optional group names after the overlay are included.
- Values from `tool.poetry.extras` are written as-is as requirement lines; they are not resolved back through `[tool.poetry.dependencies]` to recover version constraints or optional dependency objects.

The implementation does not read Poetry dependency groups such as `[tool.poetry.group.dev.dependencies]` for this ability.

### Component: generated requirements file contract

The generated requirements file contains the selected dependency strings/names as requirement lines suitable for the existing requirements parser:

- All selected entries are deduplicated before writing.
- Final output order is sorted lexicographically, so the order of requested optional groups does not affect file contents.
- Each selected entry is written as a plain requirement line; no installability validation, dependency resolution, or Poetry version lookup is performed at generation time.
- If the selected dependency set is empty, the generated file is still returned and is empty.

After this file is produced, the rest of the audit follows the normal requirements parsing, installed-distribution resolution, license extraction, classification, and reporting workflow documented in the neighboring abilities.

## Audit result grouping and reporting

This ability is the presentation layer of an audit run: resolved package records are classified, grouped into compliant/unauthorized/unknown outcomes, printed in a stable human-readable form, and optionally serialized to a flat report file.

### Component: Direct console rendering for package findings

**Import Path**: `from liccheck.command_line import write_packages`

#### Function: `liccheck.command_line.write_packages`

**Signature:**
```python
def write_packages(packages, all, no_deps=False): ...
```

**Parameters:**
- `packages`: iterable of package dictionaries to render. Each rendered package must provide at least:
  - `name`
  - `version`
  - `licenses` as a list-like collection of detected license strings
- `all`: full package list from the same audit run. When dependency output is enabled, each item in this list must provide at least `name` and `dependencies`, where `dependencies` is a list of package names.
- `no_deps` (`bool`, default `False`): disables dependency-branch output when true.

**Returns:**
- `None`. The function writes to standard output and has no structured return value.

**Output contract:**
- Emits one block per item in `packages`, preserving the input iteration order exactly. `write_packages` does not sort, filter, classify, or group the package list itself.
- The first line for each package is exactly:
  ```text
      {name} ({version}): {licenses_display}
  ```
  with four leading spaces.
- `licenses_display` is `sorted(package["licenses"])` rendered with normal Python string/list formatting. If the sorted license list is empty, it is the literal string `UNKNOWN`.
- When `no_deps=True`, only the package line is printed for each package.
- When `no_deps=False`, each package line is followed by reverse dependency-branch lines derived from the `dependencies` fields in `all`. The heading is indented by six spaces and is `dependency:` for one branch or `dependencies:` for multiple branches; each branch line is indented by ten spaces and joins package names with ` << `.

**Example output shape:**
```text
    functools32 (3.2.3-2): ['PSF license']
      dependency:
          functools32 << jsonschema << os-faults
```

### Component: Grouping and summary reporting workflow

The audit workflow that calls `liccheck.command_line.write_packages` first obtains package records from the installed-package inspection layer, then classifies every package by calling `check_package(strategy, pkg, level=..., as_regex=...)`. The same `level` and `as_regex` values passed into the audit are used for grouping, so reporting status must not diverge from the compliance-evaluation rules.

**Console sequencing contract:**
1. Always print `gathering licenses...` before package inspection output.
2. Print the package count line immediately after package collection:
   - `0 package and dependencies.` / `1 package and dependencies.` / `N packages and dependencies.` when dependencies are included.
   - `0 package.` / `1 package.` / `N packages.` when `no_deps=True`.
3. Build groups keyed by the `Reason` result: `Reason.OK`, `Reason.UNAUTHORIZED`, and `Reason.UNKNOWN`.
4. Print non-empty sections only, in this exact order:
   - `check authorized packages...`
   - `check unauthorized packages...`
   - `check unknown packages...`
5. Each printed section heading is followed by a count line formatted as `{n} package.` for `n <= 1`, otherwise `{n} packages.`
6. Detailed package blocks are printed only for unauthorized and unknown groups, using `liccheck.command_line.write_packages`. Compliant packages only contribute to the authorized count section.

**Return status:**
- Returns `0` if both the unauthorized and unknown groups are empty.
- Returns `-1` if at least one package is unauthorized or unknown. The number of compliant packages does not affect failure once either problematic group is present.

### Component: Optional flat report file

When a reporting file path is supplied to the audit workflow, it writes one line per package, covering all groups. The line format is exactly:

```text
{name} {version} {license} {status}
```

Field rules:
- `name` and `version` come directly from the package record.
- `license` is the first element of `package["licenses"]` when the list is non-empty; otherwise it is the literal `UNKNOWN`. Multiple licenses are not joined for this file, and this selection is independent of the sorted display used by `write_packages`.
- `status` is the `Reason.value` string: `OK`, `UNAUTHORIZED`, or `UNKNOWN`.
- Report rows are sorted by `name` using the raw string value as the sort key.

Dependency branches in the console output are only explanatory text for findings; they are not included in the flat report file.

## Dependency path tracing for findings

This ability adds dependency explanations to problematic audit findings by rendering each unauthorized or unknown package together with the reverse dependency branch or branches that introduced it into the resolved package set.

### Component: Direct finding renderer

**Import Path**: `from liccheck.command_line import write_packages`

#### Function: `liccheck.command_line.write_packages`

**Signature:**
```python
def write_packages(packages: object, all: object, no_deps: bool = False) -> None: ...
```

**Parameters:**
- `packages`: an iterable of package records to print. Records are emitted in exactly this iterable's order; `write_packages` does not sort, group, or deduplicate them.
- `all`: the full package-record iterable/list for the audit run. It is used only to find reverse dependency paths, and its iteration order determines the order of discovered parent branches.
- `no_deps`: when `False`, dependency path sections are printed after each package line. When `True`, only package lines are printed. Default: `False`.

**Required package-record fields:**
- For the package line: `name`, `version`, and `licenses`.
- For dependency tracing: `name` and `dependencies`, where `dependencies` is a list of dependency package names.
- Parent matching is exact string membership: a package `P` is considered a parent of target name `T` when `T in P["dependencies"]`. Matching is not version-aware, does not use locations, and does not apply additional name normalization.

**Returns:**
- `None`; output is written to standard output with `print` semantics.

**Raises:**
- No custom exceptions are defined for this renderer. Missing required keys or incompatible record shapes may propagate normal Python exceptions such as `KeyError` or `TypeError`.

**Output contract:**
For each package in `packages`, print one package line:
```text
    {name} ({version}): {licenses}
```
- The package line starts with four spaces.
- `{licenses}` is `sorted(package["licenses"])` when non-empty, so the visible value is the normal Python list representation of the sorted licenses, for example `['Apache2']`.
- If `package["licenses"]` is empty, `{licenses}` is the literal string `UNKNOWN`.

When `no_deps=True`, the package line is followed only by its newline. For example:
```text
    functools32 (3.2.3-2): ['PSF license']
```

### Component: Dependency trace behavior used by `write_packages`

When dependency output is enabled, each package line is followed by a dependency section. The section contains one branch per reverse path from the printed package to a package with no parent, or to the point where a dependency cycle is detected.

**Trace formatting:**
- The heading is indented by six spaces.
- Use `dependency:` when exactly one branch is emitted.
- Use `dependencies:` when more than one branch is emitted.
- Each branch is printed on its own line, indented by ten spaces.
- Branch elements are joined with ` << ` and start with the printed/failing package name, then proceed through parent packages.

A simple chain renders as:
```text
    functools32 (3.2.3-2): ['PSF license']
      dependency:
          functools32 << jsonschema << os-faults
```

**Ordering and matching rules:**
- Dependency branches are discovered by scanning the provided `all` package records in their existing iteration order for parents of the current package name.
- Recursive parent discovery preserves that same scan order at every level.
- No additional sorting is applied to dependency branches or parent names.
- If no parent record is found for a package name, the branch terminates with that package name; this is why a root package still receives a one-line `dependency:` section unless `no_deps=True`.

**Cycle behavior:**
Cycle termination is name-based. Once a package name already present in the current traversal is reached again, the branch stops by appending that repeated name as the terminal element; there is no special cycle marker. For a two-package cycle, output follows the normal branch format, for example:
```text
    testtools (2.3.0): ['Apache2']
      dependency:
          testtools << fixtures << testtools
    fixtures (3.0.0): ['Apache2']
      dependency:
          fixtures << testtools << fixtures
```

Supporting helpers such as `find_parents`, `write_package`, and `write_deps` may be used internally to implement this behavior, but the stable interface for this ability is the `write_packages` renderer and its observable output.

### Component: Reporting integration

The audit reporting workflow uses this same renderer for unauthorized and unknown package groups so that findings explain how each package entered the resolved dependency graph. Compliant packages are not printed with dependency traces in the detailed finding sections. The `no_deps` option suppresses only the dependency sections; it does not change the package-line format or the compliance classification already performed by the audit pipeline.

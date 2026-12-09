Implement the Python repository from scratch in `/workspace/dunamai` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

Dunamai is a Python library with an accompanying CLI for deriving application version strings directly from version-control history. Its core job is to inspect repository tags and commit state, turn that information into a structured `Version` object, and then render a standards-compliant version string for release builds, nightly builds, and per-commit artifacts. Although it is packaged for Python, the tool is aimed at any project that wants VCS-driven versioning without depending on a particular build system.

The repository is centered on two public interfaces: an importable Python API in `dunamai` and the `dunamai` command-line entry point. Both expose the same main workflow: detect or select a VCS backend, locate the most relevant tag, capture details such as commit distance, branch, timestamp, and dirty state, and serialize the result as PEP 440, Semantic Versioning, PVP, or a custom format. The library also supports validating version strings, parsing existing versions back into a structured model, and resolving a runtime version from installed package metadata with VCS-based fallbacks.

Major workflows include:
- **VCS-based version discovery** across Git, Mercurial, Darcs, Subversion, Bazaar, Fossil, and Pijul.
- **Archive-aware version recovery** when full repository metadata is unavailable but archival files are present.
- **Version modeling and serialization** through the `Version` class, including bumping, metadata control, and style-specific output.
- **Command-line generation and checking** for CI scripts, packaging steps, and release automation.

## VCS-derived version discovery

This ability turns the current working tree or archive metadata into a structured `Version` by detecting the active VCS when requested, or by dispatching a caller-selected `Vcs` backend through the same common API.

### Component: VCS detection

#### Function: `dunamai._detect_vcs`

**Import Path**: `from dunamai import _detect_vcs`

`dunamai._detect_vcs` is a top-level package function exposed on the `dunamai` module, despite its internal-style name. It is used to identify or validate the repository backend before backend-specific version loading.

**Signature:**
```python
def _detect_vcs(expected_vcs: Optional[Vcs] = None) -> Vcs: ...
```

**Parameters:**
- `expected_vcs`: Optional `Vcs`. If this value is truthy, only that backend is validated. If it is omitted or otherwise falsy, auto-detection is performed.

**Detection order in auto-detect mode:**
`Vcs.Git`, `Vcs.Mercurial`, `Vcs.Darcs`, `Vcs.Subversion`, `Vcs.Bazaar`, `Vcs.Fossil`, `Vcs.Pijul`.

**Probe commands:**
- Git: `git status`
- Mercurial: `hg status`
- Darcs: `darcs log`
- Subversion: `svn log`
- Bazaar: `bzr status`
- Fossil: `fossil status`
- Pijul: `pijul log`

**Returns:**
- The detected or validated `Vcs` enum member.

**Raises:**
- `RuntimeError("Unable to find '<program>' program")` when `expected_vcs` is set and the required executable is not available on `PATH`.
- `RuntimeError("This does not appear to be a <Name> project")` when `expected_vcs` is set, the executable exists, but the probe command does not succeed in the current directory. `<Name>` is `expected_vcs.value.title()`, for example `Git`.
- `RuntimeError("Unable to detect version control system.")` when auto-detection cannot find any supported backend whose executable exists and whose probe succeeds.

**Behavior:**
- In explicit validation mode, only `expected_vcs` is checked; the function does not fall through to other backends.
- In auto-detect mode, missing executables are skipped and the first backend in the detection order with a successful probe is returned.

### Component: Public discovery entry points

**Import Path**: `from dunamai import Version, Vcs`

The dispatcher APIs accept a superset of backend options and route them to backend-specific loaders. Required `Vcs` members for this workflow are `Vcs.Any`, `Vcs.Git`, `Vcs.Mercurial`, `Vcs.Darcs`, `Vcs.Subversion`, `Vcs.Bazaar`, `Vcs.Fossil`, and `Vcs.Pijul`; `Vcs.Any` is the only member that requests automatic detection.

#### Class method: `Version.from_any_vcs`

**Signature:**
```python
@classmethod
def from_any_vcs(
    cls,
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    tag_dir: str = "tags",
    tag_branch: Optional[str] = None,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...
```

**Parameters:**
- `pattern`: Tag-matching regex or `Pattern` preset. Default: `Pattern.Default`.
- `latest_tag`: If `True`, the selected backend considers only its newest candidate tag and does not fall back to older tags when matching the pattern. Default: `False`.
- `tag_dir`: Subversion tag directory relative to the repository root. Default: `"tags"`; ignored by backends that do not accept it.
- `tag_branch`: Alternate Git branch to use when finding tags. Default: `None`; ignored by backends that do not accept it.
- `full_commit`: Request full commit hashes from backends that support it, currently Git and Mercurial. Default: `False`.
- `strict`: Controls backend no-usable-tag fallback behavior. When `True`, backend loaders fail instead of returning the normal `0.0.0` fallback. It does not change VCS detection errors.

**Returns:**
- A `Version` populated by the archive-aware or live backend loader.

**Raises:**
- Propagates `RuntimeError("Unable to detect version control system.")` from `dunamai._detect_vcs` when no supported live VCS or supported archive metadata can be identified.
- Propagates backend-specific errors for invalid patterns, strict missing-tag cases, and repository command failures.

**Behavior:**
- Discovery has a fixed precedence: supported archive metadata is checked first; if archival detection identifies a backend, that backend is used without live VCS probing. Only when no supported archive metadata is found does live VCS auto-detection run through `dunamai._detect_vcs()`.
- After a backend is selected, dispatch goes to the corresponding backend classmethod such as `Version.from_git`, `Version.from_mercurial`, `Version.from_subversion`, etc.
- Backend-specific semantics for tag scanning, dirty state, commit IDs, and strict fallback are owned by the selected backend loader, not by this dispatcher.

#### Class method: `Version.from_vcs`

**Signature:**
```python
@classmethod
def from_vcs(
    cls,
    vcs: Vcs,
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    tag_dir: str = "tags",
    tag_branch: Optional[str] = None,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...
```

**Parameters and return value:**
Same shared options and `Version` return type as `Version.from_any_vcs`, with `vcs` selecting the dispatch target.

**Behavior:**
- `Version.from_vcs(Vcs.Any, ...)` is equivalent to calling `Version.from_any_vcs(...)`, including archive-first detection and live auto-detection fallback.
- For concrete enum values (`Vcs.Git`, `Vcs.Mercurial`, `Vcs.Darcs`, `Vcs.Subversion`, `Vcs.Bazaar`, `Vcs.Fossil`, `Vcs.Pijul`), `from_vcs` dispatches directly to the matching backend loader. It does not perform separate pre-validation itself; concrete backend loaders are responsible for validating that the current directory is an appropriate repository.
- The shared dispatcher filters options by the selected backend method’s accepted parameter names. Unsupported backend-specific options are ignored rather than being passed through and causing `TypeError`; for example, `tag_branch` is only forwarded to Git-capable loading, `tag_dir` only to Subversion-capable loading, and `full_commit` only to loaders that accept it.
- If an unsupported or unmapped `Vcs` value is supplied, normal mapping/enum failure behavior may propagate rather than being converted into a detection error.

### Component: Minimal backend selection invariants

- Auto-detection and explicit backend dispatch are separate operations: `_detect_vcs` chooses or validates a backend, while `Version.from_vcs` with a concrete `Vcs` value only routes to that backend.
- Archive precedence is part of the public discovery contract for `Version.from_any_vcs` and for `Version.from_vcs(Vcs.Any)`.
- `latest_tag` and `strict` are common options accepted by the dispatcher, but their detailed effects are applied inside the backend-specific version loaders.

## Multi-VCS backend support

Dunamai supports multiple live VCS backends behind a common `Version` result model: Git, Mercurial, Darcs, Subversion, Bazaar, Fossil, and Pijul. This section covers the shared command runner used by those backends and the public backend-specific `Version.from_*` constructors that populate commit, branch, timestamp, dirty, tag, and distance fields.

### Component: Shared command execution

**Import Path**: `from dunamai import _run_cmd`

#### Function: `dunamai._run_cmd`

**Signature:**
```python
def _run_cmd(
    command: str,
    codes: Sequence[int] = (0,),
    where: Optional[pathlib.Path] = None,
    shell: bool = False,
    env: Optional[dict] = None,
) -> Tuple[int, str]: ...
```

**Behavior:** Runs `command` as a subprocess, captures stdout and stderr together, decodes the captured bytes as text, strips leading/trailing whitespace, and returns `(returncode, output)`.

**Parameters and return contract:**
- `command`: command string to execute. The string is split with shell-style tokenization before being passed to `subprocess.run`; this remains true even when `shell=True`.
- `codes`: acceptable return codes. Default `(0,)`. If `codes` is empty, no return-code validation is performed.
- `where`: optional working directory used as subprocess `cwd`.
- `shell`: forwarded to subprocess execution after tokenization.
- `env`: optional environment mapping for the subprocess.

**Raises:** If `codes` is non-empty and the process exits with a code not in `codes`, raise `RuntimeError` with exactly:
```text
The command '{command}' returned code {code}. Output:
{output}
```
where `{command}` is the original command string and `{output}` is the stripped combined output.

### Component: Public backend constructors

**Import Path**: `from dunamai import Version`

These class methods are the backend-specific public APIs. Each validates that the current working tree belongs to the requested VCS, applies the shared tag-pattern rules to backend-ordered candidate tags, and returns a `Version`. Git and Mercurial also support archival inputs; the archive-specific branch of those methods is documented in the archive-based detection section.

**Signatures:**
```python
Version.from_git(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, tag_branch: Optional[str] = None, full_commit: bool = False, strict: bool = False) -> Version
Version.from_mercurial(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, full_commit: bool = False, strict: bool = False) -> Version
Version.from_darcs(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, strict: bool = False) -> Version
Version.from_subversion(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, tag_dir: str = "tags", strict: bool = False) -> Version
Version.from_bazaar(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, strict: bool = False) -> Version
Version.from_fossil(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, strict: bool = False) -> Version
Version.from_pijul(pattern: Union[str, Pattern] = Pattern.Default, latest_tag: bool = False, strict: bool = False) -> Version
```

**Common parameters and errors:**
- `pattern` defaults to `Pattern.Default` and must provide a `base` capture after preset normalization.
- `latest_tag=False` scans candidate tags from newest to oldest until a tag matches. `latest_tag=True` only changes matching among existing candidates: if the newest candidate tag does not match, raise `ValueError`; if there are no candidate tags, normal fallback still applies.
- `strict=True` disables no-tag fallback and raises `RuntimeError("No tags available and fallbacks disabled by strict mode")` when fallback would otherwise return `Version("0.0.0", ...)`.
- On a matched tag, returned versions set `_matched_tag` to that tag string and `_newer_unmatched_tags` to a list of skipped newer non-matching tags. On no-tag fallback, both remain `None`.

**Backend field and selection contract:**

| Backend | Branch | Commit and timestamp | Dirty convention | No-tag fallback and tag selection |
|---|---|---|---|---|
| Git | Current branch name; detached HEAD returns `None`. A branch with the same name as a tag may be reported with its disambiguated branch name. | No commit gives `commit=None`, `timestamp=None`; otherwise short hash by default or full hash with `full_commit=True`, plus commit timestamp. | A fresh repository with no commit is dirty. Untracked files and modified tracked files are dirty. | No tags after commits returns base `0.0.0` with distance equal to the number of commits reachable from `HEAD`. Candidate tags are reachable from `tag_branch`; `tag_branch=None` behaves as current `HEAD`, while specifying another branch changes which tags are considered and therefore the selected base/distance. |
| Mercurial | Usually `default` unless the repository reports another branch. | Null all-zero node ID becomes `commit=None`; otherwise short node by default or full node with `full_commit=True`. Timestamp is present when a log entry exists. | Clean fresh repo is not dirty; an untracked file makes it dirty. | No tags uses base `0.0.0` with distance equal to the number of commits in the current history. Tags are considered among ancestors of the current node, newest revision first. |
| Darcs | No branch value is populated. | No recorded patches gives `commit=None`, `timestamp=None`; otherwise use the latest patch hash and UTC patch timestamp. | `No changes!` means clean; unrecorded changes make it dirty. | No tags uses base `0.0.0` with distance equal to the patch count. Matching tags use Darcs tag order, with distance counting patches after the selected tag. |
| Subversion | No branch value is populated. | Revision `0` or an empty revision gives `commit=None`, `timestamp=None`; otherwise `commit` is the revision number string and timestamp is the last-changed date. | Any `svn status` output is dirty. | `tag_dir` is normalized by stripping leading/trailing `/`. No tags uses base `0.0.0` with distance equal to the current revision number. Exact tag checkout has distance `0`; one commit after that tag has distance `1`; checking out a revision before the first tag falls back to `0.0.0` with distance equal to that revision. Tags are ordered by the copied source revision, then tag revision, descending. |
| Bazaar | Parsed from the latest log entry’s branch nick; absent before the first commit. | `commit` is the revno string; `timestamp` is parsed from the latest log entry. Both are absent before the first commit. | Non-empty Bazaar status is dirty, including untracked files. | No tags uses base `0.0.0` with distance equal to the current revno, or `0` before the first commit. Tags whose revision is `?` are ignored. Candidate tags are ordered by numeric revision descending. |
| Fossil | Current branch, normally `trunk` in a new repository. | Once a repository is open, checkout hash and timestamp are populated even before user commits. | Any reported differing changes are dirty. | Repository creation itself is not counted as a user commit for fallback distance. With no version tag, distance is the number of user commits since repository creation. Tags must be reachable from the checkout; the newest matching reachable tag by repository history determines the base, and distance counts commits from that tag to the checkout. |
| Pijul | Active channel; defaults to `main` when no active marker is reported. | With no log entries, `commit=None` and `timestamp=None`; otherwise use the latest change hash and timestamp. | A brand-new repo and an untracked file alone are clean; a file added but not recorded, or later modified, is dirty. | No tags after recorded changes uses base `0.0.0` with distance equal to the number of channel changes after channel creation. Tag messages are ordered by tag timestamp, newest first, with duplicate tag messages resolved to the newest tag metadata. |

`Version.from_vcs(...)` and `Version.from_any_vcs()` dispatch to these same constructors using the `Vcs` enum, but their auto-detection and generic dispatch behavior is covered by the VCS-derived discovery section.

## Archive-based version detection

Dunamai can recover a structured `Version` from exported repository archives when live VCS metadata is unavailable. Archive metadata is considered before normal repository probing, and the Git and Mercurial backend constructors also support archive files when called directly.

### Component: Archive VCS auto-detection

#### Function: `dunamai._detect_vcs_from_archival`

**Import Path**: `from dunamai import _detect_vcs_from_archival`

**Signature:**
```python
def _detect_vcs_from_archival() -> Optional[Vcs]: ...
```

**Returns:**
- `Vcs.Git` when a `.git_archival.json` file is found in the current directory or an ancestor before a `.git` marker, and the file content does **not** contain the literal substring `"$Format:"`.
- `Vcs.Mercurial` when no usable Git archival file is found and a `.hg_archival.txt` file is found in the current directory or an ancestor before a `.hg` marker.
- `None` when neither archival format is found.

**Notes (Logic & Behavior):**
- Detection order is Git first, then Mercurial.
- An unsubstituted Git archival template containing `"$Format:"` is treated as “not detected” for Git; the function then continues to the Mercurial archive check.
- Normal negative cases return `None` rather than raising. This detector only identifies archive metadata; JSON parsing of Git archive content happens later in `Version.from_git()`.
- The search is path-based: a matching archival file must be encountered before the corresponding `.git` or `.hg` marker while walking from the current directory toward the filesystem root.

### Component: Archive-aware backend constructors

**Import Path**: `from dunamai import Version`

Both `Version.from_git()` and `Version.from_mercurial()` check for their archive metadata file first. Only when no usable archive metadata is found do they validate and query a live repository. `Version.from_any_vcs()` uses `dunamai._detect_vcs_from_archival` before ordinary VCS detection, so archive support works both through auto-detection and through direct backend calls.

When archive metadata lacks a usable tag, fallback behavior is shared with live VCS mode: return `Version("0.0.0", ...)` unless `strict=True`, in which case raise:
```text
RuntimeError: No tags available and fallbacks disabled by strict mode
```
A present tag that fails `pattern` is not treated as missing; the same `_match_version_pattern` `ValueError` behavior used by live VCS mode propagates, including `latest_tag=True` handling.

### Component: Git archive contract

#### Method: `Version.from_git(...)`

**Signature:**
```python
@classmethod
def from_git(
    cls,
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    tag_branch: Optional[str] = None,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...
```

**Archive file:** `.git_archival.json`, normally produced by `git archive export-subst`. If the file still contains `"$Format:"`, archive mode is ignored and live Git probing is attempted instead. If the file is considered substituted, its JSON content is parsed; malformed JSON is not silently converted into a fallback version.

**Field mapping:**
- `commit` is `hash-short` by default and `hash-full` when `full_commit=True`.
- `timestamp`, when present, is parsed from Git’s strict ISO timestamp form and the resulting `Version.timestamp` is timezone-aware and normalized to UTC by the `Version` constructor.
- `branch` is `None` unless the `refs` value contains a single `" -> "` split; in that case, the branch is the text after `" -> "` up to the next `", "`.
- `describe` supplies the tag and optional distance. If absent or empty, there is no usable tag and the fallback/strict path applies.
- `dirty` is tri-state in archive mode: `None` when `describe` is absent or empty, `True` when non-empty `describe` ends with `-dirty`, and `False` for other non-empty `describe` values.
- After removing a trailing `-dirty`, non-empty `describe` is interpreted from the right as `tag-distance-gHASH` when those suffix parts are present. The tag portion is matched against `pattern`; the distance suffix, if present, is converted to `int`.

**Result metadata:**
- Untagged Git archives preserve available commit, branch, and timestamp fields, return base `0.0.0` when not strict, and leave `_matched_tag` and `_newer_unmatched_tags` as `None`.
- Tagged Git archives populate `_matched_tag` with the matched tag string and `_newer_unmatched_tags` with the unmatched-newer list returned by pattern matching, commonly `[]` for a single matching archive tag.

### Component: Mercurial archive contract

#### Method: `Version.from_mercurial(...)`

**Signature:**
```python
@classmethod
def from_mercurial(
    cls,
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...
```

**Archive files:** `.hg_archival.txt` is the primary metadata source. `.hgtags`, when present, is used to build the ordered candidate tag list.

**Field mapping:**
- `.hg_archival.txt` is parsed as line-based `key: value` metadata; malformed non-key/value lines are ignored.
- `commit` is the archival `node` value exactly as recorded. In archive mode, `full_commit` has no effect and the node is not shortened.
- `branch` comes from the archival `branch` value.
- `distance` is computed as `int(latesttagdistance or 1) - 1`; malformed numeric content propagates as an error.
- If `latesttag` is missing or equals the literal string `"null"`, the fallback/strict path applies.

**Tag candidates and matching:**
- Without `.hgtags`, the only candidate tag is `latesttag`.
- With `.hgtags`, candidate tags are read newest-first from the tag-name column: each valid line is split on the first space, the text after that space is used as the tag name, and malformed lines are skipped.
- Candidate tags are matched with the same pattern rules as live Mercurial. For example, a newer non-version tag can be recorded in `_newer_unmatched_tags` while an older version-shaped tag becomes `_matched_tag` when `latest_tag=False`.

**Result metadata:**
- Untagged Mercurial archives return base `0.0.0` when not strict, preserve archival `commit` and `branch`, and leave `_matched_tag` and `_newer_unmatched_tags` as `None`.
- Tagged Mercurial archives populate parsed tag fields such as `base`, optional stage/revision, tagged metadata, and epoch through the shared pattern-matching contract.

### Component: Auto-detection integration

`Version.from_any_vcs(...)` first calls `dunamai._detect_vcs_from_archival`. If that returns `Vcs.Git` or `Vcs.Mercurial`, Dunamai dispatches to the corresponding backend constructor with the caller’s `pattern`, `latest_tag`, `full_commit`, and `strict` options. Only when archive detection returns `None` does it attempt normal live VCS detection.

## Tag pattern matching

Dunamai recognizes version-bearing VCS tags by normalizing a preset or custom regular expression, matching candidate tag strings, and extracting named groups that become structured `Version` fields such as `base`, prerelease stage/revision, tagged metadata, and epoch.

### Component: Built-in tag pattern and presets

#### Constant: `VERSION_SOURCE_PATTERN`

**Import Path**: `from dunamai import VERSION_SOURCE_PATTERN`

`VERSION_SOURCE_PATTERN` is the canonical built-in regex used for tag matching and the CLI `--pattern` default. `dunamai.__main__` also imports it for parser defaults, so `from dunamai.__main__ import VERSION_SOURCE_PATTERN` must resolve to the same value.

The built-in pattern requires tags to begin with `v`; accepts an optional numeric epoch before the base, as in `v1!2.0.0`; captures required named group `base`; optionally captures alphabetic `stage` and numeric `revision`; and optionally captures `tagged_metadata` after `+`. A prerelease separator may be absent or one of `-`, `.`, or `_`, so examples include `v0.1.0a2`, `v0.1.0-a-2`, `v0.1.0.a.2`, and `v0.1.0_a_2`. The pattern is anchored at the start and end.

#### Class: `dunamai.Pattern`

**Import Path**: `from dunamai import Pattern`

```python
class Pattern(Enum):
    Default = "default"
    DefaultUnprefixed = "default-unprefixed"

    def regex(self) -> str: ...

    @staticmethod
    def parse(pattern: Union[str, "Pattern"]) -> str: ...
```

`dunamai.Pattern` is the public enum for named tag-pattern presets. It is usable in library calls such as `Version.from_any_vcs(pattern=Pattern.DefaultUnprefixed)`.

**`dunamai.Pattern.regex(self) -> str`**
- `Pattern.Default.regex()` returns `VERSION_SOURCE_PATTERN` exactly.
- `Pattern.DefaultUnprefixed.regex()` returns the same pattern semantics except the leading `v` prefix is optional, so unprefixed tags can match.

**`dunamai.Pattern.parse(pattern: Union[str, Pattern]) -> str`**
- If `pattern` is a string containing `"?P<base>"`, it is treated as a raw regex and returned unchanged.
- Otherwise the value is coerced as a `Pattern` enum member; preset-name strings such as `"default"` and `"default-unprefixed"`, as well as `Pattern` instances, return that preset’s `regex()`.
- Invalid input raises `ValueError` whose message is built as:

```text
The pattern does not contain the capture group '?P<base>' and is not a known preset like 'default'

Pattern:
{pattern}
```

### Component: Matching candidate tags

#### Function: `dunamai._match_version_pattern`

`dunamai._match_version_pattern` is an internal, top-level helper used by VCS loaders and parsing paths. It is importable as `from dunamai import _match_version_pattern`, but it is not listed in `__all__`; keep it compatible for repository tests and internal consumers rather than treating it as a user-facing stable API.

```python
def _match_version_pattern(
    pattern: Union[str, Pattern],
    sources: Sequence[str],
    latest_source: bool,
) -> tuple: ...
```

**Behavior**
- Normalizes `pattern` with `dunamai.Pattern.parse`.
- Uses `re.search`, so custom regex anchoring controls whether partial strings can match.
- `sources` are ordered newest to oldest by callers.
- If `latest_source=True`, only `sources[0]` is considered. If `sources` is empty in this mode, the function raises `IndexError` while formatting the latest-tag failure.
- If `latest_source=False`, scans until the first match.
- The returned object is tuple-like with fields/order:
  1. `matched_tag`: the original source string that matched, not just the matched substring.
  2. `base`: required capture group `base`.
  3. `stage_revision`: `None`, or `(stage, revision)` where `revision` is `int` or `None`.
  4. `newer_tags`: a list of skipped newer non-matching source strings; `[]` on an immediate match.
  5. `tagged_metadata`: optional capture group `tagged_metadata`.
  6. `epoch`: optional capture group `epoch` converted to `int`.

**Error contracts**
- Invalid regex re-raises `re.error` with a wrapped message:

```text
The pattern is an invalid regular expression: {reason}

Pattern:
{pattern}
```

- If a regex matches but lacks required group `base`, raises `ValueError`:

```text
The pattern did not include required capture group 'base'

Pattern:
{pattern}
```

- If no source matches and `latest_source=True`, raises `ValueError`:

```text
The pattern did not match the latest tag '{sources[0]}'

Pattern:
{pattern}

Tags:
{sources}
```

- If no source matches and `latest_source=False`, raises `ValueError`:

```text
The pattern did not match any tags

Pattern:
{pattern}

Tags:
{sources}
```

- Invalid numeric capture conversions raise exactly `ValueError("Revision '...' is not a valid number")` or `ValueError("Epoch '...' is not a valid number")`.

### Component: Consumers and special cases

VCS constructors call `dunamai._match_version_pattern` to populate `Version` tag-derived fields and discovery metadata such as the matched tag and newer unmatched tags. The CLI passes the literal `VERSION_SOURCE_PATTERN` as its default `--pattern`, not the preset name string `"default"`; user-supplied CLI values without `?P<base>` are interpreted as `dunamai.Pattern` preset names. `Version.parse(...)` has one consumer-specific relaxation: when called with `Pattern.Default` or literal `VERSION_SOURCE_PATTERN`, it tolerates an input without leading `v` by prepending `v` before matching.

## Structured version model

Dunamai represents discovered and parsed versions as a structured `dunamai.Version` object rather than as a single string. The model exposes the release base, prerelease fields, VCS distance, commit metadata, dirty state, branch, timestamp, tagged metadata, and epoch, and it provides comparison, bumping, parsing, and serialization behavior used by both library and CLI workflows.

### Component: `dunamai.Version` value object

**Import Path**: `from dunamai import Version`

#### Class: `dunamai.Version`

**Signature:**
```python
class Version:
    def __init__(
        self,
        base: str,
        *,
        stage: Optional[Tuple[str, Optional[int]]] = None,
        distance: int = 0,
        commit: Optional[str] = None,
        dirty: Optional[bool] = None,
        tagged_metadata: Optional[str] = None,
        epoch: Optional[int] = None,
        branch: Optional[str] = None,
        timestamp: Optional[datetime.datetime] = None,
    ) -> None: ...
```

**Field contract:**
- `base` is stored unchanged.
- `stage` is constructor input only: when supplied as `(stage_name, revision)`, public attributes become `version.stage == stage_name` and `version.revision == revision`; when omitted, both are `None`.
- `distance`, `commit`, `dirty`, `tagged_metadata`, `epoch`, and `branch` are stored as public attributes without coercing `None` and falsey values together.
- `timestamp`, when supplied, is converted with `timestamp.astimezone(datetime.timezone.utc)`; if that conversion raises `ValueError`, the original timestamp object is preserved. `None` remains `None`.
- Plain construction initializes `_matched_tag` and `_newer_unmatched_tags` to `None`. VCS constructors may later populate them with the selected tag and newer unmatched tag names.

**Core object behavior:**
- `str(version)` returns `version.serialize()` with default options.
- `repr(version)` must use this field order and shape:
  ```text
  Version(base=..., stage=..., revision=..., distance=..., commit=..., dirty=..., tagged_metadata=..., epoch=..., branch=..., timestamp=...)
  ```
  Each value is formatted with `repr`, so a UTC timestamp appears as `datetime.datetime(..., tzinfo=datetime.timezone.utc)`.
- Equality compares exactly these public fields: `base`, `stage`, `revision`, `distance`, `commit`, `dirty`, `tagged_metadata`, `epoch`, `branch`, and `timestamp`. For example, `dirty=None`, `dirty=False`, and `dirty=True` are all distinct.
- Comparing with a non-`Version` operand raises `TypeError` with message `Cannot compare Version with type <QualName>` for equality and ordering operations.
- Ordering uses `functools.total_ordering` over `__lt__`, but `__lt__` is not lexicographic: it returns true only when every compared field is strictly less after normalizing absent values (`None` stage/commit/tagged metadata/branch as `""`, absent revision/distance/epoch as `0`, and dirty via `bool`). `base` is compared with `packaging.version.Version`.

#### Method: `Version.bump`

**Signature:**
```python
def bump(self, index: int = -1) -> "Version": ...
```

Returns a deep-copied bumped `Version`; the original object is not mutated. If `stage` is `None`, the copied `base` is bumped with `dunamai.bump_version(base, index)`. If `stage` is set, the base is unchanged and the copied `revision` is incremented; a missing prerelease revision becomes `2`. Examples: `Version("1.2.3").bump()` serializes as `1.2.4`, `Version("1.2.3").bump(-2)` as `1.3.0`, `Version("1.2.3", stage=("a", None)).bump()` as `1.2.3a2`, and `Version("1.2.3", stage=("a", 4)).bump()` as `1.2.3a5`.

### Component: Parsing strings into `Version`

#### Class method: `dunamai.Version.parse`

**Signature:**
```python
@classmethod
def parse(cls, version: str, pattern: Union[str, Pattern] = Pattern.Default) -> "Version": ...
```

`dunamai.Version.parse` is a best-effort parser. With the default pattern (`Pattern.Default` or `VERSION_SOURCE_PATTERN`), a version string that does not start with `v` is matched as though a leading `v` had been prepended. If matching fails, it returns `Version(version)` rather than raising.

Recognized fields include epoch (`2!1.2.3`), base, prerelease stage/revision (`1.2.3a3`), and dot-separated metadata after `+`. Metadata parts are scanned left-to-right, consuming at most one dirty marker (`dirty` or `clean`), one distance marker (`7` or `d7`), and one commit marker with an optional leading `g` (`b6a9020` or `gb6a9020`). Unconsumed metadata parts are joined with `.` into `tagged_metadata`; if none remain, `tagged_metadata` is `None`.

A parsed `dev` prerelease with a revision is treated as VCS distance and clears the stage, so `1.2.3.dev5` becomes `Version("1.2.3", distance=5)`. `post` is preserved as a stage, so `1.2.3.post4` becomes `Version("1.2.3", stage=("post", 4))`. For `.postN.devM` forms, the parser retries by rewriting the first `.postN.devM` to `.devN`; that retry is accepted only if it produces a structured parse rather than simply returning the rewritten string. Thus `1.2.3.post4.dev5` gives distance `4`, `1.2.3.post4.dev5+d6` gives distance `10`, and an unrecognized extension falls back to `Version(original_string)`.

### Component: Serializing a `Version`

#### Method: `dunamai.Version.serialize`

**Signature:**
```python
def serialize(
    self,
    metadata: Optional[bool] = None,
    dirty: bool = False,
    format: Optional[Union[str, Callable[["Version"], str]]] = None,
    style: Optional[Style] = None,
    bump: bool = False,
    tagged_metadata: bool = False,
) -> str: ...
```

When `format` is absent, `style` defaults to `Style.Pep440`; other supported styles are `Style.SemVer` and `Style.Pvp`. Results are validated against the selected style and invalid output raises `ValueError` through the style validator.

**Metadata and dirty rules:**
- `metadata=None` includes `commit` only when `distance > 0`; `metadata=True` includes `commit` whenever it is not `None`; `metadata=False` suppresses tagged metadata, commit, and dirty markers.
- `dirty=True` adds a dirty marker only when `self.dirty` is truthy and metadata output is not disabled. It can emit a dirty marker even at `distance == 0`.
- `tagged_metadata=True` places `self.tagged_metadata` before commit and dirty metadata. For PEP 440 and SemVer this is dot-separated after `+` (for example `+def.abc`); for PVP it is hyphen-separated in the suffix (for example `-post-1-def-abc`).

**Built-in style mapping:**
- PEP 440 emits `epoch!base` when `epoch` is not `None`, normalizes prerelease aliases such as `alpha -> a`, `beta -> b`, and `pre/preview/c -> rc`, and uses revision `0` when a prerelease stage has no revision. Distance without bump becomes `.postN.dev0` when there is no existing `post` or `dev`; with an existing `post`, distance becomes `.devN`; with an existing `dev`, distance is added to the dev number. With `bump=True` and `distance > 0`, the bumped version uses `.devN` instead. Special stages `post` and `dev` map to PEP 440 `.postN` and `.devN` rather than prerelease labels.
- SemVer ignores `epoch`, renders stage/revision as prerelease identifiers joined by dots, renders distance as `post.N` or, with `bump=True`, `pre.N`, and places commit/dirty/tagged metadata in build metadata after `+`.
- PVP ignores `epoch` and flattens stage, revision, distance marker (`post` or bumped `pre`), tagged metadata, commit, and dirty into a single hyphen-separated suffix.
- `bump=True` has no effect when `distance == 0`; when `distance > 0`, it uses `Version.bump()` before formatting the base/revision.

**Custom format mode:**
If `format` is a string, placeholders include `{base}`, `{stage}`, `{revision}`, `{distance}`, `{commit}`, `{dirty}`, `{tagged_metadata}`, `{epoch}`, `{branch}`, `{branch_escaped}`, and `{timestamp}`. Missing optional fields render as empty strings, `{dirty}` renders `dirty` or `clean`, `{branch_escaped}` removes non-alphanumeric characters, and `{timestamp}` uses UTC `YYYYmmddHHMMSS`. Unknown placeholders raise `KeyError("Format contains invalid placeholder: ...")`; invalid format strings raise `ValueError("Format is invalid: ...")`. If `format` is callable, it receives a deep copy of the `Version`; mutations in the callback must not affect the original. If `style` is also supplied, the custom output is validated against that style.

### Component: VCS constructor classmethods on `Version`

The following public classmethods return `Version` instances and share the same structured field model. Their backend-specific discovery behavior is documented in the VCS and archive sections; this section only records their public surface on `Version`.

```python
@classmethod
def Version.from_git(
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    tag_branch: Optional[str] = None,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...

@classmethod
def Version.from_mercurial(
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...

@classmethod
def Version.from_any_vcs(
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    tag_dir: str = "tags",
    tag_branch: Optional[str] = None,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...

@classmethod
def Version.from_vcs(
    vcs: Vcs,
    pattern: Union[str, Pattern] = Pattern.Default,
    latest_tag: bool = False,
    tag_dir: str = "tags",
    tag_branch: Optional[str] = None,
    full_commit: bool = False,
    strict: bool = False,
) -> "Version": ...
```

`dunamai.Version.from_any_vcs` auto-detects archival metadata or a live VCS before dispatching. `dunamai.Version.from_vcs` dispatches from a supplied `Vcs` value, with `Vcs.Any` behaving like auto-detection. `dunamai.Version.from_git` and `dunamai.Version.from_mercurial` support `full_commit`; Git also supports `tag_branch`. `strict=True` disables the normal `0.0.0` fallback when no usable tag exists.

### Component: Base version bump helper

**Import Path**: `from dunamai import bump_version`

#### Function: `dunamai.bump_version`

**Signature:**
```python
def bump_version(base: str, index: int = -1) -> str: ...
```

Splits `base` on `.`, converts every segment with `int`, increments the segment selected by normal Python indexing, resets segments to the right of the bumped component to `0`, and rejoins the numeric segments with dots. Examples: `dunamai.bump_version("1.2.3") == "1.2.4"`, `dunamai.bump_version("1.2.3", 0) == "2.0.0"`, `dunamai.bump_version("1.2.3", 1) == "1.3.0"`, `dunamai.bump_version("1.2.3", -2) == "1.3.0"`, and `dunamai.bump_version("1.2.3", -3) == "2.0.0"`. Non-numeric segments raise `ValueError`; out-of-range indexes raise `IndexError`.

## Version serialization styles

Dunamai can render a structured `dunamai.Version` as PEP 440, Semantic Versioning, or Haskell PVP. The top-level serializer helpers assemble explicit style segments, while `Version.serialize(..., format=None)` applies Dunamai’s repository-aware mapping for distance, commit metadata, dirty state, tagged metadata, epochs, and bumping.

### Component: Low-level style serializer functions

**Import Path**: `from dunamai import serialize_pep440, serialize_semver, serialize_pvp`

These helpers are exported by the top-level `dunamai` package. They only join the explicit arguments supplied to them and then validate the final string with `check_version`; they do not infer commit distance, dirty markers, bumping, or `Version` fields.

#### Function: `dunamai.serialize_pep440`

**Signature:**
```python
def serialize_pep440(
    base: str,
    stage: Optional[str] = None,
    revision: Optional[int] = None,
    post: Optional[int] = None,
    dev: Optional[int] = None,
    epoch: Optional[int] = None,
    metadata: Optional[Sequence[Union[str, int]]] = None,
) -> str: ...
```

**Behavior:**
- `base` is emitted unchanged after an optional epoch prefix.
- `epoch` is included whenever it is not `None`, including `0`, producing strings such as `0!1.2.3`.
- `stage` is lower-cased and normalized by aliases: `alpha -> a`, `beta -> b`, and `c`, `pre`, `preview -> rc`. If `stage` is provided with `revision=None`, revision `0` is emitted.
- `post` emits `.postN`; `dev` emits `.devN`.
- Non-empty `metadata` is joined with dots after `+`; empty metadata is treated like no metadata. Integer metadata items are stringified.
- Example full composition: `serialize_pep440("1.2.3", epoch=0, stage="a", revision=4, post=5, dev=6, metadata=["foo", "bar"]) == "0!1.2.3a4.post5.dev6+foo.bar"`.

**Returns:** serialized PEP 440 string.

**Raises:** `ValueError` if validation fails, with the `check_version` message `Version '{version}' does not conform to the PEP 440 style`.

#### Function: `dunamai.serialize_semver`

**Signature:**
```python
def serialize_semver(
    base: str,
    pre: Optional[Sequence[Union[str, int]]] = None,
    metadata: Optional[Sequence[Union[str, int]]] = None,
) -> str: ...
```

**Behavior:**
- `base` is the SemVer core and must validate as `MAJOR.MINOR.PATCH`.
- Non-empty `pre` is joined with dots after `-`, e.g. `pre=["alpha", 4]` gives `-alpha.4`.
- Non-empty `metadata` is joined with dots after `+`; empty sequences are omitted. Integer items are stringified.
- SemVer validation rejects numeric core or prerelease identifiers with leading zeroes, while alphanumeric identifiers such as `02a` are allowed.

**Returns:** serialized Semantic Versioning string.

**Raises:** `ValueError` if validation fails, with the `check_version` message `Version '{version}' does not conform to the Semantic Versioning style`.

#### Function: `dunamai.serialize_pvp`

**Signature:**
```python
def serialize_pvp(
    base: str,
    metadata: Optional[Sequence[Union[str, int]]] = None,
) -> str: ...
```

**Behavior:**
- `base` is one or more dot-separated numeric segments, such as `1`, `1.2`, `1.2.3`, or `1.2.3.4`.
- Non-empty `metadata` is joined with hyphens after `-`, e.g. `metadata=["foo", "bar"]` gives `-foo-bar`; empty metadata is omitted. Integer items are stringified.

**Returns:** serialized PVP string.

**Raises:** `ValueError` if validation fails, with the `check_version` message `Version '{version}' does not conform to the PVP style`.

### Component: `Version.serialize` built-in style mode

**Import Path**: `from dunamai import Version, Style`

This section covers `Version.serialize(...)` only when `format is None`. Custom format strings and callbacks use a separate formatting path; `metadata`, `dirty`, and `tagged_metadata` do not construct built-in style segments in that mode.

**Signature:**
```python
def serialize(
    self,
    metadata: Optional[bool] = None,
    dirty: bool = False,
    format: Optional[Union[str, Callable[["Version"], str]]] = None,
    style: Optional[Style] = None,
    bump: bool = False,
    tagged_metadata: bool = False,
) -> str: ...
```

**Shared built-in behavior:**
- If `style is None`, built-in serialization uses `Style.Pep440`.
- The output is always validated with `check_version(out, style)` before returning; invalid output raises `ValueError("Version '{version}' does not conform to the {name} style")`, where `{name}` is `PEP 440`, `Semantic Versioning`, or `PVP`.
- Metadata-like pieces are considered only when `metadata is not False`. Their order is: `self.tagged_metadata` when `tagged_metadata=True`, then `self.commit` when `metadata=True` or `self.distance > 0`, then literal `"dirty"` when `dirty=True` and `self.dirty` is truthy.
- `metadata=False` suppresses commit, tagged metadata, and dirty markers even if `dirty=True` is passed. With the default `metadata=None`, a commit is suppressed at `distance == 0` but included at `distance > 0`; dirty can still be included by passing `dirty=True`.

**PEP 440 mapping (`Style.Pep440`):**
- Plain: `Version("0.1.0").serialize() == "0.1.0"`.
- Normal prerelease stages use PEP 440 spelling through `serialize_pep440`: `("a", None) -> a0`, `("b", 2) -> b2`, `("rc", 2) -> rc2`.
- With `distance > 0` and no `bump`, Dunamai emits `.post{distance}.dev0` unless the version already represents a PEP 440 `post` or `dev` stage. Example: `Version("1", stage=("a", 2), distance=3, commit="abc", dirty=True).serialize() == "1a2.post3.dev0+abc"`; with `dirty=True`, this becomes `"1a2.post3.dev0+abc.dirty"`; with `metadata=False`, it becomes `"1a2.post3.dev0"`.
- `stage == "post"` is treated as a post-release: `Version("0.1.0", stage=("post", 1)).serialize() == "0.1.0.post1"`; with `distance=3`, output is `"0.1.0.post1.dev3"`.
- `stage == "dev"` is treated as a development release: `Version("0.1.0", stage=("dev", 1)).serialize() == "0.1.0.dev1"`; with `distance=3`, output is `"0.1.0.dev4"`.
- Epochs are preserved: `Version("0.1.0", epoch=2).serialize() == "2!0.1.0"`.
- Tagged metadata precedes commit metadata: `Version("0.1.0", distance=1, commit="abc", tagged_metadata="def").serialize(tagged_metadata=True) == "0.1.0.post1.dev0+def.abc"`.

**Semantic Versioning mapping (`Style.SemVer`):**
- `base` must be a valid SemVer core; epochs are ignored, so `Version("0.1.0", epoch=2).serialize(style=Style.SemVer) == "0.1.0"`.
- Prerelease parts are a single dot-separated list: `stage`, optional `revision`, then `"post"` or `"pre"`, then `distance` when `distance > 0`.
- Examples: `Version("0.1.0", stage=("alpha", 2), distance=3, commit="abc", dirty=True).serialize(style=Style.SemVer) == "0.1.0-alpha.2.post.3+abc"`; with `dirty=True`, output is `"0.1.0-alpha.2.post.3+abc.dirty"`; with `metadata=False`, output is `"0.1.0-alpha.2.post.3"`.
- A commit at `distance=0` is omitted by default: `Version("0.1.0", stage=("a", 1), commit="abc").serialize(style=Style.SemVer) == "0.1.0-a.1"`; `metadata=True` adds `+abc`.
- Tagged metadata precedes commit metadata: `Version("0.1.0", distance=1, commit="abc", tagged_metadata="def").serialize(style=Style.SemVer, tagged_metadata=True) == "0.1.0-post.1+def.abc"`.

**PVP mapping (`Style.Pvp`):**
- Epochs are ignored: `Version("0.1.0", epoch=2).serialize(style=Style.Pvp) == "0.1.0"`.
- PVP flattens prerelease, distance, tagged metadata, commit, and dirty pieces into one hyphen-separated sequence after the base.
- Examples: `Version("0.1.0", stage=("alpha", 2), distance=3, commit="abc", dirty=True).serialize(style=Style.Pvp) == "0.1.0-alpha-2-post-3-abc"`; with `dirty=True`, output is `"0.1.0-alpha-2-post-3-abc-dirty"`; with `metadata=False`, output is `"0.1.0-alpha-2-post-3"`.
- A commit at `distance=0` is omitted by default: `Version("0.1.0", stage=("a", 1), commit="abc").serialize(style=Style.Pvp) == "0.1.0-a-1"`; `metadata=True` adds `-abc`.
- Tagged metadata precedes commit metadata after any prerelease/distance pieces: `Version("0.1.0", distance=1, commit="abc", tagged_metadata="def").serialize(style=Style.Pvp, tagged_metadata=True) == "0.1.0-post-1-def-abc"`.

**Bump behavior during built-in serialization:**
- `bump=True` has no effect when `distance == 0`.
- For base-only versions with `distance > 0`, the last numeric base component is incremented and distance uses `dev` for PEP 440 or `pre` for SemVer/PVP: `Version("0.1.0", distance=3).serialize(bump=True) == "0.1.1.dev3"`, `Version("0.1.0", distance=3).serialize(style=Style.SemVer, bump=True) == "0.1.1-pre.3"`, and `Version("0.1.0", distance=3).serialize(style=Style.Pvp, bump=True) == "0.1.1-pre-3"`.
- For prereleases, bumping increments `revision`; if the stage has no revision, the revision becomes `2`. Examples: `Version("0.1.0", stage=("a", None), distance=3).serialize(bump=True) == "0.1.0a2.dev3"`; `Version("0.1.0", stage=("b", 2), distance=3).serialize(bump=True) == "0.1.0b3.dev3"`; SemVer/PVP analogues use `pre` distance markers such as `"0.1.0-alpha.2.pre.3"` and `"0.1.0-alpha-2-pre-3"`.
- PEP 440 `post`/`dev` stages also bump their numeric stage before applying distance: `Version("0.1.0", stage=("post", 1), distance=3).serialize(bump=True) == "0.1.0.post2.dev3"`; `Version("0.1.0", stage=("dev", 1), distance=3).serialize(bump=True) == "0.1.0.dev5"`.

## Custom version formatting

Dunamai can render a `Version` with caller-defined output instead of the built-in PEP 440, SemVer, or PVP serializers. Custom formatting is activated through `Version.serialize(..., format=...)`, using either a named-placeholder template or a callback, and may optionally validate the produced string against a selected `Style`.

### Component: `Version.serialize` custom-format mode

**Import Path**: `from dunamai import Version, Style`

#### Method: `dunamai.Version.serialize`

**Signature:**
```python
def serialize(
    self,
    metadata: Optional[bool] = None,
    dirty: bool = False,
    format: Optional[Union[str, Callable[["Version"], str]]] = None,
    style: Optional[Style] = None,
    bump: bool = False,
    tagged_metadata: bool = False,
) -> str: ...
```

**Custom-mode activation:**
- If `format is None`, normal style serialization is used, and `style` defaults to `Style.Pep440`.
- If `format` is provided, custom-format mode is used. In this mode, `style=None` means **no validation** and no implicit PEP 440 default; the custom string is returned as-is.
- If both `format` and `style` are provided, the custom output is validated with `check_version(out, style)` before being returned.
- In custom-format mode, `metadata`, `dirty`, and `tagged_metadata` do not construct or suppress output. Use placeholders or callback logic instead. The `{dirty}` placeholder is still derived directly from `Version.dirty`.

**Bump behavior:**
- `bump=True` only has an effect when `self.distance > 0`.
- The formatted view uses the bumped `base`, and, for prerelease versions, the bumped `revision` (`None` becomes `2`, otherwise incremented by one). Other fields such as `distance`, `commit`, `dirty`, `branch`, `timestamp`, and `tagged_metadata` remain the version’s normal values.

### Component: string-template formats

When `format` is a string, it is evaluated as a named `str.format(...)` template.

**Supported placeholders:**
- `{base}`
- `{stage}`
- `{revision}`
- `{distance}`
- `{commit}`
- `{dirty}`
- `{tagged_metadata}`
- `{epoch}`
- `{branch}`
- `{branch_escaped}`
- `{timestamp}`

**Substitution contract:**
- `base` is always the version base string, possibly bumped as described above.
- `stage` is the prerelease stage name, or `""` when absent.
- `revision` is the prerelease revision, or `""` when absent; if bumped, the bumped revision is used.
- `distance` renders the integer commit distance; for a normal tagged version this is `0`, not an empty string.
- `commit`, `tagged_metadata`, `epoch`, and `branch` render as empty strings when absent.
- `dirty` renders exactly `"dirty"` when `Version.dirty` is truthy and exactly `"clean"` otherwise. This is independent of the `dirty` argument/CLI flag in custom mode.
- `branch_escaped` is based on `branch` with every character outside ASCII letters and digits (`A-Z`, `a-z`, `0-9`) removed; for example, branch `a/b` formats as `branch="a/b"` and `branch_escaped="ab"`.
- `timestamp` renders as UTC `YYYYmmddHHMMSS`, or `""` when no timestamp is present.

**Raises:**
- Unknown placeholders are wrapped as `KeyError` with message text beginning `Format contains invalid placeholder: ...`.
- Invalid format-string syntax raised by `str.format` is wrapped as `ValueError` with message text beginning `Format is invalid: ...`.
- If `style` is supplied and the resulting string is invalid for that style, `check_version` raises `ValueError`.

**Examples:**
```python
Version("0.1.0").serialize(
    format="{base},{stage},{revision},{distance},{commit},{dirty},{branch},{branch_escaped},{timestamp}"
)
# "0.1.0,,,0,,clean,,,"

Version(
    "1",
    stage=("a", 2),
    distance=3,
    commit="abc",
    dirty=True,
    branch="a/b",
    timestamp=datetime.datetime(2001, 2, 3, 4, 5, 6, tzinfo=datetime.timezone.utc),
).serialize(format="{base},{stage},{revision},{distance},{commit},{dirty},{branch},{branch_escaped},{timestamp}")
# "1,a,2,3,abc,dirty,a/b,ab,20010203040506"
```

### Component: callable formats

When `format` is callable, Dunamai calls it as `format(version_copy)` and returns the callback’s string result, subject only to optional `style` validation afterward.

**Callback-visible `Version` schema:**
- The callback receives a deep copy of the original `Version`; mutating it must not mutate the caller’s instance.
- `v.base` is a string, possibly bumped.
- `v.stage` is the split stage name such as `"a"`/`"beta"`, or `None`; it is not the original `(stage, revision)` tuple passed to the constructor.
- `v.revision` is an integer revision or `None`, possibly bumped.
- Other normal `Version` attributes remain available with their normal values, including `None` for absent optional fields. Unlike string-template mode, missing values are not converted to empty strings for callbacks.

**Exception behavior:**
- Callback exceptions propagate normally; Dunamai does not wrap them as format-string errors.
- If `style` is supplied, validation happens after the callback returns and may raise `ValueError` through `check_version`.

**Examples:**
```python
Version("0.1.0").serialize(format=lambda v: f"{v.base},{v.stage},{v.revision}")
# "0.1.0,None,None"

Version("1", stage=("a", 2)).serialize(format=lambda v: f"{v.base},{v.stage},{v.revision}")
# "1,a,2"
```

### Component: validation of custom output

**Import Path**: `from dunamai import check_version, Style`

#### Function: `dunamai.check_version`

**Signature:**
```python
def check_version(version: str, style: Style = Style.Pep440) -> None: ...
```

`check_version` is the same validator used when `Version.serialize(..., format=..., style=...)` is given a style. It returns `None` on success. On failure it raises `ValueError` with one of these message forms:
- `Version '{version}' does not conform to the PEP 440 style`
- `Version '{version}' does not conform to the Semantic Versioning style`
- `Version '{version}' does not conform to the PVP style`

For `Style.SemVer`, validation also rejects numeric core or prerelease identifiers with leading zeroes before any build metadata segment.

### Component: CLI access to custom formatting

**Public entry points**: `dunamai from ... --format ...` and `python -m dunamai from ... --format ...`

The CLI exposes the same placeholder-template behavior through `--format`. `--style` may be combined with `--format`; when present, the generated custom output is validated against that style, and invalid output is reported as the corresponding `check_version` error.

CLI options that affect the constructed `Version` also affect placeholder values. For example, Git and Mercurial `--full-commit` changes the value available through `{commit}`, and Git `--tag-branch` can change the selected tag and therefore `{base}` and `{distance}`. `--bump` applies the same custom-mode bump behavior described for `Version.serialize`. The `--metadata`, `--no-metadata`, `--dirty`, and `--tagged-metadata` flags are ignored for output construction when `--format` is used.

## Version parsing and validation

Dunamai can validate a version string against its supported output styles and can heuristically parse an existing string back into a `Version` object. Use validation for strict pass/fail style checks, and use parsing when a best-effort structured interpretation is acceptable.

### Component: Style validation

#### Function: `dunamai.check_version`

**Import Path**: `from dunamai import check_version`
Common companion import: `from dunamai import Style`

**Signature:**
```python
def check_version(version: str, style: Style = Style.Pep440) -> None: ...
```

**Parameters:**
- `version`: version string to validate.
- `style`: a `Style` enum value. Supported values are `Style.Pep440` (`"pep440"`), `Style.SemVer` (`"semver"`), and `Style.Pvp` (`"pvp"`). Default: `Style.Pep440`.

**Returns:**
- `None` when `version` conforms to the selected style.

**Raises:**
- `ValueError` when validation fails. The message must be exactly:
  - `Version '{version}' does not conform to the PEP 440 style`
  - `Version '{version}' does not conform to the Semantic Versioning style`
  - `Version '{version}' does not conform to the PVP style`

**Notes (Logic & Behavior):**
- `dunamai.check_version` is the same validator used by serialization and custom-format validation.
- For PEP 440, accepted forms include dotted numeric releases with optional epoch, `a`/`b`/`rc` prereleases, `.postN`, `.devN`, and local metadata after `+`. Release leading zeroes are allowed, so `0.01.0` is valid.
- PEP 440 examples that must validate: `0.1.0`, `0.01.0`, `2!0.1.0`, `23!0.1.0`, `0.1.0a1`, `0.1.0b1`, `0.1.0rc1`, `0.1.0.post0`, `0.1.0.dev0`, `0.1.0.post0.dev0`, `0.1.0+abc.dirty`, `0.1.0+abc..dirty`, and `2!0.1.0a1.post0.dev0+abc.dirty`.
- PEP 440 examples that must fail: `0.1.0x1`, `0.1.0.other0`, `0.1.0+abc_dirty`, `0.1.0+.abc`, and `0.1.0+abc.`. Local metadata may contain repeated dots internally, but not leading/trailing dots, and underscores are not accepted.
- For Semantic Versioning, the core must have exactly three numeric segments: `MAJOR.MINOR.PATCH`. Optional prerelease and build metadata are dot-separated identifiers containing letters, digits, or hyphens. Hyphen-only identifiers are allowed; empty identifiers are not.
- SemVer validation rejects any numeric identifier in the core or prerelease portion with leading zeroes, such as `00.0.0`, `0.01.0`, and `0.1.0-alpha.02`. Non-numeric identifiers with leading zeroes, such as `0.1.0-alpha.02a`, are allowed. Build metadata after `+` is not subject to this leading-zero numeric-identifier rule.
- SemVer examples that must validate: `0.1.0`, `0.1.0-alpha.1`, `0.1.0+abc`, `0.1.0+a.b.c`, `0.1.0-alpha.1.beta.2+abc.dirty`, `0.1.0--`, and `0.1.0--.-`. Examples that must fail include `1`, `0.1`, `0.0.0.1`, `0.1.0+abc_dirty`, `0.1.0-.`, `0.1.0-a.`, and `0.1.0-.a`.
- For PVP, the release is one or more dot-separated numeric segments, optionally followed by hyphen-separated alphanumeric suffix identifiers. `1`, `0.1`, `0.0.1`, `0.0.0.1`, and `0.1.0-alpha-1` are valid. Dots and underscores inside suffix identifiers are invalid, so `0.1.0-a.1` and `0.1.0-abc_dirty` fail.

### Component: Best-effort parsing into `Version`

#### Class method: `Version.parse`

**Import Path**: `from dunamai import Version`

**Signature:**
```python
@classmethod
def parse(cls, version: str, pattern: Union[str, Pattern] = Pattern.Default) -> "Version": ...
```

**Description:**
Attempts to interpret `version` as a structured `Version`. This is heuristic and is not a strict style validator. On ordinary no-match parsing failures, it returns `Version(version)` instead of raising.

**Parameters:**
- `version`: full version string, for example `0.3.0a3+d7.gb6a9020.dirty`.
- `pattern`: tag-style pattern or `Pattern` preset used for the initial extraction. The pattern follows the same named-group contract as tag matching: required `base`, optional `stage`, optional `revision`, optional `tagged_metadata`, and optional `epoch`.

**Returns:**
- A `Version` whose fields are filled from the parsed string. When parsing succeeds but no metadata field supplies a value, `distance` defaults to `0`, while `commit`, `dirty`, and `tagged_metadata` default to `None`.

**Parsing contract:**
1. If `version` does not start with `v` and `pattern` is exactly `Pattern.Default` or `VERSION_SOURCE_PATTERN`, parsing first tries the string with a leading `v` added. This auto-prefix behavior is not applied to arbitrary custom patterns or to `Pattern.DefaultUnprefixed`.
2. Initial extraction uses the same pattern semantics as tag matching. Parsed `epoch` and `revision` values are integers when present. A stage without a revision is preserved, e.g. `Version.parse("1.2.3a") == Version("1.2.3", stage=("a", None))`.
3. If `tagged_metadata` is present, split it on `.` and scan fragments left-to-right. Consume at most one value for each of `dirty`, `distance`, and `commit`:
   - the first unclaimed `dirty` sets `dirty=True`; the first unclaimed `clean` sets `dirty=False`;
   - the first unclaimed fragment matching `d?\d+` sets `distance` from the numeric part, so `+7` and `+d7` both mean `distance=7`;
   - the first unclaimed fragment matching `g?[0-9a-z]+` sets `commit`, stripping a leading `g` when present, so `+b6a9020` and `+gb6a9020` both mean `commit="b6a9020"`.
4. Metadata fragments not consumed by those rules are rejoined with `.` into `tagged_metadata`. If no fragments remain, `tagged_metadata` is `None`, not an empty string.
5. A parsed numeric `dev` stage is converted into commit distance: `Version.parse("1.2.3.dev5") == Version("1.2.3", distance=5)`. The `stage` is cleared after adding the dev revision to `distance`.
6. A parsed `post` stage is preserved unless the special fallback below applies: `Version.parse("1.2.3.post4") == Version("1.2.3", stage=("post", 4))`, and `Version.parse("1.2.3.post4+d6") == Version("1.2.3", stage=("post", 4), distance=6)`.
7. If initial parsing fails, Dunamai tries one PEP-440-oriented retry by rewriting only the first `.postN.devM` occurrence to `.devN` and parsing again. The alternate result is used only if it is more structured than a plain `Version(replaced_string)`. This yields `Version.parse("1.2.3.post4.dev5") == Version("1.2.3", distance=4)` and `Version.parse("1.2.3.post4.dev5+d6") == Version("1.2.3", distance=10)`. If the retry does not produce a structured parse, the result is the original plain base, e.g. `Version.parse("1.2.3.post4.dev5.blah6") == Version("1.2.3.post4.dev5.blah6")`.

**Representative results:**
```python
Version.parse("1.2.3") == Version("1.2.3")
Version.parse("1.2.3a3") == Version("1.2.3", stage=("a", 3))
Version.parse("1.2.3a3+7.b6a9020.dirty") == Version(
    "1.2.3", stage=("a", 3), distance=7, commit="b6a9020", dirty=True
)
Version.parse("1.2.3a3+7.b6a9020.dirty.linux") == Version(
    "1.2.3", stage=("a", 3), distance=7, commit="b6a9020", dirty=True,
    tagged_metadata="linux"
)
Version.parse("2!1.2.3") == Version("1.2.3", epoch=2)
Version.parse("2!1.2.3a3+d7.gb6a9020.dirty.linux") == Version(
    "1.2.3", stage=("a", 3), distance=7, commit="b6a9020", dirty=True,
    tagged_metadata="linux", epoch=2
)
Version.parse("foo") == Version("foo")
```

**Relationship to validation:**
- `dunamai.check_version` answers whether a string conforms to a selected style and raises on failure.
- `Version.parse` attempts field extraction and gracefully degrades to a plain `Version` for ordinary no-match inputs; it should not be used as a strict validity check.

## Runtime version resolution

Dunamai can resolve an application’s version at runtime by checking a caller-provided source, installed distribution metadata, an optional fallback callback, and finally a default `Version`. This workflow is centered on the top-level package export `dunamai.get_version` and is intended for dynamic `__version__` definitions when the project is willing to keep Dunamai as a runtime dependency.

### Component: Public runtime resolver

#### Function: `dunamai.get_version`

**Import Path**: `from dunamai import get_version`
**Also available as**: `import dunamai` then `dunamai.get_version(...)`

**Signature:**
```python
def get_version(
    name: str,
    first_choice: Optional[Callable[[], Optional[Version]]] = None,
    third_choice: Optional[Callable[[], Optional[Version]]] = None,
    fallback: Version = Version("0.0.0"),
    ignore: Optional[Sequence[Version]] = None,
    parser: Callable[[str], Version] = Version,
) -> Version: ...
```

**Parameters:**
- `name`: Installed distribution/package name to query through Python package metadata.
- `first_choice`: Optional callback consulted before installed metadata. A truthy, non-ignored returned `Version` is returned immediately.
- `third_choice`: Optional callback consulted only after installed metadata lookup cannot find `name`. A truthy, non-ignored returned `Version` is returned before the fallback.
- `fallback`: Final `Version` returned when all earlier sources are absent, falsey, unavailable, or ignored. Default: `Version("0.0.0")`.
- `ignore`: Optional sequence of `Version` objects used as partial patterns for rejecting found versions from `first_choice`, package metadata, and `third_choice`.
- `parser`: Callable used only for installed metadata strings. It receives the string returned by the metadata provider and must return a `Version`-compatible object; common choices are `Version` and `Version.parse`.

**Returns:**
- The first accepted `Version` in the resolution order below, or `fallback` as-is.

**Resolution order:**
1. If `first_choice` itself is provided, call it. If the result is truthy and not ignored, return it.
2. Query installed package metadata for `name` using the standard metadata API when available, otherwise the `importlib_metadata` backport. Convert the returned version string with `parser`; if the parsed version is not ignored, return it.
3. If metadata lookup raises the package-not-found exception and `third_choice` itself is provided, call `third_choice`. If the result is truthy and not ignored, return it.
4. Return `fallback` without applying `ignore` to it.

**Raises / exception behavior:**
- Only the package-not-found exception from the metadata lookup is swallowed to allow `third_choice` and `fallback` to run.
- Exceptions raised by `first_choice`, `third_choice`, `parser`, or by metadata lookup failures other than package-not-found propagate to the caller.

### Component: Ignore filtering contract

Ignore filtering is directional: each ignored `Version` acts as a partial pattern that is matched against a found candidate. In other words, an ignored entry rejects any found version whose specified fields agree with the ignored entry.

**Effective matching rules:**
- Fields set to `None` on an ignored entry are wildcards and do not constrain the found version.
- `distance=0` on an ignored entry is also wildcard-like; it does not constrain the found version’s distance.
- A nonzero ignored `distance` must match the found version’s distance exactly.
- A specified ignored field such as `commit`, `stage`, `revision`, `dirty`, `tagged_metadata`, `epoch`, `branch`, or `timestamp` must match the corresponding found field.
- Ignore filtering applies only to versions obtained from `first_choice`, installed package metadata after `parser`, and `third_choice`; the final `fallback` is always returned unchanged if reached.

**Examples of observable behavior:**
- `ignore=[Version("1")]` rejects `Version("1", distance=2)` and `Version("1", commit="aaaa")` because the ignored entry specifies only the base and leaves other fields unconstrained.
- `ignore=[Version("1", distance=2)]` does not reject `Version("1")`, because the ignored entry’s nonzero distance must match.
- `ignore=[Version("1", commit="aaaa")]` does not reject `Version("1")`, because the ignored entry specifies a commit that the found version lacks.

### Component: Typical dynamic usage

```python
import dunamai as _dunamai

__version__ = _dunamai.get_version(
    "your-library",
    third_choice=_dunamai.Version.from_any_vcs,
).serialize()
```

For richer installed metadata strings, pass a parser that can recover structured fields:

```python
from dunamai import Version, get_version

version = get_version("your-library", parser=Version.parse)
```

Common outcomes include `get_version("dunamai")` returning the installed distribution version as a `Version`, a non-ignored `first_choice` taking precedence over installed metadata, a `third_choice` being used for a missing package name, and the default `Version("0.0.0")` being returned when no earlier source yields an accepted version.

## Command-line workflows

Dunamai exposes its repository-derived version generation and version validation workflows through a command-line interface. The CLI is available as the `dunamai` console script and through module execution with `python -m dunamai`; both route to `dunamai.__main__.main`.

### Component: Public CLI entry points

- Package metadata defines the console script `dunamai = dunamai.__main__:main`.
- `dunamai.__main__` must also be executable as a module; running `python -m dunamai ...` invokes the same `main()` workflow.
- Runtime behavior is split into two top-level commands:
  - `dunamai from <vcs> ...` generates and prints a serialized version.
  - `dunamai check [version] ...` validates an existing version string.

On successful `from`, the CLI prints exactly one serialized version line to stdout. On successful `check`, it prints nothing. Runtime exceptions in either workflow are caught by `main()`, printed as plain exception text to stderr, and cause process exit status `1`. Argument parsing errors are normal `argparse` failures and raise/exit via `SystemExit`.

### Component: CLI argument parsing

**Import Path**: `from dunamai.__main__ import parse_args`

#### Function: `dunamai.__main__.parse_args`

**Signature:**
```python
def parse_args(argv=None) -> argparse.Namespace: ...
```

**Parameters:**
- `argv`: Optional sequence of command-line tokens. If omitted, `argparse` reads from `sys.argv`.

**Returns:**
- `argparse.Namespace` with fields determined by the selected command and VCS subcommand.

**Raises:**
- `SystemExit` from `argparse` for invalid commands, missing required subcommands, or invalid option choices.

**Notes (Logic & Behavior):**
- The top-level subcommand is required and stored as `args.command`; valid values are `"from"` and `"check"`.
- The nested VCS subcommand under `from` is also required and stored as `args.vcs`.
- The parser uses `argparse.ArgumentDefaultsHelpFormatter`, so help output includes default values.
- `VERSION_SOURCE_PATTERN` is available from `dunamai.__main__` because that module imports it from `dunamai`; `--pattern` uses this value as its default.

### Component: `from` command contract

`dunamai from <vcs>` accepts these VCS names: `any`, `git`, `mercurial`, `darcs`, `subversion`, `bazaar`, `fossil`, and `pijul`.

For `parse_args(["from", "any"])`, the returned namespace is equivalent to:
```python
Namespace(
    command="from",
    vcs="any",
    pattern=VERSION_SOURCE_PATTERN,
    dirty=False,
    metadata=None,
    format=None,
    style=None,
    latest_tag=False,
    tag_dir="tags",
    debug=False,
    bump=False,
    tagged_metadata=False,
    tag_branch=None,
    full_commit=False,
    strict=False,
)
```

**Shared options and defaults:**
- `--pattern`: stored as `args.pattern`, default `VERSION_SOURCE_PATTERN`. The CLI passes this string unchanged to `Version.from_vcs(...)`; regex-vs-preset interpretation belongs to the tag-pattern workflow.
- `--metadata` / `--no-metadata`: both write to `args.metadata`; default `None`, `--metadata` gives `True`, and `--no-metadata` gives `False`.
- `--dirty`: `args.dirty`, default `False`.
- `--tagged-metadata`: `args.tagged_metadata`, default `False`.
- `--format`: `args.format`, default `None`; supports the same custom-format placeholders as `Version.serialize(...)`.
- `--style`: `args.style`, default `None`, choices are the string values of `Style` (`pep440`, `semver`, `pvp`). Without `--format`, this selects the built-in serialization style; with `--format`, it validates the custom output against that style.
- `--latest-tag`: `args.latest_tag`, default `False`.
- `--strict`: `args.strict`, default `False`.
- `--debug`: `args.debug`, default `False`.
- `--bump`: `args.bump`, default `False`.

**VCS-scoped option availability:**
- `--full-commit` is accepted for `from git`, `from mercurial`, and `from any`; it stores `args.full_commit`, default `False`.
- `--tag-branch` is accepted for `from git` and `from any`; it stores `args.tag_branch`, default `None`.
- `--tag-dir` is accepted for `from subversion` and `from any`; it stores `args.tag_dir`, default `"tags"`.
- Unrelated concrete VCS subcommands do not expose these scoped options.

**Generation behavior:**
- `main()` converts `args.vcs` with `Vcs(args.vcs)` and converts `args.style` with `Style(args.style)` only when a style string is provided.
- The version-generation command delegates to `Version.from_vcs(vcs, pattern, latest_tag, tag_dir, tag_branch, full_commit, strict)` and prints `version.serialize(metadata, dirty, format, style, bump, tagged_metadata=tagged_metadata)`.
- When `--format` is used, `--metadata`, `--no-metadata`, `--dirty`, and `--tagged-metadata` are accepted but output construction follows the custom-format contract of `Version.serialize(...)`.
- If `--debug` is set and generation succeeds, the normal stdout version line is still printed, and these diagnostic lines are emitted to stderr:
  - `# Matched tag: {version._matched_tag}`
  - `# Newer unmatched tags: {version._newer_unmatched_tags}`

### Component: `check` command contract

`dunamai check [version]` validates a version with `check_version(...)` and does not print anything on success.

For `parse_args(["check", "0.1.0"])`, the returned namespace is:
```python
Namespace(command="check", version="0.1.0", style="pep440")
```

**Options and input behavior:**
- Positional `version` is optional (`nargs="?"`) and stored as `args.version`.
- `--style` stores `args.style`, defaults to `"pep440"`, and accepts the string values of `Style` (`pep440`, `semver`, `pvp`).
- If the positional version is provided, it is used unchanged.
- If no positional version is provided and `sys.stdin.isatty()` is false, the CLI reads exactly one line from stdin and applies `.strip()` before validation.
- If no positional version is provided and stdin is interactive, the workflow raises `ValueError("A version must be specified")`, which `main()` prints to stderr before exiting with status `1`.
- Validation calls `check_version(version, Style(args.style))`; invalid versions therefore use the same `ValueError` messages as the validation API, such as `Version 'v0.1.0' does not conform to the PEP 440 style` or `Version '0.01.0' does not conform to the Semantic Versioning style`.

### Component: Cross-workflow relationships

The CLI is a thin wrapper over the documented library contracts: tag patterns are interpreted by the tag-pattern APIs, VCS discovery and backend selection by `Version.from_vcs(...)`, serialization and custom formatting by `Version.serialize(...)`, and validation by `check_version(...)`. The parser’s stable contract is the accepted command tree, option visibility, default namespace fields, and `SystemExit` behavior described above.

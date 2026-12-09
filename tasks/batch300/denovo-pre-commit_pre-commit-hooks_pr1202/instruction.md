Implement the Python repository from scratch in `/workspace/pre-commit-hooks` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pre-commit-hooks` is a collection of ready-to-run Git hook programs for the [`pre-commit`](https://pre-commit.com/) framework. Rather than exposing a single library API, this repository is primarily a catalog of small Python command-line tools, each published as a hook entry point and described in `.pre-commit-hooks.yaml` for use from `.pre-commit-config.yaml`.

Its purpose is to catch common repository problems before code is committed or pushed, and in many cases to fix them automatically. The hooks operate on files selected by `pre-commit`, with some hooks also consulting Git state directly to inspect staged additions, branch names, merge state, submodules, executable bits, or symlink behavior.

Major workflows covered by the repository include:
- **Syntax and structural validation** for Python, JSON, TOML, XML, and YAML files, including stricter checks such as duplicate JSON keys and configurable YAML parsing modes.
- **Repository hygiene fixers** that normalize trailing whitespace, final newlines, UTF-8 byte order markers, mixed line endings, JSON formatting, sorted line-based files, simple YAML key order, Python quote style, and `requirements.txt` ordering.
- **Policy and safety checks** for large added files, protected branches, merge conflict markers, case-insensitive filename collisions, illegal Windows filenames, and submodule usage.
- **Script, link, and secret checks** that verify shebang and executable-bit consistency, detect broken or destroyed symlinks, require permalink-style VCS links, and scan for private keys or configured AWS credentials.

Most users interact with this repository by selecting hook IDs in `pre-commit` configuration, while the same tools can also be installed as standalone console scripts with `pip install pre-commit-hooks`.

## Pre-commit hook catalog

This ability is the repository’s packaging and registration layer: it defines the pre-commit hook IDs, maps hook entries to installed console scripts or fail-language policies, and provides the small shared utilities needed by multiple cataloged hooks.

### Component: Hook manifest, README, and console-script wiring

**Catalog contract:** `.pre-commit-hooks.yaml` is a YAML list of hook objects. Each object must provide a stable `id`, `name`, `entry`, and `language`, plus any hook-specific metadata such as `types`, `files`, `stages`, `pass_filenames`, `always_run`, or `minimum_pre_commit_version`. `README.md` must contain the substring `` `{id}` `` for every hook object in the manifest.

Manifest `entry` values for Python-backed hooks are console-script command names, not module import strings. `setup.cfg` defines those names under `[options.entry_points] console_scripts`, mapping each command to its `pre_commit_hooks.<module>:main` callable. The special removed-hook command is `pre-commit-hooks-removed = pre_commit_hooks.removed:main`; removed manifest entries call it as `pre-commit-hooks-removed <old-id> <replacement-id> <url>`.

The catalog includes both executable Python hooks and `language: fail` policy hooks. The fail-language hooks are `check-illegal-windows-names`, whose `files` pattern rejects Windows-reserved names, forbidden characters, control characters, and path components ending in a dot or whitespace, and `forbid-submodules`, whose entry message is `submodules are not allowed in this repository:`. Removed compatibility IDs such as `check-byte-order-marker` and `fix-encoding-pragma` remain in the manifest even though their former behavior is not implemented.

Important manifest metadata that must be preserved:
- `file-contents-sorter` and `sort-simple-yaml` are opt-in by default with `files: '^$'`.
- `no-commit-to-branch` uses `pass_filenames: false` and `always_run: true`.
- These hooks declare `stages: [pre-commit, pre-push, manual]`: `check-added-large-files`, `check-executables-have-shebangs`, `check-shebang-scripts-are-executable`, `destroyed-symlinks`, `end-of-file-fixer`, and `trailing-whitespace`.
- The same stage-scoped hooks except `destroyed-symlinks` also declare `minimum_pre_commit_version: 3.2.0`.
- Catalog IDs and entry command names must align with the individual hook behavior documented in later sections.

The source distribution installs only the `pre_commit_hooks` package; `tests*` and `testing*` are excluded from package discovery. The `testing` package still exists in the source tree for repository validation helpers.

### Component: Shared subprocess and NUL-output helpers

#### Class: `pre_commit_hooks.util.CalledProcessError`

**Import Path:** `from pre_commit_hooks.util import CalledProcessError`

**Signature:**
```python
class CalledProcessError(RuntimeError): ...
```

Repository-specific subprocess failure exception used by `pre_commit_hooks.util.cmd_output` and caught by hook implementations that need to distinguish expected git-command failures. It is a direct `RuntimeError` subclass. When raised by `cmd_output`, its `.args` are `(cmd_tuple, expected_retcode, actual_retcode, stdout_text, stderr)`.

#### Function: `pre_commit_hooks.util.cmd_output`

**Import Path:** `from pre_commit_hooks.util import cmd_output`

**Signature:**
```python
def cmd_output(*cmd: str, retcode: int | None = 0, **kwargs: Any) -> str: ...
```

**Parameters:**
- `*cmd`: command and arguments passed to `subprocess.Popen` as a tuple.
- `retcode`: expected return code. Default `0`; `None` disables return-code checking.
- `**kwargs`: forwarded to `subprocess.Popen`.

**Returns:** decoded stdout as `str`.

**Raises:** `pre_commit_hooks.util.CalledProcessError` when `retcode is not None` and the process return code differs from `retcode`.

**Behavior:**
- Supplies `stdout=subprocess.PIPE` and `stderr=subprocess.PIPE` only when the caller did not provide those keyword arguments.
- Calls `communicate()`, decodes stdout with `.decode()`, and returns that decoded text on success.
- On failure, the exception receives the decoded stdout string, while stderr is the raw value returned by `communicate()`.

#### Function: `pre_commit_hooks.util.zsplit`

**Import Path:** `from pre_commit_hooks.util import zsplit`

**Signature:**
```python
def zsplit(s: str) -> list[str]: ...
```

Splits NUL-delimited text such as git `-z` output. Leading and trailing `"\0"` characters are stripped first. If the remaining string is empty, returns `[]`; otherwise returns `s.split('\0')` after that stripping step, so ordinary values like `"\0f1\0f2\0"`, `"\0f1\0f2"`, and `"f1\0f2\0"` produce `['f1', 'f2']`.

### Component: Removed-hook compatibility entry point

#### Function: `pre_commit_hooks.removed.main`

**Import Path:** `from pre_commit_hooks.removed import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

Compatibility CLI for manifest entries whose hook IDs have been removed. It expects at least three arguments: `hookid`, `new_hookid`, and `url`; if `argv` is `None`, it reads `sys.argv[1:]`. Extra arguments are ignored.

**Raises:** always raises `SystemExit` with exactly:
```text
`{hookid}` has been removed -- use `{new_hookid}` from {url}
```
Although annotated as returning `int`, normal successful return is not part of its contract.

### Component: Source-tree resource helper

#### Function: `testing.util.get_resource_path`

**Import Path:** `from testing.util import get_resource_path`

**Signature:**
```python
def get_resource_path(path): ...
```

Returns a string path for a resource in the source-tree test resources directory:
```text
os.path.join(TESTING_DIR, 'resources', path)
```
where `TESTING_DIR` is the absolute directory containing `testing/util.py`. The `path` argument is joined as provided; no normalization, validation, package-resource lookup, or `Path` conversion is applied. This helper is source-tree-only because `testing*` is excluded from installed packages.

## Structured file syntax validation

This ability covers the non-Python structured syntax validators: JSON, TOML, XML, and YAML. Each validator is exposed as a hook/console-script style `main(argv=None)` entry point that parses file paths supplied by pre-commit, returns `0` when all supplied files are valid, and returns `1` when at least one parse error is reported.

### Component: Common CLI behavior for structured validators

The JSON, TOML, XML, and YAML entry points all accept an optional CLI argument sequence and define a positional `filenames` argument with `nargs='*'`. Parse-library errors are converted into printed diagnostics and a failing return code. Ordinary file-opening and I/O errors are not converted into hook diagnostics; they propagate normally.

### Component: JSON syntax and duplicate-key validation

#### Function: `pre_commit_hooks.check_json.main`

**Import Path:** `from pre_commit_hooks.check_json import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI-style argument sequence. The positional argument is `filenames`, `nargs='*'`, with help text `Filenames to check.`

**Returns:**
- `0` if every file decodes as JSON and contains no duplicate object keys.
- `1` if any file raises a JSON/value decoding error.

**Behavior:**
- Files are read in binary mode.
- Duplicate keys in a JSON object are validation failures rather than being silently overwritten.
- On failure, print exactly one diagnostic in this shape:
  - `{filename}: Failed to json decode ({exc})`
- For duplicate keys, the exception text included inside that wrapper contains `Duplicate key: <key>`.

### Component: TOML syntax validation

#### Function: `pre_commit_hooks.check_toml.main`

**Import Path:** `from pre_commit_hooks.check_toml import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI-style argument sequence. The positional argument is `filenames`, `nargs='*'`, with help text `Filenames to check.`

**Returns:**
- `0` if every file parses as TOML.
- `1` if any file raises a TOML decode error.

**Behavior:**
- Files are opened in binary mode and parsed with `tomllib`-compatible TOML semantics.
- Only TOML decode errors are handled as validation failures.
- On parse failure, print:
  - `{filename}: {exc}`
- Valid Unicode TOML content must be accepted.

### Component: XML syntax validation

#### Function: `pre_commit_hooks.check_xml.main`

**Import Path:** `from pre_commit_hooks.check_xml import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI-style argument sequence. The positional argument is `filenames`, `nargs='*'`, with help text `XML filenames to check.`

**Returns:**
- `0` if every file parses as XML.
- `1` if any file raises an XML SAX parse exception.

**Behavior:**
- Files are opened in binary mode and parsed using SAX-style XML parsing.
- On parse failure, print:
  - `{filename}: Failed to xml parse ({exc})`

### Component: YAML syntax validation modes

#### Module attribute: `yaml`

**Import Path:** `from pre_commit_hooks.check_yaml import yaml`

The module exports a `yaml` object for safe YAML loading. It must be a `ruamel.yaml.YAML` loader configured for safe loading, usable as `yaml.load(text_stream)` to parse repository YAML such as `.pre-commit-hooks.yaml`.

#### Function: `pre_commit_hooks.check_yaml.main`

**Import Path:** `from pre_commit_hooks.check_yaml import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters / CLI options:**
- `argv`: optional CLI-style argument sequence.
- `-m`, `--multi`, `--allow-multiple-documents`: `store_true`; allow safe validation of YAML streams containing multiple documents.
- `--unsafe`: `store_true`; perform syntax-only parsing instead of safe value loading.
- Positional `filenames`: `nargs='*'`, with help text `Filenames to check.`

**Returns:**
- `0` if every file passes the selected YAML validation mode.
- `1` if any file raises `ruamel.yaml.YAMLError`.

**Behavior:**
- Files are opened as text with `encoding='UTF-8'`.
- Default mode performs safe single-document loading. A multi-document stream is invalid in this mode.
- `--allow-multiple-documents` performs safe validation of all documents in a multi-document stream.
- `--unsafe` performs syntax-only parsing. It accepts YAML extensions or unsafe tags that safe loading would reject, and it accepts multi-document streams even when `--allow-multiple-documents` is not also provided.
- Syntax errors fail in every mode, including `--unsafe`.
- On YAML parse/load failure, print only the `ruamel.yaml` exception text directly; do not add a custom filename prefix.

Helper functions or dispatch structures used to implement these modes are internal; compatibility depends on the observable mode behavior above, not on private helper names.

## Python source quality checks

This ability contains the Python-specific lint hooks: AST syntax validation, debugger statement detection, builtin-constructor-to-literal preference checks, module docstring placement validation, and test-file naming enforcement. The public surface is primarily CLI-style `main(argv=None) -> int` entry points plus two AST visitor classes whose collected finding records are importable.

### Component: AST syntax validation

#### Function: `pre_commit_hooks.check_ast.main`

**Import Path:** `from pre_commit_hooks.check_ast import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI argument sequence. It accepts positional `filenames` with `nargs='*'`.

**Returns:**
- `0` if every file parses with `ast.parse(...)`.
- `1` if any file raises `SyntaxError`.

**Notes (Logic & Behavior):**
- Files are opened in binary mode and parsed from their raw bytes, so Python encoding cookies are honored by `ast.parse`.
- For each syntax failure, output begins with:
  - `{filename}: failed parsing with {platform.python_implementation()} {sys.version.split()[0]}:`
- The formatted traceback is printed after a blank line and each traceback line is indented by four spaces.

### Component: Debugger statement detection

#### Record type: `Debug`

**Import Path:** `from pre_commit_hooks.debug_statement_hook import Debug`

**Signature:**
```python
class Debug(NamedTuple):
    line: int
    col: int
    name: str
    reason: str
```

`Debug` is tuple-comparable / namedtuple-like. The field order is exactly `line`, `col`, `name`, `reason`.

#### Class: `pre_commit_hooks.debug_statement_hook.DebugStatementParser`

**Import Path:** `from pre_commit_hooks.debug_statement_hook import DebugStatementParser`

**Signature:**
```python
class DebugStatementParser(ast.NodeVisitor):
    def __init__(self) -> None: ...
```

**State and Behavior:**
- `breakpoints` is initialized to an empty `list[Debug]` and accumulates findings in AST traversal order.
- Debugger module names are exactly: `bpdb`, `ipdb`, `pdb`, `pdbr`, `pudb`, `pydevd_pycharm`, `q`, `rdb`, `rpdb`, and `wdb`.
- `import <name>` statements are checked alias-by-alias; only aliases whose imported module name is one of the debugger names produce `Debug(line, col, name, 'imported')`.
- `from <module> import ...` is matched by the `module` portion. For example, `from pudb import set_trace` records `Debug(line, col, 'pudb', 'imported')`; imports merely importing a debugger-looking name from another module are not matches.
- Bare `breakpoint()` calls record `Debug(line, col, 'breakpoint', 'called')`. The visitor continues through call children after recording a `breakpoint()` finding, allowing multiple findings in one tree.

#### Function: `pre_commit_hooks.debug_statement_hook.main`

**Import Path:** `from pre_commit_hooks.debug_statement_hook import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI argument sequence. It accepts positional `filenames` with `nargs='*'` and help text `Filenames to run`.

**Returns:**
- Bitwise OR of per-file statuses: `0` if all files parse and contain no debugger findings, otherwise `1`.

**Output and Errors:**
- For each finding, prints:
  - `{filename}:{line}:{col}: {name} {reason}`
- Syntax errors are handled as hook failures. For an unparsable file, it prints `{filename} - Could not parse ast`, then a blank line, then a tab-indented traceback block, then another blank line.
- The visitor methods do not raise custom exceptions; parse failures are handled only while reading/parsing files in the CLI path.

### Component: Builtin literal preference checks

#### Record type: `Call`

**Import Path:** `from pre_commit_hooks.check_builtin_literals import Call`

**Signature:**
```python
class Call(NamedTuple):
    name: str
    line: int
    column: int
```

`Call` is tuple-comparable / namedtuple-like. The field order is exactly `name`, `line`, `column`.

#### Class: `pre_commit_hooks.check_builtin_literals.Visitor`

**Import Path:** `from pre_commit_hooks.check_builtin_literals import Visitor`

**Signature:**
```python
class Visitor(ast.NodeVisitor):
    def __init__(
        self,
        ignore: Sequence[str] | None = None,
        allow_dict_kwargs: bool = True,
    ) -> None: ...
```

**State and Behavior:**
- `builtin_type_calls` is initialized to an empty `list[Call]` and accumulates findings in AST traversal order.
- `ignore` is matched by exact builtin-name strings. Passing names such as `('dict', 'list')` suppresses those names only.
- Checked builtin names and suggested replacements are:
  - `complex` → `0j`
  - `dict` → `{}`
  - `float` → `0.0`
  - `int` → `0`
  - `list` → `[]`
  - `str` → `''`
  - `tuple` → `()`
- Only bare-name calls are considered, such as `list()` or `dict()`. Attribute calls such as `builtins.list()` and other non-name callees are ignored for this rule.
- Calls with positional arguments are allowed, for example `list('abc')` and `int('0')`.
- With default `allow_dict_kwargs=True`, `dict(...)` calls containing keyword arguments are allowed, including `dict(a=1)` and `dict(**mapping)`. With `allow_dict_kwargs=False`, keyword-only `dict(...)` forms are also reported when they have no positional arguments.

#### Function: `pre_commit_hooks.check_builtin_literals.main`

**Import Path:** `from pre_commit_hooks.check_builtin_literals import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI Arguments:**
- Positional `filenames`, `nargs='*'`.
- `--ignore VALUE`: `VALUE` is split on commas exactly as provided; whitespace is not trimmed and names are not otherwise validated.
- Mutually exclusive `--allow-dict-kwargs` and `--no-allow-dict-kwargs`; the default is `allow_dict_kwargs=True`.

**Returns:**
- `0` if no files contain flagged calls.
- `1` if one or more files contain flagged calls. The result is boolean-style aggregation across files, not a count.

**Output and Errors:**
- For each finding, prints:
  - `{filename}:{line}:{column}: replace {name}() with {replacement}`
- Files are parsed with `ast.parse(...)` from binary contents. Invalid Python syntax is not converted into hook-style output; the parse exception, such as `SyntaxError`, propagates.

### Component: Module docstring placement checks

#### Function: `pre_commit_hooks.check_docstring_first.check_docstring_first`

**Import Path:** `from pre_commit_hooks.check_docstring_first import check_docstring_first`

**Signature:**
```python
def check_docstring_first(src: bytes, filename: str = '<unknown>') -> int: ...
```

**Parameters:**
- `src`: Python source bytes.
- `filename`: name used in diagnostics; default is `'<unknown>'`.

**Returns:**
- `0` when the source has no misplaced top-level docstring-like string.
- `1` after printing exactly one diagnostic for the first violation found.

**Notes (Logic & Behavior):**
- Tokenization is byte-based and supports Python source encoding declarations.
- A module docstring candidate is a `tokenize.STRING` token at column `0`.
- Comments, encoding tokens, blank/logical newline tokens, and endmarker tokens are non-code for deciding whether code has already appeared.
- Ordinary string literals inside expressions, such as `x = "foo"`, are not module docstring candidates.
- If a candidate appears after code, it prints:
  - `{filename}:{line}: Module docstring appears after code (code seen on line {first_code_line}).`
- If a second top-level candidate appears, it prints:
  - `{filename}:{line}: Multiple module docstrings (first docstring on line {first_docstring_line}).`

#### Function: `pre_commit_hooks.check_docstring_first.main`

**Import Path:** `from pre_commit_hooks.check_docstring_first import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

Reads each positional filename as bytes, calls `pre_commit_hooks.check_docstring_first.check_docstring_first(contents, filename=filename)`, and returns the bitwise OR of per-file statuses.

### Component: Test module naming enforcement

#### Function: `pre_commit_hooks.tests_should_end_in_test.main`

**Import Path:** `from pre_commit_hooks.tests_should_end_in_test import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI Arguments:**
- Positional `filenames`, `nargs='*'`.
- Mutually exclusive pattern modes:
  - `--pytest` (default): `r'.*_test\.py'`
  - `--pytest-test-first`: `r'test_.*\.py'`
  - `--django` / `--unittest`: both select `r'test.*\.py'`

**Returns:**
- `0` if all provided basenames match the selected policy or are exempt.
- `1` if any filename fails.

**Notes (Logic & Behavior):**
- Matching uses `re.fullmatch` against `os.path.basename(filename)`, so directory components are ignored for pattern matching.
- `__init__.py` and `conftest.py` are always exempt.
- For each failing file, prints:
  - `{filename} does not match pattern "{pattern}"`

## Text normalization fixers

This ability contains the repository’s byte-oriented text hygiene fixers: they trim trailing whitespace, enforce a single terminal newline, remove a UTF-8 byte order marker, and detect or normalize line-ending styles. These are hook/console-script style entry points: they parse CLI-like `argv`, rewrite files in place when appropriate, and generally return `1` when a file was changed or a check-only problem was found, otherwise `0`.

### Component: End-of-file normalization

#### Function: `pre_commit_hooks.end_of_file_fixer.fix_file`

**Import Path**: `from pre_commit_hooks.end_of_file_fixer import fix_file`

**Signature:**
```python
def fix_file(file_obj: IO[bytes]) -> int: ...
```

**Parameters:**
- `file_obj`: a seekable, writable binary file object opened for in-place updates.

**Returns:**
- `0` if the file was already normalized.
- `1` if the file object contents were modified.

**Notes (Logic & Behavior):**
- Empty files are unchanged.
- A non-empty file whose final byte is neither `b'\n'` nor `b'\r'` gets one appended `b'\n'`.
- A file consisting only of newline bytes is truncated to empty.
- If a file already ends in exactly one terminal newline sequence, that sequence is preserved as-is: `b'\n'`, `b'\r\n'`, and `b'\r'` are all valid single terminal styles.
- Extra trailing line terminators are collapsed to one terminal sequence of the existing trailing style, for example repeated LF, CRLF, or CR suffixes become a single LF, CRLF, or CR respectively.

#### Function: `pre_commit_hooks.end_of_file_fixer.main`

**Import Path**: `from pre_commit_hooks.end_of_file_fixer import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI-style argument sequence. The parser accepts positional `filenames` with `nargs='*'`.

**Returns:**
- The bitwise OR of all per-file `fix_file(...)` results: `1` if any file was changed, otherwise `0`.

**Notes (Logic & Behavior):**
- Each filename is opened in binary update mode and passed to `pre_commit_hooks.end_of_file_fixer.fix_file`.
- For every modified file it prints exactly `Fixing {filename}`.

### Component: UTF-8 byte order marker removal

#### Function: `pre_commit_hooks.fix_byte_order_marker.main`

**Import Path**: primary tested form is `from pre_commit_hooks import fix_byte_order_marker`, then access `fix_byte_order_marker.main`; the module is `pre_commit_hooks.fix_byte_order_marker`.

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI-style argument sequence. The parser accepts positional `filenames` with `nargs='*'`.

**Returns:**
- `1` if at least one listed file began with a UTF-8 BOM and was rewritten.
- `0` if no listed file began with a UTF-8 BOM.

**Notes (Logic & Behavior):**
- Detection is byte-based: only the leading byte sequence `b'\xef\xbb\xbf'` triggers rewriting.
- Rewritten files keep their decoded text content while removing the leading BOM; newline characters are preserved during the text read/write round trip.
- For each rewritten file it prints exactly `{filename}: removed byte-order marker`.

### Component: Mixed line-ending detection and normalization

#### Function: `pre_commit_hooks.mixed_line_ending.main`

**Import Path**: `from pre_commit_hooks.mixed_line_ending import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters / CLI options:**
- `argv`: optional CLI-style argument sequence.
- `-f`, `--fix`: one of `auto`, `no`, `cr`, `crlf`, or `lf`; default is `auto`. Invalid values are rejected by `argparse` choices and cause `SystemExit(2)`.
- `filenames`: positional filenames with `nargs='*'`.

**Returns:**
- `1` if check-only mode detects mixed line endings, or if a fix mode rewrites any file.
- `0` if every file already satisfies the selected mode.

**Notes (Logic & Behavior):**
- Recognized ending types are CR (`b'\r'`), CRLF (`b'\r\n'`), and LF (`b'\n'`). Each physical line contributes to at most one ending count; CRLF is treated as its own ending type, not as LF.
- Lines without a recognized terminator do not contribute to ending counts. A file with no recognized line terminators is not mixed and is unchanged in `auto` mode.
- `--fix=no` is check-only mode: it never modifies files. If more than one recognized ending type is present, it prints exactly `{filename}: mixed line endings` and returns failure.
- `--fix=auto` rewrites only when more than one recognized ending type is present. It chooses the most frequent recognized ending; ties prefer LF over CRLF over CR.
- Forced modes `--fix=cr`, `--fix=crlf`, and `--fix=lf` rewrite whenever any recognized line ending in the file differs from the requested target, even if the file is otherwise uniform. Uniform files already using the target are unchanged.
- Normalization preserves each line’s content bytes while replacing recognized line terminators with the chosen target terminator. When a rewrite occurs and the last input line had no terminator, the output ends with the chosen terminator.
- For each rewritten file it prints exactly `{filename}: fixed mixed line endings`.

### Component: Trailing whitespace trimming

#### Function: `pre_commit_hooks.trailing_whitespace_fixer.main`

**Import Path**: `from pre_commit_hooks.trailing_whitespace_fixer import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters / CLI options:**
- `argv`: optional CLI-style argument sequence.
- `--markdown-linebreak-ext`: repeatable option (`action='append'`) accepting `*` or comma-separated extension names; default is `[]`.
- `--no-markdown-linebreak-ext`: deprecated no-op flag. When present, it prints exactly `--no-markdown-linebreak-ext now does nothing!` before file processing and before any extension parser error that follows argument parsing.
- `--chars`: optional string specifying the bytes to strip from line ends. If omitted, Python bytes `rstrip(None)` behavior is used, stripping trailing ASCII whitespace bytes.
- `filenames`: positional filenames with `nargs='*'`.

**Returns:**
- `1` if any file was rewritten.
- `0` if all files were already compliant.

**Raises:**
- `SystemExit(2)` via `argparse` for invalid `--markdown-linebreak-ext` values. The argument must be non-empty. After normalization to exactly one leading dot, any additional `.`, `/`, `\`, or `:` in the remaining extension text is invalid; this catches values such as `--`, `a.b`, `a/b`, and the empty string.

**Notes (Logic & Behavior):**
- Processing is byte-oriented: files are read and written as bytes, and `--chars` is encoded to bytes before being applied with bytewise right-strip semantics. For example, `--chars ' '` strips spaces but not tabs.
- End-of-line style is preserved per line: LF and CRLF terminators remain in their original style, and a file without a final newline does not gain one solely from this hook.
- Markdown extension handling: `*` makes every file eligible for Markdown hard-line-break preservation. Otherwise, each configured extension is lowercased and normalized to one leading dot, and matching uses `os.path.splitext(filename.lower())[1]`.
- In non-Markdown mode, all selected trailing bytes are stripped before the line terminator.
- In Markdown mode, the two-space hard-break rule applies only to non-blank lines whose pre-EOL content ends with at least two literal space bytes. Such lines keep exactly two trailing spaces after other selected trailing bytes are stripped. Whitespace-only lines do not keep two spaces, and tabs are never preserved as part of this Markdown rule.
- For each modified file it prints exactly `Fixing {filename}`.

## Content formatting and ordering

This ability contains deterministic rewriters for repository content: JSON pretty formatting, byte-oriented line sorting, `requirements.txt` / `constraints.txt` normalization, simple top-level YAML block sorting, and conservative Python double-quote-to-single-quote rewriting. These hooks are CLI-style entry points: they parse an optional `argv`, usually rewrite files in place only when needed, and use status `0` for already-normalized input and `1` when input was invalid, differed, or was rewritten.

### Component: Pretty JSON formatting

#### Function: `pre_commit_hooks.pretty_format_json.parse_num_to_int`

**Import Path:** `from pre_commit_hooks.pretty_format_json import parse_num_to_int`

**Signature:**
```python
def parse_num_to_int(s: str) -> int | str: ...
```

Converts strings accepted by `int(...)` to `int` and returns non-numeric strings unchanged. For example, `'0' -> 0`, `'2' -> 2`, while `'\t'` and `'  '` remain strings.

#### Function: `pre_commit_hooks.pretty_format_json.main`

**Import Path:** `from pre_commit_hooks.pretty_format_json import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI options:** `--autofix`; `--indent` using `parse_num_to_int` with default `'2'`; `--no-ensure-ascii`; `--no-sort-keys`; `--top-keys comma,separated,keys`; positional `filenames` with `nargs='*'`.

**Behavior:** Files are read and written as UTF-8 text. The expected content is JSON loaded from the file, then emitted in `json.dumps` style with the selected `indent`, `ensure_ascii=True` unless `--no-ensure-ascii` is passed, default key sorting enabled unless `--no-sort-keys` is passed, and exactly one trailing `\n`. `--top-keys` gives listed object keys precedence in the given order; remaining object keys are sorted only when sorting is enabled. Duplicate JSON object keys are not rejected by this formatter; parsing follows normal JSON object construction semantics.

**Returns and output:** Returns `0` only when every file already matches the expected format. Returns `1` if any file is invalid JSON or differs from expected formatting. Without `--autofix`, differences are printed to stdout as a unified diff and no extra status text is printed; the diff header labels are the supplied filename for both the source and target labels. With `--autofix`, changed files are overwritten and `Fixing file {filename}` is printed. Any `ValueError` while producing formatted JSON is reported as `Input File {json_file} is not a valid JSON, consider using check-json`, and later files are still processed.

### Component: Plain line-based file sorting

#### Function: `pre_commit_hooks.file_contents_sorter.main`

**Import Path:** `from pre_commit_hooks.file_contents_sorter import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI options:** required positional `filenames` with `nargs='+'`; mutually exclusive `--ignore-case` and `--unique`. Supplying both options raises `SystemExit` through `argparse`. The module also exposes status constants `PASS = 0` and `FAIL = 1`.

**Behavior:** Sorting is byte-based. Each kept line has only trailing newline bytes removed before sorting; other leading/trailing spaces remain part of the sortable line. Blank or whitespace-only lines are removed. `--ignore-case` sorts using lowercase byte values. `--unique` deduplicates exact byte lines before sorting. Output uses `\n` line endings and includes a final `\n` when non-empty.

**Returns and output:** Returns `PASS`/`0` when all files already match, `FAIL`/`1` if any file is rewritten. Prints `Sorting {arg}` for each changed file.

### Component: Requirements file normalization

#### Class: `pre_commit_hooks.requirements_txt_fixer.Requirement`

**Import Path:** `from pre_commit_hooks.requirements_txt_fixer import Requirement`

**Signature:**
```python
class Requirement:
    def __init__(self) -> None: ...
    @property
    def name(self) -> bytes: ...
    def __lt__(self, requirement: Requirement) -> bool: ...
    def is_complete(self) -> bool: ...
    def append_value(self, value: bytes) -> None: ...
```

A byte-oriented sortable requirement record. `Requirement()` takes no arguments and initializes public attributes `value: bytes | None` to `None` and `comments: list[bytes]` to `[]`.

- `name` returns a lowercase `bytes` sort key derived from `value`. For VCS-style values containing `#egg=` or `&egg=`, the bytes after that marker are used. Otherwise the key is the first non-whitespace/non-`;` segment, truncated before version comparison operators such as `==`, `===`, `!=`, `~=`, `>`, `>=`, `<`, or `<=`. Accessing `name` when `value is None` raises `AssertionError`.
- `__lt__` sorts a top-of-file separator record whose `value == b'\n'` before normal requirements. Normal requirements sort by `name` case-insensitively because `name` is lowercased bytes. When two records have the same `name`, a record with comments sorts before one without comments so duplicate removal preserves the commented copy.
- `is_complete()` returns true only when `value` is not `None` and the value, after stripping trailing CR/LF bytes, does not end with a backslash. Backslash-continued requirement lines are therefore one logical requirement.
- `append_value(value)` appends bytes to an existing `value` or sets it when currently `None`.

#### Function: `pre_commit_hooks.requirements_txt_fixer.main`

**Import Path:** `from pre_commit_hooks.requirements_txt_fixer import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

Accepts positional `filenames` with `nargs='*'`; filename semantics are conventional, so the same logic applies to any supplied file even though the hook is intended for requirements and constraints files. The module exposes `PASS = 0` and `FAIL = 1`.

**Behavior:** Files are processed as bytes in place. Empty or whitespace-only files are left unchanged. If a non-empty file needs any sorting or cleanup, a missing final newline is added. Requirement entries are sorted by `Requirement.name`, so ordering is case-insensitive and VCS entries with egg names sort by the extracted egg name. The broken Debian-generated entries `pkg-resources==0.0.0` and `pkg_resources==0.0.0` are removed.

Comment lines are lines whose left-stripped bytes start with `#`; blank lines are grouped with the adjacent comment/requirement block rather than discarded. Comments and blanks immediately preceding a requirement move with that requirement. A top-of-file comment block followed by a blank line is preserved before sorted requirements. A leading blank line before the first requirement moves with that first requirement. A trailing comment-only block remains at end of file instead of being sorted upward. Multi-line requirements joined with trailing backslashes are treated as one sortable and deduplicated byte value.

Duplicate removal compares only the requirement `value` bytes after sorting. Because comment-bearing requirements sort first for the same name, an identical duplicate with comments is kept ahead of an uncommented duplicate.

**Returns and output:** Returns `PASS`/`0` if unchanged and `FAIL`/`1` if any file is rewritten. Prints `Sorting {arg}` for each changed file.

### Component: Simple YAML block sorting

This hook targets simple YAML made of top-level blocks separated by blank lines; it is not a general YAML parser.

#### Function: `pre_commit_hooks.sort_simple_yaml.parse_block`

**Import Path:** `from pre_commit_hooks.sort_simple_yaml import parse_block`

```python
def parse_block(lines: list[str], header: bool = False) -> list[str]: ...
```
Consumes and returns one block from the front of `lines`, mutating the input list. With `header=True`, only leading comment lines beginning with `#` are consumed and parsing stops before the first non-comment or blank line. Otherwise lines are consumed until a blank line or the end of the list.

#### Function: `pre_commit_hooks.sort_simple_yaml.parse_blocks`

**Import Path:** `from pre_commit_hooks.sort_simple_yaml import parse_blocks`

```python
def parse_blocks(lines: list[str]) -> list[list[str]]: ...
```
Consumes all non-header blocks from `lines`, skipping blank separators, and empties the input list by mutation.

#### Function: `pre_commit_hooks.sort_simple_yaml.first_key`

**Import Path:** `from pre_commit_hooks.sort_simple_yaml import first_key`

```python
def first_key(lines: list[str]) -> str: ...
```
Returns the first non-comment line as the block sort key. If that line starts with a single or double quote, exactly the leading quote is removed. If no key line exists, returns `''`.

#### Function: `pre_commit_hooks.sort_simple_yaml.sort`

**Import Path:** `from pre_commit_hooks.sort_simple_yaml import sort`

```python
def sort(lines: list[str]) -> list[str]: ...
```
Returns sorted line content without trailing newline characters. It preserves an initial header comment block, sorts remaining blocks by `first_key`, and inserts one blank line between emitted blocks.

#### Function: `pre_commit_hooks.sort_simple_yaml.main`

**Import Path:** `from pre_commit_hooks.sort_simple_yaml import main`

```python
def main(argv: Sequence[str] | None = None) -> int: ...
```
Parses positional `filenames` with `nargs='*'`. For each changed file, line content is compared without trailing newline characters, rewritten output is joined with `\n`, and rewritten files always end with `\n`; original newline style is not preserved. Prints `Fixing file `{filename}`` for each rewrite and returns `1` if any file changed, otherwise `0`.

### Component: Python string quote normalization

#### Function: `pre_commit_hooks.string_fixer.main`

**Import Path:** `from pre_commit_hooks.string_fixer import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

Parses positional `filenames` with `nargs='*'`. Files are read and written as UTF-8 text with `newline=''`, so existing newline style such as CRLF is preserved when rewriting. Tokenization and syntax errors are not caught by `main`; they propagate to the caller. The return code only reflects whether files changed.

The fixer rewrites eligible Python `STRING` tokens from double-quoted form to single-quoted form. Eligibility is token-text based: after an optional alphabetic string prefix and the opening double quote, the token body through the closing quote must contain neither `"` nor `'` characters. Triple-quoted strings, single-quoted strings, and tokens whose body contains either quote character are left unchanged to avoid introducing escapes. Adjacent string tokens are handled independently, so `"foo""bar"` becomes `'foo''bar'`. Continued multi-line string tokens can be rewritten when otherwise eligible. On Python versions with nested f-string tokenization, strings nested inside f-strings are not rewritten.

**Returns and output:** Returns `1` if any file is modified, otherwise `0`. Prints `Fixing strings in {filename}` for each changed file.

## Executable and script metadata checks

This ability provides two complementary hook entry points for shebang/file-mode consistency. `check-executables-have-shebangs` validates candidate executable text files and conditionally falls back to git index modes when `core.fileMode` is disabled, while `check-shebang-scripts-are-executable` always uses git index metadata so shebang-bearing scripts are checked consistently on platforms with unreliable executable bits.

### Component: Shared shebang and git-mode rules

Both hooks use the same observable rules:

- A file has a valid shebang only when its first two bytes are exactly `b'#!'`. Leading whitespace, a leading newline, an empty file, or any other first bytes mean “no valid shebang”. The rest of the line is not validated; examples such as `#!python`, `#!/bin/bash`, and `#!` followed by non-ASCII bytes count as shebangs.
- When evaluating git index modes, a path is executable if any of the last three characters of its git mode is one of `{'1', '3', '5', '7'}`.
- Git-based checks inspect only entries returned by `git ls-files -z --stage -- <paths...>` for the supplied pathspecs. Input paths that are untracked or otherwise absent from that git output are ignored by the git-mode helper.
- Failure diagnostics are written to `stderr`. Paths embedded in suggested shell commands are shell-quoted, equivalent to `shlex.quote(path)`.

### Component: Executable files must have shebangs

This component backs the manifest hook `check-executables-have-shebangs` and console script `check-executables-have-shebangs`. The manifest normally supplies text files already identified as executable (`types: [text, executable]`), but the Python entry point itself treats every filename it receives in filesystem mode as a candidate that must start with `#!`.

#### Function: `pre_commit_hooks.check_executables_have_shebangs.main`

**Import Path**: `from pre_commit_hooks.check_executables_have_shebangs import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI argument sequence. The parser accepts positional `filenames` with `nargs='*'`; when `None`, normal `argparse` command-line behavior applies.

**Returns:**
- `0` when all supplied candidates are acceptable.
- `1` when any supplied candidate is considered executable but lacks a valid shebang.

**Raises:**
- `SystemExit` from `argparse` for parser-level exits.
- Underlying git, filesystem, or subprocess exceptions are not converted into hook status codes.

**Notes (Logic & Behavior):**
- The entry point reads `git config core.fileMode` through the repository’s shared subprocess helper with return-code checking disabled, strips the output, and compares it to the exact string `'false'`.
- If the stripped value is exactly `'false'`, it delegates to `pre_commit_hooks.check_executables_have_shebangs._check_git_filemode`.
- For any other value, including an empty string, it uses the filesystem/caller-selected branch: every filename passed in is opened and must have first bytes `b'#!'`. This branch does not call `os.access` or otherwise determine executability itself.
- For each failure, stderr receives exactly this diagnostic block, with `{path}` in the first line and `{quoted_path}` in shell-command positions:
  ```text
  {path}: marked executable but has no (or invalid) shebang!
    If it isn't supposed to be executable, try: `chmod -x {quoted_path}`
    If on Windows, you may also need to: `git add --chmod=-x {quoted_path}`
    If it is supposed to be executable, double-check its shebang.
  ```

#### Function: `pre_commit_hooks.check_executables_have_shebangs._check_git_filemode`

**Import Path**: `from pre_commit_hooks import check_executables_have_shebangs`; access as `check_executables_have_shebangs._check_git_filemode`

**Signature:**
```python
def _check_git_filemode(paths: Sequence[str]) -> int: ...
```

**Parameters:**
- `paths`: pathspecs/candidate filenames passed to `git ls-files -z --stage --`.

**Returns:**
- `0` if no git-tracked returned entry is both executable and missing a valid shebang.
- `1` if at least one returned git-index entry is executable and missing a valid shebang.

**Notes (Logic & Behavior):**
- This helper is git-index scoped: it evaluates the filenames reported by git, not every string in `paths` directly.
- It uses the shared shebang and executable-mode rules above.
- It emits the same executable-without-shebang stderr diagnostic as `main` for each offending file.
- Filenames with non-ASCII characters must be handled correctly.

### Component: Shebang scripts must be executable

This component backs the manifest hook `check-shebang-scripts-are-executable` and console script `check-shebang-scripts-are-executable`. It enforces the inverse policy: a git-tracked text file that starts with a shebang must be marked executable in the git index.

#### Function: `pre_commit_hooks.check_shebang_scripts_are_executable.main`

**Import Path**: `from pre_commit_hooks.check_shebang_scripts_are_executable import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv`: optional CLI argument sequence. The parser accepts positional `filenames` with `nargs='*'`.

**Returns:**
- `0` when all git-index entries returned for the provided pathspecs are acceptable.
- `1` when at least one returned entry has a shebang but is not marked executable.

**Raises:**
- `SystemExit` from `argparse` for parser-level exits.
- Underlying git, filesystem, or subprocess exceptions are allowed to propagate.

**Notes (Logic & Behavior):**
- Unlike `check-executables-have-shebangs`, this entry point always evaluates through git index metadata by calling `pre_commit_hooks.check_shebang_scripts_are_executable._check_git_filemode` with the parsed filenames.
- Because evaluation is based on `git ls-files -z --stage --`, untracked or unmatched input paths are ignored.
- Executable files without a shebang are not failures for this hook.
- For each failure, stderr receives this diagnostic block; because the message text itself ends with a newline and `print` adds another, the output has a blank line after the final sentence:
  ```text
  {path}: has a shebang but is not marked executable!
    If it is supposed to be executable, try: `chmod +x {quoted_path}`
    If on Windows, you may also need to: `git add --chmod=+x {quoted_path}`
    If it is not supposed to be executable, double-check its shebang is wanted.

  ```

#### Function: `pre_commit_hooks.check_shebang_scripts_are_executable._check_git_filemode`

**Import Path**: `from pre_commit_hooks.check_shebang_scripts_are_executable import _check_git_filemode`

**Signature:**
```python
def _check_git_filemode(paths: Sequence[str]) -> int: ...
```

**Parameters:**
- `paths`: pathspecs/candidate filenames passed through to the git-index query.

**Returns:**
- `0` if every returned git-index entry either lacks a shebang or is executable.
- `1` if any returned git-index entry has first bytes `b'#!'` and is not executable according to the shared git-mode rule.

**Notes (Logic & Behavior):**
- This helper inspects only the git-tracked entries returned by the pathspec query, not all raw input strings.
- It uses the same shebang detection and executable-mode interpretation as `pre_commit_hooks.check_executables_have_shebangs._check_git_filemode`.
- It emits the shebang-without-executable stderr diagnostic shown above for each offending file, including correct handling of non-ASCII filenames.

## Repository state and merge safety checks

This ability contains git-state-aware hooks that prevent risky commits: oversized staged additions, case-insensitive path collisions, unresolved merge-conflict markers during merge-like states, and direct commits to protected branch names or branch-name patterns.

### Component: Large staged-file enforcement

#### Function: `pre_commit_hooks.check_added_large_files.find_large_added_files`

**Import Path**: `from pre_commit_hooks.check_added_large_files import find_large_added_files`

**Signature:**
```python
def find_large_added_files(
    filenames: Sequence[str],
    maxkb: int,
    *,
    enforce_all: bool = False,
) -> int: ...
```

**Behavior:**
- Returns `0` when no checked file exceeds `maxkb`; returns `1` if at least one checked file is too large.
- In default mode, the checked scope is `set(filenames)` intersected with the staged-added paths reported by git. A large file staged for addition but not present in `filenames` is not checked.
- With `enforce_all=True`, all listed filenames are checked regardless of staged-added status.
- Any candidate path that git attributes report as using `filter=lfs` is exempt from size enforcement, including `enforce_all` mode and moved/renamed paths whose current path is LFS-tracked.
- File size is reported in kilobytes as a rounded-up integer; for example, any non-empty file smaller than 1024 bytes counts as `1 KB`.
- For each violation it prints exactly: `{filename} ({kb} KB) exceeds {maxkb} KB.`

**Raises / propagation:** unexpected git attribute failures, staged-file query failures, and filesystem errors from statting a checked path are not converted into hook failures; they propagate as the underlying exception type, such as `subprocess.CalledProcessError`, `pre_commit_hooks.util.CalledProcessError`, `FileNotFoundError`, or another `OSError`.

#### Function: `pre_commit_hooks.check_added_large_files.main`

**Import Path**: `from pre_commit_hooks.check_added_large_files import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI contract:**
- Positional `filenames`, `nargs='*'`.
- `--enforce-all`, boolean flag.
- `--maxkb`, integer option, default `500`.

`main` parses arguments and delegates to `pre_commit_hooks.check_added_large_files.find_large_added_files`. An empty argument sequence such as `main(argv=[])` returns `0` when there is nothing to check.

### Component: Case-insensitive path conflict detection

#### Function: `pre_commit_hooks.check_case_conflict.parents`

**Import Path**: `from pre_commit_hooks.check_case_conflict import parents`

**Signature:**
```python
def parents(file: str) -> Iterator[str]: ...
```

Yields parent directory paths for a slash-separated repository path, deepest first. It is based on `/` separators rather than OS-native path parsing: `parents('a')` yields nothing, `parents('a/b')` yields `a`, and `parents('a/b/c')` yields `a/b` then `a`.

#### Function: `pre_commit_hooks.check_case_conflict.find_conflicting_filenames`

**Import Path**: `from pre_commit_hooks.check_case_conflict import find_conflicting_filenames`

**Signature:**
```python
def find_conflicting_filenames(filenames: Sequence[str]) -> int: ...
```

**Behavior:**
- Returns `0` if no conflict is found; returns `1` if any path would collide on a case-insensitive filesystem.
- The comparison includes tracked repository paths from `git ls-files` and their parent directories.
- The “relevant” side is `set(filenames) | added_files()` plus parent directories. These relevant paths are removed from the tracked-path set before comparison, preventing a path from conflicting with itself by exact spelling.
- Conflicts are detected both between relevant paths and existing tracked paths, and among relevant paths themselves when two original spellings share the same lowercase form.
- Directory/file conflicts are included because parent directories are part of both sides.
- For every original spelling whose lowercase form participates in a conflict, it prints `Case-insensitivity conflict found: {filename}`. Printed filenames are sorted lexicographically by their original spelling, so both sides of a conflict such as `F.py` and `f.py` may be reported.

**Raises / propagation:** git command failures from `git ls-files` or staged-added-file discovery propagate via `pre_commit_hooks.util.CalledProcessError`.

#### Function: `pre_commit_hooks.check_case_conflict.main`

**Import Path**: `from pre_commit_hooks.check_case_conflict import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

Parses positional `filenames` with `nargs='*'` and returns `pre_commit_hooks.check_case_conflict.find_conflicting_filenames(args.filenames)`.

### Component: Merge-conflict marker detection gated by repository state

#### Function: `pre_commit_hooks.check_merge_conflict.main`

**Import Path**: `from pre_commit_hooks.check_merge_conflict import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI contract:**
- Positional `filenames`, `nargs='*'`.
- `--assume-in-merge`, boolean flag.

**Behavior:**
- The hook considers the repository to be in a merge-like state only when the active git dir contains `MERGE_MSG` and at least one of `MERGE_HEAD`, `rebase-apply`, or `rebase-merge`.
- Merge-state detection uses the active git directory, so linked worktree git dirs are handled. Git-dir detection failures, including running where `git rev-parse --git-dir` fails, propagate as `pre_commit_hooks.util.CalledProcessError`.
- Scanning proceeds when the repository is in that merge-like state or `--assume-in-merge` is supplied. Otherwise it returns `0` without inspecting file contents.
- Files are scanned as raw bytes line-by-line; there is no separate binary-file detection.
- A line is flagged when it starts with one of these byte prefixes: `b'<<<<<<< '`, `b'======= '`, `b'=======\r\n'`, `b'=======\n'`, or `b'>>>>>>> '`. Commented marker-looking text such as `# =======` is not flagged.
- Scanning continues through the entire file and emits one diagnostic per matching marker line.
- Each diagnostic is printed as `{filename}:{line_number}: Merge conflict string {marker!r} found`, where `{marker}` is the stripped decoded marker prefix, for example `f1:3: Merge conflict string '=======' found`.
- Returns `1` if any marker is found, otherwise `0`.

### Component: Protected-branch commit blocking

#### Function: `pre_commit_hooks.no_commit_to_branch.is_on_branch`

**Import Path**: `from pre_commit_hooks.no_commit_to_branch import is_on_branch`

**Signature:**
```python
def is_on_branch(
    protected: AbstractSet[str],
    patterns: AbstractSet[str] = frozenset(),
) -> bool: ...
```

**Behavior:**
- Reads the current symbolic `HEAD` branch and strips the `refs/heads/` prefix while preserving multi-segment branch names such as `another/branch`.
- Returns `True` if the branch name exactly appears in `protected`.
- Otherwise returns `True` if any regex in `patterns` matches the branch name using `re.match` semantics: matching is from the start of the branch name unless the pattern itself changes that behavior.
- Returns `False` for non-matching branches.
- If branch lookup raises `pre_commit_hooks.util.CalledProcessError`, such as in detached-HEAD state, it returns `False`.

#### Function: `pre_commit_hooks.no_commit_to_branch.main`

**Import Path**: `from pre_commit_hooks.no_commit_to_branch import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI contract:**
- `-b` / `--branch`, `action='append'`, may be supplied multiple times.
- `-p` / `--pattern`, `action='append'`, may be supplied multiple times.

If no branch options are supplied, the protected exact branch set defaults to `frozenset(('master', 'main'))`. If no pattern options are supplied, the pattern set defaults to an empty `frozenset()`. The function accepts any argparse-compatible sequence, including an empty tuple `main(())`, and returns `int(pre_commit_hooks.no_commit_to_branch.is_on_branch(protected, patterns))`: `1` on a protected branch, `0` otherwise.

Internal helpers used for lowercase sets, directory collection, merge-state probing, LFS filtering, and staged-file discovery are supporting details for these public entry points rather than separate documented APIs for this ability.

## Link, path, and symlink integrity checks

This ability covers repository-reference checks for symlinks, GitHub-style links, and Windows-incompatible paths: Python hook entry points detect broken symlinks, staged symlinks accidentally converted to regular files, and non-permalink VCS links, while the hook manifest provides a fail-language filename policy for Windows-illegal names.

### Component: Broken symlink detection

#### Function: `pre_commit_hooks.check_symlinks.main`

**Import Path**: `from pre_commit_hooks.check_symlinks import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI contract:** parses positional `filenames` with `nargs='*'`.

**Returns:**
- `0` if every supplied path is either not a symlink or is a symlink whose target exists.
- `1` if any supplied path is a symlink whose target does not exist.

**Notes (Logic & Behavior):**
- A path fails only when `os.path.islink(filename)` is true and `os.path.exists(filename)` is false.
- For each failure, print exactly: `{filename}: Broken symlink`.
- Normal files are ignored. Existing-target symlinks pass. The manifest exposes this as hook id `check-symlinks` with `types: [symlink]`.

### Component: Destroyed symlink detection

This component detects a different failure mode from broken symlinks: a tracked symlink has been staged as a regular file whose contents still look like the original symlink target, which commonly happens on systems or checkouts without symlink support.

#### Function: `pre_commit_hooks.destroyed_symlinks.find_destroyed_symlinks`

**Import Path**: `from pre_commit_hooks.destroyed_symlinks import find_destroyed_symlinks`

**Signature:**
```python
def find_destroyed_symlinks(files: Sequence[str]) -> list[str]: ...
```

**Parameters:**
- `files`: repository-relative paths to inspect. Only these paths are considered.

**Returns:**
- A `list[str]` of paths detected as destroyed symlinks.
- Returns `[]` immediately for an empty `files` sequence.

**Notes (Logic & Behavior):**
- Detection is based on git index state for tracked files: a path is considered destroyed when it was a symlink in `HEAD`, is staged as a non-symlink and non-deletion, and the staged blob content still corresponds to the old symlink target.
- The comparison tolerates the common case where another fixer has only added a trailing newline or CRLF-style line ending to the target text.
- Ordinary file changes, renames unrelated to the symlink path, deletions, and staged contents that no longer match the old symlink target are not reported.

#### Function: `pre_commit_hooks.destroyed_symlinks.main`

**Import Path**: `from pre_commit_hooks.destroyed_symlinks import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI contract:** parses positional `filenames` with `nargs='*'` and checks them via `pre_commit_hooks.destroyed_symlinks.find_destroyed_symlinks`.

**Returns:**
- `0` when no destroyed symlinks are found.
- `1` when one or more destroyed symlinks are found.

**Output on failure:**
For detected paths, print this structure, with one bullet per path and the reset command containing the detected paths shell-quoted as needed:
```text
Destroyed symlinks:
- {path}
You should unstage affected files:
	git reset HEAD -- {paths}
And retry commit. As a long term solution you may try to explicitly tell git that your environment does not support symlinks:
	git config core.symlinks false
```

The manifest exposes this as hook id `destroyed-symlinks` with entry `destroyed-symlinks`, `types: [file]`, and stages `[pre-commit, pre-push, manual]`.

### Component: VCS permalink enforcement

#### Function: `pre_commit_hooks.check_vcs_permalinks.main`

**Import Path**: `from pre_commit_hooks.check_vcs_permalinks import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI options:**
- Positional `filenames` with `nargs='*'`.
- `--additional-github-domain DOMAIN`: `action='append'`, stored as `additional_github_domains`, with `github.com` included by default. Repeating the option appends additional GitHub-like domains to check.

**Returns:**
- `0` if no non-permalink line-anchored blob links are found.
- `1` if at least one offending link is found.

**Notes (Logic & Behavior):**
- Files are scanned as raw byte lines; file contents are not decoded as text for matching.
- For each configured domain, the hook flags matching substrings of the form `https://{domain}/{owner}/{repo}/blob/{ref}/{path}#L<number>` where:
  - `{owner}` and `{repo}` each contain no slash or space;
  - `{ref}` is a single path segment containing no `/`, `.`, or space;
  - `{ref}` is not a 4-to-64-character hexadecimal value followed by `/`;
  - `{path}` contains no space before the `#L<number>` line anchor.
- Links without a `#L...` line anchor are ignored. Commit-hash refs such as `649e6` and tag-like refs containing a dot such as `1.0.0` are ignored by the matching rule.
- For every offending input line, output consists of a text prefix followed by the original raw line bytes, preserving the line’s existing newline exactly:
  - `{filename}:{line_number}:{original_line}`
- If any violations were found, print a blank line and then exactly:
```text
Non-permanent github link detected.
On any page on github press [y] to load a permalink.
```

### Component: Manifest-only Windows filename policy

**Manifest hook id:** `check-illegal-windows-names`

This hook has no Python callable API. It is declared in `.pre-commit-hooks.yaml` with `language: fail`, entry text `Illegal Windows filenames detected`, and a `files` regular expression that is the effective public contract.

The regex is case-insensitive and rejects paths containing any of these categories:
- A path component whose basename is one of `CON`, `PRN`, `AUX`, or `NUL`, optionally followed by an extension or a path separator.
- A path component whose basename is `COM` or `LPT` followed by a single ASCII digit (`0`-`9`) or superscript digit `¹`, `²`, or `³`, optionally followed by an extension or path separator.
- Any forbidden Windows filename character: `<`, `>`, `:`, `"`, `\`, `|`, `?`, `*`, or any control character in `\x00` through `\x1F`.
- Any intermediate path component ending with `.` or whitespace.
- Any final path component ending with `.` or whitespace.

Allowed names therefore include ordinary paths such as `README.md`, extensions like `foo.aux`, names such as `com.dat` without the required digit after `COM`, and names with spaces that do not end a path component.

## Secret and credential leak detection

This ability provides two filename-driven leak-prevention hooks. `detect-aws-credentials` scans the files passed to it for AWS secret values discovered from standard AWS/Boto configuration sources and environment variables, while `detect-private-key` scans the passed files for private-key header markers. These hooks do not query git state themselves; pre-commit supplies the relevant candidate filenames.

### Component: AWS credential matching

The AWS hook is exposed as the console script `detect-aws-credentials` and the hook id `detect-aws-credentials`. It builds a deduplicated set of configured secret values and considers a file a match when its raw bytes contain an encoded secret as a contiguous byte substring.

#### Function: `pre_commit_hooks.detect_aws_credentials.get_aws_cred_files_from_env`

**Import Path:** `from pre_commit_hooks.detect_aws_credentials import get_aws_cred_files_from_env`

**Signature:**
```python
def get_aws_cred_files_from_env() -> set[str]: ...
```

**Returns:**
- A `set[str]` of credential/config file paths from environment variables.

**Notes (Logic & Behavior):**
- Recognized variables are exactly `AWS_CONFIG_FILE`, `AWS_CREDENTIAL_FILE`, `AWS_SHARED_CREDENTIALS_FILE`, and `BOTO_CONFIG`.
- Inclusion is based on presence in `os.environ`; a present variable with an empty string value contributes `''`.
- Unrecognized environment variables are ignored, and duplicate path values collapse through the set return type.

#### Function: `pre_commit_hooks.detect_aws_credentials.get_aws_secrets_from_env`

**Import Path:** `from pre_commit_hooks.detect_aws_credentials import get_aws_secrets_from_env`

**Signature:**
```python
def get_aws_secrets_from_env() -> set[str]: ...
```

**Returns:**
- A `set[str]` containing non-empty AWS secret values from the process environment.

**Notes (Logic & Behavior):**
- Recognized variables are exactly `AWS_SECRET_ACCESS_KEY`, `AWS_SECURITY_TOKEN`, and `AWS_SESSION_TOKEN`.
- Empty-string or otherwise falsey environment values are ignored; unrelated variables are ignored.

#### Function: `pre_commit_hooks.detect_aws_credentials.get_aws_secrets_from_file`

**Import Path:** `from pre_commit_hooks.detect_aws_credentials import get_aws_secrets_from_file`

**Signature:**
```python
def get_aws_secrets_from_file(credentials_file: str) -> set[str]: ...
```

**Parameters:**
- `credentials_file`: path to an INI-style AWS/Boto credentials file. `~` is expanded before checking the path.

**Returns:**
- A `set[str]` of stripped, non-empty secret values found in all sections.

**Notes (Logic & Behavior):**
- If the expanded path does not exist, returns `set()`.
- The file is read as an INI file through `configparser.ConfigParser.read(...)`. A `configparser.MissingSectionHeaderError` is treated as “no secrets” and returns `set()`.
- In every section, the supported option names are `aws_secret_access_key`, `aws_security_token`, and `aws_session_token`.
- Option-name matching follows `ConfigParser` behavior, so these option names are matched case-insensitively.
- Values are stripped with `.strip()`; whitespace-only values are ignored. Missing options are skipped.

#### Function: `pre_commit_hooks.detect_aws_credentials.main`

**Import Path:** `from pre_commit_hooks.detect_aws_credentials import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI arguments:**
- Positional `filenames`, `nargs='+'`, help text `Filenames to run`. At least one filename is required; omitting it is an `argparse` usage error and raises `SystemExit(2)`.
- `--credentials-file`, destination `credentials_file`, `action='append'`. It may be supplied multiple times and appends to the default credential-file list: `~/.aws/config`, `~/.aws/credentials`, `/etc/boto.cfg`, and `~/.boto`.
- `--allow-missing-credentials`, destination `allow_missing_credentials`, `store_true`.

**Returns:**
- `0` when credentials are discoverable and no provided file contains any discovered secret.
- `1` when at least one provided file contains at least one discovered secret.
- `2` when no secrets are discoverable from configured files or environment variables and `--allow-missing-credentials` is not supplied.

**Notes (Logic & Behavior):**
- The credential files consulted are the set union of the default/additional `--credentials-file` values and `pre_commit_hooks.detect_aws_credentials.get_aws_cred_files_from_env()`.
- Secret values are the set union of `pre_commit_hooks.detect_aws_credentials.get_aws_secrets_from_file(...)` for each credential file and `pre_commit_hooks.detect_aws_credentials.get_aws_secrets_from_env()`.
- All provided files are scanned against all discovered secrets. Output is one stdout line per matched `(filename, discovered secret)` pair, so a single file containing multiple discovered secrets produces multiple lines.
- Findings are accumulated while scanning filenames in input order; the relative order of multiple secrets from a set is not a stable API.
- Match output format is exactly `AWS secret found in {filename}: {key}`.
- The reported `{key}` is the decoded secret’s first four characters padded on the right with `*` via `ljust(28, '*')`, yielding a 28-character display token for normal secrets.
- If no secrets are discovered and missing credentials are not allowed, this exact message is printed to stdout, followed by the normal trailing newline from `print`, before returning `2`:
  ```text
  No AWS keys were found in the configured credential files and environment variables.
  Please ensure you have the correct setting for --credentials-file
  ```
- If no secrets are discovered and `--allow-missing-credentials` is present, the function returns `0` without scanning file contents.

### Component: Private key header detection

The private-key hook is exposed as the console script `detect-private-key` and the hook id `detect-private-key`. It scans raw file bytes for known private-key marker substrings and reports every matching filename.

#### Function: `pre_commit_hooks.detect_private_key.main`

**Import Path:** `from pre_commit_hooks.detect_private_key import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI arguments:**
- Positional `filenames`, `nargs='*'`, help text `Filenames to check`.

**Returns:**
- `0` if no provided file contains a blacklisted marker, including the case where no filenames are provided.
- `1` if any provided file contains a blacklisted marker.

**Notes (Logic & Behavior):**
- Files are opened and scanned in binary mode.
- The blacklist contains these byte markers:
  - `BEGIN RSA PRIVATE KEY`
  - `BEGIN DSA PRIVATE KEY`
  - `BEGIN EC PRIVATE KEY`
  - `BEGIN OPENSSH PRIVATE KEY`
  - `BEGIN PRIVATE KEY`
  - `PuTTY-User-Key-File-2`
  - `BEGIN SSH2 ENCRYPTED PRIVATE KEY`
  - `BEGIN PGP PRIVATE KEY BLOCK`
  - `BEGIN ENCRYPTED PRIVATE KEY`
  - `BEGIN OpenVPN Static key V1`
- A file matches when any marker appears as a byte substring; for example PEM wrappers containing `-----BEGIN RSA PRIVATE KEY-----` are flagged.
- The hook scans all provided files, accumulates all matching filenames, prints `Private key found: {filename}` once for each matching file to stdout, and then returns `1` if any were found.
- Public-key strings such as `ssh-rsa DATA` or `ssh-dsa DATA`, and arbitrary binary data without a blacklisted marker, are not flagged.

## Submodule policy enforcement

This ability blocks newly introduced git submodules while allowing repositories to keep existing ones during migration. The Python hook entry point inspects git diff metadata for added directory entries rather than reading file contents or relying on `.gitmodules`.

### Component: `forbid-new-submodules` hook entry point

#### Function: `main`

**Import Path**: `from pre_commit_hooks.forbid_new_submodules import main`

**Hook manifest / console wiring:** `.pre-commit-hooks.yaml` publishes hook id `forbid-new-submodules` with `entry: forbid-new-submodules`, `language: python`, and `types: [directory]`; packaging maps the console script `forbid-new-submodules` to `pre_commit_hooks.forbid_new_submodules:main`.

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**CLI arguments:**
- `argv`: optional CLI-style argument sequence. When `None`, normal `argparse` command-line handling is used.
- The parser defines exactly one positional argument group, `filenames`, with `nargs='*'`.
- There are no hook-specific flags or options.

**Returns:**
- `0` when no supplied path is reported by git as a newly added submodule.
- `1` when one or more supplied paths are newly added submodules.

**Raises / propagation:**
- Invalid CLI syntax is handled by `argparse` in the usual way, including `SystemExit`.
- Unexpected failures from the underlying `git diff` command are not caught by `main`; they propagate to the caller.

**Diff selection and path filtering:**
- The hook uses a pre-push-style revision range only when **both** environment variables `PRE_COMMIT_FROM_REF` and `PRE_COMMIT_TO_REF` are present. In that case the diff argument is the three-dot range `<PRE_COMMIT_FROM_REF>...<PRE_COMMIT_TO_REF>`.
- If either environment variable is missing, it falls back to checking the staged index with `--staged`.
- The git command contract is:
  ```text
  git diff --diff-filter=A --raw <diff_arg> -- <filenames...>
  ```
  where `<diff_arg>` is either `--staged` or the three-dot revision range above.
- The `--` separator is part of the command contract, and all parsed filenames are passed after it as pathspec filters. With an empty filename list, the command is still run with `--` and no following paths rather than being skipped.
- Only added entries are considered. Existing submodules, modified submodules, and unrelated paths are not failures unless they appear in git’s added-entry raw diff output for the requested pathspecs.

**Submodule detection:**
- The hook reads git raw diff records and treats an entry as a submodule when the new file mode is exactly `160000`, git’s mode for submodule entries.
- Detection is independent of whether `.gitmodules` was updated; directly adding a nested git repository and using `git submodule add` are both rejected when they produce an added `160000` entry.

**User-visible output:**
- For each offending raw diff entry, in the order returned by `git diff`, the hook prints:
  ```text
  {filename}: new submodule introduced
  ```
- If at least one offending path was printed, the hook then prints one shared guidance block, exactly once after all per-path messages:
  ```text

  This commit introduces new submodules.
  Did you unintentionally `git add .`?
  To fix: git rm {thesubmodule}  # no trailing slash
  Also check .gitmodules
  ```
- The remediation line contains the literal text `{thesubmodule}`; it is not replaced with the detected filename.

### Component: related manifest-only policy

The repository also declares `forbid-submodules`, but that is a separate manifest-only `language: fail` hook with entry text `submodules are not allowed in this repository:`. Use `forbid-new-submodules` to block only newly added submodules; use `forbid-submodules` when any submodule path should be rejected by policy.

Implement the Python repository from scratch in `/workspace/sceptre-file-resolver` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`sceptre-file-resolver` is a small Python plugin package for [Sceptre](https://github.com/sceptre/sceptre) that adds a `!file` resolver to stack configuration. Its purpose is to let Sceptre templates pull in external file content at resolution time, so configuration values and `sceptre_user_data` can be sourced from local files or remote HTTP(S) URLs instead of being embedded directly in YAML.

The repository is primarily a Sceptre extension rather than a standalone application. Users interact with it through Sceptre's resolver interface: after the package is installed, the resolver is registered via the `sceptre.resolvers` entry point and invoked from stack config as `!file <path-or-url>`. The resolver reads the referenced content and returns either raw text or a parsed Python object based on the source extension, allowing `.json`, `.yaml`, and `.yml` inputs to flow into Sceptre as structured data.

Major workflows include:
- **Resolver registration for Sceptre**: exposes the `File` resolver class under the `!file` name through Python package entry points.
- **Content retrieval**: accepts a single file path or URL argument and dispatches to local filesystem reads or HTTP(S) downloads.
- **Type-aware decoding**: returns plain strings for untyped files, JSON objects for `.json`, and YAML-loaded objects for `.yaml`/`.yml` sources.
- **Failure surfacing during stack resolution**: propagates missing arguments, file access problems, HTTP errors, and parsing failures so invalid inputs stop a Sceptre run clearly.

## Sceptre file resolver integration

This package adds a Sceptre resolver named `file`, enabling stack configuration to use the YAML tag `!file <path-or-url>`. The integration contract is the installed package entry point plus the `File` resolver class that Sceptre imports and invokes.

### Component: Sceptre plugin registration

Installing the distribution named `sceptre-file-resolver` must publish a resolver entry point for Sceptre discovery.

**Packaging contract:**
- Distribution/install name: `sceptre-file-resolver`
- Entry point group: `sceptre.resolvers`
- Entry point mapping: `file=resolver.file:File`
- Resulting Sceptre tag name: `!file`

Sceptre uses the entry point name `file` to resolve YAML values such as `!file tags/departments.json` or `!file https://example.com/data.yaml` to the resolver class `resolver.file.File` after the package is installed.

### Component: Resolver class exposed to Sceptre

**Import Path:** `from resolver.file import File`

#### Class: `File`

`File` is the concrete resolver class for the `!file` tag. It must subclass `sceptre.resolvers.Resolver` so that Sceptre can instantiate it using normal resolver construction semantics and so that the resolver argument is available through the inherited `self.argument` attribute.

**Signature:**
```python
class File(Resolver):
    def __init__(self, *args, **kwargs): ...
    def resolve(self): ...
```

**Constructor contract:**
- Accepts arbitrary positional and keyword arguments compatible with `sceptre.resolvers.Resolver`.
- Does not require any resolver-specific constructor parameter beyond those accepted by the Sceptre base class.
- The file reference is consumed from `self.argument`, commonly supplied by Sceptre from the text following `!file`.

#### Method: `File.resolve`

**Signature:**
```python
def resolve(self): ...
```

**Behavior:**
- Reads the source reference from `self.argument`; no method argument is accepted.
- If `self.argument` is falsy, raises `ValueError` with the exact message:
  ```text
  Missing argument: path or URL reference to a file
  ```
- For non-empty arguments beginning with `https` or `http`, routes resolution to the remote-content branch.
- For all other non-empty arguments, routes resolution to the local-file branch.
- Returns the selected branch result unchanged. The resolver must not wrap parsed objects, coerce all outputs to strings, or otherwise post-process the loader result.

**Returns:**
- The content resolved from the referenced source. Depending on the file extension and source type, this may be raw text or a parsed JSON/YAML Python value; the detailed parsing rules belong to the loading/parsing abilities.

**Raises:**
- `ValueError` with the exact missing-argument message above when `self.argument` is `None`, an empty string, or otherwise falsy.
- Any exception raised by the selected local or remote content branch is allowed to propagate unchanged.

### Component: Supporting content branches

`File.resolve()` is the public integration boundary; its branch targets are supporting implementation details for this ability:
- `get_local_content` handles local filesystem references and supplies the result for arguments that do not start with `http` or `https`.
- `get_url_content` handles HTTP(S) references and supplies the result for arguments that start with `http` or `https`.

Their exact loading, parsing, and error-propagation behavior is covered by the dedicated local-file, remote-URL, structured-parsing, and invalid-source abilities. For integration purposes, the important invariant is that `File.resolve()` only validates presence, chooses the branch, and returns that branch's value unchanged.

## Resolver argument dispatch

This ability covers the routing step for the `!file` resolver: the resolver receives one configured path-or-URL argument, rejects missing input, and chooses either local-content loading or remote HTTP(S) loading based only on the beginning of that argument.

### Component: Public resolver class

**Import Path**: `from resolver.file import File`

#### Class: `resolver.file.File`

`resolver.file.File` is the concrete Sceptre resolver class used for file resolution. It subclasses `sceptre.resolvers.Resolver` and relies on the base resolver initialization to store the configured resolver argument on `self.argument`.

**Signature:**
```python
class File(Resolver):
    def __init__(self, *args: object, **kwargs: object) -> None: ...
```

**Constructor contract:**
- `File` must remain constructible with arbitrary positional and keyword arguments accepted by `sceptre.resolvers.Resolver`.
- In particular, callers may instantiate it with `argument=...`; `File` does not replace this with a custom `path` parameter or any other resolver-specific constructor API.
- The constructor adds no dispatch behavior of its own; compatibility depends on forwarding initialization to the base resolver so `self.argument` is available to `resolver.file.File.resolve`.

### Component: Resolve-time argument validation and dispatch

#### Method: `resolver.file.File.resolve`

**Signature:**
```python
def resolve(self) -> object: ...
```

**Input source:**
- `resolve()` takes no explicit path parameter.
- It reads the resolver input from `self.argument` and uses that stored value as-is.
- The expected value is a string path or URL. The method does not trim whitespace, coerce non-strings, parse URL schemes, expand filesystem paths, or otherwise normalize the value before validation and dispatch.

**Validation:**
- If `self.argument` is falsy, raise `ValueError` with exactly this message:
  ```text
  Missing argument: path or URL reference to a file
  ```
- This is a generic truthiness check: values such as `None` and `""` are missing; whitespace-only strings are not treated specially by the dispatch layer.

**Dispatch rule:**
- After the missing-argument check, the same unmodified argument value is matched by prefix.
- If the value starts with `https` or starts with `http`, route it to the remote URL loading path.
- Every other non-falsy value is routed to the local filesystem loading path.
- The prefix comparison is case-sensitive and string-based; there is no scheme parsing at this layer.

**Returns:**
- Returns exactly the selected loader’s return value, unchanged.
- The dispatch method must not stringify, copy, wrap, re-parse, or otherwise post-process the selected branch result.
- Depending on the selected loader and file extension, the returned value may be raw text or a parsed JSON/YAML Python object; the detailed parsing contract belongs to the local and remote loading components.

**Raises:**
- `ValueError("Missing argument: path or URL reference to a file")` for any falsy resolver argument.
- Exceptions raised by the selected local or remote loading path propagate unchanged. `resolve()` does not catch, wrap, translate, or replace downstream filesystem, HTTP, or parsing failures.

### Component: Supporting dispatch targets

The dispatch layer depends on two supporting loading paths: one for local filesystem sources and one for URL sources. For this ability, their required role is limited to accepting the original argument value chosen by `resolver.file.File.resolve` and producing the value that `resolve()` returns verbatim. Their detailed file-reading, HTTP, parsing, and error behavior is specified by the loading and error-propagation abilities rather than by the dispatch API itself.

## Local file content loading

This ability is the local-filesystem branch of the `!file` resolver: for any configured source that is not routed as HTTP(S), the resolver reads a local text file and returns either the raw file text or a structured Python value selected by the file extension.

### Component: Resolver surface for local files

**Import Path**: `from resolver.file import File`

#### Class: `resolver.file.File`

**Signature:**
```python
class File(Resolver):
    def __init__(self, *args, **kwargs): ...
    def resolve(self): ...
```

**Role:**
`File` is the Sceptre resolver class for `!file`. Its constructor adds no local-file-specific parameters; it delegates initialization to `sceptre.resolvers.Resolver`. `resolve()` reads the resolver input from instance state as `self.argument`, whether that value was supplied during base resolver initialization or assigned before resolution.

##### Method: `resolve`

**Signature:**
```python
def resolve(self): ...
```

**Local-branch behavior:**
- If `self.argument` is falsy, `resolve()` raises `ValueError` with the exact message:
  ```text
  Missing argument: path or URL reference to a file
  ```
- Otherwise, the argument is treated as a local filesystem path whenever it does **not** start with the lowercase prefixes `"https"` or `"http"`.
- No path normalization, URI parsing, scheme validation, or alternate-scheme handling occurs before the local read is attempted. Values such as ordinary relative paths, absolute paths, paths with no extension, and non-HTTP URI-looking strings all enter the local-file branch unless they match the HTTP prefix rule.
- The method returns the local loader's result unchanged.

**Returns:**
- `str` for unstructured local files and for empty files.
- A Python object decoded from JSON or YAML for non-empty files whose extension exactly matches one of the structured extensions described below.

**Raises:**
- `ValueError` for missing or empty resolver arguments, with the exact message shown above.
- Local filesystem, type, JSON decoding, and YAML loading exceptions from the local-loading step are not wrapped or translated.

### Component: Local file read and extension-based conversion

A supporting helper named `get_local_content` implements the local read used by `File.resolve()`. It should be compatible with the resolver behavior below, but the public workflow for this ability is the `File.resolve()` local branch.

**Local read contract:**
- The local source is opened in text mode equivalent to `open(path, "r")`, and the full text content is read.
- File access errors from opening or reading the path propagate as the underlying `EnvironmentError`/`IOError` family.
- `TypeError` from an invalid path value also propagates unchanged.

**Extension conversion rules:**
- Conversion is based on the file path's extension, not on content sniffing.
- Matching is exact and case-sensitive. Only these lowercase extensions trigger structured parsing:
  - `.json` → parse the file text with JSON loading and return the decoded Python value.
  - `.yaml` → parse the file text with YAML safe loading and return the decoded Python value.
  - `.yml` → same as `.yaml`.
- Any other extension, missing extension, or differently cased suffix such as `.JSON` is treated as plain text and returned as the string read from the file.
- Structured parsing is skipped when the read content is empty. An empty `.json`, `.yaml`, or `.yml` file therefore resolves to the empty string rather than raising a JSON error or returning YAML `None`.

**Error behavior:**
- Invalid non-empty `.json` content propagates `json.decoder.JSONDecodeError` from JSON parsing.
- Invalid non-empty YAML content propagates the YAML parsing/loading exception raised by `yaml.safe_load`; `yaml.parser.ParserError` is one observable malformed-YAML failure type.
- There is no fallback parser and no silent conversion to an empty object when parsing fails.

### Component: Practical local outcomes

For local paths resolved through `File.resolve()`:
- A text file such as `tags/departments.txt` returns its original string content.
- A non-empty `tags/departments.json` file returns the JSON-decoded Python value.
- Non-empty `tags/departments.yaml` and `tags/departments.yml` files return YAML-decoded Python values.
- All local-loading results are returned directly to Sceptre as the resolver value, without additional wrapping or metadata.

## Remote URL content loading

This ability documents the remote branch of the `!file` resolver: HTTP/HTTPS arguments are fetched with `requests`, decoded according to the remote URL path suffix, and returned to Sceptre without additional wrapping or normalization.

### Component: `File` resolver remote branch

**Import Path:** `from resolver.file import File`

#### Class: `File`

**Signature:**
```python
class File(Resolver):
    def __init__(self, *args, **kwargs): ...
    def resolve(self): ...
```

**Role:**
`File` is the Sceptre resolver class registered for `!file`. For remote content loading, its `resolve()` method reads the inherited `self.argument` value, validates it, and routes URL-like values to the remote loader.

#### Method: `File.resolve`

**Signature:**
```python
def resolve(self): ...
```

**Remote-branch behavior:**
- Reads the source string from `self.argument`; no method parameter is accepted.
- If `self.argument` is falsy, raises exactly:
  ```python
  ValueError("Missing argument: path or URL reference to a file")
  ```
- Treats a source as remote when it starts with either `'https'` or `'http'` using prefix matching. Other non-empty sources are handled by the local-file branch described elsewhere.
- For remote sources, performs an HTTP GET of the original argument value and returns the fetched/decoded value unchanged. Parsed JSON/YAML objects must remain objects; plain text must remain a string.

**Returns for HTTP/HTTPS inputs:**
- Raw response text for URL paths whose extension is not one of the structured extensions.
- A JSON-decoded Python value for a parsed URL path ending in `.json`.
- A YAML-loaded Python value for a parsed URL path ending in `.yaml` or `.yml`.
- If the successful response body is an empty string, returns that empty string unchanged and does not attempt JSON or YAML parsing, even when the URL path ends in `.json`, `.yaml`, or `.yml`.

**Raises:**
- `ValueError` with the exact missing-argument message above before any remote fetch is attempted.
- `requests.exceptions.RequestException` from request-layer failures and HTTP error responses raised by `requests`.
- JSON decoding exceptions for invalid non-empty `.json` response bodies.
- YAML loading/parsing exceptions for invalid non-empty `.yaml` or `.yml` response bodies.

### Component: Remote fetch and extension selection

A supporting `get_url_content` helper implements the remote loading used by `File.resolve()`. It is part of the resolver’s internal behavior for this ability rather than a separately documented public entry point.

**Behavior contract:**
- The remote fetch uses `requests.get(...)` against the URL string supplied to `File.resolve()`.
- Only an OK response (`requests.codes.ok`, i.e. HTTP 200) is accepted as a successful response. For any other status, the response’s `raise_for_status()` behavior is invoked instead of treating the response body as valid content.
- The parsing mode is determined from the parsed URL’s `.path` component only. Query strings and fragments do not influence the selected extension; for example, the extension decision comes from the path portion before `?query` or `#fragment`.
- Extension matching is based on the path suffix: `.json` uses JSON loading, `.yaml` and `.yml` use safe YAML loading, and all other suffixes return text.
- Remote decoding follows the same extension-based rules as local decoding, but the remote branch must preserve the transport-specific behavior above: HTTP status handling occurs before returning content, and empty successful bodies are returned unchanged rather than parsed.

This keeps remote URL handling compatible with the rest of the resolver workflow: `File.resolve()` performs the dispatch and returns exactly the value produced by the remote fetch/decode step, while downstream request and parsing errors surface directly to the caller.

## Extension-based structured parsing

The `!file` resolver chooses the returned value type from the referenced source’s filename suffix: recognized structured-data extensions are decoded into normal Python values, while every other source is returned as text. The same parsing rules apply after either local-file loading or HTTP/HTTPS loading.

### Component: Public resolver surface

#### Class: `File`

**Import Path:** `from resolver.file import File`

**Signature:**
```python
class File(Resolver):
    def __init__(self, *args, **kwargs): ...
    def resolve(self): ...
```

`File` is the Sceptre resolver class exposed for `!file`. For this ability, the relevant public method is `resolve()`, which reads the configured source from the inherited `self.argument` attribute, routes non-HTTP(S) arguments through the local-file branch and arguments beginning with `"http"` or `"https"` through the remote branch, then returns that branch’s result unchanged.

##### Method: `resolve`

**Signature:**
```python
def resolve(self): ...
```

**Returns:**
- The direct result of JSON decoding for sources whose effective suffix is exactly `.json`.
- The direct result of safe YAML loading for sources whose effective suffix is exactly `.yaml` or `.yml`.
- The retrieved text as a `str` for all other suffixes.
- If the retrieved text is empty/falsy, that value is returned unchanged; JSON/YAML parsing is not attempted even when the suffix is structured.

**Raises:**
- `ValueError` with the exact message `"Missing argument: path or URL reference to a file"` when `self.argument` is falsy.
- JSON parsing exceptions, including `json.decoder.JSONDecodeError`, propagate unchanged for invalid `.json` content.
- YAML loader exceptions propagate unchanged for invalid `.yaml` or `.yml` content; `yaml.parser.ParserError` is one possible propagated YAML failure.
- File access and HTTP request errors from the selected retrieval branch are not wrapped or converted by `resolve()`.

### Component: Shared structured parsing rules

Parsing is extension-driven only. The resolver does not inspect the response body, file contents, MIME type, or headers to infer a format.

Recognized structured suffixes are case-sensitive and limited to these exact lowercase values:

| Effective suffix | Returned value |
| --- | --- |
| `.json` | Whatever `json.loads(retrieved_text)` returns |
| `.yaml` | Whatever `yaml.safe_load(retrieved_text)` returns |
| `.yml` | Whatever `yaml.safe_load(retrieved_text)` returns |
| anything else, including `.JSON`, `.Yaml`, `.json.txt`, or no suffix | the retrieved text unchanged |

For local paths, the effective suffix is the final filename extension of the local path. For remote URLs, the effective suffix is taken from the URL path component only after URL parsing; query strings, fragments, headers, and content type do not affect parser selection.

The local-file and remote-URL loading helpers support this behavior internally, but they are supporting branch mechanics for this ability rather than separate required public parsing APIs. Their observable contract through `File.resolve()` is to provide retrieved text and apply the exact suffix rules above before returning the final value.

## Error propagation for invalid sources

The `!file` resolver fails fast for invalid input: missing resolver arguments, unreadable local files, malformed structured content, and failed HTTP(S) retrievals surface to the caller rather than being converted into fallback values or custom wrapper errors.

### Component: Public failure surface: `File.resolve()`

**Import Path:** `from resolver.file import File`

#### Class: `File`

`File` is the Sceptre resolver class for the `!file` tag. It subclasses `sceptre.resolvers.Resolver` and relies on the inherited resolver state: the source path or URL is read from `self.argument`. That attribute may be supplied through base `Resolver` construction, such as `File(argument=None)`, or assigned on the instance before `resolve()` is called. `File` does not add separate constructor arguments for this behavior.

**Signature:**
```python
class File(Resolver):
    def __init__(self, *args, **kwargs): ...
    def resolve(self): ...
```

#### Method: `resolve`

**Signature:**
```python
def resolve(self): ...
```

**Returns:**
- The value produced by the selected loading branch, unchanged. Normal successful return types are documented in the local, remote, and extension-parsing sections: plain text for unstructured sources, or parsed Python data for supported JSON/YAML suffixes.

**Raises:**
- `ValueError` when `self.argument` is falsy. The exact message is:
  ```python
  "Missing argument: path or URL reference to a file"
  ```
- Filesystem, request, and parsing exceptions from the selected loading branch are not wrapped or normalized by `resolve()`.

**Notes (Logic & Behavior):**
- The branch decision is prefix-based: arguments starting with `'https'` or `'http'` use the remote-loading branch; every other non-empty value uses the local-loading branch.
- This method performs only the missing-argument validation itself. After a non-empty source is selected, there is no fallback value and no exception translation by the resolver entry point.

### Component: Local-source failure categories

The local-loading branch reads the referenced path as text and then applies the shared extension-based decoding rules. For this error-propagation ability, the important contract is the visible failure behavior through `File.resolve()`, not the helper’s exact placement.

**Failure behavior:**
- Missing, inaccessible, or unreadable local paths propagate the underlying file-access exception. A nonexistent local path surfaces as `IOError` / `EnvironmentError` on compatible Python versions.
- Invalid path object types are not converted to another exception type; `TypeError` from path handling or file opening is allowed to propagate.
- If local content is obtained and the source suffix is `.json`, malformed JSON propagates as `json.decoder.JSONDecodeError`.
- If local content is obtained and the source suffix is `.yaml` or `.yml`, exceptions raised by `yaml.safe_load(...)` propagate unchanged. Malformed YAML can surface as PyYAML loader/parser exceptions such as `yaml.parser.ParserError`.
- Structured decoding is attempted only when the retrieved content is truthy; empty content is returned as empty content rather than being parsed.

### Component: Remote-source failure categories

The remote-loading branch is used for non-empty arguments whose string value starts with `http` or `https`. It retrieves the URL content and then applies the same extension-based JSON/YAML decoding rules, with the parse mode determined from the URL path suffix rather than HTTP headers.

**Failure behavior:**
- Request-layer failures and non-OK HTTP responses surface as `requests.exceptions.RequestException` or one of its subclasses, such as the HTTP error raised by the `requests` response object.
- After a response body is successfully obtained, JSON and YAML decoding failures are not wrapped. Malformed `.json` response bodies propagate `json.decoder.JSONDecodeError`; malformed `.yaml` or `.yml` response bodies propagate the relevant PyYAML loader/parser exception.
- As with local content, structured decoding is skipped for falsy response text.

### Component: End-to-end propagation rule

Across the resolver workflow, the only resolver-defined validation error is `ValueError("Missing argument: path or URL reference to a file")` for a missing or empty argument. For all other invalid sources, preserve the underlying failure category produced by the local file reader, HTTP client, JSON decoder, or YAML loader. The important categories are:

- missing resolver argument → `ValueError` with the exact message above
- local file access failure → `IOError` / `EnvironmentError` or the platform’s corresponding file exception
- invalid local path type → `TypeError`
- invalid JSON content → `json.decoder.JSONDecodeError`
- invalid YAML content → PyYAML loader/parser exception, including `yaml.parser.ParserError` for parser failures
- remote retrieval failure or non-OK HTTP status → `requests.exceptions.RequestException` or subclass

Do not replace these failures with empty strings, `None`, partial parsed data, or a custom resolver exception. Successful return-value details are governed by the normal local/remote loading and extension-based parsing contracts; this section only constrains how invalid sources fail.

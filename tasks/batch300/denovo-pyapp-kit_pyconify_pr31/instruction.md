Implement the Python repository from scratch in `/workspace/pyconify` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pyconify` is a typed Python library for working with the Iconify icon catalog from Python. It wraps the Iconify HTTP API behind a small, importable interface, so applications can discover icon collections, search for icons, fetch icon metadata, and render icons as SVG or CSS without dealing directly with request URLs and response handling.

The package is primarily used as a Python API rather than a CLI or service. Its main workflow is to turn Iconify identifiers such as `mdi:bell` into assets that Python programs can consume immediately: raw SVG bytes, CSS rules, or filesystem paths to SVG files. To support repeated use in desktop and UI applications, it also includes disk-backed SVG caching with configurable cache location or full cache disablement through `PYCONIFY_CACHE`.

Major repository workflows include:
- **Catalog access**: inspect available collections, collection details, last-modified timestamps, keyword suggestions, and search results from the Iconify catalog.
- **Asset generation**: retrieve icon JSON payloads, rendered SVGs with size/color/transform options, and generated CSS for one or more icons in a collection.
- **File-based icon use**: return stable paths to cached SVGs or create temporary SVG files when a path on disk is needed.
- **Desktop theme output**: build freedesktop-compliant icon theme directories, including categorized SVG placement and `index.theme` generation from a mapping of freedesktop icon names to Iconify icons.

In practice, `pyconify` sits between Python applications and the Iconify ecosystem, providing a lightweight way to search, fetch, cache, and package icons for UI and desktop integration workflows.

## Iconify API session and query wrappers

This ability defines the shared HTTP session used by the Iconify API layer. Endpoint-specific functions in `pyconify.api` build their own URLs and response handling, but they all route outbound Iconify requests through the cached `_session()` object described here.

### Component: Shared Iconify HTTP session

#### Function: `src.pyconify.api._session`

**Import Path**: primary tested form: `from src.pyconify.api import _session`

**Also supported**: `from pyconify.api import _session`; callers that import the API submodule may access it as `api._session()`.

**Signature:**
```python
@functools.cache
def _session() -> requests.Session: ...
```

**Parameters:**
- None.

**Returns:**
- `requests.Session`: the process-local session used for Iconify HTTP calls.

**Raises:**
- `_session()` itself does not perform a network request and is not expected to raise HTTP errors during normal construction. Importing/constructing the session requires the package dependency `requests` to be available.

**Notes (Logic & Behavior):**
- `src.pyconify.api._session` is a zero-argument, lazily-created session factory.
- It is decorated with `functools.cache`, so repeated calls return the same `requests.Session` object until `_session.cache_clear()` is called.
- The created session must include the default header `User-Agent: pyconify`.
- Because the returned object is shared, mutating or patching methods/attributes on that session affects all in-process API wrapper calls that obtain their session through `_session()`.
- Calling `_session.cache_clear()` resets the cached object; the next `_session()` call creates a fresh `requests.Session` with the same default configuration.
- Although named with a leading underscore and not re-exported from `pyconify.__init__`, this symbol is directly importable from the API module and is part of the effective compatibility surface.

### Component: API-layer request invariant

The API module defines the Iconify root URL as `ROOT = "https://api.iconify.design"`. Public query wrappers in `pyconify.api` use `_session().get(...)` for outbound requests to that root and pass `timeout=2` on those session requests.

This section intentionally does not define the endpoint-specific signatures, response schemas, or error messages for wrappers such as `collections`, `collection`, `last_modified`, `search`, `keywords`, `icon_data`, `css`, `svg`, `svg_path`, or `iconify_version`; those contracts belong to their dedicated ability sections. For this ability, their shared requirement is that they reuse the cached session returned by `src.pyconify.api._session` rather than creating independent `requests.Session` instances per call.

## Collection metadata retrieval

This ability provides read-only catalog metadata from Iconify: listing collection info, fetching one collection’s detailed metadata, and retrieving collection last-modified timestamps used by callers and cache workflows.

### Component: Public collection metadata entry points

Verified supported import/call forms for these APIs include:

```python
from src.pyconify.api import collections, collection, last_modified
from pyconify.api import collections, collection, last_modified

import pyconify
pyconify.collections(...)
pyconify.collection(...)
pyconify.last_modified(...)
```

The package root re-exports `collections`, `collection`, and `last_modified` in `pyconify.__all__`. All three functions use the shared cached API session described in the HTTP-session ability and perform requests with `timeout=2`. All three are decorated with `functools.cache`, so identical calls reuse the in-process result and expose `.cache_clear()`.

#### Function: `src.pyconify.api.collections`

**Import Path**: `from src.pyconify.api import collections`
**Additional public forms**: `from pyconify.api import collections`; `import pyconify` then `pyconify.collections(...)`

**Signature:**
```python
def collections(*prefixes: str) -> dict[str, IconifyInfo]: ...
```

**Parameters:**
- `*prefixes: str` — zero or more collection prefixes. Multiple prefixes are comma-joined. Passing no prefixes semantically requests all collections.

**Returns:**
- `dict[str, IconifyInfo]` — a decoded JSON dictionary keyed by collection prefix. Values are plain collection-info dictionaries; the minimal compatible shape includes API-provided fields such as `name`, `author`, `license`, `total`, `version`, `category`, `tags`, `palette`, and `hidden` when present.

**Raises:**
- HTTP errors from the response’s `raise_for_status()` for non-success responses.

**Notes (Logic & Behavior):**
- Calls the `/collections` endpoint.
- The request always includes a `prefixes` query parameter set to `",".join(prefixes)`, including the empty string when no prefixes are supplied: `{"prefixes": ""}`.
- `collections("bi", "fa")` returns a dictionary whose keys correspond to the requested collection prefixes when the API returns those collections.

#### Function: `src.pyconify.api.collection`

**Import Path**: `from src.pyconify.api import collection`
**Additional public forms**: `from pyconify.api import collection`; `import pyconify` then `pyconify.collection(...)`

**Signature:**
```python
def collection(
    prefix: str,
    info: bool = False,
    chars: bool = False,
) -> APIv2CollectionResponse: ...
```

**Parameters:**
- `prefix: str` — exactly one collection prefix. This function is single-prefix only; use `collections(*prefixes)` for multi-prefix collection metadata lookup.
- `info: bool = False` — when true, requests inclusion of the collection information block by sending `info=1`.
- `chars: bool = False` — when true, requests inclusion of the character map by sending `chars=1`.

**Returns:**
- `APIv2CollectionResponse` — a decoded JSON dictionary for the requested collection. The minimal compatible response shape includes required `prefix: str` and `total: int`; API responses may also include `title`, `info`, `uncategorized`, `categories`, `hidden`, `aliases`, `chars`, `prefixes`, and `suffixes`.

**Raises:**
- `OSError` for any HTTP 4xx response, with the exact message:
  `Icon set {prefix!r} not found. Search for icons at https://icon-sets.iconify.design`
- Other request failures and non-4xx HTTP errors propagate from request execution or `raise_for_status()` and are not converted to this `OSError`.

**Notes (Logic & Behavior):**
- Calls the `/collection` endpoint with the prefix embedded in the URL query as `prefix={prefix}`.
- The optional parameters dictionary includes `chars=1` only when `chars` is true and `info=1` only when `info` is true.
- `collection("geo", chars=True, info=True)` returns a dictionary whose `"prefix"` value is `"geo"` when the collection exists.
- `collection("not")` raises an `OSError`/`IOError` whose message contains `Icon set 'not' not found.` when the API reports a client-side missing/invalid collection response.

#### Function: `src.pyconify.api.last_modified`

**Import Path**: `from src.pyconify.api import last_modified`
**Additional public forms**: `from pyconify.api import last_modified`; `import pyconify` then `pyconify.last_modified(...)`

**Signature:**
```python
def last_modified(*prefixes: str) -> dict[str, int]: ...
```

**Parameters:**
- `*prefixes: str` — zero or more collection prefixes. Multiple prefixes are comma-joined. Passing no prefixes semantically requests timestamps for all collections.

**Returns:**
- `dict[str, int]` — the nested `lastModified` mapping from the API response, keyed by collection prefix with UTC integer timestamp values. The wrapper returns this mapping directly, not the full JSON object.

**Raises:**
- HTTP errors from the response’s `raise_for_status()` for non-success responses.
- `ValueError` if the decoded JSON response lacks a top-level `"lastModified"` key. The exact message is:
  `Unexpected response from API: {content}. Expected 'lastModified'.`

**Notes (Logic & Behavior):**
- Calls the `/last-modified` endpoint.
- The request always includes a `prefixes` query parameter set to `",".join(prefixes)`, including `{"prefixes": ""}` when called without prefixes.
- `last_modified("bi")` returns a mapping containing an integer timestamp at key `"bi"` when the API returns that collection timestamp.

## Icon search and keyword discovery

This ability provides read-only Iconify discovery calls for icon-picker workflows: catalog search with optional pagination/filter parameters and keyword suggestion lookup. The owning API functions are `src.pyconify.api.search` and `src.pyconify.api.keywords`; both use the shared API session described in the session layer and are re-exported from the package root.

### Component: Catalog search queries

#### Function: `src.pyconify.api.search`

**Import Path**: `from src.pyconify.api import search`
**Public package forms**: `from pyconify.api import search`; `import pyconify` then `pyconify.search(...)`

**Signature:**
```python
def search(
    query: str,
    limit: int | None = None,
    start: int | None = None,
    prefixes: Iterable[str] | None = None,
    category: str | None = None,
) -> APIv2SearchResponse: ...
```

**Parameters:**
- `query`: Search text. It is embedded directly in the request URL and is forwarded unchanged; the wrapper does not parse special Iconify search syntax.
- `limit`: Optional maximum number of results to request. No local default is injected and no local bounds validation is performed.
- `start`: Optional pagination start index. Omitted from request parameters when `None`.
- `prefixes`: Optional collection filter. Although annotated as `Iterable[str] | None`, a plain `str` is an accepted call form:
  - if `prefixes` is a string, the request parameter is `{"prefix": prefixes}`;
  - otherwise, any non-`None` iterable is comma-joined in iteration order into `{"prefixes": "..."}` with no sorting or normalization.
- `category`: Optional category filter, omitted when `None`.

**Request and return behavior:**
- Uses the shared `_session()` and calls `GET {ROOT}/search?query={query}` with `timeout=2`.
- Only optional arguments whose value is not `None` are added to the `params` mapping.
- Calls `resp.raise_for_status()` and then returns `resp.json()` unchanged. The function does not synthesize defaults, coerce response fields, or wrap search errors in a custom exception.

**Returns:**
- `APIv2SearchResponse`, a decoded JSON dictionary from Iconify. Common response fields include `icons`, `total`, `limit`, `start`, `collections`, and `request`; callers should treat it as the API response object rather than a normalized local model.

**Raises:**
- Any exception raised by the shared session request or by `resp.raise_for_status()` for non-success responses.

### Component: Keyword suggestion lookup

#### Function: `src.pyconify.api.keywords`

**Import Path**: `from src.pyconify.api import keywords`
**Public package forms**: `from pyconify.api import keywords`; `import pyconify` then `pyconify.keywords(...)`

**Signature:**
```python
def keywords(
    prefix: str | None = None,
    keyword: str | None = None,
) -> APIv3KeywordsResponse: ...
```

`keyword` is positional-or-keyword; it is not keyword-only.

**Parameters and request modes:**
- `prefix`: Keyword prefix lookup. The branch is based on truthiness, not merely `is not None`; a truthy `prefix` takes priority.
- `keyword`: Partial keyword lookup. Used only when `prefix` is falsey and `keyword` is truthy.

The request parameter selection is:
- truthy `prefix` only: sends `{"prefix": prefix}`;
- truthy `prefix` and truthy `keyword`: emits `UserWarning` with exact message `Cannot specify both prefix and keyword. Ignoring keyword.` using caller-oriented warning stack level, then sends only `{"prefix": prefix}`;
- falsey `prefix` and truthy `keyword`: sends `{"keyword": keyword}`;
- both values falsey or absent: sends an empty parameter dictionary `{}`.

**Request and return behavior:**
- Uses the shared `_session()` and calls `GET {ROOT}/keywords` with the selected `params` and `timeout=2`.
- Calls `resp.raise_for_status()` and then returns `resp.json()` unchanged.
- There is no local validation for the no-argument case; an empty-parameter request is still performed, and any failure is determined by the HTTP response handling.

**Returns:**
- `APIv3KeywordsResponse`, a decoded JSON dictionary from Iconify. Successful responses commonly include `matches: list[str]`, `exists: bool`, and either `prefix` or `keyword` matching the request mode; invalid API responses may include `invalid: True`.

**Raises and warnings:**
- `UserWarning` with the exact message `Cannot specify both prefix and keyword. Ignoring keyword.` when both `prefix` and `keyword` are truthy.
- Any exception raised by the shared session request or by `resp.raise_for_status()`. For an empty request, this is the propagated HTTP-layer error rather than a locally constructed validation error.

### Component: Package-level access

`pyconify.__init__` imports both functions from `pyconify.api`, includes `"search"` and `"keywords"` in `__all__`, and exposes them as first-class package APIs:

```python
import pyconify

pyconify.search("python")
pyconify.keywords("home")
pyconify.keywords(keyword="home")
```

The module-level and repository-layout import forms must remain compatible with those package-level re-exports so callers can use either `pyconify.search` / `pyconify.keywords` or direct imports from the API module.

## Icon data and version inspection

This ability exposes two read-only inspection calls: one for retrieving Iconify JSON data for icons in a single collection, and one for reading the connected Iconify API server version. Both functions are implemented in `src.pyconify.api`, are available from `pyconify.api`, and are re-exported from the top-level `pyconify` package.

### Component: Icon JSON retrieval

#### Function: `src.pyconify.api.icon_data`

**Import Path**: primary public forms are `from pyconify.api import icon_data` and `import pyconify; pyconify.icon_data(...)`. The internal-layout test-compatible form `from src.pyconify.api import icon_data` must also resolve.

**Signature:**
```python
def icon_data(*keys: str) -> IconifyJSON: ...
```

**Parameters:**
- `*keys: str` — icon set prefix and icon name input for one Iconify collection. Supported public call forms are:
  - `icon_data("prefix:icon")`
  - `icon_data("prefix", "icon1", "icon2", ...)`

**Behavior:**
- Parses the input using the same combined-key versus split-key rules used by the other icon-fetching APIs. In multi-icon mode, the first positional string is the collection prefix and every remaining positional string is treated as an icon name under that prefix.
- The function does not locally require at least one icon name after the prefix in split form; a call such as `icon_data("prefix")` follows the split-form path and produces an empty icon-name list for the request.
- Sends a GET request through the shared API session to `https://api.iconify.design/{prefix}.json?icons={comma_joined_names}` with `timeout=2`.
- Decodes the response with `resp.json()` before calling `resp.raise_for_status()`. If the decoded JSON value is the integer `404`, it is treated as a missing icon set and converted to the `OSError` described below.
- Otherwise, after `raise_for_status()` succeeds, returns the decoded JSON payload unchanged.

**Returns:**
- `IconifyJSON`, represented as a `dict`. The minimal compatibility contract is:
  - `prefix: str` — collection prefix.
  - `icons: dict[str, IconifyIcon]` — found icon names mapped to icon data. Each found icon normally includes at least a `body` string and may include Iconify geometry or transform fields such as `left`, `top`, `width`, `height`, `rotate`, `hFlip`, and `vFlip`.
  - `lastModified: int` may be present.
  - `not_found: list[str]` may be present for requested icon names missing from an existing collection; missing individual icons do not by themselves raise.
  - `aliases` may be present as part of the decoded API payload; this function does not impose an additional nested alias schema beyond returning the API JSON.

**Raises:**
- `OSError` for a missing icon set when `resp.json()` is exactly `404`, with the exact message:
  - `Icon set {prefix!r} not found. Search for icons at https://icon-sets.iconify.design`
- `ValueError` for malformed key input before any request:
  - no positional strings: `icon key must be at least one string.`
  - one positional string without `:`: `Single-argument icon names must be in the format 'prefix:name'. Got {key!r}`
- Other response and request failures are not specially wrapped. Because JSON decoding happens before `raise_for_status()`, JSON decoding errors or other response exceptions may propagate directly; otherwise non-success HTTP errors propagate from `resp.raise_for_status()`.

**Notes:**
- `src.pyconify.api.icon_data` is not `functools.cache`-decorated.
- All requested names are retrieved with a single collection-level `.json` request; callers needing icons from multiple prefixes should make separate calls.

### Component: Iconify server version inspection

#### Function: `src.pyconify.api.iconify_version`

**Import Path**: primary public forms are `from pyconify.api import iconify_version` and `import pyconify; pyconify.iconify_version()`. The internal-layout test-compatible form `from src.pyconify.api import iconify_version` must also resolve.

**Signature:**
```python
@functools.cache
def iconify_version() -> str: ...
```

**Parameters:**
- None.

**Behavior:**
- Sends a GET request through the shared API session to `https://api.iconify.design/version` with `timeout=2`.
- Calls `resp.raise_for_status()` and then returns `resp.text` unchanged. The returned text is the server-provided version body; callers should not rely on one fixed version string.

**Returns:**
- `str` — the raw response body from the Iconify `/version` endpoint, for example a string shaped like `Iconify API version ...`.

**Raises:**
- HTTP/request exceptions from the shared session or from `resp.raise_for_status()` are propagated without custom wrapping.

**Caching:**
- `src.pyconify.api.iconify_version` is decorated with `functools.cache`, so repeated calls with no arguments reuse the first successful string result in the current process.
- The cached wrapper exposes `.cache_clear()` for callers that need to force a new version request.

### Component: Package export contract

`pyconify.__init__` includes both `icon_data` and `iconify_version` in `__all__` and re-exports them from the API module. A compatible implementation must therefore support both module-level API imports and top-level package access for these two functions.

## SVG generation and customization

This ability retrieves rendered SVG documents from Iconify and applies caller-selected rendering options such as color, dimensions, flips, rotation, and viewBox-preserving box output. The central API is `src.pyconify.api.svg`, which accepts either combined or split icon keys and integrates with the shared SVG cache used by path and theme workflows.

### Component: SVG byte retrieval

#### Function: `src.pyconify.api.svg`

**Import Path**: `from src.pyconify.api import svg`
**Public import forms**: `from pyconify.api import svg`, `from pyconify import svg`, or `import pyconify; pyconify.svg(...)`

**Signature:**
```python
def svg(
    *key: str,
    color: str | None = None,
    height: str | int | None = None,
    width: str | int | None = None,
    flip: Flip | None = None,
    rotate: Rotation | None = None,
    box: bool | None = None,
) -> bytes: ...
```

**Parameters:**
- `*key: str` — one icon identifier, accepted in either form:
  - `svg("prefix:name", ...)`
  - `svg("prefix", "name", ...)`
- `color` — optional fixed color value for monotone/currentColor SVG output.
- `height`, `width` — optional requested dimensions, accepted as `str` or `int`.
- `flip` — optional Iconify flip mode, such as `"horizontal"`, `"vertical"`, or `"horizontal,vertical"`.
- `rotate` — optional rotation. Supported typed values include degree-like strings/integers and Iconify quarter-turn values `1`, `2`, and `3`.
- `box` — when truthy, asks Iconify to include an empty rectangle matching the icon viewBox.

**Returns:**
- `bytes` — the raw SVG response body, normally beginning with `b"<svg"` for successful icon responses.

**Raises:**
- `ValueError` for invalid icon-key arity or shape:
  - no positional key: `icon key must be at least one string.`
  - one positional key without `:`: `Single-argument icon names must be in the format 'prefix:name'. Got {key!r}`
  - more than two positional keys: `icon key must be either 1 or 2 arguments.`
- `OSError` for any HTTP 4xx response from the SVG endpoint. All 4xx statuses are converted to the same not-found style error:
  - `Icon '{prefix}:{name}' not found. Search for icons at https://icon-sets.iconify.design?query={name}`
- Other request or HTTP failures propagate from the underlying `requests` session call or `resp.raise_for_status()`.

**Request behavior:**
- After parsing the icon key, the network request target is `/{prefix}/{name}.svg` under the Iconify API root.
- The request uses the shared API session and `timeout=2`.
- The params mapping passed to the session always contains the keys `"color"`, `"height"`, `"width"`, `"flip"`, and `"rotate"`, even when their values are `None`.
- `box` is the only SVG option added conditionally; when `box` is truthy, the params mapping includes `"box": 1`, and otherwise no `box` param is added.
- Rotation is normalized before the request unless it is exactly `None`, `1`, `2`, or `3`. Any other value is converted to text, existing `deg` text is removed, and `deg` is appended. For example, `rotate=90` sends `"90deg"`, while `rotate="90deg"` remains degree-form text.

**Cache interaction:**
- `svg()` is cache-first. It derives a cache identity from the icon identity, the SVG rendering option values, and collection freshness metadata when that metadata is available.
- If matching SVG bytes are already present in the shared SVG cache, they are returned without contacting the SVG endpoint.
- When collection freshness metadata cannot be obtained, `svg()` still attempts to reuse an existing disk-backed cached SVG for the same icon and rendering options before making a network request. This preserves offline reuse for previously fetched icons.
- If no cache entry is usable, `svg()` requests the SVG from Iconify, converts any 4xx response to the documented `OSError`, propagates other failures, then stores the successful `resp.content` in the shared SVG cache and returns those bytes.
- Different non-`None` rendering option values are treated as distinct cache identities, so customized SVGs such as a colored icon and an uncolored icon do not overwrite each other.

### Component: Downstream workflow contract

`svg()` is the byte-producing primitive used by higher-level repository workflows. `svg_path()` depends on successful `svg()` calls populating the shared SVG cache so it can return cached filesystem paths when possible, and freedesktop theme generation uses `svg()` output when writing themed SVG files. Callers that only need the SVG content should use `svg()` directly; callers that need a file path should use the path workflow while preserving the same key and rendering options documented here.

## CSS stylesheet generation

This ability generates ready-to-embed Iconify stylesheet text for icons from a single collection. The public API is the cached query wrapper `src.pyconify.api.css`, exposed through normal package imports, which builds an Iconify CSS request, forwards selector/rendering options, returns the response stylesheet unchanged, and reports missing icons with a warning.

### Component: Iconify CSS query wrapper

#### Function: `src.pyconify.api.css`

**Import Path**: primary public forms are `from pyconify.api import css` and `import pyconify; pyconify.css(...)`. The source-layout compatibility form `from src.pyconify.api import css` also resolves to the same function in this repository layout.

**Signature:**
```python
def css(
    *keys: str,
    selector: str | None = None,
    common: str | None = None,
    override: str | None = None,
    pseudo: bool | None = None,
    var: str | None = None,
    square: bool | None = None,
    color: str | None = None,
    mode: Literal["mask", "background"] | None = None,
    format: Literal["expanded", "compact", "compressed"] | None = None,
) -> str: ...
```

**Parameters:**
- `*keys: str` — icon collection and icon names. Accepted forms are:
  - one combined key, such as `"bi:alarm"`;
  - split prefix plus one or more names, such as `"bi", "alarm"` or `"mdi", "home", "account"`;
  - one combined key whose name portion contains a comma-separated Iconify CSS icon list, such as `"bi:not-an-icon,nor-this"`.
  The request is for one collection only; `css()` does not split a call into multiple collection requests.
- `selector`, `common`, `override`, `var`, `color`, `mode`, and `format` — forwarded as query parameters when their value is not `None`.
- `pseudo: bool | None` — when truthy, forwarded as `pseudo=1`; falsey values are omitted.
- `square: bool | None` — when truthy, forwarded as `square=1`; falsey values are omitted.

**Request behavior:**
- Uses the shared Iconify API session with `timeout=2`.
- Calls the CSS endpoint as `/{prefix}.css?icons={comma_joined_names}`.
- The function is memoized in-process with `functools.cache`, so repeated calls with identical hashable arguments reuse the cached string result.

**Returns:**
- `str` — the raw response body from the Iconify CSS endpoint. The stylesheet is not rewritten or normalized by `pyconify`; for example, default output for Bootstrap Icons begins with a selector such as `.icon--bi`, and custom `common="common"` output begins with that common selector text when returned by the API.

**Raises:**
- `ValueError` for invalid key shape before the request:
  - no positional keys: `"icon key must be at least one string."`
  - a single positional key without `:`: message begins `"Single-argument icon names must be in the format 'prefix:name'. "` and includes the received value.
- `OSError` for any HTTP 4xx response from the CSS request, with message:
  - `Icon set {prefix!r} not found. Search for icons at https://icon-sets.iconify.design`
- Other HTTP failures propagate from `resp.raise_for_status()`.

**Warnings:**
- After a successful response, the returned CSS text is scanned for all missing-icon markers of the form `Could not find icon: NAME `.
- If one or more names are found, they are deduplicated, sorted, and reported in a single `UserWarning` with message:
  - `Icon(s) {sorted_missing_names} not found. Search for icons at https://icon-sets.iconify.design`
- The warning does not alter the returned CSS string.

**Notes (Logic & Behavior):**
- `pyconify.__init__` re-exports `css` in `__all__`, so `pyconify.css(...)` is part of the package-level API.
- This workflow is separate from SVG retrieval: CSS generation does not use the disk-backed SVG cache.
- Callers that need icons from multiple collections should issue separate `css()` calls per collection prefix.

## Disk-backed SVG caching

`pyconify` persists fetched SVG bytes so repeated `svg()` and `svg_path()` calls can reuse local assets and keep previously fetched icons available offline. The cache APIs are implemented in `src.pyconify._cache`, exposed as the importable `pyconify._cache` submodule, and the public cache-management helpers are also re-exported from the package root.

### Component: Cache module state and import surface

The `_cache` submodule must be importable with `from pyconify import _cache`; direct cache internals are accessed through that module in addition to selected package-level re-exports.

Important module state:
- `PYCONIFY_CACHE` is read once from `os.environ.get("PYCONIFY_CACHE", "")` when the module is imported.
- `CACHE_DISABLED` is computed once at import time as `PYCONIFY_CACHE.lower() in {"0", "false", "no"}`. Changing `os.environ` later does not recompute either value; changing `_cache.PYCONIFY_CACHE` after import affects directory selection, while changing cache-disabled behavior requires changing `_cache.CACHE_DISABLED` or reloading the module.
- `_SVG_CACHE` starts as `None`. `svg_cache()` memoizes either an `_SVGCache` instance or an in-memory `dict` into this variable, so later configuration changes do not affect `svg_cache()` until `_SVG_CACHE` is reset, for example by `clear_cache()`.

The cache key invariant shared with `pyconify.api.svg()` and `pyconify.api.svg_path()` is: keys are underscore-delimited strings whose positional parts come first, whose keyword-option parts are appended in sorted keyword-name order with `None` values omitted, and whose final token is the collection last-modified marker. The first token is the collection prefix. When current last-modified metadata cannot be obtained, the SVG workflow uses the sentinel marker `"000"` so it can still look for previously cached files with the same non-timestamp prefix of the key. The supporting `cache_key()` helper is responsible for producing this stable ordering.

### Component: Cache directory selection and lifecycle helpers

#### Function: `src.pyconify._cache.get_cache_directory`

**Import Path**: primary direct form `from pyconify import _cache` then `_cache.get_cache_directory(...)`; also supported as `from pyconify._cache import get_cache_directory` and package-level `import pyconify; pyconify.get_cache_directory(...)`.

**Signature:**
```python
def get_cache_directory(app_name: str = "pyconify") -> Path: ...
```

**Parameters:**
- `app_name: str = "pyconify"` — application directory name used only when no explicit `PYCONIFY_CACHE` path is configured.

**Returns:**
- `pathlib.Path` — the selected base cache directory.

**Notes (Logic & Behavior):**
- The function consults the module global `PYCONIFY_CACHE`, not `os.environ` on each call.
- If `PYCONIFY_CACHE` is a non-empty string, return `Path(PYCONIFY_CACHE).expanduser().resolve()`.
- Otherwise, on POSIX return `Path.home() / ".cache" / app_name`.
- On Windows (`os.name == "nt"`), use `os.environ.get("LOCALAPPDATA", "~/AppData/Local")`, expand it, and append `app_name`.
- Other platforms fall back to `Path.home() / f".{app_name}"`.

#### Function: `src.pyconify._cache.clear_cache`

**Import Path**: primary direct form `from pyconify._cache import clear_cache`; also supported as package-level `import pyconify; pyconify.clear_cache()`.

**Signature:**
```python
def clear_cache() -> None: ...
```

**Returns:**
- `None`.

**Notes (Logic & Behavior):**
- Recursively removes `get_cache_directory()` with `shutil.rmtree(..., ignore_errors=True)`, so a missing cache directory is not an error.
- Sets the module-global `_SVG_CACHE` back to `None`.
- Attempts to call `pyconify.api.svg_path.cache_clear()` and suppresses only `AttributeError` from that cleanup. It does not clear other memoized API functions.

#### Function: `src.pyconify._cache.svg_cache`

**Import Path**: primary direct form `from pyconify import _cache` then `_cache.svg_cache()`.

**Signature:**
```python
def svg_cache() -> MutableMapping[str, bytes]: ...
```

**Returns:**
- `MutableMapping[str, bytes]` — the process-wide SVG cache mapping.

**Notes (Logic & Behavior):**
- If `_SVG_CACHE` is already initialized, return that same object.
- If `CACHE_DISABLED` is true on first initialization, memoize and return a plain in-memory `{}`.
- Otherwise attempt to construct `src.pyconify._cache._SVGCache`; if construction raises any exception, memoize and return a plain in-memory `{}` instead.
- After first initializing a mapping in the non-disabled path, stale cleanup is attempted on that mapping and `OSError` from cleanup is suppressed.
- The fallback in-memory dictionary is also singleton-like because it is stored in `_SVG_CACHE`.
- `pyconify.api` imports and uses this cache access point for SVG byte caching and cached-path lookup.

### Component: Disk-backed SVG mapping

#### Class: `src.pyconify._cache._SVGCache`

**Import Path**: primary direct form `from pyconify import _cache` then `_cache._SVGCache`; also supported as `from pyconify._cache import _SVGCache`.

**Signature:**
```python
class _SVGCache(MutableMapping[str, bytes]):
    def __init__(self, directory: str | Path | None = None) -> None: ...
    def path_for(self, _key: str) -> Path: ...
```

**Role:**
Concrete disk-backed `MutableMapping[str, bytes]` for SVG files. Each key corresponds to one `.svg` file whose stem is the key.

**Constructor behavior:**
- If `directory` is omitted or falsey, use `get_cache_directory() / "svg_cache"`.
- Store the expanded, resolved directory as the public `path: Path` attribute.
- Create the directory with parent creation enabled and without error if it already exists.

**Mapping and method behavior:**
- `path_for(_key: str) -> Path` returns `self.path / f"{_key}.svg"`.
- `__setitem__(_key: str, _value: bytes) -> None` writes the bytes to `path_for(_key)`.
- `__getitem__(_key: str) -> bytes` reads bytes from `path_for(_key)`; missing files are translated from `FileNotFoundError` to `KeyError(_key)`.
- `__iter__() -> Iterator[str]` yields the stems of `.svg` files in the cache directory.
- `__len__() -> int` counts `.svg` files in the cache directory.
- `__contains__(_key: object) -> bool` returns `True` only for string keys whose corresponding file exists.
- `__delitem__(_key: str) -> None` unlinks the corresponding file. Apart from the `__getitem__` missing-file translation, file-operation errors are not broadly suppressed.

### Component: Stale-entry cleanup

#### Function: `src.pyconify._cache._delete_stale_svgs`

**Import Path**: primary direct form `from pyconify import _cache` then `_cache._delete_stale_svgs(cache)`.

**Signature:**
```python
def _delete_stale_svgs(cache: MutableMapping) -> None: ...
```

**Parameters:**
- `cache: MutableMapping` — any mutable mapping keyed by cache-key strings; it does not need to be an `_SVGCache` instance.

**Returns:**
- `None`; the mapping is mutated in place.

**Behavior:**
- Fetch current collection last-modified timestamps from the API layer.
- For each existing cache key, split it with the underscore delimiter. The first token is treated as the collection prefix and the last token as the cached last-modified marker.
- Delete `cache[key]` when `int(cached_last_mod)` is older than the current timestamp for that prefix, using `0` as the comparison value when the prefix is absent from the timestamp mapping.
- Malformed keys or non-integer timestamp tokens are ignored by suppressing `ValueError` for that key.
- API-layer errors while fetching current timestamps may propagate when this function is called directly; `svg_cache()` suppresses `OSError` around its automatic cleanup attempt.

### Component: Cross-feature cache behavior

`api.svg()` checks the cache mapping before performing a network request and writes successful SVG responses back under the stable cache key. `api.svg_path()` can return an existing `_SVGCache.path_for(...)` file directly when disk caching is enabled, and it uses the `"000"` last-modified fallback to locate previously cached files while offline. Setting `PYCONIFY_CACHE` to a real path before import chooses the disk cache root; setting it to `"0"`, `"false"`, or `"no"` before import disables disk caching and causes cache access to use the memoized in-memory mapping instead.

## SVG file path workflows

This workflow is the path-oriented companion to `svg()`: it returns a real filesystem `Path` for a rendered Iconify SVG, reusing disk cache files when available and creating temporary `.svg` files when a cache path cannot or should not be returned.

### Component: Path-returning SVG retrieval

#### Function: `src.pyconify.api.svg_path`

**Import Path**: `from src.pyconify.api import svg_path`
**Public import forms**: `from pyconify.api import svg_path`, `from pyconify import svg_path`, and `import pyconify; pyconify.svg_path(...)`. The package root re-exports `svg_path` from `pyconify.__init__` and includes it in `__all__`.

**Signature:**
```python
@functools.cache
def svg_path(
    *key: str,
    color: str | None = None,
    height: str | int | None = None,
    width: str | int | None = None,
    flip: Flip | None = None,
    rotate: Rotation | None = None,
    box: bool | None = None,
    dir: str | Path | None = None,
) -> Path: ...
```

**Parameters:**
- `*key: str` — one icon identifier, accepted in the same forms as `svg()`:
  - combined: `"prefix:name"`
  - split: `"prefix", "name"`
- `color`, `height`, `width`, `flip`, `rotate`, `box` — the same rendering options accepted by `svg()`. Cache reuse is keyed by icon identity plus these option values, so differently rendered variants must not share a file.
- `dir: str | Path | None = None` — optional target directory for a temporary file. When provided, it is used as the `tempfile.mkstemp(..., dir=dir)` directory; `svg_path()` does not create this directory, so nonexistent or invalid directories propagate the underlying tempfile/OS exception.

**Returns:**
- `pathlib.Path` pointing to an existing `.svg` file.
- For the same icon key and rendering arguments, `returned_path.read_bytes()` must equal `svg(*key, color=color, height=height, width=width, flip=flip, rotate=rotate, box=box)`.

**Raises:**
- `ValueError` for malformed icon keys, matching the shared key parsing used by `svg()`:
  - no positional key: `"icon key must be at least one string."`
  - one positional key without `:`: `"Single-argument icon names must be in the format 'prefix:name'. Got {key!r}"`
  - more than two positional keys in single-icon mode: `"icon key must be either 1 or 2 arguments."`
- `OSError` for missing icons from the SVG endpoint, with the same message format as `svg()`:
  - `Icon '{prefix}:{name}' not found. Search for icons at https://icon-sets.iconify.design?query={name}`
- Network, HTTP, tempfile, and filesystem errors are not converted except for the missing-icon case above.

**Notes (Logic & Behavior):**
- With `dir is None` and disk caching enabled, `svg_path()` first returns an already existing matching cache file if one is available.
- If no matching cache file exists, `svg_path()` obtains the SVG bytes through the normal SVG retrieval workflow. In normal cache mode, a successful fetch must result in a cache file being returned for that same icon/options combination.
- If `dir` is provided, `svg_path()` writes a new temporary `.svg` file in that directory and returns it, even if an equivalent SVG is already cached elsewhere. This file’s contents must still match `svg(...)` for the same arguments.
- If caching is disabled and `dir is None`, `svg_path()` creates and returns a temporary `.svg` file rather than a cache path.
- Cache-disabled mode is controlled by package/module state derived from `PYCONIFY_CACHE` at import time. Values such as `"0"`, `"false"`, and `"no"` disable disk caching only when set before importing the package/module, unless that module state is deliberately changed by the caller.
- Temporary files are registered for removal at interpreter exit, with missing-file cleanup ignored. They use a `.svg` suffix and a `pyconify_` filename prefix derived from the positional key strings joined by `-` with `:` replaced by `-`.
- Offline success is guaranteed only for a previously cached matching icon/options file that can be found on disk. Temporary files created by calls with `dir=` are not part of the reusable SVG cache.
- `svg_path()` is decorated with `functools.cache`; repeated calls with identical arguments in one process may return the same memoized `Path`. Package cache-clearing logic is expected to clear this memoization along with resetting the on-disk/in-process SVG cache so deleted cache paths are not reused.

### Component: Cache lifecycle interaction

`src.pyconify.api.svg_path` participates in the same SVG cache lifecycle as `svg()`: cache location and cache disabling come from the cache configuration established at import time, and package-level cache clearing resets both stored SVG files and the memoized `svg_path()` results. A cached path returned by this API should therefore be stable for repeated calls until the cache is cleared, while temporary paths are caller-visible files scheduled for best-effort process-exit cleanup.

## Freedesktop theme generation

This workflow builds a freedesktop-compatible icon theme directory from a mapping of freedesktop icon names to Iconify icon keys, fetching SVG bytes through the normal `pyconify.svg` behavior and writing both categorized SVG files and the required `index.theme` metadata.

### Component: Public theme builder

**Import Path**: `from pyconify import freedesktop_theme`
**Qualified symbol**: `src.pyconify.freedesktop.freedesktop_theme`

#### Function: `freedesktop_theme`

```python
def freedesktop_theme(
    name: str,
    icons: Mapping[str, str | Mapping[str, object]],
    comment: str = "pyconify-generated icon theme",
    base_directory: Path | str | None = None,
    **kwargs: object,
) -> Path: ...
```

**Parameters**
- `name`: theme directory name. The actual theme is created at `base / name`.
- `icons`: mapping from freedesktop icon names, such as `edit-clear` or `weather-overcast`, to either:
  - a single Iconify key string such as `"ic:sharp-clear"`, or
  - a mapping with schema `{"key": <iconify key string>, ...optional svg kwargs...}`.
- `comment`: value written to `Comment=` in `index.theme`.
- `base_directory`: base directory under which the theme directory is created. When provided, it is expanded with `expanduser()`, resolved, and created with parents as needed. When omitted, a temporary base directory is created with prefix `pyconify-theme-icons`, returned to the caller, and registered for best-effort recursive deletion at interpreter exit.
- `**kwargs`: shared SVG rendering options for every icon. Supported names are the same options accepted by `pyconify.svg`: `color`, `height`, `width`, `flip`, `rotate`, and `box`.

**Returns**
- `Path`: the **base directory**, not the theme subdirectory. For example, with `base_directory=tmp_path` and `name="mytheme"`, the return value is `tmp_path`, while files are written under `tmp_path / "mytheme"`.

**Icon placement and SVG writing**
- Directory placement is determined by a built-in freedesktop icon-name table. Known names are placed in their freedesktop context directories, e.g. `edit-clear` in `actions` and `weather-overcast` in `status`; unknown names fall back to `other`.
- The lookup key for placement is case-insensitive and strips any `.svg` suffix from the mapping key. The output filename preserves the original mapping key text and only forces the suffix to `.svg`.
- Each SVG is fetched by calling `pyconify.svg` with the Iconify key as a single positional string. For a mapping value, shared `**kwargs` are merged with the per-icon mapping, per-icon values win, `key` is required and removed from the SVG keyword arguments before the call.
- The function does not catch SVG-generation failures. Invalid Iconify keys, missing icons, network/request errors, or other exceptions from `pyconify.svg` abort the theme generation and propagate unchanged.

**`index.theme` output contract**
- The metadata file is written at `<base>/<name>/index.theme` as text using the platform default encoding.
- The generated text begins with a blank line, then an `[Icon Theme]` section containing exactly these fields in order: `Name={name}`, `Comment={comment}`, and `Directories={comma_joined_dirs}`.
- `Directories` contains only directories that received icons, sorted alphabetically and joined with commas, for example `Directories=actions,other,status`.
- One section is emitted for each used directory, in the same sorted order, with a blank line before each section. Each directory section contains:
  - `[{directory}]`
  - `Size=16`
  - `MinSize=8`
  - `MaxSize=512`
  - `Type=Scalable`
  - `Context={label}` when the directory has a known freedesktop context label. Important labels include `actions -> Actions`, `status -> Status`, and `other -> Other`.

**Raises**
- `ValueError("Expected 'key' in kwargs")` if an icon value is a mapping that does not contain `key` after merging.
- `TypeError(f"Expected icon name or dict, got {type(value)}")` if an icon value is neither a `str` nor a mapping.
- Any exception raised by `pyconify.svg` for the current icon is propagated unchanged.

The resulting base directory can be used as a freedesktop icon theme search path; the theme name is the `name` argument, and icons are addressed by the original freedesktop mapping keys such as `bell` or `edit-clear`.

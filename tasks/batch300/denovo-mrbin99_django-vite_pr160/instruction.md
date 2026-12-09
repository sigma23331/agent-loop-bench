Implement the Python repository from scratch in `/workspace/django-vite` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`django-vite` is a Django integration library for projects that build frontend assets with Vite. It bridges Django’s template and staticfiles workflows with Vite’s two operating modes: a development server with hot module replacement, and a production build driven by `manifest.json`. In practice, the package lets Django applications reference Vite entrypoints from templates without hard-coding dev-server URLs or compiled asset filenames.

The main interface is a set of Django template tags backed by a configurable Python asset loader. Projects configure one or more Vite apps through Django settings, then use tags such as `vite_asset`, `vite_preload_asset`, `vite_asset_url`, `vite_hmr_client`, `vite_react_refresh`, and legacy-browser helpers in templates. Under the hood, the loader selects the configured app, resolves URLs differently for development and production, reads and validates Vite manifests, and can be customized with alternate app-client or manifest-loading classes.

Major workflows include:
- **Configuration and app selection** through `DJANGO_VITE` settings, including multi-app setups and compatibility with older module-level settings.
- **Template-driven asset inclusion** for entry scripts, dependent CSS, modulepreload links, direct asset URLs, and optional custom HTML attributes.
- **Development support** for Vite’s HMR client and React refresh preamble when `dev_mode` is enabled.
- **Production asset resolution** through manifest parsing, Django staticfiles URL generation, and optional support for Vite’s legacy plugin polyfills and `nomodule` bundles.
- **Startup checks and extensibility** via Django app initialization, system checks for manifest problems, and hooks for custom manifest sources such as CDN or remote storage.

## Django-Vite configuration loading

This ability turns Django settings into cached per-app Vite clients. Configuration can come from the modern `DJANGO_VITE` mapping, deprecated single-app `DJANGO_VITE_*` settings, or a default fallback app when no django-vite settings are defined.

### Component: Public configuration surface

#### `DjangoViteConfig` and `DEFAULT_APP_NAME`

**Import Paths:**
- Canonical: `from django_vite.core.asset_loader import DjangoViteConfig, DEFAULT_APP_NAME`
- Public re-export for config only: `from django_vite import DjangoViteConfig`

**Signature:**
```python
class DjangoViteConfig(NamedTuple):
    dev_mode: bool = False
    dev_server_protocol: str = "http"
    dev_server_host: str = "localhost"
    dev_server_port: int = 5173
    static_url_prefix: str = ""
    manifest_path: Optional[Union[pathlib.Path, str]] = None
    legacy_polyfills_motif: str = "legacy-polyfills"
    ws_client_url: str = "@vite/client"
    react_refresh_url: str = "@react-refresh"
    app_client_class: str = "django_vite.core.asset_loader.DjangoViteAppClient"
```

`DEFAULT_APP_NAME` is the literal string `"default"`. It is used for the fallback app and for legacy single-app configuration.

`DjangoViteConfig` is the normalized settings object consumed by app clients. In the modern `settings.DJANGO_VITE` mapping, each value may be either a `DjangoViteConfig` instance or a plain dictionary accepted by `DjangoViteConfig(**value)`. A falsey or empty `DJANGO_VITE` mapping creates no apps by itself, so initialization continues to legacy settings and then to the fallback behavior.

### Component: Loader singleton contract

#### Class: `DjangoViteAssetLoader`

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAssetLoader`

**Signature:**
```python
class DjangoViteAssetLoader:
    _instance = None
    DJANGO_VITE = "DJANGO_VITE"
    LEGACY_DJANGO_VITE_SETTINGS: Dict[str, Optional[str]]

    def __init__(self) -> None: ...

    @classmethod
    def instance(cls) -> "DjangoViteAssetLoader": ...
```

Direct construction is not allowed: `DjangoViteAssetLoader()` raises `RuntimeError` with exactly `"Use the instance() method instead."`.

`instance()` creates the singleton on first use and returns the cached object afterwards. The class attribute `_instance` stores that singleton; clearing it is the supported way to force settings to be re-read in-process. The singleton has an observable `_apps` dictionary keyed by app name. Each value is an app-client object initialized from that app's `DjangoViteConfig`; legacy and fallback configuration populate `_apps["default"]`.

Initialization precedence is:
1. If `settings.DJANGO_VITE` is truthy, create one app per mapping item. Each app's `app_client_class` dotted path is imported with Django's import-string behavior and instantiated with `(config, app_name)`.
2. Then inspect deprecated module-level settings. If `DJANGO_VITE` is present at all and any legacy keys are also present, legacy values are ignored with a `DeprecationWarning`.
3. If no app was created by either source, create a fallback `"default"` app using `DjangoViteConfig()`.

Invalid `app_client_class` paths are not converted to check warnings. Import failures such as a missing module propagate during loader initialization, commonly as `ModuleNotFoundError`.

### Component: Legacy settings compatibility

`DjangoViteAssetLoader.LEGACY_DJANGO_VITE_SETTINGS` recognizes these deprecated setting names and maps them to `DjangoViteConfig` fields:

| Legacy setting | Config field |
|---|---|
| `DJANGO_VITE_DEV_MODE` | `dev_mode` |
| `DJANGO_VITE_DEV_SERVER_PROTOCOL` | `dev_server_protocol` |
| `DJANGO_VITE_DEV_SERVER_HOST` | `dev_server_host` |
| `DJANGO_VITE_DEV_SERVER_PORT` | `dev_server_port` |
| `DJANGO_VITE_STATIC_URL_PREFIX` | `static_url_prefix` |
| `DJANGO_VITE_MANIFEST_PATH` | `manifest_path` |
| `DJANGO_VITE_LEGACY_POLYFILLS_MOTIF` | `legacy_polyfills_motif` |
| `DJANGO_VITE_WS_CLIENT_URL` | `ws_client_url` |
| `DJANGO_VITE_REACT_REFRESH_URL` | `react_refresh_url` |
| `DJANGO_VITE_ASSETS_PATH` | `None` |

Legacy-setting presence is based on whether the attribute exists on Django settings, not on truthiness. For example, `DJANGO_VITE_DEV_MODE = False` still counts as a present legacy setting. `DJANGO_VITE_ASSETS_PATH` participates in presence detection and warning messages, but is not copied into `DjangoViteConfig`.

When only legacy settings are present, the loader emits a `DeprecationWarning` with this exact message shape, where the bracketed list is the recognized legacy keys in the mapping order shown above, filtered to the keys actually present:

```text
The settings [KEY1, KEY2] will be removed in future releases of django-vite. Please switch to defining your settings as DJANGO_VITE = {"default": {...},}.
```

It then builds a single default app with the copied legacy values and the default `DjangoViteAppClient`; legacy settings do not support selecting a custom `app_client_class`.

When `DJANGO_VITE` is present together with any legacy setting, the loader emits a `DeprecationWarning` with this exact message shape and ignores the legacy values:

```text
You're mixing the new DJANGO_VITE setting with these legacy settings: [KEY1, KEY2]. Those legacy settings will be ignored since you have a DJANGO_VITE setting configured. Please remove those legacy django-vite settings.
```

### Component: Startup integration and checks

#### `DjangoViteAppConfig.ready`

**Import Path:** `from django_vite.apps import DjangoViteAppConfig`

**Signature:**
```python
def ready(self) -> None: ...
```

On Django app startup, `ready()` eagerly initializes `DjangoViteAssetLoader.instance()` and registers the package check under Django's `staticfiles` check tag. This startup path does not suppress configuration/import errors from loader construction; only manifest parsing problems are deferred into manifest check warnings by the manifest layer.

#### `check_loader_instance`

**Import Path:** `from django_vite.apps import check_loader_instance`

**Signature:**
```python
def check_loader_instance(**kwargs): ...
```

`check_loader_instance(**kwargs)` returns `DjangoViteAssetLoader.instance().check(**kwargs)`. It returns a list of Django check warning objects: valid dev-mode, legacy, modern, and fallback configurations return `[]`; production manifest problems are reported by the manifest validation layer as warnings rather than by swallowing loader-construction failures.

## Per-app asset loader routing

`django-vite` routes template-facing asset, URL, HMR, React refresh, legacy, and check requests through one cached loader. The loader owns a mapping of configured Vite app names to per-app clients, so each request first selects the requested app, defaulting to the `"default"` app when no app is specified.

### Component: Singleton loader lifecycle

#### Class: `django_vite.core.asset_loader.DjangoViteAssetLoader`

**Import Path**: `from django_vite.core.asset_loader import DjangoViteAssetLoader`

**Signature:**
```python
class DjangoViteAssetLoader:
    _instance = None
    _apps: Dict[str, DjangoViteAppClient]
    DJANGO_VITE = "DJANGO_VITE"
    LEGACY_DJANGO_VITE_SETTINGS: Dict[str, Optional[str]]

    def __init__(self) -> None: ...

    @classmethod
    def instance(cls) -> "DjangoViteAssetLoader": ...
```

**Construction and state contract:**
- Direct construction is forbidden: `DjangoViteAssetLoader()` raises `RuntimeError` with the exact message `"Use the instance() method instead."`.
- `django_vite.core.asset_loader.DjangoViteAssetLoader.instance` is the only supported constructor. On first call, it creates the loader object, initializes `_apps` to an empty dictionary, applies settings, and caches the object in the class attribute `_instance`.
- `_instance` is initialized as `None`. Once it is non-`None`, later `instance()` calls return the same object and do not re-read Django settings. Resetting `DjangoViteAssetLoader._instance = None` makes the next `instance()` call rebuild `_apps` from the current settings.
- `_apps` is keyed by configured app name and stores the per-app client objects used for all routing.
- `DJANGO_VITE` is the literal settings key string used for configuration and missing-app error messages. `LEGACY_DJANGO_VITE_SETTINGS` is also exposed on the class for legacy setting support; its detailed mapping belongs to the configuration-loading behavior.

**Initialization behavior:**
`instance()` applies configuration sources in this order: modern `DJANGO_VITE` settings, legacy module-level settings, then the default fallback app. If no configuration creates any app clients, `_apps["default"]` is populated from the default `DjangoViteConfig()`. Errors raised while importing or constructing configured app clients, such as a bad `app_client_class` import path, are not swallowed by `instance()`.

### Component: App selection and routed loader methods

All public routing methods below are instance methods on `DjangoViteAssetLoader`. Each method resolves the `app` name before doing any downstream asset or manifest lookup. If the app name is not present in `_apps`, the method raises `django_vite.core.exceptions.DjangoViteConfigNotFoundError` with this exact message form:

```python
f"Cannot find {app} in {self.DJANGO_VITE} settings."
```

For example, an unknown app named `bad_app` produces a message containing `Cannot find bad_app in DJANGO_VITE settings.` This short-circuits before any asset-specific error can occur.

**Signatures and delegation contract:**
```python
def generate_vite_asset(
    self,
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...

def preload_vite_asset(
    self,
    path: str,
    app: str = DEFAULT_APP_NAME,
) -> str: ...

def generate_vite_asset_url(
    self,
    path: str,
    app: str = DEFAULT_APP_NAME,
) -> str: ...

def generate_vite_legacy_polyfills(
    self,
    app: str = DEFAULT_APP_NAME,
    nomodule: bool = True,
    **kwargs: Dict[str, str],
) -> str: ...

def generate_vite_legacy_asset(
    self,
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...

def generate_vite_ws_client(
    self,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...

def generate_vite_react_refresh_url(
    self,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

`DEFAULT_APP_NAME` is the literal app name `"default"`. After app selection, each loader method delegates to the selected app client without changing the asset path or HTML attributes:

| Loader method | Per-app client method called |
| --- | --- |
| `generate_vite_asset(path, app, **kwargs)` | `generate_vite_asset(path, **kwargs)` |
| `preload_vite_asset(path, app)` | `preload_vite_asset(path)` |
| `generate_vite_asset_url(path, app)` | `generate_vite_asset_url(path)` |
| `generate_vite_legacy_polyfills(app, nomodule, **kwargs)` | `generate_vite_legacy_polyfills(nomodule, **kwargs)` |
| `generate_vite_legacy_asset(path, app, **kwargs)` | `generate_vite_legacy_asset(path, **kwargs)` |
| `generate_vite_ws_client(app, **kwargs)` | `generate_vite_ws_client(**kwargs)` |
| `generate_vite_react_refresh_url(app, **kwargs)` | `generate_vite_react_refresh_url(**kwargs)` |

Because the selected client carries its own configuration, two apps may differ in development port, manifest path, `static_url_prefix`, and mode while using the same loader API. For an app configured as `external_vue_app` with `dev_server_port=5555` and `static_url_prefix="custom/prefix"`, development asset routing resolves `src/entry.js` through that app as `http://localhost:5555/static/custom/prefix/src/entry.js`; production routing for the same app uses its manifest and prefix, producing values such as `custom/prefix/assets/entry-5c085aac.js`.

### Component: System-check aggregation through the same singleton

#### Method: `DjangoViteAssetLoader.check`

**Signature:**
```python
def check(self, **kwargs) -> List[django.core.checks.Warning]: ...
```

**Behavior:**
- Accepts arbitrary `**kwargs` for compatibility with Django’s system-check calling convention.
- The kwargs are ignored by the loader; manifest checks are invoked with no arguments.
- Returns a flat `list` of `django.core.checks.Warning` objects by concatenating each configured app client’s `manifest.check()` result.
- Uses the same `_apps` mapping as asset routing, so all configured apps participate in validation.

#### Function: `django_vite.apps.check_loader_instance`

**Import Path**: `from django_vite.apps import check_loader_instance`

**Signature:**
```python
def check_loader_instance(**kwargs): ...
```

**Behavior:**
This public integration function returns `DjangoViteAssetLoader.instance().check(**kwargs)`. It is the Django app/checks entry point for the same singleton used by template tags, so it observes the same cached `_instance` lifecycle and the same per-app `_apps` map.

### Component: Template-facing consumers of routing

The template tag module imports the loader and calls `DjangoViteAssetLoader.instance()` for every public tag. The tags `vite_asset`, `vite_preload_asset`, `vite_asset_url`, `vite_hmr_client`, `vite_react_refresh`, `vite_legacy_polyfills`, and `vite_legacy_asset` therefore share the same app-selection behavior, default app name, cached configuration, and `DjangoViteConfigNotFoundError` contract described above. The template layer is only a consumer of this routing; app lookup and missing-app errors are loader responsibilities.

## Manifest parsing and validation

In production mode, `django-vite` loads Vite's decoded manifest data into named, cacheable entries, records the legacy-polyfill bundle when one is present, and reports manifest problems through Django checks without making app startup fatal.

### Component: Manifest client

#### Class: `django_vite.core.asset_loader.ManifestClient`

**Import Path**: `from django_vite.core.asset_loader import ManifestClient`

**Signature:**
```python
class ManifestClient:
    def __init__(self, config: DjangoViteConfig, app_name: str = DEFAULT_APP_NAME) -> None: ...
```

`ManifestClient` owns manifest access for one configured Vite app. It stores the original config in `self._config`, the app label in `self.app_name`, `self.dev_mode`, a normalized `pathlib.Path` in `self.manifest_path`, `self.legacy_polyfills_motif`, an entry cache `self._entries`, and `self.legacy_polyfills_entry`.

**Initialization lifecycle:**
- If `config.manifest_path` is provided as a string, it is converted to `Path`; if it is already a `Path`, it is kept as such.
- If `config.manifest_path` is omitted, `manifest_path` defaults to `Path(settings.STATIC_ROOT) / config.static_url_prefix / "manifest.json"`.
- `_entries` starts as an empty `Dict[str, ManifestEntry]`; `legacy_polyfills_entry` starts as `None`.
- When `dev_mode` is `False`, construction attempts one eager parse. On success, the returned `entries` and `legacy_polyfills_entry` are assigned to the instance cache. If that parse raises `DjangoViteManifestError`, the exception is swallowed and the initial empty cache remains, so later diagnostics can be produced by `check()`.
- When `dev_mode` is `True`, no manifest file is read during initialization.

### Component: Exposed manifest data shapes

`ManifestEntry` is the named-tuple-like value returned by `ManifestClient.get()` and contained in parsed output. Its observable fields and defaults are:
```python
class ManifestEntry(NamedTuple):
    file: str
    src: Optional[str] = None
    isEntry: Optional[bool] = False
    isDynamicEntry: Optional[bool] = False
    css: Optional[List[str]] = []
    imports: Optional[List[str]] = []
    dynamicImports: Optional[List[str]] = []
```
`file` is required for a valid entry; the other fields default as shown. Unknown keys from raw manifest entries are ignored during normalization.

`django_vite.core.asset_loader.ManifestClient.ParsedManifestOutput` is a nested named tuple on `ManifestClient`:
```python
class ManifestClient.ParsedManifestOutput(NamedTuple):
    entries: Dict[str, ManifestEntry] = {}
    legacy_polyfills_entry: Optional[ManifestEntry] = None
```
It is default-constructible; `ManifestClient.ParsedManifestOutput()` represents an empty parsed result and is the dev-mode parse result.

### Component: Manifest loading, lookup, and checks

#### `ManifestClient.load_manifest`

**Signature:**
```python
def load_manifest(self): ...
```

The base implementation reads JSON text from `self.manifest_path` and returns the decoded Python object. Subclasses may override this method for remote or custom manifest sources, but the override must return a decoded mapping in Vite manifest shape: manifest key string to dict-like entry data. It must not return raw JSON text, bytes, or a file path.

#### `ManifestClient.get`

**Signature:**
```python
def get(self, path: str) -> ManifestEntry: ...
```

Returns the cached `ManifestEntry` for `path` from `self._entries`.

**Raises:**
- `django_vite.core.exceptions.DjangoViteAssetNotFoundError` when `path` is not cached, including when the cache is empty because dev mode skipped parsing or production parsing failed. The exact message is:
```python
f"Cannot find {path} for app={self.app_name} in Vite manifest at {self.manifest_path}"
```

#### `ManifestClient.check`

**Signature:**
```python
def check(self) -> List[Warning]: ...
```

Returns `[]` in dev mode without attempting to read the manifest. In production mode it calls `self._parse_manifest()` only for validation; this validation parse does not refresh `self._entries` or `self.legacy_polyfills_entry`.

On parse success it returns `[]`. On `DjangoViteManifestError`, it returns a one-item list containing `django.core.checks.Warning` constructed with the caught exception as the warning message, `id="django_vite.W001"`, and this exact hint text:
```text
Make sure you have generated a manifest file, and that DJANGO_VITE["{app_name}"]["manifest_path"] points to the correct location.
```
where `{app_name}` is `self.app_name`.

### Component: Parsing and validation

#### Method: `django_vite.core.asset_loader.ManifestClient._parse_manifest`

`django_vite.core.asset_loader.ManifestClient._parse_manifest` is an instance method on `ManifestClient`; no separate import path is used.

**Signature:**
```python
def _parse_manifest(self) -> ManifestClient.ParsedManifestOutput: ...
```

**Behavior:**
- If `self.dev_mode` is `True`, returns `self.ParsedManifestOutput()` immediately and does not call `load_manifest()`.
- Otherwise, calls `load_manifest()` and normalizes each manifest item into a `ManifestEntry`.
- The returned `entries` mapping preserves the original manifest keys and maps each key to its normalized `ManifestEntry`.
- Only these raw entry keys are retained: `file`, `src`, `isEntry`, `isDynamicEntry`, `css`, `imports`, and `dynamicImports`; any additional raw manifest keys are ignored.
- A legacy polyfill entry is detected by substring matching on the manifest key: if `self.legacy_polyfills_motif` appears in the key, that entry becomes `legacy_polyfills_entry`. If multiple keys match, the last matching key encountered in manifest iteration order wins. The default motif from `DjangoViteConfig` is `"legacy-polyfills"`.
- Dynamic-entry data is accepted through the `isDynamicEntry` and `dynamicImports` fields.
- `_parse_manifest()` returns parsed data; by itself it does not mutate `self._entries` or `self.legacy_polyfills_entry`. Construction assigns its result during the eager production parse, while `check()` uses it for validation only.

**Raises:**
- `django_vite.core.exceptions.DjangoViteManifestError` for any exception during manifest loading, iteration, entry filtering, or `ManifestEntry` construction, including missing files, malformed JSON, non-mapping manifest data, and malformed entries such as entries missing the required `file` field. The exact message format is:
```python
f"Cannot read Vite manifest file for app {self.app_name} at {self.manifest_path} : {str(error)}"
```

### Component: Cross-module interactions

`DjangoViteAppClient` creates one `ManifestClient` per configured app and uses its cache for production asset lookup. `DjangoViteAssetLoader.check()` aggregates each app client's manifest `check()` results, which is the path used by Django startup checks. Custom app clients can provide a `ManifestClient` subclass with a different `load_manifest()` source while keeping the same `django_vite.core.asset_loader.ManifestClient._parse_manifest` normalization and validation contract.

## Development and production URL resolution

This ability resolves a Vite asset path to the correct URL for the selected app: development mode returns a Vite dev-server URL, while production mode resolves the path through the parsed manifest and then applies the package’s production static URL rules.

### Component: App-client URL resolution

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAppClient, DjangoViteConfig`

#### Class: `DjangoViteConfig`

`DjangoViteAppClient` reads the URL-related behavior from these `DjangoViteConfig` fields:

```python
class DjangoViteConfig(NamedTuple):
    dev_mode: bool = False
    dev_server_protocol: str = "http"
    dev_server_host: str = "localhost"
    dev_server_port: int = 5173
    static_url_prefix: str = ""
    manifest_path: Optional[Union[pathlib.Path, str]] = None
    legacy_polyfills_motif: str = "legacy-polyfills"
    ws_client_url: str = "@vite/client"
    react_refresh_url: str = "@react-refresh"
    app_client_class: str = "django_vite.core.asset_loader.DjangoViteAppClient"
```

For this ability, `dev_mode` selects the branch, `dev_server_*` controls the dev-server origin, `static_url_prefix` is applied in both modes, and `manifest_path` controls the production manifest source.

#### Class: `DjangoViteAppClient`

```python
class DjangoViteAppClient:
    ManifestClient = ManifestClient

    def __init__(self, config: DjangoViteConfig, app_name: str = DEFAULT_APP_NAME) -> None: ...
    def get_dev_server_url(self, path: str) -> str: ...
    def get_production_server_url(self, path: str) -> str: ...
    def generate_vite_asset_url(self, path: str) -> str: ...
```

The constructor copies the config fields needed for URL generation onto the instance and eagerly creates `self.manifest = self.ManifestClient(config, app_name)`, so production URL calls use the app-specific parsed manifest/cache.

##### `get_dev_server_url(self, path: str) -> str`

Builds a full dev-server URL for `path`.

Behavior contract:
- The URL origin is `"{dev_server_protocol}://{dev_server_host}:{dev_server_port}"`.
- The path portion combines `settings.STATIC_URL`, `static_url_prefix`, and `path` with normalized slash handling.
- With `settings.STATIC_URL == "/static/"` and default dev-server settings, `get_dev_server_url("src/entry.ts")` returns `http://localhost:5173/static/src/entry.ts`.
- `static_url_prefix` values with or without a trailing slash normalize to the same output; both `"custom/prefix"` and `"custom/prefix/"` produce `http://localhost:5173/static/custom/prefix/src/entry.ts` for `src/entry.ts`.
- Per-app config affects this directly; for example `dev_server_port=5555` changes the origin to `http://localhost:5555` while preserving the same static path rules.

##### `get_production_server_url(self, path: str) -> str`

Builds the final production URL for a compiled asset file path such as `assets/entry-29e38a60.js`. The argument is already the compiled file path, usually from a manifest entry’s `file` field.

Behavior contract:
1. Start with `path` unchanged.
2. If `static_url_prefix` is non-empty, prepend it and normalize a missing trailing slash. Both `"custom/prefix"` and `"custom/prefix/"` produce `custom/prefix/assets/entry-29e38a60.js`.
3. If `django.contrib.staticfiles` is installed, return `django.contrib.staticfiles.storage.staticfiles_storage.url(production_server_url)`.
4. If `django.contrib.staticfiles` is not installed, return the relative `production_server_url` unchanged.

Therefore the default production form is a relative path such as `assets/entry-29e38a60.js`; `/static/assets/entry-29e38a60.js` appears when Django staticfiles is installed and its storage resolves that relative path through `STATIC_URL`.

##### `generate_vite_asset_url(self, path: str) -> str`

Returns only the resolved URL string and does not generate any surrounding HTML or dependency URLs.

Behavior contract:
- In development mode, returns `self.get_dev_server_url(path)`.
- In production mode, calls `self.manifest.get(path)`, takes the returned manifest entry’s `file`, and returns `self.get_production_server_url(manifest_entry.file)`.
- For `src/entry.ts`, the default dev result is `http://localhost:5173/static/src/entry.ts`; the default production result without staticfiles is `assets/entry-29e38a60.js`.

**Raises:** `DjangoViteAssetNotFoundError` from `django_vite.core.exceptions` when the manifest lookup fails in production.

### Component: Manifest lookup dependency

**Import Path:** `from django_vite.core.asset_loader import ManifestClient`

`ManifestClient` is the production lookup dependency used by `DjangoViteAppClient.generate_vite_asset_url(...)`.

```python
class ManifestClient:
    def get(self, path: str) -> ManifestEntry: ...
```

`get(path)` returns the parsed manifest entry for the original Vite source key, such as `src/entry.ts`. Missing keys raise `DjangoViteAssetNotFoundError` with the exact message:

```text
Cannot find {path} for app={app_name} in Vite manifest at {manifest_path}
```

The returned entry must expose at least a `file: str` attribute/field, because URL resolution passes that value into `get_production_server_url(...)`.

### Component: Loader and template-facing URL API

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAssetLoader, DEFAULT_APP_NAME`

#### Class: `DjangoViteAssetLoader`

```python
class DjangoViteAssetLoader:
    def generate_vite_asset_url(self, path: str, app: str = DEFAULT_APP_NAME) -> str: ...
```

Selects the configured app client and delegates to `app_client.generate_vite_asset_url(path)`. `DEFAULT_APP_NAME` is the string `"default"`.

**Raises:** `DjangoViteConfigNotFoundError` from `django_vite.core.exceptions` if `app` is not configured. The missing-app message is exactly:

```text
Cannot find {app} in DJANGO_VITE settings.
```

#### Template tag: `vite_asset_url`

**Import Path:** `from django_vite.templatetags.django_vite import vite_asset_url`

```python
def vite_asset_url(path: str, app: str = DEFAULT_APP_NAME) -> str: ...
```

Registered as a Django `simple_tag`. Unlike the HTML-producing tags, it is not wrapped with `mark_safe`, because it returns a plain URL string rather than an HTML fragment.

Behavior contract:
- Uses a plain Python `assert path is not None` before delegating; it does not convert a `None` path into a custom exception.
- Delegates to `DjangoViteAssetLoader.instance().generate_vite_asset_url(path, app)`.
- Returns only the URL for the requested asset. It does not include dependent CSS, imported JS chunks, preloads, or script/link tags.
- Missing production manifest entries propagate as `DjangoViteAssetNotFoundError` during template rendering.
- Unknown app names propagate as `DjangoViteConfigNotFoundError` from the loader.

### Related exceptions

**Import Path:** `from django_vite.core.exceptions import DjangoViteAssetNotFoundError, DjangoViteConfigNotFoundError`

- `DjangoViteAssetNotFoundError` is raised for missing production manifest entries exposed through `generate_vite_asset_url(...)` and `vite_asset_url`.
- `DjangoViteConfigNotFoundError` is raised before URL generation when loader routing cannot find the requested app name.

## Asset tag generation

This ability renders the main HTML for including a Vite JavaScript/TypeScript entrypoint: a module script in development, and in production a manifest-backed group of stylesheet links, the main module script, and modulepreload links for imported chunks.

### Component: Public template tag contract

**Import Path**: `from django_vite.templatetags.django_vite import vite_asset`

#### Template tag: `vite_asset`

```python
def vite_asset(
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

**Template usage:** after `{% load django_vite %}`, call `{% vite_asset "src/entry.ts" %}` or pass a configured app name with `{% vite_asset "src/entry.ts" app="external_app" %}`.

**Parameters:**
- `path`: the Vite source path / manifest key to include. It must be supplied; omitting it in a template raises Django `TemplateSyntaxError` while parsing the template.
- `app`: Vite app name, defaulting to `DEFAULT_APP_NAME` (`"default"`).
- `**kwargs`: extra HTML attributes to render on generated tags. Attribute names convert underscores to hyphens, so `data_item_track="reload"` renders as `data-item-track="reload"`.

**Returns:**
- In development mode, one safe HTML `<script>` tag whose `src` is the selected app's development-server URL for `path` and whose default attribute set includes `type="module"`.
- In production mode, a safe HTML string containing all generated tags joined by `"\n"`, with no wrapper element and no trailing newline.

**Raises / propagation:**
- `django_vite.core.exceptions.DjangoViteConfigNotFoundError` if `app` is not configured; the message is `Cannot find {app} in DJANGO_VITE settings.`
- `django_vite.core.exceptions.DjangoViteAssetNotFoundError` if `path` or a required imported manifest entry is missing in production. The template tag does not wrap this exception.

### Component: Loader and app-client delegation

**Import Path**: `from django_vite.core.asset_loader import DjangoViteAssetLoader, DEFAULT_APP_NAME`

#### Method: `DjangoViteAssetLoader.generate_vite_asset`

```python
def generate_vite_asset(
    self,
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

The singleton loader adds only app selection. It resolves `app` to its configured client and returns the selected client's `generate_vite_asset(path, **kwargs)` result unchanged. Unknown-app errors are raised at this level; manifest lookup and rendering errors propagate from the app client.

**Import Path**: `from django_vite.core.asset_loader import DjangoViteAppClient`

#### Method: `DjangoViteAppClient.generate_vite_asset`

```python
def generate_vite_asset(
    self,
    path: str,
    **kwargs: Dict[str, str],
) -> str: ...
```

This method owns the per-app HTML generation. All URLs used by this method come from the shared URL-resolution behavior: development uses `get_dev_server_url(path)`, while production resolves manifest files through `get_production_server_url(...)`.

### Component: Development output

When `self.dev_mode` is true, `DjangoViteAppClient.generate_vite_asset(...)` returns exactly one script tag for `path`:

- The URL is the app's dev-server URL; default settings render `src="http://localhost:5173/static/src/entry.ts"` for `src/entry.ts`.
- Default attributes are `{"type": "module"}`.
- `**kwargs` are merged after defaults for this script, so callers can add attributes or override defaults.

### Component: Production output

When `self.dev_mode` is false, `DjangoViteAppClient.generate_vite_asset(...)` first resolves `path` with the manifest. The returned string is `"\n".join(tags)` in this exact order:

1. Stylesheet `<link rel="stylesheet" ... />` tags for CSS discovered from the entry and its imported JavaScript chunks.
2. The main entry `<script>` tag for `manifest_entry.file`.
3. One modulepreload `<link>` tag for each item in the requested entry's direct `manifest_entry.imports` list.

The main production script defaults to `type="module"` and `crossorigin=""`. Modulepreload links default to `type="text/javascript"`, `crossorigin="anonymous"`, `rel="modulepreload"`, and `as="script"`. `**kwargs` are applied to every generated production tag: stylesheet links, the main script, and modulepreload links. For script and modulepreload tags, kwargs are merged after default attributes, so defaults such as `crossorigin`, `rel`, or `as` can be overridden where that tag type defines them. Stylesheet links always retain their stylesheet `rel` and resolved `href` while also receiving the custom attributes.

Production URLs preserve the configured `static_url_prefix` normalization and staticfiles behavior defined by URL resolution. For example, if staticfiles integration is active, compiled production paths are passed through Django's staticfiles storage before being placed in tag attributes.

### Component: Dependency inclusion rules

Production CSS discovery is recursive over manifest `imports`: imported chunks are visited before the current asset's own `css` list, so imported CSS appears before the current entry's CSS. The traversal preserves manifest list order while suppressing duplicate CSS paths and already-seen JavaScript imports; circular import graphs must not cause infinite recursion or duplicate stylesheet output.

JavaScript modulepreload generation is intentionally narrower than CSS discovery. Only the requested entry's direct `manifest_entry.imports` are rendered as modulepreload links. Imported chunks' own imports and `dynamicImports` are not recursively emitted as JS preload tags by this asset tag workflow.

## Asset preloading and direct URLs

This ability provides the lightweight asset APIs: one path renders only preload `<link>` tags for a Vite entry and its manifest dependencies, while the other returns a single resolved URL for embedding in caller-owned markup.

### Component: Public template tags

**Import Path:** `from django_vite.templatetags.django_vite import vite_preload_asset, vite_asset_url`

Both functions are registered in `django_vite.templatetags.django_vite` as Django `simple_tag`s and are available after `{% load django_vite %}`. Their `path` argument is required in template syntax; omitting it raises Django `TemplateSyntaxError` during template parsing. The Python function bodies also assert `path is not None` before delegating.

#### `vite_preload_asset`

```python
def vite_preload_asset(path: str, app: str = DEFAULT_APP_NAME) -> str: ...
```

- Returns preload HTML for `path` by calling `DjangoViteAssetLoader.instance().preload_vite_asset(path, app)`.
- `app` defaults to `DEFAULT_APP_NAME`, the literal string `"default"`.
- The tag is marked safe because it returns HTML. In development mode it renders `""`; in production it returns newline-separated `<link>` tags.
- Production lookup failures propagate as `django_vite.core.exceptions.DjangoViteAssetNotFoundError`.

#### `vite_asset_url`

```python
def vite_asset_url(path: str, app: str = DEFAULT_APP_NAME) -> str: ...
```

- Returns only the resolved URL by calling `DjangoViteAssetLoader.instance().generate_vite_asset_url(path, app)`.
- This tag is registered as a `simple_tag` but is not marked safe; it returns a plain URL string, not HTML.
- It resolves one asset only and does not include URLs for CSS files or imported JavaScript chunks.
- With default development settings, `src/entry.ts` resolves to `http://localhost:5173/static/src/entry.ts`. With the repository’s default production manifest and no staticfiles rewriting, the same asset resolves to `assets/entry-29e38a60.js`.

### Component: Loader-level routing

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAssetLoader, DEFAULT_APP_NAME`

**Related exceptions:** `from django_vite.core.exceptions import DjangoViteAssetNotFoundError, DjangoViteConfigNotFoundError`

`DjangoViteAssetLoader` is the singleton router used by the template tags. For this ability, it resolves the configured app before performing any asset lookup.

```python
def preload_vite_asset(self, path: str, app: str = DEFAULT_APP_NAME) -> str: ...
def generate_vite_asset_url(self, path: str, app: str = DEFAULT_APP_NAME) -> str: ...
```

**Behavior:**
- `preload_vite_asset(...)` selects the app client and delegates to `app_client.preload_vite_asset(path)`.
- `generate_vite_asset_url(...)` selects the app client and delegates to `app_client.generate_vite_asset_url(path)`.
- If `app` is not configured, app lookup raises `DjangoViteConfigNotFoundError` before manifest lookup. The shared message contract is:
  ```python
  f"Cannot find {app} in DJANGO_VITE settings."
  ```

### Component: App-client preload and direct URL behavior

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAppClient`

`DjangoViteAppClient` owns the per-app behavior after routing. These methods honor the selected app’s `dev_mode`, Vite dev-server settings, `static_url_prefix`, manifest path, and production URL resolver.

```python
def preload_vite_asset(self, path: str) -> str: ...
def generate_vite_asset_url(self, path: str) -> str: ...
```

#### `DjangoViteAppClient.preload_vite_asset`

- In development mode, returns `""` exactly.
- In production mode, resolves `path` through the parsed manifest. If `path` or a needed manifest dependency is absent, `ManifestClient.get(...)` raises `DjangoViteAssetNotFoundError` with a message of the form `Cannot find {path} for app={app_name} in Vite manifest at {manifest_path}`.
- The returned string is newline-joined HTML in this stable order:
  1. a modulepreload link for the requested entry’s compiled JS file;
  2. CSS preload links discovered recursively through the entry’s import graph, following manifest import order, omitting duplicate CSS, and avoiding repeated JS traversal;
  3. one modulepreload link for each direct JavaScript import listed on the requested entry, in manifest order. JavaScript preload emission is not recursive beyond those direct imports.
- Every emitted `href` is converted with the same production URL resolver used by normal asset tags and `vite_asset_url`: the entry file, every CSS dependency, and every direct JS import all pass through `get_production_server_url(...)` before rendering.
- Modulepreload links use `type="text/javascript"`, `crossorigin="anonymous"`, `rel="modulepreload"`, and `as="script"`.
- CSS dependencies render as preload links with `rel="preload"`, `href="..."`, and `as="style"`.

#### `DjangoViteAppClient.generate_vite_asset_url`

- In development mode, returns `get_dev_server_url(path)`, so the result includes the configured protocol, host, port, Django `STATIC_URL`, and any `static_url_prefix`.
- In production mode, looks up `path` in the manifest and returns `get_production_server_url(manifest_entry.file)`.
- Production URL resolution is shared with the rest of the asset system: `static_url_prefix` is prepended when configured, with or without a trailing slash in the setting, and if `django.contrib.staticfiles` is installed the final value is produced via `staticfiles_storage.url(...)`. For example, a compiled file such as `assets/entry-29e38a60.js` may become `custom/prefix/assets/entry-29e38a60.js` with a prefix or `/static/assets/entry-29e38a60.js` when Django staticfiles storage is active.
- Missing production manifest entries raise `DjangoViteAssetNotFoundError`; no dependency lookup is performed for this URL-only method.

### Component: Shared rendering and URL invariants

Preload output is production-only HTML, while direct URL output is available in both development and production. All production URLs emitted by this ability must use the app client’s production URL resolver rather than raw manifest paths, so multi-app configuration, `static_url_prefix`, and staticfiles-storage behavior remain consistent with full asset tag generation. CSS preload discovery follows the same recursive, deduplicating CSS dependency rules as the main asset-tag workflow, but preload-specific JavaScript links are limited to the requested entry’s direct imports.

## HMR and React refresh helpers

This ability provides the development-only bootstrap tags used by Vite pages: an external HMR client script and, for React projects, the inline React Refresh preamble. Both helpers are Django template tags that select a configured Vite app, honor that app's dev-server URL settings, and allow caller-provided script attributes such as CSP nonces.

### Component: Public template tags

Templates use these helpers after loading the tag library:

```django
{% load django_vite %}
{% vite_hmr_client %}
{% vite_react_refresh %}
```

#### Function: `django_vite.templatetags.django_vite.vite_hmr_client`

**Import Path**: `from django_vite.templatetags.django_vite import vite_hmr_client`

**Signature:**
```python
def vite_hmr_client(app: str = DEFAULT_APP_NAME, **kwargs: Dict[str, str]) -> str
```

**Template role:** registered as a Django `simple_tag` and marked safe.

**Parameters:**
- `app`: configured Vite app name. Defaults to `DEFAULT_APP_NAME`, the literal app name `"default"`.
- `**kwargs`: extra HTML attributes for the generated `<script>` tag.

**Returns:**
- In development mode for the selected app, an external script tag with a `src` attribute pointing at that app's Vite HMR client URL.
- When the selected app has `dev_mode=False`, `""` exactly.

**Observable behavior:**
- The generated HMR tag is a normal external `<script ... src="..."></script>` tag.
- The default script attributes include `type="module"`; HMR kwargs are merged with those defaults, so additional attributes such as `blocking="render"` appear on the tag, and default attributes may be overridden by a same-named kwarg.
- Attribute names are HTML-normalized by replacing underscores with hyphens.
- With default development settings, the rendered `src` is `http://localhost:5173/static/@vite/client`.
- Overriding dev-server protocol, host, port, `static_url_prefix`, or `ws_client_url` changes the `src`; for example, `https`, host `127.0.0.2`, port `5174`, prefix `custom/prefix`, and HMR path `foo/bar` render `https://127.0.0.2:5174/static/custom/prefix/foo/bar`.
- Unknown app names propagate `django_vite.core.exceptions.DjangoViteConfigNotFoundError` from the shared loader; the message is `Cannot find {app} in DJANGO_VITE settings.`

#### Function: `django_vite.templatetags.django_vite.vite_react_refresh`

**Import Path**: `from django_vite.templatetags.django_vite import vite_react_refresh`

**Signature:**
```python
def vite_react_refresh(app: str = DEFAULT_APP_NAME, **kwargs: Dict[str, str]) -> str
```

**Template role:** registered as a Django `simple_tag` and marked safe. Use it only for React projects that need Vite React Refresh support.

**Parameters:**
- `app`: configured Vite app name. Defaults to `DEFAULT_APP_NAME` (`"default"`).
- `**kwargs`: extra HTML attributes for the inline `<script>` tag, commonly `nonce="..."` for CSP.

**Returns:**
- In development mode for the selected app, an inline `<script>` block.
- When the selected app has `dev_mode=False`, `""` exactly.

**Observable behavior:**
- The React Refresh output is inline JavaScript: it has no `src` attribute.
- The `<script>` tag always includes `type="module"`. Extra kwargs are serialized as additional attributes on that same tag; they do not replace the fixed `type="module"` contract.
- Attribute names are HTML-normalized by replacing underscores with hyphens, and values are preserved. For example, `nonce="woo-nonce"` renders as a `nonce` attribute with value `woo-nonce`.
- The script text imports the refresh runtime from the resolved dev-server URL for `react_refresh_url`, calls `RefreshRuntime.injectIntoGlobalHook(window)`, defines `window.$RefreshReg$` and `window.$RefreshSig$`, and contains the marker assignment `window.__vite_plugin_react_preamble_installed__ = true`.
- With default development settings, the script body contains `http://localhost:5173/static/@react-refresh`.
- Overriding dev-server protocol, host, port, `static_url_prefix`, or `react_refresh_url` changes the URL embedded in the inline script; for example, the settings described above with React refresh path `foo/bar` embed `https://127.0.0.2:5174/static/custom/prefix/foo/bar`.
- Unknown app names propagate `django_vite.core.exceptions.DjangoViteConfigNotFoundError` from the shared loader, with the same message contract as `vite_hmr_client`.

### Component: Shared routing and configuration

Both public tags delegate through the singleton asset loader rather than constructing URLs directly:

```python
DjangoViteAssetLoader.generate_vite_ws_client(app: str = DEFAULT_APP_NAME, **kwargs: Dict[str, str]) -> str
DjangoViteAssetLoader.generate_vite_react_refresh_url(app: str = DEFAULT_APP_NAME, **kwargs: Dict[str, str]) -> str
```

Each loader method first selects the configured app client for `app`; if the app is missing, the shared unknown-app error is raised before any HTML is generated. The selected app client then decides whether to emit HTML based on its `dev_mode` flag and generates the final tag content.

Configuration fields that affect these helpers are:
- `dev_mode`: must be true for either helper to emit HTML.
- `dev_server_protocol`, `dev_server_host`, and `dev_server_port`: form the dev-server origin.
- `static_url_prefix`: inserted between `STATIC_URL` and the helper path when building dev URLs.
- `ws_client_url`: HMR client path, defaulting to `"@vite/client"`.
- `react_refresh_url`: React Refresh runtime path, defaulting to `"@react-refresh"`.

The same fields can be supplied through modern per-app `DJANGO_VITE` settings or the corresponding legacy module-level settings, so multi-app projects can render different HMR and React-refresh URLs by passing `app="..."` to the template tags.

## Legacy browser asset support

This ability adds the production-only HTML needed when a Vite build uses `@vitejs/plugin-legacy`: one helper renders the detected legacy polyfills bundle, and another renders a `nomodule` script for a manifest asset. In development mode, both helpers return an empty string.

### Component: Legacy polyfill configuration and discovery

`DjangoViteConfig` includes the legacy-polyfill discovery setting:

```python
class DjangoViteConfig(NamedTuple):
    legacy_polyfills_motif: str = "legacy-polyfills"
```

The deprecated module-level setting `DJANGO_VITE_LEGACY_POLYFILLS_MOTIF` maps to the same field when legacy settings are used.

Production manifest parsing records at most one cached polyfills entry for this feature. A manifest key is considered the polyfills bundle when the configured `legacy_polyfills_motif` is contained in that key as a substring; if more than one key matches, the later matching manifest item wins. If no key matches, the polyfills rendering API raises `django_vite.core.exceptions.DjangoViteAssetNotFoundError` with the exact message:

```text
Vite legacy polyfills not found in manifest at {manifest_path}
```

### Component: Template tag entry points

**Import Path:** `from django_vite.templatetags.django_vite import vite_legacy_polyfills, vite_legacy_asset`

#### `vite_legacy_polyfills`

```python
def vite_legacy_polyfills(
    app: str = DEFAULT_APP_NAME,
    nomodule: bool = True,
    **kwargs: Dict[str, str],
) -> str: ...
```

Renders the legacy polyfills `<script>` tag for the selected Vite app.

- Registered as a Django `simple_tag` and marked safe.
- Delegates to the singleton loader method `DjangoViteAssetLoader.generate_vite_legacy_polyfills(app, nomodule, **kwargs)`.
- Returns `""` when the selected app is in development mode.
- In production, returns one normal `<script ... src="..."></script>` tag. By default the tag includes `crossorigin=""` and `nomodule=""`.
- Extra keyword arguments are rendered as HTML attributes; underscores in attribute names are converted to hyphens by the shared tag rendering rules.
- Unknown app names raise `django_vite.core.exceptions.DjangoViteConfigNotFoundError` through loader routing before manifest/polyfill lookup.
- If the configured motif did not identify a polyfills entry, raises `DjangoViteAssetNotFoundError` with `Vite legacy polyfills not found in manifest at {manifest_path}`.

#### `vite_legacy_asset`

```python
def vite_legacy_asset(
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

Renders a production-only legacy `<script>` tag for a manifest entry.

- Registered as a Django `simple_tag` and marked safe.
- Asserts `path is not None` before delegating.
- Delegates to `DjangoViteAssetLoader.generate_vite_legacy_asset(path, app, **kwargs)`.
- Returns `""` when the selected app is in development mode.
- In production, resolves `path` from the manifest and renders one `<script>` tag with the resolved compiled file URL as `src`.
- The effective contract does **not** enforce that `path` contains `-legacy`; any manifest key may be rendered as a `nomodule` script if it exists.
- Unknown app names raise `DjangoViteConfigNotFoundError` through loader routing.
- Missing manifest entries propagate `django_vite.core.exceptions.DjangoViteAssetNotFoundError` from manifest lookup with the message shape:

```text
Cannot find {path} for app={app_name} in Vite manifest at {manifest_path}
```

### Component: Loader and app-client legacy generation

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAssetLoader, DjangoViteAppClient`

#### Loader methods

```python
def DjangoViteAssetLoader.generate_vite_legacy_polyfills(
    self,
    app: str = DEFAULT_APP_NAME,
    nomodule: bool = True,
    **kwargs: Dict[str, str],
) -> str: ...

def DjangoViteAssetLoader.generate_vite_legacy_asset(
    self,
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

Both loader methods first resolve the configured app name using the shared loader routing contract. If `app` is absent from the configured `DJANGO_VITE` apps, they raise `DjangoViteConfigNotFoundError` with:

```text
Cannot find {app} in DJANGO_VITE settings.
```

After app resolution, the loader delegates unchanged to the selected `DjangoViteAppClient`.

#### App-client methods

```python
def DjangoViteAppClient.generate_vite_legacy_polyfills(
    self,
    nomodule: bool = True,
    **kwargs: Dict[str, str],
) -> str: ...

def DjangoViteAppClient.generate_vite_legacy_asset(
    self,
    path: str,
    **kwargs: Dict[str, str],
) -> str: ...
```

`generate_vite_legacy_polyfills` returns `""` in development mode. In production it reads the cached polyfills manifest entry, resolves that entry's `file` through `get_production_server_url(...)`, and renders it with the shared script tag generator. Attribute precedence is:

1. start with `crossorigin=""`,
2. merge `**kwargs`, allowing callers to override `crossorigin` or add attributes,
3. if the `nomodule` parameter is true, set `nomodule=""` after merging kwargs.

Because `nomodule` is applied last when `nomodule=True`, a caller cannot override or remove that attribute through `kwargs` in that mode. When `nomodule=False`, no `nomodule` attribute is added by the method, but a caller-supplied `nomodule` key in `kwargs` is still rendered.

`generate_vite_legacy_asset` returns `""` in development mode. In production it resolves `path` through manifest lookup, passes the compiled `file` value through `get_production_server_url(...)`, and renders a script tag. Its default attributes are merged as `nomodule=""` and `crossorigin=""` first, then `**kwargs`; therefore callers may override either default for this helper.

Both app-client methods use the same production URL resolution as normal production assets. `static_url_prefix` normalization and `django.contrib.staticfiles` storage URL rewriting therefore apply to legacy polyfill and legacy asset `src` values exactly as they do for regular Vite assets. The rendered script tag shape is the shared script format: `<script {attrs} src="{url}"></script>`, with all attributes serialized as `key="value"` and Python underscores in attribute names converted to hyphens.

## Template tag integration

This ability is the Django template-facing layer for `django-vite`: after `{% load django_vite %}`, templates can call registered tags that perform minimal argument checks, choose a configured Vite app through the singleton loader, and return safe HTML or plain URLs from the lower-level asset workflows.

### Component: Template tag module contract

**Import Path:** `django_vite.templatetags.django_vite`

The module defines `register = template.Library()` and registers these tag names as Django `simple_tag`s: `vite_hmr_client`, `vite_asset`, `vite_preload_asset`, `vite_asset_url`, `vite_legacy_polyfills`, `vite_legacy_asset`, and `vite_react_refresh`.

Safety contract:
- Marked safe with `mark_safe`: `vite_hmr_client`, `vite_asset`, `vite_preload_asset`, `vite_legacy_polyfills`, `vite_legacy_asset`, and `vite_react_refresh`.
- Not marked safe: `vite_asset_url`, because it returns only a URL string rather than complete HTML.

Path precondition: `vite_asset`, `vite_preload_asset`, `vite_asset_url`, and `vite_legacy_asset` each assert `path is not None` before delegating. When a required positional path is omitted in template syntax, Django raises `TemplateSyntaxError` while parsing the template; manifest/configuration failures occur later while rendering.

### Component: Main asset template tag

#### Function: `django_vite.templatetags.django_vite.vite_asset`

**Import Path:** `from django_vite.templatetags.django_vite import vite_asset`

**Template usage:** `{% load django_vite %}` then `{% vite_asset "src/entry.ts" %}` or `{% vite_asset "src/entry.ts" app="external_app" %}`.

**Signature:**
```python
def vite_asset(
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

**Behavior:**
- Registered as a Django `simple_tag` named `vite_asset` and wrapped with `mark_safe`.
- Performs `assert path is not None`.
- Delegates exactly to `DjangoViteAssetLoader.instance().generate_vite_asset(path, app, **kwargs)`.
- `app` defaults to `DEFAULT_APP_NAME` (`"default"`) and is forwarded unchanged for per-app routing.
- `**kwargs` are forwarded unchanged to the loader; downstream rendering applies them to the generated asset tags and normalizes underscores in HTML attribute names.

**Returns:** HTML for including the requested Vite entrypoint. In development this is a module script tag; in production it is the loader-generated set of CSS links, module script, and modulepreload links.

**Raises / errors:**
- `AssertionError` for direct Python calls with `path=None`.
- `TemplateSyntaxError` if the template tag is used without the required path argument.
- `django_vite.core.exceptions.DjangoViteAssetNotFoundError` if production manifest lookup fails.
- `django_vite.core.exceptions.DjangoViteConfigNotFoundError` if `app` is unknown.

### Component: Legacy asset template tag

#### Function: `django_vite.templatetags.django_vite.vite_legacy_asset`

**Import Path:** `from django_vite.templatetags.django_vite import vite_legacy_asset`

**Template usage:** `{% load django_vite %}` then `{% vite_legacy_asset "src/entry.ts" %}`.

**Signature:**
```python
def vite_legacy_asset(
    path: str,
    app: str = DEFAULT_APP_NAME,
    **kwargs: Dict[str, str],
) -> str: ...
```

**Behavior:**
- Registered as a Django `simple_tag` named `vite_legacy_asset` and wrapped with `mark_safe`.
- Performs `assert path is not None`.
- Delegates exactly to `DjangoViteAssetLoader.instance().generate_vite_legacy_asset(path, app, **kwargs)`.
- The template layer does not validate that the path contains `"-legacy"`; it simply forwards the provided manifest key. Any legacy-name convention is handled by the manifest contents and caller configuration.
- `**kwargs` are forwarded unchanged for generated script attributes.

**Returns:** `""` in development mode. In production, returns the loader-generated legacy `nomodule` script tag for the resolved manifest entry.

**Raises / errors:**
- `AssertionError` for direct Python calls with `path=None`.
- `TemplateSyntaxError` if used without the required path argument in template syntax.
- `django_vite.core.exceptions.DjangoViteAssetNotFoundError` if production manifest lookup fails.
- `django_vite.core.exceptions.DjangoViteConfigNotFoundError` if `app` is unknown.

### Component: Other exported tags in the same module

| Tag | Signature | Safe? | Delegation target | Template-layer contract |
| --- | --- | --- | --- | --- |
| `vite_hmr_client` | `def vite_hmr_client(app: str = DEFAULT_APP_NAME, **kwargs: Dict[str, str]) -> str` | yes | `generate_vite_ws_client(app, **kwargs)` | Development-only HMR client HTML; returns `""` when the selected app is not in dev mode. Extra kwargs are forwarded as script attributes. |
| `vite_preload_asset` | `def vite_preload_asset(path: str, app: str = DEFAULT_APP_NAME) -> str` | yes | `preload_vite_asset(path, app)` | Asserts non-`None` path. Returns preload HTML in production and `""` in development. Does not accept arbitrary kwargs. |
| `vite_asset_url` | `def vite_asset_url(path: str, app: str = DEFAULT_APP_NAME) -> str` | no | `generate_vite_asset_url(path, app)` | Asserts non-`None` path. Returns only the resolved URL string and does not include dependent assets or surrounding HTML. Does not accept arbitrary kwargs. |
| `vite_legacy_polyfills` | `def vite_legacy_polyfills(app: str = DEFAULT_APP_NAME, nomodule: bool = True, **kwargs: Dict[str, str]) -> str` | yes | `generate_vite_legacy_polyfills(app, nomodule, **kwargs)` | Production-only legacy polyfills HTML; returns `""` in development. `nomodule` and extra kwargs are forwarded unchanged. |
| `vite_react_refresh` | `def vite_react_refresh(app: str = DEFAULT_APP_NAME, **kwargs: Dict[str, str]) -> str` | yes | `generate_vite_react_refresh_url(app, **kwargs)` | Development-only inline React refresh preamble; returns `""` in production. Extra kwargs are forwarded as script attributes, such as CSP nonces. |

### Component: Template-layer invariants

All registered tags are thin wrappers over `DjangoViteAssetLoader.instance()`. They do not parse manifests, build URLs, or choose dev/production output themselves; those behaviors belong to the loader and app-client layers. The template module is responsible for Django registration, safe-string marking, required-path assertions, accepting the documented `app` argument, and forwarding arguments to the matching loader method without additional validation.

The public surface includes both template usage via `{% load django_vite %}` and Python imports for the highlighted wrapper functions `django_vite.templatetags.django_vite.vite_asset` and `django_vite.templatetags.django_vite.vite_legacy_asset`.

## Loader customization hooks

`django-vite` supports customization by replacing the per-app client class used for each configured Vite app. The singleton asset loader still owns settings loading, app selection, and routing; the setting-level hook swaps the client instantiated for an app so projects can customize manifest retrieval or final production URL generation.

### Component: Custom app client class

**Import Path:** `from django_vite.core.asset_loader import DjangoViteAppClient`

#### Class: `django_vite.core.asset_loader.DjangoViteAppClient`

**Signature:**
```python
class DjangoViteAppClient:
    ManifestClient = ManifestClient

    def __init__(
        self,
        config: DjangoViteConfig,
        app_name: str = DEFAULT_APP_NAME,
    ) -> None: ...
```

**Role:**
`DjangoViteAppClient` is the base per-app loader implementation. A subclass may be selected through configuration and must be constructible as `CustomClient(config, app_name)`.

**Constructor contract:**
- Stores the configured app name and the URL-related config values used by asset rendering: `dev_mode`, `dev_server_protocol`, `dev_server_host`, `dev_server_port`, `static_url_prefix`, `ws_client_url`, and `react_refresh_url`.
- Reads the class attribute `ManifestClient` at instance construction time and assigns `self.manifest = self.ManifestClient(config, app_name)`. This lookup must be dynamic so subclasses can replace `ManifestClient` before instances are created.
- A custom client should preserve the same public rendering methods as the base client if it is intended to work with the existing loader and template tags.

### Component: Activating the hook from settings

The supported settings hook is `DJANGO_VITE[app_name]["app_client_class"]`, corresponding to the `DjangoViteConfig.app_client_class` field. Its default value is exactly:

```python
"django_vite.core.asset_loader.DjangoViteAppClient"
```

Each `DJANGO_VITE` app config may be either a `DjangoViteConfig` instance or a plain `dict`. During loader initialization, dict configs are normalized with `DjangoViteConfig(**config)`, then `config.app_client_class` is resolved as a dotted import path and instantiated with `(config, app_name)`. Import failures are not wrapped in a django-vite-specific exception; for example, an invalid module path propagates `ModuleNotFoundError`.

The customization activation path is exposed through the asset-loader module. In addition to the direct `DjangoViteAppClient` import above, customization code commonly uses `ManifestClient` from `django_vite.core.asset_loader` for subclassing, and loader initialization is performed by `DjangoViteAssetLoader.instance()` from the same module.

### Component: Custom manifest sources

To customize manifest retrieval, subclass the manifest client and assign it to the app-client subclass:

```python
class CustomManifestClient(ManifestClient):
    def load_manifest(self): ...

class CustomAppClient(DjangoViteAppClient):
    ManifestClient = CustomManifestClient
```

`load_manifest()` must return a decoded Vite manifest mapping, not a JSON string. The mapping is keyed by source paths such as `"src/entry.js"`; each value is a per-entry dictionary containing Vite manifest fields such as `file`, `src`, `isEntry`, `css`, `imports`, or `dynamicImports`. The normal manifest client converts those dictionaries into cached manifest entries used by asset rendering.

Immediate parsing of a custom manifest source happens only for non-dev apps (`dev_mode=False`), because the manifest client parses on construction in production mode. After `DjangoViteAssetLoader.instance()` initializes a production-mode app configured with a custom app client, the selected client is stored under `instance()._apps[app_name]`, and its `manifest._entries` cache contains entries parsed from the custom manifest source. In dev mode, eager manifest parsing is skipped.

### Component: Custom production URL generation

#### Method: `DjangoViteAppClient.get_production_server_url`

**Signature:**
```python
def get_production_server_url(self, path: str) -> str: ...
```

Override this method when compiled manifest paths should resolve to a CDN, remote storage URL, or another non-default production URL.

**Parameters:**
- `path`: compiled asset path from the manifest, for example `"assets/entry-5c085aac.js"`.

**Returns:**
- The URL string to use in generated production HTML and direct URL helpers.

**Default behavior:**
- Starts from `path`.
- Prepends `self.static_url_prefix` when configured, normalizing the prefix to include one trailing slash before joining.
- If `django.contrib.staticfiles` is installed, returns `staticfiles_storage.url(production_server_url)`; otherwise returns the prefixed path directly.

Overriding `get_production_server_url()` affects all production-side consumers that resolve compiled files through the app client, including module scripts, stylesheet links, preload links, legacy tags, and direct asset URLs. It does not replace the singleton loader or app routing behavior; it only changes how that app client emits production URLs.

## Startup initialization and checks

This ability connects `django-vite` to Django’s application startup and system-check lifecycle: the singleton asset loader is created eagerly when the Django app is ready, and manifest problems are exposed as Django staticfiles check warnings.

### Component: Django app startup integration

#### Class: `django_vite.apps.DjangoViteAppConfig`

`DjangoViteAppConfig` is the package AppConfig used when `django_vite` is installed as a Django app.

**Public metadata:**
- `name = "django_vite"`
- `verbose_name = "Django Vite"`

**Startup behavior:**
- `ready(self) -> None` first forces creation of the `DjangoViteAssetLoader` singleton.
- After loader initialization, it registers `django_vite.apps.check_loader_instance` with Django’s checks framework using the `staticfiles` tag (`checks.Tags.staticfiles`).
- Registration happens during `ready()`, not at module import time.

**Failure behavior:**
- `ready()` does not broadly catch loader construction errors. Configuration/import failures raised while building the singleton, such as an invalid configured app-client import path, propagate out of startup.
- Manifest read/parse failures are the special non-fatal case: lower layers tolerate those during loader construction so they can later be reported through Django checks.

### Component: Direct check entry point

#### Function: `django_vite.apps.check_loader_instance`

**Import Path:** `from django_vite.apps import check_loader_instance`

**Signature:**
```python
def check_loader_instance(**kwargs): ...
```

**Parameters:**
- `**kwargs`: accepted for Django system-check compatibility and forwarded to the loader check call. The current loader-level check logic does not use these keyword arguments, so they do not change the result.

**Returns:**
- `list[django.core.checks.Warning]`: a list of Django check warning objects.
- Returns `[]` for valid configurations, including valid legacy module-level settings, valid modern `DJANGO_VITE` settings, development-mode apps, and the no-settings fallback case.

**Behavior:**
- The function returns the singleton loader’s aggregated check result. The loader validates each configured app’s manifest state and concatenates any warnings.
- If no django-vite settings are defined, singleton initialization still creates a fallback app named `"default"` using default configuration, so this function returns `[]` rather than failing because configuration is absent.
- `check_loader_instance` does not convert arbitrary configuration errors into warnings. If singleton creation fails before manifest validation can run, that exception propagates.

### Component: Manifest warning contract

For each configured production-mode app whose manifest cannot be read or parsed, the registered check returns one `django.core.checks.Warning` object with:

- `id` exactly `"django_vite.W001"`
- `hint` exactly:
  ```text
  Make sure you have generated a manifest file, and that DJANGO_VITE["<app_name>"]["manifest_path"] points to the correct location.
  ```
  where `<app_name>` is the configured Vite app name, such as `default`.
- the warning message (`msg`) set from the caught manifest exception. Its string form follows:
  ```text
  Cannot read Vite manifest file for app <app_name> at <manifest_path> : <underlying error>
  ```

Development-mode apps skip manifest validation and contribute no warnings. Valid production manifests, including manifests with dynamic imports, also contribute no warnings. Invalid production manifest paths produce one warning per failing app rather than raising through `check_loader_instance`.

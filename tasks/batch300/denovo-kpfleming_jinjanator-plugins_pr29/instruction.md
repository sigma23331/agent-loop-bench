Implement the Python repository from scratch in `/workspace/jinjanator-plugins` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`jinjanator-plugins` is the Python API package that defines how third-party extensions integrate with the `jinjanator` templating tool. Rather than being a standalone CLI or service, this repository is a typed plugin contract: it gives plugin authors the hook decorators, protocol definitions, and error types they need to publish Python packages that `jinjanator` can discover through entry points and load at runtime.

The package centers on a Pluggy-based hook surface for extending Jinja-driven rendering workflows. Plugins can identify themselves for discovery and version reporting, register custom data formats that parse input files into template data, and contribute Jinja2 filters, tests, globals, and extensions. The included `plugin_example` package shows the intended publication model: declare a `jinjanator` entry point in `pyproject.toml`, implement the required hook functions, and optionally provide a format class with option validation and user-facing errors.

Major workflows in this repository include:
- **Defining plugin hooks** for identities, formats, filters, tests, globals, and Jinja2 extensions.
- **Implementing custom format parsers** via a formal `Format` protocol with suffix matching, option handling, and `parse()` output as template data mappings.
- **Reporting format option problems** through dedicated exceptions for unknown, unsupported, or invalid option values.
- **Authoring distributable plugins** using the example package as a reference for entry-point registration and hook implementation.

In practice, most users interact with this repository indirectly as a dependency of their own plugin package, while `jinjanator` itself acts as the host that discovers and invokes these plugin interfaces.

## Plugin hook contract

`jinjanator_plugins` defines the Pluggy hook namespace and root-level public API that jinjanator plugins use to advertise identities, data formats, Jinja2 filters, globals, tests, and extensions. All hooks in this contract use the exact Pluggy project name `"jinjanator"`.

### Component: Package-root hook exports

**Import Path**: `from jinjanator_plugins import hookspec, plugin_identity_hook, plugin_formats_hook, plugin_filters_hook, plugin_tests_hook, plugin_globals_hook, plugin_extensions_hook`

These names are exported directly from the `jinjanator_plugins` package root and are the public markers for hook specifications and hook implementations.

```python
hookspec: Callable[[F], F]
plugin_identity_hook: Callable[[PluginIdentityHook], PluginIdentityHook]
plugin_formats_hook: Callable[[PluginFormatsHook], PluginFormatsHook]
plugin_filters_hook: Callable[[PluginFiltersHook], PluginFiltersHook]
plugin_tests_hook: Callable[[PluginTestsHook], PluginTestsHook]
plugin_globals_hook: Callable[[PluginGlobalsHook], PluginGlobalsHook]
plugin_extensions_hook: Callable[[PluginExtensionsHook], PluginExtensionsHook]
```

**Notes (Logic & Behavior):**
- `hookspec` is the hook-specification marker for the `"jinjanator"` Pluggy namespace.
- The six `plugin_*_hook` decorators are hook-implementation markers for the same `"jinjanator"` namespace. At runtime they are equivalent Pluggy hookimpl markers; their separate names provide the correct public API and typed callable shapes for each hook family.
- A compatible host should create its plugin manager with `pluggy.PluginManager("jinjanator")`, then register `PluginHooks` as the hook specification container.
- For a plugin implementation to be discovered for a hook, both parts are required: the function must be decorated with the matching `plugin_*_hook` marker and must be named exactly like the corresponding specification method: `plugin_identities`, `plugin_formats`, `plugin_filters`, `plugin_globals`, `plugin_tests`, or `plugin_extensions`.

### Component: Hook-related public type aliases

**Import Path**: `from jinjanator_plugins import Identity, Formats, Filters, Globals, Tests, Extensions, PluginIdentityHook, PluginFormatsHook, PluginFiltersHook, PluginTestsHook, PluginGlobalsHook, PluginExtensionsHook`

```python
Identity = str
Formats = Mapping[str, type[Format]]
Filters = Mapping[str, Callable[..., Any]]
Globals = Mapping[str, Callable[..., Any]]
Tests = Mapping[str, Callable[..., Any]]
Extensions = Iterable[str]

PluginIdentityHook = Callable[[], Identity]
PluginFormatsHook = Callable[[], Formats]
PluginFiltersHook = Callable[[], Filters]
PluginTestsHook = Callable[[], Tests]
PluginGlobalsHook = Callable[[], Globals]
PluginExtensionsHook = Callable[[], Extensions]
```

**Notes (Logic & Behavior):**
- Every plugin hook implementation is a zero-argument callable.
- `Identity` is one identity string, intended for plugin/version reporting.
- `Formats` maps a format name to a class satisfying the package’s `Format` protocol; the parser protocol itself is documented separately from this hook contract.
- `Filters`, `Globals`, and `Tests` are mappings from template-visible names to callables. `plugin_globals_hook`/`plugin_globals()` are part of the public hook contract with the same mapping-return shape as filters and tests; this repository does not add extra semantics for globals.
- `Extensions` is any iterable of importable Jinja2 extension-name strings, not necessarily a list.

### Component: Hook specification container: `PluginHooks`

**Import Path**: `from jinjanator_plugins import PluginHooks`

`PluginHooks` is the public hook-spec container passed to `pluggy.PluginManager("jinjanator").add_hookspecs(...)`. It is a typing protocol, but its methods must also carry the `@hookspec` marker so Pluggy recognizes them as hook specifications.

```python
class PluginHooks(Protocol):
    @staticmethod
    @hookspec
    def plugin_identities() -> Identity: ...

    @staticmethod
    @hookspec
    def plugin_formats() -> Formats: ...

    @staticmethod
    @hookspec
    def plugin_filters() -> Filters: ...

    @staticmethod
    @hookspec
    def plugin_globals() -> Globals: ...

    @staticmethod
    @hookspec
    def plugin_tests() -> Tests: ...

    @staticmethod
    @hookspec
    def plugin_extensions() -> Extensions: ...
```

**Contract details:**
- `plugin_identities()` returns one identity string from one plugin implementation.
- `plugin_formats()` returns that plugin’s format-name-to-format-class mapping.
- `plugin_filters()`, `plugin_globals()`, and `plugin_tests()` each return that plugin’s name-to-callable mapping for the corresponding Jinja2 surface.
- `plugin_extensions()` returns that plugin’s iterable of extension import strings.

### Component: Hook caller typing: `PluginHookCallers`

**Import Path**: `from jinjanator_plugins import PluginHookCallers`

`PluginHookCallers` is a typing protocol for the runtime object exposed as `pm.hook` by a configured Pluggy plugin manager. The package does not construct a concrete hook-caller object; callers obtain it from Pluggy after adding `PluginHooks` and registering or loading plugin modules.

```python
class PluginHookCallers(Protocol):
    @staticmethod
    def plugin_identities() -> Iterable[Identity]: ...

    @staticmethod
    def plugin_formats() -> Iterable[Formats]: ...

    @staticmethod
    def plugin_filters() -> Iterable[Filters]: ...

    @staticmethod
    def plugin_globals() -> Iterable[Globals]: ...

    @staticmethod
    def plugin_tests() -> Iterable[Tests]: ...

    @staticmethod
    def plugin_extensions() -> Iterable[Extensions]: ...
```

**Notes (Logic & Behavior):**
- Hook caller methods return per-plugin results as `Iterable[...]`; mapping results such as `Formats`, `Filters`, `Globals`, and `Tests` are not merged by this package-level contract.
- With one registered implementation for a hook, the corresponding caller iterable contains one raw hook return value. With multiple implementations, it contains one return value per implementation.
- A plugin can be registered directly with `pm.register(plugin_module)` or discovered through the `jinjanator` entry-point group and `pm.load_setuptools_entrypoints("jinjanator")`, provided the module exposes correctly named and decorated hook functions.

### Component: Minimal plugin authoring shape

A plugin module imports the needed root-level decorators and defines zero-argument functions using the exact specification names:

```python
@plugin_identity_hook
def plugin_identities() -> Identity: ...

@plugin_formats_hook
def plugin_formats() -> Formats: ...

@plugin_filters_hook
def plugin_filters() -> Filters: ...

@plugin_globals_hook
def plugin_globals() -> Globals: ...

@plugin_tests_hook
def plugin_tests() -> Tests: ...

@plugin_extensions_hook
def plugin_extensions() -> Extensions: ...
```

A plugin may implement only the hook families it provides, but any implemented hook must follow the exact name, decorator, zero-argument signature, and return shape defined above. Distribution metadata for automatic discovery uses the entry-point group name `jinjanator` and points to the plugin module that exposes these hook functions.

## Format parser interface

`jinjanator_plugins` defines the parser-side contract for plugin-provided data formats: plugins register format classes by name, those classes advertise suffix and option metadata, instances are constructed with user-supplied option strings, and `parse()` returns the mapping that becomes template data.

### Component: Public `Format` protocol and registration mapping

**Import Path**: `from jinjanator_plugins import Format, Formats`

#### Protocol: `Format`

**Signature:**
```python
class Format(Protocol):
    name: str
    suffixes: Optional[Iterable[str]]
    option_names: Optional[Iterable[str]]

    def __init__(self, options: Optional[Iterable[str]]) -> None: ...
    def parse(self, data_string: str) -> Mapping[str, Any]: ...
```

**Contract:**
- `Format` is structural: a parser class does not need to inherit from it, but must provide the same public attributes and methods.
- `name` is the format name used in registration and user-facing option errors.
- `suffixes` is either `None` or an iterable of file suffix strings associated with the format. Empty iterables are valid for formats with no suffixes.
- `option_names` is either `None` or an iterable of option-name strings accepted by the format. Empty iterables are valid for formats with no options.
- `__init__(options)` receives `None` or an iterable of option strings. Constructor-time validation is the normal place to reject unknown, unsupported, or invalid option values.
- `parse(data_string)` receives the input data as a string and returns a `Mapping[str, Any]` containing template-facing data.

#### Type alias: `Formats`

**Signature:**
```python
Formats: TypeAlias = Mapping[str, type[Format]]
```

**Contract:**
`Formats` is the return shape for a format-registration hook: keys are format names, and values are **format classes**, not instances. Callers may inspect `name`, `suffixes`, and `option_names` directly on the class object obtained from this mapping before constructing an instance.

### Component: Constructor option rejection

**Import Path**: `from jinjanator_plugins import FormatOptionUnknownError, FormatOptionUnsupportedError, FormatOptionValueError`

Format constructors should raise the package’s option exceptions during initialization when options cannot be accepted:

- `FormatOptionUnknownError(fmt, option)` for an option name the format does not recognize.
- `FormatOptionUnsupportedError(fmt, option, message)` for a recognized option that is not usable in the current context.
- `FormatOptionValueError(fmt, option, value, message)` for an option whose supplied value is invalid.

The detailed string formatting of these exceptions belongs to the option-error interface; for parser classes, the important lifecycle contract is that bad options fail during construction rather than being deferred to `parse()`.

### Component: Reference example format class

**Import Path**: `import jinjanator_plugin_example as plugin`
**Access**: `plugin.SpamFormat`

#### Class: `SpamFormat`

**Signature:**
```python
class SpamFormat:
    name = "spam"
    suffixes: Optional[Iterable[str]] = (".spam",)
    option_names: Optional[Iterable[str]] = ("ham",)

    def __init__(self, options: Optional[Iterable[str]]) -> None: ...
    def parse(self, data_string: str) -> Mapping[str, str]: ...
```

**Class metadata:**
- `name` is exactly `"spam"`.
- `suffixes` is a non-`None` one-item iterable containing exactly `".spam"`.
- `option_names` is a non-`None` one-item iterable containing exactly `"ham"`.
- The example format hook registers the class as `{SpamFormat.name: SpamFormat}`, so consumers receive the class object under the key `"spam"`.

**Constructor behavior:**
- `plugin.SpamFormat(None)` and `plugin.SpamFormat([])` create a default instance with `ham` mode disabled.
- For each supplied option string:
  - `"ham"` is accepted and enables ham mode.
  - `"uns"` raises `FormatOptionUnsupportedError`.
  - `"val"` raises `FormatOptionValueError`.
  - Any other option string, including `"unk"`, raises `FormatOptionUnknownError`.

**`parse()` behavior:**
`data_string` is accepted as a string parameter; this reference implementation’s output depends only on whether ham mode was enabled during construction.

Default mode (`plugin.SpamFormat([]).parse("")`) returns:
```python
{
    "spam": "spam",
    "cheese": "spam and cheese",
    "potatoes": "spam and potatoes",
}
```

Ham mode (`plugin.SpamFormat(["ham"]).parse("")`) returns:
```python
{
    "ham": "ham",
    "cheese": "ham and cheese",
    "potatoes": "ham and potatoes",
}
```

## Format option error reporting

`jinjanator_plugins` exposes dedicated exception classes for reporting format-option validation failures in a consistent, CLI-friendly form. They are public package exports used by format implementations and by host-side option validation to distinguish unknown option names, unsupported option usage, and invalid option values.

### Component: Public exception exports and shared input contract

The canonical public import form for all three classes is:

**Import Path**: `from jinjanator_plugins import FormatOptionUnknownError, FormatOptionUnsupportedError, FormatOptionValueError`

The benchmark/source-qualified names `src.jinjanator_plugins.FormatOptionUnknownError`, `src.jinjanator_plugins.FormatOptionUnsupportedError`, and `src.jinjanator_plugins.FormatOptionValueError` correspond to these public exports, but plugin code should import them from `jinjanator_plugins`.

All three constructors accept `fmt` as either a format class or a format instance. The object does not need to inherit from the `Format` protocol at runtime; it must expose the attributes used by the relevant error message:

- all three errors require `fmt.name: str`;
- `FormatOptionUnknownError` additionally requires `fmt.option_names`, normally `Optional[Iterable[str]]`.

Each class stores its constructor inputs on the exception instance and generates the user-visible message from those stored fields when `str(exc)` is requested.

### Component: Unknown option error

#### Class: `jinjanator_plugins.FormatOptionUnknownError`

**Import Path**: `from jinjanator_plugins import FormatOptionUnknownError`

```python
class FormatOptionUnknownError(Exception):
    def __init__(self, fmt: Union[type[Format], Format], option: str) -> None: ...
```

**Parameters:**
- `fmt`: format class or instance exposing `name` and `option_names`.
- `option`: the unrecognized option name.

**Stored attributes:**
- `fmt` — the original format class or instance.
- `option` — the original option string.

**String form:**
- If `fmt.option_names` is truthy:
  `Format {fmt.name}: option '{option}' is not valid; valid options are '{joined_option_names}'`
- If `fmt.option_names` is falsey:
  `Format {fmt.name}: option '{option}' is not valid; this format does not accept any options.`

When valid options are present, `joined_option_names` is produced by joining `fmt.option_names` in its existing iteration order with `", "`; names are not sorted, deduplicated, or normalized.

### Component: Unsupported option error

#### Class: `jinjanator_plugins.FormatOptionUnsupportedError`

**Import Path**: `from jinjanator_plugins import FormatOptionUnsupportedError`

```python
class FormatOptionUnsupportedError(Exception):
    def __init__(self, fmt: Union[type[Format], Format], option: str, message: str) -> None: ...
```

**Parameters:**
- `fmt`: format class or instance exposing `name`.
- `option`: the option name that is recognized but cannot be used in the current context.
- `message`: explanatory text fragment describing why the option is unsupported.

**Stored attributes:**
- `fmt` — the original format class or instance.
- `option` — the original option string.
- `message` — the original explanation fragment.

**String form:**
`Format {fmt.name}: option '{option}' {message}.`

The final period is appended unconditionally by the string representation, so callers should normally pass an unpunctuated fragment such as `"not supported"` or `"is not supported"`.

### Component: Invalid option value error

#### Class: `jinjanator_plugins.FormatOptionValueError`

**Import Path**: `from jinjanator_plugins import FormatOptionValueError`

```python
class FormatOptionValueError(Exception):
    def __init__(
        self,
        fmt: Union[type[Format], Format],
        option: str,
        value: str,
        message: str,
    ) -> None: ...
```

**Parameters:**
- `fmt`: format class or instance exposing `name`.
- `option`: the option name.
- `value`: the rejected value string; this may be an empty string when the option syntax does not provide a separate value.
- `message`: explanatory text fragment describing why the value is invalid.

**Stored attributes:**
- `fmt` — the original format class or instance.
- `option` — the original option string.
- `value` — the original rejected value string.
- `message` — the original explanation fragment.

**String form:**
`Format {fmt.name}: option '{option}' value '{value}' {message}.`

As with `FormatOptionUnsupportedError`, the final period is appended unconditionally; pass `message` as an explanatory fragment rather than a fully punctuated sentence.

### Component: Usage with format option validation

Format constructors commonly raise these errors while processing the `options: Optional[Iterable[str]]` input from the format parser interface. Host-side validation may also use `FormatOptionUnknownError` when a supplied option is not declared by a format’s `option_names`. The classes themselves are generic exception types: their contract is the constructor shape, retained attributes, and exact string formatting described above, not a restriction on where they may be raised.

## Typed plugin registration surfaces

`jinjanator_plugins` exports the static-typing surface for plugin authors and for hosts that call registered plugins. This section is about the public aliases, typed decorators, and protocol shapes; the lower-level Pluggy workflow is the same hook contract described elsewhere and uses the shared project name `"jinjanator"`.

### Component: Public return-value aliases

**Import Path**: `from jinjanator_plugins import Identity, Formats, Filters, Globals, Tests, Extensions`

These are plain exported `TypeAlias` definitions used to annotate the values returned by plugin hook functions.

```python
Identity: TypeAlias = str
Formats: TypeAlias = Mapping[str, type[Format]]
Filters: TypeAlias = Mapping[str, Callable[..., Any]]
Globals: TypeAlias = Mapping[str, Callable[..., Any]]
Tests: TypeAlias = Mapping[str, Callable[..., Any]]
Extensions: TypeAlias = Iterable[str]
```

- `Identity` is one plugin identity string.
- `Formats` maps a format name to a class satisfying the separate `Format` protocol contract; do not invent a different format-class shape for this alias.
- `Filters`, `Globals`, and `Tests` map template-visible names to callables. Their callable signatures are intentionally broad.
- `Extensions` is any iterable of importable Jinja2 extension-name strings. A list is acceptable but not required.
- The globals surface is part of the public API even when a particular plugin does not implement `plugin_globals()`.

### Component: Hook implementation aliases and decorators

**Import Path**: `from jinjanator_plugins import PluginIdentityHook, PluginFormatsHook, PluginFiltersHook, PluginTestsHook, PluginGlobalsHook, PluginExtensionsHook`

**Import Path**: `from jinjanator_plugins import plugin_identity_hook, plugin_formats_hook, plugin_filters_hook, plugin_tests_hook, plugin_globals_hook, plugin_extensions_hook`

The `Plugin*Hook` names are exported type aliases for zero-argument plugin registration functions:

```python
PluginIdentityHook: TypeAlias = Callable[[], Identity]
PluginFormatsHook: TypeAlias = Callable[[], Formats]
PluginFiltersHook: TypeAlias = Callable[[], Filters]
PluginTestsHook: TypeAlias = Callable[[], Tests]
PluginGlobalsHook: TypeAlias = Callable[[], Globals]
PluginExtensionsHook: TypeAlias = Callable[[], Extensions]
```

Each matching decorator is a typed hook-implementation marker for the same Pluggy namespace, `"jinjanator"`, and preserves the corresponding callable shape for type checkers:

```python
plugin_identity_hook: Callable[[PluginIdentityHook], PluginIdentityHook]
plugin_formats_hook: Callable[[PluginFormatsHook], PluginFormatsHook]
plugin_filters_hook: Callable[[PluginFiltersHook], PluginFiltersHook]
plugin_tests_hook: Callable[[PluginTestsHook], PluginTestsHook]
plugin_globals_hook: Callable[[PluginGlobalsHook], PluginGlobalsHook]
plugin_extensions_hook: Callable[[PluginExtensionsHook], PluginExtensionsHook]
```

A plugin hook implementation must still use the expected Pluggy hook function name, for example:

```python
@plugin_filters_hook
def plugin_filters() -> Filters: ...
```

The exact marker namespace `"jinjanator"` is part of compatibility with `pluggy.PluginManager("jinjanator")`.

### Component: Typed hook-spec and caller protocols

**Import Path**: `from jinjanator_plugins import PluginHooks, PluginHookCallers`

`PluginHooks` is an exported protocol class that is also the runtime hook-spec container accepted by `pluggy.PluginManager.add_hookspecs(...)`. Every method is a `@staticmethod` marked with the package hook-spec marker:

```python
class PluginHooks(Protocol):
    @staticmethod
    @hookspec
    def plugin_identities() -> Identity: ...

    @staticmethod
    @hookspec
    def plugin_formats() -> Formats: ...

    @staticmethod
    @hookspec
    def plugin_filters() -> Filters: ...

    @staticmethod
    @hookspec
    def plugin_globals() -> Globals: ...

    @staticmethod
    @hookspec
    def plugin_tests() -> Tests: ...

    @staticmethod
    @hookspec
    def plugin_extensions() -> Extensions: ...
```

`PluginHookCallers` models the `pm.hook` object after hook specs and plugins have been registered. It is not a hook-spec container; it describes the aggregated caller side:

```python
class PluginHookCallers(Protocol):
    @staticmethod
    def plugin_identities() -> Iterable[Identity]: ...

    @staticmethod
    def plugin_formats() -> Iterable[Formats]: ...

    @staticmethod
    def plugin_filters() -> Iterable[Filters]: ...

    @staticmethod
    def plugin_globals() -> Iterable[Globals]: ...

    @staticmethod
    def plugin_tests() -> Iterable[Tests]: ...

    @staticmethod
    def plugin_extensions() -> Iterable[Extensions]: ...
```

Each `PluginHookCallers.plugin_*()` method returns one result object per registered plugin implementation and preserves the plugin’s original return object. Mapping-valued hooks such as filters, tests, globals, and formats are not merged by this protocol; consumers iterate the per-plugin mappings and combine them themselves if desired.

The distribution is typed (`py.typed` / `Typing :: Typed`), so these exports are intended for static type checkers as well as runtime plugin registration.

## Template filter and test plugins

`jinjanator_plugins` supports Jinja2 filter and test contribution through two pluggy hooks: each plugin exposes zero-argument hook functions named `plugin_filters` and `plugin_tests`, and each hook returns a mapping from the template-visible name to the callable that implements that filter or test.

### Component: Public filter/test registration surface in `jinjanator_plugins`

**Import Path**: `from jinjanator_plugins import Filters, Tests, PluginFiltersHook, PluginTestsHook, plugin_filters_hook, plugin_tests_hook, PluginHooks, PluginHookCallers`

#### Type aliases: `Filters` and `Tests`

```python
Filters: TypeAlias = Mapping[str, Callable[..., Any]]
Tests: TypeAlias = Mapping[str, Callable[..., Any]]
```

`Filters` and `Tests` are the public return shapes for plugin-provided Jinja2 registrations. Keys are the names exposed to templates; values are callable objects. The callable type is intentionally broad, so this package does not validate filter/test argument signatures beyond requiring callables in the mapping.

#### Hook aliases and decorators

```python
PluginFiltersHook: TypeAlias = Callable[[], Filters]
PluginTestsHook: TypeAlias = Callable[[], Tests]

plugin_filters_hook: Callable[[PluginFiltersHook], PluginFiltersHook]
plugin_tests_hook: Callable[[PluginTestsHook], PluginTestsHook]
```

`plugin_filters_hook` and `plugin_tests_hook` are hook-implementation decorators for the shared pluggy project name `"jinjanator"`. Decoration marks a function for pluggy discovery but does not change its direct-call behavior: the decorated function remains an ordinary zero-argument callable returning its mapping.

### Component: Hook-name and caller contract

**Import Path**: `from jinjanator_plugins import PluginHooks, PluginHookCallers`

The hook implementation function names are part of the contract. A plugin that contributes filters must define a hook implementation named exactly `plugin_filters`; a plugin that contributes tests must define one named exactly `plugin_tests`. Using different function names, even with the decorators, does not match the hook specifications in `PluginHooks`.

#### `PluginHooks` entries

```python
class PluginHooks(Protocol):
    @staticmethod
    def plugin_filters() -> Filters: ...

    @staticmethod
    def plugin_tests() -> Tests: ...
```

These specification methods are registered with a `pluggy.PluginManager("jinjanator")` via the shared hook-contract workflow.

#### `PluginHookCallers` entries

```python
class PluginHookCallers(Protocol):
    @staticmethod
    def plugin_filters() -> Iterable[Filters]: ...

    @staticmethod
    def plugin_tests() -> Iterable[Tests]: ...
```

The caller side returns an iterable of per-plugin results. Each registered plugin contributes one `Filters` mapping from `plugin_filters()` and one `Tests` mapping from `plugin_tests()`. The caller contract does not merge mappings; merging, conflict handling, or registration into a Jinja2 environment is the responsibility of the host application.

### Component: Example module public API

**Import Path (canonical runtime form)**: `import jinjanator_plugin_example`

The bundled example plugin is installed as the top-level module `jinjanator_plugin_example`. Its filter and test functions are public module-level callables and must be available as attributes after importing the module.

#### Function: `jinjanator_plugin_example.rot13_filter`

```python
def rot13_filter(value: str) -> str
```

Returns the ROT13 transformation of `value`. For example, `rot13_filter("Bart")` returns `"Oneg"`.

#### Function: `jinjanator_plugin_example.is_len12_test`

```python
def is_len12_test(value: str) -> bool
```

Returns `True` when `len(value) == 12`, otherwise `False`. The example behavior includes `is_len12_test("Bartholomew1") is True` and `is_len12_test("Bart") is False`.

#### Function: `jinjanator_plugin_example.plugin_filters`

```python
@plugin_filters_hook
def plugin_filters() -> Filters
```

Directly calling `plugin_filters()` returns a one-entry mapping:

```python
{"rot13": rot13_filter}
```

The template-facing filter name is the mapping key `"rot13"`; it is not inferred from the Python function name.

#### Function: `jinjanator_plugin_example.plugin_tests`

```python
@plugin_tests_hook
def plugin_tests() -> Tests
```

Directly calling `plugin_tests()` returns a one-entry mapping:

```python
{"len12": is_len12_test}
```

The template-facing test name is the mapping key `"len12"`; it is not inferred from the Python function name.

### Component: Discovery interaction

A host uses the same pluggy setup as the rest of the plugin contract: create `pluggy.PluginManager("jinjanator")`, add `PluginHooks`, then register plugin modules directly or load installed entry points from the `jinjanator` entry-point group. The example distribution must be discoverable from that entry-point group as the module `jinjanator_plugin_example`. With only that example plugin registered or discovered, `PluginHookCallers.plugin_filters()` yields one mapping containing only `"rot13"`, and `PluginHookCallers.plugin_tests()` yields one mapping containing only `"len12"`; after that single per-plugin result, iteration is exhausted.

## Plugin identity metadata

This ability lets each jinjanator plugin publish a plain identity string for discovery and version-reporting output. The identity hook is one result per plugin: a plugin implementation returns one string, and the Pluggy caller surface yields the raw strings contributed by registered or discovered plugins.

### Component: Public identity API in `jinjanator_plugins`

**Import Path**: `from jinjanator_plugins import Identity, PluginIdentityHook, plugin_identity_hook`

#### Type alias: `Identity`

**Signature:**
```python
Identity: TypeAlias = str
```

`Identity` is the return-value type for plugin self-identification. It is a single `str`, not a mapping or structured object. The string is intended for inclusion in `jinjanate --version` output, so plugin authors should return concise single-line text, normally including the plugin name and version and avoiding embedded newlines or formatting control characters.

#### Type alias: `PluginIdentityHook`

**Signature:**
```python
PluginIdentityHook: TypeAlias = Callable[[], Identity]
```

An identity hook implementation is a zero-argument callable returning one `Identity` string.

#### Decorator: `plugin_identity_hook`

**Signature:**
```python
plugin_identity_hook: Callable[[PluginIdentityHook], PluginIdentityHook]
```

`plugin_identity_hook` marks a function as a Pluggy hook implementation for the shared `"jinjanator"` project namespace. The decorator preserves the callable shape for typing purposes: the decorated function still takes no arguments and returns `Identity`.

### Component: Hook specification and caller contract

**Import Path**: `from jinjanator_plugins import PluginHooks, PluginHookCallers`

#### `PluginHooks.plugin_identities`

**Signature:**
```python
class PluginHooks(Protocol):
    @staticmethod
    def plugin_identities() -> Identity: ...
```

`PluginHooks` is the hook-spec container registered by a host with Pluggy. For identity metadata, the hook name is exactly `plugin_identities`, and one plugin implementation returns one `Identity` string.

#### `PluginHookCallers.plugin_identities`

**Signature:**
```python
class PluginHookCallers(Protocol):
    @staticmethod
    def plugin_identities() -> Iterable[Identity]: ...
```

After a host configures a `pluggy.PluginManager("jinjanator")` with `pm.add_hookspecs(PluginHooks)`, `pm.hook` can be treated as `PluginHookCallers`. Calling `pm.hook.plugin_identities()` yields an iterable of identity strings, one raw string result per registered plugin implementation. The hook caller does not merge, parse, or otherwise transform identity strings.

The shared namespace is part of the contract: hook markers and host plugin managers must use the Pluggy project name `"jinjanator"`.

### Component: Plugin implementation requirements

**Import Path**: `from jinjanator_plugins import Identity, plugin_identity_hook`

A plugin module provides identity metadata by defining a top-level hook implementation named exactly `plugin_identities` and decorating it with `@plugin_identity_hook`.

**Signature:**
```python
@plugin_identity_hook
def plugin_identities() -> Identity: ...
```

**Parameters:** none.

**Returns:** one plain `Identity` string for that plugin.

The exact function name matters because Pluggy matches implementations to the hook specification by hook name unless additional Pluggy options are used. A differently named function is not the standard identity hook implementation for this package, even if it returns a string.

### Component: Registration and package discovery

A host that wants identity metadata from directly registered plugin modules uses this setup:

```python
pm = pluggy.PluginManager("jinjanator")
pm.add_hookspecs(PluginHooks)
pm.register(plugin_module)
```

For installed-package discovery, the entry-point group name is exactly `jinjanator`. A plugin distribution should expose its module in that group; the entry-point name itself may be chosen by the plugin package, while the value must be the importable module containing the hook functions. The bundled example uses an entry point whose value is `"jinjanator_plugin_example"`.

### Component: Bundled example identity provider

**Import Path**: `import jinjanator_plugin_example`

The reference plugin is importable as the top-level module `jinjanator_plugin_example`. Its identity hook is exposed as `jinjanator_plugin_example.plugin_identities`.

**Signature:**
```python
def plugin_identities() -> Identity: ...
```

**Observable behavior:** calling the example hook returns the string `"example"`. When this module is the only registered or entry-point-discovered plugin, `pm.hook.plugin_identities()` yields exactly that single identity string and then the iterable is exhausted. The value `"example"` is specific to the bundled example plugin; other plugins should return their own identifying text.

## Jinja2 extension integration

Jinjanator plugins can advertise extra Jinja2 extensions by returning extension import-name strings from a dedicated Pluggy hook. This package defines the typing and hook-registration surface only; it does not load, validate, or define extension-specific exceptions for those names.

### Component: Public extension hook API in `jinjanator_plugins`

**Import Path**: `from jinjanator_plugins import Extensions, PluginExtensionsHook, plugin_extensions_hook, PluginHooks, PluginHookCallers`

#### Type alias: `Extensions`

**Signature:**
```python
Extensions: TypeAlias = Iterable[str]
```

**Contract:**
`Extensions` is the public return type for extension registration: an iterable whose elements are strings naming Jinja2 extensions, such as `"jinja2.ext.debug"`. The typed API accepts any `Iterable[str]`; the bundled example returns a `list[str]`, but a list is not required by the type contract.

The strings are extension names, not extension objects or classes. This package does not check that the strings are importable or available to Jinja2; a host application or Jinja2 itself is responsible for any loading-time failures.

#### Type alias: `PluginExtensionsHook`

**Signature:**
```python
PluginExtensionsHook: TypeAlias = Callable[[], Extensions]
```

**Contract:**
A plugin extension hook is a zero-argument callable returning an `Extensions` value.

#### Decorator: `plugin_extensions_hook`

**Signature:**
```python
plugin_extensions_hook: Callable[[PluginExtensionsHook], PluginExtensionsHook]
```

**Contract:**
Use `@plugin_extensions_hook` on the module-level hook function that contributes Jinja2 extension names. The decorator marks the function as a Pluggy implementation in the shared `"jinjanator"` project namespace and preserves the zero-argument callable shape for typing purposes. The hook function name must be exactly `plugin_extensions` so it matches the hook specification.

### Component: Hook specification and caller aggregation

**Import Path**: `from jinjanator_plugins import PluginHooks, PluginHookCallers`

#### `PluginHooks.plugin_extensions`

**Signature:**
```python
class PluginHooks(Protocol):
    @staticmethod
    def plugin_extensions() -> Extensions: ...
```

**Contract:**
This is the hook specification registered with a `pluggy.PluginManager("jinjanator")`. Each plugin implementation returns one `Extensions` iterable for that plugin.

#### `PluginHookCallers.plugin_extensions`

**Signature:**
```python
class PluginHookCallers(Protocol):
    @staticmethod
    def plugin_extensions() -> Iterable[Extensions]: ...
```

**Contract:**
After `PluginHooks` has been added to a Pluggy manager and plugins have been registered or discovered, the caller-side hook returns an iterable of per-plugin `Extensions` values. It is not a flattened iterable of strings. With a single plugin contributing `plugin_extensions()`, the caller yields exactly one item: the raw iterable returned by that plugin.

### Component: Plugin implementation contract

A plugin that provides Jinja2 extensions should:

1. be loaded in the Pluggy namespace `"jinjanator"`, either by direct module registration or through the `jinjanator` entry-point group;
2. define a top-level function named exactly `plugin_extensions`;
3. decorate that function with `jinjanator_plugins.plugin_extensions_hook`; and
4. return an `Extensions` iterable of string extension names.

A minimal implementation has this public shape:

```python
@plugin_extensions_hook
def plugin_extensions() -> Extensions: ...
```

No package-defined validation or package-defined error type is associated with this hook. Empty iterables are not rejected by this package’s type or hook contract.

### Component: Bundled example plugin

**Import Path**: `import jinjanator_plugin_example`

The reference plugin is importable as the top-level module `jinjanator_plugin_example` and is also intended to be discoverable through the `jinjanator` entry-point group. Its extension hook participates in the same module-level plugin object as the example identity, format, filter, and test hooks.

#### `jinjanator_plugin_example.plugin_extensions`

**Signature:**
```python
@plugin_extensions_hook
def plugin_extensions() -> Extensions: ...
```

**Returns:**
```python
["jinja2.ext.debug"]
```

**Contract:**
The example contributes one Jinja2 extension name, `"jinja2.ext.debug"`. When only this example plugin is registered with `PluginHooks`, `PluginHookCallers.plugin_extensions()` yields one per-plugin result, and that result is the list containing `"jinja2.ext.debug"`.

## Reference plugin implementation

The example project is a publication-oriented jinjanator plugin showing the complete concrete shape of a distributable plugin module: identity metadata, a filter, a test, a custom format class, and a Jinja2 extension, all exposed through the shared `jinjanator_plugins` hook decorators and type aliases.

### Component: Example package metadata and discovery surface

The example distribution is named `jinjanator-plugin-example` and exposes a **top-level single-file module** named `jinjanator_plugin_example`. It is imported directly with:

**Import Path**: `import jinjanator_plugin_example`

Packaging metadata must make that module importable as a module, not as a nested package. The setuptools configuration lists it with:

```toml
[tool.setuptools]
py-modules = ["jinjanator_plugin_example"]
```

The example project also declares a runtime dependency on `jinjanator-plugins` so the module can import the hook decorators, return-type aliases, `Format`-related error classes, and Pluggy contract definitions from `jinjanator_plugins`.

Entry-point discovery uses the `jinjanator` entry-point group. The entry name is `example`, and its value is exactly the same top-level module string used for direct imports:

```toml
[project]
name = "jinjanator-plugin-example"
dependencies = ["jinjanator-plugins"]
entry-points.jinjanator.example = "jinjanator_plugin_example"
```

Loading setuptools entry points for group `jinjanator` must therefore register the same module object that direct `import jinjanator_plugin_example` exposes. Direct Pluggy registration of the imported module and entry-point loading both provide the same hook results.

### Component: Module-level public helpers

The module imports and uses `plugin_identity_hook`, `plugin_filters_hook`, `plugin_tests_hook`, `plugin_formats_hook`, and `plugin_extensions_hook` from `jinjanator_plugins`, with return annotations using `Identity`, `Filters`, `Tests`, `Formats`, and `Extensions`.

#### Function: `rot13_filter`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.rot13_filter`

**Signature:**
```python
def rot13_filter(value: str) -> str
```

Returns the ROT13 transformation of `value`. For example, `rot13_filter("Bart")` returns `"Oneg"`.

#### Function: `is_len12_test`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.is_len12_test`

**Signature:**
```python
def is_len12_test(value: str) -> bool
```

Returns `True` exactly when `len(value) == 12`; otherwise returns `False`. For example, `is_len12_test("Bartholomew1") is True` and `is_len12_test("Bart") is False`.

### Component: Hook implementations exposed by the module

Each hook function is top-level in `jinjanator_plugin_example`, takes no parameters, and is decorated with the matching hook decorator from `jinjanator_plugins`. These functions rely on the shared hook/type contracts documented in the earlier hook-contract abilities; this section pins only the example module’s concrete values.

#### Function: `plugin_identities`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.plugin_identities`

**Signature:**
```python
@plugin_identity_hook
def plugin_identities() -> Identity
```

Returns the identity string `"example"`. Through Pluggy aggregation with one registered example plugin, `plugin_identities()` yields one identity result and then iteration is exhausted.

#### Function: `plugin_filters`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.plugin_filters`

**Signature:**
```python
@plugin_filters_hook
def plugin_filters() -> Filters
```

Returns exactly one filter registration: `{"rot13": rot13_filter}`. The key exposed to templates is `"rot13"`.

#### Function: `plugin_tests`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.plugin_tests`

**Signature:**
```python
@plugin_tests_hook
def plugin_tests() -> Tests
```

Returns exactly one test registration: `{"len12": is_len12_test}`. The key exposed to templates is `"len12"`.

#### Function: `plugin_formats`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.plugin_formats`

**Signature:**
```python
@plugin_formats_hook
def plugin_formats() -> Formats
```

Returns exactly one format registration: `{SpamFormat.name: SpamFormat}`. Since `SpamFormat.name == "spam"`, the exported format key is `"spam"`.

#### Function: `plugin_extensions`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.plugin_extensions`

**Signature:**
```python
@plugin_extensions_hook
def plugin_extensions() -> Extensions
```

Returns one extension iterable, concretely `[`"jinja2.ext.debug"`]` with the import-name string `"jinja2.ext.debug"`.

### Component: `SpamFormat` example parser

#### Class: `SpamFormat`

**Import Path**: `import jinjanator_plugin_example`; access `jinjanator_plugin_example.SpamFormat`

**Signature:**
```python
class SpamFormat:
    name = "spam"
    suffixes: Optional[Iterable[str]] = (".spam",)
    option_names: Optional[Iterable[str]] = ("ham",)

    def __init__(self, options: Optional[Iterable[str]]) -> None: ...
    def parse(self, data_string: str) -> Mapping[str, str]: ...
```

`SpamFormat` is the example implementation of the shared `Format` protocol. Its metadata is fixed: the format name is `"spam"`, its only suffix is `".spam"`, and its only advertised option name is `"ham"`.

**Constructor behavior:**
- Initializes default mode with `ham` disabled.
- If `options` is `None` or otherwise falsey, construction succeeds in default mode.
- If options are provided, they are processed in order and the first invalid/raising option stops construction immediately.
- Option `"ham"` enables ham mode and construction continues to later options.
- Option `"uns"` raises `jinjanator_plugins.FormatOptionUnsupportedError` with message text equivalent to `Format spam: option 'uns' is not supported.`.
- Option `"val"` raises `jinjanator_plugins.FormatOptionValueError` with an empty value and message text equivalent to `Format spam: option 'val' value '' is not valid.`.
- Any other non-`"ham"` option raises `jinjanator_plugins.FormatOptionUnknownError`; for example, with the advertised options above, option `"unk"` formats as `Format spam: option 'unk' is not valid; valid options are 'ham'`.

**Parsing behavior:**
`parse(data_string)` accepts a string input but the example output depends only on the constructor mode.

Default mode returns exactly these template-data entries:
```python
{
    "spam": "spam",
    "cheese": "spam and cheese",
    "potatoes": "spam and potatoes",
}
```

Ham mode returns exactly these template-data entries; note that the leading identity key changes from `"spam"` to `"ham"`:
```python
{
    "ham": "ham",
    "cheese": "ham and cheese",
    "potatoes": "ham and potatoes",
}
```

### Component: Discovery outcome

A `pluggy.PluginManager("jinjanator")` configured with `jinjanator_plugins.PluginHooks` can either register the directly imported `jinjanator_plugin_example` module or load the `jinjanator` entry point named `example`. In both cases, the module contributes one identity string, one filter mapping, one test mapping, one format mapping, and the extension hook described above; the per-plugin hook results are not merged by this package before being returned through Pluggy.

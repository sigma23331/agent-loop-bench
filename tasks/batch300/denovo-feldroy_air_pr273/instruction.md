Implement the Python repository from scratch in `/workspace/air` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`air` is a Python web framework for building HTML-first applications on top of FastAPI. It keeps FastAPI’s application model and routing surface, but adds a more direct way to return web pages: Python-defined HTML tags, simplified template rendering, form handling, and browser-oriented response defaults. In practice, Air is aimed at projects that want server-rendered pages and API endpoints to live in the same app instead of treating HTML as a separate stack.

The main interface is the Python library itself. Developers create an `air.Air()` application, define routes with standard FastAPI decorators or Air’s convention-based `@app.page` shortcut, and return either Air tag trees or Jinja-rendered templates. The framework also includes HTML response classes, built-in HTML 404/500 pages, and support for HTMX-style partial updates and server-sent events.

Major workflows in this repository include:
- **Application setup on FastAPI** with Air’s default HTML response behavior and page-oriented routing.
- **HTML and SVG composition in Python** through a large catalog of typed tag classes, plus raw/no-escape primitives when literal markup is needed.
- **Template rendering with Jinja** using a small wrapper that handles request/context setup and can render Air tags embedded in template context.
- **Pydantic-backed form processing** that validates submitted data and can render default HTML widgets from model fields.
- **Rapid prototyping helpers** such as MVP.css and PicoCSS page layouts, HTMX request detection, background tasks, and SSE streaming for live browser updates.

Air is therefore best understood as a lightweight HTML layer over FastAPI: a framework for building interactive Python web apps without giving up FastAPI’s core capabilities.

## FastAPI-based Air application setup

`air` provides a FastAPI subclass for HTML-first applications: `Air` keeps the normal FastAPI routing and mounting model, defaults route output to HTML rendering, and installs built-in HTML 404/500 error pages that can be overridden through FastAPI's exception-handler configuration.

### Component: Public application entry point

#### Class: `src.air.applications.Air`

**Import Path**: primary public forms are `from air import Air` and `import air; air.Air`. The class is also available from `from air.applications import Air`.

**Signature:**
```python
class Air(FastAPI):
    def __init__(
        self,
        *,
        debug: bool = False,
        routes: Optional[List[BaseRoute]] = None,
        servers: Optional[List[Dict[str, Union[str, Any]]]] = None,
        dependencies: Optional[Sequence[Depends]] = None,
        default_response_class: Type[Response] = AirResponse,
        redirect_slashes: bool = True,
        middleware: Optional[Sequence[Middleware]] = None,
        exception_handlers: Optional[Dict[Union[int, Type[Exception]], Callable[[Request, Any], Coroutine[Any, Any, Response]]]] = None,
        on_startup: Optional[Sequence[Callable[[], Any]]] = None,
        on_shutdown: Optional[Sequence[Callable[[], Any]]] = None,
        lifespan: Optional[Lifespan[AppType]] = None,
        webhooks: Optional[routing.APIRouter] = None,
        deprecated: Optional[bool] = None,
        docs_url: Optional[str] = None,
        redoc_url: Optional[str] = None,
        openapi_url: Optional[str] = None,
        **extra: Any,
    ) -> None: ...
```

**Behavior:**
- `src.air.applications.Air` is a `fastapi.FastAPI` subclass. Standard FastAPI decorators such as `.get()` and ASGI/FastAPI mounting continue to work; an `Air` app can be mounted into another `FastAPI` app.
- `default_response_class` defaults to `AirResponse`, which is why returning an Air tag such as `air.H1("Hello, World!")` or a raw HTML string from a route produces `text/html; charset=utf-8` output without specifying a response class.
- `docs_url`, `redoc_url`, and `openapi_url` default to `None`, so Swagger UI, ReDoc, and OpenAPI schema routes are disabled unless the caller opts in.
- The constructor accepts `redirect_slashes`, but this argument is not applied to the underlying FastAPI router; passing `redirect_slashes=False` should not be treated as disabling FastAPI/Starlette's default slash-redirect behavior.
- `Air` starts with built-in handlers for status codes `404` and `500`, then overlays any caller-provided `exception_handlers`. A user-provided handler for the same key replaces the built-in one.

#### Method: `src.air.applications.Air.page`

**Signature:**
```python
def page(self, func: Callable[..., Any]) -> Callable[..., Any]: ...
```

**Behavior:**
`src.air.applications.Air.page` is a decorator shortcut for GET pages. It derives the route path from `func.__name__`: `index` maps to `/`, and any other function name maps to `/{func.__name__}`. It returns the result of registering the function through `self.get(route_name)(func)`, so the returned value is the decorated endpoint callable as produced by FastAPI's normal GET decorator, not a separate route object. The decorated function remains a normal FastAPI endpoint: request parameters, dependency injection, and response handling work the same as with `@app.get(...)`.

### Component: Built-in HTML error pages installed by `Air`

The default error responses are HTML documents using the MVP.css stylesheet link `https://unpkg.com/mvp.css` and do not include HTMX script injection.

**Default 404 behavior through `Air`:**
- Status code: `404`.
- Content type: `text/html; charset=utf-8`.
- Body format:
```html
<!doctype html><html><head><link href="https://unpkg.com/mvp.css" rel="stylesheet" /><title>404 Not Found</title></head><body><main><h1>404 Not Found</h1><p>The requested resource was not found on this server.</p><p>URL: {request.url}</p></main></body></html>
```
For example, a request to `/nonexistent` on the default test host renders the final paragraph as `<p>URL: http://testserver/nonexistent</p>`.

**Default 500 behavior through `Air`:**
- Status code: `500`.
- Content type: `text/html; charset=utf-8`.
- Body:
```html
<!doctype html><html><head><link href="https://unpkg.com/mvp.css" rel="stylesheet" /><title>500 Internal Server Error</title></head><body><main><h1>500 Internal Server Error</h1><p>An internal server error occurred.</p></main></body></html>
```

The 404 helper is supporting behavior for `Air`'s installed default handler; it does not need to be used directly to create an application.

### Component: Direct 500 exception handler

#### Function: `src.air.applications.default_500_exception_handler`

**Import Path**: primary public form `from air.applications import default_500_exception_handler`; source-compatible form `from src.air.applications import default_500_exception_handler`.

**Signature:**
```python
def default_500_exception_handler(request: Request, exc: Exception) -> AirResponse: ...
```

**Parameters:**
- `request`: the incoming Starlette/FastAPI request object.
- `exc`: the exception being handled. The rendered default page does not expose the exception message.

**Returns:**
An `AirResponse` with status code `500`, content type `text/html; charset=utf-8`, and exactly the default 500 HTML document described above. No custom exception type is raised by this handler under normal use.

## Convention-based page routing

`air` provides a convention-based page decorator for HTML-first applications: a plain Python view function can be registered as a GET endpoint, with the URL path derived from the function name while retaining FastAPI’s normal endpoint handling.

### Component: public Air application entry points

**Import Path**: `import air; air.Air`
**Import Path**: `from air import Air`
**Import Path**: `from air.applications import Air`

#### Class: `Air`

`Air` is the application class that owns the `page` decorator. The package root re-exports `air.applications.Air`, so both package-root forms and the applications-module form are supported public entry points.

For this ability, create an `Air` app and decorate functions with its `page` bound method:

```python
import air

app = air.Air()

@app.page
def index():
    return air.H1("Home page")
```

### Component: `Air.page` decorator

#### Method: `Air.page`

**Signature:**
```python
def page(self, func): ...
```

**Parameters:**
- `func`: the endpoint callable to register. Its `__name__` is used to derive the route path.

**Returns:**
- The callable returned by FastAPI’s normal `get(path)` decorator application. In decorator use, the decorated function remains the registered endpoint callable.

**Behavior:**
- `page` accepts only the function object in this repository version. It is used as `@app.page`, not as `@app.page(...)`.
- It registers a **GET** route only.
- The path is derived exactly from `func.__name__`:
  - a function named `index` maps to `"/"`;
  - every other function maps to `f"/{func.__name__}"`.
- The function name string is otherwise used as-is. There is no slugification, lowercasing, underscore-to-dash conversion, or additional naming normalization.
- There are no decorator options for custom paths, HTTP methods, route names, tags, response metadata, or titles. Use FastAPI/Air’s standard route decorators such as `app.get(...)` when those options are needed.
- `app.page` is an ordinary bound decorator method, so it may be assigned to another name before use:

```python
page = app.page

@page
def about():
    return "<h1>About page</h1>"
```

This registers `GET /about`.

### Component: handler compatibility and response behavior

`Air.page` only derives the path and delegates registration to the app’s normal GET routing machinery. Handler signature inspection, request injection, dependency handling, sync/async support, and endpoint execution follow FastAPI’s behavior for GET endpoints; `page` does not special-case individual parameter types.

When the decorator is used on an `Air` app with its default configuration, page routes inherit the app-level HTML response default. As a result, handlers may return Air tag objects or already-rendered HTML strings and receive `text/html; charset=utf-8` responses without specifying a response class on each page route. This HTML rendering behavior comes from `Air`’s default response class, not from extra rendering logic inside `page` itself.

Typical mappings:

```python
@app.page
def index():
    return air.H1("Home page")      # GET /

@app.page
def about_us():
    return "<h1>About us</h1>"      # GET /about_us
```

The first endpoint serves `/`; the second serves `/about_us` exactly, preserving the underscore in the function name.

## Python tag-based HTML generation

`air`’s tag system builds HTML from Python objects: instantiate tag classes with positional children and keyword attributes, compose tags by nesting them, and call `.render()` to get an HTML string. Plain child text is escaped by default, while attributes are normalized from Python-friendly names to HTML names.

### Component: Public import surface

**Import Path**: `from src.air.tags.models.base import Tag`
Additional supported forms: `import air; air.Tag`, `from air.tags.models.base import Tag`

**Import Path**: `from src.air.tags.models.stock import A, Area, Article, Body, Div, Footer, Form, H1, H2, Head, Header, Main, Meta, Option, P, Strong, Title`
Additional supported forms: `import air; air.A` / `air.Area` / `air.Article` / `air.Body` / `air.Div` / `air.Footer` / `air.Form` / `air.H1` / `air.H2` / `air.Head` / `air.Header` / `air.Main` / `air.Meta` / `air.Option` / `air.P` / `air.Strong` / `air.Title`, and `from air.tags.models.stock import ...`

**Import Path**: `from src.air.tags.utils import SafeStr`
Additional supported forms: `from air.tags.utils import SafeStr`, or `from air import tags; tags.SafeStr`. `SafeStr` is exposed through `air.tags`, not as `from air import SafeStr`.

Required symbol references for this component are `src.air.tags.models.base.Tag`, `src.air.tags.models.stock.A`, `src.air.tags.models.stock.Area`, `src.air.tags.models.stock.Article`, `src.air.tags.models.stock.Body`, `src.air.tags.models.stock.Div`, `src.air.tags.models.stock.Footer`, `src.air.tags.models.stock.Form`, `src.air.tags.models.stock.H1`, `src.air.tags.models.stock.H2`, `src.air.tags.models.stock.Head`, `src.air.tags.models.stock.Header`, `src.air.tags.models.stock.Main`, `src.air.tags.models.stock.Meta`, `src.air.tags.models.stock.Option`, `src.air.tags.models.stock.P`, `src.air.tags.models.stock.Strong`, `src.air.tags.models.stock.Title`, and `src.air.tags.utils.SafeStr`.

### Component: Core tag model

#### Class: `src.air.tags.models.base.Tag`

**Signature:**
```python
class Tag:
    self_closing = False
    def __init__(self, *children: Any, **kwargs: str | int | float | bool): ...
    @property
    def name(self) -> str: ...
    @property
    def attrs(self) -> str: ...
    @cached_property
    def children(self) -> str: ...
    def render(self) -> str: ...
```

**Object schema:** constructing a `Tag` stores `_name`, `_module`, `_children`, and `_attrs` on the instance. These fields are part of Air’s tag serialization contract: response-layer code can use `_module`, `_name`, `_children`, and `_attrs` to reconstruct serialized tag dictionaries into live tag objects.

**Properties and methods:**
- `src.air.tags.models.base.Tag.name` returns the lowercase class name. `A` renders as `a`; `Div` renders as `div`; a bare `Tag` has name `tag`.
- `src.air.tags.models.base.Tag.attrs` returns `""` when there are no attributes, otherwise a string beginning with one space followed by rendered attributes.
  - Attributes render in the insertion order of the final stored `_attrs` mapping; they are not sorted.
  - Boolean `True` values render as bare attributes, e.g. `selected=True` renders `selected`; Boolean `False` values are omitted.
  - Non-Boolean values render directly as `key="value"`; attribute values are not HTML-escaped by `attrs`.
  - Attribute names are normalized for non-Boolean values: `class_`, `for_`, `id_`, and `as_` become `class`, `for`, `id`, and `as`; leading underscores are stripped; remaining underscores become hyphens. Thus `hx_post="/get"` renders `hx-post="/get"`, `_id="53"` renders `id="53"`, and keys such as `@data` or `!data` are preserved except for the same underscore cleanup rule.
- `src.air.tags.models.base.Tag.children` renders and concatenates positional children into a `str`.
  - Nested `Tag` instances use `child.render()`.
  - `src.air.tags.utils.SafeStr` instances are inserted unchanged.
  - Plain `str` children are escaped with HTML escaping, so `P("I'm <strong>Strong</strong>")` renders `<p>I&#x27;m &lt;strong&gt;Strong&lt;/strong&gt;</p>`.
  - Other child values are converted with `str(...)` and then escaped; for example, `A(1).render()` is `<a>1</a>`.
- `src.air.tags.models.base.Tag.render` returns `self.children` for a bare `Tag(...)` wrapper; returns `<name attrs />` for `self_closing` tags; otherwise returns `<name attrs>children</name>`.

Subclass render methods may rely on `self.attrs` and `self.children`; for example, a custom paragraph subclass can wrap the already-rendered children while preserving the base escaping and attribute behavior.

### Component: Safe unescaped child content

#### Class: `src.air.tags.utils.SafeStr`

**Signature:**
```python
class SafeStr(str):
    def __new__(cls, value): ...
    def __repr__(self): ...
```

`SafeStr` is a plain `str` subclass used only as an escape bypass when encountered inside `Tag.children`. It is not a tag and does not provide `.render()`. Its representation follows normal string representation, e.g. `tags.SafeStr("test").__repr__()` returns `"'test'"`.

### Component: Stock HTML tag classes

All listed stock classes inherit from `src.air.tags.models.base.Tag` and use the same `attrs`, `children`, and `render` behavior unless noted. Constructor parameters set to `None` are omitted when they are typed stock-tag parameters; arbitrary extra keyword attributes are accepted through `**kwargs` and rendered by the base attribute rules.

**Signatures:**
```python
A(*children: Any, href: str | None = None, target: str | None = None, download: str | None = None, rel: str | None = None, hreflang: str | None = None, type: str | None = None, referrerpolicy: str | None = None, media: str | None = None, ping: str | None = None, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Area(*children: Any, alt: str | None = None, coords: str | None = None, download: str | None = None, href: str | None = None, ping: str | None = None, referrerpolicy: str | None = None, rel: str | None = None, shape: str | None = None, target: str | None = None, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Article(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Body(*children: Any, **kwargs: str | float | int | bool)
Div(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Footer(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Form(*children: Any, action: str | None = None, method: str | None = None, accept_charset: str | None = None, autocomplete: str | None = None, enctype: str | None = None, name: str | None = None, novalidate: str | None = None, rel: str | None = None, target: str | None = None, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
H1(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
H2(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Head(*children: Any, profile: str | None = None, **kwargs: str | float | int | bool)
Header(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Main(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Meta(*children: Any, charset: str | None = None, content: str | None = None, http_equiv: str | None = None, media: str | None = None, name: str | None = None, class_: str | None = None, id: str | None = None, **kwargs: str | float | int | bool)
Option(*children: Any, disabled: str | None = None, label: str | None = None, selected: bool | None = None, value: str | None = None, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
P(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Strong(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
Title(*children: Any, class_: str | None = None, id: str | None = None, style: str | None = None, **kwargs: str | float | int | bool)
```

**Behavior notes:**
- `A()` renders `<a></a>`; `A("Link here", href="/", class_="link")` renders `<a href="/" class="link">Link here</a>`.
- `Area` and `Meta` are self-closing. `Area(shape="rect", coords="10,20,30,40", alt="Box", href="/box")` renders `<area alt="Box" coords="10,20,30,40" href="/box" shape="rect" />`. `Meta(property="og:title", content="Test Title")` renders the unknown `property` attribute and the typed `content` attribute in normal attribute order.
- `Option` demonstrates Boolean attributes: `Option("South America", value="SA", selected=True)` renders `<option selected value="SA">South America</option>`, while `selected=False` is omitted and yields `<option value="NA">North America</option>` when `value="NA"`.
- `Body` intentionally has only `*children` and `**kwargs` in its constructor; pass `class_`, `id`, `style`, or any other body attribute through `**kwargs` rather than relying on typed parameters.
- `Article`, `Div`, `Footer`, `Form`, `H1`, `H2`, `Head`, `Header`, `Main`, `P`, `Strong`, and `Title` are normal non-self-closing tags. Nested composition preserves child order, so `Div(P("This is a", Strong("cut off"), "sentence"))` renders tag and text siblings in the order supplied.

This section covers the core HTML tag-generation contract. Document-root tags, raw fragments, script/style no-escape behavior, and SVG-specific case-sensitive naming are separate tag extensions built on the same base model.

## Raw and special rendering controls

`air` provides escape-control tag primitives for full-document rendering, wrapper-free child grouping, literal raw fragments, and script/style bodies whose content must be preserved rather than HTML-escaped.

### Component: Public special tag surface

The practical public imports for this ability are `from air import Html, Children, Raw, Script, Style` or `import air` followed by `air.Html`, `air.Children`, `air.Raw`, `air.Script`, and `air.Style`. The implementation/reference class names for the direct special tags are `src.air.tags.models.special.Html`, `src.air.tags.models.special.Children`, and `src.air.tags.models.special.Raw`; these classes are also importable as `from src.air.tags.models.special import Html, Children, Raw`.

All of these public tags are `Tag` subclasses. Except where `Raw` documents its own constructor validation, they use normal base-tag construction: positional `*children` are stored in order and keyword arguments are normalized as tag attributes when a rendered element actually emits attributes.

### Component: Document root and wrapper-free grouping

#### Class: `src.air.tags.models.special.Html`

**Import Path**: primary public form `from air import Html`; internal/test-side form `from src.air.tags.models.special import Html`

**Signature:**
```python
class Html(Tag):
    def __init__(self, *children: Any, **kwargs: str | int | float | bool): ...
    def render(self) -> str: ...
```

**Behavior:**
- `src.air.tags.models.special.Html.render` returns a complete document-root string in this exact shape: `<!doctype html><html{attrs}>{children}</html>`.
- The `<html>` element name is fixed by the class name through the base `Tag.name` behavior.
- Keyword arguments passed to `Html(...)` are rendered as attributes on the `<html>` element using the normal base `Tag.attrs` normalization rules.
- Children are rendered through the normal base `Tag.children` pipeline, so nested tags such as `Head`, `Body`, `Title`, and `Meta` render recursively, while plain string children are escaped unless a no-escape primitive is used.

#### Class: `src.air.tags.models.special.Children`

**Import Path**: primary public form `from air import Children`; internal/test-side form `from src.air.tags.models.special import Children`

**Signature:**
```python
class Children(Tag):
    def __init__(self, *children: Any, **kwargs: str | int | float | bool): ...
    def render(self) -> str: ...
```

**Behavior:**
- `src.air.tags.models.special.Children.render` returns only the rendered child content, with no surrounding element.
- Child rendering uses the normal base `Tag.children` rules: nested tags render recursively, plain strings are escaped, `SafeStr` is preserved, and other objects are stringified then escaped.
- Multiple children are concatenated in the original order, e.g. `Children(P("Hello"), P("Uma"))` renders as two adjacent `<p>` elements with no wrapper.
- Keyword arguments are accepted because construction is inherited from `Tag`, but they have no visible effect: no wrapper tag is emitted, so no attributes appear in output.

### Component: Literal raw fragments

#### Class: `src.air.tags.models.special.Raw`

**Import Path**: primary public form `from air import Raw`; internal/test-side form `from src.air.tags.models.special import Raw`

**Signature:**
```python
class Raw(Tag):
    def __init__(self, *args: Any, **kwargs: str | int | float | bool): ...
    def render(self) -> str: ...
```

**Parameters and validation:**
- Accepts at most one positional argument.
- If omitted, the raw content defaults to the empty string.
- The positional value must satisfy normal `isinstance(value, str)` semantics, so string subclasses are valid; non-string objects, including Air tag objects, are invalid.
- Keyword arguments are accepted for compatibility with tag construction but are ignored and are not rendered.

**Returns:**
- `src.air.tags.models.special.Raw.render` returns the stored raw string unchanged, without HTML escaping and without emitting a `<raw>` wrapper.
- Because `Raw` remains a `Tag` subclass after validation, it can be nested anywhere normal tag children are accepted; when a parent renders children, `Raw.render()` supplies the literal fragment.

**Raises:**
- `ValueError("Raw accepts only one string argument")` when more than one positional argument is supplied.
- `TypeError("Raw only accepts string content")` when the single positional argument is not a string.

### Component: Script/style no-escape elements

`Script` and `Style` are concrete public tags available as `from air import Script, Style` or as `air.Script` and `air.Style`. They inherit from the supporting base class `src.air.tags.models.special.NoEscapeTag`, which is not re-exported from the package root.

#### Supporting class: `src.air.tags.models.special.NoEscapeTag`

**Signature:**
```python
class NoEscapeTag(Tag):
    def render(self) -> str: ...
```

**Behavior:**
- `src.air.tags.models.special.NoEscapeTag.render` renders a normal opening and closing element using the base tag name and attributes: `<{name}{attrs}>...</{name}>`.
- The body is taken only from the first stored child when one exists; additional children are ignored.
- It bypasses the normal `Tag.children` pipeline entirely for the body. The body is therefore not HTML-escaped, and nested tag objects are not recursively rendered through their `.render()` method by this renderer.
- With no children, the body is the empty string.

For the public subclasses, this produces outputs such as `Script(js, class_="test").render()` -> `<script class="test">{js}</script>` and `Style(css, class_="test").render()` -> `<style class="test">{css}</style>`. Attribute handling for the element itself still comes from the base `Tag.attrs` rules. These tags, like `Raw`, are deliberate escape hatches and do not sanitize their content.

### Component: Choosing the primitive

- Use `air.Html` / `src.air.tags.models.special.Html` when the output should be a full HTML document beginning with `<!doctype html>`.
- Use `air.Children` / `src.air.tags.models.special.Children` when a helper should return sibling nodes without adding a container element.
- Use `air.Raw` / `src.air.tags.models.special.Raw` for one literal string fragment that must be inserted unchanged.
- Use public `air.Script` or `air.Style` for no-escape script/style elements; both are powered by `src.air.tags.models.special.NoEscapeTag`.

The render hooks that define this behavior are `src.air.tags.models.special.Html.render`, `src.air.tags.models.special.Children.render`, `src.air.tags.models.special.Raw.render`, and `src.air.tags.models.special.NoEscapeTag.render`.

## SVG tag composition

`air` exposes a public SVG tag namespace so applications can compose SVG markup with the same Python tag objects used for HTML, while preserving SVG element names whose casing matters, such as `animateMotion`, `clipPath`, and `foreignObject`.

### Component: Public SVG namespace

**Import Path:** `import air; air.svg`
**Additional public re-export:** `from air.tags import svg`

`air.svg` is a module namespace exposed as an attribute on the package root, not a single class or factory function. In the current package layout, code should use `import air` and then access `air.svg`; do not rely on `import air.svg` as a separate submodule import form.

The namespace contains a broad catalog of SVG element classes. Public compatibility should include at least these element class names:

`A`, `Animate`, `AnimateMotion`, `AnimateTransform`, `Circle`, `ClipPath`, `Defs`, `Desc`, `Ellipse`, `FeBlend`, `FeColorMatrix`, `FeComponentTransfer`, `FeComposite`, `FeConvolveMatrix`, `FeDiffuseLighting`, `FeDisplacementMap`, `FeDistantLight`, `FeDropShadow`, `FeFlood`, `FeFuncA`, `FeFuncB`, `FeFuncG`, `FeFuncR`, `FeGaussianBlur`, `FeImage`, `FeMerge`, `FeMergeNode`, `FeMorphology`, `FeOffset`, `FePointLight`, `FeSpecularLighting`, `FeSpotLight`, `FeTile`, `FeTurbulence`, `Filter`, `ForeignObject`, `G`, `Image`, `Line`, `LinearGradient`, `Marker`, `Mask`, `Metadata`, `Mpath`, `Path`, `Pattern`, `Polygon`, `Polyline`, `RadialGradient`, `Rect`, `Script`, `Set`, `Stop`, `Style`, `Svg`, `Switch`, `Symbol`, `Text`, `TextPath`, `Title`, `Tspan`, `Use`, and `View`.

### Component: SVG element classes

#### Class family: `air.svg.<ElementName>`

**Signature pattern:**
```python
class Svg(...):
    def __init__(self, *children: Any, **kwargs: str | int | float | bool): ...
    def render(self) -> str: ...
```

The same constructor/rendering pattern applies to the other SVG element classes, for example `A`, `Circle`, `Rect`, `Path`, `AnimateMotion`, `ClipPath`, `ForeignObject`, `LinearGradient`, and the `Fe*` filter elements.

**Parameters:**
- `*children`: nested Air tag objects, strings, or other values to render inside the SVG element.
- `**kwargs`: attributes rendered onto the SVG element using the shared Air tag attribute rules.

**Returns:**
- `.render()` returns an HTML/SVG markup string.

**Notes (Logic & Behavior):**
- SVG classes use the shared Air tag composition behavior: nested tag children render recursively, normal string children are escaped, safe string values bypass escaping, and other child values are stringified and escaped.
- Attribute handling is the same as for HTML tags. Python-friendly names such as `class_` are normalized, underscores become hyphens, and boolean attributes follow the shared true/false rendering rule.
- Camel-cased SVG attributes are preserved when passed as keyword names. For example, `viewBox="0 0 100 100"` is an attribute on `air.svg.Svg(...)`, not a `ViewBox` element class.
- The SVG element classes do not define custom constructors or a separate SVG renderer. Their SVG-specific behavior is the element-name casing rule described below.
- The SVG classes in this namespace are not self-closing by default. They render with paired opening and closing tags unless a subclass explicitly opts into the shared self-closing behavior.

Example:
```python
air.svg.Svg(
    air.svg.Circle(cx=50, cy=50, r=40),
    width=100,
    height=100,
    viewBox="0 0 100 100",
).render()
```

renders as a paired `<svg>...</svg>` element containing a paired `<circle></circle>` child with the supplied attributes.

### Component: Case-sensitive SVG tag names

SVG element classes are backed by a small case-preserving base behavior, commonly represented internally by `CaseTag`. It follows the shared tag renderer, but computes the element name by lowercasing only the first character of the class name and leaving the rest unchanged.

Observable name mapping:
- `air.svg.A().render()` -> `<a></a>`
- `air.svg.Svg().render()` -> `<svg></svg>`
- `air.svg.AnimateMotion().render()` -> `<animateMotion></animateMotion>`
- `air.svg.ClipPath().render()` -> `<clipPath></clipPath>`
- `air.svg.ForeignObject().render()` -> `<foreignObject></foreignObject>`
- `air.svg.FeGaussianBlur().render()` -> `<feGaussianBlur></feGaussianBlur>`
- `air.svg.LinearGradient().render()` -> `<linearGradient></linearGradient>`
- `air.svg.TextPath().render()` -> `<textPath></textPath>`

Nested composition preserves this casing at every level. For example:

```python
air.svg.AnimateMotion(air.svg.ClipPath()).render()
```

returns exactly:

```html
<animateMotion><clipPath></clipPath></animateMotion>
```

For the full child rendering, escaping, and attribute-normalization contract, use the shared Air tag-system behavior documented for ordinary HTML tags; SVG composition only changes the tag-name casing and the exported element catalog.

## HTML response rendering

`air` provides HTML-first response classes for FastAPI routes. They are ordinary FastAPI/Starlette `Response` subclasses that render Air tag objects, renderable objects, serialized tag dictionaries, or already-rendered HTML into `text/html` responses encoded as UTF-8.

### Component: Public HTML response classes

#### Class: `AirResponse`

**Import Path**: canonical public forms are `from air import AirResponse`, `import air; air.AirResponse`, and `from air.responses import AirResponse`. The repository also contains the implementation symbol name `src.air.responses.AirResponse`; when documenting exact source-qualified names, `src.air.responses.AirResponse.render` is the render method described below.

**Signature:**
```python
class AirResponse(Response):
    media_type = "text/html; charset=utf-8"

    def render(self, content: Any) -> bytes: ...
```

`AirResponse` is the permissive HTML response class. It can be supplied as a route `response_class=air.AirResponse` or instantiated directly with content, following normal `Response` construction semantics:

```python
AirResponse(content: Any = None, status_code: int = 200, headers: Mapping[str, str] | None = None, media_type: str | None = None, background: BackgroundTask | None = None)
```

**`src.air.responses.AirResponse.render` behavior:**
- If `content` is a `str`, return `content.encode("utf-8")` unchanged. This is what allows raw HTML strings such as `"<h1>Hello, World!</h1>"` to be returned as HTML.
- If `content` is a `dict`, first rebuild it into a renderable object using the serialized-tag input shape described below, then render that object.
- For all other content, call `content.render()` and encode the returned string with UTF-8.
- The response media type is `text/html; charset=utf-8`, so route responses expose the header value `text/html; charset=utf-8`.
- Unsupported non-string objects are not converted with `str()` and do not get a fallback body; normal Python exceptions from missing `.render()` or failed dictionary reconstruction propagate.

Examples of the observable contract:
- Returning `air.H1("Hello, World!")` with `response_class=air.AirResponse` produces body `<h1>Hello, World!</h1>`.
- Returning `"<h1>Hello, World!</h1>"` with `response_class=air.AirResponse` produces the same body without additional escaping or wrapping.

#### Class: `TagResponse`

**Import Path**: canonical public forms are `from air import TagResponse`, `import air; air.TagResponse`, and `from air.responses import TagResponse`. The repository also contains the implementation symbol name `src.air.responses.TagResponse`.

**Signature:**
```python
class TagResponse(Response):
    media_type = "text/html; charset=utf-8"

    def render(self, content: Any) -> bytes: ...
```

`TagResponse` is the stricter tag/renderable response class. It can be used as `response_class=air.TagResponse` on a route or returned directly as a response instance, for example `return air.TagResponse(air.H1("Hello, World!"))`.

The inherited constructor follows the normal `Response` shape:

```python
TagResponse(content: Any = None, status_code: int = 200, headers: Mapping[str, str] | None = None, media_type: str | None = None, background: BackgroundTask | None = None)
```

**Render behavior:**
- If `content` is a `dict`, first rebuild it into a renderable object using the serialized-tag input shape described below.
- Then unconditionally call `content.render()` and return the result encoded with UTF-8.
- `TagResponse` does **not** special-case `str`. A plain string therefore fails with the normal missing-attribute error, e.g. an `AttributeError` because `str` has no `.render()` method.
- The response media type is `text/html; charset=utf-8`.

`TagResponse` renders whatever the tag system’s `.render()` method returns. It does not inspect tag internals beyond optional dictionary reconstruction and calling `.render()`. It supports ordinary tag trees, full `air.Html(...)` documents, mixed text/tag children, and helper functions that return Air tag objects.

**Subclassing note:** `super().render(content)` returns `bytes`. If a subclass interpolates that value directly into a string or f-string, the Python bytes representation appears in the output, such as `b'<main><h2>Hello, World!</h2></main>'`. Subclasses that want HTML string composition should explicitly decode the bytes before composing and then encode the final body.

### Component: Accepted serialized-tag dictionary input

Both `AirResponse` and `TagResponse` accept a minimal serialized tag dictionary form before rendering. This is an accepted response-input shape, not a separate public serialization API.

Required keys:
- `_module`: importable module path containing the target class or callable.
- `_name`: attribute name to retrieve from that module.

Optional keys:
- `_children`: iterable of child values; defaults to no children when omitted.
- `_attrs`: mapping of keyword attributes; defaults to `{}` when omitted.

Reconstruction behavior:
- Each child in `_children` is examined. Child values that are themselves `dict` objects are rebuilt recursively using the same shape.
- Non-dict children are forwarded unchanged into the reconstructed object.
- The target object is created with the rebuilt children as positional arguments and `_attrs` as keyword arguments, then the resulting object is rendered by the response class.
- There is no custom validation, wrapping, or error translation. Missing `_module` or `_name` keys raise normal `KeyError`; failed imports raise normal import errors such as `ModuleNotFoundError`; missing attributes raise `AttributeError`; constructor errors propagate from the target callable.

### Component: Relationship to Air tag rendering

These response classes rely on the earlier tag-system contract: Air tags and compatible objects expose `.render() -> str`. `AirResponse` adds support for already-rendered HTML strings; `TagResponse` requires a renderable object after optional dictionary reconstruction. Both classes encode the final HTML as UTF-8 bytes and produce HTML responses suitable for FastAPI routes.

## Server-sent event streaming

`air` provides a Server-Sent Events response class for streaming incremental browser updates from FastAPI/Air routes. `SSEResponse` is a `StreamingResponse`-compatible transport that formats non-byte yielded values as SSE `message` events while preserving raw byte chunks for callers that already provide their own event-stream framing.

### Component: SSE response transport

**Import Path**: `from src.air.responses import SSEResponse`
**Public convenience import**: `from air import SSEResponse` or `import air; air.SSEResponse`

#### Class: `src.air.responses.SSEResponse`

**Signature:**
```python
class SSEResponse(StreamingResponse):
    media_type = "text/event-stream"

    def __init__(
        self,
        content: ContentStream,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
        background: BackgroundTask | None = None,
    ) -> None: ...

    async def stream_response(self, send: Send) -> None: ...
```

**Description:**
`src.air.responses.SSEResponse` subclasses Starlette’s `StreamingResponse`. It should be instantiated like `StreamingResponse`, typically with an async iterator/generator as the first positional argument:

```python
return air.SSEResponse(event_generator())
```

The class does not require a custom constructor contract beyond `StreamingResponse` compatibility. Inherited initialization must set up the normal streaming response state, including `body_iterator`, `status_code`, `raw_headers`, and `charset`; `SSEResponse` customizes only how chunks are framed during `stream_response()`.

**Response contract:**
- Default media type is `text/event-stream`.
- When used without overriding the media type, the emitted `content-type` header is `text/event-stream; charset=utf-8`.
- Normal `StreamingResponse` options such as `status_code`, `headers`, `media_type`, and `background` remain available through inherited construction.

#### Method: `stream_response`

**Signature:**
```python
async def stream_response(self, send: Send) -> None
```

**Behavior:**
- Sends the HTTP response-start message using the inherited `status_code` and `raw_headers`.
- Iterates `self.body_iterator` asynchronously and sends one response-body part per yielded chunk with `more_body=True`.
- After the iterator is exhausted, sends a final empty body `b""` with `more_body=False`.

**Chunk framing rules:**
- `bytes` and `memoryview` chunks bypass all formatting and are sent unchanged. This check happens before renderable-object detection.
- Every other chunk is wrapped as one SSE event with the fixed event name `message`:
  - first line: `event: message`
  - one `data: ...` line for each logical line of content
  - a blank line terminator after the event
- Air tags and any object exposing a `.render()` method are rendered by calling `.render()` first. This includes the tag objects described by the HTML/SVG tag system.
- Other non-byte values are converted with `str(...)`.
- Rendered or stringified content is split with Python-style `.splitlines()`, and each resulting line receives the `data: ` prefix.
- The formatted SSE frame is encoded with `self.charset` before being sent.

`SSEResponse` does not use the serialized tag-dictionary reconstruction behavior provided by `AirResponse` and `TagResponse`. For non-byte chunks it only renders objects with `.render()` or falls back to `str(...)`.

**Observable output examples:**

Yielding two Air tags, `air.P("Hello")` and `air.P("World")`, produces:

```text
event: message
data: <p>Hello</p>

event: message
data: <p>World</p>

```

Yielding a tag whose rendered content spans multiple lines, such as `air.P("Hello\nWorld")`, produces multiple `data:` lines in one event:

```text
event: message
data: <p>Hello
data: World</p>

```

Yielding a plain string with a newline, such as `"Hello\nWorld"`, follows the same line-splitting rule:

```text
event: message
data: Hello
data: World

```

### Component: Usage boundaries

`SSEResponse` is transport-only: it does not inspect HTMX headers, does not add custom event IDs or retry fields, and does not expose a higher-level API for custom event names. If custom SSE fields or preformatted frames are needed, yield `bytes` or `memoryview` chunks directly. Normal non-streaming HTML responses remain the responsibility of `AirResponse` and `TagResponse`.

## Jinja template rendering

`air` provides a small callable wrapper around FastAPI/Jinja template responses. Create one `JinjaRenderer` for a template directory, call it from a FastAPI or Air route with the current request and template name, and pass template variables through a context mapping and/or keyword arguments. The wrapper also bridges Air tag objects into templates by rendering top-level `Tag` values before handing the context to Jinja.

### Component: Public renderer entry point

**Import Path**: `from air import JinjaRenderer` (canonical tested/public form). The package root re-exports this class as `air.JinjaRenderer`, so `import air; air.JinjaRenderer(...)` is also a documented public usage pattern. The implementation/reference symbol is `src.air.templates.JinjaRenderer`.

#### Class: `src.air.templates.JinjaRenderer`

**Signature:**
```python
class JinjaRenderer:
    def __init__(
        self,
        directory: str | PathLike[str] | Sequence[str | PathLike[str]],
        context_processors: list[Callable[[Request], dict[str, Any]]] | None = None,
        env: jinja2.Environment | None = None,
    ) -> None: ...

    def __call__(
        self,
        request: Request,
        name: str,
        context: dict[Any, Any] | None = None,
        **kwargs: Any,
    ): ...
```

**Constructor parameters:**
- `directory`: template directory or directories passed to FastAPI's `Jinja2Templates`.
- `context_processors`: optional list of request-aware context processor callables, forwarded to `Jinja2Templates`.
- `env`: optional `jinja2.Environment`, forwarded to `Jinja2Templates`.

**Constructor behavior:**
- A renderer instance owns a `templates` attribute containing the configured `fastapi.templating.Jinja2Templates` object.
- The wrapper does not add custom template loading or custom exception translation; invalid directories, missing templates, and render-time errors propagate from the underlying FastAPI/Starlette/Jinja machinery.

### Component: Template response call contract

#### Method: `JinjaRenderer.__call__`

**Parameters:**
- `request`: a FastAPI/Starlette-compatible request object, normally the `Request` injected into a route handler.
- `name`: template filename/name to render, such as `"home.html"`.
- `context`: optional mapping of template variables. If `None` or omitted, an empty dict is created for that call.
- `**kwargs`: additional template variables merged into the context.

**Context behavior:**
- If a non-`None` `context` dict is provided, that same dict is mutated in place.
- Keyword arguments are merged into the context after the explicit mapping, so `kwargs` override existing keys with the same name.
- After merging, only direct/top-level values in the final context mapping are inspected for Air tag conversion.
- A value is auto-rendered only when it is an instance of Air's `Tag` class; such values are replaced in the context with `value.render()`. Nested tags inside lists, tuples, dicts, or other containers are not recursively converted.
- The conversion relies only on the shared tag-system contract that `Tag.render() -> str` returns the HTML serialization.

**Returns:**
- The exact return value of:
```python
self.templates.TemplateResponse(request=request, name=name, context=context)
```
- This is the FastAPI/Starlette template response object produced by `Jinja2Templates.TemplateResponse`, not a rendered string and not an Air-specific `AirResponse` or `TagResponse` wrapper.
- When returned from a normal FastAPI or `air.Air` route, the response is an HTML template response with content type `text/html; charset=utf-8`.

**Rendering notes:**
- Missing variables and escaping behavior follow normal Jinja rules.
- Auto-rendered Air tags become HTML strings before Jinja renders the template. If that HTML should be inserted unescaped, the template must opt in with Jinja's safe rendering, for example `{{ content|safe }}`.
- The renderer is independent of Air's default response classes; its route integration comes from returning the underlying template response object.

### Component: Typical usage

```python
from fastapi import Request
from air import JinjaRenderer

jinja = JinjaRenderer(directory="templates")

@app.get("/")
def index(request: Request):
    return jinja(request, name="home.html")
```

Context and keyword arguments can be combined; keyword values take precedence and mutate the supplied context mapping:

```python
context = {"title": "Original", "content": "Hello"}
return jinja(request, name="home.html", context=context, title="Updated")
```

Air tags may be passed directly as top-level context values:

```python
import air

return jinja(
    request,
    name="page.html",
    title="Jinja + Air",
    content=air.Main(air.P("Air Tags work great with Jinja")),
)
```

Before template rendering, the `content` value above is replaced with the rendered HTML string from the `Main` tag.

## Pydantic-backed form workflows

`air` provides a Pydantic-backed form object that can be subclassed for a specific `BaseModel`, populated from submitted form data, inspected for validation success or errors, and rendered back as an HTML fieldset fragment for redisplay.

### Component: AirForm lifecycle and public entry points

#### Class: `src.air.forms.AirForm`

**Import Path**: primary public forms are `import air; air.AirForm`, `from air.forms import AirForm`, and the test-side/internal-compatible form `from src.air.forms import AirForm`.

**Signature:**
```python
class AirForm:
    model: type[pydantic.BaseModel] | None = None
    data: Any = None
    initial_data: dict | None = None
    errors: list[pydantic_core.ErrorDetails] | None = None
    is_valid: bool = False

    def __init__(self, initial_data: dict | None = None): ...
    async def __call__(self, form_data: dict[Any, Any] | starlette.datastructures.FormData) -> Self: ...
    def validate(self, form_data: dict[Any, Any] | starlette.datastructures.FormData): ...
    @classmethod
    async def from_request(cls, request: Request) -> Self: ...
    @property
    def widget(self) -> Callable: ...
    def render(self) -> tags.SafeStr: ...
```

**Subclass contract:**
- A usable subclass must set `model` to a concrete `pydantic.BaseModel` subclass.
- Instantiating `src.air.forms.AirForm` itself, or any subclass whose `model` is still `None`, raises `NotImplementedError("model")`.
- `initial_data` is stored on the instance and is used by rendering only; it is not merged into validation input.

**Instance state:**
- `data` is assigned to the constructed Pydantic model instance after successful validation.
- `errors` is assigned to the raw `pydantic.ValidationError.errors()` list after failed validation.
- `is_valid` starts as `False` and is set to `True` after successful validation.
- Validation mutates the existing form instance in place. The form does not automatically clear previous `data`, `errors`, or `is_valid` before each validation attempt, so callers should treat repeated validation on the same object as stateful.

#### Method: `src.air.forms.AirForm.validate`

**Signature:**
```python
def validate(self, form_data: dict[Any, Any] | FormData): ...
```

**Behavior:**
- Constructs the configured model as `self.model(**form_data)`.
- On success, stores the model instance in `self.data`, sets `self.is_valid = True`, and returns `None`.
- On `pydantic.ValidationError`, stores `e.errors()` in `self.errors`, leaves `is_valid` false unless it was already changed by an earlier validation, does not raise the validation exception, and returns `None`.
- The error payload is unmodified Pydantic output. For example, invalid integer parsing produces entries with keys such as `type`, `loc`, `msg`, `input`, and `url`, with `loc` values like `("age",)` and Pydantic’s original message text.

#### Callable instance contract: `src.air.forms.AirForm.__call__`

**Signature:**
```python
async def __call__(self, form_data: dict[Any, Any] | FormData) -> Self: ...
```

Calling a form instance as an async dependency validates the supplied data on that same object and returns `self`. This allows dependency-style code to receive the mutated form object with `is_valid`, `data`, and `errors` already populated.

#### Classmethod: `src.air.forms.AirForm.from_request`

**Signature:**
```python
@classmethod
async def from_request(cls, request: Request) -> Self: ...
```

**Behavior:**
- Awaits `request.form()` to obtain submitted form data.
- Creates a new `cls()` instance with no `initial_data` argument.
- Validates the submitted form data through the async callable form contract.
- Returns the populated instance of the subclass.

This method is suitable both as a FastAPI dependency target, e.g. `Depends(CheeseForm.from_request)`, and for manual request handling inside an async view.

### Component: Rendering a form instance

#### Method: `src.air.forms.AirForm.render`

**Signature:**
```python
def render(self) -> tags.SafeStr: ...
```

**Behavior:**
- Calls the instance’s `widget` callable with keyword arguments `model=self.model`, `data=self.initial_data`, and `errors=self.errors`.
- Wraps the widget’s returned HTML text in `tags.SafeStr` and returns that `SafeStr` object. Because it is a safe string, embedding `form.render()` inside another Air tag such as `air.Form(...)` inserts the fragment without escaping it.
- The default widget renders a `<fieldset>...</fieldset>` fragment, not a surrounding `<form>` element. Callers should wrap it in `air.Form(...)` when a full form element is needed.
- Value repopulation in the default render path comes from `initial_data` only, not from `data` after successful validation and not from request form data loaded by `from_request()`.
- Error display is driven by the current `errors` list.

**Default output shape:**
For a model with `name: str` and `age: int`, rendering a fresh form returns exactly:
```html
<fieldset><label>name<input type="text" name="name" id="name" /></label><label>age<input type="number" name="age" id="age" /></label></fieldset>
```
With `initial_data={"name": "Cheddar", "age": 3}`, it returns exactly:
```html
<fieldset><label>name<input type="text" value="Cheddar" name="name" id="name" /></label><label>age<input type="number" value="3" name="age" id="age" /></label></fieldset>
```
After validation errors for both fields, the same model renders invalid fields with `aria-invalid="true"` and a small error message:
```html
<fieldset><label>name<input aria-invalid="true" type="text" name="name" id="name" /><small id="name-error">Please correct this error.</small></label><label>age<input aria-invalid="true" type="number" name="age" id="age" /><small id="age-error">Please correct this error.</small></label></fieldset>
```

#### Property: `widget`

The default `widget` property returns the repository’s standard form widget. A custom form may override `widget` with a callable that accepts the keyword arguments `model`, `data`, and `errors` and returns HTML text. Detailed field metadata and default widget type-inference behavior are covered by the form-field/widget workflow; for `AirForm`, the important contract is that rendering delegates to such a callable and returns its output as `SafeStr`.

## Form field metadata and default widgets

`air` maps Pydantic field definitions to a small default HTML widget system: `src.air.forms.AirField` stores Air-specific rendering hints in Pydantic field metadata, and `src.air.forms.default_form_widget` reads a model’s fields to render a deterministic `<fieldset>` of labeled inputs for use by `AirForm.render()`.

### Component: Field metadata with `src.air.forms.AirField`

**Import Path**: primary public form `import air; air.AirField`; also supported as `from air.forms import AirField` and `from src.air.forms import AirField`.

**Signature:**
```python
def AirField(
    default: Any = None,
    *,
    type: str | None = None,
    label: str | None = None,
    default_factory: Callable[[], Any] | None = None,
    alias: str | None = None,
    title: str | None = None,
    description: str | None = None,
    gt: float | None = None,
    ge: float | None = None,
    lt: float | None = None,
    le: float | None = None,
    multiple_of: float | None = None,
    min_length: int | None = None,
    max_length: int | None = None,
    pattern: str | None = None,
    max_digits: int | None = None,
    decimal_places: int | None = None,
    examples: list[Any] | None = None,
    deprecated: bool | str | None = None,
    exclude: bool = False,
    discriminator: str | None = None,
    frozen: bool | None = None,
    validate_default: bool | None = None,
    repr: bool = True,
    init_var: bool | None = None,
    kw_only: bool | None = None,
    json_schema_extra: dict | None = None,
    **extra: Any,
) -> Any: ...
```

**Behavior:**
- Returns the normal `pydantic.Field(...)` result, suitable for direct use as a `BaseModel` field default.
- The root package re-exports the function as `air.AirField`.
- If `json_schema_extra` is omitted, a new metadata dict is created.
- If a `json_schema_extra` dict is supplied, that same mapping is augmented before being forwarded to Pydantic; existing unrelated keys are preserved.
- If `type` is truthy, the metadata receives `json_schema_extra[type] = True`. The value is a flag name, not a Python type object.
- If `label` is truthy, the metadata receives `json_schema_extra["label"] = label`, replacing any previous `"label"` value in the supplied mapping.
- All other parameters are forwarded to `pydantic.Field` unchanged; `AirField` adds no custom validation and raises no Air-specific exceptions.

The observable result on a Pydantic model is that `model.model_fields[field_name].json_schema_extra` contains the Air widget hints consumed by the default renderer.

### Component: Default widget generation with `src.air.forms.default_form_widget`

**Import Path**: public module form `from air.forms import default_form_widget`; the source-layout-compatible form `from src.air.forms import default_form_widget` also resolves in this repository. `default_form_widget` is not re-exported as `air.default_form_widget`.

**Signature:**
```python
def default_form_widget(
    model: type[BaseModel],
    data: dict | None = None,
    errors: list | None = None,
) -> str: ...
```

**Parameters and returns:**
- `model`: a Pydantic `BaseModel` subclass. Fields are rendered by iterating `model.model_fields` in model field order.
- `data`: optional value mapping. A field is repopulated only when its field name is present as a key in `data`; then the generated input includes `value="..."` using that value’s string form through the tag renderer.
- `errors`: optional Pydantic-style error list. Errors are matched to fields by `error["loc"][0]`; deeper location components and the Pydantic error message text do not affect rendering.
- Returns a rendered HTML `str`, not tag objects.

**Input type selection:**
Special metadata flags in `field_info.json_schema_extra` take precedence. The recognized truthy flag names are exactly: `hidden`, `email`, `password`, `url`, `datedatetime-local`, `month`, `time`, `color`, and `file`. The unusual literal `datedatetime-local` is part of the contract. If no special flag is present, the fixed annotation mapping is: `int` and `float` -> `number`, `bool` -> `checkbox`, `str` -> `text`, and all other annotations -> `text`.

**Exact HTML shape:**
- The outer wrapper is exactly one `<fieldset>...</fieldset>`.
- Each model field contributes one `<label>...</label>` directly inside the fieldset, in field order.
- Within each label, the direct children are: label text first, then one self-closing `<input ... />`, then either an error `<small>` element or no visible content.
- Label text is `json_schema_extra["label"]` when present/truthy; otherwise it is the raw field name.
- Input `name` and `id` are both the raw field name.
- Invalid fields receive `aria-invalid="true"` on the input and append `<small id="{field_name}-error">Please correct this error.</small>` inside the same label. The displayed error text is always exactly `Please correct this error.`.

**Observable input attribute order:**
The default widget’s rendered strings are deterministic. For a normal field the input attributes render as `type`, then `name`, then `id`, for example:
```html
<input type="text" name="name" id="name" />
```
With repopulated data, `value` appears after `type` and before `name`:
```html
<input type="text" value="Cheddar" name="name" id="name" />
```
With an error and no value, `aria-invalid` appears before `type`:
```html
<input aria-invalid="true" type="number" name="age" id="age" />
```

### Component: Interaction with `AirForm.render()`

`AirForm.widget` returns `src.air.forms.default_form_widget` by default, and `AirForm.render()` calls it as `self.widget(model=self.model, data=self.initial_data, errors=self.errors)` before wrapping the resulting HTML string in `SafeStr`. This means the metadata written by `AirField` and the exact widget output above determine the default rendered form fragment that can be nested safely inside tags such as `air.Form(...)`.

## Prototype page layouts

`air` includes quick-start page layout helpers for rapid prototypes: one emits an MVP.css page and the other emits a PicoCSS page. Both helpers accept top-level Air tag children, promote only head-oriented direct children into `<head>`, wrap the remaining direct children in `<body><main>...`, and return an already-rendered full HTML document string.

### Component: Public layout entry points and shared contract

The package root exposes the layouts module, so both of these public use forms must work:

- `import air; air.layouts.mvpcss(...)` and `air.layouts.picocss(...)`
- `from air.layouts import mvpcss, picocss`

For benchmark compatibility, the repository symbols are also available as `src.air.layouts.mvpcss` and `src.air.layouts.picocss`; direct imports such as `from src.air.layouts import mvpcss` and `from src.air.layouts import picocss` are supported.

Shared behavior for both layout functions:

- Return type is `str`, not a tag object. The returned string is the result of rendering a full Air `Html` document and begins exactly with `<!doctype html>`.
- Only **direct top-level** children whose runtime type is one of `Base`, `Link`, `Meta`, `Script`, `Style`, or `Title` are promoted into `<head>`. Nested head tags are not searched for or promoted.
- All other direct children are body content and are rendered through the normal Air tag child-rendering rules.
- Child ordering is preserved within each partition: promoted head children keep their original relative order, and body children keep their original relative order.
- The `<head>` order is fixed: stylesheet `<link>` first, injected HTMX `<script>` second when enabled, then promoted head children.
- `htmx` defaults to `True`. Passing `htmx=False` suppresses only the injected HTMX script; stylesheet inclusion, head promotion, body wrapping, and ordering are otherwise unchanged.
- `**kwargs` are accepted by the function signatures but ignored and have no effect on output.

The injected HTMX script, when enabled, is:

```html
<script src="https://cdn.jsdelivr.net/npm/htmx.org@2.0.6/dist/htmx.min.js" integrity="sha384-Akqfrbj/HpNVo8k11SXBb6TlBWmXXlYQrCSqEWmyKJe+hDm3Z/B2WVG4smwBkRVm" crossorigin="anonymous"></script>
```

### Component: MVP.css layout

#### Function: `src.air.layouts.mvpcss`

**Import Path**: primary direct import `from src.air.layouts import mvpcss`; public use forms `import air; air.layouts.mvpcss(...)` and `from air.layouts import mvpcss`.

**Signature:**
```python
def mvpcss(*children: Any, htmx: bool = True, **kwargs: Any) -> str: ...
```

**Parameters:**
- `*children`: direct top-level children to partition into head and body content using the shared rule above.
- `htmx`: controls only whether the default HTMX script is inserted into `<head>`.
- `**kwargs`: ignored.

**Returns:**
A rendered full HTML document string using MVP.css. The stylesheet link is always the first child of `<head>` and renders as:

```html
<link href="https://unpkg.com/mvp.css" rel="stylesheet" />
```

**Document structure:**
- `<head>` contains the MVP.css stylesheet link, then the optional HTMX script, then promoted head children.
- Non-head children render inside `<body><main>...</main></body>`.

For example, `mvpcss(H1("Cheese Monger"), Title("Cheese Monger"))` returns exactly:

```html
<!doctype html><html><head><link href="https://unpkg.com/mvp.css" rel="stylesheet" /><script src="https://cdn.jsdelivr.net/npm/htmx.org@2.0.6/dist/htmx.min.js" integrity="sha384-Akqfrbj/HpNVo8k11SXBb6TlBWmXXlYQrCSqEWmyKJe+hDm3Z/B2WVG4smwBkRVm" crossorigin="anonymous"></script><title>Cheese Monger</title></head><body><main><h1>Cheese Monger</h1></main></body></html>
```

This helper is also used by Air’s built-in HTML error pages with `htmx=False`, so the no-HTMX branch must keep the same document shape while omitting only the injected script.

### Component: PicoCSS layout

#### Function: `src.air.layouts.picocss`

**Import Path**: primary direct import `from src.air.layouts import picocss`; public use forms `import air; air.layouts.picocss(...)` and `from air.layouts import picocss`.

**Signature:**
```python
def picocss(*children: Any, htmx: bool = True, **kwargs: Any) -> str: ...
```

**Parameters:**
- `*children`: direct top-level children to partition into head and body content using the shared rule above.
- `htmx`: controls only whether the default HTMX script is inserted into `<head>`.
- `**kwargs`: ignored.

**Returns:**
A rendered full HTML document string using PicoCSS. The stylesheet link is always the first child of `<head>` and renders as:

```html
<link href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css" rel="stylesheet" />
```

**Document structure:**
- `<head>` contains the PicoCSS stylesheet link, then the optional HTMX script, then promoted head children.
- Non-head children render inside `<body><main class="container">...</main></body>`.

For example, `picocss(H1("Cheese Monger"), Title("Cheese Monger"))` returns exactly:

```html
<!doctype html><html><head><link href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css" rel="stylesheet" /><script src="https://cdn.jsdelivr.net/npm/htmx.org@2.0.6/dist/htmx.min.js" integrity="sha384-Akqfrbj/HpNVo8k11SXBb6TlBWmXXlYQrCSqEWmyKJe+hDm3Z/B2WVG4smwBkRVm" crossorigin="anonymous"></script><title>Cheese Monger</title></head><body><main class="container"><h1>Cheese Monger</h1></main></body></html>
```

### Component: Relationship to tag rendering

These layout helpers assemble Air tag objects internally but expose only the rendered HTML string. They should therefore be treated like convenience page renderers, not as composable tag subclasses; callers that need a tag object should build `Html`, `Head`, `Body`, and `Main` directly instead of using these helpers.

## HTMX request detection

`air` provides a small FastAPI dependency for detecting HTMX-originated requests from the `HX-Request` header. Routes can inject the resulting boolean with `Depends(...)` and choose between full-page and partial-response behavior without coupling the check to Air-specific response rendering.

### Component: HTMX header dependency

#### Function: `src.air.requests.is_htmx_request`

**Import Path**: `from src.air.requests import is_htmx_request`
**Public package-root form**: `import air; air.is_htmx_request`

Both forms must resolve to the same dependency function. The package-root form is part of the public Air surface and is suitable for route declarations such as `Depends(air.is_htmx_request)`.

**Signature:**
```python
def is_htmx_request(hx_request: str | None = Header(default=None)) -> bool: ...
```

**Parameters:**
- `hx_request`: The value injected by FastAPI from `Header(default=None)`. FastAPI maps the Python parameter name to the `hx-request` HTTP header. The value may be `None` when the header is absent, and absence must be handled without raising an error.

**Returns:**
- `bool`: `True` only when `hx_request` is present and `hx_request.lower()` is exactly the string `"true"`.
- `False` when the header is missing, when it is `"false"`, or when it is any other value whose lowercase form is not exactly `"true"`.

**Raises:**
- No Air-specific exceptions. Non-HTMX requests are represented by `False`, not by an error response.

**Notes (Logic & Behavior):**
- The dependency checks only the `hx-request` header; other HTMX headers are not part of this contract.
- Matching is case-insensitive only through lowercasing and exact comparison to `"true"`. Do not treat other truthy-looking values such as `"1"` or `"yes"` as HTMX requests.
- The function is a normal FastAPI dependency and works in ordinary `fastapi.FastAPI` routes as well as in `air.Air` routes. It does not require `AirResponse`, `TagResponse`, or any Air-specific application object.

**Usage example:**
```python
from fastapi import Depends, FastAPI
import air

app = FastAPI()

@app.get("/fragment")
def fragment(is_htmx: bool = Depends(air.is_htmx_request)):
    if is_htmx:
        return {"mode": "partial"}
    return {"mode": "full"}
```

Observable header mapping for this dependency:
- Request header `hx-request: true` -> injected value `True`.
- Request header `hx-request: false` -> injected value `False`.
- No `hx-request` header -> injected value `False`.

## Background task integration

Air exposes FastAPI-compatible background task collection through an Air-facing class, letting route handlers queue synchronous or asynchronous callables that run in FastAPI’s normal post-response background phase.

### Component: Air background task wrapper

#### Class: `src.air.background.BackgroundTasks`

**Import Path**: `from src.air.background import BackgroundTasks`
**Convenience Import Path**: `import air; air.BackgroundTasks` or `from air import BackgroundTasks`

**Signature:**
```python
class BackgroundTasks(fastapi.background.BackgroundTasks):
    def __init__(self, tasks: Sequence[BackgroundTask] | None = None) -> None: ...
```

**Description:**
`src.air.background.BackgroundTasks` is a subclass of FastAPI’s `BackgroundTasks`, re-exported at the package root as `air.BackgroundTasks`. It is intended to behave as the same task collector FastAPI already understands for dependency injection and response lifecycle execution; Air does not add a separate scheduler, custom execution policy, custom exceptions, or extra configuration.

**Construction and exposed state:**
- `BackgroundTasks()` must be valid with no arguments.
- The optional `tasks` constructor argument follows the inherited FastAPI/Starlette collector behavior: when provided, it seeds the collection of queued background tasks.
- Instances expose the inherited `.tasks` collection. This collection is observable compatibility surface: after tasks are added, it contains task objects in insertion order.

#### Method: `src.air.background.BackgroundTasks.add_task`

**Signature:**
```python
def add_task(
    self,
    func: Callable[P, Any],
    *args: P.args,
    **kwargs: P.kwargs,
) -> None: ...
```

**Parameters:**
- `func`: Callable to execute after the response has been sent. Both regular `def` callables and `async def` callables are supported through the inherited FastAPI behavior.
- `*args`: Positional arguments to pass to `func` when the background task runs.
- `**kwargs`: Keyword arguments to pass to `func` when the background task runs.

**Returns:**
- `None`. The method mutates the task collection instead of returning a task handle.

**Postconditions and behavior:**
- `src.air.background.BackgroundTasks.add_task` queues the callable for later execution by the inherited FastAPI/Starlette background task machinery.
- Each call appends one task object to the instance’s `.tasks` collection, preserving insertion order.
- The stored task object exposes `.func`, and for a call such as `tasks.add_task(creeping_task)`, `tasks.tasks[0].func` is the original `creeping_task` callable. This minimal object shape must remain available for direct inspection or manual execution.
- Positional and keyword arguments supplied to `add_task` are associated with the stored task and are used when that task is executed by the background task runner.

### Component: Usage contract in Air apps

Use `BackgroundTasks` as a route parameter type and call `add_task(...)` during request handling:

```python
import air

app = air.Air()

@app.get("/big-process")
async def big_process(background_tasks: air.BackgroundTasks):
    background_tasks.add_task(creeping_task)
    return air.H1("Hello, World!")
```

When used this way, FastAPI injects the collector, the route can return its normal response immediately, and queued work runs during the standard post-response background phase. Under synchronous test clients, side effects from queued tasks are visible after the request call completes. The background-task integration is independent of Air’s HTML rendering features; returning an Air tag from the route is only one common usage pattern.

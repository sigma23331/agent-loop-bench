Implement the Python repository from scratch in `/workspace/premailer` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`premailer` is a Python library and command-line tool for preparing HTML email markup for delivery. Its core job is to take HTML or XHTML documents that contain CSS in `<style>` blocks, linked stylesheets, or caller-supplied CSS, resolve those rules against the document tree, and rewrite the result as inline `style` attributes that work in restrictive email clients.

The main interface is the `Premailer` class, with a convenience `transform()` function for one-off conversions and a `python -m premailer` CLI for file or stdin/stdout workflows. Under the hood, the project parses HTML with `lxml`, parses CSS with `cssutils`, applies selector precedence and `!important` handling, merges computed declarations with any existing inline styles, and can preserve or emit leftover CSS that cannot be safely inlined.

In addition to CSS inlining, `premailer` supports several email-oriented post-processing steps:

- rewriting relative `href` and `src` links against a configured base URL
- loading external stylesheets from HTTP(S) or, when explicitly allowed, local files
- adding legacy HTML attributes such as `bgcolor`, `align`, `width`, and `height` as fallbacks for older mail clients
- controlling output cleanup, including whether to keep style tags, remove classes, preserve handlebar syntax, and serialize as HTML or XML
- reusing cached CSS parsing and selector compilation to improve throughput when transforming many documents

Most users interact with the repository by embedding `premailer` in an email generation pipeline or by running the CLI to convert finished newsletter templates before sending.

## HTML email CSS inlining

This ability turns CSS rules found in an HTML/XHTML document and optional stylesheet inputs into inline `style` attributes suitable for email clients. The main reusable API is `premailer.premailer.Premailer`; the one-shot API is `premailer.premailer.transform`.

### Component: Primary public inlining interfaces

#### Class: `premailer.premailer.Premailer`

**Import Path**: primary tested/module forms: `from premailer.premailer import Premailer`; `import premailer.premailer` then `premailer.premailer.Premailer`; `from premailer import premailer` then `premailer.Premailer`. Package-level public forms are also supported: `from premailer import Premailer` and `import premailer; premailer.Premailer`.

**Signature:**
```python
class Premailer:
    def __init__(
        self,
        html=None,
        base_url=None,
        disable_link_rewrites=False,
        preserve_internal_links=False,
        preserve_inline_attachments=True,
        preserve_handlebar_syntax=False,
        exclude_pseudoclasses=True,
        keep_style_tags=False,
        include_star_selectors=False,
        remove_classes=False,
        capitalize_float_margin=False,
        strip_important=True,
        external_styles=None,
        css_text=None,
        method="html",
        base_path=None,
        disable_basic_attributes=None,
        disable_validation=False,
        cache_css_parsing=True,
        cssutils_logging_handler=None,
        cssutils_logging_level=None,
        disable_leftover_css=False,
        align_floating_images=True,
        remove_unset_properties=True,
        allow_network=True,
        allow_insecure_ssl=False,
        allow_loading_external_files=False,
        session=None,
    ): ...
```

`Premailer` stores transformation configuration and can be reused for multiple `transform()` calls without retaining per-document CSS rule state. If `external_styles` or `css_text` is a single string, it is normalized to a one-item list. If `disable_basic_attributes is None`, it becomes an empty list. `session` defaults to the imported `requests` module. When `cssutils_logging_handler` is provided it is attached to `cssutils.log`; when `cssutils_logging_level` is provided it sets that logger level.

Important defaults include `exclude_pseudoclasses=True`, `keep_style_tags=False`, `include_star_selectors=False`, `strip_important=True`, `method="html"`, `cache_css_parsing=True`, `disable_leftover_css=False`, `align_floating_images=True`, `remove_unset_properties=True`, `allow_network=True`, `allow_insecure_ssl=False`, and `allow_loading_external_files=False`.

#### Function: `premailer.premailer.transform`

**Import Path**: `from premailer.premailer import transform`; package-level public form: `from premailer import transform`.

**Signature:**
```python
def transform(html, pretty_print=False, **kwargs): ...
```

This convenience wrapper constructs `Premailer(**kwargs)` and calls `.transform(html, pretty_print=pretty_print)`. For string input it returns the serialized transformed document as `str`; for non-string lxml input it follows `Premailer.transform()` return semantics. Its `pretty_print` default is `False`, unlike the method default.

### Component: `Premailer.transform()` inlining workflow

**Method Signature:**
```python
def transform(self, html=None, pretty_print=True, **kwargs): ...
```

**Input and returns:**
- HTML may be supplied either to `Premailer(html=...)` or to `Premailer.transform(html=...)`, but not both.
- String markup is parsed and returned as a decoded serialized `str`. Serialization defaults are `method=self.method`, `pretty_print=pretty_print`, and `encoding="utf-8"`, with additional `**kwargs` forwarded to `lxml.etree.tostring`.
- If the input object has `getroottree`, the method transforms that lxml tree in place and returns the object produced by `html.getroottree()` instead of serializing.

**Raises:**
- `TypeError("Can't pass html argument twice")` when both constructor and method receive HTML.
- `TypeError("must pass html as first argument")` when neither receives HTML.
- `ValueError("Base URL must have a scheme")` when URL rewriting is enabled and `base_url` has no scheme.
- In XML mode, malformed XML propagates `lxml.etree.XMLSyntaxError`.
- External stylesheet loading errors, including `ExternalNotFoundError`, `ExternalFileLoadingError`, and HTTP errors from `response.raise_for_status()`, are not swallowed.

**Behavior:**
- Uses HTML parsing by default; `method="xml"` uses XML parsing with entity resolution disabled. In XML output, remaining processed style text that is serialized from CDATA appears in the form `/*<![CDATA[*/.../*]]>*/`.
- Unless `disable_leftover_css=True`, a `<head>` element is ensured so leftover CSS from pseudoselectors, media rules, external styles, or `css_text` can be emitted. With `disable_leftover_css=True`, leftover CSS is dropped and no head is created solely for it.
- Stylesheet discovery includes all `<style>` elements and, only when `allow_network=True`, `<link rel~=stylesheet>` elements. Explicit `external_styles` are also processed only when `allow_network=True`. Raw `css_text` is still processed independently.
- Stylesheet elements with a `media` attribute are processed only when the value is exactly `"all"` or `"screen"`; other media values are left untouched.
- `data-premailer="ignore"` on either `<style>` or stylesheet `<link>` removes that attribute and skips processing the element; ignored style text is otherwise preserved, including any `!important`. Any other nonempty `data-premailer` value emits `warnings.warn("Unrecognized data-premailer attribute ('...')")` with the actual value in place of `...`, then processes the stylesheet normally.
- Parsed rules are sorted by importance, selector specificity, ruleset order, and rule order before application. `!important` declarations are split from normal declarations so they apply with higher precedence. Existing inline style declarations are merged last for normal declarations and therefore remain authoritative over stylesheet-derived styles.
- Matching rules set or update each element’s `style` attribute. If `remove_classes=True`, class attributes are removed after selector matching. The workflow also derives legacy email attributes such as `align`, `valign`, `bgcolor`, `width`, and `height` from final inline styles where applicable, and floated images can receive `align` when `align_floating_images=True`.
- If `base_url` is set and link rewriting is enabled, `href` and `src` attributes are joined to `base_url`, with the documented preservation controls for internal anchors, `cid:` attachments, and telephone links.

### Component: Rule extraction methods on `Premailer`

#### Method: `premailer.premailer.Premailer._parse_style_rules`

**Signature:**
```python
def _parse_style_rules(self, css_body, ruleset_index): ...
```

Returns `(rules, leftover)`. `rules` is a list of `(specificity, selector, bulk)` tuples where `bulk` is a semicolon-delimited declaration string with no trailing semicolon. `leftover` is heterogeneous: selector leftovers are `(selector, bulk)` tuples, while media-rule leftovers are cssutils media rule objects.

Empty CSS returns `([], [])`. CSS is parsed with validation controlled by `not self.disable_validation`. Only style rules become inlineable rules; media rules are preserved in `leftover`; other rule types are ignored for inlining. Comma-separated selectors are split into separate entries. Selectors containing `*` are skipped unless `include_star_selectors=True`, and selectors starting with `:` are skipped. With `exclude_pseudoclasses=True`, pseudo selectors such as `a:hover` are moved to `leftover`, except filter selectors `:last-child`, `:first-child`, and `:nth-child`, which are used for DOM matching.

Specificity is a sortable tuple shaped as `(is_important, id_count, class_count, element_count, ruleset_index, rule_index)`. `strip_important=True` omits ` !important` from emitted `bulk`; when `strip_important=False`, important declarations include ` !important` in `bulk`.

#### Method: `premailer.premailer.Premailer._load_external_url`

**Signature:**
```python
def _load_external_url(self, url): ...
```

Fetches a remote stylesheet through `self.session.get(url, verify=not self.allow_insecure_ssl)`, calls `response.raise_for_status()`, and returns `response.text`. With the default SSL setting the call uses `verify=True`; with `allow_insecure_ssl=True` it uses `verify=False`. A caller-supplied `session` must provide a compatible `.get()` method. HTTP failures propagate from `raise_for_status()`.

#### Static method: `premailer.premailer.Premailer.six_color`

**Signature:**
```python
@staticmethod
def six_color(color_value): ...
```

Expands short hex colors matching `#rgb` to `#rrggbb`, e.g. `Premailer.six_color("#cde") == "#ccddee"`. Inputs that do not match the three-digit hex pattern are returned unchanged. This helper is used when `premailer.premailer.Premailer.transform` derives `bgcolor` attributes from CSS background colors.

## CSS rule parsing and precedence handling

This ability covers how `premailer` parses stylesheet text into inlineable declarations, ranks matching rules by CSS-like precedence, handles pseudo selectors and wildcard selectors, and serializes non-inlineable leftovers for preservation.

### Component: Rule extraction and precedence in `Premailer`

**Import Path**: primary `from premailer.premailer import Premailer`; public package export also supports `from premailer import Premailer`.

#### Class: `premailer.premailer.Premailer`

**Signature:**
```python
class Premailer:
    def __init__(
        self,
        html=None,
        base_url=None,
        disable_link_rewrites=False,
        preserve_internal_links=False,
        preserve_inline_attachments=True,
        preserve_handlebar_syntax=False,
        exclude_pseudoclasses=True,
        keep_style_tags=False,
        include_star_selectors=False,
        remove_classes=False,
        capitalize_float_margin=False,
        strip_important=True,
        external_styles=None,
        css_text=None,
        method="html",
        base_path=None,
        disable_basic_attributes=None,
        disable_validation=False,
        cache_css_parsing=True,
        cssutils_logging_handler=None,
        cssutils_logging_level=None,
        disable_leftover_css=False,
        align_floating_images=True,
        remove_unset_properties=True,
        allow_network=True,
        allow_insecure_ssl=False,
        allow_loading_external_files=False,
        session=None,
    ): ...
```

**Parsing-related options:**
- `disable_validation=False` means stylesheet parsing and rule-body parsing use cssutils validation by default; `True` passes `validate=False` for these parsed CSS sources.
- `cache_css_parsing=True` permits the stylesheet parse operation to use the repository's shared cached parsing path; `False` parses the stylesheet directly.
- `exclude_pseudoclasses=True` keeps most selectors containing `:` out of inline application and preserves them as leftover CSS.
- `include_star_selectors=False` skips selectors containing `*`; when `True`, wildcard selectors such as `p *` are allowed to match.
- `strip_important=True` removes important priority text from declarations emitted for inline merging; `False` preserves ` !important` on important declarations that become inline styles.
- `cssutils_logging_handler`, when supplied, is added to the global `cssutils.log`; `cssutils_logging_level`, when supplied, sets that global logger level. The constructor does not automatically remove or restore these logging settings.

#### Internal-tested behavior: `Premailer._parse_style_rules`

**Signature:**
```python
def _parse_style_rules(self, css_body, ruleset_index): ...
```

**Returns:** `(rules, leftover)`.
- `rules` is a list of `(specificity, selector, bulk)` tuples ready for selector matching.
- `leftover` contains `(selector, bulk)` tuples for excluded pseudo selectors and cssutils media-rule objects for `@media` rules. Other non-style, non-media rules are ignored for inlining.

**Rule and declaration contract:**
- Empty `css_body` returns `([], [])`.
- Only CSS style rules produce inlineable entries. `@media` rules are never inlined and are preserved as leftovers.
- Declaration `bulk` strings are semicolon-delimited and have no trailing semicolon, e.g. `color:red` or `font-size:12px;font-weight:bold`.
- A style rule is split into normal declarations and important declarations. Either group is omitted if empty, so one CSS rule can produce zero, one, or two entries per selector.
- Each formatted property is `name:value`. For important properties, the formatted text is still `name:value` when `self.strip_important` is true, and is `name:value !important` when `self.strip_important` is false.
- Comma-separated selectors are processed independently. An unsupported selector in a comma list is skipped or preserved on its own and does not discard the other selectors in that same CSS rule.

**Selector filtering:**
- Selectors starting with `:` are skipped because there is no concrete base selector to match.
- Selectors containing `*` are skipped unless `include_star_selectors=True`.
- With `exclude_pseudoclasses=True`, selectors containing `:` are moved to `leftover` unless the pseudo suffix is one of the filter-style pseudo selectors `:last-child`, `:first-child`, or the literal `:nth-child` suffix. Excluded leftovers are stored as `(selector, bulk_all)` using both normal and important declarations.
- With `exclude_pseudoclasses=False`, pseudo selectors remain in `rules` for later matching and may be emitted into the merged inline `style` attribute as pseudo-style fragments.

**Specificity and order contract:**
Rules are ordered by a sortable specificity tuple equivalent to:
```python
(important_flag, id_count, class_count, element_count, ruleset_index, source_entry_order)
```
Lower tuples are applied earlier; later-applied declarations override earlier declarations during merge. Important declarations therefore outrank non-important declarations, IDs outrank classes/elements, classes outrank multiple element selectors, and later stylesheet sources or later emitted entries of equal specificity win. Source order is preserved across emitted entries, including selectors split from a comma list and normal/important declaration groups from one CSS rule.

### Component: Applying parsed rules during transformation

#### Method: `Premailer.transform`

**Signature:**
```python
def transform(self, html=None, pretty_print=True, **kwargs): ...
```

During transformation, parsed rule entries from style tags, linked stylesheets, `external_styles`, and `css_text` are ordered by the specificity contract above, matched against the document, converted to declaration pairs, and accumulated per element. Existing inline `style` attributes are merged after all stylesheet-derived rules, so existing inline declarations remain authoritative for the normal style bucket.

For selectors containing `:`, application splits at the first colon. For ordinary pseudo selectors such as `:hover`, `:visited`, or `::first-letter`, the base selector before the colon is used to find matching elements and the pseudo suffix is stored as a pseudo bucket in the merged style output. Filter selectors (`:last-child`, `:first-child`, and any suffix starting with `:nth-child`) keep the full selector for DOM matching but merge into the normal bucket (`""`) rather than emitting a pseudo fragment.

### Component: Leftover CSS serialization

Leftover CSS is serialized only when the surrounding transformation path chooses to preserve leftovers. Tuple leftovers become lines of the form `selector {declarations}`, with each declaration forced to include `!important` unless it already has that priority. Media-rule leftovers are serialized back as CSS after nested style-rule declarations are forced to `!important`; comments and unknown nested rules inside the media rule are skipped during that priority rewrite. Multiple leftover entries are joined with newline characters. When a processed in-document style/link element goes through the `strip_important` cleanup path, `!important` text is removed from that rewritten style text; ignored style/link content is not processed by this parsing path.

### Component: Declaration pair parsing for merge input

**Import Path**: primary `from premailer.merge_style import csstext_to_pairs`; compatibility import also works as `from premailer.premailer import csstext_to_pairs`.

#### Function: `premailer.merge_style.csstext_to_pairs`

**Signature:**
```python
def csstext_to_pairs(csstext, validate=True): ...
```

**Parameters:**
- `csstext`: CSS declaration-list text.
- `validate` (`bool`, default `True`): forwarded to cssutils declaration parsing.

**Returns:** a list of `(property_name, value)` tuples sorted by property name. Values preserve important priority by appending `" !important"`, for example `("display", "none !important")`. The parser is protected by an internal re-entrant lock so concurrent calls do not expose cssutils thread-safety issues.

### Component: Merging ordered declarations into inline style text

**Import Path**: primary `from premailer.merge_style import merge_styles`; compatibility import also works as `from premailer.premailer import merge_styles`.

#### Function: `premailer.merge_style.merge_styles`

**Signature:**
```python
def merge_styles(inline_style, new_styles, classes, remove_unset_properties=False): ...
```

**Parameters:**
- `inline_style` (`str`): existing style attribute text for the element.
- `new_styles`: list of declaration-pair lists, in application order.
- `classes`: positional list matching `new_styles`; each value is `""` for normal declarations or a pseudo fragment such as `":hover"`.
- `remove_unset_properties` (`bool`, default `False`): removes final declarations whose value is exactly `unset` case-insensitively.

**Returns:** merged inline style text.

**Behavior:**
- Declarations are grouped into one bucket per pseudo fragment plus the normal `""` bucket. Later declarations override earlier ones within the same bucket.
- `inline_style`, if non-empty, is reparsed with `csstext_to_pairs(inline_style)` using that function's default validation setting and merged last into the normal bucket only.
- Invalid existing inline-style strings are tolerated and do not raise in this merge path.
- Property pairs inside a bucket are rendered as `name:value` and joined with `"; "`.
- If there are no pseudo buckets in the final output, the result is a normal declaration list such as `"color:red; font-size:12px"`.
- If pseudo buckets exist and normal declarations also exist, the normal declarations are wrapped first, followed by pseudo blocks separated by spaces: `"{color:red; font-size:12px} :hover{color:purple}"`.
- If only pseudo declarations exist, the result is one or more pseudo blocks such as `":hover{color:purple}"`, separated by spaces when more than one pseudo bucket is emitted.
- Pseudo declarations with the same fragment are merged into a single emitted block; duplicate pseudo blocks are not emitted separately.

## Style merging and inline preservation

This ability combines matched stylesheet declarations with an element’s existing inline `style` value. Stylesheet-derived declarations are merged in the order supplied by the inlining pipeline, existing inline declarations are applied last for the normal declaration block, pseudo-class fragments are kept in separate output buckets, and optional cleanup can drop declarations whose final value is `unset`.

### Component: CSS declaration parsing for merge input

#### Function: `premailer.merge_style.csstext_to_pairs`

**Import Path**: canonical tested re-export: `from premailer.premailer import csstext_to_pairs`; direct module import also supported: `from premailer.merge_style import csstext_to_pairs`.

**Signature:**
```python
def csstext_to_pairs(csstext: str, validate: bool = True) -> list[tuple[str, str]]: ...
```

**Parameters:**
- `csstext`: CSS declaration-list text, such as the body of a rule or an inline `style` attribute.
- `validate` (`bool`, default `True`): forwarded to the CSS parser’s declaration parsing.

**Returns:**
- A plain Python `list` of `(property_name, value)` tuples.
- The list is sorted by property name, not by original declaration order.
- Property names are stripped. Values are normalized from the parser’s CSS text; if a declaration has `!important` priority, the value string includes a trailing `" !important"`, for example `("color", "red !important")`.

**Raises and tolerance:**
- The function defines no premailer-specific exception type. Malformed declaration text is delegated to the CSS parser; parser diagnostics may be logged, and pseudo-fragment-like inline text that contains no valid declaration list is tolerated by returning no normal declaration pairs rather than raising.
- Repeated concurrent calls to `csstext_to_pairs()` or to merge paths that invoke it should not fail because of CSS parser concurrency races.

### Component: Merging stylesheet declarations with inline styles

#### Function: `premailer.merge_style.merge_styles`

**Import Path**: canonical tested re-export: `from premailer.premailer import merge_styles`; direct module import also supported: `from premailer.merge_style import merge_styles`.

**Signature:**
```python
def merge_styles(
    inline_style: str,
    new_styles: list[list[tuple[str, str]]],
    classes: list[str],
    remove_unset_properties: bool = False,
) -> str: ...
```

**Parameters:**
- `inline_style`: existing inline declaration text for the element. When non-empty, it is parsed with `premailer.merge_style.csstext_to_pairs` and applied last to the normal (`""`) bucket.
- `new_styles`: ordered list of parsed declaration lists, usually produced by `csstext_to_pairs()`.
- `classes`: positional parallel list for `new_styles`. Each entry is an output bucket suffix, not an HTML class name: use `""` for normal declarations and strings such as `":hover"`, `":visited"`, or `"::first-letter"` for pseudo fragments. The function assumes `classes[i]` exists for every `new_styles[i]`; it does not perform custom shape validation.
- `remove_unset_properties` (`bool`, default `False`): when enabled, after all merging for each bucket, declarations whose final value lowercased is exactly `"unset"` are omitted from that bucket.

**Returns:**
- A `str` containing the final style text. Returns `""` when no declarations survive.

**Precedence and ordering:**
- `new_styles` are applied in list order; later lists overwrite earlier values for the same property within the same bucket.
- Within each parsed declaration list, property order is the sorted order returned by `csstext_to_pairs()`.
- Overwriting an existing property updates its value without moving that property’s position in the emitted bucket.
- `inline_style` is parsed and merged after all `new_styles`, but only into the normal bucket. This makes existing inline declarations authoritative over stylesheet-derived normal declarations.

**Output formatting:**
- A declaration bucket is rendered as `name:value` segments joined by `"; "`. There is no required trailing semicolon at the end of the full returned string.
- With only normal declarations, the return is the normal bucket directly, e.g. `font-size:1px; font-weight:bold; color:red`.
- Pseudo buckets are rendered as `suffix{...}`, for example `:hover{font-size:2px; font-weight:bold}`.
- If any pseudo bucket is present and the normal bucket is non-empty, the normal bucket is wrapped in braces and emitted first, then pseudo fragments are joined with single spaces, e.g. `{color:red; font-size:1px} :hover{font-size:2px; font-weight:bold}`.
- If pseudo buckets are present but the normal bucket is empty, only the pseudo fragments are returned, e.g. `:hover{color:red}`.
- Malformed `inline_style` text in the pseudo-fragment combined format, such as `{color:pink} :hover{color:purple} :active{color:red}`, is tolerated and does not raise through `merge_styles()`.

### Component: Interaction with the transformer

`Premailer.transform()` imports these helpers at module scope, making the `premailer.premailer` import forms available. During transformation, matched CSS rules are collected as ordered parsed declaration payloads plus their corresponding bucket suffixes, then `merge_styles()` is called once for each matched element together with that element’s existing inline `style`. If `merge_styles()` returns a non-empty string, that value becomes the element’s final `style`; an empty result causes no new style value to be written, which is how `remove_unset_properties=True` can leave elements without generated inline CSS when all matched declarations resolve to `unset`.

## Stylesheet source ingestion

This ability controls where stylesheet text comes from before inlining: in-document `<style>` elements, stylesheet `<link>` elements, caller-supplied external stylesheet names/URLs, and raw `css_text`. Ingestion order is part of the cascade contract because each source receives an increasing ruleset index used by CSS precedence handling.

### Component: Public entry points and ingestion options

**Import Path**: `from premailer import Premailer, transform`
**Also supported**: `from premailer.premailer import Premailer, transform`

#### Class: `premailer.premailer.Premailer`

```python
class Premailer:
    def __init__(
        self,
        html=None,
        base_url=None,
        disable_link_rewrites=False,
        preserve_internal_links=False,
        preserve_inline_attachments=True,
        preserve_handlebar_syntax=False,
        exclude_pseudoclasses=True,
        keep_style_tags=False,
        include_star_selectors=False,
        remove_classes=False,
        capitalize_float_margin=False,
        strip_important=True,
        external_styles=None,
        css_text=None,
        method="html",
        base_path=None,
        disable_basic_attributes=None,
        disable_validation=False,
        cache_css_parsing=True,
        cssutils_logging_handler=None,
        cssutils_logging_level=None,
        disable_leftover_css=False,
        align_floating_images=True,
        remove_unset_properties=True,
        allow_network=True,
        allow_insecure_ssl=False,
        allow_loading_external_files=False,
        session=None,
    ): ...
```

Ingestion-relevant constructor behavior:

- `external_styles`: an optional stylesheet source or iterable of sources. A single string is normalized to a one-item list.
- `css_text`: optional raw stylesheet text or iterable of stylesheet texts. A single string is normalized to a one-item list.
- `keep_style_tags=False`: processed sources normally keep only non-inlineable leftover CSS; when true, preserved/re-emitted style elements contain the original source CSS.
- `disable_leftover_css=False`: when false, a `<head>` is made available so non-inlineable CSS can be emitted; when true, leftover CSS from all processed sources is dropped.
- `allow_network=True`: gates discovery of `<link rel~=stylesheet>` elements and processing of the `external_styles` loop. It does not disable `css_text`, and it is not a general guard around direct internal calls to external-loading helpers.
- `allow_loading_external_files=False`: blocks non-HTTP(S) stylesheet file loading unless enabled.
- `base_path`: base directory for relative local stylesheet files.
- `session`: defaults to the imported `requests` module when `None`; otherwise the supplied object is used for HTTP stylesheet fetches.

#### Method: `Premailer.transform`

```python
def transform(self, html=None, pretty_print=True, **kwargs): ...
```

`transform()` ingests stylesheet sources in this exact precedence order:

1. `<style>` elements and, when `allow_network=True`, `<link rel~=stylesheet>` elements, in document order.
2. `external_styles`, in list order, only when both `external_styles` and `allow_network` are truthy.
3. `css_text`, in list order, regardless of `allow_network`.

Each processed source increments the ruleset index used by rule sorting, so later sources in this sequence override earlier sources when selector specificity and importance are otherwise equal.

### Component: In-document stylesheet node handling

For DOM-discovered stylesheet nodes, `transform()` first applies element-level filtering:

- A stylesheet element with no `media` attribute is eligible for processing.
- A stylesheet element with `media="all"` or `media="screen"` is eligible for processing.
- Any other `media` value, such as `only screen and (max-width: 480px)`, causes that element to be skipped untouched. This skip happens before `data-premailer` handling.
- CSS `@media` rules inside an otherwise processed stylesheet are different from an element `media` attribute: they are parsed as non-inlineable leftover CSS and can be preserved in a generated or reused `<style>` element.

`Premailer.attribute_name` is the literal string `"data-premailer"`. For eligible stylesheet nodes:

- `data-premailer="ignore"` removes only that attribute and leaves the original `<style>` or `<link>` node, its CSS, and any `!important` markers otherwise unchanged.
- Any other truthy `data-premailer` value emits `warnings.warn("Unrecognized data-premailer attribute ('VALUE')")` with the actual value substituted, and the stylesheet is processed normally.

Observable DOM mutation for processed nodes:

- A processed inline `<style>` element uses its own text as CSS input. If there is leftover CSS or `keep_style_tags=True`, the same `<style>` element remains in place and its text becomes either the original CSS (`keep_style_tags=True`) or serialized leftover CSS. If there is no leftover CSS and `keep_style_tags=False`, the `<style>` element is removed.
- A processed `<link rel="stylesheet">` loads CSS from its `href`. If there is leftover CSS or `keep_style_tags=True`, a new `<style type="text/css">` is inserted immediately before the link, and the original link is removed. If no CSS needs preserving, the link is simply removed.
- For processed in-document `<style>` and `<link>` sources, `strip_important=True` removes `!important` markers from the preserved or re-emitted style text. Ignored or media-skipped nodes are not rewritten and therefore are not subject to that cleanup.

### Component: Caller-supplied `external_styles` and `css_text`

`external_styles` entries are loaded as stylesheet text, then parsed and appended to the shared rule list. `css_text` entries are used directly as stylesheet text. For both kinds of caller-supplied sources:

- Inlineable rules participate in the same sorted cascade as DOM-discovered rules.
- If a `<head>` is available and the source has leftover CSS, or `keep_style_tags=True`, a new `<style type="text/css">` is appended to `<head>`.
- With `keep_style_tags=True`, the appended style contains the original stylesheet text. Otherwise it contains serialized leftover CSS such as excluded pseudo selectors or `@media` blocks.
- The additional `strip_important` cleanup applied to processed in-document stylesheet nodes is not applied to these appended `external_styles` / `css_text` style elements. Leftover serialization may therefore contain `!important` even when the constructor default `strip_important=True` is used.
- When input markup lacks an explicit `<html>` or `<head>`, normal HTML parsing plus leftover preservation can still produce an output document with a generated `<head>` containing the appended leftover style blocks. With `disable_leftover_css=True`, those leftover style blocks are omitted.

### Component: Parsing and leftover CSS shape

A stylesheet source is split into inlineable rules and leftover CSS by the same rule parser used by the broader inlining pipeline.

```python
def _parse_style_rules(self, css_body, ruleset_index): ...
```

It returns `(rules, leftover)`. `rules` is a list of `(specificity, selector, declarations)` tuples. `leftover` is heterogeneous: selector leftovers are `(selector, declarations)` tuples, while CSS `@media` blocks are retained as cssutils media-rule objects for later serialization.

Important ingestion-facing behavior:

- Empty CSS returns no rules and no leftovers.
- CSS `@media` rules are never inlined directly; they are leftover CSS.
- Non-style, non-media CSS rules such as `@font-face` do not become inline rules.
- With `exclude_pseudoclasses=True`, pseudo selectors such as `a:hover` are preserved as leftover CSS, except filter selectors such as `:first-child`, `:last-child`, and `:nth-child` that are usable for element matching.
- Selectors containing `*` are ignored unless `include_star_selectors=True`.

Leftover serialization emits selector leftovers as `selector {declarations}` with declarations made important, and emits media-rule leftovers as CSS media blocks with contained declarations made important. This is why preserved leftover pseudo rules and media queries remain strong enough to affect mail clients after inlining.

### Component: External source resolution and HTTP loading

External stylesheet loading supports HTTP(S), protocol-relative URLs, and local files subject to the safety options above.

#### Method: `Premailer._load_external_url`

```python
def _load_external_url(self, url): ...
```

**Returns:** `response.text` from the configured HTTP session.

**Raises:** any exception raised by `response.raise_for_status()`, including `requests.exceptions.HTTPError` for failing HTTP responses.

**Behavior:** calls `self.session.get(url, verify=not self.allow_insecure_ssl)`, then calls `raise_for_status()` before returning text. With default constructor options this uses `requests.get(..., verify=True)`; with `allow_insecure_ssl=True` it uses `verify=False`; with a custom `session`, the custom object receives the same call shape.

Supporting external-resolution behavior used by ingestion:

- Protocol-relative stylesheet URLs beginning with `//` are resolved to `https:` when `base_url` contains `https://`; otherwise they are resolved to `http:`.
- Absolute `http://` and `https://` sources are fetched through `_load_external_url()`.
- Non-HTTP(S) sources require `allow_loading_external_files=True`; otherwise loading raises `ExternalFileLoadingError` with the exact message `Unable to load external file {!r} because it's explicitly not allowed` formatted with the original source string.
- Relative local file paths resolve against `os.path.abspath(base_path or os.curdir)`. Existing local files are read as UTF-8 text.
- If a local file is missing and `base_url` is set, the original source is joined to `base_url` and retried as an external URL. If no fallback is available, `ExternalNotFoundError` is raised with the resolved local path.

### Component: Convenience wrapper

#### Function: `premailer.premailer.transform`

```python
def transform(html, pretty_print=False, **kwargs): ...
```

The convenience function constructs `Premailer(**kwargs)` and calls `.transform(html, pretty_print=pretty_print)`. All stylesheet ingestion options, including `external_styles`, `css_text`, `keep_style_tags`, `disable_leftover_css`, `allow_network`, `base_path`, `allow_loading_external_files`, `allow_insecure_ssl`, and `session`, pass through unchanged.

## External stylesheet loading controls

This ability controls how `premailer` loads stylesheet text from linked stylesheets and explicit external stylesheet inputs, while enforcing separate policies for network access, local file reads, SSL verification, base-path resolution, and custom HTTP sessions.

### Component: Public surface and loading-related constructor options

**Import Path**: `from premailer import Premailer` (package convenience export); `from premailer.premailer import Premailer` and `premailer.premailer.Premailer` are also supported module-level access forms.

#### Class: `premailer.premailer.Premailer`

**Signature:**
```python
class Premailer:
    def __init__(
        self,
        html=None,
        base_url=None,
        disable_link_rewrites=False,
        preserve_internal_links=False,
        preserve_inline_attachments=True,
        preserve_handlebar_syntax=False,
        exclude_pseudoclasses=True,
        keep_style_tags=False,
        include_star_selectors=False,
        remove_classes=False,
        capitalize_float_margin=False,
        strip_important=True,
        external_styles=None,
        css_text=None,
        method="html",
        base_path=None,
        disable_basic_attributes=None,
        disable_validation=False,
        cache_css_parsing=True,
        cssutils_logging_handler=None,
        cssutils_logging_level=None,
        disable_leftover_css=False,
        align_floating_images=True,
        remove_unset_properties=True,
        allow_network=True,
        allow_insecure_ssl=False,
        allow_loading_external_files=False,
        session=None,
    ): ...
```

**Loading-related parameters:**
- `external_styles`: optional stylesheet path/URL or iterable of paths/URLs. A single `str` is normalized to a one-item list. These sources are loaded after stylesheets discovered in the document.
- `base_path`: filesystem base directory for relative local stylesheet paths; if omitted, the current directory is used.
- `base_url`: used as a fallback URL base for non-HTTP(S) stylesheet references that cannot be found as local files, and also affects protocol-relative URL schemes.
- `allow_network=True`: when false, linked stylesheets are not discovered or loaded and `external_styles` are skipped. Inline `<style>` elements are still processed, and skipped `<link rel="stylesheet">` elements remain in the output unchanged.
- `allow_insecure_ssl=False`: controls HTTPS verification for remote stylesheet requests. The effective request keyword is `verify=not self.allow_insecure_ssl`.
- `allow_loading_external_files=False`: required before any non-HTTP(S) stylesheet value may be treated as a local file path.
- `session`: optional HTTP client. It must provide `.get(url, verify=...)`; the returned response object must provide `.raise_for_status()` and `.text`.

#### Method: `Premailer.transform`

**Signature:**
```python
def transform(self, html=None, pretty_print=True, **kwargs): ...
```

**Transform-time discovery rules:**
- Stylesheet element discovery always includes `<style>` tags. It includes `<link rel~=stylesheet>` only when `allow_network` is true.
- A discovered `<style>` or stylesheet `<link>` with a `media` attribute is ignored for processing/loading unless the value is exactly `"all"` or `"screen"`; ignored elements remain in the document.
- `data-premailer="ignore"` on a stylesheet link prevents loading that link, removes the `data-premailer` attribute, and leaves the link itself in the output. Other `data-premailer` values emit `warnings.warn("Unrecognized data-premailer attribute ('...')")` and the stylesheet is processed normally.
- `external_styles` are processed only when both `self.external_styles` and `self.allow_network` are truthy.

**Convenience function:** `from premailer import transform` and `from premailer.premailer import transform` construct `Premailer(**kwargs)` and call `.transform(html, pretty_print=pretty_print)`, so the same loading controls can be supplied as keyword arguments.

### Component: Remote stylesheet fetch contract

#### Method: `Premailer._load_external_url`

**Signature:**
```python
def _load_external_url(self, url): ...
```

**Behavior:**
Fetches a remote stylesheet using the configured session, calls `response.raise_for_status()`, then returns `response.text`.

**Returns:** `str`, the response text.

**Raises:** any exception raised by `response.raise_for_status()`, including `requests.exceptions.HTTPError` for unsuccessful HTTP responses.

**SSL/session contract:**
- With default settings, the session is called as `.get(url, verify=True)`.
- With `allow_insecure_ssl=True`, the session is called as `.get(url, verify=False)`.
- A caller-supplied session follows the same minimal interface; it does not need to be a `requests.Session` instance.

### Component: Local path, URL, and fallback resolution

#### Method: `Premailer._load_external`

**Signature:**
```python
def _load_external(self, url): ...
```

**Behavior:**
Loads stylesheet text from an HTTP(S) URL, a protocol-relative URL, or a local file path.

**Resolution order:**
1. If `url` starts with `//`, it is rewritten before any other handling: use `https:` only when `base_url` is set and contains the substring `"https://"`; otherwise use `http:`. This default to `http:` applies even when `base_url` is absent.
2. If the resulting value starts with `http://` or `https://`, it is fetched through `_load_external_url()`.
3. Otherwise, the value is considered a local file path. If `allow_loading_external_files` is false, raise `ExternalFileLoadingError` with the exact message `Unable to load external file {!r} because it's explicitly not allowed`, formatted with the original path/URL using `repr` formatting.
4. When local file loading is allowed, relative paths are resolved against `os.path.abspath(self.base_path or os.curdir)`; absolute paths are used as-is. Existing files are read as UTF-8 text.
5. If the resolved local file does not exist and `base_url` is set, retry by loading `urljoin(self.base_url, url)`. This fallback happens after the local existence check, including for root-relative values such as `/style.css`.
6. If there is no fallback, raise `ExternalNotFoundError` with the resolved absolute local file path as the exception value.

**Returns:** `str`, the loaded CSS text.

### Component: Error types for external loading

**Import Path**: `from premailer.premailer import ExternalNotFoundError, ExternalFileLoadingError`

#### Exception: `ExternalNotFoundError`

Subclass of `ValueError`. Raised when a non-HTTP(S) stylesheet source cannot be found as a local file and cannot be resolved through a `base_url` fallback. Its argument is the resolved local file path that was not found.

#### Exception: `ExternalFileLoadingError`

Subclass of `Exception`. Raised when a non-HTTP(S) stylesheet source would require local file access but `allow_loading_external_files` is false. The message must be exactly:

```text
Unable to load external file {!r} because it's explicitly not allowed
```

with the blocked source inserted through `repr` formatting.

### Component: CLI exposure

**Import Path**: `python -m premailer` via `premailer.__main__.main`

The command-line interface exposes these external-loading controls and forwards them into `Premailer(...)`:
- `--base-path` → `base_path`
- `--external-style` → `external_styles` (`action="append"`, so it may be repeated)
- `--allow-insecure-ssl` → `allow_insecure_ssl=True`
- `--allow-loading-external-files` → `allow_loading_external_files=True`

The CLI does not expose an `allow_network` switch and does not accept a custom `session`; those controls are Python API only. CLI errors from external loading are not swallowed by `main(args)`.

## URL rewriting for document assets

When a base URL is configured, `premailer` can normalize document asset and link references by rewriting relative `href` and `src` attribute values to absolute URLs during transformation. The same behavior is available through the package-level Python API, the implementation module API, and the command-line entry point.

### Component: Public entry points for rewriting

**Import Path (canonical public API):** `from premailer import Premailer, transform`
**Import Path (implementation module API):** `from premailer.premailer import Premailer, transform`

#### Class: `Premailer`

**Signature (rewrite-related constructor options):**
```python
class Premailer:
    def __init__(
        self,
        html=None,
        base_url=None,
        disable_link_rewrites=False,
        preserve_internal_links=False,
        preserve_inline_attachments=True,
        ...,
    )
```

**Parameters:**
- `base_url`: optional base URL used to resolve document `href` and `src` values. Rewriting is active only when this value is truthy and link rewrites are not disabled.
- `disable_link_rewrites` (`bool`, default `False`): when true, the document URL rewrite pass is skipped entirely, even if `base_url` is set.
- `preserve_internal_links` (`bool`, default `False`): when true, `href` values beginning with `#` are left unchanged.
- `preserve_inline_attachments` (`bool`, default `True`): when true, `src` values beginning with `cid:` are left unchanged.

#### Method: `Premailer.transform`

**Signature:**
```python
def transform(self, html=None, pretty_print=True, **kwargs)
```

**Returns:**
- `str` serialized output when the input is markup text.
- The modified lxml tree/root object when the input object already has `getroottree`.

**Raises:**
- `TypeError("Can't pass html argument twice")` if HTML was supplied both to the constructor and to `transform()`.
- `TypeError("must pass html as first argument")` if neither location supplied HTML.
- `ValueError("Base URL must have a scheme")` from `transform()` only when `base_url` is truthy, `disable_link_rewrites` is false, and the configured base URL has no URL scheme.

**Rewrite behavior:**
- The rewrite pass scans the parsed document tree for every `href` and every `src` attribute, regardless of element tag name.
- Each eligible value is replaced with the result equivalent to `urllib.parse.urljoin(base_url, original_value)`.
- No document `href`/`src` rewriting occurs when `base_url` is falsey or `disable_link_rewrites=True`; in that case an invalid scheme-less `base_url` is not validated by this pass.
- Preservation exceptions:
  - `href="#..."` remains unchanged when `preserve_internal_links=True`; with the default `False`, named anchors are resolved against `base_url`.
  - `src="cid:..."` remains unchanged when `preserve_inline_attachments=True`.
  - `href="tel:..."` is always left unchanged.
  - Absolute URI schemes such as `mailto:` remain unchanged as URL-resolution results.
- Representative outcomes with `base_url="http://kungfupeople.com/base/"`:
  - `href="/home"` becomes `http://kungfupeople.com/home`.
  - `href="subpage"` becomes `http://kungfupeople.com/base/subpage`.
  - `src="/images/foo.jpg"` becomes `http://kungfupeople.com/images/foo.jpg`.
  - Already absolute URLs such as `http://www.peterbe.com` remain unchanged.
  - Protocol-relative URLs such as `//example.com` inherit the base scheme, e.g. `https://example.com` for an HTTPS base and `http://example.com` for an HTTP base.

### Component: Convenience function

**Import Path (canonical public API):** `from premailer import transform`
**Import Path (implementation module API):** `from premailer.premailer import transform`

#### Function: `transform`

**Signature:**
```python
def transform(html, pretty_print=False, **kwargs)
```

**Description:**
Constructs `Premailer(**kwargs)` and returns `Premailer.transform(html, pretty_print=pretty_print)`. URL-rewrite options are passed through unchanged in `**kwargs`, including `base_url`, `disable_link_rewrites`, `preserve_internal_links`, and `preserve_inline_attachments`.

**Returns:**
- The transformed document as a serialized string for normal string input.

### Component: CLI exposure

**Import Path:** `from premailer.__main__ import main`
**Command entry point:** `python -m premailer`

#### Function: `premailer.__main__.main`

**Signature:**
```python
def main(args)
```

**Description:**
Parses command-line arguments, reads input HTML, constructs `Premailer`, writes transformed output, and returns `0` on success.

**Rewrite-related CLI contract:**
- `--base-url BASE_URL` is parsed into `options.base_url` and passed as `base_url=options.base_url`.
- `--remove-internal-links PRESERVE_INTERNAL_LINKS` is defined as an argparse option with `dest="preserve_internal_links"`, `default=True`, and no boolean `action`. Therefore:
  - omitting the option passes the boolean `True` as `preserve_internal_links`, so CLI transformations preserve `href="#..."` anchors by default;
  - providing the option requires a following value, and that parsed value is passed unchanged as `preserve_internal_links`.
- The CLI does not expose flags for `disable_link_rewrites` or `preserve_inline_attachments`; those controls are available through the Python API.
- After parsing, `main(args)` constructs `Premailer(..., base_url=options.base_url, preserve_internal_links=options.preserve_internal_links, ...)`, so URL rewriting follows the same `Premailer.transform()` contract described above.

## Email-client compatibility attributes

This ability adds legacy HTML attributes during `Premailer.transform()` as fallbacks for email clients with limited CSS support. The attributes are derived from the final merged inline style for elements that participate in CSS rule application, and separate compatibility passes can capitalize Outlook-sensitive CSS property names and add `align` to floated images.

### Component: Compatibility behavior in `Premailer.transform()`

`Premailer` exposes three options that control this ability:

- `disable_basic_attributes=None`: normalized to an empty list by the constructor. Names in this list disable generation of those fallback HTML attributes; they do not remove CSS declarations and do not generally preserve or modify preexisting attributes.
- `capitalize_float_margin=False`: when true, style attributes are rewritten with `premailer.premailer.capitalize_float_margin` after CSS has been merged and after basic fallback attributes have been generated.
- `align_floating_images=True`: when true, images with inline `float:left` or `float:right` receive matching HTML `align` attributes.

The relevant ordering inside transformation is:

1. CSS rules are matched and merged with each element’s existing inline style to form the final `style` value.
2. Basic HTML attributes are generated from that final style for each element that was part of the CSS rule application loop. This is not a blanket scan over every preexisting `style` attribute in the document.
3. In the normal transform flow, generated basic attributes use overwrite semantics: for processed elements, generated `align`, `valign`, `bgcolor`, `width`, or `height` may replace existing attributes of the same name, unless that attribute name is present in `disable_basic_attributes`.
4. If `remove_classes=True`, class attributes are removed after style application and basic-attribute generation.
5. If `capitalize_float_margin=True`, every current `style` attribute in the DOM is rewritten by `premailer.premailer.capitalize_float_margin`.
6. If `align_floating_images=True`, each `<img>` with a style attribute is checked for an inline float declaration. `float:right` sets `align="right"`; `float:left` sets `align="left"`. This assignment overwrites any existing `align` on those floated images. Images without a left/right float are unchanged.

Because the mapping uses the final merged inline style, existing inline CSS can affect generated attributes. For example, if stylesheet rules say `text-align:left` but an element already has `style="text-align:right"`, the merged style remains right-aligned and the generated fallback is `align="right"`.

### Component: CSS-to-basic-HTML attribute mapping

The transformer supports these fallback mappings from CSS declarations to HTML attributes:

| Final CSS declaration | Generated attribute | Value handling |
| --- | --- | --- |
| `text-align:<value>` | `align="<value>"` | trimmed CSS value |
| `vertical-align:<value>` | `valign="<value>"` | trimmed CSS value |
| `background-color:<value>` | `bgcolor="<value>"` | skipped if the lowercased value contains the substring `"transparent"`; otherwise trimmed and passed through `Premailer.six_color` |
| `width:<value>` | `width="<value>"` | trims whitespace; strips only a trailing lowercase `px`; other values such as `100%` are preserved unchanged |
| `height:<value>` | `height="<value>"` | trims whitespace; strips only a trailing lowercase `px`; other values such as `100%` are preserved unchanged |

When merged styles use the repository’s pseudo-class style format such as `{color:red; text-align:center} :hover{color:blue}`, only the first balanced normal block is considered for basic HTML attribute extraction; pseudo fragments do not generate fallback attributes.

`Premailer.six_color` exists to support `background-color` to `bgcolor` conversion: short three-digit hex values like `#cde` become `#ccddee`. This normalization applies only to generated `bgcolor` attributes. Ordinary CSS color declarations such as `color:#f0df0d` remain in the `style` attribute and are not expanded into HTML attributes.

Examples of observable output behavior:

- `p { text-align:center }` can produce `<p style="text-align:center" align="center">...`.
- `td { background-color:red; vertical-align:middle }` can produce `bgcolor="red"` and `valign="middle"`.
- `table { width:200px; height:300px }` can produce `width="200"` and `height="300"`.
- `p { width:100%; height:100% }` can produce `width="100%"` and `height="100%"`.
- `disable_basic_attributes=["align", "width", "height"]` suppresses those generated attributes while still allowing other generated attributes such as `bgcolor`.

The command-line interface exposes `--disable-basic-attributes`; `premailer.__main__.main` passes the resulting list to `Premailer(..., disable_basic_attributes=...)`. The CLI splits a provided non-empty value on whitespace.

### Component: `premailer.premailer.capitalize_float_margin`

**Import Path**: `from premailer.premailer import capitalize_float_margin`

**Signature:**
```python
def capitalize_float_margin(css_body: str) -> str
```

**Description:**
`premailer.premailer.capitalize_float_margin` rewrites selected CSS declaration property names so the property token begins with an uppercase letter. It is also the helper used by `Premailer.transform()` when the instance option `capitalize_float_margin=True` is enabled.

**Parameters:**
- `css_body` (`str`): CSS declaration text, usually an inline `style` value.

**Returns:**
- `str`: the rewritten CSS declaration text.

**Raises:**
- No repository-specific exception is raised for ordinary string input.

**Behavior contract:**
- The affected property names are exactly `float`, `margin`, `margin-top`, `margin-bottom`, `margin-left`, and `margin-right`, matched case-insensitively when immediately followed by `:`.
- The matched property token is rewritten as its capitalized form: first character uppercase and the remainder lowercase. For example, `margin-left` becomes `Margin-left`, not `Margin-Left`.
- The declaration value, colon, semicolon terminator, and unrelated declarations are preserved.
- Declarations whose property name does not match the supported set are left unchanged.

Examples:

- `capitalize_float_margin("margin:1em")` returns `"Margin:1em"`.
- `capitalize_float_margin("margin-left:1em")` returns `"Margin-left:1em"`.
- `capitalize_float_margin("float:right;")` returns `"Float:right;"`.
- `capitalize_float_margin("float:right;color:red;margin:0")` returns `"Float:right;color:red;Margin:0"`.

## Output cleanup and preservation options

This ability controls the final shape of transformed output: which styling structure remains after inlining, whether classes and `!important` markers are removed, whether quoted handlebar attribute values survive parsing, and whether serialization follows HTML or XML rules.

### Component: Public transformation entry points

**Import Path**: `from premailer import Premailer, transform` (package-root public re-export)

**Also supported**: `from premailer.premailer import Premailer, transform`

#### Class: `premailer.premailer.Premailer`

**Signature:**
```python
class Premailer:
    def __init__(
        self,
        html=None,
        base_url=None,
        disable_link_rewrites=False,
        preserve_internal_links=False,
        preserve_inline_attachments=True,
        preserve_handlebar_syntax=False,
        exclude_pseudoclasses=True,
        keep_style_tags=False,
        include_star_selectors=False,
        remove_classes=False,
        capitalize_float_margin=False,
        strip_important=True,
        external_styles=None,
        css_text=None,
        method="html",
        base_path=None,
        disable_basic_attributes=None,
        disable_validation=False,
        cache_css_parsing=True,
        cssutils_logging_handler=None,
        cssutils_logging_level=None,
        disable_leftover_css=False,
        align_floating_images=True,
        remove_unset_properties=True,
        allow_network=True,
        allow_insecure_ssl=False,
        allow_loading_external_files=False,
        session=None,
    ): ...
```

Cleanup/preservation-related constructor behavior:

- `keep_style_tags=False` means processed style sources are removed when they have no leftover CSS; `True` preserves original CSS text for processed sources that remain or are re-emitted.
- `remove_classes=False` leaves `class` attributes in output; `True` deletes all `class` attributes after selector matching and style application.
- `strip_important=True` removes `!important` from inline declarations produced from processed rules, and from processed in-document style/link text when that text is rewritten or preserved during the DOM scan. With `False`, inline output may retain `!important`.
- `preserve_handlebar_syntax=False` leaves attribute values to normal `lxml` parsing/serialization. With `True`, quoted attribute values of the form `="{{...}}"` are preserved verbatim across serialization, including quotes, `&`, and `<` inside the handlebar expression. This option is scoped to quoted HTML attribute values; it is not a general template-language processor for text nodes or unquoted syntax.
- `method="html"` uses HTML parsing/serialization; `method="xml"` uses strict XML/XHTML parsing and serialization.
- If `external_styles` or `css_text` is a single `str`, it is normalized to a one-item list. If `disable_basic_attributes is None`, it is normalized to `[]`.
- If `session` is omitted, the instance uses the imported `requests` module for HTTP loading. If `cssutils_logging_handler` or `cssutils_logging_level` is supplied, it is applied to the global `cssutils.log` object.

#### Method: `Premailer.transform`

**Signature:**
```python
def transform(self, html=None, pretty_print=True, **kwargs): ...
```

**Parameters and serialization controls:**
- `html`: optional markup string or existing lxml element-like object. Supplying HTML both to `__init__` and to `transform()` is invalid.
- `pretty_print` (`bool`, default `True`): default serializer pretty-print setting for this method.
- `**kwargs`: forwarded to `lxml.etree.tostring(...)`. For string input, defaults are applied with set-if-missing semantics: `method=self.method`, `pretty_print=pretty_print`, and `encoding="utf-8"`. Caller-provided `method`, `pretty_print`, or `encoding` values override those defaults.

**Returns:**
- For string input, a serialized `str`; the bytes returned by `lxml` are decoded with the selected `encoding`.
- For an lxml object with `getroottree`, the modified result of `html.getroottree()` is returned instead of serialized text.

**Raises:**
- `TypeError("Can't pass html argument twice")` when HTML is supplied in both places.
- `TypeError("must pass html as first argument")` when no HTML is supplied.
- `lxml.etree.XMLSyntaxError` for malformed input when `method="xml"`.
- `ValueError("Base URL must have a scheme")` can be raised by the shared URL-rewrite stage when rewriting is enabled with a scheme-less `base_url`.

**Observable output behavior:**
- Existing doctypes in string input are preserved; if the input did not begin with the parser-generated doctype, output is serialized from the document root rather than adding one.
- `method="xml"` preserves XML-style self-closing elements such as `<img .../>`. Remaining style text in XML output is serialized in the literal wrapper form `/*<![CDATA[*/.../*]]>*/`.

#### Function: `transform`

**Signature:**
```python
def transform(html, pretty_print=False, **kwargs): ...
```

The convenience function constructs `Premailer(**kwargs)` and calls `.transform(html, pretty_print=pretty_print)`. Its `pretty_print` default is `False`, unlike the instance method default. All cleanup options (`keep_style_tags`, `remove_classes`, `strip_important`, `preserve_handlebar_syntax`, `method`, and related serializer kwargs accepted by `Premailer.transform`) pass through the same pipeline.

### Component: Style structure cleanup matrix

During `Premailer.transform()`, stylesheet cleanup depends on source type and whether non-inlineable CSS remains:

- Processed inline `<style>` with no leftover CSS and `keep_style_tags=False`: the `<style>` element is removed.
- Processed inline `<style>` with leftover CSS and `keep_style_tags=False`: the same `<style>` element remains, with text replaced by serialized leftover CSS.
- Processed inline `<style>` with `keep_style_tags=True`: the same `<style>` element remains with its original CSS text, while matching rules are still inlined.
- Processed `<link rel~=stylesheet>`: the link element is removed after loading. If leftover CSS exists or `keep_style_tags=True`, a new preceding `<style type="text/css">...</style>` is inserted; its text is leftover CSS unless `keep_style_tags=True`, in which case it is the loaded stylesheet text.
- `external_styles` and `css_text` sources may append `<style type="text/css">...</style>` to the document head when leftover CSS exists or `keep_style_tags=True`. If no head exists and leftover CSS is enabled, the transform creates one.
- `disable_leftover_css=True` suppresses head creation for leftover CSS and drops non-inlineable leftovers from `external_styles`/`css_text` emission.
- `<style data-premailer="ignore">` and `<link ... data-premailer="ignore">` are not processed; the `data-premailer` attribute is removed and the element is otherwise left in place. Ignored style text is not cleaned by `strip_important`.
- Any other `data-premailer` value emits `warnings.warn("Unrecognized data-premailer attribute ('...')")` and the stylesheet is processed normally.
- `remove_classes=True` runs after style application, so class-based selectors can still match before all `class` attributes are deleted.

### Component: CLI cleanup interface

**Import Path**: `from premailer.__main__ import main`

#### Function: `premailer.__main__.main`

**Signature:**
```python
def main(args): ...
```

**Behavior:**
- Parses `args`, reads the entire input document from `--file/-f` or from `sys.stdin`, constructs `Premailer(html=html, ...)`, writes the transformed text to `--output/-o` or `sys.stdout`, and returns `0` on success.
- If the read input object has a `.decode` method, it is decoded as UTF-8 before transformation.
- The CLI calls `p.transform(encoding=options.encoding, pretty_print=options.pretty)`; `--encoding` defaults to `"utf-8"`, and `--pretty` defaults to `False`.

Cleanup-related CLI options:

- `--preserve-style-tags` sets `keep_style_tags=True`.
- `--remove-classes` sets `remove_classes=True`.
- `--strip-important` sets `strip_important=True` only when the flag is present. The CLI parser default is `False`, which intentionally differs from the `Premailer` constructor default of `strip_important=True`; a default CLI invocation preserves `!important` in places affected by this option.
- `--method METHOD` passes `method` to `Premailer` and defaults to `"html"`.
- `--disable-basic-attributes` is split on whitespace before being passed as `disable_basic_attributes`.
- `--css-text` and repeated `--external-style` values are forwarded into the same cleanup/preservation flow as the Python API.

## Command-line transformation interface

`python -m premailer` provides the command-line workflow for applying the same HTML/CSS transformation pipeline exposed by the Python API. It parses command-line options, reads one complete input document, constructs a `Premailer` instance with that document, serializes the transformed result, and writes it to the selected output stream.

### Component: CLI entry point

**Import Path**: `from premailer.__main__ import main`

#### Function: `premailer.__main__.main`

**Signature:**
```python
def main(args): ...
```

**Parameters:**
- `args`: an argument sequence, normally equivalent to `sys.argv[1:]`. `python -m premailer` dispatches to this function with that argument list.

**Returns:**
- `int`: returns `0` after successfully writing the transformed output.

**Lifecycle contract:**
1. Parse `args` with an `argparse.ArgumentParser` whose usage string is `python -m premailer [options]`.
2. Read the entire input from `options.infile.read()`.
3. If the read value has a `.decode` attribute, decode it with UTF-8 before transforming.
4. Construct the transformer with the input stored on the instance: `Premailer(html=html, ...)`.
5. Call `p.transform(encoding=options.encoding, pretty_print=options.pretty)` without passing an `html` argument to `transform()`.
6. Write the returned serialized value with `options.outfile.write(...)`.

That constructor-versus-transform split is part of the CLI contract: the command stores the input document in `Premailer(html=...)` and then invokes `transform()` with only serialization options.

### Component: input and output options

`-f` / `--file` and `-o` / `--output` are parsed as file-object options, not as raw path strings handled later by `main()`:

- `-f [INFILE]`, `--file [INFILE]`: uses `argparse.FileType("r")`, has `nargs="?"`, stores the result in `options.infile`, and defaults to `sys.stdin` when the option is not present.
- `-o [OUTFILE]`, `--output [OUTFILE]`: uses `argparse.FileType("w")`, has `nargs="?"`, stores the result in `options.outfile`, and defaults to `sys.stdout` when the option is not present.

`main()` does not explicitly close or flush these file objects beyond normal file-object behavior.

### Component: options forwarded to `Premailer(...)`

After reading input, `premailer.__main__.main` passes these parsed options into the `Premailer` constructor:

- `--base-url` → `base_url` (default `None`)
- `--remove-internal-links` → `preserve_internal_links`
- `--exclude-pseudoclasses` → `exclude_pseudoclasses` (`store_true`, default `False`)
- `--preserve-style-tags` → `keep_style_tags` (`store_true`, default `False`)
- `--remove-star-selectors` → `include_star_selectors` (`store_false`, default `True`)
- `--remove-classes` → `remove_classes` (`store_true`, default `False`)
- `--strip-important` → `strip_important` (`store_true`, default `False`)
- `--method` → `method` (default `"html"`)
- `--base-path` → `base_path` (default `None`)
- `--external-style` → `external_styles` (`action="append"`; repeated uses produce a list)
- `--css-text` → `css_text` (`action="append"`; repeated uses produce a list)
- `--disable-basic-attributes` → `disable_basic_attributes`
- `--disable-validation` → `disable_validation` (`store_true`, default `False`)
- `--allow-insecure-ssl` → `allow_insecure_ssl` (`store_true`, default `False`)
- `--allow-loading-external-files` → `allow_loading_external_files` (`store_true`, default `False`)

The CLI does not pass `allow_network`, `session`, `disable_link_rewrites`, `preserve_inline_attachments`, or `disable_leftover_css`; those remain Python API controls.

### Component: transform-only and parsed-but-unused options

Serialization options are not constructor options. They are passed only to the final transform call:

- `--pretty` → `pretty_print` (`store_true`, default `False`)
- `--encoding` → `encoding` (default `"utf-8"`)

`--capitalize-float-margin` is accepted by the CLI parser as a `store_true` option with default `False`, but it is not forwarded into `Premailer(...)` and is not otherwise used by `main()`. Therefore this CLI flag has no effect on the transformation, even though the Python API has a similarly named constructor option.

### Component: compatibility quirks

- `--remove-internal-links` is not a normal boolean flag. It is defined with `dest="preserve_internal_links"`, `default=True`, and no `action`, so argparse treats it as an option that syntactically requires a value and displays it like `--remove-internal-links PRESERVE_INTERNAL_LINKS`. The parsed value is passed through directly as `preserve_internal_links`.
- `--disable-basic-attributes` has parser default `[]`. If the parsed value is truthy, `main()` replaces it with `options.disable_basic_attributes.split()`, using Python’s plain whitespace splitting. Despite the help text saying “comma separated”, comma splitting is not performed. With no supplied value, the empty list is passed through unchanged.
- `--external-style` and `--css-text` both accumulate values with `action="append"`, so omitted options produce `None`, while repeated options produce a list in command-line order.

### Component: error propagation

`main()` does not wrap parser, file, transformation, network, or external-file errors in custom CLI exceptions. Argument parsing and `argparse.FileType` failures follow argparse behavior, while exceptions raised by `Premailer(...)`, external stylesheet loading, or `p.transform(...)` propagate out of `premailer.__main__.main` unchanged. Successful execution writes output and returns `0`.

## Configurable parsing caches

`premailer` centralizes reusable parsing caches in `premailer.cache` so repeated CSS parsing, style declaration parsing, and selector compilation can share one process-wide cache configuration. The cache backend is selected from environment variables when the cache module is imported.

### Component: Public decorator factory

**Import Path**: `from premailer.cache import function_cache`

#### Function: `premailer.cache.function_cache`

**Signature:**
```python
def function_cache(**options) -> callable:
    ...
```

**Parameters:**
- `**options`: arbitrary keyword arguments are accepted for compatibility, but they are ignored. Passing unknown or custom keyword options does not change cache behavior and should not raise an error.

**Returns:**
- A decorator. Applying the decorator to a function returns a callable wrapper for that function.

**Callable behavior:**
- The wrapped function remains callable with the same positional and keyword arguments as the original function, and returns the original function’s result.
- Calls are memoized through the shared cache object owned by the current `premailer.cache` module instance, so repeated calls with the same cache key can reuse a previous result.
- Cache access is synchronized with a re-entrant lock, so concurrent use of decorated functions must not produce cache-eviction race errors.
- The wrapper preserves the original function’s metadata using `functools.wraps` semantics, including at least `__name__`, `__doc__`, and the usual wrapper metadata attributes.

**Raises:**
- `function_cache(**options)` itself does not validate cache environment variables. Environment-related failures happen when `premailer.cache` is imported or reloaded.

### Component: Module-level cache configuration

The cache instance is created once during `premailer.cache` module initialization and is reused by all `function_cache()` decorators from that module instance. Changing environment variables after the module has already been imported has no effect on that existing module instance; callers must import/reload the module again to pick up new configuration.

Supported environment variables:

- `PREMAILER_CACHE`: cache backend name. Supported values are exactly `"LFU"`, `"LRU"`, and `"TTL"`. Default: `"LFU"`.
- `PREMAILER_CACHE_MAXSIZE`: maximum number of entries, interpreted as an integer. Default: `128`.
- `PREMAILER_CACHE_TTL`: time-to-live in seconds, interpreted as an integer. Default: `3600`. This value is consulted only when `PREMAILER_CACHE == "TTL"`; it is ignored for `"LFU"` and `"LRU"` caches.

The module exposes the selected cache instance as `cache`. With `PREMAILER_CACHE="TTL"`, the instance must use both the configured `maxsize` and `ttl` values. Unsupported `PREMAILER_CACHE` values cause `premailer.cache` import/reload to fail immediately with `ValueError`; the message starts with `"Unsupported cache implementation"` and includes the available backend names.

### Component: Interaction with parsing workflows

The shared decorator cache is used internally for expensive parsing and selector-compilation work, including stylesheet parsing, CSS selector compilation, and declaration parsing. These internal consumers share the same module-level cache configuration; they are not separate public configuration points for this ability.

`Premailer(..., cache_css_parsing=False)` is a per-instance switch that bypasses the cached stylesheet-parse path for that `Premailer` instance only. It does not disable the `premailer.cache` module, does not replace the process-wide cache instance, and does not prevent other decorated helpers from using `function_cache()`.

Implement the Python repository from scratch in `/workspace/drf-exceptions-hog` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`drf-exceptions-hog` is a small Django REST Framework integration library that replaces DRF’s default exception output with a consistent JSON error schema. Its purpose is to make API failures easier for frontend and client applications to parse by returning predictable fields such as `type`, `code`, `detail`, and `attr`, while preserving the correct HTTP status code.

The package is primarily used as a drop-in exception handler configured through `REST_FRAMEWORK["EXCEPTION_HANDLER"]`. Once installed, it sits in the request/response path for DRF views and normalizes a wide range of failures: built-in DRF exceptions, Django exceptions such as `Http404` and `PermissionDenied`, validation errors from serializers, and protected-object conflicts from the ORM. It also supports package-level settings for debug behavior, nested attribute naming, multi-error responses, and a pluggable exception-reporting callback that can attach an `error_event_id` to the response.

Major workflows in the repository include:
- **Exception normalization**: map framework exceptions into higher-level API error categories like authentication, invalid request, validation, throttling, and server errors.
- **Validation error shaping**: flatten serializer and nested validation failures into a single standardized error, or optionally return a top-level `multiple` response with a list of individual errors.
- **Django exception adaptation**: convert non-DRF exceptions into API-friendly responses, including a dedicated 409 conflict exception for protected related objects.
- **Runtime configuration and reporting**: load settings from `EXCEPTIONS_HOG` and call a configurable reporting hook for handled exceptions.

In practice, users interact with this repository through its Python package and Django settings, rather than through a CLI or standalone service.

## DRF exception handler integration

This ability provides the package’s drop-in Django REST Framework exception handler. Installed as DRF’s global exception handler, `exceptions_hog.handler.exception_handler` converts handled failures into a consistent JSON error response while preserving the effective HTTP status code and allowing Django’s native debug flow for unhandled non-DRF exceptions when configured to do so.

### Component: public handler entry points

#### Function: `exceptions_hog.handler.exception_handler`

**Import Path**: primary tested form: `from exceptions_hog.handler import exception_handler`

**Additional public access forms**:
- Package re-export: `from exceptions_hog import exception_handler`
- DRF settings string: `REST_FRAMEWORK = {"EXCEPTION_HANDLER": "exceptions_hog.exception_handler"}`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]:
    ...
```

**Parameters:**
- `exc`: the exception instance raised during DRF request processing.
- `context`: optional DRF exception-handler context. When it contains a `"request"` key, that value is used for Django’s debug exception signal; when `context` is omitted or has no request, the request value is `None`.

**Returns:**
- `rest_framework.response.Response` for handled exceptions.
- `None` only for the debug passthrough branch: Django `DEBUG` is true, `exceptions_hog.settings.api_settings.ENABLE_IN_DEBUG` is false, and the exception being evaluated after Django exception adaptation is not a DRF `APIException`.

**HTTP status rule:** the response status is `exc.status_code` when the handled exception object has that attribute; otherwise it is HTTP 500.

### Component: handler lifecycle and debug behavior

The handler’s observable lifecycle is:

1. Adapt selected Django exceptions before any debug passthrough decision:
   - `django.http.Http404` is handled as DRF `NotFound`.
   - `django.core.exceptions.PermissionDenied` is handled as DRF `PermissionDenied`.
   - `django.db.models.ProtectedError` is handled through the package’s protected-object conflict exception.
2. Apply the debug passthrough check to the adapted exception. If passthrough applies, call `django.core.signals.got_request_exception.send(sender=None, request=request)` and return `None`. This signal is still sent with `request=None` when no request is available in `context`.
3. For handled exceptions, compute the standardized payload, call `exceptions_hog.settings.api_settings.EXCEPTION_REPORTING(exc, context)`, call DRF rollback handling, and return a `Response`.

Because adaptation happens first, `Http404`, Django `PermissionDenied`, and `ProtectedError` still produce standardized API responses even when `DEBUG=True` and `ENABLE_IN_DEBUG=False`. Native DRF exceptions such as `NotFound`, `Throttled`, `ValidationError`, and `APIException` are also handled in debug mode.

### Component: response contracts exposed by the handler

All handled single-error responses have the top-level fields `type`, `code`, `detail`, and `attr`. For unrecognized Python exceptions without a DRF-style `detail` attribute, the public response is sanitized and does not expose `str(exc)`. The generic handled server-error response is exactly:

```python
{
    "type": "server_error",
    "code": "error",
    "detail": "A server error occurred.",
    "attr": None,
}
```

Common handled status/payload categories include:
- Authentication failures and permission denials use `type="authentication_error"` with their DRF code, such as `not_authenticated`, `authentication_failed`, or `permission_denied`.
- Invalid request errors such as not found, method not allowed, unacceptable media, and unsupported media type use `type="invalid_request"` and preserve their DRF status codes.
- Throttling uses `type="throttled_error"` and HTTP 429.
- Validation errors use `type="validation_error"` and HTTP 400.
- Plain Python exceptions handled outside debug passthrough use `type="server_error"` and HTTP 500.

Optional top-level fields are added after the base payload is formed:
- If the handled exception object has an `extra` attribute, the response includes `extra` with that value.
- For every handled exception, the configured reporting hook is called as `api_settings.EXCEPTION_REPORTING(exc, context)`. The hook receives the exception object currently being handled and the same `context` object passed to `exception_handler`; for ordinary Python exceptions this is the original exception instance. If the hook returns a truthy value, the response includes `error_event_id` with that returned value. Falsy returns do not add the field.

When multi-error support is enabled, aggregation is only used for validation errors that normalize to more than one error item. The top-level multi-error payload is exactly:

```python
{
    "type": "multiple",
    "code": "multiple",
    "detail": "Multiple exceptions ocurred. Please check list for details.",
    "attr": None,
    "list": [...],
}
```

Each item in `list` is a normal standardized error object for one validation problem. `extra` and `error_event_id`, when applicable, are added at the top level of both single-error and multi-error responses.

### Component: settings that affect this entry point

The handler reads package settings through `exceptions_hog.settings.api_settings`:

- `ENABLE_IN_DEBUG` defaults to `False` and controls whether non-DRF exceptions are converted to JSON while Django `DEBUG` is true.
- `EXCEPTION_REPORTING` defaults to the import string `"exceptions_hog.handler.exception_reporter"` and is invoked for every handled exception as described above.
- `SUPPORT_MULTIPLE_EXCEPTIONS` defaults to `False` and enables the validation-only `multiple` response when more than one normalized validation error exists.
- `NESTED_KEY_SEPARATOR` defaults to `"__"` and affects how nested validation paths are rendered in the response `attr` field.

The public integration contract is that `exceptions_hog.handler.exception_handler` is safe to install as DRF’s exception handler via the package-level re-export, returning either a standardized `Response` with the correct status or `None` for the deliberate Django debug passthrough case.

## Standardized error payload generation

This ability defines the JSON payload contract produced for handled exceptions: a predictable error object with normalized `type`, `code`, `detail`, and `attr` fields, plus optional metadata fields only when they are actually present.

### Component: Public payload-generation entry point

**Import Path**: `from exceptions_hog.handler import exception_handler`
**Also supported for DRF settings/package use**: `exceptions_hog.exception_handler`

#### Function: `exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]:
    ...
```

**Returns:**
- A `rest_framework.response.Response` for handled exceptions. Its `.data` is the standardized payload and its HTTP status is `exc.status_code` when available, otherwise `500`.
- `None` only for the debug passthrough branch for non-DRF exceptions; that branch is part of the integration/debug behavior rather than the payload contract.

### Component: Single-error response schema

For ordinary handled exceptions, `response.data` contains exactly these required fields unless optional metadata is added:

```json
{
  "type": "...",
  "code": "...",
  "detail": "...",
  "attr": null
}
```

Field derivation rules:

- `type` is the high-level category. Custom exceptions may override it by exposing `exception_type`; otherwise `default_type` is used when present. If neither is present, known DRF exceptions map to one of: `authentication_error`, `invalid_request`, `throttled_error`, or `validation_error`. Unknown exceptions use `server_error`.
- `code` is the machine-readable error code. For DRF/API-style exceptions and custom exceptions that provide `get_codes()`, the handler derives the code from that value. If no code is available, the fallback code is exactly `"error"`.
- `detail` is the client-facing human-readable message. For DRF/API-style exceptions this comes from the exception’s `detail` value, including DRF’s built-in messages such as `"Not found."`, `"Method \"POST\" not allowed."`, or throttling messages. If no usable `detail` exists, the detail is the generic string `"A server error occurred."`; raw Python exception text is not exposed by default.
- `attr` is the offending input attribute for validation-style failures, or `None` when the error is not tied to a field.

Optional fields are omitted entirely unless their condition is met:

- `extra` is added for any handled exception object that has an `extra` attribute, including non-DRF exceptions and validation exceptions.
- `error_event_id` is added only when the configured reporting hook returns a truthy value.
- `list` is not present on single-error responses.

### Component: Validation-derived field selection

Validation payloads use the same single-error schema unless multiple-error mode is enabled and more than one validation issue is found. When multiple validation issues exist but multiple-error mode is disabled, the response represents the first encountered error in the original validation structure. Nested dictionaries are traversed in insertion order; keys are not sorted or reprioritized.

Code selection follows the shape returned by the exception’s code data:

- A standalone string code is used as-is.
- A list of codes uses the first element.
- A dictionary uses the first key encountered and that key’s first/leaf code.
- A nested dictionary uses the first leaf reached by insertion-order traversal.
- The DRF generic validation code `"invalid"` is normalized to `"invalid_input"` when selected from validation list/dictionary structures. This yields payloads such as `code: "invalid_input"` for plain `ValidationError("...")`, serializer type errors like `"A valid integer is required."`, and non-field validation errors.

Detail selection mirrors the selected validation issue: string details are returned directly, list details use the first item, and nested structures use the detail at the same selected path. `ErrorDetail` values are stringified for the response.

Attribute selection rules:

- A selected field name becomes `attr` unchanged.
- Nested validation paths are joined with `NESTED_KEY_SEPARATOR`, whose default is `"__"`; for example, `parent -> children_attr` becomes `"parent__children_attr"`.
- Field names are not escaped before joining, so existing separator characters in field names remain literal.
- `"__all__"` and DRF’s configured `NON_FIELD_ERRORS_KEY` produce `attr: None`.
- Missing or non-field errors also produce `attr: None`.

### Component: Multiple-error and metadata payloads

When multiple-error support is enabled and a validation error expands to more than one issue, the top-level payload is:

```json
{
  "type": "multiple",
  "code": "multiple",
  "detail": "Multiple exceptions ocurred. Please check list for details.",
  "attr": null,
  "list": [
    {"type": "validation_error", "code": "...", "detail": "...", "attr": "..."}
  ]
}
```

The `detail` string is exactly `"Multiple exceptions ocurred. Please check list for details."`, including the spelling of `ocurred`. Each item in `list` follows the same per-error derivation rules for `type`, `code`, `detail`, and `attr`. Top-level `extra` and `error_event_id` may still be added under the same conditions as single-error responses.

### Component: Custom exception participation

A custom exception can participate in payload generation without inheriting from DRF if it exposes the attributes the handler consumes:

- `status_code` controls the HTTP status; absence falls back to `500`.
- `exception_type` or `default_type` controls the response `type`.
- `get_codes()` or a DRF-compatible code structure controls `code`; absence falls back to `"error"`.
- `detail` controls the response `detail`; absence falls back to `"A server error occurred."`.
- `extra` is copied into the payload whenever the attribute exists.

Protected-object conflicts and reporting-hook behavior are documented in their own ability sections; for this ability, their relevant effect is that they feed these same payload fields and optional metadata rules.

## Exception type and code mapping

This ability defines how handled exceptions are classified before the standardized payload is assembled: each response gets a high-level `type` and a machine-readable `code`, with custom exception overrides supported without changing the handler entry point.

### Component: Mapping through the handler

**Import Path**: `from exceptions_hog.handler import exception_handler`
**Also public**: `from exceptions_hog import exception_handler`

#### Function: `exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

**Mapping role:**
`exception_handler` is the public API that applies type and code mapping. For handled exceptions it returns a DRF `Response` whose `.data` contains at least:

```json
{
  "type": "...",
  "code": "...",
  "detail": "...",
  "attr": null
}
```

The response `type` and `code` are resolved independently. Generic server failures use `type="server_error"` and `code="error"`; do not use `code="server_error"` for the implemented server-error contract.

### Component: Canonical type categories

The package’s built-in emitted type strings are:

- `"authentication_error"`
- `"invalid_request"`
- `"validation_error"`
- `"throttled_error"`
- `"server_error"`
- `"multiple"` for the top-level aggregate response when multiple validation errors are enabled

The supporting `ErrorTypes` enum backs these strings, but callers should depend on the emitted payload values rather than importing the enum for normal handler use.

Type resolution follows this precedence:

1. If the exception instance exposes `exception_type`, that exact value is used.
2. Otherwise, if the exception exposes `default_type`, that value is used.
3. Otherwise, known DRF exception classes are mapped to one of the built-in type strings.
4. Any remaining handled exception falls back to `"server_error"`.

### Component: Code-source and normalization contract

The payload `code` is chosen from the exception’s code source, not from the type string.

- For DRF `APIException` instances, including most built-in DRF exceptions, use the result of `exc.get_codes()`.
- For custom exceptions, the handler participates in the same path when the exception exposes `get_codes()`. The provided `ExceptionClass` is a convenience pattern for this: its `get_codes()` resolves an instance-level `code` before `default_code`, then returns `None` if neither is set. Inheritance from that class is not required as long as the exception object exposes compatible behavior.
- If no usable code source exists, the selected code is `"error"`.
- For validation-style list/dict/nested code structures, the selected literal code `"invalid"` is normalized to `"invalid_input"`. This is the observable default for `ValidationError("...")`, non-field validation errors without a custom code, and serializer field type errors such as invalid integer input.
- If a `ValidationError` has multiple field or nested codes and multi-error mode is disabled, only the first normalized code in traversal order becomes the top-level `code`; the validation-flattening ability covers nested selection and ordering in more detail.

### Component: Built-in exception mapping pairs

The following pairs are the stable observable mapping for handled DRF exceptions and their Django-adapted equivalents:

| Exception source | Emitted `type` | Emitted `code` |
| --- | --- | --- |
| `rest_framework.exceptions.AuthenticationFailed` | `"authentication_error"` | `"authentication_failed"` |
| `rest_framework.exceptions.NotAuthenticated` | `"authentication_error"` | `"not_authenticated"` |
| `rest_framework.exceptions.PermissionDenied` | `"authentication_error"` | `"permission_denied"` |
| Django `PermissionDenied` after adaptation | `"authentication_error"` | `"permission_denied"` |
| `rest_framework.exceptions.MethodNotAllowed` | `"invalid_request"` | `"method_not_allowed"` |
| `rest_framework.exceptions.NotAcceptable` | `"invalid_request"` | `"not_acceptable"` |
| `rest_framework.exceptions.NotFound` | `"invalid_request"` | `"not_found"` |
| Django `Http404` after adaptation | `"invalid_request"` | `"not_found"` |
| `rest_framework.exceptions.ParseError` | `"invalid_request"` | DRF’s parse-error code |
| `rest_framework.exceptions.UnsupportedMediaType` | `"invalid_request"` | `"unsupported_media_type"` |
| `rest_framework.exceptions.Throttled` | `"throttled_error"` | `"throttled"` |
| `rest_framework.exceptions.ValidationError("...")` with no custom code | `"validation_error"` | `"invalid_input"` |
| `rest_framework.exceptions.ValidationError("...", code="ugly_input")` | `"validation_error"` | `"ugly_input"` |
| Unknown Python exception without `get_codes()` | `"server_error"` | `"error"` |

Django exceptions are adapted before mapping. `Http404` behaves like DRF `NotFound`, Django `PermissionDenied` behaves like DRF `PermissionDenied`, and Django `ProtectedError` is wrapped in the package’s protected-object exception path instead of exposing the database exception directly.

### Component: Custom exception compatibility

A custom exception can influence mapping by exposing these attributes or methods on the exception object:

- `exception_type`: highest-priority type override for that instance.
- `default_type`: fallback type override, commonly set at class level.
- `get_codes()`: returns the code information consumed by the handler.
- `code` and `default_code`: a supported convention used by `ExceptionClass.get_codes()`, where `code` wins over `default_code`.
- `status_code`: if present, controls the HTTP status; if absent, handled unknown exceptions use HTTP 500.
- `detail`: if present, supplies the public detail text; otherwise server errors use the generic detail `"A server error occurred."`.

When a custom exception has `default_type="invalid_request"` and `default_code="custom_problem"` exposed through `get_codes()`, the resulting payload uses `type="invalid_request"` and `code="custom_problem"` unless an instance-level override takes priority.

### Component: Protected-object special case

`ProtectedObjectException` is the package’s mapping-compatible wrapper for protected relation conflicts. For this ability, its relevant public contract is:

- `default_type = "invalid_request"`
- `default_code = "protected_error"`
- `status_code = 409`
- public `detail` falls back to exactly `"Requested operation cannot be completed because a related object is protected."`

A raw Django `ProtectedError` handled by `exception_handler` therefore produces `type="invalid_request"`, `code="protected_error"`, HTTP 409, `attr=None`, and the generic protected-object detail above rather than the original database error message.

## Validation error flattening

Validation error flattening is the default path that turns DRF `ValidationError` detail/code trees into one standardized error object with the selected `code`, `detail`, and `attr`. It supports plain string errors, field errors, nested serializer mappings, non-field errors, and the package’s normalization of DRF’s generic `invalid` code to `invalid_input`.

### Component: Public handler entry point

**Import Path**: primary implementation import: `from exceptions_hog.handler import exception_handler`. The same callable is also publicly re-exported as `from exceptions_hog import exception_handler` and is suitable for DRF settings as the string path `"exceptions_hog.exception_handler"`.

#### Function: `exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

For this ability, `exc` is usually a `rest_framework.exceptions.ValidationError`. The function returns a DRF `Response` with HTTP 400 for validation failures. Its single-error validation payload has exactly these fields:

```json
{"type": "validation_error", "code": "...", "detail": "...", "attr": null}
```

`attr` is either a string field path or `None`.

### Component: Single-error selection and flattening rules

When handling a validation error, the handler derives a validation code tree from DRF and selects one primary leaf unless multi-error output is enabled and there is more than one normalized leaf. Therefore, one primary error is returned whenever `SUPPORT_MULTIPLE_EXCEPTIONS` is false, or whenever the normalized validation error count is one.

Selection follows Python mapping insertion order recursively: for nested dictionaries, traverse keys in their original order and choose the first non-dictionary leaf encountered. The same selected path is then used for the response `code`, `detail`, and `attr`. Nested selections are represented conceptually as a list of key segments such as `["parent", "child"]`; top-level field selections are a single key; top-level list/string errors have no attribute key.

Supported validation leaf shapes include:
- a scalar string or DRF `ErrorDetail`, used directly for code/detail extraction;
- a list of strings or `ErrorDetail` values, where the first item is used;
- nested dictionaries, which are traversed until a scalar or list leaf is found.

Code behavior:
- DRF’s generic code `"invalid"` is emitted as `"invalid_input"`.
- Custom validation codes are preserved, e.g. `code="ugly_input"` emits `"ugly_input"`.
- For a top-level list of codes, the first code is used and `attr` is `None`.
- If no usable code exists, the generic code is `"error"`.

Detail behavior:
- Plain validation detail text is stringified and returned.
- For a selected dictionary path, the handler walks to the matching detail leaf; a scalar string/`ErrorDetail` is stringified directly, while a list leaf contributes its first item.

### Component: Attribute formatting rules

For field errors, `attr` identifies the selected offending input location. A top-level field key is returned unchanged. A nested path is joined with `exceptions_hog.settings.api_settings.NESTED_KEY_SEPARATOR`, whose default is `"__"`, so `["parent", "children_attr"]` becomes `"parent__children_attr"`.

Field names are not escaped before joining. A field named `"my__special___attribute"` nested under `"children_attr"` therefore becomes `"my__special___attribute__children_attr"`.

`attr` is suppressed to `None` only when the final formatted attribute value is exactly:
- `"__all__"`; or
- the current DRF `NON_FIELD_ERRORS_KEY` value, usually `"non_field_errors"` but configurable through DRF settings.

Intermediate nested segments with those names are not independently removed; suppression is based on the final selected attribute value.

### Component: Observable validation examples

Representative single-error outputs include:

- `ValidationError("I did not like your input.")` returns HTTP 400 with `type="validation_error"`, `code="invalid_input"`, `detail="I did not like your input."`, and `attr=None`.
- `ValidationError("I did not like your input.", code="ugly_input")` preserves `code="ugly_input"`.
- `ValidationError({"phone_number": [ErrorDetail("This field is required.", code="required")]})` emits `code="required"`, `detail="This field is required."`, and `attr="phone_number"`.
- A nested error under `{"parent": {"children_attr": [...]}}` emits `attr="parent__children_attr"`; deeper nesting follows the same join rule, e.g. `"parent__l1_attr__l2_attr__l3_attr"`.
- `ValidationError({"__all__": ["User with this name and email already exists."]}, code="unique_together")` emits `code="unique_together"`, that detail string, and `attr=None`.
- `ValidationError({"non_field_errors": ["This form is invalid."]})` emits `code="invalid_input"`, `detail="This form is invalid."`, and `attr=None`.

These rules are implemented behind the public `exception_handler`; internal normalization helpers may exist, but their exact import paths and signatures are not part of this ability’s public contract.

## Multiple exception responses

This ability is the optional aggregated response mode for DRF validation failures: instead of reducing a serializer `ValidationError` tree to the first error, the handler can return a top-level `multiple` payload whose `list` contains normalized per-field validation errors.

### Component: Handler entry point and trigger conditions

**Import Path**: `from exceptions_hog.handler import exception_handler`
**Also public via settings/examples**: `exceptions_hog.exception_handler`

#### Function: `exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

**Multiple-response contract:**
Aggregation is only produced from the `rest_framework.exceptions.ValidationError` branch. Other handled exceptions keep the single-error response shape even when they expose `get_codes()` or package metadata. A validation error is aggregated only when both conditions are true:

1. `exceptions_hog.settings.api_settings.SUPPORT_MULTIPLE_EXCEPTIONS` is truthy.
2. The normalized validation error structure contains more than one leaf item after recursive flattening.

If either condition is false, including the case where the setting is enabled but only one normalized validation error exists, the response remains the ordinary single-error object. The HTTP status for aggregated validation errors remains `400 Bad Request`.

### Component: Runtime setting

**Import Path**: `from exceptions_hog.settings import api_settings`

#### Setting: `SUPPORT_MULTIPLE_EXCEPTIONS`

- Defined in `exceptions_hog.settings.DEFAULTS`.
- Default value: `False`.
- Enables aggregated validation-error output when set to `True`.

The setting does not change how non-validation exceptions are shaped, and it does not by itself force a `multiple` wrapper for a single validation leaf.

### Component: Top-level aggregated response schema

When aggregation is active, the returned DRF `Response.data` has this schema:

```json
{
  "type": "multiple",
  "code": "multiple",
  "detail": "Multiple exceptions ocurred. Please check list for details.",
  "attr": null,
  "list": [
    {
      "type": "validation_error",
      "code": "...",
      "detail": "...",
      "attr": "... or null"
    }
  ]
}
```

The misspelling `ocurred` in the top-level `detail` string is part of the emitted contract. The top-level `type` and `code` are both the literal string `"multiple"`.

If the exception instance has an `extra` attribute, the top-level response includes `extra` unchanged alongside the wrapper fields. If the configured exception-reporting callback returns a truthy event id, `error_event_id` is also added at the top level. These fields are not copied into each item in `list`.

### Component: Per-item normalization, flattening, and ordering

Each item in `list` uses the same per-error normalization rules as a single validation-error response:

- `type` is `"validation_error"` for standard DRF validation errors.
- `code` is a scalar string. DRF’s generic code `"invalid"` is normalized to `"invalid_input"`.
- `detail` is a scalar string. `ErrorDetail` values are stringified.
- `attr` is the offending field path, or `None` for `"__all__"`, DRF’s configured non-field-errors key, or validation errors with no field key.
- Nested field paths are joined with `api_settings.NESTED_KEY_SEPARATOR`, whose default is `"__"`. Field names containing that separator are preserved literally before joining.

Recursive flattening preserves the traversal/insertion order of the original validation-error mapping. Every non-dict leaf in the validation tree contributes one `list` item. A list-valued leaf contributes one item using the first code/detail from that list; it is not expanded into one item per message.

Representative shapes:

- A validation error containing `email` and `password` leaves yields two list entries in that order, with attrs `"email"` and `"password"`.
- A nested structure with leaves under `parent.l1_attr.l2_attr.l3_attr`, sibling `parent.l1_attr.l2_attr_2.l3_attr_2`, and sibling `parent.l1_attr_2` yields three entries in that traversal order, with attrs:
  - `"parent__l1_attr__l2_attr__l3_attr"`
  - `"parent__l1_attr__l2_attr_2__l3_attr_2"`
  - `"parent__l1_attr_2"`
- A single normalized validation leaf, even under a nested mapping and even with `SUPPORT_MULTIPLE_EXCEPTIONS=True`, returns the single-error response shape rather than the `multiple` wrapper.

## Django exception adaptation

This package adapts selected non-DRF Django framework exceptions into API-style exceptions before the normal error payload pipeline runs. The result is that `Http404`, Django `PermissionDenied`, and database protected-object conflicts receive the same standardized JSON schema, status handling, reporting hook, and rollback behavior as native DRF exceptions.

### Component: Public entry points for adapted Django exceptions

**Import Path**: `from exceptions_hog import exception_handler` (primary public/package entry point and the string used in `REST_FRAMEWORK["EXCEPTION_HANDLER"]` as `"exceptions_hog.exception_handler"`)

**Additional Import Path**: `from exceptions_hog.handler import exception_handler` (implementation module import)

#### Function: `exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

**Parameters:**
- `exc`: the exception instance raised by Django, DRF, or application code.
- `context`: optional DRF exception-handler context. If supplied, it may contain a `"request"` entry used by the shared debug passthrough behavior for non-adapted exceptions.

**Returns:**
- A `rest_framework.response.Response` for adapted Django exception inputs and other handled exceptions.
- `None` only for the general debug passthrough case for non-API exceptions; the three Django exception families described below are adapted before that check and are therefore handled.

**Raises:**
- No package-specific exception is intentionally raised for the adapted inputs covered by this section.

### Component: Adapted Django exception inputs

`exception_handler` must perform Django exception adaptation before applying the debug-mode passthrough decision. This ordering is part of the public behavior: even when `django.conf.settings.DEBUG` is true and `exceptions_hog.settings.api_settings.ENABLE_IN_DEBUG` is false, the adapted Django exceptions below still produce normal standardized responses instead of returning `None`.

#### `django.http.Http404`

A Django `Http404` is converted into a fresh DRF not-found exception using DRF’s default message and code behavior. The original `Http404` message is not exposed to the client.

Observable response contract:
```json
{
  "type": "invalid_request",
  "code": "not_found",
  "detail": "Not found.",
  "attr": null
}
```

The HTTP status code is `404`.

#### `django.core.exceptions.PermissionDenied`

A Django `PermissionDenied` is converted into a fresh DRF permission-denied exception using DRF’s default message and code behavior. The original Django exception message is not exposed to the client.

Observable response contract:
```json
{
  "type": "authentication_error",
  "code": "permission_denied",
  "detail": "You do not have permission to perform this action.",
  "attr": null
}
```

The HTTP status code is `403`.

#### `django.db.models.ProtectedError`

A raw Django `ProtectedError` is adapted into the package’s protected-object conflict exception. The raw database exception message is not exposed in the API response; protected-object conflicts use the package’s generic public detail instead.

Observable response contract:
```json
{
  "type": "invalid_request",
  "code": "protected_error",
  "detail": "Requested operation cannot be completed because a related object is protected.",
  "attr": null
}
```

The HTTP status code is `409`.

### Component: Protected-object wrapper behavior

`ProtectedObjectException` is the package-owned exception used to represent a Django protected-object conflict in the standardized pipeline. It is a `ProtectedError`-compatible exception and must expose the minimal schema consumed by `exception_handler`:

- `default_type` is exactly `"invalid_request"`.
- `default_code` is exactly `"protected_error"`.
- `status_code` is HTTP `409` / conflict.
- `default_detail` is exactly `"Requested operation cannot be completed because a related object is protected."`.
- Its public `detail` value is a string: the provided message when one is intentionally supplied, otherwise the default protected-object detail above.
- The protected objects associated with the original `ProtectedError` remain available with normal `ProtectedError` semantics.
- Through the shared custom-exception code path, `get_codes()` resolves to `"protected_error"` unless an instance-level code overrides it.

For Django exception adaptation specifically, raw `ProtectedError` inputs should use the default public detail, so callers should not rely on the original protected-error message being returned to API clients.

### Component: Shared response pipeline interaction

After adaptation, the same shared handler pipeline used for DRF exceptions builds the response body. That means adapted exceptions participate in the repository’s existing type mapping, code extraction, rollback handling, optional exception reporting, and optional metadata attachment. This section only defines the Django-to-API adaptation contract; the common payload schema remains the standard `type`, `code`, `detail`, and `attr` object described by the main exception handler behavior.

## Protected object conflict handling

Protected relation conflicts from Django’s ORM are surfaced as standardized API conflict responses instead of generic server errors. The package provides a dedicated protected-object exception class and the public exception handler adapts `django.db.models.ProtectedError` into that class for the normal response-building flow.

### Component: Dedicated protected-object exception

**Import Path**: `from exceptions_hog.exceptions import ProtectedObjectException`

#### Class: `ProtectedObjectException`

**Signature:**
```python
class ProtectedObjectException(ExceptionClass, django.db.models.ProtectedError):
    default_type: ClassVar[str] = "invalid_request"
    default_code: ClassVar[str] = "protected_error"
    status_code: ClassVar[int] = rest_framework.status.HTTP_409_CONFLICT
    default_detail: ClassVar[str] = _(
        "Requested operation cannot be completed because a related object is protected."
    )

    def __init__(self, msg: object, protected_objects: object) -> None: ...
```

**Role:**
`ProtectedObjectException` is the package’s API-facing representation of a protected delete/relation conflict. It must remain compatible with Django’s `ProtectedError`: it accepts the same `msg` and `protected_objects` constructor inputs, behaves as a `ProtectedError` subclass, and preserves the protected-object collection through Django’s base exception behavior.

**Constructor parameters:**
- `msg`: public detail source for direct instances. If truthy, it becomes the stored `detail` string. If falsy, `detail` falls back to the default protected-object message.
- `protected_objects`: forwarded for Django `ProtectedError` compatibility and available through the normal protected-error attributes.

**Class defaults and handler-facing contract:**
- `default_type` is exactly `"invalid_request"`.
- `default_code` resolves to exactly `"protected_error"` for handler output unless explicitly overridden by the general custom-exception mechanisms.
- `status_code` is `409` (`HTTP_409_CONFLICT`).
- `default_detail`, after string conversion/localization, is exactly `"Requested operation cannot be completed because a related object is protected."`.
- The inherited `ExceptionClass` role is only to make this exception expose a handler-compatible error code; for this exception the default exposed code is `"protected_error"`.

### Component: Handler behavior for raw Django `ProtectedError`

**Import Paths**:
- `from exceptions_hog.handler import exception_handler`
- `from exceptions_hog import exception_handler` (package-level re-export; also the form used by the documented DRF setting string `"exceptions_hog.exception_handler"`)

#### Function: `exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

**Protected-error contract:**
When called in the normal handled-response path with a `django.db.models.ProtectedError`, the handler recognizes it as a protected-object conflict, adapts it to `ProtectedObjectException`, and returns a non-`None` DRF `Response`. The raw `ProtectedError` is not emitted as a generic 500 error, and its original message is not exposed to the API client for this adaptation path.

For a raw protected error such as one raised while deleting an object with protected related rows, the response contract is:

```json
{
  "type": "invalid_request",
  "code": "protected_error",
  "detail": "Requested operation cannot be completed because a related object is protected.",
  "attr": null
}
```

The HTTP status code is exactly `409 Conflict`.

**Notes:**
- The handler uses the original `protected_objects` from the Django exception when creating the protected-object exception, preserving compatibility with Django’s protected-delete exception shape.
- The public response detail for raw `ProtectedError` handling intentionally uses the generic protected-object message above, even if the original Django exception message contains model names or other internal details.
- This is the protected-object-specific branch of the broader Django-exception adaptation performed by the package’s exception handler; the package’s general debug-mode passthrough rules for non-API exceptions still apply outside the normal handled-response path.

## Configurable runtime behavior

This package exposes runtime configuration through `EXCEPTIONS_HOG` and a module-level settings object, allowing applications to control debug-mode handling, nested validation attribute formatting, multi-error responses, and exception reporting without changing the handler API.

### Component: public settings surface

**Import Path**: `from exceptions_hog.settings import api_settings`

#### Object: `exceptions_hog.settings.api_settings`

**Type:** `rest_framework.settings.APISettings`

`api_settings` is the runtime settings object consulted by the exception handler. It is constructed from `USER_SETTINGS`, `DEFAULTS`, and `IMPORT_STRINGS`; handler behavior reads attributes from this exported object on each call rather than reparsing `django.conf.settings.EXCEPTIONS_HOG` directly.

#### Module constants

- `USER_SETTINGS`: captured from `django.conf.settings.EXCEPTIONS_HOG` when `exceptions_hog.settings` is imported; it may be `None`.
- `DEFAULTS`:
  - `"EXCEPTION_REPORTING": "exceptions_hog.handler.exception_reporter"`
  - `"ENABLE_IN_DEBUG": False`
  - `"NESTED_KEY_SEPARATOR": "__"`
  - `"SUPPORT_MULTIPLE_EXCEPTIONS": False`
- `IMPORT_STRINGS = ("EXCEPTION_REPORTING",)`: only the reporting setting is import-string resolved by DRF’s `APISettings` machinery.

A typical configuration is:

```python
EXCEPTIONS_HOG = {
    "EXCEPTION_REPORTING": "path.to.callback",
    "ENABLE_IN_DEBUG": False,
    "NESTED_KEY_SEPARATOR": "__",
    "SUPPORT_MULTIPLE_EXCEPTIONS": False,
}
```

The exported `api_settings` object is also the effective runtime mutation surface: changing one of its attributes affects subsequent calls to `exception_handler`.

### Component: handler behavior controlled by settings

**Import Path**: `from exceptions_hog.handler import exception_handler`

#### Function: `exceptions_hog.handler.exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

**Parameters:**
- `exc`: the raised exception instance.
- `context`: optional DRF exception-handler context. When present and containing `"request"`, that request is used for Django’s debug passthrough signal.

**Returns:**
- `rest_framework.response.Response` for handled exceptions.
- `None` only for the debug passthrough branch described below.

**Settings-driven behavior:**

- **`ENABLE_IN_DEBUG`**
  - Selected Django exceptions are adapted before the debug bypass is evaluated: `Http404` becomes DRF `NotFound`, Django `PermissionDenied` becomes DRF `PermissionDenied`, and `ProtectedError` becomes the package’s protected-object API exception. Because this adaptation happens first, those exceptions are still handled even when Django `DEBUG` is true and `ENABLE_IN_DEBUG` is false.
  - If `django.conf.settings.DEBUG` is true, `api_settings.ENABLE_IN_DEBUG` is false, and the post-adaptation exception is not a `rest_framework.exceptions.APIException`, the handler sends `django.core.signals.got_request_exception.send(sender=None, request=request)` and returns `None`.
  - In that `None` branch, no response body is built, rollback is not triggered by this handler, and the configured reporting callback is not invoked.
  - If `api_settings.ENABLE_IN_DEBUG` is true, non-DRF exceptions are handled normally even while Django debug mode is enabled.

- **`SUPPORT_MULTIPLE_EXCEPTIONS`**
  - Default `False`: validation errors are reduced to the first/main standardized error.
  - When true, and a validation error expands to more than one normalized error, the response body is a top-level multi-error object with exactly:
    - `type: "multiple"`
    - `code: "multiple"`
    - `detail: "Multiple exceptions ocurred. Please check list for details."`
    - `attr: None`
    - `list: [...]`
  - A single validation error still uses the normal single-error shape even when this setting is true.

- **`NESTED_KEY_SEPARATOR`**
  - Controls only how nested validation paths are rendered in emitted `attr` values; it does not change how nested validation data is discovered.
  - The default separator is `"__"`, producing values such as `parent__children_attr` and `parent__l1_attr__l2_attr__l3_attr`.
  - Field names are not escaped before joining. A name that already contains the separator remains literal in the final attribute path.
  - Special non-field keys still produce `attr: None`, including `"__all__"` and DRF’s configured `NON_FIELD_ERRORS_KEY`.

- **`EXCEPTION_REPORTING`**
  - For handled exceptions only, the handler calls the resolved callable as `api_settings.EXCEPTION_REPORTING(exc, context)` after deciding to build a response and before finalizing response data.
  - The first argument is the exception object being handled, not the sanitized response payload or detail string. For ordinary Python server errors this preserves access to the original exception details even though the client-facing response is generic; for Django exceptions that are adapted first, the callback receives the adapted exception object.
  - A truthy return value is added to the response as `error_event_id`; a falsy return value adds no field.

For every handled response, the handler calls DRF’s rollback hook before returning the `Response`. Any `extra` attribute present on the exception is preserved in the response independently of these settings.

### Component: default reporting callback

**Import Path**: `from exceptions_hog.handler import exception_reporter`

#### Function: `exceptions_hog.handler.exception_reporter`

**Signature:**
```python
def exception_reporter(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> None: ...
```

**Description:**
Default no-op callback referenced by `DEFAULTS["EXCEPTION_REPORTING"]`. It exists as the importable fallback target for the reporting setting.

**Parameters:**
- `exc`: exception object passed by `exception_handler` for a handled exception.
- `context`: the same optional context dictionary supplied to `exception_handler`.

**Returns:**
- `None`.

### Component: DRF configuration entry point

The package also re-exports the handler from the package root, so DRF settings may use the documented configuration string:

```python
REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "exceptions_hog.exception_handler",
}
```

This is the same handler whose runtime behavior is controlled by `exceptions_hog.settings.api_settings`.

## Exception reporting hook

This ability provides the package’s observability hook: for exceptions that `exceptions_hog.handler.exception_handler` actually handles and turns into a DRF response, it calls a configurable reporting callable and can copy a returned event identifier into the standardized error payload.

### Component: Public/default reporting callback

**Import Path**: `from exceptions_hog.handler import exception_reporter`

#### Function: `exceptions_hog.handler.exception_reporter`

**Signature:**
```python
def exception_reporter(exc: BaseException, context: Optional[Dict] = None) -> None: ...
```

**Description:**
Default no-op reporting callback and the built-in target for `EXCEPTIONS_HOG["EXCEPTION_REPORTING"]`. It is importable at `exceptions_hog.handler.exception_reporter` so DRF/Django settings can resolve the default import string.

**Parameters:**
- `exc` (`BaseException`): the exception object being reported.
- `context` (`Optional[Dict]`): the DRF exception-handler context object passed through by `exception_handler`; `None` remains `None`.

**Returns:**
- `None` in the built-in implementation, which means no `error_event_id` field is added to the response.

**Raises:**
- The default callback is not expected to raise. For a custom configured callback, any exception it raises propagates out of `exception_handler`; this package does not catch, suppress, or wrap reporter failures.

### Component: Configuration contract

The reporting callable is configured through `EXCEPTIONS_HOG["EXCEPTION_REPORTING"]` and read from `exceptions_hog.settings.api_settings.EXCEPTION_REPORTING` at runtime by `exception_handler`. The default package setting is the import string:

```python
"exceptions_hog.handler.exception_reporter"
```

`EXCEPTION_REPORTING` is included in the package settings import-string list, so a dotted import path is resolved to a callable. Applications may also provide or assign a callable directly to the resolved settings object. The handler must use the configured `api_settings.EXCEPTION_REPORTING` callable, not hardcode the default function.

### Component: Invocation inside exception handling

`exception_handler` invokes the configured reporter only on handled paths: the exception must pass the handler’s normalization and debug-gating steps and proceed toward a DRF `Response`.

Operationally, the reporting lifecycle is:
1. adapt selected Django exceptions into API-style exceptions when applicable;
2. apply the debug-mode passthrough rule;
3. compute the normalized exception/code information for the response;
4. call `api_settings.EXCEPTION_REPORTING(exc, context)`;
5. trigger DRF rollback handling and return the finalized response.

Important contracts:
- If `exception_handler` returns `None` for a non-DRF exception in Django debug mode, the reporting hook is not called.
- The hook receives the same `context` object supplied to `exception_handler`, without copying or replacement.
- The `exc` argument is the exception object being handled at the reporting step. For raw Python exceptions that are handled, this is the original exception instance, so custom messages remain available to the reporter even when the client-facing response is sanitized. For adapted Django exceptions such as `Http404`, Django `PermissionDenied`, or `ProtectedError`, the reporter receives the adapted DRF/custom exception object rather than the original raw Django exception.

### Component: `error_event_id` response augmentation

The return value from the reporting callable controls only the optional `error_event_id` field:

- If the callback returns a truthy value, the response body includes `"error_event_id"` with exactly that returned value. For example, returning `"abc-123"` produces `"error_event_id": "abc-123"` alongside the normal standardized error payload.
- If the callback returns any falsy value, including `None`, `False`, `0`, or an empty string, the response omits the `error_event_id` key entirely.
- Reporting does not otherwise change the HTTP status code, `type`, `code`, `detail`, `attr`, `extra`, or multiple-error `list` fields; those are still determined by the normal exception-handling pipeline.

The same truthiness rule applies to single-error responses and to top-level `multiple` validation responses: a truthy event id is attached at the top level, and a falsy value is not represented in the payload.

## Debug-safe server error handling

This ability ensures that unexpected server-side failures are safe for API clients: outside debug passthrough, unhandled exceptions become a generic standardized 500 response, while Django debug mode can still surface native tracebacks unless handling is explicitly enabled.

### Component: Sanitized server-error handling in `exceptions_hog.handler`

**Import Path**: `from exceptions_hog.handler import exception_handler`

#### Function: `exceptions_hog.handler.exception_handler`

**Signature:**
```python
def exception_handler(
    exc: BaseException,
    context: Optional[Dict] = None,
) -> Optional[rest_framework.response.Response]: ...
```

**Parameters:**
- `exc`: the exception raised by DRF, Django, or application code.
- `context`: optional DRF exception-handler context. When present, `context["request"]` is used for debug passthrough signaling; when absent or without that key, the request value is `None`.

**Returns:**
- `rest_framework.response.Response` for handled exceptions.
- `None` only for the debug passthrough branch described below.

**Behavior contract:**
- Any exception that is handled by this function but does not provide a safer DRF-style status/detail/code contract is emitted as HTTP `500` with this client-facing body:
  ```json
  {
    "type": "server_error",
    "code": "error",
    "detail": "A server error occurred.",
    "attr": null
  }
  ```
- This rule applies broadly to ordinary Python/application exceptions, not just to a fixed list of exception classes. Raw exception messages such as assertion text, key names, import messages, or fallback `Exception(...)` strings must not appear in the response detail.
- A default `rest_framework.exceptions.APIException()` is also represented by the same generic server-error payload and HTTP `500`, because DRF’s base API exception has status code `500`, code `"error"`, and detail `"A server error occurred."`.
- Before returning any handled response, the handler marks the DRF request for transaction rollback by calling DRF’s rollback hook. This should not be implemented as a blanket rollback of all earlier database writes; it preserves normal Django/DRF transaction semantics.
- The configured reporting hook is called for handled exceptions as `api_settings.EXCEPTION_REPORTING(exc, context)`. It receives the original exception object, even though the client receives sanitized detail. If the hook returns a truthy value, the response body gets an additional `error_event_id` field with that value.
- If the exception instance has an `extra` attribute, that value is included in the response body as `extra`, independently of server-error sanitization.

#### Debug-mode passthrough

After the package adapts supported Django exceptions into API-style exceptions, the handler applies the debug passthrough rule. Therefore adapted `Http404`, Django `PermissionDenied`, and protected-object conflicts are still handled normally even when Django debug mode is on.

When all of these conditions are true:
- `django.conf.settings.DEBUG` is true,
- `exceptions_hog.settings.api_settings.ENABLE_IN_DEBUG` is `False`, and
- the post-adaptation exception is not a `rest_framework.exceptions.APIException`,

`exception_handler` must not create a JSON error response. Instead it sends Django’s request-exception signal exactly as `got_request_exception.send(sender=None, request=request)`, where `request` is taken from `context["request"]` when available and is otherwise `None`, then returns `None`. This lets Django’s normal debug traceback behavior take over.

If `api_settings.ENABLE_IN_DEBUG` is set to `True`, the same non-DRF exception is handled in debug mode with the same sanitized HTTP `500` payload used outside debug mode; no additional debug metadata is exposed to the client.

### Component: URL-facing view that exercises server-error paths

**Import Path**: `from test_project.test_app.views import ExceptionView`

#### Class: `test_project.test_app.views.ExceptionView`

**Signature:**
```python
class ExceptionView(rest_framework.generics.GenericAPIView): ...
```

`ExceptionView` is a small DRF `GenericAPIView` subclass mounted by the test project at the `/exception` endpoint. The class does not define custom serializer, queryset, authentication, or permission attributes of its own; its purpose is to raise representative failures through the globally configured exception handler.

#### Method: `test_project.test_app.views.ExceptionView.post`

**Signature:**
```python
def post(self, request, *args, **kwargs): ...
```

**Request contract:**
- Reads the branch selector from `request.POST.get("type", "")`.
- The method never returns a normal success response. Every path either raises a branch-specific exception or falls through to `Exception("Shouldn't be included in the response.")`.

**Branch behavior:**

| `type` value | Raised behavior / observable result |
|---|---|
| `"assertion_error"` | Raises `AssertionError` with message `"Set a custom message and make sure it isn't leaked in the response."`; the message is available to the reporting hook but the API response remains the generic server-error payload. |
| `"arithmetic_error"` | Raises an arithmetic failure such as division by zero; handled responses use the generic server-error payload. |
| `"key_error"` | Raises `KeyError`; in debug passthrough mode this is re-raised by Django, otherwise it becomes the generic server-error payload. |
| `"api_error"` | Raises `rest_framework.exceptions.APIException()`; it is handled even in Django debug mode and produces HTTP `500` with the generic server-error payload. |
| `"nested_list_on_serializer"` | Runs nested serializer validation that raises a DRF validation error for a missing nested hedgehog `name`; the endpoint response is HTTP `400` with `{"type": "validation_error", "code": "required", "detail": "This field is required.", "attr": "name"}`. |
| `"atomic_transaction"` | Performs one database write outside an inner atomic block, then raises `APIException()` inside the inner atomic block after another write. The response is the generic HTTP `500` payload; the outer write remains committed while the inner write is rolled back. |
| missing, empty, or any other value | Raises `Exception("Shouldn't be included in the response.")`; the raw message is not exposed and the handled response is the generic server-error payload unless debug passthrough applies. |

The exact names `test_project.test_app.views.ExceptionView` and `test_project.test_app.views.ExceptionView.post` are part of the repository’s endpoint surface for this ability; they should remain importable and compatible with DRF’s `as_view()` dispatch.

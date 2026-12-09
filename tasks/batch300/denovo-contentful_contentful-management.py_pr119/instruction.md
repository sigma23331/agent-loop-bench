Implement the Python repository from scratch in `/workspace/contentful-management.py` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`contentful-management.py` is a Python SDK for the Contentful Management API. It is primarily a library, not a standalone service or CLI: applications create a `Client` with a management token, then use that client to work with Contentful account, space, environment, and content resources through Python objects and collection proxies.

The package models the main parts of Contentful’s management domain as typed resources such as spaces, environments, entries, assets, content types, locales, webhooks, API keys, users, roles, uploads, and snapshots. Its core workflow is to send authenticated HTTP requests, turn API JSON responses into resource objects, and let callers manage those resources with a consistent pattern of `all()`, `find()`, `create()`, `update()`, `save()`, `delete()`, and state-transition operations such as publish, unpublish, archive, and unarchive. Environment objects also act as entry points for environment-scoped work, including content modeling, entry and asset management, localization, and UI extension configuration.

Major workflows in this repository include:
- **Client and request handling**: configure API hosts, headers, locale defaults, proxy settings, raw-response mode, and rate-limit retry behavior.
- **Space and organization administration**: manage spaces, memberships, organizations, users, roles, API credentials, and usage reporting.
- **Environment-scoped content operations**: manage environments and then work with entries, assets, content types, locales, tags, editor interfaces, and UI extensions inside them.
- **Operational integrations**: manage webhooks, inspect webhook calls and health, upload binary files for later asset association, and browse immutable snapshots of entries and content types.

## Client setup and HTTP execution

Client setup is centered on `contentful_management.client.Client`: it stores CMA connection options, builds authenticated request metadata, executes HTTP calls, and exposes resource-specific proxy entry points. `contentful_management.client_proxy.ClientProxy` is the shared base for most collection proxies and defines the generic `all`/`find`/`create`/`delete` request pattern.

### Component: Public client construction and request execution

#### Class: `contentful_management.client.Client`

**Import Path**: primary public form `from contentful_management import Client`; also supported: `from contentful_management.client import Client`.

**Signature:**
```python
class Client:
    def __init__(
        self,
        access_token,
        api_url='api.contentful.com',
        uploads_api_url='upload.contentful.com',
        api_version=1,
        default_locale='en-US',
        https=True,
        raw_mode=False,
        gzip_encoded=True,
        raise_errors=True,
        proxy_host=None,
        proxy_port=None,
        proxy_username=None,
        proxy_password=None,
        max_rate_limit_retries=1,
        max_rate_limit_wait=60,
        application_name=None,
        application_version=None,
        integration_name=None,
        integration_version=None,
        additional_headers=None,
    )
```

**Raises:** `contentful_management.utils.ConfigurationException` during initialization with these exact messages:
- missing `access_token`: `You will need to initialize a client with an Access Token`
- missing `api_url`: `The client configuration needs to contain an API URL`
- missing `default_locale`: `The client configuration needs to contain a Default Locale`
- missing or `< 1` `api_version`: `The API Version must be a positive number`

**Representation:** `repr(client)` / `str(client)` is exactly `"<contentful_management.Client access_token='{token}' default_locale='{locale}'>"`.

#### Request metadata helpers

- `contentful_management.client.Client._contentful_user_agent(self) -> str`: returns the value for `X-Contentful-User-Agent`. Required segments are `sdk contentful-management.py/<package_version>;`, `platform python/<platform.python_version()>;`, and, when the OS is not empty/Java, `os <normalized_os>/<platform.release()>;`. OS normalization is: `Darwin` -> `macOS`, `Windows` remains `Windows`, any other non-empty non-Java value -> `Linux`. If `application_name` is set, include `app <name>;` or `app <name>/<version>;`; if only `application_version` is set, omit the app segment. If `integration_name` is set, include `integration <name>;` or `integration <name>/<version>;`; if only `integration_version` is set, omit the integration segment.
- `contentful_management.client.Client._request_headers(self) -> dict`: returns only standard headers, not `additional_headers`. It contains `X-Contentful-User-Agent` from `_contentful_user_agent()`, `Content-Type: application/vnd.contentful.management.v{api_version}+json`, `Authorization: Bearer {access_token}`, and `Accept-Encoding: gzip` when `gzip_encoded=True` or `identity` when false.
- `contentful_management.client.Client._has_proxy(self)`: returns the stored `proxy_host` value, so callers observe its original truthy/falsey value. When proxying is enabled, outgoing request kwargs include `proxies` with both `http` and `https` keys pointing to a proxy URL built from `proxy_host`, optional `proxy_username:proxy_password@`, and optional `proxy_port`.

#### HTTP execution contract

Requests use `https` unless `https=False`, use `uploads_api_url` instead of `api_url` when a call is marked as a file upload, and remove one trailing slash from the request path before joining host and path. GET query dictionaries are mutated in place so list-valued parameters become comma-separated strings. Header precedence is: standard request headers, then `additional_headers`, then per-call `headers`; later values override earlier ones.

POST JSON-encodes payloads unless `file_upload=True`, in which case the raw data/stream is sent. PUT JSON-encodes payloads. DELETE ignores any data/body argument and returns the raw response on success. All responses have `encoding` set to `utf-8` before higher-level handling.

HTTP `429` is converted to `RateLimitExceededError` at the low-level request boundary and participates in the configured retry wrapper. For other responses, `raw_mode=True` returns the raw `requests.Response` before error mapping or resource building. With `raw_mode=False`, status codes `>= 300` are converted with `get_error(response)` and either raised (`raise_errors=True`) or returned (`raise_errors=False`). Successful `204` responses or responses with empty text return the raw response; other successful JSON responses are built through the repository resource builder using the client and `default_locale`.

#### Client proxy entry points

Each method below returns the listed proxy bound to the current client and the identifiers shown. Standard `ClientProxy`-derived reprs use single quotes: `<ClassName space_id='...' environment_id='...'>`, omitting the environment segment when it is `None`, except where a specialized repr is noted.

| Client method | Return and binding |
|---|---|
| `contentful_management.client.Client.spaces()` | `SpacesProxy(self)`, repr `<SpacesProxy>` |
| `contentful_management.client.Client.memberships(space_id)` | `SpaceMembershipsProxy(self, space_id)` |
| `contentful_management.client.Client.organizations()` | `OrganizationsProxy(self)`, repr `<OrganizationsProxy>` |
| `contentful_management.client.Client.organization_periodic_usages(organization_id)` | `OrganizationPeriodicUsagesProxy(self, organization_id)`, repr `<OrganizationPeriodicUsagesProxy organization_id='...'>` |
| `contentful_management.client.Client.space_periodic_usages(organization_id)` | `SpacePeriodicUsagesProxy(self, organization_id)`, repr `<SpacePeriodicUsagesProxy organization_id='...'>` |
| `contentful_management.client.Client.users()` | `UsersProxy(self)`, repr `<UsersProxy>` |
| `contentful_management.client.Client.content_types(space_id, environment_id)` | `ContentTypesProxy(self, space_id, environment_id)` |
| `contentful_management.client.Client.entries(space_id, environment_id)` | `EntriesProxy(self, space_id, environment_id)` |
| `contentful_management.client.Client.assets(space_id, environment_id)` | `AssetsProxy(self, space_id, environment_id)` |
| `contentful_management.client.Client.locales(space_id, environment_id)` | `LocalesProxy(self, space_id, environment_id)` |
| `contentful_management.client.Client.webhooks(space_id)` | `WebhooksProxy(self, space_id)` |
| `contentful_management.client.Client.webhook_calls(space_id, webhook_id)` | `WebhooksCallProxy(self, space_id, webhook_id)`, repr `<WebhooksCallProxy space_id='...' webhook_id='...'>` |
| `contentful_management.client.Client.webhook_health(space_id, webhook_id)` | `WebhooksHealthProxy(self, space_id, webhook_id)`, repr `<WebhooksHealthProxy space_id='...' webhook_id='...'>` |
| `contentful_management.client.Client.api_keys(space_id)` | `ApiKeysProxy(self, space_id)` |
| `contentful_management.client.Client.preview_api_keys(space_id)` | `PreviewApiKeysProxy(self, space_id)` |
| `contentful_management.client.Client.personal_access_tokens()` | `PersonalAccessTokensProxy(self)`, repr `<PersonalAccessTokensProxy>` |
| `contentful_management.client.Client.roles(space_id)` | `RolesProxy(self, space_id)` |
| `contentful_management.client.Client.ui_extensions(space_id, environment_id)` | `UIExtensionsProxy(self, space_id, environment_id)`, repr `<UIExtensionsProxy space_id='...' environment_id='...'>` |
| `contentful_management.client.Client.editor_interfaces(space_id, environment_id, content_type_id)` | `EditorInterfacesProxy(self, space_id, environment_id, content_type_id)`, repr `<EditorInterfacesProxy space_id='...' environment_id='...' content_type_id='...'>` |
| `contentful_management.client.Client.snapshots(space_id, environment_id, resource_id, resource_kind='entries')` | `SnapshotsProxy(self, space_id, environment_id, resource_id, resource_kind)`, repr `<SnapshotsProxy[entries] space_id='...' environment_id='...' parent_resource_id='...'>` or `<SnapshotsProxy[content_types] ...>` |
| `contentful_management.client.Client.entry_snapshots(space_id, environment_id, entry_id)` | `SnapshotsProxy(..., resource_kind='entries')` |
| `contentful_management.client.Client.content_type_snapshots(space_id, environment_id, content_type_id)` | `SnapshotsProxy(..., resource_kind='content_types')` |
| `contentful_management.client.Client.uploads(space_id)` | `UploadsProxy(self, space_id)` |
| `contentful_management.client.Client.environments(space_id)` | `EnvironmentsProxy(self, space_id)` |
| `contentful_management.client.Client.tags(space_id, environment_id)` | `TagsProxy(self, space_id, environment_id)`, repr `<TagsProxy space_id='...' environment_id='...'>` |

### Component: Shared collection proxy base

#### Class: `contentful_management.client_proxy.ClientProxy`

**Import Path**: `from contentful_management.client_proxy import ClientProxy`

**Signature:**
```python
class ClientProxy:
    def __init__(self, client, space_id, environment_id=None)
```

Stores `client`, `space_id`, and optional `environment_id`. Its default `repr(proxy)` is `"<ClassName space_id='{space_id}'>"` when `environment_id is None`, otherwise `"<ClassName space_id='{space_id}' environment_id='{environment_id}'>"`.

**Required subclass hook:** `contentful_management.client_proxy.ClientProxy._resource_class` is a property that subclasses must provide. The base property raises exactly `Exception("Must Implement")`.

**Generic methods:**
```python
def all(self, query=None)
def find(self, resource_id, query=None, **kwargs)
def create(self, resource_id=None, attributes=None)
def delete(self, resource_id, **kwargs)
```

- `contentful_management.client_proxy.ClientProxy.all` defaults `query` to `{}` and performs a GET on the collection URL.
- `contentful_management.client_proxy.ClientProxy.find` defaults `query` to `{}` and performs a GET on the resource URL, forwarding extra keyword options to the client request.
- `contentful_management.client_proxy.ClientProxy.create` defaults `attributes` to `{}`. Any falsy `resource_id` (including `None` or `''`) uses POST to the collection URL; a truthy `resource_id` uses PUT to the resource URL. Request body and headers are obtained from the resource class’s create helpers.
- `contentful_management.client_proxy.ClientProxy.delete` performs DELETE on the resource URL and forwards keyword options.
- `contentful_management.client_proxy.ClientProxy._resource_class`, `contentful_management.client_proxy.ClientProxy.all`, `contentful_management.client_proxy.ClientProxy.find`, `contentful_management.client_proxy.ClientProxy.create`, and `contentful_management.client_proxy.ClientProxy.delete` are the shared behavior that concrete proxies may narrow or override for unsupported or singleton resources.

## Response building and error handling

This layer turns successful CMA JSON responses into typed SDK resources or arrays, preserves shared resource serialization/update behavior, and converts failed HTTP responses into stable exception objects. Rate-limit failures are represented by a specific error class and can be retried before callers receive a final resource, raw response, or mapped error.

### Component: Resource construction from API JSON

#### Class: `contentful_management.resource_builder.ResourceBuilder`

**Import Path**: `from contentful_management.resource_builder import ResourceBuilder`

**Signature:**
```python
class ResourceBuilder(object):
    def __init__(self, client: object, default_locale: str, json: dict): ...
    def build(self) -> object: ...
```

`contentful_management.resource_builder.ResourceBuilder.build` dispatches on `json['sys']['type']`. For `sys.type == 'Array'`, it builds each object in `json['items']` and returns `contentful_management.array.Array(json, built_items)`. For a single item, it instantiates the mapped resource class with keyword arguments `default_locale=...` and `client=...`. Unknown item types raise `Exception("Resource not buildable")`.

Recognized `sys.type` values for this builder are: `Tag`, `Role`, `User`, `Entry`, `Asset`, `Space`, `Upload`, `ApiKey`, `Locale`, `Snapshot`, `Environment`, `ContentType`, `Organization`, `PreviewApiKey`, `EditorInterface`, `SpaceMembership`, `SpacePeriodicUsage`, `PersonalAccessToken`, `OrganizationPeriodicUsage`, plus the aliases `Extension -> UIExtension`, `WebhookDefinition -> Webhook`, `WebhookCallDetails`/`WebhookCallOverview -> WebhookCall`, and `Webhook -> WebhookHealth`.

#### Class: `contentful_management.array.Array`

**Import Path**: `from contentful_management.array import Array`

**Signature:**
```python
class Array(object):
    def __init__(self, json: dict, items: list): ...
```

`contentful_management.array.Array` stores `items` as provided, and reads pagination fields from the collection JSON: `skip` defaults to `0`, `limit` defaults to `100`, and `total` defaults to `0`. It supports `len(array)`, indexing via `array[index]`, and iteration over `items` in order. `repr(array)` and `str(array)` are exactly:
```text
<Array size='{len}' total='{total}' limit='{limit}' skip='{skip}'>
```

### Component: Base resource state, serialization, and refresh

#### Class: `contentful_management.resource.Resource`

**Import Path**: `from contentful_management.resource import Resource`

**Signature:**
```python
class Resource(object):
    def __init__(self, item: dict, default_locale: str = 'en-US', client: object = None): ...
    def delete(self): ...
    def update(self, attributes: dict = None): ...
    def save(self): ...
    def reload(self, result: object = None): ...
    def to_json(self) -> dict: ...
    def to_link(self) -> object: ...
```

`contentful_management.resource.Resource` stores the original payload as `raw`, the locale default as `default_locale`, the client as `_client`, and hydrated system metadata as `sys`. System keys are exposed in snake_case; link-shaped system fields such as `space`, `content_type`, `created_by`, `updated_by`, `published_by`, and `environment` become `Link` objects, and date-like system fields such as `created_at`, `updated_at`, `deleted_at`, `first_published_at`, `published_at`, and `expires_at` become datetimes. Attribute lookup falls back to `sys`, so `resource.id` reads `resource.sys['id']` when present.

- `contentful_management.resource.Resource.delete` deletes the current resource using the class `base_url`, `self.sys['space'].id`, `self.sys['id']`, and the resource environment id when applicable; it returns the client delete result.
- `contentful_management.resource.Resource.update` treats `attributes=None` as `{}`. It creates a payload from the current non-`sys` JSON plus explicit attributes, combines class create headers with `x-contentful-version: str(self.sys['version'])` where the version header wins on conflict, PUTs to the resource URL, mutates the instance in place from the returned resource, and returns `self`.
- `contentful_management.resource.Resource.save` is `update()` with no explicit attributes.
- `contentful_management.resource.Resource.reload` fetches the current resource when `result is None`; otherwise `result` must be a resource-like object. In both cases it mutates the current object in place and returns `self`.
- `contentful_management.resource.Resource.to_json` returns `{'sys': ...}` with system keys converted back to camelCase. Linked system values are serialized through their `to_json()`, and date system values through `isoformat()`.
- `contentful_management.resource.Resource.to_link` returns a `Link` object built from the resource id and link type. The returned link’s `to_json()` is `{'sys': {'type': 'Link', 'linkType': link_type, 'id': id}}`.

### Component: HTTP errors and status-code mapping

**Import Path**: `from contentful_management.errors import HTTPError, BadRequestError, UnauthorizedError, AccessDeniedError, NotFoundError, VersionMismatchError, UnprocessableEntityError, RateLimitExceededError, ServerError, ServiceUnavailableError, get_error`

#### Common error interface

**Signature:**
```python
class HTTPError(Exception):
    def __init__(self, response: object): ...
    def _additional_error_info(self) -> list: ...

def get_error(response: object) -> HTTPError: ...
```

`contentful_management.errors.HTTPError` stores `response` and `status_code = response.status_code`. Its string value is assembled in this exact line order:
```text
HTTP status code: {status_code}
Message: {message}
Details: {details}          # only when response JSON has details
Request ID: {requestId}     # only when response JSON has requestId
{additional info lines}     # only when the subclass reports additional info
```
If `response.json()` raises `contentful_management.utils.json_error_class()`, or if valid JSON has no `message`, the `Message:` line uses the subclass default. The base default is `The following error was received: {response.text}`. `contentful_management.errors.HTTPError._additional_error_info()` returns `[]`; additional lines are appended only when the error reports that extra information is available.

`contentful_management.errors.get_error` returns an error instance for the response status: `400 -> contentful_management.errors.BadRequestError`, `401 -> contentful_management.errors.UnauthorizedError`, `403 -> contentful_management.errors.AccessDeniedError`, `404 -> contentful_management.errors.NotFoundError`, `409 -> contentful_management.errors.VersionMismatchError`, `422 -> contentful_management.errors.UnprocessableEntityError`, `429 -> contentful_management.errors.RateLimitExceededError`, `500 -> contentful_management.errors.ServerError`, `502 -> BadGatewayError` with default message `The requested space is hibernated.`, `503 -> contentful_management.errors.ServiceUnavailableError`, and any other status -> `contentful_management.errors.HTTPError`.

#### Specific error classes

Each specific class has constructor behavior inherited from `HTTPError`:
```python
class BadRequestError(HTTPError): ...
class UnauthorizedError(HTTPError): ...
class AccessDeniedError(HTTPError): ...
class NotFoundError(HTTPError): ...
class VersionMismatchError(HTTPError): ...
class UnprocessableEntityError(HTTPError): ...
class RateLimitExceededError(HTTPError):
    def reset_time(self) -> int: ...
    def _additional_error_info(self) -> list: ...
class ServerError(HTTPError): ...
class ServiceUnavailableError(HTTPError): ...
```

Default messages are exact: `BadRequestError` and `ServiceUnavailableError`: `The request was malformed or missing a required parameter.`; `UnauthorizedError`: `The authorization token was invalid.`; `AccessDeniedError`: `The specified token does not have access to the requested resource.`; `NotFoundError`: `The requested resource or endpoint could not be found.`; `VersionMismatchError`: `Version mismatch error. The version you specified was incorrect. This may be due to someone else editing the content.`; `UnprocessableEntityError`: `The resource you sent in the body is invalid.`; `RateLimitExceededError`: `Rate limit exceeded. Too many requests.`; `ServerError`: `Internal server error.`

Detail formatting rules are part of the public string contract:
- `BadRequestError`: string `details` are used directly. If `details['errors']` is present, each string entry is used directly; each dict entry contributes its `details` value; missing values are omitted. Values are joined with `"\n\t"` inside the `Details:` line.
- `AccessDeniedError`: `details['reasons']` renders as `Details: ` followed by a newline, `\tReasons:`, then each reason on its own `\t\t{reason}` line.
- `NotFoundError`: string `details` are used directly. Dict details render as `The requested {type} could not be found.` and append ` ID: {id}.` when `id` is present.
- `UnprocessableEntityError`: `details['errors']` render under a `Details: ` line. Errors with both `name` and `path` render as `\t* Name: {name} - Path: '{path}'`; if `value` is present append ` - Value: '{value}'`. Errors without both `name` and `path` use the default message, also appending the value text when present.

`contentful_management.errors.RateLimitExceededError` reads header `x-contentful-ratelimit-reset`. `reset_time()` returns `int(header_value)`. When the header is present, `contentful_management.errors.RateLimitExceededError._additional_error_info()` contributes exactly `Time until reset (seconds): {n}` to `str(error)`; without the header, no reset line is appended.

### Component: Retry and JSON decode compatibility helpers

**Import Path**: `from contentful_management.utils import retry_request, json_error_class`

**Signatures:**
```python
class retry_request(object):
    def __init__(self, client: object): ...
    def __call__(self, http_call: callable) -> callable: ...

def json_error_class() -> type: ...
```

`contentful_management.utils.retry_request` wraps a low-level callable and returns a wrapper with effective shape `wrapper(url, query=None, **kwargs)`. It calls the wrapped function as `http_call(url, query, **kwargs)` and retries only when that call raises `contentful_management.errors.RateLimitExceededError`; returned 429-like objects are not retried by this wrapper. It makes `client.max_rate_limit_retries + 1` attempts total, tracks the last raised rate-limit exception, and re-raises immediately when `error.reset_time() > client.max_rate_limit_wait`. Otherwise it sleeps for `reset_time * uniform(1.0, 1.2)` before another attempt; after attempts are exhausted it raises the last `RateLimitExceededError`.

`contentful_management.utils.json_error_class` returns `json.JSONDecodeError` on Python 3.5+ and `ValueError` otherwise. Error classes use it to decide when a response body cannot be parsed as JSON.

Successful non-empty JSON responses are handed to `contentful_management.resource_builder.ResourceBuilder`; empty/204 or raw-mode responses remain response objects according to the client request contract, and failed responses are converted through `contentful_management.errors.get_error` before resource construction.

## Space and organization administration

This SDK area manages top-level account administration: spaces, organizations, organization users, space users, and organization usage reporting. The main client entry points are `client.spaces()`, `client.organizations()`, `client.organization_periodic_usages(organization_id)`, and `client.space_periodic_usages(organization_id)`.

### Component: Spaces

#### Class: `contentful_management.spaces_proxy.SpacesProxy`

**Import Path**: `from contentful_management.spaces_proxy import SpacesProxy`

```python
class SpacesProxy(ClientProxy):
    def __init__(self, client): ...
    def all(self, query=None, **kwargs): ...
    def find(self, space_id, query=None, **kwargs): ...
    def create(self, attributes=None, **kwargs): ...
    def delete(self, space_id): ...
```

`contentful_management.spaces_proxy.SpacesProxy` is the non-space-scoped proxy returned by `client.spaces()`. `str(proxy)` / `repr(proxy)` is exactly `<SpacesProxy>`.

- `contentful_management.spaces_proxy.SpacesProxy.all(query=None, **kwargs)` lists spaces from the top-level `spaces` collection and returns an iterable SDK array of `contentful_management.space.Space` objects.
- `contentful_management.spaces_proxy.SpacesProxy.find(space_id, query=None, **kwargs)` fetches `spaces/{space_id}` and returns one `contentful_management.space.Space`.
- `contentful_management.spaces_proxy.SpacesProxy.create(attributes=None, **kwargs)` creates a space by POSTing to the top-level spaces endpoint. If `attributes` is `None`, it behaves as `{}`. If the snake_case key `default_locale` is absent, it is filled from `client.default_locale`; the request body serializes `name` and `defaultLocale`. Supplying `organization_id` adds request header `x-contentful-organization` with that value; without that header the CMA may reject creation through the normal error-mapping path, commonly as `NotFoundError`. The serializer reads `default_locale` for the locale value; callers that need to override the client default should provide that key.
- `contentful_management.spaces_proxy.SpacesProxy.delete(space_id)` deletes `spaces/{space_id}` and returns the client DELETE result.

#### Class: `contentful_management.space.Space`

**Import Path**: `from contentful_management.space import Space` (also re-exported as `contentful_management.Space`)

```python
class Space(Resource):
    def __init__(self, item, **kwargs): ...
    def update(self, attributes=None): ...
    def reload(self): ...
    def delete(self): ...
    def to_json(self): ...
    def webhooks(self): ...
    def roles(self): ...
    def api_keys(self): ...
    def preview_api_keys(self): ...
    def memberships(self): ...
    def uploads(self): ...
    def users(self): ...
```

`contentful_management.space.Space` represents a space resource. `name` is read from `item['name']` and defaults to `''`. `str(space)` / `repr(space)` is exactly `<Space[{name}] id='{id}'>`.

- `contentful_management.space.Space.to_json()` returns the inherited resource `sys` block plus `{'name': self.name}`. `Space` also inherits the shared `Resource.to_link()` contract, so `space.to_link().to_json()` uses `linkType: 'Space'`.
- `contentful_management.space.Space.reload()` refetches the current space by its ID, updates the object in place, and returns `self`.
- `contentful_management.space.Space.delete()` deletes the current space by ID and returns the client DELETE result.
- `update(attributes=None)` and inherited `save()` persist only the space `name` plus the inherited version/update headers; updates do not serialize `defaultLocale`. Space creation is the operation that serializes both `name` and `defaultLocale`.
- `contentful_management.space.Space.api_keys()`, `contentful_management.space.Space.preview_api_keys()`, `contentful_management.space.Space.roles()`, `contentful_management.space.Space.uploads()`, `contentful_management.space.Space.webhooks()`, `contentful_management.space.Space.memberships()`, and `contentful_management.space.Space.users()` are convenience constructors bound to `self.id`. Their string forms are respectively `<SpaceApiKeysProxy space_id='{space_id}'>`, `<SpacePreviewApiKeysProxy space_id='{space_id}'>`, `<SpaceRolesProxy space_id='{space_id}'>`, `<UploadsProxy space_id='{space_id}'>`, `<SpaceWebhooksProxy space_id='{space_id}'>`, `<SpaceSpaceMembershipsProxy space_id='{space_id}'>`, and `<SpaceUsersProxy space_id='{space_id}'>`. Environment access exists on `Space` but is covered in the environment-management section.

#### Class: `contentful_management.space_resource_proxy.SpaceResourceProxy`

**Import Path**: `from contentful_management.space_resource_proxy import SpaceResourceProxy`

```python
class SpaceResourceProxy(object):
    def __init__(self, client, space_id): ...
    def all(self, query=None): ...
    def find(self, resource_id, query=None): ...
    def create(self, resource_id=None, attributes=None): ...
    def delete(self, resource_id): ...
```

`contentful_management.space_resource_proxy.SpaceResourceProxy` is the delegating base for space-bound wrappers. Instantiating this base class directly raises `Exception("Must implement")` during initialization because subclasses must provide the concrete delegated proxy class. Subclass reprs follow `<ClassName space_id='{space_id}'>`, and the listed methods forward to the delegated space-scoped proxy.

### Component: Organizations and organization-scoped users

#### Class: `contentful_management.organizations_proxy.OrganizationsProxy`

**Import Path**: `from contentful_management.organizations_proxy import OrganizationsProxy`

```python
class OrganizationsProxy(ClientProxy):
    def __init__(self, client): ...
    def all(self, query=None, **kwargs): ...
    def find(self, organization_id, query=None, **kwargs): ...
    def create(self, attributes=None, **kwargs): ...
    def delete(self, organization_id): ...
```

`contentful_management.organizations_proxy.OrganizationsProxy` is returned by `client.organizations()`, is top-level/non-space-scoped, and has exact string form `<OrganizationsProxy>`. `contentful_management.organizations_proxy.OrganizationsProxy.all(query=None, **kwargs)` lists organizations and returns an SDK array of `contentful_management.organization.Organization` objects. `contentful_management.organizations_proxy.OrganizationsProxy.find`, `contentful_management.organizations_proxy.OrganizationsProxy.create`, and `contentful_management.organizations_proxy.OrganizationsProxy.delete` are intentionally unsupported and each raises `Exception("Not supported")`.

#### Class: `contentful_management.organization.Organization`

**Import Path**: `from contentful_management.organization import Organization`

```python
class Organization(Resource):
    def __init__(self, item, **kwargs): ...
    def periodic_usages(self): ...
    def space_periodic_usages(self): ...
    def users(self): ...
```

`contentful_management.organization.Organization` is built from `sys.type == 'Organization'` resources from the top-level `organizations` endpoint. `name` is read from the payload and defaults to `''`; `str(organization)` / `repr(organization)` is exactly `<Organization[{name}] id='{id}'>`.

- `contentful_management.organization.Organization.periodic_usages()` returns `contentful_management.organization_periodic_usages_proxy.OrganizationPeriodicUsagesProxy` bound to this organization ID.
- `contentful_management.organization.Organization.space_periodic_usages()` returns the sibling space-usage proxy bound to this organization ID.
- `contentful_management.organization.Organization.users()` returns an organization-bound users proxy whose `find(resource_id, query=None)` resolves `organizations/{organization_id}/users/{resource_id}` and returns `contentful_management.user.User`.

### Component: Usage reporting

#### Class: `contentful_management.organization_periodic_usages_proxy.OrganizationPeriodicUsagesProxy`

**Import Path**: `from contentful_management.organization_periodic_usages_proxy import OrganizationPeriodicUsagesProxy`

```python
class OrganizationPeriodicUsagesProxy(ClientProxy):
    def __init__(self, client, organization_id): ...
    def all(self, query=None, *args, **kwargs): ...
    def create(self, file_or_path, **kwargs): ...
    def find(self, *args, **kwargs): ...
    def delete(self, upload_id): ...
```

`contentful_management.organization_periodic_usages_proxy.OrganizationPeriodicUsagesProxy` is returned by `client.organization_periodic_usages(organization_id)` and `Organization.periodic_usages()`. Its string form is `<OrganizationPeriodicUsagesProxy organization_id='{organization_id}'>`. `all(query=None, *args, **kwargs)` defaults `query` to `{}` and fetches `organizations/{organization_id}/organization_periodic_usages`. `create`, `find`, and `delete` are unsupported and each raises `Exception("Not supported")`.

The sibling `SpacePeriodicUsagesProxy` is returned by `client.space_periodic_usages(organization_id)` and `Organization.space_periodic_usages()`. It has the same constructor shape, repr `<SpacePeriodicUsagesProxy organization_id='{organization_id}'>`, `.all(query=None, *args, **kwargs)` behavior, and unsupported-operation message `Exception("Not supported")`, but fetches `organizations/{organization_id}/space_periodic_usages`.

#### Usage resource classes

**Import Path**: `from contentful_management.organization_periodic_usage import OrganizationPeriodicUsage`

```python
class OrganizationPeriodicUsage(Resource):
    def __init__(self, item, **kwargs): ...
```

**Import Path**: `from contentful_management.space_periodic_usage import SpacePeriodicUsage`

```python
class SpacePeriodicUsage(Resource):
    def __init__(self, item, **kwargs): ...
```

`contentful_management.organization_periodic_usage.OrganizationPeriodicUsage` and `contentful_management.space_periodic_usage.SpacePeriodicUsage` are read-only `Resource` subclasses returned from usage proxies. Both expose `unit_of_measure` from `unitOfMeasure`, `metric`, `usage`, `usage_per_day` from `usagePerDay`, and `date_range` from `dateRange`, defaulting to `None` when absent. Their exact reprs are `<OrganizationPeriodicUsage id='{id}'>` and `<SpacePeriodicUsage id='{id}'>`.

### Component: Users in admin scopes

#### Class: `contentful_management.user.User`

**Import Path**: `from contentful_management.user import User`

```python
class User(Resource):
    def __init__(self, item, **kwargs): ...
```

`contentful_management.user.User` is returned by organization-scoped users, space-scoped users, and the client-level current-user endpoint. It maps `firstName`, `lastName`, `avatarUrl`, `email`, `activated`, `signInCount`, and `confirmed` to `first_name`, `last_name`, `avatar_url`, `email`, `activated`, `sign_in_count`, and `confirmed`, with defaults `''`, `''`, `''`, `''`, `False`, `0`, and `False`. `str(user)` / `repr(user)` is exactly `<User[{first_name} {last_name}] email='{email}' activated={activated} confirmed={confirmed} sign_in_count={sign_in_count}>`.

URL selection for `User` depends on scope: space scope uses `spaces/{space_id}/users/{resource_id}`, organization scope uses `organizations/{organization_id}/users/{resource_id}`, and no scope uses `users/me`. This keeps `Space.users()`, `Organization.users()`, and `client.users().me()` compatible with the same `User` model.

## Environment-scoped content management

Contentful environments are managed as resources within a space and then used as the entry point for environment-bound content APIs. Callers can enter through `Client.environments(space_id)` or through a fetched `Space.environments()`, obtain a `contentful_management.environment.Environment`, and then branch to entries, assets, content types, locales, and UI extensions scoped to that environment.

### Component: Environment collection and space entry points

#### Class: `contentful_management.environments_proxy.EnvironmentsProxy`

**Import Path**: `from contentful_management.environments_proxy import EnvironmentsProxy`

**Signature:**
```python
class EnvironmentsProxy(ClientProxy):
    def __init__(self, client, space_id): ...
```

**Role and behavior:**
- Space-scoped collection proxy returned by `client.environments(space_id)`.
- Its `_resource_class` is `contentful_management.environment.Environment`, so inherited CRUD calls build and return `Environment` resources.
- Inherited methods are available unchanged:
  ```python
  def all(query=None)
  def find(resource_id, query=None, **kwargs)
  def create(resource_id=None, attributes=None)
  def delete(resource_id, **kwargs)
  ```
- `all()` targets the environment collection for the stored `space_id`.
- `find(environment_id)` returns one `contentful_management.environment.Environment`; missing environments surface through the normal client error mapping, including `contentful_management.errors.NotFoundError` for 404 responses.
- `create(resource_id, attributes)` chooses POST or PUT only from the truthiness of `resource_id`: falsey IDs use POST, truthy IDs use PUT. For normal environment creation, pass an explicit ID, e.g. `create('new_environment_id', {'name': 'New Environment'})`.
- The environment request path is `spaces/{space_id}/environments/{resource_id}`. When `resource_id` is omitted/`None`, the inherited POST path still executes rather than performing client-side validation; a CMA 404 response is returned/raised as `NotFoundError` under the SDK’s normal error rules.

`Space.environments()` is also part of this ability: a fetched `Space` returns a `SpaceEnvironmentsProxy`, a thin space-bound wrapper around `EnvironmentsProxy` for the current space. It delegates `all`, `find`, `create`, and `delete` to the underlying environment collection and has the observable string form `<SpaceEnvironmentsProxy space_id='...'>`.

### Component: Environment resource lifecycle and serialization

#### Class: `contentful_management.environment.Environment`

**Import Path**: `from contentful_management.environment import Environment`

**Signature:**
```python
class Environment(Resource):
    def __init__(self, item: dict, **kwargs): ...
    @classmethod
    def base_url(cls, space_id, resource_id=None, **kwargs) -> str: ...
    @classmethod
    def create_headers(cls, attributes: dict) -> dict: ...
    @classmethod
    def create_attributes(cls, attributes: dict, previous_object=None) -> dict: ...
    def to_json(self) -> dict: ...
    def content_types(self): ...
    def entries(self): ...
    def assets(self): ...
    def locales(self): ...
    def ui_extensions(self): ...
```

`Environment` is imported from its module; it is not re-exported from the package root `contentful_management`.

**State and representation:**
- `name` is read from `item.get('name', '')`.
- `sys` is hydrated by the base `Resource` layer. Link-shaped system fields such as `sys['space']` become link-like objects, so `environment.space.id` is available and is used by environment-bound accessors.
- `str(environment)` and `repr(environment)` are exactly `<Environment[{name}] id='{id}'>`.
- `to_link().to_json()` produces `{'sys': {'type': 'Link', 'linkType': 'Environment', 'id': environment.id}}`.

**Class-level request contracts used by creation/update:**
- `contentful_management.environment.Environment.base_url(space_id, resource_id=None, **kwargs)` returns `spaces/{space_id}/environments/{resource_id}`.
- `contentful_management.environment.Environment.create_headers(attributes)` returns `{}` unless `attributes` contains `source_environment_id`; when present it returns `{'X-Contentful-Source-Environment': attributes['source_environment_id']}`.
- `contentful_management.environment.Environment.create_attributes(attributes, previous_object=None)` serializes only the name field: `{'name': attributes.get('name', None)}`. `source_environment_id` is never included in the JSON body.

**Method: `contentful_management.environment.Environment.to_json`**
```python
def to_json(self) -> dict
```
Returns the base serialized `sys` block plus `{'name': self.name}`. Link-valued `sys` fields are emitted in CMA link JSON form by the inherited resource serializer.

**Lifecycle behavior:**
- `save()` delegates to `update()`.
- `update(attributes=None)` uses the inherited versioned PUT flow: it sends `x-contentful-version` from `sys['version']`, targets the environment resource URL for `environment.space.id` and `environment.id`, and uses the environment name-only payload described above.
- `reload(result=None)` refreshes the resource in place from the same environment URL when no result is supplied, preserving the inherited `Resource.reload` return value of `self`.
- `delete()` deletes the current environment resource through the inherited resource deletion path.

### Component: Environment-bound content entry points

The following `Environment` methods return lightweight environment wrapper proxies. Each proxy is bound with `space_id=environment.space.id` and `environment_id=environment.id`, delegates CRUD to the underlying environment-aware resource proxy for its resource type, and exposes a string form containing both identifiers.

- `contentful_management.environment.Environment.entries`
  ```python
  def entries(self)
  ```
  Returns an `EnvironmentEntriesProxy`; `repr(...)` is `<EnvironmentEntriesProxy space_id='...' environment_id='...'>`.

- `contentful_management.environment.Environment.assets`
  ```python
  def assets(self)
  ```
  Returns an `EnvironmentAssetsProxy`; `repr(...)` is `<EnvironmentAssetsProxy space_id='...' environment_id='...'>`.

- `contentful_management.environment.Environment.content_types`
  ```python
  def content_types(self)
  ```
  Returns an `EnvironmentContentTypesProxy`; `repr(...)` is `<EnvironmentContentTypesProxy space_id='...' environment_id='...'>`.

- `contentful_management.environment.Environment.locales`
  ```python
  def locales(self)
  ```
  Returns an `EnvironmentLocalesProxy`; `repr(...)` is `<EnvironmentLocalesProxy space_id='...' environment_id='...'>`.

- `contentful_management.environment.Environment.ui_extensions`
  ```python
  def ui_extensions(self)
  ```
  Returns an `EnvironmentUIExtensionsProxy`; `repr(...)` is `<EnvironmentUIExtensionsProxy space_id='...' environment_id='...'>`.

### Component: Cloning and readiness

To clone from a specific source environment, create a new environment with an explicit target ID and include `source_environment_id` in the attributes. The SDK sends that value only as the `X-Contentful-Source-Environment` header while keeping the body to the name payload. Environment creation/cloning does not wait or poll for the cloned environment to become fully readable; callers may need to call `reload()` later before reading environment-scoped resources such as entries.

`contentful_management.environments_proxy.EnvironmentsProxy` is the collection-side bridge for this ability, while `contentful_management.environment.Environment` is the resource-side bridge into environment-scoped content management through `contentful_management.environment.Environment.entries`, `contentful_management.environment.Environment.assets`, `contentful_management.environment.Environment.content_types`, `contentful_management.environment.Environment.locales`, `contentful_management.environment.Environment.ui_extensions`, and `contentful_management.environment.Environment.to_json`.

## Entries and assets lifecycle

This area manages environment-scoped content objects: entries and assets can be listed, fetched, created, updated, deleted, published, unpublished, archived, unarchived, tagged through metadata, and serialized with localized fields and links.

### Component: Entry and asset collection proxies

#### Class: `contentful_management.entries_proxy.EntriesProxy`

**Import Path**: primary `from contentful_management.entries_proxy import EntriesProxy`

```python
class EntriesProxy(ClientProxy):
    def __init__(self, client: object, space_id: str, environment_id: str | None = None, content_type_id: str | None = None): ...
    def all(self, query: dict | None = None): ...
    def find(self, entry_id: str, query: dict | None = None): ...
    def create(self, resource_id: str | None = None, attributes: dict | None = None, **kwargs): ...
```

`contentful_management.entries_proxy.EntriesProxy.all` and `contentful_management.entries_proxy.EntriesProxy.find` operate on `Entry` resources under the configured space/environment. If `content_type_id` is set on the proxy, both methods add `content_type=<content_type_id>` to the outgoing query. When a `select` query is supplied, it is normalized so the full `sys` block is always requested: comma-separated strings become lists, existing `sys.*` selectors are removed, and `sys` is added when missing.

`contentful_management.entries_proxy.EntriesProxy.create` accepts either an explicit ID (`PUT`) or no ID (`POST`). If the proxy has a bound `content_type_id`, it injects that value into `attributes['content_type_id']`; `attributes=None` is allowed in that case and creates an entry with empty fields. Without a bound or supplied content type, creation raises `Exception("Content Type ID ('content_type_id') must be provided for this operation.")`. `repr(proxy)` follows the inherited form `<EntriesProxy space_id='SPACE' environment_id='ENV'>`.

#### Class: `contentful_management.assets_proxy.AssetsProxy`

**Import Path**: primary `from contentful_management.assets_proxy import AssetsProxy`

```python
class AssetsProxy(ClientProxy):
    def __init__(self, client: object, space_id: str, environment_id: str | None = None): ...
    def all(self, query: dict | None = None, **kwargs): ...
    def find(self, asset_id: str, query: dict | None = None, **kwargs): ...
    def create(self, resource_id: str | None = None, attributes: dict | None = None): ...
    def delete(self, resource_id: str, **kwargs): ...
```

`contentful_management.assets_proxy.AssetsProxy.all` and `contentful_management.assets_proxy.AssetsProxy.find` apply the same `select` normalization described above; for example, `select='sys'` yields assets with populated `sys` and empty `fields()`. `create` and `delete` are inherited from `ClientProxy`. Asset creation accepts no attributes, an explicit ID, or a `fields.file.<locale>` payload containing file metadata such as `fileName`, `contentType`, a remote `upload` URL, or an `uploadFrom` link. `repr(AssetsProxy(...))` is exactly `<AssetsProxy space_id='SPACE' environment_id='ENV'>` when an environment is present.

#### Class: `contentful_management.content_type_entries_proxy.ContentTypeEntriesProxy`

**Import Path**: primary `from contentful_management.content_type_entries_proxy import ContentTypeEntriesProxy`

```python
class ContentTypeEntriesProxy(ContentTypeResourceProxy):
    def __init__(self, client: object, space_id: str, environment_id: str, content_type_id: str): ...
```

`contentful_management.content_type_entries_proxy.ContentTypeEntriesProxy` wraps an `EntriesProxy` bound to one content type and delegates `all(query=None)`, `find(resource_id, query=None)`, `create(resource_id=None, attributes=None)`, and `delete(resource_id)`. Its `create()` path auto-injects the bound content type ID, so callers can omit `content_type_id` from attributes. `repr(proxy)` is exactly `<ContentTypeEntriesProxy space_id='SPACE' environment_id='ENV' content_type_id='CONTENT_TYPE'>`.

#### Class: `contentful_management.entry_resource_proxy.EntryResourceProxy`

**Import Path**: primary `from contentful_management.entry_resource_proxy import EntryResourceProxy`

```python
class EntryResourceProxy:
    def __init__(self, client: object, space_id: str, environment_id: str, entry_id: str): ...
    def all(self, query: dict | None = None): ...
    def find(self, resource_id: str, query: dict | None = None): ...
    def create(self, resource_id: str | None = None, attributes: dict | None = None): ...
    def delete(self, resource_id: str): ...
```

`contentful_management.entry_resource_proxy.EntryResourceProxy.all`, `find`, `create`, and `delete` forward to a concrete nested-resource proxy. The base class requires subclasses to provide `_resource_proxy_class()`; constructing the base class directly raises `Exception("Must implement")`. Subclass representations use `<SubclassName space_id='SPACE' environment_id='ENV' entry_id='ENTRY'>`.

### Component: Entry resources, fields, links, and metadata

#### Class: `contentful_management.entry.Entry`

**Import Path**: primary `from contentful_management.entry import Entry`; also exported as `from contentful_management import Entry`.

```python
class Entry(MetadataResource, FieldsResource, PublishResource, ArchiveResource, EnvironmentAwareResource):
    def __init__(self, item: dict, default_locale: str = 'en-US', client: object | None = None): ...
    @classmethod
    def create_headers(cls, attributes: dict) -> dict: ...
    def update(self, attributes: dict | None = None): ...
    def snapshots(self): ...
```

`repr(entry)` / `str(entry)` is `<Entry[CONTENT_TYPE_ID] id='ENTRY_ID'>`. `create_headers` returns `{'x-contentful-content-type': content_type_id}` and raises the exact exception above if the key is missing. `contentful_management.entry.Entry.update` defaults `attributes` to `{}`, preserves the current content type by setting `attributes['content_type_id'] = self.sys['content_type'].id`, updates in place, and returns `self`. `contentful_management.entry.Entry.snapshots` returns an entry snapshots wrapper for the same space, environment, and entry ID; detailed snapshot behavior is handled by the snapshot ability.

`Entry.to_json()` returns the inherited `sys` block plus `fields`; it does not include read metadata. `to_link().to_json()` emits a `Link` with `linkType: 'Entry'`.

#### Shared field behavior: `contentful_management.resource.FieldsResource`

`contentful_management.resource.FieldsResource` is a supporting mixin used by `Entry` and `Asset`. `contentful_management.resource.FieldsResource.fields(locale=None)` returns the field map for the requested locale, defaulting to `sys['locale']` when present or the resource default locale (`'en-US'`). Python-side field names are snake_case, while `contentful_management.resource.FieldsResource.to_json` and `fields_with_locales()` serialize as `{rawFieldId: {locale: value}}`, preserving the original API field IDs when known. Resource values serialize as links, lists of resources serialize as lists of link JSON, and `datetime` values serialize with `isoformat()`.

`FieldsResource.create_attributes(attributes, previous_object=None)` emits only a `fields` payload at this layer: absent fields become `{}` for new resources and the previous object’s serialized fields for updates. Assigning to a recognized field updates only the active locale’s nested value and leaves other locales intact. Ordinary attributes that are not existing fields and are not fields known from the content model remain plain object attributes and are not included in `fields()` or serialized output.

#### Class: `contentful_management.resource.Link`

**Import Path**: primary `from contentful_management.resource import Link`; also exported as `from contentful_management import Link`.

```python
class Link(Resource):
    def __init__(self, item: dict, default_locale: str = 'en-US', client: object | None = None): ...
    def resolve(self, space_id: str | None = None, environment_id: str | None = None): ...
    def to_json(self) -> dict: ...
```

A `Link` exposes `id`, `link_type`, and `type == 'Link'` through its hydrated `sys` data; `repr(link)` is `<Link[LINK_TYPE] id='ID'>`. `contentful_management.resource.Link.to_json` returns exactly `{'sys': {'type': 'Link', 'linkType': self.sys.get('link_type'), 'id': self.sys.get('id')}}`. `resolve()` fetches the linked resource through the stored client: `Space` links use `client.spaces().find(id)`, environment-scoped links use `client.<resource_collection>(space_id, environment_id).find(id)` when an environment ID is supplied, and otherwise use `client.<resource_collection>(space_id).find(id)`.

#### Metadata tags on entries and assets

`Entry` and `Asset` both include metadata handling. On read, `resource._metadata` contains metadata from the API; `resource._metadata['tags']` is a list of `Link` objects when tags are present. On create or update, callers pass tags under the Python key `_metadata`, for example `{'_metadata': {'tags': [{'sys': {'type': 'Link', 'linkType': 'Tag', 'id': 'icon'}}]}}`; the outgoing wire payload uses the CMA key `metadata`, not `_metadata`. Sending an empty tags list removes tag associations.

### Component: Asset resources and file processing

#### Class: `contentful_management.asset.Asset`

**Import Path**: primary `from contentful_management.asset import Asset`; also exported as `from contentful_management import Asset`.

```python
class Asset(MetadataResource, FieldsResource, PublishResource, ArchiveResource, EnvironmentAwareResource):
    def __init__(self, item: dict, default_locale: str = 'en-US', client: object | None = None): ...
    def url(self, **kwargs) -> str: ...
    def process(self): ...
```

`repr(asset)` / `str(asset)` is `<Asset id='ASSET_ID' url='URL'>`, where `URL` is computed by `contentful_management.asset.Asset.url`. `Asset.to_json()` returns `sys` plus `fields`, and `to_link().to_json()` emits a link with `linkType: 'Asset'`.

`contentful_management.asset.Asset.url(**kwargs)` reads the current locale’s `file.url`; if no URL is present, it returns `''`. Keyword arguments are appended as query parameters, so `asset.url(w=123)` becomes `... ?w=123` without a space. `contentful_management.asset.Asset.process` starts processing for every locale currently present in the asset’s fields by calling the locale-specific file processing endpoint with version headers, then reloads the asset and returns `self`.

Environment-aware entries and assets use `sys.environment.id` when present; if no environment link is present, their `_environment_id` falls back to `'master'`. This affects update, delete, publish, archive, and asset processing URLs.

### Component: Publish and archive lifecycle mixins

`contentful_management.resource.PublishResource` and `contentful_management.resource.ArchiveResource` are supporting mixins shared by `contentful_management.entry.Entry` and `contentful_management.asset.Asset`.

- `contentful_management.resource.PublishResource.publish()` sends a versioned `PUT` to the resource’s `/published` endpoint, reloads from the returned resource, mutates the same object, and returns `self`.
- `contentful_management.resource.PublishResource.unpublish()` sends a versioned `DELETE` to `/published`, performs a fresh reload, and returns `self`.
- `contentful_management.resource.PublishResource.is_published` is true when `sys['published_at']` is present/truthy.
- `contentful_management.resource.PublishResource.is_updated` is false for never-published resources; otherwise it compares sanitized `published_at` and `updated_at` values and is true only when the resource has been updated since publication.
- `contentful_management.resource.ArchiveResource.archive()` sends a versioned `PUT` to `/archived`, performs a fresh reload, and returns `self`.
- `contentful_management.resource.ArchiveResource.unarchive()` sends a versioned `DELETE` to `/archived`, performs a fresh reload, and returns `self`.
- `contentful_management.resource.ArchiveResource.is_archived` is true when `sys['archived_version']` is present/truthy.

The lifecycle methods are in-place operations: callers continue using the same `Entry` or `Asset` object after state changes.

## Content model definition

Content model definition is the environment-scoped layer for managing `ContentType` resources, their field schemas, validation payloads, type coercion helpers, and content-type-bound access to entries, editor interfaces, and snapshots.

### Component: Content type resources and proxies

#### Class: `contentful_management.content_type.ContentType`

**Import Path**: `from contentful_management.content_type import ContentType`

**Signature:**
```python
class ContentType(Resource, PublishResource, EnvironmentAwareResource):
    def __init__(self, item: dict, **kwargs) -> None: ...
    def to_json(self) -> dict: ...
    def entries(self): ...
    def editor_interfaces(self): ...
    def snapshots(self): ...
```

`ContentType` maps CMA content-type JSON to Python attributes: `name`, `description`, `display_field` from `displayField`, and `fields` as `ContentTypeField` objects. Create/update payloads may be plain dictionaries; fetched resources expose field objects. `create_attributes(attributes, previous_object=None)` preserves the shared resource behavior and guarantees a `fields` key, defaulting to `[]` when omitted.

- `str(content_type)` / `repr(content_type)` is exactly `<ContentType[{name}] id='{id}'>`.
- `contentful_management.content_type.ContentType.to_json` returns the inherited `sys` block plus `name`, `description`, `displayField`, and `fields` serialized through each field’s `to_json()`.
- `to_link().to_json()` produces `{'sys': {'type': 'Link', 'linkType': 'ContentType', 'id': <id>}}`.
- `save()` persists changed attributes in place through the shared versioned update flow. Field `defaultValue` data must survive a fetch/save round trip.
- `publish()` reloads the object with published state; after a successful publish `is_published` is true and `published_counter` increases when that field is present. `unpublish()` clears published state via the shared publish resource behavior.

Related accessors bind to the current content type’s `space.id`, `_environment_id`, and `id`:
- `contentful_management.content_type.ContentType.entries()` returns a `ContentTypeEntriesProxy`; its string form is `<ContentTypeEntriesProxy space_id='{space_id}' environment_id='{environment_id}' content_type_id='{content_type_id}'>`. This proxy uses the entries subsystem and must keep entry creation constrained to the content type.
- `contentful_management.content_type.ContentType.editor_interfaces()` returns a `ContentTypeEditorInterfacesProxy` with the same repr shape using class name `ContentTypeEditorInterfacesProxy`.
- `contentful_management.content_type.ContentType.snapshots()` returns a `ContentTypeSnapshotsProxy` with the same repr shape using class name `ContentTypeSnapshotsProxy`; content-type snapshots are read-only, so their `create(...)` and `delete(...)` operations raise `Exception("Not Supported")`.

#### Class: `contentful_management.content_types_proxy.ContentTypesProxy`

**Import Path**: `from contentful_management.content_types_proxy import ContentTypesProxy`

**Signature:**
```python
class ContentTypesProxy(ClientProxy):
    def __init__(self, client, space_id: str, environment_id=None) -> None: ...
    def all_published(self): ...
```

`ContentTypesProxy` is the environment-scoped collection proxy for content types and inherits standard `all(query=None)`, `find(resource_id, query=None, **kwargs)`, `create(resource_id=None, attributes=None)`, and `delete(resource_id, **kwargs)` behavior for `ContentType`.

- `str(proxy)` / `repr(proxy)` is exactly `<ContentTypesProxy space_id='{space_id}' environment_id='{environment_id}'>` when an environment is supplied.
- `contentful_management.content_types_proxy.ContentTypesProxy.all_published()` takes no query argument and GETs the same space/environment scope using the public collection endpoint (`public/content_types`). It returns the built collection of published `ContentType` objects.

#### Class: `contentful_management.content_type_resource_proxy.ContentTypeResourceProxy`

**Import Path**: `from contentful_management.content_type_resource_proxy import ContentTypeResourceProxy`

**Signature:**
```python
class ContentTypeResourceProxy:
    def __init__(self, client, space_id: str, environment_id: str, content_type_id: str) -> None: ...
    def all(self, query=None): ...
    def find(self, resource_id: str, query=None): ...
    def create(self, resource_id=None, attributes=None): ...
    def delete(self, resource_id: str): ...
```

This is the wrapper base for content-type-bound resource proxies. Subclasses must provide the concrete resource-proxy class; instantiating `ContentTypeResourceProxy` directly raises `Exception("Must implement")`. `contentful_management.content_type_resource_proxy.ContentTypeResourceProxy.all`, `contentful_management.content_type_resource_proxy.ContentTypeResourceProxy.find`, `contentful_management.content_type_resource_proxy.ContentTypeResourceProxy.create`, and `contentful_management.content_type_resource_proxy.ContentTypeResourceProxy.delete` forward the CRUD call to the wrapped proxy while preserving the current `content_type_id`.

### Component: Field schema and validations

#### Class: `contentful_management.content_type_field.ContentTypeField`

**Import Path**: `from contentful_management.content_type_field import ContentTypeField`

**Signature:**
```python
class ContentTypeField:
    def __init__(self, field_data: dict) -> None: ...
    def to_json(self) -> dict: ...
    def coerce(self, value): ...
```

`ContentTypeField` represents one field definition. It stores `name`, `type`, `link_type` from `linkType`, `items`, booleans `localized`, `omitted`, `required`, and `disabled` defaulting to `False`, `validations` defaulting to `[]`, optional `default_value` from `defaultValue`, and `allowedResources` when present on fetched `ResourceLink` fields. The Python attribute `id` is snake_case, while serialized `id` preserves the original field ID casing from the input payload.

- `str(field)` / `repr(field)` is exactly `<ContentTypeField[{name}] id='{snake_case_id}' type='{type}'>`.
- `contentful_management.content_type_field.ContentTypeField.to_json()` returns `name`, `id`, `type`, `localized`, `omitted`, `required`, `disabled`, and `validations`; adds `defaultValue` only when present; adds `items` only for `type == 'Array'`; and adds `linkType` only for `type == 'Link'`. `allowedResources` is exposed on the object but is not part of this documented serialization shape.
- `contentful_management.content_type_field.ContentTypeField.coerce(value)` uses the field `type` to select the matching coercion class, such as `SymbolField`, `ArrayField`, or `ResourceLinkField`. Unsupported field types fail during coercer selection rather than silently returning the value.

#### Class: `contentful_management.content_type_field_validation.ContentTypeFieldValidation`

**Import Path**: `from contentful_management.content_type_field_validation import ContentTypeFieldValidation`

**Signature:**
```python
class ContentTypeFieldValidation:
    def __init__(self, validation_data: dict) -> None: ...
    def to_json(self) -> dict: ...
```

Validation keys are available as snake_case attributes and serialize back to camelCase keys. `contentful_management.content_type_field_validation.ContentTypeFieldValidation.to_json` returns all stored validation keys and values. Reading an unknown attribute raises an attribute error/exception. Assigning an arbitrary attribute, such as `validation.foo = 'bar'`, stores that validation key and includes it in subsequent `to_json()` output. `repr` joins stored keys as `key='value'`; for `{'size': {'min': 3}}`, the exact string is `<ContentTypeFieldValidation size='{'min': 3}'>`.

### Component: Field coercion types

**Import Path**: `from contentful_management.content_type_field_types import BasicField, SymbolField, IntegerField, NumberField, DateField, BooleanField, ArrayField, ObjectField, LocationField, RichTextField`

The same module also exposes `TextField`, `LinkField`, and `ResourceLinkField` for schema types that share string/no-op coercion behavior.

**Shared signature:**
```python
class BasicField:
    def __init__(self, items=None) -> None: ...
    def coerce(self, value): ...
```

- `contentful_management.content_type_field_types.BasicField` / `contentful_management.content_type_field_types.BasicField.coerce(value)` returns `value` unchanged; `repr(BasicField())` is `<BasicField>`.
- `contentful_management.content_type_field_types.SymbolField` / `contentful_management.content_type_field_types.SymbolField.coerce(value)` returns a text string representation, e.g. `123 -> '123'`, and preserves unicode characters. `TextField` follows the same contract.
- `contentful_management.content_type_field_types.IntegerField` / `contentful_management.content_type_field_types.IntegerField.coerce(value)` returns `int(value)` or `None` for `None`; `123`, `123.0`, and `'123'` become `123`, while non-numeric input raises an exception.
- `contentful_management.content_type_field_types.NumberField` / `contentful_management.content_type_field_types.NumberField.coerce(value)` returns `float(value)` or `None` for `None`; `123`, `123.0`, and `'123'` become `123.0`, while non-numeric input raises an exception.
- `contentful_management.content_type_field_types.DateField` / `contentful_management.content_type_field_types.DateField.coerce(value)` parses ISO-8601-like text into a `datetime`; `'2016-05-05'` becomes `datetime(2016, 5, 5)`, and invalid date text raises an exception.
- `contentful_management.content_type_field_types.BooleanField` / `contentful_management.content_type_field_types.BooleanField.coerce(value)` returns `bool(value)`.
- `contentful_management.content_type_field_types.ArrayField` has constructor signature `ArrayField(items=None)`. It selects an item coercer from `items['type']`; unsupported item types raise during construction. `contentful_management.content_type_field_types.ArrayField.coerce(value)` coerces each element in order and returns a new list. Non-iterable input raises. Link arrays such as `{'type': 'Link', 'linkType': 'Entry'}` leave each element unchanged.
- `contentful_management.content_type_field_types.ObjectField` / `contentful_management.content_type_field_types.ObjectField.coerce(value)` returns a plain JSON-compatible round trip of the value.
- `contentful_management.content_type_field_types.LocationField` / `contentful_management.content_type_field_types.LocationField.coerce(value)` accepts mappings with either `lat`/`lon` or `latitude`/`longitude` and returns `{'lat': float(...), 'lon': float(...)}`. Non-mapping or otherwise invalid input raises.
- `contentful_management.content_type_field_types.RichTextField` / `contentful_management.content_type_field_types.RichTextField.coerce(value)` returns the rich-text object unchanged.
- Link and resource-link coercers are no-op placeholders used so linked field schemas can be represented without value transformation.

## Localization and tagging

Localization and tagging are environment-scoped workflows: locales define the language configuration for an environment, while tags are managed as reusable environment resources and then attached to entries or assets through metadata links.

### Component: Locale resources and locale collections

#### Class: `contentful_management.locale.Locale`

**Import Path**: `from contentful_management.locale import Locale`
**Also exported**: `from contentful_management import Locale`

**Signature:**
```python
class Locale(Resource, EnvironmentAwareResource):
    def __init__(self, item: dict, **kwargs): ...
    @classmethod
    def update_attributes_map(cls) -> dict: ...
    def to_json(self) -> dict: ...
```

`contentful_management.locale.Locale` represents one CMA locale. It is hydrated from a payload with a `sys` object and stores these public attributes:

- `code`, default `''`
- `name`, default `''`
- `fallback_code`, read from `fallbackCode`, default `''`; callers may still explicitly send `None` in create/update payloads
- `default`, read from `default`, default `False`
- `optional`, default `True`
- `content_delivery_api`, read from `contentDeliveryApi`, default `True`
- `content_management_api`, read from `contentManagementApi`, default `True`

`repr(locale)` and `str(locale)` must be exactly:
```text
<Locale[{name}] code='{code}' default={default}>
```

`contentful_management.locale.Locale.update_attributes_map()` returns the preservation map used by inherited `update()` / `save()` refresh behavior:
```python
{
    'code': '',
    'name': '',
    'fallback_code': '',
    'default': False,
    'optional': True,
    'content_delivery_api': True,
    'content_management_api': True,
}
```

##### `contentful_management.locale.Locale.to_json`

**Signature:**
```python
def to_json(self) -> dict: ...
```

Returns the inherited serialized `sys` block plus exactly these locale fields:

- `code`
- `name`
- `fallbackCode`
- `optional`
- `contentDeliveryApi`
- `contentManagementApi`

The `default` attribute remains available on the Python object and in the update preservation map, but `contentful_management.locale.Locale.to_json` does not add a top-level `default` key. `Locale.to_link().to_json()` follows the shared link contract and produces `{'sys': {'type': 'Link', 'linkType': 'Locale', 'id': locale.id}}`. `Locale` also uses the inherited resource lifecycle: `save()`, `update(attributes=None)`, `reload(result=None)`, and instance `delete()` operate against the environment-aware locale URL.

#### Class: `contentful_management.locales_proxy.LocalesProxy`

**Import Path**: `from contentful_management.locales_proxy import LocalesProxy`

**Signature:**
```python
class LocalesProxy(ClientProxy):
    def __init__(self, client, space_id, environment_id=None): ...
    def create(self, attributes=None, **kwargs): ...
```

`contentful_management.locales_proxy.LocalesProxy` is returned by `client.locales(space_id, environment_id)`. It targets locale endpoints under `spaces/{space_id}/environments/{environment_id}/locales` when an environment id is supplied. `environment.locales()` returns the environment-bound wrapper for the same locale operations.

Supported collection methods are inherited from the shared proxy: `all(query=None)`, `find(resource_id, query=None, **kwargs)`, and `delete(resource_id, **kwargs)`. `create(attributes=None, **kwargs)` is locale-specific: it always creates without an explicit resource id and therefore uses the POST branch of the shared proxy, sending the supplied attributes as the locale body. Looking up a missing locale raises `contentful_management.errors.NotFoundError` through normal client error handling.

### Component: Tag resources and metadata tagging

#### Class: `contentful_management.tag.Tag`

**Import Path**: `from contentful_management.tag import Tag`

**Signature:**
```python
class Tag(Resource):
    def __init__(self, item: dict, **kwargs): ...
    def delete(self): ...
```

`contentful_management.tag.Tag` represents a CMA tag. It stores `name` from the payload, defaulting to `''`. Tag visibility is not promoted to a separate attribute; when present it remains available as `tag.sys['visibility']`.

`repr(tag)` and `str(tag)` must be exactly:
```text
<Tag id='{id}' name='{name}'>
```
where `{id}` is `tag.sys.get('id', '')`.

Tags use inherited `Resource.update(attributes=None)` for mutation; for example, `tag.update({'name': 'New Name'})` persists a new name using the current `x-contentful-version` header and refreshes the object from the returned resource. `save()` is inherited as the no-argument update path for the current serialized resource state.

##### `contentful_management.tag.Tag.delete`

**Signature:**
```python
def delete(self): ...
```

Deletes the current tag resource and returns the raw result from the client delete call. Unlike the generic proxy deletion path, instance deletion includes version headers from the current `sys['version']` value (`x-contentful-version`). The delete target is built from the tag resource’s space and id using the tag resource base URL.

#### Class: `contentful_management.tags_proxy.TagsProxy`

**Import Path**: `from contentful_management.tags_proxy import TagsProxy`

**Signature:**
```python
class TagsProxy(ClientProxy):
    def __init__(self, client, space_id, environment_id=None): ...
```

`contentful_management.tags_proxy.TagsProxy` is returned by `client.tags(space_id, environment_id)` and otherwise has no custom behavior beyond using `Tag` as its resource class. Its collection/fetch/create URLs are environment-scoped when an environment id is supplied: `spaces/{space_id}/environments/{environment_id}/tags/{resource_id}`.

It inherits `all(query=None)`, `find(resource_id, query=None, **kwargs)`, `create(resource_id=None, attributes=None)`, and `delete(resource_id, **kwargs)`. Public tag creation must support the explicit-id form:
```python
client.tags(space_id, environment_id).create('tag_id', {'name': 'My Tag'})
```
which uses the shared proxy PUT branch. Including `{'sys': {'visibility': 'public'}}` in the create attributes requests a public tag; omitting visibility allows the API response to expose the resulting visibility, commonly `tag.sys['visibility'] == 'private'`.

### Component: Applying tags to entries and assets

Tag attachment is done through entry/asset metadata, not by calling methods on `Tag`. Entry and asset create/update payloads may include `_metadata`:

```python
{
    '_metadata': {
        'tags': [
            {'sys': {'type': 'Link', 'linkType': 'Tag', 'id': 'icon'}}
        ]
    }
}
```

The serialized request body uses the CMA field name `metadata`. On fetched entries and assets, metadata is exposed as `resource._metadata`; if no metadata is present it is `{}`, and `resource._metadata['tags']` is a list when tags are present. Each tag item behaves as the SDK’s generic `Link` object and serializes back to `{'sys': {'type': 'Link', 'linkType': 'Tag', 'id': tag_id}}`. Removing all tags is represented by sending `{'_metadata': {'tags': []}}` in an update payload.

## Access control and API credentials

This SDK area manages space-scoped access control and credentials (`SpaceMembership`, `Role`, delivery API keys, preview API keys) plus user-scoped personal access tokens. Space-scoped resources use `spaces/{space_id}/...` collection proxies; personal access tokens use the fixed `users/me/access_tokens` family and are reached from the client without a space id.

### Component: Space memberships

#### Class: `contentful_management.space_membership.SpaceMembership`
**Import Path**: `from contentful_management.space_membership import SpaceMembership`

```python
class SpaceMembership(Resource):
    def __init__(self, item: dict, **kwargs)
    def to_json(self) -> dict
```

Represents membership of a user in a space.

**Attributes**
- `admin`: boolean from `item['admin']`, default `False`.
- `roles`: the raw list from the payload, default `[]`. Do not coerce membership role entries to `Link` objects; `contentful_management.space_membership.SpaceMembership.to_json` preserves the raw list shape.
- `user`: raw user link payload or `None`; this is readable state but is not serialized by `to_json()`.

**Serialization and lifecycle**
- `contentful_management.space_membership.SpaceMembership.to_json()` returns the inherited `sys` block plus only `admin` and `roles`.
- `to_link()` uses the inherited resource contract and produces a `SpaceMembership` link.
- `save()` / `update(...)` use the serialized `admin` and `roles` values with the inherited versioned update flow; `delete()` deletes the membership resource.
- `str(membership)` / `repr(membership)` is exactly `<SpaceMembership id='{id}' admin={admin}>`.

#### Proxy: space memberships collection
**Import Path**: `from contentful_management.space_memberships_proxy import SpaceMembershipsProxy`

```python
class SpaceMembershipsProxy(ClientProxy):
    def __init__(self, client, space_id: str, environment_id=None)
    def create(self, attributes: dict = None, **kwargs)
```

`SpaceMembershipsProxy` is returned by `client.memberships(space_id)` and targets `spaces/{space_id}/space_memberships/{id}`. `all(query=None)`, `find(resource_id, query=None, **kwargs)`, and `delete(resource_id, **kwargs)` are inherited from `ClientProxy`. `create(attributes=None, **kwargs)` is POST-only and accepts membership creation attributes such as `email`, `admin`, and raw `roles`; it returns a `SpaceMembership`. Its string form follows the shared proxy format: `<SpaceMembershipsProxy space_id='{space_id}'>`.

### Component: Roles

#### Class: `contentful_management.role.Role`
**Import Path**: `from contentful_management.role import Role` (also re-exported as `from contentful_management import Role`)

```python
class Role(Resource):
    def __init__(self, item: dict, **kwargs)
    def to_json(self) -> dict
```

`Role` represents a space role under `spaces/{space_id}/roles/{id}`.

**Attributes and serialization**
- Attributes: `name` (`''` default), `description` (`''`), `permissions` (`{}`), and `policies` (`[]`).
- `contentful_management.role.Role.to_json()` returns inherited `sys` plus `name`, `description`, `permissions`, and `policies`.
- `save()` / `update(...)` preserve and write those same four fields through the inherited update flow.
- `to_link()` produces a `Role` link.
- `str(role)` / `repr(role)` is exactly `<Role[{name}] id='{id}'>`.

#### Proxy: `contentful_management.roles_proxy.RolesProxy`
**Import Path**: `from contentful_management.roles_proxy import RolesProxy`

```python
class RolesProxy(ClientProxy):
    def __init__(self, client, space_id: str, environment_id=None)
    def create(self, attributes: dict = None, **kwargs)
```

`RolesProxy` is returned by `client.roles(space_id)` and targets `spaces/{space_id}/roles/{id}`. Its `_resource_class` is `Role`. `create(attributes=None, **kwargs)` is POST-only, so callers pass only the role attribute dictionary. `all()`, `find(resource_id, ...)`, and `delete(resource_id, ...)` are inherited. Its string form is `<RolesProxy space_id='{space_id}'>`. The exact qualified name `contentful_management.roles_proxy.RolesProxy` identifies this role collection proxy.

### Component: Delivery API keys and linked preview keys

#### Class: `contentful_management.api_key.ApiKey`
**Import Path**: `from contentful_management.api_key import ApiKey` (also re-exported as `from contentful_management import ApiKey`)

```python
class ApiKey(Resource):
    def __init__(self, item: dict, **kwargs)
    @classmethod
    def create_attributes(cls, attributes: dict, previous_object=None) -> dict
    def preview_api_key(self)
    def to_json(self) -> dict
```

`ApiKey` models a delivery API key under `spaces/{space_id}/api_keys/{id}`.

**Attributes and representation**
- `name`, `description`, and `access_token` from API field `accessToken`, each defaulting to `''`.
- `policies`, default `[]`, is readable state but is not written by API-key create/update payloads.
- `environments`: list of `Link` objects built from the `environments` payload. Empty `environments` in create payloads means no environment restriction is sent by the SDK.
- A linked preview key is read from payload field `preview_api_key` when present.
- `str(api_key)` / `repr(api_key)` is exactly `<ApiKey[{name}] id='{id}' access_token='{access_token}'>`.

**Serialization and create/update payloads**
- `contentful_management.api_key.ApiKey.to_json()` returns inherited `sys` plus `name`, `description`, `accessToken`, and `environments` as each environment link’s JSON.
- It does not include `policies` and does not include preview-key linkage.
- `create_attributes(...)` and inherited `save()`/`update(...)` use only `name`, `description`, and `environments`; when creating without `environments`, the value defaults to `[]`, and when updating an existing object the current environment links are preserved unless overridden.
- `to_link()` produces an `ApiKey` link.

**Linked preview resolution**
- `contentful_management.api_key.ApiKey.preview_api_key(self)` uses the stored `preview_api_key` link and the current space id to fetch the linked `contentful_management.preview_api_key.PreviewApiKey`.
- Call this only on API-key payloads that include a preview-key link; the method does not synthesize a key when the link is absent.

#### Proxy: API key collection
**Import Path**: `from contentful_management.api_keys_proxy import ApiKeysProxy`

```python
class ApiKeysProxy(ClientProxy):
    def __init__(self, client, space_id: str, environment_id=None)
    def create(self, attributes: dict = None, **kwargs)
```

`ApiKeysProxy` is returned by `client.api_keys(space_id)` and targets `spaces/{space_id}/api_keys/{id}`. `create(attributes=None, **kwargs)` is POST-only and returns an `ApiKey`. `all()`, `find(resource_id, ...)`, and `delete(resource_id, ...)` are inherited. `str(proxy)` / `repr(proxy)` is `<ApiKeysProxy space_id='{space_id}'>`.

### Component: Preview API keys

#### Class: `contentful_management.preview_api_key.PreviewApiKey`
**Import Path**: `from contentful_management.preview_api_key import PreviewApiKey` (also re-exported as `from contentful_management import PreviewApiKey`)

```python
class PreviewApiKey(Resource):
    def __init__(self, item: dict, **kwargs)
```

`PreviewApiKey` is the fetched preview counterpart to a delivery `ApiKey`, under `spaces/{space_id}/preview_api_keys/{id}`. It exposes `name`, `description`, `access_token` from `accessToken`, and `environments` as `Link` objects. It has no ability-specific `to_json()` override; inherited resource serialization applies if called. `str(preview_key)` / `repr(preview_key)` is exactly `<PreviewApiKey[{name}] id='{id}' access_token='{access_token}'>`.

#### Proxy: preview API key collection
**Import Path**: `from contentful_management.preview_api_keys_proxy import PreviewApiKeysProxy`

```python
class PreviewApiKeysProxy(ClientProxy):
    def __init__(self, client, space_id: str, environment_id=None)
    def create(*args, **kwargs)
    def delete(*args, **kwargs)
```

`PreviewApiKeysProxy` is returned by `client.preview_api_keys(space_id)` and targets `spaces/{space_id}/preview_api_keys/{id}`. It supports inherited `all(query=None)` and `find(resource_id, query=None, **kwargs)`. Creation and deletion are intentionally unsupported: both `create(...)` and `delete(...)` raise `Exception("Not Supported")`. Its string form is `<PreviewApiKeysProxy space_id='{space_id}'>`.

### Component: Personal access tokens

#### Class: `contentful_management.personal_access_token.PersonalAccessToken`
**Import Path**: `from contentful_management.personal_access_token import PersonalAccessToken`

```python
class PersonalAccessToken(Resource):
    def __init__(self, item: dict, **kwargs)
    @classmethod
    def base_url(cls, resource_id=None, **kwargs) -> str
    @property
    def is_revoked(self) -> bool
```

Represents a user-scoped management token. `PersonalAccessToken.base_url(resource_id=None, **kwargs)` returns `users/me/access_tokens/{resource_id_or_empty}`.

**Attributes and representation**
- `name`, default `''`.
- `scopes`, default `[]`.
- `token`, default `''`; omitted token values are falsey.
- `revoked_at`: parsed from `revokedAt` when possible, otherwise `None`.
- `contentful_management.personal_access_token.PersonalAccessToken.is_revoked` returns `bool(self.revoked_at)`.
- `str(token)` / `repr(token)` is exactly `<PersonalAccessToken[{name}] id='{id}' scopes=[{quoted_scopes}] revoked={bool}>`, where scopes are rendered as comma-separated single-quoted strings, e.g. `['content_management_manage', 'content_management_read']`.

#### Proxy: `contentful_management.personal_access_tokens_proxy.PersonalAccessTokensProxy`
**Import Path**: `from contentful_management.personal_access_tokens_proxy import PersonalAccessTokensProxy`

```python
class PersonalAccessTokensProxy(ClientProxy):
    def __init__(self, client)
    def create(self, attributes: dict)
    def delete(self, token_id, *args, **kwargs)
    def revoke(self, token_id, *args, **kwargs)
```

`PersonalAccessTokensProxy` is returned by `client.personal_access_tokens()` and is not space-scoped. `str(proxy)` / `repr(proxy)` is exactly `<PersonalAccessTokensProxy>`. It uses `PersonalAccessToken.base_url(...)` directly, so inherited `all(query=None)` and `find(resource_id, query=None, **kwargs)` operate on `users/me/access_tokens` rather than a space URL.

`create(attributes)` is POST-based and accepts payloads such as `{'name': 'My API Key', 'scopes': ['content_management_manage']}`. `delete(token_id, ...)` revokes the token by issuing a PUT to `users/me/access_tokens/{token_id}/revoked` with no request body; it does not perform HTTP DELETE. `revoke(token_id, ...)` is an alias for `delete(token_id, ...)` and returns the revoked `PersonalAccessToken` object.

### Component: Convenience entry points

Client-level entry points return the concrete collection proxies above: `client.memberships(space_id)`, `client.roles(space_id)`, `client.api_keys(space_id)`, `client.preview_api_keys(space_id)`, and `client.personal_access_tokens()`. A fetched `Space` also exposes `roles()`, `api_keys()`, `preview_api_keys()`, and `memberships()` as space-bound convenience wrappers over the same underlying collection behavior; those wrappers should preserve the owning space id and delegate the same CRUD/read-only restrictions described here.

## Webhooks and delivery monitoring

This SDK area manages space webhook definitions and exposes delivery monitoring for each webhook through call-history and health-summary resources. Entry points are `client.webhooks(space_id)`, `Space.webhooks()`, `client.webhook_calls(space_id, webhook_id)`, `client.webhook_health(space_id, webhook_id)`, and the instance methods on `contentful_management.webhook.Webhook`.

### Component: Webhook definition resources

#### Class: `contentful_management.webhook.Webhook`

**Import Path**: primary `from contentful_management.webhook import Webhook`; package export also supports `from contentful_management import Webhook`.

**Signature:**
```python
class Webhook(Resource):
    def __init__(self, item: dict, **kwargs) -> None: ...
    def calls(self): ...
    def health(self): ...
    def to_json(self) -> dict: ...
```

A webhook definition stores `name`, `url`, `topics`, `http_basic_username` from `httpBasicUsername`, `headers`, `filters`, and `transformation`. Defaults when fields are absent are: `name=''`, `url=''`, `topics=[]`, `http_basic_username=''`, `headers=[]`, `filters=[]`, and `transformation={}`. `headers` defaults to a list and is serialized unchanged.

Creation/update payload construction requires `topics`; omitting it from create attributes raises `Exception("Topics ('topics') must be provided for this operation.")`. `filters` and `transformation` are accepted and preserved unchanged.

**Methods and representation:**
- `contentful_management.webhook.Webhook.calls()` returns a `contentful_management.webhook_webhooks_call_proxy.WebhookWebhooksCallProxy` bound to `self.sys['space'].id` and `self.sys['id']`.
- `contentful_management.webhook.Webhook.health()` returns a `contentful_management.webhook_webhooks_health_proxy.WebhookWebhooksHealthProxy` bound to the same identifiers.
- `contentful_management.webhook.Webhook.to_json()` returns the shared resource `sys` block plus `name`, `url`, `topics`, `httpBasicUsername`, and `headers` every time, even when those values are empty. It includes `filters` only when non-empty/truthy and `transformation` only when non-empty/truthy.
- `repr(webhook)` / `str(webhook)` is exactly `<Webhook[{name}] id='{id}'>`.

The concrete definition collection proxy is `contentful_management.webhooks_proxy.WebhooksProxy`, returned by `client.webhooks(space_id)` and by the space-level convenience wrapper. It uses `Webhook` resources, supports collection `all(query=None)`, `find(resource_id, query=None, **kwargs)`, `delete(resource_id, **kwargs)`, and has a POST-only `create(attributes=None, **kwargs)` override: callers pass only an attributes dict, not an explicit webhook ID. In non-raw mode, `all()` returns an `Array` of `Webhook`, `find()`/`create()` return a `Webhook`, and `delete()` returns the client delete result.

### Component: Shared webhook-bound monitoring wrapper

#### Class: `contentful_management.webhook_resource_proxy.WebhookResourceProxy`

**Import Path**: primary tested re-export `from contentful_management.webhook_webhooks_call_proxy import WebhookResourceProxy`; also importable as `from contentful_management.webhook_resource_proxy import WebhookResourceProxy`.

**Signature:**
```python
class WebhookResourceProxy(object):
    def __init__(self, client, space_id, webhook_id) -> None: ...
    def all(self, query=None): ...
    def find(self, resource_id, query=None): ...
    def create(self, resource_id=None, attributes=None): ...
    def delete(self, resource_id): ...
```

`WebhookResourceProxy` is the base wrapper used by webhook-instance monitoring proxies. Direct construction is invalid because subclasses must supply the underlying resource proxy class; constructing the base class raises `Exception("Must implement")`.

Delegation contracts:
- `contentful_management.webhook_resource_proxy.WebhookResourceProxy.all(query=None)` delegates to the wrapped proxy and returns that result.
- `contentful_management.webhook_resource_proxy.WebhookResourceProxy.find(resource_id, query=None)` delegates to the wrapped proxy and returns that result.
- `contentful_management.webhook_resource_proxy.WebhookResourceProxy.create(...)` and `contentful_management.webhook_resource_proxy.WebhookResourceProxy.delete(...)` always raise `Exception("Not Supported")`.
- Wrapper `repr` format is `<{ClassName} space_id='{space_id}' webhook_id='{webhook_id}'>`.

### Component: Webhook call history

#### Class: `contentful_management.webhook_call.WebhookCall`

**Import Path**: `from contentful_management.webhook_call import WebhookCall`

**Signature:**
```python
class WebhookCall(Resource):
    def __init__(self, item: dict, **kwargs) -> None: ...
    @classmethod
    def base_url(cls, space_id, webhook_id, resource_id=None) -> str: ...
```

Represents a read-only delivery attempt. Public fields are `request`, `response`, `status_code`, `errors`, `event_type`, `url`, `request_at`, and `response_at`, with defaults `request={}`, `response={}`, `status_code=-1`, `errors=[]`, `event_type=''`, `url=''`. `requestAt` and `responseAt` are parsed to `datetime` objects when possible; missing or unparsable values become `''`. `base_url(...)` is `spaces/{space_id}/webhooks/{webhook_id}/calls/{resource_id_or_empty}`.

`repr(call)` / `str(call)` is exactly `<WebhookCall[{status_code}] id='{id}' url='{url}' request_at='{request_at}' response_at='{response_at}'>`, where parsed datetimes are rendered with `.isoformat()` and non-datetime dates render as `N/A`. If `request_at` is not a datetime, both displayed date fields are `N/A`.

#### Class: `contentful_management.webhooks_call_proxy.WebhooksCallProxy`

**Import Path**: `from contentful_management.webhooks_call_proxy import WebhooksCallProxy`

**Signature:**
```python
class WebhooksCallProxy(ClientProxy):
    def __init__(self, client, space_id, webhook_id) -> None: ...
    def create(self, *args, **kwargs): ...
    def delete(self, *args, **kwargs): ...
```

Client-level call-history proxy. It stores `webhook_id`, targets the `WebhookCall.base_url(...)` path, and has `repr(proxy)` exactly `<WebhooksCallProxy space_id='{space_id}' webhook_id='{webhook_id}'>`. Inherited `all(query=None)` returns an `Array` of `WebhookCall`; inherited `find(resource_id, query=None)` returns one `WebhookCall`. `create(...)` and `delete(...)` always raise `Exception("Not Supported")`.

#### Class: `contentful_management.webhook_webhooks_call_proxy.WebhookWebhooksCallProxy`

**Import Path**: `from contentful_management.webhook_webhooks_call_proxy import WebhookWebhooksCallProxy`

**Signature:**
```python
class WebhookWebhooksCallProxy(WebhookResourceProxy):
    def __init__(self, client, space_id, webhook_id) -> None: ...
```

Webhook-instance wrapper returned by `contentful_management.webhook.Webhook.calls`. It wraps `WebhooksCallProxy`; `all(query=None)` returns an `Array` of `WebhookCall`, `find(resource_id, query=None)` returns one `WebhookCall`, and inherited `create`/`delete` raise `Exception("Not Supported")`. Its string form is `<WebhookWebhooksCallProxy space_id='{space_id}' webhook_id='{webhook_id}'>`.

### Component: Webhook health summaries

#### Class: `contentful_management.webhook_health.WebhookHealth`

**Import Path**: `from contentful_management.webhook_health import WebhookHealth`

**Signature:**
```python
class WebhookHealth(Resource):
    def __init__(self, item: dict, **kwargs) -> None: ...
    @classmethod
    def base_url(cls, space_id, webhook_id, **kwargs) -> str: ...
    @property
    def webhook_id(self): ...
```

Represents a read-only aggregate health summary. It stores `calls = item.get('calls', {})`, `total = calls.get('total', 0)`, and `healthy = calls.get('healthy', 0)`. `base_url(...)` is `spaces/{space_id}/webhooks/{webhook_id}/health`. The `webhook_id` property reads `self.sys['created_by'].sys['id']`; this depends on the shared `Resource` behavior that normalizes `createdBy` to `created_by` and hydrates link values.

`repr(health)` / `str(health)` is exactly `<WebhookHealth[{webhook_id}] total={total} healthy={healthy}>`.

#### Class: `contentful_management.webhooks_health_proxy.WebhooksHealthProxy`

**Import Path**: `from contentful_management.webhooks_health_proxy import WebhooksHealthProxy`

**Signature:**
```python
class WebhooksHealthProxy(ClientProxy):
    def __init__(self, client, space_id, webhook_id) -> None: ...
    def find(self, *args, **kwargs): ...
    def create(self, *args, **kwargs): ...
    def delete(self, *args, **kwargs): ...
```

Client-level health proxy. It represents a singular endpoint: `all()` returns one `WebhookHealth`, not an array. `find(*args, **kwargs)` accepts and ignores any arguments and returns `all()`. `create(...)` and `delete(...)` always raise `Exception("Not Supported")`. Its string form is `<WebhooksHealthProxy space_id='{space_id}' webhook_id='{webhook_id}'>`.

#### Class: `contentful_management.webhook_webhooks_health_proxy.WebhookWebhooksHealthProxy`

**Import Path**: `from contentful_management.webhook_webhooks_health_proxy import WebhookWebhooksHealthProxy`

**Signature:**
```python
class WebhookWebhooksHealthProxy(WebhookResourceProxy):
    def __init__(self, client, space_id, webhook_id) -> None: ...
    def find(self, *args, **kwargs): ...
```

Webhook-instance wrapper returned by `contentful_management.webhook.Webhook.health`. It wraps `WebhooksHealthProxy`; `all()` returns one `WebhookHealth`, and `contentful_management.webhook_webhooks_health_proxy.WebhookWebhooksHealthProxy.find(*args, **kwargs)` accepts and ignores arguments and returns `self.all()`. Inherited `create` and `delete` raise `Exception("Not Supported")`. Its string form is `<WebhookWebhooksHealthProxy space_id='{space_id}' webhook_id='{webhook_id}'>`.

## UI extensions and editor configuration

This SDK customizes the Contentful web app through environment-scoped UI extensions and the singleton editor interface attached to each content type. Entry points are `client.ui_extensions(space_id, environment_id)` / `environment.ui_extensions()` for extensions, and `client.editor_interfaces(space_id, environment_id, content_type_id)` / `content_type.editor_interfaces()` for editor controls.

### Component: Environment UI extensions

#### Class: `contentful_management.ui_extension.UIExtension`

**Import Path**: `from contentful_management.ui_extension import UIExtension`

**Signature:**
```python
class UIExtension(Resource, EnvironmentAwareResource):
    def __init__(self, item: dict, **kwargs) -> None
    @property
    def name(self)
    @name.setter
    def name(self, value) -> None
    @property
    def field_types(self)
    @field_types.setter
    def field_types(self, value) -> None
    @property
    def sidebar(self)
    @sidebar.setter
    def sidebar(self, value) -> None
    @property
    def parameters(self)
    @parameters.setter
    def parameters(self, value) -> None
    @property
    def source(self)
    @source.setter
    def source(self, value: str) -> None
    def to_json(self) -> dict
```

`contentful_management.ui_extension.UIExtension` represents one CMA resource whose `sys.type` is `Extension`. Construction stores `item.get('extension', {})` as `extension`; property edits update that nested dictionary without mutating the original input payload.

**Properties and serialization:**
- `contentful_management.ui_extension.UIExtension.name` reads/writes `extension['name']`, defaulting to `''`.
- `contentful_management.ui_extension.UIExtension.field_types` reads/writes `extension['fieldTypes']`, defaulting to `[]`.
- `contentful_management.ui_extension.UIExtension.sidebar` reads/writes `extension['sidebar']`, defaulting to `False`.
- `contentful_management.ui_extension.UIExtension.parameters` reads/writes `extension['parameters']`, defaulting to `{}`. Parameter schemas are preserved unchanged, including `installation` and `instance` lists.
- `contentful_management.ui_extension.UIExtension.source` returns `extension['src']` if truthy, otherwise `extension['srcdoc']`, otherwise `''`. Setting it writes to `src` only when the new string starts with the literal prefix `'http'`; otherwise it writes to `srcdoc`. The alternate key is not cleared.
- `contentful_management.ui_extension.UIExtension.to_json()` returns the inherited `sys` block plus `{'extension': self.extension}`. The `extension` payload preserves keys such as `name`, `src`, `srcdoc`, `fieldTypes`, `sidebar`, and `parameters`.
- `to_link().to_json()` uses link type `Extension`, e.g. `{'sys': {'type': 'Link', 'linkType': 'Extension', 'id': extension_id}}`.

**Routing and lifecycle:**
`UIExtension.base_url(space_id, resource_id=None, environment_id=None)` follows the environment-aware resource URL convention: `spaces/{space_id}/extensions/{resource_id}` without an environment and `spaces/{space_id}/environments/{environment_id}/extensions/{resource_id}` with one. Fetched instances support inherited `save()`, `update(...)`, `reload()`, and `delete()`; persistence uses the current space, extension ID, and environment ID.

**String form:**
`repr(ui_extension)` / `str(ui_extension)` is exactly:
```text
<UIExtension[{name}] id='{id}' field_types=['Symbol', 'Text']>
```
The `field_types` display is built from each `fieldTypes` item’s `type` value, quoted and comma-separated; an empty list renders as `field_types=[]`.

#### Class: `contentful_management.ui_extensions_proxy.UIExtensionsProxy`

**Import Path**: `from contentful_management.ui_extensions_proxy import UIExtensionsProxy`

**Signature:**
```python
class UIExtensionsProxy(ClientProxy):
    def __init__(self, client, space_id, environment_id=None)
```

`contentful_management.ui_extensions_proxy.UIExtensionsProxy` is the environment-scoped proxy returned by `Client.ui_extensions(...)`; `Environment.ui_extensions()` returns an environment wrapper that delegates to the same extension proxy behavior. Its resource class is `UIExtension`.

It inherits generic proxy operations:
- `all(query=None)` returns an array of `UIExtension` resources.
- `find(resource_id, query=None, **kwargs)` returns one `UIExtension` or raises the normal mapped HTTP error, such as `NotFoundError`.
- `create(resource_id=None, attributes=None)` uses POST when `resource_id` is falsy and PUT when an explicit ID is supplied. Explicit-ID creation with an `attributes` payload shaped as `{'extension': {...}}` is supported.
- `delete(resource_id, **kwargs)` deletes by extension ID.

`repr(proxy)` / `str(proxy)` is inherited from `ClientProxy`; with an environment it is exactly `<UIExtensionsProxy space_id='{space_id}' environment_id='{environment_id}'>`, and without an environment it omits the environment segment.

### Component: Content type editor interfaces

#### Class: `contentful_management.editor_interface.EditorInterface`

**Import Path**: primary `from contentful_management.editor_interface import EditorInterface`; also re-exported as `from contentful_management import EditorInterface`.

**Signature:**
```python
class EditorInterface(Resource, EnvironmentAwareResource):
    def __init__(self, item: dict, **kwargs) -> None
    @classmethod
    def base_url(cls, space_id, content_type_id, environment_id=None, **kwargs) -> str
    def to_json(self) -> dict
```

`contentful_management.editor_interface.EditorInterface` represents the singleton editor interface for a content type. It stores `controls = item.get('controls', [])`, where each control is preserved as a dict such as `{'widgetId': 'singleLine', 'fieldId': 'name', 'settings': {}}`.

**URL and persistence contract:**
`base_url(...)` returns `spaces/{space_id}/content_types/{content_type_id}/editor_interface` when `environment_id is None`, otherwise `spaces/{space_id}/environments/{environment_id}/content_types/{content_type_id}/editor_interface`. `save()` / `update(...)` route to this same singular `/editor_interface` endpoint using the resource’s linked `space.id`, linked `content_type.id`, and environment ID. Updates preserve the current `controls` list when a returned resource omits it.

**Serialization and string form:**
- `contentful_management.editor_interface.EditorInterface.to_json()` returns `{'sys': ..., 'controls': self.controls}`.
- `repr(editor_interface)` / `str(editor_interface)` is exactly `<EditorInterface id='{id}'>`; the default interface commonly renders as `<EditorInterface id='default'>`.

#### Class: `contentful_management.editor_interfaces_proxy.EditorInterfacesProxy`

**Import Path**: `from contentful_management.editor_interfaces_proxy import EditorInterfacesProxy`

**Signature:**
```python
class EditorInterfacesProxy(ClientProxy):
    def __init__(self, client, space_id, environment_id=None, content_type_id=None)
    def all(self) -> EditorInterface
    def find(self) -> EditorInterface
    def default(self) -> EditorInterface
    def create(self, *args, **kwargs)
    def delete(self, *args, **kwargs)
```

`contentful_management.editor_interfaces_proxy.EditorInterfacesProxy` is bound to one content type and targets a singleton resource, not an ID-addressed collection. Use it with a `content_type_id`; omitting that ID is only meaningful for calling unsupported methods.

- `contentful_management.editor_interfaces_proxy.EditorInterfacesProxy.all()`, `contentful_management.editor_interfaces_proxy.EditorInterfacesProxy.find()`, and `contentful_management.editor_interfaces_proxy.EditorInterfacesProxy.default()` all fetch and return the same singleton `EditorInterface`. `find()` intentionally takes no resource ID.
- `contentful_management.editor_interfaces_proxy.EditorInterfacesProxy.create(...)` raises `Exception("Not Supported")`.
- `contentful_management.editor_interfaces_proxy.EditorInterfacesProxy.delete(...)` raises `Exception("Not Supported")`.
- `repr(proxy)` / `str(proxy)` is exactly `<EditorInterfacesProxy space_id='{space_id}' environment_id='{environment_id}' content_type_id='{content_type_id}'>`.

#### Class: `contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy`

**Import Path**: `from contentful_management.content_type_editor_interfaces_proxy import ContentTypeEditorInterfacesProxy`

**Signature:**
```python
class ContentTypeEditorInterfacesProxy(ContentTypeResourceProxy):
    def __init__(self, client, space_id, environment_id, content_type_id)
    def all(self) -> EditorInterface
    def find(self, *args, **kwargs) -> EditorInterface
    def default(self) -> EditorInterface
    def create(self, **kwargs)
    def delete(self, *args, **kwargs)
```

`contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy` is the content-type-bound wrapper returned by `ContentType.editor_interfaces()`. It wraps the singleton `EditorInterfacesProxy` for the owning content type.

- `contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy.all()` returns the bound content type’s singleton `EditorInterface`.
- `contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy.find(*args, **kwargs)` ignores supplied arguments and returns that same singleton resource.
- `contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy.default()` is another alias for the singleton.
- `contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy.create(**kwargs)` raises `Exception("Not Supported")`.
- `contentful_management.content_type_editor_interfaces_proxy.ContentTypeEditorInterfacesProxy.delete(*args, **kwargs)` raises `Exception("Not Supported")`.
- `repr(proxy)` / `str(proxy)` is exactly `<ContentTypeEditorInterfacesProxy space_id='{space_id}' environment_id='{environment_id}' content_type_id='{content_type_id}'>`.

The response builder maps `sys.type == 'Extension'` to `UIExtension` and `sys.type == 'EditorInterface'` to `EditorInterface`, so proxy fetches return the typed resources described above.

## Uploads and snapshot inspection

This SDK area covers binary upload records used later by asset fields, plus read-only snapshot inspection for historical entry and content-type versions. Upload operations target the configured upload API host; snapshot operations target environment-scoped entry/content-type snapshot paths and never create or mutate snapshots.

### Component: Upload creation and lifecycle

#### Class: `contentful_management.uploads_proxy.UploadsProxy`

**Import Path**: `from contentful_management.uploads_proxy import UploadsProxy`

Space-scoped proxy returned by `client.uploads(space_id)` and `space.uploads()`.

**Signature:**
```python
class UploadsProxy(ClientProxy):
    def __init__(self, client, space_id, environment_id=None): ...
    def all(*args, **kwargs): ...
    def create(self, file_or_path, **kwargs): ...
    def find(self, upload_id, **kwargs): ...
    def delete(self, upload_id): ...
```

**Behavior:**
- `repr(proxy)` is exactly `<UploadsProxy space_id='SPACE_ID'>`.
- `contentful_management.uploads_proxy.UploadsProxy.all` is unsupported and raises `Exception("Not supported")`.
- `create(file_or_path, **kwargs)` accepts either a path value of the repository string type (`str` on Python 3; `basestring` on Python 2) or an object exposing a truthy `.read` attribute. Path input is read as a binary file and the opened file is closed after the request. Any other value raises `Exception("A file or path to a file is required for this operation.")`.
- `create` sends the raw file object/body with header `{'Content-Type': 'application/octet-stream'}` and uses the upload host by passing through the client request pipeline with upload routing enabled.
- `find(upload_id, **kwargs)` and `delete(upload_id)` also use upload-host routing (`file_upload=True`) against the normal upload resource URL `spaces/{space_id}/uploads/{upload_id}`.
- Return values follow the shared client response contract: in normal mode successful create/find responses are built as `Upload` resources, while raw mode returns raw client responses.

#### Class: `contentful_management.upload.Upload`

**Import Path**: canonical `from contentful_management.upload import Upload`; also exported as `from contentful_management import Upload`.

Represents an upload resource record.

**Signature:**
```python
class Upload(Resource):
    def __init__(self, item, **kwargs): ...
    @classmethod
    def create_headers(klass, _attributes): ...
```

**Behavior:**
- `contentful_management.upload.Upload.create_headers(_attributes)` always returns `{'Content-Type': 'application/octet-stream'}`.
- `repr(upload)` is exactly `<Upload id='UPLOAD_ID'>`.
- A minimal upload serializes with only the inherited `sys` block; for example `upload.to_json()` preserves `sys.type == 'Upload'`, `sys.id`, and linked `sys.space` as link JSON.
- `upload.to_link().to_json()` returns exactly `{'sys': {'id': upload.id, 'type': 'Link', 'linkType': 'Upload'}}`.
- The link JSON is the object shape used in asset file payloads under `fields.file.<locale>.uploadFrom`.

### Component: Generic snapshot proxy entry points

#### Class: `contentful_management.snapshots_proxy.SnapshotsProxy`

**Import Path**: `from contentful_management.snapshots_proxy import SnapshotsProxy`

Generic environment-aware proxy for snapshot collections. `client.snapshots(space_id, environment_id, resource_id, resource_kind='entries')`, `client.entry_snapshots(space_id, environment_id, entry_id)`, and `client.content_type_snapshots(space_id, environment_id, content_type_id)` all return `contentful_management.snapshots_proxy.SnapshotsProxy` directly; the latter two do **not** return the entry/content-type wrapper classes.

**Signature:**
```python
class SnapshotsProxy(ClientProxy):
    def __init__(self, client, space_id, environment_id, parent_resource_id, resource_kind='entries'): ...
    def all(self, query=None): ...
    def find(self, resource_id, query=None, **kwargs): ...
    def create(*args, **kwargs): ...
    def delete(*args, **kwargs): ...
```

**Behavior:**
- `resource_kind` is the URL path segment and is normally either `'entries'` or `'content_types'`; the default is `'entries'`.
- `all(query=None)` defaults `query` to `{}` through `ClientProxy` and returns an array of `Snapshot` resources.
- `find(resource_id, query=None, **kwargs)` defaults `query` to `{}` and returns one `Snapshot`.
- `contentful_management.snapshots_proxy.SnapshotsProxy.create` and `contentful_management.snapshots_proxy.SnapshotsProxy.delete` are unsupported and each raises `Exception("Not Supported")`.
- `repr(proxy)` is exactly `<SnapshotsProxy[entries] space_id='SPACE_ID' environment_id='ENVIRONMENT_ID' parent_resource_id='PARENT_ID'>` or `<SnapshotsProxy[content_types] space_id='SPACE_ID' environment_id='ENVIRONMENT_ID' parent_resource_id='PARENT_ID'>`.

### Component: Entry/content-type-bound snapshot wrappers

#### Class: `contentful_management.entry_snapshots_proxy.EntrySnapshotsProxy`

**Import Path**: `from contentful_management.entry_snapshots_proxy import EntrySnapshotsProxy`

Wrapper returned by `entry.snapshots()` for snapshots of a specific entry.

**Signature:**
```python
class EntrySnapshotsProxy(EntryResourceProxy):
    def __init__(self, client, space_id, environment_id, entry_id): ...
    def all(self, query=None): ...
    def find(self, resource_id, query=None): ...
    def create(self, *args, **kwargs): ...
    def delete(self, *args, **kwargs): ...
```

**Behavior:**
- `repr(proxy)` is exactly `<EntrySnapshotsProxy space_id='SPACE_ID' environment_id='ENVIRONMENT_ID' entry_id='ENTRY_ID'>`.
- `all(query=None)` and `find(resource_id, query=None)` delegate to an entry-configured snapshot collection and return `Snapshot` resources.
- `contentful_management.entry_snapshots_proxy.EntrySnapshotsProxy.create` and `contentful_management.entry_snapshots_proxy.EntrySnapshotsProxy.delete` are unsupported and each raises `Exception("Not Supported")`.

#### Class: `contentful_management.content_type_snapshots_proxy.ContentTypeSnapshotsProxy`

**Import Path**: `from contentful_management.content_type_snapshots_proxy import ContentTypeSnapshotsProxy`

Wrapper returned by `content_type.snapshots()` for snapshots of a specific content type.

**Signature:**
```python
class ContentTypeSnapshotsProxy(ContentTypeResourceProxy):
    def __init__(self, client, space_id, environment_id, content_type_id): ...
    def all(self, query=None): ...
    def find(self, resource_id, query=None): ...
    def create(self, *args, **kwargs): ...
    def delete(self, *args, **kwargs): ...
```

**Behavior:**
- It delegates `all(query=None)` and `find(resource_id, query=None)` to a snapshot collection configured with `resource_kind='content_types'`, returning `Snapshot` resources.
- `repr(proxy)` is exactly `<ContentTypeSnapshotsProxy space_id='SPACE_ID' environment_id='ENVIRONMENT_ID' content_type_id='CONTENT_TYPE_ID'>`.
- `contentful_management.content_type_snapshots_proxy.ContentTypeSnapshotsProxy.create` and `contentful_management.content_type_snapshots_proxy.ContentTypeSnapshotsProxy.delete` are unsupported and each raises `Exception("Not Supported")`.

### Component: Snapshot resource inspection

#### Class: `contentful_management.snapshot.Snapshot`

**Import Path**: canonical `from contentful_management.snapshot import Snapshot`; also exported as `from contentful_management import Snapshot`.

Represents one immutable snapshot and exposes the historical resource as an actual embedded `Entry` or `ContentType` instance, not as a raw dictionary.

**Signature:**
```python
class Snapshot(Resource, EnvironmentAwareResource):
    def __init__(self, item, **kwargs): ...
    @classmethod
    def base_url(klass, space_id, parent_resource_id, resource_url='entries', resource_id=None, environment_id=None): ...
    def to_json(self): ...
    def save(self): ...
    def update(self, _attributes=None): ...
```

**Behavior:**
- Construction reads `sys['snapshotEntityType']` / `sys['snapshot_entity_type']`. `'Entry'` builds `self.snapshot` as an `Entry`; `'ContentType'` builds it as a `ContentType`. Any other value raises `Exception("Object '{type}' not buildable")`, with the unknown type interpolated.
- `Snapshot.base_url(...)` returns `spaces/{space_id}/environments/{environment_id}/{resource_url}/{parent_resource_id}/snapshots/{resource_id}` when `environment_id` is provided, and omits the environment segment when it is `None`. Public proxies pass `resource_url='entries'` or `'content_types'`.
- `contentful_management.snapshot.Snapshot.to_json` returns the inherited `sys` JSON plus a `snapshot` key whose value is `self.snapshot.to_json()`. The nested value is normalized by the embedded resource’s serializer: entry fields are serialized by locale; content-type snapshots include content-type defaults such as empty `description`, field `disabled: False`, `omitted: False`, `validations: []`, and parsed datetime sys fields serialized back as ISO strings with timezone offsets.
- `to_link().to_json()` returns `{'sys': {'id': snapshot.id, 'type': 'Link', 'linkType': 'Snapshot'}}`.
- `repr(snapshot)` is exactly `<Snapshot[Entry] id='SNAPSHOT_ID'>` or `<Snapshot[ContentType] id='SNAPSHOT_ID'>`.
- `save()` and `update(_attributes=None)` are unsupported and each raises `Exception("Not Supported")`.

The exact API names `contentful_management.content_type_snapshots_proxy.ContentTypeSnapshotsProxy.create`, `contentful_management.content_type_snapshots_proxy.ContentTypeSnapshotsProxy.delete`, `contentful_management.entry_snapshots_proxy.EntrySnapshotsProxy.create`, `contentful_management.entry_snapshots_proxy.EntrySnapshotsProxy.delete`, `contentful_management.snapshot.Snapshot.to_json`, `contentful_management.snapshots_proxy.SnapshotsProxy.create`, `contentful_management.snapshots_proxy.SnapshotsProxy.delete`, and `contentful_management.uploads_proxy.UploadsProxy.all` are part of the contracts above.

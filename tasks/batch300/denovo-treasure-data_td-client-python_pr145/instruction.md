Implement the Python repository from scratch in `/workspace/td-client-python` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`td-client-python` is the official Python client library for working with the Treasure Data service over its REST APIs. It is primarily a Python SDK, centered on `tdclient.Client`, with a second interface that implements Python DB-API 2.0 so query tools such as pandas can execute Treasure Data jobs through a standard connection and cursor model.

The library covers the main operational workflows of a Treasure Data account: managing databases and tables, submitting Hive, Presto, and Trino queries, monitoring jobs until completion, retrieving results in multiple formats, and moving data into and out of Treasure Data. Under the hood it wraps the service’s HTTP endpoints with authenticated, reusable transport handling, while exposing higher-level model objects such as jobs, tables, schedules, users, and bulk import sessions.

Major workflows include:
- **Account and data management**: create, inspect, and delete databases and tables, update schemas and expiration settings, and inspect table contents.
- **Query execution and results**: run queries, poll or wait for job completion, cancel jobs, and stream or download result sets as JSON, CSV, TSV, or msgpack.
- **Data ingestion and export**: import local files or streams, run batch-oriented bulk import sessions, and start table export jobs to external destinations.
- **Scheduled and administrative operations**: manage scheduled queries, saved result destinations, connector sessions, users, and API keys.
- **Typed Python integration**: use the fully typed public API directly, or access Treasure Data through the package’s PEP 249-compatible `connect()` interface.

## Client setup and transport

This ability covers construction of authenticated Treasure Data clients and the reusable HTTP transport behind them: credentials and endpoint selection, default headers, proxies, SSL/timeout options, low-level request helpers, context-managed cleanup, and the `Client` wrapper that shares one configured API object across all workflows.

### Component: Low-level transport with `tdclient.api.API`

**Import Paths:** primary tested form `from tdclient import api; api.API`; also supported `from tdclient.api import API`.

#### Class: `tdclient.api.API`

```python
API(
    apikey: str | None = None,
    user_agent: str | None = None,
    endpoint: str | None = None,
    headers: dict[str, str] | None = None,
    retry_post_requests: bool = False,
    max_cumul_retry_delay: int = 600,
    http_proxy: str | None = None,
    **kwargs: Any,
) -> None
```

Construction rules:
- API key precedence is explicit `apikey`, then environment variable `TD_API_KEY`; if neither is available, raise `ValueError("no API key given")`. `tdclient.api.API.apikey` returns the configured key.
- Endpoint precedence is explicit `endpoint`, then `TD_API_SERVER`, then `https://api.treasuredata.com/`. An explicit endpoint without a URL scheme is normalized by prefixing `https://`.
- Default user agent starts with `TD-Client-Python/` unless `user_agent` is supplied.
- `timeout` defaults to `60` unless supplied in `**kwargs`. If a CA bundle is configured through `ca_certs` (including the default certifi bundle when available), `cert_reqs` is `ssl.CERT_REQUIRED`.
- Proxy precedence is explicit `http_proxy`, then `HTTP_PROXY`. Proxy values without `http://` are prefixed with it; credentials in the proxy URL create a `proxy-authorization` header.

Important methods on `tdclient.api.API`:

```python
@property
def apikey(self) -> str | None: ...
def build_request(path: str | None = None, headers: dict[str, str] | None = None, endpoint: str | None = None) -> tuple[str, dict[str, str]]: ...
def get(path: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None, **kwargs: Any) -> contextlib.AbstractContextManager: ...
def post(path: str, params: dict[str, Any] | bytes | None = None, headers: dict[str, str] | None = None, **kwargs: Any) -> contextlib.AbstractContextManager: ...
def put(path: str, bytes_or_stream: BytesOrStream, size: int, headers: dict[str, str] | None = None, **kwargs: Any) -> contextlib.AbstractContextManager: ...
def delete(path: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None, **kwargs: Any) -> contextlib.AbstractContextManager: ...
def checked_json(body: bytes, required: list[str]) -> dict[str, Any]: ...
def raise_error(msg: str, res: urllib3.BaseHTTPResponse, body: bytes | str) -> None: ...
def close() -> None: ...
```

- `tdclient.api.API.build_request` returns the final URL and lower-case header mapping. It adds `authorization: TD1 <apikey>`, `date`, and `user-agent`; per-call `headers` are lower-cased and applied last, so they can override defaults. Constructor-level custom headers are stored lower-cased and merged into the base request headers. If the chosen endpoint contains a path prefix, request paths are appended to that endpoint path rather than discarding it.
- `tdclient.api.API.get` adds `accept-encoding: deflate, gzip`, sends query/form fields as `fields=params`, and returns a closing context manager around the raw response. `tdclient.api.API.delete` has the same context-manager and retry behavior without the accept-encoding addition.
- `tdclient.api.API.post` sends `params` as form `fields` when `params` is a `dict`; non-dict payloads such as `bytes` or `bytearray` are sent as the raw request body. POST retries are disabled by default: a retry-triggering exception or HTTP status `>=500` raises `APIError("Retrying stopped by retry_post_requests == False")` unless `retry_post_requests=True`.
- `tdclient.api.API.get`, retry-enabled `tdclient.api.API.post`, and `tdclient.api.API.delete` retry transport exceptions and HTTP `>=500` responses with backoff starting at 5 seconds while cumulative delay is within `max_cumul_retry_delay`. When the retry budget is exceeded they raise `APIError("Retrying stopped after {max_cumul_retry_delay} seconds. (cumulative: {cumul_retry_delay}/{max_cumul_retry_delay})")`.
- `tdclient.api.API.put` sets `content-length` to `str(size)` and defaults `content-type` to `application/octet-stream`. Bytes and bytearray bodies, and file-like objects without a working `fileno()`, are sent as an `array('b', ...)`; file-like objects with a working `fileno()` are passed through as the body. HTTP `>=500` raises `APIError`; transport exceptions raise `APIError` with an `Error:` message containing the response representation.
- `tdclient.api.API.checked_json` decodes UTF-8 JSON, coerces the object to `dict`, and requires every name in `required`. Invalid JSON raises `APIError("Unexpected API response: {error}: {repr(body)}")`; missing required keys raise `APIError("Unexpected API response: {repr(missing)}: {repr(body)}")`.
- `tdclient.api.API.raise_error` decodes `body` as UTF-8 when needed. Status `401`, `403`, `404`, and `409` raise `AuthError`, `ForbiddenError`, `NotFoundError`, and `AlreadyExistsError` respectively, each with message `"{msg}: {decoded_body}"`. Other statuses raise `APIError("{status}: {msg}: {decoded_body}")`.
- `tdclient.api.API.close` clears the underlying urllib3 connection pool manager.

### Component: Public client wrapper with `tdclient.client.Client`

**Import Paths:** primary tested form `from tdclient import client; client.Client`; also supported `from tdclient.client import Client`, `import tdclient; tdclient.Client`, and `from tdclient import Client`.

#### Class: `tdclient.client.Client`

```python
class Client:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...
    def __enter__(self) -> "Client": ...
    def __exit__(self, exc_type: type[BaseException] | None, exc_value: BaseException | None, traceback: object) -> None: ...
    @property
    def api(self) -> tdclient.api.API: ...
    @property
    def apikey(self) -> str | None: ...
    def close(self) -> None: ...
```

`tdclient.client.Client` constructs exactly one `tdclient.api.API(*args, **kwargs)` and reuses it for all wrapper methods. `tdclient.client.Client.api` exposes that API instance, and `tdclient.client.Client.apikey` forwards to `api.apikey`. The client is a context manager: `__enter__` returns `self`; `__exit__` calls `close()`, and `tdclient.client.Client.close` delegates to `self._api.close()`.

Setup-adjacent wrapper contracts:

```python
def server_status(self) -> str: ...
def query(self, db_name: str, q: str, result_url: str | None = None, priority: Priority | None = None, retry_limit: int | None = None, type: str = "hive", **kwargs: Any) -> tdclient.models.Job: ...
def database(self, db_name: str) -> tdclient.models.Database: ...
def table(self, db_name: str, table_name: str) -> tdclient.models.Table: ...
```

- `tdclient.client.Client.server_status` delegates to `self.api.server_status()` and returns its string.
- `tdclient.client.Client.query` accepts only `"hive"`, `"pig"`, `"impala"`, `"presto"`, or `"trino"`. Unsupported engines raise `ValueError(f"The specified query type is not supported: {type}")`. Successful calls return a `tdclient.models.Job` bound to the same client.
- `tdclient.client.Client.database` searches `api.list_databases()` and returns a model; if absent, raise `tdclient.api.NotFoundError(f"Database '{db_name}' does not exist")`.
- `tdclient.client.Client.table` searches `tables(db_name)` and returns a model; if absent, raise `tdclient.api.NotFoundError(f"Table '{db_name}.{table_name}' does not exist")`.

The remaining `tdclient.client.Client` methods are workflow wrappers over the same shared API instance; their detailed endpoint behavior belongs to later workflow sections. They must nevertheless exist with these public names: `tdclient.client.Client.create_database`, `tdclient.client.Client.delete_database`, `tdclient.client.Client.databases`, `tdclient.client.Client.create_log_table`, `tdclient.client.Client.swap_table`, `tdclient.client.Client.update_schema`, `tdclient.client.Client.update_expire`, `tdclient.client.Client.delete_table`, `tdclient.client.Client.tables`, `tdclient.client.Client.tail`, `tdclient.client.Client.change_database`, `tdclient.client.Client.jobs`, `tdclient.client.Client.job`, `tdclient.client.Client.job_status`, `tdclient.client.Client.job_result`, `tdclient.client.Client.job_result_each`, `tdclient.client.Client.job_result_format`, `tdclient.client.Client.job_result_format_each`, `tdclient.client.Client.kill`, `tdclient.client.Client.create_bulk_import`, `tdclient.client.Client.delete_bulk_import`, `tdclient.client.Client.freeze_bulk_import`, `tdclient.client.Client.unfreeze_bulk_import`, `tdclient.client.Client.perform_bulk_import`, `tdclient.client.Client.commit_bulk_import`, `tdclient.client.Client.bulk_import_error_records`, `tdclient.client.Client.bulk_import`, `tdclient.client.Client.bulk_imports`, `tdclient.client.Client.bulk_import_upload_part`, `tdclient.client.Client.bulk_import_upload_file`, `tdclient.client.Client.bulk_import_delete_part`, `tdclient.client.Client.list_bulk_import_parts`, `tdclient.client.Client.create_schedule`, `tdclient.client.Client.delete_schedule`, `tdclient.client.Client.schedules`, `tdclient.client.Client.update_schedule`, `tdclient.client.Client.history`, `tdclient.client.Client.run_schedule`, `tdclient.client.Client.import_data`, `tdclient.client.Client.import_file`, `tdclient.client.Client.results`, `tdclient.client.Client.create_result`, `tdclient.client.Client.delete_result`, `tdclient.client.Client.users`, `tdclient.client.Client.add_user`, `tdclient.client.Client.remove_user`, `tdclient.client.Client.list_apikeys`, `tdclient.client.Client.add_apikey`, and `tdclient.client.Client.remove_apikey`. Model-returning wrappers include `query`, `jobs`, `job`, `databases`, `database`, `tables`, `table`, `create_bulk_import`, `perform_bulk_import`, `bulk_import`, `bulk_imports`, `schedules`, `history`, `run_schedule`, `results`, and `users`; mutation/status wrappers generally return the raw API value (`bool`, `str`, `list`, iterator, or `None` as appropriate).

### Component: Supporting setup interfaces

`tdclient.server_status_api.ServerStatusAPI` is a supporting mixin used by `API` rather than a separate setup entry point. Its observable method is `tdclient.server_status_api.ServerStatusAPI.server_status(self) -> str`: it performs `GET /v3/system/server_status`; on HTTP 200 it requires JSON field `status` and returns it, otherwise it returns exactly `"Server is down ({code})"`.

**Import Path:** `from tdclient.util import create_url`

```python
def create_url(tmpl: str, **values: Any) -> str: ...
```

`tdclient.util.create_url` converts each value to `str`, URL-quotes it with `safe=""`, and substitutes into `tmpl`; for example `create_url("/query/{query_name}", query_name="foo/bar")` returns `"/query/foo%2Fbar"`.

**Import Paths:** `from tdclient.test.test_helper import make_raw_response`; `from tdclient.test.test_helper import make_response`.

```python
def make_raw_response(status, body, headers={}) -> Any: ...
def make_response(*args, **kwargs) -> contextlib.AbstractContextManager: ...
```

`tdclient.test.test_helper.make_raw_response` creates a minimal response double with `.status`, `.body`, `.pos`, `.read(size=None)`, and `.stream(size=None)`. `read()` is stateful: without `size` it returns all remaining bytes and advances to EOF; with `size` it returns that slice and advances; after EOF it returns `b""`. `stream(size=None)` yields one chunk, the result of `read(size)`. `tdclient.test.test_helper.make_response` wraps `tdclient.test.test_helper.make_raw_response` in `contextlib.closing`, matching the request-method context-manager contract.

## Database and table administration

This ability covers Treasure Data database/table lifecycle operations through `tdclient.client.Client`, the HTTP-facing database/table API mixins, and the model objects exposed as both module classes and `tdclient.models` aliases.

### Component: Client-facing database/table workflow

**Import Path:** `from tdclient.client import Client` (also available as `tdclient.Client`)

```python
def create_database(self, db_name: str, **kwargs: Any) -> bool: ...
def delete_database(self, db_name: str) -> bool: ...
def databases(self) -> list[tdclient.models.Database]: ...
def database(self, db_name: str) -> tdclient.models.Database: ...
def create_log_table(self, db_name: str, table_name: str) -> bool: ...
def swap_table(self, db_name: str, table_name1: str, table_name2: str) -> bool: ...
def update_schema(self, db_name: str, table_name: str, schema: Any) -> bool: ...
def update_expire(self, db_name: str, table_name: str, expire_days: int) -> bool: ...
def delete_table(self, db_name: str, table_name: str) -> str: ...
def tables(self, db_name: str) -> list[tdclient.models.Table]: ...
def table(self, db_name: str, table_name: str) -> tdclient.models.Table: ...
def tail(self, db_name: str, table_name: str, count: int, to: None = None, _from: None = None, block: None = None) -> list[dict[str, Any]]: ...
def change_database(self, db_name: str, table_name: str, new_db_name: str) -> bool: ...
```

Client methods delegate to the configured `api` object and wrap list results into models. `create_database(db_name, **kwargs)` forwards keyword arguments directly to `api.create_database(db_name, **kwargs)`. `databases()` calls `api.list_databases()` and constructs one `tdclient.models.Database(self, db_name, **metadata)` per returned item. `tables(db_name)` calls `api.list_tables(db_name)` and constructs one `tdclient.models.Table(self, db_name, table_name, **metadata)` per returned item.

`database(db_name)` and `table(db_name, table_name)` search the listed metadata. If absent, they raise `tdclient.api.NotFoundError` with exact messages `Database '{db_name}' does not exist` and `Table '{db_name}.{table_name}' does not exist`. `update_schema` serializes `schema` with ordinary `json.dumps(schema)` and passes that string unchanged to `api.update_schema`.

### Component: Low-level database API

**Import Path:** `from tdclient.database_api import DatabaseAPI`

```python
class DatabaseAPI:
    def list_databases(self) -> dict[str, Any]: ...
    def create_database(self, db: str, params: dict[str, Any] | None = None) -> bool: ...
    def delete_database(self, db: str) -> bool: ...
```

`tdclient.database_api.DatabaseAPI` is the database-management mixin used by the main API client.

- `tdclient.database_api.DatabaseAPI.list_databases` performs `GET /v3/database/list`, requires a top-level JSON key `databases`, and returns a dictionary keyed by database name. Each metadata dict preserves server fields, sets `org_name` to `None`, and parses `created_at`/`updated_at`; missing, null, or blank timestamps use the parsed fallback string `1970-01-01T00:00:00Z`. On a 500 response with body `b"error"`, the raised message is `500: List databases failed: error`.
- `tdclient.database_api.DatabaseAPI.create_database` posts to `/v3/database/create/{db}` using URL-quoted path substitution, sends `{}` when `params is None`, and returns `True` on HTTP 200.
- `tdclient.database_api.DatabaseAPI.delete_database` posts to `/v3/database/delete/{db}` using URL-quoted path substitution and returns `True` on HTTP 200.

### Component: Low-level table API

**Import Path:** `from tdclient.table_api import TableAPI`

```python
class TableAPI:
    def list_tables(self, db: str) -> dict[str, Any]: ...
    def create_log_table(self, db: str, table: str) -> bool: ...
    def swap_table(self, db: str, table1: str, table2: str) -> bool: ...
    def update_schema(self, db: str, table: str, schema_json: str) -> bool: ...
    def update_expire(self, db: str, table: str, expire_days: int) -> bool: ...
    def delete_table(self, db: str, table: str) -> str: ...
    def tail(self, db: str, table: str, count: int, to: Any = None, _from: Any = None, block: Any = None) -> list[dict[str, Any]]: ...
    def change_database(self, db: str, table: str, dest_db: str) -> bool: ...
```

`tdclient.table_api.TableAPI` owns table create/update/delete/list/tail transport behavior.

- `tdclient.table_api.TableAPI.list_tables` performs `GET /v3/table/list/{db}`, requires top-level JSON key `tables`, and returns a dict keyed by table name. It normalizes `type` to `?` when absent, converts `count` with default `0`, requires and integer-converts `estimated_storage_size`, parses `schema` from a JSON string defaulting to `[]`, and parses `created_at`, `updated_at`, `counter_updated_at` as `last_import`, and `last_log_timestamp` with the same epoch fallback. On a 500 response with body `b"error"`, the raised message is `500: List tables failed: error`.
- `tdclient.table_api.TableAPI.create_log_table` posts `{}` to `/v3/table/create/{db}/{table}/log` and returns `True`.
- `tdclient.table_api.TableAPI.swap_table` posts to `/v3/table/swap/{db}/{table1}/{table2}` and returns `True`.
- `tdclient.table_api.TableAPI.update_schema` posts `{"schema": schema_json}` to `/v3/table/update-schema/{db}/{table}` and returns `True`; `schema_json` is already serialized.
- `tdclient.table_api.TableAPI.update_expire` posts `{"expire_days": expire_days}` to `/v3/table/update/{db}/{table}` and returns `True`.
- `tdclient.table_api.TableAPI.delete_table` posts to `/v3/table/delete/{db}/{table}`, decodes JSON if present, and returns the response field `type`, defaulting to `?`.
- `tdclient.table_api.TableAPI.tail` gets `/v3/table/tail/{db}/{table}` with parameters `{"count": count, "format": "msgpack"}`, consumes a MessagePack stream from the response, and returns decoded rows as a list. Compatibility parameters `to`, `_from`, and `block` are accepted but ignored when building the request. Non-200 responses raise through prefix `Tail table failed`.
- `tdclient.table_api.TableAPI.change_database` posts `{"dest_database_name": dest_db}` to `/v3/table/change_database/{db}/{table}` and returns `True`.

### Component: Database model

**Import Paths:** canonical `from tdclient.database_model import Database`; public alias `from tdclient import models; models.Database`

```python
class Database(Model):
    def __init__(self, client: Client, db_name: str, **kwargs: Any) -> None: ...
```

`tdclient.database_model.Database` stores `client` and database metadata without coercing constructor values. Important members:

- `tdclient.database_model.Database.name` returns `db_name`.
- `tdclient.database_model.Database.count`, `tdclient.database_model.Database.created_at`, `tdclient.database_model.Database.updated_at`, `tdclient.database_model.Database.org_name`, and `tdclient.database_model.Database.permission` return the corresponding `kwargs` values (`None` when omitted).
- `tdclient.database_model.Database.tables()` returns a supplied `tables` list unchanged. If no list was supplied, it calls `client.tables(db_name)`, caches that list, and sets each returned table model’s `database` back-reference to this database.

Related helpers: `create_log_table(name: str)` delegates to `client.create_log_table(self.name, name)` and therefore returns the client/API boolean result; `table(table_name: str)` delegates to `client.table`; `delete() -> bool` delegates to `client.delete_database`.

### Component: Table model

**Import Paths:** canonical `from tdclient.table_model import Table`; public alias `from tdclient import models; models.Table`

```python
class Table(Model):
    def __init__(self, client: Client, db_name: str, table_name: str, *args: Any, **kwargs: Any) -> None: ...
```

`tdclient.table_model.Table` supports both compatibility construction `Table(client, db_name, table_name, type, schema, count, **kwargs)` and keyword metadata construction where `type`, `schema`, and `count` are taken from `kwargs`. The model has a mutable `database` back-reference, initially `None`. Metadata properties generally return stored constructor values unchanged:

- `tdclient.table_model.Table.name` and `tdclient.table_model.Table.table_name` return the table name.
- `tdclient.table_model.Table.db_name` and `tdclient.table_model.Table.database_name` return the database name.
- `tdclient.table_model.Table.identifier` returns `"{db_name}.{table_name}"`.
- `tdclient.table_model.Table.type`, `tdclient.table_model.Table.schema`, `tdclient.table_model.Table.count`, `tdclient.table_model.Table.created_at`, `tdclient.table_model.Table.updated_at`, `tdclient.table_model.Table.estimated_storage_size`, `tdclient.table_model.Table.last_import`, `tdclient.table_model.Table.last_log_timestamp`, `tdclient.table_model.Table.expire_days`, `tdclient.table_model.Table.primary_key`, and `tdclient.table_model.Table.primary_key_type` are direct stored-value accessors.
- `tdclient.table_model.Table.permission` returns `self.database.permission`; if `database is None`, it first loads `client.database(db_name)` and stores it as the back-reference.
- `tdclient.table_model.Table.estimated_storage_size_string` formats bytes as: `None` or `<= 1024 * 1024` -> `"0.0 GB"`; `<= 60 * 1024 * 1024` -> `"0.01 GB"`; `<= 60 * 1024 * 1024 * 1024` -> one decimal GB such as `"50.0 GB"`; larger values -> integer GB such as `"300 GB"`.

Model helpers: `delete() -> str` delegates to `client.delete_table(db_name, table_name)`. `tail(count: int, to: int | None = None, _from: int | None = None) -> list[dict[str, Any]]` delegates to `client.tail(db_name, table_name, count, to, _from)` and returns the decoded records.

## Query execution and job control

This ability covers the query-job lifecycle: submitting Hive/Presto/Trino-compatible jobs, listing and inspecting jobs, polling status, waiting for terminal states, cancelling jobs, and exposing job metadata through `tdclient.job_model.Job` / `tdclient.models.Job`.

### Component: Public client workflow

**Import Paths:** `from tdclient.client import Client`; package-level `from tdclient import Client` is also supported.

#### Client job methods

```python
def query(self, db_name: str, q: str, result_url: str | None = None, priority: Priority | None = None, retry_limit: int | None = None, type: str = "hive", **kwargs: Any) -> tdclient.models.Job: ...
def jobs(self, _from: int | None = None, to: int | None = None, status: str | None = None, conditions: dict[str, Any] | None = None) -> list[tdclient.models.Job]: ...
def job(self, job_id: str | int) -> tdclient.models.Job: ...
def job_status(self, job_id: str | int) -> str: ...
def kill(self, job_id: str | int) -> str | None: ...
```

- `Client.query(...)` accepts only query `type` values `"hive"`, `"pig"`, `"impala"`, `"presto"`, and `"trino"`. Any other value raises `ValueError(f"The specified query type is not supported: {type}")` before calling the API. On success it calls `api.query(q, type=type, db=db_name, result_url=result_url, priority=priority, retry_limit=retry_limit, **kwargs)` and returns `tdclient.models.Job(self, job_id, type, q)`.
- `Client.jobs(...)` calls `api.list_jobs(_from or 0, to, status, conditions)` and wraps each normalized dictionary as a `tdclient.models.Job`, preserving fields such as status, URL, debug, timestamps, result metadata, priority, retry limit, database, user name, and linked export-job IDs.
- `Client.job(job_id)` calls `api.show_job(str(job_id))`, then wraps the returned dictionary as a model while preserving the caller-supplied `job_id` value on the model.
- `Client.job_status(job_id)` and `Client.kill(job_id)` coerce `job_id` to `str` before delegating to the API. `Client.kill` returns the API `former_status` value, which may be `None`.

### Component: Low-level job API

**Import Path:** `from tdclient.job_api import JobAPI`

`tdclient.job_api.JobAPI` is the mixin used by the low-level API object for job endpoints. Non-200 responses are raised through the API error machinery with the prefixes named below.

```python
def query(self, q: str, type: Literal["hive", "presto", "trino", "bulkload"] = "hive", db: str | None = None, result_url: str | None = None, priority: Priority | None = None, retry_limit: int | None = None, **kwargs: Any) -> str: ...
def list_jobs(self, _from: int = 0, to: int | None = None, status: str | None = None, conditions: dict[str, Any] | None = None) -> list[dict[str, Any]]: ...
def show_job(self, job_id: str | int) -> dict[str, Any]: ...
def job_status(self, job_id: str | int) -> str: ...
def kill(self, job_id: str | int) -> str | None: ...
```

- `tdclient.job_api.JobAPI.query` posts to `/v3/job/issue/{type}/{db}` with `query=q`, extra `**kwargs`, optional `result` from `result_url`, optional `retry_limit`, and optional numeric `priority`. String priorities are uppercased and mapped by `tdclient.job_api.JobAPI.JOB_PRIORITY`: `VERY LOW`/`VERY-LOW`/`VERY_LOW` -> `-2`, `LOW` -> `-1`, `NORM`/`NORMAL` -> `0`, `HIGH` -> `1`, `VERY HIGH`/`VERY-HIGH`/`VERY_HIGH` -> `2`. Unknown string priorities raise `ValueError(f"unknown job priority: {priority_name}")`. The returned `job_id` is always `str`. Non-200 prefix: `"Query failed"`.
- `tdclient.job_api.JobAPI.list_jobs` sends `GET /v3/job/list` with parameters `from`, `to`, `status`, plus any `conditions`. It returns normalized job dictionaries with keys including `job_id`, `type`, `url`, `query`, `status`, `debug`, `start_at`, `end_at`, `created_at`, `updated_at`, `cpu_time`, `result_size`, `result`, `result_url`, `hive_result_schema`, `priority`, `retry_limit`, `org_name`, `database`, `num_records`, `user_name`, `linked_result_export_job_id`, and `result_export_target_job_id`. Date fields are parsed when present; empty `result` becomes `None`; non-empty `hive_result_schema` is JSON-decoded; `org_name` is set to `None`. Non-200 prefix: `"List jobs failed"`.
- `tdclient.job_api.JobAPI.show_job` fetches `/v3/job/show/{job_id}` and returns the same normalized schema. Its returned `job_id` field is the method argument value, not the response body's `job_id`; for example an integer argument remains an integer in the returned dict. Non-200 prefix: `"Show job failed"`.
- `tdclient.job_api.JobAPI.job_status` fetches `/v3/job/status/{job_id}` and returns the JSON `status` string. Non-200 prefix: `"Get job status failed"`.
- `tdclient.job_api.JobAPI.kill` posts to `/v3/job/kill/{job_id}` and returns JSON field `former_status`, or `None` if absent. Non-200 prefix: `"Kill job failed"`.

#### Result hooks on `tdclient.job_api.JobAPI`

```python
def job_result(self, job_id: str | int) -> list[Any]: ...
def job_result_each(self, job_id: str | int) -> Iterator[Any]: ...
def job_result_format(self, job_id: str | int, format: str, header: bool = False) -> list[Any]: ...
def job_result_format_each(self, job_id: str | int, format: str, header: bool = False, store_tmpfile: bool = False, num_threads: int = 4) -> Iterator[Any]: ...
def download_job_result(self, job_id: str | int, path: str, num_threads: int = 4) -> bool: ...
```

`tdclient.job_api.JobAPI.job_result` and `tdclient.job_api.JobAPI.job_result_each` use MessagePack result retrieval. `tdclient.job_api.JobAPI.job_result_format` collects all decoded rows/items from `tdclient.job_api.JobAPI.job_result_format_each`; rows may be lists or dictionaries. Any non-`"msgpack"` `format` is requested as `"json"`, and `header` is serialized into the result URL. `store_tmpfile=True` is valid only when the effective format is `"msgpack"`; otherwise `ValueError("store_tmpfile works only when format is msgpack")` is raised. Result retrieval non-200 prefix: `"Get job result failed"`. `tdclient.job_api.JobAPI.download_job_result` uses the job's `result_size` from `show_job`, downloads the `msgpack.gz` representation to `path` using range requests, honors `num_threads=4` by default, and returns `True` after writing the file.

### Component: Job model and model alias

**Import Paths:** `from tdclient.job_model import Job` (canonical implementation); `from tdclient import models; models.Job` and `from tdclient.models import Job` are public aliases of the same class.

```python
class Job(Model):
    def __init__(self, client: Client, job_id: str, type: str, query: str | None, **kwargs: Any) -> None: ...
```

`tdclient.job_model.Job` stores the owning client, the job identity, engine type, query text, and any normalized metadata supplied by the client/API. Terminal statuses are `"success"`, `"error"`, and `"killed"`; nonterminal statuses include `"queued"`, `"booting"`, and `"running"`.

Key accessors:
- `tdclient.job_model.Job.id` and `tdclient.job_model.Job.job_id` return the stored job id.
- `tdclient.job_model.Job.type`, `tdclient.job_model.Job.query`, `tdclient.job_model.Job.url`, `tdclient.job_model.Job.result_url`, `tdclient.job_model.Job.result_schema`, `tdclient.job_model.Job.retry_limit`, `tdclient.job_model.Job.org_name`, and `tdclient.job_model.Job.database` expose stored metadata directly.
- `tdclient.job_model.Job.priority` maps numeric `-2`, `-1`, `0`, `1`, `2` to `"VERY LOW"`, `"LOW"`, `"NORMAL"`, `"HIGH"`, `"VERY HIGH"`; other values are returned as `str(value)`.

Core methods:

```python
def update(self) -> None: ...
def _update_progress(self) -> None: ...
def finished(self) -> bool: ...
def status(self) -> str | None: ...
def wait(self, timeout: float | None = None, wait_interval: int = 5, wait_callback: Callable[[Job], None] | None = None) -> None: ...
def kill(self) -> str | None: ...
def result(self) -> Iterator[Any]: ...
def result_format(self, fmt: str, store_tmpfile: bool = False, num_threads: int = 4) -> Iterator[Any]: ...
```

- `tdclient.job_model.Job.update` refreshes cached metadata from `self._client.api.show_job(self._job_id)`.
- `tdclient.job_model.Job._update_progress` updates `_status` from `self._client.job_status(self._job_id)` whenever the current status is not one of `"success"`, `"error"`, or `"killed"`; it is a no-op for those finished statuses.
- `tdclient.job_model.Job.finished` calls `tdclient.job_model.Job._update_progress` first, then returns whether the status is terminal.
- `tdclient.job_model.Job.status` checks `finished()` first. Only when the job has a non-`None` query and is still unfinished does it call `update()` before returning the current status.
- `tdclient.job_model.Job.wait` repeatedly checks `finished()`. While unfinished, it verifies the timeout, sleeps `wait_interval` seconds, then calls `wait_callback(self)` when callable. Timeout raises `RuntimeError("timeout")`; successful completion performs a final `update()`.
- `tdclient.job_model.Job.kill` calls `self._client.kill(self.job_id)`, refreshes via `update()`, and returns the former status value, which may be `None`.
- `tdclient.job_model.Job.result` and `tdclient.job_model.Job.result_format` require `success()` first; otherwise they raise `ValueError("result is not ready")`. On success they refresh the job, yield cached inline result items when present, or delegate to the client result iterators. `tdclient.job_model.Job.result_format` forwards `fmt`, `store_tmpfile`, and `num_threads` without validating `fmt`; lower layers handle format coercion.

## Query result retrieval

This ability covers retrieving completed Treasure Data query results through the high-level client, job model convenience methods, and the lower-level job API that decodes result streams or downloads compressed result files.

### Component: Client-level result access

**Import Path:** `from tdclient.client import Client` (also available as `from tdclient import Client`)

`tdclient.client.Client` exposes the public result-retrieval methods and delegates them to its configured API object. All `job_id` values accepted as `str | int` are converted with `str(job_id)` before delegation.

```python
def job_result(self, job_id: str | int) -> list[Any]: ...
def job_result_each(self, job_id: str | int) -> Iterator[Any]: ...
def job_result_format(self, job_id: str | int, format: ResultFormat, header: bool = False) -> list[Any]: ...
def job_result_format_each(
    self,
    job_id: str | int,
    format: ResultFormat,
    header: bool = False,
    store_tmpfile: bool = False,
    num_threads: int = 4,
) -> Iterator[Any]: ...
def download_job_result(self, job_id: str | int, path: str, num_threads: int = 4) -> bool: ...
```

**Behavior:**
- `job_result()` returns the full decoded result as a list.
- `job_result_each()` yields decoded rows from the default MessagePack result stream.
- `job_result_format()` materializes rows from the requested result format.
- `job_result_format_each()` streams rows, forwarding `format`, `header`, `store_tmpfile`, and `num_threads` unchanged to the API layer after stringifying `job_id`.
- `download_job_result()` writes the compressed `msgpack.gz` job result to `path` and returns `True` on the normal success path.
- Row shape is not constrained by these methods; decoded rows are whatever the result endpoint encodes, including list rows such as `['foo', 123]` and dict rows.

### Component: Job model convenience methods

**Import Paths:** `from tdclient import models; models.Job` or `from tdclient.job_model import Job`

`tdclient.job_model.Job` provides model-oriented result access after a job has reached success.

```python
def result(self) -> Iterator[Any]: ...
def result_format(self, fmt: str, store_tmpfile: bool = False, num_threads: int = 4) -> Iterator[Any]: ...
```

**Behavior:**
- Both methods first require `self.success()` to be true. If not, they raise `ValueError("result is not ready")` and do not refresh the job.
- On success, both methods call `self.update()` before yielding rows, even when the job already carries cached inline `_result` data.
- `result()` yields cached `_result` rows when present; otherwise it delegates to `self._client.job_result_each(self._job_id)`.
- `result_format(fmt, store_tmpfile=False, num_threads=4)` does not validate or normalize `fmt` at the model layer. When cached `_result` is absent, it forwards `fmt` unchanged to `self._client.job_result_format_each(self._job_id, fmt, store_tmpfile=store_tmpfile, num_threads=num_threads)`. This includes strings outside the public `ResultFormat` alias, such as `"msgpack.gz"`, which are passed through to the client layer.

### Component: Low-level job result API

**Import Path:** `from tdclient.job_api import JobAPI`

`tdclient.job_api.JobAPI` is mixed into `tdclient.api.API` and owns the HTTP result endpoints.

```python
def job_result(self, job_id: str) -> list[Any]: ...
def job_result_each(self, job_id: str) -> Iterator[Any]: ...
def job_result_format(self, job_id: str, format: str, header: bool = False) -> list[Any]: ...
def job_result_format_each(
    self,
    job_id: str,
    format: str,
    header: bool = False,
    store_tmpfile: bool = False,
    num_threads: int = 4,
) -> Iterator[Any]: ...
def download_job_result(self, job_id: str, path: str, num_threads: int = 4) -> bool: ...
```

**Result-fetch behavior:**
- `job_result()` collects `job_result_format_each(job_id, "msgpack")` into a list.
- `job_result_each()` yields from `job_result_format_each(job_id, "msgpack")`.
- `job_result_format()` collects `job_result_format_each(job_id, format, header)` into a list.
- Before issuing the HTTP result request, `job_result_format_each()` normalizes every `format` other than exactly `"msgpack"` to `"json"` for backward compatibility. This normalization is API-layer behavior; it is not performed by `Job.result_format(...)`.
- With `store_tmpfile=True`, the effective format must be `"msgpack"`; otherwise it raises `ValueError("store_tmpfile works only when format is msgpack")`.
- Normal streaming requests use `GET /v3/job/result/{job_id}?format={format}&header={header}`. The `header` value is encoded using Python boolean string form, producing `header=False` or `header=True`.
- MessagePack responses are decoded as a stream of MessagePack objects. JSON responses are newline-delimited JSON, one JSON value per line, decoded as UTF-8.
- If the result endpoint response status is not `200`, the method raises through the API error mapper with message `"Get job result failed"` and an empty response body string. Status-specific mapped exceptions such as `NotFoundError`, `AuthError`, `ForbiddenError`, and generic `APIError` should follow the repository’s normal `raise_error(...)` behavior.

**Download behavior:**
- `download_job_result(job_id, path, num_threads=4)` first obtains job metadata with `show_job(job_id)` and uses its `result_size` as the compressed `msgpack.gz` size.
- It downloads `/v3/job/result/{job_id}?format=msgpack.gz` with HTTP `Range` requests and expects partial-content (`206`) range responses on the normal path.
- The bytes written to `path` are still gzip-compressed MessagePack bytes; callers that need rows must gunzip and unpack them.
- `num_threads` controls the concurrent range-download worker count and defaults to `4`.

### Component: Response doubles used by repository tests

The repository includes a test helper `make_raw_response(status, body, headers={})` that returns an object compatible with the API result-reading code. Its returned object has `.read(size=None)` and `.stream(size=None)` methods backed by a mutable byte cursor: `.read(None)` returns all remaining bytes, `.read(size)` returns the next slice, EOF reads return `b""`, and `.stream(size)` yields one chunk from `.read(size)`.

The metadata names `tdclient.test.test_helper.make_raw_response.read` and `tdclient.test.test_helper.make_raw_response.stream` refer to those behaviors on the returned object; they are not standalone importable SDK APIs. Likewise, `tdclient.client.Client.results.result` is an internal local helper name for result-destination listing, not a query-result retrieval API and not a supported import path.

## DB-API 2.0 interface

This ability exposes Treasure Data query execution through a PEP 249-style connection and cursor layer. The public workflow is `tdclient.connect(...)`, `connection.cursor()`, `cursor.execute(...)`, and then standard fetch/metadata methods while the cursor manages Treasure Data job polling underneath.

### Component: Package-level DB-API exports

**Import Path:** `import tdclient`

```python
def tdclient.connect(*args: Any, **kwargs: Any) -> tdclient.connection.Connection: ...
```

`tdclient.connect` is the primary DB-API entry point and returns `tdclient.connection.Connection(*args, **kwargs)`. The package also publishes the DB-API module globals `apilevel = "2.0"`, `threadsafety = 3`, and `paramstyle = "pyformat"`.

PEP 249 exception classes are re-exported from `tdclient.errors` at package level: `Error`, `InterfaceError`, `DatabaseError`, `DataError`, `OperationalError`, `IntegrityError`, `InternalError`, `ProgrammingError`, and `NotSupportedError`. Date/time helpers are also package-level exports: `Date = datetime.date`, `Time = datetime.time`, `Timestamp = datetime.datetime`, `DateFromTicks(ticks)`, `TimeFromTicks(ticks)`, `TimestampFromTicks(ticks)`, and `Binary(string: bytes) -> bytes`. Type constants are strings: `STRING = "string"`, `BINARY = "string"`, `NUMBER = "int"`, `DATETIME = "int"`, and `ROWID = "long"`.

### Component: Connection lifecycle

**Import Path:** primary/tested form `from tdclient import connection; connection.Connection`; also supported `from tdclient.connection import Connection`.

#### Class: `tdclient.connection.Connection`

```python
class Connection:
    def __init__(
        self,
        type: str | None = None,
        db: str | None = None,
        result_url: str | None = None,
        priority: Priority | None = None,
        retry_limit: int | None = None,
        wait_interval: int | None = None,
        wait_callback: Callable[[Cursor], None] | None = None,
        **kwargs: Any,
    ) -> None: ...
```

`tdclient.connection.Connection` owns one `tdclient.api.API` instance. API/transport arguments such as `apikey` and `endpoint` are supplied through `**kwargs` and passed to `API`. Cursor-related options are retained only when non-`None` and later forwarded to new cursors: `type`, `db`, `result_url`, `priority`, `retry_limit`, `wait_interval`, and `wait_callback`.

Methods and properties:

- `tdclient.connection.Connection.api` (`@property`) -> `tdclient.api.API`: returns the shared API object.
- `tdclient.connection.Connection.cursor(self) -> tdclient.cursor.Cursor`: creates a cursor over the same API object and forwards the retained cursor options unchanged.
- `tdclient.connection.Connection.close(self) -> None`: closes the shared API transport.
- `tdclient.connection.Connection.commit(self) -> None`: raises `tdclient.errors.NotSupportedError` with no message contract.
- `tdclient.connection.Connection.rollback(self) -> None`: raises `tdclient.errors.NotSupportedError` with no message contract.
- Context management: `__enter__` returns the connection; `__exit__` closes the API and does not suppress exceptions.

### Component: Cursor execution, polling, and fetching

**Import Path:** primary/tested form `from tdclient import cursor; cursor.Cursor`; also supported `from tdclient.cursor import Cursor`.

#### Class: `tdclient.cursor.Cursor`

```python
class Cursor:
    def __init__(
        self,
        api: API,
        wait_interval: int = 5,
        wait_callback: Callable[[Cursor], None] | None = None,
        **kwargs: Any,
    ) -> None: ...
```

`tdclient.cursor.Cursor` stores the API object, query options from `**kwargs`, and polling controls. Initial state is: no executed job, no rows loaded, row position `0`, `tdclient.cursor.Cursor.rowcount == -1`, and `tdclient.cursor.Cursor.description == []`.

Core properties:

- `tdclient.cursor.Cursor.api` (`@property`) -> `API`: returns the underlying API object.
- `tdclient.cursor.Cursor.description` (`@property`) -> `list[Any]`: result metadata. Before execution it is `[]`; after success it is a list of 7-tuples `(column_name, None, None, None, None, None, None)` derived from `hive_result_schema`.
- `tdclient.cursor.Cursor.rowcount` (`@property`) -> `int`: `-1` before rows are loaded, then the number of loaded rows after successful execution.

Execution methods:

```python
def execute(self, query: str, args: dict[str, Any] | None = None) -> Any: ...
def executemany(self, operation: str, seq_of_parameters: list[dict[str, Any]]) -> list[Any]: ...
def _check_executed(self) -> None: ...
def _do_execute(self) -> None: ...
def _result_description(self, result_schema: list[Any] | None) -> list[tuple[Any, ...]]: ...
```

- `tdclient.cursor.Cursor.execute` supports only mapping-style formatting: `args=None` leaves the query unchanged; a `dict` applies `query.format(**args)`; any other non-`None` `args` raises `tdclient.errors.NotSupportedError` before submitting a query. It calls `api.query(formatted_query, **query_kwargs)`, stores the returned job id value unchanged, resets rows/position/rowcount/description, waits through `tdclient.cursor.Cursor._do_execute`, and returns that raw job id value. Although the real API normally returns a string job id, the cursor must not coerce it.
- `tdclient.cursor.Cursor.executemany` calls `execute(operation, args=parameter)` once for each parameter dict and returns the list of per-call return values unchanged.
- `tdclient.cursor.Cursor._check_executed` raises `tdclient.errors.ProgrammingError("execute() first")` if no job has been executed.
- `tdclient.cursor.Cursor._do_execute` first requires an executed job. If rows are already loaded, it is a no-op. Otherwise it polls `api.job_status(job_id)` until a terminal status. On `"success"`, it loads rows from `api.job_result(job_id)`, resets row position to `0`, sets `rowcount`, fetches job metadata with `api.show_job(job_id)`, and fills `description` through `_result_description(job.get("hive_result_schema", []))`. On `"error"` or `"killed"`, it raises `tdclient.errors.InternalError(f"job error: {job_id}: {status}")`. On any other status, it sleeps for `wait_interval`, then invokes `wait_callback(self)` if callable, and polls again.
- `tdclient.cursor.Cursor._result_description` treats `None` as an empty schema; otherwise each schema item contributes one 7-tuple using only `column[0]` as the column name.

Fetch and job inspection methods:

```python
def fetchone(self) -> Any | None: ...
def fetchmany(self, size: int | None = None) -> list[Any]: ...
def fetchall(self) -> list[Any]: ...
def show_job(self) -> dict[str, Any]: ...
def job_status(self) -> str: ...
def job_result(self) -> list[dict[str, Any]]: ...
```

- `tdclient.cursor.Cursor.fetchone` requires prior execution, returns the next row and advances the row position, or returns `None` when exhausted.
- `tdclient.cursor.Cursor.fetchmany` with `size=None` delegates to `fetchall()` even after partial consumption. With an integer `size`, it returns exactly the next `size` rows and advances the row position only if the full slice fits. If it would run past the result window, it raises `tdclient.errors.InternalError` with message format `index out of bound ({current_position} out of {rowcount})`.
- `tdclient.cursor.Cursor.fetchall` requires prior execution, returns all remaining rows and advances to the end, or returns `[]` when already exhausted.
- `tdclient.cursor.Cursor.show_job`, `tdclient.cursor.Cursor.job_status`, and `tdclient.cursor.Cursor.job_result` require prior execution and call `api.show_job(job_id)`, `api.job_status(job_id)`, and `api.job_result(job_id)` respectively for the last executed job.

Unsupported or closing methods:

```python
def callproc(self, procname: str, *parameters: Any) -> None: ...
def nextset(self) -> None: ...
def setinputsizes(self, sizes: Any) -> None: ...
def setoutputsize(self, size: Any, column: Any = None) -> None: ...
def close(self) -> None: ...
```

`tdclient.cursor.Cursor.callproc`, `tdclient.cursor.Cursor.nextset`, `tdclient.cursor.Cursor.setinputsizes`, and `tdclient.cursor.Cursor.setoutputsize` raise `tdclient.errors.NotSupportedError` with no message contract. `tdclient.cursor.Cursor.close` closes the shared API object; because cursors created from a connection share that API, closing one cursor also closes the transport used by the connection and its other cursors.

## Streaming data import

This ability covers direct table imports that upload prepared bytes/streams or convert local record files into the service upload format without creating a bulk-import session. The canonical owner is `tdclient.import_api.ImportAPI`, which is mixed into `tdclient.api.API`; higher-level client and table wrappers expose the same workflow.

### Component: Direct import API

**Import Path:** `from tdclient.import_api import ImportAPI`

#### Class: `tdclient.import_api.ImportAPI`

`tdclient.import_api.ImportAPI` provides the low-level direct import methods available on `tdclient.api.API`. The methods build the import endpoint path, upload the supplied payload, validate the JSON response, and return the server-reported elapsed time.

#### Method: `tdclient.import_api.ImportAPI.import_data`

```python
def import_data(
    self,
    db: str,
    table: str,
    format: DataFormat,
    bytes_or_stream: BytesOrStream,
    size: int,
    unique_id: str | None = None,
) -> float: ...
```

**Behavior:**
- Uploads `bytes_or_stream` to the table import endpoint without converting or rewriting the payload.
- When `unique_id is None`, the request path is `/v3/table/import/{db}/{table}/{format}`.
- When `unique_id` is provided, the request path is `/v3/table/import_with_id/{db}/{table}/{unique_id}/{format}`.
- Path variables are URL-quoted using the same URL-building rules as other API endpoints.
- The upload call shape is exactly `put(path, bytes_or_stream, size)`: no additional headers, parameters, or keyword options are added by this method.
- Any HTTP status outside the 2xx range raises `tdclient.api.APIError` through the normal API error path. The failure prefix is `Import failed`; for a 500 response body `b"error"`, the message is `500: Import failed: error`.
- A successful response must be JSON containing `elapsed_time`. The returned value is always `float(elapsed_time)`, so both JSON numbers and numeric strings are accepted.

### Component: Converted file import

#### Method: `tdclient.import_api.ImportAPI.import_file`

```python
def import_file(
    self,
    db: str,
    table: str,
    format: DataFormat,
    file: FileLike,
    unique_id: str | None = None,
    **kwargs: Any,
) -> float: ...
```

**Behavior:**
- Accepts either a filesystem path or a readable binary file-like object. Path inputs are opened in binary mode.
- Reads records in one of these source formats: `"msgpack"`, `"msgpack.gz"`, `"json"`, `"json.gz"`, `"csv"`, `"csv.gz"`, `"tsv"`, or `"tsv.gz"`.
- Gzip variants are decompressed first, then dispatched to the same base-format reader as the non-gzip variant. Unknown-format checking happens after an optional trailing `.gz` suffix is stripped.
- Unknown formats raise `TypeError("unknown format: {fmt}")`, where `{fmt}` is the dispatch format after stripping `.gz` when present.
- The converted upload is always sent as `"msgpack.gz"` by calling `tdclient.import_api.ImportAPI.import_data(db, table, "msgpack.gz", stream, size, unique_id=unique_id)`. The return value is the float returned by that upload.
- Malformed plain msgpack or JSON input propagates parse failures such as `ValueError`. Malformed gzip-wrapped msgpack or JSON input raises an `IOError`-compatible decompression/read error. CSV/TSV parser exceptions are propagated unchanged and may vary by Python runtime.

**Record conversion compatibility:**
- Each msgpack, JSON, CSV, and TSV record is validated for a `"time"` or `b"time"` key. Records without either key are still processed, but emit `RuntimeWarning('records should have "time" column to import records properly.')`.
- When repacking msgpack records, integer values outside the supported msgpack integer range are represented as strings rather than failing conversion.
- For CSV/TSV input, `columns=None` means the first row is treated as the header. When `columns` is provided, each data row is zipped to that column list; extra cells are ignored and missing cells are omitted.
- CSV/TSV parsing accepts `dialect`, `encoding`, `dtypes`, and `converters` through `**kwargs`. Default inference tries `int`, then `float`, then case-insensitive `true`/`false` booleans, then `""`/`"none"`/`"null"` as `None`, and otherwise keeps the original string. `dtypes` supports `"bool"`, `"float"`, `"int"`, `"str"`, and `"guess"`; a same-column `converters` callable overrides `dtypes`.

### Component: Public entry points and delegation

The same import behavior is available through the main API object because `tdclient.api.API` inherits `tdclient.import_api.ImportAPI`:

```python
API.import_data(self, db: str, table: str, format: DataFormat, bytes_or_stream: BytesOrStream, size: int, unique_id: str | None = None) -> float
API.import_file(self, db: str, table: str, format: DataFormat, file: FileLike, unique_id: str | None = None, **kwargs: Any) -> float
```

The high-level client exposes thin wrappers:

```python
def Client.import_data(
    self,
    db_name: str,
    table_name: str,
    format: DataFormat,
    bytes_or_stream: BytesOrStream,
    size: int,
    unique_id: str | None = None,
) -> float: ...

def Client.import_file(
    self,
    db_name: str,
    table_name: str,
    format: DataFormat,
    file: FileLike,
    unique_id: str | None = None,
) -> float: ...
```

`tdclient.Client` is re-exported from the package root, so `tdclient.Client.import_data` and `tdclient.Client.import_file` delegate to `self.api.import_data(...)` and `self.api.import_file(...)` with the same arguments and return the API result.

Table-bound convenience methods supply the stored database and table names:

```python
def Table.import_data(
    self,
    format: DataFormat,
    bytes_or_stream: FileLike,
    size: int,
    unique_id: str | None = None,
) -> float: ...

def Table.import_file(
    self,
    format: DataFormat,
    file: FileLike,
    unique_id: str | None = None,
) -> float: ...
```

`tdclient.table_model.Table.import_data` calls the owning client with `(self._db_name, self._table_name, format, bytes_or_stream, size, unique_id=unique_id)`, and `tdclient.table_model.Table.import_file` does the same for `(format, file, unique_id=unique_id)`. These wrappers do not add conversion behavior beyond the underlying API method.

## Bulk import sessions

Bulk import sessions provide the batch-oriented ingestion workflow for Treasure Data: create a named session for a database/table, upload prepared or converted parts, freeze uploads, perform the import job, inspect counts and error rows, commit the loaded data, and clean up parts or the session.

### Component: Client-facing bulk import workflow

The public workflow is normally reached through `tdclient.client.Client`, which delegates HTTP work to its API object and wraps session/job payloads as models.

```python
def create_bulk_import(self, name: str, database: str, table: str, params: BulkImportParams | None = None) -> models.BulkImport: ...
def delete_bulk_import(self, name: str) -> bool: ...
def freeze_bulk_import(self, name: str) -> bool: ...
def unfreeze_bulk_import(self, name: str) -> bool: ...
def perform_bulk_import(self, name: str) -> models.Job: ...
def commit_bulk_import(self, name: str) -> bool: ...
def bulk_import_error_records(self, name: str) -> Iterator[dict[str, Any]]: ...
def bulk_import(self, name: str) -> models.BulkImport: ...
def bulk_imports(self) -> list[models.BulkImport]: ...
def bulk_import_upload_part(self, name: str, part_name: str, bytes_or_stream: BytesOrStream, size: int) -> None: ...
def bulk_import_upload_file(self, name: str, part_name: str, format: DataFormat, file: FileLike, **kwargs: Any) -> None: ...
def bulk_import_delete_part(self, name: str, part_name: str) -> bool: ...
def list_bulk_import_parts(self, name: str) -> list[str]: ...
```

Key contracts:
- `create_bulk_import(...)` normalizes `params=None` to `{}`, calls `api.create_bulk_import(name, database, table, params)`, and returns `models.BulkImport(self, name=name, database=database, table=table)` without fetching a full session snapshot.
- `perform_bulk_import(name)` calls `api.perform_bulk_import(name)` and returns `models.Job(self, job_id, "bulk_import", None)`.
- `bulk_import(name)` wraps `api.show_bulk_import(name)` as one `models.BulkImport`; `bulk_imports()` wraps every dict from `api.list_bulk_imports()`.
- Upload/delete/list-part client methods are thin delegations to the API methods with the same arguments.

### Component: Low-level API mixin `tdclient.bulk_import_api.BulkImportAPI`

**Import Path:** `from tdclient.bulk_import_api import BulkImportAPI`

`tdclient.bulk_import_api.BulkImportAPI` is the HTTP-facing mixin used by the main API client for `/v3/bulk_import/...` endpoints. Successful boolean operations generally return `True`; failures are reported through the shared API error mechanism using the exact message prefixes below.

```python
class BulkImportAPI:
    def create_bulk_import(self, name: str, db: str, table: str, params: BulkImportParams | None = None) -> bool: ...
    def delete_bulk_import(self, name: str, params: dict[str, Any] | None = None) -> bool: ...
    def show_bulk_import(self, name: str) -> dict[str, Any]: ...
    def list_bulk_imports(self, params: dict[str, Any] | None = None) -> list[dict[str, Any]]: ...
    def list_bulk_import_parts(self, name: str, params: dict[str, Any] | None = None) -> list[str]: ...
    def bulk_import_upload_part(self, name: str, part_name: str, stream: BytesOrStream, size: int) -> None: ...
    def bulk_import_upload_file(self, name: str, part_name: str, format: DataFormat, file: FileLike, **kwargs: Any) -> None: ...
    def bulk_import_delete_part(self, name: str, part_name: str, params: dict[str, Any] | None = None) -> bool: ...
    def freeze_bulk_import(self, name: str, params: dict[str, Any] | None = None) -> bool: ...
    def unfreeze_bulk_import(self, name: str, params: dict[str, Any] | None = None) -> bool: ...
    def perform_bulk_import(self, name: str, params: dict[str, Any] | None = None) -> str: ...
    def commit_bulk_import(self, name: str, params: dict[str, Any] | None = None) -> bool: ...
    def bulk_import_error_records(self, name: str, params: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]: ...
```

Behavior contracts:
- `tdclient.bulk_import_api.BulkImportAPI.create_bulk_import` posts to create a session for `name`, `db`, and `table`; `params=None` is sent as `{}`. Non-200 responses use `Create bulk import failed`.
- `tdclient.bulk_import_api.BulkImportAPI.delete_bulk_import` deletes a session; `params=None` becomes `{}`. Non-200 responses use `Delete bulk import failed`.
- `tdclient.bulk_import_api.BulkImportAPI.show_bulk_import` requires a JSON response containing at least `status` and returns the decoded dict unchanged. Non-200 responses use `Show bulk import failed`.
- `tdclient.bulk_import_api.BulkImportAPI.list_bulk_imports` requires a top-level `bulk_imports` key and returns that list. Non-200 responses use `List bulk imports failed`.
- `tdclient.bulk_import_api.BulkImportAPI.list_bulk_import_parts` requires a top-level `parts` key and returns that list. Non-200 responses use `List bulk import parts failed`.
- `tdclient.bulk_import_api.BulkImportAPI.bulk_import_upload_part` validates `part_name`, uploads the raw bytes/stream with the supplied `size`, returns `None` on any 2xx response, and uses `Upload a part failed` otherwise.
- `tdclient.bulk_import_api.BulkImportAPI.bulk_import_upload_file` validates `part_name`, converts `file` using the same file-conversion rules as streaming import (`msgpack`, `msgpack.gz`, `json`, `json.gz`, `csv`, `csv.gz`, `tsv`, `tsv.gz`, including CSV/TSV `dtypes` and `converters`), then delegates to `bulk_import_upload_part`; it returns that delegated result, normally `None`.
- `tdclient.bulk_import_api.BulkImportAPI.bulk_import_delete_part` uses the same part-name validation and returns `True` on any 2xx response; failures use `Delete a part failed`.
- `tdclient.bulk_import_api.BulkImportAPI.freeze_bulk_import` and `tdclient.bulk_import_api.BulkImportAPI.unfreeze_bulk_import` default `params` to `{}`, require HTTP 200, and use `Freeze bulk import failed` / `Unfreeze bulk import failed`.
- `tdclient.bulk_import_api.BulkImportAPI.perform_bulk_import` defaults `params` to `{}`, requires a JSON `job_id`, and returns `str(job_id)` so numeric IDs such as `12345` become `"12345"`. Failures use `Perform bulk import failed`.
- `tdclient.bulk_import_api.BulkImportAPI.commit_bulk_import` defaults `params` to `{}`, requires HTTP 200, and uses `Commit bulk import failed` on failure.
- `tdclient.bulk_import_api.BulkImportAPI.bulk_import_error_records` reads a gzip-compressed msgpack response and yields decoded rows. Non-200 responses use `Failed to get bulk import error records`.

Part-name validation raises `ValueError` with exact messages:
- `part names cannot contain multiple periods: 'bad.part.name'` when more than one period is present.
- `part name must not contain '/': 'bad/part.name'` when `/` appears after index 0. A leading slash is not rejected by this validator.

### Component: Session model `tdclient.bulk_import_model.BulkImport`

**Import Paths:** primary `from tdclient.bulk_import_model import BulkImport`; public alias `from tdclient import models; models.BulkImport`

`tdclient.bulk_import_model.BulkImport` stores one session snapshot and delegates lifecycle operations back to its bound client.

```python
class BulkImport(Model):
    STATUS_UPLOADING = "uploading"
    STATUS_PERFORMING = "performing"
    STATUS_READY = "ready"
    STATUS_COMMITTING = "committing"
    STATUS_COMMITTED = "committed"

    def __init__(self, client: Client, **kwargs: Any) -> None: ...
    def update(self) -> None: ...
```

Constructor and state:
- `kwargs` must include `name`; omitting it raises the normal missing-key error.
- `database`, `table`, `status`, `upload_frozen`, `job_id`, `valid_records`, `error_records`, `valid_parts`, and `error_parts` are optional snapshot fields.
- Property accessors expose the stored values without coercion; for example count fields may be integers, strings, or `None` depending on the supplied payload.
- `update()` calls `client.api.show_bulk_import(self.name)` and replaces the cached snapshot fields with the returned data.

Properties include `tdclient.bulk_import_model.BulkImport.name`, `tdclient.bulk_import_model.BulkImport.database`, `tdclient.bulk_import_model.BulkImport.table`, `tdclient.bulk_import_model.BulkImport.status`, `tdclient.bulk_import_model.BulkImport.job_id`, `tdclient.bulk_import_model.BulkImport.valid_records`, `tdclient.bulk_import_model.BulkImport.error_records`, `tdclient.bulk_import_model.BulkImport.valid_parts`, `tdclient.bulk_import_model.BulkImport.error_parts`, and `tdclient.bulk_import_model.BulkImport.upload_frozen`.

#### Model lifecycle and part methods

```python
def delete(self) -> bool: ...
def freeze(self) -> bool: ...
def unfreeze(self) -> bool: ...
def perform(self, wait: bool = False, wait_interval: int = 5, wait_callback: Callable[[Job], None] | None = None, timeout: float | None = None) -> Job: ...
def commit(self, wait: bool = False, wait_interval: int = 5, timeout: float | None = None) -> bool: ...
def error_record_items(self) -> Iterator[dict[str, Any]]: ...
def upload_part(self, part_name: str, bytes_or_stream: FileLike, size: int) -> Any: ...
def upload_file(self, part_name: str, fmt: str, file_like: FileLike, **kwargs: Any) -> Any: ...
def delete_part(self, part_name: str) -> bool: ...
def list_parts(self) -> list[str]: ...
```

- `tdclient.bulk_import_model.BulkImport.delete` returns `client.delete_bulk_import(self.name)` without refreshing.
- `tdclient.bulk_import_model.BulkImport.freeze`, `tdclient.bulk_import_model.BulkImport.unfreeze`, `tdclient.bulk_import_model.BulkImport.upload_part`, `tdclient.bulk_import_model.BulkImport.upload_file`, `tdclient.bulk_import_model.BulkImport.delete_part`, and `tdclient.bulk_import_model.BulkImport.list_parts` call the corresponding client method, then `update()`, then return the delegated result. For uploads, that result is normally `None`.
- `tdclient.bulk_import_model.BulkImport.perform` calls `update()` before checking state. If `upload_frozen` is not truthy, it raises `RuntimeError(f'bulk import session "{self.name}" is not frozen')`. Otherwise it calls `client.perform_bulk_import(self.name)`, optionally calls `job.wait(timeout=timeout, wait_interval=wait_interval, wait_callback=wait_callback)`, then refreshes and returns the `Job`. The `wait_callback` is passed through to `Job.wait` and receives the `Job` instance.
- `tdclient.bulk_import_model.BulkImport.commit` first calls `client.commit_bulk_import(self.name)`. With `wait=False`, it refreshes once and returns the delegated boolean. With `wait=True`, it checks the cached `_status` against `STATUS_COMMITTED`; while not committed it enforces `timeout`, sleeps `wait_interval`, calls `update()`, and repeats. Timeout raises `RuntimeError("timeout")`.
- `tdclient.bulk_import_model.BulkImport.error_record_items` yields directly from `client.bulk_import_error_records(self.name)`.

A typical public lifecycle is: `create_bulk_import(...)`, upload one or more files or parts, `freeze()`, `perform(wait=True)`, inspect `error_records`/`valid_records` or `error_record_items()`, `commit(wait=True)`, and optionally `delete()`.

## File parsing and import conversion

This ability defines the shared local-file parsing rules used before Treasure Data uploads: records are read from msgpack, JSON, CSV, or TSV input, optionally decompressed, validated, type-coerced where applicable, and repacked as a gzip-compressed msgpack stream for `ImportAPI.import_file` and bulk-import file upload workflows.

### Component: CSV/TSV record parsing

#### Function: `tdclient.util.read_csv_records`

**Import Path**: `from tdclient.util import read_csv_records`

**Signature:**
```python
def read_csv_records(
    csv_reader: Iterator[dict[str, str]],
    dtypes: dict[str, str] | None = None,
    converters: dict[str, Callable[[str], Any]] | None = None,
    **kwargs: Any,
) -> Iterator[dict[str, Any]]: ...
```

**Behavior:**
- Consumes an iterator of row dictionaries whose values are CSV/TSV strings and yields one parsed record dictionary per row.
- Supported `dtypes` values are exactly: `"bool"`, `"float"`, `"int"`, `"str"`, and `"guess"`. These map to the corresponding parsing callable, with `"guess"` using the default inference described below.
- If an unsupported dtype is supplied, iteration raises `ValueError` with this message shape:
  `Unrecognized dtype 'bad', must be one of 'bool', 'float', 'guess', 'int', 'str'`.
- `converters` maps column names to callables that receive the original string value. If a column appears in both `dtypes` and `converters`, the converter callable wins. Exceptions from converter callables are propagated unchanged.
- Columns not named in either `dtypes` or `converters` use default inference.

**Default inference contract:**
The default parser tries conversions in this order: `int`, then `float`, then booleans from case-insensitive `"true"`/`"false"`, then `None` from `""`, `"none"`, or `"null"` case-insensitively, and finally the original string. Consequences include `"0001" -> 1`, `"1.0" -> 1.0`, `"true" -> True`, `"false" -> False`, `"none" -> None`, and `"" -> None`.

**Validation and warnings:**
Each yielded record is validated for a time column. If neither `'time'` nor `b'time'` is present, parsing continues but emits a `RuntimeWarning` with the exact message:
`records should have "time" column to import records properly.`

### Component: Shared file-conversion behavior

The API layer that backs `ImportAPI.import_file` and `BulkImportAPI.bulk_import_upload_file` accepts either a filesystem path (`str`/path-like bytes as supported by `open`) or a binary file-like object with `.read()`. For compressed formats, gzip decompression is applied before parsing regardless of whether the input is a path or a file-like object.

**Supported source formats:**
- `ImportAPI.import_file`: `"msgpack"`, `"msgpack.gz"`, `"json"`, `"json.gz"`, `"csv"`, `"csv.gz"`, `"tsv"`, `"tsv.gz"`.
- Bulk-import file upload uses the same conversion semantics for the documented uncompressed input set `"msgpack"`, `"json"`, `"csv"`, and `"tsv"`; CSV/TSV `dtypes` and `converters` are forwarded into `tdclient.util.read_csv_records`.

**Parsing rules:**
- Msgpack input is a stream of top-level record objects, not one outer list. JSON input is newline-delimited UTF-8 JSON, one record per line.
- CSV and TSV can be parsed with explicit `columns=[...]`, in which case each row is zipped to those column names, or without `columns`, in which case the first row supplies headers. CSV defaults to `csv.excel`; TSV uses `csv.excel_tab`. `encoding` defaults to `"utf-8"`.
- All record formats use the same time-column warning behavior described for `read_csv_records`.
- The converted upload payload is a gzip-compressed msgpack stream of individual records and is rewound before the caller measures and uploads it as `"msgpack.gz"`.
- During msgpack packing, integer values outside `-(1 << 63) < value < (1 << 64)` are converted to strings. This normalization is recursive through dictionaries, lists, and tuples.

**Errors:**
- Unknown formats raise `TypeError` with message `unknown format: {fmt}`, where `{fmt}` is the base format name after removing a `.gz` suffix if present.
- Malformed uncompressed msgpack or JSON input propagates the underlying parse failure, commonly `ValueError`.
- Malformed gzip-wrapped input propagates gzip/decompression errors, commonly `IOError`.
- Malformed CSV/TSV exceptions are not normalized; exact exception type and message can vary with the Python CSV implementation.

### Component: Compatibility helper functions in `tdclient.test.test_helper`

These helpers are part of the repository’s compatibility surface for constructing byte-level import fixtures. They are intentionally small and should round-trip with the conversion behavior above.

#### `tdclient.test.test_helper.msgpackb`
**Import Path**: `from tdclient.test.test_helper import msgpackb`
```python
def msgpackb(lis): ...
```
Returns msgpack streaming `bytes` for the sequence of record dictionaries in `lis`; it packs each record as a top-level msgpack object rather than packing `lis` as one outer array. It follows the same recursive oversized-integer normalization used for upload conversion.

#### `tdclient.test.test_helper.msgunpackb`
**Import Path**: `from tdclient.test.test_helper import msgunpackb`
```python
def msgunpackb(bytes): ...
```
Unpacks msgpack streaming `bytes` with string keys/values decoded normally (`raw=False`) and returns `list` of the top-level objects.

#### `tdclient.test.test_helper.jsonb`
**Import Path**: `from tdclient.test.test_helper import jsonb`
```python
def jsonb(lis): ...
```
Serializes each item in `lis` as UTF-8 JSON followed by `b"\n"`, returning newline-delimited JSON `bytes`.

#### `tdclient.test.test_helper.csvb`
**Import Path**: `from tdclient.test.test_helper import csvb`
```python
def csvb(lis, columns=[], dialect=csv.excel, encoding="utf-8"): ...
```
Writes CSV rows in the exact order of `columns` and returns the resulting text encoded with `encoding`. Each cell value is obtained from `item.get(column)`, so missing keys do not raise during lookup.

#### `tdclient.test.test_helper.dcsvb`
**Import Path**: `from tdclient.test.test_helper import dcsvb`
```python
def dcsvb(lis, dialect=csv.excel, encoding="utf-8"): ...
```
Writes headered CSV `bytes`: header columns come from `lis[0].keys()` in their dictionary order, then each dictionary row is written under those headers. Empty-list behavior is not part of the compatibility contract.

#### `tdclient.test.test_helper.tsvb`
**Import Path**: `from tdclient.test.test_helper import tsvb`
```python
def tsvb(lis, columns=[], encoding="utf-8"): ...
```
TSV analogue of `tdclient.test.test_helper.csvb`, using tab-separated CSV dialect, explicit `columns` order, and encoded `bytes` output.

#### `tdclient.test.test_helper.dtsvb`
**Import Path**: `from tdclient.test.test_helper import dtsvb`
```python
def dtsvb(lis, encoding="utf-8"): ...
```
Headered TSV analogue of `tdclient.test.test_helper.dcsvb`, with headers from the first record’s keys and encoded `bytes` output.

#### `tdclient.test.test_helper.gzipb`
**Import Path**: `from tdclient.test.test_helper import gzipb`
```python
def gzipb(bytes): ...
```
Returns gzip-compatible compressed `bytes` for the input byte string.

#### `tdclient.test.test_helper.gunzipb`
**Import Path**: `from tdclient.test.test_helper import gunzipb`
```python
def gunzipb(bytes): ...
```
Returns decompressed `bytes` for gzip-compatible input and round-trips with `tdclient.test.test_helper.gzipb`.

## Scheduled query management

This ability covers saved scheduled queries: creating/updating schedule definitions, listing them as model objects, manually triggering scheduled runs, deleting schedules, and reading schedule history as job-like objects with a `scheduled_at` value.

### Component: Low-level schedule API transport

**Import Path:** `from tdclient.schedule_api import ScheduleAPI`

`tdclient.schedule_api.ScheduleAPI` is the schedule endpoint mixin used by the low-level API client. It returns raw normalized dictionaries or tuples; `tdclient.client.Client` is responsible for wrapping those values into models.

#### `tdclient.schedule_api.ScheduleAPI.create_schedule`

```python
def create_schedule(self, name: str, params: ScheduleParams | None = None) -> datetime.datetime | None: ...
```

- POSTs to `/v3/schedule/create/{name}` with a copy of `params`, or `{}` when `params is None`.
- If the submitted parameters do not contain `type`, it adds `type="hive"` before sending.
- Requires response JSON key `start` and returns that value parsed as a date/time. If `start` is `None`, blank, or whitespace, it uses the fallback string `"1970-01-01T00:00:00Z"` and returns the parsed Unix epoch in UTC.
- Non-`200` responses raise through the API error path with message prefix `"Create schedule failed"`.

#### `tdclient.schedule_api.ScheduleAPI.delete_schedule`

```python
def delete_schedule(self, name: str) -> tuple[str, str]: ...
```

- POSTs to `/v3/schedule/delete/{name}`.
- Requires response JSON keys `cron` and `query`.
- Returns `(cron, query)` exactly as provided by the response.
- Non-`200` responses use message prefix `"Delete schedule failed"`.

#### `tdclient.schedule_api.ScheduleAPI.list_schedules`

```python
def list_schedules(self) -> list[dict[str, Any]]: ...
```

- GETs `/v3/schedule/list` and requires top-level JSON key `schedules`.
- Returns a list of copied schedule dictionaries. Publicly relevant keys include `name`, `cron`, `query`, `database`, `result`, `timezone`, `delay`, `created_at`, `type`, `user_name`, `priority`, `retry_limit`, `next_time`, and any supplied `org_name`.
- If `timezone` is absent, it is added as `"UTC"`.
- `created_at` and `next_time` are parsed to date/time objects; missing, `None`, blank, or whitespace values become the parsed UTC epoch `1970-01-01T00:00:00Z`.
- Non-`200` responses use exact error text like `"500: List schedules failed: error"` for status `500` and body `b"error"`.

#### `tdclient.schedule_api.ScheduleAPI.update_schedule`

```python
def update_schedule(self, name: str, params: ScheduleParams | None = None) -> None: ...
```

- POSTs to `/v3/schedule/update/{name}` with `params` copied to a dict, or `{}` when omitted.
- Does not inject a default `type`.
- On HTTP `200`, returns `None` and does not require or parse a response body.
- Non-`200` responses use message prefix `"Update schedule failed"`.

#### `tdclient.schedule_api.ScheduleAPI.history`

```python
def history(self, name: str, _from: int = 0, to: int | None = None) -> list[tuple[Any, ...]]: ...
```

- GETs `/v3/schedule/history/{name}`.
- Query parameters are string values. If `_from is not None`, sends `{"from": str(_from)}`; if `to is not None`, also sends `{"to": str(to)}`. Passing `_from=None` to this API method suppresses the `from` parameter.
- Requires top-level JSON key `history`.
- Returns one tuple per history item in this exact order: `(scheduled_at, job_id, type, status, query, start_at, end_at, result_url, priority, database)`.
- `type` defaults to `"?"`; `job_id`, `status`, `query`, `result_url` (from response key `result`), `priority`, and `database` are pass-through values. `scheduled_at`, `start_at`, and `end_at` are parsed date/time values, with missing/blank/null values falling back to the UTC epoch.
- Non-`200` responses use message prefix `"List history failed"`.

#### `tdclient.schedule_api.ScheduleAPI.run_schedule`

```python
def run_schedule(self, name: str, time: int, num: int | None = None) -> list[tuple[Any, Any, datetime.datetime | None]]: ...
```

- POSTs to `/v3/schedule/run/{name}/{time}`.
- Sends `{}` when `num is None`; otherwise sends `{"num": num}` without client-side type or range validation.
- Requires top-level JSON key `jobs`.
- Returns tuples `(job_id, type, scheduled_at)`. `job_id` is not coerced, `type` defaults to `"?"`, and `scheduled_at` is parsed with the same UTC-epoch fallback used for other schedule timestamps.
- Non-`200` responses use message prefix `"Run schedule failed"`.

`tdclient.types.ScheduleParams` is the typed parameter dictionary used by create/update calls. Supported keys are `type`, `query`, `database`, `result`, `cron`, `timezone`, `delay`, `priority`, `retry_limit`, `engine_version`, and `pool_name`.

### Component: Schedule and scheduled-run models

**Import Paths:** primary direct imports are `from tdclient.schedule_model import Schedule, ScheduledJob`; public aliases are also available as `from tdclient import models` then `models.Schedule` and `models.ScheduledJob`.

#### Class: `tdclient.schedule_model.ScheduledJob`

```python
class ScheduledJob(Job):
    def __init__(
        self,
        client: Client,
        scheduled_at: Any,
        job_id: str,
        type: str,
        query: str | None,
        **kwargs: Any,
    ) -> None: ...
```

`tdclient.schedule_model.ScheduledJob` subclasses the normal job model and adds `tdclient.schedule_model.ScheduledJob.scheduled_at`. The constructor stores `scheduled_at` as provided and the property returns that stored value without runtime coercion, so direct construction can use either parsed date/time objects or other compatible test/dummy values. Inherited job fields such as `id`, `job_id`, `type`, `query`, `result_url`, `start_at`, `end_at`, `priority`, and `database` come from the `Job` constructor and `**kwargs`.

#### Class: `tdclient.schedule_model.Schedule`

```python
class Schedule(Model):
    def __init__(self, client: Client, *args: Any, **kwargs: Any) -> None: ...
```

`tdclient.schedule_model.Schedule` is a permissive container for one saved scheduled query. The positional compatibility form is `Schedule(client, name, cron, query, **kwargs)`. With no positional arguments, `name`, `cron`, and `query` are read from keyword arguments. Other recognized keyword fields are stored without runtime coercion.

Public properties:
- `tdclient.schedule_model.Schedule.name` -> stored schedule name.
- `tdclient.schedule_model.Schedule.cron` -> cron string, or `None` for a saved query that is not scheduled.
- `tdclient.schedule_model.Schedule.query` -> SQL text.
- `tdclient.schedule_model.Schedule.database` -> target database.
- `tdclient.schedule_model.Schedule.result_url` -> stored result destination. If keyword `result_url` is supplied, it takes precedence over `result`; otherwise `result` is used.
- `tdclient.schedule_model.Schedule.timezone`, `tdclient.schedule_model.Schedule.delay`, `tdclient.schedule_model.Schedule.created_at`, `tdclient.schedule_model.Schedule.next_time`, `tdclient.schedule_model.Schedule.type`, `tdclient.schedule_model.Schedule.retry_limit`, `tdclient.schedule_model.Schedule.org_name`, and `tdclient.schedule_model.Schedule.user_name` each return the corresponding stored value.
- `tdclient.schedule_model.Schedule.priority` always returns a string. Numeric priorities map as `-2 -> "VERY LOW"`, `-1 -> "LOW"`, `0 -> "NORMAL"`, `1 -> "HIGH"`, and `2 -> "VERY HIGH"`; any other stored value falls back to `str(value)`, including `None -> "None"`.

```python
def run(self, time: int, num: int | None = None) -> list[ScheduledJob]: ...
```

`tdclient.schedule_model.Schedule.run` delegates to `self._client.run_schedule(self.name, time, num)` and returns that list of `ScheduledJob` objects. It does not enforce the documented service-side limit on `num`.

### Component: Client-facing scheduled-query workflow

The public `tdclient.client.Client` methods delegate to `tdclient.schedule_api.ScheduleAPI` and perform validation/model wrapping:

```python
def create_schedule(self, name: str, params: ScheduleParams | None = None) -> datetime.datetime | None: ...
def delete_schedule(self, name: str) -> tuple[str, str]: ...
def schedules(self) -> list[models.Schedule]: ...
def update_schedule(self, name: str, params: ScheduleParams | None = None) -> None: ...
def history(self, name: str, _from: int | None = None, to: int | None = None) -> list[models.ScheduledJob]: ...
def run_schedule(self, name: str, time: int, num: int) -> list[models.ScheduledJob]: ...
```

- `Client.create_schedule` treats `params=None` as `{}` for validation and requires both `cron` and `query`. Missing keys raise `ValueError("'cron' option is required")` or `ValueError("'query' option is required")`. On success it returns `api.create_schedule(name, params)`.
- `Client.delete_schedule` returns `api.delete_schedule(name)`, i.e. the `(cron, query)` tuple from the low-level API.
- `Client.schedules()` calls `api.list_schedules()` and returns `[models.Schedule(self, **m) for m in result]`.
- `Client.update_schedule` treats `params=None` as `{}`, calls `api.update_schedule(name, params)`, and returns `None`.
- `Client.history(name, _from=None, to=None)` calls `api.history(name, _from or 0, to)`, so the client layer converts falsey `_from` values such as `None` to `0` before delegating. Each returned history tuple becomes `models.ScheduledJob(self, scheduled_at, job_id, type, query, **job_param)`. The populated inherited job fields are `start_at`, `end_at`, `result_url`, `priority`, and `database`; `url`, `debug`, `cpu_time`, `result_size`, `result`, `hive_result_schema`, `retry_limit`, and `org_name` are set to `None`.
- `Client.run_schedule(name, time, num)` passes all three arguments through to `api.run_schedule` without validation and wraps each `(job_id, type, scheduled_at)` as `models.ScheduledJob(self, scheduled_at, job_id, type, None)`. It does not fetch additional job metadata.

The exact public names participating in this ability are `tdclient.schedule_model.Schedule`, `tdclient.schedule_model.ScheduledJob`, `tdclient.schedule_api.ScheduleAPI`, `tdclient.schedule_api.ScheduleAPI.create_schedule`, `tdclient.schedule_api.ScheduleAPI.delete_schedule`, `tdclient.schedule_api.ScheduleAPI.list_schedules`, `tdclient.schedule_api.ScheduleAPI.update_schedule`, `tdclient.schedule_api.ScheduleAPI.history`, `tdclient.schedule_api.ScheduleAPI.run_schedule`, `tdclient.schedule_model.Schedule.name`, `tdclient.schedule_model.Schedule.cron`, `tdclient.schedule_model.Schedule.query`, `tdclient.schedule_model.Schedule.database`, `tdclient.schedule_model.Schedule.result_url`, `tdclient.schedule_model.Schedule.timezone`, `tdclient.schedule_model.Schedule.delay`, `tdclient.schedule_model.Schedule.priority`, `tdclient.schedule_model.Schedule.retry_limit`, `tdclient.schedule_model.Schedule.org_name`, `tdclient.schedule_model.Schedule.user_name`, `tdclient.schedule_model.Schedule.run`, and `tdclient.schedule_model.ScheduledJob.scheduled_at`.

## Result destination management

This ability manages saved result-destination definitions that jobs and schedules can reference by name. The workflow has three public layers: low-level result endpoint methods on `tdclient.result_api.ResultAPI`/`tdclient.api.API`, convenience wrappers on `tdclient.client.Client`, and lightweight `tdclient.result_model.Result` objects exposed through `tdclient.models.Result`.

### Component: Result destination API

**Import Path**: `from tdclient.result_api import ResultAPI`

#### Class: `tdclient.result_api.ResultAPI`

`tdclient.result_api.ResultAPI` is mixed into the main API client, so the same methods are also available through `tdclient.api.API` instances.

```python
class ResultAPI:
    def list_result(self) -> list[tuple[str, str, None]]: ...
    def create_result(
        self,
        name: str,
        url: str,
        params: ResultParams | None = None,
    ) -> bool: ...
    def delete_result(self, name: str) -> bool: ...
```

#### `tdclient.result_api.ResultAPI.list_result`

Fetches all configured result destinations with `GET /v3/result/list`.

**Returns:** `list[tuple[str, str, None]]`, where each tuple is `(name, url, org_name_placeholder)`. The third tuple element is always `None` for compatibility; it is not taken from any `organization` field in the server payload.

**Raises:** non-`200` responses raise the API-layer exception path, normally `tdclient.api.APIError`, with message prefix `List result table failed`; for example a `500` response body `b"error"` produces `"500: List result table failed: error"`. The JSON body must contain a top-level `results` field.

#### `tdclient.result_api.ResultAPI.create_result`

Creates a named saved result destination with `POST /v3/result/create/{name}`.

**Parameters:**
- `name`: saved result/authentication name. It is inserted as a URL path segment using the repository URL-quoting rules, so reserved characters such as `/` are escaped.
- `url`: result output URL. This explicit argument always wins over any `"url"` key in `params`.
- `params`: optional extra parameters, typed by `tdclient.types.ResultParams` (`name`, `url`, `user`, `password` are supported keys). The method starts from `{}` when `params is None`; otherwise it uses a shallow copy before adding/overwriting `"url"`, so the caller’s dictionary is not mutated.

**Returns:** `True` on HTTP `200`.

**Raises:** non-`200` responses raise the API-layer exception path with message prefix `Create result table failed`.

#### `tdclient.result_api.ResultAPI.delete_result`

Deletes a saved result destination with `POST /v3/result/delete/{name}`.

**Parameters:**
- `name`: saved result/authentication name. It is URL-escaped when inserted into the endpoint path.

**Returns:** `True` on HTTP `200`.

**Raises:** non-`200` responses raise the API-layer exception path with message prefix `Delete result table failed`.

### Component: Result destination model

**Import Paths**:
- Canonical: `from tdclient.result_model import Result`
- Public alias: `from tdclient import models; models.Result`

#### Class: `tdclient.result_model.Result`

```python
class Result(Model):
    def __init__(
        self,
        client: Client,
        name: str,
        url: str,
        org_name: str | None,
    ) -> None: ...
```

`tdclient.result_model.Result` is the lightweight model returned by `Client.results()`. `tdclient.models.Result` must be the same public alias.

**Properties:**
- `tdclient.result_model.Result.name -> str`: returns the saved result name exactly as passed to the constructor.
- `tdclient.result_model.Result.url -> str`: returns the destination URL exactly as passed to the constructor.
- `tdclient.result_model.Result.org_name -> str | None`: returns the organization-name compatibility value exactly as passed to the constructor. In the current list-result flow this value is normally `None` because `tdclient.result_api.ResultAPI.list_result` always emits `None` in the third tuple slot.

The model participates in the shared model base only by retaining the client reference and exposing constructor values through read-only properties; it performs no additional validation or refresh behavior for this ability.

### Component: Client-facing workflow

**Import Path**: `from tdclient.client import Client`

`tdclient.client.Client` exposes the public convenience methods used by normal callers:

```python
def results(self) -> list[tdclient.models.Result]: ...
def create_result(
    self,
    name: str,
    url: str,
    params: ResultParams | None = None,
) -> bool: ...
def delete_result(self, name: str) -> bool: ...
```

- `Client.results()` calls `self.api.list_result()` and converts each `(name, url, org_name)` tuple into `tdclient.models.Result(self, name, url, org_name)`, preserving the tuple values.
- `Client.create_result(name, url, params=None)` normalizes `params=None` to `{}` before delegating to `self.api.create_result(name, url, params)`, and returns the delegated boolean result.
- `Client.delete_result(name)` delegates to `self.api.delete_result(name)` and returns the delegated boolean result.

Supporting role: `tdclient.result_api.ResultAPI.create_result`, `tdclient.result_api.ResultAPI.delete_result`, and `tdclient.result_api.ResultAPI.list_result` define the low-level result destination behavior consumed by these client wrappers; `tdclient.result_model.Result.name`, `tdclient.result_model.Result.url`, and `tdclient.result_model.Result.org_name` define the model fields exposed to callers.

## User and API key administration

This ability covers account administration for Treasure Data users: authenticating username/password credentials to obtain an API key, listing account users, adding/removing users, and managing per-user API keys. The workflow is exposed through the low-level `tdclient.user_api.UserAPI` mixin on `tdclient.api.API`, the high-level `tdclient.client.Client` wrappers, and the user model `tdclient.user_model.User` / `tdclient.models.User`.

### Component: User model representation

**Import Paths:** primary `from tdclient.user_model import User`; public alias `from tdclient import models; models.User` (`tdclient.models.User` is the same class as `tdclient.user_model.User`).

#### Class: `tdclient.user_model.User`

```python
class User(Model):
    def __init__(
        self,
        client: Client,
        name: str,
        org_name: str,
        role_names: list[str],
        email: str,
        **kwargs: Any,
    ) -> None: ...
```

`tdclient.user_model.User` stores the values passed at construction and exposes them unchanged through read-only properties:

- `tdclient.user_model.User.name -> str`: user name.
- `tdclient.user_model.User.org_name -> str`: organization name value as supplied.
- `tdclient.user_model.User.role_names -> list[str]`: role-name list value as supplied.
- `tdclient.user_model.User.email -> str`: e-mail address.

The model performs no normalization of these fields. In the normal `Client.users()` list flow, the lower-level API supplies compatibility placeholders for fields the service response does not include, so `org_name` and `role_names` are passed through as `None` rather than being converted to `""` or `[]`.

### Component: Low-level user and API-key REST methods

**Import Path:** `from tdclient.user_api import UserAPI`

#### Class: `tdclient.user_api.UserAPI`

`tdclient.user_api.UserAPI` is mixed into the shared HTTP API client. Its methods use the common API-layer `get`, `post`, `checked_json`, and `raise_error` behavior; non-200 responses are raised through the shared error formatter using the exact message prefixes listed below.

```python
class UserAPI:
    def authenticate(self, user: str, password: str) -> str: ...
    def list_users(self) -> list[tuple[str, None, None, str]]: ...
    def add_user(self, name: str, org: str, email: str, password: str) -> bool: ...
    def remove_user(self, name: str) -> bool: ...
    def list_apikeys(self, name: str) -> list[str]: ...
    def add_apikey(self, name: str) -> bool: ...
    def remove_apikey(self, name: str, apikey: str) -> bool: ...
```

- `tdclient.user_api.UserAPI.authenticate(user, password)` posts to `/v3/user/authenticate` with `{"user": user, "password": password}`. On HTTP 200 it requires JSON field `apikey` and returns that string. Non-200 responses use prefix `Authentication failed`.
- `tdclient.user_api.UserAPI.list_users()` gets `/v3/user/list`, requires JSON field `users`, and returns a list of 4-tuples `(name, None, None, email)`. The two `None` positions are compatibility placeholders for organization and roles. Non-200 responses use prefix `List users failed`; for a generic 500 body `b"error"`, the shared API error message is `"500: List users failed: error"`.
- `tdclient.user_api.UserAPI.add_user(name, org, email, password)` posts to `/v3/user/add/{name}` with `{"organization": org, "email": email, "password": password}`. Any HTTP 200 returns `True`; the response body is ignored. Non-200 responses use prefix `Adding user failed`.
- `tdclient.user_api.UserAPI.remove_user(name)` posts to `/v3/user/remove/{name}`. Any HTTP 200 returns `True`; the response body is ignored. Non-200 responses use prefix `Removing user failed`.
- `tdclient.user_api.UserAPI.list_apikeys(name)` gets `/v3/user/apikey/list/{name}`, requires JSON field `apikeys`, and returns that list of strings. Non-200 responses use prefix `List API keys failed`.
- `tdclient.user_api.UserAPI.add_apikey(name)` posts to `/v3/user/apikey/add/{name}`. Any HTTP 200 returns `True`; the response body is ignored. Non-200 responses use prefix `Adding API key failed`.
- `tdclient.user_api.UserAPI.remove_apikey(name, apikey)` posts to `/v3/user/apikey/remove/{name}` with `{"apikey": apikey}`. Any HTTP 200 returns `True`; the response body is ignored. Non-200 responses use prefix `Removing API key failed`.

All path variables are URL-quoted consistently with the rest of the SDK’s API path construction.

### Component: High-level client wrappers

**Import Paths:** `from tdclient.client import Client`; also available as `from tdclient import Client` and via `from tdclient import client; client.Client`.

`tdclient.client.Client` exposes the user-administration workflow by delegating to its configured `api` object.

```python
class Client:
    def users(self) -> list[tdclient.models.User]: ...
    def add_user(self, name: str, org: str, email: str, password: str) -> bool: ...
    def remove_user(self, name: str) -> bool: ...
    def list_apikeys(self, name: str) -> list[str]: ...
    def add_apikey(self, name: str) -> bool: ...
    def remove_apikey(self, name: str, apikey: str) -> bool: ...
```

- `Client.users()` calls `self.api.list_users()`. Each returned tuple is consumed positionally as `(name, org, roles, email)` and wrapped as `tdclient.models.User(self, name, org, roles, email)`. The returned list preserves that mapping and does not normalize `None` placeholders.
- `Client.add_user(name, org, email, password)`, `Client.remove_user(name)`, `Client.list_apikeys(name)`, `Client.add_apikey(name)`, and `Client.remove_apikey(name, apikey)` forward the same arguments to the corresponding `tdclient.user_api.UserAPI.add_user`, `tdclient.user_api.UserAPI.remove_user`, `tdclient.user_api.UserAPI.list_apikeys`, `tdclient.user_api.UserAPI.add_apikey`, and `tdclient.user_api.UserAPI.remove_apikey` methods and return their results unchanged.

The user/API-key methods rely on the shared transport error contract documented for `tdclient.api.API`: the listed prefixes are passed to `raise_error`, which maps status codes to the SDK API exception classes and formats generic API errors as `"<status>: <prefix>: <body>"`.

## Data connector workflows

This ability covers Treasure Data bulk-load connector workflows: guessing and previewing connector configs, issuing one-off bulk-load jobs, managing named connector sessions, reading run history, and triggering session runs. The low-level public surface is `tdclient.connector_api.ConnectorAPI`, mixed into `tdclient.api.API`, plus the configuration normalizer `tdclient.util.normalize_connector_config`; there is no separate high-level `Client` wrapper for these connector methods.

### Component: Connector session and run APIs

**Import Path:** `from tdclient.connector_api import ConnectorAPI`

#### Class: `tdclient.connector_api.ConnectorAPI`

```python
class ConnectorAPI:
    def connector_guess(self, job: dict[str, Any] | bytes) -> dict[str, Any]: ...
    def connector_preview(self, job: Any) -> dict[str, Any]: ...
    def connector_issue(self, db: str, table: str, job: dict[str, Any]) -> str: ...
    def connector_list(self) -> list[Any]: ...
    def connector_create(
        self,
        name: str,
        database: str,
        table: str,
        job: dict[str, Any],
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...
    def connector_show(self, name: str) -> dict[str, Any]: ...
    def connector_update(self, name: str, job: dict[str, Any]) -> dict[str, Any]: ...
    def connector_delete(self, name: str) -> dict[str, Any]: ...
    def connector_history(self, name: str) -> list[Any]: ...
    def connector_run(self, name: str, **kwargs: Any) -> dict[str, Any]: ...
```

`tdclient.connector_api.ConnectorAPI` is intended to be used through `tdclient.api.API`, because `API` inherits this mixin. Body-sending connector methods use header `{"content-type": "application/json; charset=utf-8"}`. Dynamic path segments are URL-quoted with the shared URL helper, so `db` in `tdclient.connector_api.ConnectorAPI.connector_issue` and `name` in `tdclient.connector_api.ConnectorAPI.connector_show`, `tdclient.connector_api.ConnectorAPI.connector_update`, `tdclient.connector_api.ConnectorAPI.connector_delete`, `tdclient.connector_api.ConnectorAPI.connector_history`, and `tdclient.connector_api.ConnectorAPI.connector_run` are escaped as path components.

Common response behavior:
- `tdclient.connector_api.ConnectorAPI.connector_guess`, `tdclient.connector_api.ConnectorAPI.connector_preview`, `tdclient.connector_api.ConnectorAPI.connector_create`, `tdclient.connector_api.ConnectorAPI.connector_show`, `tdclient.connector_api.ConnectorAPI.connector_update`, `tdclient.connector_api.ConnectorAPI.connector_delete`, and `tdclient.connector_api.ConnectorAPI.connector_run` expect a JSON object and return it as a `dict` without requiring particular keys. Invalid JSON raises the normal API response error from `checked_json`.
- `tdclient.connector_api.ConnectorAPI.connector_issue` requires `job_id` in the JSON response and returns `str(job_id)`.
- `tdclient.connector_api.ConnectorAPI.connector_list` and `tdclient.connector_api.ConnectorAPI.connector_history` decode a top-level JSON array directly and return that array without model conversion or required-key validation.
- Non-`200` responses are routed through the shared API error mapper, preserving the method-specific message prefixes listed below.

Method contracts:
- `tdclient.connector_api.ConnectorAPI.connector_guess(job)` posts to `/v3/bulk_loads/guess`. If `job` is a `dict`, it is normalized with `tdclient.util.normalize_connector_config`, wrapped as `{"config": normalized_config}`, and UTF-8 JSON encoded. If `job` is not a dict, it is treated as a prebuilt request body and sent unchanged. Error prefix: `DataConnector configuration guess failed`.
- `tdclient.connector_api.ConnectorAPI.connector_preview(job)` posts to `/v3/bulk_loads/preview`. Dict inputs are UTF-8 JSON encoded; non-dict inputs are sent unchanged as the request body. Error prefix: `DataConnector job preview failed`.
- `tdclient.connector_api.ConnectorAPI.connector_issue(db, table, job)` posts to `/v3/job/issue/bulkload/{db}`. It copies `job`, then forces `database=db` and `table=table` in the JSON body. Error prefix: `DataConnector job issuing failed`.
- `tdclient.connector_api.ConnectorAPI.connector_list()` gets `/v3/bulk_loads`. Error prefix: `DataConnectorSession list retrieve failed`.
- `tdclient.connector_api.ConnectorAPI.connector_create(name, database, table, job, params=None)` posts to `/v3/bulk_loads`. Request-body precedence is: start from a copy of `params` or `{}`, overlay all keys from `job`, then force `name`, `database`, and `table` from the explicit arguments. Extra keys such as `config`, `cron`, `delay`, `time_column`, `timezone`, and other service-accepted session options are passed through unless overwritten by those forced fields. Error prefix: `DataConnectorSession: {name} created failed`.
- `tdclient.connector_api.ConnectorAPI.connector_show(name)` gets `/v3/bulk_loads/{name}`. Error prefix: `DataConnectorSession: {name} retrieve failed`.
- `tdclient.connector_api.ConnectorAPI.connector_update(name, job)` puts to `/v3/bulk_loads/{name}`. The `job` dict is UTF-8 JSON encoded, and the API call supplies both the encoded payload and `len(payload)` to the transport along with the JSON content-type header. Error prefix: `DataConnectorSession: {name} update failed`.
- `tdclient.connector_api.ConnectorAPI.connector_delete(name)` deletes `/v3/bulk_loads/{name}`. Error prefix: `DataConnectorSession: {name} delete failed`.
- `tdclient.connector_api.ConnectorAPI.connector_history(name)` gets `/v3/bulk_loads/{name}/jobs`. Error prefix: `history of DataConnectorSession: {name} retrieve failed`.
- `tdclient.connector_api.ConnectorAPI.connector_run(name, **kwargs)` posts to `/v3/bulk_loads/{name}/jobs`. All keyword arguments are UTF-8 JSON encoded as the request object; `scheduled_time` and `domain_key` are accepted pass-through fields. Error prefix: `DataConnectorSession: {name} job create failed`.

### Component: Connector config normalization

**Import Path:** `from tdclient.util import normalize_connector_config`

#### Function: `tdclient.util.normalize_connector_config`

```python
def normalize_connector_config(config: dict[str, Any]) -> dict[str, Any]: ...
```

`tdclient.util.normalize_connector_config` canonicalizes connector configuration input for `tdclient.connector_api.ConnectorAPI.connector_guess`. The returned dict always has exactly these top-level keys: `in`, `out`, `exec`, and `filters`.

Behavior:
- If `config` has an `in` key, the result is `{"in": config["in"], "out": config.get("out", {}), "exec": config.get("exec", {}), "filters": config.get("filters", [])}`. Unrelated top-level keys are not preserved.
- If `config` has a top-level `config` key and no sibling keys, the function recursively normalizes `config["config"]`. The nested value may itself be a full four-section connector config or a bare input-plugin config.
- If `config` has `config` plus any sibling key, it raises `ValueError` with exactly: `Setting sibling keys with 'config' key isn't support. Set within the 'config' key, or put all the settings without 'config'key.`
- If neither `in` nor `config` is present, the whole input dict is treated as the `in` section and default empty `out`, empty `exec`, and empty `filters` sections are added.

## Table export jobs

Table export jobs start a server-side export from an existing Treasure Data table to an external storage target. The export operation returns a normal job ID and the higher-level client/table wrappers expose it as the standard `tdclient.models.Job` model with `type="export"` and `query=None`.

### Component: Low-level export API

**Import Path:** `from tdclient.export_api import ExportAPI`

#### Class: `tdclient.export_api.ExportAPI`

`tdclient.export_api.ExportAPI` is the export API mixin inherited by the main low-level `tdclient.api.API` class. Its relevant public method is `tdclient.export_api.ExportAPI.export_data`.

#### Method: `tdclient.export_api.ExportAPI.export_data`

**Signature:**
```python
def export_data(
    self,
    db: str,
    table: str,
    storage_type: str,
    params: ExportParams | None = None,
) -> str: ...
```

**Parameters:**
- `db`: source database name.
- `table`: source table name.
- `storage_type`: destination storage type, for example `"s3"`.
- `params`: optional export settings typed as `tdclient.types.ExportParams`. If omitted, the request body starts as an empty mapping.

**Request contract:**
- The method sends a `POST` request to `/v3/export/run/{db}/{table}`. Database and table path segments are built with the SDK’s shared URL-quoting behavior.
- The outgoing parameter mapping is a copy of `params` when `params` is not `None`; the caller’s mapping must not be mutated.
- The explicit `storage_type` argument is always written into the outgoing parameters as key `"storage_type"`, overriding any same-named key already present in `params`.
- With no `params`, the posted body is exactly `{"storage_type": storage_type}`.

**Returns:**
- `str`: the created export job ID. The JSON response must contain `job_id`, and the method returns `str(job_id)`, so numeric response values are converted to strings.

**Raises:**
- `tdclient.api.APIError` through the shared API error path when the response status is not `200`. The export-specific error prefix is `"Export failed"`; for example, status `500` with body `b"error"` produces `"500: Export failed: error"`.
- `tdclient.api.APIError` from shared JSON validation when the response is not valid JSON or lacks `job_id`.

### Component: Export parameters

`tdclient.types.ExportParams` documents the supported public option keys:
- `bucket`
- `access_key_id`
- `secret_access_key`
- `file_prefix` — exported file prefix; the service-side documented default is `"<database_name>/<table_name>"` when not supplied by the client.
- `file_format` — one of the typed export formats such as `"jsonl.gz"`, `"tsv.gz"`, or `"json.gz"`.
- `from_` — Python key for the export start time in Unix epoch format; it is named `from_` because `from` is a Python keyword.
- `to` — export end time in Unix epoch format.
- `assume_role`
- `domain_key`
- `pool_name`

The export method does not perform client-side rejection of unknown keys; after applying the `storage_type` rule above, the parameter mapping is forwarded to the service.

### Component: High-level client and table wrappers

The public client wrapper is available on `tdclient.client.Client` and on the package-level alias `tdclient.Client`.

```python
def export_data(
    self,
    db_name: str,
    table_name: str,
    storage_type: str,
    params: ExportParams | None = None,
) -> tdclient.models.Job: ...
```

`Client.export_data` converts `params=None` to `{}`, calls `self.api.export_data(db_name, table_name, storage_type, params)`, and returns `tdclient.models.Job(self, job_id, "export", None)`. Non-`None` parameter mappings are passed to the API layer as the `params` argument; the low-level export API is responsible for copying and injecting `storage_type`.

The table-bound convenience method lives on `tdclient.table_model.Table`:

```python
def export_data(self, storage_type: str, **kwargs: Any) -> tdclient.models.Job: ...
```

`Table.export_data` uses the table model’s bound database and table names and calls the client as `self._client.export_data(self._db_name, self._table_name, storage_type, kwargs)`. In other words, keyword arguments supplied to the table method are packaged as the single `params` dictionary, not expanded as extra client method keywords.

### Component: Returned job lifecycle

Export creation returns the same `tdclient.models.Job` class used for query and connector jobs. The wrapper constructs it with `type="export"` and `query=None`, so callers use the normal job-control APIs for status checks, waiting, killing where supported by the service, and metadata inspection rather than an export-specific model.

## Typed public API surface

`td-client-python` exposes inline type information for the package-level client/DB-API entry points, shared option aliases, model aliases, and `TypedDict` parameter objects. The typed surface is intentionally lightweight: `tdclient.types` is imported by client, connection, API mixin, utility, and model-adjacent code, so it must remain importable without creating runtime cycles.

### Component: Verified public imports and top-level package exports

#### Package entry point: `tdclient`

**Import Path**: `import tdclient` or `from tdclient import Client, connect`

```python
tdclient.Client: type[tdclient.client.Client]
def tdclient.connect(*args: Any, **kwargs: Any) -> tdclient.connection.Connection: ...
```

`tdclient.Client` is a direct alias of `tdclient.client.Client`. `tdclient.connect(...)` constructs and returns `tdclient.connection.Connection(*args, **kwargs)`, preserving DB-API connection keyword support such as `type`, `db`, `result_url`, `priority`, `retry_limit`, `wait_interval`, `wait_callback`, and API transport kwargs.

The package also exposes the PEP 249 metadata and helpers:
- `apilevel = "2.0"`, `threadsafety = 3`, `paramstyle = "pyformat"`.
- Exception aliases from `tdclient.errors`: `Error`, `InterfaceError`, `DatabaseError`, `DataError`, `OperationalError`, `IntegrityError`, `InternalError`, `ProgrammingError`, and `NotSupportedError`.
- Date/time constructors: `Date = datetime.date`, `Time = datetime.time`, `Timestamp = datetime.datetime`; `DateFromTicks(ticks: float)`, `TimeFromTicks(ticks: float)`, and `TimestampFromTicks(ticks: float)` use local time fields; `Binary(string: bytes) -> bytes` returns `bytes(string)`.
- DB-API type-object constants are string constants: `STRING = "string"`, `BINARY = "string"`, `NUMBER = "int"`, `DATETIME = "int"`, `ROWID = "long"`.

### Component: Shared aliases in `tdclient.types`

**Import Path**: `from tdclient.types import QueryEngineType, Priority` is a documented public import form; other names are available as `from tdclient.types import ...`.

`tdclient.types` defines these exact public aliases:

```python
FileLike: TypeAlias = str | bytes | IO[bytes]
BytesOrStream: TypeAlias = bytes | bytearray | IO[bytes]
StreamBody: TypeAlias = "bytes | bytearray | memoryview | array[int] | IO[bytes] | None"
QueryEngineType: TypeAlias = Literal["presto", "hive"]
EngineVersion: TypeAlias = Literal["stable", "experimental"]
Priority: TypeAlias = Literal[-2, -1, 0, 1, 2, "VERY LOW", "LOW", "NORMAL", "HIGH", "VERY HIGH"]
ExportFileFormat: TypeAlias = Literal["jsonl.gz", "tsv.gz", "json.gz"]
DataFormat: TypeAlias = Literal["msgpack", "msgpack.gz", "json", "json.gz", "csv", "csv.gz", "tsv", "tsv.gz"]
ResultFormat: TypeAlias = Literal["msgpack", "json", "csv", "tsv"]
CSVValue: TypeAlias = int | float | str | bool | None
Converter: TypeAlias = Callable[[str], Any]
Record: TypeAlias = dict[str, Any]
```

Important compatibility notes:
- `QueryEngineType` is deliberately limited to the literal typing surface `"presto" | "hive"`; runtime query methods may accept additional engine strings.
- `FileLike` intentionally includes raw `bytes` as well as path strings and binary file objects.
- `StreamBody` is a stringified type alias and represents accepted low-level HTTP request body shapes.

### Component: Structured `TypedDict` parameter objects

The following are exact `TypedDict(total=False)` key sets in `tdclient.types`; extra behavior is defined by the consuming API methods in the corresponding workflow sections.

```python
class ScheduleParams(TypedDict, total=False):
    type: QueryEngineType
    query: str
    database: str
    result: str
    cron: str
    timezone: str
    delay: int
    priority: Priority
    retry_limit: int
    engine_version: EngineVersion
    pool_name: str
```

`ScheduleParams` is used by `Client.create_schedule`, `Client.update_schedule`, `ScheduleAPI.create_schedule`, and `ScheduleAPI.update_schedule`. `Client.create_schedule(name, params=None) -> datetime.datetime | None` requires `cron` and `query`, raising `ValueError("'cron' option is required")` or `ValueError("'query' option is required")` when absent. `Client.update_schedule(name, params=None) -> None` delegates and discards the lower-level return. `ScheduleAPI.update_schedule(name, params=None) -> datetime.datetime | None` is annotated with that return type but currently returns no value on success.

```python
class ExportParams(TypedDict, total=False):
    bucket: str
    access_key_id: str
    secret_access_key: str
    file_prefix: str
    file_format: ExportFileFormat
    from_: int
    to: int
    assume_role: str
    domain_key: str
    pool_name: str
```

The Python key is `from_`, not `from`. This object is accepted by export APIs and client wrappers that start table export jobs.

```python
class BulkImportParams(TypedDict, total=False):
    name: str
    database: str
    table: str
```

`BulkImportParams` is the small creation-parameter shape used by bulk-import creation entry points.

```python
class ResultParams(TypedDict, total=False):
    name: str
    url: str
    user: str
    password: str
```

`ResultParams` is used by saved-result creation APIs such as `Client.create_result(name, url, params=None)` and `ResultAPI.create_result(name, url, params=None)`.

### Component: Typed public method annotations using these aliases

These are the evaluation-relevant typed entry points for this ability; runtime behavior is documented in their workflow sections.

```python
def Client.query(
    self,
    db_name: str,
    q: str,
    result_url: str | None = None,
    priority: Priority | None = None,
    retry_limit: int | None = None,
    type: str = "hive",
    **kwargs: Any,
) -> tdclient.models.Job: ...
```

The current public annotation is `models.Job`; `tdclient.models.Job` is a direct alias of `tdclient.job_model.Job`. Unsupported query engines raise `ValueError(f"The specified query type is not supported: {type}")` unless `type` is one of `"hive"`, `"pig"`, `"impala"`, `"presto"`, or `"trino"`.

Other public methods that must keep the shared alias annotations include `Client.job_result_format(job_id: str | int, format: ResultFormat, header: bool = False)`, `Client.job_result_format_each(job_id: str | int, format: ResultFormat, header: bool = False, store_tmpfile: bool = False, num_threads: int = 4)`, `Client.import_data(..., format: DataFormat, bytes_or_stream: BytesOrStream, size: int, unique_id: str | None = None)`, `Client.import_file(..., format: DataFormat, file: FileLike, unique_id: str | None = None)`, `Client.bulk_import_upload_file(..., format: DataFormat, file: FileLike, **kwargs)`, and `Connection.__init__(..., priority: Priority | None = None, ...)`.

### Component: `tdclient.models` alias module

**Import Path**: `from tdclient import models`

`tdclient.models` exposes direct alias bindings, not wrapper classes or subclasses:
- `models.BulkImport = tdclient.bulk_import_model.BulkImport`
- `models.Database = tdclient.database_model.Database`
- `models.Schema = tdclient.job_model.Schema`
- `models.Job = tdclient.job_model.Job`
- `models.Result = tdclient.result_model.Result`
- `models.ScheduledJob = tdclient.schedule_model.ScheduledJob`
- `models.Schedule = tdclient.schedule_model.Schedule`
- `models.Table = tdclient.table_model.Table`
- `models.User = tdclient.user_model.User`

`models.Schema` is the public alias for the schema helper in `tdclient.job_model`; it contains `Schema.Field` objects with `name` and `type` properties and is used in result-schema contexts.

### Component: PEP 561 packaging contract

The package must physically include `tdclient/py.typed`, and package data must include it with `tdclient = ["py.typed"]` in `pyproject.toml`. This marker is part of the public typing contract so PEP 561-aware tools can consume the inline annotations shipped with the package.

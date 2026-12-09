Implement the Python repository from scratch in `/workspace/evergreen.py` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`evergreen.py` is a Python client library for Evergreen’s REST v2 API, with an accompanying `evg-api` command-line tool for common inspection and administration tasks. It is designed for scripts, services, and operators that need to query Evergreen state, navigate CI objects, and perform selected write operations without working directly with raw HTTP requests.

At its core, the repository wraps Evergreen API responses as Python objects such as projects, versions, builds, tasks, patches, hosts, manifests, test statistics, and task annotations. The main entry point is `EvergreenApi`, which can be created from explicit credentials or from `.evergreen.yml` configuration, and provides higher-level access patterns such as pagination, shared sessions, log streaming, and optional cached or retrying client variants.

Major workflows supported by the library include:
- Browsing Evergreen data models and relationships, including projects, recent versions, builds, tasks, manifests, hosts, and distros.
- Inspecting task execution details, artifacts, logs, test results, plugin-published JSON, and task annotations.
- Working with patches and commit-queue-related data, including reading patch diffs and creating patches from local diff files via the Evergreen CLI.
- Querying historical reporting endpoints for test stats, task stats, task reliability, and aggregate build or version metrics.
- Performing selected administrative actions such as sending Slack notifications and managing user permissions or role membership.

Most users interact with the repository either through the Python API for automation and integration code, or through the `evg-api` CLI for ad hoc queries and operational workflows.

## API client setup and transport

This layer creates authenticated Evergreen clients, resolves configuration from explicit credentials or `.evergreen.yml`, manages `requests` sessions and timeouts, and provides the shared URL, pagination, streaming, and retry/caching behavior used by all higher-level Evergreen resource methods.

### Component: Public imports and client construction

#### Class: `src.evergreen.api.EvergreenApi`

**Import Path**: primary tested forms are `from evergreen import api` then `api.EvergreenApi`, `import evergreen.api as under_test` then `under_test.EvergreenApi`, and `from evergreen.api import EvergreenApi`. The package root also exports `from evergreen import EvergreenApi` for public use.

```python
class EvergreenApi:
    def __init__(
        self,
        api_server: str = DEFAULT_API_SERVER,
        auth: Optional[EvgAuth] = None,
        timeout: Optional[int] = None,
        session: Optional[requests.Session] = None,
    ) -> None: ...

    @classmethod
    def get_api(
        cls,
        auth: Optional[EvgAuth] = None,
        use_config_file: bool = False,
        config_file: Optional[str] = None,
        timeout: Optional[int] = DEFAULT_NETWORK_TIMEOUT_SEC,
    ) -> "EvergreenApi": ...
```

`DEFAULT_API_SERVER` is `"https://evergreen.mongodb.com"`; `DEFAULT_NETWORK_TIMEOUT_SEC` is `300`. `auth` is an `EvgAuth(username, api_key)` value. Sessions created by the client include `Api-User` and `Api-Key` headers when `auth` is present.

`EvergreenApi.get_api(...)` builds keyword arguments with `src.evergreen.api.EvergreenApi._setup_kwargs` and returns `cls(**kwargs)`, so subclasses created through `get_api()` keep their subclass type. `src.evergreen.api.EvergreenApi._setup_kwargs` starts from `{"auth": auth, "timeout": timeout}`. If `use_config_file=True`, it reads the default Evergreen config locations; otherwise, if `config_file` is not `None`, it reads that file. This precedence means `use_config_file=True` wins when both options are supplied. A discovered config replaces `auth` with config credentials, and `config["evergreen"]["api_server_host"]`, when present and truthy, becomes `api_server`.

### Component: Session lifecycle, URLs, errors, pagination, and logs

`src.evergreen.api.EvergreenApi.session` returns the supplied shared session when one was passed to the constructor. Without a shared session, each property access creates a new `requests.Session`. `src.evergreen.api.EvergreenApi.with_session()` is a context manager that yields a new plain `EvergreenApi` bound to one shared session; it does not preserve cached/retrying subclass type.

Transport helpers have these compatibility contracts:

- `src.evergreen.api.EvergreenApi._create_url(endpoint)` builds `{api_server}/rest/v2{endpoint}`.
- `src.evergreen.api.EvergreenApi._create_plugin_url(endpoint)` builds `{api_server}/plugin/json{endpoint}`.
- `src.evergreen.api.EvergreenApi._create_old_url(endpoint)` builds `{api_server}/{endpoint}` for pre-v2 endpoints.
- API calls use the configured timeout and raise `requests.exceptions.HTTPError` with the Evergreen JSON `error` value when `status_code >= 400` and the response JSON has an `error` field; otherwise normal `response.raise_for_status()` behavior applies.
- `src.evergreen.api.EvergreenApi._lazy_paginate(url, params=None)` yields JSON list entries page by page. If `params` is falsy, the first request uses `{"limit": 100}`. It follows a response `links["next"]["url"]` while present.
- Patch project listings use date-based lazy pagination: a falsy params value also starts with `{"limit": 100}`, and subsequent pages advance using `start_at` derived from the last returned item’s `create_time`.

Log transport methods:

```python
def retrieve_task_log(self, log_url: str, raw: bool = False) -> str: ...
def stream_log(self, log_url: str) -> Iterable[str]: ...
```

`src.evergreen.api.EvergreenApi.retrieve_task_log` GETs the supplied URL directly with `params={}` by default, or `params={"text": "true"}` when `raw=True`, and returns `response.text`. `src.evergreen.api.EvergreenApi.stream_log` streams the supplied URL with `params={"text": "true"}` and yields decoded lines.

### Component: Public endpoint methods on `EvergreenApi`

All methods below use the same transport rules and wrap JSON in the named model classes rather than returning raw JSON unless stated otherwise.

```python
def all_distros(self) -> List[Distro]: ...
def all_hosts(self, status: Optional[str] = None) -> List[Host]: ...
def host_by_id(self, host_id: str) -> Host: ...
def all_projects(self, project_filter_fn: Optional[Callable] = None) -> List[Project]: ...
def project_by_id(self, project_id: str) -> Project: ...
def recent_versions_by_project(self, project_id: str, params: Optional[Dict] = None) -> RecentVersions: ...
def alias_for_version(self, version_id: str, alias: str, include_deps: bool = False) -> List[VariantAlias]: ...
def versions_by_project(self, project_id: str, requester: Requester = Requester.GITTER_REQUEST, start: Optional[int] = None, limit: Optional[int] = None) -> Iterator[Version]: ...
def versions_by_project_time_window(self, project_id: str, before: datetime, after: datetime, requester: Requester = Requester.GITTER_REQUEST, time_attr: str = "create_time") -> Iterable[Version]: ...
def version_by_id(self, version_id: str) -> Version: ...
def builds_by_version(self, version_id: str, params: Optional[Dict] = None) -> List[Build]: ...
def build_by_id(self, build_id: str) -> Build: ...
```

- `src.evergreen.api.EvergreenApi.all_distros` reads `GET /distros`.
- `src.evergreen.api.EvergreenApi.all_hosts` reads `GET /hosts` with `{}` when no status is supplied, or `{"status": status}`.
- `src.evergreen.api.EvergreenApi.host_by_id` reads `GET /hosts/{host_id}`.
- `src.evergreen.api.EvergreenApi.all_projects` reads `GET /projects`; if `project_filter_fn` is supplied it filters already wrapped `Project` objects.
- `src.evergreen.api.EvergreenApi.project_by_id` reads `GET /projects/{project_id}`.
- `src.evergreen.api.EvergreenApi.recent_versions_by_project` reads `GET /projects/{project_id}/recent_versions` and passes `params` through unchanged.
- `src.evergreen.api.EvergreenApi.alias_for_version` reads `GET /projects/test_alias` with `{"version": version_id, "alias": alias, "include_deps": include_deps}`.
- `src.evergreen.api.EvergreenApi.versions_by_project` reads `GET /projects/{project_id}/versions`; the default requester serializes as `"gitter_request"`, and non-`None` `start` and `limit` are added as query parameters.
- `src.evergreen.api.EvergreenApi.versions_by_project_time_window` filters the `versions_by_project(...)` iterator to the inclusive time window using `time_attr`.
- `src.evergreen.api.EvergreenApi.version_by_id`, `src.evergreen.api.EvergreenApi.builds_by_version`, and `src.evergreen.api.EvergreenApi.build_by_id` read `/versions/{version_id}`, `/versions/{version_id}/builds`, and `/builds/{build_id}` respectively.

```python
def task_by_id(self, task_id: str, fetch_all_executions: Optional[bool] = None) -> Task: ...
def tasks_by_build(self, build_id: str, fetch_all_executions: Optional[bool] = None) -> List[Task]: ...
def tasks_by_project(self, project_id: str, statuses: Optional[List[str]] = None) -> List[Task]: ...
def tasks_by_project_and_commit(self, project_id: str, commit_hash: str, params: Optional[Dict] = None) -> List[Task]: ...
def configure_task(self, task_id: str, activated: Optional[bool] = None, priority: Optional[int] = None) -> None: ...
def restart_task(self, task_id: str) -> None: ...
def abort_task(self, task_id: str) -> None: ...
def tests_by_task(self, task_id: str, status: Optional[str] = None, execution: Optional[int] = None) -> List[Tst]: ...
def single_test_by_task_and_test_file(self, task_id: str, test_file: str) -> List[Tst]: ...
def num_of_tests_by_task(self, task_id: str) -> int: ...
def manifest_for_task(self, task_id: str) -> Manifest: ...
```

- `src.evergreen.api.EvergreenApi.task_by_id` reads `GET /tasks/{task_id}`; `fetch_all_executions` is omitted when `None`, otherwise sent as the boolean value.
- `src.evergreen.api.EvergreenApi.tasks_by_build` reads `GET /builds/{build_id}/tasks` with `{}` by default and `{"fetch_all_executions": 1}` only when the argument is truthy.
- `src.evergreen.api.EvergreenApi.tasks_by_project` reads `GET /projects/{project_id}/versions/tasks`; `statuses` becomes `{"status": statuses}` when supplied.
- `src.evergreen.api.EvergreenApi.tasks_by_project_and_commit` reads `GET /projects/{project_id}/revisions/{commit_hash}/tasks` with optional params.
- `src.evergreen.api.EvergreenApi.configure_task` PATCHes `/tasks/{task_id}` with only provided `activated` and/or `priority` keys. `src.evergreen.api.EvergreenApi.restart_task` and `src.evergreen.api.EvergreenApi.abort_task` POST to `/tasks/{task_id}/restart` and `/tasks/{task_id}/abort`.
- `src.evergreen.api.EvergreenApi.tests_by_task` reads `/tasks/{task_id}/tests` with optional `status` and `execution`; `src.evergreen.api.EvergreenApi.single_test_by_task_and_test_file` uses `{"test_name": test_file}`. `src.evergreen.api.EvergreenApi.num_of_tests_by_task` reads `/tasks/{task_id}/tests/count` and returns `int(response.text)`. `src.evergreen.api.EvergreenApi.manifest_for_task` reads `/tasks/{task_id}/manifest`.

```python
def manifest(self, project_id: str, revision: str) -> Manifest: ...
def patches_by_project(self, project_id: str, params: Dict = None) -> Iterable[Patch]: ...
def patches_by_project_time_window(self, project_id: str, before: datetime, after: datetime, params: Dict = None, time_attr: str = "create_time") -> Iterable[Patch]: ...
def patches_by_user(self, user_id: str, start_at: Optional[datetime] = None, limit: Optional[int] = None) -> Iterable[Patch]: ...
def patch_by_id(self, patch_id: str, params: Dict = None) -> Patch: ...
def update_patch_status(self, patch_id: str, activated: Optional[bool] = None, priority: Optional[int] = None) -> None: ...
def configure_patch(self, patch_id: str, variants: List[Dict[str, Union[str, List[str]]]], description: Optional[str] = None) -> None: ...
def get_patch_diff(self, patch_id: str) -> str: ...
def patch_from_diff(self, diff_file_path: str, params: str, base: str, task: str, project: str, description: str, variant: str, author: Optional[str] = None) -> PatchCreationDetails: ...
def commit_queue_for_project(self, project_id: str) -> CommitQueue: ...
```

`src.evergreen.api.EvergreenApi.manifest` uses the old URL path `plugin/manifest/get/{project_id}/{revision}`. `src.evergreen.api.EvergreenApi.patches_by_project`, `src.evergreen.api.EvergreenApi.patches_by_project_time_window`, and `src.evergreen.api.EvergreenApi.patches_by_user` return lazy `Patch` iterables from `/projects/{project_id}/patches` or `/users/{user_id}/patches`; `patches_by_user` adds `start_at` and `limit` only when provided, otherwise the default pagination limit is used. `src.evergreen.api.EvergreenApi.patch_by_id` reads `/patches/{patch_id}`. `src.evergreen.api.EvergreenApi.update_patch_status` PATCHes only provided `activated`/`priority`; `src.evergreen.api.EvergreenApi.configure_patch` POSTs `variants` and optional `description` to `/patches/{patch_id}/configure`. `src.evergreen.api.EvergreenApi.get_patch_diff` returns `json.dumps(response.json())` from `/patches/{patch_id}/raw`. `src.evergreen.api.EvergreenApi.patch_from_diff` invokes `evergreen patch-file --diff-file {diff_file_path} --description '{description}' --param {params} --base {base} --tasks {task} --variants {variant} --project {project} -y -f`, appending `--author {author}` when supplied; it returns a `PatchCreationDetails` object with `url: str`, and raises `Exception("Unable to parse URL from command output: ...")` when no Evergreen URL is found. `src.evergreen.api.EvergreenApi.commit_queue_for_project` reads `/commit_queue/{project_id}`.

```python
def get_task_annotation(self, task_id: str, execution: Optional[int] = None, fetch_all_executions: Optional[bool] = None) -> List[TaskAnnotation]: ...
def annotate_task(self, task_id: str, execution: Optional[int] = None, message: Optional[str] = None, issues: Optional[List[IssueLinkRequest]] = None, suspected_issues: Optional[List[IssueLinkRequest]] = None, metadata: Optional[Dict[str, Any]] = None, metadata_links: Optional[List[MetadataLinkRequest]] = None) -> None: ...
def file_ticket_for_task(self, task_id: str, execution: int, ticket_link: str, ticket_key: str) -> None: ...
def json_by_task(self, task_id: str, json_key: str) -> Dict[str, Any]: ...
def json_history_for_task(self, task_id: str, task_name: str, json_key: str) -> List[Dict[str, Any]]: ...
def performance_results_by_task(self, task_id: str) -> PerformanceData: ...
def performance_results_by_task_name(self, task_id: str, task_name: str) -> List[PerformanceData]: ...
```

`src.evergreen.api.EvergreenApi.get_task_annotation` reads `/tasks/{task_id}/annotations`, returns `[]` for literal response text `null`, and raises `ValueError` with `"'execution' and 'fetch_all_executions' are mutually-exclusive"` when both options are provided. `src.evergreen.api.EvergreenApi.annotate_task` PUTs to `/tasks/{task_id}/annotation` with `task_id`, optional `task_execution` (preserving `0`), `note`, serialized issue lists, metadata, and metadata links. `src.evergreen.api.EvergreenApi.file_ticket_for_task` PUTs `/tasks/{task_id}/created_ticket` with params `{"execution": execution}` and body `{"url": ticket_link, "issue_key": ticket_key}`. `src.evergreen.api.EvergreenApi.json_by_task` uses plugin path `/task/{task_id}/{json_key}`; `src.evergreen.api.EvergreenApi.json_history_for_task` uses `{api_server}/api/2/task/{task_id}/json/history/{task_name}/{json_key}`. `src.evergreen.api.EvergreenApi.performance_results_by_task` uses plugin path `/task/{task_id}/perf`; `src.evergreen.api.EvergreenApi.performance_results_by_task_name` uses `{api_server}/api/2/task/{task_id}/json/history/{task_name}/perf`.

```python
def test_stats_by_project(self, project_id: str, after_date: datetime, before_date: datetime, group_num_days: Optional[int] = None, requesters: Optional[Requester] = None, tests: Optional[List[str]] = None, tasks: Optional[List[str]] = None, variants: Optional[List[str]] = None, distros: Optional[List[str]] = None, group_by: Optional[str] = None, sort: Optional[str] = None) -> List[TestStats]: ...
def task_stats_by_project(self, project_id: str, after_date: datetime, before_date: datetime, group_num_days: Optional[int] = None, requesters: Optional[Requester] = None, tasks: Optional[List[str]] = None, variants: Optional[List[str]] = None, distros: Optional[List[str]] = None, group_by: Optional[str] = None, sort: Optional[str] = None) -> List[TaskStats]: ...
def task_reliability_by_project(self, project_id: str, after_date: Optional[datetime] = None, before_date: Optional[datetime] = None, group_num_days: Optional[int] = None, requesters: Optional[Requester] = None, tasks: Optional[List[str]] = None, variants: Optional[List[str]] = None, distros: Optional[List[str]] = None, group_by: Optional[str] = None, sort: Optional[str] = None) -> List[TaskReliability]: ...
def send_slack_message(self, target: str, msg: str, attachments: Optional[List[SlackAttachment]] = None) -> None: ...
def permissions_for_user(self, user_id: str) -> List[ResourceTypePermissions]: ...
def give_permissions_to_user(self, user_id: str, resource_type: PermissionableResourceType, resources: List[str], permissions: Dict[str, int]) -> None: ...
def delete_user_permissions(self, user_id: str, resource_type: RemovablePermission, resource_id: Optional[str] = None) -> None: ...
def get_users_for_role(self, role: str) -> UsersForRole: ...
def give_roles_to_user(self, user_id: str, roles: List[str], create_user: bool = False) -> None: ...
def all_user_permissions_for_resource(self, resource_id: str, resource_type: PermissionableResourceType) -> Dict[str, Dict[str, int]]: ...
```

Stats methods read `/projects/{project_id}/test_stats`, `/task_stats`, or `/task_reliability`; date values are formatted as `%Y-%m-%d`, optional filters are omitted when `None`, and `requesters` uses `Requester.stats_value()`. `src.evergreen.api.EvergreenApi.send_slack_message` POSTs `/notifications/slack` with `target`, `msg`, and optional attachment dicts excluding unset/`None` fields. Permission and role methods use `/users/{user_id}/permissions`, `/users/permissions`, and `/roles/{role}/users`; `src.evergreen.api.EvergreenApi.give_permissions_to_user` serializes `resource_type` as its string enum value, `src.evergreen.api.EvergreenApi.delete_user_permissions` sends `resource_type.value` and includes `resource_id` only when supplied, `src.evergreen.api.EvergreenApi.give_roles_to_user` always includes `user_id`, `roles`, and `create_user`, and `src.evergreen.api.EvergreenApi.all_user_permissions_for_resource` returns the raw username-to-permissions mapping.

### Component: Cached and retrying client variants

#### Class: `src.evergreen.api.CachedEvergreenApi`

**Import Path**: `from evergreen.api import CachedEvergreenApi`; public root export `from evergreen import CachedEvergreenApi`. A previously suggested `from src.evergreen.api import CachedEvergreenApi` form is not a valid package import in this repository.

```python
class CachedEvergreenApi(EvergreenApi):
    def __init__(
        self,
        api_server: str = DEFAULT_API_SERVER,
        auth: Optional[EvgAuth] = None,
        timeout: Optional[int] = None,
    ) -> None: ...
    def build_by_id(self, build_id: str) -> Build: ...
    def version_by_id(self, version_id: str) -> Version: ...
    def clear_caches(self) -> None: ...
```

`src.evergreen.api.CachedEvergreenApi` does not accept a `session` constructor argument. `src.evergreen.api.CachedEvergreenApi.build_by_id` and `src.evergreen.api.CachedEvergreenApi.version_by_id` cache results by id with a cache size of `5000`; `src.evergreen.api.CachedEvergreenApi.clear_caches` clears both lookup caches.

#### Class: `RetryingEvergreenApi`

**Import Path**: `from evergreen.api import RetryingEvergreenApi`; public root export `from evergreen import RetryingEvergreenApi`.

```python
class RetryingEvergreenApi(EvergreenApi):
    def __init__(
        self,
        api_server: str = DEFAULT_API_SERVER,
        auth: Optional[EvgAuth] = None,
        timeout: Optional[int] = None,
    ) -> None: ...
```

`RetryingEvergreenApi` has the same public endpoint interface as `EvergreenApi` and retries low-level API calls that raise `requests.exceptions.HTTPError` or `requests.exceptions.ConnectionError`. It attempts at most `MAX_RETRIES == 3` calls, re-raises the final retryable exception, and does not retry unrelated exception types.

<!-- symbol coverage: src.evergreen.api.EvergreenApi; src.evergreen.api.CachedEvergreenApi; src.evergreen.api.EvergreenApi._create_old_url; src.evergreen.api.EvergreenApi._create_plugin_url; src.evergreen.api.EvergreenApi._create_url; src.evergreen.api.EvergreenApi._lazy_paginate; src.evergreen.api.EvergreenApi._setup_kwargs; src.evergreen.api.EvergreenApi.abort_task; src.evergreen.api.EvergreenApi.alias_for_version; src.evergreen.api.EvergreenApi.all_distros; src.evergreen.api.EvergreenApi.all_hosts; src.evergreen.api.EvergreenApi.all_projects; src.evergreen.api.EvergreenApi.all_user_permissions_for_resource; src.evergreen.api.EvergreenApi.annotate_task; src.evergreen.api.EvergreenApi.build_by_id; src.evergreen.api.EvergreenApi.builds_by_version; src.evergreen.api.EvergreenApi.commit_queue_for_project; src.evergreen.api.EvergreenApi.configure_patch; src.evergreen.api.EvergreenApi.configure_task; src.evergreen.api.EvergreenApi.delete_user_permissions; src.evergreen.api.EvergreenApi.file_ticket_for_task; src.evergreen.api.EvergreenApi.get_patch_diff; src.evergreen.api.EvergreenApi.get_task_annotation; src.evergreen.api.EvergreenApi.get_users_for_role; src.evergreen.api.EvergreenApi.give_permissions_to_user; src.evergreen.api.EvergreenApi.give_roles_to_user; src.evergreen.api.EvergreenApi.json_by_task; src.evergreen.api.EvergreenApi.json_history_for_task; src.evergreen.api.EvergreenApi.manifest; src.evergreen.api.EvergreenApi.manifest_for_task; src.evergreen.api.EvergreenApi.num_of_tests_by_task; src.evergreen.api.EvergreenApi.patch_by_id; src.evergreen.api.EvergreenApi.patch_from_diff; src.evergreen.api.EvergreenApi.patches_by_project; src.evergreen.api.EvergreenApi.patches_by_project_time_window; src.evergreen.api.EvergreenApi.patches_by_user; src.evergreen.api.EvergreenApi.performance_results_by_task; src.evergreen.api.EvergreenApi.performance_results_by_task_name; src.evergreen.api.EvergreenApi.permissions_for_user; src.evergreen.api.EvergreenApi.project_by_id; src.evergreen.api.EvergreenApi.recent_versions_by_project; src.evergreen.api.EvergreenApi.restart_task; src.evergreen.api.EvergreenApi.retrieve_task_log; src.evergreen.api.EvergreenApi.send_slack_message; src.evergreen.api.EvergreenApi.session; src.evergreen.api.EvergreenApi.single_test_by_task_and_test_file; src.evergreen.api.EvergreenApi.stream_log; src.evergreen.api.EvergreenApi.task_by_id; src.evergreen.api.EvergreenApi.task_stats_by_project; src.evergreen.api.EvergreenApi.tasks_by_build; src.evergreen.api.EvergreenApi.tasks_by_project; src.evergreen.api.EvergreenApi.test_stats_by_project; src.evergreen.api.EvergreenApi.tests_by_task; src.evergreen.api.EvergreenApi.update_patch_status; src.evergreen.api.EvergreenApi.version_by_id; src.evergreen.api.EvergreenApi.versions_by_project; src.evergreen.api.EvergreenApi.versions_by_project_time_window; src.evergreen.api.EvergreenApi.with_session; src.evergreen.api.CachedEvergreenApi.build_by_id; src.evergreen.api.CachedEvergreenApi.clear_caches; src.evergreen.api.CachedEvergreenApi.version_by_id -->

## Evergreen object modeling

Evergreen object modeling wraps API JSON as lightweight Python objects: each model retains its raw `json`, exposes common fields as attributes or typed properties, and uses its stored API client to navigate to related Evergreen resources such as builds, versions, manifests, hosts, patches, and metrics.

### Component: Base model contract and date conversion

#### Class: `_BaseEvergreenObject`
**Import Path:** `from evergreen.base import _BaseEvergreenObject`

```python
class _BaseEvergreenObject:
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.base._BaseEvergreenObject` stores the original payload as `self.json` and the client as `self._api`. Attribute lookup first uses declared properties when present; otherwise unknown attributes fall back to same-named keys in `json`. If no matching key exists, `__getattr__` raises `AttributeError("Unknown attribute {name}")`. Equality compares two Evergreen objects by their `json` payloads, so shallow-copied or pickled/unpickled model objects remain equality-comparable as long as their payloads match. Some models parse known date fields during attribute access; declared model properties that read absent JSON keys return `None` unless noted otherwise.

#### Date helper functions
**Import Path:** canonical module access is `import evergreen.util` or `from evergreen import util`; `parse_evergreen_short_datetime` is also directly supported as `from evergreen.util import parse_evergreen_short_datetime`.

```python
def parse_evergreen_datetime(evg_date: Optional[Any]) -> Optional[datetime]: ...
def parse_evergreen_short_datetime(evg_date: Optional[str]) -> Optional[datetime]: ...
def parse_evergreen_date(evg_date: Optional[str]) -> Optional[date]: ...
def format_evergreen_datetime(when: datetime) -> str: ...
def format_evergreen_date(when: datetime) -> str: ...
```

- `src.evergreen.util.parse_evergreen_datetime` returns `None` for falsey input, converts `int` and `float` Unix timestamps with `datetime.fromtimestamp`, and parses Evergreen datetime strings such as `2019-02-13T14:55:37.000Z` and `2019-02-13T14:55:37Z` with dateutil-style parsing.
- `src.evergreen.util.parse_evergreen_short_datetime` returns `None` for falsey input and otherwise parses `%Y-%m-%dT%H:%M:%SZ`.
- `src.evergreen.util.parse_evergreen_date` returns `None` for falsey input and otherwise parses `%Y-%m-%d` to a `date`.
- `src.evergreen.util.format_evergreen_datetime` formats with a format string containing literal surrounding double quotes: output shape is `"YYYY-MM-DDTHH:MM:SS.000Z"`.
- `src.evergreen.util.format_evergreen_date` formats `YYYY-MM-DD`.

### Component: Alias, manifest, stats, and nested task records

#### Classes: `DisplayTaskAlias` and `VariantAlias`
**Import Path:** `from evergreen.alias import DisplayTaskAlias, VariantAlias`

```python
class DisplayTaskAlias(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...

class VariantAlias(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.alias.DisplayTaskAlias` exposes `name` from JSON key `"Name"` and `execution_tasks` from `"ExecutionTasks"`. `src.evergreen.alias.VariantAlias` exposes `variant` from `"Variant"` and `tasks` from `"Tasks"`.

```python
@property
def VariantAlias.display_tasks(self) -> List[DisplayTaskAlias]: ...
```

`src.evergreen.alias.VariantAlias.display_tasks` reads the required `"DisplayTasks"` key directly. If that key is present with a falsey value, it returns `[]`; otherwise it returns one `DisplayTaskAlias` per entry. A missing `"DisplayTasks"` key is not specially handled and raises the normal `KeyError`.

#### Class: `Manifest`
**Import Path:** `from evergreen.manifest import Manifest`; also re-exported as `from evergreen import Manifest`

```python
class Manifest(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.manifest.Manifest` exposes `id`, `revision`, `project`, and `branch`. `src.evergreen.manifest.Manifest.modules` returns a `Dict[str, ManifestModule]`; when the payload lacks `"modules"`, it returns `{}`. Each module value exposes at least `name` (the module-map key), `branch`, `repo`, `revision`, `owner`, and `url`.

#### Class: `TestStats`
**Import Path:** `from evergreen.stats import TestStats`; also re-exported as `from evergreen import TestStats`

```python
class TestStats(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.stats.TestStats` exposes `test_file`, `task_name`, `test_name`, `variant`, `distro`, `date`, `num_pass`, `num_fail`, and `avg_duration_pass`; `date` is parsed as an Evergreen date. `TaskStats` is a sibling stats wrapper covered with historical metrics, but `TestStats` is the test-stat model in this ability.

#### Class: `OomTrackerInfo`
**Import Path:** `from evergreen.task import OomTrackerInfo`

```python
class OomTrackerInfo(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.task.OomTrackerInfo` is a thin nested task-status wrapper with direct attributes `detected` and `pids`. It has no extra behavior beyond the base object contract and is normally surfaced through `Task.status_details.oom_tracker_info`.

### Component: Build and version models

#### Class: `Build`
**Import Path:** `from evergreen.build import Build`; also re-exported as `from evergreen import Build`

```python
class Build(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    def get_project_identifier(self) -> str: ...
    def get_tasks(self, fetch_all_executions: bool = False) -> List[Task]: ...
    def get_version(self) -> Version: ...
    def get_metrics(self, task_filter_fn: Callable = None) -> Optional[BuildMetrics]: ...
```

`src.evergreen.build.Build` exposes fields including `id` from `"_id"`, `project_id`, `project_identifier`, `create_time`, `start_time`, `finish_time`, `version`, `build_variant`, `status`, `tasks`, `activated`, and `display_name`. `src.evergreen.build.Build.status_counts` wraps the required `json["status_counts"]` object; the returned `StatusCounts` exposes at least `succeeded`, `failed`, `started`, `timed_out`, and `undispatched`. `src.evergreen.build.Build.get_project_identifier` returns `project_identifier`. `src.evergreen.build.Build.get_tasks` calls `self._api.tasks_by_build(self.id, fetch_all_executions)`. `src.evergreen.build.Build.get_version` calls `self._api.version_by_id(self.version)`. `src.evergreen.build.Build.get_metrics` returns `None` only when `status == "created"`; otherwise it returns a calculated `BuildMetrics`. `is_completed()` is true for statuses `"failed"` and `"success"`; `repr(build)` is `Build(<id>)`.

#### Class: `Version`
**Import Path:** `from evergreen.version import Version`; also re-exported as `from evergreen import Version`

```python
class Version(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    def build_by_variant(self, build_variant: str) -> Build: ...
    def get_builds(self) -> List[Build]: ...
    def get_manifest(self) -> Manifest: ...
    def get_modules(self) -> Optional[Dict[str, ManifestModule]]: ...
    def get_patch(self) -> Optional[Patch]: ...
    def is_completed(self) -> bool: ...
    def is_patch(self) -> bool: ...
    def get_metrics(self, task_filter_fn: Optional[Callable] = None) -> Optional[VersionMetrics]: ...
```

`src.evergreen.version.Version` exposes `version_id`, parsed `create_time`/`start_time`/`finish_time`, `revision`, `project`, `status`, `project_identifier`, and `aborted`. `src.evergreen.version.Version.build_variants_status` returns `[]` when `"build_variants_status"` is missing or falsey; otherwise it returns wrappers exposing `build_variant` and `build_id`. During construction a truthy `build_variants_status` creates the variant-to-build mapping used by `src.evergreen.version.Version.build_by_variant`; malformed objects without that mapping should surface normal `AttributeError` or `KeyError` behavior rather than returning `None`.

`src.evergreen.version.Version.requester` returns a `Requester` enum selected by uppercasing `json.get("requester", "UNKNOWN")`. `Requester` is imported as `from evergreen.version import Requester` and is also available from `from evergreen.api import Requester`; members include `PATCH_REQUEST`, `GITTER_REQUEST`, `GITHUB_PULL_REQUEST`, `MERGE_TEST`, `AD_HOC`, `TRIGGER_REQUEST`, and `UNKNOWN`. Patch requesters are `PATCH_REQUEST`, `GITHUB_PULL_REQUEST`, and `MERGE_TEST`. `src.evergreen.version.Version.is_patch` uses requester-based classification when requester is not `UNKNOWN`; otherwise it returns `not self.version_id.startswith(self.project.replace("-", "_"))`.

`src.evergreen.version.Version.get_builds` delegates to `builds_by_version(self.version_id)`. `src.evergreen.version.Version.get_manifest` calls `manifest(self.project, self.revision)`, and `src.evergreen.version.Version.get_modules` returns that manifest’s `modules`. `src.evergreen.version.Version.get_patch` returns `patch_by_id(self.version_id)` only for patch versions, otherwise `None`. `src.evergreen.version.Version.is_completed` is true only for `"failed"` and `"success"`. `src.evergreen.version.Version.get_metrics` returns `None` when `status == "created"`; otherwise it returns calculated `VersionMetrics`. `repr(version)` is `Version(<version_id>)`.

### Component: Host and distro models

#### Class: `Host`
**Import Path:** `from evergreen.host import Host`; also re-exported as `from evergreen import Host`

```python
class Host(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    def get_build(self) -> Build: ...
    def get_version(self) -> Version: ...
```

`src.evergreen.host.Host` exposes `host_id`, `host_url`, `provisioned`, `started_by`, `host_type`, `user`, `status`, and `user_host`. `src.evergreen.host.Host.running_task` wraps the required `json["running_task"]`; the returned `RunningTask` exposes `task_id`, `name`, parsed `dispatch_time`, `version_id`, and `build_id`, and resolves related objects through `build_by_id(build_id)` and `version_by_id(version_id)`. `src.evergreen.host.Host.get_build` and `src.evergreen.host.Host.get_version` delegate through that `RunningTask`. `Host.distro` wraps required `json["distro"]` and exposes at least `distro_id`, `provider`, and `image_id`. `str(host)` returns exactly `"{host_id}: {distro_id} - {status}"`.

#### Class: `Distro`
**Import Path:** `from evergreen.distro import Distro`; also re-exported as `from evergreen import Distro`

```python
class Distro(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.distro.Distro` exposes fields such as `name`, `provider`, `image_id`, `arch`, `work_dir`, `pool_size`, `user`, and `disabled`. `src.evergreen.distro.Distro.settings` returns `None` if `"settings"` is absent. For provider `"ec2-ondemand"` or `"ec2-auto"`, it returns an AWS settings wrapper with fields such as `ami`, `instance_type`, `region`, and `mount_points`; missing `mount_points` returns `[]`. For `"docker"`, it returns a Docker settings wrapper with `image_url`. For `"static"`, it returns a static settings wrapper whose `hosts` is a `List[str]` of host names and returns `[]` when `"hosts"` is absent. Unknown providers return the raw settings dict.

`src.evergreen.distro.Distro.expansions` returns a `Dict[str, str]` keyed by each expansion entry’s `"key"` when `"expansions"` is present; if no expansion mapping has been loaded and the key is absent, it returns `None`. `src.evergreen.distro.Distro.planner_settings` and `src.evergreen.distro.Distro.finder_settings` wrap required `json["planner_settings"]` and `json["finder_settings"]` respectively, so missing keys raise normal `KeyError`; both wrappers expose at least `version` when present.

Metrics return types (`BuildMetrics`, `VersionMetrics`) and patch return types (`Patch`) are defined in their workflow sections; this ability’s contract is the model linkage and the `None` gates above.

## Project, version, and build navigation

This ability covers read-only navigation from Evergreen projects to version listings, recent-version matrix data, builds attached to versions, and manifest/module data for a revision. The workflow is driven by `EvergreenApi` project/version endpoints and by model helpers on `Project`, `RecentVersions`, `Version`, and `Build`.

### Component: API entry points for project and version browsing

These methods live on `EvergreenApi` and return the navigation models described below. They use the shared REST v2 transport behavior documented in the API-client section.

```python
def all_projects(self, project_filter_fn: Optional[Callable] = None) -> List[Project]: ...
def project_by_id(self, project_id: str) -> Project: ...
def recent_versions_by_project(self, project_id: str, params: Optional[Dict] = None) -> RecentVersions: ...
def versions_by_project(
    self,
    project_id: str,
    requester: Requester = Requester.GITTER_REQUEST,
    start: Optional[int] = None,
    limit: Optional[int] = None,
) -> Iterator[Version]: ...
def builds_by_version(self, version_id: str, params: Optional[Dict] = None) -> List[Build]: ...
def build_by_id(self, build_id: str) -> Build: ...
def manifest(self, project_id: str, revision: str) -> Manifest: ...
```

Behavioral contracts:
- `all_projects()` requests `GET /projects`, wraps each returned JSON document as a `Project`, and optionally filters the resulting `Project` objects with `project_filter_fn(project)`.
- `project_by_id(project_id)` requests `GET /projects/{project_id}` and returns one `Project`.
- `recent_versions_by_project(project_id, params=None)` requests `GET /projects/{project_id}/recent_versions` with the supplied `params` and returns a `RecentVersions` wrapper over the response JSON.
- `versions_by_project(...)` requests `GET /projects/{project_id}/versions` lazily. Request params always include `requester` with default `Requester.GITTER_REQUEST`; `start` and `limit` are included only when not `None`. The returned iterator preserves the API/page order, which project navigation treats as newest-first.
- `builds_by_version(version_id, params=None)` requests `GET /versions/{version_id}/builds` and returns `Build` wrappers. `build_by_id(build_id)` requests `GET /builds/{build_id}`.
- `manifest(project_id, revision)` is the version-to-manifest lookup used by `Version.get_manifest()`.

### Component: Project model and latest-version lookup

**Import Path:** primary/tested `from evergreen.project import Project`; also re-exported as `from evergreen import Project`.

#### Class: `src.evergreen.project.Project`

`Project` is a `_BaseEvergreenObject` wrapper over raw project JSON and the owning API client.

```python
class Project(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    def __str__(self) -> str: ...
    def most_recent_version(self) -> Version: ...
```

Important exposed attributes include `batch_time`, `branch_name`, `display_name`, `enabled`, `identifier`, `id`, `owner_name`, `private`, `remote_path`, `repo_name`, `tracked`, `deactivated_previous` (from JSON key `deactivate_previous`), `admins`, `tracks_push_events`, `pr_testing_enabled`, and `commit_queue`. As with other Evergreen objects, unknown explicit properties may still be available through base-object JSON attribute fallback, while missing attributes follow the base-object behavior.

`__str__()` returns `self.identifier`.

#### Method: `src.evergreen.project.Project.most_recent_version`

```python
def most_recent_version(self) -> Version: ...
```

Returns the first item yielded by `self._api.versions_by_project(self.identifier)`. The method uses the project `identifier`, not `id`. If the version iterator is empty, the normal `StopIteration` from `next(...)` propagates.

### Component: Recent-version matrix view

**Import Path:** `from evergreen.version import RecentVersions`

#### Class: `src.evergreen.version.RecentVersions`

`RecentVersions` wraps the matrix-shaped response from `/projects/{project_id}/recent_versions`. The top-level payload is expected to contain `build_variants`, `rows`, and `versions`.

```python
class RecentVersions(_BaseEvergreenObject):
    rows: Any
    build_variants: Any

    @property
    def row_map(self) -> Dict[str, RecentVersionRow]: ...

    @property
    def versions(self) -> List[Version]: ...
```

- `rows` and `build_variants` expose the same-named top-level JSON values.
- `src.evergreen.version.RecentVersions.row_map` returns a dictionary preserving the original keys from `json["rows"]`; each value is a `RecentVersionRow` wrapper for the corresponding row payload.
- `versions` returns a list of `Version` wrappers built from each top-level wrapper object’s nested `"versions"` value, not from the wrapper object itself.

#### Supporting row schema: `RecentVersionRow`

A recent-version row exposes `build_variant` directly from the row payload. Its `builds` property returns `Dict[str, Build]` by preserving the original keys from the row’s `"builds"` mapping and wrapping each nested build JSON object as a `Build`.

### Component: Version-to-build and version-to-manifest navigation

`Version` is a supporting returned object for this workflow. It follows the shared `_BaseEvergreenObject` JSON-wrapper contract and exposes the navigation-relevant fields `version_id`, `project`, `revision`, `status`, `project_identifier`, and `build_variants_status`.

Navigation-facing methods:

```python
def build_by_variant(self, build_variant: str) -> Build: ...
def get_builds(self) -> List[Build]: ...
def get_manifest(self) -> Manifest: ...
def get_modules(self) -> Optional[Dict[str, ManifestModule]]: ...
```

Behavioral contracts:
- `build_variants_status` returns a list of status wrappers for `json["build_variants_status"]`; if that key is missing or falsey, it returns `[]`.
- Each build-variant status wrapper exposes at least `build_variant` and `build_id`.
- `build_by_variant(build_variant)` looks up the selected variant’s build id and delegates to `self._api.build_by_id(build_id)`. Unknown variants propagate the normal `KeyError`; if the payload lacks usable build-variant mapping data, normal attribute/key lookup errors propagate rather than returning `None`.
- `get_builds()` delegates to `self._api.builds_by_version(self.version_id)`.
- `get_manifest()` delegates to `self._api.manifest(self.project, self.revision)`.
- `get_modules()` returns `self.get_manifest().modules`.

### Component: Build back-reference to versions

`Build` is the build-side supporting object in this navigation path. The relevant field is `version`, which stores the parent version id from the build JSON.

```python
def get_version(self) -> Version: ...
```

`get_version()` returns `self._api.version_by_id(self.version)`, allowing traversal back from a build to its owning version.

Together, `src.evergreen.project.Project`, `src.evergreen.project.Project.most_recent_version`, `src.evergreen.version.RecentVersions`, and `src.evergreen.version.RecentVersions.row_map` define the direct project/recent-version interfaces for this ability; `Version`, `Build`, `Manifest`, and `ManifestModule` provide the minimal supporting objects needed to continue navigation from those interfaces.

## Task lifecycle and execution inspection

This ability covers Evergreen task lookup, state-control requests, and the task-side inspection helpers for executions, display-task members, artifacts, logs, status classification, wait timing, and OOM metadata.

### Component: EvergreenApi task endpoints

**Import Path:** `from evergreen.api import EvergreenApi`

```python
def task_by_id(self, task_id: str, fetch_all_executions: Optional[bool] = None) -> Task: ...
def tasks_by_project(self, project_id: str, statuses: Optional[List[str]] = None) -> List[Task]: ...
def tasks_by_project_and_commit(self, project_id: str, commit_hash: str, params: Optional[Dict] = None) -> List[Task]: ...
def tasks_by_build(self, build_id: str, fetch_all_executions: Optional[bool] = None) -> List[Task]: ...
def configure_task(self, task_id: str, activated: Optional[bool] = None, priority: Optional[int] = None) -> None: ...
def restart_task(self, task_id: str) -> None: ...
def abort_task(self, task_id: str) -> None: ...
```

- `task_by_id()` GETs `/tasks/{task_id}` and wraps the response as `Task`. If `fetch_all_executions is not None`, it sends `{"fetch_all_executions": fetch_all_executions}`; otherwise request params are `None`.
- `tasks_by_project()` GETs `/projects/{project_id}/versions/tasks` through the paginated helper and returns all pages as `List[Task]`. With `statuses` provided, params are `{"status": statuses}`; otherwise `None`.
- `tasks_by_project_and_commit()` GETs `/projects/{project_id}/revisions/{commit_hash}/tasks` through the paginated helper and returns all pages as `List[Task]`. Its optional `params` dict is forwarded unchanged.
- `tasks_by_build()` GETs `/builds/{build_id}/tasks` through the paginated helper and returns `List[Task]`. It sends `{}` by default, adding `{"fetch_all_executions": 1}` only when `fetch_all_executions` is truthy.
- `configure_task()` PATCHes `/tasks/{task_id}` with JSON containing only provided keys, in insertion order `activated` then `priority` when both are set. `restart_task()` POSTs `/tasks/{task_id}/restart`; `abort_task()` POSTs `/tasks/{task_id}/abort`.

### Component: `src.evergreen.task.Task`

**Import Path:** `from evergreen.task import Task`

```python
class Task(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`Task` inherits the base Evergreen object contract: it stores raw `json`, keeps `_api`, parses task datetime fields such as `create_time`, `dispatch_time`, `finish_time`, `ingest_time`, `scheduled_time`, and `start_time` to `datetime`, and raises `AttributeError("Unknown attribute {name}")` for unavailable attributes. Important exposed fields include `task_id`, `execution`, `status`, `display_only`, `execution_tasks`, `scheduled_time`, `start_time`, `finish_time`, `ingest_time`, and `time_taken_ms`.

**Execution and display-task methods**

```python
def get_execution(self, execution: int) -> Optional[Task]: ...
def get_execution_or_self(self, execution: int) -> Task: ...
def get_execution_tasks(self, filter_fn: Optional[Callable[[Task], bool]] = None) -> Optional[List[Task]]: ...
```

- `src.evergreen.task.Task.get_execution` returns `self` for the current execution, searches `previous_executions` when that key exists, wraps a matching entry as `Task`, and returns `None` when no match exists.
- `src.evergreen.task.Task.get_execution_or_self` returns the matching execution or falls back to `self`.
- `src.evergreen.task.Task.get_execution_tasks` returns `None` for non-display tasks. For display tasks it fetches each id in `execution_tasks` with `task_by_id(..., fetch_all_executions=True)`, aligns each child to the display task’s current execution via `get_execution_or_self`, preserves the original `execution_tasks` order, and applies `filter_fn` after alignment while preserving order.

**Artifacts, manifest, test, and log helpers**

```python
@property
def artifacts(self) -> List[Artifact]: ...
def get_manifest(self) -> Manifest: ...
def get_tests(self, status: Optional[str] = None, execution: Optional[int] = None) -> List[Tst]: ...
def get_num_of_tests(self) -> int: ...
@property
def log_map(self) -> Dict: ...
def retrieve_log(self, log_name: str, raw: bool = False) -> str: ...
def stream_log(self, log_name: str) -> Iterable[str]: ...
```

- `src.evergreen.task.Task.artifacts` returns `[]` for a missing or falsey `artifacts` value; otherwise it returns artifact objects exposing at least `name`, `url`, `visibility`, and `ignore_for_fetch`.
- `src.evergreen.task.Task.get_manifest` calls `manifest_for_task(self.task_id)`. `src.evergreen.task.Task.get_tests` calls `tests_by_task(self.task_id, status=status, execution=...)`, defaulting omitted `execution` to `self.execution`. `src.evergreen.task.Task.get_num_of_tests` calls `num_of_tests_by_task(self.task_id)`.
- `src.evergreen.task.Task.log_map` one-time-caches a plain dict copied from required payload key `json["logs"]`; if the key is absent, normal `KeyError` behavior is exposed. `src.evergreen.task.Task.retrieve_log` and `src.evergreen.task.Task.stream_log` index `log_map[log_name]`, so unknown log names also raise normal key lookup errors.

**Status, lifecycle, wait-time, and OOM helpers**

```python
@property
def status_details(self) -> StatusDetails: ...
def get_status_score(self) -> StatusScore: ...
def is_success(self) -> bool: ...
def is_test_failure(self) -> bool: ...
def is_system_failure(self) -> bool: ...
def is_timeout(self) -> bool: ...
def is_setup_failure(self) -> bool: ...
def is_undispatched(self) -> bool: ...
def is_completed(self) -> bool: ...
def is_active(self) -> bool: ...
def wait_time(self) -> Optional[timedelta]: ...
def wait_time_once_unblocked(self) -> Optional[timedelta]: ...
def has_oom(self) -> bool: ...
def get_oom_pids(self) -> List[int]: ...
```

- `src.evergreen.task.Task.status_details` wraps required key `json["status_details"]`; missing data raises `KeyError`.
- Success is `status == "success"`; undispatched is `status == "undispatched"`; completed is only `"success"` or `"failed"`.
- Test/system/setup failure checks require a non-success task and compare `status_details.type` to `"test"`, `"system"`, or `"setup"`. Timeout requires non-success and truthy `status_details.timed_out`.
- `src.evergreen.task.Task.is_active` is truthiness-based: it is truthy when `scheduled_time` is present and `finish_time` is absent, otherwise falsey.
- `src.evergreen.task.Task.wait_time` returns `start_time - ingest_time` when both exist; `src.evergreen.task.Task.wait_time_once_unblocked` returns `start_time - scheduled_time` when both exist; otherwise each returns `None`.
- `src.evergreen.task.Task.has_oom` returns `status_details.oom_tracker_info.detected`. `src.evergreen.task.Task.get_oom_pids` returns the OOM pid list when truthy, otherwise `[]`.

### Component: Status detail and score models

**Import Paths:** `from src.evergreen.task import StatusDetails`; `from evergreen.task import StatusScore`

```python
class StatusDetails(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...

class StatusScore(IntEnum): ...
```

`src.evergreen.task.StatusDetails` exposes `status`, `type`, `desc`, and `timed_out`. `src.evergreen.task.StatusDetails.oom_tracker_info` wraps required key `json["oom_tracker_info"]` as an OOM-info object exposing `detected` and `pids`; absent data raises normal key lookup errors.

`src.evergreen.task.StatusScore` has exact values: `SUCCESS = 1`, `FAILURE = 2`, `FAILURE_SYSTEM = 3`, `FAILURE_TIMEOUT = 4`, and `UNDISPATCHED = 5`. `Task.get_status_score()` uses precedence: success, then undispatched, then timeout, then system failure, otherwise generic failure; a timed-out system failure therefore scores as `FAILURE_TIMEOUT`.

Names covered: `src.evergreen.task.Task`, `src.evergreen.task.StatusDetails`, `src.evergreen.task.StatusScore`, `src.evergreen.task.Task.artifacts`, `src.evergreen.task.Task.get_execution`, `src.evergreen.task.Task.get_execution_or_self`, `src.evergreen.task.Task.get_execution_tasks`, `src.evergreen.task.Task.get_manifest`, `src.evergreen.task.Task.get_num_of_tests`, `src.evergreen.task.Task.get_oom_pids`, `src.evergreen.task.Task.get_status_score`, `src.evergreen.task.Task.get_tests`, `src.evergreen.task.Task.has_oom`, `src.evergreen.task.Task.is_active`, `src.evergreen.task.Task.is_completed`, `src.evergreen.task.Task.is_setup_failure`, `src.evergreen.task.Task.is_success`, `src.evergreen.task.Task.is_system_failure`, `src.evergreen.task.Task.is_test_failure`, `src.evergreen.task.Task.is_timeout`, `src.evergreen.task.Task.is_undispatched`, `src.evergreen.task.Task.log_map`, `src.evergreen.task.Task.retrieve_log`, `src.evergreen.task.Task.status_details`, `src.evergreen.task.Task.stream_log`, `src.evergreen.task.Task.wait_time`, `src.evergreen.task.Task.wait_time_once_unblocked`, `src.evergreen.task.StatusDetails.oom_tracker_info`.

## Logs, tests, and task JSON retrieval

This ability covers task output inspection: listing test-result records, reading per-test and task logs, counting tests, and retrieving plugin-published task JSON payloads or their historical series.

### Component: Test result objects and per-test logs

**Import Path:** `from evergreen.tst import Tst` is the canonical tested import for `src.evergreen.tst.Tst`. `Tst` is also re-exported as `from evergreen import Tst`. The log wrapper `src.evergreen.tst.Logs` is returned by `Tst.logs` and is available from the same `evergreen.tst` module; do not treat `src.evergreen.tst` as the public package path.

#### Class: `src.evergreen.tst.Tst`

```python
class Tst(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.tst.Tst` wraps one test result returned for a task. It keeps the raw payload on `.json`, stores the API client, and inherits the base Evergreen object behavior: explicitly declared attributes return mapped JSON values, additional JSON keys remain available through attribute fallback, and absent unknown attributes raise `AttributeError("Unknown attribute {name}")`.

Common mapped attributes are `task_id`, `status`, `test_file`, `exit_code`, `start_time`, and `end_time`. `start_time` and `end_time` are parsed with the repository’s Evergreen datetime parser; absent mapped fields evaluate to `None`.

##### Property: `src.evergreen.tst.Tst.logs`

```python
@property
def logs(self) -> Logs: ...
```

Returns a `src.evergreen.tst.Logs` wrapper over the nested `json["logs"]` payload. The `logs` key is required for this property; if it is missing, normal dictionary indexing raises `KeyError`.

#### Class: `src.evergreen.tst.Logs`

```python
class Logs(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    def stream(self) -> Iterable[str]: ...
```

`src.evergreen.tst.Logs` represents the log links attached to a single test result. Mapped fields include `url`, `line_num`, `url_raw`, `url_lobster`, `url_parsley`, and `log_id`; absent mapped fields return `None`.

`src.evergreen.tst.Logs.stream` delegates to `EvergreenApi.stream_log(self.url_raw)` and returns that iterable unchanged. Streaming therefore uses the raw log URL (`url_raw`, not `url`) and produces a generator/iterable of decoded text lines suitable for `for line in ...` consumption.

### Component: Task convenience methods for logs and tests

**Import Path:** `from evergreen.task import Task`

These methods are defined on `Task` and forward to the associated `EvergreenApi` instance:

```python
def get_tests(self, status: Optional[str] = None, execution: Optional[int] = None) -> List[Tst]: ...
def get_num_of_tests(self) -> int: ...
def retrieve_log(self, log_name: str, raw: bool = False) -> str: ...
def stream_log(self, log_name: str) -> Iterable[str]: ...
```

- `get_tests()` calls `api.tests_by_task(self.task_id, status=status, execution=...)`. If `execution` is omitted, it sends the task’s current `self.execution`; if an execution is provided, that exact value is sent, including `0`.
- `get_num_of_tests()` returns `api.num_of_tests_by_task(self.task_id)`.
- `retrieve_log(log_name, raw=False)` looks up `self.log_map[log_name]` and passes the mapped URL plus `raw` to `api.retrieve_task_log(...)`.
- `stream_log(log_name)` looks up `self.log_map[log_name]`, calls `api.stream_log(...)`, and returns the streaming iterable unchanged.
- `log_map` is built from `json["logs"]`; a missing `logs` object or an unknown `log_name` raises the normal `KeyError` from dictionary access.

### Component: Evergreen API endpoints for tests, logs, and task JSON

**Import Path:** `from evergreen.api import EvergreenApi`

#### Test listing and counts

```python
def tests_by_task(
    self, task_id: str, status: Optional[str] = None, execution: Optional[int] = None
) -> List[Tst]: ...
def single_test_by_task_and_test_file(self, task_id: str, test_file: str) -> List[Tst]: ...
def num_of_tests_by_task(self, task_id: str) -> int: ...
```

- `tests_by_task()` requests `/rest/v2/tasks/{task_id}/tests` and returns a list of `Tst` objects. It uses the client’s paginated collection behavior, following response `next` links and preserving item order across pages. With no filters it sends `params={}`; `status` adds `"status"`, `execution` adds `"execution"`, and both may be combined.
- `single_test_by_task_and_test_file()` requests the same endpoint with `params={"test_name": test_file}` and still returns a list of `Tst` objects, even though the filter names a single test file.
- `num_of_tests_by_task()` requests `/rest/v2/tasks/{task_id}/tests/count` with no params and returns `int(response.text)`.

#### Log transport

```python
def retrieve_task_log(self, log_url: str, raw: bool = False) -> str: ...
def stream_log(self, log_url: str) -> Iterable: ...
```

Both methods call the supplied `log_url` directly; they do not prepend the Evergreen REST v2 base path. `retrieve_task_log(..., raw=False)` sends `params={}` and returns response text. `retrieve_task_log(..., raw=True)` sends `params={"text": "true"}`. `stream_log()` always sends `params={"text": "true"}` with streaming enabled and yields decoded lines from the response iterator.

#### Task JSON retrieval

```python
def json_by_task(self, task_id: str, json_key: str) -> Dict[str, Any]: ...
def json_history_for_task(self, task_id: str, task_name: str, json_key: str) -> List[Dict[str, Any]]: ...
```

- `json_by_task()` uses the plugin JSON base path `/plugin/json/task/{task_id}/{json_key}` with no params and returns the JSON payload object from that endpoint through the same paginated/linked-response handling used by collection APIs. The result is not wrapped in a model class.
- `json_history_for_task()` uses `{api_server}/api/2/task/{task_id}/json/history/{task_name}/{json_key}` with no params and returns the chronological JSON series as a `List[Dict[str, Any]]`, preserving the order delivered by the endpoint and any followed pages.

## Patch workflows and commit queue

This ability covers Evergreen patch inspection and patch-oriented scheduling data: patch records expose GitHub metadata, module code changes, variant/task selections, commit-queue state, and related version lookup, while `EvergreenApi` provides endpoints for listing, configuring, diffing, creating, and queue-inspecting patches.

### Component: Patch model and returned patch metadata

#### Class: `src.evergreen.patch.Patch`

**Import Path:** primary/tested form `from evergreen.patch import Patch`; additional package shortcut `from evergreen import Patch`.

```python
class Patch(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    @property
    def github_patch_data(self) -> GithubPatchData: ...
    @property
    def module_code_changes(self) -> List[ModuleCodeChanges]: ...
    @property
    def variants_tasks(self) -> List[VariantsTasks]: ...
    def task_list_for_variant(self, variant: str) -> Set[str]: ...
    def get_version(self) -> Version: ...
    def is_in_commit_queue(self) -> bool: ...
    def __str__(self) -> str: ...
```

`Patch` wraps one patch JSON document and follows the shared `_BaseEvergreenObject` behavior: raw data is kept on `.json`, known fields are exposed as attributes, and nested records are wrapper objects with attribute access rather than plain dicts. Important direct attributes include `patch_id`, `description`, `project_id`, `branch`, `git_hash`, `patch_number`, `author`, `version`, `status`, parsed `create_time`, parsed `start_time`, parsed `finish_time`, `builds`, `tasks`, `activated`, `alias`, and `commit_queue_position`.

- `src.evergreen.patch.Patch.github_patch_data` returns a `GithubPatchData` wrapper for the required `github_patch_data` payload. The returned object exposes `pr_number`, `base_owner`, `base_repo`, `head_owner`, `head_repo`, `head_hash`, and `author`. The property assumes the key exists; missing data is not treated as an empty optional record.
- `src.evergreen.patch.Patch.module_code_changes` returns a `List[ModuleCodeChanges]`, one wrapper object per entry in `module_code_changes`. Each element exposes at least `branch_name`, `html_link`, `raw_link`, and `commit_messages`; it is not returned as a raw dict.
- `src.evergreen.patch.Patch.variants_tasks` returns a `List[VariantsTasks]`, one wrapper per variant selection in the required `variants_tasks` payload.
- `src.evergreen.patch.Patch.task_list_for_variant(variant)` returns the selected variant’s tasks as a `Set[str]`. If `variant` is not present, normal missing-key behavior is propagated as `KeyError`.
- `src.evergreen.patch.Patch.is_in_commit_queue()` returns `True` exactly when `commit_queue_position is not None and commit_queue_position >= 0`; `None` and negative positions are not queued.
- `get_version()` resolves `self.version` through `self._api.version_by_id(self.version)`, matching the reciprocal version-to-patch navigation documented elsewhere.
- `__str__()` returns `"{patch_id}: {description}"`.

`src.evergreen.patch.VariantsTasks` is a supporting returned type from `Patch.variants_tasks`, not a separately required public import for this ability. Its minimal exposed schema is `name` and `src.evergreen.patch.VariantsTasks.tasks`, where `tasks` is a property returning `Set[str]` from the entry’s required `tasks` list. Repeated access may reuse derived values, but the observable contract is the set contents.

### Component: Commit queue model

#### Class: `src.evergreen.commitqueue.CommitQueue`

**Import Path:** primary/tested form `from evergreen.commitqueue import CommitQueue`; additional package shortcut `from evergreen import CommitQueue`.

```python
class CommitQueue(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    @property
    def queue(self) -> List[CommitQueueItem]: ...
```

`src.evergreen.commitqueue.CommitQueue` wraps the response for a project commit queue. It exposes `queue_id` from the payload and `src.evergreen.commitqueue.CommitQueue.queue` as a list of `CommitQueueItem` wrappers. If the payload’s `queue` value is falsy, including `None`, `queue` returns `[]`. Queue items expose at least `issue` and `modules` as attributes.

### Component: Patch and commit-queue API entry points

**Import Path:** `from evergreen.api import EvergreenApi`

```python
def patches_by_project(self, project_id: str, params: Dict = None) -> Iterable[Patch]: ...
def patches_by_project_time_window(
    self, project_id: str, before: datetime, after: datetime,
    params: Dict = None, time_attr: str = "create_time"
) -> Iterable[Patch]: ...
def patches_by_user(
    self, user_id: str, start_at: Optional[datetime] = None,
    limit: Optional[int] = None
) -> Iterable[Patch]: ...
def patch_by_id(self, patch_id: str, params: Dict = None) -> Patch: ...
def update_patch_status(
    self, patch_id: str, activated: Optional[bool] = None,
    priority: Optional[int] = None
) -> None: ...
def configure_patch(self, patch_id: str, variants: Any, description: Optional[str] = None) -> None: ...
def get_patch_diff(self, patch_id: str) -> str: ...
def commit_queue_for_project(self, project_id: str) -> CommitQueue: ...
def patch_from_diff(
    self, diff_file_path: str, params: str, base: str, task: str,
    project: str, description: str, variant: str,
    author: Optional[str] = None
) -> PatchCreationDetails: ...
```

- `patches_by_project()` requests `GET /projects/{project_id}/patches` and yields `Patch` objects. With `params=None`, the first request uses `{"limit": 100}`. Results are treated as descending by creation time and are suitable for `patches_by_project_time_window()`, which filters the iterator to the requested `before`/`after` window using `time_attr`.
- `patches_by_user()` requests `GET /users/{user_id}/patches` and yields `Patch` objects. It adds `start_at` only when not `None` and `limit` only when not `None`; when neither is supplied, the default lazy pagination limit is `100`.
- `patch_by_id()` requests `GET /patches/{patch_id}` and forwards the optional `params` dict unchanged to the request, returning a `Patch`.
- `update_patch_status()` sends `PATCH /patches/{patch_id}` with a JSON body containing only provided keys: `activated`, `priority`, or both.
- `configure_patch()` sends `POST /patches/{patch_id}/configure`. The supplied `variants` object is serialized unchanged under the `"variants"` key; `"description"` is included only when provided. Do not impose a dict-only schema on `variants`.
- `get_patch_diff()` requests `GET /patches/{patch_id}/raw` and returns a `str` made by JSON-serializing the parsed response JSON. It does not return raw response text, bytes, or a Python dict.
- `commit_queue_for_project()` requests `GET /commit_queue/{project_id}` and returns a `CommitQueue`.

`PatchCreationDetails` is the lightweight result object returned by `patch_from_diff()`. It behaves like a named tuple with a single field/attribute `url: str`.

`patch_from_diff()` executes the Evergreen CLI command in this exact argument order:

```text
evergreen patch-file --diff-file {diff_file_path} --description '{description}' --param {params} --base {base} --tasks {task} --variants {variant} --project {project} -y -f
```

When `author` is provided, append `--author {author}`. The method parses the first Evergreen URL from the command’s stderr output and returns `PatchCreationDetails(url=<parsed url>)`; if no URL can be parsed, it raises a generic `Exception` whose message begins `Unable to parse URL from command output:`.

## Task annotations and issue linking

This ability covers Evergreen task-level annotations: reading structured annotation records and writing notes, issue links, suspected issues, metadata, metadata links, and created-ticket references for a specific task execution.

### Component: Read-side annotation model

#### Class: `src.evergreen.task_annotations.TaskAnnotation`

**Import Path:** primary tested form: `import evergreen.task_annotations` then access `evergreen.task_annotations.TaskAnnotation` (or an alias such as `under_test.TaskAnnotation`). Also supported: `from evergreen.task_annotations import TaskAnnotation` and package-root re-export `from evergreen import TaskAnnotation`.

**Signature:**
```python
class TaskAnnotation(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.task_annotations.TaskAnnotation` wraps one annotation document. Like other Evergreen object wrappers, it retains the raw payload in `.json` and exposes declared fields as attributes.

**Direct fields and properties:**
- `task_id`: value from `"task_id"`.
- `task_execution`: value from `"task_execution"`.
- `issues -> List[IssueLink]`: wraps each entry in `json.get("issues", [])`; missing data returns `[]`.
- `metadata -> Dict[str, Any]`: returns `json.get("metadata", {})`.
- `src.evergreen.task_annotations.TaskAnnotation.note -> Note`: wraps `json.get("note", {})`; the result is always a wrapper object, so a missing `message` resolves to `None` through normal object-wrapper attribute behavior.
- `src.evergreen.task_annotations.TaskAnnotation.suspected_issues -> List[IssueLink]`: wraps each entry in `json.get("suspected_issues", [])`; missing data returns `[]`.
- `src.evergreen.task_annotations.TaskAnnotation.metadata_links -> List[MetadataLink]`: wraps each entry in `json.get("metadata_links", [])`; missing data returns `[]`.

**Nested return-object schema:** these supporting wrappers do not require separate public import contracts, but callers can rely on these fields when returned by `TaskAnnotation`:
- `Note`: `message`, and `source` when the nested payload contains a `source` object.
- `IssueLink`: `url`, `issue_key`, and `source`.
- `MetadataLink`: `url`, `text`, and `source`.
- `Source`: `author`, `time`, and `requester`; `time` is parsed with the repository’s standard Evergreen datetime parser. `.source` returns a wrapper object whose `.json` is the nested source dictionary, not the raw dictionary itself.

### Component: Write-side request models

#### Class: `src.evergreen.api_requests.IssueLinkRequest`

**Import Path:** primary: `from evergreen.api_requests import IssueLinkRequest`; also package-root re-export: `from evergreen import IssueLinkRequest`.

**Signature:**
```python
class IssueLinkRequest(NamedTuple):
    issue_key: str
    url: str
    confidence_score: Optional[float] = None

    def as_dict(self) -> Dict[str, Any]: ...
```

`src.evergreen.api_requests.IssueLinkRequest` is used for both `issues` and `suspected_issues` annotation fields.

**Serialization contract:**
- `as_dict()` always returns `{"issue_key": issue_key, "url": url}`.
- It adds `"confidence_score": confidence_score` only when `confidence_score is not None`; the key is omitted otherwise.

**Supporting request model:** `MetadataLinkRequest` is the metadata-link payload type accepted by the write APIs. It is a `NamedTuple` with fields `url: str` and `text: str`. Annotation writes serialize each instance with `_asdict()`, producing dictionaries shaped as `{"url": ..., "text": ...}`.

### Component: Evergreen API annotation methods

These methods belong to `evergreen.api.EvergreenApi` and use the same transport conventions as the rest of the client.

```python
def get_task_annotation(
    self,
    task_id: str,
    execution: Optional[int] = None,
    fetch_all_executions: Optional[bool] = None,
) -> List[TaskAnnotation]: ...
```

- Calls `GET /tasks/{task_id}/annotations`.
- `execution` and `fetch_all_executions` are mutually exclusive. Passing both raises `ValueError` with exactly `"'execution' and 'fetch_all_executions' are mutually-exclusive"`.
- Query parameters are included whenever the corresponding argument is not `None`, even if falsey: `{"execution": execution}` or `{"fetch_all_executions": fetch_all_executions}`.
- If the response text, after stripping whitespace, is the literal string `null`, returns `[]`.
- Otherwise returns a list of `TaskAnnotation` objects from the response JSON array.

```python
def annotate_task(
    self,
    task_id: str,
    execution: Optional[int] = None,
    message: Optional[str] = None,
    issues: Optional[List[IssueLinkRequest]] = None,
    suspected_issues: Optional[List[IssueLinkRequest]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    metadata_links: Optional[List[MetadataLinkRequest]] = None,
) -> None: ...
```

- Sends `PUT /tasks/{task_id}/annotation`.
- The JSON body starts as `{"task_id": task_id}`.
- Optional keys are added only for arguments that are not `None`; no `null` placeholder keys are emitted.
- `execution` is encoded in the JSON body as `"task_execution"`. `execution=0` is valid and must produce `"task_execution": 0`.
- `message` becomes `"note": {"message": message}`.
- `issues` and `suspected_issues` become lists of `IssueLinkRequest.as_dict()` results.
- `metadata` is copied through as `"metadata"`.
- `metadata_links` becomes a list of metadata-link dictionaries with `url` and `text`.

```python
def file_ticket_for_task(
    self,
    task_id: str,
    execution: int,
    ticket_link: str,
    ticket_key: str,
) -> None: ...
```

- Sends `PUT /tasks/{task_id}/created_ticket`.
- The JSON body is exactly `{"url": ticket_link, "issue_key": ticket_key}`.
- Unlike `annotate_task()`, the execution is sent as request params: `{"execution": execution}`.

### Component: Task convenience methods

These methods are part of the existing `evergreen.task.Task` class and delegate to the owning API client using the task’s current identity and execution.

```python
def get_task_annotation(self) -> List[TaskAnnotation]: ...
```

Delegates exactly as `self._api.get_task_annotation(self.task_id, self.execution)`, so the current execution is passed as the `execution` argument rather than omitted or treated as `fetch_all_executions`.

```python
def annotate(
    self,
    message: Optional[str] = None,
    issues: Optional[List[IssueLinkRequest]] = None,
    suspected_issues: Optional[List[IssueLinkRequest]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    metadata_links: Optional[List[MetadataLinkRequest]] = None,
) -> None: ...
```

Delegates to `self._api.annotate_task(self.task_id, self.execution, message, issues, suspected_issues, metadata, metadata_links)`, preserving the same argument order and serialization behavior as `EvergreenApi.annotate_task()`.

## Performance result processing

This ability loads Evergreen `perf.json`-style task output, wraps it as performance data objects, and flattens thread-level benchmark results into per-measurement records that can be inspected or filtered by benchmark name.

### Component: API entry points and top-level payload

**Import Path:** `from evergreen.performance_results import PerformanceData`

#### Class: `src.evergreen.performance_results.PerformanceData`

```python
class PerformanceData(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...

    @property
    def test_batch(self) -> PerformanceTestBatch: ...

    def __repr__(self) -> str: ...
```

`PerformanceData` represents one performance-results document returned by Evergreen. It exposes named fields `name`, `project_id`, `task_name`, `task_id`, `variant`, `version_id`, `revision`, `order`, `tag`, and `create_time`; `create_time` is parsed with the repository’s short Evergreen datetime parser. Because it inherits `_BaseEvergreenObject`, raw JSON keys not declared as explicit properties remain available through attribute access, including `build_id`, `is_patch`, and the nested raw `data` object.

`repr(performance_data)` returns exactly `PerformanceData(<task_id>)`, where `<task_id>` is the object’s `task_id` value.

#### Property: `src.evergreen.performance_results.PerformanceData.test_batch`

```python
@property
def test_batch(self) -> PerformanceTestBatch: ...
```

Returns a `src.evergreen.performance_results.PerformanceTestBatch` object wrapping `self.json["data"]`. The returned batch keeps a `parent` reference to the originating `PerformanceData`.

#### Evergreen API producers

**Import Path:** `from evergreen.api import EvergreenApi`

```python
def performance_results_by_task(self, task_id: str) -> PerformanceData: ...
def performance_results_by_task_name(self, task_id: str, task_name: str) -> List[PerformanceData]: ...
```

- `EvergreenApi.performance_results_by_task(task_id)` performs a GET through the plugin JSON URL `/plugin/json/task/{task_id}/perf` and wraps the returned JSON document as a single `PerformanceData`.
- `EvergreenApi.performance_results_by_task_name(task_id, task_name)` performs a GET to `{api_server}/api/2/task/{task_id}/json/history/{task_name}/perf` and wraps each returned history entry as a `PerformanceData`, returning `List[PerformanceData]`.
- Both methods use the same pagination/request machinery as the other JSON retrieval APIs and pass no query parameters by default.

### Component: Returned batch and run objects

`src.evergreen.performance_results.PerformanceTestBatch` and `src.evergreen.performance_results.PerformanceTestRun` are returned supporting objects obtained from `PerformanceData.test_batch` and its run collections; they are documented here by their observable schema rather than as separate public import contracts.

#### Batch object: `src.evergreen.performance_results.PerformanceTestBatch`

A batch wraps the top-level `data` section of the perf payload. It exposes `start`, `end`, `errors`, and `storage_engine`, with `storage_engine` mapped from the raw key `storageEngine`.

Important members:

```python
@property
def test_runs(self) -> List[PerformanceTestRun]: ...

def test_runs_matching(self, tests: List[str]) -> List[PerformanceTestRun]: ...
```

- `src.evergreen.performance_results.PerformanceTestBatch.test_runs` returns one `src.evergreen.performance_results.PerformanceTestRun` per entry in the batch’s raw `results` list, preserving the source order.
- `src.evergreen.performance_results.PerformanceTestBatch.test_runs_matching(tests)` returns only runs satisfying the full inclusion predicate: if `tests` is not `None`, `run.test_name` must be in that list; `run.start` must not be `None`; and at least one normalized result in `run.test_results` must have `mean_value is not None`. Passing `None` for `tests` is accepted at runtime and disables only the name filter; the start and non-empty-mean filters still apply.

#### Run object: `src.evergreen.performance_results.PerformanceTestRun`

A run represents one benchmark entry inside a batch. It exposes `test_name` as an alias for raw key `name`, and `workload` from raw key `workload`; if `workload` is absent, the property returns `None`. Inherited raw-key access remains available, so callers can read `run.name` and `run.results` directly from the original JSON.

Important members:

```python
@property
def start(self) -> Optional[Any]: ...

@property
def end(self) -> Optional[Any]: ...

@property
def test_results(self) -> List[PerformanceTestResult]: ...
```

- `src.evergreen.performance_results.PerformanceTestRun.start` returns the raw outer `start` value when present; otherwise it falls back to `results["start"]` if present. It does not parse or normalize the value into a `datetime`.
- `src.evergreen.performance_results.PerformanceTestRun.end` follows the same rule for `end`, returning the raw outer value or falling back to `results["end"]`.
- `src.evergreen.performance_results.PerformanceTestRun.test_results` returns wrapper objects, not raw dictionaries. Each normalized result object exposes attribute access for `thread_level`, `recorded_values`, `mean_value`, and `measurement`.

### Component: Result normalization

**Import Path:** `from evergreen.performance_results import _format_performance_results`

#### Function: `src.evergreen.performance_results._format_performance_results`

```python
def _format_performance_results(results: Dict) -> List[Dict]: ...
```

Flattens a benchmark `results` mapping into dictionaries with exactly these keys: `thread_level`, `mean_value`, `recorded_values`, and `measurement`.

Behavior contract:

- Only top-level keys that are digit strings are treated as concrete thread levels; non-digit keys such as `start` and `end` are ignored entirely.
- Concrete thread levels are processed in numeric order and emitted as strings, so input keys such as `"1"`, `"16"`, `"4"`, `"8"` produce concrete output in `"1"`, `"4"`, `"8"`, `"16"` order.
- Within each concrete thread level, measurements are the thread-result keys that are not value-list companion keys. For each measurement, the returned dict has `mean_value` from the measurement key and `recorded_values` from the companion `<measurement>_values` key.
- After all concrete thread-level entries, the function appends one synthetic maximum entry per measurement. A maximum entry has `thread_level == "max"` and carries the `mean_value` and `recorded_values` from the concrete thread level with the greatest mean for that measurement. If equal maxima occur, the first encountered maximum remains selected.
- The function assumes the input has the companion `<measurement>_values` entries needed for each included measurement; missing companions are not converted into a custom repository exception.

The normalized dictionaries produced here are also the input used to create the result-wrapper objects returned by `src.evergreen.performance_results.PerformanceTestRun.test_results`.

## Metrics and historical statistics

This ability covers two related workflows: computing roll-up metrics from already-fetched builds and versions, and querying Evergreen historical reporting endpoints for test stats, task stats, and task reliability using shared date/requester conventions.

### Component: Build metric aggregation

**Import Path:** primary tested/public forms are `from evergreen.metrics import buildmetrics` and `import evergreen.metrics.buildmetrics as under_test`; the class is also importable as `from evergreen.metrics.buildmetrics import BuildMetrics`.

#### Class: `src.evergreen.metrics.buildmetrics.BuildMetrics`

```python
class BuildMetrics:
    def __init__(self, build: Build) -> None: ...
    def calculate(self, task_filter_fn: Optional[Callable] = None) -> "BuildMetrics": ...
    def as_dict(self, include_children: bool = False) -> Dict: ...
    def __str__(self) -> str: ...
```

`BuildMetrics` aggregates task outcome counters and timing for one build. `Build.get_metrics(task_filter_fn=None)` returns `None` only when the build status is exactly `"created"`; otherwise it returns `BuildMetrics(self).calculate(task_filter_fn)` and does not swallow `src.evergreen.errors.exceptions.ActiveTaskMetricsException`.

Member contracts:
- `src.evergreen.metrics.buildmetrics.BuildMetrics.calculate` calls the build’s task listing, applies `task_filter_fn(task)` when provided, preserves the filtered list on `task_list`, excludes `display_only` tasks from aggregate counters, then returns `self`. Display-only tasks remain in `task_list`, so `as_dict(include_children=True)` can still serialize them.
- `src.evergreen.metrics.buildmetrics.BuildMetrics._count_task` updates success, failure, undispatched, timeout, system-failure, display, timing, and processing-time counters for a single non-display task. Undispatched tasks increment `undispatched_count` and do not add timing data. Active tasks raise `ActiveTaskMetricsException(task, "Task in progress during metrics collection")`.
- `src.evergreen.metrics.buildmetrics.BuildMetrics._count_display_tasks` rolls up generated execution tasks by `generated_by` using the same `StatusScore` ordering as task lifecycle scoring. For a generated display group, `FAILURE_SYSTEM` increments both `display_system_failure_count` and `display_failure_count`; `FAILURE_TIMEOUT` increments both `display_timed_out_count` and `display_failure_count`; `UNDISPATCHED` increments only `display_undispatched_count`.
- `src.evergreen.metrics.buildmetrics.BuildMetrics._percent_tasks(n_tasks: int) -> float` returns `0` when `total_tasks` is zero, otherwise `n_tasks / total_tasks`. Display-task percentages use the analogous display total.

Observable properties include `src.evergreen.metrics.buildmetrics.BuildMetrics.total_tasks`, `src.evergreen.metrics.buildmetrics.BuildMetrics.total_display_tasks`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_tasks_success`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_tasks_failed`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_tasks_undispatched`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_tasks_timed_out`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_tasks_system_failure`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_display_tasks_success`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_display_tasks_failed`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_display_tasks_undispatched`, `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_display_tasks_timed_out`, and `src.evergreen.metrics.buildmetrics.BuildMetrics.pct_display_tasks_system_failure`.

Timing properties `src.evergreen.metrics.buildmetrics.BuildMetrics.create_time`, `src.evergreen.metrics.buildmetrics.BuildMetrics.start_time`, and `src.evergreen.metrics.buildmetrics.BuildMetrics.end_time` are the earliest task ingest/create time (falling back to task start when ingest is absent), earliest task start, and latest task finish. `src.evergreen.metrics.buildmetrics.BuildMetrics.makespan` and `src.evergreen.metrics.buildmetrics.BuildMetrics.wait_time` are `timedelta` values or `None`; `total_processing_time` is seconds from task `time_taken_ms / 1000`.

`src.evergreen.metrics.buildmetrics.BuildMetrics.as_dict` returns a dict whose `build` value is the build id string. It includes `total_processing_time`, `makespan`, `wait_time`, core task counts/percentages, and display-task counts/percentages; `makespan` and `wait_time` are serialized as seconds (`float`) or `None`. With `include_children=True`, it adds `tasks`, a list of raw `task.json` payloads from `task_list`. `str(metrics)` includes the owning build id.

### Component: Version metric aggregation

**Import Path:** primary tested/public forms are `from evergreen.metrics import versionmetrics` and `import evergreen.metrics.versionmetrics as under_test`; the class is also importable as `from evergreen.metrics.versionmetrics import VersionMetrics`.

#### Class: `src.evergreen.metrics.versionmetrics.VersionMetrics`

```python
class VersionMetrics:
    def __init__(self, version: Version) -> None: ...
    def calculate(self, task_filter_fn: Optional[Callable] = None) -> "VersionMetrics": ...
    def as_dict(self, include_children: bool = False) -> Dict: ...
    def __str__(self) -> str: ...
```

`Version.get_metrics(task_filter_fn=None)` returns `None` only when version status is exactly `"created"`; otherwise it returns `VersionMetrics(self).calculate(task_filter_fn)`.

Member contracts:
- `src.evergreen.metrics.versionmetrics.VersionMetrics.calculate` stores `version.get_builds()` on `build_list`, processes each build with `src.evergreen.metrics.versionmetrics.VersionMetrics._count_build`, and returns `self`.
- `src.evergreen.metrics.versionmetrics.VersionMetrics._count_build` ignores non-activated builds, builds with no tasks, and builds whose status counts show every task undispatched. Otherwise it calls `build.get_metrics(task_filter_fn)` and, when a metric object is returned, appends it to `build_metrics` and rolls up processing time, success/failure counts, timeout/system-failure counts, and timing extrema.
- `src.evergreen.metrics.versionmetrics.VersionMetrics._percent_tasks(n_tasks: int) -> float` returns `0` when `total_tasks` is zero, otherwise `n_tasks / total_tasks`.

Properties include `src.evergreen.metrics.versionmetrics.VersionMetrics.total_tasks` (`task_success_count + task_failure_count`), `src.evergreen.metrics.versionmetrics.VersionMetrics.pct_tasks_success`, `src.evergreen.metrics.versionmetrics.VersionMetrics.pct_tasks_failure`, `src.evergreen.metrics.versionmetrics.VersionMetrics.pct_tasks_timeout`, `src.evergreen.metrics.versionmetrics.VersionMetrics.pct_tasks_system_failure`, `src.evergreen.metrics.versionmetrics.VersionMetrics.create_time`, `src.evergreen.metrics.versionmetrics.VersionMetrics.start_time`, `src.evergreen.metrics.versionmetrics.VersionMetrics.end_time`, `src.evergreen.metrics.versionmetrics.VersionMetrics.makespan`, and `src.evergreen.metrics.versionmetrics.VersionMetrics.wait_time`. Version `makespan` and `wait_time` are seconds (`float`) or `None`.

`src.evergreen.metrics.versionmetrics.VersionMetrics.as_dict` returns `version`, `total_processing_time`, `task_total`, `task_success_count`, `task_pct_success`, `task_failure_count`, `task_pct_failed`, `task_timeout_count`, and `task_system_failure_count`. It intentionally does not include the timing properties. With `include_children=True`, it adds `build_metrics`, using each child metric’s `as_dict(include_children)` result. `str(metrics)` includes the owning version id.

### Component: Active-task metric exception

**Import Path:** `from evergreen.errors.exceptions import ActiveTaskMetricsException`

#### Class: `src.evergreen.errors.exceptions.ActiveTaskMetricsException`

```python
class ActiveTaskMetricsException(MetricsException):
    def __init__(self, task: Task, msg: Optional[str] = None) -> None: ...
```

This custom metrics exception is raised when metric collection encounters an active task. It stores the task object on `.task`. If no message is supplied, its message is `"Exception in metrics collection"`; active-task collection uses the exact message `"Task in progress during metrics collection"`.

### Component: Requester enum for stats filters

**Import Path:** primary `from evergreen.version import Requester`; supported re-exports include `from evergreen.api import Requester` and `from evergreen import Requester`.

#### Enum: `src.evergreen.version.Requester`

```python
class Requester(str, Enum):
    def evg_value(self) -> str: ...
    def stats_value(self) -> str: ...
```

Members and enum string values are: `PATCH_REQUEST = "patch_request"`, `GITTER_REQUEST = "gitter_request"`, `GITHUB_PULL_REQUEST = "github_pull_request"`, `MERGE_TEST = "merge_test"`, `AD_HOC = "ad_hoc"`, `TRIGGER_REQUEST = "trigger_request"`, and `UNKNOWN = "UNKNOWN"`. `src.evergreen.version.Requester.evg_value` returns `self.name.lower()`. `src.evergreen.version.Requester.stats_value` maps `PATCH_REQUEST` and `GITHUB_PULL_REQUEST` to `"patch"`, `GITTER_REQUEST` to `"mainline"`, `AD_HOC` to `"adhoc"`, `TRIGGER_REQUEST` to `"trigger"`, and `MERGE_TEST`/`UNKNOWN` to `""`.

### Component: Historical stats API and returned models

**Import Paths:** `from evergreen import TaskStats` and `from evergreen.stats import TaskStats`; `from evergreen.stats import TestStats`; `from evergreen.task_reliability import TaskReliability` (also re-exported from package root).

`EvergreenApi` exposes these reporting methods:

```python
def test_stats_by_project(self, project_id: str, after_date: datetime, before_date: datetime, group_num_days: Optional[int] = None, requesters: Optional[Requester] = None, tests: Optional[List[str]] = None, tasks: Optional[List[str]] = None, variants: Optional[List[str]] = None, distros: Optional[List[str]] = None, group_by: Optional[str] = None, sort: Optional[str] = None) -> List[TestStats]: ...
def task_stats_by_project(self, project_id: str, after_date: datetime, before_date: datetime, group_num_days: Optional[int] = None, requesters: Optional[Requester] = None, tasks: Optional[List[str]] = None, variants: Optional[List[str]] = None, distros: Optional[List[str]] = None, group_by: Optional[str] = None, sort: Optional[str] = None) -> List[TaskStats]: ...
def task_reliability_by_project(self, project_id: str, after_date: Optional[datetime] = None, before_date: Optional[datetime] = None, group_num_days: Optional[int] = None, requesters: Optional[Requester] = None, tasks: Optional[List[str]] = None, variants: Optional[List[str]] = None, distros: Optional[List[str]] = None, group_by: Optional[str] = None, sort: Optional[str] = None) -> List[TaskReliability]: ...
```

Endpoints are `/projects/{project_id}/test_stats`, `/projects/{project_id}/task_stats`, and `/projects/{project_id}/task_reliability`. Date parameters are formatted as `YYYY-MM-DD`. Optional filters are included only when not `None`. `requesters` is a single `Requester` enum value and is sent as `requesters=requesters.stats_value()`.

`src.evergreen.stats.TaskStats` is constructed as `TaskStats(json: Dict[str, Any], api: EvergreenApi)` and exposes `task_name`, `variant`, `distro`, `date` (parsed to `datetime.date`), `num_pass` from `num_success`, `num_fail` from `num_failed`, and `avg_duration_pass` from `avg_duration_success`. `TestStats` exposes `test_file`, `task_name`, `test_name`, `variant`, `distro`, parsed `date`, `num_pass`, `num_fail`, and `avg_duration_pass`. `src.evergreen.task_reliability.TaskReliability` is constructed as `TaskReliability(json: Dict[str, Any], api: EvergreenApi)` and exposes fields such as `test_file`, `task_name`, `variant`, `distro`, `num_success`, `num_failed`, `num_total`, `num_timeout`, `num_test_failed`, `num_system_failed`, `num_setup_failed`, `avg_duration_pass`, and `success_rate`; it does not provide a public `date` attribute.

### Component: Time-window iteration helper

**Import Path:** `from evergreen import util` / `import evergreen.util as under_test`; direct function form `from evergreen.util import iterate_by_time_window`.

#### Function: `src.evergreen.util.iterate_by_time_window`

```python
def iterate_by_time_window(iterator: Iterable, before: datetime, after: datetime, time_attr: str) -> Iterable: ...
```

`src.evergreen.util.iterate_by_time_window` filters an iterator assumed to be ordered newest-to-oldest. For each item it reads `getattr(item, time_attr)`: values greater than `before` are skipped, values less than `after` stop iteration, and values equal to either boundary are yielded. The effective window is inclusive: `after <= item_time <= before`.

## Infrastructure and access administration

This ability covers Evergreen infrastructure and access-administration workflows: reading host and distro state, following a host’s active task to related build/version objects, sending Slack notifications, and managing user permissions and role membership.

### Component: Distro inspection and provider settings

**Primary public import:** `from evergreen.distro import Distro`

`Distro` wraps a distro document and exposes JSON-backed fields such as `name`, `provider`, `image_id`, `arch`, `work_dir`, `pool_size`, `user`, and `disabled`.

```python
class Distro(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    @property
    def settings(self) -> Optional[Any]: ...
```

`Distro.settings` has three observable branches:
- if the payload has no `settings` key, it returns `None`;
- if `provider` is `ec2-auto` or `ec2-ondemand`, it returns an AWS settings wrapper (`src.evergreen.distro.AwsDistroSettings`);
- if `provider` is `static`, it returns a static settings wrapper (`src.evergreen.distro.StaticDistroSettings`);
- if `provider` is `docker`, it returns a docker settings wrapper; for any other provider it returns the raw `settings` dictionary unchanged.

`src.evergreen.distro.AwsDistroSettings` exposes AWS settings fields including `ami`, `bid_price`, `instance_type`, `region`, `security_group`, `security_group_ids`, `subnet_id`, and `vpc_name`. Its required member is:

```python
@property
def mount_points(self) -> List[MountPoint]: ...
```

`src.evergreen.distro.AwsDistroSettings.mount_points` returns one mount-point object per entry in the `mount_points` settings array. Each returned object exposes at least `device_name`, `size`, and `virtual_name`. If the key is absent, the property returns `[]`.

`src.evergreen.distro.StaticDistroSettings` represents static-host settings. Its required member is:

```python
@property
def hosts(self) -> List[str]: ...
```

`src.evergreen.distro.StaticDistroSettings.hosts` returns a plain list containing the `name` value from each object in the `hosts` array. If `hosts` is absent, it returns `[]`.

### Component: Host inspection and running-task navigation

**Import Path:** `from evergreen.host import Host`

```python
class Host(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    @property
    def running_task(self) -> RunningTask: ...
    @property
    def distro(self) -> HostDistro: ...
    def get_build(self) -> Build: ...
    def get_version(self) -> Version: ...
    def __str__(self) -> str: ...
```

`Host` exposes host fields such as `host_id`, `host_url`, `provisioned`, `started_by`, `host_type`, `user`, `status`, and `user_host`. Missing declared attributes return `None` through the standard Evergreen object attribute convention. `Host.running_task` constructs a `src.evergreen.host.RunningTask` from the nested `running_task` document, and `Host.distro` constructs a lightweight distro summary from the nested `distro` document. These nested properties index the payload directly, so the corresponding nested key must be present.

`Host.get_build()` delegates to `host.running_task.get_build()`, and `Host.get_version()` delegates to `host.running_task.get_version()`. `str(host)` returns exactly `"{host_id}: {distro_id} - {status}"`, using `host.host_id`, `host.distro.distro_id`, and `host.status`.

#### Running task object

**Import Path:** `from evergreen.host import RunningTask`

```python
class RunningTask(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
    def get_build(self) -> Build: ...
    def get_version(self) -> Version: ...
```

`src.evergreen.host.RunningTask` represents a host’s embedded `running_task` block. It exposes `task_id`, `name`, `version_id`, and `build_id` as JSON-backed fields, and parses `dispatch_time` to a Python `datetime`.

`src.evergreen.host.RunningTask.get_build` resolves the running task through the owning API client as `build_by_id(self.build_id)`. `src.evergreen.host.RunningTask.get_version` resolves it as `version_by_id(self.version_id)`. Both methods return the API method result and do not add validation or fallback behavior.

#### Host API methods

**Import Path:** `from evergreen.api import EvergreenApi`

```python
def all_hosts(self, status: Optional[str] = None) -> List[Host]: ...
def host_by_id(self, host_id: str) -> Host: ...
```

- `all_hosts(status=None)` performs `GET /hosts`, paginates the response, and returns `Host` objects. With no status it sends an empty params dict `{}`. When `status` is not `None`, it sends `{"status": status}`.
- `host_by_id(host_id)` performs `GET /hosts/{host_id}` and returns a single `Host` object.

### Component: Slack notifications

**Import Paths:** `from evergreen.api import EvergreenApi`; attachment models are public from `from evergreen.api_requests import SlackAttachment, SlackAttachmentField`.

```python
def send_slack_message(
    self,
    target: str,
    msg: str,
    attachments: Optional[List[SlackAttachment]] = None,
) -> None: ...
```

`send_slack_message` performs `POST /notifications/slack`. The JSON body always contains `{"target": target, "msg": msg}`. If `attachments is not None`, including an empty list, the body also contains `"attachments"`, serialized by calling `attachment.dict(exclude_none=True, exclude_unset=True)` for each attachment.

`SlackAttachment` is a pydantic-style request model with optional fields including `title`, `title_link`, `text`, `fallback`, `mrkdwn_in`, `color`, `author_name`, `author_icon`, and `fields`. `SlackAttachmentField` provides optional `title`, `value`, and `short` fields.

### Component: Permission and role models

**Import Path:** `from evergreen.resource_type_permissions import ResourceTypePermissions, PermissionableResourceType, RemovablePermission`

```python
class ResourceTypePermissions(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.resource_type_permissions.ResourceTypePermissions` represents one resource-type permission bucket. Its `resource_type` attribute is mapped from JSON key `"type"`; `permissions` is mapped from JSON key `"permissions"`. For example, `{"type": "project", "permissions": {"proj1": {"test": 1}}}` yields `resource_type == "project"` and the nested permission mapping unchanged.

`PermissionableResourceType` is a `str, Enum` with exact members `PROJECT = "project"`, `DISTRO = "distro"`, and `SUPERUSER = "superuser"`. `RemovablePermission` is a `str, Enum` with exact members `PROJECT = "project"`, `DISTRO = "distro"`, `SUPERUSER = "superuser"`, and `ALL = "all"`. API request bodies serialize these enum parameters to their string values.

**Import Path:** `from evergreen.users_for_role import UsersForRole`

```python
class UsersForRole(_BaseEvergreenObject):
    def __init__(self, json: Dict[str, Any], api: EvergreenApi) -> None: ...
```

`src.evergreen.users_for_role.UsersForRole` wraps `{"users": [...]}` and exposes the `users` list unchanged.

### Component: Permission and role API contracts

**Import Path:** `from evergreen.api import EvergreenApi`

```python
def permissions_for_user(self, user_id: str) -> List[ResourceTypePermissions]: ...
def give_permissions_to_user(
    self,
    user_id: str,
    resource_type: PermissionableResourceType,
    resources: List[str],
    permissions: Dict[str, int],
) -> None: ...
def delete_user_permissions(
    self,
    user_id: str,
    resource_type: RemovablePermission,
    resource_id: Optional[str] = None,
) -> None: ...
def all_user_permissions_for_resource(
    self,
    resource_id: str,
    resource_type: PermissionableResourceType,
) -> Dict[str, Dict[str, int]]: ...
def give_roles_to_user(self, user_id: str, roles: List[str], create_user: bool = False) -> None: ...
def get_users_for_role(self, role: str) -> UsersForRole: ...
```

- `permissions_for_user(user_id)` performs `GET /users/{user_id}/permissions` and wraps each response object as `ResourceTypePermissions`.
- `give_permissions_to_user(...)` performs `POST /users/{user_id}/permissions` with JSON `{"resource_type": resource_type.value, "resources": resources, "permissions": permissions}`.
- `delete_user_permissions(...)` performs `DELETE /users/{user_id}/permissions` with JSON `{"resource_type": resource_type.value}` and adds `"resource_id": resource_id` only when `resource_id is not None`.
- `all_user_permissions_for_resource(...)` performs `GET /users/permissions` with JSON body `{"resource_id": resource_id, "resource_type": resource_type.value}` and returns the raw nested mapping, e.g. `{"user1": {"project_tasks": 10, "project_patches": 10}}`.
- `give_roles_to_user(user_id, roles, create_user=False)` performs `POST /users/{user_id}/roles` with JSON `{"user_id": user_id, "roles": roles, "create_user": create_user}`; the `create_user` key is always present.
- `get_users_for_role(role)` performs `GET /roles/{role}/users` and returns a `UsersForRole` wrapper.

These model and API contracts use the public `evergreen...` import paths above; the `src.evergreen...` qualified names listed here identify the same repository symbols for compatibility with internal documentation references.

## Command-line access to Evergreen data

The `evg-api` command line interface is a Click application that builds an `EvergreenApi` from local Evergreen configuration and exposes read, metrics, patch, notification, and access-administration workflows from a shell.

### Component: Public module, entry point, and shared output modes

**Canonical Import Path:** `import evergreen.cli.main` (for example, access `evergreen.cli.main.cli`); `from evergreen.cli import main` is also a supported public import form. The traced internal names include `src.evergreen.cli.main.cli`, `src.evergreen.cli.main.manifest`, `src.evergreen.cli.main.delete_user_permissions`, `src.evergreen.cli.main.give_roles_to_user`, `src.evergreen.cli.main.get_users_for_role`, `src.evergreen.cli.main.all_user_permissions_for_resource`, and `src.evergreen.cli.main.task_reliability`.

The installed console script is:
```text
evg-api = "evergreen.cli.main:main"
```

#### Function: `cli`

```python
def cli(ctx: click.Context, display_format: DisplayFormat) -> None: ...
```

`cli` is the top-level Click group, not a normal data-returning function. It accepts exactly one global output-mode flag:
- `--json`: sets the display mode to JSON.
- `--yaml`: sets the display mode to YAML.
- `--human-readable`: sets the display mode to human output and is the default.

On invocation it ensures `ctx.obj` is a dictionary, creates `EvergreenApi.get_api(use_config_file=True)`, then stores `ctx.obj["api"]` and `ctx.obj["format"]` for subcommands.

#### Function: `main`

```python
def main(): ...
```

`main()` is the console-script target and invokes `cli(obj={})`.

#### Shared formatting contract

Commands that use the shared formatter emit:
- JSON mode: `json.dumps(data, indent=4)`.
- YAML mode: `yaml.safe_dump(data)`.
- Human mode: the raw Python object is passed to `click.echo`, so lists/dicts use Python-style string representation rather than JSON.

Not every command uses this formatter. The role and permission mutation/query commands documented below use plain `click.echo(...)` on strings, lists, or dicts and ignore the selected JSON/YAML mode for output formatting.

### Component: Manifest and reliability query commands

#### Function: `manifest`

**Import Path:** `import evergreen.cli.main` / `from evergreen.cli import main`; access as `evergreen.cli.main.manifest` or `main.manifest`. Internal traced name: `src.evergreen.cli.main.manifest`.

```python
def manifest(ctx: click.Context, project: str, commit: str) -> None: ...
```

**Click command name:** `manifest`

**Options:**
- `--project` required.
- `--commit` required. The help text describes this as a full 40-character commit hash, but the CLI forwards the provided string without its own length validation.

**Behavior and output:** Calls `ctx.obj["api"].manifest(project, commit)`, reads the returned manifest object's `.json`, and echoes it through the shared formatter for the selected display mode.

#### Function/command: `task_reliability`

Publicly exposed as the `task-reliability` subcommand. The symbol `src.evergreen.cli.main.task_reliability` is a registered Click command callback in the CLI module.

```python
def task_reliability(
    ctx: click.Context,
    after_date: datetime,
    before_date: datetime,
    project: str,
    distros: tuple,
    group_by: str,
    group_num_days: int,
    requesters: tuple,
    sort: Optional[str],
    tasks: tuple,
    variants: tuple,
) -> None: ...
```

**Click command name:** `task-reliability`

**Options:**
- `-a/--after-date` required, parsed as `datetime` using `%Y-%m-%d`.
- `-b/--before-date` required, parsed the same way.
- `-p/--project` required.
- `-t/--tasks` required and repeatable; repeated values are forwarded as the Click tuple, such as `("task1", "task2")`.
- `-d/--distros`, `-v/--variants`, and `-r/--requesters` are repeatable and default to empty tuples.
- `--group-by` is a `click.Choice` over `task`, `variant`, and `distro`, defaulting to `task`.
- `-g/--group-num-days` defaults to integer `28`.
- `-s/--sort` is optional.

**Grouping mapping:** `task -> "task"`, `variant -> "task_variant"`, and `distro -> "task_variant_distro"`.

**API call order:** The command calls:
```python
api.task_reliability_by_project(
    project,
    after_date,
    before_date,
    group_num_days,
    requesters,
    tasks,
    variants,
    distros,
    mapped_group_by,
    sort,
)
```
where `mapped_group_by` is the value from the grouping mapping above.

**Output:** Echoes the shared formatted value of `[item.json for item in returned_items]`.

### Component: Role and permission administration commands

These commands are Click adapters over the access-administration APIs and intentionally use plain `click.echo` rather than the shared JSON/YAML formatter.

#### Function: `delete_user_permissions`

**Import Path:** `import evergreen.cli.main` / `from evergreen.cli import main`; access as `evergreen.cli.main.delete_user_permissions` or `main.delete_user_permissions`. Internal traced name: `src.evergreen.cli.main.delete_user_permissions`.

```python
def delete_user_permissions(
    ctx: click.Context,
    user_id: str,
    resource_type: str,
    resource_id: Optional[str],
) -> None: ...
```

**Click command name:** `delete-user-permissions`

**Options:**
- `--user-id` required.
- `--resource-type` required, case-insensitive choice among `project`, `distro`, `superuser`, and `all`.
- `--resource-id` optional.

**Behavior:** Converts `resource_type` to `RemovablePermission(resource_type)` and calls `api.delete_user_permissions(user_id, converted_resource_type, resource_id)`.

**Exact success output:** After the API call, echoes one of the following strings, preserving the current spelling:
- Without `resource_id`: `Sucessfully deleted {resource_type} permissions for user {user_id}`
- With `resource_id`: `Sucessfully deleted {resource_type} permissions for user {user_id} on resource id {resource_id}`

#### Function: `give_roles_to_user`

**Import Path:** `import evergreen.cli.main` / `from evergreen.cli import main`; access as `evergreen.cli.main.give_roles_to_user` or `main.give_roles_to_user`. Internal traced name: `src.evergreen.cli.main.give_roles_to_user`.

```python
def give_roles_to_user(ctx: click.Context, user_id: str, role: tuple) -> None: ...
```

**Click command name:** `give-roles-to-user`

**Options:**
- `--user-id` required.
- `--role` required and repeatable.

**Behavior:** Converts the repeated role tuple to a list for the API call: `api.give_roles_to_user(user_id, list(role))`. The CLI does not expose `create_user`, so the API method's default is used.

**Exact success output:** `Successfully granted roles {role} to user {user_id}`. The displayed `{role}` is the original Click tuple representation, for example `('role1', 'role2')`, not the list passed to the API.

#### Function: `get_users_for_role`

**Import Path:** `import evergreen.cli.main` / `from evergreen.cli import main`; access as `evergreen.cli.main.get_users_for_role` or `main.get_users_for_role`. Internal traced name: `src.evergreen.cli.main.get_users_for_role`.

```python
def get_users_for_role(ctx: click.Context, role: str) -> None: ...
```

**Click command name:** `get-users-for-role`

**Options:** `--role` required.

**Behavior and output:** Calls `api.get_users_for_role(role)`, expects an object with a `.users` attribute, and echoes `users.users` directly. This produces the Python list/string representation rather than formatted JSON/YAML.

#### Function: `all_user_permissions_for_resource`

**Import Path:** `import evergreen.cli.main` / `from evergreen.cli import main`; access as `evergreen.cli.main.all_user_permissions_for_resource` or `main.all_user_permissions_for_resource`. Internal traced name: `src.evergreen.cli.main.all_user_permissions_for_resource`.

```python
def all_user_permissions_for_resource(
    ctx: click.Context,
    resource_id: str,
    resource_type: str,
) -> None: ...
```

**Click command name:** `all-user-permissions-for-resource`

**Options:**
- `--resource-id` required.
- `--resource-type` required, case-insensitive choice among `project`, `distro`, and `superuser`.

**Behavior and output:** Converts `resource_type` to `PermissionableResourceType(resource_type)` and calls `api.all_user_permissions_for_resource(resource_id, converted_resource_type)`. The returned username-to-permissions mapping, for example `{"test.user": {"project_tasks": 30, "project_patches": 10}}`, is echoed directly as a Python dict representation.

### Component: Other registered CLI workflows

The same `cli` group also registers these shell-facing commands; they use the same context setup and, unless noted, the shared formatter:

- `list-hosts`: calls `api.all_hosts()` and outputs `[host.json for host in hosts]`.
- `list-projects`: calls `api.all_projects()` and outputs `[project.json for project in projects]`.
- `list-patches --project PROJECT [--limit N]`: iterates `api.patches_by_project(project)`, stops after `N` items when a limit is supplied, and outputs patch JSON objects.
- `list-versions --project PROJECT [--start START] [--limit N]`: calls `api.versions_by_project(project, start=start, limit=limit)`, applies the same limit when preparing display output, and echoes version JSON objects.
- `send-slack-message --target TARGET --msg MSG`: calls `api.send_slack_message(target, msg)` and emits no success payload.
- `test-stats`: accepts required `-a/--after-date`, `-b/--before-date`, and `-p/--project`, plus optional repeatable filters, then calls `api.test_stats_by_project(project, after_date, before_date, group_num_days, requesters, tests, tasks, variants, distros, group_by, sort)` and outputs each result's `.json`.
- `task-stats`: accepts the analogous task-stat filters and calls `api.task_stats_by_project(project, after_date, before_date, group_num_days, requesters, tasks, variants, distros, group_by, sort)`.
- `version-stats -v/--version VERSION_ID [--builds]`: fetches `api.version_by_id(version_id)`. In human mode it echoes `version.get_metrics()` directly; otherwise it echoes formatted `version.get_metrics().as_dict(include_children=builds)`.
- `build-stats -b/--build BUILD_ID [--tasks]`: fetches `api.build_by_id(build_id)`. In human mode it echoes `build.get_metrics()` directly; otherwise it echoes formatted `build.get_metrics().as_dict(include_children=tasks)`.
- `user-permissions [--user-id USER]`: when no user id is supplied, uses `api._auth.username`; calls `api.permissions_for_user(user_id)` and outputs `[permission.json for permission in permissions]`.
- `patch-diff --patch-id PATCH_ID`: calls `api.get_patch_diff(patch_id)` and echoes the returned diff string directly.
- `patch-from-diff`: requires `--diff-file`, `--description`, `--param`, `--base`, `--project`, `--tasks`, and `--variants`, with optional `--author`; calls `api.patch_from_diff(diff_file, param, base, tasks, project, description, variants, author)` and echoes the returned object directly.

These command adapters rely on the API-layer models and methods documented in the earlier sections for object `.json` shape, permissions enum values, metric dictionary schemas, Slack payloads, patch-diff behavior, and reliability/statistics filtering semantics.

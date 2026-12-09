Implement the Python repository from scratch in `/workspace/agent-python-robotframework` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`robotframework-reportportal` is a Python integration package that connects Robot Framework test execution to ReportPortal. Its primary role is to act as a Robot Framework listener: during a run, it observes suite, test, keyword, and log events, converts them into ReportPortal launches and test items, and streams statuses, metadata, and attachments to a ReportPortal server through the Python ReportPortal client.

The repository is mainly used in two ways. The first is as a listener configured on a normal Robot Framework run with `--listener robotframework_reportportal.listener` plus `RP_*` variables for endpoint, project, token, launch name, and optional reporting settings. The second is through the `post_report` CLI, which reads a Robot Framework `output.xml` file and replays the recorded execution into ReportPortal without rerunning the tests.

Major workflows include:
- **Live execution reporting** through the listener, including launch, suite, test, keyword, and log lifecycle handling.
- **Configuration via Robot variables and environment flags** for connection details, launch metadata, batching, pool sizing, skipped-item behavior, analytics opt-out, and launch reuse in parallel runs.
- **Attachment-aware logging from Python keywords** through a logger API compatible with Robot's standard logger, with support for item-level and launch-level logs.
- **Post-run result replay** using Robot result visitors that traverse `output.xml`, reconstruct listener-style events, detect linked images, and repair missing timestamps before upload.

In practice, users interact with this repository as an agent package rather than a standalone application: they install it into a Robot Framework environment, configure ReportPortal variables, and let it publish execution results either live or from saved result files.

## Listener-based ReportPortal reporting

`robotframework_reportportal.listener.listener` is the Robot Framework listener entry point for live reporting: Robot calls it for suite, test, keyword, log, and shutdown events, and the listener converts those callbacks into launch/item/log operations on the ReportPortal service while maintaining the current execution hierarchy.

### Component: Public listener entry point and state

**Import Path**: `from robotframework_reportportal.listener import listener`

#### Class: `robotframework_reportportal.listener.listener`

**Signature:**
```python
class listener(object):
    ROBOT_LISTENER_API_VERSION = 2
    def __init__(self) -> None: ...
```

The class implements Robot Framework listener API v2. Construction creates an empty active-item stack and leaves the cached service/configuration unset until first use.

**State properties and invariants:**
```python
@property
def current_item(self): ...

@property
def parent_id(self): ...

@property
def variables(self): ...

@property
def service(self): ...
```

- Active suites, tests, and keywords are kept in LIFO order. `start_suite`, `start_test`, and `start_keyword` push the started model object; `end_suite`, `end_test`, and `end_keyword` pop the current object before finishing it. End callbacks do not protect against invalid ordering, so an empty stack propagates `IndexError` from `pop()`.
- `current_item` returns the top active item, or `None` when no item is active.
- `parent_id` returns `current_item.rp_item_id`, or `None` when there is no current item. Child suites, tests, keywords, and item-level logs use this value.
- `variables` lazily creates and caches one configuration object for the listener run.
- `robotframework_reportportal.listener.listener.service` lazily creates and caches one ReportPortal service, initializes it with endpoint, project, UUID/token, log batch size, pool size, and skipped-issue settings from `variables`, and returns the same initialized service on later accesses. Accessing this property may raise `RobotServiceException` from configuration validation when required variables such as endpoint, project, or UUID are missing.

### Component: Launch and suite lifecycle

#### `robotframework_reportportal.listener.listener.start_suite`

**Signature:**
```python
def start_suite(self, name: str, attributes: dict, ts=None) -> None: ...
```

Starts a ReportPortal suite item for a Robot suite and pushes it onto the active-item stack. The method requires `attributes['id']`; if the key is absent, normal dictionary `KeyError` behavior applies.

**Main-suite behavior:** when `attributes['id'] == 's1'`, the listener first starts or reuses the ReportPortal launch, then creates the top-level suite item, stores the returned item id on the suite object, and pushes that suite. In pabot mode, the top-level suite name is suffixed with `.{pabot_pool_id}` before the suite item is started.

**Nested-suite behavior:** for any other suite id, the suite parent is set from `parent_id`, then the suite item is started, its returned id is stored, and the suite is pushed.

#### Launch startup used by `start_suite`

**Signature:**
```python
def start_launch(self, attributes: dict, ts=None) -> None: ...
```

Builds launch metadata from the main suite attributes and listener variables. If no existing launch id is configured, it starts a new launch with configured launch attributes, launch documentation override, mode, timestamp, and analytics opt-out flag. If pabot is detected without an existing launch id, it raises `RobotServiceException` with the exact message stored in `PABOT_WIHOUT_LAUNCH_ID_MSG`: `Pabot library is used but RP_LAUNCH_UUID was not provided. Please, initialize listener with the RP_LAUNCH_UUID argument.` If an existing launch id is configured, no new launch is started; the underlying service client is pointed at that launch id.

#### Suite finish

**Signature:**
```python
def end_suite(self, _: str | None, attributes: dict, ts=None) -> None: ...
```

Pops the current suite, updates it with final suite attributes, and finishes the ReportPortal suite item. For the main suite (`attributes['id'] == 's1'`), the listener finishes the suite item first and then finishes the ReportPortal launch using the same final suite attributes and timestamp. For nested suites, only the suite item is finished.

### Component: Test lifecycle

#### `robotframework_reportportal.listener.listener.start_test`

**Signature:**
```python
def start_test(self, name: str, attributes: dict, ts=None) -> None: ...
```

Creates a test model from the Robot test callback, assigns generated ReportPortal attributes, starts the ReportPortal test item, stores the returned item id, and pushes the test onto the stack. If `source` is missing from `attributes`, the listener copies the dictionary and fills `source` from `current_item.source`; if there is no parent source, the fallback value remains `None`. When `source` is present, the original dictionary is used rather than copied or overwritten.

The listener-side responsibilities are parent assignment and attribute generation: `test.rp_parent_item_id` is set to `parent_id`, and configured test attributes are combined with the test’s current Robot tags before calling the service. Model/service layers then derive the exact `code_ref` and `test_case_id` values from that normalized test object.

#### `robotframework_reportportal.listener.listener.end_test`

**Signature:**
```python
def end_test(self, _: str | None, attributes: dict, ts=None) -> None: ...
```

Pops the current test, updates it with final Robot attributes, recomputes ReportPortal attributes from configured test attributes plus the final tag set, and finishes the test through `service.finish_test(test=test, ts=ts)`. No explicit `issue` argument is supplied by the listener.

If the final test is non-critical and has Robot status `'FAIL'`, the listener rewrites its status to `'SKIP'` before finishing; downstream status mapping reports that as `SKIPPED`. Critical values `True` and `'yes'` are treated as critical, while `'no'` is non-critical. This end-time recomputation means tags added during test execution are included in the finish payload, while the special `test_case_id:<value>` tag is metadata for the test case id and not forwarded as a normal attribute.

### Component: Keyword callbacks and log routing

**Keyword signatures:**
```python
def start_keyword(self, name: str, attributes: dict, ts=None) -> None: ...
def end_keyword(self, _: str | None, attributes: dict, ts=None) -> None: ...
```

`start_keyword` creates a keyword item using the current item’s type as the parent context, sets its parent id from `parent_id`, starts it through the service, stores the returned item id, and pushes it. `end_keyword` pops the current keyword, updates it with final attributes, and finishes it through the service. Keyword display-name and item-type formatting are owned by the keyword model/service layer.

**Log signatures:**
```python
def log_message(self, message: dict) -> None: ...
def log_message_with_image(self, msg: dict, image: str) -> None: ...
def report_file(self, report_path: str) -> None: ...
def close(self) -> None: ...
```

Plain Robot log dictionaries are converted to a log-message object when necessary, preserving the incoming `message` text and `level`. If the incoming message is already the package’s custom log-message object, its attachment, level, and `launch_log` flag are preserved. Unless `launch_log` is truthy, the log’s `item_id` is set from the current active item; launch-level logs leave the item id unset for service-level launch routing.

`log_message` sends the built log object through `service.log(...)`. `log_message_with_image` uses the same routing rules, reads the image file as binary data, and attaches a payload containing `name` (the basename), `data` (file bytes), and `mime` (guessed from the path, falling back to `application/octet-stream`) before sending the log. `report_file` logs the Robot HTML report as an attachment named by the report path only when report attachment is enabled in variables. `close` unconditionally calls `self.service.terminate_service()`, so it may initialize and validate the service if it has not been accessed earlier.

The required direct listener symbols are therefore owned by this class: `robotframework_reportportal.listener.listener.service`, `robotframework_reportportal.listener.listener.start_suite`, `robotframework_reportportal.listener.listener.start_test`, and `robotframework_reportportal.listener.listener.end_test` are the core live reporting hooks, with the remaining callbacks completing the Robot listener lifecycle used by live runs and replayed result traversal.

## ReportPortal session and item lifecycle

This ability is centered on `robotframework_reportportal.service.RobotService`, the adapter that initializes the ReportPortal client and translates launch, suite, test, keyword, and log model objects into ReportPortal client calls with consistent timestamp, status, and log-level normalization.

### Component: Public service class and client bootstrap

**Import Path**: `from robotframework_reportportal.service import RobotService`

#### Class: `robotframework_reportportal.service.RobotService`

```python
class RobotService:
    def __init__(self) -> None: ...
    def init_service(self, endpoint: str, project: str, uuid: str,
                     log_batch_size: int, pool_size: int,
                     skipped_issue: bool = True) -> None: ...
    def terminate_service(self) -> None: ...
```

`RobotService` owns one underlying ReportPortal client instance exposed as `self.rp`. Construction sets `agent_name` to `'robotframework-reportportal'`, resolves `agent_version`, and leaves `rp` as `None` until `init_service` succeeds.

`init_service` creates and stores `ReportPortalService(endpoint=endpoint, project=project, token=uuid, log_batch_size=log_batch_size, max_pool_size=pool_size, is_skipped_an_issue=skipped_issue)`. A second initialization attempt on the same instance raises `robotframework_reportportal.exception.RobotServiceException` with exactly `RobotFrameworkService is already initialized.`

`terminate_service` returns `None`; it calls `self.rp.terminate()` only when `self.rp is not None`, and otherwise is a no-op.

### Component: Shared lifecycle normalization

All item start methods use timestamp precedence `ts`, then a millisecond epoch string parsed from the model object's `start_time`, then the ReportPortal client helper timestamp. All finish methods use `ts`, then a millisecond epoch string parsed from `end_time`, then the helper timestamp. Timestamp parsing returns `None` for falsy or unparseable values and otherwise returns `str(int(epoch_seconds * 1000))`.

All finish methods map Robot status through `STATUS_MAPPING`: `PASS -> PASSED`, `FAIL -> FAILED`, `NOT RUN -> SKIPPED`, and `SKIP -> SKIPPED`. Unknown statuses are not defaulted; the dictionary lookup raises `KeyError`. Launch start merges the launch object's existing attribute list with ReportPortal system attributes and an `agent` attribute formatted as `<agent_name>-<agent_version>`; the result remains a list of ReportPortal attribute payloads.

### Component: Launch lifecycle

```python
RobotService.start_launch(self, launch, mode: str = None,
                          ts: str = None,
                          skip_analytics: bool = False) -> str
RobotService.finish_launch(self, launch, ts: str = None) -> None
```

`start_launch` reads `launch.attributes`, `launch.doc`, `launch.name`, and `launch.start_time`, optionally sends analytics via `send_event(self.agent_name, self.agent_version)` when `skip_analytics` is falsy, and delegates to `self.rp.start_launch(...)` with payload keys:
- `attributes`: merged launch/system attributes
- `description`: `launch.doc`
- `name`: `launch.name`
- `mode`: the supplied `mode`, including `None`
- `start_time`: normalized start timestamp

It returns the launch UUID/string returned by the ReportPortal client.

`finish_launch` reads `launch.end_time` and `launch.status`, then calls `self.rp.finish_launch(end_time=..., status=...)` with the normalized finish timestamp and mapped status. It returns `None`.

### Component: Suite, test, and keyword item lifecycle

The start methods below return the ReportPortal item UUID/string returned by `self.rp.start_test_item(...)`. They do not assign that value back to the model object; callers such as the listener store it in `rp_item_id`.

```python
RobotService.start_suite(self, suite, ts: str = None) -> str
RobotService.finish_suite(self, suite, issue=None, ts: str = None) -> None
```

`robotframework_reportportal.service.RobotService.start_suite` reads `suite.doc`, `suite.type`, `suite.name`, `suite.rp_parent_item_id`, and `suite.start_time`. It calls `self.rp.start_test_item` with `attributes=None`, `description=suite.doc`, `item_type=suite.type`, `name=suite.name`, `parent_item_id=suite.rp_parent_item_id`, and normalized `start_time`.

`finish_suite` reads `suite.end_time`, `suite.rp_item_id`, and `suite.status`, then calls `self.rp.finish_test_item(end_time=..., issue=issue, item_id=suite.rp_item_id, status=...)`.

```python
RobotService.start_test(self, test, ts: str = None) -> str
RobotService.finish_test(self, test, issue=None, ts: str = None) -> None
```

`robotframework_reportportal.service.RobotService.start_test` reads `test.attributes`, `test.code_ref`, `test.doc`, `test.name`, `test.rp_parent_item_id`, `test.start_time`, and `test.test_case_id`. It forwards `test.code_ref` and `test.test_case_id` unchanged and calls `self.rp.start_test_item` with `attributes`, `code_ref`, `description`, `item_type='STEP'`, `name`, `parent_item_id`, `start_time`, and `test_case_id`.

`finish_test` reads `test.attributes`, `test.end_time`, `test.rp_item_id`, and `test.status`, then calls `self.rp.finish_test_item(attributes=test.attributes, end_time=..., issue=issue, item_id=test.rp_item_id, status=...)`.

```python
RobotService.start_keyword(self, keyword, ts: str = None) -> str
RobotService.finish_keyword(self, keyword, issue=None, ts: str = None) -> None
```

`start_keyword` reads `keyword.doc`, `keyword.rp_parent_item_id`, `keyword.start_time`, and the callable methods `keyword.get_type()` and `keyword.get_name()`. It calls `self.rp.start_test_item` with `description=keyword.doc`, `has_stats=False`, `item_type=keyword.get_type()`, `name=keyword.get_name()`, `parent_item_id=keyword.rp_parent_item_id`, and normalized `start_time`.

`finish_keyword` reads `keyword.end_time`, `keyword.rp_item_id`, and `keyword.status`, then calls `self.rp.finish_test_item(end_time=..., issue=issue, item_id=keyword.rp_item_id, status=...)`.

### Component: Log delivery and attachments

```python
RobotService.log(self, message, ts: str = None) -> None
```

`robotframework_reportportal.service.RobotService.log` sends one log record through `self.rp.log(...)` and returns `None`. The `message` object must expose `attachment`, `item_id`, `level`, and `message` attributes. The payload is:
- `attachment`: `message.attachment`, forwarded unchanged
- `item_id`: `message.item_id`
- `level`: mapped from `message.level`
- `message`: `message.message`
- `time`: `ts` or the ReportPortal helper timestamp; no message timestamp field is parsed

Log level mapping is `INFO -> INFO`, `FAIL -> ERROR`, `TRACE -> TRACE`, `DEBUG -> DEBUG`, `HTML -> INFO`, `WARN -> WARN`, and `ERROR -> ERROR`. Unknown log levels are not defaulted and raise `KeyError` from the mapping lookup.

The listener/model layer is responsible for constructing objects with the fields above; `RobotService` forwards those fields without recomputing test metadata such as code references, test case IDs, or keyword names.

## Execution metadata and variable configuration

This ability defines the configuration lookup layer shared by live listener reporting and replay from `output.xml`: ReportPortal settings are read from Robot variables or replay fallback state, converted where needed, validated lazily for required values, and then consumed by launch creation, service initialization, and report attachment handling.

### Component: Variable lookup and typed configuration

**Import Path**: `from robotframework_reportportal.variables import get_variable, Variables, _variables`

#### Function: `get_variable`

**Signature:**
```python
def get_variable(name: str, default=None): ...
```

**Parameters:**
- `name`: variable name without `${...}` delimiters, for example `RP_ENDPOINT`.
- `default`: value returned when Robot's variable lookup has no value, or when fallback storage has no such key.

**Returns:** the Robot variable value or `default`.

**Notes (Logic & Behavior):**
- Live Robot lookup uses the exact Robot variable form `${` + `name` + `}` and passes `default=default` to Robot Framework's `BuiltIn().get_variable_value(...)`.
- Fallback to `_variables` happens only when `RobotNotRunningError` is raised. Other exceptions are not converted to fallback lookups.
- In fallback mode, lookup is `_variables.get(name, default)`, with keys stored without `${...}` delimiters.

#### Module variable: `_variables`

`_variables` is a process-local dictionary used by replay mode and result visitors as the non-Robot variable source. CLI `--variable` options populate this mapping, and replay defaulting may add `RP_LAUNCH` and `RP_LAUNCH_DOC` when they were not already provided.

#### Class: `Variables`

**Signature:**
```python
class Variables:
    def __init__(self) -> None: ...
    @property
    def endpoint(self) -> str: ...
    @property
    def launch_name(self) -> str: ...
    @property
    def pabot_pool_id(self): ...
    @property
    def pabot_used(self): ...
    @property
    def project(self) -> str: ...
    @property
    def uuid(self) -> str: ...
```

`Variables` is the runtime configuration holder. Its constructor eagerly creates public instance attributes for optional settings; required connection and launch identity values are read and validated only when their properties are accessed.

**Eager public attributes created by `__init__`:**
- `attach_report`: result of `distutils.util.strtobool(get_variable('RP_ATTACH_REPORT', default='True'))`. Runtime values are integer `1` or `0`, not necessarily `bool` instances.
- `launch_attributes`: `get_variable('RP_LAUNCH_ATTRIBUTES', default='').split()`. This is plain whitespace splitting; quoting or comma grouping is not interpreted.
- `launch_id`: raw `get_variable('RP_LAUNCH_UUID')` value.
- `launch_doc`: raw `get_variable('RP_LAUNCH_DOC')` value.
- `log_batch_size`: `int(get_variable('RP_LOG_BATCH_SIZE', default='20'))`.
- `mode`: raw `get_variable('RP_MODE')` value.
- `pool_size`: `int(get_variable('RP_MAX_POOL_SIZE', default='50'))`.
- `skip_analytics`: raw `os.getenv('AGENT_NO_ANALYTICS')` value, either a string or `None`; it is not parsed with `strtobool`.
- `skipped_issue`: result of `strtobool(get_variable('RP_SKIPPED_ISSUE', default='True'))`, again normally integer `1` or `0`.
- `test_attributes`: `get_variable('RP_TEST_ATTRIBUTES', default='').split()` using plain whitespace splitting.

Invalid eager values are not caught or normalized: malformed booleans for `RP_ATTACH_REPORT` or `RP_SKIPPED_ISSUE` propagate `ValueError` from `strtobool`, and malformed integers for `RP_LOG_BATCH_SIZE` or `RP_MAX_POOL_SIZE` propagate `ValueError` from `int`.

**Lazy required properties and errors:**
- `endpoint` reads `RP_ENDPOINT`; if the resulting value is `None`, raises `RobotServiceException` with `Missing parameter RP_ENDPOINT for robot run\nYou should pass -v RP_ENDPOINT:<endpoint_value>`.
- `launch_name` reads `RP_LAUNCH`; if the resulting value is `None`, raises `RobotServiceException` with `Missing parameter RP_LAUNCH for robot run\nYou should pass -v RP_LAUNCH:<launch_name_value>`.
- `project` reads `RP_PROJECT`; if the resulting value is `None`, raises `RobotServiceException` with `Missing parameter RP_PROJECT for robot run\nYou should pass -v RP_PROJECT:<project_name_value>`.
- `uuid` reads `RP_UUID`; if the resulting value is `None`, raises `RobotServiceException` with `Missing parameter RP_UUID for robot run\nYou should pass -v RP_UUID:<uuid_value>`.

Missing required values do not make `Variables()` fail; the exception is raised only on the corresponding property access. These lazy properties retain truthy cached values, but because their cached value is reused through truthiness, a falsy non-`None` value such as an empty string may be returned without raising and can be re-read on a later access.

**Pabot-related lazy properties:**
- `pabot_pool_id` reads `PABOTEXECUTIONPOOLID` and returns the raw value.
- `pabot_used` reads `PABOTLIBURI` and returns the raw value; listener code treats any truthy value as pabot being active.
- Both properties re-query when their cached value is falsy/empty rather than enforcing strict one-time caching.

### Component: Listener consumption of configuration

**Import Path**: `from robotframework_reportportal.listener import listener`

The listener has a `variables` property that lazily creates and reuses a `Variables` instance. Consumers may also provide a replacement object through the listener's variable slot if it exposes the same attribute/property names consumed by the listener.

**Minimum variable-object schema consumed by the listener:** `endpoint`, `project`, `uuid`, `log_batch_size`, `pool_size`, `skipped_issue`, `launch_name`, `launch_attributes`, `launch_doc`, `launch_id`, `mode`, `skip_analytics`, `pabot_used`, `pabot_pool_id`, `test_attributes`, and `attach_report`.

**Service initialization handoff:**
```python
RobotService.init_service(
    endpoint=variables.endpoint,
    project=variables.project,
    uuid=variables.uuid,
    log_batch_size=variables.log_batch_size,
    pool_size=variables.pool_size,
    skipped_issue=variables.skipped_issue,
)
```
`skipped_issue` is forwarded without type normalization, so the `strtobool` integer result or a user-supplied boolean-like replacement value is preserved.

**Launch and item metadata use:**
- Launch name comes from `launch_name`.
- Launch attributes are built from `launch_attributes` after the plain `.split()` performed by `Variables`.
- `launch_doc`, when truthy, overrides the launch description.
- New launches receive `mode` and `skip_analytics`; analytics skipping is based on normal Python truthiness of the raw environment value.
- `launch_id` enables reuse of an existing ReportPortal launch; if absent while `pabot_used` is truthy, launch start raises `RobotServiceException` with `Pabot library is used but RP_LAUNCH_UUID was not provided. Please, initialize listener with the RP_LAUNCH_UUID argument.`
- The main suite name is suffixed with `.{pabot_pool_id}` when pabot is active.
- Test item attributes combine `test_attributes` with Robot tags.
- Report file attachment is controlled by listener-level `report_file(report_path)`: the file is logged only when `attach_report` is truthy. The runtime default from this configuration class is `'True'` converted by `strtobool`, i.e. enabled unless overridden.

### Component: Replay CLI variable injection

**Import Path**: `from robotframework_reportportal.post_report import main, process`

#### Function: `process`

**Signature:**
```python
def process(infile="output.xml") -> None: ...
```

`process` reads a Robot Framework result file and replays it through the normal visitor/listener path. It relies on the same `_variables`/`get_variable` configuration mechanism as live execution when Robot is not running.

#### Function: `main`

**Signature:**
```python
def main() -> None: ...
```

`main` implements the `post_report` console entry point. Supported options include `-h`/`--help`, repeated `-v`/`--variable`, `--loglevel`, and an optional output XML path.

**CLI variable behavior:**
- Each `-v`/`--variable` value is converted to string and split with `split(':', 1)`: only the first colon separates key and value, and additional colons remain in the stored value.
- The parsed key/value pair is written to `_variables[key] = value`.
- A variable argument without `:` is not handled as a usage error by this function; the unpacking `ValueError` propagates.

**Exit behavior:**
- `-h`/`--help` prints the module help text and exits with status `0`.
- `getopt` parsing errors exit with status `1`.
- Too many positional arguments cause help text to be printed and exit status `1`.
- Normal replay completion exits with status `0`; `main()` does not return normally.

### Component: Replay-derived launch defaults

During result replay, `RobotResultsVisitor.start_result` may seed the fallback variable store with launch defaults from the parsed result tree. The precedence rule is key existence, not truthiness: `RP_LAUNCH` is set from `result.suite.name` only when `'RP_LAUNCH'` is absent from `_variables`, and `RP_LAUNCH_DOC` is set from `result.suite.doc` only when `'RP_LAUNCH_DOC'` is absent. Present-but-empty values are preserved.

## Robot item modeling and metadata extraction

`robotframework_reportportal.model` defines the lightweight Robot item objects that carry launch, suite, test, keyword, and log metadata between the listener and `RobotService`. The important contracts are the object schemas and the derived values used in ReportPortal payloads: relative source paths, test code references, criticality, test case IDs, keyword display names, and keyword item types.

### Component: Test item metadata model

**Import Path**: `from robotframework_reportportal.model import Test`

#### Class: `robotframework_reportportal.model.Test`

**Signature:**
```python
class Test:
    def __init__(self, name: Text, attributes: Dict[Text, Any]) -> None: ...
```

Represents one Robot Framework test case. Construction stores the original start-time attribute dictionary in `_attributes`, stores `_tags = attributes['tags']`, sets `name`, `doc`, `longname`, `robot_id`, `start_time`, `template`, optional `end_time`, `message`, and `status`, initializes `rp_item_id = None`, `rp_parent_item_id = None`, and sets `type = 'TEST'`. `Test.attributes` is not computed by the constructor; the listener assigns it later to the ReportPortal attribute payload.

**Constructor attribute schema:**
- Required during construction: `tags`, `doc`, `longname`, `id`, `starttime`, `template`. Missing required keys raise `KeyError` naturally.
- Optional during construction: `critical` (defaults to `'yes'`), `endtime`, `message`, `status`, `source`, `lineno`.
- `source` is required before accessing `source`, `robotframework_reportportal.model.Test.code_ref`, or `robotframework_reportportal.model.Test.test_case_id`; it may be present with value `None`. If the key is absent and those properties are accessed, normal dictionary `KeyError` behavior applies.

**Properties and methods:**

```python
@property
def critical(self) -> bool: ...
```
`robotframework_reportportal.model.Test.critical` returns `True` only when the stored critical marker is exactly `'yes'` or `True`; all other values, including `'no'`, are non-critical. The listener uses this to rewrite a failed non-critical test to Robot status `'SKIP'`, which is then reported as `SKIPPED`.

```python
@property
def tags(self) -> List[Text]: ...
```
Returns the stored tag list excluding every tag whose string starts with `test_case_id`. This filtering is broader than ID extraction: tags such as `test_case_id:123` and any other `test_case_id...` prefix are metadata-only and are not forwarded as ordinary ReportPortal attributes.

```python
@property
def source(self) -> Optional[Text]: ...
```
If `_attributes['source']` is not `None`, returns `os.path.relpath(_attributes['source'], os.getcwd())`; if it is `None`, returns `None`.

```python
@property
def code_ref(self) -> Text: ...
```
`robotframework_reportportal.model.Test.code_ref` returns `"{source}:{lineno}"` when `_attributes.get('lineno')` is not `None`; otherwise it returns `"{source}:{name}"`. Because formatting stringifies the `source` property, a present `source=None` yields values such as `"None:Test"` rather than raising or returning `None`.

```python
@property
def test_case_id(self) -> Text: ...
```
`robotframework_reportportal.model.Test.test_case_id` scans the original `_tags` in order and returns `tag.split(':')[1]` for the first tag that starts with `test_case_id:`. For example, `test_case_id:12345` yields `'12345'`. If no such tag exists, it defaults to `"{source}:{name}"`; template-generated test cases use the displayed test name in this fallback while `code_ref` may use a line-number suffix.

```python
def update(self, attributes: Dict[Text, Any]) -> "Test": ...
```
Refreshes only finish-time state: `_tags = attributes.get('tags', self._tags)`, `end_time`, `message`, and `status`, then returns `self`. It does not replace `_attributes`, so `source`, `code_ref`, start-time metadata, and any line number remain based on the original construction attributes.

### Component: Keyword metadata, naming, and type mapping

**Import Path**: `from robotframework_reportportal.model import Keyword`

#### Class: `robotframework_reportportal.model.Keyword`

**Signature:**
```python
class Keyword:
    def __init__(
        self,
        name: Text,
        attributes: Dict[Text, Any],
        parent_type: Optional[Text] = None,
    ) -> None: ...
```

`robotframework_reportportal.model.Keyword` represents a Robot Framework keyword execution. The constructor stores the raw `attributes`, sets `args`, `assign`, `doc`, `keyword_name`, `keyword_type`, `libname`, `name`, `parent_type`, `start_time`, `tags`, optional `end_time` and `status`, initializes `rp_item_id = None` and `rp_parent_item_id = None`, and sets `type = 'KEYWORD'`.

**Constructor attribute schema:** required keys are `args`, `assign`, `doc`, `kwname`, `libname`, `starttime`, `tags`, and `type`; missing keys raise `KeyError`. Optional keys are `endtime` and `status`.

**Methods:**

```python
def get_name(self) -> Text: ...
```
Builds the ReportPortal keyword display name used by `RobotService.start_keyword`:
- assignment prefix is omitted when `assign` is empty;
- when assignments exist, the prefix is `", ".join(assign) + " = "` after ReportPortal string normalization;
- the keyword name is based on the constructor `name` value, not `attributes['kwname']`;
- arguments are formatted as `", ".join(args)` inside parentheses, so empty arguments still produce `" ()"`;
- the complete shape is `"<optional assignments><keyword name> (<arguments>)"` and the returned string is truncated to 256 characters.

```python
def get_type(self) -> Text: ...
```
`robotframework_reportportal.model.Keyword.get_type` maps Robot keyword context to a ReportPortal item type:
- keyword types other than `setup` or `teardown`, case-insensitively, return `'STEP'`;
- setup/teardown under a parent whose type is `keyword`, case-insensitively, return `'STEP'`;
- setup under any other parent returns `'BEFORE_{PARENT_TYPE}'` using `parent_type.upper()`;
- teardown under any other parent returns `'AFTER_{PARENT_TYPE}'` using `parent_type.upper()`.

Examples: `SETUP` under `TEST` gives `'BEFORE_TEST'`; `TEARDOWN` under `SUITE` gives `'AFTER_SUITE'`; `TEST` under `SUITE` gives `'STEP'`. For setup/teardown keywords, `parent_type` must be present; if it is `None`, the method raises `AttributeError` from calling `.lower()` on `None`.

```python
def update(self, attributes: Dict[Text, Any]) -> "Keyword": ...
```
Updates only `end_time` and `status` from finish attributes and returns `self`.

### Component: Supporting launch, suite, and log models

The same model layer also provides supporting objects consumed by the listener/service pipeline:

- `Suite` holds suite-level metadata. Its construction requires `doc`, `longname`, `metadata`, `id`, `suites`, `tests`, and `totaltests`, initializes ReportPortal item IDs to `None`, and sets `type = 'SUITE'`. Optional fields include `source`, `starttime`, `endtime`, `message`, `statistics`, and `status`. Its `source` property returns a path relative to `os.getcwd()` when a non-`None` source is present, otherwise `None`. Its `update()` refreshes only `end_time`, `message`, `status`, and `statistics`, then returns the same object.
- `Launch` reuses the suite schema for top-level launch metadata but changes `type` to `'LAUNCH'`. The listener may replace its `attributes` with generated launch attributes and override `doc` before passing it to the service.
- `LogMessage` is a text-compatible message wrapper. A new instance stores `message=<input>`, `level='INFO'`, `attachment=None`, `item_id=None`, and `launch_log=False`; `repr(message_obj)` returns the stored message text. The custom logger and listener mutate `level`, `attachment`, `item_id`, and `launch_log` before `RobotService.log` forwards them.

### Component: Cross-module usage contract

The listener constructs `robotframework_reportportal.model.Test` and `robotframework_reportportal.model.Keyword` from Robot callback dictionaries, sets `rp_parent_item_id`, and stores the service-returned UUID in `rp_item_id`. `RobotService` forwards `Test.code_ref`, `Test.test_case_id`, `Keyword.get_name()`, and `Keyword.get_type()` directly into ReportPortal request payloads; these derived values are not recomputed elsewhere. For Robot versions that omit test `source` at test start, the listener backfills it from the current suite source so the `Test.source`-based formatting remains stable.

## Custom logging with attachments

This ability provides a Robot Framework-compatible logging facade for Python libraries: callers log through the same style as `robot.api.logger`, while the agent preserves ReportPortal attachment metadata and a marker for launch-level logs.

### Component: ReportPortal-aware logger facade

**Primary Import Path**: `from robotframework_reportportal.logger import write`
**Additional public usage form**: `from robotframework_reportportal import logger`, then call `logger.write(...)`, `logger.debug(...)`, etc.

#### Function: `robotframework_reportportal.logger.write`

```python
def write(msg, level='INFO', html=False, attachment=None, launch_log=False) -> None: ...
```

**Parameters:**
- `msg`: log message content. It is stored on the wrapped message object as `message` and passed to Robot's logger as part of that wrapped object; callers should not rely on `write()` coercing or transforming it before ReportPortal handling.
- `level`: Robot log level string, defaulting to `'INFO'`. Supported levels follow Robot conventions used by this module: `'TRACE'`, `'DEBUG'`, `'INFO'`, `'WARN'`, `'ERROR'`, and the `'HTML'` pseudo-level. The separate `html` flag is passed through unchanged and does not rewrite `level`.
- `html`: boolean passed unchanged to `robot.api.logger.write(...)`.
- `attachment`: optional ready-to-send attachment dictionary. When provided, the expected schema is `{'name': <file name>, 'data': <binary payload>, 'mime': <MIME type>}`. `write()` forwards this object unchanged; it does not open files or convert file paths.
- `launch_log`: boolean marker, default `False`. `True` means the eventual ReportPortal log should be attached to the launch rather than to the currently active suite/test/keyword item.

**Behavior and return value:**
- Constructs a `LogMessage`-compatible wrapped message from `msg`.
- Sets the wrapped message fields `level`, `attachment`, and `launch_log` to the supplied values.
- Delegates to `robot.api.logger.write(wrapped_message, level, html)`.
- Returns `None`; it does not call ReportPortal directly and does not upload attachments itself.

The wrapped message schema consumed later by the listener/service pipeline is minimal but important: `message` contains the original log content, `level` contains the Robot-level string, `attachment` contains the optional attachment dict, `launch_log` controls launch-vs-item routing, and `item_id` may later be filled by the listener for item-level logs.

### Component: Convenience logging functions

These functions are public convenience wrappers around `write()` and preserve the same attachment and launch-log semantics:

```python
def trace(msg, html=False, attachment=None, launch_log=False) -> None: ...
def debug(msg, html=False, attachment=None, launch_log=False) -> None: ...
def info(msg, html=False, also_console=False, attachment=None, launch_log=False) -> None: ...
def warn(msg, html=False, attachment=None, launch_log=False) -> None: ...
def error(msg, html=False, attachment=None, launch_log=False) -> None: ...
def console(msg, newline=True, stream='stdout') -> None: ...
```

**Level wrappers:**
- `trace(...)` calls `write(..., level='TRACE', ...)`.
- `debug(...)` calls `write(..., level='DEBUG', ...)`.
- `info(...)` calls `write(..., level='INFO', ...)`.
- `warn(...)` calls `write(..., level='WARN', ...)`.
- `error(...)` calls `write(..., level='ERROR', ...)`.

`info()` has one extra behavior: when `also_console` is truthy, it also writes the original `msg` to `console(msg)` after the INFO log call. `console(msg, newline=True, stream='stdout')` delegates to Robot's console logger with the same `newline` and `stream` arguments; `stream='stderr'` is the supported stderr selection inherited from Robot's logger API.

### Component: Downstream listener and service contract

The custom logger is intentionally transport-neutral. During Robot execution, the listener receives Robot log events and recognizes messages that are already wrapped by `robotframework_reportportal.logger.write`; plain Robot messages are wrapped into the same minimal schema. For wrapped messages, attachment metadata and the `launch_log` marker are preserved.

Routing is based on `launch_log`:
- When `launch_log` is false, the listener sets the log message `item_id` to the current active ReportPortal item id when one exists.
- When `launch_log` is true, the listener leaves `item_id` unset/`None`, so the service sends the log at launch level.

The service log operation then forwards `attachment`, `item_id`, mapped `level`, `message`, and timestamp to the ReportPortal client. Attachment file reading is handled outside `robotframework_reportportal.logger.write` by caller code or by listener/replay image-handling paths; the logger API expects an already built attachment dictionary.

Required exact symbol for this ability: `robotframework_reportportal.logger.write`.

## Post-run result replay from output.xml

The post-run replay workflow reads a saved Robot Framework `output.xml`, repairs missing timing data when possible, and feeds the parsed execution back through the same listener callbacks used by live reporting. It does not implement a separate ReportPortal upload path; launch creation, variable lookup, status mapping, and attachment handling are inherited from the listener/service/model pipeline.

### Component: Public replay entry points and CLI

**Import Path**: `from robotframework_reportportal.post_report import main, process`

The package registers the console script `post_report=robotframework_reportportal.post_report:main`.

#### Function: `process`

**Signature:**
```python
def process(infile: str = "output.xml") -> None: ...
```

**Behavior:**
- Creates a Robot result tree with `robot.api.ExecutionResult(infile)`.
- Visits it first with the timestamp-repair visitor, using a shared module-level `corrections` mapping.
- If `corrections` is non-empty after that first pass, emits exactly one warning through `logging.warning` with:
  - `"{infile} is missing some of its starttime/endtime. This might cause inconsistencies with your duration report."`
- Visits the same result tree with `RobotResultsVisitor()` to replay listener-style events.
- Returns `None` and does not clear the shared `corrections` mapping before or after processing.

#### Function: `main`

**Signature:**
```python
def main() -> None: ...
```

**CLI contract:**
- Parses `sys.argv[1:]` using `getopt` with short options `hv:` and long options `help`, `variable=`, and `loglevel=`.
- `-h` / `--help`: prints the module docstring (`__doc__`) verbatim using `print(__doc__)`, then exits with status `0`.
- `-v` / `--variable`: converts the option value to `str`, splits once with `split(":", 1)`, and writes the resulting key/value directly into `robotframework_reportportal.variables._variables`. Additional colons remain part of the stored value. This store is later read by the normal `get_variable` fallback when replay runs outside a live Robot process.
- `--loglevel`: resolves the level as `getattr(logging, current_value.upper(), None)` and calls `logging.basicConfig(level=numeric_level)` without additional validation.
- Remaining positional values are passed as `process(*values)`, so zero positionals use the default `"output.xml"` and one positional is the input file.

**Exit/output behavior:**
- A `getopt.error` exits with status `1` and does not print the help text.
- If `process(*values)` raises `TypeError` (for example, from too many positional arguments), `main()` prints `__doc__` and exits with status `1`.
- After successful processing, it exits with status `0`.
- The documented usage assumes the command is run from the directory containing the report XML; attachment paths found in log messages are resolved relative to the current working directory.

### Component: Result-tree replay visitor

**Import Path**: `from robotframework_reportportal.result_visitor import RobotResultsVisitor`

#### Class: `RobotResultsVisitor`

**Signature:**
```python
class RobotResultsVisitor(ResultVisitor):
    def __init__(self) -> None: ...  # no required constructor arguments
    def parse_message(self, msg: str) -> list: ...
```

A `RobotResultsVisitor` traverses suites, tests, keywords, and messages and forwards translated data to the module-level listener instance created when the result visitor module is imported.

**Launch defaults:**
- `start_result(result)` sets `_variables["RP_LAUNCH"] = result.suite.name` only when `RP_LAUNCH` is absent.
- It sets `_variables["RP_LAUNCH_DOC"] = result.suite.doc` only when `RP_LAUNCH_DOC` is absent.

**Callback payload rules:**
- Suite start calls `listener.start_suite(suite.name, attrs, ts)` with attrs containing exactly: `id`, `longname`, `doc`, `metadata`, `source`, `suites`, `tests`, `totaltests`, `starttime`. `totaltests` is `getattr(suite.statistics, 'all', suite.statistics).total`.
- Suite end calls `listener.end_suite(None, attrs, ts)` with exactly: `id`, `longname`, `doc`, `metadata`, `source`, `suites`, `tests`, `totaltests`, `endtime`, `elapsedtime`, `status`, `statistics`, `message`.
- Test start calls `listener.start_test(test.name, attrs, ts)` with exactly: `id`, `longname`, `doc`, `tags` as `list(test.tags)`, `critical` as `getattr(test, 'critical', 'yes')`, `source`, `template` set to `''`, and `starttime`.
- Test end calls `listener.end_test(test.name, attrs, ts)` with exactly: `id`, `longname`, `doc`, `tags` as `list(test.tags)`, `critical` as `getattr(test, 'critical', 'yes')`, `template` set to `''`, `endtime`, `elapsedtime`, `source`, `status`, `message`.
- Keyword start calls `listener.start_keyword(kw.name, attrs, ts)` with exactly: `type` as `string.capwords(kw.type)`, `kwname`, `libname`, `doc`, `args`, `assign`, `tags`, `starttime`.
- Keyword end calls `listener.end_keyword(kw.name, attrs, ts)` with exactly: `type` as `string.capwords(kw.type)`, `kwname`, `libname`, `doc`, `args`, `assign`, `tags`, `endtime`, `elapsedtime`, and `status`; the status is `'PASS'` when `kw.assign` is truthy, otherwise `kw.status`.

For suite/test/keyword timestamps, the visitor uses `corrections[node.id][0]` or `[1]` when the node id is present in the shared correction map; otherwise it uses the original `starttime` or `endtime`. The selected Robot timestamp is converted to a millisecond epoch string before being placed in attrs and passed as `ts`.

#### Method: `parse_message`

**Behavior:**
- Recognizes only quoted image source attributes matching `src="..."` or `src='...'`.
- Returns `[full_src_match, decoded_path]`, where `decoded_path` is URL-decoded.
- Raises `AttributeError` when no quoted `src` attribute is found.
- Examples: `'<img alt="" src="any.png" />'` returns `['src="any.png"', 'any.png']`; `'<img alt="" src="any%20image.png" />'` returns `['src="any%20image.png"', 'any image.png']`.

`start_message(msg)` ignores falsy `msg.message`. Otherwise it builds `{'message': msg.message, 'level': msg.level}` and attempts image handling. The parse/image branch catches only `AttributeError` and `IOError`; on success it replaces `message['message']` with the matched `src=...` fragment and calls `listener.log_message_with_image(message, decoded_path)`. The fallback `listener.log_message(message)` call is wrapped in a broad `except Exception: pass`, so failures in fallback logging are swallowed.

### Component: Supporting timestamp conversion and repair

`to_timestamp` is the supporting converter used by replay callbacks. It returns `None` only for falsy input. For non-empty input it parses the exact Robot format `%Y%m%d %H:%M:%S.%f` and returns `str(int(dt.timestamp() * 1000))`; malformed non-empty strings are not normalized and parsing exceptions propagate.

`TimeVisitor` is the supporting first-pass result visitor. It records missing timestamps in the shared `corrections` dictionary as `[starttime_correction, endtime_correction]` by Robot result node id. Nodes with missing starts are tracked while open; every currently tracked missing ancestor is updated to the oldest descendant start time seen, and to the newest descendant end time seen. The visitor mutates only the shared correction state, not the parsed Robot result objects. `RobotResultsVisitor` consumes those corrected values during the second pass.

## Result visitor event translation

This ability converts a parsed Robot Framework result tree into the same listener-style suite, test, keyword, and log callbacks used during live execution. `robotframework_reportportal.result_visitor.RobotResultsVisitor` is the replay visitor responsible for shaping event payloads, applying timestamp corrections, seeding launch defaults, and recognizing image links in log messages.

### Component: Public replay visitor

**Import Path**: `from robotframework_reportportal.result_visitor import RobotResultsVisitor`

#### Class: `robotframework_reportportal.result_visitor.RobotResultsVisitor`

**Signature:**
```python
class RobotResultsVisitor(robot.api.ResultVisitor):
    def start_result(self, result) -> None: ...
    def start_suite(self, suite) -> None: ...
    def end_suite(self, suite) -> None: ...
    def start_test(self, test) -> None: ...
    def end_test(self, test) -> None: ...
    def start_keyword(self, kw) -> None: ...
    def end_keyword(self, kw) -> None: ...
    def start_message(self, msg) -> None: ...
    def parse_message(self, msg) -> list: ...
```

The visitor uses the normal `ResultVisitor` construction path and requires no custom constructor arguments. Its callbacks forward to a shared listener object in the result visitor module, so replayed events enter the same listener/service pipeline as live Robot Framework events.

#### Timestamp rule shared by suite/test/keyword callbacks

Each start or end callback computes a `ts` value before calling the listener. If the current node id exists in the shared timestamp-correction mapping, the visitor reads index `0` for start callbacks and index `1` for end callbacks; otherwise it uses the node’s own `starttime` or `endtime`. That selected value is converted by the result visitor timestamp helper: falsy input becomes `None`; non-empty input must match Robot’s `%Y%m%d %H:%M:%S.%f` format and is converted to a millisecond Unix timestamp string. Malformed non-empty timestamp strings are not suppressed by this visitor.

#### Listener callback and payload contract

- `start_result(result)` does not call the listener. It populates replay defaults only when absent: `_variables["RP_LAUNCH"] = result.suite.name` and `_variables["RP_LAUNCH_DOC"] = result.suite.doc`.
- `start_suite(suite)` calls `listener.start_suite(suite.name, attrs, ts)`, where `attrs` contains exactly: `id=suite.id`, `longname=suite.longname`, `doc=suite.doc`, `metadata=suite.metadata`, `source=suite.source`, `suites=suite.suites`, `tests=suite.tests`, `totaltests=getattr(suite.statistics, 'all', suite.statistics).total`, and `starttime=ts`.
- `end_suite(suite)` calls `listener.end_suite(None, attrs, ts)`, where `attrs` contains exactly: `id`, `longname`, `doc`, `metadata`, `source`, `suites`, `tests`, `totaltests` as above, plus `endtime=ts`, `elapsedtime=suite.elapsedtime`, `status=suite.status`, `statistics=suite.statistics`, and `message=suite.message`.
- `start_test(test)` calls `listener.start_test(test.name, attrs, ts)`, where `attrs` contains exactly: `id=test.id`, `longname=test.longname`, `doc=test.doc`, `tags=list(test.tags)`, `critical=getattr(test, 'critical', 'yes')`, `source=test.source`, `template=''`, and `starttime=ts`.
- `end_test(test)` calls `listener.end_test(test.name, attrs, ts)`, where `attrs` contains exactly: `id`, `longname`, `doc`, `tags=list(test.tags)`, `critical=getattr(test, 'critical', 'yes')`, `template=''`, `endtime=ts`, `elapsedtime=test.elapsedtime`, `source=test.source`, `status=test.status`, and `message=test.message`.
- `start_keyword(kw)` calls `listener.start_keyword(kw.name, attrs, ts)`, where `attrs` contains exactly: `type=string.capwords(kw.type)`, `kwname=kw.kwname`, `libname=kw.libname`, `doc=kw.doc`, `args=kw.args`, `assign=kw.assign`, `tags=kw.tags`, and `starttime=ts`. Keyword tags are forwarded as `kw.tags` rather than normalized to a list.
- `end_keyword(kw)` calls `listener.end_keyword(kw.name, attrs, ts)`, where `attrs` contains exactly: the same keyword identity fields as `start_keyword`, plus `endtime=ts`, `elapsedtime=kw.elapsedtime`, and `status='PASS' if kw.assign else kw.status`.

These payloads are intended to match the listener API contracts for model construction: replayed tests always have `template=''`, replayed test tags are list-normalized, and replayed keyword types are title-cased before being handed to the listener.

### Component: Message and image translation

#### Method: `robotframework_reportportal.result_visitor.RobotResultsVisitor.parse_message`

**Signature:**
```python
def parse_message(self, msg) -> list: ...
```

**Parameters:**
- `msg`: message text to inspect.

**Returns:**
A two-element list `[matched_src_fragment, decoded_path]` for the first quoted, lowercase `src=` attribute found in the message. The first element is the complete matched fragment, including `src=` and the original quote style; the second element is the captured path URL-decoded with `urllib.parse.unquote` semantics.

Examples:
- `'<img alt="" src="any.png" />'` returns `['src="any.png"', 'any.png']`.
- `'<img alt="" src="any%20image.png" />'` returns `['src="any%20image.png"', 'any image.png']`.
- A single-quoted source such as `src='img.png'` is also valid and preserves the single-quoted fragment in the first return element.

**Raises:**
- `AttributeError` when no valid quoted `src="..."` or `src='...'` fragment exists. The method does not validate that the text is an actual `<img>` tag and does not open files.

#### `start_message(msg)` behavior

`start_message` has no return value contract. If `msg.message` is falsy, it performs no action. Otherwise it builds `{'message': msg.message, 'level': msg.level}` and attempts image handling first:

1. Call `robotframework_reportportal.result_visitor.RobotResultsVisitor.parse_message` on the message text.
2. On success, replace the outgoing `message` field with the matched `src=...` fragment and call `listener.log_message_with_image(message, decoded_path)`.
3. If that parse/upload attempt raises `AttributeError` or `IOError`, fall back to `listener.log_message(message)`.
4. Any exception raised by the fallback `listener.log_message(message)` call is swallowed; other exception types raised during the image attempt are not handled by this fallback rule.

The visitor therefore performs event translation only; attachment file reading remains the listener’s responsibility when `log_message_with_image` is invoked.

## Timestamp correction for incomplete results

Replay from `output.xml` can encounter Robot result nodes whose timing fields are incomplete. This ability performs a timestamp repair pass before listener replay, records inferred times in shared correction state, and makes the replay visitor use those recorded values when producing suite, test, and keyword callbacks.

### Component: Time repair pass

**Import Path:** `from robotframework_reportportal.time_visitor import TimeVisitor, corrections`

#### Class: `robotframework_reportportal.time_visitor.TimeVisitor`

**Signature:**
```python
class TimeVisitor(robot.api.ResultVisitor):
    def start_suite(self, suite): ...
    def end_suite(self, suite): ...
    def start_test(self, test): ...
    def end_test(self, test): ...
    def start_keyword(self, keyword): ...
    def end_keyword(self, keyword): ...
```

**Description:**
A `robot.api.ResultVisitor` used as the first pass over a parsed Robot result tree. It does not modify suite/test/keyword objects directly. Instead, it updates module-level correction state shared by all `TimeVisitor` instances: the public `corrections` dictionary plus a private module-level stack of nodes whose `starttime` was missing.

**Correction state contract:**
- `corrections` is a module-global dictionary and is not cleared automatically by `TimeVisitor` construction or by the post-report `process()` function.
- Keys are Robot result node IDs. Values are two-element lists: `[starttime_correction, endtime_correction]`.
- A `corrections` entry is created only during a start callback when that node's `starttime` is falsy. Nodes that have a `starttime` but lack only `endtime` do not get a new entry during end processing.
- Start and end slots are updated independently. Either slot may remain `None` if no descendant/current timestamp supplies a value.

**Traversal behavior:**
- `start_suite`, `start_test`, and `start_keyword` inspect the current node's `starttime`.
  - If `starttime` is missing, the node ID is pushed onto the shared missing-start stack and `corrections[node.id]` is initialized to `[None, None]`.
  - If `starttime` is present, that time is propagated to every node ID currently on the stack. For each tracked ancestor, the stored start correction becomes the smallest/oldest Robot timestamp string seen so far.
- `end_suite`, `end_test`, and `end_keyword` inspect the current node's `endtime`.
  - If `endtime` is present, that time is propagated to every node ID currently on the stack. For each tracked ancestor, the stored end correction becomes the largest/newest Robot timestamp string seen so far.
  - After end-time propagation, if the current node ID is the top entry in the shared stack, it is popped. This closes the correction window for that missing-start node.
- Because propagation is stack-based, timestamps from any descendant encountered while an ancestor is tracked can repair that ancestor, not just direct children.

#### Module state: `robotframework_reportportal.time_visitor.corrections`

**Signature:**
```python
corrections = {}
```

**Description:**
Shared timestamp correction map consumed later by replay. Callers that require isolated runs must clear this dictionary themselves before starting a new correction/replay sequence.

### Component: Replay orchestration

**Import Path:** `from robotframework_reportportal.post_report import process`

#### Function: `robotframework_reportportal.post_report.process`

**Signature:**
```python
def process(infile="output.xml"):
    ...
```

**Parameters:**
- `infile`: path to the Robot Framework output XML file. Default: exactly `"output.xml"`.

**Returns:**
- `None`.

**Behavior:**
- Parses the result once with `robot.api.ExecutionResult(infile)`.
- Calls `visit(TimeVisitor())` on that parsed result object first.
- If `corrections` is non-empty after the time pass, emits this warning via `logging.warning`:
  - `"{infile} is missing some of its starttime/endtime. This might cause inconsistencies with your duration report."`
- Calls `visit(RobotResultsVisitor())` on the same parsed result object to replay events.
- Does not clear `corrections` before or after processing; pre-existing entries can affect the warning condition and replay unless cleared by the caller.

### Component: Corrected timestamp consumption during replay

**Import Path:** `from robotframework_reportportal.result_visitor import RobotResultsVisitor, to_timestamp`

#### Function: `robotframework_reportportal.result_visitor.to_timestamp`

**Signature:**
```python
def to_timestamp(time_str):
    ...
```

**Description:**
Converts a Robot Framework timestamp string in the format `'%Y%m%d %H:%M:%S.%f'` into a millisecond Unix timestamp string.

**Returns / Raises:**
- Returns `None` when `time_str` is falsy.
- For a valid non-empty string, returns `str(int(datetime_value.timestamp() * 1000))`.
- For a malformed non-empty string, propagates `ValueError` from `datetime.strptime`; invalid values are not silently ignored.

#### Class: `robotframework_reportportal.result_visitor.RobotResultsVisitor`

**Replay timing contract:**
For suite, test, and keyword start/end callbacks, replay chooses the source time by node ID membership in `corrections`:

```text
source_time = original_node_time if node.id not in corrections else corrections[node.id][slot]
```

where `slot` is `0` for start callbacks and `1` for end callbacks. There is no per-slot fallback to the original time when a correction entry exists; if the selected corrected slot is `None`, `to_timestamp(None)` produces `None`.

The selected source time is converted through `to_timestamp(...)`, then used both as the explicit listener callback timestamp (`ts`) and as the generated attribute value under `starttime` or `endtime`. The correction-aware replay callbacks are `start_suite`/`end_suite`, `start_test`/`end_test`, and `start_keyword`/`end_keyword`.

## Parallel execution launch reuse

Parallel execution support is handled as part of the normal listener lifecycle: when a pabot worker starts the main Robot suite, the listener can attach reporting to an existing ReportPortal launch UUID, suffix the top-level suite item name with the worker pool id, and reject pabot runs that do not provide a shared launch context.

### Component: Main-suite trigger and launch decision

**Import Path:** `from robotframework_reportportal.listener import listener`

#### Class: `robotframework_reportportal.listener.listener`

The Robot Framework listener entry point owns the parallel-run behavior. It is not a separate API: it is triggered from `start_suite(...)` only for the main suite.

**Relevant signatures:**
```python
class listener(object):
    ROBOT_LISTENER_API_VERSION = 2
    def start_launch(self, attributes: Dict, ts: Optional[Any] = None) -> None: ...
    def start_suite(self, name: Text, attributes: Dict, ts: Optional[Any] = None) -> None: ...
```

**Main-suite scope:**
- The main suite is identified by `robotframework_reportportal.static.MAIN_SUITE_ID`, whose value is exactly `'s1'`.
- Only `start_suite(name, attributes, ts=None)` calls `start_launch(...)` and applies the pabot pool-id suffix when `attributes['id'] == 's1'`.
- Nested suites do not start or reuse launches and are not renamed by this feature; they are reported as normal child suite items under the current parent item.

**`start_launch(...)` behavior for launch reuse:**
- A `Launch` model is still built from `self.variables.launch_name` and the incoming suite attributes, with configured launch attributes and launch documentation applied as in a normal run.
- If `self.variables.launch_id` is falsy and `self.variables.pabot_used` is truthy, the method raises `robotframework_reportportal.exception.RobotServiceException` with `PABOT_WIHOUT_LAUNCH_ID_MSG`. This happens before any call that creates a new ReportPortal launch.
- If `self.variables.launch_id` is falsy and pabot is not detected, the listener starts a new ReportPortal launch through the normal service path.
- If `self.variables.launch_id` is set, the listener skips only the ReportPortal `start_launch` API call. Reuse is implemented by setting the already-initialized underlying client object's `launch_id` to that UUID, after accessing `self.service`.

**Service initialization invariant:**
- Reuse mode does not bypass `listener.service`. Accessing `self.service` lazily creates and initializes `RobotService` and its `rp` client before the reused `launch_id` is assigned.
- Therefore the standard service-initialization variables remain required even with `RP_LAUNCH_UUID`: `RP_ENDPOINT`, `RP_PROJECT`, `RP_UUID`, plus the normal launch name validation for `RP_LAUNCH` when `start_launch(...)` builds the launch model.
- Later suite, test, keyword, log, and main-suite finish handling continue through the normal service methods. Launch creation is skipped in reuse mode; the rest of the reporting lifecycle is not skipped.

**Top-level suite name disambiguation:**
- After the launch decision, if `self.variables.pabot_used` is truthy, the main suite item name sent to ReportPortal becomes `"<original suite name>.<pabot pool id>"`.
- The pool id comes from `PABOTEXECUTIONPOOLID` through `self.variables.pabot_pool_id`.
- No additional validation is performed on the pool id before suffixing. If pabot is detected but the pool id value is missing, the observable suffix uses that missing value representation, producing a main suite name ending in `.None`.
- The launch name itself is not suffixed; it continues to come from `RP_LAUNCH`.

### Component: Variables that enable shared-launch parallel mode

**Import Path:** `from robotframework_reportportal.variables import Variables, get_variable`

#### Class: `robotframework_reportportal.variables.Variables`

`Variables` supplies the listener with the three values that control this feature: the existing launch UUID, the pabot-detection marker, and the worker pool id.

**Relevant signature:**
```python
class Variables(object):
    def __init__(self) -> None: ...
    @property
    def pabot_pool_id(self): ...
    @property
    def pabot_used(self): ...
```

**Parallel-execution fields and properties:**
- `launch_id` is populated eagerly during `Variables.__init__` from `get_variable('RP_LAUNCH_UUID')`. It is the existing ReportPortal launch UUID to reuse.
- `pabot_used` lazily reads `get_variable(name='PABOTLIBURI')`. The listener checks this value by raw Python truthiness; no boolean parsing is applied, so any non-empty string value enables pabot behavior.
- `pabot_pool_id` lazily reads `get_variable(name='PABOTEXECUTIONPOOLID')` and is used only to suffix the main suite item name.
- The lazy pabot properties cache values in the instance once a truthy value has been read; `launch_id` is not lazy and reflects the value captured when the `Variables` instance was constructed.

#### Function: `robotframework_reportportal.variables.get_variable`

**Signature:**
```python
def get_variable(name, default=None): ...
```

`get_variable` reads Robot Framework variables using the `${NAME}` form internally. When Robot Framework is not running, it falls back to the module-level `_variables` store, allowing non-live reporting contexts to provide the same keys (`RP_LAUNCH_UUID`, `PABOTLIBURI`, `PABOTEXECUTIONPOOLID`, and the standard ReportPortal configuration variables) without a live Robot runtime.

### Component: Unsupported pabot run error

**Import Path:** `from robotframework_reportportal.static import PABOT_WIHOUT_LAUNCH_ID_MSG`

#### Constant: `robotframework_reportportal.static.PABOT_WIHOUT_LAUNCH_ID_MSG`

**Value:**
```python
'Pabot library is used but RP_LAUNCH_UUID was not provided. Please, initialize listener with the RP_LAUNCH_UUID argument.'
```

When pabot is detected through a truthy `PABOTLIBURI` value and `RP_LAUNCH_UUID` was not captured in `Variables.launch_id`, `listener.start_launch(...)` raises `RobotServiceException` with this exact message. For supported parallel reporting, provide the normal ReportPortal connection variables and `RP_LAUNCH_UUID` pointing to an existing launch; pabot-specific variables are discovered from the Robot/pabot environment.

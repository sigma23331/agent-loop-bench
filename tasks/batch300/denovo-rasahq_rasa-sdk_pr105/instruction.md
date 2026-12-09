Implement the Python repository from scratch in `/workspace/rasa-sdk` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`rasa-sdk` is the Python SDK and action server for extending a Rasa assistant with custom business logic. It is primarily a Python library for implementing actions, forms, and knowledge-base-backed behaviors, paired with a small CLI and Flask-based HTTP service that lets a running Rasa assistant call those actions over a webhook.

In practice, developers use this repository by writing subclasses of the SDK’s `Action` interface, inspecting conversation state through the `Tracker`, sending replies through the `CollectingDispatcher`, and returning structured conversation events back to Rasa. The SDK then discovers those action classes, loads them from a Python package, and executes them inside the action server process.

Major workflows in this repository include:
- **Custom action development**: define action classes, access slots and latest user input, send messages, and return events such as slot updates, follow-up actions, reminders, or conversation control signals.
- **Action server runtime**: start the server from the CLI, expose `/health`, `/webhook`, and `/actions` endpoints, and execute requested actions with version-compatibility checks and response serialization.
- **Form-based slot filling**: build multi-turn `FormAction` workflows that declare required slots, map values from entities, intents, trigger intents, or raw text, and validate or submit collected data.
- **Knowledge base querying**: implement question-answering actions on top of the provided knowledge-base abstractions, including an in-memory JSON-backed store and utilities for resolving mentions such as ordinal references or the last discussed object.

Overall, the repository serves as the integration layer between Rasa’s dialogue engine and developer-authored Python code that performs external calls, applies domain logic, and shapes the events and messages returned to the conversation.

## Custom action interface

This SDK layer defines the public objects custom action code relies on: the `Action` base class, the `Tracker` conversation-state wrapper, and `ActionExecutionRejection` for declining an action turn. `rasa_sdk.__init__` re-exports `Action`, `Tracker`, and `ActionExecutionRejection`; the package-root imports are the canonical public imports even though the defining qualified names live under `rasa_sdk.interfaces`.

### Component: Base custom action contract

**Import Path**: `from rasa_sdk import Action`

#### Class: `Action`

**Signature:**
```python
class Action(object):
    def name(self) -> Text: ...
    def run(self, dispatcher, tracker, domain) -> List[Dict[Text, Any]]: ...
    def __str__(self) -> Text: ...
```

**Role:**
Subclass `Action` to define executable custom actions. Action discovery registers concrete subclasses by their `name()` value, and execution calls `run(dispatcher, tracker, domain)`.

**Methods:**
- `name(self) -> Text`: must return the unique action name. The base implementation raises `NotImplementedError("An action must implement a name")`.
- `run(self, dispatcher, tracker, domain) -> List[Dict[Text, Any]]`: must perform the action and return a list of event dictionaries. The base implementation raises `NotImplementedError("An action must implement its run method")`.
- `__str__(self) -> Text`: returns exactly `"Action('<name>')"`, where `<name>` is the result of `self.name()`.

`dispatcher` is the response collector used by action code, `tracker` is a `Tracker` instance, and `domain` is the domain dictionary supplied by the action server.

### Component: Conversation state wrapper

**Import Path**: `from rasa_sdk import Tracker`

#### Class: `rasa_sdk.interfaces.Tracker`

**Signature:**
```python
class Tracker(object):
    @classmethod
    def from_dict(cls, state: Dict[Text, Any]) -> "Tracker": ...

    def __init__(
        self,
        sender_id: Text,
        slots: Dict[Text, Any],
        latest_message: Optional[Dict[Text, Any]],
        events: List[Dict[Text, Any]],
        paused: bool,
        followup_action: Optional[Text],
        active_form: Dict[Text, Any],
        latest_action_name: Optional[Text],
    ) -> None: ...
```

`rasa_sdk.interfaces.Tracker` is the action-facing snapshot of a conversation. The constructor creates these public instance attributes: `events`, `sender_id`, `slots`, `followup_action`, `_paused`, `latest_message`, `active_form`, and `latest_action_name`. The pause flag is stored as `_paused` and exposed via `is_paused()`.

**Construction and field defaults:**
- `Tracker.from_dict(state)` reads `sender_id`, `slots`, `latest_message`, `events`, `paused`, `followup_action`, `active_form`, and `latest_action_name` from `state`.
- Only `slots`, `latest_message`, and `active_form` default to `{}` when absent from `state`. `events`, `paused`, `followup_action`, `sender_id`, and `latest_action_name` are passed through from `state.get(...)` without replacement defaults.
- `__init__` normalizes a falsey `latest_message` to `{}`.
- Methods such as `current_state()`, `rasa_sdk.interfaces.Tracker.get_latest_input_channel`, and the restart helpers expect `events` to be list-like and to contain dict-like event payloads.

**Important methods:**
```python
def current_state(self) -> Dict[Text, Any]: ...
def current_slot_values(self) -> Dict[Text, Any]: ...
def get_slot(self, key: Text) -> Optional[Any]: ...
def get_latest_entity_values(self, entity_type: Text) -> Iterator[Any]: ...
def get_latest_input_channel(self) -> Optional[Text]: ...
def is_paused(self) -> bool: ...
def idx_after_latest_restart(self) -> int: ...
def events_after_latest_restart(self) -> List[dict]: ...
def copy(self) -> "Tracker": ...
```

**Behavior:**
- `current_state()` returns a dictionary with keys `sender_id`, `slots`, `latest_message`, `latest_event_time`, `paused`, `events`, `latest_input_channel`, `active_form`, and `latest_action_name`. Nested values are the current tracker values, not deep-copied structures. `latest_event_time` is the last event's `timestamp`, or `None` when `events` is empty.
- `current_slot_values()` returns `self.slots`.
- `get_slot(key)` returns `self.slots[key]` when present, otherwise `None`.
- `get_latest_entity_values(entity_type)` reads `self.latest_message.get("entities", [])` and yields each matching entity dict's `value` where `entity == entity_type`; a matching entity without `value` yields `None`.
- `rasa_sdk.interfaces.Tracker.get_latest_input_channel(self)` scans `self.events` from newest to oldest and returns the `input_channel` from the first event dict whose `event` field is exactly `"user"`. If no such user event exists, it returns `None`. The minimal event schema it inspects is `{"event": "user", "input_channel": <channel>}`.
- `is_paused()` returns `_paused`.
- `idx_after_latest_restart()` returns one position after the most recent event whose `event` is `"restart"`; if no restart event exists, it returns `0`.
- `events_after_latest_restart()` returns the events from that index onward as a list.
- `copy()` returns a new `Tracker` with deep-copied `slots`, `latest_message`, and `events`; it reuses `sender_id`, `_paused`, `followup_action`, `active_form`, and `latest_action_name` values directly.
- Equality between tracker instances is based on compatible type plus equal `events` and `sender_id`; inequality is the negation of equality.

### Component: Rejecting action execution

**Import Path**: `from rasa_sdk import ActionExecutionRejection`

#### Class: `rasa_sdk.interfaces.ActionExecutionRejection`

**Signature:**
```python
class ActionExecutionRejection(Exception):
    def __init__(self, action_name: Text, message: Optional[Text] = None) -> None: ...
    def __str__(self) -> Text: ...
```

`rasa_sdk.interfaces.ActionExecutionRejection` is raised by action code when the action declines to run and the caller should treat execution as rejected.

**Attributes and string behavior:**
- The instance exposes `action_name`, set to the constructor's `action_name` argument.
- The instance exposes `message`. If `message` is provided, it is stored unchanged. If omitted or falsey, the default message is exactly `"Custom action '{}' rejected execution of".format(action_name)`; preserve this exact string even though it is grammatically incomplete.
- `__str__()` returns `self.message` exactly.

Endpoint and form workflows consume this exception by reading `str(error)` and `error.action_name`. A form validation rejection uses a message containing `Failed to extract slot <slot> with action <form_name>`.

### Component: Shared runtime expectations

`Action.run(...)` receives a `Tracker` and returns plain event dictionaries, which are later validated and serialized by the execution layer. Returned event shapes are defined by the event-construction API, while `ActionExecutionRejection` is the supported exception for a custom action or form to decline execution without returning events.

## Action discovery and execution

This ability is centered on `rasa_sdk.executor.ActionExecutor`: it loads importable action code, discovers eligible user-defined `Action` subclasses, registers executable handlers, reconstructs runtime inputs from an action-call payload, and returns the action server response shape containing validated `events` and collected dispatcher `responses`.

### Component: Primary executor and registry

**Import Path**: `from rasa_sdk.executor import ActionExecutor`

#### Class: `rasa_sdk.executor.ActionExecutor`

**Signature:**
```python
class ActionExecutor(object):
    def __init__(self) -> None: ...
```

**Role:**
`ActionExecutor` owns `self.actions`, a dictionary mapping action names to callables invoked as `(dispatcher, tracker, domain)`. Registration stores callables directly; when an `Action` object is registered, the stored callable is its bound `run` method. Registering a name that already exists overwrites the previous callable for that name.

### Component: Registration APIs

#### `register_action`

**Signature:**
```python
def register_action(self, action: Any) -> None: ...
```

**Behavior:**
- Accepts either an instance of `rasa_sdk.interfaces.Action` or an `Action` subclass.
- If a class is passed and its `__module__` starts with `"rasa."`, it is treated as a built-in Rasa action, skipped, and not registered.
- Other accepted classes are instantiated with no constructor arguments before registration.
- Successful registration uses `action.name()` as the registry key and `action.run` as the callable value, through the same validation path as `register_function`.
- Invalid inputs raise `Exception` with the exact message:
  `You can only register instances or subclasses of type Action. If you want to directly register a function, use `register_function` instead.`

#### `register_function`

**Signature:**
```python
def register_function(self, name: Text, f: Callable[..., Any]) -> None: ...
```

**Behavior:**
- Registers `f` directly under `self.actions[name]`.
- The callable must expose at least 3 parameters. More than 3 parameters are accepted; fewer are rejected.
- If the callable has fewer than 3 parameters, raises `Exception` with this message, where `{count}` is the detected parameter count:
  `You can only register functions that take 3 parameters as arguments. The three parameters your function will receive are: dispatcher, tracker, domain. Your function accepts only {count} parameters.`
- Duplicate names are not rejected; the latest successful call determines the callable stored for that action name.

### Component: Package discovery

#### `rasa_sdk.executor.ActionExecutor.register_package`

**Signature:**
```python
def register_package(self, package: Any) -> None: ...
```

**Behavior:**
- Accepts a package/module name string or an already imported module object.
- If a string is supplied, it is imported as a Python module. If the resulting object has a `__path__`, all submodules and subpackages below it are imported recursively. Plain modules without `__path__` are imported but not traversed.
- If `package` is `None`, no module is imported; discovery still scans currently loaded `Action` subclasses.
- Only `ImportError` from the import step is caught and logged; other exceptions are not converted into successful registration.
- After the import step, discovery scans all currently loaded subclasses of `rasa_sdk.interfaces.Action`; it is not limited to classes physically defined under the requested package once classes are already loaded.
- A discovered class is skipped if its module starts with any of `"rasa_core."`, `"rasa."`, `"rasa_sdk."`, or `"rasa_core_sdk."`.
- A discovered class is also skipped when it declares an inner `Meta` object with `abstract = True`.
- Eligible classes are registered with `register_action`, so their duplicate-name and callable-validation behavior is the same as direct registration.
- The method returns `None`.

### Component: Action execution and response shaping

#### `run`

**Signature:**
```python
def run(self, action_call: Dict[Text, Any]) -> Optional[Dict[Text, Any]]: ...
```

**Input contract:**
- Reads `action_call.get("next_action")` to choose the registered action.
- For successful execution, `action_call` must include a `"tracker"` payload compatible with `Tracker.from_dict(...)`; the executor does not synthesize a default tracker. A missing or invalid tracker payload propagates the tracker-construction error.
- Reads `action_call.get("domain", {})`; the default domain is `{}`.

**Behavior:**
- If `next_action` is falsey or missing, logs a warning and returns `None`.
- If `next_action` names no registered callable, raises `Exception("No registered Action found for name '<action_name>'.")`.
- Creates a fresh `CollectingDispatcher` for each run.
- Reconstructs a `Tracker` using `Tracker.from_dict(action_call.get("tracker"))`.
- Invokes the stored callable as `action(dispatcher, tracker, domain)`.
- Any falsey action return value, including `None`, `[]`, `()`, `False`, `0`, or `""`, is normalized to an empty event list before validation.
- Returns exactly:
  ```python
  {"events": validated_events, "responses": dispatcher.messages}
  ```
  `events` preserve the original order of accepted returned events after invalid items are dropped. `responses` is exactly the dispatcher's message list in append order.

`ActionExecutionRejection` is not handled inside `ActionExecutor.run`; it propagates to the endpoint layer, where the webhook converts it into the documented HTTP rejection response.

### Component: Event validation

#### `rasa_sdk.executor.ActionExecutor.validate_events`

**Signature:**
```python
@staticmethod
def validate_events(events: Iterable[Any], action_name: Text) -> List[Dict[Text, Any]]: ...
```

**Behavior:**
- Returns a new list of accepted event dictionaries.
- Any `dict` with a truthy `"event"` key is accepted unchanged; there is no additional schema validation.
- A `dict` without a truthy `"event"` key is logged as invalid and dropped.
- A non-dict object is accepted only when `type(e).__module__ == "rasa.core.events"` exactly. Such a legacy event is converted by calling `e.as_dict()`, and that returned value is appended without further validation.
- All other values are logged as invalid and dropped. This includes numbers, strings, `None`, lists, floats, and dictionaries lacking `"event"`.
- Accepted items keep their original relative order.

### Component: Endpoint integration

The action server creates an `ActionExecutor`, calls `executor.register_package(action_package_name)` during application construction, calls `executor.run(action_call)` for webhook execution, and lists registered actions from `executor.actions.keys()`. The `/actions` listing reflects the registry's current dictionary key order and is not sorted by the endpoint.

## Dispatcher-based message responses

`rasa_sdk.executor.CollectingDispatcher` is the action-facing response collector. Custom `Action.run(dispatcher, tracker, domain)` implementations mutate this dispatcher to queue user-facing responses, while their return value is reserved for event dictionaries; `ActionExecutor.run(...)` exposes the accumulated messages as the webhook response field `responses`.

### Component: Response collection with `CollectingDispatcher`

**Import Path**: `from rasa_sdk.executor import CollectingDispatcher`

#### Class: `rasa_sdk.executor.CollectingDispatcher`

**Signature:**
```python
class CollectingDispatcher(object):
    def __init__(self) -> None: ...

    def utter_custom_message(self, *elements: Dict[Text, Any], **kwargs: Any) -> None: ...
    def utter_elements(self, *elements: Dict[Text, Any], **kwargs: Any) -> None: ...
    def utter_message(self, text: Text, **kwargs: Any) -> None: ...
    def utter_button_message(
        self, text: Text, buttons: List[Dict[Text, Any]], **kwargs: Any
    ) -> None: ...
    def utter_attachment(self, attachment: Text, **kwargs: Any) -> None: ...
    def utter_button_template(
        self,
        template: Text,
        buttons: List[Dict[Text, Any]],
        tracker: Tracker,
        silent_fail: bool = False,
        **kwargs: Any,
    ) -> None: ...
    def utter_template(
        self,
        template: Text,
        tracker: Tracker,
        silent_fail: bool = False,
        **kwargs: Any,
    ) -> None: ...
    def utter_custom_json(self, json_message: Dict[Text, Any], **kwargs: Any) -> None: ...
    def utter_image_url(self, image: Text, **kwargs: Any) -> None: ...
```

**Public state:**
- `messages`: a public list initialized to `[]` by `__init__`.
- Every `utter_*` method appends exactly one dictionary to `messages`, preserves call order, and returns `None`.
- The dispatcher does not copy, render, validate, coerce, or otherwise transform the accumulated list after appending. `ActionExecutor.run(...)` returns that list under `{"events": ..., "responses": dispatcher.messages}`.

**Shared message-building rules:**
- Positional arguments are stored as provided; values such as `None` or non-string objects are not rejected or coerced by the dispatcher.
- `**kwargs` are merged into the stored message at the top level, after the base fields are created. If a keyword duplicates a base key such as `text`, `buttons`, `template`, or `custom`, the keyword value replaces the base value.
- No dispatcher method performs template lookup, channel rendering, domain inspection, tracker inspection, or action-event validation.

### Component: Standard message payload methods

#### `utter_message`

```python
def utter_message(self, text: Text, **kwargs: Any) -> None: ...
```
Appends a plain message with base shape:
```python
{"text": text}
```
Additional keyword fields are added at the same dictionary level.

#### `utter_button_message`

```python
def utter_button_message(
    self, text: Text, buttons: List[Dict[Text, Any]], **kwargs: Any
) -> None: ...
```
Appends a message with text and buttons:
```python
{"text": text, "buttons": buttons}
```

#### `utter_attachment`

```python
def utter_attachment(self, attachment: Text, **kwargs: Any) -> None: ...
```
Appends an attachment message:
```python
{"text": None, "attachment": attachment}
```

#### `utter_image_url`

```python
def utter_image_url(self, image: Text, **kwargs: Any) -> None: ...
```
Appends an image message:
```python
{"image": image}
```

#### `utter_elements`

```python
def utter_elements(self, *elements: Dict[Text, Any], **kwargs: Any) -> None: ...
```
Appends a structured-elements message:
```python
{"text": None, "elements": elements}
```
The `elements` field is the varargs tuple exactly as received, not a list.

#### `utter_custom_json`

```python
def utter_custom_json(self, json_message: Dict[Text, Any], **kwargs: Any) -> None: ...
```
Appends custom channel JSON with base shape:
```python
{"custom": json_message}
```
Keyword arguments are stored alongside `custom` at the top level; they are not merged into `json_message`.

### Component: Template-name recording methods

#### `utter_template`

```python
def utter_template(
    self,
    template: Text,
    tracker: Tracker,
    silent_fail: bool = False,
    **kwargs: Any,
) -> None: ...
```
Appends a template-reference message:
```python
{"template": template}
```
`tracker` and `silent_fail` are accepted for API compatibility but do not affect the stored payload and do not trigger lookup, rendering, warning, or failure behavior.

#### `utter_button_template`

```python
def utter_button_template(
    self,
    template: Text,
    buttons: List[Dict[Text, Any]],
    tracker: Tracker,
    silent_fail: bool = False,
    **kwargs: Any,
) -> None: ...
```
Appends a template-reference message with buttons:
```python
{"template": template, "buttons": buttons}
```
As with `utter_template`, `tracker` and `silent_fail` are compatibility parameters only.

### Component: Deprecated compatibility method

#### `utter_custom_message`

```python
def utter_custom_message(self, *elements: Dict[Text, Any], **kwargs: Any) -> None: ...
```
Emits a `DeprecationWarning` and appends a structured-elements compatibility payload.

**Warning contract:**
- Category: `DeprecationWarning`
- Message text, including the final space after the period:
```text
Use of `utter_custom_message` is deprecated. Use `utter_elements` to send elements, or `utter_custom_json` to send a custom json message.
```

**Stored payload contract:**
`utter_custom_message(*elements, **kwargs)` stores one message whose `elements` field is a 1-tuple containing the original `elements` tuple:
```python
{"text": None, "elements": (elements,)}
```
For example, `utter_custom_message(a, b)` appends a message with `"elements" == ((a, b),)`, plus any top-level keyword fields.

## Action server endpoint

The action server endpoint is the Flask-based HTTP boundary between Rasa and the SDK executor: it loads an action package, exposes health/action-listing/action-execution routes, applies CORS configuration, checks version compatibility, and converts action execution rejections into HTTP responses.

### Component: Public endpoint module interfaces

**Import Paths:**
- Canonical tested module form: `import rasa_sdk.endpoint as ep` and access functions as `ep.create_argument_parser()` etc.
- Public function form: `from rasa_sdk.endpoint import endpoint_app, check_version_compatibility, create_argument_parser, run`
- CLI startup imports: `from rasa_sdk.endpoint import create_argument_parser, run`

#### Function: `rasa_sdk.endpoint.endpoint_app`

**Signature:**
```python
def endpoint_app(cors_origins=None, action_package_name=None): ...
```

**Returns:** a configured `flask.Flask` application.

**Behavior contract:**
- If `cors_origins` is falsy (`None`, `[]`, empty string, etc.), it is normalized to `[]`; otherwise the value is kept as provided.
- Creates an `ActionExecutor` and calls `executor.register_package(action_package_name)` during app setup, before routes handle requests.
- Applies global CORS using `resources={r"/*": {"origins": cors_origins}}`.
- Route-level CORS differs by route: `/health` and `/actions` use the configured `cors_origins`; `/webhook` is decorated with a bare cross-origin configuration.

**Routes:**
- `GET` / `OPTIONS` `/health`
- `POST` / `OPTIONS` `/webhook`
- `GET` / `OPTIONS` `/actions`

#### Route: `/health`

Returns JSON exactly shaped as:
```json
{"status": "ok"}
```

#### Route: `/webhook`

The endpoint expects `request.json` to be a mapping-style action-call payload. It does not perform explicit validation before calling `.get("version")`; missing, invalid, or non-mapping JSON is not translated into the custom action-rejection response.

Request handling order:
1. Read `action_call = request.json`.
2. Call `check_version_compatibility(action_call.get("version"))` before action execution and before the rejection handler.
3. Call `executor.run(action_call)`.

On success, the response is `jsonify(response)` where `response` is exactly the `ActionExecutor.run(...)` result. The endpoint does not wrap or rename the executor payload; normally that payload is:
```json
{"events": [], "responses": []}
```
with executor-produced event and response contents.

If `ActionExecutionRejection` is raised during execution, the endpoint logs `str(e)` as an error, builds this JSON body, sets HTTP status code `400`, and returns it:
```json
{"error": "<str(e)>", "action_name": "<e.action_name>"}
```
Other exceptions are not converted by this rejection path.

#### Route: `/actions`

Returns a JSON array of currently registered action names from `executor.actions.keys()`:
```json
[{"name": "<action name>"}]
```
The list follows the current dictionary key iteration order and is not explicitly sorted.

### Component: Version compatibility warning

**Import Path:** `from rasa_sdk.endpoint import check_version_compatibility`

#### Function: `rasa_sdk.endpoint.check_version_compatibility`

**Signature:**
```python
def check_version_compatibility(rasa_version): ...
```

**Behavior contract:**
- Advisory only: it logs warnings and never raises or blocks action execution.
- If `rasa_version is None`, it warns with text equivalent to:
  `You are using an old version of rasa which might not be compatible with this version of rasa_sdk (<sdk version>).\nTo ensure compatibility use the same version for both, modulo the last number, i.e. using version A.B.x the numbers A and B should be identical for both rasa and rasa_sdk.`
- Otherwise it compares `rasa_version.split(".")[:-1]` with `rasa_sdk.__version__.split(".")[:-1]`.
- If those components differ, it warns with text equivalent to:
  `Your versions of rasa and rasa_sdk might not be compatible. You are currently running rasa version <rasa_version> and rasa_sdk version <sdk version>.\nTo ensure compatibility use the same version for both, modulo the last number, i.e. using version A.B.x the numbers A and B should be identical for both rasa and rasa_sdk.`

### Component: CLI parser used to start the endpoint

**Import Path:** `from rasa_sdk.endpoint import create_argument_parser`

#### Function: `rasa_sdk.endpoint.create_argument_parser`

**Signature:**
```python
def create_argument_parser(): ...
```

**Returns:** an `argparse.ArgumentParser` whose description is exactly:
```text
starts the action endpoint
```

**Parser namespace contract:** parsing produces at least these attributes: `port`, `cors`, `actions`, and `loglevel`.

**Endpoint options:**
- `-p` / `--port`: `type=int`, default `rasa_sdk.constants.DEFAULT_SERVER_PORT` (`5055`), destination `port`.
- `--cors`: `nargs="*"`, `type=str`, destination `cors`; absent value parses as `None`, while provided values parse as a list of strings.
- `--actions`: default `None`, destination `actions`, validated as a Python module name rather than a filesystem path. Values containing `/` raise `argparse.ArgumentTypeError` with the exact message:
  `Invalid actions format. Actions file should be a python module and passed with module notation (e.g. directory.actions).`

**Logging options:**
- `-v` / `--verbose`: sets `loglevel` to `logging.INFO` and is also the default.
- `-vv` / `--debug`: sets `loglevel` to `logging.DEBUG`.
- `--quiet`: sets `loglevel` to `logging.WARNING`.

`rasa_sdk.__main__.main()` creates this parser and parses command-line arguments. `main_from_args(args)` configures logging and starts the server by calling `run(args.actions, args.port, args.cors)`.

### Component: Server process startup

**Import Path:** `from rasa_sdk.endpoint import run`

#### Function: `rasa_sdk.endpoint.run`

**Signature:**
```python
def run(action_package_name, port=DEFAULT_SERVER_PORT, cors_origins="*"): ...
```

**Behavior contract:**
- Logs `Starting action endpoint server...` before constructing the app.
- Builds the Flask app with `endpoint_app(cors_origins=cors_origins, action_package_name=action_package_name)`.
- Creates a `gevent.pywsgi.WSGIServer` bound to `("0.0.0.0", port)` with that Flask app.
- Calls `http_server.start()` first.
- Then logs `Action endpoint is up and running. on <http_server.address>`.
- Finally calls `http_server.serve_forever()` and blocks.

### Component: Rejection exception dependency

**Import Path:** `from rasa_sdk.interfaces import ActionExecutionRejection`

#### Class: `rasa_sdk.interfaces.ActionExecutionRejection`

**Signature:**
```python
class ActionExecutionRejection(Exception):
    def __init__(self, action_name, message=None): ...
    def __str__(self): ...
```

The endpoint depends on two public properties of this exception: `str(e)` provides the HTTP `error` value, and `e.action_name` provides the HTTP `action_name` value. If no custom message is supplied, the exception string is the default message `Custom action '<action_name>' rejected execution of`.

## CLI server startup

This startup path turns the SDK into a runnable action server process by building a reusable CLI parser, validating action-package input, applying logging verbosity, and forwarding parsed server options into the action-server runner.

### Component: Direct CLI parser factory

#### Function: `rasa_sdk.endpoint.create_argument_parser`

**Import Path**: primary tested/public module access is `import rasa_sdk.endpoint as ep` followed by `ep.create_argument_parser()`. The package-submodule form `from rasa_sdk import endpoint` followed by `endpoint.create_argument_parser()` is also supported, as is `from rasa_sdk.endpoint import create_argument_parser`.

**Signature:**
```python
def create_argument_parser() -> argparse.ArgumentParser: ...
```

**Returns:**
An immediately usable `argparse.ArgumentParser` with description exactly:
```text
starts the action endpoint
```
The function only constructs the parser; callers are responsible for invoking `parse_args(...)`.

**Parsed namespace contract:**
Calling `parse_args(...)` on the returned parser produces a namespace with these attributes:

| Attribute | CLI option(s) | Default when omitted | Parsed value shape |
| --- | --- | --- | --- |
| `port` | `-p`, `--port` | `5055` | `int` |
| `cors` | `--cors` | `None` | because `nargs="*"`, omitted means `None`, supplied with no values means `[]`, and supplied with values means `List[str]` |
| `actions` | `--actions` | `None` | action package string after validation |
| `loglevel` | `-v`/`--verbose`, `-vv`/`--debug`, `--quiet` | `logging.INFO` | logging level constant |

**Option behavior:**
- `--actions` accepts Python module notation such as `actions.act` and returns the string unchanged when valid.
- `--actions` rejects any value containing `/`. The validator raises `argparse.ArgumentTypeError` with the exact message:
  ```text
  Invalid actions format. Actions file should be a python module and passed with module notation (e.g. directory.actions).
  ```
  Through normal `ArgumentParser.parse_args(...)`, this invalid argument is handled using argparse’s standard parse-failure behavior.
- `--cors` is not normalized by the CLI parser. The parsed value is forwarded as produced by argparse; later endpoint setup handles falsey CORS values.
- All logging flags write to the same `loglevel` destination: `-v`/`--verbose` sets `logging.INFO`, `-vv`/`--debug` sets `logging.DEBUG`, and `--quiet` sets `logging.WARNING`. If multiple such flags are present, normal argparse ordering applies, so the last occurrence determines the final `loglevel`.

### Component: CLI process startup flow

The `python -m rasa_sdk` entrypoint consumes `rasa_sdk.endpoint.create_argument_parser`: it builds the parser, parses command-line arguments, and then starts from the parsed namespace. The startup namespace must expose `.loglevel`, `.actions`, `.port`, and `.cors` with the names and value shapes described above.

Before starting the server, CLI startup configures Python logging, lowers the `matplotlib` logger to warning level, and installs colored logging using the parsed `loglevel`. It then forwards the server fields without renaming or additional CLI-side normalization as:
```python
run(args.actions, args.port, args.cors)
```

This means a direct call to the server runner can still use its own default CORS value of `"*"`, but the CLI path normally passes `None` for CORS when `--cors` is omitted.

### Component: Server runner interaction

The CLI delegates actual HTTP serving to the endpoint server runner already used by the action-server endpoint layer. For startup compatibility, the runner constructs the endpoint app with the supplied action package and CORS value, creates a `WSGIServer` bound to `("0.0.0.0", port)`, starts that server, logs the bound address, and then blocks serving forever. The action package value comes from the parsed `actions` attribute and is the module name later used for action registration.

### Component: Containerized startup

The container entrypoint reuses the same CLI path and therefore the same parser, defaults, validation rules, logging flags, and namespace forwarding. Its `start` mode strips the leading `start` command and passes the remaining arguments to `python -m rasa_sdk`; for example, an action package supplied after `start --actions ...` is validated by `rasa_sdk.endpoint.create_argument_parser` exactly as in local CLI usage.

## Conversation event construction

Custom actions return conversation events as plain dictionaries. The `rasa_sdk.events` module supplies stateless constructor functions for those payloads; the returned dictionaries are intended to be returned from `Action.run(...)` and are accepted by `ActionExecutor.validate_events(...)` when they contain a truthy `event` key.

### Component: Core event helper constructors

These functions are public module-level constructors. They do not mutate tracker state, do not wrap event objects, and generally perform no custom validation; values are copied into fixed dictionary keys. The primary import form for the directly exercised helpers is `from rasa_sdk.events import <name>`.

#### Function: `rasa_sdk.events.SlotSet`

**Import Path**: `from rasa_sdk.events import SlotSet`

**Signature:**
```python
def SlotSet(key: Text, value: Any = None, timestamp: Any = None) -> Dict[Text, Any]: ...
```

**Returns:**
```python
{"event": "slot", "timestamp": timestamp, "name": key, "value": value}
```

`key` is serialized under `name`; `value=None` is a meaningful slot-clearing value. Form deactivation uses `SlotSet("requested_slot", None)` together with `Form(None)`.

#### Function: `rasa_sdk.events.Form`

**Import Path**: `from rasa_sdk.events import Form`

**Signature:**
```python
def Form(name: Optional[Text], timestamp: Any = None) -> Dict[Text, Any]: ...
```

**Returns:**
```python
{"event": "form", "name": name, "timestamp": timestamp}
```

`name` is the active form name. `Form(None)` represents form deactivation, and form workflow logic treats that exact payload as the signal that no further slot should be requested in the same turn.

#### Function: `rasa_sdk.events.ActionExecuted`

**Import Path**: `from rasa_sdk.events import ActionExecuted`

**Signature:**
```python
def ActionExecuted(
    action_name: Text,
    policy: Any = None,
    confidence: Any = None,
    timestamp: Any = None,
) -> Dict[Text, Any]: ...
```

**Returns:**
```python
{
    "event": "action",
    "name": action_name,
    "policy": policy,
    "confidence": confidence,
    "timestamp": timestamp,
}
```

No validation is applied to the action name, policy, or confidence fields.

#### Function: `rasa_sdk.events.UserUttered`

**Import Path**: `from rasa_sdk.events import UserUttered`

**Signature:**
```python
def UserUttered(
    text: Text,
    parse_data: Any = None,
    timestamp: Any = None,
    input_channel: Optional[Text] = None,
) -> Dict[Text, Any]: ...
```

**Returns:**
```python
{
    "event": "user",
    "timestamp": timestamp,
    "text": text,
    "parse_data": parse_data,
    "input_channel": input_channel,
}
```

`Tracker.get_latest_input_channel()` reads the latest history event whose `event` is `"user"` and returns its `input_channel` value, so the exact event type and key name are part of the cross-module contract.

### Component: Other public event constructors in `rasa_sdk.events`

The same module also exposes the following stateless dictionary constructors. They should be importable from `rasa_sdk.events` by name and should return exactly the listed payload keys.

#### Utterance events

- `BotUttered(text=None, data=None, metadata=None, timestamp=None)` returns:
  ```python
  {"event": "bot", "timestamp": timestamp, "text": text, "data": data, "metadata": metadata}
  ```
- `AgentUttered(text=None, data=None, timestamp=None)` returns:
  ```python
  {"event": "agent", "text": text, "data": data, "timestamp": timestamp}
  ```

#### Conversation-control and history events

- `Restarted(timestamp=None)` returns `{"event": "restart", "timestamp": timestamp}`.
- `UserUtteranceReverted(timestamp=None)` returns `{"event": "rewind", "timestamp": timestamp}`.
- `AllSlotsReset(timestamp=None)` returns `{"event": "reset_slots", "timestamp": timestamp}`.
- `ActionReverted(timestamp=None)` returns `{"event": "undo", "timestamp": timestamp}`.
- `StoryExported(timestamp=None)` returns `{"event": "export", "timestamp": timestamp}`.
- `FollowupAction(name, timestamp=None)` returns `{"event": "followup", "timestamp": timestamp, "name": name}`.
- `ConversationPaused(timestamp=None)` returns `{"event": "pause", "timestamp": timestamp}`.
- `ConversationResumed(timestamp=None)` returns `{"event": "resume", "timestamp": timestamp}`.

#### Reminder events

- `ReminderScheduled(action_name, trigger_date_time, name=None, kill_on_user_message=True, timestamp=None)` returns:
  ```python
  {
      "event": "reminder",
      "timestamp": timestamp,
      "action": action_name,
      "date_time": trigger_date_time.isoformat(),
      "name": name,
      "kill_on_user_msg": kill_on_user_message,
  }
  ```
  This is the notable constructor that transforms an input value: `trigger_date_time` is serialized by calling its `isoformat()` method and storing the result under `date_time`. The user-message cancellation flag is stored under the abbreviated key `kill_on_user_msg`.

- `ReminderCancelled(action_name, name=None, timestamp=None)` returns:
  ```python
  {"event": "cancel_reminder", "timestamp": timestamp, "action": action_name, "name": name}
  ```

#### Form and action-outcome events

- `FormValidation(validate, timestamp=None)` returns:
  ```python
  {"event": "form_validation", "validate": validate, "timestamp": timestamp}
  ```
- `ActionExecutionRejected(action_name, policy=None, confidence=None, timestamp=None)` returns:
  ```python
  {
      "event": "action_execution_rejected",
      "name": action_name,
      "policy": policy,
      "confidence": confidence,
      "timestamp": timestamp,
  }
  ```

### Cross-feature invariants

- Every helper in this section returns a plain `dict` with an `event` field; this is what lets action execution keep the event instead of dropping it as invalid.
- These constructors do not update a tracker directly. Tracker, form, and action-server behavior only observe the dictionaries after an action returns them.
- Form deactivation is represented by the ordered pair `[Form(None), SlotSet("requested_slot", None)]` in form workflows.
- `rasa_sdk.events.ActionExecuted`, `rasa_sdk.events.Form`, `rasa_sdk.events.SlotSet`, and `rasa_sdk.events.UserUttered` are the core directly used helpers for action history, form lifecycle, slot mutation, and user-event history respectively.

## Form-driven slot filling

`rasa_sdk.forms.FormAction` provides the SDK-side base class for multi-turn forms: a subclass declares required slots, maps user input into slot values, validates extracted values, asks for missing slots, submits once complete, and deactivates the active form.

### Component: `FormAction` subclass contract

**Import Path**: `from rasa_sdk.forms import FormAction`

Form-related code also commonly uses `from rasa_sdk import Tracker, ActionExecutionRejection` for tracker state and form rejection handling; those are top-level re-exports of the SDK interfaces used by this workflow.

#### Class: `rasa_sdk.forms.FormAction`

**Signature:**
```python
class FormAction(Action):
    def name(self) -> Text: ...
    @staticmethod
    def required_slots(tracker: Tracker) -> List[Text]: ...
    def slot_mappings(self) -> Dict[Text, Union[Dict, List[Dict]]]: ...
    def submit(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> List[Dict]: ...
    def __str__(self) -> Text: ...
```

**Required overrides:**
- `name()` must return the form action name. The base implementation raises `NotImplementedError("A form must implement a name")`.
- `required_slots(tracker)` is a `@staticmethod` and must return the required slot names in request order. The base implementation raises `NotImplementedError("A form must implement required slots that it has to fill")`.
- `submit(dispatcher, tracker, domain)` is called after all required slots are filled. The base implementation raises `NotImplementedError("A form must implement a submit method")`.

**Optional overrides and small public behavior:**
- `slot_mappings()` defaults to `{}`. For any required slot without an explicit mapping, the form falls back lazily to extracting an entity with the same name as the slot.
- A mapping for one slot may be either a mapping dict or a list of mapping dicts. Invalid entries, including non-dicts or dicts without a `type`, raise `TypeError("Provided incompatible slot mapping")` when the slot is processed.
- `str(form)` returns exactly `"FormAction('<form_name>')"`, using `self.name()`.

### Component: Slot mapping helpers

These instance methods build mapping dictionaries consumed by extraction. In all four helpers, `intent` and `not_intent` accept `None`, a scalar, or a list: `None` becomes `[]`, a scalar becomes a one-element list, and lists are preserved. Supplying both a truthy `intent` and a truthy `not_intent` raises `ValueError("Providing  both intent '{}' and not_intent '{}' is not supported".format(intent, not_intent))`. Intent matching reads `tracker.latest_message.get("intent", {}).get("name")`; a mapping matches when that intent is listed in `intent`, or when `intent` is empty and the intent is not listed in `not_intent`.

```python
def rasa_sdk.forms.FormAction.from_entity(self, entity: Text, intent: Optional[Union[Text, List[Text]]] = None, not_intent: Optional[Union[Text, List[Text]]] = None) -> Dict[Text, Any]: ...
def rasa_sdk.forms.FormAction.from_intent(self, value: Any, intent: Optional[Union[Text, List[Text]]] = None, not_intent: Optional[Union[Text, List[Text]]] = None) -> Dict[Text, Any]: ...
def rasa_sdk.forms.FormAction.from_text(self, intent: Optional[Union[Text, List[Text]]] = None, not_intent: Optional[Union[Text, List[Text]]] = None) -> Dict[Text, Any]: ...
def rasa_sdk.forms.FormAction.from_trigger_intent(self, value: Any, intent: Optional[Union[Text, List[Text]]] = None, not_intent: Optional[Union[Text, List[Text]]] = None) -> Dict[Text, Any]: ...
```

Return shapes are fixed:
- `rasa_sdk.forms.FormAction.from_entity(...)` returns `{"type": "from_entity", "entity": entity, "intent": [...], "not_intent": [...]}`. Entity extraction returns `None` for no matching entities, a scalar value for one match, and a list of values for multiple matches.
- `rasa_sdk.forms.FormAction.from_intent(...)` returns `{"type": "from_intent", "value": value, "intent": [...], "not_intent": [...]}`.
- `rasa_sdk.forms.FormAction.from_text(...)` returns `{"type": "from_text", "intent": [...], "not_intent": [...]}` and uses `tracker.latest_message.get("text")` as the value.
- `rasa_sdk.forms.FormAction.from_trigger_intent(...)` returns `{"type": "from_trigger_intent", "value": value, "intent": [...], "not_intent": [...]}` and is used for activation-time extraction, not requested-slot extraction.

### Component: Extraction and validation

```python
def rasa_sdk.forms.FormAction.extract_other_slots(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> Dict[Text, Any]: ...
def rasa_sdk.forms.FormAction.extract_requested_slot(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> Dict[Text, Any]: ...
def rasa_sdk.forms.FormAction.validate(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> List[Dict]: ...
def rasa_sdk.forms.FormAction._validate_if_required(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> List[Dict]: ...
```

- `rasa_sdk.forms.FormAction.extract_other_slots(...)` processes required slots other than the current `requested_slot`. For `from_entity`, it auto-fills only when the mapping entity name equals the slot name. For `from_trigger_intent`, it fills only while `tracker.active_form.get("name") != self.name()`. For each slot, mappings are evaluated in order and the first non-`None` value wins. It returns `{}` when nothing is extracted.
- `rasa_sdk.forms.FormAction.extract_requested_slot(...)` processes the current `requested_slot` using `from_entity`, `from_intent`, or `from_text`; `from_trigger_intent` mappings are skipped. Mappings are evaluated in order and the first non-`None` value returns `{requested_slot: value}`. Unknown mapping types raise `ValueError("Provided slot mapping type is not supported")`. No match returns `{}`.
- `rasa_sdk.forms.FormAction.validate(...)` first extracts other slots, then extracts the requested slot if `tracker.get_slot("requested_slot")` is truthy. If a requested slot exists and no slot values at all were extracted, it raises `ActionExecutionRejection(self.name(), "Failed to extract slot {slot} with action {name}")` with the slot and form name substituted.
- Validation hooks named `validate_<slot>(value, dispatcher, tracker, domain)` are applied to extracted or prefilled slot values. If no hook exists, the value is kept as `{slot: value}`. A hook should return a dict of slot updates; non-dict returns remain accepted as deprecated behavior and are wrapped as `{slot: returned_value}`. Returned dict entries are merged into the accumulated slot dict and may overwrite the original slot or set additional slots. The final result is a list of standard `SlotSet(slot, value)` event dicts for the accumulated slot updates.
- `rasa_sdk.forms.FormAction._validate_if_required(...)` returns `validate(...)` only when `tracker.latest_action_name == "action_listen"` and `tracker.active_form.get("validate", True)` is truthy; otherwise it returns `[]`.

### Component: Activation, prompting, deactivation, and full run lifecycle

```python
def rasa_sdk.forms.FormAction._activate_if_required(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> List[Dict]: ...
def request_next_slot(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> Optional[List[Dict]]: ...
def rasa_sdk.forms.FormAction.deactivate(self) -> List[Dict]: ...
def rasa_sdk.forms.FormAction.run(self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]) -> List[Dict]: ...
```

- `rasa_sdk.forms.FormAction._activate_if_required(...)` returns `[]` when `tracker.active_form.get("name") == self.name()`. Otherwise it starts with `Form(self.name())`, then validates prefilled required slots: any required slot whose current tracker value is not `None` is considered prefilled, including falsey values such as `False`, `0`, or `""`.
- `request_next_slot(...)` iterates `required_slots(tracker)` in order and picks the first slot whose tracker value is `None`. It calls `dispatcher.utter_template("utter_ask_<slot>", tracker, silent_fail=False, **tracker.slots)` and returns `[SlotSet("requested_slot", slot)]`. If all required slots are already filled, it returns `None` rather than an empty list.
- `rasa_sdk.forms.FormAction.deactivate()` returns exactly `[Form(None), SlotSet("requested_slot", None)]` in that order.
- `rasa_sdk.forms.FormAction.run(...)` performs one form turn. It collects activation events, then conditional validation events. If the collected events contain the standard `Form(None)` event, it returns immediately without requesting another slot or submitting. Otherwise it copies the tracker, applies only returned slot events (`event == "slot"`) to the copy’s slots, and decides the next step using that temporary tracker. If `request_next_slot(...)` returns events, they are appended. If it returns `None`, the form calls `submit(dispatcher, temp_tracker, domain)` and then appends `deactivate()`.

This workflow depends on the standard event dictionary shapes produced by `rasa_sdk.events`: `Form(name)` yields a form event with `event == "form"` and `name == name`, and `SlotSet(key, value)` yields a slot event with `event == "slot"`, `name == key`, and `value == value`. Those shapes are used both for early-deactivation detection and for applying validated slot values before prompting or submission.

## Knowledge base query actions

This ability provides `rasa_sdk.knowledge_base.actions.ActionQueryKnowledgeBase`, an `Action` subclass that answers knowledge-base questions by reading tracker slots, querying an injected knowledge-base object, sending dispatcher responses, and returning `SlotSet` event dictionaries to maintain follow-up conversation state.

### Component: Public query action

**Import Path**: `from rasa_sdk.knowledge_base.actions import ActionQueryKnowledgeBase`

#### Class: `rasa_sdk.knowledge_base.actions.ActionQueryKnowledgeBase`

**Signature:**
```python
class ActionQueryKnowledgeBase(Action):
    def __init__(self, knowledge_base, use_last_object_mention=True): ...
    def name(self) -> Text: ...
    def utter_objects(self, dispatcher, object_type, objects) -> None: ...
    def utter_attribute_value(
        self, dispatcher, object_name, attribute_name, attribute_value
    ) -> None: ...
    def run(self, dispatcher, tracker, domain) -> List[Dict]: ...
```

**Constructor contract:**
- `knowledge_base` is stored and must provide the interface consumed by this action: `ordinal_mention_mapping`, `get_attributes_of_object(object_type)`, `get_objects(object_type, attributes)`, `get_object(object_type, object_name)`, `get_representation_function_of_object(object_type)`, and `get_key_attribute_of_object(object_type)`.
- `use_last_object_mention` defaults to `True` and is forwarded to mention resolution when answering attribute questions.

**Action identity:**
- `name()` returns exactly `

## Knowledge base storage backends

This ability defines the storage contract consumed by knowledge-base query actions: backends expose object attributes, list/filter objects, resolve one object by identifier, and provide mention/key/representation configuration. The built-in backend, `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase`, loads a JSON object map into memory and implements that contract.

### Component: Base storage contract

**Import Path**: `from rasa_sdk.knowledge_base.storage import KnowledgeBase`

#### Class: `rasa_sdk.knowledge_base.storage.KnowledgeBase`

**Signature:**
```python
class KnowledgeBase(object):
    def __init__(self) -> None: ...
    def get_attributes_of_object(self, object_type): ...
    def get_key_attribute_of_object(self, object_type): ...
    def get_representation_function_of_object(self, object_type): ...
    def set_ordinal_mention_mapping(self, mapping): ...
    def get_objects(self, object_type, attributes, limit=5): ...
    def get_object(self, object_type, object_identifier): ...
```

`KnowledgeBase.__init__()` creates instance attributes, not shared class state:
- `ordinal_mention_mapping`: maps mention strings to callables that receive the current listed-object list and return one selected identifier. The default includes string ordinals `"1"` through `"10"`, `"LAST"`, and `"ANY"`; preserve compatibility that default `"ANY"` is present but is not a reliable selector and raises `TypeError` if invoked in this version.
- `key_attribute`: defaults each object type to key attribute `"id"`.
- `representation_function`: defaults each object type to a callable equivalent to `lambda obj: obj["name"]`; missing `"name"` should therefore propagate normal key lookup failure.

**Methods and behavior:**
- `rasa_sdk.knowledge_base.storage.KnowledgeBase.get_key_attribute_of_object(object_type)` returns the configured key-attribute string for `object_type`, defaulting to `"id"`.
- `rasa_sdk.knowledge_base.storage.KnowledgeBase.get_representation_function_of_object(object_type)` returns the configured rendering callable for `object_type`, defaulting to the object `"name"` lookup described above.
- `set_ordinal_mention_mapping(mapping)` replaces `self.ordinal_mention_mapping` with `mapping`. The mapping values should be callables compatible with the mention-resolution utilities.
- The base `get_attributes_of_object`, `get_objects`, and `get_object` methods are abstract placeholders and raise `NotImplementedError("Method is not implemented.")`.

### Component: In-memory JSON backend

**Import Path**: `from rasa_sdk.knowledge_base.storage import InMemoryKnowledgeBase`

#### Class: `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase`

**Signature:**
```python
class InMemoryKnowledgeBase(KnowledgeBase):
    def __init__(self, data_file): ...
    def load(self): ...
    def set_key_attribute_of_object(self, object_type, key_attribute): ...
    def set_representation_function_of_object(self, object_type, representation_function): ...
    def get_attributes_of_object(self, object_type): ...
    def get_objects(self, object_type, attributes, limit=5): ...
    def get_object(self, object_type, object_identifier): ...
```

`__init__(data_file)` stores `self.data_file`, initializes `self.data` as `{}`, calls `load()`, then initializes inherited `KnowledgeBase` state. `load()` reads `data_file` as JSON and stores the parsed object in `self.data`. The JSON shape is a dictionary from object type to a list of object dictionaries.

**Raises from loading:**
- Missing/unopenable file: `ValueError("File '{}' does not exist.".format(self.data_file))`.
- Invalid JSON: `ValueError("Failed to read json from '{}'. Error: {}".format(os.path.abspath(self.data_file), e))`.

**Configuration methods:**
- `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase.set_key_attribute_of_object(object_type, key_attribute)` stores the key attribute for that object type; it is then returned by `KnowledgeBase.get_key_attribute_of_object` and used by `get_object`.
- `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase.set_representation_function_of_object(object_type, representation_function)` stores the rendering callable for that object type; it is then returned by `KnowledgeBase.get_representation_function_of_object` and used by fallback object lookup.

**Query methods:**
- `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase.get_attributes_of_object(object_type)` returns `[]` if the object type is unknown or has no objects. Otherwise it returns the keys of the first object as a list.
- `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase.get_objects(object_type, attributes, limit=5)` returns `[]` for an unknown object type. `attributes` is a list of dictionaries with keys `"name"` and `"value"`; an object matches only when every `obj[attr["name"]] == attr["value"]`. Attribute names are direct object-key lookups, so absent keys raise `KeyError` rather than being ignored. Matching objects are shuffled before `limit` slicing, so order is intentionally unstable; when no filters are supplied, the stored list for that object type may be reordered in memory.
- `rasa_sdk.knowledge_base.storage.InMemoryKnowledgeBase.get_object(object_type, object_identifier)` returns one object dictionary or `None`. It first matches case-insensitively against the configured key attribute using string conversion. If no key match exists, it searches case-insensitively for `object_identifier` as a substring of the configured representation string. Zero matches or multiple matches return `None`; exactly one match returns that object.

### Component: Cross-module backend state

`ActionQueryKnowledgeBase` consumes this backend by calling `get_attributes_of_object`, `get_objects`, `get_object`, `rasa_sdk.knowledge_base.storage.KnowledgeBase.get_key_attribute_of_object`, and `rasa_sdk.knowledge_base.storage.KnowledgeBase.get_representation_function_of_object`. It also reads the backend's `ordinal_mention_mapping` attribute directly when resolving mentions, so custom backends should preserve that instance attribute or use `set_ordinal_mention_mapping(mapping)` to replace it.

## Knowledge base slot utilities

These utilities define the slot-name conventions and small helper functions used by knowledge-base actions to resolve object references, build attribute filters from tracker slots, and clear those filters after a query turn.

### Component: Slot-name constants

`rasa_sdk.knowledge_base.utils` exports the slot constants used by the knowledge-base action and storage flow. They are plain string constants and may be imported directly:

**Import Path:** `from rasa_sdk.knowledge_base.utils import SLOT_MENTION, SLOT_OBJECT_TYPE, SLOT_ATTRIBUTE, SLOT_LISTED_OBJECTS, SLOT_LAST_OBJECT, SLOT_LAST_OBJECT_TYPE`

| Constant | Exact value |
| --- | --- |
| `SLOT_MENTION` | `"mention"` |
| `SLOT_OBJECT_TYPE` | `"object_type"` |
| `SLOT_ATTRIBUTE` | `"attribute"` |
| `SLOT_LISTED_OBJECTS` | `"knowledge_base_listed_objects"` |
| `SLOT_LAST_OBJECT` | `"knowledge_base_last_object"` |
| `SLOT_LAST_OBJECT_TYPE` | `"knowledge_base_last_object_type"` |

The helper functions below only require a tracker-like object with `get_slot(name)` and, for attribute helpers, a `slots` mapping used for membership checks.

### Component: Mention and object resolution

**Import Path:** `from rasa_sdk.knowledge_base.utils import get_object_name`

#### Function: `rasa_sdk.knowledge_base.utils.get_object_name`

**Signature:**
```python
def get_object_name(tracker, ordinal_mention_mapping, use_last_object_mention=True): ...
```

**Parameters:**
- `tracker`: current conversation tracker; the function reads `mention`, `object_type`, `knowledge_base_listed_objects`, `knowledge_base_last_object`, `knowledge_base_last_object_type`, and possibly a slot whose name is the current `object_type` value.
- `ordinal_mention_mapping`: mapping from mention values to callables that select an object identifier from the listed-object list, for example mappings for ordinal mentions such as `"1"`, `"2"`, or `"LAST"`.
- `use_last_object_mention` (`bool`, default `True`): enables final fallback to the last object slot when no explicit mention or direct object slot resolves a value.

**Returns:**
- The raw resolved value, or `None`. The resolved value is not coerced to text; it may be a string, integer, or any other value stored in the relevant slot or returned by the mention-mapping callable.

**Behavior:**
1. Read `mention = tracker.get_slot("mention")` and `object_type = tracker.get_slot("object_type")`.
2. If `mention` is truthy, resolve the mention and return that result immediately:
   - If `knowledge_base_listed_objects` is truthy and `mention` is a key in `ordinal_mention_mapping`, call `ordinal_mention_mapping[mention](listed_objects)` and return its result directly.
   - No validation, bounds checking, or exception wrapping is applied around that callable; exceptions from the callable or list access propagate.
   - For other truthy mentions, return `knowledge_base_last_object` only when `object_type == knowledge_base_last_object_type`; otherwise return `None`.
   - Because this branch returns immediately, a truthy unresolved mention does not fall through to the direct object-name slot or the final `use_last_object_mention` fallback.
3. If there is no truthy mention, read the slot named by `object_type` via `tracker.get_slot(object_type)`. If that value is truthy, return it. If `object_type` is `None`, this lookup is still delegated to `tracker.get_slot(None)` with no special validation.
4. If no direct object slot resolved and `use_last_object_mention` is true, return `tracker.get_slot("knowledge_base_last_object")` unconditionally; this top-level fallback does not check `knowledge_base_last_object_type`.
5. Otherwise return `None`.

This function is the object-reference resolver used before answering attribute questions in `ActionQueryKnowledgeBase`.

### Component: Attribute filter extraction

**Import Path:** `from rasa_sdk.knowledge_base.utils import get_attribute_slots`

#### Function: `rasa_sdk.knowledge_base.utils.get_attribute_slots`

**Signature:**
```python
def get_attribute_slots(tracker, object_attributes): ...
```

**Parameters:**
- `tracker`: current conversation tracker with a `slots` mapping and `get_slot(name)` method.
- `object_attributes`: ordered iterable of candidate attribute slot names for the current object type.

**Returns:**
- A list of dictionaries in this exact shape:
```python
{"name": <attribute_name>, "value": <slot_value>}
```

**Behavior:**
- Iterates through `object_attributes` in order and preserves that order in the returned list.
- Includes an attribute only when the attribute name exists in `tracker.slots` and `tracker.get_slot(attribute_name) is not None`.
- Only `None` is excluded. Other falsey values such as `False`, `0`, or `""` are valid filter values and must be included.
- Missing slot names are ignored.
- The result is passed as the attribute-filter argument to knowledge-base object listing.

### Component: Attribute slot cleanup

**Import Path:** `from rasa_sdk.knowledge_base.utils import reset_attribute_slots`

#### Function: `rasa_sdk.knowledge_base.utils.reset_attribute_slots`

**Signature:**
```python
def reset_attribute_slots(tracker, object_attributes): ...
```

**Parameters:**
- `tracker`: current conversation tracker with a `slots` mapping and `get_slot(name)` method.
- `object_attributes`: ordered iterable of candidate attribute slot names for the current object type.

**Returns:**
- A list of `rasa_sdk.events.SlotSet` event dictionaries, one for each currently set attribute slot. Each event has the standard slot event shape with `"name"` set to the attribute name and `"value"` set to `None`, equivalent to `SlotSet(attribute_name, None)`.

**Behavior:**
- Iterates through `object_attributes` in order and preserves that order in the returned event list.
- Emits a reset event only when the attribute name exists in `tracker.slots` and `tracker.get_slot(attribute_name) is not None`.
- Only `None` is treated as already unset. Other falsey values such as `False`, `0`, or `""` still produce a reset event.
- The helper does not mutate the tracker; callers return the produced events so Rasa applies the slot resets.
- `ActionQueryKnowledgeBase` appends these cleanup events after object-list queries so old attribute filters do not affect later knowledge-base requests.

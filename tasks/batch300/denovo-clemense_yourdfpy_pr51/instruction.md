Implement the Python repository from scratch in `/workspace/yourdfpy` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`yourdfpy` is a Python library for working with URDF robot descriptions end to end. It provides an in-memory URDF object model, a loader that can read URDF XML from files or file-like objects, validation and filename-resolution hooks for real-world robot assets, and serialization back to XML. On top of parsing, it can build trimesh scene graphs for visual and collision geometry, making the same loaded model usable for inspection, visualization, and kinematic frame queries.

The repository is primarily a library, with a small command-line viewer layered on top. Most users interact with it through the `yourdfpy.URDF` Python API to load a robot, inspect links and joints, update joint configurations, query transforms between frames, validate referenced meshes, and save modified models. The bundled `yourdfpy` CLI exposes the visualization workflow directly from the shell, including visual or collision rendering, explicit joint configurations, and simple joint-limit animation.

Major workflows include:
- **URDF loading and recovery-oriented parsing** for robot files that may contain imperfect XML or awkward resource references.
- **Robot model manipulation and validation** through dataclass-based links, joints, materials, geometry, transmissions, and structured error reporting.
- **Scene and kinematics workflows** that build visual or collision scenes, update forward kinematics, and answer frame-to-frame transform queries.
- **Persistence and decomposition** by writing URDFs back to XML, checking mesh filenames, and splitting a robot into submodels along selected joint types.

## URDF data model

`yourdfpy` represents URDF content as a permissive dataclass object graph. Parsing, validation, serialization, scene construction, and kinematics all share these same in-memory objects; constructors do not enforce URDF validity, and missing or inconsistent required URDF attributes are handled later by validation.

### Component: Core robot structure

#### Class: `Robot`

**Import Path**: primary tested form is `from yourdfpy import urdf` then `urdf.Robot(...)`; package-level re-export `from yourdfpy import Robot` is also supported. Compatibility identifier: `src.yourdfpy.urdf.Robot`.

**Signature:**
```python
@dataclass(eq=False)
class Robot:
    name: str
    links: List[Link] = field(default_factory=list)
    joints: List[Joint] = field(default_factory=list)
    materials: List[Material] = field(default_factory=list)
    transmission: List[str] = field(default_factory=list)
    gazebo: List[str] = field(default_factory=list)
```

**Fields and behavior:**
- `name` is the URDF robot name. It is semantically required by URDF validation, but the dataclass constructor itself should not perform validation.
- `links`, `joints`, `materials`, `transmission`, and `gazebo` must each receive a fresh list per instance via `default_factory=list`.
- `transmission` is intentionally a `List[str]` field on `Robot`, even though a separate `Transmission` dataclass exists for transmission element data.
- Equality is custom and order-insensitive for every list field. It is based on mutual membership checks in both directions, delegating element comparison to each nested object. This ignores list ordering and does not implement special duplicate-counting semantics. Comparing with a non-`Robot` returns `NotImplemented`.

#### Class: `Link`

**Import Path**: primary tested form is `from yourdfpy import urdf` then `urdf.Link(...)`; package-level re-export `from yourdfpy import Link` is also supported. Compatibility identifier: `src.yourdfpy.urdf.Link`.

**Signature:**
```python
@dataclass(eq=False)
class Link:
    name: str
    inertial: Optional[Inertial] = None
    visuals: List[Visual] = field(default_factory=list)
    collisions: List[Collision] = field(default_factory=list)
```

**Fields and behavior:**
- `name` is the URDF link name. It is semantically required by validation, but direct construction is permissive.
- `inertial` is optional and defaults to `None`.
- `visuals` and `collisions` default to fresh empty lists.
- Equality requires matching `name` and `inertial`, then mutual membership equality for `visuals` and `collisions`. Ordering is ignored, nested equality is used, duplicate multiplicity is not specially counted, and comparison with a non-`Link` returns `NotImplemented`.

### Component: Nested dataclass schema

The package-level namespace re-exports the main nested model classes used inside `Robot` and `Link`: `Joint`, `Visual`, `Collision`, `Geometry`, `Material`, `Color`, `Texture`, `Box`, `Cylinder`, `Sphere`, `Mesh`, `Inertial`, `Dynamics`, `Limit`, `Calibration`, `Mimic`, `SafetyController`, `Transmission`, `TransmissionJoint`, and `Actuator`. They are also available under the `urdf` submodule when using `from yourdfpy import urdf`.

**Geometry and appearance:**
- `Geometry` has four nullable slots: `box`, `cylinder`, `sphere`, and `mesh`, all defaulting to `None`. A valid URDF geometry normally uses exactly one slot, but the dataclass does not enforce that.
- `Sphere` stores `radius`; `Cylinder` stores `radius` and `length`; `Box` stores `size`.
- `Mesh` stores `filename` and optional `scale`; `scale` may be `None`, a scalar, or a NumPy vector.
- `Color` stores `rgba`; `Texture` stores `filename`; `Material` stores optional `name`, `color`, and `texture`.
- `Visual` stores optional `name`, `origin`, `geometry`, and `material`.
- `Collision` has constructor field `name: str`, but normal parsed models may set it to `None` when the XML has no collision name; `origin` defaults to `None`, and `geometry` defaults to `None`.

**Inertial and joint metadata:**
- `Inertial` stores optional `origin`, `mass`, and `inertia`.
- `Joint` stores `name`, optional/defaultable `type`, `parent`, `child`, `origin`, `axis`, `dynamics`, `limit`, `mimic`, `calibration`, and `safety_controller`.
- `Dynamics` stores optional `damping` and `friction`; `Limit` stores optional `effort`, `velocity`, `lower`, and `upper`.
- `Calibration`, `Mimic`, and `SafetyController` model their matching URDF subelements. Parsed `Mimic` values default missing `multiplier` to `1.0` and missing `offset` to `0.0`.

**Transmission-related elements:**
- `TransmissionJoint` stores `name` plus a fresh list of `hardware_interfaces`.
- `Actuator` stores `name`, optional `mechanical_reduction`, and a fresh list of `hardware_interfaces`.
- `Transmission` stores `name`, optional `type`, and fresh lists of `joints` and `actuators`.

### Component: Shared data-shape and equality contracts

Array-backed fields should use NumPy arrays where present: `Box.size` is a numeric vector, `Color.rgba` is a four-value vector, `Joint.axis` is a numeric vector, vector-form `Mesh.scale` is a numeric vector, `Visual.origin`, `Collision.origin`, `Inertial.origin`, and `Joint.origin` are 4×4 homogeneous transform matrices, and `Inertial.inertia` is a 3×3 matrix.

Nested equality affects top-level `Robot` and `Link` equality:
- NumPy-aware equality is required for `Box`, `Mesh`, `Color`, `Visual`, `Collision`, `Inertial`, and `Joint` so arrays compare by shape and element values rather than by object identity or ambiguous array truth values. `Mesh` also compares filenames and supports scalar-scale equality.
- `TransmissionJoint`, `Actuator`, and `Transmission` use order-insensitive mutual membership checks for their list fields, matching the top-level equality style.
- `Sphere`, `Cylinder`, `Geometry`, `Texture`, `Material`, `Calibration`, `Mimic`, `SafetyController`, `Dynamics`, and `Limit` can use normal dataclass equality because their stored fields do not require custom list or NumPy-array handling in this model.

### Component: Construction and validation boundary

Direct dataclass construction is part of the public model API: callers may create a minimal `Robot(name="...")`, append `Link` objects later, and wrap the result in `URDF`. Constructors should be lightweight containers and should not reject `None` optional fields, empty lists, missing geometry, missing joint limits, or absent semantic attributes. Structural URDF rules are checked by the separate validation workflow, not by these dataclass initializers.

## Robust URDF loading

Robust loading turns a URDF XML source into the shared dataclass robot model used by validation, scene construction, and kinematics. The public entry point is `URDF`: it accepts already-constructed `Robot` objects or parses URDF XML from paths and file-like objects, then initializes maps, configuration state, and optional `trimesh` scenes immediately.

### Component: Public entry points and `URDF` initialization

**Import Path**: primary/tested form `from yourdfpy import urdf` then `urdf.URDF`; also supported: `from yourdfpy import URDF`, `from yourdfpy.urdf import URDF`, and `import yourdfpy` then `yourdfpy.URDF`. The source symbol is `src.yourdfpy.urdf.URDF`.

#### Class: `URDF`

**Signature:**
```python
class URDF:
    def __init__(
        self,
        robot: Robot = None,
        build_scene_graph: bool = True,
        build_collision_scene_graph: bool = False,
        load_meshes: bool = True,
        load_collision_meshes: bool = False,
        filename_handler=None,
        mesh_dir: str = "",
        force_mesh: bool = False,
        force_collision_mesh: bool = True,
    ): ...
```

**Constructor contract:**
- Stores the supplied `robot` on `self.robot`; loading supplies a parsed `Robot` dataclass tree.
- Creates name maps from the model: `link_map` for links, `joint_map` for joints, and an internal material-name map for top-level materials.
- Computes actuated-joint metadata and initializes `cfg` to `zero_cfg`.
- Initializes validation state with an empty `errors` list.
- If no `filename_handler` is supplied, uses the default filename resolver based on `mesh_dir`; otherwise uses the caller-provided handler.
- Determines `base_link` only when `build_scene_graph` or `build_collision_scene_graph` is true; otherwise `base_link` is `None`.
- With defaults, a visual `scene` is built during construction/loading. Collision scene construction is opt-in via `build_collision_scene_graph=True`.

`URDF` equality is model equality: comparing two `URDF` instances compares only their wrapped `robot` objects, not object identity or scene state.

### Component: Loading XML into the dataclass model

#### Method: `src.yourdfpy.urdf.URDF.load`

**Signature:**
```python
@staticmethod
def load(fname_or_file, **kwargs) -> "URDF": ...
```

`load` is a static method-style class entry point: call it as `urdf.URDF.load(...)`, `URDF.load(...)`, or `yourdfpy.URDF.load(...)`; it is not an instance method requiring `self`.

**Parameters:**
- `fname_or_file`: either a string filesystem path or a readable file-like object. Text streams such as `io.StringIO` are supported.
- `**kwargs`: forwarded unchanged to `URDF(...)`, including `build_scene_graph`, `build_collision_scene_graph`, `load_meshes`, `load_collision_meshes`, `filename_handler`, `mesh_dir`, `force_mesh`, and `force_collision_mesh`.

**Returns:** a new `URDF` whose `robot` is the parsed `Robot` dataclass tree and whose constructor state is initialized as described above.

**Raises:**
- `ValueError` for a string path that is not an existing file, with exact message `"{path} is not a file"`.

**Behavior:**
- For string paths, if `mesh_dir` is not present in `kwargs`, it defaults to the directory containing the URDF file.
- XML parsing first attempts a normal parse. If that fails, loading retries with a recovery-oriented parse that can tolerate recoverable malformed XML, removes comments, and cleans namespace artifacts before robot-model parsing.
- Parsed content must populate the dataclasses from the URDF data model. At minimum: `<robot name>` becomes `Robot.name`; `<link>` elements become `Link` objects; `<visual>` elements populate `Visual` objects; inline and top-level `<material>` elements populate `Material`; `<color rgba="...">` becomes a `Color.rgba` NumPy float array; `<sphere>`, `<box>`, and `<cylinder>` populate the matching `Geometry.sphere`, `Geometry.box`, or `Geometry.cylinder` slot with numeric float/array values. This ensures expressions such as `model.robot.links[0].visuals[0].material.color.rgba` and `model.link_map["link_0"].visuals[i].geometry.sphere` work immediately after loading.

### Component: Immediate post-load accessors

#### Property: `src.yourdfpy.urdf.URDF.link_map`

**Signature:**
```python
@property
def link_map(self) -> dict: ...
```

Returns the eagerly built mapping `{link_name: Link}` for all links in `self.robot.links`.

#### Property: `src.yourdfpy.urdf.URDF.scene`

**Signature:**
```python
@property
def scene(self) -> trimesh.Scene: ...
```

Returns the visual `trimesh.Scene` created during initialization, or `None` when `build_scene_graph=False`. Because `build_scene_graph` defaults to `True`, `URDF.load(...)` normally returns an object with a visual scene already available. A single-link robot still produces a valid scene graph containing one edge.

### Component: Validation state after loading

#### Method: `src.yourdfpy.urdf.URDF.validate`

**Signature:**
```python
def validate(self, validation_fn=None) -> bool: ...
```

`validate()` is model-based and works the same for loaded models and `URDF(robot=...)` constructed directly. Each call replaces the current validation error log with a fresh empty list, validates `self.robot`, and returns the result of `validation_fn(self.errors)`. If `validation_fn` is `None`, the strict validation handler is used, so any collected error makes the return value `False`. The related `errors` property returns the current list of validation error objects, and `clear_errors()` resets that list without running validation.

The exact source-qualified member names for this ability are `src.yourdfpy.urdf.URDF`, `src.yourdfpy.urdf.URDF.load`, `src.yourdfpy.urdf.URDF.link_map`, `src.yourdfpy.urdf.URDF.scene`, and `src.yourdfpy.urdf.URDF.validate`.

## Filename resolution workflows

This ability covers how `yourdfpy` maps mesh/resource names found in URDF XML to filesystem paths. Resolution is pluggable: handlers can strip URI directives, add or remove prefixes, resolve relative to a base directory or URDF location, or combine several strategies with “first existing file wins” semantics.

### Component: Public filename-handler surface

The verified public module import form for all handlers is:

**Import Path**: `from yourdfpy import urdf` and then call `urdf.filename_handler_*...`

The package root also re-exports these functions, so `from yourdfpy import filename_handler_null` and the analogous top-level imports are supported. The exact implementation symbols are named below as `src.yourdfpy.urdf.*` to keep compatibility with the repository symbol names.

#### `src.yourdfpy.urdf.filename_handler_null`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_null(...)`

```python
def filename_handler_null(fname: str) -> str: ...
```

Returns `fname` unchanged.

#### `src.yourdfpy.urdf.filename_handler_ignore_directive`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_ignore_directive(...)`

```python
def filename_handler_ignore_directive(fname: str) -> str: ...
```

Removes a URI-like directive prefix when `fname` contains `"://"` or `":\\"`; otherwise returns the original string. Behavior examples:

- `"/a/b/c/d.urdf" -> "/a/b/c/d.urdf"`
- `"package://a/b/c/d.urdf" -> "a/b/c/d.urdf"`
- `"file://a/b/c/d.urdf" -> "a/b/c/d.urdf"`
- `"file:///a/b/c/d.urdf" -> "/a/b/c/d.urdf"`
- `"file:\\\\a\\b\\c\\d.urdf" -> "a\\b\\c\\d.urdf"`

#### `src.yourdfpy.urdf.filename_handler_ignore_directive_package`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_ignore_directive_package(...)`

```python
def filename_handler_ignore_directive_package(fname: str) -> str: ...
```

For `package://...` references, removes both the directive and the first path component after it, treating that component as the package name. Remaining components are joined using host-OS path joining semantics; examples here are POSIX-style. For non-`package://` inputs, behaves like `filename_handler_ignore_directive`.

Examples:

- `"package://a/b/c/d.urdf" -> "b/c/d.urdf"`
- `"file://a/b/c/d.urdf" -> "a/b/c/d.urdf"`
- `"file:///a/b/c/d.urdf" -> "/a/b/c/d.urdf"`
- `"file:\\\\a\\b\\c\\d.urdf" -> "a\\b\\c\\d.urdf"`

#### `src.yourdfpy.urdf.filename_handler_add_prefix`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_add_prefix(...)`

```python
def filename_handler_add_prefix(fname: str, prefix: str) -> str: ...
```

Returns `prefix + fname` verbatim. Example: `fname="a/b/c/hoho.urdf", prefix="package://"` returns `"package://a/b/c/hoho.urdf"`.

#### `src.yourdfpy.urdf.filename_handler_absolute2relative`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_absolute2relative(...)`

```python
def filename_handler_absolute2relative(fname: str, dir: str) -> str: ...
```

If `fname.startswith(dir)`, strips exactly that leading prefix and returns the suffix; otherwise returns `fname` unchanged. This is simple string-prefix removal, not a general relative-path computation.

Examples:

- `fname="/a/b/c/d.urdf", dir="/a/b/" -> "c/d.urdf"`
- `fname="/a/b/c/d.urdf", dir="/c/d/" -> "/a/b/c/d.urdf"`

#### `src.yourdfpy.urdf.filename_handler_relative`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_relative(...)`

```python
def filename_handler_relative(fname: str, dir: str) -> str: ...
```

Resolves `fname` under `dir` by joining `dir` with `filename_handler_ignore_directive_package(fname)`. Thus `package://` inputs lose the package-name component before joining. Example: `fname="d/e.urdf", dir="/a/b/c"` returns `"/a/b/c/d/e.urdf"` on POSIX-style paths.

#### `src.yourdfpy.urdf.filename_handler_relative_to_urdf_file`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_relative_to_urdf_file(...)`

```python
def filename_handler_relative_to_urdf_file(fname: str, urdf_fname: str) -> str: ...
```

Resolves `fname` relative to `os.path.dirname(urdf_fname)` using `filename_handler_relative`. Example: `fname="b/c/d.urdf", urdf_fname="/a/b.urdf"` returns `"/a/b/c/d.urdf"`.

#### `src.yourdfpy.urdf.filename_handler_relative_to_urdf_file_recursive`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_relative_to_urdf_file_recursive(...)`

```python
def filename_handler_relative_to_urdf_file_recursive(
    fname: str,
    urdf_fname: str,
    level: int = 0,
) -> str: ...
```

Performs relative-to-URDF-file resolution after walking upward `level` parent directories from `urdf_fname`. At `level == 0`, it is equivalent to `filename_handler_relative_to_urdf_file(fname, urdf_fname)`. Example: `fname="b/c/d.urdf", urdf_fname="/a/b.urdf", level=1` returns `"/b/c/d.urdf"` on POSIX-style paths.

### Component: Chained and default resolution

#### `src.yourdfpy.urdf.filename_handler_meta`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_meta(...)`

```python
def filename_handler_meta(fname: str, filename_handlers: list) -> str: ...
```

Applies candidate handlers in order and returns the first candidate path for which `os.path.isfile(candidate)` is true. Each handler is invoked with a keyword argument named `fname`, i.e. handlers supplied to this function must accept `fname=...`. The handlers are independent alternatives: each receives the original `fname`, not the previous handler’s output.

If no candidate exists, returns the original `fname` unchanged and emits a warning message of the form `Unable to resolve filename: {fname}`.

#### `src.yourdfpy.urdf.filename_handler_magic`

**Import Path**: `from yourdfpy import urdf`; call `urdf.filename_handler_magic(...)`

```python
def filename_handler_magic(fname: str, dir: str) -> str: ...
```

Default resolver used when no custom handler is configured. It delegates to `filename_handler_meta`, so the effective result is: return the first existing candidate path, or return the original `fname` unchanged with the same warning behavior when nothing resolves.

Resolution strategies are tried in this order:

1. Resolve `fname` relative to `dir` using `filename_handler_relative`.
2. Strip a generic URI directive using `filename_handler_ignore_directive`.
3. Try parent-directory-based resolution for increasing recursion levels. The levels are `0..N-1`, where `N` is the number of components in `os.path.normpath(dir).split(os.path.sep)`. The `dir` string is used as the starting `urdf_fname` value for this recursive strategy, even though it commonly represents the mesh base directory.

### Component: Integration with `URDF`

`URDF.__init__(..., filename_handler=None, mesh_dir: str = "", ...)` installs a filename resolver on the instance:

- If `filename_handler is None`, the resolver is `filename_handler_magic` bound with `dir=mesh_dir`.
- If `filename_handler` is provided, that callable is used directly.

For full compatibility with all repository workflows, custom filename handlers should accept both a single positional filename and a `fname=...` keyword call. Mesh loading calls the configured handler with `fname=geometry.mesh.filename`; filename validation and mesh serialization use ordinary one-argument calls.

`URDF.load(fname_or_file, **kwargs)` forwards `filename_handler` and `mesh_dir` into `URDF(...)`. When `fname_or_file` is a filesystem path and `mesh_dir` is not supplied, `URDF.load` sets `mesh_dir` to `os.path.dirname(fname_or_file)`, making the default `filename_handler_magic` resolve relative mesh references from the URDF file’s directory.

The configured resolver affects external mesh loading, `URDF.validate_filenames()`, and XML serialization of `<mesh filename="...">` values.

## Model validation

`yourdfpy` keeps structural validation separate from parsing and scene construction. A `URDF` instance can validate its permissive dataclass robot model, expose the collected error objects, and apply either the built-in strict policy or a caller-supplied policy; mesh filename existence checks are a separate boolean workflow.

### Component: Validation entry points on `URDF`

#### Class: `yourdfpy.urdf.URDF`

**Import Path**: canonical module forms are `from yourdfpy.urdf import URDF` and `from yourdfpy import urdf` with access as `urdf.URDF`; `from yourdfpy import URDF` is also re-exported at package root.

**Relevant API signatures:**
```python
@property
def errors(self) -> list: ...

def clear_errors(self): ...

def validate(self, validation_fn=None) -> bool: ...

def validate_filenames(self): ...
```

**`validate(self, validation_fn=None) -> bool`**
- Clears the validation log at the start of every call by replacing it with a new empty list.
- Runs the built-in structural checks against `self.robot` and appends validation error objects instead of raising for ordinary missing/invalid URDF fields.
- If `validation_fn` is `None`, uses `yourdfpy.urdf.validation_handler_strict`; otherwise calls the supplied function as `validation_fn(self._errors)` and returns its result.
- A model with `self.robot is None` is treated by `validate()` itself as having no structural content: no errors are appended, so strict validation returns `True` for the empty error list. Normal callers should still construct `URDF` with a valid `Robot` object.
- Validation is intended for the repository’s dataclass object graph. Manually malformed nested objects can still raise normal Python attribute errors where required nested fields are absent; for example, visual/collision filename and geometry traversal assumes those objects have a `geometry` attribute.

**`errors` property**
- Returns the live internal list object containing the current validation errors; it is not a defensive copy.
- Elements are `URDFError` instances or subclasses.

**`clear_errors(self)`**
- Replaces the current error list with a new empty list and returns `None`.
- It does not re-run validation.

**`validate_filenames(self)`**
- This is not structural validation and does not populate `errors`.
- Iterates every link’s collisions first and visuals second (`collisions + visuals`). For each entry whose `geometry.mesh` is not `None`, it resolves `mesh.filename` through the instance filename handler configured by `filename_handler` / `mesh_dir`, then checks `os.path.isfile(...)`.
- Returns `False` immediately on the first missing resolved mesh file; returns `True` if all checked mesh references exist.
- Preconditions for compatibility: `self.robot` must exist, each checked link must expose `collisions` and `visuals`, and each visual/collision reached by the traversal must have non-`None` `geometry`. If those assumptions are violated, the method can raise before returning a boolean.

#### Function: `validation_handler_strict`

**Import Path**: `from yourdfpy.urdf import validation_handler_strict` only; it is not re-exported from package root.

**Signature:**
```python
def validation_handler_strict(errors) -> bool: ...
```

Returns `True` exactly when `len(errors) == 0`; otherwise returns `False`. This is the default policy used by `URDF.validate()`.

### Component: Validation error objects and exports

All validation-related error classes are defined in `yourdfpy.urdf`. Package-root exports are intentionally narrower.

**Canonical module import path:**
```python
from yourdfpy.urdf import (
    URDFError,
    URDFIncompleteError,
    URDFAttributeValueError,
    URDFBrokenRefError,
    URDFMalformedError,
    URDFUnsupportedError,
    URDFSaveValidationError,
)
```

**Package-root re-exports:**
```python
from yourdfpy import (
    URDFError,
    URDFIncompleteError,
    URDFBrokenRefError,
    URDFSaveValidationError,
    URDFMalformedError,
    URDFUnsupportedError,
)
```
`URDFAttributeValueError` is module-only in this revision and should not be exposed as `yourdfpy.URDFAttributeValueError`.

**Base class signature:**
```python
class URDFError(Exception):
    def __init__(self, msg): ...
```

**Observable error-object contract:**
- `URDFError(msg)` stores the message string on `self.msg`.
- `str(err)` is exactly `"<SubclassName>: <msg>"`.
- `repr(err)` is exactly `'<SubclassName>("<msg>")'`.

**Subclass roles:**
- `URDFIncompleteError`: required URDF data is missing.
- `URDFAttributeValueError`: a present value is not in the allowed set; used by built-in validation for invalid joint types.
- `URDFBrokenRefError`: available for broken-reference reporting, but the built-in structural validation described here does not currently emit it.
- `URDFMalformedError`: malformed/corrupted URDF data.
- `URDFUnsupportedError`: unsupported URDF feature.
- `URDFSaveValidationError`: save-time XML validation failure, not emitted by `URDF.validate()`.

### Component: Built-in structural validation rules

The built-in validation pass is append-oriented: it records every issue it reaches, and the policy function decides whether the accumulated list is acceptable.

**Required-attribute behavior:**
- `None` and the empty string `""` count as missing and produce `URDFIncompleteError` with the relevant message.
- When an allowed-value set is enforced, any non-`None` value outside that set also produces `URDFAttributeValueError` with the same relevant message. This includes an empty string for fields that also have allowed-value validation.

**Robot and links:**
- A robot name is required: `"The <robot> tag misses a 'name' attribute."`
- Each link name is required: `"The <link> tag misses a 'name' attribute."`
- Link validation checks only the link’s visual and collision geometry structure; it does not validate inertial fields.

**Visual/collision geometry:**
- Each visual or collision is expected to contain a geometry object with exactly one of `box`, `cylinder`, `sphere`, or `mesh` set.
- Missing geometry records `URDFIncompleteError("<geometry> is missing.")`, but the traversal expects a geometry object for the cardinality check.
- A geometry object with no primitive/mesh child records `URDFIncompleteError("One of <sphere>, <cylinder>, <box>, <mesh> needs to be defined as a child of <geometry>.")`.
- A geometry object with more than one primitive/mesh child records `URDFError("Too many of <sphere>, <cylinder>, <box>, <mesh> defined as a child of <geometry>. Only one allowed.")`.

**Joints:**
- Joint name is required: `"The <joint> tag misses a 'name' attribute."`
- Joint type is required and must be one of exactly `revolute`, `continuous`, `prismatic`, `fixed`, `floating`, `planar`. The message for missing or invalid type is `"The <joint> tag misses a 'type' attribute or value is not part of allowed values [revolute, continuous, prismatic, fixed, floating, planar]."`
- Parent and child link names are required as strings: `"The <parent> of a <joint> is missing."` and `"The <child> of a <joint> is missing."`
- Built-in structural validation does not verify that `parent` or `child` names actually refer to existing links.

**Joint limits:**
- For `revolute` and `prismatic` joints, the `limit` object is required: `"The <limit> of a (prismatic, revolute) joint is missing."`
- For those same joint types, if a limit exists, both bounds are required: `"Tag <limit> of joint is missing attribute 'upper'."` and `"Tag <limit> of joint is missing attribute 'lower'."`
- For any joint type with a non-`None` limit, `effort` and `velocity` are required: `"Tag <limit> of joint is missing attribute 'effort'."` and `"Tag <limit> of joint is missing attribute 'velocity'."`

A minimal `Robot` with a non-empty `name` and no links or joints therefore validates successfully under the strict policy.

## URDF serialization

URDF serialization projects the current in-memory `Robot` object graph back to XML. It is a save/export workflow on `URDF`: it does not re-parse, validate, sort, or normalize the model before writing, so the emitted XML reflects the current dataclass field values and list order.

### Component: Public serialization entry points on `URDF`

**Import Path**: `from yourdfpy import URDF` or `from yourdfpy.urdf import URDF`

#### Class methods: `URDF.write_xml`, `URDF.write_xml_string`, `URDF.write_xml_file`

**Signatures:**
```python
def write_xml(self) -> lxml.etree.ElementTree: ...
def write_xml_string(self, **kwargs) -> bytes: ...
def write_xml_file(self, fname) -> None: ...
```

**Behavior and returns:**
- `write_xml()` returns a fresh `lxml.etree.ElementTree` whose root is `<robot name="...">` from `self.robot.name`.
- `write_xml_string()` serializes `write_xml()` with `lxml.etree.tostring(..., xml_declaration=True)` and returns bytes under normal use. Its public signature accepts `**kwargs`, but non-empty keyword arguments are not forwarded as keyword arguments in this revision and result in a `TypeError` from the underlying serializer; callers should not rely on `pretty_print`, `encoding`, or other keyword forwarding here.
- `write_xml_file(fname)` writes the tree to `fname` using `xml_declaration=True` and `pretty_print=True`; it has no explicit return value.
- The save methods do not call `validate()` and do not raise `URDFSaveValidationError` as part of normal save-time validation. Invalid object state may still produce lower-level XML/serialization errors because fields are projected directly.

### Component: Output structure and ordering

Serialization uses the shared data-model objects (`Robot`, `Link`, `Joint`, `Material`, `Visual`, `Collision`, `Inertial`, `Geometry`, and geometry primitive classes) as the source of truth.

Observable ordering is preserved from the in-memory lists:
- The root `<robot>` emits all `robot.links` in order, then all `robot.joints` in order, then all `robot.materials` in order.
- Each `<link name="...">` emits `<inertial>` first when present, then `visuals` in order, then `collisions` in order.
- A `<visual>` emits geometry, origin, and material in that order; a `<collision>` emits geometry then origin.
- A `<joint>` emits `<parent link="...">` and `<child link="...">` first, followed by optional origin, axis, limit, and dynamics blocks.

Optional nested objects are skipped when the object itself is `None`: no `<inertial>`, `<visual>` material, `<geometry>`, `<origin>`, `<axis>`, `<limit>`, `<dynamics>`, `<color>`, `<texture>`, `<mass>`, or `<inertia>` tag is created for a missing object/value. Optional `name` attributes on `visual`, `collision`, and `material` are omitted when the corresponding name is `None`. For `Limit` and `Dynamics`, the element is written when the object exists, but individual attributes whose field value is `None` are omitted; an object with all fields `None` therefore produces an empty element. Joint parent and child elements are always attempted from `joint.parent` and `joint.child`; serialization does not pre-validate that they are non-`None` strings.

### Component: Field-to-XML rules

Core element mapping:
- `Material` writes `<material>` with optional `name`, then optional `<color rgba="...">` and `<texture filename="...">` children.
- `Inertial` writes `<inertial>` with optional origin, `<mass value="...">`, and `<inertia ixx="..." ixy="..." ixz="..." iyy="..." iyz="..." izz="...">` from the 3×3 inertia matrix.
- `Joint` writes `name` and `type` attributes, parent/child link subelements, and optional `origin`, `axis`, `limit`, and `dynamics` data.

Geometry rules:
- If a `geometry` field is `None`, no `<geometry>` tag is emitted.
- If a `Geometry` object exists, a `<geometry>` element is emitted. The first non-`None` child is chosen in this priority order: `box`, `cylinder`, `sphere`, `mesh`. If all four slots are `None`, the result is an empty `<geometry/>` element.
- `Box.size` becomes `<box size="x y z">`; `Cylinder` becomes `<cylinder radius="..." length="...">`; `Sphere` becomes `<sphere radius="...">`.
- `Mesh` becomes `<mesh filename="...">` plus an optional `scale` attribute. Scalar integer/float scale values are expanded to three identical components (`"s s s"`); iterable scale values are joined component-by-component.

Numeric values are formatted by direct string conversion and space-joining, not by fixed precision rounding. Origins write both `xyz` from the transform translation and `rpy` from Euler angles. Axes, sizes, color RGBA values, scales, and inertia entries follow the same direct stringification convention.

### Component: Filename handling and serialization scope

Mesh filenames are transformed through the `URDF` instance’s configured filename handler when written. This is the same `filename_handler`/`mesh_dir` behavior used for loading and mesh resolution; if no handler was supplied, the instance’s default magic handler is used. Texture filenames are different: `Texture.filename` is written unchanged.

The public write methods serialize the core robot/link/joint/material/geometry/inertial content described above. They do not emit joint `Mimic`, `Calibration`, or `SafetyController` subelements, and they do not emit `Transmission`, `TransmissionJoint`, `Actuator`, `Robot.transmission`, or `Robot.gazebo` content in this revision.

## Scene graph and mesh construction

This ability builds `trimesh.Scene` graphs from a parsed or programmatically constructed URDF robot, using link and joint frames as the graph backbone and adding visual or collision geometry under the appropriate link frames. The same scene graphs are used for rendering, forward-kinematics updates, and frame transform queries.

### Component: Public scene-building entry points on `URDF`

#### Class: `URDF`

**Import Path**: primary public forms are `from yourdfpy import URDF` and `from yourdfpy.urdf import URDF`; the package also supports `from yourdfpy import urdf` followed by `urdf.URDF`.

**Scene-related constructor signature:**
```python
URDF(
    robot: Robot = None,
    build_scene_graph: bool = True,
    build_collision_scene_graph: bool = False,
    load_meshes: bool = True,
    load_collision_meshes: bool = False,
    filename_handler=None,
    mesh_dir: str = "",
    force_mesh: bool = False,
    force_collision_mesh: bool = True,
)
```

**Parameters and lifecycle:**
- `build_scene_graph=True` creates the visual `scene`; `False` leaves `scene` as `None`.
- `build_collision_scene_graph=False` by default; when `True`, creates `collision_scene`, otherwise `collision_scene` is `None`.
- `load_meshes` and `load_collision_meshes` control loading of file-backed `<mesh>` geometry only. Primitive `box`, `sphere`, and `cylinder` geometry is still generated when the relevant scene graph is built.
- `filename_handler` maps URDF mesh filenames to filesystem paths. If it is `None`, the instance uses the default filename-resolution workflow based on `mesh_dir`.
- `force_mesh=False` for visual geometry and `force_collision_mesh=True` for collision geometry. In force mode, mesh files are loaded as single meshes where possible and all geometries contributed by one link are concatenated into one geometry node for that link.

**Scene properties:**
- `scene -> trimesh.Scene | None`: the visual scene graph.
- `collision_scene -> trimesh.Scene | None`: the collision scene graph.
- `base_link -> str | None`: the root frame used for constructed scenes. It is computed only when at least one scene graph is requested. The selected base link is the first link name, in `robot.links` order, that is not used as any joint child. If no scene graph is requested, or if no such root candidate exists, it is `None`.

#### Static method: `URDF.load`

**Signature:**
```python
@staticmethod
def load(fname_or_file, **kwargs) -> "URDF": ...
```

`load(...)` parses a URDF from a path or file-like object and forwards all scene-construction keyword arguments to `URDF(...)`. For a string path, when `mesh_dir` is not provided, it defaults to `os.path.dirname(fname_or_file)`, making meshes resolve relative to the URDF file location. If the string path is not an existing file, it raises `ValueError("{path} is not a file")`.

### Component: Scene graph content and geometry conversion

A constructed scene contains joint-frame transforms for the robot joints and geometry under each link frame. Joint transforms are initialized from the robot’s current zero configuration and are later mutated by `update_cfg(...)`; frame queries read from these same scene graphs.

**Geometry rules:**
- URDF `box`, `sphere`, and `cylinder` geometry is converted to corresponding `trimesh` primitive geometry.
- URDF `<mesh>` geometry is resolved through the instance filename handler before loading. If mesh loading is disabled for that scene type, file-backed mesh geometry contributes no geometry. If the resolved file does not exist, scene construction logs a warning and continues without adding that geometry; loading the URDF does not fail for this reason.
- Mesh scale handling during scene construction accepts a `float` as uniform scale. A NumPy array scale is treated as uniform by using its first entry; if entries differ, a warning is logged. Other scale value types are not interpreted and produce a warning rather than scaling.
- Visual material colors apply only to visual geometry. Inline visual material colors take precedence; otherwise a named visual material can resolve through the robot-level material map. Colors are applied to `trimesh.visual.ColorVisuals` face colors as 0–255 RGBA values. Collision geometry skips material/texture coloring.
- Without force mode, each added geometry uses the URDF visual/collision element’s `name` as its geometry name. With per-link force mode, all geometries for that link are collapsed into one geometry node, named from the first visual/collision name encountered for the link.

Disconnected links are not dropped. If a link is not already connected in the joint graph and is not the base frame, it is attached to the scene base frame with an identity graph transform and a warning. A single-link robot with primitive visual geometry still produces a valid scene graph.

The helper `apply_visual_color` is an internal material-application step in this workflow: it recolors eligible visual meshes from inline or named URDF material definitions. It is not required as a separate public entry point for constructing scenes.

### Component: Displaying and querying constructed scenes

#### Method: `URDF.show`

**Signature:**
```python
def show(self, collision_geometry=False, callback=None): ...
```

Displays the collision scene when `collision_geometry=True`; otherwise displays the visual scene. On success it delegates to the underlying `trimesh.Scene.show(callback=callback)`.

**Raises:**
- `ValueError("No collision scene available. Use build_collision_scene_graph=True and load_collision_meshes=True during loading.")` when collision display is requested but no collision scene was built.
- `ValueError("No scene available. Use build_scene_graph=True and load_meshes=True during loading.")` when visual display is requested but no visual scene was built.
- `ValueError("Scene is empty, maybe meshes failed to load? Use build_scene_graph=True and load_meshes=True during loading.")` when a visual scene exists but has no bounds corners, commonly because file meshes could not be loaded. This empty-scene bounds check is only applied to the visual scene path; collision display does not add this extra check before showing.

#### Method: `URDF.get_transform`

**Signature:**
```python
def get_transform(self, frame_to, frame_from=None, collision_geometry=False): ...
```

Returns the `(4, 4)` homogeneous transform matrix from the selected scene graph. By default it queries the visual scene; with `collision_geometry=True` it queries `collision_scene`.

**Raises:**
- `ValueError("No scene available. Use build_scene_graph=True during loading.")` if the visual scene graph was not built.
- `ValueError("No collision scene available. Use build_collision_scene_graph=True during loading.")` if the collision scene graph was not built.

These messages intentionally differ from `show(...)`: `get_transform(...)` requires only that the relevant frame graph exists, while `show(...)` also refers to mesh-loading options needed for interactive display.

## Kinematics and frame queries

Kinematics in `yourdfpy` lives on the `URDF` wrapper: construction derives joint maps and actuated-joint metadata, configuration updates mutate the current configuration and any built scene graphs, and frame transforms are answered by querying those `trimesh` scene graphs.

### Component: Public entry points and derived kinematics state

**Import Path**: `from yourdfpy import URDF` (top-level class export); also supported and used as module access: `from yourdfpy import urdf` then `urdf.URDF` / `urdf.URDF.load(...)`. The class is also available as `from yourdfpy.urdf import URDF`.

#### Class: `yourdfpy.urdf.URDF`

**Relevant constructor signature:**
```python
URDF(
    robot: Robot = None,
    build_scene_graph: bool = True,
    build_collision_scene_graph: bool = False,
    load_meshes: bool = True,
    load_collision_meshes: bool = False,
    filename_handler=None,
    mesh_dir: str = "",
    force_mesh: bool = False,
    force_collision_mesh: bool = True,
)
```

On initialization, `URDF` builds `joint_map` and `link_map`, derives actuated-joint bookkeeping, sets the current `cfg` to `zero_cfg`, and builds the requested visual and/or collision scene graphs. `base_link` is determined only when at least one scene graph is requested; otherwise it is `None`.

**Kinematics-related properties:**
- `joint_map -> dict[str, Joint]`: joint name to `Joint` object.
- `joint_names -> list[str]`: all joint names in `robot.joints` order.
- `actuated_joints -> list[Joint]`: every joint whose `mimic is None` and whose `type != "fixed"`; all other joint types are included even if later FK handles them only partially.
- `actuated_joint_indices -> list[int]`: indices of actuated joints in `robot.joints` order.
- `actuated_joint_names -> list[str]`: names of `actuated_joints` in actuated order.
- `actuated_dof_indices -> list[list[int]]`: configuration-vector slots per actuated joint. Revolute, prismatic, and continuous joints get one slot; planar joints get two slots; floating joints currently get three slots here.
- `num_actuated_joints -> int`: number of actuated joints, not number of DOFs.
- `num_dofs -> int`: DOF count used for `zero_cfg`; revolute/prismatic/continuous count as 1, planar as 2, and floating as 6.
- `zero_cfg -> np.ndarray`: an all-zero NumPy vector of length `num_dofs`.
- `center_cfg -> np.ndarray`: concatenates one center value for each actuated revolute/prismatic joint using `(lower + 0.5 * (upper - lower))` when a `Limit` exists, otherwise `0.0`; continuous joints contribute `[0.0]`, floating joints six zeros, and planar joints two zeros. It also attempts to apply mimic offsets using the stored `Mimic.multiplier` and `Mimic.offset`, but this is an index-sensitive convenience calculation rather than a robust mimic solver.
- `cfg -> np.ndarray`: current internal configuration vector; initialized to `zero_cfg` and updated by `update_cfg`.

`Mimic` objects parsed from XML receive default `multiplier=1.0` and `offset=0.0` when attributes are omitted. Programmatically constructed `Mimic` instances keep whatever values are supplied; kinematics arithmetic uses those stored values directly.

### Component: Configuration updates and forward kinematics

**Import Path**: `from yourdfpy import URDF` or `from yourdfpy import urdf` then `urdf.URDF`.

#### Method: `URDF.update_cfg`

**Signature:**
```python
def update_cfg(self, configuration: Union[dict, list, tuple, np.ndarray]) -> None: ...
```

**Accepted `configuration` forms:**
- `dict`: maps joint-name strings to values. Dict updates may be partial; only named joints present in the dict are updated directly, and all mimic joints are recomputed afterward. Unknown string keys are looked up in `joint_map` and therefore raise the normal `KeyError`. A branch for `Joint` keys exists, but `Joint` instances are not hashable in normal use.
- `list`, `tuple`, or `np.ndarray` of length `len(self.robot.joints)`: interpreted in raw `robot.joints` order. Values for fixed and mimic joints may be present, but only actuated joints write into `cfg`; mimic joints are then recomputed from their source joints.
- `list`, `tuple`, or `np.ndarray` of length `self.num_actuated_joints`: interpreted in `actuated_joints` order.

A sequence length equal to `num_dofs` is not a separate accepted form. This matters for planar and floating joints: the API still consumes one sequence entry per joint, not one entry per DOF.

**Raises:**
- `ValueError` for unsupported sequence length, with exact message:
  ```text
  Dimensionality of configuration ({len(configuration)}) doesn't match number of all ({len(self.robot.joints)}) or actuated joints ({self.num_actuated_joints}).
  ```
- `TypeError("Invalid type for configuration")` for inputs that are not a dict/list/tuple/NumPy array.
- `KeyError` from `joint_map` for unknown string keys in dict input.

**Behavior and side effects:**
- `cfg` is updated for actuated joints even if no scene graph was built.
- Visual and collision scene graph edges are updated only when the corresponding scene exists.
- Revolute and continuous joints rotate about `joint.axis`; prismatic joints translate along `joint.axis`; each motion is applied relative to `joint.origin` or identity if no origin is stored.
- Mimic joints derive their value from the referenced actuated joint using the stored multiplier and offset. If the referenced joint is not actuated, FK assumes `0.0 + offset` and logs a warning.
- Floating and planar joints are included in actuated metadata, but current FK applies only their stored origin transform. In particular, `num_dofs` counts a floating joint as 6 while `actuated_dof_indices` allocates only three slots for it.

### Component: Frame transform queries

**Import Path**: `from yourdfpy import URDF` or `from yourdfpy import urdf` then `urdf.URDF`.

#### Method: `URDF.get_transform`

**Signature:**
```python
def get_transform(
    self,
    frame_to: str,
    frame_from: Optional[str] = None,
    collision_geometry: bool = False,
) -> np.ndarray: ...
```

**Parameters:**
- `frame_to`: destination frame/node name in the selected scene graph.
- `frame_from`: source frame/node name. `None` is passed through to `trimesh`, whose default is tied to the scene graph’s base frame.
- `collision_geometry`: when `True`, query the collision scene graph; otherwise query the visual scene graph.

**Returns:** a homogeneous `(4, 4)` transform matrix, specifically the matrix component returned by `scene.graph.get(...)`.

**Raises:**
- `ValueError("No scene available. Use build_scene_graph=True during loading.")` if querying visual geometry and no visual scene graph exists.
- `ValueError("No collision scene available. Use build_collision_scene_graph=True during loading.")` if querying collision geometry and no collision scene graph exists.

`get_transform` is a scene-graph query; it does not recompute transforms from the robot model alone. Build the relevant scene graph at construction/load time and call `update_cfg(...)` first when a nonzero configuration should be reflected. Unknown-frame handling is not wrapped by `yourdfpy`; it follows the behavior of the underlying `trimesh` scene graph lookup.

## Robot partitioning and inspection

These utilities live on the public `URDF` wrapper and inspect or decompose the dataclass robot model using the same scene graph state used for kinematics. They cover root-link discovery, structural value lookup, mesh filename checks, and splitting a robot into scene-rooted submodels along selected joint types.

### Component: Public owner and import forms

**Import Path**: `from yourdfpy import URDF` or `from yourdfpy.urdf import URDF`

The same class is also available through the package submodule as `yourdfpy.urdf.URDF` when importing the `urdf` module.

Relevant constructor context:
```python
URDF(
    robot=None,
    build_scene_graph: bool = True,
    build_collision_scene_graph: bool = False,
    load_meshes: bool = True,
    load_collision_meshes: bool = False,
    filename_handler=None,
    mesh_dir: str = "",
    force_mesh: bool = False,
    force_collision_mesh: bool = True,
)
```

`base_link` and partitioning behavior depend on whether a visual or collision scene graph was requested during construction. `split_along_joints` specifically uses the visual scene graph.

### Component: Inspection members on `URDF`

#### Property: `URDF.base_link`

```python
@property
def base_link(self): ...
```

**Returns:** the selected base/root link name, or `None`.

**Behavior:**
- The value is computed during `URDF.__init__` only when `build_scene_graph=True` or `build_collision_scene_graph=True`; otherwise it is set to `None`.
- Root selection starts from link names in `robot.links` order and removes every joint child name. If multiple root candidates remain, the first remaining name in the original link order is chosen.
- If no candidate remains, the value is `None`.
- Malformed joint child references are not specially guarded; removing a child name that is not present in the link-name list can raise the normal `ValueError` during construction.
- The property is a stored value; it is not recomputed automatically after mutating `self.robot`.

#### Method: `URDF.contains`

```python
def contains(self, key, value, element=None) -> bool: ...
```

**Parameters:**
- `key`: dataclass field name to search for.
- `value`: value to compare against.
- `element`: optional starting dataclass object. If `None`, search starts at `self.robot`.

**Returns:** `True` if a matching field/value pair is found, otherwise `False`.

**Behavior and limits:**
- The method is a dataclass-object search, not an XML query or a generic Python deep search.
- It iterates `element.__dataclass_fields__`, so the starting `element` and recursively visited objects are expected to be dataclass instances.
- It recurses into dataclass-valued fields.
- For list-valued fields, it recurses only when the list is non-empty and its first element is a dataclass; otherwise the list is treated as a leaf value.
- Leaf matching uses direct equality: `key == field_name` and `value == field_value`. NumPy arrays and other objects with non-scalar equality therefore keep their normal Python/NumPy truth-value behavior, including possible ambiguity errors.

#### Method: `URDF.validate_filenames`

```python
def validate_filenames(self): ...
```

**Returns:** `True` if all checked mesh files exist after filename resolution; `False` on the first missing file.

**Behavior:**
- Scans each `Link` in `self.robot.links`.
- For each link, checks `collisions` first and then `visuals`.
- Only mesh geometries are checked: entries whose `geometry.mesh` is not `None`.
- The mesh filename is passed positionally to the instance filename handler, and the resolved path is checked with `os.path.isfile(...)`. Other parts of `URDF` may call filename handlers with `fname=...`, so built-in/custom handlers should generally tolerate the repository’s expected calling forms.
- The method short-circuits immediately on the first missing resolved file.
- It returns a boolean only; it does not append to `errors`, call `validate()`, or raise a custom validation exception.
- It assumes every visual/collision entry being inspected has a `geometry` object with a `mesh` attribute; malformed entries such as `geometry is None` are not skipped defensively and can raise `AttributeError`.
- A debug log entry may be emitted for each filename mapping when debug logging is enabled.

### Component: Robot partitioning into sub-URDFs

#### Method: `URDF.split_along_joints`

```python
def split_along_joints(self, joint_type="floating", **kwargs): ...
```

**Parameters:**
- `joint_type`: either a single joint type string or a `list[str]`. Only actual `list` values are treated as multiple joint types; tuples, sets, and other non-list iterables are wrapped as one object and are not expanded.
- `**kwargs`: forwarded to the final `URDF(...)` wrappers returned by the method.

**Returns:**
- `list[tuple[np.ndarray, URDF]]`.
- The first tuple is always `(np.eye(4), root_partition)`.
- Later tuples appear in the order of matching joints in the original `self.robot.joints` list.
- Each later transform is the current visual-scene transform of the extracted child root link in the source object at call time, relative to the source visual scene’s base frame.

**Partitioning contract:**
- Matching joint names are selected from the original robot before the mutable root copy is pruned.
- Each matching joint’s `child` link becomes the root of one extracted partition.
- Descendants for that child root are determined from the current visual scene graph, including the child root itself.
- Each extracted `Robot` contains deep-copied links in that descendant set and deep-copied joints whose parent and child are both inside that set. Extracted subrobots are named after the child root link and do not copy the original robot’s top-level material/transmission/gazebo lists.
- A temporary mutable root copy is created as `URDF(robot=deepcopy(self.robot), build_scene_graph=False, load_meshes=False)` regardless of `**kwargs`.
- For every extracted partition, the root copy removes the extracted internal joints and links, then removes the single connecting joint whose child is the extracted root link if such a joint remains.
- After all pruning, the root result is inserted at index `0` as `URDF(robot=root_copy.robot, **kwargs)`. The extracted partitions are also wrapped as `URDF(robot=extracted_robot, **kwargs)`, so constructor options such as scene-building or mesh-loading flags affect only the returned wrappers, not the temporary pruning copy.

**Preconditions and failure mode:**
- `split_along_joints` is a visual-scene-graph consumer. Use a source `URDF` constructed or loaded with `build_scene_graph=True`.
- The method does not fall back to the collision scene and does not raise a custom friendly exception when the visual scene is absent; with `self._scene is None`, normal attribute access failures occur.
- Because transforms are read from the source visual scene at call time, previous `update_cfg(...)` calls can affect the returned partition transforms.

### Component: Related inspection display behavior

`URDF.show(collision_geometry=False, callback=None)` is the interactive scene-inspection endpoint. Its exact scene-availability errors are documented with scene construction and CLI behavior; for this ability, the important distinction is that `show` performs friendly scene checks, while `split_along_joints` directly requires an existing visual scene graph.

## Interactive visualization CLI

This ability provides the package’s shell-facing URDF viewer: it parses CLI-style arguments, loads a `URDF`, optionally applies an explicit joint configuration, optionally animates actuated joints, and then delegates rendering to the `trimesh`-backed `URDF.show(...)` workflow.

### Component: CLI surface and public entry points

#### Function: `yourdfpy.viz.main`

**Import Path**: `from yourdfpy.viz import main`

**Signature:**
```python
def main(args: list[str]) -> None: ...
```

**Parameters:**
- `args`: a list of command-line argument strings in the same style as `sys.argv[1:]`. `main` parses this list itself; callers should not pass an `argparse.Namespace`.

**Behavior:**
- Parses `args` using an `argparse.ArgumentParser` whose description is exactly `"Visualize a URDF model."`.
- Configures basic logging from the parsed verbosity flag.
- Loads the requested URDF file.
- If `--configuration` is present, forwards the parsed float list directly to `urdf_model.update_cfg(...)` before opening the viewer.
- If `--animate` is present, creates a viewer callback for a fixed `6.0` second animation loop; otherwise the callback passed to `show` is `None`.
- Calls `urdf_model.show(collision_geometry=args.collision, callback=callback)` as the final action.

**Raises / exits:**
- `main` does not catch or translate exceptions from argument parsing, `URDF.load`, `URDF.update_cfg`, or `URDF.show`; those exceptions, including `argparse`’s `SystemExit` for `--help`, `--version`, or parse errors, propagate normally.

#### Console script: `yourdfpy`

**Entry Point**: `yourdfpy = yourdfpy.viz:run`

**Signature:**
```python
def run() -> None: ...
```

`run()` is the installed console-script wrapper. It calls `main(sys.argv[1:])` and returns whatever `main` returns.

### Component: Accepted command-line arguments

The CLI accepts these arguments and parser-visible strings:

- Positional `input`: required URDF filename. Its help text is exactly `"URDF file name."`.
- `-c`, `--configuration`: one or more floats (`nargs="+"`, `type=float`) stored as `configuration`; help text `"Configuration of the visualized URDF model."`.
- `--collision`: boolean flag stored as `collision`; help text `"Use collision geometry for the visualized URDF model."`.
- `--animate`: boolean flag stored as `animate`; help text `"Animate model by interpolating through all actuated joint limits."`.
- `-v`, `--verbose`: stores `logging.INFO` in `loglevel`; help text `"set loglevel to INFO"`.
- `-vv`, `--very-verbose`: stores `logging.DEBUG` in `loglevel`; help text `"set loglevel to DEBUG"`.
- `--version`: uses `argparse`’s version action and prints `yourdfpy {__version__}` where `__version__` is imported from the package.

If no verbosity flag is used, `loglevel` remains `None`. Logging is configured to stream to `sys.stdout` with format `"[%(asctime)s] %(levelname)s:%(name)s:%(message)s"` and date format `"%Y-%m-%d %H:%M:%S"`.

### Component: Load, configuration, and viewer flow

`main` uses the public `URDF` API but does not wrap it with CLI-specific error handling.

- Normal mode loads with `URDF.load(args.input)`.
- Collision mode loads with `URDF.load(args.input, build_collision_scene_graph=True, load_collision_meshes=True)`. It does not disable the default visual scene build; unspecified `URDF.load` defaults still apply.
- A parsed `--configuration` sequence is passed unchanged as a list of floats to `update_cfg`. Dimensionality and type validation are handled by `URDF.update_cfg`.
- The final viewer call always passes `collision_geometry=args.collision` and the computed callback value (`None` unless animation was requested).

For complete contracts of `URDF.load`, `URDF.update_cfg`, and `URDF.show`, use the loading, kinematics, and scene-viewing sections; the CLI depends on their existing exception messages and scene availability rules.

### Component: Animation behavior

Animation is a supporting behavior of `main`, not a separate command-line mode with its own public API. When `--animate` is supplied:

- The loop duration is fixed at `6.0` seconds.
- A trajectory is precomputed from the loaded model’s `actuated_joint_names`, `joint_map`, joint `type`, and joint limits.
- Continuous actuated joints sweep through `0.0 -> pi -> 2*pi` over the loop.
- Other actuated joints sweep `lower -> upper -> lower`; missing lower or upper limits fall back to `-np.pi` and `+np.pi` respectively.
- The trajectory is sampled at a 100 Hz-style frame rate and the viewer callback applies a dictionary configuration `{joint_name: sampled_value}` through `urdf_model.update_cfg(configuration=...)`.
- If the model has no actuated joints, the generated trajectory/configuration is empty; animation still installs a callback and updates the model with an empty configuration dictionary rather than raising a special CLI error.

The callback is constructed so that the viewer supplies only its scene argument at display time; the loaded `urdf_model`, the fixed loop time, and the precomputed trajectory are already bound before `URDF.show(...)` is called.

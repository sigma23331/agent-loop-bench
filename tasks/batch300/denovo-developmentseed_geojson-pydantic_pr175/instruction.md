Implement the Python repository from scratch in `/workspace/geojson-pydantic` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`geojson-pydantic` is a typed Python library for working with GeoJSON documents through Pydantic models. It targets the RFC 7946 GeoJSON data model and gives applications a structured way to create, validate, and serialize geographic data such as geometries, features, and feature collections without treating them as untyped dictionaries.

The repository is centered on a Python API rather than a CLI or service. Its public interface exposes concrete models for the standard GeoJSON geometry types, generic `Feature` and `FeatureCollection` containers, and shared base behavior for GeoJSON-specific serialization rules such as `bbox` handling and `__geo_interface__` export. In practice, the library is used anywhere Python code needs validated GeoJSON inputs and outputs, including typed property payloads and geometry objects supplied either as raw mappings or via the `__geo_interface__` protocol.

Major workflows in the library include:
- **GeoJSON validation and construction** for `Point`, `LineString`, `Polygon`, multi-geometries, `GeometryCollection`, `Feature`, and `FeatureCollection` objects.
- **Coordinate and topology enforcement** through typed coordinate arrays, bounding-box validation, polygon ring closure checks, and dimensionality checks for 2D and 3D data.
- **Interchange and serialization** via Pydantic model validation, JSON-friendly output that omits spec-disallowed null fields, and `__geo_interface__` compatibility.
- **Geometry inspection and conversion** through helpers such as WKT export, Z-dimension detection, geometry parsing by GeoJSON `type`, and polygon creation from bounds.

Overall, the package serves as a GeoJSON schema layer for Python applications that want stronger guarantees around geospatial data correctness while staying close to standard GeoJSON structures.

## GeoJSON base model serialization

This ability defines the shared Pydantic base behavior for GeoJSON objects: optional `bbox` validation, GeoJSON-compatible JSON-mode serialization, and plain-dictionary export through the `__geo_interface__` protocol.

### Component: Shared GeoJSON base model

**Import Path**: `from geojson_pydantic.base import _GeoJsonBase`

`geojson_pydantic.base._GeoJsonBase` is a base class, not a package-root export; use the `geojson_pydantic.base` import form when referencing it directly.

#### Class: `geojson_pydantic.base._GeoJsonBase`

**Signature:**
```python
class _GeoJsonBase(BaseModel):
    bbox: Optional[BBox] = None
    __geojson_exclude_if_none__: Set[str] = {"bbox"}
```

**Fields and class attributes:**
- `bbox`: optional GeoJSON bounding box. Valid values are `None`, a 2D box with four numeric values `(minx, miny, maxx, maxy)`, or a 3D box with six numeric values `(minx, miny, minz, maxx, maxy, maxz)`. Validated values are stored using Pydantic’s normalized numeric tuple representation.
- `__geojson_exclude_if_none__`: a class-level set of serialized field names that are omitted only from JSON-mode output when their current value is `None`. The base value is `{"bbox"}`. Subclasses may define their own set; for example, Feature serialization uses `{"bbox", "id"}` so a null feature id is omitted in JSON mode without globally dropping every null field.

**BBox validation contract:**
- `bbox=None` is accepted unchanged.
- Wrong bbox lengths or non-numeric bbox members raise `pydantic.ValidationError` during model construction; validation should not leak a raw `TypeError` for malformed bbox contents.
- X ordering is the only ordering issue that warns instead of failing. If `minx > maxx`, construction still succeeds and emits `UserWarning` with this exact message template, using the validated numeric values:
  ```text
  BBOX crossing the Antimeridian line, Min X (<minx>) > Max X (<maxx>).
  ```
  Example values such as `(100, 0, 0, 0)` produce `BBOX crossing the Antimeridian line, Min X (100.0) > Max X (0.0).`.
- Y ordering is strict. If `miny > maxy`, construction raises a `pydantic.ValidationError` wrapping a `ValueError` whose fragment is:
  ```text
  Min Y (<miny>) must be <= Max Y (<maxy>).
  ```
- For 3D bboxes, Z ordering is also strict. If `minz > maxz`, the error fragment is:
  ```text
  Min Z (<minz>) must be <= Max Z (<maxz>).
  ```
- If more than one strict ordering error is present, the fragments are combined into a single `ValueError` message with one space between fragments and this prefix:
  ```text
  Invalid BBox. Error(s):
  ```
  For example, a 3D bbox with both invalid Y and invalid Z order reports:
  ```text
  Invalid BBox. Error(s): Min Y (100.0) must be <= Max Y (0.0). Min Z (100.0) must be <= Max Z (0.0).
  ```
- These same bbox rules apply when `_GeoJsonBase` is subclassed and when an `_GeoJsonBase`-typed field is validated as part of another Pydantic model.

**Serialization contract:**
- `model_dump()` uses normal Python-mode Pydantic serialization and keeps configured optional fields even when they are `None`:
  ```python
  _GeoJsonBase().model_dump() == {"bbox": None}
  ```
- `model_dump(mode="json")` returns JSON-compatible Python containers and omits fields listed in `__geojson_exclude_if_none__` only when those fields are present in the serialized output with value `None`:
  ```python
  _GeoJsonBase().model_dump(mode="json") == {}
  ```
- `model_dump_json()` follows the same JSON-mode omission rule and returns a JSON string:
  ```python
  _GeoJsonBase().model_dump_json() == "{}"
  ```
- Present bbox values are preserved in all modes. Python-mode dumps keep tuple form, while JSON-mode dumps use JSON-compatible arrays, e.g. `_GeoJsonBase(bbox=(0, 0, 0, 0)).model_dump(mode="json") == {"bbox": [0.0, 0.0, 0.0, 0.0]}` and `model_dump_json()` emits `{"bbox":[0.0,0.0,0.0,0.0]}`.
- Normal Pydantic dump options still apply. Options such as `include`, `exclude`, `by_alias`, `exclude_none`, and `indent` must continue to shape the output; after that normal serialization, the GeoJSON-specific rule removes only configured `None` fields in JSON mode. Thus excluding `bbox` removes it, including a present `bbox` keeps it, and including a configured field whose value is `None` in JSON mode still results in omission.
- Serialization is based on current field values. If `bbox` is later assigned `None`, Python-mode dumps include `{"bbox": None}` and JSON-mode dumps omit it.
- Nested GeoJSON models are serialized recursively in JSON mode, so each nested object applies its own omission set independently. A parent may omit its own null `bbox` while preserving a nested geometry’s present `bbox`, or vice versa.

#### Property: `geojson_pydantic.base._GeoJsonBase.__geo_interface__`

**Signature:**
```python
@property
def __geo_interface__(self) -> Dict[str, Any]: ...
```

**Returns:**
- A plain `dict`, not a model instance and not a JSON string.
- The returned value is equivalent to `self.model_dump(mode="json")`.

**Behavior:**
- Because `geojson_pydantic.base._GeoJsonBase.__geo_interface__` uses JSON-mode dumping, absent configured fields such as `bbox=None` are omitted from the returned dictionary.
- Present bbox values are included as JSON-compatible lists.
- Subclasses inherit this protocol. Nested features, geometries, geometry collections, and feature collections therefore expose recursive GeoJSON-compatible dictionaries, with null-field omission applied independently at every `_GeoJsonBase` level.

## Coordinate and bbox type validation

This ability defines the low-level coordinate and bounding-box schemas used by the GeoJSON models: runtime position tuple types, typing aliases for nested coordinate arrays, and the shared `bbox` validation behavior exposed through `_GeoJsonBase` and its geometry/feature subclasses.

### Component: Position runtime types

**Import Path**: `from geojson_pydantic.types import Position2D, Position3D`

#### `Position2D`

**Signature:**
```python
Position2D = NamedTuple("Position2D", [("longitude", float), ("latitude", float)])
```

`Position2D` is a real `NamedTuple` class for two-coordinate positions. It can be constructed positionally or with `longitude=` and `latitude=` keyword arguments:

```python
Position2D(1, 2)
Position2D(longitude=1, latitude=2)
```

It behaves as a tuple: index `0` is longitude, index `1` is latitude, and equality with the equivalent plain 2-tuple is supported. Direct construction does not perform Pydantic validation by itself; validation/coercion happens when the type is used inside a Pydantic model field.

#### `Position3D`

**Signature:**
```python
Position3D = NamedTuple(
    "Position3D", [("longitude", float), ("latitude", float), ("altitude", float)]
)
```

`Position3D` is the corresponding three-coordinate `NamedTuple`. It supports positional construction and `longitude=`, `latitude=`, `altitude=` keyword construction. It exposes tuple indexes `0`, `1`, and `2`, named attributes `.longitude`, `.latitude`, and `.altitude`, and compares equal to an equivalent plain 3-tuple.

### Component: Coordinate and bbox type aliases

These names live in `geojson_pydantic.types`. They are public module-level aliases, not package-root exports: `geojson_pydantic.__all__` does not include `BBox`, `Position2D`, `Position3D`, `Position`, `LineStringCoords`, `LinearRing`, `MultiPointCoords`, `MultiLineStringCoords`, `PolygonCoords`, or `MultiPolygonCoords`.

**Public module import form:**
```python
from geojson_pydantic.types import (
    BBox,
    Position,
    LineStringCoords,
    LinearRing,
    MultiPointCoords,
    MultiLineStringCoords,
    PolygonCoords,
    MultiPolygonCoords,
)
```

**Alias schemas:**
```python
BBox = Union[
    Tuple[float, float, float, float],
    Tuple[float, float, float, float, float, float],
]
Position = Union[Position2D, Position3D]
LineStringCoords = Annotated[List[Position], Field(min_length=2)]
LinearRing = Annotated[List[Position], Field(min_length=4)]
MultiPointCoords = List[Position]
MultiLineStringCoords = List[LineStringCoords]
PolygonCoords = List[LinearRing]
MultiPolygonCoords = List[PolygonCoords]
```

`Position`, `BBox`, and the coordinate-array names are typing/Pydantic schemas rather than rich runtime model classes. When used as Pydantic field types, they enforce coordinate arity and list length constraints:

- `Position` accepts exactly 2 or 3 numeric ordinates and normalizes them to `Position2D` or `Position3D` instances.
- Numeric integers are valid for float-typed coordinates and are accepted by model validation; non-numeric values, `None`, one-element positions, and four-or-more-element positions fail validation.
- `LineStringCoords` requires at least two positions.
- `LinearRing` requires at least four positions. Ring closure is not part of this alias; polygon and multipolygon model validation enforces first/last coordinate equality separately.
- `MultiPointCoords`, `MultiLineStringCoords`, `PolygonCoords`, and `MultiPolygonCoords` define the required nesting structure. Empty top-level coordinate arrays are allowed where the consuming geometry model allows them, such as `MultiPoint`, `MultiLineString`, `Polygon`, and `MultiPolygon`.

### Component: Shared bbox behavior on GeoJSON models

**Import Path**: `from geojson_pydantic.base import _GeoJsonBase`

#### Class field: `_GeoJsonBase.bbox`

**Relevant class signature:**
```python
class _GeoJsonBase(BaseModel):
    bbox: Optional[BBox] = None
```

All geometry, feature, feature-collection, and geometry-collection models inherit this optional `bbox` field. A bbox may be omitted or set to `None`; when provided, it must validate as either:

- 2D: `(minx, miny, maxx, maxy)`
- 3D: `(minx, miny, minz, maxx, maxy, maxz)`

Pydantic accepts tuple input and list-like input for `bbox`. Because the field schema is tuple-based, successful validation stores the value as a tuple in Python mode, with numeric members normalized as floats. JSON-mode serialization emits arrays.

Examples of the observable normalization contract:

- `_GeoJsonBase(bbox=[0, 0, 0, 0]).bbox == (0.0, 0.0, 0.0, 0.0)`
- `_GeoJsonBase(bbox=[0, 0, 0, 0]).model_dump() == {"bbox": (0.0, 0.0, 0.0, 0.0)}`
- `_GeoJsonBase(bbox=[0, 0, 0, 0]).model_dump(mode="json") == {"bbox": [0.0, 0.0, 0.0, 0.0]}`
- `_GeoJsonBase(bbox=[0, 0, 0, 0]).model_dump_json() == '{"bbox":[0.0,0.0,0.0,0.0]}'`

#### Bbox ordering and error contract

After tuple length and member types are validated, bbox ordering is checked as follows:

- X ordering is relaxed to support antimeridian-crossing bboxes. If `minx > maxx`, model creation succeeds and emits a `UserWarning` with this exact message template after numeric normalization:
  ```text
  BBOX crossing the Antimeridian line, Min X (<minx>) > Max X (<maxx>).
  ```
  For example, `(100, 0, 0, 0)` warns with:
  ```text
  BBOX crossing the Antimeridian line, Min X (100.0) > Max X (0.0).
  ```
- Y ordering is strict. If `miny > maxy`, validation raises `ValueError` with the underlying message:
  ```text
  Invalid BBox. Error(s): Min Y (100.0) must be <= Max Y (0.0).
  ```
- Z ordering is strict for 3D bboxes. If `minz > maxz`, validation raises `ValueError` with the underlying message:
  ```text
  Invalid BBox. Error(s): Min Z (100.0) must be <= Max Z (0.0).
  ```
- If both Y and Z ordering fail, the messages are joined after the same prefix, preserving Y before Z:
  ```text
  Invalid BBox. Error(s): Min Y (100.0) must be <= Max Y (0.0). Min Z (100.0) must be <= Max Z (0.0).
  ```

Callers constructing `_GeoJsonBase` or subclasses observe those failures as `pydantic.ValidationError`; in `ValidationError.errors()`, Pydantic prefixes the message with `Value error, ` while the wrapped `ValueError` retains the `Invalid BBox. Error(s): ...` text.

### Component: Cross-feature use by geometry coordinate fields

The geometry models consume these schemas for their `coordinates` fields: point-like models use `Position`, line-like models use `LineStringCoords`/`MultiLineStringCoords`, and polygon-like models use `LinearRing`, `PolygonCoords`, and `MultiPolygonCoords`. This is the validation boundary where list inputs such as `[0, 0]` become position tuples, invalid coordinate arities become `pydantic.ValidationError`, and minimum line/ring lengths are enforced.

The aliases only define shape and numeric typing. Higher-level geometry rules, such as closed polygon rings and dimensionality helpers like `has_z`, are enforced by the geometry models that use these aliases rather than by the aliases themselves.

## Core geometry models

This ability defines the core non-collection geometry models for GeoJSON point and line data: `geojson_pydantic.geometries.Point`, `geojson_pydantic.geometries.MultiPoint`, `geojson_pydantic.geometries.LineString`, and `geojson_pydantic.geometries.MultiLineString`. Polygon and multipolygon models are part of the same module family but their ring/topology-specific contracts are documented in the polygon helper section.

### Component: Shared public contract for point and line geometries

All four classes are Pydantic models with required `type` and `coordinates` fields plus inherited optional `bbox: Optional[BBox] = None`. The current model fields do **not** provide a default for `type`: construction must pass the exact GeoJSON literal, e.g. `Point(type="Point", coordinates=(0, 0))`; omitting `type` raises `pydantic.ValidationError`.

**Primary Import Path**: `from geojson_pydantic.geometries import Point, MultiPoint, LineString, MultiLineString`
**Additional public import form**: `from geojson_pydantic import Point, MultiPoint, LineString, MultiLineString`

Shared behavior:
- `model_json_schema()` must succeed for each class, and `model_json_schema(mode="validation") == model_json_schema(mode="serialization")`.
- Invalid field values, invalid coordinate arity, wrong container shape, or an incorrect `type` literal raise `pydantic.ValidationError`; these models do not expose custom exception types for coordinate validation.
- Coordinates are validated through the shared coordinate aliases: accepted positions have exactly 2 or 3 numeric ordinates under normal Pydantic float parsing, and validated positions behave tuple-like with float members. Nested coordinate arrays keep their list nesting while positions normalize to tuple-like position objects.
- Mixed 2D and 3D positions are accepted inside `MultiPoint`, `LineString`, and `MultiLineString`; a single 3D position makes `has_z` true.
- Each instance exposes `.wkt: str`. If `has_z` is true, the WKT type includes ` Z ` and 2D positions in the same geometry are represented with a trailing `0.0` Z value.
- Inherited GeoJSON serialization is unchanged from the shared base: `model_dump()` includes `bbox` even when it is `None`; `model_dump(mode="json")`, `model_dump_json()`, and `__geo_interface__` omit `bbox` when it is `None` and preserve it when present.

### Component: `Point`

**Import Path**: `from geojson_pydantic.geometries import Point` (primary); also `from geojson_pydantic import Point`

```python
Point(*, type: Literal["Point"], coordinates: Position, bbox: Optional[BBox] = None)
```

`geojson_pydantic.geometries.Point` models a GeoJSON Point. `coordinates` must be one 2D or 3D position; empty coordinates, lists with zero elements, one ordinate, four ordinates, `None`, or non-position values are invalid.

**Property:** `geojson_pydantic.geometries.Point.has_z -> bool`
- Arity-based on the validated coordinate tuple: returns `True` for exactly three ordinates and `False` for exactly two.
- This result controls WKT dimensionality.

**WKT:** `.wkt` returns `POINT (x y)` for 2D points and `POINT Z (x y z)` for 3D points. A valid `Point` cannot be constructed with empty coordinates, so normal construction does not produce `POINT EMPTY`.

### Component: `MultiPoint`

**Import Path**: `from geojson_pydantic.geometries import MultiPoint` (primary); also `from geojson_pydantic import MultiPoint`

```python
MultiPoint(*, type: Literal["MultiPoint"], coordinates: MultiPointCoords, bbox: Optional[BBox] = None)
```

`geojson_pydantic.geometries.MultiPoint` models a GeoJSON MultiPoint. `coordinates` is a list of 2D or 3D positions. An empty list is valid; `coordinates=None` is invalid. Member positions with invalid arity or unparseable ordinates raise `pydantic.ValidationError`.

**Property:** `geojson_pydantic.geometries.MultiPoint.has_z -> bool`
- Returns `True` if any contained position has three ordinates.
- Returns `False` when all contained positions are 2D, including the empty list.

**WKT:** Non-empty output uses point parentheses, e.g. `MULTIPOINT ((0.0 0.0), (1.0 1.0))`. Empty coordinates produce exactly `MULTIPOINT EMPTY`. If any point is 3D, output uses `MULTIPOINT Z (...)` and 2D positions are padded with `0.0`.

### Component: `LineString`

**Import Path**: `from geojson_pydantic.geometries import LineString` (primary); also `from geojson_pydantic import LineString`

```python
LineString(*, type: Literal["LineString"], coordinates: LineStringCoords, bbox: Optional[BBox] = None)
```

`geojson_pydantic.geometries.LineString` models a GeoJSON LineString. `coordinates` must be a list containing at least two valid 2D or 3D positions. Empty lists, a single position, `None`, non-list inputs, or invalid member positions raise `pydantic.ValidationError`.

**Property:** `geojson_pydantic.geometries.LineString.has_z -> bool`
- Returns `True` if any vertex has three ordinates.
- Returns `False` only when every vertex is 2D.
- Mixed 2D/3D vertices are valid and make the line Z-enabled.

**WKT:** `.wkt` returns `LINESTRING (...)` or `LINESTRING Z (...)`. Because valid construction requires at least two positions, normal construction does not produce `LINESTRING EMPTY`.

### Component: `MultiLineString`

**Import Path**: `from geojson_pydantic.geometries import MultiLineString` (primary); also `from geojson_pydantic import MultiLineString`

```python
MultiLineString(*, type: Literal["MultiLineString"], coordinates: MultiLineStringCoords, bbox: Optional[BBox] = None)
```

`geojson_pydantic.geometries.MultiLineString` models a GeoJSON MultiLineString. `coordinates` is a list of LineString coordinate arrays. The top-level list may be empty, but every contained line must have at least two valid positions; `[[]]`, `[[single_position]]`, `[None]`, non-coordinate strings, or `coordinates=None` are invalid.

**Property:** `geojson_pydantic.geometries.MultiLineString.has_z -> bool`
- Returns `True` if any position in any contained line has three ordinates.
- Returns `False` when every position is 2D, including the empty top-level list.
- Mixed 2D/3D lines are valid and make the whole geometry Z-enabled.

**WKT:** Non-empty output uses nested line parentheses, e.g. `MULTILINESTRING ((0.0 0.0, 1.0 1.0))`. Empty top-level coordinates produce exactly `MULTILINESTRING EMPTY`. If any coordinate is 3D, output uses `MULTILINESTRING Z (...)` and 2D positions are padded with `0.0`.

### Component: Discriminated geometry use

When these models are used through the package’s generic geometry validation, the GeoJSON `type` string is the discriminator and must match the concrete model exactly: `"Point"`, `"MultiPoint"`, `"LineString"`, or `"MultiLineString"`. Coordinate shape enforcement comes from the shared `Position`, `MultiPointCoords`, `LineStringCoords`, and `MultiLineStringCoords` schemas; polygon ring closure and collection rules are separate contracts documented with those components.

## Polygon topology helpers

This ability covers polygon-specific behavior in `geojson_pydantic.geometries`: closed-ring validation for `Polygon` and `MultiPolygon`, access to exterior and interior polygon rings, Z-dimensionality detection, and rectangular polygon construction from bounds.

### Component: `Polygon` ring access and construction

**Import Path**: primary/tested form `from geojson_pydantic.geometries import Polygon`; public package-root re-export `from geojson_pydantic import Polygon` is also supported.

#### Class: `geojson_pydantic.geometries.Polygon`

**Signature / model fields:**
```python
class Polygon(_GeometryBase):
    type: Literal["Polygon"]
    coordinates: PolygonCoords
    bbox: Optional[BBox] = None  # inherited
```

**Construction contract:**
- `type` is required and must validate as the exact literal string `"Polygon"`; any other geometry type raises `pydantic.ValidationError`.
- `coordinates` is required and follows `PolygonCoords = List[LinearRing]`, where each `LinearRing` is a list of at least four 2D or 3D positions.
- The top-level polygon coordinate list may be empty (`coordinates=[]`). Individual rings, when present, must still satisfy the linear-ring length and position-shape constraints.
- During coordinate validation, every ring must already be closed: the last position must equal the first position. Unclosed rings are rejected, not auto-closed or normalized. The validation error wraps a `ValueError` with the exact message `All linear rings have the same start and end coordinates`.
- As a geometry model, `Polygon` also inherits the shared optional `bbox`, `__geo_interface__`, `model_dump`/JSON serialization, and WKT behavior. Empty polygon coordinates produce WKT ending in `" EMPTY"` (`"POLYGON EMPTY"`).

#### Property: `geojson_pydantic.geometries.Polygon.exterior`

**Signature:**
```python
@property
def exterior(self) -> Union[LinearRing, None]: ...
```

**Returns:** the first ring in `self.coordinates` when the polygon has at least one ring; otherwise `None` for `coordinates=[]`.

#### Property: `geojson_pydantic.geometries.Polygon.interiors`

**Signature:**
```python
@property
def interiors(self) -> Iterator[LinearRing]: ...
```

**Returns:** a fresh iterator over all rings after the exterior ring, preserving order. For any polygon, `list(polygon.interiors) == polygon.coordinates[1:]`; polygons with no holes and empty polygons yield an empty iterator.

#### Property: `geojson_pydantic.geometries.Polygon.has_z`

**Signature:**
```python
@property
def has_z(self) -> bool: ...
```

**Returns:** `True` if any position in any ring has three ordinates; `False` if all positions are 2D or if `coordinates=[]`. Mixed 2D/3D rings are valid, and one 3D position makes the whole polygon report `True`. This property controls whether shared WKT output uses `POLYGON Z ...` versus `POLYGON ...`.

#### Class method: `geojson_pydantic.geometries.Polygon.from_bounds`

**Signature:**
```python
@classmethod
def from_bounds(cls, xmin: float, ymin: float, xmax: float, ymax: float) -> "Polygon": ...
```

**Returns:** a fully validated `Polygon` instance with `type="Polygon"` and exactly one closed exterior ring in this required order:
```python
[[(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax), (xmin, ymin)]]
```

`geojson_pydantic.geometries.Polygon.from_bounds` is a rectangle convenience constructor, not a bbox validator: it does not add separate min/max ordering checks or antimeridian warnings beyond the normal `Polygon` model validation applied to the constructed coordinates.

### Component: `MultiPolygon` topology validation and Z detection

**Import Path**: primary/tested form `from geojson_pydantic.geometries import MultiPolygon`; public package-root re-export `from geojson_pydantic import MultiPolygon` is also supported.

#### Class: `geojson_pydantic.geometries.MultiPolygon`

**Signature / model fields:**
```python
class MultiPolygon(_GeometryBase):
    type: Literal["MultiPolygon"]
    coordinates: MultiPolygonCoords
    bbox: Optional[BBox] = None  # inherited
```

**Construction contract:**
- `type` is required and must validate as the exact literal string `"MultiPolygon"`; any other geometry type raises `pydantic.ValidationError`.
- `coordinates` is required and follows `MultiPolygonCoords = List[PolygonCoords]`, i.e. a list of polygons, each polygon being a list of linear rings.
- The top-level multipolygon list may be empty (`coordinates=[]`). Member polygons may also have the same top-level shape as `PolygonCoords`, but any ring that is present must satisfy the linear-ring length and position-shape constraints.
- Every ring in every member polygon must be closed by strict first/last coordinate equality. Invalid rings are rejected, not repaired. The validation error wraps a `ValueError` with the exact message `All linear rings have the same start and end coordinates`.
- `MultiPolygon` inherits the same shared geometry/base behavior as other geometry models, including optional `bbox`, `__geo_interface__`, GeoJSON-aware serialization, and WKT output. Empty multipolygon coordinates produce WKT ending in `" EMPTY"` (`"MULTIPOLYGON EMPTY"`).

#### Property: `geojson_pydantic.geometries.MultiPolygon.has_z`

**Signature:**
```python
@property
def has_z(self) -> bool: ...
```

**Returns:** `True` if any coordinate in any ring of any member polygon has three ordinates; otherwise `False`. Empty `coordinates=[]` returns `False`. Mixed 2D/3D nested coordinates are accepted, and a single 3D position anywhere in the multipolygon makes `geojson_pydantic.geometries.MultiPolygon.has_z` return `True`; this drives `MULTIPOLYGON Z ...` WKT generation.

### Component: Minimal coordinate-schema dependency

The topology helpers layer closure checks on top of the shared coordinate aliases from `geojson_pydantic.types`: `LinearRing` enforces at least four positions per ring, `PolygonCoords` permits an empty list of rings, and `MultiPolygonCoords` permits an empty list of polygons. Position arity and numeric validation occur through those shared coordinate types before polygon-specific closure rejection is applied.

## Geometry collections

`geojson_pydantic` represents GeoJSON `GeometryCollection` objects as validated Pydantic containers over the package’s geometry union. A collection accepts concrete geometry instances or GeoJSON-like geometry mappings, provides explicit member-iteration and length helpers, detects collection Z dimensionality, and emits collection-level WKT while preserving member order.

### Component: `GeometryCollection` public model

#### Class: `geojson_pydantic.geometries.GeometryCollection`

**Import Path**: canonical: `from geojson_pydantic.geometries import GeometryCollection`; also re-exported from the package root as `from geojson_pydantic import GeometryCollection` / `geojson_pydantic.GeometryCollection`.

**Signature:**
```python
class GeometryCollection(_GeoJsonBase):
    type: Literal["GeometryCollection"]
    geometries: List[Geometry]

    def iter(self) -> Iterator[Geometry]: ...

    @property
    def length(self) -> int: ...

    @property
    def has_z(self) -> bool: ...

    @property
    def wkt(self) -> str: ...
```

**Fields and construction contract:**
- `type` is required and must be exactly the literal string `"GeometryCollection"`; other values fail normal Pydantic validation.
- `geometries` is required and is a list of the package `Geometry` discriminated union. Items may be already-validated geometry models or dictionaries that validate by their GeoJSON `type` field into `Point`, `MultiPoint`, `LineString`, `MultiLineString`, `Polygon`, `MultiPolygon`, or recursively into `GeometryCollection`.
- `bbox` is inherited from `_GeoJsonBase` and follows the shared optional bounding-box validation and serialization rules.
- `GeometryCollection.model_json_schema()` must succeed; validation and serialization schemas are expected to be equivalent for this class.

**Validation outcomes:**
- Empty collections are valid.
- Nested `GeometryCollection` members are valid but emit a `UserWarning` with the exact message `GeometryCollection should not be used for nested GeometryCollections.`
- A one-member collection is valid but emits a `UserWarning` with the exact message `GeometryCollection should not be used for single geometries.`
- A homogeneous collection is valid but emits a `UserWarning` with the exact message `GeometryCollection should not be used for homogeneous collections.` Homogeneity is determined by the set of member `type` values having size `1`, so a one-member collection also emits the homogeneous-collection warning. An empty collection does not emit this homogeneous warning.
- Mixed Z dimensionality is invalid: if some members have `has_z == True` and others have `has_z == False`, construction raises a Pydantic `ValidationError` wrapping `ValueError("GeometryCollection cannot have mixed Z dimensionality.")`. Discouraged single, nested, or homogeneous patterns are warn-only conditions, not validation failures.

**Serialization notes:**
- `model_dump()` includes `bbox` keys even when their value is `None`, including on nested geometries.
- `model_dump(mode="json")`, `model_dump_json()`, and `__geo_interface__` apply `_GeoJsonBase` JSON omission recursively: the collection’s own `bbox=None` is omitted, and each contained geometry independently omits or preserves its own `bbox` depending on whether that nested value is `None`.
- `geojson_pydantic.__all__` includes `"GeometryCollection"` as a public package export.

### Component: Collection access helpers

#### Method: `geojson_pydantic.geometries.GeometryCollection.iter`

**Signature:**
```python
def iter(self) -> Iterator[Geometry]: ...
```

**Returns:** an iterator over `self.geometries` in stored order. This is the geometry-member iterator helper; it returns the contained geometry objects, not field/value pairs.

**Behavior:** `len(list(gc.iter()))` matches `gc.length`, and items yielded from `.iter()` are the same validated objects available through `gc.geometries[index]`.

#### Property: `geojson_pydantic.geometries.GeometryCollection.length`

**Signature:**
```python
@property
def length(self) -> int: ...
```

**Returns:** `len(self.geometries)` as an `int`.

**Iteration nuance:** `iter(gc)` still follows normal Pydantic model iteration and yields model field pairs such as `("bbox", ...)`, `("type", ...)`, and `("geometries", ...)`. Use `gc.iter()` when the desired iteration target is the collection’s geometry members.

### Component: Dimensionality and WKT export

#### Property: `geojson_pydantic.geometries.GeometryCollection.has_z`

**Signature:**
```python
@property
def has_z(self) -> bool: ...
```

**Returns:** `True` if any contained geometry reports `geom.has_z`; otherwise `False`. Because mixed 2D/3D member sets are rejected during validation, a valid non-empty collection is dimensionally consistent, while an empty collection returns `False`.

#### Property: `geojson_pydantic.geometries.GeometryCollection.wkt`

**Signature:**
```python
@property
def wkt(self) -> str: ...
```

**Returns:** a Well-Known Text string for the collection.

**WKT contract:**
- Empty collection: exactly `"GEOMETRYCOLLECTION EMPTY"`.
- Non-empty 2D collection: `"GEOMETRYCOLLECTION (" + member WKT strings joined by `", "` + ")"`.
- Non-empty 3D collection: the outer prefix is `"GEOMETRYCOLLECTION Z "`, and each member’s own `.wkt` string is embedded unchanged inside the parentheses, including its own type name and `Z` marker.
- Member order is the same as `self.geometries` order.
- Empty child geometries are allowed when the child geometry model allows them, and their own `... EMPTY` WKT appears unchanged inside a non-empty collection.

Representative outputs include:
- `GEOMETRYCOLLECTION (POINT (0.0 0.0))`
- `GEOMETRYCOLLECTION (POINT (0.0 0.0), MULTIPOINT ((0.0 0.0), (1.0 1.0)))`
- `GEOMETRYCOLLECTION (POLYGON EMPTY, MULTIPOLYGON (((0.0 0.0, 1.0 1.0, 2.0 2.0, 3.0 3.0, 0.0 0.0))))`
- `GEOMETRYCOLLECTION Z (POINT Z (0.0 0.0 0.0), LINESTRING Z (0.0 0.0 0.0, 1.0 1.0 1.0))`

The required public names for this ability are `geojson_pydantic.geometries.GeometryCollection`, `geojson_pydantic.geometries.GeometryCollection.has_z`, `geojson_pydantic.geometries.GeometryCollection.iter`, `geojson_pydantic.geometries.GeometryCollection.length`, and `geojson_pydantic.geometries.GeometryCollection.wkt`.

## Geometry parsing and conversion

This ability covers converting GeoJSON-like geometry payloads into the correct validated geometry model and exposing exact Well-Known Text (WKT) output from those models. It depends on the earlier `Geometry` discriminated union and on each concrete geometry class's `has_z` contract.

### Component: Generic geometry dispatch

**Import Path**: `from geojson_pydantic.geometries import parse_geometry_obj`

#### Function: `geojson_pydantic.geometries.parse_geometry_obj`

**Signature:**
```python
def parse_geometry_obj(obj: Any) -> Geometry: ...
```

**Parameters:**
- `obj`: a mapping-like object supporting membership checks and key lookup for `"type"` and the fields required by the selected geometry model.

**Behavior and returns:**
- Dispatches by exact GeoJSON `type` string and returns a validated member of `geojson_pydantic.geometries.Geometry`.
- Supported `type` values are exactly: `"Point"`, `"MultiPoint"`, `"LineString"`, `"MultiLineString"`, `"Polygon"`, `"MultiPolygon"`, and `"GeometryCollection"`.
- Returned objects are concrete model instances: `Point`, `MultiPoint`, `LineString`, `MultiLineString`, `Polygon`, `MultiPolygon`, or `GeometryCollection`.
- For `GeometryCollection`, nested entries in `geometries` are validated through the same geometry union, so members become concrete geometry instances rather than remaining raw dictionaries.

**Raises:**
- `ValueError("Missing 'type' field in geometry")` when `"type"` is absent.
- `ValueError(f"Unknown type: {obj['type']}")` when `"type"` is present but unsupported, including an empty string.
- `pydantic.ValidationError` when the `type` is recognized but the payload is invalid for that model.

The dispatcher is available from `geojson_pydantic.geometries`; concrete geometry classes are also re-exported from the package root, but `parse_geometry_obj` is not.

### Component: Shared WKT export for non-collection geometries

**Import Path**: `from geojson_pydantic.geometries import _GeometryBase`

#### Class/member: `geojson_pydantic.geometries._GeometryBase` and `geojson_pydantic.geometries._GeometryBase.wkt`

`geojson_pydantic.geometries._GeometryBase` is the shared base for coordinate-bearing non-collection geometries. It inherits the common GeoJSON base behavior, including `bbox` handling and JSON-mode serialization, but it is not a normal user construction target. Its relevant conversion contract is the inherited `.wkt` behavior on concrete subclasses.

**Signature:**
```python
@property
def wkt(self) -> str: ...
```

**General WKT rules:**
- The WKT keyword is derived from the instance's GeoJSON `type` value uppercased, not from the Python class name.
- If coordinates are empty, the result is `"<TYPE> EMPTY"`. This is observable for `MultiPoint`, `MultiLineString`, `Polygon`, and `MultiPolygon`; valid `Point` and `LineString` instances do not have empty coordinates.
- If `has_z` is false, output is `"<TYPE> (<coordinates>)"`.
- If `has_z` is true anywhere in the geometry, output is `"<TYPE> Z (<coordinates>)"`, and every 2D position in that same geometry is padded with a literal trailing `0.0` Z ordinate in WKT.
- Coordinate ordinates are rendered with the validated numeric values' normal string form, yielding strings such as `0.0`, `1.0`, and `2.1` for float-normalized values.
- Positions are joined with spaces; coordinate positions, rings, lines, and polygons are joined with comma plus space.

**Concrete WKT grouping:**
- `Point`: `POINT (x y)` or `POINT Z (x y z)`.
- `MultiPoint`: `MULTIPOINT ((x y), (x y))`; each point has its own parentheses.
- `LineString`: `LINESTRING (x y, x y)`.
- `MultiLineString`: `MULTILINESTRING ((line1 positions), (line2 positions))`.
- `Polygon`: `POLYGON ((ring1 positions), (ring2 positions))`; the first ring and each interior ring are parenthesized.
- `MultiPolygon`: `MULTIPOLYGON (((poly1 ring1), (poly1 ring2)), ((poly2 ring1)))`; each polygon wraps its rings, and each ring wraps its positions.

Examples of exact supported forms include `MULTIPOINT EMPTY`, `POLYGON Z ((0.0 0.0 0.0, 1.0 1.0 0.0, 0.0 0.0 0.0))`, and `MULTIPOLYGON (((0.0 0.0, 1.0 1.0, 0.0 0.0)))`, subject to the geometry models' normal coordinate validation rules.

### Component: Collection-aware WKT conversion

`GeometryCollection` does not inherit from `geojson_pydantic.geometries._GeometryBase`, but it participates in the same conversion workflow.

Its conversion-relevant WKT contract is:
- Empty collection: exactly `GEOMETRYCOLLECTION EMPTY`.
- Non-empty 2D collection: `GEOMETRYCOLLECTION (wkt1, wkt2, ...)`, where member WKT strings are joined by comma plus space.
- Non-empty 3D collection: `GEOMETRYCOLLECTION Z (wkt1, wkt2, ...)` when member WKT contains `Z`.
- Mixed 2D/3D `GeometryCollection` instances are rejected during validation with `ValueError("GeometryCollection cannot have mixed Z dimensionality.")` wrapped by Pydantic, keeping collection WKT dimensionally consistent.

The intended round-trip path is: parse a GeoJSON-like geometry mapping with `geojson_pydantic.geometries.parse_geometry_obj`, then read `.wkt` from the returned concrete geometry or collection.

## Typed feature models

`geojson_pydantic` represents GeoJSON Features with a generic Pydantic model that validates the required Feature members, parses geometry inputs into the package’s concrete geometry models, and optionally constrains both geometry and properties through type parameters.

### Component: Generic GeoJSON Feature container

**Import Path**: canonical `from geojson_pydantic.features import Feature`; also supported and exported at the package root as `from geojson_pydantic import Feature`.

#### Class: `geojson_pydantic.features.Feature`

**Signature:**
```python
class Feature(_GeoJsonBase, Generic[Geom, Props]):
    type: Literal["Feature"]
    geometry: Union[Geom, None] = Field(...)
    properties: Union[Props, None] = Field(...)
    id: Optional[Union[StrictInt, StrictStr]] = None
```

**Field contract:**
- `type` is required and must be exactly the literal string `"Feature"`.
- `geometry` is a required field, but its value may be `None`. When non-null, unparameterized `Feature` validates it against the full `geojson_pydantic.geometries.Geometry` union; specialized forms validate it against the selected geometry type.
- `properties` is a required field, but its value may be `None`. In unparameterized/default `Feature`, non-null values are validated as a plain `Dict[str, Any]`-style mapping and remain a `dict` on success.
- `id` is optional and defaults to `None`. Valid ids are strict strings or strict integers only; values such as `True` or `1.0` are rejected rather than coerced.
- `bbox` is inherited from `_GeoJsonBase` as an optional GeoJSON bounding box and follows the shared bbox validation rules.

**Default generic behavior:**
Unparameterized `Feature(...)` behaves as the public default Feature model: geometry is the package `Geometry` discriminated union and properties are a plain dictionary mapping. A raw GeoJSON-like geometry mapping such as `{"type": "Polygon", ...}` is parsed into the matching concrete geometry model instance, not left as a raw `dict`. For example, a valid polygon mapping becomes a `Polygon`, and a valid geometry-collection mapping becomes a `GeometryCollection` with its usual geometry behavior such as `.wkt`.

**Generic specialization behavior:**
- `Feature[Polygon, Dict]` accepts only polygon geometries and leaves valid properties as `dict`.
- `Feature[GeometryCollection, SomePropsModel]` parses geometry into `GeometryCollection` and properties into the supplied `pydantic.BaseModel` subclass.
- `Feature[Geometry, SomePropsModel]` allows any supported geometry while enforcing the structured properties model.
- Optional geometry can be expressed in the type parameter, for example `Feature[Optional[Point], Dict]`; the required `geometry` field may then be passed as `None`.

**Input normalization and validation:**
Before normal geometry validation, if the supplied geometry object exposes a `__geo_interface__` attribute, that GeoJSON-like mapping is used as the geometry input. Otherwise geometry values are validated directly by Pydantic against the selected geometry type or the default `Geometry` union.

Construction failures are observed as `pydantic.ValidationError`. This includes missing required fields (`type`, `geometry`, or `properties`), an incorrect Feature `type`, invalid geometry payloads, mismatched generic geometry types, invalid structured properties, invalid strict ids, and invalid bbox values. A bare string passed as default/untyped `properties` is invalid and raises `ValidationError`; valid object-like property mappings remain plain dictionaries. Bbox Y/Z ordering failures are surfaced through Pydantic validation, while antimeridian-crossing X bounds emit `UserWarning` according to the shared bbox contract.

Feature validation should keep errors focused on the relevant failing field; malformed geometry supplied inside a Feature should not produce a broad cascade of unrelated geometry-union errors.

**Serialization and protocol behavior:**
`Feature` inherits `__geo_interface__` from the shared GeoJSON base, so `feature.__geo_interface__` is the JSON-mode model dump.

- `model_dump()` behaves like normal Pydantic Python-mode dumping and includes fields such as `bbox` and `id` even when their value is `None`.
- `dict(feature)` also exposes the model’s normal field-iteration output and is expected to be non-empty for valid features.
- `model_dump_json()` and `model_dump(mode="json")` omit `bbox` and `id` when their values are `None`.
- `geometry` and `properties` are required GeoJSON Feature members and are not omitted merely because their values are `None`; they serialize as JSON `null` when passed as `None`.
- Feature-level `bbox` omission is independent from nested geometry serialization: a feature with no own bbox omits the feature `bbox`, while a nested geometry with a bbox still serializes that geometry `bbox`.
- Normal Pydantic dump options such as `include` and `exclude` must still work with the GeoJSON serializer.

**Schema contract:**
`Feature.model_json_schema()` must succeed for the base class, and schema generation should also remain valid for generic specializations such as `Feature[Polygon, Dict]` or `Feature[Geometry, SomePropsModel]`.

### Component: Public typing patterns

The package root re-export is part of the public API, so users may write either:

```python
from geojson_pydantic.features import Feature
from geojson_pydantic import Feature
```

Common supported constructions include:

```python
Feature(**data)
Feature[Geometry, GenericProperties](**data)
Feature[Polygon, Dict](**data)
Feature[GeometryCollection, GenericProperties](**data)
Feature[Optional[Point], Dict](type="Feature", geometry=None, properties={})
```

Use the unparameterized class for the default “any supported geometry plus dict properties” behavior, and use generic parameters when the Feature model itself must enforce a specific geometry class or structured properties schema.

## Feature collection containers

`geojson_pydantic` represents GeoJSON `FeatureCollection` documents as Pydantic containers over validated `Feature` members. The collection model provides the required GeoJSON collection fields, delegates per-feature parsing to the `Feature` model, inherits shared `bbox` and `__geo_interface__` behavior, and exposes explicit helpers for feature iteration and feature count.

### Component: Public `FeatureCollection` model

**Import Path**: `from geojson_pydantic.features import FeatureCollection`
**Public re-export**: `from geojson_pydantic import FeatureCollection`

#### Class: `geojson_pydantic.features.FeatureCollection`

**Signature:**
```python
class FeatureCollection(_GeoJsonBase, Generic[Feat]):
    type: Literal["FeatureCollection"]
    features: List[Feat]

    def iter(self) -> Iterator[Feat]: ...

    @property
    def length(self) -> int: ...
```

**Role:**
`geojson_pydantic.features.FeatureCollection` is the package model for a GeoJSON object whose `type` is exactly `"FeatureCollection"` and whose `features` field is a list of validated feature objects. `Feat` is a type variable bound to `Feature`, so specialized collections are expressed as `FeatureCollection[Feature[GeometryType, PropertiesType]]` rather than as separate geometry/property parameters on the collection itself.

**Fields and accepted inputs:**
- `type`: required and must be the literal string `"FeatureCollection"`.
- `features`: required list. Items may be already-created `Feature` instances or raw GeoJSON-like feature mappings. Each item is validated against the collection’s effective feature type.
- `bbox`: inherited from `_GeoJsonBase` as an optional bounding box. Bbox validation, antimeridian warnings, and JSON-mode omission of `bbox=None` are the shared base-model behavior.

For plain, unparameterized `FeatureCollection(...)`, feature items are not left as dictionaries: they are parsed into default `Feature` instances, using the same default `Feature` behavior for geometry and properties described in the typed feature model contract. In practical terms, raw feature mappings inside `features=[...]` become objects whose `.geometry` is parsed through the geometry union and whose `.properties` defaults to dictionary-style properties unless a generic properties model is selected.

For parameterized collections, the selected feature specialization is preserved item-by-item. For example, `FeatureCollection[Feature[Polygon, GenericProperties]](...)` validates every member as a `Feature[Polygon, GenericProperties]`; member geometries become `Polygon` instances and member properties become `GenericProperties` instances.

**Raises:**
- `pydantic.ValidationError` when required fields are missing, when `type` is not `"FeatureCollection"`, when `features` is not a valid list of the effective feature type, when nested feature validation fails, or when inherited `bbox` validation fails.
- Inherited bbox validation may emit `UserWarning` for antimeridian-crossing X bounds, matching `_GeoJsonBase` behavior.

**Notes (Logic & Behavior):**
- The field schema does not specify a minimum feature count; `features` is a normal `List[Feat]` field.
- `FeatureCollection.model_json_schema()` is supported and returns a Pydantic JSON schema without requiring a specialized generic parameter.
- The package root re-export is part of the public namespace: `FeatureCollection` appears in `geojson_pydantic.__all__`.

### Component: Feature access helpers and model iteration

#### Method: `geojson_pydantic.features.FeatureCollection.iter`

**Signature:**
```python
def iter(self) -> Iterator[Feat]: ...
```

**Returns:**
- `Iterator[Feat]`: an iterator over `self.features`.

**Behavior:**
`geojson_pydantic.features.FeatureCollection.iter` is the explicit feature iterator. It preserves the order of the underlying `features` list and returns the list iterator directly, so iterating it yields the validated feature members without copying or transforming them.

Use this helper when the desired iteration target is the feature sequence itself:
```python
for feature in feature_collection.iter():
    ...
```

#### Property: `geojson_pydantic.features.FeatureCollection.length`

**Signature:**
```python
@property
def length(self) -> int: ...
```

**Returns:**
- `int`: `len(self.features)`.

**Behavior:**
`geojson_pydantic.features.FeatureCollection.length` is a read-only convenience property for the number of features in the collection. It is separate from Python’s `len()` protocol; the model exposes `length`, not a custom collection `__len__` contract.

#### Normal model iteration

A `FeatureCollection` is also a Pydantic model. Standard model iteration and conversion, such as `iter(fc)` and `dict(fc)`, remain available with normal Pydantic model semantics. This is distinct from `FeatureCollection.iter()`: use `fc.iter()` to iterate over feature members specifically, rather than relying on model-field iteration.

### Component: Serialization and `__geo_interface__`

Because `FeatureCollection` inherits `_GeoJsonBase`, `feature_collection.__geo_interface__` is the collection’s JSON-mode model dump. Collection-level `bbox=None` is omitted in JSON-mode output, while a present collection `bbox` is retained.

Nested serialization is delegated to nested models rather than implemented specially by `FeatureCollection`: each contained `Feature` applies its own feature serialization rules, and each nested geometry applies its own geometry/base serialization rules. This means present bbox values at the collection, feature, or geometry level are preserved independently, while absent bbox values are omitted by the model that owns them in JSON mode.

Python-mode dumping remains Pydantic-style: `model_dump()` includes model fields such as `bbox` even when the collection-level value is `None`, subject to any caller-supplied `include`, `exclude`, or other dump options.

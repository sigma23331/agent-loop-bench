Implement the Python repository from scratch in `/workspace/geomet` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`geomet` is a pure-Python geometry conversion library for geospatial applications. It uses GeoJSON-like Python dictionaries as its common in-memory representation and translates those geometries to and from the text and binary formats that commonly appear in GIS systems, databases, and interchange files. The package is primarily a library, with a small command-line interface for format translation.

The core workflow is straightforward: read geometry from WKT/EWKT, WKB/EWKB, GeoPackage binary, or Esri JSON; work with it as a normal Python mapping; then serialize it back to the target format. Across these codecs, `geomet` keeps a consistent `load`/`loads`/`dump`/`dumps` API, supports the standard geometry families from `Point` through `GeometryCollection`, and preserves metadata such as SRID where the source format can carry it. The codebase also handles dimensional variants used in spatial formats, including 2D, Z, M, and ZM geometries.

Major subsystems include:
- **WKT and WKB codecs** for parsing and serializing standard and extended well-known text/binary representations.
- **GeoPackage geometry support** for reading and writing GeoPackage headers, envelopes, empty-geometry flags, and embedded SRID information.
- **Esri JSON conversion** for moving between GeoJSON-style geometries and Esri point, multipoint, polyline, and polygon structures.
- **CLI translation tooling** exposed as the `geomet` command, which converts input from text, files, or stdin into GeoJSON, WKT, or hex-encoded WKB with configurable precision and formatting.

In practice, users interact with `geomet` either by importing modules such as `geomet.wkt`, `geomet.wkb`, `geomet.geopackage`, and `geomet.esri`, or by using the CLI for one-off conversions in scripts and shell pipelines.

## GeoJSON-based geometry interchange

GeoMet uses GeoJSON-like Python dictionaries as the interchange object between its text, binary, GeoPackage, and Esri JSON codecs. The common shape is deliberately small—geometry `type`, coordinate content, and optional metadata—but individual codecs preserve some format-specific container and metadata details.

### Component: shared interchange object and exception surface

**Import Path:** `import geomet`

#### Exception: `geomet.InvalidGeoJSONException`

**Signature:**
```python
class InvalidGeoJSONException(Exception): ...
```

Raised for malformed GeoJSON-like inputs or unrecognized Esri JSON payloads where the problem is not merely an unsupported WKT/WKB geometry type.

**Shared object contract:**
- Non-collection geometries use `{'type': <Name>, 'coordinates': ...}`.
- `GeometryCollection` uses `{'type': 'GeometryCollection', 'geometries': [...]}`.
- Supported WKT/WKB/GeoPackage geometry names are `Point`, `LineString`, `Polygon`, `MultiPoint`, `MultiLineString`, `MultiPolygon`, and `GeometryCollection`.
- Optional SRID metadata is represented as `meta: {'srid': <value>}`. Loading SRID-bearing WKB/EWKB or GeoPackage data also emits `crs: {'type': 'name', 'properties': {'name': 'EPSG<srid>'}}` with an integer `meta.srid`.
- WKT/EWKT loading adds `meta={'srid': <int>}` for `SRID=<int>;...` input, but does not add `crs`.
- GeoPackage loading may add `bbox` as a tuple when the header contains an envelope.
- Coordinate container types are observable: WKT/WKB/GeoPackage loaders generally return coordinate arrays as lists; Esri conversion returns `Point.coordinates` as a tuple, polyline vertices as tuples (or `None`) inside lists, polygon ring vertices as tuples inside nested lists, and an empty Esri point as `coordinates: ()`.

Malformed GeoJSON passed to `geomet.wkt.dumps(obj, decimals=16)` raises `geomet.InvalidGeoJSONException` with exact message `Invalid GeoJSON: <obj>`, for example when `type` is missing, non-collection `coordinates` is missing, or `GeometryCollection` lacks `geometries`. Unsupported WKT/WKB geometry names raise `ValueError("Unsupported geometry type '%s'" % geom_type)`.

### Component: common codec entry-point family

These modules expose similarly named `load`/`loads`/`dump`/`dumps` functions, but return types differ by format.

#### Module: `geomet.wkt`

**Import Path:** primary `from geomet import wkt`; also supported by normal submodule import such as `import geomet.wkt as wkt`.

**Signatures:**
```python
wkt.dump(obj: dict, dest_file) -> None
wkt.load(source_file) -> dict
wkt.dumps(obj: dict, decimals: int = 16) -> str
wkt.loads(string: str) -> dict
```

Converts between WKT/EWKT text and GeoJSON-like dictionaries. `dump` writes exactly `dumps(obj)` to the destination file-like object; `load` reads from a file-like object and parses with `loads`. Empty WKT geometries load as empty `coordinates` lists, or `geometries=[]` for `GeometryCollection`; empty GeoJSON-like geometries dump as `<TYPE> EMPTY` or `GEOMETRYCOLLECTION EMPTY`. `dumps` emits `SRID=<srid>;...` when `meta.srid` is present, or when `crs.properties.name` is present after removing the literal `EPSG` prefix. If both sources are present and differ after string comparison, it raises `ValueError("Ambiguous CRS/SRID values: %s and %s" % (meta_srid, crs_srid))`.

#### Module: `geomet.wkb`

**Import Path:** primary `from geomet import wkb`; also supported by normal submodule import such as `import geomet.wkb as wkb`.

**Signatures:**
```python
wkb.dump(obj: dict, dest_file) -> None
wkb.load(source_file) -> dict
wkb.dumps(obj: dict, big_endian: bool = True) -> bytes
wkb.loads(string) -> dict
```

Converts between WKB/EWKB bytes and GeoJSON-like dictionaries. `dump` writes `dumps(obj)` using the default big-endian setting. `dumps(..., big_endian=False)` emits little-endian bytes. Empty coordinate/geometries payloads cannot be encoded and raise `ValueError` with message `Empty geometries cannot be represented in WKB. Reason: The dimensionality of the WKB would be ambiguous.` EWKB SRID output is driven by `obj.get('meta', {}).get('srid')`; SRID-bearing loads return both `meta={'srid': int(srid)}` and `crs={'type': 'name', 'properties': {'name': 'EPSG%s' % srid}}`. `loads` must accept a `bytes` object and must also work with an iterator/iterable yielding integer byte values, because GeoPackage decoding passes the remaining WKB byte iterator through directly.

#### Module: `geomet.geopackage`

**Import Path:** `from geomet import geopackage`

**Signatures:**
```python
geopackage.dump(obj: dict, dest_file, big_endian: bool = True) -> None
geopackage.load(source_file) -> dict
geopackage.dumps(obj: dict, big_endian: bool = True) -> bytes
geopackage.loads(string: bytes) -> dict
```

Wraps the WKB interchange object in a GeoPackage binary header. A top-level `meta.srid` is written into the GeoPackage header, not into the embedded WKB SRID field. On load, a nonzero header SRID sets or replaces both `meta={'srid': int(srid)}` and `crs={'type': 'name', 'properties': {'name': 'EPSG%s' % srid}}`; this header SRID takes precedence over any embedded EWKB SRID. Header envelopes load as top-level `bbox` tuples. GeoPackage output can mark empty geometry in the header, but binary geometry writing still follows WKB’s empty-geometry restriction.

#### Module: `geomet.esri`

**Import Path:** `from geomet import esri`

**Signatures:**
```python
esri.load(source_file) -> dict
esri.loads(string: str) -> dict
esri.dump(obj: dict, dest_file, srid=None)
esri.dumps(obj: dict, srid=None) -> dict
```

Converts between Esri JSON geometry objects and GeoJSON-like dictionaries. Unlike the other modules, `esri.load` returns `json.load(source_file)` directly—the raw parsed Esri JSON mapping—and `esri.dumps` returns a Python Esri JSON `dict`, not a JSON string. `esri.dump` writes that dict using `json.dump`.

`esri.loads` dispatches by Esri keys: `rings` becomes `{'type': 'MultiPolygon', ...}`, `paths` becomes `{'type': 'MultiLineString', ...}`, either `x` or `y` becomes `Point`, and `points` becomes `MultiPoint`. Invalid Esri JSON raises `geomet.InvalidGeoJSONException` with exact message `Invalid EsriJSON: <original string>`. Empty inputs map to `Point` with `coordinates: ()`, or empty coordinate arrays for `MultiPoint`, `MultiLineString`, and `MultiPolygon`. `None` entries inside `paths` are preserved as `None` vertices; `None` entries inside `rings` split that Esri ring into multiple GeoJSON linear rings within the same polygon part.

`esri.dumps` supports `Point`, `MultiPoint`, `LineString`, `MultiLineString`, `Polygon`, and `MultiPolygon`; invalid or missing `type` raises `geomet.InvalidGeoJSONException` with exact message `Invalid GeoJSON type <obj>`. `LineString` exports as one Esri path, `MultiLineString` as its paths, `Polygon` as flattened `rings`, and `MultiPolygon` as one flattened `rings` list containing every polygon ring. The output always includes `spatialReference: {'wkid': srid}` where explicit `srid` overrides metadata-derived values.

### Component: Esri SRID helper

**Import Path:** `from geomet.esri import _extract_geojson_srid`

**Signature:**
```python
_extract_geojson_srid(obj: dict)
```

Returns the SRID/WKID value used by `esri.dumps` when its `srid` argument is `None`.

**Behavior:**
1. Read `obj.get('meta', {}).get('srid')`.
2. Read `obj.get('crs', {}).get('properties', {}).get('name')`; when present, remove the literal prefix `EPSG:` only.
3. If both values are present and their string forms differ, raise `ValueError("Ambiguous CRS/SRID values: %s and %s" % (meta_srid, crs_srid))`.
4. Return `meta.srid` if truthy, otherwise the CRS-derived value if truthy, otherwise `4326`.

CRS-derived values are not coerced to integers; for example `{'crs': {'type': 'name', 'properties': {'name': 'EPSG:3857'}}}` yields the string `'3857'`.

## WKT and EWKT conversion

`geomet.wkt` converts between WKT/EWKT text and the repository’s GeoJSON-like geometry dictionaries. It supports `Point`, `LineString`, `Polygon`, `MultiPoint`, `MultiLineString`, `MultiPolygon`, and `GeometryCollection`, including empty geometries, nested collections, 2D/3D/4D coordinate arities, configurable decimal formatting, and EWKT `SRID=...;` metadata.

### Component: Module import and entry points

The verified public use pattern for all WKT APIs is module import followed by attribute access.

**Import Path:** `from geomet import wkt`
**Access:** `wkt.dump`, `wkt.dumps`, `wkt.load`, `wkt.loads`, `wkt._assert_next_token`, `wkt._round_and_pad`

#### Function: `geomet.wkt.dump`

**Import Path:** `from geomet import wkt`; access as `wkt.dump`

**Signature:**
```python
wkt.dump(obj: dict, dest_file)
```

Writes exactly `wkt.dumps(obj)` to `dest_file.write(...)`. The default serialization of `{'type': 'Point', 'coordinates': [0, 0]}` is `POINT (0.0000000000000000 0.0000000000000000)`.

#### Function: `geomet.wkt.load`

**Import Path:** `from geomet import wkt`; access as `wkt.load`

**Signature:**
```python
wkt.load(source_file) -> dict
```

Reads all text with `source_file.read()` and returns `wkt.loads(...)` for that text.

#### Function: `geomet.wkt.dumps`

**Import Path:** `from geomet import wkt`; access as `wkt.dumps`

**Signature:**
```python
wkt.dumps(obj: dict, decimals: int = 16) -> str
```

Serializes a GeoJSON-like geometry dictionary. Non-collection geometries use `{'type': <mixed-case name>, 'coordinates': ...}`; `GeometryCollection` uses `{'type': 'GeometryCollection', 'geometries': [...]}`.

**Formatting contract:**
- Geometry keywords are uppercase and followed by one space before the payload or `EMPTY`.
- Coordinate values are joined by single spaces within a point. Points/rings/parts are comma-space separated for standard geometry payloads, e.g. `LINESTRING (x y, x y)`, `POLYGON ((...), (...))`, `MULTILINESTRING ((...), (...))`, and `MULTIPOLYGON (((...)), ((...)))`.
- `MULTIPOINT` output always wraps each point: `MULTIPOINT ((x y), (x y))`; it does not emit the flat alternate form.
- `GEOMETRYCOLLECTION` output is `GEOMETRYCOLLECTION (<child>,<child>)`: child WKT strings are comma-separated with no extra space after the collection-level comma.
- Empty non-collection geometries serialize as `<TYPE> EMPTY`; an empty collection serializes as `GEOMETRYCOLLECTION EMPTY`. Empty child geometries inside a collection are preserved, including nested `GEOMETRYCOLLECTION EMPTY` members.
- 2D, 3D, and 4D coordinate tuples are accepted and emitted by arity; no `Z`, `M`, or `ZM` token is added.

**SRID/EWKT output:**
- If `obj['meta']['srid']` is present, output is prefixed as `SRID=<srid>;`.
- If `meta.srid` is absent, `obj['crs']['properties']['name']` may provide the SRID; observable supported names include forms such as `EPSG4326`, normalized to `4326` by removing `EPSG` from the string.
- If both metadata sources exist and differ after string comparison, raise `ValueError('Ambiguous CRS/SRID values: %s and %s' % (meta_srid, crs_srid))`.

**Raises:**
- `geomet.InvalidGeoJSONException('Invalid GeoJSON: %s' % obj)` for missing required keys such as missing `type`, missing `coordinates` on non-collections, or `GeometryCollection` without `geometries`.
- `ValueError("Unsupported geometry type '%s'" % geom_type)` for unsupported GeoJSON `type` values.
- The CRS/SRID ambiguity `ValueError` described above.

#### Function: `geomet.wkt.loads`

**Import Path:** `from geomet import wkt`; access as `wkt.loads`

**Signature:**
```python
wkt.loads(string: str) -> dict
```

Parses WKT/EWKT text into a GeoJSON-like dictionary. Geometry type tokens are uppercase WKT names. Numeric coordinate tokens are returned as Python numbers suitable for equality with the parsed numeric values; normal parsed coordinates are floats.

**EWKT input:**
- The accepted EWKT header grammar is uppercase `SRID`, then `=`, then an integer token parseable by `int(...)`, then `;`, immediately followed by the WKT geometry.
- On successful EWKT parse, the returned mapping is augmented with `meta={'srid': <int>}` only; no `crs` field is added by `geomet.wkt.loads`.

**Parsing behavior:**
- `EMPTY` is accepted for every supported geometry type, returning `coordinates=[]` for non-collections and `geometries=[]` for `GeometryCollection`.
- Negative coordinate literals are accepted across supported geometry families.
- `MULTIPOINT` accepts both `MULTIPOINT ((100 3), (101 2))` and `MULTIPOINT (100 3, 101 2)` input forms.
- `GEOMETRYCOLLECTION` accepts mixed child types, nested collections, compact forms without spaces such as `GEOMETRYCOLLECTION(GEOMETRYCOLLECTION(POINT(1 2), POINT(3 4)), POINT(5 6))`, and empty child geometries such as `POINT EMPTY`, `LINESTRING EMPTY`, and nested `GEOMETRYCOLLECTION EMPTY`.

**Raises:**
- `ValueError("Unsupported geometry type '%s'" % geom_type)` for unknown WKT geometry names.
- `ValueError('Invalid WKT: `%s`' % string)` for structurally invalid token sequences in supported geometry syntaxes, including missing opening delimiters, missing closing delimiters, and misbalanced nested delimiters.

### Component: Direct helper contracts

These helpers are exposed as attributes of the imported `wkt` module and are part of the tested compatibility surface, even though they are small support functions.

#### Function: `geomet.wkt._assert_next_token`

**Import Path:** `from geomet import wkt`; access as `wkt._assert_next_token`

**Signature:**
```python
wkt._assert_next_token(sequence, expected) -> None
```

Consumes exactly one item from `sequence` and compares it to `expected`. On success it returns `None`. On mismatch it raises `ValueError` with the exact message `Expected "<expected>" but found "<actual>"`, for example `Expected "b" but found "a"`.

#### Function: `geomet.wkt._round_and_pad`

**Import Path:** `from geomet import wkt`; access as `wkt._round_and_pad`

**Signature:**
```python
wkt._round_and_pad(value, decimals: int) -> str
```

Returns rounded coordinate text for WKT output.

**Behavior:**
- For `decimals == 0`, returns an integer-style string with no decimal point.
- For `decimals > 0`, returns fixed-point text with a decimal point and exactly `decimals` fractional digits, padded with trailing zeroes as needed.
- The returned string must not use scientific notation, including for very small or very large values. Required examples include `wkt._round_and_pad(6e-6, 16) == '0.0000060000000000'`, `wkt._round_and_pad(1e16, 3) == '10000000000000000.000'`, and `wkt._round_and_pad(3.14e-16, 18) == '0.000000000000000314'`.
- Sign rendering follows the rounded numeric value used for output; negative zero coordinates may serialize with a leading minus, e.g. `-0.0000000000000000`.

## WKB and EWKB conversion

`geomet.wkb` converts the repository’s GeoJSON-like geometry dictionaries to and from WKB/EWKB binary payloads. It supports the standard simple, multi-, and `GeometryCollection` geometry families, selectable output byte order, 2D/Z/M/ZM wire type handling, and EWKB SRID metadata using the same `meta`/`crs` conventions used by the other codecs.

### Component: Public module entry points

**Import Path**: primary/tested form is `from geomet import wkb` with access as `wkb.dumps`, `wkb.loads`, `wkb.dump`, and `wkb.load`. Public examples also use `import geomet.wkb as wkb`.

#### `geomet.wkb.dump`

**Signature:**
```python
def dump(obj: dict, dest_file) -> None: ...
```

Writes exactly `geomet.wkb.dumps(obj)` to the writable file-like `dest_file`. This wrapper does **not** accept a `big_endian` argument; it always uses the default big-endian behavior of `dumps`.

#### `geomet.wkb.load`

**Signature:**
```python
def load(source_file) -> dict: ...
```

Reads all bytes from `source_file.read()` and returns `geomet.wkb.loads(...)` for that byte content.

### Component: Write-side WKB/EWKB encoding

#### `geomet.wkb.dumps`

**Signature:**
```python
def dumps(obj: dict, big_endian: bool = True) -> bytes: ...
```

**Parameters:**
- `obj`: GeoJSON-like geometry mapping. Non-collection geometries use `type` and `coordinates`; `GeometryCollection` uses `type='GeometryCollection'` and `geometries`.
- `big_endian`: when `True`, output starts with endian marker `b'\x00'` and uses big-endian numeric fields; when `False`, output starts with `b'\x01'` and uses little-endian fields.

**Returns:** `bytes` containing WKB or EWKB.

**Supported geometry types:** `Point`, `LineString`, `Polygon`, `MultiPoint`, `MultiLineString`, `MultiPolygon`, and `GeometryCollection`.

**Raises:**
- `ValueError("Unsupported geometry type '%s'" % geom_type)` for an unknown `obj['type']`.
- `ValueError("Empty geometries cannot be represented in WKB. Reason: The dimensionality of the WKB would be ambiguous.")` when the flattened coordinate/geometry content is empty, including deeply nested empty coordinate structures and an empty `GeometryCollection`.
- Malformed mappings are not converted to `geomet.InvalidGeoJSONException`: `obj['type']` is accessed directly, so a missing `type` propagates `KeyError`, and other malformed shapes may propagate ordinary Python errors such as `TypeError`, `IndexError`, or packing errors.

**Notes (Logic & Behavior):**
- For non-collection geometries, output dimensionality is inferred from the first coordinate vertex: length `2` -> 2D, length `3` -> Z, length `4` -> ZM. GeoJSON has no way to distinguish XYZ from XYM, so 3-value coordinates are always written as Z rather than M.
- `meta['srid']` is the only write-side SRID source. If present, it is coerced with `int(...)`, the EWKB SRID flag is set in the type word, and a 4-byte SRID field is written. Unlike WKT/Esri serialization, WKB serialization does not inspect `crs` and does not perform CRS/SRID ambiguity checks.
- For `GeometryCollection`, the collection header dimensionality is selected from the first child geometry’s encoded type. Each child is then written as a complete nested WKB geometry using the same `big_endian` setting. Homogeneous dimensionality is expected for collections that must round-trip cleanly.

### Component: Read-side WKB/EWKB decoding

#### `geomet.wkb.loads`

**Signature:**
```python
def loads(string) -> dict: ...
```

**Parameters:**
- `string`: a WKB/EWKB byte payload. Normal callers pass `bytes`; the decoder also accepts an iterator/list yielding byte integer values, which is part of how streaming nested collection members are consumed.

**Returns:**
- A GeoJSON-like `dict` with `type` and either `coordinates` or `geometries`.
- Coordinate containers produced by WKB decoding are Python `list`s throughout, including point coordinates.
- EWKB with an SRID flag adds both metadata forms:
  ```python
  {
      'meta': {'srid': int(srid)},
      'crs': {'type': 'name', 'properties': {'name': 'EPSG%s' % srid}},
  }
  ```
  Note that the generated CRS name has no colon, e.g. `EPSG4326`.

**Raises and edge cases:**
- Unknown valid-endian type words raise `ValueError("Unsupported geometry type 'None'")` because the type code cannot be mapped to a supported geometry name.
- An invalid first endian byte is rejected by the current bytes/byte-iterator code path with `AttributeError("'bytes' object has no attribute 'encode'")` while constructing the intended invalid-endian error message.
- Mixed-dimensional `GeometryCollection` content raises a plain `Exception` with exact message `Cannot mix dimensionality in a geometry` when a decoded member’s effective coordinate dimensionality does not match the collection header.

**Notes (Logic & Behavior):**
- Standard 2D, Z, M, and ZM WKB type code families are recognized. M geometries are exposed in the GeoJSON-like result as 4-value coordinates by inserting a default Z value of `0.0` before the measure. For example, an XYM point becomes `[x, y, 0.0, m]`; the same normalization applies to line, polygon, multi-, and collection members.
- `GeometryCollection` decoding reads each contained geometry recursively from the same byte stream and returns `{'type': 'GeometryCollection', 'geometries': [...]}`. The collection header’s dimensionality is enforced against decoded members, with M collections checked after M-to-XYZM normalization.

### Component: Cross-module binary semantics

GeoPackage geometry support reuses the same WKB geometry encoding and decoding semantics: byte order, returned coordinate list shapes, supported geometry names, empty-geometry rejection, and SRID metadata schema must remain compatible. GeoPackage stores its header SRID separately and expects embedded WKB payloads used there not to duplicate SRID as EWKB unless explicitly being parsed from input.

## GeoPackage binary geometry support

`geomet.geopackage` serializes GeoJSON-like geometry dictionaries as GeoPackage binary geometry blobs by prepending a GeoPackage header to a WKB geometry body, and parses those blobs back while overlaying header-derived SRID and envelope metadata on the decoded geometry.

### Component: GeoPackage file and bytes APIs

All public entry points for this ability are used via the module import form:

**Import Path**: `from geomet import geopackage` then access `geopackage.dump`, `geopackage.dumps`, `geopackage.load`, or `geopackage.loads`.

#### Function: `geomet.geopackage.dump`

**Signature:**
```python
geopackage.dump(obj: dict, dest_file, big_endian: bool = True) -> None
```

**Behavior:**
Writes `geomet.geopackage.dumps(obj, big_endian)` to `dest_file` as bytes and returns `None`. Any exception raised while building the GeoPackage bytes or writing to the file object propagates unchanged.

#### Function: `geomet.geopackage.dumps`

**Signature:**
```python
geopackage.dumps(obj: dict, big_endian: bool = True) -> bytes
```

**Parameters:**
- `obj`: GeoJSON-like geometry dictionary. Write-side header construction requires a top-level `coordinates` key; the empty flag is based on that key, not on `geometries`.
- `big_endian`: when `True`, the GeoPackage header, SRID field, envelope values, and WKB body are emitted big-endian and the header endianness bit is `0`; when `False`, all are emitted little-endian and the header endianness bit is `1`.

**Returns:** complete GeoPackage binary geometry blob as `bytes`.

**Notes (Logic & Behavior):**
- The blob consists of a GeoPackage header followed by a WKB body.
- `obj.get('meta', {}).get('srid', 0)` is written to the GeoPackage header. The embedded WKB body is written without EWKB SRID metadata, even when `meta.srid` is present.
- A top-level `bbox` sequence is encoded as a GeoPackage envelope when present. Accepted envelope lengths are `0`, `4`, `6`, and `8`; values are packed as doubles in the order supplied and are not recomputed or reordered from the coordinates.
- Empty-geometry support is limited by the WKB body. The GeoPackage header can carry an empty flag, but WKB serialization errors still propagate unchanged, including the WKB error for empty geometries: `ValueError('Empty geometries cannot be represented in WKB. Reason: The dimensionality of the WKB would be ambiguous.')`.

#### Function: `geomet.geopackage.load`

**Signature:**
```python
geopackage.load(source_file) -> dict
```

**Behavior:**
Reads the entire byte content from `source_file.read()`, parses it with `geomet.geopackage.loads`, and returns the parsed geometry dictionary. Exceptions from reading or parsing propagate unchanged.

#### Function: `geomet.geopackage.loads`

**Signature:**
```python
geopackage.loads(string) -> dict
```

**Parameters:**
- `string`: a GeoPackage binary blob, normally `bytes`; the parser consumes it as an iterator over byte values, so an iterable yielding integer byte values is also compatible.

**Returns:** a GeoJSON-like geometry dictionary decoded from the embedded WKB body, optionally augmented with GeoPackage metadata.

**Raises:**
- `ValueError` for invalid GeoPackage headers, with these exact message forms:
  - `Could not read Geopackage geometry because of errors: Missing Geopackage header magic bytes`
  - `Could not read Geopackage geometry because of errors: Geopackage version must be 0`
  - `Could not read Geopackage geometry because of errors: Envelope indicator must be between 0-4`
- WKB parsing exceptions from the geometry body propagate unchanged.

**Notes (Logic & Behavior):**
- Header validation happens before WKB decoding. The parser uses the header flags to determine the header byte order and envelope length, then parses the remaining bytes using normal WKB rules; the WKB body may use a different byte order from the GeoPackage header because WKB has its own endian marker.
- Envelope bytes, when present, are decoded using the header endianness. The returned `bbox` is added only when envelope data exists, and its value is a `tuple` of floats in the exact order stored in the header.
- If the GeoPackage header SRID is nonzero, the decoded geometry is assigned exactly:
  - `meta: {'srid': int(srid)}`
  - `crs: {'type': 'name', 'properties': {'name': 'EPSG%s' % srid}}`
  These fields replace any SRID metadata decoded from the WKB body.
- If the GeoPackage header SRID is `0`, no GeoPackage SRID metadata is added; any metadata produced by WKB/EWKB decoding remains as returned by the WKB parser.

### Component: Direct header-construction helpers

These helpers are module attributes accessed through the same import form:

**Import Path**: `from geomet import geopackage` then access `geopackage._build_flags` or `geopackage._build_geopackage_header`.

#### Function: `geomet.geopackage._build_flags`

**Signature:**
```python
geopackage._build_flags(empty: int, envelope_indicator: int, is_little_endian: int = 1) -> int
```

**Behavior:**
Builds the single GeoPackage flags byte from three bit fields:
- `empty`: truthy/`1` sets the empty-geometry bit; falsey/`0` leaves it unset.
- `envelope_indicator`: integer envelope indicator stored in bits 1-3.
- `is_little_endian`: `1` sets the header little-endian bit; `0` means big-endian.

The observable mapping is `((0x08 if empty else 0) | envelope_indicator) << 1 | is_little_endian`. Required examples include:
- `_build_flags(0, 0, 0) == 0b00000000`
- `_build_flags(0, 0, 1) == 0b00000001`
- `_build_flags(0, 1, 0) == 0b00000010`
- `_build_flags(0, 1, 1) == 0b00000011`
- `_build_flags(0, 2, 1) == 0b00000101`
- `_build_flags(0, 3, 1) == 0b00000111`
- `_build_flags(0, 4, 1) == 0b00001001`
- `_build_flags(1, 0, 1) == 0b00010001`
- `_build_flags(1, 4, 1) == 0b00011001`

#### Function: `geomet.geopackage._build_geopackage_header`

**Signature:**
```python
geopackage._build_geopackage_header(obj: dict, is_little_endian: bool) -> bytes
```

**Behavior:**
Constructs only the GeoPackage header bytes: magic bytes `b'GP'`, version byte `0x00`, flags, SRID, and optional envelope doubles.

**Parameters and returns:**
- `obj`: geometry dictionary with a required top-level `coordinates` key. The helper reads `obj['coordinates']` directly and sets `empty = 1 if len(obj['coordinates']) == 0 else 0`; an object without `coordinates` is not handled as a collection-aware special case.
- `is_little_endian`: controls the byte order used for the packed SRID and envelope fields and is also encoded into the flags byte.
- Returns the packed header as `bytes`.

**Metadata and envelope contract:**
- SRID is read from `obj.get('meta', {}).get('srid', 0)` and defaults to integer `0` when absent.
- Missing `bbox` or an empty `bbox` means no envelope and envelope indicator `0`.
- Accepted `bbox` lengths are exactly:
  - `0` -> no envelope, indicator `0`
  - `4` -> 2D envelope, indicator `1`
  - `6` -> 3D Z-style envelope, indicator `2` (never indicator `3` on output)
  - `8` -> 4D envelope, indicator `4`
- Envelope values are packed as doubles in the order supplied, with no min/max validation, coordinate-derived recomputation, or reordering.

**Raises:**
- `ValueError` with the exact message `Bounding box must be of length 2*n where n is the number of dimensions represented in the contained geometries.` when `len(obj.get('bbox', []))` is not `0`, `4`, `6`, or `8`.
- `KeyError` may be raised for a missing `coordinates` key because this helper directly uses `obj['coordinates']` for empty-flag detection.

### Component: Metadata precedence and WKB relationship

`geomet.geopackage.dumps` and `geomet.geopackage.loads` rely on the repository’s WKB geometry rules for the body: supported geometry types, coordinate dimensionality, nested geometry decoding, and WKB error behavior match `geomet.wkb`. GeoPackage-specific behavior is limited to the header, SRID overlay, byte-order handling for header/envelope fields, and `bbox` mapping. Nonzero GeoPackage header SRID takes precedence over WKB-derived SRID metadata; zero header SRID leaves WKB-derived metadata unchanged.

## GeoPackage header validation

`geomet.geopackage` includes a focused validation layer for GeoPackage binary geometry headers. These helpers validate the fixed header fields, decode the flags byte, determine header byte order, and compute where any envelope ends so the embedded WKB payload can be decoded consistently.

### Component: Header validation API

#### Function: `geomet.geopackage.is_valid`

**Import Path**: `from geomet import geopackage`; access as `geopackage.is_valid(...)`

**Signature:**
```python
geopackage.is_valid(data) -> tuple[bool, str]
```

**Parameters:**
- `data` (`bytes` or bytes-like GeoPackage header/blob): the validator reads the fixed 8-byte GeoPackage header portion, ignoring any later envelope or WKB bytes.

**Returns:**
- `(True, "")` when the fixed header is valid for this library.
- `(False, reason)` for parseable invalid headers, without raising. The exact reasons are:
  - `"Missing Geopackage header magic bytes"`
  - `"Geopackage version must be 0"`
  - `"Envelope indicator must be between 0-4"`

**Notes (Logic & Behavior):**
- Validation scope is intentionally narrow: magic bytes must be `b"GP"`, version must be `0`, and the parsed envelope indicator must be in the inclusive range `0..4`.
- The header endianness bit in the flags byte controls how the fixed header fields are unpacked before validation; do not assume a single byte order for the SRID/header unpacking step.
- The helper is intended for normal GeoPackage headers or full blobs with at least the fixed header available. It does not define custom short-input validation messages; ordinary binary unpacking errors may propagate for too-short inputs.

#### Function: `geomet.geopackage._check_is_valid`

**Import Path**: `from geomet import geopackage`; access as `geopackage._check_is_valid(...)`

**Signature:**
```python
geopackage._check_is_valid(data) -> None
```

**Parameters:**
- `data` (`bytes` or bytes-like GeoPackage header/blob): passed to `geomet.geopackage.is_valid`.

**Returns:**
- `None` when the header is valid.

**Raises:**
- `ValueError` when `is_valid(data)` returns false. The exact message format is:
  ```text
  Could not read Geopackage geometry because of errors: <reason>
  ```
  For example, bad magic bytes raise:
  ```text
  Could not read Geopackage geometry because of errors: Missing Geopackage header magic bytes
  ```

### Component: Flags and endianness decoding

#### Function: `geomet.geopackage._header_is_little_endian`

**Import Path**: `from geomet import geopackage`; access as `geopackage._header_is_little_endian(...)`

**Signature:**
```python
geopackage._header_is_little_endian(header) -> int
```

**Parameters:**
- `header` (`bytes` or bytes-like GeoPackage header/blob): must include the flags byte at byte offset `3`.

**Returns:**
- Integer `0` when the header flags mark big-endian.
- Integer `1` when the header flags mark little-endian.

**Notes (Logic & Behavior):**
- The function returns the masked endianness bit from the flags byte, not a normalized `bool` and not a struct endian token. Callers may use the result in boolean context, but the observable return convention is `0` or `1`.

#### Function: `geomet.geopackage._parse_flags`

**Import Path**: `from geomet import geopackage`; access as `geopackage._parse_flags(...)`

**Signature:**
```python
geopackage._parse_flags(flags) -> tuple[int, int, int]
```

**Parameters:**
- `flags` (`int`): the GeoPackage flags byte value.

**Returns:**
- `(empty, envelope_indicator, endianness)` as integer values.

**Notes (Logic & Behavior):**
- Bit `0` is the endianness bit: `0` for big-endian, `1` for little-endian.
- Bits `1..3` encode the envelope indicator.
- Bit `4` encodes the empty-geometry flag.
- The returned envelope indicator meanings used by the decoder are:
  - `0`: no envelope
  - `1`: 2D envelope
  - `2`: 3D Z envelope
  - `3`: 3D M envelope
  - `4`: 4D envelope
- This helper only decodes the byte; range validation of the envelope indicator is performed by `geomet.geopackage.is_valid`.

### Component: WKB payload boundary calculation

#### Function: `geomet.geopackage._get_wkb_offset`

**Import Path**: `from geomet import geopackage`; access as `geopackage._get_wkb_offset(...)`

**Signature:**
```python
geopackage._get_wkb_offset(envelope_indicator) -> int
```

**Parameters:**
- `envelope_indicator` (`int`): the envelope indicator decoded from the header flags.

**Returns:**
- `int`: byte offset from the start of the GeoPackage blob to the first embedded WKB byte.

**Notes (Logic & Behavior):**
- The fixed GeoPackage header length is 8 bytes.
- Envelope value counts are `0`, `4`, `6`, `6`, and `8` double values for indicators `0`, `1`, `2`, `3`, and `4` respectively. Each value occupies 8 bytes.
- Required offsets are:
  - indicator `0` -> `8`
  - indicator `1` -> `40`
  - indicator `2` -> `56`
  - indicator `3` -> `56`
  - indicator `4` -> `72`

### Component: Interaction with GeoPackage decoding

During `geomet.geopackage.loads(...)`, the fixed header is validated first. The flags byte determines the header byte order and is decoded into `empty`, `envelope_indicator`, and `endianness`; the envelope indicator then determines how many envelope bytes to skip before the remaining stream is handed to WKB decoding. The contracts of `geomet.geopackage._header_is_little_endian`, `geomet.geopackage._parse_flags`, `geomet.geopackage._get_wkb_offset`, `geomet.geopackage.is_valid`, and `geomet.geopackage._check_is_valid` must therefore stay consistent with one another for valid GeoPackage blobs, invalid-header reporting, and envelope-bearing geometries.

## Esri JSON conversion

`geomet.esri` converts between the repository’s GeoJSON-like geometry dictionaries and Esri JSON point, multipoint, polyline, and polygon structures. The conversion supports Esri `spatialReference.wkid` on output, but load-side conversion intentionally ignores Esri spatial-reference metadata and returns only geometry `type`/`coordinates` fields.

### Component: Public Esri JSON entry points

The primary public module import form is **Import Path**: `from geomet import esri`, with access as `esri.load`, `esri.loads`, `esri.dump`, `esri.dumps`, and `esri._extract_geojson_srid`. The package root also exposes the exception class `geomet.InvalidGeoJSONException`.

#### Function: `geomet.esri.load`

**Import Path**: `from geomet import esri` then `esri.load(...)`

**Signature:**
```python
def load(source_file): ...
```

**Behavior:** Thin wrapper around `json.load(source_file)`. It performs no geometry conversion or validation and returns the raw parsed JSON value, typically an Esri JSON `dict`. JSON parsing exceptions propagate unchanged.

#### Function: `geomet.esri.loads`

**Import Path**: `from geomet import esri` then `esri.loads(...)`

**Signature:**
```python
def loads(string: str) -> dict: ...
```

**Behavior:** Parses an Esri JSON string and returns a GeoJSON-like geometry dictionary. Dispatch is by key presence in this order: `rings`, then `paths`, then either `x` or `y`, then `points`. If none are present, it raises `geomet.InvalidGeoJSONException("Invalid EsriJSON: %s" % string)`.

**Return shape contracts:**
- Esri point (`x` or `y`) -> `{'type': 'Point', 'coordinates': (x, y)}`. Presence of either key selects point conversion; if either ordinate is missing or has value `None`, the result is `{'type': 'Point', 'coordinates': ()}`.
- Esri multipoint (`points`) -> `{'type': 'MultiPoint', 'coordinates': [...]}` where point entries are copied from the decoded `points` array without tuple normalization.
- Esri polyline (`paths`) -> `{'type': 'MultiLineString', 'coordinates': [...]}`. The outer coordinates are a list of path lists; non-empty vertices become `(x, y)` tuples, while falsey path entries such as `None` remain `None`.
- Esri polygon (`rings`) -> `{'type': 'MultiPolygon', 'coordinates': [...]}` always, even for one ring. Each Esri ring becomes one polygon part; within a ring, `None` entries split that part into multiple linear rings. Ring vertices become `(x, y)` tuples.
- Empty `points`, `paths`, or `rings` arrays return empty coordinate arrays for `MultiPoint`, `MultiLineString`, or `MultiPolygon` respectively.
- `spatialReference` and `wkid` from Esri input are ignored; `loads()` does not add `meta` or `crs` to the returned geometry.

#### Function: `geomet.esri.dump`

**Import Path**: `from geomet import esri` then `esri.dump(...)`

**Signature:**
```python
def dump(obj: dict, dest_file, srid=None): ...
```

**Behavior:** Converts `obj` with `geomet.esri.dumps(obj, srid=srid)` and writes the resulting Esri JSON object using `json.dump(...)`. It returns the return value from `json.dump(...)`, normally `None`.

#### Function: `geomet.esri.dumps`

**Import Path**: `from geomet import esri` then `esri.dumps(...)`

**Signature:**
```python
def dumps(obj: dict, srid=None) -> dict: ...
```

**Behavior:** Converts a GeoJSON-like geometry dictionary to an Esri JSON geometry dictionary. `obj['type']` is matched case-insensitively by lowercasing. Supported types are `Point`, `MultiPoint`, `LineString`, `MultiLineString`, `Polygon`, and `MultiPolygon`; `GeometryCollection`, missing `type`, and all other types raise `geomet.InvalidGeoJSONException("Invalid GeoJSON type %s" % obj)`.

Every successful output includes `spatialReference: {'wkid': <srid>}`. If the `srid` argument is not `None`, that value is used directly and metadata extraction/ambiguity checking is skipped. If `srid` is `None`, `geomet.esri.dumps` obtains the WKID from `geomet.esri._extract_geojson_srid(obj)`, defaulting to `4326` when no metadata exists.

**Output shape contracts:**
- `Point` -> `{'x': coords[0], 'y': coords[1], 'spatialReference': {'wkid': srid}}`; only the first two ordinates are emitted.
- `MultiPoint` -> `{'points': obj['coordinates'], 'spatialReference': {'wkid': srid}}`; coordinate containers are preserved as supplied.
- `LineString` -> `{'paths': [obj['coordinates']], 'spatialReference': {'wkid': srid}}`.
- `MultiLineString` -> `{'paths': obj['coordinates'], 'spatialReference': {'wkid': srid}}`; path and vertex container types are not normalized beyond this wrapping rule.
- `Polygon` and `MultiPolygon` -> `{'rings': <flat ring list>, 'spatialReference': {'wkid': srid}}`. A `Polygon` is treated as a single polygon part; a `MultiPolygon` is treated as its sequence of parts. Rings from every part are appended to one flat Esri `rings` list in input order. For a part containing exactly one ring, that ring is preserved as supplied; for a part containing multiple rings, each coordinate is emitted as a list, preserving ring order.

### Component: SRID/WKID extraction

#### Function: `geomet.esri._extract_geojson_srid`

**Import Paths**:
- `from geomet import esri` then `esri._extract_geojson_srid(...)`
- `from geomet.esri import _extract_geojson_srid`

**Signature:**
```python
def _extract_geojson_srid(obj: dict): ...
```

**Behavior:** Extracts the SRID/WKID used for Esri output.

**Lookup and return rules:**
1. Read `obj.get('meta', {}).get('srid')`.
2. Read `obj.get('crs', {}).get('properties', {}).get('name')`. If present, occurrences of the literal substring `"EPSG:"` are removed before comparison/return; names like `"EPSG3857"` are not normalized by this rule.
3. If both sources are present and their string values differ after the CRS-name normalization above, raise `ValueError("Ambiguous CRS/SRID values: %s and %s" % (meta_srid, crs_srid))`.
4. Return `meta.srid` if truthy, otherwise the normalized CRS value if truthy, otherwise `4326`.

The returned value is not coerced to `int`; for example, a CRS name of `"EPSG:3857"` yields the string `"3857"`.

## Coordinate precision utilities

`geomet.util` contains the package’s small coordinate and binary utility functions. The directly exercised precision helpers are `geomet.util.round_geom` for narrowly scoped 2D coordinate rounding and `geomet.util.flatten_multi_dim` for flattening nested coordinate structures used by serializers to reason about emptiness and dimensional content.

### Component: 2D geometry coordinate rounding

#### Function: `geomet.util.round_geom`

**Import Path:** `from geomet import util`; call as `util.round_geom(...)`.

**Signature:**
```python
geomet.util.round_geom(geom: dict, precision: int | None = None) -> dict
```

**Parameters:**
- `geom`: a GeoJSON-like geometry dictionary with `type` and `coordinates` keys.
- `precision`: passed as the second argument to Python’s built-in `round(value, precision)`. When `precision is None`, numeric values are not rounded, but output coordinate containers are still rebuilt in this helper’s normal shapes.

**Returns:**
A fresh dictionary containing exactly two keys:
```python
{'type': geom['type'], 'coordinates': new_coords}
```
Any other top-level keys in the input, including `meta`, `crs`, and `bbox`, are discarded.

**Supported geometry types and output container shapes:**
- `Point`: coordinates become a single `(x, y)` tuple.
- `LineString` and `MultiPoint`: coordinates become a tuple of `(x, y)` tuples.
- `Polygon` and `MultiLineString`: coordinates become a list whose members are tuple rings/parts, each containing `(x, y)` tuples.
- `MultiPolygon`: coordinates become a list of polygon parts; each polygon part is a list of tuple rings, and each ring contains `(x, y)` tuples.

**Raises and limitations:**
- The function is intentionally 2D-only. Every coordinate position is unpacked as exactly `(x, y)`; 3D/4D coordinates or malformed nesting fail with normal Python unpacking errors such as `ValueError`.
- Only the six geometry types listed above are handled. `GeometryCollection` and unknown type names are unsupported; the current behavior is not a polished custom exception and falls through to `UnboundLocalError` because no rounded coordinate value is produced.
- Missing required keys propagate normal `KeyError` behavior.
- Empty outer containers are only naturally supported for the branch shapes that do not need an immediate coordinate-pair unpack, such as empty `Polygon`, `MultiLineString`, or `MultiPolygon` coordinate lists. Empty `LineString`/`MultiPoint` coordinates fail during unpacking.

**Notes (Logic & Behavior):**
- The helper does not mutate the input geometry.
- Rounding is component-wise over x values and y values using Python `round`; it is not a generic arbitrary-dimensional coordinate transformer.
- The CLI’s JSON precision mode applies this helper before JSON serialization, so precision-enabled JSON output both rounds coordinates and drops metadata fields according to the return schema above.

### Component: Recursive coordinate flattening

#### Function: `geomet.util.flatten_multi_dim`

**Import Path:** `from geomet import util`; call as `util.flatten_multi_dim(...)`.

**Signature:**
```python
geomet.util.flatten_multi_dim(sequence: collections.abc.Iterable) -> generator
```

**Parameters:**
- `sequence`: a top-level iterable. A non-iterable scalar is not accepted and fails naturally when iteration is attempted.

**Returns:**
A generator yielding scalar leaf values in depth-first order.

**Notes (Logic & Behavior):**
- For each item in `sequence`, recursion occurs when the item is a `collections.abc.Iterable` and is not a `str`.
- Nested strings are treated as scalar leaf values and yielded whole. A top-level string is still iterated by the initial loop, so it yields one-character string leaves.
- Bytes and other bytes-like iterables are not special-cased as strings; they are iterated element-by-element, so `b'ab'` flattens to integer byte values `97, 98`.
- Ordering is preserved by recursive, depth-first traversal. For example, `[[[1], [2, 3]], [4, 5, [6]]]` yields `1, 2, 3, 4, 5, 6`.
- Higher-level text and binary codecs use this flattening behavior to distinguish truly empty coordinate payloads from nested structures containing values.

### Component: Supporting binary utility helpers

The same utility module also provides small helpers used by the WKB and GeoPackage paths. They are supporting functions rather than the primary precision API, but their observable behavior should remain stable:

- `block_splitter` consumes an iterable and yields successive `list` chunks of at most the requested size, including a final shorter list when elements remain.
- `take` returns the first requested number of items from an iterable as a `list` and advances/exhausts the source iterator accordingly.
- `as_bin_str` converts an iterable or sequence of integer byte values into a `bytes` object using Python’s `bytes(...)` conversion.
- `endian_token` returns the struct byte-order token `'<'` for truthy little-endian input and `'>'` for falsy/big-endian input.

Together, these helpers keep coordinate rounding, empty-geometry checks, chunked binary parsing, and byte-order selection consistent across the package without broadening `round_geom` beyond its narrow 2D GeoJSON-like use case.

## Command-line format translation

GeoMet exposes a Click-based command-line translator in `geomet.tool` for converting individual geometry records among GeoJSON text, WKT, and hex-encoded WKB. The CLI reads a literal argument, a file, or stdin, processes each input line independently, and relies on the library’s existing `wkt`, `wkb`, and `util` modules for parsing, serialization, and optional coordinate rounding.

### Component: CLI command and console script

**Import Path:** `import geomet.tool` (access as `geomet.tool.cli`)

The installed console script is registered exactly as:

```text
geomet = "geomet.tool:cli"
```

#### Function: `geomet.tool.cli`

**Signature:**
```python
def cli(input: str, verbose: int, quiet: int, output_format: str, precision: int, indent: int | None) -> None: ...
```

**Click command contract:**
- Command short help: `Convert between WKT or hex-encoded WKB and GeoJSON.`
- Command help text describes converting text read from the first positional argument, stdin, or a file to GeoJSON and writing to stdout.
- `CONTEXT_SETTINGS` enables both `-h` and `--help` as help options.
- Positional argument: `input`, default `'-'`, `required=False`.
- `--verbose` / `-v`: counted flag; increases verbosity.
- `--quiet` / `-q`: counted flag; decreases verbosity.
- `--json`: sets `output_format='json'`; this is the default output mode.
- `--wkb`: sets `output_format='wkb'`.
- `--wkt`: sets `output_format='wkt'`.
- `--precision INTEGER`: default `-1`; controls decimal precision for JSON and WKT output.
- `--indent INTEGER`: default `None`; controls JSON pretty-print indentation.

**Input and output behavior:**
- Input-source precedence is: try `click.open_file(input).readlines()` first; if that raises `IOError`, treat `input` as a one-item literal geometry string.
- Therefore `geomet somefile.txt` reads file lines, `geomet -` reads stdin explicitly, and plain `geomet` reads stdin through the default `'-'` argument.
- Each source line is stripped with `line.strip()` before translation. Empty stripped lines are not skipped; they are passed to `translate()` and fail through the normal exception path if they cannot be parsed.
- Output is written to Click’s text stdout stream with one trailing newline per successfully translated line.
- The command wraps the translate/write loop in a broad exception handler. On complete success it exits with status code `0`; on any exception it logs `Failed. Exception caught` with `logger.exception(...)` and exits with status code `1`.
- Because stdout is a text stream while `translate(..., output_format='wkb')` returns `bytes`, the current CLI does not emit raw binary WKB; WKB mode is hex-oriented at the helper level and any text-stream type error follows the same logged failure/exit-1 path.

### Component: Format detection and translation helper

**Import Path:** `from geomet.tool import translate`

#### Function: `geomet.tool.translate`

**Signature:**
```python
def translate(text: str, output_format: str = 'json', indent: int | None = None, precision: int = -1) -> str | bytes: ...
```

**Parameters:**
- `text`: one geometry input string. Direct callers are responsible for any whitespace stripping; the helper itself applies only prefix checks to the string it receives.
- `output_format`: `'json'`, `'wkb'`, or `'wkt'`; any other value falls through to the JSON-output branch.
- `indent`: passed to `json.dumps(...)` for JSON output.
- `precision`: if non-negative, applies coordinate rounding/decimal formatting for JSON and WKT output; default `-1` leaves default codec precision behavior in place.

**Returns:**
- For `output_format='json'`: a `str` produced by JSON serialization.
- For `output_format='wkt'`: a WKT `str`.
- For `output_format='wkb'`: a `bytes` object containing ASCII hexadecimal WKB, produced from `binascii.b2a_hex(...)`; it is not decoded to `str` and is not raw binary WKB.

**Raises:**
- `translate()` does not catch parse, hex-decoding, rounding, or serialization exceptions. Such exceptions propagate to direct callers or to `cli()`, where they trigger the CLI failure behavior described above.

**Notes (Logic & Behavior):**
- Input format detection is a strict prefix heuristic, not semantic probing:
  - `text.startswith('{')` → parse as GeoJSON with `json.loads(text)`.
  - `text.startswith(('G', 'L', 'M', 'P'))` → parse as WKT with `geomet.wkt.loads(text)`.
  - anything else → treat as hex WKB using `binascii.a2b_hex(text)` followed by `geomet.wkb.loads(...)`.
- The WKT branch only recognizes uppercase leading `G`, `L`, `M`, or `P`. Lowercase WKT and EWKT strings beginning with `SRID=...;` are not recognized by this CLI heuristic and fall into the hex-WKB branch.
- WKB output uses `geomet.wkb.dumps(geom)` with its default byte order; the CLI exposes no endianness option.
- WKT output calls `geomet.wkt.dumps(geom)` by default, or `geomet.wkt.dumps(geom, decimals=precision)` when `precision >= 0`.
- JSON output optionally applies `geomet.util.round_geom(geom, precision)` when `precision >= 0`, inheriting that helper’s 2D geometry support and limitations. It then serializes with `json.dumps(geom, indent=indent, sort_keys=True)`, giving deterministic key order such as `{"coordinates": [0.99999, 0.999999], "type": "Point"}`.
- The CLI only imports and translates through GeoJSON, WKT, and WKB. It has no Esri JSON or GeoPackage command mode.

### Component: Logging configuration

**Import Path:** `from geomet.tool import configure_logging`

#### Function: `geomet.tool.configure_logging`

**Signature:**
```python
def configure_logging(verbosity: int) -> None: ...
```

**Description:**
Configures process-wide/basic logging for CLI use. It has no meaningful return value; its observable effect is calling `logging.basicConfig(...)` for stderr logging.

**Notes (Logic & Behavior):**
- `cli()` computes net verbosity as `verbose - quiet` and passes that integer to `configure_logging()`.
- The logging level is `max(10, 30 - 10 * verbosity)`, so increasing `-v` lowers the level toward `DEBUG` and increasing `-q` raises it.
- Logging is configured on `sys.stderr` via `logging.basicConfig(stream=sys.stderr, level=log_level)`. The CLI then obtains `logging.getLogger('geomet')` for debug messages and failure logging.

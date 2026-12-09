Implement the Python repository from scratch in `/workspace/fontmath` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`fontMath` is a Python library for doing arithmetic on font source data. It wraps UFO-style glyph, font info, kerning, guideline, and transform data in math-friendly objects so designspace-style interpolation, scaling, rounding, and difference calculations can be performed consistently without working directly on raw font objects.

The repository is centered on a small public Python API rather than a CLI or service. Its main entry points are `MathGlyph`, `MathInfo`, and `MathKerning`, with supporting modules for numeric operations, guideline handling, and affine transform decomposition. These objects can be built from existing font objects, combined with operators such as add, subtract, multiply, and divide, and then written back out to mutable glyph, info, or font structures.

Major workflows include:
- **Glyph math:** convert glyphs into `MathGlyph` objects, perform geometry-aware math across contours, components, anchors, guidelines, images, width, and height, then draw or extract the result back into a glyph.
- **Font info math:** interpolate and scale font-wide metrics and OpenType/PostScript info fields, including angle-aware values and guideline data, then format and extract the results back to an info object.
- **Kerning math:** combine and scale kerning dictionaries together with `public.kern1`/`public.kern2` groups, resolve group-based lookups, and write cleaned kerning back into a font.
- **Transform math:** decompose affine matrices into offset, scale, and rotation so component transformations can be interpolated more naturally than by element-wise matrix math.

In practice, `fontMath` serves as the arithmetic layer for font engineering tools that need reliable interpolation-ready behavior across multiple kinds of font data.

## Math-ready font objects

`fontMath` provides copy-based wrapper objects for UFO-style glyphs, font info, and kerning. The wrappers expose normalized Python data structures that can be compared, copied, used in arithmetic, rounded, and extracted back into mutable font-like objects.

### Component: Public imports and package exports

The public wrapper surface for this ability is available through these imports:

- **Import Path**: `from fontMath.mathGlyph import MathGlyph, MathGlyphPen, FilterRedundantPointPen`
- **Import Path**: `from fontMath.mathInfo import MathInfo, _numberListAttrs`
- **Import Path**: `from fontMath.mathKerning import MathKerning, side1Prefix, side2Prefix`
- **Import Path**: `import fontMath` then access `fontMath.MathGlyph`, `fontMath.MathInfo`, and `fontMath.MathKerning`. The package root re-exports only these three wrapper classes, not the point pens, constants, or `_numberListAttrs`.

### Component: Glyph wrapper state, math, and extraction

#### Class: `MathGlyph`

**Import Path**: `from fontMath.mathGlyph import MathGlyph`

```python
class MathGlyph(object):
    def __init__(self, glyph): ...
    def copy(self) -> "MathGlyph": ...
    def round(self, digits=None) -> "MathGlyph": ...
    def getPointPen(self) -> "MathGlyphPen": ...
    def drawPoints(self, pointPen, filterRedundantPoints=False): ...
    def draw(self, pen, filterRedundantPoints=False): ...
    def extractGlyph(self, glyph, pointPen=None, onlyGeometry=False): ...
```

`MathGlyph(glyph)` copies a glyph into these public attributes: `contours`, `components`, `anchors`, `guidelines`, `image`, `lib`, `name`, `unicodes`, `width`, `height`, and `note`. With `glyph is None`, it creates an empty object with empty contour/component/anchor/guideline lists, `lib == {}`, `name == unicodes == width == height == note == None`, and `image == {'fileName': None, 'transformation': (1, 0, 0, 1, 0, 0), 'color': None}`. With a glyph object, it reads outline data via `glyph.drawPoints(...)`, copies anchors, expands guidelines to explicit `x`, `y`, and `angle` values, normalizes image data to the three-key schema above, deep-copies the top-level lib dict, and copies name, unicode list, width, height, and note. Source glyphs are expected to expose iterable `unicodes`.

Stored outline data uses `contours` as dictionaries with `identifier` and `points`, where each point is `(segmentType, pt, smooth, name, identifier)`. Components are dictionaries with `baseGlyph`, `transformation`, and `identifier`.

`MathGlyph` supports `+`, `-`, `*`, reflected `*`, `/` (`__div__`/`__truediv__`), and reflected division aliases. These operators return new `MathGlyph` objects and leave operands unchanged. Scalar scale/division factors are promoted to `(factor, factor)`; width uses the x factor and height uses the y factor. Division errors such as `ZeroDivisionError` propagate from numeric division. `round(digits=None)` also returns a new object, rounding metrics and geometry while preserving non-math metadata.

`copy()` returns a complete copied `MathGlyph`. Equality compares the stored fields listed above; comparison with non-compatible objects returns non-equality rather than raising.

`extractGlyph(glyph, pointPen=None, onlyGeometry=False)` mutates and returns the destination glyph. The destination must provide `getPointPen()` when no pen is supplied, clearing methods `clearContours()`, `clearComponents()`, `clearAnchors()`, `clearGuidelines()`, a mutable `lib`, and assignable `anchors`, `guidelines`, `image`, `width`, `height`, `note`, `name`, and `unicodes` attributes. Extraction clears existing geometry, anchors, guidelines, and lib; draws outlines through `FilterRedundantPointPen`; writes copied anchors, compressed guidelines/image data, copied lib, metrics, and note. If `onlyGeometry` is false, it also assigns `name` and `unicodes = list(self.unicodes)`, so `self.unicodes` must be iterable in that mode. Use `onlyGeometry=True` to leave destination name and unicodes untouched.

#### Class: `MathGlyphPen`

**Import Path**: `from fontMath.mathGlyph import MathGlyphPen`

```python
class MathGlyphPen(AbstractPointPen):
    def __init__(self, glyph=None): ...
    def beginPath(self, identifier=None): ...
    def addPoint(self, pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs): ...
    def endPath(self): ...
    def addComponent(self, baseGlyph, transformation, identifier=None, **kwargs): ...
```

With no glyph, the pen owns fresh `contours` and `components` lists; with a glyph, it appends directly to `glyph.contours` and `glyph.components`. `addPoint` accepts and ignores extra keyword arguments. `endPath()` stores a normalized contour: leading off-curves are moved after the final on-curve when an on-curve exists, and incoming `"line"` segments are represented internally as curve on-curves with redundant off-curves at the previous and current on-curve positions. `addComponent` stores the component dictionary shape described above.

#### Class: `FilterRedundantPointPen`

**Import Path**: `from fontMath.mathGlyph import FilterRedundantPointPen`

```python
class FilterRedundantPointPen(AbstractPointPen):
    def __init__(self, anotherPointPen): ...
    def beginPath(self, identifier=None, **kwargs): ...
    def addPoint(self, pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs): ...
    def endPath(self): ...
    def addComponent(self, baseGlyph, transformation, identifier=None, **kwargs): ...
```

This point-pen wrapper buffers each contour, forwards `beginPath`/`endPath`, and rewrites only the redundant off-curve pattern used by `MathGlyphPen` to represent straight lines: a curve preceded by two off-curves located at the previous on-curve and current on-curve is emitted as a `"line"` and those off-curves are dropped. Other points are preserved. Components are forwarded unchanged to the wrapped pen.

### Component: Font info wrapper and number-list policy

#### Class: `MathInfo`

**Import Path**: `from fontMath.mathInfo import MathInfo`

```python
class MathInfo(object):
    def __init__(self, infoObject): ...
    def copy(self) -> "MathInfo": ...
    def round(self, digits=None) -> "MathInfo": ...
    def extractInfo(self, otherInfoObject): ...
```

`MathInfo` copies every supported info attribute present on `infoObject` and always sets `guidelines`. Guidelines are copied from another `MathInfo` as plain dicts; otherwise non-`None` guidelines are expanded to explicit coordinates/angles, and `None` guidelines become `[]`.

`MathInfo` supports `+`, `-`, `*`, reflected `*`, `/` (`__div__`/`__truediv__`), and reflected division aliases. Arithmetic and `round(digits=None)` return new `MathInfo` instances. Non-tuple factors are promoted to `(factor, factor)`; each supported attribute uses its configured x, y, or angle behavior. List attributes combine element-by-element only when list lengths match. Addition with one undefined side keeps the defined value; subtraction with one undefined side produces `0` for scalar attributes and `None` for attributes in `_numberListAttrs`. Division by zero propagates normally.

`round()` rounds most numeric attributes and guideline `x`/`y` values, but leaves `italicAngle` and `postscriptBlueScale` unchanged. When `openTypeOS2WeightClass` is available, `postscriptWeightName` is derived by rounding the weight class to the nearest hundred with Python-2-style rounding, clamping to `100..900`, then mapping to `Thin`, `Extra-light`, `Light`, `Normal`, `Medium`, `Semi-bold`, `Bold`, `Extra-bold`, or `Black`.

`extractInfo(otherInfoObject)` mutates any object that accepts attribute assignment. For every supported attribute present on the `MathInfo`, it assigns the value to the destination; non-`None` values are first passed through that attribute's formatter, while `None` values are still assigned as `None`. `postscriptWeightName` is copied separately when present. Equality compares the complete instance attribute set and values. Ordering (`<`/`>`) is defined for compatible `MathInfo` objects by comparing attribute sets and then stored values, with guideline lists compared by length and contained dictionaries.

#### Constant: `_numberListAttrs`

**Import Path**: `from fontMath.mathInfo import _numberListAttrs`

```python
_numberListAttrs: set[str]
```

`_numberListAttrs` is the set of supported info attribute names whose extraction formatter treats values as number lists. It includes PostScript number-list fields such as `postscriptBlueValues`, and it controls the special undefined-subtraction rule described above.

### Component: Kerning wrapper, groups, and extraction

#### Constants: `side1Prefix`, `side2Prefix`

**Import Path**: `from fontMath.mathKerning import side1Prefix, side2Prefix`

```python
side1Prefix = "public.kern1."
side2Prefix = "public.kern2."
```

Only group names beginning with these prefixes participate in kerning group storage and lookup.

#### Class: `MathKerning`

**Import Path**: `from fontMath.mathKerning import MathKerning`

```python
class MathKerning(object):
    def __init__(self, kerning=None, groups=None): ...
    def update(self, kerning): ...
    def updateGroups(self, groups): ...
    def keys(self): ...
    def values(self): ...
    def items(self): ...
    def groups(self) -> dict: ...
    def get(self, pair): ...
    def guessPairType(self, pair) -> tuple[str, str]: ...
    def copy(self) -> "MathKerning": ...
    def addTo(self, value): ...
    def round(self, multiple=1): ...
    def cleanup(self): ...
    def extractKerning(self, font): ...
```

`MathKerning(kerning=None, groups=None)` stores `dict(kerning or {})` and only the public kerning groups from `groups or {}`. `keys()`, `values()`, and `items()` expose the explicitly stored kerning pairs; `pair in obj` checks only explicit storage. `groups()` returns a deep copy of retained kerning groups.

`obj[pair]` and `get(pair)` resolve kerning in this order: exact pair; `(side1Group, side2)`; `(side1, side2Group)`; `(side1Group, side2Group)`; then `0`. `guessPairType(pair)` returns side labels from `"glyph"`, `"group"`, and `"exception"`, considering both explicit pairs and group fallback.

`MathKerning` supports `+`, `-`, `*`, reflected `*`, and `/` (`__div__`/`__truediv__`). Operators return new `MathKerning` objects and call `cleanup()` before returning. Addition/subtraction combine the union of explicit pairs and use fallback-aware `get()` values. If both operands' group dicts are equal or one side has no groups, the result keeps the equal or non-empty group dict; otherwise same-named groups are merged by sorted union of glyph names. Multiplication/division by a tuple uses only `factor[0]`; scalar factors are used directly. Division by zero propagates normally.

`addTo(value)` mutates explicit kerning values in place. `round(multiple=1)` mutates explicit values in place, rounding each to the nearest multiple and storing `int` results. `cleanup()` converts numerically integral values to `int` and removes zero pairs unless at least one side is classified as an `"exception"`.

`extractKerning(font)` requires `font.kerning.clear()`, `font.kerning.update(mapping)`, and `font.groups.update(mapping)`. It clears and rewrites destination kerning from explicit stored pairs, then updates destination groups with the copied retained kerning groups; it does not clear existing destination groups first. Equality compares explicit kerning plus side-specific retained groups, and ordering is defined for same-kind `MathKerning` objects by comparing kerning and group dictionaries.

## Numeric math primitives

`fontMath.mathFunctions` provides the small numeric layer used by glyph, guideline, info, kerning, and transform math: scalar operations, two-coordinate operations, anisotropic angle factoring, and configurable process-global rounding hooks.

### Component: Public module surface

The public/tested import path for this ability is `fontMath.mathFunctions`, not the internal source path. Direct imports by name must work for all functions below. The module also exposes two observable rounding globals, `_ROUND_INTEGER_FUNC` and `_ROUND_FLOAT_FUNC`, initialized to `fontTools.misc.py23.round3`; callers may save these objects and later restore them through the setter functions. The module `__all__` contains the arithmetic helpers, `factorAngle`, and `_roundNumber`; the setter functions and rounding globals remain directly importable by explicit name.

### Component: Scalar arithmetic helpers

These helpers perform plain Python arithmetic and do not add type validation.

#### `Lib.fontMath.mathFunctions.add`
**Import Path**: `from fontMath.mathFunctions import add`
```python
def add(v1: object, v2: object) -> object: ...
```
Returns `v1 + v2`. Python exceptions from the operands propagate unchanged.

#### `Lib.fontMath.mathFunctions.sub`
**Import Path**: `from fontMath.mathFunctions import sub`
```python
def sub(v1: object, v2: object) -> object: ...
```
Returns `v1 - v2`.

#### `Lib.fontMath.mathFunctions.mul`
**Import Path**: `from fontMath.mathFunctions import mul`
```python
def mul(v: object, f: object) -> object: ...
```
Returns `v * f`.

#### `Lib.fontMath.mathFunctions.div`
**Import Path**: `from fontMath.mathFunctions import div`
```python
def div(v: object, f: object) -> object: ...
```
Returns `v / f` using true division semantics.

**Raises:** `ZeroDivisionError` when the divisor raises it, such as `div(10, 0)`.

### Component: Two-coordinate point helpers

Point helpers expect indexable or unpackable two-item values. They do not require actual tuple instances and do not validate lengths beyond normal Python indexing/unpacking behavior.

#### `Lib.fontMath.mathFunctions.addPt`
**Import Path**: `from fontMath.mathFunctions import addPt`
```python
def addPt(pt1: object, pt2: object) -> tuple: ...
```
Returns `(pt1[0] + pt2[0], pt1[1] + pt2[1])`.

#### `Lib.fontMath.mathFunctions.subPt`
**Import Path**: `from fontMath.mathFunctions import subPt`
```python
def subPt(pt1: object, pt2: object) -> tuple: ...
```
Returns `(pt1[0] - pt2[0], pt1[1] - pt2[1])`.

#### `Lib.fontMath.mathFunctions.mulPt`
**Import Path**: `from fontMath.mathFunctions import mulPt`
```python
def mulPt(pt1: object, f: object) -> tuple: ...
```
Unpacks `f` as `(f1, f2)` and returns `(pt1[0] * f1, pt1[1] * f2)`.

#### `Lib.fontMath.mathFunctions.divPt`
**Import Path**: `from fontMath.mathFunctions import divPt`
```python
def divPt(pt: object, f: object) -> tuple: ...
```
Unpacks `f` as `(f1, f2)` and returns `(pt[0] / f1, pt[1] / f2)`. Division errors, including `ZeroDivisionError`, propagate from the component operations.

### Component: Angle factoring for anisotropic scaling

#### `Lib.fontMath.mathFunctions.factorAngle`
**Import Path**: `from fontMath.mathFunctions import factorAngle`
```python
def factorAngle(angle: float, f: object, func: callable) -> float: ...
```

**Parameters:**
- `angle`: angle in degrees.
- `f`: two-item factor unpacked as `(f1, f2)`.
- `func`: scalar operation called once for the y component and once for the x component, commonly `mul` or `div`.

**Returns:** the raw degree value of:
```text
degrees(atan2(func(sin(radians(angle)), f2), func(cos(radians(angle)), f1)))
```
The function does **not** normalize or wrap the result modulo 360; callers that need `0..360` normalization must apply it themselves. For example, `factorAngle(5, (2, 1.5), mul)` rounds through `_roundNumber(..., 2)` to `3.75`.

### Component: Configurable global rounding

Rounding is controlled by module-global hooks shared by all later calls in the process. Glyph, guideline, info, and transform code use this same `_roundNumber` entry point, so changing a hook affects repository-wide rounding until another setter changes it again.

#### Module globals: `_ROUND_INTEGER_FUNC` and `_ROUND_FLOAT_FUNC`
**Import Path**: `from fontMath.mathFunctions import _ROUND_INTEGER_FUNC, _ROUND_FLOAT_FUNC`

Both globals default to `fontTools.misc.py23.round3`. `_ROUND_INTEGER_FUNC` is used when `_roundNumber` is called with `ndigits is None`; `_ROUND_FLOAT_FUNC` is used when `ndigits` is not `None`.

#### `Lib.fontMath.mathFunctions.setRoundIntegerFunction`
**Import Path**: `from fontMath.mathFunctions import setRoundIntegerFunction`
```python
def setRoundIntegerFunction(func: callable) -> None: ...
```
Rebinds the module global `_ROUND_INTEGER_FUNC` to `func`. The provided object is not validated and no previous value is returned. The callable is expected to accept one numeric argument. After `setRoundIntegerFunction(fontTools.misc.fixedTools.otRound)`, examples include `_roundNumber(0.5) == 1` and `_roundNumber(-1.5) == -1`.

#### `Lib.fontMath.mathFunctions.setRoundFloatFunction`
**Import Path**: `from fontMath.mathFunctions import setRoundFloatFunction`
```python
def setRoundFloatFunction(func: callable) -> None: ...
```
Rebinds the module global `_ROUND_FLOAT_FUNC` to `func`. The provided object is not validated and no previous value is returned. The callable is expected to accept `(value, ndigits)`. After `setRoundFloatFunction(fontTools.misc.py23.round2)`, examples include `_roundNumber(0.55, 1) == 0.6` and `_roundNumber(-1.555, 2) == -1.55`.

#### `Lib.fontMath.mathFunctions._roundNumber`
**Import Path**: `from fontMath.mathFunctions import _roundNumber`
```python
def _roundNumber(value: float, ndigits: int | None = None) -> object: ...
```

**Behavior:**
- If `ndigits is None`, returns `_ROUND_INTEGER_FUNC(value)`.
- If `ndigits is not None`, returns `_ROUND_FLOAT_FUNC(value, ndigits)`.
- It does not coerce return types beyond whatever the active hook returns.

**Default examples with `round3`:**
- Integer mode: `_roundNumber(0) == 0`, `_roundNumber(0.1) == 0`, `_roundNumber(0.99) == 1`, `_roundNumber(0.499) == 0`, `_roundNumber(0.5) == 0`, `_roundNumber(-0.499) == 0`, `_roundNumber(-0.5) == 0`, `_roundNumber(1.5) == 2`, `_roundNumber(-1.5) == -2`.
- Precision mode: `_roundNumber(0.3333, None) == 0`, `_roundNumber(0.3333, 0) == 0.0`, `_roundNumber(0.3333, 1) == 0.3`, `_roundNumber(0.3333, 2) == 0.33`, `_roundNumber(0.3333, 3) == 0.333`.

The rounding globals can be restored by passing a previously saved `_ROUND_INTEGER_FUNC` or `_ROUND_FLOAT_FUNC` object back to the corresponding setter; the state is module-global rather than per caller or per object.

## Glyph geometry arithmetic

`fontMath` performs glyph-level arithmetic by building a math-ready `MathGlyph`, applying arithmetic to geometry-bearing data, and preserving left-hand glyph metadata. The public API for this ability is primarily `MathGlyph` plus a set of directly importable contour, component, anchor, image, and guideline processors used by glyph math.

### Component: `MathGlyph` arithmetic container

#### Class: `MathGlyph` (`Lib.fontMath.mathGlyph.MathGlyph`)

**Import Path**: primary `from fontMath.mathGlyph import MathGlyph`; package re-export also supports `from fontMath import MathGlyph`.

**Signature:**
```python
class MathGlyph(object):
    def __init__(self, glyph: object) -> None: ...
    def __add__(self, otherGlyph: "MathGlyph") -> "MathGlyph": ...
    def __sub__(self, otherGlyph: "MathGlyph") -> "MathGlyph": ...
    def __mul__(self, factor: float | tuple[float, float]) -> "MathGlyph": ...
    def __rmul__(self, factor: float | tuple[float, float]) -> "MathGlyph": ...
    def __div__(self, factor: float | tuple[float, float]) -> "MathGlyph": ...
    def __truediv__(self, factor: float | tuple[float, float]) -> "MathGlyph": ...
    def __rdiv__(self, factor: float | tuple[float, float]) -> "MathGlyph": ...
    def __rtruediv__(self, factor: float | tuple[float, float]) -> "MathGlyph": ...
    def round(self, digits: int | None = None) -> "MathGlyph": ...
```

**Stored data shape:** `contours` are dictionaries with `identifier` and `points`, where each point is `(segmentType, (x, y), smooth, name, identifier)`. `components` contain `baseGlyph`, a six-value `transformation` tuple `(xScale, xyScale, yxScale, yScale, xOffset, yOffset)`, and `identifier`. `anchors`, `guidelines`, and `image` are dictionary-based structures.

**`Lib.fontMath.mathGlyph.MathGlyph.__init__`:**
- `MathGlyph(None)` initializes empty `contours`, `components`, `anchors`, and `guidelines`; `image` is `{'fileName': None, 'transformation': (1, 0, 0, 1, 0, 0), 'color': None}`; `lib` is `{}`; and `name`, `unicodes`, `width`, `height`, and `note` are `None`.
- With a glyph-like object, construction reads outlines through `glyph.drawPoints(...)`, copies anchors as dicts, expands guidelines, expands image data, deep-copies the top-level lib via `dict(glyph.lib)`, and copies `name`, `unicodes` as a list, `width`, `height`, and `note`.

**Arithmetic behavior:**
- All arithmetic operators return a new `MathGlyph` and do not mutate either operand.
- Results preserve non-geometry metadata from the left operand: `name`, `unicodes` (copied when not `None`), `note`, and a deep-copied top-level `lib`. `width` and `height` are then recomputed.
- `glyph1 + glyph2` and `glyph1 - glyph2` combine `width` and `height` with scalar addition/subtraction. Contours are processed positionally by contour index and point index. Anchors, components, and guidelines are processed only for matched pairs; unmatched items are omitted. Image add/sub starts from the expanded empty image and combines images only when filenames match, preserving `fileName` and `color` from the left image.
- `glyph * factor` / `factor * glyph` and division promote a non-tuple factor to `(factor, factor)`. The x factor (`factor[0]`) is used for width and x coordinates; the y factor (`factor[1]`) is used for height and y coordinates. Division uses true division and propagates normal Python division errors, including `ZeroDivisionError`.
- Reverse division aliases (`__rdiv__`, `__rtruediv__`) use the same behavior as normal glyph division; they do not compute a numeric value divided by a glyph.
- Guideline angle math is normalized with `% 360` after add/sub and after scale/divide. For example, guideline angles `1 + 359` become `0`, `1 - 359` becomes `2`, and scaling or dividing an angle of `359` by a scalar factor normalizes back to `359` when the geometric direction is unchanged.

**Equality:** `__eq__` compares `name`, `unicodes`, `width`, `height`, `note`, `lib`, `contours`, `components`, `anchors`, `guidelines`, and `image`. If the other object lacks any required attribute, comparison returns `NotImplemented`, so equality with an unrelated object is false. `__ne__` is the negation of equality.

**`Lib.fontMath.mathGlyph.MathGlyph.round`:**
- Returns a new glyph and leaves the original unchanged.
- Rounds `width`, `height`, contour coordinates, anchor coordinates, guideline `x`/`y`, and image/component transform offsets through the repository rounding function.
- Does not round component/image scale or shear values, and does not round guideline angles.
- The result image is `None` when `self.image` is falsy; otherwise it has the same normalized image shape with rounded offsets.

### Component: Direct glyph geometry processors

These helpers are directly importable from `fontMath.mathGlyph`; they return new lists/dicts and preserve metadata from the first/left input unless stated otherwise.

#### Contours

**Import Path**: `from fontMath.mathGlyph import _processMathOneContours`
```python
def _processMathOneContours(contours1: list[dict], contours2: list[dict], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._processMathOneContours` combines contour points by matching `contours1[index]` with `contours2[index]` and point `points1[index]` with `points2[index]`. It preserves contour identifiers and point metadata from `contours1`, replacing only `(x, y)` with `func(pt1, pt2)`. It performs unchecked positional indexing; incompatible contour or point counts propagate ordinary Python errors such as `IndexError`, not a custom compatibility exception.

**Import Path**: `from fontMath.mathGlyph import _processMathTwoContours`
```python
def _processMathTwoContours(contours: list[dict], factor: tuple[float, float], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._processMathTwoContours` applies `func(pt, factor)` to every point and preserves contour identifiers plus point `segmentType`, `smooth`, `name`, and `identifier`.

**Import Path**: `from fontMath.mathGlyph import _roundContours`
```python
def _roundContours(contours: list[dict], digits: int | None = None) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._roundContours` rounds both coordinates of each point and preserves all contour/point metadata.

#### Anchors

**Import Path**: `from fontMath.mathGlyph import _processMathOneAnchors`
```python
def _processMathOneAnchors(anchorPairs: list[tuple[dict, dict]], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._processMathOneAnchors` copies each first anchor and replaces `x`/`y` with `func((x1, y1), (x2, y2))`; `name`, `identifier`, and `color` come from the first anchor.

**Import Path**: `from fontMath.mathGlyph import _processMathTwoAnchors`
```python
def _processMathTwoAnchors(anchors: list[dict], factor: tuple[float, float], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._processMathTwoAnchors` applies point math to each anchor coordinate and preserves the remaining anchor fields.

**Import Path**: `from fontMath.mathGlyph import _roundAnchors`
```python
def _roundAnchors(anchors: list[dict], digits: int | None = None) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._roundAnchors` rounds only `x` and `y`.

#### Components and images

**Import Path**: `from fontMath.mathGlyph import _processMathOneComponents`
```python
def _processMathOneComponents(componentPairs: list[tuple[dict, dict]], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._processMathOneComponents` copies each first component and combines the two six-value transformations in x/y pairs; `baseGlyph` and `identifier` come from the first component.

**Import Path**: `from fontMath.mathGlyph import _processMathTwoComponents`
```python
def _processMathTwoComponents(components: list[dict], factor: tuple[float, float], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._processMathTwoComponents` applies factor-based transform math to every component transformation and preserves other component fields.

**Import Path**: `from fontMath.mathGlyph import _roundComponents`
```python
def _roundComponents(components: list[dict], digits: int | None = None) -> list[dict]: ...
```
`Lib.fontMath.mathGlyph._roundComponents` rounds only transformation offsets `xOffset` and `yOffset`.

**Import Path**: `from fontMath.mathGlyph import _processMathTwoImage`
```python
def _processMathTwoImage(image: dict, factor: tuple[float, float], func: callable) -> dict: ...
```
`Lib.fontMath.mathGlyph._processMathTwoImage` returns `{'fileName': ..., 'transformation': ..., 'color': ...}` with transformed image matrix values and unchanged `fileName`/`color`.

**Import Path**: `from fontMath.mathGlyph import _roundImage`
```python
def _roundImage(image: dict, digits: int | None = None) -> dict: ...
```
`Lib.fontMath.mathGlyph._roundImage` returns the same normalized image shape and rounds only transformation offsets.

### Component: Guideline expansion, scaling, and rounding

#### Guideline helpers

**Import Path**: `from fontMath.mathGuideline import _expandGuideline`
```python
def _expandGuideline(guideline: dict) -> dict: ...
```
`Lib.fontMath.mathGuideline._expandGuideline` returns a copied guideline dict. If `x is None`, it sets `x = 0` and `angle = 0`; if `y is None`, it sets `y = 0` and `angle = 90`; otherwise existing coordinate and angle values are preserved.

**Import Path**: `from fontMath.mathGuideline import _processMathTwoGuidelines`
```python
def _processMathTwoGuidelines(guidelines: list[dict], factor: tuple[float, float], func: callable) -> list[dict]: ...
```
`Lib.fontMath.mathGuideline._processMathTwoGuidelines` copies each guideline, applies `func(x, factor[0])` and `func(y, factor[1])`, and recomputes `angle` with angle factoring followed by `% 360`. Anisotropic scaling therefore changes angle direction; for example, using factors `(2, 1.5)` on angle `5` produces approximately `3.75` after rounding to two decimals.

**Import Path**: `from fontMath.mathGuideline import _roundGuidelines`
```python
def _roundGuidelines(guidelines: list[dict], digits: int | None = None) -> list[dict]: ...
```
`Lib.fontMath.mathGuideline._roundGuidelines` rounds only `x` and `y`, preserving `angle`, `name`, `identifier`, `color`, and any other copied guideline fields.

For glyph add/sub, paired guideline arithmetic copies metadata from the left guideline, combines `(x, y)` as point math, combines angles as scalar math, and normalizes the result with `% 360`; unmatched guidelines are omitted from the `MathGlyph` result.

## Glyph pen conversion

`fontMath` converts glyph outlines through the UFO point-pen protocol: point-pen input is captured into `MathGlyph` contour/component structures, `MathGlyph` can replay that data to point or segment pens, and processed glyph data can be written back into a mutable glyph object.

### Component: Public pen-facing APIs on `MathGlyph`

**Import Path**: `from fontMath.mathGlyph import MathGlyph`
**Alternative public import**: `from fontMath import MathGlyph`

#### Class: `MathGlyph`

```python
class MathGlyph(object):
    def __init__(self, glyph): ...
    def getPointPen(self): ...
    def drawPoints(self, pointPen, filterRedundantPoints=False): ...
    def draw(self, pen, filterRedundantPoints=False): ...
    def extractGlyph(self, glyph, pointPen=None, onlyGeometry=False): ...
```

**Construction behavior:** when `glyph` is not `None`, construction obtains outline data by drawing the source glyph through a `MathGlyphPen` attached to the new `MathGlyph`. It also copies anchors, expanded guidelines, expanded image data, `lib`, `name`, `unicodes`, `width`, `height`, and `note`. `MathGlyph(None)` creates empty contours/components/anchors/guidelines/lib, an empty image record, and `None` name/unicodes/metrics/note.

**`getPointPen(self)`** returns a new `MathGlyphPen(self)`. The returned pen reuses the glyph’s existing `contours` and `components` lists, so later paths and components are appended; existing list contents are not replaced. Return type is `MathGlyphPen`.

**`drawPoints(self, pointPen, filterRedundantPoints=False)`** mutates `pointPen` and returns `None`. It replays each stored contour with `beginPath(identifier=...)`, each stored point with `addPoint(pt=..., segmentType=..., smooth=..., name=..., identifier=...)`, then `endPath()`. Stored components are emitted with their `baseGlyph`, `transformation`, and `identifier`. If `filterRedundantPoints` is true, output is passed through `FilterRedundantPointPen` before reaching the supplied pen.

**`draw(self, pen, filterRedundantPoints=False)`** mutates a segment pen and returns `None`. It performs point-pen replay through a segment-pen adapter compatible with `fontTools.pens.pointPen.PointToSegmentPen`, so `filterRedundantPoints` has the same meaning as in `drawPoints`.

**`extractGlyph(self, glyph, pointPen=None, onlyGeometry=False)`** writes this `MathGlyph` into `glyph` and returns the same `glyph` object. If `pointPen` is `None`, it uses `glyph.getPointPen()`; otherwise it draws to the supplied point pen while still mutating/clearing the destination glyph object. Before drawing, it calls exactly the destination’s contour, component, anchor, and guideline clear operations and clears `glyph.lib`; there is no separate image-clear operation. Outlines are always written through redundant-point filtering. After drawing, it assigns copied anchors, guidelines in sparse UFO-style form, image as either `None` or a dict with `fileName`, `color`, and six affine transform fields, a deep-copied lib, `width`, `height`, and `note`. When `onlyGeometry` is `False`, it also assigns `glyph.name = self.name` and unconditionally assigns `glyph.unicodes = list(self.unicodes)`; if `self.unicodes is None`, the resulting `TypeError` is not suppressed. When `onlyGeometry` is `True`, destination `name` and `unicodes` are left untouched, but the other fields above are still rewritten.

### Component: Capturing point-pen input with `MathGlyphPen`

**Import Path**: `from fontMath.mathGlyph import MathGlyphPen`

```python
class MathGlyphPen(AbstractPointPen):
    def __init__(self, glyph=None): ...
    def beginPath(self, identifier=None): ...
    def addPoint(self, pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs): ...
    def endPath(self): ...
    def addComponent(self, baseGlyph, transformation, identifier=None, **kwargs): ...
```

`MathGlyphPen` builds the contour/component data shape used by `MathGlyph`. With `glyph=None`, it owns fresh public `contours` and `components` lists. With a glyph argument, it stores into that glyph’s existing `contours` and `components` lists.

All point-pen methods mutate the pen and return `None`. `beginPath(identifier=None)` starts a buffered contour. `addPoint(...)` accepts extra keyword arguments for point-pen compatibility and ignores them. `addComponent(...)` also accepts and ignores extra keyword arguments, appending a component dict with keys `baseGlyph`, `transformation`, and `identifier`.

On `endPath()`, the buffered contour is appended as a dict with keys `identifier` and `points`; each point tuple is stored as `(segmentType, pt, smooth, name, identifier)`. If the contour contains at least one on-curve point (`segmentType is not None`), leading off-curves are moved to the end so storage starts on-curve. If the contour has no on-curve points, its off-curve order is preserved. Incoming `"line"` on-curves are stored in curve-compatible form: the line on-curve becomes a `"curve"` point with the original point metadata, and redundant off-curves are inserted at the previous on-curve and the line endpoint. For the first line in a closed all-line contour, those redundant off-curves are placed at the end of the stored point list to preserve closure order.

### Component: Cleaning normalized contours with `FilterRedundantPointPen`

**Import Path**: `from fontMath.mathGlyph import FilterRedundantPointPen`

```python
class FilterRedundantPointPen(AbstractPointPen):
    def __init__(self, anotherPointPen): ...
    def beginPath(self, identifier=None, **kwargs): ...
    def addPoint(self, pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs): ...
    def endPath(self): ...
    def addComponent(self, baseGlyph, transformation, identifier=None, **kwargs): ...
```

`FilterRedundantPointPen` wraps another point pen and removes only the redundant off-curve patterns used by `MathGlyphPen` to represent straight lines. Its methods mutate the wrapped pen and return `None`. `beginPath` resets the internal contour buffer and forwards the contour identifier. `addPoint` accepts and ignores extra keyword arguments while buffering points until `endPath`. `addComponent` accepts and ignores extra keyword arguments and passes `baseGlyph`, `transformation`, and `identifier` through unchanged.

At `endPath`, buffered points are forwarded to the wrapped pen after cleanup, followed by `endPath()`. A `"curve"` point is rewritten as a `"line"` point when it is preceded by exactly two off-curves whose coordinates equal the previous on-curve and the current on-curve; those off-curves are omitted. The same redundancy rule applies across the contour wraparound for the first on-curve by considering trailing off-curves at the end of the buffered contour. Non-redundant off-curves and all point metadata (`smooth`, `name`, `identifier`) are preserved.

## Contour normalization and cleanup

`fontMath` uses point-pen adapters to normalize incoming outlines into the contour schema used by glyph math, then remove the redundant curve data that represents straight lines when outlines are written back out. The public classes for this workflow are imported from `fontMath.mathGlyph`; their fully qualified traceability names are `Lib.fontMath.mathGlyph.MathGlyphPen` and `Lib.fontMath.mathGlyph.FilterRedundantPointPen`.

### Component: Normalizing incoming contours with `MathGlyphPen`

**Import Path**: `from fontMath.mathGlyph import MathGlyphPen`

#### Class: `Lib.fontMath.mathGlyph.MathGlyphPen`

```python
class MathGlyphPen(AbstractPointPen):
    def __init__(self, glyph=None): ...
    def beginPath(self, identifier=None): ...
    def addPoint(self, pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs): ...
    def endPath(self): ...
    def addComponent(self, baseGlyph, transformation, identifier=None, **kwargs): ...
```

`MathGlyphPen` builds math-glyph outline data from the UFO point-pen protocol.

**State and output schema:**
- With `glyph=None`, `Lib.fontMath.mathGlyph.MathGlyphPen.__init__` creates pen-owned `contours` and `components` lists. With a glyph object, those attributes reference `glyph.contours` and `glyph.components` so drawing into the pen mutates the glyph’s storage.
- `contours` is a list of dictionaries shaped as `{"identifier": contourIdentifier, "points": normalizedPoints}`.
- Each stored point is a 5-tuple `(segmentType, pt, smooth, name, identifier)`.
- `components` is a list of dictionaries shaped as `{"baseGlyph": baseGlyph, "transformation": transformation, "identifier": identifier}`.

**Method behavior:**
- `Lib.fontMath.mathGlyph.MathGlyphPen.beginPath(identifier=None)` starts a new contour buffer, records the contour identifier, and returns `None`.
- `Lib.fontMath.mathGlyph.MathGlyphPen.addPoint(pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs)` buffers one point and ignores extra keyword arguments. Off-curves use `segmentType=None`. It returns `None`.
- `Lib.fontMath.mathGlyph.MathGlyphPen.endPath()` appends one contour dictionary to `self.contours` using the current buffer and current contour identifier, then returns `None`. It does not start a new path; callers should call `beginPath` before collecting another contour. Ending an empty path appends a contour with an empty `points` list.
- `addComponent(baseGlyph, transformation, identifier=None, **kwargs)` appends the component dictionary described above and returns `None`.

**Normalization rules:**
- If the buffered contour contains at least one on-curve point (`segmentType is not None`), all leading off-curves are moved to the end until the first stored point is on-curve. If the contour contains no on-curve points, point order is preserved and no on-curve is synthesized.
- Incoming points whose `segmentType` is not `"line"` are preserved in the stored point tuple shape, except for the possible leading-off-curve rotation described above.
- Each incoming `"line"` on-curve is stored as a `"curve"` on-curve with two synthetic off-curves. The synthetic off-curves have `segmentType=None`, `smooth=False`, `name=None`, and `identifier=None`; their coordinates are the previous on-curve coordinate and the line endpoint coordinate.
- For a `"line"` that is first after normalization, those two synthetic off-curves are appended at the end of the stored contour rather than inserted before the first point. This preserves closed-contour semantics for the cleanup pen.

### Component: Removing redundant line-as-curve data with `FilterRedundantPointPen`

**Import Path**: `from fontMath.mathGlyph import FilterRedundantPointPen`

#### Class: `Lib.fontMath.mathGlyph.FilterRedundantPointPen`

```python
class FilterRedundantPointPen(AbstractPointPen):
    def __init__(self, anotherPointPen): ...
    def beginPath(self, identifier=None, **kwargs): ...
    def addPoint(self, pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs): ...
    def endPath(self): ...
    def addComponent(self, baseGlyph, transformation, identifier=None, **kwargs): ...
```

`FilterRedundantPointPen` wraps another point pen and converts the redundant curve representation produced by `MathGlyphPen` back into ordinary line points when possible.

**Method behavior and forwarding order:**
- `Lib.fontMath.mathGlyph.FilterRedundantPointPen.__init__(anotherPointPen)` stores the wrapped pen and prepares an empty contour buffer.
- `Lib.fontMath.mathGlyph.FilterRedundantPointPen.beginPath(identifier=None, **kwargs)` clears the filter’s point buffer, immediately calls the wrapped pen’s `beginPath(identifier=identifier)`, ignores other keyword arguments, and returns `None`.
- `Lib.fontMath.mathGlyph.FilterRedundantPointPen.addPoint(pt, segmentType=None, smooth=False, name=None, identifier=None, **kwargs)` buffers the point and returns `None`; points are not forwarded until `endPath`.
- `Lib.fontMath.mathGlyph.FilterRedundantPointPen.endPath()` forwards cleaned `addPoint(pt, segmentType=..., smooth=..., name=..., identifier=...)` calls to the wrapped pen, then calls the wrapped pen’s `endPath()`, and returns `None`. Calling `endPath()` with no buffered points raises `IndexError`.
- `addComponent(baseGlyph, transformation, identifier=None, **kwargs)` is not buffered; it directly calls the wrapped pen as `addComponent(baseGlyph, transformation, identifier)` and returns `None`.

**Cleanup rules:**
- A `"curve"` point is rewritten to `"line"` only when it is immediately associated with exactly two redundant off-curves whose coordinates match the previous on-curve and the current on-curve. Those two off-curves are dropped.
- The same redundancy rule applies to the first on-curve of a closed contour by inspecting exactly two trailing off-curves at the end of the buffered contour. If they match the last on-curve and first on-curve positions, the first `"curve"` is emitted as a `"line"` and the trailing off-curves are omitted.
- Non-redundant off-curves, non-curve segment types, smooth flags, names, point identifiers, and contour identifiers are preserved in the forwarded point-pen calls.

### Component: Interaction with `MathGlyph` output paths

`MathGlyph.drawPoints(pointPen, filterRedundantPoints=True)` wraps the destination point pen in `FilterRedundantPointPen` before replaying stored contours and components. `MathGlyph.extractGlyph(...)` always draws through this cleanup wrapper when rehydrating outlines. Thus, `MathGlyphPen` is the normalization entry point for contours, while `FilterRedundantPointPen` is the matching cleanup layer for point-pen output, including direct forwarding of components.

## Anchor, component, guideline, and image pairing

`fontMath` pairs non-contour glyph substructures before interpolation-style arithmetic so compatible anchors, components, guidelines, and images can be processed while unmatched data is ignored. These helpers are importable from the public `fontMath.mathGlyph` and `fontMath.mathGuideline` modules even though their historical qualified names include `Lib.fontMath...`.

### Component: Anchor and component pairing

#### `_anchorTree`
**Import Path**: `from fontMath.mathGlyph import _anchorTree`

Qualified symbol: `Lib.fontMath.mathGlyph._anchorTree`

```python
def _anchorTree(anchors: list) -> "OrderedDict": ...
```

**Parameters:** `anchors` is an iterable of dict-like anchors. Each anchor must contain `"x"` and `"y"`; `"name"`, `"identifier"`, and `"color"` are optional.

**Returns:** an `OrderedDict` keyed by anchor name. Missing names are grouped under key `None`. Each value is a list of `(identifier, x, y, color)` tuples in the original anchor order. First-seen name order is preserved.

**Raises:** no custom exceptions; missing required coordinate keys propagate `KeyError`.

#### `_pairAnchors`
**Import Path**: `from fontMath.mathGlyph import _pairAnchors`

Qualified symbol: `Lib.fontMath.mathGlyph._pairAnchors`

```python
def _pairAnchors(anchorDict1: dict, anchorDict2: dict) -> list: ...
```

**Parameters:** dictionaries in the shape returned by `_anchorTree`: keys are names and values are lists of `(identifier, x, y, color)` tuples.

**Returns:** a list of `(anchor1, anchor2)` pairs. Each anchor in the pair is rebuilt as a dict with keys `"name"`, `"identifier"`, `"x"`, `"y"`, and `"color"`.

**Behavior:** pairing iterates names in `anchorDict1` order and only considers names also present in `anchorDict2`. For each shared name, exact identifier matches, including `None`, are appended first in the order of the first list; matched items are removed. Any remaining anchors for that name are then paired positionally from the front of both remaining lists. Unmatched anchors are dropped. This function consumes the per-name lists inside the supplied dictionaries by removing matched and positional entries; callers that need the original lists must pass copies.

#### `_pairComponents`
**Import Path**: `from fontMath.mathGlyph import _pairComponents`

Qualified symbol: `Lib.fontMath.mathGlyph._pairComponents`

```python
def _pairComponents(components1: list, components2: list) -> list: ...
```

**Parameters:** component dicts must contain `"baseGlyph"` and `"identifier"`; returned component objects are the original dicts, so their other fields, such as `"transformation"`, are preserved.

**Returns:** a list of `(component1, component2)` tuples.

**Behavior:** the top-level input sequences are copied, so the caller's original lists are not mutated. First, components are paired by matching both `baseGlyph` and `identifier`, emitted in `components1` order. Remaining components are then paired by matching `baseGlyph` only, again in remaining `components1` order and using the first compatible remaining item from `components2`. Components with no compatible base glyph are ignored.

### Component: Image normalization, pairing, and math

#### `_expandImage`
**Import Path**: `from fontMath.mathGlyph import _expandImage`

Qualified symbol: `Lib.fontMath.mathGlyph._expandImage`

```python
def _expandImage(image: object | None) -> dict: ...
```

**Returns:** a new normalized image dict with exactly `"fileName"`, `"transformation"`, and `"color"`.

**Behavior:** `None` expands to `{"fileName": None, "transformation": (1, 0, 0, 1, 0, 0), "color": None}`. If `image` has a `naked()` method, that object is used. Non-`None` images must provide `image["fileName"]`; `"color"` and transform fields are optional. Missing transform fields default to identity values in fixed order `xScale`, `xyScale`, `yxScale`, `yScale`, `xOffset`, `yOffset`.

#### `_compressImage`
**Import Path**: `from fontMath.mathGlyph import _compressImage`

Qualified symbol: `Lib.fontMath.mathGlyph._compressImage`

```python
def _compressImage(image: dict) -> dict | None: ...
```

**Parameters:** `image` must contain `"fileName"`, `"transformation"`, and `"color"`; `"transformation"` is read as a six-tuple in `(xScale, xyScale, yxScale, yScale, xOffset, yOffset)` order.

**Returns:** `None` when `image["fileName"] is None` (via a bare return). Otherwise returns a new dict containing `"fileName"`, `"color"`, and the six expanded transform keys. The input dict is not modified.

#### `_pairImages`
**Import Path**: `from fontMath.mathGlyph import _pairImages`

Qualified symbol: `Lib.fontMath.mathGlyph._pairImages`

```python
def _pairImages(image1: dict, image2: dict) -> tuple: ...
```

**Behavior:** returns `(image1, image2)` when the two `"fileName"` values are equal. If filenames differ, the exact mismatch sentinel is the empty tuple `()`, not `None` or `False`. Transform and color differences do not affect pairing.

#### `_processMathOneImage`
**Import Path**: `from fontMath.mathGlyph import _processMathOneImage`

Qualified symbol: `Lib.fontMath.mathGlyph._processMathOneImage`

```python
def _processMathOneImage(imagePair: tuple, func: callable) -> dict: ...
```

**Parameters:** `imagePair` is a two-item tuple of expanded image dicts. `func` combines two 2D tuples, such as the point addition/subtraction helpers.

**Returns:** a new expanded image dict. `"fileName"` and `"color"` come from the first image. The transformation is combined with the same grouped affine rule used for components: apply `func` to `(xScale, yScale)`, `(xyScale, yxScale)`, and `(xOffset, yOffset)`, then return the six-tuple in `(xScale, xyScale, yxScale, yScale, xOffset, yOffset)` order.

### Component: Guideline compression, pairing, and math

Guideline helpers operate on normalized guideline dicts with explicit `"x"`, `"y"`, and `"angle"` values, as produced by guideline expansion elsewhere in the library.

#### `_compressGuideline`
**Import Path**: `from fontMath.mathGuideline import _compressGuideline`

Qualified symbol: `Lib.fontMath.mathGuideline._compressGuideline`

```python
def _compressGuideline(guideline: dict) -> dict: ...
```

**Parameters:** `guideline` must contain `"x"`, `"y"`, and `"angle"`; other fields are preserved.

**Returns:** a copied guideline dict. The input dict is not mutated.

**Behavior:** if `x == 0` and `angle in (0, 180)`, the returned dict has `"x" = None` and `"angle" = None`, while `"y"` is preserved. Else, if `y == 0` and `angle in (90, 270)`, the returned dict has `"y" = None` and `"angle" = None`, while `"x"` is preserved. Other guidelines are returned unchanged apart from copying.

#### `_pairGuidelines`
**Import Path**: `from fontMath.mathGuideline import _pairGuidelines`

Qualified symbol: `Lib.fontMath.mathGuideline._pairGuidelines`

```python
def _pairGuidelines(guidelines1: list, guidelines2: list) -> list: ...
```

**Returns:** a list of `(guideline1, guideline2)` pairs using the original guideline dicts.

**Behavior:** the top-level input lists are copied before matching, so caller-owned lists are not mutated. Pairing is greedy: after each match, the matched guideline is removed from the working copies. Passes run in this exact priority order, and matches within each pass follow `guidelines1` order while taking the first compatible remaining item from `guidelines2`:
1. `("name", "identifier", "x", "y", "angle")`
2. `("name", "identifier")`
3. `("name", "x", "y", "angle")`
4. `("identifier", "x", "y", "angle")`
5. `("name",)`
6. `("identifier",)`

Attribute comparison uses each guideline's `.get(...)`, so absent optional fields compare as `None`. Unmatched guidelines are ignored.

#### `_processMathOneGuidelines`
**Import Path**: `from fontMath.mathGuideline import _processMathOneGuidelines`

Qualified symbol: `Lib.fontMath.mathGuideline._processMathOneGuidelines`

```python
def _processMathOneGuidelines(guidelinePairs: list, ptFunc: callable, func: callable) -> list: ...
```

**Parameters:** each paired guideline must contain `"x"`, `"y"`, and `"angle"`. `ptFunc` combines `(x, y)` coordinate pairs; `func` combines scalar angles.

**Returns:** a new list of guideline dicts. Each result starts as a copy of the first guideline in the pair, preserving metadata such as `"name"`, `"identifier"`, and `"color"`. The result coordinates are `ptFunc((x1, y1), (x2, y2))`; the result angle is `func(angle1, angle2) % 360`.

Together, `Lib.fontMath.mathGlyph._anchorTree`, `Lib.fontMath.mathGlyph._compressImage`, `Lib.fontMath.mathGlyph._expandImage`, `Lib.fontMath.mathGlyph._pairAnchors`, `Lib.fontMath.mathGlyph._pairComponents`, `Lib.fontMath.mathGlyph._pairImages`, `Lib.fontMath.mathGlyph._processMathOneImage`, `Lib.fontMath.mathGuideline._compressGuideline`, `Lib.fontMath.mathGuideline._pairGuidelines`, and `Lib.fontMath.mathGuideline._processMathOneGuidelines` define the pairing contract used by glyph and info arithmetic for non-contour substructures.

## Font info interpolation

`fontMath` performs font-wide interpolation with `MathInfo`, a copy-based wrapper for UFO-style info objects. It applies arithmetic to supported numeric info attributes, uses directional scaling for x/y-sensitive fields, processes guidelines with the same pairing rules used elsewhere in the library, and maintains a derived PostScript weight name from the OS/2 weight class.

### Component: public `MathInfo` wrapper

**Import Path**: `from fontMath.mathInfo import MathInfo` (canonical module import); also supported: `from fontMath import MathInfo`.

#### Class: `Lib.fontMath.mathInfo.MathInfo`

```python
class MathInfo(object):
    def __init__(self, infoObject): ...
    def copy(self): ...
    def __add__(self, otherInfo): ...
    def __sub__(self, otherInfo): ...
    def __mul__(self, factor): ...
    def __div__(self, factor): ...
    def round(self, digits=None): ...
    def extractInfo(self, otherInfoObject): ...
```

`MathInfo` copies every attribute present on `infoObject` that is supported by the module’s info-attribute policy table. That table controls both arithmetic direction and extraction formatting. Important supported fields include font metrics (`unitsPerEm`, `descender`, `xHeight`, `capHeight`, `ascender`), angle fields (`italicAngle`, `postscriptSlantAngle`), OpenType OS/2 and hhea/vhea metrics, and PostScript numeric/list values such as `postscriptBlueValues`, `postscriptStemSnapH`, `postscriptStemSnapV`, `postscriptBlueScale`, `postscriptDefaultWidthX`, and `postscriptNominalWidthX`.

#### `Lib.fontMath.mathInfo.MathInfo.__init__`

```python
def __init__(self, infoObject): ...
```

**Parameters:**
- `infoObject`: an info-like object. It may omit individual supported numeric attributes, but it must expose a `guidelines` attribute, even if that value is `None`.

**Behavior and errors:**
- If `infoObject` has no `guidelines` attribute, construction raises `AttributeError` from that missing attribute access.
- If `infoObject` is already a `MathInfo`, guidelines are copied as new plain dictionaries.
- Otherwise, `infoObject.guidelines is None` becomes `self.guidelines = []`; non-`None` guidelines are normalized so sparse horizontal/vertical UFO guidelines get explicit `x`, `y`, and `angle` values (`x=None` becomes `x=0, angle=0`; `y=None` becomes `y=0, angle=90`).
- The constructor does not synthesize missing numeric attributes. Missing attributes and attributes explicitly set to `None` are treated as undefined during later arithmetic.

#### Copying and arithmetic

```python
def copy(self): ...
def __add__(self, otherInfo): ...
def __sub__(self, otherInfo): ...
def __mul__(self, factor): ...
def __div__(self, factor): ...
```

**Returns:** each arithmetic operation returns a new `MathInfo`; the operands are not mutated. `copy()` returns `MathInfo(self)`, including copied guideline dictionaries.

**Operators and aliases:**
- `+` and `-` combine two `MathInfo` objects attribute-by-attribute.
- `*` and reflected `*` scale by `factor`.
- `/` is supported through `__truediv__ = __div__`; reverse division aliases are also present and use the same implementation.
- Scalar factors are promoted to `(factor, factor)`. Tuple factors are interpreted as `(xFactor, yFactor)`.
- Division by a zero scalar or by a tuple containing a zero in a used position propagates Python’s `ZeroDivisionError`.

**Attribute math rules:**
- Each supported attribute is x-scaled, y-scaled, or angle-scaled according to the shared info-attribute policy table. Angle-scaled fields use anisotropic angle factoring rather than plain multiplication or division.
- List-valued numeric attributes are processed element-by-element only when both operands provide same-length lists. If a combination cannot produce a value, the result keeps the copied first operand’s current value when it already has one; otherwise the attribute remains absent or `None` as copied.
- For addition, if exactly one side has a defined value, that value is carried into the result.
- For subtraction, if exactly one side is undefined, scalar attributes become `0`. Number-list attributes are not replaced with `0`: a defined list on the left remains unchanged, while an undefined left side remains `None` or absent.
- Guideline arithmetic uses the same guideline pairing/drop rules as the guideline component: only paired guidelines are processed, unmatched guidelines are omitted, and combined guideline angles are normalized modulo `360`.

#### Derived `postscriptWeightName`

After every arithmetic operation and after `round()`, `postscriptWeightName` is recomputed from `openTypeOS2WeightClass`. If the weight class is absent or `None`, the name is set to `None`. Otherwise the class is rounded to the nearest hundred with Python-2-style half rounding, clamped to `100..900`, then mapped as:

`100: "Thin"`, `200: "Extra-light"`, `300: "Light"`, `400: "Normal"`, `500: "Medium"`, `600: "Semi-bold"`, `700: "Bold"`, `800: "Extra-bold"`, `900: "Black"`.

Examples: `549 -> "Medium"`, `550 -> "Semi-bold"`, `449 -> "Normal"`, below `100 -> "Thin"`, above `900 -> "Black"`.

#### `Lib.fontMath.mathInfo.MathInfo.round`

```python
def round(self, digits=None): ...
```

**Returns:** a new `MathInfo`; the original object is not modified.

**Behavior:**
- Rounds most supported scalar values and list entries through the repository-wide rounding hook, forwarding `digits` except for angle-class attributes.
- Angle-class attributes are rounded in integer mode and ignore the `digits` argument.
- `postscriptBlueScale` and `italicAngle` are explicitly excluded from rounding.
- Guidelines are rounded by rounding only `x` and `y`; guideline `angle`, `name`, `identifier`, and `color` are preserved.
- `postscriptWeightName` is recomputed from the rounded `openTypeOS2WeightClass`.

#### Extraction and comparison surface

```python
def extractInfo(self, otherInfoObject): ...
def __lt__(self, other): ...
def __eq__(self, other): ...
```

`extractInfo()` mutates `otherInfoObject` and returns `None`. For every supported attribute present on `self`, it assigns a value to the destination. Formatter/clamping rules run only when the value is not `None`; attributes whose value is `None` are still written as `None`. If `self` has `postscriptWeightName`, it is assigned separately after the supported-attribute loop. Extraction is where output-safe formatting such as integer coercion, non-negative clamping, width-class clamping to `1..9`, and list formatting is applied.

Equality compares the complete `__dict__` key set and corresponding values. Ordering supports rich comparisons such as `<` and `>` by first comparing attribute-key sets, then comparing values in stored-attribute order. Guidelines are ordered as lists of dictionaries: list length is compared first, then each guideline’s key set, then per-key values. These comparisons are value-based, not object-identity based.

## Info value formatting and extraction

`fontMath` finishes `MathInfo` workflows by rounding computed info values when requested and by formatting supported attributes into UFO/OpenType-safe values before assigning them to another info object.

### Component: verified extraction surface

**Import Path**: `from fontMath.mathInfo import MathInfo`
**Also exported**: `from fontMath import MathInfo`

#### Class: `MathInfo`

```python
class MathInfo(object):
    def __init__(self, infoObject: object) -> None: ...
    def round(self, digits: int | None = None) -> "MathInfo": ...
    def extractInfo(self, otherInfoObject: object) -> None: ...
```

`MathInfo` copies only supported info attributes that actually exist on the source object. The same supported-attribute table drives copying, arithmetic, rounding, and extraction.

#### `round(self, digits=None) -> MathInfo`

Returns a new `MathInfo` and does not mutate the original instance. For supported attributes present on the copied object:

- `postscriptBlueScale` and `italicAngle` are left unchanged.
- `None` values remain `None`.
- List values are rounded element-by-element with `fontMath.mathFunctions._roundNumber(value, digits)`.
- Non-list numeric values are rounded with `_roundNumber(value, digits)`, except angle-directed fields use `_roundNumber(value)` without the `digits` argument.
- `guidelines` are rounded separately: only guideline `x` and `y` values are rounded; guideline `angle` and metadata are preserved.
- After rounding, `postscriptWeightName` is derived again from the rounded `openTypeOS2WeightClass` when that weight-class attribute exists.

#### `extractInfo(self, otherInfoObject) -> None`

Mutates `otherInfoObject` in place and returns `None`.

Extraction iterates the supported info attribute names, but **skips any attribute that is not present on `self`**. For each present attribute:

- if the value is `None`, assign `None` to `otherInfoObject.attr`;
- otherwise apply that attribute’s extraction formatter, then assign the formatted value;
- after the supported-attribute loop, copy `self.postscriptWeightName` to `otherInfoObject.postscriptWeightName` if `self` has that attribute.

`extractInfo` does **not** write `guidelines`; guidelines participate in `MathInfo` construction, math, and `round()`, but are not extracted by this method.

No custom exception type is raised by `round()` or `extractInfo()`. Normal Python errors from unsupported numeric values or failed destination attribute assignment may propagate.

### Component: supported attribute and formatting policy

The internal `_infoAttrs` policy table must contain exactly these supported attribute names. Each entry associates an extraction formatter with a math factor direction; for this ability, the formatter behavior is the important output contract.

| Extraction policy | Attributes |
| --- | --- |
| Non-negative number; clamp values below `0` to `0`, otherwise preserve numeric form | `unitsPerEm` |
| Number; convert to `int(value)` only when numerically integral, otherwise preserve the value | `descender`, `xHeight`, `capHeight`, `ascender`, `italicAngle`, `postscriptSlantAngle`, `postscriptUnderlineThickness`, `postscriptUnderlinePosition`, `postscriptBlueFuzz`, `postscriptBlueShift`, `postscriptDefaultWidthX`, `postscriptNominalWidthX` |
| Integer; round with `_roundNumber(value)` | `openTypeHheaAscender`, `openTypeHheaDescender`, `openTypeHheaLineGap`, `openTypeHheaCaretSlopeRise`, `openTypeHheaCaretSlopeRun`, `openTypeHheaCaretOffset`, `openTypeOS2TypoAscender`, `openTypeOS2TypoDescender`, `openTypeOS2TypoLineGap`, `openTypeOS2SubscriptXSize`, `openTypeOS2SubscriptYSize`, `openTypeOS2SubscriptXOffset`, `openTypeOS2SubscriptYOffset`, `openTypeOS2SuperscriptXSize`, `openTypeOS2SuperscriptYSize`, `openTypeOS2SuperscriptXOffset`, `openTypeOS2SuperscriptYOffset`, `openTypeOS2StrikeoutSize`, `openTypeOS2StrikeoutPosition`, `openTypeVheaVertTypoAscender`, `openTypeVheaVertTypoDescender`, `openTypeVheaVertTypoLineGap`, `openTypeVheaCaretSlopeRise`, `openTypeVheaCaretSlopeRun`, `openTypeVheaCaretOffset` |
| Non-negative integer; round with `_roundNumber(value)`, then clamp below `0` to `0` | `openTypeHeadLowestRecPPEM`, `openTypeOS2WinAscent`, `openTypeOS2WinDescent` |
| OS/2 width class; round with Python-2-style `round2(value)`, convert to `int`, then clamp to `1..9` | `openTypeOS2WidthClass` |
| OS/2 weight class; round with `_roundNumber(value)`, then clamp below `0` to `0` with no upper clamp | `openTypeOS2WeightClass` |
| Number list; apply the “Number” rule to each element | `postscriptBlueValues`, `postscriptOtherBlues`, `postscriptFamilyBlues`, `postscriptFamilyOtherBlues`, `postscriptStemSnapH`, `postscriptStemSnapV` |
| Float; return `float(value)` | `postscriptBlueScale` |

Concrete special cases:

- Width class examples: `-2 -> 1`, `0 -> 1`, `5.4 -> 5`, `9.6 -> 9`, `12 -> 9`.
- Weight class examples: `-20 -> 0`, `0 -> 0`, `50.4 -> 50`, `90.6 -> 91`, `120 -> 120`.
- Integral-number formatting preserves integers for values such as `16.0 -> 16`, but keeps non-integral floats as floats.

### Component: module-level number-list constant

**Import Path**: `from fontMath.mathInfo import _numberListAttrs`

```python
_numberListAttrs: set[str]
```

`_numberListAttrs` is a module-level `set` containing exactly the supported attribute names whose extraction formatter is the number-list formatter:

```python
{
    "postscriptBlueValues",
    "postscriptOtherBlues",
    "postscriptFamilyBlues",
    "postscriptFamilyOtherBlues",
    "postscriptStemSnapH",
    "postscriptStemSnapV",
}
```

This set also determines subtraction behavior when one side is undefined: number-list attributes remain `None` rather than becoming scalar `0` in the undefined-result case.

### Component: derived `postscriptWeightName`

`postscriptWeightName` is not part of the supported numeric attribute table and is not formatted by `extractInfo`. It is derived during arithmetic and `round()` from `openTypeOS2WeightClass`, then `extractInfo` merely copies the existing value if present.

Derivation contract:

1. Round `openTypeOS2WeightClass` to the nearest hundred with `fontTools.misc.py23.round2(value, -2)`.
2. Clamp the rounded class to `100..900`.
3. Map the class as follows: `100: "Thin"`, `200: "Extra-light"`, `300: "Light"`, `400: "Normal"`, `500: "Medium"`, `600: "Semi-bold"`, `700: "Bold"`, `800: "Extra-bold"`, `900: "Black"`.

Examples: `549 -> "Medium"`, `550 -> "Semi-bold"`, classes below `100` map to `"Thin"`, and classes above `900` map to `"Black"`.

## Kerning and group math

`fontMath` provides a group-aware kerning container that stores explicit kerning pairs, keeps only UFO kerning groups, resolves glyph-to-group fallback values, applies arithmetic, and writes the resulting kerning/groups back to a font-like object.

### Component: `MathKerning` public container

**Import Path**: canonical: `from fontMath.mathKerning import MathKerning`; also re-exported as `from fontMath import MathKerning`.

#### Class: `MathKerning` (`Lib.fontMath.mathKerning.MathKerning`)

```python
class MathKerning(object):
    def __init__(self, kerning=None, groups=None): ...
```

**Parameters:**
- `kerning`: mapping from `(side1, side2)` tuples to numeric kerning values. `None` is treated as `{}`.
- `groups`: mapping from group names to glyph-name sequences. `None` is treated as `{}`.

Only groups whose names start with `"public.kern1."` or `"public.kern2."` participate in kerning behavior. Construction immediately performs the same state setup as `update(kerning)` and `updateGroups(groups)`.

```python
def update(self, kerning): ...
def updateGroups(self, groups): ...
```
- `update` replaces the explicit kerning store with `dict(kerning)`.
- `updateGroups` clears all previous group state, stores list copies for recognized kerning groups, rebuilds side-1 and side-2 group dictionaries, and rebuilds glyph-to-group lookup maps. If a glyph appears in multiple recognized groups on the same side, the lookup uses the last matching group encountered in the input mapping iteration order. Non-kerning groups are ignored.

### Component: lookup, membership, and pair classification

```python
def __contains__(self, pair): ...
def __getitem__(self, pair): ...
def get(self, pair): ...
def guessPairType(self, pair): ...
```

- `pair` is always a two-item tuple `(side1, side2)`.
- `__contains__` checks only explicitly stored kerning pairs; fallback-resolved group pairs do not make a pair “contained”.
- `__getitem__` and `get` perform group-aware lookup and return `0` when no value resolves. `get` has no default-value parameter.
- Lookup order is: exact explicit pair; `(side1Group, side2)`; `(side1, side2Group)`; `(side1Group, side2Group)`; otherwise `0`. If an input side is already a prefixed group name, it is treated as that side’s group for fallback lookup.

`guessPairType(pair)` returns `(side1Type, side2Type)`, where each value is one of `"glyph"`, `"group"`, or `"exception"`:
- For an exact explicit pair, a side is `"group"` when the side string is itself its side’s group name, `"exception"` when the glyph belongs to a side group, and otherwise `"glyph"`.
- If there is no exact pair but `(side1Group, side2)` is explicit, side 1 is `"group"`; side 2 is `"exception"` only when side 2 is a glyph belonging to a side-2 group rather than the side-2 group name itself.
- Symmetrically, if `(side1, side2Group)` is explicit, side 2 is `"group"`; side 1 is `"exception"` only when side 1 is a glyph belonging to a side-1 group rather than the side-1 group name itself.
- If no relevant explicit pair exists, any side with group membership is classified as `"group"`; otherwise it remains `"glyph"`.

### Component: collection access and copying

```python
def keys(self): ...
def values(self): ...
def items(self): ...
def groups(self): ...
def copy(self): ...
```

- `Lib.fontMath.mathKerning.MathKerning.keys`, `Lib.fontMath.mathKerning.MathKerning.values`, and `Lib.fontMath.mathKerning.MathKerning.items` return the underlying explicit kerning dictionary views. They do not enumerate fallback-resolved glyph pairs.
- `Lib.fontMath.mathKerning.MathKerning.groups` returns a deep copy of the stored recognized kerning groups only; mutating the returned mapping or lists must not mutate the `MathKerning` instance.
- `Lib.fontMath.mathKerning.MathKerning.copy` returns a new `MathKerning` initialized from the current explicit kerning and recognized groups.

### Component: arithmetic and cleanup

```python
def __add__(self, other): ...
def __sub__(self, other): ...
def __mul__(self, factor): ...
def __rmul__(self, factor): ...
def __div__(self, factor): ...
__truediv__ = __div__
def addTo(self, value): ...
def round(self, multiple=1): ...
def cleanup(self): ...
```

`+` and `-` combine two `MathKerning` objects over the union of their explicit pair keys. For every key in that union, each operand is read with fallback-aware `get(pair)`, then the numeric values are added or subtracted. The returned object is cleaned with `cleanup()` before it is returned.

Group handling for `+` and `-` is part of the result contract: if the two recognized group mappings are equal, or if one side has no recognized groups, the equal/non-empty mapping is used. If both sides have differing recognized groups, the result contains the union of group names, and each group’s glyph list is the sorted union of glyph names from both operands.

`*`, right-`*`, `/`, and true division apply the scalar operation to every explicitly stored kerning value and then call `cleanup()` on the result. If `factor` is a tuple, only `factor[0]` is used. Division uses true division and propagates `ZeroDivisionError` for a zero divisor.

- `Lib.fontMath.mathKerning.MathKerning.addTo(value)` mutates the object by adding `value` to every explicitly stored kerning value; it does not clean up zeroes.
- `Lib.fontMath.mathKerning.MathKerning.round(multiple=1)` mutates the object by rounding each explicit value to the nearest multiple using `fontTools.misc.py23.round2`-style rounding and stores the result as an `int`. For example, with `multiple=5`, `1.99` becomes `0`, `4` becomes `5`, `7` becomes `5`, and `9.01` becomes `10`.
- `Lib.fontMath.mathKerning.MathKerning.cleanup()` mutates the object by converting numerically integral values to `int`, and by deleting zero-valued pairs unless at least one side is classified as `"exception"` by `guessPairType`. Explicit zero exceptions are preserved; redundant zero group/glyph fallback pairs are removed.

### Component: extraction and comparison

```python
def extractKerning(self, font): ...
def __lt__(self, other): ...
def __eq__(self, other): ...
```

`Lib.fontMath.mathKerning.MathKerning.extractKerning(font)` mutates `font`, which must expose `font.kerning` with `clear()` and `update(mapping)` methods plus a mutable `font.groups` mapping. The method clears `font.kerning`, updates it with the current explicit kerning dictionary, and updates `font.groups` with `self.groups()`. It does not clear `font.groups`, and it does not perform additional rounding or cleanup itself.

Equality compares explicit kerning, side-1 recognized groups, and side-2 recognized groups. Ordering is deterministic for `MathKerning` objects: `__lt__(None)` returns `False`; otherwise comparison first considers explicit kerning, then side-1 groups, then side-2 groups. Each mapping comparison uses mapping length first, then sorted keys, then values for matching keys; a smaller value makes the left object less, while equal mappings fall through to the next mapping category. These comparison methods are intended for deterministic ordering/equality of `MathKerning` containers, not for fallback-value comparison.

The names `Lib.fontMath.mathKerning.MathKerning.addTo`, `Lib.fontMath.mathKerning.MathKerning.cleanup`, `Lib.fontMath.mathKerning.MathKerning.copy`, `Lib.fontMath.mathKerning.MathKerning.extractKerning`, `Lib.fontMath.mathKerning.MathKerning.groups`, `Lib.fontMath.mathKerning.MathKerning.guessPairType`, `Lib.fontMath.mathKerning.MathKerning.items`, `Lib.fontMath.mathKerning.MathKerning.keys`, `Lib.fontMath.mathKerning.MathKerning.round`, and `Lib.fontMath.mathKerning.MathKerning.values` refer to the public methods described above on `MathKerning`.

## Transformation decomposition and interpolation

`fontMath` provides two transform workflows: decomposition-aware affine interpolation through `fontMath.mathTransform`, and simple affine-tuple arithmetic for glyph component/image transformations in `fontMath.mathGlyph`. The decomposition API stores translation, scale, and rotation separately so matrices can be interpolated more naturally; the glyph helpers deliberately operate on raw six-value tuples and do not interpret rotation angles.

### Component: Public transform module surface

**Import Path**: `from fontMath.mathTransform import MathTransform, ShallowTransform, matrixToMathTransform, mathTransformToMatrix`

The same module also exposes `Transform` as the imported `fontTools.misc.transform.Transform` class and defines `FontMathWarning` as an `Exception` subclass. Keep the private compatibility helpers `_linearInterpolationTransformMatrix`, `_polarDecomposeInterpolationTransformation`, and `_mathPolarDecomposeInterpolationTransformation` importable from `fontMath.mathTransform`; they return six-value matrix tuples for linear interpolation, `MathTransform.interpolate(...)`, and `ShallowTransform`-based interpolation respectively.

Source-layout metadata may refer to these same public objects as `Lib.fontMath.mathTransform.MathTransform`, `Lib.fontMath.mathTransform.ShallowTransform`, `Lib.fontMath.mathTransform.mathTransformToMatrix`, and `Lib.fontMath.mathTransform.matrixToMathTransform`; use the `fontMath.mathTransform` import path for application code. Constructor metadata names `Lib.fontMath.mathTransform.MathTransform.__init__` and `Lib.fontMath.mathTransform.ShallowTransform.__init__` correspond to the constructors documented below.

#### Class: `fontMath.mathTransform.ShallowTransform`

```python
class ShallowTransform(object):
    def __init__(self, offset: tuple, scale: tuple, rotation: tuple): ...
    def asTuple(self) -> tuple: ...
```

`ShallowTransform` is a shallow container for a decomposed transform. `offset` is `(xOffset, yOffset)`, `scale` is `(xScale, yScale)`, and `rotation` is `(angle1, angle2)` in radians. `ShallowTransform.__init__` stores these values without validation or normalization.

**Behavior:**
- `__add__(other)` and `__sub__(other)` combine `offset`, `scale`, and `rotation` pairwise and return a new `self.__class__` instance.
- `__mul__(factor)` and `__rmul__(factor)` are non-mutating. A numeric factor is converted to `(float(factor), float(factor))`; otherwise `factor[0]` and `factor[1]` are converted to floats. The x factor applies to `offset[0]`, `scale[0]`, and `rotation[0]`; the y factor applies to the second entries.
- `__truediv__(factor)` is non-mutating and accepts a numeric scalar factor. The scalar is converted to floats for both axes; if either axis factor is zero it raises `ZeroDivisionError` whose `args` are `((fx, fy),)`. Non-numeric/non-scalar values propagate the normal conversion error.
- `asTuple()` recomposes the stored fields with `MathTransform().compose(self.offset, self.scale, self.rotation)` and returns a six-value matrix tuple.
- `repr(obj)` has the observable form `"<ShallowTransform offset(%3.3f,%3.3f) scale(%3.3f,%3.3f) rotation(%3.3f,%3.3f)>"` filled from offset, scale, and rotation.

#### Class: `fontMath.mathTransform.MathTransform`

```python
class MathTransform(object):
    def __init__(self, *matrixes): ...
    def translate(self, x=0, y=0): ...
    def scale(self, x=1, y=None): ...
    def rotate(self, angle): ...
    def rotateDegrees(self, angle): ...
    def skew(self, x=0, y=0): ...
    def skewDegrees(self, x=0, y=0): ...
    def transform(self, other): ...
    def reverseTransform(self, other): ...
    def inverse(self): ...
    def copy(self): ...
    def decompose(self): ...
    def compose(self, translate, scale, angle): ...
    def interpolate(self, other, value): ...
```

`MathTransform` wraps a six-value affine matrix in `(xx, xy, yx, yy, dx, dy)` order. With no constructor arguments it starts as identity. If the first argument is numeric, all positional arguments are treated as one six-value matrix, so `MathTransform(1, 0, 0, 1, 10, 20)` is valid. Otherwise each argument is treated as a matrix/transform accepted by `fontTools.misc.transform.Transform.transform(...)` and concatenated left-to-right from identity; this covers one matrix-like object or multiple transform objects.

**Container contract:** the `matrix` property gets/sets `(xx, xy, yx, yy, dx, dy)`. `len(instance) == 6`, `instance[i]` indexes `instance.matrix`, slicing returns a matrix slice, and `tuple(instance)` yields the six matrix values. `repr(instance)` formats as `"< %.8f %.8f %.8f %.8f %.8f %.8f >"`. Equality compares the string form of the two operands.

**Transform methods:** `translate`, `scale`, `rotate`, `skew`, `transform`, `reverseTransform`, `inverse`, and `copy` return new `self.__class__` instances and do not mutate the original. `rotate` and `skew` take radians; `rotateDegrees` and `skewDegrees` convert degree inputs to radians before applying them.

**Decomposition/interpolation:**
- `decompose()` returns `((translateX, translateY), (scaleX, scaleY), (angle1, angle2))`; both angles are radians.
- `compose(translate, scale, angle)` returns a new `MathTransform` by applying translate, then rotate by `angle2`, then scale, then rotate by `angle1`.
- `interpolate(other, value)` decomposes both transforms, linearly interpolates the decomposed values, and recomposes. A scalar `value` applies to both axes. A tuple `(x, y)` applies `x` to `translateX`, `scaleX`, and `angle1`, and `y` to `translateY`, `scaleY`, and `angle2`.

#### Functions: matrix/decomposition conversion

```python
def matrixToMathTransform(matrix): ...
def mathTransformToMatrix(mathTransform): ...
```

`matrixToMathTransform(matrix)` returns `matrix` unchanged if it is already a `ShallowTransform`; otherwise it accepts a six-value sequence or transform-like object usable by `MathTransform(matrix)`, decomposes it, and returns `ShallowTransform(offset, scale, rotation)`. `mathTransformToMatrix(mathTransform)` accepts any object with `.offset`, `.scale`, and `.rotation` attributes, recomposes those fields with `MathTransform.compose(...)`, and returns a six-value tuple. Converting a normal six-number matrix through `matrixToMathTransform` and back through `mathTransformToMatrix` is expected to preserve values to about 12 decimal digits under the repository rounding helper.

### Component: Glyph affine-tuple transformation helpers

**Import Path**: `from fontMath.mathGlyph import _processMathOneTransformation, _processMathTwoTransformation, _roundTransformation`

These functions are direct helpers for component and image `transformation` fields. They use the standard UFO affine order `(xScale, xyScale, yxScale, yScale, xOffset, yOffset)` and perform pairwise point math; they do not use `MathTransform` decomposition. Source-layout metadata may name them as `Lib.fontMath.mathGlyph._processMathOneTransformation`, `Lib.fontMath.mathGlyph._processMathTwoTransformation`, and `Lib.fontMath.mathGlyph._roundTransformation`.

```python
def _processMathOneTransformation(transformation1: tuple, transformation2: tuple, func) -> tuple: ...
```

Combines two transformation tuples by applying `func` to `(xScale, yScale)`, `(xyScale, yxScale)`, and `(xOffset, yOffset)` pairs, then returns `(xScale, xyScale, yxScale, yScale, xOffset, yOffset)`. For example, combining `(1, 3, 5, 7, 9, 11)` and `(12, 14, 16, 18, 20, 22)` with `addPt` returns `(13, 17, 21, 25, 29, 33)`.

```python
def _processMathTwoTransformation(transformation: tuple, factor, func) -> tuple: ...
```

Applies `func` to the same three 2D groupings using `factor`, returning a tuple in the original order. For example, `(1, 2, 3, 4, 5, 6)` with factor `(2, 1.5)` and `mulPt` returns `(2, 4, 4.5, 6, 10, 9)`.

```python
def _roundTransformation(transformation: tuple, digits=None) -> tuple: ...
```

Returns `(xScale, xyScale, yxScale, yScale, roundedXOffset, roundedYOffset)`. Only offsets are rounded with `fontMath.mathFunctions._roundNumber(value, digits)`; scale and skew entries are preserved exactly. For example, `_roundTransformation((1, 2, 3, 4, 4.99, 6.01))` returns `(1, 2, 3, 4, 5, 6)`. This is the rounding policy used by glyph component and image transformations, so global rounding configuration affects offsets only.

Implement the Python repository from scratch in `/workspace/hepunits` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`hepunits` is a small Python library that provides ready-to-use units and constants in the high-energy physics (HEP) system of units. Instead of introducing a custom quantity class, it exposes units as numeric scale factors derived from the CLHEP-style base system, where millimeter, nanosecond, and MeV are fundamental. This lets users write calculations with ordinary Python arithmetic and convert results by dividing by the desired unit.

The package is organized as a flat import surface over two main namespaces: `hepunits.units` for unit definitions and prefixes, and `hepunits.constants` for mathematical and physical constants expressed in that same unit system. Users can import from those subpackages directly or work from the top-level `hepunits` package, which re-exports the public definitions for convenience.

Major parts of the library include:
- **HEP unit definitions** for base quantities such as length, time, energy, charge, temperature, amount, angles, and luminous intensity.
- **Derived scientific and engineering units** built from those bases, including frequency, current, voltage, power, pressure, magnetic units, and radiation-related measures.
- **Domain-specific HEP scales and aliases** such as `eV`/`GeV`/`TeV`, barns and inverse barns, femtometers, and milliradians.
- **Constants in HEP units** such as the speed of light, Avogadro’s number, Planck-related constants, and common `pi`-derived values.

In practice, `hepunits` is used as a lightweight reference layer inside analysis code, simulation code, and scientific calculations that need consistent HEP-oriented unit conversions without leaving standard Python expressions.

## Top-level HEP units API

The top-level API defines the package import surface for `hepunits`: users can work through the package root, the `hepunits.units` namespace, the `hepunits.constants` namespace, and the `hepunits.version` metadata module. This ability is namespace aggregation only; the actual numeric unit, prefix, and constant definitions are specified by the unit and constants components elsewhere.

### Component: Package layout and root namespace

**Import Path**: `import hepunits`

`hepunits` is a Python package containing the public namespaces `hepunits.units`, `hepunits.constants`, and `hepunits.version`. Importing the package root must make the package version and the public unit/constant names available directly on `hepunits`.

**Root package contract:**
- `hepunits.__version__` is available as a string and is re-exported from `hepunits.version.__version__`.
- Public names from `hepunits.units` are available directly from the root package, for example `hepunits.mm`, `hepunits.MeV`, and `hepunits.mega`.
- Public names from `hepunits.constants` are available directly from the root package, for example `hepunits.c_light` and `hepunits.two_pi`.
- `hepunits.units`, `hepunits.constants`, and `hepunits.version` remain importable package/module namespaces; the root must not be implemented as a single flat module that prevents these imports.
- The scalar metadata names `version` and `version_info` are not promoted as root-level scalar aliases. They belong to the `hepunits.version` module. If `hepunits.version` is present as a package attribute, it is the version module, not the version string.

There are no public functions, classes, constructors, validation hooks, or runtime configuration options in the package root. Import-time behavior is limited to making namespace attributes available.

### Component: Units namespace aggregation

**Import Paths**:
- `import hepunits.units as u`
- `from hepunits import units as u`
- `from hepunits.units import ...`
- `from hepunits.units import *`

`hepunits.units` is the public namespace for unit scale factors and reusable prefixes. It is a package namespace that aggregates the public, non-private names from the prefix definitions and the unit definitions into one import target.

**Public contract:**
- Prefix names such as `mega`, `micro`, `yotta`, `yocto`, `kibi`, and `tebi` are importable from `hepunits.units`.
- Unit names and aliases such as `mm`, `m`, `cm`, `ns`, `s`, `Hz`, `MeV`, `GeV`, `barn`, `gray`, and `sievert` are importable from `hepunits.units`.
- `from hepunits.units import *` exposes the public prefix and unit names directly in the caller namespace.
- `from hepunits import units as u` is a supported shorthand namespace import; `u` must provide the same unit and prefix attributes used by `hepunits.units` imports, such as `u.meter`, `u.cm`, and `u.MeV`.

All exported values in this namespace are plain numeric scale factors. Calculations use ordinary Python arithmetic, for example multiplying a number by a unit and dividing by another unit for conversion. This namespace does not provide quantity wrapper objects or callable conversion APIs.

### Component: Constants namespace aggregation

**Import Paths**:
- `import hepunits.constants as c`
- `from hepunits import constants as c`
- `from hepunits.constants import ...`
- `from hepunits.constants import *`

`hepunits.constants` is the public namespace for mathematical and physical constants expressed in the same HEP unit system used by `hepunits.units`. It is a package namespace that re-exports the public names defined by the constants component.

**Public contract:**
- Constants such as `pi_sq`, `two_pi`, `half_pi`, `Avogadro`, `c_light`, `c_light_sq`, `h_Planck`, `hbar`, and `hbarc_sq` are importable from `hepunits.constants`.
- `from hepunits.constants import *` exposes the public constants directly in the caller namespace.
- `from hepunits import constants as c` is a supported namespace import; `c` must provide the same constant attributes used by `hepunits.constants` imports, such as `c.c_light` and `c.two_pi`.

The constants are module attributes holding numeric values, not functions or classes. They are intended to compose directly with unit scale factors from `hepunits.units`.

### Component: Version metadata

**Import Path**: `from hepunits.version import __version__, version, version_info`

The version module provides string-based package metadata, with only `__version__` also exposed as `hepunits.__version__`.

**Values and types:**
```python
__version__ = '0.1.1'
version = __version__
version_info = __version__.split('.')
```

- `__version__` is the exact string `'0.1.1'`.
- `version` is an exact alias of `__version__` inside `hepunits.version`.
- `version_info` is the list of strings `['0', '1', '1']`; it is not a tuple and its elements are not integers.

### Component: Cross-namespace invariant

The root package is a convenience union of the public `hepunits.units` and `hepunits.constants` namespaces plus `hepunits.__version__`. Definitions should live in the appropriate units, prefixes, constants, or version modules and be re-exported at package boundaries; they should not be duplicated with separate root-level definitions.

## HEP base unit system

The HEP base unit system defines the CLHEP-style numeric reference scale used by the rest of `hepunits`: millimeter, nanosecond, MeV, positron charge, kelvin, mole, candela, radian, and steradian are unity-valued anchors, and all other unit constants are ordinary Python numeric scale factors derived from them.

### Component: Public base-unit namespace

**Import Path**: `from hepunits.units import ...`
**Import Path**: `import hepunits.units as u` and access names as attributes, e.g. `u.mm`
**Import Path**: `from hepunits.units.units import ...`

The base-unit names live in the same unit namespace as prefixes and later derived units. `hepunits.units` re-exports the unit constants from the underlying units module, so callers should be able to import base names and aliases directly from `hepunits.units`. The package root also re-exports these names as part of the top-level API described elsewhere.

There are no functions, classes, constructors, quantity objects, conversion methods, custom exceptions, or runtime configuration for this feature. The public API is a set of module-level numeric constants; base anchors are float unity values in this repository state, and normal Python arithmetic, equality, division, multiplication, and exponentiation operate on the raw numbers.

### Component: Foundational HEP base constants

The following exported constants are the foundational units of the system and have numeric value `1.`:

| Quantity | Exported name | Value contract |
| --- | --- | --- |
| length | `millimeter` | `1.` |
| time | `nanosecond` | `1.` |
| energy | `megaelectronvolt` | `1.` |
| positron charge | `eplus` | `1.` |
| temperature | `kelvin` | `1.` |
| amount of substance | `mole` | `1.` |
| luminous intensity | `candela` | `1.` |
| plane angle | `radian` | `1.` |
| solid angle | `steradian` | `1.` |

These constants are the numeric baseline for all later unit and constant definitions. For example, an unconverted length expression evaluates in millimeters, an unconverted time expression evaluates in nanoseconds, and an unconverted energy expression evaluates in megaelectronvolts.

### Component: Required exported aliases for base constants

The base-unit aliases below are required public names, not optional examples:

| Alias | Equal to |
| --- | --- |
| `mm` | `millimeter` |
| `ns` | `nanosecond` |
| `MeV` | `megaelectronvolt` |
| `mol` | `mole` |
| `cd` | `candela` |
| `rad` | `radian` |
| `sr` | `steradian` |

`eplus` and `kelvin` are exported under their full names in this repository state. The conventional symbol `K` appears in descriptive unit tables as the symbol for kelvin, but it is not an exported alias in the inspected package surface; code should use `kelvin` for the temperature base constant.

### Component: Immediate anchors into SI-style names

The base system is connected to familiar SI-style units inside the same unit namespace. These relationships are important because later abilities build their full conversion tables from them:

```python
meter = kilo * millimeter
second = giga * nanosecond
electronvolt = micro * megaelectronvolt
e_SI = 1.6021766208e-19
coulomb = eplus / e_SI
```

`kilo`, `giga`, and `micro` are prefix constants supplied by the prefix namespace and made available for unit construction. Observable consequences include `meter == 1000 * millimeter`, `second == 1e9 * nanosecond`, and `electronvolt == 1e-6 * megaelectronvolt`, which makes `MeV` the natural energy base while preserving the electron-volt hierarchy in the shared unit namespace.

The angular base units are also consumed by later angle and constant definitions; for example, degree/radian conversions are expressed relative to `radian`, and solid-angle-based photometric units are expressed relative to `steradian`. Those downstream units remain plain numeric constants in the same exported namespace.

### Component: Export behavior and boundaries

The unit subpackage exposes base constants, prefixes, and derived units through a flat star-import-friendly namespace. Implementations should avoid restricting the base names and aliases above out of `from hepunits.units import *`; public non-underscore unit constants are intended to be visible through `hepunits.units`.

This ability does not require a separate “base units” submodule or any private helper structure. The compatibility contract is the exported names, their numeric unity values or alias equality, and the immediate anchor relationships that other unit definitions use later.

## Metric and binary prefixes

This ability provides the reusable numeric scale factors used across `hepunits`: decimal SI prefixes, binary prefixes, and the miscellaneous large-number scale `googol`. The prefix API is a flat constant namespace; there are no functions, classes, validators, or quantity wrapper types involved.

### Component: Complete prefix constant namespace

**Import Path**: `from hepunits.units.prefixes import ...`

`hepunits.units.prefixes` publicly defines the complete prefix set for this ability as module-level numeric constants. The constants should behave as ordinary Python numbers suitable for multiplication, division, exponentiation, and comparison. In the reference package these values are floating-point scale factors; callers should not rely on any special unit object type.

#### Decimal SI prefixes

The following 20 names are the complete decimal SI prefix set exported by the prefix module:

```python
yotta = 1.e24
zetta = 1.e21
exa = 1.e18
peta = 1.e15
tera = 1.e12
giga = 1.e9
mega = 1.e6
kilo = 1.e3
hecto = 1.e2
deca = 1.e1
deci = 1.e-1
centi = 1.e-2
milli = 1.e-3
micro = 1.e-6
nano = 1.e-9
pico = 1.e-12
femto = 1.e-15
atto = 1.e-18
zepto = 1.e-21
yocto = 1.e-24
```

Observable scale identities include `4 * mega == 1. / 0.25 / micro` and `yotta * yocto` being numerically equal to `1.` within normal floating-point comparison tolerance.

#### Binary prefixes

The following 8 names are the complete binary prefix set exported by the prefix module:

```python
kibi = 2. ** 10
mebi = 2. ** 20
gibi = 2. ** 30
tebi = 2. ** 40
pebi = 2. ** 50
exbi = 2. ** 60
zebi = 2. ** 70
yobi = 2. ** 80
```

Their base-2 logarithms correspond to the exponent in the name’s definition; for example, `log(kibi, 2) == 10` and `log(tebi, 2) == 40`.

#### Miscellaneous scale factor

The prefix module also exports exactly one miscellaneous scale factor:

```python
googol = 1.e100
```

`googol` has no additional behavior beyond being a numeric constant.

### Component: Public re-export through the units namespace

**Import Path**: `from hepunits.units import mega, micro, yotta, yocto, kibi, tebi, ...`

Every constant defined in `hepunits.units.prefixes` is also available from the public `hepunits.units` namespace. Attribute-style access through the imported package module is therefore valid, for example `import hepunits.units as u` followed by `u.kilo`, `u.micro`, or `u.tebi`.

This re-export applies to the entire prefix set listed above, not just commonly used examples. Downstream public unit definitions rely on the full namespace being present, including names such as `kilo`, `centi`, `milli`, `nano`, `pico`, `femto`, `atto`, `giga`, `tera`, `peta`, and `exa`; omitting any listed prefix can break other unit constants. Through the package root’s general unit re-export, these names may also be available as attributes of `hepunits`, but the canonical prefix import surface is `hepunits.units` or `hepunits.units.prefixes`.

### Component: Behavioral contract

- Prefixes are constants, not callables; they take no parameters and raise no package-specific exceptions.
- Arithmetic is ordinary Python numeric arithmetic. For example, users may write `3 * kilo`, `1 / micro`, or `2 * mebi` directly.
- The decimal, binary, and `googol` lists above are exhaustive for this ability: there are no additional public prefix symbols required beyond those names.
- These constants serve as shared scale factors for later unit definitions, but this component itself only publishes the prefix values and their public re-export surface.

## Common scientific unit conversions

This ability provides the everyday unit vocabulary in `hepunits`: named constants for expressing lengths, times, frequencies, energies, angles, and related scientific quantities in the package’s HEP base system, then converting by ordinary multiplication and division.

### Component: Public unit import surface

**Import Path**: canonical public form is `from hepunits.units import ...`; `from hepunits.units import *` must expose the unit names below. The lower-level module form `from hepunits.units.units import ...` also resolves these unit constants, but the package namespace `hepunits.units` is the primary public contract.

All unit symbols are module-level ordinary numeric constants, not quantity objects, descriptors, or conversion functions. They do not raise unit-specific exceptions; arithmetic such as `(1 * meter + 5 * cm) / meter` is normal Python numeric arithmetic. Prefix constants such as `milli`, `mega`, and `giga` are re-exported from the same namespace and compose directly with these units.

### Component: Length, area, volume, and cross-section units

The HEP length base is `millimeter = 1.` with aliases and powers:

- `mm = millimeter`, `millimeter2 = millimeter * millimeter`, `millimeter3 = millimeter * millimeter * millimeter`, with aliases `mm2`, `mm3`.
- `meter = kilo * millimeter`; `meter2`, `meter3`; aliases `m`, `m2`, `m3`.
- `centimeter = centi * meter`; `centimeter2`, `centimeter3`; aliases `cm`, `cm2`, `cm3`.
- `kilometer = kilo * meter`; `kilometer2`, `kilometer3`; aliases `km`, `km2`, `km3`.
- `micrometer = micro * meter` with alias `micron`; `nanometer = nano * meter`; `angstrom = 1e-10 * meter`.

Short-distance and cross-section names are part of the same exported unit namespace:

- `femtometer = femto * meter`, with aliases `fermi` and `fm`; `fm2 = femtometer * femtometer`; `fm3 = femtometer * femtometer * femtometer`.
- `barn = 1.e-28 * meter2` and is therefore numerically equal to `100 * fm2`.
- `millibarn = milli * barn`, `microbarn = micro * barn`, `nanobarn = nano * barn`, `picobarn = pico * barn`, `femtobarn = femto * barn`, `attobarn = atto * barn`.
- Aliases: `mb = millibarn`, `nb = nanobarn`, `pb = picobarn`, `fb = femtobarn`, `ab = attobarn`.
- Inverse units: `invmb = 1. / millibarn`, `invnb = 1. / nanobarn`, `invpb = 1. / picobarn`, `invfb = 1. / femtobarn`, `invab = 1. / attobarn`; in particular `invpb / invfb == 1.e-3`.

### Component: Time and frequency units

The HEP time base is `nanosecond = 1.` with alias `ns`.

- `second = giga * nanosecond` with alias `s`.
- `millisecond = milli * second` with alias `ms`.
- `microsecond = micro * second`.
- `picosecond = pico * second` with alias `ps`.
- `femtosecond = femto * second`.
- `minute = 60 * second`, `hour = 60 * minute`, `day = 24 * hour`.

Frequency constants are reciprocal time units:

- `hertz = 1. / second` with alias `Hz`.
- `kilohertz = kilo * hertz`, `megahertz = mega * hertz`.
- Short aliases: `kHz = kilo * hertz`, `MHz = mega * hertz`, `GHz = giga * hertz`, `THz = tera * hertz`.

No separate long-name exports `gigahertz` or `terahertz` are defined; use `GHz` and `THz` for those scales.

### Component: Energy, base-adjacent scalar units, and angles

The HEP energy base is `megaelectronvolt = 1.` with alias `MeV`.

- `electronvolt = micro * megaelectronvolt`, alias `eV`.
- `kiloelectronvolt = kilo * electronvolt`, alias `keV`.
- `gigaelectronvolt = giga * electronvolt`, alias `GeV`.
- `teraelectronvolt = tera * electronvolt`, alias `TeV`.
- `petaelectronvolt = peta * electronvolt`, alias `PeV`.
- `exaelectronvolt = exa * electronvolt`, alias `EeV`.

Other base-adjacent exported constants are `eplus = 1.`, `kelvin = 1.`, `mole = 1.` with alias `mol`, and `candela = 1.` with alias `cd`.

Angular units are `radian = 1.` and `steradian = 1.`, with aliases `rad` and `sr`. `milliradian = milli * radian` with alias `mrad`. `degree = (pi / 180.) * radian` with alias `deg`, so `360. * degree == 2 * pi * radian`.

### Component: Common derived conversion units in the same namespace

The following SI-style derived constants are also exported from `hepunits.units` and use the same numeric-unit model:

- `e_SI = 1.6021766208e-19`; `coulomb = eplus / e_SI`.
- `ampere = coulomb / second`; `milliampere = milli * ampere`, `microampere = micro * ampere`, `nanoampere = nano * ampere`; alias `A = ampere`.
- `joule = electronvolt / e_SI`, alias `J`; `watt = joule / second`, alias `W`; `kW = kilo * watt`, `MW = mega * watt`, `GW = giga * watt`.
- `kilogram = joule * second * second / (meter * meter)`, `gram = milli * kilogram`, `milligram = milli * gram`; aliases `kg`, `g`, `mg`.
- `volt = micro * (megaelectronvolt / eplus)`, `kilovolt = kilo * volt`, `megavolt = megaelectronvolt / eplus`.
- `farad = coulomb / volt` with `millifarad`, `microfarad`, `nanofarad`, `picofarad`; `ohm = volt / ampere`.
- `tesla = volt * second / meter2`; `gauss = 1.e-4 * tesla`; `kilogauss = kilo * gauss`.
- `lumen = candela * steradian`; `lux = lumen / meter2`.
- `becquerel = 1. / second`, alias `Bq`; `curie = 3.7e+10 * becquerel`, alias `Ci`.
- `gray = joule / kilogram`, alias `Gy`; `sievert = joule / kilogram`, alias `Sv`, so `gray == sievert` numerically.

These derived names overlap with the higher-level physics/engineering unit layer, but they remain part of the same `hepunits.units` export surface used for common conversions.

## Derived physics and engineering units

This ability defines the higher-level mechanics, electromagnetism, photometry, and radiation unit constants built on the HEP base system. The values are plain numeric scale factors: users express quantities with multiplication and convert them by division, with no quantity wrapper, constructors, validation layer, or custom exceptions.

### Component: Public import surface for derived units

**Import Path:** `from hepunits.units import ...`
**Alternative public path:** `from hepunits.units.units import ...`
**Package-root re-export:** the same names are also available from `hepunits` because the package root re-exports `hepunits.units`.

`hepunits.units` re-exports the unit-definition module with star import behavior. For this repository state, every derived-unit name listed below, including the conversion constant `e_SI`, must be importable from `hepunits.units`. Do not hide these names behind an `__all__` list that excludes them.

These definitions depend on previously defined base/common names: `second`, `meter`, `meter2`, `electronvolt`, `megaelectronvolt`, `eplus`, `candela`, `steradian`, and the prefix constants `milli`, `micro`, `nano`, `pico`, `kilo`, `mega`, and `giga`.

### Component: Electrical charge and current

Exported constants and relationships:

- `e_SI = 1.6021766208e-19`, the numeric factor relating the HEP charge base `eplus` to SI-style charge units. It is an importable unit-module constant, not only an explanatory value.
- `coulomb = eplus / e_SI`
- `ampere = coulomb / second`
- `A = ampere`
- The complete exported prefixed current set is exactly:
  - `milliampere = milli * ampere`
  - `microampere = micro * ampere`
  - `nanoampere = nano * ampere`

No other current aliases are defined in this derived-unit layer beyond `A` and the long names listed above.

### Component: Mechanics, energy, power, pressure, and mass

Exported constants and aliases:

- `joule = electronvolt / e_SI`
- `J = joule`
- `watt = joule / second`
- `W = watt`
- `kW = kilo * watt`
- `MW = mega * watt`
- `GW = giga * watt`
- `newton = joule / meter`
- `N = newton`
- `pascal = newton / meter2`
- `Pa = pascal`
- `bar = 1.e+5 * pascal`
- `atmosphere = 101325 * pascal`
- `kilogram = joule * second * second / (meter * meter)`
- `gram = milli * kilogram`
- `milligram = milli * gram`
- `kg = kilogram`
- `g = gram`
- `mg = milligram`

The power aliases are ordinary prefix multiples: `MW == mega * watt`, and therefore `mega * joule / second == MW`. Mass is derived from energy, time, and length in this HEP system rather than introduced as an independent base unit.

### Component: Electric potential, capacitance, and resistance

Exported constants:

- `megavolt = megaelectronvolt / eplus`
- `volt = micro * megavolt`
- `kilovolt = kilo * volt`
- `farad = coulomb / volt`
- The complete exported prefixed capacitance set is exactly:
  - `millifarad = milli * farad`
  - `microfarad = micro * farad`
  - `nanofarad = nano * farad`
  - `picofarad = pico * farad`
- `ohm = volt / ampere`

The voltage definitions reflect the package energy base: `megaelectronvolt` is the base energy scale, so `megavolt` is derived first from `megaelectronvolt / eplus`, and `volt` is its `micro` multiple. No short aliases such as `V`, `F`, or an ohm symbol are defined for these names in this repository state.

### Component: Magnetic field, flux, and inductance

Exported constants:

- `tesla = volt * second / meter2`
- `gauss = 1.e-4 * tesla`
- `kilogauss = kilo * gauss`
- `weber = volt * second`
- `henry = weber / ampere`

The magnetic-field scale contract includes `10 * gauss == milli * tesla`. No additional short aliases are defined for `tesla`, `gauss`, `kilogauss`, `weber`, or `henry`; use exactly the names listed above.

### Component: Photometry

Exported constants:

- `lumen = candela * steradian`
- `lux = lumen / meter2`

These are derived from the base luminous intensity and solid angle units. No additional short aliases are defined for `lumen` or `lux`.

### Component: Radiation and dosimetry

Exported constants and aliases:

- `becquerel = 1. / second`
- `Bq = becquerel`
- `curie = 3.7e+10 * becquerel`
- `Ci = curie`
- `gray = joule / kilogram`
- `Gy = gray`
- `sievert = joule / kilogram`
- `Sv = sievert`

Observable equivalences include `curie == 37 * giga * becquerel` and `gray == sievert`. `gray` and `sievert` intentionally have the same numeric value in this unit system, while their separate names remain part of the public import surface for dose and dose-equivalent usage.

## HEP-specific measurement scales

This ability provides the HEP-oriented unit vocabulary commonly used in particle and nuclear physics: electron-volt energy scales, femtometer/fermi length units, barn-based cross-section units, inverse-barn luminosity units, and compact aliases such as `GeV`, `pb`, `fm`, and `mrad`. These are module-level numeric constants, not quantity objects or conversion functions.

### Component: Public namespace and export contract

**Import Path:**
- Primary public form: `from hepunits.units import ...`
- Star-import form: `from hepunits.units import *`
- Defining module form: `from hepunits.units.units import ...`

`hepunits.units` must expose these names through its flattened namespace by re-exporting the unit definitions, so every symbol below is available from `hepunits.units` both by explicit named import and by star import. The constants are plain numeric scale factors layered on the prefix and base/common-unit contracts (`micro`, `kilo`, `giga`, `tera`, `peta`, `exa`, `femto`, `atto`, `milli`, `nano`, `pico`, `meter`, `meter2`, and `radian`).

### Component: Electron-volt energy hierarchy

**Import Path:** `from hepunits.units import electronvolt, kiloelectronvolt, megaelectronvolt, gigaelectronvolt, teraelectronvolt, petaelectronvolt, exaelectronvolt, eV, keV, MeV, GeV, TeV, PeV, EeV`

`megaelectronvolt` is the HEP base energy scale and is equal to `1.`. The full electron-volt ladder is:

- `electronvolt = micro * megaelectronvolt`
- `kiloelectronvolt = kilo * electronvolt`
- `megaelectronvolt = 1.`
- `gigaelectronvolt = giga * electronvolt`
- `teraelectronvolt = tera * electronvolt`
- `petaelectronvolt = peta * electronvolt`
- `exaelectronvolt = exa * electronvolt`

Short aliases are exact equalities:

- `eV = electronvolt`
- `keV = kiloelectronvolt`
- `MeV = megaelectronvolt`
- `GeV = gigaelectronvolt`
- `TeV = teraelectronvolt`
- `PeV = petaelectronvolt`
- `EeV = exaelectronvolt`

The numeric hierarchy is exact under normal floating-point arithmetic: `1e3 * eV == keV`, `1e6 * eV == MeV`, `1e9 * eV == GeV`, `1e12 * eV == TeV`, `1e15 * eV == PeV`, and `1e18 * eV == EeV`. Since the internal energy base is MeV, dividing a value by `GeV` converts the MeV-based numeric value to GeV units.

### Component: Femtometer and barn-based collider scales

**Import Path:** `from hepunits.units import femtometer, fermi, fm, fm2, fm3, barn, millibarn, microbarn, nanobarn, picobarn, femtobarn, attobarn, mb, nb, pb, fb, ab`

Short-distance nuclear length units are derived from the common length system:

- `femtometer = femto * meter`
- `fermi = femtometer`
- `fm = femtometer`
- `fm2 = femtometer * femtometer`
- `fm3 = femtometer * femtometer * femtometer`

The cross-section unit family is derived from area:

- `barn = 1.e-28 * meter2`
- `millibarn = milli * barn`
- `microbarn = micro * barn`
- `nanobarn = nano * barn`
- `picobarn = pico * barn`
- `femtobarn = femto * barn`
- `attobarn = atto * barn`

The compact barn aliases published by this repository state are `mb = millibarn`, `nb = nanobarn`, `pb = picobarn`, `fb = femtobarn`, and `ab = attobarn`. `microbarn` is exported by its full name; no `ub` alias is part of this unit surface.

Important observable relationships include `3 * mm == 3e12 * fermi`, `2e-28 * meter2 == 2 * barn`, and `1 * barn == 100 * fm2`. Prefixed barn units are simple metric-prefix multiples of `barn`.

### Component: Inverse-barn luminosity units and angular shorthand

**Import Path:** `from hepunits.units import invmb, invnb, invpb, invfb, invab, milliradian, mrad`

The exported inverse-barn set is exactly:

- `invmb = 1. / millibarn`
- `invnb = 1. / nanobarn`
- `invpb = 1. / picobarn`
- `invfb = 1. / femtobarn`
- `invab = 1. / attobarn`

There is no separate luminosity type: these are numeric reciprocals of the corresponding barn units. The common scaling relation `invpb / invfb == 1.e-3` must hold.

For compact angle notation, `milliradian = milli * radian` and `mrad = milliradian`. Like the other units in this ability, both names are plain numeric constants and participate in ordinary multiplication, division, and exponentiation.

## Physical and mathematical constants

This ability publishes mathematical and physical constants as plain numeric values in the same HEP unit system as `hepunits.units`, so callers can combine constants and unit scale factors with normal Python arithmetic.

### Component: Constants namespace and import surface

**Import Path:**
- `from hepunits.constants import *`
- `from hepunits.constants import c_light, two_pi, half_pi, pi_sq, Avogadro, h_Planck, hbar_Planck, hbar, hbarc, hbarc_sq, eminus, e_sq`
- `from hepunits.constants.constants import ...`
- `from hepunits import c_light, two_pi, half_pi, pi_sq, Avogadro, h_Planck, hbar_Planck, hbar, hbarc, hbarc_sq, eminus, e_sq`

**Description:**
The public API is a constant namespace only: there are no functions, classes, constructors, validation paths, or custom exceptions. `hepunits.constants` re-exports the definitions from `hepunits.constants.constants`, and the package root `hepunits` re-exports the constants namespace as part of its flat public surface.

The definitive constant names provided by this ability are:

```text
pi, two_pi, half_pi, pi_sq,
c_light, c_light_sq,
eminus, e_sq,
Avogadro,
h_Planck, hbar_Planck, hbar, hbarc, hbarc_sq
```

`pi` is part of the public constants namespace, not merely an internal dependency.

**Star-import namespace behavior:**
`from hepunits.constants import *` must make the constants above available. It must also expose the unit symbols used by the constants module, including at least `m`, `s`, `eplus`, `mole`, and `joule`, so expressions such as `c_light / (m / s)` work after a constants star import. These unit symbols are dependencies from `hepunits.units`; they are not new unit definitions owned by this ability.

### Component: Mathematical constants

The mathematical constants are plain numeric module attributes derived from Python’s `math.pi` value:

- `pi`: the public value of `math.pi`.
- `two_pi = 2 * pi`
- `half_pi = pi / 2`
- `pi_sq = pi * pi`

Required algebraic relationship:

```text
pi_sq == two_pi * half_pi
```

### Component: Speed-of-light and charge constants

These constants are expressed in the HEP unit scale defined by `hepunits.units`:

- `c_light = 299792458 * m / s`
  - Speed of light in vacuum.
  - Required exact ratio: `c_light / (m / s) == 299792458`.
- `c_light_sq = c_light * c_light`
  - Square of the speed of light.
- `eminus = -eplus`
  - Electron charge as the negative of the package’s positron charge unit.
- `e_sq = eplus * eplus`
  - Square of the elementary charge scale.

### Component: Avogadro and Planck-family constants

Use the repository’s literal numerical values; do not substitute newer CODATA revisions if compatibility with this package version is required.

- `Avogadro = 6.022140857e+23 / mole`
  - Because `mole` is the base amount unit, `Avogadro` has the exact numeric value `6.022140857e+23` in the package’s unit system.
- `h_Planck = 6.626070040e-34 * joule * s`
  - Planck constant in HEP units.
- `hbar_Planck = h_Planck / two_pi`
  - Reduced Planck constant.
- `hbar = hbar_Planck`
  - Public shorthand with the same numeric value as `hbar_Planck`.
- `hbarc = hbar_Planck * c_light`
  - Reduced Planck constant times the speed of light.
- `hbarc_sq = hbarc * hbarc`
  - Square of `hbarc`.

Required derived relationships include:

```text
hbarc_sq / c_light_sq ≈ (h_Planck / two_pi) ** 2
hbar / (eV * s) == hbar / 1.e3
c_light / (555.17121851852 * nanometer) ≈ 540 * THz
```

The approximate relationships above rely on the unit constants `eV`, `nanometer`, and `THz` from `hepunits.units`; the constants themselves remain ordinary numeric values and compose directly with those unit scale factors.

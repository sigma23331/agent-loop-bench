Implement the Python repository from scratch in `/workspace/beniget` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`beniget` is a Python static-analysis library for reasoning about names and scopes in Python source code through its abstract syntax tree. It is designed as a building block for linters, source analyzers, and compiler-like tools that need compile-time information about where names are defined, where they are used, and which enclosing constructs contain a given node. The package works with both `gast` and the standard library `ast`, so the same analysis workflows can be applied across Python syntax trees without requiring runtime execution.

The main interface is a small Python API centered on three analyses: `Ancestors` for parent and enclosing-node lookup, `DefUseChains` for collecting scope-local definitions and their users, and `UseDefChains` for inverting that information back to possible defining sites. Under the hood, the repository focuses on Python name-resolution behavior across modules, classes, functions, imports, control-flow branches, deferred function bodies, and annotation handling, including `from __future__ import annotations`.

Major workflows include:
- computing def-use and use-def relationships for a parsed module;
- inspecting locals, captured names, decorators, attributes, and other scope-dependent relationships from AST nodes;
- building higher-level static analyses such as unused import detection or closure/capture analysis;
- running the bundled command-line entry module to report unused local definitions and imports from files or standard input.

In practice, users primarily interact with `beniget` as an embeddable analysis engine, with the CLI serving as a thin example application built on top of the same core analysis classes.

## AST ancestry mapping

`beniget.beniget.Ancestors` builds a stateful ancestry index for parsed Python syntax trees. After a caller visits a root node, the same `Ancestors` instance can answer parent, enclosing-statement, enclosing-function, and typed-ancestor queries for nodes reached during that traversal.

### Component: Ancestor index construction and lookup

#### Class: `beniget.beniget.Ancestors`

**Import Path**:
- Canonical implementation import: `from beniget.beniget import Ancestors`
- Public package export: `from beniget import Ancestors`
- Public package attribute: `import beniget; beniget.Ancestors`

**Signature:**
```python
class Ancestors(gast.NodeVisitor):
    def __init__(self) -> None: ...
    def generic_visit(self, node: ast.AST) -> None: ...
    def parent(self, node: ast.AST) -> ast.AST: ...
    def parents(self, node: ast.AST) -> list[ast.AST]: ...
    def parentInstance(self, node: ast.AST, cls: type | tuple[type, ...]) -> ast.AST: ...
    def parentFunction(self, node: ast.AST) -> ast.AST: ...
    def parentStmt(self, node: ast.AST) -> ast.stmt: ...
```

**Construction and lifecycle:**
- `Ancestors()` creates a fresh, empty ancestry index.
- Populate the instance by calling `visit(root)` on a `gast` tree or on a standard-library `ast` tree before querying descendants.
- The object is mutable and instance-local: queries are valid only for nodes visited by that same `Ancestors` instance. Visiting additional roots with the same instance may add or replace stored ancestry entries for the nodes encountered; a new instance starts with no stored nodes.
- The visitor works with either supported AST family for a traversal. Returned ancestors are the actual nodes from the visited tree.

**Stored relationship contract:**
- For each visited node, the recorded ancestry is ordered from the traversal root to the node’s direct parent.
- The ancestry list excludes the node itself.
- `parents(node)` returns the stored list object for `node`, not a defensive copy.
- For a visited root node, `parents(root)` returns an empty list.

**Methods:**

- `parent(node)`
  - Returns the direct parent of `node`, equivalent to the last element of `parents(node)`.

- `parents(node)`
  - Returns the full stored ancestor list for `node`, ordered outermost-to-innermost.
  - Example shape: for the expression `x + 1` inside `def foo(x): return x + 1`, the returned node types are `Module`, `FunctionDef`, `Return`.

- `parentInstance(node, cls)`
  - Returns the nearest ancestor for which `isinstance(ancestor, cls)` is true, searching from the direct parent outward.
  - `cls` follows normal `isinstance` rules and may be a single class or a tuple of classes.
  - Raises `ValueError` when no matching ancestor exists, with message format:
    ```text
    {node} has no parent of type {cls}
    ```

- `parentFunction(node)`
  - Returns the nearest enclosing function-like ancestor, accepting `FunctionDef` and `AsyncFunctionDef` nodes from the same AST family as the queried node.
  - Raises the same `ValueError` style as `parentInstance` when there is no enclosing function.

- `parentStmt(node)`
  - Returns the nearest enclosing statement node.
  - This helper is used by higher-level analyses to recover the statement that contains a definition or use site, and it must work for both `gast` and standard-library `ast` trees.
  - Raises the same `ValueError` style as `parentInstance` when there is no enclosing statement.

**Edge cases and exceptions:**

| Query condition | Observable result |
| --- | --- |
| `node` was never visited by this instance | `KeyError` from `parent(node)`, `parents(node)`, `parentInstance(node, cls)`, `parentFunction(node)`, or `parentStmt(node)` |
| `parents(root)` for a visited root | `[]` |
| `parent(root)` for a visited root | `IndexError` because the root has no direct parent |
| `parentInstance(node, cls)` has no matching ancestor | `ValueError` with `{node} has no parent of type {cls}` |
| `parentFunction(node)` or `parentStmt(node)` has no matching ancestor | `ValueError` propagated from the typed-ancestor lookup |

**Minimal usage:**
```python
import beniget
import gast as ast

module = ast.parse("@dec\ndef f():\n    return x")
ancestors = beniget.Ancestors()
ancestors.visit(module)

name = module.body[0].body[0].value
stmt = ancestors.parentStmt(name)       # the enclosing Return node
func = ancestors.parentFunction(name)   # the enclosing FunctionDef node
chain = ancestors.parents(name)         # [Module, FunctionDef, Return]
```

## Definition modeling and chain inspection

Beniget represents every discovered binding or use-like analysis node as a `Def` object and records user links between those objects. Chain inspection depends on two small contracts: `beniget.ordered_set.ordered_set` supplies deterministic, duplicate-free ordering for user collections, and `beniget.beniget.Def` supplies names, liveness, and recursive string forms used by chain dumps and reverse-chain views.

### Component: Ordered user collections

**Import Path**: `from beniget.ordered_set import ordered_set`

#### Class: `beniget.ordered_set.ordered_set`

**Signature:**
```python
class ordered_set(MutableSet[T]):
    def __init__(self, elements: Optional[Iterable[T]] = None): ...
    def add(self, x: T) -> None: ...
    def discard(self, x: T) -> None: ...
    def update(self, values: Iterable[T]) -> None: ...
    def clear(self) -> None: ...
    def __contains__(self, x: object) -> bool: ...
    def __iter__(self) -> Iterator[T]: ...
    def __len__(self) -> int: ...
    def __getitem__(self, index: int) -> T: ...
    def __add__(self, other: ordered_set[T]) -> ordered_set[T]: ...
    def __str__(self) -> str: ...
    def __repr__(self) -> str: ...
```

`ordered_set` is a mutable set that preserves first-insertion iteration order. Constructing it with `None` creates an empty collection; constructing it with an iterable inserts each element in iteration order, keeping only the first occurrence of duplicates.

**Mutation and membership:**
- `beniget.ordered_set.ordered_set.add(self, x)` inserts `x` if absent; re-adding an existing value does not move it.
- `beniget.ordered_set.ordered_set.discard(self, x)` removes `x` if present and silently does nothing when `x` is absent.
- `beniget.ordered_set.ordered_set.update(self, values)` adds each value from `values` in order, appending only new values.
- `clear()` removes all values.
- `remove(x)` is available through the mutable-set interface: it removes an existing value and raises `KeyError` when the value is missing.
- `x in collection`, truthiness, and equality are value-based. Equality is set-like rather than identity-based: two ordered sets with the same members compare equal even though iteration order remains deterministic for display and indexing.

**Access, combination, and formatting:**
- `len(collection)` returns the number of unique values.
- Iteration yields values in first-insertion order.
- `collection[index]` returns the value at that zero-based insertion-order position. For an out-of-range non-negative index it raises `IndexError` with the exact message `index {index} out of range`.
- `left + right` returns a new `ordered_set` containing the values from `left` followed by the new values from `right`; neither operand is mutated.
- `str(ordered_set([1, 2, 3]))` is exactly `{1, 2, 3}`; the empty set formats as `{}`.
- `repr(ordered_set([1, 2, 3]))` is exactly `<ordered_set {1, 2, 3}>`.

### Component: Definition objects and chain formatting

**Import Path**: `from beniget.beniget import Def`
**Additional public export**: `import beniget; beniget.Def`

#### Class: `beniget.beniget.Def`

**Signature:**
```python
class Def:
    def __init__(self, node): ...
    def add_user(self, node: Def) -> None: ...
    def name(self) -> str: ...
    def users(self) -> ordered_set: ...
    def isdel(self) -> bool: ...
    def __str__(self) -> str: ...
    def __repr__(self) -> str: ...
```

`Def` wraps one syntax-tree node, builtin object, or synthetic tuple used by the analysis. Instances are the elements stored in `DefUseChains.locals`, `DefUseChains.chains`, and the reverse mappings built by `UseDefChains`.

**State and user links:**
- `node` is the wrapped object passed to the constructor.
- `islive` is initialized to `True`. `False` means the analysis determined that this definition cannot reach the end of its scope because it is definitely overwritten or deleted on all considered paths.
- `add_user(node)` requires another `Def` instance and records it as a user. Repeated additions of the same `Def` are deduplicated while preserving first-user order.
- `beniget.beniget.Def.users(self)` returns the live internal `ordered_set` of user `Def` objects, not a copy. Empty means no recorded users; non-empty iteration order is the order used by chain string output and unused-definition checks.
- `isdel()` returns `True` only when the wrapped node is a `Name` whose context is `Del`; otherwise it returns `False`.

**Naming contract (`name()`):**
`name()` supplies the display name used by `dump_definitions`, `_dump_locals`, `dump_chains`, CLI unused-definition messages, and `UseDefChains` formatting.

It returns:
- `.name` for `ClassDef`, `FunctionDef`, and `AsyncFunctionDef` nodes;
- `.id` for `Name` nodes;
- for import aliases, `asname` when present, otherwise the first component before a dot in `alias.name`;
- `ExceptHandler.name` when that field is a string;
- `.arg` for argument nodes whose class name is `arg`;
- `.name` for `MatchStar` and `MatchAs` nodes when present;
- `.rest` for `MatchMapping` nodes when present;
- `"." + attr` for `Attribute` nodes;
- `node[1]` for tuple-backed synthetic definitions;
- otherwise `"<TypeName>"`, where `TypeName` is the wrapped object’s runtime class name.

**String and repr contract:**
- `str(def_obj)` renders a recursive forward chain as:
  ```text
  {def_obj.name()} -> ({user1_string}, {user2_string}, ...)
  ```
  With no users, the parentheses are empty, for example `x -> ()`.
- User chains are rendered in the insertion order supplied by `users()`.
- If a `Def` object is encountered again on the same recursive rendering path, it is replaced by a backreference of the form `(#<index>)`, where the root of that rendering path is index `0` and later visited definitions receive increasing indexes. This prevents infinite output for cyclic chains.
- `repr(def_obj)` uses the same recursive shape and backreference rule, but renders the wrapped `node` object itself in the left-hand position instead of `name()`.

These two classes define the observable chain-inspection layer: `DefUseChains.dump_chains(scope)` is a list of `str(Def)` values, `dump_definitions(scope)` is based on `Def.name()`, and `beniget.beniget.Def.users` relies on `beniget.ordered_set.ordered_set` for stable, duplicate-free user ordering.

## Local scope discovery

Beniget determines, for each lexical scope, which names are local before ordinary name lookup is resolved. This precomputed local-name information is used to distinguish outer-scope captures from local read-before-assignment cases, while the public analysis result remains the concrete list of `Def` objects recorded during `DefUseChains` traversal.

### Component: public scope-local inspection through `DefUseChains`

**Import Path**: primary public forms are `import beniget` with access as `beniget.DefUseChains`, and `from beniget import DefUseChains`.

#### Class: `DefUseChains`

**Signature:**
```python
class DefUseChains(gast.NodeVisitor):
    def __init__(self, filename: str | None = None): ...
    def dump_definitions(self, node, ignore_builtins: bool = True) -> list[str]: ...
```

**Relevant state:**
- `locals`: a `defaultdict(list)` mapping each analyzed scope node to the `Def` objects created for definitions in that scope.
- `chains`: the normal def-use mapping; local discovery supplies lookup context for this mapping but does not replace it.

**`dump_definitions(self, node, ignore_builtins=True) -> list[str]`:**
Returns `sorted(d.name() for d in self.locals[node])`, preserving duplicate names because sorting is applied to the list of recorded definition names, not to a set. For a module node with `ignore_builtins=False`, builtin-origin `Def` objects are excluded if present; ordinary user definitions, including names that shadow builtins, are still reported by name.

### Component: what counts as local to a scope

A module, class body, function body, lambda, and comprehension-like expression each has its own local namespace during analysis. On entry to such a scope, Beniget creates a fresh set of precomputed local names and fresh tracking for `global` and `nonlocal` declarations. Imports bind names in the current scope; imports are not separate scopes.

Names that create local definitions include:
- function and async-function definitions, by their `name`, in the enclosing scope;
- class definitions, by their `name`, in the enclosing scope;
- ordinary assignment and annotated-assignment targets, including tuple/list destructuring and starred destructuring targets;
- `for` and `async for` targets;
- `with ... as name` and `async with ... as name` targets;
- exception handler targets from `except ... as name` / `except* ... as name` while they are in scope;
- import aliases: `import pkg.mod` binds `pkg`, `import pkg.mod as alias` binds `alias`, `from mod import name` binds `name`, and `from mod import name as alias` binds `alias`;
- wildcard imports: `from mod import *` contributes a synthetic local definition named exactly `"*"`, and this name appears in `dump_definitions(...)` output.

Function scopes also bind all AST argument forms as local definitions: positional parameters, parameters with defaults, varargs (`*args`), keyword-only parameters, and kwargs (`**kwargs`). Rebinding a parameter later creates another recorded definition, so a function parameter `a` followed by `a = 1` reports `['a', 'a']`.

Class bodies have their own local namespace. Method definitions become locals of the class by method name, and assignments in the class body become class locals as well; for example, a method `foo` and `bar = foo` in the same class produce class-scope definition names `['bar', 'foo']`. The class object itself is recorded in the enclosing scope, not as a normal local definition inside its own body.

`global` declarations redirect later bindings of those names to the module scope rather than the current function or class scope. `nonlocal` declarations make later bindings use an existing non-module outer definition instead of creating a fresh local definition in the declaring scope.

### Component: precomputed names versus final `locals` entries

The internal `CollectLocals` / `collect_locals` helper role is to compute a unique-name set for lookup classification only. That set answers “could this identifier be local somewhere in this scope?” and is used to detect local reads before an available binding exists. It must not be used as the final source of `DefUseChains.locals[node]`.

Final `locals[node]` is populated independently as the AST is visited and contains one `Def` per defining event that Beniget records. Consequences include:
- repeated definitions are preserved, such as two `def foo(): ...` statements or assignments to `x` in both branches of an `if`;
- branch and control-flow analysis may record multiple possible definitions for the same name;
- unique precomputed names do not erase duplicates in `dump_definitions(...)`.

Nested function and class bodies are not descended into when precomputing locals for an enclosing scope, although the nested function or class name itself is local to that enclosing scope. Lambda bodies and comprehension bodies are likewise excluded from the enclosing scope’s precomputed local set; their own targets belong to their own scope. This prevents comprehension iteration variables and lambda parameters from leaking into the surrounding function or module locals.

### Component: interaction with later name lookup

The precomputed local-name set is an input to name resolution. If a name is classified as local to a non-class scope but no reaching local definition is available at the use site, Beniget treats the access as a read-before-assignment-style miss and follows the normal unbound-name warning path. Class scope differs from function scope: a class-body reference may fall back to a module/global definition even when the same name is also assigned later in the class body. Wildcard-import definitions named `"*"` are considered possible providers for otherwise unresolved names in the same lookup process.

## Def-use chain analysis

`beniget.beniget.DefUseChains` is Beniget’s main forward analysis pass: it visits a parsed `gast` or standard-library `ast` module, records every definition introduced in each lexical scope, and links each definition to the `Def` objects that use it. The public workflow is instantiate, call `visit(module)`, then inspect `locals`, `chains`, or the dump helpers.

### Component: Public analysis visitor

#### Class: `beniget.beniget.DefUseChains`

**Import Path**: primary public form is `import beniget; beniget.DefUseChains(...)`. The implementation class is also available as `from beniget.beniget import DefUseChains`, and as `beniget.beniget.DefUseChains` once the package is imported.

**Signature:**
```python
class DefUseChains(gast.NodeVisitor):
    def __init__(self, filename: str | None = None): ...
```

**Parameters:**
- `filename`: optional string used only in diagnostics. When omitted, locations use `"<unknown>"`.

**Lifecycle and state:**
- One `DefUseChains` instance is intended to analyze one AST `Module` during its lifecycle.
- Before visiting, `module` is `None`, `future_annotations` is `False`, and `chains`/`locals` are empty analysis containers.
- After `visit(module)`, `module` is the visited module node. Module-level setup includes builtin definitions for lookup and detection of valid `from __future__ import annotations`; deferred function bodies and deferred annotations are processed before final inspection results are stable.
- `locals` is a `defaultdict(list)` mapping each scope node to `list[Def]`. Entries are `beniget.beniget.Def` objects, not raw AST nodes. The list records definitions encountered in that scope in encounter order; it is not deduplicated and is not limited to live definitions. Repeated assignments or repeated function/class definitions produce repeated `Def` entries with the same `name()`.
- `chains` is a `dict[node, Def]` mapping each visited AST node that participates in the graph to the `Def` object representing that node itself. It is not a reverse lookup and does not store a list of reaching definitions; use `Def.users()` or `UseDefChains` for those views.

**Core traversal contract:**
- Store targets create definitions in the current effective scope, including plain assignments, annotated assignments, loop targets, `with ... as` targets, function parameters, exception targets while inside the handler, and destructuring targets in tuples/lists including starred targets.
- `del name` is treated as a read of the current binding and as a deletion marker during analysis; deletion markers are removed from `locals` after module processing.
- Imports create alias-backed definitions: `import pkg.mod` binds `pkg`, `import pkg.mod as alias` binds `alias`, `from mod import name` binds `name`, and `from mod import name as alias` binds `alias`. Wildcard imports participate in lookup through a synthetic wildcard definition while still appearing as the imported alias definition.
- Function and async-function definitions create a definition in the enclosing scope. Defaults, decorators, return annotations, and argument annotations are visited according to the active annotation mode; the function body is analyzed as the function’s own scope. Class definitions create a definition in the enclosing scope, visit decorators/bases/keywords as users of the class definition, and analyze the class body as its own scope.
- Lambda expressions create a `Def` for the lambda expression; lambda parameters are locals of the lambda scope, and parameter uses in the lambda body link through the lambda’s chain.
- Expression nodes that combine other values create synthetic `Def` objects in `chains` and become users of their operands. This includes calls, boolean/binary/unary operations, comparisons, conditional expressions, constants, tuples/lists/dicts/sets in load context, attributes, subscripts/slices, awaited/yielded values, f-string nodes, and similar expression containers. Attribute names render as `.attr`; unnamed AST nodes render as `<TypeName>` such as `<Call>` or `<BinOp>`.
- Name reads link the use-site `Def` to all currently reaching definitions according to Beniget’s scope rules. Unresolved reads create a placeholder `Def` for the use site and emit a warning unless diagnostics are suppressed by the caller’s override.

### Component: Chain and definition inspection helpers

The dump helpers operate on `locals[scope_node]` and therefore return information for definitions local to that exact scope node. They all use the `Def` schema documented in the definition-modeling section: `Def.node`, `Def.name()`, `Def.users()`, and `Def.islive`.

#### Method: `beniget.beniget.DefUseChains._dump_locals`

**Signature:**
```python
def _dump_locals(self, node, only_live: bool = False) -> list[str]: ...
```

**Parameters:**
- `node`: scope node whose local definitions are summarized.
- `only_live`: when `True`, include only definitions whose `Def.islive` flag is true.

**Returns:**
- A `list[str]` grouped by `Def.name()`, with each entry formatted exactly as `"{name}:{line1,line2,...}"`. Line values are `getattr(def.node, "lineno", None)`, so missing line information appears as `None`.

**Notes:**
- Group order follows the first occurrence of each name in `locals[node]`; line order follows definition encounter order within that group.
- This method is a real method on the public class even though its leading underscore marks it as an inspection/debug formatter.

#### Method: `beniget.beniget.DefUseChains.dump_definitions`

**Signature:**
```python
def dump_definitions(self, node, ignore_builtins: bool = True) -> list[str]: ...
```

**Parameters:**
- `node`: scope node to inspect.
- `ignore_builtins`: controls the special module-scope branch for builtin filtering; default is `True`.

**Returns:**
- A sorted `list[str]` of `Def.name()` values from `locals[node]`. Duplicate names are preserved, so two local definitions named `foo` return `['foo', 'foo']` after sorting.

**Notes:**
- For module nodes with `ignore_builtins=False`, entries that are exactly the per-instance builtin `Def` objects are still excluded before sorting. User definitions that shadow builtin names remain ordinary local definitions.

#### Method: `beniget.beniget.DefUseChains.dump_chains`

**Signature:**
```python
def dump_chains(self, node) -> list[str]: ...
```

**Parameters:**
- `node`: scope node to inspect.

**Returns:**
- A `list[str]` containing `str(def_)` for each `Def` in `locals[node]`, in `locals[node]` order.

**String format:**
- Each chain renders as `"name -> (user1, user2, ...)"` using `Def.__str__()` recursively.
- User order is first-seen insertion order. Repeated user links are deduplicated by the underlying ordered user collection.
- Synthetic expression names use `Def.name()`: named definitions render as their identifier, aliases render as the bound import name, attributes render as `.attr`, and unnamed nodes render as `<TypeName>`.
- Cycles in recursive output are represented by numbered markers such as `(#1)`, matching `Def.__str__()` recursion protection.
- Example shapes include `a -> (a -> (<BinOp> -> ()))` for a loaded name feeding a binary operation and `bar -> (bar -> (.zeros -> (<Call> -> ())))` for an imported module used through an attribute call.

### Component: Diagnostics hooks

`DefUseChains` reports recoverable analysis diagnostics through overridable methods rather than raising by default.

**Relevant signatures:**
```python
def location(self, node) -> str: ...
def warn(self, msg, node) -> None: ...
def unbound_identifier(self, name, node) -> None: ...
```

**Behavior:**
- `location(node)` returns an empty string when `node` has no `lineno` attribute.
- Otherwise it returns `" at {filename}:{lineno}:{col_offset}"`, where `filename` is the constructor filename or `"<unknown>"`, and `col_offset` is `getattr(node, "col_offset", None)`.
- `warn(msg, node)` prints exactly `W: {msg}{location(node)}` to standard output.
- `unbound_identifier(name, node)` calls `warn("unbound identifier '{}'".format(name), node)`.
- Overriding `warn(self, msg, node)` is the supported customization point for callers that want diagnostics to raise exceptions or be collected elsewhere; unbound-name diagnostics flow through this hook.

Detailed lookup semantics, control-flow merging, annotation-specific resolution, and newer syntax edge cases are covered by the later ability sections; this section defines the base `DefUseChains` state shape and inspection contract used by those behaviors.

## Python name resolution semantics

Beniget’s name-resolution layer decides which definitions can satisfy a name use while preserving Python’s lexical-scope edge cases: direct class-body lookup, skipped enclosing class scopes, globals/nonlocals, deleted bindings, wildcard imports, and annotation-specific lookup.

### Component: Direct scope filtering helper

#### Function: `beniget.beniget._get_lookup_scopes`

**Import Path**: primary `from beniget.beniget import _get_lookup_scopes`; also accessible after `import beniget` as `beniget.beniget._get_lookup_scopes`.

**Signature:**
```python
def _get_lookup_scopes(heads: Iterable[object]) -> list[object]: ...
```

**Parameters:**
- `heads`: any iterable convertible to `list`, containing enclosing scope AST nodes ordered from outermost to innermost. The first element is normally the module scope and the last element is the direct enclosing scope for the lookup.

**Returns:**
- A new `list` of scope nodes, ordered from global/module scope to direct scope. The input iterable/list is not modified.

**Raises:**
- `ValueError("invalid heads: must include at least one element")` when `heads` is empty.

**Behavior contract:**
- The direct scope (`heads[-1]`) is always retained, even when it is a `ClassDef`.
- If there is only one scope, the return value is a one-element list containing that scope.
- When a module/global scope is present, it is retained as the first returned scope.
- Only intermediate scopes are filtered. Intermediate class scopes are omitted; intermediate function-like and comprehension scopes are retained.
- The accepted intermediate node classes are taken from the AST family of the direct scope, so the helper works with both `gast` and standard-library `ast` trees. The retained intermediate kinds are `FunctionDef`, `AsyncFunctionDef`, `Lambda`, `DictComp`, `ListComp`, `SetComp`, and `GeneratorExp`.

**Examples of required results:**
```python
_get_lookup_scopes((mod, fn, fn, fn, cls)) == [mod, fn, fn, fn, cls]
_get_lookup_scopes((mod, fn, fn, fn, cls, fn)) == [mod, fn, fn, fn, fn]
_get_lookup_scopes((mod, cls, fn)) == [mod, fn]
_get_lookup_scopes((mod, cls, fn, cls, fn)) == [mod, fn, fn]
_get_lookup_scopes((mod, cls, fn, lambd, gen)) == [mod, fn, lambd, gen]
_get_lookup_scopes((mod, fn, comp)) == [mod, fn, comp]
_get_lookup_scopes((mod, fn)) == [mod, fn]
_get_lookup_scopes((mod, cls)) == [mod, cls]
_get_lookup_scopes((mod,)) == [mod]
```

### Component: Ordinary lookup semantics in `DefUseChains`

Ordinary name lookup is exposed through `DefUseChains` results rather than through a separate public function. Internally, `compute_defs` performs the lookup for a loaded name, and `defs = compute_defs` is the default resolver alias used by visitors; annotation processing temporarily swaps this alias to the annotation resolver.

**Behavior contract:**
- Lookup starts in the direct active scope, including direct class bodies. While walking outward, enclosing class scopes are skipped because their members require qualified access from nested functions, lambdas, nested classes, and comprehensions.
- `global` declarations cause module-level definition maps to be included in the lookup. `nonlocal` declarations alias an enclosing binding when the declaration is visited; unresolved nonlocals emit the normal unbound warning.
- `invalid_name_lookup` is a falsey/truthy read-before-assignment check driven by precomputed local names. If the name is not a precomputed local, it returns a falsey value (`None`). In non-class scopes, a precomputed local with no current local binding is invalid. In class scope, the same situation is invalid only when neither a class-local nor a top-level/global definition is available.
- A concrete successful lookup returns the non-deleted `Def` objects for the first matching definition layer. If wildcard-import definitions were accumulated before that concrete match, the wildcard definitions precede the concrete definitions in the returned list.
- Deleted definitions shadow older definitions. If the lookup reaches a layer containing the requested name but all reaching defs for that name are deletion defs, lookup stops immediately and does not fall through to older scopes or builtins.
- Wildcard imports are tracked under the synthetic name `"*"` and accumulate as fallback candidates while the search continues. If no concrete binding is found but wildcard imports are available, lookup returns those wildcard `Def` objects followed by a placeholder `Def` for the use site.
- If nothing resolves, lookup creates and returns a one-element list containing a placeholder `Def` for the use site. It emits `unbound identifier '{name}'` through the normal warning hook only when `quiet` is false and no deferred-undefined collection is active; loop/deferred contexts may postpone that warning until later resolution.

### Component: Annotation lookup differences

Annotation-name lookup uses the same scope-filtering model as `beniget.beniget._get_lookup_scopes`, but it intentionally differs from ordinary runtime lookup.

**Behavior contract:**
- Annotation lookup ignores `global` and `nonlocal` declarations.
- After scope filtering, when more than one scope remains, module/global scope is preferred before the theoretical runtime scopes. Equivalently, the module scope must be the first scope searched even though the lower-level lookup consumes its scope list from the end.
- A successful annotation lookup returns the list of live `Def` objects from the first scope in which the requested name is found, preserving that scope’s local-definition order.
- Builtin names, wildcard-import-only names, and unbound names are not considered successes for this annotation-specific lookup. They raise `LookupError("'{name}' not found in {heads[-1]}, might be a builtin")` so the caller can fall back to ordinary lookup where appropriate.
- An empty `heads` input propagates the same `ValueError("invalid heads: must include at least one element")` contract defined by `beniget.beniget._get_lookup_scopes`.

These rules combine with the definition-object and local-scope machinery documented elsewhere: lookup returns `Def` objects, local-name precomputation identifies read-before-assignment cases, and deferred annotation processing decides when the annotation resolver is active.

## Control-flow-aware binding propagation

`DefUseChains` propagates definitions through Python control flow as a conservative static analysis: after a branch, loop, or exception construct, later uses are linked to every definition that may reach that point. This affects the public analysis products `chains`, `locals`, `dump_chains(...)`, and `Def.islive` as observed through `_dump_locals(..., only_live=True)`.

### Component: Public owner and observable state

**Import Path**: canonical public form `import beniget; beniget.DefUseChains`; also available as `from beniget import DefUseChains` and `from beniget.beniget import DefUseChains`.

#### Class: `DefUseChains`

**Signature:**
```python
class DefUseChains(gast.NodeVisitor):
    def __init__(self, filename=None): ...
```

**Parameters:**
- `filename` (`str | None`, default `None`): optional filename used by warning-location formatting.

**Control-flow-visible outputs:**
- `chains`: maps AST nodes to `Def` objects and records user links from reaching definitions to later uses.
- `locals`: maps each scope node to all definition objects created in that scope, including definitions that are no longer live.
- `Def.islive`: remains `True` only for definitions that may still reach the end of their scope after assignments, deletes, and control-flow merges.
- `dump_chains(node)` and `_dump_locals(node, only_live=True)` expose the merged reaching-definition and liveness results.

### Component: Conditional and dead-code propagation

For `if` statements, the condition expression is analyzed first. The body and `else` branch are analyzed from copies of the incoming reaching definitions, then merged back into the surrounding context. Incoming definitions remain available unless overwritten or deleted on all relevant paths. If both branches bind the same name, both branch definitions can remain live and can both be linked to a later use. If only one branch binds a name, that binding is added as a possible reaching definition rather than replacing all incoming definitions.

Beniget’s dead-code suppression is intentionally limited to the terminators it models in block processing: statements after `break`, `continue`, or `raise` in the same processed block do not add definitions or users. `return` is different in this implementation: its value expression is visited, but it does not activate the same dead-code suppression for following statements in the analyzed function body.

A `del name` creates an intermediate deleted binding that shadows older live bindings during lookup and can make later reads unbound; these deletion markers are removed from `locals` after the module visit completes. Their liveness effect remains visible: if all possible reaching paths delete a name, no assignment for that name is live at the end of the scope.

### Component: Loop propagation

`for`, `async for`, and `while` loops are over-approximated. Beniget does not constant-fold loop conditions or prove reachability. After a loop, a later use may be linked to any combination of:
- definitions that existed before the loop, because the loop body may not run;
- target and body definitions from one or more possible iterations;
- definitions reaching a `continue`, which may feed later iterations and post-loop state;
- definitions reaching a `break`, which may reach code after the loop;
- definitions from a loop `else` block, even when a more precise analysis could prove that block unreachable.

Consequently, loop-body assignments may remain live together with pre-loop assignments. If a loop body assigns and then deletes a name, the incoming pre-loop definition can remain the only live definition because the body may not execute. Statements after a modeled `break` or `continue` in the same loop block are treated as unreachable for binding purposes.

### Component: Exception-flow propagation

For `try` statements, assignments made in the `try` body and in the `else` block are accumulated as definitions that may have happened and are merged outward. This is deliberately conservative: names assigned in either the protected body or the `else` block can reach after the `try` statement.

Each `except` handler contributes an additional possible definition set. An exception target introduced by `except ... as name` or `except* ... as name` is treated as deleted when the handler exits, matching Python’s cleanup of exception variables. A later bare use of that target is therefore unbound unless the value was copied to another name inside the handler. The copied name remains available after the `try` because handler-local assignments are merged outward.

The `finally` block is analyzed after the `try`/`except`/`else` merge and its effects apply last. A rebinding in `finally` kills earlier reaching definitions for that name; deletion in `finally` can make later uses unbound. If multiple handlers assign the same name, their assignments can all be live unless a later `finally` rebinding or deletion overrides them. `try`/`except*` follows the same propagation contract as ordinary `try`/`except` where supported by the active Python AST.

### Component: Deferred nested-scope analysis

Function bodies, async function bodies, and lambda bodies are not analyzed at the point where the definition expression is encountered. At declaration time, Beniget records the function or lambda object, analyzes decorators, defaults, and immediate annotations as appropriate, and saves the current scope/reaching-definition environment. After the enclosing module body has been processed, deferred function and lambda bodies are analyzed using the saved definition-time environment.

This ordering is observable: a name used inside a function or lambda resolves against the bindings available where that function or lambda was defined, not against later module statements that appear after the definition. Lambda default values are evaluated during the declaration phase, while the lambda body is resolved during the deferred body phase. After deferred function/lambda bodies are processed, postponed annotations are processed as described by the annotation-handling ability.

### Component: Liveness contracts at joins

Control-flow joins update `Def.islive` conservatively:
- A straight-line reassignment kills the previous live definition for that name.
- Assignments in both branches of an `if` remain live together after the join; a later unconditional reassignment kills them.
- If every branch assigns and then deletes the same name, no assignment for that name is live after the join.
- Loop joins may leave both incoming and loop-created definitions live because zero iterations, later iterations, `break`, `continue`, and `else` paths are all possible in the model.
- Try/handler assignments are live after the statement unless all possible reaching definitions are deleted or a `finally` block rebinds/deletes the name.

These liveness rules affect inspection, not just internal lookup: `locals[scope]` retains all non-deletion definitions created in the scope, while `_dump_locals(scope, only_live=True)` filters that list to the definitions whose `islive` flag survived the control-flow propagation.

## Annotation and future-import handling

Beniget separates annotation analysis from ordinary expression analysis when postponed annotations are enabled. The module visitor first detects active top-of-file `__future__` imports, then either resolves annotation expressions immediately or queues them so they can be resolved later against the definitions and scope context that are valid for postponed annotation semantics.

### Component: top-of-module `__future__` detection

#### Class: `beniget.beniget._CollectFutureImports`

**Import Path**: `from beniget.beniget import _CollectFutureImports`

**Signature:**
```python
class _CollectFutureImports(gast.NodeVisitor):
    def __init__(self): ...
    def generic_visit(self, node): ...
```

`beniget.beniget._CollectFutureImports` is a small visitor for collecting future-feature names that are active for a module. Although it is an internal helper, it is importable from `beniget.beniget`; the compatible usage pattern is: instantiate it, call `.visit(module)`, then read `.FutureImports`.

**State and behavior:**
- `FutureImports` is a mutable `set[str]`, initially empty.
- Visiting a module scans `node.body` from the beginning only. Scanning continues across leading string-expression docstrings and valid `from __future__ import ...` statements, and stops at the first disallowed statement or node kind.
- A valid future import has `node.level == 0` and `node.module == "__future__"`; every imported alias contributes `alias.name` to `FutureImports`.
- Non-future imports, assignments, function/class definitions, calls, non-string constants, and any other unhandled top-level node terminate the scan. Later future imports are therefore ignored.
- String constants are accepted as leading docstring expressions; non-string constants are not.

**Method: `beniget.beniget._CollectFutureImports.generic_visit`**
```python
def generic_visit(self, node): ...
```
For this visitor, the generic handler is a stop signal rather than a recursive traversal. Any node type not handled explicitly by the future-import scanner ends collection immediately and does not recurse into that node.

#### Supporting helper: `collect_future_imports`

**Signature:**
```python
def collect_future_imports(node): ...
```

`collect_future_imports(node)` requires `node` to be a module node from the same AST family as the input tree; otherwise its assertion fails. It returns the `set[str]` collected by `_CollectFutureImports` after visiting that module. Beniget uses this helper at module-entry time to decide whether the `annotations` future feature is active. A valid `from __future__ import annotations` also creates the normal import definition named `annotations`, so def-use chain dumps include an entry such as `annotations -> ()`.

### Component: postponed-annotation lookup

#### Function: `lookup_annotation_name_defs`

**Import Path**: `from beniget.beniget import lookup_annotation_name_defs`

**Signature:**
```python
def lookup_annotation_name_defs(name, heads, locals_map): ...
```

`lookup_annotation_name_defs` resolves a simple identifier for postponed annotation handling. It returns the same kind of `Def` objects stored in `DefUseChains.locals[...]`; callers must not expect raw AST nodes or strings.

**Parameters:**
- `name` (`str`): identifier to resolve.
- `heads`: ordered scope path with the module first and the direct enclosing annotation scope last.
- `locals_map`: mapping from scope nodes to local `Def` objects, normally `DefUseChains.locals`.

**Returns:**
- A non-empty list of live `Def` objects for `name`.

**Raises:**
- `ValueError("invalid heads: must include at least one element")` when `heads` is empty.
- `LookupError("'{name}' not found in {heads[-1]}, might be a builtin")` when the annotation-specific lookup cannot resolve the name. This includes truly unbound names, builtin-only names, and names available only through a wildcard import.

**Scope and precedence contract:**
- Non-direct class scopes are ignored for simple annotation-name lookup. This means a nested class does not see local names of its enclosing class unless they are qualified through an object that is visible, such as `C.field`.
- The direct scope is retained even when it is a class. Function, async function, lambda, generator-expression, and comprehension scopes between the module and the direct scope are also retained.
- When more than one retained scope exists, module/global definitions are tried first. If no live module definition exists, lookup then tries the direct scope, followed by retained enclosing non-class scopes from nearest to farthest.
- `global` and `nonlocal` declarations are not interpreted by this helper. Ordinary lookup may still account for them when `DefUseChains.compute_annotation_defs` falls back after a `LookupError`.

Consequences of this precedence are intentionally different from normal runtime expression lookup: a top-level alias can override a class-local name in postponed annotations; a direct class body can supply names for its own deferred annotations when the module has no such name; enclosing class bodies are skipped for nested classes and methods; and builtin or star-import-only names are reported as lookup failures by this helper so that the caller can use the ordinary fallback path.

### Component: integration with `DefUseChains`

#### Annotation mode flag

`DefUseChains.future_annotations` is initialized to `False`. During `visit_Module`, Beniget collects top-of-module future imports and updates the flag with an OR operation: a caller may set `future_annotations = True` before visiting, and module processing preserves that setting while also enabling it when the collected future imports contain the string `"annotations"`.

#### Immediate versus deferred annotation sites

When postponed annotations are disabled, annotation expressions are visited as part of the ordinary declaration traversal:
- function argument annotations, including positional-only, positional, vararg, keyword-only, and kwarg annotations;
- function return annotations;
- annotated assignment annotations;
- supported `Name.annotation` compatibility fields when present.

When postponed annotations are enabled, function argument annotations, function return annotations, and annotated-assignment annotations are queued instead of resolved at their syntactic declaration point. The queue must preserve enough context to later resolve each annotation as if it were evaluated from the original annotation site, and the resulting uses must still be linked into the same `Def`/user chain graph as immediate annotations. Function decorators, default argument values, annotated-assignment values, and assignment targets are still processed in the normal declaration order; only the annotation expressions themselves are postponed.

Deferred annotation work is processed after the module body has been analyzed and after deferred function bodies have been processed. This timing lets self-referential annotations such as `def f(x: f) -> f` link to the function definition when postponed annotations are active, while the same annotations are treated as unbound in immediate mode.

#### `compute_annotation_defs`

**Signature:**
```python
def compute_annotation_defs(self, node, quiet=False): ...
```

While deferred annotations are being processed, name nodes are resolved by `compute_annotation_defs`. It first calls `lookup_annotation_name_defs(node.id, current_scopes, self.locals)`. If that raises `LookupError`, Beniget falls back to ordinary `compute_defs(node, quiet=quiet)`. This fallback is required so module builtins, wildcard imports, and ordinary Python name-resolution cases can still participate in annotation chains. If the fallback also cannot resolve the name and `quiet` is false, the normal unbound-name warning path is used, with the same `W: unbound identifier 'name' ...` formatting as ordinary def-use analysis.

### Component: observable edge cases

- A module docstring may precede `from __future__ import annotations`; arbitrary non-string top-level expressions may not.
- Future imports are only recognized before the first disallowed top-level statement. A later `from __future__ import annotations` does not enable postponed handling.
- Postponed lookup prefers a live module definition over a direct class-local definition for the same simple name.
- Direct class locals are visible for annotations whose saved direct scope is that class; enclosing class locals are not visible as simple names from nested class scopes.
- Wildcard imports and builtins are intentionally not resolved by `lookup_annotation_name_defs` itself, but `DefUseChains.compute_annotation_defs` can resolve them through ordinary lookup fallback.

## Modern Python syntax support

Modern Python syntax is supported through the normal `DefUseChains` workflow: parse with `gast` or the standard-library `ast`, run `visit(module)`, then inspect `locals`, `chains`, `dump_chains()`, or `dump_definitions()`. Newer constructs are integrated into the same `Def` graph and use the shared `Def.name()` fallback, so unnamed syntax nodes appear in printed chains as `"<TypeName>"`.

### Component: Public analysis surface

**Import Path**: `from beniget import DefUseChains`

```python
class DefUseChains(gast.NodeVisitor):
    def __init__(self, filename=None): ...
```

Modern-syntax support is behavior of this visitor, not a separate public API. Individual node visitors should preserve the existing analysis products: each relevant expression or pattern container gets a `Def(node)` chain head when visited, and child uses are linked to that head where the syntax represents an expression dependency. This is why chain dumps may contain synthetic names such as `<NamedExpr>`, `<GeneratorExp>`, `<ListComp>`, `<SetComp>`, `<DictComp>`, `<comprehension>`, `<FormattedValue>`, `<JoinedStr>`, `<MatchSequence>`, `<MatchClass>`, and `<MatchMapping>`.

### Component: Newer expression and async forms

`DefUseChains` handles async syntax with the same binding rules as synchronous equivalents: `async def` defines the function name like `def`, `async for` binds loop targets like `for`, and `async with ... as name` binds optional variables like `with`.

Expression nodes added or standardized in newer Python versions participate in chains as follows:

- `await expr` and `yield from expr` create a chain head for the outer node and link `expr` to it. `yield expr` does the same when a yielded value is present.
- `ast.Constant`/`gast.Constant` creates a chain head for the literal itself; printed output uses `<Constant>` on modern ASTs.
- f-strings create chain heads for both formatted fields and the joined string. A formatted value links its value expression, and also its format specification when present; the joined string links each value segment. Nested calls can therefore include paths like `<FormattedValue> -> (<JoinedStr> -> (<Call> -> ()))`.
- An assignment expression creates a `<NamedExpr>` chain head and links the value side to it. The special binding behavior applies only when the target is a `Name`; non-`Name` targets are not rebound by this special path.

### Component: Comprehensions and assignment expressions

List, set, dict, and generator comprehensions are analyzed as nested comprehension scopes. The outermost generator iterable is evaluated in the surrounding scope, while inner generator iterables, targets, filters, and element/key/value expressions are evaluated inside the comprehension scope. The comprehension object and each generator clause can appear as chain heads, for example `<GeneratorExp>` and `<comprehension>`.

Assignment-expression targets inside comprehensions are stored in the first enclosing scope that is not itself a comprehension. This makes a name assigned by a walrus expression inside a generator expression visible after the comprehension in the enclosing function/module scope. The exception is specific to comprehensions nested directly in a class body: if the first non-comprehension scope would be a `ClassDef`, the walrus target is not bound and a warning is emitted.

Invalid assignment-expression/comprehension combinations do not raise out of `DefUseChains.visit(...)`. They are reported through the normal `warn()`/`location()` formatting (`W: {message} at {filename}:{lineno}:{col_offset}`, using `<unknown>` when no filename was supplied), and the invalid walrus target is not registered as a local definition. The required messages are:

- `assignment expression cannot be used in a comprehension iterable expression`
- `assignment expression cannot rebind comprehension iteration variable '{name}'`
- `assignment expression within a comprehension cannot be used in a class body`

For the first two validation failures, the warning location is the comprehension node being analyzed. For the class-body prohibition, the warning location is the walrus target name node.

### Component: Structural pattern matching

On runtimes/parsers that expose Python 3.10 pattern nodes, `match` statements participate in ordinary def-use analysis. The match subject is analyzed as an expression. Case guards and patterns are analyzed before the case body; the current behavior analyzes a guard expression before the pattern captures for that case. Pattern captures are definitions in the surrounding active scope, and each case body contributes possible reaching definitions that are merged cumulatively in case order, using the same conservative merge model as other branch control flow. A name captured in any case may therefore remain available after the `match` and may receive users from both the case body and later statements.

Supported pattern families include value and singleton patterns, sequence patterns, mapping patterns, class patterns, starred captures, `as` captures, and `or` patterns. Observable binding behavior:

- Sequence patterns behave like loaded list containers over their subpatterns; captures inside them link through a `<MatchSequence>` chain head.
- Mapping patterns behave like dict-pattern containers; a `**rest` name is a binding, and the mapping container may appear as `<MatchMapping>`.
- Class patterns behave like call-shaped uses: the class expression and positional/keyword subpatterns link through `<MatchClass>`.
- `MatchStar` and `MatchAs` bind `name` when present; because `Def.name()` treats those nodes as named captures, their local definitions print as the captured name rather than only as a synthetic type name.
- `MatchOr` visits all alternatives and links alternative pattern containers through the outer or-pattern chain head.

### Component: AST-family and version compatibility

The same contracts apply to supported `gast` and standard-library `ast` trees, but only for node classes available in the active parser/runtime. Older runtimes that cannot create a syntax node naturally do not exercise that visitor path; before Python 3.8 there is no assignment-expression syntax to validate. Pattern-matching behavior likewise depends on Python 3.10-compatible AST support being present.

## Use-def chain inversion

`beniget.beniget.UseDefChains` adapts a completed forward `DefUseChains` analysis into the reverse view: from a use-site AST node to the possible `Def` objects that define the value used there. This is intended for dependency and capture analyses that need to walk from reads back to definitions, including builtin-origin definitions.

### Component: Reverse mapping from uses to definitions

#### Class: `beniget.beniget.UseDefChains`

**Import Path**: primary tested/internal form: `from beniget.beniget import UseDefChains`
**Public re-export**: `from beniget import UseDefChains` and `import beniget; beniget.UseDefChains(...)`

**Signature:**
```python
class UseDefChains:
    def __init__(self, defuses: DefUseChains): ...
    def __str__(self) -> str: ...
```

**Parameters:**
- `defuses` (`DefUseChains`): a `DefUseChains` instance whose `visit(module)` has already been run for the AST being analyzed. `UseDefChains` is a pure adapter over that existing analysis; it does not visit the AST, recompute scope information, or validate that the input has been populated.

**Public attribute:**
- `chains` (`dict[node, list[Def]]`): maps use-site nodes to plain Python lists of possible defining `Def` objects. The returned `Def` objects use the same public schema as forward chains: callers commonly inspect `.node`, `.name()`, and `.users()`.

**`chains` key and value contract:**
- Keys are AST nodes that are use sites according to the completed forward analysis.
- Every `Name` node in `Load` or `Del` context that appears in the forward analysis is present as a key, even when its list of defining `Def` objects is empty.
- Non-`Name` nodes, such as calls or constants, are present only when at least one definition records that node as a user.
- `chains` is an ordinary `dict`; indexing any node that was not inserted raises the normal `KeyError`.
- Values are append-only-style `list[Def]` collections derived from the forward def-use links. They are not sets, are not deduplicated or normalized by `UseDefChains`, and preserve the encounter order supplied by the source `DefUseChains` data. Sorting is only applied by `__str__`, not to the stored lists.
- Builtin-origin definitions are included when they have users. Such `Def` objects may wrap builtin/runtime objects rather than AST nodes from the visited module, so ancestry lookups on `def_obj.node` can fail with `KeyError` for those definitions.

**String representation:**
```python
str(udc) -> str
```

`__str__()` returns a deterministic summary of the reverse mapping. Each entry has the form:

```text
{use_name} <- {{def_name_1, def_name_2, ...}}
```

where `use_name` is rendered as `Def(use_node).name()`. Definition names inside one entry are sorted lexicographically. Entries themselves are sorted by rendered `use_name`, then joined with `", "`. If there are no reverse-chain entries, the result is the empty string.

Observable examples include:
```text
a <- {a}
<Call> <- {<Constant>, <Constant>, bar}, bar <- {bar}
<Call> <- {e, print}, KeyError <- {<type>}, e <- {e}, int <- {<type>}, print <- {<builtin_function_or_method>}
```

### Component: Typical workflow

Use-def inversion is constructed after the forward pass:

```python
import gast as ast
from beniget import DefUseChains, UseDefChains

module = ast.parse("a = 1\na")
duc = DefUseChains()
duc.visit(module)
udc = UseDefChains(duc)
```

After construction, `udc.chains[some_use_node]` returns the list of possible defining `Def` objects for that use node, subject to the key-presence rules above.

## Unused-definition CLI checks

Beniget includes a small `python -m beniget` command-line workflow that parses Python source from files or standard input, runs the normal ancestor and def-use analyses, and emits plain-text warnings for definitions whose recorded `users()` collection is empty.

### Component: CLI entry point and import surface

**Import Path:** `beniget.__main__`

The executable module is `beniget.__main__`; running `python -m beniget` executes that module directly. The CLI imports `Ancestors` and `DefUseChains` from the package root, but the CLI driver class `Beniget` itself lives only in `beniget.__main__` and is not re-exported by `beniget.__init__` / `beniget.__all__`.

#### Class: `beniget.__main__.Beniget`

**Signature:**
```python
class Beniget(ast.NodeVisitor):
    def __init__(self, filename, module): ...
    def check_unused(self, node, skipped_types=()): ...
    def visit_Module(self, node): ...
    def visit_FunctionDef(self, node): ...
```

**Parameters:**
- `filename`: path string used in diagnostics; any falsey value is normalized to `"<stdin>"`.
- `module`: an already parsed module node, normally produced by `gast.parse`.

**Lifecycle and side effects:**
- Construction is eager. `__init__` builds an `Ancestors` index for `module`, builds `DefUseChains(self.filename)` and visits `module`, then visits `module` with the CLI visitor itself.
- Instantiating `Beniget` may immediately print warnings; there is no separate public `run()` or `main()` method and no structured return value.

### Component: unused-definition warning rules

#### Method: `Beniget.check_unused`

**Signature:**
```python
def check_unused(self, node, skipped_types=()): ...
```

**Behavior:**
- Iterates over `self.defuses.locals[node]` in recorded order.
- A local definition is reported only when `local_def.users()` is empty/falsey.
- Definitions named exactly `"_"` are always ignored.
- Definitions whose underlying `local_def.node` is an instance of any class in `skipped_types` are ignored.
- If the defining node has no `lineno`, location reporting climbs through `self.ancestors.parent(...)` until it reaches an ancestor with line information. There is no additional fallback if no such ancestor exists.
- If the resolved location is an `ast.ImportFrom` whose `module` is exactly `"__future__"`, the warning is suppressed.
- Warnings are emitted with `print(...)` to standard output, not stderr or a logging layer.

**Exact warning format:**
```text
W: '{name}' is defined but not used at {filename}:{lineno}:{col_offset}
```
`{name}` is `local_def.name()`, and `{filename}` is the normalized filename stored on the `Beniget` instance.

### Component: scope coverage

#### Method: `Beniget.visit_Module`

**Signature:**
```python
def visit_Module(self, node): ...
```

**Behavior:**
- First visits child nodes normally.
- If `self.filename.endswith("__init__.py")`, module-level unused-definition checks are skipped entirely.
- Otherwise, module-scope checking calls `check_unused` while suppressing definitions backed by `ast.FunctionDef`, `ast.AsyncFunctionDef`, `ast.ClassDef`, or `ast.Name` nodes. The observable consequence is that top-level functions, async functions, classes, and plain name assignments are not reported by the CLI at module scope; imports and other non-skipped definition nodes may still be reported.

#### Method: `Beniget.visit_FunctionDef`

**Signature:**
```python
def visit_FunctionDef(self, node): ...
```

**Behavior:**
- Visits the regular function body first, then calls `check_unused(node)` with no skipped types.
- This is the CLI path that reports unused regular-function parameters and local definitions, except for the general exclusions such as the name `"_"`.
- The CLI visitor does **not** define `visit_AsyncFunctionDef` and does not alias it to `visit_FunctionDef`. Although `DefUseChains` can analyze async functions, this CLI’s own unused-local check is only applied to regular `FunctionDef` scopes; async function bodies are traversed by generic visiting and their function-local definitions are not passed to `check_unused` by the CLI.

### Component: module execution workflow

**Import Path:** `beniget.__main__`

When the module is executed, it processes `sys.argv[1:]` in order. If no paths are provided, it processes a single standard-input stream and reports locations under `"<stdin>"`.

**Behavior:**
- Each path is opened with the built-in `open(path)`; the stdin case reads directly from `sys.stdin`.
- Source text is parsed with `gast.parse` imported in the module as `ast.parse`.
- For each parsed module, `Beniget(path, module)` is instantiated for its side effects.
- File I/O errors and parse errors are not caught, wrapped, or reformatted by this CLI module; they propagate normally.
- All unused-definition diagnostics produced by this path use the stdout warning format above. The module does not implement an argument parser, custom exit-status protocol, or stderr-specific diagnostic channel.

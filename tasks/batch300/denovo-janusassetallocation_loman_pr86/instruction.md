Implement the Python repository from scratch in `/workspace/loman` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`loman` is a Python library for building and running dependency-aware computation graphs. It models calculations as a directed acyclic graph (DAG) of input and derived nodes, tracks each node’s state, and recomputes only the parts of the graph affected by changed inputs or definitions. The primary interface is the Python API centered on `Computation`, with additional decorators and factory helpers for defining graphs imperatively or from annotated classes.

In practice, Loman is aimed at analytical pipelines, research workflows, and other systems where inputs update at different times and full recomputation is wasteful. A computation can be edited at runtime, partially evaluated for selected outputs, inspected for values, states, timing, and source, and rendered as a Graphviz diagram for debugging or communication.

Major workflows in the repository include:
- **Graph construction and composition** through `Computation.add_node`, reusable subgraphs via `add_block`, links between nodes, and hierarchical node paths represented by `NodeKey`.
- **Selective execution** with state-aware `compute` and `compute_all`, support for injected values, pinned nodes, placeholders, and executor-based parallel evaluation.
- **Declarative graph definitions** using decorators such as `@calc_node`, `input_node`, `block`, and `computation_factory` to turn Python classes into reusable computation definitions.
- **Inspection and visualization** through dictionary/dataframe-style exports, attribute views over values and states, and `GraphView`/`draw()` for state- or timing-colored graph rendering.
- **Persistence and object transformation** via dill-based computation serialization and a separate transformer framework for converting Python objects, dataclasses, attrs classes, and NumPy arrays to and from dictionary form.

## Dependency graph modeling

Loman models a computation as a directed dependency graph whose nodes are either externally supplied inputs or calculated values. Graph construction is centered on `Computation.add_node(...)`, with a decorator convenience API, optional constant arguments, inferred or explicit dependency wiring, placeholder nodes for unresolved dependencies, and metadata used by later execution, inspection, serialization, and visualization layers.

### Component: Public graph-construction entry points

#### Function: `node`

**Import Path**: `from loman import node` (public export for `src.loman.computeengine.node`)

**Signature:**
```python
def node(comp, name=None, *args, **kw): ...
```

**Behavior:**
- Returns a decorator that registers the decorated function on `comp` by calling `comp.add_node(...)`.
- If `name is None`, the node name is the decorated function’s `__name__`; otherwise `name` is used.
- `*args` and `**kw` are forwarded to `Computation.add_node`, so forms such as `@node(comp)`, `@node(comp, name="c", args=["b"])`, and `@node(comp, kwds={"x": "b"})` are supported.
- The decorated callable remains directly callable and forwards arguments to the original function. Source inspection for the graph node should still report the original decorated function source, including the `@node(...)` decorator line, when accessed through `Computation.get_source(name)`.

#### Class/method: `Computation.add_node`

**Import Path**: `from loman import Computation, C`

**Signature:**
```python
class Computation:
    def add_node(
        self,
        name,
        func=None,
        *,
        args=None,
        kwds=None,
        value=_MISSING_VALUE_SENTINEL,
        converter=None,
        serialize=True,
        inspect=True,
        group=None,
        tags=None,
        style=None,
        executor=None,
        metadata=None,
    ): ...
```

**Node kinds:**
- With `func=None`, the node is an input/value node. If `value` is supplied, including `None`, the value is stored and the node becomes `States.UPTODATE`; otherwise it starts as `States.UNINITIALIZED`.
- With `func` supplied, the node is a calculation node. It becomes `States.COMPUTABLE` once all dependency predecessors are `States.UPTODATE`; otherwise it remains uninitialized/stale until dependencies are ready.

**Name handling:**
- String names are parsed as slash-delimited hierarchical paths. Leading `/` is accepted. A calculated node under a path resolves inferred parameter names relative to its parent path, e.g. a parameter `a` for node `foo/b` refers to `foo/a`.
- Non-string names are not stringified. They are represented as a single path part and round-trip through public APIs as the original object for one-part keys; this includes integers and tuples such as `("fib", 1)`.

**Dependency mapping:**
- `args=[...]` wires positional arguments by index. Entries may be node names or `C(value)` constants. Positional mappings can fill ordinary positional parameters and continue into a function’s `*args`.
- `kwds={parameter_name: source, ...}` wires keyword arguments. Sources may be node names or `C(value)` constants. If the function accepts `**kwds`, extra keys in the mapping are passed through as keyword arguments.
- With `inspect=True`, ordinary parameters not already filled by `args` are inferred from parameter names. If a parameter has a Python default and no matching node exists, no placeholder is created and the function default is used. If a matching node already exists, it is wired as a dependency and overrides the Python default.
- With `inspect=False`, no signature inference is performed; callers must provide any required `args` and/or `kwds` explicitly.
- Missing dependency nodes are automatically created as `States.PLACEHOLDER`. A placeholder later redefined with `add_node("name")` becomes a normal `States.UNINITIALIZED` input node; dependents do not become computable until that input receives an up-to-date value.

**Other modeling attributes:**
- Re-adding an existing node replaces its predecessor wiring, function/value definition, tags, style, group, executor, converter, and metadata according to the new call. Descendants are invalidated as appropriate; redefining with `value=...` makes the node immediately `UPTODATE` and can make direct successors `COMPUTABLE`.
- `converter`, when provided, is applied to values supplied through `add_node(..., value=...)`, later inserts, and successful calculated outputs. If conversion fails on a direct value insertion path, the node enters `States.ERROR` and the converter exception is re-raised.
- `serialize=True` adds the serialization system tag; `serialize=False` omits it.
- `tags` are stored set-like. `style` is a single stored value or `None`. `executor` and `group` are stored as node attributes for later execution/rendering behavior.
- `metadata`, if supplied, is stored for that node path and returned by `metadata(name)`.

### Component: Modeling introspection and annotations

**Import Path**: `from loman import Computation`

Relevant public methods on `Computation`:

```python
def get_inputs(self, name): ...
def get_outputs(self, name): ...
def get_definition_args_kwds(self, name) -> tuple[list, dict]: ...
def metadata(self, name): ...
def tags(self, name): ...
def nodes_by_tag(self, tag) -> set: ...
def set_tag(self, name, tag): ...
def clear_tag(self, name, tag): ...
def styles(self, name): ...
def set_style(self, name, style): ...
def clear_style(self, name): ...
```

**Behavior contracts:**
- `get_inputs(name)` returns immediate upstream dependencies using caller-facing node names. For positional dependencies, returned order follows positional argument order; keyword-only dependencies follow the graph’s stored keyword wiring. Passing a list of names returns a list of per-node results.
- `get_outputs(name)` returns immediate downstream dependents, also supporting list input with per-node results.
- `get_definition_args_kwds(name)` returns `(args_list, kwds_dict)` describing the node’s definition rather than current values. Dependency sources are returned as caller-facing names. Constant positional and keyword values are wrapped as `C(value)`. Positional holes may appear as `None` when needed to preserve indexes, and keyword mapping order follows the stored definition order.
- `metadata("")` accesses root computation metadata supplied to `Computation(metadata=...)`. `metadata(name)` returns a mutable dict, creating an empty dict for an existing node or existing intermediate tree path such as `"foo"` when `"foo/bar"` exists. A nonexistent graph/tree path raises `NonExistentNodeError` / `NonExistentNodeException`.
- `tags(name)` returns a set. `set_tag` and `clear_tag` accept one name or a list of names and one tag or an iterable of tags; duplicate sets and clearing absent tags are no-ops. `nodes_by_tag(tag)` returns a `set` of matching node names, and a collection of tags returns the union.
- `styles(name)` returns the stored single style value or `None`. `set_style` and `clear_style` accept one name or a list of names; clearing resets the style to `None`.

### Component: Hierarchical naming essentials

Loman’s graph APIs normalize names through `NodeKey` path objects. For modeling purposes, the essential contract is that slash-delimited strings represent hierarchical paths, quoted string path parts can contain `/` and round-trip safely, `NodeKey.root()` represents the empty root path, and parent-relative dependency inference uses the calculated node’s parent path. Detailed wildcard matching and tree-navigation helpers belong to the hierarchical naming layer, but graph construction must preserve these normalization rules so node names, dependency edges, metadata paths, and attribute-style views agree.

### Component: Declarative modeling helpers

**Import Path**: `from loman import input_node, calc_node, block, computation_factory, ComputationFactory`

Class-style helpers are a thin declarative layer over the same graph model. `input_node(...)` stores arguments for a later `add_node` call, `@calc_node(...)` marks functions or methods as calculated node definitions, `block(...)` embeds reusable subgraphs, and `computation_factory` / `ComputationFactory` materialize a class definition into a `Computation`. Their full class-binding and block-composition behavior is part of the class-based graph definition and composition abilities; for dependency modeling they should ultimately create ordinary nodes with the same `add_node` semantics described above.

## Selective recomputation engine

Loman’s selective recomputation engine is the stateful runtime on `Computation`: it records each node’s lifecycle state, invalidates only affected descendants after value or graph changes, and computes requested targets without recalculating unchanged `UPTODATE` or `PINNED` work.

### Component: Public computation state machine

**Import Path**: `from loman import Computation` (canonical public form for `src.loman.computeengine.Computation`). State and selected exception names are also publicly available with `from loman import States, LoopDetectedError, NonExistentNodeError, CannotInsertToPlaceholderNodeError`.

```python
class Computation:
    def __init__(self, *, default_executor=None, executor_map=None, metadata=None): ...
    def add_node(self, name, func=None, *, args=None, kwds=None, value=_MISSING_VALUE_SENTINEL,
                 converter=None, serialize=True, inspect=True, group=None, tags=None,
                 style=None, executor=None, metadata=None): ...
    def insert(self, name, value, force=False): ...
    def insert_many(self, name_value_pairs): ...
    def insert_from(self, other, nodes=None): ...
    def set_stale(self, name): ...
    def pin(self, name, value=None): ...
    def unpin(self, name): ...
    def _get_names_for_state(self, state): ...
    def _get_calc_node_names(self, name): ...
    def compute(self, name, raise_exceptions=False): ...
    def compute_all(self, raise_exceptions=False): ...
```

Nodes use these `States` values: `PLACEHOLDER`, `UNINITIALIZED`, `STALE`, `COMPUTABLE`, `UPTODATE`, `ERROR`, and `PINNED`. `add_node(...)` creates or replaces a node definition. A value supplied through `value=` immediately makes the node `UPTODATE` even when the value is `None`; a calculation node becomes `COMPUTABLE` only when all predecessors are `UPTODATE`. Missing dependencies are represented as `PLACEHOLDER` nodes.

`insert(name, value, force=False)` writes to an existing non-placeholder node, applies any converter, sets the node `UPTODATE`, marks descendants `STALE`, and then rechecks direct successors so ready ones become `COMPUTABLE`. Invalidation does not pass through `PINNED` nodes. If the target is already `UPTODATE`, `force=False`, and `src.loman.util.value_eq` reports the new value equal to the current value, insertion is a no-op; equal values in other states still overwrite. It raises `NonExistentNodeError`/`NonExistentNodeException` with `Node {node_key} does not exist` for a missing node, and `CannotInsertToPlaceholderNodeError`/`CannotInsertToPlaceholderNodeException` with `Cannot insert into placeholder node. Use add_node to create the node first` for placeholders.

`insert_many(name_value_pairs)` first validates that every named node exists; on any missing node it raises `NonExistentNodeError` with `Node {node_key} does not exist` and applies no updates. Unlike `insert`, bulk insertion does not reject placeholder targets. All supplied nodes are set `UPTODATE` before descendant invalidation is finalized, so inserting both an ancestor and its descendant leaves the explicitly inserted descendant `UPTODATE`. `insert_from(other, nodes=None)` copies values from another `Computation` using `insert_many`; when `nodes` is omitted it copies names present in both graphs.

`set_stale(name)` marks the node and all descendants `STALE`, then immediately rechecks the named node for `COMPUTABLE`. `pin(name, value=None)` sets the node to `PINNED`; it only performs an insertion first when `value is not None`, so `pin(name, None)` preserves the current value. `unpin(name)` delegates to `set_stale(name)`.

`_get_names_for_state(state)` returns a `set` of external node names currently in that state. `_get_calc_node_names(name)` returns the names needed to compute one target in dependency order after excluding already `UPTODATE` or `PINNED` ancestors. If computation is blocked, it raises a bare `Exception` with exactly `Cannot compute {target} because {n} uninitialized` or `Cannot compute {target} because {n} is placeholder`.

`compute(name, raise_exceptions=False)` accepts a single target, a `list`, or a generator of targets; for multiple targets it unions the required nodes and avoids duplicate scheduling. `compute_all(raise_exceptions=False)` repeatedly computes currently and newly `COMPUTABLE` nodes until no more can run, leaving `UPTODATE` nodes untouched. If a calculation raises and `raise_exceptions=False`, the node becomes `ERROR`, descendants become `STALE`, and `value(name)` is an `Error`-like object exposing `.exception` and `.traceback`. With `raise_exceptions=True`, the original exception type is re-raised after the node is marked `ERROR`. If a compute pass would schedule a node after it has already completed in that same pass, `LoopDetectedError`/`LoopDetectedException` is raised with `Calculating {node_key} for the second time`.

### Component: Graph edits and recomputation boundaries

```python
class Computation:
    def delete_node(self, name): ...
    def rename_node(self, old_name, new_name=None): ...
    def repoint(self, old_name, new_name): ...
    def link(self, target, source): ...
    def restrict(self, output_names, input_names=None): ...
    def copy(self): ...
```

`delete_node(name)` removes a leaf node; if the node still has consumers, it remains in the graph with state `PLACEHOLDER` and its existing stored value is otherwise left alone. Missing nodes raise `NonExistentNodeError` with `Node {node_key} does not exist`. Removing a calculated leaf can also remove now-unused placeholder predecessors.

`rename_node(old_name, new_name=None)` supports either one rename or a mapping of `{old: new}`. Passing a mapping together with `new_name` raises `ValueError` with `new_name must not be set if rename_node is passed a dictionary`. Single-node missing/existing conflicts raise `NonExistentNodeError` with `Node {old_name} does not exist` and `NodeAlreadyExistsError`/`NodeAlreadyExistsException` with `Node {new_name} already exists`. States, edges, tags, and node metadata move with renamed nodes.

`repoint(old_name, new_name)` rewires consumers of `old_name` to `new_name`, creates `new_name` as a `PLACEHOLDER` if needed, skips `old_name == new_name`, and marks changed consumers stale. `link(target, source)` makes `target` an identity calculation depending on `source`, with self-links treated as no-ops. `restrict(output_names, input_names=None)` mutates the graph to ancestors of the requested outputs; when `input_names` is supplied, those nodes are re-added as plain input nodes and then their previous state/value are restored. `copy()` returns a shallow independent computation graph/state/tag copy; stored values are shared objects, node metadata is not copied, and executor settings are reset to constructor defaults.

### Component: State-aware inspection, tree paths, and persistence

```python
class Computation:
    def nodes(self): ...
    def has_node(self, name): ...
    def state(self, name): ...
    def value(self, name): ...
    def to_df(self): ...
    def get_inputs(self, name): ...
    def get_outputs(self, name): ...
    def get_original_inputs(self, names=None): ...
    def get_final_outputs(self, names=None): ...
    def get_definition_args_kwds(self, name): ...
    def get_source(self, name): ...
    def get_tree_list_children(self, name): ...
    def tree_has_path(self, name): ...
    def get_tree_descendents(self, name=None, *, include_stem=True, graph_nodes_only=False): ...
    def tags(self, name): ...
    def set_tag(self, name, tag): ...
    def clear_tag(self, name, tag): ...
    def nodes_by_tag(self, tag): ...
    def styles(self, name): ...
    def metadata(self, name): ...
    def write_dill(self, file_): ...
    @staticmethod
    def read_dill(file_): ...
```

`nodes()` returns a `list` of external node names in the graph’s stored node order. `state(name)` and `value(name)` accept a scalar name or a `list`; list input returns a list in the same order. `to_df()` returns a pandas `DataFrame` indexed by external node names, with at least `state` and `value` columns and timing columns merged by index when timing exists. `get_inputs`, `get_outputs`, `get_original_inputs`, `get_final_outputs`, and `get_definition_args_kwds` expose the current graph definition; positional argument order is preserved in input/definition results. `get_source(name)` returns `NOT A CALCULATED NODE` for non-calculated nodes, otherwise `{file}:{lineno}\n\n{source}`.

`has_node(name)` is true only for concrete graph nodes. `tree_has_path(name)` is true for the root, concrete nodes, and intermediate hierarchical prefixes that have descendants. `get_tree_list_children(name)` returns the immediate child path segment labels under that path. `get_tree_descendents(...)` returns descendant paths as a `set`; by default it includes intermediate block paths as well as graph nodes, `graph_nodes_only=True` suppresses intermediate paths, and `include_stem=False` strips the queried prefix from returned names. `metadata(name)` returns a mutable dict for concrete nodes, the root, and valid intermediate tree paths; invalid paths raise `NonExistentNodeError` with `Node {node_key} does not exist.`

`tags`, `set_tag`, `clear_tag`, `nodes_by_tag`, and `styles` expose node annotations used by recomputation-adjacent features such as serialization and rendering. `write_dill(file_)` and `read_dill(file_)` accept either a path string or a binary file-like object. Deserialization returns the object only if it is a `Computation`; otherwise it raises a bare generic `Exception()`. Nodes added with `serialize=False` are restored as `UNINITIALIZED`; other downstream nodes may remain `UPTODATE` with serialized values.

Higher-level helpers `add_block`, `add_map_node`, `add_named_tuple_expansion`, `draw`, and `from_class` are defined on the same class and participate in the same state/invalidation rules, but their construction-specific contracts are documented with graph composition, mapping, visualization, and class-definition abilities.

### Component: Equality helper for avoiding redundant invalidation

**Import Path**: `from loman.util import value_eq` (canonical public form for `src.loman.util.value_eq`).

```python
def value_eq(a, b): ...
```

`value_eq` returns a single `bool` suitable for `Computation.insert` no-op decisions. It returns `True` for identical objects (`a is b`), uses symmetric pandas `Series`/`DataFrame.equals(...)` handling when either side is a pandas object, compares NumPy arrays as whole arrays with NaNs treated as equal when supported, falls back to ordinary equality for scalars/containers, and returns `False` if comparison itself fails.

Qualified symbol coverage for this ability: `src.loman.computeengine.Computation`, `src.loman.util.value_eq`, `src.loman.computeengine.Computation._get_calc_node_names`, `src.loman.computeengine.Computation._get_names_for_state`, `src.loman.computeengine.Computation.add_block`, `src.loman.computeengine.Computation.add_map_node`, `src.loman.computeengine.Computation.add_named_tuple_expansion`, `src.loman.computeengine.Computation.add_node`, `src.loman.computeengine.Computation.clear_tag`, `src.loman.computeengine.Computation.compute`, `src.loman.computeengine.Computation.compute_all`, `src.loman.computeengine.Computation.copy`, `src.loman.computeengine.Computation.delete_node`, `src.loman.computeengine.Computation.draw`, `src.loman.computeengine.Computation.from_class`, `src.loman.computeengine.Computation.get_definition_args_kwds`, `src.loman.computeengine.Computation.get_final_outputs`, `src.loman.computeengine.Computation.get_inputs`, `src.loman.computeengine.Computation.get_original_inputs`, `src.loman.computeengine.Computation.get_outputs`, `src.loman.computeengine.Computation.get_source`, `src.loman.computeengine.Computation.get_tree_descendents`, `src.loman.computeengine.Computation.get_tree_list_children`, `src.loman.computeengine.Computation.has_node`, `src.loman.computeengine.Computation.insert`, `src.loman.computeengine.Computation.insert_from`, `src.loman.computeengine.Computation.insert_many`, `src.loman.computeengine.Computation.link`, `src.loman.computeengine.Computation.metadata`, `src.loman.computeengine.Computation.nodes`, `src.loman.computeengine.Computation.nodes_by_tag`, `src.loman.computeengine.Computation.pin`, `src.loman.computeengine.Computation.read_dill`, `src.loman.computeengine.Computation.rename_node`, `src.loman.computeengine.Computation.repoint`, `src.loman.computeengine.Computation.restrict`, `src.loman.computeengine.Computation.set_stale`, `src.loman.computeengine.Computation.set_tag`, `src.loman.computeengine.Computation.state`, `src.loman.computeengine.Computation.styles`, `src.loman.computeengine.Computation.tags`, `src.loman.computeengine.Computation.to_df`, `src.loman.computeengine.Computation.tree_has_path`, `src.loman.computeengine.Computation.unpin`, `src.loman.computeengine.Computation.value`, `src.loman.computeengine.Computation.write_dill`.

## Parallel execution and error capture

Loman executes computable DAG nodes through executor objects, allowing independent branches to run concurrently while preserving dependency ordering. Execution records per-node success timing, captures calculation failures as inspectable node values, and can optionally re-raise exceptions after recording the failing node state.

### Component: Public execution entry points on `Computation`

**Import Path**: `from loman import Computation`

#### Class: `Computation`

```python
class Computation:
    def __init__(self, *, default_executor=None, executor_map=None, metadata=None): ...
```

**Parameters relevant to execution:**
- `default_executor`: executor used for calculation nodes that do not name a specific executor. If omitted, the computation uses a `ThreadPoolExecutor(1)`.
- `executor_map`: optional mapping from per-node executor names to executor objects. If omitted, it is an empty mapping.
- `metadata`: accepted by the constructor but not part of executor behavior.

#### Method: `Computation.add_node(..., executor=None)`

```python
def add_node(
    self,
    name,
    func=None,
    *,
    args=None,
    kwds=None,
    value=_MISSING_VALUE_SENTINEL,
    converter=None,
    serialize=True,
    inspect=True,
    group=None,
    tags=None,
    style=None,
    executor=None,
    metadata=None,
): ...
```

The `executor` argument assigns a calculation node to a named executor. During computation:
- nodes with `executor is None` run on `self.default_executor`;
- nodes with a non-`None` executor name use `self.executor_map[executor]`;
- if the executor name is absent from `executor_map`, computation raises `KeyError` from that lookup rather than falling back to the default executor.

Executor assignment is preserved as part of the node definition, including when nodes are copied into a larger graph through block composition.

#### Methods: `Computation.compute` and `Computation.compute_all`

```python
def compute(self, name, raise_exceptions=False): ...
def compute_all(self, raise_exceptions=False): ...
```

- `compute(name, ...)` calculates one target node and the required not-yet-up-to-date ancestors. For multiple targets, the current public behavior supports `name` as a `list` or generator of names; other objects are treated as a single node name.
- `compute_all(...)` attempts every currently computable node in the graph and does not recalculate nodes already `States.UPTODATE` or `States.PINNED`.
- Independent computable nodes may run concurrently when their selected executor has capacity. As successful nodes finish, newly unblocked successors can become computable and run in the same compute pass.

**Failure behavior:**
- With `raise_exceptions=False`, a node function or converter failure sets that node to `States.ERROR` with an `Error` value. Descendants of that node are set/remain `States.STALE`, while independent branches that do not depend on the failed node may still complete and become `States.UPTODATE`.
- With `raise_exceptions=True`, the original exception type is re-raised to the caller. Before it escapes, the failing node is still recorded as `States.ERROR` with an `Error` value and its descendants are marked stale.

### Component: Captured errors and error reporting

**Import Path**: `from loman.computeengine import Error`

`Error` is not re-exported from the top-level `loman` package; callers that need the class directly should import it from `loman.computeengine`. It is also the value schema exposed by `Computation.value(name)` / `comp.v.<name>` for failed nodes.

```python
@dataclass
class Error:
    exception: Exception
    traceback: object
```

**Fields:**
- `exception`: the original exception object raised by the node calculation or value conversion.
- `traceback`: a formatted traceback string captured at the failure point, suitable for printing or substring inspection.

Map-node failures use the same capture path: the outer mapped result node enters `States.ERROR`, and `comp.value(result_node).exception` is a `MapError` carrying partial results.

#### Method: `Computation.print_errors`

```python
def print_errors(self): ...
```

Prints all nodes currently in `States.ERROR` in `self.nodes()` order. For each error node with ordinary string name `name`, stdout has this structure:

```text
{name}
{'=' repeated len(name)}

{stored traceback string}

```

That is: the node name on its own line, an underline made of `=`, a blank line, the `Error.traceback` string exactly as stored, then a trailing blank line.

### Component: Timing data for successful executions

**Import Paths**:
- `from loman.computeengine import TimingData`
- `from loman import Computation`

`TimingData` is not re-exported from top-level `loman`; it is returned by timing accessors when timing exists.

```python
@dataclass
class TimingData:
    start: datetime
    end: datetime
    duration: float
```

`start` and `end` are timezone-aware `datetime` values recorded around a calculated node call. `duration` is `(end - start).total_seconds()`.

#### Method: `Computation.get_timing`

```python
def get_timing(self, name): ...
```

**Returns:**
- For a successfully executed calculated node, the node’s latest `TimingData`. A later successful recomputation replaces the previous timing.
- For a node that has never had successful calculation timing recorded, `None`. This includes ordinary input/value nodes populated by `value=` or `insert()`, and freshly failed calculation nodes.
- For a list of names, a list of per-node timing results; for a generator, a generator of per-node timing results, following the same accessor behavior used elsewhere in `Computation`.

A failed execution does not create or replace timing data for that failure. If a node previously succeeded and later fails without its timing being cleared by graph edits, `get_timing(name)` may still expose the last successful timing; consumers should treat timing as success metadata, not failure metadata.

**Related public surfaces:**
- `comp.tim` is an attribute-style view over `get_timing(...)`.
- `Computation.to_df()` always includes at least state and value data, and merges timing fields (`start`, `end`, `duration`) for nodes that currently have timing metadata.

## Runtime value injection and overrides

Loman supports mutating a live `Computation` by injecting values, copying values between computations, freezing selected nodes, invalidating branches, and replacing placeholder dependencies or dependency wiring without rebuilding the whole graph.

### Component: Public imports for override workflows

**Import Path:** `from loman import Computation, States, CannotInsertToPlaceholderNodeError, NonExistentNodeError`

`Computation` owns the runtime mutation methods documented below. `States` provides the relevant node states: `States.PLACEHOLDER`, `States.UNINITIALIZED`, `States.STALE`, `States.COMPUTABLE`, `States.UPTODATE`, `States.ERROR`, and `States.PINNED`. The primary public exception names are `CannotInsertToPlaceholderNodeError` and `NonExistentNodeError`; compatibility aliases with `...Exception` suffixes are available from `loman.exception`.

### Component: Single-node value injection

#### Method: `Computation.insert`

**Import Path:** `from loman import Computation`

```python
def insert(self, name: Name, value, force=False): ...
```

**Behavior:**
- Stores `value` in an existing non-placeholder node and sets that node to `States.UPTODATE`.
- If the node has a converter, the converter is applied before storage. A converter exception marks the node `States.ERROR`, stores an error payload, and re-raises the original converter exception.
- Downstream nodes are invalidated after a successful insert: direct successors are checked to see whether they can become `States.COMPUTABLE`; other affected descendants become `States.STALE`. This automatic descendant invalidation stops at pinned descendants.
- When `force=False`, reinserting a value equal to the current value into an already-`States.UPTODATE` node is a no-op. Equality follows Loman’s value comparison semantics, including pandas `.equals(...)` behavior for pandas objects. `force=True` bypasses this no-op rule and invalidates descendants even if the value is equal.

**Raises:**
- `NonExistentNodeError` with exact message `"Node {node_key} does not exist"` if `name` is not present in the graph, where `{node_key}` is the normalized node name string.
- `CannotInsertToPlaceholderNodeError` with exact message `"Cannot insert into placeholder node. Use add_node to create the node first"` if the target is `States.PLACEHOLDER`.
- Any converter exception, after the target node has been moved to `States.ERROR`.

### Component: Bulk injection and copying values

#### Method: `Computation.insert_many`

**Import Path:** `from loman import Computation`

```python
def insert_many(self, name_value_pairs: Iterable[tuple[Name, object]]): ...
```

**Behavior:**
- Converts all names to node keys and validates only that every named node exists before applying any value. If a name is missing, it raises `NonExistentNodeError` with exact message `"Node {node_key} does not exist"`, and no pair is inserted.
- Unlike `insert(...)`, bulk insertion does not separately reject `States.PLACEHOLDER` targets; an existing placeholder name may be assigned a value and made `States.UPTODATE`.
- Each inserted node is set to `States.UPTODATE`. Per-node converters run just as they do for `insert(...)`; if a converter fails, the failing node is marked `States.ERROR`, the original exception is re-raised, and earlier successful pairs are not rolled back.
- There is no equality/no-op or `force` mode for bulk insertion: supplied values are applied.
- Inserted nodes remain `States.UPTODATE` even when one inserted node is a descendant of another inserted node. Descendants not included in the inserted set are marked `States.STALE`, and direct successors not included in the inserted set are checked for `States.COMPUTABLE`.

#### Method: `Computation.insert_from`

**Import Path:** `from loman import Computation`

```python
def insert_from(self, other, nodes: Iterable[Name] | None = None): ...
```

**Behavior:**
- Copies values from another `Computation` by reading `other.value(name)` for each selected name and applying `insert_many(...)` to the current computation.
- With `nodes=None`, the selected names are the intersection of node keys present in both computations.
- With an explicit `nodes` iterable, names are used exactly as supplied: they are not filtered to the intersection. Missing names therefore surface through `other.value(...)` or through this computation’s `insert_many(...)` validation.
- Source node state is not filtered; the method copies whatever `other.value(name)` returns for the selected names.

### Component: Manual invalidation and pinning

#### Method: `Computation.set_stale`

**Import Path:** `from loman import Computation`

```python
def set_stale(self, name: Name): ...
```

Marks the named node and all descendants `States.STALE`, then immediately checks the named node itself: if it is a calculated node whose inputs are already `States.UPTODATE`, it becomes `States.COMPUTABLE`. Descendants remain stale until recomputed. This is a manual invalidation operation; it does not preserve `States.PINNED` within the affected descendant range. If `name` is not in the graph, the underlying graph lookup error is propagated (`networkx.exception.NetworkXError` for the missing-node lookup).

#### Method: `Computation.pin`

**Import Path:** `from loman import Computation`

```python
def pin(self, name: Name, value=None): ...
```

Sets an existing node’s state to `States.PINNED`. If `value is not None`, `pin(...)` first calls `insert(name, value)`, so normal insertion validation, converter behavior, and descendant invalidation apply before the node is pinned. `None` is the sentinel for “do not replace the current value”: both `pin(name)` and `pin(name, None)` pin the existing node without storing a literal `None`. Missing names are not created; a missing target propagates the underlying `KeyError` from the graph state update.

Pinned nodes are skipped by normal computation and by automatic descendant invalidation from successful single-node insertions or computations upstream. Their existing value is used by downstream computations until the pin is removed or the node is explicitly changed.

#### Method: `Computation.unpin`

**Import Path:** `from loman import Computation`

```python
def unpin(self, name): ...
```

Removes a pin by applying `set_stale(name)`. A formerly pinned calculated node becomes `States.COMPUTABLE` when its inputs are ready, and its descendants become `States.STALE`. Missing names propagate the same underlying missing-node behavior as `set_stale(...)`.

### Component: Placeholder replacement and runtime rewiring

#### Method: `Computation.add_node`

**Import Path:** `from loman import Computation`

`add_node(...)` is the supported way to turn a placeholder dependency into a real node. When a calculation refers to a missing dependency, that dependency exists as `States.PLACEHOLDER`; `insert(...)` rejects it until `add_node("name")` or `add_node("name", value=...)` redefines it. Redefining a placeholder preserves its downstream consumers while replacing placeholder state with the new node definition.

Override-related behavior:
- `add_node(name, value=...)` immediately stores the value and sets the node to `States.UPTODATE`; `None` counts as an explicit value for `add_node` because this method uses a separate missing-value sentinel.
- Re-adding an existing node replaces its previous definition and predecessor wiring. A calculated node can therefore be overridden by re-adding the same name as a value/input node.
- Converters supplied to `add_node(..., converter=..., value=...)` are applied to the initial value, with the same `States.ERROR` plus re-raise behavior as insertion.

#### Method: `Computation.repoint`

**Import Path:** `from loman import Computation`

```python
def repoint(self, old_name: Name, new_name: Name): ...
```

Redirects consumers of `old_name` so they depend on `new_name` instead. If `old_name == new_name`, the method returns without changes. If there is at least one consumer to redirect and `new_name` does not already exist, `new_name` is created as a `States.PLACEHOLDER` node. A consumer whose own node name is `new_name` is not rewired to avoid the direct self-dependency case; other cycle checks are not performed here. Every affected consumer is marked stale through the normal staleness mechanism. If `old_name` is absent and not equal to `new_name`, the underlying graph lookup raises `networkx.exception.NetworkXError` rather than creating nodes silently.

## Graph editing and composition

Loman supports mutating an existing `Computation` DAG and composing larger graphs from reusable sub-computations. The public surface is primarily methods on `Computation`, with `block`/`Block` providing class-style block embedding; all node names are normalized through the same `NodeKey` path system used elsewhere in the package.

### Component: Public entry points

**Import Paths:**
- `from loman import Computation` — owner of the editing and composition methods below.
- `from loman import block` — lowercase public alias for declaring embedded blocks in class-style definitions.
- `from loman.computeengine import Block` — public class import used for direct block declarations.
- `from loman import NodeKey` — public path type; editing methods that accept names also accept compatible `NodeKey` instances.
- Relevant exceptions are available from `loman.exception`, including `NonExistentNodeError`, `NodeAlreadyExistsError`, and backward-compatible aliases `NonExistentNodeException` and `NodeAlreadyExistsException`.

### Component: In-place graph edits on `Computation`

#### `Computation.delete_node`

```python
def delete_node(self, name): ...
```

Removes a node, or converts it to a placeholder when other nodes still depend on it.

**Raises:** `NonExistentNodeError` / `NonExistentNodeException` with message `Node {node_key} does not exist` when the normalized node key is absent.

**Behavior:**
- Metadata for the deleted key is removed before the graph mutation.
- If the node has no successors, it is removed from the DAG and from state bookkeeping.
- After removing a leaf, predecessor nodes that are in `States.PLACEHOLDER` and are no longer needed are recursively cleaned up.
- If the node still has successors, it remains in the DAG but its state becomes `States.PLACEHOLDER`; dependent nodes and their stored values are not automatically removed.

#### `Computation.rename_node`

```python
def rename_node(self, old_name: Name | Mapping[Name, Name], new_name: Name | None = None): ...
```

Renames one node, or bulk-renames nodes using a mapping `{old_name: new_name}`.

**Single-node form:**
- `old_name` must exist; otherwise raises `NonExistentNodeError` / `NonExistentNodeException` with message `Node {old_name} does not exist`.
- `new_name` must not already exist; otherwise raises `NodeAlreadyExistsError` / `NodeAlreadyExistsException` with message `Node {new_name} already exists`.
- Edges, node attributes, current state, and stored value move with the node.

**Mapping form:**
- Passing a mapping and also setting `new_name` raises `ValueError` with exact message `new_name must not be set if rename_node is passed a dictionary`.
- The mapping form performs a bulk relabel after normalizing all keys and values. It should not be documented as performing the same explicit per-entry missing-node or collision checks as the single-node form.

**Metadata:** If metadata exists for an old key, it is moved to the new key. If the old key has no metadata but the new key has existing metadata, that stale metadata is cleared.

#### `Computation.repoint`

```python
def repoint(self, old_name: Name, new_name: Name): ...
```

Redirects consumers of `old_name` so they instead depend on `new_name`.

**Behavior:**
- If `old_name` and `new_name` normalize to the same key, this is a no-op.
- `old_name` is expected to exist; absence is not converted into a Loman-specific friendly error.
- If at least one consumer is rewired and `new_name` does not exist, `new_name` is created as a `States.PLACEHOLDER` node.
- Existing edge parameter data is preserved when moving an edge.
- Rewired consumer nodes are marked stale through the normal staleness mechanism so later computation uses the new dependency.
- If `new_name` is itself one of the consumers, that direct edge is skipped; no general cycle-detection guarantee is provided by this method.

#### `Computation.link`

```python
def link(self, target: Name, source: Name): ...
```

Redefines `target` as an identity/alias calculation node whose value comes from `source`.

**Behavior:**
- `target` and `source` may be strings or `NodeKey` values and are normalized before comparison.
- If they normalize to the same key, this is a no-op, including for hierarchical path names.
- Otherwise, `target` is replaced using normal `add_node` replacement semantics: old predecessor edges are removed and `target` becomes a calculated node depending on `source`.
- If `source` is missing, normal dependency creation rules create it as a placeholder.
- Style propagation is observable: a truthy existing style on `target` is kept; otherwise the style from `source` is reused if present; if neither has a style, no style is applied.

### Component: Restricting a graph to selected outputs

#### `Computation.restrict`

```python
def restrict(self, output_names: Name | Names, input_names: Name | Names | None = None): ...
```

Mutates the computation so only ancestors needed for `output_names` remain.

**Behavior:**
- `output_names` may be a single name or an iterable of names.
- `input_names`, when supplied, is intended as an iterable of boundary node names; for a single string node name, pass a one-element list such as `['input_name']` to avoid ambiguity.
- Each boundary input is first read as current `NodeData`, redefined as a plain input node with `add_node(name)`, then restored to its previous state and literal value payload. This means the boundary loses its previous function/dependency definition while keeping its current runtime state/value.
- After boundary conversion, all nodes not in the ancestor closure of `output_names` are removed from the DAG. For example, restricting a four-node graph `a -> {b,c} -> d` to `"c"` leaves `{"a", "c"}`, restricting to `["b", "c"]` leaves `{"a", "b", "c"}`, and restricting to `"d"` with boundaries `["b", "c"]` leaves `{"b", "c", "d"}`.

### Component: Subgraph composition with `add_block`

#### `Computation.add_block`

```python
def add_block(
    self,
    base_path: Name,
    block: "Computation",
    *,
    keep_values: bool | None = True,
    links: dict | None = None,
    metadata: dict | None = None,
): ...
```

Embeds every node from another `Computation` under `base_path`, producing hierarchical names such as `foo/a` and `foo/d`.

**Parameters:**
- `base_path`: prefix path for embedded nodes.
- `block`: source `Computation` whose node definitions are copied.
- `keep_values`: when true, copy stored runtime payloads from the source block where available.
- `links`: optional mapping from internal block node names to external source nodes.
- `metadata`: optional metadata assigned at the block root path.

**Behavior:**
- Each embedded node is recreated under the prefixed path with the source node’s function, reconstructed positional/keyword dependency definition, converter, executor, tags, style, and group.
- Dependency names inside the embedded block are prefixed under `base_path`; constant argument wrappers remain literal constants rather than becoming node paths.
- Nodes are added with `inspect=False` and without adding a new serialize tag; copied tags from the source node are still applied as tags.
- With `keep_values=True`, a source node that currently has a stored value attribute has both that literal value and its current state copied to the embedded node. Valueless nodes are added from their definition only. With `keep_values=False`, embedded nodes start from normal add-node state calculation and are not populated from source values.
- `links` are applied after the block nodes are created. Each `{target: source}` pair redefines `base_path/target` as an identity link to the external `source`, using the `link` behavior above.
- If `metadata` is provided, it replaces metadata at `base_path`. If `metadata` is omitted (`None`), any existing metadata at that root path is cleared rather than merged or preserved.
- Per-node metadata from the source block is not part of the copied-node contract unless explicitly supplied through the outer computation’s own metadata APIs.

### Component: Declarative block wrapper

#### `Block` and `block`

```python
class Block:
    def __init__(self, block, *args, **kwds): ...
    def add_to_comp(self, comp: "Computation", name: str, obj: object, ignore_self: bool): ...
```

`Block` stores a reusable computation block declaration. `block` is the lowercase public alias exported from `loman` for class-style definitions such as `foo = block(InnerComputation, links={...})`.

**Behavior:**
- The `block` constructor argument may be an existing `Computation` or a zero-argument callable factory returning a `Computation`.
- Extra `*args` and `**kwds` are forwarded to `comp.add_block(...)`; common keyword arguments include `links`, `keep_values`, and `metadata`.
- `add_to_comp(...)` embeds the stored computation under `name`. The `obj` and `ignore_self` parameters are accepted for compatibility with the class-definition population protocol and do not change block embedding behavior.
- If the stored object is neither a `Computation` nor callable, `add_to_comp(...)` raises `TypeError` with message `Block {self.block} must be callable or Computation`.

These editing and composition APIs rely on two shared invariants from graph construction: redefining a node through `add_node` replaces its previous dependency definition, and all names are normalized through `NodeKey` path semantics before graph operations are applied.

## Class-based graph definitions

Loman can define a computation graph from a Python class: declarative class attributes become input or block nodes, decorated methods become calculation nodes, and materialization APIs produce `Computation` objects with method-binding rules for `self`.

### Component: Public declarative class members

**Import Path:** `from loman import input_node, calc_node, block, Computation, ComputationFactory`
**Additional Block Import Path:** `from loman.computeengine import Block`

#### Function/Alias: `input_node`

```python
def input_node(*args, **kwds)
```

`input_node` is the public alias for Loman’s declarative input-node object. Use it as a class attribute inside a class-style definition; the attribute name becomes the graph node name. When the class is materialized, the stored keyword options are passed to `Computation.add_node(attribute_name, **kwds)`, so options such as `value=...`, `serialize=...`, `tags=...`, `style=...`, `converter=...`, and `metadata=...` follow normal `add_node` behavior. Positional arguments are accepted by the constructor but are not part of the materialized `add_node` call contract.

#### Function: `src.loman.computeengine.calc_node`

**Import Path:** `from loman import calc_node` (primary public form; also available from `loman.computeengine`)

```python
def calc_node(f=None, **kwds)
```

Decorator that marks a function or class method as a calculation node for later class materialization. Both forms are supported:

```python
@calc_node
def b(a): ...

@calc_node(kwds={"x": "a"}, style="dot", ignore_self=True)
def c(self, x): ...
```

Parameters and behavior:
- `f`: the decorated callable when used as `@calc_node` without parentheses; omitted when used as `@calc_node(...)`.
- `**kwds`: options forwarded to `Computation.add_node(node_name, callable, **kwds)` when the class is materialized, except for the class-definition-only option `ignore_self`.
- The decorated method/function name becomes the graph node name.
- The decorator returns the original callable object after marking it for class materialization; it does not immediately add a node to any computation.
- Zero-argument calculation functions are valid and become ordinary calculation nodes.

Only declarative members are materialized: `input_node(...)`, `block(...)`/`Block(...)`, and functions marked with `@calc_node`. Ordinary helper methods are not graph nodes, but remain callable from bound calculation methods when `self` is ignored.

### Component: `self` handling for class methods

For `ComputationFactory`, `computation_factory`, and `Computation.from_class`, `ignore_self=True` is the default. The effective rule for each `@calc_node` is:

```text
effective_ignore_self = class_or_factory_ignore_self OR node_ignore_self
```

If effective ignore-self is enabled and the first signature parameter name is literally `"self"`, the callable is bound to the definition object before being added to the graph. This lets the method call other instance helper methods and prevents `self` from becoming a graph dependency. Special handling applies only to a first parameter named exactly `self`; other first-parameter names are normal dependencies.

If effective ignore-self is disabled, `self` is treated like any other dependency name. A graph with methods such as `def d(self, b, c)` will not compute `d` until a node named `"self"` is defined and up to date. There is no per-node option to force `self` back into dependencies when the class/factory-level default is already `True`. This ignore-self behavior is specific to class materialization; ordinary `Computation.add_node(...)` does not ignore a `self` parameter.

### Component: Reusable block declarations in classes

#### Class: `src.loman.computeengine.Block`

**Import Path:** `from loman.computeengine import Block`
**Alias Import Path:** `from loman import block`

```python
class Block(Node):
    def __init__(self, block, *args, **kwds)
    def add_to_comp(self, comp: Computation, name: str, obj: object, ignore_self: bool)
```

`Block` is the declarative front-end to `Computation.add_block(...)` for class-style definitions. The lowercase `block` export is the same class and is the usual class-attribute form:

```python
foo = block(InnerFactory, links={"a": "input_foo"})
```

Constructor parameters:
- `block`: either a `Computation` instance or a zero-argument callable that returns a `Computation` instance, such as a `ComputationFactory`-decorated class.
- `*args`, `**kwds`: forwarded to `Computation.add_block(...)` when the block is added; this includes options such as `keep_values`, `links`, and `metadata`.

Materialization behavior:
- The class attribute name becomes the block base path, so `foo = block(...)` creates nodes under paths such as `"foo/a"`.
- If `block` is callable, it is invoked with no arguments and the returned computation is embedded.
- If `block` is already a `Computation`, it is embedded directly.
- Invalid payloads raise `TypeError` with the message template `Block {self.block} must be callable or Computation`.
- All dependency-linking, path prefixing, value-preservation, metadata, and `links={...}` behavior is the same as `Computation.add_block(...)`.

### Component: Materializing a class definition

#### Function: `src.loman.computeengine.computation_factory`

**Import Path:** `from loman import ComputationFactory` (primary public alias)
**Additional Import Paths:** `from loman import computation_factory`; `from loman.computeengine import computation_factory`

```python
def computation_factory(maybe_cls=None, *, ignore_self=True)
```

`ComputationFactory` / `computation_factory` converts a definition class into a callable factory. Supported decorator forms are:

```python
@ComputationFactory
class MyComp: ...

@ComputationFactory()
class MyComp: ...

@ComputationFactory(ignore_self=False)
class MyComp: ...
```

Calling the resulting factory creates a fresh `Computation` each time. Factory-call `*args` and `**kwargs` are passed to the `Computation(...)` constructor, not to the definition class constructor. The definition class itself is instantiated with no arguments for each created computation, and only declarative class members are added to the graph.

The nested names `src.loman.computeengine.computation_factory.wrap` and `src.loman.computeengine.calc_node.wrap` refer only to decorator-internal helper behavior in this API; they are not separate importable public interfaces. The relevant public contract is dual-use decorator support for `@calc_node`, `@calc_node(...)`, `@ComputationFactory`, and `@ComputationFactory(...)`.

#### Class method: `Computation.from_class`

**Import Path:** `from loman import Computation`

```python
@classmethod
def Computation.from_class(cls, definition_class, ignore_self=True)
```

Immediately builds and returns one populated `Computation` instance from `definition_class`. It supports direct-call and decorator forms:

```python
comp = Computation.from_class(MyDefinition, ignore_self=True)

@Computation.from_class
class MyDefinition: ...
# MyDefinition is now the populated Computation instance, not a factory.
```

Unlike `ComputationFactory`, `from_class` does not return a reusable factory; it creates the computation at decoration/call time. Node names, block paths, member selection, `@calc_node` options, `input_node(...)` forwarding, and `ignore_self` behavior match the class materialization rules above.

### Component: Class-member materialization rules

When a definition class is materialized, Loman scans class members for declarative node objects and `@calc_node`-marked callables. The member name is always the node or block name. Non-declarative methods and attributes are ignored as graph nodes. This behavior enables helper methods to exist on the definition object without appearing in `comp.nodes()`, while still allowing bound calculation methods to call them when `self` is ignored.

Required symbol notes: `src.loman.computeengine.Block`, `src.loman.computeengine.calc_node`, and `src.loman.computeengine.computation_factory` are the source-qualified names for the public interfaces above; `src.loman.computeengine.calc_node.wrap` and `src.loman.computeengine.computation_factory.wrap` are internal decorator helper roles rather than standalone public APIs.

## Hierarchical node naming

Loman represents node identities as immutable hierarchical paths. The public `NodeKey` API normalizes slash-delimited names, supports tree-relative path operations, and provides wildcard helpers used by computation tree traversal and visualization transforms.

### Component: NodeKey path objects

#### Class: `src.loman.nodekey.NodeKey`

**Import Path**: canonical `from loman.nodekey import NodeKey`; also supported: `from loman.computeengine import NodeKey` and `from loman import NodeKey`.

**Signature:**
```python
@dataclass(frozen=True, repr=False)
class NodeKey:
    parts: tuple
```

`src.loman.nodekey.NodeKey` is hashable and is used directly as a graph node identifier. Equality is based on the exact `parts` tuple and comparison with `None` is false. `str(nodekey)` joins path parts with `/`; string parts containing `/` are JSON-quoted so they can be parsed back. `repr(nodekey)` is exactly `NodeKey(<repr(str(nodekey))>)`, for example `NodeKey('foo/bar')`. `NodeKey.root()` returns the same cached empty-key instance on every call; `str(NodeKey.root()) == ''`.

**Core members:**
```python
@property
def name(self) -> Name: ...

@property
def label(self) -> str: ...

def join(self, *others: Name) -> "NodeKey": ...
def join_parts(self, *parts) -> "NodeKey": ...
@staticmethod
def common_parent(nodekey1: Name, nodekey2: Name) -> "NodeKey": ...
def ancestors(self) -> list["NodeKey"]: ...
```

- `src.loman.nodekey.NodeKey.name` returns `""` for root, the raw single part for one-part keys, a slash-delimited/quoted string for multi-part keys whose parts are all strings, and the `NodeKey` object itself for mixed-type multi-part keys.
- `src.loman.nodekey.NodeKey.label` returns `""` for root, otherwise `str(self.parts[-1])`; visualization labels depend on this last-segment behavior.
- `src.loman.nodekey.NodeKey.join` appends one or more names after normalizing each non-`None` argument with `to_nodekey`; `None` entries are skipped. A joined string such as `"B/C"` contributes both path parts.
- `src.loman.nodekey.NodeKey.join_parts` appends raw parts without slash parsing; with no parts it returns `self` unchanged.
- `src.loman.nodekey.NodeKey.common_parent` normalizes both inputs and returns the longest shared prefix. Absolute-looking inputs do not preserve a leading slash: the common parent of `"/A"` and `"/B"` is the root key, whose string form is `""`.
- `src.loman.nodekey.NodeKey.ancestors` returns `[self, parent, ..., NodeKey.root()]` in descending order from the current key to root.

Additional path operations used across tree and rendering code: `is_root` is `len(parts) == 0`; `parent` returns `NodeKey(parts[:-1])` and raises `PathNotFoundError()` on root; `prepend(nk)` prefixes another `NodeKey`; `drop_root(None)` returns `self`, `drop_root(root)` returns the suffix when `self` is a strict descendant of `root`, and returns `None` otherwise.

### Component: name normalization and joining helpers

#### Function: `src.loman.nodekey.to_nodekey`

**Import Path**: canonical `from loman.nodekey import to_nodekey`; also supported: `from loman import to_nodekey`.

**Signature:**
```python
def to_nodekey(name: Name) -> NodeKey: ...
```

Converts external names into `NodeKey` objects. Existing `NodeKey` instances are returned unchanged, preserving object identity. Strings are parsed as slash-delimited paths; leading slashes are ignored, `""` and `"/"` both produce `NodeKey.root()`-equivalent empty keys, and trailing single slashes do not add a final empty part. Quoted string segments use JSON string parsing, including escape handling, so a segment containing `/` can round-trip through `str()` and `to_nodekey()`. Any non-string, non-`NodeKey` object becomes a one-part key containing the original object unchanged: `NodeKey((obj,))`.

#### Function: `src.loman.nodekey.nodekey_join`

**Import Path**: `from loman.nodekey import nodekey_join`.

**Signature:**
```python
def nodekey_join(*names: Name) -> NodeKey: ...
```

Returns `NodeKey.root().join(*names)`. Consequently it skips `None` entries, accepts strings, `NodeKey` instances, and object parts through `join`, and treats absolute-looking strings such as `"/A"` the same as relative `"A"` for normalized path identity.

### Component: wildcard pattern helpers

#### Function: `src.loman.nodekey.is_pattern`

**Import Path**: `from loman.nodekey import is_pattern`.

**Signature:**
```python
def is_pattern(nodekey: NodeKey) -> bool: ...
```

Returns `True` if any path part contains the `"*"` character. This includes exact wildcard parts `"*"` and `"**"` and also string parts such as `"abc*"`. It is intended for `NodeKey` values with string pattern parts; non-string parts that do not support containment may raise `TypeError`.

#### Function: `src.loman.nodekey.match_pattern`

**Import Path**: `from loman.nodekey import match_pattern`.

**Signature:**
```python
def match_pattern(pattern: NodeKey, target: NodeKey) -> bool: ...
```

Matches a `NodeKey` pattern against a target `NodeKey`. The pattern part `"*"` matches exactly one target part, and `"**"` matches zero or more target parts. Other parts must compare equal exactly. For example, `NodeKey(("a", "*", "c"))` matches `NodeKey(("a", "b", "c"))`; `NodeKey(("a", "**", "d"))` matches both `NodeKey(("a", "b", "c", "d"))` and `NodeKey(("a", "d"))`; `NodeKey(("a", "*"))` does not match `NodeKey(("a", "b", "c"))`.

`NodeKey.name`, `NodeKey.label`, `NodeKey.ancestors`, `NodeKey.common_parent`, and `drop_root` are the cross-module invariants that keep `Computation` tree APIs and visualization roots/collapse rules consistent with the same hierarchical naming model.

## Graph introspection and data access

Loman exposes graph structure, node state/value data, annotations, timing, and source lookup primarily through `Computation` methods, with matching attribute-style views for interactive traversal of hierarchical node names.

### Component: Public imports and returned data objects

**Import Path**: `from loman import Computation`

```python
class Computation:
    def __init__(self, *, default_executor=None, executor_map=None, metadata=None): ...
```

`Computation` is the owner of all introspection APIs described below. Name-taking methods accept the same `Name` forms used by the rest of Loman: strings, hierarchical slash paths, `NodeKey` instances, and non-string objects where supported by `to_nodekey`.

**Import Path**: `from loman.computeengine import NodeData`

```python
@dataclass
class NodeData:
    state: States
    value: object
```

`NodeData` is the payload returned by `Computation.__getitem__`. It must behave like a normal dataclass, including equality by field values, so `comp["a"] == NodeData(States.UPTODATE, 1)` works.

### Component: Single-node and multi-node data access

```python
class Computation:
    def nodes(self) -> list[Name]: ...
    def state(self, name: Name | Names): ...
    def value(self, name: Name | Names): ...
    def __getitem__(self, name: Name | Names): ...
    def compute_and_get_value(self, name: Name): ...
```

- `nodes()` returns current graph node names converted to their public `.name` form. Its ordering follows the computation graph’s current node iteration order; callers should not rely on sorted order.
- `state(name)` returns the node’s `States` member.
- `value(name)` returns the node’s stored value. Accessing a node that currently has no stored value follows normal mapping behavior for the underlying node data and may raise `KeyError`.
- `__getitem__(name)` returns `NodeData(state, value)` for one node.
- `state`, `value`, `__getitem__`, `get_inputs`, `get_outputs`, `tags`, `styles`, and `get_timing` share Loman’s `apply1` convention: a scalar name returns one result; a `list` returns a list of per-name results in the same order; a Python generator object returns a generator of per-name results.
- `compute_and_get_value(name)` returns the existing value if the node is already `States.UPTODATE`; otherwise it calls `compute(name, raise_exceptions=True)` and returns the value if the target becomes up to date. Exceptions raised by calculations propagate. If computation finishes without making the target up to date, it raises `ComputationError(f"Unable to compute node {name}")`, where `name` is the normalized node key string.

### Component: Structural graph queries

```python
class Computation:
    def has_node(self, name: Name) -> bool: ...
    def get_inputs(self, name: Name | Names): ...
    def get_outputs(self, name: Name | Names): ...
    def get_ancestors(self, names: Name | Names, include_self=True) -> Names: ...
    def get_descendents(self, names: Name | Names, include_self: bool = True) -> Names: ...
    def get_original_inputs(self, names: Name | Names | None = None) -> Names: ...
    def get_final_outputs(self, names: Name | Names | None = None) -> Names: ...
    def get_definition_args_kwds(self, name: Name) -> tuple[list, dict]: ...
```

- `has_node(name)` is true only for concrete graph nodes, not merely for hierarchical prefixes.
- `get_inputs(name)` returns the immediate upstream dependency names for one node. For nodes created with positional `args`, positional dependency order is preserved exactly; keyword dependencies follow graph predecessor iteration. A list input returns a list of these per-node lists.
- `get_outputs(name)` returns immediate downstream dependent names; a list input returns a list of per-node output lists.
- `get_ancestors(names, include_self=True)` and `get_descendents(names, include_self=True)` return the transitive upstream/downstream closure for one or more starting nodes. These are merged closures, not per-input lists, and their ordering should not be treated as stable.
- `get_original_inputs(names=None)` returns non-calculated input nodes (`func is None`) among the whole graph or among the ancestors of the supplied targets. If an input node is later redefined as a calculated node, it is no longer an original input.
- `get_final_outputs(names=None)` returns sink nodes with no descendants. With `names` supplied, descendants of those names are considered first, then filtered to sinks.
- `get_definition_args_kwds(name)` returns the stored function wiring for a node as `(args, kwds)`, using public names for node dependencies and `C(value)` wrappers for literal constant arguments.

Hierarchical tree helpers are also part of introspection: `tree_has_path(name)` is true for concrete nodes, existing tree prefixes, and the root path; `get_tree_list_children(name)` returns the immediate child path parts under a prefix; `get_tree_descendents(name=None, include_stem=True, graph_nodes_only=False)` returns descendant paths, optionally including intermediate structural paths as well as concrete graph nodes.

### Component: Attribute-style accessors

**Import Path**: `from loman.util import AttributeView`

```python
class AttributeView:
    def __init__(self, get_attribute_list, get_attribute, get_item=None): ...
    @staticmethod
    def from_dict(d, use_apply1=True): ...
```

`Computation.__init__` creates these path-aware views:

- `comp.v` → `value`
- `comp.s` → `state`
- `comp.i` → `get_inputs`
- `comp.o` → `get_outputs`
- `comp.t` → `tags`
- `comp.style` → `styles`
- `comp.tim` → `get_timing`
- `comp.x` → `compute_and_get_value`
- `comp.src` → `print_source`

`AttributeView.__getattr__(name)` returns the named attribute and converts a missing internal `KeyError` into `AttributeError(name)`. `__getitem__(key)` delegates to the configured item lookup. `__dir__()` returns the currently available child names supplied by the view.

For computation views, both dotted and item traversal are hierarchical. If the requested path is a concrete node, the view returns that node’s value/state/etc.; if it is only an existing tree prefix with descendants, the view returns another `AttributeView` rooted at that prefix; if neither exists, dotted access raises `AttributeError` and item access raises `KeyError`. Concrete nodes take precedence over subtree views when a path is both a node and a prefix, so `comp.v.foo.bar` returns the node value for `foo/bar` if that node exists.

`AttributeView.from_dict(d, use_apply1=True)` builds a view over dictionary keys. With `use_apply1=True`, scalar keys, lists, and Python generators use the same scalar/list/generator fan-out convention as `apply1`; with `False`, lookup is delegated directly to `d.get`.

### Component: Metadata, tags, styles, and timing

```python
class Computation:
    def metadata(self, name): ...
    def tags(self, name: Name | Names): ...
    def nodes_by_tag(self, tag) -> set[Name]: ...
    def styles(self, name: Name | Names): ...
    def get_timing(self, name: Name | Names): ...
```

- `metadata(name)` returns a mutable metadata dictionary for a concrete node, an existing hierarchical tree path, or the root path `""`. If the path exists but has no metadata yet, an empty dictionary is created and returned. If the path does not exist, it raises `NonExistentNodeException`/`NonExistentNodeError` with the exact message `f"Node {node_key} does not exist."` including the trailing period.
- `tags(name)` returns the node’s tag `set`, including system tags such as `"__serialize__"` when present.
- `nodes_by_tag(tag)` accepts a single tag or an iterable of tags and returns the union of matching public node names as a `set`; unknown tags contribute no nodes.
- `styles(name)` returns the node’s stored style value or `None`.
- `get_timing(name)` returns the node’s `TimingData` object if successful execution timing has been recorded, otherwise `None`. `TimingData` has fields `start`, `end`, and `duration`.

### Component: Exports and source inspection

```python
class Computation:
    def to_df(self): ...
    def to_dict(self): ...
    def get_source(self, name: Name) -> str: ...
    def print_source(self, name: Name): ...
```

- `to_df()` returns a pandas `DataFrame` whose index is topological order converted to public node names. Columns always include `state` and `value`; missing stored values appear as missing dataframe values. If any node has timing data, `start`, `end`, and `duration` columns are merged in, with missing timing for other nodes represented by pandas missing values.
- `to_dict()` returns a dictionary of currently stored node values only: nodes that do not carry a stored value attribute are absent. Keys are the computation’s stored node identifiers, typically `NodeKey` objects; ordinary string-named nodes compare and render through their public names in most user-facing contexts.
- `get_source(name)` returns the exact string `"NOT A CALCULATED NODE"` for input/non-calculated nodes. For calculated nodes, it returns a file-and-line header in the form `<file>:<lineno>`, followed by a blank line and the callable’s source text.
- `print_source(name)` prints `get_source(name)` to standard output and returns `None`.

## Visualization and graph rendering

Loman renders a `Computation` DAG as a Graphviz-oriented `GraphView`, with state/timing colors, optional type shapes, hierarchical block collapsing/expansion, root-limited subviews, and SVG/PDF output.

### Component: Public drawing entry points

**Import Path:** `from loman import Computation`

#### Method: `Computation.draw`

```python
def draw(
    self,
    root: NodeKey | None = None,
    *,
    node_transformations: dict | None = None,
    cmap=None,
    colors="state",
    shapes=None,
    graph_attr=None,
    node_attr=None,
    edge_attr=None,
    show_expansion=False,
    collapse_all=True,
): ...
```

Returns a `GraphView` for the current computation state. `root` accepts any name form convertible to a `NodeKey`; for example, `"foo"` and `"/foo"` select the same subtree. `node_transformations` is copied before Loman adds its own rendering transforms, so the caller’s dictionary is not mutated. When `show_expansion=False`, nodes tagged with `SystemTags.EXPANSION` (such as namedtuple field-expansion nodes) are contracted out of the rendered graph; `show_expansion=True` leaves them visible.

`graph_attr`, `node_attr`, and `edge_attr` are passed to the generated pydot graph as graph/node/edge defaults. String attribute values containing commas or whitespace are accepted and normalized to quoted Graphviz values, so values such as `{"size": "10,8"}` are valid.

### Component: GraphView object contract

#### Class: `src.loman.visualization.GraphView`

**Import Path:** primary tested/public form: `from loman import visualization` then `visualization.GraphView(...)`; also exported as `from loman import GraphView`.

```python
@dataclass
class GraphView:
    computation: "loman.Computation"
    root: Name | None = None
    node_formatter: NodeFormatter | None = None
    node_transformations: dict | None = None
    collapse_all: bool = True
    graph_attr: dict | None = None
    node_attr: dict | None = None
    edge_attr: dict | None = None
    struct_dag: nx.DiGraph | None = None
    viz_dag: nx.DiGraph | None = None
    viz_dot: pydotplus.Dot | None = None
```

Construction immediately refreshes the view. The populated public fields have these meanings:
- `struct_dag`: a `networkx.DiGraph` whose nodes are `NodeKey` objects for the visible structural graph after root filtering, collapsing, expansion, and contraction. With a non-`None` `root`, visible node keys are relative to that root.
- `viz_dag`: a `networkx.DiGraph` using synthetic node ids such as `"n0"`, `"n1"`, etc. Original display names are stored in attributes, including at least `label`; other attributes may include `_group`, `fillcolor`, `style`, `shape`, and `peripheries`.
- `viz_dot`: the final pydot/pydotplus graph used for SVG/PDF generation; its node/subgraph attributes mirror `viz_dag` except internal attributes whose names start with `_` are not emitted as Graphviz attributes.

#### Method: `src.loman.visualization.GraphView.refresh`

```python
def refresh(self) -> None: ...
```

Rebuilds `struct_dag`, `viz_dag`, and `viz_dot` from the current computation. Call it after mutating node values, states, styles, tags, or graph structure when the existing view should reflect the new state.

Rendering helpers:
```python
def svg(self) -> str | None: ...
def view(self): ...
def _repr_svg_(self): ...
```
`svg()` returns UTF-8 decoded SVG from `viz_dot.create_svg()`, or `None` only if no `viz_dot` is present. `_repr_svg_()` delegates to `svg()` for notebook display. `view()` writes a temporary PDF from `viz_dot.create_pdf()` and opens it using the platform facilities available to the runtime.

### Component: Root, collapse, expand, and contract rules

`node_transformations` keys may be exact node/tree names or wildcard patterns using the same `NodeKey` `*` and `**` matching semantics used elsewhere in Loman. Values are the `NodeTransformations` string constants, or equivalent raw strings: `"collapse"`, `"expand"`, and `"contract"`.

- `collapse_all=True` (the default) collapses structural tree paths under the selected root that are not concrete graph nodes, unless custom transforms expand them.
- `"collapse"` maps all visible descendants of the named path to a single visible block node.
- `"expand"` makes the matching path visible and also expands its ancestors up to the selected root, allowing partially expanded hierarchical blocks.
- `"contract"` removes a visible node from the diagram while preserving dependency flow between its predecessors and successors.
- Wildcard transform examples such as `"**"`, `"*"`, `"*/*"`, and deep patterns like `"foo1/bar1/**"` follow `NodeKey` path matching.

Any visible node representing a collapsed/composite path is rendered as a rectangular block with `shape="rect"` and `peripheries=2`, including collapsed paths that contain only one original graph node.

### Component: Formatting, colors, shapes, and grouping

`src.loman.visualization.NodeFormatter` is the formatter abstraction used by `GraphView`; callers usually rely on `Computation.draw(...)` to create the default formatter. A compatible formatter supports a calibration pass over visible node payloads and a formatting method that returns Graphviz node attributes or `None`. The factory behavior used by `draw()` is:

```python
NodeFormatter.create(cmap=None, colors="state", shapes=None)
```

- `colors` is lowercased and must be `"state"` or `"timing"`; otherwise it raises `ValueError(f"{colors} is not a valid loman colors parameter for visualization")` after normalization.
- `shapes` is lowercased when it is a string and must be `None` or `"type"`; otherwise it raises `ValueError(f"{shapes} is not a valid loman shapes parameter for visualization")` after normalization.
- `colors="timing"` uses a default green → yellow → red colormap over the min/max durations among visible nodes with timing data. Individual nodes without timing data render with fill color `#FFFFFF`.
- `shapes="type"` maps values to shapes: NumPy arrays `rect`, pandas DataFrames `box3d`, scalars `ellipse`, lists/tuples `ellipse` with `peripheries=2`, dicts `house` with `peripheries=2`, nested `Computation` values `hexagon`, and other non-`None` values `diamond`.

#### Class: `src.loman.visualization.ColorByState`

**Import Path:** primary tested/public form: `from loman import visualization` then `visualization.ColorByState`.

```python
class ColorByState(NodeFormatter):
    DEFAULT_STATE_COLORS = {
        None: "#ffffff",
        States.PLACEHOLDER: "#f97306",
        States.UNINITIALIZED: "#0343df",
        States.STALE: "#ffff14",
        States.COMPUTABLE: "#9dff00",
        States.UPTODATE: "#15b01a",
        States.ERROR: "#e50000",
        States.PINNED: "#bf77f6",
    }

    def __init__(self, state_colors=None): ...
    def format(self, name: NodeKey, nodes: list[Node], is_composite: bool) -> dict | None: ...
```

`DEFAULT_STATE_COLORS` is a class attribute. If no custom `state_colors` mapping is supplied, each instance uses a copy of it. Formatting always returns `{"style": "filled", "fillcolor": ...}`. A single visible node uses its own state. A visible node representing multiple original nodes aggregates state as: any `ERROR` wins; otherwise any `STALE` wins; otherwise a uniform state is used; otherwise `None` maps to white.

Grouping and style overrides are part of the default formatter. A single node’s display group is its parent path extended by its optional node `group` metadata; composite nodes group by their parent path. Non-root groups become Graphviz subgraphs/clusters labeled with the group path. Node style metadata supports two standard overrides: `style="small"` adds `width=0.3`, `height=0.2`, and `fontsize=8`; `style="dot"` adds `shape="point"`, `width=0.1`, and `peripheries=1`. These overrides combine with labels and color formatting.

Because `GraphView` retains `struct_dag`, `viz_dag`, and `viz_dot`, callers can render diagrams and also inspect labels, groups, fill colors, shapes, and subgraph placement programmatically.

## Structured output expansion and mapping

Loman provides two mutating `Computation` helpers for structured workflows: one expands namedtuple-valued nodes into field nodes, and the other maps a reusable computation subgraph across an iterable input while retaining partial results on element failures.

### Component: Namedtuple field expansion

**Import Path:** `from loman import Computation`

#### Method: `Computation.add_named_tuple_expansion`

**Signature:**
```python
def add_named_tuple_expansion(self, name, namedtuple_type, group=None): ...
```

**Behavior:**
- Mutates the computation in place and returns `None`.
- For every field name in `namedtuple_type._fields`, creates one calculated child node.
- Generated child node names use the exact convention `"{name}.{field}"`; for example, expanding node `"a"` for fields `"x"` and `"y"` creates `"a.x"` and `"a.y"`.
- Each generated child depends on the parent node and extracts that field from the parent value. The dependency is represented as a single keyword dependency named `tuple` mapped to `name`.
- The same `group` argument is passed to every generated child node, not to the parent node.
- Each generated child node is tagged with `SystemTags.EXPANSION`. This tag is user-visible through graph rendering: `Computation.draw(show_expansion=False)` contracts/suppresses expansion nodes, while `show_expansion=True` leaves them visible.

**Resulting workflow:** after inserting or computing the parent namedtuple value and running computation, `comp.value("parent.field")` returns the corresponding namedtuple attribute value.

### Component: Mapping a subgraph over iterable inputs

**Import Path:** `from loman import Computation`

#### Method: `Computation.add_map_node`

**Signature:**
```python
def add_map_node(self, result_node, input_node, subgraph, subgraph_input_node, subgraph_output_node): ...
```

**Behavior:**
- Mutates the outer computation in place and returns `None`.
- Adds `result_node` as a calculated node depending on `input_node`. The installed calculation receives the iterable input through a single argument named `xs`.
- The provided `subgraph` instance is reused sequentially for all elements. It is intentionally mutated by repeated insertion and computation; Loman does not create a fresh subgraph for each successful element.
- For each element `x` in the iterable from `input_node`, the mapped calculation:
  1. inserts `x` into `subgraph_input_node` of the same `subgraph` instance;
  2. computes `subgraph_output_node` using the subgraph’s normal default exception-capturing behavior;
  3. treats the element as successful only if `subgraph.state(subgraph_output_node) == States.UPTODATE`;
  4. appends `subgraph.value(subgraph_output_node)` for successful elements;
  5. appends `subgraph.copy()` for failed elements, preserving that element’s subgraph state, including any `States.ERROR` node.
- If every element succeeds, `result_node` becomes `States.UPTODATE` with a Python `list` of per-element output values.
- If any element fails or leaves the output node in a non-`UPTODATE` state, the mapped calculation raises `MapError`/`MapException` with exact message `"Unable to calculate {result_node}"` and with `.results` equal to the mixed list of successful values and copied failed computations.

**Outer-node error contract:** under default `compute(...)` or `compute_all()` behavior, the `MapError` is captured by the computation engine rather than being raised to the caller. The outer `result_node` enters `States.ERROR`; `comp.value(result_node)` is the engine error container, and `comp.value(result_node).exception` is the `MapError` carrying the partial `.results` list. With an input such as `[1, 2, 3]`, a middle failure may produce a results payload shaped like `[-1, <failed Computation>, 1]`, where the copied computation for the failed element has its subgraph output node in `States.ERROR`.

#### Internal worker note: `src.loman.computeengine.Computation.add_map_node.f`

`src.loman.computeengine.Computation.add_map_node.f` names the nested worker installed by `Computation.add_map_node(...)`; it is not a stable or importable public module path. Its required behavior is the mapped-node behavior described above, including sequential reuse of the supplied subgraph, state-based success detection, and `MapError` partial-results reporting.

### Component: Map partial-failure exception

**Import Path:** `from loman import MapError`

#### Class: `MapError` (`src.loman.exception.MapError`)

**Signature:**
```python
class MapError(ComputationError):
    def __init__(self, message, results): ...
```

**Behavior:**
- Publicly re-exported from the top-level package as `from loman import MapError`.
- Inherits from `ComputationError`.
- Calls the base exception constructor with `message`, so `str(exc)` is the message string supplied by the caller.
- Stores the partial mapped payload on `exc.results` without transforming it.
- `MapException = MapError` is provided as a backward-compatible alias used by the mapping helper internally.

**Partial-results schema:** `results` is a list in input iteration order. Successful elements are plain output values from the subgraph output node. Failed elements are copied `Computation` objects representing the failed per-element subgraph state.

## Serialization framework

Loman has two serialization mechanisms: `Computation` persistence through dill, with per-node opt-out from value/state persistence, and a dictionary transformer framework for converting Python objects, registered structured classes, and NumPy arrays into round-trippable data structures.

### Component: Public serialization package exports

**Import Path:** `from loman.serialization import Transformer, CustomTransformer, NdArrayTransformer, Transformable, MissingObject, UnrecognizedTypeException, UntransformableTypeException, default_transformer`

`loman.serialization` re-exports the transformer registry classes and helpers used by callers. `UnrecognizedTypeException` is the public alias of `UnrecognizedTypeError`; `UntransformableTypeException` is the public alias of `UntransformableTypeError`. `default_transformer(*args, **kwargs)` returns a `Transformer(*args, **kwargs)` with `NdArrayTransformer()` already registered.

`MissingObject` is a sentinel returned by non-strict deserialization for unknown encoded object types; `repr(MissingObject())` is exactly `"Missing"`.

### Component: Dill persistence for computations

**Import Path:** `from loman import Computation`

```python
def Computation.write_dill(self, file_): ...
@staticmethod
def Computation.read_dill(file_): ...
```

`file_` may be a path string or a binary file-like object. `write_dill` serializes the computation with dill. `read_dill` loads with dill and returns the object only when it is a `Computation`; if the loaded object is another type it raises a bare `Exception`.

`Computation.add_node(..., serialize=True)` marks nodes with the serialize tag (`SystemTags.SERIALIZE`, value `"__serialize__"`). Nodes added with `serialize=False`, or whose serialize tag is later cleared, are persisted without their runtime value/state and reload as `States.UNINITIALIZED`. Other serialized nodes may reload as `States.UPTODATE` with values intact, including computed descendants of skipped nodes. After loading, the normal state/value lookup structures are valid. If any reachable value is still not dill-serializable, `write_dill` propagates the underlying serialization exception. A `Computation` can itself be a node value inside another computation, subject to the same per-node serialize-tag rules.

### Component: Transformer base contracts

#### Class: `CustomTransformer` (`src.loman.serialization.transformer.CustomTransformer`)

**Import Path:** `from loman.serialization import CustomTransformer` (also importable as `from src.loman.serialization.transformer import CustomTransformer`)

```python
class CustomTransformer(ABC):
    @property
    def name(self) -> str: ...
    def to_dict(self, transformer: "Transformer", o: object) -> dict: ...
    def from_dict(self, transformer: "Transformer", d: dict) -> object: ...
    @property
    def supported_direct_types(self) -> Iterable[type]: ...
    @property
    def supported_subtypes(self) -> Iterable[type]: ...
```

A custom transformer supplies a unique `name`, payload conversion methods, and the exact types or subtype bases it supports. The default `supported_direct_types` and `supported_subtypes` return empty lists. A custom transformer’s `to_dict` should return payload fields only; `Transformer.to_dict` injects the outer `"type": transformer.name` discriminator. Exceptions raised by a custom transformer’s own `to_dict` or `from_dict` propagate unchanged.

#### Class: `Transformable`

```python
class Transformable(ABC):
    def to_dict(self, transformer: "Transformer") -> dict: ...
    @classmethod
    def from_dict(cls, transformer: "Transformer", d: dict) -> object: ...
```

Instances serialize themselves with `to_dict`; deserialization uses the registered class’s classmethod `from_dict`.

### Component: Generic object transformer registry

#### Class: `Transformer` (`src.loman.serialization.transformer.Transformer`)

**Import Path:** `from loman.serialization import Transformer`

```python
class Transformer:
    def __init__(self, *, strict: bool = True): ...
    def register(self, t: CustomTransformer | type[Transformable] | type): ...
    def to_dict(self, o): ...
    def from_dict(self, d): ...
```

`strict=True` controls failure handling. `Transformer.register` accepts a `CustomTransformer` instance, a `Transformable` subclass, an attrs class, or a dataclass. Unsupported registrations raise `ValueError(f"Unable to register {t}")`. Duplicate custom transformer names, duplicate direct-type claims, duplicate subtype-base claims, and duplicate registered class names are rejected with assertion-style failures. For subtype transformers, when multiple registered bases could match an object, the most specific applicable registered base wins.

`Transformer.to_dict` encodes:
- primitive scalars (`str`, `None`, booleans, `int`, `float`) unchanged;
- `tuple` as `{ "type": "tuple", "values": [...] }`;
- `list` recursively as a list;
- ordinary `dict` recursively, except a dict already containing `"type"` becomes `{ "type": "dict", "data": <recursive dict> }`;
- `Transformable` instances as `{ "type": "transformable", "class": <ClassName>, "data": ... }`;
- attrs instances as `{ "type": "attrs", "class": <ClassName>, "data": ... }`, omitting `data` when there are no fields;
- dataclass instances as `{ "type": "dataclass", "class": <ClassName>, "data": ... }`, omitting `data` when there are no fields;
- registered custom-transformer objects as the transformer payload plus `"type": transformer.name`.

Attrs and dataclass serialization inspects fields recursively and does not require the class to be registered for `to_dict`; registration is required by the receiving transformer for `from_dict`. In strict mode, an unsupported object raises `UntransformableTypeError` / `UntransformableTypeException` with `Could not transform object of type {type(o).__name__}`. In non-strict mode, unsupported objects serialize as `None`, including when nested inside containers.

`Transformer.from_dict` decodes the structures above. `{ "type": "dict", "data": ... }` unwraps to a plain dict, recursively decoding values. Unknown custom `"type"`, unregistered `Transformable` class names, unregistered attrs classes, and unregistered dataclass classes raise `UnrecognizedTypeError` / `UnrecognizedTypeException` in strict mode, and return `MissingObject()` in non-strict mode while sibling nested values continue to decode. Exact strict-mode messages are:
- `Unable to transform Transformable object of class {classname}`
- `attrs package not installed`
- `Unable to create attrs object of type {cls}`
- `Unable to create dataclass object of type {cls}`
- `Unable to transform object of type {type_}`

Calling `from_dict` on a value that is neither a supported scalar, list, nor dict raises a bare `Exception`.

### Component: NumPy array transformer

#### Class: `NdArrayTransformer` (`src.loman.serialization.transformer.NdArrayTransformer`)

**Import Path:** `from loman.serialization import NdArrayTransformer`

```python
class NdArrayTransformer(CustomTransformer):
    @property
    def name(self): ...
    def to_dict(self, transformer: "Transformer", o: object) -> dict: ...
    def from_dict(self, transformer: "Transformer", d: dict) -> object: ...
    @property
    def supported_direct_types(self): ...
```

`name` is exactly `"ndarray"`. `supported_direct_types` is `[np.ndarray]`; `supported_subtypes` is the inherited empty list. `src.loman.serialization.transformer.NdArrayTransformer.to_dict` requires an `np.ndarray` and returns only `shape`, `dtype`, and `data` payload fields:

```python
{"shape": list(o.shape), "dtype": o.dtype.str, "data": transformer.to_dict(o.ravel().tolist())}
```

The surrounding `Transformer` adds `"type": "ndarray"` when this transformer is used through `Transformer.to_dict`. `src.loman.serialization.transformer.NdArrayTransformer.from_dict` rebuilds an array from `d["data"]`, `d["dtype"]`, and `d["shape"]`, preserving dtype and original shape.

### Required source-qualified API names

The public contracts above cover `src.loman.serialization.transformer.Transformer.register`, `src.loman.serialization.transformer.Transformer.to_dict`, `src.loman.serialization.transformer.Transformer.from_dict`, `src.loman.serialization.transformer.CustomTransformer`, `src.loman.serialization.transformer.NdArrayTransformer.to_dict`, and `src.loman.serialization.transformer.NdArrayTransformer.from_dict` through their `loman.serialization` export surface.

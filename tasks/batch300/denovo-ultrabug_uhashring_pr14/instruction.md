Implement the Python repository from scratch in `/workspace/uhashring` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`uhashring` is a pure-Python consistent hashing library for routing keys across a changing set of backend nodes. It is designed for distributed caches, datastores, and similar systems where adding or removing nodes should move as few keys as possible. The primary interface is a Python API centered on the `HashRing` class.

A ring can be built from simple node names or richer per-node configuration that includes host metadata, weights, virtual-node counts, ports, and attached client instances. Once configured, applications use the ring to resolve a key to a node, inspect the selected node’s configuration, or retrieve the bound backend instance directly for instance-oriented dispatch. The library also supports ring traversal in hash order, which is useful for failover, retries, or replication-style workflows.

`uhashring` includes two runtime modes behind the same API: a default MD5-based ring with incremental node updates, and a ketama-compatible mode for interoperability with existing ketama/libketama deployments. It also exposes customization points for alternate hash functions and weight calculation.

Major workflows include:
- creating and updating a consistent hash ring from node lists or configuration dictionaries
- resolving keys to node names, node metadata, server tuples, or attached backend instances
- iterating candidate nodes in ring order for fallback and retry behavior
- inspecting ring structure and distribution for operational visibility
- integrating with `python-memcached` through an optional monkey patch that replaces server selection with `uhashring` lookups

## Hash ring construction

`uhashring` constructs a consistent-hashing ring from simple node names, a single node name, or detailed per-node configuration dictionaries. The public entry point is the re-exported `HashRing` class, which normalizes node configuration, selects the hashing runtime, and exposes the constructed ring state through lookup and inspection helpers.

### Component: public class entry point and constructor

**Import Path**: canonical/tested public form is `from uhashring import HashRing`. The defining class is `uhashring.ring.HashRing`, and `from uhashring.ring import HashRing` is also importable, but package-level re-export is required.

#### Class: `uhashring.ring.HashRing`

**Signature:**
```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
```

**Parameters:**
- `nodes`: may be a single `str` node name, a `list` of node names, or a `dict` mapping node name to either an `int` weight or a per-node config `dict`. Empty list/dict creates an empty ring.
- Recognized keyword arguments in `**kwargs`:
  - `hash_fn`: if exactly `'ketama'`, selects ketama-compatible mode; otherwise selects the default meta/MD5 mode and treats `hash_fn` as an optional custom callable.
  - `vnodes`: default virtual-node count for nodes that do not override it. Defaults to `40` in ketama mode and `160` otherwise.
  - `weight_fn`: optional callable used as `weight_fn(**conf)` after node config normalization; its return value replaces `conf['weight']`.
- Other keyword arguments are accepted and ignored by `HashRing.__init__`; examples such as `compat=False`, `compat=True`, and `replicas=4` must not raise merely because they are unknown.

**Raises:**
- `ValueError` with message shape `nodes configuration should be a list or a dict, got <class '...'>` when `nodes` is not a `str`, `list`, or `dict`.
- `ValueError` with message shape `node configuration should be a dict or an int, got <class '...'>` when a dict value or `__setitem__` config is neither an `int` nor a `dict`.
- `TypeError` with exact message `weight_fn should be a callable function` when a truthy `weight_fn` is not callable.
- `TypeError` with exact message `hash_fn should be a callable function` when a truthy non-`'ketama'` `hash_fn` is not callable.

### Component: node normalization schema

Every configured node is stored as a normalized dict containing exactly these built-in keys unless a recognized value overrides them:
```python
{
    'hostname': nodename,
    'instance': None,
    'nodename': nodename,
    'port': None,
    'vnodes': default_vnodes,
    'weight': 1,
}
```
For a dict node definition, an integer value means only `weight` is overridden. A dict value may override `hostname`, `instance`, `nodename`, `port`, `vnodes`, and `weight`; unknown config keys are ignored and are not stored or passed to `weight_fn`. The forms `HashRing({'node1': 1})`, `HashRing('node1')`, `HashRing(['node1'])`, and `HashRing({'node1': {'weight': 1}})` produce the same constructed ring layout.

### Component: construction-time mutation and instance access

These methods operate on the same normalized configuration surface after construction:

```python
def HashRing.__setitem__(self, nodename, conf={'weight': 1}): ...
def HashRing.__delitem__(self, nodename): ...
def HashRing.__getitem__(self, key): ...
```

- `uhashring.ring.HashRing.__setitem__` adds a node or updates its stored configuration from an `int` weight or recognized config dict fields. `add_node = __setitem__` is an alias. Invalid `conf` types raise the same `ValueError` message shape used for invalid constructor dict values. In the default/meta mode, changing placement-affecting fields such as `weight`, `vnodes`, or `nodename` on an existing node is not a clean remove-and-replace operation; callers that require a fresh replacement should remove or regenerate explicitly. Ketama mode presents replacement through its rebuilt continuum.
- `uhashring.ring.HashRing.__delitem__` removes a node by name. `remove_node = __delitem__` is an alias. Missing nodes raise `KeyError` whose message string is `node '<name>' not found, available nodes: <keys>`, produced from `"node '{}' not found, available nodes: {}".format(node_name, self._nodes.keys())`.
- `uhashring.ring.HashRing.__getitem__` returns the selected node’s configured `instance` for a lookup key, or `None` when the ring is empty or the selected node has no instance. `get_node_instance = __getitem__` is an alias.

### Component: constructed state properties and aliases

The following properties expose the ring created by construction and later mutation:

```python
@property
def HashRing.conf(self): ...
@property
def HashRing.distribution(self): ...
@property
def HashRing.ring(self): ...
@property
def HashRing.size(self): ...
@property
def HashRing._nodes(self): ...
@property
def HashRing._ring(self): ...
@property
def HashRing._keys(self): ...
```

- `uhashring.ring.HashRing.conf` returns the node configuration mapping. `nodes = conf` is a property alias, and `ring.nodes == ring.conf` must hold.
- `uhashring.ring.HashRing.ring` returns the raw mapping of hash position to node name. `continuum = ring` is a property alias, and `ring.continuum == ring.ring` must hold.
- `uhashring.ring.HashRing.distribution` returns the runtime `collections.Counter` of point counts per node.
- `uhashring.ring.HashRing.size` returns `len(ring.ring)`.
- Compatibility properties `uhashring.ring.HashRing._nodes`, `uhashring.ring.HashRing._ring`, and `uhashring.ring.HashRing._keys` expose, respectively, the same node config mapping, raw ring mapping, and sorted list of ring positions.

The size invariants are: `size == len(_keys) == len(_ring) == len(get_points())`. For equal-weight default construction, both default mode and ketama mode yield `160` points per configured node.

### Component: immediate inspection and lookup helpers

These helpers are available on every constructed `HashRing` instance and share the same ring selection behavior. On an empty ring, lookup-style helpers return `None` unless otherwise noted.

```python
def HashRing.get(self, key): ...
def HashRing.get_key(self, key): ...
def HashRing.get_node(self, key): ...
def HashRing.get_node_hostname(self, key): ...
def HashRing.get_node_port(self, key): ...
def HashRing.get_node_pos(self, key): ...
def HashRing.get_node_weight(self, key): ...
def HashRing.get_nodes(self): ...
def HashRing.get_instances(self): ...
def HashRing.get_points(self): ...
def HashRing.get_server(self, key): ...
def HashRing.print_continuum(self): ...
```

- `uhashring.ring.HashRing.get` returns the selected node’s full normalized config dict.
- `uhashring.ring.HashRing.get_key` returns `self.hashi(key)`.
- `uhashring.ring.HashRing.get_node` returns the selected node name.
- `uhashring.ring.HashRing.get_node_hostname`, `uhashring.ring.HashRing.get_node_port`, and `uhashring.ring.HashRing.get_node_weight` return the corresponding field from the selected config.
- `uhashring.ring.HashRing.get_node_pos` returns the selected index into `_keys`, not the hash point value.
- `uhashring.ring.HashRing.get_nodes` returns `self.runtime._nodes.keys()`; on Python 3 this is a `dict_keys` view.
- `uhashring.ring.HashRing.get_instances` returns a `list` of truthy configured `instance` values and excludes `None` and other falsy instances.
- `uhashring.ring.HashRing.get_points` returns a `list` of `(position, nodename)` tuples in sorted ring order.
- `uhashring.ring.HashRing.get_server` returns the selected `(position, nodename)` tuple.
- `uhashring.ring.HashRing.print_continuum` prints `Continuum empty` for an empty ring. Otherwise it prints `Numpoints in continuum: <n>` followed by `<node> (<point>)` lines in `get_points()` order. It returns `None`.

Mode-specific defaults are visible through these APIs: default non-ketama construction uses MD5-based hashing with default `vnodes=160`, while `hash_fn='ketama'` uses default `vnodes=40` and produces the same default `160` points per weight-1 node. Weighted ketama construction can expose proportional distributions such as `80`, `160`, and `240` points for effective weights `1`, `2`, and `3` with three nodes and `vnodes=40`.

## Key-to-node resolution

`uhashring` maps an arbitrary lookup key onto the current consistent-hashing ring and exposes the selected node in several forms: the stored node configuration, node name, attached instance, scalar metadata, ring index, raw hash value, or ketama-style server tuple.

### Component: public `HashRing` lookup surface

**Import Path**: primary public convenience import: `from uhashring import HashRing`; defining-module import also supported: `from uhashring.ring import HashRing`.

#### Class: `uhashring.ring.HashRing`

**Relevant signatures:**
```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
    def get(self, key: object) -> dict | None: ...
    def get_node(self, key: object) -> str | None: ...
    def __getitem__(self, key: object) -> object | None: ...
    get_node_instance = __getitem__
    def get_node_hostname(self, key: object) -> object | None: ...
    def get_node_port(self, key: object) -> object | None: ...
    def get_node_weight(self, key: object) -> object | None: ...
    def get_node_pos(self, key: object) -> int | None: ...
    def get_server(self, key: object) -> tuple | None: ...
    def get_key(self, key: object) -> object: ...
    def get_instances(self) -> list: ...
    def get_nodes(self): ...
```

`HashRing` exposes a callable `hashi` attribute on each instance, bound to the active runtime selected during construction. `get_key(key)` returns exactly `self.hashi(key)` and does not perform node selection.

**Selection semantics:**
- For a non-empty ring, a lookup hashes the input with `HashRing.hashi(key)`.
- The selected ring point is the first sorted ring point **strictly greater than** that hash value. If the insertion point is at the end of the sorted ring, selection wraps to index `0`.
- Non-string lookup keys are accepted as long as the active hash function can handle the value; the built-in hash paths stringify the key before MD5 hashing.

**Empty-ring behavior:**
All single-key node-selection helpers soft-return `None` when the ring has no points: `get(key)`, `get_node(key)`, `__getitem__(key)`, `get_node_instance(key)`, `get_node_hostname(key)`, `get_node_port(key)`, `get_node_weight(key)`, `get_node_pos(key)`, and `get_server(key)`. This is distinct from memcache integration, whose patched `_get_server` returns `(None, None)` in its own failure path.

### Component: lookup methods by return shape

#### Full node configuration: `HashRing.get(key)`

Returns the stored configuration mapping for the selected node, or `None` on an empty ring. The returned mapping follows the normalized node schema established during construction and contains at least `hostname`, `instance`, `nodename`, `port`, `vnodes`, and `weight`. This is the stored node config object, not a separate transformed response schema.

#### Node name: `HashRing.get_node(key)`

Returns the selected node’s name as a string, or `None` on an empty ring. The value corresponds to the node key stored in the ring point mapping.

#### Attached instance: `HashRing.__getitem__(key)` / `HashRing.get_node_instance(key)`

`ring[key]` returns the selected node configuration’s `instance` field. `get_node_instance` is an alias of `__getitem__`. The return value is `None` if the ring is empty or if the selected node has no configured instance.

#### Scalar metadata accessors

These methods use the same selection rule and return one field or position for the selected node:

- `get_node_hostname(key)`: selected config’s `hostname`, or `None` on an empty ring.
- `get_node_port(key)`: selected config’s `port`, or `None` on an empty ring.
- `get_node_weight(key)`: selected config’s `weight`, or `None` on an empty ring.
- `get_node_pos(key)`: integer index into the sorted internal ring-point list, or `None` on an empty ring.

`get_node_pos(key)` returns the sorted-list index chosen for the lookup, not the hash point value itself.

#### Ketama-style selected server tuple: `HashRing.get_server(key)`

Returns `(position, nodename)` for the selected ring point, where `position` is the actual ring point value at the selected index and `nodename` is the selected node name. It returns `None` on an empty ring. This tuple shape is for ketama-compatible continuum lookup and should not be confused with the memcache monkey patch’s `(server_instance, key)` return convention.

#### Raw hash value: `HashRing.hashi(key)` and `HashRing.get_key(key)`

`HashRing.hashi` is part of the public object surface. In the default non-ketama mode, the built-in hash is the full integer value of `md5(str(key).encode("utf-8")).hexdigest()`; for example, `hashi("test")` returns `12707736894140473154801792860916528374`. In `hash_fn="ketama"` mode, `hashi("test")` returns the ketama-compatible 32-bit value `3446378249`. `get_key(key)` always returns the same value as `hashi(key)` for the same ring.

### Component: collection helpers related to resolution

`get_instances()` returns a list of truthy configured `instance` values from all stored node configs. Unset or otherwise falsy instances are omitted.

`get_nodes()` returns the node configuration mapping’s keys object. On Python 3 this is a `dict_keys` view, not a copied list. The node names exposed here are the same names returned by `get_node(key)` and used as the second element of `get_server(key)`.

### Component: runtime roles relevant to lookup

The active runtime supplies `HashRing.hashi` and owns the sorted ring-point list used for selection. The default runtime uses a full-MD5 integer hash and default construction-time vnode behavior; ketama mode uses ketama-compatible 32-bit MD5 extraction for lookup and server-tuple compatibility. Callers should normally interact with these behaviors through `HashRing.hashi`, `get_key`, and the lookup methods above rather than constructing runtime objects directly.

## Node lifecycle management

`uhashring` supports in-place topology changes on an existing consistent hash ring: nodes can be added, overwritten, removed, and reprocessed while the ring’s normalized node configuration remains the authoritative state used by lookups and inspection.

### Component: Public lifecycle entry point and stored node state

**Import Path**: `from uhashring import HashRing` (primary public form). `from uhashring.ring import HashRing` is also supported by the package layout.

#### Class: `uhashring.ring.HashRing`

**Signature:**
```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
```

`HashRing` owns the lifecycle API and delegates point maintenance to the runtime selected at construction time. `hash_fn="ketama"` selects ketama-compatible behavior with default `vnodes=40`; any other `hash_fn` value selects the default MD5/meta behavior with default `vnodes=160`.

Each stored node configuration is a normalized dict containing only these built-in keys:
```python
{
    "hostname": nodename,
    "instance": None,
    "nodename": nodename,
    "port": None,
    "vnodes": <ring default>,
    "weight": 1,
}
```
Unknown keys supplied in a config dict are ignored and are not retained. Reconfiguring an existing node creates a fresh normalized config from defaults plus the supplied built-in keys; omitted fields reset to their defaults rather than being merged from the previous config.

**State properties:**
```python
@property
def conf(self): ...

nodes = conf
```
`conf` returns the underlying normalized node map. `nodes` is an exact alias of `conf`; both expose the same mapping and are the source of truth for lifecycle operations.

**Lifecycle-related validation:**
- A truthy non-callable `weight_fn` raises `TypeError("weight_fn should be a callable function")` during construction.
- Invalid top-level `nodes` input raises `ValueError("nodes configuration should be a list or a dict, got {}".format(type(nodes)))`. A single string is accepted and treated as a one-node list.
- In dict-style node configuration, a per-node value must be an `int` weight or a `dict`; otherwise `ValueError("node configuration should be a dict or an int, got {}".format(type(node_conf)))` is raised. This applies both to constructor input and to `add_node`/`__setitem__` updates.

### Component: Add or overwrite a node

#### `HashRing.__setitem__` / `HashRing.add_node`

**Signature:**
```python
def __setitem__(self, nodename, conf={"weight": 1}): ...
add_node = __setitem__
```

`add_node` is an exact alias of `__setitem__`, not a wrapper. Both forms add `nodename` when absent or overwrite the stored normalized configuration when present.

**Parameters:**
- `nodename`: the node key to add or overwrite.
- `conf`: either an `int` weight or a config `dict`. The default is `{"weight": 1}`.

**Behavior:**
- The stored config map is updated whenever configuration succeeds, including when only metadata fields such as `hostname`, `instance`, or `port` change.
- Continuum mutation is triggered only when placement-affecting state changes: a brand-new node is added, `nodename`, `vnodes`, or explicit `weight` differs from the prior config, or a configured `weight_fn` produces a different stored `weight`.
- `weight_fn`, when present, is applied during configuration/update as `weight_fn(**conf)` after normalization; `regenerate()` does not re-run `weight_fn`.
- Adding nodes one by one to an empty ring yields the same final stored node map, ring mapping, and distribution as constructing an equivalent ring with all nodes up front.

Runtime effect differs by mode. In the default MD5/meta mode, node additions and updates are applied incrementally against existing ring state. In ketama mode, a mutation recomputes the continuum from the full current node map so the resulting ring reflects all current nodes together.

### Component: Remove a node

#### `HashRing.__delitem__` / `HashRing.remove_node`

**Signature:**
```python
def __delitem__(self, nodename): ...
remove_node = __delitem__
```

`remove_node` is an exact alias of `__delitem__`. Both remove `nodename` from the stored node map and remove that node’s points from the active continuum.

**Raises:**
- `KeyError`: when `nodename` is not configured. The exception message payload is formatted as:
```python
"node '{}' not found, available nodes: {}".format(nodename, self._nodes.keys())
```
where the second value is the current keys view/list for the stored node map.

**Notes (Logic & Behavior):**
- Removing the same node twice raises `KeyError` on the second removal.
- After all nodes have been removed, the public `ring` mapping is empty; the ring has no lookup points.
- In default MD5/meta mode, removal deletes the removed node’s own generated positions from the existing continuum. In ketama mode, removal recomputes the continuum from the remaining node map.

### Component: Regenerate from current configuration

#### `HashRing.regenerate`

**Signature:**
```python
def regenerate(self): ...
```

**Returns:** `None`.

`regenerate()` reprocesses the currently stored normalized node map. It does not accept new raw node input, does not change `conf`/`nodes`, and does not reapply constructor-time normalization or `weight_fn`; any weight used during regeneration is the already stored `conf[nodename]["weight"]`.

The observable effect is runtime-dependent:
- In ketama mode, regeneration behaves as a full continuum recomputation from the current stored nodes, replacing the previous point map, key list, and distribution summary.
- In default MD5/meta mode, regeneration uses the same incremental point-processing behavior as additions. It does not first clear existing ring state; existing point keys may be overwritten, and distribution counts are incremented as nodes are reprocessed.

### Component: Lifecycle invariants

- `conf`/`nodes` is the persistent source of truth for configured nodes.
- `add_node = __setitem__` and `remove_node = __delitem__` must compare equal as bound methods on an instance.
- Stored configs contain only the built-in normalized fields: `hostname`, `instance`, `nodename`, `port`, `vnodes`, and `weight`.
- Default mode is optimized for incremental topology changes; ketama mode favors complete continuum recomputation on topology changes to preserve ketama-compatible layout behavior.

## Ring traversal and failover ordering

`uhashring` exposes generator-based traversal for walking candidate nodes from the same ring position used by ordinary key lookup, then continuing in ring order for fallback, replication, or retry workflows. Traversal can return full node configuration dictionaries or just node names, and the memcache integration uses the same ordering for failover.

### Component: Public traversal APIs on `HashRing`

**Import Path**: `from uhashring import HashRing`
Alternative public path: `from uhashring.ring import HashRing`

#### Class: `uhashring.ring.HashRing`

**Relevant signatures:**
```python
class HashRing:
    def range(self, key, size=None, unique=True): ...
    def iterate_nodes(self, key, distinct=True): ...
```

#### `HashRing.range(key, size=None, unique=True)`

**Description:**
Returns a generator of node configuration dictionaries, ordered for failover. The first yielded configuration is the same node selected by the ring's normal lookup path for `key` (the node exposed by `get(key)` / `get_node(key)`, and the node name in `get_server(key)`). After that, traversal continues clockwise through the ring and wraps from the end back to the beginning at most once.

**Parameters:**
- `key`: lookup key used to choose the traversal starting point.
- `size`: optional yield limit, with truthiness-based behavior matching the package API rather than a strict “zero means none” contract.
- `unique`: when `True` (default), suppresses repeated hits for the same physical node; when `False`, virtual-node repeats are yielded.

**Yields:**
- Node configuration `dict` objects stored by the ring. Consumers may rely on at least the normalized fields `nodename`, `hostname`, `instance`, `port`, `vnodes`, and `weight` when those nodes were configured through the standard `HashRing` paths.

**Ordering and limit behavior:**
- `unique=True` yields each `nodename` at most once. If `size` is omitted or falsey (including `None` or `0`), the effective limit is the number of configured physical nodes, so `size=0` does **not** produce an empty traversal.
- `unique=True` with a positive `size` yields at most that many distinct node configurations, stopping earlier if there are fewer configured nodes.
- `unique=False` yields one entry per ring point encountered, including repeated physical nodes caused by virtual nodes. If `size` is omitted or otherwise not reached, a full traversal yields `ring.size` entries.
- `unique=False` checks the `size` limit after yielding an entry. As a result, `size=0` does not suppress the first item and effectively allows traversal to continue through the ring rather than returning an empty generator.
- On an empty ring, `range(...)` is still a generator but yields no values.

#### `HashRing.iterate_nodes(key, distinct=True)`

**Description:**
Returns a generator of node names in the same failover order as `HashRing.range`. It converts each node configuration yielded by `range(key, unique=distinct)` to `node["nodename"]`.

**Parameters:**
- `key`: lookup key used to choose the traversal starting point.
- `distinct`: passed through as the `unique` behavior for `range`; default `True` means each physical node name appears at most once.

**Yields:**
- For a populated ring: node-name strings in traversal order.
- For an empty ring: exactly one `None` value.

**Important empty-ring distinction:**
`range(...)` yields nothing for an empty ring, while `iterate_nodes(...)` yields a single `None`. These two generator contracts are intentionally different.

**Related public lookup invariant:**
`get_server(key)` returns only the first selected `(position, nodename)` tuple for a key; it is not a traversal API. `range(...)` and `iterate_nodes(...)` start from that same selected node and then continue through subsequent candidates.

### Component: Memcache failover integration

**Import Path**: `from uhashring import monkey`

#### Function: `uhashring.monkey.patch_memcache`

**Signature:**
```python
def patch_memcache(): ...
```

**Description:**
Patches `python-memcached` so `memcache.Client` uses a `HashRing` for server selection and retries candidates in ring traversal order.

**Class-level patching side effects:**
Calling `patch_memcache()` imports `memcache` and mutates `memcache.Client` in place:
- saves the original server selector as `memcache.Client._old_get_server`,
- saves the original initializer as `memcache.Client._old_init`,
- replaces `memcache.Client.__init__`,
- replaces `memcache.Client._get_server`.

**Patched client initialization:**
The replacement initializer delegates to the saved original initializer, then builds `self.uhashring = HashRing(nodes)` from the parsed memcache server objects. The derived node mapping is keyed by `server.ip`; each node config contains at least:
- `hostname`: `server.ip`
- `instance`: the server object itself
- `port`: `server.port`
- `weight`: `server.weight`

**Patched server selection:**
- If `key` is a `tuple`, selection bypasses `uhashring` and delegates to `self._old_get_server(key)`.
- For other keys, each retry round starts a fresh iteration over `self.uhashring.range(key)` in that key's normal unique-node failover order.
- Retry rounds are controlled by `self._SERVER_RETRIES`.
- The first node whose `node["instance"].connect()` returns truthy is returned as `(node["instance"], key)`.
- If no candidate connects across all retry rounds, the patched method returns `(None, None)`.

This integration relies on `HashRing.range(key)` yielding node configuration dictionaries with an `instance` field, and on each retry round restarting from the same deterministic ring-ordered candidate sequence for the key.

## Ring inspection and distribution reporting

`uhashring` exposes read-oriented inspection APIs on `HashRing` so callers can observe the configured node map, raw continuum mapping, sorted point list, ring size, and per-node point distribution without performing a key lookup.

### Component: public inspection APIs on `HashRing`

**Import Path**: `from uhashring import HashRing`

#### Class: `uhashring.ring.HashRing`

**Constructor context:**
```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
```
Inspection results depend on the active runtime selected during construction. In this codebase, `hash_fn="ketama"` selects the ketama-compatible runtime with default `vnodes=40`; all other `hash_fn` values, including omitted `hash_fn`, use the default MD5/meta runtime with default `vnodes=160`. Compatibility callers may pass `compat=True` or `compat=False` in `kwargs`; these names are accepted because `HashRing` accepts arbitrary keyword arguments, but they are not the runtime-selection switch in the current implementation. Use `hash_fn="ketama"` when ketama-compatible inspection output is required.

#### `HashRing.conf` / `HashRing.nodes`
```python
@property
def conf(self): ...

nodes = conf
```
Returns the live node-configuration mapping, keyed by node name. `nodes` is an exact property alias of `conf`, exposing the same current mapping rather than a copied or transformed snapshot. Each stored config contains the normalized node fields used elsewhere by the ring, including `hostname`, `instance`, `nodename`, `port`, `vnodes`, and `weight`.

#### `HashRing.ring` / `HashRing.continuum`
```python
@property
def ring(self): ...

continuum = ring
```
Returns the live raw continuum mapping of `position -> nodename`. `continuum` is an exact property alias of `ring`. This mapping is the unordered/raw view; use `get_points()` when ascending point order matters.

#### `HashRing.distribution`
```python
@property
def distribution(self): ...
```
Returns a `collections.Counter` containing the number of stored/generated ring points attributed to each node. The property is always a `Counter`; for an empty ring it is an empty `Counter()`.

Observable point-count contracts:
- In ordinary equal-weight three-node rings, both `hash_fn="ketama"` and the default/meta mode report `160` points per node, so `size == len(get_nodes()) * 160`.
- In ketama mode with `vnodes=40` and a `weight_fn` producing weights `1`, `2`, and `3` for `node1`, `node2`, and `node3`, the distribution reports `80`, `160`, and `240` respectively.

#### `HashRing.size`
```python
@property
def size(self): ...
```
Returns `len(self.runtime._ring)`: the current number of stored unique positions in the raw `position -> nodename` mapping. This is the mapping size, not a theoretical count before hash collisions. In non-colliding layouts it matches `len(_keys)` and `len(get_points())`; if duplicate positions are present in the sorted point list, `_keys`/`get_points()` may contain duplicate entries while `size` still reflects the raw mapping length.

#### `HashRing.get_nodes()`
```python
def get_nodes(self): ...
```
Returns the configured node-name keys from the live node mapping. On Python 3 this is the mapping’s `.keys()` view (`dict_keys`), not a copied `list`.

#### `HashRing.get_points()`
```python
def get_points(self): ...
```
Returns a `list` of `(position, nodename)` tuples in ascending continuum-position order. The order corresponds to the ring’s sorted point list, and each tuple’s `nodename` is the node currently stored for that position in the raw ring mapping. For an empty ring, returns `[]`.

#### `HashRing.print_continuum()`
```python
def print_continuum(self): ...
```
Prints a human-readable continuum report and always returns `None`.

Output contract:
- For a non-empty ring, first prints exactly `Numpoints in continuum: <n>`, where `<n>` is `len(_keys)`, then prints one line per `get_points()` entry in the format `<node> (<point>)`.
- For an empty ring, prints exactly `Continuum empty`; because `get_points()` is empty, no point lines follow.

### Component: compatibility inspection attributes

`HashRing` also exposes compatibility properties whose names look private but are part of the observable inspection surface:

```python
@property
def _ring(self): ...

@property
def _nodes(self): ...

@property
def _keys(self): ...
```

- `_ring`: live raw `position -> nodename` mapping; equivalent to `ring`.
- `_nodes`: live node-configuration mapping; equivalent to `conf`.
- `_keys`: sorted list of continuum positions used for ordered inspection and traversal.

For normal non-colliding ring layouts, the expected relationship is:
`size == len(_ring) == len(_keys) == len(get_points())`.
The unconditional definition of `size` remains `len(_ring)`, and `get_points()` length follows `len(_keys)`.

### Component: empty-ring inspection state

A newly constructed `HashRing()` is inspectable without raising:

- `ring` / `continuum` is `{}`.
- `conf` / `nodes` is the current empty node mapping.
- `distribution` is `Counter()`.
- `size` is `0`.
- `get_nodes()` returns the empty mapping-keys view on Python 3.
- `get_points()` returns `[]`.
- `print_continuum()` prints `Continuum empty` and returns `None`.

### Component: runtime-dependent reporting behavior

The active runtime maintains the node map, raw point map, sorted position list, and distribution counter that the public `HashRing` inspection APIs expose. The default/meta runtime reports direct `vnodes * weight` allocation for each node and supports incremental updates. The ketama-compatible runtime is selected with `hash_fn="ketama"`; it uses the ketama point layout, defaults to `40` vnode groups with four replicas, and rebuilds its reported continuum from the current nodes after topology changes. Both modes expose the same inspection method/property names through `HashRing`.

## Pluggable hashing and weighting

`uhashring` exposes hashing and weighting customization through the public `HashRing` constructor. These hooks determine which runtime hashes keys, how many points each node contributes, and what values appear in inspection APIs such as `hashi`, `get_key`, `distribution`, and `size`.

### Component: Public `HashRing` configuration surface

**Import Path**: primary `from uhashring import HashRing`; also supported `from uhashring.ring import HashRing`

#### Class: `HashRing`

**Signature:**
```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
```

**Parameters relevant to this ability:**
- `nodes`: initial node configuration. A single `str`, `list`, or `dict` is accepted by the shared construction contract.
- `hash_fn`: controls hashing mode.
  - If `hash_fn == "ketama"`, the ring uses ketama-compatible hashing and weighted ketama point allocation.
  - Any other value selects the default meta/MD5 runtime. A falsy value such as `None` uses the built-in MD5 hash. A truthy non-callable value other than `"ketama"` is invalid.
  - A callable value is used directly as the meta runtime hash function.
- `vnodes`: default virtual-node count for nodes that do not specify `vnodes` in their config. Defaults to `40` in ketama mode and `160` otherwise.
- `weight_fn`: optional callable used to compute each node’s effective `weight` from the normalized node config.
- Extra keyword arguments are tolerated because the constructor accepts `**kwargs`. Legacy/compatibility names such as `compat` and `replicas` do not affect behavior in this version; mode selection is controlled by `hash_fn`, with `hash_fn="ketama"` being the ketama selector.

**Raises:**
- `TypeError("hash_fn should be a callable function")`: when `hash_fn` is truthy, is not callable, and is not exactly `"ketama"`.
- `TypeError("weight_fn should be a callable function")`: when `weight_fn` is truthy and not callable.
- `ValueError("nodes configuration should be a list or a dict, got <type>")`: when `nodes` is neither `str`, `list`, nor `dict`.
- `ValueError("node configuration should be a dict or an int, got <type>")`: when a `dict` entry’s value is neither an `int` weight nor a config `dict`.

**Notes (Logic & Behavior):**
- `HashRing.hashi` is bound to the selected runtime’s hash method during construction.
- `HashRing.get_key(key)` returns `self.hashi(key)`.
- The stored node config schema seen by weighting logic contains `hostname`, `instance`, `nodename`, `port`, `vnodes`, and `weight`, with defaults filled before custom weighting runs.

### Component: Custom hash behavior

#### Default meta/MD5 mode

When `hash_fn` is omitted, falsy, or a callable, the non-ketama runtime is used. With no callable supplied, hashing converts the key with `str(key).encode("utf-8")`, hashes it with MD5, and returns the full digest as a base-16 integer. The pinned default value is:

```python
HashRing(["node1"]).hashi("test") == 12707736894140473154801792860916528374
```

If `hash_fn` is callable, `hashi(key)` returns that callable’s result unchanged. For example, a function returning `k + "_hash"` makes `HashRing(nodes, hash_fn=hash_fn).hashi("coconut")` return exactly `"coconut_hash"`. The callable’s return values must still be usable by the ring operations that compare and sort hash positions.

#### Ketama mode

Ketama mode is selected only with `hash_fn="ketama"`. In this mode:
- default `vnodes` is `40`;
- the runtime uses four replica positions per vnode group, producing `160` points for a weight-1 node under the default settings;
- `HashRing.hashi` accepts the runtime’s optional `replica=0` argument;
- `HashRing(["node1"], hash_fn="ketama").hashi("test") == 3446378249`, and `get_key("test")` returns the same value.

The supporting runtime classes `MetaRing` and `KetamaRing` own the actual continuum state, but callers customize hashing through `HashRing` rather than constructing those runtimes directly for this workflow.

### Component: Custom weight calculation

#### `weight_fn` callback contract

**Effective call shape:**
```python
def weight_fn(**conf): ...
```

A supplied `weight_fn` is invoked whenever node configuration is normalized: during initial construction and during later node additions or overwrites through `HashRing.__setitem__` / `HashRing.add_node`. It receives the normalized config with defaults and accepted explicit fields already applied. Its return value replaces the stored `conf["weight"]` before point generation.

The library does not pre-validate or coerce the callback’s return value beyond assigning it as the weight; incompatible values fail later according to normal arithmetic/range behavior.

**Observable effects:**
- In meta/MD5 mode, a node’s point contribution follows its configured `vnodes` and effective `weight`.
- In ketama mode, effective weights influence the number of replica point groups each node contributes. With three nodes, `vnodes=40`, `hash_fn="ketama"`, and effective weights `1`, `2`, and `3`, the public `distribution` reports `80`, `160`, and `240` points respectively.
- `distribution` is the public way to observe the resulting point counts; `size` is the total number of points in the ring.

### Component: Regeneration and stored configuration

`HashRing.regenerate()` has the signature:
```python
def regenerate(self): ...
```

It returns `None` and re-applies runtime point creation from the current stored node configuration (`conf` / `nodes`). It does not re-parse the original constructor arguments, and callers should not treat it as a separate validation step for `weight_fn`. This method is mainly useful when code has adjusted stored node configuration and wants the active continuum to reflect the current config according to the selected runtime’s behavior.

## Ketama-compatible mode

Ketama-compatible mode is the `HashRing` runtime path for interoperating with libketama-style continuums: it uses ketama’s 32-bit MD5 replica hashes, weighted replica point layout, sorted continuum tuples, and server lookup shape while preserving the normal `HashRing` API.

### Component: enabling ketama mode through `HashRing`

**Import Paths:**
- Primary public form: `from uhashring import HashRing`
- Also supported: `from uhashring.ring import HashRing`

#### Class: `uhashring.ring.HashRing`

**Signature:**
```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
```

**Ketama selection contract:**
- Ketama mode is selected only when `hash_fn == "ketama"`.
- In that mode, `HashRing` creates a `uhashring.ring_ketama.KetamaRing` runtime.
- If `vnodes` is not supplied, ketama mode uses `vnodes=40`.
- During initialization, `HashRing.hashi` is bound to `self.runtime.hashi`, so `ring.hashi(...)` and `ring.get_key(...)` use `uhashring.ring_ketama.KetamaRing.hashi` when ketama mode is active.
- `HashRing.__init__` accepts arbitrary extra keyword arguments via `**kwargs` but only consumes `hash_fn`, `vnodes`, and `weight_fn`. Legacy keywords such as `replicas` and `compat` are tolerated and ignored; they do not select ketama mode or change the fixed replica count.

### Component: underlying ketama runtime

**Import Path:** `from uhashring.ring_ketama import KetamaRing`

#### Class: `uhashring.ring_ketama.KetamaRing`

**Signature:**
```python
class KetamaRing:
    def __init__(self): ...
    def hashi(self, key, replica=0): ...
```

`uhashring.ring_ketama.KetamaRing` is the secondary/runtime class used by `HashRing(hash_fn="ketama")`; normal callers usually interact with it through `HashRing`. Direct construction takes no arguments and starts with an empty continuum: no nodes, no ring points, an empty sorted key list, an empty point distribution, and a fixed replica count of `4`.

#### Method: `uhashring.ring_ketama.KetamaRing.hashi`

**Signature:**
```python
def hashi(self, key, replica=0): ...
```

**Parameters:**
- `key`: any value that can be converted with `str(key)`; the string form is encoded as UTF-8 before hashing.
- `replica` (`int`, default `0`): selects one of the four 32-bit replica slots from the MD5 digest. Ketama point generation uses replicas `0`, `1`, `2`, and `3`.

**Returns:**
- `int`: a ketama-style unsigned 32-bit integer assembled from the selected MD5 digest bytes in little-endian order within that replica slot.

**Behavior contracts:**
- `KetamaRing.hashi` computes its digest from `md5(str(key).encode("utf-8")).digest()`.
- For a ketama `HashRing`, `ring.hashi("test") == 3446378249`, and `ring.get_key("test")` returns the same value.
- `get_key(key)` is only the hash operation; node selection is performed separately by lookup helpers such as `get_server(key)`.

### Component: ketama continuum generation and rebuild behavior

Ketama mode uses a weighted replica-group layout rather than the default meta ring’s direct `vnodes * weight` point loop.

**Observable point-count rule:**
- The runtime computes the total configured weight across current nodes.
- For each node, the number of vnode groups is calculated with integer floor division:
  ```python
  (node_conf["vnodes"] * len(current_nodes) * node_conf["weight"]) // total_weight
  ```
- Each vnode group contributes exactly `4` replica points, one for each replica slot.
- With the default ketama settings (`vnodes=40`, weight `1`) a node in an equally weighted ring contributes `160` points.
- For three nodes with effective weights `1`, `2`, and `3` and `vnodes=40`, the point distribution is `80`, `160`, and `240` respectively.

**Rebuild semantics:**
- Ketama continuum creation always rebuilds from the runtime’s current node configuration, not just from the iterable passed to the rebuild call.
- Adding, overwriting, removing, and `regenerate()` in ketama mode therefore replace the point distribution, sorted key list, and point-to-node mapping from the current node set rather than applying an incremental patch.
- After all nodes are removed, the observable ring state is empty: `ring.ring == {}`, `ring.size == 0`, and `ring.get_points() == []`.

### Component: ketama-facing lookup and inspection APIs

These methods are exposed on `HashRing`; in ketama mode they operate over the ketama runtime’s sorted continuum.

```python
def get_key(self, key): ...
def get_points(self): ...
def get_server(self, key): ...
def print_continuum(self): ...
```

**Behavior contracts:**
- `get_points()` returns a `list` containing the full continuum as `(position, nodename)` tuples sorted by ascending `position`.
- `get_server(key)` hashes `key` with the active ketama `hashi`, selects the insertion point to the right of that hash in the sorted continuum, wraps to index `0` when the hash falls beyond the last point, and returns the selected `(position, nodename)` tuple. On an empty ring it returns `None` through the shared lookup path.
- `get_node_pos(key)` returns the selected index in the sorted point list, while `get_server(key)` returns the selected point value plus node name.
- `print_continuum()` returns `None`. It prints `Continuum empty` for an empty ring; otherwise it prints `Numpoints in continuum: <n>` followed by one line per tuple in `get_points()` order formatted as `<node> (<point>)`.
- Removing a missing node through `HashRing.remove_node` / `del ring[nodename]` raises `KeyError` with message text formatted exactly as `node '<name>' not found, available nodes: <keys>`, where `<keys>` is the string form of the currently configured node-name keys.

The compatibility surface for ketama-based systems is therefore the combination of `HashRing(..., hash_fn="ketama")`, `HashRing.hashi`/`get_key`, sorted `get_points()` output, and `get_server(key)` returning the selected ketama-style server tuple from that continuum.

## Default MD5 meta ring

The default non-ketama runtime in `uhashring` is the MD5-based meta ring. It is reached through `HashRing` whenever `hash_fn` is not the exact string `'ketama'`, and it provides the library’s general-purpose consistent-hashing layout with a default of 160 virtual points per weight-1 node and additive topology updates.

### Component: Default runtime selection through `HashRing`

**Public import forms for callers:**
- Primary: `from uhashring import HashRing`
- Also available: `from uhashring.ring import HashRing`

In default mode, `HashRing(nodes=[], **kwargs)` selects the runtime class named `uhashring.ring_meta.MetaRing`. The selection rule is simple: `hash_fn == 'ketama'` uses the ketama runtime; every other value, including `None`, a custom callable, or ignored compatibility kwargs such as `compat=False`, uses the meta runtime.

Default-mode behavior that must be preserved:
- If `vnodes` is omitted, each normalized node config receives `vnodes == 160`.
- `HashRing.hashi` is rebound to the active runtime’s `hashi` method, so default-mode `HashRing.hashi(key)` and `HashRing.get_key(key)` use `uhashring.ring_meta.MetaRing.hashi`.
- For normal, non-colliding default layouts, `HashRing.size == len(HashRing._keys) == len(HashRing._ring) == len(HashRing.get_points())`, and equally weighted nodes contribute `160` positions each.
- `HashRing.add_node` / `HashRing.__setitem__` rely on the meta runtime’s additive point insertion, so adding nodes one at a time produces the same ring, node config map, and distribution as constructing the same node set up front.

### Component: Meta runtime class

`uhashring.ring_meta.MetaRing` is the runtime object used behind `HashRing` in default mode. It is a supporting runtime rather than the top-level application API, but its state and `hashi` method are observable through `HashRing` and must be compatible.

#### Class: `uhashring.ring_meta.MetaRing`

**Signature:**
```python
class MetaRing:
    def __init__(self, hash_fn): ...
```

**Parameters:**
- `hash_fn`: a callable custom hash function, or a falsey value to use the built-in MD5 hash.

**Raises:**
- `TypeError` when `hash_fn` is truthy but not callable. The exact message is `hash_fn should be a callable function`.

**Initial state:**
A newly constructed `MetaRing` starts with these containers:
- `_distribution`: `collections.Counter()`
- `_keys`: `[]`
- `_nodes`: `{}`
- `_ring`: `{}`

These containers are the runtime storage exposed by `HashRing.distribution`, `HashRing._keys`, `HashRing.conf`/`HashRing.nodes`, and `HashRing.ring`/`HashRing.continuum`.

#### Method: `uhashring.ring_meta.MetaRing.hashi`

**Signature:**
```python
def hashi(self, key): ...
```

**Behavior:**
- Returns the result of the configured hash callable for `key`.
- With the built-in default, the callable converts the original object with `str(key).encode('utf-8')`, computes MD5, and returns the full hexadecimal digest interpreted as a base-16 integer.
- With a custom `hash_fn`, `hashi` passes the original `key` object through to that callable; it does not stringify or otherwise coerce the value before calling a custom function.

**Returns:**
- Default path: an `int` in the full MD5 digest space. The required default value is `MetaRing(None).hashi('test') == 12707736894140473154801792860916528374`.
- Custom path: the callable’s return value for direct `hashi` calls. For full ring construction and lookup, returned point values must still be mutually sortable/comparable because the ring maintains a sorted key list and uses ordered lookup.

### Component: Default meta ring point management

The meta runtime’s point-management surface is consumed by `HashRing` for construction, node addition, node removal, and `regenerate()`. It is intentionally additive: creating points for a set of nodes does not first clear `_ring`, `_keys`, or `_distribution`.

Behavioral contract:
- For each `(node_name, node_conf)` supplied for point creation, the runtime attempts exactly `node_conf['vnodes'] * node_conf['weight']` point insertions.
- Each point is generated by hashing a vnode label of the form `"{node_name}-{w}"`, where `w` ranges from `0` up to but not including `vnodes * weight`.
- `_distribution[node_name]` increments once per attempted vnode point.
- `_ring` maps hash position to node name. Because it is a mapping, a later insertion at an already-used hash position replaces the previous owner at that position; `size` and `get_points()` reflect unique hash positions, while `_distribution` reflects attempted point counts.
- After point insertion or removal, `_keys` is the sorted list of current `_ring` positions.

Node removal in default mode removes the node config and deletes that node’s generated positions from the current mapping. If the node is absent, removal raises `KeyError` with message text of the form:

```text
node '<name>' not found, available nodes: <keys>
```

For example, in Python 3 an empty runtime reports the available keys as `dict_keys([])`.

### Component: Interaction details visible through `HashRing`

- Empty default rings inherit the meta runtime’s empty state: `HashRing().ring == {}`, `HashRing().size == 0`, `HashRing().distribution == Counter()`, and lookup methods such as `get(key)` return `None`.
- `HashRing.get_key(key)` returns the same value as `HashRing.hashi(key)`, which is `uhashring.ring_meta.MetaRing.hashi` in default mode.
- `HashRing.regenerate()` delegates to the runtime’s point creation operation. In meta mode this operation is additive rather than a clean rebuild: existing points are not cleared first, repeated vnode labels overwrite the same `_ring` entries, and `_distribution` is incremented again for the attempted points. A compatible implementation must not treat meta-mode regeneration as a full reset unless it also preserves these observable consequences.
- The exact names `uhashring.ring_meta.MetaRing` and `uhashring.ring_meta.MetaRing.hashi` identify the default MD5 runtime and its hash provider for this ability; most user-facing access still goes through `HashRing`.

## Instance-oriented backend access

`uhashring` supports storing an application-owned backend object in each node configuration and resolving lookup keys directly to that object. This lets a `HashRing` act as a key-to-client dispatcher while preserving the same consistent-hash placement, node normalization, and mutation behavior used by the rest of the ring API.

### Component: public `HashRing` entry point for backend dispatch

**Import Path**: primary public form is `from uhashring import HashRing`; the defining class is also importable as `from uhashring.ring import HashRing`.

#### Class: `uhashring.ring.HashRing`

```python
class HashRing:
    def __init__(self, nodes=[], **kwargs): ...
```

For instance-oriented use, `nodes` is commonly a mapping of node names to configuration dictionaries containing an `instance` entry:

```python
HashRing({
    "node1": {"instance": client1, "hostname": "node1.fqdn", "port": 6379},
    "node2": {"instance": client2},
})
```

Each configured node is normalized to the shared node schema:

```python
{
    "hostname": nodename,
    "instance": None,
    "nodename": nodename,
    "port": None,
    "vnodes": <ring default>,
    "weight": 1,
}
```

Only these built-in keys are applied from a configuration dictionary. Unknown keys are ignored and do not appear in the stored node config returned by lookup APIs. The `instance` value may be any Python object; `uhashring` does not require or call a backend-specific interface for ordinary `HashRing` lookup.

### Component: lookup APIs that return attached instances

#### `HashRing.__getitem__`

```python
def __getitem__(self, key): ...
```

Returns the `instance` field from the node selected for `key` by the ring’s normal consistent-hash lookup rule. This is the API behind `ring[key]` syntax.

**Returns:**
- the exact stored backend object attached to the selected node;
- `None` when the ring has no nodes;
- `None` when the ring is non-empty but the selected node’s `instance` field is unset or `None`.

The return value is the stored instance itself, not the node name, ring position, or configuration dictionary.

#### `HashRing.get_node_instance`

```python
get_node_instance = __getitem__
```

Exact alias of `HashRing.__getitem__`; it has the same method object identity and the same behavior as `ring[key]`.

#### `HashRing.get`

```python
def get(self, key): ...
```

Returns the normalized stored configuration dictionary for the node selected for `key`, or `None` on an empty ring. The returned dictionary includes the `instance` field along with `hostname`, `nodename`, `port`, `vnodes`, and `weight`. It is the stored node config object used by the ring, not a backend wrapper or reduced copy.

Use `get(key)` when caller code needs both backend object and node metadata; use `ring[key]` or `get_node_instance(key)` when only the attached backend object is needed.

### Component: enumerating configured instances

#### `HashRing.get_instances`

```python
def get_instances(self): ...
```

Returns a `list` containing configured node `instance` values across the whole ring.

**Ordering and filtering contract:**
- Instances are collected by iterating the configured-node mapping in its current iteration order; this is configuration-map order, not ring-point order and not sorted node-name order.
- Nodes whose `instance` value is falsy are omitted. This excludes `None` and also excludes values such as `False`, `0`, and `""`.
- An empty ring, or a ring with no truthy attached instances, returns `[]`.

### Component: attaching or updating backend instances

#### `HashRing.__setitem__` / `HashRing.add_node`

```python
def __setitem__(self, nodename, conf={"weight": 1}): ...
add_node = __setitem__
```

Adds or overwrites a node configuration. For backend dispatch, pass a configuration dictionary containing `{"instance": backend}`; the same behavior is available through `ring[nodename] = conf` and `ring.add_node(nodename, conf)`.

**Parameters:**
- `nodename`: node identifier used as the key in the configured-node mapping.
- `conf`: either an integer weight or a configuration dictionary. For instance attachment, use the dictionary form.

**Behavior:**
- The supplied config is merged only into the known node schema listed above; unknown fields are ignored.
- The stored node config is updated immediately, so subsequent `get(key)`, `ring[key]`, `get_node_instance(key)`, and `get_instances()` observe the new `instance` when their selected/configured node matches.
- Changing only non-placement metadata such as `instance`, `hostname`, or `port` does not require the continuum to be regenerated when the placement-affecting fields remain unchanged.
- Placement changes are driven by `nodename`, `vnodes`, `weight`, or a changed computed weight from `weight_fn`; those changes affect the ring layout as in the general node lifecycle API.

Instance-oriented access therefore reuses normal `HashRing` selection: attaching a backend does not change which node a key maps to unless the node’s placement-affecting configuration changes.

## Memcache monkey patch integration

`uhashring` can integrate with `python-memcached` by patching `memcache.Client` so newly-created clients build a `HashRing` from their parsed server objects and use ring-ordered failover for server selection.

### Component: public entry point and package exports

**Import Path:** `from uhashring import monkey`
**Also supported:** `from uhashring import HashRing, monkey`; `from uhashring.monkey import patch_memcache`

The package root exports both `HashRing` and `monkey` in `uhashring.__all__`, so callers can import the monkey-patching module directly from `uhashring`. The `uhashring.monkey` module exports `patch_memcache`.

#### Function: `uhashring.monkey.patch_memcache`

**Signature:**
```python
def patch_memcache(): ...
```

**Returns:**
- `None`.

**Raises:**
- Propagates the import error raised while importing the `memcache` module at patch time. It does not catch or wrap that exception.

**Behavior:**
- Mutates the imported `memcache.Client` class globally.
- Preserves the class methods present at patch time as `memcache.Client._old_init` and `memcache.Client._old_get_server`.
- Replaces `memcache.Client.__init__` and `memcache.Client._get_server` with uhashring-aware behavior.
- The patch is intended to be called before constructing `memcache.Client` instances. Existing client instances are not retroactively initialized with a `uhashring` attribute; clients created after patching receive the new initialization and server-selection behavior.
- Repeated calls are not guarded for idempotence: each call re-captures whatever methods are currently installed on `memcache.Client`. Callers should treat repeated patching as unsupported rather than relying on wrapper stacking or de-duplication.

### Component: patched `memcache.Client` initialization

After patching, constructing a new `memcache.Client` first runs the preserved original initializer with the same `servers`, positional arguments, and keyword arguments. It then builds a `HashRing` from the parsed server objects stored on `self.servers`.

**Required memcache-side server object interface:** each object in `self.servers` must expose:
- `ip`: used as the ring node key and as the node `hostname` value.
- `port`: copied into the node config.
- `weight`: copied into the node config and used by `HashRing` weighting.
- `connect()`: called later by patched server selection.

**Ring construction contract:** for each parsed server object, the patched initializer creates a node configuration equivalent to:
```python
{
    "hostname": server.ip,
    "instance": server,
    "port": server.port,
    "weight": server.weight,
}
```
These node configs are stored in a mapping keyed by `server.ip`, and the client receives:
```python
self.uhashring = HashRing(nodes)
```
where `HashRing` is the package-root class exported by `uhashring`.

Because the ring key is only `server.ip`, multiple parsed memcache servers with the same IP address do not remain distinct ring nodes; later entries for the same IP overwrite earlier entries in the node mapping before the ring is constructed.

### Component: patched `memcache.Client._get_server` behavior

After patching, ordinary key selection is delegated to the per-client `self.uhashring` failover order.

**Effective call shape:**
```python
def memcache.Client._get_server(self, key): ...
```

**Parameters:**
- `key`: memcache key being routed.

**Returns:**
- For a connectable candidate: `(server_instance, key)`, where `server_instance` is the original memcache server object stored as the ring node `instance`.
- If no candidate connects after all retry rounds: `(None, None)`.
- If `key` is a `tuple`: returns the preserved original `_get_server(key)` result unchanged.

**Retry and ordering contract:**
- Tuple keys bypass `uhashring` completely for compatibility with `python-memcached` internals.
- For non-tuple keys, retrying is an outer loop over `self._SERVER_RETRIES`.
- Within each retry round, the method iterates `self.uhashring.range(key)` once, using `HashRing.range` defaults (`size=None`, `unique=True`). This means each physical ring node is yielded at most once per retry round, in the same clockwise order as the ring traversal API.
- For each yielded node config, exactly the stored `node["instance"]` object is used, and `node["instance"].connect()` determines whether that candidate is usable.
- The first truthy `connect()` result returns immediately as `(node["instance"], key)`.

### Component: dependency on `HashRing`

The memcache integration relies on these public `HashRing` behaviors already provided by the core ring API:
- `HashRing(nodes)` accepts a mapping of node names to node config dictionaries containing at least `hostname`, `instance`, `port`, and `weight`.
- `HashRing.range(key, size=None, unique=True)` yields node configuration dictionaries in failover order, with unique physical nodes by default.
- The stored `instance` value is returned unchanged in each yielded node config, allowing the patch to call the original memcache server object’s `connect()` method and return that object on success.

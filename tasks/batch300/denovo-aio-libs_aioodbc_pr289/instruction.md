Implement the Python repository from scratch in `/workspace/aioodbc` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`aioodbc` is an asynchronous Python database access library for applications that need to talk to ODBC data sources without blocking the `asyncio` event loop. It wraps the synchronous `pyodbc` driver behind an `async`/`await` interface, preserving the familiar pyodbc-style connection and cursor model while dispatching blocking ODBC work through executors. In practice, this makes the repository a Python API library rather than a CLI or service: users primarily interact with it by importing `aioodbc`, opening connections, executing SQL, and managing pooled sessions inside async application code.

The library centers on a small set of public entry points: `connect()` for one-off database sessions, `create_pool()` for reusable connection pools, and `dataSources()` for enumerating configured DSNs. From those entry points, applications work with async `Connection`, `Cursor`, and `Pool` objects that support transaction control, result fetching, async iteration, and context-manager patterns for automatic commit, rollback, release, and shutdown.

Major workflows include:
- **Async connection management** for opening ODBC sessions from DSN strings, configuring autocommit, timeouts, and post-connection setup hooks.
- **Query execution and result handling** through awaitable cursors that mirror pyodbc operations such as `execute`, `executemany`, `fetchone`, `fetchmany`, and `fetchall`.
- **Schema and driver introspection** via ODBC catalog APIs, including table and column discovery, key metadata, procedure metadata, type information, and connection `getinfo()` calls.
- **Connection pooling for asyncio workloads** with bounded pool sizes, recycling of stale idle connections, and orderly close/wait-closed shutdown behavior.
- **Structured async usage patterns** using `async with` on pools, connections, and cursors to keep database lifecycle management explicit and safe.

## Async ODBC connection setup

This ability opens an ODBC database session asynchronously from a DSN-style connection string while preserving the familiar `pyodbc.connect` option surface. The public setup API returns an awaitable/async-context-manager wrapper that initializes a `Connection` off the event-loop thread, supports custom executors and post-connect tuning hooks, and exposes the connected session state immediately after setup.

### Component: Public connection entrypoints

#### Function: `aioodbc.connection.connect`

**Import Path**: primary public form: `import aioodbc` then `await aioodbc.connect(...)`; module forms: `aioodbc.connection.connect(...)` after `import aioodbc`, or `from aioodbc.connection import connect`.

**Signature:**
```python
def connect(
    *,
    dsn,
    autocommit=False,
    ansi=False,
    timeout=0,
    loop=None,
    executor=None,
    echo=False,
    after_created=None,
    **kwargs,
)
```

**Parameters:**
- `dsn`: required ODBC connection string/value passed as the first argument to `pyodbc.connect`.
- `autocommit=False`: forwarded to `pyodbc.connect`; successful default connections expose `conn.autocommit == False`, while `autocommit=True` enables ODBC autocommit mode.
- `ansi=False`: forwarded to `pyodbc.connect` to control ANSI vs Unicode connection behavior.
- `timeout=0`: forwarded as pyodbc's login timeout; successful default connections expose `conn.timeout == 0`.
- `loop=None`: deprecated compatibility parameter. If not `None`, emit `DeprecationWarning` with the exact message `Explicit loop is deprecated, and has no effect.` The supplied loop is ignored; the connection object captures the current event loop internally with `asyncio.get_event_loop()`.
- `executor=None`: optional executor used for blocking ODBC work. The connected object preserves it as `_executor`, and setup/query work is dispatched through the captured loop's executor machinery.
- `echo=False`: stored on the returned connection as `conn.echo`; cursors created from the connection inherit the same echo flag.
- `after_created=None`: optional async unary callable. When provided, it is awaited after the raw pyodbc connection has been created and stored, and it receives that exact raw pyodbc connection object.
- `**kwargs`: arbitrary additional pyodbc connection keyword arguments forwarded unchanged to `pyodbc.connect` alongside the explicit options.

**Returns:**
- Not a raw `Connection` and not a plain coroutine object. `connect()` returns an object implementing the coroutine/awaitable protocol and async context-manager protocol.
- `await aioodbc.connect(...)` yields an initialized `aioodbc.connection.Connection`.
- `async with aioodbc.connect(...) as conn:` awaits setup in `__aenter__` and yields the initialized `Connection`.

**Context-manager behavior:**
On `async with` exit, the wrapper applies transaction-aware cleanup to the yielded connection: if the block exits with an exception, it awaits `conn.rollback()`; otherwise it awaits `conn.commit()` only when `not conn.autocommit`; after that transaction step completes, it awaits `conn.close()`.

**Raises / propagation:**
Connection setup errors are not translated by `connect()`. Exceptions raised by `pyodbc.connect(...)` propagate to the awaiter. If `after_created` raises while being awaited, that exception also propagates; the setup path does not wrap it in a different exception type.

### Component: Coroutine-level connection creation

#### Supporting coroutine: `aioodbc.connection._connect`

`aioodbc.connection._connect` is the coroutine-level setup path used by `aioodbc.connection.connect`. It is internal to the connection module rather than a package-root export, but it must provide the same observable initialization behavior as awaiting `connect()` without the outer awaitable/context-manager wrapper.

**Signature:**
```python
async def _connect(
    *,
    dsn,
    autocommit=False,
    ansi=False,
    timeout=0,
    executor=None,
    echo=False,
    after_created=None,
    **kwargs,
)
```

**Behavior and returns:**
- Returns a fully initialized `aioodbc.connection.Connection` object directly.
- Accepts the setup parameters used by `connect()` except for the deprecated `loop` argument; connection construction uses `loop=None` and the `Connection` captures the current loop internally.
- Runs the blocking `pyodbc.connect` call through the configured executor path, with `dsn`, `autocommit`, `ansi`, `timeout`, and all `**kwargs` forwarded.
- After successful raw connection creation, awaits `after_created(raw_connection)` when a hook is supplied.
- Propagates exceptions from `pyodbc.connect` and from `after_created` unchanged.

### Component: Post-setup `Connection` state

Awaiting `aioodbc.connect(...)` or `aioodbc.connection._connect(...)` yields an `aioodbc.connection.Connection` representing the live pyodbc session. Full lifecycle methods are documented separately; for setup compatibility, the following state is available immediately after successful connection:

- `_conn` holds the raw pyodbc connection object. The `after_created` hook receives this exact object, so identity comparisons with `connection._conn` must succeed after setup.
- `_executor` is the executor object supplied to `connect()` / `_connect()`, or `None` when the default loop executor is used.
- `closed` is `False` while `_conn` is present and becomes `True` after the connection is closed.
- `autocommit` proxies the raw connection's autocommit state.
- `timeout` proxies the raw connection's timeout value.
- `echo` returns the echo flag supplied at setup time.
- `loop` returns the event loop captured via `asyncio.get_event_loop()` during connection object construction.

The hook and executor options are intended for session initialization and non-blocking operation: use `after_created` for raw pyodbc configuration such as encoding/decoding setup, and use `executor` when database work should run in a dedicated thread pool instead of the loop's default executor.

## Connection lifecycle and transaction control

`aioodbc.connection.Connection` manages an already-open or opening ODBC session: it exposes async cursor creation, one-off statement execution, transaction boundaries, session-state properties, explicit close, and leak cleanup for unclosed resources.

### Component: Public connection object

#### Class: `aioodbc.connection.Connection`

**Import Path**: Primary tested/public forms are `import aioodbc` then `aioodbc.connection.Connection`, `aioodbc.Connection`, or `from aioodbc import Connection`; the defining module also supports `from aioodbc.connection import Connection`.

**Signature:**
```python
class Connection:
    def __init__(
        self,
        *,
        dsn,
        autocommit: bool = False,
        ansi=None,
        timeout: int = 0,
        executor=None,
        echo: bool = False,
        loop=None,
        after_created=None,
        **kwargs,
    ) -> None: ...
```

`Connection` wraps a raw `pyodbc.Connection`. Blocking driver operations are exposed as awaitable operations so callers use `await conn.close()`, `await conn.commit()`, `await conn.rollback()`, etc. Applications normally obtain connected instances through `aioodbc.connect(...)`; a newly constructed but not-yet-connected instance has no raw connection and therefore reports closed until connection setup completes.

**Construction and state contracts:**
- Passing `loop` is deprecated; if it is not `None`, emit `DeprecationWarning` with the exact message `"Explicit loop is deprecated, and has no effect."`. The supplied loop is ignored.
- `aioodbc.connection.Connection.loop`: read-only property returning the event loop resolved internally with `asyncio.get_event_loop()` at construction time.
- `aioodbc.connection.Connection.closed`: read-only boolean; `True` when no raw pyodbc connection is attached, `False` after successful connection setup until close/finalization detaches it.
- `aioodbc.connection.Connection.autocommit`: read-only proxy to the raw connection’s `autocommit` flag. It is meaningful only while connected.
- `aioodbc.connection.Connection.timeout`: read-only proxy to the raw connection’s `timeout` value; the default connected value is `0` unless configured otherwise.
- `aioodbc.connection.Connection.echo`: read-only boolean copied from construction and inherited by cursors created from this connection.
- `last_usage`: read-only float timestamp from the connection’s event-loop monotonic clock. It is initialized at construction and refreshed whenever a raw cursor is successfully created through `Connection.cursor()`; pool recycling relies on this value.

### Component: Lifecycle and transaction methods

The following methods are part of `aioodbc.connection.Connection` and should be awaitable in normal use.

```python
def aioodbc.connection.Connection.cursor(self): ...
async def aioodbc.connection.Connection.close(self): ...
def aioodbc.connection.Connection.commit(self): ...
def aioodbc.connection.Connection.rollback(self): ...
async def aioodbc.connection.Connection.__aenter__(self) -> "Connection": ...
async def aioodbc.connection.Connection.__aexit__(self, exc_type, exc_val, exc_tb): ...
```

- `aioodbc.connection.Connection.cursor()` returns an awaitable async context manager. Awaiting it yields a new `aioodbc.cursor.Cursor` wrapping a newly allocated raw pyodbc cursor, with `connection` set to this `Connection` and `echo` copied from `Connection.echo`. Creating the cursor refreshes `last_usage`.
- When `async with conn.cursor() as cur:` is used, the returned context manager is transaction-aware: on exception it awaits rollback on the cursor/connection transaction; on successful exit it commits only when `cur.autocommit` is false; it always closes the cursor object afterward. Simply doing `cur = await conn.cursor()` does not add this automatic exit behavior.
- `aioodbc.connection.Connection.close()` is idempotent. If already closed, it returns `None` without error. Otherwise it awaits the raw connection’s close operation, marks the wrapper closed by detaching the raw connection, and returns the raw close result.
- `aioodbc.connection.Connection.commit()` returns an awaitable that commits pending work on the underlying connection.
- `aioodbc.connection.Connection.rollback()` returns an awaitable that rolls back pending work on the underlying connection.
- Direct `async with conn:` uses `Connection.__aenter__`/`Connection.__aexit__`: enter returns `self`, and exit only awaits `conn.close()`. It does not implicitly commit or roll back. The transaction-aware connection-scope behavior belongs to `async with aioodbc.connect(...) as conn:`, where normal exit commits when `not conn.autocommit`, exceptional exit rolls back, and both paths close the connection.

### Component: Convenience execution and connection helpers

```python
async def aioodbc.connection.Connection.execute(self, sql, *args): ...
def aioodbc.connection.Connection.getinfo(self, type_): ...
def aioodbc.connection.Connection.add_output_converter(self, sqltype, func): ...
def aioodbc.connection.Connection.clear_output_converters(self): ...
def set_attr(self, attr_id, value): ...
```

- `aioodbc.connection.Connection.execute(sql, *args)` is a convenience method for one-off statements. It executes through the raw connection, allocates a fresh wrapped `aioodbc.cursor.Cursor`, sets that cursor’s owning connection to this `Connection`, copies `echo`, and returns the wrapper cursor already associated with the executed statement. It should not return a raw pyodbc cursor.
- If `execute()` catches a `pyodbc.Error`, it must close the connection before re-raising the original exception only when the error has at least two `args` and either: the SQLSTATE is exactly `"08S01"`, or the SQLSTATE is exactly `"HY000"` and the message starts with `"[HY000] server closed the connection unexpectedly"`.
- `aioodbc.connection.Connection.getinfo(type_)` returns an awaitable resolving to the raw connection’s `SQLGetInfo` result for the integer `pyodbc.SQL_*` info type.
- `aioodbc.connection.Connection.add_output_converter(sqltype, func)` returns an awaitable that registers a pyodbc output converter for the integer SQL type. The converter receives the raw value, including `None` for SQL NULL, and returns the converted value used by later fetches.
- `aioodbc.connection.Connection.clear_output_converters()` returns an awaitable that removes all output converters registered on the connection.
- `set_attr(attr_id, value)` is an additional public awaitable proxy for setting integer ODBC connection attributes through the raw pyodbc connection.

### Component: Leak cleanup and finalization

If a `Connection` object is garbage-collected while still open, it performs emergency cleanup: close the raw connection synchronously, mark the wrapper closed, emit a `ResourceWarning` whose text begins with `Unclosed connection `, and notify the stored loop’s exception handler. The exception-handler context must include at least:

```python
{"connection": self, "message": "Unclosed connection"}
```

If the event loop was in debug mode when the connection was constructed, the context also includes a `"source_traceback"` entry; otherwise that key is absent. This cleanup is a safety net only—normal code should call `await conn.close()` or use the supported async context managers.

## Asynchronous cursor operations

`aioodbc` provides an awaitable, pyodbc-style cursor API for executing statements, fetching rows, inspecting result metadata, and controlling cursor-scoped transactions without blocking the `asyncio` event loop.

### Component: `aioodbc.cursor.Cursor`

**Import Path**: `from aioodbc.cursor import Cursor`

`aioodbc.cursor.Cursor` wraps a live pyodbc cursor and its owning connection. Cursor instances are normally obtained with `await conn.cursor()` or `async with conn.cursor() as cur:` rather than constructed directly.

**Signature:**
```python
class Cursor:
    def __init__(self, pyodbc_cursor, connection, echo=False): ...
```

#### State and metadata properties

- **`aioodbc.cursor.Cursor.connection`**: read-only reference to the owning connection object while open; becomes `None` after close.
- **`aioodbc.cursor.Cursor.echo`**: read-only boolean copied from the owning connection. When true, `aioodbc.cursor.Cursor.execute` logs SQL through the package logger.
- **`aioodbc.cursor.Cursor.autocommit`**: read-only proxy to the owning connection’s `autocommit` value.
- **`aioodbc.cursor.Cursor.closed`**: read-only boolean; `True` when the cursor has detached from its connection.
- **`aioodbc.cursor.Cursor.rowcount`**: read-only proxy to the underlying pyodbc cursor’s `rowcount`; initial/unknown values are `-1`, and driver behavior after `SELECT` may vary.
- **`aioodbc.cursor.Cursor.description`**: direct, unchanged exposure of the underlying pyodbc cursor’s `description`. It is `None` before a row-returning statement or for operations without rows; otherwise it is DB-API-style 7-item column tuples `(name, type_code, display_size, internal_size, precision, scale, null_ok)` with driver-specific values.
- **`aioodbc.cursor.Cursor.arraysize`**: read/write proxy to the underlying cursor’s fetch batch size. Default is `1`; `aioodbc.cursor.Cursor.fetchmany` uses this value when called with `size=0` or no size.

### Component: statement execution and fetching

Blocking pyodbc calls are run through the owning connection’s executor. For delegated pyodbc operations, pyodbc exceptions normally propagate unchanged; if a `pyodbc.Error` indicates the server closed the connection (`"08S01"`, or `"HY000"` with message prefix `"[HY000] server closed the connection unexpectedly"`), the owning connection is closed before the original exception is re-raised.

**`aioodbc.cursor.Cursor.execute`**
```python
async def execute(self, sql, *params) -> Cursor: ...
```
Executes `sql` with optional parameter markers. Parameters may be supplied as one sequence or as individual positional values, following pyodbc/DB-API conventions. On success it returns `self`. If called after the cursor is closed, it raises `pyodbc.OperationalError` with message `"Cursor is closed."`.

**`aioodbc.cursor.Cursor.executemany`**
```python
def executemany(self, sql, *params): ...
```
Returns an awaitable for the underlying pyodbc `executemany` call, typically used as `await cur.executemany(sql, params)`. It does not return the aioodbc `Cursor` wrapper or replace the current cursor object.

**Fetch methods**
```python
def fetchone(self): ...
def fetchmany(self, size=0): ...
def fetchall(self): ...
```
- `aioodbc.cursor.Cursor.fetchone` returns an awaitable resolving to the next row or `None` at end of result set.
- `aioodbc.cursor.Cursor.fetchmany` returns an awaitable resolving to a list of up to `size` rows; falsy `size` means use `arraysize`.
- `aioodbc.cursor.Cursor.fetchall` returns an awaitable resolving to a list of all remaining rows.

The cursor is an async iterator: `__aiter__` returns the cursor, and `__anext__` awaits `fetchone()` until it returns `None`, then raises `StopAsyncIteration`.

### Component: cursor lifecycle, transaction methods, and context use

**`aioodbc.cursor.Cursor.close`**
```python
async def close(self) -> None: ...
```
Closes the underlying pyodbc cursor and marks the wrapper closed by removing its connection reference. It is idempotent.

**`aioodbc.cursor.Cursor.commit` / `aioodbc.cursor.Cursor.rollback`**
```python
def commit(self): ...
def rollback(self): ...
```
Both return awaitables for the underlying pyodbc cursor transaction method. `commit()` commits pending work for the cursor’s connection; `aioodbc.cursor.Cursor.rollback` rolls back pending work and is used for cursor-context exception exits.

**DB-API compatibility no-ops**
```python
async def setinputsizes(self, *args, **kwargs) -> None: ...
async def setoutputsize(self, *args, **kwargs) -> None: ...
```
`aioodbc.cursor.Cursor.setinputsizes` and `aioodbc.cursor.Cursor.setoutputsize` always return `None`.

`Cursor` also supports direct async context management: `async with cur:` returns the same cursor and closes it on exit. Separately, `Connection.cursor()` returns an awaitable/context-manager wrapper around a `Cursor`; on wrapper exit it calls `rollback()` on exceptions, otherwise `commit()` when `not cur.autocommit`, and then `close()`.

### Component: cursor metadata and additional pyodbc-style operations

These methods return awaitables that prepare a result set on the same cursor; consume rows afterward with `fetchone`, `fetchmany`, or `fetchall`.

```python
def tables(self, **kw): ...
def columns(self, **kw): ...
def primaryKeys(self, table, catalog=None, schema=None): ...
def foreignKeys(self, *a, **kw): ...
def getTypeInfo(self, sql_type): ...
def procedures(self, *a, **kw): ...
def procedureColumns(self, *a, **kw): ...
```
- `aioodbc.cursor.Cursor.tables` accepts pyodbc table filters such as `table`, `catalog`, `schema`, and `tableType`.
- `aioodbc.cursor.Cursor.columns` accepts filters such as `table`, `catalog`, `schema`, and `column`.
- `aioodbc.cursor.Cursor.primaryKeys`, `aioodbc.cursor.Cursor.foreignKeys`, `aioodbc.cursor.Cursor.getTypeInfo`, `aioodbc.cursor.Cursor.procedures`, and `aioodbc.cursor.Cursor.procedureColumns` are thin async pass-throughs to the corresponding pyodbc catalog APIs; unsupported metadata may yield empty result sets depending on the driver.

Other public cursor methods in the same surface include `nextset`, `statistics`, `rowIdColumns`, `rowVerColumns`, and `skip`, each returning an awaitable for the corresponding pyodbc cursor operation. `callproc(procname, args=())` is present but raises `NotImplementedError`.

## ODBC metadata and schema introspection

`aioodbc` exposes ODBC catalog discovery through `Cursor` methods and driver-capability lookup through `Connection.getinfo`, keeping pyodbc result sets available from async code without changing their row shapes.

### Component: Cursor-based catalog discovery

**Import Path**: `from aioodbc.cursor import Cursor`

#### Class: `aioodbc.cursor.Cursor`

The metadata methods below are public `Cursor` methods. They are regular methods returning awaitables/futures, not `async def` methods returning rows directly. Await the method to issue the ODBC catalog call, then fetch rows from the same cursor with `fetchone()`, `fetchmany()`, or `fetchall()`.

**Shared behavior for all cursor metadata methods:**
- `aioodbc` does not normalize, reshape, coerce, or post-process catalog rows; fetched rows are the raw pyodbc/driver result rows.
- If the cursor is already closed, the operation raises `pyodbc.OperationalError` with the exact message `"Cursor is closed."` before dispatching to pyodbc.
- If pyodbc raises an error that indicates the connection was closed by the driver/server, the owning connection is closed and the original `pyodbc.Error` is re-raised.
- Driver-specific empty result sets are exposed unchanged as `[]` from `fetchall()`.

#### Table and column listing

**Signatures:**
```python
def Cursor.tables(self, **kw)
def Cursor.columns(self, **kw)
```

`tables` forwards keyword filters unchanged to `pyodbc.Cursor.tables`; documented filter names include `table`, `catalog`, `schema`, and `tableType`. `columns` forwards keyword filters unchanged to `pyodbc.Cursor.columns`; documented filter names include `table`, `catalog`, `schema`, and `column`.

For SQLite compatibility, a table named `t1` is exposed by `tables()` as the standard five-field table row `(None, None, "t1", "TABLE", None)`. For a SQLite table with columns `n INT` and `v VARCHAR(10)`, `columns()` exposes two raw 18-field ODBC column rows; callers should rely on driver order and values being preserved rather than wrapped into custom objects.

#### Indexes, keys, and special identifier/version columns

**Signatures:**
```python
def Cursor.statistics(self, catalog=None, schema=None, unique=False, quick=True)
def Cursor.rowIdColumns(self, table, catalog=None, schema=None, nullable=True)
def Cursor.rowVerColumns(self, table, catalog=None, schema=None, nullable=True)
def Cursor.primaryKeys(self, table, catalog=None, schema=None)
def Cursor.foreignKeys(self, *a, **kw)
```

These are part of the public `Cursor` catalog surface and return awaitables like the other cursor wrappers. Preserve the repository signatures exactly, including the unusual `statistics` signature with no `table` parameter. `statistics` forwards `catalog`, `schema`, `unique`, and `quick` as keyword arguments to the underlying statistics call. `rowIdColumns` and `rowVerColumns` require `table` and forward `catalog`, `schema`, and `nullable` as keyword arguments. `primaryKeys` requires `table` and forwards optional `catalog` and `schema`. `foreignKeys` is a pyodbc-style pass-through: positional arguments and keyword arguments are forwarded unchanged and in order.

On SQLite, unsupported key metadata may be an empty result set; for example `primaryKeys("t1", "t1", "t1")` and `foreignKeys("t1")` can both be followed by `fetchall()` returning `[]`.

#### Type and procedure metadata

**Signatures:**
```python
def Cursor.getTypeInfo(self, sql_type)
def Cursor.procedures(self, *a, **kw)
def Cursor.procedureColumns(self, *a, **kw)
```

`getTypeInfo` wraps `SQLGetTypeInfo` for one required `sql_type` argument, such as `pyodbc.SQL_CHAR`; this repository wrapper does not make that argument optional. `procedures` and `procedureColumns` are pyodbc-style pass-through wrappers and must preserve positional and keyword arguments unchanged.

Rows are driver-provided. For SQLite, `getTypeInfo(pyodbc.SQL_CHAR)` exposes a single row equivalent to:
```python
("char", 1, 255, "'", "'", "length", 1, 0, 3, None, 0, 0, "char", None, None, 1, 0, None, None)
```
SQLite procedure metadata is exposed as unsupported/empty: `procedures()` and `procedureColumns()` can be followed by `fetchall()` returning `[]`.

#### Multiple result sets

**Signature:**
```python
def Cursor.nextset(self)
```

`nextset` is a direct awaitable wrapper over pyodbc `nextset()`. It skips to the next available result set, discarding unread rows from the current set. The awaited result is the driver result: `None` when there are no more result sets, otherwise a truthy value, after which subsequent fetches read from the new result set. It has no aioodbc-specific state semantics beyond the shared cursor dispatch and error behavior above.

### Component: Connection-level driver information

**Import Path**: `from aioodbc.connection import Connection`
**Alternative public access**: `import aioodbc` then use `aioodbc.Connection` for the class re-export.

#### Method: `aioodbc.connection.Connection.getinfo`

**Signature:**
```python
def Connection.getinfo(self, type_)
```

**Parameters:**
- `type_` (`int`): a pyodbc `SQL_*` information constant, for example `pyodbc.SQL_CREATE_TABLE`.

**Returns:**
An awaitable resolving to the raw value returned by `pyodbc.Connection.getinfo(type_)`. The value is not transformed by `aioodbc`; for capability constants it is commonly a backend-specific integer bitmask/value.

**Behavior:**
`getinfo` is the connection-scoped introspection API and does not use a cursor. It follows the same executor-backed awaitable pattern as other connection operations, so callers use it as `data = await conn.getinfo(pyodbc.SQL_CREATE_TABLE)`.

## Connection pooling

`aioodbc` provides an asyncio-friendly pool of reusable `Connection` objects. A pool can eagerly create a minimum number of ODBC sessions, grow lazily up to a maximum size, track checked-out versus free sessions, and return connections through either explicit `release()` calls or `async with pool.acquire()`.

### Component: Public pool entry points

#### Function: `aioodbc.pool.create_pool`

**Import Path**: primary public forms are `import aioodbc; aioodbc.create_pool(...)` and `from aioodbc import create_pool`; module-level forms `import aioodbc; aioodbc.pool.create_pool(...)` and `from aioodbc.pool import create_pool` are also supported.

**Signature:**
```python
def create_pool(
    minsize=10,
    maxsize=10,
    echo=False,
    loop=None,
    pool_recycle=-1,
    **kwargs,
)
```

**Behavior:**
- Returns an awaitable async context-manager object, not a `Pool` immediately. `await aioodbc.pool.create_pool(...)` yields an `aioodbc.pool.Pool`; `async with aioodbc.create_pool(...) as pool:` closes and waits for the pool on exit.
- `minsize` is the initial/minimum free capacity target; default is `10`. If `minsize > 0`, the pool is prefilled before the awaited creation result is returned. With `minsize=0`, the pool starts with `size == 0` and opens its first connection on acquisition.
- `maxsize` is the maximum number of free, checked-out, and currently-opening connections; default is `10`.
- `echo` is stored on the pool and passed to connections opened by the pool.
- `pool_recycle=-1` disables idle-age recycling; non-negative values allow stale free connections to be replaced based on connection `last_usage` age.
- `**kwargs` are passed to the connection creation API for each new pooled connection, including `dsn`, `executor`, `autocommit`, and other connection options.

**Warnings and errors:**
- If `loop` is not `None`, emit `DeprecationWarning` with exact text: `"Explicit loop is deprecated, and has no effect."`
- Awaiting the returned creation object raises `ValueError("minsize should be zero or greater")` when `minsize < 0`.
- Awaiting the returned creation object raises `ValueError("maxsize should be not less than minsize")` when `maxsize < minsize`.

#### Coroutine: `aioodbc.pool._create_pool`

**Import Path**: `from aioodbc.pool import _create_pool`

**Signature:**
```python
async def _create_pool(
    minsize=10,
    maxsize=10,
    echo=False,
    pool_recycle=-1,
    **kwargs,
)
```

`aioodbc.pool._create_pool` is a directly importable coroutine used by the public wrapper. It returns a `Pool` directly rather than an awaitable/context-manager wrapper. It has the same pool sizing validation as `Pool` construction and returns only after the initial `minsize` connections have been opened when `minsize > 0`.

### Component: `aioodbc.pool.Pool` state model

#### Class: `aioodbc.pool.Pool`

**Import Path**: primary public forms are `from aioodbc import Pool` and `from aioodbc.pool import Pool`; `import aioodbc; aioodbc.pool.Pool` is also supported.

**Signature:**
```python
class Pool(asyncio.AbstractServer):
    def __init__(self, minsize, maxsize, echo, pool_recycle, loop=None, **kwargs)
```

`aioodbc.pool.Pool` owns the pooled connections and records which ones are free, checked out, or being opened.

**Constructor warnings and errors:**
- Raises `ValueError("minsize should be zero or greater")` if `minsize < 0`.
- Raises `ValueError("maxsize should be not less than minsize")` if `maxsize < minsize`.
- If `loop` is not `None`, emits `DeprecationWarning` with exact text: `"Explicit loop is deprecated, and has no effect."`; the running/default event loop is still used internally.

**Properties:**
- `aioodbc.pool.Pool.minsize`: configured minimum size.
- `aioodbc.pool.Pool.maxsize`: configured maximum size.
- `aioodbc.pool.Pool.echo`: pool-wide echo flag; acquired connections created by the pool expose the same echo setting.
- `aioodbc.pool.Pool.freesize`: number of currently idle/free connections.
- `aioodbc.pool.Pool.size`: total number of free connections, checked-out connections, and connections currently being opened.
- `aioodbc.pool.Pool.closed`: `False` for a newly created pool and remains `False` after `close()` starts shutdown; it becomes `True` only after `wait_closed()` completes.

A default created pool has `minsize == maxsize == size == freesize == 10` and `echo == False`. A pool created with `minsize=0` has `size == freesize == 0` until the first acquisition.

### Component: Acquire and release workflow

#### Method: `aioodbc.pool.Pool.acquire`

**Signature:**
```python
def acquire(self)
```

`aioodbc.pool.Pool.acquire` is a regular method returning an object that supports both `await` and async context management. `conn = await pool.acquire()` yields a pooled `Connection` that must be returned with `await pool.release(conn)`. `async with pool.acquire() as conn:` releases the connection automatically on block exit; it does not itself commit, roll back, or close the connection as a transaction boundary.

**Behavior:**
- If a free connection is available, acquisition returns the oldest released free connection first.
- If no free connection is available and `Pool.size < Pool.maxsize`, the pool opens one new connection and checks it out.
- If the pool is already at `maxsize`, acquisition waits until a connection is released or capacity otherwise becomes available.
- After `Pool.close()` has started shutdown, awaiting `Pool.acquire()` raises `RuntimeError("Cannot acquire connection after closing pool")`.

#### Method: `aioodbc.pool.Pool.release`

**Signature:**
```python
async def release(self, conn)
```

Returns a checked-out connection to its owning pool.

**Behavior:**
- `conn` must be a connection currently acquired from this pool; otherwise the method fails with an assertion error.
- Releasing an open connection during normal operation appends it to the free pool and wakes pending acquirers.
- Releasing an already closed acquired connection removes it from the checked-out set, does not close it again, and does not add it to the free pool; consequently `freesize` is unchanged and `size` decreases by one.
- If shutdown has started, releasing a still-open connection closes it instead of returning it to the free pool, then wakes waiters.

### Component: Clearing and shutdown

#### Method: `aioodbc.pool.Pool.clear`

**Signature:**
```python
async def clear(self)
```

Closes all currently free connections and removes them from the pool. Checked-out connections are not affected. After `clear()`, `aioodbc.pool.Pool.freesize` is `0`, and later acquisitions refill or grow the pool according to the normal `minsize`/`maxsize` rules.

#### Method: `aioodbc.pool.Pool.close`

**Signature:**
```python
def close(self)
```

Starts pool shutdown. It is idempotent and does not wait for checked-out connections. Calling `close()` prevents future acquisition but does not set `aioodbc.pool.Pool.closed` to `True`; the pool is only fully closed after `wait_closed()` finishes.

#### Method: `aioodbc.pool.Pool.wait_closed`

**Signature:**
```python
async def wait_closed(self)
```

Completes shutdown.

**Raises:**
- `RuntimeError(".wait_closed() should be called after .close()")` if called before `close()` has started shutdown.

**Behavior:**
- If the pool is already fully closed, it returns immediately.
- It first closes and removes all free connections.
- It then waits until no connections remain checked out and no connection creation is still counted in pool size.
- Only after the pool has drained does `aioodbc.pool.Pool.closed` become `True`.

`Pool` itself is an async context manager: `__aenter__` returns the pool, and `__aexit__` calls `close()` followed by `await wait_closed()`.

### Component: Recycling summary

When `pool_recycle` is greater than or equal to zero, free connections whose idle age exceeds that threshold are discarded before reuse and replaced on demand. The age comparison depends on each `Connection` exposing a `last_usage` timestamp that is updated by the connection layer. With the default `pool_recycle=-1`, this recycling check is disabled.

## Pool recycling and shutdown

`aioodbc` maintains pooled connection health by applying an idle-time recycling policy to free connections and by providing an orderly shutdown path that rejects new work, closes idle sessions, and drains checked-out sessions before the pool becomes fully closed.

### Component: Public pool entry points and recycling option

**Import Path**: `import aioodbc` and call `aioodbc.create_pool(...)` / use `aioodbc.Pool`; also supported as `from aioodbc import create_pool, Pool` and `from aioodbc.pool import create_pool, Pool`.

#### Function: `create_pool`

**Signature:**
```python
def create_pool(
    minsize=10,
    maxsize=10,
    echo=False,
    loop=None,
    pool_recycle=-1,
    **kwargs,
)
```

**Description:**
Returns an awaitable async context manager that resolves to a `Pool`. `pool_recycle` configures the maximum idle age, in seconds, for free pooled connections. The default `-1` disables age-based recycling.

**Parameters:**
- `minsize`: minimum number of free connections to create during initial pool creation. Default `10`.
- `maxsize`: maximum total pool capacity. Default `10`.
- `echo`: passed to newly created connections. Default `False`.
- `loop`: deprecated compatibility parameter. When not `None`, emit `DeprecationWarning` with exact text `Explicit loop is deprecated, and has no effect.` and ignore the value.
- `pool_recycle`: idle-age threshold for recycling free connections. Values greater than or equal to `0` enable recycling; `-1` disables it.
- `**kwargs`: forwarded to the connection factory for each new pooled connection, such as `dsn`, `executor`, `autocommit`, and other connection options.

**Raises:**
- `ValueError("minsize should be zero or greater")` when `minsize < 0`.
- `ValueError("maxsize should be not less than minsize")` when `maxsize < minsize`.

**Context-manager behavior:**
`async with aioodbc.create_pool(...) as pool:` yields the created `Pool`; on exit it calls `pool.close()` and then awaits `pool.wait_closed()`.

### Component: `Pool` recycling contract

#### Class: `Pool`

**Signature:**
```python
class Pool(asyncio.AbstractServer):
    def __init__(self, minsize, maxsize, echo, pool_recycle, loop=None, **kwargs): ...
```

Direct construction validates the same size constraints as `create_pool`. Passing a non-`None` `loop` emits `DeprecationWarning` with exact text `Explicit loop is deprecated, and has no effect.`

**Relevant properties:**
- `Pool.minsize`: configured minimum size.
- `Pool.maxsize`: configured maximum size.
- `Pool.echo`: pool-wide echo flag used for newly opened connections.
- `Pool.freesize`: number of currently idle/free pooled connections.
- `Pool.size`: total number of free, checked-out, and currently opening connections.
- `Pool.closed`: `False` while usable or merely closing; becomes `True` only after `wait_closed()` completes.

#### Method: `Pool.acquire`

**Signature:**
```python
def acquire(self)
```

**Returns:**
An awaitable async context manager. `conn = await pool.acquire()` yields a pooled `Connection` that must be returned with `await pool.release(conn)`. `async with pool.acquire() as conn:` automatically releases the connection on block exit.

**Raises:**
- `RuntimeError("Cannot acquire connection after closing pool")` if shutdown has started.

**Recycling behavior:**
Before a free connection is reused during acquisition or pool filling, the pool checks free connections against the `pool_recycle` policy. Recycling is based on the connection’s `last_usage` timestamp maintained by the connection layer, not on creation time. A released connection can remain in the free pool until the next acquisition/fill pass; there is no background recycling task.

When a free connection’s idle age is greater than `pool_recycle`, the pool closes and discards it instead of handing it out. If closing such a stale free connection raises `pyodbc.ProgrammingError`, acquisition/fill cleanup suppresses that exception, logs a warning, and still removes the stale connection. If recycling removes the only available free connection and capacity allows, acquisition opens a replacement connection. With `pool_recycle=3`, a connection idle for longer than three seconds is not reused on the next acquisition; a different `Connection` object is returned.

### Component: Clearing and release behavior

#### Method: `Pool.clear`

**Signature:**
```python
async def clear(self)
```

Closes all currently free connections and removes them from the pool. It does not affect checked-out connections, does not change `minsize`, and does not eagerly recreate replacement connections; after it completes, `Pool.freesize == 0` until later acquisition/fill activity opens more connections.

#### Method: `Pool.release`

**Signature:**
```python
async def release(self, conn)
```

Returns a checked-out connection to the pool or disposes of it according to its state and the pool shutdown state.

**Behavior:**
- `conn` must be one of the connections currently acquired from this pool; otherwise the method fails with `AssertionError`.
- If `conn.closed` is already true, the pool forgets it and does not re-queue it. This reduces `Pool.size`.
- If the pool is closing and `conn` is still open, `release()` closes it instead of returning it to the free queue.
- During normal operation, an open released connection becomes free again and may be acquired later.

### Component: Orderly shutdown

#### Method: `Pool.close`

**Signature:**
```python
def close(self)
```

Starts shutdown. It is idempotent. Calling `close()` marks the pool as closing so future acquisitions fail, but it does not wait for checked-out connections and does not make `Pool.closed` true by itself.

#### Method: `Pool.wait_closed`

**Signature:**
```python
async def wait_closed(self)
```

Completes shutdown after `close()` has been called.

**Raises:**
- `RuntimeError(".wait_closed() should be called after .close()")` if called before `close()`.

**Behavior:**
- If the pool is already fully closed, returns immediately.
- Closes and removes all currently free connections first.
- Then waits until no connections remain checked out or in the process of being opened.
- Sets `Pool.closed` to `True` only after that drain completes.
- If a connection remains checked out, `wait_closed()` remains pending until that connection is closed/released or released back to the closing pool.

#### Pool async context manager

**Signature:**
```python
async def Pool.__aenter__(self)
async def Pool.__aexit__(self, exc_type, exc_val, exc_tb)
```

`async with pool:` returns the pool itself on entry. On exit, it starts shutdown with `close()` and awaits `wait_closed()`. The pool remains `closed == False` inside the block and becomes `closed == True` after the exit sequence finishes.

## Async context manager workflows

`aioodbc` supports structured `async with` usage for pool creation, pooled acquisition, connection scopes, and cursor scopes. The key contract is that several factory-style methods return wrapper objects that are both awaitable and async context managers; awaiting them yields the underlying object without automatic cleanup, while using `async with` adds the documented exit behavior.

### Component: Public factory context managers

#### Function: `aioodbc.create_pool` / `aioodbc.pool.create_pool`

**Import Path**: `import aioodbc; aioodbc.create_pool(...)` or `from aioodbc.pool import create_pool`

**Signature:**
```python
def create_pool(minsize=10, maxsize=10, echo=False, loop=None, pool_recycle=-1, **kwargs)
```

**Behavior:**
- Returns an awaitable async-context-manager wrapper, not a raw `Pool` immediately.
- `pool = await aioodbc.create_pool(...)` yields an `aioodbc.pool.Pool`. In this form, the caller must later shut the pool down with `pool.close()` and `await pool.wait_closed()`.
- `async with aioodbc.create_pool(...) as pool:` also yields a `Pool`. On context exit, the pool is closed and `wait_closed()` is awaited; after exit, `pool.closed` is `True`.
- The context-manager cleanup does not suppress exceptions raised inside the block.
- If `loop` is not `None`, emit `DeprecationWarning` with the exact message `"Explicit loop is deprecated, and has no effect."`

#### Function: `aioodbc.connect` / `aioodbc.connection.connect`

**Import Path**: `import aioodbc; aioodbc.connect(...)` or `from aioodbc.connection import connect`

**Signature:**
```python
def connect(
    *,
    dsn,
    autocommit=False,
    ansi=False,
    timeout=0,
    loop=None,
    executor=None,
    echo=False,
    after_created=None,
    **kwargs,
)
```

**Behavior:**
- Returns an awaitable async-context-manager wrapper around opening a `Connection`.
- `conn = await aioodbc.connect(...)` yields an `aioodbc.connection.Connection`. In this form there is no automatic commit, rollback, or close; the caller owns later transaction control and `await conn.close()`.
- `async with aioodbc.connect(...) as conn:` yields a `Connection` and applies transaction-aware cleanup on exit:
  - if the block exits with an exception, `rollback()` is awaited;
  - otherwise, `commit()` is awaited only when `not conn.autocommit`;
  - after the transaction step, `close()` is awaited.
- Exceptions raised inside the block are not suppressed by the context manager.
- If `loop` is not `None`, emit `DeprecationWarning` with the exact message `"Explicit loop is deprecated, and has no effect."`

### Component: Pool and pooled-connection scopes

#### Class: `aioodbc.pool.Pool`

**Import Path**: `from aioodbc.pool import Pool`; also re-exported as `from aioodbc import Pool`

`Pool` owns reusable `Connection` objects and can be used directly as an async context manager after it has been created.

**Relevant signatures:**
```python
async def Pool.__aenter__(self)
async def Pool.__aexit__(self, exc_type, exc_val, exc_tb)
def Pool.acquire(self)
async def Pool.release(self, conn)
def Pool.close(self)
async def Pool.wait_closed(self)
```

**Direct pool context behavior:**
- `async with pool:` yields the same `Pool` object from `__aenter__`.
- On exit, `Pool.close()` is called and `Pool.wait_closed()` is awaited.
- Exceptions from the block are not intentionally suppressed.

**Acquisition behavior:**
- `Pool.acquire()` returns an object usable in two forms:
  - `conn = await pool.acquire()` yields a `Connection` checked out from the pool. This form does **not** arrange automatic release; the caller must later call `await pool.release(conn)`.
  - `async with pool.acquire() as conn:` yields a checked-out `Connection` and automatically calls `await pool.release(conn)` on exit.
- The `pool.acquire()` context-manager form only releases the connection to the pool; it does not commit, roll back, or close the connection directly.
- If an acquired connection has already been closed when it is released, it is removed from the used set and is not returned to the free pool.

**Shutdown errors:**
- `await pool.wait_closed()` before `pool.close()` raises `RuntimeError` with message `".wait_closed() should be called after .close()"`.
- After `pool.close()` starts shutdown, awaiting a new acquisition raises `RuntimeError` with message `"Cannot acquire connection after closing pool"`.

### Component: Connection and cursor scopes

#### Class: `aioodbc.connection.Connection`

**Import Path**: `from aioodbc.connection import Connection`; also re-exported as `from aioodbc import Connection`

`Connection` supports both direct close-on-exit usage and cursor factory usage. These two forms have different transaction semantics.

**Relevant signatures:**
```python
def Connection.cursor(self)
async def Connection.__aenter__(self)
async def Connection.__aexit__(self, exc_type, exc_val, exc_tb)
```

**Direct connection context:**
- `conn = await aioodbc.connect(...); async with conn:` yields the same `Connection` object.
- On exit, it only awaits `conn.close()`.
- It does **not** perform automatic commit or rollback. Do not place the transaction-aware `connect(...)` wrapper behavior on `Connection.__aexit__`.

**Cursor factory context:**
- `Connection.cursor()` returns an awaitable async-context-manager wrapper, not a raw `Cursor` immediately.
- `cur = await conn.cursor()` yields an `aioodbc.cursor.Cursor`. In this form, the caller must later close the cursor, for example with `await cur.close()` or `async with cur:`.
- `async with conn.cursor() as cur:` yields a `Cursor` and adds transaction-aware cleanup around that cursor scope:
  - if the block exits with an exception, `cur.rollback()` is awaited;
  - otherwise, `cur.commit()` is awaited only when `not cur.autocommit`;
  - then `cur.close()` is awaited.
- Exceptions from the cursor block are not suppressed.

#### Class: `aioodbc.cursor.Cursor`

**Import Path**: `from aioodbc.cursor import Cursor`

`Cursor` is the lightweight close-on-exit context manager for an already-created cursor.

**Relevant signatures:**
```python
async def Cursor.__aenter__(self)
async def Cursor.__aexit__(self, exc_type, exc_val, exc_tb)
async def Cursor.close(self)
```

**Behavior:**
- `async with cur:` yields the same `Cursor` object.
- On exit, it awaits `cur.close()` only.
- It does **not** commit or roll back. The transaction-aware cursor-scope behavior belongs to `async with conn.cursor() as cur:`, not to `Cursor.__aexit__` itself.

### Component: Workflow summary

Use the following distinctions when reconstructing the context-manager behavior:

| Form | Object yielded | Exit behavior |
| --- | --- | --- |
| `await aioodbc.create_pool(...)` | `Pool` | no automatic shutdown |
| `async with aioodbc.create_pool(...) as pool` | `Pool` | `close()` then `wait_closed()` |
| `await pool.acquire()` | `Connection` | no automatic release; caller must `await pool.release(conn)` |
| `async with pool.acquire() as conn` | `Connection` | `await pool.release(conn)` |
| `await aioodbc.connect(...)` | `Connection` | no automatic commit/rollback/close |
| `async with aioodbc.connect(...) as conn` | `Connection` | rollback on exception, else commit if not autocommit, then close connection |
| `async with conn` | same `Connection` | close connection only |
| `await conn.cursor()` | `Cursor` | no automatic close or transaction action |
| `async with conn.cursor() as cur` | `Cursor` | rollback on exception, else commit if not autocommit, then close cursor |
| `async with cur` | same `Cursor` | close cursor only |

Internal wrapper objects provide the shared awaitable-plus-async-context-manager behavior for the public factory and acquisition methods; their names and module locations are not part of the public workflow contract.

## Data source enumeration

`aioodbc` provides an asynchronous entry point for discovering ODBC data sources configured in the local environment. The API wraps `pyodbc.dataSources()` so DSN enumeration can be awaited without blocking the event loop.

### Component: Top-level DSN discovery API

#### Function: `aioodbc.dataSources`

**Import Path**: primary tested/public form is `import aioodbc`, then access `aioodbc.dataSources`. It is also available as a package attribute for `from aioodbc import dataSources`.

**Signature:**
```python
async def dataSources(loop=None, executor=None) -> dict:
    ...
```

**Parameters:**
- `loop=None`: deprecated compatibility parameter. If this argument is anything other than `None`, the function emits `DeprecationWarning` with the exact message `Explicit loop is deprecated, and has no effect.` The supplied object is ignored; it does not need to be an event loop.
- `executor=None`: optional second parameter used as the executor argument for the event loop’s executor dispatch. If omitted, the event loop’s default executor is used.

**Positional binding contract:**
`dataSources` is a normal Python async function with the parameter order shown above. A single positional argument binds to `loop`, not to `executor`. Therefore `await aioodbc.dataSources(obj)` must tolerate any non-`None` object in the first position, issue the deprecation warning above, ignore that object, obtain the current event loop internally, and continue the DSN lookup. To supply a custom executor without using the deprecated `loop` slot, call `await aioodbc.dataSources(executor=my_executor)` or pass `None` as the first positional argument.

**Returns:**
- The result produced by `pyodbc.dataSources()`, normally a `dict` mapping DSN names to driver descriptions. The result is returned unchanged: no sorting, coercion, key/value normalization, or filtering is applied by `aioodbc.dataSources`.

**Raises:**
- No aioodbc-specific exception wrapping is performed. Exceptions raised while obtaining the event loop, dispatching to the executor, or running `pyodbc.dataSources()` propagate naturally to the caller.

**Notes (Logic & Behavior):**
- The passed `loop` value is deprecated and has no operational effect, matching the repository’s other deprecated explicit-loop parameters.
- The blocking ODBC enumeration work is dispatched through the current event loop’s executor mechanism and awaited before returning.
- The public purpose of the function is discovery only: it does not open connections, validate DSNs, or modify the local ODBC configuration.

Implement the Python repository from scratch in `/workspace/pykdebugparser` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pykdebugparser` is a Python library and command-line tool for inspecting Darwin kdebug trace dumps from macOS and iOS. It reads raw ktrace data, resolves numeric debug IDs into named events, and turns low-level `kd_buf` records into higher-level output that is easier to read during system tracing and performance analysis.

The repository is centered on the `PyKdebugParser` API, which streams data from a file-like object and exposes several views of the same capture: raw kernel events, reconstructed traces, sampled call stacks, and `os_log` records from tracev3 files. The bundled CLI wraps that API with subcommands for `kevents`, `traces`, `callstacks`, and `logs`, plus filters for thread, process, class, subclass, and output count.

At a high level, the project is organized around a few core workflows:
- **Ktrace decoding:** parse Darwin raw version 2 and tracev3 version 3 dumps, including thread-to-process maps and tracev3 timing metadata.
- **Trace interpretation:** reassemble start/end event sequences into meaningful operations such as BSD syscalls, filesystem lookups, dyld activity, Mach and VM events, scheduler metadata, and turnstile behavior.
- **Call stack extraction:** derive PERF-based user call stacks and annotate frames with dyld image UUID and offset information when image mappings are available.
- **Log rendering:** extract and format tracev3 firehose `os_log` messages alongside process and timestamp context.

In practice, users interact with `pykdebugparser` either as a reusable parser in Python scripts or as a terminal-oriented dump inspection tool for exploring captured system activity.

## Raw kdebug event decoding

This ability is the low-level ingest layer for Darwin ktrace data: it recognizes raw version-2 and tracev3 version-3 streams, converts fixed-size `kd_buf` records into tuple-like event objects, and maintains thread/process lookup maps while data is streamed from a binary file-like object.

### Component: `kd_buf` record model and unpacking

#### Type: `pykdebugparser.kevent.Kevent`

**Import Path**: `from pykdebugparser.kevent import Kevent`

`Kevent` is a `namedtuple` exported by `pykdebugparser.kevent`. It must be tuple-compatible and use this exact field order:

```python
Kevent(timestamp, data, values, tid, debugid, eventid, func_qualifier)
```

Field meanings:
- `timestamp`: raw event timestamp.
- `data`: the original 32-byte argument payload from the `kd_buf` record.
- `values`: the same payload decoded as four little-endian unsigned 64-bit integers.
- `tid`: thread identifier.
- `debugid`: raw debug ID from the record.
- `eventid`: `debugid` with the low two function-qualifier bits cleared.
- `func_qualifier`: low two bits of `debugid`.

#### Function: `pykdebugparser.kevent.from_kd_buf`

**Import Path**: `from pykdebugparser.kevent import from_kd_buf`

**Signature:**
```python
def from_kd_buf(kd_buf: bytes) -> Kevent: ...
```

**Behavior:**
Parses exactly one raw `kd_buf` record using the little-endian binary layout `'<Q32sQIIQ'`. The expected record size is 64 bytes and contains, in order: `timestamp`, 32-byte argument buffer, `tid`, `debugid`, `cpuid`, and a trailing unused 64-bit field. `cpuid` and the trailing field are parsed but not exposed on the returned `Kevent`.

**Returns:**
A `Kevent` with:
- `data` equal to the original 32-byte argument buffer without decoding or stripping;
- `values` equal to `struct.unpack('<QQQQ', data)`;
- `eventid == debugid & 0xfffffffc`;
- `func_qualifier == debugid & 0x00000003`.

**Raises:**
- `struct.error` for malformed buffers that cannot be unpacked with the required fixed-size layouts. There is no custom validation or custom exception type.

### Component: raw stream parser and version constants

The stream parser is implemented by `pykdebugparser.kd_buf_parser.KdBufParser`. It is a supporting parser used by higher-level APIs, but its module also exposes version constants used to construct or recognize ktrace streams.

**Import Path**: `from pykdebugparser.kd_buf_parser import RAW_VERSION2_BYTES`

Important module constants:
- `RAW_VERSION_SIZE = 4`
- `RAW_VERSION2_BYTES = b'\x00\x02\xaa\x55'`
- `RAW_VERSION3_BYTES = b'\x00\x03\xaa\x55'`

#### Class: `pykdebugparser.kd_buf_parser.KdBufParser`

**Compatibility surface:**
```python
class KdBufParser:
    def __init__(self, threads_pids=None, pids_names=None): ...
    def parse(self, reader: io.IOBase): ...
    def set_thread_map(self, parsed_threadmap): ...
    def parse_v2(self, reader: io.IOBase): ...
    def parse_v3(self, reader: io.IOBase): ...
```

`KdBufParser` accepts optional mutable mappings:
- `threads_pids`: maps `tid -> pid`.
- `pids_names`: maps `pid -> process name`.

When a mapping is provided, the parser stores and mutates that same object in place; it must not copy it. If either argument is `None`, the parser creates a new empty dict for that map. New instances initialize tracev3 metadata state with `trace_codes` as an empty string, `images`, `dyld_modules`, and `processes` as empty dicts, `kernel_extensions` as `{'Binaries': []}`, and `v3_header` as `None`.

#### `parse(reader)` dispatch contract

`parse(reader)` immediately reads the first `RAW_VERSION_SIZE` bytes from `reader` and uses those bytes directly as a version key. It returns the generator produced by the selected version parser; it does not materialize the stream into a list. Unknown or incomplete version bytes raise `KeyError` from the version lookup, after those bytes have been consumed and without rewinding the reader.

#### Version-2 stream behavior

For raw version-2 input (`RAW_VERSION2_BYTES`), the parser reads the v2 header, refreshes the thread/process maps from the header threadmap, and then streams fixed-size `kd_buf` records. A parsed threadmap entry is expected to provide attribute access for `tid`, `pid`, and `process`; refreshing the map clears both existing mappings before inserting entries.

Iteration over event records ends only when reading the next record returns an empty byte string. A short but non-empty trailing record is still passed to `pykdebugparser.kevent.from_kd_buf`, so malformed trailing data propagates the same `struct.error` behavior as direct record unpacking. Version-2 parsing yields only `Kevent` objects.

#### Tracev3 stream behavior

For tracev3 input (`RAW_VERSION3_BYTES`), the parser stores the parsed tracev3 header in `v3_header`, refreshes the thread/process maps from the tracev3 threadmap, and yields decoded `Kevent` objects from event blocks. For a single tracev3 file, all raw `Kevent` objects are yielded before any decoded log objects.

Before loading tracev3 additional-data blocks for a file, per-file metadata containers are reset so reused parser instances do not leak stale metadata: `trace_codes` becomes `''`, `kernel_extensions` becomes `{'Binaries': []}`, and `dyld_modules`, `images`, and `processes` become empty dicts. Additional-data blocks then populate those attributes; repeated dyld-module and kernel-extension metadata is represented by extending their `Binaries` lists.

Tracev3 log payloads are decoded into `OsLogEvent` instances, whose detailed schema belongs to the OS log parsing layer. When a yielded log object has both process and thread identifiers, `KdBufParser` also updates `threads_pids[thread_identifier] = process_identifier` and `pids_names[process_identifier] = process`, preserving the same in-place shared-map invariant used for raw events.

### Component: downstream invariants

`pykdebugparser.kevent.from_kd_buf` and `pykdebugparser.kd_buf_parser.KdBufParser` provide the shared event representation consumed by formatting, filtering, trace reconstruction, callstack extraction, and log handling. The important invariants are that `Kevent.data` preserves the raw 32-byte payload, `Kevent.values` exposes the four decoded integer arguments, `eventid` and `func_qualifier` are derived only from the low two bits of `debugid`, and caller-supplied thread/process maps are kept synchronized in place while streams are parsed.

## Trace code resolution

Trace code resolution converts Darwin kdebug numeric event IDs into exact event-name strings. The resulting `dict[int, str]` is shared by raw-event formatting, trace reconstruction, and callstack-related parsing so that a decoded `eventid` such as `0x40c0548` can be treated as `BSC_stat64` without altering the original numeric ID.

### Component: Trace-code text parsing

#### Function: `pykdebugparser.trace_codes.from_trace_codes_text`

**Import Path**: `from pykdebugparser.trace_codes import from_trace_codes_text`

**Signature:**
```python
def from_trace_codes_text(codes_text: str) -> Mapping[int, str]: ...
```

**Parameters:**
- `codes_text` (`str`): Complete textual contents of a trace-code table.

**Returns:**
- A plain `dict` typed as `Mapping[int, str]`, where keys are integer event IDs and values are event-name strings.

**Parsing contract:**
- The input is processed line by line using `str.splitlines()`.
- Each line is split with `str.split()`, so spaces, tabs, and repeated whitespace are equivalent separators.
- The first token on each line is parsed as a hexadecimal integer with `int(token, 16)`.
- The second token on each line is used unchanged as the event name.
- Tokens after the second token are ignored. This allows lines with trailing annotations, comments, parameter descriptions, or match metadata after the event name.
- Event names are not normalized, lowercased, stripped beyond whitespace tokenization, or otherwise transformed. Downstream code depends on exact values such as `VFS_LOOKUP`, `DYLD_uuid_map_a`, `DYLD_uuid_shared_cache_a`, `PERF_THD_Data`, `PERF_STK_UHdr`, and `PERF_STK_UData`.
- There is no prefiltering for blank lines, comment-only lines, or malformed lines. Empty or too-short token lists surface indexing errors; non-hexadecimal first tokens surface `ValueError` from integer conversion.
- If the same numeric event ID appears more than once, the resulting dictionary has normal Python dictionary behavior: the later value for that key replaces the earlier one.

**Examples:**
- `"0x40c0548\tBSC_stat64"` produces `{0x40c0548: "BSC_stat64"}`.
- `"0x80010068 ASPCORE_PUSH_PAGES #Params: flow band page size"` produces `{0x80010068: "ASPCORE_PUSH_PAGES"}`; the annotation tokens are ignored.
- Multiple valid lines produce one combined dictionary, e.g. `0x40c0548 -> "BSC_stat64"` and `0x40c054c -> "BSC_sys_fstat64"`.

### Component: File and bundled trace-code loaders

The trace-code module also exposes file-based loaders used by the higher-level parser defaults.

#### Function: `default_trace_codes`

**Import Path**: `from pykdebugparser.trace_codes import default_trace_codes`

**Signature:**
```python
def default_trace_codes() -> Mapping[int, str]: ...
```

**Behavior:**
- Reads the package data file named `trace.codes` from the installed `pykdebugparser` package directory.
- Parses the entire file with `pykdebugparser.trace_codes.from_trace_codes_text` and returns that mapping.
- The repository/package must include the bundled data file `pykdebugparser/trace.codes`; higher-level parser methods rely on this default table when callers do not provide their own mapping.
- No custom error handling is added. File open/read errors and parse errors from `from_trace_codes_text` propagate unchanged.

#### Function: `from_trace_codes_file`

**Import Path**: `from pykdebugparser.trace_codes import from_trace_codes_file`

**Signature:**
```python
def from_trace_codes_file(path: str) -> Mapping[int, str]: ...
```

**Parameters:**
- `path` (`str`): Path to a custom trace-code text file.

**Behavior:**
- Opens `path` in text read mode (`'r'`).
- Reads the full file contents and returns `from_trace_codes_text(contents)`.
- Does not catch or wrap exceptions; I/O errors from `open()`/`read()` and parsing errors from `from_trace_codes_text` propagate to the caller.

### Component: Downstream resolution contract

Higher-level parser APIs that accept `trace_codes=None` use `default_trace_codes()` as their mapping source, including formatted raw kevents, reconstructed traces, formatted traces, callstacks, and formatted callstacks. Callers may pass any mapping with integer `eventid` keys and exact string event-name values to override the bundled table.

User-visible resolution rules are:
- Raw kevent formatting displays a known event as `"<event name> (<hex eventid>)"`, for example `BSC_stat64 (0x40c0548)`.
- Unknown event IDs fall back to displaying only `hex(eventid)`.
- Trace reconstruction uses the exact mapping values as handler names and helper-event names. A compatible implementation must preserve the names from the trace-code table exactly rather than applying aliases or normalization.

## High-level parser API

`pykdebugparser.pykdebugparser.PyKdebugParser` is the reusable façade for consuming a binary ktrace stream as raw kdebug events, reconstructed traces, PERF-derived callstacks, or tracev3 `os_log` records. A parser instance is configured by mutating its filter and formatting attributes before consuming one of its lazy stream methods.

### Component: Public parser façade

**Import Path**: `from pykdebugparser.pykdebugparser import PyKdebugParser`

#### Class: `pykdebugparser.pykdebugparser.PyKdebugParser`

**Signature:**
```python
class PyKdebugParser:
    def __init__(self) -> None: ...
```

The constructor takes no arguments and creates fresh per-instance mutable state:

- Filters: `filter_tid = None`, `filter_process = None`, `filter_class = []`, `filter_subclass = []`.
- Formatting flags: `show_timestamp = True`, `show_name = True`, `show_func_qual = True`, `show_tid = False`, `show_process = True`, `show_args = True`, `color = True`.
- Optional timestamp-conversion metadata: `numer`, `denom`, `mach_absolute_time`, `usecs_since_epoch`, and `timezone`, all initialized to `None`.
- Shared parse context: `threads_pids = {}`, `pids_names = {}`, `dyld_addresses = []`, and `dyld_uuids = []`.

Each parsing method creates fresh worker parser/adaptor objects for that call, but passes these instance-owned maps/lists into them. As a result, thread/process mappings and dyld image context are retained on the `PyKdebugParser` instance and can be mutated while an iterator is consumed. Input parsing exceptions are not wrapped; malformed data and lower-level parser errors propagate directly. In particular, an unknown ktrace version header surfaces as `KeyError` from version dispatch.

### Component: Parsed-object stream methods

#### Method: `pykdebugparser.pykdebugparser.PyKdebugParser.kevents`

**Signature:**
```python
def kevents(self, kdebug: io.IOBase): ...
```

**Parameters:**
- `kdebug`: binary file-like object positioned at the start of a ktrace dump.

**Returns:**
A lazy filter-based iterable over parsed raw kdebug events, not a list. For raw kdebug data this yields `Kevent`-style objects with at least `tid`, `eventid`, `debugid`, `timestamp`, `data`, `values`, and `func_qualifier` attributes. Tracev3 `OsLogEvent` objects from the mixed lower-level stream are always excluded.

**Filtering and side effects:**
- If `filter_tid is not None`, only events whose `e.tid == filter_tid` are yielded.
- If either `filter_class` or `filter_subclass` is non-empty, an event is yielded only when `_is_eventid_allowed(e.eventid)` is true.
- The exact event-id predicate is:
  ```python
  (eventid >> 24 in self.filter_class) or (eventid >> 16 in self.filter_subclass)
  ```
  Therefore `filter_subclass` values are compared with the full 16-bit class+subclass prefix (`eventid >> 16`), not with only the low subclass byte.
- Iteration may update or replace `self.threads_pids` and `self.pids_names` from metadata in the input stream.

#### Other parsed stream methods

**Signatures:**
```python
def traces(self, kdebug: io.IOBase, trace_codes=None): ...
def callstacks(self, kdebug: io.IOBase, trace_codes=None): ...
def os_log_events(self, kdebug: io.IOBase): ...
```

- `traces(...)` consumes `self.kevents(kdebug)` and yields reconstructed trace objects. If `trace_codes is None`, it loads the default trace-code mapping; otherwise it uses the supplied mapping. If `filter_process` is set, traces are filtered using the first underlying ktrace’s `tid`: `pid = self.threads_pids.get(tid, -1)` and `process_name = self.pids_names.get(pid, '')`. Matching is exact equality against either `str(pid)` or `process_name`; there is no substring or case-insensitive matching.
- When class/subclass filters are active, `traces(...)` may append helper event classes directly to `self.filter_class` before parsing so required context is available: `7` (`DBG_TRACE`) is added when absent, and `3` (`DBG_FSYSTEM`) is added when BSD class filtering is active. These mutations persist on the parser instance after the call; only the returned trace stream is filtered to hide helper-class trace results that were added for context.
- `callstacks(...)` consumes the trace stream from `self.traces(kdebug, trace_codes)` and yields callstack records. It shares `self.dyld_addresses` and `self.dyld_uuids`, so dyld image mappings encountered earlier in the trace stream can affect later frame annotation and remain in the parser instance.
- `os_log_events(...)` parses the mixed tracev3 stream and yields only `OsLogEvent` objects. `filter_tid` is matched against `e.thread_identifier`; `filter_process` is exact equality against either `e.process` or `str(e.process_identifier)`. This method does not use trace-code mappings.

### Component: Formatted convenience streams

**Signatures:**
```python
def formatted_kevents(self, kdebug: io.IOBase, trace_codes=None): ...
def formatted_traces(self, kdebug: io.IOBase, trace_codes=None): ...
def formatted_callstacks(self, kdebug: io.IOBase, trace_codes=None): ...
def formatted_logs(self, kdebug: io.IOBase): ...
```

These methods preserve the same parsing, filtering, state-sharing, and exception-propagation behavior as their parsed-object counterparts, but return lazy `map(...)` iterators of strings.

- `formatted_kevents(...)` formats each event from `self.kevents(kdebug)`. It uses `default_trace_codes()` when `trace_codes is None`; otherwise it uses the provided mapping.
- `formatted_traces(...)` maps over `self.traces(kdebug, trace_codes)`.
- `formatted_callstacks(...)` maps over `self.callstacks(kdebug, trace_codes)`.
- `formatted_logs(...)` maps over `self.os_log_events(kdebug)` and does not consult trace codes.

The formatting flags listed in the constructor control which columns are rendered. The timestamp-conversion fields affect formatted output only; if any of them remains `None`, raw numeric timestamps are used by the formatter rather than converted wall-clock times.

## Formatted output rendering

Formatted output rendering is the presentation layer of `PyKdebugParser`: it consumes the same parsed event, trace, callstack, and `os_log` streams as the high-level API and returns printable strings with configurable columns, process labels, timestamps, and optional color.

### Component: Public formatted entry points

**Import Path**: `from pykdebugparser.pykdebugparser import PyKdebugParser`

#### Class: `PyKdebugParser`

```python
class PyKdebugParser:
    def __init__(self) -> None: ...
    def formatted_kevents(self, kdebug: io.IOBase, trace_codes=None) -> map: ...
    def formatted_traces(self, kdebug: io.IOBase, trace_codes=None) -> map: ...
    def formatted_callstacks(self, kdebug: io.IOBase, trace_codes=None) -> map: ...
    def formatted_logs(self, kdebug: io.IOBase) -> map: ...
```

These methods return Python `map` objects, not lists. Each is a thin mapping wrapper over the corresponding unformatted stream:

- `formatted_kevents(...)` maps each item from `self.kevents(kdebug)` through kevent rendering. If `trace_codes is None`, it first loads `default_trace_codes()`.
- `formatted_traces(...)` maps each item from `self.traces(kdebug, trace_codes)` through trace rendering.
- `formatted_callstacks(...)` maps each item from `self.callstacks(kdebug, trace_codes)` through callstack rendering.
- `formatted_logs(...)` maps each item from `self.os_log_events(kdebug)` through log rendering.

Because these methods consume the normal parser pipelines, they inherit parser side effects and shared state: thread/process maps may be updated while parsing, tracev3 timing fields may be populated before later timestamps are formatted, and callstack formatting shares dyld image state through `dyld_addresses` and `dyld_uuids`.

### Component: Formatting configuration and shared state

A newly constructed `PyKdebugParser` has these rendering defaults:

- `show_timestamp = True`
- `show_name = True`
- `show_func_qual = True`
- `show_tid = False`
- `show_process = True`
- `show_args = True`
- `color = True`

The tracev3 wall-clock conversion fields `numer`, `denom`, `mach_absolute_time`, `usecs_since_epoch`, and `timezone` all start as `None`. Process labels use the mutable maps `threads_pids` and `pids_names`.

Toggle scope is method-specific:

| Renderer | Toggles that affect output |
| --- | --- |
| `formatted_kevents` | `show_timestamp`, `show_name`, `show_func_qual`, `show_tid`, `show_process`, `show_args` |
| `formatted_traces` | `show_timestamp`, `show_tid`, `show_process`, `color` |
| `formatted_callstacks` | `show_timestamp`, `show_tid`, `show_process` |
| `formatted_logs` | `color` only; `show_timestamp`, `show_tid`, `show_process`, `show_name`, `show_func_qual`, and `show_args` do not control log columns |

No formatted method adds custom exception wrapping; parsing, object string conversion, or timestamp conversion errors propagate from the underlying operations. Invalid kevent function qualifiers are handled specially as described below.

### Component: Timestamp and process-label rules

Internal timestamp formatting has two modes:

- If any of `mach_absolute_time`, `numer`, `denom`, `usecs_since_epoch`, or `timezone` is `None`, the timestamp segment is `str(timestamp) + ' '` with no fixed width.
- If all fields are present, compute `offset_usec = ((timestamp - mach_absolute_time) * numer) / (denom * 1000)` using normal division, then format `datetime.fromtimestamp((usecs_since_epoch + offset_usec) / 1000000, tz=timezone)` as `'%Y-%m-%d %H:%M:%S.%f'` and left-align it to width 27.

Process labels are resolved by thread id. If `threads_pids` has no entry for the TID, the exact label is `Error: tid {tid}`. If a PID exists, the label is `'{process_name}({pid})'` where `process_name` is `pids_names.get(pid, '')`; therefore a known PID with no process-name entry renders as `({pid})`, not as an error.

### Component: Kevent line rendering

A formatted kevent is built by concatenating enabled segments in this exact order, with no separators other than each segment’s own padding:

1. Timestamp segment, if `show_timestamp`.
2. Event name segment, if `show_name`, left-aligned to width 58. If `event.eventid` is found in the trace-code mapping, the name is `'<resolved_name> (<hex eventid>)'`; otherwise it is `hex(event.eventid)`.
3. Function qualifier segment, if `show_func_qual`. Valid qualifiers render as `DgbFuncQual(event.func_qualifier).name` left-aligned to width 15. If conversion raises `ValueError`, the literal `Error` is left-aligned to width 16.
4. Thread id segment, if `show_tid`, as `hex(event.tid)` left-aligned to width 12.
5. Process segment, if `show_process`, as the process label left-aligned to width 27.
6. Raw-argument segment, if `show_args`, as `str(event.data)` left-aligned to width 34.

`show_name`, `show_func_qual`, and `show_args` apply only to kevent rendering.

### Component: Trace rendering

A formatted trace derives its timestamp and TID from `trace.ktraces[0]`, regardless of any other trace-level attributes. The prefix is concatenated as:

1. Timestamp segment, if `show_timestamp`.
2. Decimal TID, if `show_tid`, formatted as `f'{tid:>11} '`.
3. Process label, if `show_process`, left-aligned to width 34.
4. Trace body.

The trace body is `str(trace)` when `color` is false. When `color` is true, the body is syntax-highlighted using a C lexer and a terminal true-color formatter with style `'stata-dark'`, and the highlighted result is stripped of surrounding whitespace/newlines before being appended to the prefix.

### Component: Callstack rendering

A formatted callstack is a newline-joined multi-line string. The first element is always the header string, even if every header toggle is disabled and the header is empty. The header uses the same timestamp/TID/process prefix rules as trace rendering, except no color is applied.

Each frame is appended after the header in frame order. For frame index `i`, the line begins with `' ' * i` indentation. Frame text is:

- `'{frame.uuid}:0x{frame.offset:016x}'` when `frame.uuid is not None`;
- otherwise `f'0x{frame.address:016x}'`.

The final result is `('\n').join(...)`: zero frames return just the header with no trailing newline, while a non-empty frame list with an empty header begins with a leading newline before the first frame.

### Component: `os_log` line rendering

Log rendering uses `os_log.unix_date`, `os_log.thread_identifier`, `os_log.process`, and `os_log.composed_message`. It does not use `OsLogEvent.__str__()`.

The timestamp is always included, regardless of `show_timestamp`, as `os_log.unix_date.strftime('%Y-%m-%d %H:%M:%S.%f')` left-aligned to width 27. With `color=True`, only this timestamp segment is colored green.

A process column is included only when `os_log.process` is truthy. The displayed value is not taken directly from `os_log.process`; it is `_format_process(os_log.thread_identifier)`, left-aligned to width 27 and surrounded by one literal space before and after. With `color=True`, this process label is colored magenta before width formatting.

The message body is `os_log.composed_message`. With `color=True`, only the message body is colored white. `show_tid` has no effect on log formatting; log lines never add a thread-id column.

## Trace reconstruction engine

This ability is the streaming reconstruction layer: `pykdebugparser.traces_parser.TracesParser` consumes decoded kdebug events, keeps per-thread in-flight groups for start/end operations, attaches nested context, and emits the heterogeneous trace objects produced by the repository’s trace handlers.

### Component: Public reconstruction parser

**Import Path**: `from pykdebugparser.traces_parser import TracesParser`

#### Class: `pykdebugparser.traces_parser.TracesParser`

```python
class TracesParser:
    def __init__(self, trace_codes_map, threads_pids, pids_names): ...
    def feed(self, event): ...
    def feed_generator(self, generator): ...
    def parse_event_list(self, events): ...
    @staticmethod
    def vnode_generator(events): ...
    def parse_vnodes(self, events): ...
    def parse_vnode(self, events): ...
```

**Constructor parameters:**
- `trace_codes_map`: mapping from numeric `eventid` to trace-name string.
- `threads_pids`: caller-owned mutable mapping of `tid -> pid`.
- `pids_names`: caller-owned mutable mapping of `pid -> process name`.

The parser stores the supplied mappings directly, not copies. TRACE metadata handlers may mutate them, and the same mappings are later used by high-level filtering and formatting. The parser also maintains per-thread in-flight event state, global string state, thread-name state, and recent TRACE metadata context such as the latest new-thread and exec records.

Input events are expected to be `Kevent`-like objects with at least `eventid`, `func_qualifier`, `tid`, `data`, and `values` attributes. `func_qualifier` uses the raw low two bits of the kdebug `debugid`: `0` (`DBG_FUNC_NONE`), `1` (`DBG_FUNC_START`), `2` (`DBG_FUNC_END`), and `3` (`DBG_FUNC_ALL`).

### Component: Streaming API and qualifier dispatch

#### Method: `pykdebugparser.traces_parser.TracesParser.feed_generator`

```python
def feed_generator(self, generator): ...
```

`pykdebugparser.traces_parser.TracesParser.feed_generator` iterates `generator` in input order, calls `self.feed(event)` for each event, and lazily yields each non-`None` object immediately when it is produced. It does not catch exceptions from `feed`, `parse_event_list`, or any trace handler.

#### Method: `feed(event)`

```python
def feed(self, event): ...
```

`feed` chooses a state bucket and then dispatches by the raw integer `event.func_qualifier`:
- Events whose `eventid` resolves to a registered TRACE metadata name use separate TRACE in-flight state.
- All other events, including unmapped event IDs and trace-code names without TRACE metadata handlers, use the ordinary in-flight state.
- Only qualifier values `0`, `1`, `2`, and `3` are supported. Any other integer propagates `KeyError` from the direct qualifier lookup.

Observable grouping rules are:
- **Start (`1`)**: ensure a per-thread state dictionary exists, create or replace the in-flight list for `(event.tid, event.eventid)`, then append the start event to every currently open list for that thread, including the newly created list. A repeated start for the same `(tid, eventid)` overwrites the previous unfinished group; it is not stacked recursively.
- **Single (`0` or `3`)**: append the event to every currently open list for the same thread, then parse the event as its own one-item group (`[event]`).
- **End (`2`)**: if the same thread has no matching open `eventid`, return `None` and leave other in-flight groups unchanged. If a matching group exists, append the end event to every currently open list for that thread, remove the matching group from state, and parse the removed event list.

Every open group for a thread receives subsequent matching-bucket events on that thread until it closes; nesting is therefore preserved for all currently open groups, not only for the nearest parent.

### Component: Completed-group dispatch and outputs

#### Method: `parse_event_list(events)`

```python
def parse_event_list(self, events): ...
```

`parse_event_list` uses `events[0].eventid` as the group identity. If that ID is absent from `self.trace_codes`, or if the resolved trace name has no registered handler, it returns `None`. Otherwise it calls the corresponding handler with `(self, events)` and returns the handler’s object unchanged.

The returned stream from `feed_generator` is heterogeneous: it can contain BSD syscall objects, dyld timing and UUID-map objects, filesystem lookup objects, Mach/VM and scheduler objects, PERF sample objects, TRACE metadata objects, turnstile objects, or any other handler return type. These objects commonly expose the original grouped kdebug records through a `ktraces` attribute, but there is no single required base class.

TRACE metadata handlers share parser-owned context with later reconstruction. For example, new-thread and thread-termination metadata update or read `threads_pids` and `tids_names`; global-string metadata updates `global_strings`; string metadata for new processes or execs updates `pids_names` using the most recent related TRACE data record.

### Component: Filesystem vnode/path helpers

`TracesParser` provides vnode helpers for handlers that need paths reconstructed from nested `VFS_LOOKUP` events. The helper return value is a lightweight record with attributes `ktraces`, `vnode_id`, and `path`; no separate public import path is required for that record.

```python
@staticmethod
def vnode_generator(events): ...
def parse_vnodes(self, events): ...
def parse_vnode(self, events): ...
```

`parse_vnodes(events)` filters the supplied list to events whose trace-code name is exactly `'VFS_LOOKUP'`, reconstructs each completed lookup, and returns a list of vnode records. `parse_vnode(events)` returns the first reconstructed vnode, or a default record equivalent to `ktraces=[]`, `vnode_id=0`, and `path=''` when no lookup is present.

For each vnode lookup, fragments are accumulated until an event with the end bit set is seen. A fragment with the start bit set supplies `vnode_id` from `event.values[0]` and contributes path bytes from `event.data[8:]`; other fragments contribute the full `event.data`. Before decoding the final path string, all NUL bytes (`b'\x00'`) are removed from the concatenated byte sequence, then the result is decoded to text. The completed vnode’s `ktraces` contains the events that formed that lookup.

## System trace interpretation

System trace interpretation is the semantic layer that consumes completed kdebug event groups from `TracesParser` and returns typed operation objects for Darwin trace families such as BSD syscalls, filesystem lookups, dyld loader activity, Mach/VM scheduling, turnstiles, and TRACE metadata. Interpretation is keyed by the resolved trace-code name (for example `VFS_LOOKUP` or `DBG_DYLD_TIMING_DLOPEN`), not by raw numeric event IDs alone.

### Component: Direct public interfaces and semantic dispatch

**Import Path**: `from pykdebugparser.traces_parser import TracesParser`

#### Class: `TracesParser`

```python
class TracesParser:
    def __init__(self, trace_codes_map, threads_pids, pids_names): ...
    def feed(self, event): ...
    def feed_generator(self, generator): ...
    def parse_event_list(self, events): ...
    @staticmethod
    def vnode_generator(events): ...
    def parse_vnode(self, events): ...
    def parse_vnodes(self, events): ...
```

`TracesParser` stores the supplied `trace_codes_map`, shared `threads_pids`, and shared `pids_names`, and maintains `global_strings`, `tids_names`, `last_data_newthread`, and `last_data_exec` for trace families that depend on prior metadata.

Behavior contracts:
- `feed(event)` dispatches by `event.func_qualifier`. Supported qualifier values are the four `DgbFuncQual` values for start, end, all, and none; any unsupported qualifier propagates `KeyError` from the dispatch table.
- TRACE-family metadata names are tracked separately from ordinary trace groups, but both paths return the parsed object when a group completes.
- Per-thread in-flight state is keyed by `eventid`; a new start for the same `tid` and `eventid` replaces the previous in-flight list rather than stacking another group.
- End events without a matching start are ignored and return `None`.
- `feed_generator(generator)` yields only non-`None` results from `feed`.
- `parse_event_list(events)` returns `None` when `events[0].eventid` is absent from `trace_codes_map` or its resolved name has no registered semantic handler; otherwise it returns the handler-produced trace object.

### Component: Public enums returned by semantic objects

**Import Path**: `from pykdebugparser.trace_handlers.dyld import RtldFlag`

```python
class RtldFlag(Enum): ...
```

`RtldFlag` represents dyld `dlopen` flag bits. Members include `RTLD_LAZY`, `RTLD_NOW`, `RTLD_LOCAL`, `RTLD_GLOBAL`, `RTLD_NOLOAD`, `RTLD_NODELETE`, and `RTLD_FIRST`. Dyld flag decoding returns a `list[RtldFlag]` containing members whose `.value` bit is present; a tested `dlopen` result exposes `[RtldFlag.RTLD_FIRST]`.

**Import Path**: `from pykdebugparser.trace_handlers.mach import AsynchronousSystemTrapsReason, ThreadState, ProcessState, DbgVmFaultType, VmProtection`

```python
class AsynchronousSystemTrapsReason(Enum): ...
class ThreadState(Enum): ...
class ProcessState(Enum): ...
class DbgVmFaultType(Enum): ...
class VmProtection(Enum): ...
```

Mach interpretation returns enum members or lists of enum members, not raw bitmasks, for AST reasons, thread state, processor state, VM fault type, and VM protections. Required members include `AsynchronousSystemTrapsReason.AST_NONE`, `AST_PREEMPT`, `AST_URGENT`; `ThreadState.TH_RUN`, `TH_IDLE`; `ProcessState.PROCESSOR_RUNNING`; `DbgVmFaultType.DBG_ZERO_FILL_FAULT`; and `VmProtection.VM_PROT_READ`, `VM_PROT_WRITE`.

### Component: Filesystem vnode reconstruction

`TracesParser.parse_vnodes(events)` filters to events whose resolved trace-code name is exactly `VFS_LOOKUP` and returns `Vnode(ktraces, vnode_id, path)` records. For each vnode path, the start-qualified lookup event supplies `vnode_id = event.values[0]` and path bytes from `event.data[8:]`; later fragments contribute their full `event.data`. NUL bytes are removed before decoding to text. `parse_vnode(events)` returns the first reconstructed vnode, or `Vnode([], 0, '')` if no lookup is present. Filesystem lookup traces expose `VfsLookup(ktraces, path, vnode_id)` and stringify as `lookup("<path>"), vnode id: <vnode_id>`.

### Component: TRACE metadata objects and state updates

TRACE metadata handlers return dataclass-like objects that keep `ktraces` and expose the following fields:
- `TraceDataNewthread`: `tid`, `pid`, `is_exec_copy`, `uniqueid`; updates `threads_pids[tid] = pid` and caches `last_data_newthread`.
- `TraceDataExec`: `pid`, `fsid`, `fileid`; caches `last_data_exec`.
- `TraceDataThreadTerminate`: `tid`, optional `pid`, `name`; fills `pid` from `threads_pids` and `name` from `tids_names` when present. Its string form is exactly `Thread terminated tid: <tid>` with appended `, pid: <pid>` and `, name: <name>` only when those values exist.
- `TraceDataThreadTerminatePid`: `pid`, `uniqueid`; updates `threads_pids[events[0].tid]`.
- `TraceStringGlobal`: `debugid`, `str_id`, `vstr`; assembles bytes through the first end-qualified event, removes NUL bytes, and stores only non-empty strings in `global_strings[str_id]`.
- `TraceStringNewthread` and `TraceStringExec`: `name`; remove NUL bytes and update `pids_names` using `last_data_newthread.pid` or `last_data_exec.pid`. These require the corresponding prior TRACE data event to have populated parser state.
- `TraceStringThreadname` and `TraceStringThreadnamePrev`: `name`; join all data chunks, remove NUL bytes, decode, and update `tids_names[events[0].tid]`.

### Component: Dyld loader interpretation

Dyld mapping and timing objects preserve `ktraces` and expose these tested fields:
- `DyldUuidMapA` / `DyldUuidSharedCacheA`: `uuid: UUID`, `load_addr: int`, `fsid: int`.
- `DyldUuidMapB` / `DyldUuidSharedCacheB`: `fid_objno: int`, `fid_generation: int`.
- `DyldLaunchExecutable`: `main_executable_mh: int`, `uuid_map_a: list`; nested UUID map/shared-cache records are included and ordered by `load_addr`.
- `DyldFuncForAddImage`: `addr`, `func`; `DyldBootstrapStart` stringifies exactly as `DBG_DYLD_TIMING_BOOTSTRAP_START`.
- `Dlopen`: `path: str`, `flags: list[RtldFlag]`, `handle: int`. A zero string ID yields `path == ''`; non-zero string IDs are resolved through `global_strings`.
- `DlopenPreflight`: `path`, `compatible`; `Dlsym`: `handle`, `symbol`, `address`. These require the referenced `global_strings` entry to exist.
- `Dlclose`: `handle`; `Dladdr`: `addr`, `ret`.

### Component: Mach/VM and scheduler interpretation

Mach exception and VM objects expose numeric fields directly decoded from the event group, including `esr`, `far`, `pc` for ARM exception traces; `pc`, `is_user`, `type` for interrupts; and `decr`, `deadline`, `queue_count` for decrementer events. VM trap records include `MachVmAllocate(target, address, size, flags)`, `MachVmPurgableControl(target, address, control, state)`, `MachVmProtect(target, address, size, set_maximum)`, and `MachVmMap(target, address, size, mask)` fields.

`MachVmfault` exposes `addr`, `is_kernel`, `result`, `fault_type`, `pid`, and `caller_prot`. On success, `fault_type` is a `DbgVmFaultType`; if nested real-fault-address data is present, `pid` and `caller_prot` are populated, with protections as `list[VmProtection]`; otherwise `pid` and `caller_prot` remain `None`.

Scheduler-related objects expose fields such as `reason`, `to`, `from_`, `from_sched_pri`, `to_sched_pri`, `tid`, `sched_pri`, `wait_result`, `runnable_threads`, `process_state`, `continuation`, `event`, `state`, `current_tgid`, `target_tgid`, `home_tgid`, `tgid`, `scb_bucket`, `priority`, and `interactive_score`. AST and thread-state fields are lists of the public Mach enum members described above.

### Component: Turnstile interpretation

Turnstile records preserve `ktraces` and expose the asserted turnstile/thread/priority fields. Covered schemas include `turnstile`, `tid`, `priority`; `dst_turnstile`, `src_turnstile`, `src_ts_priority`, `src_turnstile_link_priority`; `thread_link_priority`; `turnstile_ts_priority`, `turnstile_link_priority`; `turnstile_max_hop`, `thread_hop`; `new_priority`, `old_priority`; and `user_promotion_basepri`, `thread_user_promotion_basepri`. Prepare/complete records expose `turnstile`, `proprietor`, and `type_`, where `type_` is coerced to the turnstile type enum rather than left as an integer.

### Component: BSD syscall interpretation

BSD syscall objects preserve `ktraces` and expose decoded syscall arguments plus a `result` string. `serialize_result(end_event, success_name='', fmt=lambda x: x)` formats errors as `errno: NAME(code)` when `errno.errorcode` knows the code, otherwise `errno: <code>`. When `end_event.values[0] == 0`, it returns `<success_name>: <fmt(end_event.values[1])>` if `success_name` is non-empty, and exactly `''` if no success name is supplied.

Required BSD object behavior includes:
- `BscRead` fields `fd`, `address`, `size`, `result`, `no_cancel=False`; string form: `read(7, 0x11bf1c000, 25558), count: 25558` for the corresponding values, with `_nocancel` added to the syscall name when `no_cancel` is true.
- `BscOpen` and `BscOpenat` expose `path`, decoded open `flags`, `result`, and `no_cancel`; their names become `open_nocancel` / `openat_nocancel` when requested.
- `BscCsopsAudittoken` exposes `pid`, `ops`, `useraddr`, `usersize`, `result`; its operation enum name is rendered in the call, e.g. `csops_audittoken(67, CS_OPS_16, 0x16da126a0, 8), errno: ERANGE(34)`.

These semantic objects are the values yielded by `TracesParser.feed_generator(...)` and are also the source of `str(trace)` used by formatted trace output.

## Callstack extraction and symbol context

Callstack extraction converts reconstructed PERF sampling traces into `Callstack` records and enriches each frame with dyld image UUID/offset context when image-load traces have appeared earlier in the same stream.

### Component: callstack data schema

**Import Path**: `from pykdebugparser.callstacks_parser import Frame`
**Also exported**: `Callstack` from the same module.

The `pykdebugparser.callstacks_parser` module exposes two tuple-compatible namedtuple types used as the public payload schema:

```python
Callstack(timestamp: int, tid: int, frames: list[Frame])
Frame(address: int, uuid: uuid.UUID | None, offset: int | None)
```

- `Callstack.timestamp` and `Callstack.tid` are copied from the first underlying kdebug event of the PERF trace.
- `Callstack.frames` is a concrete `list`, preserving the order of the source `cs_frames` addresses.
- `Frame.address` is always the original sampled program-counter address.
- For resolved frames, `Frame.uuid` is the matching image UUID object and `Frame.offset` is `address - image_load_address`.
- For unresolved frames, `Frame.uuid is None` and `Frame.offset is None`.

### Component: PERF callstack assembly

**Import Path**: `from pykdebugparser.callstacks_parser import CallstacksParser`

#### Class: `pykdebugparser.callstacks_parser.CallstacksParser`

```python
class CallstacksParser:
    def __init__(self, dyld_addresses: list[int], dyld_uuids: list[uuid.UUID]): ...
    def feed_generator(self, generator: Iterable[object]) -> Iterator[Callstack]: ...
```

`CallstacksParser` is a stateful streaming adapter over the reconstructed trace stream. It does not parse raw kdebug records itself; it consumes higher-level trace objects that already expose PERF frame data or dyld image mapping data.

**Constructor contract:**
- `dyld_addresses` and `dyld_uuids` are parallel mutable lists supplied by the caller.
- The parser stores those lists directly, not copies. Image mappings observed later are inserted into the same list objects, so shared parser state remains visible to the caller.
- The two lists must remain parallel: `dyld_addresses[i]` is the load address for UUID `dyld_uuids[i]`.

#### Method: `pykdebugparser.callstacks_parser.CallstacksParser.feed_generator`

```python
def feed_generator(self, generator: Iterable[object]) -> Iterator[Callstack]: ...
```

**Parameters:**
- `generator`: an iterable of reconstructed trace objects, normally produced by `TracesParser.feed_generator(...)` or `PyKdebugParser.traces(...)`.

**Yields:**
- One `Callstack(timestamp, tid, frames)` for each PERF trace object whose `cs_frames` attribute is not `None`.

**Stream behavior:**
- PERF traces with populated `cs_frames` yield callstacks. The timestamp and thread id are read from `trace.ktraces[0].timestamp` and `trace.ktraces[0].tid`.
- PERF traces whose `cs_frames` is `None` do not yield anything.
- `DyldUuidMapA` traces update the image tables using the trace’s `load_addr` and `uuid`, but do not yield a callstack.
- `DyldLaunchExecutable` traces update the image tables for each entry in their `uuid_map_a` collection, using each image’s `load_addr` and `uuid`, but do not yield a callstack.
- All other trace objects are ignored silently.

**Image table semantics:**
- Image mappings are maintained in ascending load-address order across `dyld_addresses` and `dyld_uuids`.
- A duplicate load address is ignored and does not replace the existing UUID.
- When resolving a sampled frame address, the selected image is the known image with the greatest load address less than or equal to the frame address.
- If such an image exists, the frame is `Frame(address, selected_uuid, address - selected_load_address)`.
- If no image load address is less than or equal to the frame address, the frame is `Frame(address, None, None)`.
- Missing symbol context is not an error; unresolved raw addresses are preserved.

### Component: upstream trace fields required by this ability

`CallstacksParser` depends only on a small field surface from upstream reconstructed trace objects:

- PERF sample objects must expose `ktraces`, where `ktraces[0]` has `timestamp` and `tid`, and may expose `cs_frames` as a list of integer frame addresses.
- Dyld UUID map objects must expose `uuid` and `load_addr`.
- Dyld launch-executable objects must expose `uuid_map_a`, an iterable of image records with `uuid` and `load_addr`.

The UUID values used for resolved frames should be `uuid.UUID` instances, matching the dyld trace objects’ UUID representation.

### Component: high-level parser integration

`PyKdebugParser.callstacks(kdebug, trace_codes=None)` constructs `CallstacksParser(self.dyld_addresses, self.dyld_uuids)` and returns `pykdebugparser.callstacks_parser.CallstacksParser.feed_generator(...)` over `self.traces(kdebug, trace_codes)`. Because the same `dyld_addresses` and `dyld_uuids` lists are passed through by reference, dyld context accumulated while reading one stream is the parser instance’s shared callstack symbol context.

Formatted callstack output consumes the schema above: unresolved frames print as the raw zero-padded address, while resolved frames print as the UUID followed by the zero-padded in-image offset.

## OS log parsing

OS log parsing extracts tracev3 firehose log records, resolves string-table references, converts raw log dictionaries into `OsLogEvent` objects, and exposes those events through the high-level parser and formatted log stream.

### Component: Public OS log event model

**Import Path**: `from pykdebugparser.os_log_event import OsLogEvent`

#### Class: `pykdebugparser.os_log_event.OsLogEvent`

`OsLogEvent` is a dataclass for one decoded tracev3 log record. The fields populated from every valid raw event are the composed message, raw event type/size values, thread and timing metadata, UUIDs, and normalized Unix date/timezone data.

**Constructor shape:**
```python
@dataclass
class OsLogEvent:
    composed_message: str
    type_: int
    size: int
    thread_identifier: int
    continuous_nanoseconds_since_boot: int
    mach_continuous_timestamp: int
    boot_uuid: bytes
    process_image_uuid: bytes
    unix_date: datetime
    unix_timezone: dict
    process_image_path: str = ''
    process: str = ''
    sender_image_path: str = ''
    sender: str = ''
    sender_image_offset: int = 0
    sender_image_uuid: bytes = b''
    log_type: OsLogType | None = None
    time_to_live: int = 0
    process_identifier: int = 0
    subsystem: str = ''
    category: str = ''
    format_string: str = ''
    activity_identifier: int = 0
    parent_activity_identifier: int = 0
    decomposed_message: dict = field(default_factory=dict)
    trace_identifier: TraceIdentifier | None = None
    creator_activity_identifier: int = 0
    creator_process_unique_identifier: int = 0
    signpost_identifier: int = 0
    signpost_name: str = ''
    signpost_type: int = 0
    signpost_scope: int = 0
    loss_start_mach_continuous_timestamp: int = 0
    loss_end_mach_continuous_timestamp: int = 0
    loss_start_unix_date: dict = field(default_factory=dict)
    loss_end_unix_date: dict = field(default_factory=dict)
    loss_start_unix_timezone: dict = field(default_factory=dict)
    loss_end_unix_timezone: dict = field(default_factory=dict)
    loss_count: dict = field(default_factory=dict)
    backtrace: list = field(default_factory=list)
```

`type_` and `size` preserve the raw numeric values from keys `t` and `s`; they are not string-resolved. Optional fields remain at the defaults above when their raw keys are absent.

`__str__` returns exactly:
```python
f'{self.process}{{{self.sender}}}[{self.process_identifier}] {self.composed_message}'
```

#### Classmethod: `pykdebugparser.os_log_event.OsLogEvent.from_raw_log_event`

**Signature:**
```python
@classmethod
def from_raw_log_event(cls, event: dict, log_strings: Mapping[int, str]) -> OsLogEvent: ...
```

**Parameters:**
- `event`: mutable raw tracev3 log-event dictionary using short plist keys. Recognized keys are destructively consumed with `pop`; callers should not rely on the input dictionary being preserved. Unrecognized leftover keys are otherwise ignored.
- `log_strings`: mapping from integer string IDs to decoded strings. String-valued fields are resolved by direct indexing into this mapping.

**Required raw keys:**
- `cm`, `t`, `s`, `tid`, `ns`, `mct`, `b`, `piu`, `ud`, `utz`.
- `cm` is resolved through `log_strings`; `ud` must contain `sec` and `usec` and becomes `datetime.fromtimestamp(sec + usec / 10**6, tz=timezone.utc)`; `utz` must contain `mw` and `dt` and becomes `{'minutes_west': mw, 'dst_time': dt}`.

**Optional raw-key mapping:**
- String-resolved keys: `pip -> process_image_path`, `p -> process`, `sip -> sender_image_path`, `send -> sender`, `sub -> subsystem`, `cat -> category`, `f -> format_string`, `sn -> signpost_name`.
- Raw numeric/bytes keys: `sio`, `siu`, `ttl`, `pid`, `aid`, `paid`, `cai`, `cpui`, `si`, `st`, `ss`, `lsmct`, `lemct`, `lsud`, `leud` map to the corresponding dataclass fields.
- `lt` is converted to `OsLogType`.
- `ti` is decoded into a `TraceIdentifier` object.
- `lsutz` and `leutz` are normalized like `utz` into `minutes_west` / `dst_time` dictionaries.
- `bt` becomes a list of `{'image_uuid': level['iu'], 'image_offset': level['io']}` dictionaries.
- `lc` becomes `{'count': lc['c'], 'unknown': lc['s']}`.
- `dm` becomes the nested `decomposed_message` structure described below.

**Raises:**
- Missing required raw keys, missing nested keys, and missing string IDs in `log_strings` propagate `KeyError`.
- Invalid `lt` values or invalid enum values while decoding `ti` propagate `ValueError`.
- If raw key `tai` is present, this repository version forwards it as `transition_activity_identifier`, but the dataclass has no such field, so construction raises `TypeError`.
- No custom exception wrapper is applied.

### Component: Related public value types exposed by log events

The following companion types are imported from `pykdebugparser.os_log_event` and appear on returned `OsLogEvent` objects:

**Import Path**: `from pykdebugparser.os_log_event import OsLogType, FirehoseTracepointNamespace, FirehoseTracepointLogType, FirehoseTracepointFlagsPcStyle, FirehoseTracepointLogFlags`

- `OsLogType` enum members: `DEFAULT=0`, `INFO=1`, `DEBUG=2`, `ERROR=0x10`, `FAULT=0x11`.
- `FirehoseTracepointNamespace` enum members include `unknown=0`, `activity=2`, `trace=3`, `log=4`, `metadata=5`, `signpost=6`, `loss=7`.
- `FirehoseTracepointLogType` enum members: `default=0`, `info=1`, `debug=2`, `error=0x10`, `fault=0x11`.
- `FirehoseTracepointFlagsPcStyle` enum members include `none=0`, `main_exe=1`, `shared_cache=2`, `main_plugin=3`, `absolute=4`, `uuid_relative=5`, `large_shared_cache=6`, `_unused7=7`.
- `FirehoseTracepointLogFlags` is an `IntFlag` with `has_private_data=1`, `has_subsystem=2`, `has_rules=4`, `has_oversize=8`, `has_context_data=0x10`; bitwise combinations must compare as flag objects.

`TraceIdentifier` is the dataclass stored in `OsLogEvent.trace_identifier` when raw key `ti` exists. It exposes `namespace`, `type_`, `has_large_offset`, `has_unique_pid`, `pc_style`, `has_current_aid`, `flags`, and `code`. For log-namespace identifiers, `namespace` is `FirehoseTracepointNamespace.log`, `type_` is a `FirehoseTracepointLogType`, `pc_style` is a `FirehoseTracepointFlagsPcStyle`, and `flags` is a `FirehoseTracepointLogFlags` value.

### Component: Decoded decomposed-message schema

When raw key `dm` is present, `decomposed_message` is a dictionary with `placeholder_count` from `pc` and `state` from `s`. If `placeholder_count` is zero, no `segments` key is added. Otherwise, `segments` is a list parsed from `seg`.

Each segment may contain:
- `literal_prefix`, only when `lp` exists, resolved through `log_strings`.
- `placeholder`, when `p` exists. It includes `width` from `w` and `precision` from `p`; optional string-resolved keys are `raw_string` (`rs`), `type_namespace` (`tn`), and `type` (`ty`). `tokens` is included only when raw token list `t` exists and is non-empty, with each token resolved through `log_strings`.
- `arg`, when `a` exists. Optional keys include `availability`, `privacy`, and `category`. If `category == 1`, scalar metadata may add `scalar_category` and `scalar_type`. If `object_representation` (`or`) is present and availability is absent or equals `3`, category `2` resolves it through `log_strings`; other categories preserve the raw value.

### Component: Tracev3 ingestion and formatted log output

`KdBufParser` is the tracev3 source of `OsLogEvent` objects: after raw kdebug events, tracev3 log-event data is decoded with the tracev3 string lookup and each decoded log is yielded as an `OsLogEvent`. After each decoded log, the shared process maps are updated only when `log_event.process` and `log_event.thread_identifier` are both truthy: `threads_pids[thread_identifier] = process_identifier` and `pids_names[process_identifier] = process`.

`PyKdebugParser.os_log_events(self, kdebug: io.IOBase)` filters the mixed parser stream down to `OsLogEvent` instances. `filter_tid` matches `e.thread_identifier`; `filter_process` matches either `e.process` or `str(e.process_identifier)`.

`PyKdebugParser.formatted_logs(self, kdebug: io.IOBase)` returns a lazy `map` over `os_log_events(...)`. `_format_log(os_log)` renders one line using `os_log.unix_date.strftime('%Y-%m-%d %H:%M:%S.%f')` padded to width 27, then the message body from `os_log.composed_message`. The process column is included only when `os_log.process` is truthy, and the label is derived from shared `thread_identifier -> pid -> process name` maps via `_format_process(os_log.thread_identifier)`, not directly from `os_log.process_identifier`. Log formatting ignores `show_tid`; with `color=True`, the timestamp, process label, and message are colorized.

## Command-line dump inspection

Command-line dump inspection is the user-facing Click workflow for reading a ktrace dump and streaming one formatted view of it: raw kevents, reconstructed traces, PERF callstacks, or tracev3 `os_log` lines. The CLI is intentionally thin: it configures a fresh `PyKdebugParser` instance from options, delegates parsing/formatting to the parser’s formatted generators, and prints each generated line to standard output.

### Component: Public CLI entry points

**Console script contract:** packaging installs a command named `pykdebugparser` that targets `pykdebugparser.__main__:cli`. Direct module execution is also supported as `python -m pykdebugparser`.

**Import Path:** `pykdebugparser.__main__:cli`

#### Click group: `cli`

**Signature:**
```python
def cli() -> None: ...
```

`cli` is the top-level Click command group. It registers exactly these subcommands:

- `pykdebugparser kevents`
- `pykdebugparser traces`
- `pykdebugparser callstacks`
- `pykdebugparser logs`

The positional `kdebug_dump` argument for each subcommand is opened by Click as a binary file (`rb`) and passed unchanged to the corresponding parser method.

### Component: Shared command behavior

Each subcommand creates a new `PyKdebugParser` using the public parser import form:

**Import Path:** `from pykdebugparser.pykdebugparser import PyKdebugParser`

The command mutates parser attributes such as `filter_tid`, `filter_process`, `filter_class`, `filter_subclass`, `show_tid`, and `color`, then streams one formatted iterator to stdout:

```python
def formatted_kevents(self, kdebug: io.IOBase, trace_codes=None)
def formatted_traces(self, kdebug: io.IOBase, trace_codes=None)
def formatted_callstacks(self, kdebug: io.IOBase, trace_codes=None)
def formatted_logs(self, kdebug: io.IOBase)
```

All timestamp rendering, process/thread labels, event-name resolution, trace coloring, callstack frame formatting, log formatting, and parser filtering semantics are inherited from these `PyKdebugParser` methods. The CLI does not return structured data and does not implement separate formatting logic.

Output limiting is applied while printing:

- `--count` / `-c` is an integer option with default `-1` and help text `Number of events to print. Omit to endless sniff.`
- Items are printed sequentially until the formatted iterator is exhausted or the current zero-based output index equals `count` before printing the next item.
- Therefore `--count 0` prints nothing, positive counts print at most that many items, and the default `-1` never reaches the stop condition and is unlimited.

`--show-tid/--no-show-tid` defaults to `False`; it affects the selected formatted output stream only and is not a filter.

### Component: Per-command contracts

#### Command: `pykdebugparser kevents`

**Invocation shape:**
```text
pykdebugparser kevents [OPTIONS] KDEBUG_DUMP
```

**Accepted options:**
- `-c, --count INTEGER`
- `--tid INTEGER`
- `--show-tid / --no-show-tid`
- `-cf, --class-filters BASED INT` (repeatable)
- `-sf, --subclass-filters BASED INT` (repeatable)

**Not accepted:** `--process`, `--color/--no-color`.

**Parser configuration and output:**
- Sets `filter_tid` from `--tid`.
- Sets `show_tid` from `--show-tid/--no-show-tid`.
- Sets class and subclass filters from the repeatable `--class-filters` and `--subclass-filters` values.
- Prints `parser.formatted_kevents(kdebug_dump)` with count limiting.

#### Command: `pykdebugparser traces`

**Invocation shape:**
```text
pykdebugparser traces [OPTIONS] KDEBUG_DUMP
```

**Accepted options:**
- `-c, --count INTEGER`
- `--tid INTEGER`
- `--process TEXT`
- `--show-tid / --no-show-tid`
- `-cf, --class-filters BASED INT` (repeatable)
- `-sf, --subclass-filters BASED INT` (repeatable)
- `--color / --no-color`, default `True`, help text `Whether to print with color or not.`

**Parser configuration and output:**
- Sets `filter_tid`, `filter_process`, `show_tid`, `color`, `filter_class`, and `filter_subclass` from the matching options.
- `--process` follows the parser’s process-filter rule: match either process name or the decimal string form of a PID.
- Prints `parser.formatted_traces(kdebug_dump)` with count limiting.

#### Command: `pykdebugparser callstacks`

**Invocation shape:**
```text
pykdebugparser callstacks [OPTIONS] KDEBUG_DUMP
```

**Accepted options:**
- `-c, --count INTEGER`
- `--tid INTEGER`
- `--process TEXT`
- `--show-tid / --no-show-tid`

**Not accepted:** class/subclass filters, `--color/--no-color`.

**Parser configuration and output:**
- Sets `filter_tid`, `filter_process`, and `show_tid` from options.
- Prints `parser.formatted_callstacks(kdebug_dump)` with count limiting.

#### Command: `pykdebugparser logs`

**Invocation shape:**
```text
pykdebugparser logs [OPTIONS] KDEBUG_DUMP
```

**Accepted options:**
- `-c, --count INTEGER`
- `--tid INTEGER`
- `--process TEXT`
- `--show-tid / --no-show-tid`

**Not accepted:** class/subclass filters, `--color/--no-color`.

**Parser configuration and output:**
- Sets `filter_tid`, `filter_process`, and `show_tid` from options.
- `--process` matches the log event’s process name or decimal process identifier string through the parser’s log filtering behavior.
- Prints `parser.formatted_logs(kdebug_dump)` with count limiting.

### Component: CLI option parsing rules

Class and subclass filter option values use base-aware integer parsing equivalent to `int(value, 0)`. Decimal input and Python-style base prefixes such as hexadecimal `0x...` are accepted and converted to integers before being assigned to the parser’s filter attributes.

If a class/subclass filter value cannot be parsed, Click’s parameter-conversion failure path is used with the exact message:

```text
'<value>' is not a valid int.
```

where `<value>` is represented with Python `repr`, including quotes for ordinary strings. This invalid-value rule applies only to the `BASED INT` class/subclass filter options exposed by `kevents` and `traces`.

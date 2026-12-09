Implement the Python repository from scratch in `/workspace/pamqp` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pamqp` is a Python library for working directly with the AMQP 0-9-1 wire protocol. It is designed for client and transport implementations that need to turn Python objects into AMQP frames and parse raw broker traffic back into structured protocol objects. In other words, `pamqp` sits below a full RabbitMQ client: it handles protocol marshaling and unmarshaling, not connection management, I/O, or end-user messaging workflows by itself.

The package exposes a Python API centered on protocol models and codec functions. It includes generated classes for AMQP methods such as connection negotiation, channel control, exchange and queue operations, publishing, delivery, acknowledgements, transactions, and confirms. Around those models, the library provides frame-level encoding and decoding for protocol headers, method frames, content headers, content bodies, and heartbeats, plus scalar and composite codecs for AMQP field values, tables, arrays, and message properties.

Major parts of the library include:
- **Protocol command models** for AMQP classes and methods, with ordered attributes, validation hooks, and response metadata.
- **Wire-frame marshaling** to build and parse complete AMQP frames, including protocol headers, content frames, and heartbeats.
- **Type codecs** for AMQP primitive values and nested field tables/arrays used throughout method arguments and headers.
- **Message metadata support** for `Basic.Properties` and content headers, including property flags and body sizing.
- **Protocol-specific exceptions** for unmarshaling failures and AMQP reply-code error mapping.

Users primarily interact with `pamqp` as an importable, typed Python package inside higher-level AMQP clients, brokers, or protocol tooling.

## AMQP primitive type codecs

`pamqp.encode` and `pamqp.decode` provide the scalar AMQP 0-9-1 codecs used by method arguments, properties, and field-table values. They convert between Python values and the protocol’s fixed binary encodings for booleans, integers, strings, timestamps, decimals, floats, byte arrays, and packed bit fields.

### Component: Primitive decoding

**Import Path**: `from pamqp import decode` then access functions as `decode.<name>`; this is the canonical tested form for `pamqp.decode.bit`, `pamqp.decode.boolean`, `pamqp.decode.by_type`, `pamqp.decode.byte_array`, `pamqp.decode.decimal`, `pamqp.decode.double`, `pamqp.decode.floating_point`, `pamqp.decode.long_int`, `pamqp.decode.long_long_int`, `pamqp.decode.long_str`, `pamqp.decode.octet`, `pamqp.decode.short_int`, `pamqp.decode.short_short_int`, `pamqp.decode.short_short_uint`, `pamqp.decode.short_str`, and `pamqp.decode.timestamp`.

All direct scalar decoders return `(bytes_consumed, value)`. For malformed object types such as `None`, the functions below translate the relevant `TypeError` into the documented `ValueError`; other low-level unpacking failures may propagate from the underlying binary unpack operation.

#### Dispatcher: `pamqp.decode.by_type`

```python
def by_type(value: bytes, data_type: str, offset: int = 0) -> typing.Tuple[int, common.FieldValue]: ...
```

- Dispatches by AMQP type name and returns the selected decoder’s `(bytes_consumed, value)` result.
- `data_type == 'bit'` calls `pamqp.decode.bit(value, offset)`; other mappings ignore `offset`.
- Supported mapping: `'array'` -> field array decoder, `'bit'` -> `pamqp.decode.bit`, `'boolean'` -> `pamqp.decode.boolean`, `'byte_array'` -> `pamqp.decode.byte_array`, `'decimal'` -> `pamqp.decode.decimal`, `'double'` -> `pamqp.decode.double`, `'float'` -> `pamqp.decode.floating_point`, `'long'` -> unsigned 32-bit decode, `'longlong'` -> `pamqp.decode.long_long_int`, `'longstr'` -> `pamqp.decode.long_str`, `'octet'` -> `pamqp.decode.octet`, `'short'` -> unsigned 16-bit decode, `'shortstr'` -> `pamqp.decode.short_str`, `'table'` -> field table decoder, `'timestamp'` -> `pamqp.decode.timestamp`, and `'void'` -> `(0, None)`.
- Raises `ValueError('Unknown type: {}'.format(data_type))` for unknown type names; for example a bytes type name formats as `Unknown type: b'foobar'`.

**Naming caveat:** the standalone helpers `pamqp.decode.long_int` and `pamqp.decode.short_int` decode signed integers, but AMQP dispatcher names `'long'` and `'short'` decode unsigned values in this library. Supporting unsigned helpers provide `(4, unsigned_32_bit_int)` and `(2, unsigned_16_bit_int)` and are also used for embedded table integer tags.

#### Direct scalar decoder contracts

```python
def bit(value: bytes, position: int) -> typing.Tuple[int, bool]: ...
def boolean(value: bytes) -> typing.Tuple[int, bool]: ...
def byte_array(value: bytes) -> typing.Tuple[int, bytearray]: ...
def decimal(value: bytes) -> typing.Tuple[int, decimal.Decimal]: ...
def double(value: bytes) -> typing.Tuple[int, float]: ...
def floating_point(value: bytes) -> typing.Tuple[int, float]: ...
def long_int(value: bytes) -> typing.Tuple[int, int]: ...
def long_long_int(value: bytes) -> typing.Tuple[int, int]: ...
def long_str(value: bytes) -> typing.Tuple[int, typing.Union[str, bytes]]: ...
def octet(value: bytes) -> typing.Tuple[int, int]: ...
def short_int(value: bytes) -> typing.Tuple[int, int]: ...
def short_short_int(value: bytes) -> typing.Tuple[int, int]: ...
def short_short_uint(value: bytes) -> typing.Tuple[int, int]: ...
def short_str(value: bytes) -> typing.Tuple[int, str]: ...
def timestamp(value: bytes) -> typing.Tuple[int, datetime.datetime]: ...
```

- `pamqp.decode.bit` reads `position` from the first octet and returns `(0, bool)`. Example behavior: `decode.bit(b'\xff', 4)[1] is True`; `decode.bit(b'\x0f', 4)[1] is False`. If the bit operation receives an invalid position type, it raises `ValueError('Could not unpack bit value')`.
- `pamqp.decode.boolean` returns `(1, bool(first_octet))`; wrong input object type raises `ValueError('Could not unpack boolean value')`.
- `pamqp.decode.byte_array` reads a 4-byte unsigned length prefix and returns `(length + 4, bytearray(payload))`; wrong input object type raises `ValueError('Could not unpack byte array value')`.
- `pamqp.decode.decimal` reads one unsigned decimals octet plus a signed 32-bit raw integer and returns `(5, Decimal(raw) * Decimal(10) ** -decimals)`; wrong input object type raises `ValueError('Could not unpack decimal value')`.
- `pamqp.decode.double` returns an 8-byte double result or raises `ValueError('Could not unpack double value')` for wrong input object type.
- `pamqp.decode.floating_point` returns a 4-byte single-precision float or raises `ValueError('Could not unpack floating point value')` for wrong input object type.
- `pamqp.decode.long_int` decodes a signed 32-bit integer and raises `ValueError('Could not unpack long integer value')` for wrong input object type.
- `pamqp.decode.long_long_int` decodes a signed 64-bit integer and raises `ValueError('Could not unpack long-long integer value')` for wrong input object type.
- `pamqp.decode.long_str` reads a 4-byte length prefix, decodes UTF-8 payloads to `str`, and returns raw `bytes` when UTF-8 decoding fails. Wrong input object type raises `ValueError('Could not unpack long string value')`.
- `pamqp.decode.octet` decodes one unsigned byte and raises `ValueError('Could not unpack octet value')` for wrong input object type.
- `pamqp.decode.short_int` decodes a signed 16-bit integer and raises `ValueError('Could not unpack short integer value')` for wrong input object type.
- `pamqp.decode.short_short_int` decodes a signed 8-bit integer and raises `ValueError('Could not unpack short-short integer value')` for wrong input object type.
- `pamqp.decode.short_short_uint` decodes an unsigned 8-bit integer and raises `ValueError('Could not unpack unsigned short-short integer value')` for wrong input object type.
- `pamqp.decode.short_str` reads a one-byte length prefix and UTF-8 decodes the payload; wrong input object type raises `ValueError('Could not unpack short string value')`.
- `pamqp.decode.timestamp` decodes an unsigned 64-bit epoch timestamp and returns a naive UTC `datetime.datetime`; wrong input object type raises `ValueError('Could not unpack timestamp value')`.

### Component: Primitive encoding

**Import Path**: `from pamqp import encode` then access functions as `encode.<name>`; this is the canonical tested form for `pamqp.encode.boolean`, `pamqp.encode.by_type`, `pamqp.encode.byte_array`, `pamqp.encode.decimal`, `pamqp.encode.double`, `pamqp.encode.floating_point`, `pamqp.encode.long_int`, `pamqp.encode.long_long_int`, `pamqp.encode.long_string`, `pamqp.encode.long_uint`, `pamqp.encode.octet`, `pamqp.encode.short_int`, `pamqp.encode.short_string`, `pamqp.encode.short_uint`, and `pamqp.encode.timestamp`.

#### Dispatcher: `pamqp.encode.by_type`

```python
def by_type(value: common.FieldValue, data_type: str) -> bytes: ...
```

- Dispatches by `str(data_type)`.
- Supported mapping: `'bytearray'` -> `pamqp.encode.byte_array`, `'double'` -> `pamqp.encode.double`, `'field_array'` -> field array encoder, `'long'` -> `pamqp.encode.long_uint`, `'longlong'` -> `pamqp.encode.long_long_int`, `'longstr'` -> `pamqp.encode.long_string`, `'octet'` -> `pamqp.encode.octet`, `'short'` -> `pamqp.encode.short_uint`, `'shortstr'` -> `pamqp.encode.short_string`, `'table'` -> field table encoder, `'timestamp'` -> `pamqp.encode.timestamp`, and `'void'` -> `None`.
- Raises `TypeError('Unknown type: {}'.format(value))` for an unknown `data_type`; the message formats the value, not the type-name argument.

#### Direct scalar encoder contracts

```python
def boolean(value: bool) -> bytes: ...
def byte_array(value: bytearray) -> bytes: ...
def decimal(value: decimal.Decimal) -> bytes: ...
def double(value: float) -> bytes: ...
def floating_point(value: float) -> bytes: ...
def long_int(value: int) -> bytes: ...
def long_uint(value: int) -> bytes: ...
def long_long_int(value: int) -> bytes: ...
def long_string(value: str) -> bytes: ...
def octet(value: int) -> bytes: ...
def short_int(value: int) -> bytes: ...
def short_uint(value: int) -> bytes: ...
def short_string(value: str) -> bytes: ...
def timestamp(value: typing.Union[datetime.datetime, time.struct_time]) -> bytes: ...
```

- `pamqp.encode.boolean` requires `bool`, returns `b'\x00'` or `b'\x01'`, and raises `TypeError('bool required, received {}'.format(type(value)))` otherwise.
- `pamqp.encode.byte_array` requires `bytearray` and emits a 4-byte unsigned length prefix plus payload; wrong type raises `TypeError('bytearray required, received {}'.format(type(value)))`.
- `pamqp.encode.decimal` requires `decimal.Decimal` and emits one unsigned decimals octet plus a signed 32-bit raw integer. If the decimal’s string form contains `.`, the number of digits after the dot is used as the decimals count before the normalized value is scaled; whole-number string forms use decimals `0`. Wrong type raises `TypeError('decimal.Decimal required, received {}'.format(type(value)))`.
- `pamqp.encode.double` and `pamqp.encode.floating_point` require `float`, producing 8-byte double and 4-byte single precision encodings respectively; both use `TypeError('float required, received {}'.format(type(value)))` for wrong types.
- `pamqp.encode.long_int` requires `int` in `-2147483648..2147483647`; wrong type raises `TypeError('int required, received {}'.format(type(value)))`, and out of range raises `TypeError('Long integer range: -2147483648 to 2147483647')`.
- `pamqp.encode.long_uint` requires `int` in `0..4294967295`; wrong type raises `TypeError('int required, received {}'.format(type(value)))`, and out of range raises `TypeError('Long unsigned-integer range: 0 to 4294967295')`.
- `pamqp.encode.long_long_int` requires `int` in `-9223372036854775808..9223372036854775807`; wrong type raises `TypeError('int required, received {}'.format(type(value)))`, and out of range raises `TypeError('long-long integer range: -9223372036854775808 to 9223372036854775807')`.
- `pamqp.encode.long_string` requires `str`, UTF-8 encodes it, and prefixes the byte length as an unsigned 32-bit integer; wrong type raises `TypeError('str required, received {}'.format(type(value)))`.
- `pamqp.encode.octet` requires `int` and packs it as an unsigned byte; wrong type raises `TypeError('int required, received {}'.format(type(value)))`. Range enforcement is left to the byte packing operation.
- `pamqp.encode.short_int` requires `int` in `-32768..32767`; wrong type raises `TypeError('int required, received {}'.format(type(value)))`, and out of range raises the exact message `TypeError('Short integer range: -32678 to 32767')`.
- `pamqp.encode.short_uint` requires `int` in `0..65535`; wrong type raises `TypeError('int required, received {}'.format(type(value)))`, and out of range raises `TypeError('Short unsigned integer range: 0 to 65535')`.
- `pamqp.encode.short_string` requires `str`, UTF-8 encodes it, and prefixes the byte length as one unsigned byte; wrong type raises `TypeError('str required, received {}'.format(type(value)))`.
- `pamqp.encode.timestamp` accepts `datetime.datetime` or `time.struct_time`. Naive datetimes are treated as UTC before encoding; `time.struct_time` is converted with UTC calendar semantics. Other types raise `TypeError('datetime.datetime or time.struct_time required, received {}'.format(type(value)))`.

### Component: Shared value and bit-packing notes

`common.FieldValue`, as exposed through these APIs, should accommodate `bool`, `bytes`, `bytearray`, `decimal.Decimal`, nested list/dict field values, `float`, `int`, `None`, `str`, and `datetime.datetime`. The codecs use shared binary struct layouts for signed and unsigned integer widths, floats, and timestamps; callers do not need to interact with those layouts directly.

Packed AMQP method bits are supported by the encoder-side helper `bit(value, byte, position)`, which combines a boolean-like integer into an existing octet and returns the updated integer byte. This helper is used by higher-level frame marshaling when consecutive AMQP `bit` fields share one octet.

## Field table and array serialization

This ability covers AMQP field-table and field-array payloads: `pamqp.encode` serializes Python mapping/list structures as length-prefixed composite values with per-item type tags, and `pamqp.decode` parses those embedded AMQP representations back into Python values, including recursive nested tables and arrays.

### Component: Encoding field tables, arrays, and tagged values

#### Function: `pamqp.encode.support_deprecated_rabbitmq`

**Import Path:** `from pamqp import encode` then call `encode.support_deprecated_rabbitmq(...)`

**Signature:**
```python
def support_deprecated_rabbitmq(enabled: bool = True) -> None: ...
```

**Behavior:** Mutates the public module variable `encode.DEPRECATED_RABBITMQ_SUPPORT`, which is initialized to `False`. The assigned value controls how `pamqp.encode.table_integer` chooses AMQP integer tags for field-table/array integers. The function returns `None` and performs no type validation or coercion beyond assigning the supplied `enabled` value.

#### Function: `pamqp.encode.table_integer`

**Import Path:** `from pamqp import encode` then call `encode.table_integer(...)`

**Signature:**
```python
def table_integer(value: int) -> bytes: ...
```

**Behavior:** Returns a type tag followed by the encoded integer payload. Selection is first-match, so overlapping positive ranges use the earlier/smaller form.

| Mode | First-match ranges and tags |
| --- | --- |
| `encode.DEPRECATED_RABBITMQ_SUPPORT is False` | `-128..127 -> b'b'`, `-32768..32767 -> b's'`, `0..65535 -> b'u'`, `-2147483648..2147483647 -> b'I'`, `0..4294967295 -> b'i'`, `-9223372036854775808..9223372036854775807 -> b'l'` |
| `encode.DEPRECATED_RABBITMQ_SUPPORT is True` | `-128..127 -> b'b'`, `-32768..32767 -> b's'`, `-2147483648..2147483647 -> b'I'`, `-9223372036854775808..9223372036854775807 -> b'l'` |

**Raises:** Values outside signed 64-bit range raise `TypeError('Unsupported numeric value: {}'.format(value))`. The function does not pre-validate that `value` is an `int`; non-comparable values may raise ordinary Python comparison errors. The `b'b'` branch uses the unsigned one-octet encoder, so negative values selected by that branch surface the underlying packing error rather than the custom unsupported-value message.

#### Shared Python value to embedded AMQP tag mapping

`pamqp.encode.field_array` and `pamqp.encode.field_table` use the same embedded-value mapping for array elements and table values:

| Python value category | AMQP tag / payload behavior |
| --- | --- |
| `bool` | `b't'` plus boolean payload; this check must happen before `int` |
| `int` | result of `pamqp.encode.table_integer(value)` |
| `decimal.Decimal` | `b'D'` plus AMQP decimal payload |
| `float` | `b'f'` plus AMQP single-precision floating-point payload |
| `str` | `b'S'` plus AMQP long-string payload |
| `datetime.datetime` or `time.struct_time` | `b'T'` plus timestamp payload |
| `dict` | `b'F'` plus nested field-table payload |
| `list` | `b'A'` plus nested field-array payload |
| `bytearray` | `b'x'` plus length-prefixed byte-array payload |
| `None` | `b'V'` with no payload |

Plain `bytes` values are not accepted by this embedded-value encoder. Unsupported values raise `TypeError('Unknown type: {} ({!r})'.format(type(value), value))`; when this happens inside `pamqp.encode.field_table`, the error is wrapped with key context as described below.

#### Function: `pamqp.encode.field_array`

**Import Path:** `from pamqp import encode` then call `encode.field_array(...)`

**Signature:**
```python
def field_array(value: common.FieldArray) -> bytes: ...
```

**Returns:** A 4-byte unsigned length prefix followed by each list item encoded as an embedded tagged value. Nested arrays and tables are encoded recursively.

**Raises:** If `value` is not a `list`, raises `TypeError('list of values required, received {}'.format(type(value)))`. Unsupported element values propagate `TypeError` from the embedded-value mapping.

#### Function: `pamqp.encode.field_table`

**Import Path:** `from pamqp import encode` then call `encode.field_table(...)`

**Signature:**
```python
def field_table(value: common.FieldTable) -> bytes: ...
```

**Returns:** A 4-byte unsigned length prefix followed by key/value entries. All falsy `value` inputs, including `None`, `{}`, `False`, `0`, and `''`, encode as the empty table `b'\x00\x00\x00\x00'`. Truthy table inputs must be `dict` instances.

**Entry behavior:** Entries are serialized in deterministic sorted-key order. Keys are expected to be Python `str` values because they are encoded as AMQP short strings. Keys longer than 128 characters are truncated to the first 128 characters before serialization, and a warning is logged for the truncation. Values use the shared embedded-value mapping above.

**Raises:**
- Truthy non-dict input raises `TypeError('dict required, received {}'.format(type(value)))`.
- If a table value cannot be encoded and raises `TypeError`, the public error is `TypeError('{} error: {}/'.format(key, inner_error))`, including the trailing slash.

### Component: Decoding embedded values, arrays, and tables

#### Function: `pamqp.decode.embedded_value`

**Import Path:** `from pamqp import decode` then call `decode.embedded_value(...)`

**Signature:**
```python
def embedded_value(value: bytes) -> typing.Tuple[int, common.FieldValue]: ...
```

**Behavior:** Decodes one embedded field-table/field-array value by reading the first byte as the AMQP type tag. Empty input is special: `b''` returns `(0, None)`. For any recognized tag, the returned consumed count is `1 +` the consumed count reported by the tag’s payload decoder; for void tags this means `b'V'` and `b'\x00'` both return `(1, None)`.

**Accepted tags:** `b't'` boolean; `b'b'` signed 8-bit integer; `b'B'` unsigned 8-bit integer; `b's'` signed 16-bit integer; `b'u'` unsigned 16-bit integer; `b'I'` signed 32-bit integer; `b'i'` unsigned 32-bit integer; `b'l'` signed 64-bit integer; `b'L'` signed 64-bit integer alias; `b'f'` single-precision float; `b'd'` double-precision float; `b'D'` decimal; `b'S'` long string; `b'A'` field array; `b'T'` timestamp; `b'F'` field table; `b'V'` void; `b'\x00'` void; and `b'x'` byte array.

**Returns:** Values may be `bool`, `int`, `float`, `decimal.Decimal`, naive UTC `datetime.datetime`, `str`, raw `bytes` for non-UTF-8 long strings, `bytearray`, `list`, `dict`, or `None`, depending on the tag and scalar decoder behavior.

**Raises:** Unknown leading tags raise `ValueError('Unknown type: {!r}'.format(value[:1]))`.

#### Function: `pamqp.decode.field_array`

**Import Path:** `from pamqp import decode` then call `decode.field_array(...)`

**Signature:**
```python
def field_array(value: bytes) -> typing.Tuple[int, common.FieldArray]: ...
```

**Behavior:** Reads a 4-byte declared payload length, then repeatedly decodes embedded values until that declared array payload has been consumed. It trusts the declared length; the consumed count returned is the final offset, including the 4-byte length prefix, and for a complete array payload equals `len(value)`. Extra bytes after the declared payload are not part of the returned list.

**Raises:** Wrong-type/`None` input that cannot be unpacked is normalized to `ValueError('Could not unpack data')`.

#### Function: `pamqp.decode.field_table`

**Import Path:** `from pamqp import decode` then call `decode.field_table(...)`

**Signature:**
```python
def field_table(value: bytes) -> typing.Tuple[int, common.FieldTable]: ...
```

**Behavior:** Reads a 4-byte declared table length and decodes entries as: one-byte key length, UTF-8 key bytes, then one embedded tagged value. Returned keys are Python `str` values. The consumed count is the declared table end offset (`4 + declared_length`), so it equals `len(value)` for complete payloads without trailing bytes. If duplicate keys are present on the wire, later decoded values overwrite earlier values in the returned `dict`.

**Raises:** Wrong-type/`None` input that cannot be unpacked is normalized to `ValueError('Could not unpack data')`.

### Cross-module notes

These direct functions also participate in the primitive dispatchers: `encode.by_type(..., 'field_array')`, `encode.by_type(..., 'table')`, `decode.by_type(..., 'array')`, and `decode.by_type(..., 'table')` delegate to the same array/table behavior. Long-string, timestamp, decimal, float, and byte-array payload semantics are inherited from the primitive codecs documented for `pamqp.encode` and `pamqp.decode`; in particular, decoded long strings are `str` when UTF-8 decoding succeeds and raw `bytes` otherwise. Round-tripping table keys longer than 128 characters is intentionally lossy because `pamqp.encode.field_table` truncates them before serialization.

## Frame and property base models

This ability defines the shared model layer used by generated AMQP method classes and Basic message-property objects. `pamqp.base._AMQData` provides ordered attribute/type metadata and mapping-like inspection, `pamqp.base.Frame` adds generic method-payload marshaling, and `BasicProperties` adds content-property flag/value handling.

### Component: Ordered AMQP data metadata

**Import Path:** `from pamqp.base import _AMQData`

#### Class: `pamqp.base._AMQData`

Base class for AMQP method frames and property containers. Subclasses describe their wire layout with an ordered `__slots__` list and class attributes named `_<field_name>` whose values are AMQP type names such as `'shortstr'`, `'bit'`, or `'table'`. The optional `name` class attribute controls display; the base default is `'_AMQData'`.

**Signatures:**
```python
class _AMQData:
    name: str = '_AMQData'
    __slots__: list = []

    @classmethod
    def amqp_type(cls, attr: str) -> str: ...

    @classmethod
    def attributes(cls) -> list: ...
```

**Required behavior:**
- `pamqp.base._AMQData.amqp_type(attr)` returns `getattr(cls, '_' + attr)`. If the subclass has no matching type attribute, the resulting `AttributeError` propagates.
- `pamqp.base._AMQData.attributes()` returns `cls.__slots__` unchanged, preserving declaration order.
- `item in obj` checks whether `item` is present in `obj.__slots__`.
- `obj['field']` returns `getattr(obj, 'field')`; missing or unset attributes therefore raise `AttributeError`, not `KeyError`.
- Iteration yields `(slot_name, getattr(obj, slot_name))` for every slot in slot order. Consequently, `dict(obj)` requires all slotted attributes to be set.
- `len(obj)` is `len(obj.__slots__)`.
- `repr(obj)` has the shape `<{name} object at 0x...>`, using the instance’s class-level `name` value.

### Component: Generic AMQP method-payload model

**Import Path:** `from pamqp.base import Frame`

#### Class: `pamqp.base.Frame`

`pamqp.base.Frame` extends `_AMQData` for AMQP method classes. Concrete command classes supply protocol metadata such as `frame_id`, `index`, `synchronous`, `valid_responses`, ordered `__slots__`, and per-slot AMQP type declarations.

**Signatures:**
```python
class Frame(_AMQData):
    frame_id: int = 0
    index: int = 0
    synchronous: bool = False
    valid_responses: list = []

    def marshal(self) -> bytes: ...
    def unmarshal(self, data: bytes) -> None: ...
    def validate(self) -> None: ...
```

##### `pamqp.base.Frame.marshal`

Returns only the encoded AMQP method-argument payload. The outer frame layer is responsible for adding the method index and AMQP frame envelope.

**Behavior and errors:**
- Calls `self.validate()` before encoding; exceptions from subclass validation are propagated unchanged.
- Encodes fields in `self.__slots__` order, using `self.amqp_type(field_name)` to select the AMQP type and `pamqp.encode.by_type(...)` for non-bit values.
- Reads each field value with `getattr(self, field_name, 0)`, so an unset field defaults to `0` during marshaling.
- Adjacent fields declared as AMQP type `'bit'` are packed least-significant-bit first into shared octets. A bit run is emitted when a non-bit field follows or when the slot list ends.
- Encoding/type errors from the primitive encoders propagate unchanged.

##### `pamqp.base.Frame.unmarshal`

Mutates the existing instance by decoding a raw method-argument payload; it does not return a byte count and does not call `validate()`.

**Behavior and errors:**
- Decodes slots in `self.__slots__` order, using `pamqp.decode.by_type(data, data_type, offset)`.
- Adjacent `'bit'` fields are read from the same source octet in bit-position order; normal byte-oriented decoding resumes after the bit run.
- Each decoded value is assigned with `setattr(self, field_name, value)`.
- Decode failures from the primitive decoders propagate from this method; higher-level frame parsing may wrap them separately.

### Component: Basic content-property base model

**Import Path:** `from pamqp.base import BasicProperties`

#### Class: `pamqp.base.BasicProperties`

`BasicProperties` is the exposed base class for `commands.Basic.Properties`. It inherits the slot ordering, type metadata, mapping-like access, and representation behavior from `_AMQData`, and adds AMQP content-property flag handling.

**Signatures:**
```python
class BasicProperties(_AMQData):
    flags: dict[str, int] = {}
    name: str = 'BasicProperties'

    def __eq__(self, other: object) -> bool: ...
    def encode_property(self, name: str, value: common.FieldValue) -> bytes: ...
    def marshal(self) -> bytes: ...
    def unmarshal(self, flags: int, data: bytes) -> None: ...
    def validate(self) -> None: ...
```

**Behavior and errors:**
- Subclasses define `flags` as a mapping from property name to its AMQP property-flag bit, alongside `__slots__` and `_<property>` AMQP type markers.
- Equality is defined only against another `BasicProperties` instance. Comparing to any unrelated object raises `NotImplementedError`; otherwise equality requires every slotted attribute on `self` to equal the corresponding attribute on `other` (missing attributes on `other` compare as `None`).
- `encode_property(name, value)` encodes one property using `pamqp.encode.by_type(value, self.amqp_type(name))` and propagates encoder errors.
- `marshal()` builds the content-property payload: 16-bit big-endian property flag word(s), followed by encoded property values in slot order. A property is present only when its value is neither `None` nor `''`; empty strings are not flagged or encoded. With no present properties, the payload is an empty flag word (`b'\x00\x00'`).
- `unmarshal(flags, data)` decodes and assigns only the properties whose bits are set in `flags`, in slot order. Properties whose bits are not set remain unchanged on the existing object.
- `validate()` enforces shared Basic property constraints: `cluster_id` must be `''`, otherwise `ValueError('cluster_id must be empty')`; when `delivery_mode` is not `None`, it must be `1` or `2`, otherwise `ValueError('Invalid delivery_mode value: <value>')`.

These base classes are consumed by `pamqp.commands` method classes and by `pamqp.header.ContentHeader` through `commands.Basic.Properties`; their slot ordering and AMQP type metadata are therefore part of the protocol serialization contract.

## Wire-level frame marshaling

This ability is the AMQP 0-9-1 wire framing boundary: it wraps protocol objects into complete byte frames for transport and parses bytes at a frame boundary back into protocol header, method, content-header, content-body, or heartbeat objects.

### Component: Public frame module entry points

The canonical public import form for this ability is:

**Import Path**: `from pamqp import frame`, then call `frame.marshal(...)` and `frame.unmarshal(...)`.

Direct function imports are also valid because the module exists: `from pamqp.frame import marshal, unmarshal`.

#### Function: `pamqp.frame.marshal`

**Signature:**
```python
def marshal(frame_value: FrameTypes, channel_id: int) -> bytes: ...
```

**Parameters:**
- `frame_value`: one of the supported frame object categories: an AMQP method object derived from `pamqp.base.Frame`, a `ContentHeader`, a `ContentBody`, a `ProtocolHeader`, or a `Heartbeat`.
- `channel_id`: channel number encoded into ordinary method, content-header, and content-body frame envelopes.

**Returns:**
- Complete wire bytes for exactly one frame.

**Raises:**
- `ValueError` for unsupported objects, with exact message `Could not determine frame type: {frame_value}` where `{frame_value}` is the object formatted with normal string formatting.

**Notes (Logic & Behavior):**
- `ProtocolHeader` is not wrapped in a normal AMQP frame envelope. Its own `marshal()` bytes are returned directly, so the result has no encoded channel.
- `Heartbeat` is also returned from its own `marshal()` output. The encoded heartbeat is fixed as frame type `8`, channel `0`, payload size `0`, and final byte `0xCE`; the passed `channel_id` is not represented in the result.
- Ordinary frames use this wire layout: 1-byte frame type, 2-byte channel, 4-byte payload length, payload bytes, and final octet `0xCE`.
- Method frames use frame type `1`. Their payload begins with the method object’s 4-byte big-endian method index, followed by the method argument bytes returned by the method object’s own `marshal()`.
- Content-header frames use frame type `2` and the payload produced by the content-header object.
- Content-body frames use frame type `3` and the raw body payload produced by the content-body object.

#### Function: `pamqp.frame.unmarshal`

**Signature:**
```python
def unmarshal(data_in: bytes) -> typing.Tuple[int, int, FrameTypes]: ...
```

**Parameters:**
- `data_in`: bytes beginning at an AMQP frame boundary.

**Returns:**
- `(bytes_consumed, channel_id, frame_obj)`.
- For a protocol header, `bytes_consumed == 8` and `channel_id == 0`.
- For a heartbeat, `bytes_consumed == 8` and `channel_id` is the channel value from the parsed frame header, normally `0` for valid heartbeat bytes.
- For ordinary method, content-header, and content-body frames, `bytes_consumed == 7 + frame_size + 1`, where `frame_size` is the 4-byte size field from the frame header.

**Raises:**
- `pamqp.exceptions.UnmarshalingException` for malformed frame data, unknown frame types, and unknown method indexes, except for lower-level unpacking failures that occur before a method object can be identified.

**Notes (Logic & Behavior):**
- Protocol-header detection has priority: if `data_in[0:4] == b'AMQP'`, `pamqp.frame.unmarshal` immediately attempts to decode a `ProtocolHeader`. On success it returns `(8, 0, protocol_header)`.
- A malformed protocol header is wrapped as an `UnmarshalingException` whose string is exactly shaped like `Could not unmarshal <class 'pamqp.header.ProtocolHeader'> frame: Could not unpack protocol header from ...`.
- For normal frames, the first 7 bytes are interpreted as frame type, channel id, and frame size. An incomplete low-level header, or any non-heartbeat frame with `frame_size == 0`, raises `UnmarshalingException('Unknown', 'No frame size')`, whose string is `Could not unmarshal Unknown frame: No frame size`.
- A heartbeat is recognized when the parsed frame type is `8` and frame size is `0`; it returns a new heartbeat object.
- If the full ordinary frame has not arrived, raise `UnmarshalingException('Unknown', 'Not all data received')`.
- If the final ordinary-frame octet at the calculated end position is not `0xCE`, raise `UnmarshalingException('Unknown', 'Last byte error')`.
- Method frames decode the leading 4-byte method index and resolve it through the command-class registry. Unknown indexes raise `UnmarshalingException('Unknown', 'Unknown method index: N')`, producing the string `Could not unmarshal Unknown frame: Unknown method index: N`.
- A recognized method whose argument payload fails during struct/unpack-style decoding is raised as `UnmarshalingException(method_instance, error)`, so the string begins with `Could not unmarshal <... object at ...> frame:`.
- Content-header unpack failures are wrapped as `UnmarshalingException('ContentHeader', error)`, so the string begins with `Could not unmarshal ContentHeader frame:`.
- Unsupported nonzero frame types raise `UnmarshalingException('Unknown', 'Unknown frame type: N')`.

### Component: Decoded frame object schemas

`pamqp.frame.unmarshal` returns concrete frame objects, not raw payload tuples:

- Protocol header result: exposes `name == 'ProtocolHeader'`, plus `major_version`, `minor_version`, and `revision`.
- Method result: an instance of the resolved AMQP command class; it exposes that command’s `name` and mapping-style iteration inherited from the method model, so `dict(frame_obj)` gives decoded method arguments.
- Content-header result: exposes `name == 'ContentHeader'`, `class_id`, `weight`, `body_size`, and `properties`.
- Content-body result: exposes `name == 'ContentBody'`, `.value == raw_payload`, and `len(frame_obj) == len(raw_payload)` for non-empty payloads.
- Heartbeat result: exposes `name == 'Heartbeat'`.

The frame layer depends on method objects to encode/decode only their method arguments, while the frame layer itself owns the outer AMQP envelope, frame-end validation, method-index prefixing, and dispatch by method index.

## Protocol header and heartbeat frames

This ability covers the two AMQP wire-level frame forms that are not ordinary method/content frames: the initial protocol preamble and the fixed heartbeat frame. `pamqp.header.ProtocolHeader` starts protocol negotiation, and `pamqp.heartbeat.Heartbeat` represents the zero-payload keepalive traffic used after negotiation.

### Component: Protocol preamble

#### Class: `pamqp.header.ProtocolHeader`

**Import Path:** primary tested/public form is `from pamqp import header`, then `header.ProtocolHeader`. The class also exists as `pamqp.header.ProtocolHeader` and may be imported with `from pamqp.header import ProtocolHeader`.

**Signature:**
```python
class ProtocolHeader:
    def __init__(
        self,
        major_version: int = constants.VERSION[0],
        minor_version: int = constants.VERSION[1],
        revision: int = constants.VERSION[2],
    ) -> None: ...
```

**Description:**
Represents the AMQP protocol header sent before normal framed traffic begins. The default protocol version is `constants.VERSION == (0, 9, 1)`.

**Public attributes:**
- `name == 'ProtocolHeader'`
- `major_version`, `minor_version`, and `revision`, set from constructor arguments or by unmarshaling.

##### `pamqp.header.ProtocolHeader.marshal`

**Signature:**
```python
def marshal(self) -> bytes: ...
```

**Returns:**
- The full 8-byte protocol preamble: `constants.AMQP` (`b'AMQP'`), one reserved zero octet, then `major_version`, `minor_version`, and `revision`.
- With defaults, returns exactly `b'AMQP\x00\x00\t\x01'`.

##### `pamqp.header.ProtocolHeader.unmarshal`

**Signature:**
```python
def unmarshal(self, data: bytes) -> int: ...
```

**Parameters:**
- `data`: bytes containing a complete AMQP protocol header-shaped value.

**Returns:**
- `8` on success.

**Raises:**
- `ValueError` if the version triplet cannot be read, with message `Could not unpack protocol header from {data!r}`.

**Notes (Logic & Behavior):**
- Mutates the existing instance by assigning `major_version`, `minor_version`, and `revision` from the header’s version fields.
- Prefix recognition is the frame layer’s responsibility: `pamqp.frame.unmarshal(...)` checks for the leading `b'AMQP'` before constructing a `ProtocolHeader` and calling this method.
- `pamqp.frame.unmarshal(b'AMQP\x00\x00\t\x01')` returns `(8, 0, frame_obj)` where `frame_obj.name == 'ProtocolHeader'` and `(frame_obj.major_version, frame_obj.minor_version, frame_obj.revision) == (0, 9, 1)`.
- If protocol-header decoding fails through `pamqp.frame.unmarshal(...)`, the visible exception is `pamqp.exceptions.UnmarshalingException` constructed with `header.ProtocolHeader` and the underlying error. Its string uses the standard format `Could not unmarshal <class 'pamqp.header.ProtocolHeader'> frame: <error>`; for example, truncated input `b'AMQP\x00\x00\t'` produces `Could not unmarshal <class 'pamqp.header.ProtocolHeader'> frame: Could not unpack protocol header from b'AMQP\x00\x00\t'`.

### Component: Heartbeat keepalive frame

#### Class: `pamqp.heartbeat.Heartbeat`

**Import Path:** primary tested/public form is `from pamqp import heartbeat`, then `heartbeat.Heartbeat`. The class also exists as `pamqp.heartbeat.Heartbeat` and may be imported with `from pamqp.heartbeat import Heartbeat`.

**Signature:**
```python
class Heartbeat:
    name: str = 'Heartbeat'

    @classmethod
    def marshal(cls) -> bytes: ...
```

**Description:**
Represents an AMQP heartbeat frame. It has no constructor parameters and no required per-instance state beyond the class-level identity and fixed encoded frame value.

**Public attributes:**
- `name == 'Heartbeat'`
- `value == b'\x08\x00\x00\x00\x00\x00\x00\xce'`, the complete canonical heartbeat frame.

##### `pamqp.heartbeat.Heartbeat.marshal`

**Signature:**
```python
@classmethod
def marshal(cls) -> bytes: ...
```

**Returns:**
- The fixed 8-byte heartbeat frame `b'\x08\x00\x00\x00\x00\x00\x00\xce'`, representing frame type `constants.FRAME_HEARTBEAT` (`8`), channel `0`, payload size `0`, and frame-end octet `0xce`.

**Notes (Logic & Behavior):**
- `marshal` is a class method and must work when called as either `Heartbeat.marshal()` or on an instance such as `heartbeat.Heartbeat().marshal()`.
- `pamqp.frame.unmarshal(b'\x08\x00\x00\x00\x00\x00\x00\xce')` returns `(8, 0, frame_obj)` where `frame_obj` is a `pamqp.heartbeat.Heartbeat` instance and `frame_obj.name == 'Heartbeat'`.
- The frame parser recognizes heartbeat traffic by frame type `8` with payload size `0`; the returned channel is the channel number parsed from the frame header. The canonical marshaled heartbeat uses channel `0`.

### Component: Interaction with `pamqp.frame`

`pamqp.frame.marshal(...)` accepts both `pamqp.header.ProtocolHeader` and `pamqp.heartbeat.Heartbeat` objects. For these two types it returns their `marshal()` bytes directly, without adding the normal method/content frame envelope and without using the supplied `channel_id` argument. Thus:

- `pamqp.frame.marshal(header.ProtocolHeader(), 0) == b'AMQP\x00\x00\t\x01'`
- `pamqp.frame.marshal(heartbeat.Heartbeat(), 0) == b'\x08\x00\x00\x00\x00\x00\x00\xce'`

These contracts make `pamqp.header.ProtocolHeader.marshal`, `pamqp.header.ProtocolHeader.unmarshal`, and `pamqp.heartbeat.Heartbeat.marshal` the dedicated object-level APIs for the AMQP preamble and heartbeat frame while preserving normal use through the shared frame boundary.

## Content headers and message bodies

This ability covers the AMQP frame payload objects that carry message content: `pamqp.header.ContentHeader` declares the total body size and Basic message properties, while `pamqp.body.ContentBody` carries one raw body-frame payload. These objects are used by `pamqp.frame` for content-header frames (`FRAME_HEADER`, type `2`) and content-body frames (`FRAME_BODY`, type `3`).

### Component: Raw content body payloads

#### Class: `pamqp.body.ContentBody`

**Import Path:** primary tested form is `from pamqp import body` then `body.ContentBody`; direct submodule import `from pamqp.body import ContentBody` is also supported.

**Signature:**
```python
class ContentBody:
    def __init__(self, value: bytes) -> None: ...
```

**Role:**
`pamqp.body.ContentBody` is a thin holder for the payload bytes of one AMQP content-body frame. The outer frame header, channel id, payload length, and frame-end byte are added or removed by `pamqp.frame`, not by this class.

**Public state:**
- `name = 'ContentBody'`
- `value`: the payload object supplied to the constructor or later assigned by `unmarshal`.

**Methods:**

```python
def marshal(self) -> bytes: ...
```
- `pamqp.body.ContentBody.marshal` returns `self.value` unchanged.
- No AMQP scalar/property encoding is performed here.
- The class itself does not validate or coerce the payload type; it stores and returns the provided value.

```python
def unmarshal(self, data: bytes) -> None: ...
```
- `pamqp.body.ContentBody.unmarshal` mutates the existing instance by setting `self.value = data`.
- It returns `None` and does not wrap errors in protocol-specific exceptions.
- `pamqp.frame.unmarshal` constructs `ContentBody(b'')` for a body frame and then calls this method with the raw frame payload.

```python
def __len__(self) -> int: ...
```
- Returns `len(self.value)` when `self.value` is truthy; otherwise returns `0`.
- A `ContentBody` containing `b'TEST'` therefore has length `4` and marshals to `b'TEST'` as the body-frame payload.

### Component: Content header frames and Basic properties

#### Class: `pamqp.header.ContentHeader`

**Import Path:** primary tested form is `from pamqp import header` then `header.ContentHeader`; direct submodule import `from pamqp.header import ContentHeader` is also supported.

**Signature:**
```python
class ContentHeader:
    def __init__(
        self,
        weight: int = 0,
        body_size: int = 0,
        properties: typing.Optional[commands.Basic.Properties] = None,
    ) -> None: ...
```

**Role:**
`pamqp.header.ContentHeader` models the AMQP content-header payload that follows `Basic.Deliver`, `Basic.GetOk`, or `Basic.Return`/publish-related method frames and precedes the associated content-body frames. It is specific to Basic-class content in this repository.

**Public state:**
- `name = 'ContentHeader'`
- `class_id`: initialized to `None` by construction; populated only by `pamqp.header.ContentHeader.unmarshal` from incoming bytes. `marshal()` does not read or update this attribute.
- `weight`: stored from the constructor and populated by `unmarshal`; AMQP treats this field as unused.
- `body_size`: total message-body size in bytes across following body frames.
- `properties`: the supplied `commands.Basic.Properties`-compatible object, or a newly created `commands.Basic.Properties()` when omitted.

**Methods:**

```python
def marshal(self) -> bytes: ...
```
- `pamqp.header.ContentHeader.marshal` returns the content-header payload, not the full AMQP frame envelope.
- The fixed header portion is, in order: 2-byte Basic class id (`commands.Basic.frame_id`, value `60` / `0x003c`), a 2-byte serialized weight field of zero, and an 8-byte unsigned body size.
- The serialized class id is always the Basic class id; `self.class_id` is not serialized.
- The serialized weight field is always zero; `self.weight` is not serialized even if a nonzero weight was passed to the constructor.
- The fixed portion is followed by `self.properties.marshal()`, which supplies the property flag word(s) and encoded property values. With default properties and `body_size=10`, the payload contains class id `0x003c`, zero weight, body size `10`, and empty property flags.

```python
def unmarshal(self, data: bytes) -> None: ...
```
- `pamqp.header.ContentHeader.unmarshal` mutates the existing instance in place and returns `None`.
- It reads the incoming fixed header into `self.class_id`, `self.weight`, and `self.body_size`.
- It then reads property flags from the remaining property block using `pamqp.header.ContentHeader._get_flags` and decodes the property values into the already-attached `self.properties` object by calling `self.properties.unmarshal(flags, remaining_property_bytes)`.
- It does not replace `self.properties` with a new object during unmarshaling; callers that provide a compatible properties object keep that object identity.
- Direct failures from malformed data are allowed to propagate from the underlying binary/property decoders. When reached through `pamqp.frame.unmarshal`, malformed content-header payloads that fail during header unmarshaling are reported as `pamqp.exceptions.UnmarshalingException` whose string begins with `Could not unmarshal ContentHeader frame:`.

```python
@staticmethod
def _get_flags(data: bytes) -> typing.Tuple[int, int]: ...
```
- `pamqp.header.ContentHeader._get_flags` consumes one or more 16-bit AMQP property-flag words from the start of `data` and returns `(bytes_consumed, flags)`.
- Each flag word is decoded using the same signed short-integer decoding used elsewhere in `pamqp.decode`; property blocks with high bits set can therefore yield a negative combined integer such as `-4` for the flag word `b'\xff\xfc'`.
- The low bit of a flag word is the continuation indicator: when it is set, another flag word follows; when it is clear, flag parsing stops.
- The returned offset is intended to split a Basic properties block into `flags` and `data[offset:]` for `commands.Basic.Properties.unmarshal(flags, ...)`.

**Cross-module contract:**
- `properties` must be compatible with `commands.Basic.Properties.marshal() -> bytes` and `commands.Basic.Properties.unmarshal(flags: int, data: bytes) -> None`.
- A successful content-header round trip preserves `body_size` and decodes the Basic properties according to the property flag/value behavior documented for `pamqp.commands.Basic.Properties`.
- `pamqp.frame.marshal(header.ContentHeader(...), channel_id)` wraps `ContentHeader.marshal()` as a content-header frame, while `pamqp.frame.unmarshal(...)` creates `ContentHeader()`, calls `pamqp.header.ContentHeader.unmarshal`, and returns the mutated object.

## Connection and channel commands

This ability covers the AMQP method-frame classes in `pamqp.commands` that negotiate connections, manage channels, signal connection blocking, and rotate connection secrets. These classes are `pamqp.base.Frame` subclasses: their declared field order drives mapping-style inspection, method-payload marshaling, and `pamqp.frame` dispatch by method `index`.

### Component: Public access and namespace containers

**Primary Import Path:** `from pamqp import commands`, then access `commands.Connection`, `commands.Connection.Start`, `commands.Channel.Open`, etc.
**Additional supported form:** `from pamqp.commands import Connection, Channel`.

`pamqp.commands.Connection` and `pamqp.commands.Channel` are method-family namespaces, not sendable method frames. Each has `__slots__ = []` and class metadata used to group nested methods:

- `pamqp.commands.Connection`: `frame_id = 10`, `index = 0x000A0000`
- `pamqp.commands.Channel`: `frame_id = 20`, `index = 0x00140000`

All nested method classes below expose fields through `obj['field']`, membership checks, `len(obj)`, iteration as `(name, value)` pairs, `amqp_type(field)`, `marshal()`, and in-place `unmarshal(data)` inherited from `pamqp.base.Frame`.

### Component: Connection command family

**Import Path:** `from pamqp import commands`; access as `commands.Connection.<Method>`.

#### Constructor signatures

```python
commands.Connection.Start(version_major: int = 0, version_minor: int = 9, server_properties: Optional[pamqp.common.FieldTable] = None, mechanisms: str = 'PLAIN', locales: str = 'en_US')
commands.Connection.StartOk(client_properties: Optional[pamqp.common.FieldTable] = None, mechanism: str = 'PLAIN', response: str = '', locale: str = 'en_US')
commands.Connection.Secure(challenge: Optional[str] = None)
commands.Connection.SecureOk(response: Optional[str] = None)
commands.Connection.Tune(channel_max: int = 0, frame_max: int = 0, heartbeat: int = 0)
commands.Connection.TuneOk(channel_max: int = 0, frame_max: int = 0, heartbeat: int = 0)
commands.Connection.Open(virtual_host: str = '/', capabilities: str = '', insist: bool = False)
commands.Connection.OpenOk(known_hosts: str = '')
commands.Connection.Close(reply_code: Optional[int] = None, reply_text: str = '', class_id: Optional[int] = None, method_id: Optional[int] = None)
commands.Connection.CloseOk()
commands.Connection.Blocked(reason: str = '')
commands.Connection.Unblocked()
commands.Connection.UpdateSecret(new_secret: Optional[str] = None, reason: Optional[str] = None)
commands.Connection.UpdateSecretOk()
```

#### Metadata and field schema

| Class | `name` | `frame_id` / `index` | Sync / responses | Ordered fields: AMQP type = constructor default |
| --- | --- | --- | --- | --- |
| `pamqp.commands.Connection.Start` | `'Connection.Start'` | `10` / `0x000A000A` | `True`; `['Connection.StartOk']` | `version_major: octet = 0`, `version_minor: octet = 9`, `server_properties: table = {}`, `mechanisms: longstr = 'PLAIN'`, `locales: longstr = 'en_US'` |
| `pamqp.commands.Connection.StartOk` | `'Connection.StartOk'` | `11` / `0x000A000B` | `False` | `client_properties: table = {}`, `mechanism: shortstr = 'PLAIN'`, `response: longstr = ''`, `locale: shortstr = 'en_US'` |
| `pamqp.commands.Connection.Secure` | `'Connection.Secure'` | `20` / `0x000A0014` | `True`; `['Connection.SecureOk']` | `challenge: longstr = None` |
| `pamqp.commands.Connection.SecureOk` | `'Connection.SecureOk'` | `21` / `0x000A0015` | `False` | `response: longstr = None` |
| `pamqp.commands.Connection.Tune` | `'Connection.Tune'` | `30` / `0x000A001E` | `True`; `['Connection.TuneOk']` | `channel_max: short = 0`, `frame_max: long = 0`, `heartbeat: short = 0` |
| `pamqp.commands.Connection.TuneOk` | `'Connection.TuneOk'` | `31` / `0x000A001F` | `False` | `channel_max: short = 0`, `frame_max: long = 0`, `heartbeat: short = 0` |
| `pamqp.commands.Connection.Open` | `'Connection.Open'` | `40` / `0x000A0028` | `True`; `['Connection.OpenOk']` | `virtual_host: shortstr = '/'`, `capabilities: shortstr = ''`, `insist: bit = False` |
| `pamqp.commands.Connection.OpenOk` | `'Connection.OpenOk'` | `41` / `0x000A0029` | `False` | `known_hosts: shortstr = ''` |
| `pamqp.commands.Connection.Close` | `'Connection.Close'` | `50` / `0x000A0032` | `True`; `['Connection.CloseOk']` | `reply_code: short = None`, `reply_text: shortstr = ''`, `class_id: short = None`, `method_id: short = None` |
| `pamqp.commands.Connection.CloseOk` | `'Connection.CloseOk'` | `51` / `0x000A0033` | `False` | no fields; `len(...) == 0`, `dict(...) == {}` |
| `pamqp.commands.Connection.Blocked` | `'Connection.Blocked'` | `60` / `0x000A003C` | `False` | `reason: shortstr = ''` |
| `pamqp.commands.Connection.Unblocked` | `'Connection.Unblocked'` | `61` / `0x000A003D` | `False` | no fields; `len(...) == 0`, `dict(...) == {}` |
| `pamqp.commands.Connection.UpdateSecret` | `'Connection.UpdateSecret'` | `70` / `0x000A0046` | `True`; `['Connection.UpdateSecretOk']` | `new_secret: longstr = None`, `reason: shortstr = None` |
| `pamqp.commands.Connection.UpdateSecretOk` | `'Connection.UpdateSecretOk'` | `71` / `0x000A0047` | `False` | no fields; `len(...) == 0`, `dict(...) == {}` |

**Normalization and validation:**

- `Start` stores `server_properties = server_properties or {}`; `StartOk` stores `client_properties = client_properties or {}`.
- `Connection.Close` stores `reply_text = reply_text or ''`; `reply_code`, `class_id`, and `method_id` default to `None`.
- Only `Connection.Open` and `Connection.OpenOk` validate during construction among these connection classes.
- `Connection.Open.validate()` raises:
  - `ValueError('Max length exceeded for virtual_host')` when `virtual_host` is not `None` and longer than 127 characters.
  - `ValueError('capabilities must be empty')` when `capabilities` is not `None` and not `''`.
  - `ValueError('insist must be False')` when `insist` is not `None` and not `False`.
- `Connection.OpenOk.validate()` raises `ValueError('known_hosts must be empty')` when `known_hosts` is not `None` and not `''`.

### Component: Channel command family

**Import Path:** `from pamqp import commands`; access as `commands.Channel.<Method>`.

#### Constructor signatures

```python
commands.Channel.Open(out_of_band: str = '0')
commands.Channel.OpenOk(channel_id: str = '0')
commands.Channel.Flow(active: Optional[bool] = None)
commands.Channel.FlowOk(active: Optional[bool] = None)
commands.Channel.Close(reply_code: Optional[int] = None, reply_text: str = '', class_id: Optional[int] = None, method_id: Optional[int] = None)
commands.Channel.CloseOk()
```

#### Metadata and field schema

| Class | `name` | `frame_id` / `index` | Sync / responses | Ordered fields: AMQP type = constructor default |
| --- | --- | --- | --- | --- |
| `pamqp.commands.Channel.Open` | `'Channel.Open'` | `10` / `0x0014000A` | `True`; `['Channel.OpenOk']` | `out_of_band: shortstr = '0'` |
| `pamqp.commands.Channel.OpenOk` | `'Channel.OpenOk'` | `11` / `0x0014000B` | `False` | `channel_id: longstr = '0'` |
| `pamqp.commands.Channel.Flow` | `'Channel.Flow'` | `20` / `0x00140014` | `True`; `['Channel.FlowOk']` | `active: bit = None` |
| `pamqp.commands.Channel.FlowOk` | `'Channel.FlowOk'` | `21` / `0x00140015` | `False` | `active: bit = None` |
| `pamqp.commands.Channel.Close` | `'Channel.Close'` | `40` / `0x00140028` | `True`; `['Channel.CloseOk']` | `reply_code: short = None`, `reply_text: shortstr = ''`, `class_id: short = None`, `method_id: short = None` |
| `pamqp.commands.Channel.CloseOk` | `'Channel.CloseOk'` | `41` / `0x00140029` | `False` | no fields; `len(...) == 0`, `dict(...) == {}` |

**Normalization and validation:**

- `Channel.Close` stores `reply_text = reply_text or ''`; `reply_code`, `class_id`, and `method_id` default to `None`.
- Only `Channel.Open` and `Channel.OpenOk` validate during construction among these channel classes.
- `Channel.Open.validate()` raises `ValueError('out_of_band must be 0')` when `out_of_band` is not `None` and not `'0'`.
- `Channel.OpenOk.validate()` raises `ValueError('channel_id must be 0')` when `channel_id` is not `None` and not `'0'`.

### Component: Constructor values, unmarshaled values, and frame interoperability

`Frame.unmarshal(data)` assigns decoded wire values directly and does not call constructor validation. As a result, decoded frames can represent valid wire payloads that the strict constructors would reject:

- `pamqp.commands.Connection.Open()` constructs with `{'virtual_host': '/', 'capabilities': '', 'insist': False}`, but unmarshaling can produce `{'virtual_host': '/', 'capabilities': '', 'insist': True}`.
- `pamqp.commands.Channel.Open()` and `pamqp.commands.Channel.OpenOk()` construct with `'0'` for their deprecated string fields, while empty wire strings decode to `''`.
- `pamqp.commands.Connection.Secure()`, `pamqp.commands.Connection.SecureOk()`, and `pamqp.commands.Connection.UpdateSecret()` construct with `None` for their optional long-string/short-string fields; empty wire string payloads decode to `''`.

For close methods, decoded mappings contain exactly the declared fields. For example, `pamqp.commands.Connection.Close` and `pamqp.commands.Channel.Close` decode to mappings with `reply_code`, `reply_text`, `class_id`, and `method_id` in their declared schema. Empty-payload replies and notifications (`Connection.CloseOk`, `Connection.Unblocked`, `Connection.UpdateSecretOk`, `Channel.CloseOk`) unmarshal as empty mappings.

The method indexes listed above must be registered in the command index mapping used by `pamqp.frame.unmarshal`, so incoming method frames dispatch to the correct `Connection` or `Channel` nested class and preserve the documented `name` values.

## Exchange and queue administration

This ability covers the AMQP 0-9-1 topology-management method models in `pamqp.commands` for declaring, deleting, binding, unbinding, and purging exchanges and queues. They are `pamqp.base.Frame` subclasses: `len(obj)` is the number of declared fields, `dict(obj)` and `obj['field']` expose slot-ordered values, `amqp_type(field)` returns the AMQP wire type, and their `index` values are registered in `pamqp.commands.INDEX_MAPPING` for `pamqp.frame.unmarshal(...)` dispatch.

### Component: Exchange administration commands

#### Namespace: `pamqp.commands.Exchange`

**Import Path**: `from pamqp import commands`; access as `commands.Exchange`.

```python
class Exchange: ...
```

`pamqp.commands.Exchange` is the namespace for exchange methods. It has `frame_id = 40`, `index = 0x00280000`, and no instance fields.

Exchange names, destinations, and sources may be empty and otherwise must be at most 127 characters using only letters, digits, `-`, `_`, `.`, `:`, `@`, `#`, `,`, and `/`. Tag-URI-style names such as `tag:yaml.org,2002:int#section1` are valid; names containing `*`, spaces, or `&` such as `***` or `Fortysix & 2` are invalid.

#### Class: `pamqp.commands.Exchange.Declare`

**Import Path**: `from pamqp import commands`; access as `commands.Exchange.Declare`.

```python
commands.Exchange.Declare(
    ticket: int = 0,
    exchange: str = '',
    exchange_type: str = 'direct',
    passive: bool = False,
    durable: bool = False,
    auto_delete: bool = False,
    internal: bool = False,
    nowait: bool = False,
    arguments: Optional[pamqp.common.Arguments] = None,
)
```

Metadata: `name = 'Exchange.Declare'`, `frame_id = 10`, `index = 0x0028000A`, `synchronous = True`, `valid_responses = ['Exchange.DeclareOk']`. Field order/defaults/types: `ticket=0:short`, `exchange='':shortstr`, `exchange_type='direct':shortstr`, `passive=False:bit`, `durable=False:bit`, `auto_delete=False:bit`, `internal=False:bit`, `nowait=False:bit`, `arguments={}:table`; `len(...) == 9`. The API uses `exchange_type` for the AMQP `type` field. Falsy `arguments` are normalized to `{}`.

Raises `ValueError('ticket must be 0')`, `ValueError('Max length exceeded for exchange')`, `ValueError('Invalid value for exchange')`, or `ValueError('internal must be False')` when those invariants fail.

#### Class: `pamqp.commands.Exchange.Delete`

**Import Path**: `from pamqp import commands`; access as `commands.Exchange.Delete`.

```python
commands.Exchange.Delete(
    ticket: int = 0,
    exchange: str = '',
    if_unused: bool = False,
    nowait: bool = False,
)
```

Metadata: `name = 'Exchange.Delete'`, `frame_id = 20`, `index = 0x00280014`, `synchronous = True`, `valid_responses = ['Exchange.DeleteOk']`. Field order/defaults/types: `ticket=0:short`, `exchange='':shortstr`, `if_unused=False:bit`, `nowait=False:bit`; `len(...) == 4`.

Raises `ValueError('ticket must be 0')`, `ValueError('Max length exceeded for exchange')`, or `ValueError('Invalid value for exchange')`.

#### Class: `pamqp.commands.Exchange.Bind`

**Import Path**: `from pamqp import commands`; access as `commands.Exchange.Bind`.

```python
commands.Exchange.Bind(
    ticket: int = 0,
    destination: str = '',
    source: str = '',
    routing_key: str = '',
    nowait: bool = False,
    arguments: Optional[pamqp.common.Arguments] = None,
)
```

Metadata: `name = 'Exchange.Bind'`, `frame_id = 30`, `index = 0x0028001E`, `synchronous = True`, `valid_responses = ['Exchange.BindOk']`. Field order/defaults/types: `ticket=0:short`, `destination='':shortstr`, `source='':shortstr`, `routing_key='':shortstr`, `nowait=False:bit`, `arguments={}:table`; `len(...) == 6`. Falsy `arguments` are normalized to `{}`.

Raises `ValueError('ticket must be 0')`, `ValueError('Max length exceeded for destination')`, `ValueError('Invalid value for destination')`, `ValueError('Max length exceeded for source')`, or `ValueError('Invalid value for source')`.

#### Class: `pamqp.commands.Exchange.Unbind`

**Import Path**: `from pamqp import commands`; access as `commands.Exchange.Unbind`.

```python
commands.Exchange.Unbind(
    ticket: int = 0,
    destination: str = '',
    source: str = '',
    routing_key: str = '',
    nowait: bool = False,
    arguments: Optional[pamqp.common.Arguments] = None,
)
```

Metadata: `name = 'Exchange.Unbind'`, `frame_id = 40`, `index = 0x00280028`, `synchronous = True`, `valid_responses = ['Exchange.UnbindOk']`. Field order/defaults/types mirror `pamqp.commands.Exchange.Bind`: `ticket`, `destination`, `source`, `routing_key`, `nowait`, `arguments`; `len(...) == 6`, and falsy `arguments` become `{}`. It raises the same ticket, destination, and source `ValueError` messages as `Exchange.Bind`.

#### Exchange empty reply classes

`commands.Exchange.DeclareOk()`, `commands.Exchange.DeleteOk()`, `commands.Exchange.BindOk()`, and `commands.Exchange.UnbindOk()` are empty `Frame` subclasses: `len(...) == 0`, `dict(...) == {}`, `synchronous = False`, and `valid_responses = []`. Their dispatch metadata is:

| Class | `name` | `frame_id` | `index` |
| --- | --- | ---: | ---: |
| `Exchange.DeclareOk` | `'Exchange.DeclareOk'` | 11 | `0x0028000B` |
| `Exchange.DeleteOk` | `'Exchange.DeleteOk'` | 21 | `0x00280015` |
| `Exchange.BindOk` | `'Exchange.BindOk'` | 31 | `0x0028001F` |
| `Exchange.UnbindOk` | `'Exchange.UnbindOk'` | 51 | `0x00280033` |

### Component: Queue administration commands

#### Namespace: `pamqp.commands.Queue`

**Import Path**: `from pamqp import commands`; access as `commands.Queue`.

```python
class Queue: ...
```

`pamqp.commands.Queue` is the namespace for queue methods. It has `frame_id = 50`, `index = 0x00320000`, and no instance fields. Queue names may be empty and otherwise follow the same allowed-character rule as exchange names, but their maximum length is 256 characters.

#### Class: `pamqp.commands.Queue.Declare`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.Declare`.

```python
commands.Queue.Declare(
    ticket: int = 0,
    queue: str = '',
    passive: bool = False,
    durable: bool = False,
    exclusive: bool = False,
    auto_delete: bool = False,
    nowait: bool = False,
    arguments: Optional[pamqp.common.Arguments] = None,
)
```

Metadata: `name = 'Queue.Declare'`, `frame_id = 10`, `index = 0x0032000A`, `synchronous = True`, `valid_responses = ['Queue.DeclareOk']`. Field order/defaults/types: `ticket=0:short`, `queue='':shortstr`, `passive=False:bit`, `durable=False:bit`, `exclusive=False:bit`, `auto_delete=False:bit`, `nowait=False:bit`, `arguments={}:table`; `len(...) == 8`. Falsy `arguments` are normalized to `{}`. Raises `ValueError('ticket must be 0')`, `ValueError('Max length exceeded for queue')`, or `ValueError('Invalid value for queue')`.

#### Class: `pamqp.commands.Queue.DeclareOk`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.DeclareOk`.

```python
commands.Queue.DeclareOk(
    queue: Optional[str] = None,
    message_count: Optional[int] = None,
    consumer_count: Optional[int] = None,
)
```

Metadata: `name = 'Queue.DeclareOk'`, `frame_id = 11`, `index = 0x0032000B`, `synchronous = False`, `valid_responses = []`. Field order/defaults/types: `queue=None:shortstr`, `message_count=None:long`, `consumer_count=None:long`; `len(...) == 3`. A non-`None` `queue` is validated with the queue-name rules and raises `ValueError('Max length exceeded for queue')` or `ValueError('Invalid value for queue')`.

#### Class: `pamqp.commands.Queue.Bind`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.Bind`.

```python
commands.Queue.Bind(
    ticket: int = 0,
    queue: str = '',
    exchange: str = '',
    routing_key: str = '',
    nowait: bool = False,
    arguments: Optional[pamqp.common.Arguments] = None,
)
```

Metadata: `name = 'Queue.Bind'`, `frame_id = 20`, `index = 0x00320014`, `synchronous = True`, `valid_responses = ['Queue.BindOk']`. Field order/defaults/types: `ticket=0:short`, `queue='':shortstr`, `exchange='':shortstr`, `routing_key='':shortstr`, `nowait=False:bit`, `arguments={}:table`; `len(...) == 6`. Falsy `arguments` become `{}`. Raises the ticket and queue errors above, plus `ValueError('Max length exceeded for exchange')` or `ValueError('Invalid value for exchange')`.

#### Class: `pamqp.commands.Queue.Purge`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.Purge`.

```python
commands.Queue.Purge(ticket: int = 0, queue: str = '', nowait: bool = False)
```

Metadata: `name = 'Queue.Purge'`, `frame_id = 30`, `index = 0x0032001E`, `synchronous = True`, `valid_responses = ['Queue.PurgeOk']`. Field order/defaults/types: `ticket=0:short`, `queue='':shortstr`, `nowait=False:bit`; `len(...) == 3`. Raises the ticket and queue validation errors above.

#### Class: `pamqp.commands.Queue.PurgeOk`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.PurgeOk`.

```python
commands.Queue.PurgeOk(message_count: Optional[int] = None)
```

Metadata: `name = 'Queue.PurgeOk'`, `frame_id = 31`, `index = 0x0032001F`, `synchronous = False`, `valid_responses = []`. Field order/default/type: `message_count=None:long`; `len(...) == 1`. No constructor validation is applied to `message_count`.

#### Class: `pamqp.commands.Queue.Delete`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.Delete`.

```python
commands.Queue.Delete(
    ticket: int = 0,
    queue: str = '',
    if_unused: bool = False,
    if_empty: bool = False,
    nowait: bool = False,
)
```

Metadata: `name = 'Queue.Delete'`, `frame_id = 40`, `index = 0x00320028`, `synchronous = True`, `valid_responses = ['Queue.DeleteOk']`. Field order/defaults/types: `ticket=0:short`, `queue='':shortstr`, `if_unused=False:bit`, `if_empty=False:bit`, `nowait=False:bit`; `len(...) == 5`. Raises the ticket and queue validation errors above.

#### Class: `pamqp.commands.Queue.DeleteOk`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.DeleteOk`.

```python
commands.Queue.DeleteOk(message_count: Optional[int] = None)
```

Metadata: `name = 'Queue.DeleteOk'`, `frame_id = 41`, `index = 0x00320029`, `synchronous = False`, `valid_responses = []`. Field order/default/type: `message_count=None:long`; `len(...) == 1`. No constructor validation is applied to `message_count`.

#### Class: `pamqp.commands.Queue.Unbind`

**Import Path**: `from pamqp import commands`; access as `commands.Queue.Unbind`.

```python
commands.Queue.Unbind(
    ticket: int = 0,
    queue: str = '',
    exchange: str = '',
    routing_key: str = '',
    arguments: Optional[pamqp.common.Arguments] = None,
)
```

Metadata: `name = 'Queue.Unbind'`, `frame_id = 50`, `index = 0x00320032`, `synchronous = True`, `valid_responses = ['Queue.UnbindOk']`. Field order/defaults/types: `ticket=0:short`, `queue='':shortstr`, `exchange='':shortstr`, `routing_key='':shortstr`, `arguments={}:table`; `len(...) == 5`. This constructor has no `nowait` parameter. Falsy `arguments` become `{}`. Raises ticket, queue, and exchange validation errors as described for `Queue.Bind`.

#### Queue empty reply classes

`commands.Queue.BindOk()` and `commands.Queue.UnbindOk()` are empty `Frame` subclasses: `len(...) == 0`, `dict(...) == {}`, `synchronous = False`, and `valid_responses = []`. Their dispatch metadata is `Queue.BindOk`: `name = 'Queue.BindOk'`, `frame_id = 21`, `index = 0x00320015`; and `Queue.UnbindOk`: `name = 'Queue.UnbindOk'`, `frame_id = 51`, `index = 0x00320033`.

### Component: Frame interoperability

All exchange and queue method indexes listed above are keys in `pamqp.commands.INDEX_MAPPING`. `pamqp.frame.marshal(command, channel_id)` emits method frames using each command’s `index`; `pamqp.frame.unmarshal(...)` reconstructs the corresponding `commands.Exchange.*` or `commands.Queue.*` instance and fills its ordered fields from the payload. Adjacent boolean fields are AMQP `bit` fields and therefore share packed bit octets according to the base `Frame` marshaling behavior.

## Message delivery workflows

`pamqp.commands.Basic` is the AMQP 0-9-1 Basic-class namespace for message transfer method frames: QoS, consumer lifecycle, publish/return, push and pull delivery, acknowledgements, rejects, nacks, and recovery. Its nested method classes are `pamqp.base.Frame` subclasses, so their declared field order drives `marshal()`, `unmarshal()`, `dict(obj)`, membership, `len(obj)`, and frame dispatch by method `index`.

### Component: Basic namespace and shared method behavior

**Import Path**: primary/canonical form is `from pamqp import commands`; access the namespace as `commands.Basic` (`pamqp.commands.Basic`) and nested classes as `commands.Basic.<Name>`.

`pamqp.commands.Basic` is a namespace/container, not a sendable method frame instance. It defines `frame_id = 60`, `index = 0x003C0000`, and empty `__slots__`.

All Basic method classes below are imported through the same module import form: **Import Path**: `from pamqp import commands`; access as the exact symbol shown, for example `commands.Basic.Ack` for `pamqp.commands.Basic.Ack`. The field lists are in declaration/wire order; `len(instance)` equals the field count and `dict(instance)` exposes those fields and current values. `amqp_type(field)` must return the listed AMQP type. Empty reply classes have `len(...) == 0` and `dict(...) == {}`.

```python
commands.Basic.Qos(prefetch_size: int = 0, prefetch_count: int = 0, global_: bool = False) -> None
commands.Basic.QosOk() -> None
commands.Basic.Consume(ticket: int = 0, queue: str = '', consumer_tag: str = '', no_local: bool = False, no_ack: bool = False, exclusive: bool = False, nowait: bool = False, arguments: Optional[pamqp.common.Arguments] = None) -> None
commands.Basic.ConsumeOk(consumer_tag: Optional[str] = None) -> None
commands.Basic.Cancel(consumer_tag: Optional[str] = None, nowait: bool = False) -> None
commands.Basic.CancelOk(consumer_tag: Optional[str] = None) -> None
commands.Basic.Publish(ticket: int = 0, exchange: str = '', routing_key: str = '', mandatory: bool = False, immediate: bool = False) -> None
commands.Basic.Return(reply_code: Optional[int] = None, reply_text: str = '', exchange: str = '', routing_key: Optional[str] = None) -> None
commands.Basic.Deliver(consumer_tag: Optional[str] = None, delivery_tag: Optional[int] = None, redelivered: bool = False, exchange: str = '', routing_key: Optional[str] = None) -> None
commands.Basic.Get(ticket: int = 0, queue: str = '', no_ack: bool = False) -> None
commands.Basic.GetOk(delivery_tag: Optional[int] = None, redelivered: bool = False, exchange: str = '', routing_key: Optional[str] = None, message_count: Optional[int] = None) -> None
commands.Basic.GetEmpty(cluster_id: str = '') -> None
commands.Basic.Ack(delivery_tag: int = 0, multiple: bool = False) -> None
commands.Basic.Reject(delivery_tag: Optional[int] = None, requeue: bool = True) -> None
commands.Basic.RecoverAsync(requeue: bool = False) -> None
commands.Basic.Recover(requeue: bool = False) -> None
commands.Basic.RecoverOk() -> None
commands.Basic.Nack(delivery_tag: int = 0, multiple: bool = False, requeue: bool = True) -> None
```

### Component: QoS and consumer lifecycle

| Symbol | Metadata | Fields and AMQP types |
| --- | --- | --- |
| `pamqp.commands.Basic.Qos` | `name='Basic.Qos'`, `frame_id=10`, `index=0x003C000A`, `synchronous=True`, `valid_responses=['Basic.QosOk']`, `len=3` | `prefetch_size: long`, `prefetch_count: short`, `global_: bit`; defaults are `0`, `0`, `False`. |
| `pamqp.commands.Basic.QosOk` | `name='Basic.QosOk'`, `frame_id=11`, `index=0x003C000B`, `synchronous=False`, `valid_responses=[]`, `len=0` | Empty payload. |
| `pamqp.commands.Basic.Consume` | `name='Basic.Consume'`, `frame_id=20`, `index=0x003C0014`, `synchronous=True`, `valid_responses=['Basic.ConsumeOk']`, `len=8` | `ticket: short`, `queue: shortstr`, `consumer_tag: shortstr`, `no_local: bit`, `no_ack: bit`, `exclusive: bit`, `nowait: bit`, `arguments: table`; defaults are `0`, `''`, `''`, `False`, `False`, `False`, `False`, `{}`. `arguments` stores `arguments or {}`. Constructor validates immediately. |
| `pamqp.commands.Basic.ConsumeOk` | `name='Basic.ConsumeOk'`, `frame_id=21`, `index=0x003C0015`, `synchronous=False`, `valid_responses=[]`, `len=1` | `consumer_tag: shortstr`; default stored value is `None`. |
| `pamqp.commands.Basic.Cancel` | `name='Basic.Cancel'`, `frame_id=30`, `index=0x003C001E`, `synchronous=True`, `valid_responses=['Basic.CancelOk']`, `len=2` | `consumer_tag: shortstr`, `nowait: bit`; defaults are `None`, `False`. `nowait` stores `nowait or False`. |
| `pamqp.commands.Basic.CancelOk` | `name='Basic.CancelOk'`, `frame_id=31`, `index=0x003C001F`, `synchronous=False`, `valid_responses=[]`, `len=1` | `consumer_tag: shortstr`; default stored value is `None`. |

`Basic.Consume` validation raises `ValueError('ticket must be 0')` when `ticket` is nonzero, `ValueError('Max length exceeded for queue')` when `queue` is longer than 256 characters, and `ValueError('Invalid value for queue')` when `queue` fails the queue-name domain rule.

### Component: Publishing, broker returns, and inbound delivery

| Symbol | Metadata | Fields and AMQP types |
| --- | --- | --- |
| `pamqp.commands.Basic.Publish` | `name='Basic.Publish'`, `frame_id=40`, `index=0x003C0028`, `synchronous=False`, `valid_responses=[]`, `len=5` | `ticket: short`, `exchange: shortstr`, `routing_key: shortstr`, `mandatory: bit`, `immediate: bit`; defaults are `0`, `''`, `''`, `False`, `False`. Constructor validates immediately. |
| `pamqp.commands.Basic.Return` | `name='Basic.Return'`, `frame_id=50`, `index=0x003C0032`, `synchronous=False`, `valid_responses=[]`, `len=4` | `reply_code: short`, `reply_text: shortstr`, `exchange: shortstr`, `routing_key: shortstr`; defaults are `None`, `''`, `''`, `None`. `reply_text` and `exchange` store `value or ''`; `routing_key` remains `None` when omitted. Constructor validates immediately. |
| `pamqp.commands.Basic.Deliver` | `name='Basic.Deliver'`, `frame_id=60`, `index=0x003C003C`, `synchronous=False`, `valid_responses=[]`, `len=5` | `consumer_tag: shortstr`, `delivery_tag: longlong`, `redelivered: bit`, `exchange: shortstr`, `routing_key: shortstr`; defaults are `None`, `None`, `False`, `''`, `None`. `redelivered` stores `redelivered or False`; `exchange` stores `exchange or ''`. Constructor validates immediately. |
| `pamqp.commands.Basic.Get` | `name='Basic.Get'`, `frame_id=70`, `index=0x003C0046`, `synchronous=True`, `valid_responses=['Basic.GetOk', 'Basic.GetEmpty']`, `len=3` | `ticket: short`, `queue: shortstr`, `no_ack: bit`; defaults are `0`, `''`, `False`. Constructor validates immediately. |
| `pamqp.commands.Basic.GetOk` | `name='Basic.GetOk'`, `frame_id=71`, `index=0x003C0047`, `synchronous=False`, `valid_responses=[]`, `len=5` | `delivery_tag: longlong`, `redelivered: bit`, `exchange: shortstr`, `routing_key: shortstr`, `message_count: long`; defaults are `None`, `False`, `''`, `None`, `None`. `redelivered` stores `redelivered or False`; `exchange` stores `exchange or ''`. Constructor validates immediately. |
| `pamqp.commands.Basic.GetEmpty` | `name='Basic.GetEmpty'`, `frame_id=72`, `index=0x003C0048`, `synchronous=False`, `valid_responses=[]`, `len=1` | `cluster_id: shortstr`; default is `''`. Constructor validates immediately. |

`Basic.Publish` validates `ticket == 0` and exchange-name constraints, raising exactly `ValueError('ticket must be 0')`, `ValueError('Max length exceeded for exchange')`, or `ValueError('Invalid value for exchange')`. `Basic.Return`, `Basic.Deliver`, and `Basic.GetOk` validate the same exchange length/domain constraints and use the same exchange error messages. `Basic.Get` validates the same queue rules as `Basic.Consume`, including the same three queue/ticket error messages. `Basic.GetEmpty` requires an empty deprecated `cluster_id` and raises `ValueError('cluster_id must be empty')` otherwise.

On the wire, `Basic.Publish` is the method frame that precedes the outgoing `ContentHeader` and `ContentBody` frames. `Basic.Deliver` and `Basic.GetOk` are inbound method frames that likewise precede the content header/body carrying the delivered message.

### Component: Acknowledgement, rejection, nack, and recovery

| Symbol | Metadata | Fields and AMQP types |
| --- | --- | --- |
| `pamqp.commands.Basic.Ack` | `name='Basic.Ack'`, `frame_id=80`, `index=0x003C0050`, `synchronous=False`, `valid_responses=[]`, `len=2` | `delivery_tag: longlong`, `multiple: bit`; defaults are `0`, `False`. |
| `pamqp.commands.Basic.Reject` | `name='Basic.Reject'`, `frame_id=90`, `index=0x003C005A`, `synchronous=False`, `valid_responses=[]`, `len=2` | `delivery_tag: longlong`, `requeue: bit`; defaults are `None`, `True`. |
| `pamqp.commands.Basic.RecoverAsync` | `name='Basic.RecoverAsync'`, `frame_id=100`, `index=0x003C0064`, `synchronous=False`, `valid_responses=[]`, `len=1` | `requeue: bit`; default is `False`. Constructing this deprecated method emits a `DeprecationWarning` with message `This command is deprecated in AMQP 0-9-1`. |
| `pamqp.commands.Basic.Recover` | `name='Basic.Recover'`, `frame_id=110`, `index=0x003C006E`, `synchronous=True`, `valid_responses=['Basic.RecoverOk']`, `len=1` | `requeue: bit`; default is `False`. |
| `pamqp.commands.Basic.RecoverOk` | `name='Basic.RecoverOk'`, `frame_id=111`, `index=0x003C006F`, `synchronous=False`, `valid_responses=[]`, `len=0` | Empty payload. |
| `pamqp.commands.Basic.Nack` | `name='Basic.Nack'`, `frame_id=120`, `index=0x003C0078`, `synchronous=False`, `valid_responses=[]`, `len=3` | `delivery_tag: longlong`, `multiple: bit`, `requeue: bit`; defaults are `0`, `False`, `True`. |

`Basic.Ack` acknowledges delivered messages or publisher-confirmed messages. `Basic.Reject` rejects one delivery. `Basic.Nack` covers one or more deliveries or negative publisher confirms. `Basic.Recover` is the synchronous recovery request and is acknowledged by the empty `Basic.RecoverOk` reply; `Basic.RecoverAsync` remains available only as the deprecated asynchronous form.

## Message property metadata

`pamqp` represents AMQP 0-9-1 Basic content properties as ordered metadata attached to content-header frames. The concrete public object is `pamqp.commands.Basic.Properties`; `pamqp.base.BasicProperties` supplies the shared property comparison and flag/value serialization behavior used by that object.

### Component: Basic property base behavior

**Import Path:** `from pamqp.base import BasicProperties`

#### Class: `pamqp.base.BasicProperties`

`pamqp.base.BasicProperties` is the base class for AMQP content-property containers. It inherits the ordered metadata/mapping surface used by other AMQP data objects: `attributes()` returns the class slot list, `amqp_type(attr)` returns the declared AMQP type string, `len(obj)` returns the number of property fields, `dict(obj)` is built from iteration over `(field_name, current_value)` pairs in slot order, `obj['field']` returns the attribute value, and `'field' in obj` checks slot membership.

##### `pamqp.base.BasicProperties.marshal`

**Signature:**
```python
def marshal(self) -> bytes: ...
```

**Returns:** encoded content-property bytes: a 16-bit property flag word for `pamqp.commands.Basic.Properties`, followed by the encoded values for present properties in declared property order. A default `commands.Basic.Properties().marshal()` therefore emits only an empty flag word, `b'\x00\x00'`.

**Behavior:**
- A property is absent only when its value is `None` or exactly `''`. Other falsy values, such as numeric `0` or an empty `dict`, are present and get a flag bit plus an encoded value.
- Present property values are encoded through the repository AMQP codecs according to `amqp_type(property_name)`; encoder failures are not wrapped, so invalid property values can propagate `TypeError` or other codec exceptions.
- `pamqp.base.BasicProperties.marshal` does not call `validate()`.

##### `pamqp.base.BasicProperties.unmarshal`

**Signature:**
```python
def unmarshal(self, flags: int, data: bytes) -> None: ...
```

**Parameters:**
- `flags`: combined property-flag bitmask already read from a content header.
- `data`: property value bytes immediately after the flag word(s); the caller must not include the consumed flag bytes.

**Behavior:**
- Decodes only fields whose flag bit is set, in declared property order, and assigns those decoded values onto the current object.
- Fields whose flag bit is absent are left unchanged. On a fresh `pamqp.commands.Basic.Properties()` object, absent fields remain `None`, except `cluster_id`, which remains `''`.
- Decoder failures are not wrapped by this method; malformed property bytes can propagate the exceptions raised by `pamqp.decode.by_type` and the underlying decoders.
- `pamqp.base.BasicProperties.unmarshal` does not call `validate()`.

##### Equality and validation contracts

`BasicProperties.__eq__(other)` compares all slotted fields by value when `other` is another `pamqp.base.BasicProperties` instance. Comparing to any non-`BasicProperties` object raises `NotImplementedError` rather than returning `False`.

The base `validate()` used by `Basic.Properties` enforces:
- `cluster_id == ''`, otherwise `ValueError('cluster_id must be empty')`.
- `delivery_mode is None or delivery_mode in [1, 2]`, otherwise `ValueError('Invalid delivery_mode value: <value>')`, for example `Invalid delivery_mode value: 3`.

### Component: Basic-class message properties

**Import Path:** `from pamqp import commands` then access `commands.Basic.Properties`

#### Class: `pamqp.commands.Basic.Properties`

**Signature:**
```python
commands.Basic.Properties(
    content_type: Optional[str] = None,
    content_encoding: Optional[str] = None,
    headers: Optional[pamqp.common.FieldTable] = None,
    delivery_mode: Optional[int] = None,
    priority: Optional[int] = None,
    correlation_id: Optional[str] = None,
    reply_to: Optional[str] = None,
    expiration: Optional[str] = None,
    message_id: Optional[str] = None,
    timestamp: Optional[datetime.datetime] = None,
    message_type: Optional[str] = None,
    user_id: Optional[str] = None,
    app_id: Optional[str] = None,
    cluster_id: str = '',
) -> None
```

`pamqp.commands.Basic.Properties` is the concrete AMQP Basic content-property model. The constructor stores each argument as the same-named attribute and immediately calls `validate()`. All fields default to `None` except `cluster_id`, which defaults to `''`; notably, `headers` is stored exactly as passed and is not normalized to `{}`.

**Public metadata:**
- `name == 'Basic.Properties'`
- `frame_id == 60`
- `index == 0x003C`
- `repr(commands.Basic.Properties())` starts with `'<Basic.Properties object'`
- `len(commands.Basic.Properties()) == 14`

**Property order / `attributes()` result:**
```python
[
    'content_type', 'content_encoding', 'headers', 'delivery_mode',
    'priority', 'correlation_id', 'reply_to', 'expiration',
    'message_id', 'timestamp', 'message_type', 'user_id', 'app_id',
    'cluster_id',
]
```
`dict(commands.Basic.Properties())` exposes these fields in this order with their current values.

**AMQP type mapping via `commands.Basic.Properties.amqp_type(name)`:**
- `content_type`, `content_encoding`, `correlation_id`, `reply_to`, `expiration`, `message_id`, `message_type`, `user_id`, `app_id`, `cluster_id` → `'shortstr'`
- `headers` → `'table'`
- `delivery_mode`, `priority` → `'octet'`
- `timestamp` → `'timestamp'`

The Python attribute `message_type` represents the AMQP property named `type`.

**Flag mapping used by `pamqp.base.BasicProperties.marshal` / `pamqp.base.BasicProperties.unmarshal`:**
- `content_type`: `32768`
- `content_encoding`: `16384`
- `headers`: `8192`
- `delivery_mode`: `4096`
- `priority`: `2048`
- `correlation_id`: `1024`
- `reply_to`: `512`
- `expiration`: `256`
- `message_id`: `128`
- `timestamp`: `64`
- `message_type`: `32`
- `user_id`: `16`
- `app_id`: `8`
- `cluster_id`: `4`

For this repository’s `Basic.Properties`, all defined flags fit in one 16-bit property flag word. The low continuation bit is not one of the property flags above.

**Timestamp behavior:** `timestamp` uses the repository’s AMQP timestamp codec. When decoded from wire bytes by `pamqp.base.BasicProperties.unmarshal`, it becomes a naive UTC `datetime.datetime` value.

### Component: Content-header integration

`pamqp.header.ContentHeader` is the frame payload that carries `commands.Basic.Properties`. During marshaling it appends `properties.marshal()` after the fixed content-header fields. During unmarshaling it first reads the property flag word(s), then calls `pamqp.base.BasicProperties.unmarshal(flags, remaining_property_bytes)` on its `commands.Basic.Properties` instance. This means flag parsing belongs to the content-header layer, while `pamqp.commands.Basic.Properties` owns the ordered property metadata, validation, and value encoding/decoding contracts described above.

## Transactional and confirm modes

`pamqp` represents channel-level reliability modes with generated AMQP method classes under `pamqp.commands`: publisher confirms use the `Confirm` namespace, and AMQP transactions use the `Tx` namespace. The namespace classes are containers; the nested method classes are the actual `pamqp.base.Frame` subclasses used with `pamqp.frame.marshal(...)` and `pamqp.frame.unmarshal(...)`.

### Component: Publisher confirm mode

**Import Path**: primary tested/public form is `from pamqp import commands`, then access `commands.Confirm` and `commands.Confirm.Select`. Direct module imports such as `from pamqp.commands import Confirm` are also supported by the module layout.

#### Class: `pamqp.commands.Confirm`

```python
class Confirm:
    __slots__: list[str] = []
    frame_id: int = 85
    index: int = 0x00550000
```

`pamqp.commands.Confirm` is the AMQP Confirm-class namespace. It is not itself a sendable method frame. It owns the nested method frame classes `Select` and `SelectOk`.

#### Class: `pamqp.commands.Confirm.Select`

```python
commands.Confirm.Select(nowait: bool = False) -> None
```

Enables publisher-confirm mode on a channel.

**Field schema and defaults:**
- Ordered fields: `['nowait']`.
- `nowait` defaults to `False`, is stored directly as `self.nowait`, and has AMQP type `bit` (`commands.Confirm.Select.amqp_type('nowait') == 'bit'`).
- There is no command-specific validation beyond the normal `base.Frame` behavior.

**Frame metadata:**
- `name = 'Confirm.Select'`
- `frame_id = 10`
- `index = 0x0055000A`
- `synchronous = True`
- `valid_responses = ['Confirm.SelectOk']`

**Mapping/frame behavior:**
- `len(commands.Confirm.Select()) == 1`.
- `'nowait' in commands.Confirm.Select()` is `True`.
- `dict(commands.Confirm.Select()) == {'nowait': False}` by default.
- As a normal `base.Frame` subclass, `marshal()` contributes one packed-bit argument byte after the 4-byte AMQP method index, and `unmarshal(data)` restores the `nowait` attribute from that bit field.

#### Class: `pamqp.commands.Confirm.SelectOk`

```python
commands.Confirm.SelectOk() -> None
```

Acknowledges confirm-mode selection.

**Contract:**
- Ordered fields: `[]`.
- `len(commands.Confirm.SelectOk()) == 0` and `dict(commands.Confirm.SelectOk()) == {}`.
- `name = 'Confirm.SelectOk'`
- `frame_id = 11`
- `index = 0x0055000B`
- `synchronous = False`

### Component: Transactional channel mode

**Import Path**: public access is `from pamqp import commands`, then use `commands.Tx.Select`, `commands.Tx.Commit`, `commands.Tx.Rollback`, and their `*Ok` replies. Direct module imports such as `from pamqp.commands import Tx` are also supported.

#### Class: `commands.Tx`

```python
class Tx:
    __slots__: list[str] = []
    frame_id: int = 90
    index: int = 0x005A0000
```

`commands.Tx` is the AMQP transaction-class namespace, not a sendable method frame. All six nested transaction methods are zero-argument `base.Frame` subclasses with no payload fields: `len(instance) == 0`, `dict(instance) == {}`, and `attributes() == []`.

| Class | Signature | `name` | `frame_id` | `index` | `synchronous` | `valid_responses` |
|---|---|---:|---:|---:|---:|---|
| `commands.Tx.Select` | `commands.Tx.Select() -> None` | `'Tx.Select'` | `10` | `0x005A000A` | `True` | `['Tx.SelectOk']` |
| `commands.Tx.SelectOk` | `commands.Tx.SelectOk() -> None` | `'Tx.SelectOk'` | `11` | `0x005A000B` | `False` | not defined/empty |
| `commands.Tx.Commit` | `commands.Tx.Commit() -> None` | `'Tx.Commit'` | `20` | `0x005A0014` | `True` | `['Tx.CommitOk']` |
| `commands.Tx.CommitOk` | `commands.Tx.CommitOk() -> None` | `'Tx.CommitOk'` | `21` | `0x005A0015` | `False` | not defined/empty |
| `commands.Tx.Rollback` | `commands.Tx.Rollback() -> None` | `'Tx.Rollback'` | `30` | `0x005A001E` | `True` | `['Tx.RollbackOk']` |
| `commands.Tx.RollbackOk` | `commands.Tx.RollbackOk() -> None` | `'Tx.RollbackOk'` | `31` | `0x005A001F` | `False` | not defined/empty |

Because these transaction methods have empty ordered field sets, their method-frame payload consists only of the 4-byte method index before the outer AMQP frame wrapper is applied.

### Component: Wire/frame interaction

Generic method-frame decoding recognizes these reliability-mode method indexes and returns the corresponding `commands` objects:

- `0x0055000A` -> `commands.Confirm.Select`, mapping view `{'nowait': False}` for a wire payload with a false bit.
- `0x0055000B` -> `commands.Confirm.SelectOk`, mapping view `{}`.
- `0x005A000A` -> `commands.Tx.Select`, mapping view `{}`.
- `0x005A000B` -> `commands.Tx.SelectOk`, mapping view `{}`.
- `0x005A0014` -> `commands.Tx.Commit`, mapping view `{}`.
- `0x005A0015` -> `commands.Tx.CommitOk`, mapping view `{}`.
- `0x005A001E` -> `commands.Tx.Rollback`, mapping view `{}`.
- `0x005A001F` -> `commands.Tx.RollbackOk`, mapping view `{}`.

For normal AMQP method frames on channel `1`, empty transaction/`SelectOk` frames have a 4-byte method payload and therefore consume 12 bytes total; `Confirm.Select` has the 4-byte method index plus one bit-field byte and therefore consumes 13 bytes. This package models the protocol frames only; it does not maintain transaction state or publisher-confirm sequence tracking. Broker publisher acknowledgements are represented by the Basic acknowledgement classes documented with message delivery workflows.

## AMQP exception mapping

`pamqp` exposes protocol-specific exception types for two related tasks: reporting frame/unmarshal failures with AMQP context, and translating AMQP reply-code integers into typed soft or hard protocol error classes.

### Component: Public module surface

**Import Paths:**
- `from pamqp import exceptions` — supported package-level module import; `exceptions` is included in `pamqp.__all__`.
- `import pamqp.exceptions`
- `from pamqp.exceptions import CLASS_MAPPING, UnmarshalingException, AMQPNotFound` and the other top-level exception class names listed below.

`pamqp.exceptions` defines its exception classes and `CLASS_MAPPING` as top-level module names. Reply-code classes are importable directly by name from this module; they are not nested under another object.

### Component: Base exception hierarchy and unmarshaling errors

**Import Path:** `from pamqp import exceptions`

#### Classes: `PAMQPException`, `UnmarshalingException`, `AMQPError`, `AMQPSoftError`, `AMQPHardError`

**Signatures:**
```python
class PAMQPException(Exception): ...
class UnmarshalingException(PAMQPException):
    def __str__(self) -> str: ...
class AMQPError(PAMQPException): ...
class AMQPSoftError(AMQPError): ...
class AMQPHardError(AMQPError): ...
```

**Behavior:**
- `PAMQPException` is the common base for pamqp-specific exceptions.
- `AMQPError` is the common base for AMQP reply-code errors.
- `AMQPSoftError` and `AMQPHardError` classify AMQP reply-code errors by protocol severity.
- These base classes use normal `Exception` construction unless noted otherwise.

#### `UnmarshalingException`

`UnmarshalingException` is raised by frame parsing when raw bytes cannot be decoded into a valid AMQP frame or frame payload.

**Construction contract:**
```python
UnmarshalingException(frame_identifier, reason)
```

It does not define a custom `__init__`; positional arguments are stored in the inherited `Exception.args` tuple. Its string form reads `self.args[0]` and `self.args[1]` directly and formats them with standard `str.format` interpolation:

```text
Could not unmarshal {} frame: {}
```

Consequences:
- The first argument may be a string such as `'Unknown'` or `'ContentHeader'`, a class such as `pamqp.header.ProtocolHeader`, or a method-frame instance; it is not normalized to a name.
- The second argument may be a string or an underlying exception object; its string value is preserved in the final message.
- Observable frame-layer messages include:
  - `Could not unmarshal Unknown frame: No frame size`
  - `Could not unmarshal Unknown frame: Not all data received`
  - `Could not unmarshal Unknown frame: Last byte error`
  - `Could not unmarshal Unknown frame: Unknown frame type: 5`
  - `Could not unmarshal Unknown frame: Unknown method index: 42949`
  - malformed protocol-header input is wrapped with a prefix like `Could not unmarshal <class 'pamqp.header.ProtocolHeader'> frame:` followed by the underlying protocol-header error text verbatim.

### Component: AMQP reply-code exception classes

**Import Path:** `from pamqp.exceptions import <class name>`

Each reply-code exception is a top-level class in `pamqp.exceptions`. The listed classes are the complete AMQP reply-code exception set for this repository snapshot. They have no custom constructors, custom `__str__`, or required instance attributes beyond ordinary `Exception` behavior; their protocol identity is expressed by class attributes `name` and `value`.

#### Soft errors (`AMQPSoftError` subclasses)

| Class | `name` | `value` |
| --- | --- | ---: |
| `AMQPContentTooLarge` | `'CONTENT-TOO-LARGE'` | `311` |
| `AMQPNoRoute` | `'NO-ROUTE'` | `312` |
| `AMQPNoConsumers` | `'NO-CONSUMERS'` | `313` |
| `AMQPAccessRefused` | `'ACCESS-REFUSED'` | `403` |
| `AMQPNotFound` | `'NOT-FOUND'` | `404` |
| `AMQPResourceLocked` | `'RESOURCE-LOCKED'` | `405` |
| `AMQPPreconditionFailed` | `'PRECONDITION-FAILED'` | `406` |

#### Hard errors (`AMQPHardError` subclasses)

| Class | `name` | `value` |
| --- | --- | ---: |
| `AMQPConnectionForced` | `'CONNECTION-FORCED'` | `320` |
| `AMQPInvalidPath` | `'INVALID-PATH'` | `402` |
| `AMQPFrameError` | `'FRAME-ERROR'` | `501` |
| `AMQPSyntaxError` | `'SYNTAX-ERROR'` | `502` |
| `AMQPCommandInvalid` | `'COMMAND-INVALID'` | `503` |
| `AMQPChannelError` | `'CHANNEL-ERROR'` | `504` |
| `AMQPUnexpectedFrame` | `'UNEXPECTED-FRAME'` | `505` |
| `AMQPResourceError` | `'RESOURCE-ERROR'` | `506` |
| `AMQPNotAllowed` | `'NOT-ALLOWED'` | `530` |
| `AMQPNotImplemented` | `'NOT-IMPLEMENTED'` | `540` |
| `AMQPInternalError` | `'INTERNAL-ERROR'` | `541` |

### Component: Numeric reply-code mapping

**Import Path:** `from pamqp.exceptions import CLASS_MAPPING`

**Signature / Shape:**
```python
CLASS_MAPPING: Dict[int, Type[AMQPError]]
```

`CLASS_MAPPING` maps integer AMQP reply codes to exception **classes**, not exception instances. Identity comparisons such as `CLASS_MAPPING[404] is AMQPNotFound` should succeed.

The complete mapping is:

| Reply code | Exception class |
| ---: | --- |
| `311` | `AMQPContentTooLarge` |
| `312` | `AMQPNoRoute` |
| `313` | `AMQPNoConsumers` |
| `403` | `AMQPAccessRefused` |
| `404` | `AMQPNotFound` |
| `405` | `AMQPResourceLocked` |
| `406` | `AMQPPreconditionFailed` |
| `320` | `AMQPConnectionForced` |
| `402` | `AMQPInvalidPath` |
| `501` | `AMQPFrameError` |
| `502` | `AMQPSyntaxError` |
| `503` | `AMQPCommandInvalid` |
| `504` | `AMQPChannelError` |
| `505` | `AMQPUnexpectedFrame` |
| `506` | `AMQPResourceError` |
| `530` | `AMQPNotAllowed` |
| `540` | `AMQPNotImplemented` |
| `541` | `AMQPInternalError` |

Callers can use this table to convert `reply_code` fields from AMQP methods such as connection/channel close frames or returned-message metadata into the corresponding typed exception class.

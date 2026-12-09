Implement the Python repository from scratch in `/workspace/tokenize-rt` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`tokenize-rt` is a small Python library for source-to-source tooling that needs Python code to survive tokenization and reconstruction without losing formatting. It wraps the standard library `tokenize` module with a round-trippable token model, preserving details that `tokenize` normally discards such as insignificant whitespace and backslash-escaped newlines. The result is a token stream that can be edited and turned back into source text exactly, which makes the project well suited to refactoring and code-rewriting tools.

The repository is primarily a library, exposed as a single Python module, with a lightweight CLI for inspecting how a file is tokenized. Its public API centers on converting source text to structured `Token` records and back again, while also carrying line and UTF-8 byte-offset information so token positions can be correlated with AST-based analysis.

Major workflows include:
- **Round-trip tokenization** with `src_to_tokens()` and `tokens_to_src()` for formatting-preserving rewrites.
- **Token-aware source analysis** using `Token`, `Offset`, and `NON_CODING_TOKENS` to distinguish syntax-bearing code from comments, whitespace, and escaped newlines.
- **String-literal rewriting support** through helpers that parse string prefixes and detect implicitly concatenated string parts.
- **Token stream debugging from the command line** via the `tokenize-rt` console script, which prints each token with its location, type, and original source text.

In practice, `tokenize-rt` serves as infrastructure for Python refactoring tools that need token-level fidelity rather than just syntactic parsing.

## Round-trip tokenization

This ability converts Python source text to a source-preserving token stream and reconstructs source from that stream without losing whitespace, escaped line continuations, Unicode text, or EOF details. The public workflow is `tokenize_rt.src_to_tokens(src)` followed by `tokenize_rt.tokens_to_src(tokens)`.

### Component: Public round-trip conversion entry points

#### Function: `tokenize_rt.src_to_tokens`

**Import Path**: primary tested form `from tokenize_rt import src_to_tokens`; also available as `import tokenize_rt` then `tokenize_rt.src_to_tokens`.

**Signature:**
```python
def src_to_tokens(src: str) -> list[Token]: ...
```

**Parameters:**
- `src` (`str`): Python source text.

**Returns:**
- `list[tokenize_rt.Token]`: a list of exported `Token` named-tuple values. The minimal required schema is `Token(name, src, line=None, utf8_byte_offset=None)` with fields `name: str`, `src: str`, `line: int | None`, and `utf8_byte_offset: int | None`; `Token` instances compare by their full named-tuple value.

**Raises:**
- No project-specific exceptions are wrapped or normalized. Tokenization errors from Python tokenizer semantics propagate unchanged.

**Notes (Logic & Behavior):**
- Standard Python token categories are represented by names from Python’s token table, such as `'NAME'`, `'OP'`, `'NUMBER'`, `'STRING'`, `'NL'`, `'NEWLINE'`, and `'ENDMARKER'`.
- The token stream also includes the exported synthetic token names `tokenize_rt.UNIMPORTANT_WS` (`'UNIMPORTANT_WS'`) and `tokenize_rt.ESCAPED_NL` (`'ESCAPED_NL'`) so source can be reconstructed exactly.
- Inter-token source gaps are preserved. Inline spaces or indentation before the next real token are emitted as `UNIMPORTANT_WS` tokens at the line and UTF-8 byte offset where that whitespace starts.
- A backslash-newline sequence inside a preserved gap is emitted as `ESCAPED_NL`, with exact source text preserved. Both `'\\\n'` and `'\\\r\n'` are valid escaped-newline token sources.
- When a preserved gap spans physical lines through escaped newlines, whitespace before the escape is `UNIMPORTANT_WS` on the current line, the escape itself is `ESCAPED_NL`, and any remaining indentation or spacing on the destination line is `UNIMPORTANT_WS` on that following physical line at byte offset `0`.
- Plain newlines that Python’s tokenizer reports as part of implicit continuation remain standard `'NL'` tokens; they are not converted into `ESCAPED_NL` unless they are part of a backslash-escaped newline sequence.
- `line` is 1-based. `utf8_byte_offset` is measured in UTF-8 bytes within the physical line, not Python character indexes. After an escaped newline, the following physical line starts again at byte offset `0`.
- Multi-line real tokens, such as triple-quoted strings, remain a single token whose location is its start. The following token’s location is based on the ending physical line and UTF-8 byte position of the multi-line token.
- Empty input has a concrete token shape: `src_to_tokens('') == [Token('ENDMARKER', '', line=1, utf8_byte_offset=0)]`.
- If a non-empty input does not end with a newline, the stream still includes a `NEWLINE` token with empty source at the end of the last line, followed by `ENDMARKER` on the next line. For example, `src_to_tokens('1')` yields `Token('NUMBER', '1', line=1, utf8_byte_offset=0)`, `Token('NEWLINE', '', line=1, utf8_byte_offset=1)`, then `Token('ENDMARKER', '', line=2, utf8_byte_offset=0)`.
- Representative stream shapes:
  - `'x = 5\n'` produces `NAME`, `UNIMPORTANT_WS`, `OP`, `UNIMPORTANT_WS`, `NUMBER`, `NEWLINE`, `ENDMARKER` with exact token sources preserving the spaces and newline.
  - `'x = \\\n    5\n'` includes an `ESCAPED_NL` token for `'\\\n'` and an `UNIMPORTANT_WS` token for the four spaces on line 2.
  - Implicit continuation such as inside parentheses keeps `NL` tokens for non-terminating newlines and emits indentation as `UNIMPORTANT_WS`.

#### Function: `tokenize_rt.tokens_to_src`

**Import Path**: primary tested form `from tokenize_rt import tokens_to_src`; also available as `import tokenize_rt` then `tokenize_rt.tokens_to_src`.

**Signature:**
```python
def tokens_to_src(tokens: Iterable[Token]) -> str: ...
```

**Parameters:**
- `tokens` (`Iterable[Token]`): any iterable whose elements expose a `.src` attribute. The function does not require actual `Token` instances.

**Returns:**
- `str`: the concatenation of each element’s `.src` value in iteration order.

**Raises:**
- No validation or coercion is performed. Normal iteration errors or attribute-access errors, such as an element without `.src`, propagate from the supplied object.

**Notes (Logic & Behavior):**
- No filtering, spacing normalization, encoding conversion, or token-name checks are applied.
- `ENDMARKER` tokens produced by `src_to_tokens` have empty source, so they do not affect reconstruction.

### Component: Round-trip contract

For supported Python source text, the central invariant is:

```python
rebuilt = tokenize_rt.tokens_to_src(tokenize_rt.src_to_tokens(src))
assert rebuilt == src
```

This includes empty source, Unicode-containing source, files with normal trailing newlines, files without a trailing newline, and source using backslash continuations. The invariant depends on representing all formatting-only regions as explicit `Token` values rather than discarding them during tokenization.

## Rich token and offset metadata

This ability defines the public value objects used throughout `tokenize-rt` token streams: tokens carry their type, exact source text, and starting source position, while offsets provide a compact comparable key for matching token positions with other analyses such as AST locations.

### Component: Public token and offset data types

Both data types are top-level exports of the `tokenize_rt` module and must behave like `typing.NamedTuple` classes: immutable, tuple-unpackable, tuple-comparable, and with equality based on field order and field values.

#### Class: `tokenize_rt.Token`

**Import Path**: `from tokenize_rt import Token`

**Signature:**
```python
class Token(NamedTuple):
    name: str
    src: str
    line: int | None = None
    utf8_byte_offset: int | None = None
```

**Constructor contract:**
`Token` is directly constructible as `Token(name, src, line=None, utf8_byte_offset=None)` using either positional arguments in the declared field order or keyword arguments with the exact names `name`, `src`, `line`, and `utf8_byte_offset`. The last two fields default to `None` when omitted.

**Fields:**
- `name` (`str`): token type name, usually from `tokenize.tok_name` such as `'NAME'`, `'STRING'`, `'OP'`, `'NEWLINE'`, or this project’s synthetic names such as `'ESCAPED_NL'` and `'UNIMPORTANT_WS'`.
- `src` (`str`): exact source text represented by the token.
- `line` (`int | None`, default `None`): 1-based source line where the token starts when position metadata is known.
- `utf8_byte_offset` (`int | None`, default `None`): starting column within `line`, measured in UTF-8 bytes rather than Python character indexes, when position metadata is known.

**Behavior:**
- `Token` instances compare using standard named-tuple equality. For example, equality against another `Token(...)` depends on all four fields in the order `name`, `src`, `line`, `utf8_byte_offset`.
- `Token` itself does not validate or compute position values supplied by callers. Position metadata is assigned by producers such as `src_to_tokens`.
- When produced by `src_to_tokens`, `line` and `utf8_byte_offset` are the starting location of the token. For `x = 5\n`, the produced token offsets progress as byte offsets `0`, `1`, `2`, `3`, `4`, `5`, followed by the `ENDMARKER` at line `2`, offset `0`.
- Multi-line tokens keep the start location of the token itself; later tokens resume with positions on the physical line where they begin.

#### Property: `tokenize_rt.Token.offset`

**Access form:** `token.offset` (read-only property, not `token.offset()`)

**Signature:**
```python
@property
def offset(self) -> Offset: ...
```

**Returns:**
- `Offset`: a new offset value object containing the token’s current `line` and `utf8_byte_offset` values.

**Behavior:**
- `tokenize_rt.Token.offset` performs no validation, normalization, or recomputation; it simply exposes the token’s two position fields as an `Offset`.
- If a token was constructed without explicit position metadata, `token.offset` returns `Offset(line=None, utf8_byte_offset=None)`.
- The property is useful when a token location needs to be used as a single comparable value or dictionary key, especially for cross-referencing tokenized source with AST byte offsets.

#### Class: `tokenize_rt.Offset`

**Import Path**: `from tokenize_rt import Offset`

**Signature:**
```python
class Offset(NamedTuple):
    line: int | None = None
    utf8_byte_offset: int | None = None
```

**Constructor contract:**
`Offset` is a public, directly constructible top-level value object. It supports `Offset()`, `Offset(line, utf8_byte_offset)`, and keyword construction with the exact field names `line` and `utf8_byte_offset`. Both fields default to `None`.

**Fields:**
- `line` (`int | None`, default `None`): 1-based source line, or `None` when unknown.
- `utf8_byte_offset` (`int | None`, default `None`): UTF-8 byte column within the line, or `None` when unknown.

**Behavior:**
- `Offset()` is equivalent to `Offset(line=None, utf8_byte_offset=None)`.
- `Offset` uses standard named-tuple value semantics, so it is immutable, unpackable, and compares by the ordered pair `(line, utf8_byte_offset)`.
- `Token.offset` must return this `Offset` type, not an arbitrary tuple or private helper object.

## Extended non-coding token model

This ability extends the standard Python token stream with explicit formatting-only token names while keeping all entries in the same `Token(name, src, line, utf8_byte_offset)` model. The added names let callers preserve exact source text in `Token.src` while using `Token.name` to distinguish syntax-bearing tokens from whitespace, comments, and continuation separators.

### Component: Public non-coding token constants

#### Constant: `ESCAPED_NL`

**Import Path**: `from tokenize_rt import ESCAPED_NL` (also available as `import tokenize_rt; tokenize_rt.ESCAPED_NL`)

**Value:**
```python
ESCAPED_NL = 'ESCAPED_NL'
```

**Behavior:**
`ESCAPED_NL` is the token-name string used for a backslash-escaped physical newline that participates in line continuation. `src_to_tokens()` emits a `Token` whose `.name` is `ESCAPED_NL` and whose `.src` is the exact backslash-newline spelling from the source. Supported emitted `.src` spellings include `'\\\n'`, `'\\\r\n'`, and `'\\\r'`.

The backslash-newline sequence itself becomes the `ESCAPED_NL` token whether or not there is ordinary space immediately before the backslash. For example, in both `x = \\\n    5\n` and `x =\\\n    5\n`, the continuation sequence is represented by `Token(ESCAPED_NL, '\\\n', ...)`; any separate spaces before or after it are represented independently.

#### Constant: `UNIMPORTANT_WS`

**Import Path**: `from tokenize_rt import UNIMPORTANT_WS` (also available as `import tokenize_rt; tokenize_rt.UNIMPORTANT_WS`)

**Value:**
```python
UNIMPORTANT_WS = 'UNIMPORTANT_WS'
```

**Behavior:**
`UNIMPORTANT_WS` is the token-name string used for source whitespace that must be preserved for round-tripping but is not itself a Python token emitted by the standard tokenizer. `src_to_tokens()` uses it for gap text such as inline spaces between tokens and indentation in continued expressions. Its `.src` field contains the exact whitespace text, and `.line` / `.utf8_byte_offset` identify where that whitespace begins.

`UNIMPORTANT_WS` does not replace every newline-like separator. Logical statement terminators remain ordinary `NEWLINE` tokens, and non-terminating newlines inside implicit continuation remain ordinary `NL` tokens. When a preserved whitespace region contains a backslash-escaped newline, the stream is split so ordinary whitespace is emitted as `UNIMPORTANT_WS` and the continuation sequence is emitted as `ESCAPED_NL`.

### Component: Shared non-coding classification set

#### Constant: `NON_CODING_TOKENS`

**Import Path**: `from tokenize_rt import NON_CODING_TOKENS` (also available as `import tokenize_rt; tokenize_rt.NON_CODING_TOKENS`)

**Value:**
```python
NON_CODING_TOKENS = frozenset(('COMMENT', ESCAPED_NL, 'NL', UNIMPORTANT_WS))
```

**Members:**
- `'COMMENT'`
- `ESCAPED_NL` / `'ESCAPED_NL'`
- `'NL'`
- `UNIMPORTANT_WS` / `'UNIMPORTANT_WS'`

**Behavior:**
`NON_CODING_TOKENS` is a `frozenset` of token-name strings, not token objects. Callers should use it as a membership test against `token.name`, for example conceptually `token.name in NON_CODING_TOKENS`.

The set intentionally mixes standard tokenizer names with tokenize-rt’s synthetic names. Comments remain ordinary standard `COMMENT` tokens in the stream; they are not synthetic tokens, but their name is included in this shared non-coding classification. `NL` is included because it represents a non-terminating newline in contexts such as implicit continuation. `NEWLINE` is intentionally not included: it terminates a logical statement and is not part of this non-coding set. The set also does not include names such as `INDENT` or `DEDENT`.

Joined-string detection and similar structural scans rely on this exact name set to skip comments, escaped newlines, non-significant newlines, and preserved whitespace without inspecting token source text.

### Component: Stream-level producer contract

#### Function: `src_to_tokens`

**Import Path**: `from tokenize_rt import src_to_tokens` (also available as `import tokenize_rt; tokenize_rt.src_to_tokens`)

**Signature:**
```python
def src_to_tokens(src: str) -> list[Token]: ...
```

**Behavior specific to this model:**
`src_to_tokens()` returns a single ordered stream containing both standard token names, such as `'NAME'`, `'OP'`, `'COMMENT'`, `'NL'`, `'NEWLINE'`, and `'ENDMARKER'`, and the two tokenize-rt names `ESCAPED_NL` and `UNIMPORTANT_WS`. These names always appear in each returned token’s `.name` field; the original text for the token or formatting segment appears in `.src`.

Observable examples of the extended model include:
- `x = 5\n` contains `UNIMPORTANT_WS` tokens for the spaces around `=`.
- `x =\\\n    5\n` contains `ESCAPED_NL` for `'\\\n'` at the backslash position and `UNIMPORTANT_WS` for the indentation on the following line.
- `x # c\n` contains a standard `COMMENT` token for `'# c'`, followed by a standard `NEWLINE`; only the comment name, not the newline terminator, belongs to `NON_CODING_TOKENS`.
- Parenthesized or otherwise implicitly continued code uses standard `NL` tokens for non-terminating newlines, with surrounding indentation preserved as `UNIMPORTANT_WS`.

Because `tokens_to_src()` reconstructs by concatenating token `.src` values, these synthetic token categories are part of the lossless round-trip contract as well as the non-coding classification contract.

## String literal parsing helpers

These helpers split source substrings used for Python string literals into reusable pieces for token-based refactoring. They operate on plain `str` values, and are commonly used with the `.src` value of `STRING` tokens produced by `src_to_tokens()`, but they do not require or inspect `Token` objects.

### Component: Regex-based source partitioning

#### Function: `tokenize_rt._re_partition`

**Import Path**: `from tokenize_rt import _re_partition`

**Signature:**
```python
def _re_partition(regex: Pattern[str], s: str) -> tuple[str, str, str]:
```

**Parameters:**
- `regex` (`Pattern[str]`): a compiled regular expression; the helper uses ordinary `regex.search(s)` semantics.
- `s` (`str`): input text to partition.

**Returns:**
A tuple `(before, match, after)` based on the first search match:
- `before`: `s` before the match,
- `match`: the exact matched substring from `s`,
- `after`: `s` after the match.

If `regex.search(s)` finds no match, `tokenize_rt._re_partition` returns `(s, '', '')`.

**Behavioral examples:**
```python
_re_partition(re.compile('z'), 'abc') == ('abc', '', '')
_re_partition(re.compile('b'), 'abc') == ('a', 'b', 'c')
```

### Component: String literal prefix/body splitting

#### Function: `tokenize_rt.parse_string_literal`

**Import Path**: `from tokenize_rt import parse_string_literal`

**Signature:**
```python
def parse_string_literal(src: str) -> tuple[str, str]:
```

**Parameters:**
- `src` (`str`): source text to split, usually the source text of a Python string literal.

**Returns:**
A 2-tuple `(prefix, string)`:
- `prefix`: all characters before the first single quote (`'`) or double quote (`"`) in `src`, returned unchanged.
- `string`: everything from that first quote character through the end of `src`, returned unchanged.

If `src` contains neither quote character, the whole input is treated as the prefix and the quoted-string part is empty: `parse_string_literal('abc') == ('abc', '')`. This helper does not validate whether the prefix is legal Python syntax and does not normalize case or content.

**Raises:**
- No repository-defined exception is raised for malformed string-literal syntax. Inputs of unsupported types fail according to normal regular-expression/type behavior.

**Behavioral examples:**
```python
parse_string_literal('""') == ('', '""')
parse_string_literal('u"foo"') == ('u', '"foo"')
parse_string_literal('F"hi"') == ('F', '"hi"')
parse_string_literal('r"""x"""') == ('r', '"""x"""')
```

**Notes (Logic & Behavior):**
- The split is based only on the first occurrence anywhere in `src` of either quote character; it is not a Python parser and does not special-case triple quotes beyond preserving them in the returned `string` portion.
- The quote search is not limited to a single physical line, so multiline source text is partitioned using the same first-quote rule.
- Because both return values are direct substrings of `src`, callers can modify prefixes or quoted bodies while preserving exact source text for round-trip rewriting workflows.

### Component: Relationship to tokenization workflows

For source-rewriting code, a typical use is to locate a `STRING` token in the `src_to_tokens()` output and pass that token’s `.src` to `tokenize_rt.parse_string_literal`. The helper’s contract remains string-only: it returns source substrings, not parsed AST values, and it does not depend on token positions, token names, or tokenizer normalization.

## Joined string detection

This ability locates the source-token indices for the `STRING` tokens that form an implicitly joined string literal. It is useful when a refactoring tool has a full round-trippable token stream and needs to recover just the literal parts, even when the literal is followed by attribute access or enclosed in parentheses.

### Component: Backward scan for joined string literals

**Import Path**: `from tokenize_rt import rfind_string_parts`
**Also available as**: `import tokenize_rt` then `tokenize_rt.rfind_string_parts(...)`

#### Function: `tokenize_rt.rfind_string_parts`

**Signature:**
```python
def rfind_string_parts(tokens: Sequence[Token], i: int) -> tuple[int, ...]: ...
```

**Parameters:**
- `tokens` (`Sequence[Token]`): An indexable token sequence, normally the full list returned by `tokenize_rt.src_to_tokens(...)`.
- `i` (`int`): The token index where the reverse scan begins. It should be positioned at the end of the string-literal portion being inspected: either on the last `STRING` token of an unparenthesized joined literal, or on a closing `)` that belongs to a parenthesized string literal. It does not need to point directly at a `STRING` token.

**Returns:**
- `tuple[int, ...]`: Indices of the matched `STRING` tokens, ordered from left to right as they appear in `tokens`.
- The indices are positions in the original, full token list, including whitespace, comments, `NL`, and synthetic formatting tokens; they are not ordinal positions in a filtered list.
- Returns `()` when the scan position does not identify a string literal or joined string-literal group.

**Raises:**
- No custom exception type or validation error is defined. Callers are expected to pass a usable sequence and a sensible starting index; ordinary sequence indexing errors are not wrapped.

**Notes (Logic & Behavior):**
- Adjacent `STRING` tokens are treated as parts of the same implicitly concatenated literal, with formatting-only separators ignored between parts.
- The only separators ignored for matching are the library’s non-coding token names: `COMMENT`, `ESCAPED_NL`, `NL`, and `UNIMPORTANT_WS`. Other significant tokens end the match or make a parenthesized candidate invalid.
- Parenthesized string-literal groups are accepted, including nested parentheses, as long as the parenthesized content is only string tokens plus ignored non-coding tokens and parentheses.
- The function can recover the literal portion from a larger expression. For example, a string followed by `.capitalize()` can still be found when `i` points at the last token of the string-literal portion rather than at the end of the whole expression.
- Parenthesized forms that are actually call syntax are rejected. A parenthesized string preceded by a non-keyword `NAME`, `]`, or `)` is treated as call-like and returns `()` rather than the inner string index.
- Keywords are not treated as call heads for this purpose, so keyword/operator contexts before a parenthesized literal remain valid.
- Tokenizer-version differences are inherited from `src_to_tokens(...)`: if the tokenizer does not emit a literal form as a `STRING` token, `rfind_string_parts` will not report it as a string part.

**Representative examples:**
```python
rfind_string_parts(src_to_tokens('""'), 0) == (0,)
rfind_string_parts(src_to_tokens('"foo" "bar"'), 2) == (0, 2)
```

For public joined-literal use cases inside larger expressions:
```python
tokens = src_to_tokens('"foo" "bar".capitalize()')
rfind_string_parts(tokens, 2) == (0, 2)

tokens = src_to_tokens('("foo" "bar").capitalize()')
rfind_string_parts(tokens, 4) == (1, 3)
```

Parenthesized and multiline joined strings are supported when `i` points at the closing parenthesis for that literal group:
```python
rfind_string_parts(src_to_tokens('(\n    "foo"\n    "bar"\n)'), 8) == (3, 6)
rfind_string_parts(src_to_tokens('((("foo")))'), 6) == (3,)
```

A joined string inside a surrounding call can still be detected when the scan starts at the string portion itself:
```python
rfind_string_parts(src_to_tokens('print(\n    "foo"\n    "bar"\n)'), 7) == (4, 7)
```

Non-string and call-like targets return an empty tuple:
```python
rfind_string_parts(src_to_tokens('print'), 0) == ()
rfind_string_parts(src_to_tokens('x(1, "foo")'), 6) == ()
rfind_string_parts(src_to_tokens('x ("foo")'), 4) == ()
rfind_string_parts(src_to_tokens('x[0]("foo")'), 6) == ()
rfind_string_parts(src_to_tokens('x(0)("foo")'), 6) == ()
```

Operator or keyword contexts before a parenthesized literal are valid rather than call-like:
```python
rfind_string_parts(src_to_tokens('a + ("foo")'), 6) == (5,)
rfind_string_parts(src_to_tokens('a or ("foo")'), 6) == (5,)
```

## Reverse token traversal utilities

This ability provides a small reverse-indexed iteration helper for source-rewriting workflows: callers can walk a token stream from the end toward the beginning while still receiving each element’s original list position.

### Component: Reverse indexed iteration

#### Function: `tokenize_rt.reversed_enumerate`

**Import Path**: primary tested/public form: `from tokenize_rt import reversed_enumerate`. The function is also available as `tokenize_rt.reversed_enumerate` after `import tokenize_rt`.

**Signature:**
```python
def reversed_enumerate(
    tokens: Sequence[Token],
) -> Generator[tuple[int, Token], None, None]: ...
```

**Parameters:**
- `tokens`: Conventionally a `Sequence[Token]`, such as the list returned by `src_to_tokens(...)`. The runtime behavior is generic: elements do not need to be `Token` instances. The input only needs to be sized and support integer indexing for the valid positions in the sequence.

**Returns:**
- A lazy iterator yielding `(index, element)` pairs.
- `index` is the element’s original zero-based position in the input sequence.
- Pairs are yielded in descending index order, starting at `len(tokens) - 1` and ending at `0`.
- Empty input yields no items; for example, `list(reversed_enumerate([])) == []`.

**Raises:**
- No custom exceptions are defined. If the object passed as `tokens` does not support the required length or indexing operations, the normal exception from that operation propagates.

**Notes (Logic & Behavior):**
- The helper does not inspect element attributes, token names, source text, offsets, or token categories. It does not skip or filter anything; every element in the input sequence is yielded exactly once, paired with its original index.
- The iteration is lazy, so callers may consume it incrementally with `next(...)` or materialize it with `list(...)`.
- Token-specific details in examples come entirely from the input sequence, not from any special handling inside `tokenize_rt.reversed_enumerate`.

**Compatibility example:**
With a source-preserving token stream:
```python
tokens = src_to_tokens('x = 5\n')
ret = reversed_enumerate(tokens)
next(ret) == (6, Token('ENDMARKER', '', line=2, utf8_byte_offset=0))
list(ret) == [
    (5, Token('NEWLINE', '\n', line=1, utf8_byte_offset=5)),
    (4, Token('NUMBER', '5', line=1, utf8_byte_offset=4)),
    (3, Token(UNIMPORTANT_WS, ' ', line=1, utf8_byte_offset=3)),
    (2, Token('OP', '=', line=1, utf8_byte_offset=2)),
    (1, Token(UNIMPORTANT_WS, ' ', line=1, utf8_byte_offset=1)),
    (0, Token('NAME', 'x', line=1, utf8_byte_offset=0)),
]
```
The same ordering contract applies to non-token sequences as well: the helper yields original indices and original elements in reverse positional order.

## Token stream inspection CLI

This ability exposes the round-trippable tokenizer as a small inspection command: given a Python source file, it prints the exact token stream with each token’s line, UTF-8 byte offset, token name, and original source text.

### Component: Public CLI entry points

#### Function: `tokenize_rt.main`

**Import Path**: `from tokenize_rt import main`

**Signature:**
```python
def main(argv: Sequence[str] | None = None) -> int: ...
```

**Parameters:**
- `argv` (`Sequence[str] | None`, default `None`): command-line argument strings to parse. Supplying a sequence allows programmatic invocation. When `None`, normal `argparse` command-line parsing behavior is used.

**Returns:**
- `int`: returns `0` after successfully reading, tokenizing, and printing the file.

**Side Effects:**
- Writes the rendered token stream to standard output. The rendered text is not returned from `main()`; the return value is only the integer status code.

**Behavior:**
- The CLI accepts exactly one repository-specific argument: the required positional `filename`. There are no custom options beyond the default help behavior provided by `argparse.ArgumentParser`.
- On success, it opens the given filename in default text mode, reads the entire file contents into a `str`, and passes that string to `src_to_tokens()`.
- It iterates over every `Token` returned by `src_to_tokens()` in token-stream order. It must not sort, filter, or omit tokens.
- For each token, it prints one line using the token’s own fields:
  ```text
  {token.line}:{token.utf8_byte_offset} {token.name} {token.src!r}
  ```
- Because the output is based directly on `src_to_tokens()`, it includes synthetic and terminal tokens such as `UNIMPORTANT_WS`, `ESCAPED_NL`, `NEWLINE`, and `ENDMARKER` whenever those tokens are present in the stream. Offsets are the same UTF-8 byte offsets carried by the `Token` objects.

**Example output:**
For a file containing `x = 5\n`, successful output is exactly:
```text
1:0 NAME 'x'
1:1 UNIMPORTANT_WS ' '
1:2 OP '='
1:3 UNIMPORTANT_WS ' '
1:4 NUMBER '5'
1:5 NEWLINE '\n'
2:0 ENDMARKER ''
```

**Errors and process behavior:**
- Invalid command-line usage follows normal `argparse` behavior, including raising `SystemExit` for parse failures.
- File access errors are not converted into repository-specific exceptions; normal text-file opening behavior applies.
- When the module is executed directly, process termination should use the integer status returned by `tokenize_rt.main`.

### Component: Installed console script

**Entry point:**
```text
tokenize-rt = tokenize_rt:main
```

Installing the package provides a `tokenize-rt` command that invokes the same `tokenize_rt.main` function, so the console script and programmatic entry point share the same argument parsing, stdout format, token ordering, and success status contract.

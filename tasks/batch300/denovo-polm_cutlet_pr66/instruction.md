Implement the Python repository from scratch in `/workspace/cutlet` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`cutlet` is a Python romanization library for converting Japanese text into romaji. It is built for applications that need more than character-by-character transliteration: the library normalizes input text, tokenizes it with fugashi/MeCab, uses dictionary readings and lemmas when available, and then renders spaced romaji according to a selected romanization system. The main interface is the `Cutlet` class, with a small companion CLI for line-oriented conversion from standard input.

The repository centers on configurable Japanese-to-romaji conversion rather than general NLP. `Cutlet` supports Modified Hepburn, Kunreishiki, and Nihonshiki (`nippon` as an alias), and it includes practical output rules such as particle-specific spellings, proper-noun capitalization, foreign-word spellings from UniDic lemmas, and URL slug generation. Callers can also customize behavior by adding whole-word exceptions or overriding individual kana mappings.

Major workflows include:
- **Sentence and word romanization** through `Cutlet.romaji()`, combining text normalization, tokenizer output, kana mapping, and punctuation-aware spacing.
- **System-specific rendering** for Hepburn, Kunrei, and Nihon variants, including differences in kana and particle handling.
- **Project-specific customization** via built-in exceptions, user-added exceptions, and per-kana mapping updates.
- **Slug creation** with `Cutlet.slug()`, which romanizes text and collapses non-alphanumeric runs into hyphenated identifiers.
- **Command-line conversion** through the `cutlet` console script for quick interactive use or shell pipelines.

## Romaji conversion engine

The romaji conversion engine is centered on `cutlet.cutlet.Cutlet`, exposed as the package-level `Cutlet`, which normalizes text, tokenizes it with fugashi/MeCab, converts each node to romaji, annotates token spacing, and renders the final string.

### Component: Public converter object

#### Class: `cutlet.cutlet.Cutlet`

**Import Path**: primary public form: `from cutlet import Cutlet`. Also supported by package export: `import cutlet; cutlet.Cutlet(...)`.

**Signature:**
```python
class Cutlet:
    def __init__(
        self,
        system: str = "hepburn",
        use_foreign_spelling: bool = True,
        ensure_ascii: bool = True,
        mecab_args: str = "",
    ) -> None: ...
```

**Constructor behavior:**
- `system` accepts `"hepburn"`, `"kunrei"`, and `"nihon"`; `"nippon"` is accepted and stored as `self.system == "nihon"`.
- An invalid system prints exactly `unknown system: {system}` and re-raises the underlying `KeyError` from system lookup.
- Constructs and stores `self.tagger = fugashi.Tagger(mecab_args)`.
- Creates a per-instance mutable `self.table` copy of the selected kana mapping and loads mutable whole-token overrides into `self.exceptions`.
- Stores `self.use_foreign_spelling` and `self.ensure_ascii`; callers may mutate these attributes after construction and later conversions must observe the new values.

### Component: Sentence rendering API

#### Method: `cutlet.cutlet.Cutlet.romaji`

**Signature:**
```python
def romaji(self, text: str | None, capitalize: bool = True, title: bool = False) -> str: ...
```

**Behavior:**
- Returns `""` immediately for falsy input such as `None` or `""`; this happens before normalization or tokenization.
- Otherwise performs the lifecycle: `normalize_text(text)` → `self.tagger(normalized_text)` → `self.romaji_tokens(words, capitalize, title)` → `''.join(str(tok) for tok in tokens).strip()`.
- `capitalize=True` affects only the first character of the first returned token surface when that first token has a non-empty surface. It is not title casing. `capitalize=False` disables this sentence-initial capitalization, but proper-noun/title handling inside `romaji_tokens()` still applies.
- `title=True` is passed through to `romaji_tokens()` for title-style token capitalization.

### Component: Structured token output

#### Method: `cutlet.cutlet.Cutlet.romaji_tokens`

**Signature:**
```python
def romaji_tokens(self, words: object, capitalize: bool = True, title: bool = False) -> list: ...
```

**Parameters and returns:**
- `words` must be a normalized, sequence-like collection of fugashi/MeCab nodes, supporting `len(words)` and neighbor access by index. The usual input is `self.tagger(normalize_text(text))` or an equivalent normalized tagger result.
- Returns one token object per input node; output length matches input length even when a token renders as an empty string.
- Each returned token exposes at least:
  - `surface: str` — rendered romaji, punctuation, ASCII text, or `""`.
  - `space: bool` — whether a single trailing space is emitted after this token.
  - `foreign: bool` — exactly `self.use_foreign_spelling and has_foreign_lemma(word)` for the corresponding node.
  - `__str__()` — returns `surface + " "` when `space` is true, otherwise `surface`.

**Capitalization and joining behavior:**
- `romaji_tokens()` calls `cutlet.cutlet.Cutlet.romaji_word` for each node.
- Proper nouns (`word.feature.pos2 == "固有名詞"`) are title-cased regardless of the `title` argument.
- With `title=True`, a token is title-cased unless its `word.feature.pos1` is one of `"助詞"`, `"助動詞"`, or `"接尾辞"`, and unless the previous word is a prefix (`"接頭辞"`).
- If a previous output token ends with the unresolved small-tsu marker `っ` and the current romaji is non-empty, that marker is replaced with the first character of the current romaji. After all tokens are assembled, any remaining `っ` characters are removed from token surfaces.
- Spacing is token metadata, not a string post-process. Observable spacing rules include: opening Japanese quotes `「`/`『` and opening ASCII brackets `(`/`[` force a space before the opener by setting the previous token’s `space`; `/` does not force surrounding spaces; an apostrophe token immediately followed by an adjacent alphabetic token removes the previous trailing space and has no trailing space itself; no space is added after prefixes, before punctuation or suffix tokens, between adjacent digit tokens, after foreign-lemma tokens ending in `-`, or for verb/adjective/auxiliary combinations that should join within a word form.

### Component: Per-node romanization

#### Method: `cutlet.cutlet.Cutlet.romaji_word`

**Signature:**
```python
def romaji_word(self, word: object) -> str: ...
```

**Behavior, in precedence order:**
1. If `word.surface` is present in `self.exceptions`, return that override.
2. If `word.surface.isdigit()` or `word.surface.isascii()`, return `word.surface` unchanged.
3. If `word.is_unk` and `word.char_type` identifies hiragana or katakana, convert the token surface from katakana to hiragana as needed and map that kana surface through the active table.
4. If `word.is_unk` but is not kana, return one `?` per character when `self.ensure_ascii` is true; otherwise return `word.surface` unchanged.
5. If `word.feature.pos1 == "補助記号"`, return the active-table punctuation mapping for `word.surface`, or `""` for unrecognized punctuation.
6. Apply system-specific particle spellings for `wa`, `e`, and `o` according to the instance’s selected system.
7. If `self.use_foreign_spelling` is true and the node has a usable foreign lemma, return the substring of `word.feature.lemma` after the first `-`.
8. If `word.feature.kana` is present, convert that katakana reading to hiragana and map it through the active table.
9. Otherwise return `word.surface`.

### Component: Convenience methods on the converter

#### Method: `cutlet.cutlet.Cutlet.slug`

**Signature:**
```python
def slug(self, text: str) -> str: ...
```

Returns a URL-friendly slug derived from `self.romaji(text)`: lowercase the romaji result, replace every run matching `[^a-z0-9]+` with `-`, and strip leading/trailing hyphens. Because it delegates to `romaji()`, it inherits the instance’s normalization, mapping, foreign-spelling, and capitalization behavior before lowercasing.

#### Method: `cutlet.cutlet.Cutlet.update_mapping`

**Signature:**
```python
def update_mapping(self, key: str, val: str) -> None: ...
```

Overrides one entry in the instance’s active kana mapping by assigning into `self.table`. The change is instance-local, performs no key validation, returns `None`, and affects subsequent `cutlet.cutlet.Cutlet.romaji_word`, `cutlet.cutlet.Cutlet.romaji_tokens`, `cutlet.cutlet.Cutlet.romaji`, and `cutlet.cutlet.Cutlet.slug` calls that consult the mapping.

## Romanization system selection

cutlet selects a romanization standard when a `Cutlet` instance is created. The selected system becomes instance state and affects all later output from that instance, including word conversion, sentence rendering, slugs, CLI conversion, and any kana-level overrides applied after construction.

### Component: Public system selector on `Cutlet`

**Import Path**: `from cutlet import Cutlet`
**Also supported**: `import cutlet; cutlet.Cutlet(...)`

#### Class: `Cutlet`

**Signature:**
```python
class Cutlet:
    def __init__(
        self,
        system='hepburn',
        use_foreign_spelling=True,
        ensure_ascii=True,
        mecab_args='',
    ): ...
```

**Parameters:**
- `system`: Romanization system name. Supported values are `'hepburn'`, `'kunrei'`, and `'nihon'`; `'nippon'` is accepted as an alias for `'nihon'`.
- `use_foreign_spelling`, `ensure_ascii`, `mecab_args`: normal `Cutlet` options that coexist with system selection and do not add more system names.

**State and errors:**
- `Cutlet` is re-exported from the package root; the package-root import is the canonical public form for this feature.
- Passing `system='nippon'` normalizes the stored `self.system` value to `'nihon'` and uses Nihonshiki behavior thereafter.
- For any unsupported name after alias normalization, construction prints exactly `unknown system: {system}` using the lookup key, then re-raises the original `KeyError` from the system table lookup. It is not converted to a custom exception.
- The selected base mapping is copied into the instance, so `update_mapping()` changes only that instance while preserving the selected system as the starting point.

### Component: Observable system-specific output rules

System choice is visible through `Cutlet.romaji(...)`, `Cutlet.romaji_word(...)`, `Cutlet.slug(...)`, and all kana conversion performed by the instance.

#### Particle spellings

The particle overrides apply only when the tokenizer marks the token as a particle (`pos1 == '助詞'`) and the dictionary pronunciation is the relevant kana pronunciation:

| Particle pronunciation | Hepburn output | Kunrei output | Nihon output |
| --- | --- | --- | --- |
| `ワ` | `wa` | `wa` | table-based `ha` |
| `エ` | `e` | `e` | table-based `he` |
| `オ` | `wo` | `o` | `wo` |

For example, for `彼女は王への手紙を読み上げた。` the three systems produce:
- Hepburn: `Kanojo wa ou e no tegami wo yomiageta.`
- Kunrei: `Kanozyo wa ou e no tegami o yomiageta.`
- Nihon: `Kanozyo ha ou he no tegami wo yomiageta.`

#### Kana spelling differences

Most non-particle differences come from the selected kana table. Important table-driven contrasts include:
- Hepburn uses forms such as `し -> shi`, `じ -> ji`, `ち -> chi`, `つ -> tsu`, `ふ -> fu`, `しゃ/しゅ/しょ -> sha/shu/sho`, `じゃ/じゅ/じょ -> ja/ju/jo`, and `ちゃ/ちゅ/ちょ -> cha/chu/cho`.
- Kunrei changes those to forms such as `し -> si`, `じ -> zi`, `ち -> ti`, `つ -> tu`, `ふ -> hu`, `しゃ/しゅ/しょ -> sya/syu/syo`, `じゃ/じゅ/じょ -> zya/zyu/zyo`, and `ちゃ/ちゅ/ちょ -> tya/tyu/tyo`.
- Nihon uses the Kunrei-style forms and additionally distinguishes `ぢ -> di` and `づ -> du`.

Representative outputs include `Cutlet().romaji("抹茶") == "Matcha"`, `Cutlet('kunrei').romaji("抹茶") == "Mattya"`, and `Cutlet('kunrei').romaji("富士山") == "Huzi yama"`.

#### Sokuon before `ち`

Hepburn alone uses the special `っ + ち` rendering that yields `tch`-style output after consonant doubling, so words like `抹茶` and `やっちゃった！` render as `Matcha` and `Yacchatta!`. Non-Hepburn systems use their selected table spelling for `ち/ちゃ`, producing forms such as `Mattya` under Kunrei.

### Component: Public mapping tables

**Import Path**: `from cutlet.mapping import HEPBURN, KUNREISHIKI, NIHONSHIKI`

`HEPBURN`, `KUNREISHIKI`, and `NIHONSHIKI` are public dictionaries containing the kana and punctuation mappings used as the base tables for the three romanization systems. They include the system-specific entries described above plus the shared kana, digraph, small-kana, long-mark, and punctuation entries needed by normal conversion. A `Cutlet` instance starts from one of these dictionaries according to `system`, then reads its instance table for all later conversion and customization.

### Component: CLI system selection

**Import Path**: `from cutlet.cli import main`

#### Function: `main`

**Signature:**
```python
def main(): ...
```

The console script entry point `cutlet = cutlet.cli:main` uses the same system selector as the library API. It imports `Cutlet` from the package root, reads the first positional command-line argument as the system name, defaults to `'hepburn'` when no argument is provided, constructs `Cutlet(system)`, and romanizes each stripped input line. Therefore the CLI accepts `hepburn`, `kunrei`, `nihon`, and `nippon`, and invalid names fail exactly as `Cutlet(system)` fails, with no separate CLI validation layer.

## Kana mapping and orthographic handling

This ability is the low-level orthographic layer used by `Cutlet` after normalization and tokenizer reading lookup: it turns kana readings into romaji fragments, handling digraphs, small kana, sokuon, long-vowel marks, syllabic `ん`, iteration marks, punctuation mappings, and uncommon kana variants before higher-level token formatting finishes spacing and capitalization.

### Component: Public entry points that expose kana handling

**Import Path**: `from cutlet import Cutlet, normalize_text`

#### Class: `Cutlet`

Relevant methods on the public `Cutlet` object:

```python
class Cutlet:
    def update_mapping(self, key, val): ...
    def map_kana(self, kana): ...
    def get_single_mapping(self, pk, kk, nk): ...
```

`map_kana()` and `get_single_mapping()` are low-level methods used by `romaji_word()` rather than separate top-level APIs. In normal repository workflow, higher-level code first converts tokenizer katakana readings or unknown kana surfaces to hiragana with `jaconv.kata2hira(...)`, then passes that preprocessed string to `map_kana()`. `map_kana()` does not normalize width, does not tokenize, and does not guard arbitrary Unicode; truly unmapped direct input falls through to the active mapping table and may raise `KeyError`.

#### Function: `normalize_text`

```python
def normalize_text(text): ...
```

`normalize_text` is available from the package root. It expects a string and returns a string after applying Unicode NFKC normalization, converting full-width Latin/alphanumeric characters to half-width while leaving kana intact, and converting half-width katakana to full-width while leaving ASCII and digits intact. `Cutlet.romaji()` calls this before tokenization; `map_kana()` itself does not.

### Component: Base mapping tables and voicing support

The mapping module provides the base tables `HEPBURN`, `KUNREISHIKI`, and `NIHONSHIKI`. A `Cutlet` instance copies one of these into `self.table`, so later kana lookup and `update_mapping()` are instance-local.

The tables cover standard hiragana, common digraphs such as `しゃ`/`じゃ`/`ちゃ`, small-kana entries, punctuation and quote/bracket symbols, combining dakuten/handakuten marks by themselves as empty output, the long-vowel mark `ー`, and several uncommon kana or extension characters used to avoid failures on unusual katakana/kana-like input. Punctuation spellings from this layer include mappings such as Japanese full stop to `.`, comma to `,`, Japanese question/exclamation marks to `?`/`!`, Japanese quotes to `"`, and middle dot to `/`; final spacing around those punctuation tokens is handled later by token formatting.

System tables differ in their observable spellings: Kunrei changes forms such as `し -> si`, `じ -> zi`, `ち -> ti`, `つ -> tu`, `ふ -> hu`, and digraphs like `しゃ -> sya`, `じゃ -> zya`, `ちゃ -> tya`; Nihonshiki builds on Kunrei and additionally distinguishes `ぢ -> di` and `づ -> du`. Hepburn also enables the `っち` special case described below through the instance’s system flags.

Supporting helper `add_dakuten(kk)` returns the voiced kana counterpart for kana that have one, and returns `None` when no voiced form is available. The support data names `UNVOICED` and `VOICED` are only used for that voicing relationship.

### Component: Kana sequence conversion rules

`Cutlet.map_kana(kana)` returns one romaji string by applying `get_single_mapping(previous, current, next)` across the input sequence. The active `self.table` is the source of ordinary kana spellings and can be affected by `update_mapping()`.

The important observable rules are:

- **Explicit digraphs take precedence.** If a two-kana sequence is present in the table, its table value is used instead of composing from smaller pieces. This is what preserves table-specific spellings such as Hepburn `sha`/`ja`/`cha` versus Kunrei `sya`/`zya`/`tya`.
- **Fallback small-kana composition.** When a normal kana is followed by a recognized small kana and no explicit table digraph exists, the result is composed from the current kana’s mapping with its final character removed plus the small kana’s mapping. Standalone small kana produce `''`. A sokuon immediately before a small kana is ignored as invalid.
- **Long-vowel mark `ー`.** If the previous character has a table mapping, `ー` repeats the last character of that previous mapping, not a linguistically inferred vowel. If no usable previous mapping exists, it yields `'-'`. Repeated marks therefore expose the literal rule, e.g. `プラトーーーン -> Puratoo--n` through normal sentence conversion.
- **Sokuon `っ`.** Before `ち` in Hepburn mode, it yields `'t'`, producing forms such as `抹茶 -> matcha` and `やっちゃった！ -> Yacchatta!`. Before a vowel kana or another `っ`, it yields `'-'`, as in `ずっーと -> Zu--to`. Before other mapped kana, it doubles by returning the first character of the next kana’s mapping. At the end of a kana sequence, it returns the literal `'っ'`; token-level processing can then combine or remove it across tokenizer boundaries, as in `乗った -> notta`.
- **Syllabic `ん`.** Before `あいうえおやゆよ`, it yields `"n'"`; otherwise it yields `'n'`. Public outputs include `繊維 -> sen'i` and `専用 -> sen'you`.
- **Iteration marks.** Kana iteration marks are handled softly: missing or impossible context yields `''` rather than a custom exception. Voiced kana repetition uses `add_dakuten` when possible. Unvoiced kana iteration at the low-level method returns the previous kana character when available, so direct `map_kana()` behavior can differ from full `romaji()` behavior when the tokenizer splits the mark as punctuation. Normal sentence conversion examples include `くゞる -> Kuguru`, `くヽる -> Ku ru`, `今度クヾペへ行こう -> Kondo kugupe e ikou`, and kanji repetition that cannot be inferred at this layer such as `彁々 -> ?`.
- **Fallback lookup.** Any other character is resolved through `self.table[current]`; there is no special catch-all in `map_kana()` for unmapped characters.

### Component: Runtime mapping customization

```python
def update_mapping(self, key, val): ...
```

`Cutlet.update_mapping(key, val)` replaces one entry in the instance’s active kana table and returns `None`. The change affects later calls that use `romaji_word()`, `map_kana()`, and `get_single_mapping()` on that same instance, without mutating the module-level base tables or other `Cutlet` instances. For example, a default Hepburn instance renders `お茶漬け` as `Ochazuke`; after `cut.update_mapping("づ", "du")`, the same instance renders it as `Ochaduke`.

These kana-level rules feed into `romaji_word()` for known dictionary readings and unknown kana tokens. They do not by themselves decide final inter-token spaces, title capitalization, foreign-lemma substitution, or punctuation spacing; those are finalized by the word and token formatting layers above this component.

## Dictionary-aware word transliteration

This ability is the dictionary-backed word layer in `cutlet`: tokenizer nodes are converted to romaji using UniDic readings and lemmas, while ASCII/digit tokens are preserved, unknown-token fallback is controlled by configuration, and token output records whether a rendered word came from a usable foreign spelling.

### Component: Public entry points and tokenizer input

**Import Path**: `from cutlet import Cutlet`
**Additional supported form**: `import cutlet; cutlet.Cutlet(...)`

#### Class: `Cutlet`

**Signature:**
```python
class Cutlet:
    def __init__(
        self,
        system='hepburn',
        use_foreign_spelling=True,
        ensure_ascii=True,
        mecab_args="",
    ): ...
```

Dictionary-aware transliteration is exposed primarily through methods on `Cutlet`. The constructor creates the tokenizer and stores options used by `romaji_word()` and `romaji_tokens()`:

- `use_foreign_spelling=True`: when a tokenizer node has a usable ASCII spelling in its UniDic lemma, that spelling is used instead of kana-derived romanization.
- `ensure_ascii=True`: applies only to unknown, non-kana tokens; such tokens become one `?` per original character. With `False`, those unknown surfaces pass through unchanged.
- `mecab_args=""`: forwarded to the fugashi tagger used by the instance.

Compatible node objects used with `romaji_word()` / `romaji_tokens()` need the attributes supplied by fugashi nodes: `surface`, `is_unk`, `char_type`, and, for token formatting, `white_space`; their `feature` object must provide `pos1`, `pos2`, `pron`, `kana`, and `lemma` attributes.

**Import Path**: `from cutlet import normalize_text`

#### Function: `normalize_text`

**Signature:**
```python
def normalize_text(text): ...
```

Direct callers of `Cutlet.romaji_tokens()` should tokenize normalized text, typically as `cut.tagger(normalize_text(text))`. `Cutlet.romaji()` performs this normalization internally before tokenization.

### Component: Word-level transliteration with `Cutlet.romaji_word`

#### Method: `Cutlet.romaji_word`

**Signature:**
```python
def romaji_word(self, word): ...
```

Converts one tokenizer node to a romaji string. This method does not apply sentence-initial capitalization, title capitalization, spacing, or proper-noun title-casing; those are layered on later by `romaji_tokens()` / `romaji()`.

**Returns:** `str`

**Behavior, in precedence order:**
1. If `word.surface` is present in `self.exceptions`, return that whole-token exception value.
2. If `word.surface.isdigit()` is true, return the surface unchanged.
3. If `word.surface.isascii()` is true, return the surface unchanged. This includes ASCII words and ASCII punctuation before any dictionary punctuation handling.
4. If `word.is_unk` is true:
   - when `word.char_type` is hiragana or katakana, convert the surface to hiragana and map it through the active kana table;
   - otherwise return `'?' * len(word.surface)` when `self.ensure_ascii` is true, or `word.surface` when it is false.
5. For non-unknown tokens whose `word.feature.pos1 == '補助記号'`, return the active mapping-table value for the surface, or `''` if the punctuation is not recognized.
6. Apply system-specific particle spellings from `word.feature.pron` and `word.feature.pos1 == '助詞'`, such as `wa`, `e`, and `o` according to the selected romanization system.
7. If `self.use_foreign_spelling` is true and the node matches the foreign-lemma rule below, return the part of `word.feature.lemma` after the first hyphen.
8. If `word.feature.kana` is present, convert that katakana reading to hiragana and map it through the active kana table.
9. Otherwise, return `word.surface`.

Observable examples include single-word outputs such as `カツカレー -> cutlet` for the first tokenizer node when a foreign spelling is available, `カレー -> curry`, `ポール -> Paul`, `ジル -> jiru` when the lemma suffix is non-ASCII, and `1 -> 1`. With `use_foreign_spelling` disabled, sentence output such as `カツカレーは美味しい` uses kana-derived forms like `Katsu karee wa oishii` instead of `Cutlet curry wa oishii`.

### Component: Foreign-lemma recognition

A node is treated as having a usable foreign spelling only under this rule:

- `word.surface` must not contain `-`.
- `word.feature.lemma` must be present and must contain `-`.
- Only the suffix after the first hyphen in the lemma is considered.
- That suffix must be ASCII.

The internal helper `has_foreign_lemma` implements this as a truthy/falsey check. Non-matching cases should be treated as falsey; in particular, a hyphenated lemma whose suffix is non-ASCII (for example a suffix like `外国`) is not a usable foreign spelling and may yield a falsey value rather than the literal boolean `False`.

This rule controls both spelling substitution in `romaji_word()` and token metadata in `romaji_tokens()`.

### Component: Token metadata from `Cutlet.romaji_tokens`

#### Method: `Cutlet.romaji_tokens`

**Signature:**
```python
def romaji_tokens(self, words, capitalize=True, title=False): ...
```

Builds one output token object for each input tokenizer node. The returned objects expose at least these public fields:

- `surface: str` — the rendered romaji, punctuation, or fallback text for that node.
- `space: bool` — whether rendering should append a single trailing space after this token.
- `foreign` — falsey unless both `self.use_foreign_spelling` is enabled and the input node matches the foreign-lemma rule. When true, the token represents output based on a foreign lemma.

`str(token)` returns `token.surface` plus one trailing space when `token.space` is true, otherwise just `token.surface`.

Dictionary-aware token behavior:
- `romaji_tokens()` calls `self.romaji_word(word)` first for each node.
- Proper-noun capitalization is formatting layered on top of the word result: when `word.feature.pos2 == '固有名詞'`, the romaji token surface is title-cased after `romaji_word()` returns. This also applies when the base spelling came from a foreign lemma.
- The number of returned token objects equals the number of input nodes.
- For `カツカレーは美味しい` with foreign spelling enabled, the tokens corresponding to `カツ` and `カレー` are marked foreign, while the following particles/words are not.

Spacing, title-mode capitalization, and final sentence rendering are handled by the token-formatting layer; this section’s contract is the word conversion and dictionary-derived metadata that those later steps consume.

## Spacing and token formatting

This layer converts tokenizer nodes into structured romaji tokens with explicit spacing, capitalization, punctuation handling, and token-level foreign-word metadata before rendering a final string.

### Component: Public token-formatting workflow

**Import Path**: `from cutlet import Cutlet`

#### Methods: `Cutlet.romaji_tokens` and `Cutlet.romaji`

**Signatures:**
```python
def romaji_tokens(self, words, capitalize=True, title=False): ...
def romaji(self, text, capitalize=True, title=False): ...
```

**`romaji_tokens` parameters and return:**
- `words`: a normalized, sequence-like collection of fugashi/MeCab nodes. It must support `len(words)` and index access (`words[i]`); a one-pass generator is not equivalent.
- `capitalize` (`bool`, default `True`): after per-token formatting, uppercase only the first character of the first output token if that token exists and has a non-empty `surface`.
- `title` (`bool`, default `False`): apply title-style capitalization to eligible token surfaces.
- Returns `list[Token]`, preserving a 1:1 relationship with input nodes: `len(result) == len(words)`.

Direct callers should tokenize normalized text. The package-level normalization helper is available as:

**Import Path**: `from cutlet import normalize_text`

```python
def normalize_text(text): ...
```

`Cutlet.romaji(text, capitalize=True, title=False)` handles raw text itself: it returns `""` for falsey input, otherwise normalizes with `normalize_text`, tokenizes with the instance tagger, calls `romaji_tokens`, renders each token with `str(token)`, joins the results, and strips leading/trailing whitespace.

### Component: Returned token schema

#### Returned type: `Token`

`romaji_tokens` returns `Token` objects with this public schema:

```python
@dataclass
class Token:
    surface: str
    space: bool
    foreign: bool = False

    def __str__(self): ...
```

- `surface`: the rendered romaji, punctuation, ASCII text, or fallback text for the input node.
- `space`: whether one ASCII space follows this token when rendered.
- `foreign`: true when foreign-spelling mode is enabled and the node’s lemma qualifies as a foreign spelling: the surface itself must not contain `-`, the lemma must contain `-`, and the substring after the first hyphen must be ASCII.
- `str(token)` returns `token.surface + " "` when `token.space` is true, otherwise just `token.surface`.

Returned token surfaces should not contain leftover literal `っ`; cross-token sokuon handling is resolved before tokens are returned.

### Component: Capitalization and title formatting

Capitalization is applied in a fixed observable order:

1. Each node is romanized at word level.
2. Proper nouns (`word.feature.pos2 == '固有名詞'`) are title-cased regardless of the `title` argument.
3. If `title=True`, eligible tokens are title-cased unless their `word.feature.pos1` is one of `助詞`, `助動詞`, or `接尾辞`, and unless the preceding node is a prefix (`接頭辞`). This produces title-style results such as `Wagahai wa Neko de Aru`, `Ohanashi ga Arimasu`, and `Paris wa Moete Iru ka`.
4. Finally, if `capitalize=True`, only the first character of the first returned token’s `surface` is uppercased when possible. This final step does not title-case the sentence.

### Component: Spacing rules and rendering contracts

`Token.space` is the source of truth for final spacing. Rendering by `''.join(str(tok) for tok in tokens).strip()` must match `Cutlet.romaji(...)` for the same normalized token stream.

Important spacing contracts:

- Default behavior is to place a space after a token unless a suppression rule applies.
- No space is added before following punctuation or suffix-like nodes (`補助記号`, `接尾辞`), including Japanese/ASCII punctuation. Examples include `Hon wo yomimashita.` and `Kouso to wa, seitai de ...`.
- Prefix nodes (`接頭辞`) attach to the following token, yielding forms such as `Ohanashi` rather than `O hanashi`.
- Opening quote/bracket tokens are asymmetric: opening Japanese quotes `「` and `『`, and rendered opening ASCII brackets `(` and `[`, attach to the following text but are separated from a preceding token. Observable examples include `Kakko wa "kou" de nakucha`, `Kokuritsu kokugo kenkyuusho (NINJAL) wa, ...`, and `2 [denshi ban tokutentsuke]`.
- The slash `/` does not force added spaces around itself. A sequence can render as `Nippon gogaku/gengogaku/Nippon go ...`.
- A standalone apostrophe token used inside adjacent alphabetic text attaches to both sides, preserving outputs such as `McDonald's` and `Text McDonald's text`.
- Quote/apostrophe tokenization is intentionally literal for some ASCII punctuation cases; preserve outputs such as `It's ' delicious .'` and `" Hello ," he said.`.
- Adjacent digit tokens are joined without a space.
- If the current token is a verb, auxiliary, or adjective (`動詞`, `助動詞`, `形容詞`) and the next token is an auxiliary (`助動詞`), suppress the space, except when the next surface is exactly `です`; `Akai desu` and `Oishii desu` remain separated.
- If the next token is a conjunctive particle (`word.feature.pos2 == '接続助詞'`), suppress the space, as in connected verb/adjective forms.
- When a token is marked foreign and its rendered surface ends with `-`, suppress the following space so foreign-prefix compounds render as `Bio-hazard` and `Intra-word`.

`Cutlet.romaji` adds no independent spacing logic beyond joining `Token.__str__()` results and stripping the joined string; all punctuation, title, foreign-prefix, and contraction behavior must be represented in the returned tokens.

## Customization of transliteration rules

`cutlet` lets callers tune romanization at runtime through two instance-level override mechanisms: exact whole-token exceptions and edits to the active kana mapping table. These customizations live on a `Cutlet` object, so they affect later conversions made by that object without changing global defaults or other instances.

### Component: Public customization surface on `Cutlet`

**Import Path**: `from cutlet import Cutlet`
**Also supported**: `import cutlet; cutlet.Cutlet(...)`

#### Class: `cutlet.cutlet.Cutlet`

**Relevant constructor signature:**
```python
class Cutlet:
    def __init__(
        self,
        system='hepburn',
        use_foreign_spelling=True,
        ensure_ascii=True,
        mecab_args="",
    ): ...
```

A `Cutlet` instance initializes and owns the mutable state used for customization:

- `self.exceptions`: a dictionary mapping tokenizer surface strings to replacement romaji strings. It is populated during construction from packaged default exception data.
- `self.table`: a dictionary copy of the selected romanization system’s kana mapping table. Because this is copied per instance, mapping edits are instance-local.

The supported public methods for changing these dictionaries are `add_exception(key, val)` and `update_mapping(key, val)`. Direct attribute mutation is possible because the attributes are ordinary dictionaries, but compatible behavior must preserve these public methods and their in-place mutation semantics.

### Component: Whole-token exception overrides

#### Method: `Cutlet.add_exception`

**Signature:**
```python
def add_exception(self, key, val): ...
```

**Parameters:**
- `key` (`str`): the exact tokenizer surface form to override.
- `val` (`str`): the romaji string to return for that token.

**Returns:**
- `None`.

**Behavior:**
- Mutates `self.exceptions` in place by assigning the provided value for `key`.
- If `key` already exists, the new value overwrites the previous one.
- The override is for a single tokenizer token only. It is not substring replacement and does not span multiple tokens; phrase-level replacement must be handled outside this API.
- Whole-token exceptions have highest precedence during word transliteration: if a token’s `surface` is present in `self.exceptions`, that stored value is returned before normal numeric, ASCII, unknown-token, dictionary, or kana-reading behavior is considered.

Example use cases include overriding project-specific spellings, alternate proper-noun spellings, or forms similar to the bundled exceptions for names such as `東京`, `大阪`, and `京都`.

### Component: Kana mapping overrides

#### Method: `Cutlet.update_mapping`

**Signature:**
```python
def update_mapping(self, key, val): ...
```

**Parameters:**
- `key` (`str`): a kana mapping key used by the active table. This may be a single kana or a multi-kana entry such as a digraph when that key is consulted by kana conversion.
- `val` (`str`): the replacement romaji fragment.

**Returns:**
- `None`.

**Behavior:**
- Mutates `self.table` in place by assigning `self.table[key] = val`.
- Existing entries are overwritten.
- Previously absent keys are inserted; the method performs no validation that `key` was present in the original table.
- The change affects later transliteration paths that consult the instance table, including direct kana lookups and table-defined multi-kana entries.
- Because `self.table` is an instance copy, this does not modify the module-level system mappings and does not affect other `Cutlet` objects.

Observable behavior example:
```python
cut = Cutlet()
cut.romaji("お茶漬け")          # "Ochazuke"
cut.update_mapping("づ", "du") # returns None
cut.romaji("お茶漬け")          # "Ochaduke"
```

The method can be used to mix selected spellings from different romanization systems, for example distinguishing `ぢ` and `じ` under a Hepburn-style converter by setting a custom `ぢ` mapping.

### Component: Default exception data

During `Cutlet.__init__`, the instance’s `self.exceptions` dictionary is populated from a UTF-8 TSV resource shipped with the `cutlet` package. A faithful package must include this exception data as package data so built-in spellings are available at runtime.

The supporting loader, `load_exceptions`, reads that resource into a dictionary. Its expected bundled-file format is one non-empty data record per line as `key<TAB>value`; non-empty comment lines beginning with `#` are ignored. Do not rely on it as a general-purpose tolerant TSV parser: malformed lines or truly empty lines are outside the packaged-data contract.

### Component: Where customizations take effect

Whole-token exceptions are consulted before normal per-word transliteration, so they affect `romaji_word()` directly and also higher-level APIs that depend on it, including `romaji()` and slug generation through `slug()`.

Kana mapping edits affect later kana-based conversion for dictionary readings and unknown kana tokens. The low-level kana conversion methods use `self.table`, so `update_mapping()` changes sentence output wherever the edited key participates in conversion. Base mapping-table contents and system selection are defined by the romanization-system and kana-mapping layers; this customization layer only requires that each `Cutlet` instance starts from the selected system’s independent table copy.

## Normalization and fallback handling

This ability prepares text for stable Japanese romanization and defines the public fallback behavior for tokenizer nodes that cannot be converted through dictionary readings or kana mapping.

### Component: Public normalization helper

#### Function: `cutlet.cutlet.normalize_text`

**Import Path**: `from cutlet import normalize_text` (primary public/package-root import). The same function is the qualified `cutlet.cutlet.normalize_text` implementation-level symbol, but package-root import must be supported.

**Signature:**
```python
def normalize_text(text: str) -> str: ...
```

**Parameters:**
- `text`: a string to normalize before tokenization.

**Returns:**
- `str`: normalized text suitable for `Cutlet` tokenization.

**Raises:**
- No custom exception is defined. Non-string inputs are not special-cased; for example, `None` is passed to Unicode normalization and raises `TypeError` rather than returning an empty string.

**Notes (Logic & Behavior):**
- Observable normalization combines:
  - Unicode NFKC normalization, including composition of compatible combining-mark forms such as decomposed dakuten sequences.
  - Conversion of full-width ASCII-compatible characters to half-width forms while preserving kana as kana.
  - Conversion of half-width katakana to full-width katakana while leaving ASCII letters and digits in half-width form.
- Representative effects include:
  - `normalize_text("ｃｕｔｌｅｔ２３") == "cutlet23"`
  - `normalize_text("ﾎﾟｰﾙ") == "ポール"`
  - `normalize_text("青い春よさらば！") == "青い春よさらば!"`
- `Cutlet.romaji()` applies this normalization before tokenization. Direct token workflows that call a tagger and then `romaji_tokens()` should tokenize the normalized string, not the raw input.
- The empty-input shortcut belongs to `Cutlet.romaji()`: `Cutlet().romaji(None)` and `Cutlet().romaji("")` return `""` before normalization is attempted. `normalize_text()` itself is not the null-safe wrapper.

### Component: Unknown-token fallback in `Cutlet` romanization

Fallback is decided after tokenization, using tokenizer node metadata such as whether the node is unknown and what character type the tokenizer assigned. It is not a raw character-by-character pre-scan of the original input.

**Relevant public option:**
```python
class Cutlet:
    def __init__(self, system='hepburn', use_foreign_spelling=True, ensure_ascii=True, mecab_args=""): ...
```

**Fallback contract:**
- ASCII token surfaces are preserved unchanged before unknown-token fallback is considered.
- Unknown nodes whose tokenizer character type is hiragana or katakana are still romanized through normal kana mapping; they are not replaced with question marks merely because the dictionary did not know them.
- Unknown nodes that are not kana use `ensure_ascii`:
  - `ensure_ascii=True` (default): return one `?` for each code point in that unknown node’s `surface` (`'?' * len(surface)`).
  - `ensure_ascii=False`: pass the node surface through unchanged at the word-conversion step.
- Sentence rendering then applies the normal `romaji_tokens()` formatting rules, including default capitalization of the first token when `capitalize=True`. Therefore pass-through text remains present in final output, though a cased first character may be capitalized by the usual sentence-capitalization option.

**User-visible examples:**
- With the default `ensure_ascii=True`, `Cutlet().romaji("панда") == "?????"` and `Cutlet().romaji("팬더") == "??"`.
- A single unknown non-kana character inside otherwise romanizable text is replaced according to its token surface length, e.g. `Cutlet().romaji("「彁」は幽霊文字のひとつ") == '"?" wa yuurei moji no hitotsu'`.
- With `ensure_ascii=False`, unknown non-kana surfaces survive in rendered output; for exact pass-through casing, callers can also disable sentence capitalization, e.g. `Cutlet(ensure_ascii=False).romaji("панда", capitalize=False) == "панда"`.
- Width-normalized kana fallback is consistent with the normalization step: half-width katakana is normalized to full-width katakana before tokenization and can then be romanized normally rather than treated as unconvertible text.

## Slug generation

Slug generation is a thin URL-friendly post-processing layer over the normal `Cutlet` romanization workflow: it romanizes the input with the converter’s current settings, lowercases the result, and turns non-alphanumeric spans into hyphen separators.

### Component: Public `Cutlet` slug API

**Import Path:**
- `from cutlet import Cutlet`
- `import cutlet; cutlet.Cutlet(...)`

`cutlet.__init__` exposes `Cutlet` at the package root, so both import styles are part of the public API for creating a converter before calling `slug()`.

#### Class: `cutlet.Cutlet`

**Constructor signature:**
```python
class Cutlet:
    def __init__(
        self,
        system='hepburn',
        use_foreign_spelling=True,
        ensure_ascii=True,
        mecab_args="",
    ): ...
```

For slug generation, the constructor does not add any slug-specific options. The selected romanization system, dictionary/foreign-spelling behavior, ASCII fallback mode, custom exceptions, and kana mapping table all matter only because `slug()` delegates to `romaji()` first.

#### Method: `Cutlet.slug`

**Signature:**
```python
def slug(self, text): ...
```

**Parameters:**
- `text`: Passed directly to `self.romaji(text)`. `slug()` does not perform independent validation or normalization before romanization.

**Returns:**
- `str`: A URL-style identifier containing only lowercase ASCII letters, digits, and hyphens. The result may be `""` if romanization produces no alphanumeric content after cleanup.

**Behavior contract:**
1. Compute the current romaji output with `self.romaji(text)`.
2. Convert that romaji string to lowercase.
3. Replace each run matching `[^a-z0-9]+` with a single `-`.
4. Strip leading and trailing hyphens.

Uppercase letters never survive because lowercasing happens before separator cleanup. Spaces, punctuation, quotes, brackets, slashes, question marks, unknown-character placeholders such as `?`, and any other non-`[a-z0-9]` output are treated as separators; consecutive separators collapse to one hyphen and edge separators are removed.

**Inherited `romaji()` behavior:**
- Because `Cutlet.romaji(None)` and `Cutlet.romaji("")` return `""`, `Cutlet().slug(None)` and `Cutlet().slug("")` also return `""`.
- `slug()` does not catch or wrap exceptions from `romaji()`; any error from the underlying romanization path propagates normally.
- Unknown non-ASCII content affects slugs only through the string returned by `romaji()`. With the default `ensure_ascii=True`, unromanizable characters commonly become `?`, and those placeholders are then removed as separators during slug cleanup.

**Configuration interactions:**
`slug()` uses the instance’s current state at call time, not only constructor defaults. Later changes to `use_foreign_spelling`, entries added with `add_exception()`, and kana overrides made with `update_mapping()` affect slug content exactly as they affect `romaji()` output. Likewise, constructing `Cutlet('kunrei')`, `Cutlet('nihon')`, or `Cutlet('nippon')` changes the romanized text before the slug pass.

**Examples:**
- `Cutlet().slug("カツカレーは美味しい") == "cutlet-curry-wa-oishii"`
- `Cutlet().slug("東京タワーの高さは？") == "tokyo-tower-no-takasa-wa"`
- `Cutlet().slug("ゲームマーケットとは") == "game-market-to-wa"`
- `Cutlet().slug("彁は幽霊文字") == "wa-yuurei-moji"`
- `Cutlet().slug("パンダはロシア語でпанда") == "panda-wa-rossiya-go-de"`

### Component: Relationship to romanization output

`Cutlet.slug` is not a separate tokenizer or transliterator. It should be implemented as post-processing over the same rendered sentence string produced by `Cutlet.romaji(text)`, so all normalization, tokenizer readings, built-in and custom exceptions, foreign lemma spellings, system-specific particle rules, and unknown-token fallback behavior are inherited from the main conversion engine before the lowercase-and-hyphen cleanup is applied.

## Command-line transliteration

`cutlet` provides a line-oriented command for quick transliteration from standard input. The command selects a romanization system once at startup, delegates all Japanese-to-romaji conversion to the package `Cutlet` API, and prints one output line for each input line.

### Component: Public executable command

**Required packaging entry point:**
```text
cutlet = cutlet.cli:main
```

Installing the package must expose a console-script command named `cutlet` whose target callable is `cutlet.cli.main`. This is a public packaging contract, not only an example: implementing the module without registering this entry point leaves the documented command unavailable.

### Component: Console entry point

**Import Path:** `from cutlet.cli import main`

#### Function: `cutlet.cli.main`

**Signature:**
```python
def main() -> None: ...
```

**Inputs and configuration:**
- Reads process arguments from `sys.argv`.
- Uses `sys.argv[1]` as the romanization system when at least one positional argument is present.
- Defaults to the system string `"hepburn"` when no positional argument is present.
- Additional command-line arguments are not used as input filenames by this command; input text is read from standard input.

**Execution behavior:**
1. Select the system string as described above.
2. Construct exactly one converter with `Cutlet(system)` before reading input.
3. Read standard input line by line until EOF.
4. For each line, strip leading and trailing whitespace with `line.strip()`, pass the result to `katsu.romaji(...)`, and print the returned string with normal `print` newline behavior.

**Returns:**
- Returns `None` after normal EOF. The function’s observable result is written to standard output.

**Error and process behavior:**
- `main()` does not perform its own validation of the system name and does not catch constructor failures. Invalid system names therefore abort startup with the same behavior as `Cutlet(system)`, before the input loop begins.
- A `KeyboardInterrupt` raised while processing input is caught and converted to `sys.exit(0)`.
- On non-Windows platforms, importing `cutlet.cli` installs default `SIGPIPE` handling (`SIG_DFL`) for `SIGPIPE`, so broken output pipes terminate cleanly instead of producing an extra Python traceback.

**Line handling notes:**
- Because each input line is stripped before conversion, surrounding whitespace is not preserved.
- Blank or whitespace-only input lines become `""`; they are still processed and printed, producing a blank output line rather than being skipped.
- Output cardinality is one printed line per input line.

### Component: Dependency on the library API

The CLI module imports the converter through the package root using:
```python
from cutlet import Cutlet
```

Therefore the package root must re-export `Cutlet` compatibly for the CLI to run. The command inherits all transliteration behavior from `Cutlet.romaji`, including the default Hepburn output, alternate systems accepted by `Cutlet(system)` (`"hepburn"`, `"kunrei"`, `"nihon"`, and alias `"nippon"`), normalization, fallback handling, and sentence formatting. The CLI adds no transliteration rules of its own beyond choosing the system, stripping each input line, and printing the result.

### Component: Typical usage

```bash
cutlet
cutlet kunrei
cutlet nihon
cutlet nippon
```

When run without arguments, `cutlet` uses Hepburn romanization. With a system argument, the argument is forwarded directly to `Cutlet(system)` and the resulting converter is reused for the whole input stream.

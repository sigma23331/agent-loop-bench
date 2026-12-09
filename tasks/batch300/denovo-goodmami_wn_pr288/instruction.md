Implement the Python repository from scratch in `/workspace/wn` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`wn` is a Python library for working with WordNet-style lexical resources. It is built for querying installed wordnets, navigating their lexical and semantic structure, and moving across languages through interlingual indices. The main interface is a typed Python API centered on the `Wordnet` object and related entity classes such as lexicons, words, senses, synsets, and ILIs.

Beyond lookup, the repository also acts as a local resource manager for WN-LMF data. It can discover downloadable projects from its bundled index, download and cache packages, add them to a SQLite-backed store, export installed lexicons, and validate lexical resources. A command-line interface (`python -m wn`) exposes these data-management workflows, and an optional Starlette application serves installed lexicons and lexical objects as a JSON web API.

Major workflows in `wn` include:
- **Wordnet exploration:** query words, senses, synsets, lexicons, and ILIs; inspect definitions, examples, relations, and metadata.
- **Cross-lexicon and multilingual traversal:** translate between lexicons and languages through shared ILIs and relation expansion.
- **Semantic analysis:** compute taxonomy paths, depths, common hypernyms, similarity measures, and information-content-based metrics.
- **Resource ingestion and exchange:** read and write WN-LMF resources, including lexicon extensions and metadata-rich lexical entries.
- **Local data operations:** download known projects or direct resources, manage the local database, list installed lexicons, and validate lexicon files.

In practice, most users interact with `wn` either as a Python toolkit for lexical-semantic analysis or as a CLI for installing and maintaining wordnet datasets.

## Wordnet query interface

This ability is the main Python lookup surface: callers either create a reusable `wn.Wordnet` scope or use package-root convenience functions to query installed lexicons, words, senses, synsets, and ILIs.

### Component: Public entry points and scoped query object

#### Class: `wn._core.Wordnet`

**Import Path**: primary public form `import wn; wn.Wordnet(...)`; tests and advanced callers may also access `import wn; wn._core.Wordnet`.

**Signature:**
```python
class Wordnet:
    def __init__(
        self,
        lexicon: Optional[str] = None,
        *,
        lang: Optional[str] = None,
        expand: Optional[str] = None,
        normalizer: Optional[NormalizeFunction] = normalize_form,
        lemmatizer: Optional[LemmatizeFunction] = None,
        search_all_forms: bool = True,
    ) -> None: ...
```

`wn._core.Wordnet` selects primary lexicons once and applies that selection to later queries. `lexicon` is a space-separated lexicon-specifier string using forms such as `*`, `id`, `id:*`, `id:version`, and `*:version`; `lang` is an exact match against the stored BCP-47 language string. If a non-default `lexicon`/`lang` selection matches no lexicons, construction raises `wn.Error` with message `no lexicon found with lang={lang!r} and lexicon={lexicon!r}`.

When neither `lexicon` nor `lang` is supplied, the object is in default mode: primary queries search all installed lexicons, `lexicons()` returns the explicitly selected primary lexicons (there are none), and omitted `expand` resolves as if `expand='*'`. Default-mode secondary/relation behavior is scoped by the source entity’s lexicon family, but direct query result sets are not narrowed by a primary lexicon list.

**Constructor warnings and expansion:**
- If `lang` selects more than one lexicon, construction succeeds and emits `wn.WnWarning` with message beginning `multiple lexicons match lang=` and ending `use the lexicon parameter instead to avoid this warning`.
- `expand` controls lexicons used later for relation traversal and does not add those lexicons to direct query results.
- `expand=''` disables expansion.
- If `expand is None` for a scoped wordnet, expand lexicons are auto-resolved from installed dependencies declared by the selected lexicons. Missing dependencies emit `wn.WnWarning` with message `lexicon dependencies not available: {space_separated_specs}` and are omitted.
- `lemmatizer` is a mutable public attribute. The normalizer and `search_all_forms` settings are constructor-controlled query options.

#### Methods on `wn._core.Wordnet`

```python
def lexicons(self) -> list[Lexicon]: ...
def expanded_lexicons(self) -> list[Lexicon]: ...
```
`wn._core.Wordnet.lexicons` returns a fresh list of selected primary `wn.Lexicon` objects. `wn._core.Wordnet.expanded_lexicons` returns a fresh list of resolved expand `wn.Lexicon` objects.

```python
def word(self, id: str) -> Word: ...
def sense(self, id: str) -> Sense: ...
def synset(self, id: str) -> Synset: ...
def ili(self, id: str) -> ILI: ...
```
`wn._core.Wordnet.word`, `wn._core.Wordnet.sense`, `wn._core.Wordnet.synset`, and `wn._core.Wordnet.ili` return the first matching entity within the wordnet scope. Missing identifiers raise `wn.Error` with exact messages respectively: `no such lexical entry: {id}`, `no such sense: {id}`, `no such synset: {id}`, and `no such ILI: {id}`. ILI lookup is still filtered through the selected lexicons, even though ILI identifiers are interlingual.

```python
def words(self, form: Optional[str] = None, pos: Optional[str] = None) -> list[Word]: ...
def senses(self, form: Optional[str] = None, pos: Optional[str] = None) -> list[Sense]: ...
def synsets(
    self,
    form: Optional[str] = None,
    pos: Optional[str] = None,
    ili: Optional[Union[str, ILI]] = None,
) -> list[Synset]: ...
```
`wn._core.Wordnet.words`, `wn._core.Wordnet.senses`, and `wn._core.Wordnet.synsets` return lists, not iterators. With `form is None`, they return all matching entities in scope, optionally filtered by `pos` and, for synsets, `ili`. With a `form`, the configured `lemmatizer` is called as `(form, pos)` when present; if there is no lemmatizer or it returns an empty mapping, lookup falls back to `{pos: {form}}`. If the first lookup finds no results and `normalizer` is not `None`, lookup retries with normalized candidate forms. `search_all_forms=True` searches lemmas and stored non-lemma forms; `False` searches lemmas only. Form-based results are deduplicated while preserving first-seen order.

For `wn._core.Wordnet.synsets`, `ili` may be a string ILI id, a `wn.ILI` object, or `None`. Any other non-`None` value raises `TypeError` with message `ili argument must be a string, an ILI, or None, not {type_name!r}` where `type_name` is `type(ili).__name__`.

### Component: Module-level convenience queries

These package-root helpers are implemented by `wn._module_functions` and are re-exported from `wn`. Each wrapper creates a temporary `wn.Wordnet(lang=lang, lexicon=lexicon)` and delegates to the corresponding method, except `lexicons()`, which uses `lexicon or '*'` and converts scope-selection errors to an empty list.

| API | Import Path | Signature and contract |
| --- | --- | --- |
| `wn._module_functions.lexicons` | `import wn; wn.lexicons(...)`; internal access `wn._module_functions.lexicons(...)` | `def lexicons(*, lexicon: Optional[str] = '*', lang: Optional[str] = None) -> list[wn.Lexicon]`. Returns matching lexicons. The default `lexicon='*'` searches all lexicons when `lang` is omitted. Unknown selections and empty/uninitialized databases return `[]`. |
| `wn._module_functions.word` | `import wn; wn.word(...)`; internal access `wn._module_functions.word(...)` | `def word(id: str, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> wn.Word`. Delegates to `Wordnet.word`; bad scope selections and missing ids raise `wn.Error`. |
| `wn._module_functions.words` | `import wn; wn.words(...)`; internal access `wn._module_functions.words(...)` | `def words(form: Optional[str] = None, pos: Optional[str] = None, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> list[wn.Word]`. Delegates to `Wordnet.words`, including form search, normalization, lemmatization, and deduplication behavior. |
| `wn._module_functions.sense` | `import wn; wn.sense(...)`; internal access `wn._module_functions.sense(...)` | `def sense(id: str, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> wn.Sense`. Delegates to `Wordnet.sense`; bad scope selections and missing ids raise `wn.Error`. |
| `wn._module_functions.senses` | `import wn; wn.senses(...)`; internal access `wn._module_functions.senses(...)` | `def senses(form: Optional[str] = None, pos: Optional[str] = None, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> list[wn.Sense]`. Delegates to `Wordnet.senses`, preserving list ordering and deduplication for form-based searches. |
| `wn._module_functions.synset` | `import wn; wn.synset(...)`; internal access `wn._module_functions.synset(...)` | `def synset(id: str, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> wn.Synset`. Delegates to `Wordnet.synset`; bad scope selections and missing ids raise `wn.Error`. |
| `wn._module_functions.synsets` | `import wn; wn.synsets(...)`; internal access `wn._module_functions.synsets(...)` | `def synsets(form: Optional[str] = None, pos: Optional[str] = None, ili: Optional[Union[str, wn.ILI]] = None, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> list[wn.Synset]`. Delegates to `Wordnet.synsets`; invalid `ili` types raise the same `TypeError` as the method. |
| `wn._module_functions.ili` | `import wn; wn.ili(...)`; internal access `wn._module_functions.ili(...)` | `def ili(id: str, *, lexicon: Optional[str] = None, lang: Optional[str] = None) -> wn.ILI`. Delegates to `Wordnet.ili`; bad scope selections and missing ids raise `wn.Error`. |

Use `wn.Wordnet` for repeated queries with the same scope or custom lookup settings. Use `wn.lexicons`, `wn.word`, `wn.words`, `wn.sense`, `wn.senses`, `wn.synset`, `wn.synsets`, and `wn.ili` for one-off default-mode or explicitly scoped lookups.

## Lexical entity inspection

This ability is the object-inspection layer for lexical resources: query results expose stable Python objects for lexicons, words/forms, senses, synsets, ILIs, and data-bearing annotations such as definitions, examples, counts, pronunciations, tags, and relation metadata.

### Component: Public entity exports and shared invariants

**Import Path**: `import wn` (canonical public access as `wn.Lexicon`, `wn.Word`, `wn.Form`, `wn.Sense`, `wn.Synset`, `wn.ILI`; the same classes also exist as `wn._core.Lexicon`, `wn._core.Word`, `wn._core.Form`, `wn._core.Sense`, `wn._core.Synset`, `wn._core.ILI`). `wn.Form` is also available as `from wn._core import Form`.

All `Word`, `Sense`, and `Synset` objects have a public `id: str`; `Word` and `Synset` also have `pos: str`. Equality and hashing for lexical data objects use the object type plus stored identifier and lexicon; `Synset` additionally includes the stored ILI so inferred placeholders compare correctly. Objects that carry provenance implement `wn._core._LexiconElement.lexicon() -> wn.Lexicon`; this includes `wn._core.Form`, returned `Count`, `Definition`, `Example`, and `Relation` objects. Metadata-bearing objects expose `metadata() -> dict` and `confidence() -> float`: an element-level `confidenceScore` wins; otherwise the value falls back directly to the containing lexicon’s confidence; a lexicon without a score returns `1.0`. Parent word/sense/synset scores do not override child data-object scores.

### Component: Lexicons and ILIs

```python
class Lexicon:
    id: str; label: str; language: str; email: str; license: str; version: str
    url: str | None = None; citation: str | None = None; logo: str | None = None
    def specifier(self) -> str: ...
    def requires(self) -> dict[str, Lexicon | None]: ...
    def extends(self) -> Lexicon | None: ...
    def extensions(self, depth: int = 1) -> list[Lexicon]: ...
    def metadata(self) -> dict: ...
    def confidence(self) -> float: ...
```
`wn._core.Lexicon.specifier` returns the canonical `id:version` string. `wn._core.Lexicon.requires` maps required specifiers to installed `Lexicon` objects or `None`. `wn._core.Lexicon.extends` returns the immediate base lexicon or `None`; `wn._core.Lexicon.extensions(depth=1)` returns direct extensions, larger depths include descendants, and negative depth means all descendants.

```python
class ILI:
    id: str | None
    status: str
    def definition(self) -> str | None: ...
    def metadata(self) -> dict: ...
    def confidence(self) -> float: ...
```
`wn._core.ILI.id` is a string for existing ILIs and `None` for proposed ILIs. Existing ILIs use status `'presupposed'` and compare/hash by ILI id; proposed ILIs use status `'proposed'` and compare/hash by their source synset and lexicon identity.

### Component: Words, forms, pronunciations, and tags

```python
class Word:
    id: str
    pos: str
    def lemma(self, *, data: bool = False) -> str | Form: ...
    def forms(self, *, data: bool = False) -> list[str] | list[Form]: ...
    def senses(self) -> list[Sense]: ...
    def synsets(self) -> list[Synset]: ...
    def metadata(self) -> dict: ...
    def confidence(self) -> float: ...
```
`wn._core.Word.lemma` returns the canonical form string by default; with `data=True` it returns a `wn._core.Form`. `forms(data=False)` returns all encoded form strings in stored order; `forms(data=True)` returns corresponding `Form` objects. `senses()` preserves lexical-entry sense order, and `synsets()` follows that order.

```python
class Form:
    value: str
    id: str | None
    script: str | None
    def pronunciations(self) -> list[Pronunciation]: ...
    def tags(self) -> list[Tag]: ...
```
`wn._core.Form.tags` returns a new list of `Tag(tag: str, category: str)` objects. `pronunciations()` returns `Pronunciation` objects with fields `value`, `variety`, `notation`, `phonemic`, and `audio`.

### Component: Sense inspection

```python
class Sense:
    id: str
    def word(self) -> Word: ...
    def synset(self) -> Synset: ...
    def examples(self, *, data: bool = False) -> list[str] | list[Example]: ...
    def lexicalized(self) -> bool: ...
    def frames(self) -> list[str]: ...
    def counts(self, *, data: bool = False) -> list[int] | list[Count]: ...
    def metadata(self) -> dict: ...
    def confidence(self) -> float: ...
```
`wn._core.Sense.word` returns the owning word; `wn._core.Sense.synset` returns the target synset. `wn._core.Sense.counts` returns integer corpus counts by default and `Count` objects with `.value`, `.lexicon()`, and `.confidence()` when `data=True`. `examples(data=True)` returns `Example` objects with `.text`, optional `.language`, provenance, metadata, and confidence.

### Component: Synset inspection

```python
class Synset:
    id: str
    pos: str
    @classmethod
    def empty(cls, id: str, ili: str | None = None, _lexicon: str = '') -> Synset: ...
    @property
    def ili(self) -> ILI | None: ...
    def definition(self, *, data: bool = False) -> str | Definition | None: ...
    def definitions(self, *, data: bool = False) -> list[str] | list[Definition]: ...
    def examples(self, *, data: bool = False) -> list[str] | list[Example]: ...
    def senses(self) -> list[Sense]: ...
    def words(self) -> list[Word]: ...
    def lemmas(self, *, data: bool = False) -> list[str] | list[Form]: ...
    def lexicalized(self) -> bool: ...
    def lexfile(self) -> str | None: ...
    def hypernym_paths(self, simulate_root: bool = False) -> list[list[Synset]]: ...
    def metadata(self) -> dict: ...
    def confidence(self) -> float: ...
```
`wn._core.Synset.ili` returns an `ILI` or `None`. `wn._core.Synset.senses` preserves synset member order; `wn._core.Synset.words` maps those senses to words, and `lemmas()` follows the same order. `definition()` returns the first definition or `None`; `definitions()` returns all definitions. With `data=True`, definitions expose `.text`, `.language`, `.source_sense_id`, `.lexicon()`, and `.confidence()`. Examples use the same `Example` schema as senses. `wn._core.Synset.hypernym_paths` delegates to taxonomy path behavior and excludes the starting synset from returned paths. `wn._core.Synset.empty` creates a synset-like placeholder with `pos == ''`, used for inferred/root nodes; equality and hashing must distinguish placeholders by id, lexicon, and ILI.

Relation traversal is documented separately, but relation keys returned by `relation_map()` are metadata-bearing lexicon elements and therefore support `.lexicon()`, `.metadata()`, and `.confidence()` under the same rules.

## Relation and translation traversal

This ability covers outward navigation from `Word`, `Sense`, and `Synset` objects: lexical and semantic relation lookup, edge-preserving relation maps, transitive path traversal, cross-lexicon expansion through ILIs, and translation into a target lexicon or language.

### Component: Public relation object and shared traversal

**Import Path:** `import wn` then access `wn.Relation`, `wn.Sense`, `wn.Synset`, and `wn.Word`.

#### Class: `wn.Relation`

`wn.Relation` models one stored relation edge between two senses or two synsets. It is the key type returned by `Sense.relation_map()` and `Synset.relation_map()` when callers need relation metadata as well as the resolved target object.

```python
class Relation:
    def __init__(
        self,
        name: str,
        source_id: str,
        target_id: str,
        lexicon: str,
        *,
        metadata: Optional[Metadata] = None,
    ) -> None: ...
```

Public fields and methods:
- `name`, `source_id`, and `target_id` are the relation type and stored endpoint identifiers.
- `lexicon() -> wn.Lexicon` returns the lexicon containing the relation record. For expanded synset relations, this may be an expansion lexicon rather than the lexicon of the returned local target synset.
- `metadata() -> Metadata` returns the relation metadata dictionary, or `{}` when none is stored.
- `confidence() -> float` returns `metadata()["confidenceScore"]` when present; otherwise it falls back to the containing lexicon’s confidence value.
- `subtype -> Optional[str]` returns the normalized metadata value corresponding to `dc:type`, exposed as `metadata()["type"]` when present; otherwise `None`.
- Equality and hashing include `name`, `source_id`, `target_id`, the containing lexicon specifier, and `subtype`. Distinct relation edges that share the same resolved target can therefore remain distinct in relation maps when their relation name or subtype differs.
- `repr(relation)` has the public form `Relation(<name>, <source_id>, <target_id>)` with Python string reprs for each value.

#### Shared methods on `wn.Sense` and `wn.Synset`

```python
def closure(self, *args: str) -> Iterator[Self]: ...
def relation_paths(self, *args: str, end: Optional[Self] = None) -> Iterator[list[Self]]: ...
```

- `closure(*args)` repeatedly follows `get_related(*args)`. It uses first-seen order from `get_related()`, yields each reachable object once by `id`, and does not yield the starting object unless it is reached later through another object with an unvisited id.
- `relation_paths(*args, end=None)` yields acyclic paths over `get_related(*args)`. Each returned path excludes the starting object and begins with an immediate related target. Self-loop targets are excluded from the initial expansion.
- With `end` supplied, only paths whose final object equals `end` are yielded. Without `end`, only terminal paths are yielded, where a terminal path is one that cannot be extended without revisiting an object already in that path.

### Component: Sense-level relation traversal and translation

#### Class: `wn.Sense`

```python
def relations(self, *args: str) -> dict[str, list[wn.Sense]]: ...
def relation_map(self) -> dict[wn.Relation, wn.Sense]: ...
def get_related(self, *args: str) -> list[wn.Sense]: ...
def get_related_synsets(self, *args: str) -> list[wn.Synset]: ...
def translate(self, lexicon: Optional[str] = None, *, lang: Optional[str] = None) -> list[wn.Sense]: ...
```

Behavior:
- `relations(*args)` follows outgoing sense-to-sense relations. Positional `args` are relation-name filters; with no filters, all outgoing sense-to-sense relations are considered. The returned dict contains only relation names that actually have targets; requested-but-missing relation names are not included with empty lists.
- `relations()` groups by relation name and deduplicates target `Sense` objects within each relation-name bucket while preserving first-seen order.
- `get_related(*args)` returns a flattened first-seen list of unique sense targets from the same sense-to-sense relation set, discarding relation names.
- `relation_map()` returns a plain insertion-ordered `dict` mapping `wn.Relation` keys to resolved `wn.Sense` targets. It preserves distinct relation edges by `Relation` key and does not collapse merely because multiple edges resolve to the same target object.
- `get_related_synsets(*args)` is separate from `relation_map()`: it follows sense-to-synset relations and returns first-seen unique `wn.Synset` targets.
- `translate(lexicon=None, *, lang=None)` is ILI-based through the sense’s synset. It returns all senses belonging to synsets in the target `lexicon`/`lang` scope that share the source synset’s ILI. It does not inherit the source object’s original query scope or expand settings. If the target scope is invalid and translation needs to search it, the normal `wn.Error` from target `Wordnet` selection is propagated.

Local sense relation resolution is constrained by the `Wordnet` scope carried by the source sense. Relations between a base lexicon and an extension are visible only when both sides are in that scope, or in default-mode traversal from the relevant lexicon family; restricting the scope to only one side omits those cross-lexicon relation targets.

### Component: Synset-level relation traversal, expansion, and translation

#### Class: `wn.Synset`

```python
def relations(self, *args: str) -> dict[str, list[wn.Synset]]: ...
def relation_map(self) -> dict[wn.Relation, wn.Synset]: ...
def get_related(self, *args: str) -> list[wn.Synset]: ...
def hypernyms(self) -> list[wn.Synset]: ...
def hyponyms(self) -> list[wn.Synset]: ...
def holonyms(self) -> list[wn.Synset]: ...
def meronyms(self) -> list[wn.Synset]: ...
def translate(self, lexicon: Optional[str] = None, *, lang: Optional[str] = None) -> list[wn.Synset]: ...
```

Behavior:
- `relations(*args)` follows outgoing synset-to-synset relations, grouped by relation name. It applies relation-name filters from `args`, returns only names with actual targets, and deduplicates targets within each bucket while preserving first-seen order.
- `get_related(*args)` returns a flat first-seen list of unique related synsets from the same relation stream.
- `relation_map()` returns insertion-ordered `{wn.Relation: wn.Synset}` entries. Expanded relations keep the expansion-lexicon `Relation.source_id` and `Relation.target_id`; the resolved target value may be a different local synset sharing the target ILI.
- Convenience methods are fixed relation bundles:
  - `hypernyms()` follows `"hypernym"` and `"instance_hypernym"`.
  - `hyponyms()` follows `"hyponym"` and `"instance_hyponym"`.
  - `holonyms()` follows `"holonym"`, `"holo_location"`, `"holo_member"`, `"holo_part"`, `"holo_portion"`, and `"holo_substance"`.
  - `meronyms()` follows `"meronym"`, `"mero_location"`, `"mero_member"`, `"mero_part"`, `"mero_portion"`, and `"mero_substance"`.
- `translate(lexicon=None, *, lang=None)` returns `[]` when the source synset has no ILI. Otherwise it searches only the target `lexicon`/`lang` scope for synsets with the same ILI. Invalid target scope raises `wn.Error` from normal `Wordnet` scope resolution rather than being converted to an empty result.

Expansion behavior:
- Direct/local synset relations are resolved only within the current source object’s lexicon scope. When multiple selected lexicons include a base and its extension, local traversal can cross between them; if the scope is restricted to only the base or only the extension, those cross-scope targets are absent.
- If the source synset has an ILI and its carried `Wordnet` configuration has expand lexicons, traversal also consults relations from those expansion lexicons and maps target ILIs back into the current query lexicons.
- If an expanded target ILI has no matching synset in the current query lexicons, traversal yields an inferred placeholder `wn.Synset` with `id == '*INFERRED*'`, `pos == ''`, the target ILI attached, and the traversed source synset’s lexicon as its lexicon context. The same placeholder can later appear in taxonomy paths built from expanded relations.

### Component: Word-level derivation and translation

#### Class: `wn.Word`

```python
def derived_words(self) -> list[wn.Word]: ...
def translate(self, lexicon: Optional[str] = None, *, lang: Optional[str] = None) -> dict[wn.Sense, list[wn.Word]]: ...
```

Behavior:
- `derived_words()` follows each source sense’s `get_related('derivation')` relations and returns the `word()` of each related sense. The result is a concatenation over senses and derivation edges; duplicate `Word` objects are preserved when multiple source senses or edges resolve to the same word.
- `translate(lexicon=None, *, lang=None)` returns a dict keyed by the source `wn.Sense` objects from `self.senses()`, preserving that sense order. Each value is the list of translated `wn.Word` objects obtained from the translated senses for that source sense, with no deduplication step. Source senses are included even when their translated word list is empty.

### Component: Configuring relation expansion on `wn.Wordnet`

#### Class: `wn.Wordnet`

```python
class Wordnet:
    def __init__(
        self,
        lexicon: Optional[str] = None,
        *,
        lang: Optional[str] = None,
        expand: Optional[str] = None,
        normalizer: Optional[NormalizeFunction] = normalize_form,
        lemmatizer: Optional[LemmatizeFunction] = None,
        search_all_forms: bool = True,
    ) -> None: ...

def expanded_lexicons(self) -> list[wn.Lexicon]: ...
```

Expansion contract:
- `expand` is a space-separated lexicon-specifier string used for relation traversal only. Expanded lexicons do not enlarge direct `words()`, `senses()`, or `synsets()` query results.
- `expand=''` disables expansion completely, including otherwise auto-resolved dependency expansion.
- When `expand` is omitted, Wn may attach installed dependency lexicons required by the selected lexicons. In default mode, relation traversal can use installed lexicons as an expansion source while still resolving local targets relative to the source object’s lexicon family instead of indiscriminately returning targets from every installed lexicon.
- `expanded_lexicons()` returns the resolved expansion lexicons as `wn.Lexicon` objects, in the order used by traversal.

## Taxonomy analysis

This ability provides taxonomy-specific analysis over `wn.Synset` hierarchies: identifying root and leaf synsets, enumerating hypernym paths, measuring depth, finding shortest taxonomy paths, and computing common or lowest common hypernyms. These functions use the same relation traversal semantics as `Synset.hypernyms()` / `Synset.hyponyms()`, including expansion and interlingual inferred-node behavior when the originating `Wordnet` scope has expansion enabled.

### Component: Public taxonomy imports and `Synset` shortcuts

The public module is `wn.taxonomy`. Supported direct imports include:

```python
from wn.taxonomy import roots, leaves, taxonomy_depth
from wn.taxonomy import hypernym_paths, min_depth, max_depth
from wn.taxonomy import shortest_path, common_hypernyms, lowest_common_hypernyms
```

`wn.taxonomy.hypernym_paths` is also reachable after `import wn` as `wn.taxonomy.hypernym_paths(...)`.

`wn.Synset` exposes matching shortcut methods that delegate to these module functions with the same semantics:

```python
def hypernym_paths(self, simulate_root: bool = False) -> list[list[wn.Synset]]: ...
def min_depth(self, simulate_root: bool = False) -> int: ...
def max_depth(self, simulate_root: bool = False) -> int: ...
def shortest_path(self, other: wn.Synset, simulate_root: bool = False) -> list[wn.Synset]: ...
def common_hypernyms(self, other: wn.Synset, simulate_root: bool = False) -> list[wn.Synset]: ...
def lowest_common_hypernyms(self, other: wn.Synset, simulate_root: bool = False) -> list[wn.Synset]: ...
```

### Component: Wordnet-wide taxonomy summaries

#### `wn.taxonomy.roots`

**Import Path**: `from wn.taxonomy import roots`

```python
def roots(wordnet: wn.Wordnet, pos: Optional[str] = None) -> list[wn.Synset]
```

Returns synsets in `wordnet` whose `hypernyms()` result is empty in the current scope. `pos` filters by part of speech; if omitted, all scoped synsets are considered. For adjective taxonomies, `pos='a'` also includes adjective satellites (`'s'`), and `pos='s'` also includes adjectives (`'a'`). Results preserve the underlying `wordnet.synsets(pos=...)` iteration order after filtering.

#### `wn.taxonomy.leaves`

**Import Path**: `from wn.taxonomy import leaves`

```python
def leaves(wordnet: wn.Wordnet, pos: Optional[str] = None) -> list[wn.Synset]
```

Returns synsets in `wordnet` whose `hyponyms()` result is empty in the current scope. `pos` has the same filtering and adjective/adjective-satellite pairing behavior as `wn.taxonomy.roots`, and result order follows the scoped synset iteration order after filtering.

#### `wn.taxonomy.taxonomy_depth`

**Import Path**: `from wn.taxonomy import taxonomy_depth`

```python
def taxonomy_depth(wordnet: wn.Wordnet, pos: str) -> int
```

Returns the maximum hypernym-path length over synsets of the requested part of speech. The length is `len(path)` for paths returned by `Synset.hypernym_paths()`, so the starting synset is not counted. If no synset in the POS scope has a non-empty hypernym path, returns `0`. `pos='a'` and `pos='s'` are merged as described for `roots()`.

### Component: Single-synset path and depth analysis

#### `wn.taxonomy.hypernym_paths`

**Import Path**: primary `from wn.taxonomy import hypernym_paths`; also supported as `import wn` then `wn.taxonomy.hypernym_paths(...)`

```python
def hypernym_paths(synset: wn.Synset, simulate_root: bool = False) -> list[list[wn.Synset]]
```

Returns all paths from `synset` upward through `hypernym` and `instance_hypernym` relations. Each path is ordered from the immediate hypernym toward a root. The starting `synset` itself is excluded. A root synset returns `[]` by default.

When `simulate_root=True`, a placeholder `wn.Synset` with id `'*ROOT*'` is appended to every returned path; for a root synset this returns `[[root_placeholder]]`. The placeholder is a real empty synset object, equivalent to `wn.Synset.empty('*ROOT*', _lexicon=<starting synset lexicon context>)`, not a string.

Expanded/interlingual taxonomy traversal may also return empty placeholder synsets with id `'*INFERRED*'`, carrying the target ILI and the local lexicon context, when an expanded relation points to an ILI with no local synset.

#### `wn.taxonomy.min_depth`

**Import Path**: `from wn.taxonomy import min_depth`

```python
def min_depth(synset: wn.Synset, simulate_root: bool = False) -> int
```

Returns the minimum `len(path)` among `synset.hypernym_paths(simulate_root=simulate_root)`. Returns `0` if there are no paths.

#### `wn.taxonomy.max_depth`

**Import Path**: `from wn.taxonomy import max_depth`

```python
def max_depth(synset: wn.Synset, simulate_root: bool = False) -> int
```

Returns the maximum `len(path)` among `synset.hypernym_paths(simulate_root=simulate_root)`. Returns `0` if there are no paths.

### Component: Pairwise taxonomy paths and common ancestors

#### `wn.taxonomy.shortest_path`

**Import Path**: `from wn.taxonomy import shortest_path`

```python
def shortest_path(
    synset: wn.Synset,
    other: wn.Synset,
    simulate_root: bool = False,
) -> list[wn.Synset]
```

Returns the shortest taxonomy path from `synset` to `other`, always excluding the starting `synset`. The returned list includes any intermediate nodes, the shared pivot/common ancestor when traversed, and the destination `other`. If `synset == other`, returns `[]`. Direct ancestor and descendant cases are represented naturally: from ancestor to descendant, the descendant appears at the end; from descendant to ancestor, the ancestor appears at the end.

If no path exists and `simulate_root` is `False`, raises `wn.Error` with the exact message:

```text
no path between {synset!r} and {other!r}
```

With `simulate_root=True`, otherwise disconnected taxonomies are connected through the `'*ROOT*'` placeholder synset, and that placeholder appears in the returned path when it is part of the shortest connection.

#### `wn.taxonomy.common_hypernyms`

**Import Path**: `from wn.taxonomy import common_hypernyms`

```python
def common_hypernyms(
    synset: wn.Synset,
    other: wn.Synset,
    simulate_root: bool = False,
) -> list[wn.Synset]
```

Returns shared ancestors of `synset` and `other`, where each starting synset is included in its own hypernym closure. This means a synset can be common with itself, and an ancestor can be returned when compared with one of its descendants. The result is sorted by `Synset.id`. If there are no common hypernyms under the current connectivity rules, returns `[]`. With `simulate_root=True`, disconnected synsets share the `'*ROOT*'` placeholder.

#### `wn.taxonomy.lowest_common_hypernyms`

**Import Path**: `from wn.taxonomy import lowest_common_hypernyms`

```python
def lowest_common_hypernyms(
    synset: wn.Synset,
    other: wn.Synset,
    simulate_root: bool = False,
) -> list[wn.Synset]
```

Returns all shared ancestors with the greatest depth from a root under the current connectivity rules. The starting synsets are included in the ancestor search, as with `wn.taxonomy.common_hypernyms`. If there is no common ancestor, returns `[]`. The function does not apply an additional id sort to the deepest ancestors; callers should treat the returned list as the traversal-derived order. With `simulate_root=True`, the `'*ROOT*'` placeholder may be returned as the lowest common hypernym for otherwise disconnected synsets.

These pairwise semantics are also the basis for path-based similarity functions such as `wn.similarity.path`, `wn.similarity.wup`, and `wn.similarity.lch`.

## Similarity and information content

This ability computes semantic similarity between `wn.Synset` objects and supplies the information-content (`Freq`) tables required by corpus-weighted similarity metrics.

### Component: Information-content tables (`wn.ic`)

The public module can be used as `from wn import ic` (canonical tested form) or `import wn.ic`; individual public functions can also be imported from `wn.ic` where normal Python imports allow it. A `Freq` table is a nested mapping `dict[str, dict[Optional[str], float]]`: top-level keys are POS strings for nouns (`'n'`), verbs (`'v'`), adjectives (`'a'`), and adverbs (`'r'`); each POS bucket maps synset IDs to weights and stores the POS total under key `None`. Adjective-satellite synsets are initialized into the adjective (`'a'`) bucket by the table builders.

#### `wn.ic.information_content`

**Import Path**: `from wn import ic; ic.information_content(...)`; also `import wn.ic; wn.ic.information_content(...)` and `from wn.ic import information_content`.

```python
def information_content(synset: Synset, freq: Freq) -> float
```

Returns `-log(freq[synset.pos][synset.id] / freq[synset.pos][None])`, using the synset’s `pos` and `id` directly as mapping keys. Missing POS buckets, missing synset IDs, zero totals, or invalid probabilities are not wrapped in `wn.Error`; ordinary mapping and math exceptions such as `KeyError`, `ZeroDivisionError`, or `ValueError` may surface.

#### `wn.ic.compute`

**Import Path**: `from wn import ic; ic.compute(...)`; also `import wn.ic; wn.ic.compute(...)`.

```python
def compute(
    corpus: Iterable[str],
    wordnet: Wordnet,
    distribute_weight: bool = True,
    smoothing: float = 1.0,
) -> Freq
```

Builds a `Freq` table from corpus tokens resolved with `wordnet.synsets(token)`. IC computation is defined for a `wn.Wordnet` scoped to one primary lexicon, although expand lexicons may still affect hypernym traversal. The returned table is initialized with all four POS buckets; every tracked synset and every `None` total starts at `smoothing`.

Token order is irrelevant: repeated tokens are aggregated before lookup. Unknown tokens are ignored. For each distinct token with `count` occurrences and `matches = wordnet.synsets(token)`, the contribution weight is `count / len(matches)` when `distribute_weight=True`, otherwise `count`; the denominator is the full match list before unsupported POS values are skipped. For each supported matched synset, the POS total at `freq[pos][None]` is incremented once by that weight, and the same weight is added to the synset and its hypernym ancestors. Hypernym traversal avoids cycles; if a convergent ancestor is encountered through multiple acyclic paths, it may receive multiple path-derived contributions.

#### `wn.ic.load`

**Import Path**: `from wn import ic; ic.load(...)`; also `import wn.ic; wn.ic.load(...)`.

```python
def load(
    source: AnyPath,
    wordnet: Wordnet,
    get_synset_id: Optional[Callable] = None,
) -> Freq
```

Loads a WordNet::Similarity/NLTK-style IC file. `source` is expanded with `~` handling and resolved strictly, so normal filesystem exceptions may be raised for missing paths. `wordnet` must contain exactly one lexicon; this precondition is enforced with an assertion, so failure raises `AssertionError`, not `wn.Error`.

The returned table is initialized like `compute(..., smoothing=0.0)` before file rows are applied. The parser skips exactly the first line as a header, then reads whitespace-separated rows whose first field combines integer offset and POS, e.g. `1740n 1915712 ROOT`. The second field is the float weight. Presence of any third field marks the row as a root row; only such root rows add their weight to `freq[pos][None]`. Non-root rows set the synset weight but do not affect the total.

If `get_synset_id` is omitted, `wn.ic.load` uses `wn.util.synset_id_formatter(prefix=wordnet.lexicons()[0].id)`, producing IDs with the default format `'{prefix}-{offset:08}-{pos}'` (8-digit zero-padded offsets). A custom resolver is called with keyword arguments exactly as `get_synset_id(offset=<int>, pos=<str>)`.

### Component: Synset similarity metrics (`wn.similarity`)

The public module can be used as `from wn import similarity` or `from wn import similarity as sim` (canonical tested form), and also as `import wn.similarity`; each function is also directly importable from `wn.similarity`.

All metrics first check POS compatibility. Adjective satellites (`'s'`) are treated as adjectives (`'a'`) for this check; any other mismatch raises `wn.Error` with exact message `synsets must have the same part of speech`. Only `wn.similarity.path`, `wn.similarity.wup`, and `wn.similarity.lch` accept `simulate_root`. Taxonomy distances use `Synset.shortest_path()`, whose returned list excludes the starting synset, so self-distance is `0`.

#### Taxonomy-based functions

**`wn.similarity.path`**

**Import Path**: `from wn import similarity; similarity.path(...)`; also `from wn.similarity import path`.

```python
def path(synset1: Synset, synset2: Synset, simulate_root: bool = False) -> float
```

Returns `1 / (distance + 1)`, where `distance = len(synset1.shortest_path(synset2, simulate_root=simulate_root))`. If the POS check passes but no taxonomy path exists, the `wn.Error` from path lookup is converted to `0.0`. POS mismatch is never converted to `0.0`.

**`wn.similarity.wup`**

**Import Path**: `from wn import similarity; similarity.wup(...)`; also `from wn.similarity import wup`.

```python
def wup(synset1: Synset, synset2: Synset, simulate_root: bool = False) -> float
```

Computes Wu-Palmer similarity using the first synset returned by `synset1.lowest_common_hypernyms(synset2, simulate_root=simulate_root)`. If that list is empty, raises `wn.Error` with message `no common hypernyms for {synset1!r} and {synset2!r}`. With chosen `lcs`, compute `i = len(synset1.shortest_path(lcs, simulate_root=simulate_root))`, `j = len(synset2.shortest_path(lcs, simulate_root=simulate_root))`, `k = lcs.max_depth() + 1`, and return `(2 * k) / (i + j + 2 * k)`.

**`wn.similarity.lch`**

**Import Path**: `from wn import similarity; similarity.lch(...)`; also `from wn.similarity import lch`.

```python
def lch(
    synset1: Synset,
    synset2: Synset,
    max_depth: int,
    simulate_root: bool = False,
) -> float
```

Computes Leacock-Chodorow similarity as `-log((distance + 1) / (2 * max_depth))`, using shortest-path distance with the supplied `simulate_root`. POS mismatch raises first. If no path exists, the `wn.Error` from `shortest_path()` propagates. For connected inputs, `max_depth <= 0` raises `wn.Error('max_depth must be greater than 0')`.

#### Information-content-based functions

These functions require a `Freq` table such as one returned by `wn.ic.compute` or `wn.ic.load`. They do not accept `simulate_root`; common hypernyms are obtained with `simulate_root=False`. For `wn.similarity.res`, `wn.similarity.jcn`, and `wn.similarity.lin`, the selected common subsumer is the member of `lowest_common_hypernyms(...)` with the highest raw IC weight in `ic[synset1.pos][lcs.id]`. If no common hypernym exists, they raise `wn.Error` with message `no common hypernyms for {synset1!r} and {synset2!r}`.

**`wn.similarity.res`**

**Import Path**: `from wn import similarity; similarity.res(...)`; also `from wn.similarity import res`.

```python
def res(synset1: Synset, synset2: Synset, ic: Freq) -> float
```

Returns `wn.ic.information_content(selected_lcs, ic)` for the most informative lowest common hypernym.

**`wn.similarity.jcn`**

**Import Path**: `from wn import similarity; similarity.jcn(...)`; also `from wn.similarity import jcn`.

```python
def jcn(synset1: Synset, synset2: Synset, ic: Freq) -> float
```

Computes `ic1 = information_content(synset1, ic)`, `ic2 = information_content(synset2, ic)`, and `ic_lcs = information_content(selected_lcs, ic)`. If `ic1 == ic2 == ic_lcs == 0`, returns integer `0`. If `ic1 + ic2 == 2 * ic_lcs`, returns `float('inf')`. Otherwise returns `1 / (ic1 + ic2 - 2 * ic_lcs)`.

**`wn.similarity.lin`**

**Import Path**: `from wn import similarity; similarity.lin(...)`; also `from wn.similarity import lin`.

```python
def lin(synset1: Synset, synset2: Synset, ic: Freq) -> float
```

Computes Lin similarity as `2 * information_content(selected_lcs, ic) / (ic1 + ic2)`. If either compared synset has zero information content (`ic1 == 0` or `ic2 == 0`), returns `0.0` before dividing.

## Lemmatization and normalization

This ability controls form-based query expansion: `wn.Wordnet.words()`, `wn.Wordnet.senses()`, and `wn.Wordnet.synsets()` can search normalized spellings and can use a lemmatizer callable to turn an inflected query form into candidate base forms. The built-in English lemmatizer is `wn.morphy.Morphy`.

### Component: English Morphy lemmatizer

#### Class: `wn.morphy.Morphy`

**Import Path**: primary tested form is `from wn import morphy`, then `morphy.Morphy(...)`. Also support `from wn.morphy import Morphy`.

**Signature:**
```python
class Morphy:
    def __init__(self, wordnet: Optional[wn.Wordnet] = None): ...
    def __call__(self, form: str, pos: Optional[str] = None) -> dict[Optional[str], set[str]]: ...
```

**Return schema:** `__call__()` returns a dictionary whose keys are POS strings or `None`, and whose values are `set[str]` lemma candidates. Empty POS buckets are omitted.

**Handled POS values:** nouns `'n'`, verbs `'v'`, adjectives `'a'`, adjective satellites `'s'`, and adverbs `'r'`. Adjective satellites use the same suffix behavior as adjectives. Unsupported POS values are not morphologically processed.

**Uninitialized mode (`Morphy()`):**
- Does not validate generated candidates against a lexicon.
- Always includes the original query form under the requested key: `{pos: {form}}`, including when `pos` is unsupported. When `pos is None`, the original form is under key `None`.
- Applies one-step suffix detachment to the original form for handled POS values, when the suffix is shorter than the whole form.
- Observable examples:
  - `Morphy()('example', 'n') == {'n': {'example'}}`
  - `Morphy()('examples', 'n') == {'n': {'examples', 'example'}}`
  - `Morphy()('examples', 'v') == {'v': {'examples', 'example', 'exampl'}}`
  - `Morphy()('exemplifying', 'v') == {'v': {'exemplifying', 'exemplify', 'exemplifye'}}`
  - `Morphy()('examples', None) == {None: {'examples'}, 'n': {'example'}, 'v': {'example', 'exampl'}}`
  - `Morphy()('data', None) == {None: {'data'}}`
  - false positives are allowed, e.g. `Morphy()('datums', 'n') == {'n': {'datums', 'datum'}}`.

**Initialized mode (`Morphy(wordnet=...)`):**
- Builds its accepted lemma set from `wordnet.words()`, grouped by each word’s `word.pos`.
- For each word, `word.forms()[0]` is treated as the lemma; later forms from `word.forms()` are exception forms that map back to that lemma for that POS.
- Returns only candidates that are lemmas known in the supplied wordnet, plus exception resolutions from the supplied wordnet. It does not seed the original-form fallback.
- For unsupported POS values, returns `{}`.
- Observable examples for an English wordnet containing `example`, `exemplify`, and `datum` include:
  - `Morphy(wordnet=w)('example', 'n') == {'n': {'example'}}`
  - `Morphy(wordnet=w)('examples', 'n') == {'n': {'example'}}`
  - `Morphy(wordnet=w)('examples', 'v') == {}`
  - `Morphy(wordnet=w)('exemplifying', 'v') == {'v': {'exemplify'}}`
  - `Morphy(wordnet=w)('data', 'n') == {'n': {'datum'}}`
  - `Morphy(wordnet=w)('examples', None) == {'n': {'example'}}`.

**Suffix-detachment behavior:** noun rules include plural-style detachments such as `s -> ''`, `ces -> x`, `ses -> s`, `ves -> f`, `ives -> ife`, `xes -> x` and `xes -> xis`, `zes -> z`, `ches -> ch`, `shes -> sh`, `men -> man`, and `ies -> y`. Verb rules include `s -> ''`, `ies -> y`, `es -> e` and `es -> ''`, `ed -> e` and `ed -> ''`, and `ing -> e` and `ing -> ''`. Adjective/adjective-satellite rules include `er -> ''`, `er -> e`, `est -> ''`, and `est -> e`. Adverbs have no suffix-detachment rules, though initialized mode may still return an adverb form that is already a known lemma.

**Module-level convenience instance:** the `wn.morphy` module exposes `morphy = Morphy()`, an uninitialized callable instance. With `from wn import morphy`, `morphy` is the module; the convenience instance is `morphy.morphy`.

### Component: Wordnet query expansion with lemmatization and normalization

**Import Path:** `import wn`

Relevant `wn.Wordnet` constructor surface:
```python
wn.Wordnet(
    lexicon: Optional[str] = None,
    *,
    lang: Optional[str] = None,
    expand: Optional[str] = None,
    normalizer: Optional[Callable[[str], str]] = normalize_form,
    lemmatizer: Optional[Callable[[str, Optional[str]], dict[Optional[str], set[str]]]] = None,
    search_all_forms: bool = True,
)
```

**Lemmatizer contract:** a custom lemmatizer is called as `lemmatizer(form: str, pos: Optional[str]) -> dict[Optional[str], set[str]]`. If no lemmatizer is set, or if the lemmatizer returns an empty mapping, form lookup falls back to `{pos: {form}}`. The public `lemmatizer` attribute may be assigned after construction, which is useful for `Morphy(wordnet=that_wordnet)`.

**Normalizer contract:** a custom normalizer is called as `normalizer(form: str) -> str`. The default lowercases and applies NFKD decomposition while removing combining marks, so forms like `Informacion` and accented variants can match stored `información`. Passing `normalizer=None` disables both normalized-column matching and normalized-query backoff.

**Form-query sequence for `words()`, `senses()`, and `synsets()`:**
1. Build candidate buckets from the lemmatizer, or use the original-form fallback.
2. Query those original candidate forms first. When a non-`None` normalizer is configured, this first query compares candidates against both stored original forms and stored normalized forms.
3. Only if the first query returns no results and a normalizer is configured, normalize each candidate form and retry the same lookup.
4. Deduplicate final entity objects while preserving their first-seen result order.

**`search_all_forms` behavior:** `search_all_forms=False` restricts matching to lemma forms only; `True` allows both lemmas and non-lemma stored forms such as exception forms, alternate spellings, or alternate scripts. This flag applies equally to direct query forms, fallback forms, and forms produced by a lemmatizer. For example, without a custom lemmatizer an English wordnet may still match stored exception forms such as `data -> datum` when `search_all_forms=True`, while `search_all_forms=False` suppresses those non-lemma matches unless a lemmatizer generates the lemma itself.

## WN-LMF parsing and serialization

This ability is the XML I/O layer for WN-LMF resources: `wn.lmf` recognizes candidate WN-LMF files, scans top-level lexicon identities, loads complete lexical resources into plain nested dictionaries, and writes those dictionaries back as versioned WN-LMF XML.

### Component: Public module and file detection

Primary import form for this module is **`from wn import lmf`**. The module is also available as `wn.lmf` after `import wn`.

#### Function: `wn.lmf.is_lmf`

**Import Path**: `from wn import lmf`; call as `lmf.is_lmf(...)`.

**Signature:**
```python
def is_lmf(source: AnyPath) -> bool: ...
```

Returns `True` when `source` is an XML file whose first two lines are a supported WN-LMF header. The XML declaration must be `<?xml version="1.0" encoding="UTF-8"?>`; the DOCTYPE must identify `LexicalResource` with one of the supported schema versions `1.0`, `1.1`, `1.2`, `1.3`, or `1.4`. Both `http://` and `https://` schema URLs are accepted, and single quotes in those two header lines are treated equivalently to double quotes. Returns `False` for missing paths, non-XML files, and recognized XML files with invalid WN-LMF declarations. Unexpected path/type errors outside normal filesystem/XML checks may propagate.

#### Function: `wn.lmf.scan_lexicons`

**Import Path**: `from wn import lmf`; call as `lmf.scan_lexicons(...)`.

**Signature:**
```python
def scan_lexicons(source: AnyPath) -> list[ScanInfo]: ...
```

Scans raw XML bytes for `<Lexicon>`, `<LexiconExtension>`, and `<Extends>` tags and returns a list of dictionaries:
```python
{"id": str, "version": str, "label": Optional[str], "extends": Optional[{"id": str, "version": str}]}
```
For ordinary lexicons, `extends` is `None`. An `<Extends>` tag attaches to the most recently scanned lexicon/extension. If `<Extends>` appears before any lexicon, raise `wn.lmf.LMFError` with `invalid use of <Extends> in WN-LMF file`. Missing files or unreadable paths raise normal file I/O exceptions. A scanned tag without `id` or `version` is malformed; current observable behavior may be a dictionary-key error before an `LMFError` can be raised, so callers should not rely on a stable exception type for that case.

### Component: Loading WN-LMF into dictionaries

#### Function: `wn.lmf.load`

**Import Path**: primary tested form `import wn`; call as `wn.lmf.load(...)`. Also supported: `from wn import lmf`; call as `lmf.load(...)`.

**Signature:**
```python
def load(
    source: AnyPath,
    progress_handler: Optional[type[ProgressHandler]] = ProgressBar,
) -> LexicalResource: ...
```

Returns a `LexicalResource` dictionary of the exact top-level shape:
```python
{"lmf_version": str, "lexicons": list[Lexicon | LexiconExtension]}
```
The `lmf_version` value comes from the DOCTYPE header, not from body content. `progress_handler=None` uses the base `wn.util.ProgressHandler`; otherwise the handler class is instantiated with `message='Read'`, a total based on the file scan, and `refresh_interval=10000`, then closed before return.

**Raises:** `wn.lmf.LMFError('invalid or ill-formed XML')` for Expat parse failures. Header errors from the quick scan are `LMFError`s such as `invalid or missing XML declaration` or `invalid or missing DOCTYPE declaration`. Structural validation failures after parsing raise `AssertionError`.

**Loaded data model:** all objects are plain dict-like structures with XML-derived key names.

- `Metadata`: optional nested `meta` value, either `None` or a dict containing any of `contributor`, `coverage`, `creator`, `date`, `description`, `format`, `identifier`, `publisher`, `relation`, `rights`, `source`, `subject`, `title`, `type`, plus `status`, `note`, `confidenceScore`. Parsed metadata values are kept as attribute values.
- `Lexicon`: required `id`, `version`, `label`, `language`, `email`, `license`, `meta`; optional `url`, `citation`, `logo`, `requires`, `entries`, `synsets`, `frames`.
- `LexiconExtension`: same as `Lexicon`, plus required `extends: {id, version, optional url}`; may contain external entries/synsets.
- `Dependency`: `id`, `version`, optional `url`; used in `requires` and `extends`.
- `LexicalEntry`: required `id`, `lemma`, `meta`; optional `index`, `forms`, `senses`, `frames`.
- `ExternalLexicalEntry`: `id`, `external: True`, optional `lemma`, `forms`, `senses`.
- `Lemma`: required `writtenForm`, `partOfSpeech`; optional `script`, `pronunciations`, `tags`. `ExternalLemma` has `external: True` and optional `pronunciations`/`tags`.
- `Form`: required `writtenForm`; optional `id`, `script`, `pronunciations`, `tags`. `ExternalForm` has required `id`, `external: True`, optional pronunciation/tag lists.
- `Pronunciation`: required `text`; optional `variety`, `notation`, `phonemic`, `audio`.
- `Tag`: required `category` and `text`.
- `Sense`: required `id`, `synset`, `meta`; optional `relations`, `examples`, `counts`, `n`, `lexicalized`, `adjposition`, `subcat`.
- `ExternalSense`: `id`, `external: True`, optional `relations`, `examples`, `counts`.
- `Synset`: required `id`, `ili`, `meta`; optional `ili_definition`, `partOfSpeech`, `definitions`, `relations`, `examples`, `lexicalized`, `members`, `lexfile`.
- `ExternalSynset`: `id`, `external: True`, optional `definitions`, `relations`, `examples`.
- `Definition`: required `text`, `meta`; optional `language`, `sourceSense`. `ILIDefinition` has `text` and `meta`.
- `Example`: required `text`, `meta`; optional `language`.
- `Count`: parsed as `value: int` plus `meta`.
- `Relation`: required `target`, `relType`, `meta`.
- `SyntacticBehaviour`: required `subcategorizationFrame`; optional `id`, `senses`.

**Coercion and validation rules:** Text-bearing elements are initialized with `text=''`; unless `xml:space="preserve"`, text is normalized as whitespace-split/rejoined, stripping leading/trailing whitespace and collapsing internal runs. `Count` text becomes `value: int`; `Sense.n` becomes `int`; `subcat`, `members`, and syntactic-behaviour `senses` are split on whitespace into lists. Boolean attributes `lexicalized` and `phonemic` parse the string `'false'` as `False`; other present non-empty values become `True`; absent attributes remain absent. Non-extension lexicons reject `External*` elements by assertion. Required-attribute assertions include lexicon `id/version/label/language/email/license`, non-external lexical-entry `lemma`, lemma `partOfSpeech`, non-external forms `writtenForm`, non-external senses `synset`, non-external synsets `ili`, relations `target` and `relType`, tags `category`, and frames `subcategorizationFrame`.

### Component: Version-specific WN-LMF support

`SUPPORTED_VERSIONS` is `{'1.0', '1.1', '1.2', '1.3', '1.4'}`.

| Feature | 1.0 | 1.1, 1.2, 1.3 | 1.4 |
|---|---|---|---|
| `Requires`, `Extends`, `LexiconExtension`, `External*` elements | not valid | valid | valid |
| `Pronunciation` | not valid | valid under lemmas/forms | valid |
| `logo` lexicon attribute | ignored by serializer | serialized when present | serialized when present |
| `Form.id` | not serialized | serialized when present | serialized when present |
| Synset `members`, `lexfile` | not serialized | serialized when present | serialized when present |
| Syntactic behaviours | inside each `LexicalEntry` | lexicon-level `frames` | lexicon-level `frames` |
| `LexicalEntry.index`, `Sense.n` | not serialized | not serialized | serialized when present/truthy |

### Component: WN-LMF serialization

#### Function: `wn.lmf.dump`

**Import Path**: `from wn import lmf`; call as `lmf.dump(...)`. Also supported after `import wn` as `wn.lmf.dump(...)`.

**Signature:**
```python
def dump(resource: LexicalResource, destination: AnyPath) -> None: ...
```

Writes `resource` to `destination` as UTF-8 WN-LMF XML. `resource['lmf_version']` must be supported; otherwise raise `wn.lmf.LMFError(f'invalid version: {version}')`. The output starts with exactly:
```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE LexicalResource SYSTEM "https://globalwordnet.github.io/schemas/WN-LMF-{version}.dtd">
<LexicalResource xmlns:dc="...">
```
where the Dublin Core namespace is `http://purl.org/dc/elements/1.1/` for version `1.0` and `https://globalwordnet.github.io/schemas/dc/` for later versions.

Serialization chooses `LexiconExtension` instead of `Lexicon` when a lexicon dict has `extends`. `Extends` and `Requires` are emitted only for version `>= 1.1`. Optional attributes are omitted when absent or falsey, except explicit false booleans that map to XML flags: `phonemic=False` serializes as `phonemic="false"`, and `lexicalized=False` serializes as `lexicalized="false"`. External entries, lemmas, forms, senses, and synsets serialize as their corresponding `External*` elements. Metadata dict keys serialize as `dc:*` attributes for Dublin Core fields plus unprefixed `status`, `note`, and `confidenceScore`. For version `< 1.1`, entry `frames` are written inside lexical entries; for version `>= 1.1`, lexicon `frames` are written at lexicon level.

### Component: Internal parser callback note

The name `wn.lmf._make_parser.start` may appear in tracing metadata, but it is not a public importable API and is not an attribute that callers should use. Compatible behavior is to have `wn.lmf.load()` build nested dictionaries through XML start/end/text handling, reject unexpected elements with `wn.lmf.LMFError`, and expose only the public functions above. Implementations do not need to expose a callable named `wn.lmf._make_parser.start`.

## Database-backed resource management

This ability is the write-side storage layer for Wn: it manages the SQLite database used for installed resources, installs WN-LMF and ILI data from files or in-memory resources, removes installed lexicons, and exports installed lexicons back to WN-LMF XML.

### Component: Public resource-management entry points

The package root re-exports the main management functions. The public forms are `import wn; wn.add(...)`, `wn.add_lexical_resource(...)`, `wn.remove(...)`, and `wn.export(...)`. The same callables are owned by the internal modules as `wn._add.add`, `wn._add.add_lexical_resource`, `wn._add.remove`, and `wn._export.export`; those internal names remain available after `import wn` as `wn._add.add`, `wn._add.add_lexical_resource`, `wn._add.remove`, and `wn._export.export`.

### Component: Database connection lifecycle and schema checks

#### Function: `wn._db.connect`

**Import Path**: `import wn`; access as `wn._db.connect`

**Signature:**
```python
def connect() -> sqlite3.Connection: ...
```

**Returns:** the cached `sqlite3.Connection` for the current `wn.config.database_path`. Repeated calls for the same database path return the same connection object until connections are cleared or the configured path changes.

**Behavior and errors:**
- Ensures the configured data directory exists, opens SQLite with declared-type conversion enabled, and enables foreign-key enforcement on the connection.
- Uses `check_same_thread=not wn.config.allow_multithreading`; with the default configuration, using the cached connection from another thread can raise `sqlite3.ProgrammingError`.
- If the database file does not exist, initializes it from the bundled schema and creates the built-in ILI statuses `presupposed` and `proposed`.
- Checks schema compatibility before caching a new connection. If incompatible, raises `wn.DatabaseError`. The message begins exactly: `Wn's schema has changed and is no longer compatible with the database. Please move or delete {dbpath} and rebuild it.` If the installed-lexicon table can be read, the message then appends either ` No lexicons are currently installed.` or ` Lexicons currently installed:\n  ...` with one installed lexicon specifier per line. If the lexicon table itself is unreadable, only the prefix message is used.

#### Function: `wn._db.schema_hash`

**Import Path**: `import wn`; access as `wn._db.schema_hash`

**Signature:**
```python
def schema_hash(conn: sqlite3.Connection) -> str: ...
```

Returns the short hash for a database schema by hashing the non-null SQL definitions stored in `sqlite_master`. A valid current database hash is a member of `wn._db.COMPATIBLE_SCHEMA_HASHES`.

#### Function: `wn._db.clear_connections`

**Import Path**: `import wn`; access as `wn._db.clear_connections`

**Signature:**
```python
def clear_connections() -> None: ...
```

Closes all cached database connections and removes them from the connection cache. Call this after changing `wn.config.data_directory` or before discarding temporary databases.

### Component: Installing resources into the database

#### Function: `wn._add.add` / `wn.add`

**Import Path**: primary public form `import wn`; call `wn.add(...)`. Internal/test-access form: `import wn`; access as `wn._add.add`.

**Signature:**
```python
def add(
    source: AnyPath,
    progress_handler: Optional[type[ProgressHandler]] = ProgressBar,
) -> None: ...
```

**Parameters:**
- `source`: path-like install target accepted by `wn.project.iterpackages()`, including a direct WN-LMF or ILI resource file, a package directory, a collection directory, supported compressed resources, and supported archives.
- `progress_handler`: a `wn.util.ProgressHandler` subclass. If `None`, the base no-op `ProgressHandler` is used instead of `ProgressBar`.

**Behavior:**
- Iterates over packages yielded from `source`. Wordnet packages are pre-scanned with `wn.lmf.scan_lexicons()` before full loading; ILI packages are loaded into the ILI table.
- For wordnet resources, duplicate lexicon specifiers are skipped rather than raising. Lexicon extensions whose base lexicon is not installed are also skipped rather than raising. Skipping is per lexicon, so other lexicons in the same resource may still be installed.
- If a scanned wordnet file contains no lexicons, the function reports `{source}: No lexicons found` through `progress.flash()` and returns successfully for that package.
- If all scanned lexicons are skipped, no full LMF load is performed for that package and the function returns successfully.
- Unknown package types raise `wn.Error` with message `unknown package type: {package.type}`.
- Successfully installed lexicons are reported through the progress handler as `Added {specifier} ({label})`.

#### Function: `wn._add.add_lexical_resource` / `wn.add_lexical_resource`

**Import Path**: primary public form `import wn`; call `wn.add_lexical_resource(...)`. Internal/test-access form: `import wn`; access as `wn._add.add_lexical_resource`.

**Signature:**
```python
def add_lexical_resource(
    resource: lmf.LexicalResource,
    progress_handler: Optional[type[ProgressHandler]] = ProgressBar,
) -> None: ...
```

Adds an already parsed `wn.lmf.LexicalResource`, such as the object returned by `wn.lmf.load()`, to the current database.

**Behavior:**
- Uses the same progress-handler defaulting as `wn.add`.
- If `resource["lexicons"]` is empty, reports `No lexicons found` via `progress.flash()` and returns `None` without raising.
- Applies the same per-lexicon skip rules as file-based add: duplicate specifiers and missing-base extensions are skipped, while remaining installable lexicons continue.
- Delegates the actual bulk write to the internal helper `wn._add._add_lexical_resource`, whose behavioral role is to insert all non-skipped lexicon content into SQLite and report each added lexicon. It is not a public API surface.

### Component: Removing installed lexicons

#### Function: `wn._add.remove` / `wn.remove`

**Import Path**: primary public form `import wn`; call `wn.remove(...)`. Internal/test-access form: `import wn`; access as `wn._add.remove`.

**Signature:**
```python
def remove(
    lexicon: str,
    progress_handler: Optional[type[ProgressHandler]] = ProgressBar,
) -> None: ...
```

**Parameters:**
- `lexicon`: lexicon specifier or glob-style specifier accepted by the repository’s lexicon-specifier resolver; examples include `test-en`, `test-en:1`, and wildcard forms such as `*:1.3+omw`.
- `progress_handler`: a `ProgressHandler` subclass, with `None` falling back to the base handler.

**Behavior and errors:**
- Resolves the specifier against installed lexicons. If no lexicon matches and the request is not the unrestricted `*` case, raises `wn.Error` with message `no lexicon found with lang=None and lexicon={lexicon!r}`.
- Removing a base lexicon also removes installed extension lexicons that depend on it; unrelated lexicons remain installed and queryable.
- Reports removals through the progress handler using messages such as `Removed {lexspec}` and, when extensions were also removed, `Removed {lexspec} (and {n} extension(s))`.
- Always clears the SQLite progress callback and closes the progress handler before returning or propagating an error.

### Component: Exporting installed lexicons back to WN-LMF

#### Function: `wn._export.export` / `wn.export`

**Import Path**: primary public form `import wn`; call `wn.export(...)`. Internal/test-access form: `import wn`; access as `wn._export.export`.

**Signature:**
```python
def export(
    lexicons: Sequence[Lexicon],
    destination: AnyPath,
    version: str = '1.0',
) -> None: ...
```

**Parameters:**
- `lexicons`: sequence of installed `wn.Lexicon` objects, usually from `wn.lexicons()` or `Wordnet.lexicons()`.
- `destination`: output file path.
- `version`: WN-LMF version string; default is `'1.0'`.

**Behavior and errors:**
- Builds an in-memory `wn.lmf.LexicalResource` with `{'lmf_version': version, 'lexicons': [...]}` and serializes it with `wn.lmf.dump()`.
- Before export, enforces global identifier uniqueness across the selected lexicon IDs, lexical-entry IDs, sense IDs, and synset IDs. If any overlap exists between selected lexicons, raises `wn.Error` with the exact message `cannot export: non-unique identifiers in lexicons`.
- Does not reject lexicon-extension combinations merely because they are extensions; the enforced precheck is identifier uniqueness.
- Unsupported WN-LMF versions fail with `AssertionError` because `version` must be in `wn.lmf.SUPPORTED_VERSIONS`.
- Version-specific output differences are handled by the WN-LMF serializer. Proposed ILIs are exported with the special ID value `"in"` when a synset has an ILI definition but no concrete ILI identifier.

## Project discovery and package handling

This ability is the discovery layer for installable Wn data: it resolves indexed projects from the local cache, classifies local paths as resource files, package directories, collection directories, compressed inputs, or tar archives, and exposes package objects consumed by installers and validation workflows.

### Component: Configuration used by project discovery

**Import Path**: `from wn._config import WNConfig`

#### Class: `wn._config.WNConfig`

`wn._config.WNConfig` stores the data/cache locations and project index used by project resolution.

```python
class WNConfig:
    @property
    def data_directory(self) -> pathlib.Path: ...
    @data_directory.setter
    def data_directory(self, path) -> None: ...
    @property
    def database_path(self) -> pathlib.Path: ...
    @property
    def downloads_directory(self) -> pathlib.Path: ...
    def get_project_info(self, arg: str) -> dict: ...
    def get_cache_path(self, url: str) -> pathlib.Path: ...
```

- `wn._config.WNConfig.data_directory` returns the configured base directory and creates that directory with `mkdir(exist_ok=True)` when accessed; parent directories are not created by this getter. Assigning a value expands `~`, updates the derived database path, and raises `wn.ConfigurationError` with `path exists and is not a directory: {dir}` if the target exists but is not a directory.
- `wn._config.WNConfig.database_path` is read-only and equals `data_directory / 'wn.db'` after the last assignment to `data_directory`.
- `downloads_directory` is read-only and equals `data_directory / 'downloads'`; accessing it creates that directory with `mkdir(exist_ok=True)`.
- `get_cache_path(url)` returns the deterministic cache path under `downloads_directory` for a URL; it is only a path computation and does not imply the file exists.
- `get_project_info(arg)` resolves a project specifier to a dictionary with at least `id`, `version`, `type`, `label`, `language`, `license`, `resource_urls`, and `cache`. `cache` is the first existing cached file for the version’s resource URLs, or `None`. Unknown project/version cases raise `wn.ProjectError`.

### Component: Project object model

**Import Path**: `from wn.project import Project, Package, ResourceOnlyPackage, Collection`

#### Class: `wn.project.Project`

```python
class Project:
    def __init__(self, path: AnyPath)
    @property
    def path(self) -> pathlib.Path: ...
    def readme(self) -> Optional[pathlib.Path]: ...
    def license(self) -> Optional[pathlib.Path]: ...
    def citation(self) -> Optional[pathlib.Path]: ...
```

`wn.project.Project.path` is the project directory for package and collection objects, and the resource file path for resource-only packages. The constructor expands `~`. `wn.project.Project.readme` returns the first existing `README`, `README.txt`, `README.md`, or `README.rst` under `path`. `wn.project.Project.license` uses the same suffix set for `LICENSE`. `wn.project.Project.citation` returns `citation.bib` if present. These metadata methods return `None` when no matching file exists.

#### Class: `wn.project.Package`

```python
class Package(Project):
    @property
    def type(self) -> Optional[str]: ...
    def resource_file(self) -> pathlib.Path: ...
```

A package is a directory containing exactly one semantically recognized resource file. Recognition is based on WN-LMF detection or ILI-file detection, not filename extension alone. `wn.project.Package.resource_file` scans only immediate children and returns the sole recognized resource file. It raises `wn.Error` with `no resource found in package: {path}` if none is found and `multiple resource found in package: {path}` if more than one is found. `wn.project.Package.type` calls `resource_file()` and returns `'wordnet'`, `'ili'`, or `None` for an undetermined single resource; malformed package directories propagate the same `wn.Error` rather than quietly returning `None`.

#### Class: `wn.project.ResourceOnlyPackage`

```python
class ResourceOnlyPackage(Package):
    def resource_file(self) -> pathlib.Path: ...
    def readme(self) -> None: ...
    def license(self) -> None: ...
    def citation(self) -> None: ...
```

`wn.project.ResourceOnlyPackage` wraps a single resource file as a virtual package. `wn.project.ResourceOnlyPackage.resource_file` returns its stored file path. `wn.project.ResourceOnlyPackage.readme`, `wn.project.ResourceOnlyPackage.license`, and `wn.project.ResourceOnlyPackage.citation` always return `None`.

#### Class: `wn.project.Collection`

```python
class Collection(Project):
    def packages(self) -> list[Package]: ...
```

A collection is a directory containing one or more immediate child package directories. `packages()` returns `Package` objects for immediate children satisfying the package-directory rule; direct resource files in the collection root and recursively nested packages are not returned.

### Component: Directory classification helpers

**Primary Import Path**: `from wn import project` then access `project.is_package_directory` and `project.is_collection_directory`.
**Also supported**: `from wn.project import is_package_directory, is_collection_directory`.

```python
def is_package_directory(path: AnyPath) -> bool: ...
def is_collection_directory(path: AnyPath) -> bool: ...
```

`wn.project.is_package_directory` expands `~` and returns `True` only for a directory whose immediate children contain exactly one recognized WN-LMF or ILI resource. `wn.project.is_collection_directory` expands `~` and returns `True` only for a directory with at least one immediate child path that satisfies `is_package_directory()`. A package directory itself is not a collection.

### Component: Project resolution

**Primary Import Path**: `from wn import project` then access `project.get_project`.
**Also supported**: `from wn.project import get_project`.

```python
def get_project(*, project: Optional[str] = None, path: Optional[AnyPath] = None) -> Project: ...
```

`wn.project.get_project` accepts exactly one keyword argument. Supplying both raises `TypeError('expected a project specifier or a path, not both')`; supplying neither raises `TypeError('expected a project specifier or a path')`.

With `project=...`, it resolves metadata via `wn.config.get_project_info(project)` and uses the cached file path. If the resolved `cache` value is falsey, it raises `wn.Error` with `{project} is not cached; try `wn.download({project!r}` first`.

With `path=...`, the target may be a recognized resource file, a package directory, a collection directory, a tar archive containing exactly one resource/package/collection, or a gzip/lzma-compressed resource file or archive. Return values are concrete `ResourceOnlyPackage`, `Package`, or `Collection` objects. Invalid directories raise `wn.Error('does not appear to be a valid package or collection: {path}')`; invalid non-resource files raise `wn.Error('not a valid lexical resource: {path}')`; failed decompression raises `wn.Error('could not decompress file: {source}')`.

Tar archives are validated before extraction: members must be regular files or directories, otherwise `wn.Error('tarfile member is not a regular file or directory: {name}')` is raised; member paths may not be absolute or contain `..`, otherwise `wn.Error('tarfile member paths may not be absolute or contain ..: {name}')` is raised. After extraction, the archive must have exactly one top-level item, or `wn.Error('archive may only have one resource, package, or collection')` is raised. `get_project()` does not delete temporary extraction/decompression paths; callers can inspect the returned `Project.path` to clean them up.

### Component: Package iteration lifecycle

**Primary Import Path**: `from wn import project` then access `project.iterpackages`.
**Also supported**: `from wn.project import iterpackages`.

```python
def iterpackages(path: AnyPath, delete: bool = True) -> Iterator[Package]: ...
```

`wn.project.iterpackages` accepts the same path kinds as `get_project()`. If the resolved project is a `Package` or `ResourceOnlyPackage`, it yields that object. If it is a `Collection`, it yields only the collection’s immediate package directories via `Collection.packages()`. If an unexpected project object is encountered, it raises `wn.Error('unexpected project type: {ClassName}')`.

When temporary data was created for compressed or archived input, `delete=True` removes the temporary file or directory in a `finally` block after iteration completes, so yielded package paths are only guaranteed to exist during iteration. `delete=False` preserves temporary data and transfers cleanup responsibility to the caller. If cleanup is requested but the temporary path is neither a file nor a directory, `iterpackages()` raises `wn.Error('could not remove temporary path: {tmp_path}')`.

Downstream install and validation code relies on this layer by reading each yielded package’s `wn.project.Package.type` and `wn.project.Package.resource_file()`; resource classification must therefore remain semantic, distinguishing WN-LMF wordnets from ILI resources.

## Download and command-line workflows

This ability covers the user-facing acquisition and maintenance path: resolve indexed project specifiers or direct URLs, cache downloaded resources under `wn.config`, optionally install them into the database, list available/installed resources, and run validation from `python -m wn`.

### Component: Public Python download APIs

#### Function: `wn.download`

**Import Path**: `import wn` then `wn.download(...)`

**Signature:**
```python
def download(
    project_or_url: str,
    add: bool = True,
    progress_handler: Optional[type[wn.util.ProgressHandler]] = wn.util.ProgressBar,
) -> pathlib.Path
```

**Behavior:**
- `project_or_url` may be a direct `http://` or `https://` URL, or an indexed project specifier such as `oewn:2024`.
- Direct URLs are cached at `wn.config.get_cache_path(url)`. Project specifiers are resolved with `wn.config.get_project_info(project_or_url)` and use that version’s `resource_urls` and cached path.
- If the resolved cache file already exists, it is reused and returned; no network request is made. If `add=True`, the cached file is still passed to the add/install workflow.
- If no cache exists, each configured URL is attempted in order for request/network failures; the first successful download determines the returned cache path.
- Partial cache files are removed after failed request attempts, cancelled downloads, bad HTTP status responses, and other download-time exceptions. Only a successful attempt leaves the cache file in place.
- If `progress_handler is None`, the base no-op `ProgressHandler` is used. Otherwise an instance of the supplied progress-handler class is created for the download and closed before optional installation.

**Returns:** the `pathlib.Path` of the cached resource file.

**Raises:**
- `wn.ProjectError` from `wn.config.get_project_info(...)` for invalid indexed project specifiers.
- `wn.Error('no urls to download')` when a resolved project has no downloadable URLs.
- `wn.Error(f'download failed at {count} bytes')` when the last retried request/network attempt fails.
- `wn.Error(f'download cancelled at {count} bytes')` when interrupted by `KeyboardInterrupt`.
- Non-request HTTP errors raised by the HTTP client, such as bad response status errors, may propagate after cleanup rather than being converted to `wn.Error`.
- If `add=True`, `wn.Error` raised by the add/install workflow is wrapped as `wn.Error` with the message beginning `could not add downloaded file: {path}` followed by guidance to delete the cached file and retry. Other unexpected exceptions from installation are not specially wrapped.

Downloaded files are ordinary package/resource inputs for the package-discovery and database-add pipeline used elsewhere in Wn.

#### Function: `wn.projects`

**Import Path**: `import wn` then `wn.projects()`

**Signature:**
```python
def projects() -> list[dict]
```

**Behavior and return shape:**
- Returns one dictionary per indexed project **version** that defines `resource_urls`; versions that only define an index error are excluded.
- Iteration follows the current in-memory index order: project insertion order, then version mapping order within each project. It does not sort by version or collapse to one row per project.
- Each returned item is the same schema as `wn.config.get_project_info(f'{id}:{version}')`:
  - `id: str`
  - `version: str`
  - `type: str`
  - `label: Optional[str]`
  - `language: Optional[str]`
  - `license: Optional[str]`
  - `resource_urls: list[str]`
  - `cache: Optional[pathlib.Path]`

### Component: Download-related configuration on `wn.config`

**Public access**: `import wn` then use the singleton `wn.config`. The singleton is the supported configuration surface; callers should not need to instantiate its owner class.

Relevant contracts:

```python
wn.config.data_directory: pathlib.Path
wn.config.database_path: pathlib.Path
wn.config.downloads_directory: pathlib.Path
wn.config.get_project_info(arg: str) -> dict
wn.config.get_cache_path(url: str) -> pathlib.Path
wn.config.load_index(path) -> None
```

- `data_directory` is the base local storage directory. Reading it creates the directory if necessary. Assigning a path expands `~`, updates the derived database path, and raises `wn.ConfigurationError(f'path exists and is not a directory: {dir}')` if the target already exists as a non-directory.
- `database_path` is read-only from the user’s perspective and is derived from `data_directory / 'wn.db'`.
- `downloads_directory` is read-only from the user’s perspective and is derived from `data_directory / 'downloads'`; reading it creates the directory if necessary.
- `get_cache_path(url)` returns the deterministic cache path for the URL under `downloads_directory`; it does not imply that the file exists.

`get_project_info(arg)` resolves a project specifier. If the specifier omits a version or uses `*`, it selects the first version entry in index order, not the newest semantic version. Its failure cases are `wn.ProjectError` with these exact messages or index-provided strings:
- unknown project id: `no such project id: {id}`
- project-level configured error: the configured error string itself
- project with no available version: `no versions available for {id}`
- unknown explicit version: `no such version: {version!r} ({id})`
- version-level configured error: the configured error string itself

`load_index(path)` reads a TOML project index and merges it into the existing in-memory index; it does not replace all existing projects. Malformed TOML raises `wn.ConfigurationError('malformed index file')`. When a loaded project already exists, any provided `label`, `language`, or `license` must match the existing metadata or `wn.ConfigurationError(f'{attr} mismatch for {id}')` is raised.

### Component: Command-line interface (`python -m wn`)

The CLI supports global configuration plus `download`, `lexicons`, `projects`, and `validate` subcommands.

**Global options:**
- `-V`, `--version`: prints `Wn {wn.__version__}` and exits.
- `-v`, `--verbose`: repeatable; increasing counts lower the logging threshold down to debug-level verbosity.
- `-d DIR`, `--dir DIR`: sets `wn.config.data_directory` before running the selected subcommand.

#### Subcommand: `download`

```bash
python -m wn download [--index FILE] [--no-add] target [target ...]
```

- `--index FILE` loads an additional TOML project index before resolving targets. The file argument must already be a file; otherwise argument parsing raises `argparse.ArgumentTypeError` with `cannot file file: {arg}`.
- Each `target` is passed to `wn.download(target, add=args.add)`.
- `--no-add` sets `add=False`, so resources are downloaded/cached but not installed.

#### Subcommand: `lexicons`

```bash
python -m wn lexicons [-l LANG] [--lexicon SPEC]
```

Iterates over `wn.lexicons(lang=args.lang, lexicon=args.lexicon)` and prints one tab-separated row per installed lexicon:

```text
{id}\t{version}\t[{language}]\t{label}
```

The language column is always enclosed in literal square brackets.

#### Subcommand: `projects`

```bash
python -m wn projects
```

Iterates over `wn.projects()` and prints one tab-separated row per downloadable indexed version:

```text
{status}\t{id}\t{version}\t[{language_or_---}]\t{label_or_---}
```

`status` is exactly two characters: it starts with `i` for indexed, and the second character is `c` when `info['cache']` is truthy or `-` otherwise. No database-installed marker is currently included.

#### Subcommand: `validate`

```bash
python -m wn validate [--select CHECKS] [--output-file FILE] FILE
```

- `FILE` must be an existing file; otherwise argument parsing raises `argparse.ArgumentTypeError` with `cannot file file: {arg}`.
- The command discovers packages/resources from `FILE`, loads each package resource as WN-LMF, and validates each lexicon with `wn.validate.validate(lexicon, select=selectseq)`.
- `--select` defaults to `E,W`; it is split on commas and each piece is stripped before being passed to validation.
- For each lexicon, the CLI prints the specifier left-aligned in a 20-character field, then `passed` or `failed` with no separator other than the padding.
- A lexicon passes only when every selected report entry has an empty or missing `items` value. A non-empty report dictionary with all empty `items` still counts as passed.
- For failures, empty checks are removed from the emitted report. Without `--output-file`, each remaining check prints its message and then item/context lines. With `--output-file`, the failing report is written as JSON with `indent=2`; if multiple lexicons fail, the output file is overwritten for each failing lexicon and therefore reflects the most recently processed failing report.
- The process exits with status `0` only if all processed lexicons pass; otherwise it exits with status `1`.

Package discovery for validation accepts the same resource/package/collection and compressed-input forms handled by `wn.project.iterpackages(...)`; temporary extracted files are available during iteration and are cleaned up afterward when default cleanup is enabled.

## Lexicon validation

This ability validates one parsed WN-LMF lexicon dictionary and returns a deterministic, machine-readable report of structural errors and data-quality warnings. It operates on the in-memory schema produced by `wn.lmf.load(...)`, including lexicon `entries`, `forms`, `senses`, `synsets`, relation dictionaries, metadata, and ILI fields.

### Component: Validation report generation

**Import Path**: `from wn.validate import validate`

#### Function: `wn.validate.validate`

**Signature:**
```python
def validate(
    lex: Union[wn.lmf.Lexicon, wn.lmf.LexiconExtension],
    select: Sequence[str] = ('E', 'W'),
    progress_handler: Optional[type[wn.util.ProgressHandler]] = wn.util.ProgressBar,
) -> dict[str, dict[str, Union[str, dict[str, dict]]]]: ...
```

**Parameters:**
- `lex`: a dict-like parsed WN-LMF lexicon, normally one item from `wn.lmf.load(path)["lexicons"]`.
- `select`: validation selectors. A selector may be an exact code such as `'E101'` or a one-letter category such as `'E'` or `'W'`.
- `progress_handler`: a `wn.util.ProgressHandler` subclass. If `None`, the base `ProgressHandler` class is used.

**Unsupported extension behavior:**
If `lex.get('extends')` is truthy, `wn.validate.validate` does not validate the lexicon. It prints exactly:

```text
validation of lexicon extensions is not supported
```

to standard output and returns `{}` immediately, before selecting checks or instantiating a progress handler.

**Selection and ordering:**
- A check is selected when its full code is in `select` or when its first character (`'E'` or `'W'`) is in `select`.
- Exact and category selectors can be mixed; duplicate selectors do not duplicate checks because matching is set-based.
- Unknown selectors are ignored. If no checks match, the returned report is `{}` after the normal progress lifecycle.
- Selected checks are emitted in this fixed built-in order, not caller order: `E101`, `W201`, `W202`, `W203`, `E204`, `W301`, `W302`, `W303`, `W304`, `W305`, `W306`, `W307`, `E401`, `W402`, `W403`, `W404`, `W501`, `W502`.

**Progress lifecycle:**
For non-extension lexicons, the selected check list is computed first. The handler class is instantiated as `progress_handler(message='Validate', total=len(checks))`. For each selected check, validation sets a status string for the current check, stores that check’s report entry, then calls `update()` once. After all checks, it calls `set(status='')` and then `close()`. The status strings are the check names rendered as space-separated words; compatibility implementations should preserve the observable sequence of one status update and one count update per selected check.

**Return shape:**
`validate()` returns a dictionary keyed by selected validation code. Every selected code is present even when no problems were found for that code; in that case `items` is an empty dictionary. Empty-result pruning, if desired, is the responsibility of callers such as the CLI.

Each report entry has exactly these fields:
```python
{
    "message": "exact check message",
    "items": {
        "offending-key": {"context": "values"},
    },
}
```
`message` strings are exact and have no trailing period. `items` is a dictionary, so multiple findings with the same item key collapse to a single context entry rather than a list.

### Component: Built-in validation checks

The following table defines the observable check semantics and item payloads. Field names refer to the parsed WN-LMF dictionaries returned by `wn.lmf.load()`.

| Code | Exact `message` | Findings and `items` schema |
| --- | --- | --- |
| `E101` | `ID is not unique within the lexicon` | Checks one shared ID namespace containing the lexicon id, non-empty form ids, non-empty syntactic-frame ids, lexical-entry ids, sense ids, and synset ids. Item key is the repeated id; context is `{'count': n}`. |
| `W201` | `lexical entry has no senses` | Flags entries whose `senses` list is missing or empty. Item key is the lexical-entry id; context is `{}`. |
| `W202` | `redundant sense between lexical entry and synset` | Within a single lexical entry, flags all senses whose `synset` value is used by more than one sense in that entry. Item key is the sense id; context is `{'entry': entry_id, 'synset': synset_id}`. |
| `W203` | `redundant lexical entry with the same lemma and synset` | Across entries, flags repeated `(lemma['writtenForm'], sense['synset'])` pairs. Item key is the lemma written form, not the entry id; context is `{'synset': synset_id}`. If the same lemma key has multiple repeated synset contexts, the dictionary keeps one context. |
| `E204` | `synset of sense is missing` | Flags senses whose `synset` target is not an existing synset id in the lexicon. Item key is the sense id; context is `{'synset': missing_synset_id}`. |
| `W301` | `synset is empty (not associated with any lexical entries)` | Flags synsets that are not referenced by any sense. Item key is the synset id; context is `{}`. |
| `W302` | `ILI is repeated across synsets` | Flags synsets sharing the same existing ILI. Blank/falsey ILI values and the proposed-ILI marker `'in'` are ignored. Item key is the synset id; context is `{'ili': ili_id}`. |
| `W303` | `proposed ILI is missing a definition` | Flags synsets with `ili == 'in'` and no truthy `ili_definition`. Item key is the synset id; context is `{}`. |
| `W304` | `existing ILI has a spurious definition` | Flags synsets with a truthy existing ILI other than `'in'` and a truthy `ili_definition`. Item key is the synset id; context uses the compatibility-preserving misspelled key `{'ili_definitin': ili_definition}`. |
| `W305` | `synset has a blank definition` | Flags synsets with any definition whose `text.strip()` is empty. Item key is the synset id; context is `{}`. |
| `W306` | `synset has a blank example` | Flags synsets with any example whose `text.strip()` is empty. Item key is the synset id; context is `{}`. |
| `W307` | `synset repeats an existing definition` | Compares exact definition text across all synsets and flags every synset containing a repeated definition text. Item key is the synset id; context is `{}`. |
| `E401` | `relation target is missing or invalid` | For sense relations, the target must be an existing sense id or synset id. For synset relations, the target must be an existing synset id. Item key is the source sense or synset id; context is `{'type': relType, 'target': target}`. |
| `W402` | `relation type is invalid for the source and target` | For sense-to-sense relations, `relType` must be a valid sense relation. For sense-to-synset relations, it must be a valid sense-synset relation. For synset relations, it must be a valid synset relation. Item key is the source id; context is `{'type': relType, 'target': target}`. |
| `W403` | `redundant relation between source and target` | Flags duplicate relations with the same source id, `relType`, target, and optional relation metadata `meta['type']`. Item key is the source id; context is `{'type': relType, 'target': target}` plus `{'dc:type': meta_type}` when that metadata type is truthy. |
| `W404` | `reverse relation is missing` | For sense-to-sense and synset-to-synset relations whose type has a known reverse, flags when the reverse triple is absent. Sense-to-synset relations are not checked here. Item key is the original target id; context is `{'type': expected_reverse_type, 'target': original_source_id}`. |
| `W501` | `synset's part-of-speech is different from its hypernym's` | Checks only synset relations with `relType == 'hypernym'`. Flags when the source synset `partOfSpeech` differs from the target synset `partOfSpeech`. Item key is the source synset id; context is `{'type': 'hypernym', 'target': target_synset_id}`. |
| `W502` | `relation is a self-loop` | Checks both sense relations and synset relations. Flags a relation whose target equals the source id. Item key is the source id; context is `{'type': relType, 'target': target}`. |

### Component: CLI-facing conventions

`wn.validate.validate` itself always returns the full selected report, including selected checks whose `items` mapping is empty. The command-line validation workflow determines pass/fail by checking whether any returned entry has non-empty `items`; only when displaying or writing a failing report does the CLI remove empty checks. This means programmatic callers can rely on the presence and fixed ordering of selected report entries directly from `wn.validate.validate`.

## Web API service

This ability exposes the installed Wn database through a Starlette ASGI application. It provides JSON responses for lexicons, words, senses, and synsets, using the same lookup/filtering semantics as `wn.lexicons()` and `wn.Wordnet` queries.

### Component: Public ASGI module and route surface

**Import Path**: `import wn.web`

`wn.web.app` is a ready-to-run `starlette.applications.Starlette` application. The module depends on Starlette and handles GET requests for:

- `/` and `/health`
- `/lexicons`, `/lexicons/{lexicon}`
- `/words`, `/senses`, `/synsets`
- `/lexicons/{lexicon}/words`, `/lexicons/{lexicon}/words/{word}`
- `/lexicons/{lexicon}/words/{word}/senses`
- `/lexicons/{lexicon}/senses`, `/lexicons/{lexicon}/senses/{sense}`
- `/lexicons/{lexicon}/synsets`, `/lexicons/{lexicon}/synsets/{synset}`
- `/lexicons/{lexicon}/synsets/{synset}/members`

Route names must correspond to the endpoint function names used for link generation, including `lexicon`, `word`, `sense`, `synset`, `words`, `senses`, and `synsets`; serialized `links.self` and relationship links are built with `request.url_for(...)`.

The root endpoint returns status `200` and JSON of the form `{"endpoints": {path: absolute_url, ...}}`, where only routes with no path parameters are included. The mapping includes `/`, `/health`, `/lexicons`, `/words`, `/senses`, and `/synsets`.

`/health` returns status `200` and JSON with exactly these public fields: `status` set to `"healthy"`, `timestamp` as a UTC ISO-formatted timestamp string, and `service` set to `"wn.web"`.

### Component: Collection endpoints, filtering, and pagination

Collection responses are `starlette.responses.JSONResponse` objects with:

```json
{"data": [/* resource objects */], "meta": {"total": 0}}
```

`meta.total` is computed before slicing. Pagination query parameters are `page[offset]` and `page[limit]`; defaults are `0` and `50`. Values are converted with `abs(int(value))`, so negative integers become positive and non-integer values are not normalized by the API layer. Pagination links preserve existing query parameters while replacing `page[offset]`: `first` and `prev` appear only when `offset > 0`; `next` and `last` appear only when `offset + limit < total`.

Supported filters are:

- `/lexicons`: `lexicon` (default `*`) and `lang`, delegated to `wn.lexicons()`.
- `/words`: `lexicon`, `lang`, `form`, `pos`; object filters delegate to `Wordnet.words(form=..., pos=...)`.
- `/senses`: `lexicon`, `lang`, `form`, `pos`; object filters delegate to `Wordnet.senses(form=..., pos=...)`.
- `/synsets`: `lexicon`, `lang`, `form`, `pos`, `ili`; object filters delegate to `Wordnet.synsets(form=..., pos=..., ili=...)`.
- Lexicon-scoped `/lexicons/{lexicon}/words`, `/senses`, and `/synsets`: use the path `lexicon` and only the corresponding object filters (`form`/`pos`, plus `ili` for synsets). A `lang` query parameter is not part of the lexicon-scoped filtering contract.

When an all-lexicon object endpoint is called with `lexicon={specifier}`, returned IDs match the corresponding `/lexicons/{specifier}/...` collection for words, senses, or synsets. If `lexicon=*` is combined with `lang`, the service resolves matching lexicon specifiers with `wn.lexicons(lang=lang)` and queries that combined scope.

### Component: JSON resource schemas

Every resource object has `id`, `type`, and `links.self`. Full representations add relationships and sometimes `included` resources; basic included resources omit relationships.

- Lexicon: `type` is `"lexicon"`; `attributes` has `version`, `label`, `language`, and `license`; relationships `words`, `synsets`, and `senses` each contain `links.related`.
- Word: `type` is `"word"`; `attributes` has `pos`, `lemma`, and `forms`. Full word resources include relationships `senses` (`links.related`), `synsets` (`data` list of `{type: "synset", id: ...}`), and `lexicon` (`links.related`), plus `included` basic synsets.
- Sense: `type` is `"sense"`; there is no `attributes` block. Full sense resources include relationships `word`, `synset`, and `lexicon` with related links. For each relation name from the sense’s relation map, a relationship of that name contains `data` as related sense identifiers, and `included` contains basic related senses.
- Synset: `type` is `"synset"`; `attributes` has `pos` and `ili`. Full synset resources include relationships `members` (`links.related`), `words` (`data` list of word identifiers), and `lexicon` (`links.related`). Each synset relation name adds a relationship with related synset identifiers, and `included` contains basic related words and synsets.

Item endpoints return `{"data": resource}`. `/lexicons/{lexicon}` returns the first matching lexicon resource or raises a Starlette `HTTPException` with status `404` and detail `"Lexicon not found: {lexicon}"`. Word, sense, and synset item endpoints delegate to `Wordnet.word()`, `Wordnet.sense()`, and `Wordnet.synset()`; their `wn.Error` messages pass through unchanged in the JSON error body.

### Component: Sense collection handler

**Import Path**: `from wn.web import senses`

```python
async def senses(request: starlette.requests.Request) -> starlette.responses.JSONResponse
```

`wn.web.senses` is the exported paginated route handler for lexicon-scoped sense collections. It is mounted at `/lexicons/{lexicon}/senses`, `/lexicons/{lexicon}/words/{word}/senses`, and `/lexicons/{lexicon}/synsets/{synset}/members`.

The path parameter `lexicon` defines the `Wordnet` scope. If the path contains `word`, the handler returns `wordnet.word(word).senses()`. If there is no `word` and the path contains `synset`, it returns `wordnet.synset(synset).senses()`. Otherwise it returns `wordnet.senses(form=request.query_params.get("form"), pos=request.query_params.get("pos"))`. This means `word` takes precedence over `synset` if both path keys are present, and `lang` is ignored by this lexicon-scoped handler.

HTTP responses from `wn.web.senses` use the shared collection envelope, pagination rules, and sense resource schema above. Lookup failures raise `wn.Error`, which the app converts to status `404` with `{"detail": str(exc)}`.

### Component: Error normalization

The Starlette app installs JSON exception handlers. `starlette.exceptions.HTTPException` becomes `{"detail": exc.detail}` with the original status code and headers. `wn.Error` becomes status `404` with `{"detail": str(exc)}`. Other exceptions are not converted by this web layer.

## Compatibility helpers and metrics

This ability collects small public utilities that make Wn interoperable with external WordNet conventions and reusable in long-running workflows: English sense-key conversion, synset-ID formatting, progress reporting, order-preserving iterable helpers, and simple lexical ambiguity metrics.

### Component: Sense-key compatibility helpers

**Import Path**: `from wn.compat import sensekey` then access `sensekey.escape`, `sensekey.unescape`, `sensekey.sense_key_getter`, and `sensekey.sense_getter`.

These helpers support English lexicons that store Princeton-style sense keys either in `Sense.metadata()['identifier']` or as escaped OEWN-style sense IDs.

#### `wn.compat.sensekey.unescape`

```python
def unescape(s: str, /, flavor: str = "oewn") -> str
```

- Supports only `flavor="oewn"`; other values raise `ValueError('unsupported flavor: {flavor}')`.
- In the lemma portion, replaces the case-sensitive sequences `-ap-`, `-ex-`, `-cm-`, `-cn-`, `-pl-`, and `-sl-` with `'`, `!`, `,`, `:`, `+`, and `/` respectively. Invalid, partial, or differently cased sequences such as `-AP-` remain unchanged.
- If the input contains `__`, the portion after it is decoded separately: `.` becomes `:` and `-sp-` becomes `_`, and the delimiter becomes `%`. A `.` in a lemma-only string remains `.`.
- The function does not remove lexicon prefixes such as `oewn-`; callers that need prefix removal must do it separately.

#### `wn.compat.sensekey.escape`

```python
def escape(sense_key: str, /, flavor: str = "oewn") -> str
```

- Supports only `flavor="oewn"`; other values raise `ValueError('unsupported flavor: {flavor}')`.
- In the lemma portion, applies the reverse OEWN replacements: `'`, `!`, `,`, `:`, `+`, `/` become `-ap-`, `-ex-`, `-cm-`, `-cn-`, `-pl-`, `-sl-`.
- If the input contains `%`, the portion after it is encoded separately: `:` becomes `.`, `_` becomes `-sp-`, and the delimiter becomes `__`. A `.` in a string without `%` remains `.`.
- Applying `escape()` again to already escaped OEWN-style output leaves the supported escape patterns unchanged for normal escaped sense-key strings.

#### `wn.compat.sensekey.sense_key_getter`

```python
def sense_key_getter(lexicon: str) -> Callable[[wn.Sense], Optional[str]]
```

Returns a callable that extracts a sense key from any `wn.Sense` using the strategy selected by `lexicon`; it does not perform an explicit lexicon-membership check on the passed sense.

- Metadata strategy lexicons: `omw-en:1.4`, `omw-en31:1.4`, `omw-en15:2.0`, `omw-en16:2.0`, `omw-en17:2.0`, `omw-en171:2.0`, `omw-en20:2.0`, `omw-en21:2.0`, `omw-en:2.0`, `omw-en31:2.0`, `ewn:2019`, `ewn:2020`. The returned getter returns `sense.metadata().get('identifier')`.
- Escaped sense-ID strategy lexicons: `oewn:2021`, `oewn:2022`, `oewn:2023`, `oewn:2024`. The returned getter removes the `<lexicon-id>-` prefix only if present, then returns `unescape(..., flavor="oewn")` only when the remaining ID contains `__`; otherwise it returns `None`.
- Unsupported lexicons raise `wn.Error` with `no sense key getter is defined for {lexicon}`.

#### `wn.compat.sensekey.sense_getter`

```python
def sense_getter(lexicon: str, wordnet: Optional[wn.Wordnet] = None) -> Callable[[str], Optional[wn.Sense]]
```

Returns the inverse lookup callable for a sense key. If `wordnet` is omitted, the factory constructs `wn.Wordnet(lexicon)` using `lexicon` as the positional lexicon specifier. Returned senses are resolved from that provided or constructed `Wordnet` scope. The returned callable returns `None` when a key cannot be resolved.

- For metadata strategy lexicons, the factory builds a sense-key-to-sense-id lookup from `wordnet.senses()` and resolves hits with `wordnet.sense(...)`; missing keys return `None`.
- For OEWN sense-ID lexicons, the returned callable escapes the requested key, prefixes it with the lexicon id, and resolves it with `wordnet.sense(...)`; lookup errors return `None`.
- Unsupported strategies raise `wn.Error` with `no sense getter is defined for {lexicon}` once the optional `wordnet` source is available. Metadata-map mode for the `omw-en*` and `ewn` lexicons can require substantial memory.

### Component: Synset ID formatting and progress handlers

**Import Paths**: `from wn import util` then `util.synset_id_formatter`; also `from wn.util import synset_id_formatter, ProgressHandler, ProgressBar`.

#### `wn.util.synset_id_formatter`

```python
def synset_id_formatter(
    fmt: str = "{prefix}-{offset:08}-{pos}",
    **kwargs,
) -> Callable[..., str]
```

Returns a keyword-only formatter callable for synset IDs. The returned callable has the effective signature `format_synset_id(**_kwargs) -> str`; positional arguments are not accepted. Formatting uses Python `str.format()` with the outer keyword arguments and call-time keyword arguments combined, with call-time keys able to supply or override format fields. The default format produces IDs like `xyz-00000123-n` from `prefix='xyz', offset=123, pos='n'`.

#### `wn.util.ProgressHandler`

```python
class ProgressHandler:
    def __init__(
        self, *, message: str = "", count: int = 0, total: int = 0,
        refresh_interval: int = 0, unit: str = "", status: str = "",
        file: TextIO = sys.stderr,
    )
```

Base progress interface used by download, add/remove, LMF loading, and validation workflows. APIs accepting a progress handler receive a handler class; passing `None` conventionally selects this no-output base class.

- Initialization stores `file` on `self.file` and stores the mutable fields `count`, `total`, `refresh_interval`, `message`, `unit`, and `status` in `self.kwargs`. It also initializes `_refresh_quota` from `refresh_interval` for subclass use.
- `update(self, n: int = 1, force: bool = False) -> None` increments `self.kwargs['count']` by `n`; the base class otherwise produces no output.
- `wn.util.ProgressHandler.set(self, **kwargs) -> None` updates `self.kwargs` and then calls `self.update(0, force=True)` exactly, so subclasses can refresh without changing the counter.
- `flash(self, message: str) -> None` and `close(self) -> None` are no-ops in the base class.

#### `wn.util.ProgressBar`

`wn.util.ProgressBar` subclasses `ProgressHandler` and uses the same constructor signature. It is the default concrete progress display.

- `update(self, n: int = 1, force: bool = False) -> None` increments the count, manages the refresh interval, and writes the formatted bar to `self.file` when a refresh is due or forced.
- `format(self) -> str` renders with `FMT = '\r{message}{bar}{counter}{status}'`. With `total > 0`, `bar` is a 30-character bracketed bar preceded by a space; full cells use `#`, partial cells use `-` or `=`, and visual fill is clamped to `total` even if `count` exceeds `total`. The counter is ` ({count}/{total}{unit}) ` when total is positive and ` ({count}{unit}) ` otherwise.
- `flash(self, message: str) -> None` writes a carriage-return line clear plus the message to `self.file` without closing the line.
- `wn.util.ProgressBar.close(self) -> None` writes a newline to `self.file` so the last rendered bar remains visible.

### Component: Iterable helpers

**Import Path**: `from wn._util import flatten, unique_list`.

#### `wn._util.flatten`

```python
def flatten(iterable: Iterable[Iterable[T]]) -> list[T]
```

Flattens exactly one nesting level into a list. It does not recurse; for example, nested empty lists remain items when they are one level below the input. Strings are iterable, so `flatten(["AB", "CD"])` returns `['A', 'B', 'C', 'D']`.

#### `wn._util.unique_list`

```python
def unique_list(items: Iterable[H]) -> list[H]
```

Returns a list of unique hashable items while preserving first-seen order. Inputs must contain hashable values. For example, `unique_list([2, 1, 2, 2, 1])` returns `[2, 1]`, and string input is deduplicated character-by-character.

### Component: Ambiguity metrics

**Import Paths**: `import wn.metrics`, `from wn import metrics`, or direct imports such as `from wn.metrics import ambiguity, average_ambiguity`.

#### `wn.metrics.ambiguity`

```python
def ambiguity(word: wn.Word) -> int
```

Returns the number of synsets associated with `word`, equivalent to the size of `word.synsets()`.

#### `wn.metrics.average_ambiguity`

```python
def average_ambiguity(synset: wn.Synset) -> float
```

Returns the arithmetic mean ambiguity of the words in `synset`: for each word returned by `synset.words()`, count that word’s synsets, sum those counts, and divide by the number of words in the synset. The function assumes the synset has at least one word and does not define a special empty-synset value.

Implement the Python repository from scratch in `/workspace/django-auto-prefetch` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`django-auto-prefetch` is a small Django ORM extension library that reduces N+1 query problems for foreign-key and one-to-one relationships. Instead of adding a new service or command-line tool, it provides drop-in replacements for core Django model classes so applications can opt in by importing `Model`, `QuerySet`, `Manager`, `ForeignKey`, and `OneToOneField` from `auto_prefetch`.

Its main behavior is automatic, lazy relation batching: when code first accesses an uncached related object on one model instance, the library uses the context of the original queryset to prefetch that same relation for the instance’s peers in a single ORM prefetch step. This keeps normal Django access patterns intact while improving the common case where related objects are touched inside loops, templates, admin pages, or other code paths that are hard to annotate with the right `prefetch_related()` calls ahead of time.

The library is organized around a few core workflows:
- **Drop-in model integration**: abstract base model and manager/queryset classes that propagate auto-prefetch behavior through ordinary ORM usage.
- **Relation descriptor overrides**: custom handling for forward `ForeignKey`, forward `OneToOneField`, and reverse one-to-one access.
- **Queryset peer tracking**: instances loaded together are linked so a single relation access can trigger batched prefetching across the evaluated result set.
- **Conservative prefetch rules**: prefetching is skipped for already-cached relations, singleton access, model-class access, and nullable forward relations without a local key.

`django-auto-prefetch` is therefore best understood as a transparent ORM enhancement for Django projects that want better default query behavior without rewriting application code around explicit prefetch planning.

## Drop-in ORM replacements

`auto_prefetch` provides package-root replacements for the Django ORM types needed to opt a model into automatic prefetching: `Model`, `QuerySet`, `Manager`, `ForeignKey`, and `OneToOneField`. Application code should be able to use `import auto_prefetch` and then refer to these attributes directly, replacing the corresponding `django.db.models` imports without changing ordinary model, manager, queryset, or field usage.

### Component: Package-root public opt-in surface

The public contract for this ability is that the following names are exported as attributes of the `auto_prefetch` package object:

- `auto_prefetch.Model`
- `auto_prefetch.QuerySet`
- `auto_prefetch.Manager`
- `auto_prefetch.ForeignKey`
- `auto_prefetch.OneToOneField`

Typical adoption is model-level: subclass `auto_prefetch.Model` and define single-valued relations with `auto_prefetch.ForeignKey` or `auto_prefetch.OneToOneField`. Direct use of `auto_prefetch.QuerySet` or `auto_prefetch.Manager` is mainly for Django-compatible customization; normal callers usually reach them through the managers installed on `auto_prefetch.Model` subclasses.

### Component: Replacement model, manager, and queryset stack

#### Class: `auto_prefetch.Model`

**Import Path**: `import auto_prefetch` then access `auto_prefetch.Model`

**Signature:**
```python
class Model(django.db.models.Model):
    prefetch_manager: auto_prefetch.Manager
    objects: auto_prefetch.Manager
```

**Behavior and compatibility:**
- Abstract Django model base class; it must be subclassable anywhere a normal `django.db.models.Model` subclass would be defined.
- Subclasses can declare fields normally and can use inherited managers without extra setup.
- `Meta.abstract` is `True`, so the base class itself does not create a concrete database model.
- `Meta.base_manager_name` is exactly `"prefetch_manager"`.
- The inherited `objects` and `prefetch_manager` attributes are both usable Django managers backed by `auto_prefetch.Manager`. They must support normal manager operations such as `.create()`, `.all()`, `.filter(...)`, and `.values_list(...)`.

#### Alias/Class: `auto_prefetch.Manager`

**Import Path**: `import auto_prefetch` then access `auto_prefetch.Manager`

**Signature:**
```python
Manager = django.db.models.Manager.from_queryset(auto_prefetch.QuerySet)
```

**Behavior and compatibility:**
- Manager methods must return querysets using `auto_prefetch.QuerySet` as their queryset class.
- Apart from using the custom queryset class, manager behavior remains Django-compatible: object creation, filtering, iteration, and value queries should behave like the standard Django manager API.

#### Class: `auto_prefetch.QuerySet`

**Import Path**: `import auto_prefetch` then access `auto_prefetch.QuerySet`

**Signature:**
```python
class QuerySet(django.db.models.QuerySet):
    def _fetch_all(self) -> None: ...
```

**Behavior and compatibility:**
- Subclass of `django.db.models.QuerySet` used by `auto_prefetch.Manager`.
- Public queryset operations such as `.all()`, `.filter(...)`, iteration, list materialization, and `.values_list(...)` must retain normal Django semantics.
- When a queryset returns model instances, evaluation may attach peer-tracking metadata consumed by the relation descriptors. Non-model iterable querysets, including `.values_list(...)`, remain ordinary Django value-query behavior and must not behave as if model-instance peers were installed.
- Peer metadata must not keep evaluated instances alive solely through peer tracking; later sections define the detailed peer-tracking contract.

### Component: Replacement single-valued relation fields

These fields preserve Django’s field-constructor compatibility and install the custom relation accessors used by auto-prefetch. They do not add required custom constructor parameters.

#### Class: `auto_prefetch.ForeignKey`

**Import Path**: `import auto_prefetch` then access `auto_prefetch.ForeignKey`

**Signature:**
```python
class ForeignKey(django.db.models.ForeignKey):
    def __init__(
        self,
        to,
        on_delete,
        related_name=None,
        related_query_name=None,
        limit_choices_to=None,
        parent_link=False,
        to_field=None,
        db_constraint=True,
        **kwargs,
    ): ...
```

**Behavior and compatibility:**
- Drop-in subclass of `django.db.models.ForeignKey`; it accepts the same positional and keyword arguments as Django’s field, including ordinary options such as `null=True` and `on_delete=models.CASCADE`.
- It preserves normal model-definition, migration, nullability, and relation-return behavior for a foreign key.
- Its forward relation accessor is auto-prefetch-aware for models that also participate in the custom model/queryset stack.

#### Class: `auto_prefetch.OneToOneField`

**Import Path**: `import auto_prefetch` then access `auto_prefetch.OneToOneField`

**Signature:**
```python
class OneToOneField(django.db.models.OneToOneField):
    def __init__(self, to, on_delete, to_field=None, **kwargs): ...
```

**Behavior and compatibility:**
- Drop-in subclass of `django.db.models.OneToOneField`; it accepts the same constructor arguments and options as Django’s field, including `related_name="friend"`, `null=True`, and `on_delete=models.CASCADE`.
- It preserves normal forward one-to-one and reverse one-to-one semantics. The reverse accessor named by `related_name` must appear on the related model class without additional declarations.
- Its forward and reverse single-object accessors are auto-prefetch-aware when the participating models use the custom model/queryset stack.

### Component: Integration rules and non-goals

Automatic batching requires both parts of the drop-in replacement to participate:

- The model class being iterated should inherit from `auto_prefetch.Model` so its managers produce `auto_prefetch.QuerySet` instances with peer context.
- The relevant relation field should be `auto_prefetch.ForeignKey` or `auto_prefetch.OneToOneField` so attribute access uses the auto-prefetch-aware single-object accessor.
- Replacing only the model base while keeping a plain Django `ForeignKey`, or replacing only the field while keeping a plain Django `Model`, leaves ordinary Django query behavior for that relation.

Only these five ORM replacements are part of this ability. `ManyToManyField` and other Django ORM field types are not replaced here and should continue to use Django’s standard implementations. The custom descriptors behind the field classes, including the forward and reverse descriptor variants, are supporting machinery for peer-aware batching; their detailed eligibility and access behavior is specified by the descriptor-focused abilities rather than by the drop-in surface itself.

## Automatic peer-aware relation prefetching

This ability hooks single-valued relation attribute access so that the first uncached access on one queryset result can populate the same relation for its peer objects from that queryset. It is exercised for forward `ForeignKey`, forward `OneToOneField`, and reverse one-to-one access; many-to-many access is not changed by this mechanism.

### Component: Public descriptor mixin

#### Class: `auto_prefetch.DescriptorMixin`

**Import Path**: `from auto_prefetch import DescriptorMixin`

**Signature:**
```python
class DescriptorMixin:
    def _field_name(self): ...
    def _is_cached(self, instance): ...
    def _should_prefetch(self, instance): ...
    def __get__(self, instance, instance_type=None): ...
```

**Role and subclass protocol:**
`auto_prefetch.DescriptorMixin` is a mixin, not a standalone relation descriptor. It must be combined with a Django single-relation descriptor superclass that supplies normal descriptor behavior. The combined descriptor is expected to provide:
- `super().__get__(instance, instance_type)` for final relation resolution;
- `self.is_cached(instance)` for the default cache check;
- `self.field.name` for the default relation lookup name.

Reverse one-to-one specializations may adapt the same protocol by using Django reverse-relation metadata instead of `self.field.name` / `self.is_cached(instance)`.

**Method contracts:**

- `_field_name(self) -> str`
  - Returns the relation lookup name used for the peer-wide prefetch.
  - The default implementation returns `self.field.name`.

- `_is_cached(self, instance) -> bool`
  - Returns whether the relation is already cached for `instance`.
  - The default implementation delegates to `self.is_cached(instance)`.

- `_should_prefetch(self, instance) -> bool`
  - Returns `False` when `instance is None`.
  - Returns `False` when `_is_cached(instance)` is true.
  - Returns `False` when `len(getattr(instance, "_peers", [])) < 2`.
  - Returns `True` otherwise.

- `__get__(self, instance, instance_type=None)`
  - If `_should_prefetch(instance)` is false, performs no peer-wide prefetch.
  - If `_should_prefetch(instance)` is true, prefetches the relation named by `_field_name()` across peer objects using Django’s `prefetch_related_objects(...)` machinery.
  - The peer list is drawn from all objects yielded by `instance._peers.values()`, including the triggering instance when it is still uncached. Objects whose relation is already cached according to `_is_cached(peer)` are filtered out.
  - Once `_should_prefetch(instance)` passes, the prefetch call is made for the filtered peer list even if that filtered list is empty.
  - Always returns the result of `super().__get__(instance, instance_type)` and lets Django’s descriptor determine the final value or exception. This includes model-class access where `instance is None`; class access skips prefetch but still delegates to the superclass descriptor.

### Component: Peer context required for batching

Peer-aware prefetching only activates for model instances that have an `_peers` attribute installed by queryset evaluation. For this ability, `_peers` must behave like a mapping: `len(instance._peers)` gives the current number of live peer objects, and `instance._peers.values()` yields the model instances to consider for the batch.

The batching contract operates over the peer objects supplied by the queryset evaluation, not over deduplicated primary keys. If a queryset returns multiple Python model objects representing the same database row, each returned object remains part of the peer collection and is eligible under the same cache-filtering rule.

Instances without `_peers`, or with fewer than two live peers, fall back to normal Django lazy relation loading because `_should_prefetch()` returns `False`.

### Component: Descriptor specializations that consume the mixin

The package applies `DescriptorMixin` through supporting descriptor classes used by its replacement relation fields:
- `ForwardDescriptorMixin` adds the forward-relation safety rule: after the base `DescriptorMixin` checks pass, forward prefetching is skipped when the local related value contains `None`.
- `ForwardManyToOneDescriptor` applies the mixin behavior to `auto_prefetch.ForeignKey` attribute access.
- `ForwardOneToOneDescriptor` applies the same forward behavior to `auto_prefetch.OneToOneField` attribute access.
- `ReverseOneToOneDescriptor` applies the mixin behavior to reverse one-to-one access and uses the reverse accessor name and reverse-side cache state for its lookup/cache decisions.

These specializations preserve Django’s normal relation semantics: successful access returns the same related object Django would return, and missing reverse one-to-one rows still raise Django’s usual exception. The auto-prefetch behavior only adds a peer-wide prefetch attempt before that normal descriptor resolution when the eligibility checks pass.

## Forward and reverse one-to-one support

One-to-one support is exposed through the same opt-in ORM replacements as the rest of the package: define one-to-one relations with `auto_prefetch.OneToOneField` on models that participate in the `auto_prefetch.Model` / manager / queryset stack, and ordinary forward and reverse attribute access can batch-load the same relation for peer instances from the same evaluated queryset.

### Component: Public one-to-one field API

#### Class: `auto_prefetch.OneToOneField`

**Import Path**: `import auto_prefetch`; access as `auto_prefetch.OneToOneField`

**Signature:**
```python
class OneToOneField(django.db.models.OneToOneField): ...
```

**Constructor/API contract:**
- The constructor and field options are inherited from `django.db.models.OneToOneField`; this package adds no new constructor parameters and removes none.
- Standard Django options such as `to`, `on_delete`, `related_name`, `null`, and related model declarations must behave as they do for Django’s field.
- The field installs auto-prefetch-aware access behavior for both the forward attribute on the declaring model and the reverse one-to-one accessor on the target model.

**Required opt-in context:**
- Peer-wide batching requires model instances to have been loaded through the auto-prefetch queryset path, normally by inheriting from `auto_prefetch.Model` and using its managers.
- Using `auto_prefetch.OneToOneField` supplies the relation descriptors, but it does not by itself create peer-tracking context. For reverse one-to-one batching, the reverse-side objects also need to be loaded from an auto-prefetch-aware model/queryset.
- Models or fields that use only Django’s plain `models.Model` / `models.OneToOneField` keep normal Django query behavior.

#### Class: `auto_prefetch.Model` prerequisite

**Import Path**: `import auto_prefetch`; access as `auto_prefetch.Model`

**Signature:**
```python
class Model(django.db.models.Model): ...
```

For this ability, the relevant contract is that `auto_prefetch.Model` provides managers whose querysets attach peer context to evaluated model instances. One-to-one descriptors use that context to decide whether a relation access can be batched across sibling objects. Without that model/queryset layer, one-to-one access should still work like Django, but no peer-wide prefetch reduction is available.

### Component: Forward one-to-one access behavior

A forward one-to-one attribute declared with `auto_prefetch.OneToOneField` must preserve Django’s normal descriptor semantics while adding peer-aware batching when eligible.

**Observable contract:**
- Accessing an uncached forward one-to-one relation on one instance from a multi-instance peer set performs one batched related-object load for the still-uncached peers, then returns the same related object Django would have returned for the originally accessed instance.
- For three peer instances whose forward one-to-one relations all point to existing related rows, iterating the base queryset and reading the relation completes in two database queries total: one base query plus one batched related-object query.
- With only one loaded instance, no speculative peer batching occurs; access behaves like ordinary Django lazy loading and uses the base query plus the single relation query when the relation exists.
- If the forward one-to-one field is nullable and the local related key is missing, accessing the forward attribute must not issue an additional related-object query. For multiple rows with `NULL` local keys, relation access remains at the base-query count and returns Django’s normal nullable forward value.
- If the relation was already populated by normal Django mechanisms such as prior access, `select_related()`, or explicit prefetching, auto-prefetch must not change the returned value or add redundant relation work.

### Component: Reverse one-to-one access behavior

The reverse accessor created by `auto_prefetch.OneToOneField` must also participate in peer-aware batching. The accessor name is whatever Django assigns for the relation: an explicit `related_name` when provided, otherwise Django’s default reverse one-to-one accessor name.

**Observable contract:**
- Accessing an uncached reverse one-to-one relation on one reverse-side instance from a multi-instance peer set performs one batched load for that reverse accessor across the uncached peers, then returns the same object Django would return for the originally accessed instance.
- For three peer reverse-side instances that each have a corresponding forward-side row, iterating the reverse-side queryset and reading the reverse accessor completes in two database queries total: one base query plus one batched related-object query.
- With only one loaded reverse-side instance, no peer batching occurs; access behaves like normal Django lazy loading and uses the base query plus the single reverse lookup when the related row exists.
- Missing reverse one-to-one rows preserve Django’s exception behavior. Accessing the reverse accessor when no related row exists raises `django.core.exceptions.ObjectDoesNotExist` or Django’s relation-specific subclass of it; auto-prefetch must not swallow or replace that exception.
- Reverse batching remains eligible even when reverse relations are absent. For multiple peer reverse-side instances with no corresponding forward-side rows, the first reverse access may perform one batched lookup for the peer set, and each missing relation access still raises the normal `ObjectDoesNotExist`-family exception.

### Component: Supporting descriptor roles

The one-to-one field uses custom supporting descriptors rather than changing application call sites. `ForwardOneToOneDescriptor` applies the peer-aware trigger to forward one-to-one reads, while `ReverseOneToOneDescriptor` applies it to the reverse accessor. Shared descriptor logic checks that access is on an instance, that the relation is uncached, and that at least two live peers are available before attempting a batch. `ForwardDescriptorMixin` adds the forward-only null-local-key guard described above. `ForwardManyToOneDescriptor` provides the analogous forward behavior for `auto_prefetch.ForeignKey`; it is part of the same single-valued relation machinery but is not the primary public surface for this one-to-one section.

## Safe prefetch eligibility checks

This ability is the conservative decision layer for automatic relation batching. It decides whether a single-valued relation access is eligible for speculative peer prefetching before normal Django descriptor resolution continues, and it deliberately falls back to vanilla Django behavior when batching would be invalid or not useful.

### Component: Shared eligibility rules for descriptor access

The public opt-in surface remains the package’s replacement `Model`, `QuerySet`, `Manager`, `ForeignKey`, and `OneToOneField` types. The descriptor classes and mixins involved in this ability, including `DescriptorMixin`, are exported implementation hooks rather than the recommended user-facing API; document their behavior as part of the field/model replacements rather than requiring applications to instantiate them directly.

For all supported single-valued relations, automatic prefetching is allowed only when all of the following are true:

- **Instance access, not class access:** the descriptor is being resolved for a model instance. The model-class descriptor case is specifically the Django descriptor call where `instance is None`; no broader type rejection should be added for normal model subclasses or proxies.
- **The current relation is not cached:** if Django already considers the relation cached on the current instance, no speculative prefetch is attempted. This preserves behavior for explicit `select_related()`, `prefetch_related()`, prior relation access, or manual cache population.
- **Peer context exists and has at least two entries:** the gate is based on `len(getattr(instance, "_peers", []))`. Instances without peer context, or with a peer container whose length is less than 2, behave like ordinary Django instances.

The peer context required by this ability is a mapping-like object stored as `instance._peers`. It must support `len(...)`, and its `.values()` must yield model instances from the same evaluated queryset context. The eligibility gate counts the raw peer container before any cached-peer filtering; it does not count only distinct database rows and does not first remove already-cached peers.

`_should_prefetch()` is only a boolean decision hook for these checks. It should not mutate instance state, populate relation caches, or perform database work. The actual prefetch side effect happens during descriptor attribute access, before delegating back to Django’s descriptor implementation.

### Component: Attribute-access prefetch flow after eligibility passes

When the shared gate passes, descriptor access prefetches the relevant relation for peers that still need it, then always delegates to Django’s normal descriptor behavior for the final value or exception.

The observable contract is:

- The relation name used for forward fields is the field’s own name.
- The peer collection is obtained from `instance._peers.values()`.
- Peers whose target relation is already cached are excluded from the prefetch target collection.
- After the initial eligibility gate has passed, the descriptor still invokes Django’s peer prefetch operation on that filtered collection; it does not perform a second “at least two uncached peers” eligibility check. Therefore the call may be made with fewer than two uncached peer objects, and compatible implementations should not skip solely because cached-peer filtering reduced the collection.
- After that prefetch attempt, Django’s normal descriptor resolution determines the returned related object, `None`, or raised exception.

No exceptions raised by Django’s relation descriptor are swallowed, wrapped, or translated by the eligibility layer.

### Component: Forward nullable-relation safety

`ForwardDescriptorMixin` adds the forward-relation-specific guard used by the custom `ForeignKey` and forward `OneToOneField` descriptors (`ForwardManyToOneDescriptor` and `ForwardOneToOneDescriptor`). After the shared gate succeeds, forward relations are still ineligible if Django reports any `None` component in the field’s local related value tuple, as obtained through the field’s local-related-value API.

This matters for nullable forward `ForeignKey` and forward `OneToOneField` columns: when the local key is missing, the library must not issue a speculative peer prefetch just because multiple queryset peers exist. Access then follows ordinary Django behavior for a null forward relation.

### Component: Reverse one-to-one specialization

`ReverseOneToOneDescriptor` uses the same shared eligibility concept, but adapts cache and relation-name lookup to Django’s reverse one-to-one metadata:

- cache eligibility is based on the reverse relation object’s cache state for the instance;
- the relation name used for prefetching is the reverse accessor name, such as the configured `related_name`.

The forward nullable-key rule does not apply to reverse one-to-one access. A reverse relation may be eligible for peer prefetching even when some peer instances ultimately have no related row. In that case, the final attribute access must still preserve Django’s normal reverse one-to-one exception behavior, including propagating `django.core.exceptions.ObjectDoesNotExist` unchanged for a missing related object.

### Component: Dependency on queryset peer tracking

These checks are inert unless instances carry peer context from the custom queryset evaluation path. Manually constructed objects, singleton-style access with no useful peers, and value-style querysets that do not yield model instances should not gain speculative relation loading from this ability. The result is a conservative contract: automatic prefetching only runs for uncached single-valued relation access on queryset-loaded peer groups, while class access, cached relations, no-peer cases, and null forward keys fall back to normal Django ORM semantics.

## Queryset peer tracking

`auto_prefetch.QuerySet` provides the queryset-side context required for automatic relation batching: when a queryset evaluates to model instances, those instances are annotated with a shared weak peer map representing the live objects loaded by that same queryset evaluation. The queryset itself does not issue relation prefetches; descriptor classes consume this peer context later when an uncached single-valued relation is accessed.

### Component: Peer-aware queryset evaluation

#### Class: `auto_prefetch.QuerySet`

**Import Path**: `from auto_prefetch import QuerySet`

**Signature:**
```python
class QuerySet(django.db.models.QuerySet):
    def _fetch_all(self) -> None: ...
```

**Role:**
A subclass of `django.db.models.QuerySet` used by the package’s manager/model integration. `_fetch_all()` is a Django internal evaluation hook rather than an API callers invoke directly, but its side effects are part of the public compatibility contract because manager-produced querysets rely on it to create peer tracking.

**`_fetch_all(self) -> None` behavior:**
- Performs normal Django queryset evaluation, preserving Django’s usual result cache, return behavior, and exceptions.
- Peer assignment happens only when this queryset instance’s `_result_cache` was `None` before evaluation. Later `_fetch_all()` calls on the same already-populated queryset must not rebuild the peer mapping or reassign `_peers`.
- Peer assignment is limited to querysets whose `_iterable_class` is a subclass of Django’s `ModelIterable`. Querysets that yield dictionaries, tuples, scalar values, or other non-model rows, including `.values()` and `.values_list()`, do not receive `_peers` annotations.
- Empty model-result querysets are a no-op for instance mutation: there are no objects to annotate.

### Component: `_peers` attribute contract

For each qualifying queryset evaluation, every model instance in that queryset’s result cache receives an attribute named `_peers` with these compatibility properties:

- All instances from the same evaluation point to the **same mapping object**, not per-instance copies.
- The mapping is weak-reference based, specifically compatible with `weakref.WeakValueDictionary` semantics: it must not keep peer instances alive by itself.
- Keys are based on Python object identity, equivalent to `id(instance)`, not database primary keys.
- Values are the live model instances. `instance._peers.values()` must yield the currently live peer objects, and `len(instance._peers)` must reflect the number of currently live entries.
- Because identity keys are used, duplicate database rows produced as distinct Python model objects by a queryset remain distinct peers.

This schema is the minimum expected by the relation descriptors: they check `len(getattr(instance, "_peers", []))` to decide whether batching is useful and iterate `instance._peers.values()` to prefetch for still-live peers.

### Component: Observable edge cases and descriptor dependency

- A singleton `auto_prefetch.QuerySet` result may still receive `_peers`; it simply has fewer than two live peers, so descriptor-side batching is skipped later.
- Instances that were manually constructed or returned by non-`auto_prefetch.QuerySet` query paths may have no `_peers` attribute, and descriptor logic must tolerate that absence.
- Dropping application references to queryset results allows those model objects to be garbage-collected even if another surviving peer still has `_peers`, because the peer map holds weak values.
- Chained batching requires more than queryset tracking alone: related models and relation fields must also participate in the package’s manager/queryset and descriptor stack. `auto_prefetch.QuerySet` only supplies the shared peer context used by those other components.

## Manager and base-model integration

`auto_prefetch` connects the package’s peer-aware queryset machinery to ordinary Django model usage by exporting a manager built from the custom queryset and by installing that manager on an abstract base model. The supported model-side opt-in path is to subclass `auto_prefetch.Model`, which makes both normal `.objects` access and Django base-manager access use auto-prefetch-aware querysets.

### Component: Public manager alias

#### Alias: `auto_prefetch.Manager`

**Import Path**: `import auto_prefetch` and access `auto_prefetch.Manager`

**Signature:**
```python
Manager = django.db.models.Manager.from_queryset(QuerySet)
```

**Role and behavior:**
- `auto_prefetch.Manager` is the manager class produced by applying Django’s `Manager.from_queryset(...)` to the package `QuerySet` class.
- Manager methods such as `.all()`, `.filter()`, and manager-backed object creation must behave like normal Django manager methods, while query-producing methods return querysets of the package’s custom queryset type.
- This manager does not itself perform relation prefetching. Its compatibility contract is that model instances loaded through it can receive the peer context supplied by the custom queryset evaluation layer.

**Interoperability boundary:**
- The manager/queryset side supplies peer-aware model instances.
- Automatic relation batching also requires the relation field side to use the package descriptors, normally by defining forward relations with `auto_prefetch.ForeignKey` or `auto_prefetch.OneToOneField`.
- Using only the custom manager/model base without the custom relation field, or only the custom relation field without a peer-aware manager/queryset, does not provide peer-aware batching for the forward relation access patterns covered by this package.

### Component: Abstract base model and installed managers

#### Class: `auto_prefetch.Model`

**Import Path**: `import auto_prefetch` and access `auto_prefetch.Model`

**Signature:**
```python
class Model(django.db.models.Model):
    prefetch_manager = Manager()
    objects = Manager()

    class Meta:
        abstract = True
        base_manager_name = "prefetch_manager"
```

**Role:**
`auto_prefetch.Model` is the model-side integration point for the library. Application models inherit from it instead of `django.db.models.Model` when they should participate in automatic prefetch behavior through ordinary Django access paths.

**Required class attributes and Meta options:**
- `prefetch_manager`: an installed manager instance created from `auto_prefetch.Manager` at class definition time.
- `objects`: a second installed manager instance created from `auto_prefetch.Manager`, preserving Django’s conventional default manager name for ordinary application code.
- `Meta.abstract = True`: `auto_prefetch.Model` is an abstract base class and must not create its own database table.
- `Meta.base_manager_name = "prefetch_manager"`: subclasses must have their Django base manager routed through the `prefetch_manager` attribute. The string value is part of the compatibility contract and should not be renamed or replaced with `objects`.

**Observable Django-side contract:**
- A concrete subclass of `auto_prefetch.Model` exposes both `.objects` and `.prefetch_manager` as usable managers.
- Querysets obtained from either installed manager are backed by the package queryset class, so evaluating model-instance querysets can attach the peer context consumed later by relation descriptors.
- Django code paths that consult the model’s base manager must use `prefetch_manager`, ensuring those paths remain on the auto-prefetch-aware manager stack.
- Subclassing `auto_prefetch.Model` is the intended public workflow for manager integration; manually using `auto_prefetch.Manager` is supported as a Django manager class but is not the primary opt-in mechanism described by the package.

### Component: Dependency on queryset peer tracking

`QuerySet` is a public package replacement for Django’s queryset and is the class used to construct `auto_prefetch.Manager`. Within this ability, the important requirement is only that managers vend that custom queryset class. The details of how queryset evaluation records peer instances belong to the queryset peer-tracking layer; this model/manager integration must preserve access to that layer through `.objects`, `.prefetch_manager`, and the configured base manager.

### Effective integration contract

For automatic batching to be available through normal model code, a model should combine both sides of the drop-in stack:

```python
class Book(auto_prefetch.Model):
    author = auto_prefetch.ForeignKey(Author, on_delete=django.db.models.CASCADE)
```

With this arrangement, `Book.objects.all()` and base-manager-driven access paths use the package manager/queryset stack, while `author` uses the package relation descriptor stack. Replacing only one side is insufficient for the full behavior: manager/model integration without package relation descriptors has no descriptor hook to consume peer context, and package relation fields on a plain Django model do not receive peer context from the default manager/queryset stack.
